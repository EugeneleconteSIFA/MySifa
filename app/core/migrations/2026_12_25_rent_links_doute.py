"""
La raison pour laquelle une proposition de rattachement attend quelqu'un.

`motif` dit tout ce qui rapproche le devis du dossier ; `doute` dit la seule
chose à vérifier avant de confirmer (« prix différent : 3,60 € vendu, 3,50 € au
devis »). Affichée sous « Rattachement proposé — à confirmer », elle n'était
lisible qu'au survol (retour du 25/12/2026). Vide sur une liaison décidée ou
validée d'office. Le moteur la réécrit à chaque passage.
"""

NOM = "rent_links_doute"
DEPEND = ["rent_liens_origine_validation"]


def appliquer(conn):
    colonnes = {r[1] for r in conn.execute("PRAGMA table_info(rent_links)").fetchall()}
    if "doute" not in colonnes:
        conn.execute("ALTER TABLE rent_links ADD COLUMN doute TEXT NOT NULL DEFAULT ''")
    conn.commit()
