"""Tests de détection des frontières (contrat 5 et 11.17)."""

from __future__ import annotations

import inspect

import pytest

from app.modules.chunking.components.boundary_detector import BoundaryDetector
from app.modules.chunking.components.hierarchy_builder import HierarchyBuilder
from app.modules.chunking.components.structural_unit_builder import (
    StructuralUnitBuilder,
)
from app.modules.chunking.exceptions import DocumentStructureError
from app.modules.chunking.models.structure import (
    BOUNDARY_PRIORITIES,
    BoundaryDisposition,
    BoundaryKind,
    DocumentStructure,
    StructuralUnit,
    StructuralUnitKind,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
)


def document(text: str, *elements: DocumentElement) -> DocumentRepresentation:
    return DocumentRepresentation(
        text=text,
        source_format="txt",
        elements=tuple(elements),
    )


def detect(document_: DocumentRepresentation):
    structure = HierarchyBuilder().build(document_).structure
    units = StructuralUnitBuilder().build(document_, structure).units
    return structure, units, BoundaryDetector().detect(document_, structure, units)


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
    )


class TestCoverage:
    def test_one_boundary_per_consecutive_textual_pair(self):
        text = "AAA\n\nBBB\n\nCCC"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3, order=0)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=5, end=8, order=1)
        p3 = element("p3", DocumentElementType.PARAGRAPH, "CCC", start=10, end=13, order=2)
        _, _, result = detect(document(text, p1, p2, p3))
        assert len(result.boundaries) == 2

    def test_boundary_position_is_right_unit_start(self):
        text = "AAA\n\nBBB"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=5, end=8, order=1)
        _, units, result = detect(document(text, p1, p2))
        boundary = result.boundaries[0]
        right = next(unit for unit in units if unit.unit_id == boundary.right_unit_id)
        assert boundary.position == right.start == 5
        assert boundary.left_unit_id != boundary.right_unit_id

    def test_single_unit_has_no_boundary(self):
        text = "AAA"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3)
        _, _, result = detect(document(text, p1))
        assert result.boundaries == ()

    def test_no_unit_has_no_boundary(self):
        _, _, result = detect(document("",))
        assert result.boundaries == ()


class TestSectionBoundaries:
    def test_heading_imposes_mandatory_boundary(self):
        text = "AAA\n\nTitre\n\nBBB"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3, order=0)
        heading = element(
            "h1", DocumentElementType.HEADING, "Titre", start=5, end=10, order=1, level=1
        )
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=12, end=15, order=2)
        _, _, result = detect(document(text, p1, heading, p2))
        boundary = next(
            item
            for item in result.boundaries
            if item.right_unit_id.startswith("element:h1")
        )
        assert boundary.disposition is BoundaryDisposition.MANDATORY
        assert boundary.kind is BoundaryKind.SECTION
        assert boundary.priority == 1
        assert boundary.reason_code == "HEADING_SECTION_START"

    def test_heading_without_level_still_mandatory(self):
        text = "AAA\n\nTitre\n\nBBB"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3, order=0)
        heading = element(
            "h1", DocumentElementType.HEADING, "Titre", start=5, end=10, order=1
        )
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=12, end=15, order=2)
        _, _, result = detect(document(text, p1, heading, p2))
        boundary = next(
            item
            for item in result.boundaries
            if item.right_unit_id.startswith("element:h1")
        )
        assert boundary.disposition is BoundaryDisposition.MANDATORY
        assert boundary.kind is BoundaryKind.SECTION

    def test_heading_and_first_paragraph_are_forbidden_to_split(self):
        text = "Titre\n\nCorps"
        heading = element(
            "h1", DocumentElementType.HEADING, "Titre", start=0, end=5, order=0, level=1
        )
        paragraph = element(
            "p1", DocumentElementType.PARAGRAPH, "Corps", start=7, end=12, order=1
        )
        _, units, result = detect(document(text, heading, paragraph))
        assert len(result.boundaries) == 1
        boundary = result.boundaries[0]
        assert boundary.disposition is BoundaryDisposition.FORBIDDEN
        members = [unit for unit in units if unit.indivisible_group_id]
        assert len(members) == 2
        assert len({unit.indivisible_group_id for unit in members}) == 1


class TestInternalBoundaries:
    def test_paragraph_boundary_is_permitted(self):
        text = "AAA\n\nBBB"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=5, end=8, order=1)
        _, _, result = detect(document(text, p1, p2))
        boundary = result.boundaries[0]
        assert boundary.disposition is BoundaryDisposition.PERMITTED
        assert boundary.kind is BoundaryKind.PARAGRAPH
        assert boundary.priority == 2

    def test_list_item_group_boundaries(self):
        text = "A\nB"
        listing = element(
            "l1",
            DocumentElementType.LIST,
            "",
            start=0,
            end=3,
            child_ids=("li1", "li2"),
        )
        li1 = element(
            "li1",
            DocumentElementType.LIST_ITEM,
            "A",
            start=0,
            end=1,
            order=1,
            parent_id="l1",
        )
        li2 = element(
            "li2",
            DocumentElementType.LIST_ITEM,
            "B",
            start=2,
            end=3,
            order=2,
            parent_id="l1",
        )
        _, _, result = detect(document(text, listing, li1, li2))
        boundary = result.boundaries[0]
        assert boundary.disposition is BoundaryDisposition.PERMITTED
        assert boundary.kind is BoundaryKind.LIST_GROUP

    def test_table_row_boundaries(self):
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
        _, _, result = detect(document(text, table, r1, r2))
        boundary = result.boundaries[0]
        assert boundary.disposition is BoundaryDisposition.PERMITTED
        assert boundary.kind is BoundaryKind.TABLE_ROW

    def test_page_break_boundary_is_permitted(self):
        text = "aaa\nPage 2\nbbb"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "aaa", start=0, end=3)
        page_break = element(
            "pb", DocumentElementType.PAGE_BREAK, "Page 2", start=4, end=10, order=1
        )
        p2 = element("p2", DocumentElementType.PARAGRAPH, "bbb", start=11, end=14, order=2)
        _, _, result = detect(document(text, p1, page_break, p2))
        page_boundaries = [
            item
            for item in result.boundaries
            if item.kind is BoundaryKind.PAGE_BREAK
        ]
        assert page_boundaries
        assert all(
            item.disposition is BoundaryDisposition.PERMITTED
            for item in page_boundaries
        )

    def test_residual_transition_is_permitted(self):
        text = "XXX AAA"
        paragraph = element(
            "p1", DocumentElementType.PARAGRAPH, "AAA", start=4, end=7
        )
        _, units, result = detect(document(text, paragraph))
        assert any(unit.kind is StructuralUnitKind.RESIDUAL for unit in units)
        boundary = result.boundaries[0]
        assert boundary.disposition is BoundaryDisposition.PERMITTED
        assert boundary.kind is BoundaryKind.RESIDUAL_TRANSITION


class TestGroupIntegrity:
    def test_non_contiguous_group_members_are_blocking(self):
        text = "aa bb"
        document_ = document(text)
        units = (
            StructuralUnit(
                unit_id="a",
                kind=StructuralUnitKind.PARAGRAPH,
                start=0,
                end=2,
                order=0,
                indivisible_group_id="g",
            ),
            StructuralUnit(
                unit_id="b",
                kind=StructuralUnitKind.PARAGRAPH,
                start=3,
                end=4,
                order=1,
            ),
            StructuralUnit(
                unit_id="c",
                kind=StructuralUnitKind.PARAGRAPH,
                start=4,
                end=5,
                order=2,
                indivisible_group_id="g",
            ),
        )
        structure = DocumentStructure((), (), (), (), (), (), ())
        with pytest.raises(DocumentStructureError) as error:
            BoundaryDetector().detect(document_, structure, units)
        assert any(
            diagnostic.code == "BOUNDARY_GROUP_MISMATCH"
            for diagnostic in error.value.diagnostics
        )

    def test_overlapping_units_produce_invalid_position(self):
        text = "aabb"
        document_ = document(text)
        units = (
            StructuralUnit(
                unit_id="a",
                kind=StructuralUnitKind.PARAGRAPH,
                start=0,
                end=3,
                order=0,
            ),
            StructuralUnit(
                unit_id="b",
                kind=StructuralUnitKind.PARAGRAPH,
                start=2,
                end=4,
                order=1,
            ),
        )
        structure = DocumentStructure((), (), (), (), (), (), ())
        with pytest.raises(DocumentStructureError) as error:
            BoundaryDetector().detect(document_, structure, units)
        assert any(
            diagnostic.code == "BOUNDARY_POSITION_INVALID"
            for diagnostic in error.value.diagnostics
        )


class TestInterface:
    def test_detector_receives_no_configuration(self):
        parameters = inspect.signature(BoundaryDetector.detect).parameters
        assert "configuration" not in parameters

    def test_priorities_are_fixed(self):
        assert BOUNDARY_PRIORITIES[BoundaryKind.SECTION] == 1
        assert BOUNDARY_PRIORITIES[BoundaryKind.PARAGRAPH] == 2
        assert BOUNDARY_PRIORITIES[BoundaryKind.ADJACENCY] == 3

    def test_boundary_element_ids_are_deduplicated(self):
        text = "AAA\n\nBBB"
        p1 = element("p1", DocumentElementType.PARAGRAPH, "AAA", start=0, end=3)
        p2 = element("p2", DocumentElementType.PARAGRAPH, "BBB", start=5, end=8, order=1)
        _, _, result = detect(document(text, p1, p2))
        ids = result.boundaries[0].element_ids
        assert len(ids) == len(set(ids))
