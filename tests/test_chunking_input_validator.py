"""Tests de validation d'entrée et de configuration (contrat 2 et 10.3).

Certains cas de bornes invalides ou de surrogate sont impossibles à exprimer
avec `DocumentRepresentation.__post_init__` (il les refuse déjà). Ils sont
injectés par sous-classe qui contourne le constructeur dataclass, ce qui
permet de vérifier que le validateur de Chunking les détecte.
"""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest

from app.modules.chunking import ChunkingConfiguration, ChunkingPhase
from app.modules.chunking.components.input_validator import InputValidator
from app.modules.chunking.exceptions import (
    InvalidChunkingConfigurationError,
    InvalidChunkingInputError,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    ResourceReference,
)

VALIDATOR = InputValidator
CONFIG = ChunkingConfiguration(max_characters=100)


def representation(text: str, **kwargs) -> DocumentRepresentation:
    return DocumentRepresentation(text=text, source_format="txt", **kwargs)


def paragraph(
    element_id: str,
    content: str,
    start: int,
    order: int = 0,
    **kwargs,
) -> DocumentElement:
    return DocumentElement(
        element_id=element_id,
        element_type=DocumentElementType.PARAGRAPH,
        content=content,
        order=order,
        start=start,
        end=start + len(content),
        **kwargs,
    )


def _with_raw(document: DocumentRepresentation, **fields: Any) -> DocumentRepresentation:
    """Copie non validée en ignorant `__post_init__` (état hors contrat)."""
    values = {
        "text": document.text,
        "document_id": document.document_id,
        "elements": document.elements,
        "provenance": document.provenance,
        "source_format": document.source_format,
        "source_length": document.source_length,
        "resources": document.resources,
    }
    values.update(fields)
    raw = object.__new__(DocumentRepresentation)
    for name, value in values.items():
        object.__setattr__(raw, name, value)
    return raw


def _with_elements(
    document: DocumentRepresentation, elements
) -> DocumentRepresentation:
    return _with_raw(document, elements=tuple(elements))


def _mutated_element(base: DocumentElement, **changes: Any) -> DocumentElement:
    """Élèment construit puis modifié hors invariant dataclass (état invalide)."""
    element = dataclasses.replace(base)
    for name, value in changes.items():
        object.__setattr__(element, name, value)
    return element


class TestValidInputs:
    def test_accepts_simple_document(self):
        text = "Un paragraphe.\n\nDeuxième."
        second = text.index("Deuxième.")
        document = representation(
            text,
            elements=(
                paragraph("p1", "Un paragraphe.", 0),
                paragraph("p2", "Deuxième.", second),
            ),
        )
        assert VALIDATOR().validate(document, CONFIG) is None

    def test_empty_text_is_rejected_not_accepted(self):
        with pytest.raises(InvalidChunkingInputError):
            VALIDATOR().validate(representation(""), CONFIG)

    def test_list_and_table_content_exceptions(self):
        text = "Titre\nUn contenu unique long"
        document = representation(
            text,
            elements=(
                DocumentElement(
                    element_id="list1",
                    element_type=DocumentElementType.LIST,
                    content="",
                    order=0,
                    start=0,
                    end=len(text),
                    child_ids=("li1",),
                ),
                DocumentElement(
                    element_id="li1",
                    element_type=DocumentElementType.LIST_ITEM,
                    content="Un contenu unique long",
                    order=1,
                    start=6,
                    end=len(text),
                    parent_id="list1",
                ),
                DocumentElement(
                    element_id="table1",
                    element_type=DocumentElementType.TABLE,
                    content="",
                    order=2,
                    start=0,
                    end=len(text),
                    child_ids=("row1",),
                ),
                DocumentElement(
                    element_id="row1",
                    element_type=DocumentElementType.ROW,
                    content="Un contenu unique long",
                    order=3,
                    start=6,
                    end=len(text),
                    parent_id="table1",
                    child_ids=("cell1",),
                ),
                DocumentElement(
                    element_id="cell1",
                    element_type=DocumentElementType.CELL,
                    content="Un contenu unique long",
                    order=4,
                    start=6,
                    end=len(text),
                    parent_id="row1",
                ),
            ),
        )
        assert VALIDATOR().validate(document, CONFIG) is None

    def test_container_without_offsets_is_accepted(self):
        document = representation(
            "abc",
            elements=(
                DocumentElement(
                    element_id="list1",
                    element_type=DocumentElementType.LIST,
                    content="",
                    order=0,
                ),
            ),
        )
        assert VALIDATOR().validate(document, CONFIG) is None

    def test_finite_float_metadata_is_accepted(self):
        document = representation(
            "abc",
            provenance=Provenance(
                metadata=(("score", 0.5), ("ratio", 1), ("flag", True))
            ),
        )
        assert VALIDATOR().validate(document, CONFIG) is None


class TestRejectedInputs:
    def test_wrong_document_type(self):
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate("texte", CONFIG)  # type: ignore[arg-type]
        assert "INPUT_INVALID_TYPE" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_empty_text(self):
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(representation(""), CONFIG)
        assert "INPUT_EMPTY_TEXT" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_whitespace_only_text(self):
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(representation("   \n\t  "), CONFIG)
        assert "INPUT_EMPTY_TEXT" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_duplicate_element_ids(self):
        document = _with_elements(
            representation("abc"),
            (paragraph("p1", "ab", 0), paragraph("p1", "c", 1)),
        )
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "DUPLICATE_ELEMENT_ID" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    @pytest.mark.parametrize("invalid_id", [42, ["not", "an", "id"]])
    def test_non_string_element_id_is_rejected(self, invalid_id):
        element = _mutated_element(
            paragraph("p1", "abc", 0),
            element_id=invalid_id,
        )
        document = _with_elements(representation("abc"), (element,))

        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)

        diagnostic = next(
            item
            for item in excinfo.value.diagnostics
            if item.code == "INPUT_INVALID_TYPE"
        )
        assert diagnostic.blocking is True
        assert diagnostic.phase is ChunkingPhase.INPUT_VALIDATION
        assert diagnostic.element_ids == ()

    def test_string_element_id_is_accepted(self):
        document = representation(
            "abc",
            elements=(paragraph("p1", "abc", 0),),
        )
        assert VALIDATOR().validate(document, CONFIG) is None

    def test_invalid_negative_offsets(self):
        document = _with_elements(
            representation("abc"),
            (_mutated_element(paragraph("p1", "abc", 0), start=-1),),
        )
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "INVALID_ELEMENT_OFFSETS" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_offsets_beyond_text(self):
        document = _with_elements(
            representation("abc"),
            (_mutated_element(paragraph("p1", "abc", 0), end=99),),
        )
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "INVALID_ELEMENT_OFFSETS" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_one_bound_only(self):
        document = _with_elements(
            representation("abc"),
            (_mutated_element(paragraph("p1", "abc", 0), start=None),),
        )
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "INVALID_ELEMENT_OFFSETS" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_end_before_start(self):
        document = _with_elements(
            representation("abc"),
            (_mutated_element(paragraph("p1", "abc", 0), start=2, end=1),),
        )
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "INVALID_ELEMENT_OFFSETS" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_content_offset_mismatch(self):
        document = _with_elements(
            representation("abc"),
            (_mutated_element(paragraph("p1", "abc", 0), content="xyz"),),
        )
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "ELEMENT_CONTENT_OFFSET_MISMATCH" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_content_mismatch_on_list_item_is_not_exempt(self):
        document = _with_elements(
            representation("abc"),
            (
                DocumentElement(
                    element_id="l1",
                    element_type=DocumentElementType.LIST,
                    content="",
                    order=0,
                    start=0,
                    end=3,
                    child_ids=("li1",),
                ),
                DocumentElement(
                    element_id="li1",
                    element_type=DocumentElementType.LIST_ITEM,
                    content="different",
                    order=1,
                    start=0,
                    end=3,
                    parent_id="l1",
                ),
            ),
        )
        document = _with_raw(document, text="different")
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "ELEMENT_CONTENT_OFFSET_MISMATCH" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_undeclared_resource_reference(self):
        document = _with_elements(
            representation("abc"),
            (paragraph("p1", "abc", 0, resource=ResourceReference(identifier="r1")),),
        )
        object.__setattr__(document, "_text", "abc")
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "UNDECLARED_RESOURCE_REFERENCE" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_declared_resource_is_accepted(self):
        resource = ResourceReference(identifier="r1")
        document = representation(
            "abc",
            resources=(resource,),
            elements=(paragraph("p1", "abc", 0, resource=resource),),
        )
        assert VALIDATOR().validate(document, CONFIG) is None

    def test_invalid_source_length(self):
        document = _with_raw(representation("abc"), source_length=-1)
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "SOURCE_LENGTH_INVALID" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_source_length_bool_is_rejected(self):
        document = _with_raw(representation("abc"), source_length=True)
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "SOURCE_LENGTH_INVALID" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_nonfinite_metadata_values(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            document = representation(
                "abc",
                provenance=Provenance(metadata=(("score", value),)),
            )
            with pytest.raises(InvalidChunkingInputError) as excinfo:
                VALIDATOR().validate(document, CONFIG)
            assert "INPUT_NONFINITE_METADATA_VALUE" in {
                diagnostic.code for diagnostic in excinfo.value.diagnostics
            }

    def test_element_metadata_nonfinite(self):
        document = _with_elements(
            representation("abc"),
            (
                paragraph(
                    "p1",
                    "abc",
                    0,
                    provenance=Provenance(metadata=(("v", float("inf")),)),
                ),
            ),
        )
        assert document.text == "abc"
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "INPUT_NONFINITE_METADATA_VALUE" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_invalid_utf8_text(self):
        document = _with_raw(
            representation("abc"), text="abc\ud800", source_length=4
        )
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "INPUT_UTF8_ENCODING_INVALID" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_invalid_utf8_element_content(self):
        document = _with_elements(
            _with_raw(representation("abc"), text="abc"),
            (
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="abc\ud800",
                    order=0,
                    start=0,
                    end=4,
                ),
            ),
        )
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "INPUT_UTF8_ENCODING_INVALID" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }


class TestConfigurationValidation:
    def test_missing_configuration_raises_configuration_error(self):
        with pytest.raises(InvalidChunkingConfigurationError):
            VALIDATOR().validate(
                representation("abc"),  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
            )

    def test_bool_max_characters(self):
        with pytest.raises(InvalidChunkingConfigurationError):
            VALIDATOR().validate(
                representation("abc"),
                ChunkingConfiguration(max_characters=True),  # type: ignore[arg-type]
            )

    def test_zero_max_characters(self):
        with pytest.raises(InvalidChunkingConfigurationError):
            VALIDATOR().validate(
                representation("abc"),
                ChunkingConfiguration(max_characters=0),
            )

    def test_configuration_error_has_diagnostics(self):
        with pytest.raises(InvalidChunkingConfigurationError) as excinfo:
            VALIDATOR().validate(
                representation("abc"),
                ChunkingConfiguration(max_characters=0),
            )
        assert excinfo.value.diagnostics
        assert excinfo.value.diagnostics[0].phase is (
            ChunkingPhase.CONFIGURATION_VALIDATION
        )

    def test_wrong_configuration_type(self):
        with pytest.raises(InvalidChunkingConfigurationError):
            VALIDATOR().validate(
                representation("abc"),
                {"max_characters": 10},  # type: ignore[arg-type]
            )

    def test_input_errors_never_carry_chunk_ids(self):
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(representation(""), CONFIG)
        for diagnostic in excinfo.value.diagnostics:
            assert diagnostic.chunk_ids == ()


class TestStrictPositionTypes:
    def _document_with(self, **changes):
        base = paragraph("p1", "abc", 0)
        return _with_elements(
            representation("abc"),
            (_mutated_element(base, **changes),),
        )

    def _assert_invalid_offsets(self, document):
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        assert "INVALID_ELEMENT_OFFSETS" in {
            diagnostic.code for diagnostic in excinfo.value.diagnostics
        }

    def test_float_start_is_rejected(self):
        self._assert_invalid_offsets(self._document_with(start=0.0))

    def test_float_end_is_rejected(self):
        self._assert_invalid_offsets(self._document_with(end=3.0))

    def test_bool_start_is_rejected(self):
        self._assert_invalid_offsets(self._document_with(start=True))

    def test_bool_end_is_rejected(self):
        self._assert_invalid_offsets(self._document_with(end=False))

    def test_string_start_is_rejected(self):
        self._assert_invalid_offsets(self._document_with(start="0"))

    def test_none_end_is_rejected_when_start_present(self):
        self._assert_invalid_offsets(self._document_with(end=None))

    def test_negative_start_is_rejected(self):
        self._assert_invalid_offsets(self._document_with(start=-1))

    def test_negative_end_is_rejected(self):
        self._assert_invalid_offsets(self._document_with(start=0, end=-1))

    def test_nonfinite_float_bounds_are_rejected(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            self._assert_invalid_offsets(self._document_with(start=value))
            self._assert_invalid_offsets(self._document_with(end=value))

    def test_inverted_bounds_are_rejected(self):
        self._assert_invalid_offsets(self._document_with(start=2, end=1))

    def test_bound_beyond_text_is_rejected(self):
        self._assert_invalid_offsets(self._document_with(end=99))

    def test_source_start_string_is_rejected(self):
        self._assert_invalid_offsets(
            self._document_with(source_start="0", source_end=3)
        )

    def test_source_end_float_is_rejected(self):
        self._assert_invalid_offsets(
            self._document_with(source_start=0, source_end=3.0)
        )

    def test_source_bool_is_rejected(self):
        self._assert_invalid_offsets(
            self._document_with(source_start=True, source_end=3)
        )

    def test_source_single_bound_is_rejected(self):
        self._assert_invalid_offsets(
            self._document_with(source_start=0, source_end=None)
        )

    def test_negative_source_bound_is_rejected(self):
        self._assert_invalid_offsets(
            self._document_with(source_start=-1, source_end=3)
        )

    def test_inverted_source_bounds_are_rejected(self):
        self._assert_invalid_offsets(
            self._document_with(source_start=3, source_end=1)
        )

    def test_missing_positions_are_accepted(self):
        document = self._document_with(start=None, end=None)
        assert VALIDATOR().validate(document, CONFIG) is None

    def test_end_equal_to_text_length_is_accepted(self):
        assert VALIDATOR().validate(self._document_with(), CONFIG) is None

    def test_empty_span_with_empty_content_is_accepted(self):
        document = self._document_with(start=3, end=3, content="")
        assert VALIDATOR().validate(document, CONFIG) is None

    def test_multiple_invalid_elements_are_all_diagnosed(self):
        document = _with_elements(
            representation("abc"),
            (
                _mutated_element(paragraph("p1", "abc", 0), start=-1),
                _mutated_element(paragraph("p2", "abc", 0), content="zzz"),
            ),
        )
        with pytest.raises(InvalidChunkingInputError) as excinfo:
            VALIDATOR().validate(document, CONFIG)
        diagnostics = {
            diagnostic.code: diagnostic.element_ids
            for diagnostic in excinfo.value.diagnostics
        }
        assert diagnostics["INVALID_ELEMENT_OFFSETS"] == ("p1",)
        assert diagnostics["ELEMENT_CONTENT_OFFSET_MISMATCH"] == ("p2",)

    def test_source_positions_above_normalized_length_are_accepted(self):
        document = self._document_with(source_start=50, source_end=60)
        assert VALIDATOR().validate(document, CONFIG) is None
