"""Validation finale du ChunkSet candidat (sections 8 et 11.12).

Le validateur ne répare jamais un candidat : il constate et rapporte. Un
candidat invalide ne peut jamais devenir public.
"""

from __future__ import annotations

from app.modules.chunking.components.boundary_detector import BoundaryDetector
from app.modules.chunking.components.fingerprint_builder import (
    REPRESENTATION_FINGERPRINT_VERSION,
    FingerprintBuilder,
)
from app.modules.chunking.components.hierarchy_builder import HierarchyBuilder
from app.modules.chunking.components.structural_unit_builder import (
    StructuralUnitBuilder,
    is_textual_unit,
)
from app.modules.chunking.models.chunk import ContentSpanOrigin
from app.modules.chunking.models.chunk_set import (
    ChunkSetCandidate,
    CoveragePolicy,
)
from app.modules.chunking.models.diagnostics import (
    ChunkSetValidationReport,
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
)
from app.modules.chunking.models.structure import BoundaryDisposition
from app.modules.preparation.document_model import DocumentRepresentation

REQUIRED_CHECKS: tuple[str, ...] = (
    "chunk_ids_unique",
    "chunk_ownership_valid",
    "ordinals_contiguous",
    "chunk_bounds_valid",
    "chunk_content_matches_source",
    "content_spans_partition_chunk",
    "represented_references_valid",
    "context_references_valid",
    "chunk_ranges_disjoint",
    "full_text_coverage",
    "no_text_duplication",
    "structural_boundaries_respected",
    "input_sha256_valid",
    "representation_sha256_valid",
    "strategy_configuration_consistent",
    "diagnostics_consistent",
)

CHECK_CODES: dict[str, str] = {
    "chunk_ids_unique": "CHUNK_ID_DUPLICATED",
    "chunk_ownership_valid": "CHUNK_OWNERSHIP_INVALID",
    "ordinals_contiguous": "CHUNK_ORDINAL_INVALID",
    "chunk_bounds_valid": "INVALID_CHUNK_BOUNDARIES",
    "chunk_content_matches_source": "CHUNK_CONTENT_MISMATCH",
    "content_spans_partition_chunk": "CHUNK_REFERENCE_INVALID",
    "represented_references_valid": "CHUNK_REFERENCE_INVALID",
    "context_references_valid": "CHUNK_REFERENCE_INVALID",
    "chunk_ranges_disjoint": "CHUNK_OVERLAP",
    "full_text_coverage": "TEXT_COVERAGE_GAP",
    "no_text_duplication": "TEXT_COVERAGE_DUPLICATION",
    "structural_boundaries_respected": "STRUCTURAL_BOUNDARY_VIOLATION",
    "input_sha256_valid": "INPUT_FINGERPRINT_MISMATCH",
    "representation_sha256_valid": "REPRESENTATION_FINGERPRINT_MISMATCH",
    "strategy_configuration_consistent": "CONFIGURATION_METADATA_MISMATCH",
    "diagnostics_consistent": "VALIDATION_REPORT_INVALID",
}


def failure_diagnostics(
    report: ChunkSetValidationReport,
) -> tuple[ChunkingDiagnostic, ...]:
    return tuple(
        ChunkingDiagnostic(
            code=CHECK_CODES.get(check, "VALIDATION_REPORT_INVALID"),
            severity=DiagnosticSeverity.ERROR,
            phase=ChunkingPhase.CHUNK_VALIDATION,
            message=f"Le contrôle de validation {check!r} a échoué.",
            details=(("check", check),),
        )
        for check in report.failed_checks
    )


class ChunkSetValidator:
    """Contrôle l'intégrité complète d'un `ChunkSetCandidate`."""

    def __init__(self) -> None:
        self._fingerprints = FingerprintBuilder()

    def validate(
        self,
        document: DocumentRepresentation,
        candidate: ChunkSetCandidate,
    ) -> ChunkSetValidationReport:
        text = document.text
        chunks = tuple(candidate.chunks)
        passed: list[str] = []
        failed: list[str] = []

        def check(name: str, predicate) -> bool:
            try:
                result = bool(predicate())
            except Exception:  # une structure malformée échoue sans réparation
                result = False
            (passed if result else failed).append(name)
            return result

        chunk_ids = [chunk.chunk_id for chunk in chunks]

        check("chunk_ids_unique", lambda: len(set(chunk_ids)) == len(chunk_ids))
        check(
            "chunk_ownership_valid",
            lambda: all(
                chunk.chunk_set_id == candidate.chunk_set_id for chunk in chunks
            ),
        )
        check(
            "ordinals_contiguous",
            lambda: tuple(chunk.ordinal for chunk in chunks)
            == tuple(range(len(chunks))),
        )
        check(
            "chunk_bounds_valid",
            lambda: all(
                type(chunk.start) is int
                and type(chunk.end) is int
                and 0 <= chunk.start < chunk.end <= len(text)
                and chunk.character_count == len(chunk.content)
                and chunk.content.strip() != ""
                for chunk in chunks
            ),
        )
        check(
            "chunk_content_matches_source",
            lambda: all(
                chunk.content == text[chunk.start:chunk.end] for chunk in chunks
            ),
        )
        check(
            "content_spans_partition_chunk",
            lambda: all(
                self._spans_partition(chunk)
                and all(
                    span.element_id is None
                    or span.element_id
                    in {
                        reference.element_id
                        for reference in chunk.represented_elements
                    }
                    for span in chunk.content_spans
                    if span.origin is ContentSpanOrigin.DOCUMENT_ELEMENT
                )
                for chunk in chunks
            ),
        )

        known_element_ids = {
            element.element_id for element in document.elements
        }
        check(
            "represented_references_valid",
            lambda: all(
                self._references_valid(
                    chunk.represented_elements,
                    chunk.context_elements,
                    known_element_ids,
                    expect_roles=False,
                )
                for chunk in chunks
            ),
        )
        check(
            "context_references_valid",
            lambda: all(
                all(reference.context_roles for reference in chunk.context_elements)
                and self._references_valid(
                    chunk.represented_elements,
                    chunk.context_elements,
                    known_element_ids,
                    expect_roles=True,
                )
                for chunk in chunks
            ),
        )

        ranges = [(chunk.start, chunk.end) for chunk in chunks]
        check("chunk_ranges_disjoint", lambda: self._disjoint(ranges))
        check(
            "full_text_coverage",
            lambda: self._partition_text(ranges, len(text)),
        )
        check(
            "no_text_duplication",
            lambda: sum(end - start for start, end in ranges) == len(text)
            and self._disjoint(ranges),
        )
        check(
            "structural_boundaries_respected",
            lambda: self._boundaries_respected(document, chunks),
        )
        check(
            "input_sha256_valid",
            lambda: self._fingerprints.text_sha256(document)
            == candidate.input_sha256,
        )
        check(
            "representation_sha256_valid",
            lambda: self._fingerprints.representation_sha256(document)
            == candidate.input_representation_sha256,
        )
        check(
            "strategy_configuration_consistent",
            lambda: self._configuration_consistent(document, candidate),
        )
        check(
            "diagnostics_consistent",
            lambda: self._diagnostics_consistent(candidate, chunks),
        )

        ordered_passed = tuple(
            name for name in REQUIRED_CHECKS if name in passed
        )
        ordered_failed = tuple(
            name for name in REQUIRED_CHECKS if name in failed
        )
        return ChunkSetValidationReport(
            valid=not ordered_failed,
            checked_chunk_count=len(chunks),
            checked_character_count=sum(end - start for start, end in ranges),
            passed_checks=ordered_passed,
            failed_checks=ordered_failed,
            diagnostic_codes=tuple(
                sorted({diagnostic.code for diagnostic in candidate.diagnostics})
            ),
        )

    # ------------------------------------------------------------------
    # Contrôles unitaires
    # ------------------------------------------------------------------

    @staticmethod
    def _spans_partition(chunk) -> bool:
        if not chunk.content_spans:
            return False
        cursor = chunk.start
        for span in chunk.content_spans:
            if span.start != cursor or span.end <= span.start:
                return False
            if span.origin is ContentSpanOrigin.DOCUMENT_ELEMENT:
                if not span.element_id:
                    return False
            elif span.element_id is not None:
                return False
            cursor = span.end
        return cursor == chunk.end

    @staticmethod
    def _references_valid(
        represented,
        context,
        known_element_ids: set[str],
        *,
        expect_roles: bool,
    ) -> bool:
        represented_ids = [reference.element_id for reference in represented]
        context_ids = [reference.element_id for reference in context]
        if len(set(represented_ids)) != len(represented_ids):
            return False
        if len(set(context_ids)) != len(context_ids):
            return False
        if set(represented_ids) & set(context_ids):
            return False
        if any(element_id not in known_element_ids for element_id in represented_ids):
            return False
        if any(element_id not in known_element_ids for element_id in context_ids):
            return False
        if any(reference.context_roles for reference in represented):
            return False
        if expect_roles and any(not reference.context_roles for reference in context):
            return False
        if any(reference.context_text is not None and not isinstance(reference.context_text, str) for reference in context):
            return False
        return True

    @staticmethod
    def _disjoint(ranges) -> bool:
        ordered = sorted(ranges)
        for previous, current in zip(ordered, ordered[1:]):
            if current[0] < previous[1]:
                return False
        return True

    @staticmethod
    def _partition_text(ranges, text_length: int) -> bool:
        if not ranges:
            return False
        ordered = sorted(ranges)
        cursor = 0
        for start, end in ordered:
            if start != cursor:
                return False
            cursor = end
        return cursor == text_length

    def _boundaries_respected(
        self,
        document: DocumentRepresentation,
        chunks,
    ) -> bool:
        hierarchy = HierarchyBuilder().build(document)
        built = StructuralUnitBuilder().build(document, hierarchy.structure)
        boundaries = BoundaryDetector().detect(
            document,
            hierarchy.structure,
            built.units,
        )
        starts = {chunk.start for chunk in chunks}
        if 0 not in starts:
            return False
        boundary_positions = {boundary.position for boundary in boundaries.boundaries}
        for boundary in boundaries.boundaries:
            if boundary.disposition is BoundaryDisposition.MANDATORY:
                if boundary.position not in starts:
                    return False
            if boundary.disposition is BoundaryDisposition.FORBIDDEN:
                if boundary.position in starts:
                    return False
        for start in starts - {0}:
            if start not in boundary_positions:
                return False
        textual_units = [
            unit
            for unit in built.units
            if is_textual_unit(unit, document.text)
        ]
        for start in starts:
            for unit in textual_units:
                if unit.start is None or unit.end is None:
                    continue
                if unit.start < start < unit.end:
                    return False
        return True

    @staticmethod
    def _configuration_consistent(
        document: DocumentRepresentation,
        candidate: ChunkSetCandidate,
    ) -> bool:
        configuration = candidate.configuration
        if type(configuration.max_characters) is not int:
            return False
        if configuration.max_characters <= 0:
            return False
        return (
            candidate.strategy == "structure_aware"
            and candidate.strategy_version == "1.0.0"
            and candidate.schema_version == "1.0.0"
            and candidate.representation_fingerprint_version
            == REPRESENTATION_FINGERPRINT_VERSION
            and candidate.coverage_policy is CoveragePolicy.DISJOINT
            and candidate.input_character_count == len(document.text)
            and candidate.document_id == document.document_id
            and candidate.source_format == document.source_format
            and candidate.document_provenance == document.provenance
            and candidate.resources == document.resources
        )

    @staticmethod
    def _diagnostics_consistent(candidate: ChunkSetCandidate, chunks) -> bool:
        ordinal_by_id = {chunk.chunk_id: chunk.ordinal for chunk in chunks}
        for diagnostic in candidate.diagnostics:
            if diagnostic.severity is DiagnosticSeverity.ERROR:
                return False
            if any(
                chunk_id not in ordinal_by_id for chunk_id in diagnostic.chunk_ids
            ):
                return False
            if len(set(diagnostic.chunk_ids)) != len(diagnostic.chunk_ids):
                return False
            ordinals = [ordinal_by_id[chunk_id] for chunk_id in diagnostic.chunk_ids]
            if ordinals != sorted(ordinals):
                return False
        return True


__all__ = [
    "CHECK_CODES",
    "ChunkSetValidator",
    "REQUIRED_CHECKS",
    "failure_diagnostics",
]
