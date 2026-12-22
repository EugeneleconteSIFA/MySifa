"""Libellés de la colonne voisine lus avec la valeur (22/12/2026).

Un PDF d'OF se lit ligne par ligne : la case de gauche et le libellé de droite
arrivent ensemble. « Bobine de 550 étiquettes Cartons 21 », « 10% Autres
cartons », et, quand le mandrin est vide, « Long. 102 Europe perdues ». Le
nombre de cartons et la longueur ont leur propre case : rien n'est perdu.

`sans_libelle_voisin` sert à la lecture (`of_import.parse_of_pdf`) et à la
reprise des OF déjà importés : une seule définition. La casse compte : elle
est celle du modèle imprimé, pas d'une saisie.
"""
from __future__ import annotations

import json
import re
from typing import Optional

_VOISIN = {
    "conditionnement": re.compile(r"(?:^|\s+)Cartons(?:\s+\d[\d\s]*)?\s*$"),
    "tolerance": re.compile(r"(?:^|\s+)Autres cartons\b.*$"),
    "mandrins_dia": re.compile(r"(?:^|\s+)Long\..*$"),
}


def sans_libelle_voisin(champ: str, texte: Optional[str]) -> Optional[str]:
    """La valeur seule ; None si la case était vide sur le papier."""
    motif = _VOISIN.get(champ)
    if texte is None or motif is None:
        return texte
    return motif.sub("", str(texte)).strip() or None


def reprendre(conn) -> int:
    """Nettoie les OF déjà en base. Renvoie le nombre d'OF corrigés.

    `champs_manuels` ne protège pas ici : l'import PDF y inscrit tout ce qu'il
    lit. Une case qui redevient vide en sort, pour que le pont Access et la
    fiche puissent la remplir.
    """
    from app.services.documents_verite import appliquer_maj, champs_manuels

    n = 0
    for r in conn.execute(
        """SELECT * FROM of_imports WHERE conditionnement LIKE '%Cartons%'
           OR tolerance LIKE '%Autres cartons%' OR mandrins_dia LIKE '%Long.%'"""
    ).fetchall():
        maj = {}
        for champ in _VOISIN:
            propre = sans_libelle_voisin(champ, r[champ])
            if r[champ] is not None and propre != str(r[champ]).strip():
                maj[champ] = propre
        if not maj:
            continue
        appliquer_maj(conn, "of_imports", r["id"], maj, origine="import_pdf",
                      auteur="nettoyage lecture PDF", proteger_manuels=False,
                      autoriser_effacement=True)
        vides = {c for c, v in maj.items() if v is None}
        marques = champs_manuels(r)
        if vides & marques:
            conn.execute("UPDATE of_imports SET champs_manuels=? WHERE id=?",
                         (json.dumps(sorted(marques - vides)), r["id"]))
        n += 1
    return n
