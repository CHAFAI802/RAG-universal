"""Structures internes de hiérarchie, d'unités, de frontières et de résultats.

Aucun de ces modèles n'est exposé publiquement. Les collections sont des tuples
et les relations se font par `element_id`, jamais par copie ou mutation des
`DocumentElement` d'origine.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from app.modules.chunking.models.chunk import ChunkCandidate
from app.modules.chunking.models.diagnostics import ChunkingDiagnostic


class StructuralUnitKind(str, Enum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_GROUP = "list_group"
    LIST_ITEM_GROUP = "list_item_group"
    TABLE_GROUP = "table_group"
    TABLE_ROW = "table_row"
    CAPTION = "caption"
    ASSOCIATED_GROUP = "associated_group"
    RESOURCE_REFERENCE = "resource_reference"
    PAGE_BREAK = "page_break"
    OTHER_TEXT = "other_text"
    RESIDUAL = "residual"


class BoundaryKind(str, Enum):
    SECTION = "section"
    PARAGRAPH = "paragraph"
    LIST_GROUP = "list_group"
    TABLE_ROW = "table_row"
    ASSOCIATED_GROUP = "associated_group"
    PAGE_BREAK = "page_break"
    TYPE_TRANSITION = "type_transition"
    RESIDUAL_TRANSITION = "residual_transition"
    ADJACENCY = "adjacency"


class BoundaryDisposition(str, Enum):
    MANDATORY = "mandatory"
    PERMITTED = "permitted"
    FORBIDDEN = "forbidden"


BOUNDARY_PRIORITIES: dict[BoundaryKind, int] = {
    BoundaryKind.SECTION: 1,
    BoundaryKind.PARAGRAPH: 2,
    BoundaryKind.LIST_GROUP: 2,
    BoundaryKind.TABLE_ROW: 2,
    BoundaryKind.ASSOCIATED_GROUP: 2,
    BoundaryKind.PAGE_BREAK: 3,
    BoundaryKind.TYPE_TRANSITION: 3,
    BoundaryKind.RESIDUAL_TRANSITION: 3,
    BoundaryKind.ADJACENCY: 3,
}


@dataclass(frozen=True)
class DocumentStructure:
    ordered_element_ids: tuple[str, ...]
    root_element_ids: tuple[str, ...]
    parent_relations: tuple[tuple[str, str], ...]
    child_relations: tuple[tuple[str, tuple[str, ...]], ...]
    explicit_ancestor_ids: tuple[tuple[str, tuple[str, ...]], ...]
    heading_context_ids: tuple[tuple[str, tuple[str, ...]], ...]
    container_element_ids: tuple[str, ...]

    def ancestors(self, element_id: str) -> tuple[str, ...]:
        return dict(self.explicit_ancestor_ids).get(element_id, ())

    def heading_context(self, element_id: str) -> tuple[str, ...]:
        return dict(self.heading_context_ids).get(element_id, ())

    def children(self, element_id: str) -> tuple[str, ...]:
        return dict(self.child_relations).get(element_id, ())

    def parent(self, element_id: str) -> str | None:
        return dict(self.parent_relations).get(element_id)


@dataclass(frozen=True)
class HierarchyBuildResult:
    structure: DocumentStructure
    diagnostics: tuple[ChunkingDiagnostic, ...] = ()


@dataclass(frozen=True)
class StructuralUnit:
    unit_id: str
    kind: StructuralUnitKind
    start: int | None
    end: int | None
    order: int
    element_ids: tuple[str, ...] = ()
    parent_unit_id: str | None = None
    child_unit_ids: tuple[str, ...] = ()
    explicit_ancestor_ids: tuple[str, ...] = ()
    heading_context_ids: tuple[str, ...] = ()
    indivisible_group_id: str | None = None
    atomic: bool = True
    resource_ids: tuple[str, ...] = ()

    @property
    def has_text_range(self) -> bool:
        return self.start is not None and self.end is not None and self.start < self.end


@dataclass(frozen=True)
class StructuralUnitBuildResult:
    units: tuple[StructuralUnit, ...]
    diagnostics: tuple[ChunkingDiagnostic, ...] = ()


@dataclass(frozen=True)
class BoundaryCandidate:
    position: int
    left_unit_id: str
    right_unit_id: str
    kind: BoundaryKind
    disposition: BoundaryDisposition
    priority: int
    reason_code: str
    element_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class BoundaryDetectionResult:
    boundaries: tuple[BoundaryCandidate, ...]
    diagnostics: tuple[ChunkingDiagnostic, ...] = ()


@dataclass(frozen=True)
class ChunkAssemblyResult:
    candidates: tuple[ChunkCandidate, ...]
    diagnostics: tuple[ChunkingDiagnostic, ...] = ()


@dataclass(frozen=True)
class StrategySegmentationResult:
    candidates: tuple[ChunkCandidate, ...]
    diagnostics: tuple[ChunkingDiagnostic, ...] = ()


__all__ = [
    "BOUNDARY_PRIORITIES",
    "BoundaryCandidate",
    "BoundaryDetectionResult",
    "BoundaryDisposition",
    "BoundaryKind",
    "ChunkAssemblyResult",
    "DocumentStructure",
    "HierarchyBuildResult",
    "StrategySegmentationResult",
    "StructuralUnit",
    "StructuralUnitBuildResult",
    "StructuralUnitKind",
]
