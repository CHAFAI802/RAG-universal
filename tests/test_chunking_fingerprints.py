"""Tests des empreintes textuelle et canonique (contrat 8.8, 8.9, 13.8)."""

from __future__ import annotations

import hashlib
import json

import pytest

from app.modules.chunking.components.fingerprint_builder import (
    REPRESENTATION_FINGERPRINT_VERSION,
    FingerprintBuilder,
    representation_payload,
)
from app.modules.chunking.exceptions import InvalidChunkingInputError
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Fidelity,
    Provenance,
    RecognitionType,
    ResourceReference,
)


BUILDER = FingerprintBuilder()


def document(
    text: str = "abc",
    *,
    elements: tuple[DocumentElement, ...] = (),
    provenance: Provenance = Provenance(),
    source_format: str | None = None,
    source_length: int | None = None,
    resources: tuple[ResourceReference, ...] = (),
    document_id: str | None = None,
) -> DocumentRepresentation:
    return DocumentRepresentation(
        text=text,
        document_id=document_id,
        elements=elements,
        provenance=provenance,
        source_format=source_format,
        source_length=source_length,
        resources=resources,
    )


def paragraph(
    element_id: str = "p1",
    *,
    start: int = 0,
    end: int = 3,
    content: str = "abc",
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


class TestTextFingerprint:
    def test_matches_sha256_of_utf8(self):
        doc = document("é漢")
        assert BUILDER.text_sha256(doc) == hashlib.sha256(
            "é漢".encode("utf-8")
        ).hexdigest()

    def test_empty_text_is_hashed(self):
        assert BUILDER.text_sha256(document("")) == hashlib.sha256(b"").hexdigest()

    def test_same_text_different_structure_has_same_text_hash(self):
        first = document("abc", elements=(paragraph(),))
        second = document("abc", elements=(paragraph(start=0, end=3, order=9),))
        assert BUILDER.text_sha256(first) == BUILDER.text_sha256(second)

    def test_invalid_surrogate_is_rejected(self):
        with pytest.raises(InvalidChunkingInputError) as error:
            BUILDER.text_sha256(document("\ud800"))
        assert any(
            diagnostic.code == "INPUT_UTF8_ENCODING_INVALID"
            for diagnostic in error.value.diagnostics
        )


class TestCanonicalRepresentation:
    def test_version(self):
        assert REPRESENTATION_FINGERPRINT_VERSION == "document-representation-c14n-v1"

    def test_exact_payload_for_minimal_document(self):
        payload = representation_payload(document("abc"))
        assert payload == (
            b'{"document_id":null,"elements":[],'
            b'"provenance":{"extractor":null,"metadata":[],"provider":null},'
            b'"resources":[],"source_format":null,"source_length":null,'
            b'"text":"abc"}'
        )

    def test_every_top_level_field_is_projected(self):
        doc = document(
            "abc",
            document_id="doc-7",
            source_format="md",
            source_length=42,
            provenance=Provenance(provider="p", extractor="e"),
            resources=(ResourceReference(identifier="r1", mime_type="image/png"),),
        )
        parsed = json.loads(representation_payload(doc))
        assert parsed["document_id"] == "doc-7"
        assert parsed["source_format"] == "md"
        assert parsed["source_length"] == 42
        assert parsed["provenance"] == {
            "provider": "p",
            "extractor": "e",
            "metadata": [],
        }
        assert parsed["resources"][0]["identifier"] == "r1"
        assert parsed["resources"][0]["mime_type"] == "image/png"

    def test_metadata_is_ordered_pair_list_with_duplicate_keys(self):
        doc = document(
            "abc",
            provenance=Provenance(
                metadata=(("k", 1), ("k", 2), ("z", "é")),
            ),
        )
        payload = representation_payload(doc)
        assert b'"metadata":[["k",1],["k",2],["z","\xc3\xa9"]]' in payload
        parsed = json.loads(payload)
        assert parsed["provenance"]["metadata"] == [["k", 1], ["k", 2], ["z", "é"]]

    def test_element_fields_are_all_projected(self):
        element = DocumentElement(
            element_id="h1",
            element_type=DocumentElementType.HEADING,
            content="abc",
            order=3,
            start=0,
            end=3,
            source_start=10,
            source_end=13,
            level=2,
            parent_id=None,
            child_ids=(),
            provenance=Provenance(provider="prov", metadata=(("a", True),)),
            evidence=("rule",),
            recognition=RecognitionType.HEURISTIC,
            confidence=0.75,
            uncertain=True,
            resource=ResourceReference(identifier="r1"),
            fidelity=Fidelity.FAITHFUL,
        )
        parsed = json.loads(
            representation_payload(document("abc", elements=(element,)))
        )
        projected = parsed["elements"][0]
        assert projected == {
            "element_id": "h1",
            "element_type": "heading",
            "content": "abc",
            "order": 3,
            "start": 0,
            "end": 3,
            "source_start": 10,
            "source_end": 13,
            "level": 2,
            "parent_id": None,
            "child_ids": [],
            "provenance": {
                "provider": "prov",
                "extractor": None,
                "metadata": [["a", True]],
            },
            "evidence": ["rule"],
            "recognition": "heuristic",
            "confidence": 0.75,
            "uncertain": True,
            "resource": {
                "identifier": "r1",
                "mime_type": None,
                "format": None,
                "sha256": None,
                "size_bytes": None,
                "source": None,
            },
            "fidelity": "faithful",
        }

    def test_key_order_is_sorted_and_compact(self):
        payload = representation_payload(document("abc", source_format="txt"))
        decoded = payload.decode("utf-8")
        # Les clés sont triées, sans espaces additionnels.
        assert '{"document_id":null,"elements":[]' in decoded
        assert ": " not in decoded
        assert ", " not in decoded

    def test_unicode_is_not_escaped(self):
        payload = representation_payload(document("é漢"))
        assert "é漢".encode("utf-8") in payload
        assert b"\\u00e9" not in payload

    def test_same_text_different_structure_differs(self):
        one = document("abc", elements=(paragraph(),))
        two = document("abc", elements=(paragraph(level=1),))
        assert BUILDER.representation_sha256(one) != BUILDER.representation_sha256(two)

    def test_element_order_matters(self):
        p1 = paragraph("p1", start=0, end=1, content="a", order=0)
        p2 = paragraph("p2", start=1, end=3, content="bc", order=1)
        first = document("abc", elements=(p1, p2))
        second = document("abc", elements=(p2, p1))
        assert BUILDER.representation_sha256(first) != BUILDER.representation_sha256(second)

    def test_deterministic(self):
        doc = document(
            "abc",
            elements=(paragraph(),),
            provenance=Provenance(metadata=(("x", 0.25),)),
        )
        assert BUILDER.representation_sha256(doc) == BUILDER.representation_sha256(doc)

    def test_input_is_not_modified(self):
        doc = document("abc", elements=(paragraph(),))
        before = doc
        BUILDER.representation_sha256(doc)
        BUILDER.text_sha256(doc)
        assert doc == before

    @pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
    def test_nonfinite_metadata_is_rejected(self, value):
        doc = document("abc", provenance=Provenance(metadata=(("x", value),)))
        with pytest.raises(InvalidChunkingInputError) as error:
            BUILDER.representation_sha256(doc)
        assert any(
            diagnostic.code == "INPUT_NONFINITE_METADATA_VALUE"
            for diagnostic in error.value.diagnostics
        )

    def test_nonfinite_nested_metadata_is_rejected(self):
        doc = document(
            "abc",
            elements=(paragraph(provenance=Provenance(metadata=(("x", [1, float("nan")]),))),),
        )
        with pytest.raises(InvalidChunkingInputError):
            representation_payload(doc)

    def test_finite_float_is_accepted(self):
        doc = document("abc", provenance=Provenance(metadata=(("x", 1.5),)))
        assert '"x",1.5' in representation_payload(doc).decode("utf-8")

