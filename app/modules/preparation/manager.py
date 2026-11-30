from dataclasses import dataclass, replace

from app.modules.preparation.document_analyzer import (
    DiagnosticEvolution,
    DocumentAnalysis,
    DocumentAnalyzer,
    compare_diagnostics,
)
from app.modules.preparation.document_model import (
    ArtifactFinding,
    DocumentRepresentation,
    TransformationRecord,
)
from app.modules.preparation.format_cleaner import FormatCleaner
from app.modules.preparation.quality_validator import (
    QualityValidation,
    QualityValidator,
)
from app.modules.preparation.text_normalizer import TextNormalizer


RULES_VERSION = "2.0.0"


@dataclass(frozen=True)
class PreparationResult:
    source_format: str
    rules_version: str
    component_versions: tuple[tuple[str, str], ...]
    original_extracted_content: str
    original_document: DocumentRepresentation
    original_analysis: DocumentAnalysis
    cleaned_content: str
    cleaned_document: DocumentRepresentation
    cleaned_analysis: DocumentAnalysis
    normalized_content: str
    normalized_document: DocumentRepresentation
    prepared_analysis: DocumentAnalysis
    transformations: tuple[TransformationRecord, ...]
    artifact_findings: tuple[ArtifactFinding, ...]
    validation: QualityValidation
    diagnostic_evolution: DiagnosticEvolution

    @property
    def prepared_text(self) -> str:
        return self.normalized_content


class PreparationRejectedError(ValueError):
    def __init__(self, result: PreparationResult):
        super().__init__("Le contenu n'a pas satisfait la validation qualité.")
        self.result = result


class PreparationManager:
    VERSION = RULES_VERSION

    def __init__(
        self,
        *,
        analyzer: DocumentAnalyzer | None = None,
        format_cleaner: FormatCleaner | None = None,
        text_normalizer: TextNormalizer | None = None,
        quality_validator: QualityValidator | None = None,
    ):
        self.analyzer = analyzer if analyzer is not None else DocumentAnalyzer()
        self.format_cleaner = (
            format_cleaner if format_cleaner is not None else FormatCleaner()
        )
        self.text_normalizer = (
            text_normalizer if text_normalizer is not None else TextNormalizer()
        )
        self.quality_validator = (
            quality_validator
            if quality_validator is not None
            else QualityValidator()
        )

    def prepare(
        self,
        content: str | DocumentRepresentation,
        document_format: str,
    ) -> PreparationResult:
        if isinstance(content, str):
            extracted_content = content
        elif isinstance(content, DocumentRepresentation):
            extracted_content = content.text
        else:
            raise TypeError(
                "La préparation attend du texte ou une représentation."
            )

        original_analysis = self.analyzer.analyze(
            content,
            source_format=document_format,
        )
        original_document = replace(
            original_analysis.document,
            source_format=document_format,
            source_length=(
                original_analysis.document.source_length
                if original_analysis.document.source_length is not None
                else len(extracted_content)
            ),
        )
        original_analysis = self.analyzer.analyze(original_document)

        # Cycle 1 : les diagnostics initiaux guident le nettoyage de format.
        cleaned = self.format_cleaner.clean(
            original_document,
            document_format,
            diagnostics=original_analysis.diagnostics,
        )

        # Cycle 2 : nouvelle analyse puis normalisation textuelle guidée.
        cleaned_analysis = self.analyzer.analyze(cleaned.document)
        normalized = self.text_normalizer.normalize(
            cleaned.document,
            diagnostics=cleaned_analysis.diagnostics,
        )

        # Cycle 3 : analyse finale transmise au validateur avec l'historique.
        prepared_analysis = self.analyzer.analyze(normalized.document)
        transformations = cleaned.transformations + normalized.transformations
        diagnostic_evolution = DiagnosticEvolution(
            initial=original_analysis.diagnostics,
            final=prepared_analysis.diagnostics,
            transitions=(
                compare_diagnostics(
                    original_analysis,
                    cleaned_analysis,
                    stage="format_cleaner",
                ),
                compare_diagnostics(
                    cleaned_analysis,
                    prepared_analysis,
                    stage="text_normalizer",
                ),
            ),
        )

        validation = self.quality_validator.validate(
            original=original_document,
            prepared=normalized.document,
            transformations=transformations,
            artifacts=cleaned.artifacts,
            diagnostics=prepared_analysis.diagnostics,
            evolution=diagnostic_evolution,
        )
        component_versions = (
            ("document_analyzer", self.analyzer.VERSION),
            ("format_cleaner", self.format_cleaner.VERSION),
            ("text_normalizer", self.text_normalizer.VERSION),
            ("quality_validator", self.quality_validator.VERSION),
            ("preparation_manager", self.VERSION),
        )
        result = PreparationResult(
            source_format=document_format,
            rules_version=self.VERSION,
            component_versions=component_versions,
            original_extracted_content=extracted_content,
            original_document=original_document,
            original_analysis=original_analysis,
            cleaned_content=cleaned.document.text,
            cleaned_document=cleaned.document,
            cleaned_analysis=cleaned_analysis,
            normalized_content=normalized.document.text,
            normalized_document=normalized.document,
            prepared_analysis=prepared_analysis,
            transformations=transformations,
            artifact_findings=cleaned.artifacts,
            validation=validation,
            diagnostic_evolution=diagnostic_evolution,
        )
        if not validation.valid:
            raise PreparationRejectedError(result)
        return result

    def reprocess(
        self,
        previous: PreparationResult,
    ) -> PreparationResult:
        return self.prepare(
            previous.original_document,
            previous.source_format,
        )
