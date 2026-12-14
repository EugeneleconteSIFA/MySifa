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
    _mig("2026_12_14_salle_encre_rangees_abc.py").appliquer(conn)
    _mig("2026_12_14_salle_encre_frequence.py").appliquer(conn)
    _mig("2026_12_14_salle_encre_vides.py").appliquer(conn)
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
    assert {k: len(v) for k, v in par_rangee.items()} == {"C": 2, "B": 3, "A": 3}
    assert [e["code"] for e in ets] == ["C1", "C2", "B1", "B2", "B3", "A1", "A2", "A3"]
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
    svc.ajouter_ligne(conn, iid, {"matiere_id": 1, "etagere_id": ets["B2"], "niveau": 3, "nb_pots": "2", "kg_par_pot": "5"}, "T")
    svc.ajouter_ligne(conn, iid, {"matiere_id": 1, "etagere_id": ets["B2"], "niveau": 3, "nb_pots": "1,5", "kg_par_pot": "5"}, "T")
    svc.ajouter_ligne(conn, iid, {"matiere_id": 1, "etagere_id": ets["C1"], "niveau": 1, "nb_pots": 1, "kg_par_pot": 20}, "T")
    svc.ajouter_ligne(conn, iid, {"matiere_id": 2, "etagere_id": ets["A3"], "niveau": 4, "nb_pots": 4, "kg_par_pot": 1}, "T")
    ls = svc.lignes(conn, iid)
    assert len(ls) == 3
    assert conn.execute("SELECT contenance_kg FROM matieres_premieres WHERE id=1").fetchone()[0] == 20
    for mauvais in (
        {"matiere_id": 4, "etagere_id": ets["C1"], "niveau": 1, "nb_pots": 1, "kg_par_pot": 1},   # pas une encre
        {"matiere_id": 1, "etagere_id": ets["C1"], "niveau": 5, "nb_pots": 1, "kg_par_pot": 1},   # niveau hors étagère
        {"matiere_id": 1, "etagere_id": ets["C1"], "niveau": 1, "nb_pots": 0, "kg_par_pot": 1},
        {"matiere_id": 1, "etagere_id": ets["C1"], "niveau": 1, "nb_pots": 1, "kg_par_pot": "abc"},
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
    assert sorted(rec[1]["emplacements"]) == ["B2 niv. 3", "C1 niv. 1"]
    # Le stock n'est jamais touché
    assert conn.execute("SELECT quantite FROM mp_stock WHERE matiere_id=1").fetchone()[0] == 50
    # Une étagère occupée ne perd pas ses niveaux
    try:
        svc.enregistrer_etagere(conn, "ENC", {"code": "B2", "rangee": "B", "rangee_ordre": 2, "position": 2, "niveaux": 2}, "T", ets["B2"])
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
    # Liste des emplacements et PDF : tous les niveaux, A puis B puis C.
    from app.services import salle_encre_pdf
    empl = salle_encre_pdf.emplacements(etat["etageres"], etat["inventaire"]["lignes"])
    assert len(empl) == sum(e["niveaux"] for e in etat["etageres"])
    assert [e["code"] for e in empl][0] == "A1" and empl[0]["niveau"] == 1
    assert [e["rangee"] for e in empl][-1] == "C"
    occ = [e for e in empl if e["lignes"]]
    assert round(sum(e["kg"] for e in occ), 3) == 41.5
    pdf = salle_encre_pdf.generer(etat)
    assert pdf[:5] == b"%PDF-" and len(pdf) > 2000


def test_renommage_base_deja_migree():
    """Base migrée avec les anciens codes G / C / D, une ligne déjà saisie."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE matieres_premieres (id INTEGER PRIMARY KEY, categorie TEXT, reference TEXT, designation TEXT, actif INTEGER)")
    m = _mig("2026_12_14_salle_encre.py")
    ancien = [("ENC", c, r, o, p, 4) for c, r, o, p in (
        ("G1", "Gauche", 1, 1), ("G2", "Gauche", 1, 2), ("C1", "Centre", 2, 1), ("C2", "Centre", 2, 2),
        ("C3", "Centre", 2, 3), ("D1", "Droite", 3, 1), ("D2", "Droite", 3, 2), ("D3", "Droite", 3, 3))]
    m._ETAGERES, sauve = ancien, m._ETAGERES
    m.appliquer(conn)
    m._ETAGERES = sauve
    avant = {r["code"]: r["id"] for r in conn.execute("SELECT id, code FROM salle_etageres")}
    _mig("2026_12_14_salle_encre_rangees_abc.py").appliquer(conn)
    apres = {r["code"]: (r["id"], r["rangee"]) for r in conn.execute("SELECT id, code, rangee FROM salle_etageres")}
    assert apres["C1"] == (avant["G1"], "C") and apres["B1"] == (avant["C1"], "B") and apres["A3"] == (avant["D3"], "A")
    assert len(apres) == 8
    _mig("2026_12_14_salle_encre_rangees_abc.py").appliquer(conn)   # rejouable
    assert {r["code"] for r in conn.execute("SELECT code FROM salle_etageres")} == set(apres)


def test_poids_de_pot_par_defaut():
    from config import ENCRE_KG_PAR_POT
    conn = _base()
    ets = {e["code"]: e["id"] for e in svc.etageres(conn, "ENC")}
    iid = svc.ouvrir(conn, "ENC", "2026-12-14", "Test")
    svc.ajouter_ligne(conn, iid, {"matiere_id": 3, "etagere_id": ets["B1"], "niveau": 2, "nb_pots": 3}, "T")
    l = svc.lignes(conn, iid)[0]
    assert l["kg_par_pot"] == ENCRE_KG_PAR_POT and l["kg"] == round(3 * ENCRE_KG_PAR_POT, 3)


def test_frequence_et_echeance():
    from datetime import date
    from config import ENCRE_INVENTAIRE_FREQUENCE_JOURS
    conn = _base()
    ets = {e["code"]: e["id"] for e in svc.etageres(conn, "ENC")}
    e = svc.echeance(conn, "ENC")
    assert e["frequence_jours"] == ENCRE_INVENTAIRE_FREQUENCE_JOURS and e["a_faire"] and e["dernier_clos"] is None
    assert svc.regler_frequence(conn, "ENC", " 15 ", "T") == 15
    for mauvais in ("0", "abc", 400, None):
        try:
            svc.regler_frequence(conn, "ENC", mauvais, "T")
            raise AssertionError(mauvais)
        except svc.Refus:
            pass
    iid = svc.ouvrir(conn, "ENC", "2026-12-01", "T")
    svc.ajouter_ligne(conn, iid, {"matiere_id": 1, "etagere_id": ets["B2"], "niveau": 1, "nb_pots": 1}, "T")
    assert svc.echeance(conn, "ENC")["a_faire"]          # en cours : pas encore fait
    svc.cloturer(conn, iid, "T")
    e = svc.echeance(conn, "ENC", date(2026, 12, 16))
    assert e["dernier_clos"] == "2026-12-01" and e["prochain"] == "2026-12-16" and not e["a_faire"]
    assert svc.echeance(conn, "ENC", date(2026, 12, 17))["a_faire"]
    assert [x["salle"] for x in svc.salles_inventoriees(conn)] == ["ENC"]


def test_aucun_pot():
    conn = _base()
    ets = {e["code"]: e["id"] for e in svc.etageres(conn, "ENC")}
    mid = 3
    inv = svc.ouvrir(conn, "ENC", "2026-12-14", "T")
    svc.marquer_vide(conn, inv, ets["A1"], 2, True, "T")
    svc.marquer_vide(conn, inv, ets["A1"], 2, True, "T")          # rejouable
    assert [(v["etagere_id"], v["niveau"]) for v in svc.vides(conn, inv)] == [(ets["A1"], 2)]
    for mauvais in (0, 99, "x"):
        try:
            svc.marquer_vide(conn, inv, ets["A1"], mauvais, True, "T")
            raise AssertionError(mauvais)
        except svc.Refus:
            pass
    # Des pots comptés ensuite : la marque tombe d'elle-même.
    svc.ajouter_ligne(conn, inv, {"matiere_id": mid, "etagere_id": ets["A1"], "niveau": 2, "nb_pots": 1}, "T")
    assert svc.vides(conn, inv) == []
    # Pots présents : « aucun pot » refusé.
    try:
        svc.marquer_vide(conn, inv, ets["A1"], 2, True, "T")
        raise AssertionError("refus attendu")
    except svc.Refus:
        pass
    svc.marquer_vide(conn, inv, ets["A1"], 3, True, "T")
    svc.marquer_vide(conn, inv, ets["A1"], 3, False, "T")
    assert svc.vides(conn, inv) == []
    svc.marquer_vide(conn, inv, ets["A1"], 3, True, "T")
    svc.abandonner(conn, inv)
    assert conn.execute("SELECT COUNT(*) FROM encre_inventaire_vides").fetchone()[0] == 0


def test_feuille_de_comptage():
    """Feuille vierge : un PDF d'une page de plan, même pour une grande salle (passage en A3)."""
    from app.services import salle_encre_pdf as pdf
    ets = [{"id": i, "code": f"{r}{p}", "rangee": r, "rangee_ordre": o, "position": p, "niveaux": 4}
           for i, (r, o, p) in enumerate((r, o, p) for o, r in enumerate("ABC", 1) for p in (1, 2, 3))]
    etat = {"salle": {"libelle": "Salle d'encre"}, "kg_par_pot": 5, "etageres": ets,
            "encres": [{"reference": "885/0001", "designation": "UV - VIOLET C E01"}]}
    assert pdf.generer_feuille(etat).startswith(b"%PDF")
    grand = dict(etat, etageres=[dict(e, niveaux=7) for e in ets])
    assert pdf.generer_feuille(grand).startswith(b"%PDF")
    assert pdf.generer_feuille(dict(etat, etageres=[], encres=[])).startswith(b"%PDF")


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
