"""
Journal automatique de marche : durée de « marche stable ».

Après « Démarrer un dossier » ou une opération de calage, tout ce qui précède
la première marche sans interruption d'au moins `marche_stable_s` secondes
est du calage : le calage se déduit du dossier, choix d'Eugène le 17/12/2026.
120 s par défaut, réglable dans Paramètres › Machines › Données automate.

Étude : `docs/donnees-machine-opcua.md`.
"""

NOM = "machine_sources_marche_stable"
DEPEND = ["machine_sources_arrets"]


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(machine_sources)")}
    if "marche_stable_s" not in cols:
        conn.execute("ALTER TABLE machine_sources ADD COLUMN marche_stable_s INTEGER NOT NULL DEFAULT 120")
    conn.commit()
