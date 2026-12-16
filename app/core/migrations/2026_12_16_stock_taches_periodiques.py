"""
Contrôles périodiques des produits finis (MyStock).

- `stock_taches_passages` : un passage par tâche périodique (rapport des
  valorisations suspectes toutes les deux semaines, remise en forme des
  désignations chaque semaine). La boucle de `main.py` y lit la date du
  dernier passage réussi pour savoir si la tâche est due.
- `produits_libelles_historique` : chaque désignation réécrite par la tâche
  hebdomadaire, avant et après, pour pouvoir relire ou revenir en arrière.
"""

NOM = "stock_taches_periodiques"


def appliquer(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS stock_taches_passages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tache TEXT NOT NULL,
            passe_le TEXT NOT NULL,
            declencheur TEXT NOT NULL DEFAULT 'auto',
            reussi INTEGER NOT NULL DEFAULT 0,
            resultat TEXT,
            erreur TEXT
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_stock_taches_passages_tache "
        "ON stock_taches_passages(tache, passe_le)"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS produits_libelles_historique (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            produit_id INTEGER NOT NULL,
            reference TEXT,
            avant TEXT,
            apres TEXT,
            motif TEXT NOT NULL,
            modifie_le TEXT NOT NULL
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_produits_libelles_historique_produit "
        "ON produits_libelles_historique(produit_id)"
    )
    conn.commit()
