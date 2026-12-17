"""Tests de la hiérarchie des séparateurs Recursive (07C §5, §13.2)."""

from __future__ import annotations

from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.strategies.recursive.separators import (
    split_characters,
    split_lines,
    split_paragraphs,
    split_sentences,
    split_words,
)
from app.modules.chunking.strategies.recursive.strategy import RecursiveStrategy
from app.modules.preparation.document_model import DocumentRepresentation


def fragments(text: str, splitter, *args):
    return [
        text[start:end]
        for start, end in splitter(text, 0, len(text), *args)
    ]


def chunk_contents(text: str, max_characters: int):
    result = RecursiveStrategy().segment(
        DocumentRepresentation(text=text, source_format="txt"),
        ChunkingConfiguration(max_characters=max_characters),
    )
    return [candidate.content for candidate in result.candidates]


class TestParagraphLevel:
    def test_two_lf_is_a_paragraph_boundary(self):
        assert fragments("a\n\nb", split_paragraphs) == ["a\n\n", "b"]

    def test_two_crlf_count_as_two_breaks_and_stay_together(self):
        assert fragments("a\r\n\r\nb", split_paragraphs) == [
            "a\r\n\r\n",
            "b",
        ]

    def test_mixed_line_break_forms_are_recognized(self):
        assert fragments("a\r\n\nb", split_paragraphs) == ["a\r\n\n", "b"]
        assert fragments("a\r\rb", split_paragraphs) == ["a\r\r", "b"]

    def test_single_line_break_is_not_a_paragraph_boundary(self):
        assert fragments("a\nb", split_paragraphs) == ["a\nb"]

    def test_whole_run_of_paragraph_breaks_is_attributed_once(self):
        assert fragments("a\n\n\nb", split_paragraphs) == ["a\n\n\n", "b"]

    def test_leading_paragraph_separator_does_not_create_empty_content(self):
        assert fragments("\n\na", split_paragraphs) == ["\n\na"]


class TestLineLevel:
    def test_single_lf_boundary(self):
        assert fragments("a\nb", split_lines) == ["a\n", "b"]

    def test_crlf_is_one_boundary(self):
        assert fragments("a\r\nb", split_lines) == ["a\r\n", "b"]

    def test_cr_boundary(self):
        assert fragments("a\rb", split_lines) == ["a\r", "b"]


class TestSentenceLevel:
    def test_period_question_and_exclamation_boundaries(self):
        assert fragments("Hello. Next", split_sentences) == ["Hello.", " Next"]
        assert fragments("Vraiment? Oui", split_sentences) == [
            "Vraiment?",
            " Oui",
        ]
        assert fragments("Stop! Partez", split_sentences) == [
            "Stop!",
            " Partez",
        ]

    def test_punctuation_groups_are_single_boundaries(self):
        assert fragments("Attends... Puis", split_sentences) == [
            "Attends...",
            " Puis",
        ]
        assert fragments("Really?! Yes", split_sentences) == [
            "Really?!",
            " Yes",
        ]
        assert fragments("Wow!! Super", split_sentences) == ["Wow!!", " Super"]

    def test_punctuation_followed_by_non_whitespace_is_not_a_boundary(self):
        assert fragments("a.b", split_sentences) == ["a.b"]

    def test_punctuation_at_end_does_not_create_empty_fragment(self):
        assert fragments("Fin.", split_sentences) == ["Fin."]

    def test_period_after_known_abbreviation_is_not_a_boundary(self):
        assert fragments("Dr. Dupont arrive. Il part.", split_sentences) == [
            "Dr. Dupont arrive.",
            " Il part.",
        ]

    def test_abbreviation_recognition_is_case_insensitive(self):
        assert fragments("m. dupont arrive. suite", split_sentences) == [
            "m. dupont arrive.",
            " suite",
        ]
        assert fragments("M. Dupont arrive. Suite.", split_sentences) == [
            "M. Dupont arrive.",
            " Suite.",
        ]

    def test_all_listed_abbreviations_are_recognized(self):
        assert fragments("Il part etc. Puis arrive. Fin.", split_sentences) == [
            "Il part etc. Puis arrive.",
            " Fin.",
        ]
        assert fragments("p.ex. Ceci. Suite.", split_sentences) == [
            "p.ex. Ceci.",
            " Suite.",
        ]
        assert fragments("e.g. This. Next.", split_sentences) == [
            "e.g. This.",
            " Next.",
        ]

    def test_unknown_abbreviation_is_not_recognized(self):
        assert fragments("XYZ. Suite.", split_sentences) == ["XYZ.", " Suite."]

    def test_decimal_point_is_not_a_boundary(self):
        assert fragments("La valeur 3.14 est fine. Oui.", split_sentences) == [
            "La valeur 3.14 est fine.",
            " Oui.",
        ]

    def test_sentence_inside_word_is_not_detected_through_abbreviation_prefix(
        self,
    ):
        assert fragments("Madame. Suite.", split_sentences) == [
            "Madame.",
            " Suite.",
        ]


class TestWordLevel:
    def test_closed_whitespace_list(self):
        assert fragments("a b", split_words) == ["a ", "b"]
        assert fragments("a\tb", split_words) == ["a\t", "b"]
        assert fragments("a\nb", split_words) == ["a\n", "b"]
        assert fragments("a\rb", split_words) == ["a\r", "b"]
        assert fragments("a\fb", split_words) == ["a\f", "b"]
        assert fragments("a\vb", split_words) == ["a\v", "b"]

    def test_consecutive_whitespace_stays_in_preceding_fragment(self):
        assert fragments("a   b", split_words) == ["a   ", "b"]

    def test_non_breaking_space_is_not_an_admissible_separator(self):
        assert fragments("a\u00a0b", split_words) == ["a\u00a0b"]

    def test_leading_whitespace_is_not_isolated(self):
        assert fragments("  a b", split_words) == ["  a ", "b"]


class TestCharacterLevel:
    def test_slices_never_exceed_limit(self):
        assert split_characters("abcdef", 0, 6, 2) == [
            (0, 2),
            (2, 4),
            (4, 6),
        ]
        assert split_characters("abcdef", 0, 6, 4) == [(0, 4), (4, 6)]


class TestHierarchyPriority:
    def test_paragraph_priority_before_line(self):
        assert chunk_contents("abc\n\nxyz", 5) == ["abc\n\n", "xyz"]

    def test_line_priority_before_sentence(self):
        assert chunk_contents("a.\nb", 3) == ["a.\n", "b"]

    def test_sentence_priority_before_word(self):
        assert chunk_contents("Hi. there", 5) == ["Hi.", " ther", "e"]

    def test_word_priority_before_character(self):
        assert chunk_contents("abc def", 5) == ["abc ", "def"]

    def test_missing_boundary_passes_to_next_level(self):
        result = RecursiveStrategy().segment(
            DocumentRepresentation(text="abcdefgh", source_format="txt"),
            ChunkingConfiguration(max_characters=3),
        )
        assert [candidate.content for candidate in result.candidates] == [
            "abc",
            "def",
            "gh",
        ]
        assert any(
            diagnostic.code == "RECURSIVE_CHARACTER_FALLBACK_USED"
            for diagnostic in result.diagnostics
        )

    def test_fragments_are_contiguous_exact_and_ordered(self):
        for text in (
            "Un paragraphe.\n\nUn autre paragraphe avec des mots.",
            "A. B.\n\nC.\r\n\r\nD  E\tF",
            "é😀é😀é",
        ):
            for limit in (1, 2, 3, 5, 8, 13):
                result = RecursiveStrategy().segment(
                    DocumentRepresentation(text=text, source_format="txt"),
                    ChunkingConfiguration(max_characters=limit),
                )
                assert result.candidates
                assert result.candidates[0].start == 0
                assert result.candidates[-1].end == len(text)
                assert "".join(
                    candidate.content for candidate in result.candidates
                ) == text
                for previous, current in zip(
                    result.candidates,
                    result.candidates[1:],
                ):
                    assert previous.end == current.start
                for candidate in result.candidates:
                    assert candidate.character_count <= limit
                    assert candidate.content == text[
                        candidate.start : candidate.end
                    ]
