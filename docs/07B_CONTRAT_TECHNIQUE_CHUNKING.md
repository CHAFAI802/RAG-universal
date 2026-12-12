Document 07B — Contrat technique de la stratégie Fixed-Size Chunking
Métadonnée	Valeur
Projet	RAG Universal
Document de référence	docs/07_CHUNKING_ET_EMBEDDINGS.md
Contrat commun	docs/07A_CONTRAT_TECHNIQUE_CHUNKING.md
Identifiant	07B
Version	0.4
Statut	VALIDATED
Périmètre	Stratégie Fixed-Size Chunking exclusivement
Module cible	app/modules/chunking/


État documentaire : cette version 0.4 conserve le traitement de la matrice d'audit du contrat (points A01 à A12, section 16.1) et les corrections mathématiques introduites en version 0.3, qui lèvent deux ambiguïtés résiduelles : le cas d'un document tenant entièrement dans un unique chunk, dont la longueur peut être inférieure ou égale à `overlap_characters` (§6.3, §6.6, §8.3), et la formalisation générale des intersections entre chunks non consécutifs pour toute paire d'indices (§6.3, §8.3, §10.4). Les décisions A01 à A12 ne sont pas modifiées. Les invariants algorithmiques du MVP — progression, couverture, frontières, positions, configuration — restent définis et testables ; les décisions retenues sont consignées en section 16.1. Cette version 0.4 aligne le document sur les mécanismes communs introduits par 07A version 0.4 : sélection explicite de la stratégie par le `ChunkingManager` (D1) et validation de `CoveragePolicy.DECLARED_OVERLAP` par le `ChunkSetValidator` (D2). Les deux dépendances sont résolues en section 16.2 ; les corrections mathématiques de la version 0.3 sont conservées intégralement et les décisions A01 à A12 ne sont pas rouvertes. Les contrats 07A version 0.4 et 07B version 0.4 étant désormais validés, l'implémentation de Fixed-Size peut commencer dans le périmètre défini par le présent contrat. Les décisions déjà arbitrées dans les versions précédentes ne sont pas rouvertes.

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
- produire des intervalles dont la politique de couverture est déterminable sans ambiguïté depuis la configuration effective ; la politique elle-même est déterminée par le manager (section 10.3).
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

Toutes les positions manipulées par la segmentation — limite cible, bornes de recherche de frontière, `overlap`, `start`, `end`, `content_spans` — sont exprimées dans ce même espace normalisé. Aucune position issue de la source originale n'entre dans un calcul de segmentation.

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

Ces règles sont normatives et centralisées en section 4.3. Elles s'appliquent identiquement à tous les paramètres entiers de Fixed-Size.
3.4 Comptage
Pour chaque chunk :

character_count == len(chunk.content) == chunk.end - chunk.start

Le comptage est effectué sur le contenu exact du chunk, chevauchement compris.

Aucune conversion en tokens ou octets n'est effectuée.
4. Configuration de Fixed-Size
4.1 Principe
La stratégie utilise la configuration commune ChunkingConfiguration et les paramètres propres à Fixed-Size définis en section 4.2.

Le modèle actuel expose max_characters. Les paramètres propres à Fixed-Size y sont intégrés selon les modalités de la section 11.2. Toute extension du modèle doit rester explicitement prévue par le contrat et évaluée sur les autres stratégies.
4.2 Paramètres
Paramètre	Type	Rôle	Obligatoire pour `fixed_size`
max_characters	`int`, `type(v) is int`, `v > 0`	Taille maximale autorisée d'un chunk	Oui (champ commun existant)
overlap_characters	`int`, `type(v) is int`, `0 <= v < max_characters`	Nombre de caractères répétés entre deux chunks consécutifs	Oui
boundary_preference	énumération fermée : `paragraph`, `sentence`, `strong_punctuation`, `whitespace`	Type de frontière à privilégier lors de la coupure	Oui
boundary_search_window	`int`, `type(v) is int`, `v >= 0`	Distance maximale de recherche en arrière depuis la limite cible, en caractères	Oui

Les quatre paramètres sont obligatoires lorsque la stratégie `fixed_size` est sélectionnée. Aucune valeur par défaut n'est définie pour aucun d'entre eux.

Compatibilité du modèle commun : les trois paramètres propres à Fixed-Size restent facultatifs au niveau de `ChunkingConfiguration` — valeur `None` par défaut — afin de ne pas modifier les appels existants de Structure-aware. La valeur `None` est rejetée dès que `fixed_size` est la stratégie sélectionnée. La validation est donc conditionnée à la stratégie, conformément à la section 11.2.

Règles validées pour boundary_search_window :

- La fenêtre de recherche est configurable et exprimée en caractères.
- Sa valeur doit être un entier supérieur ou égal à zéro.
- La recherche d'une frontière naturelle s'effectue exclusivement en arrière depuis la limite cible.
- La valeur 0 désactive la recherche de frontière naturelle : la coupure s'effectue exactement à la limite cible.
- Une valeur strictement positive définit la distance maximale de recherche en arrière depuis cette limite.
- La recherche ne peut jamais remonter avant le début du chunk en cours.
- La borne inférieure effective d'une position candidate est `start_i + overlap_characters + 1`. Une frontière candidate qui produirait un chunk de longueur inférieure ou égale à `overlap_characters` est inadmissible : ce chunk étant nécessairement suivi d'au moins un autre chunk, elle empêcherait toute progression.
- Cette borne ne concerne que les chunks qui doivent avoir un successeur. Elle est sans objet lorsque `target == len(document.text)` (section 5.3) : le document peut alors tenir dans un unique chunk de longueur inférieure ou égale à `overlap_characters` (section 6.3).
- La recherche reste soumise à la limite absolue max_characters.
- Une valeur supérieure à max_characters est acceptée. La fenêtre effective est alors limitée par la borne inférieure ci-dessus et par la limite cible ; elle n'a aucun effet supplémentaire et ne provoque pas d'erreur.
- Si aucune frontière admissible n'est trouvée dans la fenêtre, la coupure exacte à la limite cible constitue le mécanisme de repli défini en section 5.3.

Règles validées pour overlap_characters :

- Le chevauchement est configurable.
- La valeur 0 désactive le chevauchement.
- Toute valeur strictement positive active le chevauchement et détermine le nombre de caractères répétés entre deux chunks consécutifs.
- La contrainte suivante est obligatoire : 0 <= overlap_characters < max_characters.
- Toute configuration ne respectant pas cette contrainte doit être rejetée avant le démarrage de la segmentation.
- Le chevauchement concerne uniquement les chunks consécutifs.
- La contrainte de longueur qui en découle ne s'applique qu'aux chunks qui doivent avoir un successeur : tout chunk non terminal vérifie `end_i - start_i > overlap_characters`. Un document produisant un unique chunk est dispensé de cette contrainte, puisqu'aucune progression n'est requise (section 6.3).
- Les caractères communs aux chunks doivent être représentés explicitement dans leurs intervalles documentaires.
- Le chevauchement ne doit jamais conduire à produire un chunk dépassant max_characters.
- Le calcul précis des intervalles et la mécanique de progression sont définis en section 6.3.

Aucune valeur par défaut pour overlap_characters n'est définie par cette décision.

4.3 Validation normative des paramètres
Les règles de la présente section sont les règles normatives uniques de validation des paramètres Fixed-Size. Elles s'appliquent avant toute segmentation et sont mises en œuvre par le mécanisme commun `InvalidChunkingConfigurationError`.

Règles générales, applicables identiquement à `max_characters`, `overlap_characters` et `boundary_search_window` :

- le type doit être exactement `int` (`type(value) is int`) ;
- `bool` est rejeté, même si `bool` est une sous-classe de `int` ;
- `float` est rejeté, y compris les flottants à valeur entière (`1000.0`) ;
- `str` est rejeté, y compris les chaînes numériques (`"1000"`) ;
- `None` est rejeté lorsque `fixed_size` est sélectionnée ;
- tout autre type numérique (`Decimal`, `Fraction`, scalaire NumPy, etc.) est rejeté.

Contraintes de domaine :

| Paramètre | Contrainte |
|---|---|
| `max_characters` | `value > 0` |
| `overlap_characters` | `0 <= value < max_characters` |
| `boundary_search_window` | `value >= 0` ; aucune borne supérieure (section 4.2) |

`boundary_preference` doit appartenir exactement à l'énumération `paragraph`, `sentence`, `strong_punctuation`, `whitespace`. Toute autre valeur — `None`, chaîne non reconnue, valeur d'un autre type — est rejetée.

`max_characters` est validé avant `overlap_characters` : la comparaison `overlap_characters < max_characters` n'est jamais effectuée contre une taille maximale invalide.

Aucune conversion, normalisation ou correction de valeur n'est autorisée : la configuration est rejetée, jamais adaptée.

Aucun paramètre supplémentaire ne doit être ajouté au modèle commun sans justification de compatibilité avec Structure-aware.
4.4 Configuration absente ou invalide
Une configuration obligatoire absente, d'un type incorrect ou contenant une valeur invalide provoque une erreur explicite avant toute segmentation.

Aucune valeur par défaut cachée ne doit être introduite.
4.5 Versionnement
La configuration effective doit être conservée dans le ChunkSet selon le modèle commun. Toute évolution qui modifie les frontières ou le chevauchement doit être distinguable par la version de stratégie et/ou le schéma de configuration.
5. Détermination des frontières de coupure
5.1 Principe général

La stratégie parcourt le contenu textuel selon l'ordre logique des caractères dans document.text et détermine des intervalles successifs dans cet ordre, indépendamment de la direction d'écriture ou de lecture de la langue.

max_characters constitue une limite supérieure absolue pour chaque intervalle produit.

Les frontières naturelles peuvent être privilégiées afin d'améliorer la cohérence et la lisibilité des chunks. Leur sélection peut conduire à produire un chunk plus court que la taille maximale.

Une frontière naturelle peut donc raccourcir un chunk, mais ne peut jamais autoriser un dépassement de max_characters.

Si aucune frontière admissible n'est trouvée dans les conditions définies par la politique de recherche, la stratégie applique une coupure conforme à la limite maximale.

Aucune règle de préférence documentaire, linguistique ou structurelle ne peut prévaloir sur cette limite.

5.2 Types de frontières
Le paramètre boundary_preference désigne un seul type de frontière à privilégier lors de la segmentation. C'est une énumération fermée de quatre valeurs, sans ordre de priorité, sans combinaison et sans repli d'un type vers un autre.

| Valeur | Frontière | Règle de détection de la position candidate `p` |
|---|---|---|
| `paragraph` | fin de paragraphe ou ligne vide | `p` est immédiatement après une suite maximale d'au moins deux sauts de ligne consécutifs, et le caractère en `p` (s'il existe) n'est pas un saut de ligne. |
| `sentence` | fin de phrase | `p >= 1`, le caractère en `p-1` appartient à `{".", "!", "?", "…"}`, et `p == len(text)` ou le caractère en `p` est un blanc ou un caractère fermant de `{")", "]", "}", "\"", "'", "»"}`. |
| `strong_punctuation` | ponctuation forte | `p >= 1` et le caractère en `p-1` appartient à `{";", ":", "…", "。", "！", "？", "；", "："}`. |
| `whitespace` | espace blanc | `p >= 1`, le caractère en `p-1` est un blanc (`str.isspace()`), et `p == len(text)` ou le caractère en `p` n'est pas un blanc. |

Un saut de ligne est l'une des séquences `"\r\n"`, `"\n"`, `"\r"`.

La position candidate `p` désigne une frontière entre deux caractères : le chunk précédent se termine en `p` et le chunk suivant commence en `p - overlap_characters` (section 6.3). Le séparateur qui motive la coupure appartient donc au chunk précédent ; il n'est ni supprimé ni déplacé (section 5.5).

Les types peuvent se recouvrir : une même position peut satisfaire plusieurs règles. Seul le type sélectionné est appliqué, ce qui rend ce recouvrement sans effet.

La détection est exclusivement lexicale et déterministe. Elle ne repose sur aucune analyse linguistique, aucun modèle, aucune dépendance NLP et aucune heuristique dépendante de la langue ou de la direction d'écriture. Les ensembles de caractères ci-dessus sont fermés et directement testables.

La coupure exacte à la limite cible reste le mécanisme de repli défini en section 5.3 ; elle ne constitue pas un type de frontière naturelle.
5.3 Recherche et mécanisme de repli
Pour un chunk débutant à `start_i`, la limite cible est :

`target = min(start_i + max_characters, len(document.text))`

Lorsque `target == len(document.text)`, le chunk se termine à la fin du document : aucune recherche n'est effectuée, car aucun contenu ne subsiste au-delà de cette position.

Lorsque `boundary_search_window == 0`, aucune recherche n'est effectuée et `end_i = target`.

Lorsque `boundary_search_window > 0`, la stratégie n'examine que les positions candidates `p` du type `boundary_preference` vérifiant simultanément :

- `p <= target` ;
- `p >= start_i + overlap_characters + 1` ;
- `p >= target - boundary_search_window`.

La borne inférieure `start_i + overlap_characters + 1` garantit la progression : un chunk de longueur inférieure ou égale à `overlap_characters` ne ferait pas avancer le point de départ suivant. La fenêtre effective est donc bornée par `max(start_i + overlap_characters + 1, target - boundary_search_window)`.

Cette borne n'est évaluée que lorsque `target < len(document.text)`, c'est-à-dire lorsqu'un chunk suivant est requis. Lorsque `target == len(document.text)`, aucune recherche n'est effectuée et le chunk peut être de longueur inférieure ou égale à `overlap_characters` s'il est l'unique chunk du document (section 6.3).

Lorsque plusieurs positions candidates sont admissibles, la plus grande est retenue, c'est-à-dire la plus proche de `target`. Aucune autre règle de départage n'est nécessaire : la sélection est déterministe.

Si aucune position candidate n'est admissible, `end_i = target` et le diagnostic `FIXED_SIZE_BOUNDARY_FALLBACK` est émis (section 9.2).

La recherche ne dépasse jamais `max_characters` et ne remonte jamais avant `start_i + overlap_characters + 1`. Une valeur de `boundary_search_window` supérieure à `max_characters` est acceptée et n'a aucun effet supplémentaire.
5.4 Coupure dans un mot
Une coupure en `p` est une coupure dans un mot lorsque les deux caractères adjacents appartiennent à un même mot, c'est-à-dire lorsque :

- `0 < p < len(document.text)` ;
- le caractère en `p-1` n'est pas un séparateur ;
- le caractère en `p` n'est pas un séparateur.

Un séparateur est un blanc (`str.isspace()`) ou un caractère appartenant à `{".", ",", ";", ":", "!", "?", "…", "«", "»", "(", ")", "[", "]", "{", "}", "\"", "'", "。", "、", "！", "？", "；", "："}`.

Cette définition est lexicale, déterministe et indépendante de toute analyse linguistique ou dépendance NLP.

La coupure dans un mot n'est autorisée que comme mécanisme de dernier recours. Elle n'est possible que lorsque `end_i == target`, que `target < len(document.text)` et qu'aucune position candidate admissible du type sélectionné n'a été trouvée. Elle ne constitue jamais un mode de segmentation privilégié.

Lorsque ces conditions sont réunies et que la coupure est effectivement située dans un mot au sens ci-dessus, la stratégie émet `FIXED_SIZE_WORD_SPLIT` (section 9.2). Le diagnostic n'est pas émis lorsque la coupure de repli tombe sur un séparateur ou en bord de mot.

Aucun caractère n'est supprimé, déplacé ou modifié. Le mot est simplement réparti entre deux intervalles documentaires consécutifs, dans le respect de l'ordre logique des caractères et des règles de chevauchement définies par le contrat.
5.5 Espaces et séparateurs
Tous les caractères présents dans `document.text`, notamment les espaces, tabulations, retours à la ligne et autres séparateurs, doivent être préservés intégralement dans les chunks.
En dehors des répétitions explicitement définies par `overlap_characters`, chaque caractère doit être représenté exactement une fois dans la couverture documentaire globale.
La stratégie ne doit supprimer, déplacer, normaliser ou modifier aucun séparateur pour améliorer artificiellement la taille ou la présentation des chunks.

Aucun nettoyage des espaces en bordure des chunks (`strip`, `lstrip`, `rstrip` ou opération équivalente) n'est autorisé.

La répartition des caractères aux frontières des chunks découle exclusivement des intervalles documentaires `[start, end)`. Elle doit être déterministe et respecter les règles de chevauchement définies par le contrat.
5.6 Frontières documentaires
Les frontières structurelles disponibles dans `DocumentRepresentation` ne constituent pas une source de coupure dans la présente version du contrat. La position `end_i` est déterminée exclusivement par les sections 5.2 et 5.3 : l'introduction d'une seconde source de frontière rendrait la segmentation non déterministe et contredirait la règle de sélection unique.

Les éléments documentaires servent uniquement à la traçabilité : `represented_elements`, `content_spans` et références contextuelles (section 7). Ils ne modifient jamais `start_i` ni `end_i`.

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

Le mécanisme algorithmique précis de calcul et de représentation des intervalles est défini en section 6.3.
Il convient de distinguer le chevauchement déclaré dans la configuration du chevauchement effectivement matérialisé entre les chunks.

Le chevauchement effectif n'existe qu'entre deux chunks consécutifs. Si le document ne produit qu'un seul chunk, aucun chevauchement effectif n'est matérialisé, même lorsque overlap_characters est strictement positif.

La politique de couverture reste néanmoins déterminée par la configuration effective.
6.3 Calcul des intervalles
Pour un document de longueur N, la stratégie produit une suite d'intervalles [start_i, end_i) ordonnés. Le premier chunk commence à l'origine du texte normalisé :

start_0 = 0

La fin end_i est déterminée selon la section 5 : soit la limite cible, soit une position de frontière admissible strictement inférieure. Elle ne peut jamais dépasser start_i + max_characters.

Pour deux chunks consécutifs, le chevauchement effectif est défini par :

actual_overlap = end_i - start_(i+1)

Lorsque le chevauchement est activé :

end_i - start_(i+1) == overlap_characters

Lorsque le chevauchement est désactivé :

start_(i+1) == end_i

Le point de départ du chunk suivant est calculé à partir de la fin réellement produite, et non à partir d'une taille théorique :

- lorsque `overlap_characters == 0` : `start_(i+1) = end_i` ;
- lorsque `overlap_characters > 0` : `start_(i+1) = end_i - overlap_characters`.

Cette règle unique garantit simultanément `actual_overlap == overlap_characters`, l'absence de trou et l'indépendance vis-à-vis de la frontière effectivement choisie. Un chunk raccourci par une frontière naturelle décale donc le départ suivant : aucun pas fixe prédéterminé n'existe.

Le pas réel du chunk i est :

`step_i = end_i - overlap_characters - start_i`

Il est variable, borné par `max_characters - overlap_characters` (atteint lorsque le chunk est de taille maximale). Pour tout chunk qui possède un successeur, il est strictement positif par construction.

**Condition de progression.** La progression entre deux chunks consécutifs est toujours strictement positive :

start_(i+1) > start_i

Pour tout chunk `i < k`, la section 5.3 impose `end_i - start_i > overlap_characters`, ce qui garantit cette inégalité. La contrainte de longueur s'écrit donc :

- pour tout chunk non terminal (`i < k`) : `end_i - start_i > overlap_characters` ;
- pour le dernier chunk d'un document produisant plusieurs chunks (`k >= 1`) : la même inégalité est vérifiée, car `end_k = N > end_(k-1)` et `start_k = end_(k-1) - overlap_characters` ;
- pour l'unique chunk d'un document qui tient entièrement dans le premier chunk (`k == 0`, `N <= max_characters`) : aucune progression n'est requise et aucune longueur minimale ne s'applique.

Un unique chunk de longueur positive inférieure ou égale à `overlap_characters` est donc admissible lorsque `start_0 == 0` et `end_0 == N`. Ce cas ne matérialise aucun chevauchement effectif (section 8.3). Une longueur inférieure ou égale à `overlap_characters` reste interdite pour tout chunk non terminal.

La suite se termine au premier indice k tel que `end_k == N`.

Les intervalles doivent également respecter les invariants suivants :
- 0 <= start_i < end_i <= N ;
- `start_0 == 0` et `end_last == N` ;
- les intervalles sont ordonnés ;
- aucun trou de couverture n'est autorisé ;
- le chevauchement entre deux chunks consécutifs est exactement `overlap_characters` (aucune paire consécutive n'existe lorsque le document produit un seul chunk) ;
- toute intersection entre deux chunks, consécutifs ou non, vérifie la formule générale ci-dessous ;
- lorsqu'`overlap_characters > 0`, aucune intersection entre chunks non consécutifs n'atteint `overlap_characters` ; lorsqu'`overlap_characters == 0`, toute intersection non consécutive vaut `0` ;
- aucune intersection n'est introduite hors de la progression contractuelle.

Le nombre de chunks est fini et majoré par N : chaque chunk fait progresser le point de départ d'au moins un caractère.

**Intersections pour toutes les paires de chunks.** Pour deux chunks d'indices `i < j`, l'intersection est le nombre de positions documentaires partagées :

`intersection(i, j) = max(0, end_i - start_j)`

En appliquant la règle de progression à chaque chunk intermédiaire, on obtient pour toute paire `i < j` :

`intersection(i, j) = max(0, (j - i) × overlap_characters - Σ_{t=i+1}^{j-1} (end_t - start_t))`

la somme étant vide lorsque `j == i + 1`. Cette formule est une conséquence algébrique de `start_(i+1) = end_i - overlap_characters` : elle ne définit aucune tolérance supplémentaire.

Elle implique :

- pour deux chunks consécutifs (`j == i + 1`) : `intersection(i, i+1) == overlap_characters` lorsque `overlap_characters > 0`, et `0` sinon ;
- pour deux chunks non consécutifs (`j >= i + 2`) : l'intersection vaut exactement `max(0, (j - i) × overlap_characters - Σ_{t=i+1}^{j-1} (end_t - start_t))`, où la somme porte sur les longueurs des chunks intermédiaires effectivement produits. Lorsque `overlap_characters == 0`, l'expression se réduit à `max(0, -Σ_{t=i+1}^{j-1} (end_t - start_t))`, et vaut `0` puisque chaque chunk intermédiaire a une longueur strictement positive. Lorsque `overlap_characters > 0`, elle est strictement inférieure à `overlap_characters` : chaque chunk intermédiaire étant non terminal, sa longueur est strictement supérieure à l'overlap déclaré, c'est-à-dire `end_t - start_t > overlap_characters` pour tout `t` tel que `i < t < j`. La somme des longueurs intermédiaires est donc strictement supérieure à `(j - i - 1) × overlap_characters`, d'où il découle que toute intersection non consécutive positive est strictement inférieure à `overlap_characters`. Elle peut être :
  - strictement positive si la somme des longueurs intermédiaires est inférieure à `(j - i) × overlap_characters` ;
  - nulle si la somme des longueurs intermédiaires est supérieure ou égale à `(j - i) × overlap_characters`.
- un raccourcissement par une frontière naturelle est une cause possible d'une intersection non consécutive strictement positive, mais n'est pas une condition nécessaire : l'intersection découle exclusivement des intervalles effectivement produits et de la formule ci-dessus, quelle que soit la raison de ces intervalles ;
- un chunk peut donc intersecter plusieurs chunks postérieurs ; ces intersections décroissent avec l'écart d'indice et, lorsqu'`overlap_characters > 0` et qu'elles sont positives, restent strictement inférieures à `overlap_characters` ;
- aucune intersection non consécutive ne peut être ajoutée, supprimée ou élargie indépendamment des intervalles produits.

Exemple de référence (`overlap_characters = 40`, `max_characters = 42`, aucun chunk raccourci) :

| Chunk | Intervalle |
|---|---|
| 1 | `[0, 42)` |
| 2 | `[2, 44)` |
| 3 | `[4, 46)` |
| 4 | `[6, 48)` |

Les intersections consécutives valent 40. L'intersection des chunks 1 et 3 vaut `2 × 40 - 42 = 38` ; celle des chunks 1 et 4 vaut `3 × 40 - 2 × 42 = 36`. Ces valeurs découlent de la progression contractuelle et ne constituent pas des chevauchements non déclarés.

Est un **chevauchement non déclaré** toute intersection qui ne vérifie pas la formule ci-dessus pour la paire considérée — notamment une intersection consécutive différente de `overlap_characters`, ou, lorsque `overlap_characters > 0`, une intersection non consécutive supérieure ou égale à `overlap_characters`. Lorsque `overlap_characters == 0`, toute intersection non consécutive vaut `0` et est conforme à la formule : aucune intersection non consécutive n'est rejetée dans ce cas.
6.4 Taille et overlap
La longueur de chaque chunk inclut les caractères répétés :

chunk.character_count == chunk.end - chunk.start

Le chevauchement ne doit pas être ajouté après le calcul de taille au point de faire dépasser max_characters.
La limite max_characters constitue une limite absolue pour chaque chunk, que le chevauchement soit activé ou non.

Le chevauchement est pris en compte dès la détermination des intervalles. Il ne peut pas être ajouté après la construction d'un chunk ni provoquer un dépassement de la taille maximale autorisée.

6.5 Politique de couverture
Sans chevauchement, le ChunkSet utilise CoveragePolicy.DISJOINT.

Avec chevauchement explicitement configuré, le ChunkSet utilise CoveragePolicy.DECLARED_OVERLAP.

Cette politique est déterminée par le `ChunkingManager` à partir de la stratégie sélectionnée et de la configuration validée (section 10.3), puis inscrite dans `ChunkSetCandidate.coverage_policy`. La stratégie ne transmet pas cette politique dans `StrategySegmentationResult`, et sa détermination ne dépend ni du nombre de chunks produits ni d'une observation de leurs intervalles.

La couverture globale doit rester complète : l'union des intervalles doit couvrir exactement le texte attendu, sans trou. Les intersections ne sont admises que si elles vérifient la formule générale de la section 6.3 pour la paire considérée : exactement `overlap_characters` entre chunks consécutifs lorsqu'`overlap_characters > 0` (et 0 lorsque `overlap_characters == 0`), et, entre chunks non consécutifs, la valeur donnée par la formule générale, qui est nulle lorsque `overlap_characters == 0` et strictement inférieure à `overlap_characters` lorsqu'elle est positive.

Aucune exception de couverture n'existe. L'union des intervalles est exactement `[0, len(document.text))`, quelle que soit la configuration. La séquence est entièrement déterminée par `start_0 = 0`, `start_(i+1) = end_i - overlap_characters` (section 6.3) et `end_last = len(document.text)`.

Les seules portions représentées plusieurs fois sont celles produites par le chevauchement déclaré. Aucune autre répétition, aucun trou et aucune portion omise ne sont admissibles, y compris lorsqu'une frontière naturelle raccourcit un chunk.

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
- la conformité de toutes les intersections entre chunks non consécutifs à la formule générale de la section 6.3 ;
- l'absence de chevauchement non déclaré, évaluée sur les positions documentaires ;
- l'absence de duplication accidentelle.
Une couverture globale complète ne suffit pas, à elle seule, à démontrer la conformité du chevauchement.
6.6 Dernier chunk
Le traitement du dernier chunk suit strictement la même règle de progression que les chunks précédents.

Lorsque le contenu restant à partir de `start_k` tient dans `max_characters`, le dernier chunk se termine à `len(document.text)` : la limite cible coïncide avec la fin du document et aucune recherche de frontière n'est effectuée.

Le dernier chunk peut être inférieur à la taille cible max_characters, lorsque le contenu restant du document ne permet pas de produire un chunk de taille maximale.

Lorsque `k >= 1`, la progression impose `end_k > end_(k-1)`, donc la longueur du dernier chunk est strictement supérieure à `overlap_characters`. Un dernier chunk de longueur inférieure ou égale à `overlap_characters` ne peut donc se produire que lorsqu'il est l'unique chunk du document (`k == 0`) : aucune progression n'est alors requise et aucune longueur minimale ne s'applique (section 6.3).

Aucun chevauchement artificiel supplémentaire n'est ajouté après la fin du document.

Aucune fusion avec le chunk précédent ni aucun rééquilibrage automatique des tailles ne sont autorisés.

La génération du dernier chunk doit respecter simultanément :
- la limite maximale max_characters ;
- la progression définie en section 6.3, `start_(i+1) = end_i - overlap_characters` ;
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

Des intersections entre chunks non consécutifs peuvent apparaître. Une cause possible est un chunk intermédiaire raccourci par une frontière naturelle ; une autre est la configuration combinée de `max_characters` et `overlap_characters` qui peut conduire à des longueurs intermédiaires suffisamment petites pour que la somme intermédiaire soit inférieure à `(j - i) × overlap_characters`.

Pour deux chunks d'indices `i < j`, l'intersection vaut :

`intersection(i, j) = max(0, (j - i) × overlap_characters - Σ_{t=i+1}^{j-1} (end_t - start_t))`

conformément à la section 6.3. Un chunk peut donc intersecter plusieurs chunks postérieurs. Ces intersections décroissent avec l'écart d'indice et restent toujours strictement inférieures à `overlap_characters` lorsque `overlap_characters > 0` et qu'elles sont positives, alors que l'intersection entre chunks consécutifs vaut exactement `overlap_characters`. Lorsque `overlap_characters == 0`, l'expression se réduit à `0` pour toute paire, y compris pour les paires non consécutives.

Ces intersections sont autorisées uniquement lorsqu'elles sont exactement égales à la valeur donnée par cette formule pour les intervalles effectivement produits. Elles ne doivent jamais provenir d'une modification arbitraire des intervalles. Toute intersection non conforme à la formule est un chevauchement non déclaré.

La validation porte exclusivement sur les positions documentaires des intervalles. Une même portion textuelle peut être représentée dans plus de deux chunks ; en revanche, deux occurrences textuelles identiques situées à des positions documentaires disjointes ne constituent pas un chevauchement et ne doivent jamais être signalées comme tel.

Chaque caractère répété doit pouvoir être identifié à partir des positions des chunks qui le contiennent.

Lorsqu'un seul chunk est produit, aucun chevauchement effectif n'est matérialisé, même si la configuration déclare un overlap positif. Ce chunk peut alors être de longueur inférieure ou égale à `overlap_characters` (section 6.3) : aucune intersection n'existe et aucune progression n'est exigée.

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

| Code | Sévérité | Phase | Producteur | Signification |
|---|---|---|---|---|
| `FIXED_SIZE_BOUNDARY_FALLBACK` | `info` | `boundary_detection` | stratégie Fixed-Size | Coupure à la limite cible faute de frontière préférentielle admissible dans la fenêtre autorisée. |
| `FIXED_SIZE_WORD_SPLIT` | `info` | `boundary_detection` | stratégie Fixed-Size | Coupure de repli effectivement située à l'intérieur d'un mot, au sens de la section 5.4. |
| `FIXED_SIZE_OVERLAP_INVALID` | `error` | `chunk_validation` | `ChunkSetValidator` (validateur commun) | Intersection entre deux chunks consécutifs différente de la valeur d'overlap déclarée. |

La responsabilité est unique pour chaque diagnostic : la stratégie produit les diagnostics de `boundary_detection` ; le validateur commun produit le diagnostic de `chunk_validation`. Aucun diagnostic n'est produit deux fois par les deux composants.

Les diagnostics de `boundary_detection` sont émis avant l'attribution des UUID définitifs : leurs `chunk_ids` valent `()` au sens de la section 10.2 de 07A. `FIXED_SIZE_OVERLAP_INVALID` est émis après la finalisation des identifiants et peut donc les référencer.

Aucun code spécifique `FIXED_SIZE_CHUNK_TOO_LARGE` n'est défini. Le dépassement de taille relève du contrôle commun `chunk_size_limit_respected` et du diagnostic commun `CHUNK_SIZE_LIMIT_EXCEEDED` (07A, section 10.7) : un code spécifique en dupliquerait la signification.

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

Pour un dépassement de taille (`CHUNK_SIZE_LIMIT_EXCEEDED`), les détails doivent permettre d'identifier `max_characters` et la longueur effectivement constatée.

Les diagnostics de frontière doivent permettre de localiser la décision de coupure et d'en connaître la raison, sans exposer inutilement le contenu documentaire.

9.3 Réutilisation des diagnostics communs

Fixed-Size ne redéfinit pas les diagnostics déjà disponibles dans 07A.

Les situations suivantes utilisent les codes communs correspondants :

- couverture incomplète : `TEXT_COVERAGE_GAP` ;
- candidat vide : `EMPTY_CHUNK` ;
- bornes invalides : `INVALID_CHUNK_BOUNDARIES` ;
- contenu différent de la tranche documentaire : `CHUNK_CONTENT_MISMATCH` ;
- référence documentaire invalide : `CHUNK_REFERENCE_INVALID` ;
- violation de l'ordre documentaire : `DOCUMENT_ORDER_VIOLATION` ;
- dépassement de la taille maximale : `CHUNK_SIZE_LIMIT_EXCEEDED`.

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

1. validation commune de l'entrée documentaire et de la configuration ;
2. résolution de la stratégie explicitement sélectionnée ; une stratégie inconnue, non enregistrée ou indisponible échoue à cette étape ;
3. validation des paramètres spécifiques à la stratégie résolue ;
4. exécution de la stratégie et production des candidats ;
5. conservation des diagnostics produits ;
6. calcul des empreintes documentaires par `FingerprintBuilder` ;
7. attribution des UUID et ordinals par le manager ;
8. détermination de la politique de couverture effective ;
9. construction du `ChunkSetCandidate` ;
10. validation finale par `ChunkSetValidator` ;
11. construction du `ChunkSet` public uniquement si le rapport est valide.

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
- la conformité de toutes les intersections entre chunks non consécutifs à la formule générale de la section 6.3 ; pour `overlap_characters == 0`, cette formule se réduit à `0` pour toute paire non consécutive, ce qui est cohérent avec la partition de la couverture sans overlap ;
- l'absence de chevauchement non déclaré, évaluée sur les positions documentaires ;
- le respect de `max_characters` pour chaque chunk ;
- l'intégrité des contenus, positions, spans et références.

**Conditions de réussite des contrôles de couverture :**

- `full_text_coverage` : l'union des intervalles est exactement `[0, N)` ; aucune position n'est omise ; le contrôle est applicable aux deux politiques.
- `declared_overlap_exact` : pour chaque paire consécutive `(i, i+1)` effectivement produite, `end_i - start_(i+1) == overlap_characters`. Le contrôle réussit par vacuité lorsqu'un unique chunk est produit. Il échoue dès qu'une paire consécutive présente une intersection différente de la valeur déclarée.
- `no_undeclared_overlap` : pour toute paire `i < j`, l'intersection mesurée sur les positions documentaires vaut exactement `max(0, (j - i) × overlap_characters - Σ_{t=i+1}^{j-1} (end_t - start_t))` ; le contrôle réussit si cette égalité est vérifiée pour chaque paire. Il échoue notamment pour une intersection consécutive différente de `overlap_characters` et pour une intersection non consécutive dont la valeur diffère de la formule. Lorsque `overlap_characters == 0`, l'expression se réduit à `0` pour toute paire, y compris pour les paires non consécutives. Il porte exclusivement sur les positions, jamais sur une comparaison des contenus textuels.

Les contrôles propres à `DISJOINT`, notamment l'exigence d'absence totale de chevauchement, ne doivent pas être appliqués comme des contraintes à `DECLARED_OVERLAP`.

Le contrat commun 07A (version 0.4, sections 11.12 et 11.13) précise l'applicabilité des contrôles selon la politique de couverture et définit les contrôles spécifiques nécessaires, notamment :

- `declared_overlap_exact` ;
- `no_undeclared_overlap`.

Le contrôle `full_text_coverage` reste applicable aux deux politiques. Les contrôles `chunk_ranges_disjoint` et `no_text_duplication` ne s'appliquent qu'à `DISJOINT`. Les contrôles non applicables à la politique du candidat ne sont ni exécutés ni déclarés dans le rapport de validation.

Cette extension du validateur préserve les contrôles et les comportements existants de `DISJOINT` : elle ne les affaiblit pas et ne modifie pas leur signification.

Un rapport invalide provoque une `ChunkSetValidationError`. Aucun `ChunkSet` partiel ou invalide ne peut être retourné.

10.5 Sélection de stratégie

La sélection de `fixed_size` doit être explicite et effectuée par le mécanisme de sélection du `ChunkingManager` défini dans le contrat commun.

Le manager ne doit jamais sélectionner Fixed-Size par déduction de la configuration, par présence d'un paramètre ou par repli automatique.

Une stratégie inconnue, non enregistrée ou indisponible déclenche une erreur explicite conformément au mécanisme commun.

Aucun fallback silencieux vers `structure_aware` ou vers une autre stratégie n'est autorisé.

Le contrat commun 07A (version 0.4, section 11.3) définit ce mécanisme : `ChunkingManager.chunk(document, *, configuration, strategy_name="structure_aware")`. Le nom de la stratégie est explicite, `structure_aware` reste la sélection par défaut, le manager possède le mécanisme de résolution des stratégies enregistrées, et une stratégie inconnue, non enregistrée ou indisponible produit une erreur explicite sans repli. Le protocole `ChunkingStrategy.segment()` n'est pas modifié.

La sélection est indépendante de `ChunkingConfiguration` : aucun paramètre de configuration ne désigne une stratégie, et aucune stratégie n'est déduite du contenu ou des métadonnées documentaires.

L'intégration publique de Fixed-Size reste conditionnée à la validation de 07A version 0.4.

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
- les paramètres de frontières préférentielles retenus en section 4.2, à savoir `boundary_preference` et `boundary_search_window`.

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

Le validateur commun prend en charge les deux politiques de couverture, conformément à 07A version 0.4 (sections 11.12 et 11.13).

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

Le contrat commun 07A (version 0.4, section 11.3) définit l'extension nécessaire de son interface publique, tout en conservant le protocole commun `ChunkingStrategy.segment()` sans modification : paramètre `strategy_name`, valeur par défaut `structure_aware`, résolution explicite des stratégies enregistrées et erreur explicite sans fallback.

Cette extension ne crée pas de dépendance entre la stratégie Fixed-Size et les mécanismes internes de Structure-aware.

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

- `boundary_preference` est obligatoire pour `fixed_size` ; `None` est rejeté ;
- seules les quatre valeurs `paragraph`, `sentence`, `strong_punctuation`, `whitespace` sont acceptées ;
- `boundary_search_window` est obligatoire, de type `int` strict et `>= 0` ;
- une valeur de `boundary_search_window` supérieure ou égale à `max_characters` est acceptée et n'étend pas la recherche au-delà de la borne inférieure de la section 5.3 ;
- aucune valeur inconnue ou invalide n'est acceptée.

**Validation normative :**

- les règles de la section 4.3 sont vérifiées pour chacun des trois paramètres entiers : `bool`, `float` (y compris `1000.0`), `str` (y compris `"1000"`) et `None` sont rejetés ;
- l'absence de l'un des trois paramètres propres à Fixed-Size est rejetée lorsque `fixed_size` est sélectionnée ;
- aucune valeur n'est convertie ni corrigée avant validation.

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
- respect exclusif du type sélectionné par `boundary_preference`, sans repli vers un autre type ;
- frontière exactement à la limite de taille ;
- frontière située avant la limite ;
- position de frontière postérieure à la limite cible : elle ne doit jamais être retenue ;
- frontière située hors de la fenêtre de recherche ;
- position de frontière qui produirait un chunk de longueur inférieure ou égale à `overlap_characters` : non admissible ;
- plusieurs frontières admissibles dans la fenêtre : la plus proche de la limite cible est retenue ;
- coupure dans un mot lorsque nécessaire et autorisée ;
- ponctuation multilingue ;
- espaces, tabulations et séparateurs en bordure ;
- mots plus longs que la taille maximale ;
- comportement déterministe lorsque plusieurs frontières sont admissibles ;
- respect strict de la taille maximale ;
- absence de recherche de frontière lorsque la limite cible atteint la fin du document ;
- absence de recherche en dehors de la fenêtre configurée.

Lorsque la coupure exacte est retenue faute de frontière préférentielle admissible, vérifier le diagnostic `FIXED_SIZE_BOUNDARY_FALLBACK`.

Lorsque la coupure intervient à l'intérieur d'un mot, vérifier le diagnostic `FIXED_SIZE_WORD_SPLIT`, conformément aux conditions définies aux sections 5.4 et 9.2.

Aucun test ne doit accepter une frontière provoquant un dépassement de `max_characters`.

13.5 Tests de couverture et d'overlap

Les tests doivent vérifier les règles de couverture définies dans les sections 6 et 8.

**Sans overlap :**

- couverture complète du texte ;
- premier chunk commençant à zéro ;
- dernier chunk se terminant à `len(document.text)` ;
- chaque chunk suivant commençant exactement à la fin du précédent (`start_(i+1) == end_i`), y compris lorsqu'une frontière naturelle raccourcit un chunk ;
- absence de trou ;
- absence de chevauchement ;
- absence de duplication accidentelle ;
- politique `CoveragePolicy.DISJOINT`.

**Avec overlap :**

- couverture complète du texte ;
- absence de trou entre les chunks ;
- intersection exacte entre chaque paire de chunks consécutifs ;
- respect de la formule de progression `start_(i+1) == end_i - overlap_characters`, calculée sur la fin réellement produite et non sur un pas fixe ;
- correspondance exacte entre l'intersection et `overlap_characters` à chaque paire, y compris après un chunk raccourci par une frontière naturelle ;
- absence de trou consécutif à une frontière naturelle ;
- absence de chevauchement non déclaré ;
- cohérence des intersections entre chunks non consécutifs avec les intervalles effectivement calculés, notamment lorsqu'un chunk est plus court que `2 × overlap_characters` ;
- absence de duplication autre que celle résultant des intervalles déclarés ;
- dernier chunk correctement terminé à la fin du document ;
- dernier chunk éventuellement plus court que `max_characters` ;
- absence d'overlap artificiel après la fin du document ;
- politique `CoveragePolicy.DECLARED_OVERLAP`.

Les tests doivent couvrir plusieurs configurations d'overlap, notamment celles où les intervalles peuvent mathématiquement produire des intersections entre chunks non consécutifs.

Ces intersections ne sont pas considérées comme invalides lorsqu'elles résultent exactement de la règle de segmentation définie à la section 6.

**Intersections non consécutives :**

- séquence de quatre chunks produisant une intersection strictement positive et strictement inférieure à `overlap_characters` pour la paire `(1, 3)` — par exemple `overlap_characters = 40`, `max_characters = 42` et intervalles `[0, 42)`, `[2, 44)`, `[4, 46)`, `[6, 48)` : intersection de 38 entre les chunks 1 et 3, de 36 entre les chunks 1 et 4 ;
- intersection non consécutive nulle lorsque les chunks intermédiaires ne sont pas raccourcis ;
- chunk intersectant trois chunks postérieurs ou plus, avec des valeurs strictement décroissantes lorsqu'elles sont positives — ces valeurs restent strictement inférieures à `overlap_characters` lorsque `overlap_characters > 0` ;
- rejet d'une intersection non consécutive supérieure ou égale à `overlap_characters` lorsque `overlap_characters > 0`, qualifiée de chevauchement non déclaré ; pour `overlap_characters == 0`, toute intersection non consécutive vaut `0` et est conforme à la formule, aucune intersection non consécutive n'est alors rejetée ;
- distinction entre une répétition de contenu à deux positions documentaires différentes et un chevauchement d'intervalles : deux textes identiques à des positions disjointes ne produisent aucune erreur de chevauchement.

**Cas particuliers :**

- document produisant un seul chunk avec overlap nul ;
- document produisant un seul chunk avec overlap positif ;
- document de longueur inférieure ou égale à `overlap_characters` avec `overlap_characters > 0` : un unique chunk `[0, N)` est produit, valide, sans chevauchement effectif — par exemple `max_characters = 100`, `overlap_characters = 40`, `N = 20` ;
- chunk non terminal de longueur inférieure ou égale à `overlap_characters` : toujours rejeté, aucune exception ne s'applique ;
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

Le mécanisme de sélection explicite est défini dans 07A version 0.4 (section 11.3) ; les tests correspondants peuvent s'y référer.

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

Les dépendances D1 et D2 identifiées en section 16.2 — sélection explicite des stratégies et validation de `DECLARED_OVERLAP` — sont résolues dans 07A version 0.4. L'acceptation finale de Fixed-Size reste conditionnée à la validation de 07A version 0.4 et de la présente version 0.4.

Aucune implémentation ne peut être considérée comme conforme tant que ces validations ne sont pas acquises.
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

Ce mécanisme de sélection est défini dans 07A version 0.4 (section 11.3). Sa disponibilité opérationnelle reste soumise à la validation de cette version et à l'implémentation effective des stratégies concernées : une stratégie décrite par un contrat validé mais non enregistrée ou non implémentée reste indisponible, et sa demande échoue explicitement.
15. Périmètre d'implémentation, livrables et clôture

15.1 Intervention autorisée

L'implémentation de Fixed-Size ne peut commencer qu'après :

- validation formelle du présent contrat 07B ;
- validation des adaptations du contrat commun 07A version 0.4, qui résolvent D1 et D2 (section 16.2) ;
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

Les adaptations du contrat commun 07A nécessaires à la sélection des stratégies et à la validation de `DECLARED_OVERLAP` ont été traitées dans le chantier documentaire distinct de 07A version 0.4.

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
être considéré comme une preuve de conformité. Le rapport final doit distinguer explicitement les vérifications exécutées de celles qui restent à réaliser.

16. Traitement de la matrice d'audit et points ouverts

16.1 Décisions d'arbitrage retenues

| ID | Statut du constat | Priorité MVP | Décision retenue |
|---|---|---|---|
| A01 | CONFIRMÉ | BLOQUANT | La progression est calculée depuis la fin réellement produite : `start_(i+1) = end_i - overlap_characters`. Aucun pas fixe théorique ne subsiste et le pas réel devient une valeur dérivée (section 6.3). |
| A02 | PARTIELLEMENT CONFIRMÉ | BLOQUANT | La couverture est un invariant global unique : `start_0 == 0`, `end_last == N`, aucune exception, aucun trou, y compris lorsqu'une frontière naturelle raccourcit un chunk (sections 6.3, 6.5, 8.2, 8.3). |
| A03 | CONFIRMÉ | BLOQUANT | La détection des frontières est lexicale, fermée et déterministe ; une seule position est retenue, la plus proche de la limite cible parmi les positions admissibles ; le type sélectionné ne se replie jamais vers un autre (sections 5.2, 5.3). |
| A04 | CONFIRMÉ | IMPORTANT | Le mot est défini par l'absence de séparateur de part et d'autre de la position ; `FIXED_SIZE_WORD_SPLIT` n'est émis que pour une coupure de repli effectivement située dans un mot (section 5.4). |
| A05 | NON CONFIRMÉ | — | Déjà couvert par les sections 2.3, 7.5 et 8.4. Une phrase de synthèse a été ajoutée en section 2.3 : toutes les positions de segmentation sont normalisées, `source_start`/`source_end` ne sont jamais utilisés. |
| A06 | CONFIRMÉ | IMPORTANT | Chaque diagnostic a un producteur unique : la stratégie pour `boundary_detection`, le validateur commun pour `chunk_validation`. `FIXED_SIZE_CHUNK_TOO_LARGE` est supprimé au profit du code commun `CHUNK_SIZE_LIMIT_EXCEEDED` (sections 9.2, 9.3). |
| A07 | CONFIRMÉ | BLOQUANT | Les quatre paramètres sont obligatoires pour `fixed_size`, sans valeur par défaut. Au niveau du modèle commun, les trois paramètres propres à Fixed-Size restent facultatifs (`None`) et sont rejetés s'ils sont absents lorsque `fixed_size` est sélectionnée (section 4.2). |
| A08 | CONFIRMÉ | IMPORTANT | Les règles de validation sont centralisées en section 4.3 et s'appliquent identiquement à tous les paramètres entiers ; `bool`, `float`, `str`, `None` et les types numériques dérivés sont rejetés. |
| A09 | CONFIRMÉ | IMPORTANT | Une valeur de `boundary_search_window` supérieure à `max_characters` est acceptée : la fenêtre effective est bornée par `start_i + overlap_characters + 1` et par la limite cible, sans erreur (sections 4.2, 5.3). |
| A10 | CONFIRMÉ | BLOQUANT | Le contrat commun 07A ne permet ni la sélection explicite d'une stratégie ni la validation de `declared_overlap`. Les deux adaptations minimales nécessaires sont identifiées en section 16.2 ; elles ne sont pas décidées ici. |
| A11 | CONFIRMÉ | IMPORTANT | Les tests de la section 13 sont alignés sur les décisions ci-dessus : progression réelle, type de frontière unique, frontière postérieure à la limite, paramètres obligatoires, fenêtre non bornée supérieurement. |
| A12 | CONFIRMÉ | BLOQUANT | Le statut `VALIDATED` ne correspondait pas à l'état réel du document. Le statut devient `EN REVUE — dépendance 07A ouverte` et la version passe à 0.2. |

Arbitrage de cohérence hors matrice : la section 5.6 ne définit plus une seconde source de frontière. La position de coupure ne dépend que de `boundary_preference`, `boundary_search_window` et `max_characters` (sections 5.2 et 5.3). L'usage de frontières structurelles comme critère de coupure est reporté à une version ultérieure, car il introduirait un départage non défini entre deux sources de frontière et compromettrait le déterminisme exigé par le MVP.

16.2 Dépendances D1 et D2 — résolues par 07A version 0.4

Deux adaptations de 07A étaient nécessaires pour rendre Fixed-Size intégrable publiquement. Elles sont désormais définies dans 07A version 0.4, dont la validation formelle reste requise. Les décisions A01 à A12 ne sont pas rouvertes.

**D1 — Sélection explicite de la stratégie.**

- Situation initiale : 07A exposait `ChunkingManager.chunk(document, *, configuration)` (section 11.3) et fixait `structure_aware` comme seule stratégie disponible (section 14.7). Aucun mécanisme ne permettait de demander `fixed_size`.
- Résolution retenue dans 07A version 0.4 : interface `chunk(document, *, configuration, strategy_name="structure_aware")`, `structure_aware` par défaut, résolution explicite des stratégies enregistrées par le manager, erreur explicite `UnknownChunkingStrategyError` pour une stratégie inconnue, non enregistrée ou indisponible, aucun fallback. Le protocole `ChunkingStrategy.segment(document, configuration)` reste inchangé. La stratégie est résolue avant la validation de ses paramètres spécifiques, la validation commune du document restant obligatoire (§11.3, §11.14, §14.7).
- État : résolu dans 07A version 0.4 ; la validation formelle de 07A 0.4 reste requise avant implémentation.

**D2 — Validation de `declared_overlap`.**

- Situation initiale : 07A définissait `CoveragePolicy.declared_overlap` sans en autoriser l'usage (section 8.6) et le `ChunkSetValidator` ne contrôlait que `disjoint` (sections 11.12, 11.13).
- Résolution retenue dans 07A version 0.4 : `declared_overlap` est autorisé pour les stratégies dont le contrat est validé ; la politique est déterminée par le manager à partir de la stratégie et de la configuration validée (tableau de la section 10.3) ; le validateur applique des contrôles conditionnels — `full_text_coverage` obligatoire dans les deux politiques, `chunk_ranges_disjoint` et `no_text_duplication` en `disjoint` uniquement, `declared_overlap_exact` et `no_undeclared_overlap` en `declared_overlap` uniquement — et les contrôles non applicables ne figurent pas dans le rapport (§8.6, §11.12, §11.13).
- Contrainte respectée : aucun contrôle de `disjoint` n'est affaibli ; il reste strictement identique, y compris pour Structure-aware.
- État : résolu dans 07A version 0.4 ; la validation formelle de 07A 0.4 reste requise avant implémentation.

Les deux dépendances étant résolues, le statut de 07B reste `EN REVUE` jusqu'à la validation formelle de 07A version 0.4 et de la présente version 0.4. La section 15.1 continue de s'appliquer : l'implémentation ne peut pas démarrer avant cette validation.
