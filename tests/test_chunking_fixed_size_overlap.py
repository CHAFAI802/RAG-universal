"""Tests de couverture et de chevauchement Fixed-Size (07B §6, §8, §13.5)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest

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
    ChunkSet,
    ChunkSetCandidate,
    CoveragePolicy,
)
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.strategies.fixed_size import FixedSizeStrategy
from app.modules.chunking.validation.chunk_set_validator import (
    ChunkSetValidator,
    failure_diagnostics,
)
from app.modules.preparation.document_model import DocumentRepresentation


def document(text: str) -> DocumentRepresentation:
    return DocumentRepresentation(text=text, source_format="txt")


def configuration(
    max_characters: int,
    *,
    overlap: int = 0,
    preference: str = "sentence",
    window: int = 0,
) -> ChunkingConfiguration:
    return ChunkingConfiguration(
        max_characters=max_characters,
        overlap_characters=overlap,
        boundary_preference=preference,
        boundary_search_window=window,
    )


def segment(
    text: str,
    *,
    max_characters: int,
    overlap: int = 0,
    preference: str = "sentence",
    window: int = 0,
):
    return FixedSizeStrategy().segment(
        document(text),
        configuration(
            max_characters,
            overlap=overlap,
            preference=preference,
            window=window,
        ),
    )


def run(
    text: str,
    *,
    max_characters: int,
    overlap: int = 0,
    preference: str = "sentence",
    window: int = 0,
) -> ChunkSet:
    return ChunkingManager().chunk(
        document(text),
        configuration=configuration(
            max_characters,
            overlap=overlap,
            preference=preference,
            window=window,
        ),
        strategy_name="fixed_size",
    )


def intervals(result) -> list[tuple[int, int]]:
    return [(item.start, item.end) for item in result.candidates]


class TestNoOverlap:
    def test_consecutive_chunks_are_contiguous(self):
        result = segment("abcdefghij", max_characters=4)
        assert intervals(result) == [(0, 4), (4, 8), (8, 10)]

    def test_coverage_is_a_complete_partition(self):
        text = "abcdefghijklmnopqrst"
        result = run(text, max_characters=6)
        ranges = [(chunk.start, chunk.end) for chunk in result.chunks]
        cursor = 0
        for start, end in ranges:
            assert start == cursor
            cursor = end
        assert cursor == len(text)

    def test_policy_is_disjoint(self):
        chunk_set = run("abcdefghijkl", max_characters=5, overlap=0)
        assert chunk_set.coverage_policy is CoveragePolicy.DISJOINT
        assert chunk_set.validation_report.valid is True

    def test_no_intersection_between_non_consecutive_chunks(self):
        chunk_set = run("abcdefghijklmnop", max_characters=4)
        chunks = chunk_set.chunks
        for index, first in enumerate(chunks):
            for second in chunks[index + 1 :]:
                assert max(0, first.end - second.start) == 0


class TestPositiveOverlap:
    def test_progression_uses_the_produced_end(self):
        result = segment("0123456789", max_characters=4, overlap=2)
        assert intervals(result) == [(0, 4), (2, 6), (4, 8), (6, 10)]

    def test_intersection_between_consecutive_chunks_is_exact(self):
        result = segment("0123456789", max_characters=4, overlap=2)
        for first, second in zip(result.candidates, result.candidates[1:]):
            assert first.end - second.start == 2

    def test_starts_strictly_increase(self):
        result = segment("0123456789", max_characters=4, overlap=2)
        starts = [item.start for item in result.candidates]
        assert starts == sorted(starts)
        assert all(
            later > earlier for earlier, later in zip(starts, starts[1:])
        )

    def test_coverage_has_no_gap_and_ends_at_end_of_document(self):
        text = "0123456789"
        result = segment(text, max_characters=4, overlap=2)
        assert result.candidates[0].start == 0
        assert result.candidates[-1].end == len(text)
        for first, second in zip(result.candidates, result.candidates[1:]):
            assert second.start < first.end

    def test_shortened_chunk_shifts_the_next_start(self):
        text = "aaa bbb ccc ddd"
        result = segment(
            text, max_characters=7, overlap=3, preference="whitespace", window=5
        )
        assert intervals(result)[0] == (0, 4)
        assert intervals(result)[1][0] == 4 - 3
        for first, second in zip(result.candidates, result.candidates[1:]):
            assert first.end - second.start == 3

    def test_overlap_close_to_maximum_remains_valid(self):
        result = segment("abcdefghijklmno", max_characters=10, overlap=9)
        # Pas de pas fixe : la progression vaut `end_i - overlap`, soit 1 ici.
        assert intervals(result) == [
            (0, 10),
            (1, 11),
            (2, 12),
            (3, 13),
            (4, 14),
            (5, 15),
        ]
        chunk_set = run("abcdefghijklmno", max_characters=10, overlap=9)
        assert chunk_set.validation_report.valid is True
        assert all(
            first.end - second.start == 9
            for first, second in zip(chunk_set.chunks, chunk_set.chunks[1:])
        )

    def test_policy_is_declared_overlap(self):
        chunk_set = run("0123456789", max_characters=4, overlap=2)
        assert chunk_set.coverage_policy is CoveragePolicy.DECLARED_OVERLAP
        assert chunk_set.validation_report.valid is True


class TestNonConsecutiveIntersections:
    def test_reference_sequence_from_the_contract(self):
        text = "x" * 48
        result = segment(text, max_characters=42, overlap=40)
        assert intervals(result) == [(0, 42), (2, 44), (4, 46), (6, 48)]
        first, second, third, fourth = result.candidates
        assert first.end - second.start == 40
        assert max(0, first.end - third.start) == 38
        assert max(0, first.end - fourth.start) == 36

    def test_validation_accepts_the_contract_reference_sequence(self):
        chunk_set = run("x" * 48, max_characters=42, overlap=40)
        assert chunk_set.validation_report.valid is True
        assert "declared_overlap_exact" in chunk_set.validation_report.passed_checks
        assert "no_undeclared_overlap" in chunk_set.validation_report.passed_checks

    def test_non_consecutive_intersections_stay_below_declared_overlap(self):
        chunk_set = run("y" * 60, max_characters=20, overlap=15)
        chunks = chunk_set.chunks
        for index, first in enumerate(chunks):
            for later in chunks[index + 2 :]:
                intersection = max(0, first.end - later.start)
                assert intersection < 15

    def test_identical_text_at_disjoint_positions_is_not_an_overlap(self):
        text = "same words here. same words here. same words here."
        chunk_set = run(text, max_characters=18, overlap=0)
        assert chunk_set.validation_report.valid is True
        # Les mêmes mots apparaissent à des positions disjointes : aucune
        # erreur de chevauchement ne doit être signalée.
        assert all(
            first.end <= second.start
            for first, second in zip(chunk_set.chunks, chunk_set.chunks[1:])
        )


class TestSingleChunkCases:
    def test_single_chunk_without_overlap(self):
        result = segment("short text", max_characters=100)
        assert intervals(result) == [(0, 10)]

    def test_single_chunk_with_positive_overlap_materialises_nothing(self):
        chunk_set = run("short text", max_characters=100, overlap=40)
        assert len(chunk_set.chunks) == 1
        assert (chunk_set.chunks[0].start, chunk_set.chunks[0].end) == (0, 10)
        # La politique reste déterminée par la configuration déclarée.
        assert chunk_set.coverage_policy is CoveragePolicy.DECLARED_OVERLAP
        assert chunk_set.validation_report.valid is True

    def test_document_shorter_than_overlap_is_a_valid_single_chunk(self):
        chunk_set = run("01234567890123456789", max_characters=100, overlap=40)
        assert len(chunk_set.chunks) == 1
        assert chunk_set.chunks[0].end == 20
        assert chunk_set.validation_report.valid is True

    def test_non_terminal_chunk_shorter_than_overlap_is_impossible(self):
        chunk_set = run("abcdefghijklmnopqrstuvwxyz", max_characters=10, overlap=6)
        for chunk in chunk_set.chunks[:-1]:
            assert chunk.end - chunk.start > 6

    def test_last_chunk_may_be_shorter_than_maximum(self):
        chunk_set = run("abcdefghijklmnop", max_characters=6, overlap=2)
        assert chunk_set.chunks[-1].character_count <= 6
        assert chunk_set.chunks[-1].end == 16


class TestOverlapValidation:
    TEXT = "abcdefghij"

    def _candidate(self, intervals: list[tuple[int, int]], overlap: int):
        document_ = document(self.TEXT)
        chunk_set_id = uuid4()
        chunks = tuple(
            Chunk(
                chunk_id=uuid4(),
                chunk_set_id=chunk_set_id,
                ordinal=ordinal,
                content=self.TEXT[start:end],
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
            for ordinal, (start, end) in enumerate(intervals)
        )
        fingerprints = FingerprintBuilder()
        return document_, ChunkSetCandidate(
            chunk_set_id=chunk_set_id,
            document_id=document_.document_id,
            schema_version="1.0.0",
            input_sha256=fingerprints.text_sha256(document_),
            input_representation_sha256=fingerprints.representation_sha256(
                document_
            ),
            representation_fingerprint_version=(
                REPRESENTATION_FINGERPRINT_VERSION
            ),
            input_character_count=len(self.TEXT),
            source_format=document_.source_format,
            document_provenance=document_.provenance,
            resources=document_.resources,
            strategy="fixed_size",
            strategy_version="1.0.0",
            configuration=configuration(10, overlap=overlap),
            coverage_policy=CoveragePolicy.DECLARED_OVERLAP,
            chunks=chunks,
            diagnostics=(),
            created_at=datetime.now(timezone.utc),
        )

    def test_non_conforming_consecutive_intersection_is_rejected(self):
        document_, candidate = self._candidate([(0, 5), (4, 9), (8, 10)], 3)
        report = ChunkSetValidator().validate(document_, candidate)
        assert report.valid is False
        assert report.failed_checks == (
            "declared_overlap_exact",
            "no_undeclared_overlap",
        )

    def test_diagnostic_exposes_expected_and_measured_values(self):
        document_, candidate = self._candidate([(0, 5), (4, 9), (8, 10)], 3)
        report = ChunkSetValidator().validate(document_, candidate)
        diagnostics = failure_diagnostics(report, candidate)
        assert {diagnostic.code for diagnostic in diagnostics} == {
            "FIXED_SIZE_OVERLAP_INVALID"
        }
        details = dict(diagnostics[0].details)
        assert details["expected_overlap_characters"] == 3
        assert details["measured_intersection"] == 1

    def test_conforming_intervals_pass_the_declared_checks(self):
        document_, candidate = self._candidate([(0, 5), (2, 9), (6, 10)], 3)
        report = ChunkSetValidator().validate(document_, candidate)
        assert report.failed_checks == ()
        assert "declared_overlap_exact" in report.passed_checks
        assert "no_undeclared_overlap" in report.passed_checks

    def test_disjoint_checks_are_not_applied_under_declared_overlap(self):
        document_, candidate = self._candidate([(0, 5), (2, 9), (6, 10)], 3)
        report = ChunkSetValidator().validate(document_, candidate)
        assert "chunk_ranges_disjoint" not in report.passed_checks
        assert "no_text_duplication" not in report.passed_checks
