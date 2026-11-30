import pytest

from app.modules.preparation.document_model import (
    ArtifactClassification,
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    RecognitionType,
)
from app.modules.preparation.format_cleaner import (
    CleanResult,
    FormatCleaner,
    UnsupportedDocumentFormatError,
)


def test_pdf_keeps_repeated_page_edge_text_without_position_provenance():
    source = "Notice\nBody\nFooter\fNotice\nBody\nFooter"

    result = FormatCleaner().clean(source, "pdf")

    assert result.text == source
    assert all(
        finding.classification == ArtifactClassification.SUSPECTED_ARTIFACT
        for finding in result.artifacts
        if finding.rule_id == "pdf.repeated_page_edge_line"
    )
    assert any(
        finding.classification == ArtifactClassification.NORMAL_CONTENT
        and finding.content == "Body"
        for finding in result.artifacts
    )
    assert not result.transformations


def test_pdf_removes_only_explicitly_identified_repeated_headers():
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
                    ("bbox_top", 0.02),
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

    result = FormatCleaner().clean(document, "pdf")

    assert result.text == "\nBody 5 mg\f\nBody 5 mg"
    assert all(
        result.text.count(token) == source.count(token)
        for token in ("5", "mg")
    )
    assert len(result.transformations) == 1
    assert all(
        finding.classification == ArtifactClassification.CONFIRMED_ARTIFACT
        for finding in result.artifacts
        if finding.content == "Header"
    )
    edit = result.transformations[0].edits[0]
    assert edit.before == "Header"
    assert edit.after == ""
    assert edit.source_start == 0
    assert edit.source_end == len("Header")


def test_pdf_preserves_a_repeated_line_that_also_occurs_in_page_body():
    source = "Notice\nNotice\nFooter\fNotice\nBody\nFooter"

    result = FormatCleaner().clean(source, "pdf")

    assert result.text == source
    assert not result.transformations
    assert any(
        finding.classification == ArtifactClassification.NORMAL_CONTENT
        and finding.content == "Notice"
        for finding in result.artifacts
    )


def test_docx_preserves_structural_markers_and_removes_invalid_controls():
    source = "A\x07B\x07\nC\x07\x00D\x0bnext\x0cPage"

    result = FormatCleaner().clean(source, "docx")

    assert result.text == "A\tB\t\nC\tD\nnext\x0cPage"
    assert any(
        finding.classification == ArtifactClassification.CONFIRMED_ARTIFACT
        and finding.content == "\x00"
        for finding in result.artifacts
    )
    assert any(
        transformation.rule_id
        == "docx.preserve_cell_and_line_break_markers"
        for transformation in result.transformations
    )
    assert any(
        transformation.rule_id == "docx.remove_invalid_xml_controls"
        for transformation in result.transformations
    )


def test_soft_hyphen_requires_letter_context_and_keeps_suspect_occurrences():
    source = "inter\u00adnational \u00ad"

    result = FormatCleaner().clean(source, "docx")

    assert result.text == "international \u00ad"
    assert [
        finding.classification for finding in result.artifacts
    ] == [
        ArtifactClassification.CONFIRMED_ARTIFACT,
        ArtifactClassification.SUSPECTED_ARTIFACT,
    ]
    assert result.transformations[0].edits[0].before == "\u00ad"


def test_txt_only_removes_bom_and_classifies_repetition_as_content():
    source = "\ufeffMedical warning\nBody\nMedical warning"

    result = FormatCleaner().clean(source, "txt")

    assert result.text == "Medical warning\nBody\nMedical warning"
    assert len(result.transformations) == 1
    repeated = [
        finding
        for finding in result.artifacts
        if finding.rule_id == "txt.repeated_line"
    ]
    assert len(repeated) == 2
    assert all(
        finding.classification == ArtifactClassification.NORMAL_CONTENT
        for finding in repeated
    )


def test_format_cleaner_supports_registered_strategies():
    class CustomStrategy:
        VERSION = "test-1"

        def clean(self, document, document_format):
            return CleanResult(
                document=document,
                transformations=(),
                artifacts=(),
            )

    cleaner = FormatCleaner()
    cleaner.register("custom", CustomStrategy())

    assert cleaner.clean("text", ".custom").text == "text"
    with pytest.raises(UnsupportedDocumentFormatError):
        cleaner.clean("text", "unknown")

def test_pdf_preserves_identical_confirmed_spans():
    source = "Header\\nBody\\fHeader\\nBody"

    elements = tuple(
        DocumentElement(
            element_id=f"header-{page}",
            element_type=DocumentElementType.OTHER,
            content="Header",
            order=page - 1,
            start=0,
            end=6,
            source_start=0,
            source_end=6,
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
        for page in (1, 2)
    )

    document = DocumentRepresentation(
        text=source,
        elements=elements,
        source_format="pdf",
        source_length=len(source),
    )

    result = FormatCleaner().clean(document, "pdf")

    assert result.text == source
    assert not result.transformations
    assert any(
        "conflit entre les plages" in finding.reason
        for finding in result.artifacts
    )


def test_pdf_preserves_partially_overlapping_confirmed_spans():
    source = "aaaaaTAIL"

    elements = tuple(
        DocumentElement(
            element_id=f"header-{page}",
            element_type=DocumentElementType.OTHER,
            content="aaa",
            order=page - 1,
            start=start,
            end=start + 3,
            source_start=start,
            source_end=start + 3,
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
        for page, start in ((1, 0), (2, 2))
    )

    document = DocumentRepresentation(
        text=source,
        elements=elements,
        source_format="pdf",
        source_length=len(source),
    )

    result = FormatCleaner().clean(document, "pdf")

    assert result.text == source
    assert not result.transformations
    assert any(
        "conflit entre les plages" in finding.reason
        for finding in result.artifacts
    )

def test_pdf_preserves_conflicts_and_removes_independent_spans():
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
        for index, (element_id, content, start, end, page)
        in enumerate(specifications)
    )

    document = DocumentRepresentation(
        text=source,
        elements=elements,
        source_format="pdf",
        source_length=len(source),
    )

    result = FormatCleaner().clean(document, "pdf")

    assert result.text == "aaaaa\f"
    assert len(result.transformations) == 1

    edits = result.transformations[0].edits
    assert len(edits) == 2
    assert all(edit.before == "TAIL" and edit.after == "" for edit in edits)

    conflicting_findings = [
        finding
        for finding in result.artifacts
        if finding.element_id in {"overlap-1", "overlap-2"}
    ]

    assert len(conflicting_findings) == 2
    assert all(
        "conflit entre les plages" in finding.reason
        for finding in conflicting_findings
    )
