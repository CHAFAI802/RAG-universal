"""Empreintes textuelle et de représentation (sections 8.8 et 8.9).

La sérialisation canonique est explicite et versionnée : aucun `repr()`, aucun
`pickle`, aucune sérialisation dépendante de l'environnement Python.
"""

from __future__ import annotations

import hashlib
import json
import math

from app.modules.chunking.exceptions import InvalidChunkingInputError
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentRepresentation,
    Provenance,
    ResourceReference,
)

REPRESENTATION_FINGERPRINT_VERSION = "document-representation-c14n-v1"


def _nonfinite_diagnostic() -> ChunkingDiagnostic:
    return ChunkingDiagnostic(
        code="INPUT_NONFINITE_METADATA_VALUE",
        severity=DiagnosticSeverity.ERROR,
        phase=ChunkingPhase.INPUT_VALIDATION,
        message=(
            "Une métadonnée contient une valeur flottante non finie ; "
            "elle n'est ni remplacée ni normalisée."
        ),
    )


def _utf8_diagnostic() -> ChunkingDiagnostic:
    return ChunkingDiagnostic(
        code="INPUT_UTF8_ENCODING_INVALID",
        severity=DiagnosticSeverity.ERROR,
        phase=ChunkingPhase.INPUT_VALIDATION,
        message="La représentation n'est pas encodable strictement en UTF-8.",
    )


def _check_finite(value: object) -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise InvalidChunkingInputError(
            "Une métadonnée contient une valeur flottante non finie.",
            diagnostics=(_nonfinite_diagnostic(),),
        )
    if isinstance(value, dict):
        for key, item in value.items():
            _check_finite(key)
            _check_finite(item)
    elif isinstance(value, (tuple, list)):
        for item in value:
            _check_finite(item)


def _provenance_projection(provenance: Provenance) -> dict[str, object]:
    return {
        "provider": provenance.provider,
        "extractor": provenance.extractor,
        "metadata": [
            [key, value] for key, value in provenance.metadata
        ],
    }


def _resource_projection(resource: ResourceReference) -> dict[str, object]:
    return {
        "identifier": resource.identifier,
        "mime_type": resource.mime_type,
        "format": resource.format,
        "sha256": resource.sha256,
        "size_bytes": resource.size_bytes,
        "source": resource.source,
    }


def _element_projection(element: DocumentElement) -> dict[str, object]:
    return {
        "element_id": element.element_id,
        "element_type": element.element_type.value,
        "content": element.content,
        "order": element.order,
        "start": element.start,
        "end": element.end,
        "source_start": element.source_start,
        "source_end": element.source_end,
        "level": element.level,
        "parent_id": element.parent_id,
        "child_ids": list(element.child_ids),
        "provenance": _provenance_projection(element.provenance),
        "evidence": list(element.evidence),
        "recognition": element.recognition.value,
        "confidence": element.confidence,
        "uncertain": element.uncertain,
        "resource": (
            None if element.resource is None else _resource_projection(element.resource)
        ),
        "fidelity": None if element.fidelity is None else element.fidelity.value,
    }


def representation_projection(
    document: DocumentRepresentation,
) -> dict[str, object]:
    return {
        "text": document.text,
        "document_id": document.document_id,
        "elements": [
            _element_projection(element) for element in document.elements
        ],
        "provenance": _provenance_projection(document.provenance),
        "source_format": document.source_format,
        "source_length": document.source_length,
        "resources": [
            _resource_projection(resource) for resource in document.resources
        ],
    }


def representation_payload(document: DocumentRepresentation) -> bytes:
    projection = representation_projection(document)
    _check_finite(projection)
    try:
        return json.dumps(
            projection,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8", errors="strict")
    except (UnicodeEncodeError, ValueError) as error:
        if isinstance(error, UnicodeEncodeError):
            raise InvalidChunkingInputError(
                "La représentation n'est pas encodable strictement en UTF-8.",
                diagnostics=(_utf8_diagnostic(),),
            ) from error
        raise InvalidChunkingInputError(
            "Une métadonnée contient une valeur flottante non finie.",
            diagnostics=(_nonfinite_diagnostic(),),
        ) from error


class FingerprintBuilder:
    """Calcule les empreintes sans modifier l'entrée."""

    version = REPRESENTATION_FINGERPRINT_VERSION

    def text_sha256(self, document: DocumentRepresentation) -> str:
        try:
            payload = document.text.encode("utf-8", errors="strict")
        except UnicodeEncodeError as error:
            raise InvalidChunkingInputError(
                "Le texte normalisé n'est pas encodable strictement en UTF-8.",
                diagnostics=(_utf8_diagnostic(),),
            ) from error
        return hashlib.sha256(payload).hexdigest()

    def representation_sha256(self, document: DocumentRepresentation) -> str:
        return hashlib.sha256(representation_payload(document)).hexdigest()


__all__ = [
    "FingerprintBuilder",
    "REPRESENTATION_FINGERPRINT_VERSION",
    "representation_payload",
    "representation_projection",
]
