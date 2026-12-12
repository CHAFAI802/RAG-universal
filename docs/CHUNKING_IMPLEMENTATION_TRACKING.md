# Suivi d'implémentation — Chunking

## 1. Références contractuelles

| Document | Version | Statut |
|---|---:|---|
| `docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md` | 0.4 | VALIDATED |
| `docs/07B_CONTRAT_TECHNIQUE_CHUNKING.md` | 0.4 | VALIDATED |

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
| Recursive | À PLANIFIER | Ne pas anticiper son implémentation dans la tâche Fixed-Size. |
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
