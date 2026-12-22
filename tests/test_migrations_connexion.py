"""
Une migration ne rouvre jamais la base : elle travaille avec le `conn` reçu.

get_db() applique les migrations manquantes. Appelé depuis une migration, il
les relance et attend un verrou que le même fil tient déjà : le processus se
bloque sans message (operation_arret_a_preciser, 22/12/2026).

Le test joue toutes les migrations sur une base neuve et refuse toute ouverture
de cette base depuis un fichier de app/core/migrations/, directe ou à travers
un service. L'ouverture échoue avant le verrou : le test ne se bloque pas.

Lancer : python3 tests/test_migrations_connexion.py
"""

import contextlib
import io
import os
import sqlite3
import sys
import tempfile
import traceback

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
os.chdir(RACINE)

DOSSIER = os.path.join(RACINE, "app", "core", "migrations")
BASE = os.path.join(tempfile.mkdtemp(prefix="mysifa_migrations_"), "neuve.db")
os.environ["DB_PATH"] = BASE
os.environ["MIGRATIONS_DISABLED"] = "0"
# La base déjà migrée de la CI : avec elle, aucune migration ne serait jouée.
os.environ.pop("MYSIFA_CI_BASE_MIGREE", None)

fautives = {}
_connect = sqlite3.connect


def _connect_surveille(cible, *a, **k):
    if os.path.abspath(str(cible)) == BASE or str(cible) == BASE:
        for cadre in traceback.extract_stack():
            fichier = os.path.basename(cadre.filename)
            if os.path.dirname(os.path.abspath(cadre.filename)) == DOSSIER and fichier != "__init__.py":
                fautives.setdefault(fichier, cadre.lineno)
                raise RuntimeError("base rouverte depuis la migration " + fichier)
    return _connect(cible, *a, **k)


def main():
    import config
    config.DB_PATH = BASE
    sqlite3.connect = _connect_surveille
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            # Ce module d'abord, sans le shim `database` : l'ordre qui bloque.
            import app.core.database  # noqa: F401  (joue les migrations)
            from app.core.migrations import appliquer_migrations_en_fond
            conn = _connect(BASE)
            conn.row_factory = sqlite3.Row
            appliquer_migrations_en_fond(conn)
    finally:
        sqlite3.connect = _connect
    faites = conn.execute("SELECT COUNT(*) FROM schema_migrations_fichiers").fetchone()[0]
    conn.close()
    fichiers = [f for f in os.listdir(DOSSIER) if f.endswith(".py") and not f.startswith("__")]
    assert not fautives, "migrations qui rouvrent la base : " + ", ".join(
        f"{f} (ligne {l})" for f, l in sorted(fautives.items()))
    assert faites >= len(fichiers), f"{faites} migrations jouées pour {len(fichiers)} fichiers"
    print(f"  OK  {faites} migrations jouées, aucune ne rouvre la base")


if __name__ == "__main__":
    main()
