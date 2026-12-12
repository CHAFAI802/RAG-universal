"""Tests du validateur commun pour Fixed-Size (07A §11.12–11.13, 07B §10.4)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.modules.chunking import ChunkingConfiguration, ChunkingManager
from app.modules.chunking.components.fingerprint_builder import (
    REPRESENTATION_FINGERPRINT_VERSION,
    FingerprintBuilder,
)
from app.modules.chunking.models.chunk import (
    Chunk,
    ChunkContentSpan,
    ContentSpanOrigin,
)
from app.modules.chunking.models.chunk_set import (
    ChunkSetCandidate,
    CoveragePolicy,
)
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
)
from app.modules.chunking.validation.chunk_set_validator import (
    DECLARED_OVERLAP_CHECKS,
    REQUIRED_CHECKS,
    ChunkSetValidator,
    failure_diagnostics,
)
from app.modules.preparation.document_model import DocumentRepresentation

TEXT = "abcdefghij"


def document(text: str = TEXT) -> DocumentRepresentation:
    return DocumentRepresentation(text=text, source_format="txt")


def configuration(
    max_characters: int = 6,
    *,
    overlap: int | None = 0,
    preference: str | None = "sentence",
    window: int | None = 0,
) -> ChunkingConfiguration:
    return ChunkingConfiguration(
        max_characters=max_characters,
        overlap_characters=overlap,
        boundary_preference=preference,
        boundary_search_window=window,
    )


def candidate(
    ranges: list[tuple[int, int]],
    *,
    configuration_: ChunkingConfiguration | None = None,
    policy: CoveragePolicy = CoveragePolicy.DECLARED_OVERLAP,
    strategy: str = "fixed_size",
    strategy_version: str = "1.0.0",
    text: str = TEXT,
    diagnostics: tuple[ChunkingDiagnostic, ...] = (),
) -> tuple[DocumentRepresentation, ChunkSetCandidate]:
    document_ = document(text)
    chunk_set_id = uuid4()
    chunks = tuple(
        Chunk(
            chunk_id=uuid4(),
            chunk_set_id=chunk_set_id,
            ordinal=ordinal,
            content=text[start:end],
            start=start,
            end=end,
            character_count=end - start,
            content_spans=(
                ChunkContentSpan(
                    start=start,
                    end=end,
                    origin=ContentSpanOrigin.RESIDUAL,
                ),
            ),
            represented_elements=(),
            context_elements=(),
        )
        for ordinal, (start, end) in enumerate(ranges)
    )
    fingerprints = FingerprintBuilder()
    return document_, ChunkSetCandidate(
        chunk_set_id=chunk_set_id,
        document_id=document_.document_id,
        schema_version="1.0.0",
        input_sha256=fingerprints.text_sha256(document_),
        input_representation_sha256=fingerprints.representation_sha256(document_),
        representation_fingerprint_version=REPRESENTATION_FINGERPRINT_VERSION,
        input_character_count=len(text),
        source_format=document_.source_format,
        document_provenance=document_.provenance,
        resources=document_.resources,
        strategy=strategy,
        strategy_version=strategy_version,
        configuration=configuration_ or configuration(),
        coverage_policy=policy,
        chunks=chunks,
        diagnostics=diagnostics,
        created_at=datetime.now(timezone.utc),
    )


def validate(candidate_):
    document_, built = candidate_
    return ChunkSetValidator().validate(document_, built)


class TestCoveragePolicyDetermination:
    def test_zero_overlap_selects_disjoint(self):
        chunk_set = ChunkingManager().chunk(
            document("abcdefghijkl"),
            configuration=ChunkingConfiguration(
                max_characters=5,
                overlap_characters=0,
                boundary_preference="sentence",
                boundary_search_window=0,
            ),
            strategy_name="fixed_size",
        )
        assert chunk_set.coverage_policy is CoveragePolicy.DISJOINT

    def test_positive_overlap_selects_declared_overlap(self):
        chunk_set = ChunkingManager().chunk(
            document("abcdefghijkl"),
            configuration=ChunkingConfiguration(
                max_characters=5,
                overlap_characters=2,
                boundary_preference="sentence",
                boundary_search_window=0,
            ),
            strategy_name="fixed_size",
        )
        assert chunk_set.coverage_policy is CoveragePolicy.DECLARED_OVERLAP

    def test_single_chunk_keeps_the_declared_policy(self):
        chunk_set = ChunkingManager().chunk(
            document("abc"),
            configuration=ChunkingConfiguration(
                max_characters=50,
                overlap_characters=10,
                boundary_preference="sentence",
                boundary_search_window=5,
            ),
            strategy_name="fixed_size",
        )
        assert len(chunk_set.chunks) == 1
        assert chunk_set.coverage_policy is CoveragePolicy.DECLARED_OVERLAP

    def test_policy_does_not_depend_on_chunk_count(self):
        for text in ("a", "a" * 4, "a" * 40):
            chunk_set = ChunkingManager().chunk(
                document(text),
                configuration=ChunkingConfiguration(
                    max_characters=7,
                    overlap_characters=0,
                    boundary_preference="whitespace",
                    boundary_search_window=0,
                ),
                strategy_name="fixed_size",
            )
            assert chunk_set.coverage_policy is CoveragePolicy.DISJOINT


class TestCheckApplicability:
    def test_structural_boundaries_check_is_omitted_for_fixed_size(self):
        chunk_set = ChunkingManager().chunk(
            document("abcdefghijklmnop"),
            configuration=configuration(max_characters=5, overlap=0),
            strategy_name="fixed_size",
        )
        report = chunk_set.validation_report
        assert "structural_boundaries_respected" not in report.passed_checks
        assert "structural_boundaries_respected" not in report.failed_checks

    def test_structural_boundaries_check_is_kept_for_structure_aware(self):
        chunk_set = ChunkingManager().chunk(
            document("abc\ndef"),
            configuration=ChunkingConfiguration(max_characters=4),
        )
        assert "structural_boundaries_respected" in (
            chunk_set.validation_report.passed_checks
        )

    def test_disjoint_checks_are_used_without_overlap(self):
        chunk_set = ChunkingManager().chunk(
            document("abcdefghijklmnop"),
            configuration=configuration(max_characters=5, overlap=0),
            strategy_name="fixed_size",
        )
        passed = chunk_set.validation_report.passed_checks
        assert "chunk_ranges_disjoint" in passed
        assert "no_text_duplication" in passed
        assert "declared_overlap_exact" not in passed
        assert "no_undeclared_overlap" not in passed

    def test_structure_aware_report_is_unchanged(self):
        chunk_set = ChunkingManager().chunk(
            document("AAA\n\nBBB"),
            configuration=ChunkingConfiguration(max_characters=3),
        )
        assert chunk_set.validation_report.passed_checks == REQUIRED_CHECKS
        assert DECLARED_OVERLAP_CHECKS[0] not in REQUIRED_CHECKS


class TestCheckedCharacterCount:
    def test_disjoint_policy_counts_every_position_once(self):
        chunk_set = ChunkingManager().chunk(
            document("abcdefghijklmnop"),
            configuration=configuration(max_characters=5, overlap=0),
            strategy_name="fixed_size",
        )
        assert chunk_set.validation_report.checked_character_count == 16

    def test_declared_overlap_counts_distinct_positions(self):
        text = "abcdefghijklmnop"
        chunk_set = ChunkingManager().chunk(
            document(text),
            configuration=configuration(max_characters=5, overlap=2),
            strategy_name="fixed_size",
        )
        assert sum(chunk.character_count for chunk in chunk_set.chunks) > len(text)
        assert chunk_set.validation_report.checked_character_count == len(text)


class TestFixedSizeSizeLimit:
    def test_chunk_above_the_limit_fails(self):
        report = validate(candidate([(0, 7), (7, 10)]))
        assert "chunk_size_limit_respected" in report.failed_checks

    def test_indivisible_exception_does_not_apply_to_fixed_size(self):
        document_, built = candidate([(0, 7), (7, 10)])
        oversized = ChunkingDiagnostic(
            code="OVERSIZED_INDIVISIBLE_UNIT",
            severity=DiagnosticSeverity.WARNING,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="exception non applicable",
            chunk_ids=(built.chunks[0].chunk_id,),
            details=(
                ("measured_characters", 7),
                ("max_characters", 6),
                ("excess_characters", 1),
            ),
        )
        report = ChunkSetValidator().validate(
            document_,
            ChunkSetCandidate(
                **{
                    **built.__dict__,
                    "diagnostics": (oversized,),
                }
            ),
        )
        assert "chunk_size_limit_respected" in report.failed_checks

    def test_chunks_within_the_limit_pass(self):
        report = validate(candidate([(0, 4), (2, 6), (4, 10)]))
        assert "chunk_size_limit_respected" in report.passed_checks


class TestConfigurationConsistency:
    def test_policy_mismatch_is_rejected(self):
        # Overlap déclaré > 0 mais politique DISJOINT : correspondance
        # stratégie/configuration/politique violée (07B §10.3).
        report = validate(
            candidate(
                [(0, 6), (4, 10)],
                policy=CoveragePolicy.DISJOINT,
                configuration_=configuration(overlap=2),
            )
        )
        assert "strategy_configuration_consistent" in report.failed_checks

    def test_missing_overlap_parameter_is_rejected(self):
        report = validate(
            candidate(
                [(0, 6), (4, 10)],
                configuration_=configuration(overlap=None),
            )
        )
        assert "strategy_configuration_consistent" in report.failed_checks

    def test_invalid_window_is_rejected(self):
        report = validate(
            candidate(
                [(0, 6), (4, 10)],
                configuration_=configuration(window=-1),
            )
        )
        assert "strategy_configuration_consistent" in report.failed_checks

    def test_valid_fixed_size_configuration_is_accepted(self):
        report = validate(
            candidate(
                [(0, 6), (4, 10)],
                configuration_=configuration(overlap=2),
            )
        )
        assert "strategy_configuration_consistent" in report.passed_checks

    def test_structure_aware_ignores_fixed_size_parameters(self):
        document_, built = candidate(
            [(0, 10)],
            strategy="structure_aware",
            policy=CoveragePolicy.DISJOINT,
            configuration_=configuration(
                max_characters=10,
                overlap=5,
                preference="sentence",
                window=3,
            ),
        )
        report = ChunkSetValidator().validate(document_, built)
        assert "strategy_configuration_consistent" in report.passed_checks


class TestFailureDiagnostics:
    def test_expected_and_measured_values_are_reported(self):
        document_, built = candidate([(0, 6), (5, 10)])
        report = ChunkSetValidator().validate(document_, built)
        diagnostics = failure_diagnostics(report, built)
        overlap_diagnostics = [
            diagnostic
            for diagnostic in diagnostics
            if diagnostic.code == "FIXED_SIZE_OVERLAP_INVALID"
        ]
        assert overlap_diagnostics
        details = dict(overlap_diagnostics[0].details)
        assert details["expected_overlap_characters"] == 0
        assert details["measured_intersection"] == 1

    def test_failure_diagnostics_still_work_without_candidate(self):
        report = validate(candidate([(0, 6), (5, 10)]))
        diagnostics = failure_diagnostics(report)
        assert all(diagnostic.severity is DiagnosticSeverity.ERROR for diagnostic in diagnostics)
