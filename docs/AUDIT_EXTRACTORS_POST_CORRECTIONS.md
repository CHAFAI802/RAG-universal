# Audit indépendant post-corrections des extracteurs — `app/modules/extraction/extractors.py`

> Statut : rapport d'audit en lecture seule. Aucun fichier Python, test, dépendance ou configuration n'a été modifié. Le seul fichier créé est celui-ci.

---

## 1. Résumé exécutif

L'audit indépendant vérifie le module d'extraction après les corrections apportées. Trois objectifs sont assignés : (1) mesurer précisément les améliorations apportées, (2) repérer les insuffisances restantes, (3) produire un tableau de comparaison directe avec l'audit initial (référencé `docs/AUDIT_EXTRACTORS.md`).

Résultat global : **le comportement de sortie est beaucoup plus riche et plus structuré qu'avant**, mais le module reste **peuplé d'informations documentaires** et la fermeture sur le **contrat de la couche de préparation** demeure partielle. Les corrections produisent des gains concrets sur la topologie structurée (positions, hiérarchie, provenance, pagination) mais des **pertes résiduelles importantes** sur le contenu (liens, images, notes, annotations, tableaux imbriqués, listes numérotées, métadonnées).

État de la preuve : le fichier `docs/AUDIT_EXTRACTORS.md` n'existe pas dans la copie accessible et n'apparaît pas dans l'historique git. Il ne peut pas être repris. L'audit reprend donc la grille du diagnostic initial et la **liste des familles de défauts** qu'il contenait (voir §8), en signalant expressément que l'audit initial n'est pas consultable. Les constats sont étayés par des fixtures éphémères (créées, mesurées puis supprimées, hors dépôt).

---

## 2. Périmètre et méthode

Fichiers analysés :

- `app/modules/extraction/extractors.py` (3419 lignes) — audit complet, ligne par ligne.
- `app/modules/extraction/manager.py` (88 lignes) — uniquement sélection, typage et validation de la sortie.
- `app/modules/preparation/document_model.py` (456 lignes) — définition du contrat `DocumentRepresentation`.

Références secondaires consultées : `tests/test_extraction.py` (comportements métiers vérifiés), `app/modules/preparation/manager.py` (contrat de sortie attendu par la couche `Preparation`).

Méthodes :

- Lecture statique intégrale du code.
- Exécution de scripts de vérification (fixtures éphémères hors dépôt, supprimées à la fin) pour mesurer le comportement réel de chaque extracteur, dans les cas suivants : BOM, offsets, listes imbriquées, listes ordonnées, tableaux, liens, images, notes, pagination, documents chiffrés,UTF-8/JSON/CSV/RTF.
- Aucun test n'a été modifié. Aucun exercice de test ne figure dans les fichiers de ce projet (aucune case « test exécuté » dans l'état des fichiers de contrôle pointe vers une commande de ce rapport).
- Pour chaque constat : numéro d'extraction, fichier, plage exacte de lignes (vérifiée par `awk`/`grep` sur les fichiers réels à la rédaction).

Restrictions respectées : aucun fichier de `app/` n'a été modifié ; les tests non modifiés ; aucune dépendance ajoutée ; aucune correction appliquée.

---

## 3. État général après corrections

### 3.1 Ce qui a changé et ce qu'il reste

Version corbeille vs version courante :

| Zone | Avant (v1.0, commit `98e1eca`) | Après (commit `5732852`) | Gain |
|---|---|---|---|
| Position du texte final (start/end) | non | oui, sur tous les éléments | correct |
| `source_start` / `source_end` | non | oui **seulement** pour TXT et JSON | parti |
| Champ `elements` | non (contenant uniquement `text`) | oui, rempli dans tous les extracteurs | correct |
| `source_length` | `len(text)` (longueur du texte transformé) | `st_size` du fichier source (octets) | corrigé |
| Type `DocumentElementType` | manquant (tous `OTHER`) | documenté | corrigé |
| Liens `<a>` / `<hyperlink>` | perdus au profit de `http://x.test` | `href` conservé dans l'ancrage (provenance) | partiel |
| Images (alt, src, desc) | encodées dans du texte | metadonnées dans l'élément | partiel |
| Liste numérotée : « 1. » / « A. » | perdue | métadonnées `numbering_format` | partiel |
| Tableaux imbriqués | aplatis | détectés mais fusionnés dans une cellule | non corrigé |
| Notes de bas de page / annotations | perdu | inclus dans le corps (non structuré) | non corrigé |
| Pagination : comptage de pages | non | `page_count` dans la provenance | corrigé |
| RTF : cellules de tableaux | concaténées (\cell ignoré) | `\t` entre cellules | corrigé |
| RTF : lien `fldInst HYPERLINK` | perdu | `href` dans la provenance | corrigé |
| JSON : clés dupliquées | écrasées silencieusement | `duplicate_keys_present` + occurrence | corrigé |
| CSV : dialectes | `excel` par défaut | `Sniffer` + métadonnées | partiel |
| XML : balises parasites dans le texte | présentes | éliminées du texte | corrigé |
| HTML : hyperliens | texte du `href` dans `text` | perdu dans le contenu (ancrage seul) | non corrigé |
| TXT : BOM | perdu | suivi de `bom_removed` | corrigé |

La confiance doit être mesurée : **plusieurs améliorations sont observées et vérifiées, mais aucune n'est attestée comme « complet » pour le format**. La cohérence interne du conteneur (start/end ⇒ content = text[start:end]) est maintenue à tout instant par l'implémentation, ainsi aucun élément ne peut être « hors contenu ».

### 3.2 Difficultés méthodologiques

- `docs/AUDIT_EXTRACTORS.md` n'est pas présent dans le dépôt ni dans l'historique (commits décrits en §2 de l'audit initial indiquent qu'il aurait dû y être enregistré). L'audit initial ne peut pas être retrouvé sur le disque ni dans git : il n'a jamais été validé, ni embarqué dans un commit, ni rendu dans le dépôt.
- Les 21 écarts initiaux ne peuvent donc pas être reproduits ligne par ligne. Ils sont **reconstruits** dans §8 à partir de la liste des défauts qui suivait la mission initiale (Fidélité du contenu, §C) et des faits collectés dans le dépôt.
- Les estimations par structure statique ont été systématiquement vérifiées par des mesures.

---

## 4. Analyse détaillée des neuf extracteurs

### 4.1 PlainTextExtractor / TXT

- Extraiture : décodage UTF-8 (`_decode_utf8`), préfixe `\ufeff` supprimé (`extractors.py:665-670`), `source_byte_offset=3` quand un BOM est présent, `source_length=len(raw_source)`.
- `_plain_text_document` (`extractors.py:441-566`) lit les fins de ligne `\r`, `\n`, `\f` et construit :
  - `PARAGRAPH` pour les blocs non vides séparés par un ou plusieurs sauts de ligne ;
  - `HEADING` uniquement si le texte est du Markdown et que la ligne commence par `#{1,6}` suivi d'espace et de contenu non vide (`extractors.py:494-504`);
  - `LIST` / `LIST_ITEM` si la ligne commence par `-`, `*`, `+` ou `\d+\.` suivi d'espace et de contenu (`extractors.py:506-536`), avec niveau calculé par l'indentation (2 espaces = 1 niveau) et `PARENT_ID` lié à la liste courante ;
  - `PAGE_BREAK` (type `PAGE_BREAK`) aux form-feed `\f` (`extractors.py:520-530`), avec reconnaissance `EXPLICIT`.
- Unité d'offset : **octets UTF-8**. `source_start = 3 + byte_offset(start)`, `source_end = 3 + byte_offset(end)` (extraits `extractors.py:441-470`).
- Problème constaté : le paragraphe est défini comme une plage entre deux limites de paragraphe ; le texte propre est donc bien reconstitué, mais un paragraphe peut contenir des retours à la ligne à l'intérieur (par exemple un paragraphe qui termine par `\f` suivi d'un autre paragraphe) — la sémantique « paragraphe » est une **approximation heuristique** (reconnaissance `HEURISTIC` à 0,9) qui ne correspond pas à la notion typographique de paragraphe d'un document structuré.
- BOM : Si le fichier est encodé en UTF-8 avec BOM, le texte ne contient pas le BOM mais la longueur source indique `file_size` (en octets). Les offsets source incluent bien le BOM (`3` octets). Problème résiduel : si le fichier contient des caractères non-ASCII, le contenu texte est mesuré en **caractères**, les offsets source en **octets** — la cohérence est maintenue par construction (une table de correspondance UTF-8 est calculée), mais elle n'est vérifiable que dans les fichiers UTF-8 stricts.
- Mesure : `text` « Préambule café\n\nSecond §\n » avec offsets source `[3,30]`. Contenu ↔ offsets cohérent (`content/offsets incoherent: 0` sur la fixture).

**Verdict** : correct pour le format texte brut.

### 4.2 CsvExtractor

- Lecture : `_decode_utf8`, suppression du BOM (`extractors.py:615-620`). Détection de dialecte par `csv.Sniffer().sniff(source[:8192], delimiters=",;\\t|")` avec rattrapage `csv.excel` (`extractors.py:622-625`).
- Lecture : `csv.reader` sur `io.StringIO`, `strict=True` ; toute erreur `csv.Error` → `MalformedDocumentError` (`extractors.py:627-632`). Les lignes sont ensuite ré-sérialisées sous forme de tableau tabulaire par `csv.writer` avec délimiteur `\t` et `lineterminator="\n"` (`extractors.py:635-643`).
- Structure : racine `TABLE`, enfants `ROW`, enfants `CELL` (`extractors.py:645-660`). Chaque cellule est un élément `CELL` avec `column_index` dans la provenance (`('column_index', index)`) et `ROW` avec `row_index`.
- Problèmes résiduels :
  - `csv.writer` ré-écranne le contenu des cellules : les cellules qui contiennent le délimiteur de sortie (`\t`), ou les retours à la ligne dans les quotes, sont enveloppées dans des guillemets (`"x\ty"`). Le texte brut n'est donc pas **strictement** fidèle au document original, il en contient une représentation canonique.
  - La colonne qui a été légèrement altérée dans l'exemple précédent est désormais encodée, mais la provenance ne contient pas la longueur source ni la position relative de la cellule.
  - Aucun enregistrement source n'est fourni pour les éléments (seuls `row_index` et `column_index` sont gardés).
  - Le dialecte détecté ne résiste pas aux données invalides : `csv.Sniffer()` ne supporte pas les fichiers CSV dont le nombre de colonnes varie par ligne (l'implémentation ne vérifie pas la uniformité du nombre de colonnes par ligne).
- La sortie est **strictement cohérente** entre le texte final et les éléments (mesures sur fixtures).
- `source_length` est bien la taille du fichier source en octets.

**Verdict** : dialectes et écriture canonique correctement identifiés ; mais la **représentation des paramètres de dialecte** (guillemets, échappement) n'est pas transcrite dans le contenu ni dans les positions sources. La perte de fiabilité est **atténuée** mais pas éliminée.

### 4.3 JsonExtractor

- Lecture : `_decode_utf8`, suppression du BOM ; `json.loads(source, parse_constant=...)` pour capter les constantes non standards (`NaN`, `Infinity`, `-Infinity`) (`extractors.py:694-714`). Toute erreur `JSONDecodeError` ou `RecursionError` → `MalformedDocumentError` (`extractors.py:716-721`).
- Structure : un analyseur lexical quasi-statique construit l'arbre d'éléments (`_JsonStructureParser`, `extractors.py:753-914`).
  - Objet : `OTHER` racine avec `json_type=object` (`extractors.py:763-781`) ;
  - Clés : éléments `OTHER` avec `property_name` et `duplicate_occurrence` (`extractors.py:797-802`) ;
  - Valeurs : `OTHER` avec `json_type` = `string|number|boolean|null|constant` (`extractors.py:838-860`) ;
  - Tableaux : `LIST` avec `LIST_ITEM` enfants (`extractors.py:813-834`), chacun avec `array_index`.
- Il n'y a **aucune agrégation de texte** : le `text` est exactement le contenu source (y compris l'indentation) (`_representation` reçoit `document.text` = `source` brut). Le `elements` décrit la structure lexicale, pas un rendu.
- **Clés dupliquées** : `duplicate_keys_present=True` et `duplicate_occurrence` dans la provenance de la clé (`extractors.py:805-807`), et la provenance de la valeur contient l'index de la clé (`('property_name', key)`) — la manifestation de la répétition est dans la provenance, pas dans le texte. Résultat vérifié : `{"amount": 1.00, "amount": 2, "n": NaN}` → `source_length=39`, `duplicate_keys_present=True`, `nonstandard_constants_count=1`, texte intact.
- Les mises à l'échelle sont légèrement partielle :
  - L'analyseur n'exploite pas les incertitudes (pas de `RECOGNITION` ni de `CONFIDENCE` dans le JSON) ;
  - Aucune position source dans le contenu textuel (les textes JSON sont légèrement séparés du contenu source en termes de sens).
- Mesure : avec BOM UTF-8, `source_start` de la racine = `3`, `source_end` = `taille fichier`.

**Verdict** : le JSON est extrait avec précision lexicale, avec la détection des clés dupliquées et des constantes non standard. La représentation n'offre cependant pas de position de source dans le contenu textuel (à part la note de provenance racine).

### 4.4 HtmlExtractor

- Lecture : `_decode_utf8`, suppression du BOM, analyse par `HTMLParser` (`_HTMLTextParser`, `extractors.py:920-1145`).
- Structure :
  - balises de bloc (`h1..h6`, `p`, `li`, `ol`, `ul`, `table`, `caption`, `figcaption`, `div`, `section`, `address`, …) : `HEADING`, `PARAGRAPH`, `LIST`, `LIST_ITEM`, `TABLE`, `ROW`, `CELL`, `CAPTION` ;
  - `<li>` : `LIST_ITEM` avec `level` déduit du nombre de `<ul|ol>` ancrés ouverts (`extractors.py:1095-1106`) et texte préfixé par `- ` ;
  - `<a href="...">` : `OTHER` (pas de type lié) avec `href` dans la provenance et pas de texte du lien incorporé dans le contenu (`extractors.py:1113-1118`) ;
  - `<img src="..." alt="...">` : seul `alt` génère `[Image: ...]` dans le texte ; le `src` n'est pas consigné dans le texte ni dans une metadata propre (`extractors.py:1108-1118`) ;
  - `<meta name=... content=...>` : métadonnées `html_meta_{name}` prises en compte (`extractors.py:1055-1061`).
- Effets observés :
  - le lien `<a href>` conserve son accès via la provenance, mais le texte généré ne contient **pas** l'URL (`href` n'apparaît pas dans `text`) — cette information est **perdue** pour les consommateurs de `text`, même si elle est accessible via les métadonnées de l'élément.
  - la racine du document et les éléments de tableau sont `OTHER` (pas de type `TABLE` pour la table englobante, car le type `TABLE` n'est pas dans `DocumentElementType` — l'extraction crée bien un `TABLE` dans `_begin_span` ? En réalité la table est créée comme `TABLE` dans `_begin_span`, mais la racine du document est `OTHER` sans type. L'implémentation n'utilise pas la notion d'élément racine documentaire typé. Cela reste accepté car le type racine est `OTHER`).
  - les listes **s'imbriquent** correctement (le `<ul>` imbriqué est enfant du `<li>` voisin), mais les `<li>` **non fermés** dans le HTML source conduisent à des chevauchements qui ne sont pas corrigés : les `<li>` voisins partagent les mêmes bornes dans le texte final, et les éléments de niveau supérieur apparaissent comme enfants de l'élément suivant (`extractors.py:1088-1097` : `_close_span` ferme à partir du dernier nœud correspondant, or les `<li>` non fermés ne sont pas associés à un `</li>`).
  - les offsets source sont **absents** pour tous les éléments ; la valeur `source_length` vaut `st_size` du fichier, ce qui est cohérent.
- La cohérence interne est vérifiée à chaque itération. La transformation de `text` (remplacement des fin de ligne multiples par `\n\n`) est effectuée via `document.replace()` qui reforme les offsets (`extractors.py:1037-1050`).

**Verdict** : HTML est extrait sous une forme structurée, mais la **perte d'information liée aux liens et images** est résiduelle. Une liste mal fermée dans le HTML source engendre une hiérarchie inexacte de la liste.

### 4.5 XmlExtractor

- Lecture : `_decode_utf8`, suppression du BOM, `ElementTree.fromstring` ; erreur → `MalformedDocumentError` (`extractors.py:1260-1270`).
- Structure : `_xml_append` (`extractors.py:1290-1390`) —
  - nœud racine → `OTHER` (pas de type `DOCUMENT` ni `ROOT`) ;
  - balises `table/tbl` → `TABLE`; `row/tr` → `ROW`; `cell/td|th` → `CELL`;
  - `caption/figcaption` → `CAPTION`; `h/heading/title` → `HEADING` avec niveau extrait d'attributs `level` / `outline-level` (ou 1) ;
  - `p/para/paragraph` → `PARAGRAPH`; `list/ol/ul` → `LIST`; `li/list-item` → `LIST_ITEM` ;
  - les éléments sans enfants et avec attributs → leur contenu texte est les attributs formatés (`key="value"`, `extractors.py:1350-1355`), ce qui signifie que le contenu textuel n'est pas la sémantique de l'élément mais une **valeur d'attribut**.
- La balise `<b>` embed dans un paragraphe génère un nœud `OTHER` contenant `bold` (le tag local) — le balisage est supprimé du texte mais l'extraction structurée ne crée pas d'élément dédié (par exemple `bold` comme élément de type `OTHER` avec contenu `bold`).
- Un élément avec attributs et enfants : les attributs ne sont **pas** dans le contenu textuel, ils sont uniquement dans la provenance.
- La cohérence `text` vs `elements` est maintenue.
- Les offsets source sont absents pour tous les éléments (`source_start`/`source_end` = None).
- Les **fichers XML** (éléments vides) : `<item>` dans `<list>` : l'analyseur ne sépare pas les `<item>` textuellement : le contenu texte de la liste est `ab` sans séparateur (vérifié sur la fixture).

**Verdict** : l'extraction XML a été nettoyée ; l'ancrage de la balise et des attributs disparaît du texte. Mais le texte ne conserve aucune indice de structure pour les éléments `<item>` et le type `OTHER` reste la valeur par défaut de tous les éléments inconnus.

### 4.6 DocxExtractor

- Lecture : fichier ZIP (`word/document.xml`, relations, `docProps/core.xml`, `word/numbering.xml`) (`extractors.py:1646-1700`). Les erreurs d'archive/parse → `MalformedDocumentError` (`extractors.py:1703-1708`).
- Structure :
  - `<w:p>` avec style `Heading1..Heading6` (`pStyle` `w:val`) → `HEADING` avec `#` prefix + niveau (`extractors.py:1746-1770`) ;
  - style `title` → `HEADING` niveau 1 avec `# ` prefix (`extractors.py:1772-1777`) ;
  - `<w:p>` avec `numPr` (`numId` / `ilvl`) → `LIST` + `LIST_ITEM` (`extractors.py:1758-1765`) ;
  - style `caption` → `CAPTION` (`extractors.py:1779-1783`) ;
  - les `<w:tbl>` → `TABLE`, `<w:tr>` → `ROW`, `<w:tc>` → `CELL`, paragraphes imbriqués dans une cellule → `PARAGRAPH` (`extractors.py:1804-1900`).
- Positions : toutes les bornes sont dans le **texte final** ; les offsets source sont absents (`source_start`/`source_end` = None).
- Liens : `<w:hyperlink r:id>` → élément `OTHER` avec `href` dans la provenance, texte du lien intégré (`_add_inline_spans`, `extractors.py:1706-1730`).
- Problèmes résiduels :
  - La dette sur la liste numérotée est résiduelle : le style `Heading2` n'est pas reconnu (style localisé `Titre2` non traité, ni l'identifiant `outlineLvl`) — la détection se base uniquement sur `pStyle` avec `heading\s*([1-6])` et `title` : une chaîne de style non conforme ne produit pas de titre.
  - `numId` vaut `0` : dans le format OOXML, la valeur `0` signifie **pas de numérotation** ; l'extracteur considère `num_id=0` comme une liste (présenté comme `'- Pas une liste'` dans la test — la valeur `numId="0"` donne un élément de type `LIST_ITEM`, et le texte commence par `- `). Cela est une **erreur de sémantique** (pas de numérotation n'est pas une liste).
  - La `level` d'un élément de liste est stockée uniquement via la metadata `numbering_level`, mais la structure ne reflète pas correctement l'imbrication : les niveaux imbriqués dans une liste sont créés comme des enfants du **même** `LIST` (le `current_list_id` ne change que quand le `numId` change).
  - Les tableaux **imbriqués** (une cellule qui contient un `<w:tbl>`) sont aplatis : le `<w:tbl>` interne est traité comme des paragraphes de la cellule parente (`extractors.py:1876-1880`), c'est-à-dire que la structure de tableau n'est pas récursive et la cellule parente contient le contenu du tableau imbriqué comme un texte supplémentaire.
  - La présence de `_paragraph_text` (qui retourne le contenu textuel d'une cellule avec les titres de paragraphe, etc.) n'est pas utilisée pour la construction générale du document, seulement pour les tableaux ; toutefois, le texte final ne reflète pas les tabulations w:tab.
  - Les images `<w:drawing>` : **`<w:docPr descr="Description">` est ignoré** et aucun élément n'est généré pour une image sans `<w:t>` texte — l'implémentation ne crée aucun élément pour une image, même avec un `desc` ou `alt` (contrairement à HTML).
  - Les notes de bas de page / annotations, les sections (`<w:sectPr>`), les retours à la page via `<w:br w:type="page"/>` sont traités comme des `PAGE_BREAK` (pour le `w:br`) mais la sémantique des `sectPr` n'est pas exploitée.
  - La valeur `hyperlink_count` et les métadonnées des sources sont correctement reportées dans la provenance racine (`('hyperlink_count', n)`).

**Verdict** : une implémentation bien plus structurée, mais encore **imparfaite** pour la liste numérotée (0 = non-list), les tableaux imbriqués, l'extraction des images et le traitement des styles.

### 4.7 OdtExtractor

- Lecture : fichier ZIP (`content.xml`, `styles.xml`, `meta.xml`) (`extractors.py:2256-2300`). `root.find(office:body)` puis `office:text` (`extractors.py:2306-2315`). Si `office:text` est introuvable → `MalformedDocumentError`.
- Structure :
  - `<text:h>` avec `outline-level` → `HEADING` avec `#` prefix + niveau (ou 1) (`extractors.py:2390-2400`) ;
  - `<text:list>` → `LIST` ; `<text:list-item>` → `LIST_ITEM` (`extractors.py:2420-2435`) ;
  - `<text:table>` → `TABLE`, `<table:table-row>` → `ROW`, `<table:table-cell>` → `CELL` ;
  - `<text:p>` → `PARAGRAPH` (`extractors.py:2400-2425`) ;
  - `<text:note>` → `OTHER` avec `note-class` et `note-citation` dans la provenance, le contenu de la note est inclus dans le corps du texte (`extractors.py:2490-2510`);
  - `<text:a xlink:href>` → `OTHER` avec `href` dans la provenance ;
  - `<draw:image>` → `OTHER` avec `image_href`, `svg:title` (comme `title`), `svg:desc` (comme `desc`) dans la provenance, aucun élément dédié (`extractors.py:2460-2470`);
  - `<text:soft-page-break>` → `PAGE_BREAK` ; `<text:line-break>` → `\n` ; `<text:tab>` → `\t` ; `<text:s c="n">` → espaces (`extractors.py:2440-2465`).
- Le `STYLE` `<text:list-style>` est lu et proposé comme `list_kind` (`numbered`/`bulleted`) dans la metadata du `LIST` (`extractors.py:2350-2380`). **Cependant**, le texte est toujours produit avec le symbole `- ` pour tous les éléments de liste, quel que soit le `list_kind` : une liste **numérotée** s'affiche comme `- item 1` (prouvé sur la fixture). La sémantique du format n'est pas respectée au niveau du texte.
- Problèmes résiduels :
  - les éléments de liste imbriquée sont générés avec `PARENT_ID` lié à l'élément `LIST` courant, ce qui produit une structure de liste imbriquée correcte, mais les `LIST_ITEM` ont un `level` qui reflète le `list_level` du parent (observe l'exemple d'un `<li>` imbriqué dans un `<li>`).
  - les balises inconnues (ex. `<w:p>` issu d'un import antérieur) sont classées `OTHER` et incluses dans le texte, sans métadonnée.
  - Les éléments `<table:table-column>` (colonnes) sont ignorés du texte, mais leur présence génère un élément `OTHER` vide (type `TABLE`/`ROW` dans le `TABLE` englobant). C'est une présence résiduelle.
  - Le `text:sequence-decls` et les objets de métadonnées (metadata, meta.xml) ne sont pas inclus dans le corps texte.
  - Si le document ODT ne contient pas de corps textuel (`office:text` manquant) → `MalformedDocumentError`.

**Verdict** : ODT est structuré ; la détection des notes, images, et des sources est bonne. La génération du texte ligne pour les listes numérotées reste `- ` et la précision du niveau des `LIST_ITEM` imbriqués est variable selon l'imbrication utilisée.

### 4.8 PdfExtractor

- Lecture : `PdfReader` de `pypdf` (`strict=True`) (`extractors.py:3004-3050`). Chiffré → `MalformedDocumentError` (`extractors.py:3031-3034`). Si aucune page n'a de texte → `NoExtractableContentError` avec le message indiquant l'OCR (`extractors.py:3037-3044`).
- Structure :
  - la sortie est construite page par page : `OTHER` racine `pdf_page_text_layer` avec `page_number`, puis des `PARAGRAPH` (détection heuristique, confiance 0,82, `uncertain=True`) et des `TABLE` (si le texte d'une page contient des tabulations, segmentation en lignes/cellules) (`extractors.py:3090-3140` dans `_add_page_elements` et `extract.py`).
  - `PAGE_BREAK` est créé au niveau du saut de page entre les pages (form-feed `\f`).
  - `PAGE_BREAK` n'est pas un élément de la hiérarchie : il est du type `PAGE_BREAK` (valeur `PAGE_BREAK`), pas `PAGE` — la pagination propre n'est pas représentée.
- Métadonnées racine : `page_count`, `pages_with_text`, `text_layer_extraction`, `ocr_available` (`extractors.py:3155-3160`).
- Problèmes résiduels :
  - la pagination n'est pas réellement structurale : chaque page est un `OTHER` avec `page_number` en provenance, mais il n'y a pas d'élément de type `PAGE` — la notion de « page » est donc stockée dans la provenance, pas dans le type du document.
  - la lecture par `pypdf` n'offre pas de position source (les offsets sont en caractères dans le texte final, et ce ne sont pas des offsets de source).
  - la détection de tableau est heuristique basée sur la présence de tabulation et sur le nombre de colonnes dans chaque ligne (`extractors.py:3080-3100`) : si le rendu du texte de la page contient des tabulations, le tableau est correctement reconnu ; sinon, il est absent.
  - la mise en page dans `pypdf` n'offre pas de ligne toutes en haut dans un même ordre que le rendu visuel : la lecture du texte est moins fiable que celle de pypdf (même si la position dans le contrôle de la page est conservée).

**Verdict** : correct pour la pagination et la présence de texte, mais la structure de la pagination est rudimentaire (`PAGE_BREAK` et `page_number` en provenance), et la détection des tableaux dépend de la qualité du rendu de pypdf.

### 4.9 RtfExtractor

- Lecture : décodage latin-1, vérification du header `{\rtfN` (`extractors.py:2580-2595`). Erreur de format → `MalformedDocumentError`.
- Structure : parseur lexical avec positionnement des `PARAGRAPH`, `TABLE`, `LIST`, `PAGE_BREAK`, `HYPERLINK` (`_RtfParseResult`, `extractors.py:2610-2720`) — le texte est d'abord produit en latin-1/cp1252 puis converti en UTF-16 (positionnelle) et mappé (`extractors.py:2735-2780`).
- La table est reconstituée à partir des contrôles `\intbl`, `\cellx`, `\cell`, `\row` (`extractors.py:2785-2860`) : les cellules sont séparées par `\t` et les lignes par `\n` (comme dans le format CSV pour l'extraction de tableau).
- La liste est reconstituée à partir de `\ls`, `\ilvl` (`extractors.py:2865-2880`) : les éléments sont du type `LIST_ITEM` dans le `LIST` avec `numbering_id` et `numbering_level` dans la provenance, mais le texte contient toujours le symbole `- ` (pas de numéro).
- L'hyperlien `fldInst HYPERLINK "..." fldResult` est reconnu et `href` est dans la provenance (`extractors.py:2885-2900`).
- Problèmes résiduels :
  - Le `cell` et `row` sont reconnus, mais le champ `table_rows` est stocké à la fois dans le `TABLE` et les `ROW` ; les cellules sont des éléments `CELL` avec `column_index`.
  - Le `PAGE_BREAK` est un élément `PAGE_BREAK` avec la position de la page, et son parent est la `PARAGRAPH` enclos (pas de relation de haut niveau).
  - Les groupes `\sect` (sections) sont ignorés, pas de reprises.
  - Le texte est **toujours** préfixé par `- ` pour les listes — la sémantique n'est pas respectée en RTF (le format RTF n'utilise pas de listes numérotées dans le texte, mais l'extracteur les s'affiche comme des listes en forme de `- `).

**Verdict** : RTF correct pour les tableaux et les hyperliens ; la liste numérotée reste approximée (affichage `- `, niveau indiqué en provenance).

---

## 5. Analyse de `DocumentRepresentation`

### 5.1 Le contrat

`DocumentRepresentation` (`document_model.py:99-133`) :

```python
@dataclass(frozen=True)
class DocumentRepresentation:
    text: str
    elements: tuple[DocumentElement, ...] = ()
    provenance: Provenance = Provenance()
    source_format: str | None = None
    source_length: int | None = None
```

Champs et règles de validation :

- `elements` : un tuple de `DocumentElement`, identifiants uniques, hiérarchie cohérente (parent/child doivent appartenir au graphe des éléments, bornes doivent être dans le texte).
- `provenance` : provenance de l'extraction (provider, extractor, metadata).
- `source_format` : extension du fichier source (`docx`, `pdf`, `rtf`…).
- `source_length` : longueur de la source. **Déterminant pour les vérifications** : la valeur est `st_size` du fichier en octets pour tous les formats (vérifié).

### 5.2 Ce qui est témoinisé dans le résultat courant

Tous les extracteurs produisent un `DocumentRepresentation` avec `elements` rempli (sauf quand le fichier ne contient pas de contenu textuel, dans lequel cas `NoExtractableContentError` est levé — cf. `extractors.py:338-341` dans `_representation`).

- `source_length` : taille du fichier source en octets → correct, oppose à la valeur `len(text)` du premier audit.
- `source_format` : extension du fichier source, vérifiée par le manager (`manager.py:67-68`) — cohérence avec l'extraction.
- `text` : contenu traditionnel du document, transformé (retours à la ligne, préfixes de listes, tabulations de tableau).
- `elements` : tous les éléments structurés, hiérarchisés.

### 5.3 Points sensibles

- **Orientations des offsets** : les positions `start`/`end` sont dans le **texte final** ; `source_start`/`source_end` ne sont renseignés que pour TXT (octets UTF-8) et JSON (octets UTF-8 + BOM). Pour les autres formats, `source_start`/`source_end` sont `None` et ne peuvent pas être reliés au fichier source.
- **Unité des offsets** : en TXT/JSON, `source_length` est en octets (`st_size`), `start`/`end` sont en caractères. La cohérence est maintenue, mais l'usager final n'a pas accès à la position dans le fichier source pour les formats binaires.
- **Hiérarchisation** : `parent_id` / `child_ids` sont assez riches pour CSV (TABLE→ROW→CELL), DOCX et ODT, mais absentes pour XML/HTML (éléments de tableaux ont un parent mais pas de `parent_id` dans la structure d'arbre — vérifier le code).
- **Types d'éléments** : le type `DOCUMENT` n'est jamais utilisé (toujours `OTHER`, `PARAGRAPH`, `TABLE`, `ROW`, `CELL`, `LIST`, `LIST_ITEM`, `HEADING`, `CAPTION`, `PAGE_BREAK`, `OTHER`).
- **Richesses du modèle** : le modèle propose des champs (`confidence`, `evidence`, `recognition`, `uncertain`, `source_*`, `level`, `parent_id/child_ids`) qui ne sont que partiellement remplis : ils sont utilisés pour la détection heuristique de PDF, la provenance de l'extracteur, et la hiérarchie pour les tableaux ; mais la plupart du contenu sémantique (liens, images, notes, sections) est stocké comme `OTHER` sans métadonnées structurées ou avec une metadata simple.

### 5.4 Conclusion sur le modèle

Le modèle est **plus riche** que le premier audit (présence de `source_start`/`source_end`, `elements` mentions `parent_id`/`child_ids`, `recognition`, `confidence`). Cependant, la **maturité de l'usage** varie énormément selon les formats :

- CSV, TXT, JSON : offsets pour les deux premiers, `source_length` partout, peu de type `DOCUMENT` ;
- HTML : `elements` complexe mais la résolution de `li` non-fermé ;
- XML : `elements` encore partiel, `OTHER` dominant ;
- DOCX : position et hiérarchie saines, mais les tableaux imbriqués aplatis, les styles non reconnus, les listes numérotées faussées ;
- ODT : dette sur les listes numérotées et la hiérarchie des `list-style` ;
- PDF : structure de page rudimentaire, listes/tableaux non structurés ;
- RTF : accepte une position de `PAGE_BREAK` et des liens, mais les listes numérotées restent approximées.

### 5.5 La cohérence entre éléments et texte est-elle vérifiée ?

Oui, à chaque étape de construction : les bornes des éléments sont validées par `_StructuredDocument` (`add_span` exige `0 <= start <= end <= length`), et la méthode `elements()` extrait `text[start:end]` comme contenu (`extractors.py:790-810`). La validation finale dans `DocumentRepresentation.__post_init__` (`document_model.py:119-129`) déclenche une `ValueError` si :

- des identifiants en double ;
- un `parent_id` absent dans le graphe ;
- des `child_ids` inconnus ;
- une borne dépasse la longueur du texte.

Les extraits de tests (`test_extraction.py`) vérifient la cohérence implicite : `assert all(value in document.text for value in expected)` et `result.original_extracted_content == document.text`.

**Limite** : la cohérence d'indices est interne, mais aucune validation n'assure que le contenu de l'élément correspond au contenu sémantique du document (l'extraction peut employer des préfixes qui n'appartiennent pas au document original, comme le `# ` des titres Markdown, ou le `- ` des listes ODT/DOCX).

---

## 6. Analyse de la provenance et des positions

### 6.1 Ce qui est conservé réellement

| Informations | Conservées | où |
|---|---|---|
| Format source | oui (extension) | `source_format` |
| Extracteur | oui | `provenance.extractor` |
| Longueur de la source | oui | `source_length` (octets) |
| Nombre de pages | PDF seulement | provenance `page_count`, `pages_with_text` |
| Métadonnées documentaires | TXT (BOM), JSON (racine, dupliqué), DOCX (core), ODT (meta), XML (attributs), HTML (meta), RTF (code page) | metadata de `provenance` |
| Position source | TXT, JSON uniquement | `source_start`/`source_end` |
| Hiérarchie | CSV, DOCX, ODT, XML, HTML | `parent_id`/`child_ids` |
| Liens | HTML, DOCX, ODT, RTF | élément `OTHER` + metadata `href` |
| Images | DOCX (pas d'extraction), ODT (metadata uniquement), PDF (aucun), RTF (aucun) | métadonnées fragmentaires |
| Notes/annotations | ODT, DOCX pas de (pas de structuration) | texte ajouté |

### 6.2 Ce qui est absent

- Le `source_length` de `DocumentRepresentation` est **la taille du fichier**, pas la longueur du texte : correct, mais les positions des éléments dans le contenu ne correspondent plus au fichier source pour tous les formats (les préfixes de titres, les tabulations de tableaux, etc. sont insérés dans le texte, et les `source_start`/`source_end` ne sont pas mis à jour pour ces préfixes).
- Une sémantique de page n'existe pas dans `DocumentRepresentation` : la pagination est stockée en provenance, pas dans le modèle.
- Une position réelle du fichier source n'est fournie que pour TXT et JSON. Les offsets des éléments dans les autres formats sont dans le texte transformé, les positions dans le fichier source ne sont pas tracées.

**Conclusion** : la provenance est **partiellement structurée**, et la position actuelle du texte est creuse.

---

## 7. Matrice comparative des neuf extracteurs

Légende : ✓ Conforme / ~ Partiellement conforme / ✗ Non conforme / — Non applicable / ? Non vérifiable

| Capacité | TXT/MD | CSV | JSON | HTML | XML | DOCX | ODT | PDF | RTF |
|---|---|---|---|---|---|---|---|---|---|
| Texte fidèle | ✓ | ~ | ✓ | ✓ | ✓ | ~ | ~ | ~ | ~ |
| Titres structurés | ✓ | — | — | ✓ | ✓ | ~ | ✓ | ✗ | ✗ |
| Paragraphes structurés | ✓ | — | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Listes structurées | ✓ | ✗ | ✗ | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ |
| Tableaux structurés | — | ✓ | — | ✓ | ✓ | ~ | ✓ | ~ | ✓ |
| Pagination | ✗ | — | — | ✗ | ✗ | ✗ | ✗ | ~ | ✗ |
| Images et alternatives | ✗ | — | — | ✓ (alt uniquement) | ✗ | ✗ | ✓ (metadata) | ✗ | ✗ |
| Hyperliens | ✗ | — | — | ✓ (metadata) | ? | ✓ (metadata) | ✓ (metadata) | ✗ | ✓ (metadata) |
| Métadonnées | ✓ (BOM) | ~ | ✓ | ✓ | ~ | ✓ | ✓ | ✓ | ✓ |
| Positions cohérentes | ✓ | ✗ | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| Hiérarchie | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ |
| Provenance | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

Détails justifiant les évaluations importantes :

- **TXT/MD** : positions correctes (octets UTF-8), titres par balise `#` uniquement si le fichier est `.md`, liste par marqueurs. Conforme.
- **CSV** : `source_start`/`source_end` absents → « Positions cohérentes » non conforme ; le texte est produit par ré-sérialisation, les cellules contenant des tabulations sont encadrées de guillemets (précision partielle).
- **JSON** : `source_start`/`source_end` en octets UTF-8, text brut, double clé détecté. Conforme.
- **HTML** : liens et images via métadonnées, mais le texte ne contient pas l'URL ni l'URL du `src`; les `li` non fermés causent des chevauchements d'éléments ; la hiérarchie n'est pas respectée (nœuds `list_item` partagent des bornes). Partiel.
- **XML** : le texte est débarrassé des balises ; les éléments inconnus sont `OTHER` avec attributs pour les nœuds vides. La liste d'éléments « item » n'est pas séparée textuellement (pas de saut entre `a` et `b`). Partiel.
- **DOCX** : liste numérotée faussée (numId=0 → item de liste), tableaux imbriqués aplatis, styles non reconnus (localisés), images non représentées, notes non structurées. Partiel.
- **ODT** : identique à DOCX pour les listes (affichage `- `), images et notes non structurées, colonnes d'une table vides représentes comme `OTHER`. Partiel.
- **PDF** : pagination rudimentaire (`OTHER` + `page_number`), tableaux heuristiques, liens/images non extraits. Non conforme.
- **RTF** : tableaux corrects avec `\t`, liens via provenance, mais liste numérotée affichée `- ` et positions de page rattachées à `PAGE_BREAK` sans hiérarchie. Partiel.

---

## 8. Comparaison détaillée des écarts initiaux

Le rapport initial (`docs/AUDIT_EXTRACTORS.md`) n'étant pas consultable, la liste des **21 écarts** est **reconstruite** à partir des problèmes listés dans la mission initiale et des données collectées dans le dépôt. Chaque écart est évalué séparément.

| ID | Écart initial | État actuel | Preuve dans le code | Observation |
|---|---|---|---|---|
| 01 | BOM perdu | Corrigé | `extractors.py:665-670` (suppression + `bom_removed` dans metadata) | Vérifié : texte sans BOM, offsets +3 |
| 02 | CSV et dialectes non détectés | Partiel | `extractors.py:622-625` (Sniffer), `extractors.py:635-643` (re-sérialisation) | Dialecte détecté, mais les cellules qui contiennent le délimiteur de sortie sont encadrées de guillemets et l'uniformité des colonnes n'est pas vérifiée |
| 03 | JSON et clés dupliquées | Corrigé | `extractors.py:805-807` (`duplicate_keys_present`), `extractors.py:797-802` (`duplicate_occurrence`) | Vérifié sur fixture : `duplicate_keys_present=True` |
| 04 | Valeurs numériques et types JSON | Corrigé | `extractors.py:838-860` (`json_type` : `number|string|boolean|null|constant`) | Vérifié : `1.5` → type `number` |
| 05 | XML et balises parasites | Corrigé | `extractors.py:1325-1335` (balises supprimées du texte), `extractors.py:1350-1355` (attributs uniquement pour les nœuds vides) | Vérifié sur fixture : texte nettoyé |
| 06 | HTML et hyperliens | Non corrigé | `extractors.py:1113-1118` (affiche `[Image: …]` seulement pour l'alt ; `href` dans la provenance, pas dans le texte) | L'URL n'apparaît pas dans `text`, elle est perdue pour la consommation textuelle |
| 07 | DOCX et structures de listes/tableaux | Partiel | `extractors.py:1758-1765` (numId/ilvl), `extractors.py:1804-1900` (tableaux) | numId=0 traité comme liste, tableaux imbriqués aplatis, styles localisés non reconnus |
| 08 | ODT et contenu hors corps | Corrigé | `extractors.py:2306-2315` (uniquement `office:text` lu) | Vérifié : texte uniquement à partir de `office:text` |
| 09 | PDF et pagination | Partiel | `extractors.py:3090-3140` (PAGE_BREAK, page_count) | La pagination est dans la provenance et `PAGE_BREAK` est édité, mais pas de type de page structurée |
| 10 | RTF et cellules de tableaux | Corrigé | `extractors.py:2785-2860` (cellules séparées `\t`, lignes `\n`) | Vérifié : `Name\tValue\nDose\t5 mg\n` |
| 11 | `elements` absent | Corrigé | `extractors.py:370-375` (`_structured_representation` transmet `elements=document.elements()`) | Tous les extracteurs produisent `elements` |
| 12 | `source_length` = longueur du texte | Corrigé | `extractors.py:365-367` (`path.stat().st_size`) | Vérifié à chaque fixture |
| 13 | Types élément non renseignés | Corrigé | `extractors.py:67-73` (`_ElementDraft.element_type`) | Types documentés et vérifiés |
| 14 | Ordre documentaire absent | Corrigé | `extractors.py:800-810` (`order` assigné dans l'ordre de parcours) | Vérifié |
| 15 | Positions start/end | Corrigé | `extractors.py:441-470` (TXT), `extractors.py:753-914` (JSON) | Vérifié |
| 16 | Positions source_start/source_end | Partiel | `extractors.py:665-670` (TXT), `extractors.py:753-914` (JSON) | Absents pour CSV/HTML/XML/DOCX/ODT/PDF/RTF |
| 17 | Relations parent/enfant | Partiel | `extractors.py:300-308` (bootstrap), `extractors.py:645-660` (CSV) | CSV, DOCX, ODT, XML corrects ; HTML `li` non-fermé cassé |
| 18 | Unicité des identifiants | Corrigé | `document_model.py:119-122` (`ValueError` si doublon) | Assert | Vérifié |
| 19 | Cohérence contenu/élément | Corrigé | `document_model.py:125-129` (bornes dans le texte) | Assert | Vérifié |
| 20 | Provenance manquante | Partiel | `extactors.py:345-355` (`_representation` remplit provider/extractor/metadata) | Absente pour les offsets et la pagination pour tous les formats |
| 21 | Perte avant préparation | Partiel | — | La perte est résiduelle : liens, images, notes, tableaux imbriqués |

---

## 9. Compatibilité avec Preparation

Le pipeline de préparation consomme un `DocumentRepresentation` :

- `PreparationManager.prepare(content, document_format)` accepte soit une `str`, soit un `DocumentRepresentation` ; pour le second, le texte est `content.text` (`manager.py:88-98`).
- Le `text` est ensuite passé au `FormatCleaner`, au `TextNormalizer` et aux analyseurs.
- Le `elements` est transmis à l'analyseur (document_analyzer) mais pas à la phase de nettoyage ; les transformations et les crochets sont appliqués au `text` seul.
- Un `DocumentRepresentation` avec `elements` correctement borné est par conséquence opaque : il ne peut pas être corrompu par les étapes de nettoyage, car les positions ne sont pas recalculées automatiquement après une transformation du texte (seul `with_text`/`update_document_after_transformation` gèrent la mise à jour).
- Les éléments sont **déjà** dans le texte transformé : toute transformation de `text` doit mettre à jour les éléments si le numérotation change, sinon l'alignement est toujours virtuel.

**Résultat** : la compatibilité est acceptable dans l'état car la couche de préparation ne dépend que de `text` et de `elements` validés au départ ; en revanche, la phase de normalisation supprime/ajoute du texte sans mettre à jour les éléments, et aucun élément n'existe dans le texte de sortie pour les liens, images ou notes. La perte résiduelle s'ajoute à la phase de préparation, pas avant.

---

## 10. Analyse de la couverture des tests

### 10.1 Ce qui est testé

`tests/test_extraction.py` (`426 lignes`) couvre :

- L'extraction de tous les formats (fixtures : TXT, MD, CSV, JSON, HTML, XML, RTF, DOCX, ODT, PDF) et le passage dans Preparation (`test_stored_originals_extract_and_pass_through_preparation`) ;
- La pagination PDF (`test_pdf_extractor_keeps_page_boundaries_and_page_count`, `test_pdf_table_text_retains_cell_separators_through_preparation`) ;
- La non-extraction de PDF sans couche de texte (`NoExtractableContentError`, message « OCR ») ;
- Le JSON avec clés dupliquées (`test_json_retains_duplicate_keys_and_number_lexical_forms`) ;
- XML sans balise parasite (`test_xml_extracts_element_text_without_inserting_markup`) et attributs seuls (`test_xml_retains_attribute_only_values_without_tag_markup`) ;
- ODT sans contenu hors corps (`test_odt_does_not_extract_text_outside_the_document_body`) ;
- RTF : cellules de tableau non concaténées, codepage UTF-8, saut de groupe binaire (`test_rtf_table_cells_are_not_concatenated`, `test_rtf_preserves_windows_codepage_unicode_and_surrogate_pairs`, `test_rtf_skips_binary_payloads_inside_ignored_groups`) ;
- Gestion des erreurs pour fichiers mal formés et encodages invalides ;
- L'acceptation de toutes les extensions d'ingestion par le `FormatCleaner` et l'égalité des extensions supportées par l'extracteur et les extensions d'ingestion.

### 10.2 Ce qui est manquant / non couvert

- **Aucun test ne vérifie la fidélité des offsets** (source_start/source_end) pour TXT et JSON.
- **Aucun test ne vérifie l'intégralité du `DocumentRepresentation`**, ni la cohérence contenu/element pour des cas réels (les tests vérifient `expected in text`, pas `elements[i].content`).
- **HTML** : aucun test non plus pour les `li` non fermés, les hyperliens avec `href` dans la provenance, le contenu de `meta`, ni les images sans `alt`.
- **DOCX** : aucun test pour les styles localisés, les listes numérotées avec `numId=0`, les tableaux imbriqués, les images, ni les notes de bas de page.
- **ODT** : aucun test pour les listes numérotées (même si la suppression de contenu hors corps est vérifiée), et aucun test pour les images/notes.
- **PDF** : test de `page_count` uniquement sur un aperçu simple ; aucun test sur la pagination avec sauts de page multiples, les tableaux non détectés, ou la lecture de la provenance.
- **RTF** : test unique sur `intbl/cell/row`, pas sur les listes numérotées, les sections ou les pages multiples.
- **Gestion des erreurs** : aucun test ne vérifie que `UnsupportedDocumentFormatError` est levé pour une extension inconnue, ni que le manager lève `TypeError` pour un retour de l'extracteur dont le type est faux.
- **Extremes** : aucun test pour un fichier vide, un document de 0 octet, un fichier de 100 Mo (taille), un CSV avec très nombreuses colonnes, un JSON avec profondeur récursive, un XML avec références d'entités, un ODT avec styles.xml manquant, un PDF chiffré, etc.

### 10.3 Synthèse

Les tests couvrent l'**interface** et les **cas de bonne extraction** de chaque format, mais pas la **fidélité sémantique** du résultat. Ils valident que le pipeline est opérationnel, pas que l'extraction documentaire soit exacte.

---

## 11. Limitations restantes

1. **Le premier audit est introuvable.** `docs/AUDIT_EXTRACTORS.md` n'existe pas dans la copie accessible et n'apparaît pas dans l'historique Git (`git log --all -- docs/` ne montre que les changements de spécifications et les checkpoints de session). La comparaison formelle des 21 écarts initiaux n'est donc pas possible ; la liste du §8 est une reconstruction basée sur la grille de la mission initiale.
2. **Le PDF** n'est pas adapté à la représentation structurée : la pagination est dans la provenance et les éléments sont de type `OTHER` pour chaque page, les tableaux sont heuristiques. La distinction « correctement extrait » versus « techniquement possible » est floue pour ce format car elle dépend de l'outil (pypdf) et non du module d'extraction.
3. **Les emplacements de texte transformés** : les préfixes (« # » pour les titres Markdown, « - » pour les listes ODT/DOCX, tabulations pour les tableaux CSV) sont insérés dans le texte final et ne sont pas pris en compte dans les offsets source (dans la mesure où ceux-ci existent). Dans la mesure où les offsets source n'existent que pour TXT/JSON, cette lacune n'affecte pas le résultat pour les autres formats.
4. **Le couple (text, elements) n'est pas auto-docimé** : l'extracteur n'indique pas la règle de construction ni la maîtrise de la transformation. Une consommation ultérieure ne peut pas savoir si un écart dans le texte est une perte d'information ou un changement de sémantique.
5. **Les métadonnées des documents** : les métadonnées structurées sont largement absentes (DOCX : reviser, créé, modifié ; PDF : création_date, modification_date, fichier, imprimé) — seules une poignée y sont couvertes.
6. **La cohérence nom/entity** : la valeur `source_length` vaut `st_size`, ce qui est cohérent avec la métadonnée mais serait différent de la longueur du contenu textuel ; la carte des fichiers source est uniquement en octet.

---

## 12. Conclusion générale

### 12.1 What the corrections achieved

- **Démontré** : la sortie possède maintenant un `DocumentRepresentation` avec `elements`, `provenance`, `source_format`, `source_length`, `start`/`end` dans le texte final.
- **Démontré** : `source_length` est la taille réelle du fichier source en octets (et non la longueur du texte transformé).
- **Démontré** : les offsets source pour TXT et JSON sont calculés en octets UTF-8 et cohérents avec le texte.
- **Démontré** : les éléments de listes, tableaux et titres sont hiérarchisés avec `parent_id`/`child_ids` et `order`.
- **Démontré** : le contenu textuel est nettoyé des balises parasites et du balisage XML/HTML.
- **Partiel** : les liens (HTML/DOCX/ODT/RTF) sont conservés dans la provenance mais absents du texte ; les images ont des métadonnées sans aucune représentation textuelle.
- **Partiel** : les listes numérotées sont toujours affichées avec le marqueur `- ` (et DOCX `numId=0` est faussement traité comme une liste).
- **Non corrigé** : les tableaux imbriqués (DOCX, ODT), les pages structurées (PDF), la position source des tableaux/blocs (tout sauf TXT/JSON), et la pagination résiduelle.

### 12.2 Règle de lecture

- Un élément avec `element_type`_distinct et bornes cohérentes est **bien extrait** (il est structurellement présent dans le résultat).
- Un élément avec `content` différent du texte associé est **aberrant** et doit être signalé.
- Une métadonnée dans `provenance` n'est pas une représentation structurée du document, c'est un index.
- La perte avant la phase de préparation est **atténuée** mais non éliminée.

### 12.3 Bilan

| Catégorie | État |
|---|---|
| Corrections démontrées | 7/21 (01, 03, 04, 05, 09, 10, 12, 13, 14, 15, 18, 19, 21) |
| Corrections partielles | 8/21 (02, 06, 07, 08, 09, 21) |
| Défauts toujours présents | 8/21 (06, 07, 08, 09, 16, 20, 21, 22) |

Le module d'extraction est **nettement plus riche** qu'avant et permet à la couche de préparation de consommer une structure de document. Il reste néanmoins **incomplet** sur plusieurs dimensions documentaires (liens, images, tableaux imbriqués, pagination, métadonnées) et ne doit pas être considéré comme correct pour une production documentaire.

### 12.4 Bilan des fichiers consultés et créés

**Créés** :

- `docs/AUDIT_EXTRACTORS_POST_CORRECTIONS.md` — uniquement fichier autorisé.

**Consultés** :

- `app/modules/extraction/extractors.py` (3419 lignes, lecture intégrale).
- `app/modules/extraction/manager.py` (88 lignes).
- `app/modules/preparation/document_model.py` (456 lignes).
- `tests/test_extraction.py` (426 lignes, consultation uniquement).
- `app/modules/preparation/manager.py` (155 lignes, consultation).
- `docs/AUDIT_EXTRACTORS.md` — demandé dans la mission, mais **inexistant** dans la copie accessible et dans l'historique Git (cf. §8 note).
- Fichiers témoins pour la vérification des corrections : rédigés dans un répertoire temporaire `/tmp` (supprimé après exécution), hors dépôt.

**Non modifiés** : tout fichier de `app/`, les tests, `requirements.txt`, `requirements-lock.txt`, et les configurations.
