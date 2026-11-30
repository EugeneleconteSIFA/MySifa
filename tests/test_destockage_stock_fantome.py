"""
Une correction de déstockage ne rend que ce qui a quitté le rayon.

Cas réel (fiche 262, 30/11/2026) : une sortie de production écrite sur un stock
vide s'arrête à zéro ; la ramener à zéro rendait la quantité déclarée et créait
+2,92 bobines qui n'avaient jamais existé.

Lancer : python3 tests/test_destockage_stock_fantome.py
"""
import sqlite3
import sys

sys.path.insert(0, ".")
import database  # noqa: F401  (toujours avant app.*)
import app.routers.besoins_matieres as bm
import app.routers.stock as st

st._resolve_created_by_name = lambda conn, user: "test"
U = {"id": 1}


def _base():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE matieres_premieres(id INTEGER PRIMARY KEY, categorie TEXT);
    CREATE TABLE mp_stock(matiere_id INTEGER PRIMARY KEY, quantite REAL, updated_at TEXT, updated_by_name TEXT);
    CREATE TABLE mp_stock_laize(matiere_id INT, laize_id INT, quantite REAL, updated_at TEXT,
                                updated_by_name TEXT, PRIMARY KEY(matiere_id, laize_id));
    CREATE TABLE mp_mouvements(id INTEGER PRIMARY KEY, matiere_id INT, type_mouvement TEXT, quantite REAL,
        quantite_avant REAL, quantite_apres REAL, note TEXT, created_at TEXT, created_by INT,
        created_by_name TEXT, laize_id INT, planning_entry_id INT, no_dossier TEXT,
        annule_mouvement_id INT, of_import_id INT, fiche_id INT);
    INSERT INTO matieres_premieres VALUES (1, 'complexe');
    """)
    return c


def _stock(c, q):
    c.execute("INSERT OR REPLACE INTO mp_stock_laize (matiere_id, laize_id, quantite) VALUES (1, 1, ?)", (q,))


def _q(c):
    return c.execute("SELECT quantite FROM mp_stock_laize WHERE matiere_id=1 AND laize_id=1").fetchone()[0]


def _ajuster(c, pid, cible):
    """Même calcul que destockage_ajuster."""
    net, _ = bm._net_sorti(c, pid)
    retire = bm._net_retire_du_stock(c, pid)
    delta = round(cible - net.get((1, 1), 0.0), 6)
    if abs(delta) < 1e-4:
        return
    st.appliquer_mouvement_mp(
        c, U, 1, "sortie" if delta > 0 else "entree", abs(delta), laize_id=1,
        planning_entry_id=pid, autoriser_negatif=True,
        rendre_au_plus=max(0.0, retire.get((1, 1), 0.0) - cible))


def test_stock_vide():
    c = _base(); _stock(c, 0)
    _ajuster(c, 10, 2.35); assert _q(c) == 0
    _ajuster(c, 10, 0); assert _q(c) == 0, _q(c)
    assert bm._net_sorti(c, 10)[0][(1, 1)] == 0  # le net déclaré tombe juste


def test_stock_partiel():
    c = _base(); _stock(c, 1)
    _ajuster(c, 10, 2.35); assert _q(c) == 0
    _ajuster(c, 10, 1.5); assert _q(c) == 0, _q(c)
    _ajuster(c, 10, 0.5); assert abs(_q(c) - 0.5) < 1e-9, _q(c)
    _ajuster(c, 10, 0); assert abs(_q(c) - 1.0) < 1e-9, _q(c)


def test_stock_suffisant():
    c = _base(); _stock(c, 10)
    _ajuster(c, 10, 3); _ajuster(c, 10, 1)
    assert abs(_q(c) - 9) < 1e-9
    _ajuster(c, 10, 0); assert abs(_q(c) - 10) < 1e-9


if __name__ == "__main__":
    for f in (test_stock_vide, test_stock_partiel, test_stock_suffisant):
        f(); print("ok  ", f.__name__)
    print("\nTout est vert.")
