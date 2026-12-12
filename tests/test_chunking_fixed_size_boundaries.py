"""Tests des frontières de coupure Fixed-Size (contrat 07B §5, §13.4)."""

from __future__ import annotations

import pytest

from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.strategies.fixed_size.boundaries import (
    find_boundary_position,
    is_boundary_candidate,
    is_word_split,
)
from app.modules.chunking.strategies.fixed_size.strategy import (
    FIXED_SIZE_BOUNDARY_FALLBACK,
    FIXED_SIZE_WORD_SPLIT,
    FixedSizeStrategy,
)
from app.modules.preparation.document_model import DocumentRepresentation


def segment(
    text: str,
    *,
    max_characters: int,
    overlap: int = 0,
    preference: str = "sentence",
    window: int = 0,
):
    document = DocumentRepresentation(text=text, source_format="txt")
    configuration = ChunkingConfiguration(
        max_characters=max_characters,
        overlap_characters=overlap,
        boundary_preference=preference,
        boundary_search_window=window,
    )
    return FixedSizeStrategy().segment(document, configuration)


def codes(result) -> list[str]:
    return [diagnostic.code for diagnostic in result.diagnostics]


class TestBoundaryPredicates:
    def test_paragraph_requires_a_maximal_run_of_two_newlines(self):
        text = "a\n\nb"
        assert is_boundary_candidate(text, 3, "paragraph") is True
        assert is_boundary_candidate(text, 2, "paragraph") is False
        assert is_boundary_candidate("a\nb", 2, "paragraph") is False

    def test_paragraph_handles_crlf(self):
        text = "a\r\n\r\nb"
        assert is_boundary_candidate(text, 5, "paragraph") is True
        assert is_boundary_candidate("a\r\nb", 4, "paragraph") is False

    def test_paragraph_requires_next_character_not_to_be_a_newline(self):
        text = "a\n\n\nb"
        assert is_boundary_candidate(text, 3, "paragraph") is False
        assert is_boundary_candidate(text, 4, "paragraph") is True

    def test_sentence_accepts_terminal_positions_and_closing_marks(self):
        assert is_boundary_candidate("Hi. There", 3, "sentence") is True
        assert is_boundary_candidate('He said "Go." Next', 12, "sentence") is True
        assert is_boundary_candidate("Hi.There", 3, "sentence") is False
        assert is_boundary_candidate("Hi? There", 3, "sentence") is True
        assert is_boundary_candidate("Hi! There", 3, "sentence") is True
        assert is_boundary_candidate("Hi… There", 3, "sentence") is True

    def test_strong_punctuation_is_multilingual(self):
        for character in ";:…。！？；：":
            assert is_boundary_candidate(f"a{character}b", 2, "strong_punctuation")

    def test_whitespace_requires_a_transition_from_blank_to_non_blank(self):
        assert is_boundary_candidate("ab cd", 3, "whitespace") is True
        assert is_boundary_candidate("ab  cd", 3, "whitespace") is False
        assert is_boundary_candidate("abcd", 2, "whitespace") is False

    def test_each_preference_only_applies_its_own_rule(self):
        text = "a.\n\nb"
        assert is_boundary_candidate(text, 2, "sentence") is True
        assert is_boundary_candidate(text, 2, "paragraph") is False
        assert is_boundary_candidate(text, 4, "paragraph") is True
        assert is_boundary_candidate(text, 4, "sentence") is False

    def test_word_split_is_lexical(self):
        assert is_word_split("abcdef", 3) is True
        assert is_word_split("abc def", 3) is False
        assert is_word_split("abc.def", 4) is False
        assert is_word_split("abcdef", 0) is False
        assert is_word_split("abcdef", 6) is False


class TestFindBoundaryPosition:
    def test_returns_none_when_window_is_zero(self):
        assert (
            find_boundary_position(
                "aa. bb",
                start=0,
                target=6,
                overlap_characters=0,
                search_window=0,
                preference="sentence",
            )
            is None
        )

    def test_position_after_the_target_is_never_retained(self):
        assert (
            find_boundary_position(
                "abcdefghij. kl",
                start=0,
                target=10,
                overlap_characters=0,
                search_window=50,
                preference="sentence",
            )
            is None
        )

    def test_lower_bound_guarantees_progression(self):
        assert (
            find_boundary_position(
                "ab. cdefghij",
                start=0,
                target=10,
                overlap_characters=5,
                search_window=50,
                preference="sentence",
            )
            is None
        )

    def test_closest_admissible_position_is_selected(self):
        text = "aa. bb. cc. dd"
        assert (
            find_boundary_position(
                text,
                start=0,
                target=12,
                overlap_characters=0,
                search_window=20,
                preference="sentence",
            )
            == 11
        )


class TestParagraphBoundary:
    TEXT = "Paragraph number one.\n\nParagraph number two.\n\nThird one."

    def test_cut_occurs_after_the_blank_line(self):
        result = segment(
            self.TEXT,
            max_characters=30,
            preference="paragraph",
            window=30,
        )
        assert [(item.start, item.end) for item in result.candidates] == [
            (0, 23),
            (23, 46),
            (46, 56),
        ]
        assert result.candidates[0].content.endswith("\n\n")
        assert result.diagnostics == ()


class TestSentenceBoundary:
    def test_boundary_inside_the_window_is_retained(self):
        result = segment(
            "Hello world. Next sentence continues here.",
            max_characters=13,
            preference="sentence",
            window=5,
        )
        assert (result.candidates[0].start, result.candidates[0].end) == (0, 12)
        assert result.candidates[0].content == "Hello world."

    def test_boundary_exactly_at_the_target_is_retained(self):
        result = segment(
            "abc；def：ghi。jkl",
            max_characters=8,
            preference="strong_punctuation",
            window=8,
        )
        assert (result.candidates[0].start, result.candidates[0].end) == (0, 8)

    def test_whitespace_boundary_shortens_the_chunk(self):
        result = segment(
            "alpha beta gamma delta",
            max_characters=10,
            preference="whitespace",
            window=10,
        )
        assert [item.content for item in result.candidates[:2]] == [
            "alpha ",
            "beta ",
        ]


class TestFallback:
    def test_no_admissible_boundary_falls_back_to_the_target(self):
        # Aucune frontière de phrase : la coupure tombe exactement à la cible
        # alors qu'une frontière de paragraphe existe plus tôt (p=4).
        text = "ab\n\ncdefghijklmnop"
        result = segment(
            text,
            max_characters=10,
            preference="sentence",
            window=10,
        )
        assert (result.candidates[0].start, result.candidates[0].end) == (0, 10)
        assert codes(result)[0] == FIXED_SIZE_BOUNDARY_FALLBACK
        details = dict(result.diagnostics[0].details)
        assert details["target"] == 10
        assert details["boundary_preference"] == "sentence"

    def test_boundary_producing_a_too_short_chunk_is_inadmissible(self):
        # p=3 donnerait un chunk de longueur 3 <= overlap (5) : rejeté.
        result = segment(
            "ab. cdefghijklmnop",
            max_characters=10,
            overlap=5,
            preference="sentence",
            window=20,
        )
        assert (result.candidates[0].start, result.candidates[0].end) == (0, 10)
        assert FIXED_SIZE_BOUNDARY_FALLBACK in codes(result)

    def test_boundary_outside_the_window_is_ignored(self):
        result = segment(
            "abcdefghij. klmnop",
            max_characters=10,
            preference="sentence",
            window=3,
        )
        assert (result.candidates[0].start, result.candidates[0].end) == (0, 10)

    def test_zero_window_disables_search_and_diagnostics(self):
        result = segment(
            "Hello world. Next one.",
            max_characters=8,
            preference="sentence",
            window=0,
        )
        assert [item.content for item in result.candidates] == [
            "Hello wo",
            "rld. Nex",
            "t one.",
        ]
        assert result.diagnostics == ()

    def test_window_above_max_is_accepted_without_extra_effect(self):
        result = segment(
            "abcdefghij. klmnop",
            max_characters=10,
            preference="sentence",
            window=1000,
        )
        assert (result.candidates[0].start, result.candidates[0].end) == (0, 10)


class TestWordSplitDiagnostic:
    def test_word_split_is_reported_for_a_fallback_inside_a_word(self):
        result = segment(
            "abcdefghijklmnop",
            max_characters=10,
            preference="sentence",
            window=5,
        )
        assert FIXED_SIZE_WORD_SPLIT in codes(result)
        diagnostic = next(
            item
            for item in result.diagnostics
            if item.code == FIXED_SIZE_WORD_SPLIT
        )
        assert (diagnostic.start, diagnostic.end) == (0, 10)
        assert dict(diagnostic.details)["position"] == 10

    def test_no_word_split_when_the_fallback_lands_on_a_separator(self):
        result = segment(
            "aaaa bbbb cccc",
            max_characters=5,
            preference="sentence",
            window=5,
        )
        assert FIXED_SIZE_BOUNDARY_FALLBACK in codes(result)
        assert FIXED_SIZE_WORD_SPLIT not in codes(result)


class TestNoSearchAtEndOfDocument:
    def test_no_boundary_search_when_target_reaches_the_end(self):
        result = segment(
            "abcdefghij",
            max_characters=10,
            preference="sentence",
            window=50,
        )
        assert len(result.candidates) == 1
        assert (result.candidates[0].start, result.candidates[0].end) == (0, 10)
        assert result.diagnostics == ()

    def test_short_document_never_searches(self):
        result = segment("short", max_characters=50, preference="paragraph", window=50)
        assert len(result.candidates) == 1
        assert result.diagnostics == ()


class TestDeterminismAndLimit:
    TEXT = "Alpha one. Beta two! Gamma three? Delta four. Epsilon five."

    def test_identical_configuration_produces_identical_candidates(self):
        first = segment(
            self.TEXT, max_characters=17, preference="sentence", window=7
        )
        second = segment(
            self.TEXT, max_characters=17, preference="sentence", window=7
        )
        assert first == second

    @pytest.mark.parametrize(
        "preference", ["paragraph", "sentence", "strong_punctuation", "whitespace"]
    )
    @pytest.mark.parametrize("window", [0, 1, 5, 50])
    def test_maximum_size_is_never_exceeded(self, preference, window):
        result = segment(
            self.TEXT,
            max_characters=13,
            overlap=4,
            preference=preference,
            window=window,
        )
        assert all(
            item.end - item.start <= 13 for item in result.candidates
        )
        assert result.candidates[-1].end == len(self.TEXT)
