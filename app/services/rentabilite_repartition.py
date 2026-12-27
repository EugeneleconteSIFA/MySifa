"""Où va le prix de vente, où passe le temps machine : le réel seul.

Mode « Réel » de la Rentabilité (27/12/2026) : ces chiffres se lisent sans
devis, pour tout dossier mesurable. Rien n'est recalculé ici, on additionne ce
que la fiche a déjà établi : prix − postes = marge, et
calage + production + arrêts = heures machine."""

from typing import Optional

POSTES = (("cout_matiere", "Matière"), ("cout_emballage", "Emballage"), ("cout_transport", "Transport"),
          ("cout_encre", "Encre"), ("cout_cliche", "Clichés"), ("cout_outil", "Outil"))
TEMPS = (("production", "Production"), ("calage", "Calage"), ("arrets", "Arrêts et nettoyage"))


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def du_dossier(f: dict) -> Optional[dict]:
    """Postes (€) et temps (h) d'une fiche. None si rien n'est mesuré."""
    lignes = {l["cle"]: l for l in ((f.get("verification") or {}).get("lignes") or [])}
    if not lignes or not f.get("reel"):
        return None
    heures = _f((f["reel"].get("heures") or {}).get("probable"))
    mn = f.get("temps_mn") or {}
    calage, prod = _f(mn.get("calage")), _f(mn.get("production"))
    temps = {}
    if heures > 0 and calage + prod > 0:
        # Le reste de l'occupation machine : arrêts, nettoyage, temps non saisis.
        # Calage et production ne peuvent pas dépasser les heures retenues.
        k = min(1.0, heures * 60 / (calage + prod))
        temps = {"calage": round(calage * k / 60, 4), "production": round(prod * k / 60, 4)}
        temps["arrets"] = round(max(0.0, heures - temps["calage"] - temps["production"]), 4)
    return {
        "couts": {c: round(_f((lignes.get(c) or {}).get("reel")), 2) for c, _ in POSTES},
        "estimes": [c for c, _ in POSTES if (lignes.get(c) or {}).get("nature") == "estime"],
        "temps": temps,
    }


def somme(parts: list) -> Optional[dict]:
    """Plusieurs dossiers d'une commande. Un temps manquant ne se devine pas."""
    parts = [p for p in parts if p]
    if not parts:
        return None
    complets = all(p["temps"] for p in parts)
    return {
        "couts": {c: round(sum(p["couts"][c] for p in parts), 2) for c, _ in POSTES},
        "estimes": [c for c, _ in POSTES if any(c in p["estimes"] for p in parts)],
        "temps": {t: round(sum(p["temps"][t] for p in parts), 4) for t, _ in TEMPS} if complets else {},
    }


def lignes(part: Optional[dict], prix: float, marge: float) -> dict:
    """Les deux répartitions prêtes à dessiner, la marge en dernier."""
    if not part or prix <= 0:
        return {"prix": [], "temps": []}
    couts = [{"cle": c, "libelle": nom, "valeur": part["couts"][c], "pct": round(part["couts"][c] / prix * 100, 1),
              "estime": c in part["estimes"]} for c, nom in POSTES]
    couts.append({"cle": "marge", "libelle": "Marge brute", "valeur": round(marge, 2),
                  "pct": round(marge / prix * 100, 1), "estime": False})
    total = sum(part["temps"].values()) if part["temps"] else 0
    return {"prix": couts,
            "temps": [{"cle": t, "libelle": nom, "valeur": round(part["temps"][t], 2),
                       "pct": round(part["temps"][t] / total * 100, 1)} for t, nom in TEMPS] if total > 0 else []}


def du_devis(valeurs: dict, calage_mn) -> dict:
    """Les mêmes postes et temps, tels que le devis (ramené à la quantité
    produite) les prévoit. Un devis ne prévoit pas d'arrêts."""
    total = _f(valeurs.get("temps_total_mn")) / 60.0
    calage = min(_f(calage_mn) / 60.0, total)
    return {"couts": {c: round(_f(valeurs.get(c)), 2) for c, _ in POSTES}, "estimes": [],
            "temps": {"calage": round(calage, 4), "production": round(total - calage, 4), "arrets": 0.0} if total > 0 else {}}


def comparee(commandes: list) -> dict:
    """Prévu et réel sur les MÊMES commandes : celles qui ont les deux."""
    cs = [c for c in commandes if c.get("repartition") and c.get("devis_repartition")]
    chrono = [c for c in cs if c["repartition"]["temps"] and c["devis_repartition"]["temps"]]
    pv, mb = (sum(_f(c.get(k)) for c in cs) for k in ("prix_vente", "marge_brute"))
    pv_d = sum(_f(c.get("devis_prix_vente")) for c in cs)
    mb_d = sum(_f(c.get("devis_mb_pct")) * _f(c.get("devis_prix_vente")) / 100.0 for c in cs)

    def cote(cle, prix, marge):
        return {"prix": lignes(somme([c[cle] for c in cs]), prix, marge)["prix"],
                "temps": lignes(somme([c[cle] for c in chrono]), prix, marge)["temps"]}
    return {"commandes": len(cs), "reel": cote("repartition", pv, mb), "devis": cote("devis_repartition", pv_d, mb_d)}
