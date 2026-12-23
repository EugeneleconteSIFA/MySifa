#!/usr/bin/env python3
"""
Collecteur « station d'épaisseur de colle » (Cohésio 2) → MySifa.

Interroge l'API de lecture du Node-RED de la station (fournie par le
prestataire) et relaie les mesures vers le bridge MySifa
(`POST /api/bridge/machine/signaux`), exactement par le même chemin que le
collecteur OPC UA. Tourne sur un poste du réseau SIFA (DELL-INTEGR,
192.168.100.188) : le VPS ne voit pas la station locale, c'est le poste qui
pousse. Lecture seule de bout en bout — aucun ordre n'est jamais envoyé à la
machine.

API de la station (lecture seule), auth `Authorization: Bearer <jeton>` :
    GET /api/v1/snapshot
        {thickness, unit, currentMa, target, processEnabled, state,
         measuredAt (ms Unix), ageMs, valid}
    GET /api/v1/process-events?after_id=N
        {events:[{id, ts (ms Unix), event:"START"|"STOP", ...}],
         nextAfterId, hasMore}

Deux cadences, à cause du seuil « muet » de MySifa (MACHINE_DIRECT_MUET_S = 60 s) :
- on LIT la station toutes les 60 s (cadence voulue par le prestataire) ;
- on CONTACTE le bridge toutes les 30 s (heartbeat à vide entre deux lectures),
  sinon la source clignoterait « collecteur muet ».
Les valeurs ne sont envoyées que lorsqu'elles changent ; le bridge dédoublonne
de toute façon par (variable, ts).

Au premier lancement, le curseur d'événements est amené au dernier événement
sans rien réinjecter (l'historique remonte à des mois). Mettre
MYSIFA_COLLE_HISTORIQUE=1 pour au contraire tout rapatrier depuis 0.

Configuration (fichier .env passé par --env, ou variables d'environnement) :
    MYSIFA_COLLE_STATION   base de l'API station (ex : http://192.168.100.189:1880)
    MYSIFA_COLLE_JETON     jeton Bearer de la station (fourni par le prestataire)
    MYSIFA_COLLE_URL       base du bridge MySifa (défaut : MYSIFA_MACHINE_URL)
    MYSIFA_COLLE_CLE       clé X-Api-Key, portée machine:write (défaut : MYSIFA_MACHINE_CLE)
    MYSIFA_COLLE_SOURCE    id de la source (Paramètres › machine_sources ;
                           2 sur v1, à reconfirmer sur prod après promotion)
    MYSIFA_COLLE_INTERVALLE  secondes entre deux lectures station (défaut : 60)
    MYSIFA_COLLE_HEARTBEAT   secondes entre deux contacts bridge (défaut : 30, < 60)
    MYSIFA_COLLE_HISTORIQUE  1 = rapatrier tout l'historique d'événements depuis 0
    MYSIFA_COLLE_ETAT      fichier d'état local (curseur + dernières valeurs) ;
                           défaut : data/collecteur_colle_etat.json à côté du .env

Usage :
    python collecteur_epaisseur_colle.py --env C:\\MySifa\\.env
    python collecteur_epaisseur_colle.py --env .env --essai   # lit, affiche, n'envoie rien
"""
import argparse
import json
import logging
import os
import signal
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request

VERSION = "colle-1.0"

# ── Correspondance snapshot station → variables MySifa ───────────────────
# (nom_variable_MySifa, clé_dans_le_JSON_station). Ajuster ici si le JSON de la
# station évolue, sans toucher au reste.
CHAMPS_SNAPSHOT = [
    ("epaisseur_mm", "thickness"),
    ("courant_ma", "currentMa"),
    ("cible", "target"),
    ("etat", "state"),
    ("process_actif", "processEnabled"),
]
CLE_HORODATAGE = "measuredAt"   # ms Unix, dans le snapshot
CLE_VALIDE = "valid"            # bool : la mesure est-elle exploitable

# process-events : noms de champs tolérants (confirmés le 23/12/2026 : events / ts / event)
EVENT_LISTE = ("events", "items", "data", "results")
EVENT_TS = ("ts", "timestamp", "time", "at")
EVENT_TYPE = ("event", "type", "name", "kind")
EVENT_NEXT = ("nextAfterId", "next_after_id", "nextId", "cursor")
EVENT_ENCORE = ("hasMore", "has_more", "more")

VARIABLE_EVENEMENT = "process"   # START / STOP, horodatés

log = logging.getLogger("collecteur_colle")


# ── Configuration ────────────────────────────────────────────────────────
def lire_env(chemin):
    """Charge un .env simple (clé=valeur), puis complète par l'environnement."""
    vals = {}
    if chemin and os.path.exists(chemin):
        with open(chemin, encoding="utf-8") as f:
            for ligne in f:
                ligne = ligne.strip()
                if not ligne or ligne.startswith("#") or "=" not in ligne:
                    continue
                k, v = ligne.split("=", 1)
                vals[k.strip()] = v.strip().strip('"').strip("'")
    for k in (
        "MYSIFA_COLLE_STATION", "MYSIFA_COLLE_JETON", "MYSIFA_COLLE_URL",
        "MYSIFA_COLLE_CLE", "MYSIFA_COLLE_SOURCE", "MYSIFA_COLLE_INTERVALLE",
        "MYSIFA_COLLE_HEARTBEAT", "MYSIFA_COLLE_HISTORIQUE", "MYSIFA_COLLE_ETAT",
        "MYSIFA_MACHINE_URL", "MYSIFA_MACHINE_CLE",
    ):
        if os.environ.get(k):
            vals[k] = os.environ[k]
    return vals


def nom_poste():
    return (os.environ.get("COMPUTERNAME") or socket.gethostname() or "poste")[:100]


def maintenant_ms():
    return int(time.time() * 1000)


# ── Clients HTTP (stdlib uniquement) ─────────────────────────────────────
class ClientHTTP:
    def __init__(self):
        self.tls = ssl.create_default_context()

    def json(self, methode, url, entetes, corps=None, delai=15):
        donnees = json.dumps(corps).encode() if corps is not None else None
        req = urllib.request.Request(url, data=donnees, method=methode, headers=entetes)
        ctx = self.tls if url.lower().startswith("https") else None
        try:
            with urllib.request.urlopen(req, timeout=delai, context=ctx) as r:
                brut = r.read().decode("utf-8", "replace")
                return r.status, (json.loads(brut) if brut.strip() else None)
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            return e.code, detail
        except Exception as e:  # réseau, TLS, JSON illisible…
            return 0, str(e)


class Station:
    """API de lecture de la station (Node-RED), auth Bearer."""

    def __init__(self, base, jeton, http):
        self.base = base.rstrip("/")
        self.entetes = {"Authorization": f"Bearer {jeton}", "Accept": "application/json"}
        self.http = http

    def snapshot(self):
        return self.http.json("GET", f"{self.base}/api/v1/snapshot", self.entetes)

    def evenements(self, after_id):
        return self.http.json(
            "GET", f"{self.base}/api/v1/process-events?after_id={int(after_id)}",
            self.entetes,
        )


class Bridge:
    """Bridge MySifa, auth X-Api-Key, portée machine:write."""

    def __init__(self, base, cle, http):
        self.base = base.rstrip("/")
        self.entetes = {
            "X-Api-Key": cle, "Content-Type": "application/json",
            "Accept": "application/json",
        }
        self.http = http

    def envoyer(self, source, valeurs, automate_ok=None):
        return self.http.json("POST", f"{self.base}/api/bridge/machine/signaux", self.entetes, {
            "source_id": int(source), "collecteur": nom_poste(),
            "version": VERSION, "valeurs": valeurs, "automate_ok": automate_ok,
        })


# ── État local (curseur événements + dernières valeurs envoyées) ─────────
def charger_etat(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            e = json.load(f)
            return {
                "curseur": int(e.get("curseur") or 0),
                "valeurs": dict(e.get("valeurs") or {}),
                "amorce": bool(e.get("amorce")),
            }
    except Exception:
        return {"curseur": 0, "valeurs": {}, "amorce": False}


def sauver_etat(chemin, etat):
    try:
        os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
        tmp = chemin + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(etat, f)
        os.replace(tmp, chemin)
    except Exception:
        log.exception("Écriture de l'état impossible (%s)", chemin)


# ── Extraction ───────────────────────────────────────────────────────────
def _premier(d, cles, defaut=None):
    for c in cles:
        if isinstance(d, dict) and c in d and d[c] is not None:
            return d[c]
    return defaut


def valeurs_snapshot(snap, dernieres):
    """Variables changées depuis le dernier envoi. Retourne (valeurs, nouvelles)."""
    try:
        ts = int(_premier(snap, (CLE_HORODATAGE,), maintenant_ms()))
    except (TypeError, ValueError):
        ts = maintenant_ms()
    valeurs, nouvelles = [], {}
    for nom, cle in CHAMPS_SNAPSHOT:
        if cle not in snap:
            continue
        v = snap[cle]
        nouvelles[nom] = v
        if str(dernieres.get(nom)) != str(v):   # changement seul
            valeurs.append({"n": nom, "t": ts, "v": v})
    return valeurs, nouvelles


def valeurs_evenements(rep):
    """Liste {n,t,v} des START/STOP d'une page, + (nextAfterId, hasMore)."""
    liste = _premier(rep, EVENT_LISTE, []) or []
    valeurs = []
    for e in liste:
        ts = _premier(e, EVENT_TS)
        typ = _premier(e, EVENT_TYPE)
        if ts is None or typ is None:
            continue
        try:
            ts = int(ts)
        except (TypeError, ValueError):
            continue
        valeurs.append({"n": VARIABLE_EVENEMENT, "t": ts, "v": str(typ).upper()})
    return valeurs, _premier(rep, EVENT_NEXT), bool(_premier(rep, EVENT_ENCORE, False))


# ── Lectures ─────────────────────────────────────────────────────────────
def lire_station(station, bridge, source, etat, essai=False):
    """Un passage complet : snapshot (valeurs changées) + nouveaux événements.
    Retourne automate_ok, réutilisé pour le heartbeat entre deux lectures."""
    automate_ok = None
    code, snap = station.snapshot()
    if code == 200 and isinstance(snap, dict):
        automate_ok = bool(_premier(snap, (CLE_VALIDE,), True))
        valeurs, nouvelles = valeurs_snapshot(snap, etat["valeurs"])
        if essai:
            log.info("[essai] snapshot ok, automate_ok=%s, %d valeur(s) : %s",
                     automate_ok, len(valeurs), valeurs or "(aucun changement)")
        else:
            c, rep = bridge.envoyer(source, valeurs, automate_ok=automate_ok)
            if c == 200:
                etat["valeurs"] = nouvelles        # ne retenir que sur envoi réussi
            else:
                log.warning("Envoi snapshot refusé (%s) : %s", c, rep)
    else:
        automate_ok = False
        log.warning("Station injoignable (%s) : %s", code, snap)
        if not essai:
            bridge.envoyer(source, [], automate_ok=False)

    for _ in range(50):   # garde-fou : au plus 50 pages par passage
        code, rep = station.evenements(etat["curseur"])
        if code != 200 or not isinstance(rep, dict):
            if code != 200:
                log.warning("Lecture process-events refusée (%s) : %s", code, rep)
            break
        valeurs, nxt, encore = valeurs_evenements(rep)
        if essai:
            log.info("[essai] %d événement(s) depuis id %s, nextAfterId=%s, hasMore=%s",
                     len(valeurs), etat["curseur"], nxt, encore)
            break
        if valeurs:
            c, r = bridge.envoyer(source, valeurs, automate_ok=True)
            if c != 200:
                log.warning("Envoi événements refusé (%s) : %s — curseur conservé", c, r)
                break   # réessai au prochain passage, rien n'est perdu
        if nxt is not None:
            try:
                etat["curseur"] = int(nxt)
            except (TypeError, ValueError):
                break
        if not encore:
            break
    return automate_ok


def amorcer_curseur(station, etat):
    """Premier lancement : avance le curseur jusqu'au dernier événement SANS
    rien envoyer, pour ne pas réinjecter des mois d'historique."""
    total = 0
    for _ in range(500):
        code, rep = station.evenements(etat["curseur"])
        if code != 200 or not isinstance(rep, dict):
            log.warning("Amorçage interrompu (%s) : %s", code, rep)
            break
        valeurs, nxt, encore = valeurs_evenements(rep)
        total += len(valeurs)
        if nxt is not None:
            try:
                etat["curseur"] = int(nxt)
            except (TypeError, ValueError):
                break
        if not encore:
            break
    log.info("Amorçage : %d événement(s) d'historique ignorés, curseur au dernier (%s).",
             total, etat["curseur"])


# ── Boucle principale ────────────────────────────────────────────────────
class Arret:
    def __init__(self):
        self.stop = False
        for s in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(s, self._on)
            except (ValueError, OSError):
                pass

    def _on(self, *_):
        self.stop = True

    def attendre(self, secondes):
        fin = time.time() + secondes
        while not self.stop and time.time() < fin:
            time.sleep(min(0.5, max(0.0, fin - time.time())))


def boucler(vals, essai=False):
    base_station = vals.get("MYSIFA_COLLE_STATION")
    jeton = vals.get("MYSIFA_COLLE_JETON")
    base_bridge = vals.get("MYSIFA_COLLE_URL") or vals.get("MYSIFA_MACHINE_URL")
    cle = vals.get("MYSIFA_COLLE_CLE") or vals.get("MYSIFA_MACHINE_CLE")
    historique = str(vals.get("MYSIFA_COLLE_HISTORIQUE", "")).lower() in ("1", "true", "oui")
    try:
        intervalle = max(5, int(vals.get("MYSIFA_COLLE_INTERVALLE") or 60))
    except ValueError:
        intervalle = 60
    try:
        heartbeat = max(5, int(vals.get("MYSIFA_COLLE_HEARTBEAT") or 30))
    except ValueError:
        heartbeat = 30
    heartbeat = min(heartbeat, intervalle)

    # En essai, seuls la station et le jeton sont indispensables.
    requis = [("MYSIFA_COLLE_STATION", base_station), ("MYSIFA_COLLE_JETON", jeton)]
    if not essai:
        requis += [
            ("MYSIFA_COLLE_URL/MYSIFA_MACHINE_URL", base_bridge),
            ("MYSIFA_COLLE_CLE/MYSIFA_MACHINE_CLE", cle),
            ("MYSIFA_COLLE_SOURCE", vals.get("MYSIFA_COLLE_SOURCE")),
        ]
    manque = [n for n, v in requis if not v]
    if manque:
        log.error("Configuration incomplète : %s", ", ".join(manque))
        return 2
    source = int(vals["MYSIFA_COLLE_SOURCE"]) if vals.get("MYSIFA_COLLE_SOURCE") else 0

    chemin_etat = vals.get("MYSIFA_COLLE_ETAT") or os.path.join("data", "collecteur_colle_etat.json")
    etat = charger_etat(chemin_etat)
    http = ClientHTTP()
    station = Station(base_station, jeton or "", http)

    log.info("Collecteur colle %s — poste %s, source %s, station %s, lecture %ss / heartbeat %ss%s",
             VERSION, nom_poste(), source, base_station, intervalle, heartbeat,
             " [ESSAI : rien n'est envoyé]" if essai else "")

    if essai:
        lire_station(station, None, source, etat, essai=True)
        return 0

    bridge = Bridge(base_bridge, cle, http)
    if not etat.get("amorce"):
        if not historique:
            amorcer_curseur(station, etat)
        etat["amorce"] = True
        sauver_etat(chemin_etat, etat)

    arret = Arret()
    dernier_ok = None
    prochaine_lecture = 0.0
    while not arret.stop:
        try:
            if time.time() >= prochaine_lecture:
                dernier_ok = lire_station(station, bridge, source, etat)
                prochaine_lecture = time.time() + intervalle
            else:
                bridge.envoyer(source, [], automate_ok=dernier_ok)   # heartbeat
            sauver_etat(chemin_etat, etat)
        except Exception:
            log.exception("Cycle en erreur — on continue")
        arret.attendre(heartbeat)
    log.info("Arrêt demandé — sortie propre.")
    return 0


def main():
    p = argparse.ArgumentParser(description="Collecteur station d'épaisseur de colle → MySifa")
    p.add_argument("--env", help="Fichier .env contenant les variables MYSIFA_COLLE_*")
    p.add_argument("--essai", action="store_true",
                   help="Lit la station et affiche, sans rien envoyer à MySifa (jeton requis).")
    p.add_argument("--journal", help="Fichier journal (rotatif). Sinon sortie standard.")
    args = p.parse_args()
    handlers = [logging.StreamHandler()]
    if args.journal:
        from logging.handlers import RotatingFileHandler
        os.makedirs(os.path.dirname(os.path.abspath(args.journal)) or ".", exist_ok=True)
        handlers.append(RotatingFileHandler(
            args.journal, maxBytes=2_000_000, backupCount=5, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)
    return boucler(lire_env(args.env), essai=args.essai)


if __name__ == "__main__":
    sys.exit(main())
