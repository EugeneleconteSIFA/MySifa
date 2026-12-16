"""
Collecteur OPC UA (scripts/collecteur_opcua.py), sans automate ni VPS.

Un faux automate (serveur OPC UA local) et un faux MySifa (serveur HTTP local,
qu'on peut couper) remplacent les vrais. Ce test vérifie :

- LECTURE SEULE : une écriture vers l'automate lève une erreur et ne part pas ;
- la première lecture envoie la photo complète, ensuite seuls les changements ;
- la bande morte réglée dans MySifa retient les petites variations ;
- NaN part en null ;
- MySifa coupé : les valeurs attendent dans le tampon local, puis arrivent
  toutes, une seule fois, quand il revient ; le tampon se vide.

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
    def __init__(self, adresse_opc):
        self.recus = []
        self.en_panne = False
        self.config = {
            "id": 7, "libelle": "Essai", "adresse": adresse_opc,
            "espace": "ns=2;s=Application.VEP_VARIABLES", "intervalle_ms": 200,
            "lot_max": 5000,
            "variables": [{"nom": "rTension", "bande_morte": 0.5, "enregistrer": 1}],
        }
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
                if self.headers.get("X-Api-Key") != "cle-test":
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


async def scenario():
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
        tmp = tempfile.mkdtemp(prefix="collecteur_")
        env = os.path.join(tmp, ".env")
        with open(env, "w") as f:
            f.write(f"MYSIFA_MACHINE_URL=http://127.0.0.1:{faux.port}\n"
                    "MYSIFA_MACHINE_CLE=cle-test\nMYSIFA_MACHINE_SOURCE=7\n")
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
        await vars_["iVitesse"].write_value(118)          # changement
        await vars_["rTension"].write_value(11.2)         # < bande morte : retenu
        await asyncio.sleep(1)
        await vars_["rTension"].write_value(12.0)         # > bande morte : envoyé
        await asyncio.sleep(1)

        faux.en_panne = True                              # MySifa coupé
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
    return par_nom, cles, recus_pendant_panne, tampon.taille()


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
    par_nom, cles, pendant_panne, reste = asyncio.run(scenario())
    assert par_nom["iVitesse"] == [117, 118, 119, 120, 121], par_nom["iVitesse"]
    assert par_nom["rTension"] == [11.0, 12.0], par_nom["rTension"]
    assert par_nom["bPorteAlm"] == [False, True], par_nom["bPorteAlm"]
    assert par_nom["rTotal"] == [None], par_nom["rTotal"]
    assert par_nom["bCouteauPB_mmi"] == [False], par_nom["bCouteauPB_mmi"]
    assert len(cles) == len(set(cles)), "doublon envoyé"
    assert pendant_panne < len(cles), "rien n'a attendu dans le tampon"
    assert reste == 0, f"{reste} valeur(s) restées en tampon"


if __name__ == "__main__":
    for nom, fn in list(globals().items()):
        if nom.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {nom}")
