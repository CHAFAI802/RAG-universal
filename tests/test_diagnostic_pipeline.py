from dataclasses import replace

import pytest

from app.modules.preparation.document_analyzer import (
    DiagnosticEvolution,
    DocumentAnalyzer,
    compare_diagnostics,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    RecognitionType,
)
from app.modules.preparation.format_cleaner import FormatCleaner
from app.modules.preparation.manager import (
    PreparationManager,
    PreparationRejectedError,
)
from app.modules.preparation.quality_validator import QualityValidator
from app.modules.preparation.text_normalizer import TextNormalizer


def _by_code(analysis, code):
    return [
        diagnostic
        for diagnostic in analysis.diagnostics
        if diagnostic.code == code
    ]


def _codes(diagnostics):
    return {diagnostic.code for diagnostic in diagnostics}


def test_analyzer_localizes_content_anomalies_and_keeps_offset_semantics():
    source = "Title\ufffd\x00 end\u200b\r\nNext line "
    analysis = DocumentAnalyzer().analyze(source, source_format="txt")

    replacement = _by_code(analysis, "replacement_character")[0]
    assert replacement.severity == "error"
    assert replacement.certainty == "certain"
    assert (replacement.start, replacement.end) == (5, 6)
    assert replacement.element_id is not None
    assert replacement.element_type == DocumentElementType.PARAGRAPH
    assert (replacement.source_start, replacement.source_end) == (5, 6)

    control = _by_code(analysis, "control_character")[0]
    assert (control.start, control.end) == (6, 7)
    assert control.element_id == replacement.element_id

    zero_width = _by_code(analysis, "zero_width_character")[0]
    assert zero_width.certainty == "certain"
    assert (zero_width.start, zero_width.end) == (11, 12)

    line_ending = _by_code(analysis, "nonstandard_line_ending")[0]
    assert (line_ending.start, line_ending.end) == (12, 14)

    trailing = _by_code(analysis, "trailing_whitespace")[0]
    assert (trailing.start, trailing.end) == (len(source) - 1, len(source))


def test_analyzer_detects_repetition_truncation_and_structure_anomalies():
    repeated = DocumentAnalyzer().analyze(
        "Same warning\n\nBody\n\nSame warning"
    )
    repeated_lines = _by_code(repeated, "repeated_line")
    assert len(repeated_lines) == 2
    assert all(
        diagnostic.certainty == "suspected" for diagnostic in repeated_lines
    )
    assert {diagnostic.start for diagnostic in repeated_lines} == {
        0,
        len("Same warning\n\nBody\n\n"),
    }

    headings = DocumentAnalyzer().analyze("# One\n\n### Three\n\nBody")
    jump = _by_code(headings, "heading_level_jump")
    assert len(jump) == 1
    assert jump[0].element_type == DocumentElementType.HEADING
    assert jump[0].certainty == "suspected"

    truncated = DocumentAnalyzer().analyze("x" * 90)
    truncation = _by_code(truncated, "suspicious_truncation")
    assert len(truncation) == 1
    assert truncation[0].severity == "warning"
    assert truncation[0].excerpt is not None


def test_analyzer_detects_table_anomalies_in_markdown_and_docx():
    markdown = DocumentAnalyzer().analyze(
        "| A | B | C |\n| 1 | 2 |"
    )
    mismatch = _by_code(markdown, "table_row_width_mismatch")
    assert len(mismatch) == 1
    assert mismatch[0].element_type == DocumentElementType.ROW
    assert mismatch[0].element_id is not None
    assert "largeur dominante" in mismatch[0].evidence[0]

    docx = DocumentAnalyzer().analyze("A\x07B\x07C", source_format="docx")
    markers = _by_code(docx, "structural_control_marker")
    assert len(markers) == 2
    assert all(
        marker.category == "extraction"
        and marker.element_type
        in {DocumentElementType.ROW, DocumentElementType.TABLE}
        for marker in markers
    )


def test_format_cleaner_needs_diagnostics_to_authorize_txt_corrections():
    source = "\ufeffTitle\x00Body"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    authorized = FormatCleaner().clean(
        document,
        "txt",
        diagnostics=diagnostics,
    )
    refused = FormatCleaner().clean(
        document,
        "txt",
        diagnostics=(),
    )

    assert authorized.text == "TitleBody"
    assert {record.rule_id for record in authorized.transformations} == {
        "txt.remove_confirmed_control_characters",
        "txt.strip_leading_utf8_bom",
    }
    assert refused.text == source
    assert refused.transformations == ()


def test_format_cleaner_restricts_soft_hyphen_removal_to_localized_diagnostic():
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(
        "inter\u00adnational and re\u00adentry",
        source_format="docx",
    ).document
    diagnostics = analyzer.analyze(document).diagnostics
    first_soft_hyphen = _by_code(analyzer.analyze(document), "soft_hyphen_character")[0]

    partial = FormatCleaner().clean(
        document,
        "docx",
        diagnostics=(first_soft_hyphen,),
    )
    complete = FormatCleaner().clean(
        document,
        "docx",
        diagnostics=diagnostics,
    )

    assert partial.text == "international and re\u00adentry"
    assert complete.text == "international and reentry"


def test_format_cleaner_consumes_repeated_line_diagnostics_for_pdf_headers():
    source = "Header\nBody 5 mg\fHeader\nBody 5 mg"
    starts = [0, source.index("Header", 1)]
    header_elements = tuple(
        DocumentElement(
            element_id=f"header-{page}",
            element_type=DocumentElementType.OTHER,
            content="Header",
            order=page - 1,
            start=start,
            end=start + len("Header"),
            source_start=start,
            source_end=start + len("Header"),
            provenance=Provenance(
                provider="extractor",
                metadata=(
                    ("artifact_role", "header"),
                    ("page_number", page),
                ),
            ),
            recognition=RecognitionType.EXPLICIT,
            confidence=1.0,
        )
        for page, start in enumerate(starts, start=1)
    )
    document = DocumentRepresentation(
        text=source,
        elements=header_elements,
        source_format="pdf",
        source_length=len(source),
    )
    analysis = DocumentAnalyzer().analyze(document)
    repeated = [
        diagnostic
        for diagnostic in _by_code(analysis, "repeated_line")
        if diagnostic.element_id is not None
        and diagnostic.element_id.startswith("header-")
    ]

    assert len(repeated) == 2
    assert all(
        diagnostic.certainty == "certain" for diagnostic in repeated
    )

    authorized = FormatCleaner().clean(
        document,
        "pdf",
        diagnostics=analysis.diagnostics,
    )
    refused = FormatCleaner().clean(document, "pdf", diagnostics=())

    assert authorized.text == "\nBody 5 mg\f\nBody 5 mg"
    assert refused.text == source
    assert refused.transformations == ()


def test_text_normalizer_consumes_post_cleaning_diagnostics():
    source = "Title \r\nValue\u200b here\u2009x"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    normalized = TextNormalizer().normalize(
        document,
        diagnostics=diagnostics,
    )
    not_consumed = TextNormalizer().normalize(document, diagnostics=())

    assert normalized.text == "Title\nValue here x"
    rules = {record.rule_id for record in normalized.transformations}
    assert {
        "line_endings.normalize_to_lf",
        "unicode.remove_zero_width_characters",
        "whitespace.normalize_unicode_space_separators",
        "whitespace.remove_safe_trailing_spaces",
    } <= rules
    assert not_consumed.text == source
    assert not_consumed.transformations == ()


def test_diagnostic_evolution_distinguishes_resolved_persistent_and_introduced():
    analyzer = DocumentAnalyzer()
    before = analyzer.analyze("\ufeffHeader\nBody\nHeader\nBody")
    after_cleaning = analyzer.analyze("Header\nBody\nHeader\nBody")

    cleaning = compare_diagnostics(
        before,
        after_cleaning,
        stage="format_cleaner",
    )

    assert "leading_bom" in _codes(cleaning.resolved)
    assert "repeated_line" in _codes(cleaning.persistent)
    # Le retrait du BOM rend deux lignes identiques : l'anomalie est bien
    # signalée comme nouvelle et non comme résolue.
    assert _codes(cleaning.introduced) == {"repeated_line"}

    after_normalization = analyzer.analyze("Header\nBody\nHeader\ufffd")
    normalization = compare_diagnostics(
        after_cleaning,
        after_normalization,
        stage="text_normalizer",
    )

    assert "replacement_character" in _codes(normalization.introduced)
    assert _codes(normalization.resolved) <= {"repeated_line"}


def test_diagnostic_evolution_matches_anomalies_after_position_shift():
    analyzer = DocumentAnalyzer()
    before = analyzer.analyze("A\u200bB")
    after = analyzer.analyze("AAA\u200bB")

    transition = compare_diagnostics(before, after, stage="shift")

    assert _codes(transition.persistent) == {"zero_width_character"}
    assert transition.resolved == ()
    assert transition.introduced == ()


def test_validator_uses_final_diagnostics_and_evolution():
    analyzer = DocumentAnalyzer()
    before = analyzer.analyze("Clean text")
    after = analyzer.analyze("Clean\ufffd")
    evolution = DiagnosticEvolution(
        initial=before.diagnostics,
        final=after.diagnostics,
        transitions=(
            compare_diagnostics(before, after, stage="test"),
        ),
    )

    result = QualityValidator().validate(
        original=before.document,
        prepared=after.document,
        transformations=(),
        diagnostics=after.diagnostics,
        evolution=evolution,
    )

    assert not result.valid
    assert "replacement_character" in result.unresolved_diagnostics
    assert result.introduced_diagnostics == 1
    assert {
        issue.code for issue in result.issues
    } >= {
        "unresolved_diagnostic",
        "new_diagnostic_after_preparation",
    }


def test_manager_reports_unresolved_diagnostic_on_rejection():
    with pytest.raises(PreparationRejectedError) as error:
        PreparationManager().prepare("bad\ufffd", "txt")

    validation = error.value.result.validation
    assert "replacement_character" in validation.unresolved_diagnostics
    assert "unresolved_diagnostic" in {
        issue.code for issue in validation.issues
    }


def test_manager_runs_three_cycles_and_components_consume_diagnostics():
    source = "\ufeffTitle \r\n\r\nDose\u200b 5 mg\x00 end"
    manager = PreparationManager()

    result = manager.prepare(source, "txt")

    assert result.prepared_text == "Title\n\nDose 5 mg end"
    assert result.validation.valid
    assert result.validation.structures_preserved
    assert result.validation.unresolved_diagnostics == ()
    assert result.validation.resolved_diagnostics > 0

    initial_codes = _codes(result.diagnostic_evolution.initial)
    assert {
        "leading_bom",
        "control_character",
        "zero_width_character",
        "nonstandard_line_ending",
        "trailing_whitespace",
    } <= initial_codes

    cleaner_transition = result.diagnostic_evolution.at("format_cleaner")
    normalizer_transition = result.diagnostic_evolution.at("text_normalizer")
    assert cleaner_transition is not None
    assert normalizer_transition is not None
    assert {"leading_bom", "control_character"} <= _codes(
        cleaner_transition.resolved
    )
    assert {
        "nonstandard_line_ending",
        "zero_width_character",
        "trailing_whitespace",
    } <= _codes(normalizer_transition.resolved)
    assert result.diagnostic_evolution.final == ()

    cleaner_rules = {
        record.rule_id for record in result.transformations
    }
    assert {
        "txt.strip_leading_utf8_bom",
        "txt.remove_confirmed_control_characters",
        "line_endings.normalize_to_lf",
        "unicode.remove_zero_width_characters",
        "whitespace.remove_safe_trailing_spaces",
    } <= cleaner_rules

    # La structure et la provenance restent identiques aux identifiants près.
    assert [
        element.element_id for element in result.original_document.elements
    ] == [
        element.element_id for element in result.normalized_document.elements
    ]
    assert (
        result.original_document.provenance
        == result.normalized_document.provenance
    )
    assert all(
        before.provenance == after.provenance
        for before, after in zip(
            result.original_document.elements,
            result.normalized_document.elements,
        )
    )


def test_manager_consumes_docx_structural_diagnostics_without_losing_structure():
    source = "Dose\x075 mg\x07\nOther\x075 mg"
    analysis = DocumentAnalyzer().analyze(source, source_format="docx")

    result = PreparationManager().prepare(analysis.document, "docx")

    assert result.prepared_text == "Dose\t5 mg\t\nOther\t5 mg"
    assert result.validation.valid
    assert result.validation.structures_preserved
    initial_codes = _codes(result.diagnostic_evolution.initial)
    assert "structural_control_marker" in initial_codes
    transition = result.diagnostic_evolution.at("format_cleaner")
    assert transition is not None
    assert "structural_control_marker" in _codes(transition.resolved)
    assert result.prepared_analysis.table_count == 1
    assert [
        element.element_id for element in result.original_document.elements
    ] == [
        element.element_id for element in result.normalized_document.elements
    ]


def test_manager_consumes_pdf_repeated_line_diagnostics_and_tracks_resolution():
    source = "Header\nBody 5 mg\fHeader\nBody 5 mg"
    starts = [0, source.index("Header", 1)]
    break_start = source.index("\f")
    second_body_start = starts[1] + len("Header\n")
    elements = (
        *(
            DocumentElement(
                element_id=f"header-{page}",
                element_type=DocumentElementType.OTHER,
                content="Header",
                order=page - 1,
                start=start,
                end=start + len("Header"),
                source_start=start,
                source_end=start + len("Header"),
                provenance=Provenance(
                    provider="extractor",
                    metadata=(
                        ("artifact_role", "header"),
                        ("page_number", page),
                    ),
                ),
                recognition=RecognitionType.EXPLICIT,
                confidence=1.0,
            )
            for page, start in enumerate(starts, start=1)
        ),
    )
    structured = DocumentRepresentation(
        text=source,
        elements=(
            elements[0],
            DocumentElement(
                element_id="body-1",
                element_type=DocumentElementType.PARAGRAPH,
                content=source[7:break_start],
                order=1,
                start=7,
                end=break_start,
                source_start=7,
                source_end=break_start,
                provenance=Provenance(provider="extractor"),
            ),
            DocumentElement(
                element_id="page-break-1",
                element_type=DocumentElementType.PAGE_BREAK,
                content="\f",
                order=2,
                start=break_start,
                end=break_start + 1,
                source_start=break_start,
                source_end=break_start + 1,
                provenance=Provenance(provider="extractor"),
            ),
            replace(elements[1], order=3),
            DocumentElement(
                element_id="body-2",
                element_type=DocumentElementType.PARAGRAPH,
                content=source[second_body_start:],
                order=4,
                start=second_body_start,
                end=len(source),
                source_start=second_body_start,
                source_end=len(source),
                provenance=Provenance(provider="extractor"),
            ),
        ),
        provenance=Provenance(provider="extractor"),
        source_format="pdf",
        source_length=len(source),
    )

    result = PreparationManager().prepare(structured, "pdf")

    assert result.prepared_text == "\nBody 5 mg\f\nBody 5 mg"
    assert result.validation.valid
    transition = result.diagnostic_evolution.at("format_cleaner")
    assert transition is not None
    resolved_header_anomalies = [
        diagnostic
        for diagnostic in transition.resolved
        if diagnostic.code == "repeated_line"
        and diagnostic.element_id in {"header-1", "header-2"}
    ]
    assert len(resolved_header_anomalies) == 2
    assert result.prepared_analysis.table_count == 0
    assert all(
        after.provenance == before.provenance
        for before, after in zip(
            result.original_document.elements,
            result.normalized_document.elements,
        )
    )
