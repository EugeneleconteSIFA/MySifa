"""
Reprise des déstockages manquants ou faux relevés par les scans (15/12/2026).

Lancer : python3 tests/test_reprise_destockage_scans.py
"""
import importlib
import sqlite3
import sys

sys.path.insert(0, ".")
import database  # noqa: F401  (toujours avant app.*)

mig = importlib.import_module("app.core.migrations.2026_12_15_reprise_destockage_scans")


def _base():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE planning_entries(id INTEGER PRIMARY KEY, reference TEXT, destockage TEXT,
        destockage_at TEXT, destockage_reserve TEXT, destockage_par TEXT);
    CREATE TABLE matieres_premieres(id INTEGER PRIMARY KEY, categorie TEXT,
        metres_lineaires_par_bobine REAL);
    CREATE TABLE mp_stock(matiere_id INTEGER PRIMARY KEY, quantite REAL, updated_at TEXT,
        updated_by_name TEXT);
    CREATE TABLE mp_stock_laize(matiere_id INT, laize_id INT, quantite REAL, updated_at TEXT,
        updated_by_name TEXT, PRIMARY KEY(matiere_id, laize_id));
    CREATE TABLE mp_mouvements(id INTEGER PRIMARY KEY, matiere_id INT, type_mouvement TEXT,
        quantite REAL, quantite_avant REAL, quantite_apres REAL, note TEXT, created_at TEXT,
        created_by INT, created_by_name TEXT, laize_id INT, planning_entry_id INT, no_dossier TEXT);
    INSERT INTO matieres_premieres VALUES (32,'frontal',12000),(53,'glassine',18000),
        (36,'frontal',15400),(24,'adhesif',NULL),(40,'palette',NULL);
    INSERT INTO planning_entries(id, reference, destockage) VALUES
        (771,'1153/0004 - 20/11/26','todo'),(864,'Solde marché 718-1+M787','todo'),
        (835,'9932980 - L13','todo'),(836,'9932980 - L14','done'),(837,'9932980 - L15','todo'),
        (838,'9932980 - L16',NULL),(839,'9932980 - L17','todo'),(840,'9932980 - L18','done'),
        (804,'9933032','done');
    INSERT INTO mp_stock_laize VALUES (32,3,10,NULL,NULL),(32,15,5,NULL,NULL),(32,5,8,NULL,NULL);
    INSERT INTO mp_stock VALUES (32,23,NULL,NULL);
    """)
    def mvt(pe, mid, q, lid, dos):
        c.execute("INSERT INTO mp_mouvements (matiere_id, type_mouvement, quantite, laize_id, "
                  "planning_entry_id, no_dossier) VALUES (?,'sortie',?,?,?,?)",
                  (mid, q, lid, pe, dos))
    for mid, q, lid in ((36, 0.521234, 4), (53, 0.445944, 4), (24, 81.875, None), (40, 1.0, None)):
        mvt(836, mid, q, lid, "9932980 - L14")
    mvt(804, 32, 0.120083, 15, "9933032")
    mvt(804, 53, 0.080056, 15, "9933032")
    mvt(804, 24, 14.583, None, "9933032")
    return c


def _stock(c, mid, lid):
    r = c.execute("SELECT quantite FROM mp_stock_laize WHERE matiere_id=? AND laize_id=?",
                  (mid, lid)).fetchone()
    return r[0] if r else 0.0


def _net(c, pe, mid, lid="tout"):
    sql = ("SELECT COALESCE(SUM(CASE WHEN type_mouvement='sortie' THEN quantite "
           "ELSE -quantite END),0) FROM mp_mouvements WHERE planning_entry_id=? AND matiere_id=?")
    args = [pe, mid]
    if lid != "tout":
        sql += " AND laize_id IS ?"
        args.append(lid)
    return c.execute(sql, args).fetchone()[0]


def test_frontal_et_glassine_au_compteur():
    c = _base()
    mig.appliquer(c)
    assert abs(_net(c, 771, 32, 3) - 41837 / 12000) < 1e-5
    assert abs(_net(c, 771, 53, 3) - 41837 / 18000) < 1e-5
    assert abs(_net(c, 864, 32, 15) - 22272 / 12000) < 1e-5
    assert abs(_stock(c, 32, 3) - (10 - 41837 / 12000)) < 1e-5
    pe = c.execute("SELECT destockage, destockage_reserve FROM planning_entries WHERE id=771"
                   ).fetchone()
    assert pe[0] == "reserve" and "adhésif" in pe[1]


def test_lignes_9932980_sur_le_modele_de_l14():
    c = _base()
    mig.appliquer(c)
    assert abs(_net(c, 835, 36, 4) * 15400 - 8479) < 0.1
    assert abs(_net(c, 838, 53, 4) * 18000 - 8025 * 0.445944 * 18000 / 8027) < 0.1
    assert abs(_net(c, 837, 24, None) - 81.875 * 8140 / 8027) < 1e-4
    assert _net(c, 839, 40) == 1.0
    # L18 était déjà marquée déstockée : pas reprise.
    assert _net(c, 840, 36) == 0
    assert c.execute("SELECT destockage FROM planning_entries WHERE id=838").fetchone()[0] == "done"


def test_9933032_change_de_laize():
    c = _base()
    mig.appliquer(c)
    assert abs(_net(c, 804, 32, 15)) < 1e-9
    assert abs(_net(c, 804, 32, 5) - 0.120083) < 1e-9
    assert abs(_net(c, 804, 53, 5) - 0.080056) < 1e-9
    assert abs(_net(c, 804, 24) - 14.583) < 1e-9
    assert abs(_stock(c, 32, 15) - (5 + 0.120083 - 22272 / 12000)) < 1e-5
    assert abs(_stock(c, 32, 5) - (8 - 0.120083)) < 1e-9


def test_rejouable_et_muette_ailleurs():
    c = _base()
    mig.appliquer(c)
    n = c.execute("SELECT COUNT(*) FROM mp_mouvements").fetchone()[0]
    mig.appliquer(c)
    assert c.execute("SELECT COUNT(*) FROM mp_mouvements").fetchone()[0] == n
    # Même id, autre référence : rien ne bouge.
    c2 = _base()
    c2.execute("UPDATE planning_entries SET reference='autre' WHERE id IN (771, 804)")
    mig.appliquer(c2)
    assert _net(c2, 771, 32) == 0
    assert abs(_net(c2, 804, 32, 15) - 0.120083) < 1e-9


if __name__ == "__main__":
    for nom, f in list(globals().items()):
        if nom.startswith("test_") and callable(f):
            f()
            print("ok", nom)
