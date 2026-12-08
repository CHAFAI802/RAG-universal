"""Tests du manager, de la finalisation et des diagnostics (contrat 8, 10, 11)."""

from __future__ import annotations

from uuid import UUID

import pytest

from app.modules.chunking.exceptions import (
    ChunkingExecutionError,
    ChunkSetValidationError,
    InvalidChunkingInputError,
)
from app.modules.chunking.manager import ChunkingManager
from app.modules.chunking.models.chunk_set import CoveragePolicy
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.diagnostics import (
    ChunkSetValidationReport,
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
)
from app.modules.chunking.models.structure import StrategySegmentationResult
from app.modules.chunking.strategies.structure_aware.strategy import (
    StructureAwareStrategy,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
)


def document() -> DocumentRepresentation:
    text = "AAA\n\nBBB\n\nCCC"
    return DocumentRepresentation(
        text=text,
        document_id="doc-42",
        source_format="txt",
        elements=(
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content="AAA",
                order=0,
                start=0,
                end=3,
            ),
            DocumentElement(
                element_id="p2",
                element_type=DocumentElementType.PARAGRAPH,
                content="BBB",
                order=1,
                start=5,
                end=8,
            ),
            DocumentElement(
                element_id="p3",
                element_type=DocumentElementType.PARAGRAPH,
                content="CCC",
                order=2,
                start=10,
                end=13,
            ),
        ),
    )


def run(document_: DocumentRepresentation | None = None, *, max_characters: int = 3):
    document_ = document() if document_ is None else document_
    return ChunkingManager().chunk(
        document_, configuration=ChunkingConfiguration(max_characters=max_characters)
    )


class TestPublicResult:
    def test_full_chunk_set(self):
        document_ = document()
        chunk_set = run(document_)
        assert isinstance(chunk_set.chunk_set_id, UUID)
        assert [chunk.ordinal for chunk in chunk_set.chunks] == list(
            range(len(chunk_set.chunks))
        )
        assert len({chunk.chunk_id for chunk in chunk_set.chunks}) == len(
            chunk_set.chunks
        )
        assert all(
            isinstance(chunk.chunk_id, UUID) for chunk in chunk_set.chunks
        )
        assert all(
            chunk.chunk_set_id == chunk_set.chunk_set_id
            for chunk in chunk_set.chunks
        )
        for chunk in chunk_set.chunks:
            assert chunk.content == document_.text[chunk.start : chunk.end]
            assert chunk.character_count == len(chunk.content)
        assert chunk_set.coverage_policy is CoveragePolicy.DISJOINT
        assert chunk_set.strategy == "structure_aware"
        assert chunk_set.strategy_version == "1.0.0"
        assert chunk_set.schema_version == "1.0.0"
        assert (
            chunk_set.representation_fingerprint_version
            == "document-representation-c14n-v1"
        )
        assert chunk_set.configuration.max_characters == 3
        assert chunk_set.input_character_count == len(document_.text)
        assert chunk_set.document_id == "doc-42"
        assert chunk_set.source_format == "txt"
        assert chunk_set.document_provenance == document_.provenance
        assert chunk_set.resources == document_.resources
        assert chunk_set.validation_report.valid is True
        assert chunk_set.created_at.tzinfo is not None
        assert chunk_set.created_at.utcoffset().total_seconds() == 0

    def test_absent_document_id_is_not_invented(self):
        document_ = DocumentRepresentation(text="AAA")
        chunk_set = run(document_, max_characters=100)
        assert chunk_set.document_id is None

    def test_single_chunk_covers_entire_text(self):
        document_ = DocumentRepresentation(text="AAA")
        chunk_set = run(document_, max_characters=100)
        assert len(chunk_set.chunks) == 1
        chunk = chunk_set.chunks[0]
        assert (chunk.start, chunk.end) == (0, 3)
        assert chunk.content == "AAA"


class TestReproducibility:
    def test_functional_fields_are_stable(self):
        document_ = document()

        def snapshot(chunk_set):
            return [
                (
                    chunk.ordinal,
                    chunk.start,
                    chunk.end,
                    chunk.content,
                    chunk.character_count,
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
            ]

        first = run(document_)
        second = run(document_)
        assert snapshot(first) == snapshot(second)
        assert first.chunk_set_id != second.chunk_set_id

    def test_diagnostics_have_stable_functional_fields(self):
        document_ = DocumentRepresentation(
            text="XX AAA",
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="AAA",
                    order=0,
                    start=3,
                    end=6,
                ),
            ),
        )

        def snapshot(chunk_set):
            return [
                (
                    diagnostic.code,
                    diagnostic.severity,
                    diagnostic.phase,
                    diagnostic.message,
                    diagnostic.element_ids,
                    diagnostic.start,
                    diagnostic.end,
                    diagnostic.details,
                )
                for diagnostic in chunk_set.diagnostics
            ]

        assert snapshot(run(document_, max_characters=100)) == snapshot(
            run(document_, max_characters=100)
        )


class TestDiagnosticsFinalization:
    def test_intermediate_diagnostics_have_no_chunk_ids(self):
        result = StructureAwareStrategy().segment(
            document(), ChunkingConfiguration(max_characters=3)
        )
        assert all(diagnostic.chunk_ids == () for diagnostic in result.diagnostics)

    def test_manager_attaches_chunk_ids_by_position(self):
        document_ = DocumentRepresentation(
            text="XX AAA",
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="AAA",
                    order=0,
                    start=3,
                    end=6,
                ),
            ),
        )
        chunk_set = run(document_, max_characters=100)
        diagnostic = next(
            item
            for item in chunk_set.diagnostics
            if item.code == "TEXT_GAP_PRESERVED"
        )
        assert diagnostic.chunk_ids == (chunk_set.chunks[0].chunk_id,)

    def test_manager_attaches_chunk_ids_by_element_reference(self):
        diagnostic = ChunkingDiagnostic(
            code="MISSING_ELEMENT_OFFSETS",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.HIERARCHY_RECONSTRUCTION,
            message="info",
            element_ids=("p2",),
        )
        document_ = document()
        chunk_set = run(document_)
        finalized = ChunkingManager._finalize_diagnostic(
            diagnostic, chunk_set.chunks, document_
        )
        expected = tuple(
            chunk.chunk_id
            for chunk in chunk_set.chunks
            if any(
                reference.element_id == "p2"
                for reference in (
                    *chunk.represented_elements,
                    *chunk.context_elements,
                )
            )
        )
        assert finalized.chunk_ids == expected

    def test_start_only_uses_element_ids_without_fabricating_end(self):
        diagnostic = ChunkingDiagnostic(
            code="PARTIAL_POSITION",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="info",
            element_ids=("p1",),
            start=12,
        )
        chunk_set = run()

        finalized = ChunkingManager._finalize_diagnostic(
            diagnostic, chunk_set.chunks, document()
        )

        assert finalized.chunk_ids == (chunk_set.chunks[0].chunk_id,)

    def test_end_only_uses_element_ids_without_fabricating_start(self):
        diagnostic = ChunkingDiagnostic(
            code="PARTIAL_POSITION",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="info",
            element_ids=("p3",),
            end=1,
        )
        chunk_set = run()

        finalized = ChunkingManager._finalize_diagnostic(
            diagnostic, chunk_set.chunks, document()
        )

        expected = tuple(
            chunk.chunk_id
            for chunk in chunk_set.chunks
            if any(
                reference.element_id == "p3"
                for reference in (
                    *chunk.represented_elements,
                    *chunk.context_elements,
                )
            )
        )
        assert finalized.chunk_ids == expected

    def test_complete_position_range_attaches_by_position(self):
        diagnostic = ChunkingDiagnostic(
            code="POSITION_RANGE",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="info",
            start=0,
            end=3,
        )
        chunk_set = run()

        finalized = ChunkingManager._finalize_diagnostic(
            diagnostic, chunk_set.chunks, document()
        )

        assert finalized.chunk_ids == (chunk_set.chunks[0].chunk_id,)

    def test_no_attachment_information_keeps_empty_chunk_ids(self):
        diagnostic = ChunkingDiagnostic(
            code="UNLOCATED",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="info",
        )
        chunk_set = run()

        finalized = ChunkingManager._finalize_diagnostic(
            diagnostic, chunk_set.chunks, document()
        )

        assert finalized.chunk_ids == ()

    def test_diagnostic_can_match_several_chunks_in_ordinal_order(self):
        document_ = document()
        chunk_set = run(document_)
        diagnostic = ChunkingDiagnostic(
            code="TEXT_GAP_PRESERVED",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="info",
            start=0,
            end=len(document_.text),
        )
        finalized = ChunkingManager._finalize_diagnostic(
            diagnostic, chunk_set.chunks, document_
        )
        assert len(finalized.chunk_ids) == len(chunk_set.chunks)
        ordinals = [
            next(
                chunk.ordinal
                for chunk in chunk_set.chunks
                if chunk.chunk_id == chunk_id
            )
            for chunk_id in finalized.chunk_ids
        ]
        assert ordinals == sorted(ordinals)

    def test_unreliable_match_keeps_empty_chunk_ids(self):
        document_ = document()
        chunk_set = run(document_)
        diagnostic = ChunkingDiagnostic(
            code="MISSING_ELEMENT_OFFSETS",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.HIERARCHY_RECONSTRUCTION,
            message="info",
            element_ids=("ghost",),
        )
        finalized = ChunkingManager._finalize_diagnostic(
            diagnostic, chunk_set.chunks, document_
        )
        assert finalized.chunk_ids == ()
        assert diagnostic.chunk_ids == ()


class _RecordingStrategy:
    name = "structure_aware"
    version = "1.0.0"

    def __init__(self) -> None:
        self.called = False

    def segment(self, document_, configuration):
        self.called = True
        return StrategySegmentationResult(candidates=(), diagnostics=())


class _InvalidValidator:
    def validate(self, document_, candidate):
        return ChunkSetValidationReport(
            valid=False,
            checked_chunk_count=len(candidate.chunks),
            checked_character_count=0,
            failed_checks=("chunk_ids_unique",),
        )


class _FailingStrategy(_RecordingStrategy):
    def segment(self, document_, configuration):
        raise RuntimeError("panne simulée")


class TestFailurePaths:
    def test_input_is_validated_before_strategy(self):
        strategy = _RecordingStrategy()
        manager = ChunkingManager(strategy=strategy)
        with pytest.raises(InvalidChunkingInputError):
            manager.chunk(
                DocumentRepresentation(text="   "),
                configuration=ChunkingConfiguration(max_characters=10),
            )
        assert strategy.called is False

    def test_invalid_validation_report_raises_and_returns_nothing(self):
        manager = ChunkingManager(validator=_InvalidValidator())
        with pytest.raises(ChunkSetValidationError) as error:
            manager.chunk(
                document(),
                configuration=ChunkingConfiguration(max_characters=3),
            )
        assert any(
            diagnostic.code == "CHUNK_ID_DUPLICATED"
            for diagnostic in error.value.diagnostics
        )

    def test_unexpected_error_is_encapsulated_with_cause(self):
        manager = ChunkingManager(strategy=_FailingStrategy())
        with pytest.raises(ChunkingExecutionError) as error:
            manager.chunk(
                document(),
                configuration=ChunkingConfiguration(max_characters=3),
            )
        assert isinstance(error.value.__cause__, RuntimeError)


class TestOversizedIndivisibleUnit:
    def test_oversized_chunk_passes_independent_size_validation(self):
        text = "A" * 10
        document_ = DocumentRepresentation(
            text=text,
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content=text,
                    order=0,
                    start=0,
                    end=10,
                ),
            ),
        )
        chunk_set = ChunkingManager().chunk(
            document_,
            configuration=ChunkingConfiguration(max_characters=5),
        )
        assert len(chunk_set.chunks) == 1
        chunk = chunk_set.chunks[0]
        assert chunk.character_count == 10
        oversized = [
            diagnostic
            for diagnostic in chunk_set.diagnostics
            if diagnostic.code == "OVERSIZED_INDIVISIBLE_UNIT"
        ]
        assert len(oversized) == 1
        assert oversized[0].chunk_ids == (chunk.chunk_id,)
        assert dict(oversized[0].details)["measured_characters"] == 10
        assert (
            "chunk_size_limit_respected"
            in chunk_set.validation_report.passed_checks
        )


class TestStrictOffsetValidationThroughManager:
    def test_float_offset_raises_input_error_not_execution_error(self):
        document_ = DocumentRepresentation(
            text="abc",
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abc",
                    order=0,
                    start=0.0,
                    end=3,
                ),
            ),
        )
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            ChunkingManager().chunk(
                document_,
                configuration=ChunkingConfiguration(max_characters=10),
            )
        assert not isinstance(excinfo.value, ChunkingExecutionError)
        assert "INVALID_ELEMENT_OFFSETS" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }
