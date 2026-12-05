"""Configuration de segmentation de la Phase 1.

`max_characters` est obligatoire, sans valeur par défaut cachée. L'unité de
mesure est fixée par le contrat et n'est pas un choix de l'appelant.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.modules.chunking.exceptions import InvalidChunkingConfigurationError
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
)

MEASUREMENT_UNIT = "unicode_code_points"
CONFIGURATION_INVALID = "CONFIGURATION_INVALID"


def configuration_diagnostic(message: str) -> ChunkingDiagnostic:
    return ChunkingDiagnostic(
        code=CONFIGURATION_INVALID,
        severity=DiagnosticSeverity.ERROR,
        phase=ChunkingPhase.CONFIGURATION_VALIDATION,
        message=message,
    )


@dataclass(frozen=True)
class ChunkingConfiguration:
    max_characters: int

    def __post_init__(self) -> None:
        if type(self.max_characters) is not int or self.max_characters <= 0:
            message = (
                "max_characters doit être un entier strictement positif "
                "(booléens et autres types refusés)."
            )
            raise InvalidChunkingConfigurationError(
                message,
                diagnostics=(configuration_diagnostic(message),),
            )

    @property
    def measurement_unit(self) -> str:
        return MEASUREMENT_UNIT

    def as_details(self) -> tuple[tuple[str, object], ...]:
        return (
            ("max_characters", self.max_characters),
            ("measurement_unit", MEASUREMENT_UNIT),
        )


__all__ = ["CONFIGURATION_INVALID", "MEASUREMENT_UNIT", "ChunkingConfiguration"]
