"""
Compte administrateur par défaut : jamais recréé, doublons retirés
(create_default_admin, migration users_admin_doublons).

Depuis users_email_partage, l'email n'est plus unique : l'INSERT OR IGNORE de
create_default_admin() recréait le compte à chaque démarrage.

Lancer : python3 tests/test_users_admin_doublons.py
"""

import os
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

_TMP = tempfile.mkdtemp(prefix="mysifa_admin_doublons_")
os.environ["DB_PATH"] = os.path.join(_TMP, "test.db")

import database  # noqa: E402,F401  — toujours avant tout app.* (cf. CLAUDE.md)

from config import DEFAULT_ADMIN_EMAIL, DEFAULT_ADMIN_NOM  # noqa: E402
from database import get_db  # noqa: E402
from app.core.database import create_default_admin  # noqa: E402
import importlib  # noqa: E402

ECHECS = []


def check(label, obtenu, attendu=True):
    ok = obtenu == attendu
    print(("ok   " if ok else "KO   ") + label.ljust(64)
          + ("" if ok else f"{obtenu!r}   attendu {attendu!r}"))
    if not ok:
        ECHECS.append(label)


def comptes():
    with get_db() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT id, nom, last_login FROM users WHERE lower(email)=lower(?) ORDER BY id",
            (DEFAULT_ADMIN_EMAIL,)).fetchall()]


check("un seul compte par défaut après démarrage", len(comptes()), 1)
create_default_admin()
create_default_admin()
check("redémarrages : toujours un seul compte", len(comptes()), 1)

# Doublons comme en prod, plus un vrai compte qui partage l'adresse.
with get_db() as conn:
    for i in range(3):
        conn.execute("INSERT INTO users (email, nom, password_hash, role, actif, created_at) "
                     "VALUES (?,?,'x','direction',1,'2026-12-07T10:00:00')", (DEFAULT_ADMIN_EMAIL, DEFAULT_ADMIN_NOM))
    conn.execute("INSERT INTO users (email, nom, password_hash, role, actif, created_at, last_login) "
                 "VALUES (?,?,'x','direction',1,'2026-12-07T10:00:00','2026-12-08T09:00:00')",
                 (DEFAULT_ADMIN_EMAIL, "Compte partagé"))
    dup = conn.execute("SELECT max(id) FROM users WHERE nom=?", (DEFAULT_ADMIN_NOM,)).fetchone()[0]
    conn.execute("CREATE TABLE IF NOT EXISTS t_essai_user (user_id INTEGER, v TEXT)")
    conn.execute("INSERT INTO t_essai_user VALUES (?, 'a')", (dup,))
    conn.commit()
check("doublons posés", len(comptes()), 5)

mig = importlib.import_module("app.core.migrations.2026_12_10_users_admin_doublons")
with get_db() as conn:
    mig.appliquer(conn)
restants = comptes()
check("reste le plus ancien et le vrai compte", [c["nom"] for c in restants], [DEFAULT_ADMIN_NOM, "Compte partagé"])
with get_db() as conn:
    check("lignes rattachées retirées",
          conn.execute("SELECT count(*) FROM t_essai_user WHERE user_id=?", (dup,)).fetchone()[0], 0)
    mig.appliquer(conn)
check("rejouable", len(comptes()), 2)

print()
if ECHECS:
    print(f"{len(ECHECS)} échec(s)")
    sys.exit(1)
print("Tous les contrôles passent.")
