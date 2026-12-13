"""Métrage des plaques de découpe — MyProd › Outils.

Ce qu'on mesure
---------------
Les mètres passés sur la machine pendant qu'une plaque était montée, calage
compris : la matière de calage passe sous la plaque et l'use comme le reste
(décision du 07/12/2026). Une fiche à deux plaques (outil 1 et outil 2) les
fait tourner ensemble : chacune reçoit le métrage complet.

Comment : le compteur machine, suivi en continu
-----------------------------------------------
Chaque saisie qui relève le compteur d'une machine est un point : début de
dossier (01), fin (89) ou annulation (90), changement d'outil, relevé de fin
de calage. Entre deux points consécutifs, les mètres sont l'écart des deux
relevés, et ils vont à la plaque en place à ce moment-là.

Pourquoi pas dossier par dossier (début → fin, comme la liste des saisies) :
au 07/12/2026, 80 cycles ont un compteur de fin recopié sur celui du début
(9932723 - L1 : 50 400 étiquettes pour 0 m). Leurs mètres réapparaissent au
relevé suivant — entre deux dossiers, ou au redémarrage du même dossier — et
le suivi continu les compte, là où le calcul par dossier les perd (environ
300 000 m par Cohésio depuis avril). Le métrage d'un dossier dans la liste
des saisies et la somme de ses lignes ici peuvent donc différer de ces
mètres retrouvés.

Quelle plaque est en place :
1. celle que le conducteur a confirmée au démarrage (`outils_demarrage`,
   depuis le 23/10/2026) ;
2. sinon celle que prévoit la fiche technique du dossier : estimation,
   marquée « d'après la fiche » (au moment de la décision, la fiche avait
   raison 146 fois sur 167) ; un redémarrage du même dossier garde la plaque
   déjà en place ;
3. un changement de plaque saisi la remplace à son relevé de compteur. Un
   changement qui ne dit pas quelle plaque est montée (saisies d'avant le
   22/09/2026) fait passer la suite en « plaque inconnue » : on ne devine pas.

Relevés faux : un relevé hors de l'encadrement de ses deux voisins, alors
que ceux-ci se suivent (un chiffre en trop ou en moins), est ignoré ; ses
mètres restent comptés entre les voisins. Un écart qui recule encore, ou
qui donne une vitesse impossible (`PROD_VITESSE_MAX_M_MIN`), est écarté et
listé, jamais corrigé.

Rien n'est stocké : tout se recalcule depuis les saisies, le suivi continue
donc tout seul. Le résultat est gardé en mémoire tant que saisies,
confirmations, fiches et planning n'ont pas bougé.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from config import PROD_VITESSE_MAX_M_MIN
from app.services import outils as ref

CODE_DEBUT = "01"


class _AucunConfirme(list):
    """Aucun outil de la nature en place, et le conducteur l'a dit au
    démarrage (« Pas de cliché », 13/12/2026). Une liste vide comme une
    autre pour le calcul, mais ses mètres ne sont pas « sans outil connu » :
    on sait qu'il n'y en avait pas. Toute réaffectation de la liste (un
    changement d'outil, un autre démarrage) perd la marque d'elle-même."""
CODES_FIN = ("89", "90")  # fin de production, annulation

_CACHE: Dict[str, Tuple[tuple, float, Dict[str, Any]]] = {}
_VERROU = threading.Lock()
_CACHE_TTL_S = 600


# ── Utilitaires ──────────────────────────────────────────────────────────

def _dt(v: Any) -> Optional[datetime]:
    s = str(v or "").strip().replace(" ", "T")[:19]
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _compteur(r: sqlite3.Row, *champs: str) -> Optional[float]:
    """Premier compteur renseigné : `metrage_total_*` d'abord, l'ancien
    emplacement `metrage_prevu` / `metrage_reel` en repli."""
    for c in champs:
        v = r[c]
        if v is None or v == "":
            continue
        try:
            return float(v)
        except (TypeError, ValueError):
            continue
    return None


def lit_la_fiche(type_info: Optional[Dict[str, Any]]) -> bool:
    """Nature que la fiche technique prévoit (outils de découpe) : sans
    confirmation, la plaque d'un dossier se déduit de sa fiche."""
    return bool(type_info) and (type_info.get("source_table") or "") == "out_dec"


def est_mesurable(type_info: Optional[Dict[str, Any]], conn=None) -> bool:
    """Le métrage se calcule pour toute nature que SaisieProd sait poser :
    plaques (fiche, confirmation au démarrage), et toute nature qui a un code
    de changement d'outil ou se confirme au démarrage (décision du
    08/12/2026 : un seuil d'usure par nature). Une nature jamais saisie
    (sheeters) n'a pas de métrage : rien ne dit quand elle est montée."""
    if not type_info:
        return False
    if lit_la_fiche(type_info) or type_info.get("au_demarrage"):
        return True
    if conn is None:
        return False
    return type_info.get("cle") in set(ref.codes_par_type(conn).values())


def _signature(conn, type_cle: str) -> tuple:
    def un(sql: str) -> tuple:
        try:
            return tuple(conn.execute(sql).fetchone() or ())
        except sqlite3.Error:
            return ()
    return (
        type_cle,
        # Une saisie CORRIGÉE ne change ni le nombre ni le dernier id : la
        # signature porte donc une somme de chaque colonne que lit le calcul
        # (compteurs, date, plaques, dossier, machine, code, annulation).
        # `modifie_le` n'est pas posé par tous les chemins de correction.
        un("""SELECT max(id), count(*),
                     total(metrage_total_debut), total(metrage_total_fin),
                     total(metrage_prevu), total(metrage_reel), total(metrage_compteur),
                     total(id * COALESCE(outil_avant_id, 0)), total(id * COALESCE(outil_apres_id, 0)),
                     total(id * COALESCE(est_annule, 0)), total(id * julianday(date_operation)),
                     total(id * length(COALESCE(no_dossier,'') || '|' || COALESCE(machine,'')
                                       || '|' || COALESCE(operation_code,''))),
                     max(modifie_le)
              FROM production_data"""),
        un("SELECT max(id), count(*), total(id * outil_id), total(id * rang) FROM outils_demarrage"),
        un("SELECT max(id), count(*) FROM outils"),
        un("SELECT max(id), count(*), max(date_modif), max(date_import) FROM fiches_techniques"),
        un("SELECT max(id), count(*) FROM planning_entries"),
    )


# ── Lecture ──────────────────────────────────────────────────────────────

def _saisies(conn) -> List[sqlite3.Row]:
    return conn.execute(
        """SELECT id, date_operation, TRIM(COALESCE(machine,'')) AS machine,
                  TRIM(COALESCE(no_dossier,'')) AS dossier, operation_code,
                  metrage_total_debut, metrage_prevu, metrage_total_fin, metrage_reel,
                  metrage_compteur, outil_avant_id, outil_apres_id
           FROM production_data
           WHERE COALESCE(est_annule, 0) = 0 AND TRIM(COALESCE(machine,'')) <> ''
           ORDER BY TRIM(COALESCE(machine,'')), date_operation, id"""
    ).fetchall()


def _confirmations(conn, type_cle: str) -> Dict[int, List[Tuple[int, Optional[int]]]]:
    """Plaques confirmées au démarrage, par saisie : [(rang, outil_id)].
    `outil_id` vaut None pour une réponse « aucun » (pas de cliché) : la
    confirmation existe, elle démonte ce qui était en place."""
    if not ref._table_existe(conn, "outils_demarrage"):
        return {}
    out: Dict[int, List[Tuple[int, int]]] = {}
    for r in conn.execute(
        "SELECT saisie_id, rang, outil_id FROM outils_demarrage WHERE type_cle = ? ORDER BY rang",
        (type_cle,),
    ).fetchall():
        oid = int(r["outil_id"]) if r["outil_id"] is not None else None
        out.setdefault(int(r["saisie_id"]), []).append((int(r["rang"] or 1), oid))
    return out


# ── Calcul ───────────────────────────────────────────────────────────────

def _releve(r: sqlite3.Row) -> Optional[float]:
    """Le compteur machine que porte une saisie, s'il y en a un."""
    code = str(r["operation_code"] or "").strip()
    if code == CODE_DEBUT:
        v = _compteur(r, "metrage_total_debut", "metrage_prevu")
    elif code in CODES_FIN:
        v = _compteur(r, "metrage_total_fin", "metrage_reel")
    else:
        v = None
    if v is None:
        v = _compteur(r, "metrage_compteur")
    return v if v is not None and v > 0 else None


def _releves_fiables(lignes: List[sqlite3.Row]) -> Dict[int, float]:
    """Relevés d'une machine, sans ceux qui sortent de l'encadrement de leurs
    deux voisins alors que les voisins se suivent : un chiffre en trop ou en
    moins (« 719 842 436 » entre 7 129 446 et 7 130 000). Rend {id: valeur}."""
    pts = [(int(r["id"]), v) for r in lignes for v in [_releve(r)] if v is not None]
    garde = dict(pts)
    # Le voisin de gauche est le dernier relevé GARDÉ : jugé sur le relevé
    # brut, un faux (7 000 entre 1 000 et 6 500) faisait aussi écarter le
    # bon qui le suit, et les mètres passaient sur la plaque suivante.
    gauche = pts[0][1] if pts else None
    for i in range(1, len(pts) - 1):
        v, b = pts[i][1], pts[i + 1][1]
        if gauche <= b and not (gauche <= v <= b):
            garde.pop(pts[i][0], None)
        else:
            gauche = v
    # Premier et dernier : jugés sur leurs deux voisins suivants / précédents.
    if len(pts) >= 3:
        if not (pts[0][1] <= pts[1][1]) and pts[1][1] <= pts[2][1]:
            garde.pop(pts[0][0], None)
        if not (pts[-2][1] <= pts[-1][1]) and pts[-3][1] <= pts[-2][1]:
            garde.pop(pts[-1][0], None)
    return garde


def calculer(conn, type_cle: str) -> Dict[str, Any]:
    """Métrage de toutes les plaques d'une nature. Mis en cache tant que les
    données sources n'ont pas changé."""
    sig = _signature(conn, type_cle)
    with _VERROU:
        en_cache = _CACHE.get(type_cle)
        if en_cache and en_cache[0] == sig and time.time() - en_cache[1] < _CACHE_TTL_S:
            return en_cache[2]
    res = _calculer(conn, type_cle)
    with _VERROU:
        _CACHE[type_cle] = (sig, time.time(), res)
    return res


def _calculer(conn, type_cle: str) -> Dict[str, Any]:
    from app.services import outils_demarrage as od

    type_info = ref.get_type(conn, type_cle)
    if not est_mesurable(type_info, conn):
        return {"mesurable": False, "debut_donnees": None, "debut_saisie": None,
                "par_outil": {}, "segments": {}, "intervalles": {}, "ecartes": [],
                "sans_plaque": {"metres": 0, "dossiers": 0}, "total": 0}
    par_fiche = lit_la_fiche(type_info)
    # Plusieurs outils de la nature sur une machine (clichés : un tapis par
    # groupe d'impression) : un changement dont l'outil démonté est inconnu
    # AJOUTE l'outil monté au lieu de remplacer le premier.
    plusieurs = bool(type_info.get("meme_reference"))

    codes_changement = {c for c, k in ref.codes_par_type(conn).items() if k == type_cle}
    numeros = {int(r["id"]): r["numero"] for r in conn.execute(
        f"SELECT id, numero FROM {ref.TABLE} WHERE type_cle = ?", (type_cle,)).fetchall()}
    confirmations = _confirmations(conn, type_cle)
    fiches: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}

    def plaques_fiche(dossier: str, machine: str) -> List[Dict[str, Any]]:
        cle = (dossier, machine)
        if cle not in fiches:
            try:
                fiche = od.fiche_du_dossier(conn, dossier, machine)
                fiches[cle] = [{"numero": p["numero"], "rang": p["rang"], "origine": "fiche"}
                               for p in od.outils_prevus(fiche, type_info)]
            except Exception:
                fiches[cle] = []
        return fiches[cle]

    par_outil: Dict[str, Dict[str, Any]] = {}
    segments: Dict[str, Dict[tuple, Dict[str, Any]]] = {}
    # Chaque écart compté, par outil : (machine, début, fin, mètres). Sert au
    # journal des poses (mètres d'une pose) et au seuil d'usure (mètres
    # depuis une remise en service).
    intervalles: Dict[str, List[Tuple[str, str, str, float]]] = {}
    ecartes: List[Dict[str, Any]] = []
    sans = {"metres": 0.0, "dossiers": set()}
    aucun = {"metres": 0.0, "dossiers": set()}
    debut_donnees: Optional[str] = None

    def verser(plaques, metres, machine, dossier, ouvert, d0, d1):
        """`ouvert` : le dossier était en cours (sinon : entre deux dossiers,
        rattaché au dernier dossier de la machine)."""
        nonlocal debut_donnees
        if metres <= 0:
            return
        if not plaques:
            cible = aucun if isinstance(plaques, _AucunConfirme) else sans
            cible["metres"] += metres
            cible["dossiers"].add((machine, dossier))
            return
        # Début des données : premier écart attribué à un outil. Pour une
        # nature sans fiche, c'est le premier changement saisi, pas avril.
        if d0 and (debut_donnees is None or str(d0) < debut_donnees):
            debut_donnees = str(d0)
        for p in plaques:
            cle = str(p["numero"]).strip().lower()
            intervalles.setdefault(cle, []).append((machine, str(d0 or ""), str(d1 or ""), metres))
            a = par_outil.setdefault(cle, {"numero": p["numero"], "total": 0.0, "saisi": 0.0,
                                           "fiche": 0.0, "dossiers": set(),
                                           "premiere": None, "derniere": None})
            a["total"] += metres
            a["saisi" if p["origine"] == "saisie" else "fiche"] += metres
            a["dossiers"].add((machine, dossier))
            a["premiere"] = min(x for x in (a["premiere"], d0) if x) if d0 else a["premiere"]
            a["derniere"] = max(x for x in (a["derniere"], d1) if x) if d1 else a["derniere"]
            seg = segments.setdefault(cle, {}).setdefault((machine, dossier, p["origine"]), {
                "dossier": dossier, "machine": machine, "origine": p["origine"], "rang": p["rang"],
                "debut": d0, "fin": d1, "metres": 0.0, "hors_dossier": 0.0,
            })
            seg["metres"] += metres
            if not ouvert:
                seg["hors_dossier"] += metres
            seg["debut"] = min(x for x in (seg["debut"], d0) if x) if d0 else seg["debut"]
            seg["fin"] = max(x for x in (seg["fin"], d1) if x) if d1 else seg["fin"]

    saisies = _saisies(conn)
    par_machine: Dict[str, List[sqlite3.Row]] = {}
    for r in saisies:
        par_machine.setdefault(r["machine"], []).append(r)

    for machine, lignes in par_machine.items():
        fiables = _releves_fiables(lignes)
        plaques: List[Dict[str, Any]] = []
        dossier: Optional[str] = None      # dernier dossier démarré
        ouvert = False                     # ce dossier est-il en cours ?
        prec: Optional[Tuple[float, str]] = None   # (compteur, date) du dernier relevé
        # Le dossier était-il en cours juste après le dernier relevé ? C'est
        # ce qui classe l'écart suivant (dans le dossier / entre deux), même
        # si la fin qui le ferme porte un relevé faux.
        prec_ouvert = False
        for r in lignes:
            code = str(r["operation_code"] or "").strip()
            v = fiables.get(int(r["id"]))
            if v is not None:
                if prec is not None:
                    m = v - prec[0]
                    d0, d1 = _dt(prec[1]), _dt(r["date_operation"])
                    minutes = max(1.0, (d1 - d0).total_seconds() / 60.0) if d0 and d1 else 1.0
                    raison = None
                    if m < 0:
                        raison = "le compteur recule"
                    elif m > PROD_VITESSE_MAX_M_MIN * minutes:
                        raison = f"saut de compteur ({int(m):,} m en {int(minutes)} min)".replace(",", " ")
                    if raison:
                        ecartes.append({"machine": machine, "dossier": dossier, "debut": prec[1],
                                        "fin": r["date_operation"], "metres": round(m),
                                        "raison": raison,
                                        "plaques": [p["numero"] for p in plaques]})
                    elif m > 0:
                        verser(plaques, m, machine, dossier or "—", prec_ouvert, prec[1], r["date_operation"])
                prec = (v, r["date_operation"])

            # Ce que la saisie change, APRÈS son relevé.
            dos = r["dossier"] if r["dossier"] not in ("", "0") else None
            if code == CODE_DEBUT and dos:
                conf = confirmations.get(int(r["id"]))
                if conf:
                    plaques = [{"numero": numeros[oid], "rang": rang, "origine": "saisie"}
                               for rang, oid in conf if oid in numeros]
                    if not plaques and all(oid is None for _r, oid in conf):
                        plaques = _AucunConfirme()
                elif par_fiche and not (dos == dossier and plaques):
                    plaques = plaques_fiche(dos, machine)
                # Nature sans fiche : un nouveau dossier ne démonte rien, les
                # outils en place le restent jusqu'au changement suivant.
                dossier, ouvert = dos, True
            elif code in CODES_FIN:
                ouvert = False
            elif code in codes_changement:
                apres = numeros.get(int(r["outil_apres_id"])) if r["outil_apres_id"] else None
                avant = numeros.get(int(r["outil_avant_id"])) if r["outil_avant_id"] else None
                idx = next((i for i, p in enumerate(plaques)
                            if avant and str(p["numero"]).lower() == str(avant).lower()), None)
                if not apres:
                    # Outil monté inconnu : la suite n'est à personne. Avec
                    # plusieurs outils en place, seul le démonté sort.
                    plaques = (plaques[:idx] + plaques[idx + 1:]
                               if plusieurs and idx is not None else [])
                else:
                    if idx is None and plaques and not plusieurs:
                        idx = 0
                    rang = plaques[idx]["rang"] if idx is not None else 1
                    nouvelle = {"numero": apres, "rang": rang, "origine": "saisie"}
                    if idx is not None:
                        plaques = plaques[:idx] + [nouvelle] + plaques[idx + 1:]
                    else:
                        plaques = (plaques if plusieurs else []) + [nouvelle]
            if v is not None:
                prec_ouvert = ouvert

    debut_saisie = None
    try:
        r = conn.execute(
            "SELECT min(date_operation) FROM outils_demarrage WHERE type_cle = ?", (type_cle,)
        ).fetchone()
        debut_saisie = r[0] if r else None
    except sqlite3.Error:
        pass

    for a in par_outil.values():
        a["nb_dossiers"] = len(a.pop("dossiers"))
        for k in ("total", "saisi", "fiche"):
            a[k] = round(a[k])
    segs_sortie: Dict[str, List[Dict[str, Any]]] = {}
    for cle, d in segments.items():
        liste = []
        for s in d.values():
            s["metres"], s["hors_dossier"] = round(s["metres"]), round(s["hors_dossier"])
            liste.append(s)
        liste.sort(key=lambda s: str(s["debut"] or ""), reverse=True)
        segs_sortie[cle] = liste
    ecartes.sort(key=lambda e: str(e["fin"] or ""), reverse=True)
    return {
        "mesurable": True,
        "debut_donnees": debut_donnees,
        "debut_saisie": debut_saisie,
        "par_outil": par_outil,
        "segments": segs_sortie,
        "intervalles": intervalles,
        "par_fiche": par_fiche,
        "ecartes": ecartes,
        "sans_plaque": {"metres": round(sans["metres"]), "dossiers": len(sans["dossiers"])},
        # Mètres passés sans outil de la nature, confirmé (pas de cliché).
        "sans_outil": {"metres": round(aucun["metres"]), "dossiers": len(aucun["dossiers"])},
        "total": round(sum(a["total"] for a in par_outil.values())),
        "vitesse_max": PROD_VITESSE_MAX_M_MIN,
    }


def resume(calcul: Dict[str, Any]) -> Dict[str, Any]:
    """Ce que la liste affiche en tête : la période couverte et ce qui manque."""
    return {
        "mesurable": calcul["mesurable"],
        "par_fiche": calcul.get("par_fiche", False),
        "debut_donnees": calcul["debut_donnees"],
        "debut_saisie": calcul["debut_saisie"],
        "nb_ecartes": len(calcul["ecartes"]),
        "sans_plaque": calcul["sans_plaque"],
        "vitesse_max": calcul.get("vitesse_max"),
    }


def pour_outil(calcul: Dict[str, Any], numero: str) -> Optional[Dict[str, Any]]:
    """Métrage d'une plaque, avec le détail par dossier et les cycles écartés
    où elle figurait."""
    if not calcul["mesurable"]:
        return None
    cle = str(numero or "").strip().lower()
    a = calcul["par_outil"].get(cle)
    ecartes = [e for e in calcul["ecartes"]
               if any(str(p or "").lower() == cle for p in e.get("plaques") or [])]
    return {
        **resume(calcul),
        "total": a["total"] if a else 0,
        "saisi": a["saisi"] if a else 0,
        "fiche": a["fiche"] if a else 0,
        "nb_dossiers": a["nb_dossiers"] if a else 0,
        "premiere": a["premiere"] if a else None,
        "derniere": a["derniere"] if a else None,
        "segments": calcul["segments"].get(cle, []),
        "ecartes_outil": ecartes,
    }
