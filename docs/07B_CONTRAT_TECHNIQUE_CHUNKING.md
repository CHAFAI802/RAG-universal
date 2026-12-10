Document 07B — Contrat technique de la stratégie Fixed-Size Chunking
Métadonnée	Valeur
Projet	RAG Universal
Document de référence	docs/07_CHUNKING_ET_EMBEDDINGS.md
Contrat commun	docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md
Identifiant	07B
Version	0.1
Statut	VALIDATED
Périmètre	Stratégie Fixed-Size Chunking exclusivement
Module cible	app/modules/chunking/


État documentaire : ce document est une première proposition de contrat technique. Il s'appuie sur le contrat commun 07A et sur les modèles/interfaces actuellement présents dans le dépôt GitHub. Il ne constitue pas une autorisation d'implémentation. Les choix signalés comme points à arbitrer doivent être examinés avant toute validation.

1. Objectif et périmètre
1.1 Objectif

La stratégie Fixed-Size Chunking transforme le texte d'un document préparé et normalisé en segments successifs dont la longueur est limitée par une taille maximale configurable.

Définition contractuelle :

Fixed-Size est une stratégie de segmentation textuelle à taille maximale. Chaque chunk doit respecter la limite supérieure max_characters. Les chunks ne sont pas obligatoirement de longueur identique. Un chunk peut être plus court lorsque les règles de segmentation et de sélection des frontières le justifient. Aucun chunk ne peut dépasser max_characters.

La stratégie doit :
- produire des chunks respectant une taille maximale configurable ;
- conserver exactement le texte source normalisé ;
- préserver l'ordre documentaire ;
- maintenir une traçabilité exacte entre chaque chunk et les positions du document ;
- représenter explicitement les chevauchements lorsqu'ils sont activés ;
- produire un résultat déterministe et validable.

Fixed-Size est une stratégie de segmentation textuelle. Elle ne remplace pas la stratégie Structure-aware et ne prétend pas garantir la cohérence sémantique de chaque frontière.

1.2 Entrée officielle
L'unique entrée documentaire reste :

PreparationResult.normalized_document

Son type est DocumentRepresentation. L'appelant transmet directement cette valeur à ChunkingManager.chunk().

La stratégie ne reçoit ni le PreparationResult complet, ni un fichier, ni un chemin, ni un texte séparé. Elle ne relance pas l'extraction, le nettoyage ou la normalisation.
1.3 Stratégie concernée
Ce contrat définit exclusivement fixed_size.

Il ne définit pas :
- Structure-aware Chunking, déjà spécifié dans 07A ;
- Recursive Chunking ;
- Semantic Chunking ;
- Agentic Chunking.
Aucune stratégie future ne peut être ajoutée ou activée par interprétation de ce document.
1.4 Responsabilités
Fixed-Size est responsable de :
- valider et interpréter sa configuration ;
- mesurer le texte selon l'unité convenue ;
- déterminer des intervalles successifs ;
- appliquer la politique de chevauchement déclarée ;
- choisir des frontières de coupure selon les règles du présent contrat ;
- produire des candidats ordonnés ;
- conserver les références documentaires et les spans de contenu vérifiables ;
- émettre les diagnostics définis ;
- déclarer la politique de couverture correspondant réellement aux intervalles produits.
Le manager commun demeure responsable de l'orchestration, des empreintes, des UUID définitifs, des ordinals, de la validation finale et de la construction du ChunkSet public, conformément à 07A.
1.5 Limites
Fixed-Size ne :
- modifie jamais DocumentRepresentation ;
- ne réécrit, ne corrige, ne résume ou ne complète le texte ;
- ne génère aucun embedding ;
- n'indexe ni ne recherche de chunks ;
- n'appelle aucun LLM ou service externe ;
- n'ouvre aucune ressource documentaire ;
- ne persiste aucun résultat ;
- ne modifie pas le comportement de Structure-aware.
1.6 Invariant d'intégrité
Pour tout chunk produit :

chunk.content == document.text[chunk.start:chunk.end]

Les positions sont des intervalles [start, end) dans le texte normalisé. Le chevauchement éventuel ne modifie jamais cet invariant : deux chunks qui se chevauchent contiennent chacun la tranche exacte correspondant à leurs propres bornes.

Aucun caractère du texte traité ne peut être supprimé, réordonné, normalisé une seconde fois ou inventé.
2. Contrat d'entrée et modèle documentaire
2.1 DocumentRepresentation
Le modèle d'entrée est celui défini dans 07A et dans app/modules/preparation/document_model.py.

Champs principalement utilisés :
Champ	Utilisation dans Fixed-Size
text	Source textuelle unique et intégrale de la segmentation.
document_id	Identité logique conservée dans le résultat.
elements	Références structurelles et documentaires utiles à la traçabilité et aux frontières préférentielles.
provenance	Provenance générale recopiée dans le ChunkSet.
source_format	Format d'origine conservé.
source_length	Valeur conservée selon les règles de 07A ; jamais comparée à len(text) sans contrat d'unité explicite.
resources	Ressources déclarées conservées selon le modèle commun.


Les champs facultatifs restent facultatifs. Aucune valeur absente n'est fabriquée.
2.2 Source textuelle
DocumentRepresentation.text est la seule source du contenu des chunks.

Les contenus des DocumentElement ne remplacent jamais le texte global et ne sont pas concaténés pour fabriquer un autre texte.
2.3 Positions
start et end des éléments documentaires sont des indices de caractères dans le texte normalisé, avec borne initiale incluse et borne finale exclue.

source_start et source_end concernent la source originale. Ils ne sont jamais utilisés pour calculer les intervalles Fixed-Size.

Les règles de validation des positions, types, identifiants et relations définies dans 07A restent applicables.
2.4 Documents sans structure exploitable
Fixed-Size doit pouvoir traiter un document dont elements est vide ou dont les éléments ne possèdent pas de positions fiables, dès lors que le contrat d'entrée commun est satisfait.

L'absence de structure exploitable ne doit pas empêcher la segmentation du texte global.

Dans ce cas :
- les chunks restent positionnés dans document.text ;
- aucune référence d'élément n'est inventée ;
- les content_spans utilisent les origines appropriées prévues par le modèle commun ;
- les métadonnées absentes restent absentes.
2.5 Immutabilité
La stratégie ne modifie ni le texte, ni les éléments, ni les métadonnées du document d'entrée. Les structures temporaires de segmentation sont internes à l'invocation.
3. Modèle de taille et unité de mesure
3.1 Unité de mesure proposée
L'unité proposée est le point de code Unicode Python, conformément à 07A :

len(text)

Il ne s'agit ni d'octets UTF-8, ni de graphèmes visuels, ni de tokens d'un modèle de langage.

Cette unité doit rester identique pour la configuration, les positions et character_count.
3.2 Taille maximale

La configuration doit définir une taille maximale obligatoire et strictement positive : max_characters.

Cette valeur représente la longueur maximale autorisée pour un chunk. Elle constitue une limite contractuelle qui ne peut jamais être dépassée.

Un chunk peut être plus court :
- à la fin du document ;
- lorsqu'une frontière naturelle admissible est retenue ;
- lorsqu'une unité indivisible reconnue par une règle explicitement validée impose une segmentation plus courte ;
- lorsqu'une règle contractuelle interdit une coupure à une position donnée.

La stratégie ne doit jamais dépasser max_characters pour rejoindre une frontière préférentielle située au-delà de cette limite.

La taille maximale s'applique au contenu intégral du chunk, chevauchement compris.

3.3 Valeurs invalides
La taille cible doit être un entier strictement positif.

Sont rejetés :
- 0 ;
- les entiers négatifs ;
- les flottants, même entiers en apparence ;
- les chaînes numériques ;
- True et False ;
- None.
Le contrôle doit utiliser une validation stricte du type, conformément à la règle déjà appliquée à ChunkingConfiguration.max_characters.
3.4 Comptage
Pour chaque chunk :

character_count == len(chunk.content) == chunk.end - chunk.start

Le comptage est effectué sur le contenu exact du chunk, chevauchement compris.

Aucune conversion en tokens ou octets n'est effectuée.
4. Configuration de Fixed-Size
4.1 Principe
La stratégie utilise la configuration commune ChunkingConfiguration et les paramètres spécifiques qui seront validés pour Fixed-Size.

Le modèle actuel expose max_characters. Il ne définit pas encore de paramètre de chevauchement ni de politique de frontières. Toute extension du modèle doit être explicitement prévue par le contrat et évaluée sur les autres stratégies.
4.2 Paramètres proposés
Paramètre	Type proposé	Rôle	État
max_characters	int strictement positif	Taille maximale autorisée d'un chunk	Champ commun existant
overlap_characters	entier supérieur ou égal à zéro	Nombre de caractères répétés entre deux chunks consécutifs	Décision validée
boundary_preference	valeur énumérée (une seule valeur)	Type de frontière à privilégier lors de la coupure	Décision validée
boundary_search_window	entier supérieur ou égal à zéro	Distance maximale de recherche en arrière depuis la limite cible, en caractères	Décision validée

Règles validées pour boundary_search_window :

- La fenêtre de recherche est configurable et exprimée en caractères.
- Sa valeur doit être un entier supérieur ou égal à zéro.
- La recherche d'une frontière naturelle s'effectue exclusivement en arrière depuis la limite cible.
- La valeur 0 désactive la recherche de frontière naturelle : la coupure s'effectue exactement à la limite cible.
- Une valeur strictement positive définit la distance maximale de recherche en arrière depuis cette limite.
- La recherche ne peut jamais remonter avant le début du chunk en cours.
- Une frontière candidate qui produirait un chunk de longueur inférieure à overlap_characters lorsque celui-ci est positif est inadmissible.
- La recherche reste soumise à la limite absolue max_characters.
- Si aucune frontière admissible n'est trouvée dans la fenêtre, la coupure exacte à la limite cible constitue le mécanisme de repli défini en section 5.3.

Règles validées pour overlap_characters :

- Le chevauchement est configurable.
- La valeur 0 désactive le chevauchement.
- Toute valeur strictement positive active le chevauchement et détermine le nombre de caractères répétés entre deux chunks consécutifs.
- La contrainte suivante est obligatoire : 0 <= overlap_characters < max_characters.
- Toute configuration ne respectant pas cette contrainte doit être rejetée avant le démarrage de la segmentation.
- Le chevauchement concerne uniquement les chunks consécutifs.
- Les caractères communs aux chunks doivent être représentés explicitement dans leurs intervalles documentaires.
- Le chevauchement ne doit jamais conduire à produire un chunk dépassant max_characters.
- Le calcul précis des intervalles et la mécanique de progression restent à définir dans la spécification algorithmique.

Aucune valeur par défaut pour overlap_characters n'est définie par cette décision.

Aucun paramètre supplémentaire ne doit être ajouté au modèle commun sans justification de compatibilité avec Structure-aware.
4.3 Configuration absente ou invalide
Une configuration obligatoire absente, d'un type incorrect ou contenant une valeur invalide provoque une erreur explicite avant toute segmentation.

Aucune valeur par défaut cachée ne doit être introduite.
4.4 Versionnement
La configuration effective doit être conservée dans le ChunkSet selon le modèle commun. Toute évolution qui modifie les frontières ou le chevauchement doit être distinguable par la version de stratégie et/ou le schéma de configuration.
5. Détermination des frontières de coupure
5.1 Principe général

La stratégie parcourt le contenu textuel selon l'ordre logique des caractères dans document.text et détermine des intervalles successifs dans cet ordre, indépendamment de la direction d'écriture ou de lecture de la langue.

max_characters constitue une limite supérieure absolue pour chaque intervalle produit.

Les frontières naturelles peuvent être privilégiées afin d'améliorer la cohérence et la lisibilité des chunks. Leur sélection peut conduire à produire un chunk plus court que la taille maximale.

Une frontière naturelle peut donc raccourcir un chunk, mais ne peut jamais autoriser un dépassement de max_characters.

Si aucune frontière admissible n'est trouvée dans les conditions définies par la politique de recherche, la stratégie applique une coupure conforme à la limite maximale.

Aucune règle de préférence documentaire, linguistique ou structurelle ne peut prévaloir sur cette limite.

5.2 Types de frontières proposés
Le paramètre boundary_preference désigne un seul type de frontière à privilégier lors de la segmentation.

Les types de frontières proposés sont :
1. fin de paragraphe ou séparation par ligne vide ;
2. fin de phrase ;
3. ponctuation forte ;
4. espace blanc.

La configuration sélectionne un seul de ces types. Aucun classement ou ordre de priorité entre plusieurs types n'est défini par boundary_preference.

La coupure exacte à la limite autorisée reste le mécanisme de repli défini en section 5.3 ; elle ne constitue pas un type de frontière naturelle.

La reconnaissance des fins de phrase multilingues reste à préciser. Aucune dépendance NLP ou linguistique externe n'est présumée.
5.3 Absence de frontière naturelle
Lorsque boundary_search_window est strictement positif, la stratégie recherche une frontière naturelle exclusivement en arrière depuis la limite cible, dans les limites de la fenêtre configurée.

Si aucune frontière admissible n'est trouvée dans cette fenêtre, la stratégie coupe exactement à la limite cible autorisée.

Lorsque boundary_search_window vaut 0, aucune recherche de frontière naturelle n'est effectuée et la coupure exacte à la limite cible est appliquée directement.

La recherche ne dépasse jamais max_characters et ne remonte pas avant le début du chunk en cours.
5.4 Coupure dans un mot
La coupure dans un mot est autorisée uniquement comme mécanisme de dernier recours, lorsqu'aucune frontière naturelle admissible n'est disponible selon `boundary_preference` et `boundary_search_window`, et que la coupure est nécessaire pour respecter `max_characters`.

Elle ne constitue jamais un mode de segmentation privilégié.

Aucun caractère n'est supprimé, déplacé ou modifié. Le mot est simplement réparti entre deux intervalles documentaires consécutifs, dans le respect de l'ordre logique des caractères et des règles de chevauchement définies par le contrat.
5.5 Espaces et séparateurs
Tous les caractères présents dans `document.text`, notamment les espaces, tabulations, retours à la ligne et autres séparateurs, doivent être préservés intégralement dans les chunks.
En dehors des répétitions explicitement définies par `overlap_characters`, chaque caractère doit être représenté exactement une fois dans la couverture documentaire globale.
La stratégie ne doit supprimer, déplacer, normaliser ou modifier aucun séparateur pour améliorer artificiellement la taille ou la présentation des chunks.

Aucun nettoyage des espaces en bordure des chunks (`strip`, `lstrip`, `rstrip` ou opération équivalente) n'est autorisé.

La répartition des caractères aux frontières des chunks découle exclusivement des intervalles documentaires `[start, end)`. Elle doit être déterministe et respecter les règles de chevauchement définies par le contrat.
5.6 Frontières documentaires
Lorsqu'une frontière structurelle fiable est disponible dans `DocumentRepresentation` à proximité de la limite cible, la stratégie peut la privilégier afin de préserver autant que possible la cohérence documentaire.

Cette préférence reste soumise aux paramètres de segmentation et ne peut jamais entraîner un dépassement de `max_characters`.

Une frontière documentaire ne peut jamais autoriser :
- un trou dans la couverture ;
- une duplication non déclarée ;
- un réordonnancement ;
- un dépassement de la taille maximale ;
- une recherche approximative de positions absentes.

Les relations structurelles et les références documentaires sont conservées selon les modèles communs, sans reconstruire artificiellement les positions.
6. Politique de chevauchement (overlap)
6.1 Principe
Le chevauchement est une répétition volontaire d'une portion contiguë du texte entre deux chunks consécutifs.

Il doit être explicite, configurable et vérifiable. Il ne peut résulter d'une erreur de calcul des positions.
Le chevauchement est mesuré dans le même espace de positions que celui utilisé pour les intervalles des chunks, à savoir les caractères du contenu textuel du document normalisé transmis à la stratégie.
6.2 Règles validées
Les règles contractuelles du chevauchement sont les suivantes :

- overlap_characters = 0 désactive le chevauchement.
- Toute valeur strictement positive active le chevauchement et définit le nombre de caractères répétés entre deux chunks consécutifs.
- La valeur doit respecter la contrainte : 0 <= overlap_characters < max_characters.
- Le chevauchement est appliqué entre chunks consécutifs uniquement.
- Aucun chevauchement n'est appliqué avant le premier chunk ni après le dernier.
- L'activation et la quantité du chevauchement sont déterminées par la configuration effective.
- Aucune valeur par défaut n'est implicitement définie par le présent contrat.

Le mécanisme algorithmique précis de calcul et de représentation des intervalles reste à spécifier avant implémentation.
Il convient de distinguer le chevauchement déclaré dans la configuration du chevauchement effectivement matérialisé entre les chunks.

Le chevauchement effectif n'existe qu'entre deux chunks consécutifs. Si le document ne produit qu'un seul chunk, aucun chevauchement effectif n'est matérialisé, même lorsque overlap_characters est strictement positif.

La politique de couverture reste néanmoins déterminée par la configuration effective.
6.3 Calcul des intervalles
Pour un document de longueur N, la stratégie produit une suite d'intervalles [start_i, end_i) ordonnés.

Pour deux chunks consécutifs, le chevauchement effectif est défini par :

actual_overlap = end_i - start_(i+1)

Lorsque le chevauchement est activé :

end_i - start_(i+1) == overlap_characters

Lorsque le chevauchement est désactivé :

start_(i+1) == end_i

La progression entre deux chunks doit toujours être strictement positive :

start_(i+1) > start_i

Le pas de progression est défini par :

step = max_characters - overlap_characters

Ainsi, pour chaque chunk suivant, son point de départ est déterminé à partir du point de départ précédent et du pas de progression :

start_(i+1) = start_i + step

Les intervalles doivent également respecter les invariants suivants :
- 0 <= start_i < end_i <= N ;
- les intervalles sont ordonnés ;
- aucun trou de couverture n'est autorisé ;
- aucun chevauchement ne dépasse la valeur configurée ;
- chaque intersection entre deux chunks consécutifs correspond exactement à la politique déclarée.
6.4 Taille et overlap
La longueur de chaque chunk inclut les caractères répétés :

chunk.character_count == chunk.end - chunk.start

Le chevauchement ne doit pas être ajouté après le calcul de taille au point de faire dépasser max_characters.
La limite max_characters constitue une limite absolue pour chaque chunk, que le chevauchement soit activé ou non.

Le chevauchement est pris en compte dès la détermination des intervalles. Il ne peut pas être ajouté après la construction d'un chunk ni provoquer un dépassement de la taille maximale autorisée.

6.5 Politique de couverture
Sans chevauchement, le ChunkSet utilise CoveragePolicy.DISJOINT.

Avec chevauchement explicitement configuré, le ChunkSet utilise CoveragePolicy.DECLARED_OVERLAP.

La couverture globale doit rester complète : l'union des intervalles doit couvrir exactement le texte attendu, sans trou. Les intersections ne sont admises que selon la règle d'overlap déclarée.

La validation doit distinguer :
- les répétitions intentionnelles entre chunks ;
- les duplications accidentelles ;
- les trous de couverture ;
- les chevauchements supérieurs à la valeur autorisée.
La politique de couverture est déterminée par la configuration effective, indépendamment du nombre de chunks effectivement produits.

La validation doit vérifier séparément :
- la couverture intégrale du document ;
- l'ordre et la continuité des intervalles ;
- la progression entre les chunks ;
- la conformité de chaque intersection entre deux chunks consécutifs ;
- l'absence de chevauchement non déclaré ;
- l'absence de duplication accidentelle.
Une couverture globale complète ne suffit pas, à elle seule, à démontrer la conformité du chevauchement.
6.6 Dernier chunk
Le traitement du dernier chunk suit strictement la même règle de progression que les chunks précédents.

Le dernier chunk peut être inférieur à la taille cible max_characters, lorsque le contenu restant du document ne permet pas de produire un chunk de taille maximale.

Aucun chevauchement artificiel supplémentaire n'est ajouté après la fin du document.

Aucune fusion avec le chunk précédent ni aucun rééquilibrage automatique des tailles ne sont autorisés.

La génération du dernier chunk doit respecter simultanément :
- la limite maximale max_characters ;
- la progression définie par le pas step ;
- la politique de chevauchement déclarée ;
- la couverture intégrale du contenu jusqu'à la fin du document.
7. Contrat de segmentation interne

7.1 Interface de stratégie

La stratégie respecte le protocole commun `ChunkingStrategy` :

- `name` retourne `fixed_size` ;
- `version` identifie la version de l'algorithme ;
- `segment(document, configuration)` reçoit une `DocumentRepresentation` et la configuration ;
- le résultat est un `StrategySegmentationResult`.

La stratégie produit des candidats ordonnés et des diagnostics. Elle ne produit jamais directement un `ChunkSet` public.

La stratégie ne crée ni UUID définitifs ni ordinals. Ces identifiants sont attribués exclusivement par le manager lors de la construction des objets publics.

7.2 Candidats

Chaque candidat doit être strictement compatible avec `ChunkCandidate` défini dans le modèle commun.

Il conserve les champs suivants :

- `start` et `end` ;
- `content`, tranche exacte du document ;
- `character_count` ;
- `unit_ids` ;
- `content_spans` ;
- `represented_elements` ;
- `context_elements`.

Le champ `content` doit correspondre exactement à la tranche du document normalisé délimitée par les positions du candidat :

`content == document.text[start:end]`

Le champ `character_count` doit correspondre à la longueur effective de `content`.

Les `unit_ids` peuvent être vides lorsqu'aucune unité interne n'est nécessaire. Leur utilisation ne doit pas introduire de dépendance obligatoire à une segmentation structurelle dans la stratégie Fixed-Size.

Les UUID définitifs et les ordinals restent attribués exclusivement par le manager.

7.3 Références représentées

Un `DocumentElement` est référencé comme représenté lorsque son contenu localisé contribue effectivement à l'intervalle du chunk, conformément aux règles de traçabilité du modèle commun.

Une référence ne doit pas être ajoutée sur la seule base d'une proximité textuelle ou d'une égalité de contenu non localisée.

Si un élément chevauche plusieurs chunks, il peut être référencé dans plusieurs chunks lorsque les positions fiables démontrent cette relation.

Une référence peut correspondre à une représentation complète ou partielle d'un élément. Cette distinction est déterminée à partir des positions source fiables et des `content_spans`, conformément au modèle commun de références.

Les portions effectivement représentées sont localisées par les `content_spans`. Les références dans `represented_elements` conservent l'identification et les métadonnées de l'élément documentaire d'origine.

7.4 Références contextuelles

Les références contextuelles restent distinctes des références représentées.

Fixed-Size ne doit pas recopier du texte de contexte dans `chunk.content` en dehors de l'intervalle source.

Les rôles et le texte contextuel suivent les règles de 07A et les champs de `ChunkElementReference`.

Le texte contextuel, lorsqu'il est présent, reste une métadonnée. Il n'est pas inclus dans `chunk.content` ni dans `character_count`.

7.5 content_spans

Les `content_spans` doivent couvrir exactement `[chunk.start, chunk.end)` sans trou ni chevauchement interne.

Les origines autorisées sont exclusivement celles définies par le modèle commun 07A :

- `document_element` ;
- `residual`.

Chaque span `document_element` référence un `element_id` valide présent dans `represented_elements`.

Les spans `residual` ne portent pas d'identifiant d'élément.

Les spans doivent respecter les invariants suivants :

- ils sont ordonnés selon leurs positions ;
- aucun span vide n'est autorisé ;
- leur couverture est continue et exacte ;
- le premier span commence à `chunk.start` ;
- chaque span suivant commence exactement à la fin du précédent ;
- le dernier span se termine à `chunk.end` ;
- leur concaténation reconstruit exactement le contenu du candidat ;
- leurs positions utilisent le même espace de coordonnées que celles du candidat.

Chaque span doit être cohérent avec son origine et ses références conformément au modèle commun.

Le chevauchement entre deux chunks ne change pas la validité interne des spans de chaque chunk. Chaque chunk doit posséder sa propre séquence de spans couvrant intégralement son intervalle.

Les plages textuelles attribuées aux éléments documentaires ne doivent pas être comptabilisées plusieurs fois. Lorsqu'un contenu appartient à une hiérarchie conteneur/descendant, son attribution respecte les règles de précision et de non-duplication définies dans le modèle commun.
8. Ordre, couverture et intégrité

8.1 Ordre

Les chunks sont ordonnés de gauche à droite selon leurs positions dans `document.text`.

Le tuple final des chunks conserve strictement cet ordre.

Les ordinals sont attribués exclusivement par le manager, de manière consécutive à partir de zéro :

`chunk.ordinal == index`

L'ordre des chunks doit être cohérent avec leurs positions :

`chunk[i].start < chunk[i + 1].start`

Aucun tri ou réordonnancement ultérieur ne doit modifier cette séquence.

La stratégie produit des candidats déjà ordonnés. Le manager préserve cet ordre lors de la construction des objets publics.

8.2 Couverture sans overlap

Lorsque `overlap_characters == 0`, les intervalles doivent former une partition complète du texte normalisé.

La zone de couverture correspond exactement à :

`[0, len(document.text))`

Les règles suivantes sont obligatoires :

- le premier chunk commence à la position `0` ;
- chaque chunk suivant commence exactement à la fin du précédent ;
- le dernier chunk se termine à `len(document.text)` ;
- aucun trou n'est autorisé entre deux chunks ;
- aucune portion du texte ne peut être perdue ;
- aucune portion du texte ne peut être dupliquée entre les chunks.

La condition de continuité est :

`chunk[i + 1].start == chunk[i].end`

Un texte vide ou composé uniquement de caractères blancs est rejeté en entrée, conformément au contrat commun 07A. Il ne produit aucun chunk et ne doit pas être traité comme un résultat vide valide.

Les espaces et séparateurs présents dans un texte contenant du contenu non blanc restent conservés dans les intervalles et les contenus des chunks.

8.3 Couverture avec overlap

Lorsque `overlap_characters > 0`, les intervalles doivent couvrir intégralement le texte normalisé, sans trou.

Pour deux chunks consécutifs, l'intersection doit correspondre exactement à la valeur déclarée :

`chunk[i].end - chunk[i + 1].start == overlap_characters`

Cette règle s'applique à chaque paire de chunks consécutifs dès lors qu'au moins deux chunks sont produits.

Les règles suivantes sont obligatoires :

- le premier chunk commence à la position `0` ;
- le dernier chunk se termine à `len(document.text)` ;
- aucun trou n'est autorisé entre les intervalles ;
- chaque intersection entre deux chunks consécutifs correspond exactement à l'overlap configuré ;
- aucun chevauchement supplémentaire ne peut être introduit par une correction ou un réajustement des positions.

Des intersections entre chunks non consécutifs peuvent apparaître lorsque la valeur de l'overlap et la taille maximale produisent mathématiquement cette situation.

Ces intersections sont autorisées uniquement lorsqu'elles résultent directement de la règle de segmentation définie à la section 6. Elles ne doivent jamais provenir d'une modification arbitraire des intervalles.

Chaque caractère répété doit pouvoir être identifié à partir des positions des chunks qui le contiennent.

Lorsqu'un seul chunk est produit, aucun chevauchement effectif n'est matérialisé, même si la configuration déclare un overlap positif.

La configuration déclarée et le chevauchement effectivement observé restent deux informations distinctes.

8.4 Intégrité du contenu

Pour chaque chunk produit, les invariants suivants doivent être respectés.

**Positions :**

- `start` et `end` sont des entiers stricts ;
- les valeurs booléennes ne sont pas acceptées comme positions ;
- `0 <= start < end <= len(document.text)` ;
- les positions utilisent le même espace de coordonnées que le texte normalisé.

**Contenu :**

Le contenu doit correspondre exactement à la tranche du document délimitée par les positions du chunk :

`chunk.content == document.text[chunk.start:chunk.end]`

Le nombre de caractères doit être exact :

`chunk.character_count == len(chunk.content)`

**Spans :**

Les `content_spans` doivent partitionner exactement l'intervalle du chunk, sans trou, chevauchement interne ni portion non attribuée.

Ils doivent respecter les règles de la section 7.5 et du modèle commun 07A.

Leur concaténation doit permettre de reconstruire exactement le contenu du chunk à partir des portions correspondantes du document normalisé.

**Références documentaires :**

Les références représentées et contextuelles doivent être valides et cohérentes avec les éléments de la `DocumentRepresentation`.

Aucune référence ne peut être ajoutée sur la base d'une simple proximité textuelle ou d'une correspondance non localisée.

Aucune correction automatique des positions, du contenu, des spans ou des références n'est autorisée.

Toute incohérence détectée doit être signalée et traitée conformément aux règles de validation et de gestion des erreurs.

8.5 Empreintes et configuration

Le manager applique exclusivement les mécanismes d'empreinte définis dans le contrat commun 07A.

Les deux empreintes suivantes sont conservées :

- `input_sha256` : empreinte SHA-256 du texte normalisé ;
- `input_representation_sha256` : empreinte SHA-256 de la représentation documentaire complète, selon la sérialisation canonique définie dans 07A.

Fixed-Size ne redéfinit ni le calcul de ces empreintes, ni leur format, ni leur version.

La configuration effective utilisée pour la segmentation est conservée dans `ChunkSet.configuration`.

Elle doit notamment préserver les paramètres propres à Fixed-Size :

- `max_characters` ;
- `overlap_characters` ;
- les paramètres relatifs aux frontières de coupure ;
- les autres paramètres de segmentation effectivement définis dans le contrat.

La configuration conservée doit correspondre exactement à celle utilisée pendant la segmentation.

Elle permet de distinguer les résultats produits selon des configurations différentes et contribue à leur reproductibilité.

Fixed-Size ne crée pas de mécanisme d'empreinte supplémentaire pour la configuration, sauf définition explicite dans le contrat commun.
9. Diagnostics et gestion des erreurs

9.1 Principes

La stratégie Fixed-Size respecte intégralement les conventions de diagnostic et de gestion des erreurs définies dans le contrat commun 07A.

Les erreurs d'entrée ou de configuration bloquantes sont rejetées avant la segmentation.

Une configuration Fixed-Size invalide provoque une `InvalidChunkingConfigurationError`. Aucun code d'erreur spécifique supplémentaire ne doit être créé lorsque l'exception commune couvre déjà le cas.

Les diagnostics non bloquants produits pendant la segmentation sont retournés dans :

`StrategySegmentationResult.diagnostics`

Le manager les conserve et les transmet selon le mécanisme commun.

Tout diagnostic de sévérité `error` est bloquant. Il empêche la transmission d'un résultat invalide à la phase suivante et conduit au déclenchement de l'exception appropriée.

Aucun `ChunkSet` partiel ou invalide n'est retourné.

Les diagnostics doivent être déterministes, immuables et ne jamais contenir le document intégral.

9.2 Diagnostics propres à Fixed-Size

Les diagnostics spécifiques à la stratégie sont limités aux situations qui ne sont pas déjà couvertes par les codes communs de 07A.

| Code | Sévérité | Phase | Signification |
|---|---|---|---|
| `FIXED_SIZE_BOUNDARY_FALLBACK` | `info` | `boundary_detection` | Coupure à la limite exacte faute de frontière préférentielle admissible dans la fenêtre autorisée. |
| `FIXED_SIZE_WORD_SPLIT` | `info` | `boundary_detection` | Coupure effectuée à l'intérieur d'un mot lorsque cela est nécessaire et autorisé par les règles de segmentation. |
| `FIXED_SIZE_OVERLAP_INVALID` | `error` | `chunk_validation` | Intersection entre deux chunks consécutifs différente de la valeur d'overlap déclarée. |
| `FIXED_SIZE_CHUNK_TOO_LARGE` | `error` | `chunk_validation` | Longueur d'un chunk supérieure à `max_characters`. |

Les sévérités et phases utilisent exclusivement les valeurs définies dans les enums communs :

- `DiagnosticSeverity` : `info`, `warning`, `error` ;
- `ChunkingPhase` : `input_validation`, `configuration_validation`, `hierarchy_reconstruction`, `structural_unit_construction`, `boundary_detection`, `chunk_assembly`, `chunk_validation`.

Les champs des diagnostics restent strictement ceux de `ChunkingDiagnostic` défini dans 07A :

- `code` ;
- `severity` ;
- `phase` ;
- `message` ;
- `element_ids` ;
- `chunk_ids` ;
- `start` ;
- `end` ;
- `details`.

Les informations spécifiques à Fixed-Size sont portées par `details`, sous forme de paires clé-valeur utilisant exclusivement les types primitifs autorisés par le modèle commun.

Pour les diagnostics de chevauchement invalide, les détails doivent permettre d'identifier au minimum la valeur attendue et la valeur effectivement mesurée.

Pour un chunk trop grand, les détails doivent permettre d'identifier `max_characters` et la longueur effectivement constatée.

Les diagnostics de frontière doivent permettre de localiser la décision de coupure et d'en connaître la raison, sans exposer inutilement le contenu documentaire.

9.3 Réutilisation des diagnostics communs

Fixed-Size ne redéfinit pas les diagnostics déjà disponibles dans 07A.

Les situations suivantes utilisent les codes communs correspondants :

- couverture incomplète : `TEXT_COVERAGE_GAP` ;
- candidat vide : `EMPTY_CHUNK` ;
- bornes invalides : `INVALID_CHUNK_BOUNDARIES` ;
- contenu différent de la tranche documentaire : `CHUNK_CONTENT_MISMATCH` ;
- référence documentaire invalide : `CHUNK_REFERENCE_INVALID` ;
- violation de l'ordre documentaire : `DOCUMENT_ORDER_VIOLATION`.

Les autres anomalies communes sont traitées conformément aux codes, phases et exceptions définis dans 07A.

Aucun code spécifique Fixed-Size ne doit dupliquer ou modifier la signification d'un diagnostic commun.

Le diagnostic `FIXED_SIZE_OVERLAP_INVALID` reste spécifique au contrôle de conformité entre l'intersection réellement calculée et la valeur d'overlap déclarée. Il ne remplace pas le contrôle commun `CHUNK_OVERLAP`, dont le contrat 07A définit l'utilisation en politique `disjoint`.

L'application d'un overlap conforme à la configuration ne génère pas, à elle seule, un diagnostic : cette information est déjà conservée dans la configuration effective et dans la politique de couverture.

9.4 Échecs inattendus

Une erreur inattendue pendant l'exécution est encapsulée par le mécanisme commun du manager dans `ChunkingExecutionError`.

L'exception encapsulée conserve sa cause d'origine conformément au contrat commun.

Elle ne doit jamais être transformée silencieusement en avertissement ou en diagnostic informatif.

Le message d'erreur ne doit pas exposer le contenu intégral du document, ni des données sensibles ou des informations confidentielles.

Les informations techniques nécessaires au diagnostic privilégient les codes, les phases, les positions, les identifiants et les mesures.

9.5 Absence de réparation silencieuse

La stratégie Fixed-Size ne corrige jamais automatiquement une entrée invalide ou une segmentation incohérente.

En particulier, elle ne doit pas :

- décaler arbitrairement une borne pour faire réussir la validation ;
- supprimer ou déplacer des caractères ;
- tronquer un chunk dépassant la limite ;
- modifier artificiellement la valeur de l'overlap ;
- supprimer un chunk vide sans signaler l'anomalie ;
- combler un trou de couverture par une portion fabriquée ;
- modifier les références documentaires pour masquer une incohérence.

Toute anomalie bloquante doit être signalée par le mécanisme commun approprié.

La validation porte sur le résultat effectivement produit. Elle ne doit jamais transformer silencieusement un candidat invalide en candidat valide.
10. Architecture et orchestration

10.1 Position dans le moteur

Fixed-Size est une implémentation du protocole commun `ChunkingStrategy` défini dans 07A.

Elle respecte strictement son interface :

`segment(document: DocumentRepresentation, configuration: ChunkingConfiguration) -> StrategySegmentationResult`

Aucune modification de cette signature n'est autorisée pour intégrer Fixed-Size.

La stratégie s'intègre dans l'orchestration du `ChunkingManager` sans contourner les composants communs :

- `InputValidator` ;
- la stratégie explicitement sélectionnée ;
- `FingerprintBuilder` ;
- la finalisation des UUID et ordinals par `ChunkingManager` ;
- la construction du `ChunkSetCandidate` ;
- `ChunkSetValidator` ;
- le mécanisme commun de diagnostics et de gestion des erreurs.

Le parcours respecte l'ordre général défini dans 07A :

1. validation de l'entrée documentaire et de la configuration effective ;
2. résolution de la stratégie explicitement sélectionnée ;
3. exécution de la stratégie et production des candidats ;
4. conservation des diagnostics produits ;
5. calcul des empreintes documentaires par `FingerprintBuilder` ;
6. attribution des UUID et ordinals par le manager ;
7. détermination de la politique de couverture effective ;
8. construction du `ChunkSetCandidate` ;
9. validation finale par `ChunkSetValidator` ;
10. construction du `ChunkSet` public uniquement si le rapport est valide.

Aucune étape commune ne peut être contournée ou remplacée par une opération propre à Fixed-Size.

10.2 Responsabilités de la stratégie

Fixed-Size est responsable exclusivement de la segmentation du document et de la production des candidats associés.

Elle doit :

- interpréter les paramètres Fixed-Size de la configuration validée ;
- déterminer les intervalles de segmentation ;
- appliquer les règles de frontières et de chevauchement ;
- produire des `ChunkCandidate` ordonnés ;
- préserver les positions, contenus, spans et références documentaires ;
- produire les diagnostics propres à sa segmentation.

La stratégie ne :

- génère pas les UUID définitifs ;
- n'attribue pas les ordinals définitifs ;
- ne crée pas le `ChunkSet` public ;
- ne construit pas le `ChunkSetCandidate` final ;
- ne calcule pas les empreintes documentaires ;
- ne détermine pas seule les invariants transversaux du `ChunkSet` ;
- ne remplace pas `ChunkSetValidator` ;
- ne persiste aucun objet.

Elle retourne exclusivement un `StrategySegmentationResult` contenant ses candidats et ses diagnostics, conformément au modèle commun.

10.3 Politique de couverture transmise au manager

Le manager est responsable de déterminer et de renseigner la politique de couverture effective dans le `ChunkSetCandidate`.

Cette détermination repose sur la stratégie explicitement sélectionnée et sur sa configuration effective. Elle ne doit pas être déduite du nombre de chunks produits ni d'une observation approximative de leurs intervalles.

La correspondance contractuelle est la suivante :

| Stratégie | Condition de configuration | Politique de couverture |
|---|---|---|
| `structure_aware` | Toutes configurations compatibles | `CoveragePolicy.DISJOINT` |
| `fixed_size` | `overlap_characters == 0` | `CoveragePolicy.DISJOINT` |
| `fixed_size` | `overlap_characters > 0` | `CoveragePolicy.DECLARED_OVERLAP` |

Cette règle est indépendante du nombre de candidats produits.

En particulier, un document produisant un seul chunk avec une configuration Fixed-Size déclarant un overlap positif conserve `CoveragePolicy.DECLARED_OVERLAP`, même si aucun chevauchement effectif n'est matérialisé.

Le manager applique cette correspondance de manière déterministe à partir de la stratégie sélectionnée et de la configuration validée.

La politique obtenue est inscrite dans `ChunkSetCandidate.coverage_policy`, puis conservée dans le `ChunkSet` final.

La transmission de cette information ne doit pas nécessiter :

- l'ajout d'un champ `coverage_policy` à `StrategySegmentationResult` ;
- une modification du protocole commun `ChunkingStrategy` ;
- une déduction à partir du nombre de chunks ;
- une déduction approximative à partir des intervalles produits.

La règle de correspondance doit être explicitement définie dans le contrat commun et appliquée par le manager.

10.4 Validation finale

`ChunkSetValidator` reste l'unique responsable de la validation transversale du `ChunkSetCandidate`.

Il doit vérifier les invariants communs définis dans 07A ainsi que les règles spécifiques à la politique de couverture déclarée.

Les contrôles communs restent obligatoires, notamment :

- validité des identifiants et de leur appartenance ;
- continuité des ordinals ;
- validité des bornes ;
- correspondance exacte entre contenus et tranches documentaires ;
- partition interne des `content_spans` ;
- validité des références représentées et contextuelles ;
- cohérence des empreintes ;
- cohérence de la configuration ;
- cohérence des diagnostics ;
- couverture intégrale du texte.

Les contrôles de couverture doivent être adaptés à la politique déclarée.

**En politique `DISJOINT` :**

Le validateur applique les contrôles existants :

- intervalles disjoints ;
- couverture complète ;
- absence de duplication textuelle.

Le comportement validé pour Structure-aware doit rester inchangé.

**En politique `DECLARED_OVERLAP` :**

Le validateur doit vérifier :

- la couverture intégrale du texte sans aucun trou ;
- la conformité exacte de chaque intersection entre chunks consécutifs à `overlap_characters` ;
- l'absence de chevauchement non déclaré ;
- la cohérence des intersections entre chunks non consécutifs avec les règles mathématiques définies à la section 6 ;
- le respect de `max_characters` pour chaque chunk ;
- l'intégrité des contenus, positions, spans et références.

Les contrôles propres à `DISJOINT`, notamment l'exigence d'absence totale de chevauchement, ne doivent pas être appliqués comme des contraintes à `DECLARED_OVERLAP`.

Le contrat commun 07A devra donc préciser l'applicabilité des contrôles selon la politique de couverture et intégrer les contrôles spécifiques nécessaires, notamment :

- `declared_overlap_exact` ;
- `no_undeclared_overlap`.

Le contrôle `full_text_coverage` reste applicable aux deux politiques.

Cette extension du validateur doit préserver les contrôles et les comportements existants de `DISJOINT`. Elle ne doit ni les affaiblir ni modifier leur signification.

Un rapport invalide provoque une `ChunkSetValidationError`. Aucun `ChunkSet` partiel ou invalide ne peut être retourné.

10.5 Sélection de stratégie

La sélection de `fixed_size` doit être explicite et effectuée par le mécanisme de sélection du `ChunkingManager` défini dans le contrat commun.

Le manager ne doit jamais sélectionner Fixed-Size par déduction de la configuration, par présence d'un paramètre ou par repli automatique.

Une stratégie inconnue, non enregistrée ou indisponible déclenche une erreur explicite conformément au mécanisme commun.

Aucun fallback silencieux vers `structure_aware` ou vers une autre stratégie n'est autorisé.

Le contrat commun 07A expose actuellement une interface publique `ChunkingManager.chunk(document, configuration=...)` qui ne définit pas de mécanisme de sélection de stratégie.

Il devra donc être révisé pour définir explicitement cette sélection et permettre l'intégration de Fixed-Size, sans modifier le protocole `ChunkingStrategy.segment()`.

Tant que ce mécanisme n'est pas défini et validé dans 07A, l'intégration publique de Fixed-Size reste un point bloquant.

La stratégie Structure-aware doit conserver son comportement actuel et continuer à utiliser exclusivement `CoveragePolicy.DISJOINT`.
11. Modèles communs et compatibilité

11.1 Modèles réutilisés

L'intégration de Fixed-Size réutilise les modèles communs définis dans 07A.

Les modèles sont répartis selon leurs responsabilités.

**Entrée et segmentation :**

- `DocumentRepresentation` ;
- `ChunkingConfiguration` ;
- `ChunkCandidate` ;
- `ChunkContentSpan` ;
- `ChunkElementReference` ;
- `StrategySegmentationResult` ;
- `ChunkingDiagnostic`.

La stratégie Fixed-Size reçoit une `DocumentRepresentation` et une `ChunkingConfiguration`. Elle produit exclusivement un `StrategySegmentationResult` contenant des candidats ordonnés et des diagnostics.

**Orchestration et résultat public :**

- `Chunk` ;
- `ChunkSetCandidate` ;
- `ChunkSet` ;
- `CoveragePolicy`.

Ces modèles relèvent de la construction et de la finalisation effectuées par le manager. La stratégie Fixed-Size ne construit pas directement ces objets.

**Validation :**

- `ChunkSetValidationReport`.

Ce modèle est produit par le validateur commun après vérification du `ChunkSetCandidate`.

Aucun modèle commun ne doit être dupliqué ou remplacé par un modèle spécifique à Fixed-Size lorsque le modèle existant couvre déjà le besoin.

11.2 Extensions nécessaires

Les extensions nécessaires à Fixed-Size doivent rester limitées aux paramètres de configuration et aux mécanismes d'intégration indispensables à son fonctionnement.

Elles concernent les éléments suivants.

**Configuration :**

Les paramètres propres à Fixed-Size sont intégrés au modèle commun `ChunkingConfiguration`, sans créer une configuration indépendante transmise directement à la stratégie.

Ils comprennent notamment :

- `max_characters`, champ commun existant ;
- `overlap_characters`, pour définir le chevauchement ;
- les paramètres de frontières préférentielles retenus dans le contrat, notamment la préférence de frontière et la fenêtre de recherche, si ces paramètres sont validés.

La validation et l'interprétation des paramètres spécifiques sont conditionnées à la stratégie sélectionnée.

L'ajout de ces paramètres ne doit pas modifier implicitement le comportement de Structure-aware.

**Politique de couverture :**

La politique de couverture est déterminée par le manager à partir de la stratégie sélectionnée et de sa configuration effective, conformément à la section 10.

La transmission de `coverage_policy` depuis la stratégie n'est pas autorisée.

Aucun champ supplémentaire ne doit être ajouté à `StrategySegmentationResult`, dont la structure commune reste limitée à `candidates` et `diagnostics`.

Le manager renseigne `ChunkSetCandidate.coverage_policy` en réutilisant exclusivement les valeurs existantes de `CoveragePolicy` :

- `DISJOINT` ;
- `DECLARED_OVERLAP`.

Aucune nouvelle valeur d'enum n'est créée pour Fixed-Size.

**Validation de la couverture :**

Le validateur commun doit prendre en charge les deux politiques de couverture.

L'extension nécessaire concerne notamment :

- la vérification exacte des intersections entre chunks consécutifs ;
- la conformité avec `overlap_characters` ;
- la détection des chevauchements non déclarés ;
- la vérification de la couverture complète sans trou ;
- le maintien de la limite `max_characters` ;
- la cohérence entre configuration, stratégie et politique de couverture.

Ces contrôles doivent être intégrés sans affaiblir les validations existantes de `DISJOINT`.

**Sélection de stratégie :**

Le mécanisme de sélection explicite de Fixed-Size relève du `ChunkingManager`.

Le contrat commun 07A doit définir l'extension nécessaire de son interface publique, tout en conservant le protocole commun `ChunkingStrategy.segment()` sans modification.

Cette extension ne doit pas créer de dépendance entre la stratégie Fixed-Size et les mécanismes internes de Structure-aware.

**Modèle documentaire :**

Aucune modification de `DocumentRepresentation` ou de `DocumentElement` n'est autorisée.

Les informations structurelles, les positions, les références et la provenance restent régies exclusivement par les modèles de Preparation et le contrat commun 07A.

Toute incompatibilité réelle doit être documentée et soumise à une décision séparée. Elle ne peut pas être corrigée par une extension improvisée des modèles documentaires.

11.3 Compatibilité avec Structure-aware

Toute évolution des modèles communs, de la configuration, du manager ou du validateur doit préserver intégralement le comportement validé de Structure-aware.

Les règles suivantes sont obligatoires :

- `structure_aware` conserve exclusivement `CoveragePolicy.DISJOINT` ;
- ses règles de taille et de segmentation définies dans 07A restent inchangées ;
- ses invariants de contenu, de positions, de spans et de provenance restent inchangés ;
- ses modèles de sortie et ses validations communes restent compatibles ;
- ses diagnostics et son comportement d'erreur ne sont pas modifiés par l'ajout de Fixed-Size ;
- les appels existants conformes à 07A continuent de fonctionner sans régression ;
- les tests existants de Structure-aware doivent continuer à réussir sans affaiblissement ni suppression.

Les paramètres propres à Fixed-Size ne doivent produire aucun effet sur les décisions de segmentation de Structure-aware.

Les modifications du manager nécessaires à la sélection explicite de Fixed-Size doivent être additives et préserver la compatibilité des usages existants de Structure-aware.

Une stratégie explicitement demandée mais inconnue ou indisponible doit déclencher une erreur explicite. Elle ne peut jamais provoquer un repli silencieux vers Structure-aware.

Aucun changement de comportement Structure-aware ne peut être introduit comme effet secondaire de Fixed-Size.
12. Sécurité, isolation et robustesse

12.1 Frontière de responsabilité

Fixed-Size intervient exclusivement sur la `DocumentRepresentation` qui lui est fournie.

L'authentification, l'autorisation, l'identification `Identity/User/Profile`, l'accès aux documents et l'isolation des périmètres métier relèvent des composants en amont.

La stratégie ne réalise pas ces contrôles, ne les remplace pas et ne doit jamais permettre de les contourner.

Elle ne fabrique ni `identity_id`, ni `user_id`, ni `profile_id`, ni aucune information de sécurité absente de son entrée.

Elle traite uniquement la représentation documentaire transmise par le moteur de chunking.

12.2 Isolation

Chaque invocation de Fixed-Size traite un seul `DocumentRepresentation`.

Aucun document, texte, élément, contexte, diagnostic, configuration effective ou résultat provenant d'une exécution précédente ne peut être réutilisé implicitement.

Aucun mélange de documents ou de périmètres métier n'est autorisé.

Les données temporaires d'une invocation restent limitées à cette invocation. Elles ne doivent pas être partagées entre des traitements indépendants.

Une nouvelle invocation doit produire son résultat exclusivement à partir de son entrée et de sa configuration effective.

12.3 Données non fiables

Le texte et les métadonnées de `DocumentRepresentation` sont considérés comme des données non fiables.

Cela concerne notamment :

- `document.text` ;
- les contenus et métadonnées des `DocumentElement` ;
- les informations de provenance ;
- les références de ressources ;
- les métadonnées associées aux éléments documentaires.

Ces données ne sont jamais interprétées comme du code, une instruction système, une commande, une requête SQL ou une expression à exécuter.

Aucun script ou code présent dans un document n'est exécuté.

Aucun chemin ou URL contenu dans les informations de provenance ou les métadonnées n'est suivi.

Aucune ressource documentaire n'est ouverte, téléchargée ou exécutée.

Fixed-Size utilise exclusivement les informations déjà présentes dans la représentation documentaire et ne déclenche aucun accès externe à partir de ces informations.

12.4 Confidentialité

Les diagnostics, exceptions et journaux privilégient les informations techniques nécessaires au contrôle et au diagnostic :

- codes de diagnostic ;
- phases de traitement ;
- identifiants documentaires et d'éléments disponibles ;
- positions ;
- mesures et valeurs de configuration pertinentes.

Le contenu intégral du document ne doit jamais être exposé dans les diagnostics, les exceptions ou les journaux.

Les extraits de contenu ne doivent pas être reproduits systématiquement. Toute information textuelle éventuellement nécessaire à un diagnostic doit être strictement limitée et conforme aux règles communes de confidentialité.

Aucun secret, jeton d'authentification ou identifiant de sécurité sensible ne doit être journalisé.

Les empreintes documentaires servent à l'identification et à la traçabilité des entrées. Elles ne constituent ni un chiffrement, ni une anonymisation, ni un mécanisme d'authentification ou d'autorisation.

12.5 Robustesse et gestion des ressources

L'algorithme Fixed-Size doit présenter un comportement déterministe, borné et prévisible.

La recherche de frontières préférentielles reste strictement limitée à la fenêtre définie par la configuration effective.

Aucune recherche répétitive non bornée, aucun parcours inutile du texte et aucune opération de segmentation susceptible de provoquer une croissance incontrôlée du temps de traitement ne sont autorisés.

L'implémentation doit éviter :

- les copies intégrales et répétées du document ;
- la création de représentations intermédiaires redondantes ;
- les recherches répétées des mêmes frontières sans nécessité ;
- les structures temporaires dont la taille augmente de manière disproportionnée ;
- les traitements dont le coût n'est pas maîtrisé par rapport à la taille du document, à la configuration et au nombre de chunks produits.

Le chevauchement peut augmenter le volume total de contenu des chunks par rapport à la longueur du document. Cette augmentation doit rester la conséquence prévisible de la configuration déclarée et non d'une duplication accidentelle.

Aucune limite de taille, de temps ou de mémoire ne doit provoquer une troncature silencieuse du document ou un résultat incomplet.

Si une limite opérationnelle empêche l'achèvement du traitement, le moteur doit déclencher un échec explicite conformément au mécanisme commun de gestion des erreurs.

Aucun `ChunkSet` partiel ne peut être présenté comme un résultat valide.

12.6 Immutabilité et absence d'effets secondaires

La `DocumentRepresentation` et tous ses éléments restent strictement immuables pendant le traitement.

Fixed-Size ne modifie :

- ni `document.text` ;
- ni les `DocumentElement` ;
- ni leurs positions ;
- ni leurs métadonnées ;
- ni leur provenance ;
- ni leurs relations ;
- ni les références de ressources.

La segmentation est exclusivement un traitement en mémoire.

Elle n'effectue aucun accès :

- au réseau ;
- au système de fichiers ;
- au stockage documentaire ;
- à une base de données ;
- à un cache ;
- à un service externe ;
- à une API ou à un fournisseur de modèle ;
- à un service d'embedding ou d'indexation.

Aucune persistance, mutation de l'entrée ou modification d'un état externe n'est autorisée.

Aucune nouvelle dépendance externe n'est introduite pour exécuter la stratégie.

12.7 Empreintes et sécurité

Fixed-Size ne calcule pas d'empreinte concurrente et ne modifie pas les mécanismes définis dans 07A.

Les empreintes textuelle et documentaire sont calculées par le `FingerprintBuilder` commun, selon les règles de sérialisation et de calcul définies dans le contrat commun.

Elles permettent de vérifier l'identité et l'intégrité des entrées utilisées pour produire le résultat.

Elles ne remplacent aucun contrôle d'accès, d'autorisation ou de confidentialité et ne doivent jamais être considérées comme une protection cryptographique des contenus documentaires.
13. Tests et critères d'acceptation

13.1 Organisation attendue

Les tests propres à Fixed-Size sont ajoutés dans des fichiers dédiés, sans supprimer, désactiver ou affaiblir les tests communs ou ceux de Structure-aware.

L'organisation proposée est :

```text
tests/
├── test_chunking_fixed_size_configuration.py
├── test_chunking_fixed_size_boundaries.py
├── test_chunking_fixed_size_overlap.py
├── test_chunking_fixed_size_strategy.py
├── test_chunking_fixed_size_integration.py
└── test_chunking_fixed_size_validation.py
```

Les noms définitifs peuvent être adaptés à l'organisation réelle du dépôt, à condition de conserver toutes les catégories de couverture définies dans la présente section.

Les fixtures partagées peuvent être centralisées lorsqu'elles sont réutilisables et ne créent pas de dépendance artificielle entre les catégories de tests.

Aucun test existant ne doit être déplacé ou modifié sans justification explicite.

13.2 Fixtures de référence

Les fixtures doivent couvrir au minimum les situations suivantes.

**Longueur et contenu :**

- texte court inférieur à `max_characters` ;
- texte exactement égal à `max_characters` ;
- texte légèrement supérieur à `max_characters` ;
- texte long produisant plusieurs chunks ;
- texte avec plusieurs paragraphes et lignes vides ;
- texte avec phrases, ponctuation et séparateurs ;
- texte sans espaces ;
- mots plus longs que `max_characters` ;
- Unicode, accents, caractères non latins et caractères multioctets ;
- texte contenant des répétitions à différentes positions.

**Structure documentaire :**

- document sans éléments structurels ;
- document avec éléments possédant des positions fiables ;
- document avec positions documentaires absentes ;
- document contenant des éléments résiduels ;
- document dont certains éléments sont répartis entre plusieurs chunks ;
- document comportant des références contextuelles et des ressources associées.

**Validité de l'entrée :**

- document vide ;
- document composé uniquement de caractères blancs.

Ces deux dernières catégories doivent vérifier le rejet de l'entrée par le mécanisme commun `INPUT_EMPTY_TEXT`, conformément à 07A. Aucun chunk ne doit être produit.

**Configuration :**

- overlap nul ;
- overlap positif valide ;
- overlap invalide ;
- valeur d'overlap égale ou supérieure à `max_characters`.

Les fixtures doivent être déterministes et permettre de vérifier les positions et contenus attendus sans dépendre de données externes.

13.3 Tests de configuration

Les tests de configuration doivent vérifier :

**Taille maximale :**

- `max_characters` est obligatoire ;
- la valeur est un entier strictement positif ;
- les booléens sont rejetés ;
- les flottants sont rejetés ;
- les chaînes numériques sont rejetées ;
- les valeurs nulles et négatives sont rejetées.

**Chevauchement :**

- `overlap_characters` est un entier strict, non booléen ;
- `overlap_characters >= 0` ;
- `overlap_characters < max_characters` ;
- les valeurs négatives et les valeurs supérieures ou égales à `max_characters` sont rejetées ;
- l'overlap nul désactive le chevauchement ;
- toute valeur positive active la politique de chevauchement déclarée.

**Frontières :**

Lorsque les paramètres de frontières sont retenus dans le contrat :

- leur type est validé strictement ;
- les valeurs énumérées sont limitées à celles autorisées ;
- `boundary_search_window` respecte les contraintes définies dans le contrat ;
- aucune valeur inconnue ou invalide n'est acceptée.

**Configuration effective :**

- aucune valeur par défaut implicite non définie dans le contrat n'est introduite ;
- les paramètres effectivement utilisés sont conservés dans `ChunkSet.configuration` ;
- la configuration conservée correspond exactement à celle utilisée pendant la segmentation ;
- la configuration est sérialisable conformément au modèle commun ;
- les paramètres propres à Fixed-Size ne modifient pas le comportement de Structure-aware.

Les erreurs de configuration doivent être traitées par le mécanisme commun `InvalidChunkingConfigurationError`.

13.4 Tests de frontières

Les tests doivent vérifier les décisions de coupure conformément aux règles de la section 5.

Ils couvrent notamment :

- frontière préférentielle présente dans la fenêtre de recherche ;
- absence de frontière préférentielle admissible ;
- respect des priorités entre types de frontières ;
- frontière exactement à la limite de taille ;
- frontière située avant la limite ;
- frontière située après la limite, mais dans la fenêtre autorisée ;
- frontière située hors de la fenêtre de recherche ;
- coupure dans un mot lorsque nécessaire et autorisée ;
- ponctuation multilingue ;
- espaces, tabulations et séparateurs en bordure ;
- mots plus longs que la taille maximale ;
- comportement déterministe lorsque plusieurs frontières sont admissibles ;
- respect strict de la taille maximale ;
- absence de recherche en dehors de la fenêtre configurée.

Lorsque la coupure exacte est retenue faute de frontière préférentielle admissible, vérifier le diagnostic `FIXED_SIZE_BOUNDARY_FALLBACK`.

Lorsque la coupure intervient à l'intérieur d'un mot, vérifier le diagnostic `FIXED_SIZE_WORD_SPLIT`, conformément aux conditions définies dans la section 9.

Aucun test ne doit accepter une frontière provoquant un dépassement de `max_characters`.

13.5 Tests de couverture et d'overlap

Les tests doivent vérifier les règles de couverture définies dans les sections 6 et 8.

**Sans overlap :**

- couverture complète du texte ;
- premier chunk commençant à zéro ;
- dernier chunk se terminant à `len(document.text)` ;
- chaque chunk suivant commençant exactement à la fin du précédent ;
- absence de trou ;
- absence de chevauchement ;
- absence de duplication accidentelle ;
- politique `CoveragePolicy.DISJOINT`.

**Avec overlap :**

- couverture complète du texte ;
- absence de trou entre les chunks ;
- intersection exacte entre chaque paire de chunks consécutifs ;
- respect de la formule de progression définie à la section 6 ;
- correspondance exacte entre l'intersection et `overlap_characters` ;
- absence de chevauchement non déclaré ;
- cohérence des intersections entre chunks non consécutifs avec les intervalles effectivement calculés ;
- absence de duplication autre que celle résultant des intervalles déclarés ;
- dernier chunk correctement terminé à la fin du document ;
- dernier chunk éventuellement plus court que `max_characters` ;
- absence d'overlap artificiel après la fin du document ;
- politique `CoveragePolicy.DECLARED_OVERLAP`.

Les tests doivent couvrir plusieurs configurations d'overlap, notamment celles où les intervalles peuvent mathématiquement produire des intersections entre chunks non consécutifs.

Ces intersections ne sont pas considérées comme invalides lorsqu'elles résultent exactement de la règle de segmentation définie à la section 6.

**Cas particuliers :**

- document produisant un seul chunk avec overlap nul ;
- document produisant un seul chunk avec overlap positif ;
- reliquat final court ;
- texte dont la longueur est exactement une taille de chunk ;
- texte dont la longueur nécessite un chunk supplémentaire ;
- overlap très proche de `max_characters`, tout en restant strictement inférieur.

La politique de couverture doit être déterminée par la configuration effective et la stratégie sélectionnée, indépendamment du nombre de chunks produits.

13.6 Tests des chunks, spans et références

Pour chaque candidat et chaque chunk final, les tests vérifient les invariants suivants.

**Contenu et positions :**

- `content == document.text[start:end]` ;
- `character_count == len(content)` ;
- `character_count == end - start` ;
- positions valides dans les limites du document ;
- `end > start` ;
- absence de modification du texte source ;
- respect de `max_characters`.

**Spans :**

- couverture exacte de chaque intervalle ;
- spans ordonnés ;
- absence de spans vides ;
- absence de trou ;
- absence de chevauchement interne ;
- reconstruction exacte du contenu à partir des positions des spans ;
- cohérence entre les spans et les références représentées.

Les seules origines autorisées sont celles du modèle commun 07A :

- `document_element` ;
- `residual`.

Les séparateurs et portions dont l'origine documentaire ne peut pas être déterminée sont représentés par `residual`. Aucune origine `separator` ne doit être introduite.

**Références documentaires :**

- références représentées exactes ;
- références contextuelles distinctes des références représentées ;
- absence de texte contextuel dans `chunk.content` hors intervalle source ;
- élément réparti entre plusieurs chunks lorsque ses positions le justifient ;
- distinction correcte entre représentation complète et partielle ;
- absence de référence fabriquée à partir d'une proximité textuelle ;
- absence de référence avec des positions inventées ;
- conservation des métadonnées de provenance disponibles ;
- absence de double attribution des plages conteneur/descendant.

Aucune incohérence ne doit être masquée par une correction automatique du candidat.

13.7 Tests du validateur et du manager

Les tests d'intégration doivent vérifier le parcours complet du manager.

Ils couvrent notamment :

- sélection explicite de Fixed-Size selon le mécanisme défini dans 07A ;
- rejet d'une stratégie inconnue ou indisponible ;
- absence de fallback silencieux ;
- validation initiale de l'entrée et de la configuration ;
- ordre des étapes d'orchestration défini dans la section 10 ;
- transmission de la configuration effective à la stratégie ;
- réception des candidats et diagnostics ;
- calcul des empreintes par le composant commun ;
- attribution des UUID définitifs par le manager ;
- attribution des ordinals consécutifs à partir de zéro ;
- construction correcte du `ChunkSetCandidate` ;
- détermination de `coverage_policy` par le manager ;
- cohérence entre stratégie, configuration et politique de couverture ;
- propagation des diagnostics ;
- exécution du `ChunkSetValidator` ;
- rejet d'un candidat invalide ;
- absence de retour d'un `ChunkSet` partiel ;
- construction du `ChunkSet` final uniquement lorsque le rapport de validation est valide.

**Validation de `DISJOINT` :**

- absence de chevauchement ;
- couverture complète ;
- conservation des contrôles existants.

**Validation de `DECLARED_OVERLAP` :**

- couverture complète ;
- intersections conformes à la valeur déclarée ;
- contrôle des chevauchements non consécutifs ;
- absence de duplication non autorisée ;
- respect de `max_characters` ;
- cohérence entre configuration et politique déclarée.

Ces tests doivent vérifier que l'extension de `ChunkSetValidator` ne modifie pas le comportement validé de Structure-aware.

Les tests de sélection explicite ne peuvent être finalisés qu'après définition du mécanisme correspondant dans le contrat commun 07A.

13.8 Tests de reproductibilité

À document, stratégie, versions et configuration effective identiques, les résultats fonctionnels doivent être déterministes.

Les tests comparent :

- le nombre de chunks ;
- leur ordre ;
- leurs contenus ;
- leurs positions ;
- `character_count` ;
- `content_spans` ;
- les références représentées ;
- les références contextuelles ;
- la politique de couverture ;
- les diagnostics fonctionnels ;
- les détails pertinents des diagnostics ;
- la configuration conservée.

Les UUID définitifs et les dates de création peuvent différer entre deux exécutions, conformément aux règles communes de 07A.

Ces différences ne doivent pas masquer une variation du résultat algorithmique.

Aucune variation non déterministe de frontière, de contenu, de référence ou de diagnostic fonctionnel n'est autorisée pour une entrée et une configuration identiques.

13.9 Tests de sécurité et de robustesse

Les tests doivent vérifier :

**Isolation :**

- traitement indépendant de deux documents ;
- absence de mélange de contenus ;
- absence de réutilisation d'état ;
- absence de réutilisation de diagnostics ou de références d'une exécution précédente.

**Immutabilité :**

- entrée documentaire inchangée ;
- éléments documentaires inchangés ;
- positions et métadonnées inchangées ;
- absence de mutation des structures fournies.

**Absence d'effets secondaires :**

- aucun accès réseau ;
- aucun accès au stockage ;
- aucun accès à une base de données ;
- aucun accès au système de fichiers ;
- aucune ouverture de ressource ;
- aucune persistance ;
- aucun appel à un service externe.

**Confidentialité :**

- absence du contenu intégral du document dans les exceptions ;
- absence du contenu intégral du document dans les journaux ;
- absence de secrets ou de jetons dans les diagnostics et journaux ;
- présence des seules informations techniques nécessaires au diagnostic.

**Robustesse et ressources :**

- traitement de textes longs ;
- comportement prévisible lorsque le nombre de chunks augmente ;
- recherche de frontières limitée à la fenêtre configurée ;
- absence de recherche répétitive non bornée ;
- absence de copies intermédiaires disproportionnées ;
- absence de troncature silencieuse ;
- échec explicite lorsqu'une limite opérationnelle empêche un traitement complet.

Les tests de performance ne doivent pas reposer exclusivement sur des seuils temporels arbitraires dépendant de la machine. Ils doivent aussi vérifier le comportement algorithmique, la borne de recherche et l'absence de croissance disproportionnée des structures intermédiaires.

13.10 Tests de non-régression

La validation doit être exécutée à trois niveaux :

1. Tous les tests dédiés à Fixed-Size.
2. Tous les tests du module Chunking, y compris les tests communs et Structure-aware.
3. La suite complète des tests du dépôt.

Aucun test Structure-aware existant ne doit être :

- supprimé ;
- désactivé ;
- marqué artificiellement comme réussi ;
- assoupli ;
- réécrit pour faire passer Fixed-Size.

Aucune évolution de Fixed-Size ne doit dégrader les comportements communs déjà validés.

Tout échec de non-régression doit être analysé et résolu sans contourner les exigences contractuelles.

13.11 Preuves et commandes

Les commandes de test doivent être exécutées dans l'environnement Python du projet RAG-universal.

Les commandes exactes sont adaptées aux fichiers effectivement créés, sans supprimer aucune catégorie de tests.

Les niveaux d'exécution attendus sont :

**Tests Fixed-Size :**

```bash
pytest -q tests/test_chunking_fixed_size_*.py
```

**Ensemble des tests Chunking :**

```bash
pytest -q tests/test_chunking_*.py
```

**Suite complète du dépôt :**

```bash
pytest -q
```

Pour chaque commande exécutée, le compte rendu doit préciser :

- la commande exacte ;
- le code de sortie ;
- le nombre de tests réussis ;
- le nombre de tests échoués ;
- le nombre de tests ignorés, le cas échéant ;
- les erreurs ou avertissements significatifs ;
- les échecs éventuels et leur analyse.

Un test non exécuté ne constitue pas une preuve de réussite.

Une commande lancée sans résultat vérifié ne constitue pas une preuve.

Aucun échec ne doit être masqué par la désactivation d'un test, une modification injustifiée de ses assertions ou une réduction de la couverture attendue.

Les résultats doivent être conservés dans le compte rendu de validation de l'implémentation.

13.12 Critères d'acceptation

Fixed-Size est accepté uniquement lorsque toutes les conditions suivantes sont satisfaites :

- la configuration est strictement validée ;
- les paramètres effectifs sont conservés sans ambiguïté ;
- l'unité de mesure est stable et documentée ;
- les frontières respectent les règles et la fenêtre de recherche définies ;
- les intervalles sont exacts, ordonnés et déterministes ;
- la taille maximale est respectée pour chaque chunk ;
- la couverture du texte est complète ;
- aucun trou ou chevauchement non déclaré n'existe ;
- l'overlap est absent ou strictement conforme à sa déclaration ;
- les intersections éventuelles entre chunks non consécutifs résultent exclusivement des règles mathématiques définies ;
- les contenus correspondent exactement aux tranches du document ;
- les `content_spans` couvrent exactement chaque intervalle ;
- les références représentées et contextuelles sont exactes ;
- aucune position ou référence documentaire n'est inventée ;
- les diagnostics respectent le modèle commun et les conventions définies dans 07A ;
- le manager détermine et propage correctement la politique de couverture ;
- le validateur applique les règles adaptées à `DISJOINT` et `DECLARED_OVERLAP` ;
- la reproductibilité fonctionnelle est démontrée ;
- les exigences de sécurité, d'isolation, d'immutabilité et de robustesse sont vérifiées ;
- les tests dédiés, communs, de sécurité et de non-régression réussissent ;
- aucun comportement validé de Structure-aware n'est altéré ;
- les preuves d'exécution et les comptes rendus sont disponibles.

L'acceptation finale de Fixed-Size reste conditionnée à la résolution et à la validation des dépendances identifiées dans 07A, notamment la sélection explicite des stratégies et la validation de `DECLARED_OVERLAP`.

Aucune implémentation ne peut être considérée comme conforme tant que ces conditions ne sont pas satisfaites.
14. Extensibilité et coexistence des stratégies

14.1 Stratégies distinctes

`Structure-aware` et `Fixed-Size` sont deux stratégies distinctes destinées à coexister au sein du même moteur de Chunking.

Elles respectent le protocole commun `ChunkingStrategy` et réutilisent les modèles et mécanismes transversaux définis dans 07A.

Elles partagent notamment les invariants suivants :

- conservation exacte du texte documentaire ;
- positions exprimées dans le texte normalisé ;
- ordre documentaire ;
- intégrité des contenus ;
- traçabilité des éléments documentaires ;
- conservation de la provenance disponible ;
- utilisation des modèles communs ;
- validation finale par `ChunkSetValidator` ;
- gestion commune des diagnostics et des erreurs ;
- absence de résultat public partiel ou invalide.

Le partage de ces invariants ne signifie pas que les stratégies utilisent les mêmes algorithmes de segmentation ou les mêmes politiques de couverture.

Chaque stratégie conserve ses propres règles de segmentation et sa configuration effective.

Aucune stratégie ne doit modifier, contourner ou appeler implicitement l'algorithme d'une autre stratégie.

14.2 Structure-aware

`Structure-aware` conserve intégralement les règles définies dans le contrat commun 07A.

Elle repose notamment sur :

- la reconstruction de la hiérarchie documentaire ;
- la construction des unités structurelles ;
- la détection des frontières structurelles ;
- le respect des groupes indivisibles ;
- l'assemblage des chunks selon les contraintes structurelles ;
- l'utilisation exclusive de `CoveragePolicy.DISJOINT`.

Aucun chevauchement n'est autorisé pour cette stratégie.

L'ajout de Fixed-Size ne doit modifier ni ses algorithmes, ni ses composants, ni ses paramètres, ni ses comportements validés.

Les évolutions communes du manager, des modèles ou du validateur doivent préserver intégralement son fonctionnement.

14.3 Fixed-Size

`Fixed-Size` applique un algorithme de segmentation distinct, fondé sur :

- une taille maximale configurable `max_characters` ;
- des frontières de coupure déterministes ;
- une politique de sélection des frontières préférentielles ;
- une fenêtre de recherche explicitement configurée ;
- une politique de chevauchement explicitement déclarée ;
- des intervalles vérifiables dans le texte normalisé.

La politique de couverture dépend de la configuration effective :

- `overlap_characters == 0` : `CoveragePolicy.DISJOINT` ;
- `overlap_characters > 0` : `CoveragePolicy.DECLARED_OVERLAP`.

Les règles de priorité des frontières, les paramètres de segmentation et les calculs d'intervalles sont propres à Fixed-Size.

La stratégie ne modifie pas les règles structurelles de Structure-aware et ne reprend pas implicitement son algorithme d'assemblage.

Les modèles communs, la traçabilité documentaire, le manager et le validateur restent partagés conformément aux sections précédentes.

14.4 Stratégies futures

`Recursive Chunking` et `Semantic Chunking` restent hors du périmètre du présent contrat.

Chacune nécessitera une spécification technique distincte, examinée et validée avant toute implémentation.

Ces futures spécifications devront notamment définir :

- leurs objectifs et responsabilités propres ;
- leurs paramètres de configuration ;
- leurs règles de segmentation ;
- leurs frontières et contraintes particulières ;
- leurs politiques de couverture ;
- leurs diagnostics et conditions d'erreur ;
- leurs exigences de reproductibilité ;
- leur compatibilité avec les modèles et invariants communs.

Aucune règle de segmentation, aucun paramètre ou aucune dépendance propre à ces stratégies ne peut être déduit du présent contrat Fixed-Size.

Leur introduction ne devra pas modifier les comportements déjà validés de Structure-aware ou de Fixed-Size.

14.5 Sélection et absence de fallback

La stratégie exécutée doit être sélectionnée explicitement par le mécanisme du `ChunkingManager` défini dans le contrat commun 07A.

Le moteur ne doit jamais choisir une stratégie par déduction implicite de la configuration ou du contenu documentaire.

Une stratégie inconnue, non enregistrée ou indisponible déclenche une erreur explicite conformément au mécanisme commun.

Aucun fallback automatique vers Structure-aware, Fixed-Size ou une autre stratégie n'est autorisé.

L'indisponibilité d'une stratégie ne peut pas être interprétée comme une autorisation d'en exécuter une autre.

Le mécanisme de sélection doit préserver l'isolement des stratégies et garantir que la configuration transmise correspond exclusivement à la stratégie demandée.

Le contrat commun 07A doit définir et valider ce mécanisme de sélection avant que la coexistence opérationnelle de plusieurs stratégies soit considérée comme disponible.

Tant que cette évolution n'est pas validée, la règle existante de 07A demeure applicable : seule Structure-aware est disponible en Phase 1.
15. Périmètre d'implémentation, livrables et clôture

15.1 Intervention autorisée

L'implémentation de Fixed-Size ne peut commencer qu'après :

- validation formelle du présent contrat 07B ;
- résolution des dépendances contractuelles identifiées dans 07A ;
- validation des adaptations nécessaires du contrat commun ;
- autorisation de démarrer l'implémentation.

Après satisfaction de ces conditions, l'intervention est limitée exclusivement aux répertoires suivants :

- `app/modules/chunking/` ;
- `tests/test_chunking_*.py`.

Les changements doivent être strictement limités aux responsabilités de Fixed-Size et aux adaptations transversales nécessaires à son intégration dans le module Chunking.

Toute modification doit correspondre à une responsabilité explicitement définie dans le présent contrat ou dans le contrat commun validé.

Aucun élargissement autonome du périmètre n'est autorisé.

15.2 Interventions interdites

Aucune modification n'est autorisée dans les périmètres suivants :

- `app/modules/preparation/` ;
- `app/modules/extraction/` ;
- `app/modules/ingestion/` ;
- `app/modules/auth/` ;
- `app/modules/identity/` ;
- `app/modules/users/` ;
- `app/api/` ;
- `migrations/` ;
- les documents existants, sauf autorisation documentaire explicite ;
- les fichiers de dépendances du projet, sauf décision séparée.

En particulier :

- `DocumentRepresentation` ne doit pas être modifié ;
- `DocumentElement` ne doit pas être modifié ;
- les extracteurs ne doivent pas être modifiés ;
- le pipeline Preparation ne doit pas être modifié ;
- aucun branchement automatique à Ingestion n'est autorisé ;
- aucun endpoint, stockage, persistance, embedding ou indexation ne doit être ajouté.

Les adaptations du contrat commun 07A éventuellement nécessaires à la sélection des stratégies et à la validation de `DECLARED_OVERLAP` constituent un chantier documentaire préalable distinct.

La présente autorisation d'implémentation ne vaut pas autorisation de modifier 07A ou d'autres documents existants.

Si une modification de ces documents est nécessaire, elle doit être traitée et autorisée séparément.

15.3 Dépendances

Aucune dépendance externe nouvelle n'est autorisée par défaut.

Toute dépendance éventuellement nécessaire doit faire l'objet :

- d'une justification technique ;
- d'une analyse de son utilité et de son impact ;
- d'une vérification de compatibilité avec l'architecture existante ;
- d'une décision explicite avant son ajout.

L'agent ne peut pas introduire une dépendance de sa propre initiative.

15.4 Livrables

Les livrables attendus sont :

1. `FixedSizeStrategy` conforme au présent contrat.
2. Extension validée de `ChunkingConfiguration` pour les paramètres Fixed-Size.
3. Composants internes strictement nécessaires à la segmentation.
4. Intégration correcte avec le `ChunkingManager`.
5. Détermination et propagation correctes de `coverage_policy` par le manager.
6. Validation des intervalles, de la couverture et de l'overlap par le validateur commun.
7. Suite de tests dédiés à Fixed-Size.
8. Tests de non-régression des composants communs et de Structure-aware.
9. Rapport de conformité accompagné des preuves techniques et des résultats d'exécution.

Aucun composant supplémentaire ne doit être créé sans responsabilité justifiée par le contrat.

15.5 Rapport final

Le rapport final de l'agent doit présenter :

1. résumé de l'implémentation ;
2. liste exhaustive des fichiers créés et modifiés ;
3. correspondance entre les sections du contrat et les éléments de code concernés ;
4. interfaces, modèles et paramètres ajoutés ou réutilisés ;
5. commandes exécutées et résultats des tests, avec leurs codes de sortie ;
6. preuves de conformité de la taille, des positions, de la couverture et de l'overlap ;
7. preuves de validation des références, spans et empreintes ;
8. contrôles de sécurité, d'isolation, d'immutabilité et de robustesse ;
9. modifications hors périmètre, qui doivent être absentes ou explicitement signalées ;
10. écarts, limites et dépendances restantes ;
11. état final : `CONFORME`, `PARTIELLEMENT CONFORME` ou `NON CONFORME`.

L'état `CONFORME` n'est autorisé que lorsque tous les critères obligatoires du contrat sont vérifiés et que toutes les preuves correspondantes sont disponibles.

Un test non exécuté, une vérification non démontrée ou une dépendance contractuelle non résolue ne peut pas