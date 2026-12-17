"""
Saisie assistée par l'automate : durée de « marche stable ».

Quand la saisie en cours est un calage, un début de dossier ou un arrêt et
que la machine tourne sans interruption depuis au moins `marche_stable_s`
secondes, MySifa propose de saisir la production (ou la reprise) à l'heure
où elle est repartie. 120 s par défaut : le calage se déduit du dossier,
choix d'Eugène le 17/12/2026 (tout ce qui précède la première marche stable
après « Démarrer un dossier » est du calage). Réglable dans Paramètres ›
Machines › Données automate.

Étude : `docs/donnees-machine-opcua.md`.
"""

NOM = "machine_sources_marche_stable"
DEPEND = ["machine_sources_arrets"]


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(machine_sources)")}
    if "marche_stable_s" not in cols:
        conn.execute("ALTER TABLE machine_sources ADD COLUMN marche_stable_s INTEGER NOT NULL DEFAULT 120")
    conn.commit()
