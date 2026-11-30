import re
import unicodedata
from dataclasses import dataclass

from app.modules.preparation.document_analyzer import (
    DocumentAnalyzer,
    DocumentDiagnostic,
)
from app.modules.preparation.document_model import (
    ArtifactClassification,
    DocumentElementType,
    DocumentRepresentation,
    TransformationRecord,
    annotate_transformation,
    create_transformation_record,
    update_document_after_transformation,
)


_NONBREAKING_SPACES = frozenset({"\u00a0", "\u2007", "\u202f"})
_ZERO_WIDTH_CHARACTERS = frozenset({"\u200b", "\u2060"})


@dataclass(frozen=True)
class NormalizationResult:
    document: DocumentRepresentation
    transformations: tuple[TransformationRecord, ...]

    @property
    def text(self) -> str:
        return self.document.text


class TextNormalizer:
    VERSION = "2.0.0"

    @staticmethod
    def _diagnostic_present(
        diagnostics: tuple[DocumentDiagnostic, ...] | None,
        code: str,
    ) -> bool:
        return diagnostics is None or any(
            diagnostic.code == code for diagnostic in diagnostics
        )

    def normalize(
        self,
        content: str | DocumentRepresentation,
        *,
        diagnostics: tuple[DocumentDiagnostic, ...] | None = None,
    ) -> NormalizationResult:
        if isinstance(content, str):
            document = DocumentAnalyzer().analyze(content).document
        elif isinstance(content, DocumentRepresentation):
            document = content
        else:
            raise TypeError(
                "La normalisation attend du texte ou une représentation."
            )

        transformations = []
        text = document.text

        normalized = unicodedata.normalize("NFC", text)
        document, record = self._apply(
            document,
            normalized,
            rule_id="unicode.normalize_nfc",
            reason="Canonical Unicode composition sans changement sémantique.",
        )
        if record:
            transformations.append(record)

        text = document.text
        if self._diagnostic_present(diagnostics, "nonstandard_line_ending"):
            normalized = re.sub(r"\r\n?", "\n", text)
            document, record = self._apply(
                document,
                normalized,
                rule_id="line_endings.normalize_to_lf",
                reason=(
                    "Conversion contrôlée des fins de ligne CR/CRLF en LF, "
                    "justifiée par les diagnostics de l'analyse après "
                    "nettoyage."
                ),
            )
            if record:
                transformations.append(record)

        text = document.text
        has_certain_zero_width = diagnostics is not None and any(
            diagnostic.code == "zero_width_character"
            and diagnostic.certainty == "certain"
            for diagnostic in diagnostics
        )
        if has_certain_zero_width and any(
            character in _ZERO_WIDTH_CHARACTERS for character in text
        ):
            normalized = "".join(
                character
                for character in text
                if character not in _ZERO_WIDTH_CHARACTERS
            )
            document, record = self._apply(
                document,
                normalized,
                rule_id="unicode.remove_zero_width_characters",
                reason=(
                    "Retrait des caractères de formatage invisibles "
                    "localisés et confirmés par les diagnostics."
                ),
            )
            if record:
                transformations.append(record)

        text = document.text
        if self._diagnostic_present(diagnostics, "unicode_space_separator"):
            normalized = "".join(
                " "
                if unicodedata.category(character) == "Zs"
                and character not in _NONBREAKING_SPACES
                else character
                for character in text
            )
            document, record = self._apply(
                document,
                normalized,
                rule_id="whitespace.normalize_unicode_space_separators",
                reason=(
                    "Harmonisation des séparateurs Unicode localisés; les "
                    "espaces insécables et tabulations structurelles sont "
                    "conservés."
                ),
            )
            if record:
                transformations.append(record)

        text = document.text
        if self._diagnostic_present(diagnostics, "trailing_whitespace"):
            without_safe_trailing_spaces = self._remove_safe_trailing_spaces(
                text,
                document,
            )
            document, record = self._apply(
                document,
                without_safe_trailing_spaces,
                rule_id="whitespace.remove_safe_trailing_spaces",
                reason=(
                    "Retrait d'espaces ASCII finaux uniques hors structure "
                    "de tableau, confirmés par les diagnostics; les doubles "
                    "espaces Markdown sont conservés."
                ),
            )
            if record:
                transformations.append(record)

        return NormalizationResult(
            document=document,
            transformations=tuple(transformations),
        )

    def _apply(
        self,
        document: DocumentRepresentation,
        after: str,
        *,
        rule_id: str,
        reason: str,
    ) -> tuple[DocumentRepresentation, TransformationRecord | None]:
        transformation = create_transformation_record(
            before=document.text,
            after=after,
            stage="text_normalizer",
            rule_id=rule_id,
            document_format=document.source_format or "unknown",
            version=self.VERSION,
            reason=reason,
            classification=ArtifactClassification.NORMAL_CONTENT,
            confidence=1.0,
        )
        if transformation is None:
            return document, None
        transformation = annotate_transformation(document, transformation)
        return (
            update_document_after_transformation(
                document,
                transformation,
                after,
            ),
            transformation,
        )

    @staticmethod
    def _remove_safe_trailing_spaces(
        text: str,
        document: DocumentRepresentation,
    ) -> str:
        chunks = []
        offset = 0
        for line in text.splitlines(keepends=True):
            body = line.rstrip("\r\n\f")
            ending = line[len(body) :]
            trailing = len(body) - len(body.rstrip(" "))
            start = offset
            end = offset + len(body)
            table_line = any(
                element.element_type
                in {
                    DocumentElementType.TABLE,
                    DocumentElementType.ROW,
                    DocumentElementType.CELL,
                }
                and element.start is not None
                and element.end is not None
                and element.start < end
                and element.end > start
                for element in document.elements
            )
            if trailing == 1 and not table_line:
                body = body[:-1]
            chunks.append(body + ending)
            offset += len(line)

        if not text:
            return text
        if not text.endswith(("\n", "\r", "\f")):
            return "".join(chunks)
        return "".join(chunks)
