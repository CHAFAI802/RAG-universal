# Suivi d'implémentation — Chunking

## 1. Références contractuelles

| Document | Version | Statut |
|---|---:|---|
| `docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md` | 0.4 | VALIDATED |
| `docs/07B_CONTRAT_TECHNIQUE_CHUNKING.md` | 0.4 | VALIDATED |
| `docs/07C_CONTRAT_TECHNIQUE_RECURSIVE_CHUNKING.md` | 0.1 | VALIDATED (en-tête) — §16.5 contradictoire, non modifié |

Les deux contrats constituent les références normatives de l'implémentation.

## 2. Décisions d'organisation

- Les stratégies doivent être implémentées et évaluées indépendamment.
- Le travail commence par Fixed-Size.
- Le protocole commun `ChunkingStrategy.segment(document, configuration)` doit être préservé.
- L'implémentation définitive du `ChunkingManager` et de son mécanisme de sélection est reportée jusqu'à l'implémentation et l'évaluation des stratégies prévues.
- Aucun fallback silencieux entre stratégies n'est autorisé.
- Les stratégies doivent respecter les contrats validés.
- Toute contradiction ou ambiguïté contractuelle doit être soumise à arbitrage avant modification.

## 3. État général des stratégies

| Stratégie / composant | État | Observation |
|---|---|---|
| Structure-aware | AUDITÉ — opérationnel | `StructureAwareStrategy` 1.0.0 coordonne `HierarchyBuilder`, `StructuralUnitBuilder`, `BoundaryDetector`, `ChunkAssembler`. 357 tests Chunking réussis avant intervention (`pytest -q tests/test_chunking_*.py` → `357 passed`, code de sortie 0). |
| Fixed-Size | TERMINÉ — conforme | Implémentation héritée vérifiée ; tests dédiés, non-régression Chunking et suite complète réussis ; diff relu et suivi clôturé. |
| Recursive | TERMINÉ — conforme | `RecursiveStrategy` 1.0.0 (paragraphes, lignes, phrases, mots, caractères) avec assemblage glouton, politique `DISJOINT` et diagnostic `RECURSIVE_CHARACTER_FALLBACK_USED`. Voir §10. |
| Semantic | À PLANIFIER | Ne pas anticiper son implémentation dans la tâche Fixed-Size. |
| Agentic | À ÉVALUER | Périmètre et pertinence à arbitrer avant décision d'implémentation. |
| ChunkingManager définitif | REPORTÉ | Conception après implémentation et évaluation des stratégies. |

Ces états doivent être actualisés à partir des preuves du dépôt, pas de suppositions.

## 4. Tâche active — Fixed-Size

Référence normative : `docs/07B_CONTRAT_TECHNIQUE_CHUNKING.md`.

| ID | Tâche | Statut | Preuves / observations |
|---|---|---|---|
| FIX-00 | Lire intégralement les contrats 07A et 07B | TERMINÉ | `docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md` (1581 lignes, §1–15 + annexes) et `docs/07B_CONTRAT_TECHNIQUE_CHUNKING.md` (1982 lignes, §1–16.2) lus intégralement. |
| FIX-01 | Lire ce fichier de suivi et examiner l'historique des travaux | TERMINÉ | Aucun travail Fixed-Size antérieur ; journal §7 vide avant cette mission. |
| FIX-02 | Auditer le code existant dans `app/modules/chunking/` | TERMINÉ | 24 fichiers, 4 962 lignes : `manager.py` (228), modèles, 6 composants, 1 stratégie, validateur (653). |
| FIX-03 | Auditer les tests existants et établir leur résultat initial | TERMINÉ | `python -m pytest -q tests/test_chunking_*.py` → `357 passed in 2.09s`, code de sortie 0. |
| FIX-04 | Identifier les composants réutilisables et les écarts contractuels | TERMINÉ | Voir §4bis ci-dessous (écarts E1–E6). |
| FIX-05 | Définir le périmètre exact des modifications nécessaires | TERMINÉ | Voir §4bis ci-dessous (périmètre P1–P7). |
| FIX-06 | Implémenter les paramètres spécifiques Fixed-Size conformément à 07B | TERMINÉ | Configuration conditionnelle, validation stricte et détails effectifs ; comportement Structure-aware conservé. |
| FIX-07 | Implémenter la segmentation Fixed-Size via le protocole commun | TERMINÉ | `FixedSizeStrategy.segment(document, configuration)` renvoie les candidats et diagnostics du protocole commun. |
| FIX-08 | Respecter les règles de taille, progression, frontières et chevauchement | TERMINÉ | Tests de limites, fenêtres, fallback, progression sur la fin réelle et intersections consécutives/non consécutives ; validateur par politique. |
| FIX-09 | Préserver positions documentaires, contenu, références et provenance | TERMINÉ | Tests des tranches exactes, spans, éléments représentés/contextuels, identifiants, empreintes et métadonnées. |
| FIX-10 | Ajouter les tests unitaires et tests de conformité | TERMINÉ | Six fichiers de tests Fixed-Size présents ; un test de sérialisation des valeurs chaîne ajouté pendant la reprise. |
| FIX-11 | Vérifier les cas limites et les erreurs attendues | TERMINÉ | Cas limites et erreurs de configuration couverts. Les segments blancs dépassant la taille maximale sont rejetés par la validation commune, sans suppression ni normalisation. |
| FIX-12 | Exécuter les tests ciblés et les tests de non-régression | TERMINÉ | Tests Fixed-Size : 184 passed ; tests Chunking : 541 passed ; suite complète : 920 passed, 11 skipped. Voir §8. |
| FIX-13 | Examiner le diff complet et vérifier l'absence de régression | TERMINÉ | Diff des fichiers suivis et ajouts relu ; aucun changement Ingestion/Preparation ni stratégie future ; `git diff --check` et compilation passent. |
| FIX-14 | Produire le rapport final ou le rapport de transfert | TERMINÉ | Rapport ci-dessous ; aucun commit ni push. |

## 4bis. Audit et périmètre technique (étape 1 et 2 de la mission)

### 4bis.1 Composants réutilisables constatés

| Élément existant | Réutilisation pour Fixed-Size |
|---|---|
| `strategies/base.py` (`ChunkingStrategy`) | Protocole commun conservé à l'identique (`name`, `version`, `segment`). |
| `models/chunk.py` (`ChunkCandidate`, `ChunkContentSpan`, `ChunkElementReference`, `ContentSpanOrigin`, `ContextRole`) | Utilisés tels quels, sans extension. |
| `models/structure.py` (`StrategySegmentationResult`) | Utilisé tel quel (`candidates`, `diagnostics`). |
| `models/diagnostics.py` (`ChunkingDiagnostic`, `DiagnosticSeverity`, `ChunkingPhase`) | Réutilisés ; valeurs `info` / `boundary_detection` disponibles. |
| `components/input_validator.py` | Validation commune inchangée ; appliquée avant la stratégie. |
| `components/fingerprint_builder.py` | Inchangé ; empreintes calculées par le manager. |
| `exceptions.py` (`InvalidChunkingConfigurationError`, …) | Mécanisme d'erreur commun réutilisé. |
| `validation/chunk_set_validator.py` | Étendu de façon additive (voir E4). |
| `manager.py` | Étendu de façon additive (voir E3, E5). |

### 4bis.2 Écarts constatés entre le code et les contrats validés

| ID | Écart | Référence |
|---|---|---|
| E1 | `ChunkingConfiguration` n'expose ni `overlap_characters`, ni `boundary_preference`, ni `boundary_search_window`. | 07B §4.2, §11.2 |
| E2 | Aucune stratégie `fixed_size` n'existe ; `strategies/` ne contient que `structure_aware`. | 07B §1, §7.1 |
| E3 | `ChunkingManager.chunk()` n'accepte pas `strategy_name` et résout la stratégie par un attribut unique `self.strategy`. | 07A §11.3, 07B §10.5 (D1) |
| E4 | `ChunkSetValidator` n'applique que `DISJOINT` (`REQUIRED_CHECKS` figé) et ignore `declared_overlap_exact` / `no_undeclared_overlap` ; `checked_character_count` est une somme de longueurs, non un nombre de positions distinctes. | 07A §11.12–11.13, 07B §10.4 (D2) |
| E5 | Le manager inscrit toujours `CoveragePolicy.DISJOINT` et rejette une configuration `fixed_size`. | 07A §11.3, 07B §10.3 |
| E6 | `tests/test_chunking_models.py::test_no_overlap_parameter_exists` affirme que le modèle ne contient que `max_characters` — invariant de 07A v0.3 explicitement remplacé par 07A/07B v0.4 §4.2/§11.2. | 07B §4.2 |
| E7 | `ChunkSetValidator._size_limit_respected` et `_configuration_consistent` sont spécifiques à Structure-aware (exception *oversized indivisible*, stratégie et politique figées). | 07A §11.12–11.13 |

### 4bis.3 Périmètre exact des modifications

| ID | Modification prévue | Fichiers |
|---|---|---|
| P1 | Étendre `ChunkingConfiguration` (3 paramètres facultatifs) + énumération `BoundaryPreference` + validation normative conditionnée à la stratégie (§4.3). | `models/configuration.py` |
| P2 | Ajouter `UnknownChunkingStrategyError` (07A §10.8). | `exceptions.py`, `__init__.py` |
| P3 | Créer `FixedSizeStrategy` (nom `fixed_size`, version `1.0.0`) : intervalles, frontières lexicales, fenêtre, overlap, diagnostics `FIXED_SIZE_*`, traçabilité (spans, références). | `strategies/fixed_size/{__init__,strategy,boundaries,traceability}.py` |
| P4 | Résolution explicite de la stratégie (`strategy_name`, défaut `structure_aware`), validation des paramètres après résolution, détermination de `coverage_policy`. | `manager.py` |
| P5 | Contrôles conditionnels par politique + par stratégie, `declared_overlap_exact`, `no_undeclared_overlap`, `checked_character_count` en positions distinctes, détails du diagnostic d'overlap. | `validation/chunk_set_validator.py` |
| P6 | Tests dédiés Fixed-Size (6 fichiers) + mise à jour du seul test devenu obsolète par E6. | `tests/test_chunking_fixed_size_*.py`, `tests/test_chunking_models.py` |
| P7 | Suivi et rapport (ce fichier). | `docs/CHUNKING_IMPLEMENTATION_TRACKING.md` |

### 4bis.4 Décisions techniques prises (points non ambigus mais à expliciter)

| ID | Décision | Justification |
|---|---|---|
| D-01 | Les `content_spans` Fixed-Size n'utilisent que `document_element` et `residual` ; les séparateurs et les zones non attribuables sont `residual`. | 07B §7.5 interdit explicitement l'origine `separator`. |
| D-02 | L'attribution d'un caractère à un élément suit la règle « plage la plus courte, puis la plus profonde », les descendants étant traités avant leurs ancêtres ; un élément sans portion attribuée n'est pas référencé. | 07A §8.3 (unité textuelle la plus précise, sans double comptage) et 07B §7.3 (pas de référence par simple proximité). |
| D-03 | Les références contextuelles sont limitées aux ancêtres explicites (`parent_id`) des éléments représentés, non représentés dans le même chunk, rôle `explicit_ancestor`, `context_text=None`. | 07B §7.4 / 07A §8.4 ; aucune hiérarchie de titres n'est reconstruite par Fixed-Size (§7.2 : pas de dépendance structurelle obligatoire). |
| D-04 | `FIXED_SIZE_BOUNDARY_FALLBACK` et `FIXED_SIZE_WORD_SPLIT` ne sont émis que lorsque `boundary_search_window > 0`. Avec une fenêtre nulle, la coupure à la limite cible est le comportement configuré et non un repli. | 07B §5.3 (ordre des règles) et §5.4 (le mot coupé n'est signalé que si aucune position candidate n'a été trouvée). |
| D-05 | `unit_ids` reste vide pour Fixed-Size. | 07B §7.2. |
| D-06 | La validation des paramètres Fixed-Size est centralisée dans une fonction unique appelée par le manager (après résolution) et par la stratégie (appel direct). | 07A §11.3 (étape 3) et 07B §4.3 / §4.4. |
| D-07 | Le test `test_no_overlap_parameter_exists` est mis à jour vers l'invariant v0.4 ; il n'est ni supprimé ni affaibli et conserve un contrôle strict du jeu de champs. | E6. |

### 4bis.5 Point restant à arbitrer (non bloquant pour Fixed-Size)

Un texte contenant une plage de blancs plus longue que `max_characters` produirait un chunk entièrement blanc, alors que 07A §8.2 exige au moins un caractère non blanc par chunk et que 07B §5.5/§8.2 interdit toute suppression ou tout `strip`. Aucune réparation silencieuse n'étant autorisée, le comportement retenu est le rejet par le contrôle commun `chunk_bounds_valid` (donc `ChunkSetValidationError`), sans troncature. Ce cas n'est pas défini par les contrats et reste soumis à arbitrage.

**Constat de reprise (2026-12-11) :** ce cas ne bloque pas la stratégie. Le contrôle commun rejette déjà un chunk blanc et le contrat interdit de supprimer ou déplacer ses caractères ; aucune sortie conforme ne peut être fabriquée sans arbitrage. Le comportement vérifié reste donc l'échec explicite de validation, sans réparation. Il n'y a pas de correction spécifique Fixed-Size à ajouter.

### 4bis.6 État réel vérifié à la reprise (2026-12-11)

- Le worktree contenait des changements non commités : 11 fichiers suivis modifiés et des ajouts non suivis pour la stratégie, ses tests et ce suivi. Aucun changement n'a été écarté ; aucune opération Git d'indexation, de commit ou de push n'a été effectuée.
- Les fichiers `strategies/fixed_size/{__init__,strategy,boundaries,traceability}.py`, les extensions de configuration, manager et validateur, ainsi que six suites de tests dédiées existaient déjà. L'essentiel des tâches FIX-06 à FIX-12 était donc hérité.
- Les contrats de travail présents sont les versions 0.4 décrites par ce suivi ; les modifications contractuelles non commitées ont été préservées et ne sont pas modifiées pendant cette reprise.
- Les commits récents pertinents constatés étaient `607f87a`, `3bd53f5`, `91fd515` et `6580d62`. Les tests antérieurs consignés par le suivi (357 tests) n'ont pas été considérés comme preuve de l'état courant.
- Aucun rapport ou résultat de test séparé n'était présent ; les résultats ci-dessous ont été exécutés à nouveau. Le lanceur `.venv/bin/pytest` exige `PYTHONPATH=.` dans cet environnement ; la commande `python` n'est pas disponible sous ce nom.
- La revue de l'implémentation a trouvé un défaut dans `ChunkingConfiguration.as_details()` : une valeur `boundary_preference` fournie sous forme de chaîne, pourtant autorisée par le contrat, était traitée comme une enum. Correction et test ajoutés durant la reprise.

## 5. Hors périmètre de la tâche Fixed-Size

- Ne pas implémenter le ChunkingManager définitif.
- Ne pas créer le registre définitif des stratégies.
- Ne pas concevoir le mécanisme final de sélection des stratégies.
- Ne pas modifier le protocole `ChunkingStrategy.segment(document, configuration)`.
- Ne pas implémenter Recursive, Semantic ou Agentic.
- Ne pas modifier Preparation ou Ingestion.
- Ne pas effectuer de refactoring transversal non nécessaire.
- Ne pas modifier les contrats validés pour adapter le code à une implémentation.
- Ne pas effectuer de commit ou push sans autorisation explicite.

## 6. Règles de suivi et de transfert

Tout agent doit :

1. Lire ce fichier avant de commencer ou reprendre le travail.
2. Vérifier l'état réel du dépôt et les modifications présentes.
3. Passer une tâche à `EN COURS` au début de son exécution.
4. Passer une tâche à `TERMINÉ` uniquement après vérification.
5. Enregistrer les fichiers modifiés, les commandes et les résultats réels.
6. Utiliser `BLOQUÉ` en cas de problème nécessitant une décision.
7. Mettre à jour ce fichier après chaque étape significative.
8. Préserver les observations et preuves des agents précédents.
9. Laisser un état exploitable par un autre agent en cas d'interruption.

Aucune tâche ne doit être déclarée terminée sur la seule base d'une intention ou d'une déclaration non vérifiée.

## 7. Journal de progression

| Date | Agent | Tâches réalisées | Preuves | Blocages | Prochaine action |
|---|---|---|---|---|---|
| — | — | Initialisation du suivi | Contrats 07A/07B v0.4 validés | Aucun signalé | Démarrer FIX-00 |
| 2026-12-11 | Buffy | FIX-00 à FIX-05 (audit en lecture seule) | Contrats lus ; `pytest -q tests/test_chunking_*.py` → 357 passed (code 0) ; écarts E1–E7 et périmètre P1–P7 consignés en §4bis | Aucun | Passer FIX-06 à EN COURS |
| 2026-12-11 | Reprise | Vérification de l'état réel ; validation de FIX-06 à FIX-12 ; correction de sérialisation de `boundary_preference` chaîne | `PYTHONPATH=. .venv/bin/pytest -q tests/test_chunking_fixed_size_*.py` → 184 passed ; `... tests/test_chunking_*.py` → 541 passed ; `... .venv/bin/pytest -q` → 920 passed, 11 skipped ; `git diff --check` sans erreur | Aucun blocage d'implémentation ; cas de segment blanc rejeté conformément au validateur commun | Terminer revue du diff (FIX-13), puis rapport final (FIX-14) |
| 2026-12-11 | Reprise | FIX-13 et FIX-14 : revue finale, compilation et rapport de conformité | `PYTHONPATH=. .venv/bin/python -m compileall -q app/modules/chunking` → code 0 ; revue du diff terminée ; aucun changement de Preparation/Ingestion ni stratégie future | Aucun | Clôture ; aucune opération Git |
| 2026-12-15 | Buffy | REC-01 à REC-10 : audit, implémentation et validation de Recursive | `pytest -q tests/test_chunking_recursive_*.py` → 80 passed (code 0) ; `pytest -q tests/test_chunking_*.py` → 621 passed (code 0) ; `pytest -q` → 1000 passed, 11 skipped (code 0) ; `compileall -q app/modules/chunking` → code 0 ; `git diff --check` → code 0. Détail §10. | Aucun blocage ; statut documentaire contradictoire de 07C signalé et non modifié | Clôture ; aucune opération Git |

Ajouter une ligne à chaque transfert ou étape significative.

## 8. Rapport de clôture Fixed-Size

À compléter :

- Résumé de l'implémentation : Fixed-Size existe déjà dans le worktree ; la reprise a conservé le travail hérité et corrigé la sérialisation d'une préférence fournie comme chaîne.
- Fichiers créés : hérités, `app/modules/chunking/strategies/fixed_size/{__init__,strategy,boundaries,traceability}.py`, six `tests/test_chunking_fixed_size_*.py`, `docs/CHUNKING_IMPLEMENTATION_TRACKING.md`.
- Fichiers modifiés : hérités, `app/modules/chunking/{__init__,exceptions,manager}.py`, `models/configuration.py`, `strategies/__init__.py`, `validation/chunk_set_validator.py`, `tests/test_chunking_models.py`, `tests/test_chunking_strategy.py`, `docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md`, `docs/07B_CONTRAT_TECHNIQUE_CHUNKING.md`, `docs/STATUS.md`; reprise : `models/configuration.py`, `tests/test_chunking_fixed_size_configuration.py`, ce suivi.
- Tests ajoutés : six modules dédiés déjà présents ; un cas vérifie que `as_details()` préserve un `boundary_preference` chaîne.
- Commandes exécutées : `PYTHONPATH=. .venv/bin/pytest -q tests/test_chunking_fixed_size_*.py`; `PYTHONPATH=. .venv/bin/pytest -q tests/test_chunking_*.py`; `PYTHONPATH=. .venv/bin/pytest -q`; `git diff --check`.
- Résultats réels : 184 passed ; 541 passed ; 920 passed, 11 skipped ; aucun échec. `git diff --check` et `PYTHONPATH=. .venv/bin/python -m compileall -q app/modules/chunking` : code 0.
- Exigences 07B couvertes : paramètres stricts et conditionnels, frontières lexicales, fenêtre/repli, progression, taille maximale, chevauchement et couverture, spans/références, provenance, diagnostics, validation et intégration au manager.
- Exigences non couvertes : aucune identifiée dans les suites exécutées et la revue du diff.
- Écarts ou décisions en attente : les segments composés uniquement de blancs ne peuvent respecter simultanément la validation commune et l'interdiction de supprimer du texte ; le comportement reste le rejet explicite de validation, sans réparation.
- Commit effectué : NON, sauf autorisation.
- Statut final : CONFORME — FIX-00 à FIX-14 terminés après vérification ; les modifications documentaires et d'implémentation préexistantes ont été préservées.
- Prochaine étape recommandée : poursuivre ultérieurement avec la stratégie suivante selon la feuille de route, sans réimplémenter Fixed-Size.

## 9. Feuille de route après Fixed-Size

Après clôture de Fixed-Size :

1. Mettre à jour le présent suivi.
2. Planifier et implémenter les stratégies restantes selon leurs contrats validés.
3. Évaluer explicitement la pertinence et le périmètre d'Agentic.
4. Réaliser une évaluation transversale des stratégies.
5. Concevoir ensuite le mécanisme de sélection et le ChunkingManager définitif.
6. Tester l'intégration commune et les interactions entre stratégies.

Aucune étape ultérieure ne doit être considérée comme terminée sans preuves vérifiables.
## 10. Suivi de la stratégie Recursive

### A. Identification

| Élément | Valeur |
|---|---|
| Stratégie | `recursive` — `RecursiveStrategy` version `1.0.0` |
| Contrat spécifique | `docs/07C_CONTRAT_TECHNIQUE_RECURSIVE_CHUNKING.md` |
| Contrat commun | `docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md` v0.4 |
| Module cible | `app/modules/chunking/` |
| Branche / Git | `main` ; aucun commit ni push effectué ; contrat 07C non modifié |
| Mission | Implémenter Recursive exclusivement selon 07C et 07A, avec adaptation commune additive autorisée |

Observation documentaire : l'en-tête de 07C indique `Statut VALIDATED` alors que
§16.5 indique encore `DRAFT — EN REVUE`. Le contrat n'a pas été modifié ;
l'audit et l'implémentation ont été validés explicitement par l'utilisateur le
2026-12-15.

### B. Progression

| ID | Tâche | Statut | Preuve |
|---|---|---|---|
| REC-01 | Audit en lecture seule de l'existant, des contrats et des tests | COMPLETED | Audit présenté et validé par l'utilisateur ; baseline avant modification : `PYTHONPATH=. .venv/bin/pytest -q tests/test_chunking_*.py` → `541 passed in 2.85s`, code 0 (2026-12-15). |
| REC-02 | Conception technique (hiérarchie, attribution des séparateurs, fragments, assemblage) | COMPLETED | Décisions D-R01 à D-R08 ci-dessous. |
| REC-03 | Implémenter les séparateurs hiérarchiques | COMPLETED | `strategies/recursive/separators.py` ; tests `test_chunking_recursive_separators.py`. |
| REC-04 | Implémenter la traçabilité fiable des candidats | COMPLETED | `strategies/recursive/traceability.py` ; spans et références testés (contrat et intégration). |
| REC-05 | Implémenter subdivision récursive, assemblage glouton et diagnostic | COMPLETED | `strategies/recursive/strategy.py` ; tests `test_chunking_recursive_assembly.py` et contrat. |
| REC-06 | Intégrer de façon additive au manager, validateur et exports ; adapter les tests existants devenus obsolètes | COMPLETED | `manager.py`, `validation/chunk_set_validator.py`, `strategies/__init__.py`, `tests/test_chunking_strategy.py`, `tests/test_chunking_fixed_size_integration.py`, `tests/test_chunking_validator.py`. |
| REC-07 | Ajouter les tests dédiés Recursive | COMPLETED | `PYTHONPATH=. .venv/bin/pytest -q tests/test_chunking_recursive_*.py` → `80 passed in 0.19s`, code 0 (2026-12-15). |
| REC-08 | Vérifier la non-régression Chunking (Structure-aware, Fixed-Size, commun) | COMPLETED | `PYTHONPATH=. .venv/bin/pytest -q tests/test_chunking_*.py` → `621 passed in 2.69s`, code 0 (2026-12-15). |
| REC-09 | Exécuter la suite complète, la compilation et le contrôle du diff | COMPLETED | `PYTHONPATH=. .venv/bin/pytest -q` → `1000 passed, 11 skipped in 22.07s`, code 0 ; `PYTHONPATH=. .venv/bin/python -m compileall -q app/modules/chunking` → code 0 ; `git diff --check` → code 0 (2026-12-15). |
| REC-10 | Mettre à jour le suivi et produire le rapport de conformité | COMPLETED | Cette section et le rapport final de session. |

### C. Fichiers

Créés :

- `app/modules/chunking/strategies/recursive/__init__.py`
- `app/modules/chunking/strategies/recursive/separators.py`
- `app/modules/chunking/strategies/recursive/traceability.py`
- `app/modules/chunking/strategies/recursive/strategy.py`
- `tests/test_chunking_recursive_contract.py`
- `tests/test_chunking_recursive_separators.py`
- `tests/test_chunking_recursive_assembly.py`
- `tests/test_chunking_recursive_integration.py`

Modifiés de façon additive :

- `app/modules/chunking/manager.py` : enregistrement de `RecursiveStrategy` sous `recursive` et politique `DISJOINT` explicite.
- `app/modules/chunking/validation/chunk_set_validator.py` : limite absolue pour `recursive` et cohérence configuration `recursive` + `DISJOINT`.
- `app/modules/chunking/strategies/__init__.py` : export `RecursiveStrategy`.
- `tests/test_chunking_strategy.py` : assertion d'architecture mise à jour pour Recursive.
- `tests/test_chunking_fixed_size_integration.py` : `recursive` retiré des noms de stratégies inconnues (désormais enregistrée) ; remplacé par `semantic` / `agentic`.
- `tests/test_chunking_validator.py` : stratégie inconnue de test remplacée par `semantic` (l'ancienne valeur `recursive` est désormais cohérente).
- `docs/CHUNKING_IMPLEMENTATION_TRACKING.md` : ce suivi.

Aucun fichier de `app/modules/preparation/`, `extraction/`, `ingestion/`,
`auth/`, `identity/`, `users/`, `app/api/`, `migrations/`, aucun contrat 07A,
07B, 07C, ni aucune dépendance n'a été modifié.

### D. Décisions techniques

| ID | Décision | Justification |
|---|---|---|
| D-R01 | Traçabilité dans un module propre `strategies/recursive/traceability.py`, sans importer `fixed_size`. | 07C §12.4 et §14.3 interdisent l'appel implicite aux internes Fixed-Size ; seule la mécanique commune des modèles est réutilisée. |
| D-R02 | Séparateurs blancs limités à la liste fermée `' ', \t, \n, \r, \f, \v` ; jamais `str.isspace()`. | 07C §5.6. |
| D-R03 | Sauts de ligne reconnus `\n`, `\r`, `\r\n` (CRLF = un saut) ; une suite de séparateurs de paragraphe est attribuée intégralement au fragment précédent. | 07C §5.3–5.4, §6.5, décision O02. |
| D-R04 | Ponctuation terminale `. ? !` en groupes indivisibles (`...`, `?!`, `!!`) conservée dans le fragment précédent ; les blancs suivants ouvrent le fragment suivant. | 07C §5.5 et §6.5 ; texte source intégralement conservé. |
| D-R05 | Abréviations reconnues via liste fermée insensible à la casse, uniquement en limite de mot ; point décimal entre chiffres exclu. | 07C §5.5, décision P02. |
| D-R06 | Les frontières qui isoleraient un fragment uniquement blanc en tête d'unité ou après des séparateurs en tête sont ignorées ; les niveaux inférieurs sont alors sollicités. | Évite des fragments/chunks blancs structurellement invalides au sens 07A §8.2, sans supprimer ni déplacer aucun caractère. |
| D-R07 | Subdivision récursive niveau par niveau, arrêt dès qu'une unité tient dans `max_characters` ; au niveau caractères, tranches successives de taille au plus `max_characters` et diagnostic `RECURSIVE_CHARACTER_FALLBACK_USED` unique (INFO, phase `boundary_detection`) positionné sur la première unité repliée. | 07C §6.2–6.6, §10.2. |
| D-R08 | Assemblage glouton strict : ajout des fragments successifs tant que la longueur cumulée `<= max_characters` ; finalisation uniquement avant un fragment qui provoquerait un dépassement, sans retour arrière ni fusion non successive. | 07C §7.2–7.5, décision O03. |
| D-R09 | `content_spans` composés uniquement de `document_element` fiables (bornes entières valides et contenu exact) et de `residual` ; aucune recherche approximative d'élément. | 07C §9.2–9.3, 07A §8.3. |
| D-R10 | Aucune validation de configuration spécifique Recursive : `max_characters` relève du modèle commun et du `InputValidator` ; les paramètres Fixed-Size sont ignorés. | 07C §4.4, §10.3, §13.1. |
| D-R11 | Intégration commune purement additive dans le manager et le validateur ; aucun algorithme Recursive déplacé dans le Manager. | 07C §11.5–11.6, §15.2. |

### E. Tests et vérifications

| Date | Commande exacte | Résultat | Code de sortie |
|---|---|---|---|
| 2026-12-15 | `PYTHONPATH=. .venv/bin/pytest -q tests/test_chunking_*.py` (baseline avant modification) | `541 passed in 2.85s` | 0 |
| 2026-12-15 | `PYTHONPATH=. .venv/bin/pytest -q tests/test_chunking_recursive_*.py` | `80 passed in 0.19s` | 0 |
| 2026-12-15 | `PYTHONPATH=. .venv/bin/pytest -q tests/test_chunking_*.py` | `621 passed in 2.69s` | 0 |
| 2026-12-15 | `PYTHONPATH=. .venv/bin/pytest -q` | `1000 passed, 11 skipped in 22.07s` | 0 |
| 2026-12-15 | `PYTHONPATH=. .venv/bin/python -m compileall -q app/modules/chunking` | aucune erreur | 0 |
| 2026-12-15 | `git diff --check` | aucune erreur | 0 |

Les 11 tests ignorés de la suite complète sont préexistants et sans rapport
avec Recursive. Aucun avertissement significatif n'a été produit.

### F. Blocages et points d'attention

- Aucun blocage d'implémentation.
- Contradiction documentaire interne à 07C (`Statut VALIDATED` en en-tête,
  `DRAFT — EN REVUE` en §16.5) signalée, non corrigée conformément à
  l'interdiction de modifier les contrats.
- Comme pour Fixed-Size, un texte composé uniquement de blancs ou une plage
  blanche autonome produirait un chunk blanc refusé par le contrôle commun
  `chunk_bounds_valid` (`ChunkSetValidationError`), sans réparation silencieuse.
  L'entrée vide ou exclusivement blanche est en outre rejetée en amont par
  `InputValidator` (`INPUT_EMPTY_TEXT`) via le manager.
- Aucun commit ni push effectué ; aucune opération Git d'indexation.

### G. Prochaine action

Recursive est clôturé conformément aux contrats 07A/07C. Ne pas réimplémenter
Recursive. Prochaine étape de feuille de route : évaluer Semantic et Agentic
selon leurs contrats respectifs, puis le mécanisme de sélection transversal,
sans modifier les stratégies existantes.

### H. Instructions de reprise

1. Lire ce fichier et les contrats 07A/07C avant toute action.
2. Vérifier `git status`, la branche et les fichiers présents ; ne pas écraser
   les changements non commités.
3. Vérifier l'état réel des fichiers `strategies/recursive/*`, des adaptations
   additives et des suites `tests/test_chunking_recursive_*.py`.
4. Relancer au minimum `PYTHONPATH=. .venv/bin/pytest -q tests/test_chunking_recursive_*.py`
   puis `PYTHONPATH=. .venv/bin/pytest -q tests/test_chunking_*.py`.
5. Ne pas refaire REC-01 à REC-10 ; toute évolution ultérieure doit préserver
   l'isolation de Fixed-Size et Structure-aware et mettre à jour les preuves.
