"""Rentabilité — le devis en face du réel, ligne à ligne, avec l'effet de chacune.

La fiche répétait la comparaison en trois endroits (paramètres modifiés, deux
cascades, table des paramètres) : il fallait les croiser pour savoir qu'une
laize plus large avait coûté 787 €. Ici chaque ligne porte ses deux valeurs ET
ce qu'elle a fait gagner ou perdre. Rien n'est recalculé : les effets sont les
marches des cascades de `rentabilite_calcul`, dont la somme tombe exactement
sur l'écart entre la marge du devis et la marge réelle.

Tout est ramené à la production entière : une commande facturée à 43 % se
compare à son devis comme si elle l'était en totalité.
"""
from __future__ import annotations

from typing import Optional

# Part de l'écart en dessous de laquelle une deuxième cause n'est pas citée.
SECONDE_CAUSE_MIN = 0.10
# Au-delà de ce rapport entre quantité produite et quantité du devis (dans un
# sens ou dans l'autre), ramener le devis à la production n'a plus de sens : le
# prix au mille d'un devis de 72 000 ex appliqué à 1,2 million donnait 2 416 €/h
# « prévus ». La comparaison reste affichée, mais annoncée comme indicative.
RAPPORT_QTE_MAX = 3.0


def quantite_eloignee(qte_devis: float, qte_prod: float) -> Optional[dict]:
    """`{devis, produit}` si le devis porte sur une tout autre quantité."""
    if not qte_devis or not qte_prod or qte_devis <= 0 or qte_prod <= 0:
        return None
    r = qte_prod / qte_devis
    if 1.0 / RAPPORT_QTE_MAX <= r <= RAPPORT_QTE_MAX:
        return None
    return {"devis": round(qte_devis), "produit": round(qte_prod)}


def _effets(cascade: list[dict]) -> dict:
    return {e["cause"]: e for e in cascade or [] if e.get("nature") != "total"}


def _totaux(cascade: list[dict]) -> Optional[tuple[float, float]]:
    t = [e["valeur"] for e in cascade or [] if e.get("nature") == "total"]
    return (t[0], t[-1]) if len(t) >= 2 else None


def bilan(cascade_marge: list[dict]) -> Optional[dict]:
    """L'écart de marge en euros et ses deux causes principales.

    La première va dans le sens de l'écart (elle l'explique) ; la seconde est
    la plus forte des autres, dans un sens ou dans l'autre."""
    t = _totaux(cascade_marge)
    if not t:
        return None
    ecart = round(t[1] - t[0], 2)
    causes = sorted(({"cause": c, "effet": e["valeur"]} for c, e in _effets(cascade_marge).items()),
                    key=lambda x: -abs(x["effet"]))
    principales = [c for c in causes if c["effet"] * ecart > 0][:1]
    if principales:
        reste = [c for c in causes if c is not principales[0]
                 and abs(c["effet"]) >= SECONDE_CAUSE_MIN * abs(principales[0]["effet"])]
        principales += reste[:1]
    return {"devis": t[0], "reel": t[1], "ecart": ecart, "causes": principales}


def construire(parametres: list[dict], cascade_marge: list[dict], cascade_horaire: list[dict],
               annexes: tuple[float, float], prix_vente: tuple[float, float], prorata: float = 1.0) -> dict:
    """`{bilan, groupes: [{cle, titre, unite, lignes, total}]}` pour la fiche.

    `annexes` et `prix_vente` : (devis, réel), le réel ramené à toute la production."""
    p = {l["parametre"]: l for l in parametres}
    em, eh = _effets(cascade_marge), _effets(cascade_horaire)

    def ligne(libelle, source, cause, effets, unite=None, decimales=0, devis=None, reel=None, note=""):
        s = p.get(source) or {}
        d = s.get("devis") if devis is None else round(devis, 2)
        r = s.get("reel") if reel is None else round(reel, 2)
        e = effets.get(cause) or {}
        return {"libelle": libelle, "devis": d, "reel": r, "unite": unite or s.get("unite") or "", "decimales": decimales,
                "ecart_pct": round((r - d) / abs(d) * 100.0, 1) if d and r is not None else None,
                "effet": e.get("valeur", 0.0) if effets else None, "effet_fourchette": e.get("fourchette"),
                "source": s.get("source") or "", "fourchette": s.get("fourchette") or "", "note": note}

    groupes = []
    t = _totaux(cascade_marge)
    if t:
        groupes.append({"cle": "argent", "titre": "Argent", "effet_sur": "la marge", "unite": "€", "lignes": [
            ligne("Prix de vente", "Prix de vente", "Prix facturé", em, "€", devis=prix_vente[0], reel=prix_vente[1],
                  note="" if prorata > 0.999 else f"Facturé à {prorata * 100:.0f} % : montant ramené à toute la production."),
            ligne("Prix matière", "Prix matière", "Prix matière", em, "€/m²", 4),
            ligne("Laize", "Laize", "Laize", em),
            ligne("Métrage et gâche", "Métrage", "Métrage et gâche", em, "m"),
            ligne("Emballage, transport, outil", "", "Emballage, transport", em, "€", devis=annexes[0], reel=annexes[1],
                  note="Ce qui n'est pas mesuré est repris du devis."),
        ], "total": {"libelle": "Marge brute", "devis": t[0], "reel": t[1], "effet": round(t[1] - t[0], 2)}})
    h = _totaux(cascade_horaire)
    if h and t:
        groupes.append({"cle": "temps", "titre": "Temps", "effet_sur": "la marge par heure", "unite": "€/h", "lignes": [
            ligne("Marge dégagée", "", "Baisse de marge", eh, "€", devis=t[0], reel=t[1]),
            ligne("Calage", "dont calage", "Calage", eh),
            ligne("Production", "dont production", "Vitesse", eh),
            ligne("Arrêts", "dont arrêts, nettoyage, autres", "Arrêts, nettoyage", eh,
                  note="Le devis n'en prévoit pas. Nettoyage et interventions techniques compris."),
        ], "total": {"libelle": "Marge par heure", "devis": h[0], "reel": h[1], "effet": round(h[1] - h[0], 1)}})
    return {"bilan": bilan(cascade_marge), "groupes": groupes}
