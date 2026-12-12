"""Tests de la stratégie Fixed-Size : contenu, positions, spans, références.

Références contractuelles : 07B §1, §2, §7, §8.4, §12, §13.6, §13.8, §13.9.
"""

from __future__ import annotations

import copy

import pytest

from app.modules.chunking.models.chunk import ContentSpanOrigin, ContextRole
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.strategies.base import ChunkingStrategy
from app.modules.chunking.strategies.fixed_size import FixedSizeStrategy
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    RecognitionType,
)


def configuration(
    max_characters: int = 10,
    *,
    overlap: int = 0,
    preference: str = "sentence",
    window: int = 0,
) -> ChunkingConfiguration:
    return ChunkingConfiguration(
        max_characters=max_characters,
        overlap_characters=overlap,
        boundary_preference=preference,
        boundary_search_window=window,
    )


def segment(
    document: DocumentRepresentation,
    *,
    max_characters: int = 10,
    overlap: int = 0,
    preference: str = "sentence",
    window: int = 0,
):
    return FixedSizeStrategy().segment(
        document,
        configuration(
            max_characters,
            overlap=overlap,
            preference=preference,
            window=window,
        ),
    )


def paragraph(element_id: str, start: int, end: int, text: str, **kwargs):
    return DocumentElement(
        element_id=element_id,
        element_type=kwargs.pop("element_type", DocumentElementType.PARAGRAPH),
        content=kwargs.pop("content", text[start:end]),
        order=kwargs.pop("order", start),
        start=start,
        end=end,
        **kwargs,
    )


class TestProtocol:
    def test_exposes_the_common_protocol(self):
        strategy = FixedSizeStrategy()
        assert strategy.name == "fixed_size"
        assert strategy.version == "1.0.0"
        assert isinstance(strategy, ChunkingStrategy)

    def test_result_contains_only_candidates_and_diagnostics(self):
        result = segment(DocumentRepresentation(text="abc", source_format="txt"))
        assert hasattr(result, "candidates")
        assert hasattr(result, "diagnostics")
        assert not hasattr(result, "coverage_policy")
        assert not hasattr(result.candidates[0], "chunk_id")
        assert not hasattr(result.candidates[0], "ordinal")


class TestSizes:
    def test_text_shorter_than_the_target(self):
        result = segment(DocumentRepresentation(text="abc", source_format="txt"))
        assert [(item.start, item.end) for item in result.candidates] == [(0, 3)]

    def test_text_exactly_equal_to_the_target(self):
        text = "a" * 10
        result = segment(DocumentRepresentation(text=text, source_format="txt"))
        assert [(item.start, item.end) for item in result.candidates] == [(0, 10)]

    def test_text_slightly_longer_than_the_target(self):
        text = "a" * 11
        result = segment(DocumentRepresentation(text=text, source_format="txt"))
        assert [(item.start, item.end) for item in result.candidates] == [
            (0, 10),
            (10, 11),
        ]

    def test_long_text_produces_executable_chunks(self):
        text = "".join(chr(ord("a") + index % 26) for index in range(200))
        document = DocumentRepresentation(text=text, source_format="txt")
        result = segment(document, max_characters=17)
        assert len(result.candidates) > 1
        for candidate in result.candidates:
            assert candidate.content == text[candidate.start : candidate.end]
            assert candidate.character_count == len(candidate.content)
            assert candidate.character_count == candidate.end - candidate.start
            assert candidate.character_count <= 17
        assert result.candidates[0].start == 0
        assert result.candidates[-1].end == len(text)

    def test_empty_document_produces_no_candidate(self):
        result = segment(DocumentRepresentation(text="", source_format="txt"))
        assert result.candidates == ()

    def test_whitespace_only_document_is_rejected_by_the_common_validator(self):
        # 07B §13.2 : le rejet relève du mécanisme commun `INPUT_EMPTY_TEXT`.
        from app.modules.chunking import ChunkingManager
        from app.modules.chunking.exceptions import InvalidChunkingInputError

        with pytest.raises(InvalidChunkingInputError) as error:
            ChunkingManager().chunk(
                DocumentRepresentation(text="   \n\t ", source_format="txt"),
                configuration=configuration(10),
                strategy_name="fixed_size",
            )
        assert "INPUT_EMPTY_TEXT" in {
            diagnostic.code for diagnostic in error.value.diagnostics
        }

    def test_unicode_is_measured_in_code_points(self):
        text = "ééé中文🎉🎉zz"
        document = DocumentRepresentation(text=text, source_format="txt")
        result = segment(document, max_characters=5)
        assert [item.content for item in result.candidates] == [
            "ééé中文",
            "🎉🎉zz",
        ]
        for candidate in result.candidates:
            assert candidate.character_count == len(candidate.content) <= 5

    def test_words_longer_than_the_target(self):
        text = "aaaaaaaaaaaaaaaaaaaa"
        result = segment(DocumentRepresentation(text=text, source_format="txt"))
        assert [item.content for item in result.candidates] == ["a" * 10, "a" * 10]


class TestTraceabilityWithoutStructure:
    TEXT = "abcdefghijkl"

    def test_spans_are_exclusively_residual(self):
        result = segment(DocumentRepresentation(text=self.TEXT, source_format="txt"))
        for candidate in result.candidates:
            assert candidate.content_spans
            assert all(
                span.origin is ContentSpanOrigin.RESIDUAL
                and span.element_id is None
                for span in candidate.content_spans
            )

    def test_no_reference_is_invented(self):
        result = segment(DocumentRepresentation(text=self.TEXT, source_format="txt"))
        assert all(
            candidate.represented_elements == ()
            and candidate.context_elements == ()
            for candidate in result.candidates
        )

    def test_spans_partition_each_candidate_exactly(self):
        result = segment(DocumentRepresentation(text=self.TEXT, source_format="txt"))
        for candidate in result.candidates:
            cursor = candidate.start
            for span in candidate.content_spans:
                assert span.start == cursor
                assert span.end > span.start
                cursor = span.end
            assert cursor == candidate.end


class TestTraceabilityWithStructure:
    TEXT = "First part. Second part."

    def document(self) -> DocumentRepresentation:
        return DocumentRepresentation(
            text=self.TEXT,
            document_id="doc-1",
            source_format="txt",
            elements=(
                paragraph(
                    "p1",
                    0,
                    11,
                    self.TEXT,
                    order=0,
                    level=2,
                    recognition=RecognitionType.HEURISTIC,
                    confidence=0.75,
                    uncertain=True,
                    evidence=("bullet",),
                    provenance=Provenance(provider="ext", extractor="txt-v1"),
                ),
                paragraph("p2", 12, 24, self.TEXT, order=1),
            ),
        )

    def test_reliable_elements_produce_document_element_spans(self):
        result = segment(self.document(), max_characters=12)
        assert result.candidates[0].content == "First part. "
        assert [
            (span.start, span.end, span.origin, span.element_id)
            for span in result.candidates[0].content_spans
        ] == [(0, 11, ContentSpanOrigin.DOCUMENT_ELEMENT, "p1"), (11, 12, ContentSpanOrigin.RESIDUAL, None)]

    def test_represented_references_preserve_metadata(self):
        result = segment(self.document(), max_characters=12)
        reference = result.candidates[0].represented_elements[0]
        element = self.document().elements[0]
        assert reference.element_id == "p1"
        assert reference.element_type is element.element_type
        assert reference.level == 2
        assert reference.recognition is RecognitionType.HEURISTIC
        assert reference.confidence == 0.75
        assert reference.uncertain is True
        assert reference.evidence == ("bullet",)
        assert reference.provenance == element.provenance
        assert reference.context_roles == ()
        assert reference.context_text is None

    def test_element_split_between_chunks_is_referenced_in_each(self):
        text = "ABCDEFGHIJ"
        document = DocumentRepresentation(
            text=text,
            source_format="txt",
            elements=(paragraph("p1", 0, 10, text),),
        )
        result = segment(document, max_characters=4)
        assert len(result.candidates) == 3
        assert all(
            [reference.element_id for reference in candidate.represented_elements]
            == ["p1"]
            for candidate in result.candidates
        )

    def test_element_without_positions_is_never_referenced(self):
        document = DocumentRepresentation(
            text=self.TEXT,
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="unlocated",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="First part.",
                    order=0,
                ),
            ),
        )
        result = segment(document, max_characters=12)
        assert all(
            candidate.represented_elements == ()
            and candidate.context_elements == ()
            for candidate in result.candidates
        )

    def test_unreliable_positions_are_not_attributed(self):
        document = DocumentRepresentation(
            text=self.TEXT,
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="Different content",
                    order=0,
                    start=0,
                    end=11,
                ),
            ),
        )
        result = segment(document, max_characters=24)
        assert result.candidates[0].represented_elements == ()
        assert all(
            span.origin is ContentSpanOrigin.RESIDUAL
            for span in result.candidates[0].content_spans
        )

    def test_container_and_descendant_are_never_counted_twice(self):
        text = "para one para two"
        document = DocumentRepresentation(
            text=text,
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="root",
                    element_type=DocumentElementType.DOCUMENT,
                    content=text,
                    order=0,
                    start=0,
                    end=17,
                    child_ids=("p1", "p2"),
                ),
                paragraph("p1", 0, 8, text, order=1, parent_id="root"),
                paragraph("p2", 9, 17, text, order=2, parent_id="root"),
            ),
        )
        result = segment(document, max_characters=9)
        total = 0
        for candidate in result.candidates:
            cursor = candidate.start
            element_ids: list[str] = []
            for span in candidate.content_spans:
                assert span.start == cursor
                cursor = span.end
                if span.origin is ContentSpanOrigin.DOCUMENT_ELEMENT:
                    element_ids.append(span.element_id)
            assert cursor == candidate.end
            total += candidate.character_count
            assert len(element_ids) == len(set(element_ids))
        assert total == len(text)
        first = result.candidates[0]
        assert [ref.element_id for ref in first.represented_elements][:2] == [
            "p1",
            "root",
        ]

    def test_ancestor_not_represented_becomes_context(self):
        text = "ABCDEFGHIJ"
        document = DocumentRepresentation(
            text=text,
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="root",
                    element_type=DocumentElementType.SECTION,
                    content="",
                    order=0,
                    start=0,
                    end=10,
                    child_ids=("p1",),
                ),
                paragraph("p1", 0, 10, text, order=1, parent_id="root"),
            ),
        )
        result = segment(document, max_characters=10)
        candidate = result.candidates[0]
        assert [ref.element_id for ref in candidate.represented_elements] == ["p1"]
        assert [ref.element_id for ref in candidate.context_elements] == ["root"]
        context = candidate.context_elements[0]
        assert context.context_roles == (ContextRole.EXPLICIT_ANCESTOR,)
        assert context.context_text is None
        assert "root" not in candidate.content


class TestDeterminismIsolationImmutability:
    TEXT = "Alpha one. Beta two! Gamma three?"

    def test_identical_runs_produce_identical_candidates(self):
        document = DocumentRepresentation(text=self.TEXT, source_format="txt")
        first = segment(document, max_characters=12, overlap=3, window=4)
        second = segment(document, max_characters=12, overlap=3, window=4)
        assert first == second

    def test_input_document_is_not_modified(self):
        document = DocumentRepresentation(
            text=self.TEXT,
            source_format="txt",
            elements=(paragraph("p1", 0, 10, self.TEXT),),
        )
        before = copy.deepcopy(document)
        segment(document, max_characters=7, overlap=2)
        assert document == before

    def test_two_documents_do_not_share_state(self):
        first = DocumentRepresentation(text="AAAA. BBBB.", source_format="txt")
        second = DocumentRepresentation(text="CCCC. DDDD.", source_format="txt")
        first_result = segment(first, max_characters=6)
        second_result = segment(second, max_characters=6)
        assert all("A" in item.content or "." in item.content for item in first_result.candidates)
        assert all("C" in item.content or "." in item.content for item in second_result.candidates)

    def test_unit_ids_stay_empty(self):
        result = segment(DocumentRepresentation(text=self.TEXT, source_format="txt"))
        assert all(candidate.unit_ids == () for candidate in result.candidates)
