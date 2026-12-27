"""
SIFA — Ce qu'un dossier a rapporté, sans devis fiable pour le dire.

POURQUOI CE MODULE EXISTE. Sans devis validé et lisible, la fiche ne calculait
RIEN : 75 dossiers terminés avaient leurs temps, leur matière et presque tous
leur facture, et restaient absents du tableau de bord (28/12/2026). Or le réel
vient des données de l'usine ; le devis n'y complétait que ce que personne ne
mesure (encre, clichés, outil, parfois emballage et transport), environ 4 % du
prix de vente.

Deux jugements séparés, donc : le RÉEL, qui ne dépend plus du devis, et la
COMPARAISON, qui n'existe que si le devis est validé, lisible et au bon prix.

Les postes non mesurés sont estimés d'après les devis dont les montants sont
lus : leur poids habituel dans le prix de vente. Rien n'est codé en dur, et
rien ne s'écrit en base.
"""
from __future__ import annotations

from typing import Optional

from app.services.rentabilite_calcul import Fourchette

POSTES = ("outil", "encre", "cliche", "emballage", "transport")
# En dessous, une habitude ne se mesure pas : le poste compte pour zéro, et la
# fiche le dit.
DEVIS_MIN = 20

FIABLE, AUCUN, PROPOSE, ILLISIBLE, PRIX = "ok", "aucun", "propose", "illisible", "prix"

RAISONS = {
    AUCUN: "Aucun devis rattaché",
    PROPOSE: "Un devis est proposé, il reste à le valider",
    ILLISIBLE: "Les montants du devis ne sont pas lus",
    PRIX: "Le prix vendu n'est pas celui du devis",
}


def etat_du_devis(lien, devis, lisible: bool) -> str:
    """Le devis peut-il servir de référence ? Le prix se contrôle plus loin."""
    if devis is None:
        return AUCUN
    cles = lien.keys()
    if (("origine" in cles and lien["origine"]) or "manuel") == "auto" \
            and not ("valide_at" in cles and lien["valide_at"]):
        return PROPOSE
    return FIABLE if lisible else ILLISIBLE


def poids_habituels(conn) -> dict:
    """`{poste: (bas, probable, haut)}` en part du prix de vente ; vide s'il y a trop peu de devis.

    Probable : Σ poste ÷ Σ prix de vente, qui tombe juste en moyenne. Bornes :
    quarts des devis, élargies pour contenir le probable."""
    try:
        rows = conn.execute(
            "SELECT prix_vente, " + ", ".join(f"cout_{p}" for p in POSTES)
            + " FROM devis_chiffrage WHERE prix_vente > 0").fetchall()
    except Exception:
        return {}
    if len(rows) < DEVIS_MIN:
        return {}
    total = sum(float(r["prix_vente"]) for r in rows)
    out = {}
    for p in POSTES:
        parts = sorted(max(0.0, float(r[f"cout_{p}"] or 0)) / float(r["prix_vente"]) for r in rows)
        moyen = sum(max(0.0, float(r[f"cout_{p}"] or 0)) for r in rows) / total
        q = lambda x: parts[int((len(parts) - 1) * x)]   # noqa: E731
        out[p] = (min(q(0.25), moyen), moyen, max(q(0.75), moyen))
    return out


def postes_estimes(poids: dict, prix_vente: float, mesures: dict) -> dict:
    """`{poste: Fourchette}` : la mesure quand elle existe, sinon le poids habituel."""
    out = {}
    for p in POSTES:
        if mesures.get(p) is not None:
            out[p] = Fourchette.exacte(mesures[p])
        else:
            b, m, h = poids.get(p) or (0.0, 0.0, 0.0)
            out[p] = Fourchette(b * prix_vente, m * prix_vente, h * prix_vente)
    return out


def quantite_douteuse(qte: float, qte_of: float, facteur: float) -> bool:
    """Sans devis, le compteur ne contrôle plus les étiquettes saisies : l'OF le fait."""
    return qte > 0 and qte_of > 0 and not (1.0 / facteur <= qte / qte_of <= facteur)


def pire(etats) -> Optional[str]:
    """L'état qui empêche une commande de se comparer, None si tous ses devis conviennent."""
    for e in (AUCUN, PROPOSE, ILLISIBLE, PRIX):
        if e in etats:
            return e
    return None
