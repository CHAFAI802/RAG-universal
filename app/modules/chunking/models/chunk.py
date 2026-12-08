"""Modèles de chunk, de spans de contenu et de références d'éléments.

Ces modèles sont immuables et ne contiennent aucun algorithme de segmentation.
Un chunk candidat ne possède aucun identifiant définitif : les UUID et les
ordinals sont attribués exclusivement par le manager.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from uuid import UUID

from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    Fidelity,
    Provenance,
    RecognitionType,
    ResourceReference,
)


class ContentSpanOrigin(str, Enum):
    DOCUMENT_ELEMENT = "document_element"
    RESIDUAL = "residual"
    SEPARATOR = "separator"


class ContextRole(str, Enum):
    EXPLICIT_ANCESTOR = "explicit_ancestor"
    HEADING_CONTEXT = "heading_context"
    STRUCTURAL_CONTAINER = "structural_container"
    ASSOCIATED_RESOURCE = "associated_resource"


@dataclass(frozen=True)
class ChunkContentSpan:
    """Portion continue du contenu d'un chunk et son origine exacte."""

    start: int
    end: int
    origin: ContentSpanOrigin
    element_id: str | None = None

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError("Un span de contenu doit avoir start < end.")
        if self.origin is ContentSpanOrigin.DOCUMENT_ELEMENT:
            if not self.element_id:
                raise ValueError(
                    "Un span document_element doit référencer un element_id."
                )
        elif self.element_id is not None:
            raise ValueError(
                "Un span residual ou separator ne référence aucun element_id."
            )


@dataclass(frozen=True)
class ChunkElementReference:
    """Référence complète à un élément documentaire, contexte compris."""

    element_id: str
    element_type: DocumentElementType
    order: int
    start: int | None = None
    end: int | None = None
    source_start: int | None = None
    source_end: int | None = None
    level: int | None = None
    parent_id: str | None = None
    child_ids: tuple[str, ...] = ()
    provenance: Provenance = Provenance()
    evidence: tuple[str, ...] = ()
    recognition: RecognitionType = RecognitionType.UNKNOWN
    confidence: float | None = None
    uncertain: bool = False
    resource: ResourceReference | None = None
    fidelity: Fidelity | None = None
    context_roles: tuple[ContextRole, ...] = ()
    context_text: str | None = None

    @classmethod
    def from_element(
        cls,
        element: DocumentElement,
        *,
        context_roles: tuple[ContextRole, ...] = (),
        context_text: str | None = None,
    ) -> "ChunkElementReference":
        return cls(
            element_id=element.element_id,
            element_type=element.element_type,
            order=element.order,
            start=element.start,
            end=element.end,
            source_start=element.source_start,
            source_end=element.source_end,
            level=element.level,
            parent_id=element.parent_id,
            child_ids=element.child_ids,
            provenance=element.provenance,
            evidence=element.evidence,
            recognition=element.recognition,
            confidence=element.confidence,
            uncertain=element.uncertain,
            resource=element.resource,
            fidelity=element.fidelity,
            context_roles=tuple(context_roles),
            context_text=context_text,
        )


@dataclass(frozen=True)
class ChunkCandidate:
    """Chunk interne produit par l'assembleur, sans identifiant définitif."""

    start: int
    end: int
    content: str
    character_count: int
    unit_ids: tuple[str, ...] = ()
    content_spans: tuple[ChunkContentSpan, ...] = ()
    represented_elements: tuple[ChunkElementReference, ...] = ()
    context_elements: tuple[ChunkElementReference, ...] = ()

    def __post_init__(self) -> None:
        if self.character_count != len(self.content):
            raise ValueError("character_count doit être égal à len(content).")
        if self.end - self.start != len(self.content):
            raise ValueError(
                "La plage [start, end) doit correspondre à la longueur du contenu."
            )
        if any(
            span.start < self.start or span.end > self.end
            for span in self.content_spans
        ):
            raise ValueError(
                "Un content_spans doit être contenu dans la plage du chunk."
            )


@dataclass(frozen=True)
class Chunk:
    """Chunk public, immuable, rattaché à un unique ChunkSet."""

    chunk_id: UUID
    chunk_set_id: UUID
    ordinal: int
    content: str
    start: int
    end: int
    character_count: int
    content_spans: tuple[ChunkContentSpan, ...]
    represented_elements: tuple[ChunkElementReference, ...]
    context_elements: tuple[ChunkElementReference, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.chunk_id, UUID):
            raise ValueError("chunk_id doit être un UUID.")
        if not isinstance(self.chunk_set_id, UUID):
            raise ValueError("chunk_set_id doit être un UUID.")


__all__ = [
    "Chunk",
    "ChunkCandidate",
    "ChunkContentSpan",
    "ChunkElementReference",
    "ContentSpanOrigin",
    "ContextRole",
]
