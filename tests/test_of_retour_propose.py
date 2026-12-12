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


class TestSaisiesCroisees(unittest.TestCase):
    """Cas réel 9932170 (21/07/2026, Cohésio 1) : L1 et L3 saisies l'une sous
    l'autre. Saisies L1 674 000, scan L1 952 000 ; saisies L3 864 000, scan L3
    674 000 ; L2 juste (630 000 saisies, 630 000 au scan)."""

    def setUp(self):
        import json
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript("""
            CREATE TABLE planning_entries (id INTEGER PRIMARY KEY, reference TEXT, of_import_id INTEGER);
            CREATE TABLE of_imports (id INTEGER PRIMARY KEY, of_numero TEXT, reference TEXT, format TEXT,
                qte_etiquettes REAL, metrage REAL);
            CREATE TABLE planning_of_links (planning_entry_id INTEGER, of_import_id INTEGER);
            CREATE TABLE production_data (id INTEGER PRIMARY KEY, operation_code TEXT, date_operation TEXT,
                quantite_traitee REAL, metrage_total_debut REAL, metrage_prevu REAL,
                metrage_total_fin REAL, metrage_reel REAL, est_annule INTEGER,
                planning_entry_id INTEGER, no_dossier TEXT);
            CREATE TABLE produit_documents (id INTEGER PRIMARY KEY, fichier TEXT, statut TEXT,
                of_import_id INTEGER, of_numero TEXT, ref_produit_norm TEXT);
            CREATE TABLE of_scan_lectures (document_id INTEGER PRIMARY KEY, lu_le TEXT, modele TEXT,
                valeurs TEXT, termine INTEGER, remarques TEXT, erreur TEXT);
        """)
        lignes = [  # of, ligne, produit, théorique, saisies, compteurs, scan
            (1161, 1, "1145/0049", 940000, 674000, (4178426, 4182109), 952000),
            (1173, 2, "1145/0050", 618000, 630000, (4182109, 4185929), 630000),
            (1174, 3, "1145/0051", 658000, 864000, (4186748, 4191452), 674000),
        ]
        for oid, l, ref, theo, qte, (d, f), scan in lignes:
            num = f"9932170 - L{l}"
            c.execute("INSERT INTO of_imports VALUES (?,?,?,?,?,?)", (oid, num, num, ref, theo, 0))
            c.execute("INSERT INTO planning_entries VALUES (?,?,?)", (oid, num, oid))
            c.execute("INSERT INTO production_data (operation_code, date_operation, metrage_total_debut, "
                      "planning_entry_id) VALUES ('01', '2026-07-21T05:00:00', ?, ?)", (d, oid))
            c.execute("INSERT INTO production_data (operation_code, date_operation, quantite_traitee, "
                      "metrage_total_fin, planning_entry_id) VALUES ('89', '2026-07-21T09:00:00', ?, ?, ?)",
                      (qte, f, oid))
            c.execute("INSERT INTO produit_documents VALUES (?,?,?,?,?,?)",
                      (oid, f"{num}.pdf", "ok", oid, "9932170", ref))
            c.execute("INSERT INTO of_scan_lectures VALUES (?,?,?,?,?,?,?)",
                      (oid, "2026-12-12", "m", json.dumps({"consommation_quantite": str(scan)}), 0, "", ""))
        self.c = c

    def test_l1_saisies_au_scan_de_la_l3(self):
        from app.services.of_retour_propose import saisies_croisees
        r = saisies_croisees(self.c, 1161)
        sens = {x["sens"]: x for x in r}
        self.assertEqual(sens["ici"]["of_id"], 1174)
        self.assertEqual(sens["ici"]["saisies"], 674000)
        self.assertEqual(sens["ailleurs"]["of_id"], 1174)
        self.assertEqual(sens["ailleurs"]["saisies"], 864000)

    def test_l3_production_sous_la_l1(self):
        from app.services.of_retour_propose import saisies_croisees
        r = saisies_croisees(self.c, 1174)
        self.assertEqual([x["of_id"] for x in r if x["sens"] == "ailleurs"], [1161])

    def test_l2_juste_ne_dit_rien(self):
        from app.services.of_retour_propose import saisies_croisees
        self.assertEqual(saisies_croisees(self.c, 1173), [])


if __name__ == "__main__":
    unittest.main()
