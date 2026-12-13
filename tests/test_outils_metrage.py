"""
Métrage des plaques : le compteur machine suivi en continu.

Ce que chaque cas protège (07/12/2026) :

1. **Les mètres vont à la plaque en place** entre deux relevés, et une fiche à
   deux plaques les donne en entier à chacune.
2. **Sans confirmation, la fiche technique décide**, marquée « fiche » ; un
   redémarrage du même dossier garde la plaque déjà en place.
3. **Un changement de plaque coupe au compteur du changement.** Sans plaque
   montée connue, la suite va en « plaque inconnue ».
4. **Un compteur recopié ne perd pas ses mètres** : ils réapparaissent au
   relevé suivant, comptés entre deux dossiers.
5. **Un relevé faux isolé est ignoré** sans perdre les mètres autour ; un saut
   impossible est écarté et listé avec la plaque concernée.
6. **La date de début des données** est celle du premier écart attribué à un
   outil.
7. **Les autres natures posées par SaisieProd** (contre-parties, clichés…)
   se mesurent par leurs changements : un nouveau dossier ne les démonte
   pas ; un cliché inconnu au démontage s'ajoute aux autres.
8. **Le journal des poses** porte le métrage total de l'outil, le même
   chiffre que la liste et la fiche, et regroupe en un passage les
   redémarrages d'une plaque restée en place.
9. **Les clichés ont la page des plaques** : seuil, jauge, journal, HS depuis
   la fiche et depuis le changement saisi.
10. **« Pas de cliché » au démarrage** arrête le cliché en place (passage
   fermé, plus en place, plus de mètres) sans compter le dossier en inconnu.

Lancer : python3 tests/test_outils_metrage.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_tmp = tempfile.mkdtemp(prefix="mysifa_metrage_test_")
os.environ["DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["ERP_MIRROR_DB"] = os.path.join(_tmp, "erp_mirror.db")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import database  # noqa: E402  (le shim d'abord, toujours)
from database import get_db  # noqa: E402
from app.services import outils as ref  # noqa: E402
from app.services import outils_metrage as om  # noqa: E402

M1, M2 = "Test Métrage 1", "Test Métrage 2"


def _saisie(conn, quand, machine, dossier, code, debut=None, fin=None, compteur=None,
            avant=None, apres=None):
    cur = conn.execute(
        """INSERT INTO production_data
           (date_operation, machine, no_dossier, operation_code, operation, operateur,
            metrage_total_debut, metrage_total_fin, metrage_compteur,
            outil_avant_id, outil_apres_id, est_annule, data)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,0,'{}')""",
        (f"2026-11-02T{quand}:00", machine, dossier, code, f"Op {code}", "Testeur",
         debut, fin, compteur, avant, apres),
    )
    return cur.lastrowid


def _confirmer(conn, saisie_id, rang, outil_id, machine, dossier):
    conn.execute(
        """INSERT INTO outils_demarrage (saisie_id, type_cle, rang, outil_id, machine,
           no_dossier, date_operation, created_at)
           VALUES (?, 'plaque', ?, ?, ?, ?, '2026-11-02T08:00:00', '2026-11-02T08:00:00')""",
        (saisie_id, rang, outil_id, machine, dossier),
    )


def _fiche(conn, dossier, machine, *a, **k):
    # Seul D2 a une fiche ; elle prévoit la plaque B1.
    return {"id": 1, "outil1_numero_sifa": "B1", "outil1_forme": "Plaque"} if dossier == "D2" else None


class TestMetragePlaques(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with get_db() as conn:
            ids = {n: ref.creer_outil(conn, type_cle="plaque", numero=n)["id"]
                   for n in ("A1", "A2", "B1", "C1")}
            # Machine 1
            s = _saisie(conn, "08:00", M1, "D1", "01", debut=1000)
            _confirmer(conn, s, 1, ids["A1"], M1, "D1")
            _confirmer(conn, s, 2, ids["A2"], M1, "D1")
            _saisie(conn, "09:00", M1, "D1", "89", fin=6000)
            _saisie(conn, "10:00", M1, "D2", "01", debut=6500)           # fiche : B1
            _saisie(conn, "10:30", M1, "D2", "60", compteur=8000, avant=ids["B1"], apres=ids["C1"])
            _saisie(conn, "11:00", M1, "D2", "89", fin=8000)             # compteur recopié
            _saisie(conn, "12:00", M1, "D2", "01", debut=12000)          # reprise : garde C1
            _saisie(conn, "12:30", M1, "D2", "89", fin=140000)           # chiffre en trop
            _saisie(conn, "13:00", M1, "D3", "01", debut=14500)          # ni confirmation ni fiche
            _saisie(conn, "14:00", M1, "D3", "89", fin=20000)
            s = _saisie(conn, "15:00", M1, "D4", "01", debut=20000)
            _confirmer(conn, s, 1, ids["A1"], M1, "D4")
            _saisie(conn, "15:01", M1, "D4", "89", fin=900000)           # saut impossible
            # Machine 2 : changement sans plaque montée connue
            s = _saisie(conn, "08:00", M2, "E1", "01", debut=100)
            _confirmer(conn, s, 1, ids["A1"], M2, "E1")
            _saisie(conn, "08:30", M2, "E1", "60", compteur=300)
            _saisie(conn, "09:00", M2, "E1", "89", fin=700)
            conn.commit()
            with patch("app.services.outils_demarrage.fiche_du_dossier", _fiche):
                cls.res = om._calculer(conn, "plaque")

    def outil(self, n):
        return self.res["par_outil"].get(n.lower())

    def test_1_plaques_confirmees_et_deux_plaques(self):
        self.assertEqual(self.outil("A2")["total"], 5500)
        self.assertEqual(self.outil("A2")["saisi"], 5500)
        # A1 : 5 000 sur D1 + 500 entre D1 et D2 (machine 1) + 200 sur E1 (machine 2)
        self.assertEqual(self.outil("A1")["total"], 5700)
        self.assertEqual(self.outil("A1")["nb_dossiers"], 2)

    def test_2_fiche_et_reprise(self):
        b1 = self.outil("B1")
        self.assertEqual((b1["total"], b1["fiche"], b1["saisi"]), (1500, 1500, 0))

    def test_3_changement(self):
        # C1 : 0 (8 000 → 8 000) + 4 000 retrouvés + 2 500 malgré le relevé faux
        c1 = self.outil("C1")
        self.assertEqual((c1["total"], c1["saisi"]), (6500, 6500))
        # Plaque inconnue : D3 (5 500) et la suite du changement de E1 (400)
        self.assertEqual(self.res["sans_plaque"]["metres"], 5900)
        self.assertEqual(self.res["sans_plaque"]["dossiers"], 2)

    def test_4_compteur_recopie_retrouve(self):
        segs = self.res["segments"]["c1"]
        d2 = [s for s in segs if s["dossier"] == "D2"][0]
        self.assertEqual(d2["metres"], 6500)
        self.assertEqual(d2["hors_dossier"], 4000)

    def test_5_releves_faux(self):
        self.assertEqual(len(self.res["ecartes"]), 1)
        e = self.res["ecartes"][0]
        self.assertEqual((e["dossier"], e["plaques"], e["metres"]), ("D4", ["A1"], 880000))
        self.assertIn("saut de compteur", e["raison"])
        detail = om.pour_outil(self.res, "A1")
        self.assertEqual(len(detail["ecartes_outil"]), 1)

    def test_6_debut_des_donnees(self):
        self.assertEqual(self.res["debut_donnees"], "2026-11-02T08:00:00")
        self.assertTrue(self.res["mesurable"])
        with get_db() as conn:
            # Une nature que SaisieProd ne pose jamais (aucun code de changement,
            # pas de confirmation au démarrage) n'a pas de métrage.
            self.assertFalse(om._calculer(conn, "sheeter")["mesurable"])
            self.assertTrue(om._calculer(conn, "contre_partie")["mesurable"])

    def test_7_saisie_corrigee_recalcule(self):
        """Corriger un compteur ne change ni le nombre de saisies ni le
        dernier id : le cache doit quand même le voir (constat v1, 07/12)."""
        with get_db() as conn, patch("app.services.outils_demarrage.fiche_du_dossier", _fiche):
            avant = om.calculer(conn, "plaque")["par_outil"]["a2"]["total"]
            rid = conn.execute("SELECT id FROM production_data WHERE no_dossier='D1' "
                               "AND operation_code='01'").fetchone()[0]
            conn.execute("UPDATE production_data SET metrage_total_debut = 2000 WHERE id = ?", (rid,))
            conn.commit()
            apres = om.calculer(conn, "plaque")["par_outil"]["a2"]["total"]
            conn.execute("UPDATE production_data SET metrage_total_debut = 1000 WHERE id = ?", (rid,))
            conn.commit()
        self.assertEqual((avant, apres), (5500, 4500))

    def test_8_un_faux_n_emporte_pas_son_voisin(self):
        """7 000 saisi à la fin de D1 (au lieu de 6 000) : lui seul est
        ignoré ; le démarrage de D2 à 6 500 reste, et D1 garde ses mètres."""
        with get_db() as conn, patch("app.services.outils_demarrage.fiche_du_dossier", _fiche):
            rid = conn.execute("SELECT id FROM production_data WHERE no_dossier='D1' "
                               "AND operation_code='89'").fetchone()[0]
            conn.execute("UPDATE production_data SET metrage_total_fin = 7000 WHERE id = ?", (rid,))
            conn.commit()
            res = om.calculer(conn, "plaque")["par_outil"]
            conn.execute("UPDATE production_data SET metrage_total_fin = 6000 WHERE id = ?", (rid,))
            conn.commit()
        self.assertEqual((res["a2"]["total"], res["b1"]["total"]), (5500, 1500))

    def test_9_journal_metrage_de_l_outil(self):
        """Journal des poses : chaque ligne porte le métrage total de l'outil,
        le même que la liste et la fiche (retour v1 du 08/12/2026)."""
        from app.services import outils_parc as op
        with get_db() as conn, patch("app.services.outils_demarrage.fiche_du_dossier", _fiche):
            lignes = op.derniers(conn, nature="plaque", machine=M1)["journal"]["lignes"]
        vu = [(l["date"][11:16], l["numero"], l["metres"], l["metrage"]["usure"]["depasse"], l["etat"]["cle"])
              for l in lignes]
        self.assertEqual(vu, [("15:00", "A1", 5700, False, "valide"),
                              ("10:30", "C1", 6500, False, "valide"),
                              ("08:00", "A2", 5500, False, "valide"),
                              ("08:00", "A1", 5700, False, "valide")])

    def test_10_journal_regroupe_les_redemarrages(self):
        """Une plaque reconfirmée à chaque redémarrage, puis sur le dossier
        suivant, reste UN passage dans le journal, avec ses dossiers ; une
        autre plaque ouvre un nouveau passage (retour v1 du 08/12/2026)."""
        from app.services import outils_parc as op
        m = "Test Passages"
        with get_db() as conn, patch("app.services.outils_demarrage.fiche_du_dossier", _fiche):
            p1 = ref.creer_outil(conn, type_cle="plaque", numero="P1")["id"]
            p2 = ref.creer_outil(conn, type_cle="plaque", numero="P2")["id"]
            for quand, dossier, debut, outil in (("16:00", "G1", 1000, p1), ("17:00", "G1", 2000, p1),
                                                 ("18:00", "G2", 3000, p1), ("19:00", "G3", 4000, p2)):
                s_id = _saisie(conn, quand, m, dossier, "01", debut=debut)
                _confirmer(conn, s_id, 1, outil, m, dossier)
            _saisie(conn, "20:00", m, "G3", "89", fin=5000)
            conn.commit()
            lignes = op.derniers(conn, nature="plaque", machine=m)["journal"]["lignes"]
            conn.execute("DELETE FROM outils_demarrage WHERE machine = ?", (m,))
            conn.execute("DELETE FROM production_data WHERE machine = ?", (m,))
            conn.commit()
        vu = [(l["numero"], l["date"][11:16], (l["fin"] or "")[11:16], l["dossiers"], l["nb_poses"])
              for l in lignes]
        self.assertEqual(vu, [("P2", "19:00", "", ["G3"], 1),
                              ("P1", "16:00", "19:00", ["G1", "G2"], 3)])

class TestMetrageAutresNatures(unittest.TestCase):
    """Contre-partie (un outil par machine) et cliché (plusieurs) : mesurés
    par leurs seuls changements, sans fiche."""

    @classmethod
    def setUpClass(cls):
        with get_db() as conn:
            ids = {n: ref.creer_outil(conn, type_cle=t, numero=n)["id"]
                   for t, n in (("contre_partie", "CP1"), ("contre_partie", "CP2"),
                                ("cliche", "K1"), ("cliche", "K2"), ("cliche", "K3"))}
            m = "Test Autres natures"
            _saisie(conn, "06:00", m, "F1", "01", debut=50000)              # rien de connu
            _saisie(conn, "06:10", m, "F1", "59", compteur=50100, avant=None, apres=ids["CP1"])
            _saisie(conn, "06:20", m, "F1", "75", compteur=50200, avant=ids["K3"], apres=ids["K1"])
            _saisie(conn, "06:30", m, "F1", "75", compteur=50300, avant=ids["K3"], apres=ids["K2"])
            _saisie(conn, "07:00", m, "F1", "89", fin=51000)
            _saisie(conn, "08:00", m, "F2", "01", debut=51000)              # garde CP1, K1, K2
            _saisie(conn, "08:30", m, "F2", "59", compteur=52000, avant=ids["CP1"], apres=ids["CP2"])
            _saisie(conn, "09:00", m, "F2", "89", fin=53000)
            conn.commit()
            cls.cp = om._calculer(conn, "contre_partie")
            cls.k = om._calculer(conn, "cliche")
            # Machine propre à ce cas : retirée, pour ne pas peser sur les
            # « sans plaque » de l'autre classe.
            conn.execute("DELETE FROM production_data WHERE machine = ?", (m,))
            conn.commit()

    def test_contre_partie_suit_les_changements(self):
        tot = {k: v["total"] for k, v in self.cp["par_outil"].items()}
        self.assertEqual(tot, {"cp1": 1900, "cp2": 1000})
        self.assertEqual(self.cp["debut_donnees"], "2026-11-02T06:10:00")

    def test_cliches_s_ajoutent(self):
        tot = {k: v["total"] for k, v in self.k["par_outil"].items()}
        # K1 dès 50 200, K2 dès 50 300, jusqu'à 53 000 : un nouveau dossier ne les démonte pas.
        self.assertEqual(tot, {"k1": 2800, "k2": 2700})
        self.assertEqual(len(self.k["intervalles"]["k2"]), 3)


class TestPasDeCliche(unittest.TestCase):
    """« Pas de cliché » confirmé au démarrage (13/12/2026) : le cliché d'avant
    ne tourne plus — son passage se ferme, il n'est plus en place, ses mètres
    s'arrêtent — et les mètres du dossier ne sont pas « sans outil connu »."""

    def test_pas_de_cliche_arrete_le_cliche_en_place(self):
        from app.services import outils_parc as op
        m = "Test Pas de cliche"
        with get_db() as conn:
          try:
            k = ref.creer_outil(conn, type_cle="cliche", numero="KP1")["id"]
            _saisie(conn, "14:00", m, "P1", "01", debut=80000)
            _saisie(conn, "14:10", m, "P1", "75", compteur=80100, avant=None, apres=k)
            _saisie(conn, "15:00", m, "P1", "89", fin=80300)
            s = _saisie(conn, "16:00", m, "P2", "01", debut=80300)
            conn.execute(
                """INSERT INTO outils_demarrage (saisie_id, type_cle, rang, outil_id, sans_outil,
                   machine, no_dossier, date_operation, created_at)
                   VALUES (?, 'cliche', 1, NULL, 1, ?, 'P2', '2026-11-02T16:00:00',
                           '2026-11-02T16:00:00')""", (s, m))
            _saisie(conn, "17:00", m, "P2", "89", fin=81300)
            conn.commit()

            calc = om._calculer(conn, "cliche")
            der = op.derniers(conn, nature="cliche", machine=m)
            place = [p for p in der["en_place"] if p["machine"] == m][0]["lignes"][0]
            journal = der["journal"]["lignes"]
          finally:
            conn.execute("DELETE FROM production_data WHERE machine = ?", (m,))
            conn.commit()

        self.assertEqual(calc["par_outil"]["kp1"]["total"], 200)
        self.assertEqual(calc["sans_outil"]["metres"], 1000)
        self.assertEqual((place["etat"], place["dossier"]), ("aucun", "P2"))
        self.assertEqual([(l["numero"], l["fin"]) for l in journal],
                         [("KP1", "2026-11-02T16:00:00")])


class TestClichesCommeLesPlaques(unittest.TestCase):
    """Les clichés ont la page des plaques (demande du 11/12/2026) : seuil
    d'usure, jauge, journal des poses, signalement HS depuis la fiche et
    depuis le changement saisi. Rien n'est propre aux plaques dans ce
    parcours : ce test le garde."""

    def test_parcours_complet(self):
        from app.services import outils_parc as op
        from config import OUTIL_REMISE
        m = "Test Cliches"
        with get_db() as conn:
          try:
            k1 = ref.creer_outil(conn, type_cle="cliche", numero="KC1")["id"]
            k2 = ref.creer_outil(conn, type_cle="cliche", numero="KC2")["id"]
            ref.regler_seuil_usure(conn, "cliche", 1500)
            _saisie(conn, "10:00", m, "H1", "01", debut=70000)
            _saisie(conn, "10:10", m, "H1", "75", compteur=70100, avant=None, apres=k1)
            _saisie(conn, "10:20", m, "H1", "75", compteur=70200, avant=None, apres=k2)
            _saisie(conn, "11:00", m, "H1", "89", fin=71000)
            _saisie(conn, "12:00", m, "H2", "01", debut=71000)
            s_id = _saisie(conn, "12:30", m, "H2", "75", compteur=71500, avant=k2, apres=None)
            # Le cliché démonté est signalé HS au changement (SaisieProd).
            self.assertTrue(op.signaler_hs(conn, outil_id=k2, motif="Fendu", qui="Testeur",
                                           saisie_id=s_id))
            _saisie(conn, "13:00", m, "H2", "89", fin=72000)
            conn.commit()

            parc = {o["numero"]: o for o in op.parc(conn, "cliche")["outils"]}
            journal = op.derniers(conn, nature="cliche", machine=m)["journal"]["lignes"]

            # HS depuis la fiche MyProd, puis remise en service.
            op.constater(conn, type_cle="cliche", numero="KC1", etat="hs",
                         commentaire="Usé", qui="Testeur")
            etat_k1 = {o["numero"]: o for o in op.parc(conn, "cliche")["outils"]}["KC1"]["etat"]["cle"]
            op.constater(conn, type_cle="cliche", numero="KC1", etat=OUTIL_REMISE[0],
                         commentaire=None, qui="Testeur")
            apres_remise = {o["numero"]: o for o in op.parc(conn, "cliche")["outils"]}["KC1"]

          finally:
            # Machine propre à ce cas : retirée, pour ne pas peser sur les
            # autres classes (qui calculent toutes les machines).
            conn.rollback()
            ref.regler_seuil_usure(conn, "cliche", None)
            conn.execute("DELETE FROM production_data WHERE machine = ?", (m,))
            conn.commit()

        # Métrage, jauge : KC1 en place de 70 100 à 72 000, KC2 de 70 200 à 71 500.
        self.assertEqual(parc["KC1"]["metrage"]["total"], 1900)
        self.assertTrue(parc["KC1"]["metrage"]["usure"]["depasse"])
        self.assertEqual(parc["KC2"]["metrage"]["total"], 1300)
        self.assertFalse(parc["KC2"]["metrage"]["usure"]["depasse"])
        self.assertEqual(parc["KC2"]["etat"]["cle"], "hs")
        # Journal : un passage par cliché, les deux ouverts ensemble.
        vu = {l["numero"]: ((l["fin"] or "")[11:16], l["dossiers"], l["metres"]) for l in journal}
        self.assertEqual(vu, {"KC1": ("", ["H1", "H2"], 1900),
                              "KC2": ("12:30", ["H1", "H2"], 1300)})
        self.assertEqual(etat_k1, "hs")
        self.assertNotEqual(apres_remise["etat"]["cle"], "hs")
        self.assertEqual(apres_remise["metrage"]["usure"]["metres"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
