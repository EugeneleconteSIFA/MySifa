"""Seuil d'usure d'une nature d'outil — MyProd › Outils.

Décision du 08/12/2026 : un outil est valide sauf signalé HS. À côté, chaque
nature a son seuil d'usure, réglé depuis sa section de MyProd (bouton de
réglages en haut à droite) : au-delà, le métrage de l'outil est signalé
« seuil dépassé », compté depuis sa dernière remise en service.

`outil_types.seuil_usure_m` — mètres, propre à chaque nature. Vide : aucune
alerte. Aucune valeur n'est posée ici : la durée de vie d'un outil n'est pas
encore connue.

Même NOM que la version du 07/12 retirée le lendemain : passée sur v1 seule,
la colonne y existe déjà, et le corps ne fait rien si elle est là.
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
