"""
MyStock — poids à vide d'une référence palette.

Pourquoi
--------
Le calcul de poids de MyExpé demandait de taper le poids d'une palette à la
main, et un envoi part souvent sur plusieurs styles de palettes (Europe,
perdue, demi-palette). Le poids appartient à la référence : on le saisit une
fois dans MyStock, MyExpé le lit.

Ce que fait la migration
------------------------
- Colonne `matieres_premieres.poids_palette_kg` (REAL, NULL = non renseigné).
  N'a de sens que pour `categorie = 'palette'`.
"""

from __future__ import annotations

import sqlite3

NOM = "mp_poids_palette"


def appliquer(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(matieres_premieres)").fetchall()}
    if "poids_palette_kg" not in cols:
        conn.execute("ALTER TABLE matieres_premieres ADD COLUMN poids_palette_kg REAL")
    conn.commit()
