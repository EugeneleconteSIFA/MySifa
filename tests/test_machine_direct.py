"""
Données machine (OPC UA) : vue en direct et référentiel (étape 4).

Étude : docs/donnees-machine-opcua.md.

- la migration `machine_variables_affichage` ajoute les colonnes d'affichage,
  qualifie les variables de la Cohésio 2 (libellés français, tuiles, objectif)
  et ne réécrit JAMAIS une variable déjà qualifiée ; elle se rejoue ;
- l'état en direct dit : jamais reçu, collecteur muet, automate injoignable,
  en production, à l'arrêt ; les alarmes actives seules, en français ;
- le battement (lot vide) rafraîchit le collecteur sans rien ranger ;
- les rôles qui n'ont pas accès reçoivent 403, en lecture comme en édition ;
- l'édition refuse un rôle inconnu, une adresse invalide, un objectif pris
  dans une autre source, et ne touche jamais au nom automate ;
- la route est rattachée au journal (module « machine_signaux ») ;
- rien de tout cela n'écrit dans production_data.

Lancer : python3 tests/test_machine_direct.py
"""
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="mysifa_machine_direct_")
os.environ["MACHINE_SIGNAUX_DB"] = os.path.join(_TMP, "hist.db")
os.environ["MACHINE_SIGNAUX_BRUTS_DB"] = os.path.join(_TMP, "bruts.db")

import _base_temporaire  # noqa: E402,F401  — base jetable, avant tout le reste

import importlib.util  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from datetime import datetime, timedelta  # noqa: E402
from pathlib import Path  # noqa: E402

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

import database  # noqa: E402,F401  — migrations jouées sur la base jetable
from database import get_db  # noqa: E402
from app.services import machine_signaux as ms  # noqa: E402

MIG = RACINE / "app/core/migrations/2026_12_16_machine_variables_affichage.py"
NOW = int(time.time() * 1000)


def _mig():
    spec = importlib.util.spec_from_file_location("mig_affichage", MIG)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _source_c2():
    with get_db() as conn:
        r = conn.execute(
            "SELECT s.id FROM machine_sources s JOIN machines m ON m.id = s.machine_id "
            "WHERE m.code = 'C2' AND s.protocole = 'opcua' ORDER BY s.id").fetchone()
        return r["id"] if r else None


def _var(sid, nom):
    with get_db() as conn:
        return dict(conn.execute(
            "SELECT * FROM machine_variables WHERE source_id = ? AND nom = ?", (sid, nom)).fetchone())


def _lot(sid, valeurs, automate_ok=True, ts=None):
    t = ts or int(time.time() * 1000)
    with get_db() as conn:
        return ms.enregistrer_lot(conn, sid, [{"n": n, "t": t, "v": v} for n, v in valeurs.items()],
                                  "POSTE-TEST", "1.1", automate_ok=automate_ok)


def _etat(sid, maintenant=None):
    with get_db() as conn:
        for s in ms.etat_direct(conn, maintenant=maintenant):
            if s["source_id"] == sid:
                return s
    return None


def test_migration_qualifie_sans_reecrire():
    sid = _source_c2()
    assert sid, "la base jetable doit avoir la machine C2 et sa source"
    v = _var(sid, "iActualPressSpeed_mmi")
    assert (v["libelle"], v["unite"], v["role"], v["afficher"]) == ("Vitesse", "m/min", "vitesse", 1), v
    rouleau = _var(sid, "rCurrentProductOrLenghtCount_mmi")
    cible = _var(sid, "iProductOrLengthCountDesired_mmi")
    assert rouleau["cible_variable_id"] == cible["id"]
    assert _var(sid, "bEstopAlm")["libelle"] == "Arrêt d'urgence"
    assert _var(sid, "bActiveAlarms_mmi")["role"] == "mesure"   # agrégat, pas une alarme
    with get_db() as conn:
        n_alarmes = conn.execute("SELECT COUNT(*) FROM machine_variables WHERE source_id=? AND role='alarme'",
                                 (sid,)).fetchone()[0]
    assert n_alarmes == 77, n_alarmes

    # Qualifiée à la main dans Paramètres : le rejeu ne la touche pas.
    with get_db() as conn:
        ms.modifier_variable(conn, v["id"], {"libelle": "Vitesse presse", "afficher": False})
        _mig().appliquer(conn)
        _mig().appliquer(conn)
        n = conn.execute("SELECT COUNT(*) FROM machine_variables WHERE source_id=? AND nom='bEstopAlm'",
                         (sid,)).fetchone()[0]
    v2 = _var(sid, "iActualPressSpeed_mmi")
    assert (v2["libelle"], v2["afficher"]) == ("Vitesse presse", 0), v2
    assert n == 1
    with get_db() as conn:
        ms.modifier_variable(conn, v["id"], {"libelle": "Vitesse", "afficher": True})


def test_statuts_et_alarmes():
    sid = _source_c2()
    assert _etat(sid)["statut"] == "jamais"

    with get_db() as conn:
        avant = conn.execute("SELECT COUNT(*) FROM production_data").fetchone()[0]
    _lot(sid, {"iActualPressSpeed_mmi": 117, "rCurrentProductOrLenghtCount_mmi": 607.0,
               "iProductOrLengthCountDesired_mmi": 2500, "bEstopAlm": False,
               "bGuardOpenedTurretKnifeAreaAlm": True, "bMaximumDiameterReachedWarn": True,
               "bActiveAlarms_mmi": True})
    e = _etat(sid)
    assert e["statut"] == "production", e["statut"]
    assert e["vitesse"]["valeur"] == 117 and e["vitesse"]["unite"] == "m/min"
    tuile = next(t for t in e["tuiles"] if t["libelle"] == "Rouleau en cours")
    assert (tuile["valeur"], tuile["cible"]) == (607.0, 2500), tuile
    libs = [a["libelle"] for a in e["alarmes"]]
    assert libs == ["Protection zone couteau de la tourelle ouverte", "Diamètre maximum atteint"], libs
    assert e["alarmes"][0]["role"] == "alarme" and e["alarmes"][1]["role"] == "avertissement"

    _lot(sid, {"iActualPressSpeed_mmi": 0, "bGuardOpenedTurretKnifeAreaAlm": False},
         ts=int(time.time() * 1000) + 1)
    e = _etat(sid)
    assert e["statut"] == "arret" and len(e["alarmes"]) == 1, e

    # Battement : lot vide, automate perdu ; rien de rangé.
    with get_db() as conn:
        r = ms.enregistrer_lot(conn, sid, [], "POSTE-TEST", "1.1", automate_ok=False)
    assert r["recus"] == 0 and r["enregistres"] == 0
    assert _etat(sid)["statut"] == "automate_injoignable"
    with get_db() as conn:
        ms.enregistrer_lot(conn, sid, [], "POSTE-TEST", "1.1", automate_ok=True)
    assert _etat(sid)["statut"] == "arret"
    # Un vieux collecteur (sans automate_ok) ne remet pas l'état à zéro.
    with get_db() as conn:
        ms.enregistrer_lot(conn, sid, [], "POSTE-TEST", "1.0")
    assert _etat(sid)["statut"] == "arret"

    plus_tard = datetime.now() + timedelta(seconds=ms.MACHINE_DIRECT_MUET_S + 5)
    assert _etat(sid, plus_tard)["statut"] == "collecteur_muet"

    with get_db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM production_data").fetchone()[0] == avant


def test_edition_refus():
    sid = _source_c2()
    v = _var(sid, "rCurrentRollDiameter_mmi")
    with get_db() as conn:
        for champs in ({"role": "inconnu"}, {"decimales": 9}, {"bande_morte": -1},
                       {"nom": "autre"}, {"source_id": 99}, {"cible_variable_id": v["id"]}):
            try:
                ms.modifier_variable(conn, v["id"], champs)
                raise AssertionError(f"accepté à tort : {champs}")
            except ValueError:
                pass
        for champs in ({"adresse": "http://x"}, {"intervalle_ms": 50}, {"libelle": " "}):
            try:
                ms.modifier_source(conn, sid, champs)
                raise AssertionError(f"accepté à tort : {champs}")
            except ValueError:
                pass
        # Objectif pris dans une autre source : refusé.
        m = conn.execute("SELECT id FROM machines WHERE code != 'C2' ORDER BY id LIMIT 1").fetchone()
        autre = ms.creer_source(conn, m["id"], {"libelle": "Presse", "adresse": "opc.tcp://192.0.2.1:4840"})
        conn.execute("INSERT INTO machine_variables (source_id, nom) VALUES (?, 'iX')", (autre,))
        conn.commit()
        ix = conn.execute("SELECT id FROM machine_variables WHERE source_id=? AND nom='iX'", (autre,)).fetchone()[0]
        try:
            ms.modifier_variable(conn, v["id"], {"cible_variable_id": ix})
            raise AssertionError("objectif d'une autre source accepté")
        except ValueError:
            pass
        try:
            ms.creer_source(conn, m["id"], {"libelle": "Doublon", "adresse": "opc.tcp://192.0.2.1:4840"})
            raise AssertionError("doublon de source accepté")
        except ValueError:
            pass
    assert _var(sid, "rCurrentRollDiameter_mmi")["nom"] == "rCurrentRollDiameter_mmi"


def test_api_droits():
    from fastapi.testclient import TestClient
    import main
    from app.services.auth_service import create_session
    from app.core.audit_taxonomy import resolve_module

    assert resolve_module("/api/machine/variables/3") == "machine_signaux"
    with get_db() as c:
        for email, role in (("sa-direct@local", "superadmin"), ("fab-direct@local", "fabrication")):
            c.execute("INSERT OR IGNORE INTO users (email, nom, password_hash, role, actif, created_at) "
                      "VALUES (?, ?, 'x', ?, 1, '2026-01-01')", (email, email, role))
        c.commit()
        sa = c.execute("SELECT id FROM users WHERE email='sa-direct@local'").fetchone()[0]
        fab = c.execute("SELECT id FROM users WHERE email='fab-direct@local'").fetchone()[0]
    cl_sa, cl_fab = TestClient(main.app), TestClient(main.app)
    cl_sa.cookies.set("sifa_token", create_session(sa))
    cl_fab.cookies.set("sifa_token", create_session(fab))
    sid = _source_c2()

    assert cl_fab.get("/api/machine/direct").status_code == 403
    assert cl_fab.get("/api/machine/sources").status_code == 403
    v = _var(sid, "rCurrentRollDiameter_mmi")
    assert cl_fab.patch(f"/api/machine/variables/{v['id']}", json={"libelle": "x"}).status_code == 403

    r = cl_sa.get("/api/machine/direct")
    assert r.status_code == 200 and any(s["source_id"] == sid for s in r.json()["sources"]), r.text
    r = cl_sa.get(f"/api/machine/sources/{sid}/variables")
    assert r.status_code == 200 and len(r.json()["variables"]) >= 100, r.text
    r = cl_sa.patch(f"/api/machine/variables/{v['id']}", json={"libelle": "Diamètre", "decimales": 2})
    assert r.status_code == 200 and r.json()["libelle"] == "Diamètre", r.text
    assert cl_sa.patch(f"/api/machine/variables/{v['id']}", json={"role": "x"}).status_code == 400
    assert cl_sa.patch("/api/machine/variables/999999", json={"libelle": "x"}).status_code == 404
    with get_db() as c:
        n = c.execute("SELECT COUNT(*) FROM audit_logs WHERE module='machine_signaux'").fetchone()[0]
    assert n >= 1, "modification non journalisée"

    page = cl_sa.get("/fabrication").text
    assert "const MACHINE_DIRECT_OUVERT = true;" in page
    assert "const MACHINE_DIRECT_OUVERT = false;" in cl_fab.get("/fabrication").text
    prod = cl_sa.get("/prod").text
    assert "window.__MACHINE_DIRECT__=true;" in prod, "drapeau MyProd non injecté"


def test_libelle_par_defaut():
    assert ms.libelle_par_defaut("bGuardOpenedFestoonFrontDoorAlm") == "Guard opened festoon front door"
    assert ms.libelle_par_defaut("b1stRewindDriveFaultAlm") == "1st rewind drive fault"
    assert ms.libelle_par_defaut("iActualPressSpeed_mmi") == "Actual press speed"


if __name__ == "__main__":
    for nom, fn in list(globals().items()):
        if nom.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {nom}")
