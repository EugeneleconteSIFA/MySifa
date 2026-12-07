"""Un signalement HS relié à la saisie qui l'a fait — MyProd › Outils.

Décision du 08/12/2026 : plus d'échelle d'usure, un outil est valide sauf
signalé HS. Le conducteur le signale dans SaisieProd, en cochant « Signaler
HS » sous l'outil démonté d'un changement d'outil.

`outils_etats.saisie_id` — la saisie de changement d'outil d'où vient le
signalement : la fiche de l'outil dit alors sur quelle machine et quel
dossier il a été déclaré HS. Vide pour un signalement fait depuis MyProd.
"""

from __future__ import annotations

import sqlite3

NOM = "outils_etats_saisie"
DEPEND = ["outils_etats"]


def appliquer(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(outils_etats)").fetchall()}
    if "saisie_id" not in cols:
        conn.execute("ALTER TABLE outils_etats ADD COLUMN saisie_id INTEGER")
    conn.commit()
    print(f"[MySifa] migration {NOM} : colonne outils_etats.saisie_id prête.")
