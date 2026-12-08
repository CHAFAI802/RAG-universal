"""Validation finale du ChunkSet candidat (sections 8 et 11.12).

Le validateur ne répare jamais un candidat : il constate et rapporte. Un
candidat invalide ne peut jamais devenir public.
"""

from __future__ import annotations

from uuid import UUID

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
from app.modules.chunking.models.chunk import (
    ChunkElementReference,
    ContentSpanOrigin,
    ContextRole,
)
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
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentRepresentation,
)

REQUIRED_CHECKS: tuple[str, ...] = (
    "chunk_ids_typed",
    "chunk_ids_unique",
    "chunk_ownership_valid",
    "ordinals_contiguous",
    "document_order_valid",
    "chunk_bounds_valid",
    "chunk_content_matches_source",
    "chunk_size_limit_respected",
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
    "chunk_ids_typed": "CHUNK_ID_INVALID",
    "chunk_ids_unique": "CHUNK_ID_DUPLICATED",
    "chunk_ownership_valid": "CHUNK_OWNERSHIP_INVALID",
    "ordinals_contiguous": "CHUNK_ORDINAL_INVALID",
    "document_order_valid": "DOCUMENT_ORDER_VIOLATION",
    "chunk_bounds_valid": "INVALID_CHUNK_BOUNDARIES",
    "chunk_content_matches_source": "CHUNK_CONTENT_MISMATCH",
    "chunk_size_limit_respected": "CHUNK_SIZE_LIMIT_EXCEEDED",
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

        check(
            "chunk_ids_typed",
            lambda: isinstance(candidate.chunk_set_id, UUID)
            and all(
                isinstance(chunk.chunk_id, UUID)
                and isinstance(chunk.chunk_set_id, UUID)
                for chunk in chunks
            ),
        )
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
            "document_order_valid",
            lambda: tuple(chunk.ordinal for chunk in chunks)
            == tuple(range(len(chunks)))
            and tuple(chunk.start for chunk in chunks)
            == tuple(sorted(chunk.start for chunk in chunks)),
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
            "chunk_size_limit_respected",
            lambda: self._size_limit_respected(document, candidate, chunks),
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

        elements_by_id = {
            element.element_id: element for element in document.elements
        }
        check(
            "represented_references_valid",
            lambda: all(
                self._references_valid(
                    chunk.represented_elements,
                    chunk.context_elements,
                    elements_by_id,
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
                    elements_by_id,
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
    def _same_value(left, right) -> bool:
        """Égalité stricte, type compris (None reste None, True n'est pas 1)."""

        if left is None or right is None:
            return left is None and right is None
        return type(left) is type(right) and left == right

    @classmethod
    def _reference_matches_element(
        cls,
        reference: ChunkElementReference,
        element: DocumentElement,
    ) -> bool:
        """Vérifie que la référence conserve exactement l'élément d'origine.

        Seuls `context_roles` et `context_text`, propres à la référence
        contextuelle, sont contrôlés séparément (contrat 8.4 et 9.1).
        """

        return (
            reference.element_id == element.element_id
            and reference.element_type is element.element_type
            and cls._same_value(reference.order, element.order)
            and cls._same_value(reference.start, element.start)
            and cls._same_value(reference.end, element.end)
            and cls._same_value(reference.source_start, element.source_start)
            and cls._same_value(reference.source_end, element.source_end)
            and cls._same_value(reference.level, element.level)
            and cls._same_value(reference.parent_id, element.parent_id)
            and reference.child_ids == element.child_ids
            and reference.provenance == element.provenance
            and reference.evidence == element.evidence
            and reference.recognition is element.recognition
            and cls._same_value(reference.confidence, element.confidence)
            and cls._same_value(reference.uncertain, element.uncertain)
            and reference.resource == element.resource
            and cls._same_value(reference.fidelity, element.fidelity)
        )

    @classmethod
    def _context_fields_valid(
        cls,
        reference: ChunkElementReference,
        element: DocumentElement,
        *,
        is_context: bool,
    ) -> bool:
        roles = reference.context_roles
        if not isinstance(roles, tuple):
            return False
        if any(not isinstance(role, ContextRole) for role in roles):
            return False
        if len(set(roles)) != len(roles):
            return False
        if is_context:
            if not roles:
                return False
        elif roles:
            return False
        if reference.context_text is not None:
            if not isinstance(reference.context_text, str):
                return False
            if reference.context_text != element.content:
                return False
        return True

    @classmethod
    def _references_valid(
        cls,
        represented,
        context,
        elements_by_id: dict[str, DocumentElement],
    ) -> bool:
        represented_ids = [reference.element_id for reference in represented]
        context_ids = [reference.element_id for reference in context]
        if len(set(represented_ids)) != len(represented_ids):
            return False
        if len(set(context_ids)) != len(context_ids):
            return False
        if set(represented_ids) & set(context_ids):
            return False
        for reference in (*represented, *context):
            element = elements_by_id.get(reference.element_id)
            if element is None:
                return False
            if not cls._reference_matches_element(reference, element):
                return False
        for reference in represented:
            if not cls._context_fields_valid(
                reference,
                elements_by_id[reference.element_id],
                is_context=False,
            ):
                return False
            if reference.context_text is not None:
                # Une référence représentée n'utilise jamais context_text (8.4).
                return False
        for reference in context:
            if not cls._context_fields_valid(
                reference,
                elements_by_id[reference.element_id],
                is_context=True,
            ):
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

    def _size_limit_respected(
        self,
        document: DocumentRepresentation,
        candidate: ChunkSetCandidate,
        chunks,
    ) -> bool:
        """Contrôle indépendant de `max_characters` (sections 6.3, 7.3 et 7.5).

        Un dépassement n'est accepté que si le chunk contient exactement un
        groupe indivisible réellement surdimensionné, intact, sans autre unité
        regroupée, et accompagné du diagnostic `OVERSIZED_INDIVISIBLE_UNIT`
        qui le mesure. Les séparateurs externes restent attribués au chunk
        voisin selon la section 6.7.
        """

        limit = candidate.configuration.max_characters
        if type(limit) is not int or limit <= 0:
            return False

        text = document.text
        hierarchy = HierarchyBuilder().build(document)
        built = StructuralUnitBuilder().build(document, hierarchy.structure)
        sequence = sorted(
            (
                unit
                for unit in built.units
                if is_textual_unit(unit, text)
            ),
            key=lambda unit: (unit.start, unit.order, unit.unit_id),
        )
        groups: list[list] = []
        for unit in sequence:
            if (
                groups
                and unit.indivisible_group_id is not None
                and unit.indivisible_group_id
                == groups[-1][-1].indivisible_group_id
            ):
                groups[-1].append(unit)
            else:
                groups.append([unit])
        group_ranges: list[tuple[int, int, tuple[str, ...]]] = []
        for group in groups:
            start = group[0].start
            end = group[-1].end
            if start is None or end is None or end <= start:
                return False
            element_ids = tuple(
                dict.fromkeys(
                    element_id
                    for unit in group
                    for element_id in unit.element_ids
                )
            )
            group_ranges.append((start, end, element_ids))

        oversized_diagnostics = [
            diagnostic
            for diagnostic in candidate.diagnostics
            if diagnostic.code == "OVERSIZED_INDIVISIBLE_UNIT"
        ]
        for diagnostic in oversized_diagnostics:
            if not diagnostic.chunk_ids:
                return False

        chunk_by_id = {chunk.chunk_id: chunk for chunk in chunks}
        for diagnostic in oversized_diagnostics:
            if len(set(diagnostic.chunk_ids)) != len(diagnostic.chunk_ids):
                return False
            if any(
                chunk_id not in chunk_by_id
                for chunk_id in diagnostic.chunk_ids
            ):
                return False

        for chunk in chunks:
            size = len(text[chunk.start:chunk.end])
            attached = [
                diagnostic
                for diagnostic in oversized_diagnostics
                if chunk.chunk_id in diagnostic.chunk_ids
            ]
            contained = [
                group
                for group in group_ranges
                if chunk.start <= group[0] and group[1] <= chunk.end
            ]

            if size <= limit:
                # Un chunk dans la limite ne peut pas invoquer l'exception
                # oversized : le diagnostic serait sans objet (7.3, 7.5).
                if attached:
                    return False
                continue

            # Le dépassement ne peut recouvrir qu'un unique groupe indivisible.
            if len(contained) != 1:
                return False
            group_start, group_end, group_element_ids = contained[0]
            measured = group_end - group_start
            if text[chunk.start:group_start].strip():
                return False
            if text[group_end:chunk.end].strip():
                return False

            if measured <= limit:
                # Le groupe tient seul : le dépassement du chunk provient
                # uniquement des séparateurs externes attribués au chunk
                # selon la section 6.7. Aucun diagnostic oversized n'est dû.
                if attached:
                    return False
                continue

            # Groupe réellement surdimensionné : exception 7.5 obligatoire.
            if len(attached) != 1:
                return False

            diagnostic = attached[0]
            if diagnostic.chunk_ids != (chunk.chunk_id,):
                return False
            if diagnostic.severity is not DiagnosticSeverity.WARNING:
                return False
            details = dict(diagnostic.details)
            if details.get("measured_characters") != measured:
                return False
            if details.get("max_characters") != limit:
                return False
            if details.get("excess_characters") != measured - limit:
                return False
            if diagnostic.start != group_start or diagnostic.end != group_end:
                return False
            if tuple(diagnostic.element_ids) != group_element_ids:
                return False

        # Aucun groupe indivisible surdimensionné ne peut être divisé ni omis.
        for group_start, group_end, _ in group_ranges:
            if group_end - group_start <= limit:
                continue
            hosts = [
                chunk
                for chunk in chunks
                if chunk.start <= group_start and group_end <= chunk.end
            ]
            if len(hosts) != 1:
                return False
        return True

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
