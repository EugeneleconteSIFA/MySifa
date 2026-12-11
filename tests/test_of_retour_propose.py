"""Consommations proposées depuis les saisies de production (11/12/2026).

python3 tests/test_of_retour_propose.py
"""
import os
import sqlite3
import sys
import unittest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from app.services.of_retour_propose import consommations_proposees  # noqa: E402


class TestPropose(unittest.TestCase):
    def setUp(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript("""
            CREATE TABLE planning_entries (id INTEGER PRIMARY KEY, reference TEXT, of_import_id INTEGER);
            CREATE TABLE of_imports (id INTEGER PRIMARY KEY, qte_etiquettes REAL, metrage REAL);
            INSERT INTO of_imports VALUES (10, 714000, 13602);
            CREATE TABLE planning_of_links (planning_entry_id INTEGER, of_import_id INTEGER);
            CREATE TABLE production_data (id INTEGER PRIMARY KEY, operation_code TEXT, date_operation TEXT,
                quantite_traitee REAL, metrage_total_debut REAL, metrage_prevu REAL,
                metrage_total_fin REAL, metrage_reel REAL, est_annule INTEGER,
                planning_entry_id INTEGER, no_dossier TEXT);
        """)
        self.c = c

    def saisie(self, pe, code, dt, qte=None, debut=None, fin=None, annule=0, nd=None):
        self.c.execute("""INSERT INTO production_data (operation_code, date_operation, quantite_traitee,
                          metrage_total_debut, metrage_total_fin, est_annule, planning_entry_id, no_dossier)
                          VALUES (?,?,?,?,?,?,?,?)""", (code, dt, qte, debut, fin, annule, pe, nd))

    def test_dossier_9932939(self):
        # Relevé en prod : deux cycles, le premier sans un mètre.
        self.c.execute("INSERT INTO planning_entries VALUES (1, '9932939', 10)")
        self.saisie(1, "01", "2026-12-02T19:55:00", debut=8367859)
        self.saisie(1, "89", "2026-12-02T20:25:00", qte=0, fin=8367859)
        self.saisie(1, "01", "2026-12-03T05:12:00", debut=8367859)
        self.saisie(1, "89", "2026-12-03T09:29:00", qte=720000, fin=8385841)
        r = consommations_proposees(self.c, 10)
        self.assertEqual(r["valeurs"], {"consommation_quantite": "720000",
                                        "consommation_metrage_necessaire": "17982"})

    def test_plusieurs_fins_et_annulee_ignoree(self):
        self.c.execute("INSERT INTO planning_entries VALUES (1, 'M772', 10)")
        self.saisie(1, "01", "2026-12-01T06:00:00", debut=1000)
        self.saisie(1, "89", "2026-12-01T14:00:00", qte=300, fin=1500)
        self.saisie(1, "01", "2026-12-02T06:00:00", debut=1500)
        self.saisie(1, "89", "2026-12-02T14:00:00", qte=200, fin=1800)
        self.saisie(1, "89", "2026-12-02T15:00:00", qte=999, fin=9999, annule=1)
        r = consommations_proposees(self.c, 10)
        self.assertEqual(r["valeurs"]["consommation_quantite"], "500")
        self.assertEqual(r["valeurs"]["consommation_metrage_necessaire"], "800")

    def test_sans_compteur_de_debut_pas_de_metrage(self):
        self.c.execute("INSERT INTO planning_entries VALUES (1, 'X', 10)")
        self.saisie(1, "89", "2026-12-02T14:00:00", qte=400, fin=4324644)
        r = consommations_proposees(self.c, 10)
        self.assertEqual(r["valeurs"], {"consommation_quantite": "400"})

    def test_dossier_partage_avec_un_autre_of(self):
        self.c.execute("INSERT INTO planning_entries VALUES (1, '9932982 + Marché 781', 10)")
        self.c.execute("INSERT INTO planning_of_links VALUES (1, 11)")
        self.saisie(1, "89", "2026-12-02T14:00:00", qte=400)
        r = consommations_proposees(self.c, 10)
        self.assertEqual(r["valeurs"], {})
        self.assertIn("partagé", r["raison"])

    def test_reference_quand_id_absent(self):
        self.c.execute("INSERT INTO planning_entries VALUES (1, 'D1', 10)")
        self.saisie(None, "01", "2026-12-01T06:00:00", debut=10, nd="D1")
        self.saisie(None, "89", "2026-12-01T09:00:00", qte=50, fin=60, nd="D1")
        r = consommations_proposees(self.c, 10)
        self.assertEqual(r["valeurs"]["consommation_metrage_necessaire"], "50")

    def test_ecart_signale(self):
        # 9932872 en prod : 302 400 saisies pour 91 800 à l'OF.
        self.c.execute("UPDATE of_imports SET qte_etiquettes = 91800, metrage = NULL WHERE id = 10")
        self.c.execute("INSERT INTO planning_entries VALUES (1, '9932872', 10)")
        self.saisie(1, "89", "2026-12-02T14:00:00", qte=302400)
        r = consommations_proposees(self.c, 10)
        self.assertEqual(len(r["ecarts"]), 1)
        self.assertIn("+229 %", r["ecarts"][0])

    def test_9932939_metrage_calage_compris(self):
        self.test_dossier_9932939()
        self.assertEqual(consommations_proposees(self.c, 10)["ecarts"], ["métrage +32 % par rapport à l'OF"])

    def test_rien_a_proposer(self):
        self.assertEqual(consommations_proposees(self.c, 10)["valeurs"], {})
        self.c.execute("INSERT INTO planning_entries VALUES (1, 'D1', 10)")
        self.assertIn("Aucune fin", consommations_proposees(self.c, 10)["raison"])


if __name__ == "__main__":
    unittest.main()
