"""Section « Outils » de MyProd : cinq natures, dans l'ordre de l'atelier.

La demande (07/12/2026)
-----------------------
Pour le moment, la section comprend cinq parties, dans cet ordre :
Plaques, Clichés, Magnétiques, Contre-parties, Sheeters.

Ce que la migration fait
------------------------
- Crée la nature `sheeter`. Sa liste existe déjà dans RVGI : les cylindres
  de type 7 de `out_cyl` (« 164-10 SH », « 9134_4 »…), relevés en même temps
  que magnétiques et contre-parties par `changement_outil_sources_rvgi`, mais
  jamais rattachés à une nature. Elle n'est reliée à aucun code opération : la
  saisie atelier n'en est pas changée.
- Range les natures par `outil_types.ordre`, qui décide de l'ordre de la
  barre latérale (et des autres listes de natures).
- Désactive la nature `pelicut` : elle sort de la section. Rien ne pointe
  dessus (aucun outil, aucun code opération) ; la réactiver est une
  mise à jour de `actif`.
"""

from __future__ import annotations

import sqlite3

NOM = "outil_types_section_myprod"
DEPEND = ["changement_outil_referentiel", "changement_outil_sources_rvgi",
          "gc_bases", "outil_types_icone"]

ORDRE = [
    ("plaque", 10),
    ("cliche", 20),
    ("magnetique", 30),
    ("contre_partie", 40),
    ("sheeter", 50),
]
RETIREES = ("pelicut",)


def _colonnes(conn: sqlite3.Connection, table: str) -> set:
    try:
        return {r[1] for r in conn.execute('PRAGMA table_info("%s")' % table)}
    except sqlite3.Error:
        return set()


def appliquer(conn: sqlite3.Connection) -> None:
    cols = _colonnes(conn, "outil_types")
    if not cols:
        return

    sheeter = {
        "cle": "sheeter", "label": "Sheeter", "label_pluriel": "Sheeters",
        "ordre": 50, "actif": 1,
        "source_table": "out_cyl", "source_types": "7",
        "groupe": "Cylindres", "icone": "outil-sheeter",
    }
    noms = [k for k in sheeter if k in cols]
    cree = conn.execute(
        "INSERT OR IGNORE INTO outil_types (%s, created_at) VALUES (%s, datetime('now','localtime'))"
        % (", ".join(noms), ", ".join("?" for _ in noms)),
        [sheeter[k] for k in noms],
    ).rowcount or 0

    n_ordre = 0
    for cle, ordre in ORDRE:
        n_ordre += conn.execute(
            "UPDATE outil_types SET ordre = ? WHERE cle = ? AND ordre <> ?",
            (ordre, cle, ordre),
        ).rowcount or 0

    n_retirees = 0
    for cle in RETIREES:
        n_retirees += conn.execute(
            "UPDATE outil_types SET actif = 0 WHERE cle = ? AND actif = 1", (cle,)
        ).rowcount or 0

    conn.commit()
    print(f"[MySifa] migration {NOM} : sheeter {'créée' if cree else 'déjà là'}, "
          f"{n_ordre} nature(s) reclassée(s), {n_retirees} retirée(s) de la section.")
