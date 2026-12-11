"""
Lectures des scans d'OF par le modèle (11/12/2026).

Le retour de prod d'un OF (cases vertes « Consommation ») est écrit à la main
sur l'OF papier, qui est ensuite scanné. Le modèle lit ces cases et MySifa les
propose à l'ADV. Une lecture coûte un appel : elle est gardée ici, une ligne
par scan, et n'est refaite que sur demande. Rien n'est écrit dans `of_imports` :
l'ADV reprend la proposition, la relit, puis enregistre.
"""

NOM = "of_scan_lectures"


def appliquer(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS of_scan_lectures (
               document_id   INTEGER PRIMARY KEY,
               of_import_id  INTEGER,
               lu_le         TEXT NOT NULL,
               modele        TEXT,
               valeurs       TEXT,
               termine       INTEGER,
               remarques     TEXT,
               erreur        TEXT
           )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_of_scan_lectures_of ON of_scan_lectures(of_import_id)"
    )
