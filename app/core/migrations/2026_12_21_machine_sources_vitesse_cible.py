"""
Vue En direct, indicateur de type TRS : vitesse de référence de la machine
pour le facteur performance (vitesse effective du poste / vitesse cible).

Vide par défaut : la vue prend alors la vitesse habituelle de la machine,
lue sur l'automate (90e centile des vitesses en marche des 7 derniers
jours). Réglable dans Paramètres › Machines › Données automate.

Étude : `docs/donnees-machine-opcua.md`.
"""

NOM = "machine_sources_vitesse_cible"
DEPEND = ["machine_sources_saisie_arret"]


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(machine_sources)")}
    if "vitesse_cible" not in cols:
        conn.execute("ALTER TABLE machine_sources ADD COLUMN vitesse_cible REAL")
    conn.commit()
