"""Tests de sécurité, isolation et robustesse (contrat 12 et 13.11)."""

from __future__ import annotations

import ast
from pathlib import Path

from app.modules.chunking.manager import ChunkingManager
from app.modules.chunking.models.configuration import ChunkingConfiguration
from app.modules.preparation.document_model import (
    DocumentElement,
    DocumentElementType,
    DocumentRepresentation,
    Provenance,
    ResourceReference,
)


ROOT = Path(__file__).resolve().parents[1]
CHUNKING = ROOT / "app" / "modules" / "chunking"

FORBIDDEN_IMPORTS = {
    "socket",
    "subprocess",
    "requests",
    "httpx",
    "urllib",
    "http",
    "sqlite3",
    "psycopg",
    "psycopg2",
    "sqlalchemy",
    "boto3",
    "openai",
}


def paragraph(
    element_id: str,
    content: str,
    start: int,
    end: int,
    order: int = 0,
) -> DocumentElement:
    return DocumentElement(
        element_id=element_id,
        element_type=DocumentElementType.PARAGRAPH,
        content=content,
        order=order,
        start=start,
        end=end,
    )


class TestIsolation:
    def test_two_documents_are_not_mixed(self):
        first = DocumentRepresentation(
            text="AAA",
            document_id="doc-a",
            elements=(paragraph("a1", "AAA", 0, 3),),
        )
        second = DocumentRepresentation(
            text="BBB\n\nCCC",
            document_id="doc-b",
            elements=(
                paragraph("b1", "BBB", 0, 3),
                paragraph("b2", "CCC", 5, 8, order=1),
            ),
        )
        manager = ChunkingManager()
        configuration = ChunkingConfiguration(max_characters=100)
        first_result = manager.chunk(first, configuration=configuration)
        second_result = manager.chunk(second, configuration=configuration)
        assert first_result.document_id == "doc-a"
        assert second_result.document_id == "doc-b"
        assert "".join(chunk.content for chunk in first_result.chunks) == "AAA"
        assert "".join(chunk.content for chunk in second_result.chunks) == "BBB\n\nCCC"
        assert first_result.chunk_set_id != second_result.chunk_set_id

    def test_no_previous_state_is_reused(self):
        first = DocumentRepresentation(text="AAA", elements=(paragraph("a", "AAA", 0, 3),))
        second = DocumentRepresentation(text="BBB", elements=(paragraph("b", "BBB", 0, 3),))
        manager = ChunkingManager()
        configuration = ChunkingConfiguration(max_characters=100)
        first_result = manager.chunk(first, configuration=configuration)
        second_result = manager.chunk(second, configuration=configuration)
        assert [
            reference.element_id
            for reference in second_result.chunks[0].represented_elements
        ] == ["b"]
        assert [
            reference.element_id
            for reference in first_result.chunks[0].represented_elements
        ] == ["a"]

    def test_diagnostics_are_not_shared_between_documents(self):
        unstructured = DocumentRepresentation(text="AAA")
        structured = DocumentRepresentation(
            text="AAA", elements=(paragraph("p1", "AAA", 0, 3),)
        )
        manager = ChunkingManager()
        configuration = ChunkingConfiguration(max_characters=100)
        manager.chunk(unstructured, configuration=configuration)
        second = manager.chunk(structured, configuration=configuration)
        assert all(
            diagnostic.code != "STRUCTURE_UNAVAILABLE"
            for diagnostic in second.diagnostics
        )


class TestImmutability:
    def test_input_is_not_modified(self):
        document = DocumentRepresentation(
            text="AAA\n\nBBB",
            document_id="doc",
            provenance=Provenance(provider="p", metadata=(("k", "v"),)),
            source_format="txt",
            elements=(
                paragraph("p1", "AAA", 0, 3),
                paragraph("p2", "BBB", 5, 8, order=1),
            ),
        )
        before = document
        ChunkingManager().chunk(
            document, configuration=ChunkingConfiguration(max_characters=3)
        )
        assert document == before
        assert document.elements == before.elements

    def test_result_collections_are_tuples(self):
        document = DocumentRepresentation(text="AAA")
        result = ChunkingManager().chunk(
            document, configuration=ChunkingConfiguration(max_characters=100)
        )
        assert isinstance(result.chunks, tuple)
        assert isinstance(result.diagnostics, tuple)
        assert isinstance(result.resources, tuple)
        assert isinstance(result.chunks[0].content_spans, tuple)
        assert isinstance(result.chunks[0].represented_elements, tuple)
        assert isinstance(result.chunks[0].context_elements, tuple)


class TestSideEffects:
    def test_chunking_sources_have_no_network_or_storage_imports(self):
        for path in CHUNKING.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                for name in names:
                    root = name.split(".")[0]
                    assert root not in FORBIDDEN_IMPORTS, (
                        f"{path.relative_to(ROOT)} importe {name}"
                    )

    def test_chunking_sources_do_not_execute_or_open(self):
        forbidden_calls = {"open", "eval", "exec", "compile", "__import__"}
        for path in CHUNKING.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id in forbidden_calls
                ):
                    raise AssertionError(
                        f"{path.relative_to(ROOT)} appelle {node.func.id}"
                    )

    def test_resource_reference_is_not_opened_or_copied(self):
        resource = ResourceReference(
            identifier="img1",
            mime_type="image/png",
            source="https://example.com/secret.png",
        )
        image = DocumentElement(
            element_id="img1",
            element_type=DocumentElementType.IMAGE,
            content="",
            order=0,
            start=0,
            end=0,
            child_ids=("cap",),
            resource=resource,
        )
        documented_text = "Légende"
        caption = DocumentElement(
            element_id="cap",
            element_type=DocumentElementType.CAPTION,
            content=documented_text,
            order=1,
            start=0,
            end=len(documented_text),
            parent_id="img1",
        )
        document = DocumentRepresentation(
            text=documented_text,
            elements=(image, caption),
            resources=(resource,),
        )
        result = ChunkingManager().chunk(
            document, configuration=ChunkingConfiguration(max_characters=100)
        )
        assert all(
            "example.com" not in chunk.content for chunk in result.chunks
        )
        assert result.resources == (resource,)


class TestRobustness:
    def test_missing_offsets_are_not_reconstructed(self):
        element = DocumentElement(
            element_id="p1",
            element_type=DocumentElementType.PARAGRAPH,
            content="AAA",
            order=0,
            start=None,
            end=None,
        )
        document = DocumentRepresentation(text="AAA", elements=(element,))
        result = ChunkingManager().chunk(
            document, configuration=ChunkingConfiguration(max_characters=100)
        )
        assert "".join(chunk.content for chunk in result.chunks) == "AAA"
        assert all(chunk.represented_elements == () for chunk in result.chunks)
        assert any(
            diagnostic.code == "MISSING_ELEMENT_OFFSETS"
            for diagnostic in result.diagnostics
        )

    def test_deep_hierarchy_does_not_depend_on_python_recursion(self):
        depth = 1200
        text = "AAA"
        elements: list[DocumentElement] = []
        for index in range(depth):
            element_id = f"s{index}"
            child_id = f"s{index + 1}" if index + 1 < depth else "p1"
            elements.append(
                DocumentElement(
                    element_id=element_id,
                    element_type=DocumentElementType.SECTION,
                    content=text,
                    order=index,
                    start=0,
                    end=3,
                    child_ids=(child_id,),
                    parent_id=f"s{index - 1}" if index else None,
                )
            )
        elements.append(
            DocumentElement(
                element_id="p1",
                element_type=DocumentElementType.PARAGRAPH,
                content=text,
                order=depth,
                start=0,
                end=3,
                parent_id=f"s{depth - 1}",
            )
        )
        document = DocumentRepresentation(text=text, elements=tuple(elements))
        result = ChunkingManager().chunk(
            document, configuration=ChunkingConfiguration(max_characters=100)
        )
        assert "".join(chunk.content for chunk in result.chunks) == text

    def test_wide_sibling_set(self):
        count = 500
        parts = ["x"] * count
        text = "\n".join(parts)
        elements = tuple(
            paragraph(f"p{index}", "x", index * 2, index * 2 + 1, order=index)
            for index in range(count)
        )
        document = DocumentRepresentation(text=text, elements=elements)
        result = ChunkingManager().chunk(
            document, configuration=ChunkingConfiguration(max_characters=100)
        )
        assert "".join(chunk.content for chunk in result.chunks) == text
