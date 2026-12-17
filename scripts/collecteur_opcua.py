#!/usr/bin/env python3
"""
Collecteur de données machine OPC UA → MySifa.

Tourne sur un poste du RÉSEAU SIFA (le VPS ne voit pas 192.168.100.x). Lit un
serveur OPC UA en LECTURE SEULE, ne garde que les changements de valeur, les
met en tampon local, et les pousse à MySifa (`/api/bridge/machine/signaux`).
Étude : docs/donnees-machine-opcua.md.

Configuration (fichier .env passé par --env, ou variables d'environnement) :
    MYSIFA_MACHINE_URL     https://v1.mysifa.com   (une seule instance)
    MYSIFA_MACHINE_CLE     clé API portée machine:write (Paramètres › Clés API)
    MYSIFA_MACHINE_SOURCE  id de la source (Paramètres, table machine_sources)
    MYSIFA_MACHINE_TAMPON  chemin du tampon local (défaut : dossier data/ à côté du .env)

Copie facultative vers une seconde instance (v1 pendant le développement, quand
la première est la prod) — l'automate n'est lu qu'une fois :
    MYSIFA_MACHINE_COPIE_URL     https://v1.mysifa.com
    MYSIFA_MACHINE_COPIE_CLE     clé API machine:write créée sur CETTE instance
    MYSIFA_MACHINE_COPIE_SOURCE  id de la source sur cette instance
La copie a son propre tampon (…_copie.db) et sa propre boucle d'envoi : une
instance coupée, refusée ou en retard ne retient jamais l'autre. Les réglages
(rythme, bandes mortes) viennent de la première instance seulement.

Tout le reste (adresse de l'automate, rythme, bandes mortes) vient de MySifa
(`GET /api/bridge/machine/config/{source}`), relu toutes les 5 minutes : un
réglage fait dans Paramètres s'applique sans toucher au poste.

Garanties :
1. LECTURE SEULE. Aucune écriture vers l'automate n'existe dans ce code, et
   les méthodes d'écriture du client OPC UA sont neutralisées au chargement :
   une écriture future, même accidentelle, lève une erreur au lieu de partir.
   80 variables de l'enrouleur sont des boutons du pupitre (couteau, freins…).
2. RIEN N'EST PERDU sur une coupure du VPS, d'internet ou une promotion : les
   valeurs attendent dans le tampon local (SQLite) et repartent ensuite. Le
   serveur ignore ce qu'il a déjà, un renvoi ne crée ni doublon ni réécriture.
3. LÉGER pour l'automate : une seule requête de lecture groupée par cycle.

Usage :
    python collecteur_opcua.py --env C:\\MySifa\\.env
    python collecteur_opcua.py --env .env --essai 30     # lit 30 s, n'envoie rien
"""
import argparse
import asyncio
import json
import logging
import logging.handlers
import math
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request

VERSION = "1.3"
LOT_DEFAUT = 2000
ENVOI_S = 2.0
RELIRE_CONFIG_S = 300
TAMPON_MAX = 5_000_000          # ~ plusieurs jours de coupure ; au-delà, les plus anciennes partent
ATTENTE_MAX_S = 60
# Sans changement de valeur (machine à l'arrêt), rien ne partirait : un envoi
# vide toutes les BATTEMENT_S dit à MySifa que le collecteur vit, et si
# l'automate répond. Sans lui, « à l'arrêt » et « collecteur coupé » se
# confondraient.
BATTEMENT_S = 20
# Marqueur « je lis l'automate », mis dans le tampon comme une valeur : il
# repart avec elles après une coupure du VPS. Son absence prolongée dit à
# MySifa que personne ne lisait (poste éteint, automate injoignable), et un
# arrêt n'y est plus prolongé à l'aveugle.
MARQUEUR_LECTURE = "__lecture"
VIE_S = 30

log = logging.getLogger("collecteur")


# ─── 1. Lecture seule, imposée ───────────────────────────────────────

def neutraliser_ecritures():
    """Rend toute écriture vers l'automate impossible depuis ce processus.

    Le verrou est posé sur la couche réseau du client OPC UA (`UaClient`, et
    `UaSession` en asyncua 2.x) : `Node.write_value`, `Client.write_values`,
    les appels de méthode, les ajouts et suppressions de nœuds finissent tous
    là. Les nœuds d'un serveur local (tests) ne passent pas par cette couche
    et restent inscriptibles."""
    from asyncua.client import ua_client
    couches = [getattr(ua_client, n) for n in ("UaClient", "UaSession") if hasattr(ua_client, n)]

    async def _refus(*_a, **_k):
        raise PermissionError("Collecteur en lecture seule : écriture vers l'automate refusée.")

    for nom in ("write", "write_attributes", "call", "add_nodes", "add_references",
                "delete_nodes", "delete_references", "history_update"):
        for couche in couches:
            if hasattr(couche, nom):
                setattr(couche, nom, _refus)


# ─── Configuration ───────────────────────────────────────────────────

def lire_env(chemin):
    vals = {}
    if chemin and os.path.exists(chemin):
        with open(chemin, encoding="utf-8-sig") as f:
            for ligne in f:
                ligne = ligne.strip()
                if not ligne or ligne.startswith("#") or "=" not in ligne:
                    continue
                k, v = ligne.split("=", 1)
                vals[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("MYSIFA_MACHINE_URL", "MYSIFA_MACHINE_CLE", "MYSIFA_MACHINE_SOURCE",
              "MYSIFA_MACHINE_TAMPON", "MYSIFA_MACHINE_COPIE_URL", "MYSIFA_MACHINE_COPIE_CLE",
              "MYSIFA_MACHINE_COPIE_SOURCE"):
        if os.environ.get(k):
            vals[k] = os.environ[k]
    return vals


def copie_configuree(vals):
    """(url, clé, source) de la copie, ou None. Une copie à moitié renseignée
    est signalée et ignorée : elle ne doit jamais empêcher l'envoi principal."""
    cles = ("MYSIFA_MACHINE_COPIE_URL", "MYSIFA_MACHINE_COPIE_CLE", "MYSIFA_MACHINE_COPIE_SOURCE")
    presentes = [k for k in cles if vals.get(k)]
    if not presentes:
        return None
    if len(presentes) < len(cles):
        log.warning("Copie ignorée : %s manquant(s).",
                    ", ".join(k for k in cles if not vals.get(k)))
        return None
    try:
        source = int(vals["MYSIFA_MACHINE_COPIE_SOURCE"])
    except ValueError:
        log.warning("Copie ignorée : MYSIFA_MACHINE_COPIE_SOURCE n'est pas un nombre.")
        return None
    return vals["MYSIFA_MACHINE_COPIE_URL"], vals["MYSIFA_MACHINE_COPIE_CLE"], source


def nom_poste():
    import socket
    return (os.environ.get("COMPUTERNAME") or socket.gethostname() or "poste")[:100]


def contexte_tls():
    """Certificats racine : ceux de `certifi` s'il est installé (le Python de
    python.org sur macOS n'en a aucun et refuse tout HTTPS), sinon ceux du
    système (Windows)."""
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class Api:
    def __init__(self, url, cle):
        self.url = url.rstrip("/")
        self.cle = cle
        self.tls = contexte_tls()

    def _req(self, methode, chemin, corps=None, delai=30):
        data = json.dumps(corps).encode() if corps is not None else None
        req = urllib.request.Request(
            self.url + chemin, data=data, method=methode,
            headers={"X-Api-Key": self.cle, "Content-Type": "application/json",
                     "User-Agent": f"mysifa-collecteur/{VERSION}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=delai, context=self.tls) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read() or b"null")
            except Exception:
                detail = None
            return e.code, detail

    def config(self, source):
        return self._req("GET", f"/api/bridge/machine/config/{source}")

    def envoyer(self, source, valeurs, automate_ok=None):
        return self._req("POST", "/api/bridge/machine/signaux", {
            "source_id": source, "collecteur": nom_poste(),
            "version": VERSION, "valeurs": valeurs, "automate_ok": automate_ok,
        })


# ─── 2. Tampon local ─────────────────────────────────────────────────

class Tampon:
    # Le MySifa de ce tampon comprend-il le marqueur de lecture ? Réglé
    # d'après sa configuration (`marqueur_lecture`), relu toutes les 5 min.
    marqueur = False

    def __init__(self, chemin):
        os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
        self.c = sqlite3.connect(chemin, timeout=10, check_same_thread=False)
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.execute("CREATE TABLE IF NOT EXISTS tampon ("
                       "id INTEGER PRIMARY KEY AUTOINCREMENT, n TEXT, t INTEGER, v TEXT)")
        self.c.commit()

    def ajouter(self, lignes):
        if not lignes:
            return
        self.c.executemany("INSERT INTO tampon (n, t, v) VALUES (?, ?, ?)",
                           [(n, t, json.dumps(v)) for n, t, v in lignes])
        self.c.commit()
        n = self.taille()
        if n > TAMPON_MAX:
            trop = n - TAMPON_MAX
            self.c.execute("DELETE FROM tampon WHERE id IN "
                           "(SELECT id FROM tampon ORDER BY id LIMIT ?)", (trop,))
            self.c.commit()
            log.warning("Tampon plein : %d valeur(s) les plus anciennes abandonnées.", trop)

    def prendre(self, nb):
        return self.c.execute("SELECT id, n, t, v FROM tampon ORDER BY id LIMIT ?", (nb,)).fetchall()

    def retirer_jusqua(self, id_max):
        self.c.execute("DELETE FROM tampon WHERE id <= ?", (id_max,))
        self.c.commit()

    def taille(self):
        return self.c.execute("SELECT COUNT(*) FROM tampon").fetchone()[0]


# ─── 3. Détection des changements ────────────────────────────────────

def propre(v):
    """Valeur transportable en JSON (NaN et infini deviennent null)."""
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, (bool, int, float, str)) or v is None:
        return v
    return str(v)[:200]


class Filtre:
    """Ne laisse passer que les changements, au-delà de la bande morte."""

    def __init__(self):
        self.derniers = {}
        self.bandes = {}

    def regler(self, variables):
        self.bandes = {v["nom"]: float(v.get("bande_morte") or 0) for v in variables}

    def filtrer(self, noms, valeurs, ts):
        sortie = []
        for nom, brut in zip(noms, valeurs):
            v = propre(brut)
            if nom in self.derniers:
                prec = self.derniers[nom]
                if v == prec and type(v) is type(prec):
                    continue
                bande = self.bandes.get(nom, 0.0)
                if (bande > 0 and isinstance(v, (int, float)) and not isinstance(v, bool)
                        and isinstance(prec, (int, float)) and not isinstance(prec, bool)
                        and abs(v - prec) < bande):
                    continue
            self.derniers[nom] = v
            sortie.append((nom, ts, v))
        return sortie


# ─── Boucles ─────────────────────────────────────────────────────────

async def boucle_lecture(cfg, filtre, tampon, arret, essai=None, etat=None):
    from asyncua import Client, ua
    etat = etat if etat is not None else {}
    attente = 1
    while not arret.is_set():
        try:
            client = Client(cfg["adresse"], timeout=10)
            async with client:
                dossier = client.get_node(cfg["espace"])
                noeuds, noms = [], []
                for n in await dossier.get_children():
                    if await n.read_node_class() == ua.NodeClass.Variable:
                        noeuds.append(n)
                        noms.append((await n.read_browse_name()).Name)
                log.info("Connecté à %s : %d variable(s).", cfg["adresse"], len(noeuds))
                filtre.derniers.clear()          # nouvelle session : photo complète
                etat["automate_ok"] = True
                attente = 1
                derniere_vie = 0
                while not arret.is_set():
                    debut = time.time()
                    valeurs = await client.read_values(noeuds)
                    ts = int(time.time() * 1000)
                    chang = filtre.filtrer(noms, valeurs, ts)
                    vie = []
                    if essai is None and ts - derniere_vie >= VIE_S * 1000:
                        vie = [(MARQUEUR_LECTURE, ts, 1)]
                        derniere_vie = ts
                    if essai is not None:
                        essai.extend(chang)
                    else:
                        for t in (tampon if isinstance(tampon, (list, tuple)) else [tampon]):
                            t.ajouter(chang + vie if t.marqueur else chang)
                    pas = max(0.2, cfg.get("intervalle_ms", 1000) / 1000)
                    try:
                        await asyncio.wait_for(arret.wait(), timeout=max(0, pas - (time.time() - debut)))
                    except asyncio.TimeoutError:
                        pass
        except PermissionError:
            raise
        except Exception as e:
            etat["automate_ok"] = False
            log.warning("Automate injoignable (%s : %s). Nouvel essai dans %d s.",
                        type(e).__name__, e, attente)
            try:
                await asyncio.wait_for(arret.wait(), timeout=attente)
            except asyncio.TimeoutError:
                pass
            attente = min(ATTENTE_MAX_S, attente * 2)


async def boucle_envoi(api, source, tampon, etat, arret, nom="", etat_automate=None):
    """`nom` : préfixe des messages (« copie v1.mysifa.com »). `etat_automate` :
    dict qui porte `automate_ok` quand ce n'est pas `etat` (cas de la copie)."""
    prefixe = f"[{nom}] " if nom else ""
    attente = ENVOI_S
    dernier_ok = 0.0
    while not arret.is_set():
        lot = await asyncio.to_thread(tampon.prendre, etat.get("lot_max", LOT_DEFAUT))
        if lot or time.time() - dernier_ok >= BATTEMENT_S:
            valeurs = [{"n": n, "t": t, "v": json.loads(v)} for _, n, t, v in lot]
            try:
                code, rep = await asyncio.to_thread(api.envoyer, source, valeurs,
                                                    (etat_automate or etat).get("automate_ok"))
            except Exception as e:
                code, rep = None, str(e)
            if code == 200:
                dernier_ok = time.time()
            if code == 200 and not lot:
                attente = ENVOI_S
            elif code == 200:
                await asyncio.to_thread(tampon.retirer_jusqua, lot[-1][0])
                if rep and rep.get("nb_rejets"):
                    log.warning("%s%d valeur(s) refusée(s) par MySifa : %s", prefixe,
                                rep["nb_rejets"], rep.get("rejets", [])[:3])
                etat["envoyes"] = etat.get("envoyes", 0) + len(lot)
                attente = ENVOI_S
                if len(lot) >= etat.get("lot_max", LOT_DEFAUT):
                    continue                     # retard à rattraper : pas d'attente
            else:
                if code == 413:
                    etat["lot_max"] = max(100, etat.get("lot_max", LOT_DEFAUT) // 2)
                log.warning("%sEnvoi refusé ou impossible (%s : %s). %d valeur(s) en tampon.",
                            prefixe, code, (rep or {}).get("detail", rep) if isinstance(rep, dict) else rep,
                            await asyncio.to_thread(tampon.taille))
                attente = min(ATTENTE_MAX_S, max(ENVOI_S, attente * 2))
        try:
            await asyncio.wait_for(arret.wait(), timeout=attente)
        except asyncio.TimeoutError:
            pass


def accepte_marqueur(config):
    return isinstance(config, dict) and config.get("marqueur_lecture") == MARQUEUR_LECTURE


async def boucle_config(api, source, cfg, filtre, etat, arret, tampon=None):
    while not arret.is_set():
        try:
            await asyncio.wait_for(arret.wait(), timeout=RELIRE_CONFIG_S)
            return
        except asyncio.TimeoutError:
            pass
        try:
            code, c = await asyncio.to_thread(api.config, source)
        except Exception as e:
            code, c = None, str(e)
        if code == 200:
            filtre.regler(c.get("variables", []))
            etat["lot_max"] = min(etat.get("lot_max", LOT_DEFAUT), c.get("lot_max", LOT_DEFAUT))
            if (c["adresse"], c.get("espace")) != (cfg["adresse"], cfg.get("espace")):
                log.warning("Adresse de l'automate changée dans MySifa : redémarrer le collecteur.")
            cfg["intervalle_ms"] = c.get("intervalle_ms", cfg.get("intervalle_ms", 1000))
            if tampon is not None:
                tampon.marqueur = accepte_marqueur(c)


async def boucle_marqueur(api, source, tampon, arret):
    """Copie : relit seulement si son MySifa comprend le marqueur (il peut
    être mis à jour, ou injoignable au démarrage du collecteur)."""
    while not arret.is_set():
        try:
            await asyncio.wait_for(arret.wait(), timeout=RELIRE_CONFIG_S)
            return
        except asyncio.TimeoutError:
            pass
        try:
            code, c = await asyncio.to_thread(api.config, source)
        except Exception:
            continue
        if code == 200:
            tampon.marqueur = accepte_marqueur(c)


def configurer_journal(dossier):
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(fmt)
    log.addHandler(h)
    if dossier:
        os.makedirs(dossier, exist_ok=True)
        f = logging.handlers.RotatingFileHandler(
            os.path.join(dossier, "collecteur_opcua.log"), maxBytes=2_000_000,
            backupCount=5, encoding="utf-8")
        f.setFormatter(fmt)
        log.addHandler(f)


async def essai_direct(args):
    """--essai avec --adresse : lit l'automate sans MySifa ni clé. Sert à
    vérifier, sur le poste, que l'automate répond avant toute configuration."""
    cfg = {"adresse": args.adresse, "espace": args.espace, "intervalle_ms": 1000}
    arret = asyncio.Event()
    vu = []
    tache = asyncio.create_task(boucle_lecture(cfg, Filtre(), None, arret, essai=vu))
    await asyncio.sleep(args.essai)
    arret.set()
    await tache
    noms = {n for n, _, _ in vu}
    log.info("Essai : %d valeur(s) lue(s) dont %d changement(s), %d variable(s), en %d s. "
             "Rien envoyé.", len(vu), max(0, len(vu) - len(noms)), len(noms), args.essai)
    return 0 if vu else 1


async def principal(args):
    if args.essai and args.adresse:
        return await essai_direct(args)
    vals = lire_env(args.env)
    manque = [k for k in ("MYSIFA_MACHINE_URL", "MYSIFA_MACHINE_CLE", "MYSIFA_MACHINE_SOURCE")
              if not vals.get(k)]
    if manque:
        log.error("Configuration incomplète : %s (dans %s ou l'environnement).",
                  ", ".join(manque), args.env or "variables d'environnement")
        return 2
    source = int(vals["MYSIFA_MACHINE_SOURCE"])
    api = Api(vals["MYSIFA_MACHINE_URL"], vals["MYSIFA_MACHINE_CLE"])
    attente = 5
    while True:
        try:
            code, cfg = api.config(source)
        except Exception as e:
            code, cfg = None, f"{type(e).__name__} : {e}"
        if code == 200:
            break
        if code in (401, 403, 404):
            # Clé ou source mauvaise : réessayer n'y changera rien.
            log.error("MySifa refuse la configuration de la source %s (%s : %s).",
                      source, code, cfg.get("detail") if isinstance(cfg, dict) else cfg)
            return 3
        log.warning("MySifa injoignable (%s). Nouvel essai dans %d s.",
                    cfg.get("detail") if isinstance(cfg, dict) else cfg, attente)
        await asyncio.sleep(attente)
        attente = min(ATTENTE_MAX_S, attente * 2)
    log.info("Source %s « %s » : %s, toutes les %d ms.", source, cfg.get("libelle"),
             cfg["adresse"], cfg.get("intervalle_ms", 1000))
    filtre = Filtre()
    filtre.regler(cfg.get("variables", []))
    arret = asyncio.Event()

    if args.essai:
        vu = []
        tache = asyncio.create_task(boucle_lecture(cfg, filtre, None, arret, essai=vu))
        await asyncio.sleep(args.essai)
        arret.set()
        await tache
        noms = {n for n, _, _ in vu}
        log.info("Essai : %d changement(s) sur %d variable(s) en %d s. Rien envoyé.",
                 len(vu), len(noms), args.essai)
        return 0

    # Dans data/ du projet quand il existe (ignoré par git) : à côté du .env,
    # le tampon tombait à la racine du dépôt, à portée d'un `git add .`.
    base = os.path.dirname(os.path.abspath(args.env or "."))
    if os.path.isdir(os.path.join(base, "data")):
        base = os.path.join(base, "data")
    defaut = os.path.join(base, f"collecteur_opcua_source{source}.db")
    tampon = Tampon(vals.get("MYSIFA_MACHINE_TAMPON") or defaut)
    tampon.marqueur = accepte_marqueur(cfg)
    log.info("Tampon local : %s (%d valeur(s) en attente).",
             vals.get("MYSIFA_MACHINE_TAMPON") or defaut, tampon.taille())
    etat = {"lot_max": min(LOT_DEFAUT, cfg.get("lot_max", LOT_DEFAUT))}
    tampons = [tampon]
    taches = [
        asyncio.create_task(boucle_envoi(api, source, tampon, etat, arret)),
        asyncio.create_task(boucle_config(api, source, cfg, filtre, etat, arret, tampon)),
    ]
    copie = copie_configuree(vals)
    if copie:
        # Clé ou source refusée par la copie : la couper tout de suite plutôt
        # que de remplir un tampon qui ne partira jamais. Injoignable : garder,
        # le tampon attendra son retour.
        try:
            code_c, rep_c = await asyncio.to_thread(Api(copie[0], copie[1]).config, copie[2])
        except Exception:
            code_c, rep_c = None, None
        if code_c in (401, 403, 404):
            log.error("Copie désactivée : %s refuse la source %s (%s : %s). "
                      "L'envoi principal continue.", copie[0], copie[2], code_c,
                      rep_c.get("detail") if isinstance(rep_c, dict) else rep_c)
            copie = None
    if copie:
        url_c, cle_c, source_c = copie
        tampon_c = Tampon(os.path.join(os.path.dirname(os.path.abspath(
            vals.get("MYSIFA_MACHINE_TAMPON") or defaut)),
            f"collecteur_opcua_source{source}_copie.db"))
        tampon_c.marqueur = accepte_marqueur(rep_c)
        tampons.append(tampon_c)
        etat_c = {"lot_max": LOT_DEFAUT}
        nom_c = "copie " + url_c.split("//", 1)[-1].rstrip("/")
        log.info("Copie vers %s, source %s (%d valeur(s) en attente).", url_c, source_c,
                 tampon_c.taille())
        api_c = Api(url_c, cle_c)
        taches.append(asyncio.create_task(boucle_envoi(
            api_c, source_c, tampon_c, etat_c, arret, nom=nom_c, etat_automate=etat)))
        taches.append(asyncio.create_task(boucle_marqueur(api_c, source_c, tampon_c, arret)))
    taches.insert(0, asyncio.create_task(boucle_lecture(cfg, filtre, tampons, arret, etat=etat)))
    if args.duree:
        await asyncio.sleep(args.duree)
        arret.set()
    await asyncio.gather(*taches)
    log.info("Arrêt. %d valeur(s) envoyée(s), %d en tampon.", etat.get("envoyes", 0),
             tampon.taille())
    return 0


def main():
    p = argparse.ArgumentParser(description="Collecteur OPC UA → MySifa (lecture seule).")
    p.add_argument("--env", help="Fichier .env contenant MYSIFA_MACHINE_*")
    p.add_argument("--essai", type=int, help="Lire N secondes sans rien envoyer")
    p.add_argument("--duree", type=int, help="S'arrêter après N secondes (tests)")
    p.add_argument("--journal", help="Dossier des journaux (rotation 5 × 2 Mo)")
    p.add_argument("--adresse", help="Avec --essai : opc.tcp://… lu directement, sans MySifa")
    p.add_argument("--espace", default="ns=2;s=Application.VEP_VARIABLES",
                   help="Avec --adresse : nœud dossier des variables")
    args = p.parse_args()
    configurer_journal(args.journal)
    neutraliser_ecritures()
    try:
        sys.exit(asyncio.run(principal(args)))
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
