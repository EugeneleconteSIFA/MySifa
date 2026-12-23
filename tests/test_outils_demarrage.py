"""
Plaque confirmée au démarrage du dossier.

Ce que chaque bloc protège, posé le 22/10/2026 :

1. **La migration marque la plaque « au démarrage »** et crée la table qui
   relie la saisie 01 à l'outil monté.
2. **La plaque proposée est celle de la fiche du dossier**, retrouvée par le
   créneau du planning ; une fiche qui prévoit deux plaques en propose deux, et
   un outil « Sheeter » n'est pas une plaque.
3. **Confirmer enregistre la plaque**, conforme à la fiche, et l'écrit dans le
   commentaire de la saisie. **Changer enregistre l'écart** : la plaque montée
   et celle de la fiche, et la phrase lisible le dit.
4. **Un numéro inconnu du référentiel est créé au passage** — « à valider »
   s'il a été tapé au poste, pas s'il vient de la fiche.
5. **La plaque confirmée devient la plaque en place sur la machine** : le
   dossier suivant la propose quand sa fiche ne dit rien, et le formulaire de
   changement d'outil la pré-remplit comme plaque démontée.
6. **Jamais bloquant** : un choix invalide ou une nature inconnue n'empêche pas
   le dossier de démarrer, et rien n'est écrit pour une autre saisie que la 01.
7. **Le cliché se confirme aussi, et admet « pas de cliché »** (12/12/2026) :
   la réponse est gardée, elle démonte le cliché en place, elle se lit dans
   le commentaire ; la plaque, elle, ne l'admet pas.
8. **L'OF relié au dossier prescrit avant la fiche** (13/12/2026) : sa plaque
   est proposée, et l'écart se mesure et se lit contre lui (« OF : … »).
9. **Sans OF ni fiche, le dernier passage du produit** est proposé, sans
   écart mesuré : ce n'est pas une prescription.
10. **Un outil en place se signale HS à tout moment** (23/12/2026), cliché
   compris : motif obligatoire, email avec machine et dossier, jamais deux
   fois ; le poste le montre ensuite HS quand il le propose.

Lancer : python3 tests/test_outils_demarrage.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_tmp = tempfile.mkdtemp(prefix="mysifa_outil_demarrage_")
os.environ["DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["ERP_MIRROR_DB"] = os.path.join(_tmp, "erp_mirror.db")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MACHINE_ID = 90201
MACHINE_NOM = "Test Demarrage 1"
USER = {"id": 1, "nom": "Testeur", "email": "test@local", "role": "direction"}


def _client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers.fabrication import router as fab_router
    from app.routers.outils import router as outils_router

    app = FastAPI()
    app.include_router(fab_router)
    app.include_router(outils_router)
    return TestClient(app, raise_server_exceptions=True)


def _fiche(conn, reference, ref_norm, outils):
    cols = ["reference", "ref_produit_norm", "valide"]
    vals = [reference, ref_norm, 0]
    for i, (forme, numero) in enumerate(outils, start=1):
        cols += [f"outil{i}_forme", f"outil{i}_numero_sifa"]
        vals += [forme, numero]
    conn.execute(
        f"INSERT INTO fiches_techniques ({', '.join(cols)}) VALUES ({', '.join('?' * len(vals))})",
        vals,
    )


def _creneau(conn, reference, ref_produit):
    conn.execute(
        """INSERT INTO planning_entries
           (machine_id, position, reference, duree_heures, statut, created_at, updated_at,
            ref_produit, ref_produit_norm)
           VALUES (?, 1, ?, 1, 'attente', '2026-10-22T00:00:00', '2026-10-22T00:00:00', ?, ?)""",
        (MACHINE_ID, reference, ref_produit, ref_produit),
    )


class TestOutilsDemarrage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import database  # noqa: F401 — le shim d'abord (CLAUDE.md)
        from database import get_db

        with get_db() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO machines (id, nom, code, actif, dernier_metrage) "
                "VALUES (?,?,?,1,NULL)",
                (MACHINE_ID, MACHINE_NOM, "TD1"),
            )
            _fiche(conn, "901/0001", "901/0001", [("Plaque", "D-1001")])
            _fiche(conn, "901/0002", "901/0002",
                   [("Plaque", "D-2001"), ("Spéciale", "D-2002"), ("Sheeter", "D-2003")])
            _fiche(conn, "901/0003", "901/0003", [("Sheeter", "D-3001")])
            _creneau(conn, "DOS-A", "901/0001")
            _creneau(conn, "DOS-B", "901/0002")
            _creneau(conn, "DOS-C", "901/0003")
            # 8. OF relié qui porte une autre plaque que la fiche 901/0001.
            of_id = conn.execute(
                "INSERT INTO of_imports (of_numero, reference, outil_1_forme, outil_1_numero) "
                "VALUES ('OF-D', '901/0001', 'Plaque', 'D-OF1')").lastrowid
            _creneau(conn, "DOS-D", "901/0001")
            conn.execute("UPDATE planning_entries SET of_import_id=? WHERE reference='DOS-D'", (of_id,))
            # 9. Produit sans fiche, passé une première fois.
            _creneau(conn, "DOS-E", "901/0009")
            _creneau(conn, "DOS-F", "901/0009")
            conn.commit()
        cls.client = _client()

    def setUp(self):
        self.patchs = [
            patch("app.routers.fabrication.get_current_user", return_value=dict(USER)),
            patch("app.routers.fabrication.is_admin", return_value=True),
            patch("app.routers.outils.get_current_user", return_value=dict(USER)),
            patch("app.routers.outils.is_admin", return_value=True),
        ]
        for p in self.patchs:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patchs])
        from database import get_db

        with get_db() as conn:
            conn.execute("UPDATE machines SET dernier_metrage=NULL WHERE id=?", (MACHINE_ID,))
            conn.execute("DELETE FROM production_data WHERE machine=?", (MACHINE_NOM,))
            conn.execute("DELETE FROM outils_demarrage")
            conn.commit()

    # ── helpers ──────────────────────────────────────────────────────────
    @staticmethod
    def _nature(d, cle):
        return next(n for n in d["natures"] if n["type_cle"] == cle)

    def _contexte(self, dossier):
        r = self.client.get(
            f"/api/fabrication/outils/demarrage?no_dossier={dossier}&machine_id={MACHINE_ID}"
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def _demarrer(self, dossier, outils=None, compteur=1000):
        corps = {"operation": "01 - Début de production", "machine_id": MACHINE_ID,
                 "no_dossier": dossier, "metrage_debut": compteur}
        if outils is not None:
            corps["outils_demarrage"] = outils
        r = self.client.post("/api/fabrication/saisie", json=corps)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    @staticmethod
    def _lignes(saisie_id):
        from database import get_db

        with get_db() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM outils_demarrage WHERE saisie_id=? ORDER BY rang", (saisie_id,)
            )]

    @staticmethod
    def _commentaire(saisie_id):
        from database import get_db

        with get_db() as conn:
            return conn.execute(
                "SELECT commentaire FROM production_data WHERE id=?", (saisie_id,)
            ).fetchone()[0]

    # ── 1. Migration ─────────────────────────────────────────────────────
    def test_1_migration(self):
        from database import get_db

        with get_db() as conn:
            marques = [r[0] for r in conn.execute(
                "SELECT cle FROM outil_types WHERE au_demarrage = 1"
            )]
            self.assertEqual(sorted(marques), ["cliche", "plaque"])
            cols = {r[1] for r in conn.execute("PRAGMA table_info(outils_demarrage)")}
            self.assertLessEqual(
                {"saisie_id", "type_cle", "rang", "outil_id", "numero_prevu", "conforme"}, cols
            )

    # ── 2. Proposition ───────────────────────────────────────────────────
    def test_2_proposition_depuis_la_fiche(self):
        d = self._contexte("DOS-A")
        self.assertEqual(d["fiche"]["reference"], "901/0001")
        nature = self._nature(d, "plaque")
        self.assertEqual(nature["type_cle"], "plaque")
        (ligne,) = nature["lignes"]
        self.assertEqual(ligne["prevu"]["numero"], "D-1001")
        self.assertEqual(ligne["prevu"]["origine"], "fiche")

        d = self._contexte("DOS-B")
        numeros = [l["prevu"]["numero"] for l in self._nature(d, "plaque")["lignes"]]
        self.assertEqual(numeros, ["D-2001", "D-2002"])  # le Sheeter n'est pas une plaque

        d = self._contexte("DOS-C")
        self.assertEqual(self._nature(d, "plaque")["lignes"], [{"rang": 1, "prevu": None}])

    # ── 3. Confirmer / changer ───────────────────────────────────────────
    def test_3_confirmer_puis_changer(self):
        r = self._demarrer("DOS-A", [{"type": "plaque", "rang": 1,
                                      "numero": "D-1001", "origine": "fiche"}])
        self.assertEqual(r["outils_demarrage"][0]["conforme"], 1)
        (l,) = self._lignes(r["id"])
        self.assertEqual((l["numero_prevu"], l["conforme"]), ("D-1001", 1))
        self.assertEqual(self._commentaire(r["id"]), "Plaque D-1001")

        r = self._demarrer("DOS-A", [{"type": "plaque", "rang": 1,
                                      "numero": "D-9999", "origine": "poste"}], compteur=2000)
        (l,) = self._lignes(r["id"])
        self.assertEqual((l["numero_prevu"], l["conforme"]), ("D-1001", 0))
        self.assertEqual(self._commentaire(r["id"]), "Plaque D-9999 (fiche : D-1001)")

    # ── 4. Création au passage ───────────────────────────────────────────
    def test_4_numero_inconnu_cree(self):
        from database import get_db
        from app.services import outils as ref

        self._demarrer("DOS-A", [{"type": "plaque", "rang": 1, "numero": "D-1001", "origine": "fiche"}])
        self._demarrer("DOS-A", [{"type": "plaque", "rang": 1, "numero": "D-POSTE", "origine": "poste"}],
                       compteur=2000)
        with get_db() as conn:
            self.assertFalse(ref.trouver_par_numero(conn, "plaque", "D-1001")["a_valider"])
            self.assertTrue(ref.trouver_par_numero(conn, "plaque", "D-POSTE")["a_valider"])

    # ── 5. Plaque en place ───────────────────────────────────────────────
    def test_5_devient_la_plaque_en_place(self):
        self._demarrer("DOS-A", [{"type": "plaque", "rang": 1, "numero": "D-1001", "origine": "fiche"}])
        d = self._contexte("DOS-C")
        self.assertEqual(self._nature(d, "plaque")["en_place"]["numero"], "D-1001")

        clic = self.client.post("/api/fabrication/saisie", json={
            "operation": "60 - Changement Plaque", "machine_id": MACHINE_ID})
        self.assertEqual(clic.json()["outil_requis"]["outil_actuel"]["numero"], "D-1001")

    # ── 6. Jamais bloquant ───────────────────────────────────────────────
    def test_6_jamais_bloquant(self):
        r = self._demarrer("DOS-A", [{"type": "inconnu", "numero": "X"},
                                     {"type": "plaque", "outil_id": 999999},
                                     "pas un objet"])
        self.assertTrue(r["success"])
        self.assertNotIn("outils_demarrage", r)
        self.assertEqual(self._lignes(r["id"]), [])

        clic = self.client.post("/api/fabrication/saisie", json={
            "operation": "03 - Production", "machine_id": MACHINE_ID, "no_dossier": "DOS-A",
            "outils_demarrage": [{"type": "plaque", "numero": "D-1001", "origine": "fiche"}]})
        self.assertEqual(clic.status_code, 200, clic.text)
        self.assertEqual(self._lignes(clic.json()["id"]), [])

    # ── 7. Cliché et « pas de cliché » ───────────────────────────────────
    def test_7_cliche_et_pas_de_cliche(self):
        d = self._contexte("DOS-A")
        cliche = self._nature(d, "cliche")
        self.assertTrue(cliche["sans_outil_admis"])
        self.assertFalse(self._nature(d, "plaque")["sans_outil_admis"])

        r = self._demarrer("DOS-A", [{"type": "cliche", "rang": 1,
                                      "numero": "601/0162", "origine": "poste"}])
        self.assertEqual(self._commentaire(r["id"]), "Cliché 601/0162")
        d = self._contexte("DOS-A")
        self.assertEqual(self._nature(d, "cliche")["en_place"]["numero"], "601/0162")

        r = self._demarrer("DOS-A", [{"type": "cliche", "rang": 1, "aucun": True},
                                     {"type": "plaque", "rang": 1, "aucun": True}],
                           compteur=2000)
        (l,) = self._lignes(r["id"])
        self.assertEqual((l["type_cle"], l["outil_id"], l["sans_outil"]), ("cliche", None, 1))
        self.assertEqual(self._commentaire(r["id"]), "Pas de cliché")
        self.assertTrue(r["outils_demarrage"][0]["aucun"])
        d = self._contexte("DOS-A")
        self.assertIsNone(self._nature(d, "cliche")["en_place"])


    # ── 8. L'OF prescrit avant la fiche ──────────────────────────────────
    def test_8_plaque_de_l_of(self):
        plaque = self._nature(self._contexte("DOS-D"), "plaque")
        self.assertEqual(plaque["source"], "of")
        self.assertEqual([l["prevu"]["numero"] for l in plaque["lignes"]], ["D-OF1"])
        self.assertEqual(self._nature(self._contexte("DOS-A"), "plaque")["source"], "fiche")

        r = self._demarrer("DOS-D", [{"type": "plaque", "rang": 1, "numero": "D-1001", "origine": "fiche"}])
        (l,) = self._lignes(r["id"])
        self.assertEqual((l["numero_prevu"], l["conforme"]), ("D-OF1", 0))
        self.assertEqual(self._commentaire(r["id"]), "Plaque D-1001 (OF : D-OF1)")

    # ── 9. Dernier passage du produit ────────────────────────────────────
    def test_9_dernier_passage_du_produit(self):
        plaque = self._nature(self._contexte("DOS-F"), "plaque")
        self.assertIsNone(plaque["source"])
        self.assertIsNone(plaque["derniere_production"])

        self._demarrer("DOS-E", [{"type": "plaque", "rang": 1, "numero": "D-HIST", "origine": "poste"}])
        self._demarrer("DOS-A", [{"type": "plaque", "rang": 1, "numero": "D-1001", "origine": "fiche"}],
                       compteur=2000)
        plaque = self._nature(self._contexte("DOS-F"), "plaque")
        self.assertEqual(plaque["derniere_production"]["outil"]["numero"], "D-HIST")
        self.assertEqual(plaque["derniere_production"]["dossier"], "DOS-E")
        self.assertEqual(plaque["en_place"]["numero"], "D-1001")
        self.assertEqual(plaque["lignes"], [{"rang": 1, "prevu": None}])

        r = self._demarrer("DOS-F", [{"type": "plaque", "rang": 1, "numero": "D-1001", "origine": "fiche"}],
                           compteur=3000)
        (l,) = self._lignes(r["id"])
        self.assertIsNone(l["conforme"])

    # ── 10. Signaler HS un outil en place ────────────────────────────────
    def test_10_signaler_hs_en_place(self):
        self._demarrer("DOS-B", [
            {"type": "plaque", "rang": 1, "numero": "D-HS1", "origine": "fiche"},
            {"type": "plaque", "rang": 2, "numero": "D-HS2", "origine": "fiche"},
            {"type": "cliche", "rang": 1, "numero": "332/0002", "origine": "rvgi"}])
        url = f"/api/fabrication/outils/en-place?machine_id={MACHINE_ID}"
        d = self.client.get(url).json()
        self.assertEqual(d["dossier"], "DOS-B")
        self.assertEqual({o["numero"] for o in d["outils"]}, {"D-HS1", "D-HS2", "332/0002"})
        cliche = next(o for o in d["outils"] if o["type_cle"] == "cliche")
        self.assertIsNone(cliche["hs"])

        corps = {"outil_id": cliche["id"], "machine_id": MACHINE_ID}
        envoyer = lambda c: self.client.post("/api/fabrication/outils/hs", json=c)  # noqa: E731
        with patch("app.services.outils_hs_email.prevenir") as email:
            self.assertEqual(envoyer(corps).status_code, 400)
            self.assertEqual(envoyer({**corps, "outil_id": 999999, "motif": "x"}).status_code, 409)
            email.assert_not_called()
            r = envoyer({**corps, "motif": "Tapis noir usé"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(envoyer({**corps, "motif": "encore"}).status_code, 409)
            email.assert_called_once()
            champs = email.call_args.kwargs
        self.assertEqual((champs["type_cle"], champs["numero"], champs["machine"], champs["dossier"]),
                         ("cliche", "332/0002", MACHINE_NOM, "DOS-B"))

        cliche = next(o for o in self.client.get(url).json()["outils"] if o["type_cle"] == "cliche")
        self.assertEqual(cliche["hs"]["motif"], "Tapis noir usé")
        self.assertEqual(self._nature(self._contexte("DOS-A"), "cliche")["en_place"]["hs"]["motif"], "Tapis noir usé")
        trouve = self.client.get("/api/fabrication/outils/recherche?type=cliche&q=332/0002").json()["resultats"][0]
        self.assertTrue(trouve["hs"])
        # La fiche de l'outil dit où, et que ce n'était pas au démontage.
        constats = self.client.get(f"/api/prod/outils/{cliche['id']}/historique").json()
        self.assertIn('"production"', __import__("json").dumps(constats))

    def test_11_signaler_hs_un_autre_outil(self):
        from database import get_db
        from app.services import outils as ref
        with get_db() as conn:
            ref.creer_outil(conn, type_cle="cliche", numero="700/0001")
            conn.commit()
        envoyer = lambda **c: self.client.post(  # noqa: E731
            "/api/fabrication/outils/hs", json={"machine_id": MACHINE_ID, "motif": "usé", **c})
        with patch("app.services.outils_hs_email.prevenir") as email:
            self.assertEqual(envoyer(type="cliche", numero="INVENTE-1").status_code, 404)
            self.assertEqual(envoyer(type="contre_partie", numero="700/0001").status_code, 404)
            email.assert_not_called()
            r = envoyer(type="cliche", numero="700/0001")
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(envoyer(type="cliche", numero="700/0001").status_code, 409)
            champs = email.call_args.kwargs
        # Pas en place : ni machine ni dossier, ils seraient faux.
        self.assertEqual((champs["numero"], champs["machine"], champs["dossier"]), ("700/0001", None, None))
        with get_db() as conn:
            self.assertIsNone(ref.trouver_par_numero(conn, "cliche", "INVENTE-1"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
