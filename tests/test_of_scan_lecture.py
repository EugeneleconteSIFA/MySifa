"""Retour de prod lu sur le scan de l'OF (11/12/2026).

python3 tests/test_of_scan_lecture.py
"""
import importlib.util
import os
import sqlite3
import sys
import tempfile
import types
import unittest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from app.services import of_scan_lecture as L  # noqa: E402


def _migration():
    chemin = os.path.join(RACINE, "app", "core", "migrations", "2026_12_11_of_scan_lectures.py")
    spec = importlib.util.spec_from_file_location("of_scan_lectures", chemin)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestChiffres(unittest.TestCase):
    def test_formes_manuscrites(self):
        # Relevés sur les scans de juin-juillet 2026.
        self.assertEqual(L._chiffres("34 020 000"), "34020000")
        self.assertEqual(L._chiffres("17 010,00"), "17010")
        self.assertEqual(L._chiffres("28334"), "28334")
        self.assertIsNone(L._chiffres("?"))
        self.assertIsNone(L._chiffres("X"))
        self.assertIsNone(L._chiffres(None))


class TestLecture(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "scan.pdf"), "wb") as fh:
            fh.write(b"%PDF-1.4 faux")
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript("""
            CREATE TABLE of_imports (id INTEGER PRIMARY KEY, of_numero TEXT, reference TEXT, format TEXT);
            CREATE TABLE produit_documents (id INTEGER PRIMARY KEY, of_import_id INTEGER,
                of_numero TEXT, fichier TEXT, statut TEXT, ref_produit_norm TEXT);
            INSERT INTO of_imports (id, of_numero) VALUES (7, '9931997');
            INSERT INTO produit_documents VALUES (315, NULL, '9931997', 'scan.pdf', 'rattache', NULL);
            INSERT INTO produit_documents VALUES (316, 7, NULL, 'autre.pdf', 'ecarte', NULL);
        """)
        _migration().appliquer(c)
        _migration().appliquer(c)  # rejouable
        self.c = c
        self.appels = 0

        def faux(contenu, modele):
            self.appels += 1
            return {"consommation_quantite": "34 020 000", "consommation_quantite_bobines": "17 010,00",
                    "consommation_metrage_necessaire": "28334", "consommation_cartons": "1134",
                    "consommation_autre_carton": None, "consommation_mandrins": None,
                    "consommation_tubes": "?", "termine_coche": False, "remarques": "Tubes : ?"}, None
        self._orig = L._appeler_modele
        L._appeler_modele = faux
        # Le dossier des scans et la lecture de fichier, sans FastAPI.
        sys.modules["app.routers.produits_memoire"] = types.SimpleNamespace(SCAN_UPLOAD_DIR=self.dir)

    def tearDown(self):
        L._appeler_modele = self._orig
        sys.modules.pop("app.routers.produits_memoire", None)

    def test_scan_9931997(self):
        r = L.lire_scan(self.c, 7)
        self.assertEqual(r["document_id"], 315)  # le scan écarté est ignoré
        self.assertEqual(r["valeurs"], {"consommation_quantite": "34020000",
                                        "consommation_quantite_bobines": "17010",
                                        "consommation_metrage_necessaire": "28334",
                                        "consommation_cartons": "1134"})
        self.assertIn("Tubes", r["remarques"])

    def test_une_lecture_par_scan(self):
        L.lire_scan(self.c, 7)
        L.lire_scan(self.c, 7)
        self.assertEqual(self.appels, 1)
        self.assertEqual(L.lecture_gardee(self.c, 315)["valeurs"]["consommation_cartons"], "1134")
        L.lire_scan(self.c, 7, forcer=True)
        self.assertEqual(self.appels, 2)

    def test_numero_contenu_dans_un_seul_of(self):
        # Scan « 9932171 », OF « 9932171 - 172 - 173 -174 » (11/12/2026).
        self.c.execute("INSERT INTO of_imports (id, of_numero) VALUES (9, '9932171 - 172 - 173 -174')")
        self.c.execute("INSERT INTO produit_documents VALUES (356, NULL, '9932171', 'scan.pdf', 'rattache', NULL)")
        self.assertEqual(L.scan_de_of(self.c, 9)["id"], 356)
        # Deux OF contiennent le numéro : aucun n'a le scan.
        self.c.execute("INSERT INTO of_imports (id, of_numero) VALUES (10, '9932171 - L2')")
        self.assertIsNone(L.scan_de_of(self.c, 9))
        self.assertIsNone(L.scan_de_of(self.c, 10))

    def test_un_of_par_ligne(self):
        # 9932170 : un OF par ligne, au même numéro ; les scans pointaient
        # tous l'OF de la L5 (12/12/2026).
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript("""
            CREATE TABLE of_imports (id INTEGER PRIMARY KEY, of_numero TEXT, reference TEXT, format TEXT);
            CREATE TABLE produit_documents (id INTEGER PRIMARY KEY, of_import_id INTEGER, of_numero TEXT,
                ref_produit_norm TEXT, fichier TEXT, fichier_origine TEXT, statut TEXT);
            INSERT INTO of_imports VALUES (1163, '9932170', '1145/0051', '70 x 70 mm');
            INSERT INTO of_imports VALUES (1165, '9932170', '1145/0053', '70 x 70 mm');
            INSERT INTO of_imports VALUES (1174, '9932170 - L3', '9932170 - L3', '1145/0051');
            INSERT INTO of_imports VALUES (1175, '9932170 - L5', '9932170 - L5', '1145/0053');
            INSERT INTO of_imports VALUES (1189, '9932171 - 172', '9932171 - 172', '1183/0037');
            INSERT INTO produit_documents VALUES (353, 1165, '9932170', '1145/0051',
                'x.pdf', '9932170 - L3 1145-0051.pdf', 'rattache');
            INSERT INTO produit_documents VALUES (355, 1165, '9932170', '1145/0053',
                'y.pdf', '9932170 - L5 1145-0053.pdf', 'rattache');
            INSERT INTO produit_documents VALUES (356, NULL, '9932171', '1183/0037',
                'z.pdf', '9932171 1183-0037.pdf', 'rattache');
        """)
        self.assertEqual(L.scan_de_of(c, 1165)["id"], 355)   # le 353 n'est pas de ce produit
        self.assertEqual(L.scan_de_of(c, 1163)["id"], 353)   # même numéro, même produit
        self.assertEqual(L.scan_de_of(c, 1189)["id"], 356)
        b = L.corriger_rattachements(c)
        self.assertEqual((b["examines"], b["rattaches"]), (1, 1))
        self.assertEqual(c.execute("SELECT of_import_id FROM produit_documents WHERE id=353").fetchone()[0], 1174)
        self.assertEqual(L.scan_de_of(c, 1174)["id"], 353)
        self.assertEqual(L.corriger_rattachements(c)["examines"], 0)  # rejouable

    def test_sans_scan(self):
        self.c.execute("INSERT INTO of_imports (id, of_numero) VALUES (8, 'Sans scan')")
        self.assertIn("Aucun scan", L.lire_scan(self.c, 8)["erreur"])


if __name__ == "__main__":
    unittest.main()
