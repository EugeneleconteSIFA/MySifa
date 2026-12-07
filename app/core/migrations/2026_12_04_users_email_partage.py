"""
Comptes : plusieurs personnes peuvent partager une meme adresse email.

Cas reel : une boite de service (commandes@...) utilisee par plusieurs
personnes, chacune avec son propre compte. Ce qui distingue les comptes est
l'identifiant prenom.nom (deja unique, index idx_users_identifiant) ; c'est
avec lui qu'on se connecte quand l'email est partage.

SQLite ne sait pas retirer une contrainte UNIQUE de colonne : la table `users`
est reconstruite a partir de son propre schema, sans le UNIQUE sur `email`.
Toutes les colonnes ajoutees au fil des migrations sont donc conservees, les
id aussi (les references depuis les autres tables restent valides). Les index
de la table sont recrees a l'identique.
"""

import re

NOM = "users_email_partage"


def _sql_sans_unique_email(sql: str) -> str:
    # "email TEXT UNIQUE NOT NULL" -> "email TEXT NOT NULL"
    return re.sub(r"(\bemail\s+TEXT\b[^,]*?)\s+UNIQUE\b", r"\1", sql, count=1, flags=re.I)


def appliquer(conn):
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='users'"
    ).fetchone()
    if not row:
        return
    sql = row[0] or ""
    nouveau = _sql_sans_unique_email(sql)
    if nouveau == sql:
        return  # deja sans contrainte d'unicite sur l'email

    index = [
        r[0] for r in conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name='users' AND sql IS NOT NULL"
        ).fetchall()
    ]
    triggers = [
        r[0] for r in conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='trigger' AND tbl_name='users' AND sql IS NOT NULL"
        ).fetchall()
    ]

    conn.commit()
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("DROP TABLE IF EXISTS users_nouv")
    creation = re.sub(r"^\s*CREATE\s+TABLE\s+(IF\s+NOT\s+EXISTS\s+)?[\"`\[]?users[\"`\]]?",
                      "CREATE TABLE users_nouv", nouveau, count=1, flags=re.I)
    conn.execute(creation)
    cols = ", ".join(f'"{r[1]}"' for r in conn.execute("PRAGMA table_info(users)").fetchall())
    conn.execute(f"INSERT INTO users_nouv ({cols}) SELECT {cols} FROM users")
    n = conn.execute("SELECT COUNT(*) FROM users_nouv").fetchone()[0]
    conn.execute("DROP TABLE users")
    conn.execute("ALTER TABLE users_nouv RENAME TO users")
    for s in index + triggers:
        conn.execute(s)
    conn.commit()
    print(f"[MySifa] migration users_email_partage : {n} compte(s) repris, email non unique.")
