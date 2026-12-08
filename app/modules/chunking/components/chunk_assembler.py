"""Assemblage déterministe des unités en chunks (sections 6 et 7).

L'assembleur est l'unique responsable du parcours glouton de gauche à droite,
de la mesure des plages, de l'application de `max_characters`, de l'attribution
des séparateurs, des `content_spans` et des références. Il ne génère aucun UUID.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.modules.chunking.components.structural_unit_builder import (
    is_textual_unit,
)
from app.modules.chunking.exceptions import SegmentationIntegrityError
from app.modules.chunking.models.chunk import (
    ChunkCandidate,
    ChunkContentSpan,
    ChunkElementReference,
    ContentSpanOrigin,
    ContextRole,
)
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
    sort_diagnostics,
)
from app.modules.chunking.models.structure import (
    BoundaryCandidate,
    BoundaryDisposition,
    ChunkAssemblyResult,
    DocumentStructure,
    StructuralUnit,
    StructuralUnitKind,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
)

_PHASE = ChunkingPhase.CHUNK_ASSEMBLY

_CONTAINER_UNITS = {StructuralUnitKind.LIST_GROUP, StructuralUnitKind.TABLE_GROUP}
_NON_SPAN_TYPES = {
    DocumentElementType.LIST,
    DocumentElementType.TABLE,
    DocumentElementType.DOCUMENT,
    DocumentElementType.SECTION,
    DocumentElementType.PAGE_BREAK,
}
_ROLE_ORDER = {
    ContextRole.EXPLICIT_ANCESTOR: 0,
    ContextRole.HEADING_CONTEXT: 1,
    ContextRole.STRUCTURAL_CONTAINER: 2,
    ContextRole.ASSOCIATED_RESOURCE: 3,
}


@dataclass(frozen=True)
class _Group:
    units: tuple[StructuralUnit, ...]

    @property
    def first(self) -> StructuralUnit:
        return self.units[0]

    @property
    def last(self) -> StructuralUnit:
        return self.units[-1]

    @property
    def start(self) -> int:
        return self.first.start  # type: ignore[return-value]

    @property
    def end(self) -> int:
        return self.last.end  # type: ignore[return-value]

    @property
    def element_ids(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                element_id
                for unit in self.units
                for element_id in unit.element_ids
            )
        )


class ChunkAssembler:
    """Regroupe les unités en plages continues exactes et traçables."""

    def assemble(
        self,
        document: DocumentRepresentation,
        structure: DocumentStructure,
        units: tuple[StructuralUnit, ...],
        boundaries: tuple[BoundaryCandidate, ...],
        configuration: ChunkingConfiguration,
    ) -> ChunkAssemblyResult:
        self._document = document
        self._text = document.text
        self._structure = structure
        self._configuration = configuration
        self._elements: dict[str, DocumentElement] = {
            element.element_id: element for element in document.elements
        }
        self._order_index = {
            element_id: index
            for index, element_id in enumerate(structure.ordered_element_ids)
        }
        self._diagnostics: list[ChunkingDiagnostic] = []

        sequence = sorted(
            (unit for unit in units if is_textual_unit(unit, self._text)),
            key=lambda unit: (unit.start, unit.order, unit.unit_id),
        )
        groups = self._groups(sequence)
        boundary_by_pair = {
            (boundary.left_unit_id, boundary.right_unit_id): boundary
            for boundary in boundaries
        }

        chunk_starts = self._chunk_starts(groups, boundary_by_pair)
        candidates = [
            self._candidate(
                start,
                chunk_starts[index + 1] if index + 1 < len(chunk_starts) else len(self._text),
                sequence,
            )
            for index, start in enumerate(chunk_starts)
        ]

        for candidate in candidates:
            if not candidate.content.strip():
                raise SegmentationIntegrityError(
                    "Un chunk vide ou composé uniquement de séparateurs a été produit.",
                    diagnostics=(
                        ChunkingDiagnostic(
                            code="EMPTY_CHUNK",
                            severity=DiagnosticSeverity.ERROR,
                            phase=_PHASE,
                            message="Un chunk doit contenir au moins un caractère non blanc.",
                            start=candidate.start,
                            end=candidate.end,
                        ),
                    ),
                )

        return ChunkAssemblyResult(
            candidates=tuple(candidates),
            diagnostics=sort_diagnostics(tuple(self._diagnostics)),
        )

    # ------------------------------------------------------------------
    # Groupes indivisibles
    # ------------------------------------------------------------------

    def _groups(self, sequence: list[StructuralUnit]) -> list[_Group]:
        groups: list[_Group] = []
        current: list[StructuralUnit] = []
        for unit in sequence:
            if (
                current
                and unit.indivisible_group_id is not None
                and unit.indivisible_group_id == current[-1].indivisible_group_id
            ):
                current.append(unit)
                continue
            if current:
                groups.append(_Group(tuple(current)))
            current = [unit]
        if current:
            groups.append(_Group(tuple(current)))
        return groups

    def _chunk_starts(
        self,
        groups: list[_Group],
        boundary_by_pair: dict[tuple[str, str], BoundaryCandidate],
    ) -> list[int]:
        starts = [0]
        previous: _Group | None = None
        # Un chunk sans unité ne doit jamais être fermé : les séparateurs
        # initiaux sont attribués au premier chunk (contrat 6.7).
        current_has_unit = False
        limit = self._configuration.max_characters

        for group in groups:
            boundary = None
            mandatory = False

            if previous is not None:
                boundary = boundary_by_pair.get(
                    (previous.last.unit_id, group.first.unit_id)
                )
                mandatory = (
                    boundary is not None
                    and boundary.disposition is BoundaryDisposition.MANDATORY
                )

            if mandatory:
                self._validate_mandatory_group_split(
                    previous, group, boundary_by_pair
                )
                if current_has_unit and starts[-1] != group.start:
                    starts.append(group.start)
                current_has_unit = False

            measured = group.end - group.start

            if measured > limit:
                if current_has_unit:
                    self._require_permitted_boundary(
                        boundary, previous, group
                    )
                    if starts[-1] != group.start:
                        starts.append(group.start)

                self._oversized(group, measured, limit)
                current_has_unit = True
                previous = group
                continue

            if (
                current_has_unit
                and len(self._text[starts[-1]: group.end]) > limit
            ):
                self._require_permitted_boundary(
                    boundary, previous, group
                )
                starts.append(group.start)

            current_has_unit = True
            previous = group

        return starts

    @staticmethod
    def _require_permitted_boundary(
        boundary: BoundaryCandidate | None,
        previous: _Group,
        group: _Group,
    ) -> None:
        if boundary is not None and (
            boundary.disposition is BoundaryDisposition.PERMITTED
        ):
            return

        if boundary is None:
            code = "BOUNDARY_COVERAGE_INCOMPLETE"
            message = (
                "Une fermeture déclenchée par la taille ne peut pas être "
                "effectuée sans frontière structurelle résolue."
            )
        else:
            code = "STRUCTURAL_BOUNDARY_VIOLATION"
            message = (
                "Une fermeture déclenchée par la taille exige une frontière "
                "permitted. La frontière rencontrée interdit cette fermeture."
            )

        raise SegmentationIntegrityError(
            message,
            diagnostics=(
                ChunkingDiagnostic(
                    code=code,
                    severity=DiagnosticSeverity.ERROR,
                    phase=_PHASE,
                    message=message,
                    element_ids=tuple(
                        dict.fromkeys(
                            (*previous.element_ids, *group.element_ids)
                        )
                    ),
                    start=group.start,
                    end=previous.end,
                ),
            ),
        )

    @staticmethod
    def _validate_mandatory_group_split(
        previous: _Group,
        group: _Group,
        boundary_by_pair: dict[tuple[str, str], BoundaryCandidate],
    ) -> None:
        if previous.last.indivisible_group_id is None:
            return
        if (
            previous.last.indivisible_group_id
            == group.first.indivisible_group_id
        ):
            raise SegmentationIntegrityError(
                "Un groupe indivisible traverse une frontière obligatoire.",
                diagnostics=(
                    ChunkingDiagnostic(
                        code="STRUCTURAL_BOUNDARY_VIOLATION",
                        severity=DiagnosticSeverity.ERROR,
                        phase=_PHASE,
                        message=(
                            "Une frontière mandatory ne peut pas être traversée par "
                            "un groupe indivisible."
                        ),
                        element_ids=tuple(
                            dict.fromkeys(
                                (*previous.element_ids, *group.element_ids)
                            )
                        ),
                        start=group.start,
                        end=previous.end,
                    ),
                ),
            )

    def _oversized(self, group: _Group, measured: int, limit: int) -> None:
        self._diagnostics.append(
            ChunkingDiagnostic(
                code="OVERSIZED_INDIVISIBLE_UNIT",
                severity=DiagnosticSeverity.WARNING,
                phase=_PHASE,
                message=(
                    "Une unité indivisible dépasse seule max_characters et est "
                    "conservée intacte dans un chunk dédié."
                ),
                element_ids=group.element_ids,
                start=group.start,
                end=group.end,
                details=(
                    ("measured_characters", measured),
                    ("max_characters", limit),
                    ("excess_characters", measured - limit),
                ),
            )
        )

    # ------------------------------------------------------------------
    # Candidats
    # ------------------------------------------------------------------

    def _candidate(
        self,
        start: int,
        end: int,
        sequence: list[StructuralUnit],
    ) -> ChunkCandidate:
        chunk_units = tuple(
            unit
            for unit in sequence
            if unit.start is not None
            and unit.end is not None
            and unit.start >= start
            and unit.end <= end
        )
        spans: list[ChunkContentSpan] = []
        cursor = start
        for unit in chunk_units:
            assert unit.start is not None and unit.end is not None
            if unit.start > cursor:
                spans.extend(self._fill(cursor, unit.start, ()))
            spans.extend(self._unit_spans(unit))
            cursor = unit.end
        if cursor < end:
            spans.extend(self._fill(cursor, end, ()))

        self._validate_spans(spans, start, end)

        represented_ids = tuple(
            dict.fromkeys(
                span.element_id
                for span in spans
                if span.origin is ContentSpanOrigin.DOCUMENT_ELEMENT
                and span.element_id is not None
            )
        )
        represented = tuple(
            ChunkElementReference.from_element(self._elements[element_id])
            for element_id in represented_ids
            if element_id in self._elements
        )
        context = self._context_references(chunk_units, represented_ids)

        return ChunkCandidate(
            start=start,
            end=end,
            content=self._text[start:end],
            character_count=end - start,
            unit_ids=tuple(unit.unit_id for unit in chunk_units),
            content_spans=tuple(spans),
            represented_elements=represented,
            context_elements=context,
        )

    def _unit_spans(self, unit: StructuralUnit) -> list[ChunkContentSpan]:
        assert unit.start is not None and unit.end is not None
        if unit.kind is StructuralUnitKind.RESIDUAL:
            return [
                ChunkContentSpan(
                    start=unit.start,
                    end=unit.end,
                    origin=ContentSpanOrigin.RESIDUAL,
                )
            ]

        candidates: list[tuple[int, int, str]] = []
        for element_id in unit.element_ids:
            element = self._elements.get(element_id)
            if element is None:
                continue
            if element.element_type in _NON_SPAN_TYPES:
                continue
            if element.start is None or element.end is None:
                continue
            if element.end <= element.start:
                continue
            if element.start < unit.start or element.end > unit.end:
                continue
            candidates.append((element.start, element.end, element_id))

        minimal: list[tuple[int, int, str]] = []
        for candidate in candidates:
            start, end, _ = candidate
            contains_smaller = any(
                other is not candidate
                and candidate[0] <= other[0]
                and other[1] <= candidate[1]
                and (other[1] - other[0]) < (end - start)
                for other in candidates
            )
            if contains_smaller:
                continue
            if any(
                start == existing[0] and end == existing[1]
                for existing in minimal
            ):
                continue
            minimal.append(candidate)

        minimal.sort(key=lambda item: (item[0], item[1], item[2]))

        spans: list[ChunkContentSpan] = []
        cursor = unit.start
        for start, end, element_id in minimal:
            if start > cursor:
                spans.extend(self._fill(cursor, start, unit.element_ids))
            spans.append(
                ChunkContentSpan(
                    start=start,
                    end=end,
                    origin=ContentSpanOrigin.DOCUMENT_ELEMENT,
                    element_id=element_id,
                )
            )
            cursor = end
        if cursor < unit.end:
            spans.extend(self._fill(cursor, unit.end, unit.element_ids))
        return spans

    def _fill(
        self,
        start: int,
        end: int,
        element_ids: tuple[str, ...],
    ) -> list[ChunkContentSpan]:
        if end <= start:
            return []
        segment = self._text[start:end]
        if not segment.strip():
            return [
                ChunkContentSpan(
                    start=start,
                    end=end,
                    origin=ContentSpanOrigin.SEPARATOR,
                )
            ]

        containing: list[tuple[int, int, str]] = []
        for element_id in element_ids:
            element = self._elements.get(element_id)
            if element is None:
                continue
            if element.start is None or element.end is None:
                continue
            if element.start <= start and end <= element.end:
                containing.append(
                    (element.end - element.start, element_id)
                )
        if containing:
            containing.sort(key=lambda item: (item[0], item[1]))
            return [
                ChunkContentSpan(
                    start=start,
                    end=end,
                    origin=ContentSpanOrigin.DOCUMENT_ELEMENT,
                    element_id=containing[0][1],
                )
            ]
        return [
            ChunkContentSpan(
                start=start,
                end=end,
                origin=ContentSpanOrigin.RESIDUAL,
            )
        ]

    def _validate_spans(
        self,
        spans: list[ChunkContentSpan],
        start: int,
        end: int,
    ) -> None:
        cursor = start
        for span in spans:
            if span.start != cursor or span.end <= span.start:
                raise SegmentationIntegrityError(
                    "Les spans de contenu ne partitionnent pas exactement le chunk.",
                    diagnostics=(
                        ChunkingDiagnostic(
                            code="INVALID_CHUNK_BOUNDARIES",
                            severity=DiagnosticSeverity.ERROR,
                            phase=_PHASE,
                            message="Les content_spans ne forment pas une partition continue.",
                            start=span.start,
                            end=span.end,
                        ),
                    ),
                )
            cursor = span.end
        if cursor != end:
            raise SegmentationIntegrityError(
                "Les spans de contenu ne couvrent pas toute la plage du chunk.",
                diagnostics=(
                    ChunkingDiagnostic(
                        code="INVALID_CHUNK_BOUNDARIES",
                        severity=DiagnosticSeverity.ERROR,
                        phase=_PHASE,
                        message="La fin des content_spans ne correspond pas à la fin du chunk.",
                        start=cursor,
                        end=end,
                    ),
                ),
            )

    # ------------------------------------------------------------------
    # Références contextuelles
    # ------------------------------------------------------------------

    @staticmethod
    def _is_empty_cell(element: DocumentElement) -> bool:
        """Cellule sans aucun caractère, représentée dans le document source."""

        if element.element_type is not DocumentElementType.CELL:
            return False
        if element.content.strip():
            return False
        if element.start is None or element.end is None:
            return True
        return element.start == element.end

    def _context_references(
        self,
        chunk_units: tuple[StructuralUnit, ...],
        represented_ids: tuple[str, ...],
    ) -> tuple[ChunkElementReference, ...]:
        represented = set(represented_ids)
        roles: dict[str, set[ContextRole]] = {}
        ordered_ids: list[str] = []

        def add(element_id: str, role: ContextRole) -> None:
            if element_id in represented or element_id not in self._elements:
                return
            if element_id not in roles:
                roles[element_id] = set()
                ordered_ids.append(element_id)
            roles[element_id].add(role)

        for element_id in represented_ids:
            for ancestor_id in self._structure.ancestors(element_id):
                add(ancestor_id, ContextRole.EXPLICIT_ANCESTOR)
        for unit in chunk_units:
            if unit.element_ids:
                for ancestor_id in self._structure.ancestors(unit.element_ids[0]):
                    add(ancestor_id, ContextRole.EXPLICIT_ANCESTOR)
                for heading_id in unit.heading_context_ids:
                    add(heading_id, ContextRole.HEADING_CONTEXT)

        referenced = list(ordered_ids)
        referenced.sort(
            key=lambda element_id: (
                0
                if ContextRole.HEADING_CONTEXT in roles[element_id]
                else 1,
                len(self._structure.ancestors(element_id)),
                self._order_index.get(element_id, len(self._order_index)),
                element_id,
            )
        )

        for unit in chunk_units:
            for element_id in unit.element_ids:
                element = self._elements.get(element_id)
                if element is None or element_id in represented:
                    continue
                if (
                    element.child_ids
                    or element.element_type
                    in {
                        DocumentElementType.LIST,
                        DocumentElementType.TABLE,
                        DocumentElementType.DOCUMENT,
                        DocumentElementType.SECTION,
                    }
                    or self._is_empty_cell(element)
                ):
                    # Une cellule vide ne produit aucun span (8.3 interdit les
                    # spans de longueur nulle) : elle reste traçable comme
                    # référence contextuelle structurelle (4.5 et 8.4).
                    add(element_id, ContextRole.STRUCTURAL_CONTAINER)
            for resource_id in unit.resource_ids:
                for element in self._document.elements:
                    if (
                        element.resource is not None
                        and element.resource.identifier == resource_id
                        and element.element_id not in represented
                    ):
                        add(element.element_id, ContextRole.ASSOCIATED_RESOURCE)

        final_ids = [element_id for element_id in ordered_ids]
        final_ids.sort(
            key=lambda element_id: (
                0 if ContextRole.HEADING_CONTEXT in roles[element_id] else 1,
                len(self._structure.ancestors(element_id)),
                self._order_index.get(element_id, len(self._order_index)),
                element_id,
            )
        )

        references: list[ChunkElementReference] = []
        for element_id in final_ids:
            element = self._elements[element_id]
            merged = tuple(
                sorted(roles[element_id], key=lambda role: _ROLE_ORDER[role])
            )
            context_text = element.content if element.content else None
            references.append(
                ChunkElementReference.from_element(
                    element,
                    context_roles=merged,
                    context_text=context_text,
                )
            )
        return tuple(references)


__all__ = ["ChunkAssembler"]
