"""
Journal automatique de marche (app/services/machine_journal.py).

- la vitesse découpe la journée en production / arrêt ; les micro-arrêts
  restent dans la production, comptés à part ;
- après « Démarrer un dossier », tout ce qui précède la première marche
  stable est du calage ;
- mètres par segment d'après le compteur ; vitesse en marche (temps de
  marche seul) et vitesse effective (arrêts compris, calage exclu) ;
- la cause d'un arrêt vient de la saisie du conducteur, et une qualification
  donnée dans la vue En direct (code + commentaire) la remplace ;
- dossier en cours depuis son « Démarrer un dossier » ;
- arrivée, départ et dossier déclarés dans la vue : la plus récente
  information l'emporte sur la saisie ;
- rien n'est écrit dans la saisie de production ; routes réservées.

Lancer : python3 tests/test_machine_journal.py
"""
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="mysifa_machine_journal_")
os.environ["MACHINE_SIGNAUX_DB"] = os.path.join(_TMP, "hist.db")
os.environ["MACHINE_SIGNAUX_BRUTS_DB"] = os.path.join(_TMP, "bruts.db")

import _base_temporaire  # noqa: E402,F401  — base jetable, avant tout le reste

import sys  # noqa: E402
from datetime import datetime, timedelta  # noqa: E402
from pathlib import Path  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import database  # noqa: E402,F401  — migrations jouées sur la base jetable
from database import get_db  # noqa: E402
from app.services import machine_journal as mj  # noqa: E402
from app.services import machine_signaux as ms  # noqa: E402
from config import FUSEAU_HORAIRE  # noqa: E402

TZ = ZoneInfo(FUSEAU_HORAIRE)
HIER = (datetime.now(TZ) - timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
T0 = int(HIER.timestamp() * 1000)
JOUR = HIER.strftime("%Y-%m-%d")
V, CPT, LEV = "iVitesse", "rCompteurTotal", "iCoupesAuto"
OPERATEUR = "913 - Conducteur test"
_N = 0


def _ms(s):
    return T0 + int(s * 1000)


def _heure(s):
    return datetime.fromtimestamp(_ms(s) / 1000, TZ).strftime("%Y-%m-%dT%H:%M:%S")


def _source():
    global _N
    _N += 1
    with get_db() as conn:
        conn.execute("INSERT INTO machines (nom, code, actif) VALUES (?, ?, 1)",
                     (f"Machine journal {_N}", f"JRN{_N}"))
        conn.commit()
        m = conn.execute("SELECT id, nom FROM machines WHERE code = ?", (f"JRN{_N}",)).fetchone()
        sid = ms.creer_source(conn, m["id"], {"libelle": "Essai journal", "adresse": "opc.tcp://10.0.0.6:4840"})
        ms.declarer_variables(conn, sid, {V: 0, CPT: 0.0, LEV: 0})
        ids = {r["nom"]: r["id"] for r in conn.execute(
            "SELECT id, nom FROM machine_variables WHERE source_id = ?", (sid,))}
        ms.modifier_variable(conn, ids[V], {"role": "vitesse"})
        ms.modifier_variable(conn, ids[CPT], {"role": "compteur", "unite": "m"})
        ms.modifier_variable(conn, ids[LEV], {"role": "compteur", "unite": "levées"})
        return sid, m["nom"]


def _envoyer(sid, points):
    with get_db() as conn:
        ms.enregistrer_lot(conn, sid, [{"n": n, "t": _ms(s), "v": v} for s, n, v in points],
                           "POSTE-TEST", "1.3", maintenant_ms=T0 + 3_600_000, automate_ok=True)


def _saisie(machine, s, operation, code, categorie, dossier, fin=None, operateur=OPERATEUR):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO production_data (operateur, date_operation, operation, operation_code, "
            "operation_category, machine, no_dossier, fin_dossier, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}')",
            (operateur, _heure(s), operation, code, categorie, machine, dossier, fin))
        conn.commit()


def _nb_saisies():
    with get_db() as conn:
        return conn.execute("SELECT COUNT(*) FROM production_data").fetchone()[0]


# Secondes après T0 :
#   0      marche 100 m/min (dossier A en production depuis -100)
#   300    arrêt 100 s, rien de saisi              → à qualifier
#   500    micro-arrêt 10 s
#   700    arrêt 100 s, « 53 Casse bande » à 710    → cause saisie
#   1000   « 01 Démarrer un dossier » B, arrêt 200 s, 60 s à 50 m/min, arrêt 40 s
#   1300   marche stable                            → fin du calage
def _scenario():
    sid, machine = _source()
    _saisie(machine, -100, "03 - Production", "03", "production", "A")
    _saisie(machine, 710, "53 - Casse bande", "53", "arret", "A")
    _saisie(machine, 1000, "01 - Démarrer un dossier", "01", "personnel", "B")
    _envoyer(sid, [(0, V, 100), (0, CPT, 1000.0), (300, V, 0), (300, CPT, 1500.0), (400, V, 100),
                   (500, V, 0), (510, V, 100), (700, V, 0), (700, CPT, 1983.0), (800, V, 100),
                   (1000, V, 0), (1000, CPT, 2316.0), (1200, V, 50), (1260, V, 0), (1260, CPT, 2366.0), (1300, V, 100),
                   (1300, CPT, 2366.0), (1600, CPT, 2866.0)])
    return sid, machine


def test_segments_et_vitesses():
    avant = _nb_saisies()
    sid, machine = _scenario()
    with get_db() as conn:
        j = mj.journal(conn, sid, JOUR, maintenant_ms=_ms(1600))
    vus = [(s["type"], (s["debut_ms"] - T0) // 1000, (s["fin_ms"] - T0) // 1000, s["metres"]) for s in j["segments"]]
    assert vus == [
        ("production", 0, 300, 500),
        ("arret", 300, 400, 0),
        ("production", 400, 700, 483),
        ("arret", 700, 800, 0),
        ("production", 800, 1000, 333),
        ("calage", 1000, 1300, 50),
        ("production", 1300, 1600, 500),
    ], vus
    seg = j["segments"]
    assert seg[2]["micro"] == {"nb": 1, "duree_s": 10}, seg[2]
    assert seg[0]["vitesse"] == 100 and seg[2]["vitesse"] == 100, (seg[0], seg[2])
    assert seg[1]["cause"] is None
    assert seg[3]["cause"]["code"] == "53" and seg[3]["cause"]["origine"] == "saisie", seg[3]
    assert seg[4]["dossier"] == "A" and seg[6]["dossier"] == "B" and seg[6]["conducteur"] == OPERATEUR
    assert seg[6]["en_cours"], "dernier segment : en cours"
    # Un seul bloc de calage, ouvert par le 01, ses essais en détail.
    assert seg[5]["cause"]["code"] == "01" and seg[5]["essais"] == {"nb": 1, "marche_s": 60}, seg[5]
    t = j["totaux"]
    assert (t["production_s"], t["marche_s"], t["arret_s"], t["calage_s"]) == (1100, 1090, 210, 300), t
    # L'arrêt de 100 s sans cause est plus court que le seuil de saisie
    # (5 min par défaut) : visible et compté, pas réclamé au conducteur.
    assert t["metres"] == 1816 and t["arrets_nb"] == 2 and t["a_qualifier"] == 0, t
    assert seg[1]["a_qualifier"] is False and j["saisie_arret_min_s"] == 300, seg[1]
    # Effective : 1816 m ÷ (1100 s de production, micro-arrêts compris,
    # + 200 s d'arrêts), calage exclu.
    assert t["vitesse_en_marche"] == 100 and t["vitesse_effective"] == 84, t
    assert [x["no_dossier"] for x in j["dossiers"]] == ["B", "A"], j["dossiers"]
    assert _nb_saisies() == avant + 3, "le journal n'écrit rien dans la saisie"
    # Seuil abaissé à 1 min dans Paramètres : l'arrêt de 100 s est à saisir.
    with get_db() as conn:
        ms.modifier_source(conn, sid, {"saisie_arret_min_s": 60})
        j = mj.journal(conn, sid, JOUR, maintenant_ms=_ms(1600))
    assert j["segments"][1]["a_qualifier"] is True and j["totaux"]["a_qualifier"] == 1, j["totaux"]


def test_qualification():
    sid, _ = _scenario()
    with get_db() as conn:
        seg = mj.journal(conn, sid, JOUR, maintenant_ms=_ms(1600))["segments"]
        a_qualifier, saisi = seg[1]["evenement_id"], seg[3]["evenement_id"]
        avant = _nb_saisies()
        for code, com in (("03", ""), ("", "un commentaire seul")):
            try:
                mj.qualifier(conn, sid, a_qualifier, code, com, "Validateur")
            except ValueError:
                continue
            raise AssertionError(f"{code!r} / {com!r} accepté")
        mj.qualifier(conn, sid, a_qualifier, "51", "  bande  mal   tendue ", "Validateur")
        mj.qualifier(conn, sid, saisi, "50", "", "Validateur")
        j = mj.journal(conn, sid, JOUR, maintenant_ms=_ms(1600))
        c1, c3 = j["segments"][1]["cause"], j["segments"][3]["cause"]
        assert c1["code"] == "51" and c1["commentaire"] == "bande mal tendue" and c1["origine"] == "qualifie", c1
        assert c3["code"] == "50", "la qualification remplace la saisie"
        assert j["totaux"]["a_qualifier"] == 0
        mj.qualifier(conn, sid, saisi, "", "", "Validateur")
        c3 = mj.journal(conn, sid, JOUR, maintenant_ms=_ms(1600))["segments"][3]["cause"]
        assert c3["code"] == "53" and c3["origine"] == "saisie", "qualification retirée : la saisie revient"
        try:
            mj.qualifier(conn, sid, 999999, "51", "", "Validateur")
        except LookupError:
            pass
        else:
            raise AssertionError("arrêt inconnu accepté")
    assert _nb_saisies() == avant


def test_dossier_en_cours():
    sid, _ = _scenario()
    with get_db() as conn:
        d = mj.dossier_en_cours(conn, sid, maintenant_ms=_ms(1600))
    assert d["no_dossier"] == "B" and d["conducteur"] == OPERATEUR and d["actif"], d
    t = d["bilan"]["totaux"]
    assert (t["calage_s"], t["production_s"], t["metres"]) == (300, 300, 500), t
    # 500 m en 5 min de production : les 5 min de calage ne comptent pas.
    assert t["vitesse_en_marche"] == 100 and t["vitesse_effective"] == 100, t


def test_declarations():
    """Arrivée, dossier et départ déclarés : la plus récente information
    l'emporte sur la saisie, le dossier déclaré ouvre un calage, rien n'est
    écrit dans la saisie."""
    sid, _ = _scenario()
    maintenant = _ms(1600)
    avant = _nb_saisies()
    heure = lambda s: datetime.fromtimestamp(_ms(s) / 1000, TZ).strftime("%H:%M")
    with get_db() as conn:
        for kw, msg in (({"genre": "arrivee"}, "conducteur"), ({"genre": "dossier"}, "dossier"),
                        ({"genre": "pause"}, "inconnue"),
                        ({"genre": "arrivee", "conducteur": "X", "heure": "25:00"}, "invalide")):
            try:
                mj.declarer(conn, sid, par="Essai", maintenant_ms=maintenant, **kw)
            except ValueError as e:
                assert msg in str(e), e
            else:
                raise AssertionError(kw)
        # 12:00 → 10:00 = 600 s avant T0+1600 ; la déclaration se fait à la minute.
        a = mj.declarer(conn, sid, "arrivee", "Essai", conducteur="914 - Relève", heure=heure(420),
                        maintenant_ms=maintenant)
        dz = mj.declarer(conn, sid, "dossier", "Essai", no_dossier="C", heure=heure(1260), maintenant_ms=maintenant)
        d = mj.dossier_en_cours(conn, sid, maintenant_ms=maintenant)
        assert d["no_dossier"] == "C" and d["dossier_origine"] == "declaration", d
        assert d["conducteur"] == OPERATEUR, "la saisie 01 de 1000 s est plus récente que l'arrivée"
        assert d["bilan"]["totaux"]["calage_s"] == 40, ("un dossier déclaré ouvre un calage", d["bilan"])
        seg = mj.journal(conn, sid, JOUR, maintenant_ms=maintenant)
        decls = seg["declarations"]
        assert [x["type"] for x in decls] == ["arrivee", "dossier"], decls
        prod = [x for x in seg["segments"] if (x["debut_ms"] - T0) // 1000 >= 420][0]
        assert prod["conducteur"] == "914 - Relève", prod
        mj.declarer(conn, sid, "depart", "Essai", maintenant_ms=maintenant)
        d = mj.dossier_en_cours(conn, sid, maintenant_ms=maintenant)
        assert d["conducteur"] == "" and d["no_dossier"] == "C" and not d["actif"], "le départ interrompt le dossier"
        mj.declarer(conn, sid, "fin", "Essai", maintenant_ms=maintenant)
        d = mj.dossier_en_cours(conn, sid, maintenant_ms=maintenant)
        assert d["clos"] and d["bilan"]["clos"], d
        try:
            mj.declarer(conn, sid, "depart", "Essai", maintenant_ms=maintenant)
        except ValueError:
            pass
        else:
            raise AssertionError("départ sans conducteur accepté")
        mj.retirer_declaration(sid, dz["id"])
        assert mj.dossier_en_cours(conn, sid, maintenant_ms=maintenant)["no_dossier"] == "B"
        try:
            mj.retirer_declaration(sid, a["id"] + 99999)
        except LookupError:
            pass
        else:
            raise AssertionError("retrait d'une déclaration inconnue accepté")
    assert _nb_saisies() == avant


def test_passages_d_un_dossier():
    """Vitesse effective d'un dossier sur deux passages (relève, nuit entre
    les deux non comptée) ; « Fin de production » sans clôture le laisse
    reprendre, avec clôture le termine ; un départ saisi retire le conducteur."""
    sid, machine = _source()
    _saisie(machine, 0, "01 - Démarrer un dossier", "01", "personnel", "D")
    _saisie(machine, 600, "89 - Fin de production", "89", "personnel", "D", fin=0)
    _saisie(machine, 601, "87 - Départ personnel", "87", "personnel", None)
    _saisie(machine, 3000, "86 - Arrivée personnel", "86", "personnel", None, operateur="914 - Relève")
    _saisie(machine, 3000, "01 - Démarrer un dossier", "01", "personnel", "D", operateur="914 - Relève")
    _saisie(machine, 3600, "89 - Fin de production", "89", "personnel", "D", fin=1, operateur="914 - Relève")
    _envoyer(sid, [(0, V, 100), (0, CPT, 0.0), (600, V, 0), (600, CPT, 1000.0),
                   (3000, V, 100), (3600, V, 0), (3600, CPT, 2000.0), (3700, CPT, 2000.0)])
    with get_db() as conn:
        maintenant = _ms(3700)
        j = mj.journal(conn, sid, JOUR, maintenant_ms=maintenant)
        assert [x["no_dossier"] for x in j["dossiers"]] == ["D"], j["dossiers"]
        b = j["dossiers"][0]
        assert len(b["passages"]) == 2 and b["clos"] and not b["en_cours"], b
        # 89 puis 87 une seconde après : un seul changement, au départ.
        assert b["duree_s"] == 1201 and b["totaux"]["metres"] == 2000, b
        assert b["totaux"]["vitesse_effective"] == 100 and b["totaux"]["vitesse_en_marche"] == 100, b["totaux"]
        nuit = [x for x in j["segments"] if x["debut_ms"] == _ms(601)][0]
        # Personne en poste, aucun passage : hors poste, pas un arrêt.
        assert nuit["type"] == "hors_poste" and nuit["dossier"] == "" and nuit["conducteur"] == "", nuit
        d = mj.dossier_en_cours(conn, sid, maintenant_ms=maintenant)
        assert d["no_dossier"] == "D" and d["clos"] and not d["actif"] and d["conducteur"] == "914 - Relève", d
        try:
            mj.declarer(conn, sid, "fin", "Essai", maintenant_ms=maintenant)
        except ValueError:
            pass
        else:
            raise AssertionError("dossier déjà clôturé terminé une seconde fois")
        # Une arrivée déclarée ne reprend pas un dossier clôturé.
        mj.declarer(conn, sid, "arrivee", "Essai", conducteur="915 - Matin", maintenant_ms=maintenant)
        assert not mj.dossier_en_cours(conn, sid, maintenant_ms=maintenant)["actif"]


def test_releve_et_calage_reel():
    """Cas réels du 17/12 sur la Cohésio 2 :
    - relève à 12:52 (89 sans clôture, 87, 86, 01 du MÊME dossier en trois
      secondes) : ni calage, ni miettes de segments, seulement le conducteur
      qui change ;
    - nouveau dossier à 14:14 : calage jusqu'au « 03 Production » saisi,
      essais de marche de plus de 2 min compris ;
    - « 59 Changement Contre-Partie » en cours de dossier : l'arrêt reste un
      arrêt, avec sa cause."""
    sid, machine = _source()
    _saisie(machine, 0, "01 - Démarrer un dossier", "01", "personnel", "X")
    _saisie(machine, 60, "03 - Production", "03", "production", "X")
    _saisie(machine, 400, "59 - Changement Contre-Partie", "59", "calage", "X")
    _saisie(machine, 520, "03 - Production", "03", "production", "X")
    _saisie(machine, 1000, "89 - Fin de production", "89", "personnel", "X", fin=0)
    _saisie(machine, 1001, "87 - Départ personnel", "87", "personnel", None)
    _saisie(machine, 1002, "86 - Arrivée personnel", "86", "personnel", None, operateur="914 - Relève")
    _saisie(machine, 1003, "01 - Démarrer un dossier", "01", "personnel", "X", operateur="914 - Relève")
    _saisie(machine, 1500, "89 - Fin de production", "89", "personnel", "X", fin=1, operateur="914 - Relève")
    _saisie(machine, 1600, "01 - Démarrer un dossier", "01", "personnel", "Y", operateur="914 - Relève")
    _saisie(machine, 2400, "03 - Production", "03", "production", "Y", operateur="914 - Relève")
    _envoyer(sid, [(0, V, 0), (60, V, 100), (400, V, 0), (500, V, 100), (1400, V, 0),
                   # Essais de calage : 3 min de marche, arrêt, 4 min de marche, arrêt.
                   (1700, V, 50), (1880, V, 0), (1950, V, 50), (2190, V, 0), (2400, V, 100),
                   # Compteur : avance en production, immobile pendant les essais.
                   (0, CPT, 0.0), (400, CPT, 340.0), (500, CPT, 340.0), (1002, CPT, 842.0),
                   (1400, CPT, 1240.0), (2400, CPT, 1240.0),
                   (2700, CPT, 1540.0), (1600, LEV, 40), (2700, LEV, 46)])
    with get_db() as conn:
        j = mj.journal(conn, sid, JOUR, maintenant_ms=_ms(2700))
    vus = [(x["type"], (x["debut_ms"] - T0) // 1000, (x["fin_ms"] - T0) // 1000, x["dossier"], x["conducteur"][:3])
           for x in j["segments"]]
    assert ("arret", 400, 500, "X", "913") in vus, vus
    assert ("production", 500, 1002, "X", "913") in vus and ("production", 1002, 1400, "X", "914") in vus, vus
    assert not [v for v in vus if v[3] == "X" and v[0] == "calage" and v[1] > 0], ("relève sans calage", vus)
    assert not [v for v in vus if 1000 < v[1] < 1002], ("pas de miettes à la relève", vus)
    calage = [v for v in vus if v[3] == "Y" and v[1] < 2400]
    assert calage and all(v[0] == "calage" for v in calage), ("calage jusqu'au 03", vus)
    assert ("production", 2400, 2700, "Y", "914") in vus, vus
    assert ("changement", 1500, 1600, "", "914") in vus, ("entre deux dossiers", vus)
    # Compteur du dossier Y depuis son début (calage compris) : 1240 → 1540.
    y = [x for x in j["dossiers"] if x["no_dossier"] == "Y"][0]
    assert y["compteurs"]["metres"] == 300 and y["compteurs"]["compteur_debut"] == 1240, y["compteurs"]
    assert y["compteurs"]["levees"] == 6, y["compteurs"]
    assert y["compteurs"]["releve_metres"] == 1540 and y["compteurs"]["releve_levees"] == 46, y["compteurs"]
    assert len(calage) == 1 and calage[0][1] == 1600, ("un seul bloc de calage", vus)
    arret59 = [x for x in j["segments"] if x["debut_ms"] == _ms(400)][0]
    assert arret59["cause"]["code"] == "59", arret59


def test_matin_du_18_12():
    """Matinée réelle de la Cohésio 2 (18/12), comparée à la saisie de Bastien.
    T0 = 06:00. Le dossier E tournait la veille (passage interrompu par 89
    sans clôture). Tout est décalé de O avant T0 : le collecteur refuse les
    valeurs en avance sur son horloge (T0 + 1 h)."""
    O = -10700
    sid, machine = _source()
    _saisie(machine, O + -40000, "01 - Démarrer un dossier", "01", "personnel", "E")
    _saisie(machine, O + -39990, "03 - Production", "03", "production", "E")
    _saisie(machine, O + -35000, "89 - Fin de production", "89", "personnel", "E", fin=0)
    _saisie(machine, O + -34998, "87 - Départ personnel", "87", "personnel", None)
    # 06:40 arrivée, 06:41 reprise du dossier, nettoyage jusqu'au 88 de 07:29:17.
    _saisie(machine, O + 2400, "86 - Arrivée personnel", "86", "personnel", None)
    _saisie(machine, O + 2486, "01 - Démarrer un dossier", "01", "personnel", "E")
    _saisie(machine, O + 2493, "61 - Nettoyage", "61", "nettoyage", "E")
    _saisie(machine, O + 5357, "88 - Reprise production", "88", "production", "E")
    _saisie(machine, O + 5958, "53 - Casse bande", "53", "arret", "E")
    _saisie(machine, O + 6498, "88 - Reprise production", "88", "production", "E")
    # 08:17 : MySifa planté, le conducteur ressaisit 86 et 01.
    _saisie(machine, O + 8226, "86 - Arrivée personnel", "86", "personnel", "E")
    _saisie(machine, O + 8261, "01 - Démarrer un dossier", "01", "personnel", "E")
    _envoyer(sid, [
        (O + 0, V, 0), (O + 0, CPT, 1000.0),
        # Essais pendant le nettoyage : 0 m, puis 152 m à 46 m/min pendant 3 min.
        (O + 3200, V, 30), (O + 3260, V, 0), (O + 3341, V, 46), (O + 3341, CPT, 1000.0), (O + 3538, V, 0), (O + 3538, CPT, 1152.0),
        # 07:29:02 production (la saisie 88 arrive 15 s plus tard).
        (O + 5342, V, 70), (O + 5342, CPT, 1152.0), (O + 5950, V, 0), (O + 5950, CPT, 1856.0),
        # Casse bande : 19 s de marche sans avance entre deux arrêts.
        (O + 6189, V, 20), (O + 6208, V, 0), (O + 6449, V, 70), (O + 6449, CPT, 1856.0),
        # Arrêt non saisi de 08:20:43 à 08:26:54, après le 01 de 08:17.
        (O + 9643, V, 0), (O + 9643, CPT, 4200.0), (O + 10014, V, 75), (O + 10014, CPT, 4200.0), (O + 10600, CPT, 4900.0)])
    with get_db() as conn:
        j = mj.journal(conn, sid, JOUR, maintenant_ms=_ms(O + 10600))
    vus = [(x["type"], (x["debut_ms"] - _ms(O)) // 1000, (x["fin_ms"] - _ms(O)) // 1000,
            (x.get("cause") or {}).get("code")) for x in j["segments"]]
    assert vus[0] == ("hors_poste", 0, 2400, None), vus
    assert ("arret", 2400, 5342, "61") in vus, ("nettoyage d'un bloc", vus)
    assert ("production", 5342, 5950, None) in vus, vus
    assert ("arret", 5950, 6449, "53") in vus, ("casse bande d'un bloc", vus)
    assert ("arret", 9643, 10014, None) in vus, ("le 01 n'explique pas l'arrêt", vus)
    # 6 min 11 sans cause, au-delà du seuil de 5 min : à saisir.
    assert [x["a_qualifier"] for x in j["segments"] if x["type"] == "arret"] == [False, False, True], vus
    nettoyage = [x for x in j["segments"] if x["debut_ms"] == _ms(O + 2400)][0]
    assert nettoyage["essais"]["nb"] == 2 and nettoyage["metres"] == 152, nettoyage
    t = j["totaux"]
    assert t["hors_poste_s"] == 2400 and t["calage_s"] == 0 and t["arrets_nb"] == 3, t
    # Arrivées et reprises de dossier affichées comme repères.
    assert [x["code"] for x in j["personnel"]] == ["86", "01", "86", "01"], j["personnel"]
    assert nettoyage["cause"]["categorie"] == "nettoyage", nettoyage["cause"]


def test_fin_calage_machine():
    """Fin de calage proposée à la clôture : la première marche longue où le
    compteur avance, pas l'essai de 3 min qui la précède."""
    O = -6000
    sid, machine = _source()
    _envoyer(sid, [
        (O + 0, V, 0), (O + 0, CPT, 1000.0),
        # Essai : 3 min de marche, 150 m.
        (O + 300, V, 50), (O + 300, CPT, 1000.0), (O + 480, V, 0), (O + 480, CPT, 1150.0),
        # Production : 20 min sans interruption.
        (O + 600, V, 80), (O + 600, CPT, 1150.0), (O + 1800, CPT, 2750.0), (O + 1800, V, 0)])
    loc = lambda t: ms._ms_local(_ms(t))
    with get_db() as conn:
        assert mj.fin_calage_machine(conn, machine, loc(O + 60), loc(O + 2000)) == loc(O + 600)
        # Les données ne couvrent pas le début du calage : pas de proposition.
        assert mj.fin_calage_machine(conn, machine, loc(O - 600), loc(O + 2000)) is None
        # Marche encore trop courte à l'heure de la clôture : rien non plus.
        assert mj.fin_calage_machine(conn, machine, loc(O + 60), loc(O + 900)) is None
        assert mj.fin_calage_machine(conn, "Machine sans source", loc(O + 60), loc(O + 2000)) is None


def test_arrets_detectes_dans_la_saisie():
    """Un arrêt long sans cause est proposé au conducteur de la période ; sa
    cause écrit l'arrêt et la reprise dans la saisie, aux heures machine."""
    from app.services import arrets_detectes as ad
    O = -9000
    sid, machine = _source()
    _saisie(machine, O - 100, "03 - Production", "03", "production", "D")
    _envoyer(sid, [
        (O, V, 80), (O, CPT, 0.0), (O + 600, V, 0), (O + 600, CPT, 800.0),
        # Arrêt de 7 min, puis un de 2 min : seul le premier est à saisir.
        (O + 1020, V, 80), (O + 1020, CPT, 800.0), (O + 1300, V, 0), (O + 1300, CPT, 1170.0),
        (O + 1420, V, 80), (O + 1420, CPT, 1170.0), (O + 2000, CPT, 1940.0)])
    maintenant = _ms(O + 2000)
    with get_db() as conn:
        assert ad.a_saisir(conn, machine, "Autre conducteur", maintenant)["arrets"] == []
        assert ad.a_saisir(conn, "Machine sans automate", OPERATEUR, maintenant) == {
            "actif": False, "arrets": [], "codes": []}
        l = ad.a_saisir(conn, machine, OPERATEUR, maintenant)
        assert [(a["debut"], a["fin"], a["dossier"]) for a in l["arrets"]] == [
            (_heure(O + 600), _heure(O + 1020), "D")], l["arrets"]
        eid = l["arrets"][0]["evenement_id"]
        for code in ("03", "zz"):
            try:
                ad.saisir(conn, machine, OPERATEUR, eid, code, "", "Test", maintenant_ms=maintenant)
            except ValueError:
                continue
            raise AssertionError(f"cause {code!r} acceptée")
        avant = _nb_saisies()
        r = ad.saisir(conn, machine, OPERATEUR, eid, "53", "bande", "Test", maintenant_ms=maintenant)
        assert r["reprise"] == "88" and _nb_saisies() == avant + 2, r
        rows = [dict(x) for x in conn.execute(
            "SELECT date_operation, operation_code, operateur, no_dossier, commentaire, est_manuel "
            "FROM production_data WHERE id IN (?, ?) ORDER BY date_operation", r["ids"])]
        assert [(x["date_operation"], x["operation_code"]) for x in rows] == [
            (_heure(O + 600), "53"), (_heure(O + 1020), "88")], rows
        assert rows[0]["operateur"] == OPERATEUR and rows[0]["no_dossier"] == "D" and rows[0]["commentaire"] == "bande"
        assert all(x["est_manuel"] == 1 for x in rows)
        # Saisi : il n'est plus proposé, et une seconde saisie est refusée.
        assert ad.a_saisir(conn, machine, OPERATEUR, maintenant)["arrets"] == []
        try:
            ad.saisir(conn, machine, OPERATEUR, eid, "53", "", "Test", maintenant_ms=maintenant)
        except ValueError:
            pass
        else:
            raise AssertionError("arrêt saisi deux fois")


def test_arret_ecrit_automatiquement():
    """L'arrêt long se met seul dans la saisie (« Arrêt à préciser ») avec sa
    reprise ; le conducteur en donne la cause après coup, sans nouvelle ligne.
    L'arrêt court reste compté dans le journal, jamais écrit."""
    from app.services import arrets_detectes as ad
    from config import MACHINE_CODE_ARRET_A_PRECISER as A_PRECISER
    O = -8000
    sid, machine = _source()
    _saisie(machine, O - 100, "03 - Production", "03", "production", "D")
    _envoyer(sid, [
        (O, V, 80), (O, CPT, 0.0), (O + 600, V, 0), (O + 600, CPT, 800.0),
        (O + 1020, V, 80), (O + 1020, CPT, 800.0), (O + 1300, V, 0), (O + 1300, CPT, 1170.0),
        (O + 1420, V, 80), (O + 1420, CPT, 1170.0), (O + 2000, CPT, 1940.0)])
    maintenant = _ms(O + 2000)
    with get_db() as conn:
        avant = _nb_saisies()
        assert ad.ecrire_auto(conn, machine, maintenant, forcer=True) == 1
        assert _nb_saisies() == avant + 2
        assert ad.ecrire_auto(conn, machine, maintenant, forcer=True) == 0, "écrit deux fois"
        rows = [dict(x) for x in conn.execute(
            "SELECT id, date_operation, operation_code, operateur, modifie_note FROM production_data "
            "WHERE machine = ? AND date_operation >= ? ORDER BY date_operation", (machine, _heure(O)))]
        assert [(x["date_operation"], x["operation_code"]) for x in rows] == [
            (_heure(O + 600), A_PRECISER), (_heure(O + 1020), "88")], rows
        assert rows[0]["operateur"] == OPERATEUR
        # Toujours à saisir dans le journal, et proposé avec sa ligne.
        l = ad.a_saisir(conn, machine, OPERATEUR, maintenant)
        assert len(l["arrets"]) == 1 and l["arrets"][0]["saisie_id"] == rows[0]["id"], l["arrets"]
        assert A_PRECISER not in {c["code"] for c in l["codes"]}
        avant = _nb_saisies()
        r = ad.saisir(conn, machine, OPERATEUR, l["arrets"][0]["evenement_id"], "53", "bande", "Test",
                      maintenant_ms=maintenant)
        assert r["ids"] == [rows[0]["id"]] and _nb_saisies() == avant, r
        x = conn.execute("SELECT operation_code, operation_category, commentaire FROM production_data WHERE id = ?",
                         (rows[0]["id"],)).fetchone()
        assert (x["operation_code"], x["operation_category"], x["commentaire"]) == ("53", "arret", "bande"), dict(x)
        assert ad.a_saisir(conn, machine, OPERATEUR, maintenant)["arrets"] == []


def test_resume_myprod():
    """Résumé temps réel de la carte MyProd : None sans automate ; sinon
    état, métrage et arrêts sans cause."""
    from app.services import machine_suivi as su
    O = -7000
    sid, machine = _source()
    _saisie(machine, O - 100, "03 - Production", "03", "production", "D")
    _envoyer(sid, [(O, V, 80), (O, CPT, 0.0), (O + 600, V, 0), (O + 600, CPT, 800.0),
                   (O + 1020, V, 80), (O + 1020, CPT, 800.0), (O + 1500, CPT, 1500.0)])
    with get_db() as conn:
        assert su.resume(conn, "Machine sans automate") is None
        r = su.resume(conn, machine, _ms(O + 1500))
        assert r is not None and r["etat"]["type"] == "production", r
        assert r["a_saisir"] == 1 and r["metres_poste"] is not None, r
        assert r["arrets_nb"] == 1 and r["arrets_s"] >= 420, r
        assert r["avancement"] is None and r["alarme"] is None, r


def test_avancement_dossier():
    """Avancement : OF additionnés, inconnu dès qu'une ligne n'a pas de
    métrage ou que l'automate n'a pas tout vu ; pas de reste trop tôt ni
    au-delà du prévu."""
    from app.services.machine_suivi import _metres_prevus, avancement
    tot = {"vitesse_effective": 50, "production_s": 3600}
    assert avancement(5000, 20000, tot, True) == {"metres_prevus": 20000, "part": 0.25, "reste_s": 18000}
    assert avancement(5000, 20000, {**tot, "production_s": 300}, True)["reste_s"] is None
    assert avancement(21000, 20000, tot, True) == {"metres_prevus": 20000, "part": 1.05, "reste_s": None}
    assert avancement(5000, None, tot, True) is None
    assert avancement(None, 20000, tot, True) is None
    assert avancement(5000, 20000, tot, False) is None
    _, machine = _source()
    with get_db() as conn:
        mid = conn.execute("SELECT id FROM machines WHERE nom = ?", (machine,)).fetchone()[0]

        def ligne(ref, metres):
            of = conn.execute("INSERT INTO of_imports (of_numero, metrage) VALUES (?, ?)", (ref, metres)).lastrowid
            conn.execute("INSERT INTO planning_entries (machine_id, reference, position, of_import_id) "
                         "VALUES (?, ?, 1, ?)", (mid, ref, of))
        assert _metres_prevus(conn, machine, "AV-1") is None
        ligne("AV-1", 1000)
        ligne("AV-1", 500)
        assert _metres_prevus(conn, machine, "AV-1") == 1500
        ligne("AV-1", None)
        assert _metres_prevus(conn, machine, "AV-1") is None
        conn.rollback()


def test_carte_etat():
    """Indicateur d'accueil : l'automate et la saisie, au choix ; l'état des
    saisies quand l'automate est muet, avec la raison ; durée jamais répétée."""
    from app.services.machine_suivi import carte_etat
    saisie = ("Production", "ok", 95)
    declare = {"etat": "Production", "ton": "ok", "duree_min": 95}
    seule = {**declare, "note": "", "source": "", "saisie": declare}
    muette = {**seule, "source": "Enrouleur"}

    def direct(statut, type_=None, duree_s=None, vitesse=None):
        return {"statut": statut, "source": "Enrouleur", "etat": type_ and {"type": type_, "duree_s": duree_s},
                "vitesse": vitesse and {"valeur": vitesse, "unite": "m/min"}}

    assert carte_etat(None, *saisie) == seule
    assert carte_etat(direct("collecteur_muet"), *saisie) == {
        **muette, "note": "Données machine interrompues : état des saisies"}
    assert carte_etat(direct("connecte"), *saisie) == {
        **muette, "note": "État machine inconnu : état des saisies"}, "source sans vitesse ni journal"
    c = carte_etat(direct("production", "production", 600, 81.6), *saisie)
    assert c == {"etat": "En marche · 82 m/min", "ton": "ok", "duree_min": 10, "note": "",
                 "source": "Enrouleur", "saisie": declare}, c
    c = carte_etat(direct("arret", "arret", 725), *saisie)
    assert (c["etat"], c["ton"], c["duree_min"], c["saisie"]) == ("À l'arrêt", "danger", 12, declare), c
    # La machine vient de s'arrêter, le journal ne l'a pas encore : pas de durée empruntée.
    c = carte_etat(direct("arret", "production", 3600), *saisie)
    assert (c["etat"], c["duree_min"]) == ("À l'arrêt", None), c
    # Le calage du journal l'emporte sur marche ou arrêt.
    c = carte_etat(direct("production", "calage", 3900, 30), *saisie)
    assert (c["etat"], c["ton"]) == ("En calage", "warn"), c
    assert carte_etat(direct("arret", "hors_poste", 60), *saisie)["ton"] == "neutre"


def test_deuxieme_source_poussee():
    """Une 2e source sur la même machine (station poussée en http, mesures
    seules, sans vitesse) ne prend la place de la source principale nulle
    part : résumé MyProd, arrêts à saisir, journal ; et sa propre vue
    En direct reste lisible."""
    from app.services import machine_suivi as su
    from app.services import arrets_detectes as ad
    O = -6000
    sid, machine = _source()
    _saisie(machine, O - 100, "03 - Production", "03", "production", "D")
    _envoyer(sid, [(O, V, 80), (O, CPT, 0.0), (O + 600, V, 0), (O + 600, CPT, 800.0),
                   (O + 1020, V, 80), (O + 1020, CPT, 800.0), (O + 1500, CPT, 1500.0)])
    with get_db() as conn:
        mid = conn.execute("SELECT id FROM machines WHERE nom = ?", (machine,)).fetchone()[0]
        cur = conn.execute(
            "INSERT INTO machine_sources (machine_id, libelle, protocole, adresse, espace, intervalle_ms, actif) "
            "VALUES (?, 'Station poussée', 'http', 'http://10.0.0.9:1880', NULL, 0, 1)", (mid,))
        conn.commit()
        sid2 = cur.lastrowid
    with get_db() as conn:
        ms.enregistrer_lot(conn, sid2, [{"n": "epaisseur_mm", "t": _ms(O + 100), "v": 0.12},
                                        {"n": "etat", "t": _ms(O + 100), "v": "marche"}],
                           "node-red", "1", maintenant_ms=T0 + 3_600_000)
        r = su.resume(conn, machine, _ms(O + 1500))
        assert r["a_saisir"] == 1 and r["etat"]["type"] == "production", r
        assert len(ad.a_saisir(conn, machine, None, _ms(O + 1500))["arrets"]) == 1
        assert {x["source_id"] for x in ms.etat_direct(conn, mid)} == {sid, sid2}
        s2 = su.suivi(conn, sid2, _ms(O + 1500))
        assert s2["a_saisir"] == [], s2["a_saisir"]


def test_compteur_machine():
    """Le compteur automate est ramené à l'échelle des relevés conducteurs
    par la médiane des écarts ; sans relevé ou sans automate : None."""
    from app.services import compteur_machine as cm
    from datetime import datetime as _dt
    O = -12000
    sid, machine = _source()
    _envoyer(sid, [(O, V, 80), (O, CPT, 1000.0), (O + 600, CPT, 1800.0), (O + 1200, CPT, 2600.0),
                   (O + 1800, CPT, 3400.0)])
    with get_db() as conn:
        r0 = cm.lire(conn, machine, _ms(O + 1800))
        assert r0["valeur"] is None and r0["raison"], r0  # aucun relevé pour caler
    # Trois relevés : décalage 50 000, l'un noté avec 300 m de retard.
    _saisie(machine, O + 10, "01 - Démarrer", "01", "production", "D")
    with get_db() as conn:
        for t, v in ((O + 10, 51000), (O + 610, 51500), (O + 1210, 52600)):
            conn.execute(
                "INSERT INTO production_data (operateur, date_operation, operation, operation_code, "
                "machine, no_dossier, metrage_compteur, data) VALUES (?, ?, '03 - Production', '03', ?, 'D', ?, '{}')",
                (OPERATEUR, _heure(t), machine, v))
        conn.commit()
        from app.services import machine_signaux as ms
        with ms.historique_db() as h:
            h.execute("UPDATE collecteurs SET dernier_envoi = ?, automate_ok = 1 WHERE source_id = ?",
                      (ms._ms_local(_ms(O + 1800)).strftime("%Y-%m-%dT%H:%M:%S"), sid))
            h.commit()
        r = cm.lire(conn, machine, _ms(O + 1810))
        assert r and r["valeur"] == 53400, r
        r1 = cm.lire(conn, machine, _ms(O + 1800 + 3600))
        assert r1["valeur"] is None and "muet" in r1["raison"], r1
        assert cm.lire(conn, "Machine sans automate", _ms(O + 1810)) is None


def test_suivi_trs():
    """Indicateurs du poste : disponibilité, performance (vitesse cible de la
    source), qualité (arrêts saisis) et TRS = produit des trois."""
    from app.services import machine_suivi as su
    g = su.par_conducteur([
        {"type": "production", "conducteur": "913 - VERNISSE Bastien"}, {"type": "hors_poste", "conducteur": ""},
        {"type": "arret", "conducteur": ""}, {"type": "production", "conducteur": "Jonathan Celisse"},
        {"type": "calage", "conducteur": "Bastien Vernisse"}])
    assert [(n, [x["type"] for x in sg]) for n, sg in g] == [
        ("913 - VERNISSE Bastien", ["production", "arret", "calage"]), ("Jonathan Celisse", ["production"])], g
    O = -15000
    sid, machine = _source()
    _saisie(machine, O - 100, "03 - Production", "03", "production", "D")
    # 10 min à 80 m/min, arrêt 7 min sans cause, 10 min à 80 m/min.
    _envoyer(sid, [(O, V, 80), (O, CPT, 0.0), (O + 600, V, 0), (O + 600, CPT, 800.0),
                   (O + 1020, V, 80), (O + 1020, CPT, 800.0), (O + 1620, CPT, 1600.0)])
    with get_db() as conn:
        conn.execute("UPDATE machine_sources SET vitesse_cible = 100 WHERE id = ?", (sid,))
        conn.commit()
        r = su.suivi(conn, sid, _ms(O + 1620))
    p, t = r["poste"], r["trs"]
    assert p["metres"] == 1600 and p["arrets_nb"] == 1, p
    assert abs(t["performance"] - 0.8) < 0.02, t
    assert t["vitesse_cible"] == 100 and t["origine_cible"] == "parametres"
    arrets = next(e for e in t["qualite_elements"] if e["cle"] == "arrets")
    assert arrets["score"] == 0.0 and r["a_saisir"], (arrets, r["a_saisir"])
    assert t["disponibilite"] is not None and 0 < t["disponibilite"] < 1, t
    attendu = t["disponibilite"] * t["performance"] * t["qualite"]
    # Contrôles : une tranche de 10 min de production = un contrôle attendu,
    # fait par le conducteur en poste ; celui d'un autre est montré, pas compté.
    assert su.meme_personne("913 - VERNISSE Bastien", "Bastien Vernisse")
    assert not su.meme_personne("913 - VERNISSE Bastien", "Jonathan Celisse")
    mn = 60_000
    assert su.fenetres([(0, 26 * mn)], 10 * mn, 5 * mn) == [(0, 10 * mn), (10 * mn, 20 * mn), (20 * mn, 26 * mn)]
    assert su.fenetres([(0, 24 * mn)], 10 * mn, 5 * mn) == [(0, 10 * mn), (10 * mn, 20 * mn)]
    assert su.fenetres([(0, 6 * mn), (10 * mn, 20 * mn)], 10 * mn, 5 * mn)[0] == (0, 14 * mn)
    import json as _json
    with get_db() as conn:
        conn.execute(
            "INSERT INTO maintenance_alerts (nom, params, active, created_at, updated_at) VALUES (?, ?, 1, ?, ?)",
            ("Contrôle visuel test", _json.dumps({"placement": "panneau",
             "trigger": {"type": "periodic", "interval_minutes": 10, "grace_minutes": 2},
             "target": {"machines": [machine]}, "items": [{"type": "check", "label": "Aspect", "visuel": True}]}),
             "2026-01-01T00:00:00", "2026-01-01T00:00:00"))
        aid = conn.execute("SELECT MAX(id) FROM maintenance_alerts").fetchone()[0]
        for qui, quand in (("Conducteur Test", O + 60), ("Autre Personne", O + 1100)):
            conn.execute("INSERT INTO maintenance_alert_acks (alert_id, user_nom, machine, no_dossier, ack_at, "
                         "responses, comment, dismissed) VALUES (?, ?, ?, 'D', ?, '{}', '', 0)",
                         (aid, qui, machine, _heure(quand)))
        conn.commit()
        prod = [(_ms(O), _ms(O + 600)), (_ms(O + 1020), _ms(O + 1620))]
        ctrl = su._controles(conn, machine, prod, OPERATEUR)
    assert ctrl["score"] == 0.75 and "par un autre" in ctrl["detail"], ctrl
    # Traçabilité : 800 m entre deux scans de frontal ; 3 200 m déroulés depuis
    # le dernier scan, donc des bobines changées sans scan.
    _envoyer(sid, [(O + 3000, CPT, 4000.0)])
    su.BOBINE_MESURES_MIN, avant = 1, su.BOBINE_MESURES_MIN
    try:
        with get_db() as conn:
            for k, quand in enumerate((O, O + 600)):
                conn.execute("INSERT INTO fab_matieres_utilisees (machine_nom, operateur, no_dossier, code_barre, "
                             "scanned_at, categorie_bobine) VALUES (?, ?, 'D', ?, ?, 'frontal')",
                             (machine, OPERATEUR, f"BOB{k}", _heure(quand)))
            conn.commit()
            tr = su._traca(conn, machine, "D", [(_ms(O), _ms(O + 3000))], _ms(O + 3000))
    finally:
        su.BOBINE_MESURES_MIN = avant
    assert tr["score"] is not None and tr["score"] < 1 and "non scannée" in tr["detail"], tr
    # Sans donnée machine : ni TRS, ni qualité (« pas d'info, pas 100 % »).
    with get_db() as conn:
        vide = su.suivi(conn, sid, _ms(O + 1620) - 2 * 86_400_000)
    assert vide["trs"]["valeur"] is None and vide["trs"]["qualite"] is None, vide["trs"]
    assert vide["poste"]["connu"] is False and vide["poste"]["metres"] is None
    assert abs(t["valeur"] - attendu) < 0.01, t
    assert r["frise"] and r["etat"]["type"] == "production"


def test_code_hors_referentiel_ignore():
    """« EP - Entree Z1 » recopiée par un relais (21/12/2026) : un code hors du
    référentiel des opérations n'est jamais une saisie de la machine."""
    _sid, machine = _source()
    _saisie(machine, -500, "03 - Production", "03", "production", "D")
    _saisie(machine, -400, "EP - Entree Z1", "", "autre", "D")
    with get_db() as conn:
        lignes = ms._saisies_machine(conn, machine, datetime.fromtimestamp(_ms(-600) / 1000, TZ).replace(tzinfo=None),
                                     datetime.fromtimestamp(_ms(0) / 1000, TZ).replace(tzinfo=None))
    assert [x["code"] for x in lignes] == ["03"], lignes


def test_premiere_marche_stable():
    f = mj.premiere_marche_stable
    assert f([], 0, 100_000, 120) is None
    assert f([], 0, 130_000, 120) == 0
    assert f([(0, 50_000)], 0, 200_000, 120) == 50_000
    assert f([(10_000, 20_000), (100_000, 110_000)], 0, 300_000, 60) == 20_000
    assert f([(10_000, 20_000), (100_000, 300_000)], 0, 300_000, 120) is None


def test_api():
    from fastapi.testclient import TestClient
    import main
    from app.services.auth_service import create_session

    sid, _ = _scenario()
    with get_db() as conn:
        for email, role in (("sa-journal@local", "superadmin"), ("fab-journal@local", "fabrication")):
            conn.execute("INSERT OR IGNORE INTO users (email, nom, password_hash, role, actif, created_at) "
                         "VALUES (?, ?, 'x', ?, 1, '2026-01-01')", (email, "Nom " + role, role))
        conn.commit()
        sa_id = conn.execute("SELECT id FROM users WHERE email='sa-journal@local'").fetchone()[0]
        fab_id = conn.execute("SELECT id FROM users WHERE email='fab-journal@local'").fetchone()[0]
    cl_sa, cl_fab = TestClient(main.app), TestClient(main.app)
    cl_sa.cookies.set("sifa_token", create_session(sa_id))
    cl_fab.cookies.set("sifa_token", create_session(fab_id))

    assert cl_fab.get(f"/api/machine/journal?source_id={sid}&jour={JOUR}").status_code == 403
    r = cl_sa.get(f"/api/machine/journal?source_id={sid}&jour={JOUR}")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["segments"] and d["codes_arret"] and d["dossier"] is None, "jour passé : pas de dossier en cours"
    arret = next(s for s in d["segments"] if s["type"] == "arret" and not s["cause"])
    assert str(arret["evenement_id"]) in d["arrets"]
    corps = {"source_id": sid, "evenement_id": arret["evenement_id"], "code": "51", "commentaire": "essai"}
    assert cl_fab.post("/api/machine/journal/qualifier", json=corps).status_code == 403
    r = cl_sa.post("/api/machine/journal/qualifier", json=corps)
    assert r.status_code == 200 and r.json()["qualification"]["par"] == "Nom superadmin", r.text
    assert cl_sa.post("/api/machine/journal/qualifier", json={**corps, "code": "zz"}).status_code == 400
    assert cl_sa.post("/api/machine/journal/qualifier", json={**corps, "evenement_id": 999999}).status_code == 404
    assert cl_sa.get(f"/api/machine/journal?source_id={sid}&jour=hier").status_code == 400
    assert cl_fab.get(f"/api/machine/suivi?source_id={sid}").status_code == 403
    r = cl_sa.get(f"/api/machine/suivi?source_id={sid}")
    assert r.status_code == 200 and "trs" in r.json(), r.text
    assert cl_sa.get("/api/machine/suivi?source_id=999999").status_code == 404
    corps = {"source_id": sid, "type": "arrivee", "conducteur": "915 - Essai API"}
    assert cl_fab.post("/api/machine/journal/declarer", json=corps).status_code == 403
    r = cl_sa.post("/api/machine/journal/declarer", json=corps)
    assert r.status_code == 200, r.text
    ident = r.json()["declaration"]["id"]
    assert cl_sa.post("/api/machine/journal/declarer", json={**corps, "conducteur": ""}).status_code == 400
    d = cl_sa.get(f"/api/machine/journal?source_id={sid}").json()
    assert d["dossier"]["conducteur"] == "915 - Essai API" and d["suggestions"] is not None, d["dossier"]
    assert cl_sa.post("/api/machine/journal/declaration/retirer", json={"source_id": sid, "id": ident}).status_code == 200
    assert cl_sa.post("/api/machine/journal/declaration/retirer", json={"source_id": sid, "id": ident}).status_code == 404
    assert cl_sa.get(f"/api/machine/journal?source_id={sid}").status_code == 200


if __name__ == "__main__":
    for nom, fn in list(globals().items()):
        if nom.startswith("test_") and callable(fn):
            fn()
            print("ok ", nom)
    print("Tous les cas passent.")
