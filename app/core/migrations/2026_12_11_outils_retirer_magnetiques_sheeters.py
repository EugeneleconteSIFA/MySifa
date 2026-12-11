"""Section « Outils » de MyProd : retrait des Magnétiques et des Sheeters.

La demande (11/12/2026)
-----------------------
« Tu peux enlever les sections Magnétiques et sheeters, elles ne sont plus
utiles. »

Ce que la migration fait
------------------------
Passe `outil_types.actif` à 0 pour `magnetique` et `sheeter`, comme
`outil_types_section_myprod` l'a fait pour `pelicut`. Les deux natures
sortent de la barre latérale de MyProd › Outils, du journal des poses et
des contrôles au démarrage. Rien n'est supprimé : les références, leurs
constats et les saisies passées restent en base, et les réactiver revient à
remettre `actif` à 1.

Ne s'applique qu'une fois (par son NOM) : une nature réactivée ensuite à la
main n'est pas désactivée de nouveau.
"""

from __future__ import annotations

import sqlite3

NOM = "outils_retirer_magnetiques_sheeters"
DEPEND = ["outil_types_section_myprod"]

RETIREES = ("magnetique", "sheeter")


def appliquer(conn: sqlite3.Connection) -> None:
    try:
        cols = {r[1] for r in conn.execute('PRAGMA table_info("outil_types")')}
    except sqlite3.Error:
        return
    if "actif" not in cols:
        return
    n = 0
    for cle in RETIREES:
        n += conn.execute(
            "UPDATE outil_types SET actif = 0 WHERE cle = ? AND actif = 1", (cle,)
        ).rowcount or 0
    conn.commit()
    print(f"[MySifa] migration {NOM} : {n} nature(s) retirée(s) de la section Outils.")
