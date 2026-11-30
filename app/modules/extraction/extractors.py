import csv
import hashlib
import io
import json
import posixpath
import re
import zipfile
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Protocol
from xml.etree import ElementTree

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    RecognitionType,
)


class DocumentExtractor(Protocol):
    name: str
    extensions: frozenset[str]

    def extract(self, path: Path) -> DocumentRepresentation: ...


class ExtractionError(ValueError):
    """Base class for failures while reading an accepted document."""


class MalformedDocumentError(ExtractionError):
    """The source file cannot be parsed as the format indicated by its name."""


class NoExtractableContentError(ExtractionError):
    """The source is valid but contains no text that this extractor can read."""


class ExtractionReadError(ExtractionError):
    """The source file could not be read from storage."""


@dataclass(slots=True)
class _ElementDraft:
    element_id: str
    element_type: DocumentElementType
    order: int
    start: int
    end: int | None
    parent_id: str | None
    child_ids: list[str] = field(default_factory=list)
    level: int | None = None
    provenance: Provenance = Provenance()
    evidence: tuple[str, ...] = ()
    recognition: RecognitionType = RecognitionType.UNKNOWN
    confidence: float | None = None
    uncertain: bool = False
    source_start: int | None = None
    source_end: int | None = None


class _StructuredDocument:
    def __init__(
        self,
        text: str | None = None,
        *,
        source_start: int | None = None,
        source_end: int | None = None,
    ) -> None:
        if (source_start is None) != (source_end is None):
            raise ValueError("Les bornes source doivent être fournies ensemble.")
        self._parts = [text] if text is not None else []
        self._length = len(text) if text is not None else 0
        self._drafts: list[_ElementDraft] = []
        self.root_id = self._create_draft(
            DocumentElementType.DOCUMENT,
            start=0,
            end=self._length if text is not None else None,
            parent_id=None,
            source_start=source_start,
            source_end=source_end,
        )

    @property
    def text(self) -> str:
        return "".join(self._parts)

    @property
    def length(self) -> int:
        return self._length

    def append(self, text: str) -> tuple[int, int]:
        start = self._length
        self._parts.append(text)
        self._length += len(text)
        return start, self._length

    def begin(
        self,
        element_type: DocumentElementType,
        *,
        parent_id: str | None = None,
        level: int | None = None,
        provenance: Provenance = Provenance(),
        evidence: tuple[str, ...] = (),
        recognition: RecognitionType = RecognitionType.UNKNOWN,
        confidence: float | None = None,
        uncertain: bool = False,
    ) -> str:
        return self.begin_at(
            element_type,
            self._length,
            parent_id=parent_id,
            level=level,
            provenance=provenance,
            evidence=evidence,
            recognition=recognition,
            confidence=confidence,
            uncertain=uncertain,
        )

    def begin_at(
        self,
        element_type: DocumentElementType,
        start: int,
        *,
        parent_id: str | None = None,
        level: int | None = None,
        provenance: Provenance = Provenance(),
        evidence: tuple[str, ...] = (),
        recognition: RecognitionType = RecognitionType.UNKNOWN,
        confidence: float | None = None,
        uncertain: bool = False,
        source_start: int | None = None,
    ) -> str:
        if not 0 <= start <= self._length:
            raise ValueError("La position d'un élément dépasse le texte extrait.")
        return self._create_draft(
            element_type,
            start=start,
            end=None,
            parent_id=parent_id or self.root_id,
            level=level,
            provenance=provenance,
            evidence=evidence,
            recognition=recognition,
            confidence=confidence,
            uncertain=uncertain,
            source_start=source_start,
        )

    def add_span(
        self,
        element_type: DocumentElementType,
        start: int,
        end: int,
        *,
        parent_id: str | None = None,
        level: int | None = None,
        provenance: Provenance = Provenance(),
        evidence: tuple[str, ...] = (),
        recognition: RecognitionType = RecognitionType.UNKNOWN,
        confidence: float | None = None,
        uncertain: bool = False,
        source_start: int | None = None,
        source_end: int | None = None,
    ) -> str:
        if not 0 <= start <= end <= self._length:
            raise ValueError("Les positions d'un élément dépassent le texte extrait.")
        return self._create_draft(
            element_type,
            start=start,
            end=end,
            parent_id=parent_id or self.root_id,
            level=level,
            provenance=provenance,
            evidence=evidence,
            recognition=recognition,
            confidence=confidence,
            uncertain=uncertain,
            source_start=source_start,
            source_end=source_end,
        )

    def end(self, element_id: str) -> None:
        draft = self._draft(element_id)
        if draft.end is not None:
            raise ValueError(f"L'élément {element_id!r} est déjà terminé.")
        draft.end = self._length

    def end_at(
        self,
        element_id: str,
        end: int,
        *,
        source_end: int | None = None,
    ) -> None:
        draft = self._draft(element_id)
        if draft.end is not None:
            raise ValueError(f"L'élément {element_id!r} est déjà terminé.")
        if not draft.start <= end <= self._length:
            raise ValueError("La position de fin dépasse le texte extrait.")
        draft.end = end
        draft.source_end = source_end

    def trim(self) -> None:
        text = self.text
        trimmed = text.strip()
        left = len(text) - len(text.lstrip())
        for draft in self._drafts:
            draft.start = min(max(draft.start - left, 0), len(trimmed))
            if draft.end is not None:
                draft.end = min(max(draft.end - left, draft.start), len(trimmed))
        self._parts = [trimmed]
        self._length = len(trimmed)

    def replace(self, pattern: re.Pattern[str], replacement: str) -> None:
        text = self.text
        matches = tuple(pattern.finditer(text))
        if not matches:
            return
        updated_text = pattern.sub(replacement, text)

        def map_position(position: int, *, right: bool) -> int:
            shift = 0
            for match in matches:
                start = match.start() + shift
                end = match.end() + shift
                if position < match.start():
                    break
                if position == match.start():
                    return start
                if position == match.end():
                    return end
                if match.start() < position < match.end():
                    return start + (len(replacement) if right else 0)
                shift += len(replacement) - (match.end() - match.start())
            return position + shift

        for draft in self._drafts:
            draft.start = map_position(draft.start, right=False)
            if draft.end is not None:
                draft.end = map_position(draft.end, right=True)
        self._parts = [updated_text]
        self._length = len(updated_text)

    def elements(self) -> tuple[DocumentElement, ...]:
        root = self._draft(self.root_id)
        if root.end is None:
            root.end = self._length
        text = self.text
        ordered_drafts = sorted(
            self._drafts,
            key=lambda draft: (
                draft.start,
                -(
                    draft.end - draft.start
                    if draft.end is not None
                    else 0
                ),
                draft.order,
            ),
        )
        result = []
        for order, draft in enumerate(ordered_drafts):
            if draft.end is None:
                raise ValueError(f"L'élément {draft.element_id!r} est incomplet.")
            result.append(
                DocumentElement(
                    element_id=draft.element_id,
                    element_type=draft.element_type,
                    content=text[draft.start : draft.end],
                    order=order,
                    start=draft.start,
                    end=draft.end,
                    source_start=draft.source_start,
                    source_end=draft.source_end,
                    level=draft.level,
                    parent_id=draft.parent_id,
                    child_ids=tuple(draft.child_ids),
                    provenance=draft.provenance,
                    evidence=draft.evidence,
                    recognition=draft.recognition,
                    confidence=draft.confidence,
                    uncertain=draft.uncertain,
                )
            )
        return tuple(result)

    def _create_draft(
        self,
        element_type: DocumentElementType,
        *,
        start: int,
        end: int | None,
        parent_id: str | None,
        level: int | None = None,
        provenance: Provenance = Provenance(),
        evidence: tuple[str, ...] = (),
        recognition: RecognitionType = RecognitionType.UNKNOWN,
        confidence: float | None = None,
        uncertain: bool = False,
        source_start: int | None = None,
        source_end: int | None = None,
    ) -> str:
        element_id = f"element-{len(self._drafts)}"
        draft = _ElementDraft(
            element_id=element_id,
            element_type=element_type,
            order=len(self._drafts),
            start=start,
            end=end,
            parent_id=parent_id,
            level=level,
            provenance=provenance,
            evidence=evidence,
            recognition=recognition,
            confidence=confidence,
            uncertain=uncertain,
            source_start=source_start,
            source_end=source_end,
        )
        self._drafts.append(draft)
        if parent_id is not None:
            self._draft(parent_id).child_ids.append(element_id)
        return element_id

    def _draft(self, element_id: str) -> _ElementDraft:
        index = int(element_id.removeprefix("element-"))
        draft = self._drafts[index]
        if draft.element_id != element_id:
            raise ValueError(f"L'élément {element_id!r} est inconnu.")
        return draft


def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise ExtractionReadError(f"Impossible de lire le fichier {path.name!r}.") from exc


def _decode_utf8(path: Path) -> str:
    try:
        return _read_bytes(path).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise MalformedDocumentError(
            f"Le fichier {path.name!r} n'est pas un texte UTF-8 valide."
        ) from exc


def _representation(
    path: Path,
    text: str,
    *,
    extractor: str,
    metadata: tuple[tuple[str, str | int | float | bool | None], ...] = (),
    elements: tuple[DocumentElement, ...] = (),
) -> DocumentRepresentation:
    if not text.strip():
        raise NoExtractableContentError(
            f"Aucun contenu textuel extractible dans {path.name!r}."
        )
    try:
        source_length = path.stat().st_size
    except OSError as exc:
        raise ExtractionReadError(
            f"Impossible de lire les informations du fichier {path.name!r}."
        ) from exc
    return DocumentRepresentation(
        text=text,
        elements=elements,
        provenance=Provenance(
            provider="extractor",
            extractor=extractor,
            metadata=metadata,
        ),
        source_format=path.suffix.lower().lstrip("."),
        source_length=source_length,
    )


def _structured_representation(
    path: Path,
    document: _StructuredDocument,
    *,
    extractor: str,
    metadata: tuple[tuple[str, str | int | float | bool | None], ...] = (),
) -> DocumentRepresentation:
    return _representation(
        path,
        document.text,
        extractor=extractor,
        metadata=metadata,
        elements=document.elements(),
    )


def _element_provenance(
    extractor: str,
    metadata: tuple[tuple[str, str | int | float | bool | None], ...] = (),
) -> Provenance:
    return Provenance(
        provider="extractor",
        extractor=extractor,
        metadata=metadata,
    )


def _line_ranges(text: str) -> list[tuple[int, int, int, str]]:
    lines = []
    start = 0
    while start < len(text):
        position = start
        while position < len(text) and text[position] not in "\r\n\f":
            position += 1
        content_end = position
        if position < len(text):
            if text[position : position + 2] == "\r\n":
                position += 2
            else:
                position += 1
        lines.append((start, content_end, position, text[content_end:position]))
        start = position
    return lines


def _utf8_byte_offsets(text: str) -> tuple[int, ...]:
    offsets = [0]
    for character in text:
        offsets.append(offsets[-1] + len(character.encode("utf-8")))
    return tuple(offsets)


def _plain_text_document(
    text: str,
    *,
    markdown: bool,
    source_byte_offset: int,
    source_length: int,
) -> _StructuredDocument:
    byte_offsets = _utf8_byte_offsets(text)
    document = _StructuredDocument(
        text,
        source_start=0,
        source_end=source_length,
    )

    def add_source_span(
        element_type: DocumentElementType,
        start: int,
        end: int,
        *,
        parent_id: str | None = None,
        level: int | None = None,
        evidence: tuple[str, ...] = (),
        recognition: RecognitionType = RecognitionType.UNKNOWN,
        confidence: float | None = None,
    ) -> str:
        return document.add_span(
            element_type,
            start,
            end,
            parent_id=parent_id,
            level=level,
            evidence=evidence,
            recognition=recognition,
            confidence=confidence,
            source_start=source_byte_offset + byte_offsets[start],
            source_end=source_byte_offset + byte_offsets[end],
        )

    lines = _line_ranges(text)
    index = 0
    pending: list[tuple[int, int, int, str]] = []

    def flush_paragraph() -> None:
        if not pending:
            return
        add_source_span(
            DocumentElementType.PARAGRAPH,
            pending[0][0],
            pending[-1][1],
            evidence=("source_paragraph_boundary",),
            recognition=RecognitionType.HEURISTIC,
            confidence=0.9,
        )
        pending.clear()

    while index < len(lines):
        start, content_end, end, ending = lines[index]
        line = text[start:content_end]
        if ending == "\f":
            flush_paragraph()
            if line.strip():
                add_source_span(
                    DocumentElementType.PARAGRAPH,
                    start,
                    content_end,
                    evidence=("source_paragraph_boundary",),
                    recognition=RecognitionType.HEURISTIC,
                    confidence=0.9,
                )
            add_source_span(
                DocumentElementType.PAGE_BREAK,
                content_end,
                end,
                evidence=("explicit_form_feed",),
                recognition=RecognitionType.EXPLICIT,
            )
            index += 1
            continue
        if not line.strip():
            flush_paragraph()
            index += 1
            continue

        heading = (
            re.match(r"^ {0,3}(#{1,6})[ \t]+\S", line)
            if markdown
            else None
        )
        list_item = (
            re.match(r"^([ \t]*)(?:[-*+]|\d+[.)])[ \t]+\S", line)
            if markdown
            else None
        )
        if heading:
            flush_paragraph()
            add_source_span(
                DocumentElementType.HEADING,
                start,
                content_end,
                level=len(heading.group(1)),
                evidence=("explicit_markdown_heading_marker",),
                recognition=RecognitionType.EXPLICIT,
            )
            index += 1
            continue
        if list_item:
            flush_paragraph()
            list_lines = []
            while index < len(lines):
                item_start, item_end, _, item_ending = lines[index]
                item_line = text[item_start:item_end]
                item_match = re.match(
                    r"^([ \t]*)(?:[-*+]|\d+[.)])[ \t]+\S",
                    item_line,
                )
                if not item_match or item_ending == "\f":
                    break
                list_lines.append((item_start, item_end, item_match))
                index += 1
            if list_lines:
                list_id = add_source_span(
                    DocumentElementType.LIST,
                    list_lines[0][0],
                    list_lines[-1][1],
                    evidence=("explicit_markdown_list_markers",),
                    recognition=RecognitionType.EXPLICIT,
                )
                for item_start, item_end, item_match in list_lines:
                    indent = len(item_match.group(1).expandtabs(4))
                    add_source_span(
                        DocumentElementType.LIST_ITEM,
                        item_start,
                        item_end,
                        parent_id=list_id,
                        level=indent // 2 + 1,
                        evidence=("explicit_markdown_list_marker",),
                        recognition=RecognitionType.EXPLICIT,
                    )
            continue

        pending.append(lines[index])
        index += 1

    flush_paragraph()
    return document


class PlainTextExtractor:
    name = "utf8_text"
    extensions = frozenset({"txt", "md"})

    def extract(self, path: Path) -> DocumentRepresentation:
        raw_source = _read_bytes(path)
        try:
            decoded_source = raw_source.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise MalformedDocumentError(
                f"Le fichier {path.name!r} n'est pas un texte UTF-8 valide."
            ) from exc
        bom_removed = decoded_source.startswith("\ufeff")
        text = decoded_source.removeprefix("\ufeff")
        document = _plain_text_document(
            text,
            markdown=path.suffix.lower() == ".md",
            source_byte_offset=3 if bom_removed else 0,
            source_length=len(raw_source),
        )
        return _structured_representation(
            path,
            document,
            extractor=self.name,
            metadata=(("bom_removed", bom_removed),),
        )


class CsvExtractor:
    name = "csv"
    extensions = frozenset({"csv"})

    def extract(self, path: Path) -> DocumentRepresentation:
        source = _decode_utf8(path).removeprefix("\ufeff")
        try:
            dialect = csv.Sniffer().sniff(source[:8192], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel

        try:
            rows = list(csv.reader(io.StringIO(source, newline=""), dialect, strict=True))
        except csv.Error as exc:
            raise MalformedDocumentError(
                f"Le fichier CSV {path.name!r} est malformé."
            ) from exc

        document = _StructuredDocument()
        table_id = document.begin(
            DocumentElementType.TABLE,
            evidence=("csv_record_structure",),
            recognition=RecognitionType.EXPLICIT,
        )
        for row_index, row in enumerate(rows):
            if row_index:
                document.append("\n")
            row_id = document.begin(
                DocumentElementType.ROW,
                parent_id=table_id,
                provenance=_element_provenance(
                    self.name,
                    (("row_index", row_index),),
                ),
                evidence=("csv_record_boundary",),
                recognition=RecognitionType.EXPLICIT,
            )
            for column_index, value in enumerate(row):
                if column_index:
                    document.append("\t")
                output = io.StringIO(newline="")
                csv.writer(
                    output,
                    delimiter="\t",
                    lineterminator="\n",
                    quoting=csv.QUOTE_MINIMAL,
                ).writerow([value])
                serialized = output.getvalue()[:-1]
                cell_id = document.begin(
                    DocumentElementType.CELL,
                    parent_id=row_id,
                    provenance=_element_provenance(
                        self.name,
                        (("column_index", column_index),),
                    ),
                    evidence=("csv_field_boundary",),
                    recognition=RecognitionType.EXPLICIT,
                )
                document.append(serialized)
                document.end(cell_id)
            document.end(row_id)
        if rows:
            document.append("\n")
        document.end(table_id)
        return _structured_representation(
            path,
            document,
            extractor=self.name,
            metadata=(
                ("bom_removed", _read_bytes(path).startswith(b"\xef\xbb\xbf")),
                ("delimiter", dialect.delimiter),
                ("quotechar", dialect.quotechar),
                ("doublequote", dialect.doublequote),
                ("escapechar", dialect.escapechar),
                ("quoting", dialect.quoting),
                ("skipinitialspace", dialect.skipinitialspace),
            ),
        )


class JsonExtractor:
    name = "json"
    extensions = frozenset({"json"})

    def extract(self, path: Path) -> DocumentRepresentation:
        raw_source = _read_bytes(path)
        try:
            decoded_source = raw_source.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise MalformedDocumentError(
                f"Le fichier {path.name!r} n'est pas un texte UTF-8 valide."
            ) from exc
        bom_removed = decoded_source.startswith("\ufeff")
        source = decoded_source.removeprefix("\ufeff")
        nonstandard_constants: list[str] = []
        try:
            json.loads(source, parse_constant=nonstandard_constants.append)
        except (json.JSONDecodeError, RecursionError) as exc:
            raise MalformedDocumentError(
                f"Le fichier JSON {path.name!r} est malformé ou trop imbriqué."
            ) from exc
        source_byte_offset = 3 if bom_removed else 0
        byte_offsets = _utf8_byte_offsets(source)
        document = _StructuredDocument(
            source,
            source_start=0,
            source_end=len(raw_source),
        )
        parser = _JsonStructureParser(
            source,
            document,
            source_byte_offset=source_byte_offset,
            byte_offsets=byte_offsets,
        )
        try:
            parser.parse()
        except RecursionError as exc:
            raise MalformedDocumentError(
                f"Le fichier JSON {path.name!r} est trop imbriqué pour être extrait."
            ) from exc
        root_start = len(source) - len(source.lstrip())
        root_type = (
            "object"
            if source[root_start : root_start + 1] == "{"
            else "array"
            if source[root_start : root_start + 1] == "["
            else "scalar"
        )
        return _structured_representation(
            path,
            document,
            extractor=self.name,
            metadata=(
                ("bom_removed", bom_removed),
                ("root_type", root_type),
                ("duplicate_keys_present", parser.duplicate_keys_present),
                ("nonstandard_constants_count", len(nonstandard_constants)),
            ),
        )


class _JsonStructureParser:
    def __init__(
        self,
        text: str,
        document: _StructuredDocument,
        *,
        source_byte_offset: int,
        byte_offsets: tuple[int, ...],
    ) -> None:
        self.text = text
        self.document = document
        self.source_byte_offset = source_byte_offset
        self.byte_offsets = byte_offsets
        self.decoder = json.JSONDecoder()
        self.index = 0
        self.duplicate_keys_present = False

    def parse(self) -> None:
        self._skip_whitespace()
        self._parse_value(self.document.root_id)

    def _parse_value(self, parent_id: str) -> str:
        self._skip_whitespace()
        start = self.index
        if self.text[self.index] == "{":
            node_id = self.document.begin_at(
                DocumentElementType.OTHER,
                start,
                parent_id=parent_id,
                provenance=_element_provenance(
                    "json",
                    (("json_type", "object"),),
                ),
                source_start=self.source_byte_offset + self.byte_offsets[start],
            )
            self.index += 1
            self._skip_whitespace()
            keys: dict[str, int] = {}
            while self.text[self.index] != "}":
                key_start = self.index
                key, key_end = self.decoder.raw_decode(self.text, self.index)
                if not isinstance(key, str):
                    raise ValueError("Une clé JSON analysée n'est pas une chaîne.")
                occurrence = keys.get(key, 0)
                if occurrence:
                    self.duplicate_keys_present = True
                keys[key] = occurrence + 1
                self.index = key_end
                self._skip_whitespace()
                self.index += 1
                field_id = self.document.begin_at(
                    DocumentElementType.OTHER,
                    key_start,
                    parent_id=node_id,
                    provenance=_element_provenance(
                        "json",
                        (
                            ("property_name", key),
                            ("duplicate_occurrence", occurrence + 1),
                        ),
                    ),
                    source_start=(
                        self.source_byte_offset
                        + self.byte_offsets[key_start]
                    ),
                )
                self._parse_value(field_id)
                self.document.end_at(
                    field_id,
                    self.index,
                    source_end=(
                        self.source_byte_offset
                        + self.byte_offsets[self.index]
                    ),
                )
                self._skip_whitespace()
                if self.text[self.index] == ",":
                    self.index += 1
                    self._skip_whitespace()
                else:
                    break
            self.index += 1
            self.document.end_at(
                node_id,
                self.index,
                source_end=(
                    self.source_byte_offset
                    + self.byte_offsets[self.index]
                ),
            )
            return node_id

        if self.text[self.index] == "[":
            node_id = self.document.begin_at(
                DocumentElementType.LIST,
                start,
                parent_id=parent_id,
                provenance=_element_provenance(
                    "json",
                    (("json_type", "array"),),
                ),
                source_start=self.source_byte_offset + self.byte_offsets[start],
            )
            self.index += 1
            self._skip_whitespace()
            item_index = 0
            while self.text[self.index] != "]":
                item_start = self.index
                item_id = self.document.begin_at(
                    DocumentElementType.LIST_ITEM,
                    item_start,
                    parent_id=node_id,
                    provenance=_element_provenance(
                        "json",
                        (("array_index", item_index),),
                    ),
                    source_start=(
                        self.source_byte_offset
                        + self.byte_offsets[item_start]
                    ),
                )
                self._parse_value(item_id)
                self.document.end_at(
                    item_id,
                    self.index,
                    source_end=(
                        self.source_byte_offset
                        + self.byte_offsets[self.index]
                    ),
                )
                item_index += 1
                self._skip_whitespace()
                if self.text[self.index] == ",":
                    self.index += 1
                    self._skip_whitespace()
                else:
                    break
            self.index += 1
            self.document.end_at(
                node_id,
                self.index,
                source_end=(
                    self.source_byte_offset
                    + self.byte_offsets[self.index]
                ),
            )
            return node_id

        value, end = self.decoder.raw_decode(self.text, self.index)
        if isinstance(value, str):
            value_type = "string"
        elif value is None:
            value_type = "null"
        elif isinstance(value, bool):
            value_type = "boolean"
        elif isinstance(value, (int, float)):
            value_type = "number"
        else:
            value_type = "constant"
        node_id = self.document.begin_at(
            DocumentElementType.OTHER,
            start,
            parent_id=parent_id,
            provenance=_element_provenance(
                "json",
                (("json_type", value_type),),
            ),
            source_start=self.source_byte_offset + self.byte_offsets[start],
        )
        self.index = end
        self.document.end_at(
            node_id,
            end,
            source_end=self.source_byte_offset + self.byte_offsets[end],
        )
        return node_id

    def _skip_whitespace(self) -> None:
        while self.index < len(self.text) and self.text[self.index] in " \t\r\n":
            self.index += 1


class _HTMLTextParser(HTMLParser):
    _BLOCK_TAGS = frozenset(
        {
            "address", "article", "blockquote", "br", "dd", "div", "dl",
            "caption", "dt", "figcaption", "h1", "h2", "h3", "h4", "h5", "h6",
            "hr", "li", "main", "ol", "p", "pre", "section", "title", "ul",
        }
    )
    _IGNORED_TAGS = frozenset(
        {"script", "style", "noscript", "template"}
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.document = _StructuredDocument()
        self._ignored_depth = 0
        self._cell_count = 0
        self._row_count = 0
        self._open_nodes: list[tuple[str, str, DocumentElementType]] = []
        self.metadata: list[tuple[str, str | int | float | bool | None]] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag in self._IGNORED_TAGS:
            self._ignored_depth += 1
            return
        if self._ignored_depth:
            return
        attributes = dict(attrs)
        if tag == "meta":
            name = attributes.get("name") or attributes.get("property")
            content = attributes.get("content")
            if name and content:
                self.metadata.append((f"html_meta_{name}", content))
            return
        if tag == "table":
            self._begin_span(tag, DocumentElementType.TABLE, "html_table")
            return
        if tag == "tr":
            self._line_break()
            self._cell_count = 0
            self._begin_span(
                tag,
                DocumentElementType.ROW,
                "html_table_row",
                metadata=(("row_index", self._row_count),),
            )
            self._row_count += 1
        elif tag in {"td", "th"}:
            if self._cell_count:
                self._append("\t")
            cell_index = self._cell_count
            self._cell_count += 1
            cell_metadata: list[
                tuple[str, str | int | float | bool | None]
            ] = [
                ("header_cell", tag == "th"),
                ("column_index", cell_index),
            ]
            for attribute, key in (
                ("colspan", "column_span"),
                ("rowspan", "row_span"),
            ):
                if attributes.get(attribute):
                    cell_metadata.append((key, attributes[attribute]))
            self._begin_span(
                tag,
                DocumentElementType.CELL,
                "html_table_cell",
                metadata=tuple(cell_metadata),
            )
        elif tag == "li":
            self._line_break()
            list_level = sum(
                1
                for _, _, element_type in self._open_nodes
                if element_type == DocumentElementType.LIST
            )
            self._begin_span(
                tag,
                DocumentElementType.LIST_ITEM,
                "html_list_item",
                level=max(1, list_level),
            )
            self._append("- ")
        elif tag in {"ol", "ul"}:
            self._line_break()
            list_level = 1 + sum(
                1
                for _, _, element_type in self._open_nodes
                if element_type == DocumentElementType.LIST
            )
            self._begin_span(
                tag,
                DocumentElementType.LIST,
                "html_ordered_list" if tag == "ol" else "html_unordered_list",
                level=list_level,
                metadata=(("ordered", tag == "ol"),),
            )
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self._line_break()
            self._begin_span(
                tag,
                DocumentElementType.HEADING,
                "explicit_html_heading",
                level=int(tag[1]),
            )
            self._append("#" * int(tag[1]) + " ")
        elif tag == "p":
            self._line_break()
            self._begin_span(
                tag,
                DocumentElementType.PARAGRAPH,
                "explicit_html_paragraph",
            )
        elif tag in {"caption", "figcaption"}:
            self._line_break()
            self._begin_span(
                tag,
                DocumentElementType.CAPTION,
                "explicit_html_caption",
            )
        elif tag == "a":
            href = attributes.get("href")
            self._begin_span(
                tag,
                DocumentElementType.OTHER,
                "html_hyperlink",
                metadata=(("href", href),) if href else (),
            )
        elif tag == "img":
            alt_text = attributes.get("alt")
            if alt_text:
                self._add_inline_element(
                    DocumentElementType.OTHER,
                    f"[Image: {alt_text}]",
                    "html_image_alt",
                    metadata=(("alt", alt_text),),
                )
        elif tag in self._BLOCK_TAGS:
            self._line_break()

    def handle_endtag(self, tag: str) -> None:
        if tag in self._IGNORED_TAGS and self._ignored_depth:
            self._ignored_depth -= 1
            return
        if self._ignored_depth:
            return
        if tag == "tr":
            self._close_span(tag)
            self._cell_count = 0
            self._line_break()
        elif tag in {"td", "th", "li", "ol", "ul", "table", "a", "p", "caption", "figcaption"} or tag in {
            "h1", "h2", "h3", "h4", "h5", "h6"
        }:
            self._close_span(tag)
            if tag in self._BLOCK_TAGS:
                self._line_break()
        elif tag in self._BLOCK_TAGS:
            self._line_break()

    def handle_data(self, data: str) -> None:
        if not self._ignored_depth:
            self._append(data)

    def _line_break(self) -> None:
        if self.document.length and not self.document.text.endswith(("\n", "\f")):
            self._append("\n")

    def _begin_span(
        self,
        tag: str,
        element_type: DocumentElementType,
        evidence: str,
        *,
        level: int | None = None,
        metadata: tuple[tuple[str, str | int | float | bool | None], ...] = (),
    ) -> None:
        parent_id = (
            self._open_nodes[-1][1]
            if self._open_nodes
            else self.document.root_id
        )
        node_id = self.document.begin(
            element_type,
            parent_id=parent_id,
            level=level,
            provenance=_element_provenance("html", metadata),
            evidence=(evidence,),
            recognition=RecognitionType.EXPLICIT,
        )
        self._open_nodes.append((tag, node_id, element_type))

    def _close_span(self, tag: str) -> None:
        for index in range(len(self._open_nodes) - 1, -1, -1):
            if self._open_nodes[index][0] == tag:
                for _, node_id, _ in reversed(self._open_nodes[index:]):
                    self.document.end(node_id)
                del self._open_nodes[index:]
                return

    def _add_inline_element(
        self,
        element_type: DocumentElementType,
        text: str,
        evidence: str,
        *,
        metadata: tuple[tuple[str, str | int | float | bool | None], ...] = (),
    ) -> None:
        parent_id = (
            self._open_nodes[-1][1]
            if self._open_nodes
            else self.document.root_id
        )
        node_id = self.document.begin(
            element_type,
            parent_id=parent_id,
            provenance=_element_provenance("html", metadata),
            evidence=(evidence,),
            recognition=RecognitionType.EXPLICIT,
        )
        self._append(text)
        self.document.end(node_id)

    def _append(self, text: str) -> None:
        self.document.append(text)

    def finish(self) -> None:
        for _, node_id, _ in reversed(self._open_nodes):
            self.document.end(node_id)
        self._open_nodes.clear()
        self.document.replace(
            re.compile(r"\n[ \t]*\n(?:[ \t]*\n)+"),
            "\n\n",
        )


class HtmlExtractor:
    name = "html"
    extensions = frozenset({"html", "htm"})

    def extract(self, path: Path) -> DocumentRepresentation:
        parser = _HTMLTextParser()
        parser.feed(_decode_utf8(path).removeprefix("\ufeff"))
        parser.close()
        parser.finish()
        parser.document.trim()
        bom_removed = _read_bytes(path).startswith(b"\xef\xbb\xbf")
        return _structured_representation(
            path,
            parser.document,
            extractor=self.name,
            metadata=(("bom_removed", bom_removed), *parser.metadata),
        )


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


_XML_BLOCK_TAGS = frozenset(
    {"caption", "h", "heading", "li", "p", "para", "title"}
)
_XML_ROW_TAGS = frozenset({"row", "tr"})
_XML_CELL_TAGS = frozenset({"cell", "td", "th"})
_ODT_ROW_TAGS = frozenset({"table-row"})
_ODT_CELL_TAGS = frozenset({"table-cell", "covered-table-cell"})


def _xml_text(element: ElementTree.Element) -> str:
    name = _local_name(element.tag)
    if name in _XML_ROW_TAGS:
        cells = [
            _xml_text(child).strip("\r\n")
            for child in element
            if _local_name(child.tag) in _XML_CELL_TAGS
        ]
        if cells:
            return "\t".join(cells)

    children = list(element)
    attributes = " ".join(
        f"{_local_name(key)}={json.dumps(value, ensure_ascii=False)}"
        for key, value in element.attrib.items()
    )
    own_text = element.text or ""
    has_block_children = any(
        _local_name(child.tag) in _XML_BLOCK_TAGS | _XML_ROW_TAGS
        for child in children
    )
    if children and has_block_children and not own_text.strip():
        own_text = ""
    elif not children and not own_text.strip() and attributes:
        own_text = attributes
    parts = [own_text]
    for child in children:
        child_name = _local_name(child.tag)
        child_text = _xml_text(child)
        if child_name in _XML_BLOCK_TAGS or child_name in _XML_ROW_TAGS:
            parts.extend(("\n", child_text, "\n"))
        else:
            parts.append(child_text)
        if child.tail and (
            child_name not in _XML_BLOCK_TAGS | _XML_ROW_TAGS
            or child.tail.strip()
        ):
            parts.append(child.tail)
    return "".join(parts)


def _xml_element_type(
    name: str,
    parent_type: DocumentElementType | None,
) -> DocumentElementType:
    if name in {"table", "tbl"}:
        return DocumentElementType.TABLE
    if name in _XML_ROW_TAGS:
        return DocumentElementType.ROW
    if name in _XML_CELL_TAGS:
        return DocumentElementType.CELL
    if name in {"caption", "figcaption"}:
        return DocumentElementType.CAPTION
    if name in {"h", "heading", "title"}:
        return DocumentElementType.HEADING
    if name in {"p", "para", "paragraph"}:
        return DocumentElementType.PARAGRAPH
    if name in {"list", "ol", "ul"}:
        return DocumentElementType.LIST
    if name in {"li", "list-item"} or (
        name == "item" and parent_type == DocumentElementType.LIST
    ):
        return DocumentElementType.LIST_ITEM
    return DocumentElementType.OTHER


def _xml_element_provenance(
    element: ElementTree.Element,
    extractor: str,
) -> Provenance:
    metadata: list[tuple[str, str | int | float | bool | None]] = [
        ("xml_tag", _local_name(element.tag))
    ]
    if element.tag.startswith("{"):
        namespace, _, _ = element.tag[1:].partition("}")
        metadata.append(("xml_namespace", namespace))
    for key, value in element.attrib.items():
        if key.startswith("{"):
            namespace, _, local = key[1:].partition("}")
            metadata.append((f"xml_attribute:{namespace}:{local}", value))
        else:
            metadata.append((f"xml_attribute:{key}", value))
    return _element_provenance(extractor, tuple(metadata))


def _xml_append(
    element: ElementTree.Element,
    document: _StructuredDocument,
    *,
    parent_id: str,
    parent_type: DocumentElementType | None = None,
    table_row_index: int | None = None,
    table_column_index: int | None = None,
) -> str:
    name = _local_name(element.tag)
    element_type = _xml_element_type(name, parent_type)
    metadata = list(_xml_element_provenance(element, "xml").metadata)
    if name in _XML_ROW_TAGS and table_row_index is not None:
        metadata.append(("row_index", table_row_index))
    if name in _XML_CELL_TAGS and table_column_index is not None:
        metadata.append(("column_index", table_column_index))
    level = None
    if element_type == DocumentElementType.HEADING:
        level_value = next(
            (
                value
                for key, value in element.attrib.items()
                if _local_name(key) in {"level", "outline-level"}
            ),
            "1",
        )
        try:
            level = min(6, max(1, int(level_value)))
        except ValueError:
            level = 1
    node_id = document.begin(
        element_type,
        parent_id=parent_id,
        level=level,
        provenance=_element_provenance("xml", tuple(metadata)),
        evidence=(f"xml_element:{name}",),
        recognition=RecognitionType.EXPLICIT,
    )
    children = list(element)
    row_cells = [
        child for child in children if _local_name(child.tag) in _XML_CELL_TAGS
    ]
    is_row = name in _XML_ROW_TAGS and bool(row_cells)

    if is_row:
        cell_index = 0
        if element.text and element.text.strip():
            document.append(element.text)
        for child in children:
            child_name = _local_name(child.tag)
            if child_name in _XML_CELL_TAGS:
                if cell_index:
                    document.append("\t")
                _xml_append(
                    child,
                    document,
                    parent_id=node_id,
                    parent_type=element_type,
                    table_column_index=cell_index,
                )
                cell_index += 1
            else:
                _xml_append(
                    child,
                    document,
                    parent_id=node_id,
                    parent_type=element_type,
                )
            if child.tail and child.tail.strip():
                document.append(child.tail)
    else:
        attributes = " ".join(
            f"{_local_name(key)}={json.dumps(value, ensure_ascii=False)}"
            for key, value in element.attrib.items()
        )
        own_text = element.text or ""
        has_block_children = any(
            _local_name(child.tag) in _XML_BLOCK_TAGS | _XML_ROW_TAGS
            for child in children
        )
        if children and has_block_children and not own_text.strip():
            own_text = ""
        elif not children and not own_text.strip() and attributes:
            own_text = attributes
        document.append(own_text)
        previous_cell_block = False
        row_index = 0
        for child in children:
            child_name = _local_name(child.tag)
            is_block = (
                child_name in _XML_BLOCK_TAGS
                or child_name in _XML_ROW_TAGS
            )
            if element_type == DocumentElementType.CELL and is_block:
                if previous_cell_block:
                    document.append("\n\n")
            elif is_block:
                document.append("\n")
            _xml_append(
                child,
                document,
                parent_id=node_id,
                parent_type=element_type,
                table_row_index=(
                    row_index
                    if name in {"table", "tbl"}
                    and child_name in _XML_ROW_TAGS
                    else None
                ),
            )
            if name in {"table", "tbl"} and child_name in _XML_ROW_TAGS:
                row_index += 1
            if is_block and element_type != DocumentElementType.CELL:
                document.append("\n")
            if child.tail and (not is_block or child.tail.strip()):
                document.append(child.tail)
            if element_type == DocumentElementType.CELL and is_block:
                previous_cell_block = True
    document.end(node_id)
    return node_id


class XmlExtractor:
    name = "xml"
    extensions = frozenset({"xml"})

    def extract(self, path: Path) -> DocumentRepresentation:
        decoded_source = _decode_utf8(path)
        bom_removed = decoded_source.startswith("\ufeff")
        source = decoded_source.removeprefix("\ufeff")
        try:
            root = ElementTree.fromstring(source)
        except ElementTree.ParseError as exc:
            raise MalformedDocumentError(
                f"Le fichier XML {path.name!r} est malformé."
            ) from exc
        document = _StructuredDocument()
        try:
            _xml_append(
                root,
                document,
                parent_id=document.root_id,
            )
        except RecursionError as exc:
            raise MalformedDocumentError(
                f"Le fichier XML {path.name!r} est trop imbriqué pour être extrait."
            ) from exc
        document.trim()
        return _structured_representation(
            path,
            document,
            extractor=self.name,
            metadata=(("bom_removed", bom_removed),),
        )


# ---------------------------------------------------------------------------
# DOCX (WordprocessingML) extraction
# ---------------------------------------------------------------------------

_DOCX_MAIN_PART = "word/document.xml"
_DOCX_MAX_PART_BYTES = 256 * 1024 * 1024
_DOCX_MAX_TOTAL_BYTES = 640 * 1024 * 1024
_DOCX_MAX_MEMBERS = 20_000
_DOCX_MAX_COMPRESSION_RATIO = 400
_DOCX_MAX_NESTING = 24
_DOCX_MAX_CHART_POINTS = 200
_DOCX_MAX_SMARTART_NODES = 200

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _docx_attr(element: ElementTree.Element | None, name: str) -> str | None:
    if element is None:
        return None
    for key, value in element.attrib.items():
        if _local_name(key) == name:
            return value
    return None


def _docx_child(
    element: ElementTree.Element | None,
    name: str,
) -> ElementTree.Element | None:
    if element is None:
        return None
    for child in element:
        if _local_name(child.tag) == name:
            return child
    return None


def _docx_children(
    element: ElementTree.Element | None,
    *names: str,
) -> list[ElementTree.Element]:
    if element is None:
        return []
    wanted = set(names)
    return [child for child in element if _local_name(child.tag) in wanted]


def _docx_val(element: ElementTree.Element | None) -> str | None:
    return _docx_attr(element, "val")


def _docx_on_off(element: ElementTree.Element | None) -> bool | None:
    if element is None:
        return None
    value = _docx_attr(element, "val")
    if value is None:
        return True
    normalised = value.strip().casefold()
    if normalised in {"0", "false", "off", "none"}:
        return False
    if normalised in {"1", "true", "on"}:
        return True
    return None


def _docx_int(value: str | None, default: int | None = None) -> int | None:
    if value is None:
        return default
    try:
        return int(value.strip())
    except (TypeError, ValueError):
        return default


def _docx_merge(
    base: dict[str, object],
    override: dict[str, object],
) -> dict[str, object]:
    merged = dict(base)
    for key, value in override.items():
        if value is not None:
            merged[key] = value
    return merged


def _docx_plain_text(element: ElementTree.Element | None) -> str:
    """Collect the literal text of a WordprocessingML subtree.

    Used for removed revisions and for narrow textual payloads; it never
    interprets structure. Instructions and properties are skipped.
    """
    if element is None:
        return ""
    values: list[str] = []

    def visit(node: ElementTree.Element) -> None:
        name = _local_name(node.tag)
        if name in {"instrtext", "instr", "ppr", "rpr", "delinstrtext"}:
            return
        if name == "t" or name == "deltext":
            values.append(node.text or "")
            return
        if name == "tab" or name == "ptab":
            values.append("\t")
            return
        if name in {"br", "cr"}:
            values.append("\f" if _docx_attr(node, "type") == "page" else "\n")
            return
        if name == "sym":
            code = _docx_attr(node, "char")
            try:
                values.append(chr(int(code, 16))) if code else None
            except ValueError:
                pass
            return
        if name == "txbxcontent":
            return
        for child in node:
            visit(child)

    visit(element)
    return "".join(values)


def _docx_paragraph_has_content(paragraph: ElementTree.Element) -> bool:
    for node in paragraph.iter():
        name = _local_name(node.tag)
        if name in {"ppr", "rpr", "pstyle", "numpr"}:
            continue
        if name in {"t", "deltext"} and (node.text or "").strip():
            return True
        if name in {
            "tab",
            "ptab",
            "br",
            "cr",
            "drawing",
            "pict",
            "object",
            "sym",
            "footnotereference",
            "endnotereference",
            "commentreference",
            "fldchar",
            "fldsimple",
            "bookmarkstart",
            "notereference",
        }:
            return True
    return False


# -- Package access ---------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _DocxRelationship:
    identifier: str
    target: str
    relation_type: str
    external: bool = False


class _DocxPackage:
    """Read-only, resource-bounded access to a DOCX ZIP container."""

    def __init__(self, path: Path) -> None:
        data = _read_bytes(path)
        try:
            self._archive = zipfile.ZipFile(io.BytesIO(data))
            members = self._archive.infolist()
        except (zipfile.BadZipFile, OSError, ValueError) as exc:
            raise MalformedDocumentError(
                f"Le document DOCX {path.name!r} n'est pas une archive valide."
            ) from exc
        self.path = path
        self.degraded_parts: list[str] = []
        self._members: dict[str, zipfile.ZipInfo] = {}
        total_size = 0
        if len(members) > _DOCX_MAX_MEMBERS:
            self.close()
            raise MalformedDocumentError(
                f"Le document DOCX {path.name!r} contient trop de parties."
            )
        for info in members:
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/"):
                continue
            if info.flag_bits & 0x1:
                self.close()
                raise MalformedDocumentError(
                    f"Le document DOCX {path.name!r} contient une partie chiffrée."
                )
            if info.file_size > _DOCX_MAX_PART_BYTES:
                self.close()
                raise MalformedDocumentError(
                    f"Une partie du document DOCX {path.name!r} est trop volumineuse."
                )
            total_size += max(0, info.file_size)
            if total_size > _DOCX_MAX_TOTAL_BYTES:
                self.close()
                raise MalformedDocumentError(
                    f"Le document DOCX {path.name!r} dépasse la taille décompressée "
                    "autorisée."
                )
            if (
                info.compress_size > 0
                and info.file_size > 1024 * 1024
                and info.file_size / info.compress_size > _DOCX_MAX_COMPRESSION_RATIO
            ):
                self.close()
                raise MalformedDocumentError(
                    f"Le document DOCX {path.name!r} présente une compression "
                    "suspecte (archive potentiellement malveillante)."
                )
            self._members[name] = info
        self._xml_cache: dict[str, ElementTree.Element | None] = {}
        self._digest_cache: dict[str, str] = {}
        self._relationships: dict[str, dict[str, _DocxRelationship]] = {}

    def close(self) -> None:
        self._archive.close()

    @property
    def member_names(self) -> tuple[str, ...]:
        return tuple(self._members)

    def has(self, name: str) -> bool:
        return name in self._members

    def size(self, name: str) -> int | None:
        info = self._members.get(name)
        return info.file_size if info is not None else None

    def read(self, name: str) -> bytes | None:
        if name not in self._members:
            return None
        try:
            return self._archive.read(self._members[name])
        except (KeyError, OSError, zipfile.BadZipFile, RuntimeError) as exc:
            self.degraded_parts.append(f"{name}:illisible")
            _ = exc
            return None

    def digest(self, name: str) -> str | None:
        if name in self._digest_cache:
            return self._digest_cache[name]
        data = self.read(name)
        if data is None:
            return None
        digest = hashlib.sha256(data).hexdigest()[:32]
        self._digest_cache[name] = digest
        return digest

    def xml(self, name: str) -> ElementTree.Element | None:
        if name in self._xml_cache:
            return self._xml_cache[name]
        data = self.read(name)
        element = None
        if data is not None:
            try:
                element = ElementTree.fromstring(data)
            except ElementTree.ParseError:
                self.degraded_parts.append(f"{name}:xml_invalide")
        self._xml_cache[name] = element
        return element

    def require_xml(self, name: str) -> ElementTree.Element:
        if not self.has(name):
            raise MalformedDocumentError(
                f"Le document DOCX {self.path.name!r} ne contient pas {name!r}."
            )
        element = self.xml(name)
        if element is None:
            raise MalformedDocumentError(
                f"La partie {name!r} du document DOCX {self.path.name!r} est "
                "illisible ou malformée."
            )
        return element

    def relationships(self, part: str) -> dict[str, _DocxRelationship]:
        if part in self._relationships:
            return self._relationships[part]
        directory = posixpath.dirname(part)
        base = posixpath.basename(part)
        rels_name = posixpath.join(directory, "_rels", f"{base}.rels")
        root = self.xml(rels_name)
        relationships: dict[str, _DocxRelationship] = {}
        if root is not None:
            for element in root:
                if _local_name(element.tag) != "relationship":
                    continue
                identifier = _docx_attr(element, "id")
                target = _docx_attr(element, "target")
                if not identifier or not target:
                    continue
                target_mode = (_docx_attr(element, "targetmode") or "").casefold()
                external = target_mode == "external" or bool(
                    re.match(r"^(?:[a-z][a-z0-9+.-]*):", target, re.IGNORECASE)
                    or target.startswith("//")
                )
                resolved = (
                    target
                    if external
                    else posixpath.normpath(posixpath.join(directory, target.lstrip("/")))
                )
                relationships[identifier] = _DocxRelationship(
                    identifier=identifier,
                    target=resolved,
                    relation_type=_docx_attr(element, "type") or "",
                    external=external,
                )
        self._relationships[part] = relationships
        return relationships

    def part_by_relation_type(self, part: str, suffix: str) -> str | None:
        for relationship in self.relationships(part).values():
            if relationship.relation_type.endswith(suffix):
                return relationship.target
        return None


# -- Styles -----------------------------------------------------------------


def _docx_rpr(element: ElementTree.Element | None) -> dict[str, object]:
    props: dict[str, object] = {}
    if element is None:
        return props
    on_off = {
        "b": "bold",
        "i": "italic",
        "strike": "strikethrough",
        "dstrike": "double_strikethrough",
        "vanish": "hidden",
        "caps": "caps",
        "smallcaps": "small_caps",
        "outline": "outline",
        "shadow": "shadow",
        "emboss": "emboss",
        "imprint": "imprint",
    }
    for child in element:
        name = _local_name(child.tag)
        if name in on_off:
            value = _docx_on_off(child)
            if value is not None:
                props[on_off[name]] = value
        elif name == "u":
            value = (_docx_val(child) or "single").casefold()
            props["underline"] = None if value in {"none", "0", "false", "nil"} else value
        elif name == "vertalign":
            props["vertical_align"] = _docx_val(child)
        elif name == "color":
            props["color"] = _docx_val(child)
        elif name == "highlight":
            props["highlight"] = _docx_val(child)
        elif name == "shd":
            props["shading"] = _docx_attr(child, "fill") or _docx_val(child)
        elif name == "rstyle":
            props["run_style"] = _docx_val(child)
        elif name in {"sz", "szcs"}:
            props["font_size"] = _docx_val(child)
        elif name == "lang":
            props["language"] = _docx_val(child)
        elif name == "position":
            props["position"] = _docx_val(child)
        elif name == "w":
            props["character_scale"] = _docx_val(child)
        elif name == "em":
            props["emphasis"] = _docx_val(child)
        elif name == "rprchange":
            props["formatting_revision"] = True
    return props


def _docx_ppr(element: ElementTree.Element | None) -> dict[str, object]:
    props: dict[str, object] = {}
    if element is None:
        return props
    style = _docx_val(_docx_child(element, "pstyle"))
    if style:
        props["pstyle"] = style
    numbering = _docx_child(element, "numpr")
    if numbering is not None:
        num_id = _docx_val(_docx_child(numbering, "numid"))
        if num_id is not None:
            props["num_id"] = num_id
        level = _docx_int(_docx_val(_docx_child(numbering, "ilvl")))
        if level is not None:
            props["ilvl"] = max(0, min(8, level))
    outline = _docx_int(_docx_val(_docx_child(element, "outlinelvl")))
    if outline is not None:
        props["outline_level"] = max(0, outline)
    for name, key in (
        ("pagebreakbefore", "page_break_before"),
        ("keepnext", "keep_next"),
        ("keep lines".replace(" ", ""), "keep_lines"),
        ("contextualspacing", "contextual_spacing"),
    ):
        flag = _docx_on_off(_docx_child(element, name))
        if flag is not None:
            props[key] = flag
    alignment = _docx_val(_docx_child(element, "jc"))
    if alignment:
        props["alignment"] = alignment
    indentation = _docx_child(element, "ind")
    if indentation is not None:
        for attribute, key in (
            ("left", "indent_left"),
            ("right", "indent_right"),
            ("firstline", "indent_first_line"),
            ("hanging", "indent_hanging"),
        ):
            value = _docx_attr(indentation, attribute)
            if value is not None:
                props[key] = value
    rpr = _docx_rpr(_docx_child(element, "rpr"))
    if rpr:
        props["rpr"] = rpr
    return props


@dataclass(slots=True)
class _DocxStyle:
    style_id: str
    name: str | None
    style_type: str
    based_on: str | None
    ppr: dict[str, object]
    rpr: dict[str, object]
    is_default: bool


class _DocxStyles:
    def __init__(self, package: _DocxPackage, part: str | None) -> None:
        self._styles: dict[str, _DocxStyle] = {}
        self._cache: dict[str, dict[str, object]] = {}
        self._defaults_ppr: dict[str, object] = {}
        self._defaults_rpr: dict[str, object] = {}
        self.default_paragraph_style: str | None = None
        root = package.xml(part) if part else None
        if root is None:
            return
        defaults = _docx_child(root, "docdefaults")
        if defaults is not None:
            rpr_default = _docx_child(defaults, "rprdefault")
            ppr_default = _docx_child(defaults, "pprdefault")
            self._defaults_rpr = _docx_rpr(_docx_child(rpr_default, "rpr"))
            self._defaults_ppr = _docx_ppr(_docx_child(ppr_default, "ppr"))
        for element in root:
            if _local_name(element.tag) != "style":
                continue
            style_id = _docx_attr(element, "styleid")
            if not style_id:
                continue
            style_type = (_docx_attr(element, "type") or "paragraph").casefold()
            is_default = (_docx_attr(element, "default") or "").casefold() in {
                "1",
                "true",
                "on",
            }
            self._styles[style_id] = _DocxStyle(
                style_id=style_id,
                name=_docx_val(_docx_child(element, "name")),
                style_type=style_type,
                based_on=_docx_val(_docx_child(element, "basedon")),
                ppr=_docx_ppr(_docx_child(element, "ppr")),
                rpr=_docx_rpr(_docx_child(element, "rpr")),
                is_default=is_default,
            )
            if is_default and style_type == "paragraph":
                self.default_paragraph_style = style_id

    def resolved(self, style_id: str | None) -> dict[str, object]:
        key = style_id or ""
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        result: dict[str, object] = {
            "style_id": style_id,
            "name": None,
            "ppr": dict(self._defaults_ppr),
            "rpr": dict(self._defaults_rpr),
        }
        chain: list[_DocxStyle] = []
        seen: set[str] = set()
        current = style_id
        while current and current in self._styles and current not in seen:
            seen.add(current)
            style = self._styles[current]
            chain.append(style)
            current = style.based_on
        for style in reversed(chain):
            result["ppr"] = _docx_merge(result["ppr"], style.ppr)
            result["rpr"] = _docx_merge(result["rpr"], style.rpr)
            if style.name:
                result["name"] = style.name
        if chain:
            result["is_default"] = chain[-1].is_default
        self._cache[key] = result
        return result

    @property
    def defined(self) -> bool:
        return bool(self._styles)

    def character_properties(self, style_id: str | None) -> dict[str, object]:
        return dict(self.resolved(style_id)["rpr"])

    def heading_level(self, style_id: str | None) -> int | None:
        if not style_id:
            return None
        resolved = self.resolved(style_id)
        outline = resolved["ppr"].get("outline_level")
        if isinstance(outline, int):
            return min(outline + 1, 6)
        name = (resolved.get("name") or "").casefold()
        match = re.fullmatch(
            r"\s*(?:heading|titre|überschrift|titel|rubrik)\s*([1-9])\s*",
            name,
        )
        if match:
            return min(int(match.group(1)), 6)
        match = re.fullmatch(r"\s*(?:heading|titre)\s*([1-9])\s*", style_id.casefold())
        if match:
            return min(int(match.group(1)), 6)
        return None

    def style_name(self, style_id: str | None) -> str | None:
        if not style_id:
            return None
        return self.resolved(style_id).get("name")  # type: ignore[return-value]


# -- Numbering --------------------------------------------------------------

_DOCX_ROMAN_VALUES = (
    (1000, "m"),
    (900, "cm"),
    (500, "d"),
    (400, "cd"),
    (100, "c"),
    (90, "xc"),
    (50, "l"),
    (40, "xl"),
    (10, "x"),
    (9, "ix"),
    (5, "v"),
    (4, "iv"),
    (1, "i"),
)


def _docx_roman(number: int, *, upper: bool) -> str | None:
    if number <= 0 or number > 3999:
        return None
    remaining = number
    parts: list[str] = []
    for value, numeral in _DOCX_ROMAN_VALUES:
        while remaining >= value:
            parts.append(numeral)
            remaining -= value
    result = "".join(parts)
    return result.upper() if upper else result


def _docx_letters(number: int, *, upper: bool) -> str | None:
    if number <= 0:
        return None
    remaining = number
    result = ""
    while remaining > 0:
        remaining, remainder = divmod(remaining - 1, 26)
        result = chr(ord("a") + remainder) + result
    return result.upper() if upper else result


def _docx_ordinal(number: int) -> str:
    if 10 <= number % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def _docx_number_text(number_format: str, number: int) -> str | None:
    """Render a counter in an OOXML numbering format.

    Returns ``None`` when the format is not implemented so that callers can
    report the limitation instead of inventing a value.
    """
    fmt = number_format.strip().casefold()
    if fmt in {"decimal", "decimalzero"}:
        return f"{number:02d}" if fmt == "decimalzero" else str(number)
    if fmt == "upperroman":
        return _docx_roman(number, upper=True)
    if fmt == "lowerroman":
        return _docx_roman(number, upper=False)
    if fmt in {"upperletter", "lowerletter"}:
        return _docx_letters(number, upper=fmt == "upperletter")
    if fmt == "ordinal":
        return _docx_ordinal(number)
    if fmt == "hex":
        return f"{number:x}"
    if fmt == "decimalfullwidth":
        return "".join(chr(ord("０") + int(digit)) for digit in str(number))
    if fmt in {"decimalenclosedcircle", "decimalenclosedcirclechinese"}:
        circled = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
        return circled[number - 1] if 1 <= number <= len(circled) else str(number)
    if fmt in {"none", "nil"}:
        return ""
    return None


@dataclass(frozen=True, slots=True)
class _DocxNumberingLevel:
    level: int
    number_format: str
    level_text: str
    start: int
    suffix: str
    legal: bool


@dataclass(frozen=True, slots=True)
class _DocxMarker:
    text: str
    number_format: str
    level: int
    resolved: bool
    fallback: bool
    suffix: str


class _DocxNumbering:
    def __init__(self, package: _DocxPackage, part: str | None) -> None:
        self.levels: dict[str, dict[int, _DocxNumberingLevel]] = {}
        self._start_overrides: dict[tuple[str, int], int] = {}
        self._counters: dict[tuple[str, int], int] = {}
        self.definitions_read = False
        root = package.xml(part) if part else None
        if root is None:
            return
        abstracts: dict[str, dict[int, _DocxNumberingLevel]] = {}
        for element in root:
            name = _local_name(element.tag)
            if name == "abstractnum":
                abstract_id = _docx_attr(element, "abstractnumid")
                if abstract_id is None:
                    continue
                levels: dict[int, _DocxNumberingLevel] = {}
                for level_node in _docx_children(element, "lvl"):
                    level = _docx_int(_docx_attr(level_node, "ilvl"), 0) or 0
                    number_format = _docx_val(_docx_child(level_node, "numfmt"))
                    level_text = _docx_val(_docx_child(level_node, "lvltext"))
                    start = _docx_int(_docx_val(_docx_child(level_node, "start")), 1)
                    suffix = _docx_val(_docx_child(level_node, "suff")) or "tab"
                    levels[level] = _DocxNumberingLevel(
                        level=level,
                        number_format=number_format or "decimal",
                        level_text=level_text or "",
                        start=start or 1,
                        suffix=suffix,
                        legal=bool(_docx_on_off(_docx_child(level_node, "islgl"))),
                    )
                if levels:
                    abstracts[abstract_id] = levels
        for element in root:
            if _local_name(element.tag) != "num":
                continue
            num_id = _docx_attr(element, "numid")
            abstract_id = _docx_val(_docx_child(element, "abstractnumid"))
            if num_id is None or abstract_id is None:
                continue
            levels = dict(abstracts.get(abstract_id, {}))
            for override in _docx_children(element, "lvloverride"):
                level = _docx_int(_docx_attr(override, "ilvl"), 0) or 0
                start = _docx_int(_docx_val(_docx_child(override, "startoverride")))
                if start is not None:
                    self._start_overrides[(num_id, level)] = start
                replacement = _docx_child(override, "lvl")
                if replacement is not None:
                    number_format = _docx_val(_docx_child(replacement, "numfmt"))
                    level_text = _docx_val(_docx_child(replacement, "lvltext"))
                    levels[level] = _DocxNumberingLevel(
                        level=level,
                        number_format=number_format or "decimal",
                        level_text=level_text or "",
                        start=start
                        or _docx_int(_docx_val(_docx_child(replacement, "start")), 1)
                        or 1,
                        suffix=_docx_val(_docx_child(replacement, "suff")) or "tab",
                        legal=bool(_docx_on_off(_docx_child(replacement, "islgl"))),
                    )
            if levels:
                self.levels[num_id] = levels
        self.definitions_read = bool(self.levels)

    def marker(self, num_id: str, level: int) -> _DocxMarker:
        levels = self.levels.get(num_id)
        requested = level
        if not levels:
            return _DocxMarker(
                text="",
                number_format="unknown",
                level=requested,
                resolved=False,
                fallback=False,
                suffix="",
            )
        if level not in levels:
            level = max(levels)
        definition = levels[level]
        key = (num_id, level)
        start = self._start_overrides.get(key, definition.start)
        if key in self._counters:
            self._counters[key] += 1
        else:
            self._counters[key] = start
        for deeper in tuple(self._counters):
            if deeper[0] == num_id and deeper[1] > level:
                del self._counters[deeper]
        fallback = False
        if definition.number_format.strip().casefold() == "bullet":
            text = definition.level_text or "•"
        else:
            rendered, fallback = self._render_level_text(
                num_id,
                levels,
                definition,
                self._counters[key],
            )
            if not rendered:
                rendered, fallback = self._render_counter(definition, self._counters[key])
            text = rendered
        return _DocxMarker(
            text=text,
            number_format=definition.number_format,
            level=requested,
            resolved=True,
            fallback=fallback,
            suffix=definition.suffix,
        )

    def _render_counter(
        self,
        definition: _DocxNumberingLevel,
        counter: int,
    ) -> tuple[str, bool]:
        rendered = _docx_number_text(definition.number_format, counter)
        if rendered is None:
            return str(counter), True
        return rendered, False

    def _render_level_text(
        self,
        num_id: str,
        levels: dict[int, _DocxNumberingLevel],
        definition: _DocxNumberingLevel,
        counter: int,
    ) -> tuple[str, bool]:
        pattern = definition.level_text
        if not pattern:
            return "", False
        fallback = False

        def replace(match: re.Match[str]) -> str:
            nonlocal fallback
            position = int(match.group(1)) - 1
            target = levels.get(position)
            if target is None:
                fallback = True
                return ""
            value = self._counters.get((num_id, position))
            if value is None:
                value = self._start_overrides.get(
                    (num_id, position),
                    target.start,
                )
            if definition.legal:
                return str(value)
            rendered = _docx_number_text(target.number_format, value)
            if rendered is None:
                fallback = True
                return str(value)
            return rendered

        text = re.sub(r"%([1-9])", replace, pattern)
        return text, fallback


# -- Inline (run level) extraction -----------------------------------------


@dataclass(slots=True)
class _DocxSpan:
    start: int
    end: int
    element_type: DocumentElementType
    metadata: tuple[tuple[str, object], ...]
    evidence: tuple[str, ...] = ("docx_run",)
    recognition: RecognitionType = RecognitionType.EXPLICIT
    uncertain: bool = False


@dataclass(slots=True)
class _DocxContext:
    package: _DocxPackage
    styles: _DocxStyles
    numbering: _DocxNumbering
    relationships: dict[str, _DocxRelationship]
    notes: dict[str, dict[str, ElementTree.Element]] = field(default_factory=dict)
    note_numbers: dict[tuple[str, str], int] = field(default_factory=dict)
    comments: dict[str, dict[str, object]] = field(default_factory=dict)
    comment_anchors: dict[str, list[str]] = field(default_factory=dict)
    bookmarks: dict[str, str] = field(default_factory=dict)
    deletions: list[dict[str, object]] = field(default_factory=list)
    sections: list[dict[str, object]] = field(default_factory=list)
    unknown_elements: Counter[str] = field(default_factory=Counter)
    stats: Counter[str] = field(default_factory=Counter)
    image_parts: set[str] = field(default_factory=set)
    note_parts: dict[str, str] = field(default_factory=dict)
    comment_part: str | None = None


def _docx_formatting_metadata(
    props: dict[str, object],
) -> tuple[tuple[str, object], ...]:
    metadata: list[tuple[str, object]] = []
    for key in (
        "bold",
        "italic",
        "underline",
        "strikethrough",
        "double_strikethrough",
        "hidden",
        "caps",
        "small_caps",
        "outline",
        "shadow",
        "emboss",
        "imprint",
        "emphasis",
    ):
        value = props.get(key)
        if value:
            metadata.append((key, True if value is True else value))
    for key in (
        "color",
        "highlight",
        "shading",
        "vertical_align",
        "run_style",
        "font_size",
        "language",
        "position",
        "character_scale",
    ):
        value = props.get(key)
        if value:
            metadata.append((key, value))
    return tuple(metadata)


def _docx_field_parts(instruction: str) -> tuple[str, str | None, str | None]:
    stripped = instruction.strip()
    field_type = stripped.split(" ", 1)[0].upper() if stripped else ""
    target = None
    anchor = None
    match = re.search(r'HYPERLINK\s+(?:"([^"]*)"|(\S+))', stripped, re.IGNORECASE)
    if match:
        target = match.group(1) or match.group(2)
    anchor_match = re.search(r'\\l\s+"([^"]*)"', stripped)
    if anchor_match:
        anchor = anchor_match.group(1)
    ref_match = re.search(r"^\s*REF\s+(\S+)", stripped, re.IGNORECASE)
    if ref_match:
        anchor = ref_match.group(1).strip('"')
    return field_type, target, anchor


class _DocxInline:
    """Extracts paragraph-level content and its inline provenance."""

    def __init__(
        self,
        document: _StructuredDocument,
        context: _DocxContext,
        *,
        part: str,
        path: str,
        paragraph_props: dict[str, object],
    ) -> None:
        self.document = document
        self.context = context
        self.part = part
        self.path = path
        self.paragraph_props = paragraph_props
        self.spans: list[_DocxSpan] = []
        self.textboxes: list[ElementTree.Element] = []
        self.extra_blocks: list[tuple[str, tuple[tuple[str, object], ...]]] = []
        self.had_image = False
        self._fields: list[dict[str, object]] = []
        self._comment_ranges: dict[str, int] = {}
        self._depth = 0

    def add(self, text: str) -> tuple[int, int]:
        if not text:
            start = self.document.length
            return start, start
        return self.document.append(text)

    def span(
        self,
        start: int,
        end: int,
        element_type: DocumentElementType,
        metadata: tuple[tuple[str, object], ...],
        *,
        evidence: tuple[str, ...] = ("docx_run",),
        uncertain: bool = False,
    ) -> None:
        self.spans.append(
            _DocxSpan(
                start=start,
                end=end,
                element_type=element_type,
                metadata=(("docx_part", self.part), ("docx_path", self.path), *metadata),
                evidence=evidence,
                uncertain=uncertain,
            )
        )

    def read(self, paragraph: ElementTree.Element) -> None:
        base_rpr = dict(self.paragraph_props.get("rpr") or {})  # type: ignore[arg-type]
        self._walk(paragraph, base_rpr)

    # -- traversal ---------------------------------------------------------

    def _walk(
        self,
        node: ElementTree.Element,
        props: dict[str, object],
    ) -> None:
        self._depth += 1
        try:
            if self._depth > _DOCX_MAX_NESTING:
                self.context.stats["nesting_limit_reached"] += 1
                return
            for child in node:
                self._walk_node(child, props)
        finally:
            self._depth -= 1

    def _walk_node(
        self,
        node: ElementTree.Element,
        props: dict[str, object],
    ) -> None:
        name = _local_name(node.tag)
        if name == "instrtext":
            if self._fields:
                self._fields[-1]["instruction"].append(node.text or "")
            return
        if name == "r":
            run_props = self._run_properties(node, props)
            start = self.document.length
            self._walk(node, run_props)
            if self.document.length > start:
                metadata = _docx_formatting_metadata(run_props)
                if metadata:
                    self.span(
                        start,
                        self.document.length,
                        DocumentElementType.OTHER,
                        tuple(metadata),
                        evidence=("docx_run_formatting",),
                    )
            return
        if name == "hyperlink":
            self._hyperlink(node, props)
            return
        if name in {"ins", "moveto"}:
            revision = self._revision(node, "insertion")
            self.context.stats["insertion_count"] += 1
            start = self.document.length
            self._walk(node, props)
            if self.document.length > start:
                metadata: list[tuple[str, object]] = [
                    ("revision_type", "insertion"),
                    *revision,
                ]
                self.span(
                    start,
                    self.document.length,
                    DocumentElementType.OTHER,
                    tuple(metadata),
                    evidence=("docx_tracked_insertion",),
                )
            return
        if name in {"del", "movefrom"}:
            self.context.stats["deletion_count"] += 1
            deleted = _docx_plain_text(node)
            self.context.deletions.append(
                {
                    "text": deleted,
                    "author": _docx_attr(node, "author"),
                    "date": _docx_attr(node, "date"),
                    "path": self.path,
                    "kind": "moveFrom" if name == "movefrom" else "deletion",
                }
            )
            self.context.stats["deleted_characters"] += len(deleted)
            return
        if name == "fldsimple":
            self._simple_field(node, props)
            return
        if name == "bookmarkstart":
            bookmark = _docx_attr(node, "name")
            if bookmark:
                position = self.document.length
                self.context.bookmarks[bookmark] = self.path
                self.span(
                    position,
                    position,
                    DocumentElementType.OTHER,
                    (("bookmark_name", bookmark),),
                    evidence=("docx_bookmark",),
                )
            return
        if name == "commentrangestart":
            identifier = _docx_attr(node, "id")
            if identifier is not None:
                self._comment_ranges[identifier] = self.document.length
            return
        if name == "commentrangeend":
            identifier = _docx_attr(node, "id")
            if identifier is not None and identifier in self._comment_ranges:
                start = self._comment_ranges.pop(identifier)
                self._comment_span(identifier, start, self.document.length)
            return
        if name == "commentreference":
            identifier = _docx_attr(node, "id")
            if identifier is not None and identifier not in self._comment_ranges:
                position = self.document.length
                self._comment_span(identifier, position, position)
            return
        if name in {"drawing", "pict", "object"}:
            self._graphic(node)
            return
        if name == "sdt":
            content = _docx_child(node, "sdtcontent")
            if content is not None:
                self._walk(content, props)
            else:
                self._walk(node, props)
            return
        if name == "alternatecontent":
            choice = _docx_child(node, "choice")
            self._walk(choice if choice is not None else node, props)
            return
        if name in {
            "ppr",
            "rpr",
            "sdtpr",
            "sdtendpr",
            "prooferr",
            "bookmarkend",
            "proofErr".casefold(),
            "flddata",
        }:
            return
        if name == "txbxcontent":
            self.textboxes.append(node)
            return
        if name in {
            "t",
            "deltext",
            "tab",
            "ptab",
            "br",
            "cr",
            "sym",
            "nobreakhyphen",
            "softHyphen".casefold(),
            "lastrenderedpagebreak",
            "footnotereference",
            "endnotereference",
            "fldchar",
        }:
            self._text_node(node)
            return
        if len(node):
            self.context.unknown_elements[name] += 1
            self._walk(node, props)

    def _run_properties(
        self,
        run: ElementTree.Element,
        inherited: dict[str, object],
    ) -> dict[str, object]:
        direct = _docx_rpr(_docx_child(run, "rpr"))
        props = inherited
        run_style = direct.get("run_style")
        if isinstance(run_style, str) and run_style:
            props = _docx_merge(
                props,
                self.context.styles.character_properties(run_style),
            )
        if direct:
            props = _docx_merge(props, direct)
        return props

    def _hyperlink(
        self,
        node: ElementTree.Element,
        props: dict[str, object],
    ) -> None:
        relationship_id = _docx_attr(node, "id")
        anchor = _docx_attr(node, "anchor")
        metadata: list[tuple[str, object]] = []
        if relationship_id:
            relationship = self.context.relationships.get(relationship_id)
            if relationship is not None:
                metadata.append(("href", relationship.target))
                metadata.append(("relationship_id", relationship_id))
                metadata.append(("external", relationship.external))
        if anchor:
            metadata.append(("anchor", anchor))
            metadata.append(("anchor_resolved", anchor in self.context.bookmarks))
        start = self.document.length
        self._walk(node, props)
        self.context.stats["hyperlink_count"] += 1
        self.span(
            start,
            self.document.length,
            DocumentElementType.OTHER,
            tuple(metadata),
            evidence=("explicit_hyperlink",),
        )

    def _revision(
        self,
        node: ElementTree.Element,
        revision_type: str,
    ) -> tuple[tuple[str, object], ...]:
        metadata: list[tuple[str, object]] = []
        author = _docx_attr(node, "author")
        date = _docx_attr(node, "date")
        if author:
            metadata.append(("revision_author", author))
        if date:
            metadata.append(("revision_date", date))
        metadata.append(("revision_type", revision_type))
        return tuple(metadata)

    def _simple_field(
        self,
        node: ElementTree.Element,
        props: dict[str, object],
    ) -> None:
        instruction = _docx_attr(node, "instr") or ""
        field_type, target, anchor = _docx_field_parts(instruction)
        start = self.document.length
        self._walk(node, props)
        metadata: list[tuple[str, object]] = [
            ("field_type", field_type),
            ("field_instruction", instruction.strip()[:200]),
            ("field_result", self.document.length > start),
        ]
        if target:
            metadata.append(("field_target", target))
        if anchor:
            metadata.append(("field_target_anchor", anchor))
            metadata.append(("field_target_resolved", anchor in self.context.bookmarks))
        self.context.stats["field_count"] += 1
        self.span(
            start,
            self.document.length,
            DocumentElementType.OTHER,
            tuple(metadata),
            evidence=("docx_field",),
        )

    def _text_node(self, node: ElementTree.Element) -> None:
        name = _local_name(node.tag)
        if name in {"t", "deltext"}:
            self.add(node.text or "")
            return
        if name in {"tab", "ptab"}:
            self.add("\t")
            return
        if name in {"br", "cr"}:
            break_type = (_docx_attr(node, "type") or "").casefold()
            if break_type == "page":
                start = self.document.length
                self.add("\f")
                self.span(
                    start,
                    self.document.length,
                    DocumentElementType.PAGE_BREAK,
                    (("break_type", "page"),),
                    evidence=("explicit_page_break",),
                )
            elif break_type == "column":
                start = self.document.length
                self.add("\n")
                self.span(
                    start,
                    self.document.length,
                    DocumentElementType.OTHER,
                    (("break_type", "column"),),
                    evidence=("explicit_column_break",),
                )
            else:
                self.add("\n")
            return
        if name == "lastrenderedpagebreak":
            start = self.document.length
            self.add("\f")
            self.span(
                start,
                self.document.length,
                DocumentElementType.PAGE_BREAK,
                (("break_type", "last_rendered"),),
                evidence=("docx_last_rendered_page_break",),
            )
            return
        if name == "nobreakhyphen":
            self.add("\u2011")
            return
        if name == "softhyphen":
            self.add("\u00ad")
            return
        if name == "sym":
            code = _docx_attr(node, "char")
            try:
                self.add(chr(int(code, 16)) if code else "")
            except ValueError:
                self.context.stats["unresolved_symbols"] += 1
            return
        if name == "footnotereference" or name == "endnotereference":
            kind = "footnote" if name == "footnotereference" else "endnote"
            identifier = _docx_attr(node, "id") or ""
            number = self.context.note_numbers.get((kind, identifier))
            label = str(number) if number is not None else identifier
            start = self.document.length
            self.add(f"[{kind} {label}]")
            self.span(
                start,
                self.document.length,
                DocumentElementType.OTHER,
                (
                    ("note_type", kind),
                    ("note_id", identifier),
                    ("synthetic_marker", True),
                    ("note_available", (kind, identifier) in self.context.note_numbers),
                ),
                evidence=("docx_note_reference",),
            )
            self.context.stats[f"{kind}_reference_count"] += 1
            return
        if name == "fldchar":
            self._field_char(node)
            return

    def _field_char(self, node: ElementTree.Element) -> None:
        field_type = (_docx_attr(node, "fldchartype") or "").casefold()
        if field_type == "begin":
            self._fields.append({"instruction": [], "result_start": None})
            return
        if not self._fields:
            return
        field = self._fields[-1]
        if field_type == "separate":
            field["result_start"] = self.document.length
            return
        if field_type != "end":
            return
        self._fields.pop()
        instruction = "".join(field["instruction"])  # type: ignore[arg-type]
        start = field["result_start"]
        result_start = start if isinstance(start, int) else self.document.length
        resolved_type, target, anchor = _docx_field_parts(instruction)
        metadata: list[tuple[str, object]] = [
            ("field_type", resolved_type),
            ("field_instruction", instruction.strip()[:200]),
            ("field_result", isinstance(start, int) and self.document.length > result_start),
        ]
        if target:
            metadata.append(("field_target", target))
        if anchor:
            metadata.append(("field_target_anchor", anchor))
            metadata.append(("field_target_resolved", anchor in self.context.bookmarks))
        self.context.stats["field_count"] += 1
        self.span(
            result_start,
            self.document.length,
            DocumentElementType.OTHER,
            tuple(metadata),
            evidence=("docx_field",),
        )

    def _comment_span(self, identifier: str, start: int, end: int) -> None:
        comment = self.context.comments.get(identifier, {})
        metadata: list[tuple[str, object]] = [
            ("comment_id", identifier),
            ("comment_text_available", bool(comment.get("text"))),
            ("synthetic_marker", True),
        ]
        author = comment.get("author")
        date = comment.get("date")
        if author:
            metadata.append(("comment_author", author))
        if date:
            metadata.append(("comment_date", date))
        self.context.comment_anchors.setdefault(identifier, []).append(self.path)
        self.span(
            start,
            end,
            DocumentElementType.OTHER,
            tuple(metadata),
            evidence=("docx_comment_range",),
        )

    # -- embedded objects --------------------------------------------------

    def _graphic(self, node: ElementTree.Element) -> None:
        handled = False

        def visit(element: ElementTree.Element) -> None:
            nonlocal handled
            for child in element:
                name = _local_name(child.tag)
                if name == "txbxcontent":
                    self.textboxes.append(child)
                    handled = True
                    continue
                if name == "blip":
                    identifier = _docx_attr(child, "embed") or _docx_attr(child, "link")
                    if identifier:
                        self._image(node, identifier, "drawing")
                        handled = True
                    continue
                if name == "imagedata":
                    identifier = _docx_attr(child, "id")
                    if identifier:
                        self._image(node, identifier, "vml")
                        handled = True
                    continue
                if name == "chart":
                    identifier = _docx_attr(child, "id")
                    if identifier:
                        self._chart(identifier)
                        handled = True
                    continue
                if name == "relids":
                    identifier = _docx_attr(child, "dm")
                    if identifier:
                        self._smart_art(identifier)
                        handled = True
                    continue
                if name == "oleobject":
                    self._embedded_object(child)
                    handled = True
                    continue
                if name in {"del", "fallback"} and _local_name(element.tag) == "alternatecontent":
                    continue
                visit(child)

        visit(node)
        if not handled:
            names = sorted(
                {
                    _local_name(child.tag)
                    for child in node.iter()
                    if len(child)
                }
            )[:8]
            start = self.document.length
            self.add("[Unsupported graphic]")
            self.span(
                start,
                self.document.length,
                DocumentElementType.OTHER,
                (
                    ("graphic_interpreted", False),
                    ("graphic_elements", ",".join(names)),
                ),
                evidence=("docx_uninterpreted_graphic",),
                uncertain=True,
            )
            self.context.stats["unsupported_graphic_count"] += 1

    def _image(
        self,
        node: ElementTree.Element,
        relationship_id: str,
        kind: str,
    ) -> None:
        relationship = self.context.relationships.get(relationship_id)
        description = ""
        title = ""
        name = ""
        for candidate in node.iter():
            if _local_name(candidate.tag) != "docpr":
                continue
            description = _docx_attr(candidate, "descr") or ""
            title = _docx_attr(candidate, "title") or ""
            name = _docx_attr(candidate, "name") or ""
            break
        width = height = None
        for candidate in node.iter():
            if _local_name(candidate.tag) not in {"extent", "ext"}:
                continue
            width = _docx_int(_docx_attr(candidate, "cx"))
            height = _docx_int(_docx_attr(candidate, "cy"))
            break
        anchored = any(_local_name(item.tag) == "anchor" for item in node.iter())
        part = relationship.target if relationship and not relationship.external else None
        metadata: list[tuple[str, object]] = [
            ("image", True),
            ("relationship_id", relationship_id),
            ("image_position", "anchor" if anchored else ("vml" if kind == "vml" else "inline")),
            ("external", bool(relationship.external) if relationship else None),
            ("alternate_text", description or None),
            ("image_title", title or None),
            ("image_name", name or None),
        ]
        if part:
            metadata.append(("image_part", part))
            metadata.append(("image_format", posixpath.splitext(part)[1].lstrip(".").lower() or None))
            metadata.append(("image_size_bytes", self.context.package.size(part)))
            digest = self.context.package.digest(part)
            metadata.append(("image_sha256", digest))
            metadata.append(("image_repeated", part in self.context.image_parts))
            repeated = part in self.context.image_parts
            self.context.image_parts.add(part)
            if not repeated:
                self.context.stats["image_count"] += 1
        elif relationship is not None:
            metadata.append(("image_target", relationship.target))
        if width is not None:
            metadata.append(("width_emu", width))
            metadata.append(("width_cm", round(width / 360000, 3)))
        if height is not None:
            metadata.append(("height_emu", height))
            metadata.append(("height_cm", round(height / 360000, 3)))
        label = description or title or name
        if not label and part:
            label = posixpath.basename(part)
        start = self.document.length
        self.add(f"[Image: {label}]" if label else "[Image]")
        self.span(
            start,
            self.document.length,
            DocumentElementType.IMAGE,
            tuple(metadata),
            evidence=("docx_drawing_image",),
        )
        self.had_image = True

    def _chart(self, relationship_id: str) -> None:
        relationship = self.context.relationships.get(relationship_id)
        if relationship is None or relationship.external:
            self._unresolved_graphic("chart", relationship_id)
            return
        root = self.context.package.xml(relationship.target)
        if root is None:
            self._unresolved_graphic("chart", relationship_id)
            return
        chart_types: list[str] = []
        plot_area = next(
            (item for item in root.iter() if _local_name(item.tag) == "plotarea"),
            None,
        )
        if plot_area is not None:
            for child in plot_area:
                name = _local_name(child.tag)
                if name.endswith("chart") and name != "chart":
                    chart_types.append(name[: -len("chart")])
        title = ""
        title_element = next(
            (item for item in root.iter() if _local_name(item.tag) == "title"),
            None,
        )
        if title_element is not None:
            title = " ".join(
                (item.text or "").strip()
                for item in title_element.iter()
                if _local_name(item.tag) == "t" and (item.text or "").strip()
            )
        lines: list[str] = []
        points = 0
        truncated = False
        for series in (
            item for item in root.iter() if _local_name(item.tag) == "ser"
        ):
            if points >= _DOCX_MAX_CHART_POINTS:
                truncated = True
                break
            series_name = ""
            text_node = _docx_child(series, "tx")
            if text_node is not None:
                series_name = _docx_plain_text(text_node).strip()
            if not series_name:
                str_cache = next(
                    (
                        item
                        for item in series.iter()
                        if _local_name(item.tag) == "strcache"
                    ),
                    None,
                )
                if str_cache is not None:
                    first_point = next(
                        (
                            item
                            for item in str_cache.iter()
                            if _local_name(item.tag) == "pt"
                        ),
                        None,
                    )
                    if first_point is not None:
                        series_name = "".join(
                            item.text or ""
                            for item in first_point.iter()
                            if _local_name(item.tag) in {"v", "t"}
                        ).strip()
            categories = self._chart_cache(_docx_child(series, "cat"))
            values = self._chart_cache(_docx_child(series, "val"))
            pairs = []
            for index, value in enumerate(values):
                if points >= _DOCX_MAX_CHART_POINTS:
                    truncated = True
                    break
                label = categories[index] if index < len(categories) else str(index + 1)
                pairs.append(f"{label}={value}")
                points += 1
            if pairs:
                prefix = f'{series_name}: ' if series_name else ""
                lines.append(prefix + "; ".join(pairs))
        label = title or ", ".join(chart_types) or "chart"
        block = [f"[Chart: {label}]"]
        block.extend(lines)
        metadata: list[tuple[str, object]] = [
            ("chart", True),
            ("chart_part", relationship.target),
            ("chart_type", ",".join(chart_types) or None),
            ("chart_title", title or None),
            ("chart_series_count", len(lines)),
            ("chart_point_count", points),
            ("chart_data_truncated", truncated),
            ("chart_data_source", "cached_values"),
        ]
        self.extra_blocks.append(("\n".join(block), tuple(metadata)))
        self.context.stats["chart_count"] += 1

    def _chart_cache(self, container: ElementTree.Element | None) -> list[str]:
        if container is None:
            return []
        cache = next(
            (
                item
                for item in container.iter()
                if _local_name(item.tag) in {"strcache", "numcache", "strlit", "numlit"}
            ),
            None,
        )
        if cache is None:
            return []
        values = [
            (item.text or "").strip()
            for item in cache.iter()
            if _local_name(item.tag) == "v"
        ]
        return values

    def _smart_art(self, relationship_id: str) -> None:
        relationship = self.context.relationships.get(relationship_id)
        if relationship is None or relationship.external:
            self._unresolved_graphic("smartart", relationship_id)
            return
        root = self.context.package.xml(relationship.target)
        if root is None:
            self._unresolved_graphic("smartart", relationship_id)
            return
        texts: dict[str, str] = {}
        types: dict[str, str] = {}
        for point in (item for item in root.iter() if _local_name(item.tag) == "pt"):
            identifier = _docx_attr(point, "modelid")
            if not identifier:
                continue
            texts[identifier] = " ".join(
                (item.text or "").strip()
                for item in point.iter()
                if _local_name(item.tag) == "t" and (item.text or "").strip()
            )
            types[identifier] = (_docx_attr(point, "type") or "").casefold()
        parents: dict[str, str] = {}
        for connection in (
            item for item in root.iter() if _local_name(item.tag) == "cxn"
        ):
            if (_docx_attr(connection, "type") or "").casefold() not in {"parof", "paroftrans"}:
                continue
            source = _docx_attr(connection, "srcid")
            destination = _docx_attr(connection, "destid")
            if source and destination:
                parents.setdefault(source, destination)
        children: dict[str, list[str]] = {}
        for child, parent in parents.items():
            children.setdefault(parent, []).append(child)
        roots = [
            identifier
            for identifier in texts
            if identifier not in parents and types.get(identifier) in {"doc", ""}
        ]
        if not roots:
            roots = [identifier for identifier in texts if identifier not in parents]
        if not roots:
            self._unresolved_graphic("smartart", relationship_id)
            return
        lines: list[str] = []
        visited = 0
        truncated = False

        def walk(identifier: str, depth: int) -> None:
            nonlocal visited, truncated
            if visited >= _DOCX_MAX_SMARTART_NODES:
                truncated = True
                return
            visited += 1
            lines.append(f"{'  ' * depth}- {texts.get(identifier) or identifier}")
            for child in children.get(identifier, []):
                walk(child, depth + 1)

        walk(roots[0], 0)
        if len(lines) == 1 and not children:
            for identifier in texts:
                if identifier != roots[0]:
                    lines.append(f"- {texts[identifier] or identifier}")
        label = texts.get(roots[0]) or "SmartArt"
        block = [f"[SmartArt: {label}]", *lines]
        self.extra_blocks.append(
            (
                "\n".join(block),
                (
                    ("smartart", True),
                    ("smartart_part", relationship.target),
                    ("smartart_node_count", visited),
                    ("smartart_truncated", truncated),
                ),
            )
        )
        self.context.stats["smartart_count"] += 1

    def _embedded_object(self, node: ElementTree.Element) -> None:
        relationship_id = _docx_attr(node, "id")
        prog_id = _docx_attr(node, "progid") or ""
        linked = (_docx_attr(node, "type") or "").casefold() == "link"
        relationship = (
            self.context.relationships.get(relationship_id)
            if relationship_id
            else None
        )
        metadata: list[tuple[str, object]] = [
            ("embedded_object", True),
            ("object_prog_id", prog_id or None),
            ("object_linked", linked),
            ("relationship_id", relationship_id),
            ("object_interpreted", False),
        ]
        if relationship is not None:
            metadata.append(("object_part", relationship.target))
            if not relationship.external:
                metadata.append(
                    ("object_size_bytes", self.context.package.size(relationship.target))
                )
                metadata.append(
                    ("object_sha256", self.context.package.digest(relationship.target))
                )
        label = prog_id or (posixpath.basename(relationship.target) if relationship else "object")
        start = self.document.length
        self.add(f"[{'Linked' if linked else 'Embedded'} object: {label}]")
        self.span(
            start,
            self.document.length,
            DocumentElementType.OTHER,
            tuple(metadata),
            evidence=("docx_embedded_object",),
            uncertain=True,
        )
        self.context.stats["embedded_object_count"] += 1

    def _unresolved_graphic(self, kind: str, relationship_id: str) -> None:
        start = self.document.length
        self.add(f"[Unresolved {kind}]")
        self.span(
            start,
            self.document.length,
            DocumentElementType.OTHER,
            (
                ("graphic_interpreted", False),
                ("relationship_id", relationship_id),
                ("graphic_kind", kind),
            ),
            evidence=("docx_unresolved_relationship",),
            uncertain=True,
        )
        self.context.stats["unresolved_graphic_count"] += 1
# -- Block structure --------------------------------------------------------


@dataclass(slots=True)
class _DocxCellLayout:
    column: int
    span: int
    merge: str
    origin_row: int | None = None
    row_span: int | None = None


def _docx_section_properties(
    section: ElementTree.Element,
) -> tuple[tuple[tuple[str, object], ...], dict[str, object]]:
    metadata: list[tuple[str, object]] = []
    values: dict[str, object] = {}
    break_type = (_docx_val(_docx_child(section, "type")) or "").casefold()
    if break_type:
        metadata.append(("section_break_type", break_type))
        values["break_type"] = break_type
    page_size = _docx_child(section, "pgsz")
    if page_size is not None:
        width = _docx_int(_docx_attr(page_size, "w"))
        height = _docx_int(_docx_attr(page_size, "h"))
        orientation = (_docx_attr(page_size, "orient") or "").casefold()
        if not orientation:
            orientation = "landscape" if width and height and width > height else "portrait"
        metadata.append(("orientation", orientation))
        if width is not None:
            metadata.append(("page_width_twips", width))
        if height is not None:
            metadata.append(("page_height_twips", height))
        values["orientation"] = orientation
    margins = _docx_child(section, "pgmar")
    if margins is not None:
        for attribute, key in (
            ("top", "margin_top"),
            ("bottom", "margin_bottom"),
            ("left", "margin_left"),
            ("right", "margin_right"),
            ("header", "margin_header"),
            ("footer", "margin_footer"),
            ("gutter", "gutter"),
        ):
            value = _docx_int(_docx_attr(margins, attribute))
            if value is not None:
                metadata.append((key, value))
    columns = _docx_child(section, "cols")
    if columns is not None:
        count = _docx_int(_docx_attr(columns, "num"))
        if count is not None:
            metadata.append(("columns", count))
            values["columns"] = count
    metadata.append(("page_break", break_type in {"nextpage", "oddpage", "evenpage"}))
    return tuple(metadata), values


class _DocxBlockReader:
    """Walks WordprocessingML block content into the shared document model."""

    def __init__(
        self,
        context: _DocxContext,
        document: _StructuredDocument,
        *,
        part: str,
        path_prefix: str,
    ) -> None:
        self.context = context
        self.document = document
        self.part = part
        self.path_prefix = path_prefix
        self._list_stack: list[dict[str, object]] = []
        self._last_image_path: str | None = None
        self._table_depth = 0

    # -- dispatch ----------------------------------------------------------

    def read_children(
        self,
        container: ElementTree.Element,
        *,
        parent_id: str | None = None,
        path: str,
        separator: str = "\n\n",
        extra_metadata: tuple[tuple[str, object], ...] = (),
    ) -> None:
        counters: Counter[str] = Counter()
        produced = False
        for element in list(container):
            name = _local_name(element.tag)
            if name == "p":
                counters["p"] += 1
                block_path = f"{path}/p[{counters['p']}]"
                if self._paragraph(
                    element,
                    parent_id=parent_id,
                    path=block_path,
                    extra_metadata=extra_metadata,
                    separator=separator,
                    produced=produced,
                ):
                    produced = True
                continue
            if name == "tbl":
                counters["tbl"] += 1
                block_path = f"{path}/tbl[{counters['tbl']}]"
                if produced:
                    self.document.append(separator)
                self._table(
                    element,
                    parent_id=parent_id,
                    path=block_path,
                    extra_metadata=extra_metadata,
                )
                produced = True
                continue
            if name == "sectpr":
                self._section(element, path=f"{path}/sectPr")
                continue
            if name == "sdt":
                content = _docx_child(element, "sdtcontent")
                if content is not None:
                    counters["sdt"] += 1
                    self.read_children(
                        content,
                        parent_id=parent_id,
                        path=f"{path}/sdt[{counters['sdt']}]",
                        separator=separator,
                        extra_metadata=extra_metadata,
                    )
                    produced = True
                continue
            if name == "altchunk":
                relationship_id = _docx_attr(element, "id")
                relationship = self.context.relationships.get(relationship_id or "")
                if produced:
                    self.document.append(separator)
                self._marker_block(
                    "[Embedded content]",
                    parent_id,
                    metadata=(
                        ("embedded_content", True),
                        ("relationship_id", relationship_id),
                        ("embedded_part", relationship.target if relationship else None),
                        ("embedded_interpreted", False),
                    ),
                    evidence=("docx_alt_chunk",),
                    uncertain=True,
                )
                produced = True
                continue
            if name in {"tcpr", "trpr", "tblpr", "tblgrid", "bookmarkstart", "bookmarkend"}:
                continue
            if len(element):
                self.context.unknown_elements[name] += 1
                self.read_children(
                    element,
                    parent_id=parent_id,
                    path=path,
                    separator=separator,
                    extra_metadata=extra_metadata,
                )
        self.close_lists()

    def _marker_block(
        self,
        text: str,
        parent_id: str | None,
        *,
        metadata: tuple[tuple[str, object], ...],
        evidence: tuple[str, ...],
        uncertain: bool = False,
    ) -> None:
        element_id = self.document.begin(
            DocumentElementType.OTHER,
            parent_id=parent_id,
            provenance=_element_provenance(
                "docx",
                (("docx_part", self.part), *metadata),
            ),
            evidence=evidence,
            recognition=RecognitionType.EXPLICIT,
            uncertain=uncertain,
        )
        self.document.append(text)
        self.document.end(element_id)

    # -- paragraphs --------------------------------------------------------

    def _paragraph(
        self,
        paragraph: ElementTree.Element,
        *,
        parent_id: str | None,
        path: str,
        extra_metadata: tuple[tuple[str, object], ...],
        separator: str,
        produced: bool,
    ) -> bool:
        ppr = _docx_child(paragraph, "ppr")
        direct = _docx_ppr(ppr)
        style_id = direct.get("pstyle") or self.context.styles.default_paragraph_style
        style = (
            self.context.styles.resolved(style_id)
            if style_id
            else {"ppr": {}, "rpr": {}, "name": None}
        )
        props = dict(style["ppr"])  # type: ignore[arg-type]
        props.update(direct)
        props["rpr"] = _docx_merge(
            dict(style["rpr"]),  # type: ignore[arg-type]
            dict(props.get("rpr") or {}),  # type: ignore[arg-type]
        )
        style_name = (style.get("name") or "").casefold()
        heading_level = (
            self.context.styles.heading_level(style_id) if style_id else None
        )
        num_id = props.get("num_id")
        num_id = str(num_id) if num_id is not None else None
        raw_level = props.get("ilvl")
        requested_level = raw_level if isinstance(raw_level, int) else 0
        is_list = bool(num_id) and num_id != "0"
        marker = (
            self.context.numbering.marker(num_id, requested_level)
            if is_list and num_id is not None
            else None
        )
        resolved_list = bool(
            is_list
            and marker is not None
            and marker.resolved
        )
        unknown_numbering = bool(
            is_list
            and marker is not None
            and not marker.resolved
        )
        if not _docx_paragraph_has_content(paragraph) and not is_list:
            return False

        metadata: list[tuple[str, object]] = [
            ("docx_part", self.part),
            ("docx_path", path),
            *extra_metadata,
        ]
        if style_id:
            metadata.append(("style_id", style_id))
        if style.get("name"):
            metadata.append(("style_name", style["name"]))
        paragraph_id = _docx_attr(paragraph, "paraid")
        if paragraph_id:
            metadata.append(("para_id", paragraph_id))
        for key in (
            "alignment",
            "indent_left",
            "indent_right",
            "indent_first_line",
            "indent_hanging",
            "keep_next",
            "keep_lines",
            "contextual_spacing",
        ):
            if key in props:
                metadata.append((key, props[key]))

        uncertain = False
        mark_rpr = _docx_child(ppr, "rpr")
        if mark_rpr is not None:
            for revision in _docx_children(mark_rpr, "ins", "del"):
                revision_name = _local_name(revision.tag)
                metadata.append(
                    ("paragraph_mark_revision", "insertion" if revision_name == "ins" else "deletion")
                )
                author = _docx_attr(revision, "author")
                date = _docx_attr(revision, "date")
                if author:
                    metadata.append(("revision_author", author))
                if date:
                    metadata.append(("revision_date", date))
                if revision_name == "del":
                    metadata.append(("paragraph_mark_deleted", True))

        prefix = ""
        if unknown_numbering:
            element_type = DocumentElementType.LIST_ITEM
            level = requested_level + 1
            evidence = ("docx_numbering_properties",)
            uncertain = True
            metadata.append(("numbering_id", num_id))
            metadata.append(("numbering_level", requested_level))
            metadata.append(("numbering_format", "unknown"))
            metadata.append(("numbering_resolved", False))
        elif is_list:
            element_type = DocumentElementType.LIST_ITEM
            level = None
            evidence = ("docx_numbering_properties",)
            metadata.append(("numbering_id", num_id))
            metadata.append(("numbering_level", requested_level))
            if marker is None:
                uncertain = True
            else:
                metadata.append(("numbering_format", marker.number_format))
                metadata.append(("numbering_resolved", marker.resolved))
                metadata.append(("numbering_level_used", marker.level))
                if marker.fallback:
                    metadata.append(("numbering_render_fallback", True))
                if not marker.resolved:
                    uncertain = True
                if marker.text:
                    prefix = marker.text + (
                        "" if marker.suffix.casefold() == "nothing" else " "
                    )
        elif heading_level is not None:
            element_type = DocumentElementType.HEADING
            level = heading_level
            prefix = "#" * heading_level + " "
            evidence = ("docx_heading_style",)
        elif style_name in {"title", "titre"}:
            element_type = DocumentElementType.HEADING
            level = 1
            prefix = "# "
            evidence = ("docx_title_style",)
        elif style_name in {"caption", "légende", "legende"}:
            element_type = DocumentElementType.CAPTION
            level = None
            evidence = ("docx_caption_style",)
            if self._last_image_path:
                metadata.append(("caption_of", self._last_image_path))
        else:
            element_type = DocumentElementType.PARAGRAPH
            level = None
            evidence = ("docx_body_paragraph",)
            if style_name.startswith(("toc", "table of contents", "sommaire")):
                metadata.append(("toc_entry", True))

        if produced:
            self.document.append(separator)
        element_start = self.document.length
        if resolved_list:
            _, element_id = self._enter_item(
                num_id or "",
                requested_level,
                metadata=tuple(metadata),
                uncertain=uncertain,
            )
        elif unknown_numbering:
            self.close_lists()
            element_id = self.document.begin(
                DocumentElementType.LIST_ITEM,
                parent_id=parent_id,
                level=requested_level + 1,
                provenance=_element_provenance("docx", tuple(metadata)),
                evidence=("docx_numbering_properties",),
                recognition=RecognitionType.EXPLICIT,
                uncertain=True,
            )
        else:
            self.close_lists()
            element_id = self.document.begin(
                element_type,
                parent_id=parent_id,
                level=level,
                provenance=_element_provenance("docx", tuple(metadata)),
                evidence=evidence,
                recognition=RecognitionType.EXPLICIT,
                uncertain=uncertain,
            )

        if prefix:
            self.document.append(prefix)
        inline = _DocxInline(
            self.document,
            self.context,
            part=self.part,
            path=path,
            paragraph_props=props,
        )
        inline.read(paragraph)
        for span in inline.spans:
            span_parent_id = (
                parent_id
                if span.element_type is DocumentElementType.IMAGE and parent_id is not None
                else element_id
            )
            self.document.add_span(
                span.element_type,
                span.start,
                span.end,
                parent_id=span_parent_id,
                provenance=_element_provenance("docx", span.metadata),
                evidence=span.evidence,
                recognition=span.recognition,
                uncertain=span.uncertain,
            )
        for index, textbox in enumerate(inline.textboxes, start=1):
            self.read_children(
                textbox,
                parent_id=element_id,
                path=f"{path}/textbox[{index}]",
                separator="\n",
                extra_metadata=(("text_box", True),),
            )
        if not resolved_list:
            self.document.end(element_id)

        for text, block_metadata in inline.extra_blocks:
            self._marker_block(
                text,
                parent_id,
                metadata=block_metadata,
                evidence=("docx_graphic_data",),
            )

        if props.get("page_break_before"):
            self.document.add_span(
                DocumentElementType.PAGE_BREAK,
                element_start,
                element_start,
                parent_id=parent_id,
                provenance=_element_provenance(
                    "docx",
                    (("docx_part", self.part), ("break_type", "paragraph_property")),
                ),
                evidence=("docx_page_break_before",),
                recognition=RecognitionType.EXPLICIT,
            )
        section = _docx_child(ppr, "sectpr")
        if section is not None:
            self._section(section, path=f"{path}/sectPr")

        if inline.had_image:
            self._last_image_path = path
        elif element_type is DocumentElementType.CAPTION or not inline.had_image:
            self._last_image_path = None
        return True

    # -- lists -------------------------------------------------------------

    def _new_list(
        self,
        num_id: str,
        parent_id: str | None,
        level: int,
    ) -> dict[str, object]:
        list_id = self.document.begin(
            DocumentElementType.LIST,
            parent_id=parent_id,
            level=level + 1,
            provenance=_element_provenance(
                "docx",
                (
                    ("docx_part", self.part),
                    ("numbering_id", num_id),
                    ("numbering_level", level),
                ),
            ),
            evidence=("docx_numbering_properties",),
            recognition=RecognitionType.EXPLICIT,
        )
        return {
            "num_id": num_id,
            "list_id": list_id,
            "item_id": None,
            "item_open": False,
            "level": level,
        }

    def _close_deeper(self, level: int) -> None:
        while len(self._list_stack) > level + 1:
            entry = self._list_stack.pop()
            item_id = entry["item_id"]
            if entry["item_open"] and isinstance(item_id, str):
                self.document.end(item_id)
                entry["item_open"] = False
            self.document.end(entry["list_id"])  # type: ignore[arg-type]

    def close_lists(self) -> None:
        while self._list_stack:
            entry = self._list_stack.pop()
            item_id = entry["item_id"]
            if entry["item_open"] and isinstance(item_id, str):
                self.document.end(item_id)
                entry["item_open"] = False
            self.document.end(entry["list_id"])  # type: ignore[arg-type]

    def _enter_item(
        self,
        num_id: str,
        level: int,
        *,
        metadata: tuple[tuple[str, object], ...],
        uncertain: bool,
    ) -> tuple[str, str]:
        requested = max(0, min(level, 8))
        self._close_deeper(requested)
        if not self._list_stack:
            self._list_stack.append(self._new_list(num_id, None, 0))
            requested = 0
        elif self._list_stack[0]["num_id"] != num_id:
            self.close_lists()
            self._list_stack.append(self._new_list(num_id, None, 0))
            requested = 0
        while requested > len(self._list_stack) - 1:
            parent_entry = self._list_stack[-1]
            parent_item = parent_entry["item_id"]
            if not isinstance(parent_item, str):
                requested = len(self._list_stack) - 1
                break
            next_level = len(self._list_stack)
            self._list_stack.append(
                self._new_list(num_id, parent_item, next_level)
            )
        entry = self._list_stack[requested]
        if entry["num_id"] != num_id:
            parent_id = (
                self._list_stack[requested - 1]["item_id"] if requested > 0 else None
            )
            if requested == 0:
                self.close_lists()
            else:
                self._close_deeper(requested - 1)
            self._list_stack.append(
                self._new_list(
                    num_id,
                    parent_id if isinstance(parent_id, str) else None,
                    requested,
                )
            )
            entry = self._list_stack[requested]
        if entry["item_open"] and isinstance(entry["item_id"], str):
            self.document.end(entry["item_id"])
            entry["item_open"] = False
        structural_level = int(entry["level"])
        item_id = self.document.begin(
            DocumentElementType.LIST_ITEM,
            parent_id=entry["list_id"],  # type: ignore[arg-type]
            level=structural_level + 1,
            provenance=_element_provenance("docx", metadata),
            evidence=("docx_numbering_properties",),
            recognition=RecognitionType.EXPLICIT,
            uncertain=uncertain,
        )
        entry["item_id"] = item_id
        entry["item_open"] = True
        return entry["list_id"], item_id  # type: ignore[return-value]

    # -- tables ------------------------------------------------------------

    def _table(
        self,
        table: ElementTree.Element,
        *,
        parent_id: str | None,
        path: str,
        extra_metadata: tuple[tuple[str, object], ...],
    ) -> None:
        self.close_lists()
        self._table_depth += 1
        try:
            if self._table_depth > _DOCX_MAX_NESTING:
                self._marker_block(
                    "[Table nesting limit reached]",
                    parent_id,
                    metadata=(("nested_depth_limit", True),),
                    evidence=("docx_nesting_limit",),
                    uncertain=True,
                )
                return
            rows = _docx_children(table, "tr")
            layouts = self._table_layout(rows)
            grid = _docx_child(table, "tblgrid")
            grid_widths = [
                _docx_int(_docx_attr(column, "w"))
                for column in _docx_children(grid, "gridcol")
            ]
            grid_columns = len(grid_widths) or max(
                (sum(cell.span for cell in row) for row in layouts),
                default=0,
            )
            table_properties = self._table_properties(table, grid_columns)
            metadata: list[tuple[str, object]] = [
                ("docx_part", self.part),
                ("docx_path", path),
                *extra_metadata,
                *table_properties,
            ]
            table_id = self.document.begin(
                DocumentElementType.TABLE,
                parent_id=parent_id,
                provenance=_element_provenance("docx", tuple(metadata)),
                evidence=("docx_table_grid",),
                recognition=RecognitionType.EXPLICIT,
            )
            for row_index, row in enumerate(rows):
                if row_index:
                    self.document.append("\n")
                row_properties = self._row_properties(
                    row,
                    row_index,
                    grid_columns,
                    path=f"{path}/tr[{row_index + 1}]",
                )
                row_id = self.document.begin(
                    DocumentElementType.ROW,
                    parent_id=table_id,
                    provenance=_element_provenance("docx", tuple(row_properties)),
                    evidence=("docx_table_row",),
                    recognition=RecognitionType.EXPLICIT,
                )
                row_cells = _docx_children(row, "tc")
                for cell_index, cell in enumerate(row_cells):
                    if cell_index:
                        self.document.append("\t")
                    layout = (
                        layouts[row_index][cell_index]
                        if cell_index < len(layouts[row_index])
                        else _DocxCellLayout(column=cell_index, span=1, merge="none")
                    )
                    cell_metadata = self._cell_properties(
                        cell,
                        layout,
                        cell_index,
                        path=f"{path}/tr[{row_index + 1}]/tc[{cell_index + 1}]",
                    )
                    cell_id = self.document.begin(
                        DocumentElementType.CELL,
                        parent_id=row_id,
                        provenance=_element_provenance("docx", tuple(cell_metadata)),
                        evidence=("docx_table_cell",),
                        recognition=RecognitionType.EXPLICIT,
                    )
                    direct_text = "".join(cell.itertext()).strip()
                    block_children = any(
                        _local_name(child.tag) in {"p", "tbl", "sdt", "txbxcontent"}
                        for child in cell
                    )
                    if direct_text and not block_children:
                        direct_path = (
                            "%s/tr[%d]/tc[%d]"
                            % (path, row_index + 1, cell_index + 1)
                        )
                        paragraph_id = self.document.begin(
                            DocumentElementType.PARAGRAPH,
                            parent_id=cell_id,
                            provenance=_element_provenance(
                                "docx",
                                (
                                    ("docx_part", self.part),
                                    ("docx_path", direct_path),
                                    ("table_cell", True),
                                ),
                            ),
                            evidence=("docx_table_cell_text",),
                            recognition=RecognitionType.EXPLICIT,
                        )
                        self.document.append(direct_text)
                        self.document.end(paragraph_id)
                    self.read_children(
                        cell,
                        parent_id=cell_id,
                        path=f"{path}/tr[{row_index + 1}]/tc[{cell_index + 1}]",
                        separator="\n",
                        extra_metadata=(
                            ("docx_part", self.part),
                            ("table_cell", True),
                        ),
                    )
                    self.document.end(cell_id)
                self.document.end(row_id)
            self.document.end(table_id)
        finally:
            self._table_depth -= 1

    def _table_layout(
        self,
        rows: list[ElementTree.Element],
    ) -> list[list[_DocxCellLayout]]:
        layouts: list[list[_DocxCellLayout]] = []
        for row in rows:
            trpr = _docx_child(row, "trpr")
            column = _docx_int(_docx_val(_docx_child(trpr, "gridbefore")), 0) or 0
            cells: list[_DocxCellLayout] = []
            for cell in _docx_children(row, "tc"):
                tcpr = _docx_child(cell, "tcpr")
                span = max(
                    1,
                    _docx_int(_docx_val(_docx_child(tcpr, "gridspan")), 1) or 1,
                )
                merge_node = _docx_child(tcpr, "vmerge")
                if merge_node is None:
                    merge = "none"
                else:
                    merge = (
                        "restart"
                        if (_docx_val(merge_node) or "continue").casefold() == "restart"
                        else "continue"
                    )
                cells.append(
                    _DocxCellLayout(column=column, span=span, merge=merge)
                )
                column += span
            layouts.append(cells)
        for row_index, cells in enumerate(layouts):
            for cell in cells:
                if cell.merge == "restart":
                    span_rows = 1
                    for next_index in range(row_index + 1, len(layouts)):
                        cover = next(
                            (
                                candidate
                                for candidate in layouts[next_index]
                                if candidate.column == cell.column
                            ),
                            None,
                        )
                        if cover is None or cover.merge != "continue":
                            break
                        cover.origin_row = row_index
                        span_rows += 1
                    cell.row_span = span_rows
                elif cell.merge == "continue":
                    origin = None
                    for previous in range(row_index - 1, -1, -1):
                        cover = next(
                            (
                                candidate
                                for candidate in layouts[previous]
                                if candidate.column == cell.column
                            ),
                            None,
                        )
                        if cover is None:
                            break
                        if cover.merge == "restart":
                            origin = previous
                            break
                        if cover.merge != "continue":
                            break
                    cell.origin_row = origin
        return layouts

    def _table_properties(
        self,
        table: ElementTree.Element,
        grid_columns: int,
    ) -> tuple[tuple[str, object], ...]:
        tblpr = _docx_child(table, "tblpr")
        metadata: list[tuple[str, object]] = [
            ("column_count", grid_columns),
            ("table_rows", len(_docx_children(table, "tr"))),
        ]
        style = _docx_val(_docx_child(tblpr, "tblstyle"))
        if style:
            metadata.append(("table_style_id", style))
            style_name = self.context.styles.style_name(style)
            if style_name:
                metadata.append(("table_style_name", style_name))
        width = _docx_child(tblpr, "tblw")
        if width is not None:
            metadata.append(("table_width", _docx_attr(width, "w")))
            metadata.append(("table_width_type", _docx_attr(width, "type")))
        borders = _docx_child(tblpr, "tblborders")
        if borders is None:
            metadata.append(("table_borders", "unspecified"))
        else:
            values = [
                (_docx_val(child) or "").casefold() for child in borders
            ]
            metadata.append(
                (
                    "table_borders",
                    "none"
                    if values and all(value in {"nil", "none", "0"} for value in values)
                    else "present",
                )
            )
        layout = _docx_val(_docx_child(tblpr, "tblayout"))
        if layout:
            metadata.append(("table_layout", layout))
        return tuple(metadata)

    def _row_properties(
        self,
        row: ElementTree.Element,
        row_index: int,
        grid_columns: int,
        *,
        path: str,
    ) -> tuple[tuple[str, object], ...]:
        trpr = _docx_child(row, "trpr")
        header_row = bool(_docx_on_off(_docx_child(trpr, "tblheader")))
        metadata: list[tuple[str, object]] = [
            ("docx_part", self.part),
            ("docx_path", path),
            ("row_index", row_index),
            ("first_row", row_index == 0),
            ("header_row", header_row),
            ("grid_columns", grid_columns),
        ]
        before = _docx_int(_docx_val(_docx_child(trpr, "gridbefore")))
        after = _docx_int(_docx_val(_docx_child(trpr, "gridafter")))
        if before:
            metadata.append(("grid_before", before))
        if after:
            metadata.append(("grid_after", after))
        height = _docx_child(trpr, "trheight")
        if height is not None:
            metadata.append(("row_height", _docx_int(_docx_attr(height, "val"))))
            metadata.append(("row_height_rule", _docx_attr(height, "hrule")))
        for revision in _docx_children(trpr, "ins", "del"):
            name = _local_name(revision.tag)
            metadata.append(("row_revision", "insertion" if name == "ins" else "deletion"))
            author = _docx_attr(revision, "author")
            if author:
                metadata.append(("revision_author", author))
        return tuple(metadata)

    def _cell_properties(
        self,
        cell: ElementTree.Element,
        layout: _DocxCellLayout,
        cell_index: int,
        *,
        path: str,
    ) -> tuple[tuple[str, object], ...]:
        tcpr = _docx_child(cell, "tcpr")
        metadata: list[tuple[str, object]] = [
            ("docx_part", self.part),
            ("docx_path", path),
            ("cell_index", cell_index),
            ("column_index", layout.column),
            ("column_span", layout.span),
            ("vertical_merge", layout.merge),
        ]
        if layout.row_span is not None:
            metadata.append(("row_span", layout.row_span))
        if layout.origin_row is not None:
            metadata.append(("merged_from_row", layout.origin_row))
        width = _docx_child(tcpr, "tcw")
        if width is not None:
            metadata.append(("cell_width", _docx_int(_docx_attr(width, "w"))))
            metadata.append(("cell_width_type", _docx_attr(width, "type")))
        shading = _docx_child(tcpr, "shd")
        if shading is not None:
            fill = _docx_attr(shading, "fill")
            if fill:
                metadata.append(("cell_shading", fill))
        vertical = _docx_val(_docx_child(tcpr, "valign"))
        if vertical:
            metadata.append(("vertical_alignment", vertical))
        for revision in _docx_children(tcpr, "cellins", "celldel", "ins", "del"):
            name = _local_name(revision.tag)
            metadata.append(
                (
                    "cell_revision",
                    "insertion" if name in {"cellins", "ins"} else "deletion",
                )
            )
        return tuple(metadata)

    # -- sections ----------------------------------------------------------

    def _section(self, section: ElementTree.Element, *, path: str) -> None:
        index = len(self.context.sections) + 1
        property_metadata, values = _docx_section_properties(section)
        references: dict[str, list[dict[str, object]]] = {
            "header": [],
            "footer": [],
        }
        for kind in ("header", "footer"):
            for reference in _docx_children(section, f"{kind}reference"):
                relationship_id = _docx_attr(reference, "id")
                relationship = (
                    self.context.relationships.get(relationship_id or "")
                )
                references[kind].append(
                    {
                        "type": _docx_attr(reference, "type") or "default",
                        "part": relationship.target if relationship else None,
                        "relationship_id": relationship_id,
                    }
                )
        metadata: list[tuple[str, object]] = [
            ("docx_part", self.part),
            ("docx_path", path),
            ("section_index", index),
            *property_metadata,
            ("header_reference_count", len(references["header"])),
            ("footer_reference_count", len(references["footer"])),
        ]
        position = self.document.length
        self.document.add_span(
            DocumentElementType.SECTION,
            position,
            position,
            provenance=_element_provenance("docx", tuple(metadata)),
            evidence=("docx_section_properties",),
            recognition=RecognitionType.EXPLICIT,
        )
        self.context.sections.append(
            {
                "index": index,
                "path": path,
                "header_references": references["header"],
                "footer_references": references["footer"],
                **values,
            }
        )
# -- Supplementary parts ----------------------------------------------------


def _docx_related_part(
    package: _DocxPackage,
    relationships: dict[str, _DocxRelationship],
    suffix: str,
    fallback: str,
) -> str | None:
    for relationship in relationships.values():
        if relationship.relation_type.endswith(suffix):
            return relationship.target
    if package.has(fallback):
        return fallback
    return None


def _docx_load_notes(context: _DocxContext) -> None:
    for kind, suffix, fallback in (
        ("footnote", "/footnotes", "word/footnotes.xml"),
        ("endnote", "/endnotes", "word/endnotes.xml"),
    ):
        part = _docx_related_part(
            context.package,
            context.relationships,
            suffix,
            fallback,
        )
        if part is None:
            continue
        root = context.package.xml(part)
        if root is None:
            continue
        notes: dict[str, ElementTree.Element] = {}
        sequential = 0
        for element in root:
            if _local_name(element.tag) != kind:
                continue
            note_type = (_docx_attr(element, "type") or "").casefold()
            if note_type in {
                "separator",
                "continuationseparator",
                "continuationnotice",
            }:
                continue
            identifier = _docx_attr(element, "id")
            if identifier is None or identifier in {"-1", "0"}:
                continue
            sequential += 1
            notes[identifier] = element
            context.note_numbers[(kind, identifier)] = sequential
        if notes:
            context.notes[kind] = notes
            context.note_parts[kind] = part


def _docx_load_comments(context: _DocxContext) -> None:
    part = _docx_related_part(
        context.package,
        context.relationships,
        "/comments",
        "word/comments.xml",
    )
    if part is None:
        return
    root = context.package.xml(part)
    if root is None:
        return
    for element in root:
        if _local_name(element.tag) != "comment":
            continue
        identifier = _docx_attr(element, "id")
        if identifier is None:
            continue
        paragraphs = _docx_children(element, "p")
        text = "\n".join(
            value
            for value in (
                _docx_plain_text(paragraph).strip() for paragraph in paragraphs
            )
            if value
        )
        context.comments[identifier] = {
            "author": _docx_attr(element, "author"),
            "date": _docx_attr(element, "date"),
            "initials": _docx_attr(element, "initials"),
            "text": text,
            "paragraph_count": len(paragraphs),
        }
    if context.comments:
        context.comment_part = part


def _docx_heading_block(
    document: _StructuredDocument,
    title: str,
    *,
    level: int,
    metadata: tuple[tuple[str, object], ...] = (),
) -> str:
    element_id = document.begin(
        DocumentElementType.HEADING,
        level=level,
        provenance=_element_provenance(
            "docx",
            (("docx_part", _DOCX_MAIN_PART), ("synthetic", True), *metadata),
        ),
        evidence=("docx_supplementary_section",),
        recognition=RecognitionType.EXPLICIT,
    )
    document.append("#" * level + " " + title)
    document.end(element_id)
    document.append("\n\n")
    return element_id


def _docx_write_supplementary(
    context: _DocxContext,
    document: _StructuredDocument,
) -> None:
    document_part = _DOCX_MAIN_PART
    parts: dict[str, dict[str, object]] = {}
    for section in context.sections:
        for kind in ("header", "footer"):
            for reference in section.get(f"{kind}_references", []):  # type: ignore[union-attr]
                part = reference.get("part")
                if not part:
                    continue
                entry = parts.setdefault(
                    str(part),
                    {"kind": kind, "references": []},
                )
                entry["references"].append(  # type: ignore[union-attr]
                    f"{kind}:{reference.get('type')}@section{section.get('index')}"
                )
    if parts:
        if document.length:
            document.append("\n\n")
        _docx_heading_block(
            document,
            "Supplementary content — headers and footers",
            level=1,
            metadata=(("supplementary_section", "headers_footers"),),
        )
        for part, entry in parts.items():
            root = context.package.xml(part)
            if root is None:
                continue
            references = ", ".join(entry["references"])  # type: ignore[arg-type]
            _docx_heading_block(
                document,
                f"{str(entry['kind']).capitalize()} — {posixpath.basename(part)} ({references})",
                level=2,
                metadata=(
                    ("supplementary_section", "header_footer"),
                    ("docx_part", part),
                    ("supplementary_references", references),
                ),
            )
            reader = _DocxBlockReader(
                context,
                document,
                part=part,
                path_prefix=str(entry["kind"]),
            )
            reader.read_children(
                root,
                path=str(entry["kind"]),
                extra_metadata=(
                    ("supplementary_section", "header_footer"),
                    ("supplementary_references", references),
                ),
            )

    for kind, title in (("footnote", "Footnotes"), ("endnote", "Endnotes")):
        notes = context.notes.get(kind)
        part = context.note_parts.get(kind)
        if not notes or not part:
            continue
        if document.length:
            document.append("\n\n")
        _docx_heading_block(
            document,
            f"Supplementary content — {title}",
            level=1,
            metadata=(
                ("supplementary_section", kind),
                ("docx_part", part),
            ),
        )
        reader = _DocxBlockReader(
            context,
            document,
            part=part,
            path_prefix=kind,
        )
        for identifier, element in notes.items():
            number = context.note_numbers.get((kind, identifier))
            label = f"[{kind} {number if number is not None else identifier}]"
            label_metadata: tuple[tuple[str, object], ...] = (
                ("docx_part", part),
                ("supplementary_section", kind),
                ("note_type", kind),
                ("note_id", identifier),
                ("note_number", number),
            )
            label_id = document.begin(
                DocumentElementType.PARAGRAPH,
                provenance=_element_provenance("docx", label_metadata),
                evidence=("docx_note_content",),
                recognition=RecognitionType.EXPLICIT,
            )
            document.append(label)
            document.end(label_id)
            document.append("\n")
            reader.read_children(
                element,
                path=f"{kind}[{identifier}]",
                separator="\n",
                extra_metadata=(
                    ("supplementary_section", kind),
                    ("note_id", identifier),
                ),
            )
            document.append("\n")

    if context.comments:
        if document.length:
            document.append("\n\n")
        _docx_heading_block(
            document,
            "Supplementary content — comments",
            level=1,
            metadata=(
                ("supplementary_section", "comments"),
                ("docx_part", context.comment_part),
            ),
        )
        for identifier, comment in context.comments.items():
            author = comment.get("author")
            date = comment.get("date")
            detail = ", ".join(
                str(value) for value in (author, date) if value
            )
            label = f"[comment {identifier}]"
            if detail:
                label += f" {detail}"
            text = str(comment.get("text") or "")
            body = f"{label}: {text}" if text else f"{label} (no text)"
            comment_id = document.begin(
                DocumentElementType.PARAGRAPH,
                provenance=_element_provenance(
                    "docx",
                    (
                        ("docx_part", context.comment_part),
                        ("supplementary_section", "comments"),
                        ("comment_id", identifier),
                        ("comment_author", author),
                        ("comment_date", date),
                        ("comment_initials", comment.get("initials")),
                        ("comment_text_available", bool(text)),
                        (
                            "comment_anchor_paths",
                            ";".join(context.comment_anchors.get(identifier, [])),
                        ),
                    ),
                ),
                evidence=("docx_comment_content",),
                recognition=RecognitionType.EXPLICIT,
            )
            document.append(body)
            document.end(comment_id)
            document.append("\n\n")

    if context.deletions:
        if document.length:
            document.append("\n\n")
        _docx_heading_block(
            document,
            "Supplementary content — tracked deletions",
            level=1,
            metadata=(("supplementary_section", "revisions"),),
        )
        for index, deletion in enumerate(context.deletions, start=1):
            author = deletion.get("author")
            date = deletion.get("date")
            detail = ", ".join(str(value) for value in (author, date) if value)
            label = f"[deleted {index}]"
            if detail:
                label += f" {detail}"
            text = str(deletion.get("text") or "")
            body = f"{label}: {text}" if text else f"{label} (no text)"
            deletion_id = document.begin(
                DocumentElementType.PARAGRAPH,
                provenance=_element_provenance(
                    "docx",
                    (
                        ("docx_part", document_part),
                        ("supplementary_section", "revisions"),
                        ("revision_type", str(deletion.get("kind") or "deletion")),
                        ("revision_author", author),
                        ("revision_date", date),
                        ("revision_source_path", deletion.get("path")),
                        ("synthetic", True),
                    ),
                ),
                evidence=("docx_tracked_deletion",),
                recognition=RecognitionType.EXPLICIT,
            )
            document.append(body)
            document.end(deletion_id)
            document.append("\n")


# -- Metadata ---------------------------------------------------------------


def _docx_document_metadata(
    package: _DocxPackage,
) -> tuple[tuple[str, object], ...]:
    metadata: list[tuple[str, object]] = []
    core = package.xml("docProps/core.xml")
    if core is not None:
        for element in core.iter():
            name = _local_name(element.tag)
            value = (element.text or "").strip()
            if name and value and name not in {"coreproperties"}:
                metadata.append((f"core_{name}", value))
    app = package.xml("docProps/app.xml")
    if app is not None:
        allowed = {
            "application",
            "appversion",
            "pages",
            "words",
            "characters",
            "company",
            "template",
            "docsecurity",
        }
        for element in app.iter():
            name = _local_name(element.tag)
            value = (element.text or "").strip()
            if name in allowed and value:
                metadata.append((f"app_{name}", value))
    return tuple(metadata)


def _docx_diagnostics(
    context: _DocxContext,
    package: _DocxPackage,
    document: _StructuredDocument,
    styles: _DocxStyles,
) -> tuple[tuple[str, object], ...]:
    counts = Counter(element.element_type for element in document.elements())
    stats = context.stats
    unknown = ";".join(
        f"{name}:{count}"
        for name, count in context.unknown_elements.most_common(10)
    )
    metadata: list[tuple[str, object]] = [
        ("docx_part_count", len(package.member_names)),
        (
            "docx_degraded_parts",
            ",".join(sorted(set(package.degraded_parts))) or None,
        ),
        ("docx_styles_defined", styles.defined),
        ("numbering_definitions_read", context.numbering.definitions_read),
        ("section_count", len(context.sections)),
        ("hyperlink_count", stats["hyperlink_count"]),
        ("image_count", stats["image_count"]),
        ("chart_count", stats["chart_count"]),
        ("smartart_count", stats["smartart_count"]),
        ("embedded_object_count", stats["embedded_object_count"]),
        ("unsupported_graphic_count", stats["unsupported_graphic_count"]),
        ("unresolved_graphic_count", stats["unresolved_graphic_count"]),
        ("footnote_count", len(context.notes.get("footnote", {}))),
        ("endnote_count", len(context.notes.get("endnote", {}))),
        ("comment_count", len(context.comments)),
        ("insertion_count", stats["insertion_count"]),
        ("deletion_count", stats["deletion_count"]),
        ("deleted_characters", stats["deleted_characters"]),
        (
            "has_tracked_changes",
            bool(stats["insertion_count"] or stats["deletion_count"]),
        ),
        ("paragraph_count", counts[DocumentElementType.PARAGRAPH]),
        ("heading_count", counts[DocumentElementType.HEADING]),
        ("list_item_count", counts[DocumentElementType.LIST_ITEM]),
        ("table_count", counts[DocumentElementType.TABLE]),
        ("cell_count", counts[DocumentElementType.CELL]),
        ("image_element_count", counts[DocumentElementType.IMAGE]),
        ("page_break_count", counts[DocumentElementType.PAGE_BREAK]),
        ("revision_view", "final"),
        ("docx_unknown_elements", unknown or None),
        ("docx_nesting_limit_reached", stats["nesting_limit_reached"]),
    ]
    return tuple(metadata)


# -- Extractor --------------------------------------------------------------


class DocxExtractor:
    name = "docx"
    extensions = frozenset({"docx"})

    def extract(self, path: Path) -> DocumentRepresentation:
        package = _DocxPackage(path)
        try:
            return self._extract(path, package)
        finally:
            package.close()

    def _extract(
        self,
        path: Path,
        package: _DocxPackage,
    ) -> DocumentRepresentation:
        root = package.require_xml(_DOCX_MAIN_PART)
        relationships = package.relationships(_DOCX_MAIN_PART)
        styles_part = package.part_by_relation_type(_DOCX_MAIN_PART, "/styles")
        if styles_part is None and package.has("word/styles.xml"):
            styles_part = "word/styles.xml"
        numbering_part = package.part_by_relation_type(_DOCX_MAIN_PART, "/numbering")
        if numbering_part is None and package.has("word/numbering.xml"):
            numbering_part = "word/numbering.xml"
        context = _DocxContext(
            package=package,
            styles=_DocxStyles(package, styles_part),
            numbering=_DocxNumbering(package, numbering_part),
            relationships=relationships,
        )
        _docx_load_notes(context)
        _docx_load_comments(context)

        body = next(
            (
                element
                for element in root.iter()
                if _local_name(element.tag) == "body"
            ),
            None,
        )
        if body is None:
            raise MalformedDocumentError(
                f"Le document DOCX {path.name!r} ne contient pas de corps."
            )

        document = _StructuredDocument()
        reader = _DocxBlockReader(
            context,
            document,
            part=_DOCX_MAIN_PART,
            path_prefix="body",
        )
        reader.read_children(body, path="body")
        _docx_write_supplementary(context, document)
        document.trim()
        document._draft(document.root_id).provenance = _element_provenance(
            "docx",
            (
                ("docx_part", _DOCX_MAIN_PART),
                ("container", "document"),
            ),
        )

        metadata = (
            *_docx_document_metadata(package),
            *_docx_diagnostics(context, package, document, context.styles),
        )
        return _structured_representation(
            path,
            document,
            extractor=self.name,
            metadata=metadata,
        )


def _odt_element_text(element: ElementTree.Element) -> str:
    name = _local_name(element.tag)
    if name == "list":
        return "\n".join(
            _odt_element_text(child)
            for child in element
            if _local_name(child.tag) == "list-item"
        )

    if name == "list-item":
        contents = []
        for child in element:
            child_name = _local_name(child.tag)
            content = _odt_element_text(child).strip("\r\n")
            if child_name == "list":
                content = "\n".join(
                    f"  {line}" for line in content.splitlines()
                )
            if content:
                contents.append(content)
        return "- " + "\n".join(contents) if contents else ""

    if name in _ODT_ROW_TAGS:
        cells = [
            _odt_element_text(child).strip("\r\n")
            for child in element
            if _local_name(child.tag) in _ODT_CELL_TAGS
        ]
        if cells:
            return "\t".join(cells)

    if name in _ODT_CELL_TAGS:
        return "".join(
            _odt_element_text(child)
            for child in element
        ).strip("\r\n")

    values = [element.text or ""]
    for child in element:
        child_name = _local_name(child.tag)
        content = _odt_element_text(child)
        if child_name in _XML_BLOCK_TAGS or child_name in _ODT_ROW_TAGS:
            values.extend(("\n", content, "\n"))
        else:
            values.append(content)
        if child.tail:
            values.append(child.tail)
    text = "".join(values)
    if name == "h":
        level = next(
            (
                value
                for key, value in element.attrib.items()
                if _local_name(key) == "outline-level"
            ),
            "1",
        )
        try:
            prefix = "#" * min(6, max(1, int(level)))
        except ValueError:
            prefix = "#"
        return f"{prefix} {text}"
    return text


def _odt_metadata(
    archive: zipfile.ZipFile,
) -> tuple[tuple[str, str | int | float | bool | None], ...]:
    try:
        xml = archive.read("meta.xml")
    except KeyError:
        return ()
    root = ElementTree.fromstring(xml)
    allowed = {
        "title",
        "subject",
        "creator",
        "description",
        "keyword",
        "creation-date",
        "date",
        "language",
        "initial-creator",
    }
    return tuple(
        (f"meta_{_local_name(element.tag)}", element.text.strip())
        for element in root.iter()
        if _local_name(element.tag) in allowed
        and element.text
        and element.text.strip()
    )


def _odt_list_styles(
    content_root: ElementTree.Element,
    styles_root: ElementTree.Element | None,
) -> dict[str, str]:
    roots = (content_root, styles_root)
    result = {}
    for root in roots:
        if root is None:
            continue
        for element in root.iter():
            if _local_name(element.tag) != "list-style":
                continue
            name = next(
                (
                    value
                    for key, value in element.attrib.items()
                    if _local_name(key) == "name"
                ),
                None,
            )
            kinds = {
                _local_name(child.tag)
                for child in element
            }
            if name and "list-level-style-number" in kinds:
                result[name] = "numbered"
            elif name and "list-level-style-bullet" in kinds:
                result[name] = "bulleted"
    return result


def _odt_attributes(
    element: ElementTree.Element,
) -> tuple[tuple[str, str | int | float | bool | None], ...]:
    return tuple(
        (
            f"odt_attribute:{_local_name(key)}",
            value,
        )
        for key, value in element.attrib.items()
    )


def _formatting_whitespace(value: str | None) -> bool:
    return bool(
        value
        and not value.strip()
        and ("\n" in value or "\r" in value)
    )


def _odt_append(
    element: ElementTree.Element,
    document: _StructuredDocument,
    *,
    parent_id: str,
    parent_type: DocumentElementType | None = None,
    list_level: int = 0,
    list_styles: dict[str, str] | None = None,
    cell_content: bool = False,
    table_row_index: int | None = None,
    table_column_index: int | None = None,
) -> str:
    name = _local_name(element.tag)
    if name in {"table", "table-row"}:
        element_type = (
            DocumentElementType.TABLE
            if name == "table"
            else DocumentElementType.ROW
        )
    elif name in _ODT_CELL_TAGS:
        element_type = DocumentElementType.CELL
    elif name == "h":
        element_type = DocumentElementType.HEADING
    elif name == "p":
        element_type = DocumentElementType.PARAGRAPH
    elif name == "list":
        element_type = DocumentElementType.LIST
    elif name == "list-item":
        element_type = DocumentElementType.LIST_ITEM
    elif name == "caption":
        element_type = DocumentElementType.CAPTION
    else:
        element_type = DocumentElementType.OTHER

    level = None
    if name == "h":
        outline = next(
            (
                value
                for key, value in element.attrib.items()
                if _local_name(key) == "outline-level"
            ),
            "1",
        )
        try:
            level = min(6, max(1, int(outline)))
        except ValueError:
            level = 1
    elif name == "list":
        level = max(1, list_level + 1)
    elif name == "list-item":
        level = max(
            1,
            list_level
            if parent_type == DocumentElementType.LIST
            else list_level + 1,
        )

    metadata = list(_odt_attributes(element))
    if name == "table-row" and table_row_index is not None:
        metadata.append(("row_index", table_row_index))
    if name in _ODT_CELL_TAGS and table_column_index is not None:
        metadata.append(("column_index", table_column_index))
    if name in {"a", "hyperlink"}:
        href = next(
            (
                value
                for key, value in element.attrib.items()
                if _local_name(key) == "href"
            ),
            None,
        )
        if href:
            metadata.append(("href", href))
    if name == "list":
        style_name = next(
            (
                value
                for key, value in element.attrib.items()
                if _local_name(key) == "style-name"
            ),
            None,
        )
        if style_name:
            metadata.append(("list_style_name", style_name))
            if list_styles and style_name in list_styles:
                metadata.append(("list_kind", list_styles[style_name]))
    if name in _ODT_CELL_TAGS:
        for key, label in (
            ("number-columns-spanned", "column_span"),
            ("number-rows-spanned", "row_span"),
        ):
            value = next(
                (
                    item
                    for attr, item in element.attrib.items()
                    if _local_name(attr) == key
                ),
                None,
            )
            if value is not None:
                metadata.append((label, value))
    if name == "image":
        href = next(
            (
                value
                for key, value in element.attrib.items()
                if _local_name(key) == "href"
            ),
            None,
        )
        if href:
            metadata.append(("image_href", href))
    node_id = document.begin(
        element_type,
        parent_id=parent_id,
        level=level,
        provenance=_element_provenance("odt", tuple(metadata)),
        evidence=(f"odt_element:{name}",),
        recognition=RecognitionType.EXPLICIT,
    )
    children = list(element)
    if name == "h":
        document.append("#" * (level or 1) + " ")
    elif name == "list-item":
        document.append("  " * max(0, list_level - 1) + "- ")
    elif name == "list":
        list_level += 1
    elif name in _ODT_ROW_TAGS:
        cell_index = 0
        for child in children:
            child_name = _local_name(child.tag)
            if child_name in _ODT_CELL_TAGS:
                if cell_index:
                    document.append("\t")
                _odt_append(
                    child,
                    document,
                    parent_id=node_id,
                    parent_type=element_type,
                    list_level=list_level,
                    list_styles=list_styles,
                    table_column_index=cell_index,
                )
                cell_index += 1
            else:
                _odt_append(
                    child,
                    document,
                    parent_id=node_id,
                    parent_type=element_type,
                    list_level=list_level,
                    list_styles=list_styles,
                )
            if child.tail and not _formatting_whitespace(child.tail):
                document.append(child.tail)
        document.end(node_id)
        return node_id
    elif name in _ODT_CELL_TAGS:
        previous_block = False
        for child in children:
            child_name = _local_name(child.tag)
            is_block = child_name in _XML_BLOCK_TAGS
            if is_block and previous_block:
                document.append("\n\n")
            _odt_append(
                child,
                document,
                parent_id=node_id,
                parent_type=element_type,
                list_level=list_level,
                list_styles=list_styles,
                cell_content=True,
            )
            if child.tail:
                if not _formatting_whitespace(child.tail):
                    document.append(child.tail)
            if is_block:
                previous_block = True
        document.end(node_id)
        return node_id
    elif name == "list":
        item_index = 0
        for child in children:
            if _local_name(child.tag) != "list-item":
                _odt_append(
                    child,
                    document,
                    parent_id=node_id,
                    parent_type=element_type,
                    list_level=list_level,
                    list_styles=list_styles,
                )
                continue
            if item_index:
                document.append("\n")
            _odt_append(
                child,
                document,
                parent_id=node_id,
                parent_type=element_type,
                list_level=list_level,
                list_styles=list_styles,
            )
            item_index += 1
            if child.tail:
                document.append(child.tail)
        document.end(node_id)
        return node_id

    if name == "s":
        count = next(
            (
                value
                for key, value in element.attrib.items()
                if _local_name(key) == "c"
            ),
            "1",
        )
        try:
            document.append(" " * min(1000, max(1, int(count))))
        except ValueError:
            document.append(" ")
    elif name == "tab":
        document.append("\t")
    elif name == "line-break":
        document.append("\n")
    elif name == "soft-page-break":
        start, end = document.append("\f")
        document.add_span(
            DocumentElementType.PAGE_BREAK,
            start,
            end,
            parent_id=node_id,
            evidence=("explicit_odt_page_break",),
            recognition=RecognitionType.EXPLICIT,
        )
    else:
        if element.text:
            document.append(element.text)
        previous_block = False
        table_row_index = 0
        for child in children:
            child_name = _local_name(child.tag)
            if name == "list-item" and child_name == "list":
                document.append("\n")
                _odt_append(
                    child,
                    document,
                    parent_id=node_id,
                    parent_type=element_type,
                    list_level=list_level,
                    list_styles=list_styles,
                )
                if child.tail and not _formatting_whitespace(child.tail):
                    document.append(child.tail)
                continue
            is_block = (
                name != "list-item"
                and (
                    child_name in _XML_BLOCK_TAGS
                    or child_name in _ODT_ROW_TAGS
                )
            )
            if cell_content and is_block and previous_block:
                document.append("\n\n")
            elif is_block and not cell_content:
                document.append("\n")
            _odt_append(
                child,
                document,
                parent_id=node_id,
                parent_type=element_type,
                list_level=list_level,
                list_styles=list_styles,
                cell_content=cell_content,
                table_row_index=(
                    table_row_index
                    if name in {"table", "table-header-rows", "table-rows"}
                    and child_name == "table-row"
                    else None
                ),
            )
            if (
                name in {"table", "table-header-rows", "table-rows"}
                and child_name == "table-row"
            ):
                table_row_index += 1
            if child.tail and not _formatting_whitespace(child.tail):
                document.append(child.tail)
            if is_block:
                if not cell_content:
                    document.append("\n")
                previous_block = True
    document.end(node_id)
    return node_id


class OdtExtractor:
    name = "odt"
    extensions = frozenset({"odt"})

    def extract(self, path: Path) -> DocumentRepresentation:
        try:
            with zipfile.ZipFile(io.BytesIO(_read_bytes(path))) as archive:
                xml = archive.read("content.xml")
                metadata = _odt_metadata(archive)
                try:
                    styles_xml = archive.read("styles.xml")
                except KeyError:
                    styles_xml = None
            root = ElementTree.fromstring(xml)
            styles_root = (
                ElementTree.fromstring(styles_xml)
                if styles_xml is not None
                else None
            )
        except (OSError, KeyError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
            raise MalformedDocumentError(
                f"Le document ODT {path.name!r} est malformé ou incomplet."
            ) from exc
        office_namespace = (
            "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
        )
        body = root.find(f"{{{office_namespace}}}body")
        office_text = (
            body.find(f"{{{office_namespace}}}text")
            if body is not None
            else None
        )
        if office_text is None:
            raise MalformedDocumentError(
                f"Le document ODT {path.name!r} ne contient pas de corps textuel."
            )
        list_styles = _odt_list_styles(root, styles_root)
        document = _StructuredDocument()
        try:
            _odt_append(
                office_text,
                document,
                parent_id=document.root_id,
                list_styles=list_styles,
            )
        except RecursionError as exc:
            raise MalformedDocumentError(
                f"Le document ODT {path.name!r} est trop imbriqué pour être extrait."
            ) from exc
        return _structured_representation(
            path,
            document,
            extractor=self.name,
            metadata=(
                *metadata,
                ("list_style_definitions_read", bool(list_styles)),
            ),
        )


@dataclass(frozen=True, slots=True)
class _RtfParagraphSpan:
    start: int
    end: int
    list_id: str | None
    level: int | None


@dataclass(slots=True)
class _RtfRowSpan:
    start: int
    end: int
    cells: list[tuple[int, int]]


@dataclass(slots=True)
class _RtfTableSpan:
    start: int
    end: int
    rows: list[_RtfRowSpan]


@dataclass(frozen=True, slots=True)
class _RtfParseResult:
    text: str
    paragraphs: tuple[_RtfParagraphSpan, ...]
    tables: tuple[_RtfTableSpan, ...]
    page_breaks: tuple[tuple[int, int], ...]
    hyperlinks: tuple[tuple[int, int, str], ...]
    code_page: str


class RtfExtractor:
    name = "rtf"
    extensions = frozenset({"rtf"})
    _SKIPPED_DESTINATIONS = frozenset(
        {
            "colortbl", "filetbl", "fonttbl", "generator", "info",
            "listtable", "listoverridetable", "object", "pict",
            "stylesheet", "themedata",
        }
    )
    _SPECIAL_SYMBOLS = {
        "~": "\u00a0",
        "_": "\u2011",
        "-": "\u00ad",
        "\\": "\\",
        "{": "{",
        "}": "}",
    }
    _CONTROL_WORDS = {
        "em": "\u2014",
        "en": "\u2013",
        "bullet": "\u2022",
        "lquote": "\u2018",
        "rquote": "\u2019",
        "ldblquote": "\u201c",
        "rdblquote": "\u201d",
    }

    def extract(self, path: Path) -> DocumentRepresentation:
        source = _read_bytes(path)
        rtf = source.decode("latin-1")
        if not re.match(r"^\s*\{\\rtf\d+", rtf):
            raise MalformedDocumentError(
                f"Le fichier {path.name!r} ne contient pas un en-tête RTF valide."
            )

        parsed = self._parse_with_structure(rtf)
        document = _StructuredDocument(parsed.text)
        table_ranges = []
        list_groups = []
        paragraph_index = 0
        while paragraph_index < len(parsed.paragraphs):
            paragraph = parsed.paragraphs[paragraph_index]
            if paragraph.list_id is None:
                paragraph_index += 1
                continue
            group = [paragraph]
            next_index = paragraph_index + 1
            while (
                next_index < len(parsed.paragraphs)
                and parsed.paragraphs[next_index].list_id == paragraph.list_id
            ):
                group.append(parsed.paragraphs[next_index])
                next_index += 1
            list_groups.append(group)
            paragraph_index = next_index

        structures = [
            (table.start, table.end, "table", table)
            for table in parsed.tables
        ] + [
            (group[0].start, group[-1].end, "list", group)
            for group in list_groups
        ]
        structures.sort(key=lambda item: (item[0], -item[1]))
        for start, end, kind, value in structures:
            if kind == "table":
                table = value
                table_id = document.add_span(
                    DocumentElementType.TABLE,
                    start,
                    end,
                    evidence=("rtf_table_controls",),
                    recognition=RecognitionType.EXPLICIT,
                )
                table_ranges.append((start, end))
                for row_index, row in enumerate(table.rows):
                    row_id = document.add_span(
                        DocumentElementType.ROW,
                        row.start,
                        row.end,
                        parent_id=table_id,
                        provenance=_element_provenance(
                            self.name,
                            (("row_index", row_index),),
                        ),
                        evidence=("rtf_row_control",),
                        recognition=RecognitionType.EXPLICIT,
                    )
                    for column_index, (cell_start, cell_end) in enumerate(
                        row.cells
                    ):
                        document.add_span(
                            DocumentElementType.CELL,
                            cell_start,
                            cell_end,
                            parent_id=row_id,
                            provenance=_element_provenance(
                                self.name,
                                (("column_index", column_index),),
                            ),
                            evidence=("rtf_cell_control",),
                            recognition=RecognitionType.EXPLICIT,
                        )
            else:
                group = value
                list_id = document.add_span(
                    DocumentElementType.LIST,
                    start,
                    end,
                    provenance=_element_provenance(
                        self.name,
                        (("numbering_id", group[0].list_id),),
                    ),
                    evidence=("rtf_list_controls",),
                    recognition=RecognitionType.EXPLICIT,
                )
                for item in group:
                    document.add_span(
                        DocumentElementType.LIST_ITEM,
                        item.start,
                        item.end,
                        parent_id=list_id,
                        level=(item.level + 1) if item.level is not None else 1,
                        provenance=_element_provenance(
                            self.name,
                            (("numbering_level", item.level),)
                            if item.level is not None
                            else (),
                        ),
                        evidence=("rtf_list_paragraph",),
                        recognition=RecognitionType.EXPLICIT,
                    )

        for paragraph in parsed.paragraphs:
            if paragraph.list_id is not None:
                continue
            if any(
                start <= paragraph.start and paragraph.end <= end
                for start, end in table_ranges
            ):
                continue
            if parsed.text[paragraph.start : paragraph.end].strip():
                document.add_span(
                    DocumentElementType.PARAGRAPH,
                    paragraph.start,
                    paragraph.end,
                    evidence=("rtf_paragraph_control",),
                    recognition=RecognitionType.EXPLICIT,
                )
        for start, end in parsed.page_breaks:
            parent_id = document.root_id
            candidates = [
                draft
                for draft in document._drafts
                if draft.start <= start
                and draft.end is not None
                and end <= draft.end
                and draft.element_type
                in {
                    DocumentElementType.PARAGRAPH,
                    DocumentElementType.LIST_ITEM,
                    DocumentElementType.CELL,
                }
            ]
            if candidates:
                parent_id = min(
                    candidates,
                    key=lambda draft: draft.end - draft.start,
                ).element_id
            document.add_span(
                DocumentElementType.PAGE_BREAK,
                start,
                end,
                parent_id=parent_id,
                evidence=("explicit_rtf_page_control",),
                recognition=RecognitionType.EXPLICIT,
            )
        for start, end, target in parsed.hyperlinks:
            parent_id = document.root_id
            candidates = [
                draft
                for draft in document._drafts
                if draft.start <= start
                and draft.end is not None
                and end <= draft.end
                and draft.element_type
                in {
                    DocumentElementType.PARAGRAPH,
                    DocumentElementType.LIST_ITEM,
                    DocumentElementType.CELL,
                }
            ]
            if candidates:
                parent_id = min(
                    candidates,
                    key=lambda draft: draft.end - draft.start,
                ).element_id
            document.add_span(
                DocumentElementType.OTHER,
                start,
                end,
                parent_id=parent_id,
                provenance=_element_provenance(
                    self.name,
                    (("href", target),),
                ),
                evidence=("explicit_rtf_hyperlink_field",),
                recognition=RecognitionType.EXPLICIT,
            )
        return _structured_representation(
            path,
            document,
            extractor=self.name,
            metadata=(
                ("code_page", parsed.code_page),
                ("hyperlink_count", len(parsed.hyperlinks)),
            ),
        )

    def _parse(self, source: str) -> str:
        return self._parse_with_structure(source).text

    def _parse_with_structure(self, source: str) -> _RtfParseResult:
        output: list[str] = []
        output_length = 0
        skipped_groups = [False]
        index = 0
        unicode_fallback = 1
        fallback_remaining = 0
        code_page = "cp1252"
        paragraph_start = 0
        list_id: str | None = None
        list_level: int | None = None
        paragraphs: list[_RtfParagraphSpan] = []
        page_breaks: list[tuple[int, int]] = []
        hyperlink_result_ranges: list[tuple[int, int]] = []
        field_result_starts: list[int | None] = [None]
        hyperlink_targets = [
            first or second
            for first, second in re.findall(
                r"""\\fldinst\b[^{}]*?\bHYPERLINK\s+(?:"([^"]+)"|([^\s\\{}]+))""",
                source,
                flags=re.IGNORECASE,
            )
        ]
        tables: list[_RtfTableSpan] = []
        table_start: int | None = None
        table_rows: list[_RtfRowSpan] = []
        row_start: int | None = None
        cell_start: int | None = None
        current_cells: list[tuple[int, int]] = []
        in_table_row = False
        last_was_cell = False

        def append(value: str) -> None:
            nonlocal output_length, last_was_cell
            output.append(value)
            output_length += len(value)
            if value:
                last_was_cell = False

        def close_table() -> None:
            nonlocal table_start, table_rows, row_start, cell_start
            nonlocal current_cells, in_table_row, last_was_cell, paragraph_start
            if table_start is None:
                return
            if in_table_row:
                if not last_was_cell and cell_start is not None:
                    current_cells.append((cell_start, output_length))
                table_rows.append(
                    _RtfRowSpan(
                        start=row_start if row_start is not None else output_length,
                        end=output_length,
                        cells=current_cells,
                    )
                )
            tables.append(
                _RtfTableSpan(
                    start=table_start,
                    end=output_length,
                    rows=table_rows,
                )
            )
            table_start = None
            table_rows = []
            row_start = None
            cell_start = None
            current_cells = []
            in_table_row = False
            last_was_cell = False
            paragraph_start = output_length

        def record_paragraph() -> None:
            nonlocal paragraph_start, list_id, list_level
            if output_length > paragraph_start:
                paragraphs.append(
                    _RtfParagraphSpan(
                        paragraph_start,
                        output_length,
                        list_id,
                        list_level,
                    )
                )
            paragraph_start = output_length
            list_id = None
            list_level = None

        def begin_table_row() -> None:
            nonlocal table_start, row_start, cell_start, current_cells
            nonlocal in_table_row, last_was_cell
            if table_start is None:
                if output_length > paragraph_start:
                    record_paragraph()
                table_start = output_length
                table_rows.clear()
            if not in_table_row:
                row_start = output_length
                cell_start = output_length
                current_cells = []
                in_table_row = True
                last_was_cell = False

        def merged_position_map(text: str) -> list[int]:
            positions = [0] * (len(text) + 1)
            source_index = 0
            result_index = 0
            while source_index < len(text):
                positions[source_index] = result_index
                codepoint = ord(text[source_index])
                if (
                    0xD800 <= codepoint <= 0xDBFF
                    and source_index + 1 < len(text)
                    and 0xDC00 <= ord(text[source_index + 1]) <= 0xDFFF
                ):
                    positions[source_index + 1] = result_index
                    source_index += 2
                else:
                    source_index += 1
                result_index += 1
                positions[source_index] = result_index
            return positions

        while index < len(source):
            character = source[index]
            if character == "{":
                skipped_groups.append(skipped_groups[-1])
                field_result_starts.append(None)
                index += 1
                continue
            if character == "}":
                if len(skipped_groups) == 1:
                    raise MalformedDocumentError("Le groupe RTF est mal formé.")
                result_start = field_result_starts[-1]
                if result_start is not None:
                    hyperlink_result_ranges.append(
                        (result_start, output_length)
                    )
                field_result_starts.pop()
                skipped_groups.pop()
                index += 1
                continue
            if character != "\\":
                if not skipped_groups[-1]:
                    if fallback_remaining:
                        fallback_remaining -= 1
                    elif character not in "\r\n":
                        if table_start is not None and not in_table_row:
                            close_table()
                        if ord(character) > 127:
                            try:
                                append(
                                    character.encode("latin-1").decode(code_page)
                                )
                            except (LookupError, UnicodeDecodeError) as exc:
                                raise MalformedDocumentError(
                                    "Un caractère RTF ne correspond pas à sa page de code."
                                ) from exc
                        else:
                            append(character)
                index += 1
                continue

            if index + 1 >= len(source):
                raise MalformedDocumentError("La séquence RTF est incomplète.")
            if source[index + 1] == "'":
                if index + 3 >= len(source):
                    raise MalformedDocumentError("Une séquence hexadécimale RTF est incomplète.")
                try:
                    decoded = bytes.fromhex(source[index + 2 : index + 4]).decode(
                        code_page
                    )
                except (ValueError, LookupError, UnicodeDecodeError) as exc:
                    raise MalformedDocumentError(
                        "Une séquence de caractères RTF est invalide."
                    ) from exc
                if not skipped_groups[-1]:
                    if fallback_remaining:
                        fallback_remaining -= 1
                    else:
                        if table_start is not None and not in_table_row:
                            close_table()
                        append(decoded)
                index += 4
                continue

            match = re.match(r"\\([A-Za-z]+)(-?\d+)? ?", source[index:])
            if match:
                word = match.group(1).lower()
                try:
                    number = int(match.group(2)) if match.group(2) else None
                except ValueError as exc:
                    raise MalformedDocumentError(
                        "Un paramètre numérique RTF est invalide."
                    ) from exc
                index += match.end()

                if word in self._SKIPPED_DESTINATIONS:
                    skipped_groups[-1] = True
                    continue
                if word == "ansicpg" and number is not None:
                    code_page = f"cp{number}"
                    continue
                if word == "bin" and number is not None:
                    if number < 0 or index + number > len(source):
                        raise MalformedDocumentError(
                            "La longueur d'un contenu binaire RTF est invalide."
                        )
                    index += number
                    continue
                if skipped_groups[-1]:
                    continue
                if word == "fldrslt":
                    field_result_starts[-1] = output_length
                    continue
                if word == "intbl":
                    begin_table_row()
                    continue
                if word == "ls" and number is not None:
                    list_id = str(number)
                    continue
                if word == "ilvl" and number is not None:
                    list_level = max(0, number)
                    continue
                if word == "uc" and number is not None:
                    unicode_fallback = max(0, number)
                    continue
                if word == "u" and number is not None:
                    codepoint = number if number >= 0 else number + 65536
                    try:
                        if table_start is not None and not in_table_row:
                            close_table()
                        append(chr(codepoint))
                    except ValueError as exc:
                        raise MalformedDocumentError(
                            "Un caractère Unicode RTF est hors limites."
                        ) from exc
                    fallback_remaining = unicode_fallback
                    continue
                if word == "par":
                    if table_start is not None and not in_table_row:
                        close_table()
                    if not in_table_row:
                        record_paragraph()
                    append("\n")
                elif word == "line":
                    append("\n")
                elif word == "tab":
                    if table_start is not None and not in_table_row:
                        close_table()
                    append("\t")
                elif word == "cell":
                    if in_table_row:
                        if cell_start is not None:
                            current_cells.append((cell_start, output_length))
                        append("\t")
                        cell_start = output_length
                        last_was_cell = True
                    else:
                        append("\t")
                elif word == "row":
                    if in_table_row:
                        if last_was_cell and output and output[-1] == "\t":
                            output.pop()
                            output_length -= 1
                        elif cell_start is not None:
                            current_cells.append((cell_start, output_length))
                        table_rows.append(
                            _RtfRowSpan(
                                start=row_start if row_start is not None else output_length,
                                end=output_length,
                                cells=current_cells,
                            )
                        )
                        in_table_row = False
                        row_start = None
                        cell_start = None
                        current_cells = []
                        last_was_cell = False
                        append("\n")
                        paragraph_start = output_length
                    else:
                        if output and output[-1] == "\t":
                            output.pop()
                            output_length -= 1
                        if output and output[-1] != "\n":
                            append("\n")
                elif word == "page":
                    if table_start is not None and not in_table_row:
                        close_table()
                    page_start = output_length
                    append("\f")
                    page_breaks.append((page_start, output_length))
                elif word in self._CONTROL_WORDS:
                    append(self._CONTROL_WORDS[word])
                continue

            symbol = source[index + 1]
            index += 2
            if symbol == "*":
                skipped_groups[-1] = True
            elif not skipped_groups[-1]:
                if symbol in self._SPECIAL_SYMBOLS:
                    replacement = self._SPECIAL_SYMBOLS[symbol]
                    if fallback_remaining:
                        fallback_remaining -= 1
                    else:
                        if table_start is not None and not in_table_row:
                            close_table()
                        append(replacement)
                elif symbol == "\n":
                    append("\n")
                elif symbol == "\r":
                    continue

        if len(skipped_groups) != 1:
            raise MalformedDocumentError("Le groupe RTF n'est pas fermé.")
        if table_start is not None:
            close_table()
        record_paragraph()
        raw_rendered = "".join(output)
        try:
            rendered = raw_rendered.encode(
                "utf-16",
                "surrogatepass",
            ).decode("utf-16")
        except UnicodeDecodeError as exc:
            raise MalformedDocumentError(
                "Le texte Unicode du fichier RTF est incomplet."
            ) from exc
        positions = merged_position_map(raw_rendered)
        mapped_paragraphs = tuple(
            _RtfParagraphSpan(
                positions[item.start],
                positions[item.end],
                item.list_id,
                item.level,
            )
            for item in paragraphs
        )
        mapped_tables = tuple(
            _RtfTableSpan(
                positions[table.start],
                positions[table.end],
                [
                    _RtfRowSpan(
                        positions[row.start],
                        positions[row.end],
                        [
                            (positions[start], positions[end])
                            for start, end in row.cells
                        ],
                    )
                    for row in table.rows
                ],
            )
            for table in tables
        )
        mapped_page_breaks = tuple(
            (positions[start], positions[end])
            for start, end in page_breaks
        )
        mapped_hyperlinks = tuple(
            (positions[start], positions[end], target)
            for (start, end), target in zip(
                hyperlink_result_ranges,
                hyperlink_targets,
            )
        )
        return _RtfParseResult(
            text=rendered,
            paragraphs=mapped_paragraphs,
            tables=mapped_tables,
            page_breaks=mapped_page_breaks,
            hyperlinks=mapped_hyperlinks,
            code_page=code_page,
        )


class PdfExtractor:
    """Extrait la couche texte d'un PDF, sa structure et ses métadonnées.

    Le modèle documentaire ne possède pas de champs géométriques : les
    coordonnées réellement fournies par le PDF, les polices et les dimensions
    de page sont conservées dans la provenance des éléments, jamais inventées
    comme positions de texte. Les décisions de reconstruction (titres,
    listes, tableaux, colonnes) restent heuristiques et conservent leurs
    indices et leur niveau de confiance.
    """

    name = "pypdf"
    extensions = frozenset({"pdf"})

    # Seuils de reconnaissance des titres, exprimés en ratio de taille de
    # police par rapport à la taille de corps dominante de la page.
    _HEADING_RATIO_LEVELS = ((1.75, 1), (1.35, 2), (1.22, 3), (1.12, 4))

    _LIST_MARKER = re.compile(
        r"^(?P<indent>[ \t]*)(?:[-*+\u2022\u2023\u25aa\u25e6\u00b7]|\d{1,3}[.)]|[a-zA-Z][.)])"
        r"[ \t]+\S"
    )
    _CAPTION_PREFIX = re.compile(
        r"^(?:figure|fig\.|tableau|table|graphique|annexe)\s*\d+",
        re.IGNORECASE,
    )
    _GEOMETRY_SOURCE = "pypdf_text_visitor"
    _LAYOUT_SPACING = re.compile(r"\s{2,}")

    @dataclass(slots=True)
    class _Chunk:
        text: str
        x: float | None
        y: float | None
        font_size: float | None
        font_name: str | None
        rotated: bool
        absolute_start: int | None = None
        absolute_end: int | None = None

    @dataclass(slots=True)
    class _Line:
        text: str
        x: float | None
        y: float | None
        font_size: float | None
        font_name: str | None
        rotated: bool
        cells: tuple[str, ...] = ()
        cell_source: str | None = None
        column_index: int | None = None
        chunks: tuple[tuple["PdfExtractor._Chunk", int, int], ...] = ()

    @dataclass(slots=True)
    class _Block:
        kind: str
        lines: list
        level: int | None = None
        item_levels: tuple[int, ...] = ()
        evidence: tuple[str, ...] = ()
        confidence: float | None = None
        metadata: tuple[tuple[str, str | int | float | bool | None], ...] = ()
        uncertain: bool = False

    @dataclass(slots=True)
    class _PageData:
        number: int
        text: str
        lines: list
        width: float | None
        height: float | None
        rotation: int | None
        images: tuple[str, ...]
        annotations: tuple[dict, ...]
        error: str | None = None
        image_details: tuple[str, ...] = ()

    @dataclass(slots=True)
    class _PageLayout:
        blocks: list
        column_count: int = 1
        reading_order: str = "content_stream"

    # ------------------------------------------------------------------
    # Lecture du PDF et de ses objets
    # ------------------------------------------------------------------

    @staticmethod
    def _open_reader(path: Path, source: bytes) -> tuple[PdfReader, bool]:
        reader = PdfReader(io.BytesIO(source), strict=True)
        decrypted = False
        if reader.is_encrypted:
            try:
                decrypted = bool(reader.decrypt(""))
            except Exception:
                decrypted = False
            if not decrypted:
                raise MalformedDocumentError(
                    f"Le PDF {path.name!r} est chiffré et nécessite un mot de passe."
                )
        return reader, decrypted

    @staticmethod
    def _text_position(
        cm: Sequence[float],
        tm: Sequence[float],
    ) -> tuple[float | None, float | None, bool]:
        try:
            a, b, c, d, e, f = (float(value) for value in cm[:6])
            ta, tb, tc, td, te, tf = (float(value) for value in tm[:6])
        except (TypeError, ValueError, IndexError):
            return None, None, False
        x = te * a + tf * c + e
        y = te * b + tf * d + f
        rotated = abs(b) > 1e-4 or abs(c) > 1e-4
        return x, y, rotated

    @classmethod
    def _plain_page_text(
        cls,
        page,
    ) -> tuple[str, list["PdfExtractor._Chunk"]]:
        chunks: list[PdfExtractor._Chunk] = []

        def visitor(
            text: object,
            cm: object,
            tm: object,
            font_dict: object,
            font_size: object,
        ) -> None:
            if not isinstance(text, str) or not text:
                return
            x, y, rotated = cls._text_position(cm, tm)
            name = None
            if isinstance(font_dict, dict):
                base_font = font_dict.get("/BaseFont")
                if base_font:
                    name = str(base_font)
            size = None
            if isinstance(font_size, (int, float)) and font_size:
                size = float(font_size)
            chunks.append(
                PdfExtractor._Chunk(
                    text=text,
                    x=x,
                    y=y,
                    font_size=size,
                    font_name=name,
                    rotated=rotated,
                )
            )

        text = page.extract_text(visitor_text=visitor) or ""
        return text, chunks

    @classmethod
    def _layout_text(cls, page) -> str:
        try:
            return page.extract_text(extraction_mode="layout") or ""
        except (PdfReadError, ValueError, KeyError, IndexError, TypeError):
            return ""

    @staticmethod
    def _page_annotations(page) -> tuple[dict, ...]:
        annotations: list[dict] = []
        try:
            raw_annotations = page.annotations
        except Exception:
            return ()
        if not raw_annotations:
            return ()
        for reference in raw_annotations:
            try:
                annotation = reference.get_object()
            except Exception:
                continue
            if isinstance(annotation, dict):
                annotations.append(dict(annotation))
        return tuple(annotations)

    @classmethod
    def _image_entries(cls, page) -> tuple[tuple[str, dict], ...]:
        """Recense les images XObject sans dépendre de Pillow."""
        entries: list[tuple[str, dict]] = []
        visited: set[int] = set()

        def walk(resources: object, prefix: str, depth: int) -> None:
            if depth > 8 or not isinstance(resources, dict):
                return
            xobjects = resources.get("/XObject")
            if not isinstance(xobjects, dict):
                return
            for name, reference in xobjects.items():
                try:
                    identifier = id(reference)
                    if identifier in visited:
                        continue
                    visited.add(identifier)
                    xobject = reference.get_object()
                except Exception:
                    continue
                if not isinstance(xobject, dict):
                    continue
                subtype = str(xobject.get("/Subtype", ""))
                if subtype == "/Image":
                    entries.append((f"{prefix}{name}", xobject))
                elif subtype == "/Form":
                    walk(
                        xobject.get("/Resources"),
                        f"{prefix}{name}/",
                        depth + 1,
                    )

        try:
            resources = page.get("/Resources")
            if hasattr(resources, "get_object"):
                resources = resources.get_object()
        except Exception:
            return ()
        walk(resources, "", 1)
        return tuple(entries)

    @classmethod
    def _page_images(cls, page) -> tuple[str, ...]:
        return tuple(name for name, _ in cls._image_entries(page))

    @classmethod
    def _page_image_details(cls, page) -> tuple[str, ...]:
        details: list[str] = []
        for name, xobject in cls._image_entries(page):
            parts = [name]
            for key in ("/Width", "/Height", "/ColorSpace", "/Filter"):
                value = xobject.get(key)
                if value is not None:
                    parts.append(f"{key.lstrip('/')}={value}")
            details.append("|".join(parts))
        return tuple(details)

    @staticmethod
    def _annotation_rect(annotation: dict) -> tuple[float, float, float, float] | None:
        rect = annotation.get("/Rect")
        if rect is None:
            return None
        try:
            values = [float(value) for value in rect]
        except (TypeError, ValueError):
            return None
        if len(values) != 4:
            return None
        return min(values[0], values[2]), min(values[1], values[3]), max(
            values[0], values[2]
        ), max(values[1], values[3])

    # ------------------------------------------------------------------
    # Reconstruction des lignes et de leur géométrie
    # ------------------------------------------------------------------

    @classmethod
    def _lines_from_text(
        cls,
        text: str,
        chunks: list["PdfExtractor._Chunk"],
        layout_cells: list[tuple[str, ...]] | None,
    ) -> list["PdfExtractor._Line"]:
        ranges = _line_ranges(text)
        line_ranges = [(start, content_end) for start, content_end, _, _ in ranges]
        line_chunks: list[list[tuple[PdfExtractor._Chunk, int, int]]] = [
            [] for _ in line_ranges
        ]
        search_from = 0
        for chunk in chunks:
            if not chunk.text or not chunk.text.strip():
                continue
            position = text.find(chunk.text, search_from)
            if position < 0:
                stripped = chunk.text.strip()
                position = text.find(stripped, search_from)
                if position < 0:
                    continue
                chunk_text = stripped
            else:
                chunk_text = chunk.text
            chunk_end = position + len(chunk_text)
            search_from = chunk_end
            for index, (line_start, line_end) in enumerate(line_ranges):
                if line_start <= position < line_end:
                    line_chunks[index].append(
                        (chunk, position - line_start, chunk_end - line_start)
                    )
                    break

        lines: list[PdfExtractor._Line] = []
        for index, (line_start, line_end) in enumerate(line_ranges):
            content = text[line_start:line_end].rstrip("\r")
            entries = line_chunks[index]
            x_values = [
                chunk.x
                for chunk, _, _ in entries
                if chunk.x is not None
            ]
            y_values = [
                chunk.y
                for chunk, _, _ in entries
                if chunk.y is not None
            ]
            sizes = [
                (chunk.font_size, max(1, relative_end - relative_start))
                for chunk, relative_start, relative_end in entries
                if chunk.font_size is not None
            ]
            names: dict[str, int] = {}
            for chunk, _, _ in entries:
                if chunk.font_name:
                    names[chunk.font_name] = names.get(chunk.font_name, 0) + 1
            cells: tuple[str, ...] = ()
            cell_source = None
            if "\t" in content:
                cells = tuple(part.strip() for part in content.split("\t"))
                cell_source = "tab_separator"
            elif layout_cells is not None and content.strip():
                cells = layout_cells[index]
                cell_source = "layout_alignment"
                if len(cells) < 2:
                    cells = ()
                    cell_source = None
            lines.append(
                PdfExtractor._Line(
                    text=content,
                    x=min(x_values) if x_values else None,
                    y=(sum(y_values) / len(y_values)) if y_values else None,
                    font_size=(
                        max(sizes, key=lambda item: item[1])[0] if sizes else None
                    ),
                    font_name=(
                        max(names.items(), key=lambda item: item[1])[0]
                        if names
                        else None
                    ),
                    rotated=any(chunk.rotated for chunk, _, _ in entries),
                    cells=cells,
                    cell_source=cell_source,
                    chunks=tuple(entries),
                )
            )
        return lines

    @classmethod
    def _layout_cells(
        cls,
        lines: list["PdfExtractor._Line"],
        layout_text: str,
    ) -> list[tuple[str, ...]] | None:
        if not layout_text:
            return None
        layout_lines = [
            line.rstrip() for line in layout_text.split("\n") if line.strip()
        ]
        plain = [line for line in lines if line.text.strip()]
        if len(layout_lines) != len(plain):
            return None
        cells_per_line: list[tuple[str, ...]] = []
        cursor = 0
        for line in lines:
            if not line.text.strip():
                cells_per_line.append(())
                continue
            layout_line = layout_lines[cursor]
            cursor += 1
            if " ".join(line.text.split()) != " ".join(layout_line.split()):
                return None
            cells = tuple(
                cell.strip()
                for cell in cls._LAYOUT_SPACING.split(layout_line.strip())
                if cell.strip()
            )
            cells_per_line.append(cells)
        return cells_per_line

    @staticmethod
    def _non_whitespace(text: str) -> str:
        return "".join(text.split())

    @classmethod
    def _body_font_size(cls, lines: list["PdfExtractor._Line"]) -> float | None:
        weights: dict[float, int] = {}
        for line in lines:
            if line.font_size is None or not line.text.strip():
                continue
            key = round(line.font_size, 1)
            weights[key] = weights.get(key, 0) + len(line.text.strip())
        if not weights:
            return None
        return max(weights.items(), key=lambda item: item[1])[0]

    # ------------------------------------------------------------------
    # Détection de la structure
    # ------------------------------------------------------------------

    @classmethod
    def _column_expansion(
        cls,
        lines: list["PdfExtractor._Line"],
    ) -> tuple[list["PdfExtractor._Line"], int] | None:
        meaningful = [line for line in lines if line.text.strip()]
        if len(meaningful) < 3:
            return None
        if any("\t" in line.text for line in meaningful):
            return None
        if not all(
            line.cells and line.cell_source == "layout_alignment"
            for line in meaningful
        ):
            return None
        counts = {len(line.cells) for line in meaningful}
        if len(counts) != 1:
            return None
        column_count = counts.pop()
        if not 2 <= column_count <= 4:
            return None
        lengths = sorted(
            len(cell) for line in meaningful for cell in line.cells if cell
        )
        if not lengths or lengths[len(lengths) // 2] < 20:
            return None
        expanded: list[PdfExtractor._Line] = []
        for column_index in range(column_count):
            for line in meaningful:
                expanded.append(
                    PdfExtractor._Line(
                        text=line.cells[column_index],
                        # La colonne d'origine ne permet pas de connaître la
                        # position horizontale réelle de chaque cellule.
                        x=None,
                        y=line.y,
                        font_size=line.font_size,
                        font_name=line.font_name,
                        rotated=line.rotated,
                        column_index=column_index,
                    )
                )
        return expanded, column_count

    @classmethod
    def _heading(
        cls,
        line: "PdfExtractor._Line",
        body_size: float | None,
    ) -> tuple[int, float] | None:
        if body_size is None or line.font_size is None or not line.text.strip():
            return None
        ratio = line.font_size / body_size
        for threshold, level in cls._HEADING_RATIO_LEVELS:
            if ratio >= threshold:
                return level, round(ratio, 3)
        return None

    @classmethod
    def _caption(cls, line: "PdfExtractor._Line") -> bool:
        return bool(cls._CAPTION_PREFIX.match(line.text.strip()))

    @staticmethod
    def _same_paragraph(
        previous: "PdfExtractor._Line",
        current: "PdfExtractor._Line",
    ) -> bool:
        if previous.column_index != current.column_index:
            return False
        if previous.y is None or current.y is None:
            return True
        size = max(
            previous.font_size or 0.0,
            current.font_size or 0.0,
            1.0,
        )
        gap = previous.y - current.y
        if gap < -1.0:
            return False
        return gap <= 1.7 * size

    @classmethod
    def _table_blocks(
        cls,
        lines: list["PdfExtractor._Line"],
    ) -> dict[int, "PdfExtractor._Block"]:
        blocks: dict[int, PdfExtractor._Block] = {}
        index = 0
        while index < len(lines):
            line = lines[index]
            if not line.cells or len(line.cells) < 2:
                index += 1
                continue
            column_count = len(line.cells)
            source = line.cell_source
            group = [line]
            next_index = index + 1
            while next_index < len(lines):
                candidate = lines[next_index]
                if (
                    not candidate.cells
                    or len(candidate.cells) != column_count
                    or candidate.cell_source != source
                ):
                    break
                group.append(candidate)
                next_index += 1
            required_rows = 1 if source == "tab_separator" else 2
            if len(group) < required_rows:
                index += 1
                continue
            if source == "tab_separator":
                evidence = ("tab_separated_pdf_text",)
                confidence = 0.72
                table_source = "tab_separator"
            else:
                lengths = sorted(
                    len(cell)
                    for candidate in group
                    for cell in candidate.cells
                    if cell
                )
                if lengths and lengths[len(lengths) // 2] >= 20:
                    # Un alignement de longs paragraphes est plus probablement
                    # une mise en page en colonnes qu'un tableau.
                    index += 1
                    continue
                evidence = (
                    "pdf_repeated_column_positions",
                    "pypdf_layout_spacing",
                )
                confidence = 0.62
                table_source = "layout_alignment"
            blocks[index] = PdfExtractor._Block(
                kind="table",
                lines=group,
                evidence=evidence,
                confidence=confidence,
                uncertain=True,
                metadata=(
                    ("table_source", table_source),
                    ("row_count", len(group)),
                    ("column_count", column_count),
                ),
            )
            index = next_index
        return blocks

    @classmethod
    def _list_level(
        cls,
        line: "PdfExtractor._Line",
        match: re.Match[str],
    ) -> int:
        indent = len(match.group("indent").expandtabs(4))
        size = line.font_size or 10.0
        level = 1 + int(indent / max(size, 1.0) / 2)
        return max(1, min(6, level))

    @classmethod
    def _build_blocks(cls, lines: list["PdfExtractor._Line"]) -> "PdfExtractor._PageLayout":
        body_size = cls._body_font_size(lines)
        column_count = 1
        reading_order = "content_stream"
        expansion = cls._column_expansion(lines)
        if expansion is not None:
            lines, column_count = expansion
            reading_order = "columns_left_to_right"

        table_blocks = cls._table_blocks(lines)
        blocks: list[PdfExtractor._Block] = []
        index = 0
        while index < len(lines):
            if index in table_blocks:
                block = table_blocks[index]
                blocks.append(block)
                index += len(block.lines)
                continue
            line = lines[index]
            if not line.text.strip():
                index += 1
                continue
            heading = cls._heading(line, body_size)
            if heading is not None:
                level, ratio = heading
                bold = bool(
                    line.font_name and "bold" in line.font_name.lower()
                )
                confidence = min(0.92, 0.55 + 0.22 * ratio + (0.05 if bold else 0.0))
                blocks.append(
                    PdfExtractor._Block(
                        kind="heading",
                        lines=[line],
                        level=level,
                        evidence=(
                            "pdf_font_size_larger_than_body_text",
                            "pypdf_font_metrics",
                        ),
                        confidence=round(confidence, 2),
                        uncertain=confidence < 0.7,
                        metadata=(
                            ("font_size_ratio", ratio),
                            ("bold_font", bold),
                        ),
                    )
                )
                index += 1
                continue
            if cls._caption(line):
                blocks.append(
                    PdfExtractor._Block(
                        kind="caption",
                        lines=[line],
                        evidence=("pdf_caption_prefix",),
                        confidence=0.55,
                        uncertain=True,
                    )
                )
                index += 1
                continue
            marker = cls._LIST_MARKER.match(line.text)
            if marker is not None:
                group = [line]
                levels = [cls._list_level(line, marker)]
                next_index = index + 1
                while next_index < len(lines):
                    candidate = lines[next_index]
                    candidate_marker = cls._LIST_MARKER.match(candidate.text)
                    if (
                        candidate_marker is None
                        or not candidate.text.strip()
                        or candidate.column_index != line.column_index
                    ):
                        break
                    group.append(candidate)
                    levels.append(cls._list_level(candidate, candidate_marker))
                    next_index += 1
                blocks.append(
                    PdfExtractor._Block(
                        kind="list",
                        lines=group,
                        item_levels=tuple(levels),
                        evidence=("pdf_list_marker_prefix",),
                        confidence=0.7,
                        uncertain=True,
                        metadata=(("item_count", len(group)),),
                    )
                )
                index = next_index
                continue

            group = [line]
            next_index = index + 1
            while next_index < len(lines):
                candidate = lines[next_index]
                if (
                    not candidate.text.strip()
                    or candidate.cells
                    or candidate.column_index != line.column_index
                    or cls._heading(candidate, body_size) is not None
                    or cls._caption(candidate)
                    or cls._LIST_MARKER.match(candidate.text) is not None
                    or not cls._same_paragraph(group[-1], candidate)
                ):
                    break
                group.append(candidate)
                next_index += 1
            blocks.append(
                PdfExtractor._Block(
                    kind="paragraph",
                    lines=group,
                    evidence=("pdf_text_line_block",),
                    confidence=0.82 if group[0].y is not None else 0.6,
                    uncertain=True,
                    metadata=(("line_count", len(group)),),
                )
            )
            index = next_index

        return PdfExtractor._PageLayout(
            blocks=blocks,
            column_count=column_count,
            reading_order=reading_order,
        )

    # ------------------------------------------------------------------
    # Émission des éléments documentaires
    # ------------------------------------------------------------------

    @classmethod
    def _line_metadata(
        cls,
        line: "PdfExtractor._Line",
    ) -> tuple[tuple[str, str | int | float | bool | None], ...]:
        metadata: list[tuple[str, str | int | float | bool | None]] = []
        if line.x is not None:
            metadata.append(("pdf_x", round(line.x, 2)))
        if line.y is not None:
            metadata.append(("pdf_baseline_y", round(line.y, 2)))
        if line.font_size is not None:
            metadata.append(("pdf_font_size", round(line.font_size, 2)))
        if line.font_name is not None:
            metadata.append(("pdf_font_name", line.font_name))
        if line.rotated:
            metadata.append(("pdf_rotated_text", True))
        metadata.append(
            (
                "pdf_geometry_source",
                cls._GEOMETRY_SOURCE
                if line.x is not None or line.y is not None
                else "unavailable",
            )
        )
        if line.column_index is not None:
            metadata.append(("pdf_column_index", line.column_index))
        return tuple(metadata)

    @classmethod
    def _layout_preserves_text(
        cls,
        page: "PdfExtractor._PageData",
        layout: "PdfExtractor._PageLayout",
    ) -> bool:
        probe = _StructuredDocument()
        page_id = probe.begin(DocumentElementType.OTHER)
        cls._emit_page(probe, layout, page_id, page.number)
        probe.end(page_id)
        rebuilt = cls._non_whitespace(probe.text)
        original = cls._non_whitespace(page.text)
        # Un changement d'ordre des colonnes réorganise caractères sans en
        # perdre : seule une perte ou un ajout de contenu doit déclencher le
        # repli sur le texte brut.
        return len(rebuilt) == len(original) and sorted(rebuilt) == sorted(original)

    @classmethod
    def _emit_page(
        cls,
        document: _StructuredDocument,
        layout: "PdfExtractor._PageLayout",
        page_id: str,
        page_number: int,
    ) -> list["PdfExtractor._Chunk"]:
        chunks: list[PdfExtractor._Chunk] = []
        for block_index, block in enumerate(layout.blocks):
            if block_index:
                document.append("\n\n")
            if block.kind in {"paragraph", "heading", "caption"}:
                cls._emit_text_block(
                    document, block, page_id, page_number, chunks
                )
            elif block.kind == "list":
                cls._emit_list_block(
                    document, block, page_id, page_number, chunks
                )
            elif block.kind == "table":
                cls._emit_table_block(
                    document, block, page_id, page_number, chunks
                )
        return chunks

    @classmethod
    def _emit_text_block(
        cls,
        document: _StructuredDocument,
        block: "PdfExtractor._Block",
        page_id: str,
        page_number: int,
        chunks: list["PdfExtractor._Chunk"],
    ) -> None:
        block_start = document.length
        for line_index, line in enumerate(block.lines):
            if line_index:
                document.append("\n")
            line_text = line.text.rstrip()
            line_start = document.length
            document.append(line_text)
            for chunk, relative_start, relative_end in line.chunks:
                if relative_start >= len(line_text):
                    continue
                chunk.absolute_start = line_start + relative_start
                chunk.absolute_end = line_start + min(relative_end, len(line_text))
                chunks.append(chunk)
        block_end = document.length
        if block.kind == "heading":
            element_type = DocumentElementType.HEADING
            level = block.level
        elif block.kind == "caption":
            element_type = DocumentElementType.CAPTION
            level = None
        else:
            element_type = DocumentElementType.PARAGRAPH
            level = None
        first = block.lines[0]
        metadata: list[tuple[str, str | int | float | bool | None]] = [
            ("page_number", page_number),
            ("line_count", len(block.lines)),
        ]
        if block.kind in {"paragraph", "caption"}:
            metadata.extend(cls._line_metadata(first))
        if block.kind == "heading":
            metadata.extend(cls._line_metadata(first))
            metadata.extend(block.metadata)
        document.add_span(
            element_type,
            block_start,
            block_end,
            parent_id=page_id,
            level=level,
            provenance=_element_provenance(cls.name, tuple(metadata)),
            evidence=block.evidence,
            recognition=RecognitionType.HEURISTIC,
            confidence=block.confidence,
            uncertain=block.uncertain,
        )

    @classmethod
    def _emit_list_block(
        cls,
        document: _StructuredDocument,
        block: "PdfExtractor._Block",
        page_id: str,
        page_number: int,
        chunks: list["PdfExtractor._Chunk"],
    ) -> None:
        entries: list[tuple[int, int, int, "PdfExtractor._Line"]] = []
        list_start = document.length
        for item_index, line in enumerate(block.lines):
            if item_index:
                document.append("\n")
            item_start = document.length
            line_text = line.text.rstrip()
            document.append(line_text)
            for chunk, relative_start, relative_end in line.chunks:
                if relative_start >= len(line_text):
                    continue
                chunk.absolute_start = item_start + relative_start
                chunk.absolute_end = item_start + min(relative_end, len(line_text))
                chunks.append(chunk)
            entries.append((item_start, document.length, item_index, line))
        list_end = document.length
        metadata = [
            ("page_number", page_number),
            ("item_count", len(block.lines)),
            *cls._line_metadata(block.lines[0]),
        ]
        list_id = document.add_span(
            DocumentElementType.LIST,
            list_start,
            list_end,
            parent_id=page_id,
            provenance=_element_provenance(cls.name, tuple(metadata)),
            evidence=block.evidence,
            recognition=RecognitionType.HEURISTIC,
            confidence=block.confidence,
            uncertain=block.uncertain,
        )
        for item_start, item_end, item_index, line in entries:
            level = (
                block.item_levels[item_index]
                if item_index < len(block.item_levels)
                else 1
            )
            document.add_span(
                DocumentElementType.LIST_ITEM,
                item_start,
                item_end,
                parent_id=list_id,
                level=level,
                provenance=_element_provenance(
                    cls.name,
                    (
                        ("page_number", page_number),
                        ("item_index", item_index),
                    ),
                ),
                evidence=("pdf_list_marker_prefix",),
                recognition=RecognitionType.HEURISTIC,
                confidence=block.confidence,
                uncertain=block.uncertain,
            )

    @classmethod
    def _emit_table_block(
        cls,
        document: _StructuredDocument,
        block: "PdfExtractor._Block",
        page_id: str,
        page_number: int,
        chunks: list["PdfExtractor._Chunk"],
    ) -> None:
        table_start = document.length
        rows: list[tuple[int, int, int, list[tuple[int, int, int]]]] = []
        for row_index, line in enumerate(block.lines):
            if row_index:
                document.append("\n")
            row_start = document.length
            cells: list[tuple[int, int, int]] = []
            for column_index, cell in enumerate(line.cells):
                if column_index:
                    document.append("\t")
                cell_start = document.length
                document.append(cell)
                cells.append((cell_start, document.length, column_index))
            rows.append((row_start, document.length, row_index, cells))
        table_end = document.length
        metadata = [
            ("page_number", page_number),
            *block.metadata,
        ]
        if block.lines[0].x is not None:
            metadata.append(("pdf_x", round(block.lines[0].x, 2)))
        if block.lines[0].y is not None:
            metadata.append(("pdf_baseline_y", round(block.lines[0].y, 2)))
        table_id = document.add_span(
            DocumentElementType.TABLE,
            table_start,
            table_end,
            parent_id=page_id,
            provenance=_element_provenance(cls.name, tuple(metadata)),
            evidence=block.evidence,
            recognition=RecognitionType.HEURISTIC,
            confidence=block.confidence,
            uncertain=block.uncertain,
        )
        for row_start, row_end, row_index, cells in rows:
            row_id = document.add_span(
                DocumentElementType.ROW,
                row_start,
                row_end,
                parent_id=table_id,
                provenance=_element_provenance(
                    cls.name,
                    (
                        ("page_number", page_number),
                        ("row_index", row_index),
                    ),
                ),
                evidence=("pdf_table_row",),
                recognition=RecognitionType.HEURISTIC,
                confidence=block.confidence,
                uncertain=block.uncertain,
            )
            for cell_start, cell_end, column_index in cells:
                document.add_span(
                    DocumentElementType.CELL,
                    cell_start,
                    cell_end,
                    parent_id=row_id,
                    provenance=_element_provenance(
                        cls.name,
                        (
                            ("page_number", page_number),
                            ("row_index", row_index),
                            ("column_index", column_index),
                        ),
                    ),
                    evidence=("pdf_table_cell",),
                    recognition=RecognitionType.HEURISTIC,
                    confidence=block.confidence,
                    uncertain=block.uncertain,
                )

    # ------------------------------------------------------------------
    # Liens et annotations
    # ------------------------------------------------------------------

    @classmethod
    def _link_target(cls, annotation: dict) -> tuple[str, str] | None:
        action = annotation.get("/A")
        if isinstance(action, dict):
            uri = action.get("/URI")
            if uri:
                return "uri", str(uri)
            destination = action.get("/D")
            if destination is not None:
                return "internal", str(destination)
        destination = annotation.get("/Dest")
        if destination is not None:
            return "internal", str(destination)
        return None

    @classmethod
    def _emit_link_elements(
        cls,
        document: _StructuredDocument,
        page_id: str,
        page_number: int,
        annotations: tuple[dict, ...],
        chunks: list["PdfExtractor._Chunk"],
    ) -> None:
        for annotation in annotations:
            if str(annotation.get("/Subtype", "")) != "/Link":
                continue
            target = cls._link_target(annotation)
            rect = cls._annotation_rect(annotation)
            if target is None or rect is None:
                continue
            x0, y0, x1, y1 = rect
            matched = [
                chunk
                for chunk in chunks
                if chunk.absolute_start is not None
                and chunk.x is not None
                and chunk.y is not None
                and x0 - 2.0 <= chunk.x <= x1 + 2.0
                and y0 - 2.0 <= chunk.y <= y1 + 2.0
            ]
            if not matched:
                continue
            start = min(
                chunk.absolute_start
                for chunk in matched
                if chunk.absolute_start is not None
            )
            end = max(
                chunk.absolute_end
                for chunk in matched
                if chunk.absolute_end is not None
            )
            if end <= start:
                continue
            kind, value = target
            document.add_span(
                DocumentElementType.OTHER,
                start,
                end,
                parent_id=page_id,
                provenance=_element_provenance(
                    cls.name,
                    (
                        ("page_number", page_number),
                        (f"pdf_link_{kind}", value),
                        ("annotation_subtype", "Link"),
                    ),
                ),
                evidence=("pdf_link_annotation_geometry",),
                recognition=RecognitionType.HEURISTIC,
                confidence=0.8,
                uncertain=True,
            )

    # ------------------------------------------------------------------
    # Contenu avancé du PDF
    # ------------------------------------------------------------------

    @staticmethod
    def _outline_entries(reader: PdfReader) -> list[tuple[int, str, int | None]]:
        entries: list[tuple[int, str, int | None]] = []

        def walk(items: object, depth: int) -> None:
            if not isinstance(items, list) or depth > 16:
                return
            for item in items:
                if isinstance(item, list):
                    walk(item, depth + 1)
                    continue
                if not isinstance(item, dict):
                    continue
                title = str(item.get("/Title", "")).strip()
                page_number = None
                try:
                    page_index = reader.get_destination_page_number(item)
                except Exception:
                    page_index = None
                if isinstance(page_index, int) and page_index >= 0:
                    page_number = page_index + 1
                entries.append((depth, title, page_number))

        try:
            walk(reader.outline, 1)
        except Exception:
            return []
        return entries

    @staticmethod
    def _structure_roles(root: object) -> tuple[bool, dict[str, int]]:
        if not isinstance(root, dict):
            return False, {}
        try:
            mark_info = root.get("/MarkInfo")
            marked = bool(
                isinstance(mark_info, dict) and mark_info.get("/Marked")
            )
            structure = root.get("/StructTreeRoot")
        except Exception:
            return False, {}
        if structure is None:
            return marked, {}
        roles: dict[str, int] = {}
        pending: list[object] = [structure]
        visited = 0
        while pending and visited < 4096:
            node = pending.pop()
            visited += 1
            if hasattr(node, "get_object"):
                try:
                    node = node.get_object()
                except Exception:
                    continue
            if isinstance(node, list):
                pending.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            role = node.get("/S")
            if role:
                key = str(role).lstrip("/")
                roles[key] = roles.get(key, 0) + 1
            kids = node.get("/K")
            if isinstance(kids, list):
                pending.extend(kids)
            elif kids is not None and not isinstance(kids, (int, float, str)):
                pending.append(kids)
        return marked, roles

    @staticmethod
    def _form_metadata(reader: PdfReader) -> list[tuple[str, str | int | float | bool | None]]:
        try:
            fields = reader.get_fields()
        except Exception:
            return []
        if not fields:
            return []
        metadata: list[tuple[str, str | int | float | bool | None]] = [
            ("pdf_form_field_count", len(fields))
        ]
        for name, field in fields.items():
            if not isinstance(field, dict):
                continue
            field_type = str(field.get("/FT", "")).lstrip("/")
            value = field.get("/V")
            metadata.append(
                (
                    f"pdf_form_field:{name}",
                    f"{field_type or 'unknown'}|{value if value is not None else ''}",
                )
            )
        return metadata

    @staticmethod
    def _attachment_metadata(reader: PdfReader) -> list[tuple[str, str | int | float | bool | None]]:
        try:
            names = list(reader.attachments.keys())
        except Exception:
            return []
        if not names:
            return []
        metadata: list[tuple[str, str | int | float | bool | None]] = [
            ("pdf_attachment_count", len(names))
        ]
        for name in names:
            try:
                payload = reader.attachments[name]
                size = sum(len(part) for part in payload)
            except Exception:
                size = None
            metadata.append((f"pdf_attachment:{name}", size))
        return metadata

    @classmethod
    def _document_metadata(
        cls,
        reader: PdfReader,
        pages: list["PdfExtractor._PageData"],
        *,
        decrypted: bool,
    ) -> tuple[tuple[str, str | int | float | bool | None], ...]:
        metadata: list[tuple[str, str | int | float | bool | None]] = [
            ("page_count", len(pages)),
            ("pages_with_text", sum(bool(page.text.strip()) for page in pages)),
            ("pages_without_text", sum(not page.text.strip() for page in pages)),
            ("pages_with_images", sum(bool(page.images) for page in pages)),
            ("text_layer_extraction", True),
            ("ocr_available", False),
            ("pdf_encrypted", bool(reader.is_encrypted)),
            ("pdf_decrypted_with_empty_password", decrypted),
        ]
        image_only_pages = [
            page.number for page in pages if page.images and not page.text.strip()
        ]
        if image_only_pages:
            metadata.append(
                ("ocr_required_pages", ",".join(str(number) for number in image_only_pages))
            )
        failing_pages = [page.number for page in pages if page.error]
        if failing_pages:
            metadata.append(
                ("pdf_unreadable_pages", ",".join(str(number) for number in failing_pages))
            )

        if reader.metadata is not None:
            for name in (
                "title",
                "author",
                "subject",
                "creator",
                "producer",
                "creation_date",
                "modification_date",
            ):
                try:
                    value = getattr(reader.metadata, name, None)
                except Exception:
                    value = None
                if value:
                    metadata.append((f"pdf_{name}", str(value)))
        try:
            xmp = reader.xmp_metadata
        except Exception:
            xmp = None
        metadata.append(("pdf_xmp_metadata", xmp is not None))

        outline = cls._outline_entries(reader)
        metadata.append(("pdf_outline_count", len(outline)))
        for depth, title, page_number in outline:
            metadata.append(
                (
                    "pdf_outline_entry",
                    f"{depth}|{title}|{page_number if page_number is not None else ''}",
                )
            )

        try:
            root = reader.root_object
        except Exception:
            root = None
        marked, roles = cls._structure_roles(root)
        metadata.append(("pdf_tagged", marked))
        metadata.append(("pdf_structure_tree_present", bool(roles)))
        if roles:
            metadata.append(
                (
                    "pdf_structure_roles",
                    ",".join(
                        f"{role}:{count}"
                        for role, count in sorted(roles.items())
                    ),
                )
            )

        annotation_types: dict[str, int] = {}
        link_count = 0
        for page in pages:
            for annotation in page.annotations:
                subtype = str(annotation.get("/Subtype", "")).lstrip("/")
                if not subtype:
                    continue
                annotation_types[subtype] = annotation_types.get(subtype, 0) + 1
                if subtype == "Link":
                    link_count += 1
        metadata.append(("pdf_annotation_count", sum(annotation_types.values())))
        metadata.append(("pdf_link_count", link_count))
        if annotation_types:
            metadata.append(
                (
                    "pdf_annotation_types",
                    ",".join(
                        f"{name}:{count}"
                        for name, count in sorted(annotation_types.items())
                    ),
                )
            )

        metadata.extend(cls._form_metadata(reader))
        metadata.extend(cls._attachment_metadata(reader))
        return tuple(metadata)

    # ------------------------------------------------------------------
    # Point d'entrée
    # ------------------------------------------------------------------

    @classmethod
    def _read_page(cls, page, number: int) -> "PdfExtractor._PageData":
        width = height = None
        rotation = None
        try:
            box = page.mediabox
            width = round(float(box.width), 2)
            height = round(float(box.height), 2)
        except Exception:
            width = height = None
        try:
            rotation = int(page.rotation)
        except Exception:
            rotation = None
        try:
            text, chunks = cls._plain_page_text(page)
            lines: list[PdfExtractor._Line] = []
            if text.strip():
                plain_lines = cls._lines_from_text(text, chunks, None)
                layout_cells = cls._layout_cells(
                    plain_lines,
                    cls._layout_text(page),
                )
                lines = (
                    cls._lines_from_text(text, chunks, layout_cells)
                    if layout_cells is not None
                    else plain_lines
                )
            return cls._PageData(
                number=number,
                text=text,
                lines=lines,
                width=width,
                height=height,
                rotation=rotation,
                images=cls._page_images(page),
                annotations=cls._page_annotations(page),
                image_details=cls._page_image_details(page),
            )
        except (
            PdfReadError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            AttributeError,
        ) as exc:
            return cls._PageData(
                number=number,
                text="",
                lines=[],
                width=width,
                height=height,
                rotation=rotation,
                images=(),
                annotations=(),
                error=type(exc).__name__,
            )

    def extract(self, path: Path) -> DocumentRepresentation:
        source = _read_bytes(path)
        try:
            reader, decrypted = self._open_reader(path, source)
            page_count = len(reader.pages)
            page_list = []
            for index in range(page_count):
                page_list.append(self._read_page(reader.pages[index], index + 1))
        except MalformedDocumentError:
            raise
        except (OSError, PdfReadError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise MalformedDocumentError(
                f"Le fichier PDF {path.name!r} est malformé ou illisible."
            ) from exc

        if not any(page.text.strip() for page in page_list):
            raise NoExtractableContentError(
                f"Aucun texte extractible dans {path.name!r}; "
                "ce PDF peut être constitué d'images et nécessite un OCR."
            )

        document = _StructuredDocument()
        for page in page_list:
            if page.number > 1:
                start, end = document.append("\f")
                document.add_span(
                    DocumentElementType.PAGE_BREAK,
                    start,
                    end,
                    provenance=_element_provenance(
                        self.name,
                        (("page_number", page.number),),
                    ),
                    evidence=("pdf_page_boundary",),
                    recognition=RecognitionType.EXPLICIT,
                )
            page_metadata: list[
                tuple[str, str | int | float | bool | None]
            ] = [
                ("page_number", page.number),
                ("page_width", page.width),
                ("page_height", page.height),
                ("page_rotation", page.rotation),
                ("image_count", len(page.images)),
            ]
            if page.images:
                page_metadata.append(("image_names", ",".join(page.images)))
            if page.image_details:
                page_metadata.append(
                    ("image_details", ";".join(page.image_details))
                )
            if page.error:
                page_metadata.append(("page_read_error", page.error))
            annotation_types: dict[str, int] = {}
            for annotation in page.annotations:
                subtype = str(annotation.get("/Subtype", "")).lstrip("/")
                if subtype:
                    annotation_types[subtype] = (
                        annotation_types.get(subtype, 0) + 1
                    )
            page_metadata.append(
                ("annotation_count", sum(annotation_types.values()))
            )
            if annotation_types:
                page_metadata.append(
                    (
                        "annotation_types",
                        ",".join(
                            f"{name}:{count}"
                            for name, count in sorted(annotation_types.items())
                        ),
                    )
                )
            if not page.text.strip():
                page_id = document.begin(
                    DocumentElementType.OTHER,
                    provenance=_element_provenance(
                        self.name, tuple(page_metadata)
                    ),
                    evidence=(
                        "pdf_image_only_page" if page.images else "pdf_empty_page",
                    ),
                    recognition=RecognitionType.EXPLICIT,
                )
                document.end(page_id)
                continue

            layout = self._build_blocks(page.lines)
            if not self._layout_preserves_text(page, layout):
                # La reconstruction a modifié le contenu : revenir à l'ordre
                # et au texte bruts de la couche texte, sans structure déduite.
                layout = self._build_blocks(
                    self._lines_from_text(page.text, [], None)
                )
                page_metadata.append(
                    ("structure_fallback", "plain_text_order")
                )
            page_metadata.append(
                ("column_count", layout.column_count)
            )
            page_metadata.append(
                ("reading_order", layout.reading_order)
            )
            page_id = document.begin(
                DocumentElementType.OTHER,
                provenance=_element_provenance(self.name, tuple(page_metadata)),
                evidence=("pdf_page_text_layer",),
                recognition=RecognitionType.EXPLICIT,
            )
            chunks = self._emit_page(document, layout, page_id, page.number)
            document.end(page_id)
            self._emit_link_elements(
                document,
                page_id,
                page.number,
                page.annotations,
                chunks,
            )

        metadata = self._document_metadata(
            reader,
            page_list,
            decrypted=decrypted,
        )
        return _structured_representation(
            path,
            document,
            extractor=self.name,
            metadata=metadata,
        )


class XlsxExtractor:
    name = "xlsx"
    extensions = frozenset({"xlsx"})

    @staticmethod
    def _cell_text(value: object) -> str:
        if hasattr(value, "isoformat"):
            return value.isoformat()
        return str(value)

    @staticmethod
    def _is_empty(value: object) -> bool:
        return value is None or value == ""

    @classmethod
    def _detect_table_ranges(
        cls,
        worksheet,
        populated_rows: dict[int, dict[int, object]],
    ) -> list[dict[str, object]]:
        from openpyxl.utils.cell import range_boundaries

        table_ranges = []

        # 1. Tableaux déclarés explicitement dans Excel.
        for table in worksheet.tables.values():
            min_col, min_row, max_col, max_row = range_boundaries(
                table.ref
            )

            header_row_count = int(
                getattr(table, "headerRowCount", 1) or 0
            )
            header_row = min_row if header_row_count > 0 else None

            table_ranges.append(
                {
                    "min_row": min_row,
                    "max_row": max_row,
                    "min_col": min_col,
                    "max_col": max_col,
                    "header_row": header_row,
                    "explicit": True,
                    "table_name": (
                        getattr(table, "displayName", None)
                        or getattr(table, "name", None)
                    ),
                    "table_ref": table.ref,
                    "confidence": None,
                }
            )

        # 2. Détection heuristique des tableaux ordinaires.
        covered_until = 0

        for row_index in sorted(populated_rows):
            if row_index <= covered_until:
                continue

            if any(
                table_range["min_row"] <= row_index
                <= table_range["max_row"]
                for table_range in table_ranges
            ):
                continue

            header_cells = populated_rows[row_index]

            if len(header_cells) < 2:
                continue

            header_values = [
                cell.value
                for cell in header_cells.values()
            ]

            # Une ligne candidate doit contenir plusieurs libellés textuels.
            if not all(
                isinstance(value, str) and value.strip()
                for value in header_values
            ):
                continue

            following_cells = populated_rows.get(row_index + 1)

            if not following_cells:
                continue

            shared_columns = (
                set(header_cells) & set(following_cells)
            )

            if len(shared_columns) < 2:
                continue

            # Il faut un indice concret distinguant les données
            # de la ligne supposée contenir les en-têtes.
            has_type_contrast = any(
                following_cells[column].data_type
                not in {"s", "inlineStr", "str"}
                for column in shared_columns
            )

            if not has_type_contrast:
                continue

            min_col = min(header_cells)
            max_col = max(header_cells)
            max_row = row_index + 1

            # Étendre le tableau tant que les lignes sont contiguës
            # et contiennent des données dans sa zone.
            while max_row + 1 in populated_rows:
                next_cells = populated_rows[max_row + 1]

                if not any(
                    column >= min_col
                    for column in next_cells
                ):
                    break

                max_row += 1
                max_col = max(max_col, max(next_cells))

            table_ranges.append(
                {
                    "min_row": row_index,
                    "max_row": max_row,
                    "min_col": min_col,
                    "max_col": max_col,
                    "header_row": row_index,
                    "explicit": False,
                    "table_name": None,
                    "table_ref": None,
                    "confidence": 0.85,
                }
            )

            covered_until = max_row

        return sorted(
            table_ranges,
            key=lambda item: (
                item["min_row"],
                item["min_col"],
            ),
        )

    def extract(self, path: Path) -> DocumentRepresentation:
        workbook = None
        cached_workbook = None

        try:
            workbook = load_workbook(
                filename=path,
                read_only=False,
                data_only=False,
                keep_links=False,
            )

            # Deuxième lecture : récupérer les résultats calculés
            # lorsqu'ils sont effectivement présents dans le fichier.
            cached_workbook = load_workbook(
                filename=path,
                read_only=False,
                data_only=True,
                keep_links=False,
            )

        except (
            OSError,
            zipfile.BadZipFile,
            InvalidFileException,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:
            if cached_workbook is not None:
                cached_workbook.close()
            if workbook is not None:
                workbook.close()

            raise MalformedDocumentError(
                f"Le classeur Excel {path.name!r} est malformé ou illisible."
            ) from exc

        document = _StructuredDocument()

        sheet_count = len(workbook.worksheets)
        hidden_sheets = 0
        extracted_cells = 0
        extracted_tables = 0
        heuristic_tables = 0

        try:
            for sheet_index, worksheet in enumerate(
                workbook.worksheets,
                start=1,
            ):
                sheet_name = worksheet.title
                sheet_state = worksheet.sheet_state

                if sheet_state != "visible":
                    hidden_sheets += 1

                # Référencer le nom de la feuille dans le document.
                heading_start, _ = document.append(
                    f"{sheet_name}\n"
                )

                document.add_span(
                    DocumentElementType.HEADING,
                    heading_start,
                    heading_start + len(sheet_name),
                    provenance=_element_provenance(
                        self.name,
                        (
                            ("sheet_name", sheet_name),
                            ("sheet_index", sheet_index),
                        ),
                    ),
                    evidence=("xlsx_worksheet_name",),
                    recognition=RecognitionType.EXPLICIT,
                )

                # Conteneur de feuille : il ne représente pas
                # artificiellement un tableau Excel.
                sheet_id = document.begin(
                    DocumentElementType.OTHER,
                    provenance=_element_provenance(
                        self.name,
                        (
                            ("sheet_name", sheet_name),
                            ("sheet_index", sheet_index),
                            ("sheet_state", sheet_state),
                            ("container_kind", "worksheet"),
                        ),
                    ),
                    evidence=("xlsx_worksheet",),
                    recognition=RecognitionType.EXPLICIT,
                )

                cached_worksheet = cached_workbook[sheet_name]

                # Conserver les cellules pour pouvoir représenter
                # les positions vides à l'intérieur d'un tableau.
                cells_by_row = {}
                populated_rows = {}

                for row in worksheet.iter_rows():
                    if not row:
                        continue

                    row_index = row[0].row

                    row_cells = {
                        cell.column: cell
                        for cell in row
                    }

                    cells_by_row[row_index] = row_cells

                    non_empty_cells = {
                        cell.column: cell
                        for cell in row
                        if (
                            cell.__class__.__name__ != "MergedCell"
                            and not self._is_empty(cell.value)
                        )
                    }

                    if non_empty_cells:
                        populated_rows[row_index] = non_empty_cells

                # Identifier les zones tabulaires de la feuille.
                table_ranges = self._detect_table_ranges(
                    worksheet,
                    populated_rows,
                )

                merged_anchors = {
                    merged_range.start_cell.coordinate: str(merged_range)
                    for merged_range in worksheet.merged_cells.ranges
                }

                active_table_id = None
                active_table_range = None

                for row_index in sorted(cells_by_row):
                    current_table_range = next(
                        (
                            table_range
                            for table_range in table_ranges
                            if (
                                table_range["min_row"]
                                <= row_index
                                <= table_range["max_row"]
                            )
                        ),
                        None,
                    )

                    # Fermer un tableau lorsque sa zone est terminée.
                    if (
                        active_table_id is not None
                        and current_table_range is not active_table_range
                    ):
                        document.end(active_table_id)
                        active_table_id = None
                        active_table_range = None

                    # Ouvrir le prochain tableau identifié.
                    if (
                        current_table_range is not None
                        and active_table_id is None
                    ):
                        explicit = current_table_range["explicit"]

                        table_metadata = [
                            ("sheet_name", sheet_name),
                            ("sheet_index", sheet_index),
                            ("table_ref", current_table_range["table_ref"]),
                            ("table_name", current_table_range["table_name"]),
                            (
                                "header_row",
                                current_table_range["header_row"],
                            ),
                            (
                                "structure_recognition",
                                "explicit" if explicit else "heuristic",
                            ),
                        ]

                        if explicit:
                            evidence = ("xlsx_excel_table_definition",)
                            recognition = RecognitionType.EXPLICIT
                            confidence = None
                        else:
                            evidence = (
                                "xlsx_header_row_heuristic",
                                "xlsx_column_type_contrast",
                            )
                            recognition = RecognitionType.HEURISTIC
                            confidence = current_table_range["confidence"]
                            heuristic_tables += 1

                        active_table_id = document.begin(
                            DocumentElementType.TABLE,
                            provenance=_element_provenance(
                                self.name,
                                tuple(table_metadata),
                            ),
                            evidence=evidence,
                            recognition=recognition,
                            confidence=confidence,
                        )

                        active_table_range = current_table_range
                        extracted_tables += 1

                    non_empty_cells = populated_rows.get(row_index)

                    # Une ligne entièrement vide ne constitue pas
                    # à elle seule un enregistrement identifiable.
                    if not non_empty_cells:
                        continue

                    row_cells = cells_by_row[row_index]

                    table_range = active_table_range
                    in_table = table_range is not None

                    header_row = (
                        table_range["header_row"]
                        if in_table
                        else None
                    )

                    is_header_row = (
                        header_row is not None
                        and row_index == header_row
                    )

                    is_table_data_row = (
                        header_row is not None
                        and row_index > header_row
                    )

                    # Associer les colonnes à leurs en-têtes.
                    header_map = {}

                    if in_table and header_row is not None:
                        header_cells = cells_by_row.get(header_row, {})

                        for column in range(
                            table_range["min_col"],
                            table_range["max_col"] + 1,
                        ):
                            header_cell = header_cells.get(column)

                            if (
                                header_cell is None
                                or header_cell.__class__.__name__
                                == "MergedCell"
                                or self._is_empty(header_cell.value)
                            ):
                                continue

                            header_map[column] = (
                                self._cell_text(header_cell.value),
                                header_cell.coordinate,
                            )

                    if in_table:
                        first_column = min(
                            table_range["min_col"],
                            min(non_empty_cells),
                        )
                        last_column = max(
                            table_range["max_col"],
                            max(non_empty_cells),
                        )
                    else:
                        first_column = min(non_empty_cells)
                        last_column = max(non_empty_cells)

                    columns = list(
                        range(first_column, last_column + 1)
                    )

                    # Construire le contexte de la ligne sous une forme
                    # JSON compatible avec Provenance.metadata.
                    row_context = None

                    if is_table_data_row:
                        context_entries = []

                        for column in range(
                            table_range["min_col"],
                            table_range["max_col"] + 1,
                        ):
                            cell = row_cells.get(column)

                            if (
                                cell is None
                                or cell.__class__.__name__ == "MergedCell"
                                or self._is_empty(cell.value)
                            ):
                                cell_value = None
                            else:
                                cell_value = self._cell_text(cell.value)

                            header_info = header_map.get(column)

                            context_entries.append(
                                {
                                    "header": (
                                        header_info[0]
                                        if header_info is not None
                                        else None
                                    ),
                                    "header_coordinate": (
                                        header_info[1]
                                        if header_info is not None
                                        else None
                                    ),
                                    "cell_coordinate": (
                                        cell.coordinate
                                        if cell is not None
                                        else None
                                    ),
                                    "value": cell_value,
                                }
                            )

                        row_context = json.dumps(
                            context_entries,
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )

                    # Produire le texte de la ligne en préservant
                    # les séparateurs et les positions des cellules vides.
                    row_values = []

                    for column in columns:
                        cell = row_cells.get(column)

                        if (
                            cell is None
                            or cell.__class__.__name__ == "MergedCell"
                            or self._is_empty(cell.value)
                        ):
                            row_values.append("")
                        else:
                            row_values.append(
                                self._cell_text(cell.value)
                            )

                    row_text = "\t".join(row_values)

                    row_start, row_end = document.append(
                        row_text + "\n"
                    )

                    if in_table and not table_range["explicit"]:
                        row_evidence = (
                            "xlsx_worksheet_row",
                            "xlsx_table_row_heuristic",
                        )
                        row_recognition = RecognitionType.HEURISTIC
                        row_confidence = table_range["confidence"]
                    else:
                        row_evidence = ("xlsx_worksheet_row",)
                        row_recognition = RecognitionType.EXPLICIT
                        row_confidence = None

                    row_id = document.add_span(
                        DocumentElementType.ROW,
                        row_start,
                        row_end,
                        parent_id=(
                            active_table_id
                            if in_table
                            else sheet_id
                        ),
                        provenance=_element_provenance(
                            self.name,
                            (
                                ("sheet_name", sheet_name),
                                ("row_index", row_index),
                                ("table_row", in_table),
                            ),
                        ),
                        evidence=row_evidence,
                        recognition=row_recognition,
                        confidence=row_confidence,
                    )

                    # Position initiale de chaque cellule dans le texte.
                    cell_offset = row_start

                    for column_index, column in enumerate(columns):
                        cell = row_cells.get(column)

                        is_merged_placeholder = (
                            cell is not None
                            and cell.__class__.__name__ == "MergedCell"
                        )

                        if (
                            cell is None
                            or is_merged_placeholder
                            or self._is_empty(cell.value)
                        ):
                            value = ""
                        else:
                            value = self._cell_text(cell.value)

                        header_info = header_map.get(column)

                        significant_empty = (
                            is_table_data_row
                            and header_info is not None
                            and cell is not None
                            and not is_merged_placeholder
                            and self._is_empty(cell.value)
                        )

                        # Ne pas matérialiser les cellules vides
                        # des zones qui ne constituent pas des données attendues.
                        if value != "" or significant_empty:
                            cell_end = cell_offset + len(value)

                            cell_metadata = [
                                ("sheet_name", sheet_name),
                                (
                                    "cell_coordinate",
                                    (
                                        cell.coordinate
                                        if cell is not None
                                        else None
                                    ),
                                ),
                                ("row_index", row_index),
                                ("column_index", column),
                                (
                                    "cell_data_type",
                                    (
                                        cell.data_type
                                        if cell is not None
                                        else None
                                    ),
                                ),
                                (
                                    "number_format",
                                    (
                                        cell.number_format
                                        if cell is not None
                                        else None
                                    ),
                                ),
                                (
                                    "cell_state",
                                    (
                                        "empty"
                                        if significant_empty
                                        else (
                                            "formula"
                                            if (
                                                cell is not None
                                                and cell.data_type == "f"
                                            )
                                            else "value"
                                        )
                                    ),
                                ),
                                (
                                    "cell_role",
                                    (
                                        "header"
                                        if is_header_row
                                        else (
                                            "data"
                                            if is_table_data_row
                                            else "unclassified"
                                        )
                                    ),
                                ),
                            ]

                            if header_info is not None and is_table_data_row:
                                cell_metadata.extend(
                                    [
                                        ("header", header_info[0]),
                                        (
                                            "header_coordinate",
                                            header_info[1],
                                        ),
                                        (
                                            "header_recognition",
                                            (
                                                "explicit"
                                                if table_range["explicit"]
                                                else "heuristic"
                                            ),
                                        ),
                                    ]
                                )

                            if row_context is not None:
                                cell_metadata.append(
                                    ("row_context", row_context)
                                )

                            if cell is not None:
                                merged_range = merged_anchors.get(
                                    cell.coordinate
                                )

                                if merged_range is not None:
                                    cell_metadata.append(
                                        ("merged_range", merged_range)
                                    )

                                # Conserver la formule et son résultat
                                # mis en cache, sans prétendre recalculer
                                # la formule.
                                if cell.data_type == "f":
                                    cached_cell = cached_worksheet[
                                        cell.coordinate
                                    ]

                                    cached_value = (
                                        None
                                        if cached_cell.value is None
                                        else self._cell_text(
                                            cached_cell.value
                                        )
                                    )

                                    cell_metadata.extend(
                                        [
                                            ("formula", str(cell.value)),
                                            (
                                                "cached_value",
                                                cached_value,
                                            ),
                                        ]
                                    )

                            document.add_span(
                                DocumentElementType.CELL,
                                cell_offset,
                                cell_end,
                                parent_id=row_id,
                                provenance=_element_provenance(
                                    self.name,
                                    tuple(cell_metadata),
                                ),
                                evidence=(
                                    (
                                        "xlsx_significant_empty_cell",
                                        "xlsx_table_column_header",
                                    )
                                    if significant_empty
                                    else ("xlsx_cell_value",)
                                ),
                                recognition=RecognitionType.EXPLICIT,
                            )

                            extracted_cells += 1

                        # Avancer jusqu'à la position de la prochaine
                        # cellule, en tenant compte de la tabulation.
                        if column_index < len(columns) - 1:
                            cell_offset += len(value) + 1

                if active_table_id is not None:
                    document.end(active_table_id)

                document.end(sheet_id)

        except (
            OSError,
            zipfile.BadZipFile,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
        ) as exc:
            raise MalformedDocumentError(
                f"Impossible d'extraire correctement le classeur Excel "
                f"{path.name!r}."
            ) from exc

        finally:
            cached_workbook.close()
            workbook.close()

        if extracted_cells == 0:
            raise NoExtractableContentError(
                f"Aucune cellule contenant des données extractibles "
                f"dans {path.name!r}."
            )

        return _structured_representation(
            path,
            document,
            extractor=self.name,
            metadata=(
                ("sheet_count", sheet_count),
                ("hidden_sheet_count", hidden_sheets),
                ("extracted_cell_count", extracted_cells),
                ("extracted_table_count", extracted_tables),
                ("heuristic_table_count", heuristic_tables),
                ("formula_mode", "formulas_and_cached_values"),
            ),
        )

def default_extractors() -> Iterable[DocumentExtractor]:
    return (
        PdfExtractor(),
        DocxExtractor(),
        PlainTextExtractor(),
        CsvExtractor(),
        JsonExtractor(),
        HtmlExtractor(),
        XmlExtractor(),
        RtfExtractor(),
        OdtExtractor(),
        XlsxExtractor(),
    )


__all__ = [
    "CsvExtractor",
    "DocxExtractor",
    "DocumentExtractor",
    "ExtractionError",
    "ExtractionReadError",
    "HtmlExtractor",
    "JsonExtractor",
    "MalformedDocumentError",
    "NoExtractableContentError",
    "OdtExtractor",
    "PdfExtractor",
    "PlainTextExtractor",
    "RtfExtractor",
    "XmlExtractor",
    "default_extractors",
    "XlsxExtractor",
]
