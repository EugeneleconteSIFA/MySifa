"""Couleurs d'encre : noms génériques des articles en stock (14/12/2026).

La salle d'encre affiche une pastille par encre, tirée de la désignation de
l'article (« Nutriflex 10 Process Cyan C E13 », « UV - ... - TRANSP WHITE »).
Le référentiel ne connaissait que les Pantone des fiches techniques : la
quadrichromie, le blanc et les noms simples (orange, rouge, noir…) restaient
sans teinte. On les ajoute, en approximation écran, modifiables dans
Paramètres › Fabrication › Impression. INSERT OR IGNORE : une teinte déjà
saisie n'est pas écrasée.
"""

from __future__ import annotations

from datetime import datetime

NOM = "encres_couleurs_noms_generiques"
DEPEND = ["encres_couleurs"]

SEED = [
    ("PROCESS CYAN C", "Pantone Process Cyan C", "#009FDF"),
    ("PROCESS MAGENTA C", "Pantone Process Magenta C", "#D0006F"),
    ("PROCESS YELLOW C", "Pantone Process Yellow C", "#F6E500"),
    ("PROCESS BLACK C", "Pantone Process Black C", "#27251F"),
    ("JAUNE QUADRI", "Jaune quadri", "#F6E500"),
    ("GREEN YELLOW", "Jaune vert", "#C4D600"),
    ("GREENISH YELLOW", "Jaune vert", "#C4D600"),
    ("ORANGE", "Orange", "#FE5000"),
    ("RED", "Rouge", "#EF3340"),
    ("ROUGE", "Rouge", "#EF3340"),
    ("BLUE", "Bleu", "#10069F"),
    ("BLEU", "Bleu", "#0033A0"),
    ("VERT", "Vert", "#00AB84"),
    ("JAUNE", "Jaune", "#FEDD00"),
    ("NOIR", "Noir", "#2D2926"),
    ("GRIS", "Gris", "#A2AAAD"),
    ("WHITE", "Blanc", "#FFFFFF"),
    ("BLANC", "Blanc", "#FFFFFF"),
    ("TRANSPARENT WHITE", "Blanc transparent", "#EEF1F4"),
]


def appliquer(conn) -> None:
    quand = datetime.now().isoformat(timespec="seconds")
    n = 0
    for code, libelle, hx in SEED:
        cur = conn.execute(
            "INSERT OR IGNORE INTO encres_couleurs"
            " (code, cle, libelle, hex, actif, created_at) VALUES (?,?,?,?,1,?)",
            (code, code, libelle, hx, quand),
        )
        n += cur.rowcount or 0
    conn.commit()
    print(f"[MySifa] migration {NOM} : {n} couleur(s) d'encre ajoutée(s).")
