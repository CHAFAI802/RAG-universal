"""Tests du contrat de la stratégie Recursive (07C §13.1, §13.7)."""

from __future__ import annotations

from uuid import UUID

import pytest

from app.modules.chunking import (
    ChunkingConfiguration,
    ChunkingManager,
    CoveragePolicy,
)
from app.modules.chunking.exceptions import (
    InvalidChunkingConfigurationError,
    InvalidChunkingInputError,
)
from app.modules.chunking.models import configuration as configuration_module
from app.modules.chunking.models.structure import StrategySegmentationResult
from app.modules.chunking.strategies.base import ChunkingStrategy
from app.modules.chunking.strategies.recursive.strategy import (
    RECURSIVE_CHARACTER_FALLBACK_USED,
    RecursiveStrategy,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
)


def flat(text: str) -> DocumentRepresentation:
    return DocumentRepresentation(text=text, source_format="txt")


def segment(text: str, max_characters: int):
    return RecursiveStrategy().segment(
        flat(text),
        ChunkingConfiguration(max_characters=max_characters),
    )


def ranges(result: StrategySegmentationResult):
    return tuple(
        (candidate.start, candidate.end, candidate.content)
        for candidate in result.candidates
    )


class TestIdentityAndConfiguration:
    def test_strategy_contract_identity(self):
        strategy = RecursiveStrategy()
        assert strategy.name == "recursive"
        assert strategy.version == "1.0.0"
        assert isinstance(strategy, ChunkingStrategy)

    def test_segment_returns_common_result_without_identifiers(self):
        result = segment("Hello. World.", 8)
        assert isinstance(result, StrategySegmentationResult)
        assert result.candidates
        for candidate in result.candidates:
            assert not hasattr(candidate, "chunk_id")
            assert not hasattr(candidate, "chunk_set_id")
            assert not hasattr(candidate, "ordinal")

    def test_no_recursive_specific_configuration_exists(self):
        assert not hasattr(configuration_module, "RecursiveConfiguration")

    @pytest.mark.parametrize("value", [0, -1, True, False, "5", 1.5, None])
    def test_invalid_max_characters_is_rejected(self, value):
        with pytest.raises(InvalidChunkingConfigurationError):
            ChunkingConfiguration(max_characters=value)  # type: ignore[arg-type]

    def test_fixed_size_parameters_are_ignored(self):
        document = flat("alpha beta gamma delta")
        common = ChunkingConfiguration(max_characters=6)
        with_fixed_parameters = ChunkingConfiguration(
            max_characters=6,
            overlap_characters=3,
            boundary_preference="sentence",
            boundary_search_window=100,
        )
        strategy = RecursiveStrategy()
        assert ranges(strategy.segment(document, common)) == ranges(
            strategy.segment(document, with_fixed_parameters)
        )

    def test_only_max_characters_changes_segmentation(self):
        document = flat("one two three four")
        strategy = RecursiveStrategy()
        small = strategy.segment(
            document,
            ChunkingConfiguration(max_characters=5),
        )
        large = strategy.segment(
            document,
            ChunkingConfiguration(max_characters=100),
        )
        assert len(small.candidates) > len(large.candidates)
        assert len(large.candidates) == 1


class TestSourceIndependenceAndDeterminism:
    def test_empty_text_produces_no_candidate_or_diagnostic(self):
        result = segment("", 10)
        assert result.candidates == ()
        assert result.diagnostics == ()

    def test_manager_rejects_empty_and_whitespace_only_input(self):
        for text in ("", "   ", "\n\t\r\n"):
            with pytest.raises(InvalidChunkingInputError):
                ChunkingManager().chunk(
                    flat(text),
                    configuration=ChunkingConfiguration(max_characters=10),
                    strategy_name="recursive",
                )

    def test_segmentation_ignores_elements_metadata_and_resources(self):
        text = "AAAA\n\nBBBB\n\nCCCC"
        with_elements = DocumentRepresentation(
            text=text,
            document_id="doc-x",
            source_format="md",
            source_length=999,
            elements=(
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="AAAA\n\nBBBB",
                    order=0,
                    start=0,
                    end=10,
                ),
                DocumentElement(
                    element_id="unbounded",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="CCCC",
                    order=1,
                ),
            ),
        )
        configuration = ChunkingConfiguration(max_characters=7)
        strategy = RecursiveStrategy()
        baseline = strategy.segment(flat(text), configuration)
        with_metadata = strategy.segment(with_elements, configuration)
        assert ranges(baseline) == ranges(with_metadata)
        assert [
            (diagnostic.code, diagnostic.severity, diagnostic.phase)
            for diagnostic in baseline.diagnostics
        ] == [
            (diagnostic.code, diagnostic.severity, diagnostic.phase)
            for diagnostic in with_metadata.diagnostics
        ]

    def test_identical_inputs_produce_identical_segmentation(self):
        document = flat("Un. Deux. Trois. Quatre.")
        configuration = ChunkingConfiguration(max_characters=4)
        strategy = RecursiveStrategy()
        assert ranges(strategy.segment(document, configuration)) == ranges(
            strategy.segment(document, configuration)
        )

    def test_document_is_not_modified(self):
        document = flat("Texte intact.")
        before = document
        RecursiveStrategy().segment(
            document,
            ChunkingConfiguration(max_characters=3),
        )
        assert document == before


class TestTraceability:
    def test_spans_partition_each_chunk_and_references_are_reliable(self):
        text = "Alpha\n\nBeta gamma"
        document = DocumentRepresentation(
            text=text,
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="Alpha",
                    order=0,
                    start=0,
                    end=5,
                ),
                DocumentElement(
                    element_id="p2",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="Beta gamma",
                    order=1,
                    start=7,
                    end=17,
                ),
                DocumentElement(
                    element_id="unbounded",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="Alpha",
                    order=2,
                ),
            ),
        )
        chunk_set = ChunkingManager().chunk(
            document,
            configuration=ChunkingConfiguration(max_characters=8),
            strategy_name="recursive",
        )
        referenced = {
            reference.element_id
            for chunk in chunk_set.chunks
            for reference in chunk.represented_elements
        }
        assert {"p1", "p2"} <= referenced
        assert "unbounded" not in referenced
        for chunk in chunk_set.chunks:
            cursor = chunk.start
            for span in chunk.content_spans:
                assert span.start == cursor
                assert span.end > span.start
                cursor = span.end
            assert cursor == chunk.end
            span_ids = {
                span.element_id
                for span in chunk.content_spans
                if span.element_id is not None
            }
            assert span_ids <= {
                reference.element_id
                for reference in chunk.represented_elements
            }

    def test_invalid_element_offsets_are_never_approximated(self):
        text = "Alpha beta"
        document = DocumentRepresentation(
            text=text,
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="wrong",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="Beta",
                    order=0,
                    start=0,
                    end=4,
                ),
            ),
        )
        result = RecursiveStrategy().segment(
            document,
            ChunkingConfiguration(max_characters=5),
        )
        for candidate in result.candidates:
            assert candidate.represented_elements == ()
            assert candidate.context_elements == ()


class TestCoveragePolicyAndManager:
    def test_manager_declares_disjoint_and_returns_valid_result(self):
        source = flat("Hello. World.")
        chunk_set = ChunkingManager().chunk(
            source,
            configuration=ChunkingConfiguration(max_characters=10),
            strategy_name="recursive",
        )
        assert chunk_set.strategy == "recursive"
        assert chunk_set.strategy_version == "1.0.0"
        assert chunk_set.coverage_policy is CoveragePolicy.DISJOINT
        assert chunk_set.validation_report.valid is True
        assert chunk_set.chunks[0].start == 0
        assert chunk_set.chunks[-1].end == len(source.text)
        for previous, current in zip(
            chunk_set.chunks,
            chunk_set.chunks[1:],
        ):
            assert previous.end == current.start
        assert "".join(chunk.content for chunk in chunk_set.chunks) == source.text
        for chunk in chunk_set.chunks:
            assert isinstance(chunk.chunk_id, UUID)
            assert chunk.content == source.text[chunk.start : chunk.end]
            assert chunk.character_count == chunk.end - chunk.start
            assert chunk.character_count <= 10
        assert "structural_boundaries_respected" not in (
            chunk_set.validation_report.passed_checks
        )

    def test_fallback_diagnostic_is_specific_info_and_single(self):
        result = segment("a" * 25, 10)
        fallbacks = [
            diagnostic
            for diagnostic in result.diagnostics
            if diagnostic.code == RECURSIVE_CHARACTER_FALLBACK_USED
        ]
        assert len(fallbacks) == 1
        diagnostic = fallbacks[0]
        assert diagnostic.severity.value == "info"
        assert diagnostic.phase.value == "boundary_detection"
        assert diagnostic.start == 0
        assert diagnostic.end == 25
        assert dict(diagnostic.details)["max_characters"] == 10
        assert {item.code for item in result.diagnostics} == {
            RECURSIVE_CHARACTER_FALLBACK_USED
        }

    def test_no_diagnostic_without_character_fallback(self):
        result = segment("Hello. World.", 10)
        assert result.diagnostics == ()
