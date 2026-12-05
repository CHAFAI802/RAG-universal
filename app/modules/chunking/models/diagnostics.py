"""Diagnostics et rapport de validation du module Chunking.

Les diagnostics sont immuables, déterministes et ne contiennent jamais le
document complet. Le code, la gravité, la phase, les identifiants et les
positions suffisent à la traçabilité.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from uuid import UUID

from app.modules.preparation.document_model import PrimitiveMetadata


class DiagnosticSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class ChunkingPhase(str, Enum):
    INPUT_VALIDATION = "input_validation"
    CONFIGURATION_VALIDATION = "configuration_validation"
    HIERARCHY_RECONSTRUCTION = "hierarchy_reconstruction"
    STRUCTURAL_UNIT_CONSTRUCTION = "structural_unit_construction"
    BOUNDARY_DETECTION = "boundary_detection"
    CHUNK_ASSEMBLY = "chunk_assembly"
    CHUNK_VALIDATION = "chunk_validation"


PHASE_ORDER: tuple[ChunkingPhase, ...] = (
    ChunkingPhase.INPUT_VALIDATION,
    ChunkingPhase.CONFIGURATION_VALIDATION,
    ChunkingPhase.HIERARCHY_RECONSTRUCTION,
    ChunkingPhase.STRUCTURAL_UNIT_CONSTRUCTION,
    ChunkingPhase.BOUNDARY_DETECTION,
    ChunkingPhase.CHUNK_ASSEMBLY,
    ChunkingPhase.CHUNK_VALIDATION,
)

_PHASE_INDEX = {phase: index for index, phase in enumerate(PHASE_ORDER)}
_SEVERITY_INDEX = {
    DiagnosticSeverity.INFO: 0,
    DiagnosticSeverity.WARNING: 1,
    DiagnosticSeverity.ERROR: 2,
}


@dataclass(frozen=True)
class ChunkingDiagnostic:
    code: str
    severity: DiagnosticSeverity
    phase: ChunkingPhase
    message: str
    element_ids: tuple[str, ...] = ()
    chunk_ids: tuple[UUID, ...] = ()
    start: int | None = None
    end: int | None = None
    details: tuple[tuple[str, PrimitiveMetadata], ...] = ()

    @property
    def blocking(self) -> bool:
        return self.severity is DiagnosticSeverity.ERROR

    def with_chunk_ids(self, chunk_ids: tuple[UUID, ...]) -> "ChunkingDiagnostic":
        """Produit une version finalisée sans muter le diagnostic d'origine."""

        return ChunkingDiagnostic(
            code=self.code,
            severity=self.severity,
            phase=self.phase,
            message=self.message,
            element_ids=self.element_ids,
            chunk_ids=tuple(chunk_ids),
            start=self.start,
            end=self.end,
            details=self.details,
        )


@dataclass(frozen=True)
class ChunkSetValidationReport:
    valid: bool
    checked_chunk_count: int
    checked_character_count: int
    passed_checks: tuple[str, ...] = ()
    failed_checks: tuple[str, ...] = ()
    diagnostic_codes: tuple[str, ...] = ()


def sort_diagnostics(
    diagnostics: tuple[ChunkingDiagnostic, ...],
) -> tuple[ChunkingDiagnostic, ...]:
    """Ordonne les diagnostics par phase, position documentaire puis code."""

    return tuple(
        sorted(
            diagnostics,
            key=lambda diagnostic: (
                _PHASE_INDEX.get(diagnostic.phase, len(PHASE_ORDER)),
                diagnostic.start if diagnostic.start is not None else -1,
                diagnostic.end if diagnostic.end is not None else -1,
                diagnostic.code,
                diagnostic.message,
                _SEVERITY_INDEX.get(diagnostic.severity, 0),
            ),
        )
    )


def has_blocking(diagnostics: tuple[ChunkingDiagnostic, ...]) -> bool:
    return any(diagnostic.blocking for diagnostic in diagnostics)


__all__ = [
    "ChunkSetValidationReport",
    "ChunkingDiagnostic",
    "ChunkingPhase",
    "DiagnosticSeverity",
    "PHASE_ORDER",
    "has_blocking",
    "sort_diagnostics",
]
