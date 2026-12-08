"""Nature d'outil dont les références désignent un modèle — MyProd › Outils.

Décision du 09/12/2026 : une contre-partie, un magnétique ou un sheeter RVGI
(table `out_cyl`) est un MODÈLE (nombre de dents, développé) qui peut exister
en plusieurs exemplaires (27 modèles sur 127 en ont 2 à 4). SaisieProd ne dit
pas quel exemplaire est monté : le métrage d'une pièce précise est inconnu.
Pour une telle nature, MyProd n'affiche ni jauge ni seuil d'usure, et ne
propose pas « Signaler HS » ; le métrage reste, tous exemplaires confondus.

`outil_types.reference_modele` — 1 pour ces natures, réglable dans la fenêtre
des paramètres de chaque section. Valeur de départ : les natures lues dans la
table RVGI des cylindres (`source_table = 'out_cyl'`), seulement à la création
de la colonne : un réglage fait ensuite n'est jamais écrasé.
"""

from __future__ import annotations

import sqlite3

NOM = "outils_reference_modele"
DEPEND = ["outils_seuil_usure"]


def appliquer(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(outil_types)").fetchall()}
    n = 0
    if "reference_modele" not in cols:
        conn.execute("ALTER TABLE outil_types ADD COLUMN reference_modele INTEGER NOT NULL DEFAULT 0")
        if "source_table" in cols:
            n = conn.execute(
                "UPDATE outil_types SET reference_modele = 1 WHERE source_table = 'out_cyl'"
            ).rowcount
    conn.commit()
    print(f"[MySifa] migration {NOM} : {n} nature(s) en références-modèles.")
