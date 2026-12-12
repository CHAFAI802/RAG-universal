"""Module Chunking — Phase 1 : Structure-aware Chunking.

Seuls les modèles publics, le manager et les exceptions sont exposés. Les
builders, stratégies concrètes, candidats et structures intermédiaires restent
internes au module.
"""

from app.modules.chunking.exceptions import (
    ChunkSetValidationError,
    ChunkingError,
    ChunkingExecutionError,
    DocumentStructureError,
    InvalidChunkingConfigurationError,
    InvalidChunkingInputError,
    SegmentationIntegrityError,
    UnknownChunkingStrategyError,
)
from app.modules.chunking.manager import ChunkingManager
from app.modules.chunking.models.chunk import (
    Chunk,
    ChunkContentSpan,
    ChunkElementReference,
    ContentSpanOrigin,
    ContextRole,
)
from app.modules.chunking.models.chunk_set import ChunkSet, CoveragePolicy
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.diagnostics import (
    ChunkSetValidationReport,
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
)

__all__ = [
    "Chunk",
    "ChunkContentSpan",
    "ChunkElementReference",
    "ChunkSet",
    "ChunkSetValidationError",
    "ChunkSetValidationReport",
    "ChunkingConfiguration",
    "ChunkingDiagnostic",
    "ChunkingError",
    "ChunkingExecutionError",
    "ChunkingManager",
    "ChunkingPhase",
    "ContentSpanOrigin",
    "ContextRole",
    "CoveragePolicy",
    "DiagnosticSeverity",
    "DocumentStructureError",
    "InvalidChunkingConfigurationError",
    "InvalidChunkingInputError",
    "SegmentationIntegrityError",
    "UnknownChunkingStrategyError",
]
