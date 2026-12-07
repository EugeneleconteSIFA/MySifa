"""
État d'un outil : déduit des saisies, déclaré seulement à l'œil (07/12/2026).

- Jamais monté ni mesuré : Neuf, ou « Non utilisé » s'il existait déjà au
  début des données (on ne sait rien de sa vie d'avant).
- Monté ou mesuré : En service ; À surveiller au-delà du seuil d'usure,
  compté depuis la dernière remise en état.
- Usé / HS déclarés font foi jusqu'à une remise en état ; un ancien « Neuf »
  cliqué ne compte pas ; « Remis en état » se refuse sur un outil sain.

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


def constat(etat, le="2026-11-10T08:00:00", par="Atelier"):
    return {"etat": etat, "created_at": le, "cree_par": par}


SEGS = [{"metres": 300000, "fin": "2026-10-01T10:00:00"},
        {"metres": 250000, "fin": "2026-11-20T10:00:00"}]
DEBUT = "2026-04-02T06:00:00"


def etat(constats=(), nb_poses=0, total=0, segs=None, cree="2026-06-01", seuil=None):
    return op.etat_outil(list(constats), usage={"nb_poses": nb_poses} if nb_poses else None,
                         metrage={"total": total}, segments=segs, cree_le=cree,
                         debut=DEBUT, seuil=seuil)["cle"]


class TestEtatOutil(unittest.TestCase):
    def test_deduits(self):
        self.assertEqual(etat(), "neuf")
        self.assertEqual(etat(cree="2020-11-23"), "inutilise")
        self.assertEqual(etat(nb_poses=1), "en_service")
        self.assertEqual(etat(total=550000, segs=SEGS), "en_service")

    def test_seuil_depuis_la_remise(self):
        self.assertEqual(etat(total=550000, segs=SEGS, seuil=500000), "a_surveiller")
        # Remis en état le 10/11 : seuls les 250 000 m d'après comptent.
        self.assertEqual(etat([constat("remis")], total=550000, segs=SEGS, seuil=500000), "en_service")
        self.assertEqual(etat([constat("remis")], total=550000, segs=SEGS, seuil=200000), "a_surveiller")

    def test_declares(self):
        self.assertEqual(etat([constat("use")], nb_poses=3), "use")
        self.assertEqual(etat([constat("remis", "2026-11-12"), constat("hs")], nb_poses=3), "en_service")
        # Un « Neuf » cliqué avant la décision ne pèse pas.
        self.assertEqual(etat([constat("neuf")], nb_poses=2), "en_service")

    def test_remise_refusee_sur_outil_sain(self):
        with get_db() as conn:
            ref.creer_outil(conn, type_cle="plaque", numero="E1")
            conn.commit()
            with self.assertRaises(ValueError):
                op.constater(conn, type_cle="plaque", numero="E1", etat="remis", commentaire=None, qui="t")
            with self.assertRaises(ValueError):
                op.constater(conn, type_cle="plaque", numero="E1", etat="neuf", commentaire=None, qui="t")
            op.constater(conn, type_cle="plaque", numero="E1", etat="hs", commentaire=None, qui="t")
            r = op.constater(conn, type_cle="plaque", numero="E1", etat="remis", commentaire=None, qui="t")
            self.assertEqual(r["etat"]["label"], "Remis en état")

    def test_seuil_parametrable(self):
        with get_db() as conn:
            self.assertEqual(ref.regler_seuil_usure(conn, "plaque", "2 000 000")["seuil_usure_m"], 2000000)
            self.assertIsNone(ref.regler_seuil_usure(conn, "plaque", "")["seuil_usure_m"])
            with self.assertRaises(ValueError):
                ref.regler_seuil_usure(conn, "plaque", "-3")


if __name__ == "__main__":
    unittest.main(verbosity=2)
