# Universal RAG Engine — Suivi d'audit du module Preparation

**Version :** 0.1
**Statut :** EN COURS — audit documentaire, aucune correction appliquée
**Date :** 2026-11-25
**Périmètre :** `app/modules/preparation/` et ses tests
**Branche observée :** `main` (worktree ; le dossier `app/modules/preparation/` et les tests associés ne sont pas encore suivis par Git)

---

# 1. Objet et méthode

Ce document constitue le registre central de suivi de l'audit du module **Preparation**. Il ne remplace ni le `DECISION_LOG.md`, ni les spécifications validées : il consigne les constats, les preuves et les points qui exigent une décision humaine.

## 1.1 Organisation documentaire vérifiée

Le dossier `docs/` contient :

- les spécifications numérotées `00_` à `15_` ;
- `DECISION_LOG.md`, `STATUS.md`, `DEPENDENCY_MAP.md` ;
- le sous-dossier `adr/`.

Aucun registre d'audit du module Preparation n'y figurait avant ce document. Le présent fichier est donc placé à la racine de `docs/`, au même niveau que les autres documents de gouvernance, et non dans la série des spécifications validées.

## 1.2 Règles appliquées

1. Le code réel a été lu avant toute conclusion.
2. Une hypothèse n'est pas enregistrée comme défaut confirmé.
3. Une anomalie n'est enregistrée qu'une seule fois ; les renvois sont explicites.
4. Les points déjà audités (Document Model, Document Analyzer) ne sont pas rouverts sans justification technique.
5. Les tests existants ont été inspectés statiquement. **Ils n'ont pas été exécutés pendant cette phase documentaire.**
6. Chaque constat renvoie à un fichier et à des lignes précises.
7. La checklist est mise à jour après chaque étape effectivement terminée.
8. Aucun travail n'est déclaré terminé sans preuve.

## 1.3 Limites explicites

- Les conclusions sont **statiques** (lecture du code et des tests).
- Aucun test n'a été lancé ; aucun comportement n'a été reproduit dynamiquement.
- Aucun code source, aucune dépendance et aucune architecture validée n'ont été modifiés.
- L'anomalie `AN-PREP-001` est démontrée par le chemin de code, mais n'a pas fait l'objet d'une reproduction exécutée.

## 1.4 Ordre suivi

1. Audit Cleaner — terminé (revue statique).
2. Audit Normalizer — terminé (revue statique).
3. Audit Validator — terminé (revue statique).
4. Audit Manager — terminé (revue statique).
5. Audit transversal — terminé (revue statique).
6. Consolidation des écarts — terminée.
7. Plan correctif global — préparé, non exécuté.

---

# 2. Checklist générale (A)

## 2.1 Composants examinés

| Composant | Fichier | État de l'audit | Suite |
|---|---|---|---|
| Document Model | `document_model.py` | Premier audit antérieur ; non rouvert. Contrôles croisés effectués pour les besoins du Cleaner, du Normalizer et du Validator. | Aucune nouvelle anomalie enregistrée. |
| Document Analyzer | `document_analyzer.py` | Premier audit antérieur ; non rouvert. Contrôles croisés sur la validation de représentation, la détection de tableaux et les tokens sensibles. | Un point de contrat inter-composants est enregistré sous `AN-PREP-002`. |
| Cleaner | `format_cleaner.py` | Audit finalisé. | Anomalies `AN-PREP-001` à `AN-PREP-004`. |
| Normalizer | `text_normalizer.py` | Audit finalisé. | Anomalies `AN-PREP-005` à `AN-PREP-007`. |
| Validator | `quality_validator.py` | Audit finalisé. | Anomalies `AN-PREP-008` à `AN-PREP-010`, `AN-PREP-013`. |
| Manager | `manager.py` | Audit finalisé. | Anomalies `AN-PREP-011` (avec le transversal). |
| Transversal | ensemble du module | Audit finalisé. | Anomalies `AN-PREP-012`, `AN-PREP-014`, `AN-PREP-015`. |

## 2.2 Responsabilités vérifiées

| Composant | Responsabilité attendue | Vérification |
|---|---|---|
| Cleaner | Identifier et classer les artefacts par format ; ne supprimer que ce qui est confirmé ; conserver une trace réversible ; permettre l'extension par stratégie. | Confirmée dans l'ensemble. Les stratégies PDF, DOCX et TXT sont séparées et enregistrables (`format_cleaner.py:740-806`). |
| Normalizer | Harmoniser Unicode et les fins de ligne, normaliser les séparateurs d'espace, retirer prudemment les espaces finaux, enregistrer chaque transformation. | Confirmée, avec les réserves `AN-PREP-005` à `AN-PREP-007`. |
| Validator | Rejouer les transformations, vérifier l'autorisation des règles, préserver la structure et les valeurs sensibles, bloquer le vide et l'illisible. | Confirmée, avec les réserves `AN-PREP-008` à `AN-PREP-010` et `AN-PREP-013`. |
| Manager | Ordonner analyse → nettoyage → normalisation → validation ; conserver l'original et les états intermédiaires ; exposer les versions ; permettre le retraitement. | Confirmée, avec la réserve `AN-PREP-011`. |
| Document Model | Fournir les représentations immuables, les bornes, la provenance et les enregistrements de transformation. | Non rouvert ; contrôles croisés cohérents. |
| Document Analyzer | Produire la représentation structurée, les statistiques et les anomalies. | Non rouvert ; contrôles croisés cohérents, hors point de contrat `AN-PREP-002`. |

## 2.3 Fonctions examinées

| Composant | Fonctions / classes examinées |
|---|---|
| Cleaner | `FormatCleaner.__init__`, `register`, `_format_key`, `clean` ; `_TextStrategy.clean` ; `_PdfStrategy.clean`, `_line_candidates`, `_edge_occurrences`, `_metadata_confirmed_elements`, `_explicit_metadata_groups` ; `_DocxStrategy.clean` ; `_apply_change`, `_soft_hyphen_findings`, `_remove_confirmed_soft_hyphens`, `_repeated_line_occurrences` (`format_cleaner.py:28-806`). |
| Normalizer | `TextNormalizer.normalize`, `_apply`, `_remove_safe_trailing_spaces` (`text_normalizer.py:30-178`). |
| Validator | `QualityValidator.validate`, `_rule_is_authorized`, `_expected_normalizer_output`, `_remove_safe_trailing_spaces`, `_all_edits_confirmed`, `_same_structure`, `_structure_signature`, `_structure_differences`, `_unreadable_count` (`quality_validator.py:51-529`). |
| Manager | `PreparationManager.__init__`, `prepare`, `reprocess` ; `PreparationResult`, `PreparationRejectedError` (`manager.py:24-153`). |
| Document Model | `DocumentElement`, `DocumentRepresentation`, `Provenance`, `ArtifactFinding`, `TextEdit`, `TransformationRecord`, `create_transformation_record`, `replay_transformation`, `annotate_transformation`, `source_span_for_range`, `map_position`, `update_document_after_transformation` (`document_model.py:37-459`). Contrôle croisé uniquement. |
| Document Analyzer | `DocumentAnalyzer.analyze`, `_from_plain_text`, `_table_run`, `_cell_ranges`, `_validate_representation`, `extract_sensitive_tokens` (`document_analyzer.py:76-1025`). Contrôle croisé uniquement. |

## 2.4 Tests examinés

| Fichier | Tests | Références |
|---|---|---|
| `tests/test_format_cleaner.py` | 7 tests : bords de page PDF, en-têtes explicites, ligne répétée dans le corps, marqueurs DOCX, traits conditionnels, BOM TXT, stratégies enregistrées. | lignes 18, 37, 90, 104, 126, 141, 160 |
| `tests/test_text_normalizer.py` | 4 tests : espaces insécables et tabulations, dates/dosages, transformations réversibles, espacement de tableau. | lignes 6, 36, 49, 65 |
| `tests/test_quality_validator.py` | 7 tests : relecture, changement non déclaré, normalisation sémantiquement fausse, suppressions non confirmées, structure, contenu vide/illisible, relations de tableau. | lignes 33, 53, 85, 106, 150, 172, 196 |
| `tests/test_preparation_manager.py` | 5 tests : conservation des états, PDF non métadonné, provenance PDF explicite et retraitement, structure DOCX, rejet du vide/illisible. | lignes 20, 53, 72, 158, 175 |
| `tests/test_document_analyzer.py` | 7 tests : titres, faux titres, lignes enveloppées, saut de page, tableaux, listes imbriquées, extraction enrichie. | lignes 19, 40, 55, 67, 87, 115, 142 |

## 2.5 Travaux restants

| ID | Travail restant | Dépend de |
|---|---|---|
| T-01 | Trancher les questions humaines `Q-01` à `Q-06`. | Décision humaine |
| T-02 | Établir une spécification validée des règles de nettoyage et de normalisation par format. | `Q-05` |
| T-03 | Exécuter le plan correctif du §7 dans l'ordre Cleaner → Normalizer → Validator → Manager → Transversal. | `T-01`, `T-02` |
| T-04 | Compléter la couverture de tests listée au §6. | `T-03` |
| T-05 | Réauditer les composants après correction et mettre à jour les statuts des anomalies. | `T-03`, `T-04` |

---

# 3. Registre des anomalies (B)

Statuts autorisés : **À examiner**, **Confirmé**, **Rejeté**, **Résolu**.
Les gravités sont estimées, pas mesurées.

## 3.1 Cleaner

### AN-PREP-001 — Suppression possible de caractères par double prise en compte de plages PDF

- **Composant :** Cleaner / `_PdfStrategy.clean`.
- **Fichier et fonction :** `app/modules/preparation/format_cleaner.py:453-456`, `:542-546`, `:581-589`.
- **Description :** `confirmed_spans` est une liste de triplets alimentée sans déduplication ni contrôle de chevauchement, puis parcourue en ordre décroissant pour retirer chaque plage par découpage de chaîne.
- **Comportement constaté :** si deux éléments explicites de même rôle et de même page couvrent exactement la même plage, ou si des plages se chevauchent, la même plage est retirée deux fois ; le second découpage retire alors un caractère supplémentaire situé après la plage initiale.
- **Comportement attendu :** dédupliquer et fusionner les plages avant suppression, puis vérifier qu'aucune plage ne se chevauche ; la suppression doit être exactement égale à l'union des plages confirmées.
- **Gravité estimée :** moyenne ; impact élevé si le cas se produit (perte silencieuse de contenu). Le déclencheur dépend de la provenance d'extraction fournie.
- **Preuve technique :** `confirmed_spans.extend(...)` aux lignes 453-456 et 542-546 ; boucle `for start, end, _ in sorted(confirmed_spans, ...)` puis `after = after[:start] + after[end:]` aux lignes 581-589 ; aucun `set`, aucune vérification `start < previous_end`.
- **Statut :** Confirmé.

### AN-PREP-002 — Normalisation des alias de format non partagée entre Cleaner et Analyzer

- **Composant :** Cleaner + Document Analyzer / `FormatCleaner._format_key`, `DocumentAnalyzer._table_run`, `DocumentAnalyzer._cell_ranges`, `PreparationManager.prepare`.
- **Fichier et fonction :** `format_cleaner.py:743-768` ; `document_analyzer.py:539-545`, `:772-780` ; `manager.py:90-93`.
- **Description :** le Cleaner normalise les alias (`application/pdf`, MIME DOCX, `text/plain`, suppression des points initiaux), mais l'Analyzer compare le format brut à un ensemble fermé (`docx`, MIME DOCX). Le Manager transmet le format brut à l'Analyzer puis au Cleaner.
- **Comportement constaté :** avec `document_format=".docx"`, le Cleaner utilise bien la stratégie DOCX et convertit `\x07` en tabulation, mais l'Analyzer n'a pas reconnu `\x07` comme séparateur de cellules lors de l'analyse initiale. Le tableau n'est donc pas détecté et la structure préparée reste celle d'un paragraphe. Le cas est silencieux.
- **Comportement attendu :** une seule normalisation de clé de format, effectuée à la frontière du module et réutilisée par l'Analyzer, le Cleaner et le Manager.
- **Gravité estimée :** moyenne.
- **Preuve technique :** `_FORMAT_ALIASES` et `value.lstrip(".")` (`format_cleaner.py:743-768`) ; comparaison `source_format.strip().lower() in {"docx", "application/vnd..."}` (`document_analyzer.py:539-545`, `:772-780`) ; passage du format brut (`manager.py:90-93`, `:105-108`). Aucun test n'exerce `.docx` ni `.pdf` avec point initial.
- **Statut :** Confirmé.

### AN-PREP-003 — Le Cleaner accepte une représentation non validée et absorbe une partie de l'orchestration

- **Composant :** Cleaner / `FormatCleaner.clean`.
- **Fichier et fonction :** `format_cleaner.py:784-798` ; validation de référence `document_analyzer.py:981-1016`.
- **Description :** `FormatCleaner.clean` accepte soit une chaîne, qu'il analyse lui-même avec `DocumentAnalyzer`, soit un `DocumentRepresentation`, qu'il transmet directement à la stratégie sans validation structurelle. Il ne vérifie que le type et la présence d'un texte.
- **Comportement constaté :** une représentation avec des relations parent/enfant asymétriques, des contenus incohérents avec leurs bornes ou des bornes source invalides est acceptée par le Cleaner. Le Manager est protégé parce qu'il appelle `analyze()` avant le nettoyage (`manager.py:90-103`), mais l'appel direct au Cleaner ne l'est pas.
- **Comportement attendu :** le Cleaner reçoit une représentation déjà validée par le contrat du Manager ; s'il accepte une chaîne ou une représentation brute, il applique la même validation que `DocumentAnalyzer._validate_representation`. L'analyse de chaîne ne devrait pas être une responsabilité implicite du Cleaner.
- **Gravité estimée :** moyenne.
- **Preuve technique :** `isinstance(content, (str, DocumentRepresentation))` puis affectation directe (`format_cleaner.py:790-798`) ; absence d'appel à `_validate_representation` ; validation existante mais non invoquée (`document_analyzer.py:981-1016`).
- **Statut :** Confirmé.

### AN-PREP-004 — Politique incohérente des traits conditionnels entre TXT, PDF et DOCX

- **Composant :** Cleaner / `_TextStrategy.clean`, `_PdfStrategy.clean`, `_DocxStrategy.clean`, `_remove_confirmed_soft_hyphens`.
- **Fichier et fonction :** `format_cleaner.py:253-276`, `:128-167`, `:407-418`, `:615-626`.
- **Description :** en TXT, tout trait conditionnel (`\u00ad`) est classé `SUSPECTED_ARTIFACT` et conservé, y compris lorsqu'il est entouré de lettres. En PDF et en DOCX, un trait entouré de lettres est classé `CONFIRMED_ARTIFACT` et supprimé.
- **Comportement constaté :** le même indice contextuel (lettre avant et lettre après) conduit à deux décisions opposées selon le format.
- **Comportement attendu :** une politique unique et documentée, ou une justification explicite par format dans une spécification validée. La spécification `06_PIPELINE_INGESTION.md:275` renvoie précisément les règles par format à des spécifications d'extraction et de préparation, qui n'ont pas été identifiées à ce jour.
- **Gravité estimée :** moyenne.
- **Preuve technique :** branche TXT `elif character == "\u00ad"` avec classification `SUSPECTED_ARTIFACT` (`format_cleaner.py:253-276`) ; helper PDF/DOCX qui confirme puis retire (`format_cleaner.py:128-167`), appelé en `:407-418` et `:615-626`. Test TXT correspondant : `tests/test_format_cleaner.py:141-157`.
- **Statut :** À examiner (décision `Q-01`).

## 3.2 Normalizer

### AN-PREP-005 — Le chemin `str` du Normalizer perd le format source et contourne le contrat du Manager

- **Composant :** Normalizer / `TextNormalizer.normalize`.
- **Fichier et fonction :** `app/modules/preparation/text_normalizer.py:33-44`, `:112-130`.
- **Description :** lorsqu'il reçoit une chaîne, le Normalizer construit lui-même une représentation via `DocumentAnalyzer().analyze(content)`, sans transmettre de `source_format`. Le Manager, lui, transmet toujours un `DocumentRepresentation` déjà nettoyé (`manager.py:110`).
- **Comportement constaté :** le même contenu DOCX normalisé directement en chaîne et normalisé via une représentation `source_format="docx"` ne produit pas la même structure ni la même valeur de `TransformationRecord.format` : le premier chemin enregistre `"unknown"` et ne reconnaît pas les séparateurs `\x07`, le second les reconnaît.
- **Comportement attendu :** un contrat unique : soit le Normalizer exige une représentation validée, soit il accepte un `source_format` explicite et l'applique. Le chemin de production du Manager doit rester le chemin de référence.
- **Gravité estimée :** moyenne.
- **Preuve technique :** `DocumentAnalyzer().analyze(content)` sans `source_format` (`text_normalizer.py:37-38`) ; `document_format=document.source_format or "unknown"` (`:125`) ; le Manager passe une représentation (`manager.py:110`). Test existant limité au chemin `DocumentRepresentation` ou sans format (`tests/test_text_normalizer.py:6-80`).
- **Statut :** Confirmé.

### AN-PREP-006 — Branche morte dans le retrait des espaces finaux

- **Composant :** Normalizer / `_remove_safe_trailing_spaces`.
- **Fichier et fonction :** `app/modules/preparation/text_normalizer.py:174-178`.
- **Description :** les deux branches terminales renvoient exactement la même expression `"".join(chunks)` ; le test `text.endswith(("\n", "\r", "\f"))` n'a aucun effet observable.
- **Comportement constaté :** code mort, sans impact fonctionnel.
- **Comportement attendu :** supprimer la branche ou documenter une intention qui n'est pas implémentée.
- **Gravité estimée :** faible (hygiène de code).
- **Preuve technique :** `if not text.endswith(...): return "".join(chunks)` puis `return "".join(chunks)` (`text_normalizer.py:174-178`).
- **Statut :** Confirmé.

### AN-PREP-007 — Politique des séquences de trois espaces finaux ou plus non définie

- **Composant :** Normalizer / `_remove_safe_trailing_spaces`.
- **Fichier et fonction :** `app/modules/preparation/text_normalizer.py:143-171`.
- **Description :** la règle ne retire un espace final que si la séquence compte exactement un espace ASCII (`trailing == 1`). Toute séquence de deux espaces ou plus est conservée intégralement.
- **Comportement constaté :** une ligne terminée par trois espaces reste avec trois espaces, alors que la raison déclarée évoque la préservation des doubles espaces Markdown. Le comportement couvre donc aussi des séquences qui ne sont pas des sauts Markdown.
- **Comportement attendu :** définir la politique : soit seules les séquences de deux espaces sont protégées et les séquences plus longues sont ramenées à deux, soit toute séquence de deux espaces ou plus est conservée. La règle doit être explicite et testée.
- **Gravité estimée :** faible à moyenne (qualité de normalisation).
- **Preuve technique :** `trailing = len(body) - len(body.rstrip(" "))` puis `if trailing == 1 and not table_line: body = body[:-1]` (`text_normalizer.py:153`, `:169-170`). Test existant : `tests/test_text_normalizer.py:6-33` (deux espaces conservés), aucun test à trois espaces ou plus.
- **Statut :** À examiner (décision `Q-02`).

## 3.3 Validator

### AN-PREP-008 — Les problèmes qualité ne portent ni étape, ni règle, ni élément affecté

- **Composant :** Validator / `QualityIssue`, `QualityValidator.validate`.
- **Fichier et fonction :** `app/modules/preparation/quality_validator.py:29-32`, `:63-247`.
- **Description :** `QualityIssue` ne contient que `code`, `severity` et `message`. Aucun champ ne permet de rattacher l'erreur à une étape, une règle ou un élément documentaire.
- **Comportement constaté :** un rejet global expose des codes et des messages, mais les issues ne portent ni l'élément en échec ni la règle concernée. Seules les différences de structure sont listées à part dans `structure_differences`. Cela contredit l'exigence d'erreurs rattachables à l'étape et à l'élément (`docs/06_PIPELINE_INGESTION.md:405`) et l'exigence de rendre identifiables les éléments en échec (`:409`).
- **Comportement attendu :** ajouter au minimum `stage`, `rule_id` et une référence d'élément ou de plage source lorsque disponible.
- **Gravité estimée :** moyenne.
- **Preuve technique :** définition `QualityIssue` (`quality_validator.py:29-32`) ; les constructions d'issues ne renseignent que `code`, `severity`, `message` (par exemple `:90-110`, `:196-232`).
- **Statut :** Confirmé.

### AN-PREP-009 — Autorisation par sous-chaîne et confiance dans les artefacts fournis par l'appelant

- **Composant :** Validator / `_rule_is_authorized`, `_all_edits_confirmed`.
- **Fichier et fonction :** `app/modules/preparation/quality_validator.py:332-341`, `:402-434`.
- **Description :** pour `pdf.remove_confirmed_layout_lines`, le Validator exige que chaque édition soit confirmée, mais `_all_edits_confirmed` se contente de vérifier que `item.content` est une sous-chaîne de `edit.before`. Si `item.element_id` est `None`, aucune comparaison de position n'est exigée.
- **Comportement constaté :** un artefact confirmé dont le contenu est une sous-chaîne d'une édition peut autoriser cette édition, même si la position ou l'élément diffèrent. Le Validator ne vérifie pas non plus de façon indépendante que la plage supprimée est réellement un bord de page ou un en-tête/pied.
- **Comportement attendu :** comparer les plages exactes (ou une inclusion stricte avec positions), ne pas court-circuiter la vérification quand `element_id` est absent, et vérifier la sémantique de la règle indépendamment des artefacts déclarés.
- **Gravité estimée :** moyenne (défense en profondeur ; dans le Manager, les artefacts proviennent du Cleaner).
- **Preuve technique :** `pdf.remove_confirmed_layout_lines` (`quality_validator.py:332-341`) ; `item.content in edit.before` et `item.element_id is None or ...` (`:416-430`).
- **Statut :** Confirmé.

### AN-PREP-010 — `valid` ignore les avertissements, y compris les artefacts suspects conservés

- **Composant :** Validator / `QualityValidator.validate`.
- **Fichier et fonction :** `app/modules/preparation/quality_validator.py:218-235`.
- **Description :** `valid` ne devient faux que si une issue a la gravité `error`. Les avertissements `content_loss`, `content_added` et `suspected_artifacts_retained` n'empêchent pas l'acceptation.
- **Comportement constaté :** un contenu préparé contenant des artefacts suspects conservés peut être déclaré valide ; c'est le comportement attendu par `tests/test_preparation_manager.py:53-69`, mais la sémantique d'acceptation n'est pas spécifiée dans les documents validés.
- **Comportement attendu :** définir explicitement si `valid` signifie « aucune erreur » ou « aucune erreur et aucune suspicion non résolue ». Si les suspects peuvent être promus, la décision doit être documentée et traçable.
- **Gravité estimée :** moyenne (décision de qualité).
- **Preuve technique :** `valid=not any(issue.severity == "error" for issue in issues)` (`quality_validator.py:235`) ; avertissements aux lignes 196-232 ; test d'acceptation `tests/test_preparation_manager.py:53-69`.
- **Statut :** À examiner (décision `Q-03`).

### AN-PREP-013 — Le Validator dépend de l'heuristique de tokens sensibles de l'Analyzer

- **Composant :** Validator + Document Analyzer / import `extract_sensitive_tokens`.
- **Fichier et fonction :** `app/modules/preparation/quality_validator.py:6`, `:180-184` ; `document_analyzer.py:1019-1025`.
- **Description :** la vérification de préservation des valeurs sensibles importe directement l'extracteur heuristique de l'Analyzer. Ce n'est pas un contrat de données mais une fonction interne de composant.
- **Comportement constaté :** le Validator dépend de l'implémentation de l'Analyzer et de ses expressions régulières, alors que le contrat attendu est une comparaison de valeurs de référence.
- **Comportement attendu :** déplacer l'extraction des tokens sensibles dans un utilitaire partagé indépendant, ou exposer un contrat explicite `SensitiveValueExtractor`.
- **Gravité estimée :** faible.
- **Preuve technique :** `from app.modules.preparation.document_analyzer import extract_sensitive_tokens` (`quality_validator.py:6`) ; définition dans `document_analyzer.py:1019-1025` ; usage `extract_sensitive_tokens(original.text) == extract_sensitive_tokens(prepared.text)` (`quality_validator.py:180-184`).
- **Statut :** Confirmé.

## 3.4 Manager

### AN-PREP-011 — Traçabilité des versions incomplète et dupliquée

- **Composant :** Manager + Transversal / `PreparationManager.prepare`, `PreparationResult.component_versions`.
- **Fichier et fonction :** `manager.py:120-130` ; `format_cleaner.py:39`, `:741`, `:770-782` ; constantes de version des composants.
- **Description :** le résultat publie les versions des objets façade (`self.format_cleaner.VERSION`, etc.), mais pas la version effective d'une stratégie enregistrée. Par ailleurs, la version `2.0.0` est répétée dans au moins cinq constantes indépendantes.
- **Comportement constaté :** si une stratégie personnalisée est enregistrée via `FormatCleaner.register`, le résultat continue d'annoncer `format_cleaner: 2.0.0` et ne permet pas d'identifier la stratégie réellement utilisée. Les versions sont aujourd'hui alignées, mais rien ne garantit qu'elles le resteront.
- **Comportement attendu :** exposer un identifiant de jeu de règles (`rules_version`) et, pour chaque composant, la version effective de la stratégie ou de l'implémentation utilisée ; centraliser les constantes ou calculer une empreinte du jeu de règles. L'exigence de reproductibilité à partir de versions et configurations identifiées figure dans `docs/13_TESTS_ET_EVALUATION.md:75` et `:342`.
- **Gravité estimée :** moyenne.
- **Preuve technique :** `component_versions` construit à partir des façades (`manager.py:120-126`) ; `FormatCleaningStrategy.VERSION` dans le protocole (`format_cleaner.py:38-39`) ; `register` ne remonte pas la version (`:770-782`) ; constantes `2.0.0` dans `document_analyzer.py:77`, `format_cleaner.py:185`, `:312`, `:613`, `:741`, `text_normalizer.py:31`, `quality_validator.py:52`, `manager.py:20`.
- **Statut :** Confirmé.

## 3.5 Transversal

### AN-PREP-012 — Règle d'espacement final dupliquée entre Normalizer et Validator

- **Composant :** Normalizer + Validator / `_remove_safe_trailing_spaces`, `_NONBREAKING_SPACES`.
- **Fichier et fonction :** `text_normalizer.py:17`, `:143-178` ; `quality_validator.py:25`, `:369-399`.
- **Description :** la même règle est implémentée deux fois, avec des noms de variables différents (`table_line` / `in_table`). L'ensemble des espaces insécables est également dupliqué.
- **Comportement constaté :** les deux implémentations sont équivalentes aujourd'hui, mais toute correction future devra être appliquée deux fois ; une divergence rendrait le Validator incapable de reconnaître la sortie du Normalizer.
- **Comportement attendu :** une implémentation partagée unique, utilisée par le Normalizer et par le Validator.
- **Gravité estimée :** faible.
- **Preuve technique :** `text_normalizer.py:17` et `quality_validator.py:25` ; comparaison des corps `text_normalizer.py:143-178` et `quality_validator.py:369-399`.
- **Statut :** Confirmé.

### AN-PREP-014 — Écart de gouvernance : règles de nettoyage par format sans spécification validée identifiable

- **Composant :** Gouvernance / Cleaner et Normalizer.
- **Fichier et fonction :** stratégies `_TextStrategy`, `_PdfStrategy`, `_DocxStrategy` et règles de normalisation.
- **Description :** le code implémente des règles détaillées et versionnées par format, alors que `docs/06_PIPELINE_INGESTION.md:275` indique que ces règles « seront définies dans les spécifications d'extraction et de préparation ». Aucun document de ce type n'a été identifié dans `docs/`.
- **Comportement constaté :** les choix de suppression (BOM, traits conditionnels, lignes de bord, contrôles XML) ne sont pas rattachés à une spécification validée identifiable. Cela contraste avec `DEC-007` (`docs/DECISION_LOG.md:179`) et avec les règles de gouvernance de `docs/STATUS.md`.
- **Comportement attendu :** établir une spécification des règles par format, la valider, puis y rattacher chaque `rule_id`, chaque classification et chaque version de stratégie. En attendant, ne pas étendre les règles par format sans décision.
- **Gravité estimée :** élevée (conditionne la suite de l'audit et les corrections).
- **Preuve technique :** `docs/06_PIPELINE_INGESTION.md:273-275` ; `docs/DECISION_LOG.md:179-201` ; absence de document de règles par format dans `docs/` (vérification de l'arborescence) ; règles codées dans `format_cleaner.py:184-737`.
- **Statut :** À examiner (décision `Q-05`).

### AN-PREP-015 — Couverture de tests insuffisante sur les cas limites identifiés

- **Composant :** Transversal / tests du module Preparation.
- **Fichier et fonction :** `tests/test_format_cleaner.py`, `tests/test_text_normalizer.py`, `tests/test_quality_validator.py`, `tests/test_preparation_manager.py`.
- **Description :** les tests couvrent les parcours nominaux et plusieurs garde-fous, mais aucun test n'exerce les cas qui déclenchent ou vérifient les anomalies ci-dessus.
- **Comportement constaté :** absence de tests pour : alias `.docx`/`.pdf` avec point initial ; représentation malformée passée directement au Cleaner ; doublons ou chevauchements de plages confirmées PDF ; chemin `str` du Normalizer avec format DOCX ; trois espaces finaux ou plus ; version d'une stratégie personnalisée dans le résultat ; autorisation d'une édition par sous-chaîne ou avec `element_id=None` ; attribution étape/élément des `QualityIssue`.
- **Comportement attendu :** ajouter un test de régression par comportement corrigé, plus des tests de contrat sur les frontières Manager/Cleaner/Normalizer/Validator.
- **Gravité estimée :** moyenne (risque de régression).
- **Preuve technique :** liste des tests au §2.4 ; aucun nom de test ne référence ces cas. Les tests existants du Cleaner s'arrêtent à `tests/test_format_cleaner.py:160-173` (stratégies enregistrées) sans exercer d'alias avec point.
- **Statut :** Confirmé.

---

# 4. Hypothèses examinées et rejetées

| ID | Hypothèse | Motif du rejet | Preuve |
|---|---|---|---|
| REJ-PREP-001 | Le Cleaner PDF supprime des en-têtes sur simple répétition. | Faux : la suppression exige une provenance explicite (`artifact_role` header/footer, `page_number`, reconnaissance explicite) et au moins deux pages distinctes. Le test vérifie la conservation sans métadonnées. | `format_cleaner.py:350-372`, `:445-456` ; `tests/test_format_cleaner.py:18-35`, `:90-102` |
| REJ-PREP-002 | Le Validator ne rejoue pas réellement les transformations. | Faux : `replay_transformation` reconstruit la sortie et le Validator compare texte et structure attendus. | `quality_validator.py:115-140` ; `document_model.py:261-296` ; `tests/test_quality_validator.py:33-51` |
| REJ-PREP-003 | L'Analyzer réécrit les métadonnées d'une extraction enrichie. | Faux : une représentation déjà structurée est retournée telle quelle et validée. | `document_analyzer.py:79-100`, `:981-1016` ; `tests/test_document_analyzer.py:142-190` |

---

# 5. Registre des décisions (C)

## 5.1 Décisions architecturales déjà validées

| Référence | Décision | Incidence sur l'audit |
|---|---|---|
| `DEC-001` (`docs/DECISION_LOG.md:38`) | Indépendance métier. | Interdit toute règle métier dans le cœur Preparation. Aucune n'a été relevée. |
| `DEC-002` (`docs/DECISION_LOG.md:60`) | Indépendance des applications clientes. | Les contrats du module ne doivent pas dépendre d'un client. Aucune dépendance cliente relevée. |
| `DEC-004` (`docs/DECISION_LOG.md:107`) | Indépendance des fournisseurs. | Le Cleaner ne doit pas dépendre d'un fournisseur d'extraction. Les métadonnées sont reçues via `Provenance` ; point de vigilance `AN-PREP-014`. |
| `DEC-005` (`docs/DECISION_LOG.md:131`) | Traçabilité des réponses. | Justifie la conservation des transformations et des provenances ; renforce `AN-PREP-008` et `AN-PREP-011`. |
| `DEC-007` (`docs/DECISION_LOG.md:179`) | Documentation avant développement. | Les règles par format devraient être spécifiées et validées avant extension ; écart `AN-PREP-014`. |
| `docs/03_ARCHITECTURE_MODULAIRE.md:33` | P1 — Responsabilité unique. | Justifie le découpage Manager / Cleaner / Normalizer / Validator ; point de vigilance `AN-PREP-003`. |
| `docs/03_ARCHITECTURE_MODULAIRE.md:43` | P3 — Faible couplage. | Justifie `AN-PREP-013` (Validator → Analyzer). |
| `docs/03_ARCHITECTURE_MODULAIRE.md:69` | P9 — Testabilité. | Justifie les tests de contrat manquants (`AN-PREP-015`). |
| `docs/03_ARCHITECTURE_MODULAIRE.md:805` | R8 — Orchestration sans appropriation. | Le Manager orchestre ; le Cleaner ne devrait pas analyser une chaîne (`AN-PREP-003`). |
| `docs/03_ARCHITECTURE_MODULAIRE.md:809` | R9 — Interfaces explicites. | Justifie les contrats de format et de validation (`AN-PREP-002`, `AN-PREP-005`). |
| `docs/06_PIPELINE_INGESTION.md:273-275` | La normalisation préserve l'interprétation et la provenance ; les règles par format restent à définir. | Justifie `AN-PREP-004`, `AN-PREP-014`, `Q-01`, `Q-05`. |
| `docs/13_TESTS_ET_EVALUATION.md:75`, `:342` | Résultats interprétables et reproductibles à partir de versions identifiées. | Justifie `AN-PREP-011`. |

## 5.2 Exigences existantes

| ID | Exigence | Source |
|---|---|---|
| E-01 | La normalisation doit préserver les informations nécessaires à l'interprétation et à la provenance ; elle ne doit pas supprimer silencieusement des informations nécessaires. | `docs/06_PIPELINE_INGESTION.md:269-275` |
| E-02 | Une erreur doit être rattachable à l'étape et à l'élément affecté ; une erreur sur un élément ne doit pas nécessairement bloquer les autres, et le résultat global doit rendre les échecs identifiables. | `docs/06_PIPELINE_INGESTION.md:401-409` |
| E-03 | Les résultats doivent être interprétables et, lorsque nécessaire, reproductibles à partir de versions et configurations identifiées. | `docs/13_TESTS_ET_EVALUATION.md:75`, `:316-342` |
| E-04 | Chaque module possède une responsabilité fonctionnelle identifiable ; un orchestrateur coordonne sans absorber les règles métier. | `docs/03_ARCHITECTURE_MODULAIRE.md:33-41`, `:805-808` |
| E-05 | Chaque module doit posséder des tests adaptés : unitaires, contrat, intégration, sécurité, résilience, bout en bout selon le cas. | `docs/03_ARCHITECTURE_MODULAIRE.md:1050-1077` |
| E-06 | Les règles de nettoyage, de préservation de structure et de normalisation propres aux formats doivent être définies dans des spécifications dédiées. | `docs/06_PIPELINE_INGESTION.md:275` |

## 5.3 Propositions d'amélioration

Ces propositions ne sont pas validées ; elles préparent le plan correctif.

| ID | Proposition | Anomalies concernées |
|---|---|---|
| P-01 | Normaliser la clé de format une seule fois à la frontière du module et la réutiliser partout. | `AN-PREP-002`, `AN-PREP-005` |
| P-02 | Extraire les règles d'espacement (`_remove_safe_trailing_spaces`, espaces insécables) dans un utilitaire partagé unique. | `AN-PREP-012` |
| P-03 | Enrichir `QualityIssue` avec `stage`, `rule_id`, `element_id` et une plage source optionnelle. | `AN-PREP-008` |
| P-04 | Remplacer l'autorisation par sous-chaîne par une comparaison de plages exactes et vérifier la sémantique des règles indépendamment des artefacts déclarés. | `AN-PREP-009` |
| P-05 | Publier un identifiant de jeu de règles et les versions effectives des stratégies dans `PreparationResult`. | `AN-PREP-011` |
| P-06 | Dédupliquer, fusionner et vérifier le non-chevauchement des plages confirmées avant toute suppression. | `AN-PREP-001` |
| P-07 | Formaliser et valider une politique par format pour les traits conditionnels, le BOM, les contrôles et les espaces finaux. | `AN-PREP-004`, `AN-PREP-007`, `AN-PREP-014` |
| P-08 | Exiger une représentation validée par le Manager, ou appliquer la validation de l'Analyzer dans le Cleaner si le chemin direct est conservé. | `AN-PREP-003` |
| P-09 | Ajouter les tests de régression et de contrat listés dans `AN-PREP-015`. | `AN-PREP-015` |
| P-10 | Définir la sémantique d'acceptation des avertissements et des artefacts suspects. | `AN-PREP-010` |
| P-11 | Extraire l'extracteur de tokens sensibles dans un utilitaire indépendant ou derrière un contrat explicite. | `AN-PREP-013` |

## 5.4 Questions nécessitant une décision humaine

| ID | Question | Options identifiées | Impact |
|---|---|---|---|
| Q-01 | Faut-il supprimer les traits conditionnels entourés de lettres en TXT comme en PDF/DOCX ? | (a) aligner TXT sur PDF/DOCX ; (b) cesser de les supprimer partout ; (c) maintenir une différence justifiée par format. | `AN-PREP-004`, spécification par format |
| Q-02 | Que faire des séquences de trois espaces finaux ou plus ? | (a) les conserver ; (b) les ramener à deux (saut Markdown) ; (c) les supprimer hors tableaux. | `AN-PREP-007` |
| Q-03 | `valid` signifie-t-il « aucune erreur » ou « aucune erreur et aucune suspicion non résolue » ? | (a) statu quo ; (b) introduire un statut `valid_with_warnings` ; (c) bloquer les suspects. | `AN-PREP-010`, promotion des contenus |
| Q-04 | Le rejet doit-il rester global au document ou devenir partiel par élément ? | (a) rejet global ; (b) résultat partiel avec éléments en échec. | `AN-PREP-008`, E-02 |
| Q-05 | Faut-il geler les évolutions du Cleaner jusqu'à validation d'une spécification des règles par format ? | (a) oui ; (b) non, avec dérogation documentée. | `AN-PREP-014`, DEC-007 |
| Q-06 | Le Cleaner doit-il accepter une chaîne brute ? | (a) non, contrat `DocumentRepresentation` uniquement ; (b) oui, avec analyse et validation explicites. | `AN-PREP-003` |

---

# 6. Couverture des tests et manques

## 6.1 Couverture actuelle par responsabilité

| Responsabilité | Tests existants | Appréciation |
|---|---|---|
| Classification et suppression des artefacts PDF/DOCX/TXT | `tests/test_format_cleaner.py:18-173` | Bonne couverture des décisions principales ; les cas de doublons et d'alias manquent. |
| Stratégies enregistrables | `tests/test_format_cleaner.py:160-173` | Enregistrement couvert ; version de stratégie non transmise au résultat. |
| Normalisation Unicode, fins de ligne, espaces | `tests/test_text_normalizer.py:6-71` | Bonne couverture ; chemin `str` et séquences de trois espaces ou plus non couverts. |
| Relecture et autorisation des transformations | `tests/test_quality_validator.py:33-148` | Bonne couverture des cas nominaux et de plusieurs rejets ; sous-chaîne et `element_id=None` non couverts. |
| Préservation de structure et valeurs sensibles | `tests/test_quality_validator.py:150-190` | Couverture correcte ; attribution des issues non testée. |
| Orchestration et conservation des états | `tests/test_preparation_manager.py:20-189` | Bonne couverture ; alias de format et versions personnalisées non couverts. |
| Analyse structurelle | `tests/test_document_analyzer.py:19-190` | Couverture issue du premier audit ; non rouverte. |

## 6.2 Manques de couverture

| ID | Manque | Anomalie liée |
|---|---|---|
| G-01 | Alias de format avec point initial (`.docx`, `.pdf`, `.txt`) et MIME dans le Manager. | `AN-PREP-002` |
| G-02 | Représentation malformée passée directement au Cleaner. | `AN-PREP-003` |
| G-03 | Doublons et chevauchements de plages confirmées PDF. | `AN-PREP-001` |
| G-04 | Normalizer appelé avec une chaîne et un format source DOCX. | `AN-PREP-005` |
| G-05 | Séquences de trois espaces finaux ou plus. | `AN-PREP-007` |
| G-06 | Stratégie personnalisée et version effective dans `PreparationResult`. | `AN-PREP-011` |
| G-07 | Autorisation d'une édition par sous-chaîne ou avec `element_id=None`. | `AN-PREP-009` |
| G-08 | Attribution étape/règle/élément des `QualityIssue`. | `AN-PREP-008` |
| G-09 | Sémantique d'acceptation des avertissements et des suspects. | `AN-PREP-010` |
| G-10 | Contrat partagé de clé de format et de règle d'espacement. | `AN-PREP-002`, `AN-PREP-012` |

---

# 7. Plan correctif global préparé (non exécuté)

**Aucune action de ce plan n'a été réalisée.** Il est proposé pour la phase suivante, après décisions humaines.

## 7.1 Prérequis

1. Trancher `Q-01` à `Q-06`.
2. Valider la spécification des règles par format (`E-06`, `AN-PREP-014`).
3. Confirmer que la correction peut modifier le code du module sans modifier l'architecture validée.

## 7.2 Phase 1 — Cleaner

| Action | Anomalies | Fichiers pressentis | Vérification attendue |
|---|---|---|---|
| P-06 : dédupliquer, fusionner et contrôler le non-chevauchement des plages confirmées avant suppression. | `AN-PREP-001` | `format_cleaner.py:453-456`, `:542-546`, `:581-589` | Test de régression avec deux éléments de même plage ; vérification que le texte suivant est intact. |
| P-01 : centraliser la normalisation de clé de format et la réutiliser dans l'Analyzer et le Manager. | `AN-PREP-002` | `format_cleaner.py:743-768` ; `document_analyzer.py:539-545`, `:772-780` ; `manager.py:90-108` | Test `.docx` avec `\x07` : tableau détecté de façon identique dans les analyses initiale et préparée. |
| P-08 : imposer une représentation validée ou valider explicitement dans le Cleaner. | `AN-PREP-003` | `format_cleaner.py:784-806` | Test d'une représentation malformée : rejet explicite. |
| P-07 : appliquer la politique par format retenue pour les traits conditionnels et le BOM. | `AN-PREP-004` | `format_cleaner.py:128-167`, `:184-310`, `:407-418`, `:615-626` | Tests croisés TXT/PDF/DOCX sur les mêmes entrées. |

**Critère de sortie :** aucune perte de contenu non déclarée ; alias de format cohérents ; représentation invalide rejetée ; politique par format testée.

## 7.3 Phase 2 — Normalizer

| Action | Anomalies | Fichiers pressentis | Vérification attendue |
|---|---|---|---|
| P-01 : exiger un format explicite ou une représentation validée. | `AN-PREP-005` | `text_normalizer.py:33-44` | Test du chemin `str` avec format DOCX : même résultat que le chemin `DocumentRepresentation`. |
| P-02 : extraire la règle d'espacement dans un utilitaire partagé. | `AN-PREP-012` | `text_normalizer.py:143-178` ; `quality_validator.py:369-399` | Tests du Normalizer et du Validator sur les mêmes entrées. |
| P-07 : appliquer la politique des espaces finaux retenue. | `AN-PREP-007` | `text_normalizer.py:143-171` | Tests à un, deux, trois espaces et plus, hors tableaux et en tableaux. |
| Supprimer la branche morte. | `AN-PREP-006` | `text_normalizer.py:174-178` | Revue de code ; tests existants inchangés. |

**Critère de sortie :** un seul chemin de normalisation de référence ; aucune divergence Normalizer/Validator ; politique d'espaces testée.

## 7.4 Phase 3 — Validator

| Action | Anomalies | Fichiers pressentis | Vérification attendue |
|---|---|---|---|
| P-03 : ajouter étape, règle et élément aux issues. | `AN-PREP-008` | `quality_validator.py:29-32`, constructions d'issues | Tests vérifiant l'attribution sur un rejet ciblé. |
| P-04 : comparer les plages exactes et vérifier la sémantique de la règle. | `AN-PREP-009` | `quality_validator.py:332-341`, `:402-434` | Test d'un artefact confirmé de même contenu mais de position différente : rejet. |
| P-10 : formaliser la sémantique des avertissements. | `AN-PREP-010` | `quality_validator.py:218-235` | Test du statut retenu pour les suspects et les pertes déclarées. |
| P-11 : utiliser l'utilitaire de tokens sensibles partagé. | `AN-PREP-013` | `quality_validator.py:6` ; `document_analyzer.py:1019-1025` | Test de non-régression des valeurs sensibles. |

**Critère de sortie :** chaque issue est attribuable ; aucune autorisation par simple sous-chaîne ; sémantique d'acceptation explicite.

## 7.5 Phase 4 — Manager

| Action | Anomalies | Fichiers pressentis | Vérification attendue |
|---|---|---|---|
| P-05 : publier le jeu de règles et les versions effectives. | `AN-PREP-011` | `manager.py:120-130` ; `format_cleaner.py:38-39`, `:770-782` | Test avec une stratégie personnalisée : version visible dans le résultat. |
| P-08 : clarifier le contrat d'entrée et le rôle de validation. | `AN-PREP-003` | `manager.py:90-108` | Test de bout en bout avec représentation enrichie. |

**Critère de sortie :** résultat reproductible à partir des versions publiées ; contrat d'entrée unique.

## 7.6 Phase 5 — Transversal et tests

| Action | Anomalies | Fichiers pressentis | Vérification attendue |
|---|---|---|---|
| P-09 : ajouter les tests G-01 à G-10. | `AN-PREP-015` | `tests/test_format_cleaner.py`, `tests/test_text_normalizer.py`, `tests/test_quality_validator.py`, `tests/test_preparation_manager.py` | Tous les tests passent ; chaque anomalie confirmée possède au moins un test de régression. |
| P-07 / P-05 : rattacher chaque `rule_id` à la spécification validée et au jeu de règles. | `AN-PREP-014`, `AN-PREP-011` | spécification par format ; `format_cleaner.py`, `text_normalizer.py` | Table de correspondance règle → spécification → test. |
| Mettre à jour le présent registre. | Toutes | ce document | Statuts passés à `Résolu` avec preuve d'exécution. |

**Critère de sortie :** couverture des cas limites ; traçabilité règle/spécification/test ; audit de clôture.

## 7.7 Ordre et dépendances

1. Décisions `Q-01` à `Q-06` et spécification par format.
2. Phase 1 Cleaner.
3. Phase 2 Normalizer.
4. Phase 3 Validator.
5. Phase 4 Manager.
6. Phase 5 Transversal et tests.

Cet ordre respecte l'ordre d'audit imposé et évite de figer des tests sur des règles non décidées.

---

# 8. Journal de mise à jour

| Date | Étape | Résultat | Preuve |
|---|---|---|---|
| 2026-11-25 | Création du registre | Checklist initiale, périmètre et méthode consignés. | Ce document, §1-2 |
| 2026-11-25 | Audit Cleaner | 4 constats enregistrés (`AN-PREP-001` à `AN-PREP-004`) ; 1 hypothèse rejetée (`REJ-PREP-001`). | Revue statique de `format_cleaner.py` et `tests/test_format_cleaner.py` |
| 2026-11-25 | Audit Normalizer | 3 constats enregistrés (`AN-PREP-005` à `AN-PREP-007`). | Revue statique de `text_normalizer.py` et `tests/test_text_normalizer.py` |
| 2026-11-25 | Audit Validator | 4 constats enregistrés (`AN-PREP-008`, `AN-PREP-009`, `AN-PREP-010`, `AN-PREP-013`) ; 1 hypothèse rejetée (`REJ-PREP-002`). | Revue statique de `quality_validator.py` et `tests/test_quality_validator.py` |
| 2026-11-25 | Audit Manager | 1 constat enregistré (`AN-PREP-011`) ; 1 hypothèse rejetée (`REJ-PREP-003`). | Revue statique de `manager.py` et `tests/test_preparation_manager.py` |
| 2026-11-25 | Audit transversal et consolidation | 3 constats enregistrés (`AN-PREP-012`, `AN-PREP-014`, `AN-PREP-015`) ; plan correctif préparé. | Ce document, §3.5, §5-7 |

**État final de cette phase :** audit statique consolidé ; aucune correction effectuée ; aucun test exécuté ; 15 anomalies (11 confirmées, 4 à examiner), 3 hypothèses rejetées, 10 manques de couverture, 6 questions ouvertes.

---

# 9. Limitations et prochaine étape

## 9.1 Limitations

- Les constats sont statiques ; `AN-PREP-001` en particulier n'a pas été reproduit par exécution.
- Aucun test n'a été lancé, conformément à la phase documentaire.
- Les gravités sont estimées et non mesurées.
- Le présent document n'a pas été validé par une autorité de gouvernance ; il est en statut `EN COURS`.

## 9.2 Prochaine étape

Instruire les questions `Q-01` à `Q-06`, puis valider ou rejeter les propositions `P-01` à `P-11`. Tant que `Q-05` n'est pas tranchée, aucune règle par format ne devrait être ajoutée ou modifiée.
