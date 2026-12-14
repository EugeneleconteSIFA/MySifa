"""Salle d'encre : fréquence d'inventaire réglable (Eugène, 14/12/2026).

Une ligne par salle, réglée depuis l'écran de la salle. Sans ligne, la salle
prend `ENCRE_INVENTAIRE_FREQUENCE_JOURS` (config.py). Le menu de MyStock
affiche « À faire » sur Encres quand le dernier inventaire clos date de plus
longtemps que cette fréquence.
"""

NOM = "salle_encre_frequence"
DEPEND = ["salle_encre"]


def appliquer(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS salle_inventaire_reglages (
            salle           TEXT PRIMARY KEY,
            frequence_jours INTEGER NOT NULL,
            maj_le          TEXT,
            maj_par         TEXT
        )"""
    )
    conn.commit()
