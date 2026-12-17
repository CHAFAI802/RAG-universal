"""Stratégie Recursive Chunking (contrat 07C).

La stratégie segmente exclusivement `document.text` selon une hiérarchie fixe
de séparateurs (paragraphes, lignes, phrases, mots, caractères), subdivise
récursivement les unités trop longues, puis assemble gloutonnement les
fragments successifs sans jamais dépasser `max_characters`.

`max_characters` est une limite absolue. Aucune frontière naturelle ne peut
autoriser un dépassement, et aucune donnée structurelle n'intervient dans la
segmentation.
"""

from __future__ import annotations

from app.modules.chunking.exceptions import SegmentationIntegrityError
from app.modules.chunking.models.chunk import ChunkCandidate
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
    sort_diagnostics,
)
from app.modules.chunking.models.structure import StrategySegmentationResult
from app.modules.chunking.strategies.recursive.separators import (
    split_characters,
    split_lines,
    split_paragraphs,
    split_sentences,
    split_words,
)
from app.modules.chunking.strategies.recursive.traceability import (
    RecursiveTraceabilityBuilder,
)
from app.modules.preparation.document_model import DocumentRepresentation

RECURSIVE_CHARACTER_FALLBACK_USED = "RECURSIVE_CHARACTER_FALLBACK_USED"

_LEVEL_SPLITTERS = (
    split_paragraphs,
    split_lines,
    split_sentences,
    split_words,
)


def _subdivide(
    text: str,
    start: int,
    end: int,
    level: int,
    max_characters: int,
    fallback_state: list[tuple[int, int] | None],
) -> list[tuple[int, int]]:
    """Subdivise récursivement `[start, end)` jusqu'à respecter la limite."""

    if end - start <= max_characters:
        return [(start, end)]

    if level < len(_LEVEL_SPLITTERS):
        splitter = _LEVEL_SPLITTERS[level]
        pieces = splitter(text, start, end)
        if len(pieces) > 1:
            fragments: list[tuple[int, int]] = []
            for piece_start, piece_end in pieces:
                if piece_end - piece_start <= max_characters:
                    fragments.append((piece_start, piece_end))
                else:
                    fragments.extend(
                        _subdivide(
                            text,
                            piece_start,
                            piece_end,
                            level + 1,
                            max_characters,
                            fallback_state,
                        )
                    )
            return fragments
        # Aucune frontière admissible : transmettre au niveau suivant sans
        # modifier l'unité (07C §6.3).
        return _subdivide(
            text,
            start,
            end,
            level + 1,
            max_characters,
            fallback_state,
        )

    # Niveau caractères : dernier recours.
    if fallback_state[0] is None:
        fallback_state[0] = (start, end)
    return split_characters(text, start, end, max_characters)


def _assemble(
    fragments: list[tuple[int, int]],
    *,
    text_length: int,
    max_characters: int,
) -> list[tuple[int, int]]:
    """Assemblage glouton déterministe des fragments successifs."""

    if not fragments:
        raise SegmentationIntegrityError(
            "Recursive n'a produit aucun fragment pour un texte non vide."
        )

    cursor = 0
    for fragment_start, fragment_end in fragments:
        if fragment_start != cursor:
            raise SegmentationIntegrityError(
                "Les fragments Recursive ne couvrent pas le texte de façon "
                "contiguë."
            )
        length = fragment_end - fragment_start
        if length <= 0 or length > max_characters:
            raise SegmentationIntegrityError(
                "Un fragment Recursive ne respecte pas la limite maximale."
            )
        cursor = fragment_end
    if cursor != text_length:
        raise SegmentationIntegrityError(
            "Les fragments Recursive ne couvrent pas exactement le texte."
        )

    ranges: list[tuple[int, int]] = []
    current_start, current_end = fragments[0]
    for fragment_start, fragment_end in fragments[1:]:
        if fragment_end - current_start <= max_characters:
            current_end = fragment_end
        else:
            ranges.append((current_start, current_end))
            current_start, current_end = fragment_start, fragment_end
    ranges.append((current_start, current_end))
    return ranges


class RecursiveStrategy:
    """Segmentation textuelle hiérarchique sur `DocumentRepresentation.text`."""

    name = "recursive"
    version = "1.0.0"

    def segment(
        self,
        document: DocumentRepresentation,
        configuration: ChunkingConfiguration,
    ) -> StrategySegmentationResult:
        text = document.text
        text_length = len(text)
        max_characters = configuration.max_characters

        if text_length == 0:
            return StrategySegmentationResult(candidates=(), diagnostics=())

        fallback_state: list[tuple[int, int] | None] = [None]
        fragments = _subdivide(
            text,
            0,
            text_length,
            0,
            max_characters,
            fallback_state,
        )
        ranges = _assemble(
            fragments,
            text_length=text_length,
            max_characters=max_characters,
        )

        traceability = RecursiveTraceabilityBuilder(document)
        candidates: list[ChunkCandidate] = []
        for start, end in ranges:
            spans, represented, context = traceability.build(start, end)
            candidates.append(
                ChunkCandidate(
                    start=start,
                    end=end,
                    content=text[start:end],
                    character_count=end - start,
                    unit_ids=(),
                    content_spans=spans,
                    represented_elements=represented,
                    context_elements=context,
                )
            )

        diagnostics: list[ChunkingDiagnostic] = []
        fallback_unit = fallback_state[0]
        if fallback_unit is not None:
            unit_start, unit_end = fallback_unit
            diagnostics.append(
                ChunkingDiagnostic(
                    code=RECURSIVE_CHARACTER_FALLBACK_USED,
                    severity=DiagnosticSeverity.INFO,
                    phase=ChunkingPhase.BOUNDARY_DETECTION,
                    message=(
                        "Le découpage par caractères Unicode a été nécessaire "
                        "pour subdiviser une unité trop longue."
                    ),
                    start=unit_start,
                    end=unit_end,
                    details=(
                        ("max_characters", max_characters),
                        ("unit_start", unit_start),
                        ("unit_end", unit_end),
                    ),
                )
            )

        return StrategySegmentationResult(
            candidates=tuple(candidates),
            diagnostics=sort_diagnostics(tuple(diagnostics)),
        )


__all__ = ["RECURSIVE_CHARACTER_FALLBACK_USED", "RecursiveStrategy"]
