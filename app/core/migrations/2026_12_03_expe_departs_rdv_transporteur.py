"""
Départs : case « Prise de RDV par transporteur ».

Certains transporteurs fixent eux-mêmes la date de livraison avec le client.
Tant que ce rendez-vous n'est pas pris, le départ n'appartient à aucun jour :
le suivi des départs le range dans une section « Prise de RDV » à part,
au-dessus des sections par jour.
"""

NOM = "expe_departs_rdv_transporteur"


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(expe_departs)").fetchall()}
    if "rdv_transporteur" not in cols:
        conn.execute(
            "ALTER TABLE expe_departs ADD COLUMN rdv_transporteur INTEGER NOT NULL DEFAULT 0"
        )
    conn.commit()
