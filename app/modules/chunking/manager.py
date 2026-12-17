"""Point d'entrée public unique du module Chunking.

Le manager orchestre la validation d'entrée, la stratégie, les empreintes, la
génération des UUID définitifs, la validation finale et la finalisation du
ChunkSet. Il ne contient aucun algorithme de segmentation.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.modules.chunking.components.fingerprint_builder import (
    REPRESENTATION_FINGERPRINT_VERSION,
    FingerprintBuilder,
)
from app.modules.chunking.components.input_validator import InputValidator
from app.modules.chunking.exceptions import (
    ChunkSetValidationError,
    ChunkingError,
    ChunkingExecutionError,
    InvalidChunkingConfigurationError,
    UnknownChunkingStrategyError,
)
from app.modules.chunking.models.chunk import Chunk, ChunkCandidate
from app.modules.chunking.models.chunk_set import (
    ChunkSet,
    ChunkSetCandidate,
    CoveragePolicy,
)
from app.modules.chunking.models.configuration import (
    FIXED_SIZE_STRATEGY_NAME,
    ChunkingConfiguration,
    configuration_diagnostic,
    validate_configuration_for_strategy,
)
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    sort_diagnostics,
)
from app.modules.chunking.strategies.base import ChunkingStrategy
from app.modules.chunking.strategies.fixed_size import FixedSizeStrategy
from app.modules.chunking.strategies.recursive import RecursiveStrategy
from app.modules.chunking.strategies.structure_aware import (
    StructureAwareStrategy,
)
from app.modules.chunking.validation.chunk_set_validator import (
    ChunkSetValidator,
    failure_diagnostics,
)
from app.modules.preparation.document_model import DocumentRepresentation

SCHEMA_VERSION = "1.0.0"
STRUCTURE_AWARE_STRATEGY_NAME = "structure_aware"
RECURSIVE_STRATEGY_NAME = "recursive"


class ChunkingManager:
    """Transforme une `DocumentRepresentation` en `ChunkSet` validé."""

    def __init__(
        self,
        *,
        strategy: ChunkingStrategy | None = None,
        input_validator: InputValidator | None = None,
        validator: ChunkSetValidator | None = None,
        fingerprint_builder: FingerprintBuilder | None = None,
    ) -> None:
        # `structure_aware` reste la sélection par défaut ; l'injection d'une
        # stratégie remplace cette entrée du registre sans modifier le
        # protocole commun (07A §11.3).
        self.strategy: ChunkingStrategy = (
            strategy if strategy is not None else StructureAwareStrategy()
        )
        self._strategies: dict[str, ChunkingStrategy] = {
            STRUCTURE_AWARE_STRATEGY_NAME: self.strategy,
            FIXED_SIZE_STRATEGY_NAME: FixedSizeStrategy(),
            RECURSIVE_STRATEGY_NAME: RecursiveStrategy(),
        }
        self.input_validator = (
            input_validator if input_validator is not None else InputValidator()
        )
        self.validator = validator if validator is not None else ChunkSetValidator()
        self.fingerprint_builder = (
            fingerprint_builder
            if fingerprint_builder is not None
            else FingerprintBuilder()
        )

    def chunk(
        self,
        document: DocumentRepresentation,
        *,
        configuration: ChunkingConfiguration,
        strategy_name: str = STRUCTURE_AWARE_STRATEGY_NAME,
    ) -> ChunkSet:
        try:
            self.input_validator.validate(document, configuration)
            strategy = self._resolve_strategy(strategy_name)
            validate_configuration_for_strategy(configuration, strategy.name)
            coverage_policy = self._coverage_policy(
                strategy.name,
                configuration,
            )
            segmentation = strategy.segment(document, configuration)
            text_sha256 = self.fingerprint_builder.text_sha256(document)
            representation_sha256 = (
                self.fingerprint_builder.representation_sha256(document)
            )

            chunk_set_id = uuid4()
            chunks = tuple(
                self._build_chunk(
                    candidate,
                    chunk_set_id=chunk_set_id,
                    ordinal=ordinal,
                )
                for ordinal, candidate in enumerate(segmentation.candidates)
            )
            diagnostics = sort_diagnostics(
                tuple(
                    self._finalize_diagnostic(diagnostic, chunks, document)
                    for diagnostic in segmentation.diagnostics
                )
            )
            candidate_set = ChunkSetCandidate(
                chunk_set_id=chunk_set_id,
                document_id=document.document_id,
                schema_version=SCHEMA_VERSION,
                input_sha256=text_sha256,
                input_representation_sha256=representation_sha256,
                representation_fingerprint_version=(
                    REPRESENTATION_FINGERPRINT_VERSION
                ),
                input_character_count=len(document.text),
                source_format=document.source_format,
                document_provenance=document.provenance,
                resources=document.resources,
                strategy=strategy.name,
                strategy_version=strategy.version,
                configuration=configuration,
                coverage_policy=coverage_policy,
                chunks=chunks,
                diagnostics=diagnostics,
                created_at=datetime.now(timezone.utc),
            )

            report = self.validator.validate(document, candidate_set)
            if not report.valid:
                raise ChunkSetValidationError(
                    "Le ChunkSet candidat n'a pas satisfait la validation finale.",
                    diagnostics=failure_diagnostics(report, candidate_set),
                )

            return ChunkSet(
                chunk_set_id=candidate_set.chunk_set_id,
                document_id=candidate_set.document_id,
                schema_version=candidate_set.schema_version,
                input_sha256=candidate_set.input_sha256,
                input_representation_sha256=(
                    candidate_set.input_representation_sha256
                ),
                representation_fingerprint_version=(
                    candidate_set.representation_fingerprint_version
                ),
                input_character_count=candidate_set.input_character_count,
                source_format=candidate_set.source_format,
                document_provenance=candidate_set.document_provenance,
                resources=candidate_set.resources,
                strategy=candidate_set.strategy,
                strategy_version=candidate_set.strategy_version,
                configuration=candidate_set.configuration,
                coverage_policy=candidate_set.coverage_policy,
                chunks=candidate_set.chunks,
                diagnostics=candidate_set.diagnostics,
                validation_report=report,
                created_at=candidate_set.created_at,
            )
        except ChunkingError:
            raise
        except Exception as error:  # erreur inattendue encapsulée avec sa cause
            raise ChunkingExecutionError(
                "Une erreur inattendue est survenue pendant le chunking.",
            ) from error

    def _resolve_strategy(self, strategy_name: str) -> ChunkingStrategy:
        """Résout explicitement la stratégie demandée, sans fallback (07A §11.3)."""

        if not isinstance(strategy_name, str) or strategy_name not in self._strategies:
            raise UnknownChunkingStrategyError(
                "La stratégie de chunking demandée est inconnue, non "
                "enregistrée ou indisponible."
            )
        return self._strategies[strategy_name]

    @staticmethod
    def _coverage_policy(
        strategy_name: str,
        configuration: ChunkingConfiguration,
    ) -> CoveragePolicy:
        """Politique déterminée par la stratégie et la configuration (07A §11.3).

        Elle ne dépend jamais du nombre de chunks produits ni d'une observation
        de leurs intervalles.
        """

        if strategy_name == RECURSIVE_STRATEGY_NAME:
            return CoveragePolicy.DISJOINT
        if strategy_name == FIXED_SIZE_STRATEGY_NAME:
            overlap = configuration.overlap_characters
            if type(overlap) is not int or overlap < 0:
                raise InvalidChunkingConfigurationError(
                    "La politique de couverture de fixed_size exige une "
                    "configuration d'overlap validée.",
                    diagnostics=(
                        configuration_diagnostic(
                            "overlap_characters doit être un entier positif "
                            "ou nul validé pour fixed_size."
                        ),
                    ),
                )
            if overlap > 0:
                return CoveragePolicy.DECLARED_OVERLAP
        return CoveragePolicy.DISJOINT

    @staticmethod
    def _build_chunk(
        candidate: ChunkCandidate,
        *,
        chunk_set_id: UUID,
        ordinal: int,
    ) -> Chunk:
        return Chunk(
            chunk_id=uuid4(),
            chunk_set_id=chunk_set_id,
            ordinal=ordinal,
            content=candidate.content,
            start=candidate.start,
            end=candidate.end,
            character_count=candidate.character_count,
            content_spans=candidate.content_spans,
            represented_elements=candidate.represented_elements,
            context_elements=candidate.context_elements,
        )

    @staticmethod
    def _finalize_diagnostic(
        diagnostic: ChunkingDiagnostic,
        chunks: tuple[Chunk, ...],
        document: DocumentRepresentation,
    ) -> ChunkingDiagnostic:
        if diagnostic.chunk_ids:
            return diagnostic

        has_positions = (
            diagnostic.start is not None and diagnostic.end is not None
        )
        has_elements = bool(diagnostic.element_ids)
        if not has_positions and not has_elements:
            return diagnostic

        matched: list[Chunk] = []
        for chunk in chunks:
            if (
                has_positions
                and diagnostic.start is not None
                and diagnostic.end is not None
                and not (
                    chunk.start < diagnostic.end
                    and diagnostic.start < chunk.end
                )
            ):
                continue
            if has_elements:
                referenced = {
                    reference.element_id
                    for reference in (
                        *chunk.represented_elements,
                        *chunk.context_elements,
                    )
                }
                if not referenced.intersection(diagnostic.element_ids):
                    continue
            matched.append(chunk)

        if not matched:
            return diagnostic
        chunk_ids = tuple(
            chunk.chunk_id for chunk in sorted(matched, key=lambda item: item.ordinal)
        )
        return diagnostic.with_chunk_ids(chunk_ids)


__all__ = ["ChunkingManager", "SCHEMA_VERSION"]
