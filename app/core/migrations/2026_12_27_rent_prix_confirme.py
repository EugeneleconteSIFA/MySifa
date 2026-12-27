"""
« C'est le bon devis », malgré un prix qui n'est pas le sien.

L'onglet Rentabilité › Devis à revoir liste les rattachements validés dont le
prix vendu s'écarte du devis. Certains sont justes (prix renégocié) : sans
trace de la décision, ils reviendraient à chaque ouverture. On garde le PRIX
confirmé : si le prix vendu change ensuite, le dossier revient dans la liste.
Effacé dès que le devis du dossier change.
"""

NOM = "rent_links_prix_confirme"
DEPEND = ["rent_liens_origine_validation"]


def appliquer(conn):
    colonnes = {r[1] for r in conn.execute("PRAGMA table_info(rent_links)").fetchall()}
    for nom, typ in (("prix_confirme", "REAL"), ("prix_confirme_par", "TEXT"), ("prix_confirme_at", "TEXT")):
        if nom not in colonnes:
            conn.execute(f"ALTER TABLE rent_links ADD COLUMN {nom} {typ}")
    conn.commit()
