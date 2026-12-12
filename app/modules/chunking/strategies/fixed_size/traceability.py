"""Traçabilité documentaire des candidats Fixed-Size (07B §7.3–7.5, 07A §8.3).

Le texte du chunk provient exclusivement de `document.text`. Ce module ne fait
que décrire l'origine de chaque portion du contenu :

- `document_element` : portion attribuable de manière fiable à un élément
  textuel localisé, la plus précise possible, sans double comptage
  conteneur/descendant ;
- `residual` : tout le reste, séparateurs compris (07B §7.5 interdit
  l'origine `separator` pour cette stratégie).

Aucune référence n'est produite sur la seule base d'une proximité textuelle ou
d'une égalité de contenu non localisée.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.modules.chunking.exceptions import SegmentationIntegrityError
from app.modules.chunking.models.chunk import (
    ChunkContentSpan,
    ChunkElementReference,
    ContentSpanOrigin,
    ContextRole,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentRepresentation,
)


@dataclass(frozen=True)
class _AttributableElement:
    element: DocumentElement
    start: int
    end: int
    depth: int


def _depth_of(
    element: DocumentElement,
    elements_by_id: dict[str, DocumentElement],
) -> int:
    """Profondeur de la chaîne `parent_id`, avec garde anti-cycle."""

    depth = 0
    seen = {element.element_id}
    parent_id = element.parent_id
    while parent_id is not None and parent_id not in seen:
        seen.add(parent_id)
        depth += 1
        parent = elements_by_id.get(parent_id)
        if parent is None:
            break
        parent_id = parent.parent_id
    return depth


def _free_intervals(
    low: int,
    high: int,
    covered: list[tuple[int, int]],
) -> list[tuple[int, int]]:
    """Partie de `[low, high)` non encore couverte."""

    free: list[tuple[int, int]] = []
    cursor = low
    for covered_start, covered_end in covered:
        if covered_end <= cursor:
            continue
        if covered_start >= high:
            break
        if covered_start > cursor:
            free.append((cursor, min(covered_start, high)))
        cursor = max(cursor, covered_end)
        if cursor >= high:
            break
    if cursor < high:
        free.append((cursor, high))
    return free


def _merge(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    ordered = sorted(intervals)
    merged: list[tuple[int, int]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))
        else:
            merged.append((start, end))
    return merged


class FixedSizeTraceabilityBuilder:
    """Construit spans, références représentées et références contextuelles."""

    def __init__(self, document: DocumentRepresentation) -> None:
        self._text = document.text
        self._elements_by_id = {
            element.element_id: element for element in document.elements
        }
        self._attributable = self._index_attributable_elements(document)

    def _index_attributable_elements(
        self,
        document: DocumentRepresentation,
    ) -> tuple[_AttributableElement, ...]:
        """Indexe les éléments dont le contenu est localisé de façon fiable.

        La fiabilité exige des bornes entières valides dans le texte normalisé
        et un contenu non vide exactement égal à la tranche désignée. Un
        élément sans bornes n'est jamais localisé par recherche de chaîne
        (07A §2.6, §10.6).
        """

        text_length = len(self._text)
        indexed: list[_AttributableElement] = []
        for element in document.elements:
            start, end = element.start, element.end
            if type(start) is not int or type(end) is not int:
                continue
            if not 0 <= start < end <= text_length:
                continue
            if not element.content:
                continue
            if element.content != self._text[start:end]:
                continue
            indexed.append(
                _AttributableElement(
                    element=element,
                    start=start,
                    end=end,
                    depth=_depth_of(element, self._elements_by_id),
                )
            )

        # La plage la plus courte, puis la plus profonde, est la plus précise ;
        # les descendants sont ainsi traités avant leurs ancêtres et le texte
        # d'un conteneur n'est jamais compté deux fois (07A §8.3).
        indexed.sort(
            key=lambda item: (
                item.end - item.start,
                -item.depth,
                item.element.order,
                item.element.element_id,
            )
        )
        return tuple(indexed)

    def build(
        self,
        start: int,
        end: int,
    ) -> tuple[
        tuple[ChunkContentSpan, ...],
        tuple[ChunkElementReference, ...],
        tuple[ChunkElementReference, ...],
    ]:
        """Retourne `(content_spans, represented_elements, context_elements)`."""

        assigned: dict[str, list[tuple[int, int]]] = {}
        covered: list[tuple[int, int]] = []

        for item in self._attributable:
            if item.end <= start or item.start >= end:
                continue
            low, high = max(item.start, start), min(item.end, end)
            free = _free_intervals(low, high, covered)
            if not free:
                continue
            assigned.setdefault(item.element.element_id, []).extend(free)
            covered = _merge([*covered, *free])

        raw_spans: list[tuple[int, int, ContentSpanOrigin, str | None]] = []
        for element_id, intervals in assigned.items():
            for interval_start, interval_end in intervals:
                raw_spans.append(
                    (
                        interval_start,
                        interval_end,
                        ContentSpanOrigin.DOCUMENT_ELEMENT,
                        element_id,
                    )
                )
        for gap_start, gap_end in _free_intervals(start, end, covered):
            raw_spans.append(
                (gap_start, gap_end, ContentSpanOrigin.RESIDUAL, None)
            )

        spans = self._assemble_spans(raw_spans, start, end)
        represented = self._represented_references(assigned)
        context = self._context_references(assigned)
        return spans, represented, context

    @staticmethod
    def _assemble_spans(
        raw_spans: list[tuple[int, int, ContentSpanOrigin, str | None]],
        start: int,
        end: int,
    ) -> tuple[ChunkContentSpan, ...]:
        ordered = sorted(
            raw_spans,
            key=lambda span: (
                span[0],
                span[1],
                span[2].value,
                span[3] or "",
            ),
        )
        merged: list[tuple[int, int, ContentSpanOrigin, str | None]] = []
        for span in ordered:
            if merged:
                previous = merged[-1]
                if (
                    previous[1] == span[0]
                    and previous[2] is span[2]
                    and previous[3] == span[3]
                ):
                    merged[-1] = (previous[0], span[1], previous[2], previous[3])
                    continue
            merged.append(span)

        cursor = start
        for span_start, span_end, _, _ in merged:
            if span_start != cursor or span_end <= span_start:
                raise SegmentationIntegrityError(
                    "Les content_spans ne forment pas une partition exacte du "
                    "chunk Fixed-Size."
                )
            cursor = span_end
        if cursor != end:
            raise SegmentationIntegrityError(
                "Les content_spans ne couvrent pas exactement le chunk "
                "Fixed-Size."
            )

        return tuple(
            ChunkContentSpan(
                start=span_start,
                end=span_end,
                origin=origin,
                element_id=element_id,
            )
            for span_start, span_end, origin, element_id in merged
        )

    def _represented_references(
        self,
        assigned: dict[str, list[tuple[int, int]]],
    ) -> tuple[ChunkElementReference, ...]:
        ordered_ids = sorted(
            assigned,
            key=lambda element_id: (
                min(interval[0] for interval in assigned[element_id]),
                self._elements_by_id[element_id].order,
                element_id,
            ),
        )
        return tuple(
            ChunkElementReference.from_element(self._elements_by_id[element_id])
            for element_id in ordered_ids
        )

    def _context_references(
        self,
        assigned: dict[str, list[tuple[int, int]]],
    ) -> tuple[ChunkElementReference, ...]:
        """Ancêtres explicites des éléments représentés, racine vers parent."""

        represented_ids = set(assigned)
        ancestors: dict[str, int] = {}
        for element_id in represented_ids:
            current = self._elements_by_id[element_id].parent_id
            seen: set[str] = set()
            while current is not None and current not in seen:
                seen.add(current)
                parent = self._elements_by_id.get(current)
                if parent is None:
                    break
                if current not in represented_ids:
                    ancestors.setdefault(
                        current,
                        _depth_of(parent, self._elements_by_id),
                    )
                current = parent.parent_id

        ordered_ids = sorted(
            ancestors,
            key=lambda element_id: (
                ancestors[element_id],
                self._elements_by_id[element_id].order,
                element_id,
            ),
        )
        return tuple(
            ChunkElementReference.from_element(
                self._elements_by_id[element_id],
                context_roles=(ContextRole.EXPLICIT_ANCESTOR,),
            )
            for element_id in ordered_ids
        )


__all__ = ["FixedSizeTraceabilityBuilder"]
