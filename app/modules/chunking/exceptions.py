"""Hiérarchie publique des exceptions du module Chunking.

Chaque erreur de chunking expose les diagnostics de la phase concernée. Un
diagnostic bloquant n'est jamais transformé en avertissement.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - import uniquement pour le typage
    from app.modules.chunking.models.diagnostics import ChunkingDiagnostic


class ChunkingError(Exception):
    """Erreur de base du module Chunking."""

    def __init__(
        self,
        message: str,
        *,
        diagnostics: tuple[ChunkingDiagnostic, ...] = (),
    ) -> None:
        super().__init__(message)
        self.diagnostics: tuple[ChunkingDiagnostic, ...] = tuple(diagnostics)


class InvalidChunkingInputError(ChunkingError):
    """Entrée documentaire ou configuration invalide."""


class InvalidChunkingConfigurationError(ChunkingError):
    """Configuration de segmentation absente ou invalide."""


class UnknownChunkingStrategyError(ChunkingError):
    """Stratégie demandée inconnue, non enregistrée ou indisponible (07A §10.8)."""


class DocumentStructureError(ChunkingError):
    """Structure documentaire incohérente ou indéterminable."""


class SegmentationIntegrityError(ChunkingError):
    """Invariant de segmentation violé pendant l'assemblage."""


class ChunkSetValidationError(ChunkingError):
    """Le ChunkSet candidat n'a pas satisfait la validation finale."""


class ChunkingExecutionError(ChunkingError):
    """Erreur inattendue encapsulée, conservant sa cause d'origine."""


__all__ = [
    "ChunkingError",
    "ChunkSetValidationError",
    "ChunkingExecutionError",
    "DocumentStructureError",
    "InvalidChunkingConfigurationError",
    "InvalidChunkingInputError",
    "SegmentationIntegrityError",
    "UnknownChunkingStrategyError",
]
