"""Tests des exceptions, diagnostics et erreurs bloquantes (contrat 10)."""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest

from app.modules.chunking.components.hierarchy_builder import HierarchyBuilder
from app.modules.chunking.components.input_validator import InputValidator
from app.modules.chunking.exceptions import (
    ChunkSetValidationError,
    ChunkingError,
    ChunkingExecutionError,
    DocumentStructureError,
    InvalidChunkingConfigurationError,
    InvalidChunkingInputError,
    SegmentationIntegrityError,
)
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
    has_blocking,
    sort_diagnostics,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    ResourceReference,
)


def paragraph(
    element_id: str = "p1",
    *,
    content: str = "AAA",
    start: int = 0,
    end: int = 3,
    **kwargs,
) -> DocumentElement:
    return DocumentElement(
        element_id=element_id,
        element_type=DocumentElementType.PARAGRAPH,
        content=content,
        order=kwargs.pop("order", 0),
        start=start,
        end=end,
        **kwargs,
    )


def document(text: str = "AAA", *elements: DocumentElement, **kwargs):
    return DocumentRepresentation(
        text=text,
        source_format=kwargs.pop("source_format", "txt"),
        elements=tuple(elements),
        **kwargs,
    )


def input_errors(document_: DocumentRepresentation, max_characters: int = 10):
    with pytest.raises(InvalidChunkingInputError) as error:
        InputValidator().validate(
            document_, ChunkingConfiguration(max_characters=max_characters)
        )
    return error.value


class TestExceptionHierarchy:
    @pytest.mark.parametrize(
        "exception_type",
        [
            InvalidChunkingInputError,
            InvalidChunkingConfigurationError,
            DocumentStructureError,
            SegmentationIntegrityError,
            ChunkSetValidationError,
            ChunkingExecutionError,
        ],
    )
    def test_specialized_errors_derive_from_chunking_error(self, exception_type):
        assert issubclass(exception_type, ChunkingError)

    def test_diagnostics_default_to_empty_tuple(self):
        error = ChunkingError("échec")
        assert error.diagnostics == ()
        assert str(error) == "échec"

    def test_diagnostics_are_preserved(self):
        diagnostic = ChunkingDiagnostic(
            code="INPUT_EMPTY_TEXT",
            severity=DiagnosticSeverity.ERROR,
            phase=ChunkingPhase.INPUT_VALIDATION,
            message="vide",
        )
        error = InvalidChunkingInputError("échec", diagnostics=(diagnostic,))
        assert error.diagnostics == (diagnostic,)


class TestDiagnosticModel:
    def test_fields_and_defaults(self):
        diagnostic = ChunkingDiagnostic(
            code="X",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="m",
        )
        assert diagnostic.element_ids == ()
        assert diagnostic.chunk_ids == ()
        assert diagnostic.start is None
        assert diagnostic.end is None
        assert diagnostic.details == ()
        assert diagnostic.blocking is False

    def test_severity_values(self):
        assert DiagnosticSeverity.INFO.value == "info"
        assert DiagnosticSeverity.WARNING.value == "warning"
        assert DiagnosticSeverity.ERROR.value == "error"

    def test_phase_values(self):
        assert {phase.value for phase in ChunkingPhase} == {
            "input_validation",
            "configuration_validation",
            "hierarchy_reconstruction",
            "structural_unit_construction",
            "boundary_detection",
            "chunk_assembly",
            "chunk_validation",
        }

    def test_chunk_ids_finalization_is_immutable(self):
        diagnostic = ChunkingDiagnostic(
            code="X",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="m",
        )
        chunk_id = uuid4()
        finalized = diagnostic.with_chunk_ids((chunk_id,))
        assert diagnostic.chunk_ids == ()
        assert finalized.chunk_ids == (chunk_id,)
        assert finalized.code == diagnostic.code

    def test_sorting_by_phase_position_and_code(self):
        late = ChunkingDiagnostic(
            code="Z",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="m",
            start=0,
        )
        early = ChunkingDiagnostic(
            code="B",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.INPUT_VALIDATION,
            message="m",
            start=5,
        )
        early_same_phase = ChunkingDiagnostic(
            code="A",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.INPUT_VALIDATION,
            message="m",
            start=5,
        )
        ordered = sort_diagnostics((late, early, early_same_phase))
        assert ordered == (early_same_phase, early, late)

    def test_has_blocking(self):
        info = ChunkingDiagnostic(
            code="X",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="m",
        )
        error = replace(info, severity=DiagnosticSeverity.ERROR)
        assert has_blocking((info,)) is False
        assert has_blocking((info, error)) is True


class TestConfigurationErrors:
    @pytest.mark.parametrize("value", [0, -1, True, False, 1.5, "10"])
    def test_invalid_max_characters(self, value):
        with pytest.raises(InvalidChunkingConfigurationError) as error:
            ChunkingConfiguration(max_characters=value)
        assert error.value.diagnostics
        assert all(
            diagnostic.phase is ChunkingPhase.CONFIGURATION_VALIDATION
            for diagnostic in error.value.diagnostics
        )


class TestInputErrors:
    def test_invalid_document_type(self):
        with pytest.raises(InvalidChunkingInputError) as error:
            InputValidator().validate(
                "not a document", ChunkingConfiguration(max_characters=10)
            )
        assert any(
            diagnostic.code == "INPUT_INVALID_TYPE"
            for diagnostic in error.value.diagnostics
        )

    def test_empty_text(self):
        errors = input_errors(document("   \n\t"))
        assert any(d.code == "INPUT_EMPTY_TEXT" for d in errors.diagnostics)

    def test_invalid_utf8(self):
        errors = input_errors(document("\ud800"))
        assert any(
            d.code == "INPUT_UTF8_ENCODING_INVALID" for d in errors.diagnostics
        )

    def test_invalid_source_length(self):
        document_ = document("AAA")
        object.__setattr__(document_, "source_length", True)
        errors = input_errors(document_)
        assert any(d.code == "SOURCE_LENGTH_INVALID" for d in errors.diagnostics)

    def test_duplicate_element_ids(self):
        first = paragraph("p1")
        second = paragraph("p2")
        document_ = document("AAAAAA", first, second)
        # Le modèle d'entrée refuse déjà les doublons ; on vérifie le contrôle
        # défensif du validateur sur une représentation non validée.
        object.__setattr__(second, "element_id", "p1")
        errors = input_errors(document_)
        assert any(d.code == "DUPLICATE_ELEMENT_ID" for d in errors.diagnostics)

    def test_invalid_offsets(self):
        element = paragraph()
        object.__setattr__(element, "start", 5)
        object.__setattr__(element, "end", 2)
        errors = input_errors(document("AAA", element))
        assert any(d.code == "INVALID_ELEMENT_OFFSETS" for d in errors.diagnostics)

    def test_content_offset_mismatch(self):
        element = paragraph(content="ZZZ")
        errors = input_errors(document("AAA", element))
        assert any(
            d.code == "ELEMENT_CONTENT_OFFSET_MISMATCH"
            for d in errors.diagnostics
        )

    def test_list_and_table_are_exempt_from_content_match(self):
        listing = DocumentElement(
            element_id="l1",
            element_type=DocumentElementType.LIST,
            content="",
            order=0,
            start=0,
            end=3,
        )
        table = DocumentElement(
            element_id="t1",
            element_type=DocumentElementType.TABLE,
            content="",
            order=1,
            start=0,
            end=3,
        )
        # Aucune erreur de correspondance contenu/positions pour LIST et TABLE.
        InputValidator().validate(
            document("AAA", listing, table),
            ChunkingConfiguration(max_characters=10),
        )

    def test_undeclared_resource(self):
        element = paragraph(resource=ResourceReference(identifier="img1"))
        errors = input_errors(document("AAA", element))
        assert any(
            d.code == "UNDECLARED_RESOURCE_REFERENCE" for d in errors.diagnostics
        )

    def test_declared_resource_is_accepted(self):
        resource = ResourceReference(identifier="img1")
        element = paragraph(resource=resource)
        document_ = document("AAA", element, resources=(resource,))
        InputValidator().validate(
            document_, ChunkingConfiguration(max_characters=10)
        )

    def test_nonfinite_metadata(self):
        element = paragraph(
            provenance=Provenance(metadata=(("score", float("nan")),))
        )
        errors = input_errors(document("AAA", element))
        assert any(
            d.code == "INPUT_NONFINITE_METADATA_VALUE" for d in errors.diagnostics
        )

    def test_errors_do_not_leak_document_text(self):
        secret = "SECRET-CONTENT"
        element = paragraph(content="autre")
        errors = input_errors(document(secret, element))
        messages = " ".join(d.message for d in errors.diagnostics) + str(errors)
        assert secret not in messages

    def test_input_is_not_repaired(self):
        broken = paragraph(content="ZZZ")
        document_ = document("AAA", broken)
        with pytest.raises(InvalidChunkingInputError):
            InputValidator().validate(
                document_, ChunkingConfiguration(max_characters=10)
            )
        assert document_.elements[0].content == "ZZZ"


class TestHierarchyErrors:
    def build(self, document_):
        return HierarchyBuilder().build(document_)

    def test_unknown_parent_reference(self):
        element = paragraph()
        document_ = document("AAA", element)
        object.__setattr__(element, "parent_id", "ghost")
        with pytest.raises(DocumentStructureError) as error:
            self.build(document_)
        assert any(
            d.code == "UNKNOWN_PARENT_REFERENCE" for d in error.value.diagnostics
        )

    def test_unknown_child_reference(self):
        element = paragraph()
        document_ = document("AAA", element)
        object.__setattr__(element, "child_ids", ("ghost",))
        with pytest.raises(DocumentStructureError) as error:
            self.build(document_)
        assert any(
            d.code == "UNKNOWN_CHILD_REFERENCE" for d in error.value.diagnostics
        )

    def test_parent_child_mismatch(self):
        parent = paragraph("p1")
        child = paragraph("c1")
        document_ = document("AAAAAA", parent, child)
        object.__setattr__(parent, "child_ids", ("c1",))
        with pytest.raises(DocumentStructureError) as error:
            self.build(document_)
        assert any(
            d.code == "PARENT_CHILD_MISMATCH" for d in error.value.diagnostics
        )

    def test_multiple_parents(self):
        first = paragraph("p1")
        second = paragraph("p2", start=3, end=6)
        child = paragraph("c1", start=0, end=3)
        document_ = document("AAAAAA", first, second, child)
        object.__setattr__(first, "child_ids", ("c1",))
        object.__setattr__(second, "child_ids", ("c1",))
        object.__setattr__(child, "parent_id", "p1")
        with pytest.raises(DocumentStructureError) as error:
            self.build(document_)
        assert any(
            d.code == "MULTIPLE_PARENT_REFERENCES"
            for d in error.value.diagnostics
        )

    def test_cycle(self):
        first = paragraph("a")
        second = paragraph("b", start=3, end=6)
        document_ = document("AAAAAA", first, second)
        object.__setattr__(first, "child_ids", ("b",))
        object.__setattr__(second, "parent_id", "a")
        object.__setattr__(second, "child_ids", ("a",))
        object.__setattr__(first, "parent_id", "b")
        with pytest.raises(DocumentStructureError) as error:
            self.build(document_)
        assert any(d.code == "HIERARCHY_CYCLE" for d in error.value.diagnostics)

    def test_sibling_overlap(self):
        first = paragraph("p1", start=0, end=3)
        second = paragraph("p2", start=2, end=5)
        with pytest.raises(DocumentStructureError) as error:
            self.build(document("AAAAA", first, second))
        assert any(d.code == "SIBLING_OVERLAP" for d in error.value.diagnostics)

    def test_no_relation_is_repaired(self):
        first = paragraph("p1")
        document_ = document("AAA", first)
        object.__setattr__(first, "parent_id", "ghost")
        with pytest.raises(DocumentStructureError):
            self.build(document_)
        assert first.parent_id == "ghost"
