"""Tests du validateur final et de son rapport (contrat 10.7, 11.12, 11.13)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.modules.chunking.components.fingerprint_builder import (
    REPRESENTATION_FINGERPRINT_VERSION,
    FingerprintBuilder,
)
from app.modules.chunking.models.chunk import (
    Chunk,
    ChunkContentSpan,
    ChunkElementReference,
    ContentSpanOrigin,
)
from app.modules.chunking.models.chunk_set import (
    ChunkSetCandidate,
    CoveragePolicy,
)
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
)
from app.modules.chunking.strategies.structure_aware.strategy import (
    StructureAwareStrategy,
)
from app.modules.chunking.validation.chunk_set_validator import (
    REQUIRED_CHECKS,
    ChunkSetValidator,
    failure_diagnostics,
)
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Fidelity,
    Provenance,
    RecognitionType,
    ResourceReference,
)


TEXT = "AAA\n\nBBB"


def document() -> DocumentRepresentation:
    return DocumentRepresentation(
        text=TEXT,
        source_format="txt",
        elements=(
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content="AAA",
                order=0,
                start=0,
                end=3,
            ),
            DocumentElement(
                element_id="p2",
                element_type=DocumentElementType.PARAGRAPH,
                content="BBB",
                order=1,
                start=5,
                end=8,
            ),
        ),
    )


def valid_candidate(
    document_: DocumentRepresentation | None = None,
    *,
    max_characters: int = 3,
) -> ChunkSetCandidate:
    document_ = document() if document_ is None else document_
    configuration = ChunkingConfiguration(max_characters=max_characters)
    segmentation = StructureAwareStrategy().segment(document_, configuration)
    chunk_set_id = uuid4()
    chunks = tuple(
        Chunk(
            chunk_id=uuid4(),
            chunk_set_id=chunk_set_id,
            ordinal=ordinal,
            content=candidate.content,
            start=candidate.start,
            end=candidate.end,
            character_count=candidate.character_count,
            content_spans=candidate.content_spans,
            represented_elements=candidate.represented_elements,
            context_elements=candidate.context_elements,
        )
        for ordinal, candidate in enumerate(segmentation.candidates)
    )
    fingerprints = FingerprintBuilder()
    return ChunkSetCandidate(
        chunk_set_id=chunk_set_id,
        document_id=document_.document_id,
        schema_version="1.0.0",
        input_sha256=fingerprints.text_sha256(document_),
        input_representation_sha256=fingerprints.representation_sha256(document_),
        representation_fingerprint_version=REPRESENTATION_FINGERPRINT_VERSION,
        input_character_count=len(document_.text),
        source_format=document_.source_format,
        document_provenance=document_.provenance,
        resources=document_.resources,
        strategy="structure_aware",
        strategy_version="1.0.0",
        configuration=configuration,
        coverage_policy=CoveragePolicy.DISJOINT,
        chunks=chunks,
        diagnostics=segmentation.diagnostics,
        created_at=datetime.now(timezone.utc),
    )


def validate(candidate: ChunkSetCandidate, document_: DocumentRepresentation | None = None):
    return ChunkSetValidator().validate(document() if document_ is None else document_, candidate)


class TestValidCandidate:
    def test_valid_report(self):
        candidate = valid_candidate()
        report = validate(candidate)
        assert report.valid is True
        assert report.failed_checks == ()
        assert report.passed_checks == REQUIRED_CHECKS
        assert report.checked_chunk_count == len(candidate.chunks)
        assert report.checked_character_count == len(TEXT)
        # Le fixture ne fournit pas d'offsets source : diagnostic toléré.
        assert report.diagnostic_codes == ("SOURCE_OFFSETS_UNAVAILABLE",)

    def test_document_order_and_tuple_ordinals_are_valid(self):
        report = validate(valid_candidate())

        assert report.valid is True
        assert "document_order_valid" in report.passed_checks

    def test_validator_does_not_modify_candidate(self):
        candidate = valid_candidate()
        before = candidate
        validate(candidate)
        assert candidate == before


class TestCorruptedCandidates:
    def test_duplicate_chunk_ids(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[1] = replace(chunks[1], chunk_id=chunks[0].chunk_id)
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert report.valid is False
        assert "chunk_ids_unique" in report.failed_checks

    def test_ownership_mismatch(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[0] = replace(chunks[0], chunk_set_id=uuid4())
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "chunk_ownership_valid" in report.failed_checks

    def test_ordinal_gap(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[1] = replace(chunks[1], ordinal=5)
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "ordinals_contiguous" in report.failed_checks

    def test_document_position_order_is_required_when_ordinals_match_tuple(self):
        candidate = valid_candidate()
        chunks = tuple(
            replace(chunk, ordinal=ordinal)
            for ordinal, chunk in enumerate(reversed(candidate.chunks))
        )

        report = validate(replace(candidate, chunks=chunks))

        assert report.valid is False
        assert report.failed_checks == ("document_order_valid",)
        diagnostic = failure_diagnostics(report)[0]
        assert diagnostic.code == "DOCUMENT_ORDER_VIOLATION"
        assert dict(diagnostic.details)["check"] == "document_order_valid"

    def test_ordinal_must_match_tuple_position(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[0] = replace(chunks[0], ordinal=1)

        report = validate(replace(candidate, chunks=tuple(chunks)))

        assert report.valid is False
        assert "ordinals_contiguous" in report.failed_checks
        assert "document_order_valid" in report.failed_checks

    def test_invalid_bounds(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[0] = replace(chunks[0], start=3, end=3)
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "chunk_bounds_valid" in report.failed_checks

    def test_content_mismatch(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[0] = replace(
            chunks[0],
            content="Z" + chunks[0].content[1:],
            character_count=len(chunks[0].content),
        )
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "chunk_content_matches_source" in report.failed_checks

    def test_content_spans_do_not_partition(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[0] = replace(chunks[0], content_spans=chunks[0].content_spans[:-1])
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "content_spans_partition_chunk" in report.failed_checks

    def test_unknown_represented_element(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        ghost = ChunkElementReference(
            element_id="ghost",
            element_type=DocumentElementType.PARAGRAPH,
            order=0,
        )
        chunks[0] = replace(chunks[0], represented_elements=(ghost,))
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "represented_references_valid" in report.failed_checks

    def test_context_reference_without_role(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        element = document().elements[0]
        reference = ChunkElementReference.from_element(element)
        chunks[0] = replace(
            chunks[0],
            represented_elements=(),
            context_elements=(reference,),
        )
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "context_references_valid" in report.failed_checks

    def test_represented_and_context_overlap(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        reference = chunks[0].represented_elements[0]
        chunks[0] = replace(
            chunks[0],
            context_elements=(replace(reference, context_roles=()),),
        )
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "context_references_valid" in report.failed_checks

    def test_overlapping_ranges(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[1] = replace(chunks[1], start=chunks[0].end - 1)
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "chunk_ranges_disjoint" in report.failed_checks

    def test_text_coverage_gap(self):
        candidate = valid_candidate()
        chunks = list(candidate.chunks)
        chunks[0] = replace(chunks[0], end=chunks[0].end - 1)
        report = validate(replace(candidate, chunks=tuple(chunks)))
        assert "full_text_coverage" in report.failed_checks

    def test_fingerprint_mismatch(self):
        candidate = replace(valid_candidate(), input_sha256="0" * 64)
        report = validate(candidate)
        assert "input_sha256_valid" in report.failed_checks

    def test_representation_fingerprint_mismatch(self):
        candidate = replace(valid_candidate(), input_representation_sha256="0" * 64)
        report = validate(candidate)
        assert "representation_sha256_valid" in report.failed_checks

    def test_configuration_metadata_mismatch(self):
        candidate = replace(valid_candidate(), strategy="recursive")
        report = validate(candidate)
        assert "strategy_configuration_consistent" in report.failed_checks

    def test_error_diagnostic_is_inconsistent(self):
        candidate = valid_candidate()
        diagnostic = ChunkingDiagnostic(
            code="CHUNK_CONTENT_MISMATCH",
            severity=DiagnosticSeverity.ERROR,
            phase=ChunkingPhase.CHUNK_VALIDATION,
            message="erreur",
        )
        report = validate(replace(candidate, diagnostics=(diagnostic,)))
        assert report.valid is False
        assert "diagnostics_consistent" in report.failed_checks

    def test_unknown_diagnostic_chunk_id(self):
        candidate = valid_candidate()
        diagnostic = ChunkingDiagnostic(
            code="TEXT_GAP_PRESERVED",
            severity=DiagnosticSeverity.INFO,
            phase=ChunkingPhase.CHUNK_ASSEMBLY,
            message="info",
            chunk_ids=(uuid4(),),
        )
        report = validate(replace(candidate, diagnostics=(diagnostic,)))
        assert "diagnostics_consistent" in report.failed_checks


class TestStructuralBoundaries:
    def test_chunk_start_inside_separator_is_rejected(self):
        document_ = document()
        candidate = valid_candidate(document_)
        # Un seul chunk 0..8 devient 0..3 puis 3..8 ; 3 n'est pas une frontière
        # résolue (la frontière entre p1 et p2 est à 5).
        first = Chunk(
            chunk_id=uuid4(),
            chunk_set_id=candidate.chunk_set_id,
            ordinal=0,
            content=TEXT[0:3],
            start=0,
            end=3,
            character_count=3,
            content_spans=(
                ChunkContentSpan(
                    start=0,
                    end=3,
                    origin=ContentSpanOrigin.DOCUMENT_ELEMENT,
                    element_id="p1",
                ),
            ),
            represented_elements=(
                ChunkElementReference.from_element(document_.elements[0]),
            ),
            context_elements=(),
        )
        second = Chunk(
            chunk_id=uuid4(),
            chunk_set_id=candidate.chunk_set_id,
            ordinal=1,
            content=TEXT[3:8],
            start=3,
            end=8,
            character_count=5,
            content_spans=(
                ChunkContentSpan(start=3, end=5, origin=ContentSpanOrigin.SEPARATOR),
                ChunkContentSpan(
                    start=5,
                    end=8,
                    origin=ContentSpanOrigin.DOCUMENT_ELEMENT,
                    element_id="p2",
                ),
            ),
            represented_elements=(
                ChunkElementReference.from_element(document_.elements[1]),
            ),
            context_elements=(),
        )
        report = validate(
            replace(candidate, chunks=(first, second)),
            document_,
        )
        assert report.valid is False
        assert "structural_boundaries_respected" in report.failed_checks


REFERENCE_RESOURCE = ResourceReference(identifier="res-1", mime_type="image/png")
REFERENCE_PROVENANCE = Provenance(
    provider="provider-a",
    extractor="extractor-a",
    metadata=(("key", "value"),),
)


def reference_document() -> DocumentRepresentation:
    """Document dont p1 porte toutes les métadonnées contractuelles (8.4)."""

    return DocumentRepresentation(
        text=TEXT,
        source_format="txt",
        resources=(REFERENCE_RESOURCE,),
        elements=(
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content="AAA",
                order=0,
                start=0,
                end=3,
                level=2,
                provenance=REFERENCE_PROVENANCE,
                evidence=("heuristic:uppercase",),
                recognition=RecognitionType.HEURISTIC,
                confidence=0.75,
                uncertain=True,
                resource=REFERENCE_RESOURCE,
                fidelity=Fidelity.PARTIAL,
            ),
            DocumentElement(
                element_id="p2",
                element_type=DocumentElementType.PARAGRAPH,
                content="BBB",
                order=1,
                start=5,
                end=8,
            ),
        ),
    )


def _first_represented_reference(document_: DocumentRepresentation, candidate):
    reference = candidate.chunks[0].represented_elements[0]
    assert reference.element_id == "p1"
    return reference


class TestReferenceMetadataIntegrity:
    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("level", 3),
            ("level", None),
            ("provenance", Provenance(provider="autre")),
            ("evidence", ()),
            ("recognition", RecognitionType.EXPLICIT),
            ("confidence", None),
            ("uncertain", False),
            ("fidelity", None),
            ("start", 1),
            ("end", 4),
            ("parent_id", "p2"),
            ("child_ids", ("p2",)),
            ("resource", None),
            ("order", 99),
            ("source_start", 7),
        ],
    )
    def test_altered_reference_is_rejected(self, field, value):
        document_ = reference_document()
        candidate = valid_candidate(document_)
        reference = _first_represented_reference(document_, candidate)
        chunks = list(candidate.chunks)
        chunks[0] = replace(
            chunks[0],
            represented_elements=(replace(reference, **{field: value}),),
        )
        report = validate(replace(candidate, chunks=tuple(chunks)), document_)
        assert report.valid is False
        assert "represented_references_valid" in report.failed_checks

    def test_faithful_reference_with_level_is_accepted(self):
        document_ = reference_document()
        candidate = valid_candidate(document_)
        report = validate(candidate, document_)
        assert report.valid is True
        reference = candidate.chunks[0].represented_elements[0]
        assert reference.level == 2
        assert reference.provenance == REFERENCE_PROVENANCE
        assert reference.resource == REFERENCE_RESOURCE
        assert reference.fidelity is Fidelity.PARTIAL

    def test_faithful_reference_with_none_level_is_accepted(self):
        document_ = document()
        candidate = valid_candidate(document_)
        report = validate(candidate, document_)
        assert report.valid is True
        assert candidate.chunks[0].represented_elements[0].level is None

    def test_altered_context_reference_is_rejected(self):
        text = "# H\n\nA\n\nB"
        element_document = DocumentRepresentation(
            text=text,
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="h1",
                    element_type=DocumentElementType.HEADING,
                    content="# H",
                    order=0,
                    start=0,
                    end=3,
                    level=1,
                ),
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="A",
                    order=1,
                    start=5,
                    end=6,
                ),
                DocumentElement(
                    element_id="p2",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="B",
                    order=2,
                    start=8,
                    end=9,
                ),
            ),
        )
        candidate = valid_candidate(element_document, max_characters=6)
        assert validate(candidate, element_document).valid is True
        context_reference = candidate.chunks[1].context_elements[0]
        assert context_reference.element_id == "h1"
        assert context_reference.level == 1

        for field, value in (
            ("level", 2),
            ("level", None),
            ("context_text", "# Autre"),
            ("provenance", Provenance(provider="autre")),
        ):
            chunks = list(candidate.chunks)
            chunks[1] = replace(
                chunks[1],
                context_elements=(
                    replace(context_reference, **{field: value}),
                ),
            )
            report = validate(
                replace(candidate, chunks=tuple(chunks)),
                element_document,
            )
            assert report.valid is False
            assert "context_references_valid" in report.failed_checks


def empty_cell_table_document() -> DocumentRepresentation:
    text = "a\t\tc"
    return DocumentRepresentation(
        text=text,
        source_format="txt",
        elements=(
            DocumentElement(
                element_id="t1",
                element_type=DocumentElementType.TABLE,
                content="",
                order=0,
                start=0,
                end=4,
                child_ids=("r1",),
            ),
            DocumentElement(
                element_id="r1",
                element_type=DocumentElementType.ROW,
                content=text,
                order=1,
                start=0,
                end=4,
                parent_id="t1",
                child_ids=("c1", "c2", "c3"),
            ),
            DocumentElement(
                element_id="c1",
                element_type=DocumentElementType.CELL,
                content="a",
                order=0,
                start=0,
                end=1,
                parent_id="r1",
            ),
            DocumentElement(
                element_id="c2",
                element_type=DocumentElementType.CELL,
                content="",
                order=1,
                start=2,
                end=2,
                parent_id="r1",
            ),
            DocumentElement(
                element_id="c3",
                element_type=DocumentElementType.CELL,
                content="c",
                order=2,
                start=3,
                end=4,
                parent_id="r1",
            ),
        ),
    )


class TestEmptyCellReferenceIntegrity:
    def test_empty_cell_is_traceable_and_valid(self):
        document_ = empty_cell_table_document()
        candidate = valid_candidate(document_, max_characters=100)
        report = validate(candidate, document_)
        assert report.valid is True
        assert len(candidate.chunks) == 1
        chunk = candidate.chunks[0]
        context_ids = {
            reference.element_id for reference in chunk.context_elements
        }
        assert context_ids >= {"t1", "r1", "c2"}
        assert "c2" not in {
            reference.element_id for reference in chunk.represented_elements
        }
        assert all(span.end > span.start for span in chunk.content_spans)
        assert all(
            span.element_id != "c2"
            for span in chunk.content_spans
            if span.origin is ContentSpanOrigin.DOCUMENT_ELEMENT
        )
        empty_cell = next(
            reference
            for reference in chunk.context_elements
            if reference.element_id == "c2"
        )
        assert empty_cell.start == 2
        assert empty_cell.end == 2
        assert empty_cell.parent_id == "r1"
        assert empty_cell.context_roles


def single_block_document(text: str, *, start: int = 0) -> DocumentRepresentation:
    return DocumentRepresentation(
        text=text,
        source_format="txt",
        elements=(
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content=text[start:],
                order=0,
                start=start,
                end=len(text),
            ),
        ),
    )


def finalize_diagnostics(candidate: ChunkSetCandidate) -> ChunkSetCandidate:
    """Reproduit le rattachement fiable du manager (contrat 10.2)."""

    diagnostics = []
    for diagnostic in candidate.diagnostics:
        if diagnostic.chunk_ids or (
            diagnostic.start is None and diagnostic.end is None
        ):
            diagnostics.append(diagnostic)
            continue
        start = diagnostic.start if diagnostic.start is not None else 0
        end = (
            diagnostic.end
            if diagnostic.end is not None
            else candidate.input_character_count
        )
        matched = [
            chunk
            for chunk in candidate.chunks
            if chunk.start < end and start < chunk.end
        ]
        diagnostics.append(
            diagnostic.with_chunk_ids(
                tuple(
                    chunk.chunk_id
                    for chunk in sorted(matched, key=lambda item: item.ordinal)
                )
            )
        )
    return replace(candidate, diagnostics=tuple(diagnostics))


def oversized_diagnostic(
    chunk,
    *,
    measured: int,
    max_characters: int,
    excess: int,
    start: int | None = None,
    end: int | None = None,
    element_ids: tuple[str, ...] = (),
) -> ChunkingDiagnostic:
    return ChunkingDiagnostic(
        code="OVERSIZED_INDIVISIBLE_UNIT",
        severity=DiagnosticSeverity.WARNING,
        phase=ChunkingPhase.CHUNK_ASSEMBLY,
        message="warning de test",
        element_ids=element_ids,
        chunk_ids=(chunk.chunk_id,),
        start=start,
        end=end,
        details=(
            ("measured_characters", measured),
            ("max_characters", max_characters),
            ("excess_characters", excess),
        ),
    )


class TestMaxCharactersValidation:
    def test_oversized_group_correctly_kept_is_accepted(self):
        document_ = single_block_document("A" * 10)
        candidate = finalize_diagnostics(
            valid_candidate(document_, max_characters=5)
        )
        report = validate(candidate, document_)
        assert report.valid is True
        assert "chunk_size_limit_respected" in report.passed_checks
        diagnostic = next(
            item
            for item in candidate.diagnostics
            if item.code == "OVERSIZED_INDIVISIBLE_UNIT"
        )
        assert diagnostic.chunk_ids == (candidate.chunks[0].chunk_id,)
        assert dict(diagnostic.details)["measured_characters"] == 10

    def test_size_exactly_equal_to_limit_is_accepted(self):
        document_ = single_block_document("12345")
        candidate = valid_candidate(document_, max_characters=5)
        assert len(candidate.chunks) == 1
        assert len(candidate.chunks[0].content) == 5
        assert validate(candidate, document_).valid is True

    def test_external_separators_may_exceed_limit_without_warning(self):
        document_ = document()  # "AAA\n\nBBB", max 3
        candidate = valid_candidate(document_, max_characters=3)
        first = candidate.chunks[0]
        assert len(first.content) == 5 > 3
        assert not [
            diagnostic
            for diagnostic in candidate.diagnostics
            if diagnostic.code == "OVERSIZED_INDIVISIBLE_UNIT"
        ]
        assert validate(candidate, document_).valid is True

    def test_internal_separators_count_in_group_measure(self):
        text = "# H\n\nA"
        element_document = DocumentRepresentation(
            text=text,
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="h1",
                    element_type=DocumentElementType.HEADING,
                    content="# H",
                    order=0,
                    start=0,
                    end=3,
                    level=1,
                ),
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="A",
                    order=1,
                    start=5,
                    end=6,
                ),
            ),
        )
        candidate = finalize_diagnostics(
            valid_candidate(element_document, max_characters=3)
        )
        report = validate(candidate, element_document)
        assert report.valid is True
        oversized = next(
            item
            for item in candidate.diagnostics
            if item.code == "OVERSIZED_INDIVISIBLE_UNIT"
        )
        details = dict(oversized.details)
        assert details["measured_characters"] == 6
        assert details["excess_characters"] == 3

    def test_leading_separators_are_excluded_from_group_measure(self):
        text = "\n\n0123456789"
        document_ = single_block_document(text, start=2)
        candidate = finalize_diagnostics(
            valid_candidate(document_, max_characters=5)
        )
        assert candidate.chunks[0].start == 0
        report = validate(candidate, document_)
        assert report.valid is True
        oversized = next(
            item
            for item in candidate.diagnostics
            if item.code == "OVERSIZED_INDIVISIBLE_UNIT"
        )
        details = dict(oversized.details)
        assert details["measured_characters"] == 10

    def test_oversized_chunk_without_diagnostic_is_rejected(self):
        document_ = single_block_document("A" * 10)
        candidate = valid_candidate(document_, max_characters=5)
        report = validate(replace(candidate, diagnostics=()), document_)
        assert report.valid is False
        assert "chunk_size_limit_respected" in report.failed_checks

    def test_diagnostic_without_real_oversized_group_is_rejected(self):
        document_ = document()
        candidate = valid_candidate(document_, max_characters=3)
        chunk = candidate.chunks[1]  # "BBB", taille 3, dans la limite
        fake = oversized_diagnostic(
            chunk, measured=3, max_characters=3, excess=0
        )
        report = validate(
            replace(candidate, diagnostics=(fake,)), document_
        )
        assert report.valid is False
        assert "chunk_size_limit_respected" in report.failed_checks

    def test_false_measured_characters_is_rejected(self):
        document_ = single_block_document("A" * 10)
        candidate = finalize_diagnostics(
            valid_candidate(document_, max_characters=5)
        )
        diagnostic = candidate.diagnostics[0]
        tampered = replace(
            diagnostic,
            details=(
                ("measured_characters", 11),
                ("max_characters", 5),
                ("excess_characters", 6),
            ),
        )
        report = validate(
            replace(candidate, diagnostics=(tampered,)), document_
        )
        assert "chunk_size_limit_respected" in report.failed_checks

    def test_false_max_characters_is_rejected(self):
        document_ = single_block_document("A" * 10)
        candidate = finalize_diagnostics(
            valid_candidate(document_, max_characters=5)
        )
        diagnostic = candidate.diagnostics[0]
        tampered = replace(
            diagnostic,
            details=(
                ("measured_characters", 10),
                ("max_characters", 6),
                ("excess_characters", 4),
            ),
        )
        report = validate(
            replace(candidate, diagnostics=(tampered,)), document_
        )
        assert "chunk_size_limit_respected" in report.failed_checks

    def test_false_excess_characters_is_rejected(self):
        document_ = single_block_document("A" * 10)
        candidate = finalize_diagnostics(
            valid_candidate(document_, max_characters=5)
        )
        diagnostic = candidate.diagnostics[0]
        tampered = replace(
            diagnostic,
            details=(
                ("measured_characters", 10),
                ("max_characters", 5),
                ("excess_characters", 4),
            ),
        )
        report = validate(
            replace(candidate, diagnostics=(tampered,)), document_
        )
        assert "chunk_size_limit_respected" in report.failed_checks

    def test_diagnostic_on_wrong_chunk_is_rejected(self):
        text = "AAA\n\nBBBBBB"
        element_document = DocumentRepresentation(
            text=text,
            source_format="txt",
            elements=(
                DocumentElement(
                    element_id="p1",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="AAA",
                    order=0,
                    start=0,
                    end=3,
                ),
                DocumentElement(
                    element_id="p2",
                    element_type=DocumentElementType.PARAGRAPH,
                    content="BBBBBB",
                    order=1,
                    start=5,
                    end=11,
                ),
            ),
        )
        candidate = finalize_diagnostics(
            valid_candidate(element_document, max_characters=5)
        )
        oversized_chunk = candidate.chunks[1]
        wrong_chunk = candidate.chunks[0]
        assert len(oversized_chunk.content) == 6
        diagnostic = next(
            item
            for item in candidate.diagnostics
            if item.code == "OVERSIZED_INDIVISIBLE_UNIT"
        )
        assert diagnostic.chunk_ids == (oversized_chunk.chunk_id,)
        misattached = replace(
            diagnostic, chunk_ids=(wrong_chunk.chunk_id,)
        )
        report = validate(
            replace(candidate, diagnostics=(misattached,)), element_document
        )
        assert "chunk_size_limit_respected" in report.failed_checks

    def test_split_indivisible_group_is_rejected(self):
        document_ = single_block_document("A" * 10)
        candidate = valid_candidate(document_, max_characters=5)
        source_chunk = candidate.chunks[0]
        reference = source_chunk.represented_elements[0]
        first = replace(
            source_chunk,
            chunk_id=uuid4(),
            ordinal=0,
            content="AAAAA",
            start=0,
            end=5,
            character_count=5,
            content_spans=(
                ChunkContentSpan(
                    start=0,
                    end=5,
                    origin=ContentSpanOrigin.DOCUMENT_ELEMENT,
                    element_id="p1",
                ),
            ),
        )
        second = replace(
            source_chunk,
            chunk_id=uuid4(),
            ordinal=1,
            content="AAAAA",
            start=5,
            end=10,
            character_count=5,
            content_spans=(
                ChunkContentSpan(
                    start=5,
                    end=10,
                    origin=ContentSpanOrigin.DOCUMENT_ELEMENT,
                    element_id="p1",
                ),
            ),
        )
        assert reference.element_id == "p1"
        report = validate(
            replace(candidate, chunks=(first, second), diagnostics=()),
            document_,
        )
        assert "chunk_size_limit_respected" in report.failed_checks

    def test_unjustified_merged_oversize_is_rejected(self):
        document_ = document()
        candidate = valid_candidate(document_, max_characters=100)
        assert len(candidate.chunks) == 1
        narrowed = replace(
            candidate,
            configuration=ChunkingConfiguration(max_characters=3),
        )
        report = validate(narrowed, document_)
        assert "chunk_size_limit_respected" in report.failed_checks


class TestChunkIdentifierTypes:
    def test_non_uuid_chunk_id_is_rejected(self):
        candidate = valid_candidate()
        object.__setattr__(candidate.chunks[0], "chunk_id", "not-a-uuid")
        report = validate(candidate)
        assert report.valid is False
        assert "chunk_ids_typed" in report.failed_checks

    def test_non_uuid_chunk_set_id_is_rejected(self):
        candidate = valid_candidate()
        object.__setattr__(
            candidate.chunks[0], "chunk_set_id", candidate.chunk_set_id.hex
        )
        report = validate(candidate)
        assert report.valid is False
        assert "chunk_ids_typed" in report.failed_checks

    def test_non_uuid_candidate_chunk_set_id_fails_only_type_check(self):
        candidate = valid_candidate()
        invalid_id = candidate.chunk_set_id.hex
        object.__setattr__(candidate, "chunk_set_id", invalid_id)
        for chunk in candidate.chunks:
            object.__setattr__(chunk, "chunk_set_id", invalid_id)

        report = validate(candidate)

        assert report.valid is False
        assert report.failed_checks == ("chunk_ids_typed",)
