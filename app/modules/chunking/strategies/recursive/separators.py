"""Détection des séparateurs de la stratégie Recursive (contrat 07C §5).

La hiérarchie est fixe et non configurable :

1. paragraphes : au moins deux sauts de ligne consécutifs ;
2. lignes : sauts de ligne isolés ;
3. phrases : groupes de ponctuation terminale `.`, `?`, `!` ;
4. mots : caractères blancs admissibles de la liste fermée ;
5. caractères Unicode : dernier recours.

Chaque coupe attribue le séparateur au fragment précédent et préserve
intégralement le texte source. Les fonctions retournent des intervalles
`[start, end)` contigus, sans trou ni chevauchement.
"""

from __future__ import annotations

WHITESPACE_CHARACTERS: frozenset[str] = frozenset(" \t\n\r\f\v")
SENTENCE_TERMINATORS: frozenset[str] = frozenset(".?!")
LINE_BREAK_CHARACTERS: frozenset[str] = frozenset("\r\n")

# Liste fermée des abréviations reconnues (07C §5.5), normalisée en minuscules.
ABBREVIATIONS: tuple[str, ...] = (
    "m.",
    "mme.",
    "mlle.",
    "dr.",
    "pr.",
    "me.",
    "etc.",
    "p.ex.",
    "c.-à-d.",
    "mr.",
    "mrs.",
    "ms.",
    "prof.",
    "e.g.",
    "i.e.",
)


def _has_content(text: str, start: int, end: int) -> bool:
    """Vrai si l'intervalle contient au moins un caractère non blanc."""

    return any(
        character not in WHITESPACE_CHARACTERS
        for character in text[start:end]
    )


def _pieces(
    start: int,
    end: int,
    boundaries: list[int],
) -> list[tuple[int, int]]:
    """Construit des fragments contigus à partir des positions de coupe."""

    if not boundaries:
        return [(start, end)]
    pieces: list[tuple[int, int]] = []
    cursor = start
    for boundary in boundaries:
        if boundary <= cursor or boundary >= end:
            continue
        pieces.append((cursor, boundary))
        cursor = boundary
    if cursor < end:
        pieces.append((cursor, end))
    return pieces


def split_paragraphs(
    text: str,
    start: int,
    end: int,
) -> list[tuple[int, int]]:
    """Niveau 1 : coupe après une suite d'au moins deux sauts de ligne.

    `\\r\\n` compte comme un seul saut de ligne. La suite complète de sauts
    reste attribuée au fragment précédent. Une coupe qui ne laisserait aucun
    contenu avant elle (séparateurs en tête d'unité) est ignorée.
    """

    boundaries: list[int] = []
    segment_start = start
    index = start
    while index < end:
        if text[index] not in LINE_BREAK_CHARACTERS:
            index += 1
            continue

        count = 0
        run_end = index
        while index < end and text[index] in LINE_BREAK_CHARACTERS:
            if (
                text[index] == "\r"
                and index + 1 < end
                and text[index + 1] == "\n"
            ):
                index += 2
            else:
                index += 1
            count += 1
            run_end = index

        if count >= 2 and run_end < end:
            if _has_content(text, segment_start, run_end):
                boundaries.append(run_end)
                segment_start = run_end

    return _pieces(start, end, boundaries)


def split_lines(
    text: str,
    start: int,
    end: int,
) -> list[tuple[int, int]]:
    """Niveau 2 : coupe après chaque saut de ligne non déjà traité.

    `\\r\\n` reste indivisible et attribué au fragment précédent.
    """

    boundaries: list[int] = []
    segment_start = start
    index = start
    while index < end:
        if text[index] == "\r" and index + 1 < end and text[index + 1] == "\n":
            token_end = index + 2
        elif text[index] in LINE_BREAK_CHARACTERS:
            token_end = index + 1
        else:
            index += 1
            continue

        index = token_end
        if token_end < end and _has_content(text, segment_start, token_end):
            boundaries.append(token_end)
            segment_start = token_end

    return _pieces(start, end, boundaries)


def _is_known_abbreviation(
    text: str,
    period_index: int,
    unit_start: int,
) -> bool:
    """Vrai si le point finalise une abréviation reconnue (casse ignorée)."""

    period_end = period_index + 1
    for abbreviation in ABBREVIATIONS:
        abbreviation_start = period_end - len(abbreviation)
        if abbreviation_start < unit_start:
            continue
        if text[abbreviation_start:period_end].lower() != abbreviation:
            continue
        if (
            abbreviation_start > unit_start
            and text[abbreviation_start - 1].isalnum()
        ):
            continue
        return True
    return False


def _is_sentence_exception(
    text: str,
    group_start: int,
    group_end: int,
    unit_start: int,
) -> bool:
    """Exceptions normatives : abréviation reconnue ou point décimal."""

    if group_end - group_start != 1 or text[group_start] != ".":
        return False
    period_index = group_start
    if (
        period_index > unit_start
        and period_index + 1 < len(text)
        and text[period_index - 1].isdigit()
        and text[period_index + 1].isdigit()
    ):
        return True
    return _is_known_abbreviation(text, period_index, unit_start)


def split_sentences(
    text: str,
    start: int,
    end: int,
) -> list[tuple[int, int]]:
    """Niveau 3 : coupe après un groupe de ponctuation terminale.

    La ponctuation reste dans le fragment précédent. Les caractères blancs qui
    suivent appartiennent au fragment suivant. Les groupes de ponctuation
    (`...`, `?!`, `!!`) sont indivisibles et conservés tels quels.
    """

    boundaries: list[int] = []
    segment_start = start
    index = start
    while index < end:
        character = text[index]
        if character not in SENTENCE_TERMINATORS:
            index += 1
            continue

        group_start = index
        group_end = index + 1
        while group_end < end and text[group_end] in SENTENCE_TERMINATORS:
            group_end += 1

        if group_end < end and text[group_end] in WHITESPACE_CHARACTERS:
            if not _is_sentence_exception(
                text,
                group_start,
                group_end,
                start,
            ):
                if _has_content(text, segment_start, group_end):
                    boundaries.append(group_end)
                    segment_start = group_end

        index = group_end

    return _pieces(start, end, boundaries)


def split_words(
    text: str,
    start: int,
    end: int,
) -> list[tuple[int, int]]:
    """Niveau 4 : coupe après une suite de caractères blancs admissibles.

    La liste `WHITESPACE_CHARACTERS` est fermée : `str.isspace()` n'est jamais
    utilisé. Les blancs restent attribués au fragment précédent.
    """

    boundaries: list[int] = []
    segment_start = start
    index = start
    while index < end:
        if text[index] not in WHITESPACE_CHARACTERS:
            index += 1
            continue

        run_end = index + 1
        while run_end < end and text[run_end] in WHITESPACE_CHARACTERS:
            run_end += 1

        if run_end < end and _has_content(text, segment_start, run_end):
            boundaries.append(run_end)
            segment_start = run_end
        index = run_end

    return _pieces(start, end, boundaries)


def split_characters(
    text: str,
    start: int,
    end: int,
    max_characters: int,
) -> list[tuple[int, int]]:
    """Niveau 5 : découpe en tranches successives de taille maximale."""

    pieces: list[tuple[int, int]] = []
    cursor = start
    while cursor < end:
        piece_end = min(cursor + max_characters, end)
        pieces.append((cursor, piece_end))
        cursor = piece_end
    return pieces


__all__ = [
    "ABBREVIATIONS",
    "LINE_BREAK_CHARACTERS",
    "SENTENCE_TERMINATORS",
    "WHITESPACE_CHARACTERS",
    "split_characters",
    "split_lines",
    "split_paragraphs",
    "split_sentences",
    "split_words",
]
