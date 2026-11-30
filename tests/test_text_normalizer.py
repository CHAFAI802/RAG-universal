from app.modules.preparation.document_analyzer import DocumentAnalyzer
from app.modules.preparation.document_model import DocumentElementType
from app.modules.preparation.text_normalizer import TextNormalizer


def test_normalizer_preserves_nonbreaking_spaces_tabs_and_hard_breaks():
    source = (
        "Cafe\u0301\u00a0value\u202f3  mg  \r\n"
        "- item\t\r\n"
        "\r\n"
        "| A | B |  \n"
        "One \n\n"
        "Dose: 5 mg"
    )
    document = DocumentAnalyzer().analyze(source).document

    result = TextNormalizer().normalize(document)

    assert result.text == (
        "Café\u00a0value\u202f3  mg  \n"
        "- item\t\n"
        "\n"
        "| A | B |  \n"
        "One\n\n"
        "Dose: 5 mg"
    )
    assert "\u00a0" in result.text
    assert "\u202f" in result.text
    assert "\t" in result.text
    assert any(
        element.element_type == DocumentElementType.CELL
        for element in result.document.elements
    )


def test_normalizer_preserves_dates_dosages_units_and_references():
    source = (
        "Date: 2026-11-24\n"
        "Dose: 5 mg\n"
        "Reference: REF-2048/A\n"
        "e.g. this abbreviation"
    )

    result = TextNormalizer().normalize(source)

    assert result.text == source


def test_normalizer_records_reversible_same_length_and_length_changes():
    source = "e\u0301 \u2009value"

    result = TextNormalizer().normalize(source)

    assert result.text == "é  value"
    assert [item.rule_id for item in result.transformations] == [
        "unicode.normalize_nfc",
        "whitespace.normalize_unicode_space_separators",
    ]
    assert result.transformations[0].edits[0].before == "e\u0301"
    assert result.transformations[0].edits[0].after == "é"
    assert result.transformations[1].edits[0].before == "\u2009"
    assert result.transformations[1].edits[0].after == " "


def test_normalizer_does_not_remove_table_spacing_or_tab_separators():
    source = "Name\tValue  \n| A  | B |  "
    document = DocumentAnalyzer().analyze(source).document

    result = TextNormalizer().normalize(document)

    assert result.text == source
