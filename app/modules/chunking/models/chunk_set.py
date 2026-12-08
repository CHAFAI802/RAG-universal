"""Modèle public du ChunkSet et de son candidat interne."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from uuid import UUID

from app.modules.chunking.models.chunk import (
    Chunk,
    ChunkElementReference,
)
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.diagnostics import (
    ChunkSetValidationReport,
    ChunkingDiagnostic,
)
from app.modules.preparation.document_model import (
    Provenance,
    ResourceReference,
)


class CoveragePolicy(str, Enum):
    DISJOINT = "disjoint"
    DECLARED_OVERLAP = "declared_overlap"


@dataclass(frozen=True)
class ChunkSetCandidate:
    """Résultat interne assemblé avant validation finale."""

    chunk_set_id: UUID
    document_id: str | None
    schema_version: str
    input_sha256: str
    input_representation_sha256: str
    representation_fingerprint_version: str
    input_character_count: int
    source_format: str | None
    document_provenance: Provenance
    resources: tuple[ResourceReference, ...]
    strategy: str
    strategy_version: str
    configuration: ChunkingConfiguration
    coverage_policy: CoveragePolicy
    chunks: tuple[Chunk, ...]
    diagnostics: tuple[ChunkingDiagnostic, ...]
    created_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.chunk_set_id, UUID):
            raise ValueError("chunk_set_id doit être un UUID.")

    @property
    def represented_references(self) -> tuple[ChunkElementReference, ...]:
        return tuple(
            reference
            for chunk in self.chunks
            for reference in chunk.represented_elements
        )


@dataclass(frozen=True)
class ChunkSet:
    """Résultat public immuable et validé."""

    chunk_set_id: UUID
    document_id: str | None
    schema_version: str
    input_sha256: str
    input_representation_sha256: str
    representation_fingerprint_version: str
    input_character_count: int
    source_format: str | None
    document_provenance: Provenance
    resources: tuple[ResourceReference, ...]
    strategy: str
    strategy_version: str
    configuration: ChunkingConfiguration
    coverage_policy: CoveragePolicy
    chunks: tuple[Chunk, ...]
    diagnostics: tuple[ChunkingDiagnostic, ...]
    validation_report: ChunkSetValidationReport
    created_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.chunk_set_id, UUID):
            raise ValueError("chunk_set_id doit être un UUID.")


__all__ = ["ChunkSet", "ChunkSetCandidate", "CoveragePolicy"]
