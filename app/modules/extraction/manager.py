from pathlib import Path
from typing import Iterable

from app.modules.extraction.extractors import (
    DocumentExtractor,
    ExtractionError,
    ExtractionReadError,
    MalformedDocumentError,
    NoExtractableContentError,
    default_extractors,
)
from app.modules.preparation.document_model import DocumentRepresentation


class UnsupportedDocumentFormatError(ExtractionError):
    """No extractor is registered for the source extension."""


class ExtractionManager:
    """Selects an extractor by file extension and returns a shared document."""

    def __init__(
        self,
        extractors: Iterable[DocumentExtractor] | None = None,
    ) -> None:
        self._extractors: dict[str, DocumentExtractor] = {}
        for extractor in extractors if extractors is not None else default_extractors():
            self.register(extractor)

    def register(
        self,
        extractor: DocumentExtractor,
        *,
        replace: bool = False,
    ) -> None:
        if not extractor.extensions:
            raise ValueError("Un extracteur doit déclarer au moins une extension.")
        extensions = {
            extension.strip().lower().lstrip(".")
            for extension in extractor.extensions
        }
        if "" in extensions:
            raise ValueError("L'extension d'un extracteur ne peut pas être vide.")
        for extension in extractor.extensions:
            key = extension.strip().lower().lstrip(".")
            if key in self._extractors and not replace:
                raise ValueError(f"Un extracteur est déjà enregistré pour .{key}.")
        for key in extensions:
            self._extractors[key] = extractor

    @property
    def supported_extensions(self) -> frozenset[str]:
        return frozenset(self._extractors)

    def extract(self, source: str | Path) -> DocumentRepresentation:
        path = Path(source)
        extension = path.suffix.lower().lstrip(".")
        extractor = self._extractors.get(extension)
        if extractor is None:
            raise UnsupportedDocumentFormatError(
                f"Aucun extracteur n'est enregistré pour .{extension or '(sans extension)'}."
            )
        if not path.is_file():
            raise ExtractionReadError(
                f"Le fichier source {path.name!r} est introuvable."
            )
        document = extractor.extract(path)
        if not isinstance(document, DocumentRepresentation):
            raise TypeError("L'extracteur doit retourner un DocumentRepresentation.")
        if not document.text.strip():
            raise NoExtractableContentError(
                f"Aucun contenu textuel extractible dans {path.name!r}."
            )
        if document.source_format != extension:
            raise MalformedDocumentError(
                "L'extracteur a retourné un format source incohérent."
            )
        return document


__all__ = [
    "DocumentExtractionError",
    "ExtractionManager",
    "MalformedDocumentError",
    "NoExtractableContentError",
    "UnsupportedDocumentFormatError",
]
DocumentExtractionError = ExtractionError
