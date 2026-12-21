"""
Journal automatique de marche : durée à partir de laquelle un arrêt doit
être saisi.

Le conducteur n'a pas à saisir les arrêts courts (2 min, 2 min 30) : seuls
les plus longs sont « à qualifier », choix d'Eugène le 21/12/2026. Les arrêts
plus courts restent visibles dans le journal et comptés dans les arrêts.
300 s (5 min) par défaut, réglable dans Paramètres › Machines › Données
automate.

Étude : `docs/donnees-machine-opcua.md`.
"""

NOM = "machine_sources_saisie_arret"
DEPEND = ["machine_sources_marche_stable"]


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(machine_sources)")}
    if "saisie_arret_min_s" not in cols:
        conn.execute("ALTER TABLE machine_sources ADD COLUMN saisie_arret_min_s INTEGER NOT NULL DEFAULT 300")
    conn.commit()
