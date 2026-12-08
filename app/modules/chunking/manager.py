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
)
from app.modules.chunking.models.chunk import Chunk, ChunkCandidate
from app.modules.chunking.models.chunk_set import (
    ChunkSet,
    ChunkSetCandidate,
    CoveragePolicy,
)
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    sort_diagnostics,
)
from app.modules.chunking.strategies.base import ChunkingStrategy
from app.modules.chunking.strategies.structure_aware import (
    StructureAwareStrategy,
)
from app.modules.chunking.validation.chunk_set_validator import (
    ChunkSetValidator,
    failure_diagnostics,
)
from app.modules.preparation.document_model import DocumentRepresentation

SCHEMA_VERSION = "1.0.0"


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
        self.strategy: ChunkingStrategy = (
            strategy if strategy is not None else StructureAwareStrategy()
        )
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
    ) -> ChunkSet:
        try:
            self.input_validator.validate(document, configuration)
            segmentation = self.strategy.segment(document, configuration)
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
                strategy=self.strategy.name,
                strategy_version=self.strategy.version,
                configuration=configuration,
                coverage_policy=CoveragePolicy.DISJOINT,
                chunks=chunks,
                diagnostics=diagnostics,
                created_at=datetime.now(timezone.utc),
            )

            report = self.validator.validate(document, candidate_set)
            if not report.valid:
                raise ChunkSetValidationError(
                    "Le ChunkSet candidat n'a pas satisfait la validation finale.",
                    diagnostics=failure_diagnostics(report),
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
