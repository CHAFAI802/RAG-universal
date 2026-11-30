from dataclasses import replace

from app.modules.preparation.document_analyzer import DocumentAnalyzer

from app.modules.preparation.document_model import (
    DocumentElementType,
    Fidelity,
    create_transformation_record,
    update_document_after_transformation,
)
from app.modules.preparation.quality_validator import QualityValidator


def _recorded_result(source: str, target: str, rule_id: str):
    analyzer = DocumentAnalyzer()
    original = analyzer.analyze(source).document
    record = create_transformation_record(
        before=source,
        after=target,
        stage="text_normalizer",
        rule_id=rule_id,
        document_format="txt",
        version="2.0.0",
        reason="test",
    )
    assert record is not None
    prepared = update_document_after_transformation(
        original,
        record,
        target,
    )
    return original, prepared, record


def test_validator_replays_real_edits_and_preserves_document_structure():
    original, prepared, record = _recorded_result(
        "Title \n\nDose: 5 mg",
        "Title\n\nDose: 5 mg",
        "whitespace.remove_safe_trailing_spaces",
    )

    result = QualityValidator().validate(
        original=original,
        prepared=prepared,
        transformations=(record,),
    )

    assert result.valid
    assert result.transformations_verified
    assert result.structures_preserved
    assert result.sensitive_values_preserved
    assert result.characters_lost == 1


def test_validator_detects_unrecorded_same_length_changes_and_value_loss():
    analyzer = DocumentAnalyzer()
    original = analyzer.analyze("Dose: 5 mg").document
    prepared_text = "Dose: 6 mg"
    original_paragraph = original.elements[0]
    prepared = original.with_text(
        prepared_text,
        elements=(
            replace(
                original_paragraph,
                content=prepared_text,
            ),
        ),
    )

    result = QualityValidator().validate(
        original=original,
        prepared=prepared,
        transformations=(),
    )

    assert not result.valid
    assert not result.transformations_verified
    assert not result.sensitive_values_preserved
    assert {
        issue.code for issue in result.issues
    } >= {
        "transformation_replay_mismatch",
        "sensitive_value_changed",
    }


def test_validator_rejects_a_declared_but_semantically_wrong_normalization():
    original, prepared, record = _recorded_result(
        "Dose: 5 mg",
        "Dose: 6 mg",
        "unicode.normalize_nfc",
    )

    result = QualityValidator().validate(
        original=original,
        prepared=prepared,
        transformations=(record,),
    )

    assert not result.valid
    assert result.transformations_verified
    assert not result.sensitive_values_preserved
    assert "unauthorized_transformation" in {
        issue.code for issue in result.issues
    }


def test_validator_rejects_unconfirmed_deletions_and_undeclared_additions():
    original, deleted, deletion = _recorded_result(
        "Keep all text",
        "Keep all tex",
        "txt.strip_leading_utf8_bom",
    )
    deletion_result = QualityValidator().validate(
        original=original,
        prepared=deleted,
        transformations=(deletion,),
    )
    assert not deletion_result.valid
    assert "unauthorized_transformation" in {
        issue.code for issue in deletion_result.issues
    }

    inserted_text = "Keep all text!"
    addition = create_transformation_record(
        before=original.text,
        after=inserted_text,
        stage="format_cleaner",
        rule_id="custom.inject",
        document_format="txt",
        version="test",
        reason="untrusted insertion",
    )
    assert addition is not None
    inserted = update_document_after_transformation(
        original,
        addition,
        inserted_text,
    )
    addition_result = QualityValidator().validate(
        original=original,
        prepared=inserted,
        transformations=(addition,),
    )
    assert not addition_result.valid
    assert addition_result.characters_added == 1
    assert "unauthorized_transformation" in {
        issue.code for issue in addition_result.issues
    }


def test_validator_detects_structure_order_and_relationship_changes():
    analyzer = DocumentAnalyzer()
    original = analyzer.analyze("# Heading\n\nParagraph").document
    prepared = original.with_text(
        original.text,
        elements=tuple(
            replace(element, order=len(original.elements) - index - 1)
            for index, element in enumerate(reversed(original.elements))
        ),
    )

    result = QualityValidator().validate(
        original=original,
        prepared=prepared,
        transformations=(),
    )

    assert not result.valid
    assert not result.structures_preserved
    assert "document_element_order" in result.structure_differences


def test_validator_blocks_empty_and_unreadable_content():
    analyzer = DocumentAnalyzer()
    original = analyzer.analyze("source").document
    unreadable = analyzer.analyze("\ufffd\x01").document

    result = QualityValidator().validate(
        original=original,
        prepared=unreadable,
        transformations=(),
    )
    empty = analyzer.analyze("").document
    empty_result = QualityValidator().validate(
        original=original,
        prepared=empty,
        transformations=(),
    )

    assert not result.valid
    assert result.unreadable_characters == 2
    assert "unreadable_characters" in {issue.code for issue in result.issues}
    assert not empty_result.valid
    assert "empty_content" in {issue.code for issue in empty_result.issues}


def test_analysis_retains_explicit_table_relationships():
    analysis = DocumentAnalyzer().analyze("| A | B |\n| 1 | 2 |")
    elements = {element.element_id: element for element in analysis.document.elements}
    table = next(
        element
        for element in elements.values()
        if element.element_type == DocumentElementType.TABLE
    )

    assert all(elements[row_id].parent_id == table.element_id for row_id in table.child_ids)
    assert analysis.cell_count == 4

def test_validator_detects_fidelity_changes_between_original_and_prepared():
    analyzer = DocumentAnalyzer()
    original = analyzer.analyze("Important content").document

    original_element = replace(
        original.elements[0],
        fidelity=Fidelity.FAITHFUL,
    )
    original = replace(
        original,
        elements=(original_element,),
    )

    prepared_element = replace(
        original_element,
        fidelity=Fidelity.PARTIAL,
    )
    prepared = replace(
        original,
        elements=(prepared_element,),
    )

    result = QualityValidator().validate(
        original=original,
        prepared=prepared,
        transformations=(),
    )

    assert not result.valid
    assert not result.structures_preserved
    assert "structure_mismatch" in {
        issue.code for issue in result.issues
    }
    assert any(
    difference.startswith("element_fidelity:paragraph")
    for difference in result.structure_differences
    )


def test_validator_replay_detects_fidelity_changes():
    analyzer = DocumentAnalyzer()
    original = analyzer.analyze("Important content").document

    element = replace(
        original.elements[0],
        fidelity=Fidelity.FAITHFUL,
    )
    original = replace(
        original,
        elements=(element,),
    )

    prepared = replace(
        original,
        elements=(
            replace(element, fidelity=Fidelity.IMPOSSIBLE),
        ),
    )

    result = QualityValidator().validate(
        original=original,
        prepared=prepared,
        transformations=(),
    )

    assert not result.valid
    assert not result.transformations_verified
    assert "transformation_replay_mismatch" in {
        issue.code for issue in result.issues
    }