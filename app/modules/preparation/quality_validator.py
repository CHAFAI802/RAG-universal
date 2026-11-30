import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from app.modules.preparation.document_analyzer import (
    DiagnosticEvolution,
    DocumentDiagnostic,
    extract_sensitive_tokens,
)
from app.modules.preparation.document_model import (
    ArtifactClassification,
    ArtifactFinding,
    DocumentElementType,
    DocumentRepresentation,
    TransformationRecord,
    map_position,
    replay_transformation,
    update_document_after_transformation,
)


_NORMALIZER_SPACE_RULES = {
    "unicode.normalize_nfc",
    "line_endings.normalize_to_lf",
    "unicode.remove_zero_width_characters",
                "whitespace.normalize_unicode_space_separators",
            "whitespace.remove_safe_trailing_spaces",
            "unicode.normalize_nfc",
            "unicode.remove_zero_width_characters",
            "line_endings.normalize_to_lf",
        }
_NONBREAKING_SPACES = frozenset({"\u00a0", "\u2007", "\u202f"})
_ZERO_WIDTH_CHARACTERS = frozenset({"\u200b", "\u2060"})


@dataclass(frozen=True)
class QualityIssue:
    code: str
    severity: str
    message: str


@dataclass(frozen=True)
class QualityValidation:
    valid: bool
    issues: tuple[QualityIssue, ...]
    input_characters: int
    output_characters: int
    characters_lost: int
    characters_added: int
    loss_ratio: float
    unreadable_characters: int
    structures_preserved: bool
    transformations_verified: bool
    sensitive_values_preserved: bool
    structure_differences: tuple[str, ...]
    unresolved_diagnostics: tuple[str, ...] = ()
    resolved_diagnostics: int = 0
    persistent_diagnostics: int = 0
    introduced_diagnostics: int = 0


class QualityValidator:
    VERSION = "2.0.0"

    _ALLOWED_FORMAT_RULES = {
        "txt.strip_leading_utf8_bom",
        "txt.remove_confirmed_control_characters",
        "pdf.remove_confirmed_layout_lines",
        "pdf.remove_contextual_soft_hyphen",
        "docx.preserve_cell_and_line_break_markers",
        "docx.remove_invalid_xml_controls",
        "docx.remove_contextual_soft_hyphen",
    }

    def validate(
        self,
        *,
        original: DocumentRepresentation,
        prepared: DocumentRepresentation,
        transformations: tuple[TransformationRecord, ...],
        artifacts: tuple[ArtifactFinding, ...] = (),
        diagnostics: tuple[DocumentDiagnostic, ...] = (),
        evolution: DiagnosticEvolution | None = None,
    ) -> QualityValidation:
        issues: list[QualityIssue] = []
        input_characters = len(original.text)
        output_characters = len(prepared.text)
        characters_lost = sum(
            max(0, len(edit.before) - len(edit.after))
            for record in transformations
            for edit in record.edits
        )
        characters_added = sum(
            max(0, len(edit.after) - len(edit.before))
            for record in transformations
            for edit in record.edits
        )
        loss_ratio = (
            max(0, input_characters - output_characters) / input_characters
            if input_characters
            else 0.0
        )

        if not prepared.text.strip():
            issues.append(
                QualityIssue(
                    code="empty_content",
                    severity="error",
                    message="Le contenu préparé est vide.",
                )
            )

        unreadable = self._unreadable_count(prepared.text)
        if unreadable:
            issues.append(
                QualityIssue(
                    code="unreadable_characters",
                    severity="error",
                    message=(
                        f"{unreadable} caractère(s) de remplacement ou de "
                        "contrôle non structurel subsistent."
                    ),
                )
            )

        expected_document = original
        transformations_verified = True
        unauthorized_changes = []
        try:
            for transformation in transformations:
                before = expected_document.text
                after = replay_transformation(before, transformation)
                if not self._rule_is_authorized(
                    transformation,
                    before,
                    after,
                    expected_document,
                    artifacts,
                ):
                    unauthorized_changes.append(transformation.rule_id)
                expected_document = update_document_after_transformation(
                    expected_document,
                    transformation,
                    after,
                )
            if expected_document.text != prepared.text:
                transformations_verified = False
            if not self._same_structure(expected_document, prepared):
                transformations_verified = False
        except (TypeError, ValueError):
            transformations_verified = False

        if not transformations_verified:
            issues.append(
                QualityIssue(
                    code="transformation_replay_mismatch",
                    severity="error",
                    message=(
                        "La relecture exacte des opérations ne reproduit pas "
                        "le contenu et la structure préparés."
                    ),
                )
            )
        if unauthorized_changes:
            issues.append(
                QualityIssue(
                    code="unauthorized_transformation",
                    severity="error",
                    message=(
                        "Règle(s) non autorisée(s) ou non justifiée(s) : "
                        + ", ".join(sorted(set(unauthorized_changes)))
                        + "."
                    ),
                )
            )

        structure_differences = self._structure_differences(
            original,
            prepared,
        )
        structures_preserved = not structure_differences
        if structure_differences:
            issues.append(
                QualityIssue(
                    code="structure_mismatch",
                    severity="error",
                    message=(
                        "Les identités, relations, positions ou contenus des "
                        "éléments structurels ne correspondent pas."
                    ),
                )
            )

        sensitive_values_preserved = (
            extract_sensitive_tokens(original.text)
            == extract_sensitive_tokens(prepared.text)
        )
        if not sensitive_values_preserved:
            issues.append(
                QualityIssue(
                    code="sensitive_value_changed",
                    severity="error",
                    message=(
                        "Une valeur numérique, unité associée, date ou "
                        "identifiant diffère entre source et contenu préparé."
                    ),
                )
            )

        unresolved = tuple(
            diagnostic
            for diagnostic in diagnostics
            if diagnostic.severity == "error"
            and diagnostic.certainty == "certain"
        )
        unresolved_codes = tuple(
            sorted({diagnostic.code for diagnostic in unresolved})
        )
        if unresolved:
            issues.append(
                QualityIssue(
                    code="unresolved_diagnostic",
                    severity="error",
                    message=(
                        "Des erreurs certaines subsistent après préparation : "
                        + ", ".join(unresolved_codes)
                        + "."
                    ),
                )
            )

        resolved_count = 0
        persistent_count = 0
        introduced_count = 0
        if evolution is not None:
            resolved_count = len(evolution.resolved)
            persistent_count = len(evolution.persistent)
            introduced_count = len(evolution.introduced)
            introduced_errors = [
                diagnostic
                for diagnostic in evolution.introduced
                if diagnostic.severity == "error"
                and diagnostic.certainty == "certain"
            ]
            if introduced_errors:
                issues.append(
                    QualityIssue(
                        code="new_diagnostic_after_preparation",
                        severity="error",
                        message=(
                            "La préparation a introduit de nouvelles "
                            "erreurs certaines : "
                            + ", ".join(
                                sorted(
                                    {
                                        diagnostic.code
                                        for diagnostic in introduced_errors
                                    }
                                )
                            )
                            + "."
                        ),
                    )
                )

        if characters_lost:
            issues.append(
                QualityIssue(
                    code="content_loss",
                    severity="warning",
                    message=(
                        f"{characters_lost} caractère(s) retiré(s) par les "
                        "opérations déclarées; consulter la trace."
                    ),
                )
            )
        if characters_added:
            issues.append(
                QualityIssue(
                    code="content_added",
                    severity="warning",
                    message=(
                        f"{characters_added} caractère(s) ajouté(s) par les "
                        "opérations déclarées; consulter la trace."
                    ),
                )
            )
        if any(
            finding.classification
            == ArtifactClassification.SUSPECTED_ARTIFACT
            for finding in artifacts
        ):
            issues.append(
                QualityIssue(
                    code="suspected_artifacts_retained",
                    severity="warning",
                    message=(
                        "Des éléments suspects ont été conservés; vérifier "
                        "les résultats sans les traiter comme supprimés."
                    ),
                )
            )

        return QualityValidation(
            valid=not any(issue.severity == "error" for issue in issues),
            issues=tuple(issues),
            input_characters=input_characters,
            output_characters=output_characters,
            characters_lost=characters_lost,
            characters_added=characters_added,
            loss_ratio=loss_ratio,
            unreadable_characters=unreadable,
            structures_preserved=structures_preserved,
            transformations_verified=transformations_verified,
            sensitive_values_preserved=sensitive_values_preserved,
            structure_differences=tuple(structure_differences),
            unresolved_diagnostics=unresolved_codes,
            resolved_diagnostics=resolved_count,
            persistent_diagnostics=persistent_count,
            introduced_diagnostics=introduced_count,
        )

    def _rule_is_authorized(
        self,
        transformation: TransformationRecord,
        before: str,
        after: str,
        document: DocumentRepresentation,
        artifacts: tuple[ArtifactFinding, ...],
    ) -> bool:
        rule_id = transformation.rule_id
        if transformation.stage == "text_normalizer":
            if rule_id not in _NORMALIZER_SPACE_RULES:
                return False
            expected = self._expected_normalizer_output(
                rule_id,
                before,
                document,
            )
            return expected == after

        if (
            transformation.stage != "format_cleaner"
            or rule_id not in self._ALLOWED_FORMAT_RULES
        ):
            return False

        if rule_id == "txt.strip_leading_utf8_bom":
            return (
                before.startswith("\ufeff")
                and after == before[1:]
                and self._all_edits_confirmed(
                    transformation,
                    artifacts,
                )
            )
        if rule_id == "txt.remove_confirmed_control_characters":
            return (
                self._all_edits_confirmed(
                    transformation,
                    artifacts,
                )
                and all(
                    edit.after == ""
                    and edit.start is not None
                    and edit.end is not None
                    and edit.element_id is not None
                    and edit.start < edit.end
                    and unicodedata.category(before[edit.start : edit.end]) == "Cc"
                    and before[edit.start : edit.end] not in "\n\r\t\f"
                    for edit in transformation.edits
                )
            )
        if rule_id == "docx.preserve_cell_and_line_break_markers":
            return (
                before.translate(
                    str.maketrans({"\x07": "\t", "\x0b": "\n"})
                )
                == after
                and all(
                    edit.classification == ArtifactClassification.NORMAL_CONTENT
                    for edit in transformation.edits
                )
            )
        if rule_id == "docx.remove_invalid_xml_controls":
            translated = before.translate(
                str.maketrans({"\x07": "\t", "\x0b": "\n"})
            )
            return (
                self._all_edits_confirmed(
                    transformation,
                    artifacts,
                )
                and all(
                    edit.after == ""
                    and edit.start is not None
                    and edit.end is not None
                    and edit.element_id is not None
                    and edit.start < edit.end
                    and unicodedata.category(translated[edit.start : edit.end]) == "Cc"
                    and translated[edit.start : edit.end] not in "\t\n\r\f"
                    for edit in transformation.edits
                )
            )
        if rule_id in {
            "pdf.remove_contextual_soft_hyphen",
            "docx.remove_contextual_soft_hyphen",
        }:
            expected = "".join(
                character
                for index, character in enumerate(before)
                if not (
                    character == "\u00ad"
                    and index > 0
                    and index + 1 < len(before)
                    and before[index - 1].isalpha()
                    and before[index + 1].isalpha()
                )
            )
            return (
                expected == after
                and self._all_edits_confirmed(
                    transformation,
                    artifacts,
                )
            )
        if rule_id == "pdf.remove_confirmed_layout_lines":
            return (
                self._all_edits_confirmed(transformation, artifacts)
                and all(
                    edit.after == ""
                    and edit.classification
                    == ArtifactClassification.CONFIRMED_ARTIFACT
                    for edit in transformation.edits
                )
                and all(
                    edit.element_id is not None
                    for edit in transformation.edits
                )
            )
        return False

    @staticmethod
    def _expected_normalizer_output(
        rule_id: str,
        before: str,
        document: DocumentRepresentation,
    ) -> str:
        if rule_id == "unicode.normalize_nfc":
            return unicodedata.normalize("NFC", before)
        if rule_id == "line_endings.normalize_to_lf":
            return re.sub(r"\r\n?", "\n", before)
        if rule_id == "unicode.remove_zero_width_characters":
            return "".join(
                character
                for character in before
                if character not in _ZERO_WIDTH_CHARACTERS
            )
        if rule_id == "whitespace.normalize_unicode_space_separators":
            return "".join(
                " "
                if unicodedata.category(character) == "Zs"
                and character not in _NONBREAKING_SPACES
                else character
                for character in before
            )
        if rule_id == "whitespace.remove_safe_trailing_spaces":
            return QualityValidator._remove_safe_trailing_spaces(
                before,
                document,
            )
        return before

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
            in_table = any(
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
            if trailing == 1 and not in_table:
                body = body[:-1]
            chunks.append(body + ending)
            offset += len(line)
        return "".join(chunks)

    @staticmethod
    def _all_edits_confirmed(
        transformation: TransformationRecord,
        artifacts: tuple[ArtifactFinding, ...],
    ) -> bool:
        confirmed = [
            item
            for item in artifacts
            if item.classification == ArtifactClassification.CONFIRMED_ARTIFACT
        ]
        if not confirmed:
            return False
        for edit in transformation.edits:
            if edit.classification != ArtifactClassification.CONFIRMED_ARTIFACT:
                return False
            matching = [
                item
                for item in confirmed
                if item.content
                and item.content in edit.before
                and (
                    item.element_id is None
                    or edit.element_id == item.element_id
                    or (
                        item.start is not None
                        and item.end is not None
                        and edit.start <= item.start
                        and item.end <= edit.end
                    )
                )
            ]
            if not matching:
                return False
        return True

    @staticmethod
    def _same_structure(
        expected: DocumentRepresentation,
        actual: DocumentRepresentation,
    ) -> bool:
        return (
            expected.provenance == actual.provenance
            and expected.source_format == actual.source_format
            and expected.source_length == actual.source_length
            and QualityValidator._structure_signature(expected)
            == QualityValidator._structure_signature(actual)
        )

    @staticmethod
    def _structure_signature(
        document: DocumentRepresentation,
    ) -> tuple[tuple[object, ...], ...]:
        return tuple(
            (
                element.element_id,
                element.element_type,
                element.order,
                element.content,
                element.start,
                element.end,
                element.source_start,
                element.source_end,
                element.level,
                element.parent_id,
                element.child_ids,
                element.provenance,
                element.evidence,
                element.recognition,
                element.confidence,
                element.uncertain,
                element.fidelity,
            )
            for element in document.elements
        )

    @staticmethod
    def _structure_differences(
        original: DocumentRepresentation,
        prepared: DocumentRepresentation,
    ) -> list[str]:
        original_by_id = {element.element_id: element for element in original.elements}
        prepared_by_id = {element.element_id: element for element in prepared.elements}
        differences = []

        if original_by_id.keys() != prepared_by_id.keys():
            differences.append("element_identity")
        if tuple(element.element_id for element in original.elements) != tuple(
            element.element_id for element in prepared.elements
        ):
            differences.append("document_element_order")

        for element_id in original_by_id.keys() & prepared_by_id.keys():
            before = original_by_id[element_id]
            after = prepared_by_id[element_id]

            if before.fidelity != after.fidelity:
                differences.append(f"element_fidelity:{element_id}")

            if (
                before.element_type != after.element_type
                or before.order != after.order
                or before.level != after.level
                or before.parent_id != after.parent_id
                or before.child_ids != after.child_ids
                or before.source_start != after.source_start
                or before.source_end != after.source_end
                or before.provenance != after.provenance
                or before.evidence != after.evidence
                or before.recognition != after.recognition
                or before.confidence != after.confidence
                or before.uncertain != after.uncertain
            ):
                differences.append(f"element_relationship:{element_id}")
                continue
            if after.start is not None and after.end is not None:
                if after.end > len(prepared.text):
                    differences.append(f"element_bounds:{element_id}")
                elif (
                    after.element_type
                    not in {
                        DocumentElementType.LIST,
                        DocumentElementType.TABLE,
                    }
                    and after.content != prepared.text[after.start : after.end]
                ):
                    differences.append(f"element_content:{element_id}")
        return differences

    @staticmethod
    def _unreadable_count(text: str) -> int:
        return text.count("\ufffd") + sum(
            1
            for character in text
            if unicodedata.category(character) == "Cc"
            and character not in "\n\r\t\f"
        )
