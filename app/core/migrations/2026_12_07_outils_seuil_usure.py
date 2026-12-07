"""Seuil d'usure d'une nature d'outil — MyProd › Outils.

Décision du 07/12/2026 : « Neuf » et « En service » se déduisent des
saisies ; l'atelier ne déclare à la main que ce qui se voit (Usé, HS, Remis en
état). Entre les deux, MySifa signale « À surveiller » une plaque dont le
métrage dépasse un seuil, avant que quelqu'un la déclare usée.

`outil_types.seuil_usure_m` — mètres au-delà desquels un outil de cette
nature est à surveiller, comptés depuis sa dernière remise en état. Vide :
aucune alerte. Réglé dans Paramètres › Outils ; aucune valeur n'est posée ici,
la durée de vie d'une plaque n'est pas encore connue.
"""

from __future__ import annotations

import sqlite3

NOM = "outils_seuil_usure"
DEPEND = ["changement_outil_referentiel"]


def appliquer(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(outil_types)").fetchall()}
    if "seuil_usure_m" not in cols:
        conn.execute("ALTER TABLE outil_types ADD COLUMN seuil_usure_m REAL")
    conn.commit()
    print(f"[MySifa] migration {NOM} : colonne outil_types.seuil_usure_m prête.")
