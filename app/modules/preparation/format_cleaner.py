import inspect
import unicodedata
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Protocol

from app.modules.preparation.document_analyzer import (
    DocumentAnalyzer,
    DocumentDiagnostic,
)
from app.modules.preparation.document_model import (
    ArtifactClassification,
    ArtifactFinding,
    DocumentElement,
    DocumentRepresentation,
    RecognitionType,
    TransformationRecord,
    annotate_transformation,
    create_transformation_record,
    source_span_for_range,
    update_document_after_transformation,
)


class UnsupportedDocumentFormatError(ValueError):
    """Aucun nettoyeur n'est enregistré pour le format demandé."""


@dataclass(frozen=True)
class CleanResult:
    document: DocumentRepresentation
    transformations: tuple[TransformationRecord, ...]
    artifacts: tuple[ArtifactFinding, ...]

    @property
    def text(self) -> str:
        return self.document.text


class FormatCleaningStrategy(Protocol):
    VERSION: str

    def clean(
        self,
        document: DocumentRepresentation,
        document_format: str,
        diagnostics: tuple[DocumentDiagnostic, ...] | None = None,
    ) -> CleanResult: ...


def _diagnostic_spans(
    diagnostics: tuple[DocumentDiagnostic, ...] | None,
    codes: set[str],
    *,
    certain: bool = False,
) -> set[tuple[int, int]]:
    if diagnostics is None:
        return set()
    return {
        (diagnostic.start, diagnostic.end)
        for diagnostic in diagnostics
        if diagnostic.code in codes
        and diagnostic.start is not None
        and diagnostic.end is not None
        and (not certain or diagnostic.certainty == "certain")
    }


def _has_diagnostic(
    diagnostics: tuple[DocumentDiagnostic, ...] | None,
    code: str,
) -> bool:
    return diagnostics is None or any(
        diagnostic.code == code for diagnostic in diagnostics
    )


def _apply_change(
    document: DocumentRepresentation,
    after: str,
    *,
    document_format: str,
    rule_id: str,
    strategy_version: str,
    reason: str,
    classification: ArtifactClassification | None = None,
    confidence: float = 1.0,
) -> tuple[DocumentRepresentation, TransformationRecord | None]:
    transformation = create_transformation_record(
        before=document.text,
        after=after,
        stage="format_cleaner",
        rule_id=rule_id,
        document_format=document_format,
        version=strategy_version,
        reason=reason,
        classification=classification,
        confidence=confidence,
    )
    if transformation is None:
        return document, None

    transformation = annotate_transformation(document, transformation)
    updated = update_document_after_transformation(
        document,
        transformation,
        after,
    )
    return updated, transformation


def _soft_hyphen_findings(
    document: DocumentRepresentation,
    document_format: str,
) -> tuple[ArtifactFinding, ...]:
    findings = []
    text = document.text
    for index, character in enumerate(text):
        if character != "\u00ad":
            continue
        confirmed = (
            index > 0
            and index + 1 < len(text)
            and text[index - 1].isalpha()
            and text[index + 1].isalpha()
        )
        source_start, source_end, element_id = source_span_for_range(
            document,
            index,
            index + 1,
        )
        findings.append(
            ArtifactFinding(
                classification=(
                    ArtifactClassification.CONFIRMED_ARTIFACT
                    if confirmed
                    else ArtifactClassification.SUSPECTED_ARTIFACT
                ),
                rule_id=f"{document_format}.soft_hyphen",
                reason=(
                    "Le trait conditionnel est entouré de lettres."
                    if confirmed
                    else "Le contexte ne permet pas de confirmer un artefact."
                ),
                format=document_format,
                confidence=0.93 if confirmed else 0.4,
                content=character,
                start=index,
                end=index + 1,
                source_start=source_start,
                source_end=source_end,
                element_id=element_id,
            )
        )
    return tuple(findings)


def _remove_confirmed_soft_hyphens(
    document: DocumentRepresentation,
    document_format: str,
    strategy_version: str,
    diagnostics: tuple[DocumentDiagnostic, ...] | None = None,
) -> tuple[
    DocumentRepresentation,
    tuple[TransformationRecord, ...],
    tuple[ArtifactFinding, ...],
]:
    findings = _soft_hyphen_findings(document, document_format)
    authorized = _diagnostic_spans(
        diagnostics,
        {"soft_hyphen_character"},
        certain=True,
    )
    confirmed = [
        finding
        for finding in findings
        if finding.classification == ArtifactClassification.CONFIRMED_ARTIFACT
        and finding.start is not None
        and finding.end is not None
        and (diagnostics is None or (finding.start, finding.end) in authorized)
    ]
    if not confirmed:
        return document, (), findings

    text = document.text
    for finding in sorted(
        confirmed,
        key=lambda item: item.start or 0,
        reverse=True,
    ):
        text = text[: finding.start] + text[finding.end :]
    document, record = _apply_change(
        document,
        text,
        document_format=document_format,
        rule_id=f"{document_format}.remove_contextual_soft_hyphen",
        strategy_version=strategy_version,
        reason=(
            "Retrait réversible d'un trait conditionnel entouré de lettres."
        ),
        classification=ArtifactClassification.CONFIRMED_ARTIFACT,
        confidence=min(item.confidence for item in confirmed),
    )
    return document, ((record,) if record else ()), findings


def _repeated_line_occurrences(text: str) -> dict[str, list[tuple[int, int]]]:
    occurrences: dict[str, list[tuple[int, int]]] = defaultdict(list)
    offset = 0
    for line in text.splitlines(keepends=True):
        content = line.rstrip("\r\n\f")
        key = " ".join(content.split()).casefold()
        if key:
            occurrences[key].append((offset, offset + len(content)))
        offset += len(line)
    return {
        key: spans for key, spans in occurrences.items() if len(spans) > 1
    }


class _TextStrategy:
    VERSION = "2.0.0"

    def clean(
        self,
        document: DocumentRepresentation,
        document_format: str,
        diagnostics: tuple[DocumentDiagnostic, ...] | None = None,
    ) -> CleanResult:
        text = document.text
        artifacts: list[ArtifactFinding] = []
        transformations = []

        # Correction ciblée des contrôles confirmés par le diagnostic.
        if diagnostics is not None:
            control_spans = _diagnostic_spans(
                diagnostics,
                {"control_character"},
                certain=True,
            )
            removable_indices = {
                start
                for start, end in control_spans
                if end == start + 1
                and 0 <= start < len(text)
                and unicodedata.category(text[start]) == "Cc"
                and text[start] not in "\n\r\t\f"
            }
            if removable_indices:
                for index in sorted(removable_indices):
                    source_start, source_end, element_id = source_span_for_range(
                        document,
                        index,
                        index + 1,
                    )
                    artifacts.append(
                        ArtifactFinding(
                            classification=ArtifactClassification.CONFIRMED_ARTIFACT,
                            rule_id="txt.remove_confirmed_control_characters",
                            reason=(
                                "Caractère de contrôle confirmé par le "
                                "diagnostic et sans rôle structurel déclaré."
                            ),
                            format=document_format,
                            confidence=1.0,
                            content=text[index],
                            start=index,
                            end=index + 1,
                            source_start=source_start,
                            source_end=source_end,
                            element_id=element_id,
                        )
                    )
                after = "".join(
                    character
                    for index, character in enumerate(text)
                    if index not in removable_indices
                )
                document, record = _apply_change(
                    document,
                    after,
                    document_format=document_format,
                    rule_id="txt.remove_confirmed_control_characters",
                    strategy_version=self.VERSION,
                    reason=(
                        "Retrait des seuls contrôles localisés par les "
                        "diagnostics de l'analyse initiale."
                    ),
                    classification=ArtifactClassification.CONFIRMED_ARTIFACT,
                )
                if record:
                    transformations.append(record)
                text = document.text

        if text.startswith("\ufeff") and _has_diagnostic(
            diagnostics,
            "leading_bom",
        ):
            source_start, source_end, _ = source_span_for_range(
                document,
                0,
                1,
            )
            artifacts.append(
                ArtifactFinding(
                    classification=ArtifactClassification.CONFIRMED_ARTIFACT,
                    rule_id="txt.strip_leading_utf8_bom",
                    reason="Un BOM UTF-8 initial est une signature d'encodage.",
                    format=document_format,
                    confidence=1.0,
                    content="\ufeff",
                    start=0,
                    end=1,
                    source_start=source_start,
                    source_end=source_end,
                )
            )
            document, record = _apply_change(
                document,
                text[1:],
                document_format=document_format,
                rule_id="txt.strip_leading_utf8_bom",
                strategy_version=self.VERSION,
                reason="Signature BOM initiale confirmée.",
                classification=ArtifactClassification.CONFIRMED_ARTIFACT,
            )
            if record:
                transformations.append(record)

        for index, character in enumerate(document.text):
            if character == "\ufeff":
                source_start, source_end, element_id = source_span_for_range(
                    document,
                    index,
                    index + 1,
                )
                artifacts.append(
                    ArtifactFinding(
                        classification=ArtifactClassification.SUSPECTED_ARTIFACT,
                        rule_id="txt.interior_bom",
                        reason=(
                            "Un BOM intérieur peut être un caractère de texte; "
                            "il est conservé sans preuve d'artefact."
                        ),
                        format=document_format,
                        confidence=0.35,
                        content=character,
                        start=index,
                        end=index + 1,
                        source_start=source_start,
                        source_end=source_end,
                        element_id=element_id,
                    )
                )
            elif character == "\u00ad":
                source_start, source_end, element_id = source_span_for_range(
                    document,
                    index,
                    index + 1,
                )
                artifacts.append(
                    ArtifactFinding(
                        classification=ArtifactClassification.SUSPECTED_ARTIFACT,
                        rule_id="txt.soft_hyphen",
                        reason=(
                            "Le texte brut ne permet pas de confirmer que le "
                            "trait conditionnel est un artefact."
                        ),
                        format=document_format,
                        confidence=0.4,
                        content=character,
                        start=index,
                        end=index + 1,
                        source_start=source_start,
                        source_end=source_end,
                        element_id=element_id,
                    )
                )

        for key, spans in _repeated_line_occurrences(document.text).items():
            for start, end in spans:
                source_start, source_end, element_id = source_span_for_range(
                    document,
                    start,
                    end,
                )
                artifacts.append(
                    ArtifactFinding(
                        classification=ArtifactClassification.NORMAL_CONTENT,
                        rule_id="txt.repeated_line",
                        reason=(
                            "La répétition seule ne démontre pas qu'une ligne "
                            "est un artefact."
                        ),
                        format=document_format,
                        confidence=0.99,
                        content=document.text[start:end],
                        start=start,
                        end=end,
                        source_start=source_start,
                        source_end=source_end,
                        element_id=element_id,
                    )
                )

        return CleanResult(
            document=document,
            transformations=tuple(transformations),
            artifacts=tuple(artifacts),
        )


class _PdfStrategy:
    VERSION = "2.0.0"

    @staticmethod
    def _line_candidates(text: str):
        page_offset = 0
        for page_number, page in enumerate(text.split("\f"), start=1):
            lines = []
            offset = 0
            for line in page.splitlines(keepends=True):
                content = line.rstrip("\r\n")
                if content.strip():
                    lines.append(
                        (
                            " ".join(content.split()).casefold(),
                            content,
                            page_offset + offset,
                            page_offset + offset + len(content),
                        )
                    )
                offset += len(line)
            yield page_number, lines, page_offset
            page_offset += len(page) + 1

    def _edge_occurrences(self, text: str):
        by_key: dict[str, list[tuple[int, int, int, str]]] = defaultdict(list)
        body_keys = set()
        for page_number, lines, _ in self._line_candidates(text):
            edge_indices = set()
            if lines:
                edge_indices.update((0, len(lines) - 1))
            for index, (key, content, start, end) in enumerate(lines):
                if index in edge_indices:
                    by_key[key].append((page_number, start, end, content))
                else:
                    body_keys.add(key)
        return by_key, body_keys

    @staticmethod
    def _metadata_confirmed_elements(
        document: DocumentRepresentation,
        key: str,
        pages: set[int],
    ) -> tuple[DocumentElement, ...]:
        candidates = []
        for element in document.elements:
            role = element.provenance.value("artifact_role")
            page_number = element.provenance.value("page_number")
            if (
                role not in {"header", "footer"}
                or element.provenance.provider is None
                or element.recognition != RecognitionType.EXPLICIT
                or not isinstance(page_number, int)
                or element.start is None
                or element.end is None
                or page_number not in pages
            ):
                continue
            text = document.text[element.start : element.end]
            if " ".join(text.split()).casefold() == key:
                candidates.append(element)
        return tuple(candidates)

    @staticmethod
    def _explicit_metadata_groups(
        document: DocumentRepresentation,
    ) -> dict[str, tuple[DocumentElement, ...]]:
        groups: dict[str, list[DocumentElement]] = defaultdict(list)
        for element in document.elements:
            role = element.provenance.value("artifact_role")
            page_number = element.provenance.value("page_number")
            if (
                role not in {"header", "footer"}
                or element.provenance.provider is None
                or element.recognition != RecognitionType.EXPLICIT
                or not isinstance(page_number, int)
                or element.start is None
                or element.end is None
            ):
                continue
            content = document.text[element.start : element.end]
            key = " ".join(content.split()).casefold()
            if key:
                groups[key].append(element)
        return {
            key: tuple(elements)
            for key, elements in groups.items()
            if len(
                {
                    element.provenance.value("page_number")
                    for element in elements
                }
            )
            >= 2
        }

    def clean(
        self,
        document: DocumentRepresentation,
        document_format: str,
        diagnostics: tuple[DocumentDiagnostic, ...] | None = None,
    ) -> CleanResult:
        document, soft_transformations, soft_findings = (
            _remove_confirmed_soft_hyphens(
                document,
                document_format,
                self.VERSION,
                diagnostics,
            )
        )
        artifacts: list[ArtifactFinding] = list(soft_findings)
        transformations = list(soft_transformations)
        repeated_edges, body_keys = self._edge_occurrences(document.text)
        repeated_all = _repeated_line_occurrences(document.text)
        metadata_keys = set(self._explicit_metadata_groups(document))
        confirmed_spans = []
        metadata_confirmed_keys = set()

        for key, occurrences in repeated_edges.items():
            pages = {page for page, _, _, _ in occurrences}
            if len(pages) < 2:
                continue
            if key in body_keys:
                classification = ArtifactClassification.NORMAL_CONTENT
                reason = "La même ligne apparaît également dans le corps."
                confidence = 1.0
            else:
                metadata_elements = self._metadata_confirmed_elements(
                    document,
                    key,
                    pages,
                )
                confirmed_pages = {
                    element.provenance.value("page_number")
                    for element in metadata_elements
                }
                if len(confirmed_pages) >= 2:
                    classification = ArtifactClassification.CONFIRMED_ARTIFACT
                    reason = (
                        "Rôle d'en-tête/pied et numéro de page explicites, "
                        "répétés sur plusieurs pages."
                    )
                    confidence = 1.0
                    metadata_confirmed_keys.add(key)
                    confirmed_spans.extend(
                        (element.start, element.end, element)
                        for element in metadata_elements
                    )
                else:
                    classification = ArtifactClassification.SUSPECTED_ARTIFACT
                    reason = (
                        "Ligne répétée en bord de page sans provenance "
                        "de position suffisante."
                    )
                    confidence = 0.55

            for page, start, end, content in occurrences:
                source_start, source_end, source_element_id = (
                    source_span_for_range(document, start, end)
                )
                matching_element = next(
                    (
                        element
                        for element in document.elements
                        if element.start == start
                        and element.end == end
                    ),
                    None,
                )
                artifacts.append(
                    ArtifactFinding(
                        classification=classification,
                        rule_id="pdf.repeated_page_edge_line",
                        reason=reason,
                        format=document_format,
                        confidence=confidence,
                        content=content,
                        start=start,
                        end=end,
                        source_start=source_start,
                        source_end=source_end,
                        element_id=(
                            matching_element.element_id
                            if matching_element
                            else source_element_id
                        ),
                    )
                )

        for key, metadata_elements in self._explicit_metadata_groups(
            document
        ).items():
            if key in metadata_confirmed_keys:
                continue
            candidate_spans = {
                (element.start, element.end)
                for element in metadata_elements
            }
            body_occurrence = any(
                candidate_key == key
                and (start, end) not in candidate_spans
                for _, page_lines, _ in self._line_candidates(document.text)
                for candidate_key, _, start, end in page_lines
            )
            classification = (
                ArtifactClassification.NORMAL_CONTENT
                if body_occurrence
                else ArtifactClassification.CONFIRMED_ARTIFACT
            )
            reason = (
                "La ligne marquée comme en-tête/pied apparaît aussi dans "
                "le corps; elle est conservée."
                if body_occurrence
                else (
                    "Provenance explicite d'en-tête/pied et pages distinctes."
                )
            )
            for element in metadata_elements:
                artifacts.append(
                    ArtifactFinding(
                        classification=classification,
                        rule_id="pdf.explicit_layout_element",
                        reason=reason,
                        format=document_format,
                        confidence=1.0,
                        content=document.text[element.start : element.end],
                        start=element.start,
                        end=element.end,
                        source_start=element.source_start,
                        source_end=element.source_end,
                        element_id=element.element_id,
                    )
                )
            if classification == ArtifactClassification.CONFIRMED_ARTIFACT:
                confirmed_spans.extend(
                    (element.start, element.end, element)
                    for element in metadata_elements
                )

        repeated_edge_keys = {
            key
            for key, occurrences in repeated_edges.items()
            if len({page for page, _, _, _ in occurrences}) >= 2
        }

        for key, spans in repeated_all.items():
            if key in repeated_edge_keys or key in metadata_keys:
                continue

            for start, end in spans:
                source_start, source_end, element_id = source_span_for_range(
                    document,
                    start,
                    end,
                )
                artifacts.append(
                    ArtifactFinding(
                        classification=ArtifactClassification.NORMAL_CONTENT,
                        rule_id="pdf.repeated_body_line",
                        reason=(
                            "La répétition dans le texte extrait ne prouve "
                            "pas une anomalie de mise en page."
                        ),
                        format=document_format,
                        confidence=0.99,
                        content=document.text[start:end],
                        start=start,
                        end=end,
                        source_start=source_start,
                        source_end=source_end,
                        element_id=element_id,
                    )
                )

        if confirmed_spans:
            conflicting_element_ids = set()

            # Détecter les plages identiques ou chevauchantes.
            for index, (start, end, element) in enumerate(confirmed_spans):
                for other_start, other_end, other_element in confirmed_spans[
                    index + 1 :
                ]:
                    if start < other_end and other_start < end:
                        conflicting_element_ids.add(element.element_id)
                        conflicting_element_ids.add(other_element.element_id)

            # Signaler les éléments conservés à cause du conflit.
            if conflicting_element_ids:
                artifacts = [
                    replace(
                        finding,
                        reason=(
                            finding.reason
                            + " Élément conservé : conflit entre les "
                            "plages de positions confirmées."
                        ),
                    )
                    if (
                        finding.classification
                        == ArtifactClassification.CONFIRMED_ARTIFACT
                        and finding.element_id in conflicting_element_ids
                    )
                    else finding
                    for finding in artifacts
                ]

            # Supprimer uniquement les plages indépendantes.
            authorized_elements = {
                diagnostic.element_id
                for diagnostic in diagnostics or ()
                if diagnostic.code in {"repeated_line", "repeated_paragraph"}
                and diagnostic.certainty == "certain"
                and diagnostic.element_id is not None
            }
            removable_spans = [
                (start, end, element)
                for start, end, element in confirmed_spans
                if element.element_id not in conflicting_element_ids
                and (
                    diagnostics is None
                    or element.element_id in authorized_elements
                )
            ]

            if removable_spans:
                before = document.text
                after = before

                for start, end, _ in sorted(
                    removable_spans,
                    key=lambda item: item[0],
                    reverse=True,
                ):
                    after = after[:start] + after[end:]

                document, record = _apply_change(
                    document,
                    after,
                    document_format=document_format,
                    rule_id="pdf.remove_confirmed_layout_lines",
                    strategy_version=self.VERSION,
                    reason=(
                        "Suppression limitée aux éléments explicitement "
                        "identifiés comme en-tête ou pied de page."
                    ),
                    classification=ArtifactClassification.CONFIRMED_ARTIFACT,
                )
                if record:
                    transformations.append(record)

        return CleanResult(
            document=document,
            transformations=tuple(transformations),
            artifacts=tuple(artifacts),
        )


class _DocxStrategy:
    VERSION = "2.0.0"

    def clean(
        self,
        document: DocumentRepresentation,
        document_format: str,
        diagnostics: tuple[DocumentDiagnostic, ...] | None = None,
    ) -> CleanResult:
        document, soft_transformations, soft_findings = (
            _remove_confirmed_soft_hyphens(
                document,
                document_format,
                self.VERSION,
                diagnostics,
            )
        )
        artifacts = list(soft_findings)
        transformations = list(soft_transformations)
        text = document.text

        marker_replacements = {
            "\x07": "\t",
            "\x0b": "\n",
        }
        for index, character in enumerate(text):
            if character not in marker_replacements:
                continue
            source_start, source_end, element_id = source_span_for_range(
                document,
                index,
                index + 1,
            )
            artifacts.append(
                ArtifactFinding(
                    classification=ArtifactClassification.NORMAL_CONTENT,
                    rule_id="docx.structural_control_marker",
                    reason=(
                        "Marqueur de cellule ou de saut de ligne conservé "
                        "sous forme de séparateur."
                    ),
                    format=document_format,
                    confidence=1.0,
                    content=character,
                    start=index,
                    end=index + 1,
                    source_start=source_start,
                    source_end=source_end,
                    element_id=element_id,
                )
            )
        translated = (
            text.translate(str.maketrans(marker_replacements))
            if _has_diagnostic(diagnostics, "structural_control_marker")
            else text
        )
        if translated != text:
            document, record = _apply_change(
                document,
                translated,
                document_format=document_format,
                rule_id="docx.preserve_cell_and_line_break_markers",
                strategy_version=self.VERSION,
                reason=(
                    "Marqueurs DOCX structurels convertis en séparateurs "
                    "texte conservés."
                ),
                classification=ArtifactClassification.NORMAL_CONTENT,
            )
            if record:
                transformations.append(record)
            text = document.text

        removable_indices = {
            index
            for index, character in enumerate(text)
            if unicodedata.category(character) == "Cc"
            and character not in "\t\n\r\f"
        }
        if diagnostics is not None:
            confirmed_controls = _diagnostic_spans(
                diagnostics,
                {"control_character"},
                certain=True,
            )
            removable_indices &= {
                start for start, end in confirmed_controls if end == start + 1
            }
        if removable_indices:
            for index in sorted(removable_indices):
                character = text[index]
                source_start, source_end, element_id = source_span_for_range(
                    document,
                    index,
                    index + 1,
                )
                artifacts.append(ArtifactFinding(
                    classification=ArtifactClassification.CONFIRMED_ARTIFACT,
                    rule_id="docx.remove_invalid_xml_control",
                    reason=(
                        "Caractère de contrôle interdit dans le texte "
                        "XML DOCX, confirmé par le diagnostic localisé."
                    ),
                    format=document_format,
                    confidence=0.98,
                    content=character,
                    start=index,
                    end=index + 1,
                    source_start=source_start,
                    source_end=source_end,
                    element_id=element_id,
                ))
            after = "".join(
                character
                for index, character in enumerate(text)
                if index not in removable_indices
            )
            document, record = _apply_change(
                document,
                after,
                document_format=document_format,
                rule_id="docx.remove_invalid_xml_controls",
                strategy_version=self.VERSION,
                reason=(
                    "Retrait des seuls contrôles non structurels localisés "
                    "par les diagnostics et interdits par XML 1.0."
                ),
                classification=ArtifactClassification.CONFIRMED_ARTIFACT,
                confidence=0.98,
            )
            if record:
                transformations.append(record)
            text = document.text

        return CleanResult(
            document=document,
            transformations=tuple(transformations),
            artifacts=tuple(artifacts),
        )


class _PreserveStrategy:
    VERSION = "2.0.0"

    def clean(
        self,
        document: DocumentRepresentation,
        document_format: str,
        diagnostics: tuple[DocumentDiagnostic, ...] | None = None,
    ) -> CleanResult:
        return CleanResult(
            document=document,
            transformations=(),
            artifacts=(),
        )


class FormatCleaner:
    VERSION = "2.0.0"

    _FORMAT_ALIASES = {
        "application/pdf": "pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
            "docx",
        "text/plain": "txt",
        "text/csv": "csv",
        "application/json": "json",
        "text/markdown": "md",
        "text/html": "html",
        "application/xml": "xml",
        "text/xml": "xml",
        "application/rtf": "rtf",
        "application/vnd.oasis.opendocument.text": "odt",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    }

    def __init__(
        self,
        strategies: Mapping[str, FormatCleaningStrategy] | None = None,
    ):
        self._strategies: dict[str, FormatCleaningStrategy] = {
            "pdf": _PdfStrategy(),
            "docx": _DocxStrategy(),
            "txt": _TextStrategy(),
        }
        for document_format in (
            "csv",
            "json",
            "md",
            "html",
            "htm",
            "xml",
            "rtf",
            "odt",
            "xlsx",
        ):
            self._strategies[document_format] = _PreserveStrategy()
        if strategies:
            for document_format, strategy in strategies.items():
                self.register(document_format, strategy, replace=True)

    @classmethod
    def _format_key(cls, document_format: str) -> str:
        if not isinstance(document_format, str):
            raise TypeError("Le format du document doit être une chaîne.")
        value = document_format.strip().lower()
        return cls._FORMAT_ALIASES.get(value, value.lstrip("."))

    def register(
        self,
        document_format: str,
        strategy: FormatCleaningStrategy,
        *,
        replace: bool = False,
    ) -> None:
        key = self._format_key(document_format)
        if not key:
            raise ValueError("Le format du document ne peut pas être vide.")
        if key in self._strategies and not replace:
            raise ValueError(f"Une stratégie est déjà enregistrée pour {key}.")
        self._strategies[key] = strategy

    def clean(
        self,
        content: str | DocumentRepresentation,
        document_format: str,
        *,
        diagnostics: tuple[DocumentDiagnostic, ...] | None = None,
    ) -> CleanResult:
        key = self._format_key(document_format)
        if not isinstance(content, (str, DocumentRepresentation)):
            raise TypeError("Le contenu à nettoyer doit être du texte préparé.")
        document = (
            content
            if isinstance(content, DocumentRepresentation)
            else DocumentAnalyzer()
            .analyze(content, source_format=key)
            .document
        )
        if not isinstance(document.text, str):
            raise TypeError("Le contenu à nettoyer doit être une chaîne.")
        strategy = self._strategies.get(key)
        if strategy is None:
            raise UnsupportedDocumentFormatError(
                f"Aucun nettoyeur n'est enregistré pour le format {key!r}."
            )
        if diagnostics is None:
            return strategy.clean(document, key)
        parameters = tuple(
            inspect.signature(strategy.clean).parameters.values()
        )
        accepts_diagnostics = any(
            parameter.kind == parameter.VAR_POSITIONAL
            or parameter.name == "diagnostics"
            for parameter in parameters
        ) or (
            len(
                [
                    parameter
                    for parameter in parameters
                    if parameter.kind
                    in {
                        parameter.POSITIONAL_ONLY,
                        parameter.POSITIONAL_OR_KEYWORD,
                    }
                ]
            )
            >= 3
        )
        if not accepts_diagnostics:
            # Stratégie tierce au contrat antérieur : elle reste utilisable
            # mais ne consomme pas encore les diagnostics.
            return strategy.clean(document, key)
        return strategy.clean(document, key, diagnostics)


__all__ = [
    "ArtifactClassification",
    "ArtifactFinding",
    "CleanResult",
    "FormatCleaner",
    "TextEdit",
    "TransformationRecord",
    "UnsupportedDocumentFormatError",
]
