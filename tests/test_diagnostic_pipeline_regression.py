"""Troisième cycle ciblé : régression sur la chaîne complète."""

import pytest

from app.modules.preparation.document_analyzer import DocumentAnalyzer, compare_diagnostics
from app.modules.preparation.document_model import (
    ArtifactClassification,
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    RecognitionType,
)
from app.modules.preparation.format_cleaner import FormatCleaner
from app.modules.preparation.quality_validator import QualityValidator
from app.modules.preparation.text_normalizer import TextNormalizer


def _by_code(analysis, code):
    return [d for d in analysis.diagnostics if d.code == code]


def _codes(diagnostics):
    return {d.code for d in diagnostics}


def _full_chain(source_text, source_format="txt"):
    analyzer = DocumentAnalyzer()
    original = DocumentRepresentation(
        text=source_text, source_format=source_format, source_length=len(source_text)
    )
    original_analysis = analyzer.analyze(original)
    cleaned = FormatCleaner().clean(
        original, source_format, diagnostics=original_analysis.diagnostics
    )
    cleaned_analysis = analyzer.analyze(cleaned.document)
    normalized = TextNormalizer().normalize(
        cleaned.document, diagnostics=cleaned_analysis.diagnostics
    )
    prepared_analysis = analyzer.analyze(normalized.document)
    evolution = compare_diagnostics(
        original_analysis, cleaned_analysis, stage="format_cleaner"
    )
    normalization_transition = compare_diagnostics(
        cleaned_analysis, prepared_analysis, stage="text_normalizer"
    )
    return {
        "original_analysis": original_analysis,
        "cleaned_analysis": cleaned_analysis,
        "prepared_analysis": prepared_analysis,
        "cleaned": cleaned,
        "normalized": normalized,
        "evolution": evolution,
        "normalization_transition": normalization_transition,
    }


def _validate_prepared(document, cleaned):
    analyzer = DocumentAnalyzer()
    prepared_analysis = analyzer.analyze(cleaned.document)
    validator = QualityValidator()
    return validator.validate(
        original=document,
        prepared=cleaned.document,
        transformations=cleaned.transformations,
        artifacts=cleaned.artifacts,
        diagnostics=prepared_analysis.diagnostics,
    )


# ---------- TXT : seules les corrections autorisées par diagnostic ----------


def test_txt_chain_authorizes_bom_control_and_zero_width_only_when_diagnosed():
    source = "\ufeffTitle\x00keep"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    cleaned = FormatCleaner().clean(document, "txt", diagnostics=diagnostics)
    normalized = TextNormalizer().normalize(cleaned.document, diagnostics=())

    assert cleaned.document.text == "Titlekeep"
    assert normalized.document.text == "Titlekeep"
    assert _codes(analyzer.analyze(cleaned.document).diagnostics) == set()


def test_txt_chain_rejects_correction_when_control_character_is_not_diagnosed():
    source = "Keep me\x00and remove me later"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document

    cleaned = FormatCleaner().clean(document, "txt", diagnostics=())
    normalized = TextNormalizer().normalize(cleaned.document, diagnostics=())

    assert cleaned.document.text == source
    assert normalized.document.text == source
    assert _codes(analyzer.analyze(cleaned.document).diagnostics) == {
        "control_character"
    }


# ---------- Qualité : rejette les corrections non autorisées ----------


def test_quality_validator_rejects_unauthorized_txt_control_removal():
    source = "Title\x00end"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics
    cleaned = FormatCleaner().clean(document, "txt", diagnostics=())

    validator = QualityValidator()
    result = validator.validate(
        original=document,
        prepared=cleaned.document,
        transformations=cleaned.transformations,
        artifacts=cleaned.artifacts,
        diagnostics=diagnostics,
    )
    assert result.valid is False
    assert "control_character" in result.unresolved_diagnostics
    assert any(
        issue.code == "unreadable_characters" for issue in result.issues
    )
    assert any(
        issue.code == "unresolved_diagnostic" for issue in result.issues
    )
    assert any(
        issue.code == "unresolved_diagnostic" for issue in result.issues
    )


# ---------- TXT : validation finale autorise les corrections bien localisées ----------


def test_txt_chain_accepted_when_all_edits_confirmed():
    source = "Title\x00end"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics
    cleaned = FormatCleaner().clean(document, "txt", diagnostics=diagnostics)

    validator = QualityValidator()
    final_analysis = analyzer.analyze(cleaned.document)
    result = validator.validate(
        original=document,
        prepared=cleaned.document,
        transformations=cleaned.transformations,
        artifacts=cleaned.artifacts,
        diagnostics=final_analysis.diagnostics,
    )
    assert result.valid
    assert result.structures_preserved


# ---------- DOCX : seuls les contrôles diagnostiqués sont supprimés ----------


def test_docx_chain_removes_only_diagnosed_invalid_xml_control():
    source = "Dose\x075 mg\x00invalid"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source, source_format="docx").document
    diagnostics = analyzer.analyze(document).diagnostics
    first_invalid_x00 = _by_code(analyzer.analyze(document), "control_character")[0]

    partial = FormatCleaner().clean(document, "docx", diagnostics=(first_invalid_x00,))
    complete = FormatCleaner().clean(document, "docx", diagnostics=diagnostics)

    assert partial.document.text == "Dose\x075 mginvalid"
    assert complete.document.text == "Dose\t5 mginvalid"
