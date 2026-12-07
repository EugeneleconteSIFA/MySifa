"""La fiche technique d'un dossier du Planning peut être choisie à la main.

Demande d'Eugène (07/12/2026) : dans le Planning, choisir une fiche existante
ou en créer une pour un dossier, comme on relie déjà un OF. Jusqu'ici la fiche
d'un dossier était toujours devinée par `fiche_choix.choisir_fiche`
(référence produit, machine, laize) ; quand la référence du dossier est fausse
ou absente, aucune fiche ne sortait, ou celle d'un autre produit.

`planning_entries.fiche_technique_id` porte le choix. NULL = choix
automatique, comme avant. Une valeur remplace le choix automatique PARTOUT
(décision d'Eugène) : aperçu, besoins matières, déstockage, aide conducteur,
étiquettes, contrôles de cohérence. `fiche_choisie_par` / `fiche_choisie_le`
disent qui a tranché et quand.

Pas de reprise : aucun dossier existant n'a de choix manuel.
"""

from __future__ import annotations

import sqlite3

NOM = "planning_fiche_choisie"
DEPEND: list = []

COLONNES = (
    ("fiche_technique_id", "INTEGER"),
    ("fiche_choisie_par", "TEXT"),
    ("fiche_choisie_le", "TEXT"),
)


def appliquer(conn: sqlite3.Connection) -> None:
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='planning_entries'"
    ).fetchone():
        return
    existantes = {r[1] for r in conn.execute("PRAGMA table_info(planning_entries)")}
    for nom, type_ in COLONNES:
        if nom not in existantes:
            conn.execute(f"ALTER TABLE planning_entries ADD COLUMN {nom} {type_}")
