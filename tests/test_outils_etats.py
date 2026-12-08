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




class TestRvgiHs(unittest.TestCase):
    """Un commentaire RVGI « HS au 11/12/2025 » est rappelé à côté de
    l'état, sans valoir signalement MySifa (09/12/2026)."""

    def test_motif(self):
        self.assertTrue(op.rvgi_dit_hs({"commentaire": "HS au 11/12/2025"}))
        self.assertTrue(op.rvgi_dit_hs({"commentaire": "  hs, dent cassée"}))
        self.assertFalse(op.rvgi_dit_hs({"commentaire": "Chsuite à reprendre"}))
        self.assertFalse(op.rvgi_dit_hs({"commentaire": "Pas HS"}))
        self.assertFalse(op.rvgi_dit_hs(None))
        self.assertFalse(op.rvgi_dit_hs({"commentaire": None}))

class TestSeuilUsure(unittest.TestCase):
    """Seuil d'usure par nature : mètres depuis la dernière remise en service
    comparés au seuil de la nature (08/12/2026)."""

    INTERVALLES = [("M", "2026-11-01T08:00:00", "2026-11-01T10:00:00", 3000),
                   ("M", "2026-11-05T08:00:00", "2026-11-05T10:00:00", 2000)]

    def test_usure_sans_remise(self):
        u = op.usure(self.INTERVALLES, [], 4000)
        self.assertEqual((u["metres"], u["depasse"]), (5000, True))
        self.assertFalse(op.usure(self.INTERVALLES, [], None)["depasse"])

    def test_remise_remet_a_zero(self):
        u = op.usure(self.INTERVALLES, [constat("remis", "2026-11-03T00:00:00"), constat("hs")], 4000)
        self.assertEqual((u["metres"], u["depasse"]), (2000, False))
        self.assertEqual(u["depuis_remise"], "2026-11-03T00:00:00")

    def test_reglage_par_nature(self):
        with get_db() as conn:
            self.assertEqual(ref.regler_seuil_usure(conn, "plaque", "150 000")["seuil_usure_m"], 150000)
            self.assertEqual(ref.regler_seuil_usure(conn, "cliche", "80000,5")["seuil_usure_m"], 80000.5)
            self.assertEqual(ref.get_type(conn, "plaque")["seuil_usure_m"], 150000)
            for faux in ("abc", "0", "-3"):
                with self.assertRaises(ValueError):
                    ref.regler_seuil_usure(conn, "plaque", faux)
            with self.assertRaises(LookupError):
                ref.regler_seuil_usure(conn, "inconnue", "10")
            self.assertIsNone(ref.regler_seuil_usure(conn, "plaque", "")["seuil_usure_m"])
            self.assertEqual(op.parc(conn, "cliche")["seuil_usure_m"], 80000.5)



class TestReferenceModele(unittest.TestCase):
    """Références = modèles (contre-parties RVGI, 09/12/2026) : ni usure ni
    HS par référence ; un commentaire reste possible."""

    def test_modele(self):
        with get_db() as conn:
            # Valeur de départ de la migration : les natures de la table RVGI des cylindres.
            self.assertTrue(ref.get_type(conn, "contre_partie")["reference_modele"])
            self.assertFalse(ref.get_type(conn, "plaque")["reference_modele"])
            ref.regler_seuil_usure(conn, "contre_partie", "1000")
            ref.creer_outil(conn, type_cle="contre_partie", numero="CPT1")
            conn.commit()
            with self.assertRaises(ValueError):
                op.constater(conn, type_cle="contre_partie", numero="CPT1", etat="hs",
                             commentaire=None, qui="t")
            op.constater(conn, type_cle="contre_partie", numero="CPT1", etat=None,
                         commentaire="bord abîmé", qui="t")
            oid = ref.trouver_par_numero(conn, "contre_partie", "CPT1")["id"]
            self.assertFalse(op.signaler_hs(conn, outil_id=oid, motif=None, qui="t"))
            p = op.parc(conn, "contre_partie")
            self.assertTrue(p["reference_modele"])
            o = [x for x in p["outils"] if x["numero"] == "CPT1"][0]
            self.assertEqual(o["etat"]["cle"], "valide")
            if o.get("metrage"):
                self.assertIsNone(o["metrage"]["usure"]["seuil"])
            # Décoché : la nature redevient suivie par pièce.
            self.assertFalse(ref.regler_reference_modele(conn, "contre_partie", False)["reference_modele"])
            op.constater(conn, type_cle="contre_partie", numero="CPT1", etat="hs", commentaire=None, qui="t")
            ref.regler_reference_modele(conn, "contre_partie", True)
            ref.regler_seuil_usure(conn, "contre_partie", "")

if __name__ == "__main__":
    unittest.main(verbosity=2)
