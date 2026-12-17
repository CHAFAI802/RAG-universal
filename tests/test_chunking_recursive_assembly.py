"""Tests d'assemblage, de limite absolue et de conservation (07C §6–§8, §13.3–13.5)."""

from __future__ import annotations

from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.strategies.recursive.strategy import (
    RECURSIVE_CHARACTER_FALLBACK_USED,
    RecursiveStrategy,
)
from app.modules.preparation.document_model import DocumentRepresentation


def segment(text: str, max_characters: int):
    return RecursiveStrategy().segment(
        DocumentRepresentation(text=text, source_format="txt"),
        ChunkingConfiguration(max_characters=max_characters),
    )


def contents(text: str, max_characters: int):
    return [
        candidate.content
        for candidate in segment(text, max_characters).candidates
    ]


def assert_invariants(text: str, max_characters: int):
    result = segment(text, max_characters)
    assert result.candidates
    cursor = 0
    for candidate in result.candidates:
        assert candidate.start == cursor
        assert candidate.end > candidate.start
        assert candidate.end - candidate.start <= max_characters
        assert candidate.character_count == len(candidate.content)
        assert candidate.character_count == candidate.end - candidate.start
        assert candidate.content == text[candidate.start : candidate.end]
        cursor = candidate.end
    assert cursor == len(text)
    assert "".join(candidate.content for candidate in result.candidates) == text
    return result


class TestGreedyAssembly:
    def test_merges_fragments_while_limit_allows(self):
        text = "aaaa\n\nbbbb\n\ncc"
        assert contents(text, 12) == ["aaaa\n\nbbbb\n\n", "cc"]
        assert_invariants(text, 12)

    def test_natural_boundary_alone_does_not_finalize_chunk(self):
        text = "aaaa\n\nbbbb"
        assert contents(text, 12) == ["aaaa\n\nbbbb"]

    def test_finalizes_before_fragment_that_would_overflow(self):
        text = "aaaa\n\nbbbb\n\ncc"
        result = assert_invariants(text, 6)
        assert [candidate.content for candidate in result.candidates] == [
            "aaaa\n\n",
            "bbbb\n\n",
            "cc",
        ]

    def test_no_padding_and_shorter_last_chunk(self):
        assert contents("abcdefghij", 4) == ["abcd", "efgh", "ij"]

    def test_exact_limit_is_not_split_by_natural_boundary(self):
        assert contents("abcde", 5) == ["abcde"]
        assert contents("Hello. World.", 13) == ["Hello. World."]

    def test_absolute_limit_is_never_exceeded(self):
        text = "aaaa. bbbb. cccc. dddd. eeee."
        result = assert_invariants(text, 10)
        assert all(
            candidate.character_count <= 10
            for candidate in result.candidates
        )
        assert result.diagnostics == ()


class TestSubdivisionAndFallback:
    def test_long_word_is_cut_by_characters(self):
        text = "a" * 25 + " b"
        result = assert_invariants(text, 10)
        assert [candidate.character_count for candidate in result.candidates] == [
            10,
            10,
            7,
        ]
        fallback = [
            diagnostic
            for diagnostic in result.diagnostics
            if diagnostic.code == RECURSIVE_CHARACTER_FALLBACK_USED
        ]
        assert len(fallback) == 1

    def test_max_one_produces_single_character_chunks(self):
        result = assert_invariants("abc", 1)
        assert [candidate.content for candidate in result.candidates] == [
            "a",
            "b",
            "c",
        ]
        assert RECURSIVE_CHARACTER_FALLBACK_USED in {
            diagnostic.code for diagnostic in result.diagnostics
        }

    def test_character_fallback_preserves_unicode_code_points(self):
        text = "é😀é😀é"
        result = assert_invariants(text, 2)
        assert [candidate.content for candidate in result.candidates] == [
            "é😀",
            "é😀",
            "é",
        ]
        assert RECURSIVE_CHARACTER_FALLBACK_USED in {
            diagnostic.code for diagnostic in result.diagnostics
        }

    def test_character_fallback_diagnostic_is_emitted_once_for_multiple_units(
        self,
    ):
        text = "a" * 12 + " " + "b" * 12
        result = assert_invariants(text, 5)
        assert [
            diagnostic.code
            for diagnostic in result.diagnostics
            if diagnostic.code == RECURSIVE_CHARACTER_FALLBACK_USED
        ] == [RECURSIVE_CHARACTER_FALLBACK_USED]

    def test_paragraph_too_long_descends_hierarchy(self):
        text = "Une phrase assez longue. Une autre phrase ici."
        result = assert_invariants(text, 12)
        assert result.diagnostics == ()
        # Glouton : la frontière de phrase entre `longue.` et `Une` ne
        # finalise pas le chunk par elle-même (`longue. Une ` = 12).
        assert [candidate.content for candidate in result.candidates] == [
            "Une phrase ",
            "assez ",
            "longue. Une ",
            "autre ",
            "phrase ici.",
        ]


class TestTextPreservation:
    def test_spaces_tabs_and_newlines_are_preserved_exactly(self):
        text = "A\tB\r\n\r\nC \nD  E"
        result = assert_invariants(text, 6)
        assert [candidate.content for candidate in result.candidates] == [
            "A\tB\r\n",
            "\r\nC \n",
            "D  E",
        ]

    def test_crlf_is_never_split_between_cr_and_lf(self):
        text = "abc\r\ndef"
        result = assert_invariants(text, 4)
        assert "".join(candidate.content for candidate in result.candidates) == text
        combined = "".join(candidate.content for candidate in result.candidates)
        assert "\r\n" in combined

    def test_punctuation_and_abbreviations_are_preserved(self):
        text = "Dr. Dupont a 3.14 points... Vraiment?! Oui."
        assert_invariants(text, 9)

    def test_single_chunk_when_text_fits(self):
        text = "Texte court."
        result = assert_invariants(text, len(text))
        assert len(result.candidates) == 1
        assert result.candidates[0].content == text
