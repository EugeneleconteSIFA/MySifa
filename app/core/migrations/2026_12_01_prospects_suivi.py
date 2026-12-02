"""
MyAO › Prospects — suivi : pipeline de statuts, journal des échanges,
relances, favoris.

* `prospect_statuts` — les étapes du pipeline, en base et éditables (libellé,
  ordre, actif). La colonne `role` dit ce que le code doit savoir d'une étape
  sans jamais lire son code : `initial` (statut d'un prospect créé),
  `contacte` (posé au premier email, date `contacte_le`), `converti` (posé
  par « Passer en fournisseur ») et `ecarte`. Une étape à rôle ne se
  supprime pas.
* `prospect_echanges` — le journal d'un prospect : email envoyé, appel,
  note… (types : PROSPECT_TYPES_ECHANGE de config.py).
* `prospects.relance_le` — date de relance prévue ; en retard si passée.
* `prospect_favoris` — favoris par utilisateur (« Mes favoris »).

Le statut « en discussion » de la première version n'existe plus dans le
pipeline : ses prospects passent à « contacté ».
"""

from datetime import datetime

NOM = "prospects_suivi"
DEPEND = ["prospects_fournisseurs"]

_STATUTS = [
    # (code, libellé, ordre, rôle)
    ("a_contacter", "À contacter", 10, "initial"),
    ("contacte", "Contacté", 20, "contacte"),
    ("echantillon", "Échantillon demandé", 30, None),
    ("devis", "Devis", 40, None),
    ("converti", "Fournisseur", 50, "converti"),
    ("ecarte", "Écarté", 60, "ecarte"),
]


def _colonnes(conn, table):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def appliquer(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS prospect_statuts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            libelle TEXT NOT NULL,
            ordre INTEGER NOT NULL DEFAULT 100,
            role TEXT,
            actif INTEGER NOT NULL DEFAULT 1,
            created_at TEXT,
            updated_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS prospect_echanges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            prospect_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            date_echange TEXT NOT NULL,
            contenu TEXT,
            auteur TEXT,
            auteur_id INTEGER,
            created_at TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_prospect_echanges_prospect ON prospect_echanges(prospect_id)")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS prospect_favoris (
            user_id INTEGER NOT NULL,
            prospect_id INTEGER NOT NULL,
            created_at TEXT,
            PRIMARY KEY (user_id, prospect_id)
        )
        """
    )
    if "relance_le" not in _colonnes(conn, "prospects"):
        conn.execute("ALTER TABLE prospects ADD COLUMN relance_le TEXT")

    maintenant = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    for code, libelle, ordre, role in _STATUTS:
        conn.execute(
            "INSERT OR IGNORE INTO prospect_statuts (code, libelle, ordre, role, actif, created_at, updated_at) "
            "VALUES (?,?,?,?,1,?,?)",
            (code, libelle, ordre, role, maintenant, maintenant),
        )
    n = conn.execute("UPDATE prospects SET statut='contacte' WHERE statut='en_discussion'").rowcount
    conn.commit()
    print(f"[MySifa] migration {NOM} : {n} prospect(s) « en discussion » passé(s) à « contacté ».")
