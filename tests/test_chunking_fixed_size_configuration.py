"""Tests de configuration Fixed-Size (contrat 07B §3.3, §4.2, §4.3, §13.3)."""

from __future__ import annotations

import dataclasses

import pytest

from app.modules.chunking import ChunkingConfiguration, ChunkingManager
from app.modules.chunking.exceptions import InvalidChunkingConfigurationError
from app.modules.chunking.models.configuration import (
    BoundaryPreference,
    validate_configuration_for_strategy,
    validate_fixed_size_configuration,
)
from app.modules.preparation.document_model import DocumentRepresentation

TEXT = "First sentence here. Second one follows! Third question? Final part."
VALID_KWARGS = {
    "overlap_characters": 5,
    "boundary_preference": BoundaryPreference.SENTENCE,
    "boundary_search_window": 10,
}


def document() -> DocumentRepresentation:
    return DocumentRepresentation(text=TEXT, source_format="txt")


def fixed_size(max_characters: int = 30, **overrides):
    kwargs = {**VALID_KWARGS, **overrides}
    return ChunkingConfiguration(max_characters=max_characters, **kwargs)


def run(configuration: ChunkingConfiguration, *, strategy_name: str = "fixed_size"):
    return ChunkingManager().chunk(
        document(),
        configuration=configuration,
        strategy_name=strategy_name,
    )


class TestBoundaryPreferenceEnum:
    def test_exact_closed_enumeration(self):
        assert [preference.value for preference in BoundaryPreference] == [
            "paragraph",
            "sentence",
            "strong_punctuation",
            "whitespace",
        ]

    def test_values_are_directly_comparable_strings(self):
        # Aucune conversion n'est nécessaire : l'énumération dérive de `str`.
        assert BoundaryPreference.SENTENCE == "sentence"
        assert "whitespace" in {item.value for item in BoundaryPreference}


class TestCommonModelDefaults:
    def test_parameters_are_optional_without_default_values(self):
        configuration = ChunkingConfiguration(max_characters=10)
        assert configuration.overlap_characters is None
        assert configuration.boundary_preference is None
        assert configuration.boundary_search_window is None

    def test_model_only_exposes_contract_fields(self):
        names = {field.name for field in dataclasses.fields(ChunkingConfiguration)}
        assert names == {
            "max_characters",
            "overlap_characters",
            "boundary_preference",
            "boundary_search_window",
        }

    def test_measurement_unit_is_fixed(self):
        assert fixed_size().measurement_unit == "unicode_code_points"


class TestMaxCharacters:
    @pytest.mark.parametrize("value", [0, -1, True, False, 1.5, "10", None])
    def test_invalid_values_are_rejected(self, value):
        with pytest.raises(InvalidChunkingConfigurationError):
            ChunkingConfiguration(
                max_characters=value,  # type: ignore[arg-type]
                **VALID_KWARGS,
            )

    def test_max_is_validated_before_overlap(self):
        # Le constructeur refuse déjà `max_characters=0` ; on vérifie ici la
        # règle d'ordre de la section 4.3 de façon isolée, sans conversion.
        configuration = object.__new__(ChunkingConfiguration)
        object.__setattr__(configuration, "max_characters", 0)
        object.__setattr__(configuration, "overlap_characters", 10)
        object.__setattr__(configuration, "boundary_preference", "sentence")
        object.__setattr__(configuration, "boundary_search_window", 1)
        with pytest.raises(InvalidChunkingConfigurationError) as error:
            validate_fixed_size_configuration(configuration)
        assert "max_characters" in str(error.value)


class TestOverlapValidation:
    @pytest.mark.parametrize("value", [True, False, 1.0, "3", None, -1])
    def test_invalid_types_and_negative_are_rejected(self, value):
        with pytest.raises(InvalidChunkingConfigurationError):
            validate_fixed_size_configuration(
                fixed_size(overlap_characters=value)
            )

    @pytest.mark.parametrize("value", [30, 31, 1000])
    def test_values_at_or_above_max_are_rejected(self, value):
        with pytest.raises(InvalidChunkingConfigurationError):
            validate_fixed_size_configuration(
                fixed_size(max_characters=30, overlap_characters=value)
            )

    def test_zero_is_accepted_and_disables_overlap(self):
        validate_fixed_size_configuration(fixed_size(overlap_characters=0))

    def test_max_minus_one_is_accepted(self):
        validate_fixed_size_configuration(
            fixed_size(max_characters=30, overlap_characters=29)
        )


class TestBoundaryValidation:
    @pytest.mark.parametrize(
        "value", [None, "unknown", "Sentence", 3, True, ["sentence"]]
    )
    def test_invalid_preference_is_rejected(self, value):
        with pytest.raises(InvalidChunkingConfigurationError):
            validate_fixed_size_configuration(
                fixed_size(boundary_preference=value)
            )

    @pytest.mark.parametrize(
        "value",
        ["paragraph", "sentence", "strong_punctuation", "whitespace"],
    )
    def test_each_declared_value_is_accepted(self, value):
        validate_fixed_size_configuration(
            fixed_size(boundary_preference=value)
        )

    @pytest.mark.parametrize("value", [True, False, 1.5, "5", None, -1])
    def test_invalid_window_is_rejected(self, value):
        with pytest.raises(InvalidChunkingConfigurationError):
            validate_fixed_size_configuration(
                fixed_size(boundary_search_window=value)
            )

    def test_zero_window_is_accepted(self):
        validate_fixed_size_configuration(fixed_size(boundary_search_window=0))

    def test_window_above_max_is_accepted(self):
        # 07B §4.2 / §5.3 : aucune borne supérieure, aucun effet supplémentaire.
        validate_fixed_size_configuration(
            fixed_size(max_characters=10, boundary_search_window=1000)
        )


class TestStrategyConditionalValidation:
    def test_missing_fixed_size_parameters_are_rejected_through_manager(self):
        with pytest.raises(InvalidChunkingConfigurationError):
            run(ChunkingConfiguration(max_characters=30))

    @pytest.mark.parametrize(
        "missing",
        ["overlap_characters", "boundary_preference", "boundary_search_window"],
    )
    def test_each_missing_parameter_is_rejected(self, missing):
        kwargs = {key: value for key, value in VALID_KWARGS.items() if key != missing}
        configuration = ChunkingConfiguration(max_characters=30, **kwargs)
        with pytest.raises(InvalidChunkingConfigurationError):
            run(configuration)

    def test_structure_aware_ignores_fixed_size_parameters(self):
        without = run(
            ChunkingConfiguration(max_characters=30),
            strategy_name="structure_aware",
        )
        with_parameters = run(
            ChunkingConfiguration(
                max_characters=30,
                overlap_characters=10,
                boundary_preference="unknown-value",
                boundary_search_window=-5,
            ),
            strategy_name="structure_aware",
        )
        assert [chunk.content for chunk in without.chunks] == [
            chunk.content for chunk in with_parameters.chunks
        ]
        assert with_parameters.coverage_policy is without.coverage_policy

    def test_parameters_of_another_strategy_are_not_validated(self):
        validate_configuration_for_strategy(
            ChunkingConfiguration(max_characters=10),
            "structure_aware",
        )


class TestEffectiveConfiguration:
    def test_configuration_is_preserved_exactly(self):
        configuration = fixed_size()
        chunk_set = run(configuration)
        assert chunk_set.configuration == configuration
        assert chunk_set.configuration.overlap_characters == 5
        assert chunk_set.configuration.boundary_preference == "sentence"
        assert chunk_set.configuration.boundary_search_window == 10

    def test_details_expose_every_effective_parameter(self):
        details = dict(fixed_size().as_details())
        assert details["max_characters"] == 30
        assert details["measurement_unit"] == "unicode_code_points"
        assert details["overlap_characters"] == 5
        assert details["boundary_preference"] == "sentence"
        assert details["boundary_search_window"] == 10

    def test_details_support_string_boundary_preference(self):
        configuration = fixed_size(boundary_preference="sentence")
        assert dict(configuration.as_details())["boundary_preference"] == "sentence"
