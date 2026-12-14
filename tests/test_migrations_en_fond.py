"""
Migrations EN_FOND (14/12/2026) : une reprise longue ne bloque plus le
démarrage. Elle ne passe pas pendant `import database`, puis passe une seule
fois via appliquer_migrations_en_fond (lancé par main.py dans un thread).
"""
import _base_temporaire  # noqa: F401  — base jetable, avant tout le reste
import database  # noqa: F401
from app.core.database import get_db
from app.core.migrations import appliquer_migrations_en_fond

NOM = "of_nombres_milliers_pdf"


def _faite(conn):
    return conn.execute(
        "SELECT COUNT(*) FROM schema_migrations_fichiers WHERE nom = ?", (NOM,)
    ).fetchone()[0]


with get_db() as c:
    # La base modèle de _base_temporaire peut déjà l'avoir passée en fond
    # (construite par un autre test) : on repart d'une marque absente.
    c.execute("DELETE FROM schema_migrations_fichiers WHERE nom = ?", (NOM,))
    c.commit()
    assert _faite(c) == 0
    assert NOM in appliquer_migrations_en_fond(c), "la reprise en fond n'a pas tourné"
    assert _faite(c) == 1
    assert appliquer_migrations_en_fond(c) == [], "la reprise en fond a tourné deux fois"

# Au démarrage, elle n'est jamais jouée.
import os, subprocess, sys, tempfile
d = tempfile.mkdtemp()
env = dict(os.environ, DB_PATH=os.path.join(d, "neuve.db"), ERP_MIRROR_DB=os.path.join(d, "erp.db"),
           MYSIFA_CI_BASE_MIGREE="")
r = subprocess.run(
    [sys.executable, "-c",
     "import database, sqlite3; from config import DB_PATH; "
     f"print(sqlite3.connect(DB_PATH).execute(\"SELECT COUNT(*) FROM schema_migrations_fichiers WHERE nom='{NOM}'\").fetchone()[0])"],
    env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL,
)
assert r.returncode == 0, r.stderr[-1500:]
assert r.stdout.strip().splitlines()[-1] == "0", "la reprise EN_FOND a tourné au démarrage"
print("ok")
