"""Les sheeters saisis comme plaques passent dans la nature Sheeter.

Le constat (07/12/2026)
-----------------------
Avant que la nature « sheeter » existe, un conducteur a créé au poste deux
outils sous « plaque » faute de mieux : « sheeter » et « 192-24-8 SH CO2 »
(libellé « Sheeter »). Ils apparaissaient dans la liste des plaques de
MyProd › Outils.

Ce que la migration fait
------------------------
Change leur `type_cle` en `sheeter`, et celui de leurs confirmations au
démarrage (`outils_demarrage.type_cle`) pour que la lecture « outil en place
sur la machine » reste cohérente. Les saisies pointent l'outil par son id :
ses poses le suivent sans autre reprise.

Reprise ciblée : les deux numéros relevés, et seulement s'ils sont encore
rangés en plaque. Un numéro déjà présent côté sheeter n'est pas touché
(l'index unique (type_cle, numero) l'interdirait) : la migration le dit.
"""

from __future__ import annotations

import sqlite3

NOM = "outils_sheeters_ranges"
DEPEND = ["outil_types_section_myprod", "outils_au_demarrage"]

NUMEROS = ("sheeter", "192-24-8 SH CO2")


def _tables(conn: sqlite3.Connection) -> set:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def appliquer(conn: sqlite3.Connection) -> None:
    tables = _tables(conn)
    if "outils" not in tables or "outil_types" not in tables:
        return
    if not conn.execute("SELECT 1 FROM outil_types WHERE cle = 'sheeter'").fetchone():
        return
    deplaces, ignores = 0, 0
    for numero in NUMEROS:
        row = conn.execute(
            "SELECT id FROM outils WHERE type_cle = 'plaque' AND numero = ?", (numero,)
        ).fetchone()
        if not row:
            continue
        if conn.execute(
            "SELECT 1 FROM outils WHERE type_cle = 'sheeter' AND numero = ?", (numero,)
        ).fetchone():
            ignores += 1
            continue
        oid = row[0]
        conn.execute(
            "UPDATE outils SET type_cle = 'sheeter', updated_at = datetime('now','localtime') WHERE id = ?",
            (oid,),
        )
        if "outils_demarrage" in tables:
            conn.execute(
                "UPDATE outils_demarrage SET type_cle = 'sheeter' WHERE outil_id = ?", (oid,)
            )
        deplaces += 1
    conn.commit()
    print(f"[MySifa] migration {NOM} : {deplaces} outil(s) rangé(s) en sheeter"
          + (f", {ignores} ignoré(s) (numéro déjà présent côté sheeter)." if ignores else "."))
