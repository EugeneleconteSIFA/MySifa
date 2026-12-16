"""Remise en forme hebdomadaire des désignations de produits finis.

Les désignations de MyStock viennent de trois chemins (import d'avril, articles
RVGI, saisies à la main) et ne suivent pas la même typographie :
« ETIQUETTE 105X148MM », « Etiq.30 x 10 mm, », « Eiquette 100 x 70 mm ». Pire,
certaines ne sont pas des libellés du tout : « Production | 2026-05-29 |
Palette de 211 Cartons », commentaire du premier mouvement pris pour
désignation à la création du produit.

Chaque semaine (boucle de `main.py`, via `stock_taches`) :

1. une désignation de remplissage (vide, référence, commentaire de mouvement,
   cf. `rvgi_produits.designation_provisoire`) prend le libellé de l'article
   RVGI ;
2. toute désignation passe par `normaliser()`, qui ne corrige que la
   TYPOGRAPHIE (décision d'Eugène du 16/12/2026) : le mot « Etiquette » en
   tête, les dimensions « 105 x 148 mm », les espaces et la ponctuation
   orpheline. Les préfixes de conditionnement (« PL135.000/ », « B500/ ») et
   le vocabulaire restent tels quels.

`normaliser` est idempotente : un second passage ne change rien. Chaque
réécriture est tracée dans `produits_libelles_historique`. RVGI n'est jamais
modifié.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.services import rvgi_produits

# Le mot « étiquette » en tête du premier segment, seul ou après un préfixe de
# conditionnement (« B500/ »), sous ses formes abrégées ou fautives.
_MOT_ETIQUETTE = re.compile(
    r"(^|/)\s*(?:[ée]tiq\.?|etiquette|[ée]tiquette|eiquette|etiqette)(?=\s|\d|$)",
    re.IGNORECASE,
)
# « 105X148MM », « 50 x 38.4 mm », « 100x50 » : deux nombres et un « x ».
_DIMENSIONS = re.compile(
    r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*[xX×]\s*(\d+(?:[.,]\d+)?)(\s*mm\b)?",
    re.IGNORECASE,
)
# « M.40 » → « M. 40 » (mandrin).
_MANDRIN = re.compile(r"\bM\.(?=\d)")


def _decimale(n: str) -> str:
    """« 38.4 » → « 38,4 » : une ou deux décimales, jamais un séparateur de
    milliers (« 1.250 » reste tel quel)."""
    return re.sub(r"^(\d+)\.(\d{1,2})$", r"\1,\2", n)


def _dimensions(m: re.Match) -> str:
    unite = " mm" if m.group(3) else ""
    return "%s x %s%s" % (_decimale(m.group(1)), _decimale(m.group(2)), unite)


def _segment(s: str, premier: bool) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    if premier:
        s = _MOT_ETIQUETTE.sub(lambda m: m.group(1) + "Etiquette ", s, count=1)
    s = _DIMENSIONS.sub(_dimensions, s)
    s = _MANDRIN.sub("M. ", s)
    s = re.sub(r"\s+([,;])", r"\1", s)              # « mm , » → « mm, »
    s = re.sub(r"([,;])(?=[A-Za-zÀ-ÿ])", r"\1 ", s)  # « Perm.,M. » → « Perm., M. »
    s = re.sub(r",{2,}", ",", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^[\s,;]+|[\s,;]+$", "", s)         # virgule orpheline en tête ou en fin
    s = re.sub(r"\bmm\.$", "mm", s)                 # « mm. » en fin de segment
    return s


def normaliser(designation: Any) -> str:
    """Typographie seule ; le sens ne change pas. Idempotente."""
    texte = str(designation or "")
    if not texte.strip():
        return texte.strip()
    segments = [p for p in (_segment(x, i == 0) for i, x in enumerate(texte.split("|"))) if p]
    return " | ".join(segments)


def _libelle_rvgi(erp: Optional[sqlite3.Connection], produit: Dict[str, Any]) -> str:
    if erp is None:
        return ""
    for code1, code2 in rvgi_produits._codes_candidats(produit):
        libelle = rvgi_produits._libelle_article(erp, code1, code2)
        if libelle:
            return libelle
    return ""


def proposer(conn: sqlite3.Connection, erp: Optional[sqlite3.Connection]) -> List[Dict[str, Any]]:
    """Ce que le passage changerait, sans rien écrire."""
    out: List[Dict[str, Any]] = []
    for r in conn.execute(
        "SELECT id, reference, designation, rvgi_article FROM produits ORDER BY reference"
    ).fetchall():
        produit = dict(r)
        avant = produit["designation"] or ""
        apres, motif = avant, "typographie"
        if rvgi_produits.designation_provisoire(avant, produit["reference"]):
            libelle = _libelle_rvgi(erp, produit)
            if not libelle:
                continue  # mieux vaut le code ou la note que rien
            apres, motif = libelle, "libellé RVGI"
        apres = normaliser(apres)
        if apres and apres != avant:
            out.append({"id": produit["id"], "reference": produit["reference"],
                        "avant": avant, "apres": apres, "motif": motif})
    return out


def appliquer(conn: sqlite3.Connection, erp: Optional[sqlite3.Connection]) -> Dict[str, Any]:
    """Écrit les changements proposés et les trace. Valide (`commit`)."""
    changements = proposer(conn, erp)
    maintenant = datetime.now().isoformat(timespec="seconds")
    for c in changements:
        conn.execute("UPDATE produits SET designation = ?, updated_at = ? WHERE id = ?",
                     (c["apres"], maintenant, c["id"]))
        conn.execute(
            "INSERT INTO produits_libelles_historique "
            "(produit_id, reference, avant, apres, motif, modifie_le) VALUES (?,?,?,?,?,?)",
            (c["id"], c["reference"], c["avant"], c["apres"], c["motif"], maintenant))
    conn.commit()
    par_motif: Dict[str, int] = {}
    for c in changements:
        par_motif[c["motif"]] = par_motif.get(c["motif"], 0) + 1
    return {"modifies": len(changements), "par_motif": par_motif}
