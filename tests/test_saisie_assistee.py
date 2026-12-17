"""
Saisie assistée par l'automate (app/services/saisie_assistee.py).

- la machine propose, une personne valide : rien n'entre dans la saisie
  avant la validation ;
- « machine repartie » : après un début de dossier ou un calage, la
  première marche d'au moins `marche_stable_s` (micro-arrêts compris) est
  proposée en production, à l'heure où la machine est repartie ;
- un arrêt non saisi devient une ligne d'arrêt à son début et une reprise à
  sa fin, au nom du conducteur et sur le dossier de la saisie en vigueur ;
- une proposition validée deux fois, ou dépassée par une saisie faite
  entre-temps, est refusée (jamais de doublon) ; sans saisie en vigueur, pas
  de conducteur, pas d'écriture ;
- métrage et vitesse moyenne depuis la saisie en cours, d'après le compteur ;
- routes réservées, 409 sur une proposition qui ne tient plus.

Lancer : python3 tests/test_saisie_assistee.py
"""
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="mysifa_saisie_assistee_")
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
from app.services import machine_signaux as ms  # noqa: E402
from app.services import saisie_assistee as sa  # noqa: E402
from config import FUSEAU_HORAIRE  # noqa: E402

TZ = ZoneInfo(FUSEAU_HORAIRE)
HIER = (datetime.now(TZ) - timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
T0 = int(HIER.timestamp() * 1000)
JOUR = HIER.strftime("%Y-%m-%d")
V, CPT = "iVitesse", "rCompteurTotal"
OPERATEUR, DOSSIER = "913 - Conducteur test", "D-ASSIST"


def _ms(s):
    return T0 + int(s * 1000)


def _heure(s):
    return datetime.fromtimestamp(_ms(s) / 1000, TZ).strftime("%Y-%m-%dT%H:%M:%S")


_N = 0


def _source():
    """Une source neuve sur une machine sans autre source, vitesse + compteur."""
    global _N
    _N += 1
    with get_db() as conn:
        conn.execute("INSERT INTO machines (nom, code, actif) VALUES (?, ?, 1)",
                     (f"Machine essai {_N}", f"ESSAI{_N}"))
        conn.commit()
        m = conn.execute("SELECT id, nom FROM machines WHERE code = ?", (f"ESSAI{_N}",)).fetchone()
        sid = ms.creer_source(conn, m["id"], {"libelle": "Essai saisie assistée",
                                               "adresse": "opc.tcp://10.0.0.7:4840"})
        ms.declarer_variables(conn, sid, {V: 0, CPT: 0.0})
        ids = {r["nom"]: r["id"] for r in conn.execute(
            "SELECT id, nom FROM machine_variables WHERE source_id = ?", (sid,))}
        ms.modifier_variable(conn, ids[V], {"role": "vitesse"})
        ms.modifier_variable(conn, ids[CPT], {"role": "compteur", "unite": "m"})
        return sid, m["nom"]


def _envoyer(sid, points):
    with get_db() as conn:
        ms.enregistrer_lot(conn, sid, [{"n": n, "t": _ms(s), "v": v} for s, n, v in points],
                           "POSTE-TEST", "1.3", maintenant_ms=T0 + 3_600_000, automate_ok=True)


def _saisie(machine, s, operation, code, categorie):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO production_data (operateur, date_operation, operation, operation_code, "
            "operation_category, machine, no_dossier, client, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}')",
            (OPERATEUR, _heure(s), operation, code, categorie, machine, DOSSIER, "Client test"))
        conn.commit()


def _lignes(machine):
    with get_db() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT date_operation, operation, operation_code, operation_category, operateur, "
            "no_dossier, client, est_manuel, modifie_note FROM production_data "
            "WHERE machine = ? ORDER BY date_operation, id", (machine,))]


def test_scenario_complet():
    sid, machine = _source()
    _saisie(machine, -600, "01 - Démarrer un dossier", "01", "personnel")
    # Calage : arrêt jusqu'à 0, 60 s de marche, arrêt 60 → 200, puis marche
    # stable (micro-arrêt de 10 s à 400, sans effet), arrêt 600 → 700.
    _envoyer(sid, [(-600, V, 0), (-600, CPT, 1000.0), (0, V, 50), (60, V, 0),
                   (200, V, 100), (200, CPT, 1100.0)])
    with get_db() as conn:
        e = sa.etat_saisie(conn, sid, maintenant_ms=_ms(300))
    assert e["saisie"]["code"] == "01" and e["saisie"]["operateur"] == OPERATEUR, e
    assert e["proposition"] is None, "100 s de marche : pas encore stable (120 s)"

    _envoyer(sid, [(400, V, 0), (410, V, 100), (500, CPT, 1300.0)])
    with get_db() as conn:
        e = sa.etat_saisie(conn, sid, maintenant_ms=_ms(500))
    p = e["proposition"]
    assert p and p["debut_ms"] == _ms(200) and p["code"] == "03", e
    assert p["operation"].startswith("03 - "), p
    assert _lignes(machine)[-1]["operation_code"] == "01", "rien d'écrit avant validation"

    with get_db() as conn:
        try:
            sa.valider_reprise(conn, sid, _ms(199), "Validateur", maintenant_ms=_ms(500))
        except sa.Conflit:
            pass
        else:
            raise AssertionError("heure qui n'est plus proposée acceptée")
        sa.valider_reprise(conn, sid, _ms(200), "Validateur", maintenant_ms=_ms(500))
        try:
            sa.valider_reprise(conn, sid, _ms(200), "Validateur", maintenant_ms=_ms(500))
        except sa.Conflit:
            pass
        else:
            raise AssertionError("reprise validée deux fois")
    der = _lignes(machine)[-1]
    assert der["date_operation"] == _heure(200) and der["operation_code"] == "03", der
    assert der["operateur"] == OPERATEUR and der["no_dossier"] == DOSSIER, der
    assert der["client"] == "Client test" and der["est_manuel"] == 1, der
    assert "Validateur" in der["modifie_note"], der

    # Arrêt 600 → 700, non saisi (production en vigueur).
    _envoyer(sid, [(600, V, 0), (700, V, 100), (800, CPT, 1500.0)])
    with get_db() as conn:
        jour = ms.arrets_du_jour(conn, sid, JOUR, maintenant_ms=_ms(800))
    a = next(x for x in jour["arrets"] if x["debut_ms"] == _ms(600))
    assert a["saisie"] is None and a["en_vigueur"]["operateur"] == OPERATEUR, a
    with get_db() as conn:
        try:
            sa.valider_arret(conn, sid, a["id"], "03", "Validateur", maintenant_ms=_ms(800))
        except ValueError:
            pass
        else:
            raise AssertionError("code de production accepté pour un arrêt")
        ids = sa.valider_arret(conn, sid, a["id"], "51", "Validateur", maintenant_ms=_ms(800))
        assert len(ids) == 2
        try:
            sa.valider_arret(conn, sid, a["id"], "51", "Validateur", maintenant_ms=_ms(800))
        except sa.Conflit:
            pass
        else:
            raise AssertionError("arrêt validé deux fois")
    fin = _lignes(machine)[-2:]
    assert [(l["date_operation"], l["operation_code"], l["operation_category"]) for l in fin] == [
        (_heure(600), "51", "arret"), (_heure(700), "88", "production")], fin
    assert all(l["operateur"] == OPERATEUR and l["no_dossier"] == DOSSIER for l in fin)
    with get_db() as conn:
        jour = ms.arrets_du_jour(conn, sid, JOUR, maintenant_ms=_ms(800))
        e = sa.etat_saisie(conn, sid, maintenant_ms=_ms(800))
    a = next(x for x in jour["arrets"] if x["debut_ms"] == _ms(600))
    assert a["saisie"] and a["saisie"]["code"] == "51", "l'arrêt est désormais saisi"
    # Saisie en vigueur : la reprise de 700 ; compteur 1300 (dernier ≤ 700) → 1500.
    s = e["saisie"]
    assert s["code"] == "88" and s["metres"] == 200 and s["depuis_s"] == 100, s
    assert s["vitesse_moyenne"] == 120, s
    assert e["proposition"] is None, "production en vigueur : rien à proposer"


def test_arret_pendant_reprise_proposee():
    """Un arrêt saisi par le conducteur, la machine repart : reprise proposée."""
    sid, machine = _source()
    _saisie(machine, 0, "03 - Production", "03", "production")
    _envoyer(sid, [(0, V, 100), (100, V, 0)])
    _saisie(machine, 110, "53 - Casse bande", "53", "arret")
    _envoyer(sid, [(300, V, 90)])
    with get_db() as conn:
        e = sa.etat_saisie(conn, sid, maintenant_ms=_ms(380))
        assert e["proposition"] is None, e
        e = sa.etat_saisie(conn, sid, maintenant_ms=_ms(450))
    assert e["proposition"]["code"] == "88" and e["proposition"]["debut_ms"] == _ms(300), e


def test_sans_conducteur():
    sid, machine = _source()
    _envoyer(sid, [(0, V, 100), (100, V, 0), (200, V, 100)])
    with get_db() as conn:
        jour = ms.arrets_du_jour(conn, sid, JOUR, maintenant_ms=_ms(300))
        a = jour["arrets"][-1]
        assert sa.etat_saisie(conn, sid, maintenant_ms=_ms(300)) == {"saisie": None, "proposition": None}
        try:
            sa.valider_arret(conn, sid, a["id"], "51", "Validateur", maintenant_ms=_ms(300))
        except sa.Conflit as ex:
            assert "conducteur inconnu" in str(ex)
        else:
            raise AssertionError("arrêt écrit sans conducteur")
    assert _lignes(machine) == []


def test_premiere_marche_stable():
    f = sa.premiere_marche_stable
    assert f([], 0, 100_000, 120) is None
    assert f([], 0, 130_000, 120) == 0
    assert f([(0, 50_000, "arret")], 0, 200_000, 120) == 50_000
    assert f([(10_000, 20_000, "arret"), (100_000, 110_000, "trou")], 0, 300_000, 60) == 20_000
    assert f([(10_000, 20_000, "arret"), (100_000, 300_000, "arret")], 0, 300_000, 120) is None


def test_api():
    from fastapi.testclient import TestClient
    import main
    from app.services.auth_service import create_session

    sid, machine = _source()
    now = int(datetime.now(TZ).timestamp() * 1000)
    il_y_a = lambda s: datetime.fromtimestamp((now - s * 1000) / 1000, TZ).strftime("%Y-%m-%dT%H:%M:%S")
    with get_db() as conn:
        conn.execute(
            "INSERT INTO production_data (operateur, date_operation, operation, operation_code, "
            "operation_category, machine, no_dossier, data) VALUES (?, ?, '03 - Production', '03', "
            "'production', ?, ?, '{}')", (OPERATEUR, il_y_a(900), machine, DOSSIER))
        ms.enregistrer_lot(conn, sid, [{"n": V, "t": now - 600_000, "v": 100},
                                       {"n": V, "t": now - 500_000, "v": 0},
                                       {"n": V, "t": now - 400_000, "v": 100}],
                           "POSTE-TEST", "1.3", automate_ok=True)
        for email, role in (("sa-assist@local", "superadmin"), ("fab-assist@local", "fabrication")):
            conn.execute("INSERT OR IGNORE INTO users (email, nom, password_hash, role, actif, created_at) "
                         "VALUES (?, ?, 'x', ?, 1, '2026-01-01')", (email, "Nom " + role, role))
        conn.commit()
        sa_id = conn.execute("SELECT id FROM users WHERE email='sa-assist@local'").fetchone()[0]
        fab_id = conn.execute("SELECT id FROM users WHERE email='fab-assist@local'").fetchone()[0]
    cl_sa, cl_fab = TestClient(main.app), TestClient(main.app)
    cl_sa.cookies.set("sifa_token", create_session(sa_id))
    cl_fab.cookies.set("sifa_token", create_session(fab_id))

    r = cl_sa.get(f"/api/machine/arrets?source_id={sid}")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["saisie"]["operateur"] == OPERATEUR and any(c["code"] == "51" for c in d["codes_arret"]), d
    arret = d["arrets"][-1]
    corps = {"source_id": sid, "evenement_id": arret["id"], "code": "51"}
    assert cl_fab.post("/api/machine/saisie-assistee/arret", json=corps).status_code == 403
    r = cl_sa.post("/api/machine/saisie-assistee/arret", json=corps)
    assert r.status_code == 200 and len(r.json()["ids"]) == 2, r.text
    assert r.json()["lignes"][0]["operateur"] == OPERATEUR
    assert cl_sa.post("/api/machine/saisie-assistee/arret", json=corps).status_code == 409
    assert cl_sa.post("/api/machine/saisie-assistee/reprise",
                      json={"source_id": sid, "debut_ms": 1}).status_code == 409
    assert cl_sa.post("/api/machine/saisie-assistee/arret",
                      json={**corps, "evenement_id": 999999}).status_code == 404
    r = cl_sa.patch(f"/api/machine/sources/{sid}", json={"marche_stable_s": 5})
    assert r.status_code == 400, r.text
    r = cl_sa.patch(f"/api/machine/sources/{sid}", json={"marche_stable_s": 90})
    assert r.status_code == 200 and r.json()["marche_stable_s"] == 90, r.text


if __name__ == "__main__":
    for nom, fn in list(globals().items()):
        if nom.startswith("test_") and callable(fn):
            fn()
            print("ok ", nom)
    print("Tous les cas passent.")
