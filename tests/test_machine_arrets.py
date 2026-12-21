"""
Données machine (OPC UA) : arrêts détectés et rapprochement avec la saisie
(étape 5). Étude : docs/donnees-machine-opcua.md.

- un arrêt s'ouvre quand la vitesse passe sous le seuil de la source et se
  ferme quand elle repasse au-dessus ; une alarme s'ouvre et se ferme de même ;
- un arrêt plus court que `arret_duree_min_s` est un micro-arrêt : compté en
  bloc, sans ligne ni mémoire avant arrêt ;
- un arrêt d'au moins ce seuil garde la minute qui le précède ;
- rejouer un tampon déjà reçu ne crée ni arrêt ni alarme en double, une
  valeur plus ancienne que le curseur est ignorée ;
- le rapprochement trouve la saisie qui explique l'arrêt, et dit « non saisi »
  quand seule une opération de production était en cours ;
- l'état en direct suit le seuil de la source ;
- un trou de données (collecteur muet) coupe l'arrêt en cours au lieu de
  l'allonger, et n'entre pas dans les totaux ;
- la route est fermée aux rôles sans accès, et rien n'écrit dans la saisie.

Lancer : python3 tests/test_machine_arrets.py
"""
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="mysifa_machine_arrets_")
os.environ["MACHINE_SIGNAUX_DB"] = os.path.join(_TMP, "hist.db")
os.environ["MACHINE_SIGNAUX_BRUTS_DB"] = os.path.join(_TMP, "bruts.db")

import _base_temporaire  # noqa: E402,F401  — base jetable, avant tout le reste

import sys  # noqa: E402
from datetime import datetime, timedelta  # noqa: E402
from pathlib import Path  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

import database  # noqa: E402,F401  — migrations jouées sur la base jetable
from database import get_db  # noqa: E402
from app.services import machine_signaux as ms  # noqa: E402
from config import FUSEAU_HORAIRE  # noqa: E402

TZ = ZoneInfo(FUSEAU_HORAIRE)
# Hier 10:00, heure de Paris : dans la rétention, jamais dans le futur.
HIER = (datetime.now(TZ) - timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
T0 = int(HIER.timestamp() * 1000)
JOUR = HIER.strftime("%Y-%m-%d")
VITESSE = "iActualPressSpeed_mmi"
ESTOP = "bEstopAlm"
TENSION = "rActualFestoonTensionFeedback_mmi"
GARDE = "bGuardOpenedTurretKnifeAreaAlm"


def _source_c2():
    with get_db() as conn:
        r = conn.execute(
            "SELECT s.id, m.nom FROM machine_sources s JOIN machines m ON m.id = s.machine_id "
            "WHERE m.code = 'C2' AND s.protocole = 'opcua' ORDER BY s.id").fetchone()
        return (r["id"], r["nom"]) if r else (None, None)


def _envoyer(sid, points):
    """points : [(secondes après T0, nom, valeur)]"""
    with get_db() as conn:
        return ms.enregistrer_lot(
            conn, sid, [{"n": n, "t": T0 + int(s * 1000), "v": v} for s, n, v in points],
            "POSTE-TEST", "1.1", maintenant_ms=T0 + 3_600_000, automate_ok=True)


def _evenements(sid):
    with ms.historique_db() as h:
        return [dict(r) for r in h.execute(
            "SELECT * FROM evenements WHERE source_id = ? ORDER BY debut_ms, type", (sid,))]


def _saisie(machine, secondes, operation, code, categorie):
    quand = datetime.fromtimestamp((T0 + secondes * 1000) / 1000, TZ).strftime("%Y-%m-%dT%H:%M:%S")
    with get_db() as conn:
        conn.execute(
            "INSERT INTO production_data (operateur, date_operation, operation, operation_code, "
            "operation_category, machine, no_dossier, data) VALUES (?, ?, ?, ?, ?, ?, ?, '{}')",
            ("Opérateur test", quand, operation, code, categorie, machine, "TEST-ARRETS"))
        conn.commit()


# Scénario, en secondes après T0 :
#   0    marche 100 m/min, tension 10, protection couteau ouverte (retombe à 250)
#   95   arrêt d'urgence levé
#   100  vitesse 0          → arrêt 1 (100 s), saisi « Casse bande » à 130
#   190  arrêt d'urgence retombé
#   200  vitesse 80
#   300  vitesse 0          → micro-arrêt (10 s)
#   310  vitesse 90
#   400  vitesse 0          → arrêt 2 (60 s), aucune saisie : non saisi
#   460  vitesse 110
LOT_1 = [(0, VITESSE, 100), (0, ESTOP, False), (0, TENSION, 10.0), (0, GARDE, True),
         (40, TENSION, 11.5), (90, VITESSE, 60), (95, ESTOP, True), (100, VITESSE, 0)]
LOT_2 = [(190, ESTOP, False), (200, VITESSE, 80), (250, GARDE, False), (300, VITESSE, 0), (310, VITESSE, 90)]
LOT_3 = [(400, VITESSE, 0), (460, VITESSE, 110)]


def test_detection_et_rapprochement():
    sid, machine = _source_c2()
    assert sid, "la base jetable doit avoir la machine C2 et sa source"
    with get_db() as conn:
        saisies_avant = conn.execute("SELECT COUNT(*) FROM production_data").fetchone()[0]

    _saisie(machine, -600, "Production", "03", "production")
    _saisie(machine, 130, "Casse bande", "54", "arret")
    _saisie(machine, 210, "Production", "03", "production")
    with get_db() as conn:
        saisies_test = conn.execute("SELECT COUNT(*) FROM production_data").fetchone()[0]

    for lot in (LOT_1, LOT_2, LOT_3):
        _envoyer(sid, lot)

    evs = _evenements(sid)
    arrets = [e for e in evs if e["type"] == "arret"]
    alarmes = [e for e in evs if e["type"] == "alarme"]
    assert [(e["debut_ms"] - T0, e["fin_ms"] - T0) for e in arrets] == [
        (100_000, 200_000), (300_000, 310_000), (400_000, 460_000)], arrets
    assert all(e["debut_connu"] == 1 for e in arrets)
    assert [(e["debut_ms"] - T0, e["fin_ms"] - T0) for e in alarmes] == [
        (0, 250_000), (95_000, 190_000)], alarmes
    # Mémoire avant arrêt : seulement pour les arrêts d'au moins 30 s.
    assert arrets[0]["avant"] and arrets[2]["avant"] and not arrets[1]["avant"]

    # Renvoi du tampon après coupure, et une valeur en retard : rien de neuf.
    for lot in (LOT_1, LOT_2, LOT_3):
        _envoyer(sid, lot)
    _envoyer(sid, [(350, VITESSE, 0)])
    assert len(_evenements(sid)) == len(evs), "un renvoi a créé des événements"

    with get_db() as conn:
        r = ms.arrets_du_jour(conn, sid, JOUR, maintenant_ms=T0 + 3_600_000)
    assert r["seuil_s"] == 30 and r["machine"] == machine
    assert r["micro"] == {"nb": 1, "duree_s": 10}, r["micro"]
    assert r["total"] == {"nb": 2, "duree_s": 160, "non_saisis": 1}, r["total"]
    a1, a2 = r["arrets"]
    assert (a1["duree_s"], a1["en_cours"]) == (100, False)
    # La cause levée juste avant l'arrêt passe devant celle déjà là depuis longtemps.
    assert [(c["libelle"], c["deja_active"]) for c in a1["causes"]] == [
        ("Arrêt d'urgence", False), ("Protection zone couteau de la tourelle ouverte", True)], a1["causes"]
    assert not a1["veille"]
    assert a1["saisie"]["operation"] == "Casse bande" and a1["saisie"]["categorie"] == "arret"
    assert a2["saisie"] is None and a2["en_vigueur"]["operation"] == "Production", a2
    assert a2["causes"] == []
    vit = next(s for s in a1["avant"] if r["variables"][str(s["id"])]["role"] == "vitesse")
    assert vit["p"][0] == [-60.0, 100.0] and vit["p"][-1] == [0.0, 0.0], vit["p"]
    assert any(r["variables"][str(s["id"])]["libelle"] == "Tension" for s in a1["avant"])

    # Seuil relevé à 2 min : les deux arrêts deviennent des micro-arrêts.
    with get_db() as conn:
        ms.modifier_source(conn, sid, {"arret_duree_min_s": 120})
        r = ms.arrets_du_jour(conn, sid, JOUR, maintenant_ms=T0 + 3_600_000)
        ms.modifier_source(conn, sid, {"arret_duree_min_s": 30})
    assert r["total"]["nb"] == 0 and r["micro"] == {"nb": 3, "duree_s": 170}, r

    with get_db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM production_data").fetchone()[0] == saisies_test
    assert saisies_test == saisies_avant + 3


def test_arret_en_cours_et_seuil_vitesse():
    sid, _ = _source_c2()
    _envoyer(sid, [(1000, VITESSE, 0.5)])
    with get_db() as conn:
        r = ms.arrets_du_jour(conn, sid, JOUR, maintenant_ms=T0 + 1_010_000)
        e = next(s for s in ms.etat_direct(conn) if s["source_id"] == sid)
    assert r["arrets"][-1]["en_cours"] and r["arrets"][-1]["duree_s"] == 10, r["arrets"][-1]
    assert e["statut"] == "arret", "0,5 m/min sous le seuil de 1 : à l'arrêt"
    with get_db() as conn:
        for mauvais in ({"arret_vitesse_max": 0}, {"arret_duree_min_s": 0},
                        {"arret_duree_min_s": 99999}):
            try:
                ms.modifier_source(conn, sid, mauvais)
            except ValueError:
                continue
            raise AssertionError(f"{mauvais} accepté")
    try:
        with get_db() as conn:
            ms.arrets_du_jour(conn, sid, "17/12/2026")
    except ValueError:
        pass
    else:
        raise AssertionError("jour invalide accepté")


def test_rattrapage_premiere_detection():
    """Une source qui n'a encore jamais été détectée : ses arrêts des
    dernières heures, déjà dans la base brute, apparaissent au premier lot."""
    with get_db() as conn:
        m = conn.execute("SELECT id FROM machines WHERE COALESCE(code, '') <> 'C2' ORDER BY id LIMIT 1").fetchone()
        sid = ms.creer_source(conn, m["id"], {"libelle": "Essai rattrapage",
                                               "adresse": "opc.tcp://10.0.0.9:4840"})
        ms.declarer_variables(conn, sid, {VITESSE: 0})
        vid = conn.execute("SELECT id FROM machine_variables WHERE source_id = ? AND nom = ?",
                           (sid, VITESSE)).fetchone()[0]
        ms.modifier_variable(conn, vid, {"role": "vitesse"})
    with ms.bruts_db() as b:
        b.executemany("INSERT INTO signaux (variable_id, ts_ms, valeur) VALUES (?, ?, ?)",
                      [(vid, T0, 100), (vid, T0 + 60_000, 0), (vid, T0 + 180_000, 95)])
        b.commit()
    _envoyer(sid, [(600, VITESSE, 96)])
    arrets = [e for e in _evenements(sid) if e["type"] == "arret"]
    assert [(e["debut_ms"] - T0, e["fin_ms"] - T0) for e in arrets] == [(60_000, 180_000)], arrets


def test_trou_de_donnees():
    """Collecteur 1.3 : marqueur « je lis » toutes les 30 s. Plus de
    MACHINE_TROU_S sans rien : l'arrêt en cours s'arrête à la dernière
    lecture (fin inconnue) et la période devient un trou, hors totaux."""
    with get_db() as conn:
        m = conn.execute("SELECT id FROM machines WHERE COALESCE(code, '') <> 'C2' "
                         "ORDER BY id DESC LIMIT 1").fetchone()
        sid = ms.creer_source(conn, m["id"], {"libelle": "Essai trou",
                                               "adresse": "opc.tcp://10.0.0.8:4840"})
        ms.declarer_variables(conn, sid, {VITESSE: 0})
        vid = conn.execute("SELECT id FROM machine_variables WHERE source_id = ? AND nom = ?",
                           (sid, VITESSE)).fetchone()[0]
        ms.modifier_variable(conn, vid, {"role": "vitesse"})
    L = ms.MARQUEUR_LECTURE
    # Ancien collecteur, sans marqueur : 800 s sans valeur ne font pas de trou.
    _envoyer(sid, [(-1000, VITESSE, 100), (-900, VITESSE, 0)])
    _envoyer(sid, [(-100, VITESSE, 0.5), (0, VITESSE, 100)])
    # Collecteur 1.3 : arrêt à 60, dernière lecture à 90, plus rien jusqu'à 600.
    _envoyer(sid, [(0, L, 1), (30, L, 1), (60, VITESSE, 0), (60, L, 1), (90, L, 1)])
    _envoyer(sid, [(600, L, 1), (600, VITESSE, 0)])
    # Tampon rejoué après une coupure du VPS : les marqueurs couvrent, pas de trou.
    _envoyer(sid, [(630, L, 1), (660, L, 1), (690, L, 1), (700, VITESSE, 100), (720, L, 1)])
    # Arrêt en cours au moment où le collecteur se tait.
    _envoyer(sid, [(750, VITESSE, 0), (750, L, 1), (780, L, 1)])

    evs = _evenements(sid)
    vues = [(e["type"], e["debut_ms"] - T0, None if e["fin_ms"] is None else e["fin_ms"] - T0,
             e["debut_connu"], e["fin_connue"]) for e in evs]
    assert vues == [
        ("arret", -900_000, 0, 1, 1),
        ("arret", 60_000, 90_000, 1, 0),          # coupé par le trou, fin inconnue
        ("trou", 90_000, 600_000, 1, 1),
        ("arret", 600_000, 700_000, 0, 1),        # début inconnu : « ≤ 600 »
        ("arret", 750_000, None, 1, 1),
    ], vues
    # Rejouer le même lot ne recrée rien.
    _envoyer(sid, [(600, L, 1), (600, VITESSE, 0)])
    assert len(_evenements(sid)) == len(evs)

    with get_db() as conn:
        r = ms.arrets_du_jour(conn, sid, JOUR, maintenant_ms=T0 + 1_000_000)
    par_debut = {a["debut_ms"] - T0: a for a in r["arrets"]}
    assert par_debut[60_000]["fin_connue"] is False and par_debut[60_000]["duree_s"] == 30
    assert par_debut[600_000]["debut_connu"] is False
    en_cours = par_debut[750_000]
    assert en_cours["en_cours"] and not en_cours["fin_connue"] and en_cours["duree_s"] == 30, en_cours
    assert [(t["debut_ms"] - T0, t["en_cours"]) for t in r["trous"]] == [
        (90_000, False), (780_000, True)], r["trous"]
    # Les trous ne comptent pas dans la durée d'arrêt du jour.
    assert r["total"]["duree_s"] == 900 + 30 + 100 + 30, r["total"]


def test_rapprocher_regles():
    d = datetime(2026, 12, 17, 10, 0, 0)
    s = lambda m, op, cat: {"quand": d + timedelta(minutes=m), "operation": op, "code": "",
                            "categorie": cat, "operateur": "x"}
    # Opération d'arrêt en cours au début de l'arrêt : justifié.
    j, _ = ms.rapprocher([s(-3, "Changement bobines", "calage")], d, d + timedelta(minutes=4))
    assert j and j["operation"] == "Changement bobines"
    # Saisie trop ancienne (plus de 8 h) : ne justifie rien.
    j, v = ms.rapprocher([s(-600, "Nettoyage", "nettoyage")], d, d + timedelta(minutes=4))
    assert j is None and v is None
    # Saisie dans la marge après la fin : justifié ; au-delà : non.
    j, _ = ms.rapprocher([s(-30, "Production", "production"), s(8, "Casse bande", "arret")],
                         d, d + timedelta(minutes=4))
    assert j and j["operation"] == "Casse bande"
    j, _ = ms.rapprocher([s(-30, "Production", "production"), s(12, "Casse bande", "arret")],
                         d, d + timedelta(minutes=4))
    assert j is None


def test_api_droits():
    from fastapi.testclient import TestClient
    import main
    from app.services.auth_service import create_session

    with get_db() as c:
        for email, role in (("sa-arrets@local", "superadmin"), ("fab-arrets@local", "fabrication")):
            c.execute("INSERT OR IGNORE INTO users (email, nom, password_hash, role, actif, created_at) "
                      "VALUES (?, ?, 'x', ?, 1, '2026-01-01')", (email, email, role))
        c.commit()
        sa = c.execute("SELECT id FROM users WHERE email='sa-arrets@local'").fetchone()[0]
        fab = c.execute("SELECT id FROM users WHERE email='fab-arrets@local'").fetchone()[0]
    cl_sa, cl_fab = TestClient(main.app), TestClient(main.app)
    cl_sa.cookies.set("sifa_token", create_session(sa))
    cl_fab.cookies.set("sifa_token", create_session(fab))
    sid, _ = _source_c2()

    assert cl_fab.get(f"/api/machine/arrets?source_id={sid}").status_code == 403
    r = cl_sa.get(f"/api/machine/arrets?source_id={sid}&jour={JOUR}")
    assert r.status_code == 200 and r.json()["total"]["nb"] >= 2, r.text
    assert cl_sa.get(f"/api/machine/arrets?source_id={sid}").status_code == 200
    assert cl_sa.get("/api/machine/arrets?source_id=999999").status_code == 404
    assert cl_sa.get(f"/api/machine/arrets?source_id={sid}&jour=hier").status_code == 400
    r = cl_sa.patch(f"/api/machine/sources/{sid}", json={"arret_duree_min_s": 45})
    assert r.status_code == 200 and r.json()["arret_duree_min_s"] == 45, r.text
    assert cl_sa.patch(f"/api/machine/sources/{sid}", json={"arret_vitesse_max": -1}).status_code == 400


if __name__ == "__main__":
    for nom, fn in list(globals().items()):
        if nom.startswith("test_") and callable(fn):
            fn()
            print("ok ", nom)
    print("Tous les cas passent.")
