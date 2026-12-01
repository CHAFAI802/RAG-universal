import pytest

from app.modules.preparation.document_analyzer import DocumentAnalyzer
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentRepresentation,
    Fidelity,
    ResourceReference,
)


class TestResourceReference:
    def test_creates_with_identifier_only(self):
        ref = ResourceReference(identifier="img-1")
        assert ref.identifier == "img-1"
        assert ref.mime_type is None
        assert ref.format is None
        assert ref.sha256 is None
        assert ref.size_bytes is None
        assert ref.source is None

    def test_creates_with_full_fields(self):
        ref = ResourceReference(
            identifier="img-1",
            mime_type="image/png",
            format="png",
            sha256="abc123",
            size_bytes=1024,
            source="docx_media/image1.png",
        )
        assert ref.identifier == "img-1"
        assert ref.mime_type == "image/png"
        assert ref.format == "png"
        assert ref.sha256 == "abc123"
        assert ref.size_bytes == 1024
        assert ref.source == "docx_media/image1.png"

    def test_rejects_empty_identifier(self):
        with pytest.raises(ValueError, match="L'identifiant d'une ressource est requis"):
            ResourceReference(identifier="")

    def test_rejects_none_identifier(self):
        with pytest.raises(ValueError, match="L'identifiant d'une ressource est requis"):
            ResourceReference(identifier=None)  # type: ignore[arg-type]


class TestFidelity:
    def test_values(self):
        assert Fidelity.FAITHFUL == "faithful"
        assert Fidelity.PARTIAL == "partial"
        assert Fidelity.UNINTERPRETED == "uninterpreted"
        assert Fidelity.EXCLUDED == "excluded"
        assert Fidelity.IMPOSSIBLE == "impossible"


class TestDocumentElementResourceAndFidelity:
    def test_defaults_are_none(self):
        element = DocumentElement(
            element_id="e1",
            element_type="paragraph",
            content="text",
            order=0,
        )
        assert element.resource is None
        assert element.fidelity is None
        assert element.uncertain is False

    def test_explicit_resource_and_fidelity(self):
        ref = ResourceReference(identifier="img-1", mime_type="image/png")
        element = DocumentElement(
            element_id="e1",
            element_type="image",
            content="[image img-1]",
            order=0,
            resource=ref,
            fidelity=Fidelity.FAITHFUL,
        )
        assert element.resource is ref
        assert element.fidelity == Fidelity.FAITHFUL

    def test_resource_must_be_resource_reference(self):
        with pytest.raises(ValueError, match="La ressource d'un élément doit être une ResourceReference"):
            DocumentElement(
                element_id="e1",
                element_type="paragraph",
                content="text",
                order=0,
                resource="not-a-reference",  # type: ignore[arg-type]
            )

    def test_resource_with_partial_fidelity(self):
        element = DocumentElement(
            element_id="e1",
            element_type="other",
            content="[uninterpreted embedded object]",
            order=0,
            resource=ResourceReference(identifier="obj-1", source="embedded/obj1.bin"),
            fidelity=Fidelity.UNINTERPRETED,
        )
        assert element.fidelity == Fidelity.UNINTERPRETED
        assert element.resource is not None
        assert element.resource.identifier == "obj-1"


class TestDocumentRepresentationIdentity:
    def test_default_identity_is_absent(self):
        assert DocumentRepresentation(text="hello").document_id is None

    def test_empty_identity_rejected(self):
        with pytest.raises(
            ValueError,
            match="L'identité documentaire ne peut pas être vide",
        ):
            DocumentRepresentation(text="hello", document_id="  ")

    def test_with_text_preserves_identity(self):
        doc = DocumentRepresentation(text="old", document_id="doc-1")
        assert doc.with_text("new").document_id == "doc-1"

    def test_analyzer_reconstruction_preserves_identity(self):
        doc = DocumentRepresentation(text="hello", document_id="doc-1")
        analyzed = DocumentAnalyzer().analyze(doc).document
        assert analyzed.document_id == "doc-1"


class TestDocumentRepresentationResources:
    def test_default_resources_is_empty_tuple(self):
        doc = DocumentRepresentation(text="hello", elements=())
        assert doc.resources == ()

    def test_explicit_resources(self):
        r1 = ResourceReference(identifier="r1", mime_type="text/plain")
        r2 = ResourceReference(identifier="r2", mime_type="image/png")
        doc = DocumentRepresentation(
            text="hello",
            elements=(),
            resources=(r1, r2),
        )
        assert doc.resources == (r1, r2)

    def test_duplicate_resource_ids_rejected(self):
        r1 = ResourceReference(identifier="dup")
        r2 = ResourceReference(identifier="dup")
        with pytest.raises(ValueError, match="Les identifiants de ressources doivent être uniques"):
            DocumentRepresentation(text="hello", elements=(), resources=(r1, r2))

    def test_empty_identifier_resource_rejected_via_representation(self):
        with pytest.raises(ValueError, match="L'identifiant d'une ressource est requis"):
            ResourceReference(identifier="")

    def test_with_text_preserves_resources(self):
        r = ResourceReference(identifier="img-1", mime_type="image/png")
        doc = DocumentRepresentation(text="old", elements=(), resources=(r,))
        new = doc.with_text("new")
        assert new.resources == (r,)
        assert new.text == "new"

    def test_with_text_explicit_elements_preserves_resources(self):
        r = ResourceReference(identifier="img-1", mime_type="image/png")
        elem = DocumentElement(
            element_id="e1",
            element_type="image",
            content="[image]",
            order=0,
            resource=r,
            fidelity=Fidelity.FAITHFUL,
        )
        doc = DocumentRepresentation(text="old", elements=(elem,), resources=(r,))
        new = doc.with_text("new", elements=(elem,))
        assert new.resources == (r,)
        assert new.elements[0].resource is r
        assert new.elements[0].fidelity == Fidelity.FAITHFUL


from app.modules.preparation.document_model import (
    TextEdit,
    TransformationRecord,
    update_document_after_transformation,
)


class TestUpdateDocumentAfterTransformationPreservesResourceAndFidelity:

    def test_resource_and_fidelity_preserved_through_text_edit(self):
        r = ResourceReference(identifier="img-1", mime_type="image/png")
        element = DocumentElement(
            element_id="e1",
            element_type="image",
            content="[image img-1]",
            order=0,
            start=0,
            end=13,
            resource=r,
            fidelity=Fidelity.FAITHFUL,
        )
        doc = DocumentRepresentation(
            text="[image img-1]",
            document_id="doc-1",
            elements=(element,),
            resources=(r,),
        )
        edit = TextEdit(start=0, end=13, before="[image img-1]", after="[image img-1 resized]", reason="resize-caption")
        transformation = TransformationRecord(
            stage="clean",
            rule_id="resize-caption",
            format="docx",
            version="1.0.0",
            input_characters=13,
            output_characters=21,
            input_digest="ignored",
            output_digest="ignored",
            edits=(edit,),
        )
        new_doc = update_document_after_transformation(doc, transformation, "[image img-1 resized]")
        assert new_doc.text == "[image img-1 resized]"
        assert new_doc.document_id == "doc-1"
        assert new_doc.resources == (r,)
        updated = new_doc.elements[0]
        assert updated.resource is r
        assert updated.fidelity == Fidelity.FAITHFUL
        assert updated.element_id == "e1"
        assert updated.start == 0
        assert updated.end == 21

    def test_uninterpreted_resource_preserved_through_partial_overlap_edit(self):
        r = ResourceReference(identifier="obj-1", source="embedded/obj1.bin")
    def test_uninterpreted_resource_preserved_through_partial_overlap_edit(self):
        r = ResourceReference(identifier="obj-1", source="embedded/obj1.bin")
        element = DocumentElement(
            element_id="e1",
            element_type="other",
            content="[embedded object]",
            order=0,
            start=0,
            end=16,
            source_start=0,
            source_end=16,
            resource=r,
            fidelity=Fidelity.UNINTERPRETED,
        )
        doc = DocumentRepresentation(
            text="[embedded object]",
            elements=(element,),
            resources=(r,),
            source_length=16,
        )
        edit = TextEdit(start=4, end=11, before="embedded", after="uninterpreted", reason="partial-overlap")
        transformation = TransformationRecord(
            stage="clean",
            rule_id="partial-overlap",
            format="docx",
            version="1.0.0",
            input_characters=16,
            output_characters=16,
            input_digest="ignored",
            output_digest="ignored",
            edits=(edit,),
        )
        new_doc = update_document_after_transformation(doc, transformation, "[uninterpreted object]")
        assert new_doc.text == "[uninterpreted object]"
        updated = new_doc.elements[0]
        assert updated.resource is r
        assert updated.fidelity == Fidelity.UNINTERPRETED
        assert updated.element_id == "e1"
        assert updated.start == 0
        assert updated.end == 21
        assert updated.content == "[uninterpreted object"
        assert updated.source_start == 0
        assert updated.source_end == 16

    def test_element_without_resource_stays_without_resource(self):
        element = DocumentElement(
            element_id="e1",
            element_type="paragraph",
            content="plain text",
            order=0,
            start=0,
            end=10,
        )
        doc = DocumentRepresentation(text="plain text", elements=(element,))
        edit = TextEdit(start=0, end=10, before="plain text", after="plain text edited", reason="edit")
        transformation = TransformationRecord(
            stage="clean",
            rule_id="edit",
            format="txt",
            version="1.0.0",
            input_characters=10,
            output_characters=15,
            input_digest="ignored",
            output_digest="ignored",
            edits=(edit,),
        )
        new_doc = update_document_after_transformation(doc, transformation, "plain text edited")
        assert new_doc.elements[0].resource is None
        assert new_doc.elements[0].fidelity is None
