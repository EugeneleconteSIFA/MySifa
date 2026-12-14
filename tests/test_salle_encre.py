"""Salle d'encre : plan, étagères et inventaire des encres en pots.

    python3 tests/test_salle_encre.py
"""
import importlib.util
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services import salle_encre as svc  # noqa: E402

_DIR = os.path.join(os.path.dirname(__file__), "..", "app", "core", "migrations")


def _mig(nom):
    spec = importlib.util.spec_from_file_location("m_" + nom, os.path.join(_DIR, nom))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _base():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE matieres_premieres (id INTEGER PRIMARY KEY, categorie TEXT, reference TEXT,
                    designation TEXT, actif INTEGER DEFAULT 1)""")
    conn.execute("CREATE TABLE mp_stock (matiere_id INTEGER PRIMARY KEY, quantite REAL)")
    conn.executemany("INSERT INTO matieres_premieres (id, categorie, reference, designation) VALUES (?,?,?,?)", [
        (1, "encre", "885/0014", "UV - Sicura Flex 39-8 - BLACK"),
        (2, "encre", "885/0011", "UV - Sicura Flex 39-8 - BLUE 072 C E01"),
        (3, "encre", "885/0099", "Nutriflex White E18"),
        (4, "frontal", "F1", "Pas une encre"),
    ])
    conn.executemany("INSERT INTO mp_stock VALUES (?,?)", [(1, 50.0), (2, 0.0), (3, 12.0)])
    _mig("2026_09_29_plan_site_elements.py").appliquer(conn)
    _mig("2026_09_29_plan_site_batiments.py").appliquer(conn)
    _mig("2026_12_14_salle_encre.py").appliquer(conn)
    return conn


def test_plan_et_etageres():
    conn = _base()
    els = {r["cle"]: dict(r) for r in conn.execute("SELECT * FROM plan_site_elements")}
    assert "locaux_bureaux" not in els
    quatre = [els[k] for k in ("locaux_atelier_technique", "salle_encre", "locaux_archive_info", "locaux_salle_melanges")]
    assert [round(e["x"]) for e in quatre] == sorted(round(e["x"]) for e in quatre)
    assert abs(sum(e["w"] for e in quatre) - 229) < 0.5
    assert els["salle_encre"]["type"] == "salle" and els["salle_encre"]["prefixe"] == "ENC"
    assert "étage" in els["titre_b1"]["sous_titre"]
    ets = svc.etageres(conn, "ENC")
    par_rangee = {}
    for e in ets:
        par_rangee.setdefault(e["rangee"], []).append(e)
        assert e["niveaux"] == 4
    assert {k: len(v) for k, v in par_rangee.items()} == {"Gauche": 2, "Centre": 3, "Droite": 3}
    # Rejouable
    _mig("2026_12_14_salle_encre.py").appliquer(conn)
    assert len(svc.etageres(conn, "ENC")) == 8
    assert conn.execute("SELECT COUNT(*) FROM plan_site_elements WHERE type='salle'").fetchone()[0] == 1


def test_bureaux_retouches_non_redessines():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE matieres_premieres (id INTEGER PRIMARY KEY, categorie TEXT, reference TEXT, designation TEXT, actif INTEGER)")
    _mig("2026_09_29_plan_site_elements.py").appliquer(conn)
    conn.execute("UPDATE plan_site_elements SET x=40, updated_by='Eugène' WHERE cle='locaux_bureaux'")
    _mig("2026_12_14_salle_encre.py").appliquer(conn)
    assert conn.execute("SELECT 1 FROM plan_site_elements WHERE cle='locaux_bureaux'").fetchone()
    assert not conn.execute("SELECT 1 FROM plan_site_elements WHERE cle='salle_encre'").fetchone()


def test_inventaire_complet():
    conn = _base()
    ets = {e["code"]: e["id"] for e in svc.etageres(conn, "ENC")}
    iid = svc.ouvrir(conn, "ENC", "2026-12-14", "Test")
    try:
        svc.ouvrir(conn, "ENC", "2026-12-14", "Test")
        raise AssertionError("deux inventaires en cours")
    except svc.Refus:
        pass
    # Saisies : virgule décimale, cumul sur même encre / emplacement / pot
    svc.ajouter_ligne(conn, iid, {"matiere_id": 1, "etagere_id": ets["C2"], "niveau": 3, "nb_pots": "2", "kg_par_pot": "5"}, "T")
    svc.ajouter_ligne(conn, iid, {"matiere_id": 1, "etagere_id": ets["C2"], "niveau": 3, "nb_pots": "1,5", "kg_par_pot": "5"}, "T")
    svc.ajouter_ligne(conn, iid, {"matiere_id": 1, "etagere_id": ets["G1"], "niveau": 1, "nb_pots": 1, "kg_par_pot": 20}, "T")
    svc.ajouter_ligne(conn, iid, {"matiere_id": 2, "etagere_id": ets["D3"], "niveau": 4, "nb_pots": 4, "kg_par_pot": 1}, "T")
    ls = svc.lignes(conn, iid)
    assert len(ls) == 3
    assert conn.execute("SELECT contenance_kg FROM matieres_premieres WHERE id=1").fetchone()[0] == 20
    for mauvais in (
        {"matiere_id": 4, "etagere_id": ets["C1"], "niveau": 1, "nb_pots": 1, "kg_par_pot": 1},   # pas une encre
        {"matiere_id": 1, "etagere_id": ets["C1"], "niveau": 5, "nb_pots": 1, "kg_par_pot": 1},   # niveau hors étagère
        {"matiere_id": 1, "etagere_id": ets["C1"], "niveau": 1, "nb_pots": 0, "kg_par_pot": 1},
        {"matiere_id": 1, "etagere_id": ets["C1"], "niveau": 1, "nb_pots": 1, "kg_par_pot": ""},
        {"matiere_id": 1, "etagere_id": ets["C1"], "niveau": 1, "nb_pots": -1, "kg_par_pot": 1},
    ):
        try:
            svc.ajouter_ligne(conn, iid, mauvais, "T")
            raise AssertionError(f"accepté : {mauvais}")
        except svc.Refus:
            pass
    rec = {r["matiere_id"]: r for r in svc.recapitulatif(conn, iid, svc.encres(conn))}
    assert rec[1]["compte_kg"] == 37.5 and rec[1]["stock_rvgi_kg"] == 50 and rec[1]["ecart_kg"] == -12.5
    assert rec[2]["compte_kg"] == 4 and rec[2]["ecart_kg"] == 4
    assert rec[3]["compte_kg"] == 0 and rec[3]["ecart_kg"] == -12       # dans RVGI, non trouvée
    assert sorted(rec[1]["emplacements"]) == ["C2·N3", "G1·N1"]
    # Le stock n'est jamais touché
    assert conn.execute("SELECT quantite FROM mp_stock WHERE matiere_id=1").fetchone()[0] == 50
    # Une étagère occupée ne perd pas ses niveaux
    try:
        svc.enregistrer_etagere(conn, "ENC", {"code": "C2", "rangee": "Centre", "rangee_ordre": 2, "position": 2, "niveaux": 2}, "T", ets["C2"])
        raise AssertionError("niveaux occupés retirés")
    except svc.Refus:
        pass
    bilan = svc.cloturer(conn, iid, "T")
    assert bilan["compte_kg"] == 41.5
    # RVGI bouge après la clôture : l'écart reste celui du jour
    conn.execute("UPDATE mp_stock SET quantite=37.5 WHERE matiere_id=1")
    rec = {r["matiere_id"]: r for r in svc.recapitulatif(conn, iid, svc.encres(conn))}
    assert rec[1]["stock_rvgi_kg"] == 50 and rec[1]["ecart_kg"] == -12.5
    try:
        svc.ajouter_ligne(conn, iid, {"matiere_id": 1, "etagere_id": ets["C1"], "niveau": 1, "nb_pots": 1, "kg_par_pot": 1}, "T")
        raise AssertionError("inventaire clos modifié")
    except svc.Refus:
        pass
    etat = svc.etat_salle(conn, "ENC")
    assert etat["salle"]["libelle"] == "Salle d'encre"
    assert etat["inventaire"]["id"] == iid and etat["en_cours_id"] is None


def test_salle_valide():
    assert svc.salle_valide(" enc ") == "ENC"
    for m in ("", "EN C", "../x", "A" * 11):
        try:
            svc.salle_valide(m)
            raise AssertionError(m)
        except svc.Refus:
            pass


if __name__ == "__main__":
    for nom, f in list(globals().items()):
        if nom.startswith("test_") and callable(f):
            f()
            print("ok", nom)
