"""
Typologie d'un dossier de planning (Test, Nouveau client…).

Référentiel en base, éditable dans Paramètres › Atelier › Typologies de
dossier. Un dossier sans typologie (NULL) s'affiche « - » : c'est le cas
courant, la typologie ne sert qu'à signaler un dossier qui sort de l'ordinaire.
"""

NOM = "planning_typologies"

_SEED = [
    ("Test", 1),
    ("Nouveau client", 2),
    ("Nouveau produit", 3),
    ("Échantillon", 4),
]


def appliquer(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS planning_typologies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            libelle TEXT NOT NULL UNIQUE,
            ordre INTEGER NOT NULL DEFAULT 0,
            actif INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT (datetime('now','localtime'))
        )
    """)
    for libelle, ordre in _SEED:
        conn.execute(
            "INSERT OR IGNORE INTO planning_typologies (libelle, ordre) VALUES (?, ?)",
            (libelle, ordre),
        )
    cols = {r[1] for r in conn.execute("PRAGMA table_info(planning_entries)").fetchall()}
    if cols and "typologie_id" not in cols:
        conn.execute("ALTER TABLE planning_entries ADD COLUMN typologie_id INTEGER")
    conn.commit()
