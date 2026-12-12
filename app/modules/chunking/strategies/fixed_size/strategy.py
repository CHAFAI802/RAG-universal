"""Stratégie Fixed-Size Chunking (contrat 07B).

La stratégie détermine des intervalles successifs `[start, end)` dans
`document.text` selon une limite maximale absolue, une frontière préférentielle
lexicale bornée par une fenêtre de recherche et une politique de chevauchement
déclarée. Elle produit exclusivement des `ChunkCandidate` ordonnés et des
diagnostics : aucun UUID définitif, aucun ordinal, aucun `ChunkSet`.

Progression (07B §6.3) : `start_(i+1) = end_i - overlap_characters`, calculée
sur la fin réellement produite et non sur un pas fixe.
"""

from __future__ import annotations

from app.modules.chunking.exceptions import SegmentationIntegrityError
from app.modules.chunking.models.chunk import ChunkCandidate
from app.modules.chunking.models.configuration import (
    ChunkingConfiguration,
    validate_fixed_size_configuration,
)
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
    sort_diagnostics,
)
from app.modules.chunking.models.structure import StrategySegmentationResult
from app.modules.chunking.strategies.fixed_size.boundaries import (
    find_boundary_position,
    is_word_split,
    preference_value,
)
from app.modules.chunking.strategies.fixed_size.traceability import (
    FixedSizeTraceabilityBuilder,
)
from app.modules.preparation.document_model import DocumentRepresentation

FIXED_SIZE_BOUNDARY_FALLBACK = "FIXED_SIZE_BOUNDARY_FALLBACK"
FIXED_SIZE_WORD_SPLIT = "FIXED_SIZE_WORD_SPLIT"


def _boundary_diagnostic(
    code: str,
    message: str,
    *,
    start: int,
    end: int,
    details: tuple[tuple[str, object], ...],
) -> ChunkingDiagnostic:
    return ChunkingDiagnostic(
        code=code,
        severity=DiagnosticSeverity.INFO,
        phase=ChunkingPhase.BOUNDARY_DETECTION,
        message=message,
        start=start,
        end=end,
        details=details,
    )


class FixedSizeStrategy:
    """Segmentation textuelle à taille maximale, sans dépendance structurelle."""

    name = "fixed_size"
    version = "1.0.0"

    def segment(
        self,
        document: DocumentRepresentation,
        configuration: ChunkingConfiguration,
    ) -> StrategySegmentationResult:
        validate_fixed_size_configuration(configuration)

        text = document.text
        text_length = len(text)
        max_characters = configuration.max_characters
        overlap = configuration.overlap_characters
        window = configuration.boundary_search_window
        preference = configuration.boundary_preference

        traceability = FixedSizeTraceabilityBuilder(document)
        candidates: list[ChunkCandidate] = []
        diagnostics: list[ChunkingDiagnostic] = []

        start = 0
        while start < text_length:
            target = min(start + max_characters, text_length)
            fallback = False
            end = target

            if target < text_length and window > 0:
                position = find_boundary_position(
                    text,
                    start=start,
                    target=target,
                    overlap_characters=overlap,
                    search_window=window,
                    preference=preference,
                )
                if position is None:
                    end = target
                    fallback = True
                else:
                    end = position

            if end <= start:
                raise SegmentationIntegrityError(
                    "Fixed-Size n'a pas pu garantir une progression "
                    "strictement positive entre deux chunks."
                )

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

            if fallback and end == target and target < text_length:
                diagnostics.append(
                    _boundary_diagnostic(
                        FIXED_SIZE_BOUNDARY_FALLBACK,
                        "Aucune frontière préférentielle admissible dans la "
                        "fenêtre de recherche : coupure à la limite cible.",
                        start=start,
                        end=end,
                        details=(
                            ("target", target),
                            ("start", start),
                            ("end", end),
                            (
                                "boundary_preference",
                                preference_value(preference),
                            ),
                            ("boundary_search_window", window),
                        ),
                    )
                )
                if is_word_split(text, end):
                    diagnostics.append(
                        _boundary_diagnostic(
                            FIXED_SIZE_WORD_SPLIT,
                            "La coupure de repli est située à l'intérieur "
                            "d'un mot.",
                            start=start,
                            end=end,
                            details=(
                                ("position", end),
                                ("start", start),
                                ("end", end),
                            ),
                        )
                    )

            if end >= text_length:
                break

            next_start = end - overlap
            if next_start <= start:
                raise SegmentationIntegrityError(
                    "Fixed-Size a produit un chevauchement empêchant toute "
                    "progression."
                )
            start = next_start

        return StrategySegmentationResult(
            candidates=tuple(candidates),
            diagnostics=sort_diagnostics(tuple(diagnostics)),
        )


__all__ = [
    "FIXED_SIZE_BOUNDARY_FALLBACK",
    "FIXED_SIZE_WORD_SPLIT",
    "FixedSizeStrategy",
]
