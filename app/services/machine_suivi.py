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
                 contrôles — régularité : le temps de production du poste est
                 découpé en tranches de l'intervalle du contrôle (45 min), et
                 chaque tranche attend un contrôle conforme fait PAR LE
                 CONDUCTEUR en poste (un contrôle fait par un autre est
                 montré, pas compté ; retour du 21/12) ;
                 traçabilité — scans des bobines : par catégorie (frontal,
                 glassine…), les mètres déroulés depuis le dernier vrai scan
                 (pas une reprise « même matière ») comparés au métrage
                 habituel d'une bobine sur cette machine, mesuré sur
                 l'automate entre deux scans ; au-delà, une bobine a été
                 changée sans être scannée ;
                 arrêts saisis (aucun arrêt « à qualifier » sur le poste).

Sans donnée machine sur le poste, rien n'est calculé : le TRS n'existe que
si ses trois facteurs sont connus (retour du 21/12 : « si pas d'info ça ne
peut pas être 100 % »).

Rien n'est écrit : lecture seule de la base machine et de la base MySifa.
Étude : `docs/donnees-machine-opcua.md`.
"""

from __future__ import annotations

import json
import logging
import re
import statistics
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

HABITUELLE_JOURS = 7
HABITUELLE_CENTILE = 0.9
_CACHE_S = 3600
_cache_habituelle: Dict[int, tuple] = {}
_cache_qualite: Dict[tuple, tuple] = {}
_CACHE_QUALITE_S = 60

TYPES_POSTE = ("production", "arret", "calage", "changement")

# Une bobine passe pour changée sans scan au-delà de 1,3 fois le métrage
# habituel d'une bobine de sa catégorie : marge pour les bobines entamées.
BOBINE_TOLERANCE = 1.3
BOBINE_HISTORIQUE_JOURS = 30
BOBINE_MESURES_MIN = 3      # écarts entre scans nécessaires pour un métrage habituel
_cache_bobines: Dict[str, tuple] = {}


def _mots(nom: str) -> frozenset:
    return frozenset(w for w in re.findall(r"[a-zà-ÿ]+", (nom or "").lower()) if len(w) > 1)


def meme_personne(a: str, b: str) -> bool:
    """« 913 - VERNISSE Bastien » (saisie) et « Bastien Vernisse » (compte)."""
    ma, mb = _mots(a), _mots(b)
    return bool(ma) and bool(mb) and (ma <= mb or mb <= ma)


def nom_court(nom: str) -> str:
    return re.sub(r"^\s*\d+\s*-\s*", "", nom or "").strip()


def fenetres(production: List[tuple], intervalle_ms: int, grace_ms: int) -> List[tuple]:
    """Tranches de `intervalle_ms` de production cumulée, en heures réelles
    [(debut_ms, fin_ms)]. La tranche entamée compte dès qu'elle dépasse la
    grâce : un contrôle est attendu au démarrage de la production."""
    out, cumul, debut = [], 0, None
    for d, f in production:
        t = d
        while t < f:
            if debut is None:
                debut = t
            reste = intervalle_ms - cumul
            if f - t >= reste:
                t += reste
                out.append((debut, t))
                debut, cumul = None, 0
            else:
                cumul += f - t
                t = f
    if debut is not None and cumul > grace_ms:
        out.append((debut, production[-1][1]))
    return out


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


def _controles(conn, machine: str, production: List[tuple], conducteur: str) -> Optional[dict]:
    """Régularité des contrôles du panneau Conformité sur le poste. None si
    aucun contrôle périodique n'est configuré pour la machine."""
    from app.routers.controle_produit import _est_panneau, _historique, _machines_cibles, _partie
    from app.services.alertes_questionnaire import items_de_params
    from app.services.machine_journal import _ms
    from app.services import machine_signaux as ms
    parties, autres = [], {}
    n_ctrl = 0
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
        trig = params.get("trigger") or {}
        intervalle = int(trig.get("interval_minutes") or 0)
        if intervalle <= 0:
            continue
        n_ctrl += 1
        grace_ms = int(trig.get("grace_minutes") or 5) * 60_000
        fen = fenetres(production, intervalle * 60_000, grace_ms)
        if not fen:
            continue
        items = items_de_params(params)
        depuis = ms._ms_local(fen[0][0] - grace_ms).strftime("%Y-%m-%dT%H:%M:%S")
        faits = []
        for x in _historique(conn, int(r["id"]), machine, items, depuis):
            if x["etat"] not in ("conforme", "non_conforme"):
                continue      # manqué (fermée auto), esquivé : pas un contrôle fait
            try:
                ts = _ms(datetime.strptime(str(x["le"])[:19], "%Y-%m-%dT%H:%M:%S"))
            except ValueError:
                continue
            if not conducteur or meme_personne(x["par"], conducteur):
                faits.append((ts, x["etat"] == "conforme"))
            elif fen[0][0] - grace_ms <= ts <= fen[-1][1] + grace_ms:
                autres[x["par"]] = autres.get(x["par"], 0) + 1
        faits.sort()
        pris, ok, nc = set(), 0, 0
        for d, f in fen:
            for k, (ts, conforme) in enumerate(faits):
                if k not in pris and d - grace_ms <= ts <= f + grace_ms:
                    pris.add(k)
                    ok, nc = ok + conforme, nc + (not conforme)
                    break
        libelle = {"visuel": "visuels", "technique": "techniques"}.get(_partie(params, items), r["id"])
        parties.append({"libelle": libelle, "attendus": len(fen), "ok": ok, "nc": nc, "intervalle": intervalle})
    if not n_ctrl:
        return None
    attendus = sum(p["attendus"] for p in parties)
    if not attendus:
        return _element("controles", "Contrôles", None, "Aucun contrôle attendu : pas encore de production.")
    ok = sum(p["ok"] for p in parties)
    nc = sum(p["nc"] for p in parties)
    intervalles = sorted({p["intervalle"] for p in parties})
    detail = ", ".join(f"{p['libelle']} {p['ok']}/{p['attendus']}" for p in parties)
    detail = (detail[:1].upper() + detail[1:] + " conformes à l'heure (un toutes les "
              + "/".join(str(i) for i in intervalles) + " min de production)")
    if nc:
        detail += f", {nc} non conforme{'s' if nc > 1 else ''}"
    if conducteur:
        detail += f" · par {nom_court(conducteur)}"
    for nom, n in sorted(autres.items(), key=lambda x: -x[1]):
        detail += f" · {n} fait{'s' if n > 1 else ''} par {nom_court(nom)}, non compté{'s' if n > 1 else ''}"
    return _element("controles", "Contrôles", ok / attendus, detail + ".")


def _valeur_a(b, variable_id: int, ts_ms: int) -> Optional[float]:
    from app.services import machine_signaux as ms
    r = b.execute("SELECT valeur FROM signaux WHERE variable_id = ? AND ts_ms <= ? "
                  "ORDER BY ts_ms DESC LIMIT 1", (variable_id, ts_ms)).fetchone()
    return ms._num(r["valeur"]) if r else None


def _scans_reels(conn, machine: str, depuis: str) -> List[dict]:
    """Bobines vraiment scannées (pas reprises d'un dossier à l'autre)."""
    from app.services.machine_journal import _ms
    out = []
    for r in conn.execute(
            "SELECT scanned_at, categorie_bobine, operateur FROM fab_matieres_utilisees "
            "WHERE trim(machine_nom) = trim(?) AND herite_de_id IS NULL AND scanned_at >= ? "
            "AND COALESCE(trim(categorie_bobine), '') <> '' ORDER BY scanned_at", (machine, depuis)):
        try:
            ts = _ms(datetime.strptime(str(r["scanned_at"])[:19], "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            continue
        out.append({"ts": ts, "categorie": r["categorie_bobine"].strip().lower(), "par": r["operateur"] or ""})
    return out


def metrage_bobines(conn, b, machine: str, variable_id: int, premier_ms: int, maintenant_ms: int) -> Dict[str, float]:
    """Métrage habituel d'une bobine par catégorie : médiane des mètres lus
    sur l'automate entre deux scans successifs de la même catégorie."""
    from app.services import machine_signaux as ms
    c = _cache_bobines.get(machine)
    if c and maintenant_ms - c[0] < 3600_000:
        return c[1]
    depuis = ms._ms_local(max(premier_ms, maintenant_ms - BOBINE_HISTORIQUE_JOURS * 86_400_000))
    par_cat: Dict[str, list] = {}
    precedent: Dict[str, int] = {}
    for sc in _scans_reels(conn, machine, depuis.strftime("%Y-%m-%dT%H:%M:%S")):
        cat = sc["categorie"]
        if cat in precedent and sc["ts"] - precedent[cat] < 48 * 3600_000:
            v0, v1 = _valeur_a(b, variable_id, precedent[cat]), _valeur_a(b, variable_id, sc["ts"])
            if v0 is not None and v1 is not None and v1 - v0 > 50:
                par_cat.setdefault(cat, []).append(v1 - v0)
        precedent[cat] = sc["ts"]
    out = {cat: statistics.median(v) for cat, v in par_cat.items() if len(v) >= BOBINE_MESURES_MIN}
    _cache_bobines[machine] = (maintenant_ms, out)
    return out


def _traca(conn, machine: str, no_dossier: str, debut_poste_ms: int, maintenant_ms: int) -> dict:
    """Bobines du dossier et scans du poste, catégorie par catégorie."""
    from app.services import machine_signaux as ms
    from app.services.compteur_machine import _variable_compteur
    lignes = conn.execute(
        "SELECT lower(trim(COALESCE(categorie_bobine, ''))) AS cat, COUNT(*) AS n FROM fab_matieres_utilisees "
        "WHERE trim(no_dossier) = trim(?) GROUP BY 1", (no_dossier,)).fetchall()
    au_dossier = {r["cat"]: r["n"] for r in lignes}
    if not au_dossier:
        return _element("traca", "Traçabilité matière", 0.0, "Aucune bobine tracée sur le dossier.")
    debut_hist = ms._ms_local(maintenant_ms - BOBINE_HISTORIQUE_JOURS * 86_400_000).strftime("%Y-%m-%dT%H:%M:%S")
    usuelles = [r["cat"] for r in conn.execute(
        "SELECT lower(trim(categorie_bobine)) AS cat FROM fab_matieres_utilisees "
        "WHERE trim(machine_nom) = trim(?) AND scanned_at >= ? AND COALESCE(trim(categorie_bobine), '') <> '' "
        "GROUP BY 1 HAVING COUNT(*) >= ?", (machine, debut_hist, BOBINE_MESURES_MIN)).fetchall()]
    if not usuelles:
        n = sum(au_dossier.values())
        return _element("traca", "Traçabilité matière", 1.0,
                        f"{n} bobine{'s' if n > 1 else ''} tracée{'s' if n > 1 else ''} sur le dossier.")
    _sid, vid = _variable_compteur(conn, machine)
    habituel, maintenant_m, premier = {}, None, None
    if vid:
        with ms.bruts_db() as b:
            premier = b.execute("SELECT MIN(ts_ms) FROM signaux WHERE variable_id = ?", (vid,)).fetchone()[0]
            if premier is not None:
                habituel = metrage_bobines(conn, b, machine, vid, premier, maintenant_ms)
                maintenant_m = _valeur_a(b, vid, maintenant_ms)
                scans = _scans_reels(conn, machine, ms._ms_local(premier).strftime("%Y-%m-%dT%H:%M:%S"))
                dernier = {}
                for sc in scans:
                    dernier[sc["categorie"]] = sc
                au_dernier = {cat: _valeur_a(b, vid, sc["ts"]) for cat, sc in dernier.items()}
    scores, details = [], []
    poste_scans = [sc for sc in _scans_reels(conn, machine, ms._ms_local(debut_poste_ms).strftime("%Y-%m-%dT%H:%M:%S"))]
    for cat in usuelles:
        nom = cat[:1].upper() + cat[1:]
        if not au_dossier.get(cat):
            scores.append(0.0)
            details.append(f"{nom} : aucune bobine tracée sur le dossier")
            continue
        faits = [sc for sc in poste_scans if sc["categorie"] == cat]
        med = habituel.get(cat)
        v_dernier = au_dernier.get(cat) if vid and premier is not None else None
        if med and maintenant_m is not None and v_dernier is not None:
            depuis_m = max(0.0, maintenant_m - v_dernier)
            manquants = int(depuis_m // (med * BOBINE_TOLERANCE))
            attendus = len(faits) + manquants
            scores.append(len(faits) / attendus if attendus else 1.0)
            d = f"{nom} : {len(faits)} scan{'s' if len(faits) > 1 else ''} sur le poste"
            par = sorted({nom_court(sc["par"]) for sc in faits if sc["par"]})
            if par:
                d += " (" + ", ".join(par) + ")"
            d += f", dernier il y a {_milliers(depuis_m)} m (une bobine fait d'habitude {_milliers(med)} m)"
            if manquants:
                d += f", {manquants} bobine{'s' if manquants > 1 else ''} probablement non scannée{'s' if manquants > 1 else ''}"
            details.append(d)
        else:
            scores.append(1.0)
            details.append(f"{nom} : tracée sur le dossier, métrage habituel d'une bobine pas encore connu")
    return _element("traca", "Traçabilité matière", sum(scores) / len(scores), " ; ".join(details) + ".")


def _milliers(x: float) -> str:
    return f"{int(round(x)):,}".replace(",", "\u202f")


def _qualite_dossier(conn, machine: str, no_dossier: Optional[str], production: List[tuple],
                     conducteur: str, debut_poste_ms: int, maintenant_ms: int) -> List[dict]:
    cle = (machine, no_dossier, debut_poste_ms, conducteur)
    c = _cache_qualite.get(cle)
    if c and maintenant_ms - c[0] < _CACHE_QUALITE_S * 1000:
        return c[1]
    out = []
    try:
        ctrl = _controles(conn, machine, production, conducteur)
        if ctrl:
            out.append(ctrl)
    except Exception:
        logger.exception("[suivi] contrôles illisibles")
    if no_dossier:
        try:
            out.append(_traca(conn, machine, no_dossier, debut_poste_ms, maintenant_ms))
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
        production_ms = [(x["debut_ms"], x["fin_ms"]) for x in poste if x["type"] == "production"]
        conducteur = en_cours.get("conducteur") or next(
            (x.get("conducteur") for x in reversed(poste) if x.get("conducteur")), "") or ""
        elements += _qualite_dossier(conn, machine, dossier, production_ms, conducteur,
                                     poste[0]["debut_ms"], maintenant_ms)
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
