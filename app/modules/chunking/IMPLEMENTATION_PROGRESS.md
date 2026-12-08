# Journal d'implémentation — Chunking Structure-aware (Phase 1)

## A. Identification

| Champ | Valeur |
|---|---|
| Projet | RAG Universal |
| Module | `app/modules/chunking/` |
| Contrat de référence | `docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md` |
| Version du contrat | 0.3 |
| Statut du contrat | VALIDATED |
| Branche de référence | `main` |
| Commit de référence | `2d4444c693efa40f3eda6f49e40516f7ebf22ee1` |
| Dernière mise à jour | 2026-12-05 — reprise et achèvement par le 2e agent |

## B. État global

`IN_PROGRESS` — cycle de correction indépendant terminé, en attente de revue du
propriétaire (2026-12-05).

L'état de référence avant ce cycle : suite Chunking **258 tests réussis** ; suite
complète du dépôt **637 passed, 11 skipped**, code de sortie `0`. Après corrections :
suite Chunking **329 passed** ; suite complète **708 passed, 11 skipped**, code de
sortie `0`. Les 71 tests supplémentaires couvrent les cinq défauts identifiés ; aucun
test n'a été supprimé, désactivé ou affaibli. Aucune opération Git n'a été effectuée.

Le statut restera `IN_PROGRESS` jusqu'à la revue du propriétaire : la déclaration de
fin du second agent ne vaut pas acceptation de la Phase 1.

## C. État constaté lors de la reprise (2026-12-05)

- `git status --short` : `?? app/modules/chunking/`, les tests Chunking non suivis et
  `?? docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md.bak-20261204-162229`.
  La sauvegarde hors périmètre est **préservée** (ni supprimée, ni modifiée, ni commitée).
- `main` / `2d4444c693efa40f3eda6f49e40516f7ebf22ee1` (identique au journal précédent).
- Les 21 fichiers du module existaient ; quatre fichiers de tests étaient déjà présents
  (`models`, `input_validator`, `hierarchy_builder`, `structural_unit_builder`) plus
  `test_chunking_support.py`.
- `tests/test_chunking_structural_unit_builder.py` : **6 échecs sur 22** au premier
  lancement. Les causes étaient trois défauts du builder et trois fixtures invalides.
- Aucun autre test Chunking n'existait avant cette reprise.

## D. Corrections apportées

### D.1 Code du module

1. `components/structural_unit_builder.py` — **éléments vides** : un élément structurel
   de longueur nulle (`start == end`) sans ressource créait une unité textuelle isolée.
   Il est désormais conservé dans la représentation mais ne forme ni unité textuelle ni
   chunk (contrat §4.7).
2. `components/structural_unit_builder.py` — **images et descendants** : une `IMAGE`
   absorbait sa légende enfant et créait une unité `other_text` couvrant les deux.
   Une image ne s'approprie plus le contenu de ses descendants ; la légende reste une
   unité distincte (contrat §3.6, §4.6).
3. `components/structural_unit_builder.py` — **légende associée** : l'unité était
   convertie en `associated_group`, perdant son type `caption`. Elle conserve maintenant
   `kind=caption`, intègre la référence de l'image et ses `resource_ids` ; la référence
   de ressource non textuelle est consommée dans le groupe associé (contrat §4.6).
4. `components/chunk_assembler.py` — **séparateurs initiaux** : avec une première unité
   indivisible surdimensionnée précédée de séparateurs, l'assembleur créait un chunk
   composé uniquement de séparateurs puis levait `EMPTY_CHUNK`. Le calcul des débuts de
   chunk suit désormais l'état « le chunk courant contient une unité » : les séparateurs
   initiaux sont attribués au premier chunk (contrat §6.3, §6.7, §7.3).
5. `components/chunk_assembler.py` — les fermetures de chunk pour limite de taille ne
   s'appliquent plus à un chunk encore vide, ce qui évite tout chunk séparateur-only.

### D.2 Fixtures de tests corrigées (aucun test supprimé ou désactivé)

1. `test_chunking_structural_unit_builder.py::test_textual_gap_with_content_is_residual` :
   la seconde plage était `(16, 19)` pour un « BBB » situé à `(19, 22)` ; fixture corrigée.
2. `...::test_full_coverage_without_duplicates` : `p3` dépassait le texte
   (`(12, 15)` pour une longueur 13) ; corrigé en `(10, 13)`. L'assertion « somme des
   unités == longueur du texte » contredisait le §6.7 (les séparateurs ne sont pas des
   unités) : elle vérifie maintenant l'absence de chevauchement et que les compléments
   sont exclusivement blancs, puis que unités + séparateurs couvrent le texte.
3. `...::test_zero_length_element_is_reference_only` : le helper `doc()` était appelé
   sans `text`, produisant un document vide ; `text=text` ajouté.
4. `...::test_nested_list_group` : `li1` et `sub` ne déclaraient pas leur `parent_id`,
   rendant `li1` racine et créant un chevauchement frère. Relations réciproques ajoutées.
5. `...::test_nested_list_items_are_distinct_groups` : la fixture laissait croire que
   `li2` pouvait être détaché de `li1` ; le contrat §4.4 impose un groupe unique
   parent + descendants. L'assertion vérifie désormais ce groupe unique et atomique.
6. `test_chunking_boundary_detector.py::test_page_break_boundary_is_permitted` : un
   marqueur `\f` est blanc et ne constitue donc pas une unité textuelle (§11.17) ; la
   fixture utilise un marqueur textuel visible pour exercer `BoundaryKind.PAGE_BREAK`.
7. `test_chunking_errors.py::test_duplicate_element_ids` : `DocumentRepresentation`
   refuse déjà les doublons ; le contrôle défensif du validateur est testé sur une
   représentation mutée après construction.

## E. Progression par composant

| Composant | Statut | Fichiers | Preuves |
|---|---|---|---|
| Journal de suivi | COMPLETED | ce fichier | — |
| Modèles + exceptions | COMPLETED | `exceptions.py`, `models/*.py` | `test_chunking_models.py` 38 passed |
| InputValidator | COMPLETED | `components/input_validator.py` | `test_chunking_input_validator.py` 46 passed |
| HierarchyBuilder | COMPLETED | `components/hierarchy_builder.py` | `test_chunking_hierarchy_builder.py` 22 passed |
| StructuralUnitBuilder | COMPLETED | `components/structural_unit_builder.py` | `test_chunking_structural_unit_builder.py` 23 passed |
| BoundaryDetector | COMPLETED | `components/boundary_detector.py` | `test_chunking_boundary_detector.py` 17 passed |
| ChunkAssembler | COMPLETED | `components/chunk_assembler.py` | `test_chunking_assembler.py` 25 passed |
| FingerprintBuilder | COMPLETED | `components/fingerprint_builder.py` | `test_chunking_fingerprints.py` 20 passed |
| StructureAwareStrategy | COMPLETED | `strategies/structure_aware/strategy.py` | `test_chunking_strategy.py` 11 passed |
| ChunkSetValidator | COMPLETED | `validation/chunk_set_validator.py` | `test_chunking_validator.py` 53 passed |
| ChunkingManager + exports | COMPLETED | `manager.py`, `__init__.py` | `test_chunking_manager.py` 15 passed |
| Erreurs et diagnostics | COMPLETED | exceptions, diagnostics | `test_chunking_errors.py` 40 passed |
| Sécurité et isolation | COMPLETED | ensemble du module | `test_chunking_security.py` 11 passed |
| Intégration Preparation | COMPLETED | pipeline Extraction → Preparation → Chunking | `test_chunking_integration.py` 8 passed |
| Suite Chunking complète | COMPLETED | 13 fichiers `test_chunking_*.py` | **329 passed** |

## F. Matrice de traçabilité

| Contrat | Domaine | Preuve | Statut |
|---|---|---|---|
| 2 | Entrée documentaire, positions, UTF-8, ressources | `test_chunking_input_validator.py`, `test_chunking_errors.py` | COMPLETED |
| 3 | Hiérarchie explicite, contexte de titres, ordre | `test_chunking_hierarchy_builder.py` | COMPLETED |
| 4 | Unités structurelles, résidus, conteneurs, légendes | `test_chunking_structural_unit_builder.py` | COMPLETED |
| 5 | Frontières, groupes indivisibles, priorités | `test_chunking_boundary_detector.py` | COMPLETED |
| 6 | Assemblage, séparateurs, plages, `content_spans` | `test_chunking_assembler.py` | COMPLETED |
| 7 | `max_characters`, mesure en points de code, oversized | `test_chunking_assembler.py`, `test_chunking_manager.py` | COMPLETED |
| 8 | Modèles, identifiants, empreintes, immutabilité | `test_chunking_models.py`, `test_chunking_fingerprints.py` | COMPLETED |
| 9 | Provenance, reproductibilité, absence d'invention | `test_chunking_manager.py`, `test_chunking_integration.py` | COMPLETED |
| 10 | Diagnostics, exceptions, codes bloquants | `test_chunking_errors.py`, `test_chunking_validator.py` | COMPLETED |
| 11 | Architecture, interfaces, finalisation, exports | `test_chunking_strategy.py`, `test_chunking_manager.py` | COMPLETED |
| 12 | Sécurité, isolation, robustesse, effets secondaires | `test_chunking_security.py` | COMPLETED |
| 13 | Fixtures, acceptation, intégration, non-régression | tous les fichiers + suite complète | COMPLETED |
| 15 | Périmètre et rapport final | rapport final | COMPLETED |

## G. Historique de validation

| Date | Commande | Code | Résultat |
|---|---|---|---|
| 2026-12-04 | `python -m pytest -q` (avant tests Chunking) | 0 | 379 passed, 11 skipped |
| 2026-12-04 | `python -m pytest tests/test_chunking_models.py -q` | 0 | 27 passed |
| 2026-12-04 | `python -m pytest tests/test_chunking_input_validator.py -q` | 0 | 29 passed |
| 2026-12-04 | `python -m pytest tests/test_chunking_hierarchy_builder.py -q` | 0 | 22 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_structural_unit_builder.py -q` (avant corrections) | 1 | 6 failed, 16 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_structural_unit_builder.py -q` | 0 | 22 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_boundary_detector.py -q` | 0 | 17 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_assembler.py -q` | 0 | 19 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_fingerprints.py -q` | 0 | 20 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_validator.py -q` | 0 | 19 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_strategy.py -q` | 0 | 11 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_manager.py -q` | 0 | 13 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_errors.py -q` | 0 | 40 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_security.py -q` | 0 | 11 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_integration.py -q` | 0 | 8 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_*.py -q` | 0 | 258 passed |
| 2026-12-05 | `python -m pytest -q` (suite complète) | 0 | 637 passed, 11 skipped |
| 2026-12-05 | `python -m compileall -q app/modules/chunking` | 0 | OK |
| 2026-12-05 | `python -m pytest tests/test_chunking_validator.py -q` (références) | 0 | 37 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_assembler.py -q` (cellules vides) | 0 | 25 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_structural_unit_builder.py tests/test_chunking_validator.py -q` (cellules vides) | 0 | 61 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_validator.py -q` (taille) | 0 | 51 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_manager.py -q` (taille) | 0 | 14 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_models.py tests/test_chunking_validator.py -q` (UUID) | 0 | 91 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_input_validator.py tests/test_chunking_manager.py -q` (positions) | 0 | 61 passed |
| 2026-12-05 | `python -m pytest tests/test_chunking_*.py -q` (après corrections) | 0 | **329 passed** |
| 2026-12-05 | `python -m pytest -q` (suite complète après corrections) | 0 | **708 passed, 11 skipped** |
| 2026-12-05 | `python -m compileall -q app/modules/chunking` (après corrections) | 0 | OK |
| 2026-12-05 | `git diff --check` (après corrections) | 0 | Aucune erreur |

## H. Contrôles d'intégrité vérifiés

- `chunk.content == document.text[chunk.start:chunk.end]` pour chaque chunk, y compris
  dans les tests d'intégration réels.
- Concaténation des chunks = texte normalisé complet ; plages ordonnées, disjointes,
  sans trou ni duplication (`disjoint`).
- `content_spans` : partition exacte de `[chunk.start, chunk.end)`, origines
  `document_element` / `residual` / `separator` correctement classifiées.
- Aucun chunk vide ou composé uniquement de séparateurs, y compris avec séparateurs
  initiaux et unité surdimensionnée.
- Groupes indivisibles : titre + première unité éligible, parent de liste + sous-liste,
  ligne de tableau + cellules, légende + ressource associée.
- `OVERSIZED_INDIVISIBLE_UNIT` : un seul avertissement, mesure du groupe seule,
  détail `measured_characters`, `max_characters`, `excess_characters`.
- Identifiants : UUID définitifs et ordinals contigus produits uniquement par le manager.
- Diagnostics intermédiaires `chunk_ids=()` ; finalisation par positions et références,
  UUID uniques ordonnés par ordinal, absence de rattachement approximatif.
- Reproductibilité : contenus, positions, spans, références et diagnostics fonctionnels
  identiques entre deux exécutions.

## I. Contrôles de sécurité vérifiés

- Isolation de deux documents et d'une même instance de manager ; aucune réutilisation
  d'état, de diagnostic ou de référence.
- Entrée et éléments non modifiés ; collections publiques en tuples.
- Aucun import réseau, stockage, base de données, HTTP ou SDK LLM dans le module.
- Aucun appel à `open`, `eval`, `exec`, `compile`, `__import__`.
- Ressource non textuelle référencée sans ouverture ni copie de son URL/contenu binaire.
- Messages et diagnostics sans texte documentaire complet.
- Hiérarchie profonde (1200 niveaux) et ensemble large de frères (500) traités sans
  dépendre de la récursion Python.

## J. Écarts et limites

- Aucun écart contractuel bloquant.
- Les 11 tests ignorés de la suite complète sont préexistants (même compte qu'avant
  l'implémentation et qu'avant le cycle de correction) et ne concernent pas Chunking.
- Limite assumée : une cellule vide est référencée en contexte avec le rôle
  `structural_container`, seul rôle du vocabulaire de la section 8.4 applicable à une
  référence non reproduite. Aucun nouveau rôle n'a été introduit ; aucun span de
  longueur nulle n'est créé.
- Limite assumée : un chunk peut dépasser `max_characters` du seul fait des séparateurs
  externes attribués par la section 6.7 ou de caractères finaux ; le validateur
  l'accepte uniquement lorsque le groupe indivisible mesuré respecte la limite et que
  le dépassement résiduel est exclusivement blanc.
- Le validateur de taille exige que le diagnostic `OVERSIZED_INDIVISIBLE_UNIT` soit
  rattaché au chunk par son UUID, conformément au cycle de finalisation 8.1/10.2 ; un
  candidat construit hors manager avec un diagnostic non finalisé est refusé.
- Les fixtures d'intégration DOCX et PDF sont des documents réels générés
  programmatiquement, traités par les extracteurs réels, Preparation puis Chunking.
- Aucune stratégie future, aucun endpoint, aucune persistance, aucun embedding, aucune
  indexation, aucune dépendance externe n'a été ajouté.

## K. Fichiers créés ou modifiés dans le périmètre

Créés/modifiés (non suivis par Git, aucune opération Git effectuée) :

```text
app/modules/chunking/__init__.py
app/modules/chunking/manager.py
app/modules/chunking/exceptions.py
app/modules/chunking/models/__init__.py
app/modules/chunking/models/chunk.py
app/modules/chunking/models/chunk_set.py
app/modules/chunking/models/configuration.py
app/modules/chunking/models/diagnostics.py
app/modules/chunking/models/structure.py
app/modules/chunking/components/__init__.py
app/modules/chunking/components/input_validator.py
app/modules/chunking/components/hierarchy_builder.py
app/modules/chunking/components/structural_unit_builder.py
app/modules/chunking/components/boundary_detector.py
app/modules/chunking/components/chunk_assembler.py
app/modules/chunking/components/fingerprint_builder.py
app/modules/chunking/strategies/__init__.py
app/modules/chunking/strategies/base.py
app/modules/chunking/strategies/structure_aware/__init__.py
app/modules/chunking/strategies/structure_aware/strategy.py
app/modules/chunking/validation/__init__.py
app/modules/chunking/validation/chunk_set_validator.py
app/modules/chunking/IMPLEMENTATION_PROGRESS.md
tests/test_chunking_support.py
tests/test_chunking_models.py
tests/test_chunking_input_validator.py
tests/test_chunking_hierarchy_builder.py
tests/test_chunking_structural_unit_builder.py
tests/test_chunking_boundary_detector.py
tests/test_chunking_assembler.py
tests/test_chunking_fingerprints.py
tests/test_chunking_validator.py
tests/test_chunking_strategy.py
tests/test_chunking_manager.py
tests/test_chunking_errors.py
tests/test_chunking_security.py
tests/test_chunking_integration.py
```

Hors périmètre : `docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md.bak-20261204-162229`
conservé tel quel, non modifié et non supprimé.

## L. Prochaine action

Cycle de correction terminé (statut global maintenu `IN_PROGRESS`). Prochaine action :
revue indépendante du propriétaire du projet, puis commits sélectifs (module + tests +
ce journal) et push sous sa maîtrise. Aucun commit n'a été créé par l'agent.

## M. Cycle de correction indépendant (2026-12-05)

### M.1 Démarrage

| Champ | Valeur |
|---|---|
| Commit inspecté | `6580d6210defae752060e6373908dbe7e85db104` |
| Branche | `main` |
| Contrat de référence | `docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md` version 0.3, non modifié |
| Point de référence | 258 tests Chunking ; 637 passed, 11 skipped (suite complète) |
| Statut du cycle | CORRIGÉ — EN ATTENTE DE REVUE |

Défauts à confirmer puis corriger :

1. P1 — métadonnées des `ChunkElementReference` non comparées au `DocumentElement` d'origine.
2. P1 — cellules vides de tableau perdues dans les références de sortie.
3. P1 — `max_characters` non contrôlé indépendamment par le validateur final.
4. P2 — `Chunk.chunk_id` / `chunk_set_id` déclarés `object` au lieu de `UUID`.
5. P2 — types des positions documentaires non vérifiés strictement à l'entrée.

Les détails (cause, correction, tests, résultats) sont consignés au fur et à mesure dans
les sections M.2 à M.6.

### M.2 P1 — Intégrité des références documentaires

| Information | Contenu |
|---|---|
| Défaut | **CONFIRMÉ.** `_references_valid()` contrôlait l'existence, l'unicité et les rôles, mais ne comparait aucune métadonnée à l'élément d'origine : un `level`, une position, une provenance ou une fidélité altérés passaient la validation. |
| Contrat | Sections 8.4, 9.1, 11.12, 13.3. |
| Cause | Le validateur recevait seulement l'ensemble des `element_id` connus, jamais le `DocumentElement` lui-même. |
| Correction | `validation/chunk_set_validator.py` : `_references_valid()` reçoit désormais un index `element_id → DocumentElement` ; `_reference_matches_element()` compare exactement `element_type`, `order`, `start`, `end`, `source_start`, `source_end`, `level`, `parent_id`, `child_ids`, `provenance`, `evidence`, `recognition`, `confidence`, `uncertain`, `resource`, `fidelity` ; `_context_fields_valid()` vérifie les rôles de contexte, leur type, l'absence de doublon, l'absence de rôle sur les références représentées et la copie exacte de `context_text`. Aucun `DocumentElement` n'est modifié. |
| Tests | `tests/test_chunking_validator.py` : `TestReferenceMetadataIntegrity` — 15 altérations séparées (level disponible et `None`, provenance, evidence, recognition, confidence, uncertain, fidelity, start, end, parent_id, child_ids, resource, order, source_start), altérations d'une référence contextuelle, et deux cas positifs (`level` disponible, `level=None`). |
| Résultat | `python -m pytest tests/test_chunking_validator.py -q` → code `0`, 37 passed. |
| Statut | COMPLETED |

### M.3 P1 — Conservation des cellules vides de tableau

| Information | Contenu |
|---|---|
| Défaut | **CONFIRMÉ.** Reproduction sur `a\t\tc` (cellule `c2` vide en `start == end`) : `_unit_spans()` ignore les éléments de longueur nulle, et `_context_references()` n'ajoutait une référence structurelle que si l'élément avait des enfants ou un type conteneur. La cellule vide disparaissait donc complètement de la sortie (`represented=['c1','c3']`, contexte `t1`, `r1`). |
| Contrat | Section 4.5 (structure TABLE → ROW → CELL, cellules vides représentées), 8.3 (interdiction des spans vides) et 8.4 (rôles contextuels). |
| Cause | L'absence de plage positive ne crée légitimement aucun `ChunkContentSpan`, mais aucune référence contextuelle n'était produite pour la cellule. |
| Correction | `components/chunk_assembler.py` : `_is_empty_cell()` identifie une `CELL` sans contenu ni plage positive ; `_context_references()` l'ajoute avec l'unique rôle contractuel disponible, `structural_container`. Aucun span de longueur nulle, aucun texte ni position inventés, aucun nouveau rôle, aucune duplication représenté/contexte. |
| Tests | `tests/test_chunking_structural_unit_builder.py` : la ligne conserve toutes ses cellules, y compris vide. `tests/test_chunking_assembler.py` : tableau 100 % textuel, une cellule vide entre deux cellules textuelles, cellules vides consécutives, cellule vide en début/fin de ligne, plusieurs lignes avec cellules vides, tableau imbriqué avec cellule vide. `tests/test_chunking_validator.py` : la cellule vide est traçable, validée et sans span. |
| Résultat | `python -m pytest tests/test_chunking_assembler.py -q` → code `0`, 25 passed ; `python -m pytest tests/test_chunking_structural_unit_builder.py tests/test_chunking_validator.py -q` → code `0`, 61 passed. |
| Statut | COMPLETED |

### M.4 P1 — Contrôle indépendant de `max_characters`

| Information | Contenu |
|---|---|
| Défaut | **CONFIRMÉ.** Reproduction sur un paragraphe de 10 caractères avec `max_characters=5` : la suppression du diagnostic `OVERSIZED_INDIVISIBLE_UNIT` laissait le rapport `valid=True`. Le validateur ne mesurait jamais les chunks contre la configuration. |
| Contrat | Sections 6.3, 6.7, 7.3, 7.4, 7.5, 10.2, 11.12, 13.7. |
| Cause | `chunk_bounds_valid` ne contrôlait que `start < end <= len(text)` et `character_count`, jamais `max_characters`. |
| Correction | `validation/chunk_set_validator.py` : nouveau contrôle `chunk_size_limit_respected` (code bloquant `CHUNK_SIZE_LIMIT_EXCEEDED`). Il reconstruit indépendamment les unités et groupes indivisibles, puis exige : groupe unique contenu dans le chunk ; dépassement limité aux séparateurs externes si le groupe tient seul (6.7) ; sinon groupe réellement surdimensionné, intact, non regroupé, avec un unique diagnostic `OVERSIZED_INDIVISIBLE_UNIT` correctement rattaché et mesuré (`measured_characters`, `max_characters`, `excess_characters`, positions, `element_ids`, gravité `WARNING`). Tout groupe surdimensionné doit être hébergé intact dans exactement un chunk. L'algorithme de segmentation n'a pas été modifié. |
| Tests | `tests/test_chunking_validator.py` : `TestMaxCharactersValidation` — 12 cas (taille exacte, groupe oversized correct, séparateurs internes, séparateurs externes/initiaux, chunk trop grand sans diagnostic, diagnostic sans groupe réel, faux `measured_characters`, faux `max_characters`, faux `excess_characters`, diagnostic sur le mauvais chunk, groupe divisé, dépassement fusionné non justifié). `tests/test_chunking_manager.py` : parcours complet jusqu'au `ChunkSet` public. |
| Résultat | `python -m pytest tests/test_chunking_validator.py -q` → code `0`, 51 passed ; `python -m pytest tests/test_chunking_manager.py -q` → code `0`, 14 passed. |
| Statut | COMPLETED |

### M.5 P2 — Types UUID des identifiants

| Information | Contenu |
|---|---|
| Défaut | **CONFIRMÉ.** `models/chunk.py` déclarait `chunk_id: object` et `chunk_set_id: object`, sans aucune validation runtime. |
| Contrat | Sections 8.1, 8.2 et 8.7. |
| Cause | Champs annotés `object` et absence de `__post_init__` sur `Chunk`. |
| Correction | `models/chunk.py` : `chunk_id: UUID` et `chunk_set_id: UUID`, avec refus runtime de toute valeur non `UUID`. `validation/chunk_set_validator.py` : nouveau contrôle `chunk_ids_typed` (code `CHUNK_ID_INVALID`) pour les candidats mutés hors contrat. Le manager reste l'unique générateur des UUID ; stratégie, assembleur et candidats n'en produisent toujours aucun. |
| Tests | `tests/test_chunking_models.py` : `TestChunkIdentifiers` — UUID valide, chaîne, entier, `None`, objet quelconque pour les deux champs. `tests/test_chunking_validator.py` : rejet d'un `chunk_id` et d'un `chunk_set_id` non UUID injectés par mutation. Les tests existants de doublon et d'ownership sont conservés. |
| Résultat | `python -m pytest tests/test_chunking_models.py tests/test_chunking_validator.py -q` → code `0`, 91 passed. |
| Statut | COMPLETED |

### M.6 P2 — Validation stricte des positions documentaires

| Information | Contenu |
|---|---|
| Défaut | **CONFIRMÉ.** `InputValidator._validate_elements()` comparait `start < 0`, `end < start` et `end > text_length` sans contrôler le type. Un flottant franchissait les comparaisons puis provoquait `TypeError` à l'extraction de tranche (encapsulée en `ChunkingExecutionError`) ; `True`/`False` étaient acceptés comme entiers. Les bornes source n'étaient pas contrôlées du tout. |
| Contrat | Sections 2.2, 2.4, 2.5, 10.3 et 11.4. |
| Cause | Absence de contrôle `type(value) is int` avant les comparaisons, et absence de validation des positions source. |
| Correction | `components/input_validator.py` : contrôle strict des deux bornes normalisées (`type(...) is int`, présence conjointe, `start >= 0`, `end >= start`, `end <= len(text)`), contrôle séparé des bornes source (types entiers non booléens, présence conjointe, valeur non négative, `source_end >= source_start`) sans aucune comparaison à `len(text)` ni conversion. Toute anomalie produit `INVALID_ELEMENT_OFFSETS` ; l'anomalie ne devient plus une exception inattendue. `DocumentElement` et `DocumentRepresentation` ne sont pas modifiés. |
| Tests | `tests/test_chunking_input_validator.py` : `TestStrictPositionTypes` — 17 cas (start/end flottants, `True`/`False`, chaîne, borne seule, borne négative, bornes inversées, borne hors texte, types source invalides, borne source seule, source négative/inversée, absence de positions acceptée, positions source supérieures à `len(text)` acceptées). `tests/test_chunking_manager.py` : une position flottante lève `InvalidChunkingInputError`, jamais `ChunkingExecutionError`. |
| Résultat | `python -m pytest tests/test_chunking_input_validator.py tests/test_chunking_manager.py -q` → code `0`, 61 passed. |
| Statut | COMPLETED |

### M.7 Vérification finale et cohérence des composants

| Commande | Code de sortie | Résultat |
|---|---:|---|
| `python -m pytest tests/test_chunking_*.py -q` | `0` | **329 passed** (258 avant le cycle, +71 tests de régression) |
| `python -m pytest -q` | `0` | **708 passed, 11 skipped** (637 + 71 ; aucun test supprimé, désactivé ou affaibli) |
| `python -m compileall -q app/modules/chunking` | `0` | OK |
| `git diff --check` | `0` | Aucune erreur d'espacement |

Cohérence vérifiée entre composants :

- `ChunkAssembler` produit des `ChunkElementReference` complètes ; `ChunkSetValidator`
  les compare désormais au `DocumentElement` d'origine, y compris les cellules vides
  référencées en contexte. Les tests d'intégration et la suite complète passent.
- `ChunkingManager` reste l'unique générateur des UUID et des ordinals ; `Chunk` refusa
  désormais tout identifiant non `UUID`, et le validateur le vérifie aussi.
- `InputValidator` rejette les positions non entières avant toute extraction ; les
  positions source restent préservées telles quelles, sans conversion.
- Le contrôle de taille du validateur reconstruit les groupes à partir des mêmes
  `StructuralUnit` que l'assembleur ; il n'introduit aucune règle de segmentation
  parallèle et accepte l'attribution des séparateurs de la section 6.7.
- Aucun test antérieur n'a été supprimé, désactivé ou affaibli, et aucune assertion
  existante n'a été modifiée : seuls 71 tests de régression ont été ajoutés.

### M.8 Statut du cycle

Tous les défauts sont corrigés et vérifiés. Le statut global reste **IN_PROGRESS** :
la conformité finale et l'acceptation de la Phase 1 relèvent de la revue indépendante du
propriétaire. Aucune opération Git n'a été effectuée.

## N. Procédure de reprise

1. Lire ce journal.
2. `git status --short` et vérifier les changements.
3. Relancer `python -m pytest tests/test_chunking_*.py -q` puis `python -m pytest -q`.
4. Comparer aux preuves de la section G.
5. Reprendre uniquement à la première étape non `COMPLETED` de la section E.

## O. Mission corrective — identifiants et ordre documentaire (2026-12-08)

Le chantier de correction a traité les cinq anomalies d'identifiants et de
rattachement. Le statut global demeure **IN_PROGRESS**, en attente de revue
indépendante.

| Anomalie | Correction vérifiée | Preuve |
|---|---|---|
| A1 | `ChunkSet` et `ChunkSetCandidate` refusent runtime tout `chunk_set_id` qui n'est pas une instance de `UUID`. | Tests négatifs/positif dans `tests/test_chunking_models.py`. |
| A2 | `chunk_ids_typed` contrôle aussi `candidate.chunk_set_id`, indépendamment de l'appartenance. | `tests/test_chunking_validator.py` vérifie que seul `chunk_ids_typed` échoue lorsque l'identifiant candidat et ceux des chunks sont pareillement mal typés. |
| A3 | `InputValidator` refuse les `element_id` non textuels avec `INPUT_INVALID_TYPE` bloquant, avant toute segmentation. | Tests négatifs sur entier et liste, et positif sur chaîne dans `tests/test_chunking_input_validator.py`. `DocumentElement` et `DocumentRepresentation` n'ont pas été modifiés. |
| A4 | Le manager utilise les positions uniquement si `start` et `end` sont présents ; une borne seule ne sert qu'à déclencher le rattachement fiable par `element_ids`. Sans information exploitable, `chunk_ids` reste vide. | Tests start seul, end seul, deux bornes, element IDs seuls et aucune information dans `tests/test_chunking_manager.py`. |
| A5 | `document_order_valid` contrôle l'ordre croissant des positions documentaires et la correspondance tuple/ordinal ; son échec produit `DOCUMENT_ORDER_VIOLATION`. | Tests positifs et négatifs dédiés dans `tests/test_chunking_validator.py`. |

Après arbitrage du propriétaire, §10.7 et §11.13 de
`docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md` ont été mis en cohérence avec les
19 contrôles de `REQUIRED_CHECKS`, dont `chunk_ids_typed`,
`chunk_size_limit_respected` et `document_order_valid`. §10.7 répertorie aussi
`CHUNK_SIZE_LIMIT_EXCEEDED`.

| Commande | Code | Résultat |
|---|---:|---|
| `python3 -m pytest -q tests/test_chunking_models.py tests/test_chunking_validator.py tests/test_chunking_input_validator.py tests/test_chunking_manager.py` | `0` | **172 passed** |
| `/tmp/rag-universal-test-env/bin/python -m pytest -q tests/test_chunking_*.py` | `0` | **352 passed** (environnement temporaire avec `pypdf` et `openpyxl`, absents du Python système) |

Aucun test n'a été supprimé, désactivé ou affaibli dans ce cycle. Aucune
modification n'a été apportée au module Preparation, aux extracteurs ou à la
stratégie Structure-aware. Aucun commit ni push n'a été effectué.
