# Audit DOCX

## État vérifié

Les fonctionnalités présentes dans `DocxExtractor` ont été vérifiées contre
`tests/test_extraction_docx.py`.

## Défauts corrigés pendant la reprise

- Correction de l'import des tests: `ExtractionManager` est désormais importé
  depuis le paquet `app.modules.extraction`, conformément à son contrat public.
- Correction des transitions de listes: les éléments ouverts ne sont plus
  fermés deux fois.
- Ajout du traitement des numéros inconnus sans création artificielle de liste.
- Ajout du texte direct des cellules OOXML sans paragraphe explicite.
- Correction du parentage des images situées dans une cellule.
- Correction de l'identifiant `paraId`.
- Correction de l'héritage des propriétés de caractère des styles.
- Correction du nom de série des données de graphiques.
- Correction de la résolution des relations hypertexte externes.
- Correction de l'instruction `REF` à travers les événements `fldChar`.
- Ajout de la provenance DOCX sur l'élément racine documentaire.

## Points confirmés

La suite DOCX confirme les tables, les listes, les images, les notes, les
commentaires, les graphiques, les objets incorporés, les champs, les signets,
les liens, la robustesse et le contrat du gestionnaire d'extraction.
