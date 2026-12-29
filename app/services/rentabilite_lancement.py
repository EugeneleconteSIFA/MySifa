"""Rentabilité — les dossiers produits sur un même lancement, donc un seul calage.

Un devis chiffre UN calage pour toute sa quantité. Quand elle est produite en
plusieurs dossiers (L1, L2…), le premier cale et les suivants enchaînent.
Laisser les 2 h 30 du devis entières sur chacun faisait tomber « Marché 792 -
L2 » à 254 €/h prévus quand le classeur en annonce 388 (29/12/2026).

Deux dossiers sont du même lancement quand ils ont le même format, pas deux
devis différents, et :
- le même numéro de commande 99xxxxx, à moins d'un mois d'écart (9931302/3 et
  /4 ont été produits à neuf mois : deux calages) ;
- ou le même numéro de MARCHÉ, la même cadence, à quelques jours d'écart. Les
  noms diffèrent souvent (« Marché 792+AR 9933126 », « Marché 792 - L2 »), le
  numéro non. Deux cadences d'un marché ont chacune leur calage.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from app.services.devis_prix_commande import marches

# Au-delà, la machine a fait autre chose entre les deux : elle a été recalée.
MARCHE_JOURS = 7
COMMANDE_JOURS = 30
# En dessous de cet écart entre calage réel et part équitable, rien à signaler.
ECART_SIGNALE_MN = 10.0
# Part du calage au-delà de laquelle un dossier l'a fait pour tous les autres.
SEUL_PORTEUR = 0.9
_CADENCE = re.compile(r"(\d+)\s*(?:[eè]re|er|[eè]me|nde?|e)?\s*(?:cadence|prod\w*|appel)|(?:cadence|prod\w*|appel)\s*(\d+)",
                      re.IGNORECASE)


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _jour(v) -> Optional[datetime]:
    try:
        return datetime.strptime(str(v or "")[:10], "%Y-%m-%d")
    except ValueError:
        return None


def cadence(reference) -> Optional[str]:
    m = _CADENCE.search(str(reference or ""))
    return (m.group(1) or m.group(2)) if m else None


def separes(a: dict, b: dict, jours: int = COMMANDE_JOURS) -> bool:
    """Produits à plus de `jours` d'écart. Une date inconnue ne sépare pas."""
    ja, jb = _jour(a.get("date")), _jour(b.get("date"))
    return bool(ja and jb and abs((ja - jb).days) > jours)


def meme_marche(a: dict, b: dict) -> bool:
    """`a`, `b` : {reference, date, format, devis_id}. Le format et la date
    doivent être connus : dans le doute, deux dossiers restent séparés."""
    if not a.get("format") or a["format"] != b.get("format"):
        return False
    if a.get("devis_id") and b.get("devis_id") and a["devis_id"] != b["devis_id"]:
        return False
    if not set(marches(a.get("reference"))) & set(marches(b.get("reference"))):
        return False
    if cadence(a["reference"]) != cadence(b["reference"]):
        return False
    ja, jb = _jour(a.get("date")), _jour(b.get("date"))
    return bool(ja and jb and abs((ja - jb).days) <= MARCHE_JOURS)


def reunir(groupes: list[tuple[str, list[dict]]]) -> list[tuple[str, list[dict]]]:
    """Fusionne les commandes qui portent le même marché sous des noms différents.

    La clé gardée est le numéro de commande quand il y en a un : c'est lui
    qu'on cherche dans RVGI."""
    out: list[tuple[str, list[dict]]] = []
    for cle, membres in groupes:
        lies = [i for i, g in enumerate(out) if any(meme_marche(a, b) for a in membres for b in g[1])]
        if not lies:
            out.append((cle, membres))
            continue
        cles = [out[i][0] for i in lies] + [cle]
        tous = [m for i in lies for m in out[i][1]] + membres
        out = [g for i, g in enumerate(out) if i not in lies]
        out.append((next((c for c in cles if c[:2] == "99"), cles[0]), tous))
    return out


def lecture(resume: dict, reparti: bool = True) -> dict:
    """La ligne d'un dossier, calage réparti ou tel que mesuré. Répartie, elle
    garde sa mesure sous `mesure` : une commande s'additionne toujours sur les
    temps mesurés, ses totaux ne dépendent pas du réglage."""
    autre = resume.get("reparti")
    if not reparti or not autre:
        return resume
    return {**resume, **autre, "mesure": {k: resume.get(k) for k in autre}}


def mesuree(ligne: dict) -> dict:
    return {**ligne, **(ligne.get("mesure") or {})}


def partager(moi: dict, freres: list[dict], calage_devis_mn: float = 0.0) -> Optional[dict]:
    """La part de calage d'un dossier, au prorata des quantités produites.

    `moi`, `freres` : {id, reference, qte, calage_mn}. None s'il est seul.
    `signale` : son calage réel s'écarte nettement de sa part — il a profité du
    calage d'un autre (« profite ») ou calé pour les autres (« porte »)."""
    freres = [f for f in freres if _f(f.get("qte")) > 0]
    if not freres or _f(moi.get("qte")) <= 0:
        return None
    total = _f(moi["qte"]) + sum(_f(f["qte"]) for f in freres)
    part = _f(moi["qte"]) / total
    calage = _f(moi.get("calage_mn")) + sum(_f(f.get("calage_mn")) for f in freres)
    juste = calage * part
    ecart = _f(moi.get("calage_mn")) - juste
    plus_gros = max(freres, key=lambda f: _f(f.get("calage_mn")))
    signale = None if abs(ecart) < ECART_SIGNALE_MN else ("porte" if ecart > 0 else "profite")
    return {"part": round(part, 4), "qte": round(total), "nb": len(freres) + 1,
            "calage_mn": round(calage, 1), "part_calage_mn": round(juste, 1),
            "devis_calage_mn": round(_f(calage_devis_mn), 1),
            "part_devis_calage_mn": round(_f(calage_devis_mn) * part, 1),
            "signale": signale,
            "porteur": plus_gros["reference"] if signale == "profite" else None,
            # Le calage tient-il (presque) en un seul dossier, ou est-il réparti ?
            "seul_porteur": max(_f(moi.get("calage_mn")), _f(plus_gros.get("calage_mn"))) >= SEUL_PORTEUR * calage,
            "dossiers": [{"id": f["id"], "reference": f["reference"], "qte": round(_f(f["qte"])),
                          "calage_mn": round(_f(f.get("calage_mn")), 1)} for f in freres]}
