"""
Retire les comptes administrateur par défaut créés en double.

Depuis `users_email_partage` (04/12/2026), l'email n'est plus unique :
`create_default_admin()` reposait sur un INSERT OR IGNORE et recréait le
compte DEFAULT_ADMIN_EMAIL à chaque démarrage du serveur (vingt copies en
une semaine, toutes proposées comme destinataires des étapes majeures de NC).

On garde le compte le plus ancien. Une copie n'est retirée que si elle porte
le nom par défaut et ne s'est jamais connectée : un vrai compte qui partagerait
cette adresse n'est pas touché. Les lignes rattachées par `user_id` (vues des
NC, listes de destinataires…) partent avec elle.
"""

NOM = "users_admin_doublons"
DEPEND = ["users_email_partage"]


def appliquer(conn):
    from config import DEFAULT_ADMIN_EMAIL, DEFAULT_ADMIN_NOM

    email = (DEFAULT_ADMIN_EMAIL or "").strip().lower()
    if not email:
        return
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM users WHERE lower(trim(email)) = ? ORDER BY id", (email,)
    ).fetchall()]
    if len(ids) < 2:
        return
    doublons = [r[0] for r in conn.execute(
        f"""SELECT id FROM users
             WHERE id IN ({",".join("?" * len(ids))}) AND id != ?
               AND nom = ? AND last_login IS NULL""",
        ids + [ids[0], DEFAULT_ADMIN_NOM],
    ).fetchall()]
    if not doublons:
        return
    ph = ",".join("?" * len(doublons))
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name != 'users'"
    ).fetchall()]
    for t in tables:
        cols = {r[1] for r in conn.execute(f'PRAGMA table_info("{t}")').fetchall()}
        if "user_id" in cols:
            conn.execute(f'DELETE FROM "{t}" WHERE user_id IN ({ph})', doublons)
    conn.execute(f"DELETE FROM users WHERE id IN ({ph})", doublons)
    conn.commit()
    print(f"[MySifa] migration users_admin_doublons : {len(doublons)} compte(s) en double retiré(s).")
