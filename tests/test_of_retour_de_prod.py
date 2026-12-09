"""Retour de prod de l'OF (09/12/2026) : consommations et case « Terminé ».

python3 tests/test_of_retour_de_prod.py
"""
import importlib.util
import json
import os
import sqlite3
import sys
import unittest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)


def _migration():
    chemin = os.path.join(RACINE, "app", "core", "migrations", "2026_12_09_of_retour_de_prod.py")
    spec = importlib.util.spec_from_file_location("of_retour_de_prod", chemin)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestMigration(unittest.TestCase):
    def setUp(self):
        self.mig = _migration()
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("CREATE TABLE of_imports (id INTEGER PRIMARY KEY, of_numero TEXT, cases_libres TEXT)")
        # Marché 785 tel que saisi en prod le 09/12/2026, plus une case libre
        # qui n'est pas une consommation.
        self.conn.execute("INSERT INTO of_imports VALUES (1689, 'Marché 785', ?)", (json.dumps({
            "c485_88": "1134000", "c485_105": "540", "c482_145": "8200",
            "c485_236": "30", "c485_280": "22", "c12_34": "note"}),))
        self.conn.execute("INSERT INTO of_imports VALUES (2, 'Vide', NULL)")
        self.conn.execute("INSERT INTO of_imports VALUES (3, 'Autre', ?)", (json.dumps({"c12_34": "x"}),))
        self.conn.commit()

    def test_reprise(self):
        self.mig.appliquer(self.conn)
        r = self.conn.execute(
            "SELECT consommation_quantite, consommation_quantite_bobines, consommation_metrage_necessaire, "
            "consommation_cartons, consommation_tubes, consommation_mandrins, termine, cases_libres "
            "FROM of_imports WHERE id = 1689").fetchone()
        self.assertEqual(r[:6], ("1134000", "540", "8200", "30", "22", None))
        self.assertEqual(r[6], 0)
        self.assertEqual(json.loads(r[7]), {"c12_34": "note"})
        autre = self.conn.execute("SELECT cases_libres, termine FROM of_imports WHERE id = 3").fetchone()
        self.assertEqual(json.loads(autre[0]), {"c12_34": "x"})
        self.assertEqual(autre[1], 0)

    def test_rejouable(self):
        self.mig.appliquer(self.conn)
        self.mig.appliquer(self.conn)
        r = self.conn.execute("SELECT consommation_quantite FROM of_imports WHERE id = 1689").fetchone()
        self.assertEqual(r[0], "1134000")

    def test_cles_du_modele(self):
        # Chaque clé reprise est bien le coin d'un cadre de la colonne verte.
        with open(os.path.join(RACINE, "data", "of_modele_cadres.json"), encoding="utf-8") as f:
            cadres = json.load(f)["cadres"]
        cles = {"c%d_%d" % (round(k["x0"]), round(k["y0"])) for k in cadres}
        for cle in self.mig.CASES_LIBRES:
            self.assertIn(cle, cles)


class TestChamps(unittest.TestCase):
    def test_consommations_sur_la_feuille(self):
        # Chaque consommation imprimée a sa case sur la feuille de l'écran.
        src = open(os.path.join(RACINE, "app", "services", "of_pdf_generator.py"), encoding="utf-8").read()
        js = open(os.path.join(RACINE, "static", "mysifa_prod_core.js"), encoding="utf-8").read()
        for col in self.__class__.colonnes():
            self.assertIn('("%s",' % col, src)
            self.assertIn(col + ":'ofe-", js)

    @staticmethod
    def colonnes():
        mig = _migration()
        return [c for c, _t in mig.COLONNES if c.startswith("consommation_")]


if __name__ == "__main__":
    unittest.main(verbosity=2)
