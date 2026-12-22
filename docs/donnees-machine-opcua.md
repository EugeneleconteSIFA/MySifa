# Données machine en direct (OPC UA) — étude d'architecture

> Statut : étude, rien n'est codé. Rédigée le 16/12/2026 après la découverte du
> serveur OPC UA de la Cohésio 2. À valider avant tout développement.

## 1. Ce qu'on sait de la source

| Élément | Valeur |
|---|---|
| Serveur | `opc.tcp://192.168.100.55:4840`, Rexroth IndraControl |
| Sécurité | anonyme, sans chiffrement (demande d'un compte lecture seule envoyée à ETI) |
| Périmètre | enrouleur à tourelle de la Cohésio 2 seulement (programme `22769_Turret_rev3`) |
| Variables | 317 dans `Application.VEP_VARIABLES` |
| Pas encore lisible | Cohésio 1, partie presse des deux machines (automates .5 / .6, port 1200 seul) |

Mesure sur 2 minutes en production (120 relevés à 1 s) :

- **22 variables bougent** sur 317 ; les 295 autres sont des réglages ou des
  alarmes inactives.
- **6,4 valeurs changent par seconde** au total.
- Tout relever chaque seconde = 27 M valeurs/jour. N'enregistrer que les
  changements = 0,55 M valeurs/jour en marche, **50 fois moins**.

## 2. Volumes et capacité

`production.db` pèse aujourd'hui **205 Mo** pour tout l'historique de MySifa.

| Stockage | Volume estimé |
|---|---|
| Valeurs brutes, changements seuls, ~15 h de marche/jour | ~10 Mo/jour, ~3 Go/an |
| Agrégats à la minute (22 variables) | ~0,3 Go/an |
| Événements (arrêts, alarmes, rouleaux) | quelques Mo/an |

Conséquence : en un an, les données brutes d'une seule machine pèseraient
**15 fois toute la base actuelle**. D'où trois décisions :

1. **Base séparée** (voir § 4).
2. **Rétention en paliers** : brut 90 jours (~0,9 Go), puis agrégats minute
   et événements conservés indéfiniment. Purge nocturne.
3. **Bande morte** sur les mesures bruitées (tension, tr/min) : n'enregistrer
   un changement que s'il dépasse un seuil défini par variable.

Débit réseau : ~20 lignes toutes les 2 s, quelques Ko/s. Négligeable.
Charge SQLite : une transaction de ~20 lignes toutes les 2 s en WAL. Négligeable.

### Mesuré sur le VPS le 16/12/2026

| Élément | Valeur |
|---|---|
| Disque | 96 Go, 69 Go utilisés, **28 Go libres** (72 %) |
| RAM | 7,8 Go, 5,5 Go disponibles, pas de swap |
| `production-saas/app/data` (prod) | 2,3 Go |
| `production-saas-v1/app/data` (v1) | 250 Mo |
| `production-saas/data/backups` | **32 Go** |

La première année de données machine (~1 Go de brut sur 90 jours glissants,
+0,3 Go d'agrégats) tient largement. **Le vrai risque disque, ce sont les
sauvegardes de promotion** : `promote_v2.sh` crée un backup complet à chaque
promotion et n'en supprime jamais aucun. 32 Go aujourd'hui, soit près de la
moitié du disque occupé. Une rotation est à mettre en place quel que soit ce
chantier (par exemple : garder les 20 dernières plus une par mois).

### Sauvegarde des données machine

Contrairement au miroir RVGI, ces données **ne sont pas reconstructibles** :
l'automate ne garde aucun historique. Elles ont donc besoin d'une sauvegarde,
mais pas de celle de la promotion. D'où deux fichiers :

- `machine_signaux_bruts.db` : valeurs brutes, 90 jours glissants, gros,
  sauvegarde hebdomadaire avec 2 copies.
- `machine_signaux.db` : agrégats minute + événements, petit, conservé
  indéfiniment, sauvegarde quotidienne avec rotation sur 14 jours.

## 3. Flux

```
Automate .55 ──OPC UA, lecture seule──▶ Collecteur (PC du réseau SIFA)
                                         │ tampon local SQLite
                                         │ (survit à une coupure VPS/promotion)
                                         ▼
                        HTTPS POST /api/bridge/machine/signaux
                        X-Api-Key, portée machine:write
                                         ▼
                 VPS MySifa ──▶ data/machine_signaux.db (base séparée)
                            └─▶ état courant en mémoire ──▶ écrans (rafraîchis toutes les 2 s)
```

- Le VPS ne voit pas le réseau 192.168.100.x : c'est le PC SIFA qui pousse,
  exactement comme `scripts/sync_rvgi.ps1` pousse le miroir RVGI
  (`/api/bridge/erp/miroir`, clé `X-Api-Key`).
- « En direct » = latence de 2 à 5 s. Pas besoin de WebSocket : les écrans
  interrogent l'état courant, comme le reste de MySifa.
- Le collecteur tourne sur le poste toujours allumé qui fait déjà la synchro
  RVGI, en tâche planifiée qui redémarre seule.
- **Copie vers v1 (collecteur 1.2, 17/12/2026).** Depuis la promotion, le
  collecteur envoie à la prod. Pour développer sur des données réelles, il
  peut aussi envoyer à une seconde instance (`MYSIFA_MACHINE_COPIE_URL`,
  `_CLE`, `_SOURCE` dans le même `.env`). L'automate n'est lu qu'une fois ;
  chaque instance a son tampon (`…_copie.db`) et sa boucle d'envoi, donc v1
  coupée la nuit ou redéployée ne retarde jamais la prod. Une clé refusée par
  la copie la désactive au démarrage, avec un message dans le journal. Les
  réglages (rythme, bandes mortes) viennent de la prod seule.
- **Trous de données (collecteur 1.3, 17/12/2026).** Une vitesse à 0 ne
  dit pas si la machine est arrêtée ou si plus personne ne la lit : sans
  autre signe, un arrêt s'allongeait pendant une coupure du poste. Le
  collecteur met dans son tampon un marqueur `__lecture` toutes les 30 s tant
  qu'il lit l'automate (il repart avec les valeurs après une coupure du VPS,
  donc une coupure du VPS seule n'est pas un trou). Plus de
  `MACHINE_TROU_S` (120 s) sans marqueur ni valeur : l'arrêt en cours est
  fermé à la dernière lecture avec une fin inconnue (« ≥ » dans la liste),
  un événement `trou` couvre la période, affiché « Pas de données » et exclu
  des totaux ; le premier arrêt qui suit a un début inconnu (« ≤ »). Tant
  qu'une source n'a jamais reçu de marqueur (collecteur 1.2), rien ne change.

## 4. Garanties « rien n'est écrasé »

| Risque | Parade |
|---|---|
| Une promotion ratée restaure `production.db` depuis son backup (`promote_v2.sh`, l. 581) et effacerait les heures de données machine écoulées | Les signaux vivent dans `data/machine_signaux.db`, que la promotion ne copie ni ne restaure. Même principe que `erp_mirror.db` (`config.py`). |
| Un `.db` suivi par git écrasé au `git reset` | **Aujourd'hui `data/machine_signaux.db` ne serait PAS ignoré** (vérifié avec `git check-ignore`). Ajouter une ligne explicite dans `.gitignore`, comme pour `data/erp_mirror.db` (l. 67), dans le tout premier commit du chantier. |
| Le collecteur écrit dans l'automate | Client OPC UA sans aucun appel d'écriture dans le code ; compte lecture seule demandé à ETI. 80 variables `*PB_mmi` sont des boutons du pupitre (forçages couteau, freins, mandrins). |
| Les données machine remplacent la saisie opérateur | **Jamais d'écriture** dans `production_data`, `machines.dernier_metrage`, les arrêts ou le planning. La saisie reste le repère n° 1 ; la donnée machine est affichée **à côté**, pour comparaison. Exemple : `dernier_metrage` de la Cohésio 2 = 96 948 309, compteur automate = 81 238 664 — ce sont deux compteurs différents. |
| Un renvoi après coupure crée des doublons ou écrase une valeur | Insertion seule, clé (variable, horodatage), `INSERT OR IGNORE`. Aucun `UPDATE`/`DELETE` hors purge de rétention. |
| v1 et prod reçoivent des données contradictoires | v1 pendant le développement ; ensuite prod seule. v1 garde 7 jours. |
| Machine ou IP codée en dur | Référentiel en base (§ 5), édité dans Paramètres. Aucun `if machine == "Cohésio 2"`. |
| Heure | Le collecteur horodate en UTC epoch ; affichage converti en heure de Paris. |

## 5. Où vit quoi

**Dans `production.db`, par migration fichier** (référentiel, petit, sauvegardé) :

- `machine_sources` : machine_id → protocole, adresse, actif.
- `machine_variables` : source, nom automate, libellé, unité, rôle
  (vitesse, compteur, alarme, état…), bande morte, conservé oui/non.

**Dans les deux bases machine** (hors backups de promotion, sauvegardes propres décrites au § 2) :

- `signaux` : (variable_id, ts, valeur), clé primaire composite, `WITHOUT ROWID`.
- `signaux_minute` : agrégats min/max/moyenne/dernière valeur.
- `evenements` : arrêts détectés, alarmes, changements de rouleau, avec les
  60 s qui précèdent chaque arrêt.

Noms vérifiés : aucune table, route ou module existant ne porte `signaux`,
`telemetrie`, `opc` ou `automate`.

## 6. Étapes proposées

1. ~~Vérifier disque et RAM du VPS~~ — fait, OK. Rotation des backups de promotion à traiter à part.
2. Référentiel (migration) + base séparée + route d'ingestion, sur v1.
   **Codé le 16/12/2026** : migration `machine_signaux_referentiel`,
   `app/services/machine_signaux.py`, `app/routers/machine_signaux.py`
   (`POST /api/bridge/machine/signaux`, `GET /api/bridge/machine/config/{id}`,
   portée `machine:write`), `tests/test_machine_signaux.py`. Rejeu des 2 min
   réelles de la Cohésio 2 : 1 083 valeurs rangées, renvoi complet = 0 nouvelle
   valeur, 32 Ko de base brute. Règle retenue : pour un même horodatage, la
   première valeur reçue fait foi, dans l'historique comme dans le direct.
   Reste à faire dans Paramètres : l'écran d'édition des sources et variables.
3. Collecteur sur le PC SIFA, avec tampon local ; une semaine d'essai sur v1.
   **Codé le 16/12/2026** : `scripts/collecteur_opcua.py` (Python, asyncua
   2.1.0) et `scripts/collecteur_opcua.ps1` (essai, installation, état,
   désinstallation sur le poste Windows). Le poste n'a pas Python aujourd'hui :
   à installer une fois (python.org ou `winget install Python.Python.3.12`) ;
   le script crée ensuite son propre environnement `.venv-collecteur`.
   - Lecture seule imposée : les services d'écriture du client OPC UA sont
     neutralisés au chargement (`UaClient` / `UaSession`) ; testé.
   - Tampon SQLite local (`data/collecteur_opcua_source<N>.db`) : une coupure
     de MySifa ou d'internet ne perd rien ; testé avec un faux MySifa coupé.
   - Configuration relue dans MySifa toutes les 5 min (bandes mortes, rythme).
   - Tâche planifiée sans limite de durée (Windows tue sinon à 72 h), relancée
     chaque minute en cas d'arrêt, au démarrage du poste et chaque jour à 04:30.
   - Essai sur l'automate réel depuis le Mac : 317 variables, connexion en 5 s.
   - `tests/test_collecteur_opcua.py` : faux automate + faux MySifa ; ignoré
     proprement quand asyncua est absent (CI, VPS).
   - Poste Windows (16/12/2026) : `-Essai` passé du premier coup, Python 3.14.2
     choisi par `py -3`, 317 variables, 135 changements en 30 s.
   - Clé API tronquée (50 caractères au lieu de 68, `msk_` + 64 hex) :
     401 « Clé API invalide ». Le collecteur sort alors en code 3, et la tâche
     ne se relance PAS : Windows ne compte pas une sortie non nulle comme un
     échec, la relance « chaque minute » ne couvre que l'échec de lancement.
     Après correction du `.env`, lancer `Start-ScheduledTask -TaskName
     'MySifa - Collecteur machine'` (PowerShell administrateur).
   - Installation (16/12/2026) depuis le worktree
     `C:\Users\eleconte\Documents\GitHub\MySifa-opcua` : la tâche pointe sur ce
     dossier, son `.env` et son `data\`. Correctifs du premier passage : tampon
     dans `data\` (il tombait à la racine du dépôt, non ignoré par git) ;
     `-Etat` hors administrateur ne voit pas la tâche SYSTEM et le dit.
4. Vue en direct : vitesse, état, rouleau en cours, alarmes.
   **Codé le 16/12/2026** : onglet « En direct » dans /fabrication et sous-onglet
   Production › En direct de MyProd (`static/mysifa_machine_direct.js`, relu
   toutes les 3 s), réservés à `ROLES_MACHINE_DIRECT` (superadmin pendant
   l'essai). Paramètres › Machines › Données automate qualifie la source et
   chaque variable (`static/settings_machine_signaux.js`, API
   `/api/machine/*`, journalisée). Migration `machine_variables_affichage` :
   tuiles, ordre, décimales, objectif, et libellés français des 77 alarmes et
   11 avertissements de la Cohésio 2 — jamais sur une variable déjà qualifiée.
   - État affiché : en production / à l'arrêt (variable de rôle « vitesse »),
     automate injoignable, collecteur muet (rien depuis 60 s,
     `MACHINE_DIRECT_MUET_S`), aucune donnée reçue.
   - Collecteur 1.1 : envoi vide toutes les 20 s quand rien ne change, avec
     l'état de l'automate. Sans lui, machine arrêtée et collecteur coupé se
     confondraient. Un collecteur 1.0 continue de fonctionner (il ne dit
     simplement pas « automate injoignable ») : le mettre à jour sur le poste.
   - Essai réel : automate → collecteur sur le Mac → MySifa local, deux
     redémarrages du serveur pendant l'envoi, aucune valeur perdue (tampon).
   - `tests/test_machine_direct.py`.
5. Événements : arrêts détectés et mémoire avant arrêt ; rapprochement avec la saisie.
   **Codé le 17/12/2026** (`detecter`, `arrets_du_jour` dans
   `app/services/machine_signaux.py`, `GET /api/machine/arrets`).
   - Arrêt = vitesse sous `arret_vitesse_max` (1 m/min par défaut), aucune
     dépendance à un code automate ou opérateur. À partir de
     `arret_duree_min_s` (30 s, choix d'Eugène) l'arrêt a sa ligne ; en
     dessous c'est un micro-arrêt, compté en bloc. Les deux seuils se règlent
     par source dans Paramètres › Machines › Données automate (migration
     `machine_sources_arrets`).
   - Détection à la réception, dans l'ordre des horodatages ; table
     `evenements` de `machine_signaux.db`, conservée indéfiniment. Un renvoi
     de tampon ne crée rien en double. Les alarmes et avertissements sont
     aussi des événements : ceux actifs dans la minute avant l'arrêt ou
     pendant sont donnés comme cause.
   - Mémoire avant arrêt : les valeurs des tuiles sur les
     `MACHINE_AVANT_ARRET_S` (60 s) qui précèdent un arrêt, copiées dans
     l'événement à sa fermeture, donc gardées après la purge des valeurs
     brutes.
   - Première détection d'une source : les 36 h déjà présentes dans la base
     brute sont rejouées, pour retrouver les arrêts d'avant la mise en service.
   - Rapprochement, en lecture seule : l'opération en vigueur au début de
     l'arrêt (moins de 8 h), ou une saisie pendant l'arrêt ou dans les
     `MACHINE_RAPPROCHEMENT_MARGE_MIN` (5 min) qui suivent. Toute catégorie
     autre que `MACHINE_CATEGORIES_MARCHE` (production) justifie l'arrêt ;
     sinon « non saisi ».
   - Affichage : sous la carte En direct (/fabrication, MyProd › Production),
     jour au choix, ligne dépliable sur la minute avant l'arrêt.
   - Non vu : un arrêt qui commence et finit pendant une coupure du
     collecteur. Pas encore fait : changements de rouleau, demande
     d'explication à l'opérateur pour un arrêt non saisi.
   - `tests/test_machine_arrets.py`.
5 bis. Journal automatique de marche. **Codé le 17/12/2026**
   (`app/services/machine_journal.py`, `GET /api/machine/journal`,
   `POST /api/machine/journal/qualifier`).
   But d'Eugène : les passages arrêt / production et le métrage se saisissent
   seuls ; le conducteur ne donne que le qualitatif (cause et contexte d'un
   arrêt, son dossier, son arrivée, son départ). Ses choix :
   - **Dans notre coin d'abord** : tant que ce n'est pas éprouvé, le journal
     vit dans la base des données machine. La saisie de production est lue
     (dossier et conducteur en vigueur, cause saisie), jamais écrite. Une
     première version du même jour écrivait dans la saisie sur validation ;
     elle a été retirée avant d'avoir servi (aucune ligne en prod).
   - **Vitesse à 0 = arrêt**, sans exception. Segments : production (les
     micro-arrêts y restent, comptés à part), arrêt (au moins
     `arret_duree_min_s`), calage, sans données (collecteur muet).
   - **Calage déduit du dossier** (corrigé le 17/12 sur les cas réels de la
     Cohésio 2) : il commence au passage d'un NOUVEAU dossier (01 ou
     opération de calage sur un autre dossier que celui qui tournait, ou sur
     le même après sa clôture) et dure tant que la machine n'est pas stable :
     première marche sans interruption de `marche_stable_s` (120 s,
     Paramètres) où le compteur avance. Une saisie de production n'y met pas
     fin. Le calage d'un seul tenant fait UNE ligne du journal, avec la
     saisie qui l'a ouvert, ses mètres et ses essais de marche.
   - **Changement de dossier** : entre la clôture d'un dossier et le début
     du suivant, conducteur en poste (ancien « sans dossier »).
   - **Comparaison avec la saisie de Bastien, 18/12 au matin** — quatre
     corrections :
     1. *Hors poste* : personne en poste et aucun passage (nuit) n'est plus
        un arrêt (6 h 40 d'« arrêt 87 » gonflaient les arrêts du jour).
     2. *Marche sans avance* : une marche où le compteur ne bouge pas est un
        essai, rattaché à l'arrêt qui l'entoure, pas de la production.
     3. *Arrêt expliqué* (53, 61, 59… saisi ou qualifié) : une seule ligne
        jusqu'à la marche stable qui contient la saisie de production
        suivante — le 61 Nettoyage de 06:41 à 07:29 faisait neuf arrêts.
        Une marche de `MACHINE_MARCHE_OUBLI_S` (600 s) avant cette saisie y
        met fin quand même. Qualifier la ligne qualifie chacun de ses arrêts.
        Le calage finit de même : à la marche stable qui suit la saisie de
        production (ou la première marche stable sans saisie).
     4. *Personnel* (01, 86, 87, 89) n'est jamais la cause d'un arrêt
        (`MACHINE_CATEGORIES_PERSONNEL`) : le 01 ressaisi après le plantage
        de 08:17 expliquait les arrêts suivants.
   - **Visuel** : poste en cours et journal sous les cartes, pleine largeur,
     en tableau comme la liste des saisies de MyProd (Heure, Opération,
     Durée, Conducteur, Dossier, Métrage, Vitesse, Contexte).
     Les saisies de personnel (arrivée, départ, début et fin de dossier) y
     figurent comme repères ; un arrêt expliqué par un code de catégorie
     nettoyage a sa propre couleur (`--c2`).
   - **Seuil de saisie** (21/12) : le conducteur n'a pas à saisir les arrêts
     courts. Un arrêt sans cause n'est « à qualifier » qu'au-delà de
     `machine_sources.saisie_arret_min_s` (5 min par défaut, Paramètres ›
     Machines › Données automate) ; les plus courts restent dans le journal
     et dans le temps d'arrêt.
   - **Fin de calage proposée** (21/12) : à la clôture d'un dossier, l'écran
     Calage affiche sous « Fin calage » l'heure lue sur la machine — début de
     la première marche de `MACHINE_FIN_CALAGE_STABLE_S` (10 min) sans
     interruption, compteur qui avance — avec un bouton pour la prendre. Le
     conducteur choisit ; la correction passe par la déclaration de calage
     existante (`calage_cloture.appliquer`), le journal n'écrit rien.
   - **Arrêts détectés dans la saisie** (21/12) : dans la saisie de
     production, au-dessus de la liste, le conducteur voit les arrêts du jour
     de SES périodes, terminés, sans cause et au-delà du seuil de saisie
     (`app/services/arrets_detectes.py`). Il choisit la cause : son clic écrit
     l'arrêt à l'heure machine et la reprise à sa fin (88, ou le calage en
     cours s'il calait), `est_manuel = 1`, tracé au journal d'audit. Refusé
     si une saisie tombe pendant l'arrêt. Une machine sans source automate
     active n'affiche rien : aujourd'hui, seule la Cohésio 2.
   - **Compteur rempli par la machine** (21/12) : le compteur des conducteurs
     et celui de l'automate avancent du même métrage, décalés de 15,72 M m
     (456 m d'écart sur 104 640 m du 17 au 21/12). Les champs compteur
     (démarrage, fin, fin de calage, changement d'outil, relais) sont remplis
     avec automate + décalage, médiane des 30 derniers relevés saisis
     (`app/services/compteur_machine.py`). Rien si le collecteur se tait ou
     si l'automate ne répond pas. Le relevé conducteur reste la référence.
   - **Vue En direct resserrée, TRS du poste** (21/12) : en tête de chaque
     carte, l'état, un TRS du poste (disponibilité × performance × qualité),
     quatre indicateurs, l'avancement du dossier par rapport au planning, la
     frise de la journée et ce qui reste à traiter ; détail de l'automate et
     journal repliés dessous. Calcul : `app/services/machine_suivi.py`,
     `GET /api/machine/suivi` ; rendu : `static/mysifa_machine_suivi.js`.
     Performance = mètres / temps de production / vitesse cible de la source
     (Paramètres, champ « Vitesse cible »), à défaut la vitesse habituelle
     (90e centile des vitesses en marche sur 7 jours). Qualité = moyenne de
     trois éléments. TRS personnel (21/12) : calculé par conducteur sur ses
     périodes de la journée ; la carte montre le dernier, les autres en
     pastilles. « Disponibilité » affichée « Temps de marche ». Contrôles : le
     temps de production est découpé en tranches de l'intervalle du contrôle,
     chacune attend un contrôle conforme ; fait par un autre que le
     conducteur, il compte pour moitié. Traçabilité : par catégorie de bobine, mètres déroulés
     depuis le dernier vrai scan (une reprise « même matière » n'en est pas
     un) comparés au métrage habituel d'une bobine, mesuré sur l'automate
     entre deux scans ; au-delà de 1,3 fois, bobine changée sans scan.
     Arrêts saisis. Une saisie au code hors référentiel (mouvement de stock
     recopié) est ignorée par le journal. Sans donnée machine sur le poste, ni TRS ni
     qualité : un facteur inconnu rend le TRS inconnu. Champ compteur non
     rempli : la raison s'affiche dessous (collecteur muet, automate
     injoignable, aucun relevé pour caler). v1 ne reçoit les valeurs que si
     le poste collecteur a MYSIFA_MACHINE_COPIE_URL.
   - **Arrêt écrit automatiquement** (21/12) : un arrêt terminé au-delà du
     seuil de saisie de la source s'écrit seul dans la saisie, à l'heure de
     la machine, avec le code « Arrêt à préciser »
     (MACHINE_CODE_ARRET_A_PRECISER, 49, migration
     operation_arret_a_preciser), suivi de la reprise. Le conducteur choisit
     la cause après coup dans le bloc « arrêts sans cause » : la ligne prend
     le code choisi, rien n'est ajouté. Tant que le code reste, l'arrêt est
     « à saisir » dans le journal et le TRS. Déclenché à la réception des
     signaux (une fois par minute) et à l'ouverture de la saisie
     (`arrets_detectes.ecrire_auto`). Les arrêts sous le seuil restent
     comptés, jamais écrits.
   - **MyProd › Vue d'ensemble** (21/12, allégé le 22/12) : la carte d'une
     machine qui a une source active ajoute l'état temps réel sous le statut
     des saisies. L'essentiel seulement : en calage, en changement ou à
     l'arrêt, l'état et sa durée ; en marche, la vitesse, le métrage du
     dossier et le TRS (jamais de TRS en calage). `machine_suivi.resume`,
     gardé 15 s, posé en `direct` par /api/production/machine-status.
     Visible de tous ceux qui voient la vue d'ensemble ; la vue En direct
     reste à ROLES_MACHINE_DIRECT.
   - **Compteurs du dossier** (Poste en cours, dossiers du jour) : compteur
     au début, mètres depuis le début calage compris, levées (compteur dont
     l'unité est « levées » : `iAutomaticCutsCount_mmi`, une coupe de la
     tourelle par levée) et bobines = levées × fronts de la fiche technique
     (`coherence_fiche.nb_fronts`). Migration
     `machine_variables_accumulateur_levees`, qui renomme aussi « festonneur »
     en « accumulateur » (festoon = accumulateur de bande). Reprendre le dossier qui
     tournait (relève de 12:52 : 89, 87, 86, 01 du même dossier) n'est pas un
     calage ; un changement de contre-partie en cours de dossier non plus :
     son arrêt reste un arrêt, cause 59.
   - **Rebonds** : un état de moins de 60 s (la relève saisit quatre lignes
     en trois secondes) ne coupe pas les segments.
   - Même correction dans la saisie de production (liste MyProd et
     `calage_cloture.gache_calage`) : un calage saisi alors que le dossier a
     déjà produit dans ce passage n'est plus compté en mètres de calage
     (9933053 affichait 13 309 m : toute la production du matin depuis le 01).
     Le TEMPS de ces saisies va aussi en production (`calage_cloture.calages_en_production`,
     lu par `timings`, `rapport_dossier.intervalles` et le calage mesuré à la
     clôture) : vue d'ensemble MyProd, Retour de prod, Rentabilité.
   - **Cause d'un arrêt** : la saisie du conducteur l'explique (même
     rapprochement qu'à l'étape 5) ; une qualification donnée dans la vue (code
     des catégories d'arrêt et de calage + contexte libre, table
     `qualifications` de la base historique, schéma 5) la remplace dans le
     journal. La retirer rend la main à la saisie.
   - **Mètres** par segment d'après la variable de rôle « compteur » (m).
   - **Deux vitesses** : *en marche* = mètres ÷ temps où la machine tourne
     (micro-arrêts retirés). *Effective* = celle du dossier (précision
     d'Eugène le 17/12) : mètres ÷ temps de production et d'arrêts de
     chacun de ses passages, additionnés. Le calage n'y entre pas (précision
     du 17/12 au soir), ni le changement de dossier, ni la nuit entre deux
     passages, ni les périodes sans données.
   - **Passages d'un dossier**, lus dans la saisie : de « 01 Démarrer un
     dossier » à « 89 Fin de production » ; fin_dossier = 1 clôture le
     dossier, 0 le laisse reprendre au passage suivant (relève, lendemain :
     9932781 a fait quatre passages du 14 au 16/12). « 87 Départ personnel »
     interrompt aussi, « 86 Arrivée personnel » reprend un dossier non
     clôturé. Codes en configuration (`MACHINE_CODE_FIN_PRODUCTION`,
     `_ARRIVEE`, `_DEPART`). Hors passage, un segment n'a pas de dossier.
   - **Dossier en cours** au-dessus du journal, et sous le résumé du jour la
     liste des dossiers passés ce jour-là : chacun sur tous ses passages
     (14 jours en arrière au plus, jusqu'à la clôture précédente).
   - Vue En direct seulement, superadmin pendant l'essai.
   - **Poste en cours** : le conducteur déclare dans la vue son arrivée, son
     départ et le dossier sur lequel il est (à l'heure qu'il est, ou à une
     heure d'aujourd'hui de moins de 12 h). Table `declarations` de la base
     historique (schéma 6), retirables en cas d'erreur, journal d'audit. La
     plus récente information l'emporte, qu'elle vienne d'une déclaration ou
     d'une saisie de production ; sans rien pendant 14 h, plus personne n'est
     en poste. « Dossier terminé » se déclare aussi (clôture). Un dossier déclaré ouvre un
     calage comme « Démarrer un dossier ». Suggestions : comptes de
     fabrication et opérateurs vus sur la machine, dossiers en cours et en
     attente au planning.
   - Reste à faire : écriture dans la saisie une fois le journal validé (la
     saisie du conducteur requalifiera la ligne de l'automate, sans doublon).
   - `tests/test_machine_journal.py`.
6. Agrégats, rétention, backup séparé.
7. Cohésio 1 et partie presse quand ETI aura ouvert l'accès.
