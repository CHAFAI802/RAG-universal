"""Validation stricte de l'entrée documentaire et de la configuration.

Le validateur ne corrige jamais l'entrée : toute anomalie bloquante produit un
diagnostic `ERROR` et la phase s'arrête par une exception spécialisée.
"""

from __future__ import annotations

import math

from app.modules.chunking.exceptions import (
    InvalidChunkingConfigurationError,
    InvalidChunkingInputError,
)
from app.modules.chunking.models.configuration import (
    ChunkingConfiguration,
    configuration_diagnostic,
)
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
    sort_diagnostics,
)
from app.modules.preparation.document_model import (
    DocumentElementType,
    DocumentRepresentation,
    PrimitiveMetadata,
)

_STRUCTURAL_CONTAINERS = {
    DocumentElementType.LIST,
    DocumentElementType.TABLE,
}


def _diagnostic(
    code: str,
    message: str,
    *,
    phase: ChunkingPhase = ChunkingPhase.INPUT_VALIDATION,
    element_id: str | None = None,
    start: int | None = None,
    end: int | None = None,
) -> ChunkingDiagnostic:
    return ChunkingDiagnostic(
        code=code,
        severity=DiagnosticSeverity.ERROR,
        phase=phase,
        message=message,
        element_ids=() if element_id is None else (element_id,),
        start=start,
        end=end,
    )


def _iter_metadata_values(
    value: PrimitiveMetadata | object,
) -> "list[object]":
    """Collecte récursivement les valeurs primitives d'une métadonnée."""

    if isinstance(value, dict):
        values: list[object] = []
        for key, item in value.items():
            values.append(key)
            values.extend(_iter_metadata_values(item))
        return values
    if isinstance(value, (tuple, list, set, frozenset)):
        values = []
        for item in value:
            values.extend(_iter_metadata_values(item))
        return values
    return [value]


class InputValidator:
    """Contrôle le contrat d'entrée de la section 2 du contrat 07A."""

    def validate(
        self,
        document: DocumentRepresentation,
        configuration: ChunkingConfiguration,
    ) -> None:
        diagnostics: list[ChunkingDiagnostic] = []

        if not isinstance(configuration, ChunkingConfiguration):
            message = (
                "La configuration de chunking est absente ou n'est pas un "
                "ChunkingConfiguration."
            )
            raise InvalidChunkingConfigurationError(
                message,
                diagnostics=(configuration_diagnostic(message),),
            )
        max_characters = configuration.max_characters
        if type(max_characters) is not int or max_characters <= 0:
            message = (
                "max_characters doit être un entier strictement positif "
                "(booléens et autres types refusés)."
            )
            raise InvalidChunkingConfigurationError(
                message,
                diagnostics=(configuration_diagnostic(message),),
            )

        if not isinstance(document, DocumentRepresentation):
            message = "L'entrée doit être un DocumentRepresentation."
            raise InvalidChunkingInputError(
                message,
                diagnostics=(_diagnostic("INPUT_INVALID_TYPE", message),),
            )

        text = document.text
        if not isinstance(text, str):
            diagnostics.append(
                _diagnostic("INPUT_INVALID_TYPE", "Le texte du document doit être une chaîne.")
            )
            raise InvalidChunkingInputError(
                "Le texte du document doit être une chaîne.",
                diagnostics=sort_diagnostics(tuple(diagnostics)),
            )

        if not text.strip():
            diagnostics.append(
                _diagnostic(
                    "INPUT_EMPTY_TEXT",
                    "Le document ne contient aucun texte exploitable non blanc.",
                )
            )

        if document.source_length is not None:
            source_length = document.source_length
            if type(source_length) is not int or source_length < 0:
                diagnostics.append(
                    _diagnostic(
                        "SOURCE_LENGTH_INVALID",
                        "source_length doit être un entier non booléen non négatif.",
                    )
                )

        self._validate_utf8(document, diagnostics)
        self._validate_metadata(document, diagnostics)
        self._validate_elements(document, diagnostics)

        if diagnostics:
            raise InvalidChunkingInputError(
                "L'entrée documentaire ne respecte pas le contrat de chunking.",
                diagnostics=sort_diagnostics(tuple(diagnostics)),
            )

    @staticmethod
    def _validate_utf8(
        document: DocumentRepresentation,
        diagnostics: list[ChunkingDiagnostic],
    ) -> None:
        values: list[tuple[str, str | None]] = [
            ("text", document.text),
            ("document_id", document.document_id),
            ("source_format", document.source_format),
        ]
        for element in document.elements:
            values.append((f"element:{element.element_id}:content", element.content))
        for resource in document.resources:
            values.append((f"resource:{resource.identifier}:identifier", resource.identifier))
            values.append((f"resource:{resource.identifier}:source", resource.source))
        for label, value in values:
            if not isinstance(value, str):
                continue
            try:
                value.encode("utf-8", errors="strict")
            except UnicodeEncodeError:
                diagnostics.append(
                    _diagnostic(
                        "INPUT_UTF8_ENCODING_INVALID",
                        f"La chaîne {label} n'est pas encodable strictement en UTF-8.",
                    )
                )

    @staticmethod
    def _validate_metadata(
        document: DocumentRepresentation,
        diagnostics: list[ChunkingDiagnostic],
    ) -> None:
        provenances = [document.provenance]
        provenances.extend(element.provenance for element in document.elements)
        for provenance in provenances:
            for key, value in provenance.metadata:
                for item in _iter_metadata_values(value):
                    if isinstance(item, float) and not math.isfinite(item):
                        diagnostics.append(
                            _diagnostic(
                                "INPUT_NONFINITE_METADATA_VALUE",
                                "Une métadonnée contient une valeur flottante non finie.",
                            )
                        )
                        break

    @staticmethod
    def _validate_elements(
        document: DocumentRepresentation,
        diagnostics: list[ChunkingDiagnostic],
    ) -> None:
        text = document.text
        text_length = len(text)
        declared_resources = {
            resource.identifier for resource in document.resources
        }
        seen_ids: set[str] = set()

        for element in document.elements:
            if not isinstance(element.element_id, str):
                diagnostics.append(
                    _diagnostic(
                        "INPUT_INVALID_TYPE",
                        "L'identifiant de chaque élément documentaire doit être une chaîne.",
                    )
                )
                continue

            if element.element_id in seen_ids:
                diagnostics.append(
                    _diagnostic(
                        "DUPLICATE_ELEMENT_ID",
                        "Un identifiant d'élément documentaire est répété.",
                        element_id=element.element_id,
                    )
                )
            seen_ids.add(element.element_id)

            start = element.start
            end = element.end
            source_start = element.source_start
            source_end = element.source_end
            offsets_valid = True

            if (start is None) != (end is None):
                diagnostics.append(
                    _diagnostic(
                        "INVALID_ELEMENT_OFFSETS",
                        "Les bornes d'un élément doivent être fournies ensemble.",
                        element_id=element.element_id,
                    )
                )
                offsets_valid = False
            elif start is not None:
                # `type(...) is int` refuse les booléens, les flottants, les
                # chaînes et tout objet non conforme (contrat 2.4, 11.4).
                if type(start) is not int or type(end) is not int:
                    diagnostics.append(
                        _diagnostic(
                            "INVALID_ELEMENT_OFFSETS",
                            "Les bornes d'un élément doivent être des entiers stricts.",
                            element_id=element.element_id,
                        )
                    )
                    offsets_valid = False
                elif start < 0 or end < start or end > text_length:
                    diagnostics.append(
                        _diagnostic(
                            "INVALID_ELEMENT_OFFSETS",
                            "Les bornes d'un élément sont hors des limites du texte normalisé.",
                            element_id=element.element_id,
                            start=start,
                            end=end,
                        )
                    )
                    offsets_valid = False

            # Les positions source ne sont ni converties ni comparées à
            # `len(text)` : leur unité dépend de l'extracteur (contrat 2.5).
            if (source_start is None) != (source_end is None):
                diagnostics.append(
                    _diagnostic(
                        "INVALID_ELEMENT_OFFSETS",
                        "Les bornes source d'un élément doivent être fournies ensemble.",
                        element_id=element.element_id,
                    )
                )
                offsets_valid = False
            elif source_start is not None:
                if (
                    type(source_start) is not int
                    or type(source_end) is not int
                    or source_start < 0
                    or source_end < source_start
                ):
                    diagnostics.append(
                        _diagnostic(
                            "INVALID_ELEMENT_OFFSETS",
                            "Les bornes source d'un élément doivent être des entiers "
                            "non booléens non négatifs cohérents.",
                            element_id=element.element_id,
                        )
                    )
                    offsets_valid = False

            if not offsets_valid:
                continue
            if start is None or end is None:
                continue

            if element.element_type in _STRUCTURAL_CONTAINERS:
                # Les conteneurs LIST et TABLE délimitent un périmètre
                # structurel : leur contenu n'est pas comparé à la tranche.
                continue

            if element.content != text[start:end]:
                diagnostics.append(
                    _diagnostic(
                        "ELEMENT_CONTENT_OFFSET_MISMATCH",
                        "Le contenu d'un élément ne correspond pas à sa plage.",
                        element_id=element.element_id,
                        start=start,
                        end=end,
                    )
                )

        for element in document.elements:
            if element.resource is None:
                continue
            if element.resource.identifier not in declared_resources:
                diagnostics.append(
                    _diagnostic(
                        "UNDECLARED_RESOURCE_REFERENCE",
                        "Un élément référence une ressource non déclarée.",
                        element_id=element.element_id,
                    )
                )


__all__ = ["InputValidator"]
