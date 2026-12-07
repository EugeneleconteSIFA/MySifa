"""L'état d'un outil, et ce qu'on en dit — MyProd › Outils.

Le constat (07/12/2026)
-----------------------
L'atelier veut savoir, outil par outil, s'il est neuf ou usagé. Aucune source
ne le dit : le champ `etat` de RVGI vaut 1 sur toutes les plaques, et l'usage
relevé dans MySifa ne remonte qu'à juillet 2026 (une plaque jamais posée
depuis n'est pas forcément neuve). L'information doit donc être saisie.

Ce que la migration installe
----------------------------
`outils_etats` — une ligne par constat : l'outil, son état (clé de
    `OUTIL_ETATS` dans `config.py` : neuf, en_service, use, hs), un
    commentaire facultatif, qui et quand. L'état courant est le dernier
    constat. On garde tout : l'historique dit quand une plaque est passée
    d'« En service » à « Usé », et qui l'a constaté.

Pas de seed : aucun état n'est connu aujourd'hui.
"""

from __future__ import annotations

import sqlite3

NOM = "outils_etats"
DEPEND = ["changement_outil_referentiel"]


def appliquer(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS outils_etats (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            outil_id    INTEGER NOT NULL,
            etat        TEXT NOT NULL,
            commentaire TEXT,
            cree_par    TEXT,
            created_at  TEXT NOT NULL
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_outils_etats_outil ON outils_etats(outil_id, id)"
    )
    conn.commit()
    print(f"[MySifa] migration {NOM} : table outils_etats prête.")
