# Spécification DOCX

## Périmètre

`DocxExtractor` reste implémenté dans `app/modules/extraction/extractors.py`.
Il utilise les pièces OOXML du package DOCX et retourne une
`DocumentRepresentation` compatible avec le pipeline Preparation.

## Exigences

1. Reconstruire le texte, les titres, les sections, l'ordre et les relations.
2. Reconnaître les grilles de tableaux, les cellules fusionnées et les tableaux imbriqués.
3. Résoudre les numérotations Word et conserver les listes imbriquées.
4. Conserver les images, relations, dimensions, textes alternatifs et légendes.
5. Conserver la provenance de chaque partie OOXML et ses chemins source.
6. Extraire séparément les en-têtes, pieds de page, notes et commentaires.
7. Conserver les propriétés de mise en forme sans modifier artificiellement le texte.
8. Conserver les modifications suivies, sans afficher les suppressions comme texte final.
9. Référencer les graphiques, objets SmartArt et objets incorporés réellement lus.
10. Conserver les champs, signets, références croisées et hyperliens.
11. Dégrader explicitement les parties manquantes ou illisibles.

## Critères de validation

- Tests reproductibles à partir de packages OOXML minimaux.
- Aucun OCR ou interprétation artificielle non prouvé.
- Erreurs explicites pour archive invalide, partie principale absente ou document vide.
- Le gestionnaire d'extraction doit utiliser l'extension DOCX normalement.
