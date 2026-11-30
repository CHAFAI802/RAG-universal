# Suivi DOCX

## Statuts

Tous les statuts ci-dessous représentent l'état vérifié par code et tests.

| Chantier | Statut | Preuve |
|---|---|---|
| Reconstruction documentaire complète | VALIDATED | tests DOCX de titres, sections et ordre |
| Tableaux avancés | VALIDATED | grilles, fusions, cellules vides et tableaux imbriqués |
| Listes complètes | VALIDATED | numérotation décimale, romaine, lettres et imbrication |
| Images et médias | VALIDATED | relations, dimensions, légendes et positions |
| Traçabilité et provenance | VALIDATED | chemins OOXML, identifiants de paragraphe et provenance |
| En-têtes, pieds de page et notes | VALIDATED | notes, commentaires et sections supplémentaires |
| Mise en forme | VALIDATED | propriétés inline et héritage de styles |
| Commentaires et suivi | VALIDATED | ancres, auteurs, dates et suppressions |
| Graphiques et objets | VALIDATED | graphiques, SmartArt et objets incorporés |
| Champs, signets et liens | VALIDATED | signets, hyperliens et champs REF |
| Robustesse | VALIDATED | archives malformées, pièces absentes et document vide |

## Dernière validation

Commande:

```text
.venv/bin/python -m pytest tests/test_extraction_docx.py -q
```

Résultat: `24 passed`.
