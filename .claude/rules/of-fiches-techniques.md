---
paths:
  - "app/routers/of_import.py"
  - "app/services/of_pdf_generator.py"
  - "app/services/rvgi_article_fiche.py"
  - "app/services/fiche_choix.py"
  - "app/services/of_depuis_fiche.py"
  - "scripts/access_sync_fiches.py"
  - "app/routers/fabrication.py"
  - "app/routers/produits_memoire.py"
  - "app/routers/ao.py"
  - "app/web/fabrication_page.py"
  - "app/web/ao_page.py"
---
## OF et fiches techniques — qui a le dernier mot

Trois sources écrivent dans `of_imports` et `fiches_techniques` : le pont Access
(`scripts/access_sync_of.py`, `scripts/access_sync_fiches.py` → `/api/bridge/*`),
les humains qui corrigent (import d'un PDF d'OF, modale MySifa), et depuis le
04/09/2026 la CRÉATION dans MySifa (`POST /api/of`, `POST /api/fiches-techniques`).
Le déstockage de production lit ces deux tables. Un arbitrage faux ne se voit
pas : il sort à l'inventaire, des semaines plus tard.

**Deux règles, arbitrées au niveau du CHAMP.**

1. Le document le plus récent fait foi.
2. Sauf sur une valeur saisie par un humain.

Au niveau du document ces deux règles se contredisent, et c'est ce qui donnait
deux comportements opposés selon la table (avant le 7 août 2026) : un OF portant
un PDF était gelé en entier — une quantité corrigée dans Access n'arrivait
jamais — tandis qu'une fiche technique était intégralement écrasée à chaque
sync, correction atelier comprise, sans trace. Au niveau du champ, les deux
règles tiennent ensemble.

Tout passe désormais par **`app/services/documents_verite.py`**. Aucun autre
chemin ne doit écrire dans ces deux tables.

- `appliquer_maj(...)` — écriture arbitrée. `proteger_manuels` refuse
  d'écraser une colonne listée dans `champs_manuels` (JSON) et journalise le
  refus ; `marquer_manuels` ajoute les colonnes écrites à cette liste ;
  `seulement_vides` reproduit `enrich_if_exists` ; `autoriser_effacement` n'est
  vrai que pour une saisie humaine — un `None` venu d'Access est presque
  toujours une jointure vide, pas une décision.
- `constater_remplacement(...)` — pour l'import d'un PDF d'OF, qui réécrit la
  ligne d'un bloc. On n'arbitre pas ce geste, on en tire les conséquences.

**La validation se périme.** Toute écriture sur un champ de
`CHAMPS_CALCUL_OF` / `CHAMPS_CALCUL_FT` remet `valide` à 0, efface `valide_par`
et renseigne `invalide_motif`. Sans cela le verrou de déstockage atteste d'une
relecture qui a bien eu lieu — mais pas sur les valeurs qui serviront au calcul.
Corriger n'est pas relire : une correction humaine dévalide au même titre
qu'une modification Access.

`reference` et `machine` sont dans les champs de calcul bien qu'ils ne soient
pas des quantités : ce sont eux qui décident QUELLE fiche technique est
rapprochée du dossier.

**Tout est journalisé** dans `documents_valeurs_historique` (avant, après,
origine, auteur, `etait_valide`, `refuse`). Un mouvement de déstockage porte en
plus `mp_mouvements.of_import_id` et `.fiche_id` : le dossier seul ne suffit
pas, il change d'OF et une fiche se modifie.

**Un document créé dans MySifa** (`source = 'mysifa'`) part avec tous ses champs
saisis dans `champs_manuels` et `valide = 0`. Les deux vont ensemble : le
marquage dit à Access de ne pas réécrire ce qu'un humain vient d'écrire, et
`valide = 0` dit que créer n'est pas relire. Un OF saisi ici entre donc dans le
même circuit de contrôle qu'un OF importé — c'est le service ADV qui le valide,
et le verrou de déstockage s'applique pareil.

`source` vaut `access`, `pdf` ou `mysifa`. Un OF sans PDF n'est plus forcément
un OF venu d'Access : ne pas déduire l'origine de `pdf_filename`.

**Le numéro d'un OF créé dans MySifa se PROPOSE, il ne s'invente pas.** Il suit
la règle des dossiers de fabrication — `rvgi_rattachement.proposer_reference()`
à partir des commandes rattachées : « 9932128 », « 9932128/L1-3 »,
« 9932128+129 ». Un OF peut couvrir une commande entière, quelques-unes de ses
lignes ou plusieurs commandes ; c'est l'ADV qui arbitre, parce qu'elle seule
sait ce qui part sur la même bobine. Le rattachement vit dans
`rvgi_rattachements` avec `objet = 'of'`, et l'état retombe sur
`of_imports.cmd_rvgi` / `.rvgi_etat`, exactement comme `dos_rvgi` sur un dossier.

Un numéro PROPOSÉ déjà porté par un autre OF reçoit un suffixe : « 9932128/L1 (2) », puis « (3) » (`numero_of_libre()`). C'est le cas de deux OF qui se partagent une ligne : la quantité n'entre pas dans le numéro. Parenthèses et pas tiret, qui se lirait comme une plage de lignes. Un numéro TAPÉ par l'ADV n'est jamais suffixé : son doublon reste refusé (409).

Un rattachement d'OF ne compte PAS dans `deja_couvertes()` : l'OF pointe la même
ligne de commande que le dossier qui en sort, et le compter ferait naître en
« Reliquat » le premier dossier issu de cet OF.

**Le lien fiche technique ↔ article RVGI est stocké**, dans `article_code1` /
`article_code2`. La référence d'une fiche (« 1026/0020 ») EST le couple
code1/code2 d'un article — on pourrait donc le relire à chaque affichage, mais
une référence corrigée ferait alors glisser la fiche d'un article à l'autre
sans que personne l'ait décidé. On résout une fois, à la création, et on écrit.
Ce que `gpr_ff` (la fiche de fabrication de RVGI) apporte est PROPOSÉ dans les
cases vides, jamais imposé : SIFA a cessé d'alimenter ce module en avril 2026.

**Ce qu'il ne faut pas faire**

- ❌ `UPDATE of_imports SET ...` ou `UPDATE fiches_techniques SET ...` en direct
- ❌ Rendre `valide` modifiable par un endpoint de mise à jour de données
- ❌ Ignorer un conflit en silence : un désaccord Access / MySifa se remonte
- ❌ Créer un OF ou une fiche sans marquer les champs saisis (`marquer_champs_manuels`)
- ❌ Poser `valide = 1` à la création
- ❌ Fabriquer un numéro d'OF côté client : la règle vit dans `proposer_reference()`
- ❌ Laisser le client écrire la colonne texte d'un champ matière : elle découle de l'id
- ❌ Ouvrir la modale OF sur une ligne de `/api/of/list`

**Vérifier l'état d'une base**

```bash
python scripts/audit_documents_validation.py --db data/production.db
```

Sections 3 et 4 du rapport doivent rester vides. Une ligne en section 3 (document
validé malgré un changement postérieur) signale un chemin d'écriture qui
court-circuite le service.

Tests : `python3 tests/test_documents_verite.py` (arbitrage, péremption,
journal) et `python3 tests/test_besoins_verrou_documents.py` (SQL réelle de
Besoins matières + blocage du déstockage).

---

## Les champs matière pointent une RÉFÉRENCE, pas un texte

Six familles — support, glassine, adhésif, carton, mandrin, palette — sont des
matières de MyStock, pas des libellés. Elles portent donc un id
(`*_ref_id` sur `of_imports` et `fiches_techniques`) et la colonne texte en
DÉCOULE : `_appliquer_references()` la réécrit côté serveur depuis
`matieres_premieres.designation`. Laisser le client poster les deux, c'est
accepter qu'ils divergent le jour où une désignation change dans MyStock.

Ce que ça remplace : `mp_fiche_mapping`, qui rapprochait APRÈS COUP un texte
libre d'une référence. Il reste — les documents venus d'Access n'ont que du
texte — mais un document saisi dans MySifa n'a plus besoin de lui. Une frappe
près (« ITASA KA » contre « ITASA jaune KA ») suffisait à faire sortir un
besoin matière faux, et l'erreur se voyait à l'inventaire, pas à l'écran.

**Un OF créé depuis une fiche imprime le libellé de la fiche** (décision du
18/11/2026, comparaison aux OF Access) : « THERMIQUE PRO », pas « Thermique Pro
70 g/m² ». `of_proposition.libelles_de_la_fiche()` passe après
`_appliquer_references()`, côté serveur, pour chaque matière dont l'OF porte la
référence de la fiche. L'id reste posé : besoins matières et déstockage le
lisent. Une matière changée à la main garde sa désignation MyStock.

**Une correction de l'ADV reste sur l'OF** (décision du 18/11/2026).
`of_imports.champs_corriges` liste les cases corrigées à la main ; `champs_manuels`
ne peut pas servir, il marque tout à la création. Les calculs partent de la fiche
vue à travers l'OF (`of_proposition.fiche_selon_of`). Étiquettes, bobines et levées
forment une chaîne : la dernière corrigée mène les deux autres. Une correction ne
modifie jamais la fiche technique. Les écarts avec la fiche et les incohérences de
l'OF (`controler_coherence`) se montrent avant d'enregistrer mais ne bloquent pas.
Changer de fiche ou de commande remet l'OF à zéro (`ofeViderOF`) : une
autre fiche ou une autre commande, c'est un autre OF. Une confirmation annonce
ce qui serait perdu (corrections, cases libres, écarts).
Le panneau « Modifications et points à relire » tient le journal des cases
changées à la main (valeur d'avant → valeur actuelle, heure) ; chaque ligne
s'annule : retour à la fiche, au calcul, ou à la commande pour la chaîne
étiquettes / bobines / levées, et tout ce qui en dépend se recalcule.
**Fronts et qté au mille** (19/11/2026) : la qté au mille de la fiche vaut
pour SON outil. Corriger les fronts la ramène à proportion
(`qte_au_mille_selon_fronts` : 890/0017, 31,9 à 4 fronts = 25,5 à 5), et le
métrage suit. Une qté au mille corrigée à la main prime. L'écran n'envoie pas
la valeur posée par le calcul (`m._qamCalcule`), sinon elle figerait l'ancien
nombre de fronts.

**Palettes** (19/11/2026) : `nb_palettes` = ⌈ cartons ÷ (cartons au sol ×
cartons en hauteur de la fiche) ⌉, calculées comme les autres quantités et
suivant des cartons corrigés.

**Cases verrouillées** (19/11/2026) : sur la feuille, ce qui découle du
calcul est en lecture seule (`OFE_VERROUILLES` : métrage, mandrins, tubes,
cartons, palettes, adhésif en kg). L'ADV modifie les entrées : quantité
(étiquettes, bobines OU levées, trois façons de la dire), fronts,
conditionnement, qté au mille, laize, mandrin, adhésif. Le cadenas d'une case
verrouillée l'ouvre pour forcer une valeur ; forcée, elle reste ouverte et
signalée dans « À relire ». Refermer le cadenas la rend au calcul (une étape
d'historique). Ouverte puis quittée sans saisie, elle se referme seule.

Les flèches Annuler / Rétablir de la barre de l'OF (`ofeMemoriser`,
`ofeRestaurer`) mémorisent l'état complet avant chaque geste et le restaurent
sans recalcul. Une case en cours de frappe n'est jamais réécrite par le calcul
(`ofeEnFrappe`).

Un id à `None` détache la référence **sans effacer le texte** : un OF Access
porte un libellé qu'aucune référence ne recouvre encore, et le perdre serait
perdre la seule chose qu'on sache de sa matière. L'écran affiche alors
« non rattaché au stock ».

**Le type de palette est UN champ.** `palette_europe` / `palette_perdues`
existent encore en base, vides et inutilisées : le type est un choix parmi des
références (« Pallet Europe », « Pallet Perdue », « Anti-bactérienne »), pas
deux compteurs. Le nombre vit dans `nb_palettes`.

`POST /api/stock/matieres/brouillon` crée la référence qui manque, sans prix ni
laize ni seuil, avec `brouillon = 1`. Sans cette porte, une ADV bloquée devant
une liste sans son carton retape du texte libre et tout le mécanisme ne sert à
rien. Mais un prix inventé est pire qu'un prix absent — il se propage dans la
valorisation sans jamais lever d'alerte : c'est MyStock qui complète, depuis
« matières à compléter ».

---

## Pré-remplir une fiche technique depuis RVGI

**À la création seulement** (décision du 22/12/2026) : plus de bloc « Article RVGI »
sur une fiche existante. Le lien n'était lu nulle part (0 fiche rattachée sur 1 062)
et une case remplie depuis RVGI, marquée saisie à la main, bloquait la valeur d'Access.

`app/services/rvgi_article_fiche.py` joint les cinq tables que personne ne
joignait à la main :

    fic_art   l'article vendu — libellé, référence client, format commandé
    gpr_ff    sa fiche de fabrication — machine, laize matière, outils, matière
    out_dec   l'outil de découpe — LA source de la géométrie
    mat_mat   la matière — support, adhésif, protecteur, grammage
    gpr_ff1   l'impression — pantone, anilox, composition, tête par tête

**`out_dec` est la table qui compte.** Vérifié sur la fiche papier de 623/0014,
outil 2796 : `ftl`/`fta` = 104,5 × 148,4, `ray` = 6, `ftl+espl` / `fta+espa` =
107,75 × 152,4 (le module), `espl` = 3,25 (latéral int.), `espa` = 4
(horizontal), `espl/2` = 1,625 (latéral ext.), `nbd` = 192 dents, `nbl` = 4 de
front, `nba` = 4 d'avance, `eps` = 52. Tout concorde au centième — et c'est ce
relevé que `tests/test_of_creation.py` rejoue.

`nbl` alimente `outil1_nb_front`, **jamais** `mod_nb_front`. Et la colonne
« Laize » de l'outil sur le papier est celle de la BOBINE (`gpr_ff.laimat`),
pas la laize développée de l'outil (`out_dec.lt`) : 440 contre 443,75.

Trois précautions à ne pas retirer :

- **Un zéro de RVGI n'est pas une valeur.** `laiout = 0`, `nbcoul = 0`,
  `ray = 0` sont des cases vides ; les recopier écrit un zéro qui se lit
  ensuite comme vérifié.
- **On ne remplit que les cases vides.** Une fiche corrigée par l'atelier a
  raison contre l'ERP.
- **Chaque champ dit d'où il vient.** `provenance` nomme la table, l'écran
  l'affiche. `gpr_ff` ne couvre que 585 articles sur 7 688, et la plupart de
  ses lignes datent d'avant 2010 : c'est un service rendu, jamais une promesse.

### Rattacher une commande remplit l'OF

Une ligne de commande porte un article, et l'article porte la moitié de l'OF.
`prefill_of()` le rend au moment où l'ADV coche la ligne — mais **seulement si
les lignes cochées portent UN SEUL article**. Deux articles dans un même OF,
c'est un regroupement décidé en connaissance de cause : en prendre un au hasard
serait pire que ne rien faire.

Les libellés de `fic_art` ne sont pas de la décoration :

    libc2  « Therm. Eco. Permanent, M. 76, Enr. Ext. »   matière, mandrin, enroulement
    libc3  « Bobine de 300 étiquettes, M. 25. »          LE conditionnement de l'OF
    libc4  « Carton de 16 bobines »                      nb bobines / carton

`libc3` est mot pour mot ce que l'OF imprime — vérifié sur 24/0023 (« Paravent
de 1000 plis de 4 étiquettes ») et 1164/0058. Ce sont des PHRASES : les motifs
d'extraction sont ancrés au plus court et tout ce qui en sort est marqué
`libellé` dans la provenance, parce qu'une extraction se trompe silencieusement
là où une colonne vide se voit.

**Le repli sur l'OF précédent n'est pas un bonus, c'est ce qui rend la
fonction utilisable.** `gpr_ff` ne couvre que 585 articles sur 7 688 — 58 des
125 articles en commande ouverte au 04/09/2026. Pour les autres, MySifa a déjà
fabriqué le produit : `_completer_depuis_mysifa()` reprend le dernier OF de la
même référence, sans jamais écraser ce que RVGI a répondu, et la provenance
nomme l'OF repris (« OF 9931861 »). `_REPRISE_OF` liste ce qui décrit le
PRODUIT ; quantités, dates et numéro en sont exclus — une quantité recopiée
d'un OF précédent part en production.

---

## La modale OF charge l'OF entier, pas la ligne de liste

`GET /api/of/{id}` existe pour ça. `/api/of/list` ne renvoie qu'une vingtaine
de colonnes sur soixante ; la modale en poste quarante-deux. Ouverte sur une
ligne de liste, elle affichait vides la laize, la glassine, la réf. adhésif et
tout l'outillage — et « Enregistrer » les écrivait à NULL, parce que
`autoriser_effacement=True` traite un champ vidé comme une décision humaine.
Ce qu'il est, quand le champ a réellement été montré à un humain.

---

## Le modèle vierge de l'OF — `data/of_template.pdf`

Un OF sans PDF (venu d'Access, ou saisi dans MySifa) s'imprime en posant ses
valeurs sur `data/of_template.pdf` : l'OF réel de l'atelier dont toutes les
valeurs ont été retirées, le cadre, les libellés et les aplats de couleur
conservés. `app/services/of_pdf_generator.py` porte, case par case, les
coordonnées relevées sur le document d'origine — ce ne sont pas des réglages
esthétiques, les déplacer sort le texte de sa case.

Le modèle est en **A4** (595,28 × 841,92). La première version du générateur
supposait du US Letter : 46 points de décalage cumulés en bas de page.

**L'OF se corrige directement à l'écran** (décision du 18/11/2026). Au-delà de
900 px, la fenêtre pose une vraie case sur chaque valeur, aux positions de
`_CHAMPS` (`cases_du_modele()`, `GET /api/of/modele`), sur `data/of_modele.png`.
Les cases se calent sur les cadres du modèle (`data/of_modele_cadres.json`), et
tout cadre vide qu'aucun champ n'occupe devient une case libre
(`of_imports.cases_libres`, JSON), imprimée à cet endroit. Refaire le modèle PDF
impose de relancer `scripts/of_modele_ecran.py`, qui refait l'image et les cadres. Une case imprimée ajoutée à
`_CHAMPS` s'ajoute aussi à `OFE_FEUILLE` (`mysifa_prod_core.js`) ; le test le
vérifie. Sous 900 px, le formulaire reste.

Piège : `merge_page` colle la surcouche à la suite du flux du modèle, qui finit
par « … W* n Q » sans retour à la ligne. Collé au « Q » qu'ouvre pypdf, cela
donne l'opérateur « QQ », que ne connaît aucun lecteur — et la page s'affiche
alors SANS aucune valeur, sans la moindre erreur côté serveur.
`_terminer_le_flux()` ajoute l'octet manquant. Refaire le modèle un jour sans
cette précaution redonnerait le même symptôme, très difficile à relier à sa
cause.

---

## Nombre de fronts — `outil1_nb_front`, jamais `mod_nb_front`

Le nombre de fronts est au **dénominateur** du métrage :

    métrage = qte_étiquettes ÷ nb_fronts × mod_longueur ÷ 1000

S'y tromper d'un facteur 18 multiplie le besoin en frontal par 18.

**Constat du 7 août 2026, base de production :** `mod_nb_front` vaut 1 sur
**878 fiches sur 909**. Ce n'est pas une valeur, c'est un champ que personne ne
remplit. Le vrai nombre de fronts est `outil1_nb_front` — les poses de l'outil
de découpe — confirmé par la géométrie sur **868 fiches sur 909**.

Conséquence avant correction : les 585 OF sans métrage (sur 745) passaient par
le repli géométrique et sortaient un besoin surestimé d'un facteur égal au vrai
nombre de fronts. Un dossier est ressorti à **55 823 km de frontal**, dix fois
le total d'un mois entier.

`app/services/coherence_fiche.py` porte les deux fonctions :

- `nb_fronts(ft, laize_of)` — la valeur à utiliser et sa provenance. Ordre :
  `outil1_nb_front`, puis `mod_nb_front` s'il est > 1, puis la géométrie.
- `controler(ft, laize_of)` — vérifie que la fiche boucle, et chiffre le
  facteur d'erreur.

**L'identité qui rend le contrôle possible**, et qui ne demande aucune source
extérieure :

    nb_fronts ≈ laize_bobine ÷ laize_module

La laize de l'OF prime sur celle de la fiche : c'est la bobine réellement
montée. `eti_laize` est la largeur de l'ÉTIQUETTE, jamais celle de la bobine —
les confondre redonne un nombre de fronts de 1.

`GET /api/stock/besoins-matieres/fiches-incoherentes` liste les fiches à
corriger, classées par facteur d'erreur puis par nombre de dossiers concernés.

**On ne corrige jamais d'office.** Une fiche fausse se répare dans Access, à la
source. Compenser en silence à chaque lecture cacherait le problème pendant que
les commandes continuent de partir de travers.

Test : `python3 tests/test_coherence_fiche.py` (fiches réelles relevées en
production).

---

---

## Choisir LA fiche d'un produit — `app/services/fiche_choix.py`

Un produit a souvent une fiche par machine (« 1220/0001 - COHESIO1 - Laize
470 » / « … COHESIO2 - Laize 570 »). Le planning écrit « Cohésio 2 », Access
« COHESIO 2 » ou « COHESIO2 » : comparées en `LOWER(TRIM())`, elles ne sont
JAMAIS égales, et le repli prenait la plus petite id — la fiche de l'autre
machine, avec un autre outil et un autre nombre de fronts (constat du
17/09/2026, dossier 9931675+996).

- Python : `choisir_fiche(conn, ref, machine, laize, reference)` ou
  `meilleure_fiche(candidates, …)`. Ordre : référence complète identique, puis
  machine + laize, machine, laize, fiche sans machine / « COHESIO » générique.
  **À rang égal, la plus récente** (`recence()` : `date_modif`, `date_import`,
  id) — jusqu'au 18/11/2026 c'était la plus petite id, donc la plus ancienne.
  En SQL : `ORDER BY …, ft.date_modif DESC, ft.date_import DESC, ft.id DESC`.
- SQL : `sql_cle_machine("ft.machine")` produit l'expression équivalente, en
  SQL pur (pas de fonction Python enregistrée — elle manquerait hors `get_db()`).

❌ `LOWER(TRIM(machine)) = LOWER(TRIM(?))` pour départager des fiches.
Restent à convertir : `expe_departs.py` et `expe_pilotage.py` (jointure `km.mk`).

## Un OF sans PDF se complète depuis sa fiche — `app/services/of_depuis_fiche.py`

L'aperçu d'un OF Access ou MySifa (`/api/of/{id}/pdf-preview`) passe par
`completer_of()` : produit retrouvé par l'OF, sinon par le dossier relié,
sinon par la commande RVGI (un seul article, sinon rien) ; cases VIDES
complétées — machine, laize, matière, outils 1 et 2, mandrin, conditionnement,
cartons, palette, particularités. Lecture seule : rien n'est écrit en base.
La case Réf. porte la clé produit, jamais le numéro d'OF ni le libellé
complet de la fiche (qu'Access envoie aussi dans `format`).

## Fiche manquante : l'ADV la signale

Environ 40 % des articles commandés n'ont pas de fiche (relevé du 19/11/2026).
Le bouton « Signaler la fiche manquante » de la fenêtre OF appelle
`POST /api/of/signaler-fiche-manquante`, qui crée une tâche (type support,
module prod) assignée aux superadmins par `creer_tache_pour()`, avec article,
désignation, commande, quantité, délai, fiches du même client et OF déjà faits.
Un article déjà signalé et pas traité ne crée pas de seconde tâche.

## Relier un OF à un dossier : `_promote_of_link`, jamais un UPDATE direct

Le slot lit `planning_entries.of_import_id`, l'œil « Voir l'OF relié » lit
`planning_of_links`. Le pont Access écrivait la colonne seule : 102 dossiers
divergeaient. Migration `realigner_liens_of_planning` pour l'existant.

## Le pont copie TOUT Access — `app/services/access_brut.py` (22/12/2026)

Les scripts du poste Windows envoient chaque ligne entière (`brut`), sans choisir
les colonnes : la table `access_brut` la garde (`fiches`, `of`, `table:<base>/<table>`).
La correspondance avec les colonnes de MySifa vit **côté serveur**
(`access_brut.FICHE`, `OF`) : afficher une donnée de plus ne demande plus de toucher
au poste Windows. Sans case sur la feuille, une donnée se montre dans « Hors fiche »
(`AUTRES_FICHE`, lecture seule). Seul l'objet OLE `fichier` (image incorporée) n'est
pas copié ; tables système, tables RVGI liées (miroir existant) et colonnes de mots de
passe non plus. `dia_ext` et `poids` acceptent du texte (« Maxi 200 mm »).

Les deux scripts lisent leur clé dans `MYSIFA_API_KEY_PONT` (droit `of:write`), à
défaut dans `MYSIFA_API_KEY` : sur le poste, celle-ci porte la clé de l'import des
devis, refusée par le pont (403 constaté le 22/12/2026). `access_sync_fiches.py`
n'envoie que les fiches modifiées depuis `DATE_DEPUIS` (01/01/2025) : sans cette borne
fixe, il créerait dans MySifa environ 4 200 fiches remontant à 2001.

`access_sync_of.py` copie aussi toutes les autres tables d'`of.mdb` et de la base des
fiches. Angle, CP, hauteur, nb tours, vitesse, pression et fournisseur d'un outil
viennent de là (`outil_access`) : tables `outil_COHESIO` et `outil_DSI`, reconnues à
leurs noms de colonnes (`_COL_NUMERO` / `_COL_OUTIL` : « Code outil », « Angles coupe »,
« vitesse-1 »…). Une colonne renommée dans Access est à ajouter là, sinon ses cases
restent vides sans erreur. Lignes contradictoires : case vide (un même numéro existe
parfois en COHESIO et en DSI). Vitesse et pression à 0 : non renseignées dans Access,
donc vides. Pas de `LIMIT` sur la recherche : un numéro court se retrouve dans des
milliers de lignes. Ne pas déduire le fournisseur de
RVGI (outil 1986 : WINK dans RVGI, Maxcess sur l'OF Access), ni calculer « Nb tours »
(sens non vérifié). Test : `python3 tests/test_access_brut.py`.

## Sync des fiches : par empreinte, plus par `modif`

`modif` est une date sans heure : une fiche corrigée le jour même d'un
passage n'était jamais renvoyée (1341/0012, dupliquée de 1341/0008 puis
corrigée l'après-midi). `access_sync_fiches.py` compare désormais une
empreinte du contenu (`sync_fiches_empreintes.json` à côté de la base).

**Fraîcheur des fiches Access** (19/11/2026) : le pont
(`scripts/access_sync_fiches.py`, poste Windows, 11 h et 17 h) envoie à
chaque passage un compte rendu `POST /api/bridge/passage` (table
`ponts_passages`), même sans fiche modifiée. MyProd › Fiches techniques
l'affiche (`GET /api/fiches-techniques/actualisation`). Tant que le script
n'est pas redéployé sur le poste, seule la dernière fiche reçue est connue
(création ou mise à jour via `documents_valeurs_historique`).

**Scans d'OF** (19/11/2026) : `scripts/of_scans_import_quotidien.py` rend
compte de chaque passage de la même façon (pont `scans`, clé `scan:write` ;
`PONTS` de `api_bridge.py` donne le droit exigé par pont), y compris un
dossier introuvable (1 erreur). Le sous-titre de MyProd › Scans d'OF affiche
le dernier import (`GET /api/of/scans/actualisation`), « il y a N jours » au
delà de 3 jours. Constat : 473 scans importés en une fois le 26/08/2026, plus
rien ensuite, l'import quotidien n'ayant jamais été planifié. Liste des OF :
icône de scan active s'il y en a un, orange « scan attendu » si l'OF est
terminé au planning (`termine` de `/api/of/list`), sinon rien.

## L'OF et la fiche se contredisent — `app/services/of_fiche_accord.py`

Constat du 18/11/2026, dossier 9932921 : fiche 1341/0012 dupliquée de la
1341/0008 (DSI, 100 x 99,6, Vélin H400) face à un OF Cohésio 1, 110 x 150,
PP 95µ. Le contrôle ne comparait que des ids de matière (vides sur tout
document Access) et la quantité au mille.

- `comparer(of, fiche)` : machine (`cle_machine`, « COHESIO » générique
  toléré), format (libellé, sinon `eti_laize` x `eti_longueur`, tolérance
  `ACCORD_FORMAT_TOLERANCE_MM`, sens indifférent), matière (id si les deux en
  ont, sinon famille du libellé : `FAMILLES_MATIERE` de `config.py` ; un
  libellé sans famille ou à deux familles ne conclut rien), laize, quantité
  au mille. Un champ vide d'un côté n'est pas comparé.
- `verdict()` : **le document le plus récent fait foi**. OF : max de
  `date_creation` et `date_import`. Fiche : max de `date_modif` et de la
  dernière correction manuelle journalisée. À date égale, l'OF. Deux écarts
  parmi machine / format / matière = « fiche d'un autre produit ».
- `fiche_affichee()` : quand l'OF fait foi, ses valeurs remplacent celles de
  la fiche **à l'affichage seulement**, sur les champs en écart. Le PDF
  (`/api/fiches-techniques/{id}/pdf-preview?of_id=`) les marque « (OF) » et
  porte un bandeau rouge. Décision d'Eugène : alerte + le plus récent fait
  foi à l'écran. Besoins matières et déstockage lisent toujours la fiche en
  base — on ne corrige jamais d'office, la fiche se répare à la source.

Le planning (`/api/of/planning/{id}` → `fiche_accord`) affiche l'écart
au-dessus des onglets OF / Fiche ; la règle de cohérence `documents.of_fiche`
utilise la même comparaison. Test : `python3 tests/test_of_fiche_accord.py`.

## Du nouvel OF au planning — `app/routers/of_planning.py`

Demande d'Eugène (22/11/2026) : « ajouter / modifier un dossier de prod au
planning à partir d'une création d'OF ». La fenêtre OF porte une étape
« 4 · Planning » (`ofePlanHtml`, ids en `ofp-` pour rester hors de l'historique
de l'OF). `POST /api/of/planning/candidats` cherche le dossier, le plus sûr
d'abord : déjà relié à l'OF, même numéro d'OF ou de dossier, mêmes lignes de
commande RVGI ; aux deux derniers rangs, seulement en attente ou en cours (un
dossier terminé sur la même commande est une production passée). Il rend les
écarts que l'OF reporterait : numéro d'OF, référence produit, délai, laize,
format. Jamais la machine ni la place. Un délai imposé ne bouge pas ; un
dossier en cours ou terminé est relié, jamais modifié. Nouvel OF : écarts
cochés par défaut ; OF déjà relié : rien sans case cochée. Fiche contestée
(elle ne correspond pas aux commandes, `m._controle.ok === false`) : rien
n'est coché d'office non plus, et l'étape le dit (`ofePlanContestee`).

`POST /api/of/{id}/planning` part APRÈS l'enregistrement de l'OF : une erreur
de planning ne le bloque jamais. `relier` passe par `_promote_of_link` et pose
`of_link_user_managed` ; `creer` reprend `of_dossier_prefill`, « à placer » par
défaut (ou en fin de file), durée 8 h comme l'ajout manuel. Réservé aux rôles
du planning (`is_admin`) : les autres voient l'étape en lecture seule. La
recherche n'entre pas dans le journal (`SKIP_PREFIXES`), le geste si.
Test : `python3 tests/test_of_planning.py`.

**Panneau OF d'un dossier sans OF, au planning** (refonte du 22/11/2026) :
trois actions — « Créer l'OF » (MyProd dans un nouvel onglet,
`/prod?page=of&of=dossier-<id>` → `openOfDepuisDossier` : numéro et délai du
dossier posés comme tapés, commandes du dossier, fiche par `choisir_fiche`),
« Relier un OF existant » (correspondances d'abord : même numéro, même
commande, même produit — `GET /api/of/planning/dossier/{id}`), « Importer un
PDF ». Le sélecteur se clique à la ligne, sans case à cocher, et dit à quel
dossier un OF est déjà relié. Au retour sur l'onglet du planning, le panneau
se recharge.

**Supprimer un OF relié** (22/11/2026) : la base n'applique pas `ON DELETE
CASCADE` (`PRAGMA foreign_keys` désactivé). `DELETE /api/of/{id}` et
`/api/of/bulk` passent donc par `of_planning.detacher_of()` AVANT d'effacer :
liens retirés (le trigger met l'OF suivant en tête, sinon `of_import_id` =
NULL), scans gardés sans id, rattachements de commande de l'OF retirés. La
confirmation nomme les dossiers touchés (`POST /api/of/suppression/apercu`),
et chaque dossier reçoit une ligne dans l'historique de sa machine
(« OF X supprimé », OF actif ou « aucun, dossier sans OF »).

**Un OF déjà produit ne se réutilise pas** (22/11/2026, `of_planning.etat_des_of`).
Un OF sert légitimement plusieurs passes d'une même production (9931710 :
4 dossiers ; 9932304 : DSI puis Repiquage) : elles portent la même référence
de dossier et naissent avant la fin de la précédente. Vu depuis un dossier,
un OF est `deja` (relié ici), `passe` (même référence), `en_cours` (sur un
dossier en attente ou en cours), `recent` (dernière passe terminée depuis
moins de `JOURS_PRODUIT` = 14 j, fin réelle = opération 89), `produit` (scan
d'OF terminé, ou tous ses dossiers terminés depuis plus de 14 j sous une autre
référence), `ancien` (jamais planifié, créé il y a plus de 90 j) ou `libre`.
`produit` est refusé (409) par `verifier_reutilisable` sur les trois chemins
de rattachement : panneau du planning (`/api/admin/planning-of-links`),
étape 4 de l'OF, Besoins matières. Le sélecteur du planning ne montre plus
d'« OF récents » : ses correspondances (« même produit » seulement pour un OF
libre de moins de 30 jours), puis la recherche
(`/api/of/planning/dossier/{id}/recherche`), avec l'état de chaque OF.
Cas existant au 22/11/2026 : OF 1153/0005 - 01/04/26 (produit jusqu'au
29/06) relié au dossier « Stock 1153/0005 » en attente.

**Le même produit ne relie plus d'office** (22/11/2026). L'étape 3 de
`_lookup_of_candidates` (dossier sans numéro d'OF : « Stock … », « Marché
… ») rendait un match « certain » dès qu'un seul OF portait le même produit,
et `/api/of/planning/{id}` le persistait (`created_by = 'auto_lookup'`) à la
simple ouverture du panneau, quelle que soit la date. Elle ne rend plus que
des candidats (« Mappings à valider »), sans les OF `produit` ni `ancien`.
Liens posés ainsi et encore à produire au 22/11/2026 : « Stock 1153/0005 » ↔
1153/0005 - 01/04/26, « Marché 779 » (DSI) ↔ « Solde marché 662+703 » (2025).

**Le dossier complète l'OF** (26/11/2026). À l'étape 4, un OF sans délai
prend la date de livraison du dossier proposé (`ofePlanReprendre`, une fois
par dossier, annulable par la flèche, mention dans la fiche du dossier). Les
dossiers ne gardent presque jamais leur commande RVGI (4 sur 65 à produire) :
`commande_du_dossier()` la retrouve par le numéro (« 9932911 », « … ligne 2 »,
« … - L1 »), ligne citée ou ligne de l'article du dossier, jamais au hasard ;
« Stock … » et « Marché … » n'en ont pas. « Créer un OF » propose « Partir
d'un dossier du planning » (`actionsExtra` du sélecteur RVGI,
`GET /api/of-planning/dossiers-sans-of` — hors de `/api/of/planning/…`, que
`/api/of/planning/{entry_id}` capterait). Une case de date vide n'affiche plus
la date du jour grisée de Safari (`data-vide`), l'étape 2 dit « à choisir ».

**Réservations « ???? »** (26/11/2026). Le planificateur réserve un créneau
avant d'avoir le numéro en tapant « ???? » (ou « XXXXXXX ») comme référence :
`reference_a_venir()` (motif `REFERENCE_A_VENIR_MOTIF` de `config.py`). Elles
s'affichent « Réservation · numéro à venir », ne préremplissent pas le numéro
d'OF (sinon l'OF naissait « ???? »), et l'étape 4 les retrouve par le dossier
de départ (`dossier_depart`, raison « Dossier de départ »). Pour une réservation
seulement, l'écart « Référence dossier » est proposé et coché : la référence
prend le numéro de l'OF, refusé si un autre dossier à produire le porte. Un
vrai numéro de dossier ne se renomme jamais depuis l'OF.

**Une fenêtre, deux départs** (26/11/2026). « Créer un OF » ouvre le sélecteur
RVGI avec une bascule en tête : « Depuis une commande » / « Depuis le planning »
(option `vues` de `mysifa_rvgi_picker.js`, liste peinte par
`ofeDossiersMonter`). Plus de seconde fenêtre par-dessus. La liste signale un
dossier dont le numéro est déjà porté par un OF non relié (`of_existants` de
`/api/of-planning/dossiers-sans-of`) : le relier plutôt qu'en créer un second.

**Planning, dossier sans OF** (26/11/2026). Les OF qui correspondent au dossier
(`_ofs_suggeres` : même numéro, même commande dans le numéro — « 9932957 »
trouve « 9932957 - L1 » —, mêmes lignes RVGI, même produit récent et libre)
sont proposés d'office en tête du panneau, avec « Relier » (`_ofpProposition`).
Plus de carte « Relier un OF existant » : il reste Créer, Importer, et un lien
de recherche par numéro. L'onglet Fiche technique charge son PDF à la
première ouverture (`data-src`) : chargé masqué, Safari l'affichait en vignette.

**Scan d'un OF depuis sa ligne** (26/11/2026, dans la colonne Dossier depuis le 28/11/2026, `ofLigneScan`) :
« Scan reçu ↗ » ouvre le PDF ; « Scan attendu · Déposer » = OF terminé (tous ses
dossiers le sont) sans scan, le clic dépose un PDF rattaché à CET OF
(`of_import_id` de `POST /api/produits/documents`, `of_impose` de
`_enregistrer_scan` : dossier terminé de l'OF, référence de l'OF, nom du fichier
ignoré). Un scan déjà reçu mais orphelin (« À rattacher ») redéposé ainsi est
rattaché au lieu d'être refusé comme doublon. Test : `tests/test_of_scans.py`.
Mauvais fichier (29/11/2026) : « Supprimer » (liste des OF, et Scans d'OF ›
À rattacher) appelle `DELETE /api/produits/documents/{id}` : ligne et PDF local
effacés, geste tracé au journal (OF, fichier). Le dossier de secours n'est jamais
touché (sur v1, c'est celui de la prod). « Remplacer » dépose le nouveau PDF puis
supprime l'ancien. Un scan légitime mais inexploitable s'écarte toujours ; un scan
`ecarte` n'est plus celui de l'OF (`_SQL_SCAN_DE_OF`).

**Scans d'OF : onglet « Attendus » et tri** (28/11/2026). L'onglet liste les OF
terminés (tous leurs dossiers) sans scan, du plus récemment terminé au plus ancien,
chacun avec « Déposer le scan » (`_of_attendus`, `GET /api/produits/documents/attendus`,
adresse `?page=scans&sous=attendus`). Le tri des scans normalise `date_document`,
qui mêle « 30/06/2026 » et l'ISO (`_SQL_DATE_TRI`) : trié comme du texte, l'ordre
suivait le jour du mois.

**Dépôt par nom de fichier : OF d'une ligne** (28/11/2026). Sans OF au numéro
exact, `_of_par_ligne_ou_produit` cherche les OF dont le numéro contient celui du
nom (« 9932957 » → « 9932957 - L1/L2/L3 ») et départage par la ligne lue dans le
nom (`analyser_nom_scan` → `ligne`), sinon par le produit (référence de l'OF ou
ligne RVGI). Un seul candidat, ou rien. Vaut pour la zone de dépôt et l'agent.

**« Mappings à valider »** (28/11/2026). Dossiers À PRODUIRE sans OF dont le
rapprochement automatique trouve plusieurs OF (`_iter_pending_planning_rows`,
terminés exclus). Chaque candidat porte son produit (`produit_de_l_of`), le
verdict même produit / autre produit, son état (`etat_des_of`, un OF produit
n'est pas choisissable) ; le dossier a son aperçu. « Relier les OF cochés »
passe par `/api/of/{id}/planning` (action `relier`), comme partout ailleurs.

**Un seul onglet « Dossiers sans OF »** (29/11/2026). « Mappings à valider »
en est devenu le premier groupe (les mêmes dossiers étaient comptés et montrés
deux fois) : 1. OF trouvés, à confirmer (précochage du seul ✓, « Relier tous
les ✓ ») ; 2. Aucun OF trouvé (« Créer l'OF » = `openOfDepuisDossier`, « Chercher
un OF ») ; 3. Réservations « ???? ». Un groupe à la fois, choisi par une bascule
(adresse `groupe=trouves|aucun|reservations`, défaut : le premier non vide).
`?sous=pending` mène à `sansof`.
Carte d'une réservation (29/11/2026, `carteReservation`) : client + étiquette
« Réservation » (jamais les « ???? »), format, laize, machine, date de passage
(`passage`, `jours_avant_passage`), livraison, auteur, exigence. Triées par
passage. `urgent` = passe en machine dans `RESERVATION_URGENCE_JOURS` (config,
7) jours ou moins : filet et mention « Commande attendue avant le… », pastille
du groupe rouge. Boutons : « Relier son OF » (sobre), « Créer l'OF » en lien
discret — rien ne pousse à créer l'OF avant la commande.
Le compteur `count` de `/api/admin/of-link-pending/count` = dossiers sans OF.

**« Créer directement un dossier de prod »** (liste des OF, 26/11/2026). Le
préremplissage (`/api/of/{id}/dossier-prefill`) dit d'abord ce que l'OF a déjà :
`dossier_existant` (dossier à produire relié) → le bouton l'ouvre au planning,
jamais de second dossier ; `bloque` (OF produit) → refus ; `correspondants`
(`candidats()` hors dossiers reliés à un autre OF). Sinon, une fenêtre s'ouvre
TOUJOURS avant de créer (28/11/2026) : dossiers qui correspondent, puis tous les
dossiers à produire sans OF, chacun « Relier » d'un clic (action `relier`, les
écarts se signalent ensuite par la concordance) ; « Créer un nouveau dossier »
au pied. `candidats()` trouve aussi la commande lue dans le numéro (OF
« 9932957 - L1 » → dossiers « 9932957 »), sauf une autre ligne citée des deux côtés.

**Produit d'un OF du pont Access** (28/11/2026). Le pont range le numéro dans
la référence (« 9932957 - L1 ») : `produit_de_l_of()` prend alors le produit des
lignes de commande rattachées, sinon de la ligne RVGI que désigne le numéro
(ligne 1 de 9932957 → 1013/0292), un seul article ou rien. `valeurs_completes()`
l'utilise pour relier, la concordance et l'aperçu : un numéro n'est jamais
écrit comme produit d'un dossier, et les dossiers d'une même commande se
départagent (« même produit » en tête de la fenêtre « Relier ou créer »). Machine reconnue par `cle_machine` (« COHESIO 1 » = « Cohésio 1 »).

**Concordance OF ↔ dossier en continu** (26/11/2026). Les écarts produit, délai,
laize et format entre un dossier À PRODUIRE et son OF de tête sont contrôlés à
chaque affichage, plus seulement au moment de relier (`concordance_paires`,
`concordance_dossiers`, `GET /api/of-planning/concordance?machine_id=`). Un champ
vide du dossier n'est pas un écart (à compléter), une « référence » d'OF qui
n'est pas une clé produit (« Stock 1153/0005 ») non plus. Affichage : pastille
« OF » rouge sur le créneau et dans la liste du planning (`concBadgeHtml`),
bandeau du panneau OF avec « Reporter les valeurs de l'OF sur le dossier »
(route de l'étape Planning, action `relier`), mention « Écart : … » dans la
colonne Dossier de la liste des OF. Tests : `TestConcordance`.

**« À relire » : absents ≠ écarts** (28/11/2026). Une case VIDE de l'OF ne
contredit pas la fiche : l'import (pont Access comme PDF) ne remplit jamais
outil, palette, particularités (vides sur les 1 155 OF), souvent ni glassine ni
adhésif, et l'aperçu les complète depuis la fiche. Elles se rangent sous
« Absents de l'OF » (replié, hors du compte des points à relire) avec « Tout
reprendre de la fiche » (`ofeReprendreAbsents`, une étape d'historique). Seules
les valeurs présentes des deux côtés et différentes restent « Écarts avec la fiche ».

**Numéros d'OF abrégés d'Access** (26/11/2026, `_of_tokens` de
`of_import.py`). 387 OF de la prod portent plusieurs commandes dans leur
numéro, souvent abrégées : « 9932913, 914, 915 et 916 », « 9932929-935-936 »,
« 9931056/57/58/59 », « 9931685/86/87+745/46 ». Chaque suite de 2 à 4 chiffres
complète le numéro qui la précède (9931745 puis 9931746). Jamais une référence
produit ni une date (« 1183/0030 », « 07/01 »), une cadence (« 2e »), une
ligne (« L2 ») ni un chiffre seul. La présélection SQL (`_sql_tokens`)
cherche aussi le début du numéro et sa fin abrégée : « 9932914 » trouve
« 9932913, 914 ». Test : `python3 tests/test_of_numeros_abreges.py` (cas réels).

## Retour de prod : consommations et case « Terminé » (09/12/2026)

Dans Access, à la fin d'un dossier, l'ADV recopie sur l'OF ce qui a réellement
été produit (colonne verte « Consommation », `t_of.consommation_…`) puis coche
`terminé`. MySifa reprend le même geste, avec les mêmes noms :
`of_imports.consommation_quantite`, `…_quantite_bobines`,
`…_metrage_necessaire`, `…_cartons`, `…_autre_carton`, `…_mandrins`,
`…_tubes` (texte, comme dans Access), et `termine` / `termine_par` /
`termine_le` (migration `of_retour_de_prod`, qui a repris les cases libres
déjà saisies).

- **« Terminé » se coche à la main, par l'ADV** (décision d'Eugène du
  09/12/2026). La fin de production au planning ne dit pas que le retour est
  saisi : elle ne coche rien. Cocher avec des consommations manquantes demande
  une confirmation, sans bloquer.
- `OF_RETOUR_FIELDS` est HORS de `OF_DATA_FIELDS` : la réimportation d'un PDF
  réécrit la ligne depuis `OF_DATA_FIELDS` et effacerait le retour.
- Consommations attendues (`RETOUR_ATTENDU` / `OFE_RETOUR_ATTENDU`) : les cases
  vertes dont le théorique est rempli. « Autres cartons » n'a pas de théorique,
  la case des mandrins n'est pas verte sur le modèle.
- `production_terminee(conn, of_id)` : tous les dossiers de l'OF terminés au
  planning. Elle déclenche le rappel (bandeau dans l'OF, cases vertes vides
  cerclées, « Retour de prod à saisir » dans la liste), jamais la coche.
- Liste des OF : `etat` = `non_planifie`, `a_produire`, `retour`, `termine`
  (case cochée), plus le filtre `scan_attendu` ; `source` et `machine`
  (`cle_machine`) filtrent aussi. `compte` donne le nombre par état. Adresse :
  `?page=of&etat=…&origine=…&machine=…`.
- **Archives** (09/12/2026) : `OF_SUIVI_DEPUIS` (`config.py`, défaut
  2026-12-01). Un OF non planifié ou en retour de prod dont la date la plus
  récente (création, fin du dernier dossier) précède ce jour passe en
  `archive` : ni retour ni scan attendus (`retour_attendu()` pour la fenêtre
  de l'OF). À produire et Terminés ne s'archivent pas. Au 09/12/2026 :
  1 113 archivés, 15 retours, 8 non planifiés.
- **L'écran ne montre que trois états** (décision d'Eugène, 09/12/2026) :
  Tous, Retour de prod à saisir, Terminés. Les autres valeurs de `etat`
  restent servies par l'API, sans bouton.
- **Le pont Access apporte le retour de prod** : `access_sync_of.py` envoie
  `t_of.[terminé]` et les sept consommations, `_retour_access()`
  (`api_bridge.py`) les écrit par `appliquer_maj` (une saisie MySifa est
  protégée). Access coché coche l'OF (`termine_par = 'Access'`) ; Access
  décoché ne décoche que ce qu'Access avait coché. Rien ne repart vers
  Access : un OF coché dans MySifa seulement reste à cocher dans Access.

**Proposition depuis les saisies** (11/12/2026, `app/services/of_retour_propose.py`).
`GET /api/of/{id}` rend `retour_propose` quand la production est terminée :
quantité = somme des `quantite_traitee` des 89 des dossiers de l'OF ; métrage =
écarts de compteur par cycle (règle de `dossier_stats._enrich_metrage`, 90
compris, calage compris). Bobines, cartons, tubes, mandrins : saisis nulle part,
jamais proposés. Un dossier qui porte un autre OF ne propose rien. Le bandeau
de l'OF montre la proposition et « Reprendre dans les cases vertes » remplit les
seules cases vides (une étape d'historique) ; rien n'est écrit sans « Enregistrer ».
Chaque case verte vide montre aussi sa valeur proposée en grisé (placeholder),
et la touche espace la recopie (`ofeAccepterPropose`), case par case.
**Retiré le 12/12/2026** (décision d'Eugène : les scans reviennent en prod, la
lecture suffit) : plus de ligne « Saisies MySifa », ni de « À vérifier », ni de bouton
« Reprendre », ni de valeur grisée, ni de touche espace. Seul le scan remplit les cases
vertes. `retour_propose` reste servi par l'API : il nourrit `saisies_croisees`.

**Un OF venu d'Access se complète depuis sa fiche à l'ouverture** (12/12/2026,
`ofeCompleterDepuisFiche`). Le pont n'envoie qu'une vingtaine de champs ; Access
imprime le reste (conditionnement, carton, mandrin, palette, particularités) depuis
la fiche. À la première ouverture d'un OF dont la source n'est pas `mysifa` et qui
n'est pas terminé, les cases VIDES reçoivent la valeur de la fiche, et les calculées
vides (levées) le calcul de `/api/of/proposition`. Rien n'est écrit sans Enregistrer ;
une étape d'Annuler retire tout. Restaient absents de MySifa jusqu'au 22/12/2026 (voir « Le pont copie TOUT Access ») : angle, CP, nombre de tours,
vitesse, pression, fournisseur d'outil et « Autres outils disponibles » (table d'outils
Access non synchronisée), et « Bobinettes complètes » (règle Access inconnue).
Décimales de la feuille (12/12/2026, `OFE_DECIMALES_FEUILLE`) : métrage entier, qté au
mille et adhésif en kg à une décimale, comme l'imprimé (Access envoie « 46938,2758 »). Affichage
seulement : la valeur exacte (`data-exact`, `ofeValeurCase`) part au calcul, à l'historique et à
l'enregistrement tant que la case n'est pas retouchée.


**Lecture du scan de l'OF** (11/12/2026, `app/services/of_scan_lecture.py`).
L'atelier écrit les consommations à la main sur l'OF papier, l'ADV les recopie
dans Access : le scan porte donc exactement le retour de prod. Le modèle
(`OF_SCAN_LECTURE_MODELE`, coupé par `OF_SCAN_LECTURE_ACTIVE`) lit les sept cases
vertes, une fois par scan, gardée dans `of_scan_lectures` (migration du même
nom) ; « Relire » force un nouvel appel. `GET /api/of/{id}` rend `scan_id` et
`retour_scan` sans appel ; l'écran lance `POST /api/of/{id}/lire-scan` à
l'ouverture d'un OF en retour attendu dont le scan n'a pas été lu. Le scan
prime sur les saisies (`ofePropositions`), case par case.
**Le scan remplit les cases vertes d'office** (décision du 11/12/2026 : « gain de
temps immédiat et sûr », l'ADV recopie le scan de toute façon). `ofeAppliquerScan` :
cases vides seulement, une fois par lecture (`m._scanApplique`), une étape
d'historique, « Terminé » pas coché ; rien n'est écrit sans « Enregistrer ».  Coût suivi dans
Usage IA (fonction `of_scan`).
Un OF hors suivi (archivé) qui a un scan et « Terminé » pas coché garde un
bandeau « Retour de prod. » avec « Lire le scan » : lecture à la demande, jamais
d'office (coût), et `scan_id` / `retour_scan` sont rendus même sans production
terminée au planning.
Une lecture en échec reste en base (`erreur`) mais `GET /api/of/{id}` ne la
rend pas : elle se refait. Modèle par défaut `claude-sonnet-5-5` (le
`claude-sonnet-4-5-20250929` hérité de `DEVIS_IA_MODELE` est retiré depuis le
30/11/2026 : 404). Les modèles 5.5 refusent aussi l'outil imposé
(`tool_choice` « tool » / « any » : 400) : `tool_choice auto` et la consigne exige
l'appel, comme FSC, devis et e-mails commandes ; `max_tokens` assez large pour
la réflexion, toujours active.
**L'OF imprimé contre l'OF de MySifa** (12/12/2026, `ecarts_imprime`). La lecture
relève aussi l'imprimé (théoriques étiquettes, bobines, métrage, levées,
conditionnement, machine) et les corrections manuscrites hors cases vertes, rangés
sous `imprime` dans le JSON de la lecture (sortis des `valeurs` à la relecture : les
cases vertes n'en voient rien). Écart d'au moins une unité : bandeau rouge « OF imprimé
différent de celui de MySifa ». Constat M759 + 9932338 - L3 : PDF importé le 27/07 en
bobines de 15 000, atelier sur une réimpression en 14 000 (96 bobines, 1 344 000) ; le
pont Access ne rattrape pas, l'import PDF marque tous les champs saisis. Les lectures
d'avant n'ont pas l'imprimé : « Relire ».
**Onglet « Scan OF »** (12/12/2026, demande d'Eugène). Un OF qui a un scan (`scan_id`)
porte un troisième bouton dans la bascule OF / Fiche technique : le PDF du scan, chargé à
la première ouverture, pour recopier sans quitter la fenêtre. Il se superpose à la vue OF
ou fiche (`m._scanVue`, `ofeVueCourante`). Adresse : `&of_vue=scan` (pas `vue`, déjà pris
par d'autres pages de MyProd).
Le scan s'affiche en images page par page (`GET /api/produits/documents/{id}/page/{n}.png`,
pypdfium2, `scan_pages` de `GET /api/of/{id}`), à pleine largeur dans le défilement de la
fenêtre comme la feuille de l'OF : un PDF en cadre gardait son propre ascenseur.
**Le métrage ne se recalcule pas** (relevé sur 5 scans Cohésio, juin-juillet
2026) : le métrage écrit vaut +5 à +20 % du théorique et -10 à -19 % de
l'écart de compteur (9931997 : 28 334 écrits, 23 514 théo., 34 871 au
compteur ; 9932018 : 76 371 / 72 549 / 84 370). Aucune saisie ne situe la
fin du calage (pas de compteur sur le 03). La quantité écrite est le plus
souvent le théorique recopié. Test : `python3 tests/test_of_scan_lecture.py`.

**Scans d'OF → OF d'origine** (11/12/2026). `GET /api/produits/documents` rend
`of_id` : OF relié, sinon même numéro, sinon le SEUL OF dont le numéro contient
celui du scan. Plusieurs candidats : pas de lien. Cartes, tableau et aperçus du
scan portent « Voir l'OF ↗ » (`lienOf`, `/prod?page=of&of=<id>`, nouvel onglet).
Au 11/12/2026 : 259 scans sur 473 ; 104 n'ont pas de numéro lu.
Colonnes OF, Dossier, Production du tableau (12/12/2026, `_completer_depuis_of`) :
elles suivent l'OF trouvé (`of_id`) et le dossier du planning relié à cet OF, plus
seulement ce que l'import avait écrit (59 dossiers sur 473). Numéro d'OF et dossier
déduits s'affichent en retrait (`of_deduit`, `dossier_deduit`), machine du dossier
avant celle de l'OF. Affichage seulement. Les scans d'avant les saisies MySifa
(30/03/2026) restent en partie vides : leur production n'existe pas ici.
Colonnes (12/12/2026) : Date, OF, Production, Scan (dossier au survol de l'OF, affiché seul sans OF).
Un clic sur la Production ouvre la production du dossier (`openProductionDossier`, panneau
« Données de prod » de `mysifa_donnees_prod.js`, route `/api/production/dossier-detail`), adresse
`production=<dossier>` ; MyProd seulement (`window.prodOuvrirProduction`). Plus de boutons (le numéro
d'OF et le nom du fichier sont les liens), plus de colonne Produit (la référence est dans le
nom du fichier) : sans produit lu, « À rattacher » s'affiche dans la colonne OF.
La même règle vaut dans l'autre sens (`SQL_SCAN_DE_OF`, `of_scan_lecture.py`) :
un scan non rattaché dont le numéro est contenu dans celui d'un seul OF est le
scan de cet OF (scan « 9932171 », OF « 9932171 - 172 - 173 -174 ») : liste, icône,
Attendus, lecture du retour de prod. 39 OF de la prod y gagnent leur scan.
**Toujours du même produit** (12/12/2026, `sql_produit_ok`). Une commande à
plusieurs lignes a un OF par ligne, souvent au même numéro (9932170 : cinq OF,
cinq produits) ; l'import prenait le plus récent et les cinq scans pointaient
l'OF de la L5. Les trois voies exigent désormais que le produit du scan
(`ref_produit_norm`) se lise dans `reference` ou `format` de l'OF (le pont Access
l'y range), sauf si l'un des deux n'en porte pas. À l'import, plusieurs OF au
numéro exact se départagent par la ligne ou le produit du nom
(`_of_par_ligne_ou_produit`), jamais au plus récent. Migration
`scans_of_autre_produit` (`corriger_rattachements`) : 11 scans de la prod
rattachés au seul OF du numéro portant leur produit (ligne du nom pour départager),
sinon détachés. Elle n'importe pas `produit_memoire` : une migration tourne
pendant le chargement de `database`, qu'il réimporterait à moitié chargé.
**Scans sans numéro de commande** (12/12/2026, `of_par_nom`). « Marché 726
960-0001 », « Stock 961-0008 », « 1153-0030 01-04-26 » : l'OF existe, numéroté
pareil. Candidats : les OF du produit du scan ; score de ressemblance du nom au
numéro (nombre de marché, date, mois/année, cadence, ligne, reliquat n°, genre
marché/stock/reliquat/solde, mots « box », « carton », « sonovente »…, pénalités
quand l'OF porte ce que le nom n'a pas). Au moins 2 points ; à égalité, le dernier
OF créé avant le scan s'il est seul, sinon rien. Branché à l'import et rejoué par
la migration `scans_of_par_nom` : 77 des 88 scans concernés de la prod, contrôlés
un à un sur les données réelles. Restent sans OF : plusieurs OF identiques
(« Stock 10/06/26 » × 3), ou nom sans indice (« OF STOCK 601-0161 »).
Un scan arrivé AVANT son OF est relié dès que l'OF existe : `rattraper_par_nom`
(une fois par minute au plus) rejoue `rattacher_par_nom` à l'affichage de la liste des scans,
de la liste des OF et de la fenêtre d'un OF. Les scans à numéro n'en ont pas besoin : leur OF
est cherché à chaque lecture.
Écart au théorique au-delà de `OF_RETOUR_ECART_ALERTE` (config, 20 %) : « À
vérifier » en rouge (relevé du 11/12/2026 : 9932872 saisi à 302 400 pour 91 800).
**Saisies passées sous le dossier d'une autre ligne** (12/12/2026, `saisies_croisees`).
Constat 9932170 : L1 et L3 saisies l'une sous l'autre (saisies L1 674 000 = scan L3).
Quand les saisies d'un OF s'écartent de plus de 10 % de son scan, on les compare aux
scans des autres OF de la même commande (numéro 99xxxxx) : égales à 3 % près →
« saisies probablement passées sous le mauvais dossier » ; et son scan aux saisies des
autres OF : à 10 % près → « production probablement saisie sous le dossier X ».
Lien vers l'autre OF. Rien n'est réattribué : les saisies se corrigent dans MyProd.
Test : `python3 tests/test_of_retour_propose.py`.

**Nombres à milliers des PDF d'OF** (11/12/2026). `[\d,\.]+` s'arrêtait à
l'espace des milliers : « Quantité bobines 3 080,00 » donnait 3 (une centaine
d'OF). `_NOMBRE` (`of_import.py`) lit « 3 080,00 », espaces insécables
compris. Migration `of_nombres_milliers_pdf` (`of_reprise_nombres.py`) : relit
le PDF des OF suspects (moins de 1 000 bobines, plus de 5 000 étiquettes par
bobine) et ne corrige que si la valeur est encore exactement l'ancienne
lecture, par `appliquer_maj` (validation retirée : la valeur de calcul change).
« Qté totale … kg » à milliers ne se lisait pas du tout : corrigé pour les
imports à venir, rien à reprendre. Test : `tests/test_of_nombres_milliers.py`.

---

## La fiche technique imprimée — `app/services/fiche_pdf.py` (22/12/2026)

Même mise en page que la fiche Access : positions, filets et aplats relevés
sur 1027/0008 et 965/0003. Pas de modèle figé comme l'OF, parce que les blocs
descendent quand un texte s'allonge. La feuille de saisie de l'écran en
découle (`cases_du_modele`). Ajouts de MySifa gardés : pastille d'encre,
colonne Couleur, grammage, bandeau d'écart avec l'OF.

- **Laizes croisées, voulu.** La colonne `laize_optimale` (`matlaizestandard`)
  est la largeur de la BOBINE, imprimée « L. optionnelle » par Access ;
  `laize_optionnelle` (`matlaize`) s'imprime « Laize optimale ». Ne jamais
  échanger les colonnes : besoins matières et OF lisent `laize_optimale`.
- **Une tête = deux lignes.** `tete2_*` est la seconde ligne de la Tête 1,
  `tete3_*` la première de la Tête 2.
- `remarque` est le bloc REMARQUES du bas, pas la remarque d'impression, que
  le pont ne transmet pas.
- Libellés sans valeur (Tolerance, Bobinettes complètes, Coins, Rempl…) : le
  pont n'envoie pas ces colonnes.

**Libellés de la feuille à l'écran (22/12/2026).** L'image du fond (OF et fiche)
n'a plus de texte : `feuilleTextes` écrit les libellés (`textes` du modèle) dans
la police des cases. Taille des textes : `feuilleTaille`, jamais `cqw` seul,
Safari lui applique deux fois le zoom de la page. Si `of_template.pdf` change,
relancer `scripts/of_modele_ecran.py` et commiter aussi `of_modele_fond.png`.

**Nombres à virgule (22/12/2026).** Access range ses réels en binaire
(« 31612,01864 », « 1,7999999 ») : jamais affichés tels quels. À l'écran, virgule
et arrondi, la valeur exacte reste dans `data-exact` et se lit par
`ofeValeurCase` (OF : `ofeArrondiFeuille` / `OFE_DECIMALES_FEUILLE` ; fiche :
`fcePoser`, `nbVirgule`). Lire `el.value` d'une case numérique, c'est lire
l'affichage. Dans le PDF : `_fmt_fr`, `_fmt_tours` (3 décimales), `fiche_pdf._v`.
Une case `type=number` exige le point : c'est le navigateur qui pose la virgule.

**Textes longs (22/12/2026).** Une feuille se lit et s'imprime d'un coup : jamais
de barre de défilement. À l'écran `feuilleTextesLongs` resserre la police de la
case, comme `_ZONES` dans l'OF imprimé (6 pt au minimum).

**OF lu en PDF, libellé voisin (22/12/2026).** Le texte du PDF arrive ligne par ligne,
le libellé de la colonne de droite compris. `of_texte_colonnes.sans_libelle_voisin`
le retire ; tout nouveau champ texte lu à gauche de la feuille est à y ajouter.

**OF créé dans MySifa, cases vides (22/12/2026).** `ofeCompleterDepuisFiche` ne
lui remplit que ce qui manquait avant la copie intégrale (`OFE_COMPLETER_MYSIFA` :
outillage, tolérance, bobinettes, plieuse), jamais une case saisie ni un OF
terminé. Si l'OF porte un autre n° d'outil que la fiche, angle, vitesse… de la
fiche ne sont ni proposés ni repris : ce sont ceux d'un autre outil.

## Un même OF écrit deux fois (22/12/2026) — `app/services/of_doublons.py`

Les ADV créent dans Access ou dans MySifa. `cle_numero()` est la seule clé de
comparaison d'un numéro (« 9933031/L1 » = « 9933031 - L1 »), et `trouver_of()` le
seul dédoublonnage : pont, import PDF, création. Un produit différent n'est jamais
le même OF ; deux numéros d'Access ne se confondent pas (« 9930906 » / « 9930906. »).
L'import PDF lit le numéro entier, « Stock… » et « Marché… » compris.

`paires()` signale un doublon POSSIBLE (même produit, même quantité, même commande)
dans la liste des OF ; rien n'est réuni sans clic. `reunir()` garde un OF, complète ses
cases vides, déplace dossiers, scans et commandes, et mémorise l'ancien numéro dans
`of_numeros_alias` : sans elle, le pont recrée le doublon. La ligne retirée reste
entière dans `of_doublons_reunis`. Fenêtre : `?page=of&doublons=<id>-<id>`.
Un OF d'Access au numéro inconnu complète l'OF déjà importé s'il est seul de même produit,
quantité et délai, au numéro vide ou plus court (`adoptable_par_access`). `paires_sures()` :
réunion groupée (`doublons=surs`). L'origine affichée sous le numéro vient de `origine()`. Test : `tests/test_of_doublons.py`.

## Access fait foi, la comparaison est un outil superadmin — `app/services/of_comparaison.py`

Décision du 23/12/2026 : pendant le test, l'ADV crée ses OF dans MySifa et dans
Access comme d'habitude. **Rien ne lui est demandé ni montré.** Access est la
version de référence de tout OF, quel que soit son chemin d'arrivée.

- `push_of` appelle `appliquer_access` : tant que l'OF n'est pas produit (`termine`
  ou dossiers tous terminés), les valeurs d'Access remplacent celles de MySifa,
  **même saisies à la main ou lues dans un PDF**, et comblent les vides. Seule
  exception à « sauf sur une valeur saisie par un humain ». Un OF produit ne bouge
  plus ; seul un OF saisi dans MySifa prend une fois la version d'Access, même tard.
- Jamais repris : `reference` et `format` (Access y range le nom de la fiche), un
  vide ou un 0 d'Access, un simple arrondi (`pareil`).
- Même numéro mais autre produit : rien n'est écrit, l'écart se montre.
- Une matière réellement différente détache la référence MyStock.
- OF arrivé d'Access avant la création dans MySifa : `POST /api/of` rejoint cet OF
  sans question si numéro et produit sont les mêmes et la quantité vide ou à moins
  de 10 % (`OF_ACCESS_ECART_QTE`). Quantité
  différente : second OF « (2) », signalé « Doublon possible ».
- La saisie d'origine de MySifa est gardée dans `of_comparaisons_access`, posée par
  le pont, la réunion de doublons ou un PDF déposé sur un OF saisi ici. Access qui
  change d'avis après coup ne compte pas comme une erreur de MySifa.
- **Outil de comparaison, superadmins seulement** : une icône dans les actions de
  la liste des OF (`ofBoutonComparer`), toujours à la même place : grisée si l'OF
  n'existe pas des deux côtés (`ecarts_access` absent), verte si identique, colorée
  avec le nombre d'écarts sinon.
  Fenêtre `?page=of&comparaison=<id>`, bilan `comparaison=bilan`.
- Fin du test : `OF_ACCESS_FAIT_FOI=0`. Test : `python3 tests/test_of_comparaison.py`.

## OF d'un marché — `app/services/of_marche.py`

Un marché RVGI vit dans `cdm_entete` / `cdm_ligne`, pas dans les commandes clients.
`GET /api/of/marche` retrouve la ligne depuis le numéro (« Marché 798- L3 ») et le
**produit** ; le numéro de ligne ne sert qu'à départager. L'étape 1 la montre avec
« Reprendre cette quantité », jamais posée d'office : un marché se produit souvent
en plusieurs fois (795 L1 : 500 000 au marché, 252 000 à l'OF). Test :
`python3 tests/test_of_marche.py`.
