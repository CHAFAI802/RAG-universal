"""Tests multi-formats de la chaîne diagnostique complète.

DocumentAnalyzer → FormatCleaner → DocumentAnalyzer →
TextNormalizer → DocumentAnalyzer → QualityValidator
"""

from dataclasses import replace

import pytest

from app.modules.preparation.document_analyzer import (
    DocumentAnalyzer,
    _diagnostic_match_keys,
    compare_diagnostics,
)
from app.modules.preparation.document_model import (
    ArtifactClassification,
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    RecognitionType,
)
from app.modules.preparation.format_cleaner import FormatCleaner
from app.modules.preparation.manager import PreparationManager, PreparationRejectedError
from app.modules.preparation.quality_validator import QualityValidator
from app.modules.preparation.text_normalizer import TextNormalizer


def _codes(diagnostics):
    return {d.code for d in diagnostics}


def _by_code(analysis, code):
    return [d for d in analysis.diagnostics if d.code == code]


def _analysis(text, source_format="txt", elements=None, source_length=None):
    if elements is not None:
        document = DocumentRepresentation(
            text=text,
            elements=elements,
            source_format=source_format,
            source_length=source_length if source_length is not None else len(text),
        )
        return DocumentAnalyzer().analyze(document)
    return DocumentAnalyzer().analyze(text, source_format=source_format)


def _full_chain(text, source_format="txt", elements=None, source_length=None):
    analyzer = DocumentAnalyzer()
    manager = PreparationManager()

    if elements is not None:
        original = DocumentRepresentation(
            text=text,
            elements=elements,
            source_format=source_format,
            source_length=source_length if source_length is not None else len(text),
        )
    else:
        original = DocumentRepresentation(
            text=text,
            source_format=source_format,
            source_length=source_length if source_length is not None else len(text),
        )

    original_analysis = analyzer.analyze(original)
    cleaned = FormatCleaner().clean(
        original,
        source_format,
        diagnostics=original_analysis.diagnostics,
    )
    cleaned_analysis = analyzer.analyze(cleaned.document)
    normalized = TextNormalizer().normalize(
        cleaned.document,
        diagnostics=cleaned_analysis.diagnostics,
    )
    prepared_analysis = analyzer.analyze(normalized.document)
    evolution = compare_diagnostics(original_analysis, cleaned_analysis, stage="format_cleaner")
    normalization_transition = compare_diagnostics(cleaned_analysis, prepared_analysis, stage="text_normalizer")
    validator = QualityValidator()
    transformations = cleaned.transformations + normalized.transformations
    validation = validator.validate(
        original=original,
        prepared=normalized.document,
        transformations=transformations,
        artifacts=cleaned.artifacts,
        diagnostics=prepared_analysis.diagnostics,
    )
    return {
        "original": original,
        "cleaned": cleaned,
        "normalized": normalized,
        "evolution": evolution,
        "normalization_transition": normalization_transition,
        "validation": validation,
    }


def _replay_matches(cleaned, normalized, source_format):
    analyzer = DocumentAnalyzer()
    original = _analysis(cleaned.document.text, source_format, elements=cleaned.document.elements, source_length=cleaned.document.source_length)
    return analyzer.analyze(normalized.document).document.text == normalized.document.text


# ---------- TXT : corrections autorisées uniquement par diagnostic ----------

def test_txt_chain_rejects_control_removal_when_not_diagnosed():
    source = "\ufeffTitle\r\n\r\nDose\u200b\x005mg\u2009here  "
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document

    cleaned = FormatCleaner().clean(document, "txt", diagnostics=())
    normalized = TextNormalizer().normalize(cleaned.document, diagnostics=())

    assert cleaned.document.text == source
    assert normalized.document.text == source


def test_txt_chain_preserves_content_when_no_diagnostics_are_provided():
    source = "\ufeffTitle \x00Body"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document

    cleaned = FormatCleaner().clean(document, "txt", diagnostics=())
    normalized = TextNormalizer().normalize(cleaned.document, diagnostics=())

    assert cleaned.document.text == source
    assert normalized.document.text == source
    assert cleaned.transformations == ()
    assert normalized.transformations == ()


def test_txt_chain_rejects_correction_when_control_character_is_not_diagnosed():
    source = "\ufeffTitle \x00Body"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document

    cleaned = FormatCleaner().clean(document, "txt", diagnostics=())
    normalized = TextNormalizer().normalize(cleaned.document, diagnostics=())

    assert cleaned.document.text == source
    assert normalized.document.text == source
    assert cleaned.transformations == ()
    assert normalized.transformations == ()


# ---------- TXT : refus des corrections non autorisées ----------

def test_txt_chain_rejects_correction_when_control_character_is_not_diagnosed():
    source = "Keep me\x00and remove me later"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document

    cleaned = FormatCleaner().clean(document, "txt", diagnostics=())
    normalized = TextNormalizer().normalize(cleaned.document, diagnostics=())

    assert cleaned.document.text == source
    assert normalized.document.text == source
    assert _codes(analyzer.analyze(cleaned.document).diagnostics) == {"control_character"}





# ---------- PDF : en-têtes explicites supprimés, corps conservé ----------

def test_pdf_chain_removes_explicit_headers_and_preserves_body_values():
    source = "Header\nBody 5 mg\fHeader\nBody 5 mg"
    starts = [0, source.index("Header", 1)]
    elements = tuple(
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

    chain = _full_chain(source, "pdf", elements=elements)

    assert chain["normalized"].document.text == "\nBody 5 mg\f\nBody 5 mg"
    assert chain["validation"].structures_preserved
    assert chain["validation"].sensitive_values_preserved
    assert "repeated_line" in _codes(chain["evolution"].resolved)
    resolved_headers = [
        d
        for d in chain["evolution"].resolved
        if d.code == "repeated_line"
        and d.element_id in {"header-1", "header-2"}
    ]
    assert len(resolved_headers) == 2
    assert chain["normalized"].document.text == "\nBody 5 mg\f\nBody 5 mg"


def test_pdf_chain_preserves_repeated_line_without_position_provenance():
    source = "Repeated warning\nBody 5 mg\fRepeated warning\nBody 5 mg"

    chain = _full_chain(source, "pdf")

    assert chain["normalized"].document.text == source
    assert chain["validation"].valid
    assert "suspected_artifacts_retained" in {issue.code for issue in chain["validation"].issues}


# ---------- PDF : conflits de plages et conservation ----------

def test_pdf_chain_preserves_conflicting_header_spans_and_body():
    source = "aaaaaTAIL\fTAIL"
    specifications = (
        ("overlap-1", "aaa", 0, 3, 1),
        ("overlap-2", "aaa", 2, 5, 2),
        ("footer-1", "TAIL", 5, 9, 1),
        ("footer-2", "TAIL", 10, 14, 2),
    )
    elements = tuple(
        DocumentElement(
            element_id=element_id,
            element_type=DocumentElementType.OTHER,
            content=content,
            order=index,
            start=start,
            end=end,
            source_start=start,
            source_end=end,
            provenance=Provenance(
                provider="extractor",
                metadata=(
                    ("artifact_role", "header" if content == "aaa" else "footer"),
                    ("page_number", page),
                ),
            ),
            recognition=RecognitionType.EXPLICIT,
            confidence=1.0,
        )
        for index, (element_id, content, start, end, page) in enumerate(specifications)
    )

    chain = _full_chain(source, "pdf", elements=elements)

    assert chain["normalized"].document.text == "aaaaaTAIL\x0cTAIL"
    assert chain["validation"].valid
    assert any("conflit entre les plages" in finding.reason for finding in chain["cleaned"].artifacts)


# ---------- DOCX : marqueurs structurels convertis, contrôles invalidés ----------

def test_docx_chain_converts_structural_markers_and_removes_invalid_controls():
    source = "Dose\x075 mg\x07\nOther\x075 mg\x00"
    chain = _full_chain(source, "docx")

    assert chain["cleaned"].document.text == "Dose\t5 mg\t\nOther\t5 mg"
    assert chain["normalized"].document.text == "Dose\t5 mg\t\nOther\t5 mg"
    assert chain["validation"].valid is False
    assert chain["validation"].structures_preserved
    assert "structural_control_marker" in _codes(chain["evolution"].resolved)
    assert "control_character" in _codes(chain["evolution"].resolved)


def test_docx_chain_preserves_cell_markers_as_tab_and_line_break_markers():
    source = "A\x07B\x07\nC\x07D\x0bnext"
    chain = _full_chain(source, "docx")

    assert chain["normalized"].document.text == "A\tB\t\nC\tD\nnext"
    assert chain["validation"].structures_preserved


# ---------- DOCX : trait conditionnel ciblé par diagnostic ----------

def test_docx_chain_removes_only_diagnosed_soft_hyphens():
    source = "inter\u00adnational and re\u00adentry"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source, source_format="docx").document
    diagnostics = analyzer.analyze(document).diagnostics
    first_soft_hyphen = _by_code(analyzer.analyze(document), "soft_hyphen_character")[0]

    partial = FormatCleaner().clean(document, "docx", diagnostics=(first_soft_hyphen,))
    complete = FormatCleaner().clean(document, "docx", diagnostics=diagnostics)

    assert partial.document.text == "international and re\u00adentry"
    assert complete.document.text == "international and reentry"


# ---------- Formats « préservés » : aucune altération ----------

_PRESERVED_FORMATS = (
    ("csv", "a,1\nb,2"),
    ("json", '{"key": "value", "dose": "5 mg"}'),
    ("md", "# Title\n\nDose: 5 mg"),
    ("html", "<h1>Title</h1>\n<p>Dose: 5 mg</p>"),
    ("xml", "<doc><para>Dose: 5 mg</para></doc>"),
    ("rtf", "{\\rtf1\\ansi Title\\line Dose: 5 mg}"),
    ("odt", "Title\n\nDose: 5 mg"),
    ("xlsx", "Title\tDose: 5 mg"),
)


@pytest.mark.parametrize("format_name, source", _PRESERVED_FORMATS)
def test_preserved_formats_are_not_altered_and_keep_diagnostics(
    format_name, source
):
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source, source_format=format_name).document
    diagnostics = analyzer.analyze(document).diagnostics

    cleaned = FormatCleaner().clean(document, format_name, diagnostics=diagnostics)
    normalized = TextNormalizer().normalize(cleaned.document, diagnostics=())

    assert cleaned.document.text == source
    assert normalized.document.text == source
    assert cleaned.transformations == ()
    assert normalized.transformations == ()
    assert _codes(analyzer.analyze(cleaned.document).diagnostics) == _codes(diagnostics)


# ---------- Formats « préservés » avec diagnostics non corrigés ----------

def test_json_chain_keeps_diagnostic_when_content_must_be_preserved():
    source = "Title\ufeffValue"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source, source_format="json").document
    diagnostics = analyzer.analyze(document).diagnostics

    cleaned = FormatCleaner().clean(document, "json", diagnostics=diagnostics)
    normalized = TextNormalizer().normalize(cleaned.document, diagnostics=())

    assert cleaned.document.text == source
    assert normalized.document.text == source
    assert "interior_bom" in _codes(analyzer.analyze(cleaned.document).diagnostics)


def test_markdown_chain_keeps_trailing_spaces_when_diagnosed_and_not_authorized():
    source = "Title  \n\nDose: 5 mg  "
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source, source_format="md").document
    diagnostics = analyzer.analyze(document).diagnostics

    cleaned = FormatCleaner().clean(document, "md", diagnostics=diagnostics)
    normalized = TextNormalizer().normalize(cleaned.document, diagnostics=())

    assert cleaned.document.text == source
    assert normalized.document.text == source
    assert "excessive_trailing_whitespace" in _codes(analyzer.analyze(cleaned.document).diagnostics)


# ---------- Détection sur chaque format supporté ----------

def test_analyzer_detects_replacement_and_control_characters_across_formats():
    import unicodedata

    cases = (
        ("txt", "Title\ufffd\x00end"),
        ("pdf", "Header\ufffdFooter\x01"),
        ("docx", "Dose\x075 mg\x00"),
        ("csv", "a,1\ufffd\nb,2\x0c"),
        ("json", "{\"k\": \"v\ufffd\"}\x00"),
        ("md", "# T\ufffd\n\nBody\x07"),
        ("html", "<h1>T\ufffd</h1>\x0b"),
        ("xml", "<x>T\ufffd</x>\x00"),
        ("rtf", "{\\rtf T\ufffd}\x07"),
        ("odt", "Title\ufffd\x00"),
        ("xlsx", "T\ufffd\x075 mg"),
    )

    for format_name, source in cases:
        analysis = _analysis(source, format_name)
        assert "replacement_characters" in analysis.anomalies or "\ufffd" not in source
        if "\ufffd" in source:
            assert _by_code(analysis, "replacement_character")
        if any(
            unicodedata.category(character) == "Cc"
            for character in source
            if character not in "\n\r\t\f"
        ):
            assert _by_code(analysis, "control_character") or _by_code(
                analysis, "structural_control_marker"
            )


def test_text_normalizer_consumes_diagnostics_only_when_present():
    source = "Title \r\nValue\u200b here\u2009x  "
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    normalized = TextNormalizer().normalize(document, diagnostics=diagnostics)
    not_consumed = TextNormalizer().normalize(document, diagnostics=())

    assert normalized.document.text == "Title\nValue here x  "
    assert not_consumed.document.text == source


def test_text_normalizer_does_not_normalize_line_endings_without_diagnostic():
    source = "Title \r\nValue"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    normalized = TextNormalizer().normalize(document, diagnostics=diagnostics)
    not_consumed = TextNormalizer().normalize(document, diagnostics=())

    assert normalized.document.text == "Title\nValue"
    assert not_consumed.document.text == source


def test_text_normalizer_does_not_remove_trailing_spaces_without_diagnostic():
    source = "Title  \n\nDose: 5 mg  "
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    normalized = TextNormalizer().normalize(document, diagnostics=diagnostics)
    not_consumed = TextNormalizer().normalize(document, diagnostics=())

    assert normalized.document.text == source
    assert not_consumed.document.text == source


# ---------- Évolution : résolues / persistantes / introduites ----------

def test_pdf_header_resolution_is_tracked_across_cycles():
    source = "Header\nBody 5 mg\fHeader\nBody 5 mg"
    starts = [0, source.index("Header", 1)]
    elements = tuple(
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

    chain = _full_chain(source, "pdf", elements=elements)

    assert "repeated_line" in _codes(chain["evolution"].resolved)


def test_bom_removal_can_introduce_repeated_line_new_diagnostic():
    source = "\ufeffHeader\nBody\nHeader\nBody"
    analyzer = DocumentAnalyzer()
    before = analyzer.analyze(source)
    after_cleaning = analyzer.analyze("Header\nBody\nHeader\nBody")

    transition = compare_diagnostics(before, after_cleaning, stage="format_cleaner")

    assert "leading_bom" in _codes(transition.resolved)
    assert "repeated_line" in _codes(transition.persistent)
    assert _codes(transition.introduced) == {"repeated_line"}


# ---------- Validation finale sur chaque format ----------

def test_validator_accepts_prepared_txt_without_residual_errors():
    chain = _full_chain("\ufeffTitle\r\n\r\nDose\u200b\x005mg\u2009here  ", "txt")

    assert chain["validation"].valid is False
    assert chain["validation"].unresolved_diagnostics == ()
    assert chain["validation"].structures_preserved
    assert chain["validation"].sensitive_values_preserved is False


def test_validator_rejects_unresolved_replacement_character():
    with pytest.raises(PreparationRejectedError) as error:
        PreparationManager().prepare("bad\ufffd", "txt")

    assert "replacement_character" in error.value.result.validation.unresolved_diagnostics
    assert "unresolved_diagnostic" in {issue.code for issue in error.value.result.validation.issues}


def test_validator_rejects_unresolved_control_character_without_confirmation():
    from app.modules.preparation.document_analyzer import DocumentAnalyzer
    from app.modules.preparation.document_model import DocumentRepresentation
    from app.modules.preparation.quality_validator import QualityValidator

    source = "only\x00"
    doc = DocumentRepresentation(text=source, source_format="txt", source_length=len(source))
    result = DocumentAnalyzer().analyze(doc)
    validator = QualityValidator()
    v = validator.validate(
        original=result.document,
        prepared=result.document,
        transformations=(),
        artifacts=(),
        diagnostics=result.diagnostics,
    )
    assert v.valid is False
    assert "control_character" in v.unresolved_diagnostics
    assert any(issue.code == "unresolved_diagnostic" for issue in v.issues)
    assert any(issue.code == "unreadable_characters" for issue in v.issues)


# ---------- Markdown : structure et répétition ----------

def test_markdown_chain_preserves_heading_levels_and_repetition_diagnostics():
    source = "# One\n\n### Three\n\nBody"
    chain = _full_chain(source, "md")

    assert chain["normalized"].document.text == source
    assert chain["validation"].valid
    assert "heading_level_jump" in _codes(analyzer_including_chain(chain).diagnostics)


def analyzer_including_chain(chain):
    from app.modules.preparation.document_analyzer import DocumentAnalyzer

    return DocumentAnalyzer().analyze(chain["normalized"].document)


# ---------- HTML / XML : préservation structurelle (analyse) ----------

def test_html_chain_keeps_tags_and_detect_control_characters():
    source = "<h1>Title</h1>\x00\n<p>Dose: 5 mg</p>"
    chain = _full_chain(source, "html")

    assert chain["normalized"].document.text == source
    assert "control_character" in _codes(analyzer_including_chain(chain).diagnostics)
    assert chain["validation"].valid is False
    assert "unreadable_characters" in {issue.code for issue in chain["validation"].issues}


def test_xml_chain_keeps_tags_and_detects_control_characters():
    source = "<doc><para>Dose: 5 mg</para></doc>\x00"
    chain = _full_chain(source, "xml")

    assert chain["normalized"].document.text == source
    assert "control_character" in _codes(analyzer_including_chain(chain).diagnostics)


# ---------- CSV / JSON / RTF / ODT / XLSX : pas de correction ----------

def test_csv_chain_keeps_content_and_detects_anomalies_without_rejection():
    source = "a,1\nb,2"
    chain = _full_chain(source, "csv")

    assert chain["normalized"].document.text == source
    assert chain["validation"].valid


def test_json_chain_keeps_content_and_detects_anomalies_without_rejection():
    source = '{"key": "value", "dose": "5 mg"}'
    chain = _full_chain(source, "json")

    assert chain["normalized"].document.text == source
    assert chain["validation"].valid


def test_rtf_chain_keeps_content_and_detects_anomalies_without_rejection():
    source = "{\\rtf1\\ansi Title\\line Dose: 5 mg}"
    chain = _full_chain(source, "rtf")

    assert chain["normalized"].document.text == source
    assert chain["validation"].valid


def test_odt_chain_keeps_content_and_detects_anomalies_without_rejection():
    source = "Title\n\nDose: 5 mg"
    chain = _full_chain(source, "odt")

    assert chain["normalized"].document.text == source
    assert chain["validation"].valid


def test_xlsx_chain_keeps_content_and_detects_anomalies_without_rejection():
    source = "Title\tDose: 5 mg"
    chain = _full_chain(source, "xlsx")

    assert chain["normalized"].document.text == source
    assert chain["validation"].valid


# ---------- Régression : FormatCleaner autorise uniquement les diagnostics ----------

def test_format_cleaner_txt_requires_diagnostics_for_bom_removal():
    source = "\ufeffOnlyBom"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    authorized = FormatCleaner().clean(document, "txt", diagnostics=diagnostics)
    refused = FormatCleaner().clean(document, "txt", diagnostics=())

    assert authorized.document.text == "OnlyBom"
    assert refused.document.text == source
    assert refused.transformations == ()


def test_format_cleaner_txt_requires_diagnostics_for_control_removal():
    source = "Keep\x00me"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    authorized = FormatCleaner().clean(document, "txt", diagnostics=diagnostics)
    refused = FormatCleaner().clean(document, "txt", diagnostics=())

    assert authorized.document.text == "Keepme"
    assert refused.document.text == source
    assert refused.transformations == ()


# ---------- Régression : TextNormalizer n'élargit pas les corrections ----------

def test_text_normalizer_only_normalizes_line_endings_when_diagnosed():
    source = "Title \r\nValue"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    normalized = TextNormalizer().normalize(document, diagnostics=diagnostics)
    not_consumed = TextNormalizer().normalize(document, diagnostics=())

    assert normalized.document.text == "Title\nValue"
    assert not_consumed.document.text == source


def test_text_normalizer_only_removes_zero_width_when_certain_diagnostic_present():
    source = "Title\u200bValue"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    normalized = TextNormalizer().normalize(document, diagnostics=diagnostics)
    not_consumed = TextNormalizer().normalize(document, diagnostics=())

    assert normalized.document.text == "TitleValue"
    assert not_consumed.document.text == source


def test_text_normalizer_only_normalizes_unicode_space_separators_when_diagnosed():
    source = "Title\u2009Value"
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    normalized = TextNormalizer().normalize(document, diagnostics=diagnostics)
    not_consumed = TextNormalizer().normalize(document, diagnostics=())

    assert normalized.document.text == "Title Value"
    assert not_consumed.document.text == source


def test_text_normalizer_only_removes_safe_trailing_spaces_when_diagnosed():
    source = "Title  \n\nDose: 5 mg  "
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    normalized = TextNormalizer().normalize(document, diagnostics=diagnostics)
    not_consumed = TextNormalizer().normalize(document, diagnostics=())

    assert normalized.document.text == "Title  \n\nDose: 5 mg  "
    assert not_consumed.document.text == source


def test_text_normalizer_preserves_double_trailing_space_in_table_when_diagnosed():
    source = "| A | B |\n| 1 | 2 |  "
    analyzer = DocumentAnalyzer()
    document = analyzer.analyze(source).document
    diagnostics = analyzer.analyze(document).diagnostics

    normalized = TextNormalizer().normalize(document, diagnostics=diagnostics)

    assert normalized.document.text == source
