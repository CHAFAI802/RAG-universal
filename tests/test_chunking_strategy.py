"""Tests de la stratégie structure-aware et de l'architecture (contrat 11, 13.10)."""

from __future__ import annotations

import ast
from pathlib import Path

from app.modules.chunking.components.boundary_detector import BoundaryDetector
from app.modules.chunking.components.chunk_assembler import ChunkAssembler
from app.modules.chunking.components.hierarchy_builder import HierarchyBuilder
from app.modules.chunking.components.structural_unit_builder import (
    StructuralUnitBuilder,
)
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.structure import StrategySegmentationResult
from app.modules.chunking.strategies.base import ChunkingStrategy
from app.modules.chunking.strategies.structure_aware.strategy import (
    StructureAwareStrategy,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
)


ROOT = Path(__file__).resolve().parents[1]


def document() -> DocumentRepresentation:
    text = "# Titre\n\nAAA\n\nBBB"
    return DocumentRepresentation(
        text=text,
        source_format="txt",
        elements=(
            DocumentElement(
                element_id="h1",
                element_type=DocumentElementType.HEADING,
                content="# Titre",
                order=0,
                start=0,
                end=7,
                level=1,
            ),
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content="AAA",
                order=1,
                start=9,
                end=12,
            ),
            DocumentElement(
                element_id="p2",
                element_type=DocumentElementType.PARAGRAPH,
                content="BBB",
                order=2,
                start=14,
                end=17,
            ),
        ),
    )


class TestStrategyContract:
    def test_identity(self):
        strategy = StructureAwareStrategy()
        assert strategy.name == "structure_aware"
        assert strategy.version == "1.0.0"
        assert isinstance(strategy, ChunkingStrategy)

    def test_segment_returns_candidates_without_identifiers(self):
        result = StructureAwareStrategy().segment(
            document(), ChunkingConfiguration(max_characters=100)
        )
        assert isinstance(result, StrategySegmentationResult)
        assert result.candidates
        for candidate in result.candidates:
            assert not hasattr(candidate, "chunk_id")
            assert not hasattr(candidate, "chunk_set_id")
            assert not hasattr(candidate, "ordinal")

    def test_candidates_are_ordered_and_exact(self):
        document_ = document()
        result = StructureAwareStrategy().segment(
            document_, ChunkingConfiguration(max_characters=5)
        )
        starts = [candidate.start for candidate in result.candidates]
        assert starts == sorted(starts)
        assert starts[0] == 0
        assert result.candidates[-1].end == len(document_.text)
        for candidate in result.candidates:
            assert candidate.content == document_.text[candidate.start : candidate.end]

    def test_diagnostics_are_transmitted(self):
        empty = DocumentRepresentation(text="AAA", source_format="txt")
        result = StructureAwareStrategy().segment(
            empty, ChunkingConfiguration(max_characters=100)
        )
        assert any(
            diagnostic.code == "STRUCTURE_UNAVAILABLE"
            for diagnostic in result.diagnostics
        )

    def test_reproducible_segmentation(self):
        document_ = document()
        configuration = ChunkingConfiguration(max_characters=4)

        def snapshot(result: StrategySegmentationResult):
            return [
                (
                    candidate.start,
                    candidate.end,
                    candidate.content,
                    candidate.character_count,
                    candidate.unit_ids,
                    tuple(
                        (span.start, span.end, span.origin, span.element_id)
                        for span in candidate.content_spans
                    ),
                    tuple(
                        reference.element_id
                        for reference in candidate.represented_elements
                    ),
                    tuple(
                        (reference.element_id, reference.context_roles)
                        for reference in candidate.context_elements
                    ),
                )
                for candidate in result.candidates
            ]

        assert snapshot(
            StructureAwareStrategy().segment(document_, configuration)
        ) == snapshot(StructureAwareStrategy().segment(document_, configuration))

    def test_component_coordination_order(self):
        log: list[str] = []

        class RecordingHierarchy(HierarchyBuilder):
            def build(self, document_):
                log.append("hierarchy")
                return super().build(document_)

        class RecordingUnits(StructuralUnitBuilder):
            def build(self, document_, structure):
                log.append("units")
                return super().build(document_, structure)

        class RecordingBoundaries(BoundaryDetector):
            def detect(self, document_, structure, units):
                log.append("boundaries")
                return super().detect(document_, structure, units)

        class RecordingAssembler(ChunkAssembler):
            def assemble(self, document_, structure, units, boundaries, configuration):
                log.append("assembly")
                return super().assemble(
                    document_, structure, units, boundaries, configuration
                )

        strategy = StructureAwareStrategy(
            hierarchy_builder=RecordingHierarchy(),
            unit_builder=RecordingUnits(),
            boundary_detector=RecordingBoundaries(),
            assembler=RecordingAssembler(),
        )
        strategy.segment(document(), ChunkingConfiguration(max_characters=100))
        assert log == ["hierarchy", "units", "boundaries", "assembly"]


class TestArchitecture:
    def test_only_implemented_strategies_exist(self):
        # 07B §15.4 exige `FixedSizeStrategy`, 07C §15.5 exige
        # `RecursiveStrategy` ; Semantic et Agentic ne sont pas implémentées.
        import app.modules.chunking.strategies as strategies

        assert strategies.__all__ == [
            "ChunkingStrategy",
            "FixedSizeStrategy",
            "RecursiveStrategy",
            "StructureAwareStrategy",
        ]
        assert hasattr(strategies, "RecursiveStrategy")
        assert not hasattr(strategies, "SemanticStrategy")
        assert not hasattr(strategies, "AgenticStrategy")

    def test_public_exports_are_exactly_the_contract_set(self):
        import app.modules.chunking as chunking

        assert set(chunking.__all__) == {
            "ChunkingManager",
            "ChunkingConfiguration",
            "Chunk",
            "ChunkSet",
            "ChunkElementReference",
            "ChunkContentSpan",
            "ContentSpanOrigin",
            "ContextRole",
            "CoveragePolicy",
            "ChunkingDiagnostic",
            "DiagnosticSeverity",
            "ChunkingPhase",
            "ChunkSetValidationReport",
            "ChunkingError",
            "InvalidChunkingInputError",
            "InvalidChunkingConfigurationError",
            "DocumentStructureError",
            "SegmentationIntegrityError",
            "ChunkSetValidationError",
            "ChunkingExecutionError",
            "UnknownChunkingStrategyError",
        }

    def test_models_do_not_import_components_or_manager(self):
        models = ROOT / "app" / "modules" / "chunking" / "models"
        forbidden = (
            "app.modules.chunking.components",
            "app.modules.chunking.strategies",
            "app.modules.chunking.validation",
            "app.modules.chunking.manager",
        )
        for path in models.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                for name in names:
                    assert not any(
                        name == prefix or name.startswith(prefix + ".")
                        for prefix in forbidden
                    ), f"{path.name} importe {name}"

    def test_preparation_does_not_depend_on_chunking(self):
        preparation = ROOT / "app" / "modules" / "preparation"
        for path in preparation.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                assert not any(
                    name == "app.modules.chunking"
                    or name.startswith("app.modules.chunking.")
                    for name in names
                ), f"{path} importe {names}"

    def test_import_public_module_has_no_cycle(self):
        import importlib

        module = importlib.import_module("app.modules.chunking")
        assert module.ChunkingManager is not None
