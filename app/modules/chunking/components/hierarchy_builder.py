"""Reconstruction déterministe de la hiérarchie documentaire.

Le builder ne modifie jamais les `DocumentElement`. Il valide les relations
explicites, produit une racine virtuelle, ordonne le parcours et calcule deux
informations distinctes : les ancêtres explicites et le contexte logique des
titres.
"""

from __future__ import annotations

from app.modules.chunking.exceptions import DocumentStructureError
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
    sort_diagnostics,
)
from app.modules.chunking.models.structure import (
    DocumentStructure,
    HierarchyBuildResult,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
)

_PHASE = ChunkingPhase.HIERARCHY_RECONSTRUCTION


def _diagnostic(
    code: str,
    severity: DiagnosticSeverity,
    message: str,
    *,
    element_ids: tuple[str, ...] = (),
    start: int | None = None,
    end: int | None = None,
    details: tuple[tuple[str, object], ...] = (),
) -> ChunkingDiagnostic:
    return ChunkingDiagnostic(
        code=code,
        severity=severity,
        phase=_PHASE,
        message=message,
        element_ids=element_ids,
        start=start,
        end=end,
        details=details,
    )


def _order_key(element: DocumentElement) -> tuple[int, int, int, int, str]:
    if element.start is not None:
        return (
            0,
            element.start,
            element.end if element.end is not None else element.start,
            element.order,
            element.element_id,
        )
    return (1, 0, 0, element.order, element.element_id)


class HierarchyBuilder:
    """Construit `DocumentStructure` à partir des seules données d'entrée."""

    def build(self, document: DocumentRepresentation) -> HierarchyBuildResult:
        elements = document.elements
        diagnostics: list[ChunkingDiagnostic] = []

        if not elements:
            diagnostics.append(
                _diagnostic(
                    "STRUCTURE_UNAVAILABLE",
                    DiagnosticSeverity.INFO,
                    "Aucun élément documentaire : le texte sera traité comme résiduel.",
                )
            )
            structure = DocumentStructure(
                ordered_element_ids=(),
                root_element_ids=(),
                parent_relations=(),
                child_relations=(),
                explicit_ancestor_ids=(),
                heading_context_ids=(),
                container_element_ids=(),
            )
            return HierarchyBuildResult(
                structure=structure,
                diagnostics=sort_diagnostics(tuple(diagnostics)),
            )

        by_id: dict[str, DocumentElement] = {}
        blocker = False
        for element in elements:
            if element.element_id in by_id:
                blocker = True
                diagnostics.append(
                    _diagnostic(
                        "DUPLICATE_ELEMENT_ID",
                        DiagnosticSeverity.ERROR,
                        "Un identifiant d'élément documentaire est répété.",
                        element_ids=(element.element_id,),
                        start=element.start,
                        end=element.end,
                    )
                )
                continue
            by_id[element.element_id] = element

        blocker = self._validate_relations(elements, by_id, diagnostics) or blocker
        blocker = self._detect_cycles(by_id, diagnostics) or blocker

        if blocker:
            raise DocumentStructureError(
                "La hiérarchie documentaire est indéterminable.",
                diagnostics=sort_diagnostics(tuple(diagnostics)),
            )

        blocker = self._detect_sibling_overlap(elements, diagnostics)
        if blocker:
            raise DocumentStructureError(
                "Deux éléments frères se chevauchent : attribution du texte impossible.",
                diagnostics=sort_diagnostics(tuple(diagnostics)),
            )

        children: dict[str, list[DocumentElement]] = {}
        roots: list[DocumentElement] = []
        for element in elements:
            if element.parent_id is None:
                roots.append(element)
            else:
                children.setdefault(element.parent_id, []).append(element)

        ordered: list[DocumentElement] = []
        stack = sorted(roots, key=_order_key, reverse=True)
        while stack:
            element = stack.pop()
            ordered.append(element)
            child_elements = sorted(
                children.get(element.element_id, ()),
                key=_order_key,
                reverse=True,
            )
            stack.extend(child_elements)

        ordered_ids = tuple(element.element_id for element in ordered)
        ordered_index = {element_id: index for index, element_id in enumerate(ordered_ids)}

        root_ids = tuple(
            element.element_id
            for element in sorted(roots, key=_order_key)
        )

        parent_relations = tuple(
            (element.element_id, element.parent_id)
            for element in ordered
            if element.parent_id is not None
        )

        child_relations = tuple(
            (
                element.element_id,
                tuple(
                    sorted(
                        element.child_ids,
                        key=lambda child_id: ordered_index.get(child_id, len(ordered_index)),
                    )
                ),
            )
            for element in ordered
            if element.child_ids
        )

        ancestor_map = self._build_ancestors(by_id, parent_relations)
        heading_map = self._build_heading_contexts(ordered, by_id, diagnostics)

        container_ids = tuple(
            element.element_id
            for element in ordered
            if element.child_ids
            or element.element_type
            in {DocumentElementType.DOCUMENT, DocumentElementType.SECTION}
        )

        self._collect_tolerated_diagnostics(ordered, diagnostics)

        structure = DocumentStructure(
            ordered_element_ids=ordered_ids,
            root_element_ids=root_ids,
            parent_relations=parent_relations,
            child_relations=child_relations,
            explicit_ancestor_ids=tuple(
                (element_id, ancestor_map.get(element_id, ()))
                for element_id in ordered_ids
            ),
            heading_context_ids=tuple(
                (element_id, heading_map.get(element_id, ()))
                for element_id in ordered_ids
            ),
            container_element_ids=container_ids,
        )
        return HierarchyBuildResult(
            structure=structure,
            diagnostics=sort_diagnostics(tuple(diagnostics)),
        )

    def _validate_relations(
        self,
        elements: tuple[DocumentElement, ...],
        by_id: dict[str, DocumentElement],
        diagnostics: list[ChunkingDiagnostic],
    ) -> bool:
        blocker = False
        claims: dict[str, list[str]] = {}

        for element in elements:
            seen_children: set[str] = set()
            for child_id in element.child_ids:
                if child_id in seen_children:
                    blocker = True
                    diagnostics.append(
                        _diagnostic(
                            "PARENT_CHILD_MISMATCH",
                            DiagnosticSeverity.ERROR,
                            "Un enfant est déclaré plusieurs fois par le même parent.",
                            element_ids=(element.element_id, child_id),
                            start=element.start,
                            end=element.end,
                        )
                    )
                    continue
                seen_children.add(child_id)
                if child_id not in by_id:
                    blocker = True
                    diagnostics.append(
                        _diagnostic(
                            "UNKNOWN_CHILD_REFERENCE",
                            DiagnosticSeverity.ERROR,
                            "Un élément déclare un enfant inconnu.",
                            element_ids=(element.element_id, child_id),
                            start=element.start,
                            end=element.end,
                        )
                    )
                    continue
                claims.setdefault(child_id, []).append(element.element_id)
                child = by_id[child_id]
                if child.parent_id != element.element_id:
                    blocker = True
                    diagnostics.append(
                        _diagnostic(
                            "PARENT_CHILD_MISMATCH",
                            DiagnosticSeverity.ERROR,
                            "La relation parent-enfant n'est déclarée que d'un côté.",
                            element_ids=(element.element_id, child_id),
                            start=child.start,
                            end=child.end,
                        )
                    )

            if element.parent_id is not None:
                parent = by_id.get(element.parent_id)
                if parent is None:
                    blocker = True
                    diagnostics.append(
                        _diagnostic(
                            "UNKNOWN_PARENT_REFERENCE",
                            DiagnosticSeverity.ERROR,
                            "Un élément déclare un parent inconnu.",
                            element_ids=(element.element_id, element.parent_id),
                            start=element.start,
                            end=element.end,
                        )
                    )
                elif element.element_id not in parent.child_ids:
                    blocker = True
                    diagnostics.append(
                        _diagnostic(
                            "PARENT_CHILD_MISMATCH",
                            DiagnosticSeverity.ERROR,
                            "Le parent ne référence pas l'enfant déclaré.",
                            element_ids=(element.element_id, parent.element_id),
                            start=element.start,
                            end=element.end,
                        )
                    )

        for child_id, parents in claims.items():
            unique_parents = sorted(set(parents))
            if len(unique_parents) > 1:
                blocker = True
                child = by_id[child_id]
                diagnostics.append(
                    _diagnostic(
                        "MULTIPLE_PARENT_REFERENCES",
                        DiagnosticSeverity.ERROR,
                        "Un élément est déclaré enfant par plusieurs parents.",
                        element_ids=tuple([child_id, *unique_parents]),
                        start=child.start,
                        end=child.end,
                    )
                )
        return blocker

    @staticmethod
    def _detect_cycles(
        by_id: dict[str, DocumentElement],
        diagnostics: list[ChunkingDiagnostic],
    ) -> bool:
        """Détection itérative des cycles, sans dépendre de la récursion Python."""

        state: dict[str, int] = {element_id: 0 for element_id in by_id}
        blocker = False
        for root_id in by_id:
            if state[root_id] != 0:
                continue
            stack: list[tuple[str, int]] = [(root_id, 0)]
            path: list[str] = []
            state[root_id] = 1
            path.append(root_id)
            while stack:
                element_id, child_index = stack[-1]
                children = by_id[element_id].child_ids
                if child_index < len(children):
                    child_id = children[child_index]
                    stack[-1] = (element_id, child_index + 1)
                    if child_id not in state:
                        continue
                    if state[child_id] == 1:
                        blocker = True
                        cycle_start = path.index(child_id)
                        cycle = tuple(path[cycle_start:] + [child_id])
                        diagnostics.append(
                            _diagnostic(
                                "HIERARCHY_CYCLE",
                                DiagnosticSeverity.ERROR,
                                "Un cycle hiérarchique a été détecté.",
                                element_ids=cycle,
                                start=by_id[child_id].start,
                                end=by_id[child_id].end,
                                details=(("cycle", " -> ".join(cycle)),),
                            )
                        )
                        continue
                    if state[child_id] == 0:
                        state[child_id] = 1
                        path.append(child_id)
                        stack.append((child_id, 0))
                else:
                    state[element_id] = 2
                    path.pop()
                    stack.pop()
        return blocker

    @staticmethod
    def _detect_sibling_overlap(
        elements: tuple[DocumentElement, ...],
        diagnostics: list[ChunkingDiagnostic],
    ) -> bool:
        groups: dict[str | None, list[DocumentElement]] = {}
        for element in elements:
            groups.setdefault(element.parent_id, []).append(element)

        blocker = False
        for siblings in groups.values():
            positioned = sorted(
                (
                    element
                    for element in siblings
                    if element.start is not None
                    and element.end is not None
                    and element.end > element.start
                ),
                key=lambda element: (element.start, element.end, element.element_id),
            )
            for previous, current in zip(positioned, positioned[1:]):
                if current.start < previous.end:
                    blocker = True
                    diagnostics.append(
                        _diagnostic(
                            "SIBLING_OVERLAP",
                            DiagnosticSeverity.ERROR,
                            "Deux éléments frères possèdent des plages qui se chevauchent.",
                            element_ids=(previous.element_id, current.element_id),
                            start=current.start,
                            end=min(previous.end, current.end),
                        )
                    )
        return blocker

    @staticmethod
    def _build_ancestors(
        by_id: dict[str, DocumentElement],
        parent_relations: tuple[tuple[str, str], ...],
    ) -> dict[str, tuple[str, ...]]:
        parents = dict(parent_relations)
        result: dict[str, tuple[str, ...]] = {}
        for element_id in by_id:
            chain: list[str] = []
            current = parents.get(element_id)
            while current is not None:
                chain.append(current)
                current = parents.get(current)
            result[element_id] = tuple(reversed(chain))
        return result

    def _build_heading_contexts(
        self,
        ordered: list[DocumentElement],
        by_id: dict[str, DocumentElement],
        diagnostics: list[ChunkingDiagnostic],
    ) -> dict[str, tuple[str, ...]]:
        contexts: dict[str, tuple[str, ...]] = {}
        stack: list[tuple[int | None, str]] = []
        for element in ordered:
            if element.element_type is not DocumentElementType.HEADING:
                contexts[element.element_id] = tuple(item[1] for item in stack)
                continue

            if element.level is None:
                stack = []
            else:
                while stack and (stack[-1][0] is None or stack[-1][0] >= element.level):
                    stack.pop()
                if stack and element.level > stack[-1][0] + 1:
                    diagnostics.append(
                        _diagnostic(
                            "HEADING_LEVEL_GAP",
                            DiagnosticSeverity.WARNING,
                            "Un saut de niveau de titre a été observé.",
                            element_ids=(stack[-1][1], element.element_id),
                            start=element.start,
                            end=element.end,
                            details=(
                                ("previous_level", stack[-1][0]),
                                ("level", element.level),
                            ),
                        )
                    )
            stack.append((element.level, element.element_id))
            contexts[element.element_id] = tuple(item[1] for item in stack)
        return contexts

    def _collect_tolerated_diagnostics(
        self,
        ordered: list[DocumentElement],
        diagnostics: list[ChunkingDiagnostic],
    ) -> None:
        for element in ordered:
            if element.start is None or element.end is None:
                diagnostics.append(
                    _diagnostic(
                        "MISSING_ELEMENT_OFFSETS",
                        DiagnosticSeverity.WARNING,
                        "Un élément ne possède aucune position normalisée.",
                        element_ids=(element.element_id,),
                    )
                )

        if ordered and not any(
            element.source_start is not None for element in ordered
        ):
            diagnostics.append(
                _diagnostic(
                    "SOURCE_OFFSETS_UNAVAILABLE",
                    DiagnosticSeverity.INFO,
                    "Aucune position source n'est disponible dans la représentation.",
                )
            )

        order_counts: dict[int, int] = {}
        for element in ordered:
            order_counts[element.order] = order_counts.get(element.order, 0) + 1
        for order, count in sorted(order_counts.items()):
            if count > 1:
                duplicated = tuple(
                    element.element_id
                    for element in ordered
                    if element.order == order
                )
                diagnostics.append(
                    _diagnostic(
                        "DUPLICATE_ELEMENT_ORDER",
                        DiagnosticSeverity.WARNING,
                        f"L'ordre documentaire {order} est utilisé par {count} éléments.",
                        element_ids=duplicated,
                        details=(("order", order), ("count", count)),
                    )
                )

        uncertain = tuple(
            element.element_id
            for element in ordered
            if element.uncertain
            or element.recognition.value == "heuristic"
        )
        if uncertain:
            diagnostics.append(
                _diagnostic(
                    "UNCERTAIN_STRUCTURE",
                    DiagnosticSeverity.INFO,
                    "La représentation contient une structure reconnue de manière incertaine.",
                    element_ids=uncertain,
                )
            )


__all__ = ["HierarchyBuilder"]
