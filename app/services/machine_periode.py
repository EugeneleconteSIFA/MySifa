"""
Données machine sur une période ou un dossier, pour les tableaux de bord MyProd.

Demande de Loïc (23/12/2026) : afficher ce que l'automate a mesuré à côté des
chiffres tirés des saisies. Affichage seulement : aucun calcul existant
(`timings`, `dossier_stats`, `rapport_dossier`) ne lit ce module.

Les chiffres sont ceux du journal automatique (`machine_journal.segments`),
lu jour par jour comme la vue En direct : même jour, même chiffre. Les mètres
comptent le calage, comme le métrage des saisies (compteur du 01 au 89).
Marche + arrêts (micro-arrêts compris) + calage (changement de dossier
compris) = temps de poste.
"""
from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from app.services import machine_journal as mj
from app.services import machine_signaux as ms
from app.services.machine_suivi import TYPES_POSTE, _valeur_a, meme_personne, poste_actuel

# Un jour passé ne bouge plus que si une saisie est corrigée ; le jour en
# cours avance.
CACHE_JOUR_S = 30
CACHE_PASSE_S = 300
CAUSES_MAX = 5
PAS_MS = 15 * 60 * 1000
_cache: Dict[tuple, tuple] = {}


def _sources(conn) -> List[Any]:
    """Une source par machine : la première active qui a une variable de vitesse."""
    vues, sortie = set(), []
    for s in conn.execute(
            "SELECT s.id, s.machine_id, s.libelle, m.nom AS machine FROM machine_sources s "
            "JOIN machines m ON m.id = s.machine_id WHERE s.actif = 1 ORDER BY s.machine_id, s.id"):
        if s["machine_id"] in vues or mj._variable(conn, s["id"], "vitesse") is None:
            continue
        vues.add(s["machine_id"])
        sortie.append(s)
    return sortie


def _premiere_donnee(conn, source_id: int) -> Optional[int]:
    with ms.bruts_db() as b:
        r = b.execute("SELECT MIN(ts_ms) FROM signaux WHERE variable_id = ?",
                      (mj._variable(conn, source_id, "vitesse"),)).fetchone()
    return r[0] if r else None


def _segments_jour(conn, source_id: int, jour: date, maintenant_ms: int, cache: bool) -> List[dict]:
    d0 = datetime(jour.year, jour.month, jour.day)
    debut, fin = mj._ms(d0), mj._ms(d0 + timedelta(days=1))
    cle = (source_id, jour.isoformat())
    duree = CACHE_JOUR_S if fin > maintenant_ms else CACHE_PASSE_S
    vu = _cache.get(cle)
    if cache and vu and time.time() - vu[0] < duree:
        return vu[1]
    segs = mj.segments(conn, source_id, debut, fin, maintenant_ms)
    if cache:
        _cache[cle] = (time.time(), segs)
    return segs


def _totaux(segs: List[dict]) -> Dict[str, Any]:
    t = mj.totaux(segs)
    poste = [s for s in segs if s["type"] in TYPES_POSTE]
    connus = [s["metres"] for s in poste if s["metres"] is not None]
    ouverture = sum(s["duree_s"] for s in poste)
    return {
        "metres": sum(connus) if connus else None,
        "marche_s": t["marche_s"], "arret_s": t["arret_s"], "arrets_nb": t["arrets_nb"],
        "micro_s": t["micro_s"], "a_qualifier": t["a_qualifier"],
        "calage_s": t["calage_s"] + t["changement_s"], "sans_donnees_s": t["sans_donnees_s"],
        "vitesse": t["vitesse_en_marche"], "ouverture_s": int(ouverture),
        "taux_marche": round(t["marche_s"] / ouverture, 3) if ouverture >= 60 else None,
    }


def _causes(segs: List[dict]) -> List[dict]:
    """Temps d'arrêt par cause, du plus long au plus court."""
    par: Dict[str, dict] = {}
    for s in segs:
        if s["type"] != "arret":
            continue
        c = s.get("cause") or {}
        x = par.setdefault(c.get("code") or "", {
            "code": c.get("code") or "", "libelle": c.get("libelle") or "Sans cause saisie",
            "duree_s": 0, "nb": 0})
        x["duree_s"] += s["duree_s"]
        x["nb"] += 1
    return sorted(par.values(), key=lambda x: -x["duree_s"])[:CAUSES_MAX]


def _jour(texte: Optional[str], defaut: date) -> date:
    return date.fromisoformat(str(texte)[:10]) if texte else defaut


def periode(conn, du: Optional[str], au: Optional[str], machines: Optional[List[str]] = None,
            operateurs: Optional[List[str]] = None, dossiers: Optional[List[str]] = None,
            maintenant_ms: Optional[int] = None) -> Dict[str, Any]:
    """{machines: [{machine, source, donnees_depuis, totaux, causes, par_jour,
    par_operateur}]}, mêmes filtres que le tableau de bord. Une machine sans
    donnée sur la période n'y figure pas. ValueError si une date est illisible."""
    cache = maintenant_ms is None
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    aujourd_hui = ms._ms_local(maintenant_ms).date()
    fin = min(_jour(au, aujourd_hui), aujourd_hui)
    voulues = {m.strip() for m in machines or []}
    voulus = {d.strip() for d in dossiers or []}
    sortie = []
    for s in _sources(conn):
        nom = s["machine"].strip()
        if voulues and nom not in voulues:
            continue
        premiere = _premiere_donnee(conn, s["id"])
        if premiere is None:
            continue
        p_jour = ms._ms_local(premiere).date()
        demande = _jour(du, p_jour)
        debut = max(demande, p_jour)
        segs, par_jour = [], {}
        for i in range((fin - debut).days + 1):
            j = debut + timedelta(days=i)
            du_jour = [x for x in _segments_jour(conn, s["id"], j, maintenant_ms, cache)
                       if (not voulus or (x["dossier"] or "").strip() in voulus)
                       and (not operateurs or any(meme_personne(o, x["conducteur"]) for o in operateurs))]
            if any(x["type"] in TYPES_POSTE for x in du_jour):
                par_jour[j.isoformat()] = _totaux(du_jour)
            segs += du_jour
        if not any(x["type"] in TYPES_POSTE for x in segs):
            continue
        par_op: Dict[str, list] = {}
        for x in segs:
            if x["conducteur"]:
                par_op.setdefault(x["conducteur"].strip(), []).append(x)
        sortie.append({
            "machine": nom, "source": (s["libelle"] or "").strip(),
            "donnees_depuis": ms._ms_local(premiere).strftime("%d/%m/%Y %H:%M") if demande <= p_jour else None,
            "totaux": _totaux(segs), "causes": _causes(segs), "par_jour": par_jour,
            "par_operateur": {k: _totaux(v) for k, v in par_op.items()},
        })
    return {"machines": sortie}


def _vitesse_par_quart(b, variable_id: int, debut_ms: int, fin_ms: int, trous: List[tuple]) -> List[dict]:
    """Vitesse moyenne de chaque quart d'heure, arrêts compris (à l'arrêt = 0).
    L'automate n'envoie qu'un changement : une valeur vaut jusqu'à la suivante.
    Un quart d'heure sans donnée a une vitesse None, jamais 0."""
    bornes = [(debut_ms, _valeur_a(b, variable_id, debut_ms))] + [
        (r["ts_ms"], ms._num(r["valeur"])) for r in b.execute(
            "SELECT ts_ms, valeur FROM signaux WHERE variable_id = ? AND ts_ms > ? AND ts_ms < ? ORDER BY ts_ms",
            (variable_id, debut_ms, fin_ms))]
    cumul: Dict[int, List[float]] = {}
    for i, (t, v) in enumerate(bornes):
        fin = bornes[i + 1][0] if i + 1 < len(bornes) else fin_ms
        while v is not None and t < fin:
            q = t // PAS_MS
            f = min(fin, (q + 1) * PAS_MS)
            muet = next(((a, z) for a, z in trous if a < f and z > t), None)
            if muet and muet[0] <= t:
                t = min(fin, muet[1])
                continue
            if muet:
                f = muet[0]
            c = cumul.setdefault(q, [0.0, 0.0])
            c[0] += v * (f - t)
            c[1] += f - t
            t = f
    sortie = []
    for q in range(debut_ms // PAS_MS, (fin_ms - 1) // PAS_MS + 1):
        c = cumul.get(q)
        sortie.append({"heure": ms._ms_local(q * PAS_MS).strftime("%H:%M"),
                       "vitesse": round(c[0] / c[1]) if c else None})
    return sortie


def journee(conn, machine: str, maintenant_ms: Optional[int] = None) -> Dict[str, Any]:
    """Détail des indicateurs d'accueil « Vitesse » et « Arrêts du poste » :
    {quarts: [{heure, vitesse}], fin, arrets: [{debut, duree_s, cause, a_qualifier, en_cours}]}.
    La vitesse couvre la journée ; les arrêts, le poste du dernier conducteur,
    comme la carte de MyProd, du plus long au plus court."""
    cache = maintenant_ms is None
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    vide = {"quarts": [], "fin": None, "arrets": []}
    s = next((x for x in _sources(conn) if x["machine"].strip() == (machine or "").strip()), None)
    if s is None:
        return vide
    segs = _segments_jour(conn, s["id"], ms._ms_local(maintenant_ms).date(), maintenant_ms, cache)
    travail = [x for x in segs if x["type"] in TYPES_POSTE]
    if not travail:
        return vide
    debut, fin = travail[0]["debut_ms"], travail[-1]["fin_ms"]
    trous = [(x["debut_ms"], x["fin_ms"]) for x in segs if x["type"] == "trou"]
    with ms.bruts_db() as b:
        quarts = _vitesse_par_quart(b, mj._variable(conn, s["id"], "vitesse"), debut, fin, trous)
    arrets = sorted((x for x in poste_actuel(segs) if x["type"] == "arret"), key=lambda x: -x["duree_s"])
    return {"quarts": quarts, "fin": ms._ms_local(fin).strftime("%H:%M"),
            "arrets": [{"debut": ms._ms_local(x["debut_ms"]).strftime("%H:%M"), "duree_s": x["duree_s"],
                        # Sans le numéro de code : « Casse bande », pas « 53 - Casse bande ».
                        "cause": re.sub(r"^\d+\s*-\s*", "", (x.get("cause") or {}).get("libelle") or ""),
                        "a_qualifier": bool(x.get("a_qualifier")),
                        "en_cours": bool(x.get("en_cours"))} for x in arrets]}


def dossier(conn, no_dossier: str, maintenant_ms: Optional[int] = None) -> Dict[str, Any]:
    """Ce que la machine a mesuré sur un dossier, tous ses passages compris :
    le bilan de la vue En direct (`machine_journal.bilan_dossier`)."""
    no = (no_dossier or "").strip()
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    sortie = []
    for s in _sources(conn):
        r = conn.execute(
            "SELECT MAX(date_operation) FROM production_data WHERE trim(machine) = trim(?) "
            "AND trim(no_dossier) = ? AND date_operation LIKE '____-__-__T%'", (s["machine"], no)).fetchone()
        premiere = _premiere_donnee(conn, s["id"])
        if not no or not r or not r[0] or premiere is None:
            continue
        ancre = mj._ms(datetime.fromisoformat(r[0][:19]))
        if ancre < premiere:
            continue
        b = mj.bilan_dossier(conn, s["id"], no, ancre, maintenant_ms)
        t = b and b["totaux"]
        if not t or not (t["production_s"] + t["arret_s"] + t["calage_s"]):
            continue
        ouverture = t["marche_s"] + t["arret_s"] + t["calage_s"] + t["changement_s"]
        sortie.append({
            "machine": s["machine"].strip(), "donnees_depuis": b["donnees_depuis"], "en_cours": b["en_cours"],
            "totaux": {
                "metres": b["compteurs"]["metres"], "marche_s": t["marche_s"], "arret_s": t["arret_s"],
                "arrets_nb": t["arrets_nb"], "micro_s": t["micro_s"], "a_qualifier": t["a_qualifier"],
                "calage_s": t["calage_s"] + t["changement_s"], "sans_donnees_s": t["sans_donnees_s"],
                "vitesse": t["vitesse_en_marche"], "ouverture_s": ouverture,
                "taux_marche": round(t["marche_s"] / ouverture, 3) if ouverture >= 60 else None,
            },
        })
    return {"machines": sortie}
