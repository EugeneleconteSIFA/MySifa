"""Le bilan d'une période : ce qui marche, ce qui ne marche pas, et pourquoi.

Bloc « Bilan » du tableau de bord Rentabilité (29/12/2026). Pour chaque
commande jugée, l'écart en euros au seuil (mode Réel) ou au devis (mode
Comparaison), et LA cause principale de cet écart. Deux critères, qui n'ont pas
les mêmes causes : la marge brute dépend des coûts, la marge par heure aussi du
temps machine.

En Réel, l'« habitude » est la médiane des commandes au-dessus du seuil, sur
tout l'historique : une semaine de cinq commandes n'en donne pas une fiable.
Rien n'est recalculé ici : prix, coûts et temps sont ceux des fiches."""

from collections import Counter
from math import log
from statistics import median
from typing import Optional

from app.services.rentabilite_repartition import POSTES, TEMPS
from app.services.rentabilite_sans_devis import FIABLE

CRITERES = ("mb_pct", "cout_horaire")
REPERE_MIN = 5              # commandes réussies en deçà desquelles rien n'est « habituel »
ECART_MIN_PTS = 2.0         # un poste à moins de 2 points de l'habitude ne ressort pas
ECART_MIN_RATIO = 0.05
CAUSE_PART_MIN = 0.2        # face au devis : une cause pèse au moins un cinquième de l'écart
RESSORT_MIN = 2             # une seule commande ne fait pas une tendance
CLIENT_MIN, CLIENT_PART = 2, 2 / 3
LIBELLES = {**dict(POSTES), **dict(TEMPS), "arrets": "Arrêts", "prix": "Prix", "marge": "Marge",
            "cadence": "Ventes par heure de production", "perte": "Vendu sous ses coûts"}


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def jugee(c: dict) -> bool:
    """Complète, ou à qui il ne manque que la facture : celles des graphiques."""
    return ((c.get("etat") == "complet" or bool(c.get("prix_attendu")))
            and c.get("marge_brute") is not None and _f(c.get("prix_vente")) > 0)


def _comparable(c: dict) -> bool:
    return (c.get("devis_etat") == FIABLE and not c.get("devis_eloigne") and c.get("devis_mb_pct") is not None
            and _f(c.get("devis_prix_vente")) > 0)


def _mesures(c: dict) -> dict:
    """Ce qui se compare à l'habitude : parts du prix, parts du temps, rythme."""
    rep, pv, h = c.get("repartition") or {}, _f(c.get("prix_vente")), _f(c.get("heures"))
    out = {k: _f(v) / pv * 100 for k, v in (rep.get("couts") or {}).items()} if pv > 0 else {}
    if pv > 0:
        out["marge"] = _f(c.get("marge_brute")) / pv * 100
    temps = rep.get("temps") or {}
    if temps and h > 0:
        out.update({k: _f(v) / h * 100 for k, v in temps.items()})
        if _f(temps.get("production")) > 0:
            out["cadence"] = pv / _f(temps["production"])
    return out


def reperes(commandes: list[dict], seuils: dict) -> dict:
    """{critère: {"nb", "valeurs"}} : la médiane des commandes au-dessus du seuil."""
    out = {}
    for crit in CRITERES:
        ms = [_mesures(c) for c in commandes if (jugee(c) or c.get("resultat_sur")) and c.get(crit)
              and _f(c[crit].get("probable")) >= seuils[crit]]
        valeurs = {}
        for cle in {k for m in ms for k in m}:
            vs = [m[cle] for m in ms if cle in m]
            if len(vs) >= REPERE_MIN:
                valeurs[cle] = median(vs)
        out[crit] = {"nb": len(ms), "valeurs": valeurs if len(ms) >= REPERE_MIN else {}}
    return out


def _estimes(c: dict) -> set:
    """Postes estimés à leur part habituelle : ils ne peuvent rien expliquer. La
    matière, même estimée, part de la surface du dossier : elle est gardée, et dite."""
    return set((c.get("repartition") or {}).get("estimes") or []) - {"cout_matiere"}


def _matiere_estimee(c: dict, cle: str) -> dict:
    estimee = cle == "cout_matiere" and cle in ((c.get("repartition") or {}).get("estimes") or [])
    return {"libelle": "Matière estimée"} if estimee else {}


def _cause(cle: str, valeur: float, repere: Optional[float], unite: str) -> dict:
    return {"cle": cle, "libelle": LIBELLES[cle], "valeur": round(valeur, 1),
            "repere": None if repere is None else round(repere, 1), "unite": unite}


def _cause_reelle(c: dict, crit: str, bien: bool, ref: dict) -> Optional[dict]:
    """Ce qui éloigne le plus la commande de l'habitude, dans le sens de son résultat."""
    m = _mesures(c)
    if not ref:
        return None
    if crit == "mb_pct":
        estimes = _estimes(c)
        ecarts = {k: (m[k] - ref[k]) * (-1 if bien else 1) for k, _ in POSTES
                  if k in m and k in ref and k not in estimes}
        cle = max(ecarts, key=ecarts.get) if ecarts else None
        if not cle or ecarts[cle] < ECART_MIN_PTS:
            return None
        return {**_cause(cle, m[cle], ref[cle], "% du prix"), **_matiere_estimee(c, cle)}

    # €/h = taux de marge × vendu par heure de production × part du temps à
    # produire : l'écart de chaque facteur se compare sur la même échelle.
    if _f(c.get("marge_brute")) <= 0:
        return {"cle": "perte", "libelle": LIBELLES["perte"], "valeur": None, "repere": None, "unite": ""}
    facteurs = {k: log(m[k] / ref[k]) * (1 if bien else -1) for k in ("marge", "cadence", "production")
                if _f(m.get(k)) > 0 and _f(ref.get(k)) > 0}
    if "production" not in facteurs:
        return None
    cle = max(facteurs, key=facteurs.get)
    if facteurs[cle] < ECART_MIN_RATIO:
        return None
    if cle == "production" and not bien:
        cle = max(("calage", "arrets"), key=lambda k: m.get(k, 0) - ref.get(k, 0))
    return _cause(cle, m[cle], ref.get(cle), {"marge": "% du prix", "cadence": "€"}.get(cle, "% du temps"))


def _cause_devis(c: dict, crit: str, ecart: float) -> Optional[dict]:
    """Le plus gros morceau de l'écart au devis, en euros. Les morceaux s'additionnent."""
    bien = ecart >= 0
    rep, dev = c.get("repartition") or {}, c.get("devis_repartition") or {}
    pv, dpv = _f(c.get("prix_vente")), _f(c.get("devis_prix_vente"))
    dmb = _f(c.get("devis_mb_pct")) * dpv / 100
    parts, dits = {}, {}
    if crit == "mb_pct":
        parts["prix"] = dits["prix"] = pv - dpv
        if rep.get("couts") and dev.get("couts"):
            for k, _ in POSTES:
                if k not in _estimes(c):
                    dits[k] = _f(rep["couts"].get(k)) - _f(dev["couts"].get(k))
                    parts[k] = -dits[k]
    else:
        parts["marge"] = dits["marge"] = _f(c.get("marge_brute")) - dmb
        if rep.get("temps") and dev.get("temps"):
            for k, _ in TEMPS:
                dits[k] = _f(rep["temps"].get(k)) - _f(dev["temps"].get(k))
                parts[k] = -dits[k] * _f(c.get("devis_cout_horaire"))
    cle = max(parts, key=lambda k: parts[k] * (1 if bien else -1))
    if abs(parts[cle]) < CAUSE_PART_MIN * abs(ecart) or parts[cle] * (1 if bien else -1) <= 0:
        return None
    unite = "h" if cle in dict(TEMPS) else "€"
    return {"cle": cle, "libelle": LIBELLES[cle], "ecart": round(dits[cle], 2), "unite": unite, **_matiere_estimee(c, cle)}


def _ecart(c: dict, crit: str, mode: str, seuils: dict) -> Optional[float]:
    mb, h = _f(c["marge_brute"]), _f(c.get("heures"))
    if mode == "reel":
        attendu = seuils["mb_pct"] / 100 * _f(c["prix_vente"]) if crit == "mb_pct" else seuils["cout_horaire"] * h
    else:
        if not _comparable(c) or (crit == "cout_horaire" and c.get("devis_cout_horaire") is None):
            return None
        attendu = _f(c["devis_mb_pct"]) * _f(c["devis_prix_vente"]) / 100 if crit == "mb_pct" else _f(c["devis_cout_horaire"]) * h
    return None if crit == "cout_horaire" and h <= 0 else mb - attendu


def prix_a_viser(c: dict, crit: str, seuils: dict) -> Optional[dict]:
    """Le prix qui amenait la commande juste au seuil, à coûts et temps identiques."""
    pv, qte = _f(c["prix_vente"]), _f(c.get("qte"))
    couts = pv - _f(c["marge_brute"])
    vise = couts / (1 - seuils["mb_pct"] / 100) if crit == "mb_pct" else couts + seuils["cout_horaire"] * _f(c.get("heures"))
    if vise <= pv:
        return None
    return {"hausse_pct": round((vise / pv - 1) * 100, 1), "prix": round(vise, 2),
            "mille": round(vise / qte * 1000, 2) if qte > 0 else None,
            "mille_actuel": round(pv / qte * 1000, 2) if qte > 0 else None}


def _colonne(lignes: list[dict], bien: bool, crit: str, ref: dict, tous: Counter) -> dict:
    siens = [l for l in lignes if (l["ecart"] >= 0) == bien]
    siens.sort(key=lambda l: -abs(l["ecart"]))
    causes = Counter(l["cause"]["cle"] for l in siens if l["cause"])
    ressort = None
    if causes and causes.most_common(1)[0][1] >= RESSORT_MIN:
        cle, nb = causes.most_common(1)[0]
        pareils = [l["cause"] for l in siens if l["cause"] and l["cause"]["cle"] == cle]
        ressort = {"cle": cle, "libelle": LIBELLES[cle], "nb": nb, "sur": len(siens), "unite": pareils[0]["unite"],
                   "valeur": round(median(p["valeur"] for p in pareils), 1) if pareils[0].get("valeur") is not None else None,
                   "repere": pareils[0].get("repere"),
                   "total": round(sum(p["ecart"] for p in pareils), 2) if "ecart" in pareils[0] else None}
    noms = Counter(l["client"] for l in siens if l["client"])
    clients = [{"client": n, "nb": k, "sur": tous[n]} for n, k in noms.items()
               if k >= CLIENT_MIN and k / tous[n] >= CLIENT_PART]
    clients.sort(key=lambda x: (-x["nb"], -x["nb"] / x["sur"], x["client"]))
    return {"nb": len(siens), "total": round(sum(l["ecart"] for l in siens), 2), "ressort": ressort,
            "clients": clients[:3], "lignes": siens}


def construire(commandes: list[dict], toutes: list[dict], seuils: dict) -> dict:
    """`commandes` : celles de la période ; `toutes` : l'historique, pour l'habitude."""
    refs = reperes(toutes, seuils)
    out = {"reperes": {k: v["nb"] for k, v in refs.items()}}
    for mode in ("reel", "comparaison"):
        out[mode] = {}
        for crit in CRITERES:
            ref, lignes = refs[crit]["valeurs"], []
            for c in commandes:
                e = _ecart(c, crit, mode, seuils) if jugee(c) else None
                if e is None:
                    continue
                bien = e >= 0
                lignes.append({
                    "planning_entry_id": c["planning_entry_id"], "client": c.get("client") or "", "reference": c.get("reference"),
                    "date": c.get("date"), "estime": bool(c.get("prix_attendu")), "ecart": round(e, 2),
                    "cause": _cause_reelle(c, crit, bien, ref) if mode == "reel" else _cause_devis(c, crit, e),
                    "viser": prix_a_viser(c, crit, seuils) if mode == "reel" and not bien else None})
            tous = Counter(l["client"] for l in lignes if l["client"])
            out[mode][crit] = {"nb": len(lignes), "estimes": sum(l["estime"] for l in lignes),
                               "total": round(sum(l["ecart"] for l in lignes), 2),
                               "moins": _colonne(lignes, False, crit, ref, tous), "plus": _colonne(lignes, True, crit, ref, tous)}
    return out
