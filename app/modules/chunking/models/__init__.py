"""Modèles du module Chunking."""

from app.modules.chunking.models.chunk import (
    Chunk,
    ChunkCandidate,
    ChunkContentSpan,
    ChunkElementReference,
    ContentSpanOrigin,
    ContextRole,
)
from app.modules.chunking.models.chunk_set import (
    ChunkSet,
    ChunkSetCandidate,
    CoveragePolicy,
)
from app.modules.chunking.models.configuration import (
    MEASUREMENT_UNIT,
    ChunkingConfiguration,
)
from app.modules.chunking.models.diagnostics import (
    ChunkSetValidationReport,
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
    has_blocking,
    sort_diagnostics,
)
from app.modules.chunking.models.structure import (
    BoundaryCandidate,
    BoundaryDetectionResult,
    BoundaryDisposition,
    BoundaryKind,
    ChunkAssemblyResult,
    DocumentStructure,
    HierarchyBuildResult,
    StrategySegmentationResult,
    StructuralUnit,
    StructuralUnitBuildResult,
    StructuralUnitKind,
)

__all__ = [
    "MEASUREMENT_UNIT",
    "BoundaryCandidate",
    "BoundaryDetectionResult",
    "BoundaryDisposition",
    "BoundaryKind",
    "Chunk",
    "ChunkAssemblyResult",
    "ChunkCandidate",
    "ChunkContentSpan",
    "ChunkElementReference",
    "ChunkSet",
    "ChunkSetCandidate",
    "ChunkSetValidationReport",
    "ChunkingConfiguration",
    "ChunkingDiagnostic",
    "ChunkingPhase",
    "ContentSpanOrigin",
    "ContextRole",
    "CoveragePolicy",
    "DiagnosticSeverity",
    "DocumentStructure",
    "HierarchyBuildResult",
    "StrategySegmentationResult",
    "StructuralUnit",
    "StructuralUnitBuildResult",
    "StructuralUnitKind",
    "has_blocking",
    "sort_diagnostics",
]
