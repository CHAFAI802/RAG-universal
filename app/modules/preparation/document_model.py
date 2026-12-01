import hashlib
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import Enum


class DocumentElementType(str, Enum):
    DOCUMENT = "document"
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST = "list"
    LIST_ITEM = "list_item"
    TABLE = "table"
    ROW = "row"
    CELL = "cell"
    CAPTION = "caption"
    PAGE_BREAK = "page_break"
    IMAGE = "image"
    SECTION = "section"
    OTHER = "other"


class RecognitionType(str, Enum):
    EXPLICIT = "explicit"
    HEURISTIC = "heuristic"
    UNKNOWN = "unknown"


class ArtifactClassification(str, Enum):
    CONFIRMED_ARTIFACT = "confirmed_artifact"
    SUSPECTED_ARTIFACT = "suspected_artifact"
    NORMAL_CONTENT = "normal_content"


class Fidelity(str, Enum):
    FAITHFUL = "faithful"
    PARTIAL = "partial"
    UNINTERPRETED = "uninterpreted"
    EXCLUDED = "excluded"
    IMPOSSIBLE = "impossible"


PrimitiveMetadata = str | int | float | bool | None


@dataclass(frozen=True)
class Provenance:
    provider: str | None = None
    extractor: str | None = None
    metadata: tuple[tuple[str, PrimitiveMetadata], ...] = ()

    def value(self, key: str) -> PrimitiveMetadata:
        return next(
            (value for item_key, value in self.metadata if item_key == key),
            None,
        )


@dataclass(frozen=True)
class ResourceReference:
    identifier: str
    mime_type: str | None = None
    format: str | None = None
    sha256: str | None = None
    size_bytes: int | None = None
    source: str | None = None

    def __post_init__(self) -> None:
        if not self.identifier:
            raise ValueError("L'identifiant d'une ressource est requis.")


@dataclass(frozen=True)
class DocumentElement:
    element_id: str
    element_type: DocumentElementType
    content: str
    order: int
    start: int | None = None
    end: int | None = None
    source_start: int | None = None
    source_end: int | None = None
    level: int | None = None
    parent_id: str | None = None
    child_ids: tuple[str, ...] = ()
    provenance: Provenance = Provenance()
    evidence: tuple[str, ...] = ()
    recognition: RecognitionType = RecognitionType.UNKNOWN
    confidence: float | None = None
    uncertain: bool = False
    resource: ResourceReference | None = None
    fidelity: Fidelity | None = None

    def __post_init__(self) -> None:
        if not self.element_id:
            raise ValueError("L'identifiant d'un élément documentaire est requis.")
        if self.resource is not None and not isinstance(self.resource, ResourceReference):
            raise ValueError("La ressource d'un élément doit être une ResourceReference.")
        if (self.start is None) != (self.end is None):
            raise ValueError("Les bornes de texte doivent être fournies ensemble.")
        if self.start is not None and (
            self.start < 0 or self.end is None or self.end < self.start
        ):
            raise ValueError("Les bornes de texte sont invalides.")
        if (self.source_start is None) != (self.source_end is None):
            raise ValueError("Les bornes source doivent être fournies ensemble.")
        if self.source_start is not None and (
            self.source_start < 0
            or self.source_end is None
            or self.source_end < self.source_start
        ):
            raise ValueError("Les bornes source sont invalides.")
        if self.level is not None and self.level < 1:
            raise ValueError("Le niveau hiérarchique doit être positif.")
        if self.confidence is not None and not 0.0 <= self.confidence <= 1.0:
            raise ValueError("La confiance doit être comprise entre 0 et 1.")
        if self.recognition == RecognitionType.HEURISTIC and (
            self.confidence is None or not self.evidence
        ):
            raise ValueError(
                "Une reconnaissance heuristique doit conserver ses indices "
                "et son niveau de confiance."
            )


@dataclass(frozen=True)
class DocumentRepresentation:
    text: str
    # Identité logique du document, distincte de la provenance et des
    # métadonnées techniques de traitement. Elle reste inchangée lorsque
    # seul le contenu préparé évolue.
    document_id: str | None = None
    elements: tuple[DocumentElement, ...] = ()
    provenance: Provenance = Provenance()
    source_format: str | None = None
    source_length: int | None = None
    resources: tuple[ResourceReference, ...] = ()

    @property
    def element_type(self) -> DocumentElementType:
        return DocumentElementType.DOCUMENT

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise TypeError("Le document doit contenir du texte.")
        if self.document_id is not None and not self.document_id.strip():
            raise ValueError("L'identité documentaire ne peut pas être vide.")
        if self.source_length is not None and self.source_length < 0:
            raise ValueError("La longueur source ne peut pas être négative.")
        ids = [element.element_id for element in self.elements]
        if len(ids) != len(set(ids)):
            raise ValueError("Les identifiants d'éléments doivent être uniques.")
        known_ids = set(ids)
        for element in self.elements:
            if element.parent_id is not None and element.parent_id not in known_ids:
                raise ValueError(
                    f"Parent inconnu pour l'élément {element.element_id!r}."
                )
            if any(child_id not in known_ids for child_id in element.child_ids):
                raise ValueError(
                    f"Enfant inconnu pour l'élément {element.element_id!r}."
                )
            if element.start is not None and element.end is not None:
                if element.end > len(self.text):
                    raise ValueError(
                        f"Les bornes de l'élément {element.element_id!r} "
                        "dépassent le texte."
                    )
        resource_ids = [resource.identifier for resource in self.resources]
        if len(resource_ids) != len(set(resource_ids)):
            raise ValueError("Les identifiants de ressources doivent être uniques.")

    def with_text(
        self,
        text: str,
        *,
        elements: tuple[DocumentElement, ...] | None = None,
    ) -> "DocumentRepresentation":
        return DocumentRepresentation(
            text=text,
            document_id=self.document_id,
            elements=self.elements if elements is None else elements,
            provenance=self.provenance,
            source_format=self.source_format,
            source_length=(
                self.source_length
                if self.source_length is not None
                else len(self.text)
            ),
            resources=self.resources,
        )


@dataclass(frozen=True)
class ArtifactFinding:
    classification: ArtifactClassification
    rule_id: str
    reason: str
    format: str
    confidence: float
    content: str
    start: int | None = None
    end: int | None = None
    source_start: int | None = None
    source_end: int | None = None
    element_id: str | None = None


@dataclass(frozen=True)
class TextEdit:
    start: int
    end: int
    before: str
    after: str
    reason: str
    classification: ArtifactClassification | None = None
    confidence: float = 1.0
    element_id: str | None = None
    element_type: DocumentElementType | None = None
    source_start: int | None = None
    source_end: int | None = None


@dataclass(frozen=True)
class TransformationRecord:
    stage: str
    rule_id: str
    format: str
    version: str
    input_characters: int
    output_characters: int
    input_digest: str
    output_digest: str
    edits: tuple[TextEdit, ...]

    @property
    def changed(self) -> bool:
        return bool(self.edits)

    @property
    def characters_removed(self) -> int:
        return sum(len(edit.before) for edit in self.edits)

    @property
    def characters_added(self) -> int:
        return sum(len(edit.after) for edit in self.edits)

    @property
    def elements_affected(self) -> int:
        return len(
            {
                edit.element_id
                for edit in self.edits
                if edit.element_id is not None
            }
        )


def create_transformation_record(
    *,
    before: str,
    after: str,
    stage: str,
    rule_id: str,
    document_format: str,
    version: str,
    reason: str,
    classification: ArtifactClassification | None = None,
    confidence: float = 1.0,
) -> TransformationRecord | None:
    if before == after:
        return None

    matcher = SequenceMatcher(a=before, b=after)
    edits = tuple(
        TextEdit(
            start=start,
            end=end,
            before=before[start:end],
            after=after[target_start:target_end],
            reason=reason,
            classification=classification,
            confidence=confidence,
        )
        for tag, start, end, target_start, target_end in matcher.get_opcodes()
        if tag != "equal"
    )
    return TransformationRecord(
        stage=stage,
        rule_id=rule_id,
        format=document_format,
        version=version,
        input_characters=len(before),
        output_characters=len(after),
        input_digest=hashlib.sha256(before.encode("utf-8")).hexdigest(),
        output_digest=hashlib.sha256(after.encode("utf-8")).hexdigest(),
        edits=edits,
    )


def replay_transformation(
    text: str,
    transformation: TransformationRecord,
) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if len(text) != transformation.input_characters:
        raise ValueError("La longueur source de la transformation est incohérente.")
    if digest != transformation.input_digest:
        raise ValueError("L'empreinte source de la transformation est incohérente.")

    edits = sorted(transformation.edits, key=lambda edit: (edit.start, edit.end))
    previous_end = -1
    for edit in edits:
        if (
            edit.start < 0
            or edit.end < edit.start
            or edit.end > len(text)
            or edit.start < previous_end
        ):
            raise ValueError("Les positions des modifications se chevauchent.")
        if text[edit.start : edit.end] != edit.before:
            raise ValueError("Le contenu source d'une modification ne correspond pas.")
        previous_end = edit.end

    result = text
    for edit in reversed(edits):
        result = result[: edit.start] + edit.after + result[edit.end :]

    output_digest = hashlib.sha256(result.encode("utf-8")).hexdigest()
    if (
        len(result) != transformation.output_characters
        or output_digest != transformation.output_digest
    ):
        raise ValueError("La relecture ne produit pas la sortie enregistrée.")
    return result


def annotate_transformation(
    document: DocumentRepresentation,
    transformation: TransformationRecord,
) -> TransformationRecord:
    annotated_edits = []
    for edit in transformation.edits:
        candidates = sorted(
            (
                item
                for item in document.elements
                if item.start is not None
                and item.end is not None
                and item.start <= edit.start
                and edit.end <= item.end
            ),
            key=lambda item: (item.end - item.start)
            if item.start is not None and item.end is not None
            else 0,
        )
        element = candidates[0] if candidates else None
        source_start = source_end = None
        element_id = None
        if element is not None:
            element_id = element.element_id
            if (
                element.source_start is not None
                and element.source_end is not None
                and len(element.content)
                == element.source_end - element.source_start
            ):
                relative_start = edit.start - element.start
                source_start = element.source_start + relative_start
                source_end = source_start + len(edit.before)
        annotated_edits.append(
            TextEdit(
                start=edit.start,
                end=edit.end,
                before=edit.before,
                after=edit.after,
                reason=edit.reason,
                classification=edit.classification,
                confidence=edit.confidence,
                element_id=element_id,
                element_type=(
                    element.element_type if element is not None else None
                ),
                source_start=source_start,
                source_end=source_end,
            )
        )
    return TransformationRecord(
        stage=transformation.stage,
        rule_id=transformation.rule_id,
        format=transformation.format,
        version=transformation.version,
        input_characters=transformation.input_characters,
        output_characters=transformation.output_characters,
        input_digest=transformation.input_digest,
        output_digest=transformation.output_digest,
        edits=tuple(annotated_edits),
    )


def source_span_for_range(
    document: DocumentRepresentation,
    start: int,
    end: int,
) -> tuple[int | None, int | None, str | None]:
    candidates = sorted(
        (
            item
            for item in document.elements
            if item.start is not None
            and item.end is not None
            and item.start <= start
            and end <= item.end
        ),
        key=lambda item: (item.end - item.start)
        if item.start is not None and item.end is not None
        else 0,
    )
    element = candidates[0] if candidates else None
    if element is None:
        if (
            document.source_length == len(document.text)
            and 0 <= start <= end <= document.source_length
        ):
            return start, end, None
        return None, None, None
    if (
        element.source_start is None
        or element.source_end is None
        or element.start is None
        or len(element.content) != element.source_end - element.source_start
    ):
        return None, None, element.element_id
    source_start = element.source_start + (start - element.start)
    return source_start, source_start + (end - start), element.element_id


def map_position(position: int, edits: tuple[TextEdit, ...], *, right: bool) -> int:
    shift = 0
    for edit in edits:
        delta = len(edit.after) - len(edit.before)
        if edit.end < position or (
            edit.end == position and edit.start < edit.end
        ):
            shift += delta
            continue
        if edit.start > position:
            break
        if edit.start == position:
            if right and edit.start == edit.end:
                shift += delta
            break
        if edit.start < position < edit.end:
            return edit.start + shift + (len(edit.after) if right else 0)
    return position + shift


def update_document_after_transformation(
    document: DocumentRepresentation,
    transformation: TransformationRecord,
    new_text: str,
) -> DocumentRepresentation:
    updated_elements = []
    for element in document.elements:
        if element.start is None or element.end is None:
            updated_elements.append(element)
            continue
        start = map_position(element.start, transformation.edits, right=False)
        end = map_position(element.end, transformation.edits, right=True)
        content = (
            ""
            if element.element_type
            in {DocumentElementType.LIST, DocumentElementType.TABLE}
            else new_text[start:end]
        )
        updated_elements.append(
            DocumentElement(
                element_id=element.element_id,
                element_type=element.element_type,
                content=content,
                order=element.order,
                start=start,
                end=end,
                source_start=element.source_start,
                source_end=element.source_end,
                level=element.level,
                parent_id=element.parent_id,
                child_ids=element.child_ids,
                provenance=element.provenance,
                evidence=element.evidence,
                recognition=element.recognition,
                confidence=element.confidence,
                uncertain=element.uncertain,
                resource=element.resource,
                fidelity=element.fidelity,
            )
        )
    return document.with_text(new_text, elements=tuple(updated_elements))
