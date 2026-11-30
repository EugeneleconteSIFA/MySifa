"""
Saisie Production › Aide machine (app/services/aide_machine.py, aide_machine_ia.py).

Lancer : python3 tests/test_aide_machine.py

Sans appel réseau : le client Anthropic est remplacé par un faux. Verrouille
le seed des fiches, la portée par machine (fiche « toutes machines » vs fiche
d'une machine), la recherche sans accents, l'arborescence GED rejouable, la
portée d'un document selon son dossier, l'envoi de la documentation en bloc
système mis en cache, le retrait des sources inventées par l'IA, et les
messages d'erreur (clé absente, refus).
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

_tmp = tempfile.mkdtemp(prefix="mysifa_aide_machine_")
os.environ["DB_PATH"] = os.path.join(_tmp, "test.db")

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import database  # noqa: E402,F401  — d'abord, toujours (CLAUDE.md)
from database import get_db  # noqa: E402
from app.services import aide_machine as am  # noqa: E402
from app.services import aide_machine_ia as ia  # noqa: E402


class FauxClient:
    def __init__(self, reponse, raison="end_turn"):
        self.reponse, self.raison, self.appels = reponse, raison, []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.appels.append(kw)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(self.reponse))],
            stop_reason=self.raison, model=kw["model"],
            usage=SimpleNamespace(input_tokens=900, output_tokens=120,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0))


def _machines(conn):
    conn.execute("DELETE FROM machines")
    for i, nom in enumerate(["Cohésio 1", "Cohésio 2", "DSI"], start=1):
        conn.execute("INSERT INTO machines (id, nom, code, actif) VALUES (?,?,?,1)", (i, nom, f"M{i}"))
    conn.commit()


class Fiches(unittest.TestCase):
    def test_seed_et_portee(self):
        with get_db() as conn:
            _machines(conn)
            toutes = am.fiches(conn)
            self.assertGreaterEqual(len(toutes), 20)
            dsi = am.fiches(conn, machine="DSI")
            # DSI ne voit que les fiches sans machine (règles, racles…).
            self.assertTrue(dsi and all(not f["machines"] for f in dsi))
            c1 = am.fiches(conn, machine="Cohésio 1")
            self.assertGreater(len(c1), len(dsi))
            self.assertNotIn("contenu", c1[0])

    def test_recherche_sans_accents(self):
        with get_db() as conn:
            r = am.fiches(conn, machine="Cohésio 1", q="demarrer matin")
            self.assertTrue(any(f["theme"] == "routine_matin" for f in r))
            self.assertEqual(am.fiches(conn, q="zzzinexistant"), [])


class Arborescence(unittest.TestCase):
    def test_rejouable_et_portee_document(self):
        with get_db() as conn:
            _machines(conn)
            a1 = am.arborescence(conn)
            a2 = am.arborescence(conn)
            self.assertEqual(a1, a2)
            self.assertEqual(set(a1["machines"]), {"Cohésio 1", "Cohésio 2", "DSI"})
            now = "2026-11-30T10:00:00"
            for dossier, nom in ((a1["machines"]["Cohésio 1"], "notice-c1.pdf"),
                                 (a1["toutes_id"], "consignes.pdf")):
                conn.execute(
                    "INSERT INTO qualite_ged_files (folder_id, nom, ext, tags, contenu_txt, index_status, created_at) "
                    "VALUES (?,?,'pdf','', ?, 'ok', ?)", (dossier, nom, "texte " * 100, now))
            conn.commit()
            noms = lambda m: sorted(d["nom"] for d in am.documents(conn, a1, machine=m))
            self.assertEqual(noms("Cohésio 1"), ["consignes.pdf", "notice-c1.pdf"])
            self.assertEqual(noms("DSI"), ["consignes.pdf"])


class Diagnostic(unittest.TestCase):
    def setUp(self):
        self._orig = ia._client

    def tearDown(self):
        ia._client = self._orig

    def test_sources_filtrees_et_cache(self):
        with get_db() as conn:
            _machines(conn)
            fid = am.fiches(conn, machine="Cohésio 1", q="fondoir")[0]["id"]
            client = FauxClient({
                "resume": "Bulles d'air dans le fondoir.", "securite": "Machine arrêtée.",
                "etapes": [{"texte": "Chasser l'air.", "sources": [f"F{fid}", "F99999", "D123456"]}],
                "si_ca_ne_suffit_pas": "Appeler la maintenance.", "couvert": "oui",
                "a_lire": [f"f{fid}"], "questions": []})
            ia._client = lambda: client
            r = ia.demander(conn, machine="Cohésio 1", question="bulles à l'enduction")
            self.assertEqual([s["ref"] for s in r["etapes"][0]["sources"]], [f"F{fid}"])
            self.assertEqual(r["a_lire"][0]["type"], "fiche")
            system = client.appels[0]["system"]
            self.assertEqual(system[1]["cache_control"], {"type": "ephemeral"})
            self.assertIn(f'id="F{fid}"', system[1]["text"])

    def test_erreurs(self):
        with get_db() as conn:
            _machines(conn)
            ia._client = lambda: None
            with self.assertRaises(ia.AideMachineErreur):
                ia.demander(conn, machine="DSI", question="x")
            ia._client = lambda: FauxClient({}, raison="refusal")
            with self.assertRaises(ia.AideMachineErreur):
                ia.demander(conn, machine="DSI", question="x")


if __name__ == "__main__":
    unittest.main(verbosity=2)
