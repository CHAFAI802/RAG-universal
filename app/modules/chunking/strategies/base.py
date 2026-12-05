"""Contrat commun des stratégies de chunking."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.structure import StrategySegmentationResult
from app.modules.preparation.document_model import DocumentRepresentation


@runtime_checkable
class ChunkingStrategy(Protocol):
    """Une stratégie produit des candidats ordonnés, jamais un ChunkSet."""

    @property
    def name(self) -> str: ...

    @property
    def version(self) -> str: ...

    def segment(
        self,
        document: DocumentRepresentation,
        configuration: ChunkingConfiguration,
    ) -> StrategySegmentationResult: ...


__all__ = ["ChunkingStrategy"]
