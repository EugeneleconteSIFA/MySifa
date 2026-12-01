"""
MyAO › Prospects — alimentation par l'IA : import de documents et complément
en masse.

* `prospect_brouillons.type` — d'où vient le brouillon : `recherche` (barre
  de recherche), `import` (plaquette, carte de visite ou catalogue lu par
  Claude), `complement` (complément d'une fiche existante).
* `prospect_brouillons.lot_id`, `fichier_nom`, `champs` (JSON : champs
  complétés, affichés à la validation).
* `prospect_lots` — un complément en masse : total, avancement, statut
  (en_cours, termine, annule, interrompu). Le travail tourne en tâche de fond ;
  chaque résultat arrive en brouillon à valider.
"""

NOM = "prospects_alimentation"
DEPEND = ["prospects_fournisseurs"]


def _colonnes(conn, table):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def appliquer(conn):
    cols = _colonnes(conn, "prospect_brouillons")
    for nom, decl in (("type", "TEXT NOT NULL DEFAULT 'recherche'"), ("lot_id", "INTEGER"),
                      ("fichier_nom", "TEXT"), ("champs", "TEXT")):
        if nom not in cols:
            conn.execute(f"ALTER TABLE prospect_brouillons ADD COLUMN {nom} {decl}")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS prospect_lots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            libelle TEXT,
            total INTEGER NOT NULL DEFAULT 0,
            faits INTEGER NOT NULL DEFAULT 0,
            erreurs INTEGER NOT NULL DEFAULT 0,
            statut TEXT NOT NULL DEFAULT 'en_cours',
            created_by TEXT,
            created_by_id INTEGER,
            created_at TEXT,
            updated_at TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_prospect_brouillons_lot ON prospect_brouillons(lot_id)")
    conn.commit()
