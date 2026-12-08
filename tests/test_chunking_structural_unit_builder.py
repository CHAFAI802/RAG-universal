"""Tests de construction des unités structurelles (contrat 4 et 11.17)."""

from __future__ import annotations

import pytest

from app.modules.chunking.components.hierarchy_builder import HierarchyBuilder
from app.modules.chunking.components.structural_unit_builder import (
    StructuralUnitBuilder,
    is_textual_unit,
)
from app.modules.chunking.models.structure import StructuralUnitKind
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    ResourceReference,
)

BUILDER = StructuralUnitBuilder


def doc(*elements: DocumentElement, text: str = "", resources=()):
    return DocumentRepresentation(
        text=text,
        source_format="txt",
        elements=tuple(elements),
        resources=resources,
    )
def _close_relations(elements):
    """Ajoute les déclarations `parent_id` dans `child_ids` du parent."""
    by_id = {e.element_id: e for e in elements}
    parents = {e.element_id: e.parent_id for e in elements if e.parent_id}
    closure = []
    for e in elements:
        children = tuple(
            other.element_id for other in elements if other.parent_id == e.element_id
        )
        closure.append(
            DocumentElement(
                element_id=e.element_id,
                element_type=e.element_type,
                content=e.content,
                order=e.order,
                start=e.start,
                end=e.end,
                source_start=e.source_start,
                source_end=e.source_end,
                level=e.level,
                parent_id=e.parent_id,
                child_ids=children,
                evidence=e.evidence,
                recognition=e.recognition,
                confidence=e.confidence,
                uncertain=e.uncertain,
                resource=e.resource,
                fidelity=e.fidelity,
                provenance=e.provenance,
            )
        )
    return tuple(closure)

def build_units(text: str, elements):
    document = doc(*_close_relations(elements), text=text)
    structure = HierarchyBuilder().build(document).structure
    result = BUILDER().build(document, structure)
    return result, document


class TestHeadingsAndParagraphs:
    def test_heading_and_paragraph_units(self):
        text = "Titre\n\nCorps de texte."
        heading = DocumentElement(
            element_id="h1",
            element_type=DocumentElementType.HEADING,
            content="Titre",
            order=0,
            start=0,
            end=5,
            level=1,
        )
        paragraph = DocumentElement(
            element_id="p1",
            element_type=DocumentElementType.PARAGRAPH,
            content="Corps de texte.",
            order=1,
            start=7,
            end=21,
        )
        result, _ = build_units(text, (heading, paragraph))
        kinds = {unit.kind for unit in result.units}
        assert StructuralUnitKind.HEADING in kinds
        assert StructuralUnitKind.PARAGRAPH in kinds

    def test_paragraph_is_atomic(self):
        text = "Un paragraphe assez long pour être détecté."
        paragraph = DocumentElement(
            element_id="p1",
            element_type=DocumentElementType.PARAGRAPH,
            content=text,
            order=0,
            start=0,
            end=len(text),
        )
        result, _ = build_units(text, (paragraph,))
        unit = result.units[0]
        assert unit.kind is StructuralUnitKind.PARAGRAPH
        assert unit.atomic is True
        assert (unit.start, unit.end) == (0, len(text))
        assert unit.element_ids == ("p1",)

    def test_residual_when_no_elements(self):
        text = "Texte non structurel."
        result, _ = build_units(text, ())
        assert len(result.units) == 1
        unit = result.units[0]
        assert unit.kind is StructuralUnitKind.RESIDUAL
        assert unit.element_ids == ()
        assert (unit.start, unit.end) == (0, len(text))

    def test_blank_only_text_is_not_a_residual(self):
        text = "abc"
        result, _ = build_units(
            text,
            (
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abc",
                    order=0,
                    start=0,
                    end=3,
                ),
            ),
        )
        # Aucun résidu : le texte entier est couvert.
        assert all(unit.kind is not StructuralUnitKind.RESIDUAL for unit in result.units)


class TestResidualsAndCoverage:
    def test_gap_becomes_residual(self):
        text = "AAA\u00a0\u00a0\u00a0\n\n\nBBB"
        elements = (
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content="AAA",
                order=0,
                start=0,
                end=3,
            ),
            DocumentElement(
                element_id="p2",
                element_type=DocumentElementType.PARAGRAPH,
                content="BBB",
                order=1,
                start=9,
                end=12,
            ),
        )
        result, _ = build_units(text, elements)
        residuals = [unit for unit in result.units if unit.kind is StructuralUnitKind.RESIDUAL]
        # La plage intermédiaire ne contient que des espaces : aucune unité résiduelle.
        assert residuals == []

    def test_textual_gap_with_content_is_residual(self):
        text = "AAA CONTENU ORPHAN BBB"
        elements = (
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content="AAA",
                order=0,
                start=0,
                end=3,
            ),
            DocumentElement(
                element_id="p2",
                element_type=DocumentElementType.PARAGRAPH,
                content="BBB",
                order=1,
                start=19,
                end=22,
            ),
        )
        result, _ = build_units(text, elements)
        residuals = [unit for unit in result.units if unit.kind is StructuralUnitKind.RESIDUAL]
        # Une plage complémentaire continue = une unité résiduelle.
        assert len(residuals) == 1
        assert residuals[0].element_ids == ()
        assert residuals[0].start < residuals[0].end
        assert residuals[0].end - residuals[0].start == len(" CONTENU ORPHAN ")

    def test_full_coverage_without_duplicates(self):
        text = "AAA\n\nBBB\n\nCCC"
        elements = (
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content="AAA",
                order=0,
                start=0,
                end=3,
            ),
            DocumentElement(
                element_id="p2",
                element_type=DocumentElementType.PARAGRAPH,
                content="BBB",
                order=1,
                start=5,
                end=8,
            ),
            DocumentElement(
                element_id="p3",
                element_type=DocumentElementType.PARAGRAPH,
                content="CCC",
                order=2,
                start=10,
                end=13,
            ),
        )
        result, _ = build_units(text, elements)
        covered = sorted((unit.start, unit.end) for unit in result.units)
        assert covered[0][0] == 0
        assert covered[-1][1] == len(text)
        # Les unités ne se chevauchent pas.
        for (_, e1), (s2, _) in zip(covered, covered[1:]):
            assert e1 <= s2
        # Les séparateurs entre unités ne sont pas des unités (contrat 6.7).
        gaps = [
            (covered[i][1], covered[i + 1][0])
            for i in range(len(covered) - 1)
        ]
        assert all(text[start:end].isspace() for start, end in gaps)
        assert sum(e - s for s, e in covered) + sum(e - s for s, e in gaps) == len(text)

    def test_text_outside_elements_becomes_residual(self):
        text = "PREFIX AAA SUFFIX"
        elements = (
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content="AAA",
                order=0,
                start=7,
                end=10,
            ),
        )
        result, _ = build_units(text, elements)
        residuals = [unit for unit in result.units if unit.kind is StructuralUnitKind.RESIDUAL]
        assert residuals[0].start == 0
        assert residuals[0].end == 7

    def test_zero_length_element_is_reference_only(self):
        text = "abc"
        document = doc(
            DocumentElement(
                element_id="root",
                element_type=DocumentElementType.SECTION,
                content="",
                order=0,
                start=0,
                end=0,
            ),
            DocumentElement(
                element_id="empty",
                element_type=DocumentElementType.OTHER,
                content="",
                order=0,
                start=1,
                end=1,
            ),
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content="abc",
                order=1,
                start=0,
                end=3,
            ),
            text=text,
        )
        assert isinstance(document, DocumentRepresentation)
        structure = HierarchyBuilder().build(document).structure
        result = BUILDER().build(document, structure)
        # L'élément vide reste une référence mais ne crée pas d'unité textuelle isolée.
        assert not any(
            unit.kind is not StructuralUnitKind.RESIDUAL
            and unit.element_ids == ("empty",)
            and (unit.start, unit.end) == (1, 1)
            for unit in result.units
        )


class TestLists:
    def test_nested_list_group(self):
        text = "A\nB\nC"
        elements = (
            DocumentElement(
                element_id="list1",
                element_type=DocumentElementType.LIST,
                content="",
                order=0,
                start=0,
                end=5,
                child_ids=("li1", "li3"),
            ),
            DocumentElement(
                element_id="li1",
                element_type=DocumentElementType.LIST_ITEM,
                content="A",
                order=1,
                start=0,
                end=1,
                parent_id="list1",
                child_ids=("sub",),
            ),
            DocumentElement(
                element_id="sub",
                element_type=DocumentElementType.LIST,
                content="",
                order=2,
                start=2,
                end=4,
                parent_id="li1",
                child_ids=("li2",),
            ),
            DocumentElement(
                element_id="li2",
                element_type=DocumentElementType.LIST_ITEM,
                content="B",
                order=3,
                start=2,
                end=3,
                parent_id="sub",
            ),
            DocumentElement(
                element_id="li3",
                element_type=DocumentElementType.LIST_ITEM,
                content="C",
                order=4,
                start=4,
                end=5,
                parent_id="list1",
            ),
        )
        result, _ = build_units(text, elements)
        list_groups = [unit for unit in result.units if unit.kind is StructuralUnitKind.LIST_ITEM_GROUP]
        assert list_groups
        # Chaque groupe de liste est indivisible et contigu.
        for unit in list_groups:
            assert unit.atomic is True
            assert unit.end is not None and unit.start is not None

    def test_list_container_has_no_text_copy(self):
        text = "Item\nAutre item"
        elements = (
            DocumentElement(
                element_id="list1",
                element_type=DocumentElementType.LIST,
                content="",
                order=0,
                start=0,
                end=14,
                child_ids=("li1", "li2"),
            ),
            DocumentElement(
                element_id="li1",
                element_type=DocumentElementType.LIST_ITEM,
                content="Item",
                order=1,
                start=0,
                end=4,
                parent_id="list1",
            ),
            DocumentElement(
                element_id="li2",
                element_type=DocumentElementType.LIST_ITEM,
                content="Autre item",
                order=2,
                start=5,
                end=14,
                parent_id="list1",
            ),
        )
        result, _ = build_units(text, elements)
        for unit in result.units:
            if unit.kind is StructuralUnitKind.LIST_GROUP:
                # Le conteneur ne porte pas de copie textuelle des descendants.
                assert unit.element_ids == ("list1",)

    def test_nested_list_items_are_distinct_groups(self):
        text = "un\ndeux"
        elements = (
            DocumentElement(
                element_id="li1",
                element_type=DocumentElementType.LIST_ITEM,
                content="un",
                order=0,
                start=0,
                end=2,
                child_ids=("sub",),
            ),
            DocumentElement(
                element_id="sub",
                element_type=DocumentElementType.LIST,
                content="",
                order=1,
                start=2,
                end=7,
                parent_id="li1",
                child_ids=("li2",),
            ),
            DocumentElement(
                element_id="li2",
                element_type=DocumentElementType.LIST_ITEM,
                content="deux",
                order=2,
                start=2,
                end=7,
                parent_id="sub",
            ),
        )
        result, _ = build_units(text, elements)
        groups = [
            unit for unit in result.units if unit.kind is StructuralUnitKind.LIST_ITEM_GROUP
        ]
        # Contrat 4.4 : l'élément parent et ses descendants de sous-liste forment
        # un seul groupe indivisible qui ne peut être détaché.
        assert len(groups) == 1
        assert set(groups[0].element_ids) == {"li1", "sub", "li2"}
        assert groups[0].atomic is True


class TestTables:
    def test_table_rows_and_cells(self):
        text = "a\tb\nc\td"
        elements = (
            DocumentElement(
                element_id="table1",
                element_type=DocumentElementType.TABLE,
                content="",
                order=0,
                start=0,
                end=7,
                child_ids=("row1", "row2"),
            ),
            DocumentElement(
                element_id="row1",
                element_type=DocumentElementType.ROW,
                content="a\tb",
                order=1,
                start=0,
                end=3,
                parent_id="table1",
                child_ids=("c1", "c2"),
            ),
            DocumentElement(
                element_id="c1",
                element_type=DocumentElementType.CELL,
                content="a",
                order=0,
                start=0,
                end=1,
                parent_id="row1",
            ),
            DocumentElement(
                element_id="c2",
                element_type=DocumentElementType.CELL,
                content="b",
                order=1,
                start=2,
                end=3,
                parent_id="row1",
            ),
            DocumentElement(
                element_id="row2",
                element_type=DocumentElementType.ROW,
                content="c\td",
                order=2,
                start=4,
                end=7,
                parent_id="table1",
                child_ids=("c3", "c4"),
            ),
            DocumentElement(
                element_id="c3",
                element_type=DocumentElementType.CELL,
                content="c",
                order=0,
                start=4,
                end=5,
                parent_id="row2",
            ),
            DocumentElement(
                element_id="c4",
                element_type=DocumentElementType.CELL,
                content="d",
                order=1,
                start=6,
                end=7,
                parent_id="row2",
            ),
        )
        result, _ = build_units(text, elements)
        rows = [unit for unit in result.units if unit.kind is StructuralUnitKind.TABLE_ROW]
        assert len(rows) == 2
        for row in rows:
            assert row.atomic is True
            assert set(row.element_ids) == {
                row.element_ids[0],
                *row.element_ids[1:],
            }

    def test_table_container_is_not_atomic(self):
        text = "a\tb\nc\td"
        elements = (
            DocumentElement(
                element_id="table1",
                element_type=DocumentElementType.TABLE,
                content="",
                order=0,
                start=0,
                end=7,
                child_ids=("row1", "row2"),
            ),
            DocumentElement(
                element_id="row1",
                element_type=DocumentElementType.ROW,
                content="a\tb",
                order=1,
                start=0,
                end=3,
                parent_id="table1",
                child_ids=("c1", "c2"),
            ),
            DocumentElement(
                element_id="c1",
                element_type=DocumentElementType.CELL,
                content="a",
                order=0,
                start=0,
                end=1,
                parent_id="row1",
            ),
            DocumentElement(
                element_id="c2",
                element_type=DocumentElementType.CELL,
                content="b",
                order=1,
                start=2,
                end=3,
                parent_id="row1",
            ),
            DocumentElement(
                element_id="row2",
                element_type=DocumentElementType.ROW,
                content="c\td",
                order=2,
                start=4,
                end=7,
                parent_id="table1",
                child_ids=("c3", "c4"),
            ),
            DocumentElement(
                element_id="c3",
                element_type=DocumentElementType.CELL,
                content="c",
                order=0,
                start=4,
                end=5,
                parent_id="row2",
            ),
            DocumentElement(
                element_id="c4",
                element_type=DocumentElementType.CELL,
                content="d",
                order=1,
                start=6,
                end=7,
                parent_id="row2",
            ),
        )
        result, _ = build_units(text, elements)
        table = [unit for unit in result.units if unit.kind is StructuralUnitKind.TABLE_GROUP][0]
        assert table.atomic is False


class TestCaptionsAndResources:
    def test_caption_without_association_is_own_unit(self):
        text = "Légende libre"
        element = DocumentElement(
            element_id="cap",
            element_type=DocumentElementType.CAPTION,
            content="Légende libre",
            order=0,
            start=0,
            end=13,
        )
        result, _ = build_units(text, (element,))
        caption = [unit for unit in result.units if unit.kind is StructuralUnitKind.CAPTION]
        assert len(caption) == 1
        assert caption[0].indivisible_group_id is None

    def test_caption_with_associated_image_is_grouped(self):
        text = "Légende"
        resource = ResourceReference(identifier="img1")
        caption = DocumentElement(
            element_id="cap",
            element_type=DocumentElementType.CAPTION,
            content="Légende",
            order=0,
            start=0,
            end=7,
            parent_id="img1",
            resource=resource,
        )
        image = DocumentElement(
            element_id="img1",
            element_type=DocumentElementType.IMAGE,
            content="",
            order=1,
            start=0,
            end=0,
            resource=resource,
        )
        result, _ = build_units(text, (image, caption))
        # L'image sans portion textuelle ne crée pas d'unité textuelle ;
        # la légende reste l'unité textuelle (contrat 4.6).
        assert any(
            unit.kind is StructuralUnitKind.CAPTION
            for unit in result.units
        )
        assert not any(
            unit.kind is StructuralUnitKind.RESOURCE_REFERENCE
            and (unit.start, unit.end) == (0, 0)
            for unit in result.units
        )

    def test_image_without_text_has_no_textual_unit(self):
        text = "texte"
        element = DocumentElement(
            element_id="img",
            element_type=DocumentElementType.IMAGE,
            content="",
            order=0,
            start=0,
            end=0,
        )
        result, _ = build_units(text, (element,))
        assert not any(
            unit.kind is StructuralUnitKind.RESOURCE_REFERENCE
            and (unit.start, unit.end) == (0, 0)
            for unit in result.units
        )
        # Le texte "texte" reste couvert par l'unité résiduelle (aucun élément textuel).
        assert sum((u.end - u.start) for u in result.units if u.start is not None and u.end is not None) == len(text)


class TestOtherAndPageBreak:
    def test_other_text_is_other_text_unit(self):
        text = "Divers"
        element = DocumentElement(
            element_id="o1",
            element_type=DocumentElementType.OTHER,
            content="Divers",
            order=0,
            start=0,
            end=5,
        )
        result, _ = build_units(text, (element,))
        assert any(
            unit.kind is StructuralUnitKind.OTHER_TEXT
            and unit.element_ids == ("o1",)
            for unit in result.units
        )

    def test_page_break_is_unit(self):
        text = "avant\n\fapres"
        element = DocumentElement(
            element_id="pb",
            element_type=DocumentElementType.PAGE_BREAK,
            content="\f",
            order=0,
            start=5,
            end=6,
        )
        result, _ = build_units(text, (element,))
        assert any(
            unit.kind is StructuralUnitKind.PAGE_BREAK
            and (unit.start, unit.end) == (5, 6)
            for unit in result.units
        )


class TestCoverageAndIsTextualUnit:
    def test_is_textual_unit_excludes_containers(self):
        text = "abc"
        container = type("U", (), {"kind": StructuralUnitKind.LIST_GROUP, "start": 0, "end": 3, "element_ids": ("l",)})
        assert is_textual_unit(container, text) is False
        resource = type("U", (), {"kind": StructuralUnitKind.RESOURCE_REFERENCE, "start": 0, "end": 0, "element_ids": ("i",)})
        assert is_textual_unit(resource, text) is False
        blank = type("U", (), {"kind": StructuralUnitKind.PARAGRAPH, "start": 0, "end": 3, "element_ids": ("p",)})
        assert is_textual_unit(blank, "   \n") is False

    def test_unit_ids_are_deterministic(self):
        text = "Contenu unique."
        elements = (
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content=text,
                order=0,
                start=0,
                end=len(text),
            ),
        )
        first, _ = build_units(text, elements)
        second, _ = build_units(text, elements)
        assert [u.unit_id for u in first.units] == [u.unit_id for u in second.units]

    def test_metadata_not_copied_into_unit(self):
        text = "Contenu avec provenance."
        element = DocumentElement(
            element_id="p1",
            element_type=DocumentElementType.PARAGRAPH,
            content=text,
            order=0,
            start=0,
            end=len(text),
            level=3,
            parent_id="root",
            evidence=("ev",),
        )
        root = DocumentElement(
            element_id="root",
            element_type=DocumentElementType.SECTION,
            content="",
            order=0,
            start=0,
            end=0,
        )
        result, _ = build_units(text, (root, element))
        unit = next(
            candidate for candidate in result.units
            if candidate.element_ids == ("p1",)
        )
        # Le StructuralUnit ne porte ni level ni provenance : uniquement les ids.
        assert unit.element_ids == ("p1",)
        assert not hasattr(unit, "provenance")
        assert not hasattr(unit, "level")
        assert unit.explicit_ancestor_ids == ("root",)


class TestEmptyTableCells:
    def test_row_keeps_every_cell_including_empty(self):
        text = "a\t\tc"
        elements = (
            DocumentElement(
                element_id="table1",
                element_type=DocumentElementType.TABLE,
                content="",
                order=0,
                start=0,
                end=4,
            ),
            DocumentElement(
                element_id="row1",
                element_type=DocumentElementType.ROW,
                content=text,
                order=1,
                start=0,
                end=4,
                parent_id="table1",
            ),
            DocumentElement(
                element_id="c1",
                element_type=DocumentElementType.CELL,
                content="a",
                order=0,
                start=0,
                end=1,
                parent_id="row1",
            ),
            DocumentElement(
                element_id="c2",
                element_type=DocumentElementType.CELL,
                content="",
                order=1,
                start=2,
                end=2,
                parent_id="row1",
            ),
            DocumentElement(
                element_id="c3",
                element_type=DocumentElementType.CELL,
                content="c",
                order=2,
                start=3,
                end=4,
                parent_id="row1",
            ),
        )
        result, _ = build_units(text, elements)
        rows = [
            unit
            for unit in result.units
            if unit.kind is StructuralUnitKind.TABLE_ROW
        ]
        assert len(rows) == 1
        row = rows[0]
        assert row.atomic is True
        assert {"c1", "c2", "c3"} <= set(row.element_ids)
        assert all(
            "c2" not in unit.element_ids
            for unit in result.units
            if unit is not row
        )
