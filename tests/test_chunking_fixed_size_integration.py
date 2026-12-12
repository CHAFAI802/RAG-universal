"""Tests d'intégration Fixed-Size via le manager (07A §11.3–11.14, 07B §10, §13.7)."""

from __future__ import annotations

import copy
import re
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
from app.modules.chunking.strategies.fixed_size.strategy import (
    FIXED_SIZE_BOUNDARY_FALLBACK,
    FIXED_SIZE_WORD_SPLIT,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
)

TEXT = "Paragraph one here.\n\nParagraph two follows.\n\nParagraph three ends."


def document(text: str = TEXT) -> DocumentRepresentation:
    return DocumentRepresentation(text=text, document_id="doc-7", source_format="txt")


def elements_document() -> DocumentRepresentation:
    text = "First part. Second part. Third part."
    return DocumentRepresentation(
        text=text,
        document_id="doc-8",
        source_format="md",
        provenance=Provenance(provider="provider-x", extractor="md-v1"),
        elements=(
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content="First part. ",
                order=0,
                start=0,
                end=12,
                level=None,
            ),
            DocumentElement(
                element_id="p2",
                element_type=DocumentElementType.PARAGRAPH,
                content="Second part. ",
                order=1,
                start=12,
                end=25,
            ),
            DocumentElement(
                element_id="p3",
                element_type=DocumentElementType.PARAGRAPH,
                content="Third part.",
                order=2,
                start=25,
                end=36,
            ),
        ),
    )


def configuration(
    max_characters: int = 30,
    *,
    overlap: int = 0,
    preference: str = "paragraph",
    window: int = 20,
) -> ChunkingConfiguration:
    return ChunkingConfiguration(
        max_characters=max_characters,
        overlap_characters=overlap,
        boundary_preference=preference,
        boundary_search_window=window,
    )


def signature(chunk_set) -> tuple:
    """Signature fonctionnelle, sans UUID ni date (07A §9.7)."""

    return (
        chunk_set.strategy,
        chunk_set.strategy_version,
        chunk_set.schema_version,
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
                tuple(
                    (reference.element_id, reference.context_roles)
                    for reference in chunk.context_elements
                ),
            )
            for chunk in chunk_set.chunks
        ),
        tuple(
            (diagnostic.code, diagnostic.severity, diagnostic.phase)
            for diagnostic in chunk_set.diagnostics
        ),
    )


class TestSelection:
    def test_fixed_size_is_selected_explicitly(self):
        chunk_set = ChunkingManager().chunk(
            document(),
            configuration=configuration(),
            strategy_name="fixed_size",
        )
        assert chunk_set.strategy == "fixed_size"
        assert chunk_set.strategy_version == "1.0.0"
        assert chunk_set.coverage_policy is CoveragePolicy.DISJOINT

    def test_structure_aware_remains_the_default(self):
        chunk_set = ChunkingManager().chunk(
            document("AAA\n\nBBB"),
            configuration=ChunkingConfiguration(max_characters=3),
        )
        assert chunk_set.strategy == "structure_aware"

    @pytest.mark.parametrize("name", ["recursive", "semantic", "", "FIXED_SIZE"])
    def test_unknown_strategy_is_rejected_without_fallback(self, name):
        with pytest.raises(UnknownChunkingStrategyError):
            ChunkingManager().chunk(
                document(),
                configuration=configuration(),
                strategy_name=name,
            )

    def test_non_string_strategy_name_is_rejected(self):
        with pytest.raises(UnknownChunkingStrategyError):
            ChunkingManager().chunk(
                document(),
                configuration=configuration(),
                strategy_name=None,  # type: ignore[arg-type]
            )

    def test_structure_aware_still_works_after_a_rejected_request(self):
        manager = ChunkingManager()
        with pytest.raises(UnknownChunkingStrategyError):
            manager.chunk(
                document(),
                configuration=configuration(),
                strategy_name="unknown",
            )
        chunk_set = manager.chunk(
            document("AAA\n\nBBB"),
            configuration=ChunkingConfiguration(max_characters=3),
        )
        assert chunk_set.strategy == "structure_aware"


class TestOrchestrationOrder:
    def test_input_validation_precedes_strategy_resolution(self):
        with pytest.raises(InvalidChunkingInputError):
            ChunkingManager().chunk(
                DocumentRepresentation(text="   "),
                configuration=configuration(),
                strategy_name="unknown",
            )

    def test_strategy_configuration_is_validated_before_segmentation(self):
        with pytest.raises(InvalidChunkingConfigurationError):
            ChunkingManager().chunk(
                document(),
                configuration=ChunkingConfiguration(max_characters=30),
                strategy_name="fixed_size",
            )

    def test_invalid_strategy_configuration_returns_no_result(self):
        result = None
        with pytest.raises(InvalidChunkingConfigurationError):
            result = ChunkingManager().chunk(
                document(),
                configuration=configuration(overlap=30),
                strategy_name="fixed_size",
            )
        assert result is None


class TestPublicResult:
    def test_identifiers_ordinals_and_ownership(self):
        chunk_set = ChunkingManager().chunk(
            document(),
            configuration=configuration(max_characters=25),
            strategy_name="fixed_size",
        )
        assert isinstance(chunk_set.chunk_set_id, UUID)
        assert [chunk.ordinal for chunk in chunk_set.chunks] == list(
            range(len(chunk_set.chunks))
        )
        assert len({chunk.chunk_id for chunk in chunk_set.chunks}) == len(
            chunk_set.chunks
        )
        assert all(
            chunk.chunk_set_id == chunk_set.chunk_set_id
            for chunk in chunk_set.chunks
        )

    def test_fingerprints_and_metadata_are_preserved(self):
        source = elements_document()
        chunk_set = ChunkingManager().chunk(
            source,
            configuration=configuration(max_characters=20),
            strategy_name="fixed_size",
        )
        assert re.fullmatch(r"[0-9a-f]{64}", chunk_set.input_sha256)
        assert re.fullmatch(r"[0-9a-f]{64}", chunk_set.input_representation_sha256)
        assert chunk_set.document_id == "doc-8"
        assert chunk_set.source_format == "md"
        assert chunk_set.document_provenance == source.provenance
        assert chunk_set.input_character_count == len(source.text)
        assert chunk_set.created_at.tzinfo is not None
        assert chunk_set.validation_report.valid is True

    def test_effective_configuration_is_preserved(self):
        configuration_ = configuration(max_characters=18, overlap=4)
        chunk_set = ChunkingManager().chunk(
            document(),
            configuration=configuration_,
            strategy_name="fixed_size",
        )
        assert chunk_set.configuration == configuration_
        assert chunk_set.coverage_policy is CoveragePolicy.DECLARED_OVERLAP

    def test_content_matches_source_slices_and_limit(self):
        source = document()
        chunk_set = ChunkingManager().chunk(
            source,
            configuration=configuration(max_characters=24, overlap=0),
            strategy_name="fixed_size",
        )
        for chunk in chunk_set.chunks:
            assert chunk.content == source.text[chunk.start : chunk.end]
            assert chunk.character_count == len(chunk.content)
            assert chunk.character_count <= 24


class TestDiagnosticsPropagation:
    def test_boundary_fallback_is_propagated(self):
        text = "abcdefghijklmnopqrstuvwxyz"
        chunk_set = ChunkingManager().chunk(
            document(text),
            configuration=configuration(
                max_characters=10,
                preference="sentence",
                window=5,
            ),
            strategy_name="fixed_size",
        )
        fallbacks = [
            diagnostic
            for diagnostic in chunk_set.diagnostics
            if diagnostic.code == FIXED_SIZE_BOUNDARY_FALLBACK
        ]
        assert fallbacks
        assert fallbacks[0].severity.value == "info"
        assert fallbacks[0].phase.value == "boundary_detection"

    def test_word_split_is_propagated(self):
        text = "abcdefghijklmnopqrstuvwxyz"
        chunk_set = ChunkingManager().chunk(
            document(text),
            configuration=configuration(
                max_characters=10,
                preference="sentence",
                window=5,
            ),
            strategy_name="fixed_size",
        )
        assert FIXED_SIZE_WORD_SPLIT in {
            diagnostic.code for diagnostic in chunk_set.diagnostics
        }

    def test_no_diagnostic_when_boundaries_are_found(self):
        chunk_set = ChunkingManager().chunk(
            document(),
            configuration=configuration(max_characters=25),
            strategy_name="fixed_size",
        )
        assert chunk_set.diagnostics == ()


class TestTraceabilityFlow:
    def test_represented_elements_follow_the_chunks(self):
        source = elements_document()
        chunk_set = ChunkingManager().chunk(
            source,
            configuration=configuration(
                max_characters=14,
                overlap=3,
                preference="sentence",
                window=10,
            ),
            strategy_name="fixed_size",
        )
        referenced = {
            reference.element_id
            for chunk in chunk_set.chunks
            for reference in chunk.represented_elements
        }
        assert {"p1", "p2", "p3"} <= referenced
        for chunk in chunk_set.chunks:
            assert chunk.content == source.text[chunk.start : chunk.end]
            covered = sum(
                span.end - span.start for span in chunk.content_spans
            )
            assert covered == chunk.character_count
            span_ids = {
                span.element_id
                for span in chunk.content_spans
                if span.element_id is not None
            }
            assert span_ids <= {
                reference.element_id
                for reference in chunk.represented_elements
            }
            assert not span_ids & {
                reference.element_id
                for reference in chunk.context_elements
            }

    def test_input_document_is_immutable(self):
        source = elements_document()
        before = copy.deepcopy(source)
        ChunkingManager().chunk(
            source,
            configuration=configuration(max_characters=12, overlap=2),
            strategy_name="fixed_size",
        )
        assert source == before


class TestReproducibilityAndIsolation:
    def test_identical_inputs_produce_identical_functional_results(self):
        first = ChunkingManager().chunk(
            document(),
            configuration=configuration(max_characters=17, overlap=5),
            strategy_name="fixed_size",
        )
        second = ChunkingManager().chunk(
            document(),
            configuration=configuration(max_characters=17, overlap=5),
            strategy_name="fixed_size",
        )
        assert signature(first) == signature(second)
        assert first.chunk_set_id != second.chunk_set_id

    def test_two_documents_do_not_mix(self):
        manager = ChunkingManager()
        first = manager.chunk(
            document("AAAA BBBB CCCC"),
            configuration=configuration(max_characters=6, preference="sentence", window=0),
            strategy_name="fixed_size",
        )
        second = manager.chunk(
            document("XXXX YYYY ZZZZ"),
            configuration=configuration(max_characters=6, preference="sentence", window=0),
            strategy_name="fixed_size",
        )
        assert all("X" not in chunk.content for chunk in first.chunks)
        assert all("A" not in chunk.content for chunk in second.chunks)
        assert first.chunk_set_id != second.chunk_set_id


class TestStructureAwareNonRegression:
    def test_structure_aware_still_uses_disjoint_and_passes(self):
        source = document("AAA\n\nBBB\n\nCCC")
        chunk_set = ChunkingManager().chunk(
            source,
            configuration=ChunkingConfiguration(max_characters=3),
        )
        assert chunk_set.coverage_policy is CoveragePolicy.DISJOINT
        assert chunk_set.validation_report.valid is True
        assert chunk_set.chunks[0].start == 0
        assert chunk_set.chunks[-1].end == len(source.text)
        for first, second in zip(chunk_set.chunks, chunk_set.chunks[1:]):
            assert second.start == first.end
