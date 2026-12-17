---
paths:
  - "app/web/**/*.py"
  - "static/**/*.js"
---
## L'adresse dit ce qu'on regarde

Décision du 15/10/2026 : l'URL d'une page de MySifa doit suffire à retrouver
l'écran exact — onglet, sous-onglet, **filtres**, **tri** et **objet ouvert**
(dossier, fiche, compte-rendu, utilisateur). Rafraîchir, partager un lien,
ouvrir dans un nouvel onglet ou revenir en arrière ramène au même endroit.
Le texte des barres de recherche n'y va pas : c'est une saisie en cours, pas
un endroit.

### Forme

`/<appli>?<onglet>&sous=<sous-onglet>&<filtres>&tri=<col>&sens=desc&<objet>=<id>`

- Tout l'état va dans la **query**. Plus de nouveau `#onglet` : le hash
  reste lu pour les liens anciens (`MySifaUrl.hashHerite()`), puis réécrit.
  Seul l'ERP garde son routage `#/ecran?…`, cohérent et complet.
- Clés en français, en minuscules : `sous`, `periode` (raccourci glissant :
  `last7`, `thisMonth`… — les mêmes que les indicateurs d'accueil) ou
  `du` + `au` pour des dates fixes, `machine`, `operateur`, `statut`, `filtre`,
  `tri`, `sens`. Un filtre multiple répète sa clé (`machine=A&machine=B`).
- Une clé déjà en usage dans des liens (`page` de MyProd, `tab` de MyStock,
  `vue` du Planning) **garde son nom** : renommer casse tous les liens posés
  dans le registre des blocs, les annonces et les favoris.
- **Une valeur égale au défaut n'est pas écrite.** L'adresse reste courte, et
  la page sans paramètre reste la page par défaut.
- Machines, opérateurs : leur nom ou leur id tel que l'API le prend, jamais
  un libellé reconstruit.

### Le helper commun : `static/mysifa_url.js`

À inclure avant le script de la page (`?v=` figé : l'incrémenter à chaque
modification, cf. ecriture-fichiers.md).

```js
MySifaUrl.ecrire(params, {navigation: cle});  // après chaque rendu
MySifaUrl.lire().get('sous', 'kpis', ['kpis','saisies'])  // valeur validée
MySifaUrl.lire().tous('machine')               // filtre multiple
MySifaUrl.surRetour(async u => { …réappliquer, recharger… });
```

- `navigation` = ce qui fait un « endroit » : page, sous-onglet, objet ouvert.
  Quand elle change, l'adresse **s'empile** (Retour y ramène). Un filtre ou
  un tri **remplace** : dix filtres essayés ne font pas dix retours.
- Pendant `surRetour`, toute écriture remplace.
- **Un recul déclenché par le helper ne rappelle pas `surRetour`** : la page
  est déjà dans l'état de l'adresse visée. Une écriture demandée pendant le
  recul (fenêtre fermée PUIS éditeur ouvert dans le même geste) est mise en
  attente et appliquée à l'arrivée — sinon le rappel réappliquait l'ancienne
  adresse et refermait ce qui venait de s'ouvrir.
- **Option `chemin`** : une page dont le routeur change le chemin
  (`/pricing/...`) écrit chemin et paramètres en une seule entrée
  (`MySifaUrl.ecrire(p, {navigation, chemin})`) au lieu d'un `pushState`
  maison suivi d'une écriture du helper, qui en ferait deux.
- **Fermer recule.** Revenir exactement à l'adresse qu'on avait quittée
  (fermer une fiche, « ← Retour à la liste ») fait `history.back()` au lieu
  d'empiler : sinon Retour, juste après, rouvrirait la fiche fermée.
- Une page embarquée (widget d'accueil, iframe) n'empile jamais : l'historique
  d'un iframe se mêle à celui de l'accueil.
- `bloc_…`, `capture`, `embed`, `next` sont préservés : ils appartiennent à
  `mysifa_blocs.js` et à la connexion, pas à l'état de la page.

### Comment brancher une page (modèle : MyProd, `mysifa_prod_core.js`)

1. **Une fonction qui dérive l'adresse de l'état** (`_prodParams`) : elle
   lit `S`, rend `{params, nav}`. Appelée **à la fin de `render()`** — aucun
   gestionnaire de clic n'a à penser à l'URL, un nouveau filtre ne peut pas
   l'oublier.
2. **Une fonction qui applique l'adresse à l'état** (`prodLireUrl(complet)`),
   appelée au démarrage AVANT le premier chargement de données, puis dans
   `surRetour`. Au démarrage (`complet=false`) une clé absente ne touche à
   rien — les filtres d'un indicateur d'accueil viennent d'y être posés. Au
   retour (`complet=true`) elle remet le défaut.
3. **Toute valeur lue est validée** contre la liste admise (onglet,
   sous-onglet, vue) ou un motif (`tri`) : une adresse est une saisie libre.
4. **Le chargement suit l'adresse** : une arrivée directe sur
   `?sous=retour&cr=24-1187` doit charger le compte-rendu, pas afficher
   « Chargement… ». Tester chaque sous-onglet par une adresse tapée à la main.

### Une nouvelle page = une adresse dès le premier commit

`tests/test_pages_adresse.py` (CI, depuis le 07/11/2026) refuse toute page HTML
de `app/web/` qui n'inclut pas `static/mysifa_url.js`, ou qui l'inclut sans
qu'elle-même ni ses `static/*.js` n'appellent `MySifaUrl.ecrire`. Une page sans
état de navigation (message, portail externe à jeton, sortie d'impression) se
déclare dans `EXCEPTIONS` avec sa raison. `A_BRANCHER` liste la dette connue
(MyLearning, Paie, aperçu du site) : on n'y ajoute rien, on en retire une page
dès qu'elle est branchée, et le test le réclame.

### Un nouvel onglet, filtre, tri ou panneau = une clé d'URL

Dans le même commit que l'onglet ou le filtre : l'ajouter à la fonction de
dérivation ET à la fonction de lecture. Un état visible qui n'est pas dans
l'adresse est un oubli, sauf exceptions assumées : recherche texte,
pagination, sections repliées, formulaire de CRÉATION en cours.

**TOUTES les fenêtres en font partie, formulaires compris** (retour du
15/10/2026 : « tu les oublies presque toujours »). Avant de déclarer une appli
faite, inventaire par grep — toute fonction qui écrit dans `#mroot` ou pose
une surcouche sur `body`, dans la page ET dans **chaque** `static/*.js` que la
page charge (relever la liste des `<script src>` : le contrôle du déstockage
vit dans `mysifa_destockage.js`, l'impression des étiquettes spécifiques dans
`mysifa_etiq_specifiques.js` — oubliés le 15/10/2026) — et inventaire des
clics qui ouvrent un objet par sa référence (lignes de liste, activité
récente, tuiles, résultats de recherche). La réponse liste ce qui est couvert
et ce qui est exclu, avec la raison. Seules exclusions admises : caméra,
étape interne d'un geste en cours (confirmation, écart à justifier), sortie
d'impression. Les outils flottants communs (messagerie, post-it, calculatrice,
assistant, support, palette de commandes) n'appartiennent à aucune page.

**L'inventaire se fait par NOM d'état, jamais par préfixe** (retour du
18/10/2026 sur MyExpé) : chercher toutes les affectations `S.<x> =`, les clés
de `set({…})`, les champs des objets d'état propres à l'appli (`T.`, `N.`,
`Z.`, `C.`) ET les préférences `localStorage` qui rendent une section ouverte
ou fermée. Chercher seulement les champs `S.expe…` avait laissé passer
`S.devis_filtre`, `Z.typeEnvoi` et la section « Thématiques d'avis »
(`mysifa.expe.thematiques`).

Un état tenu **seulement dans le DOM** (une ligne « Détail » dépliée en
basculant un `style.display`) n'a pas d'adresse possible : le faire passer
par l'état (`st.detail` des écarts RVGI), puis l'écrire. Une sous-page
ajoutée (`ecarts-mp` du Monitoring) va dans la liste des valeurs admises :
oubliée, l'adresse l'écrit mais la relecture la rejette.

Un module qui garde ses fonctions privées (closure) ne s'enveloppe pas de
l'extérieur : il expose `adresse: { etat(), aller(a), cles }`
(`EtiqSpec.adresse`), la page lit l'un et appelle l'autre.

Contrôler aussi que l'objet ouvert est lu au BON endroit de l'état : la fiche
produit de MyStock range son id dans `S.selProduit.produit.id`, pas
`S.selProduit.id` — l'adresse ne l'a jamais portée jusqu'au 15/10/2026.

**Les fenêtres de détail en font partie** (décision du 15/10/2026) : un devis,
un OF, une fiche technique, une ligne de synthèse ouverts par-dessus la page
sont des objets ouverts comme les autres. Modèle : `_MODALES_URL` de
`mysifa_prod_core.js` — par clé, la page qui la porte, comment la rouvrir
(après chargement des données) et la fermer. Une fenêtre DOM (hors de `S`) se
déclare dans `S.urlModale` à l'ouverture et s'en retire à la fermeture ; sa
fonction de fermeture prend un `sansAdresse` pour les fermetures techniques
(réouverture, Retour du navigateur) — et ne doit donc jamais être passée nue
en `onClick` (l'événement serait pris pour `sansAdresse`). La clé de
navigation ne porte pas l'id : passer d'un détail au suivant remplace.
Fermer ou rouvrir une fenêtre au Retour ne recharge pas la page.

### Écran piloté par le serveur (Saisie Prod)

L'écran de saisie d'un opérateur ne se choisit pas en naviguant : machine du
jour, dossier en cours, état calage / production / arrêt viennent du serveur.
L'adresse n'en porte rien, ni aucune **étape d'une saisie** (choix du dossier
à démarrer, début, fin, compteur, commentaire imposé par un seuil, changement
d'outil, annulation, dossier fictif, tête de sortie) : un rafraîchissement de
tablette rouvrirait une étape périmée, et l'opérateur saisirait dessus. Elle
porte la navigation et la consultation. Un même formulaire peut être des deux
côtés : le commentaire d'une saisie va dans l'adresse ouvert depuis la liste,
pas quand un dépassement de seuil l'impose (`S.explicationSeuil`).

### Page servie par le gabarit commun (`html.py`)

MyExpé (et Compta, le portail…) sont rendues par `render_frontend_html` : un
seul gros script, un seul `S` pour toutes. Le fichier d'adresse d'une telle
appli est inclus pour toutes, il doit donc **ne rien faire hors de son
chemin** (`location.pathname === '/expe'`, `S.app === 'expe'`), et ses noms de
premier niveau ne doivent heurter ceux d'**aucune** appli du gabarit :
contrôler les collisions en reconstituant le script (assets réinjectés depuis
les modules Python, pas par expression régulière sur le source — elle en rate).

### Où vit le code

Une page générée en chaîne Python géante ne s'alourdit pas de son code
d'adresse : il vit dans `static/<page>_url.js` (`static/stock_url.js`,
`static/planning_url.js`), inclus juste après `mysifa_url.js` et AVANT le
script principal, avec un `?v=` figé. Le fichier ne fait que déclarer des
fonctions et s'abonner à `surRetour` ; il ne lit `S` et les fonctions de la
page qu'à l'appel (scripts classiques : les `let`/`const` de premier niveau
partagent la portée globale, donc aucun nom ne doit y être déclaré deux fois).
MyProd garde le sien dans `mysifa_prod_core.js`, déjà un fichier statique.

### Page sans rendu central (MyStock)

Quand chaque vue se redessine elle-même, appeler la synchro depuis chaque
geste en oublie toujours un. MyStock observe `document.body`
(`MutationObserver`, une synchro par image au plus) et recalcule l'adresse
après tout changement d'affichage. Ses fenêtres se ferment par cinq chemins
différents : `stockModaleOuverte(cle, id)` en tête de la fonction d'ouverture
retient l'élément ajouté à la page, et la fenêtre est réputée fermée dès qu'il
n'y est plus. Les autres fenêtres (37 fonctions, formulaires compris)
ne sont pas modifiées : `stockEnvelopperOuvreurs()` les enveloppe au
démarrage depuis `_STOCK_OUVREURS` (fonction, clé, valeur tirée des
arguments), et `_STOCK_REOUVRIR` dit comment rouvrir chacune à partir de
l'adresse. Une nouvelle fenêtre = une ligne dans chacune des deux tables.

### Module autonome monté dans une page

Un écran rendu par un autre fichier (Réunions : `mysifa_reunions.js`, Scans
d'OF : `mysifa_produit_memoire.js`) garde son propre état. Il expose ce que
l'adresse doit porter (`etatAdresse()`), sait y aller (`aller(etat)`, ou un
`init` passé au montage) et prévient la page à chaque rendu (`surChange`).
La page ne lit jamais l'intérieur du module. Tant qu'une demande de l'adresse
attend le chargement du module, c'est elle que la page écrit — sinon l'adresse
perdrait l'objet demandé le temps du chargement, puis empilerait une étape de
trop.

Une **surcouche** d'un module (mémoire produit) se signale de la même façon :
`MySifaProduitMemoire.surAdresse(fn)` reçoit `{cle, id, onglet}` à chaque
rendu et `null` à la fermeture. Une fenêtre qui en remplace une autre dans le
même geste ferme la première **sans adresse** (`closeM(true)`) : sinon le
recul d'historique de la fermeture referme la nouvelle. Un module chargé après
le script de la page s'abonne au premier rendu, pas à l'exécution du script.

### Lien avec les indicateurs d'accueil

Une page dont les filtres sont dans l'adresse n'a, à terme, plus besoin de
`mysifaBlocsContexte` : l'adresse capturée les porte déjà. Tant que les deux
coexistent, les `bloc_…` font foi au démarrage : si `window.__mysifaFiltresLus`
est posé, la lecture de l'adresse **ignore ses propres filtres**. L'adresse
capturée garde le `machine=` du jour de la capture, que « Modifier
l'indicateur » ne réécrit pas (il ne touche qu'aux `bloc_…`) : le relire
rendrait les anciens filtres.

### Avancement

| Appli | État |
|---|---|
| MyProd | Fait le 15/10/2026 : page, sous-onglets, période, machines, opérateurs, dossiers, tris (saisies, traçabilité, rentabilité), Retour de prod (vue, machine, compte-rendu ouvert), fiche dossier de Traçabilité (`dossier`), entrée de rentabilité ouverte, Pilotage de rentabilité (`machine`, `semaines`, `semaine`), fenêtres de détail (`devis`, `rattachement`, `of`, `fiche`, `synthese`), Réunions (`reunion`, `resp`), Scans d'OF (`sous=rattacher`, `scan`), mémoire produit en surcouche sur toute page (`produit`, `historique`, `produits=liste`, onglet dans `produit_onglet`) ; bascules de l'onglet Saisies (`masquer=prod,sorties,z1,alertes`, seules les coupées, toutes actives par défaut) |
| ERP RVGI | Fait le 20/10/2026 (`static/erp_url.js`) : l'ancre `#/<écran>?…` reste (tuiles, menu, liens), complétée par les filtres du rail (défaut effacé écrit vide, `position=`), `vue`, `ratt`, `tri=col:sens`, `page`, `fc.<col>=op:val`, `depuis`/`depuis_id`/`lien` (pièce liée), `fiche=<écran>:<id>,…` (modale et son fil, tableaux de bord compris), `filtre_col`. Une ancre qui ne change que la fiche ou l'entonnoir ne relance pas l'écran (`appliquerHash` enveloppé). Une entrée créée par `location.hash = …` est remise au propre sur place : option `remplacer` du helper (`mysifa_url.js?v=5`). Hors adresse : recherche (`q` lu, jamais écrit), recherche globale, menu des services. |
| MyStock | Fait le 15/10/2026 : `tab`, `sous` (réception, contrôle ERP, déstockage), `vue` (besoins), objets (`matiere`+`fiche`, `produit`, `ref`, `empl`, `inventaire`, `negoce`, `batiment`, `element`, `poste`, `lot`), filtres et tris par onglet, fenêtres de consultation et de réglages (`fiche_pf`, `historique_prix`, `historique_pf`, `besoins_dossier`, `parametres_matiere`, `conditionnement`, `reglages=valorisation|matieres|correspondances`) |
| Planning | Fait le 15/10/2026 : `machine`, `vue`, `horizon` (1w/4w), `semaine` (lundi en date, pas un décalage), fenêtres `dossier`, `of` (aperçu), `stats`, `fsc`, `reglages=machine`, `reglages_semaine`, `horaires`, `commentaire_jour`, `commentaire_semaine` (dates en `AAAA-MM-JJ`). Changer de machine ou de vue recharge la page, comme au clic |
| Saisie Prod (`/fabrication`) | Fait le 18/10/2026, périmètre réduit (voir plus bas) : `onglet`, `sous`, `vue=admin`, `machine` (choix de l'admin), `repiquage` + `repiquage_onglet`, fenêtres `fiche`, `of`, `import_of`, `tracabilite`, `commentaire`, `commentaire_bobine`, `repiquage_modifier`, mémoire produit ; onglet Stock : `mouvement=entree-mp|sortie-mp|entree-z1|sortie-z1[:id]` ; onglet Traça : correction d'une bobine (`bobine`) — le scan et la fiche manuelle restent des étapes de saisie. Code dans `static/fabrication_url.js` |
| MyExpé | Fait le 18/10/2026 : `onglet` ; Départs `sous`, `jour`, fenêtre `depart=<id>|nouveau` (clé du lien du camion du Planning, conservée), `dupliquer_depart`, `avis`, `documents=<id>` (documents du départ, 30/11/2026) ; Palettes `sous`, `client`, `statut`, `contest_statut`, `tri`/`sens`, `releve_palettes`, `mouvement_palettes`, `contestation` ; Pilotage `filtre`, `memo`, `reglages`, `transport` ; Emails `filtre`, `reglages`, `email` ; Comparateur `poids`, `palettes`, `cp`, `pays` (hors pays par défaut), `envoi` ; Zones `lieu`|`region`, `envoi` ; Devis `demande`, `envoi_demande`, `reponse`, `prospect`, `modifier_demande`, `relance`, `suivi_reponse` ; `transporteur` + `transporteur_onglet` ; Taxe `historique_taxe`, `modifier_taxe`, `demande_taxe` ; carte `carte=ouverte|edition`, `departement` ; Devis `filtre` ; Transporteurs `thematiques=ouvertes`, `avis_filtre`, `filtre` (messagerie, affretement, inactifs ; 17/12/2026), `section` (ident, contact, zones : section de la fiche en cours de modification, la fiche s'ouvrant dans la page) ; Zones `envoi` même sans recherche ; `panneau=transporteurs`. Code dans `static/expe_url.js`, chargé par le gabarit commun `html.py` mais inactif hors de `/expe` |
| Planning RH | Fait le 18/10/2026 : `vue=rh`, `onglet`, `semaine` (semaine ISO `2026-W43`), `horizon`, `detail`, `annee` ; fenêtres `ajout_personne` et `jour_detail` (cellule `semaine~machine~poste~créneau`), `solde`, `config_machine`, `maintenance`, `modifier_conge`. Code dans `static/planning_rh_url.js` |
| MyCompta | Fait le 18/10/2026 : `onglet`, `mode=collage` (import Factor), fenêtres `acheteur`, `compte`, `banque`, Paie `periode` (AAAA-MM), `employe`, `historique=periodes`. Code dans `static/compta_url.js` (gabarit commun, inactif hors de `/compta`) |
| MyAO | Fait le 18/10/2026 : `section`, `filtre`, `ao` + `onglet`, `produit` ; fenêtres `nouvel_ao=formulaire|assistant`, `ligne`, `serie`, `ajout_fournisseur`, `fournisseur_ao`, `suivi_fournisseur`, `cloture`, `saisie_prix`, `dupliquer_ao`, `contact_carnet`, `client_carnet`, `fournisseur`, `contact`, `apercu_bat`, `apercu_etiquette`. Code dans `static/ao_url.js`. Section Prospects (30/11 et 01/12/2026, modules `static/mysifa_ao_prospects*.js`, `MyAOProspects.adresse`) : `domaine` (multiple, écrit seulement quand un domaine est masqué), `pays`, `confiance`, `statut` (multiples), `zone` (ouest,sud,est,nord), `favoris`, `relance`, `tri` + `sens`, `vue` (kanban, tableau ; carte par défaut), `prospect` + `fiche_onglet` ; fenêtres `brouillon`, `email`, `emails` (ids séparés par `_`), `comparer` (idem), `modifier_prospect`, `nouveau_prospect=manuel`, `domaines=reglages`, `etapes=reglages`, `importer=documents`. Hors adresse : recherche texte et barre en langage naturel, sélection cochée, survol, panneaux repliés sur téléphone, changement d'étape groupé (étape d'un geste), confirmations |
| MyBAT | Fait le 18/10/2026 : `statut`, `tri` (plusieurs colonnes `cle:sens,…`), fenêtres `nouveau`, `ajout_pdf`, `modifier`, `statut_bat`, `pdfs`. Fenêtres = blocs fixes affichés par `style` : l'observateur suit aussi l'attribut `style`. Code dans `static/bat_url.js` |
| MyCoûts | Fait le 18/10/2026 : le chemin portait déjà la fiche (`/pricing/mystock/<id>`…) ; la query ajoute `cat`, `actives`, `ref`, `onglet` (produits), `tri`/`sens`, filtres de colonnes `f_<cle>`, fiche technique `fiche=matiere:<id>`, et les fenêtres de `#modal-root` : `parametres=ouverts`, `tarif=<fournisseur>:<matière>`, `historique_prix`, `panneau_matiere` (oubliées au premier passage : l'inventaire ne cherchait pas le conteneur propre à la page, `#modal-root`). Le code vit DANS `pricing_app.js` (état privé de son IIFE) ; `navigate()` passe par le helper avec l'option `chemin` (une seule entrée d'historique) |
| MyRH | Fait le 18/10/2026 : `dossier`, `service`, `contrat_type`, fenêtres `nouvel_employe` (`existant` | `nouveau`, ancien `formulaire` = nouveau), `contrat`, `pieces`, `categories`, `justificatifs`, `exigee_pour` ; onglet Catalogues (31/10/2026) `onglet=catalogues` + `liste` (documents par défaut, formations, postes), fenêtre `postes=<membre>` (postes occupés), l'ancienne fenêtre `catalogue=` y mène. Fenêtres EMPILABLES : l'adresse porte celle du dessus. Code dans `static/myrh_url.js` (gabarit commun, inactif hors de `/rh`) |
| MyQualité | Fait le 20/10/2026 (`static/qualite_url.js`) : `vue` (menu, audits, ressources, certifications, referentiel ; liste des NC par défaut), objets `nc`, `audit`, `doc`, `fiche`, `fournisseur`, `groupe` (chacun implique sa vue ; `?audit=` était déjà posé par les notifications) ; NC `statut`, `type`, `gravite`, `onglet` ; audits `statut`, `onglet`, `dossier` ; référentiel `categorie`, `validation`, `question`, `edition` ; ressources `categorie` et `certif` (multiples), `rangement`, `categories_visibles` (préférences : écrites aussi dans leur localStorage, que `loadRessources` relit) ; certifications `section` (explorateur, fsc, eudr), explorateur `dossier`, `fichier`, `corbeille`, FSC `sous=appro`, `filtre`, `debut`, `fin`, `eligible`, `certifies`, EUDR `filtre`, `bobines`. Fenêtres : toutes celles de `#mroot` et les deux modales fixes (`create-modal`, `import-modal`), une clé chacune (`_QUAL_OUVREURS`). `openDetail` passe en vue détail avant d'avoir chargé la NC : rien n'est écrit tant que la NC visée n'est pas là. Ancienne forme `#audits-list` lue au démarrage (portail, Paramètres, widget). Hors adresse : recherches, confirmations, dossier d'une NC, pays manquants, visites guidées. |
| Portail (`/`) | Fait le 20/10/2026 (`static/portail_url.js`, gabarit `html.py`, inactif hors de `/`) : `app=messages` (Messagerie de la barre, rendue dans le portail) + `filtre` (non_traites par défaut, traites, tous), `message` ; fenêtres `traduction=1` + `de`, `vers` (langues, jamais le texte ; passées par `mytraduction_prefs`, que la fenêtre relit), `contact=1`. Colonne « Mes tableaux de bord » : `personnaliser=1`, `indicateur=<id du widget>` (questionnaire « Modifier l'indicateur »), `demande=1`, lus dans le DOM et rejoués par les boutons de la colonne : `mysifa_accueil.js` et `mysifa_blocs.js` ne sont pas modifiés, car ils ne se rafraîchissent qu'avec `APP_VERSION`. |
| Messagerie flottante (toutes les pages) | Fait le 20/10/2026 (`static/chat_url.js`, injecté par `main.py` avec les boutons flottants, jamais inclus par une page) : `chat=<id du canal>` ou `chat=ouvert`. Remplacement seulement (Retour reste à l'appli). Le fichier enveloppe `MySifaUrl.ecrire` pour que les écritures de la page gardent la clé, et rouvre le panneau sur ce canal au chargement. |
| Mon profil | Fait le 20/10/2026 (`static/profil_url.js`) : `onglet` seulement (prefs, calendrier, notifs) ; le reste de la page, ce sont des réglages enregistrés. Anciens `#prefs` et `?tab=calendrier#cal-<id>` lus au démarrage. |
| Base de données (`/db`) | Fait le 20/10/2026 (`static/db_url.js`) : `table`, `vue=schema`, `page`, `lignes`, `tri=colonne:asc|desc`. Hors adresse : recherche, question à l'IA. |
| Calendrier | Fait le 20/10/2026 (`static/calendrier_url.js`) : `vue` (toujours écrite, son défaut dépend de l'écran), `date`, `cal` (calendriers cochés, écrits dans leur localStorage), `collegue` ; fenêtres `ev` (même clé que le lien des rappels, `lireLienDirect` ne retire plus que `ev`/`jour`/`action`), `nouveau`, `modifier`, `proposer`, `reglages_cal`, `abonnements`, `delegations`. |
| Tâches | Fait le 20/10/2026 (`static/taches_url.js`) : `vue` (liste, archives ; ancien `#liste` lu au démarrage), `moi`, `assigne`, `createur`, `priorite`, `type`, `module`, `service`, `rapide`, `sous=0`, `tri`, `tache` + `onglet`, fenêtre `nouvelle=formulaire|<statut>`. |
| Page Chat `/messages` | Fait le 20/10/2026 (`static/messages_url.js`) : `channel` (clé historique conservée), fenêtres `epingles`, `reglages`, `nouvelle_discussion`, `nouveau_canal`, `transfert=<message>`, `gif`. |
| Maintenance | Fait le 20/10/2026 (`static/maintenance_url.js`) : `vue` (toujours écrite, défaut selon le rôle ; anciens `#planning`… lus par init), Suivi `machine`/`categorie`/`statut`/`position.<pièce>` (Bande / Rive des pièces d'usure), Planning `sous`, `cal`, `date`, Opérations et Contrôles `sous`, filtres d'historique APPLIQUÉS (`type_op`/`type_ctrl`, `operateur`, `machine`, `conformite`, `du`, `au`, `nature`, `points`, `auto`, `alertes`), `page`, `tri` des quatre tableaux, `gestion=inhabituelles`, `termines` ; fenêtres : `_MT_OUVREURS`, empilables, repérées par l'élément qu'elles affichent. Le script démarre à `DOMContentLoaded` : la page a trois `<script>` et init() tourne dans le premier. Alertes (25/10/2026) : onglets `sous=gestion` (Gestion des alertes, avec `alertes`) / défaut Saisies des alertes, `affichage=historique` (Analyse par défaut, `static/maintenance_analyse.js`). |
| Mon coffre (`/coffre`) | Fait le 21/10/2026 (`static/coffre_url.js`) : `onglet` (bulletins, documents ; notes de frais par défaut), `annee` (bulletins), `note` (fiche, `static/mysifa_ndf_fiche.js`), `modifier` (brouillon en modification ; même entrée d'historique que la fiche), `apercu` (document ou justificatif affiché). Anciens `#ndf` et `?tab=` lus au démarrage. Hors adresse : formulaire de création, confirmations. |
| Coffre RH (`/rh/coffre`) | Fait le 21/10/2026 (`static/rh_coffre_url.js`) : `onglet` (bulletins ; notes de frais par défaut depuis le 23/10/2026), `annee` + `mois` (bulletins, mois en cours par défaut), `statut` (soumise par défaut, `tous`) + `annee` + `mois` (seulement avec une année) + `grouper=salarie` (notes de frais), `note` (fiche, cherchée hors filtre si besoin), `reglages=ndf`, `apercu`. Hors adresse : upload individuel (création), import ZIP, confirmations (dont le motif de refus). |
| Paramètres | Fait le 07/11/2026 (`static/settings_url.js`, comme MyStock : observateur du DOM + fonctions d'ouverture enveloppées par `settingsEnvelopper()`, appelé en tête de chacun des trois scripts de la page) : `onglet` (Vue d'ensemble par défaut ; ancien `#onglet` lu puis réécrit), `role`, `etat`, `machine` + `sous`, `retires`, `sous` (maintenance, imprimantes, promotion, encres), `alertes`, `module`/`action`, `du`/`au`, `section`, `statut` ; fournisseurs : clés déjà en usage conservées (`ffsc`, `fgrp`, `fcat`, `fcert`, `ftra`, `fact`, `fview`, `f`, `fgroupe`) + `fonglet` ; Cohérence (`famille`, `statut`) et Usage IA (`ia_*`) exposent `window.<Module>.adresse`. Fenêtres : `SET_FENETRES` (une ligne = fonction d'ouverture, clé, valeur, élément, réouverture, fermeture) : `utilisateur`, `fusion`, `doublons`, `contact`, `annonce`, `apercu_maj`, `seuil`, `operation`, `code`, `piece`, `documents`, `rattacher`, `promouvoir`, `alerte`, `apercu_alerte`, `reglages=alertes`, `appairer`, `couverture`, `client` + `client_onglet`, `imprimante`, `modele` (`nouveau:<imprimante>`), `assistant`, `couleur`. Hors adresse : recherches, pagination du journal, formulaires de création toujours visibles, import de clients (fichier), confirmations, explication d'un écart, requête SQL |
