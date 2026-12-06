"""Une icône par nature d'outil — MyProd › Outils et barre latérale du Planning.

Le constat (06/12/2026)
-----------------------
La section « Outils » de MyProd montrait la même paire de ciseaux devant
chaque nature. Une plaque de découpe, un cylindre magnétique et un cliché ne
se ressemblent pas ; la barre latérale doit le dire d'un coup d'œil.

Ce que la migration installe
----------------------------
`outil_types.icone` — la clé d'un pictogramme du jeu d'icônes du front
    (`outil-decoupe`, `outil-cylindre`, `outil-contre-partie`,
    `outil-pelicut`, `outil-cliche`). C'est un attribut de la nature, comme
    `groupe` ou `au_demarrage` : une nature ajoutée plus tard choisit la
    sienne sans release. Vide = pictogramme générique.

Seed : les cinq natures connues de SIFA. On n'écrase jamais une icône déjà
posée.
"""

from __future__ import annotations

import sqlite3

NOM = "outil_types_icone"
DEPEND = ["changement_outil_referentiel", "gc_bases"]

ICONES_SEED = {
    "plaque": "outil-decoupe",
    "magnetique": "outil-cylindre",
    "contre_partie": "outil-contre-partie",
    "pelicut": "outil-pelicut",
    "cliche": "outil-cliche",
}


def _colonnes(conn: sqlite3.Connection, table: str) -> set:
    try:
        return {r[1] for r in conn.execute('PRAGMA table_info("%s")' % table)}
    except sqlite3.Error:
        return set()


def appliquer(conn: sqlite3.Connection) -> None:
    cols = _colonnes(conn, "outil_types")
    if not cols:
        return
    if "icone" not in cols:
        conn.execute("ALTER TABLE outil_types ADD COLUMN icone TEXT NOT NULL DEFAULT ''")
    n = 0
    for cle, icone in ICONES_SEED.items():
        n += conn.execute(
            "UPDATE outil_types SET icone = ? WHERE cle = ? AND COALESCE(icone, '') = ''",
            (icone, cle),
        ).rowcount or 0
    conn.commit()
    print(f"[MySifa] migration {NOM} : {n} nature(s) d'outil avec une icône.")
