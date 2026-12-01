import io
import zipfile
from uuid import uuid4
from openpyxl import Workbook
import pytest
from pypdf import PdfWriter

from xml.etree import ElementTree as ET
from openpyxl.worksheet.table import Table

from app.modules.extraction import (
    ExtractionManager,
    MalformedDocumentError,
    NoExtractableContentError,
)
from app.modules.ingestion.file_validation import DEFAULT_ALLOWED_EXTENSIONS
from app.modules.ingestion.storage import TemporaryStorage
from app.modules.preparation.document_model import (
    DocumentElementType,
    RecognitionType,
)
from app.modules.preparation.format_cleaner import FormatCleaner
from app.modules.preparation.manager import PreparationManager


class _PdfBuilder:
    """Générateur PDF minimal et déterministe pour les fixtures de test."""

    def __init__(self, *, width=612, height=792, font="/Helvetica"):
        # L'objet 0 est réservé : catalog=1, arbre de pages=2.
        self.objects: list[bytes | None] = [None, None, None]
        self.pages: list[tuple[int, str, str, str]] = []
        self.font_id = self.add_object(
            (
                f"<< /Type /Font /Subtype /Type1 /BaseFont {font} "
                "/Encoding /WinAnsiEncoding >>"
            ).encode("cp1252")
        )
        self.width = width
        self.height = height
        self.catalog_extra = ""
        self.info_id = None

    def add_object(self, body: bytes) -> int:
        self.objects.append(body)
        return len(self.objects) - 1

    def add_page(self, content: str, *, extra="", resources=None) -> int:
        page_id = len(self.objects)
        self.objects.append(None)
        if resources is None:
            resources = f"/Font << /F1 {self.font_id} 0 R >>"
        self.pages.append((page_id, content, resources, extra))
        return page_id

    def build(self) -> bytes:
        kids = []
        for page_id, content, resources, extra in self.pages:
            payload = content.encode("cp1252")
            content_id = self.add_object(
                b"<< /Length "
                + str(len(payload)).encode("ascii")
                + b" >>\nstream\n"
                + payload
                + b"\nendstream"
            )
            self.objects[page_id] = (
                f"<< /Type /Page /Parent 2 0 R "
                f"/MediaBox [0 0 {self.width} {self.height}] "
                f"/Resources << {resources} >> "
                f"/Contents {content_id} 0 R {extra} >>"
            ).encode("cp1252")
            kids.append(page_id)
        self.objects[1] = (
            f"<< /Type /Catalog /Pages 2 0 R {self.catalog_extra} >>"
        ).encode("cp1252")
        self.objects[2] = (
            f"<< /Type /Pages /Kids [{' '.join(f'{kid} 0 R' for kid in kids)}] "
            f"/Count {len(kids)} >>"
        ).encode("cp1252")

        output = bytearray(b"%PDF-1.4\n")
        offsets = [0]
        for index in range(1, len(self.objects)):
            offsets.append(len(output))
            output.extend(f"{index} 0 obj\n".encode("ascii"))
            output.extend(self.objects[index] or b"null")
            output.extend(b"\nendobj\n")
        xref_offset = len(output)
        output.extend(f"xref\n0 {len(self.objects)}\n".encode("ascii"))
        output.extend(b"0000000000 65535 f \n")
        for offset in offsets[1:]:
            output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
        trailer = f"<< /Size {len(self.objects)} /Root 1 0 R"
        if self.info_id is not None:
            trailer += f" /Info {self.info_id} 0 R"
        output.extend(f"trailer\n{trailer} >>\n".encode("ascii"))
        output.extend(f"startxref\n{xref_offset}\n%%EOF\n".encode("ascii"))
        return bytes(output)


def _pdf_escape(value):
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _pdf_text(text, x, y, *, size=10):
    return (
        f"BT /F1 {size} Tf {x} {y} Td ({_pdf_escape(text)}) Tj ET\n"
    )


def _pdf_bytes(text="Extracted PDF text", *, image_only=False):
    page_texts = text if isinstance(text, tuple) else (text,)
    builder = _PdfBuilder()
    image_id = None
    if image_only:
        image_id = builder.add_object(
            b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 "
            b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length 3 "
            b">>\nstream\n\xff\x00\x00\nendstream"
        )
    resources = None
    if image_only:
        resources = (
            f"/Font << /F1 {builder.font_id} 0 R >> "
            f"/XObject << /Im0 {image_id} 0 R >>"
        )
    for page_text in page_texts:
        content = (
            "q 1 0 0 1 0 0 cm /Im0 Do Q"
            if image_only
            else _pdf_text(page_text, 72, 720, size=12)
        )
        builder.add_page(content, resources=resources)
    return builder.build()


def _docx_bytes():
    content_types = b"""<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels"
    ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml"
    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml"
    ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"""
    relationships = b"""<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    Target="word/document.xml"/>
</Relationships>"""
    document_relationships = b"""<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles"
    Target="styles.xml"/>
</Relationships>"""
    document = b"""<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
      <w:r><w:t>Document heading</w:t></w:r></w:p>
    <w:tbl><w:tr>
      <w:tc><w:p><w:r><w:t>Dose</w:t></w:r></w:p></w:tc>
      <w:tc><w:p><w:r><w:t>5 mg</w:t></w:r></w:p></w:tc>
    </w:tr></w:tbl>
  </w:body>
</w:document>"""
    styles = b"""<?xml version="1.0" encoding="UTF-8"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
  </w:style>
</w:styles>"""
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", relationships)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/styles.xml", styles)
        archive.writestr("word/_rels/document.xml.rels", document_relationships)
    return output.getvalue()


def _odt_bytes():
    content = b"""<?xml version="1.0" encoding="UTF-8"?>
<office:document-content
 xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0">
  <office:body><office:text>
    <text:h>Document heading</text:h>
    <text:p>Dose: 5 mg</text:p>
    <text:list><text:list-item><text:p>List entry</text:p></text:list-item></text:list>
    <table:table><table:table-row>
      <table:table-cell><text:p>Item</text:p></table:table-cell>
      <table:table-cell><text:p>Value</text:p></table:table-cell>
    </table:table-row></table:table>
  </office:text></office:body>
</office:document-content>"""
    manifest = b"""<?xml version="1.0" encoding="UTF-8"?>
<manifest:manifest
 xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"
 manifest:version="1.3">
  <manifest:file-entry manifest:full-path="/"
   manifest:media-type="application/vnd.oasis.opendocument.text"
   manifest:version="1.3"/>
  <manifest:file-entry manifest:full-path="content.xml"
   manifest:media-type="text/xml"/>
</manifest:manifest>"""
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr(
            "mimetype",
            "application/vnd.oasis.opendocument.text",
            compress_type=zipfile.ZIP_STORED,
        )
        archive.writestr("META-INF/manifest.xml", manifest)
        archive.writestr("content.xml", content)
    return output.getvalue()


@pytest.mark.parametrize(
    ("filename", "source", "expected"),
    [
        ("source.txt", b"Title\n\nBody: 5 mg", ("Body: 5 mg",)),
        ("source.md", b"# Heading\n\nBody: 5 mg", ("# Heading", "Body: 5 mg")),
        (
            "source.csv",
            b"\xef\xbb\xbfName,Value\nDose,5 mg\n",
            ("Dose\t5 mg",),
        ),
        (
            "source.json",
            b'\xef\xbb\xbf{"name":"caf\xc3\xa9","dose":"5 mg"}',
            ("café", "5 mg"),
        ),
        (
            "source.html",
            b"\xef\xbb\xbf<h1>Title</h1><p>Body: 5 mg</p>"
            b"<table><tr><td>Name</td><td>Value</td></tr></table>"
            b"<img alt='Diagram description'>",
            ("# Title", "Body: 5 mg", "Name\tValue", "[Image: Diagram description]"),
        ),
        ("source.htm", b"<p>Body: 5 mg</p>", ("Body: 5 mg",)),
        (
            "source.xml",
            b"\xef\xbb\xbf<root><title>Title</title>"
            b"<p>Body: 5 mg</p>"
            b"<table><row><cell>Name</cell><cell>Value</cell></row></table></root>",
            ("Title", "Body: 5 mg", "Name\tValue"),
        ),
        (
            "source.rtf",
            b"{\\rtf1\\ansi Title\\par Body: 5 mg}",
            ("Title", "Body: 5 mg"),
        ),
        (
            "source.docx",
            _docx_bytes(),
            ("# Document heading", "Dose\t5 mg"),
        ),
        (
            "source.odt",
            _odt_bytes(),
            ("# Document heading", "Dose: 5 mg", "- List entry", "Item\tValue"),
        ),
        ("source.pdf", _pdf_bytes(), ("Extracted PDF text",)),
    ],
)
def test_stored_originals_extract_and_pass_through_preparation(
    tmp_path,
    filename,
    source,
    expected,
):
    identity_id, user_id, ingestion_id = uuid4(), uuid4(), uuid4()
    storage = TemporaryStorage(
        tmp_path / "originals",
        max_file_size_bytes=1024 * 1024,
        allowed_extensions=DEFAULT_ALLOWED_EXTENSIONS,
    )
    stored = storage.save_stream(
        identity_id=identity_id,
        user_id=user_id,
        ingestion_id=ingestion_id,
        filename=filename,
        stream=io.BytesIO(source),
    )
    document = ExtractionManager().extract(stored.absolute_path)

    result = PreparationManager().prepare(document, document.source_format or "")

    assert document.text.strip()
    assert all(value in document.text for value in expected)
    assert document.provenance.provider == "extractor"
    assert result.original_extracted_content == document.text
    assert result.prepared_text.strip()
    assert result.validation.valid
    assert result.validation.transformations_verified
    assert result.validation.structures_preserved
    assert stored.absolute_path.read_bytes() == source
    assert stored.absolute_path.suffix.lstrip(".") in DEFAULT_ALLOWED_EXTENSIONS


def test_document_identity_is_transmitted_then_preserved_by_preparation(tmp_path):
    path = tmp_path / "identity.txt"
    path.write_bytes(b"\xef\xbb\xbfTitle  \r\n\r\nBody 5 mg")
    document_id = str(uuid4())

    document = ExtractionManager().extract(path, document_id=document_id)

    assert document.document_id == document_id
    result = PreparationManager().prepare(document, document.source_format or "")
    assert result.original_document.document_id == document_id
    assert result.cleaned_document.document_id == document_id
    assert result.normalized_document.document_id == document_id
    assert result.prepared_text != result.original_extracted_content
    assert result.validation.valid


def test_pdf_extractor_keeps_page_boundaries_and_page_count(tmp_path):
    path = tmp_path / "two-pages.pdf"
    path.write_bytes(_pdf_bytes(("First page", "Second page")))

    document = ExtractionManager().extract(path)

    assert document.text == "First page\fSecond page"
    assert document.provenance.value("page_count") == 2
    assert document.provenance.value("pages_with_text") == 2
    prepared = PreparationManager().prepare(document, "pdf")
    assert prepared.prepared_text == document.text
    assert prepared.prepared_analysis.page_break_count == 1
    assert prepared.validation.valid


def test_pdf_table_text_retains_cell_separators_through_preparation(tmp_path):
    path = tmp_path / "table.pdf"
    path.write_bytes(_pdf_bytes("Name\tValue\nDose\t5 mg"))

    document = ExtractionManager().extract(path)
    prepared = PreparationManager().prepare(document, "pdf")

    assert document.text == "Name\tValue\nDose\t5 mg"
    assert prepared.prepared_analysis.table_count == 1
    assert prepared.validation.valid


def test_pdf_with_only_images_fails_explicitly_instead_of_returning_empty(tmp_path):
    path = tmp_path / "scan.pdf"
    path.write_bytes(_pdf_bytes(image_only=True))

    with pytest.raises(NoExtractableContentError, match="OCR"):
        ExtractionManager().extract(path)


def _pdf_document(tmp_path, builder, name="fixture.pdf"):
    path = tmp_path / name
    path.write_bytes(builder.build())
    return path, ExtractionManager().extract(path)


def test_pdf_text_layer_reports_real_geometry_fonts_and_page_box(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(
        _pdf_text("Rapport annuel", 72, 740, size=18)
        + _pdf_text("Le contenu est present.", 72, 700)
        + _pdf_text("La deuxieme ligne continue.", 72, 684)
    )

    _, document = _pdf_document(tmp_path, builder)

    assert document.text == (
        "Rapport annuel\n\n"
        "Le contenu est present.\nLa deuxieme ligne continue."
    )
    heading = next(
        element
        for element in document.elements
        if element.element_type == DocumentElementType.HEADING
    )
    assert heading.level == 1
    assert heading.recognition == RecognitionType.HEURISTIC
    assert heading.confidence is not None and heading.evidence
    assert heading.provenance.value("pdf_font_size") == 18.0

    paragraph = next(
        element
        for element in document.elements
        if element.element_type == DocumentElementType.PARAGRAPH
    )
    assert paragraph.content == (
        "Le contenu est present.\nLa deuxieme ligne continue."
    )
    assert paragraph.provenance.value("pdf_x") == 72.0
    assert paragraph.provenance.value("pdf_baseline_y") == 700.0
    assert paragraph.provenance.value("pdf_font_size") == 10.0
    assert paragraph.provenance.value("page_number") == 1
    assert (
        paragraph.provenance.value("pdf_geometry_source")
        == "pypdf_text_visitor"
    )

    page_element = next(
        element
        for element in document.elements
        if element.element_type == DocumentElementType.OTHER
        and element.content == document.text
    )
    assert page_element.provenance.value("page_width") == 612.0
    assert page_element.provenance.value("page_height") == 792.0
    assert document.provenance.value("page_count") == 1
    assert document.provenance.value("pages_with_text") == 1
    assert document.provenance.value("ocr_available") is False
    assert document.source_format == "pdf"

    prepared = PreparationManager().prepare(document, "pdf")
    assert prepared.validation.valid
    assert prepared.validation.structures_preserved


def test_pdf_multipage_keeps_page_elements_and_boundaries(tmp_path):
    path = tmp_path / "two-pages.pdf"
    path.write_bytes(_pdf_bytes(("First page", "Second page")))

    document = ExtractionManager().extract(path)

    pages = [
        element.provenance.value("page_number")
        for element in document.elements
        if element.element_type == DocumentElementType.OTHER
    ]
    breaks = [
        element
        for element in document.elements
        if element.element_type == DocumentElementType.PAGE_BREAK
    ]
    assert document.text == "First page\fSecond page"
    assert pages == [1, 2]
    assert len(breaks) == 1
    assert breaks[0].provenance.value("page_number") == 2


def test_pdf_paragraph_breaks_follow_vertical_spacing(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(
        _pdf_text("Premier paragraphe", 72, 700)
        + _pdf_text("Deuxieme ligne", 72, 684)
        + _pdf_text("Paragraphe separe", 72, 600)
    )

    _, document = _pdf_document(tmp_path, builder)

    assert document.text == (
        "Premier paragraphe\nDeuxieme ligne\n\nParagraphe separe"
    )
    paragraphs = [
        element
        for element in document.elements
        if element.element_type == DocumentElementType.PARAGRAPH
    ]
    assert [paragraph.content for paragraph in paragraphs] == [
        "Premier paragraphe\nDeuxieme ligne",
        "Paragraphe separe",
    ]
    assert all(paragraph.confidence for paragraph in paragraphs)
    assert all(paragraph.evidence for paragraph in paragraphs)


def test_pdf_headings_and_subheadings_use_font_size_heuristics(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(
        _pdf_text("Titre principal", 72, 740, size=18)
        + _pdf_text("Sous-titre", 72, 710, size=14)
        + _pdf_text("Le corps du document est ici.", 72, 686)
        + _pdf_text("Fin.", 72, 670)
    )

    _, document = _pdf_document(tmp_path, builder)

    headings = [
        element
        for element in document.elements
        if element.element_type == DocumentElementType.HEADING
    ]
    assert [(heading.content, heading.level) for heading in headings] == [
        ("Titre principal", 1),
        ("Sous-titre", 2),
    ]
    for heading in headings:
        assert heading.recognition == RecognitionType.HEURISTIC
        assert heading.confidence is not None and heading.evidence
        assert heading.provenance.value("font_size_ratio") is not None
    assert "Fin." not in "".join(heading.content for heading in headings)


def test_pdf_list_markers_reconstruct_list_items(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(
        _pdf_text("\u2022 Premier element", 72, 700)
        + _pdf_text("\u2022 Deuxieme element", 72, 686)
        + _pdf_text("1) Troisieme element", 72, 672)
    )

    _, document = _pdf_document(tmp_path, builder)

    listed = next(
        element
        for element in document.elements
        if element.element_type == DocumentElementType.LIST
    )
    items = [
        element
        for element in document.elements
        if element.element_type == DocumentElementType.LIST_ITEM
    ]
    assert listed.provenance.value("item_count") == 3
    assert [item.content for item in items] == [
        "\u2022 Premier element",
        "\u2022 Deuxieme element",
        "1) Troisieme element",
    ]
    assert all(item.level == 1 for item in items)
    assert all(item.parent_id == listed.element_id for item in items)
    assert listed.recognition == RecognitionType.HEURISTIC
    assert listed.confidence is not None and listed.evidence


def test_pdf_two_columns_are_not_merged_into_one_paragraph(tmp_path):
    left = (
        "Premiere colonne avec un long texte de paragraphe",
        "Deuxieme ligne de la colonne avec du texte long",
        "Troisieme ligne de la colonne avec du texte long",
    )
    right = (
        "Colonne de droite avec un long texte lui aussi",
        "Deuxieme ligne a droite avec un long texte",
        "Troisieme ligne a droite avec un long texte",
    )
    builder = _PdfBuilder()
    content = ""
    for row, (left_line, right_line) in enumerate(zip(left, right)):
        content += _pdf_text(left_line, 50, 700 - 14 * row)
        content += _pdf_text(right_line, 380, 700 - 14 * row)
    builder.add_page(content)

    _, document = _pdf_document(tmp_path, builder)

    assert document.text.index(left[0]) < document.text.index(right[0])
    assert document.text.index(left[2]) < document.text.index(right[0])
    assert document.text.count(left[1]) == 1
    assert document.text.count(right[1]) == 1
    page_element = next(
        element
        for element in document.elements
        if element.element_type == DocumentElementType.OTHER
    )
    assert page_element.provenance.value("column_count") == 2
    assert (
        page_element.provenance.value("reading_order")
        == "columns_left_to_right"
    )
    assert "structure_fallback" not in dict(page_element.provenance.metadata)


def test_pdf_tab_separated_table_keeps_table_rows_and_cells(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(
        _pdf_text("Nom\tValeur", 72, 700)
        + _pdf_text("Dose\t5 mg", 72, 684)
    )

    _, document = _pdf_document(tmp_path, builder)

    assert document.text == "Nom\tValeur\nDose\t5 mg"
    table = next(
        element
        for element in document.elements
        if element.element_type == DocumentElementType.TABLE
    )
    rows = [
        element
        for element in document.elements
        if element.element_type == DocumentElementType.ROW
    ]
    cells = [
        element
        for element in document.elements
        if element.element_type == DocumentElementType.CELL
    ]
    assert table.provenance.value("table_source") == "tab_separator"
    assert table.provenance.value("row_count") == 2
    assert table.provenance.value("column_count") == 2
    assert [cell.content for cell in cells] == [
        "Nom",
        "Valeur",
        "Dose",
        "5 mg",
    ]
    assert all(row.parent_id == table.element_id for row in rows)
    prepared = PreparationManager().prepare(document, "pdf")
    assert prepared.prepared_analysis.table_count == 1
    assert prepared.validation.valid


def test_pdf_table_without_tabs_uses_repeated_column_positions(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(
        "BT /F1 10 Tf 72 700 Td (Nom) Tj 128 0 Td (Valeur) Tj ET\n"
        "BT /F1 10 Tf 72 684 Td (Dose) Tj 128 0 Td (5 mg) Tj ET\n"
    )

    _, document = _pdf_document(tmp_path, builder)

    assert document.text == "Nom\tValeur\nDose\t5 mg"
    table = next(
        element
        for element in document.elements
        if element.element_type == DocumentElementType.TABLE
    )
    assert table.provenance.value("table_source") == "layout_alignment"
    assert table.provenance.value("row_count") == 2
    assert table.provenance.value("column_count") == 2
    assert table.recognition == RecognitionType.HEURISTIC
    assert table.confidence == 0.62
    assert table.uncertain
    assert "pdf_repeated_column_positions" in table.evidence
    assert [
        element.content
        for element in document.elements
        if element.element_type == DocumentElementType.CELL
    ] == ["Nom", "Valeur", "Dose", "5 mg"]
    prepared = PreparationManager().prepare(document, "pdf")
    assert prepared.prepared_analysis.table_count == 1
    assert prepared.validation.valid


def test_pdf_page_with_image_and_text_reports_image_without_ocr(tmp_path):
    builder = _PdfBuilder()
    image_id = builder.add_object(
        b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 "
        b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length 3 "
        b">>\nstream\n\xff\x00\x00\nendstream"
    )
    builder.add_page(
        _pdf_text("Legende de la figure", 72, 700)
        + "q 10 0 0 10 72 600 cm /Im0 Do Q\n",
        resources=(
            f"/Font << /F1 {builder.font_id} 0 R >> "
            f"/XObject << /Im0 {image_id} 0 R >>"
        ),
    )

    _, document = _pdf_document(tmp_path, builder)

    assert document.text == "Legende de la figure"
    page_element = next(
        element
        for element in document.elements
        if element.element_type == DocumentElementType.OTHER
    )
    assert page_element.provenance.value("image_count") == 1
    assert "Im0" in str(page_element.provenance.value("image_names"))
    details = str(page_element.provenance.value("image_details"))
    assert "Im0" in details and "Width=1" in details
    assert document.provenance.value("pages_with_images") == 1
    assert document.provenance.value("ocr_required_pages") is None
    assert document.provenance.value("ocr_available") is False


def test_pdf_image_only_page_is_reported_and_remaining_text_is_kept(tmp_path):
    builder = _PdfBuilder()
    image_id = builder.add_object(
        b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 "
        b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length 3 "
        b">>\nstream\n\xff\x00\x00\nendstream"
    )
    builder.add_page(
        "q 1 0 0 1 0 0 cm /Im0 Do Q\n",
        resources=f"/XObject << /Im0 {image_id} 0 R >>",
    )
    builder.add_page(_pdf_text("Deuxieme page textuelle", 72, 700))

    _, document = _pdf_document(tmp_path, builder)

    assert document.text.endswith("Deuxieme page textuelle")
    first_page = next(
        element
        for element in document.elements
        if element.element_type == DocumentElementType.OTHER
        and element.provenance.value("page_number") == 1
    )
    assert first_page.content == ""
    assert "pdf_image_only_page" in first_page.evidence
    assert document.provenance.value("ocr_required_pages") == "1"
    assert document.provenance.value("pages_without_text") == 1


def test_pdf_bookmarks_are_preserved_with_their_target_pages(tmp_path):
    builder = _PdfBuilder()
    first_page = builder.add_page(_pdf_text("Page un", 72, 700))
    second_page = builder.add_page(_pdf_text("Page deux", 72, 700))
    chapter_one = builder.add_object(b"null")
    chapter_two = builder.add_object(b"null")
    outline_root = builder.add_object(b"null")
    builder.objects[chapter_one] = (
        f"<< /Title (Chapitre 1) /Parent {outline_root} 0 R "
        f"/Next {chapter_two} 0 R /Dest [{first_page} 0 R /Fit] >>"
    ).encode("cp1252")
    builder.objects[chapter_two] = (
        f"<< /Title (Chapitre 2) /Parent {outline_root} 0 R "
        f"/Prev {chapter_one} 0 R /Dest [{second_page} 0 R /Fit] >>"
    ).encode("cp1252")
    builder.objects[outline_root] = (
        f"<< /Type /Outlines /First {chapter_one} 0 R "
        f"/Last {chapter_two} 0 R /Count 2 >>"
    ).encode("cp1252")
    builder.catalog_extra = f"/Outlines {outline_root} 0 R"

    _, document = _pdf_document(tmp_path, builder)

    entries = [
        value
        for key, value in document.provenance.metadata
        if key == "pdf_outline_entry"
    ]
    assert document.provenance.value("pdf_outline_count") == 2
    assert entries == [
        "1|Chapitre 1|1",
        "1|Chapitre 2|2",
    ]


def test_pdf_link_annotation_maps_to_real_text_span(tmp_path):
    builder = _PdfBuilder()
    annotation = builder.add_object(b"null")
    page = builder.add_page(
        _pdf_text("Voir le site officiel", 72, 700),
        extra=f"/Annots [{annotation} 0 R]",
    )
    builder.objects[annotation] = (
        f"<< /Type /Annot /Subtype /Link /Rect [70 695 200 712] "
        f"/P {page} 0 R /Border [0 0 0] "
        "/A << /S /URI /URI (https://example.org) >> >>"
    ).encode("cp1252")

    _, document = _pdf_document(tmp_path, builder)

    link = next(
        element
        for element in document.elements
        if "pdf_link_annotation_geometry" in element.evidence
    )
    assert link.content == "Voir le site officiel"
    assert link.provenance.value("pdf_link_uri") == "https://example.org"
    assert link.recognition == RecognitionType.HEURISTIC
    assert link.confidence is not None
    assert document.provenance.value("pdf_link_count") == 1
    assert document.provenance.value("pdf_annotation_types") == "Link:1"


def test_pdf_non_link_annotations_are_reported_but_not_extracted_as_text(
    tmp_path,
):
    builder = _PdfBuilder()
    annotation = builder.add_object(b"null")
    page = builder.add_page(
        _pdf_text("Page annotee", 72, 700),
        extra=f"/Annots [{annotation} 0 R]",
    )
    builder.objects[annotation] = (
        f"<< /Type /Annot /Subtype /Text /Rect [70 695 90 715] "
        f"/P {page} 0 R /Contents (Commentaire de lecture) >>"
    ).encode("cp1252")

    _, document = _pdf_document(tmp_path, builder)

    assert document.text == "Page annotee"
    assert document.provenance.value("pdf_annotation_count") == 1
    assert document.provenance.value("pdf_annotation_types") == "Text:1"
    page_element = next(
        element
        for element in document.elements
        if element.element_type == DocumentElementType.OTHER
    )
    assert page_element.provenance.value("annotation_types") == "Text:1"
    assert not any(
        "pdf_link_annotation_geometry" in element.evidence
        for element in document.elements
    )


def test_pdf_form_fields_are_reported_without_polluting_page_text(tmp_path):
    builder = _PdfBuilder()
    field = builder.add_object(b"null")
    page = builder.add_page(
        _pdf_text("Formulaire medical", 72, 700),
        extra=f"/Annots [{field} 0 R]",
    )
    builder.objects[field] = (
        f"<< /Type /Annot /Subtype /Widget /FT /Tx /T (Nom) /V (Jean) "
        f"/Rect [72 500 200 520] /P {page} 0 R >>"
    ).encode("cp1252")
    builder.catalog_extra = f"/AcroForm << /Fields [{field} 0 R] >>"

    _, document = _pdf_document(tmp_path, builder)

    assert document.text == "Formulaire medical"
    assert document.provenance.value("pdf_form_field_count") == 1
    assert document.provenance.value("pdf_form_field:Nom") == "Tx|Jean"
    assert "Jean" not in document.text


def test_pdf_attachments_are_listed_with_their_sizes(tmp_path):
    builder = _PdfBuilder()
    payload = b"piece jointe"
    stream = builder.add_object(
        b"<< /Type /EmbeddedFile /Length "
        + str(len(payload)).encode("ascii")
        + b" >>\nstream\n"
        + payload
        + b"\nendstream"
    )
    spec = builder.add_object(
        (
            "<< /Type /Filespec /F (note.txt) /UF (note.txt) "
            f"/EF << /F {stream} 0 R >> >>"
        ).encode("cp1252")
    )
    builder.add_page(_pdf_text("Document avec piece jointe", 72, 700))
    builder.catalog_extra = (
        "/Names << /EmbeddedFiles << "
        f"/Names [(note.txt) {spec} 0 R] >> >>"
    )

    _, document = _pdf_document(tmp_path, builder)

    assert document.provenance.value("pdf_attachment_count") == 1
    assert document.provenance.value("pdf_attachment:note.txt") == len(payload)


def test_pdf_document_information_dictionary_is_preserved(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(_pdf_text("Contenu du rapport", 72, 700))
    builder.info_id = builder.add_object(
        b"<< /Title (Rapport PDF) /Author (Service Medical) "
        b"/Subject (Essai clinique) /Creator (Tests) >>"
    )

    _, document = _pdf_document(tmp_path, builder)

    assert document.provenance.value("pdf_title") == "Rapport PDF"
    assert document.provenance.value("pdf_author") == "Service Medical"
    assert document.provenance.value("pdf_subject") == "Essai clinique"
    assert document.provenance.value("pdf_creator") == "Tests"


def test_pdf_encrypted_with_user_password_fails_explicitly(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(_pdf_text("Contenu protege", 72, 700))
    writer = PdfWriter(clone_from=io.BytesIO(builder.build()))
    writer.encrypt(user_password="secret", owner_password="owner")
    output = io.BytesIO()
    writer.write(output)
    path = tmp_path / "protected.pdf"
    path.write_bytes(output.getvalue())

    with pytest.raises(MalformedDocumentError, match="chiffr"):
        ExtractionManager().extract(path)


def test_pdf_owner_protected_document_opens_with_empty_user_password(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(_pdf_text("Contenu accessible", 72, 700))
    writer = PdfWriter(clone_from=io.BytesIO(builder.build()))
    writer.encrypt(user_password="", owner_password="owner")
    output = io.BytesIO()
    writer.write(output)
    path = tmp_path / "owner-protected.pdf"
    path.write_bytes(output.getvalue())

    document = ExtractionManager().extract(path)

    assert document.text == "Contenu accessible"
    assert document.provenance.value("pdf_encrypted") is True
    assert document.provenance.value("pdf_decrypted_with_empty_password") is True


def test_pdf_structured_document_stays_compatible_with_preparation(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(
        _pdf_text("Notice du medicament", 72, 740, size=18)
        + _pdf_text("Posologie", 72, 706, size=14)
        + _pdf_text("Le traitement se prend chaque matin.", 72, 680)
        + _pdf_text("\u2022 Une dose le matin", 72, 656)
        + _pdf_text("\u2022 Une dose le soir", 72, 642)
        + _pdf_text("Nom\tValeur", 72, 600)
        + _pdf_text("Dose\t5 mg", 72, 584)
    )

    _, document = _pdf_document(tmp_path, builder)
    prepared = PreparationManager().prepare(document, "pdf")

    assert prepared.original_extracted_content == document.text
    assert prepared.validation.valid
    assert prepared.validation.transformations_verified
    assert prepared.validation.structures_preserved
    assert prepared.prepared_analysis.heading_count == 2
    assert prepared.prepared_analysis.list_item_count == 2
    assert prepared.prepared_analysis.table_count == 1


def test_pdf_caption_prefix_is_detected_as_caption(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(
        _pdf_text("Description du dispositif", 72, 700)
        + _pdf_text("Figure 1 : Schema du dispositif", 72, 684)
    )

    _, document = _pdf_document(tmp_path, builder)

    caption = next(
        element
        for element in document.elements
        if element.element_type == DocumentElementType.CAPTION
    )
    assert caption.content == "Figure 1 : Schema du dispositif"
    assert caption.recognition == RecognitionType.HEURISTIC
    assert caption.confidence == 0.55
    assert "pdf_caption_prefix" in caption.evidence


def test_pdf_tagged_pdf_is_reported_as_such_without_text_duplication(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(
        _pdf_text("Introduction", 72, 700, size=14)
        + _pdf_text("Texte du paragraphe.", 72, 680)
    )
    structure = builder.add_object(b"null")
    heading = builder.add_object(b"null")
    paragraph = builder.add_object(b"null")
    builder.objects[heading] = (
        f"<< /Type /StructElem /S /H1 /P {structure} 0 R >>"
    ).encode("cp1252")
    builder.objects[paragraph] = (
        f"<< /Type /StructElem /S /P /P {structure} 0 R >>"
    ).encode("cp1252")
    builder.objects[structure] = (
        f"<< /Type /StructTreeRoot /K [{heading} 0 R {paragraph} 0 R] >>"
    ).encode("cp1252")
    builder.catalog_extra = (
        f"/MarkInfo << /Marked true >> /StructTreeRoot {structure} 0 R"
    )

    _, document = _pdf_document(tmp_path, builder)

    assert document.text.count("Introduction") == 1
    assert document.provenance.value("pdf_tagged") is True
    assert document.provenance.value("pdf_structure_tree_present") is True
    assert document.provenance.value("pdf_structure_roles") == "H1:1,P:1"


def test_pdf_without_pages_fails_explicitly(tmp_path):
    builder = _PdfBuilder()
    path = tmp_path / "empty.pdf"
    path.write_bytes(builder.build())

    with pytest.raises(NoExtractableContentError):
        ExtractionManager().extract(path)


def test_pdf_preserves_accented_and_special_characters(tmp_path):
    builder = _PdfBuilder()
    builder.add_page(
        _pdf_text("Caf\u00e9 \u2014 dose : 5 mg", 72, 700)
        + _pdf_text("\u2022 R\u00e9action l\u00e9g\u00e8re", 72, 684)
    )

    _, document = _pdf_document(tmp_path, builder)

    assert "Caf\u00e9 \u2014 dose : 5 mg" in document.text
    assert "R\u00e9action l\u00e9g\u00e8re" in document.text
    prepared = PreparationManager().prepare(document, "pdf")
    assert prepared.validation.valid


def test_json_retains_duplicate_keys_and_number_lexical_forms(tmp_path):
    source = '{\n  "amount": 1.00,\n  "amount": 2\n}\n'
    path = tmp_path / "duplicate-keys.json"
    path.write_text(source, encoding="utf-8")

    document = ExtractionManager().extract(path)

    assert document.text == source


def test_xml_extracts_element_text_without_inserting_markup(tmp_path):
    path = tmp_path / "plain-content.xml"
    path.write_text(
        "<root><title>Heading</title><p>Body text</p></root>",
        encoding="utf-8",
    )

    document = ExtractionManager().extract(path)

    assert document.text == "Heading\n\nBody text"


def test_xml_retains_attribute_only_values_without_tag_markup(tmp_path):
    path = tmp_path / "attribute-only.xml"
    path.write_text('<root><item id="42"/></root>', encoding="utf-8")

    document = ExtractionManager().extract(path)

    assert document.text.strip() == 'id="42"'
    assert "item" not in document.text


def test_odt_does_not_extract_text_outside_the_document_body(tmp_path):
    path = tmp_path / "metadata-only.odt"
    content = b"""<?xml version="1.0" encoding="UTF-8"?>
<office:document-content
 xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
  <office:meta><text:p>Metadata only</text:p></office:meta>
  <office:body><office:text/></office:body>
</office:document-content>"""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("content.xml", content)

    with pytest.raises(NoExtractableContentError):
        ExtractionManager().extract(path)


def test_rtf_table_cells_are_not_concatenated(tmp_path):
    path = tmp_path / "table.rtf"
    path.write_bytes(
        b"{\\rtf1\\ansi\\intbl Name\\cell Value\\cell\\row "
        b"\\intbl Dose\\cell 5 mg\\cell\\row}"
    )

    document = ExtractionManager().extract(path)

    assert document.text == "Name\tValue\nDose\t5 mg\n"


def test_rtf_preserves_windows_codepage_unicode_and_surrogate_pairs(tmp_path):
    path = tmp_path / "unicode.rtf"
    path.write_bytes(
        b"{\\rtf1\\ansi\\ansicpg1252 Caf\xe9\\par "
        b"\\u233? \\u-10179?\\u-8704?}"
    )

    document = ExtractionManager().extract(path)

    assert "Café" in document.text
    assert "é 😀" in document.text


def test_rtf_skips_binary_payloads_inside_ignored_groups(tmp_path):
    path = tmp_path / "embedded-image.rtf"
    path.write_bytes(b"{\\rtf1 visible{\\pict\\bin1 }hidden}after}")

    document = ExtractionManager().extract(path)

    assert document.text == "visibleafter"


@pytest.mark.parametrize(
    ("filename", "source"),
    [
        ("broken.json", b"{invalid"),
        ("broken.csv", b'one,"two'),
        ("broken.xml", b"<root>"),
        ("broken.docx", b"not a zip"),
        ("broken.odt", b"not a zip"),
        ("broken.rtf", b"{\\rtf1 unclosed"),
        ("bad-binary.rtf", b"{\\rtf1\\bin-1 invalid}"),
        ("broken.pdf", b"%PDF-1.4\n%%EOF\n"),
    ],
)
def test_malformed_documents_raise_extraction_errors(
    tmp_path,
    filename,
    source,
):
    path = tmp_path / filename
    path.write_bytes(source)

    with pytest.raises(MalformedDocumentError):
        ExtractionManager().extract(path)


def test_empty_text_document_is_not_reported_as_success(tmp_path):
    path = tmp_path / "empty.txt"
    path.write_bytes(b" \n\t")

    with pytest.raises(NoExtractableContentError):
        ExtractionManager().extract(path)


def test_invalid_utf8_text_and_unsupported_extensions_fail_explicitly(tmp_path):
    invalid_utf8 = tmp_path / "invalid.txt"
    invalid_utf8.write_bytes(b"\xff")
    unknown = tmp_path / "unknown.bin"
    unknown.write_bytes(b"content")

    with pytest.raises(MalformedDocumentError, match="UTF-8"):
        ExtractionManager().extract(invalid_utf8)
    with pytest.raises(ValueError, match="extracteur"):
        ExtractionManager().extract(unknown)


def test_cleaner_accepts_every_ingestion_extension():
    cleaner = FormatCleaner()

    for extension in DEFAULT_ALLOWED_EXTENSIONS:
        assert cleaner.clean("prepared content", extension).text == "prepared content"


def test_registered_extractors_match_ingestion_default_extensions():
    assert ExtractionManager().supported_extensions == DEFAULT_ALLOWED_EXTENSIONS

def _xlsx_bytes():
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Notes"

    worksheet.append(["Élève", "Matière", "Trimestre", "Note"])
    worksheet.append(["Ahmed", "Mathématiques", "T1", 15])
    worksheet.append(["Sarah", "Mathématiques", "T1", None])
    worksheet.append(["Karim", "Physique", "T1", 12])

    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


def _extract_xlsx(tmp_path, content=None):
    path = tmp_path / "notes.xlsx"
    path.write_bytes(content if content is not None else _xlsx_bytes())
    return ExtractionManager().extract(path)


def _find_xlsx_cell(document, coordinate):
    return next(
        element
        for element in document.elements
        if element.element_type.value == "cell"
        and element.provenance.value("cell_coordinate") == coordinate
    )


def test_xlsx_preserves_cell_values_coordinates_and_headers(tmp_path):
    document = _extract_xlsx(tmp_path)

    note = _find_xlsx_cell(document, "D2")

    assert note.content == "15"
    assert note.provenance.value("sheet_name") == "Notes"
    assert note.provenance.value("row_index") == 2
    assert note.provenance.value("column_index") == 4
    assert note.provenance.value("header") == "Note"
    assert note.provenance.value("header_coordinate") == "D1"


def test_xlsx_preserves_significant_empty_cells(tmp_path):
    document = _extract_xlsx(tmp_path)

    missing_note = _find_xlsx_cell(document, "D3")

    assert missing_note.content == ""
    assert missing_note.provenance.value("cell_state") == "empty"
    assert missing_note.provenance.value("header") == "Note"
    assert missing_note.provenance.value("header_coordinate") == "D1"


def test_xlsx_preserves_row_context(tmp_path):
    document = _extract_xlsx(tmp_path)

    note = _find_xlsx_cell(document, "D2")
    row_context = note.provenance.value("row_context")

    assert isinstance(row_context, str)
    assert "Ahmed" in row_context
    assert "Mathématiques" in row_context
    assert "T1" in row_context
    assert "15" in row_context


def test_xlsx_preserves_formula_separately_from_cached_value(tmp_path):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Calculs"

    worksheet.append(["Valeur", "Double"])
    worksheet.append([10, "=A2*2"])

    output = io.BytesIO()
    workbook.save(output)
    workbook.close()

    document = _extract_xlsx(tmp_path, output.getvalue())

    formula_cell = _find_xlsx_cell(document, "B2")

    assert formula_cell.provenance.value("formula") == "=A2*2"
    assert formula_cell.provenance.value("cell_state") == "formula"
    assert formula_cell.provenance.value("cached_value") is None

def _find_xlsx_cell_for_sheet(document, coordinate, sheet_name):
    return next(
        element
        for element in document.elements
        if (
            element.element_type.value == "cell"
            and element.provenance.value("cell_coordinate") == coordinate
            and element.provenance.value("sheet_name") == sheet_name
        )
    )


def _inject_cached_formula_value(content, coordinate, cached_value):
    namespace = (
        "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    )

    with zipfile.ZipFile(io.BytesIO(content), "r") as archive:
        entries = {
            info.filename: archive.read(info.filename)
            for info in archive.infolist()
        }

    worksheet_path = "xl/worksheets/sheet1.xml"
    root = ET.fromstring(entries[worksheet_path])

    cell = root.find(
        f".//{{{namespace}}}c[@r='{coordinate}']"
    )
    assert cell is not None

    value_node = cell.find(f"{{{namespace}}}v")

    if value_node is None:
        value_node = ET.SubElement(
            cell,
            f"{{{namespace}}}v",
        )

    value_node.text = str(cached_value)

    entries[worksheet_path] = ET.tostring(
        root,
        encoding="utf-8",
        xml_declaration=True,
    )

    output = io.BytesIO()

    with zipfile.ZipFile(
        output,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as archive:
        for filename, data in entries.items():
            archive.writestr(filename, data)

    return output.getvalue()


def test_xlsx_recognizes_explicit_excel_table(tmp_path):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Notes"

    worksheet.append(["Élève", "Matière", "Trimestre", "Note"])
    worksheet.append(["Ahmed", "Mathématiques", "T1", 15])
    worksheet.append(["Sarah", "Physique", "T1", 12])

    worksheet.add_table(
        Table(
            displayName="StudentGrades",
            ref="A1:D3",
        )
    )

    output = io.BytesIO()
    workbook.save(output)
    workbook.close()

    document = _extract_xlsx(tmp_path, output.getvalue())

    table = next(
        element
        for element in document.elements
        if element.element_type.value == "table"
        and element.provenance.value("table_name") == "StudentGrades"
    )

    assert table.provenance.value("table_ref") == "A1:D3"
    assert table.provenance.value("structure_recognition") == "explicit"


def test_xlsx_does_not_create_unexpected_empty_cells(tmp_path):
    workbook = Workbook()
    worksheet = workbook.active

    worksheet["A1"] = "Titre"
    worksheet["C3"] = "Valeur"

    output = io.BytesIO()
    workbook.save(output)
    workbook.close()

    document = _extract_xlsx(tmp_path, output.getvalue())

    coordinates = {
        element.provenance.value("cell_coordinate")
        for element in document.elements
        if element.element_type.value == "cell"
    }

    assert coordinates == {"A1", "C3"}


def test_xlsx_preserves_merged_cell_reference(tmp_path):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Rapport"

    worksheet.merge_cells("A1:B1")
    worksheet["A1"] = "Résultats trimestriels"
    worksheet["A3"] = "Note"

    output = io.BytesIO()
    workbook.save(output)
    workbook.close()

    document = _extract_xlsx(tmp_path, output.getvalue())

    anchor = _find_xlsx_cell_for_sheet(
        document,
        "A1",
        "Rapport",
    )

    assert anchor.content == "Résultats trimestriels"
    assert anchor.provenance.value("merged_range") == "A1:B1"

    assert not any(
        element.element_type.value == "cell"
        and element.provenance.value("cell_coordinate") == "B1"
        for element in document.elements
    )


def test_xlsx_extracts_visible_and_hidden_sheets(tmp_path):
    workbook = Workbook()

    visible = workbook.active
    visible.title = "Visible"
    visible["A1"] = "Donnée visible"

    hidden = workbook.create_sheet("Archive")
    hidden["A1"] = "Donnée archivée"
    hidden.sheet_state = "hidden"

    output = io.BytesIO()
    workbook.save(output)
    workbook.close()

    document = _extract_xlsx(tmp_path, output.getvalue())

    visible_cell = _find_xlsx_cell_for_sheet(
        document,
        "A1",
        "Visible",
    )

    hidden_cell = _find_xlsx_cell_for_sheet(
        document,
        "A1",
        "Archive",
    )

    assert visible_cell.content == "Donnée visible"
    assert hidden_cell.content == "Donnée archivée"
    assert document.provenance.value("sheet_count") == 2
    assert document.provenance.value("hidden_sheet_count") == 1


def test_xlsx_preserves_available_cached_formula_value(tmp_path):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Calculs"

    worksheet.append(["Valeur", "Double"])
    worksheet.append([10, "=A2*2"])

    output = io.BytesIO()
    workbook.save(output)
    workbook.close()

    content = _inject_cached_formula_value(
        output.getvalue(),
        "B2",
        20,
    )

    document = _extract_xlsx(tmp_path, content)

    formula_cell = _find_xlsx_cell_for_sheet(
        document,
        "B2",
        "Calculs",
    )

    assert formula_cell.content == "=A2*2"
    assert formula_cell.provenance.value("formula") == "=A2*2"
    assert formula_cell.provenance.value("cached_value") == "20"
    assert formula_cell.provenance.value("cell_state") == "formula"
