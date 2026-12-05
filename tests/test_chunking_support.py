"""Tests de la hiérarchie de dépôt partagée par les tests Chunking.

Les éléments sont construits par un helper qui garantit le contrat de base :
les textuels ont un contenu égal à leur tranche et des bornes valides.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    RecognitionType,
    ResourceReference,
)


@dataclass
class ElementSpec:
    element_id: str
    element_type: DocumentElementType
    content: str
    order: int = 0
    start: int | None = None
    end: int | None = None
    source_start: int | None = None
    source_end: int | None = None
    level: int | None = None
    parent_id: str | None = None
    child_ids: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()
    recognition: RecognitionType = RecognitionType.EXPLICIT
    confidence: float | None = None
    uncertain: bool = False
    resource: ResourceReference | None = None
    fidelity: object | None = None
    provenance: Provenance = field(default_factory=Provenance)


def _finalize(
    specs: list[ElementSpec],
    *,
    text: str,
    document_id: str | None = "doc-1",
    source_format: str | None = "txt",
    resources: tuple[ResourceReference, ...] = (),
    provenance: Provenance = Provenance(),
) -> DocumentRepresentation:
    elements: list[DocumentElement] = []
    for spec in specs:
        if spec.element_type in {
            DocumentElementType.LIST,
            DocumentElementType.TABLE,
        }:
            content = ""
        elif spec.start is not None and spec.end is not None:
            content = text[spec.start : spec.end] if spec.content == "" else spec.content
        else:
            content = spec.content
        if spec.start is not None and spec.end is not None and spec.content:
            assert spec.content == text[spec.start:spec.end], (
                f"Fixture invalide pour {spec.element_id}"
            )
        elements.append(
            DocumentElement(
                element_id=spec.element_id,
                element_type=spec.element_type,
                content=content,
                order=spec.order,
                start=spec.start,
                end=spec.end,
                source_start=(
                    spec.start if spec.source_start is None else spec.source_start
                ),
                source_end=(spec.end if spec.source_end is None else spec.source_end),
                level=spec.level,
                parent_id=spec.parent_id,
                child_ids=spec.child_ids,
                evidence=spec.evidence,
                recognition=spec.recognition,
                confidence=spec.confidence,
                uncertain=spec.uncertain,
                resource=spec.resource,
                fidelity=spec.fidelity,
                provenance=spec.provenance,
            )
        )
    return DocumentRepresentation(
        text=text,
        document_id=document_id,
        elements=tuple(elements),
        provenance=provenance,
        source_format=source_format,
        source_length=len(text),
        resources=resources,
    )


def elements_from_text(
    text: str,
    blocks: list[ElementSpec],
    *,
    document_id: str | None = "doc-1",
    source_format: str | None = "txt",
    resources: tuple[ResourceReference, ...] = (),
    provenance: Provenance = Provenance(),
) -> DocumentRepresentation:
    """Construit une représentation avec bornes calculées sur `text`.

    `blocks` doivent couvrir `text` sans trou ; les contenus sont reconstruits
    depuis le texte pour garantir l'égalité contenu/offset.
    """

    from app.modules.chunking.models.structure import StructuralUnit  # noqa: F401

    cursor = 0
    specs: list[ElementSpec] = []
    for block in blocks:
        if block.content:
            if block.start is not None:
                start, end = block.start, block.end
            else:
                start = cursor
                end = start + len(block.content)
                cursor = end
        else:
            start, end = block.start, block.end
        assert start is not None and end is not None
        if text[start:end] != block.content and block.element_type not in {
            DocumentElementType.LIST,
            DocumentElementType.TABLE,
        }:
            raise AssertionError(
                f"Fixture invalide : {block.element_id} "
                f"contenu {block.content!r} != texte {text[start:end]!r}"
            )
        specs.append(
            ElementSpec(
                element_id=block.element_id,
                element_type=block.element_type,
                content=block.content,
                order=block.order,
                start=start,
                end=end,
                source_start=start,
                source_end=end,
                level=block.level,
                parent_id=block.parent_id,
                child_ids=block.child_ids,
                evidence=block.evidence,
                recognition=block.recognition,
                confidence=block.confidence,
                uncertain=block.uncertain,
                resource=block.resource,
                provenance=block.provenance,
            )
        )
        if block.content:
            cursor = max(cursor, end)
    return _finalize(
        specs,
        text=text,
        document_id=document_id,
        source_format=source_format,
        resources=resources,
        provenance=provenance,
    )


def flat_document(text: str) -> DocumentRepresentation:
    return DocumentRepresentation(text=text, source_format="txt")


__all__ = [
    "ElementSpec",
    "elements_from_text",
    "flat_document",
]
