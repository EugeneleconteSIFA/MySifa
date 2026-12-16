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

import math
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime

from config import (
    MACHINE_BRUTS_RETENTION_JOURS,
    MACHINE_DIRECT_MUET_S,
    MACHINE_SIGNAUX_BRUTS_DB,
    MACHINE_SIGNAUX_DB,
)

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
    return {**s, "variables": variables, "lot_max": LOT_MAX}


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
        "SELECT s.id, s.libelle, s.machine_id, s.actif, m.nom AS machine_nom "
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
            statut = "production" if _vrai(v_val) and float(v_val) > 0 else "arret"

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

CHAMPS_SOURCE = {"libelle", "adresse", "espace", "intervalle_ms", "actif"}
CHAMPS_VARIABLE = {"libelle", "unite", "role", "bande_morte", "enregistrer",
                   "afficher", "ordre", "decimales", "cible_variable_id"}


def sources(conn_prod, machine_id=None):
    sql = (
        "SELECT s.id, s.machine_id, m.nom AS machine, s.libelle, s.protocole, s.adresse, "
        "s.espace, s.intervalle_ms, s.actif, "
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
