"""
Valorisations de produits finis suspectes (app/services/pf_valo_alertes.py)
et rythme des tâches périodiques (app/services/stock_taches.py).

Cas d'origine, 1027/0001 : vendu à la PALETTE dans RVGI (1 240,65 €), tenu à
l'ÉTIQUETTE dans MyStock — le prix d'une palette appliqué au mille compte
135 000 étiquettes 167 000 €. Le contrôle doit le lever ; un produit dont
l'unité suit RVGI ne doit pas l'être.

Lancer : python3 tests/test_pf_valo_alertes.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="mysifa_pf_alertes_")
os.environ["DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["ERP_MIRROR_DB"] = os.path.join(_tmp, "erp_mirror.db")
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import database  # noqa: E402,F401 — le shim d'abord (CLAUDE.md)
from database import get_db  # noqa: E402
from app.routers import stock  # noqa: E402
from app.services import pf_prix_achat as ppa  # noqa: E402
from app.services import pf_valo_alertes as pva  # noqa: E402
from app.services import stock_taches  # noqa: E402


def _vente(pun, cua, lib, nombre):
    return {"pun": pun, "cua": cua, "ua_libelle": lib, "ua_nombre": nombre, "devise": "E", "numero": 1,
            "date": "2026-02-10", "fournisseur": "Client", "textes": ["", "", "", ""], "nature": "Commande"}


VENTES = {
    "TST/0001": _vente(1240.65, "P", "Palette", 1.0),   # palette, tenu à l'étiquette
    "TST/0002": _vente(9.19, "11", "Mille", 1000.0),     # au mille, tenu à l'étiquette : sain
    "TST/0003": _vente(1240.65, "P", "Palette", 1.0),   # palette, tenu en palettes : sain
    "TST/0004": _vente(9.19, "11", "Mille", 1000.0),     # au mille, prix stocké ×135
}


class ValoAlertes(unittest.TestCase):
    def setUp(self):
        self._v, self._f = ppa.ventes_brutes, ppa.factures_brutes
        ppa.ventes_brutes = lambda: VENTES
        ppa.factures_brutes = lambda: {}
        self._r = stock._pf_prix_achat.prix_rvgi
        stock._pf_prix_achat.prix_rvgi = lambda *a, **k: None
        self._cm = get_db()
        c = self.c = self._cm.__enter__()
        for t in ("mouvements_stock", "lots_stock", "stock_emplacements", "pf_valorisation"):
            c.execute(f"DELETE FROM {t}")
        c.execute("DELETE FROM produits")
        self.ids = {}
        for ref, unite, qte, prix in (("TST/0001", "étiquette", 135000, 1240.65),
                                      ("TST/0002", "étiquette", 135000, 9.19),
                                      ("TST/0003", "palettes", 1, 1240.65),
                                      ("TST/0004", "étiquette", 1000, 1240.65),
                                      ("TST/0005", "étiquette", 500, None)):
            pid = c.execute("INSERT INTO produits (reference, designation, unite, type, created_at, updated_at) "
                            "VALUES (?, 'Test', ?, 'fabrique', '2026-01-01', '2026-01-01')", (ref, unite)).lastrowid
            self.ids[ref] = pid
            c.execute("INSERT INTO stock_emplacements (produit_id, emplacement, quantite, updated_at) "
                      "VALUES (?, 'B141', ?, '2026-12-01')", (pid, qte))
            if prix:
                c.execute("INSERT INTO pf_valorisation (produit_id, prix_unitaire_ht, source_prix, updated_at) "
                          "VALUES (?, ?, 'ERP (2024+)', '2026-06-19T10:08:38')", (pid, prix))
        c.commit()

    def tearDown(self):
        ppa.ventes_brutes, ppa.factures_brutes = self._v, self._f
        stock._pf_prix_achat.prix_rvgi = self._r
        self._cm.__exit__(None, None, None)

    def test_detection(self):
        res = pva.detecter(self.c)
        par_ref = {a["reference"]: a for a in res["alertes"]}
        self.assertEqual(set(par_ref), {"TST/0001", "TST/0004"})
        self.assertEqual(par_ref["TST/0001"]["motif"], "unite")
        self.assertEqual(par_ref["TST/0004"]["motif"], "ecart")
        self.assertEqual([a["reference"] for a in res["sans_prix"]], ["TST/0005"])
        # Le plus gros écart en tête.
        self.assertEqual(res["alertes"][0]["reference"], "TST/0001")

    def test_email(self):
        mail = pva.construire_email(pva.detecter(self.c), "https://exemple.test")
        self.assertIn("2 valorisations", mail["sujet"])
        self.assertIn("/stock?produit=%d" % self.ids["TST/0001"], mail["html"])
        self.assertIn("Palette", mail["html"])


class Rythme(unittest.TestCase):
    def test_hebdomadaire(self):
        due = lambda now: stock_taches.est_due(self.c, "libelles", now, 0, 5, 7)  # noqa: E731
        self.c.execute("INSERT INTO stock_taches_passages (tache, passe_le, declencheur, reussi) "
                       "VALUES ('libelles', '2026-12-14T05:15:00', 'auto', 1)")
        self.c.commit()
        self.assertFalse(due(datetime(2026, 12, 20, 23, 0)))
        self.assertTrue(due(datetime(2026, 12, 21, 5, 0)))

    def setUp(self):
        self._cm = get_db()
        self.c = self._cm.__enter__()
        self.c.execute("DELETE FROM stock_taches_passages")
        self.c.commit()

    def tearDown(self):
        self._cm.__exit__(None, None, None)

    def _passage(self, quand, reussi=1):
        self.c.execute("INSERT INTO stock_taches_passages (tache, passe_le, declencheur, reussi) "
                       "VALUES ('valo_alertes', ?, 'auto', ?)", (quand, reussi))
        self.c.commit()

    def test_toutes_les_deux_semaines(self):
        lundi_7h30 = datetime(2026, 12, 14, 7, 30)
        dimanche = datetime(2026, 12, 13, 12, 0)
        due = lambda now: stock_taches.est_due(self.c, "valo_alertes", now, 0, 7, 14)  # noqa: E731
        self.assertTrue(due(lundi_7h30))                       # jamais passé
        self.assertFalse(due(datetime(2026, 12, 14, 6, 59)))   # avant l'heure
        self._passage("2026-12-14T07:15:00")
        self.assertFalse(due(datetime(2026, 12, 21, 7, 30)))   # une semaine après
        self.assertTrue(due(datetime(2026, 12, 28, 7, 30)))    # deux semaines après
        self.assertTrue(due(datetime(2026, 12, 29, 10, 0)))    # rattrapage le mardi
        self.assertFalse(due(dimanche.replace(day=27)))        # dimanche 27 : 13 j écoulés, pas le bon lundi
        self._passage("2026-12-29T10:00:00")                   # rattrapé le mardi…
        self.assertFalse(due(datetime(2027, 1, 4, 7, 30)))
        self.assertTrue(due(datetime(2027, 1, 11, 7, 30)))     # …le suivant reste le lundi 11

    def test_echecs_limites(self):
        now = datetime(2026, 12, 14, 9, 0)
        for _ in range(3):
            self._passage("2026-12-14T08:00:00", reussi=0)
        self.assertFalse(stock_taches.est_due(self.c, "valo_alertes", now, 0, 7, 14))


if __name__ == "__main__":
    unittest.main(verbosity=2)
