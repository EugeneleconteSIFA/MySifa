"""Suivi du poste en cours, pour la vue En direct : quelques indicateurs et
un indicateur de type TRS, sans le détail du journal.

Le poste, c'est la période de la journée qui suit le dernier « hors poste »
(personne en poste, aucun dossier) ; si la machine est hors poste en ce
moment, c'est le poste précédent de la journée.

TRS = disponibilité × performance × qualité, chaque facteur entre 0 et 1 :
  disponibilité  temps de production / temps du poste (production, arrêts,
                 calage, changement de dossier) ;
  performance    mètres / temps de production, rapportés à la vitesse cible
                 de la source (Paramètres) ou, à défaut, à la vitesse
                 habituelle lue sur l'automate (90e centile des vitesses en
                 marche des 7 derniers jours) ;
  qualité        moyenne, à poids égal, de ce qui est connu parmi :
                 contrôles du panneau Conformité (visuels, techniques) faits
                 sur le poste et conformes — un contrôle manqué, esquivé ou
                 en retard compte comme non conforme, aucun contrôle fait
                 compte 0 ; traçabilité matière (au moins une bobine tracée
                 sur le dossier) ; arrêts saisis (aucun arrêt « à qualifier »
                 sur le poste).

Sans donnée machine sur le poste, rien n'est calculé : le TRS n'existe que
si ses trois facteurs sont connus (retour du 21/12 : « si pas d'info ça ne
peut pas être 100 % »).

Rien n'est écrit : lecture seule de la base machine et de la base MySifa.
Étude : `docs/donnees-machine-opcua.md`.
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

HABITUELLE_JOURS = 7
HABITUELLE_CENTILE = 0.9
_CACHE_S = 3600
_cache_habituelle: Dict[int, tuple] = {}
_cache_qualite: Dict[tuple, tuple] = {}
_CACHE_QUALITE_S = 60

TYPES_POSTE = ("production", "arret", "calage", "changement")


def _poste(segs: List[dict]) -> List[dict]:
    """Segments du poste en cours (ou du dernier poste de la journée)."""
    groupes, courant = [], []
    for s in segs:
        if s["type"] == "hors_poste":
            if courant:
                groupes.append(courant)
            courant = []
        else:
            courant.append(s)
    if courant:
        groupes.append(courant)
    groupes = [g for g in groupes if any(s["type"] in TYPES_POSTE for s in g)]
    return groupes[-1] if groupes else []


def vitesse_habituelle(source_id: int, vitesse_id: int, seuil: float,
                       maintenant_ms: Optional[int] = None) -> Optional[float]:
    """90e centile des vitesses lues en marche sur 7 jours (cache 1 h)."""
    from app.services import machine_signaux as ms
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    c = _cache_habituelle.get(source_id)
    if c and maintenant_ms - c[0] < _CACHE_S * 1000:
        return c[1]
    depuis = maintenant_ms - HABITUELLE_JOURS * 86_400_000
    with ms.bruts_db() as b:
        n = b.execute("SELECT COUNT(*) FROM signaux WHERE variable_id = ? AND ts_ms >= ? "
                      "AND CAST(valeur AS REAL) > ?", (vitesse_id, depuis, seuil)).fetchone()[0]
        v = None
        if n:
            r = b.execute("SELECT CAST(valeur AS REAL) FROM signaux WHERE variable_id = ? AND ts_ms >= ? "
                          "AND CAST(valeur AS REAL) > ? ORDER BY CAST(valeur AS REAL) LIMIT 1 OFFSET ?",
                          (vitesse_id, depuis, seuil, min(n - 1, int(n * HABITUELLE_CENTILE)))).fetchone()
            v = float(r[0]) if r else None
    _cache_habituelle[source_id] = (maintenant_ms, v)
    return v


def _element(cle, libelle, score, detail):
    return {"cle": cle, "libelle": libelle, "score": None if score is None else round(max(0.0, min(1.0, score)), 3),
            "detail": detail}


def _controles(conn, machine: str, depuis: str, maintenant) -> Optional[dict]:
    """Contrôles du panneau Conformité de la machine (visuels, techniques)
    depuis le début du poste. None si aucun n'est configuré pour la machine."""
    import json
    from app.routers.controle_produit import _est_panneau, _historique, _machines_cibles, _periodic_due_dt
    from app.services.alertes_questionnaire import items_de_params
    ok = ko = retard = n_ctrl = 0
    for r in conn.execute("SELECT id, params FROM maintenance_alerts WHERE active = 1").fetchall():
        try:
            params = json.loads(r["params"] or "{}")
        except (TypeError, ValueError):
            continue
        if not isinstance(params, dict) or not _est_panneau(params):
            continue
        cibles = _machines_cibles(params.get("target") or {})
        if "*" not in cibles and machine not in cibles:
            continue
        n_ctrl += 1
        for x in _historique(conn, int(r["id"]), machine, items_de_params(params), depuis):
            if x["etat"] == "conforme":
                ok += 1
            else:
                ko += 1
        ech = _periodic_due_dt(conn, int(r["id"]), params, machine)
        if ech is not None and maintenant >= ech:
            retard += 1
    if not n_ctrl:
        return None
    total = ok + ko + retard
    if not total:
        return _element("controles", "Contrôles", None, "Aucun contrôle dû sur le poste.")
    if not ok and not ko:
        return _element("controles", "Contrôles", 0.0, "Aucun contrôle fait sur le poste, "
                        f"{retard} en retard.")
    detail = f"{ok} conforme{'s' if ok > 1 else ''}"
    if ko:
        detail += f", {ko} non conforme{'s' if ko > 1 else ''} ou manqué{'s' if ko > 1 else ''}"
    if retard:
        detail += f", {retard} en retard"
    return _element("controles", "Contrôles", ok / total, detail + ".")


def _traca(conn, no_dossier: str) -> dict:
    n = conn.execute("SELECT COUNT(*) FROM fab_matieres_utilisees WHERE trim(no_dossier) = trim(?)",
                     (no_dossier,)).fetchone()[0]
    if not n:
        return _element("traca", "Traçabilité matière", 0.0, "Aucune bobine tracée sur le dossier.")
    return _element("traca", "Traçabilité matière", 1.0, f"{n} bobine{'s' if n > 1 else ''} tracée{'s' if n > 1 else ''}.")


def _qualite_dossier(conn, machine: str, no_dossier: Optional[str], depuis: str, maintenant,
                     maintenant_ms: int) -> List[dict]:
    cle = (machine, no_dossier, depuis)
    c = _cache_qualite.get(cle)
    if c and maintenant_ms - c[0] < _CACHE_QUALITE_S * 1000:
        return c[1]
    out = []
    try:
        ctrl = _controles(conn, machine, depuis, maintenant)
        if ctrl:
            out.append(ctrl)
    except Exception:
        logger.exception("[suivi] contrôles illisibles")
    if no_dossier:
        try:
            out.append(_traca(conn, no_dossier))
        except Exception:
            logger.exception("[suivi] traçabilité illisible")
    _cache_qualite[cle] = (maintenant_ms, out)
    return out


def _prevu(conn, machine: str, no_dossier: str) -> Optional[dict]:
    r = conn.execute(
        "SELECT pe.duree_heures, pe.planned_end FROM planning_entries pe JOIN machines m ON m.id = pe.machine_id "
        "WHERE trim(m.nom) = trim(?) AND trim(pe.reference) = trim(?) ORDER BY pe.id DESC LIMIT 1",
        (machine, no_dossier)).fetchone()
    if not r or not r["duree_heures"]:
        return None
    return {"duree_s": int(float(r["duree_heures"]) * 3600), "fin_prevue": r["planned_end"]}


def suivi(conn, source_id: int, maintenant_ms: Optional[int] = None) -> Dict[str, Any]:
    from app.services import machine_journal as mj
    from app.services import machine_signaux as ms
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    src = conn.execute(
        "SELECT s.id, s.arret_vitesse_max, s.vitesse_cible, m.nom AS machine FROM machine_sources s "
        "JOIN machines m ON m.id = s.machine_id WHERE s.id = ?", (source_id,)).fetchone()
    if not src:
        raise LookupError(f"Source {source_id} inconnue.")
    machine = src["machine"]
    j0 = ms._ms_local(maintenant_ms).replace(hour=0, minute=0, second=0, microsecond=0)
    debut_jour = mj._ms(j0)
    segs = mj.segments(conn, source_id, debut_jour, mj._ms(j0 + timedelta(days=1)), maintenant_ms)
    poste = _poste(segs)
    t = mj.totaux(poste)

    # ── Disponibilité ──
    ouverture = sum(s["duree_s"] for s in poste if s["type"] in TYPES_POSTE)
    dispo = (t["production_s"] / ouverture) if ouverture >= 60 else None

    # ── Performance ──
    vitesse_id = mj._variable(conn, source_id, "vitesse")
    cible, origine_cible = None, None
    if src["vitesse_cible"]:
        cible, origine_cible = float(src["vitesse_cible"]), "parametres"
    elif vitesse_id:
        cible, origine_cible = vitesse_habituelle(source_id, vitesse_id, float(src["arret_vitesse_max"] or 1),
                                                  maintenant_ms), "habituelle"
    vitesse_prod = (t["metres"] / (t["production_s"] / 60)) if t["metres"] is not None and t["production_s"] >= 60 else None
    perf = min(1.0, vitesse_prod / cible) if vitesse_prod is not None and cible else None

    # ── Qualité ──
    en_cours = mj.dossier_en_cours(conn, source_id, maintenant_ms)
    dossier = en_cours.get("no_dossier") if en_cours.get("actif") or en_cours.get("no_dossier") else None
    elements = []
    production = poste and t["production_s"] > 0
    if production:
        debut_poste = ms._ms_local(poste[0]["debut_ms"])
        elements += _qualite_dossier(conn, machine, dossier, debut_poste.strftime("%Y-%m-%dT%H:%M:%S"),
                                     ms._ms_local(maintenant_ms), maintenant_ms)
        nb, aq = t["arrets_nb"], t["a_qualifier"]
        elements.append(_element("arrets", "Arrêts saisis", 1.0 if not nb else (nb - aq) / nb,
                                 "Aucun arrêt à saisir." if not aq
                                 else f"{aq} arrêt{'s' if aq > 1 else ''} à saisir sur {nb}."))
    scores = [e["score"] for e in elements if e["score"] is not None]
    qualite = sum(scores) / len(scores) if scores else None

    # Un facteur inconnu = TRS inconnu, jamais un TRS calculé sur les autres.
    trs = None if None in (dispo, perf, qualite) else dispo * perf * qualite

    # ── État : type et début du segment en cours ──
    etat = None
    if segs:
        der = segs[-1]
        etat = {"type": der["type"], "depuis": ms._ms_local(der["debut_ms"]).strftime("%H:%M"),
                "duree_s": der["duree_s"], "en_cours": der.get("en_cours", False)}

    bilan = en_cours.get("bilan") or {}
    sortie_dossier = None
    if dossier:
        sortie_dossier = {
            "no_dossier": dossier, "conducteur": en_cours.get("conducteur") or "",
            "conducteur_depuis": en_cours.get("conducteur_depuis"),
            "duree_s": bilan.get("duree_s"), "prevu": _prevu(conn, machine, dossier),
            "metres": ((bilan.get("compteurs") or {}).get("metres")),
        }

    a_saisir = [{"debut": ms._ms_local(s["debut_ms"]).strftime("%H:%M"), "duree_s": s["duree_s"]}
                for s in segs if s.get("a_qualifier") and not s.get("en_cours")]

    frise = [{"type": s["type"], "debut_ms": s["debut_ms"], "fin_ms": s["fin_ms"], "duree_s": s["duree_s"],
              "dossier": s.get("dossier") or "", "a_qualifier": bool(s.get("a_qualifier")),
              "cause": (s.get("cause") or {}).get("libelle") or ""} for s in segs]

    def r3(x):
        return None if x is None else round(x, 3)

    return {
        "source_id": source_id, "machine": machine,
        "debut_jour_ms": debut_jour, "maintenant_ms": maintenant_ms,
        "etat": etat, "dossier": sortie_dossier,
        "poste": {
            "debut": ms._ms_local(poste[0]["debut_ms"]).strftime("%H:%M") if poste else None,
            "fin": None if not poste or poste[-1].get("en_cours") else ms._ms_local(poste[-1]["fin_ms"]).strftime("%H:%M"),
            "connu": bool(ouverture),
            "ouverture_s": int(ouverture), "production_s": t["production_s"], "arret_s": t["arret_s"],
            "arrets_nb": t["arrets_nb"], "calage_s": t["calage_s"] + t["changement_s"],
            "metres": t["metres"] if ouverture else None, "vitesse_effective": t["vitesse_effective"],
            "vitesse_production": None if vitesse_prod is None else round(vitesse_prod),
        },
        "trs": {
            "valeur": r3(trs), "disponibilite": r3(dispo), "performance": r3(perf), "qualite": r3(qualite),
            "vitesse_cible": None if cible is None else round(cible), "origine_cible": origine_cible,
            "qualite_elements": elements,
        },
        "a_saisir": a_saisir,
        "frise": frise,
    }
