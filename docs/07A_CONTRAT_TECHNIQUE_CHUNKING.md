# Document 07A — Contrat technique du module Chunking

| Métadonnée | Valeur |
|---|---|
| Projet | RAG Universal |
| Document de référence | `docs/07_CHUNKING_ET_EMBEDDINGS.md` |
| Identifiant | 07A |
| Version | 0.4 |
| Statut | VALIDATED |
| Périmètre | Phase 1 — Structure-aware Chunking exclusivement |
| Module cible | `app/modules/chunking/` |

> **État documentaire :** les sections 1 à 15 et les corrections transversales ont été approuvées au cours de la revue de conception. La version 0.3 avait été formellement validée après revue transversale. Cette version 0.4 résout les deux dépendances contractuelles qui empêchaient l'intégration de Fixed-Size : la sélection explicite des stratégies par le `ChunkingManager` (D1, §11.3, §11.14, §14.7) et la prise en charge de `CoveragePolicy.DECLARED_OVERLAP` par le validateur commun (D2, §8.6, §11.12, §11.13). La modification de cette version 0.4 a fait l'objet d'une nouvelle validation après résolution des dépendances D1 et D2 ; son statut est désormais `VALIDATED`. Il est enregistré dans `docs/STATUS.md`.

---

## 1. Objectif et périmètre

### 1.1 Objectif

Le module Chunking transforme un document préparé et normalisé en un ensemble de segments (`Chunk`) cohérents, exploitables par les étapes ultérieures du moteur RAG.

La segmentation doit respecter prioritairement la structure documentaire, préserver le contenu source normalisé, maintenir les relations hiérarchiques et conserver les informations de provenance disponibles.

Le résultat est indépendant du format initial du fichier et des technologies d'embedding, de recherche ou de génération.

### 1.2 Entrée officielle

L'unique entrée documentaire est la valeur :

`PreparationResult.normalized_document`

Son type est `DocumentRepresentation`. Le consommateur transmet directement cette valeur à `ChunkingManager.chunk()`. Le manager ne reçoit ni le `PreparationResult` complet, ni un fichier, ni un chemin, ni un texte séparé.

Les autres champs de `PreparationResult` ne constituent pas une entrée alternative. Chunking ne prétend pas avoir accès aux transformations, diagnostics intermédiaires ou historiques de Preparation qui ne figurent pas dans `DocumentRepresentation`.

### 1.3 Stratégie de la première phase

La seule stratégie implémentée en Phase 1 est **Structure-aware Chunking**. Elle exploite les titres, sections, paragraphes, listes, sous-listes, tableaux, lignes, cellules, légendes, ressources, relations hiérarchiques et ordre documentaire disponibles.

### 1.4 Stratégies futures

Le moteur est conçu pour accueillir ultérieurement trois stratégies supplémentaires :

| Stratégie | Statut | Rôle futur |
|---|---|---|
| Structure-aware Chunking | Phase 1 — seule stratégie active | Segmentation respectant la structure documentaire. |
| Recursive Chunking | Futur | Subdivision complémentaire des unités qui l'exigent. |
| Fixed-size Chunking | Futur | Segmentation gouvernée par une taille cible. |
| Semantic Chunking | Futur | Détermination de frontières selon la cohérence sémantique. |

Agentic Chunking est hors du périmètre actuel. Aucune autre stratégie ne peut être ajoutée sans décision et spécification distinctes.

### 1.5 Responsabilités et limites

Chunking est responsable de lire et contrôler le document normalisé, reconstruire sa structure exploitable, construire les unités structurelles, détecter les frontières, assembler les chunks, préserver leur contexte et leur provenance, calculer les empreintes, valider le résultat et retourner un `ChunkSet` valide.

Chunking n'est pas responsable de réextraire, nettoyer ou normaliser le document, modifier le document normalisé, générer des embeddings, indexer ou rechercher des chunks, appeler un LLM, persister les résultats, créer des endpoints ou afficher le pipeline dans le frontend.

### 1.6 Invariant d'intégrité

Le document normalisé est immuable. Chaque chunk représente une plage continue exacte de `normalized_document.text` :

`chunk.content == normalized_document.text[chunk.start:chunk.end]`

La Phase 1 produit une partition sans chevauchement : aucune portion n'est perdue, déplacée ou reproduite dans plusieurs chunks. Les stratégies futures pourront définir une politique de couverture différente uniquement dans leur propre spécification, sans modifier rétroactivement l'invariant Structure-aware.

---

## 2. Contrat d'entrée et modèle documentaire réel

### 2.1 `DocumentRepresentation`

Le modèle réel se trouve dans `app/modules/preparation/document_model.py`. Il expose :

| Champ | Type | Utilisation |
|---|---|---|
| `text` | `str` | Texte normalisé, source unique du contenu des chunks. |
| `document_id` | `str \| None` | Identité logique du document, si disponible. |
| `elements` | `tuple[DocumentElement, ...]` | Éléments documentaires structurés. |
| `provenance` | `Provenance` | Provenance générale. |
| `source_format` | `str \| None` | Format d'origine. |
| `source_length` | `int \| None` | Longueur de la source selon l'extracteur. |
| `resources` | `tuple[ResourceReference, ...]` | Ressources déclarées. |

Les champs facultatifs restent facultatifs. Chunking ne fabrique pas de valeurs absentes.

### 2.2 `DocumentElement`

Chaque élément expose :

- `element_id: str`
- `element_type: DocumentElementType`
- `content: str`
- `order: int`
- `start: int | None`
- `end: int | None`
- `source_start: int | None`
- `source_end: int | None`
- `level: int | None`
- `parent_id: str | None`
- `child_ids: tuple[str, ...]`
- `provenance: Provenance`
- `evidence: tuple[str, ...]`
- `recognition: RecognitionType`
- `confidence: float | None`
- `uncertain: bool`
- `resource: ResourceReference | None`
- `fidelity: Fidelity | None`

### 2.3 Types et métadonnées disponibles

`DocumentElementType` : `DOCUMENT`, `HEADING`, `PARAGRAPH`, `LIST`, `LIST_ITEM`, `TABLE`, `ROW`, `CELL`, `CAPTION`, `PAGE_BREAK`, `IMAGE`, `SECTION`, `OTHER`.

`RecognitionType` : `EXPLICIT`, `HEURISTIC`, `UNKNOWN`.

`Fidelity` : `FAITHFUL`, `PARTIAL`, `UNINTERPRETED`, `EXCLUDED`, `IMPOSSIBLE`.

`Provenance` expose `provider`, `extractor` et `metadata`. `ResourceReference` expose `identifier`, `mime_type`, `format`, `sha256`, `size_bytes` et `source`.

Ces champs sont conservés lorsqu'ils sont disponibles. Une reconnaissance heuristique conserve ses `evidence`, son `confidence` et son indicateur `uncertain`.

### 2.4 Source textuelle et validation des positions

`DocumentRepresentation.text` est l'unique source textuelle. `DocumentElement.content` sert à comprendre et contrôler la structure ; il ne constitue pas une source alternative.

`start` et `end` sont des indices de caractères dans le texte normalisé, avec borne initiale incluse et borne finale exclue. `source_start` et `source_end` concernent le fichier d'origine et ne doivent jamais être confondus avec les positions normalisées.

Pour tout élément possédant des positions, la plage doit être valide dans le texte normalisé.

Pour les éléments textuels, le contenu doit correspondre exactement à la tranche désignée :

`element.content == document.text[element.start:element.end]`

Exception : les éléments de type `LIST` et `TABLE` sont des conteneurs structurels dont le champ `content` peut être vide, tandis que leurs descendants portent le contenu textuel. Leur plage délimite leur périmètre structurel et ne constitue pas une unité textuelle autonome.

Cette exception ne s'étend pas aux types `ROW`, `CELL` ou `LIST_ITEM`, dont le contenu doit correspondre à leur plage respective.

Les éléments conteneurs doivent être parcourus sans perdre les éventuelles portions textuelles qui ne seraient pas représentées par leurs descendants.

Lorsqu'un élément ne possède pas de positions, aucune plage textuelle directe ne peut lui être attribuée par recherche approximative de son contenu dans le document. Ses métadonnées et relations structurelles restent néanmoins exploitables. Le texte non couvert par des plages fiables doit être traité comme du texte résiduel.

### 2.5 `source_length` et unités source

`source_length` est une longueur déclarée par le modèle d'entrée, mais son unité peut dépendre de l'extracteur (par exemple, octets du fichier original). Chunking ne doit donc **jamais** comparer systématiquement `source_length` à `len(text)` ni en déduire une conversion. La valeur est conservée telle quelle. Les positions source sont préservées telles quelles, sans interprétation ou conversion approximative. Chunking vérifie que `source_length` est absent ou représente une valeur entière non négative avant toute utilisation qui exige cette propriété. Il ne déduit aucune unité et ne compare pas cette valeur à la longueur du texte normalisé. Cette vérification relève du contrat d'entrée de Chunking ; elle ne suppose pas que `DocumentRepresentation` effectue déjà une validation complète du type à l'exécution.

### 2.6 Règles de structure

Les relations explicites utilisent conjointement `parent_id` et `child_ids`. Les deux déclarations doivent être compatibles ; Chunking ne choisit pas arbitrairement l'une contre l'autre. Chunking vérifie l'existence des références, leur réciprocité, l'unicité du parent et l'absence de cycles, même si ces contrôles ont déjà été effectués par un composant antérieur.

Un élément sans positions ne peut jamais être localisé par recherche de sa chaîne de contenu dans le texte, même si une occurrence semble unique : seules les bornes fournies par l'entrée localisent un élément. Le texte non couvert par des bornes fiables est traité comme résiduel.

L'ordre documentaire exploite les positions normalisées fiables, les relations parent-enfant et `order`. Les identifiants peuvent servir de dernier critère stable de départage uniquement lorsqu'aucune ambiguïté documentaire ne subsiste.

Les structures peuvent être partielles. L'absence d'une relation, d'une position ou d'une provenance n'est pas automatiquement une erreur. L'information absente reste absente ; elle ne doit pas être inventée.

---

## 3. Reconstruction de la hiérarchie documentaire

### 3.1 Objectif et résultat

Avant la segmentation, Chunking construit une représentation interne de l'organisation du document. Elle identifie les racines, les relations explicites, les conteneurs, les unités candidates, l'ordre de lecture et les contextes logiques de sections.

Cette structure interne n'altère jamais le `DocumentRepresentation` et ne constitue pas encore un `ChunkSet`.

### 3.2 Racine virtuelle

Une racine documentaire virtuelle est créée en mémoire. Elle regroupe les éléments sans parent explicite. Elle n'est pas ajoutée à `document.elements` et ne reçoit aucun identifiant documentaire artificiel.

### 3.3 Relations explicites

Le builder indexe les éléments par `element_id` et contrôle :

- références parent ou enfant inconnues ;
- relation déclarée d'un seul côté ;
- déclarations parent-enfant contradictoires ;
- enfant déclaré par plusieurs parents ;
- références répétées dans `child_ids` ;
- cycles directs ou indirects.

Toute contradiction empêchant de déterminer une hiérarchie fiable est bloquante. Aucune réparation, suppression de relation ou réaffectation silencieuse à la racine n'est autorisée.

L'absence de parent et d'enfants est permise. L'élément est rattaché à la racine virtuelle sans inventer de relation documentaire.

### 3.4 Contexte logique des titres

La hiérarchie explicite et le contexte de section déduit des titres sont deux informations distinctes. Chunking ne réécrit jamais l'arbre explicite pour le faire correspondre à la hiérarchie des titres.

Les titres `HEADING` sont ordonnés selon les positions normalisées fiables, puis `order`. Pour un titre de niveau connu, son parent logique est le titre précédent le plus proche dont le niveau est strictement inférieur. Les titres précédents de niveau égal ou supérieur sont retirés de la pile des ancêtres actifs.

Un saut de niveau est signalé lorsqu'un titre de niveau connu est plus profond que le niveau de son ancêtre actif le plus proche augmenté d'une unité. En l'absence d'ancêtre actif de niveau connu, aucun saut n'est déduit. Aucun titre intermédiaire n'est inventé. Un `HEADING` sans `level` crée une frontière de contexte de niveau inconnu : il devient le contexte courant inconnu, la pile des niveaux connus est réinitialisée, et aucun parent de titre n'est déduit pour lui. Ce contexte reste associé au contenu suivant jusqu'au prochain titre de niveau connu ou inconnu. Un titre de niveau connu ultérieur démarre une nouvelle reconstruction de pile à partir de son niveau ; seuls les liens explicites du document peuvent lui attribuer un parent documentaire.

### 3.5 Certitude

`recognition`, `confidence`, `evidence`, `uncertain` et `level` sont conservés. Un titre reconnu par heuristique peut servir de contexte avec son niveau de certitude d'origine ; il ne devient jamais explicitement reconnu du seul fait qu'il est utilisé par Chunking.

### 3.6 Rôle des types

`DOCUMENT` et `SECTION` peuvent être des conteneurs. `HEADING` est un repère de contexte et une unité textuelle candidate. `PARAGRAPH`, `LIST_ITEM`, `CELL` et `CAPTION` peuvent être des unités textuelles. `LIST`, `TABLE` et `ROW` organisent des descendants. `IMAGE` et `PAGE_BREAK` peuvent être des éléments structurels, des références de ressources ou des éléments portant un contenu textuel. `OTHER` n'est jamais assimilé automatiquement à un paragraphe.

Le type d'un élément constitue une indication de rôle, mais ne détermine pas à lui seul son traitement. Un élément possédant des enfants est parcouru comme conteneur, même si son type n'est pas un type de conteneur habituel. Son éventuel contenu propre doit également être conservé lorsqu'il n'est pas représenté par ses descendants.

La présence d'enfants ne justifie jamais la suppression du contenu propre d'un élément. Inversement, le contenu d'un conteneur ne doit pas être recompté lorsque ses descendants le représentent déjà. Chaque portion du texte documentaire doit être prise en compte une seule fois dans la segmentation.

### 3.7 Ordre déterministe

L'ordre de lecture est établi selon les règles suivantes :

1. Les positions normalisées fiables déterminent prioritairement l'ordre textuel lorsqu'elles permettent de comparer les éléments.
2. Lorsqu'une relation parent-enfant valide existe, le parent précède ses descendants dans le parcours, y compris lorsque leurs positions de départ sont identiques.
3. `order` départage les éléments indépendants uniquement lorsque sa valeur permet d'établir leur ordre sans ambiguïté. Une valeur dupliquée ne constitue pas un critère de départage suffisant.
4. `element_id` peut servir de dernier critère technique de stabilité uniquement lorsque l'ordre documentaire est déjà déterminé ou que le départage n'a aucune incidence sur l'attribution du texte.

Deux éléments frères possédant des plages non vides qui se chevauchent provoquent un diagnostic bloquant. Cette règle ne s'applique pas aux chevauchements entre un parent et ses descendants lorsque leurs relations hiérarchiques sont valides.

Des éléments sans positions peuvent être ordonnés par `order` lorsque celui-ci détermine sans ambiguïté leur ordre. Si cet ordre ne peut pas être établi de manière fiable, l'attribution du texte qui en dépend est rejetée.
## 4. Construction des unités structurelles

### 4.1 Objectif

Une unité structurelle représente une portion cohérente du document identifiée selon son contenu, sa nature et ses relations. Elle n'est pas encore un chunk. Les unités sont construites avant la détection des frontières et leur assemblage.

### 4.2 Contrat interne `StructuralUnit`

Chaque unité conserve au minimum :

- type d'unité et indication de contenu résiduel éventuel (`kind=residual`) ;
- plage normalisée `start` / `end` lorsqu'elle est connue ;
- identifiants des éléments documentaires associés (`element_ids`) ;
- unité structurelle parente et unités enfants ;
- ancêtres explicites et chemin de contexte des titres ;
- ordre documentaire ;
- identifiants des ressources associées (`resource_ids`) ;
- état indivisible (`atomic`) ou identifiant de groupe indivisible.

Les métadonnées documentaires — notamment provenance, reconnaissance, confiance, incertitude, preuves et fidélité — ne sont pas recopiées dans `StructuralUnit`. Elles restent portées par les `DocumentElement` d'origine et sont accessibles par leurs `element_ids`. Les références de ressources sont conservées par leurs identifiants ; les objets `ResourceReference` restent dans la représentation documentaire.

Les diagnostics éventuellement produits pendant la construction des unités sont portés par `StructuralUnitBuildResult.diagnostics`, et non par chaque `StructuralUnit`.

Le texte n'est jamais réécrit. Pour une unité textuelle localisée, son contenu est toujours la tranche exacte du texte normalisé.

### 4.3 Titres et paragraphes

Un titre est une unité textuelle et un repère de contexte. Il est conservé une seule fois dans le contenu du premier chunk de sa section ; les chunks suivants référencent ce contexte en métadonnées sans répéter le texte du titre. Il est lié à sa première unité de contenu éligible, déterminée conformément aux règles de la section 5.3, par un groupe d'attachement indivisible, y compris si ce groupe dépasse la taille cible.

Chaque paragraphe est une unité indivisible. Deux paragraphes adjacents restent distincts à cette étape ; leur regroupement est décidé par l'assembleur.

### 4.4 Listes

La structure `LIST → LIST_ITEM → sous-liste éventuelle` est conservée. Les marqueurs textuels présents dans la source normalisée sont préservés. Un groupe indivisible de liste comprend un élément parent et tous ses descendants de sous-liste qui en dépendent. Une liste ou un parent conteneur ne reproduit pas le texte des descendants. Les éléments sans positions conservent leur référence, sans contenu reconstruit artificiellement.

### 4.5 Tableaux

La structure `TABLE → ROW → CELL` est conservée, y compris les tableaux imbriqués lorsque l'entrée les représente. L'ordre des lignes et des cellules, les cellules vides représentées et les métadonnées de colonnes/en-têtes sont préservés. Une ligne complète est indivisible ; une cellule n'est jamais coupée. Le contenu des conteneurs n'est pas ajouté une seconde fois à celui des cellules.

### 4.6 Légendes, images et ressources

Une légende est une unité indépendante, sauf association explicite et vérifiable avec un tableau ou une ressource. La proximité textuelle seule ne prouve pas une association.

Pour une légende associée à une image ou à une ressource non textuelle, la légende et la référence de ressource forment un groupe associé.

Pour une légende associée à un tableau segmentable, la légende est attachée à la première ligne du tableau (ou au premier contenu tabulaire). Les chunks suivants peuvent contenir d'autres lignes et conservent la référence au tableau sans répéter le texte de la légende.

Une image sans portion textuelle ne génère pas de chunk textuel artificiel. Sa `ResourceReference` et son association explicite peuvent être conservées dans les références du chunk concerné. Aucune OCR, reconnaissance visuelle, ouverture de ressource ou génération de description n'est effectuée.

### 4.7 Conteneurs et texte résiduel

Les conteneurs organisent les descendants et ne dupliquent pas leur texte. Le moteur identifie cependant toute portion de texte du conteneur qui n'est pas représentée par ses descendants exploitables.

Tout texte significatif du document normalisé non couvert par une unité textuelle identifiée est conservé sous forme d'unité résiduelle. Les unités résiduelles sont déterminées par le complément des plages fiables dans le texte normalisé ; aucune recherche de chaîne, même si elle ne trouve qu'une occurrence, ne sert à inventer les positions d'un élément sans bornes.

Chaque plage complémentaire continue est classifiée selon son contenu : si elle contient au moins un caractère pour lequel `str.isspace()` retourne `False`, elle constitue une unité résiduelle. Les espaces, tabulations et retours à la ligne inclus dans cette même plage restent associés à l'unité résiduelle. Si tous ses caractères satisfont `str.isspace()`, elle constitue uniquement une plage de séparateurs : elle ne crée aucune unité résiduelle et est traitée conformément à la section 6.7.

Une unité résiduelle ne reçoit pas de type sémantique inventé. Un élément structurel vide (`start == end`) est conservé comme référence structurelle, mais ne forme pas à lui seul une unité textuelle ni un chunk.

Si la représentation ne contient aucun élément, le texte intégral non blanc est représenté comme une unité résiduelle unique, sans classification sémantique. Un texte vide ou composé uniquement de caractères blancs est rejeté en entrée.

### 4.8 `OTHER` et `PAGE_BREAK`

Un `OTHER` textuel correctement localisé peut devenir une unité générique ; un `OTHER` avec descendants est traité comme conteneur ; un `OTHER` insuffisamment interprété est conservé sans classification forcée.

`PAGE_BREAK` est un signal structurel et une frontière candidate, pas un chunk autonome. Un marqueur présent dans le texte normalisé reste attribué exactement une fois à une portion de chunk.

### 4.9 Couverture interne et absence de duplication

La construction des unités doit permettre d'identifier chaque portion textuelle significative sans compter plusieurs fois les plages parent-enfant qui se recouvrent légitimement. Le contenu propre d'un conteneur est distinct du texte couvert par ses descendants. Les plages indépendantes contradictoires sont bloquantes.

---

## 5. Détection des frontières

### 5.1 Principe

Une frontière candidate est une position entre deux unités structurelles compatibles avec une séparation. Elle est déterminée par la structure, pas uniquement par la longueur en caractères ou en tokens.

### 5.2 Catégories

**Frontières majeures (`section`) :** avant chaque unité `HEADING`, quel que soit son niveau (`level` connu ou absent), ainsi qu'entre blocs explicitement identifiés comme sections indépendantes. Ces frontières sont obligatoires (`mandatory`).

**Frontières internes :** entre paragraphes, entre groupes d'éléments frères complets, entre lignes complètes de tableau et entre unités indépendantes d'une même section. Elles sont permises (`permitted`), sauf règle structurelle plus forte ou appartenance à un groupe indivisible.

**Frontières complémentaires :** sauts de page, transitions de type, limites d'unités résiduelles et séparations sans relation structurelle explicite. Elles sont permises (`permitted`), sauf règle structurelle plus forte.

### 5.3 Sections et titres

Deux sections indépendantes ne sont pas fusionnées uniquement pour remplir un chunk. Chaque `HEADING` ouvre un nouveau contexte de section et impose une frontière de type `section`, de disposition `mandatory`, avant lui, quel que soit son niveau (`level` connu ou absent). Cette obligation s'applique dès qu'une unité textuelle précède le titre ; aucune frontière externe n'est créée avant la première unité textuelle du document. Le rattachement du titre à sa première unité de contenu concerne le contenu qui le suit et ne supprime jamais la frontière obligatoire qui précède ce titre. Le titre appartient au premier chunk de sa section, lorsqu'un contenu associé existe. Il n'est pas répété dans les chunks suivants ; son contexte reste disponible sous forme de métadonnée.

Un titre isolé est conservé. Aucun titre ne peut être ajouté artificiellement à un chunk éloigné.

Pour chaque `HEADING`, le groupe d'attachement comprend le titre et la première unité textuelle non titrée qui le suit dans l'ordre documentaire, à condition qu'elle appartienne à son contexte de section et précède le prochain `HEADING`. Les unités conteneurs `list_group` et `table_group`, qui organisent leurs descendants sans porter leur contenu textuel, ne constituent pas des unités textuelles candidates, même lorsqu'elles possèdent des bornes structurelles englobantes. Ces bornes ne remplacent pas les unités textuelles enfants. Tout contenu propre du conteneur non représenté par ses descendants est traité comme une unité résiduelle conformément à la section 4.7. Les références purement structurelles dépourvues de contenu textuel ne sont pas non plus prises en compte pour déterminer cette première unité. Le moteur n'ignore jamais une unité textuelle afin d'en chercher une autre éligible : si la première unité textuelle n'appartient pas aux types éligibles détaillés ci-dessous, notamment si elle est de type `caption` ou `other_text`, le titre reste isolé et aucun rattachement automatique à une unité ultérieure n'est effectué.

L'unité attachée est indivisible selon son type :

- paragraphe : le paragraphe complet ;
- liste : le premier `list_item_group` complet, comprenant son élément parent et ses descendants de sous-liste dépendants ;
- tableau : la première `table_row` complète, comprenant toutes ses cellules ;
- contenu résiduel : la première unité résiduelle complète.

Les conteneurs `list_group` et `table_group` ne sont jamais rendus indivisibles dans leur ensemble par le rattachement du titre. La segmentation ultérieure des autres groupes de liste et lignes de tableau reste possible conformément à leurs règles respectives.

Les unités `caption` et `other_text` ne sont pas éligibles au rattachement automatique du titre. Elles restent soumises à leurs règles d'indivisibilité et à leurs associations explicites.

Si un autre `HEADING` apparaît avant toute unité de contenu textuelle non titrée, le titre précédent reste isolé. Le nouveau titre ouvre son propre groupe d'attachement avec son premier contenu.

Le titre et l'unité attachée partagent le même `indivisible_group_id`. Le groupe doit rester contigu et être assemblé en une seule opération. Si sa taille dépasse `max_characters`, il reste intact et le dépassement est signalé.

### 5.4 Paragraphes

Un paragraphe est indivisible en Phase 1. Une frontière peut exister avant ou après le paragraphe, jamais à l'intérieur. Les séparateurs restent dans les plages finales selon la règle d'attribution de la section 6.

### 5.5 Listes

Une frontière est autorisée entre groupes d'éléments frères complets. Un élément parent reste lié à sa sous-liste indivisible. Le titre de section reste lié à sa première unité de contenu éligible, conformément au groupe d'attachement défini à la section 5.3. Une frontière ne peut pas détacher une sous-liste de son parent dans la Phase 1. Les marqueurs et séparateurs du texte normalisé sont préservés.

### 5.6 Tableaux

Un tableau peut être conservé dans un chunk ou réparti uniquement entre lignes complètes. Une ligne ne peut pas être divisée ; une cellule ne peut jamais être coupée. L'identité du tableau et les métadonnées d'en-tête disponibles sont conservées. Le texte de l'en-tête n'est pas répété dans le contenu source des chunks suivants.

### 5.7 Légendes et ressources associées

Une légende et une image/ressource non textuelle explicitement associée sont référencées ensemble dans le chunk de la légende. Pour un tableau explicitement associé, la légende est placée dans le premier chunk tabulaire et rattachée à la première ligne (ou au premier contenu tabulaire) ; le tableau peut ensuite être réparti entre lignes complètes. Les chunks tabulaires suivants conservent la référence au tableau, sans répéter le texte de la légende. Aucune association n'est inférée de la seule proximité.

### 5.8 Sauts de page

Un saut de page est une frontière candidate, pas une obligation de créer un nouveau chunk. Il ne coupe pas une unité documentaire qui se poursuit à travers la page. Le marqueur textuel est attribué exactement une fois.

### 5.9 Unités indivisibles

En Phase 1, les unités suivantes ne sont jamais divisées : paragraphe, titre, groupe de liste parent avec ses descendants dépendants, ligne de tableau, groupe explicitement associé, unité résiduelle identifiée. Une cellule est toujours indivisible. Les futures stratégies nécessitant une subdivision feront l'objet de leurs spécifications propres.

### 5.10 Limite de responsabilité

`BoundaryDetector` identifie les frontières structurelles obligatoires, permises ou interdites, leur type, leur position et les relations concernées. Il ne reçoit pas la configuration de taille, ne mesure pas les candidats et ne produit pas les diagnostics de dépassement de taille. Ces responsabilités appartiennent à `ChunkAssembler`.

---

## 6. Assemblage des unités en chunks

### 6.1 Principe

L'assembleur regroupe des unités structurelles adjacentes lorsqu'elles sont compatibles et qu'aucune frontière obligatoire ne les sépare. Le regroupement est déterministe et s'effectue de gauche à droite.

### 6.2 Continuité

Chaque chunk correspond à une seule plage continue `[start, end)` du texte normalisé. Aucune concaténation de portions éloignées, réorganisation, réécriture ou suppression n'est autorisée.

`content = document.text[start:end]` est la seule méthode de construction du contenu.

### 6.3 Règle d'assemblage déterministe

L'algorithme suit un parcours glouton de gauche à droite. Les contraintes structurelles déterminent d'abord les séparations autorisées. La limite `max_characters` intervient ensuite uniquement pour décider de fermer un chunk à une frontière où la séparation est permise.

L'assembleur traite toujours une unité atomique ou un groupe indivisible complet comme une seule opération d'ajout. Il ne décide jamais de l'ajout membre par membre d'un même groupe.

L'ordre des opérations est normatif :

1. Parcourir les unités textuelles dans l'ordre documentaire et constituer les groupes indivisibles contigus à partir de `indivisible_group_id`. Une unité atomique sans groupe constitue un groupe d'une seule unité.

2. Vérifier la cohérence structurelle des groupes : les membres d'un même groupe doivent être contigus, chaque unité atomique doit être conservée intégralement et aucune frontière `mandatory` ne peut être traversée par un groupe indivisible.

3. Vérifier les frontières entre groupes consécutifs. Une frontière `mandatory` impose la fermeture du chunk courant avant le groupe suivant. Une frontière `forbidden` exige que les unités concernées appartiennent au même groupe indivisible contigu ; une frontière `forbidden` entre deux groupes distincts constitue une anomalie structurelle bloquante. Une frontière `permitted` autorise une séparation si l'assemblage le nécessite.

4. Traiter chaque groupe indivisible comme une opération complète. Mesurer sa plage textuelle, séparateurs internes compris, avec `len(document.text[group_start:group_end])`.

5. Si le groupe dépasse à lui seul `max_characters`, fermer préalablement tout chunk courant non vide, placer le groupe complet dans un chunk dédié et émettre `OVERSIZED_INDIVISIBLE_UNIT`. Aucun membre du groupe ne peut être réparti entre plusieurs chunks.

6. Si le groupe tient seul dans `max_characters`, mais que son ajout au chunk courant dépasserait cette limite, fermer le chunk courant avant le groupe uniquement si la frontière correspondante est `permitted`. Le groupe devient alors le début du chunk suivant, sans diagnostic de dépassement.

7. Si la frontière est `mandatory`, le chunk précédent doit déjà être fermé avant l'ajout du groupe, indépendamment de la limite de taille. Si la frontière est `forbidden`, les unités concernées doivent déjà avoir été réunies dans le même groupe indivisible ; aucune fermeture ne peut être effectuée à cet endroit.

8. Ajouter le groupe intégralement au chunk courant lorsqu'il respecte les contraintes structurelles et la limite de taille. Un groupe dépassant seul la limite est traité selon l'exception définie à l'étape 5.

9. Ne jamais produire de chunk vide, sauter un groupe ou réordonner les unités pour améliorer le remplissage.

Une contradiction entre une frontière `mandatory` et l'appartenance à un même groupe indivisible est bloquante. L'assembleur ne choisit jamais silencieusement l'une des deux règles.

Les séparateurs situés entre les membres d'un même groupe indivisible sont inclus dans la mesure du groupe. Les séparateurs précédant le premier membre et suivant le dernier membre sont attribués selon la règle de la section 6.7 ; ils ne doivent pas entraîner artificiellement le diagnostic `OVERSIZED_INDIVISIBLE_UNIT` pour un groupe qui tient seul dans la limite.

La limite `max_characters` ne peut jamais justifier la séparation d'un groupe indivisible ni la fusion de sections séparées par une frontière obligatoire. Deux sections indépendantes ne sont jamais fusionnées. Une section volumineuse peut produire plusieurs chunks qui conservent leur contexte hiérarchique.

### 6.4 Titres

Le titre introduisant une section figure dans le contenu du premier chunk de cette section. Il n'est pas répété dans les chunks suivants. Ceux-ci conservent les références contextuelles appropriées en métadonnées.

### 6.5 Listes et tableaux

Un chunk peut regrouper plusieurs éléments frères complets d'une liste, mais ne peut pas détacher un groupe parent/sous-liste déclaré indivisible. Un groupe trop volumineux est conservé intact dans son propre chunk.

Un tableau peut être dans un chunk ou réparti entre lignes complètes. Chaque ligne et toutes ses cellules restent dans le même chunk. L'identité du tableau, les en-têtes disponibles et le contexte tabulaire sont référencés sans duplication du texte dans `content`.

### 6.6 Ressources et unités résiduelles

Les ressources explicitement associées sont référencées sans charger leur binaire. Une légende associée à un tableau est jointe au premier chunk de ce tableau, avec la première ligne ou le premier contenu tabulaire ; elle n'est pas répétée dans les chunks suivants. Les unités résiduelles sont assemblées avec des unités adjacentes uniquement si le contexte est compatible ; leur origine résiduelle reste visible.

### 6.7 Attribution des séparateurs

Les espaces, tabulations, retours à la ligne et autres séparateurs du texte normalisé appartiennent au contenu à couvrir. Les plages complémentaires composées exclusivement de caractères pour lesquels `str.isspace()` retourne `True` sont classifiées comme séparateurs et représentées par des `ChunkContentSpan` avec `origin=separator`. Elles ne constituent ni une unité résiduelle ni une `StructuralUnit`.

L'attribution est déterministe : les séparateurs entre deux unités sont attribués au chunk qui précède la frontière ; les caractères précédant la première unité vont au premier chunk ; les caractères finaux vont au dernier chunk. Les séparateurs déjà inclus dans une plage résiduelle contenant du texte non blanc conservent l'origine `residual` de cette plage. Les caractères attribuables à un `DocumentElement` conservent l'origine `document_element`.

Aucun chunk constitué uniquement de séparateurs n'est créé lorsqu'une attribution à un chunk voisin est possible.

### 6.8 Plages et ordre

Les plages finales sont ordonnées, disjointes en Phase 1, dans les limites du texte. Chaque caractère est attribué exactement une fois. Les chunks sont ordonnés selon leur `start`, et leurs ordinals consécutifs suivront cet ordre.

### 6.9 Contenu et contexte

Les références des éléments effectivement représentés dans le contenu sont séparées des références contextuelles nécessaires à l'interprétation. Le texte de contexte n'est jamais inséré artificiellement dans `content`.

### 6.10 Résultat intermédiaire

L'assembleur produit des `ChunkCandidate` internes, sans UUID final et sans `chunk_set_id`. Chaque candidat contient les plages, le contenu exact, les `content_spans`, les références représentées, les références contextuelles, les unités sources et les mesures. Les diagnostics sont retournés séparément dans `ChunkAssemblyResult`. Il ne construit pas le `ChunkSet` public.

---

## 7. Configuration, mesure et dépassement

### 7.1 Unité de mesure

La Phase 1 mesure exclusivement les points de code Unicode Python avec `len(chunk.content)`. Ce nombre ne représente ni les octets UTF-8, ni les mots, ni les tokens, ni les graphèmes visuels. Tous les caractères contenus dans la plage, y compris espaces, tabulations et retours à la ligne, sont comptés.

La chaîne utilisée pour les empreintes doit être encodable strictement en UTF-8. Une chaîne contenant des substituts Unicode isolés qui empêchent cet encodage est rejetée explicitement avec `INPUT_UTF8_ENCODING_INVALID`, encapsulé dans `InvalidChunkingInputError`.

### 7.2 Configuration

`ChunkingConfiguration` comporte un seul paramètre de segmentation configurable en Phase 1 :

`max_characters: int`

Il est obligatoire, doit être un entier strictement positif et ne possède aucune valeur par défaut cachée. La valeur est fournie explicitement par l'appelant et enregistrée dans le `ChunkSet`. La validation utilise une vérification stricte du type entier : les booléens sont rejetés, même si `bool` est une sous-classe de `int` en Python (`type(value) is int` ou contrôle équivalent).

L'unité `unicode_code_points` est fixée par le contrat, pas choisie par l'appelant. Aucun paramètre `overlap` ou `overlap_characters` n'existe dans la configuration de Structure-aware. L'absence de chevauchement est un invariant de cette stratégie, pas une option.

Les paramètres propres à une autre stratégie sont définis exclusivement par le contrat technique de cette stratégie. Leur présence éventuelle dans `ChunkingConfiguration` ne produit aucun effet pour Structure-aware et ils ne sont validés qu'après résolution de la stratégie concernée (§11.3).

### 7.3 Mesure d'un candidat

La mesure porte sur la plage textuelle complète qui constituera le chunk :

`len(document.text[candidate_start:candidate_end])`

Elle comprend les unités et les séparateurs réellement attribués. Elle n'est jamais obtenue en additionnant les longueurs des `DocumentElement.content`.

Avant l'ajout, l'assembleur mesure également chaque unité atomique ou groupe indivisible complet : `len(document.text[group_start:group_end])`. Le dépassement `OVERSIZED_INDIVISIBLE_UNIT` est déterminé par cette mesure isolée, et non par la taille du chunk courant augmenté du groupe. Un groupe qui tient seul mais ne tient pas dans le chunk courant provoque seulement la fermeture du chunk courant avant son ajout.

### 7.4 Regroupement et saturation

Un candidat est accepté si sa taille est inférieure ou égale à `max_characters`, sous réserve des frontières structurelles. Si l'ajout de l'unité suivante dépasse la limite, le chunk courant est fermé avant cette unité.

Aucune taille minimale n'est imposée. Une frontière structurelle peut produire un chunk plus court que la cible.

### 7.5 Unité indivisible trop volumineuse

Si une unité indivisible dépasse seule `max_characters`, elle est conservée intégralement dans un chunk distinct. L'assembleur émet `OVERSIZED_INDIVISIBLE_UNIT` avec taille mesurée, limite, dépassement, chunk et éléments concernés. Ce diagnostic est `WARNING` et n'invalide pas à lui seul le ChunkSet.

Aucun Recursive Chunking, Fixed-size Chunking, découpage, résumé, réécriture ou suppression n'est déclenché.

### 7.6 Absence de chevauchement

En Phase 1, donc pour Structure-aware, les plages des chunks sont disjointes et forment une partition complète du texte. Aucun caractère n'est recopié d'un chunk au suivant. C'est la politique `disjoint` définie à la section 8.6. Une politique `declared_overlap` relève exclusivement du contrat de la stratégie qui la déclare et n'affecte pas cet invariant.

### 7.7 Configuration conservée

Le `ChunkSet` conserve la configuration exacte utilisée, comprenant `max_characters` et l'unité fixe `unicode_code_points`. Il ne contient aucun paramètre de chevauchement configurable.

---

## 8. Contrats de sortie : modèles et invariants

### 8.1 Identifiants et cycle de finalisation

`ChunkSet` et `Chunk` possèdent chacun un UUID. Le manager est l'unique responsable de la génération des UUID définitifs, du `chunk_set_id`, des `chunk_id` et des ordinals.

Cycle obligatoire :

1. La stratégie retourne des `ChunkCandidate` sans identifiants définitifs.
2. Le manager génère un `chunk_set_id`.
3. Le manager attribue un UUID unique à chaque candidat et des ordinals consécutifs à partir de zéro.
4. Le manager construit les objets `Chunk` associés à ce `chunk_set_id`.
5. Le manager assemble un `ChunkSetCandidate` avec chunks, empreintes, stratégie, configuration et diagnostics.
6. `ChunkSetValidator` valide le candidat et retourne un rapport.
7. Si le rapport est invalide, le manager lève `ChunkSetValidationError` et ne retourne aucun ChunkSet public.
8. Si le rapport est valide, le manager construit le `ChunkSet` immuable final avec ce rapport.

La stratégie n'attribue pas d'identifiants définitifs et ne finalise pas le `ChunkSet`.

### 8.2 `Chunk`

| Attribut | Type | Obligatoire | Règle |
|---|---|---:|---|
| `chunk_id` | `UUID` | Oui | Unique. |
| `chunk_set_id` | `UUID` | Oui | Propriétaire exclusif. |
| `ordinal` | `int` | Oui | De zéro à N-1, sans trou. |
| `content` | `str` | Oui | Exactement `document.text[start:end]`. |
| `start` | `int` | Oui | Borne normalisée incluse. |
| `end` | `int` | Oui | Borne normalisée exclue, `start < end`. |
| `character_count` | `int` | Oui | Égal à `len(content)`. |
| `content_spans` | `tuple[ChunkContentSpan, ...]` | Oui | Partition interne du contenu. |
| `represented_elements` | `tuple[ChunkElementReference, ...]` | Oui | Éléments dont le contenu ou la portion est représenté. |
| `context_elements` | `tuple[ChunkElementReference, ...]` | Oui | Éléments de contexte non reproduits dans `content`. |

Un chunk doit contenir au moins un caractère non blanc. Les espaces et séparateurs qu'il contient restent conservés.

### 8.3 `ChunkContentSpan`

Chaque chunk possède une séquence ordonnée de `ChunkContentSpan` qui explique l'origine de chaque portion de son contenu.

| Attribut | Type | Règle |
|---|---|---|
| `start` | `int` | Position absolue dans le texte normalisé. |
| `end` | `int` | Position finale exclusive, `start < end`. |
| `origin` | `ContentSpanOrigin` | `document_element`, `residual` ou `separator`. |
| `element_id` | `str \| None` | Obligatoire si `origin=document_element`, absent si `residual` ou `separator`. |

Les spans, ordonnés par position, partitionnent exactement `[chunk.start, chunk.end)` : le premier commence à `chunk.start`, chaque span suivant commence à la fin du précédent, et le dernier finit à `chunk.end`. Aucun vide, chevauchement ou trou n'est permis. Tout span `document_element` doit référencer un `element_id` présent dans `represented_elements`. Tout élément référencé par un span de contenu doit apparaître une seule fois dans `represented_elements` ; une ressource sans texte relève de `context_elements`.

Un caractère attribuable de manière fiable à un élément textuel est représenté par un span `document_element` référençant cet élément.

Une plage complémentaire continue non couverte par les éléments documentaires est classifiée selon la règle suivante :

- `residual` : la plage contient au moins un caractère pour lequel `str.isspace()` retourne `False`. Tous les caractères de cette plage, y compris ses espaces internes, conservent cette origine.
- `separator` : tous les caractères de la plage satisfont `str.isspace()`. La plage est composée exclusivement de séparateurs et ne correspond à aucune unité résiduelle.

Les valeurs `document_element`, `residual` et `separator` sont mutuellement exclusives. `separator` ne correspond jamais à une `StructuralUnit` : il identifie uniquement l'origine d'une portion de texte dans un `ChunkContentSpan`.

Les plages conteneur/descendant ne sont jamais comptées deux fois : le span textuel est attribué à l'unité textuelle la plus précise qui le représente sans duplication.

### 8.4 `ChunkElementReference` et contexte

Chaque référence contient les champs d'origine disponibles : `element_id`, `element_type`, `order`, `start`, `end`, `source_start`, `source_end`, `level`, `parent_id`, `child_ids`, `provenance`, `evidence`, `recognition`, `confidence`, `uncertain`, `resource` et `fidelity`. Le champ `level` est de type `int | None` et conserve la valeur originale lorsqu'elle est disponible ; un niveau absent reste `None` et n'est jamais recalculé ni inféré.

Elle contient également :

- `context_roles: tuple[ContextRole, ...]` ;
- `context_text: str | None`.

`ContextRole` prend les valeurs `explicit_ancestor`, `heading_context`, `structural_container`, `associated_resource`. `context_roles` est vide dans `represented_elements` et non vide dans `context_elements`.

`represented_elements` référence les éléments effectivement représentés par le contenu et n'utilise pas de `context_text`. `context_elements` référence les éléments non reproduits dans le contenu et porte un ou plusieurs rôles de contexte. Un même `element_id` ne peut pas apparaître dans les deux collections du même chunk. Les références contextuelles sont uniques et ordonnées de la racine contextuelle vers le contexte le plus profond. Tous les rôles applicables sont conservés sur une seule référence.

`context_text`, lorsqu'il est présent, est une copie exacte du texte de l'élément de contexte et reste une métadonnée. Il n'est jamais inclus dans `content` ni dans `character_count`.

Une ressource non textuelle explicitement associée peut être représentée par une référence contextuelle portant `associated_resource`, sans prétendre que son contenu binaire figure dans le texte du chunk.

### 8.5 `ChunkSet`

| Attribut | Type | Obligatoire | Description |
|---|---|---:|---|
| `chunk_set_id` | `UUID` | Oui | Identifiant de cette exécution. |
| `document_id` | `str \| None` | Oui | Identité logique reçue, éventuellement absente. |
| `schema_version` | `str` | Oui | Version du contrat des modèles. |
| `input_sha256` | `str` | Oui | Empreinte du texte normalisé. |
| `input_representation_sha256` | `str` | Oui | Empreinte de la représentation complète. |
| `representation_fingerprint_version` | `str` | Oui | Version du format canonique. |
| `input_character_count` | `int` | Oui | `len(document.text)`. |
| `source_format` | `str \| None` | Oui | Format d'origine disponible. |
| `document_provenance` | `Provenance` | Oui | Provenance générale. |
| `resources` | `tuple[ResourceReference, ...]` | Oui | Ressources d'entrée. |
| `strategy` | `str` | Oui | Nom de la stratégie effectivement exécutée. |
| `strategy_version` | `str` | Oui | Version explicite de la stratégie. |
| `configuration` | `ChunkingConfiguration` | Oui | Configuration exacte. |
| `coverage_policy` | `CoveragePolicy` | Oui | Politique déterminée par le manager (§11.3). |
| `chunks` | `tuple[Chunk, ...]` | Oui | Chunks ordonnés. |
| `diagnostics` | `tuple[ChunkingDiagnostic, ...]` | Oui | Diagnostics non bloquants du résultat valide. |
| `validation_report` | `ChunkSetValidationReport` | Oui | Rapport final valide. |
| `created_at` | `datetime` | Oui | Date UTC avec fuseau. |

`schema_version` et `strategy_version` sont indépendantes. Pour la première livraison, les valeurs initiales sont respectivement `1.0.0` et `1.0.0`. Toute évolution suit une version explicite.

### 8.6 Politiques de couverture

`CoveragePolicy` définit :

- `disjoint` : plages disjointes formant une partition complète du texte normalisé ; aucun caractère n'est représenté dans deux chunks ;
- `declared_overlap` : couverture complète sans trou, avec un chevauchement expressément déclaré et défini par la spécification de la stratégie qui l'utilise. Seules les intersections produites par la règle de progression déclarée par cette stratégie sont autorisées ; toute autre intersection est un chevauchement non déclaré.

La politique n'est jamais déduite du nombre de chunks produits ni d'une observation approximative de leurs intervalles. Elle est déterminée par le `ChunkingManager` à partir de la stratégie sélectionnée et de sa configuration validée, selon la correspondance définie à la section 11.3, puis inscrite dans `ChunkSetCandidate.coverage_policy`.

Structure-aware utilise exclusivement `disjoint`. Une stratégie ne peut utiliser `declared_overlap` que si son propre contrat technique a été validé et y définit la règle exacte de progression, la valeur attendue de chaque intersection et les contrôles correspondants. L'usage de cette politique est donc limité aux stratégies dont le contrat est validé ; elle ne modifie pas l'invariant Structure-aware et ne vaut pas autorisation d'implémentation.

### 8.7 Identité et appartenance

`document_id` est préservé s'il existe ; il n'est jamais fabriqué, déduit du nom de fichier, du chemin ou de l'ID d'ingestion. Chaque chunk appartient à un seul ChunkSet : `chunk.chunk_set_id == chunk_set.chunk_set_id`. Les `chunk_id` sont uniques et les ordinals consécutifs.

### 8.8 Empreinte textuelle

`input_sha256 = SHA256(document.text.encode("utf-8", errors="strict"))`.

Elle identifie le texte normalisé et ne remplace pas `document_id`.

### 8.9 Empreinte de représentation

La représentation complète inclut tous les champs de `DocumentRepresentation` : `text`, `document_id`, `elements`, `provenance`, `source_format`, `source_length`, `resources`, ainsi que tous les champs imbriqués de chaque élément, provenance et ressource.

La sérialisation canonique `document-representation-c14n-v1` est définie comme suit :

1. Construire explicitement une projection JSON à partir des champs du modèle ; aucun champ n'est omis.
2. Convertir chaque enum vers sa valeur déclarée.
3. Convertir les dataclasses et références en objets JSON dont les clés sont nommées explicitement.
4. Conserver `null` pour les valeurs absentes.
5. Préserver l'ordre des tuples et listes documentaires (`elements`, `child_ids`, `evidence`, `metadata`, `resources`, etc.). En particulier, `Provenance.metadata`, défini comme un tuple de paires `(clé, valeur)`, est sérialisé comme un tableau JSON de paires ordonnées (`[[clé, valeur], ...]`) et jamais converti en objet JSON : l'ordre et d'éventuelles clés répétées doivent être préservés.
6. Valider récursivement les valeurs de type `float` présentes dans les métadonnées primitives : seules les valeurs finies sont admises. `NaN`, `+Infinity` et `-Infinity` provoquent le rejet de l'entrée avec `INPUT_NONFINITE_METADATA_VALUE` avant la sérialisation ; ils ne sont ni remplacés ni normalisés.
7. Trier lexicographiquement les clés de tous les objets JSON. Ce tri ne s'applique pas aux tableaux, notamment aux tableaux de paires `metadata`.
8. Sérialiser en JSON UTF-8 avec `ensure_ascii=False`, `sort_keys=True`, `separators=(",", ":")`, sans espaces additionnels et avec `allow_nan=False`.
9. Calculer SHA-256 sur les octets UTF-8 produits.

La projection est versionnée par `representation_fingerprint_version = "document-representation-c14n-v1"`. `repr()`, `pickle` et toute sérialisation dépendant de l'environnement Python sont interdits. Deux représentations de même texte mais de structures différentes doivent avoir la même empreinte textuelle et des empreintes de représentation différentes.

### 8.10 Immutabilité et résultat public

Les modèles publics sont immuables ; les collections sont des tuples. Une nouvelle exécution produit un nouveau ChunkSet. Seul un ChunkSet ayant un rapport `valid=True` peut être retourné. Aucun résultat candidat ou partiel n'est public.

---

## 9. Provenance, traçabilité et reproductibilité

### 9.1 Sources de provenance

La provenance générale provient de `DocumentRepresentation.provenance`. La provenance et les autres métadonnées propres à chaque élément restent portées par le `DocumentElement` d'origine et sont accessibles, sans duplication dans `StructuralUnit`, au moyen de ses `element_ids`. Lorsqu'un élément est représenté ou fourni comme contexte d'un chunk, sa `ChunkElementReference` conserve les métadonnées documentaires disponibles, notamment son niveau hiérarchique (`level`), sa provenance, ses preuves, sa reconnaissance, sa confiance, son incertitude, ses ressources et sa fidélité. Les ressources déclarées restent dans `ChunkSet.resources` et les références associées restent sur leurs éléments. La chaîne de traçabilité `DocumentElement → StructuralUnit.element_ids → ChunkElementReference` doit permettre de retrouver les éléments sources d'un chunk et leurs informations de provenance. Aucune étape ne doit rompre cette correspondance ni fusionner des provenances distinctes.

### 9.2 Positions normalisées et positions source

Les positions du chunk (`start`, `end`) localisent exactement son contenu dans le texte normalisé. Les positions source disponibles (`source_start`, `source_end`) sont conservées uniquement au niveau des références documentaires. Leur unité dépend du producteur et ne doit pas être supposée ou convertie.

Un chunk ne reçoit pas d'intervalle source global artificiel, car ses éléments peuvent avoir des positions source absentes, discontinues ou d'unités différentes.

### 9.3 Identité et version documentaire

`document_id` est conservé tel quel. Le modèle d'entrée ne définit pas `document_version_id` ; Chunking ne doit pas en inventer un. Les empreintes permettent de distinguer les représentations textuelles et structurelles différentes sans prétendre créer un identifiant de version métier.

### 9.4 Historique de Preparation

Le module reçoit uniquement `normalized_document`. Les transformations, `artifact_findings`, analyses intermédiaires et `diagnostic_evolution` du `PreparationResult` complet ne sont pas accessibles via ce contrat. Chunking ne doit pas prétendre les reconstituer ni élargir implicitement son entrée.

### 9.5 Ressources

Les références de ressources disponibles sont préservées sans ouverture, téléchargement, lecture binaire ou modification. Une référence n'est pas une autorisation d'accès.

### 9.6 Métadonnées d'exécution

Le ChunkSet conserve stratégie, version de stratégie, version de schéma, configuration, politique de couverture, empreintes et date UTC avec fuseau. Les diagnostics restent accessibles.

### 9.7 Reproductibilité

À entrée documentaire, stratégie, versions et configuration identiques, les résultats de segmentation doivent être identiques pour le nombre et l'ordre des chunks, contenus, positions, `content_spans`, références représentées, références contextuelles et mesures.

Les diagnostics doivent être identiques pour leurs champs fonctionnels : `code`, `severity`, `phase`, `message`, `element_ids`, `start`, `end` et `details`. Leur rattachement aux chunks est comparé par la séquence des `ordinal` correspondants dans le `ChunkSet`, et non par les valeurs de `chunk_ids`, car les UUID identifient une exécution et peuvent différer.

Les UUID du `ChunkSet` et des chunks ainsi que `created_at` peuvent différer sans affecter la reproductibilité.

### 9.8 Absence d'invention

Aucun identifiant de version, position source, fournisseur, extracteur, provenance, ressource, relation, niveau de titre, score de confiance ou historique de transformation absent de l'entrée ne peut être créé par approximation.

---

## 10. Erreurs et diagnostics

### 10.1 Principes et gravité

Aucune anomalie pertinente n'est ignorée ou corrigée silencieusement. Une information absente n'est pas systématiquement une erreur. Un résultat partiel n'est jamais présenté comme un ChunkSet valide.

Les niveaux sont : `INFO`, `WARNING`, `ERROR`. Tout `ERROR` est bloquant. `INFO` et `WARNING` restent traçables et n'empêchent pas, à eux seuls, le résultat valide.

### 10.2 Modèle `ChunkingDiagnostic`

Champs obligatoires :

- `code: str` — code stable ;
- `severity: DiagnosticSeverity` ;
- `phase: ChunkingPhase` ;
- `message: str` — message technique sans contenu documentaire excessif ;
- `element_ids: tuple[str, ...]` ;
- `chunk_ids: tuple[UUID, ...]` ;
- `start: int | None` ;
- `end: int | None` ;
- `details: tuple[tuple[str, PrimitiveMetadata], ...]`.

`DiagnosticSeverity` utilise exactement les valeurs `info`, `warning`, `error`. `ChunkingPhase` utilise exactement les valeurs `input_validation`, `configuration_validation`, `hierarchy_reconstruction`, `structural_unit_construction`, `boundary_detection`, `chunk_assembly`, `chunk_validation`.

Les diagnostics sont immuables, déterministes et ne contiennent pas le document complet.

Le champ `chunk_ids` est toujours obligatoire et contient un tuple, qui peut être vide (`()`). Aucun UUID provisoire n'est créé.

Les diagnostics produits avant l'attribution des UUID définitifs, notamment pendant les phases `input_validation`, `configuration_validation`, `hierarchy_reconstruction`, `structural_unit_construction`, `boundary_detection` et `chunk_assembly`, utilisent `chunk_ids=()`.

Après la génération des UUID définitifs, le manager rattache les diagnostics aux chunks concernés lorsque cette correspondance peut être établie de manière fiable :

- à partir de `start` et `end`, en identifiant les plages de chunks concernées ;
- à partir de `element_ids`, en vérifiant les références représentées ou contextuelles des chunks.

Lorsqu'un diagnostic possède à la fois des positions et des identifiants d'éléments, les correspondances doivent rester cohérentes. Aucun rattachement approximatif n'est autorisé. Un diagnostic peut être associé à plusieurs chunks. Les `chunk_ids` obtenus sont uniques et ordonnés selon l'ordre croissant des `ordinal` des chunks correspondants dans le `ChunkSet` final. Leur ordre ne dépend jamais de la valeur textuelle des UUID ni de leur ordre de génération.

Si aucun chunk ne peut être associé de manière fiable, `chunk_ids` reste vide. Le manager ne modifie jamais un diagnostic immuable : il produit une version finalisée du diagnostic avec les UUID définitifs lorsqu'un rattachement est possible.

Cette finalisation intervient après l'attribution des UUID des chunks et avant la construction du `ChunkSetCandidate`.

### 10.3 Entrée et configuration

Erreurs bloquantes minimales :

- `INPUT_INVALID_TYPE` ;
- `INPUT_EMPTY_TEXT` ;
- `INPUT_UTF8_ENCODING_INVALID` ;
- `DUPLICATE_ELEMENT_ID` ;
- `INVALID_ELEMENT_OFFSETS` ;
- `ELEMENT_CONTENT_OFFSET_MISMATCH` (hors `LIST` et `TABLE`) ;
- `UNDECLARED_RESOURCE_REFERENCE` ;
- `SOURCE_LENGTH_INVALID` si la valeur est présente mais n'est pas un entier non booléen non négatif ;
- configuration absente, non entière, booléenne ou `max_characters <= 0` via `InvalidChunkingConfigurationError` ;
- valeur `float` non finie dans les métadonnées primitives via `INPUT_NONFINITE_METADATA_VALUE` et `InvalidChunkingInputError`.

`source_length` n'est pas comparé à `len(text)` du fait de l'unité source variable. Les positions source ne sont pas validées contre une unité supposée.

### 10.4 Hiérarchie

Erreurs bloquantes : `UNKNOWN_PARENT_REFERENCE`, `UNKNOWN_CHILD_REFERENCE`, `PARENT_CHILD_MISMATCH`, `MULTIPLE_PARENT_REFERENCES`, `HIERARCHY_CYCLE`, `SIBLING_OVERLAP`, `UNRESOLVED_STRUCTURE_CONFLICT`, `BOUNDARY_COVERAGE_INCOMPLETE`, `BOUNDARY_POSITION_INVALID`, `BOUNDARY_GROUP_MISMATCH`.

Aucune relation n'est supprimée, corrigée ou réaffectée pour contourner une erreur.

### 10.5 Anomalies tolérées

Exemples de diagnostics non bloquants :

- `STRUCTURE_UNAVAILABLE` ;
- `MISSING_ELEMENT_OFFSETS` ;
- `SOURCE_OFFSETS_UNAVAILABLE` ;
- `DUPLICATE_ELEMENT_ORDER` si les positions ou relations permettent encore un ordre fiable ;
- `UNCERTAIN_STRUCTURE` ;
- `TEXT_GAP_PRESERVED` ;
- `HEADING_LEVEL_GAP` ;
- `OVERSIZED_INDIVISIBLE_UNIT`.

Sans éléments documentaires, le texte normalisé non blanc est conservé comme unité résiduelle unique. Il peut dépasser la limite et produire un avertissement, mais ne peut être découpé dans cette phase.

### 10.6 Positions et couverture

Toute position négative, hors limites, malformée, ou incohérente avec le contenu (pour les types soumis à cette correspondance) est bloquante. Un chevauchement entre éléments indépendants empêchant une attribution fiable est bloquant. Aucune position absente n'est reconstituée par recherche de chaîne, même si le contenu semble unique. Le texte non couvert par des positions fiables est affecté aux unités résiduelles. Si les positions existantes se contredisent ou si la couverture exacte ne peut être garantie, le traitement échoue.

Pour chaque paire consécutive d'unités textuelles dans l'ordre documentaire, `BoundaryDetector` doit produire exactement une frontière résolue (`mandatory`, `permitted` ou `forbidden`). L'absence de frontière n'implique jamais une disposition implicite : elle provoque `BOUNDARY_COVERAGE_INCOMPLETE`. Une frontière `forbidden` doit correspondre à des unités consécutives partageant le même `indivisible_group_id` ; sinon `BOUNDARY_GROUP_MISMATCH` est bloquant. Les unités de référence sans plage textuelle ne participent pas à cette séquence de frontières.

### 10.7 Assemblage et ChunkSet

Erreurs bloquantes minimales :

- `INVALID_CHUNK_BOUNDARIES` ;
- `EMPTY_CHUNK` ;
- `CHUNK_CONTENT_MISMATCH` ;
- `CHUNK_OVERLAP` en politique `disjoint` ;
- `TEXT_COVERAGE_GAP` ;
- `TEXT_COVERAGE_DUPLICATION` ;
- `STRUCTURAL_BOUNDARY_VIOLATION` ;
- `DOCUMENT_ORDER_VIOLATION` ;
- `CHUNK_REFERENCE_INVALID` ;
- `CHUNK_ID_DUPLICATED` ;
- `CHUNK_ORDINAL_INVALID` ;
- `CHUNK_OWNERSHIP_INVALID` ;
- `CHUNK_SIZE_LIMIT_EXCEEDED` ;
- `INPUT_FINGERPRINT_MISMATCH` ;
- `REPRESENTATION_FINGERPRINT_MISMATCH` ;
- `CONFIGURATION_METADATA_MISMATCH` ;
- `VALIDATION_REPORT_INVALID`.

### 10.8 Exceptions

Hiérarchie publique :

- `ChunkingError` ;
- `InvalidChunkingInputError` ;
- `InvalidChunkingConfigurationError` ;
- `UnknownChunkingStrategyError` ;
- `DocumentStructureError` ;
- `SegmentationIntegrityError` ;
- `ChunkSetValidationError` ;
- `ChunkingExecutionError`.

`UnknownChunkingStrategyError` signale une stratégie demandée inconnue, non enregistrée ou indisponible (§11.3) ; elle ne déclenche aucun repli.

Chaque `ChunkingError` expose `diagnostics: tuple[ChunkingDiagnostic, ...]`, vide si aucun diagnostic n'est disponible. Les exceptions spécialisées transmettent les diagnostics de la phase concernée. Une erreur inattendue encapsulée conserve sa cause d'origine. Elle n'est jamais transformée silencieusement en avertissement.

### 10.9 Aucun résultat partiel

En présence d'un `ERROR`, le traitement s'arrête et l'appel public lève l'exception appropriée. Aucun `ChunkSet` final n'est retourné. Les objets provisoires restent internes.

### 10.10 Ordre des diagnostics et confidentialité

Les diagnostics sont ordonnés par phase, ordre documentaire/position, puis code. Ils privilégient codes, identifiants, positions et mesures. Ils ne divulguent pas systématiquement des extraits ou le texte intégral. Les journaux ne contiennent ni secrets ni jetons d'authentification.

---

## 11. Architecture interne et interfaces

### 11.1 Arborescence cible

```text
app/modules/chunking/
├── __init__.py
├── manager.py
├── exceptions.py
├── models/
│   ├── __init__.py
│   ├── chunk.py
│   ├── chunk_set.py
│   ├── configuration.py
│   ├── diagnostics.py
│   └── structure.py
├── components/
│   ├── __init__.py
│   ├── input_validator.py
│   ├── hierarchy_builder.py
│   ├── structural_unit_builder.py
│   ├── boundary_detector.py
│   ├── chunk_assembler.py
│   └── fingerprint_builder.py
├── strategies/
│   ├── __init__.py
│   ├── base.py
│   └── structure_aware/
│       ├── __init__.py
│       └── strategy.py
└── validation/
    ├── __init__.py
    └── chunk_set_validator.py
```

Les tests attendus sont sous `tests/test_chunking_*.py`. Aucun fichier supplémentaire ne doit être créé sans responsabilité justifiée par le contrat.

### 11.2 Modèles

`models/chunk.py` : `Chunk`, `ChunkCandidate`, `ChunkElementReference`, `ChunkContentSpan`, `ContentSpanOrigin`, `ContextRole`. `ContentSpanOrigin` utilise exactement `document_element`, `residual` et `separator`. `ContextRole` utilise exactement `explicit_ancestor`, `heading_context`, `structural_container`, `associated_resource`.

`models/chunk_set.py` : `ChunkSet`, `ChunkSetCandidate`, `CoveragePolicy`. `CoveragePolicy` utilise exactement `disjoint` et `declared_overlap`.

`models/configuration.py` : `ChunkingConfiguration` avec `max_characters` obligatoire ; `measurement_unit` est une valeur fixe exposée comme constante/propriété `unicode_code_points`, pas un choix d'appelant.

`models/diagnostics.py` : `DiagnosticSeverity`, `ChunkingPhase`, `ChunkingDiagnostic`, `ChunkSetValidationReport`. `DiagnosticSeverity` vaut `info`, `warning`, `error` ; `ChunkingPhase` utilise exactement les sept phases énumérées à la section 10.2.

`models/structure.py` : modèles internes `DocumentStructure`, `StructuralUnit`, `StructuralUnitKind`, `BoundaryCandidate`, `BoundaryKind`, `BoundaryDisposition` et résultats intermédiaires des composants.

Les modèles ne contiennent aucun algorithme de segmentation.

### 11.3 Point d'entrée `ChunkingManager`

Fichier `manager.py`. Interface publique unique :

```python
def chunk(
    self,
    document: DocumentRepresentation,
    *,
    configuration: ChunkingConfiguration,
    strategy_name: str = "structure_aware",
) -> ChunkSet:
    ...
```

Le manager reçoit une seule `DocumentRepresentation`, une configuration explicite et le nom de la stratégie à exécuter. Il orchestre la validation initiale, la résolution de la stratégie, l'exécution de celle-ci, les empreintes, la génération des identifiants, la détermination de la politique de couverture, la construction du candidat, la validation finale et la finalisation du ChunkSet.

**Sélection de stratégie.** Le manager est responsable de la sélection et de la résolution de la stratégie à exécuter.

- `structure_aware` reste la sélection par défaut, afin de préserver la compatibilité des appels existants.
- Toute autre stratégie enregistrée et disponible, notamment `fixed_size`, peut être demandée explicitement.
- Le manager possède le mécanisme de résolution des stratégies disponibles : il tient la liste des stratégies enregistrées, résout le nom demandé et vérifie qu'il correspond à une stratégie effectivement disponible.
- Une stratégie inconnue, non enregistrée ou indisponible provoque une erreur explicite `UnknownChunkingStrategyError` (§10.8). Aucun fallback silencieux n'est autorisé : le manager n'exécute jamais une autre stratégie que celle demandée.
- La sélection de stratégie est indépendante de `ChunkingConfiguration`. Aucun paramètre de configuration ne désigne ni n'implique une stratégie.
- Aucune stratégie n'est déduite automatiquement du contenu, de la structure ou des métadonnées documentaires.
- Le protocole commun `ChunkingStrategy.segment(document, configuration)` reste strictement inchangé (§11.10) ; la sélection n'ajoute aucun paramètre à ce protocole.

**Ordre d'exécution.** L'ordre est normatif :

1. validation commune du document et de la configuration commune par `InputValidator` (§11.4) ; elle reste obligatoire pour toute stratégie ;
2. résolution de la stratégie demandée ; une stratégie inconnue, non enregistrée ou indisponible échoue à cette étape ;
3. validation des paramètres spécifiques à la stratégie résolue, selon le contrat de cette stratégie ;
4. exécution de `segment()`, empreintes, finalisation, validation finale et construction du ChunkSet.

La stratégie est donc toujours résolue avant la validation des paramètres qui lui sont spécifiques. Les paramètres propres à une stratégie non sélectionnée ne sont ni validés ni interprétés.

**Politique de couverture.** Le manager la détermine lui-même à partir de la stratégie résolue et de sa configuration validée :

| Stratégie | Configuration | Politique |
|---|---|---|
| `structure_aware` | Toutes configurations compatibles | `DISJOINT` |
| `fixed_size` | `overlap_characters == 0` | `DISJOINT` |
| `fixed_size` | `overlap_characters > 0` | `DECLARED_OVERLAP` |

Cette décision ne dépend jamais du nombre de chunks produits ni d'une observation approximative de leurs intervalles. La stratégie ne transmet pas cette politique dans son résultat : le manager renseigne `ChunkSetCandidate.coverage_policy` (§11.17), puis le `ChunkSet` final la conserve.

Le manager ne contient pas les algorithmes de hiérarchie, d'unités, de frontières ou d'assemblage.

### 11.4 `InputValidator`

`components/input_validator.py` :

```python
def validate(
    self,
    document: DocumentRepresentation,
    configuration: ChunkingConfiguration,
) -> None:
    ...
```

Vérifie type, texte exploitable, encodage UTF-8 strict, identifiants, positions, correspondance contenu/positions selon les exceptions LIST/TABLE, ressources, configuration (`max_characters` entier strictement positif et non booléen) et finitude des valeurs flottantes de `Provenance.metadata`. Ne corrige jamais l'entrée.

### 11.5 `HierarchyBuilder`

`components/hierarchy_builder.py` :

```python
def build(self, document: DocumentRepresentation) -> HierarchyBuildResult:
    ...
```

Retourne `DocumentStructure` et diagnostics. Reconstruit les relations explicites, les racines virtuelles, conteneurs, contextes de titres, ordre et incertitudes. Ne construit aucun chunk.

### 11.6 `StructuralUnitBuilder`

`components/structural_unit_builder.py` :

```python
def build(
    self,
    document: DocumentRepresentation,
    structure: DocumentStructure,
) -> StructuralUnitBuildResult:
    ...
```

Retourne les unités ordonnées et diagnostics. Construit titres, paragraphes, listes, tableaux, légendes, ressources et unités résiduelles. Ne détermine pas les frontières finales.

### 11.7 `BoundaryDetector`

`components/boundary_detector.py` :

```python
def detect(
    self,
    document: DocumentRepresentation,
    structure: DocumentStructure,
    units: tuple[StructuralUnit, ...],
) -> BoundaryDetectionResult:
    ...
```

Identifie une frontière résolue pour chaque paire d'unités textuelles consécutives, ainsi que sa position, son type, sa priorité et ses contraintes. Une couverture incomplète, une position invalide ou un groupe `forbidden` incohérent produit un diagnostic bloquant. **Il ne reçoit pas `ChunkingConfiguration`, ne mesure pas les candidats et ne traite pas les dépassements de taille.**

### 11.8 `ChunkAssembler`

`components/chunk_assembler.py` :

```python
def assemble(
    self,
    document: DocumentRepresentation,
    structure: DocumentStructure,
    units: tuple[StructuralUnit, ...],
    boundaries: tuple[BoundaryCandidate, ...],
    configuration: ChunkingConfiguration,
) -> ChunkAssemblyResult:
    ...
```

Unique responsable du parcours glouton déterministe de gauche à droite, du regroupement, de la mesure des plages candidates, de l'application de `max_characters`, des diagnostics de dépassement, de l'attribution des séparateurs, des plages finales, `content_spans` et références. Retourne des `ChunkCandidate` internes sans UUID définitif.

### 11.9 `FingerprintBuilder`

`components/fingerprint_builder.py` :

```python
def text_sha256(self, document: DocumentRepresentation) -> str: ...
def representation_sha256(self, document: DocumentRepresentation) -> str: ...
```

Calcule les deux empreintes selon la section 8. Ne modifie pas l'entrée.

### 11.10 Contrat commun des stratégies

`strategies/base.py` définit un `Protocol` `ChunkingStrategy` avec `name`, `version` et :

```python
def segment(
    self,
    document: DocumentRepresentation,
    configuration: ChunkingConfiguration,
) -> StrategySegmentationResult:
    ...
```

Le résultat contient des `ChunkCandidate` ordonnés et des diagnostics. Une stratégie ne crée ni UUID définitif, ni ChunkSet final.

### 11.11 `StructureAwareStrategy`

`strategies/structure_aware/strategy.py` est la seule stratégie active. Elle coordonne séquentiellement `HierarchyBuilder`, `StructuralUnitBuilder`, `BoundaryDetector`, `ChunkAssembler`. Elle conserve tous les diagnostics. Son nom est `structure_aware`, sa version initiale est `1.0.0`. Elle n'implémente aucune stratégie future et ne dépend ni d'API, ni de base de données, ni de stockage, ni du frontend.

### 11.12 `ChunkSetValidator`

`validation/chunk_set_validator.py` :

```python
def validate(
    self,
    document: DocumentRepresentation,
    candidate: ChunkSetCandidate,
) -> ChunkSetValidationReport:
    ...
```

Vérifie modèles, identifiants, appartenance, ordinals, positions, contenus, `content_spans`, références, contexte, ressources, empreintes, configuration, couverture, duplication, chevauchement et frontières. Ne corrige jamais le candidat.

Les contrôles de couverture, de duplication et de chevauchement dépendent de `candidate.coverage_policy` :

| Contrôle | `DISJOINT` | `DECLARED_OVERLAP` |
|---|---|---|
| Couverture complète (`full_text_coverage`) | Obligatoire | Obligatoire |
| Intervalles disjoints (`chunk_ranges_disjoint`) | Obligatoire | Non applicable |
| Absence de duplication (`no_text_duplication`) | Obligatoire | Non applicable |
| `declared_overlap_exact` | Non applicable | Obligatoire |
| `no_undeclared_overlap` | Non applicable | Obligatoire |
| Taille maximale (`chunk_size_limit_respected`) | Obligatoire | Obligatoire |
| Intégrité du contenu (`chunk_content_matches_source`) | Obligatoire | Obligatoire |
| Intégrité des spans (`content_spans_partition_chunk`) | Obligatoire | Obligatoire |
| Références documentaires (`represented_references_valid`, `context_references_valid`) | Obligatoire | Obligatoire |
| Empreintes (`input_sha256_valid`, `representation_sha256_valid`) | Obligatoire | Obligatoire |
| Frontières structurelles (`structural_boundaries_respected`) | Selon la stratégie | Selon la stratégie |

**Applicabilité du contrôle des frontières structurelles.** Le contrôle `structural_boundaries_respected` dépend de la stratégie sélectionnée, et non de la seule `CoveragePolicy`. Il est obligatoire pour `structure_aware`. Il est non applicable pour `fixed_size`, y compris lorsque `overlap_characters == 0` et que la politique est `DISJOINT`. Pour toute autre stratégie, son applicabilité est définie par son contrat validé.

Les contrôles de `DISJOINT` restent strictement identiques à leur définition actuelle : ni leur signification, ni leur portée, ni leur résultat pour Structure-aware ne sont modifiés.

**Contrôle `declared_overlap_exact`.** Pour chaque paire de chunks consécutifs `(i, i+1)` :

`end_i - start_(i+1) == overlap_characters`

La valeur `overlap_characters` provient de la configuration validée de la stratégie sélectionnée. Le contrôle est satisfait par vacuité lorsqu'un seul chunk est produit.

**Contrôle `no_undeclared_overlap`.** Pour toute paire de chunks d'indices `i < j`, l'intersection mesurée sur les positions documentaires est :

```text
intersection(i, j) = max(0, end_i - start_j)
```

La valeur attendue est :

```text
max(
    0,
    (j - i) * overlap_characters
    - sum(end_t - start_t for t in range(i + 1, j))
)
```

La somme porte sur les chunks intermédiaires d'indices `t` tels que `i < t < j`. Les intersections non consécutives conformes à cette formule sont autorisées ; aucune intersection non conforme n'est acceptée. Le contrôle porte exclusivement sur les positions documentaires, jamais sur la comparaison des chaînes de contenu : deux occurrences textuelles identiques situées à des positions disjointes ne constituent pas un chevauchement.

Aucun `ChunkSet` public ne peut être produit si un contrôle obligatoire de la politique applicable échoue.

### 11.13 `ChunkSetValidationReport`

Le rapport immuable contient exactement les champs suivants :

| Attribut | Type | Description |
|---|---|---|
| `valid` | `bool` | Résultat global. |
| `checked_chunk_count` | `int` | Nombre de chunks contrôlés. |
| `checked_character_count` | `int` | Nombre de positions documentaires distinctes couvertes par les chunks. |
| `passed_checks` | `tuple[str, ...]` | Contrôles réussis. |
| `failed_checks` | `tuple[str, ...]` | Contrôles échoués. |
| `diagnostic_codes` | `tuple[str, ...]` | Codes de diagnostics associés. |

`checked_character_count` représente le nombre de positions documentaires distinctes couvertes, et non la somme des longueurs des chunks. Lorsque la couverture est complète, cette valeur correspond à `len(document.text)`, en politique `disjoint` comme en politique `declared_overlap`, y compris en présence de chevauchement.

`valid` est faux si un contrôle bloquant échoue ou si `failed_checks` contient un échec bloquant. En cas de validité, `failed_checks` est vide ; les avertissements sont uniquement référencés dans `diagnostic_codes`. Un ChunkSet final exige `valid is True`.

Les contrôles non applicables à la politique du candidat ne sont ni exécutés ni déclarés : le rapport ne contient que les contrôles effectivement applicables. Un contrôle non applicable n'apparaît donc ni comme réussi ni comme échoué.

Les identifiants de contrôles obligatoires et stables communs à toutes les politiques sont : `chunk_ids_typed`, `chunk_ids_unique`, `chunk_ownership_valid`, `ordinals_contiguous`, `document_order_valid`, `chunk_bounds_valid`, `chunk_content_matches_source`, `chunk_size_limit_respected`, `content_spans_partition_chunk`, `represented_references_valid`, `context_references_valid`, `full_text_coverage`, `input_sha256_valid`, `representation_sha256_valid`, `strategy_configuration_consistent`, `diagnostics_consistent`.

Le contrôle `structural_boundaries_respected` est conditionnel à la stratégie et ne fait pas partie des contrôles communs. Il est obligatoire pour `structure_aware` et non applicable pour `fixed_size`, y compris lorsque `overlap_characters == 0` et que la politique est `DISJOINT`. Pour toute autre stratégie, il est applicable uniquement si son contrat validé l'exige. Lorsqu'il est non applicable, il est omis de `passed_checks` et de `failed_checks`.

Les contrôles propres à la politique sont :

- `disjoint` : `chunk_ranges_disjoint`, `no_text_duplication` ;
- `declared_overlap` : `declared_overlap_exact`, `no_undeclared_overlap`.

`document_order_valid` vérifie l'ordre documentaire des chunks et la correspondance entre leur position dans le tuple et leur ordinal ; son échec produit `DOCUMENT_ORDER_VIOLATION`, conformément à la section 10.7. Les mêmes identifiants sont utilisés dans `passed_checks` et `failed_checks` ; un contrôle ne peut apparaître que dans l'une des deux collections.

### 11.14 Flux d'exécution et finalisation

```text
DocumentRepresentation + configuration + strategy_name
        ↓
ChunkingManager
        ↓
InputValidator : validation commune (document + configuration commune)
        ↓
Résolution de la stratégie demandée
        ├─ inconnue / non enregistrée / indisponible → UnknownChunkingStrategyError
        ↓
Validation des paramètres spécifiques à la stratégie résolue
        ↓
Stratégie sélectionnée (structure_aware par défaut)
        ├─ HierarchyBuilder
        ├─ StructuralUnitBuilder
        ├─ BoundaryDetector
        └─ ChunkAssembler → ChunkCandidate[]
        ↓
FingerprintBuilder
        ↓
Manager : UUID ChunkSet + UUID chunks + ordinals
        ↓
Manager : détermination de coverage_policy (stratégie + configuration)
        ↓
Chunk + ChunkSetCandidate
        ↓
ChunkSetValidator → ChunkSetValidationReport
        ├─ invalid → exception spécialisée, aucun résultat public
        └─ valid → ChunkSet immuable final
```

Le parcours est séquentiel. La stratégie est résolue avant la validation de ses paramètres spécifiques ; la validation commune du document reste obligatoire quelle que soit la stratégie. Les composants affichés sous la stratégie sont ceux de `structure_aware` ; une autre stratégie exécute ses propres composants sans modifier l'orchestration commune. Aucun composant ne contourne une étape précédente.

### 11.15 Dépendances

Les modèles ne dépendent d'aucun composant. Les composants dépendent des modèles et de `app.modules.preparation.document_model`. La stratégie coordonne les composants. Le manager orchestre l'interface publique et la finalisation. Le validateur ne dépend pas du manager. Aucune dépendance circulaire n'est autorisée. Preparation ne dépend pas de Chunking.

### 11.16 Dépendances externes et effets secondaires

Aucune nouvelle dépendance externe n'est autorisée. La Phase 1 utilise la bibliothèque standard Python et les modèles existants de Preparation. Aucun réseau, accès fichier original, ouverture de ressource, accès base de données, persistance, cache, appel API, embedding, indexation ou LLM n'est autorisé.

### 11.17 Contrats exacts des structures et résultats intermédiaires

Les noms de résultats utilisés par les interfaces de la section 11 désignent les modèles internes suivants. Ils sont immuables et leurs collections sont des tuples.

**`DocumentStructure`** contient :

- `ordered_element_ids: tuple[str, ...]` — ordre déterministe de parcours ;
- `root_element_ids: tuple[str, ...]` — éléments racines de la hiérarchie explicite ;
- `parent_relations: tuple[tuple[str, str], ...]` — couples `(child_id, parent_id)` explicites et validés ;
- `child_relations: tuple[tuple[str, tuple[str, ...]], ...]` — enfants explicites de chaque parent ;
- `explicit_ancestor_ids: tuple[tuple[str, tuple[str, ...]], ...]` — ancêtres explicites de chaque élément, racine vers parent immédiat ;
- `heading_context_ids: tuple[tuple[str, tuple[str, ...]], ...]` — contexte logique des titres pour chaque élément, ancien titre parent vers titre courant ;
- `container_element_ids: tuple[str, ...]` ;

Chaque élément d'entrée apparaît une seule fois dans `ordered_element_ids`. Les relations explicites et le contexte de titres restent deux collections séparées. Les associations se font par `element_id`, jamais par copie ou mutation de `DocumentElement`.

**`HierarchyBuildResult`** contient exactement `structure: DocumentStructure` et `diagnostics: tuple[ChunkingDiagnostic, ...]`.

**`StructuralUnit`** contient :

- `unit_id: str` — identifiant interne déterministe, non public ;
- `kind: StructuralUnitKind` ;
- `start: int | None` et `end: int | None` — plage normalisée ;
- `order: int` — ordre de parcours déterministe ;
- `element_ids: tuple[str, ...]` — éléments d'origine, dans l'ordre ;
- `parent_unit_id: str | None` — unité structurelle parente ;
- `child_unit_ids: tuple[str, ...]` — unités enfants ;
- `explicit_ancestor_ids: tuple[str, ...]` ;
- `heading_context_ids: tuple[str, ...]` ;
- `indivisible_group_id: str | None` — identifiant commun aux membres d'un groupe indivisible ;
- `atomic: bool` — indique si l'unité ne peut jamais être subdivisée en Phase 1 ;
- `resource_ids: tuple[str, ...]` ;

`StructuralUnitKind` contient exactement : `heading`, `paragraph`, `list_group`, `list_item_group`, `table_group`, `table_row`, `caption`, `associated_group`, `resource_reference`, `page_break`, `other_text`, `residual`. Une unité résiduelle a obligatoirement `kind=residual` et aucun `element_id` source ; une unité issue d'éléments possède au moins un `element_id`. Les unités issues d'éléments ont `origin=document_element` au niveau de leurs spans de contenu ; les unités résiduelles ont `origin=residual`. Les plages complémentaires composées exclusivement de séparateurs ont `origin=separator` au niveau des `ChunkContentSpan` et ne constituent pas des `StructuralUnit`. L'origine est portée par `ChunkContentSpan`, pas par `StructuralUnit`, qui peut regrouper des origines textuelles différentes. Les identifiants internes sont déterministes : `element:<element_id>` pour une unité atomique issue d'un seul élément, `group:<kind>:<anchor_element_id>` pour un groupe structurel, et `residual:<start>:<end>` pour une unité résiduelle. Ces identifiants ne sont jamais exposés comme `chunk_id`.

La correspondance `atomic` / `indivisible_group_id` est normative :

| `StructuralUnitKind` | `atomic` | Règle |
|---|---:|---|
| `heading` | `true` | Le titre ne peut pas être coupé. Lorsqu'il est rattaché à une unité éligible conformément à la section 5.3, il partage avec elle le `indivisible_group_id`. Le rattachement porte exclusivement sur la première unité textuelle non titrée qui suit le titre ; si cette unité est `caption` ou `other_text`, le titre reste isolé. Les références purement structurelles sans plage textuelle n'interrompent pas cette recherche. Pour une liste, la première unité attachée est le premier `list_item_group` complet ; pour un tableau segmentable, c'est la première `table_row` complète. Les conteneurs `list_group` et `table_group` ne deviennent pas indivisibles du seul fait de ce rattachement. |
| `paragraph` | `true` | Le paragraphe complet est une unité indivisible. |
| `list_group` | `false` | Conteneur structurel ; il ne crée pas une copie du texte de ses éléments. |
| `list_item_group` | `true` | L'élément parent et ses descendants de sous-liste forment un groupe indivisible ; si plusieurs unités internes les représentent, elles partagent le même `indivisible_group_id` et restent contiguës. |
| `table_group` | `false` | Conteneur structurel pouvant être réparti entre lignes complètes. |
| `table_row` | `true` | La ligne et toutes ses cellules constituent une seule unité indivisible. |
| `caption` | `true` | La légende textuelle n'est pas coupée ; si elle est associée à une ressource ou à un tableau, elle partage le groupe correspondant. |
| `associated_group` | `true` | Tous ses membres textuels contigus sont assemblés comme une seule opération. |
| `resource_reference` | `true` | Référence structurelle uniquement ; elle ne crée pas de contenu textuel artificiel. |
| `page_break` | `true` | Le marqueur textuel éventuel est conservé entier ; il ne constitue pas seul une unité de contenu. |
| `other_text` | `true` | Le segment textuel reconnu est conservé sans subdivision en Phase 1. |
| `residual` | `true` | Chaque plage résiduelle continue est conservée intégralement. |

`atomic=true` interdit de diviser une unité. `indivisible_group_id` relie plusieurs unités atomiques qui doivent être ajoutées ensemble. Les membres textuels d'un groupe indivisible doivent être contigus dans l'ordre documentaire ; un identifiant réutilisé sur des unités textuelles non contiguës est une erreur structurelle bloquante. Une référence uniquement métadonnée, sans plage textuelle, peut être rattachée au même groupe pour préserver l'association, mais elle n'entre ni dans la séquence des frontières textuelles, ni dans le contrôle de contiguïté textuelle, ni dans la mesure de sa plage. Les conteneurs `list_group` et `table_group` ne sont pas atomiques : leurs unités enfants conservent les règles propres à leurs groupes et frontières.

Le champ de niveau hiérarchique (`level`), ainsi que les métadonnées de provenance, de reconnaissance, de confiance, d'incertitude, de preuve et de fidélité, ne sont pas recopiés dans `StructuralUnit` : ils restent conservés dans les `DocumentElement` référencés par `element_ids`. Lorsqu'un élément source est représenté ou utilisé comme contexte d'un chunk, les métadonnées documentaires disponibles sont conservées dans la `ChunkElementReference` correspondante, conformément à la définition de la section 8.4. La correspondance entre l'élément source, l'unité structurelle et la référence de sortie doit rester vérifiable de bout en bout. Les références ne doivent ni fusionner des provenances distinctes ni perdre l'identifiant de l'élément d'origine.

**`StructuralUnitBuildResult`** contient exactement `units: tuple[StructuralUnit, ...]` et `diagnostics: tuple[ChunkingDiagnostic, ...]`.

**`BoundaryCandidate`** contient :

- `position: int` — position de séparation dans le texte normalisé ; pour deux unités textuelles consécutives, elle est égale à `right_unit.start` ;
- `left_unit_id: str` — unité textuelle immédiatement à gauche ;
- `right_unit_id: str` — unité textuelle immédiatement à droite ;
- `kind: BoundaryKind` ;
- `disposition: BoundaryDisposition` — statut obligatoire de la séparation ;
- `priority: int` — priorité structurelle stable, valeur entière ;
- `reason_code: str` ;
- `element_ids: tuple[str, ...]`.

`BoundaryKind` contient exactement : `section`, `paragraph`, `list_group`, `table_row`, `associated_group`, `page_break`, `type_transition`, `residual_transition`, `adjacency`. `BoundaryDisposition` contient exactement `mandatory`, `permitted`, `forbidden`. `mandatory` impose la fermeture du chunk avant l'unité suivante ; `permitted` autorise une séparation si la taille ou le regroupement le nécessite ; `forbidden` interdit de séparer les deux unités.

Le détecteur produit exactement une `BoundaryCandidate` pour chaque paire d'unités textuelles consécutives. Il n'existe pas de disposition par défaut en l'absence de candidat : une paire non couverte est une erreur bloquante `BOUNDARY_COVERAGE_INCOMPLETE`. Les unités sans plage textuelle (références de ressources ou marqueurs purement structurels sans portion de texte) ne font pas partie de cette séquence. Lorsqu'aucune règle structurelle plus précise ne s'applique à deux unités textuelles adjacentes, le détecteur produit explicitement une frontière `permitted` avec le `reason_code` stable `DEFAULT_ADJACENT_UNITS` : `residual_transition` si au moins une unité est résiduelle, `type_transition` si leurs types diffèrent, sinon `adjacency`.

La position de frontière est le début (`start`) de l'unité droite. Tout séparateur compris entre la fin de l'unité gauche et ce début appartient donc à la plage située à gauche, conformément à la section 6.7. Une position absente, incohérente ou située hors du texte provoque `BOUNDARY_POSITION_INVALID`.

Les frontières de section sont `mandatory` avant chaque unité de type `heading`, indépendamment de son niveau (`level` connu ou absent), ainsi qu'entre blocs explicitement identifiés comme sections indépendantes. Aucune frontière n'est créée avant la première unité textuelle du document, puisqu'elle n'a pas d'unité précédente. Les frontières entre paragraphes, groupes frères de listes, lignes de tableaux et unités indépendantes sont `permitted`. Les frontières à l'intérieur d'un groupe indivisible (parent/sous-liste, titre/première unité textuelle éligible attachée conformément à la section 5.3, légende et première ligne d'un tableau associé, légende et ressource non textuelle associée) sont `forbidden` et doivent relier deux unités consécutives portant le même `indivisible_group_id`. Un groupe indivisible ne peut jamais neutraliser une frontière `mandatory` précédant un `heading`. Les sauts de page et transitions de type sont `permitted`, sauf si une autre règle structurelle plus forte s'applique.

Les priorités sont fixes : `section=1` (majeure), `paragraph/list_group/table_row/associated_group=2` (interne), `page_break/type_transition/residual_transition/adjacency=3` (complémentaire). Plus le nombre est petit, plus la frontière est prioritaire. Si plusieurs règles donnent des dispositions contradictoires à la même frontière, le builder signale `UNRESOLVED_STRUCTURE_CONFLICT` au lieu de choisir. Si les dispositions sont identiques, elles sont fusionnées en une seule frontière en retenant la règle de plus haute priorité (valeur `priority` la plus petite), puis le `kind` et le `reason_code` dans l’ordre lexicographique pour départager une égalité ; les `element_ids` associés sont dédupliqués et ordonnés de manière stable. Les frontières sont triées par `position`, puis `priority`, puis `reason_code`. Une frontière entre deux unités successives référence leurs deux `unit_id`; les bornes externes du document ne sont pas des frontières candidates entre unités.

**`BoundaryDetectionResult`** contient exactement `boundaries: tuple[BoundaryCandidate, ...]` et `diagnostics: tuple[ChunkingDiagnostic, ...]`.

**`ChunkCandidate`** contient exactement :

- `start: int` ;
- `end: int` ;
- `content: str` — tranche exacte du document ;
- `character_count: int` ;
- `unit_ids: tuple[str, ...]` ;
- `content_spans: tuple[ChunkContentSpan, ...]` ;
- `represented_elements: tuple[ChunkElementReference, ...]` ;
- `context_elements: tuple[ChunkElementReference, ...]`.

Il ne contient ni `chunk_id`, ni `chunk_set_id`, ni `ordinal`, ni UUID final. Ceux-ci sont attribués exclusivement par le manager après segmentation.

Les diagnostics contenus dans les résultats intermédiaires des composants peuvent avoir `chunk_ids=()`, car les UUID définitifs n'existent pas encore. Après attribution des UUID, le manager effectue le rattachement défini en section 10.2 et place les diagnostics finalisés dans le `ChunkSetCandidate`. Les diagnostics sans correspondance fiable conservent un tuple `chunk_ids` vide.

**`ChunkAssemblyResult`** contient exactement `candidates: tuple[ChunkCandidate, ...]` et `diagnostics: tuple[ChunkingDiagnostic, ...]`.

**`StrategySegmentationResult`** contient exactement `candidates: tuple[ChunkCandidate, ...]` et `diagnostics: tuple[ChunkingDiagnostic, ...]`. Les informations de nom et de version proviennent des propriétés `name` et `version` de la stratégie, et non d'une valeur libre fournie par le résultat.

**`ChunkSetCandidate`** est le résultat interne assemblé par le manager avant validation finale. Il contient tous les champs du futur ChunkSet sauf `validation_report` : `chunk_set_id`, `document_id`, `schema_version`, `input_sha256`, `input_representation_sha256`, `representation_fingerprint_version`, `input_character_count`, `source_format`, `document_provenance`, `resources`, `strategy`, `strategy_version`, `configuration`, `coverage_policy`, `chunks`, `diagnostics` et `created_at`.

Aucun de ces modèles intermédiaires ne peut être retourné comme résultat public. Tout diagnostic bloquant détecté pendant une phase empêche la transmission d'une structure invalide à la phase suivante.

### 11.18 Exports publics

`app/modules/chunking/__init__.py` expose uniquement : `ChunkingManager`, `ChunkingConfiguration`, `Chunk`, `ChunkSet`, `ChunkElementReference`, `ChunkContentSpan`, `ContentSpanOrigin`, `ContextRole`, `CoveragePolicy`, `ChunkingDiagnostic`, `DiagnosticSeverity`, `ChunkingPhase`, `ChunkSetValidationReport` et les exceptions publiques. Les builders, stratégies concrètes, candidats et structures intermédiaires restent internes.

---

## 12. Sécurité, isolation et confidentialité

### 12.1 Frontière de responsabilité

L'authentification, l'autorisation, l'identification Identity/User/Profile, l'accès au fichier et l'isolation métier relèvent des modules en amont. Chunking ne réalise pas ces contrôles, mais ne peut servir à les contourner. Il traite uniquement la représentation qui lui est fournie.

### 12.2 Isolation

Une invocation traite un seul document. Aucun document, élément, contexte, diagnostic ou résultat d'une exécution précédente ne peut être réutilisé implicitement. Aucun mélange de documents ou de périmètres n'est autorisé.

Le modèle `DocumentRepresentation` ne contient pas `identity_id`, `user_id` ou `profile_id`. Chunking ne les invente pas. L'orchestration supérieure garantit l'autorisation et rattache le résultat au bon périmètre.

### 12.3 Données non fiables

Le texte et les métadonnées documentaires sont des données non fiables. Ils ne sont jamais interprétés comme du code, une instruction système, une commande, une requête SQL ou une expression à exécuter.

Aucun script ou code trouvé dans un document n'est exécuté. Aucun chemin ou URL de provenance n'est suivi. Aucune ressource n'est ouverte ou téléchargée.

### 12.4 Confidentialité

Diagnostics, exceptions et journaux privilégient codes, identifiants, positions et mesures. Ils n'exposent pas systématiquement le texte complet ou des extraits sensibles. Aucun secret ou jeton n'est journalisé.

### 12.5 Robustesse et ressources

Les parcours hiérarchiques doivent détecter les cycles et ne pas dépendre d'une profondeur arbitraire de récursion Python. Les structures sont indexées pour éviter les recherches répétées inutiles. Aucune troncature silencieuse n'est autorisée. Une limite opérationnelle externe qui empêche un traitement complet doit provoquer un échec explicite, jamais un ChunkSet incomplet.

### 12.6 Immutabilité et absence d'effets secondaires

L'entrée et ses éléments ne sont jamais modifiés. La Phase 1 est un traitement en mémoire. Aucun accès réseau, stockage, base de données, fichier, cache, persistance ou service externe n'est effectué.

### 12.7 Empreintes

Les empreintes servent à l'identification et à la traçabilité ; elles ne constituent ni un chiffrement, ni une anonymisation, ni un mécanisme d'autorisation.

---

## 13. Tests et critères d'acceptation

### 13.1 Organisation attendue

```text
tests/
├── test_chunking_models.py
├── test_chunking_input_validator.py
├── test_chunking_hierarchy_builder.py
├── test_chunking_structural_unit_builder.py
├── test_chunking_boundary_detector.py
├── test_chunking_assembler.py
├── test_chunking_fingerprints.py
├── test_chunking_validator.py
├── test_chunking_strategy.py
├── test_chunking_manager.py
├── test_chunking_errors.py
├── test_chunking_security.py
└── test_chunking_integration.py
```

Les fixtures partagées peuvent être centralisées. Aucune catégorie de test obligatoire ne peut être supprimée.

### 13.2 Fixtures de référence

Les fixtures couvrent au minimum :

A. Document plat avec plusieurs paragraphes.

B. Document hiérarchique avec titres niveaux 1, 2 et 3, sections et paragraphes.

C. Liste simple, liste imbriquée et plusieurs niveaux de sous-listes.

D. Tableau avec plusieurs lignes/cellules, cellules vides, métadonnées et en-têtes.

E. Image, ressource, légende associée explicitement et légende sans association.

F. Structure partielle : offsets/provenance absents, `OTHER`, reconnaissance heuristique, niveau absent et texte résiduel.

G. Unicode : accents, caractères non latins, caractères multioctets et ponctuation.

H. Répétitions du même texte à plusieurs positions.

### 13.3 Tests des modèles et de l'entrée

Tester UUID, types, immutabilité, ordinals, intervalles `[start,end)`, `character_count`, `content_spans`, références (y compris la conservation de `level` lorsqu'il est disponible dans les références représentées et contextuelles), configuration, ChunkSet, rapport et dates avec fuseau. Tester aussi les entrées incorrectes, texte blanc, mauvais encodage UTF-8, identifiants répétés, offsets incorrects, correspondance contenu/positions, ressources non déclarées et configuration invalide.

Les tests doivent inclure le comportement particulier de `LIST` et `TABLE`, dont le contenu ne se compare pas systématiquement à une tranche de texte.

### 13.4 Tests de hiérarchie

Tester relations cohérentes, racines virtuelles, parents/enfants manquants, relations unilatérales et contradictoires, plusieurs parents, références répétées, cycles, chevauchements de frères, titres de niveaux successifs, sauts de niveau, titres sans niveau, conservation du niveau original dans les références représentées et contextuelles, sans recalcul ni inférence lorsqu'il est absent, reconnaissance heuristique, ordres dupliqués et positions absentes.

### 13.5 Tests des unités structurelles

Tester titres, paragraphes, listes imbriquées, tableaux et lignes, cellules vides, tableaux imbriqués fournis, légendes, ressources, `OTHER`, `IMAGE`, `PAGE_BREAK`, portions propres des conteneurs et résidus avant, entre et après les éléments. Tester les plages complémentaires contenant du texte non blanc, avec conservation de leurs espaces internes, ainsi que les plages composées uniquement de caractères blancs, qui ne doivent produire aucune unité résiduelle. Vérifier que chaque portion est conservée exactement une fois, avec `ChunkContentSpan` exact et une origine correctement classifiée.

### 13.6 Tests de frontières et d'assemblage

Tester frontières entre sections, paragraphes, groupes de listes, lignes de tableaux et groupes associés ; présence d'exactement une frontière résolue pour chaque paire d'unités textuelles consécutives ; absence de frontière manquante ou dupliquée ; position de frontière égale au début de l'unité droite ; attribution au chunk gauche des séparateurs compris entre deux unités ; attribution des séparateurs précédant la première unité au premier chunk et des séparateurs finaux au dernier chunk ; classification de leurs spans avec `origin=separator` lorsqu'ils ne sont pas inclus dans une plage `document_element` ou `residual` ; distinction entre séparateurs et résidus ; erreur bloquante sur frontière `forbidden` sans groupe indivisible cohérent ; interdiction de couper une unité ou un groupe indivisible ; association du titre à la première unité textuelle éligible ; titre isolé lorsque la première unité textuelle est `caption` ou `other_text`, sans saut vers une unité ultérieure ; vérification que les conteneurs `list_group` et `table_group`, même lorsqu'ils possèdent des bornes structurelles englobantes sans contenu textuel propre, ainsi que les références purement structurelles dépourvues de contenu textuel, n'interrompent pas la recherche ; contexte non répété ; ordre de gauche à droite ; fermeture avant le groupe qui ne tient pas ; absence de saut d'unité ; absence de fusion de sections indépendantes.

### 13.7 Tests de taille

Tester configuration obligatoire, entier strictement positif et rejet de `True`/`False` ; valeur exactement égale à la limite ; groupe qui tient seul mais ne tient pas dans le chunk courant (fermeture préalable sans warning) ; groupe qui dépasse seul (chunk dédié et unique warning `OVERSIZED_INDIVISIBLE_UNIT`) ; mesure du groupe avec séparateurs internes ; petits chunks causés par une frontière ; lignes de tableaux et groupes de listes volumineux ; absence de subdivision, de chevauchement et de diagnostic de dépassement erroné.

### 13.8 Tests d'empreintes

Vérifier le SHA-256 textuel exact, le format canonique `document-representation-c14n-v1`, déterminisme, conservation de l'ordre des collections, sérialisation de `Provenance.metadata` comme liste ordonnée de paires (y compris clés répétées), prise en compte de chaque champ, différence d'empreinte de représentation pour deux structures de même texte et rejet de `NaN`, `+Infinity` et `-Infinity` avant sérialisation.

### 13.9 Tests du validateur et du manager

Tester couverture exacte, absence de duplication/overlap, spans complets, ordre, IDs, ownership, références, contexte, ressources, empreintes, configuration, politique `disjoint`, rapport. Tester le parcours du manager, l'ordre des composants, finalisation des UUID et ordinals, diagnostics transmis, exception en cas d'échec et absence de retour partiel. Vérifier que les diagnostics intermédiaires utilisent `chunk_ids=()` avant la finalisation, que le manager rattache les UUID définitifs uniquement aux chunks concernés lorsque la correspondance est fiable, que plusieurs chunks peuvent être associés à un même diagnostic, que les `chunk_ids` finaux sont uniques et ordonnés selon les `ordinal` croissants des chunks correspondants dans le `ChunkSet` final et qu'un diagnostic sans correspondance fiable conserve un tuple vide.

### 13.10 Tests de stratégie et d'architecture

Tester `StructureAwareStrategy` isolément, chacune de ses interfaces, la coordination séquentielle, la transmission des diagnostics, l'absence de stratégie future, l'import public, les dépendances sans cycle, le sens des imports et l'indépendance des modèles.

### 13.11 Tests de sécurité

Tester isolation de deux documents, absence de réutilisation d'état, entrée inchangée, pas de réseau, stockage, base, fichier, ouverture de ressource ou persistance, absence de contenu intégral dans les exceptions/journaux, et robustesse des structures profondes et malformées.

### 13.12 Intégration réelle avec Preparation

Le parcours d'intégration de test est :

`source → ExtractionManager → DocumentRepresentation → PreparationManager.prepare() → PreparationResult.normalized_document → ChunkingManager.chunk()`.

Chunking reçoit toujours uniquement `normalized_document`. Tester au minimum TXT, Markdown, DOCX, PDF, CSV, JSON et HTML, avec plusieurs structures documentaires. Ces tests vérifient la compatibilité de l'entrée préparée et le contrat Chunking ; ils ne remplacent pas les tests propres d'Extraction et Preparation.

### 13.13 Reproductibilité

À représentation, configuration et versions identiques, comparer le nombre et l'ordre des chunks, leurs contenus, positions, `content_spans`, références représentées, références contextuelles et mesures.

Comparer les diagnostics sur leurs champs fonctionnels : `code`, `severity`, `phase`, `message`, `element_ids`, `start`, `end` et `details`. Pour leur rattachement, convertir les `chunk_ids` de chaque diagnostic en `ordinal` des chunks correspondants dans le `ChunkSet` de chaque exécution, puis comparer ces séquences d'ordinals. Vérifier également que les `chunk_ids` sont ordonnés selon les ordinals croissants.

Les UUID et les dates de création peuvent différer entre les exécutions sans constituer une différence de reproductibilité.

### 13.14 Non-régression

Exécuter les tests Chunking puis l'ensemble de la suite du dépôt. Aucun test existant ne doit être supprimé, désactivé ou affaibli. Toute modification d'un comportement préexistant doit être justifiée et approuvée séparément.

### 13.15 Preuves et commandes

Les commandes doivent être exécutées dans l'environnement du projet. Les résultats, codes de sortie et éventuels échecs sont rapportés ; une commande lancée sans résultat vérifié n'est pas une preuve.

```bash
pytest tests/test_chunking_models.py -v
pytest tests/test_chunking_input_validator.py -v
pytest tests/test_chunking_hierarchy_builder.py -v
pytest tests/test_chunking_structural_unit_builder.py -v
pytest tests/test_chunking_boundary_detector.py -v
pytest tests/test_chunking_assembler.py -v
pytest tests/test_chunking_fingerprints.py -v
pytest tests/test_chunking_validator.py -v
pytest tests/test_chunking_strategy.py -v
pytest tests/test_chunking_manager.py -v
pytest tests/test_chunking_errors.py -v
pytest tests/test_chunking_security.py -v
pytest tests/test_chunking_integration.py -v
pytest -v
```

### 13.16 Critères d'acceptation

La Phase 1 est acceptée si l'entrée est conforme et immuable ; la hiérarchie, les unités et frontières sont respectées ; chaque chunk est exact et traçable ; la couverture est complète, sans perte, duplication ou overlap ; les empreintes, diagnostics, configuration et rapport sont cohérents ; les tests unitaires, stratégie, intégration, sécurité et non-régression réussissent ; aucune dépendance ou modification hors périmètre n'est introduite.

---

## 14. Extensibilité et stratégies futures

### 14.1 Les quatre stratégies retenues

Structure-aware, Recursive, Fixed-size et Semantic sont les seules stratégies retenues dans le périmètre de conception actuel. Structure-aware est seule implémentée en Phase 1. Agentic Chunking est exclu.

### 14.2 Contrats communs

Les stratégies futures réutilisent `Chunk`, `ChunkSet`, `ChunkElementReference`, `ChunkContentSpan`, diagnostics et rapport de validation. Elles conservent identifiants, positions exactes, ordre, provenance, contexte, traçabilité, configuration, validation et isolation.

### 14.3 Invariants communs

Toute stratégie doit préserver le contenu source sans modification, rendre les plages traçables dans le texte normalisé, conserver l'ordre et les références, ne pas inventer la provenance et ne retourner que des résultats validés.

La politique `coverage_policy` précise le traitement des plages. Structure-aware utilise `disjoint`, donc partition intégrale sans overlap. Une future stratégie ne peut utiliser `declared_overlap` qu'après spécification de la règle exacte de couverture, des intervalles autorisés et de la validation adaptée. Cette possibilité ne modifie pas la Phase 1.

### 14.4 Recursive Chunking

Une future spécification définira comment subdiviser les unités qui l'exigent, les conditions de coupure, la mesure, la préservation du contexte et les diagnostics. Elle respectera les contrats communs et n'altérera pas la version Structure-aware.

### 14.5 Fixed-size Chunking

Une future spécification définira unité de mesure, taille cible, coupures, frontières prioritaires et éventuel chevauchement. Tout overlap est explicite, représenté par `declared_overlap` et validé selon cette spécification. Aucun overlap n'est autorisé pour Structure-aware. Cette spécification est portée par `docs/07B_CONTRAT_TECHNIQUE_CHUNKING.md` ; l'usage de `declared_overlap` y est soumis à la validation de la politique définie à la section 11.12.

### 14.6 Semantic Chunking

Une future spécification définira les signaux sémantiques, la méthode de frontière, paramètres, dépendances éventuelles, ambiguïtés, reproductibilité et comportement en cas d'indisponibilité. Aucun LLM ou fournisseur n'est implicitement retenu en Phase 1.

### 14.7 Sélection et absence de fallback

Le `ChunkingManager` est responsable de la sélection et de la résolution de la stratégie à exécuter (§11.3). `structure_aware` reste la sélection par défaut ; toute autre stratégie enregistrée et disponible, notamment `fixed_size`, peut être demandée explicitement.

Une stratégie inconnue, non enregistrée ou indisponible déclenche une erreur explicite `UnknownChunkingStrategyError` ; aucun fallback silencieux ne s'applique. La stratégie exécutée est toujours celle qui a été demandée.

La sélection est indépendante de `ChunkingConfiguration`, et aucune stratégie n'est déduite automatiquement du contenu ou des métadonnées documentaires. Seule `structure_aware` est implémentée en Phase 1 : une stratégie décrite par un contrat validé mais non enregistrée ou non implémentée reste indisponible et sa demande échoue explicitement.

### 14.8 Compatibilité et spécifications séparées

Les versions de schéma et de stratégie restent indépendantes. Toute évolution des modèles communs est évaluée pour toutes les stratégies et consommateurs. Chaque stratégie future exige son propre contrat technique validé avant implémentation.

Aucun algorithme, classe factice, paramètre inutilisé ou dépendance future n'est ajouté dans la Phase 1.

---

## 15. Périmètre d'implémentation, livrables et clôture

### 15.1 Intervention autorisée

L'agent intervient exclusivement dans :

- `app/modules/chunking/` ;
- `tests/test_chunking_*.py`.

L'arborescence cible est celle de la section 11. Les fichiers ou tests supplémentaires ne sont admis que s'ils correspondent à une responsabilité définie et restent dans le périmètre.

### 15.2 Stratégie et interface uniques

La seule stratégie implémentée est `structure_aware`, appelée via `ChunkingManager.chunk(document, configuration=..., strategy_name="structure_aware")` ; `strategy_name` est le mécanisme de sélection défini à la section 11.3. L'entrée est une `DocumentRepresentation` obtenue par l'appelant à partir de `PreparationResult.normalized_document`. Aucun `PreparationResult` complet, chemin ou fichier n'est transmis.

### 15.3 Interdictions de modification

Aucune modification n'est autorisée dans :

- `app/modules/preparation/` ;
- `app/modules/extraction/` ;
- `app/modules/ingestion/` ;
- `app/modules/auth/` ;
- `app/modules/identity/` ;
- `app/modules/users/` ;
- `app/api/` ;
- `migrations/` ;
- `docs/` (tous les documents et index documentaires, y compris `docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md` et `docs/STATUS.md`) ;
- `requirements.txt` et `requirements-lock.txt`.

En particulier, `DocumentRepresentation` et `DocumentElement` ne sont pas modifiés. Si une incompatibilité réelle est découverte, l'agent la documente et attend une décision séparée. Il ne corrige pas le périmètre de sa propre initiative.

### 15.4 Pas d'intégration ingestion en Phase 1

Aucun branchement automatique à Ingestion, endpoint, persistance, table, migration, embedding, indexation ou frontend n'est inclus. Le module est autonome et appelable en mémoire par un composant supérieur.

### 15.5 Dépendances

Aucune dépendance externe nouvelle. Seuls la bibliothèque standard et les modèles existants de Preparation sont utilisés.

### 15.6 Qualité du code

Code typé, modulaire, lisible, déterministe, documenté et testable. Les responsabilités et erreurs sont explicites. Les composants sont testables indépendamment.

### 15.7 Livrables

1. Module Chunking complet conforme à l'arborescence.
2. Modèles publics et intermédiaires requis.
3. Composants spécialisés.
4. `StructureAwareStrategy` opérationnelle, sans stratégie future.
5. Suite de tests de la section 13.
6. Rapport de conformité.
7. Preuves techniques de couverture, absence de duplication/overlap, positions, hiérarchie, empreintes et taille.

### 15.8 Rapport final de l'agent

Le rapport présente :

1. résumé de l'implémentation ;
2. fichiers créés ;
3. correspondance sections/contrats/code ;
4. composants et interfaces ;
5. commandes et résultats des tests avec codes de sortie ;
6. contrôles d'intégrité ;
7. contrôles de sécurité ;
8. modifications hors périmètre (qui doivent être absentes ou explicitement signalées) ;
9. écarts et limites ;
10. état `CONFORME`, `PARTIELLEMENT CONFORME` ou `NON CONFORME`.

`CONFORME` n'est autorisé que si tous les critères obligatoires passent.

### 15.9 Gestion d'une ambiguïté ou contradiction

Si une règle du contrat semble incompatible avec le code réel du dépôt, l'agent identifie la section, fournit la preuve de code, décrit la contradiction et son impact, puis suspend uniquement la partie concernée. Il ne choisit pas silencieusement une autre interprétation et ne modifie pas les décisions validées.

### 15.10 Contrôle final et clôture

Le rapport de l'agent ne vaut pas acceptation. Le propriétaire du projet contrôle le code, les tests, les résultats et les modifications. La Phase 1 est clôturée seulement lorsque tous les composants et critères sont satisfaits, les tests réussissent, aucune régression n'est introduite, le périmètre est respecté et le rapport de conformité est vérifié.

### 15.11 Interdictions absolues

L'agent ne doit pas réinterpréter le contrat, modifier les décisions, implémenter une stratégie future, modifier Preparation/Extraction/Ingestion ou l'API, ajouter de la persistance, générer des embeddings, indexer, ajouter des dépendances non autorisées, affaiblir ou supprimer des tests, masquer les erreurs ou déclarer le travail terminé sans preuves.

---

## Annexe A — Décisions structurantes consolidées

1. Entrée unique : `PreparationResult.normalized_document`, transmis comme `DocumentRepresentation`.
2. Phase 1 : Structure-aware Chunking exclusivement.
3. Texte de chunk : tranche exacte de `normalized_document.text`.
4. Aucune modification de la représentation d'entrée.
5. Hiérarchie explicite et contexte des titres conservés séparément.
6. Texte résiduel obligatoirement préservé et traçable via `ChunkContentSpan`.
7. Conteneurs et descendants ne dupliquent jamais le texte.
8. Unités indivisibles : paragraphe, groupe parent/sous-liste, ligne de tableau, groupe explicitement associé et unité résiduelle.
9. Assemblage déterministe de gauche à droite ; aucun saut ou réordonnancement d'unité.
10. Taille en points de code Unicode via `len()` ; `max_characters` obligatoire, sans défaut implicite.
11. Pas d'overlap en Structure-aware ; `coverage_policy=disjoint`.
12. Identifiants définitifs et ordinals attribués par le manager après production des candidats.
13. Double empreinte : texte et représentation canonique complète.
14. Contexte séparé du contenu, avec rôles explicites.
15. Aucun ChunkSet public si un contrôle bloquant échoue.
16. Pas de réseau, stockage, persistance, API, embedding ou indexation en Phase 1.
17. Les stratégies futures ont des spécifications séparées avant leur implémentation.
18. L'agent exécute le contrat ; toute contradiction réelle doit être signalée et soumise à décision.

## Annexe B — Références internes du projet

- `docs/07_CHUNKING_ET_EMBEDDINGS.md` — cadre fonctionnel validé.
- `app/modules/preparation/document_model.py` — modèles documentaires existants.
- `app/modules/preparation/manager.py` — définition de `PreparationResult` et de `normalized_document`.
- `app/modules/preparation/document_analyzer.py` — contrôles structurels et règle de correspondance contenu/offsets, avec exception pour `LIST` et `TABLE`.

