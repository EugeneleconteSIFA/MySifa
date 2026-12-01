"""
Une fin « non terminé » ajoutée après coup ne rouvre pas un dossier clôturé.

Cas réel (01/12/2026, 9932907 SONELOG) : dossier clôturé à 11:04, puis une
fin de calage du 30/11 22:19 ajoutée à la main en « Dossier non terminé ».
`cloture_saisie.changer` remettait le créneau en attente.

Lancer : python3 tests/test_cloture_fin_anterieure.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="mysifa_cloture_ant_")
os.environ["DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["ERP_MIRROR_DB"] = os.path.join(_tmp, "erp_mirror.db")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import database  # noqa: E402,F401  — toujours avant app.*

MACHINE_ID = 90311
MACHINE = "Test Cloture Ant"
REF = "CLA-001"
AUTRE = "CLA-002"


class TestClotureFinAnterieure(unittest.TestCase):
    def setUp(self):
        from database import get_db

        with get_db() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO machines (id, nom, code, actif) VALUES (?,?,?,1)",
                (MACHINE_ID, MACHINE, "TCA"),
            )
            conn.execute("DELETE FROM production_data WHERE machine = ?", (MACHINE,))
            conn.execute("DELETE FROM planning_entries WHERE machine_id = ?", (MACHINE_ID,))
            cur = conn.execute(
                """INSERT INTO planning_entries (machine_id, position, reference, numero_of,
                       client, duree_heures, statut, statut_force, statut_reel)
                   VALUES (?, 1, ?, ?, 'TEST', 5, 'termine', 1, 'reellement_termine')""",
                (MACHINE_ID, REF, REF),
            )
            self.pe_id = cur.lastrowid
            conn.commit()

    def _saisie(self, code, date, dossier=REF, fin=None):
        from database import get_db

        with get_db() as conn:
            cur = conn.execute(
                """INSERT INTO production_data
                   (operateur, date_operation, operation, operation_code, machine,
                    no_dossier, quantite_a_traiter, quantite_traitee, data, est_manuel,
                    fin_dossier, planning_entry_id)
                   VALUES ('T', ?, ?, ?, ?, ?, 0, 0, '{}', 0, ?, ?)""",
                (date, code, code, MACHINE, dossier, fin,
                 self.pe_id if dossier == REF else None),
            )
            conn.commit()
            return cur.lastrowid

    def _statut(self):
        from database import get_db

        with get_db() as conn:
            return conn.execute(
                "SELECT statut FROM planning_entries WHERE id = ?", (self.pe_id,)
            ).fetchone()["statut"]

    def test_fin_anterieure_ne_rouvre_pas(self):
        from database import get_db
        from app.services.cloture_saisie import changer

        self._saisie("01", "2026-11-30T21:46:00")
        self._saisie("01", "2026-12-01T05:03:00")
        self._saisie("89", "2026-12-01T11:04:00", fin=1)
        self._saisie("01", "2026-12-01T11:06:00", dossier=AUTRE)
        ajout = self._saisie("89", "2026-11-30T22:19:00")
        with get_db() as conn:
            res = changer(conn, ajout, False, "Testeur")
        self.assertEqual(res["planning"], "inchange")
        self.assertEqual(self._statut(), "termine")

    def test_derniere_fin_non_terminee_rouvre(self):
        from database import get_db
        from app.services.cloture_saisie import changer

        self._saisie("01", "2026-12-01T05:03:00")
        fin = self._saisie("89", "2026-12-01T11:04:00", fin=1)
        self._saisie("01", "2026-12-01T11:06:00", dossier=AUTRE)
        with get_db() as conn:
            res = changer(conn, fin, False, "Testeur")
        self.assertEqual(res["planning"], "attente")
        self.assertEqual(self._statut(), "attente")


if __name__ == "__main__":
    unittest.main()
