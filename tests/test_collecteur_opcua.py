"""
Collecteur OPC UA (scripts/collecteur_opcua.py), sans automate ni VPS.

Un faux automate (serveur OPC UA local) et un faux MySifa (serveur HTTP local,
qu'on peut couper) remplacent les vrais. Ce test vérifie :

- LECTURE SEULE : une écriture vers l'automate lève une erreur et ne part pas ;
- la première lecture envoie la photo complète, ensuite seuls les changements ;
- la bande morte réglée dans MySifa retient les petites variations ;
- NaN part en null ;
- MySifa coupé : les valeurs attendent dans le tampon local, puis arrivent
  toutes, une seule fois, quand il revient ; le tampon se vide ;
- la copie vers une seconde instance reçoit exactement les mêmes valeurs,
  chacune avec son tampon : l'une coupée ne retient jamais l'autre.

Besoin de `asyncua` (installé sur le poste collecteur, pas sur le VPS) :
absent, le test s'annonce ignoré et sort en succès.

Lancer : python3 tests/test_collecteur_opcua.py
"""
import asyncio
import importlib.util
import json
import math
import os
import socket
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import asyncua  # noqa: F401
except ImportError:
    print("asyncua absent : test du collecteur ignoré.")
    sys.exit(0)

from asyncua import Server, ua  # noqa: E402

RACINE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("collecteur", RACINE / "scripts/collecteur_opcua.py")
col = importlib.util.module_from_spec(spec)
spec.loader.exec_module(col)


def port_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class FauxMySifa:
    def __init__(self, adresse_opc, cle="cle-test", marqueur=True):
        self.cle = cle
        self.recus = []
        self.en_panne = False
        self.config = {
            "id": 7, "libelle": "Essai", "adresse": adresse_opc,
            "espace": "ns=2;s=Application.VEP_VARIABLES", "intervalle_ms": 200,
            "lot_max": 5000,
            "variables": [{"nom": "rTension", "bande_morte": 0.5, "enregistrer": 1}],
        }
        if marqueur:                     # MySifa assez récent pour le marqueur
            self.config["marqueur_lecture"] = col.MARQUEUR_LECTURE
        moi = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _rep(self, code, corps):
                b = json.dumps(corps).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.headers.get("X-Api-Key") != moi.cle:
                    return self._rep(401, {"detail": "Clé API invalide."})
                self._rep(200, moi.config)

            def do_POST(self):
                corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if moi.en_panne:
                    return self._rep(503, {"detail": "en maintenance"})
                moi.recus.extend(corps["valeurs"])
                self._rep(200, {"recus": len(corps["valeurs"]), "nb_rejets": 0})

        self.port = port_libre()
        self.srv = ThreadingHTTPServer(("127.0.0.1", self.port), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


async def scenario(cle_copie="cle-copie"):
    port_opc = port_libre()
    adresse = f"opc.tcp://127.0.0.1:{port_opc}"
    srv = Server()
    await srv.init()
    srv.set_endpoint(adresse)
    idx = await srv.register_namespace("urn:essai:automate")
    assert idx == 2, idx
    dossier = await srv.nodes.objects.add_folder(ua.NodeId("Application.VEP_VARIABLES", idx), "VEP")
    vars_ = {}
    for nom, val in (("iVitesse", 117), ("rTension", 11.0), ("bPorteAlm", False),
                     ("rTotal", float("nan")), ("bCouteauPB_mmi", False)):
        vars_[nom] = await dossier.add_variable(
            ua.NodeId(f"Application.VEP_VARIABLES.{nom}", idx), nom, val)
        await vars_[nom].set_writable()

    async with srv:
        faux = FauxMySifa(adresse)
        # La copie joue un MySifa plus ancien, qui ne connaît pas le marqueur.
        copie = FauxMySifa(adresse, cle="cle-copie", marqueur=False)
        tmp = tempfile.mkdtemp(prefix="collecteur_")
        env = os.path.join(tmp, ".env")
        with open(env, "w") as f:
            f.write(f"MYSIFA_MACHINE_URL=http://127.0.0.1:{faux.port}\n"
                    "MYSIFA_MACHINE_CLE=cle-test\nMYSIFA_MACHINE_SOURCE=7\n"
                    f"MYSIFA_MACHINE_COPIE_URL=http://127.0.0.1:{copie.port}\n"
                    f"MYSIFA_MACHINE_COPIE_CLE={cle_copie}\nMYSIFA_MACHINE_COPIE_SOURCE=3\n")
        col.neutraliser_ecritures()

        # Lecture seule imposée côté client.
        from asyncua import Client
        async with Client(adresse) as c:
            n = c.get_node(f"ns=2;s=Application.VEP_VARIABLES.bCouteauPB_mmi")
            try:
                await n.write_value(True)
                raise AssertionError("écriture non bloquée")
            except PermissionError:
                pass
        assert await vars_["bCouteauPB_mmi"].read_value() is False

        args = type("A", (), {"env": env, "essai": None, "duree": 9, "journal": None})()
        tache = asyncio.create_task(col.principal(args))

        await asyncio.sleep(1.5)
        copie.en_panne = True                             # la copie seule coupée
        await vars_["iVitesse"].write_value(118)          # changement
        await vars_["rTension"].write_value(11.2)         # < bande morte : retenu
        await asyncio.sleep(1)
        await vars_["rTension"].write_value(12.0)         # > bande morte : envoyé
        await asyncio.sleep(1)

        copie.en_panne = False
        faux.en_panne = True                              # MySifa coupé, copie revenue
        for v in (119, 120, 121):
            await vars_["iVitesse"].write_value(v)
            await asyncio.sleep(0.5)
        await vars_["bPorteAlm"].write_value(True)
        await asyncio.sleep(1)
        recus_pendant_panne = len(faux.recus)
        faux.en_panne = False                             # retour
        assert await tache == 0

    par_nom = {}
    for x in faux.recus:
        par_nom.setdefault(x["n"], []).append(x["v"])
    cles = [(x["n"], x["t"]) for x in faux.recus]
    tampon = col.Tampon(os.path.join(tmp, "collecteur_opcua_source7.db"))
    tampon_c = col.Tampon(os.path.join(tmp, "collecteur_opcua_source7_copie.db"))
    cles_copie = [(x["n"], x["t"]) for x in copie.recus]
    assert not any(n == col.MARQUEUR_LECTURE for n, _ in cles_copie), "marqueur envoyé à un ancien MySifa"
    return par_nom, cles, recus_pendant_panne, tampon.taille() + tampon_c.taille(), cles_copie


def test_filtre():
    f = col.Filtre()
    f.regler([{"nom": "r", "bande_morte": 1.0}])
    assert len(f.filtrer(["r", "b"], [10.0, True], 1)) == 2
    assert f.filtrer(["r", "b"], [10.5, True], 2) == []
    assert f.filtrer(["r"], [11.5], 3) == [("r", 3, 11.5)]
    assert f.filtrer(["b"], [1], 4) == [("b", 4, 1)]          # True puis 1 : types différents
    assert f.filtrer(["n"], [math.nan], 5) == [("n", 5, None)]
    assert f.filtrer(["n"], [math.nan], 6) == []


def test_bout_en_bout():
    par_nom, cles, pendant_panne, reste, cles_copie = asyncio.run(scenario())
    assert par_nom["iVitesse"] == [117, 118, 119, 120, 121], par_nom["iVitesse"]
    assert par_nom["rTension"] == [11.0, 12.0], par_nom["rTension"]
    assert par_nom["bPorteAlm"] == [False, True], par_nom["bPorteAlm"]
    assert par_nom["rTotal"] == [None], par_nom["rTotal"]
    assert par_nom["bCouteauPB_mmi"] == [False], par_nom["bCouteauPB_mmi"]
    # Marqueur « je lis » (1.3) : dès la première lecture, puis toutes les 30 s.
    assert par_nom.get(col.MARQUEUR_LECTURE), "aucun marqueur de lecture envoyé"
    assert len(cles) == len(set(cles)), "doublon envoyé"
    assert pendant_panne < len(cles), "rien n'a attendu dans le tampon"
    assert reste == 0, f"{reste} valeur(s) restées en tampon"
    assert sorted(cles_copie) == sorted(c for c in cles if c[0] != col.MARQUEUR_LECTURE), \
        "la copie n'a pas reçu les mêmes valeurs"


def test_copie_refusee_ne_bloque_pas():
    """Clé de la copie refusée : copie coupée au démarrage, envoi principal intact."""
    par_nom, cles, _, reste, cles_copie = asyncio.run(scenario(cle_copie="mauvaise"))
    assert par_nom["iVitesse"] == [117, 118, 119, 120, 121], par_nom["iVitesse"]
    assert cles_copie == [] and reste == 0


def test_copie_incomplete_ignoree():
    assert col.copie_configuree({}) is None
    assert col.copie_configuree({"MYSIFA_MACHINE_COPIE_URL": "https://v1"}) is None
    assert col.copie_configuree({"MYSIFA_MACHINE_COPIE_URL": "https://v1", "MYSIFA_MACHINE_COPIE_CLE": "k",
                                 "MYSIFA_MACHINE_COPIE_SOURCE": "x"}) is None
    assert col.copie_configuree({"MYSIFA_MACHINE_COPIE_URL": "https://v1", "MYSIFA_MACHINE_COPIE_CLE": "k",
                                 "MYSIFA_MACHINE_COPIE_SOURCE": "1"}) == ("https://v1", "k", 1)


if __name__ == "__main__":
    for nom, fn in list(globals().items()):
        if nom.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {nom}")
