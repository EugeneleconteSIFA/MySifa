"""
Données machine (OPC UA) : ce que la réception doit garantir.

Étude : docs/donnees-machine-opcua.md. Le point qui prime : rien n'est écrasé.

- la migration crée le référentiel, seed la source de la machine « C2 » si
  elle existe, et se rejoue sans doublon ;
- un lot est rangé dans la base BRUTE séparée, jamais dans production.db ;
- un renvoi (tampon du collecteur après coupure) n'ajoute rien et ne remplace
  RIEN, même si la valeur renvoyée diffère pour le même horodatage ;
- la dernière valeur connue n'avance que vers plus récent ;
- une variable inconnue est déclarée avec un rôle deviné, mais une variable
  déjà qualifiée dans Paramètres n'est jamais modifiée ;
- `enregistrer = 0` : la valeur alimente le direct, pas l'historique ;
- horodatages futurs, trop anciens, types invalides : rejetés, pas stockés ;
- saisies de production et `machines.dernier_metrage` intacts ;
- la purge ne retire que ce qui dépasse la rétention ;
- l'API : portée `machine:write` exigée, clé révoquée refusée, source
  désactivée refusée, et la route est exclue du journal d'audit.

Lancer : python3 tests/test_machine_signaux.py
"""
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="mysifa_machine_")
os.environ["MACHINE_SIGNAUX_DB"] = os.path.join(_TMP, "hist.db")
os.environ["MACHINE_SIGNAUX_BRUTS_DB"] = os.path.join(_TMP, "bruts.db")

import _base_temporaire  # noqa: E402,F401  — base jetable, avant tout le reste

import hashlib  # noqa: E402
import importlib.util  # noqa: E402
import sqlite3  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

import database  # noqa: E402,F401  — migrations jouées sur la base jetable
from database import get_db  # noqa: E402
from config import DB_PATH, MACHINE_SIGNAUX_BRUTS_DB, MACHINE_SIGNAUX_DB  # noqa: E402
from app.services import machine_signaux as ms  # noqa: E402

MIG = RACINE / "app/core/migrations/2026_12_16_machine_signaux_referentiel.py"
NOW = int(time.time() * 1000)


def _mig():
    spec = importlib.util.spec_from_file_location("mig_machine", MIG)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _source_c2():
    with get_db() as conn:
        r = conn.execute(
            "SELECT s.id FROM machine_sources s JOIN machines m ON m.id = s.machine_id "
            "WHERE m.code = 'C2' AND s.protocole = 'opcua' ORDER BY s.id"
        ).fetchone()
        return r["id"]


def _bruts(sql, args=()):
    c = sqlite3.connect(MACHINE_SIGNAUX_BRUTS_DB)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def _hist(sql, args=()):
    c = sqlite3.connect(MACHINE_SIGNAUX_DB)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def _var_id(sid, nom):
    with get_db() as conn:
        return conn.execute(
            "SELECT id FROM machine_variables WHERE source_id=? AND nom=?", (sid, nom)
        ).fetchone()["id"]


def test_chemins_separes():
    assert os.path.abspath(MACHINE_SIGNAUX_DB) != os.path.abspath(DB_PATH)
    assert os.path.abspath(MACHINE_SIGNAUX_BRUTS_DB) != os.path.abspath(DB_PATH)
    assert MACHINE_SIGNAUX_DB.startswith(_TMP) and MACHINE_SIGNAUX_BRUTS_DB.startswith(_TMP)


def test_migration_seed_et_rejeu():
    with get_db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO machines (nom, code, actif, dernier_metrage) "
            "VALUES ('Machine essai', 'C2', 1, 96948309)"
        )
        conn.commit()
        mig = _mig()
        mig.appliquer(conn)
        mig.appliquer(conn)
        n = conn.execute(
            "SELECT COUNT(*) FROM machine_sources s JOIN machines m ON m.id=s.machine_id "
            "WHERE m.code='C2' AND s.protocole = 'opcua'"
        ).fetchone()[0]
    assert n == 1, n
    vide = sqlite3.connect(":memory:")
    vide.execute("CREATE TABLE machines (id INTEGER PRIMARY KEY, code TEXT)")
    _mig().appliquer(vide)
    assert vide.execute("SELECT COUNT(*) FROM machine_sources").fetchone()[0] == 0


def test_lot_range_hors_production_db():
    sid = _source_c2()
    with get_db() as conn:
        avant_prod = conn.execute("SELECT COUNT(*) FROM production_data").fetchone()[0]
        metrage_avant = conn.execute(
            "SELECT dernier_metrage FROM machines WHERE code='C2'").fetchone()[0]
        # La migration machine_variables_affichage en a déjà déclaré certaines.
        deja = conn.execute(
            "SELECT COUNT(*) FROM machine_variables WHERE source_id=? AND nom IN "
            "('iActualPressSpeed_mmi','rCurrentRollDiameter_mmi',"
            "'bGuardOpenedTurretKnifeAreaAlm','rTotalProductionCount_mmi')", (sid,)).fetchone()[0]
        bilan = ms.enregistrer_lot(conn, sid, [
            {"n": "iActualPressSpeed_mmi", "t": NOW - 3000, "v": 117},
            {"n": "iActualPressSpeed_mmi", "t": NOW - 2000, "v": 118},
            {"n": "rCurrentRollDiameter_mmi", "t": NOW - 2000, "v": 16.2},
            {"n": "bGuardOpenedTurretKnifeAreaAlm", "t": NOW - 1000, "v": True},
            {"n": "rTotalProductionCount_mmi", "t": NOW - 1000, "v": float("nan")},
        ], collecteur="poste-test", version="0.1")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        apres_prod = conn.execute("SELECT COUNT(*) FROM production_data").fetchone()[0]
        metrage = conn.execute("SELECT dernier_metrage FROM machines WHERE code='C2'").fetchone()[0]
    assert bilan["enregistres"] == 5 and bilan["nb_rejets"] == 0, bilan
    assert bilan["variables_creees"] == 4 - deja, (bilan, deja)
    assert "signaux" not in tables and "courant" not in tables
    assert avant_prod == apres_prod
    assert metrage == metrage_avant
    assert _bruts("SELECT COUNT(*) FROM signaux")[0][0] == 5
    nan_id = _var_id(sid, "rTotalProductionCount_mmi")
    assert _bruts("SELECT valeur FROM signaux WHERE variable_id=?", (nan_id,))[0][0] is None
    alm = _var_id(sid, "bGuardOpenedTurretKnifeAreaAlm")
    with get_db() as conn:
        role = conn.execute("SELECT role FROM machine_variables WHERE id=?", (alm,)).fetchone()[0]
    assert role == "alarme"


def test_renvoi_ne_remplace_rien():
    sid = _source_c2()
    vid = _var_id(sid, "iActualPressSpeed_mmi")
    with get_db() as conn:
        bilan = ms.enregistrer_lot(conn, sid, [
            {"n": "iActualPressSpeed_mmi", "t": NOW - 2000, "v": 999},
            {"n": "iActualPressSpeed_mmi", "t": NOW - 3000, "v": 999},
        ])
    assert bilan["enregistres"] == 0 and bilan["deja_recus"] == 2, bilan
    vals = _bruts("SELECT ts_ms, valeur FROM signaux WHERE variable_id=? ORDER BY ts_ms", (vid,))
    assert vals == [(NOW - 3000, 117), (NOW - 2000, 118)], vals


def test_courant_n_avance_que():
    sid = _source_c2()
    vid = _var_id(sid, "iActualPressSpeed_mmi")
    assert _hist("SELECT valeur FROM courant WHERE variable_id=?", (vid,))[0][0] == 118
    with get_db() as conn:
        ms.enregistrer_lot(conn, sid, [{"n": "iActualPressSpeed_mmi", "t": NOW - 60_000, "v": 50}])
    assert _hist("SELECT valeur FROM courant WHERE variable_id=?", (vid,))[0][0] == 118
    with get_db() as conn:
        ms.enregistrer_lot(conn, sid, [{"n": "iActualPressSpeed_mmi", "t": NOW, "v": 120}])
    assert _hist("SELECT valeur FROM courant WHERE variable_id=?", (vid,))[0][0] == 120


def test_variable_qualifiee_jamais_modifiee():
    sid = _source_c2()
    with get_db() as conn:
        conn.execute(
            "UPDATE machine_variables SET libelle='Vitesse', unite='m/min', role='vitesse', "
            "bande_morte=0.5 WHERE source_id=? AND nom='iActualPressSpeed_mmi'", (sid,))
        conn.commit()
        ms.enregistrer_lot(conn, sid, [{"n": "iActualPressSpeed_mmi", "t": NOW + 1, "v": True}])
        r = conn.execute(
            "SELECT libelle, unite, role, bande_morte, type_valeur FROM machine_variables "
            "WHERE source_id=? AND nom='iActualPressSpeed_mmi'", (sid,)).fetchone()
    assert tuple(r) == ("Vitesse", "m/min", "vitesse", 0.5, "int"), tuple(r)


def test_non_enregistree_alimente_le_direct_seulement():
    sid = _source_c2()
    with get_db() as conn:
        ms.enregistrer_lot(conn, sid, [{"n": "bClearFaultsPB_mmi", "t": NOW - 500, "v": False}])
        conn.execute("UPDATE machine_variables SET enregistrer=0 WHERE source_id=? "
                     "AND nom='bClearFaultsPB_mmi'", (sid,))
        conn.commit()
        bilan = ms.enregistrer_lot(conn, sid, [{"n": "bClearFaultsPB_mmi", "t": NOW, "v": True}])
    vid = _var_id(sid, "bClearFaultsPB_mmi")
    assert bilan["non_enregistres"] == 1, bilan
    assert _bruts("SELECT COUNT(*) FROM signaux WHERE variable_id=?", (vid,))[0][0] == 1
    assert _hist("SELECT valeur FROM courant WHERE variable_id=?", (vid,))[0][0] == 1
    with get_db() as conn:
        role = conn.execute("SELECT role FROM machine_variables WHERE id=?", (vid,)).fetchone()[0]
    assert role == "commande"


def test_rejets():
    sid = _source_c2()
    with get_db() as conn:
        bilan = ms.enregistrer_lot(conn, sid, [
            {"n": "x1", "t": NOW + 10 * 60_000, "v": 1},
            {"n": "x2", "t": NOW - 91 * 86_400_000, "v": 1},
            {"n": "x3", "t": "hier", "v": 1},
            {"n": "x4", "t": NOW, "v": "a" * 201},
            {"n": "x5", "t": NOW, "v": [1, 2]},
            {"n": "", "t": NOW, "v": 1},
            {"n": "x6", "t": True, "v": 1},
        ])
        inconnues = conn.execute(
            "SELECT COUNT(*) FROM machine_variables WHERE nom LIKE 'x%'").fetchone()[0]
    assert bilan["nb_rejets"] == 7 and bilan["enregistres"] == 0, bilan
    assert inconnues == 0


def test_source_inconnue_inactive_lot_trop_gros():
    sid = _source_c2()
    with get_db() as conn:
        for exc, args in ((LookupError, (99999, [])),
                          (ValueError, (sid, [{"n": "a", "t": NOW, "v": 1}] * (ms.LOT_MAX + 1)))):
            try:
                ms.enregistrer_lot(conn, *args)
                raise AssertionError(f"{exc.__name__} attendue")
            except exc:
                pass
        conn.execute("UPDATE machine_sources SET actif=0 WHERE id=?", (sid,))
        conn.commit()
        try:
            ms.enregistrer_lot(conn, sid, [])
            raise AssertionError("PermissionError attendue")
        except PermissionError:
            pass
        conn.execute("UPDATE machine_sources SET actif=1 WHERE id=?", (sid,))
        conn.commit()


def test_purge_retention():
    sid = _source_c2()
    vid = _var_id(sid, "rCurrentRollDiameter_mmi")
    c = sqlite3.connect(MACHINE_SIGNAUX_BRUTS_DB)
    c.execute("INSERT INTO signaux VALUES (?, ?, ?)", (vid, NOW - 95 * 86_400_000, 9.9))
    c.commit()
    c.close()
    avant = _bruts("SELECT COUNT(*) FROM signaux")[0][0]
    n = ms.purger_bruts(NOW)
    apres = _bruts("SELECT COUNT(*) FROM signaux")[0][0]
    assert n == 1 and apres == avant - 1, (n, avant, apres)


def _client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routers import machine_signaux
    app = FastAPI()
    app.include_router(machine_signaux.router)
    return TestClient(app, raise_server_exceptions=True)


def _cle(nom, scopes, active=1):
    brute = "msk_test_" + nom
    with get_db() as conn:
        conn.execute(
            "INSERT INTO api_keys (name, key_prefix, key_hash, scopes, is_active, created_by) "
            "VALUES (?, ?, ?, ?, ?, 'test')",
            (nom, brute[:12], hashlib.sha256(brute.encode()).hexdigest(), scopes, active))
        conn.commit()
    return brute


def test_api():
    from app.routers import machine_signaux as rt
    from app.core.audit_taxonomy import SKIP_PREFIXES
    assert any("/api/bridge/machine/signaux".startswith(p) for p in SKIP_PREFIXES)
    rt._cache.clear()
    cli = _client()
    sid = _source_c2()
    bonne = _cle("collecteur", "machine:write")
    autre = _cle("erp", "erp:read,erp:write")
    revoquee = _cle("revoquee", "machine:write", active=0)
    corps = {"source_id": sid, "collecteur": "poste", "version": "0.1",
             "valeurs": [{"n": "iFestoonPosition_0_100_mmi", "t": NOW, "v": 30}]}

    assert cli.post("/api/bridge/machine/signaux", json=corps).status_code == 401
    assert cli.post("/api/bridge/machine/signaux", json=corps,
                    headers={"X-Api-Key": "msk_inconnue"}).status_code == 401
    assert cli.post("/api/bridge/machine/signaux", json=corps,
                    headers={"X-Api-Key": autre}).status_code == 403
    assert cli.post("/api/bridge/machine/signaux", json=corps,
                    headers={"X-Api-Key": revoquee}).status_code == 403

    r = cli.post("/api/bridge/machine/signaux", json=corps, headers={"X-Api-Key": bonne})
    assert r.status_code == 200 and r.json()["enregistres"] == 1, r.text
    r = cli.post("/api/bridge/machine/signaux", json=corps, headers={"X-Api-Key": bonne})
    assert r.json()["enregistres"] == 0 and r.json()["deja_recus"] == 1, r.text

    cfg = cli.get(f"/api/bridge/machine/config/{sid}", headers={"X-Api-Key": bonne})
    assert cfg.status_code == 200, cfg.text
    noms = {v["nom"] for v in cfg.json()["variables"]}
    assert "iFestoonPosition_0_100_mmi" in noms and cfg.json()["adresse"].startswith("opc.tcp://")
    assert cli.get("/api/bridge/machine/config/99999",
                   headers={"X-Api-Key": bonne}).status_code == 404

    with get_db() as conn:
        conn.execute("UPDATE machine_sources SET actif=0 WHERE id=?", (sid,))
        conn.commit()
    r = cli.post("/api/bridge/machine/signaux", json=corps, headers={"X-Api-Key": bonne})
    assert r.status_code == 409, r.text
    with get_db() as conn:
        conn.execute("UPDATE machine_sources SET actif=1 WHERE id=?", (sid,))
        conn.commit()


if __name__ == "__main__":
    for nom, fn in list(globals().items()):
        if nom.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {nom}")
