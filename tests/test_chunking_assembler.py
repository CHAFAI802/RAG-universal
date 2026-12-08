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


import pytest

from app.modules.chunking.exceptions import SegmentationIntegrityError
from app.modules.chunking.models.structure import (
    BoundaryCandidate,
    BoundaryDisposition,
    BoundaryKind,
    StructuralUnit,
    StructuralUnitKind,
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

    def test_oversized_heading_group_after_previous_unit_stays_intact(self):
        text = "AAA\n\n# H\n\nB"

        previous = element(
            "p0",
            DocumentElementType.PARAGRAPH,
            "AAA",
            start=0,
            end=3,
            order=0,
        )
        heading = element(
            "h1",
            DocumentElementType.HEADING,
            "# H",
            start=5,
            end=8,
            order=1,
            level=1,
        )
        paragraph = element(
            "p1",
            DocumentElementType.PARAGRAPH,
            "B",
            start=10,
            end=11,
            order=2,
        )

        result = assemble(
            document(text, previous, heading, paragraph),
            5,
        )

        assert [candidate.content for candidate in result.candidates] == [
            "AAA\n\n",
            "# H\n\nB",
        ]

        assert len(result.diagnostics) == 1
        diagnostic = result.diagnostics[0]
        assert diagnostic.code == "OVERSIZED_INDIVISIBLE_UNIT"
        assert diagnostic.severity is DiagnosticSeverity.WARNING

        details = dict(diagnostic.details)
        assert details["measured_characters"] == 6
        assert details["max_characters"] == 5
        assert details["excess_characters"] == 1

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


def table_document(rows) -> DocumentRepresentation:
    """Construit un TABLE → ROW → CELL à partir de lignes de contenus de cellules."""

    pieces: list[str] = []
    cell_specs: list[tuple[str, str, int, int, str, int]] = []
    row_specs: list[tuple[str, int, int, tuple[str, ...]]] = []
    cursor = 0
    for row_index, cells in enumerate(rows):
        if row_index:
            pieces.append("\n")
            cursor += 1
        row_start = cursor
        row_id = f"r{row_index}"
        cell_ids: list[str] = []
        for cell_index, content in enumerate(cells):
            if cell_index:
                pieces.append("\t")
                cursor += 1
            cell_id = f"r{row_index}c{cell_index}"
            start = cursor
            pieces.append(content)
            cursor += len(content)
            cell_specs.append(
                (cell_id, content, start, cursor, row_id, cell_index)
            )
            cell_ids.append(cell_id)
        row_specs.append((row_id, row_start, cursor, tuple(cell_ids)))

    text = "".join(pieces)
    elements = [
        DocumentElement(
            element_id="t1",
            element_type=DocumentElementType.TABLE,
            content="",
            order=0,
            start=0,
            end=len(text),
            child_ids=tuple(row[0] for row in row_specs),
        )
    ]
    for row_index, (row_id, start, end, cell_ids) in enumerate(row_specs):
        elements.append(
            DocumentElement(
                element_id=row_id,
                element_type=DocumentElementType.ROW,
                content=text[start:end],
                order=row_index + 1,
                start=start,
                end=end,
                parent_id="t1",
                child_ids=cell_ids,
            )
        )
    for cell_id, content, start, end, row_id, cell_index in cell_specs:
        elements.append(
            DocumentElement(
                element_id=cell_id,
                element_type=DocumentElementType.CELL,
                content=content,
                order=cell_index,
                start=start,
                end=end,
                parent_id=row_id,
            )
        )
    return document(text, *elements)


def cells_of(document_: DocumentRepresentation) -> list[DocumentElement]:
    return [
        element
        for element in document_.elements
        if element.element_type is DocumentElementType.CELL
    ]


def assert_table_preserved(document_: DocumentRepresentation, candidate) -> None:
    by_id = {element.element_id: element for element in document_.elements}
    references = {
        reference.element_id: reference
        for reference in (
            *candidate.represented_elements,
            *candidate.context_elements,
        )
    }
    assert len(references) == (
        len(candidate.represented_elements) + len(candidate.context_elements)
    ), "un élément ne peut pas être à la fois représenté et contextuel"
    assert candidate.content == document_.text[candidate.start : candidate.end]

    expected = cells_of(document_)
    for element in expected:
        assert element.element_id in references
    for element in document_.elements:
        if element.element_type in {
            DocumentElementType.TABLE,
            DocumentElementType.ROW,
        }:
            assert element.element_id in references

    empty_ids = {
        element.element_id
        for element in expected
        if element.start is not None
        and element.end is not None
        and element.start == element.end
    }
    context_ids = {
        reference.element_id for reference in candidate.context_elements
    }
    assert empty_ids <= context_ids
    assert all(
        reference.context_roles
        for reference in candidate.context_elements
    )

    cursor = candidate.start
    for span in candidate.content_spans:
        assert span.start == cursor
        assert span.end > span.start, "aucun span de longueur nulle"
        if span.origin is ContentSpanOrigin.DOCUMENT_ELEMENT:
            assert span.element_id not in empty_ids
        cursor = span.end
    assert cursor == candidate.end

    for reference in references.values():
        element = by_id[reference.element_id]
        assert (
            reference.start,
            reference.end,
            reference.order,
            reference.parent_id,
            reference.child_ids,
        ) == (
            element.start,
            element.end,
            element.order,
            element.parent_id,
            element.child_ids,
        )

    ordered_cells = sorted(
        (references[element.element_id] for element in expected),
        key=lambda reference: (reference.start, reference.order),
    )
    assert [
        reference.element_id for reference in ordered_cells
    ] == [element.element_id for element in expected]


class TestEmptyTableCells:
    def test_textual_cells_only(self):
        document_ = table_document([["a", "b"], ["c", "d"]])
        result = assemble(document_, 1000)
        assert len(result.candidates) == 1
        assert_table_preserved(document_, result.candidates[0])

    def test_one_empty_cell_between_textual_cells(self):
        document_ = table_document([["a", "", "c"]])
        result = assemble(document_, 1000)
        assert len(result.candidates) == 1
        assert_table_preserved(document_, result.candidates[0])
        assert {
            reference.element_id
            for reference in result.candidates[0].context_elements
        } >= {"r0c1"}

    def test_consecutive_empty_cells(self):
        document_ = table_document([["a", "", "", "d"]])
        result = assemble(document_, 1000)
        assert len(result.candidates) == 1
        assert_table_preserved(document_, result.candidates[0])
        assert {
            reference.element_id
            for reference in result.candidates[0].context_elements
        } >= {"r0c1", "r0c2"}

    def test_empty_cells_at_row_edges(self):
        document_ = table_document([["", "a"], ["b", ""]])
        result = assemble(document_, 1000)
        assert len(result.candidates) == 1
        assert_table_preserved(document_, result.candidates[0])
        assert {
            reference.element_id
            for reference in result.candidates[0].context_elements
        } >= {"r0c0", "r1c1"}

    def test_multiple_rows_with_empty_cells(self):
        document_ = table_document([["a", "", "c"], ["", "d", ""]])
        result = assemble(document_, 1000)
        assert len(result.candidates) == 1
        assert_table_preserved(document_, result.candidates[0])

    def test_nested_table_keeps_empty_cell(self):
        text = "a\tx\t\ty"
        elements = (
            element(
                "t1",
                DocumentElementType.TABLE,
                "",
                start=0,
                end=6,
                child_ids=("r1",),
            ),
            element(
                "r1",
                DocumentElementType.ROW,
                text,
                start=0,
                end=6,
                order=1,
                parent_id="t1",
                child_ids=("c1", "c2"),
            ),
            element(
                "c1",
                DocumentElementType.CELL,
                "a",
                start=0,
                end=1,
                parent_id="r1",
            ),
            element(
                "c2",
                DocumentElementType.CELL,
                "x\t\ty",
                start=2,
                end=6,
                parent_id="r1",
                child_ids=("t2",),
            ),
            element(
                "t2",
                DocumentElementType.TABLE,
                "",
                start=2,
                end=6,
                parent_id="c2",
                child_ids=("r2",),
            ),
            element(
                "r2",
                DocumentElementType.ROW,
                "x\t\ty",
                start=2,
                end=6,
                order=1,
                parent_id="t2",
                child_ids=("n1", "n2", "n3"),
            ),
            element(
                "n1",
                DocumentElementType.CELL,
                "x",
                start=2,
                end=3,
                parent_id="r2",
            ),
            element(
                "n2",
                DocumentElementType.CELL,
                "",
                start=4,
                end=4,
                parent_id="r2",
            ),
            element(
                "n3",
                DocumentElementType.CELL,
                "y",
                start=5,
                end=6,
                parent_id="r2",
            ),
        )
        document_ = document(text, *elements)
        result = assemble(document_, 1000)
        assert len(result.candidates) == 1
        candidate = result.candidates[0]
        assert_table_preserved(document_, candidate)
        assert "n2" in {
            reference.element_id for reference in candidate.context_elements
        }


class TestPermittedBoundaries:
    def _prepare(self):
        text = "AAA\n\nBBBBB"

        units = [
            StructuralUnit(
                unit_id="unit-1",
                kind=StructuralUnitKind.PARAGRAPH,
                start=0,
                end=3,
                order=0,
            ),
            StructuralUnit(
                unit_id="unit-2",
                kind=StructuralUnitKind.PARAGRAPH,
                start=5,
                end=10,
                order=1,
            ),
        ]

        assembler = ChunkAssembler()
        assembler._text = text
        assembler._configuration = ChunkingConfiguration(
            max_characters=6
        )

        groups = assembler._groups(units)

        boundary = BoundaryCandidate(
            position=5,
            left_unit_id="unit-1",
            right_unit_id="unit-2",
            kind=BoundaryKind.ADJACENCY,
            disposition=BoundaryDisposition.FORBIDDEN,
            priority=3,
            reason_code="test_boundary",
        )

        return assembler, groups, boundary

    def test_size_limit_rejects_forbidden_boundary(self):
        assembler, groups, boundary = self._prepare()

        with pytest.raises(SegmentationIntegrityError) as exc_info:
            assembler._chunk_starts(
                groups,
                {("unit-1", "unit-2"): boundary},
            )

        assert exc_info.value.diagnostics[0].code == (
            "STRUCTURAL_BOUNDARY_VIOLATION"
        )

    def test_size_limit_rejects_missing_boundary(self):
        assembler, groups, _ = self._prepare()

        with pytest.raises(SegmentationIntegrityError) as exc_info:
            assembler._chunk_starts(groups, {})

        assert exc_info.value.diagnostics[0].code == (
            "BOUNDARY_COVERAGE_INCOMPLETE"
        )
