"""Tests d'intégration Recursive via le manager (07C §13.6–13.8, §15.5)."""

from __future__ import annotations

import copy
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
    UnknownChunkingStrategyError,
)
from app.modules.chunking.strategies.recursive.strategy import (
    RECURSIVE_CHARACTER_FALLBACK_USED,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
)


def document(text: str) -> DocumentRepresentation:
    return DocumentRepresentation(
        text=text,
        document_id="doc-recursive",
        source_format="txt",
    )


def signature(chunk_set) -> tuple:
    return (
        chunk_set.strategy,
        chunk_set.strategy_version,
        chunk_set.coverage_policy,
        chunk_set.configuration,
        tuple(
            (
                chunk.ordinal,
                chunk.start,
                chunk.end,
                chunk.character_count,
                chunk.content,
                tuple(
                    (span.start, span.end, span.origin, span.element_id)
                    for span in chunk.content_spans
                ),
                tuple(
                    reference.element_id
                    for reference in chunk.represented_elements
                ),
            )
            for chunk in chunk_set.chunks
        ),
        tuple(
            (diagnostic.code, diagnostic.severity, diagnostic.phase)
            for diagnostic in chunk_set.diagnostics
        ),
    )


class TestSelectionAndResult:
    def test_recursive_is_selected_explicitly(self):
        chunk_set = ChunkingManager().chunk(
            document("Hello. World."),
            configuration=ChunkingConfiguration(max_characters=10),
            strategy_name="recursive",
        )
        assert chunk_set.strategy == "recursive"
        assert chunk_set.strategy_version == "1.0.0"
        assert chunk_set.coverage_policy is CoveragePolicy.DISJOINT
        assert chunk_set.validation_report.valid is True
        assert isinstance(chunk_set.chunk_set_id, UUID)
        assert [chunk.ordinal for chunk in chunk_set.chunks] == list(
            range(len(chunk_set.chunks))
        )
        assert all(
            isinstance(chunk.chunk_id, UUID)
            and chunk.chunk_set_id == chunk_set.chunk_set_id
            for chunk in chunk_set.chunks
        )

    def test_unknown_strategy_has_no_fallback(self):
        for name in ("semantic", "agentic", "", "Recursive"):
            with pytest.raises(UnknownChunkingStrategyError):
                ChunkingManager().chunk(
                    document("Hello."),
                    configuration=ChunkingConfiguration(max_characters=10),
                    strategy_name=name,
                )

    def test_recursive_ignores_fixed_size_parameters(self):
        chunk_set = ChunkingManager().chunk(
            document("alpha beta gamma"),
            configuration=ChunkingConfiguration(
                max_characters=6,
                overlap_characters=99,
                boundary_preference="invalid",
                boundary_search_window=-5,
            ),
            strategy_name="recursive",
        )
        assert chunk_set.validation_report.valid is True
        assert chunk_set.coverage_policy is CoveragePolicy.DISJOINT
        assert all(
            chunk.end - chunk.start <= 6 for chunk in chunk_set.chunks
        )

    def test_fixed_size_validation_is_not_applied_to_recursive(self):
        invalid_for_fixed = ChunkingConfiguration(
            max_characters=10,
            overlap_characters=10,
            boundary_preference="sentence",
            boundary_search_window=2,
        )
        with pytest.raises(InvalidChunkingConfigurationError):
            ChunkingManager().chunk(
                document("Hello."),
                configuration=invalid_for_fixed,
                strategy_name="fixed_size",
            )
        chunk_set = ChunkingManager().chunk(
            document("Hello."),
            configuration=invalid_for_fixed,
            strategy_name="recursive",
        )
        assert chunk_set.strategy == "recursive"

    def test_empty_and_whitespace_only_inputs_are_rejected_commonly(self):
        for text in ("", "   ", "\n\n\t"):
            with pytest.raises(InvalidChunkingInputError):
                ChunkingManager().chunk(
                    document(text),
                    configuration=ChunkingConfiguration(max_characters=5),
                    strategy_name="recursive",
                )


class TestValidationReport:
    def test_disjoint_checks_are_applied(self):
        source = document("Un. Deux. Trois.")
        chunk_set = ChunkingManager().chunk(
            source,
            configuration=ChunkingConfiguration(max_characters=5),
            strategy_name="recursive",
        )
        passed = set(chunk_set.validation_report.passed_checks)
        assert {
            "chunk_ranges_disjoint",
            "full_text_coverage",
            "no_text_duplication",
            "chunk_content_matches_source",
            "chunk_size_limit_respected",
            "content_spans_partition_chunk",
            "strategy_configuration_consistent",
            "diagnostics_consistent",
        } <= passed
        assert "structural_boundaries_respected" not in passed
        assert chunk_set.validation_report.failed_checks == ()
        assert chunk_set.validation_report.checked_character_count == len(
            source.text
        )

    def test_fallback_diagnostic_is_finalized_with_chunk_ids(self):
        text = "a" * 25
        chunk_set = ChunkingManager().chunk(
            document(text),
            configuration=ChunkingConfiguration(max_characters=10),
            strategy_name="recursive",
        )
        diagnostics = [
            diagnostic
            for diagnostic in chunk_set.diagnostics
            if diagnostic.code == RECURSIVE_CHARACTER_FALLBACK_USED
        ]
        assert len(diagnostics) == 1
        diagnostic = diagnostics[0]
        assert diagnostic.severity.value == "info"
        assert diagnostic.phase.value == "boundary_detection"
        assert diagnostic.chunk_ids
        known_ids = {chunk.chunk_id for chunk in chunk_set.chunks}
        assert set(diagnostic.chunk_ids) <= known_ids

    def test_no_diagnostic_without_fallback(self):
        chunk_set = ChunkingManager().chunk(
            document("Hello. World."),
            configuration=ChunkingConfiguration(max_characters=10),
            strategy_name="recursive",
        )
        assert chunk_set.diagnostics == ()


class TestMetadataAndTraceability:
    def test_fingerprints_and_metadata_are_preserved(self):
        source = DocumentRepresentation(
            text="Alpha\n\nBeta gamma",
            document_id="doc-meta",
            source_format="md",
            provenance=Provenance(provider="provider-x", extractor="md-v1"),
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
            ),
        )
        chunk_set = ChunkingManager().chunk(
            source,
            configuration=ChunkingConfiguration(max_characters=8),
            strategy_name="recursive",
        )
        assert chunk_set.document_id == "doc-meta"
        assert chunk_set.source_format == "md"
        assert chunk_set.document_provenance == source.provenance
        assert chunk_set.input_character_count == len(source.text)
        assert chunk_set.created_at.tzinfo is not None
        assert len(chunk_set.input_sha256) == 64
        assert len(chunk_set.input_representation_sha256) == 64
        referenced = {
            reference.element_id
            for chunk in chunk_set.chunks
            for reference in chunk.represented_elements
        }
        assert {"p1", "p2"} <= referenced
        for chunk in chunk_set.chunks:
            assert chunk.content == source.text[chunk.start : chunk.end]
            assert sum(
                span.end - span.start for span in chunk.content_spans
            ) == chunk.character_count
            span_ids = {
                span.element_id
                for span in chunk.content_spans
                if span.element_id is not None
            }
            assert span_ids <= {
                reference.element_id
                for reference in chunk.represented_elements
            }

    def test_input_document_is_immutable(self):
        source = DocumentRepresentation(
            text="Alpha\n\nBeta",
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
            ),
        )
        before = copy.deepcopy(source)
        ChunkingManager().chunk(
            source,
            configuration=ChunkingConfiguration(max_characters=4),
            strategy_name="recursive",
        )
        assert source == before


class TestReproducibilityAndNonRegression:
    def test_identical_inputs_produce_identical_functional_results(self):
        configuration = ChunkingConfiguration(max_characters=7)
        first = ChunkingManager().chunk(
            document("Un paragraphe.\n\nUn autre."),
            configuration=configuration,
            strategy_name="recursive",
        )
        second = ChunkingManager().chunk(
            document("Un paragraphe.\n\nUn autre."),
            configuration=configuration,
            strategy_name="recursive",
        )
        assert signature(first) == signature(second)
        assert first.chunk_set_id != second.chunk_set_id

    def test_elements_do_not_change_chunk_boundaries_via_manager(self):
        text = "AAAA\n\nBBBB\n\nCCCC"
        configuration = ChunkingConfiguration(max_characters=7)
        manager = ChunkingManager()
        flat = manager.chunk(
            document(text),
            configuration=configuration,
            strategy_name="recursive",
        )
        structured = manager.chunk(
            DocumentRepresentation(
                text=text,
                source_format="txt",
                elements=(
                    DocumentElement(
                        element_id="p1",
                        element_type=DocumentElementType.PARAGRAPH,
                        content="AAAA\n\nBBBB",
                        order=0,
                        start=0,
                        end=10,
                    ),
                ),
            ),
            configuration=configuration,
            strategy_name="recursive",
        )
        assert [
            (chunk.start, chunk.end, chunk.content) for chunk in flat.chunks
        ] == [
            (chunk.start, chunk.end, chunk.content)
            for chunk in structured.chunks
        ]

    def test_structure_aware_and_fixed_size_remain_operational(self):
        manager = ChunkingManager()
        structure_aware = manager.chunk(
            document("AAA\n\nBBB"),
            configuration=ChunkingConfiguration(max_characters=3),
        )
        assert structure_aware.strategy == "structure_aware"
        assert structure_aware.validation_report.valid is True
        fixed_size = manager.chunk(
            document("AAA BBB CCC"),
            configuration=ChunkingConfiguration(
                max_characters=6,
                overlap_characters=0,
                boundary_preference="whitespace",
                boundary_search_window=3,
            ),
            strategy_name="fixed_size",
        )
        assert fixed_size.strategy == "fixed_size"
        assert fixed_size.validation_report.valid is True
