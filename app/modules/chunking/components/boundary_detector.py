"""Détection des frontières structurelles (section 5 du contrat).

Le détecteur ne reçoit aucune configuration de taille, ne mesure aucun candidat
et ne produit aucun diagnostic de dépassement. Il produit exactement une
frontière résolue pour chaque paire d'unités textuelles consécutives.
"""

from __future__ import annotations

from app.modules.chunking.components.structural_unit_builder import (
    is_textual_unit,
)
from app.modules.chunking.exceptions import DocumentStructureError
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
    sort_diagnostics,
)
from app.modules.chunking.models.structure import (
    BOUNDARY_PRIORITIES,
    BoundaryCandidate,
    BoundaryDetectionResult,
    BoundaryDisposition,
    BoundaryKind,
    DocumentStructure,
    StructuralUnit,
    StructuralUnitKind,
)
from app.modules.preparation.document_model import DocumentRepresentation

_PHASE = ChunkingPhase.BOUNDARY_DETECTION

_FORBIDDEN_KIND: dict[StructuralUnitKind, BoundaryKind] = {
    StructuralUnitKind.PARAGRAPH: BoundaryKind.PARAGRAPH,
    StructuralUnitKind.LIST_ITEM_GROUP: BoundaryKind.LIST_GROUP,
    StructuralUnitKind.TABLE_ROW: BoundaryKind.TABLE_ROW,
    StructuralUnitKind.RESIDUAL: BoundaryKind.RESIDUAL_TRANSITION,
    StructuralUnitKind.CAPTION: BoundaryKind.ASSOCIATED_GROUP,
    StructuralUnitKind.ASSOCIATED_GROUP: BoundaryKind.ASSOCIATED_GROUP,
    StructuralUnitKind.OTHER_TEXT: BoundaryKind.ASSOCIATED_GROUP,
}


class _Rule:
    __slots__ = ("kind", "disposition", "reason")

    def __init__(
        self,
        kind: BoundaryKind,
        disposition: BoundaryDisposition,
        reason: str,
    ) -> None:
        self.kind = kind
        self.disposition = disposition
        self.reason = reason


class BoundaryDetector:
    """Résout les frontières entre unités textuelles consécutives."""

    def detect(
        self,
        document: DocumentRepresentation,
        structure: DocumentStructure,
        units: tuple[StructuralUnit, ...],
    ) -> BoundaryDetectionResult:
        text = document.text
        elements_by_id = {
            element.element_id: element for element in document.elements
        }
        sequence = self._sequence(units, text)
        diagnostics: list[ChunkingDiagnostic] = []

        self._validate_group_contiguity(sequence, diagnostics)
        self._validate_positions(sequence, text, diagnostics)

        if any(diagnostic.blocking for diagnostic in diagnostics):
            raise DocumentStructureError(
                "Les unités structurelles ne permettent pas une détection fiable "
                "des frontières.",
                diagnostics=sort_diagnostics(tuple(diagnostics)),
            )

        boundaries: list[BoundaryCandidate] = []
        for left, right in zip(sequence, sequence[1:]):
            rules = self._rules(left, right, structure, elements_by_id)
            disposition, kind, reason = self._resolve(
                left, right, rules, diagnostics
            )
            boundaries.append(
                BoundaryCandidate(
                    position=right.start,
                    left_unit_id=left.unit_id,
                    right_unit_id=right.unit_id,
                    kind=kind,
                    disposition=disposition,
                    priority=BOUNDARY_PRIORITIES[kind],
                    reason_code=reason,
                    element_ids=tuple(
                        dict.fromkeys((*left.element_ids, *right.element_ids))
                    ),
                )
            )

        if len(boundaries) != max(len(sequence) - 1, 0):
            diagnostics.append(
                ChunkingDiagnostic(
                    code="BOUNDARY_COVERAGE_INCOMPLETE",
                    severity=DiagnosticSeverity.ERROR,
                    phase=_PHASE,
                    message=(
                        "Chaque paire d'unités textuelles consécutives doit "
                        "posséder exactement une frontière résolue."
                    ),
                    details=(
                        ("unit_count", len(sequence)),
                        ("boundary_count", len(boundaries)),
                    ),
                )
            )

        if any(diagnostic.blocking for diagnostic in diagnostics):
            raise DocumentStructureError(
                "Couverture des frontières incomplète ou incohérente.",
                diagnostics=sort_diagnostics(tuple(diagnostics)),
            )

        return BoundaryDetectionResult(
            boundaries=tuple(boundaries),
            diagnostics=sort_diagnostics(tuple(diagnostics)),
        )

    @staticmethod
    def _sequence(
        units: tuple[StructuralUnit, ...],
        text: str,
    ) -> list[StructuralUnit]:
        sequence = [unit for unit in units if is_textual_unit(unit, text)]
        sequence.sort(key=lambda unit: (unit.start, unit.order, unit.unit_id))
        return sequence

    @staticmethod
    def _validate_group_contiguity(
        sequence: list[StructuralUnit],
        diagnostics: list[ChunkingDiagnostic],
    ) -> None:
        members: dict[str, list[int]] = {}
        for index, unit in enumerate(sequence):
            if unit.indivisible_group_id is not None:
                members.setdefault(unit.indivisible_group_id, []).append(index)
        for group_id, indexes in members.items():
            expected = list(range(indexes[0], indexes[0] + len(indexes)))
            if indexes != expected:
                diagnostics.append(
                    ChunkingDiagnostic(
                        code="BOUNDARY_GROUP_MISMATCH",
                        severity=DiagnosticSeverity.ERROR,
                        phase=_PHASE,
                        message=(
                            "Les membres textuels d'un groupe indivisible ne sont "
                            "pas contigus dans l'ordre documentaire."
                        ),
                        element_ids=tuple(
                            element_id
                            for index in indexes
                            for element_id in sequence[index].element_ids
                        ),
                        details=(("indivisible_group_id", group_id),),
                    )
                )

    @staticmethod
    def _validate_positions(
        sequence: list[StructuralUnit],
        text: str,
        diagnostics: list[ChunkingDiagnostic],
    ) -> None:
        for left, right in zip(sequence, sequence[1:]):
            invalid = (
                left.start is None
                or left.end is None
                or right.start is None
                or right.start < 0
                or right.start > len(text)
                or right.start < left.end
            )
            if invalid:
                diagnostics.append(
                    ChunkingDiagnostic(
                        code="BOUNDARY_POSITION_INVALID",
                        severity=DiagnosticSeverity.ERROR,
                        phase=_PHASE,
                        message=(
                            "La position d'une frontière est absente, incohérente "
                            "ou hors du texte normalisé."
                        ),
                        element_ids=tuple(
                            dict.fromkeys((*left.element_ids, *right.element_ids))
                        ),
                        start=right.start,
                        end=left.end,
                    )
                )

    def _rules(
        self,
        left: StructuralUnit,
        right: StructuralUnit,
        structure: DocumentStructure,
        elements_by_id: dict[str, object],
    ) -> list[_Rule]:
        rules: list[_Rule] = []
        same_group = (
            left.indivisible_group_id is not None
            and left.indivisible_group_id == right.indivisible_group_id
        )

        if right.kind is StructuralUnitKind.HEADING:
            rules.append(
                _Rule(
                    BoundaryKind.SECTION,
                    BoundaryDisposition.MANDATORY,
                    "HEADING_SECTION_START",
                )
            )
            if same_group:
                rules.append(
                    _Rule(
                        BoundaryKind.SECTION,
                        BoundaryDisposition.FORBIDDEN,
                        "INDIVISIBLE_GROUP_MEMBER",
                    )
                )
            return rules

        if same_group:
            rules.append(
                _Rule(
                    _FORBIDDEN_KIND.get(right.kind, BoundaryKind.ADJACENCY),
                    BoundaryDisposition.FORBIDDEN,
                    "INDIVISIBLE_GROUP_MEMBER",
                )
            )
            return rules

        if (
            left.kind is StructuralUnitKind.PAGE_BREAK
            or right.kind is StructuralUnitKind.PAGE_BREAK
        ):
            rules.append(
                _Rule(
                    BoundaryKind.PAGE_BREAK,
                    BoundaryDisposition.PERMITTED,
                    "PAGE_BREAK_BOUNDARY",
                )
            )

        if (
            left.kind is StructuralUnitKind.TABLE_ROW
            and right.kind is StructuralUnitKind.TABLE_ROW
        ):
            left_table = self._table_of(left, structure, elements_by_id)
            right_table = self._table_of(right, structure, elements_by_id)
            if left_table is not None and left_table == right_table:
                rules.append(
                    _Rule(
                        BoundaryKind.TABLE_ROW,
                        BoundaryDisposition.PERMITTED,
                        "TABLE_ROW_BOUNDARY",
                    )
                )
            else:
                rules.append(
                    _Rule(
                        BoundaryKind.TYPE_TRANSITION,
                        BoundaryDisposition.PERMITTED,
                        "TABLE_TRANSITION",
                    )
                )
        elif (
            left.kind is StructuralUnitKind.LIST_ITEM_GROUP
            and right.kind is StructuralUnitKind.LIST_ITEM_GROUP
        ):
            rules.append(
                _Rule(
                    BoundaryKind.LIST_GROUP,
                    BoundaryDisposition.PERMITTED,
                    "LIST_GROUP_BOUNDARY",
                )
            )
        elif (
            left.kind is StructuralUnitKind.PARAGRAPH
            and right.kind is StructuralUnitKind.PARAGRAPH
        ):
            rules.append(
                _Rule(
                    BoundaryKind.PARAGRAPH,
                    BoundaryDisposition.PERMITTED,
                    "PARAGRAPH_BOUNDARY",
                )
            )

        if (
            left.kind is StructuralUnitKind.RESIDUAL
            or right.kind is StructuralUnitKind.RESIDUAL
        ):
            rules.append(
                _Rule(
                    BoundaryKind.RESIDUAL_TRANSITION,
                    BoundaryDisposition.PERMITTED,
                    "RESIDUAL_TRANSITION",
                )
            )

        if not rules:
            if left.kind is not right.kind:
                rules.append(
                    _Rule(
                        BoundaryKind.TYPE_TRANSITION,
                        BoundaryDisposition.PERMITTED,
                        "TYPE_TRANSITION",
                    )
                )
            else:
                rules.append(
                    _Rule(
                        BoundaryKind.ADJACENCY,
                        BoundaryDisposition.PERMITTED,
                        "DEFAULT_ADJACENT_UNITS",
                    )
                )
        return rules

    @staticmethod
    def _table_of(
        unit: StructuralUnit,
        structure: DocumentStructure,
        elements_by_id: dict[str, object],
    ) -> str | None:
        if not unit.element_ids:
            return None
        from app.modules.preparation.document_model import DocumentElementType

        for ancestor_id in reversed(structure.ancestors(unit.element_ids[0])):
            element = elements_by_id.get(ancestor_id)
            if (
                element is not None
                and getattr(element, "element_type", None)
                is DocumentElementType.TABLE
            ):
                return ancestor_id
        return None

    @staticmethod
    def _resolve(
        left: StructuralUnit,
        right: StructuralUnit,
        rules: list[_Rule],
        diagnostics: list[ChunkingDiagnostic],
    ) -> tuple[BoundaryDisposition, BoundaryKind, str]:
        dispositions = {rule.disposition for rule in rules}
        if (
            BoundaryDisposition.MANDATORY in dispositions
            and BoundaryDisposition.FORBIDDEN in dispositions
        ):
            diagnostics.append(
                ChunkingDiagnostic(
                    code="UNRESOLVED_STRUCTURE_CONFLICT",
                    severity=DiagnosticSeverity.ERROR,
                    phase=_PHASE,
                    message=(
                        "Une frontière obligatoire contredit l'appartenance à un "
                        "groupe indivisible."
                    ),
                    element_ids=tuple(
                        dict.fromkeys((*left.element_ids, *right.element_ids))
                    ),
                    start=right.start,
                    end=left.end,
                )
            )
            return (
                BoundaryDisposition.FORBIDDEN,
                BoundaryKind.ADJACENCY,
                "UNRESOLVED_STRUCTURE_CONFLICT",
            )

        if BoundaryDisposition.MANDATORY in dispositions:
            disposition = BoundaryDisposition.MANDATORY
        elif BoundaryDisposition.FORBIDDEN in dispositions:
            disposition = BoundaryDisposition.FORBIDDEN
        else:
            disposition = BoundaryDisposition.PERMITTED

        selected = [rule for rule in rules if rule.disposition is disposition]
        selected.sort(
            key=lambda rule: (
                BOUNDARY_PRIORITIES[rule.kind],
                rule.kind.value,
                rule.reason,
            )
        )
        chosen = selected[0]
        return disposition, chosen.kind, chosen.reason


__all__ = ["BoundaryDetector"]
