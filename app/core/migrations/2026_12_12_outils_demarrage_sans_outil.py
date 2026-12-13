"""Cliché confirmé au démarrage, et réponse « pas de cliché ».

Le besoin (12/12/2026)
----------------------
Le suivi des outils dans MyProd veut connaître le cliché en place sur chaque
dossier, comme la plaque. Même fenêtre « Démarrer un dossier », même
mécanisme : proposé (fiche, sinon en place sur la machine), confirmé ou
changé. Mais tous les dossiers n'ont pas de cliché : le conducteur doit
pouvoir répondre « pas de cliché », et cette réponse se garde — sans elle, un
dossier sans cliché et un oubli se confondent, et le cliché du dossier
précédent resterait « en place » à tort.

Ce que la migration installe
----------------------------
`outil_types.sans_outil_admis` — la nature admet-elle la réponse « aucun »
    au démarrage ? Attribut du référentiel, seedé à 1 pour le cliché. Une
    plaque, elle, tourne toujours.

`outil_types.au_demarrage` passe à 1 pour le cliché.

`outils_demarrage.sans_outil` — 1 quand le conducteur a répondu « aucun ».
    `outil_id` devient alors facultatif : la table est reconstruite (SQLite ne
    sait pas retirer un NOT NULL), les lignes existantes sont recopiées telles
    quelles.
"""

from __future__ import annotations

import sqlite3

NOM = "outils_demarrage_sans_outil"
DEPEND = ["outils_au_demarrage", "outils_meme_reference", "outils_sheeters_ranges"]

TYPES_SANS_OUTIL_ADMIS = ("cliche",)
TYPES_AU_DEMARRAGE = ("cliche",)

_COLONNES = (
    "id, saisie_id, type_cle, rang, outil_id, outil_prevu_id, numero_prevu, "
    "conforme, machine, no_dossier, date_operation, cree_par, created_at"
)


def _colonnes(conn: sqlite3.Connection, table: str) -> dict:
    try:
        return {r[1]: r for r in conn.execute('PRAGMA table_info("%s")' % table)}
    except sqlite3.Error:
        return {}


def _index(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_outils_demarrage_saisie "
        "ON outils_demarrage(saisie_id, type_cle, rang)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_outils_demarrage_outil "
        "ON outils_demarrage(outil_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_outils_demarrage_machine "
        "ON outils_demarrage(machine, date_operation)"
    )


def appliquer(conn: sqlite3.Connection) -> None:
    types = _colonnes(conn, "outil_types")
    n_types = 0
    if types:
        if "sans_outil_admis" not in types:
            conn.execute(
                "ALTER TABLE outil_types ADD COLUMN sans_outil_admis INTEGER NOT NULL DEFAULT 0"
            )
            for cle in TYPES_SANS_OUTIL_ADMIS:
                conn.execute("UPDATE outil_types SET sans_outil_admis = 1 WHERE cle = ?", (cle,))
            # Activation au démarrage posée une seule fois, avec la colonne :
            # si l'atelier la retire ensuite, la migration ne la remet pas.
            if "au_demarrage" in types:
                for cle in TYPES_AU_DEMARRAGE:
                    n_types += conn.execute(
                        "UPDATE outil_types SET au_demarrage = 1 WHERE cle = ?", (cle,)
                    ).rowcount or 0

    cols = _colonnes(conn, "outils_demarrage")
    n_lignes = 0
    if cols and "sans_outil" not in cols:
        conn.execute("""
            CREATE TABLE outils_demarrage_nouv (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                saisie_id      INTEGER NOT NULL,
                type_cle       TEXT    NOT NULL,
                rang           INTEGER NOT NULL DEFAULT 1,
                outil_id       INTEGER,
                sans_outil     INTEGER NOT NULL DEFAULT 0,
                outil_prevu_id INTEGER,
                numero_prevu   TEXT,
                conforme       INTEGER,
                machine        TEXT,
                no_dossier     TEXT,
                date_operation TEXT,
                cree_par       TEXT,
                created_at     TEXT
            )
        """)
        n_lignes = conn.execute(
            f"INSERT INTO outils_demarrage_nouv ({_COLONNES}) "
            f"SELECT {_COLONNES} FROM outils_demarrage"
        ).rowcount or 0
        conn.execute("DROP TABLE outils_demarrage")
        conn.execute("ALTER TABLE outils_demarrage_nouv RENAME TO outils_demarrage")
    if cols:
        _index(conn)
    conn.commit()
    print(f"[MySifa] migration {NOM} : {n_types} nature(s) ajoutée(s) au démarrage, "
          f"{n_lignes} confirmation(s) recopiée(s).")
