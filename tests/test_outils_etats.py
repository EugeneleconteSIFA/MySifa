"""
État d'un outil : valide sauf signalé HS (décision du 08/12/2026).

- Pas d'échelle d'usure : un outil jamais signalé est « Valide ».
- HS se signale depuis SaisieProd (outil démonté) ou la fiche MyProd ; il
  tient jusqu'à « Remettre en service », depuis MyProd seulement.
- Les états des essais d'avant (neuf, usé, en service) ne pèsent pas.
- On ne signale pas deux fois, on ne remet pas en service un outil valide.

Lancer : python3 tests/test_outils_etats.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="mysifa_etats_test_")
os.environ["DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["ERP_MIRROR_DB"] = os.path.join(_tmp, "erp_mirror.db")
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import database  # noqa: E402  (le shim d'abord, toujours)
from database import get_db  # noqa: E402
from app.services import outils as ref  # noqa: E402
from app.services import outils_parc as op  # noqa: E402


def constat(etat, le="2026-11-10T08:00:00", par="Atelier", note=None):
    return {"etat": etat, "created_at": le, "cree_par": par, "commentaire": note}


def cle(*constats):
    return op.etat_outil(list(constats))["cle"]


class TestEtatOutil(unittest.TestCase):
    def test_valide_par_defaut(self):
        self.assertEqual(cle(), "valide")
        self.assertEqual(cle(constat("use"), constat("neuf"), constat("en_service")), "valide")

    def test_hs_jusqu_a_la_remise(self):
        e = op.etat_outil([constat("hs", note="dent cassée")])
        self.assertEqual((e["cle"], e["motif"], e["par"]), ("hs", "dent cassée", "Atelier"))
        # Plus récent d'abord : remis après le HS.
        self.assertEqual(cle(constat("remis", "2026-11-12"), constat("hs")), "valide")
        # Une note seule ne lève pas le HS.
        self.assertEqual(cle(constat("", note="vu"), constat("hs")), "hs")

    def test_gestes_depuis_myprod(self):
        with get_db() as conn:
            ref.creer_outil(conn, type_cle="plaque", numero="E1")
            conn.commit()
            gestes = lambda etat, note=None: op.constater(  # noqa: E731
                conn, type_cle="plaque", numero="E1", etat=etat, commentaire=note, qui="t")
            for interdit in ("remis", "neuf", "use"):
                with self.assertRaises(ValueError):
                    gestes(interdit)
            gestes("hs", "coupe irrégulière")
            with self.assertRaises(ValueError):
                gestes("hs")
            self.assertEqual(gestes("remis")["etat"]["label"], "Remettre en service")
            self.assertEqual(gestes(None, "affûtée")["etat"], None)

    def test_signaler_hs_ne_double_pas(self):
        with get_db() as conn:
            o = ref.creer_outil(conn, type_cle="plaque", numero="E2")
            self.assertTrue(op.signaler_hs(conn, outil_id=o["id"], motif=None, qui="t"))
            self.assertFalse(op.signaler_hs(conn, outil_id=o["id"], motif=None, qui="t"))
            conn.commit()
            p = op.parc(conn, "plaque")
            e2 = [x for x in p["outils"] if x["numero"] == "E2"][0]
            self.assertEqual(e2["etat"]["cle"], "hs")


if __name__ == "__main__":
    unittest.main(verbosity=2)
