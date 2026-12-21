"""Données machine lues sur les automates — stockage et réception.

Étude complète : `docs/donnees-machine-opcua.md`.

Un collecteur, posé sur un poste du réseau SIFA (le VPS ne voit pas
192.168.100.x), lit un serveur OPC UA et pousse les CHANGEMENTS de valeur à
`/api/bridge/machine/signaux`. Ce module les range.

Garanties, dans cet ordre d'importance :

1. **Rien n'est écrasé.** Une valeur reçue est insérée, jamais mise à jour :
   clé (variable, horodatage) et `INSERT OR IGNORE`. Un collecteur qui renvoie
   son tampon après une coupure ne crée ni doublon ni réécriture. Seule la
   table `courant` (dernière valeur connue, pour l'affichage en direct) se met
   à jour, et uniquement vers une valeur plus récente.
2. **Les valeurs ne touchent jamais `production.db`.** Elles vivent dans deux
   bases séparées, hors sauvegarde et hors restauration de la promotion :
   - `MACHINE_SIGNAUX_BRUTS_DB` : chaque changement, 90 jours glissants ;
   - `MACHINE_SIGNAUX_DB` : dernière valeur, état des collecteurs (puis
     agrégats et événements, conservés indéfiniment).
   `production.db` ne reçoit que le référentiel (`machine_sources`,
   `machine_variables`), et seulement quand une variable inconnue apparaît.
3. **La saisie opérateur reste le repère.** Aucun chemin d'ici n'écrit dans
   `production_data`, `machines`, les arrêts ou le planning.

Le schéma des deux bases séparées n'est pas une migration de `production.db` :
comme `erp_mirror.db`, ces fichiers ont leur propre version (`PRAGMA
user_version`), appliquée à la première connexion.
"""

import json
import logging
import math
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from config import (
    FUSEAU_HORAIRE,
    MACHINE_AVANT_ARRET_S,
    MACHINE_BRUTS_RETENTION_JOURS,
    MACHINE_CATEGORIES_MARCHE,
    MACHINE_DIRECT_MUET_S,
    MACHINE_RAPPROCHEMENT_MARGE_MIN,
    MACHINE_SIGNAUX_BRUTS_DB,
    MACHINE_SIGNAUX_DB,
    MACHINE_TROU_S,
)

journal = logging.getLogger(__name__)

# Nom réservé : le collecteur 1.3 l'envoie toutes les 30 s tant qu'il lit
# l'automate. Jamais rangé comme variable, il sert à repérer les trous.
MARQUEUR_LECTURE = "__lecture"
LOT_MAX = 5000                 # valeurs par envoi ; au-delà, le collecteur découpe
AVANCE_TOLEREE_MS = 5 * 60_000  # horloge du poste en avance : tolérance
TEXTE_MAX = 200

ROLES = ("mesure", "compteur", "vitesse", "etat", "alarme", "avertissement",
         "commande", "reglage", "texte")

# ─── Schéma des bases séparées ───────────────────────────────────────
# Une entrée par version. Ne jamais modifier une version déjà partie : en
# ajouter une, qui ne fait qu'ajouter.

_SCHEMA_BRUTS = {
    1: [
        """CREATE TABLE IF NOT EXISTS signaux (
               variable_id INTEGER NOT NULL,
               ts_ms       INTEGER NOT NULL,
               valeur,
               PRIMARY KEY (variable_id, ts_ms)
           ) WITHOUT ROWID""",
    ],
}

_SCHEMA_HIST = {
    1: [
        """CREATE TABLE IF NOT EXISTS courant (
               variable_id INTEGER PRIMARY KEY,
               source_id   INTEGER NOT NULL,
               ts_ms       INTEGER NOT NULL,
               valeur,
               recu_le     TEXT NOT NULL
           )""",
        "CREATE INDEX IF NOT EXISTS idx_courant_source ON courant(source_id)",
        """CREATE TABLE IF NOT EXISTS collecteurs (
               source_id     INTEGER PRIMARY KEY,
               collecteur    TEXT,
               version       TEXT,
               dernier_envoi TEXT NOT NULL,
               dernier_ts_ms INTEGER,
               nb_recus      INTEGER NOT NULL DEFAULT 0,
               nb_enregistres INTEGER NOT NULL DEFAULT 0
           )""",
    ],
    # Battement du collecteur 1.1 : il dit si l'automate lui répond.
    2: [
        "ALTER TABLE collecteurs ADD COLUMN automate_ok INTEGER",
    ],
    # Étape 5 : arrêts et alarmes détectés à la réception, conservés
    # indéfiniment. `avant` garde les valeurs des tuiles sur la minute qui
    # précède un arrêt : la base brute est purgée à 90 jours, pas elle.
    3: [
        """CREATE TABLE IF NOT EXISTS evenements (
               id          INTEGER PRIMARY KEY AUTOINCREMENT,
               source_id   INTEGER NOT NULL,
               type        TEXT    NOT NULL,
               variable_id INTEGER NOT NULL,
               debut_ms    INTEGER NOT NULL,
               fin_ms      INTEGER,
               debut_connu INTEGER NOT NULL DEFAULT 1,
               avant       TEXT,
               UNIQUE (source_id, type, variable_id, debut_ms)
           )""",
        "CREATE INDEX IF NOT EXISTS idx_evenements_source_debut ON evenements(source_id, debut_ms)",
        """CREATE TABLE IF NOT EXISTS detection (
               source_id  INTEGER PRIMARY KEY,
               curseur_ms INTEGER NOT NULL,
               etat       TEXT    NOT NULL
           )""",
    ],
    # Trous de données : un arrêt coupé par un trou a une fin inconnue (il a
    # duré AU MOINS jusque-là). Le trou lui-même est un événement « trou ».
    4: [
        "ALTER TABLE evenements ADD COLUMN fin_connue INTEGER NOT NULL DEFAULT 1",
    ],
    # Journal automatique : cause et contexte d'un arrêt donnés dans la vue En
    # direct. Ils restent ici tant que le journal n'écrit pas dans la saisie.
    5: [
        """CREATE TABLE IF NOT EXISTS qualifications (
               evenement_id INTEGER PRIMARY KEY,
               code         TEXT NOT NULL,
               libelle      TEXT,
               commentaire  TEXT,
               par          TEXT,
               le           TEXT
           )""",
    ],
    # Arrivée, départ et dossier déclarés par le conducteur dans la vue En
    # direct : même règle, ici tant que le journal n'écrit pas dans la saisie.
    6: [
        """CREATE TABLE IF NOT EXISTS declarations (
               id          INTEGER PRIMARY KEY AUTOINCREMENT,
               source_id   INTEGER NOT NULL,
               type        TEXT NOT NULL,
               ts_ms       INTEGER NOT NULL,
               conducteur  TEXT,
               no_dossier  TEXT,
               par         TEXT,
               le          TEXT
           )""",
        "CREATE INDEX IF NOT EXISTS idx_declarations_source_ts ON declarations(source_id, ts_ms)",
    ],
}

_schemas_ok = set()
_verrou_schema = threading.Lock()


def _appliquer_schema(conn, chemin, versions):
    if chemin in _schemas_ok:
        return
    with _verrou_schema:
        actuelle = conn.execute("PRAGMA user_version").fetchone()[0]
        for v in sorted(versions):
            if v <= actuelle:
                continue
            for sql in versions[v]:
                conn.execute(sql)
            conn.execute(f"PRAGMA user_version = {int(v)}")
            conn.commit()
        _schemas_ok.add(chemin)


@contextmanager
def _connexion(chemin, versions):
    dossier = os.path.dirname(os.path.abspath(chemin))
    os.makedirs(dossier, exist_ok=True)
    conn = sqlite3.connect(chemin, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.OperationalError:
        pass
    _appliquer_schema(conn, chemin, versions)
    try:
        yield conn
    finally:
        conn.close()


def bruts_db():
    """Base des valeurs brutes (90 jours)."""
    return _connexion(MACHINE_SIGNAUX_BRUTS_DB, _SCHEMA_BRUTS)


def historique_db():
    """Base durable : dernière valeur, collecteurs, puis agrégats et événements."""
    return _connexion(MACHINE_SIGNAUX_DB, _SCHEMA_HIST)


# ─── Qualification d'une variable inconnue ───────────────────────────

def role_devine(nom):
    """Rôle proposé à la création d'une variable, d'après la convention de
    nommage de l'automate. Simple proposition : Paramètres fait foi ensuite,
    et cette fonction ne réécrit jamais un rôle existant."""
    n = nom or ""
    if n.endswith("Alm") or n.endswith("Alm_mmi"):
        return "alarme"
    if n.endswith("Warn") or n.endswith("Warn_mmi"):
        return "avertissement"
    if n.lower().endswith("pb_mmi") or n.endswith("_PB_mmi"):
        return "commande"
    if n.startswith("s") and n[1:2].isupper():
        return "texte"
    return "mesure"


def type_de(valeur):
    if isinstance(valeur, bool):
        return "bool"
    if isinstance(valeur, int):
        return "int"
    if isinstance(valeur, float):
        return "real"
    if isinstance(valeur, str):
        return "text"
    return None


def normaliser(valeur):
    """Valeur telle qu'elle sera stockée. Lève ValueError si inacceptable."""
    if valeur is None:
        return None
    if isinstance(valeur, bool):
        return 1 if valeur else 0
    if isinstance(valeur, int):
        return valeur
    if isinstance(valeur, float):
        return valeur if math.isfinite(valeur) else None
    if isinstance(valeur, str):
        if len(valeur) > TEXTE_MAX:
            raise ValueError(f"texte trop long ({len(valeur)} > {TEXTE_MAX})")
        return valeur
    raise ValueError(f"type non pris en charge : {type(valeur).__name__}")


# ─── Référentiel (production.db) ─────────────────────────────────────

def source(conn, source_id):
    r = conn.execute(
        "SELECT id, machine_id, libelle, protocole, adresse, espace, "
        "intervalle_ms, actif FROM machine_sources WHERE id = ?",
        (source_id,),
    ).fetchone()
    return dict(r) if r else None


def _variables(conn, source_id):
    return {
        r["nom"]: (r["id"], r["enregistrer"])
        for r in conn.execute(
            "SELECT id, nom, enregistrer FROM machine_variables WHERE source_id = ?",
            (source_id,),
        )
    }


def declarer_variables(conn, source_id, exemples):
    """Crée les variables encore inconnues. `exemples` : {nom: valeur}.

    INSERT OR IGNORE : une variable déjà qualifiée dans Paramètres (libellé,
    rôle, bande morte) n'est jamais modifiée. Renvoie le nombre créé."""
    avant = conn.total_changes
    for nom, val in exemples.items():
        conn.execute(
            "INSERT OR IGNORE INTO machine_variables (source_id, nom, role, type_valeur) "
            "VALUES (?, ?, ?, ?)",
            (source_id, nom, role_devine(nom), type_de(val)),
        )
    conn.commit()
    return conn.total_changes - avant


def config_collecteur(conn, source_id):
    """Ce que le collecteur doit lire et comment : il la relit régulièrement,
    si bien qu'un réglage fait dans Paramètres s'applique sans le redéployer."""
    s = source(conn, source_id)
    if not s:
        return None
    variables = [
        dict(r) for r in conn.execute(
            "SELECT nom, bande_morte, enregistrer FROM machine_variables "
            "WHERE source_id = ? ORDER BY nom",
            (source_id,),
        )
    ]
    # `marqueur_lecture` : ce MySifa comprend le marqueur du collecteur 1.3.
    # Un MySifa plus ancien le rangerait comme une variable : le collecteur
    # ne le lui envoie pas.
    return {**s, "variables": variables, "lot_max": LOT_MAX,
            "marqueur_lecture": MARQUEUR_LECTURE}


# ─── Réception d'un lot ──────────────────────────────────────────────

def enregistrer_lot(conn_prod, source_id, valeurs, collecteur="", version="",
                    maintenant_ms=None, automate_ok=None):
    """Range un lot de changements de valeur.

    `valeurs` : liste de dicts {"n": nom, "t": horodatage ms UTC, "v": valeur}.
    `conn_prod` : connexion à production.db, lue pour le référentiel, écrite
    seulement pour déclarer une variable inconnue.
    `automate_ok` : le collecteur dit si l'automate lui répond. Un lot vide est
    un battement : rien n'est rangé, seul l'état du collecteur est rafraîchi.

    Renvoie un bilan. Lève LookupError (source inconnue), PermissionError
    (source désactivée) ou ValueError (lot trop gros).
    """
    s = source(conn_prod, source_id)
    if not s:
        raise LookupError(f"Source {source_id} inconnue.")
    if not s["actif"]:
        raise PermissionError(f"Source {source_id} désactivée dans Paramètres.")
    if len(valeurs) > LOT_MAX:
        raise ValueError(f"Lot de {len(valeurs)} valeurs : maximum {LOT_MAX} par envoi.")

    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    plancher = maintenant_ms - MACHINE_BRUTS_RETENTION_JOURS * 86_400_000
    plafond = maintenant_ms + AVANCE_TOLEREE_MS

    rejets = []
    propres = []
    lectures = []
    for i, item in enumerate(valeurs):
        nom = item.get("n")
        ts = item.get("t")
        if not isinstance(nom, str) or not nom or len(nom) > 200:
            rejets.append({"index": i, "motif": "nom de variable absent ou invalide"})
            continue
        if isinstance(ts, bool) or not isinstance(ts, int):
            rejets.append({"index": i, "motif": "horodatage absent (entier, ms UTC)"})
            continue
        if ts < plancher:
            rejets.append({"index": i, "motif": "horodatage plus ancien que la rétention"})
            continue
        if ts > plafond:
            rejets.append({"index": i, "motif": "horodatage dans le futur (horloge du poste ?)"})
            continue
        if nom == MARQUEUR_LECTURE:
            lectures.append(ts)
            continue
        try:
            v = normaliser(item.get("v"))
        except ValueError as e:
            rejets.append({"index": i, "motif": str(e)})
            continue
        propres.append((nom, ts, v, item.get("v")))

    connues = _variables(conn_prod, source_id)
    inconnues = {nom: brut for nom, _, _, brut in propres if nom not in connues}
    crees = declarer_variables(conn_prod, source_id, inconnues) if inconnues else 0
    if crees or inconnues:
        connues = _variables(conn_prod, source_id)

    a_stocker = []
    derniers = {}
    for nom, ts, v, _ in propres:
        var_id, enregistrer = connues[nom]
        if enregistrer:
            a_stocker.append((var_id, ts, v))
        prec = derniers.get(var_id)
        # Strictement plus récent : pour un même horodatage, la PREMIÈRE
        # valeur reçue fait foi, comme dans la base brute (INSERT OR IGNORE).
        if prec is None or ts > prec[0]:
            derniers[var_id] = (ts, v)

    enregistres = 0
    if a_stocker:
        with bruts_db() as b:
            avant = b.total_changes
            b.executemany(
                "INSERT OR IGNORE INTO signaux (variable_id, ts_ms, valeur) VALUES (?, ?, ?)",
                a_stocker,
            )
            b.commit()
            enregistres = b.total_changes - avant

    recu_le = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    dernier_ts = max((ts for _, ts, _, _ in propres), default=None)
    with historique_db() as h:
        h.executemany(
            """INSERT INTO courant (variable_id, source_id, ts_ms, valeur, recu_le)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(variable_id) DO UPDATE SET
                   ts_ms = excluded.ts_ms, valeur = excluded.valeur,
                   recu_le = excluded.recu_le
               WHERE excluded.ts_ms > courant.ts_ms""",
            [(vid, source_id, ts, v, recu_le) for vid, (ts, v) in derniers.items()],
        )
        h.execute(
            """INSERT INTO collecteurs (source_id, collecteur, version, dernier_envoi,
                                        dernier_ts_ms, nb_recus, nb_enregistres,
                                        automate_ok)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source_id) DO UPDATE SET
                   collecteur = excluded.collecteur, version = excluded.version,
                   dernier_envoi = excluded.dernier_envoi,
                   automate_ok = COALESCE(excluded.automate_ok, collecteurs.automate_ok),
                   dernier_ts_ms = MAX(COALESCE(collecteurs.dernier_ts_ms, 0),
                                       COALESCE(excluded.dernier_ts_ms, 0)),
                   nb_recus = collecteurs.nb_recus + excluded.nb_recus,
                   nb_enregistres = collecteurs.nb_enregistres + excluded.nb_enregistres""",
            (source_id, (collecteur or "")[:100], (version or "")[:40], recu_le,
             dernier_ts, len(valeurs), enregistres,
             None if automate_ok is None else int(bool(automate_ok))),
        )
        h.commit()

    # Arrêts et alarmes. Une erreur ici ne fait jamais perdre un lot : les
    # valeurs sont déjà rangées, seule la détection de ce lot manquerait.
    try:
        detecter(conn_prod, source_id,
                 [(connues[nom][0], ts, v) for nom, ts, v, _ in propres], lectures)
    except Exception:
        journal.exception("Détection des arrêts : lot de la source %s ignoré.", source_id)

    return {
        "recus": len(valeurs),
        "enregistres": enregistres,
        "deja_recus": len(a_stocker) - enregistres,
        "non_enregistres": len(propres) - len(a_stocker),
        "variables_creees": crees,
        "rejets": rejets[:50],
        "nb_rejets": len(rejets),
    }


def purger_bruts(maintenant_ms=None):
    """Efface les valeurs brutes au-delà de la rétention. Seule suppression de
    tout le module ; elle ne touche que la base brute."""
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    seuil = maintenant_ms - MACHINE_BRUTS_RETENTION_JOURS * 86_400_000
    with bruts_db() as b:
        ids = [r[0] for r in b.execute("SELECT DISTINCT variable_id FROM signaux")]
        n = 0
        for vid in ids:
            n += b.execute(
                "DELETE FROM signaux WHERE variable_id = ? AND ts_ms < ?", (vid, seuil)
            ).rowcount
        b.commit()
    return n


# ─── Vue en direct ───────────────────────────────────────────────────
# Lecture seule : production.db pour le référentiel, la base historique pour
# la dernière valeur et l'état du collecteur. Rien n'est écrit.

_PREFIXES_NOM = ("bt", "b", "i", "r", "s")
_SUFFIXES_NOM = ("_mmi", "Alm", "Warn", "_PB")


def libelle_par_defaut(nom):
    """Nom lisible tiré du nom automate, tant que Paramètres n'a pas donné de
    libellé : « bGuardOpenedFestoonFrontDoorAlm » → « Guard opened festoon
    front door »."""
    n = nom or ""
    for suf in _SUFFIXES_NOM * 2:
        if n.endswith(suf) and len(n) > len(suf):
            n = n[: -len(suf)]
    for pre in _PREFIXES_NOM:
        suite = n[len(pre):len(pre) + 1]
        if n.startswith(pre) and (suite.isupper() or suite.isdigit()):
            n = n[len(pre):]
            break
    mots, mot = [], ""
    for i, c in enumerate(n.replace("_", " ")):
        if c == " ":
            if mot:
                mots.append(mot)
            mot = ""
            continue
        suivant = n[i + 1] if i + 1 < len(n) else ""
        if mot and c.isupper() and (not mot[-1].isupper() or suivant.islower()):
            mots.append(mot)
            mot = ""
        mot += c
    if mot:
        mots.append(mot)
    if not mots:
        return nom or ""
    texte = " ".join(m if (m.isupper() and len(m) > 1) else m.lower() for m in mots)
    return texte[:1].upper() + texte[1:]


def _vrai(valeur):
    if valeur is None:
        return False
    if isinstance(valeur, (int, float)):
        return valeur != 0
    return str(valeur).strip().lower() in ("1", "true", "vrai")


def _num(valeur):
    if valeur is None or isinstance(valeur, str):
        try:
            return float(valeur) if valeur not in (None, "") else None
        except ValueError:
            return None
    try:
        f = float(valeur)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _en_marche(vitesse, seuil):
    """La machine tourne si sa vitesse atteint le seuil d'arrêt de la source."""
    f = _num(vitesse)
    if f is None:
        return False
    return f >= (seuil if seuil is not None else 1)


def _age_s(texte, maintenant):
    try:
        return max(0, int((maintenant - datetime.strptime(texte, "%Y-%m-%dT%H:%M:%S")).total_seconds()))
    except (TypeError, ValueError):
        return None


def etat_direct(conn_prod, machine_id=None, maintenant=None):
    """État en direct de chaque source active (ou de celles d'une machine).

    Statut, du plus grave au plus normal :
      jamais               aucun envoi reçu de cette source
      collecteur_muet      rien reçu depuis MACHINE_DIRECT_MUET_S
      automate_injoignable le collecteur vit mais l'automate ne répond pas
      production / arret   d'après la variable de rôle « vitesse »
      connecte             pas de variable « vitesse » pour trancher
    """
    maintenant = maintenant or datetime.now()
    sql = (
        "SELECT s.id, s.libelle, s.machine_id, s.actif, s.arret_vitesse_max, m.nom AS machine_nom "
        "FROM machine_sources s JOIN machines m ON m.id = s.machine_id WHERE s.actif = 1"
    )
    args = []
    if machine_id is not None:
        sql += " AND s.machine_id = ?"
        args.append(machine_id)
    sources = [dict(r) for r in conn_prod.execute(sql + " ORDER BY m.nom, s.libelle", args)]
    if not sources:
        return []
    ids = [s["id"] for s in sources]
    marques = ",".join("?" * len(ids))
    variables = {}
    for r in conn_prod.execute(
        f"SELECT id, source_id, nom, libelle, unite, role, afficher, ordre, decimales, "
        f"cible_variable_id FROM machine_variables WHERE source_id IN ({marques})", ids
    ):
        variables[r["id"]] = dict(r)

    with historique_db() as h:
        courant = {
            r["variable_id"]: (r["valeur"], r["ts_ms"])
            for r in h.execute(
                f"SELECT variable_id, valeur, ts_ms FROM courant WHERE source_id IN ({marques})", ids
            )
        }
        collecteurs = {
            r["source_id"]: dict(r)
            for r in h.execute(
                f"SELECT source_id, collecteur, version, dernier_envoi, automate_ok "
                f"FROM collecteurs WHERE source_id IN ({marques})", ids
            )
        }

    sortie = []
    for s in sources:
        vs = [v for v in variables.values() if v["source_id"] == s["id"]]
        c = collecteurs.get(s["id"])
        age = _age_s(c["dernier_envoi"], maintenant) if c else None

        def valeur(v):
            return courant.get(v["id"], (None, None))

        tuiles = []
        for v in sorted((v for v in vs if v["afficher"]), key=lambda v: (v["ordre"], v["id"])):
            val, ts = valeur(v)
            cible = None
            if v["cible_variable_id"] and v["cible_variable_id"] in variables:
                cible = valeur(variables[v["cible_variable_id"]])[0]
            tuiles.append({
                "id": v["id"], "libelle": v["libelle"] or libelle_par_defaut(v["nom"]),
                "unite": v["unite"] or "", "role": v["role"], "decimales": v["decimales"],
                "valeur": val, "ts_ms": ts, "cible": cible,
            })

        alarmes = []
        for v in vs:
            if v["role"] not in ("alarme", "avertissement"):
                continue
            val, ts = valeur(v)
            if _vrai(val):
                alarmes.append({
                    "id": v["id"], "role": v["role"], "ts_ms": ts,
                    "libelle": v["libelle"] or libelle_par_defaut(v["nom"]),
                })
        alarmes.sort(key=lambda a: (a["role"] != "alarme", -(a["ts_ms"] or 0)))

        vitesse = next((v for v in sorted(vs, key=lambda v: v["ordre"]) if v["role"] == "vitesse"), None)
        v_val = valeur(vitesse)[0] if vitesse else None
        if not c:
            statut = "jamais"
        elif age is None or age > MACHINE_DIRECT_MUET_S:
            statut = "collecteur_muet"
        elif c.get("automate_ok") == 0:
            statut = "automate_injoignable"
        elif vitesse is None or v_val is None:
            statut = "connecte"
        else:
            statut = "production" if _en_marche(v_val, s["arret_vitesse_max"]) else "arret"

        sortie.append({
            "source_id": s["id"], "source": s["libelle"],
            "machine_id": s["machine_id"], "machine": s["machine_nom"],
            "statut": statut,
            "vitesse": None if vitesse is None else {
                "libelle": vitesse["libelle"] or libelle_par_defaut(vitesse["nom"]),
                "unite": vitesse["unite"] or "", "valeur": v_val,
            },
            "collecteur": None if not c else {
                "poste": c["collecteur"], "version": c["version"],
                "dernier_envoi": c["dernier_envoi"], "age_s": age,
                "automate_ok": None if c.get("automate_ok") is None else bool(c["automate_ok"]),
            },
            "tuiles": tuiles,
            "alarmes": alarmes,
        })
    return sortie


# ─── Référentiel : lecture et édition (Paramètres) ───────────────────
# Seules ces fonctions modifient le référentiel, et seulement les champs
# listés : le nom automate d'une variable et sa source ne bougent jamais (ils
# sont la clé de rapprochement avec ce que l'automate envoie).

CHAMPS_SOURCE = {"libelle", "adresse", "espace", "intervalle_ms", "actif",
                 "arret_vitesse_max", "arret_duree_min_s", "marche_stable_s", "saisie_arret_min_s",
                 "vitesse_cible"}
CHAMPS_VARIABLE = {"libelle", "unite", "role", "bande_morte", "enregistrer",
                   "afficher", "ordre", "decimales", "cible_variable_id"}


def sources(conn_prod, machine_id=None):
    sql = (
        "SELECT s.id, s.machine_id, m.nom AS machine, s.libelle, s.protocole, s.adresse, "
        "s.espace, s.intervalle_ms, s.actif, s.arret_vitesse_max, s.arret_duree_min_s, "
        "s.marche_stable_s, s.saisie_arret_min_s, s.vitesse_cible, "
        "(SELECT COUNT(*) FROM machine_variables v WHERE v.source_id = s.id) AS nb_variables "
        "FROM machine_sources s JOIN machines m ON m.id = s.machine_id"
    )
    args = []
    if machine_id is not None:
        sql += " WHERE s.machine_id = ?"
        args.append(machine_id)
    lignes = [dict(r) for r in conn_prod.execute(sql + " ORDER BY m.nom, s.libelle", args)]
    if lignes:
        with historique_db() as h:
            col = {r["source_id"]: dict(r) for r in h.execute(
                "SELECT source_id, collecteur, version, dernier_envoi, automate_ok, "
                "nb_recus, nb_enregistres FROM collecteurs")}
        for l in lignes:
            l["collecteur"] = col.get(l["id"])
    return lignes


def variables_source(conn_prod, source_id):
    lignes = [dict(r) for r in conn_prod.execute(
        "SELECT id, nom, libelle, unite, role, type_valeur, bande_morte, enregistrer, "
        "afficher, ordre, decimales, cible_variable_id FROM machine_variables "
        "WHERE source_id = ? ORDER BY afficher DESC, ordre, nom", (source_id,))]
    with historique_db() as h:
        cour = {r["variable_id"]: (r["valeur"], r["ts_ms"]) for r in h.execute(
            "SELECT variable_id, valeur, ts_ms FROM courant WHERE source_id = ?", (source_id,))}
    for l in lignes:
        l["valeur"], l["ts_ms"] = cour.get(l["id"], (None, None))
        l["libelle_defaut"] = libelle_par_defaut(l["nom"])
    return lignes


def _texte(v, maxi):
    if v is None:
        return None
    v = str(v).strip()
    if len(v) > maxi:
        raise ValueError(f"Texte trop long ({maxi} caractères au plus).")
    return v or None


def _verifier_variable(conn_prod, var_id, champs):
    propres = {}
    for k, v in champs.items():
        if k not in CHAMPS_VARIABLE:
            raise ValueError(f"Champ « {k} » non modifiable.")
        if k == "libelle":
            propres[k] = _texte(v, 120)
        elif k == "unite":
            propres[k] = _texte(v, 20)
        elif k == "role":
            if v not in ROLES:
                raise ValueError("Rôle inconnu — " + ", ".join(ROLES) + ".")
            propres[k] = v
        elif k == "bande_morte":
            f = float(v or 0)
            if not math.isfinite(f) or f < 0:
                raise ValueError("Bande morte invalide — nombre positif ou nul.")
            propres[k] = f
        elif k in ("enregistrer", "afficher"):
            propres[k] = 1 if v else 0
        elif k == "ordre":
            propres[k] = int(v or 0)
        elif k == "decimales":
            if v in (None, ""):
                propres[k] = None
            else:
                d = int(v)
                if not 0 <= d <= 6:
                    raise ValueError("Décimales : entre 0 et 6.")
                propres[k] = d
        elif k == "cible_variable_id":
            if v in (None, "", 0):
                propres[k] = None
            else:
                ok = conn_prod.execute(
                    "SELECT 1 FROM machine_variables c JOIN machine_variables v "
                    "ON v.source_id = c.source_id WHERE c.id = ? AND v.id = ? AND c.id != v.id",
                    (int(v), var_id)).fetchone()
                if not ok:
                    raise ValueError("Objectif : une autre variable de la même source.")
                propres[k] = int(v)
    return propres


def modifier_variable(conn_prod, var_id, champs):
    """Met à jour les champs qualifiables d'une variable. Renvoie (avant, après)."""
    avant = conn_prod.execute("SELECT * FROM machine_variables WHERE id = ?", (var_id,)).fetchone()
    if not avant:
        raise LookupError(f"Variable {var_id} inconnue.")
    propres = _verifier_variable(conn_prod, var_id, champs)
    if propres:
        conn_prod.execute(
            "UPDATE machine_variables SET " + ", ".join(f"{k} = ?" for k in propres) + " WHERE id = ?",
            (*propres.values(), var_id))
        conn_prod.commit()
    apres = conn_prod.execute("SELECT * FROM machine_variables WHERE id = ?", (var_id,)).fetchone()
    return dict(avant), dict(apres)


def _verifier_source(champs):
    propres = {}
    for k, v in champs.items():
        if k not in CHAMPS_SOURCE:
            raise ValueError(f"Champ « {k} » non modifiable.")
        if k == "libelle":
            propres[k] = _texte(v, 80)
            if not propres[k]:
                raise ValueError("Libellé obligatoire.")
        elif k == "adresse":
            a = _texte(v, 200)
            if not a or not a.startswith("opc.tcp://"):
                raise ValueError("Adresse invalide — opc.tcp://hôte:port.")
            propres[k] = a
        elif k == "espace":
            propres[k] = _texte(v, 200)
        elif k == "intervalle_ms":
            i = int(v)
            if not 200 <= i <= 60_000:
                raise ValueError("Intervalle de lecture : entre 200 ms et 60 s.")
            propres[k] = i
        elif k == "actif":
            propres[k] = 1 if v else 0
        elif k == "arret_vitesse_max":
            f = float(v)
            if not math.isfinite(f) or not 0 < f <= 1000:
                raise ValueError("Vitesse d'arrêt : plus de 0, au plus 1 000.")
            propres[k] = f
        elif k == "arret_duree_min_s":
            i = int(v)
            if not 1 <= i <= 3600:
                raise ValueError("Durée minimale d'un arrêt : entre 1 s et 1 h.")
            propres[k] = i
        elif k == "marche_stable_s":
            i = int(v)
            if not 10 <= i <= 3600:
                raise ValueError("Marche stable : entre 10 s et 1 h.")
            propres[k] = i
        elif k == "saisie_arret_min_s":
            i = int(v)
            if not 0 <= i <= 7200:
                raise ValueError("Arrêt à saisir : entre 0 et 120 min.")
            propres[k] = i
        elif k == "vitesse_cible":
            if v is None or str(v).strip() == "":
                propres[k] = None
            else:
                f = float(v)
                if not 1 <= f <= 2000:
                    raise ValueError("Vitesse cible : entre 1 et 2 000, ou vide pour la vitesse habituelle.")
                propres[k] = f
    return propres


def modifier_source(conn_prod, source_id, champs):
    avant = conn_prod.execute("SELECT * FROM machine_sources WHERE id = ?", (source_id,)).fetchone()
    if not avant:
        raise LookupError(f"Source {source_id} inconnue.")
    propres = _verifier_source(champs)
    if propres:
        conn_prod.execute(
            "UPDATE machine_sources SET " + ", ".join(f"{k} = ?" for k in propres) + " WHERE id = ?",
            (*propres.values(), source_id))
        conn_prod.commit()
    apres = conn_prod.execute("SELECT * FROM machine_sources WHERE id = ?", (source_id,)).fetchone()
    return dict(avant), dict(apres)


def creer_source(conn_prod, machine_id, champs):
    if not conn_prod.execute("SELECT 1 FROM machines WHERE id = ?", (machine_id,)).fetchone():
        raise LookupError(f"Machine {machine_id} inconnue.")
    propres = _verifier_source({"intervalle_ms": 1000, "actif": 1, **champs})
    for k in ("libelle", "adresse"):
        if not propres.get(k):
            raise ValueError("Libellé et adresse obligatoires.")
    # La contrainte UNIQUE laisse passer deux espaces NULL : on compare ici.
    if conn_prod.execute(
        "SELECT 1 FROM machine_sources WHERE machine_id = ? AND adresse = ? "
        "AND COALESCE(espace, '') = COALESCE(?, '')",
        (machine_id, propres["adresse"], propres.get("espace"))).fetchone():
        raise ValueError("Cette machine a déjà une source à cette adresse.")
    try:
        cur = conn_prod.execute(
            "INSERT INTO machine_sources (machine_id, libelle, protocole, adresse, espace, "
            "intervalle_ms, actif) VALUES (?, ?, 'opcua', ?, ?, ?, ?)",
            (machine_id, propres["libelle"], propres["adresse"], propres.get("espace"),
             propres["intervalle_ms"], propres["actif"]))
    except sqlite3.IntegrityError:
        raise ValueError("Cette machine a déjà une source à cette adresse.")
    conn_prod.commit()
    return cur.lastrowid


# ─── Arrêts et alarmes (étape 5) ─────────────────────────────────────
# Détectés à la réception, dans l'ordre des horodatages, à partir de la
# variable de rôle « vitesse » et des variables « alarme » / « avertissement ».
# Une ligne d'`evenements` par arrêt (vitesse sous le seuil de la source) et
# par alarme levée ; on ne fait que l'ouvrir puis la refermer.
#
# Un renvoi de tampon après coupure rejoue des valeurs déjà vues : l'état ne
# change que sur une transition, donc rejouer une valeur identique ne crée
# rien. Une valeur plus ancienne que le curseur de la source est ignorée.
#
# Ce qu'on ne voit pas : un arrêt qui commence et finit pendant que le
# collecteur est coupé. Un arrêt dont on ne connaît pas le début (la première
# valeur reçue est déjà un arrêt) est marqué `debut_connu = 0`.

_TYPES_ALARME = ("alarme", "avertissement")
# À la première détection d'une source, on rejoue ce que la base brute garde
# déjà sur cette fenêtre : les arrêts survenus avant la mise en service de la
# détection apparaissent aussi.
RATTRAPAGE_H = 36


def _parametres_arret(conn_prod, source_id):
    r = conn_prod.execute(
        "SELECT arret_vitesse_max, arret_duree_min_s FROM machine_sources WHERE id = ?",
        (source_id,)).fetchone()
    if not r:
        return 1.0, 30
    return float(r["arret_vitesse_max"]), int(r["arret_duree_min_s"])


def _variables_suivies(conn_prod, source_id):
    """(id de la variable vitesse ou None, {id: rôle} des alarmes)."""
    vitesse = None
    alarmes = {}
    for r in conn_prod.execute(
            "SELECT id, role FROM machine_variables WHERE source_id = ? "
            "AND role IN ('vitesse', 'alarme', 'avertissement') ORDER BY ordre, id",
            (source_id,)):
        if r["role"] == "vitesse":
            if vitesse is None:
                vitesse = r["id"]
        else:
            alarmes[r["id"]] = r["role"]
    return vitesse, alarmes


def _ouvrir(h, source_id, type_, variable_id, debut_ms, debut_connu):
    h.execute(
        "INSERT OR IGNORE INTO evenements (source_id, type, variable_id, debut_ms, debut_connu) "
        "VALUES (?, ?, ?, ?, ?)",
        (source_id, type_, variable_id, debut_ms, 1 if debut_connu else 0))
    return h.execute(
        "SELECT id FROM evenements WHERE source_id = ? AND type = ? AND variable_id = ? AND debut_ms = ?",
        (source_id, type_, variable_id, debut_ms)).fetchone()[0]


def _fermer(h, ev_id, fin_ms, fin_connue=True):
    h.execute("UPDATE evenements SET fin_ms = ?, fin_connue = ? WHERE id = ? AND fin_ms IS NULL",
              (fin_ms, 1 if fin_connue else 0, ev_id))
    r = h.execute("SELECT debut_ms FROM evenements WHERE id = ?", (ev_id,)).fetchone()
    return r[0] if r else None


def detecter(conn_prod, source_id, valeurs, lectures=()):
    """Ouvre et ferme les arrêts et alarmes d'après un lot reçu.

    `valeurs` : [(variable_id, ts_ms, valeur)], dans n'importe quel ordre.
    `lectures` : horodatages des marqueurs « je lis » du collecteur 1.3.
    Toute valeur reçue prouve aussi que le collecteur lisait à cet instant.
    Une fois les marqueurs vus pour une source, plus de MACHINE_TROU_S sans
    rien reçu est un trou : arrêts et alarmes ouverts y sont coupés à la
    dernière lecture (fin inconnue), et l'état repart de zéro après.
    Renvoie {"ouverts": n, "fermes": n}."""
    vitesse_id, alarmes = _variables_suivies(conn_prod, source_id)
    suivies = [(ts, vid, v) for vid, ts, v in valeurs if vid == vitesse_id or vid in alarmes]
    # Instants de lecture : 1 = marqueur, 0 = simple valeur reçue.
    vus = {ts: 0 for _, ts, _ in valeurs}
    vus.update({ts: 1 for ts in lectures})
    if not suivies and not vus:
        return {"ouverts": 0, "fermes": 0}
    seuil, duree_min_s = _parametres_arret(conn_prod, source_id)

    with historique_db() as h:
        premiere = h.execute("SELECT 1 FROM detection WHERE source_id = ?",
                             (source_id,)).fetchone() is None
    if premiere and not suivies:
        # Le rattrapage part de la première valeur suivie : l'attendre.
        return {"ouverts": 0, "fermes": 0}
    if premiere:
        depuis = min(ts for ts, _, _ in suivies) - RATTRAPAGE_H * 3_600_000
        ids = [i for i in [vitesse_id, *alarmes] if i is not None]
        with bruts_db() as b:
            for vid in ids:
                suivies.extend((r["ts_ms"], vid, r["valeur"]) for r in b.execute(
                    "SELECT ts_ms, valeur FROM signaux WHERE variable_id = ? AND ts_ms >= ?",
                    (vid, depuis)))
    # Une entrée par instant de lecture (vid None), avant les valeurs du même
    # instant : le trou se constate avant de traiter ce qui arrive après lui.
    entrees = [(ts, -1, None, m) for ts, m in vus.items()]
    entrees += [(ts, vid, v, None) for ts, vid, v in suivies]
    entrees.sort(key=lambda x: (x[0], x[1]))
    trou_ms = MACHINE_TROU_S * 1000

    ouverts = 0
    arrets_fermes = []
    with historique_db() as h:
        r = h.execute("SELECT curseur_ms, etat FROM detection WHERE source_id = ?",
                      (source_id,)).fetchone()
        curseur = r["curseur_ms"] if r else None
        etat = json.loads(r["etat"]) if r else {}
        if etat.get("vitesse_id") != vitesse_id:
            # Variable vitesse changée dans Paramètres : on repart sans a priori.
            etat.update({"vitesse_id": vitesse_id, "en_arret": None, "arret_id": None})
        actives = etat.setdefault("alarmes", {})      # {id: [actif, ev_id]}

        for ts, vid, v, marqueur in entrees:
            if curseur is not None and ts < curseur:
                continue
            curseur = ts if curseur is None else max(curseur, ts)
            if vid == -1:
                dernier = etat.get("dernier_vu")
                if etat.get("marqueurs") and dernier is not None and ts - dernier > trou_ms:
                    if etat.get("en_arret") is True and etat.get("arret_id"):
                        debut = _fermer(h, etat["arret_id"], dernier, fin_connue=False)
                        if debut is not None:
                            arrets_fermes.append((etat["arret_id"], debut, dernier))
                    for cle, (prec, ev_id) in actives.items():
                        if prec is True and ev_id:
                            _fermer(h, ev_id, dernier, fin_connue=False)
                    actives.clear()
                    etat["en_arret"] = None
                    etat["arret_id"] = None
                    _fermer(h, _ouvrir(h, source_id, "trou", 0, dernier, True), ts)
                if marqueur:
                    etat["marqueurs"] = True
                etat["dernier_vu"] = ts if dernier is None else max(dernier, ts)
                continue
            if vid == vitesse_id:
                if _num(v) is None:
                    continue
                arret = not _en_marche(v, seuil)
                avant = etat.get("en_arret")
                if arret and avant is not True:
                    etat["arret_id"] = _ouvrir(h, source_id, "arret", vid, ts, avant is False)
                    ouverts += 1
                elif not arret and avant is True and etat.get("arret_id"):
                    debut = _fermer(h, etat["arret_id"], ts)
                    if debut is not None:
                        arrets_fermes.append((etat["arret_id"], debut, ts))
                    etat["arret_id"] = None
                etat["en_arret"] = arret
            else:
                cle = str(vid)
                actif = _vrai(v)
                prec, ev_id = actives.get(cle, [None, None])
                if actif and prec is not True:
                    ev_id = _ouvrir(h, source_id, alarmes[vid], vid, ts, prec is False)
                    ouverts += 1
                elif not actif and prec is True and ev_id:
                    _fermer(h, ev_id, ts)
                    ev_id = None
                actives[cle] = [actif, ev_id]

        h.execute(
            "INSERT INTO detection (source_id, curseur_ms, etat) VALUES (?, ?, ?) "
            "ON CONFLICT(source_id) DO UPDATE SET curseur_ms = excluded.curseur_ms, "
            "etat = excluded.etat",
            (source_id, curseur, json.dumps(etat, separators=(",", ":"))))
        h.commit()

        # Mémoire avant arrêt, seulement pour les vrais arrêts : un micro-arrêt
        # n'a pas de ligne à lui, il n'a pas besoin de sa minute d'avant.
        for ev_id, debut, fin in arrets_fermes:
            if (fin - debut) / 1000 >= duree_min_s:
                memoire = memoire_avant(conn_prod, source_id, debut)
                if memoire:
                    h.execute("UPDATE evenements SET avant = ? WHERE id = ? AND avant IS NULL",
                              (json.dumps(memoire, separators=(",", ":")), ev_id))
        h.commit()
    return {"ouverts": ouverts, "fermes": len(arrets_fermes)}


def memoire_avant(conn_prod, source_id, debut_ms, fenetre_s=None):
    """Valeurs des tuiles (et de la vitesse) sur la fenêtre qui précède
    `debut_ms`, lues dans la base brute. Points en secondes relatives (≤ 0).
    Renvoie [{"id": variable_id, "p": [[t, v], ...]}], ou [] si rien."""
    fenetre_s = fenetre_s or MACHINE_AVANT_ARRET_S
    ids = [r["id"] for r in conn_prod.execute(
        "SELECT id FROM machine_variables WHERE source_id = ? AND enregistrer = 1 "
        "AND (afficher = 1 OR role = 'vitesse') ORDER BY afficher DESC, ordre, id",
        (source_id,))]
    depart = debut_ms - fenetre_s * 1000
    sortie = []
    with bruts_db() as b:
        for vid in ids:
            points = []
            prec = b.execute(
                "SELECT ts_ms, valeur FROM signaux WHERE variable_id = ? AND ts_ms <= ? "
                "ORDER BY ts_ms DESC LIMIT 1", (vid, depart)).fetchone()
            if prec is not None and _num(prec["valeur"]) is not None:
                points.append([-float(fenetre_s), _num(prec["valeur"])])
            for r in b.execute(
                    "SELECT ts_ms, valeur FROM signaux WHERE variable_id = ? AND ts_ms > ? "
                    "AND ts_ms <= ? ORDER BY ts_ms", (vid, depart, debut_ms)):
                f = _num(r["valeur"])
                if f is not None:
                    points.append([round((r["ts_ms"] - debut_ms) / 1000, 1), round(f, 3)])
            if points:
                sortie.append({"id": vid, "p": points})
    return sortie


def _tz():
    return ZoneInfo(FUSEAU_HORAIRE)


def _ms_local(ms):
    """Horodatage ms UTC → datetime naïve à l'heure de Paris (comme la saisie)."""
    return datetime.fromtimestamp(ms / 1000, _tz()).replace(tzinfo=None)


def _saisies_machine(conn_prod, machine_nom, debut, fin):
    """Saisies non annulées d'une machine entre deux datetimes naïves (Paris).

    Seuls les codes du référentiel des opérations comptent : une ligne au code
    inconnu (« EP - Entree Z1 » recopiée par un relais le 21/12/2026) ne dit
    rien de la machine et ne doit jamais devenir la cause d'un arrêt."""
    from app.services.operations_config import load_operations_dict
    try:
        connus = set(load_operations_dict(conn_prod).keys()) or None
    except Exception:
        connus = None
    lignes = []
    for r in conn_prod.execute(
            "SELECT id, date_operation, operation, operation_code, operation_category, operateur, "
            "no_dossier, client, designation, fin_dossier FROM production_data "
            "WHERE machine = ? AND COALESCE(est_annule, 0) = 0 "
            "AND date_operation >= ? AND date_operation <= ? ORDER BY date_operation, id",
            (machine_nom, debut.strftime("%Y-%m-%dT%H:%M:%S"), fin.strftime("%Y-%m-%dT%H:%M:%S"))):
        if connus is not None and (r["operation_code"] or "").strip() not in connus:
            continue
        try:
            quand = datetime.strptime(str(r["date_operation"])[:19], "%Y-%m-%dT%H:%M:%S")
        except ValueError:
            continue
        lignes.append({"id": r["id"], "quand": quand, "operation": r["operation"] or "",
                       "code": r["operation_code"] or "",
                       "categorie": (r["operation_category"] or "").strip().lower(),
                       "operateur": r["operateur"] or "",
                       "no_dossier": r["no_dossier"] or "",
                       "client": r["client"], "designation": r["designation"],
                       "fin_dossier": bool(r["fin_dossier"])})
    return lignes


def rapprocher(saisies, debut, fin, marge_min=None, ecart_max_min=480):
    """La saisie qui explique un arrêt [debut, fin] (datetimes naïves Paris).

    Candidates : l'opération en vigueur au début de l'arrêt (si elle date de
    moins de `ecart_max_min`), puis celles saisies pendant l'arrêt ou dans la
    marge qui suit. La première dont la catégorie n'est pas « marche »
    (MACHINE_CATEGORIES_MARCHE) justifie l'arrêt. Renvoie (justifiante ou
    None, en vigueur ou None)."""
    marge = timedelta(minutes=MACHINE_RAPPROCHEMENT_MARGE_MIN if marge_min is None else marge_min)
    en_vigueur = None
    candidates = []
    for s in saisies:
        if s["quand"] <= debut:
            en_vigueur = s
        elif s["quand"] <= fin + marge:
            candidates.append(s)
    if en_vigueur and debut - en_vigueur["quand"] > timedelta(minutes=ecart_max_min):
        en_vigueur = None
    for s in ([en_vigueur] if en_vigueur else []) + candidates:
        if s["categorie"] and s["categorie"] not in MACHINE_CATEGORIES_MARCHE:
            return s, en_vigueur
    return None, en_vigueur


def _saisie_json(s):
    if not s:
        return None
    return {"operation": s["operation"], "code": s["code"], "categorie": s["categorie"],
            "operateur": s["operateur"], "no_dossier": s.get("no_dossier") or "",
            "heure": s["quand"].strftime("%H:%M")}


def arrets_du_jour(conn_prod, source_id, jour, maintenant_ms=None):
    """Arrêts détectés un jour donné (heure de Paris), rapprochés de la saisie.

    Arrêts d'au moins `arret_duree_min_s` (ou encore en cours) : une ligne
    chacun, avec alarmes levées pendant l'arrêt ou la minute d'avant, saisie
    qui l'explique et mémoire avant arrêt. Plus courts : micro-arrêts, en bloc.
    Lecture seule."""
    src = conn_prod.execute(
        "SELECT s.id, s.libelle, s.arret_vitesse_max, s.arret_duree_min_s, m.nom AS machine "
        "FROM machine_sources s JOIN machines m ON m.id = s.machine_id WHERE s.id = ?",
        (source_id,)).fetchone()
    if not src:
        raise LookupError(f"Source {source_id} inconnue.")
    try:
        j0 = datetime.strptime(jour, "%Y-%m-%d")
    except (TypeError, ValueError):
        raise ValueError("Jour invalide — format AAAA-MM-JJ.")
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    tz = _tz()
    debut_ms = int(j0.replace(tzinfo=tz).timestamp() * 1000)
    fin_ms = int((j0 + timedelta(days=1)).replace(tzinfo=tz).timestamp() * 1000)
    duree_min_s = int(src["arret_duree_min_s"])
    avant_ms = MACHINE_AVANT_ARRET_S * 1000

    libelles = {r["id"]: dict(r) for r in conn_prod.execute(
        "SELECT id, nom, libelle, unite, decimales, role FROM machine_variables WHERE source_id = ?",
        (source_id,))}

    with historique_db() as h:
        evs = [dict(r) for r in h.execute(
            "SELECT id, type, variable_id, debut_ms, fin_ms, debut_connu, fin_connue, avant "
            "FROM evenements "
            "WHERE source_id = ? AND debut_ms < ? AND (fin_ms IS NULL OR fin_ms > ?) "
            "ORDER BY debut_ms",
            (source_id, fin_ms, debut_ms - avant_ms))]
        r = h.execute("SELECT etat FROM detection WHERE source_id = ?", (source_id,)).fetchone()
    etat = json.loads(r["etat"]) if r else {}
    # Collecteur muet en ce moment : ce qui est « en cours » ne l'est que
    # jusqu'à sa dernière lecture, la suite est un trou ouvert.
    muet_depuis = None
    if etat.get("marqueurs") and etat.get("dernier_vu") is not None \
            and maintenant_ms - etat["dernier_vu"] > MACHINE_TROU_S * 1000:
        muet_depuis = etat["dernier_vu"]
    arrets = [e for e in evs if e["type"] == "arret" and e["debut_ms"] < fin_ms
              and (e["fin_ms"] is None or e["fin_ms"] > debut_ms)]
    alarmes = [e for e in evs if e["type"] in _TYPES_ALARME]
    trous = [e for e in evs if e["type"] == "trou" and e["debut_ms"] < fin_ms
             and e["fin_ms"] is not None and e["fin_ms"] > debut_ms]
    if muet_depuis is not None and muet_depuis < fin_ms:
        trous.append({"debut_ms": muet_depuis, "fin_ms": None})

    saisies = _saisies_machine(conn_prod, src["machine"],
                               _ms_local(debut_ms) - timedelta(hours=9),
                               _ms_local(fin_ms) + timedelta(hours=1))

    lignes = []
    micro_nb = micro_s = 0
    total_s = 0
    non_saisis = 0
    variables_vues = set()
    for a in arrets:
        en_cours = a["fin_ms"] is None
        fin = a["fin_ms"] if not en_cours else maintenant_ms
        fin_connue = bool(a["fin_connue"])
        if en_cours and muet_depuis is not None:
            fin = max(a["debut_ms"], muet_depuis)
            fin_connue = False
        duree_s = max(0, int(round((fin - a["debut_ms"]) / 1000)))
        # Les totaux du jour ne comptent que la part de l'arrêt dans ce jour
        # (un arrêt de la nuit commence la veille).
        dans_jour = max(0, int(round((min(fin, fin_ms) - max(a["debut_ms"], debut_ms)) / 1000)))
        if not en_cours and duree_s < duree_min_s:
            micro_nb += 1
            micro_s += dans_jour
            continue
        total_s += dans_jour
        causes = []
        for al in alarmes:
            # Active à un moment de [minute d'avant, fin de l'arrêt].
            if al["debut_ms"] <= fin and (al["fin_ms"] is None
                                          or al["fin_ms"] >= a["debut_ms"] - avant_ms):
                v = libelles.get(al["variable_id"], {})
                lib = v.get("libelle") or libelle_par_defaut(v.get("nom") or "")
                if lib and lib not in [c["libelle"] for c in causes]:
                    causes.append({"libelle": lib, "role": al["type"],
                                   "heure": _ms_local(al["debut_ms"]).strftime("%H:%M:%S"),
                                   "debut_ms": al["debut_ms"],
                                   # Levée bien avant l'arrêt : présente, pas déclencheuse.
                                   "deja_active": al["debut_ms"] < a["debut_ms"] - avant_ms})
        # D'abord ce qui s'est levé juste avant ou pendant l'arrêt, dans l'ordre
        # d'apparition, alarmes avant avertissements ; puis ce qui était déjà là.
        causes.sort(key=lambda c: (c["deja_active"], c["role"] != "alarme", c["debut_ms"]))
        for c in causes:
            del c["debut_ms"]
        justif, vigueur = rapprocher(saisies, _ms_local(a["debut_ms"]), _ms_local(fin))
        if not justif:
            non_saisis += 1
        avant = json.loads(a["avant"]) if a["avant"] else None
        for serie in avant or []:
            variables_vues.add(serie["id"])
        lignes.append({
            "id": a["id"],
            "debut": _ms_local(a["debut_ms"]).strftime("%H:%M:%S"),
            "fin": None if en_cours else _ms_local(a["fin_ms"]).strftime("%H:%M:%S"),
            "debut_ms": a["debut_ms"], "fin_ms": a["fin_ms"],
            "duree_s": duree_s, "en_cours": en_cours,
            "debut_connu": bool(a["debut_connu"]),
            "fin_connue": fin_connue,
            "fin_vue": None if fin_connue else _ms_local(fin).strftime("%H:%M:%S"),
            "veille": a["debut_ms"] < debut_ms,
            "causes": causes,
            "saisie": _saisie_json(justif),
            "en_vigueur": None if justif else _saisie_json(vigueur),
            "avant": avant,
        })

    lignes_trous = []
    for t in sorted(trous, key=lambda t: t["debut_ms"]):
        f = t["fin_ms"] if t["fin_ms"] is not None else maintenant_ms
        lignes_trous.append({
            "debut": _ms_local(t["debut_ms"]).strftime("%H:%M:%S"),
            "fin": None if t["fin_ms"] is None else _ms_local(t["fin_ms"]).strftime("%H:%M:%S"),
            "debut_ms": t["debut_ms"], "fin_ms": t["fin_ms"],
            "duree_s": max(0, int(round((f - t["debut_ms"]) / 1000))),
            "en_cours": t["fin_ms"] is None,
            "veille": t["debut_ms"] < debut_ms,
        })

    variables = {}
    for vid in variables_vues:
        v = libelles.get(vid)
        if v:
            variables[str(vid)] = {"libelle": v["libelle"] or libelle_par_defaut(v["nom"]),
                                   "unite": v["unite"] or "", "decimales": v["decimales"],
                                   "role": v["role"]}
    return {
        "source_id": source_id, "machine": src["machine"], "jour": jour,
        "seuil_s": duree_min_s, "seuil_vitesse": src["arret_vitesse_max"],
        "avant_s": MACHINE_AVANT_ARRET_S,
        "arrets": lignes,
        "trous": lignes_trous,
        "total": {"nb": len(lignes), "duree_s": total_s, "non_saisis": non_saisis},
        "micro": {"nb": micro_nb, "duree_s": micro_s},
        "variables": variables,
    }
