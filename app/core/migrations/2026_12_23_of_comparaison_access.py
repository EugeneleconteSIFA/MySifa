"""Test MySifa / Access : la saisie d'origine d'un OF créé des deux côtés.

Access a le dernier mot et réécrit l'OF. Sans cette copie, l'écart entre les
deux saisies disparaîtrait avec la réécriture.
- `mysifa` : ce que MySifa portait avant le premier passage d'Access (JSON) ;
- `access` : les dernières valeurs reçues d'Access (JSON).
"""

NOM = "of_comparaison_access"


def appliquer(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS of_comparaisons_access (
        of_id  INTEGER PRIMARY KEY,
        mysifa TEXT NOT NULL,
        access TEXT NOT NULL,
        vu_le  TEXT)""")
    conn.commit()
