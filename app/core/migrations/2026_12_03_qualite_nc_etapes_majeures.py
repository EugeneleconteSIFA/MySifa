"""
MyQualité, non-conformités : pièces jointes par étape, étape majeure, vues.

- `nc_fichiers.suivi_id` : un fichier (photo, PDF, email .msg/.eml…) peut être
  rattaché à une étape du suivi. NULL = fichier de la NC (section « Photos et
  documents »), comme avant.
- `nc_suivis.majeure` : étape majeure (avoir, retour de marchandise, décision…).
  Elle se distingue dans le fil, et c'est sur elle que se proposent l'email au
  client et l'information de la direction.
- `nc_suivis.email_client_at` / `email_client_dest` : trace de l'email envoyé
  au client depuis l'étape. `email_interne_at` / `email_interne_dest` : trace de
  l'email d'information interne.
- `nc_vues` : quand chaque utilisateur a regardé chaque NC pour la dernière
  fois. Une NC modifiée par quelqu'un d'autre depuis est « non vue » : c'est
  le compteur de MyQualité (portail, barre latérale, liste).

Les vues sont initialisées à maintenant pour toutes les NC existantes : le jour
de la mise en production, personne ne voit trente NC « modifiées ».
"""

NOM = "qualite_nc_etapes_majeures"
DEPEND = ["qualite_nc_suivis"]


def appliquer(conn):
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "nc_dossiers" not in tables:
        return

    if "nc_fichiers" in tables:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(nc_fichiers)").fetchall()}
        if "suivi_id" not in cols:
            conn.execute("ALTER TABLE nc_fichiers ADD COLUMN suivi_id INTEGER")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_nc_fichiers_suivi ON nc_fichiers(suivi_id)")

    if "nc_suivis" in tables:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(nc_suivis)").fetchall()}
        for col, decl in (
            ("majeure", "INTEGER NOT NULL DEFAULT 0"),
            ("email_client_at", "TEXT"),
            ("email_client_dest", "TEXT"),
            ("email_interne_at", "TEXT"),
            ("email_interne_dest", "TEXT"),
        ):
            if col not in cols:
                conn.execute(f"ALTER TABLE nc_suivis ADD COLUMN {col} {decl}")

    creee = "nc_vues" not in tables
    conn.execute(
        """CREATE TABLE IF NOT EXISTS nc_vues (
               user_id  INTEGER NOT NULL,
               nc_id    INTEGER NOT NULL,
               vu_at    TEXT NOT NULL,
               PRIMARY KEY (user_id, nc_id)
           )"""
    )
    n = 0
    if creee:
        cur = conn.execute(
            """INSERT OR IGNORE INTO nc_vues (user_id, nc_id, vu_at)
               SELECT u.id, nc.id, strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')
                 FROM users u CROSS JOIN nc_dossiers nc
                WHERE COALESCE(u.actif, 1) = 1"""
        )
        n = cur.rowcount or 0
    conn.commit()
    print(f"[MySifa] migration {NOM} : {n} vue(s) initialisée(s).")
