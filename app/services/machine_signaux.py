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
                    maintenant_ms=None):
    """Range un lot de changements de valeur.

    `valeurs` : liste de dicts {"n": nom, "t": horodatage ms UTC, "v": valeur}.
    `conn_prod` : connexion à production.db, lue pour le référentiel, écrite
    seulement pour déclarer une variable inconnue.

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
                                        dernier_ts_ms, nb_recus, nb_enregistres)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source_id) DO UPDATE SET
                   collecteur = excluded.collecteur, version = excluded.version,
                   dernier_envoi = excluded.dernier_envoi,
                   dernier_ts_ms = MAX(COALESCE(collecteurs.dernier_ts_ms, 0),
                                       COALESCE(excluded.dernier_ts_ms, 0)),
                   nb_recus = collecteurs.nb_recus + excluded.nb_recus,
                   nb_enregistres = collecteurs.nb_enregistres + excluded.nb_enregistres""",
            (source_id, (collecteur or "")[:100], (version or "")[:40], recu_le,
             dernier_ts, len(valeurs), enregistres),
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
