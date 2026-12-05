"""Tests d'assemblage, de mesure et d'attribution des séparateurs (contrat 6, 7)."""

from __future__ import annotations

from app.modules.chunking.components.boundary_detector import BoundaryDetector
from app.modules.chunking.components.chunk_assembler import ChunkAssembler
from app.modules.chunking.components.hierarchy_builder import HierarchyBuilder
from app.modules.chunking.components.structural_unit_builder import (
    StructuralUnitBuilder,
)
from app.modules.chunking.models.chunk import ContentSpanOrigin, ContextRole
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.diagnostics import DiagnosticSeverity
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    ResourceReference,
)


def document(text: str, *elements: DocumentElement) -> DocumentRepresentation:
    return DocumentRepresentation(
        text=text,
        source_format="txt",
        elements=tuple(elements),
    )


def assemble(document_: DocumentRepresentation, max_characters: int):
    structure = HierarchyBuilder().build(document_).structure
    units = StructuralUnitBuilder().build(document_, structure).units
    boundaries = BoundaryDetector().detect(document_, structure, units)
    return ChunkAssembler().assemble(
        document_,
        structure,
        units,
        boundaries.boundaries,
        ChunkingConfiguration(max_characters=max_characters),
    )


def element(
    element_id: str,
    element_type: DocumentElementType,
    content: str,
    *,
    start: int,
    end: int,
    order: int = 0,
    level: int | None = None,
    parent_id: str | None = None,
    child_ids: tuple[str, ...] = (),
    resource: ResourceReference | None = None,
) -> DocumentElement:
    return DocumentElement(
        element_id=element_id,
        element_type=element_type,
        content=content,
        order=order,
        start=start,
        end=end,
        level=level,
        parent_id=parent_id,
        child_ids=child_ids,
        resource=resource,
    )


def assert_exact_partition(document_: DocumentRepresentation, candidates) -> None:
    assert candidates
    cursor = 0
    for candidate in candidates:
        assert candidate.start == cursor
        assert candidate.end > candidate.start
        assert candidate.content == document_.text[candidate.start : candidate.end]
        assert candidate.character_count == len(candidate.content)
        cursor = candidate.end
    assert cursor == len(document_.text)


class TestPartition:
    def test_single_chunk_when_everything_fits(self):
        text = "AAA\n\nBBB\n\nCCC"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=5, end=8, order=1)
        p3 = element("p3", DocumentElementType.PARAGRAPH, "CCC", start=10, end=13, order=2)
        result = assemble(document(text, p1, p2, p3), 100)
        assert len(result.candidates) == 1
        assert result.candidates[0].content == text
        assert_exact_partition(document(text, p1, p2, p3), result.candidates)

    def test_greedy_left_to_right_with_limit(self):
        text = "AAA\n\nBBB\n\nCCC"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=5, end=8, order=1)
        p3 = element("p3", DocumentElementType.PARAGRAPH, "CCC", start=10, end=13, order=2)
        document_ = document(text, p1, p2, p3)
        result = assemble(document_, 3)
        assert [(c.start, c.end) for c in result.candidates] == [
            (0, 5),
            (5, 10),
            (10, 13),
        ]
        assert_exact_partition(document_, result.candidates)

    def test_exact_limit_is_accepted(self):
        text = "12345"
        p1 = element("p1", DocumentElementType.PARAGRAPH, text, start=0, end=5)
        document_ = document(text, p1)
        result = assemble(document_, 5)
        assert len(result.candidates) == 1
        assert result.candidates[0].character_count == 5
        assert result.diagnostics == ()

    def test_no_empty_chunk_and_no_unit_skip(self):
        text = "AAA\n\nBBB\n\nCCC"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=5, end=8, order=1)
        p3 = element("p3", DocumentElementType.PARAGRAPH, "CCC", start=10, end=13, order=2)
        document_ = document(text, p1, p2, p3)
        result = assemble(document_, 2)
        assert all(candidate.content.strip() for candidate in result.candidates)
        used = [unit_id for candidate in result.candidates for unit_id in candidate.unit_ids]
        assert len(used) == len(set(used))

    def test_unicode_measurement_uses_code_points(self):
        text = "ééé\n\n漢字"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "ééé", start=0, end=3)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "漢字", start=5, end=7, order=1)
        document_ = document(text, p1, p2)
        result = assemble(document_, 3)
        assert [c.character_count for c in result.candidates] == [5, 2]
        assert all(c.character_count == len(c.content) for c in result.candidates)


class TestSeparators:
    def test_separators_between_units_go_to_left_chunk(self):
        text = "AAA\n\nBBB"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=5, end=8, order=1)
        result = assemble(document(text, p1, p2), 3)
        assert result.candidates[0].content == "AAA\n\n"
        assert result.candidates[1].content == "BBB"

    def test_leading_and_trailing_separators_are_preserved(self):
        text = "\nAAA\n\n"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=1, end=4)
        document_ = document(text, p1)
        result = assemble(document_, 100)
        assert len(result.candidates) == 1
        assert result.candidates[0].content == text
        assert result.candidates[0].start == 0
        assert result.candidates[0].end == len(text)

    def test_leading_separators_do_not_create_separate_chunk_with_oversized_unit(self):
        text = "\n\n0123456789"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "0123456789", start=2, end=12)
        document_ = document(text, p1)
        result = assemble(document_, 5)
        assert len(result.candidates) == 1
        assert result.candidates[0].content == text
        assert len(result.diagnostics) == 1
        assert result.diagnostics[0].code == "OVERSIZED_INDIVISIBLE_UNIT"

    def test_separator_spans_have_separator_origin(self):
        text = "AAA\n\nBBB"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=5, end=8, order=1)
        document_ = document(text, p1, p2)
        result = assemble(document_, 100)
        spans = result.candidates[0].content_spans
        separator = [s for s in spans if s.origin is ContentSpanOrigin.SEPARATOR]
        assert len(separator) == 1
        assert (separator[0].start, separator[0].end) == (3, 5)

    def test_residual_span_keeps_residual_origin_even_with_whitespace(self):
        text = "XX AAA"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=3, end=6)
        result = assemble(document(text, p1), 100)
        spans = result.candidates[0].content_spans
        residual = [s for s in spans if s.origin is ContentSpanOrigin.RESIDUAL]
        assert len(residual) == 1
        assert (residual[0].start, residual[0].end) == (0, 3)

    def test_spans_partition_the_chunk(self):
        text = "AAA\n\nBBB"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=5, end=8, order=1)
        result = assemble(document(text, p1, p2), 100)
        candidate = result.candidates[0]
        cursor = candidate.start
        for span in candidate.content_spans:
            assert span.start == cursor
            assert span.end > span.start
            cursor = span.end
        assert cursor == candidate.end


class TestSizeAndGroups:
    def test_oversized_indivisible_unit_gets_dedicated_chunk_and_warning(self):
        text = "0123456789"
        p1 = element("p1", DocumentElementType.PARAGRAPH, text, start=0, end=10)
        result = assemble(document(text, p1), 5)
        assert len(result.candidates) == 1
        assert result.candidates[0].content == text
        assert len(result.diagnostics) == 1
        warning = result.diagnostics[0]
        assert warning.code == "OVERSIZED_INDIVISIBLE_UNIT"
        assert warning.severity is DiagnosticSeverity.WARNING
        details = dict(warning.details)
        assert details["measured_characters"] == 10
        assert details["max_characters"] == 5
        assert details["excess_characters"] == 5

    def test_group_fits_alone_but_not_current_chunk_closes_without_warning(self):
        text = "AAA\n\nBBBBB"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBBBB", start=5, end=10, order=1)
        document_ = document(text, p1, p2)
        result = assemble(document_, 6)
        assert [(c.start, c.end) for c in result.candidates] == [(0, 5), (5, 10)]
        assert result.diagnostics == ()

    def test_heading_and_first_paragraph_form_one_indivisible_group(self):
        text = "# H\n\nA"
        heading = element(
            "h1", DocumentElementType.HEADING, "# H", start=0, end=3, level=1
        )
        paragraph = element(
            "p1", DocumentElementType.PARAGRAPH, "A", start=5, end=6, order=1
        )
        result = assemble(document(text, heading, paragraph), 3)
        assert len(result.candidates) == 1
        assert result.candidates[0].content == text
        assert len(result.diagnostics) == 1
        assert result.diagnostics[0].code == "OVERSIZED_INDIVISIBLE_UNIT"

    def test_table_rows_are_never_split(self):
        text = "a\tb\nc\td"
        table = element(
            "t1",
            DocumentElementType.TABLE,
            "",
            start=0,
            end=7,
            child_ids=("r1", "r2"),
        )
        r1 = element(
            "r1", DocumentElementType.ROW, "a\tb", start=0, end=3, order=1, parent_id="t1"
        )
        r2 = element(
            "r2", DocumentElementType.ROW, "c\td", start=4, end=7, order=2, parent_id="t1"
        )
        document_ = document(text, table, r1, r2)
        result = assemble(document_, 3)
        assert_exact_partition(document_, result.candidates)
        for candidate in result.candidates:
            for row in ("a\tb", "c\td"):
                assert row not in candidate.content or candidate.content.count(row) == 1
        assert result.candidates[0].content.startswith("a\tb")


class TestReferencesAndContext:
    def test_represented_elements_match_document_spans(self):
        text = "AAA\n\nBBB"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=5, end=8, order=1)
        result = assemble(document(text, p1, p2), 3)
        first = result.candidates[0]
        assert [ref.element_id for ref in first.represented_elements] == ["p1"]
        assert all(not ref.context_roles for ref in first.represented_elements)

    def test_heading_context_is_metadata_not_repeated_content(self):
        text = "# H\n\nA\n\nB"
        heading = element(
            "h1", DocumentElementType.HEADING, "# H", start=0, end=3, level=1
        )
        p1 = element("p1", DocumentElementType.PARAGRAPH, "A", start=5, end=6, order=1)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "B", start=8, end=9, order=2)
        document_ = document(text, heading, p1, p2)
        result = assemble(document_, 6)
        assert len(result.candidates) == 2
        second = result.candidates[1]
        assert second.content == "B"
        roles = {
            reference.element_id: reference.context_roles
            for reference in second.context_elements
        }
        assert ContextRole.HEADING_CONTEXT in roles["h1"]
        assert all(
            reference.element_id != "h1"
            for reference in second.represented_elements
        )
        context_text = {
            reference.element_id: reference.context_text
            for reference in second.context_elements
        }
        assert context_text["h1"] == "# H"

    def test_parent_container_is_contextual_reference(self):
        text = "AAA"
        section = element(
            "s1",
            DocumentElementType.SECTION,
            "",
            start=0,
            end=3,
            child_ids=("p1",),
        )
        paragraph = element(
            "p1",
            DocumentElementType.PARAGRAPH,
            "AAA",
            start=0,
            end=3,
            parent_id="s1",
        )
        result = assemble(document(text, section, paragraph), 100)
        references = {
            reference.element_id: reference.context_roles
            for reference in result.candidates[0].context_elements
        }
        assert ContextRole.EXPLICIT_ANCESTOR in references["s1"]

    def test_associated_resource_stays_out_of_content(self):
        text = "Légende"
        resource = ResourceReference(identifier="img1")
        image = element(
            "img1",
            DocumentElementType.IMAGE,
            "",
            start=0,
            end=0,
            child_ids=("cap",),
            resource=resource,
        )
        caption = element(
            "cap",
            DocumentElementType.CAPTION,
            "Légende",
            start=0,
            end=7,
            parent_id="img1",
            resource=resource,
        )
        document_ = document(text, image, caption)
        document_ = DocumentRepresentation(
            text=text,
            source_format="txt",
            elements=document_.elements,
            resources=(resource,),
        )
        result = assemble(document_, 100)
        assert len(result.candidates) == 1
        candidate = result.candidates[0]
        assert candidate.content == text
        roles = {
            reference.element_id: reference.context_roles
            for reference in candidate.context_elements
        }
        assert ContextRole.ASSOCIATED_RESOURCE in roles["img1"]
        assert all(
            reference.element_id != "img1"
            for reference in candidate.represented_elements
        )
