"""Tests de reconstruction hiérarchique (contrat 3 et 10.4)."""

from __future__ import annotations

import pytest

from app.modules.chunking.components.hierarchy_builder import HierarchyBuilder
from app.modules.chunking.exceptions import DocumentStructureError
from app.modules.chunking.models.diagnostics import DiagnosticSeverity
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    RecognitionType,
)

BUILDER = HierarchyBuilder


def element(element_id, element_type, content, start, order=0, **kwargs):
    return DocumentElement(
        element_id=element_id,
        element_type=element_type,
        content=content,
        order=order,
        start=start,
        end=start + len(content),
        **kwargs,
    )


def build(*elements: DocumentElement) -> DocumentRepresentation:
    """Construit un document dont le texte contient tous les contenus dans l'ordre.

    Chaque élément porte des bornes déjà fournies ; le texte est alors
    reconstruit par concaténation des tranches pour garantir cohérence
    contenu/offsets et absence de trou entre éléments adjacents.
    """

    if not elements:
        return DocumentRepresentation(text="", source_format="txt")

    total = sum(len(e.content) for e in elements)
    pieces: list[str] = []
    cursor = 0
    for item in sorted(elements, key=lambda e: (e.start, e.order)):
        pieces.append(" " * max(0, item.start - cursor))
        pieces.append(item.content)
        cursor = max(cursor, item.end)
    pieces.append(" " * max(0, total - cursor))
    text = "".join(pieces)
    return DocumentRepresentation(
        text=text,
        source_format="txt",
        elements=tuple(elements),
    )


def _bypass_document(elements, text="abc"):
    """Représentation non validée, pour tester les contrôles de profondeur.

    `DocumentRepresentation` refuse déjà les parents/enfants inconnus et les
    cycles ; ces cas ne sont pas atteignables avec l'entrée publique et sont
    vérifiés ici au niveau du builder qui doit les re-écarter par sécurité.
    """
    document = object.__new__(DocumentRepresentation)
    for name, value in {
        "text": text,
        "document_id": None,
        "elements": tuple(elements),
        "provenance": Provenance(),
        "source_format": "txt",
        "source_length": len(text),
        "resources": (),
    }.items():
        object.__setattr__(document, name, value)
    return document


class TestValidStructure:
    def test_relations_are_validated(self):
        document = build(
            element(
                "r", DocumentElementType.SECTION, "Section", 0,
                child_ids=("c",),
            ),
            element(
                "c", DocumentElementType.PARAGRAPH, "Contenu", 8,
                parent_id="r",
            ),
        )
        # position imposée par le texte : le paragraphe commence à 8
        result = BUILDER().build(document)
        structure = result.structure
        assert structure.ordered_element_ids == ("r", "c")
        assert structure.root_element_ids == ("r",)
        assert structure.parent("c") == "r"
        assert structure.children("r") == ("c",)
        assert structure.ancestors("c") == ("r",)

    def test_virtual_root_for_orphan(self):
        document = build(
            element("p1", DocumentElementType.PARAGRAPH, "Un", 0),
            element("p2", DocumentElementType.PARAGRAPH, "Deux", 3),
        )
        structure = BUILDER().build(document).structure
        assert structure.root_element_ids == ("p1", "p2")
        assert structure.parent("p1") is None
        assert structure.parent("p2") is None

    def test_no_relation_invented(self):
        document = build(
            element("p1", DocumentElementType.PARAGRAPH, "Un", 0),
            element("p2", DocumentElementType.PARAGRAPH, "Deux", 3),
        )
        structure = BUILDER().build(document).structure
        assert structure.parent_relations == ()
        assert structure.child_relations == ()

    def test_empty_document(self):
        document = DocumentRepresentation(text="")
        result = BUILDER().build(document)
        assert result.structure.ordered_element_ids == ()
        assert any(d.code == "STRUCTURE_UNAVAILABLE" for d in result.diagnostics)

    def test_missing_offsets_tolerated(self):
        document = DocumentRepresentation(
            text="abc",
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abc",
                    order=0,
                ),
            ),
        )
        result = BUILDER().build(document)
        assert any(d.code == "MISSING_ELEMENT_OFFSETS" for d in result.diagnostics)
        assert result.structure.ordered_element_ids == ("p1",)

    def test_order_breaks_ties_without_positions(self):
        document = DocumentRepresentation(
            text="abcd",
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="p2",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="b",
                    order=2,
                ),
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="a",
                    order=1,
                ),
            ),
        )
        structure = BUILDER().build(document).structure
        assert structure.ordered_element_ids == ("p1", "p2")

    def test_duplicate_order_is_info_diagnostic(self):
        document = build(
            element("p1", DocumentElementType.PARAGRAPH, "Un", 0),
            element("p2", DocumentElementType.PARAGRAPH, "Deux", 3),
        )
        object.__setattr__(document.elements[0], "order", 1)
        object.__setattr__(document.elements[1], "order", 1)
        result = BUILDER().build(document)
        assert any(d.code == "DUPLICATE_ELEMENT_ORDER" for d in result.diagnostics)

    def test_heading_level_and_context(self):
        document = build(
            element("h1", DocumentElementType.HEADING, "H1", 0, level=1),
            element("p1", DocumentElementType.PARAGRAPH, "Texte", 3),
            element("h2", DocumentElementType.HEADING, "H2", 12, level=2),
            element("p2", DocumentElementType.PARAGRAPH, "Texte2", 15),
        )
        structure = BUILDER().build(document).structure
        assert structure.heading_context("p1") == ("h1",)
        assert structure.heading_context("p2") == ("h1", "h2")

    def test_heading_without_level_resets_known_stack(self):
        document = build(
            element("h1", DocumentElementType.HEADING, "H1", 0, level=1),
            element("h2", DocumentElementType.HEADING, "H2", 3),
            element("p1", DocumentElementType.PARAGRAPH, "Texte", 6),
        )
        structure = BUILDER().build(document).structure
        assert structure.heading_context("p1") == ("h2",)
        assert structure.ancestors("p1") == ()

    def test_heading_level_gap_is_warning(self):
        document = build(
            element("h1", DocumentElementType.HEADING, "H1", 0, level=1),
            element("h3", DocumentElementType.HEADING, "H3", 3, level=3),
        )
        result = BUILDER().build(document)
        assert any(
            d.code == "HEADING_LEVEL_GAP"
            and d.severity is DiagnosticSeverity.WARNING
            for d in result.diagnostics
        )

    def test_explicit_hierarchy_not_rewritten_by_titles(self):
        document = build(
            element("h1", DocumentElementType.HEADING, "H1", 0, level=1, child_ids=("h2", "p")),
            element("h2", DocumentElementType.HEADING, "H2", 10, level=2, parent_id="h1"),
            element("p", DocumentElementType.PARAGRAPH, "T", 20, parent_id="h1"),
        )
        structure = BUILDER().build(document).structure
        assert structure.ancestors("p") == ("h1",)
        assert structure.heading_context("p") == ("h1", "h2")


class TestBlockingErrors:
    def test_unknown_parent(self):
        document = _bypass_document(
            (
                element("p", DocumentElementType.PARAGRAPH, "T", 0, parent_id="missing"),
            )
        )
        with pytest.raises(DocumentStructureError) as excinfo:
            BUILDER().build(document)
        assert "UNKNOWN_PARENT_REFERENCE" in {
            d.code for d in excinfo.value.diagnostics
        }

    def test_unknown_child(self):
        document = _bypass_document(
            (
                DocumentElement(
                    element_id="p",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abc",
                    order=0,
                    start=0,
                    end=3,
                    child_ids=("missing",),
                ),
            )
        )
        with pytest.raises(DocumentStructureError) as excinfo:
            BUILDER().build(document)
        assert "UNKNOWN_CHILD_REFERENCE" in {
            d.code for d in excinfo.value.diagnostics
        }

    def test_parent_child_mismatch(self):
        document = DocumentRepresentation(
            text="abc",
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="p",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abc",
                    order=0,
                    start=0,
                    end=3,
                ),
                DocumentElement(
                    element_id="c",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="",
                    order=1,
                    start=0,
                    end=3,
                    parent_id="p",
                ),
            ),
        )
        with pytest.raises(DocumentStructureError) as excinfo:
            BUILDER().build(document)
        assert "PARENT_CHILD_MISMATCH" in {
            d.code for d in excinfo.value.diagnostics
        }

    def test_multiple_parents(self):
        document = DocumentRepresentation(
            text="abc",
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="a",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="",
                    order=0,
                    start=0,
                    end=0,
                    child_ids=("c",),
                ),
                DocumentElement(
                    element_id="b",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="",
                    order=1,
                    start=0,
                    end=0,
                    child_ids=("c",),
                ),
                DocumentElement(
                    element_id="c",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abc",
                    order=2,
                    start=0,
                    end=3,
                    parent_id="a",
                ),
            ),
        )
        with pytest.raises(DocumentStructureError) as excinfo:
            BUILDER().build(document)
        assert "MULTIPLE_PARENT_REFERENCES" in {
            d.code for d in excinfo.value.diagnostics
        }

    def test_duplicate_child_declaration(self):
        document = _bypass_document(
            (
                DocumentElement(
                    element_id="p",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abc",
                    order=0,
                    start=0,
                    end=3,
                    child_ids=("c", "c"),
                ),
                DocumentElement(
                    element_id="c",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="",
                    order=1,
                    start=0,
                    end=0,
                ),
            )
        )
        with pytest.raises(DocumentStructureError) as excinfo:
            BUILDER().build(document)
        assert "PARENT_CHILD_MISMATCH" in {
            d.code for d in excinfo.value.diagnostics
        }

    def test_cycle_direct(self):
        document = _bypass_document(
            (
                DocumentElement(
                    element_id="a",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="",
                    order=0,
                    start=0,
                    end=0,
                    parent_id="b",
                    child_ids=("a",),
                ),
                DocumentElement(
                    element_id="b",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abc",
                    order=1,
                    start=0,
                    end=3,
                    parent_id="a",
                    child_ids=("a",),
                ),
            )
        )
        with pytest.raises(DocumentStructureError) as excinfo:
            BUILDER().build(document)
        assert "HIERARCHY_CYCLE" in {
            d.code for d in excinfo.value.diagnostics
        }

    def test_cycle_indirect(self):
        document = _bypass_document(
            (
                DocumentElement(
                    element_id="a",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="",
                    order=0,
                    start=0,
                    end=0,
                    parent_id="c",
                    child_ids=("b", "c"),
                ),
                DocumentElement(
                    element_id="b",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="",
                    order=1,
                    start=0,
                    end=0,
                    parent_id="a",
                    child_ids=("c", "b"),
                ),
                DocumentElement(
                    element_id="c",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abc",
                    order=2,
                    start=0,
                    end=3,
                    parent_id="b",
                    child_ids=("a",),
                ),
            )
        )
        with pytest.raises(DocumentStructureError) as excinfo:
            BUILDER().build(document)
        assert "HIERARCHY_CYCLE" in {
            d.code for d in excinfo.value.diagnostics
        }

    def test_sibling_overlap(self):
        document = DocumentRepresentation(
            text="abcdef",
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="a",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abcd",
                    order=0,
                    start=0,
                    end=4,
                ),
                DocumentElement(
                    element_id="b",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="cdef",
                    order=1,
                    start=2,
                    end=6,
                ),
            ),
        )
        with pytest.raises(DocumentStructureError) as excinfo:
            BUILDER().build(document)
        assert "SIBLING_OVERLAP" in {
            d.code for d in excinfo.value.diagnostics
        }

    def test_parent_descendant_overlap_is_allowed(self):
        document = DocumentRepresentation(
            text="abcdef",
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="section",
                    element_type=DocumentElementType.SECTION,
                    content="",
                    order=0,
                    start=0,
                    end=6,
                    child_ids=("p",),
                ),
                DocumentElement(
                    element_id="p",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abcdef",
                    order=1,
                    start=0,
                    end=6,
                    parent_id="section",
                ),
            ),
        )
        structure = BUILDER().build(document).structure
        assert structure.ancestors("p") == ("section",)

    def test_uncertain_structure_is_info(self):
        document = DocumentRepresentation(
            text="abc",
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="p",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abc",
                    order=0,
                    start=0,
                    end=3,
                    recognition=RecognitionType.HEURISTIC,
                    confidence=0.4,
                    uncertain=True,
                    evidence=("heuristic",),
                ),
            ),
        )
        result = BUILDER().build(document)
        assert any(d.code == "UNCERTAIN_STRUCTURE" for d in result.diagnostics)

    def test_document_is_not_modified(self):
        elements = (
            element("h", DocumentElementType.HEADING, "Titre", 0, level=1),
            element("p", DocumentElementType.PARAGRAPH, "Corps", 6),
        )
        document = build(*elements)
        snapshot = tuple(
            (
                e.element_id,
                e.content,
                e.start,
                e.end,
                e.parent_id,
                e.child_ids,
            )
            for e in document.elements
        )
        BUILDER().build(document)
        assert tuple(
            (
                e.element_id,
                e.content,
                e.start,
                e.end,
                e.parent_id,
                e.child_ids,
            )
            for e in document.elements
        ) == snapshot
