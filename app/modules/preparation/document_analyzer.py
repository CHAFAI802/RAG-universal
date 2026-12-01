import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, replace

from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    RecognitionType,
)


_LIST_MARKER = re.compile(r"^([ \t]*)(?:[-*+]|\d+[.)]|[A-Za-z][.)])\s+\S")
_OUTLINE_HEADING = re.compile(r"^\s*(\d+(?:\.\d+){1,5})[.)]?\s+\S")
_INTRODUCED_HEADING = re.compile(
    r"^\s*(chapitre|chapter|section|article|partie|part)\s+"
    r"([0-9]+|[ivxlcdm]+)\b(?:[.: -]+.*)?$",
    re.IGNORECASE,
)
_CAPTION = re.compile(
    r"^\s*(?:tableau|table|figure|fig\.|illustration)\s+\d+\b",
    re.IGNORECASE,
)
_WARNING_WORDS = re.compile(
    r"\b(?:warning|caution|alert|attention|avertissement|mise en garde|"
    r"dosage|dose|contre-indication)\b",
    re.IGNORECASE,
)
_SENSITIVE_VALUE = re.compile(
    r"(?<!\w)\d+(?:[.,:/-]\d+)*(?:\s*(?:%|[A-Za-zµμ°]+))?",
    re.UNICODE,
)
_IDENTIFIER = re.compile(r"\b[A-Z][A-Z0-9]*(?:[-_/][A-Z0-9]+)+\b")

@dataclass(frozen=True)
class DocumentDiagnostic:
    """Diagnostic localisé et exploitable par la chaîne de préparation."""

    code: str
    severity: str
    element_id: str | None
    evidence: tuple[str, ...]
    recommendation: str
    category: str = "content"
    certainty: str = "certain"
    start: int | None = None
    end: int | None = None
    source_start: int | None = None
    source_end: int | None = None
    element_type: DocumentElementType | None = None
    excerpt: str | None = None

    def __post_init__(self) -> None:
        if self.severity not in {"error", "warning", "info"}:
            raise ValueError("La sévérité d'un diagnostic est invalide.")
        if self.certainty not in {"certain", "suspected"}:
            raise ValueError("La certitude d'un diagnostic est invalide.")
        if (self.start is None) != (self.end is None):
            raise ValueError("Les bornes d'un diagnostic doivent être fournies ensemble.")
        if self.start is not None and (self.start < 0 or self.end is None or self.end < self.start):
            raise ValueError("Les bornes d'un diagnostic sont invalides.")
        if (self.source_start is None) != (self.source_end is None):
            raise ValueError(
                "Les bornes source d'un diagnostic doivent être fournies ensemble."
            )
        if self.source_start is not None and (
            self.source_start < 0
            or self.source_end is None
            or self.source_end < self.source_start
        ):
            raise ValueError("Les bornes source d'un diagnostic sont invalides.")


@dataclass(frozen=True)
class DocumentAnalysis:
    document: DocumentRepresentation
    character_count: int
    non_whitespace_character_count: int
    line_count: int
    paragraph_count: int
    heading_count: int
    list_item_count: int
    table_count: int
    table_row_count: int
    cell_count: int
    page_break_count: int
    replacement_character_count: int
    control_character_count: int
    repeated_line_count: int
    anomalies: tuple[str, ...]
    diagnostics: tuple[DocumentDiagnostic, ...] = ()

    @property
    def error_diagnostics(self) -> tuple[DocumentDiagnostic, ...]:
        return tuple(
            diagnostic
            for diagnostic in self.diagnostics
            if diagnostic.severity == "error"
        )

    @property
    def certain_error_diagnostics(self) -> tuple[DocumentDiagnostic, ...]:
        return tuple(
            diagnostic
            for diagnostic in self.diagnostics
            if diagnostic.severity == "error"
            and diagnostic.certainty == "certain"
        )


@dataclass(frozen=True)
class DiagnosticTransition:
    """Évolution des diagnostics entre deux analyses successives."""

    stage: str
    resolved: tuple[DocumentDiagnostic, ...] = ()
    persistent: tuple[DocumentDiagnostic, ...] = ()
    introduced: tuple[DocumentDiagnostic, ...] = ()


@dataclass(frozen=True)
class DiagnosticEvolution:
    """Suivi complet des trois cycles d'analyse de la préparation."""

    initial: tuple[DocumentDiagnostic, ...] = ()
    final: tuple[DocumentDiagnostic, ...] = ()
    transitions: tuple[DiagnosticTransition, ...] = ()

    def at(self, stage: str) -> DiagnosticTransition | None:
        return next(
            (
                transition
                for transition in self.transitions
                if transition.stage == stage
            ),
            None,
        )

    @property
    def resolved(self) -> tuple[DocumentDiagnostic, ...]:
        return tuple(
            diagnostic
            for transition in self.transitions
            for diagnostic in transition.resolved
        )

    @property
    def persistent(self) -> tuple[DocumentDiagnostic, ...]:
        return tuple(
            diagnostic
            for transition in self.transitions
            for diagnostic in transition.persistent
        )

    @property
    def introduced(self) -> tuple[DocumentDiagnostic, ...]:
        return tuple(
            diagnostic
            for transition in self.transitions
            for diagnostic in transition.introduced
        )


def _diagnostic_match_keys(
    diagnostic: DocumentDiagnostic,
) -> tuple[tuple[object, ...], ...]:
    excerpt = diagnostic.excerpt or ""
    return (
        (
            diagnostic.code,
            diagnostic.element_id,
            excerpt,
            diagnostic.start,
            diagnostic.end,
        ),
        (
            diagnostic.code,
            diagnostic.element_id,
            excerpt,
            diagnostic.source_start,
            diagnostic.source_end,
        ),
        (diagnostic.code, diagnostic.element_id, excerpt),
        (diagnostic.code, excerpt),
        (diagnostic.code, diagnostic.element_id),
    )


def compare_diagnostics(
    previous: DocumentAnalysis,
    current: DocumentAnalysis,
    *,
    stage: str,
) -> DiagnosticTransition:
    """Compare deux analyses en préservant le lien à l'élément et au texte.

    La comparaison combine l'identifiant d'élément, les bornes source et un
    extrait de contenu afin qu'un déplacement d'offsets ou un identifiant
    modifié ne fasse pas apparaître une anomalie comme nouvelle.
    """

    previous_diagnostics = previous.diagnostics
    current_diagnostics = current.diagnostics
    previous_keys = [
        _diagnostic_match_keys(diagnostic)
        for diagnostic in previous_diagnostics
    ]
    current_keys = [
        _diagnostic_match_keys(diagnostic)
        for diagnostic in current_diagnostics
    ]
    matched_previous: set[int] = set()
    matched_current: set[int] = set()

    for level in range(5):
        for current_index, keys in enumerate(current_keys):
            if current_index in matched_current:
                continue
            for previous_index, previous_key in enumerate(previous_keys):
                if previous_index in matched_previous:
                    continue
                if previous_key[level] == keys[level]:
                    matched_previous.add(previous_index)
                    matched_current.add(current_index)
                    break

    return DiagnosticTransition(
        stage=stage,
        resolved=tuple(
            diagnostic
            for index, diagnostic in enumerate(previous_diagnostics)
            if index not in matched_previous
        ),
        persistent=tuple(
            diagnostic
            for index, diagnostic in enumerate(previous_diagnostics)
            if index in matched_previous
        ),
        introduced=tuple(
            diagnostic
            for index, diagnostic in enumerate(current_diagnostics)
            if index not in matched_current
        ),
    )


@dataclass(frozen=True)
class _Line:
    start: int
    content_end: int
    end: int
    text: str
    ending: str


@dataclass(frozen=True)
class _Block:
    lines: tuple[_Line, ...]
    block_type: str
    confidence: float = 1.0
    evidence: tuple[str, ...] = ()
    recognition: RecognitionType = RecognitionType.HEURISTIC
    page_break_lines: tuple[_Line, ...] = ()


class DocumentAnalyzer:
    VERSION = "2.0.0"

    def analyze(
        self,
        content: str | DocumentRepresentation,
        *,
        source_format: str | None = None,
    ) -> DocumentAnalysis:
        diagnostics: tuple[DocumentDiagnostic, ...] = ()

        if isinstance(content, str):
            document = self._from_plain_text(content, source_format)

        elif isinstance(content, DocumentRepresentation):
            if not content.elements:
                document = self._from_plain_text(
                    content.text,
                    source_format or content.source_format,
                )

                reconstructed_elements = document.elements

                if content.source_length not in {None, len(content.text)}:
                    reconstructed_elements = tuple(
                        replace(
                            element,
                            source_start=None,
                            source_end=None,
                        )
                        for element in reconstructed_elements
                    )

                document = replace(
                    document,
                    document_id=content.document_id,
                    elements=reconstructed_elements,
                    source_length=content.source_length,
                    provenance=content.provenance,
                    resources=content.resources,
                    source_format=content.source_format or source_format,
                )

            else:
                # Préserver intégralement une représentation structurée.
                document = content

        else:
            raise TypeError(
                "L'analyse attend du texte ou une représentation documentaire."
            )

        diagnostics = self._validate_representation(document)
        diagnostics += self._content_diagnostics(document)

        text = document.text
        lines = text.splitlines()
        non_empty_lines = [line.strip() for line in lines if line.strip()]
        frequencies = Counter(non_empty_lines)
        repeated_line_count = sum(
            count - 1 for count in frequencies.values() if count > 1
        )
        replacement_count = text.count("\ufffd")
        control_count = sum(
            1
            for character in text
            if unicodedata.category(character) == "Cc"
            and character not in "\n\r\t\f"
        )

        counts = Counter(element.element_type for element in document.elements)
        anomalies = []
        if replacement_count:
            anomalies.append("replacement_characters")
        if control_count:
            anomalies.append("control_characters")
        if repeated_line_count:
            anomalies.append("repeated_lines")
        if any(element.uncertain for element in document.elements):
            anomalies.append("uncertain_structure")

        return DocumentAnalysis(
            document=document,
            character_count=len(text),
            non_whitespace_character_count=sum(
                not character.isspace() for character in text
            ),
            line_count=len(lines),
            paragraph_count=counts[DocumentElementType.PARAGRAPH],
            heading_count=counts[DocumentElementType.HEADING],
            list_item_count=counts[DocumentElementType.LIST_ITEM],
            table_count=counts[DocumentElementType.TABLE],
            table_row_count=counts[DocumentElementType.ROW],
            cell_count=counts[DocumentElementType.CELL],
            page_break_count=counts[DocumentElementType.PAGE_BREAK],
            replacement_character_count=replacement_count,
            control_character_count=control_count,
            repeated_line_count=repeated_line_count,
            anomalies=tuple(anomalies),
            diagnostics=diagnostics,
        )

    def _from_plain_text(
        self,
        text: str,
        source_format: str | None,
    ) -> DocumentRepresentation:
        lines = self._physical_lines(text)
        blocks: list[_Block] = []
        pending: list[_Line] = []

        def flush_pending() -> None:
            if not pending:
                return
            blocks.extend(
                self._split_nonblank_block(
                    tuple(pending),
                    source_format=source_format,
                )
            )
            pending.clear()

        for line in lines:
            if line.ending == "\f":
                if line.text:
                    pending.append(line)
                flush_pending()
                blocks.append(
                    _Block(
                        lines=(line,),
                        block_type="page_break",
                        recognition=RecognitionType.EXPLICIT,
                        evidence=("form_feed_page_boundary",),
                    )
                )
            elif not line.text.strip():
                flush_pending()
            else:
                pending.append(line)
        flush_pending()
        blocks = self._join_page_continued_paragraphs(blocks)

        elements: list[DocumentElement] = []
        for block_index, block in enumerate(blocks):
            if block.block_type == "page_break":
                line = block.lines[0]
                start = line.content_end
                self._append_element(
                    elements,
                    text,
                    DocumentElementType.PAGE_BREAK,
                    start,
                    line.end,
                    content=text[start : line.end],
                    recognition=block.recognition,
                    evidence=block.evidence,
                    confidence=1.0,
                )
                continue

            first = block.lines[0]
            last = block.lines[-1]
            start = first.start
            end = last.content_end
            block_text = text[start:end]

            if block.block_type == "table":
                self._append_table(
                    elements,
                    text,
                    block.lines,
                    source_format=source_format,
                    confidence=block.confidence,
                    evidence=block.evidence,
                    recognition=block.recognition,
                )
            elif block.block_type == "list":
                self._append_list(elements, text, block.lines)
            elif block.block_type == "continued_paragraph":
                paragraph_id = self._element_id(
                    DocumentElementType.PARAGRAPH,
                    start,
                    end,
                )
                page_break_ids = []
                for break_line in block.page_break_lines:
                    break_start = break_line.content_end
                    break_id = self._element_id(
                        DocumentElementType.PAGE_BREAK,
                        break_start,
                        break_line.end,
                    )
                    page_break_ids.append(break_id)
                    elements.append(
                        DocumentElement(
                            element_id=break_id,
                            element_type=DocumentElementType.PAGE_BREAK,
                            content=text[break_start:break_line.end],
                            order=0,
                            start=break_start,
                            end=break_line.end,
                            source_start=break_start,
                            source_end=break_line.end,
                            parent_id=paragraph_id,
                            evidence=("explicit_form_feed",),
                            recognition=RecognitionType.EXPLICIT,
                            confidence=1.0,
                        )
                    )
                elements.append(
                    DocumentElement(
                        element_id=paragraph_id,
                        element_type=DocumentElementType.PARAGRAPH,
                        content=block_text,
                        order=0,
                        start=start,
                        end=end,
                        source_start=start,
                        source_end=end,
                        child_ids=tuple(page_break_ids),
                        evidence=block.evidence,
                        recognition=block.recognition,
                        confidence=block.confidence,
                        uncertain=True,
                    )
                )
            elif block.block_type == "caption":
                self._append_element(
                    elements,
                    text,
                    DocumentElementType.CAPTION,
                    start,
                    end,
                    content=block_text,
                    recognition=RecognitionType.HEURISTIC,
                    confidence=0.88,
                    evidence=("caption_label_and_number",),
                )
            elif block.block_type == "heading":
                level, evidence, confidence, recognition = self._heading_info(
                    block_text
                )
                self._append_element(
                    elements,
                    text,
                    DocumentElementType.HEADING,
                    start,
                    end,
                    content=block_text,
                    level=level,
                    recognition=recognition,
                    confidence=confidence,
                    evidence=evidence,
                    uncertain=recognition == RecognitionType.HEURISTIC,
                )
            elif (
                len(block.lines) == 1
                and self._is_heuristic_heading(
                    block_text,
                    block_index=block_index,
                    block_count=len(blocks),
                )
            ):
                self._append_element(
                    elements,
                    text,
                    DocumentElementType.HEADING,
                    start,
                    end,
                    content=block_text,
                    level=1,
                    recognition=RecognitionType.HEURISTIC,
                    confidence=0.56,
                    evidence=(
                        "isolated_title_like_line",
                        "document_position",
                        "adjacent_content",
                    ),
                    uncertain=True,
                )
            else:
                self._append_element(
                    elements,
                    text,
                    DocumentElementType.PARAGRAPH,
                    start,
                    end,
                    content=block_text,
                    recognition=RecognitionType.HEURISTIC,
                    confidence=0.9,
                    evidence=("blank_line_or_block_boundary",),
                )

        ordered_elements = tuple(
            replace(element, order=index)
            for index, element in enumerate(
                sorted(
                    elements,
                    key=lambda element: (
                        element.start if element.start is not None else -1,
                        -(
                            element.end - element.start
                            if element.start is not None
                            and element.end is not None
                            else 0
                        ),
                        element.element_type.value,
                    ),
                )
            )
        )
        return DocumentRepresentation(
            text=text,
            elements=ordered_elements,
            source_format=source_format,
            source_length=len(text),
        )

    @staticmethod
    def _join_page_continued_paragraphs(
        blocks: list[_Block],
    ) -> list[_Block]:
        joined = []
        index = 0
        while index < len(blocks):
            if (
                index + 2 < len(blocks)
                and blocks[index].block_type == "paragraph"
                and blocks[index + 1].block_type == "page_break"
                and blocks[index + 2].block_type == "paragraph"
            ):
                before = blocks[index].lines[-1].text.strip()
                after = blocks[index + 2].lines[0].text.strip()
                if (
                    before
                    and after
                    and before[-1] not in ".!?"
                    and after[0].islower()
                ):
                    joined.append(
                        _Block(
                            lines=(
                                blocks[index].lines
                                + blocks[index + 2].lines
                            ),
                            block_type="continued_paragraph",
                            confidence=0.76,
                            evidence=(
                                "lowercase_continuation_after_page_break",
                                "nonterminal_previous_line",
                            ),
                            recognition=RecognitionType.HEURISTIC,
                            page_break_lines=blocks[index + 1].lines,
                        )
                    )
                    index += 3
                    continue
            joined.append(blocks[index])
            index += 1
        return joined

    @staticmethod
    def _physical_lines(text: str) -> list[_Line]:
        lines = []
        start = 0
        while start < len(text):
            position = start
            while position < len(text) and text[position] not in "\r\n\f":
                position += 1
            content_end = position
            if position < len(text):
                if text[position] == "\r" and text[position : position + 2] == "\r\n":
                    position += 2
                else:
                    position += 1
            lines.append(
                _Line(
                    start=start,
                    content_end=content_end,
                    end=position,
                    text=text[start:content_end],
                    ending=text[content_end:position],
                )
            )
            start = position
        return lines

    def _split_nonblank_block(
        self,
        lines: tuple[_Line, ...],
        *,
        source_format: str | None,
    ) -> list[_Block]:
        blocks = []
        index = 0
        while index < len(lines):
            if _LIST_MARKER.match(lines[index].text):
                end = index + 1
                while end < len(lines) and _LIST_MARKER.match(lines[end].text):
                    end += 1
                blocks.append(_Block(lines[index:end], "list"))
                index = end
                continue

            table_end, table_kind, table_confidence = self._table_run(
                lines,
                index,
                source_format=source_format,
            )
            if table_end > index:
                blocks.append(
                    _Block(
                        lines[index:table_end],
                        "table",
                        confidence=table_confidence,
                        evidence=(table_kind,),
                        recognition=(
                            RecognitionType.EXPLICIT
                            if table_kind == "explicit_pipe_delimiters"
                            else RecognitionType.HEURISTIC
                        ),
                    )
                )
                index = table_end
                continue

            end = index + 1
            while end < len(lines):
                if _LIST_MARKER.match(lines[end].text):
                    break
                next_table_end, _, _ = self._table_run(
                    lines,
                    end,
                    source_format=source_format,
                )
                if next_table_end > end:
                    break
                end += 1

            paragraph_lines = lines[index:end]
            paragraph_text = paragraph_lines[0].text
            if len(paragraph_lines) == 1 and _CAPTION.match(paragraph_text):
                blocks.append(_Block(paragraph_lines, "caption"))
            elif len(paragraph_lines) == 1 and self._is_heading_marker(
                paragraph_text
            ):
                blocks.append(_Block(paragraph_lines, "heading"))
            else:
                blocks.append(_Block(paragraph_lines, "paragraph"))
            index = end

        return blocks

    @staticmethod
    def _table_run(
        lines: tuple[_Line, ...],
        start: int,
        *,
        source_format: str | None,
    ) -> tuple[int, str, float]:
        line = lines[start].text
        if line.count("|") >= 2:
            end = start + 1
            while end < len(lines) and "|" in lines[end].text:
                end += 1
            explicit = line.strip().startswith("|") and line.strip().endswith("|")
            return (
                end,
                "explicit_pipe_delimiters"
                if explicit
                else "pipe_separated_cells",
                0.96 if explicit else 0.72,
            )
        if "\t" in line or (
            source_format is not None
            and source_format.strip().lower() in {
                "docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            }
            and "\x07" in line
        ):
            separator = "\x07" if "\x07" in line and "\t" not in line else "\t"
            end = start + 1
            while end < len(lines) and separator in lines[end].text:
                end += 1
            return end, "tab_separated_cells", 0.78

        aligned_end = start
        column_count = None
        while aligned_end < len(lines):
            parts = re.split(r" {2,}", lines[aligned_end].text.strip())
            if len(parts) < 2:
                break
            if column_count is not None and len(parts) != column_count:
                break
            column_count = len(parts)
            aligned_end += 1
        if aligned_end - start >= 3:
            return aligned_end, "repeated_spatial_alignment", 0.48
        return start, "", 0.0

    @staticmethod
    def _is_heuristic_heading(
        text: str,
        *,
        block_index: int,
        block_count: int,
    ) -> bool:
        candidate = text.strip()
        words = candidate.split()
        if (
            not candidate
            or len(candidate) > 60
            or not 1 <= len(words) <= 7
            or candidate[-1:] in ".!?;:"
            or candidate.isupper()
            or _WARNING_WORDS.search(candidate)
            or _SENSITIVE_VALUE.search(candidate)
            or not any(character.isalpha() for character in candidate)
        ):
            return False
        has_adjacent_content = block_index == 0 and block_count > 1
        title_case_context = (
            0 < block_index < block_count - 1
            and len(words) > 1
            and all(
                not word[0].isalpha()
                or word[0].isupper()
                or word.casefold()
                in {"and", "or", "of", "the", "de", "du", "et"}
                for word in words
            )
        )
        return has_adjacent_content or title_case_context

    @staticmethod
    def _is_heading_marker(text: str) -> bool:
        return bool(
            re.match(r"^\s{0,3}#{1,6}\s+\S", text)
            or _OUTLINE_HEADING.match(text)
            or _INTRODUCED_HEADING.match(text)
        )

    @staticmethod
    def _heading_info(
        text: str,
    ) -> tuple[int, tuple[str, ...], float, RecognitionType]:
        markdown = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$", text)
        if markdown:
            return (
                len(markdown.group(1)),
                ("explicit_markdown_heading_marker",),
                1.0,
                RecognitionType.EXPLICIT,
            )

        outline = _OUTLINE_HEADING.match(text)
        if outline:
            level = outline.group(1).count(".") + 1
            return (
                level,
                ("hierarchical_numeric_outline",),
                0.94,
                RecognitionType.HEURISTIC,
            )

        introduced = _INTRODUCED_HEADING.match(text)
        if introduced:
            keyword = introduced.group(1).casefold()
            level = 1 if keyword in {"chapitre", "chapter", "partie", "part"} else 2
            return (
                level,
                ("section_keyword", "explicit_section_number"),
                0.91,
                RecognitionType.HEURISTIC,
            )

        return (
            1,
            ("isolated_title_like_line",),
            0.58,
            RecognitionType.HEURISTIC,
        )

    def _append_table(
        self,
        elements: list[DocumentElement],
        text: str,
        lines: tuple[_Line, ...],
        *,
        source_format: str | None,
        confidence: float,
        evidence: tuple[str, ...],
        recognition: RecognitionType,
    ) -> None:
        table_start = lines[0].start
        table_end = lines[-1].content_end
        table_id = self._element_id(DocumentElementType.TABLE, table_start, table_end)
        table_children = []
        row_nodes = []

        for row_number, line in enumerate(lines):
            row_start = line.start
            row_end = line.content_end
            row_id = self._element_id(DocumentElementType.ROW, row_start, row_end)
            cell_ranges = self._cell_ranges(
                line,
                source_format=source_format,
            )
            cell_nodes = []
            is_header_separator = bool(
                cell_ranges
                and all(
                    re.fullmatch(r"\s*:?-{3,}:?\s*", text[start:end])
                    for start, end in cell_ranges
                )
            )
            for cell_number, (cell_start, cell_end) in enumerate(cell_ranges):
                cell_id = self._element_id(
                    DocumentElementType.CELL,
                    cell_start,
                    cell_end,
                )
                metadata = (
                    (("table_header", "true"),)
                    if row_number == 0
                    and len(lines) > 1
                    and all(
                        re.fullmatch(r"\s*:?-{3,}:?\s*", text[a:b])
                        for a, b in self._cell_ranges(
                            lines[1],
                            source_format=source_format,
                        )
                    )
                    else ()
                )
                cell_nodes.append(
                    DocumentElement(
                        element_id=cell_id,
                        element_type=DocumentElementType.CELL,
                        content=text[cell_start:cell_end],
                        order=cell_number,
                        start=cell_start,
                        end=cell_end,
                        source_start=cell_start,
                        source_end=cell_end,
                        parent_id=row_id,
                        provenance=Provenance(metadata=metadata),
                        evidence=evidence,
                        recognition=recognition,
                        confidence=confidence,
                        uncertain=recognition == RecognitionType.HEURISTIC,
                    )
                )
            row_nodes.append(
                DocumentElement(
                    element_id=row_id,
                    element_type=DocumentElementType.ROW,
                    content=text[row_start:row_end],
                    order=row_number,
                    start=row_start,
                    end=row_end,
                    source_start=row_start,
                    source_end=row_end,
                    parent_id=table_id,
                    child_ids=tuple(node.element_id for node in cell_nodes),
                    provenance=Provenance(
                        metadata=(("header_separator", "true"),)
                        if is_header_separator
                        else ()
                    ),
                    evidence=evidence,
                    recognition=recognition,
                    confidence=confidence,
                    uncertain=recognition == RecognitionType.HEURISTIC,
                )
            )
            elements.extend(cell_nodes)
            elements.append(row_nodes[-1])
            table_children.append(row_id)

        elements.append(
            DocumentElement(
                element_id=table_id,
                element_type=DocumentElementType.TABLE,
                content="",
                order=0,
                start=table_start,
                end=table_end,
                source_start=table_start,
                source_end=table_end,
                child_ids=tuple(table_children),
                evidence=evidence,
                recognition=recognition,
                confidence=confidence,
                uncertain=recognition == RecognitionType.HEURISTIC,
            )
        )

    @staticmethod
    def _cell_ranges(
        line: _Line,
        *,
        source_format: str | None,
    ) -> tuple[tuple[int, int], ...]:
        text = line.text
        separator = (
            "\x07"
            if "\x07" in text
            and source_format is not None
            and source_format.strip().lower()
            in {
                "docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            }
            else "\t"
        )
        if separator in text:
            ranges = []
            offset = 0
            for cell in text.split(separator):
                ranges.append(
                    (line.start + offset, line.start + offset + len(cell))
                )
                offset += len(cell) + 1
            return tuple(ranges)
        if "|" in text:
            left = 1 if text.startswith("|") else 0
            right = len(text) - 1 if text.endswith("|") else len(text)
            ranges = []
            start = left
            for delimiter in range(left, right):
                if text[delimiter] == "|":
                    ranges.append(
                        (line.start + start, line.start + delimiter)
                    )
                    start = delimiter + 1
            ranges.append((line.start + start, line.start + right))
            return tuple(ranges)

        ranges = []
        start = 0
        for delimiter in re.finditer(r" {2,}", text):
            ranges.append((line.start + start, line.start + delimiter.start()))
            start = delimiter.end()
        ranges.append((line.start + start, line.start + len(text)))
        return tuple(ranges)

    def _append_list(
        self,
        elements: list[DocumentElement],
        text: str,
        lines: tuple[_Line, ...],
    ) -> None:
        list_start = lines[0].start
        list_end = lines[-1].content_end
        list_id = self._element_id(DocumentElementType.LIST, list_start, list_end)
        root_children = []
        item_nodes = []
        nested_lists: dict[tuple[str, int], dict[str, object]] = {}
        nested_children: dict[str, list[str]] = {}
        stack: list[tuple[int, str]] = []

        for item_number, line in enumerate(lines):
            marker = _LIST_MARKER.match(line.text)
            if marker is None:
                continue
            indent = len(marker.group(1).expandtabs(4))
            while stack and stack[-1][0] >= indent:
                stack.pop()

            if stack:
                parent_item_id = stack[-1][1]
                key = (parent_item_id, indent)
                nested = nested_lists.get(key)
                if nested is None:
                    nested_id = (
                        f"list:nested:{parent_item_id}:{indent}"
                    )
                    nested = {
                        "id": nested_id,
                        "start": line.start,
                        "end": line.content_end,
                        "children": [],
                        "parent": parent_item_id,
                    }
                    nested_lists[key] = nested
                    nested_children.setdefault(parent_item_id, []).append(
                        nested_id
                    )
                nested["end"] = line.content_end
                item_parent_id = str(nested["id"])
            else:
                item_parent_id = list_id

            item_id = self._element_id(
                DocumentElementType.LIST_ITEM,
                line.start,
                line.content_end,
            )
            item = DocumentElement(
                element_id=item_id,
                element_type=DocumentElementType.LIST_ITEM,
                content=text[line.start:line.content_end],
                order=item_number,
                start=line.start,
                end=line.content_end,
                source_start=line.start,
                source_end=line.content_end,
                level=len(stack) + 1,
                parent_id=item_parent_id,
                provenance=Provenance(
                    metadata=(("marker", marker.group(0).strip()),)
                ),
                evidence=("explicit_list_marker",),
                recognition=RecognitionType.EXPLICIT,
                confidence=0.98,
            )
            item_nodes.append(item)
            if item_parent_id == list_id:
                root_children.append(item_id)
            else:
                nested = nested_lists[
                    (stack[-1][1], indent)
                ]
                nested["children"].append(item_id)
            stack.append((indent, item_id))

        for nested in nested_lists.values():
            elements.append(
                DocumentElement(
                    element_id=str(nested["id"]),
                    element_type=DocumentElementType.LIST,
                    content="",
                    order=0,
                    start=int(nested["start"]),
                    end=int(nested["end"]),
                    source_start=int(nested["start"]),
                    source_end=int(nested["end"]),
                    parent_id=str(nested["parent"]),
                    child_ids=tuple(nested["children"]),
                    recognition=RecognitionType.EXPLICIT,
                    confidence=0.98,
                )
            )

        elements.append(
            DocumentElement(
                element_id=list_id,
                element_type=DocumentElementType.LIST,
                content="",
                order=0,
                start=list_start,
                end=list_end,
                source_start=list_start,
                source_end=list_end,
                child_ids=tuple(root_children),
                recognition=RecognitionType.EXPLICIT,
                confidence=0.98,
            )
        )
        elements.extend(
            replace(
                item,
                child_ids=tuple(nested_children.get(item.element_id, ())),
            )
            for item in item_nodes
        )

    @staticmethod
    def _append_element(
        elements: list[DocumentElement],
        text: str,
        element_type: DocumentElementType,
        start: int,
        end: int,
        *,
        content: str | None = None,
        level: int | None = None,
        recognition: RecognitionType = RecognitionType.UNKNOWN,
        confidence: float | None = None,
        evidence: tuple[str, ...] = (),
        uncertain: bool = False,
    ) -> None:
        elements.append(
            DocumentElement(
                element_id=DocumentAnalyzer._element_id(
                    element_type,
                    start,
                    end,
                ),
                element_type=element_type,
                content=text[start:end] if content is None else content,
                order=len(elements),
                start=start,
                end=end,
                source_start=start,
                source_end=end,
                level=level,
                evidence=evidence,
                recognition=recognition,
                confidence=confidence,
                uncertain=uncertain,
            )
        )

    @staticmethod
    def _element_id(
        element_type: DocumentElementType,
        start: int,
        end: int,
    ) -> str:
        return f"{element_type.value}:{start}:{end}"

    # Marqueurs de structure DOCX qui ne sont pas des anomalies de contenu.
    _STRUCTURAL_CONTROL_MARKERS = {"\x07", "\x0b"}
    _ZERO_WIDTH_CERTAIN = {"\u200b", "\u2060"}
    _ZERO_WIDTH_SUSPECTED = {"\u200c", "\u200d"}
    _TEXT_BEARING_TYPES = {
        DocumentElementType.PARAGRAPH,
        DocumentElementType.HEADING,
        DocumentElementType.LIST_ITEM,
        DocumentElementType.CAPTION,
        DocumentElementType.CELL,
        DocumentElementType.OTHER,
    }

    @staticmethod
    def _excerpt(
        text: str,
        start: int | None,
        end: int | None,
    ) -> str | None:
        if start is None or end is None:
            return None
        if end > start:
            return text[start:end]
        return text[max(0, start - 20) : min(len(text), end + 20)]

    @staticmethod
    def _locate_fields(
        document: DocumentRepresentation,
        start: int,
        end: int,
    ) -> tuple[DocumentElement | None, int | None, int | None]:
        """Détermine l'élément le plus précis couvrant une plage de texte.

        Les offsets du texte extrait ne sont pas supposés coïncider avec ceux
        de la source : la conversion n'est faite que si le contenu de
        l'élément est aligné un-pour-un sur ses bornes source.
        """

        candidates = sorted(
            (
                element
                for element in document.elements
                if element.start is not None
                and element.end is not None
                and element.element_type
                not in {DocumentElementType.LIST, DocumentElementType.TABLE}
                and element.start <= start
                and end <= element.end
                and element.end - element.start >= end - start
            ),
            key=lambda element: element.end - element.start,
        )
        element = candidates[0] if candidates else None
        source_start = source_end = None
        if (
            element is not None
            and element.source_start is not None
            and element.source_end is not None
            and element.start is not None
            and len(element.content) == element.source_end - element.source_start
        ):
            source_start = element.source_start + (start - element.start)
            source_end = source_start + (end - start)
        elif document.source_length == len(document.text):
            source_start, source_end = start, end
        return element, source_start, source_end

    def _content_diagnostic(
        self,
        document: DocumentRepresentation,
        *,
        code: str,
        severity: str,
        certainty: str,
        category: str,
        start: int,
        end: int,
        evidence: tuple[str, ...],
        recommendation: str,
        excerpt: str | None = None,
    ) -> DocumentDiagnostic:
        element, source_start, source_end = self._locate_fields(
            document,
            start,
            end,
        )
        return DocumentDiagnostic(
            code=code,
            severity=severity,
            element_id=element.element_id if element is not None else None,
            evidence=evidence,
            recommendation=recommendation,
            category=category,
            certainty=certainty,
            start=start,
            end=end,
            source_start=source_start,
            source_end=source_end,
            element_type=element.element_type if element is not None else None,
            excerpt=(
                excerpt
                if excerpt is not None
                else self._excerpt(document.text, start, end)
            ),
        )

    @staticmethod
    def _element_diagnostic(
        element: DocumentElement,
        *,
        code: str,
        severity: str,
        certainty: str,
        category: str,
        evidence: tuple[str, ...],
        recommendation: str,
        excerpt: str | None = None,
    ) -> DocumentDiagnostic:
        return DocumentDiagnostic(
            code=code,
            severity=severity,
            element_id=element.element_id,
            evidence=evidence,
            recommendation=recommendation,
            category=category,
            certainty=certainty,
            start=element.start,
            end=element.end,
            source_start=element.source_start,
            source_end=element.source_end,
            element_type=element.element_type,
            excerpt=("" if excerpt is None else excerpt),
        )

    @staticmethod
    def _range_is_in_table(
        document: DocumentRepresentation,
        start: int,
        end: int,
    ) -> bool:
        return any(
            element.element_type
            in {
                DocumentElementType.TABLE,
                DocumentElementType.ROW,
                DocumentElementType.CELL,
            }
            and element.start is not None
            and element.end is not None
            and element.start < end
            and element.end > start
            for element in document.elements
        )

    def _character_diagnostics(
        self,
        document: DocumentRepresentation,
    ) -> list[DocumentDiagnostic]:
        diagnostics: list[DocumentDiagnostic] = []
        text = document.text
        source_format = (document.source_format or "").strip().lower()
        docx = source_format in {
            "docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        }

        for index, character in enumerate(text):
            start = index
            end = index + 1
            if character == "\ufffd":
                diagnostics.append(
                    self._content_diagnostic(
                        document,
                        code="replacement_character",
                        severity="error",
                        certainty="certain",
                        category="content",
                        start=start,
                        end=end,
                        evidence=(
                            "Le caractère U+FFFD signale une décodification "
                            f"perdue à l'offset {index}.",
                        ),
                        recommendation=(
                            "Reconstituer le caractère depuis la source ou "
                            "écarter le document; ne pas supprimer silencieusement."
                        ),
                    )
                )
            elif (
                unicodedata.category(character) == "Cc"
                and character not in "\n\r\t\f"
            ):
                if docx and character in self._STRUCTURAL_CONTROL_MARKERS:
                    diagnostics.append(
                        self._content_diagnostic(
                            document,
                            code="structural_control_marker",
                            severity="warning",
                            certainty="suspected",
                            category="extraction",
                            start=start,
                            end=end,
                            evidence=(
                                "Marqueur structurel DOCX (cellule ou saut de "
                                f"ligne) conservé à l'offset {index}.",
                            ),
                            recommendation=(
                                "Convertir le marqueur en séparateur tabulation "
                                "ou saut de ligne sans supprimer le contenu."
                            ),
                        )
                    )
                else:
                    diagnostics.append(
                        self._content_diagnostic(
                            document,
                            code="control_character",
                            severity="error",
                            certainty="certain",
                            category="content",
                            start=start,
                            end=end,
                            evidence=(
                                f"Caractère de contrôle U+{ord(character):04X} "
                                f"à l'offset {index}.",
                            ),
                            recommendation=(
                                "Retirer uniquement si la provenance confirme "
                                "qu'il ne porte aucune information documentaire."
                            ),
                        )
                    )
            elif character in self._ZERO_WIDTH_CERTAIN:
                diagnostics.append(
                    self._content_diagnostic(
                        document,
                        code="zero_width_character",
                        severity="warning",
                        certainty="certain",
                        category="content",
                        start=start,
                        end=end,
                        evidence=(
                            f"Caractère invisible U+{ord(character):04X} "
                            f"à l'offset {index}.",
                        ),
                        recommendation=(
                            "Retirer ce caractère de formatage sans contenu "
                            "lors de la normalisation textuelle."
                        ),
                    )
                )
            elif character in self._ZERO_WIDTH_SUSPECTED:
                diagnostics.append(
                    self._content_diagnostic(
                        document,
                        code="zero_width_join_control",
                        severity="warning",
                        certainty="suspected",
                        category="content",
                        start=start,
                        end=end,
                        evidence=(
                            f"Contrôle de jointure U+{ord(character):04X} "
                            f"à l'offset {index}; il peut être significatif.",
                        ),
                        recommendation=(
                            "Ne pas retirer sans vérifier la langue et le "
                            "contexte du document."
                        ),
                    )
                )
            elif character == "\ufeff":
                if index == 0:
                    diagnostics.append(
                        self._content_diagnostic(
                            document,
                            code="leading_bom",
                            severity="warning",
                            certainty="certain",
                            category="encoding",
                            start=start,
                            end=end,
                            evidence=("Signature BOM UTF-8 en tête de document.",),
                            recommendation=(
                                "Retirer la signature d'encodage sans toucher au "
                                "contenu documentaire."
                            ),
                        )
                    )
                else:
                    diagnostics.append(
                        self._content_diagnostic(
                            document,
                            code="interior_bom",
                            severity="warning",
                            certainty="suspected",
                            category="encoding",
                            start=start,
                            end=end,
                            evidence=(
                                f"BOM U+FEFF intérieur à l'offset {index}.",
                            ),
                            recommendation=(
                                "Vérifier s'il s'agit d'un artefact d'extraction "
                                "avant tout retrait."
                            ),
                        )
                    )
            elif character == "\u00ad":
                confirmed = (
                    index > 0
                    and index + 1 < len(text)
                    and text[index - 1].isalpha()
                    and text[index + 1].isalpha()
                )
                diagnostics.append(
                    self._content_diagnostic(
                        document,
                        code="soft_hyphen_character",
                        severity="warning",
                        certainty="certain" if confirmed else "suspected",
                        category="content",
                        start=start,
                        end=end,
                        evidence=(
                            "Trait conditionnel entouré de lettres."
                            if confirmed
                            else (
                                "Trait conditionnel sans contexte alphabétique "
                                "confirmant un artefact."
                            ),
                        ),
                        recommendation=(
                            "Retirer le trait conditionnel uniquement lorsqu'il "
                            "coupe un mot entre deux lettres."
                        ),
                    )
                )
            elif character in {"\r"}:
                ending_end = (
                    index + 2 if text[index : index + 2] == "\r\n" else index + 1
                )
                diagnostics.append(
                    self._content_diagnostic(
                        document,
                        code="nonstandard_line_ending",
                        severity="warning",
                        certainty="certain",
                        category="text_normalization",
                        start=start,
                        end=ending_end,
                        evidence=(
                            "Fin de ligne CR/CRLF à l'offset "
                            f"{index}; le document utilise un mélange de "
                            "conventions.",
                        ),
                        recommendation=(
                            "Normaliser les fins de ligne en LF sans modifier "
                            "le contenu des lignes."
                        ),
                        excerpt="\\r"
                        if ending_end == index + 1
                        else "\\r\\n",
                    )
                )
            elif (
                unicodedata.category(character) == "Zs"
                and character != " "
                and character not in {"\u00a0", "\u2007", "\u202f"}
            ):
                diagnostics.append(
                    self._content_diagnostic(
                        document,
                        code="unicode_space_separator",
                        severity="warning",
                        certainty="certain",
                        category="text_normalization",
                        start=start,
                        end=end,
                        evidence=(
                            f"Séparateur Unicode U+{ord(character):04X} "
                            f"à l'offset {index}.",
                        ),
                        recommendation=(
                            "Harmoniser ce séparateur en espace ASCII lors de "
                            "la normalisation."
                        ),
                    )
                )
        return diagnostics

    def _line_diagnostics(
        self,
        document: DocumentRepresentation,
    ) -> list[DocumentDiagnostic]:
        diagnostics: list[DocumentDiagnostic] = []
        text = document.text
        offset = 0
        for line in text.splitlines(keepends=True):
            body = line.rstrip("\r\n\f")
            trailing = len(body) - len(body.rstrip(" "))
            body_start = offset
            body_end = offset + len(body)
            if trailing and not self._range_is_in_table(
                document,
                body_start,
                body_end,
            ):
                if trailing == 1:
                    diagnostics.append(
                        self._content_diagnostic(
                            document,
                            code="trailing_whitespace",
                            severity="warning",
                            certainty="certain",
                            category="text_normalization",
                            start=body_end - 1,
                            end=body_end,
                            evidence=("Un espace ASCII final unique.",),
                            recommendation=(
                                "Retirer cet espace final sans toucher aux "
                                "espaces structurels des tableaux."
                            ),
                            excerpt=" ",
                        )
                    )
                else:
                    diagnostics.append(
                        self._content_diagnostic(
                            document,
                            code="excessive_trailing_whitespace",
                            severity="warning",
                            certainty="suspected",
                            category="text_normalization",
                            start=body_end - trailing,
                            end=body_end,
                            evidence=(
                                f"{trailing} espaces ASCII finaux; un de ces "
                                "espaces peut être structurel.",
                            ),
                            recommendation=(
                                "Ne pas retirer automatiquement : distinguer "
                                "l'espacement Markdown de l'espace parasite."
                            ),
                        )
                    )
            offset += len(line)
        return diagnostics

    def _repetition_diagnostics(
        self,
        document: DocumentRepresentation,
    ) -> list[DocumentDiagnostic]:
        diagnostics: list[DocumentDiagnostic] = []
        occurrences: dict[str, list[tuple[int, int, str]]] = {}
        offset = 0
        for line in document.text.splitlines(keepends=True):
            content = line.rstrip("\r\n\f")
            key = " ".join(content.split()).casefold()
            if key:
                occurrences.setdefault(key, []).append(
                    (offset, offset + len(content), content)
                )
            offset += len(line)

        for key, spans in occurrences.items():
            if len(spans) < 2:
                continue
            for start, end, content in spans:
                element, _, _ = self._locate_fields(document, start, end)
                certain = bool(
                    element is not None
                    and element.provenance.provider is not None
                    and element.recognition == RecognitionType.EXPLICIT
                    and element.provenance.value("artifact_role")
                    in {"header", "footer"}
                    and isinstance(
                        element.provenance.value("page_number"), int
                    )
                )
                diagnostics.append(
                    self._content_diagnostic(
                        document,
                        code="repeated_line",
                        severity="warning",
                        certainty="certain" if certain else "suspected",
                        category="structure",
                        start=start,
                        end=end,
                        evidence=(
                            f"Ligne répétée {len(spans)} fois : {content!r}.",
                            (
                                "Provenance explicite d'en-tête/pied sur "
                                "plusieurs pages."
                                if certain
                                else (
                                    "La répétition seule ne prouve pas un "
                                    "artefact de mise en page."
                                )
                            ),
                        ),
                        recommendation=(
                            "Comparer les occurrences et leur provenance avant "
                            "toute suppression; conserver le contenu du corps."
                        ),
                        excerpt=content,
                    )
                )

        paragraph_groups: dict[str, list[DocumentElement]] = {}
        for element in document.elements:
            if element.element_type != DocumentElementType.PARAGRAPH:
                continue
            content = element.content
            if "\n" not in content or len(content.strip()) < 60:
                continue
            key = " ".join(content.split()).casefold()
            paragraph_groups.setdefault(key, []).append(element)
        for elements in paragraph_groups.values():
            if len(elements) < 2:
                continue
            for element in elements:
                diagnostics.append(
                    self._element_diagnostic(
                        element,
                        code="repeated_paragraph",
                        severity="warning",
                        certainty="suspected",
                        category="structure",
                        evidence=(
                            f"Paragraphe répété {len(elements)} fois.",
                        ),
                        recommendation=(
                            "Vérifier la répétition; ne pas supprimer sans "
                            "preuve qu'elle est un artefact."
                        ),
                        excerpt=element.content,
                    )
                )
        return diagnostics

    def _structure_diagnostics(
        self,
        document: DocumentRepresentation,
    ) -> list[DocumentDiagnostic]:
        diagnostics: list[DocumentDiagnostic] = []
        headings = sorted(
            (
                element
                for element in document.elements
                if element.element_type == DocumentElementType.HEADING
            ),
            key=lambda element: (
                element.start if element.start is not None else -1,
                element.order,
            ),
        )
        previous_level = None
        for element in headings:
            level = element.level or 1
            if previous_level is not None and level > previous_level + 1:
                diagnostics.append(
                    self._element_diagnostic(
                        element,
                        code="heading_level_jump",
                        severity="warning",
                        certainty="suspected",
                        category="structure",
                        evidence=(
                            f"Niveau {level} après un niveau {previous_level}.",
                            f"Titre : {element.content!r}.",
                        ),
                        recommendation=(
                            "Vérifier la hiérarchie sans réécrire les niveaux "
                            "automatiquement."
                        ),
                    )
                )
            previous_level = level

        element_by_id = {
            element.element_id: element
            for element in document.elements
        }
        for element in document.elements:
            if (
                element.element_type in self._TEXT_BEARING_TYPES
                and element.content.strip()
                and (element.start is None or element.end is None)
            ):
                diagnostics.append(
                    self._element_diagnostic(
                        element,
                        code="missing_text_bounds",
                        severity="warning",
                        certainty="suspected",
                        category="offsets",
                        evidence=(
                            "Élément porteur de texte sans bornes dans le "
                            "texte extrait.",
                        ),
                        recommendation=(
                            "Vérifier la provenance des offsets de cet élément."
                        ),
                    )
                )
            if (
                element.source_start is not None
                and element.source_end is not None
                and element.source_start == element.source_end
                and element.content.strip()
            ):
                diagnostics.append(
                    self._element_diagnostic(
                        element,
                        code="collapsed_source_span",
                        severity="warning",
                        certainty="suspected",
                        category="provenance",
                        evidence=(
                            "Le contenu est non vide mais la plage source est "
                            "réduite à un point.",
                        ),
                        recommendation=(
                            "Vérifier la provenance; ne pas réutiliser ces "
                            "offsets comme des bornes fiables."
                        ),
                    )
                )

        for table in (
            element
            for element in document.elements
            if element.element_type == DocumentElementType.TABLE
        ):
            rows = [
                element_by_id[child_id]
                for child_id in table.child_ids
                if child_id in element_by_id
                and element_by_id[child_id].element_type
                == DocumentElementType.ROW
            ]
            if not rows:
                diagnostics.append(
                    self._element_diagnostic(
                        table,
                        code="table_without_rows",
                        severity="error",
                        certainty="certain",
                        category="table",
                        evidence=("Table reconnue sans aucune ligne.",),
                        recommendation=(
                            "Vérifier l'extraction de la table ou la déclarer "
                            "comme contenu non interprété."
                        ),
                    )
                )
                continue
            widths = [len(row.child_ids) for row in rows]
            if len(set(widths)) > 1:
                common_width = Counter(widths).most_common(1)[0][0]
                for row, width in zip(rows, widths):
                    if width == common_width:
                        continue
                    diagnostics.append(
                        self._element_diagnostic(
                            row,
                            code="table_row_width_mismatch",
                            severity="warning",
                            certainty="suspected",
                            category="table",
                            evidence=(
                                f"La ligne contient {width} cellule(s) alors "
                                f"que la largeur dominante est {common_width}.",
                                f"Contenu : {row.content!r}.",
                            ),
                            recommendation=(
                                "Vérifier les séparateurs et les cellules "
                                "vides sans reconstruire la table automatiquement."
                            ),
                        )
                    )

        text = document.text
        stripped = text.rstrip()
        if (
            len(stripped) >= 80
            and stripped[-1:].isalnum()
        ):
            end = len(stripped)
            diagnostics.append(
                self._content_diagnostic(
                    document,
                    code="suspicious_truncation",
                    severity="warning",
                    certainty="suspected",
                    category="content",
                    start=max(0, end - 40),
                    end=end,
                    evidence=(
                        "Le document se termine au milieu d'un mot ou d'une "
                        "phrase, sans ponctuation terminale.",
                    ),
                    recommendation=(
                        "Vérifier la fin de l'extraction; ne rien supprimer "
                        "et signaler la troncature potentielle."
                    ),
                )
            )
        return diagnostics

    def _content_diagnostics(
        self,
        document: DocumentRepresentation,
    ) -> tuple[DocumentDiagnostic, ...]:
        diagnostics = [
            *self._character_diagnostics(document),
            *self._line_diagnostics(document),
            *self._repetition_diagnostics(document),
            *self._structure_diagnostics(document),
        ]
        return tuple(
            sorted(
                diagnostics,
                key=lambda diagnostic: (
                    diagnostic.start if diagnostic.start is not None else -1,
                    diagnostic.code,
                    diagnostic.element_id or "",
                ),
            )
        )

    @staticmethod
    def _validate_representation(
        document: DocumentRepresentation,
    ) -> tuple[DocumentDiagnostic, ...]:
        diagnostics: list[DocumentDiagnostic] = []
        element_by_id = {
            element.element_id: element
            for element in document.elements
        }

        # 1. Cohérence des relations parent-enfant.
        reported_relations: set[tuple[str, str]] = set()

        for element in document.elements:
            for child_id in element.child_ids:
                child = element_by_id[child_id]

                if child.parent_id != element.element_id:
                    relation = (element.element_id, child_id)

                    if relation not in reported_relations:
                        diagnostics.append(
                            DocumentDiagnostic(
                                code="parent_child_mismatch",
                                severity="error",
                                element_id=child_id,
                                evidence=(
                                    f"L'élément {element.element_id!r} "
                                    f"déclare {child_id!r} comme enfant.",
                                    f"Le parent déclaré par l'enfant est "
                                    f"{child.parent_id!r}.",
                                ),
                                category="structure",
                                start=child.start,
                                end=child.end,
                                source_start=child.source_start,
                                source_end=child.source_end,
                                element_type=child.element_type,
                                excerpt=child.content,
                                recommendation=(
                                    "Vérifier les deux déclarations de "
                                    "la relation parent-enfant à la source."
                                ),
                            )
                        )
                        reported_relations.add(relation)

            if element.parent_id is not None:
                parent = element_by_id[element.parent_id]

                if element.element_id not in parent.child_ids:
                    relation = (parent.element_id, element.element_id)

                    if relation not in reported_relations:
                        diagnostics.append(
                            DocumentDiagnostic(
                                code="parent_child_mismatch",
                                severity="error",
                                element_id=element.element_id,
                                evidence=(
                                    f"L'élément déclare "
                                    f"{parent.element_id!r} comme parent.",
                                    f"Le parent ne référence pas "
                                    f"{element.element_id!r} dans child_ids.",
                                ),
                                category="structure",
                                start=element.start,
                                end=element.end,
                                source_start=element.source_start,
                                source_end=element.source_end,
                                element_type=element.element_type,
                                excerpt=element.content,
                                recommendation=(
                                    "Vérifier les deux déclarations de "
                                    "la relation parent-enfant à la source."
                                ),
                            )
                        )
                        reported_relations.add(relation)

        # 2. Détection des cycles hiérarchiques.
        visited: set[str] = set()
        active: set[str] = set()
        reported_cycles: set[tuple[str, ...]] = set()

        def visit(element_id: str, path: tuple[str, ...]) -> None:
            if element_id in active:
                cycle_start = path.index(element_id)
                cycle = path[cycle_start:]
                canonical_cycle = tuple(sorted(cycle))

                if canonical_cycle not in reported_cycles:
                    diagnostics.append(
                        DocumentDiagnostic(
                            code="hierarchy_cycle",
                            severity="error",
                            element_id=element_id,
                            evidence=(
                                "Cycle hiérarchique détecté : "
                                + " -> ".join((*cycle, element_id)),
                            ),
                            category="structure",
                            start=element_by_id[element_id].start,
                            end=element_by_id[element_id].end,
                            source_start=element_by_id[element_id].source_start,
                            source_end=element_by_id[element_id].source_end,
                            element_type=element_by_id[element_id].element_type,
                            excerpt=element_by_id[element_id].content,
                            recommendation=(
                                "Examiner les relations child_ids et "
                                "parent_id des éléments impliqués. "
                                "Ne pas modifier automatiquement la hiérarchie."
                            ),
                        )
                    )
                    reported_cycles.add(canonical_cycle)
                return

            if element_id in visited:
                return

            active.add(element_id)
            current = element_by_id[element_id]

            for child_id in current.child_ids:
                visit(child_id, (*path, element_id))

            active.remove(element_id)
            visited.add(element_id)

        for element in document.elements:
            visit(element.element_id, ())

        # 3. Ordres dupliqués.
        order_counts = Counter(
            element.order for element in document.elements
        )

        for element in document.elements:
            if order_counts[element.order] > 1:
                diagnostics.append(
                    DocumentDiagnostic(
                        code="duplicate_element_order",
                        severity="warning",
                        element_id=element.element_id,
                        evidence=(
                            f"L'ordre {element.order} est utilisé par "
                            f"{order_counts[element.order]} éléments.",
                        ),
                        category="structure",
                        start=element.start,
                        end=element.end,
                        source_start=element.source_start,
                        source_end=element.source_end,
                        element_type=element.element_type,
                        excerpt=element.content,
                        recommendation=(
                            "Vérifier l'ordre documentaire des éléments "
                            "sans réorganiser automatiquement la représentation."
                        ),
                    )
                )

        # 4. Correspondance entre contenu et offsets.
        for element in document.elements:
            if (
                element.start is not None
                and element.end is not None
                and element.element_type not in {
                    DocumentElementType.LIST,
                    DocumentElementType.TABLE,
                }
            ):
                extracted_text = document.text[
                    element.start:element.end
                ]

                if element.content != extracted_text:
                    diagnostics.append(
                        DocumentDiagnostic(
                            code="element_content_offset_mismatch",
                            severity="error",
                            element_id=element.element_id,
                            evidence=(
                                f"Contenu déclaré : {element.content!r}.",
                                f"Texte aux offsets : {extracted_text!r}.",
                                f"Offsets : {element.start}:{element.end}.",
                            ),
                            category="offsets",
                            start=element.start,
                            end=element.end,
                            source_start=element.source_start,
                            source_end=element.source_end,
                            element_type=element.element_type,
                            excerpt=element.content,
                            recommendation=(
                                "Vérifier la correspondance entre le contenu "
                                "de l'élément et ses offsets dans le texte source."
                            ),
                        )
                    )

        # 5. Bornes des offsets dans le document source.
        if document.source_length is not None:
            for element in document.elements:
                if (
                    element.source_end is not None
                    and element.source_end > document.source_length
                ):
                    diagnostics.append(
                        DocumentDiagnostic(
                            code="source_offset_out_of_bounds",
                            severity="warning",
                            element_id=element.element_id,
                            evidence=(
                                f"source_end={element.source_end}.",
                                f"source_length={document.source_length}.",
                            ),
                            category="offsets",
                            start=element.start,
                            end=element.end,
                            source_start=element.source_start,
                            source_end=element.source_end,
                            element_type=element.element_type,
                            excerpt=element.content,
                            recommendation=(
                                "Vérifier les offsets de provenance et "
                                "la longueur déclarée du document source."
                            ),
                        )
                    )

        # 6. Références de ressources non déclarées.
        declared_resource_ids = {
            resource.identifier
            for resource in document.resources
        }

        for element in document.elements:
            if element.resource is not None:
                resource_id = element.resource.identifier

                if resource_id not in declared_resource_ids:
                    diagnostics.append(
                        DocumentDiagnostic(
                            code="undeclared_resource_reference",
                            severity="error",
                            element_id=element.element_id,
                            evidence=(
                                f"La ressource {resource_id!r} est référencée "
                                "par l'élément mais absente de "
                                "DocumentRepresentation.resources.",
                            ),
                            category="provenance",
                            start=element.start,
                            end=element.end,
                            source_start=element.source_start,
                            source_end=element.source_end,
                            element_type=element.element_type,
                            excerpt=element.content,
                            recommendation=(
                                "Vérifier la déclaration de la ressource "
                                "et son rattachement au document."
                            ),
                        )
                    )

        return tuple(diagnostics)


def extract_sensitive_tokens(content: str) -> Counter[str]:
    tokens = Counter(
        " ".join(match.group().split())
        for match in _SENSITIVE_VALUE.finditer(content)
    )
    tokens.update(_IDENTIFIER.findall(content))
    return tokens
