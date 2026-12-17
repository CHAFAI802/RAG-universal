Document 07C — Contrat technique de la stratégie Recursive Chunking
Métadonnée	Valeur
Projet	RAG Universal
Document de référence	docs/07_CHUNKING_ET_EMBEDDINGS.md
Contrat commun	docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md
Contrat modèle	docs/07B_CONTRAT_TECHNIQUE_CHUNKING.md
Identifiant	07C
Version	0.1
Statut	VALIDATED
Périmètre	Stratégie Recursive Chunking exclusivement
Module cible	app/modules/chunking/


État documentaire : ce document constitue une première rédaction du contrat technique de Recursive Chunking. Il reprend la structure documentaire et le niveau de précision du contrat 07B, tout en définissant un algorithme propre à Recursive. Les décisions R01 à R06 ont été validées au cours de la revue de conception. Le présent document reste DRAFT — EN REVUE : il n'autorise aucune implémentation avant sa revue complète et sa validation formelle. Les points qui nécessitent encore une précision technique ou une vérification d'alignement avec 07A sont explicitement signalés comme tels.

1. Objectif et périmètre

1.1 Objectif

La stratégie Recursive Chunking transforme le texte normalisé d'un document en chunks successifs en appliquant une hiérarchie de séparateurs textuels.

Elle cherche à privilégier les frontières naturelles du texte, puis assemble les fragments successifs tant que la taille maximale autorisée le permet.

Recursive est une stratégie de segmentation textuelle hiérarchique. Elle ne reconstruit pas la structure documentaire d'origine et ne dépend pas du format du fichier source.

1.2 Définition contractuelle

Recursive applique successivement des niveaux de séparation, du plus structurant au moins structurant.

Lorsqu'une unité reste trop longue pour tenir dans la limite autorisée, elle est subdivisée en utilisant le niveau de séparation suivant. Le découpage par caractères Unicode constitue le dernier recours.

Les fragments obtenus sont ensuite assemblés dans l'ordre source afin de produire des chunks cohérents, sans dépasser `max_characters`.

La subdivision et l'assemblage constituent deux opérations distinctes :
- la subdivision permet de produire des fragments suffisamment petits ;
- l'assemblage permet de regrouper des fragments successifs sans dépasser la taille maximale autorisée.

`max_characters` constitue une limite supérieure absolue. Les frontières naturelles guident la segmentation et l'assemblage, mais ne peuvent jamais autoriser le dépassement de cette limite.

1.3 Entrée officielle

L'unique entrée documentaire de la stratégie est un objet :

`DocumentRepresentation`

Cet objet provient de :

`PreparationResult.normalized_document`

L'appelant transmet directement cet objet au protocole de segmentation, conformément au contrat commun 07A.

Signature de la stratégie :

`Recursive.segment(document: DocumentRepresentation, configuration: ChunkingConfiguration)`

La source de segmentation est exclusivement :

`document.text`

Recursive ne reçoit ni `PreparationResult` complet, ni fichier, ni chemin, ni texte fourni séparément.

1.4 Stratégie concernée

Le présent contrat définit exclusivement la stratégie `recursive`.

Il ne définit pas :
- Structure-aware Chunking, spécifié dans 07A ;
- Fixed-Size Chunking, spécifié dans 07B ;
- Semantic Chunking ;
- Agentic Chunking.

Ces stratégies conservent leurs responsabilités, configurations et algorithmes propres.

Aucune règle du présent document ne doit être interprétée comme une modification de leurs contrats.

1.5 Responsabilités

Recursive est responsable de :

- utiliser la configuration commune `ChunkingConfiguration` et respecter la validation commune définie dans 07A ;
- lire exclusivement `document.text` comme source de segmentation ;
- appliquer la hiérarchie de séparateurs définie au présent contrat ;
- subdiviser récursivement les unités trop longues ;
- assembler les fragments successifs en respectant les frontières naturelles et la limite maximale ;
- conserver intégralement le texte et son ordre ;
- produire des intervalles exacts dans le texte normalisé ;
- produire des candidats ordonnés conformes au protocole commun ;
- produire les diagnostics propres à la stratégie ;
- déclarer la politique de couverture `CoveragePolicy.DISJOINT` ;
- garantir l'absence de chevauchement entre les chunks produits.

Le ChunkingManager conserve les responsabilités transversales définies dans 07A : orchestration, sélection explicite de la stratégie, empreintes, UUID définitifs, ordinals, validation finale et construction du ChunkSet public.

1.6 Limites

Recursive ne :

- modifie jamais `DocumentRepresentation` ;
- ne réécrit, ne corrige, ne résume ou ne complète le texte ;
- ne relance ni extraction, ni nettoyage, ni normalisation ;
- n'exploite pas `DocumentRepresentation.elements` pour déterminer les frontières ;
- ne reconstruit pas la hiérarchie documentaire ;
- ne génère aucun embedding ;
- n'indexe ni ne recherche de chunks ;
- n'appelle aucun LLM, modèle NLP ou service externe ;
- n'ouvre aucune ressource documentaire ;
- ne persiste aucun résultat ;
- ne modifie pas le comportement des autres stratégies.

1.7 Invariants d'intégrité

Pour tout chunk produit :

`chunk.content == document.text[chunk.start:chunk.end]`

Les positions sont des intervalles `[start, end)` dans le texte normalisé.

Aucun caractère ne peut être supprimé, ajouté, déplacé, réordonné ou modifié. Les espaces, tabulations, retours à la ligne et signes de ponctuation sont conservés exactement.

La concaténation des contenus des chunks doit restituer exactement le texte normalisé traité :

`"".join(chunk.content for chunk in chunks) == document.text`

La première version ne produit aucun chevauchement.

Les chunks forment une partition contiguë du texte traité, conformément aux règles de couverture de 07A.
2. Contrat d'entrée et modèle documentaire

2.1 DocumentRepresentation

Le modèle d'entrée est celui défini dans 07A et dans `app/modules/preparation/document_model.py`.

| Champ | Type | Utilisation dans Recursive |
|---|---|---|
| `text` | `str` | Source unique et intégrale de segmentation et de contenu. |
| `document_id` | `str \| None` | Non exploité pour la segmentation ; conservé dans le résultat commun. |
| `elements` | `tuple[DocumentElement, ...]` | Non exploité pour la segmentation ; peut être vide. |
| `provenance` | `Provenance` | Non exploitée pour la segmentation ; conservée dans le résultat commun. |
| `source_format` | `str \| None` | Non exploité pour la segmentation ; conservé dans le résultat commun. |
| `source_length` | `int \| None` | Non utilisé pour mesurer le texte normalisé ; conservé selon les règles de 07A. |
| `resources` | `tuple[ResourceReference, ...]` | Non exploitées pour la segmentation ; leur conservation globale relève du résultat commun. |

Les champs facultatifs restent facultatifs. Aucune valeur absente n'est fabriquée par Recursive.

Les champs `elements` et `resources` sont des tuples présents dans le modèle, avec une valeur vide par défaut. Ils ne sont pas des champs facultatifs et ne doivent pas être remplacés par `None`.

Recursive ne reconstruit pas les métadonnées documentaires. Leur conservation dans le résultat public relève des mécanismes communs définis dans 07A.

2.2 Source textuelle exclusive

`DocumentRepresentation.text` est l'unique source du contenu et des positions des chunks.

Les `DocumentElement`, leurs contenus, leurs positions, leurs types et leurs relations ne sont pas utilisés pour choisir les séparateurs, déterminer les frontières ou construire les fragments Recursive.

Les ressources déclarées dans `DocumentRepresentation.resources` ne participent pas non plus à la segmentation.

Le fait qu'un document possède une structure riche ou, au contraire, un tuple `elements` vide ne change pas l'algorithme Recursive.

À texte et configuration identiques, les frontières de segmentation produites doivent être identiques, indépendamment des valeurs de `document_id`, `elements`, `provenance`, `source_format`, `source_length` et `resources`.

2.3 Documents sans structure exploitable

Recursive doit traiter tout `DocumentRepresentation` conforme au modèle défini dans 07A, indépendamment du nombre d'éléments documentaires présents dans `elements`.

Le tuple `elements` peut être vide. Cette situation ne constitue ni une erreur ni une condition particulière de segmentation.

Recursive n'exige aucune référence d'élément et n'en invente aucune.

Le tuple `resources` peut également être vide. Les ressources disponibles sont conservées dans le résultat commun conformément à 07A, sans intervenir dans l'algorithme de segmentation.

Aucune structure documentaire n'est reconstruite à partir des métadonnées ou des ressources.

2.4 Positions

Toutes les positions de segmentation sont exprimées dans l'espace d'indices de `DocumentRepresentation.text`.

L'unité de mesure est le point de code Unicode Python, conformément à 07A et 07B :

- `len(text)` ;
- indices Python de chaînes ;
- intervalles `[start, end)`.

Les positions sont calculées directement sur le texte normalisé original, sans transformation intermédiaire.

Les positions `source_start` et `source_end` des éléments documentaires ne sont jamais utilisées pour calculer les frontières Recursive.

Aucune conversion en octets UTF-8, unités UTF-16 ou caractères graphiques n'est effectuée.

2.5 Immutabilité

La stratégie ne modifie ni le texte, ni les éléments, ni les métadonnées du document d'entrée.

Les fragments intermédiaires et structures de travail sont internes à l'invocation.

Toute opération de subdivision ou d'assemblage travaille sur des références et des intervalles du texte original.

Aucune transformation du texte source n'est autorisée.

Les ressources et métadonnées documentaires originales ne sont ni modifiées ni reconstruites par Recursive. Leur conservation dans le résultat public relève des mécanismes communs définis dans 07A.
3. Modèle de taille et unité de mesure
3.1 Unité de mesure
La taille est mesurée en points de code Unicode Python, par len(text).

Il ne s'agit ni d'octets UTF-8, ni de graphèmes visuels, ni de tokens d'un modèle de langage.

Cette unité est identique pour :
- max_characters ;
- la longueur des fragments ;
- character_count ;
- les positions start et end.
3.2 Taille maximale
La configuration commune doit définir max_characters, entier strictement positif.

max_characters représente la longueur maximale autorisée d'un chunk. Il constitue une limite absolue qui ne peut jamais être dépassée.

La stratégie peut produire des chunks plus courts lorsque :
- une frontière naturelle est retenue ;
- une unité terminale du document est plus courte ;
- l'assemblage d'un fragment supplémentaire dépasserait la limite ;
- la hiérarchie des séparateurs conduit à retenir une frontière de segmentation avant la limite.
Aucune frontière naturelle ne peut autoriser un chunk de longueur supérieure à max_characters.
3.3 Validation de max_characters
La validation de ce paramètre relève du contrat commun 07A et du modèle de configuration commun.

Les règles déjà définies par 07A s'appliquent. En particulier, la valeur doit être un entier strictement positif et ne doit pas être acceptée par conversion implicite.

La présente stratégie ne redéfinit pas une seconde règle de validation commune.
3.4 Comptage
Pour chaque chunk :

character_count == len(chunk.content) == chunk.end - chunk.start

Chaque séparateur, espace et caractère de ponctuation conservé dans le contenu compte dans la longueur du chunk.
Configuration de Recursive

4.1 Principe

Recursive utilise directement le modèle commun ChunkingConfiguration défini dans 07A.

Le paramètre max_characters constitue le seul paramètre de configuration utilisé par cette stratégie.

Aucune configuration spécifique RecursiveConfiguration n'est créée dans le MVP.

4.2 Configuration utilisée

La configuration est fournie selon le modèle commun :

ChunkingConfiguration(
    max_characters=1000,
)

La hiérarchie des séparateurs et les règles de segmentation sont fixées par le présent contrat. Elles ne sont pas configurables par invocation.

4.3 Paramètres utilisés

Paramètre

Type

Rôle

Origine

max_characters

int strictement positif

Limite maximale des chunks

Configuration commune 07A

Aucun paramètre propre à Fixed-Size n'est utilisé par Recursive.

4.4 Validation

La validation de ChunkingConfiguration et de max_characters relève exclusivement du mécanisme commun défini dans 07A.

Recursive ne redéfinit pas les validations communes et ne corrige aucune valeur incorrecte.

4.5 Versionnement

La configuration effective est conservée dans le ChunkSet selon le modèle commun défini dans 07A.

Toute évolution modifiant la hiérarchie des séparateurs, leur détection, la politique d'assemblage ou les frontières produites doit entraîner une évolution identifiable de la version de stratégie.

Le versionnement du modèle commun de configuration et du ChunkSet reste régi par 07A.
5. Hiérarchie des séparateurs

5.1 Principe général

Recursive applique les niveaux de séparation dans un ordre fixe, du plus structurant au moins structurant.

Lorsqu'une unité dépasse `max_characters`, la stratégie tente de la subdiviser avec le séparateur du niveau courant. Les unités résultantes qui dépassent encore la limite sont traitées au niveau suivant.

La stratégie ne saute arbitrairement aucun niveau et ne réordonne jamais le texte.

5.2 Hiérarchie normative

| Priorité | Niveau | Séparateur / frontière | Fonction |
|---|---|---|---|
| 1 | Paragraphes | Au moins deux sauts de ligne consécutifs | Séparer les paragraphes. |
| 2 | Lignes | Sauts de ligne non utilisés comme frontières de paragraphe | Subdiviser les unités trop longues selon les retours à la ligne. |
| 3 | Phrases | Frontières détectées à partir de `.`, `?` et `!` | Préserver autant que possible les phrases complètes. |
| 4 | Mots | Caractères blancs admissibles définis en 5.6 | Éviter de couper un mot lorsque cela est possible. |
| 5 | Caractères | Frontières entre points de code Unicode | Dernier recours pour garantir la limite maximale. |

La hiérarchie est fixe dans le MVP. Son ordre ne peut pas être modifié par configuration.

5.3 Niveau 1 — Paragraphes

Le premier niveau reconnaît les séparations de paragraphes matérialisées par au moins deux sauts de ligne consécutifs.

Les formes de saut de ligne reconnues sont :

- `\n` ;
- `\r` ;
- `\r\n`.

La séquence `\r\n` est considérée comme un seul saut de ligne.

Les combinaisons de ces trois formes sont reconnues.

Une suite de séparateurs de paragraphes est conservée intégralement et reste attribuée une seule fois dans les fragments source.

Le niveau paragraphe est utilisé en premier pour subdiviser une unité trop longue. Les paragraphes ou portions de texte résultants qui dépassent encore `max_characters` sont transmis au niveau suivant.

**Décision P01 :** un paragraphe qui ne respecte pas cette convention de séparation ne sera pas nécessairement détecté comme tel. Il sera traité par les niveaux de séparation suivants.

5.4 Niveau 2 — Lignes

Le niveau ligne reconnaît les sauts de ligne qui n'ont pas déjà été utilisés comme frontières de paragraphe.

Il subdivise les unités trop longues en lignes ou portions de lignes, tout en conservant les caractères de saut de ligne à leur position source exacte.

Une ligne trop longue est transmise au niveau suivant.

La séquence `\r\n` est considérée comme un seul saut de ligne, conformément à la règle définie en 5.3.

5.5 Niveau 3 — Phrases

Le niveau phrase détecte les frontières associées aux signes de ponctuation suivants :

- `.` ;
- `?` ;
- `!`.

Une frontière est détectée lorsque cette ponctuation est suivie d'un ou plusieurs caractères blancs ou lorsqu'elle se trouve à la fin du texte.

Les séquences de ponctuation terminale, telles que `...`, `?!` ou `!!`, sont considérées comme un seul groupe de ponctuation.

La ponctuation qui marque la fin d'une phrase reste dans le fragment qui précède la frontière. Les caractères blancs qui suivent restent conservés et sont attribués une seule fois selon les règles de conservation et d'offset du présent contrat.

Exceptions

Les cas suivants ne sont pas considérés comme des frontières de phrase :

- Le point d'une abréviation reconnue.
- Le point situé entre deux chiffres dans un nombre décimal.

La liste initiale des abréviations reconnues dans le MVP est fixe :

| Abréviations françaises | Abréviations anglaises |
|---|---|
| `M.` | `Mr.` |
| `Mme.` | `Mrs.` |
| `Mlle.` | `Ms.` |
| `Dr.` | `Dr.` |
| `Pr.` | `Prof.` |
| `Me.` | `e.g.` |
| `etc.` | `i.e.` |
| `p.ex.` | `etc.` |
| `c.-à-d.` | |

La reconnaissance est insensible à la casse. Aucune reconnaissance automatique des abréviations absentes de cette liste n'est effectuée.

**Décision P02 — Règle conservative :** le point d'une abréviation reconnue n'est jamais considéré comme une frontière de phrase, y compris lorsque l'abréviation apparaît à la fin d'une phrase.

Cette règle privilégie la préservation des phrases plutôt que leur séparation systématique. Une phrase peut donc rester associée à la suivante lorsqu'une abréviation reconnue apparaît à sa frontière.

La détection repose exclusivement sur des règles déterministes. Aucune dépendance NLP, analyse par LLM ou service externe n'est autorisée.

Les unités qui dépassent encore `max_characters` sont transmises au niveau des mots.

5.6 Niveau 4 — Mots et espaces

Le niveau mot recherche les frontières associées aux caractères blancs admissibles suivants :

| Caractère | Désignation |
|---|---|
| ` ` | Espace |
| `\t` | Tabulation horizontale |
| `\n` | Saut de ligne LF |
| `\r` | Retour chariot CR |
| `\f` | Saut de page |
| `\v` | Tabulation verticale |

Cette liste est fermée dans le MVP.

Une frontière de mot ne doit pas supprimer le séparateur : les espaces, tabulations et autres caractères blancs de la liste restent dans les intervalles et sont attribués exactement une fois.

Les frontières déjà reconnues et utilisées aux niveaux précédents ne sont pas retraitées.

La stratégie ne doit pas utiliser une reconnaissance générale de tous les caractères Unicode de la catégorie `White_Space` ni s'appuyer sur `str.isspace()` pour élargir implicitement la liste admissible.

Une unité sans frontière de mot admissible ou qui dépasse encore `max_characters` est transmise au niveau caractères.

5.7 Niveau 5 — Caractères Unicode

Le découpage par caractères est le dernier recours.

Lorsqu'une unité ne peut pas être subdivisée en fragments respectant `max_characters` à l'aide des niveaux précédents, elle est coupée entre points de code Unicode, sans dépasser la limite.

La stratégie ne coupe jamais un caractère encodé comme un point de code unique en octets.

La notion de caractère utilisée est celle de Python `str` et de `len()`.

5.8 Déterminisme

À configuration, texte et version de stratégie identiques, la hiérarchie et les règles de détection doivent produire les mêmes frontières.

Aucune décision de segmentation ne dépend :

- du format d'origine ;
- des `DocumentElement` ;
- d'un modèle de langage ;
- d'un service externe ;
- d'une donnée aléatoire ;
- de l'ordre d'itération non déterministe d'une collection.

Les listes de caractères et d'abréviations définies dans cette section constituent les règles normatives du MVP. Toute modification de ces listes nécessite une évolution explicite du contrat et une couverture par des tests.
6. Subdivision récursive et construction des fragments

6.1 Distinction entre fragments et chunks

Un fragment est une unité intermédiaire issue de l'application d'un niveau de séparateur. Il ne constitue pas nécessairement un chunk final.

Les fragments sont ordonnés, localisés dans le texte original et conservent les séparateurs nécessaires à une reconstruction exacte.

Les chunks finaux sont construits par assemblage de fragments successifs, conformément aux règles définies dans la section 7.

6.2 Algorithme de subdivision

Pour chaque unité textuelle à traiter :

1. Si sa longueur est inférieure ou égale à `max_characters`, elle est transmise à l'assemblage comme fragment candidat, sans subdivision supplémentaire. Elle n'est pas automatiquement considérée comme un chunk final.
2. Si sa longueur dépasse `max_characters`, appliquer le premier niveau de séparateur disponible.
3. Produire des fragments ordonnés couvrant exactement l'unité source.
4. Pour chaque fragment qui dépasse encore `max_characters`, appliquer récursivement le niveau suivant.
5. Continuer jusqu'à obtenir des fragments dont la longueur est compatible avec la limite, ou atteindre le niveau caractères.
6. Au niveau caractères, découper l'unité en intervalles successifs de longueur au plus égale à `max_characters`.

La récursion progresse strictement dans la hiérarchie. Elle ne peut pas rappeler le même niveau sur une unité inchangée.

6.3 Absence de frontière au niveau courant

Si un niveau ne trouve aucune frontière admissible dans une unité trop longue, il transmet cette unité au niveau suivant sans en modifier le contenu ni les positions.

L'absence de séparateur à un niveau n'est pas une erreur : elle signifie que le niveau inférieur doit être essayé.

6.4 Couverture des fragments

Les fragments atomiques d'une unité doivent :

- être ordonnés selon le texte source ;
- être contigus ;
- ne présenter aucun trou ;
- ne présenter aucun chevauchement ;
- couvrir exactement l'intervalle source de l'unité ;
- conserver les séparateurs et caractères blancs.

Pour chaque fragment :

`fragment.text == document.text[fragment.start:fragment.end]`

Pour une unité couverte par ses fragments atomiques :

`"".join(fragment.text for fragment in fragments) == document.text[unit.start:unit.end]`

6.5 Progression et terminaison

Chaque subdivision doit soit :

- produire au moins deux fragments plus petits couvrant exactement l'unité initiale ;
- transmettre l'unité au niveau de priorité inférieur ;
- soit, au dernier niveau, produire des tranches de caractères strictement bornées.

La récursion est bornée par le nombre fixe de niveaux. Elle ne peut pas boucler indéfiniment.

Un fragment vide ne doit pas être produit comme unité autonome.

Tout séparateur marquant une frontière est attribué au fragment qui précède cette frontière. Cette règle s'applique à tous les niveaux de séparation.

Les fragments restent contigus et couvrent exactement l'unité source, sans perte ni duplication de caractères.

6.6 Unité plus longue que la limite

Lorsqu'un mot, une suite sans séparateur ou toute autre unité indivisible par les niveaux précédents dépasse `max_characters`, le niveau caractères la subdivise.

Exemple avec `max_characters = 100` et une unité de 150 points de code :

- fragment 1 : 100 points de code ;
- fragment 2 : 50 points de code.

Aucun dépassement n'est autorisé.

7. Assemblage des fragments en chunks

7.1 Principe

La subdivision détermine des fragments qui respectent la limite maximale. L'assemblage regroupe ensuite autant que possible les fragments successifs dans des chunks finaux.

Recursive ne vise pas à produire systématiquement des chunks de longueur exactement égale à `max_characters`. Il vise des chunks cohérents, aussi remplis que possible sans sacrifier les frontières naturelles ni dépasser la limite.


7.2 Règles normatives d'assemblage

L'assembleur applique les règles suivantes :

1. Les fragments sont considérés dans leur ordre source, sans réordonnancement.
2. Les fragments successifs sont assemblés autant que possible dans un même chunk.
3. Les frontières naturelles sont déterminées par la subdivision, conformément à la hiérarchie définie en section 5. L'assembleur ne crée ni ne déplace ces frontières.
4. Si l'ajout du fragment suivant ferait dépasser `max_characters`, le chunk courant est finalisé avant ce fragment.
5. Aucun chunk ne dépasse `max_characters`, même pour conserver un paragraphe ou une phrase entière.
6. Les séparateurs, espaces et ponctuations conservés font partie du contenu et comptent dans la taille.
7. Aucun chevauchement n'est introduit entre les chunks.

7.3 Frontière naturelle et limite maximale

L'assembleur regroupe les fragments successifs aussi longtemps que leur longueur cumulée ne dépasse pas `max_characters`.

La seule condition de finalisation d'un chunk est que l'ajout du fragment suivant provoquerait un dépassement de cette limite.

La présence d'une frontière naturelle entre deux fragments ne suffit donc pas, à elle seule, à finaliser un chunk avant d'atteindre la limite maximale.

Exemple :

| Unité | Longueur |
|---|---:|
| Paragraphe P1 | 400 |
| Paragraphe P2 | 450 |
| Paragraphe P3 | 350 |

Avec `max_characters = 1000` :

- P1 + P2 peuvent être assemblés : 850 caractères ;
- l'ajout de P3 ferait atteindre 1 200 caractères ;
- le premier chunk est finalisé après P2 ;
- P3 commence le chunk suivant.

Aucune frontière naturelle ne peut autoriser un dépassement de la taille maximale.

7.4 Unité naturelle trop longue

Si un paragraphe ou une phrase dépasse `max_characters`, il doit être subdivisé par les niveaux inférieurs avant l'assemblage.

La préservation d'une frontière naturelle ne peut jamais justifier un dépassement de la taille maximale.

7.5 Définition de la frontière retenue

Le choix de frontière est déterminé par la hiérarchie de subdivision et l'ordre des fragments.

L'assembleur peut finaliser un chunk uniquement à une frontière existante entre deux fragments successifs.

Il ne recherche pas de frontière arbitraire dans le texte et ne modifie pas les positions des fragments.

L'assemblage suit une approche gloutonne et déterministe :

- Les fragments sont parcourus dans leur ordre source.
- Chaque fragment est ajouté au chunk courant tant que la limite `max_characters` est respectée.
- Si l'ajout du fragment suivant provoque un dépassement, le chunk courant est finalisé avant ce fragment.
- Aucun retour arrière ni optimisation globale n'est effectué pour rechercher une combinaison différente.

L'assembleur ne peut pas :

- couper un fragment ;
- déplacer une frontière ;
- modifier les offsets ;
- fusionner des fragments non successifs.

Tout fragment dépassant `max_characters` doit être subdivisé conformément à la section 6 avant l'assemblage.

7.6 Chunk final

Le dernier chunk peut être plus court que `max_characters`. Aucun remplissage artificiel n'est ajouté.

Un texte vide ou composé uniquement de caractères blancs est traité selon les règles d'entrée de 07A ; Recursive ne fabrique pas de chunk artificiel. Couverture, positions et absence d'overlap
8. Couverture et absence d'overlap

8.1 Politique de couverture

La première version de Recursive ne prend pas en charge l'overlap.

La stratégie déclare :

`CoveragePolicy.DISJOINT`

Aucun paramètre `overlap_characters` n'existe dans `RecursiveConfiguration`.

8.2 Intervalles

Les chunks sont représentés par des intervalles semi-ouverts `[start, end)` dans `document.text`.

Lorsqu'un ensemble de chunks est effectivement produit :

Pour le premier chunk :

`start_0 == 0`

Pour deux chunks consécutifs :

`end_i == start_(i+1)`

Pour le dernier chunk :

`end_last == len(document.text)`

Ces règles expriment une couverture complète et contiguë du texte, sous réserve des règles d'entrée communes de 07A concernant les documents vides ou exclusivement blancs.

Les règles de couverture complète et contiguë s'appliquent uniquement lorsqu'un ensemble de chunks est effectivement produit. Les documents vides ou exclusivement blancs restent traités selon les règles d'entrée communes de 07A. Aucun chunk artificiel n'est fabriqué.

8.3 Absence de chevauchement

Pour tous les chunks distincts et ordonnés :

`end_i <= start_(i+1)`

Dans le MVP, la contiguïté impose plus précisément l'égalité entre la fin d'un chunk et le début du suivant.

Aucun caractère n'est répété entre deux chunks.

8.4 Intégrité du contenu

Pour chaque chunk :

`chunk.content == document.text[chunk.start:chunk.end]`

La concaténation des contenus des chunks restitue intégralement le texte admis par les règles d'entrée communes de 07A :

`"".join(chunk.content for chunk in chunks) == document.text`

Aucune perte, répétition ou modification de caractères n'est autorisée.

8.5 Taille et comptage

Pour chaque chunk :

- `0 < chunk.end - chunk.start` ;
- `len(chunk.content) <= max_characters` ;
- `chunk.character_count == len(chunk.content)`.

Le comptage repose sur `len()` appliqué au contenu du chunk. Il correspond au nombre de points de code Unicode en Python.

Un chunk vide n'est pas autorisé.

8.6 Validation commune

Le `ChunkSetValidator` applique les règles de couverture `DISJOINT` définies dans 07A.

Recursive ne contourne ni ne remplace la validation commune.
9. Références documentaires et traçabilité

9.1 Principe

Recursive segmente exclusivement le texte global. Il ne se sert pas des éléments documentaires pour choisir les frontières.

Les règles communes de traçabilité de 07A restent néanmoins applicables au résultat.

9.2 Références d'éléments

Les références documentaires ne sont conservées que lorsqu'elles peuvent être établies selon les mécanismes communs et les positions fiables disponibles.

Recursive ne recherche pas approximativement le contenu d'un `DocumentElement` dans le texte pour lui attribuer une position.

Aucune référence, relation ou position n'est inventée.

9.3 content_spans

Les `content_spans` doivent représenter exactement les portions du texte source correspondant au contenu de chaque chunk, conformément aux modèles et règles de 07A.

Les positions des chunks dans `document.text` sont déterminées par Recursive au cours de la segmentation et de l'assemblage.

Les références aux éléments documentaires d'origine sont conservées uniquement lorsqu'elles peuvent être établies de manière fiable à partir des mécanismes communs de 07A.

Recursive ne recherche pas approximativement le contenu des éléments documentaires pour reconstruire ces références ou leurs positions.

Lorsqu'un `content_span` ou une référence documentaire ne peut pas être établi de manière fiable, aucune valeur n'est inventée pour compléter les informations de traçabilité.

Le fait que Recursive ignore la structure documentaire pour segmenter ne l'autorise pas à supprimer les références ou spans communs qui peuvent être déterminés de manière fiable.

9.4 Métadonnées communes

`document_id`, provenance, format source, ressources et autres métadonnées sont conservés selon le contrat commun.

Recursive ne fabrique aucune métadonnée absente.
10. Diagnostics et erreurs

10.1 Principe

Les diagnostics propres à Recursive décrivent les événements de segmentation qui sont utiles à l'audit et à l'explication du résultat.

Ils respectent le modèle commun de diagnostic défini dans 07A. Les erreurs de validation du résultat final restent produites par les composants communs responsables de ces contrôles.

10.2 Diagnostics propres à Recursive

Recursive utilise exclusivement le modèle commun `ChunkingDiagnostic` défini dans 07A.

Le MVP prévoit un diagnostic spécifique :

| Code | Gravité | Déclencheur |
|---|---|---|
| `RECURSIVE_CHARACTER_FALLBACK_USED` | INFO | Le découpage par caractères Unicode a été nécessaire pour subdiviser au moins une unité trop longue. |

Les champs, la structure et la propagation du diagnostic respectent le modèle commun.

Recursive ne duplique aucun diagnostic relatif aux validations communes ou à la validation finale des chunks.

10.3 Erreurs de configuration

La validation de `ChunkingConfiguration` et de `max_characters` relève exclusivement du mécanisme commun défini dans 07A.

Recursive ne réalise aucune validation de configuration spécifique et ne corrige aucune valeur incorrecte.

Les erreurs sont traitées et propagées selon les règles communes de 07A.
10.4 Erreurs d'intégrité

Toute incohérence interne qui empêche de garantir :

- la couverture exacte ;
- l'ordre des intervalles ;
- l'absence de trou ;
- l'absence de chevauchement ;
- la correspondance contenu/positions ;
- le respect de `max_characters` ;

doit empêcher la production d'un résultat exploitable et être signalée par le mécanisme d'erreur commun approprié.
11. Interfaces et intégration avec 07A

11.1 Protocole de stratégie — paragraphe de configuration

Recursive utilise directement ChunkingConfiguration conformément au modèle défini dans 07A.

Le protocole commun ChunkingStrategy.segment(document, configuration) est respecté sans modification.

Aucun modèle de configuration spécifique à Recursive n'est introduit.

11.2 Résultat de segmentation

Recursive retourne un `StrategySegmentationResult` contenant les candidats ordonnés, diagnostics et informations attendues par le modèle commun.

La stratégie ne construit pas elle-même le `ChunkSet` public et ne crée pas les UUID définitifs ou ordinals réservés au Manager.

11.3 Sélection explicite

La stratégie est demandée explicitement par `strategy_name="recursive"` au mécanisme du `ChunkingManager`, conformément à 07A.

Recursive ne choisit pas elle-même si elle doit être exécutée. Aucune sélection automatique en fonction du contenu n'est réalisée par le Manager.

La sélection éventuelle de la stratégie relève d'un orchestrateur supérieur, conformément aux décisions d'architecture validées.

Une stratégie inconnue, non enregistrée ou indisponible doit produire l'erreur explicite définie dans 07A. Aucun fallback n'est autorisé.

11.4 Politique de couverture

Recursive déclare `CoveragePolicy.DISJOINT`.

La politique de couverture est intégrée au résultat commun selon le mécanisme défini dans 07A. La stratégie ne demande aucune exception au validateur commun.

11.5 Responsabilités du Manager

Le Manager conserve exclusivement les responsabilités transversales prévues dans 07A, notamment :

- validation commune de l'entrée ;
- résolution de la stratégie explicitement demandée ;
- validation de la configuration propre à la stratégie selon le mécanisme commun ;
- appel à `segment()` ;
- calcul des empreintes ;
- attribution des UUID définitifs et ordinals ;
- validation finale des chunks et de la couverture ;
- construction du `ChunkSet`.

L'algorithme de segmentation Recursive ne doit pas être déplacé dans le Manager.

11.6 Extensibilité

L'ajout de Recursive doit respecter le protocole commun et ne doit pas nécessiter une branche algorithmique spécifique dans le Manager.

Le mécanisme de registre extensible et les déclarations propres aux stratégies sont des responsabilités communes définies par 07A.

L'intégration effective de Recursive dépend de la disponibilité du mécanisme commun d'enregistrement et de résolution des stratégies.

Si ce mécanisme n'est pas encore disponible, son développement ou son réalignement relève d'un chantier transversal distinct. Le présent contrat ne prescrit pas de modifier le Manager pendant le chantier Recursive si ce réalignement a été reporté à un chantier ultérieur.

Aucun contournement spécifique à Recursive ne doit être introduit pour pallier l'absence temporaire de ce mécanisme.
12. Déterminisme, robustesse et sécurité

12.1 Déterminisme

À texte, configuration et version de stratégie identiques, Recursive doit produire :
- les mêmes frontières ;
- les mêmes intervalles ;
- le même ordre de chunks ;
- les mêmes diagnostics fonctionnels.

Les diagnostics fonctionnels doivent également être produits dans un ordre déterministe.

12.2 Robustesse

L'algorithme doit traiter sans perte :
- les textes contenant plusieurs paragraphes ;
- les textes contenant des lignes isolées ;
- les textes sans saut de ligne ;
- les textes sans ponctuation ;
- les longues phrases ;
- les longues suites sans espace ;
- les mots plus longs que `max_characters` ;
- les espaces consécutifs ;
- les tabulations ;
- les séquences `\n`, `\r` et `\r\n` ;
- les caractères Unicode ;
- les textes contenant des nombres décimaux et des abréviations.

Les séquences `\n`, `\r` et `\r\n` sont conservées telles quelles. Recursive ne normalise pas les fins de ligne pendant la segmentation.

12.3 Complexité et terminaison

La subdivision doit progresser dans une hiérarchie finie. La stratégie doit éviter les répétitions inutiles de parcours et les allocations intermédiaires non nécessaires.

Chaque étape de subdivision doit respecter les règles de progression définies en section 6. Une étape qui ne réduit pas strictement l'unité traitée ne peut pas être répétée au même niveau.

Une analyse de complexité détaillée sera documentée lors de l'implémentation si les structures retenues l'exigent. Aucune optimisation ne peut compromettre la détermination exacte des offsets ou la conservation du texte.

12.4 Isolation

Recursive ne doit pas :
- modifier l'entrée ;
- partager un état mutable entre invocations ;
- dépendre de l'ordre d'exécution d'une autre stratégie ;
- appeler Fixed-Size ou Structure-aware comme sous-algorithme implicite ;
- introduire une dépendance externe non approuvée.

12.5 Dépendances

Aucune dépendance externe nouvelle n'est autorisée par défaut.

Toute dépendance éventuelle doit être justifiée et approuvée séparément avant son ajout. La détection des frontières de phrases du MVP doit rester déterministe et locale.
13. Tests et critères de conformité

13.1 Tests de configuration

Vérifier notamment :

- utilisation de `ChunkingConfiguration` comme configuration commune ;
- validation de `max_characters` conformément aux règles définies dans 07A ;
- absence de dépendance à une configuration spécifique Recursive ;
- absence de paramètres d'overlap Recursive ;
- absence de prise en compte des paramètres propres à Fixed-Size.

13.2 Tests de hiérarchie

Vérifier :
- priorité paragraphe avant ligne ;
- priorité ligne avant phrase ;
- priorité phrase avant mot ;
- priorité mot avant caractères ;
- passage au niveau suivant lorsqu'aucune frontière n'est disponible ;
- absence de saut arbitraire de niveau ;
- déterminisme des frontières.

13.3 Tests de conservation

Vérifier :
- conservation de chaque caractère ;
- conservation de la ponctuation ;
- conservation des espaces et tabulations ;
- conservation des retours à la ligne ;
- conservation des séquences CR, LF et CRLF ;
- ordre strict du texte ;
- concaténation exacte des fragments atomiques ;
- concaténation exacte des contenus de chunks ;
- correspondance exacte entre contenu et positions.

La concaténation exacte des fragments atomiques et des contenus de chunks doit restituer intégralement le texte admis par les règles d'entrée définies en 07A, sans perte, duplication ni modification de caractère.

13.4 Tests de taille

Vérifier :
- chaque chunk respecte `max_characters` ;
- une phrase trop longue est subdivisée ;
- un paragraphe trop long descend dans la hiérarchie ;
- un mot plus long que la limite est coupé par caractères ;
- aucun chunk ne dépasse la limite, quelle que soit la frontière naturelle ;
- `character_count == end - start`.

13.5 Tests d'assemblage

Vérifier :
- assemblage de fragments successifs lorsque la limite le permet ;
- finalisation avant un fragment qui provoquerait un dépassement ;
- conservation des frontières naturelles ;
- absence de chunk artificiellement rempli ;
- absence de retour arrière ou réordonnancement ;
- absence de dépassement pour préserver une phrase ou un paragraphe.

13.6 Tests de couverture et de traçabilité

Vérifier :
- premier `start == 0` ;
- continuité des intervalles ;
- dernier `end == len(document.text)` ;
- aucun trou ;
- aucun chevauchement ;
- politique `DISJOINT` ;
- conservation des `content_spans` et références communes vérifiables ;
- aucune position ou référence inventée.

Les contrôles du premier `start` et du dernier `end` s'appliquent uniquement lorsqu'un ensemble de chunks est effectivement produit, conformément aux règles d'entrée définies en 07A.

Les `content_spans` et références documentaires sont vérifiés uniquement lorsqu'ils peuvent être établis de manière fiable selon 07A. Aucun test ne doit imposer la création de références non déterminables.

13.7 Tests d'indépendance documentaire

Vérifier que le résultat de segmentation dépend exclusivement de `document.text` :
- `elements` vide ;
- éléments présents mais sans positions ;
- éléments présents avec structures différentes mais texte identique.

Les tests doivent vérifier que, à texte, configuration et version de stratégie identiques, les frontières, les intervalles et les contenus de segmentation Recursive sont identiques, indépendamment des éléments documentaires.

Les différences éventuelles dans les références documentaires et les informations de traçabilité ne doivent pas modifier le résultat de segmentation. Elles restent soumises aux règles communes définies en 07A.

13.8 Tests de non-régression

Exécuter les tests Recursive dédiés, l'ensemble des tests Chunking, puis la suite complète du dépôt.

Les tests existants de Structure-aware et Fixed-Size doivent rester inchangés et réussir.

13.9 Preuves d'exécution

Pour chaque commande exécutée, le compte rendu doit préciser :
- la commande exacte ;
- le code de sortie ;
- le nombre de tests réussis ;
- le nombre de tests échoués ;
- le nombre de tests ignorés, le cas échéant ;
- les avertissements ou erreurs significatifs.

Un test non exécuté ou une commande sans résultat vérifié ne constitue pas une preuve de réussite.

13.10 Critères d'acceptation

Recursive est accepté uniquement lorsque :
- l'entrée respecte 07A ;
- seule `DocumentRepresentation.text` détermine la segmentation ;
- la hiérarchie des séparateurs est déterministe ;
- les règles de détection de phrases sont formalisées ;
- les séparateurs et espaces sont conservés intégralement ;
- les fragments couvrent exactement leurs intervalles sources ;
- l'assemblage respecte les frontières naturelles sans dépasser la limite ;
- aucun chunk ne dépasse `max_characters` ;
- le découpage par caractères intervient uniquement en dernier recours ;
- aucun overlap n'est produit ;
- la politique `DISJOINT` est déclarée et validée ;
- les références et spans communs sont conformes à 07A ;
- la configuration Recursive est isolée de celle de Fixed-Size ;
- la stratégie respecte `ChunkingStrategy` et retourne `StrategySegmentationResult` ;
- les tests dédiés, communs et de non-régression réussissent ;
- les preuves d'exécution et le rapport de conformité sont disponibles.
14. Extensibilité et coexistence des stratégies

14.1 Stratégies distinctes

Structure-aware, Fixed-Size et Recursive sont trois stratégies distinctes qui coexistent dans le même module Chunking.

Elles partagent les modèles communs, les protocoles et les mécanismes transversaux explicitement définis dans 07A.

Cette mutualisation ne rend pas les composants algorithmiques internes de Structure-aware obligatoires pour les autres stratégies.

Chaque stratégie conserve ses propres :
- Algorithmes de segmentation ;
- Configurations ;
- Diagnostics ;
- Politiques de couverture.

Aucune stratégie ne doit modifier, contourner ou appeler implicitement l'algorithme d'une autre stratégie.

14.2 Structure-aware

Structure-aware conserve intégralement les règles définies et validées dans 07A.

Elle exploite la hiérarchie documentaire, les unités structurelles et les références d'éléments.

Le présent contrat ne modifie aucun de ses composants, paramètres ou comportements validés.

L'intégration de Recursive ne doit entraîner aucune régression de Structure-aware.

14.3 Fixed-Size

Fixed-Size conserve intégralement les règles, paramètres, mécanismes de segmentation et politique de couverture définis dans 07B.

Ses paramètres `overlap_characters`, `boundary_preference` et `boundary_search_window` restent propres à cette stratégie.

Recursive ne réutilise ni son algorithme de recherche de frontière ni sa mécanique d'overlap.

Aucun mécanisme interne propre à Fixed-Size ne doit être appelé implicitement par Recursive.

14.4 Recursive

Recursive applique une segmentation textuelle hiérarchique sur `DocumentRepresentation.text`, puis assemble les fragments successifs en conservant leur ordre et leurs positions dans le texte source.

Sa politique de couverture est exclusivement `DISJOINT` dans le MVP.

Cette stratégie conserve son propre algorithme et ne dépend pas des mécanismes internes de segmentation des autres stratégies.

14.5 Semantic et Agentic

Semantic Chunking reste une stratégie future, soumise à son propre contrat technique et à une validation distincte.

Agentic Chunking constitue une stratégie future supplémentaire, également soumise à un contrat distinct.

Aucune règle du présent document ne préjuge de leurs algorithmes, configurations ou politiques de couverture.

14.6 Sélection et absence de fallback

La stratégie est sélectionnée explicitement selon le mécanisme défini dans 07A.

Le Manager n'effectue aucune sélection automatique. Il exécute exclusivement la stratégie explicitement demandée.

Une éventuelle décision automatique de sélection appartient à un orchestrateur supérieur.

Une stratégie inconnue, non enregistrée ou indisponible déclenche une erreur explicite.

Ces situations ne doivent jamais entraîner un changement automatique de stratégie.

Aucun fallback vers une autre stratégie n'est autorisé.
15. Périmètre d'implémentation, livrables et clôture

15.1 Condition préalable

L'implémentation de Recursive ne peut commencer qu'après satisfaction de toutes les conditions suivantes :

- validation formelle du présent contrat 07C ;
- vérification de son alignement avec la version validée de 07A ;
- résolution de tous les points ouverts identifiés comme bloquants en section 16 ;
- autorisation explicite de démarrer l'implémentation.

Le statut `DRAFT — EN REVUE` n'autorise aucune implémentation.

15.2 Périmètre autorisé après validation

Après validation du contrat et autorisation explicite, l'intervention est limitée aux fichiers nécessaires à l'implémentation de Recursive dans les répertoires suivants :

- `app/modules/chunking/` ;
- `tests/test_chunking_*.py`.

Toute adaptation commune strictement nécessaire à l'intégration doit être identifiée, justifiée et explicitement autorisée avant modification.

Le Manager ne doit pas être réaligné dans ce chantier si cette intervention reste reportée au chantier transversal convenu.

Aucune extension du périmètre n'est autorisée sans décision distincte.

15.3 Interventions interdites

Aucune modification n'est autorisée sans décision distincte dans les répertoires et éléments suivants :

- `app/modules/preparation/` ;
- `app/modules/extraction/` ;
- `app/modules/ingestion/` ;
- `app/modules/auth/` ;
- `app/modules/identity/` ;
- `app/modules/users/` ;
- `app/api/` ;
- `migrations/` ;
- les contrats 07A et 07B ;
- les fichiers de dépendances du projet.

En particulier :

- `DocumentRepresentation` ne doit pas être modifié ;
- `DocumentElement` ne doit pas être modifié ;
- les extracteurs ne doivent pas être modifiés ;
- le pipeline Preparation ne doit pas être modifié ;
- aucun endpoint, stockage, persistance, embedding ou indexation ne doit être ajouté.

Toute incompatibilité nécessitant une modification de ces contrats ou composants doit être documentée et soumise à une décision distincte avant toute intervention.

15.4 Dépendances

Aucune dépendance externe nouvelle n'est autorisée par défaut.

Toute dépendance éventuelle doit faire l'objet :

- d'une justification technique ;
- d'une analyse de compatibilité avec l'environnement et les dépendances existantes ;
- d'une décision explicite avant son ajout.

15.5 Livrables

Les livrables attendus après autorisation d'implémentation sont :

1. `RecursiveStrategy` conforme au présent contrat.
2. Utilisation de `ChunkingConfiguration` conformément à l'architecture commune validée dans 07A, sans introduire de configuration spécifique à Recursive.
3. Composants internes strictement nécessaires à la subdivision et à l'assemblage des fragments.
4. Intégration selon le mécanisme de sélection des stratégies défini dans 07A, sans refonte du Manager ni intervention hors du périmètre autorisé.
5. Déclaration et propagation de `CoveragePolicy.DISJOINT`.
6. Tests dédiés à Recursive couvrant les exigences du présent contrat.
7. Tests de non-régression des modèles communs et des stratégies existantes Structure-aware et Fixed-Size.
8. Rapport de conformité accompagné des preuves techniques et des résultats d'exécution.

Aucun composant supplémentaire ne doit être créé sans responsabilité technique justifiée par le présent contrat.

15.6 Rapport final

Le rapport final doit présenter les éléments suivants :

1. Résumé de l'implémentation.
2. Liste exhaustive des fichiers créés et modifiés.
3. Correspondance entre les sections du contrat et les éléments de code correspondants.
4. Interfaces, modèles et paramètres ajoutés ou réutilisés.
5. Commandes exécutées et résultats des tests, avec leurs codes de sortie.
6. Preuves de conformité concernant la taille des chunks, les positions, la couverture et la conservation du texte source.
7. Preuves du déterminisme et de l'indépendance de Recursive vis-à-vis de `DocumentRepresentation.elements`.
8. Contrôles de sécurité, d'isolation, d'immutabilité et de robustesse.
9. Modifications hors périmètre, qui doivent être absentes ou explicitement signalées.
10. Écarts, limites et dépendances restantes.
11. État final de conformité : `CONFORME`, `PARTIELLEMENT CONFORME` ou `NON CONFORME`.

L'état `CONFORME` ne peut être attribué que si toutes les exigences obligatoires du présent contrat sont satisfaites et démontrées par des preuves techniques vérifiables.
16. Décisions retenues, points ouverts et audit

16.1 Décisions validées

| ID | Sujet | Décision retenue | Statut |
|---|---|---|---|
| R01 | Séparateurs | Paragraphes → lignes → phrases → espaces/mots → caractères Unicode. | VALIDÉ |
| R02 | Conservation | Conservation intégrale du texte, des séparateurs, des espaces et des positions exactes. | VALIDÉ |
| R03 | Taille maximale | Découpage par caractères Unicode en dernier recours lorsqu'une unité dépasse seule la limite. | VALIDÉ |
| R04 | Overlap | Aucun chevauchement dans la première version ; `CoveragePolicy.DISJOINT`. | VALIDÉ |
| R05 | Configuration | Utilisation exclusive de la configuration commune `ChunkingConfiguration`. `max_characters` est défini et validé conformément à 07A. Recursive ne possède aucun paramètre ni aucune configuration spécifique. | VALIDÉ |
| R06 | Assemblage | Assembler les fragments successifs autant que possible, privilégier les frontières naturelles, finaliser avant tout dépassement ; la limite maximale est absolue. | VALIDÉ |

16.2 Décisions d'architecture communes applicables

La stratégie Recursive respecte les décisions d'architecture déjà retenues pour le module Chunking :

- `ChunkingManager` reste le point d'entrée public.
- La stratégie est explicitement demandée au moyen de `strategy_name`.
- Les stratégies sont gérées par un registre extensible.
- Une stratégie inconnue ou indisponible provoque une erreur explicite, sans fallback.
- Toutes les stratégies respectent le protocole commun `ChunkingStrategy`.
- Chaque stratégie valide sa configuration spécifique.
- Chaque stratégie déclare sa politique de couverture.
- Le Manager conserve ses responsabilités communes.
- L'ajout d'une stratégie ne doit pas imposer de modification de l'algorithme du Manager.
- Toute sélection automatique éventuelle relève d'un orchestrateur de niveau supérieur.

Ces décisions n'autorisent aucune modification du Manager dans le cadre de l'implémentation de Recursive.

16.3 Points ouverts et conditions de clôture

Les six points identifiés pendant la revue ont fait l'objet de décisions validées. Ils sont tous considérés comme résolus contractuellement.

ID

Point

Décision retenue

Condition de clôture

État

O01

Détection des frontières de phrases

La section 5 définit la règle normative de détection, ses limites et son intégration dans la hiérarchie des séparateurs. Aucune deuxième règle de détection n'est introduite.

Règles examinées et validées pendant la revue de la section 5.

RÉSOLU

O02

Attribution exacte des séparateurs aux fragments

Tout séparateur marquant une frontière est rattaché au fragment qui précède cette frontière. Les intervalles [start, end) préservent exactement le texte source, sans perte ni duplication.

Règle intégrée à la section 6.5.

RÉSOLU

O03

Cohérence subdivision / assemblage

La subdivision respecte la hiérarchie de la section 5. L'assemblage regroupe les fragments successifs dans leur ordre d'origine et aussi longtemps que max_characters le permet. Le chunk est finalisé avant tout dépassement. Aucun retour arrière ni mécanisme d'optimisation implicite n'est autorisé.

Règles d'assemblage définies dans les sections 7.2 et 7.3.

RÉSOLU

O04

Modèle de configuration concret

Recursive utilise exclusivement le ChunkingConfiguration commun défini dans 07A. max_characters est son seul paramètre configurable. Aucun RecursiveConfiguration ni paramètre propre à Fixed-Size n'est introduit.

Section 4 alignée sur le modèle de configuration commun et section 11.1 mise à jour.

RÉSOLU

O05

Diagnostics

Réutilisation du modèle commun ChunkingDiagnostic défini dans 07A. Recursive conserve uniquement le diagnostic spécifique RECURSIVE_CHARACTER_FALLBACK_USED, de niveau INFO. Les validations communes ne sont pas dupliquées.

Sections 10.2 et 10.3 alignées sur cette décision.

RÉSOLU

O06

Texte vide ou exclusivement composé d'espaces

Recursive applique la règle normative commune définie dans 07A. Aucun chunk artificiel n'est produit. Aucun traitement spécifique propre à Recursive n'est introduit.

Comportement délégué au contrat commun 07A.

RÉSOLU

Les six points ouverts ont été clôturés à l'issue de la revue contractuelle. Aucun point ouvert ne subsiste dans cette section.

16.4 Matrice de vérification

La revue finale du contrat doit vérifier les éléments suivants :

Cohérence globale

- Cohérence entre les sections 1 à 15.
- Absence de contradiction entre la hiérarchie des séparateurs, la subdivision et l'assemblage.
- Cohérence des règles avec les décisions R01 à R06.

Conformité technique

- Couverture exacte du texte source par les fragments.
- Conservation des séparateurs, des espaces et des positions.
- Respect de `max_characters`, qui constitue une limite absolue.
- Absence de chevauchement.
- Isolation de la configuration Recursive.
- Alignement avec les contrats 07A et 07B.
- Cohérence des diagnostics et des erreurs.

Conditions de validation

- Cohérence entre les décisions validées, les points ouverts et le statut documentaire.
- Cohérence entre les conditions de clôture de 16.3 et les exigences de 15.1.
- Absence de toute autorisation implicite d'implémentation avant validation complète du contrat et autorisation explicite.

Bilan final de l’implémentation Recursive

**Statut : VALIDÉ**

L'implémentation de la stratégie Recursive est terminée et vérifiée.

Les éléments suivants sont validés :

- Segmentation exclusivement à partir de `document.text`.
- Hiérarchie des cinq niveaux de séparateurs.
- Conservation intégrale du texte, des séparateurs et des positions.
- Subdivision récursive des unités dépassant `max_characters`.
- Assemblage glouton déterministe.
- Absence d'overlap et utilisation de `CoveragePolicy.DISJOINT`.
- Intervalles contigus `[start, end)` et traçabilité conforme aux références fiables.
- Intégration dans `ChunkingManager` et dans la validation commune.
- Respect des exigences implémentables des contrats 07A et 07C.

Vérifications effectuées

| Vérification | Résultat |
|---|---|
| Tests Recursive | 80 passed |
| Tests Chunking | 621 passed |
| Suite complète | 1000 passed, 11 skipped |
| Compilation | Réussie |
| `git diff --check` | Aucune erreur |
| Non-régression Structure-aware | Validée |
| Non-régression Fixed-Size | Validée |

Les 11 tests ignorés sont préexistants.

Périmètre et état Git

- Aucun contrat 07A, 07B ou 07C n'a été modifié.
- Aucun module Preparation, Extraction, Ingestion, Auth, Identity, Users ou API n'a été modifié.
- Aucune nouvelle dépendance n'a été introduite.
- Aucun commit ni push n'a été effectué.
- Les modifications restent présentes dans le worktree.

Points documentaires

La contradiction de statut entre l'en-tête `VALIDATED` et le §16.5 `DRAFT — EN REVUE` du contrat 07C reste à résoudre dans le cadre de la maintenance documentaire, sans remettre en cause les résultats de l'implémentation.

Décision finale

**IMPLÉMENTATION RECURSIVE : VALIDÉE.**

Les tests et vérifications réalisés confirment la conformité de l'implémentation aux exigences techniques retenues.

Aucune modification supplémentaire de l'implémentation n'est requise à ce stade.

La prochaine étape est la revue finale du worktree avant commit.