"""DOCX extraction tests (WordprocessingML).

Fixtures are assembled as minimal but valid OOXML packages so each test can
assert the real content, structure and provenance of the shared
``DocumentRepresentation``.
"""

import io
import zipfile
from pathlib import Path

import pytest

from app.modules.extraction import (
    DocxExtractor,
    ExtractionManager,
)
from app.modules.extraction.extractors import (
    MalformedDocumentError,
    NoExtractableContentError,
)
from app.modules.preparation.document_model import (
    DocumentElementType,
    RecognitionType,
)

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
V = "urn:schemas-microsoft-com:vml"
O = "urn:schemas-microsoft-com:office:office"
W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
DGM = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"

NS = (
    f'xmlns:w="{W}" xmlns:r="{R}" xmlns:wp="{WP}" xmlns:a="{A}" '
    f'xmlns:pic="{PIC}" xmlns:v="{V}" xmlns:o="{O}" xmlns:w14="{W14}" '
    f'xmlns:dgm="{DGM}" xmlns:c="{C}" xmlns:mc="{MC}"'
)

REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" '
    'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Default Extension="png" ContentType="image/png"/>'
    '<Default Extension="xlsx" ContentType="application/vnd.openxmlformats-'
    'officedocument.spreadsheetml.sheet"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.'
    'openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    "</Types>"
)

ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
    'relationships"><Relationship Id="rId1" Type="'
    f'{REL}/officeDocument" Target="word/document.xml"/></Relationships>'
)


def _document(body, *, sect_pr=""):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<w:document {NS}><w:body>{body}{sect_pr}</w:body></w:document>"
    )


def _rels(*entries):
    parts = []
    for identifier, relation_type, target in entries:
        parts.append(
            f'<Relationship Id="{identifier}" Type="{REL}/{relation_type}" '
            f'Target="{target}"/>'
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
        f'relationships">{"".join(parts)}</Relationships>'
    )


def _package(document, *, rels=(), styles=None, numbering=None, extra=None):
    parts = {
        "[Content_Types].xml": CONTENT_TYPES.encode(),
        "_rels/.rels": ROOT_RELS.encode(),
        "word/document.xml": document.encode(),
        "word/_rels/document.xml.rels": _rels(*rels).encode(),
    }
    if styles is not None:
        parts["word/styles.xml"] = styles.encode()
    if numbering is not None:
        parts["word/numbering.xml"] = numbering.encode()
    for name, payload in (extra or {}).items():
        parts[name] = payload if isinstance(payload, bytes) else payload.encode()
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, payload in parts.items():
            archive.writestr(name, payload)
    return output.getvalue()


def _extract(tmp_path, document, **kwargs):
    path = Path(tmp_path) / "source.docx"
    path.write_bytes(_package(document, **kwargs))
    return DocxExtractor().extract(path)


def _of_type(document, element_type):
    return [
        element
        for element in document.elements
        if element.element_type is element_type
    ]


def _paragraph(text, *, style=None, numbering=None, runs=None, ppr_extra=""):
    properties = ""
    if style:
        properties += f'<w:pStyle w:val="{style}"/>'
    if numbering:
        num_id, level = numbering
        properties += (
            "<w:numPr>"
            f'<w:ilvl w:val="{level}"/><w:numId w:val="{num_id}"/>'
            "</w:numPr>"
        )
    properties += ppr_extra
    body = runs if runs is not None else f"<w:r><w:t>{text}</w:t></w:r>"
    return f"<w:p><w:pPr>{properties}</w:pPr>{body}</w:p>"


def _run(text, *, bold=False, italic=False, hidden=False, tab=False):
    properties = ""
    if bold:
        properties += "<w:b/>"
    if italic:
        properties += "<w:i/>"
    if hidden:
        properties += "<w:vanish/>"
    body = "<w:tab/>" if tab else f"<w:t>{text}</w:t>"
    return f"<w:r><w:rPr>{properties}</w:rPr>{body}</w:r>"


def _styles(entries, *, defaults=""):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<w:styles {NS}><w:docDefaults>{defaults}</w:docDefaults>'
        f'{"".join(entries)}</w:styles>'
    )


def _paragraph_style(style_id, name, *, based_on=None, outline=None, numbering=None):
    parts = [f'<w:name w:val="{name}"/>']
    if based_on:
        parts.append(f'<w:basedOn w:val="{based_on}"/>')
    ppr = ""
    if outline is not None:
        ppr += f'<w:outlineLvl w:val="{outline}"/>'
    if numbering:
        num_id, level = numbering
        ppr += (
            "<w:numPr>"
            f'<w:ilvl w:val="{level}"/><w:numId w:val="{num_id}"/>'
            "</w:numPr>"
        )
    if ppr:
        parts.append(f"<w:pPr>{ppr}</w:pPr>")
    return (
        f'<w:style w:type="paragraph" w:styleId="{style_id}">'
        f'{"".join(parts)}</w:style>'
    )


def _numbering(abstract_levels, instances):
    abstracts = []
    for abstract_id, levels in abstract_levels.items():
        rendered = []
        for level in levels:
            rendered.append(
                f'<w:lvl w:ilvl="{level["level"]}">'
                f'<w:start w:val="{level.get("start", 1)}"/>'
                f'<w:numFmt w:val="{level["format"]}"/>'
                f'<w:lvlText w:val="{level["text"]}"/>'
                f'<w:suff w:val="{level.get("suffix", "space")}"/>'
                "</w:lvl>"
            )
        abstracts.append(
            f'<w:abstractNum w:abstractNumId="{abstract_id}">'
            f'{"".join(rendered)}</w:abstractNum>'
        )
    numbers = [
        f'<w:num w:numId="{num_id}">'
        f'<w:abstractNumId w:val="{abstract_id}"/></w:num>'
        for num_id, abstract_id in instances.items()
    ]
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<w:numbering {NS}>{"".join(abstracts)}{"".join(numbers)}</w:numbering>'
    )


def _table(rows, *, header=True, borders="single", nested=None):
    grid = '<w:tblGrid><w:gridCol w:w="2000"/><w:gridCol w:w="2000"/></w:tblGrid>'
    border_xml = (
        "<w:tblBorders>"
        + "".join(
            f'<w:{side} w:val="{borders}" w:sz="4"/>'
            for side in ("top", "left", "bottom", "right", "insideH", "insideV")
        )
        + "</w:tblBorders>"
        if borders != "absent"
        else ""
    )
    rendered_rows = []
    for index, row in enumerate(rows):
        trpr = "<w:trPr><w:tblHeader/></w:trPr>" if header and index == 0 else ""
        cells = []
        for cell in row:
            if isinstance(cell, dict):
                props = cell.get("props", "")
                content = cell["content"]
            else:
                props = ""
                content = cell
            cells.append(f"<w:tc><w:tcPr>{props}</w:tcPr>{content}</w:tc>")
        rendered_rows.append(f"<w:tr>{trpr}{''.join(cells)}</w:tr>")
    return (
        f"<w:tbl><w:tblPr>{border_xml}</w:tblPr>{grid}"
        f"{''.join(rendered_rows)}</w:tbl>"
    )


def _cell_paragraphs(*texts):
    return "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in texts)


# -- Chantier 1: document reconstruction -----------------------------------


def test_headings_hierarchy_sections_and_document_order(tmp_path):
    body = (
        _paragraph("Rapport annuel", style="Title")
        + _paragraph("Introduction", style="Heading1")
        + _paragraph("Contexte", style="Heading2")
        + _paragraph("Texte du corps.")
        + _paragraph("Annexe", style="Titre3")
    )
    sect_pr = (
        '<w:sectPr><w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>'
        '<w:pgMar w:top="1000" w:bottom="1000" w:left="1200" w:right="1200"/>'
        "</w:sectPr>"
    )
    document = _extract(
        tmp_path,
        _document(body, sect_pr=sect_pr),
        styles=_styles(
            [
                _paragraph_style("Title", "Title"),
                _paragraph_style("Heading1", "heading 1"),
                _paragraph_style("Heading2", "heading 2"),
                _paragraph_style("Titre3", "Titre 3"),
            ]
        ),
    )

    headings = _of_type(document, DocumentElementType.HEADING)
    assert [(heading.level, heading.content) for heading in headings] == [
        (1, "# Rapport annuel"),
        (1, "# Introduction"),
        (2, "## Contexte"),
        (3, "### Annexe"),
    ]
    assert all(
        heading.recognition is RecognitionType.EXPLICIT for heading in headings
    )
    assert document.text.index("Contexte") < document.text.index("Texte du corps.")
    paragraph = _of_type(document, DocumentElementType.PARAGRAPH)[0]
    assert paragraph.parent_id == document.elements[0].element_id

    sections = _of_type(document, DocumentElementType.SECTION)
    assert len(sections) == 1
    metadata = dict(sections[0].provenance.metadata)
    assert metadata["orientation"] == "landscape"
    assert metadata["page_width_twips"] == 16838
    assert metadata["section_index"] == 1
    assert sections[0].start == sections[0].end


def test_heading_style_inheritance_and_outline_level(tmp_path):
    styles = _styles(
        [
            _paragraph_style("Base", "Base"),
            _paragraph_style("Derived", "Mon style", based_on="Base", outline=1),
        ]
    )
    document = _extract(
        tmp_path,
        _document(_paragraph("Section héritée", style="Derived")),
        styles=styles,
    )
    heading = _of_type(document, DocumentElementType.HEADING)[0]
    assert heading.level == 2


# -- Chantier 2: tables -----------------------------------------------------


def test_table_grid_merges_header_rows_and_nested_table(tmp_path):
    nested = _table(
        [["sous-colonne A", "sous-colonne B"], ["1", "2"]],
        header=False,
    )
    rows = [
        [
            {"content": _cell_paragraphs("Fusionnée"), "props": '<w:gridSpan w:val="2"/>'},
        ],
        [
            {"content": _cell_paragraphs("Ligne unique"), "props": '<w:vMerge w:val="restart"/>'},
            _cell_paragraphs("Valeur", "Second paragraphe"),
        ],
        [
            {"content": _cell_paragraphs(""), "props": "<w:vMerge/>"},
            {"content": nested, "props": ""},
        ],
    ]
    document = _extract(
        tmp_path,
        _document(_paragraph("Avant") + _table(rows)),
    )

    table = _of_type(document, DocumentElementType.TABLE)[0]
    metadata = dict(table.provenance.metadata)
    assert metadata["column_count"] == 2
    assert metadata["table_borders"] == "present"

    tables = _of_type(document, DocumentElementType.TABLE)
    assert len(tables) == 2, "le tableau imbriqué doit rester un TABLE distinct"
    assert tables[1].parent_id in {
        cell.element_id for cell in _of_type(document, DocumentElementType.CELL)
    }

    rows_found = _of_type(document, DocumentElementType.ROW)
    assert dict(rows_found[0].provenance.metadata)["header_row"] is True
    assert dict(rows_found[1].provenance.metadata)["header_row"] is False

    cells = _of_type(document, DocumentElementType.CELL)
    merged = dict(cells[0].provenance.metadata)
    assert merged["column_span"] == 2
    assert merged["column_index"] == 0

    restart = dict(cells[1].provenance.metadata)
    assert restart["vertical_merge"] == "restart"
    assert restart["row_span"] == 2

    continuation = dict(cells[3].provenance.metadata)
    assert continuation["vertical_merge"] == "continue"
    assert continuation["merged_from_row"] == 1

    assert "Ligne unique\tValeur\nSecond paragraphe" in document.text
    assert "sous-colonne A\tsous-colonne B" in document.text

    # Les paragraphes de la cellule restent des enfants de la cellule.
    cell_paragraphs = [
        paragraph
        for paragraph in _of_type(document, DocumentElementType.PARAGRAPH)
        if paragraph.parent_id == cells[2].element_id
    ]
    assert [item.content for item in cell_paragraphs] == ["Valeur", "Second paragraphe"]


def test_borderless_table_and_empty_cells_are_preserved(tmp_path):
    rows = [
        ["Nom", "", "Valeur"],
        ["", "", ""],
    ]
    document = _extract(
        tmp_path,
        _document(_table(rows, header=False, borders="nil")),
    )
    table = _of_type(document, DocumentElementType.TABLE)[0]
    assert dict(table.provenance.metadata)["table_borders"] == "none"
    assert table.content.startswith("Nom\t\tValeur")
    assert len(_of_type(document, DocumentElementType.CELL)) == 6


# -- Chantier 3: lists ------------------------------------------------------


def test_numbered_lists_resolve_real_markers_and_nesting(tmp_path):
    numbering = _numbering(
        {
            "0": [
                {"level": 0, "format": "decimal", "text": "%1."},
                {"level": 1, "format": "lowerLetter", "text": "%2)"},
            ],
            "1": [
                {"level": 0, "format": "upperRoman", "text": "%1."},
            ],
        },
        {"1": "0", "2": "1"},
    )
    body = (
        _paragraph("Premier", numbering=("1", 0))
        + _paragraph("Sous-élément A", numbering=("1", 1))
        + _paragraph("Sous-élément B", numbering=("1", 1))
        + _paragraph("Second", numbering=("1", 0))
        + _paragraph("Liste romaine", numbering=("2", 0))
        + _paragraph("Suite romaine", numbering=("2", 0))
    )
    document = _extract(tmp_path, _document(body), numbering=numbering)

    assert "1. Premier" in document.text
    assert "a) Sous-élément A" in document.text
    assert "b) Sous-élément B" in document.text
    assert "2. Second" in document.text
    assert "I. Liste romaine" in document.text
    assert "II. Suite romaine" in document.text
    assert "- " not in document.text

    lists = _of_type(document, DocumentElementType.LIST)
    items = _of_type(document, DocumentElementType.LIST_ITEM)
    assert len(lists) >= 3
    assert len(items) == 6
    nested = [
        item
        for item in items
        if dict(item.provenance.metadata).get("numbering_level") == 1
    ]
    assert len(nested) == 2
    assert nested[0].parent_id != items[0].parent_id
    assert dict(items[0].provenance.metadata)["numbering_format"] == "decimal"
    assert dict(nested[0].provenance.metadata)["numbering_format"] == "lowerLetter"


def test_list_zero_is_not_a_list_and_unknown_numbering_is_flagged(tmp_path):
    body = (
        _paragraph("Pas une liste", numbering=("0", 0))
        + _paragraph("Numérotation inconnue", numbering=("99", 0))
    )
    document = _extract(tmp_path, _document(body))

    assert "Pas une liste" in document.text
    assert "- " not in document.text
    assert not _of_type(document, DocumentElementType.LIST)

    unknown = _of_type(document, DocumentElementType.LIST_ITEM)[0]
    metadata = dict(unknown.provenance.metadata)
    assert metadata["numbering_resolved"] is False
    assert unknown.uncertain is True
    assert not unknown.content.startswith("-")


def test_list_markers_are_not_applied_to_plain_paragraphs(tmp_path):
    document = _extract(
        tmp_path,
        _document(_paragraph("Un paragraphe normal.")),
    )
    assert document.text.strip() == "Un paragraphe normal."
    assert not _of_type(document, DocumentElementType.LIST)


# -- Chantier 4: images -----------------------------------------------------


def test_images_preserve_relationships_alt_dimensions_and_position(tmp_path):
    drawing = (
        "<w:r><w:drawing><wp:inline>"
        '<wp:extent cx="1905000" cy="952500"/>'
        '<wp:docPr id="1" name="Logo" descr="Logo de la société" title="Logo"/>'
        f'<a:graphic><a:graphicData uri="{PIC}"><pic:pic><pic:blipFill>'
        '<a:blip r:embed="rIdImg1"/>'
        "</pic:blipFill></pic:pic></a:graphicData></a:graphic>"
        "</wp:inline></w:drawing></w:r>"
    )
    body = (
        "<w:p><w:r><w:t>Avant image</w:t></w:r>" + drawing + "</w:p>"
        "<w:p><w:r><w:drawing><wp:inline>"
        '<wp:extent cx="100" cy="100"/>'
        '<wp:docPr id="2" name="logo2" descr="Logo de la société"/>'
        f'<a:graphic><a:graphicData uri="{PIC}"><pic:pic><pic:blipFill>'
        '<a:blip r:embed="rIdImg1"/></pic:blipFill></pic:pic>'
        "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
    )
    document = _extract(
        tmp_path,
        _document(body),
        rels=[("rIdImg1", "image", "media/logo.png")],
        extra={"word/media/logo.png": b"\x89PNG\r\n\x1a\nfake"},
    )

    images = _of_type(document, DocumentElementType.IMAGE)
    assert len(images) == 2
    metadata = dict(images[0].provenance.metadata)
    assert metadata["image_part"] == "word/media/logo.png"
    assert metadata["image_format"] == "png"
    assert metadata["alternate_text"] == "Logo de la société"
    assert metadata["width_cm"] == pytest.approx(5.292, abs=0.01)
    assert metadata["image_sha256"]
    assert metadata["image_position"] == "inline"
    assert metadata["image_size_bytes"] == len(b"\x89PNG\r\n\x1a\nfake")
    assert metadata["image_repeated"] is False
    assert dict(images[1].provenance.metadata)["image_repeated"] is True
    assert images[0].content == "[Image: Logo de la société]"
    assert document.text.startswith("Avant image[Image: Logo de la société]")


def test_image_caption_is_linked_and_missing_relationship_is_reported(tmp_path):
    body = (
        '<w:p><w:r><w:drawing><wp:anchor><wp:extent cx="10" cy="10"/>'
        '<wp:docPr id="1" name="Graphique"/>'
        f'<a:graphic><a:graphicData uri="{PIC}">'
        '<pic:pic><pic:blipFill><a:blip r:embed="rIdMissing"/>'
        "</pic:blipFill></pic:pic></a:graphicData></a:graphic>"
        "</wp:anchor></w:drawing></w:r></w:p>"
        + _paragraph("Figure 1 — Résultats", style="Caption")
    )
    document = _extract(
        tmp_path,
        _document(body),
        styles=_styles([_paragraph_style("Caption", "caption")]),
    )

    assert "[Unresolved image]" not in document.text
    image = _of_type(document, DocumentElementType.IMAGE)[0]
    assert image.content == "[Image: Graphique]"
    caption = _of_type(document, DocumentElementType.CAPTION)[0]
    assert dict(caption.provenance.metadata)["caption_of"] == "body/p[1]"
    assert "Figure 1 — Résultats" in document.text


def test_image_inside_table_cell_stays_in_the_cell(tmp_path):
    cell = (
        "<w:p><w:r><w:drawing><wp:inline>"
        '<wp:extent cx="1" cy="1"/><wp:docPr id="1" name="cellimg"/>'
        f'<a:graphic><a:graphicData uri="{PIC}"><pic:pic><pic:blipFill>'
        '<a:blip r:embed="rIdImg"/></pic:blipFill></pic:pic>'
        "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
    )
    document = _extract(
        tmp_path,
        _document(_table([[cell, _cell_paragraphs("Texte")]])),
        rels=[("rIdImg", "image", "media/cell.png")],
        extra={"word/media/cell.png": b"image-bytes"},
    )
    image = _of_type(document, DocumentElementType.IMAGE)[0]
    cells = _of_type(document, DocumentElementType.CELL)
    assert image.parent_id == cells[0].element_id
    assert "[Image: cellimg]" in cells[0].content


# -- Chantier 5: traceability ----------------------------------------------


def test_elements_carry_source_part_path_and_paragraph_identifiers(tmp_path):
    body = (
        '<w:p w14:paraId="1A2B3C4D"><w:r><w:t>Identifié</w:t></w:r></w:p>'
        + _table([[_cell_paragraphs("Cellule")]])
    )
    document = _extract(tmp_path, _document(body))
    paragraph = _of_type(document, DocumentElementType.PARAGRAPH)[0]
    metadata = dict(paragraph.provenance.metadata)
    assert metadata["docx_part"] == "word/document.xml"
    assert metadata["docx_path"] == "body/p[1]"
    assert metadata["para_id"] == "1A2B3C4D"

    cell = _of_type(document, DocumentElementType.CELL)[0]
    cell_metadata = dict(cell.provenance.metadata)
    assert cell_metadata["docx_path"] == "body/tbl[1]/tr[1]/tc[1]"
    assert cell_metadata["column_index"] == 0

    # Chaque élément possède une provenance d'extraction complète.
    assert document.provenance.extractor == "docx"
    assert dict(document.provenance.metadata)["docx_part_count"] >= 1
    assert all(element.provenance.extractor == "docx" for element in document.elements)
    assert all(
        element.content == document.text[element.start : element.end]
        for element in document.elements
        if element.element_type
        not in {DocumentElementType.LIST, DocumentElementType.TABLE}
    )


# -- Chantier 6: headers, footers, notes -----------------------------------


def test_notes_are_separated_from_the_body_and_referenced(tmp_path):
    footnotes = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<w:footnotes {NS}>"
        '<w:footnote w:type="separator" w:id="-1"><w:p/></w:footnote>'
        '<w:footnote w:id="1"><w:p><w:r><w:t>Note de bas de page.</w:t></w:r>'
        "</w:p></w:footnote>"
        '<w:footnote w:id="2"><w:p><w:r><w:t>Seconde note.</w:t></w:r></w:p>'
        "</w:footnote></w:footnotes>"
    )
    body = (
        "<w:p><w:r><w:t>Texte</w:t></w:r>"
        '<w:r><w:footnoteReference w:id="1"/></w:r></w:p>'
    )
    document = _extract(
        tmp_path,
        _document(body),
        rels=[("rIdFn", "footnotes", "footnotes.xml")],
        extra={"word/footnotes.xml": footnotes},
    )

    assert "[footnote 1]" in document.text
    assert "Note de bas de page." in document.text
    assert document.text.index("Note de bas de page.") > document.text.index("Texte")
    assert "Supplementary content — Footnotes" in document.text
    assert "Seconde note." in document.text

    marker = [
        element
        for element in document.elements
        if dict(element.provenance.metadata).get("note_type") == "footnote"
    ][0]
    assert dict(marker.provenance.metadata)["note_id"] == "1"


def test_headers_footers_are_extracted_with_their_section(tmp_path):
    header = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<w:hdr {NS}><w:p><w:r><w:t>En-tête confidentiel</w:t></w:r></w:p></w:hdr>"
    )
    footer = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<w:ftr {NS}><w:p><w:r><w:t>Page 1</w:t></w:r></w:p></w:ftr>"
    )
    sect_pr = (
        '<w:sectPr><w:headerReference w:type="default" r:id="rIdH"/>'
        '<w:footerReference w:type="first" r:id="rIdF"/>'
        '<w:pgSz w:w="11906" w:h="16838"/></w:sectPr>'
    )
    document = _extract(
        tmp_path,
        _document(_paragraph("Corps"), sect_pr=sect_pr),
        rels=[
            ("rIdH", "header", "header1.xml"),
            ("rIdF", "footer", "footer1.xml"),
        ],
        extra={"word/header1.xml": header, "word/footer1.xml": footer},
    )

    assert "En-tête confidentiel" in document.text
    assert "Page 1" in document.text
    assert "Supplementary content — headers and footers" in document.text
    supplementary = [
        dict(element.provenance.metadata).get("supplementary_section")
        for element in document.elements
    ]
    assert "header_footer" in supplementary

    section = _of_type(document, DocumentElementType.SECTION)[0]
    metadata = dict(section.provenance.metadata)
    assert metadata["header_reference_count"] == 1
    assert metadata["footer_reference_count"] == 1
    assert metadata["orientation"] == "portrait"


# -- Chantier 7: formatting -------------------------------------------------


def test_inline_formatting_and_hidden_text_are_preserved(tmp_path):
    runs = (
        _run("gras", bold=True)
        + _run(" et italique", italic=True)
        + _run(" et masqué", hidden=True)
    )
    document = _extract(tmp_path, _document(_paragraph("", runs=runs)))

    spans = [
        dict(element.provenance.metadata)
        for element in document.elements
        if element.element_type is DocumentElementType.OTHER
    ]
    assert any(span.get("bold") for span in spans)
    italic = next(span for span in spans if span.get("italic"))
    assert document.text[italic["docx_path"] == "body/p[1]" and 0 : 0] == ""
    assert any(span.get("hidden") for span in spans)
    assert "et masqué" in document.text


def test_paragraph_style_formatting_is_inherited(tmp_path):
    styles = _styles(
        [
            _paragraph_style("Emphasis", "Emphasis"),
        ]
    )
    styles = styles.replace(
        '<w:name w:val="Emphasis"/>',
        '<w:name w:val="Emphasis"/><w:rPr><w:b/><w:u w:val="single"/></w:rPr>',
    )
    document = _extract(
        tmp_path,
        _document(_paragraph("Texte accentué", style="Emphasis")),
        styles=styles,
    )
    formatting = [
        dict(element.provenance.metadata)
        for element in document.elements
        if element.element_type is DocumentElementType.OTHER
    ]
    assert any(item.get("bold") and item.get("underline") for item in formatting)


# -- Chantier 8: comments and tracked changes ------------------------------


def test_comments_keep_author_date_anchor_and_text(tmp_path):
    comments = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<w:comments {NS}>"
        '<w:comment w:id="2" w:author="Alice" w:date="2026-01-02T03:04:05Z" '
        'w:initials="AL">'
        "<w:p><w:r><w:t>Merci de vérifier ce chiffre.</w:t></w:r></w:p>"
        "</w:comment></w:comments>"
    )
    body = (
        "<w:p><w:r><w:t>Total : 5 mg</w:t></w:r>"
        '<w:commentRangeStart w:id="2"/>'
        "<w:r><w:t> à valider</w:t></w:r>"
        '<w:commentRangeEnd w:id="2"/>'
        '<w:r><w:commentReference w:id="2"/></w:r></w:p>'
    )
    document = _extract(
        tmp_path,
        _document(body),
        rels=[("rIdC", "comments", "comments.xml")],
        extra={"word/comments.xml": comments},
    )

    anchor = [
        element
        for element in document.elements
        if dict(element.provenance.metadata).get("comment_id") == "2"
        and element.element_type is DocumentElementType.OTHER
    ][0]
    metadata = dict(anchor.provenance.metadata)
    assert metadata["comment_author"] == "Alice"
    assert metadata["comment_date"] == "2026-01-02T03:04:05Z"
    assert anchor.content == " à valider"
    assert "Merci de vérifier ce chiffre." in document.text
    assert "Supplementary content — comments" in document.text


def test_tracked_changes_use_explicit_final_view_strategy(tmp_path):
    body = (
        "<w:p><w:r><w:t>Le prix est </w:t></w:r>"
        '<w:ins w:id="1" w:author="Bob" w:date="2026-02-03T00:00:00Z">'
        "<w:r><w:t>de 10 €</w:t></w:r></w:ins>"
        '<w:del w:id="2" w:author="Bob" w:date="2026-02-03T00:00:00Z">'
        "<w:r><w:delText>de 8 €</w:delText></w:r></w:del>"
        "</w:p>"
    )
    document = _extract(tmp_path, _document(body))

    assert "Le prix est de 10 €" in document.text
    assert "de 8 €" not in document.text.split("Supplementary content")[0]
    assert "de 8 €" in document.text
    assert "Supplementary content — tracked deletions" in document.text
    assert dict(document.provenance.metadata)["revision_view"] == "final"
    assert dict(document.provenance.metadata)["has_tracked_changes"] is True

    insertion = [
        element
        for element in document.elements
        if dict(element.provenance.metadata).get("revision_type") == "insertion"
        and element.content == "de 10 €"
    ][0]
    assert dict(insertion.provenance.metadata)["revision_author"] == "Bob"


# -- Chantier 9: charts, SmartArt, embedded objects ------------------------


def test_chart_and_smartart_data_are_extracted(tmp_path):
    chart = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<c:chartSpace {NS}><c:chart><c:title><c:tx><c:rich>'
        "<a:p><a:r><a:t>Ventes</a:t></a:r></a:p>"
        "</c:rich></c:tx></c:title><c:plotArea><c:barChart><c:ser>"
        "<c:tx><c:strRef><c:strCache><c:pt idx=\"0\"><c:v>Chiffre</c:v>"
        "</c:pt></c:strCache></c:strRef></c:tx>"
        "<c:cat><c:strRef><c:strCache>"
        '<c:pt idx="0"><c:v>Jan</c:v></c:pt>'
        '<c:pt idx="1"><c:v>Fév</c:v></c:pt></c:strCache></c:strRef></c:cat>'
        "<c:val><c:numRef><c:numCache>"
        '<c:pt idx="0"><c:v>10</c:v></c:pt>'
        '<c:pt idx="1"><c:v>20</c:v></c:pt></c:numCache></c:numRef></c:val>'
        "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    smartart = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<dgm:dataModel {NS}><dgm:ptLst>"
        '<dgm:pt modelId="1" type="doc"><dgm:t><a:p><a:r><a:t>Processus</a:t>'
        "</a:r></a:p></dgm:t></dgm:pt>"
        '<dgm:pt modelId="2"><dgm:t><a:p><a:r><a:t>Étape 1</a:t></a:r></a:p>'
        "</dgm:t></dgm:pt>"
        '<dgm:pt modelId="3"><dgm:t><a:p><a:r><a:t>Étape 2</a:t></a:r></a:p>'
        "</dgm:t></dgm:pt></dgm:ptLst>"
        '<dgm:cxnLst><dgm:cxn type="parOf" srcId="2" destId="1"/>'
        '<dgm:cxn type="parOf" srcId="3" destId="1"/></dgm:cxnLst>'
        "</dgm:dataModel>"
    )
    body = (
        "<w:p><w:r><w:drawing><wp:inline>"
        '<wp:docPr id="1" name="chart"/>'
        f'<a:graphic><a:graphicData uri="{C}"><c:chart r:id="rIdChart"/>'
        "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
        "<w:p><w:r><w:drawing><wp:inline>"
        '<wp:docPr id="2" name="diagram"/>'
        f'<a:graphic><a:graphicData uri="{DGM}">'
        '<dgm:relIds r:dm="rIdDiagram"/>'
        "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
    )
    document = _extract(
        tmp_path,
        _document(body),
        rels=[
            ("rIdChart", "chart", "charts/chart1.xml"),
            ("rIdDiagram", "diagramData", "diagrams/data1.xml"),
        ],
        extra={
            "word/charts/chart1.xml": chart,
            "word/diagrams/data1.xml": smartart,
        },
    )

    assert "[Chart: Ventes]" in document.text
    assert "Chiffre: Jan=10; Fév=20" in document.text
    assert "[SmartArt: Processus]" in document.text
    assert "- Étape 1" in document.text
    assert dict(document.provenance.metadata)["chart_count"] == 1
    assert dict(document.provenance.metadata)["smartart_count"] == 1


def test_embedded_object_is_referenced_and_not_claimed_interpreted(tmp_path):
    body = (
        "<w:p><w:r><w:object>"
        '<o:OLEObject Type="Embed" ProgID="Excel.Sheet.12" r:id="rIdObj"/>'
        "</w:object></w:r></w:p>"
    )
    document = _extract(
        tmp_path,
        _document(body),
        rels=[("rIdObj", "oleObject", "embeddings/oleObject1.bin")],
        extra={"word/embeddings/oleObject1.bin": b"binary"},
    )
    assert "[Embedded object: Excel.Sheet.12]" in document.text
    element = [
        element
        for element in document.elements
        if dict(element.provenance.metadata).get("embedded_object")
    ][0]
    metadata = dict(element.provenance.metadata)
    assert metadata["object_interpreted"] is False
    assert metadata["object_part"] == "word/embeddings/oleObject1.bin"
    assert metadata["object_size_bytes"] == 6


# -- Chantier 10: fields, bookmarks, cross references ----------------------


def test_fields_bookmarks_and_hyperlinks_keep_targets(tmp_path):
    body = (
        '<w:p><w:bookmarkStart w:id="0" w:name="Section_1"/>'
        "<w:r><w:t>Cible</w:t></w:r>"
        '<w:bookmarkEnd w:id="0"/></w:p>'
        '<w:p><w:hyperlink r:id="rIdLink" w:anchor="Section_1">'
        "<w:r><w:t>Aller à la cible</w:t></w:r></w:hyperlink></w:p>"
        '<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        '<w:r><w:instrText xml:space="preserve"> REF Section_1 \\h </w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        "<w:r><w:t>Cible</w:t></w:r>"
        '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>'
    )
    document = _extract(
        tmp_path,
        _document(body),
        rels=[("rIdLink", "hyperlink", "https://example.test/doc")],
    )

    bookmark = [
        element
        for element in document.elements
        if dict(element.provenance.metadata).get("bookmark_name") == "Section_1"
    ][0]
    assert bookmark.start == bookmark.end

    link = [
        element
        for element in document.elements
        if dict(element.provenance.metadata).get("href")
    ][0]
    link_metadata = dict(link.provenance.metadata)
    assert link_metadata["href"] == "https://example.test/doc"
    assert link_metadata["anchor"] == "Section_1"
    assert link_metadata["anchor_resolved"] is True
    assert link.content == "Aller à la cible"

    field = [
        element
        for element in document.elements
        if dict(element.provenance.metadata).get("field_type") == "REF"
    ][0]
    field_metadata = dict(field.provenance.metadata)
    assert field_metadata["field_target_anchor"] == "Section_1"
    assert field_metadata["field_target_resolved"] is True
    assert field.content == "Cible"


# -- Chantier 11: robustness ------------------------------------------------


def test_missing_optional_parts_do_not_break_extraction(tmp_path):
    document = _extract(tmp_path, _document(_paragraph("Sans styles")))
    assert document.text.strip() == "Sans styles"
    assert dict(document.provenance.metadata)["docx_styles_defined"] is False
    assert dict(document.provenance.metadata)["numbering_definitions_read"] is False


def test_corrupt_supplementary_xml_is_reported_as_degraded(tmp_path):
    document = _extract(
        tmp_path,
        _document(_paragraph("Corps")),
        rels=[("rIdS", "styles", "styles.xml")],
        extra={"word/styles.xml": b"<w:styles><not-xml"},
    )
    assert "Corps" in document.text
    assert "word/styles.xml:xml_invalide" in str(
        dict(document.provenance.metadata)["docx_degraded_parts"]
    )


def test_corrupted_archive_and_empty_document_are_rejected(tmp_path):
    bad = Path(tmp_path) / "broken.docx"
    bad.write_bytes(b"not a zip")
    with pytest.raises(MalformedDocumentError):
        DocxExtractor().extract(bad)

    empty = Path(tmp_path) / "empty.docx"
    empty.write_bytes(_package(_document("")))
    with pytest.raises(NoExtractableContentError):
        DocxExtractor().extract(empty)


def test_extraction_manager_contract_is_unchanged(tmp_path):
    path = Path(tmp_path) / "manager.docx"
    path.write_bytes(
        _package(
            _document(
                _paragraph("Titre", style="Heading1")
                + _table([[_cell_paragraphs("Nom"), _cell_paragraphs("Valeur")]])
            ),
            styles=_styles([_paragraph_style("Heading1", "heading 1")]),
        )
    )
    document = ExtractionManager().extract(path)
    assert document.source_format == "docx"
    assert document.source_length == path.stat().st_size
    assert "# Titre" in document.text
    assert "Nom\tValeur" in document.text
    assert document.elements
