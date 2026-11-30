from app.modules.preparation.document_analyzer import DocumentAnalyzer

from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Fidelity,
    Provenance,
    RecognitionType,
    ResourceReference,
)


def _elements(document, element_type):
    return [
        element
        for element in document.elements
        if element.element_type == element_type
    ]


def test_analyzer_recognizes_heading_levels_and_uncertain_title_candidates():
    text = (
        "Overview\n\n"
        "# Main heading\n\n"
        "Chapter 2: Scope\n\n"
        "1.2.3 Detailed section\n\n"
        "Body text follows."
    )

    analysis = DocumentAnalyzer().analyze(text)
    headings = _elements(analysis.document, DocumentElementType.HEADING)

    assert [element.level for element in headings] == [1, 1, 1, 3]
    assert headings[0].recognition == RecognitionType.HEURISTIC
    assert headings[0].uncertain
    assert headings[1].recognition == RecognitionType.EXPLICIT
    assert "explicit_markdown_heading_marker" in headings[1].evidence
    assert headings[2].confidence is not None
    assert "section_keyword" in headings[2].evidence


def test_analyzer_does_not_promote_warnings_caps_or_values_to_headings():
    text = (
        "WARNING\n\n"
        "ALL CAPS NOTICE\n\n"
        "Short.\n\n"
        "5 mg\n\n"
        "A full sentence that is content."
    )

    analysis = DocumentAnalyzer().analyze(text)

    assert analysis.heading_count == 0
    assert analysis.paragraph_count == 5


def test_analyzer_merges_wrapped_lines_and_marks_page_breaks():
    text = "First physical line\ncontinues the paragraph.\n\nNext paragraph\fFinal"

    analysis = DocumentAnalyzer().analyze(text)
    paragraphs = _elements(analysis.document, DocumentElementType.PARAGRAPH)

    assert len(paragraphs) == 3
    assert paragraphs[0].content == "First physical line\ncontinues the paragraph."
    assert analysis.page_break_count == 1
    assert analysis.document.text == text


def test_analyzer_joins_a_strongly_indicated_paragraph_across_page_break():
    text = "Evidence supports the continuing\fnext paragraph."

    analysis = DocumentAnalyzer().analyze(text)
    paragraph = _elements(
        analysis.document,
        DocumentElementType.PARAGRAPH,
    )[0]
    page_break = _elements(
        analysis.document,
        DocumentElementType.PAGE_BREAK,
    )[0]

    assert analysis.paragraph_count == 1
    assert paragraph.content == text
    assert page_break.parent_id == paragraph.element_id
    assert page_break.element_id in paragraph.child_ids
    assert paragraph.uncertain


def test_analyzer_builds_tables_with_empty_cells_and_uncertain_alignment():
    text = (
        "| Name | | Value |\n"
        "| --- | --- | --- |\n"
        "| Dose |  | 5 mg |\n\n"
        "Name      Amount\n"
        "One       2 mg\n"
        "Two       3 mg"
    )

    analysis = DocumentAnalyzer().analyze(text)
    tables = _elements(analysis.document, DocumentElementType.TABLE)
    cells = _elements(analysis.document, DocumentElementType.CELL)
    spatial_table = next(
        table
        for table in tables
        if table.evidence == ("repeated_spatial_alignment",)
    )

    assert len(tables) == 2
    assert analysis.table_row_count == 6
    assert analysis.cell_count == len(cells)
    assert any(not cell.content.strip() for cell in cells)
    assert spatial_table.confidence is not None
    assert spatial_table.confidence < 0.7
    assert spatial_table.uncertain


def test_analyzer_preserves_nested_list_relations_and_order():
    text = "- root\n  - nested\n    - deeper\n- sibling"

    analysis = DocumentAnalyzer().analyze(text)
    elements = {element.element_id: element for element in analysis.document.elements}
    lists = _elements(analysis.document, DocumentElementType.LIST)
    items = _elements(analysis.document, DocumentElementType.LIST_ITEM)
    root = next(element for element in lists if element.parent_id is None)

    assert len(items) == 4
    assert len(lists) == 3
    assert len(root.child_ids) == 2
    assert all(elements[item_id].parent_id == root.element_id for item_id in root.child_ids)
    nested_lists = [item for item in lists if item.element_id != root.element_id]
    item_ids = {item.element_id for item in items}
    list_ids = {item.element_id for item in lists}
    assert all(nested.parent_id in item_ids for nested in nested_lists)
    assert all(
        elements[item.element_id].parent_id in list_ids
        for item in items
        if item.level > 1
    )
    assert [element.order for element in analysis.document.elements] == list(
        range(len(analysis.document.elements))
    )


def test_analyzer_accepts_enriched_extraction_without_inventing_metadata():
    text = "Heading\nBody"
    heading = DocumentElement(
        element_id="extractor-heading-1",
        element_type=DocumentElementType.HEADING,
        content="Heading",
        order=0,
        start=0,
        end=7,
        source_start=0,
        source_end=7,
        level=1,
        provenance=Provenance(
            provider="extractor",
            extractor="sample",
            metadata=(("style", "Heading 1"), ("page_number", 1)),
        ),
        recognition=RecognitionType.EXPLICIT,
        confidence=1.0,
    )
    paragraph = DocumentElement(
        element_id="extractor-paragraph-1",
        element_type=DocumentElementType.PARAGRAPH,
        content="Body",
        order=1,
        start=8,
        end=12,
        source_start=8,
        source_end=12,
        provenance=Provenance(provider="extractor"),
        recognition=RecognitionType.EXPLICIT,
        confidence=1.0,
    )
    enriched = DocumentRepresentation(
        text=text,
        elements=(heading, paragraph),
        provenance=Provenance(provider="extractor"),
        source_format="docx",
        source_length=len(text),
    )

    result = DocumentAnalyzer().analyze(enriched)

    assert result.document is enriched
    assert result.document.elements[0].provenance.metadata == (
        ("style", "Heading 1"),
        ("page_number", 1),
    )
    assert result.heading_count == 1

def _diagnostics_by_code(analysis):
    return {
        diagnostic.code: diagnostic
        for diagnostic in analysis.diagnostics
    }


def test_analyzer_reports_non_reciprocal_parent_child_relation():
    parent = DocumentElement(
        element_id="parent",
        element_type=DocumentElementType.SECTION,
        content="Parent",
        order=0,
        child_ids=("child",),
    )
    child = DocumentElement(
        element_id="child",
        element_type=DocumentElementType.PARAGRAPH,
        content="Child",
        order=1,
    )
    document = DocumentRepresentation(
        text="Parent Child",
        elements=(parent, child),
    )

    analysis = DocumentAnalyzer().analyze(document)
    diagnostics = _diagnostics_by_code(analysis)

    assert "parent_child_mismatch" in diagnostics
    assert diagnostics["parent_child_mismatch"].severity == "error"
    assert diagnostics["parent_child_mismatch"].element_id == "child"


def test_analyzer_reports_hierarchy_cycles():
    first = DocumentElement(
        element_id="first",
        element_type=DocumentElementType.SECTION,
        content="First",
        order=0,
        parent_id="second",
        child_ids=("second",),
    )
    second = DocumentElement(
        element_id="second",
        element_type=DocumentElementType.SECTION,
        content="Second",
        order=1,
        parent_id="first",
        child_ids=("first",),
    )
    document = DocumentRepresentation(
        text="First Second",
        elements=(first, second),
    )

    analysis = DocumentAnalyzer().analyze(document)
    diagnostics = _diagnostics_by_code(analysis)

    assert "hierarchy_cycle" in diagnostics
    assert diagnostics["hierarchy_cycle"].severity == "error"


def test_analyzer_reports_duplicate_element_orders():
    first = DocumentElement(
        element_id="first",
        element_type=DocumentElementType.PARAGRAPH,
        content="First",
        order=0,
    )
    second = DocumentElement(
        element_id="second",
        element_type=DocumentElementType.PARAGRAPH,
        content="Second",
        order=0,
    )
    document = DocumentRepresentation(
        text="First Second",
        elements=(first, second),
    )

    analysis = DocumentAnalyzer().analyze(document)
    diagnostics = _diagnostics_by_code(analysis)

    assert "duplicate_element_order" in diagnostics
    assert diagnostics["duplicate_element_order"].severity == "warning"


def test_analyzer_reports_element_content_offset_mismatch():
    element = DocumentElement(
        element_id="paragraph-1",
        element_type=DocumentElementType.PARAGRAPH,
        content="Wrong",
        order=0,
        start=0,
        end=5,
    )
    document = DocumentRepresentation(
        text="Right",
        elements=(element,),
    )

    analysis = DocumentAnalyzer().analyze(document)
    diagnostics = _diagnostics_by_code(analysis)

    assert "element_content_offset_mismatch" in diagnostics
    assert diagnostics["element_content_offset_mismatch"].severity == "error"
    assert (
        diagnostics["element_content_offset_mismatch"].element_id
        == "paragraph-1"
    )


def test_analyzer_reports_source_offsets_out_of_bounds():
    element = DocumentElement(
        element_id="paragraph-1",
        element_type=DocumentElementType.PARAGRAPH,
        content="Text",
        order=0,
        start=0,
        end=4,
        source_start=0,
        source_end=5,
    )
    document = DocumentRepresentation(
        text="Text",
        elements=(element,),
        source_length=4,
    )

    analysis = DocumentAnalyzer().analyze(document)
    diagnostics = _diagnostics_by_code(analysis)

    assert "source_offset_out_of_bounds" in diagnostics
    assert diagnostics["source_offset_out_of_bounds"].severity == "warning"


def test_analyzer_reports_undeclared_resource_references():
    resource = ResourceReference(
        identifier="image-1",
        mime_type="image/png",
        format="png",
        sha256=None,
        size_bytes=None,
        source=None,
    )
    element = DocumentElement(
        element_id="image-1",
        element_type=DocumentElementType.IMAGE,
        content="",
        order=0,
        resource=resource,
    )
    document = DocumentRepresentation(
        text="",
        elements=(element,),
        resources=(),
    )

    analysis = DocumentAnalyzer().analyze(document)
    diagnostics = _diagnostics_by_code(analysis)

    assert "undeclared_resource_reference" in diagnostics
    assert diagnostics["undeclared_resource_reference"].severity == "error"
    assert (
        diagnostics["undeclared_resource_reference"].element_id
        == "image-1"
    )


def test_analyzer_preserves_resources_when_reconstructing_document():
    resource = ResourceReference(
        identifier="image-1",
        mime_type="image/png",
        format="png",
        sha256=None,
        size_bytes=None,
        source=None,
    )
    document = DocumentRepresentation(
        text="A paragraph.",
        elements=(),
        source_format="txt",
        source_length=len("A paragraph."),
        resources=(resource,),
    )

    analysis = DocumentAnalyzer().analyze(document)

    assert analysis.document.resources == (resource,)
    assert analysis.document.resources[0].identifier == "image-1"

def test_analyzer_validates_its_reconstructed_representation(monkeypatch):
    text = "First\nSecond"

    first = DocumentElement(
        element_id="paragraph-1",
        element_type=DocumentElementType.PARAGRAPH,
        content="First",
        order=0,
        start=0,
        end=5,
    )
    second = DocumentElement(
        element_id="paragraph-2",
        element_type=DocumentElementType.PARAGRAPH,
        content="Second",
        order=0,
        start=6,
        end=12,
    )

    malformed_document = DocumentRepresentation(
        text=text,
        elements=(first, second),
    )

    analyzer = DocumentAnalyzer()

    monkeypatch.setattr(
        analyzer,
        "_from_plain_text",
        lambda content, source_format: malformed_document,
    )

    analysis = analyzer.analyze(text)

    diagnostics = _diagnostics_by_code(analysis)

    assert "duplicate_element_order" in diagnostics
    assert diagnostics["duplicate_element_order"].severity == "warning"