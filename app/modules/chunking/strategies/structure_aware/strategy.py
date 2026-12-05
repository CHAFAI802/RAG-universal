"""Seule stratégie active de la Phase 1 : Structure-aware Chunking."""

from __future__ import annotations

from app.modules.chunking.components.boundary_detector import BoundaryDetector
from app.modules.chunking.components.chunk_assembler import ChunkAssembler
from app.modules.chunking.components.hierarchy_builder import HierarchyBuilder
from app.modules.chunking.components.structural_unit_builder import (
    StructuralUnitBuilder,
)
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.diagnostics import sort_diagnostics
from app.modules.chunking.models.structure import StrategySegmentationResult
from app.modules.preparation.document_model import DocumentRepresentation


class StructureAwareStrategy:
    name = "structure_aware"
    version = "1.0.0"

    def __init__(
        self,
        *,
        hierarchy_builder: HierarchyBuilder | None = None,
        unit_builder: StructuralUnitBuilder | None = None,
        boundary_detector: BoundaryDetector | None = None,
        assembler: ChunkAssembler | None = None,
    ) -> None:
        self.hierarchy_builder = (
            hierarchy_builder if hierarchy_builder is not None else HierarchyBuilder()
        )
        self.unit_builder = (
            unit_builder if unit_builder is not None else StructuralUnitBuilder()
        )
        self.boundary_detector = (
            boundary_detector if boundary_detector is not None else BoundaryDetector()
        )
        self.assembler = (
            assembler if assembler is not None else ChunkAssembler()
        )

    def segment(
        self,
        document: DocumentRepresentation,
        configuration: ChunkingConfiguration,
    ) -> StrategySegmentationResult:
        hierarchy = self.hierarchy_builder.build(document)
        built = self.unit_builder.build(document, hierarchy.structure)
        boundaries = self.boundary_detector.detect(
            document,
            hierarchy.structure,
            built.units,
        )
        assembly = self.assembler.assemble(
            document,
            hierarchy.structure,
            built.units,
            boundaries.boundaries,
            configuration,
        )

        diagnostics = (
            *hierarchy.diagnostics,
            *built.diagnostics,
            *boundaries.diagnostics,
            *assembly.diagnostics,
        )
        return StrategySegmentationResult(
            candidates=assembly.candidates,
            diagnostics=sort_diagnostics(diagnostics),
        )


__all__ = ["StructureAwareStrategy"]
