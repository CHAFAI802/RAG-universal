"""Intégration réelle Extraction → Preparation → Chunking (contrat 13.12)."""

from __future__ import annotations

import io
import zipfile

import pytest

from app.modules.chunking.manager import ChunkingManager
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.extraction.manager import ExtractionManager
from app.modules.preparation.manager import PreparationManager


class _PdfBuilder:
    """Générateur PDF minimal et déterministe pour les fixtures."""

    def __init__(self, *, width=612, height=792, font="/Helvetica"):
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

    def add_object(self, body: bytes) -> int:
        self.objects.append(body)
        return len(self.objects) - 1

    def add_page(self, content: str, *, resources=None) -> int:
        page_id = len(self.objects)
        self.objects.append(None)
        if resources is None:
            resources = f"/Font << /F1 {self.font_id} 0 R >>"
        self.pages.append((page_id, content, resources, ""))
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
        self.objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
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
        output.extend(
            f"trailer\n<< /Size {len(self.objects)} /Root 1 0 R >>\n".encode(
                "ascii"
            )
        )
        output.extend(f"startxref\n{xref_offset}\n%%EOF\n".encode("ascii"))
        return bytes(output)


def _pdf_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _pdf_text(text: str, x: int, y: int, *, size: int = 10) -> str:
    return f"BT /F1 {size} Tf {x} {y} Td ({_pdf_escape(text)}) Tj ET\n"


def _pdf_bytes(*page_texts: str) -> bytes:
    builder = _PdfBuilder()
    for page_text in page_texts:
        builder.add_page(_pdf_text(page_text, 72, 720, size=12))
    return builder.build()


def _docx_bytes() -> bytes:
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
    <w:p><w:r><w:t>Paragraph body with dose 5 mg.</w:t></w:r></w:p>
    <w:tbl><w:tr>
      <w:tc><w:p><w:r><w:t>Dose</w:t></w:r></w:p></w:tc>
      <w:tc><w:p><w:r><w:t>5 mg</w:t></w:r></w:p></w:tc>
    </w:tr><w:tr>
      <w:tc><w:p><w:r><w:t>Duree</w:t></w:r></w:p></w:tc>
      <w:tc><w:p><w:r><w:t>7 jours</w:t></w:r></w:p></w:tc>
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


SIMPLE_FIXTURES = [
    ("txt", b"Title\n\nBody: 5 mg\n\nSecond paragraph.", ("Body: 5 mg",)),
    (
        "md",
        b"# Heading\n\nBody: 5 mg\n\n## Subheading\n\n- item one\n- item two",
        ("# Heading", "## Subheading", "item one"),
    ),
    (
        "csv",
        b"\xef\xbb\xbfName,Value\nDose,5 mg\nDur\xc3\xa9e,7 jours\n",
        ("Dose\t5 mg",),
    ),
    (
        "json",
        b'\xef\xbb\xbf{"name":"caf\xc3\xa9","dose":"5 mg","items":["un","deux"]}',
        ("café", "5 mg"),
    ),
    (
        "html",
        b"\xef\xbb\xbf<h1>Title</h1><h2>Part</h2><p>Body: 5 mg</p>"
        b"<table><tr><td>Name</td><td>Value</td></tr>"
        b"<tr><td>Dose</td><td>5 mg</td></tr></table>"
        b"<img alt='Diagram description'>",
        ("# Title", "Body: 5 mg", "Name\tValue"),
    ),
]


def run_pipeline(tmp_path, filename: str, payload: bytes):
    path = tmp_path / filename
    path.write_bytes(payload)
    document = ExtractionManager().extract(path)
    prepared = PreparationManager().prepare(
        document, document.source_format or ""
    )
    normalized = prepared.normalized_document
    chunk_set = ChunkingManager().chunk(
        normalized, configuration=ChunkingConfiguration(max_characters=80)
    )
    return document, prepared, normalized, chunk_set


def assert_chunking_contract(normalized, chunk_set) -> None:
    assert chunk_set.validation_report.valid is True
    assert chunk_set.input_sha256
    assert chunk_set.input_representation_sha256
    assert chunk_set.input_character_count == len(normalized.text)
    assert "".join(chunk.content for chunk in chunk_set.chunks) == normalized.text
    cursor = 0
    for chunk in chunk_set.chunks:
        assert chunk.start == cursor
        assert chunk.content == normalized.text[chunk.start : chunk.end]
        assert chunk.character_count == len(chunk.content)
        cursor = chunk.end
    assert cursor == len(normalized.text)


@pytest.mark.parametrize(("extension", "payload", "expected"), SIMPLE_FIXTURES)
def test_pipeline_for_text_and_markup_formats(
    tmp_path, extension, payload, expected
):
    document, prepared, normalized, chunk_set = run_pipeline(
        tmp_path, f"source.{extension}", payload
    )
    assert all(value in document.text for value in expected)
    assert prepared.validation.valid
    assert_chunking_contract(normalized, chunk_set)


def test_pipeline_docx_with_headings_paragraph_and_table(tmp_path):
    document, prepared, normalized, chunk_set = run_pipeline(
        tmp_path, "source.docx", _docx_bytes()
    )
    assert "# Document heading" in document.text
    assert "Dose\t5 mg" in document.text
    assert prepared.validation.valid
    assert_chunking_contract(normalized, chunk_set)
    assert any(
        element.element_type.value == "table" for element in normalized.elements
    )


def test_pipeline_pdf_with_page_boundaries(tmp_path):
    document, prepared, normalized, chunk_set = run_pipeline(
        tmp_path, "source.pdf", _pdf_bytes("First page", "Second page")
    )
    assert "First page" in document.text
    assert "Second page" in document.text
    assert prepared.validation.valid
    assert_chunking_contract(normalized, chunk_set)
    assert any(
        element.element_type.value == "page_break"
        for element in normalized.elements
    )


def test_pipeline_is_reproducible(tmp_path):
    path = tmp_path / "source.md"
    path.write_bytes(
        b"# Heading\n\nBody: 5 mg\n\n## Subheading\n\nText after subheading."
    )

    def snapshot():
        document = ExtractionManager().extract(path)
        prepared = PreparationManager().prepare(
            document, document.source_format or ""
        )
        normalized = prepared.normalized_document
        chunk_set = ChunkingManager().chunk(
            normalized, configuration=ChunkingConfiguration(max_characters=20)
        )
        return [
            (
                chunk.start,
                chunk.end,
                chunk.content,
                tuple(
                    (span.start, span.end, span.origin)
                    for span in chunk.content_spans
                ),
            )
            for chunk in chunk_set.chunks
        ]

    assert snapshot() == snapshot()
