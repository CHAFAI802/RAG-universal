from dataclasses import replace

import pytest

from app.modules.preparation.document_analyzer import DocumentAnalyzer
from app.modules.preparation.document_model import (
    ArtifactClassification,
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    RecognitionType,
)
from app.modules.preparation.manager import (
    PreparationManager,
    PreparationRejectedError,
)


def test_manager_keeps_original_and_all_intermediate_documents(tmp_path):
    original_path = tmp_path / "source.txt"
    original_bytes = (
        b"\xef\xbb\xbfTitle \r\n\r\nDate: 2026-11-24, dose 5 mg"
    )
    original_path.write_bytes(original_bytes)
    extracted_text = original_bytes.decode("utf-8")

    result = PreparationManager().prepare(extracted_text, "txt")

    assert result.original_extracted_content == extracted_text
    assert result.original_document.text == extracted_text
    assert result.cleaned_content == "Title \r\n\r\nDate: 2026-11-24, dose 5 mg"
    assert result.normalized_content == (
        "Title\n\nDate: 2026-11-24, dose 5 mg"
    )
    assert result.prepared_text == result.normalized_content
    assert result.original_analysis.character_count == len(extracted_text)
    assert result.cleaned_analysis.character_count == len(result.cleaned_content)
    assert result.prepared_analysis.character_count == len(result.prepared_text)
    assert result.validation.valid
    assert result.validation.transformations_verified
    assert result.validation.sensitive_values_preserved
    assert dict(result.component_versions) == {
        "document_analyzer": "2.0.0",
        "format_cleaner": "2.0.0",
        "text_normalizer": "2.0.0",
        "quality_validator": "2.0.0",
        "preparation_manager": "2.0.0",
    }
    assert original_path.read_bytes() == original_bytes


def test_manager_retains_repeated_pdf_lines_without_extraction_metadata():
    source = "Repeated warning\nBody\nFooter\fRepeated warning\nBody\nFooter"

    result = PreparationManager().prepare(source, "pdf")

    assert result.prepared_text == source
    assert result.validation.valid
    assert any(
        issue.code == "suspected_artifacts_retained"
        and issue.severity == "warning"
        for issue in result.validation.issues
    )
    assert any(
        finding.classification == ArtifactClassification.SUSPECTED_ARTIFACT
        and finding.content == "Repeated warning"
        for finding in result.artifact_findings
    )


def test_manager_uses_explicit_pdf_header_provenance_and_is_reprocessable():
    source = "Header\nBody 5 mg\fHeader\nBody 5 mg"
    starts = [0, source.index("Header", 1)]
    break_start = source.index("\f")
    second_body_start = starts[1] + len("Header\n")
    elements = (
        DocumentElement(
            element_id=f"header-{page}",
            element_type=DocumentElementType.OTHER,
            content="Header",
            order=page - 1,
            start=start,
            end=start + 6,
            source_start=start,
            source_end=start + 6,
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
    header_elements = tuple(elements)
    structured_elements = (
        header_elements[0],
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
        replace(header_elements[1], order=3),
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
    )
    enriched = DocumentRepresentation(
        text=source,
        elements=structured_elements,
        provenance=Provenance(provider="extractor"),
        source_format="pdf",
        source_length=len(source),
    )
    manager = PreparationManager()

    first = manager.prepare(enriched, "pdf")
    second = manager.reprocess(first)

    assert first.prepared_text == "\nBody 5 mg\f\nBody 5 mg"
    assert first.validation.valid
    assert first.validation.sensitive_values_preserved
    assert second.prepared_text == first.prepared_text
    assert first.original_extracted_content == source
    assert second.original_extracted_content == source
    assert first.transformations[0].edits[0].before == "Header"


def test_manager_keeps_docx_cell_boundaries_and_enriched_structure():
    source = "Dose\x075 mg\x07\nOther\x07value"
    analysis = DocumentAnalyzer().analyze(
        source,
        source_format="docx",
    )

    result = PreparationManager().prepare(analysis.document, "docx")

    assert result.prepared_text == "Dose\t5 mg\t\nOther\tvalue"
    assert result.original_analysis.table_count == 1
    assert result.prepared_analysis.table_count == 1
    assert result.prepared_analysis.cell_count == 5
    assert result.validation.valid
    assert result.validation.structures_preserved


def test_manager_preserves_document_identity_through_all_stages():
    source = "Title \r\n\r\nDate: 2026-11-24, dose 5 mg"
    original = DocumentRepresentation(text=source, document_id="doc-1")

    result = PreparationManager().prepare(original, "txt")

    assert result.original_document.document_id == "doc-1"
    assert result.cleaned_document.document_id == "doc-1"
    assert result.normalized_document.document_id == "doc-1"
    assert result.prepared_analysis.document.document_id == "doc-1"
    assert result.prepared_text != source


def test_manager_keeps_distinct_documents_distinct():
    manager = PreparationManager()
    first = manager.prepare(
        DocumentRepresentation(text="Same content", document_id="doc-1"),
        "txt",
    )
    second = manager.prepare(
        DocumentRepresentation(text="Same content", document_id="doc-2"),
        "txt",
    )

    assert first.normalized_document.text == second.normalized_document.text
    assert first.normalized_document.document_id == "doc-1"
    assert second.normalized_document.document_id == "doc-2"


def test_manager_rejects_empty_or_unreadable_final_content():
    with pytest.raises(PreparationRejectedError) as unreadable:
        PreparationManager().prepare("bad\ufffd", "txt")

    assert not unreadable.value.result.validation.valid
    assert "unreadable_characters" in {
        issue.code for issue in unreadable.value.result.validation.issues
    }

    with pytest.raises(PreparationRejectedError) as empty:
        PreparationManager().prepare("", "txt")

    assert "empty_content" in {
        issue.code for issue in empty.value.result.validation.issues
    }
