"""
Deux lignes planning d'un même dossier ne sortent pas deux fois la même matière.

Cas réel (9932957, Cohésio 2, 10-11/12/2026) : trois lignes planning sous le
même numéro ; les saisies étant rattachées au numéro, chaque ligne a déstocké
le cumul du dossier à sa clôture — 88 371 m sortis pour 43 514 m au compteur.

Lancer : python3 tests/test_destockage_double_ligne.py
"""
import sqlite3
import sys

sys.path.insert(0, ".")
import database  # noqa: F401  (toujours avant app.*)
import app.routers.besoins_matieres as bm


def _base():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE mp_mouvements(id INTEGER PRIMARY KEY, matiere_id INT, type_mouvement TEXT,
        quantite REAL, laize_id INT, planning_entry_id INT, no_dossier TEXT);
    """)
    return c


def _mvt(c, pe, mid, typ, q, lid=7, dos="9932957"):
    c.execute("INSERT INTO mp_mouvements (matiere_id, type_mouvement, quantite, laize_id, "
              "planning_entry_id, no_dossier) VALUES (?,?,?,?,?,?)", (mid, typ, q, lid, pe, dos))


def _ligne(mid, q, lid=7):
    return {"matiere_id": mid, "laize_id": lid, "quantite": q, "unite": "bobine", "detail": "x"}


def test_cumul_deja_sorti_par_une_autre_ligne():
    c = _base()
    # Ligne 784 : 1,536 bobine (18 432 m) ; ligne 786 : 2,6215 (31 458 m).
    _mvt(c, 784, 32, "sortie", 1.536)
    _mvt(c, 786, 32, "sortie", 2.6215)
    lignes = [_ligne(32, 3.2068)]  # ligne 785 : cumul 38 481 m
    motif = bm._deduire_sorti_ailleurs(c, 785, "9932957", lignes)
    assert motif and "#784" in motif and "#786" in motif, motif
    assert lignes[0]["quantite"] == 0, lignes[0]
    assert lignes[0]["deja_sorti_ailleurs"] == 3.2068


def test_seul_le_complement_sort():
    c = _base()
    _mvt(c, 784, 32, "sortie", 1.0)
    lignes = [_ligne(32, 3.0)]
    bm._deduire_sorti_ailleurs(c, 786, "9932957", lignes)
    assert abs(lignes[0]["quantite"] - 2.0) < 1e-9


def test_retour_compte_en_moins():
    c = _base()
    _mvt(c, 784, 32, "sortie", 2.0)
    _mvt(c, 784, 32, "entree", 2.0)  # sortie annulée à la relecture
    lignes = [_ligne(32, 3.0)]
    assert bm._deduire_sorti_ailleurs(c, 786, "9932957", lignes) is None
    assert lignes[0]["quantite"] == 3.0


def test_autre_laize_autre_matiere_autre_dossier_intacts():
    c = _base()
    _mvt(c, 784, 32, "sortie", 1.0, lid=8)          # autre laize
    _mvt(c, 784, 53, "sortie", 1.0)                 # autre matière
    _mvt(c, 784, 32, "sortie", 1.0, dos="9932958")  # autre dossier
    _mvt(c, 786, 32, "sortie", 1.0)                 # la ligne elle-même
    lignes = [_ligne(32, 3.0)]
    assert bm._deduire_sorti_ailleurs(c, 786, "9932957", lignes) is None
    assert lignes[0]["quantite"] == 3.0


def test_sans_numero_rien_ne_change():
    c = _base()
    _mvt(c, 784, 32, "sortie", 1.0, dos="")
    lignes = [_ligne(32, 3.0)]
    assert bm._deduire_sorti_ailleurs(c, 786, "", lignes) is None


def test_migration_rend_les_lignes_en_trop():
    import importlib
    mig = importlib.import_module("app.core.migrations.2026_12_15_destockage_double_9932957")
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE planning_entries(id INTEGER PRIMARY KEY, reference TEXT, destockage TEXT,
        destockage_reserve TEXT);
    CREATE TABLE mp_stock(matiere_id INTEGER PRIMARY KEY, quantite REAL, updated_at TEXT,
        updated_by_name TEXT);
    CREATE TABLE mp_stock_laize(matiere_id INT, laize_id INT, quantite REAL, updated_at TEXT,
        updated_by_name TEXT, PRIMARY KEY(matiere_id, laize_id));
    CREATE TABLE mp_mouvements(id INTEGER PRIMARY KEY, matiere_id INT, type_mouvement TEXT,
        quantite REAL, quantite_avant REAL, quantite_apres REAL, note TEXT, created_at TEXT,
        created_by INT, created_by_name TEXT, laize_id INT, planning_entry_id INT, no_dossier TEXT);
    INSERT INTO planning_entries VALUES (784,'9932957','done',NULL),(785,'9932957','done',NULL),
        (786,'9932957','done',NULL);
    INSERT INTO mp_stock_laize VALUES (32,5,10.0,NULL,NULL),(32,6,4.0,NULL,NULL);
    INSERT INTO mp_stock VALUES (32,14.0,NULL,NULL),(27,100.0,NULL,NULL);
    """)
    for pe, eco, colle in ((784, 1.536, 224.686), (785, 3.20675, 469.083), (786, 2.6215, 383.473)):
        _mvt(c, pe, 32, "sortie", eco, lid=5)
        _mvt(c, pe, 27, "sortie", colle, lid=None)
    mig.appliquer(c)
    assert abs(c.execute("SELECT quantite FROM mp_stock_laize WHERE matiere_id=32 AND laize_id=5"
                         ).fetchone()[0] - (10 + 1.536 + 2.6215)) < 1e-6
    assert abs(c.execute("SELECT quantite FROM mp_stock WHERE matiere_id=32").fetchone()[0]
               - (14 + 1.536 + 2.6215)) < 1e-6
    assert abs(c.execute("SELECT quantite FROM mp_stock WHERE matiere_id=27").fetchone()[0]
               - (100 + 224.686 + 383.473)) < 1e-6
    nets = mig._net_par_ligne(c)
    assert all(abs(q) < 1e-6 for q in nets[784].values()), nets[784]
    assert all(abs(q) < 1e-6 for q in nets[786].values()), nets[786]
    assert abs(nets[785][(32, 5)] - 3.20675) < 1e-9
    etats = dict(c.execute("SELECT id, destockage FROM planning_entries").fetchall())
    assert etats == {784: "reserve", 785: "done", 786: "reserve"}, etats
    # Rejouée : rien ne bouge.
    n_avant = c.execute("SELECT COUNT(*) FROM mp_mouvements").fetchone()[0]
    mig.appliquer(c)
    assert c.execute("SELECT COUNT(*) FROM mp_mouvements").fetchone()[0] == n_avant


if __name__ == "__main__":
    for nom, f in list(globals().items()):
        if nom.startswith("test_") and callable(f):
            f()
            print("ok", nom)
