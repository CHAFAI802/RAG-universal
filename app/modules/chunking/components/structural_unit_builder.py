"""Construction des unités structurelles (section 4 du contrat).

Aucun texte n'est réécrit : chaque unité textuelle référence une plage exacte
du document normalisé. Les métadonnées documentaires restent portées par les
`DocumentElement` et sont référencées par `element_ids`.
"""

from __future__ import annotations

from dataclasses import replace

from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
    sort_diagnostics,
)
from app.modules.chunking.models.structure import (
    DocumentStructure,
    StructuralUnit,
    StructuralUnitBuildResult,
    StructuralUnitKind,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
)

_PHASE = ChunkingPhase.STRUCTURAL_UNIT_CONSTRUCTION

_CONTAINER_UNITS = {StructuralUnitKind.LIST_GROUP, StructuralUnitKind.TABLE_GROUP}
_ATTACHABLE_KINDS = {
    StructuralUnitKind.PARAGRAPH,
    StructuralUnitKind.LIST_ITEM_GROUP,
    StructuralUnitKind.TABLE_ROW,
    StructuralUnitKind.RESIDUAL,
}


def _has_text(text: str, start: int | None, end: int | None) -> bool:
    if start is None or end is None or end <= start:
        return False
    return any(not character.isspace() for character in text[start:end])


def is_textual_unit(unit: StructuralUnit, text: str) -> bool:
    """Une unité participe à la séquence textuelle et aux frontières."""

    if unit.kind in _CONTAINER_UNITS:
        return False
    if unit.kind is StructuralUnitKind.RESOURCE_REFERENCE:
        return False
    return _has_text(text, unit.start, unit.end)


class StructuralUnitBuilder:
    """Construit titres, paragraphes, listes, tableaux, légendes et résidus."""

    def build(
        self,
        document: DocumentRepresentation,
        structure: DocumentStructure,
    ) -> StructuralUnitBuildResult:
        self._document = document
        self._text = document.text
        self._elements: dict[str, DocumentElement] = {
            element.element_id: element for element in document.elements
        }
        self._children = dict(structure.child_relations)
        self._structure = structure
        self._diagnostics: list[ChunkingDiagnostic] = []

        units: list[StructuralUnit] = []
        absorbed: set[str] = set()

        for element_id in structure.ordered_element_ids:
            if element_id in absorbed:
                continue
            element = self._elements[element_id]
            unit = self._unit_for_element(element, absorbed)
            if unit is not None:
                units.append(unit)

        units.extend(self._residual_units(units))
        units = self._associate_captions(units)
        units = self._attach_headings(units)
        units = self._finalize(units)

        return StructuralUnitBuildResult(
            units=tuple(units),
            diagnostics=sort_diagnostics(tuple(self._diagnostics)),
        )

    # ------------------------------------------------------------------
    # Unités issues d'éléments
    # ------------------------------------------------------------------

    def _unit_for_element(
        self,
        element: DocumentElement,
        absorbed: set[str],
    ) -> StructuralUnit | None:
        element_type = element.element_type
        if element_type is DocumentElementType.LIST_ITEM:
            return self._list_item_group(element, absorbed)
        if element_type is DocumentElementType.LIST:
            return self._container_unit(element, StructuralUnitKind.LIST_GROUP)
        if element_type is DocumentElementType.TABLE:
            return self._container_unit(element, StructuralUnitKind.TABLE_GROUP)
        if element_type in {
            DocumentElementType.DOCUMENT,
            DocumentElementType.SECTION,
        }:
            # Conteneur pur : aucune unité textuelle, et il n'absorbe pas ses
            # descendants, qui sont construits individuellement. Une portion
            # propre non couverte sera traitée comme résidu (section 4.7).
            return None
        if element_type is DocumentElementType.IMAGE:
            # Une image n'absorbe jamais ses descendants (légende, etc.).
            return self._image_unit(element)

        subtree = self._subtree_ids(element.element_id)
        absorbed.update(subtree[1:])

        if (
            element.start is not None
            and element.end is not None
            and element.start == element.end
            and not self._resource_ids((element.element_id,))
        ):
            # Élément structurel vide : conservé dans la représentation, mais il
            # ne forme à lui seul ni unité textuelle ni chunk (contrat 4.7).
            return None

        if element_type is DocumentElementType.HEADING:
            return self._element_unit(element, StructuralUnitKind.HEADING, subtree)
        if element_type is DocumentElementType.PARAGRAPH:
            return self._element_unit(element, StructuralUnitKind.PARAGRAPH, subtree)
        if element_type is DocumentElementType.ROW:
            return self._element_unit(element, StructuralUnitKind.TABLE_ROW, subtree)
        if element_type is DocumentElementType.CAPTION:
            return self._element_unit(element, StructuralUnitKind.CAPTION, subtree)
        if element_type is DocumentElementType.PAGE_BREAK:
            return self._element_unit(element, StructuralUnitKind.PAGE_BREAK, subtree)
        if element_type is DocumentElementType.CELL:
            return self._element_unit(element, StructuralUnitKind.OTHER_TEXT, subtree)
        return self._element_unit(element, StructuralUnitKind.OTHER_TEXT, subtree)

    def _element_unit(
        self,
        element: DocumentElement,
        kind: StructuralUnitKind,
        subtree: tuple[str, ...],
    ) -> StructuralUnit:
        ordered_ids = self._ordered_element_ids(subtree)
        start, end = self._range_for_ids(ordered_ids)
        return StructuralUnit(
            unit_id=f"element:{element.element_id}",
            kind=kind,
            start=start,
            end=end,
            order=0,
            element_ids=ordered_ids,
            explicit_ancestor_ids=self._structure.ancestors(element.element_id),
            heading_context_ids=self._structure.heading_context(element.element_id),
            indivisible_group_id=None,
            atomic=True,
            resource_ids=self._resource_ids(ordered_ids),
        )

    def _image_unit(self, element: DocumentElement) -> StructuralUnit | None:
        # Une image ne s'approprie jamais le contenu de ses descendants : une
        # légende enfant reste une unité distincte (contrat 3.6 et 4.6).
        ordered_ids = (element.element_id,)
        start, end = element.start, element.end
        resource_ids = self._resource_ids(ordered_ids)
        if _has_text(self._text, start, end):
            return StructuralUnit(
                unit_id=f"element:{element.element_id}",
                kind=StructuralUnitKind.OTHER_TEXT,
                start=start,
                end=end,
                order=0,
                element_ids=ordered_ids,
                explicit_ancestor_ids=self._structure.ancestors(element.element_id),
                heading_context_ids=self._structure.heading_context(element.element_id),
                atomic=True,
                resource_ids=resource_ids,
            )
        if start is not None and end is not None and start == end and not resource_ids:
            # Image vide sans ressource : aucune unité textuelle ni référence utile.
            return None
        if start is None and end is None and not resource_ids:
            return None
        return StructuralUnit(
            unit_id=f"element:{element.element_id}",
            kind=StructuralUnitKind.RESOURCE_REFERENCE,
            start=start,
            end=end,
            order=0,
            element_ids=ordered_ids,
            explicit_ancestor_ids=self._structure.ancestors(element.element_id),
            heading_context_ids=self._structure.heading_context(element.element_id),
            atomic=True,
            resource_ids=resource_ids,
        )

    def _container_unit(
        self,
        element: DocumentElement,
        kind: StructuralUnitKind,
    ) -> StructuralUnit:
        return StructuralUnit(
            unit_id=f"element:{element.element_id}",
            kind=kind,
            start=element.start,
            end=element.end,
            order=0,
            element_ids=(element.element_id,),
            explicit_ancestor_ids=self._structure.ancestors(element.element_id),
            heading_context_ids=self._structure.heading_context(element.element_id),
            atomic=False,
            resource_ids=self._resource_ids((element.element_id,)),
        )

    def _list_item_group(
        self,
        root: DocumentElement,
        absorbed: set[str],
    ) -> StructuralUnit:
        subtree = self._subtree_ids(root.element_id)
        absorbed.update(subtree[1:])
        # Les descendants de sous-liste dépendent du parent : un seul groupe
        # indivisible, contigu par construction.
        ordered_ids = self._ordered_element_ids(subtree)
        start, end = self._range_for_ids(ordered_ids)
        return StructuralUnit(
            unit_id=f"group:list_item_group:{root.element_id}",
            kind=StructuralUnitKind.LIST_ITEM_GROUP,
            start=start,
            end=end,
            order=0,
            element_ids=ordered_ids,
            explicit_ancestor_ids=self._structure.ancestors(root.element_id),
            heading_context_ids=self._structure.heading_context(root.element_id),
            indivisible_group_id=None,
            atomic=True,
            resource_ids=self._resource_ids(ordered_ids),
        )

    def _subtree_ids(self, root_id: str) -> tuple[str, ...]:
        result = [root_id]
        stack = list(reversed(self._children.get(root_id, ())))
        while stack:
            element_id = stack.pop()
            result.append(element_id)
            stack.extend(reversed(self._children.get(element_id, ())))
        return tuple(result)

    def _ordered_element_ids(self, ids: tuple[str, ...]) -> tuple[str, ...]:
        def key(element_id: str) -> tuple[int, int, int, str]:
            element = self._elements.get(element_id)
            if element is None:
                return (2, 0, 0, element_id)
            if element.start is not None:
                return (
                    0,
                    element.start,
                    element.end if element.end is not None else element.start,
                    element_id,
                )
            return (1, element.order, 0, element_id)

        return tuple(sorted(dict.fromkeys(ids), key=key))

    def _range_for_ids(
        self,
        ids: tuple[str, ...],
    ) -> tuple[int | None, int | None]:
        ranges = [
            (self._elements[element_id].start, self._elements[element_id].end)
            for element_id in ids
            if element_id in self._elements
            and self._elements[element_id].start is not None
            and self._elements[element_id].end is not None
        ]
        if not ranges:
            return None, None
        return min(item[0] for item in ranges), max(item[1] for item in ranges)

    def _resource_ids(self, ids: tuple[str, ...]) -> tuple[str, ...]:
        result: list[str] = []
        for element_id in ids:
            element = self._elements.get(element_id)
            if element is None or element.resource is None:
                continue
            if element.resource.identifier not in result:
                result.append(element.resource.identifier)
        return tuple(result)

    # ------------------------------------------------------------------
    # Texte résiduel
    # ------------------------------------------------------------------

    def _residual_units(
        self,
        units: list[StructuralUnit],
    ) -> list[StructuralUnit]:
        covered = sorted(
            (
                (unit.start, unit.end)
                for unit in units
                if is_textual_unit(unit, self._text)
            )
        )
        merged: list[list[int]] = []
        for start, end in covered:
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])

        gaps: list[tuple[int, int]] = []
        cursor = 0
        for start, end in merged:
            if cursor < start:
                gaps.append((cursor, start))
            cursor = max(cursor, end)
        if cursor < len(self._text):
            gaps.append((cursor, len(self._text)))

        residual: list[StructuralUnit] = []
        for start, end in gaps:
            if not _has_text(self._text, start, end):
                # Plage exclusivement blanche : séparateur, aucune unité.
                continue
            residual.append(
                StructuralUnit(
                    unit_id=f"residual:{start}:{end}",
                    kind=StructuralUnitKind.RESIDUAL,
                    start=start,
                    end=end,
                    order=0,
                    element_ids=(),
                    explicit_ancestor_ids=(),
                    heading_context_ids=(),
                    atomic=True,
                )
            )
            self._diagnostics.append(
                ChunkingDiagnostic(
                    code="TEXT_GAP_PRESERVED",
                    severity=DiagnosticSeverity.INFO,
                    phase=_PHASE,
                    message="Une portion de texte non couverte est conservée comme résidu.",
                    start=start,
                    end=end,
                )
            )
        return residual

    # ------------------------------------------------------------------
    # Associations explicites
    # ------------------------------------------------------------------

    def _associate_captions(
        self,
        units: list[StructuralUnit],
    ) -> list[StructuralUnit]:
        sequence = self._sequence(units)
        position = {unit.unit_id: index for index, unit in enumerate(sequence)}
        by_id = {unit.unit_id: unit for unit in units}
        consumed: set[str] = set()

        for unit in sequence:
            if unit.kind is not StructuralUnitKind.CAPTION:
                continue
            caption = self._elements[unit.element_ids[0]]
            parent = (
                self._elements.get(caption.parent_id)
                if caption.parent_id is not None
                else None
            )
            if parent is not None and parent.element_type is DocumentElementType.TABLE:
                row = self._first_row_of_table(parent.element_id, sequence, position)
                if row is not None and position[row.unit_id] == position[unit.unit_id] + 1:
                    group_id = (
                        row.indivisible_group_id
                        or f"associate:{caption.element_id}"
                    )
                    by_id[row.unit_id] = replace(row, indivisible_group_id=group_id)
                    by_id[unit.unit_id] = replace(
                        by_id[unit.unit_id], indivisible_group_id=group_id
                    )
                continue

            image = self._associated_image(caption, parent)
            if image is None:
                if caption.resource is not None:
                    by_id[unit.unit_id] = replace(
                        by_id[unit.unit_id],
                        resource_ids=tuple(
                            dict.fromkeys(
                                (*unit.resource_ids, caption.resource.identifier)
                            )
                        ),
                    )
                continue

            image_has_text = _has_text(self._text, image.start, image.end)
            if image_has_text:
                resource_ids = tuple(
                    dict.fromkeys((*unit.resource_ids, *self._resource_ids((image.element_id,))))
                )
                by_id[unit.unit_id] = replace(
                    unit, resource_ids=resource_ids
                )
                continue

            consumed.add(image.element_id)
            element_ids = tuple(
                dict.fromkeys((*unit.element_ids, image.element_id))
            )
            resource_ids = tuple(
                dict.fromkeys((*unit.resource_ids, *self._resource_ids((image.element_id,))))
            )
            start, end = self._range_for_ids(element_ids)
            by_id[unit.unit_id] = replace(
                unit,
                element_ids=element_ids,
                resource_ids=resource_ids,
                start=start,
                end=end,
            )

        return [
            by_id[unit.unit_id]
            for unit in units
            if not (
                unit.kind is StructuralUnitKind.RESOURCE_REFERENCE
                and unit.element_ids
                and unit.element_ids[0] in consumed
            )
        ]

    def _associated_image(
        self,
        caption: DocumentElement,
        parent: DocumentElement | None,
    ) -> DocumentElement | None:
        if parent is not None and parent.element_type is DocumentElementType.IMAGE:
            return parent
        if caption.resource is None:
            return None
        for element in self._document.elements:
            if (
                element.element_type is DocumentElementType.IMAGE
                and element.resource is not None
                and element.resource.identifier == caption.resource.identifier
            ):
                return element
        return None

    def _first_row_of_table(
        self,
        table_id: str,
        sequence: list[StructuralUnit],
        position: dict[str, int],
    ) -> StructuralUnit | None:
        candidates = [
            unit
            for unit in sequence
            if unit.kind is StructuralUnitKind.TABLE_ROW
            and table_id in self._structure.ancestors(unit.element_ids[0])
        ]
        if not candidates:
            return None
        return min(candidates, key=lambda unit: position[unit.unit_id])

    def _attach_headings(
        self,
        units: list[StructuralUnit],
    ) -> list[StructuralUnit]:
        sequence = self._sequence(units)
        by_id = {unit.unit_id: unit for unit in units}
        for index, unit in enumerate(sequence):
            if unit.kind is not StructuralUnitKind.HEADING:
                continue
            if index + 1 >= len(sequence):
                continue
            target = sequence[index + 1]
            if target.kind not in _ATTACHABLE_KINDS:
                # Titre isolé : aucun saut vers une unité ultérieure.
                continue
            group_id = (
                target.indivisible_group_id
                or unit.indivisible_group_id
                or f"attach:{unit.unit_id}"
            )
            by_id[unit.unit_id] = replace(
                by_id[unit.unit_id], indivisible_group_id=group_id
            )
            by_id[target.unit_id] = replace(
                by_id[target.unit_id], indivisible_group_id=group_id
            )
            if target.indivisible_group_id and target.indivisible_group_id != group_id:
                # Fusion d'un groupe d'association existant.
                for member_id, member in list(by_id.items()):
                    if member.indivisible_group_id == target.indivisible_group_id:
                        by_id[member_id] = replace(
                            member, indivisible_group_id=group_id
                        )
        return [by_id[unit.unit_id] for unit in units]

    def _sequence(self, units: list[StructuralUnit]) -> list[StructuralUnit]:
        textual = [
            unit
            for unit in units
            if is_textual_unit(unit, self._text)
        ]
        return sorted(
            textual,
            key=lambda unit: (unit.start, 0 if unit.kind in _CONTAINER_UNITS else 1, unit.unit_id),
        )

    # ------------------------------------------------------------------
    # Ordre, liens parentaux et finalisation
    # ------------------------------------------------------------------

    def _finalize(self, units: list[StructuralUnit]) -> list[StructuralUnit]:
        def key(unit: StructuralUnit) -> tuple[int, int, int, int, str]:
            if unit.start is None:
                return (1, 0, 0, 0, unit.unit_id)
            return (
                0,
                unit.start,
                0 if unit.kind in _CONTAINER_UNITS else 1,
                -(unit.end if unit.end is not None else unit.start),
                unit.unit_id,
            )

        ordered = sorted(units, key=key)
        ordered = [replace(unit, order=index) for index, unit in enumerate(ordered)]

        unit_by_element: dict[str, str] = {}
        for unit in ordered:
            for element_id in unit.element_ids:
                unit_by_element.setdefault(element_id, unit.unit_id)

        parents: dict[str, str] = {}
        children: dict[str, list[str]] = {}
        for unit in ordered:
            anchor = unit.element_ids[0] if unit.element_ids else None
            if anchor is None:
                continue
            for ancestor_id in reversed(self._structure.ancestors(anchor)):
                parent_unit_id = unit_by_element.get(ancestor_id)
                if parent_unit_id is None or parent_unit_id == unit.unit_id:
                    continue
                parents[unit.unit_id] = parent_unit_id
                children.setdefault(parent_unit_id, []).append(unit.unit_id)
                break

        return [
            replace(
                unit,
                parent_unit_id=parents.get(unit.unit_id),
                child_unit_ids=tuple(children.get(unit.unit_id, ())),
            )
            for unit in ordered
        ]


__all__ = ["StructuralUnitBuilder", "is_textual_unit"]
