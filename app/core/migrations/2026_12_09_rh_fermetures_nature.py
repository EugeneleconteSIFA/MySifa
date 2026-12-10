"""
Planning RH : une fermeture peut être un jour férié.

`nature` vaut 'fermeture' (défaut : un congé posé à chaque employé, comme
avant) ou 'ferie' : aucun congé n'est créé, les dates sont simplement non
travaillées pour tout le monde. Elles s'ajoutent alors aux fériés nationaux
(config.FERIES_NATIONAUX_FR) dans le calcul des jours ouvrés d'un congé, la
grille du planning, l'impression et le calendrier des congés.
"""

NOM = "rh_fermetures_nature"
DEPEND = ["rh_fermetures_collectives"]


def appliquer(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(rh_fermetures)").fetchall()}
    if "nature" not in cols:
        conn.execute("ALTER TABLE rh_fermetures ADD COLUMN nature TEXT NOT NULL DEFAULT 'fermeture'")
    conn.commit()
