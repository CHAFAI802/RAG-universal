"""Tests des modèles publics et des invariants d'immunité (contrat 8 et 10)."""

from __future__ import annotations

import dataclasses
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest

from app.modules.chunking import (
    Chunk,
    ChunkContentSpan,
    ChunkElementReference,
    ChunkSet,
    ChunkSetValidationReport,
    ChunkingConfiguration,
    ChunkingDiagnostic,
    ChunkingPhase,
    ContentSpanOrigin,
    ContextRole,
    CoveragePolicy,
    DiagnosticSeverity,
)
from app.modules.chunking.models.chunk import ChunkCandidate
from app.modules.chunking.models.chunk_set import ChunkSetCandidate
from app.modules.chunking.models.configuration import MEASUREMENT_UNIT
from app.modules.chunking.models.structure import (
    BoundaryCandidate,
    BoundaryDisposition,
    BoundaryKind,
    DocumentStructure,
    StructuralUnit,
    StructuralUnitBuildResult,
    StructuralUnitKind,
)
from app.modules.chunking.exceptions import InvalidChunkingConfigurationError
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    RecognitionType,
)


def _span(
    origin: ContentSpanOrigin,
    start: int,
    end: int,
    element_id: str | None = None,
):
    return ChunkContentSpan(
        start=start, end=end, origin=origin, element_id=element_id
    )


class TestChunkContentSpan:
    def test_document_element_requires_element_id(self):
        with pytest.raises(ValueError):
            ChunkContentSpan(
                start=0, end=1, origin=ContentSpanOrigin.DOCUMENT_ELEMENT
            )

    def test_residual_and_separator_reject_element_id(self):
        with pytest.raises(ValueError):
            ChunkContentSpan(0, 1, ContentSpanOrigin.RESIDUAL, "e1")
        with pytest.raises(ValueError):
            ChunkContentSpan(0, 1, ContentSpanOrigin.SEPARATOR, "e1")

    def test_non_positive_span_rejected(self):
        with pytest.raises(ValueError):
            ChunkContentSpan(3, 3, ContentSpanOrigin.SEPARATOR)


class TestChunkElementReference:
    def test_keeps_level_and_document_metadata(self):
        element = DocumentElement(
            element_id="h1",
            element_type=DocumentElementType.HEADING,
            content="Titre",
            order=0,
            start=0,
            end=5,
            level=2,
            child_ids=("p1",),
            provenance=Provenance(
                provider="p", extractor="e", metadata=(("k", 1),)
            ),
            evidence=("ev",),
            recognition=RecognitionType.HEURISTIC,
            confidence=0.7,
            uncertain=True,
        )
        reference = ChunkElementReference.from_element(element)
        assert reference.level == 2
        assert reference.parent_id is None
        assert reference.child_ids == ("p1",)
        assert reference.provenance.metadata == (("k", 1),)
        assert reference.evidence == ("ev",)
        assert reference.recognition is RecognitionType.HEURISTIC
        assert reference.confidence == 0.7
        assert reference.uncertain is True
        assert reference.context_roles == ()
        assert reference.context_text is None

    def test_context_roles_and_context_text(self):
        element = DocumentElement(
            element_id="c",
            element_type=DocumentElementType.PARAGRAPH,
            content="contexte",
            order=0,
            start=0,
            end=8,
        )
        reference = ChunkElementReference.from_element(
            element,
            context_roles=(
                ContextRole.HEADING_CONTEXT,
                ContextRole.EXPLICIT_ANCESTOR,
            ),
            context_text=element.content,
        )
        assert set(reference.context_roles) == {
            ContextRole.HEADING_CONTEXT,
            ContextRole.EXPLICIT_ANCESTOR,
        }
        assert reference.context_text == "contexte"


class TestChunkCandidate:
    def test_has_no_final_identifiers(self):
        candidate = ChunkCandidate(
            start=0,
            end=3,
            content="abc",
            character_count=3,
            content_spans=(
                _span(ContentSpanOrigin.DOCUMENT_ELEMENT, 0, 3, "e1"),
            ),
        )
        assert not hasattr(candidate, "chunk_id")
        assert not hasattr(candidate, "chunk_set_id")
        assert not hasattr(candidate, "ordinal")
        assert candidate.content == "abc"

    def test_character_count_must_be_consistent(self):
        with pytest.raises(ValueError):
            ChunkCandidate(
                start=0,
                end=5,
                content="abc",
                character_count=3,
            )


class TestChunkingConfiguration:
    def test_measurement_unit_is_fixed(self):
        assert ChunkingConfiguration(max_characters=10).measurement_unit == (
            "unicode_code_points"
        )
        assert MEASUREMENT_UNIT == "unicode_code_points"

    def test_rejects_bool_and_non_positive(self):
        for value in (True, False, 0, -1, 1.5, "10", None):
            with pytest.raises(InvalidChunkingConfigurationError):
                ChunkingConfiguration(max_characters=value)

    def test_immutable(self):
        configuration = ChunkingConfiguration(max_characters=5)
        with pytest.raises(dataclasses.FrozenInstanceError):
            configuration.max_characters = 6  # type: ignore[misc]

    def test_only_contract_parameters_exist(self):
        # 07A/07B v0.4 (§4.2 et §11.2) remplacent l'invariant v0.3 : le modèle
        # commun porte `max_characters` et les trois paramètres Fixed-Size,
        # facultatifs et sans effet pour Structure-aware.
        fields = {field.name for field in dataclasses.fields(ChunkingConfiguration)}
        assert fields == {
            "max_characters",
            "overlap_characters",
            "boundary_preference",
            "boundary_search_window",
        }
        configuration = ChunkingConfiguration(max_characters=10)
        assert configuration.overlap_characters is None
        assert configuration.boundary_preference is None
        assert configuration.boundary_search_window is None


class TestChunkingDiagnostic:
    def test_defaults_chunk_ids_empty_tuple(self):
        diagnostic = ChunkingDiagnostic(
            code="X",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.INPUT_VALIDATION,
            message="m",
        )
        assert diagnostic.chunk_ids == ()
        assert diagnostic.element_ids == ()
        assert diagnostic.blocking is False

    def test_error_is_blocking(self):
        diagnostic = ChunkingDiagnostic(
            code="X",
            severity=DiagnosticSeverity.ERROR,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="m",
        )
        assert diagnostic.blocking is True

    def test_with_chunk_ids_does_not_mutate(self):
        diagnostic = ChunkingDiagnostic(
            code="X",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="m",
        )
        finalized = diagnostic.with_chunk_ids((uuid4(),))
        assert diagnostic.chunk_ids == ()
        assert finalized.chunk_ids != ()
        assert finalized.code == diagnostic.code


class TestCoveragePolicy:
    def test_values(self):
        assert {item.value for item in CoveragePolicy} == {
            "disjoint",
            "declared_overlap",
        }
        assert CoveragePolicy.DISJOINT.value == "disjoint"


class TestDiagnosticEnums:
    def test_severity_values(self):
        assert {item.value for item in DiagnosticSeverity} == {
            "info",
            "warning",
            "error",
        }

    def test_phase_values(self):
        assert {item.value for item in ChunkingPhase} == {
            "input_validation",
            "configuration_validation",
            "hierarchy_reconstruction",
            "structural_unit_construction",
            "boundary_detection",
            "chunk_assembly",
            "chunk_validation",
        }

    def test_origin_values(self):
        assert {item.value for item in ContentSpanOrigin} == {
            "document_element",
            "residual",
            "separator",
        }

    def test_context_role_values(self):
        assert {item.value for item in ContextRole} == {
            "explicit_ancestor",
            "heading_context",
            "structural_container",
            "associated_resource",
        }


class TestStructuralInternals:
    def test_residual_unit_has_no_source_element_ids(self):
        unit = StructuralUnit(
            unit_id="residual:0:1",
            kind=StructuralUnitKind.RESIDUAL,
            start=0,
            end=1,
            order=0,
        )
        assert unit.kind is StructuralUnitKind.RESIDUAL
        assert unit.element_ids == ()

    def test_boundary_candidate_fields(self):
        candidate = BoundaryCandidate(
            position=5,
            left_unit_id="u1",
            right_unit_id="u2",
            kind=BoundaryKind.PARAGRAPH,
            disposition=BoundaryDisposition.PERMITTED,
            priority=2,
            reason_code="PARAGRAPH_BOUNDARY",
            element_ids=("e1", "e2"),
        )
        assert candidate.priority == 2
        assert candidate.element_ids == ("e1", "e2")

    def test_document_structure_relations_separated(self):
        structure = DocumentStructure(
            ordered_element_ids=("r", "c"),
            root_element_ids=("r",),
            parent_relations=(("c", "r"),),
            child_relations=(("r", ("c",)),),
            explicit_ancestor_ids=(("c", ("r",)),),
            heading_context_ids=(("c", ("h",)),),
            container_element_ids=("r",),
        )
        assert structure.parent("c") == "r"
        assert structure.children("r") == ("c",)
        assert structure.ancestors("c") == ("r",)
        assert structure.heading_context("c") == ("h",)
        assert structure.ordered_element_ids == ("r", "c")

    def test_build_results_are_immutable(self):
        result = StructuralUnitBuildResult(units=())
        assert isinstance(result.units, tuple)
        with pytest.raises(dataclasses.FrozenInstanceError):
            result.units = ()  # type: ignore[misc]


class TestChunkModelContract:
    def test_chunk_fields_are_required(self):
        with pytest.raises(TypeError):
            Chunk(  # type: ignore[call-arg]
                chunk_id=uuid4(),
                chunk_set_id=uuid4(),
                ordinal=0,
                content="x",
                start=0,
                end=1,
                character_count=1,
                content_spans=(),
                represented_elements=(),
            )

    def test_chunk_set_requires_validation_report(self):
        with pytest.raises(TypeError):
            ChunkSet(  # type: ignore[call-arg]
                chunk_set_id=uuid4(),
                document_id=None,
                schema_version="1.0.0",
                input_sha256="0",
                input_representation_sha256="0",
                representation_fingerprint_version=(
                    "document-representation-c14n-v1"
                ),
                input_character_count=0,
                source_format=None,
                document_provenance=Provenance(),
                resources=(),
                strategy="structure_aware",
                strategy_version="1.0.0",
                configuration=ChunkingConfiguration(max_characters=10),
                coverage_policy=CoveragePolicy.DISJOINT,
                chunks=(),
                diagnostics=(),
                created_at=__import__("datetime").datetime.now(
                    __import__("datetime").timezone.utc
                ),
            )


class TestNoFinalIdentifiersBeforeManager:
    def test_strategy_result_has_no_chunk_set(self):
        from app.modules.chunking.models.structure import StrategySegmentationResult

        result = StrategySegmentationResult(candidates=(), diagnostics=())
        assert not hasattr(result, "chunk_set_id")


def test_timezone_aware_import_used_by_report():
    from datetime import datetime, timezone

    assert datetime.now(timezone.utc).tzinfo is not None


def _chunk_with_ids(chunk_id, chunk_set_id) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        chunk_set_id=chunk_set_id,
        ordinal=0,
        content="abc",
        start=0,
        end=3,
        character_count=3,
        content_spans=(
            _span(ContentSpanOrigin.DOCUMENT_ELEMENT, 0, 3, "e1"),
        ),
        represented_elements=(),
        context_elements=(),
    )


def _chunk_set_values(chunk_set_id: object) -> dict[str, object]:
    return {
        "chunk_set_id": chunk_set_id,
        "document_id": None,
        "schema_version": "1.0.0",
        "input_sha256": "0" * 64,
        "input_representation_sha256": "0" * 64,
        "representation_fingerprint_version": "document-representation-c14n-v1",
        "input_character_count": 0,
        "source_format": None,
        "document_provenance": Provenance(),
        "resources": (),
        "strategy": "structure_aware",
        "strategy_version": "1.0.0",
        "configuration": ChunkingConfiguration(max_characters=10),
        "coverage_policy": CoveragePolicy.DISJOINT,
        "chunks": (),
        "diagnostics": (),
        "created_at": datetime.now(timezone.utc),
    }


class TestChunkIdentifiers:
    def test_valid_uuid_identifiers_are_accepted(self):
        chunk_id = uuid4()
        chunk_set_id = uuid4()
        chunk = _chunk_with_ids(chunk_id, chunk_set_id)
        assert chunk.chunk_id is chunk_id
        assert chunk.chunk_set_id is chunk_set_id
        assert isinstance(chunk.chunk_id, UUID)
        assert isinstance(chunk.chunk_set_id, UUID)

    @pytest.mark.parametrize(
        "invalid_id",
        ["chunk", "00000000-0000-0000-0000-000000000000-", 42, None, object()],
    )
    def test_invalid_chunk_id_is_rejected(self, invalid_id):
        with pytest.raises(ValueError):
            _chunk_with_ids(invalid_id, uuid4())

    @pytest.mark.parametrize(
        "invalid_id",
        ["set", 0, None, object(), ("not", "a", "uuid")],
    )
    def test_invalid_chunk_set_id_is_rejected(self, invalid_id):
        with pytest.raises(ValueError):
            _chunk_with_ids(uuid4(), invalid_id)


class TestChunkSetIdentifiers:
    @pytest.mark.parametrize("invalid_id", ["set", 0, None, object()])
    def test_candidate_rejects_non_uuid_chunk_set_id(self, invalid_id):
        with pytest.raises(ValueError, match="chunk_set_id doit être un UUID"):
            ChunkSetCandidate(**_chunk_set_values(invalid_id))

    @pytest.mark.parametrize("invalid_id", ["set", 0, None, object()])
    def test_chunk_set_rejects_non_uuid_chunk_set_id(self, invalid_id):
        with pytest.raises(ValueError, match="chunk_set_id doit être un UUID"):
            ChunkSet(
                **_chunk_set_values(invalid_id),
                validation_report=ChunkSetValidationReport(
                    valid=True,
                    checked_chunk_count=0,
                    checked_character_count=0,
                ),
            )

    def test_candidate_accepts_uuid_chunk_set_id(self):
        chunk_set_id = uuid4()
        candidate = ChunkSetCandidate(**_chunk_set_values(chunk_set_id))
        assert candidate.chunk_set_id is chunk_set_id
