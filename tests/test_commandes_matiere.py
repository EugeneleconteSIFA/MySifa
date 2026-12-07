"""Commandes matière en cours (app/services/commandes_matiere.py).

    python3 tests/test_commandes_matiere.py
"""
import sqlite3
import sys

sys.path.insert(0, ".")
import database  # noqa: F401  — le shim d'abord, toujours (CLAUDE.md)
from app.services.commandes_matiere import commandes_en_cours


def _mysifa():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE matieres_premieres (id INTEGER PRIMARY KEY, categorie TEXT, sous_section TEXT,
            reference TEXT, designation TEXT, metres_lineaires_par_bobine REAL,
            unites_par_palette REAL, actif INTEGER DEFAULT 1);
        CREATE TABLE erp_article_matiere (code1 TEXT, code2 TEXT, type_code INTEGER, matiere_id INTEGER);
        CREATE TABLE mp_variantes (rvgi_code1 TEXT, rvgi_code2 TEXT, rvgi_type_code INTEGER,
            ml_bobine REAL, actif INTEGER);
        INSERT INTO matieres_premieres VALUES (1, 'frontal', 'Velin', '1091/0001', 'Vélin mat 68 g', 3000, NULL, 1);
        INSERT INTO matieres_premieres VALUES (2, 'mandrin', NULL, '1185/0001', 'Mandrin Ø 76', NULL, 200, 1);
        INSERT INTO erp_article_matiere VALUES ('1091', '0001', 5, 1);
        INSERT INTO erp_article_matiere VALUES ('1185', '0001', 15, 2);
    """)
    return c


def _erp():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE cdf_entete (numero INTEGER, corbeille INTEGER, amjc TEXT, rs TEXT, numfou INTEGER);
        CREATE TABLE cdf_ligne (numero INTEGER, ligne INTEGER, corbeille INTEGER, lpos INTEGER,
            type INTEGER, code1 TEXT, code2 TEXT, code3 TEXT, des1 TEXT, qte REAL, amjl TEXT);
        CREATE TABLE lif_ligne (numero INTEGER, ligne INTEGER, corbeille INTEGER, qte REAL);
        CREATE TABLE mat_mat (code1 TEXT, code2 TEXT, type INTEGER, corbeille INTEGER, libt2 TEXT);
        INSERT INTO cdf_entete VALUES (6176, 0, '2026-11-02 10:00', 'FOURNISSEUR A', 12);
        -- vélin 470 : 12 000 m commandés, rien reçu
        INSERT INTO cdf_ligne VALUES (6176, 1, 0, 0, 5, '1091', '0001', '470', 'Velin', 12000, '2026-12-10 00:00');
        -- vélin 530 : 9 000 m commandés, 3 000 reçus -> 6 000 restants, en retard
        INSERT INTO cdf_ligne VALUES (6176, 2, 0, 1, 5, '1091', '0001', '530', 'Velin', 9000, '2026-12-01 00:00');
        INSERT INTO lif_ligne VALUES (6176, 2, 0, 3000);
        -- soldée : ignorée
        INSERT INTO cdf_ligne VALUES (6176, 3, 0, 2, 5, '1091', '0001', '330', 'Velin', 6000, '2026-11-01 00:00');
        -- à la corbeille : ignorée
        INSERT INTO cdf_ligne VALUES (6176, 4, 1, 0, 5, '1091', '0001', '330', 'Velin', 6000, '2026-12-20 00:00');
        -- mandrins : 400 tubes (RVGI compte au tube) = 2 palettes de 200
        INSERT INTO cdf_ligne VALUES (6176, 5, 0, 0, 15, '1185', '0001', NULL, 'Tube', 400, '2026-12-15 00:00');
        -- article non apparié : gardé, sans matière
        INSERT INTO cdf_ligne VALUES (6176, 6, 0, 0, 5, '1091', '0099', '330', 'Autre', 3000, '2026-12-12 00:00');
        -- frais : hors périmètre matière
        INSERT INTO cdf_ligne VALUES (6176, 7, 0, 0, 1, 'FR', 'PORT', NULL, 'Port', 1, '2026-12-12 00:00');
    """)
    return c


def test_lignes_ouvertes():
    out = commandes_en_cours(_mysifa(), _erp(), aujourd_hui="2026-12-07")
    assert out["disponible"]
    lignes = out["lignes"]
    assert [(l["commande"], l["ligne"]) for l in lignes] == [(6176, 2), (6176, 1), (6176, 6), (6176, 5)], lignes

    l530 = next(l for l in lignes if l["ligne"] == 2)
    assert l530["metres"] == 6000 and l530["quantite"] == 2.0 and l530["unite"] == "bobine"
    assert l530["laize_mm"] == 530 and l530["en_retard"] and l530["partielle"]

    l470 = next(l for l in lignes if l["ligne"] == 1)
    assert l470["quantite"] == 4.0 and not l470["en_retard"]

    autre = next(l for l in lignes if l["ligne"] == 6)
    assert autre["matiere_id"] is None and autre["quantite"] is None and autre["laize_mm"] == 330

    mand = next(l for l in lignes if l["ligne"] == 5)
    assert mand["unite"] == "palette" and mand["quantite"] == 2.0 and mand["tubes"] == 400 and mand["laize_mm"] is None


def test_resume_par_matiere():
    out = commandes_en_cours(_mysifa(), _erp(), aujourd_hui="2026-12-07")
    v = out["par_matiere"]["1"]
    assert v["nb"] == 2 and v["prochaine"] == "2026-12-01" and v["en_retard"]
    assert v["par_laize"]["470"] == {"quantite": 4.0, "metres": 12000.0, "prochaine": "2026-12-10"}
    assert v["par_laize"]["530"]["quantite"] == 2.0
    assert "None" not in out["par_matiere"]


def test_sans_miroir():
    erp = sqlite3.connect(":memory:")
    erp.row_factory = sqlite3.Row
    out = commandes_en_cours(_mysifa(), erp)
    assert not out["disponible"] and "cdf_ligne" in out["motif"]


if __name__ == "__main__":
    for nom, f in list(globals().items()):
        if nom.startswith("test_"):
            f()
            print("ok", nom)
