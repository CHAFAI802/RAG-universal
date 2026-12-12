"""Détection lexicale des frontières préférentielles Fixed-Size.

Toutes les règles sont fermées, lexicales et déterministes (contrat 07B §5.2).
Aucune analyse linguistique, aucun modèle et aucune dépendance externe ne sont
utilisés. La recherche s'effectue exclusivement en arrière depuis la limite
cible et reste bornée par la fenêtre et par la borne de progression (§5.3).
"""

from __future__ import annotations

from app.modules.chunking.models.configuration import BoundaryPreference

NEWLINE_CHARACTERS = frozenset("\r\n")
SENTENCE_TERMINATORS = frozenset(".!?…")
SENTENCE_FOLLOWERS = frozenset(")]}\"'»")
STRONG_PUNCTUATION = frozenset(";:…。！？；：")
WORD_SEPARATORS = frozenset(".,;:!?…«»()[]{}\"'。、！？；：")


def _ends_blank_line_run(text: str, position: int) -> bool:
    """`position` suit une suite maximale d'au moins deux sauts de ligne."""

    if position < 2:
        return False
    if text[position - 1] not in NEWLINE_CHARACTERS:
        return False
    if position < len(text) and text[position] in NEWLINE_CHARACTERS:
        return False

    index = position - 1
    count = 0
    while index >= 0 and text[index] in NEWLINE_CHARACTERS:
        if text[index] == "\n" and index - 1 >= 0 and text[index - 1] == "\r":
            index -= 2
        else:
            index -= 1
        count += 1
    return count >= 2


def _is_paragraph_boundary(text: str, position: int) -> bool:
    return _ends_blank_line_run(text, position)


def _is_sentence_boundary(text: str, position: int) -> bool:
    if position < 1 or text[position - 1] not in SENTENCE_TERMINATORS:
        return False
    if position == len(text):
        return True
    following = text[position]
    return following.isspace() or following in SENTENCE_FOLLOWERS


def _is_strong_punctuation_boundary(text: str, position: int) -> bool:
    return position >= 1 and text[position - 1] in STRONG_PUNCTUATION


def _is_whitespace_boundary(text: str, position: int) -> bool:
    if position < 1 or not text[position - 1].isspace():
        return False
    return position == len(text) or not text[position].isspace()


def is_boundary_candidate(
    text: str,
    position: int,
    preference: BoundaryPreference | str,
) -> bool:
    """Applique uniquement le type sélectionné, sans repli vers un autre."""

    if preference == BoundaryPreference.PARAGRAPH:
        return _is_paragraph_boundary(text, position)
    if preference == BoundaryPreference.SENTENCE:
        return _is_sentence_boundary(text, position)
    if preference == BoundaryPreference.STRONG_PUNCTUATION:
        return _is_strong_punctuation_boundary(text, position)
    if preference == BoundaryPreference.WHITESPACE:
        return _is_whitespace_boundary(text, position)
    return False


def find_boundary_position(
    text: str,
    *,
    start: int,
    target: int,
    overlap_characters: int,
    search_window: int,
    preference: BoundaryPreference | str,
) -> int | None:
    """Retourne la plus grande position admissible, ou `None`.

    Bornes (07B §5.3) : `p <= target`, `p >= start + overlap + 1` (progression
    garantie) et `p >= target - search_window`. Cette fonction n'est appelée
    que lorsque `target < len(text)`, c'est-à-dire lorsqu'un successeur est
    requis.
    """

    if search_window <= 0:
        return None

    lower_bound = max(start + overlap_characters + 1, target - search_window)
    upper_bound = min(target, len(text))
    for position in range(upper_bound, lower_bound - 1, -1):
        if is_boundary_candidate(text, position, preference):
            return position
    return None


def is_word_split(text: str, position: int) -> bool:
    """Coupure dans un mot au sens de la section 5.4 du contrat 07B."""

    if not 0 < position < len(text):
        return False
    return not _is_separator(text[position - 1]) and not _is_separator(
        text[position]
    )


def _is_separator(character: str) -> bool:
    return character.isspace() or character in WORD_SEPARATORS


def preference_value(preference: BoundaryPreference | str) -> str:
    """Valeur déclarée, pour les détails de diagnostic uniquement."""

    if isinstance(preference, BoundaryPreference):
        return preference.value
    return str(preference)


__all__ = [
    "find_boundary_position",
    "is_boundary_candidate",
    "is_word_split",
    "preference_value",
]
