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
# Contrôle conforme fait par un autre que le conducteur : compte, mais pour
# moitié (retour du 21/12 : « pondéré, pas soustrait »).
CONTROLE_AUTRE_POIDS = 0.5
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
    """Régularité des contrôles du panneau Conformité sur les périodes du
    conducteur. None si aucun contrôle périodique n'est configuré."""
    from app.routers.controle_produit import _est_panneau, _historique, _machines_cibles, _partie
    from app.services.alertes_questionnaire import items_de_params
    from app.services.machine_journal import _ms
    from app.services import machine_signaux as ms
    attendus = points = 0.0
    nc = par_autre = 0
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
        depuis = ms._ms_local(fen[0][0] - grace_ms).strftime("%Y-%m-%dT%H:%M:%S")
        faits = []
        for x in _historique(conn, int(r["id"]), machine, items_de_params(params), depuis):
            if x["etat"] not in ("conforme", "non_conforme"):
                continue      # manqué (fermée auto), esquivé : pas un contrôle fait
            try:
                ts = _ms(datetime.strptime(str(x["le"])[:19], "%Y-%m-%dT%H:%M:%S"))
            except ValueError:
                continue
            lui = not conducteur or meme_personne(x["par"], conducteur)
            faits.append((ts, x["etat"] == "conforme", lui))
        # Dans chaque tranche, le meilleur contrôle : conforme et fait par le
        # conducteur vaut 1, conforme fait par un autre vaut CONTROLE_AUTRE_POIDS.
        faits.sort()
        pris = set()
        for d, f in fen:
            dans = [(k, x) for k, x in enumerate(faits) if k not in pris and d - grace_ms <= x[0] <= f + grace_ms]
            if not dans:
                continue
            k, (ts, conforme, lui) = max(dans, key=lambda kx: (kx[1][1], kx[1][2]))
            pris.add(k)
            if not conforme:
                nc += 1
            elif lui:
                points += 1
            else:
                points += CONTROLE_AUTRE_POIDS
                par_autre += 1
        attendus += len(fen)
    if not n_ctrl:
        return None
    if not attendus:
        return _element("controles", "Contrôles", None, "pas encore de production")
    detail = f"{_fmt(points)} sur {int(attendus)} à l'heure"
    if par_autre:
        detail += f", dont {par_autre} par un autre (moitié)"
    if nc:
        detail += f", {nc} non conforme{'s' if nc > 1 else ''}"
    return _element("controles", "Contrôles", points / attendus, detail)


def _fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:.1f}".replace(".", ",")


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


def _traca(conn, machine: str, no_dossier: str, periodes: List[tuple], fin_ms: int) -> dict:
    """Scans des bobines, catégorie par catégorie, à `fin_ms`."""
    from app.services import machine_signaux as ms
    from app.services.compteur_machine import _variable_compteur
    lignes = conn.execute(
        "SELECT lower(trim(COALESCE(categorie_bobine, ''))) AS cat, COUNT(*) AS n FROM fab_matieres_utilisees "
        "WHERE trim(no_dossier) = trim(?) GROUP BY 1", (no_dossier,)).fetchall()
    au_dossier = {r["cat"]: r["n"] for r in lignes}
    if not au_dossier:
        return _element("traca", "Scans bobines", 0.0, "aucune bobine sur le dossier")
    debut_hist = ms._ms_local(fin_ms - BOBINE_HISTORIQUE_JOURS * 86_400_000).strftime("%Y-%m-%dT%H:%M:%S")
    usuelles = [r["cat"] for r in conn.execute(
        "SELECT lower(trim(categorie_bobine)) AS cat FROM fab_matieres_utilisees "
        "WHERE trim(machine_nom) = trim(?) AND scanned_at >= ? AND COALESCE(trim(categorie_bobine), '') <> '' "
        "GROUP BY 1 HAVING COUNT(*) >= ?", (machine, debut_hist, BOBINE_MESURES_MIN)).fetchall()]
    if not usuelles:
        return _element("traca", "Scans bobines", 1.0, "bobines tracées sur le dossier")
    _sid, vid = _variable_compteur(conn, machine)
    habituel, au_dernier, fin_m = {}, {}, None
    if vid:
        with ms.bruts_db() as b:
            premier = b.execute("SELECT MIN(ts_ms) FROM signaux WHERE variable_id = ?", (vid,)).fetchone()[0]
            if premier is not None:
                habituel = metrage_bobines(conn, b, machine, vid, premier, fin_ms)
                fin_m = _valeur_a(b, vid, fin_ms)
                dernier = {}
                for sc in _scans_reels(conn, machine, ms._ms_local(premier).strftime("%Y-%m-%dT%H:%M:%S")):
                    if sc["ts"] <= fin_ms:
                        dernier[sc["categorie"]] = sc
                au_dernier = {cat: _valeur_a(b, vid, sc["ts"]) for cat, sc in dernier.items()}
    debut = min(d for d, _f in periodes) if periodes else fin_ms
    scans = [sc for sc in _scans_reels(conn, machine, ms._ms_local(debut - 600_000).strftime("%Y-%m-%dT%H:%M:%S"))
             if any(d - 600_000 <= sc["ts"] <= f for d, f in periodes)]
    scores, details = [], []
    for cat in usuelles:
        if not au_dossier.get(cat):
            scores.append(0.0)
            details.append(f"{cat} absente du dossier")
            continue
        faits = sum(1 for sc in scans if sc["categorie"] == cat)
        med, v = habituel.get(cat), au_dernier.get(cat)
        if med and fin_m is not None and v is not None:
            manquants = int(max(0.0, fin_m - v) // (med * BOBINE_TOLERANCE))
            attendus = faits + manquants
            scores.append(faits / attendus if attendus else 1.0)
            details.append(f"{cat} : {manquants} non scannée{'s' if manquants > 1 else ''}" if manquants
                           else f"{cat} à jour")
        else:
            scores.append(1.0)
            details.append(f"{cat} non mesurée")
    return _element("traca", "Scans bobines", sum(scores) / len(scores), ", ".join(details))


def _milliers(x: float) -> str:
    return f"{int(round(x)):,}".replace(",", "\u202f")


def _qualite_dossier(conn, machine: str, no_dossier: Optional[str], production: List[tuple],
                     conducteur: str, periodes: List[tuple], fin_ms: int, maintenant_ms: int) -> List[dict]:
    cle = (machine, no_dossier, conducteur, tuple(periodes[:1]), fin_ms if fin_ms < maintenant_ms - 60_000 else 0)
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
            out.append(_traca(conn, machine, no_dossier, periodes, fin_ms))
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


def _metres_prevus(conn, machine: str, no_dossier: str) -> Optional[float]:
    """Métrage prévu d'un dossier : celui de son OF. Un dossier planifié en
    plusieurs lignes additionne leurs OF ; une ligne sans métrage = inconnu."""
    ofs = conn.execute(
        "SELECT DISTINCT o.id, o.metrage FROM planning_entries pe JOIN machines m ON m.id = pe.machine_id "
        "LEFT JOIN of_imports o ON o.id = pe.of_import_id "
        "WHERE trim(m.nom) = trim(?) AND trim(pe.reference) = trim(?)", (machine, no_dossier)).fetchall()
    metres = [float(r["metrage"] or 0) for r in ofs]
    return sum(metres) if metres and all(m > 0 for m in metres) else None


def avancement(metres: Optional[float], prevus: Optional[float], tot: Dict[str, Any],
               complet: bool) -> Optional[Dict[str, Any]]:
    """Avancement du dossier : {metres_prevus, part, reste_s}. None sans
    métrage prévu, ou si l'automate n'a pas vu tout le dossier (`complet`).
    Reste estimé à la vitesse arrêts compris du dossier, une fois
    AVANCEMENT_PRODUCTION_MIN_S de production passées ; None au-delà du prévu."""
    if not prevus or metres is None or not complet:
        return None
    reste = prevus - metres
    v = tot.get("vitesse_effective")
    reste_s = None
    if reste > 0 and v and (tot.get("production_s") or 0) >= AVANCEMENT_PRODUCTION_MIN_S:
        reste_s = int(reste / v * 60)
    return {"metres_prevus": round(prevus), "part": round(metres / prevus, 3), "reste_s": reste_s}


def par_conducteur(segs: List[dict]) -> List[list]:
    """[[nom, segments]] : segments de travail de la journée regroupés par
    conducteur, dans l'ordre de première apparition. Un segment sans
    conducteur connu va au conducteur qui précède."""
    groupes, dernier = [], ""
    for sg in segs:
        if sg["type"] not in TYPES_POSTE:
            continue
        nom = (sg.get("conducteur") or "").strip() or dernier
        g = next((g for g in groupes if (g[0] and nom and meme_personne(g[0], nom)) or (not g[0] and not nom)), None)
        if g is None:
            g = [nom, []]
            groupes.append(g)
        g[1].append(sg)
        dernier = nom or dernier
    return groupes


def poste_actuel(segs: List[dict]) -> List[dict]:
    """Segments du conducteur qui a travaillé en dernier : le « poste » que
    montrent la vue En direct, MyProd et les indicateurs d'accueil."""
    groupes = [g[1] for g in par_conducteur(segs)]
    return max(reversed(groupes), key=lambda g: g[-1]["fin_ms"], default=[])


def _periodes(segs: List[dict]) -> List[tuple]:
    out = []
    for sg in segs:
        if out and sg["debut_ms"] - out[-1][1] <= 1000:
            out[-1] = (out[-1][0], sg["fin_ms"])
        else:
            out.append((sg["debut_ms"], sg["fin_ms"]))
    return out


def _indicateurs(conn, machine: str, segs: List[dict], conducteur: str, dossier: Optional[str],
                 cible: Optional[float], maintenant_ms: int) -> Dict[str, Any]:
    """Temps de marche, performance, qualité et TRS d'un conducteur."""
    from app.services import machine_journal as mj
    t = mj.totaux(segs)
    ouverture = sum(x["duree_s"] for x in segs if x["type"] in TYPES_POSTE)
    dispo = (t["production_s"] / ouverture) if ouverture >= 60 else None
    vitesse_prod = (t["metres"] / (t["production_s"] / 60)) if t["metres"] is not None and t["production_s"] >= 60 else None
    perf = min(1.0, vitesse_prod / cible) if vitesse_prod is not None and cible else None
    elements = []
    if segs and t["production_s"] > 0:
        production_ms = [(x["debut_ms"], x["fin_ms"]) for x in segs if x["type"] == "production"]
        periodes = _periodes(segs)
        elements += _qualite_dossier(conn, machine, dossier, production_ms, conducteur, periodes,
                                     min(maintenant_ms, periodes[-1][1]), maintenant_ms)
        nb, aq = t["arrets_nb"], t["a_qualifier"]
        elements.append(_element("arrets", "Arrêts saisis", 1.0 if not nb else (nb - aq) / nb,
                                 "tous saisis" if not aq else f"{aq} à saisir sur {nb}"))
    scores = [e["score"] for e in elements if e["score"] is not None]
    qualite = sum(scores) / len(scores) if scores else None
    # Un facteur inconnu = TRS inconnu, jamais un TRS calculé sur les autres.
    trs = None if None in (dispo, perf, qualite) else dispo * perf * qualite
    return {"t": t, "ouverture": ouverture, "dispo": dispo, "perf": perf, "qualite": qualite, "trs": trs,
            "vitesse_prod": vitesse_prod, "elements": elements}


def _r3(x):
    return None if x is None else round(x, 3)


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

    vitesse_id = mj._variable(conn, source_id, "vitesse")
    cible, origine_cible = None, None
    if src["vitesse_cible"]:
        cible, origine_cible = float(src["vitesse_cible"]), "parametres"
    elif vitesse_id:
        cible, origine_cible = vitesse_habituelle(source_id, vitesse_id, float(src["arret_vitesse_max"] or 1),
                                                  maintenant_ms), "habituelle"

    en_cours = mj.dossier_en_cours(conn, source_id, maintenant_ms)
    dossier = en_cours.get("no_dossier") if en_cours.get("actif") or en_cours.get("no_dossier") else None

    # TRS personnel : chaque conducteur sur ses périodes de la journée. La
    # carte montre celui qui a travaillé en dernier ; les autres en liste.
    groupes = par_conducteur(segs)
    conducteurs = []
    actuel = None
    fin_max = max((g[1][-1]["fin_ms"] for g in groupes), default=None)
    for nom, gsegs in groupes:
        der = gsegs[-1]["fin_ms"] == fin_max
        dos = dossier if der else next((x.get("dossier") for x in reversed(gsegs) if x.get("dossier")), None)
        ind = _indicateurs(conn, machine, gsegs, nom, dos, cible, maintenant_ms)
        ind.update(nom=nom, segs=gsegs)
        if der:
            actuel = ind
        if ind["ouverture"] >= 60:
            conducteurs.append({
                "nom": nom_court(nom) or "Sans conducteur", "actuel": der,
                "debut": ms._ms_local(gsegs[0]["debut_ms"]).strftime("%H:%M"),
                "fin": None if gsegs[-1].get("en_cours") else ms._ms_local(gsegs[-1]["fin_ms"]).strftime("%H:%M"),
                "trs": _r3(ind["trs"]), "disponibilite": _r3(ind["dispo"]),
                "performance": _r3(ind["perf"]), "qualite": _r3(ind["qualite"]),
            })
    if actuel is None:
        actuel = _indicateurs(conn, machine, [], "", dossier, cible, maintenant_ms)
        actuel.update(nom="", segs=[])
    poste, t, ouverture = actuel["segs"], actuel["t"], actuel["ouverture"]
    vitesse_prod = actuel["vitesse_prod"]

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
        sortie_dossier["avancement"] = avancement(
            sortie_dossier["metres"], _metres_prevus(conn, machine, dossier), bilan.get("totaux") or {},
            not bilan.get("donnees_depuis"))

    a_saisir = [{"debut": ms._ms_local(x["debut_ms"]).strftime("%H:%M"), "duree_s": x["duree_s"]}
                for x in segs if x.get("a_qualifier") and not x.get("en_cours")]

    frise = [{"type": x["type"], "debut_ms": x["debut_ms"], "fin_ms": x["fin_ms"], "duree_s": x["duree_s"],
              "dossier": x.get("dossier") or "", "a_qualifier": bool(x.get("a_qualifier")),
              "cause": (x.get("cause") or {}).get("libelle") or ""} for x in segs]

    return {
        "source_id": source_id, "machine": machine,
        "debut_jour_ms": debut_jour, "maintenant_ms": maintenant_ms,
        "etat": etat, "dossier": sortie_dossier,
        "poste": {
            "conducteur": nom_court(actuel["nom"]),
            "debut": ms._ms_local(poste[0]["debut_ms"]).strftime("%H:%M") if poste else None,
            "fin": None if not poste or poste[-1].get("en_cours") else ms._ms_local(poste[-1]["fin_ms"]).strftime("%H:%M"),
            "connu": bool(ouverture),
            "ouverture_s": int(ouverture), "production_s": t["production_s"], "arret_s": t["arret_s"],
            "arrets_nb": t["arrets_nb"], "calage_s": t["calage_s"] + t["changement_s"],
            "metres": t["metres"] if ouverture else None, "vitesse_effective": t["vitesse_effective"],
            "vitesse_production": None if vitesse_prod is None else round(vitesse_prod),
            "micro_s": t["micro_s"],
            "sans_cause": sum(1 for x in poste if x.get("a_qualifier") and not x.get("en_cours")),
        },
        # Même moyenne que « Vitesse en marche » des tableaux de bord sur la journée.
        "vitesse_jour": mj.totaux(segs)["vitesse_en_marche"],
        "trs": {
            "valeur": _r3(actuel["trs"]), "disponibilite": _r3(actuel["dispo"]),
            "performance": _r3(actuel["perf"]), "qualite": _r3(actuel["qualite"]),
            "vitesse_cible": None if cible is None else round(cible), "origine_cible": origine_cible,
            "qualite_elements": actuel["elements"],
        },
        "conducteurs": conducteurs,
        "a_saisir": a_saisir,
        "frise": frise,
    }


# ─── Résumé pour MyProd › Vue d'ensemble ─────────────────────────────
# La carte machine de MyProd se relit toutes les 15 s, par chaque visiteur :
# le résumé est gardé RESUME_CACHE_S par source.
RESUME_CACHE_S = 15
AVANCEMENT_PRODUCTION_MIN_S = 600
_cache_resume: Dict[int, tuple] = {}


def resume(conn, machine_nom: str, maintenant_ms: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """État temps réel d'une machine pour MyProd : marche/arrêt d'après
    l'automate, vitesse, métrage du dossier et du poste, TRS du conducteur,
    arrêts sans cause. None sans source automate active."""
    from app.services import machine_signaux as ms
    r = conn.execute(
        "SELECT s.id, s.machine_id, s.libelle FROM machine_sources s JOIN machines m ON m.id = s.machine_id "
        "WHERE trim(m.nom) = trim(?) AND s.actif = 1 ORDER BY s.id LIMIT 1", (machine_nom or "",)).fetchone()
    if not r:
        return None
    sid = r["id"]
    cache = _cache_resume.get(sid)
    if maintenant_ms is None and cache and time.time() - cache[0] < RESUME_CACHE_S:
        return cache[1]
    direct = next((x for x in ms.etat_direct(conn, r["machine_id"]) if x["source_id"] == sid), None)
    statut = direct["statut"] if direct else "jamais"
    out = {"statut": statut, "source": (r["libelle"] or "").strip() or "Machine", "vitesse": None, "etat": None, "metres_dossier": None, "metres_poste": None,
           "trs": None, "conducteur": "", "a_saisir": 0, "collecteur_depuis": None,
           "avancement": None, "arrets_nb": None, "arrets_s": None, "alarme": None,
           "vitesse_jour": None, "arrets_sans_cause": None, "micro_s": None}
    if direct and direct.get("vitesse") and statut in ("production", "arret"):
        v = direct["vitesse"]
        out["vitesse"] = {"valeur": v["valeur"], "unite": v["unite"]}
    if statut in ("collecteur_muet", "automate_injoignable") and direct and direct.get("collecteur"):
        out["collecteur_depuis"] = direct["collecteur"].get("dernier_envoi")
    if statut in ("production", "arret", "connecte"):
        out["alarme"] = next((a["libelle"] for a in direct["alarmes"] if a["role"] == "alarme"), None)
    if statut not in ("jamais", "collecteur_muet"):
        try:
            su = suivi(conn, sid, maintenant_ms)
            out["etat"] = su["etat"]
            out["metres_dossier"] = (su.get("dossier") or {}).get("metres")
            out["avancement"] = (su.get("dossier") or {}).get("avancement")
            out["metres_poste"] = su["poste"]["metres"]
            if su["poste"]["connu"]:
                out["arrets_nb"] = su["poste"]["arrets_nb"]
                out["arrets_s"] = su["poste"]["arret_s"]
                out["arrets_sans_cause"] = su["poste"]["sans_cause"]
                out["micro_s"] = su["poste"]["micro_s"]
            out["vitesse_jour"] = su["vitesse_jour"]
            out["trs"] = su["trs"]["valeur"]
            out["conducteur"] = su["poste"]["conducteur"]
            out["a_saisir"] = len(su["a_saisir"])
        except Exception:
            logger.exception("[machine_suivi] résumé MyProd")
    out.update(etat_badge(out))
    if maintenant_ms is None:
        _cache_resume[sid] = (time.time(), out)
    return out


# ─── Carte d'état : une source au choix, l'automate ou la saisie ──────

# Mêmes mots que le bloc temps réel de MyProd (_MST_DIRECT_ETAT et _mstDirect,
# mysifa_prod_core.js).
ETATS_CARTE = {"production": "En marche", "arret": "À l'arrêt", "calage": "En calage",
               "changement": "Changement de dossier", "hors_poste": "Hors poste"}
PANNES_CARTE = {"jamais": "Aucune donnée reçue de l'automate",
                "collecteur_muet": "Données machine interrompues",
                "automate_injoignable": "Automate injoignable"}


def type_etat(direct: Dict[str, Any]) -> Optional[str]:
    """Calage, changement et hors poste viennent du journal ; marche ou arrêt,
    de l'automate à cet instant. None si rien ne permet de le dire."""
    journal = direct.get("etat") or {}
    if journal.get("type") in ("calage", "changement", "hors_poste"):
        return journal["type"]
    return direct.get("statut") if direct.get("statut") in ("production", "arret") else None


def etat_badge(direct: Dict[str, Any]) -> Dict[str, str]:
    """État de la machine en badge (indicateur « Vitesse ») : libellé et ton."""
    from config import ton_statut_machine
    panne = PANNES_CARTE.get(direct.get("statut"))
    type_ = None if panne else type_etat(direct)
    return {"etat_libelle": panne or ETATS_CARTE.get(type_, ""),
            "etat_ton": ton_statut_machine(type_) if type_ else "neutre"}


def carte_etat(direct: Optional[Dict[str, Any]], saisie_label: str, saisie_ton: str,
               saisie_duree_min: Optional[int]) -> Dict[str, Any]:
    """Ce que montre l'indicateur d'accueil d'une machine (décision du
    23/12/2026) : {etat, ton, duree_min, note, source, saisie}.

    `saisie` = {etat, ton, duree_min} déclarés : l'utilisateur choisit l'un ou
    l'autre (filtre `bloc_source`). `source` = nom de l'automate, vide si la
    machine n'en a pas : pas de choix à proposer. Automate muet : l'état
    affiché est celui des saisies et `note` le dit. La durée n'est jamais
    dans `etat` : la valeur « Depuis » la porte déjà."""
    from config import ton_statut_machine
    saisie = {"etat": saisie_label, "ton": saisie_ton, "duree_min": saisie_duree_min}
    if not direct:
        return {**saisie, "note": "", "source": "", "saisie": saisie}
    commun = {"source": direct.get("source") or "Machine", "saisie": saisie}
    statut = direct.get("statut")
    repli = {**saisie, **commun,
             "note": PANNES_CARTE.get(statut, "État machine inconnu") + " : état des saisies"}
    if statut in PANNES_CARTE:
        return repli
    journal = direct.get("etat") or {}
    type_ = type_etat(direct)
    if type_ is None:
        return repli
    minutes = None
    if journal.get("type") == type_ and journal.get("duree_s") is not None:
        minutes = int(journal["duree_s"] // 60)
    etat = ETATS_CARTE[type_]
    v = direct.get("vitesse") or {}
    if type_ == "production" and v.get("valeur") is not None:
        etat += f" · {round(v['valeur'])} {v.get('unite') or 'm/min'}"
    return {"etat": etat, "ton": ton_statut_machine(type_), "duree_min": minutes, "note": "", **commun}
