"""
MyAO › Prospects — score de pertinence et lots typés.

* `prospects.score` (0–100), `score_justification`, `score_le` : pertinence
  du prospect pour les achats de l'entreprise, calculée par Claude à partir
  de ce qu'elle achète réellement (matières de MyStock, fournisseurs du
  carnet). Recalculable à la demande.
* `prospect_lots.type` : `complement` (complément des fiches) ou `score`
  (calcul des scores) — les deux tournent en tâche de fond et partagent la
  barre d'avancement.
"""

NOM = "prospects_score"
DEPEND = ["prospects_fournisseurs", "prospects_alimentation"]


def _colonnes(conn, table):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def appliquer(conn):
    cols = _colonnes(conn, "prospects")
    for nom, decl in (("score", "INTEGER"), ("score_justification", "TEXT"), ("score_le", "TEXT")):
        if nom not in cols:
            conn.execute(f"ALTER TABLE prospects ADD COLUMN {nom} {decl}")
    if "type" not in _colonnes(conn, "prospect_lots"):
        conn.execute("ALTER TABLE prospect_lots ADD COLUMN type TEXT NOT NULL DEFAULT 'complement'")
    conn.commit()
