"""
Notes produit signalees au planning.

Le probleme (14/12/2026, reclamation client « probleme d'enroulement ») : une
production qui a pose probleme chez le client repasse des semaines plus tard,
et rien ne le rappelle a celui qui la place au planning. La note existe peut-etre
dans la memoire produit, mais elle n'est lue qu'en ouvrant la fiche produit —
ce que personne ne fait au moment de planifier.

`alerte_planning = 1` : la note s'affiche sur tout dossier a produire de la meme
reference produit (`ref_produit_norm`), au planning. Une note perimee
(`obsolete = 1`) ne s'affiche plus, sans qu'il faille retirer le drapeau.
"""

NOM = "savoir_alerte_planning"
DEPEND = ["produit_memoire_tables"]


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(produit_savoirs)").fetchall()}
    if "alerte_planning" not in cols:
        conn.execute(
            "ALTER TABLE produit_savoirs "
            "ADD COLUMN alerte_planning INTEGER NOT NULL DEFAULT 0"
        )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_produit_savoirs_alerte "
        "ON produit_savoirs(ref_produit_norm) WHERE alerte_planning = 1 AND obsolete = 0"
    )
    conn.commit()
