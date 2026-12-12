"""Configuration de segmentation.

`max_characters` est obligatoire, sans valeur par défaut cachée. L'unité de
mesure est fixée par le contrat et n'est pas un choix de l'appelant.

Les trois paramètres propres à Fixed-Size (`overlap_characters`,
`boundary_preference`, `boundary_search_window`) sont facultatifs au niveau du
modèle commun afin de préserver les appels existants de Structure-aware. Ils
sont obligatoires et validés dès que la stratégie `fixed_size` est sélectionnée
(contrat 07B, sections 4.2, 4.3 et 11.2). Structure-aware ne les interprète
jamais.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from app.modules.chunking.exceptions import InvalidChunkingConfigurationError
from app.modules.chunking.models.diagnostics import (
    ChunkingDiagnostic,
    ChunkingPhase,
    DiagnosticSeverity,
)

MEASUREMENT_UNIT = "unicode_code_points"
CONFIGURATION_INVALID = "CONFIGURATION_INVALID"
FIXED_SIZE_STRATEGY_NAME = "fixed_size"


class BoundaryPreference(str, Enum):
    """Énumération fermée des frontières préférentielles Fixed-Size (07B §5.2).

    L'énumération dérive de `str` : une valeur textuelle exacte est donc
    directement comparable à son membre, sans conversion ni normalisation.
    """

    PARAGRAPH = "paragraph"
    SENTENCE = "sentence"
    STRONG_PUNCTUATION = "strong_punctuation"
    WHITESPACE = "whitespace"


BOUNDARY_PREFERENCE_VALUES: tuple[str, ...] = tuple(
    preference.value for preference in BoundaryPreference
)


def configuration_diagnostic(message: str) -> ChunkingDiagnostic:
    return ChunkingDiagnostic(
        code=CONFIGURATION_INVALID,
        severity=DiagnosticSeverity.ERROR,
        phase=ChunkingPhase.CONFIGURATION_VALIDATION,
        message=message,
    )


def _raise_configuration_error(message: str) -> None:
    raise InvalidChunkingConfigurationError(
        message,
        diagnostics=(configuration_diagnostic(message),),
    )


@dataclass(frozen=True)
class ChunkingConfiguration:
    max_characters: int
    overlap_characters: int | None = None
    boundary_preference: BoundaryPreference | str | None = None
    boundary_search_window: int | None = None

    def __post_init__(self) -> None:
        if type(self.max_characters) is not int or self.max_characters <= 0:
            _raise_configuration_error(
                "max_characters doit être un entier strictement positif "
                "(booléens et autres types refusés)."
            )

    @property
    def measurement_unit(self) -> str:
        return MEASUREMENT_UNIT

    def as_details(self) -> tuple[tuple[str, object], ...]:
        preference = self.boundary_preference
        return (
            ("max_characters", self.max_characters),
            ("measurement_unit", MEASUREMENT_UNIT),
            ("overlap_characters", self.overlap_characters),
            (
                "boundary_preference",
                preference.value
                if isinstance(preference, BoundaryPreference)
                else preference,
            ),
            ("boundary_search_window", self.boundary_search_window),
        )


def _validate_strict_int(value: object, name: str) -> None:
    """Type exactement `int` : booléens, flottants, chaînes et None rejetés."""

    if type(value) is not int:
        _raise_configuration_error(
            f"{name} doit être un entier strict (booléens et autres types "
            "refusés, aucune conversion n'est autorisée)."
        )


def validate_fixed_size_configuration(
    configuration: ChunkingConfiguration,
) -> None:
    """Applique les règles normatives de la section 4.3 du contrat 07B.

    `max_characters` est validé avant `overlap_characters` : la comparaison
    `overlap_characters < max_characters` n'est jamais effectuée contre une
    taille maximale invalide. Aucune valeur n'est convertie ni corrigée.
    """

    if type(configuration.max_characters) is not int:
        _raise_configuration_error(
            "max_characters doit être un entier strictement positif "
            "(booléens et autres types refusés)."
        )
    if configuration.max_characters <= 0:
        _raise_configuration_error(
            "max_characters doit être un entier strictement positif."
        )

    overlap = configuration.overlap_characters
    _validate_strict_int(overlap, "overlap_characters")
    if overlap < 0:
        _raise_configuration_error(
            "overlap_characters doit être supérieur ou égal à zéro."
        )
    if overlap >= configuration.max_characters:
        _raise_configuration_error(
            "overlap_characters doit être strictement inférieur à "
            "max_characters."
        )

    preference = configuration.boundary_preference
    if isinstance(preference, bool) or preference is None:
        _raise_configuration_error(
            "boundary_preference est obligatoire pour fixed_size et doit "
            "appartenir à l'énumération "
            f"{', '.join(BOUNDARY_PREFERENCE_VALUES)}."
        )
    if preference not in BOUNDARY_PREFERENCE_VALUES:
        _raise_configuration_error(
            "boundary_preference doit appartenir exactement à l'énumération "
            f"{', '.join(BOUNDARY_PREFERENCE_VALUES)}."
        )

    window = configuration.boundary_search_window
    _validate_strict_int(window, "boundary_search_window")
    if window < 0:
        _raise_configuration_error(
            "boundary_search_window doit être supérieur ou égal à zéro."
        )


def validate_configuration_for_strategy(
    configuration: ChunkingConfiguration,
    strategy_name: str,
) -> None:
    """Valide les paramètres propres à la stratégie effectivement résolue.

    Conformément à 07A §11.3 et 07B §11.2, les paramètres d'une stratégie non
    sélectionnée ne sont ni validés ni interprétés.
    """

    if strategy_name == FIXED_SIZE_STRATEGY_NAME:
        validate_fixed_size_configuration(configuration)


__all__ = [
    "BOUNDARY_PREFERENCE_VALUES",
    "CONFIGURATION_INVALID",
    "FIXED_SIZE_STRATEGY_NAME",
    "MEASUREMENT_UNIT",
    "BoundaryPreference",
    "ChunkingConfiguration",
    "configuration_diagnostic",
    "validate_configuration_for_strategy",
    "validate_fixed_size_configuration",
]
