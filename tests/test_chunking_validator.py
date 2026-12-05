"""Tests du validateur final et de son rapport (contrat 10.7, 11.12, 11.13)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

from app.modules.chunking.components.fingerprint_builder import (
    REPRESENTATION_FINGERPRINT_VERSION,
    FingerprintBuilder,
)
from app.modules.chunking.models.chunk import (
    Chunk,
    ChunkContentSpan,
    ChunkElementReference,
    ContentSpanOrigin,
)
from app.modules.chunking.models.chunk_set import (
    ChunkSetCandidate,
    CoveragePolicy,
)
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
)
from app.modules.chunking.strategies.structure_aware.strategy import (
    StructureAwareStrategy,
)
from app.modules.chunking.validation.chunk_set_validator import (
    REQUIRED_CHECKS,
    ChunkSetValidator,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
)


TEXT = "AAA\n\nBBB"


def document() -> DocumentRepresentation:
    return DocumentRepresentation(
        text=TEXT,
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
        ),
    )


def valid_candidate(
    document_: DocumentRepresentation | None = None,
    *,
    max_characters: int = 3,
) -> ChunkSetCandidate:
    document_ = document() if document_ is None else document_
    configuration = ChunkingConfiguration(max_characters=max_characters)
    segmentation = StructureAwareStrategy().segment(document_, configuration)
    chunk_set_id = uuid4()
    chunks = tuple(
        Chunk(
            chunk_id=uuid4(),
            chunk_set_id=chunk_set_id,
            ordinal=ordinal,
            content=candidate.content,
            start=candidate.start,
            end=candidate.end,
            character_count=candidate.character_count,
            content_spans=candidate.content_spans,
            represented_elements=candidate.represented_elements,
            context_elements=candidate.context_elements,
        )
        for ordinal, candidate in enumerate(segmentation.candidates)
    )
    fingerprints = FingerprintBuilder()
    return ChunkSetCandidate(
        chunk_set_id=chunk_set_id,
        document_id=document_.document_id,
        schema_version="1.0.0",
        input_sha256=fingerprints.text_sha256(document_),
        input_representation_sha256=fingerprints.representation_sha256(document_),
        representation_fingerprint_version=REPRESENTATION_FINGERPRINT_VERSION,
        input_character_count=len(document_.text),
        source_format=document_.source_format,
        document_provenance=document_.provenance,
        resources=document_.resources,
        strategy="structure_aware",
        strategy_version="1.0.0",
        configuration=configuration,
        coverage_policy=CoveragePolicy.DISJOINT,
        chunks=chunks,
        diagnostics=segmentation.diagnostics,
        created_at=datetime.now(timezone.utc),
    )


def validate(candidate: ChunkSetCandidate, document_: DocumentRepresentation | None = None):
    return ChunkSetValidator().validate(document() if document_ is None else document_, candidate)


class TestValidCandidate:
    def test_valid_report(self):
        candidate = valid_candidate()
        report = validate(candidate)
        assert report.valid is True
        assert report.failed_checks == ()
        assert report.passed_checks == REQUIRED_CHECKS
        assert report.checked_chunk_count == len(candidate.chunks)
        assert report.checked_character_count == len(TEXT)
        # Le fixture ne fournit pas d'offsets source : diagnostic toléré.
        assert report.diagnostic_codes == ("SOURCE_OFFSETS_UNAVAILABLE",)

    def test_validator_does_not_modify_candidate(self):
        candidate = valid_candidate()
        before = candidate
        validate(candidate)
        assert candidate == before


class TestCorruptedCandidates:
    def test_duplicate_chunk_ids(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[1] = replace(chunks[1], chunk_id=chunks[0].chunk_id)
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert report.valid is False
        assert "chunk_ids_unique" in report.failed_checks

    def test_ownership_mismatch(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[0] = replace(chunks[0], chunk_set_id=uuid4())
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "chunk_ownership_valid" in report.failed_checks

    def test_ordinal_gap(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[1] = replace(chunks[1], ordinal=5)
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "ordinals_contiguous" in report.failed_checks

    def test_invalid_bounds(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[0] = replace(chunks[0], start=3, end=3)
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "chunk_bounds_valid" in report.failed_checks

    def test_content_mismatch(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[0] = replace(
            chunks[0],
            content="Z" + chunks[0].content[1:],
            character_count=len(chunks[0].content),
        )
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "chunk_content_matches_source" in report.failed_checks

    def test_content_spans_do_not_partition(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[0] = replace(chunks[0], content_spans=chunks[0].content_spans[:-1])
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "content_spans_partition_chunk" in report.failed_checks

    def test_unknown_represented_element(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        ghost = ChunkElementReference(
            element_id="ghost",
            element_type=DocumentElementType.PARAGRAPH,
            order=0,
        )
        chunks[0] = replace(chunks[0], represented_elements=(ghost,))
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "represented_references_valid" in report.failed_checks

    def test_context_reference_without_role(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        element = document().elements[0]
        reference = ChunkElementReference.from_element(element)
        chunks[0] = replace(
            chunks[0],
            represented_elements=(),
            context_elements=(reference,),
        )
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "context_references_valid" in report.failed_checks

    def test_represented_and_context_overlap(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        reference = chunks[0].represented_elements[0]
        chunks[0] = replace(
            chunks[0],
            context_elements=(replace(reference, context_roles=()),),
        )
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "context_references_valid" in report.failed_checks

    def test_overlapping_ranges(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[1] = replace(chunks[1], start=chunks[0].end - 1)
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "chunk_ranges_disjoint" in report.failed_checks

    def test_text_coverage_gap(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[0] = replace(chunks[0], end=chunks[0].end - 1)
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "full_text_coverage" in report.failed_checks

    def test_fingerprint_mismatch(self):
        candidate = replace(valid_candidate(), input_sha256="0" * 64)
        report = validate(candidate)
        assert "input_sha256_valid" in report.failed_checks

    def test_representation_fingerprint_mismatch(self):
        candidate = replace(valid_candidate(), input_representation_sha256="0" * 64)
        report = validate(candidate)
        assert "representation_sha256_valid" in report.failed_checks

    def test_configuration_metadata_mismatch(self):
        candidate = replace(valid_candidate(), strategy="recursive")
        report = validate(candidate)
        assert "strategy_configuration_consistent" in report.failed_checks

    def test_error_diagnostic_is_inconsistent(self):
        candidate = valid_candidate()
        diagnostic = ChunkingDiagnostic(
            code="CHUNK_CONTENT_MISMATCH",
            severity=DiagnosticSeverity.ERROR,
            phase=ChunkingPhase.CHUNK_VALIDATION,
            message="erreur",
        )
        report = validate(replace(candidate, diagnostics=(diagnostic,)))
        assert report.valid is False
        assert "diagnostics_consistent" in report.failed_checks

    def test_unknown_diagnostic_chunk_id(self):
        candidate = valid_candidate()
        diagnostic = ChunkingDiagnostic(
            code="TEXT_GAP_PRESERVED",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="info",
            chunk_ids=(uuid4(),),
        )
        report = validate(replace(candidate, diagnostics=(diagnostic,)))
        assert "diagnostics_consistent" in report.failed_checks


class TestStructuralBoundaries:
    def test_chunk_start_inside_separator_is_rejected(self):
        document_ = document()
        candidate = valid_candidate(document_)
        # Un seul chunk 0..8 devient 0..3 puis 3..8 ; 3 n'est pas une frontière
        # résolue (la frontière entre p1 et p2 est à 5).
        first = Chunk(
            chunk_id=uuid4(),
            chunk_set_id=candidate.chunk_set_id,
            ordinal=0,
            content=TEXT[0:3],
            start=0,
            end=3,
            character_count=3,
            content_spans=(
                ChunkContentSpan(
                    start=0,
                    end=3,
                    origin=ContentSpanOrigin.DOCUMENT_ELEMENT,
                    element_id="p1",
                ),
            ),
            represented_elements=(
                ChunkElementReference.from_element(document_.elements[0]),
            ),
            context_elements=(),
        )
        second = Chunk(
            chunk_id=uuid4(),
            chunk_set_id=candidate.chunk_set_id,
            ordinal=1,
            content=TEXT[3:8],
            start=3,
            end=8,
            character_count=5,
            content_spans=(
                ChunkContentSpan(start=3, end=5, origin=ContentSpanOrigin.SEPARATOR),
                ChunkContentSpan(
                    start=5,
                    end=8,
                    origin=ContentSpanOrigin.DOCUMENT_ELEMENT,
                    element_id="p2",
                ),
            ),
            represented_elements=(
                ChunkElementReference.from_element(document_.elements[1]),
            ),
            context_elements=(),
        )
        report = validate(
            replace(candidate, chunks=(first, second)),
            document_,
        )
        assert report.valid is False
        assert "structural_boundaries_respected" in report.failed_checks
