"""MySifa — Fabrication API v1.1
Routes : /api/fabrication/*
Accessible : fabrication, admin, superadmin
"""
import json
import logging
from datetime import datetime, date, timedelta
from typing import Optional
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Request, HTTPException

_PARIS = ZoneInfo("Europe/Paris")
logger = logging.getLogger(__name__)

from app.services.audit_service import log_action
from app.services import machines_type as _mtype
from config import PROD_VITESSE_MAX_M_MIN, FAB_RELAIS_VALIDITE_HEURES
from app.services import origine_bobine
from app.services import poste_bobine, bobines_montees
from database import get_db, parse_datetime
from config import classify_operation, FSC_CLAIM_LABELS, STOCK_UNITE_VENTE_DEFAUT
from app.services.auth_service import get_current_user, is_fabrication, is_admin, is_superadmin, effective_machine_id
from app.routers.planning import _planned_end_iso_for_machine
from app.routers.stock import (
    _apply_stock_mouvement as _pf_apply_mouvement,
    _is_valid_emplacement as _stock_is_valid_emplacement,
    _normalize_emplacement as _stock_normalize_emplacement,
    _mp_is_laizee as _stock_mp_is_laizee,
    _mp_unite_gestion as _stock_mp_unite_gestion,
    # Conversion des unites de saisie (adhesifs au kilo) : importee plutot que
    # recopiee, pour que MyProd et MyStock ne puissent pas diverger sur la regle
    # qui transforme « 1 palette » en kilos.
    _mp_conditionnement_adhesif as _stock_mp_conditionnement_adhesif,
    _mp_facteur_saisie as _stock_mp_facteur_saisie,
)

router = APIRouter()

# Dossiers saisis hors planning (OF saisi manuellement par l'opérateur)
_FICTIF_PREFIX = "FICTIF:"


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _can_edit_matiere_scan(
    user: dict, row: dict, operateur_courant: str, *, from_tracabilite: bool = False
) -> bool:
    """Correction traçabilité : admin, auteur du scan, ou même machine que l'utilisateur."""
    if is_admin(user):
        return True
    if from_tracabilite and is_fabrication(user):
        return True
    if (row.get("operateur") or "").strip() == (operateur_courant or "").strip():
        return True
    uid, mid = user.get("machine_id"), row.get("machine_id")
    if uid is not None and mid is not None:
        try:
            return int(uid) == int(mid)
        except (TypeError, ValueError):
            return False
    return False


def _resolve_fournisseur_fsc_id(conn, fournisseur_fsc_id, fournisseur_manual: str | None) -> int | None:
    """Retrouve un fournisseur FSC à partir de son id ou du nom déjà lié manuellement."""
    if fournisseur_fsc_id is not None:
        try:
            return int(fournisseur_fsc_id)
        except (TypeError, ValueError):
            return None
    nom = (fournisseur_manual or "").strip()
    if not nom:
        return None
    row = conn.execute(
        "SELECT id FROM fournisseurs_fsc WHERE trim(nom)=trim(?) LIMIT 1",
        (nom,),
    ).fetchone()
    return int(row["id"]) if row else None


def _check_fab_access(user: dict):
    """Fabrication OU admin autorisé pour cette API."""
    if not (is_fabrication(user) or is_admin(user)):
        raise HTTPException(status_code=403, detail="Accès réservé au service Fabrication")


def _today_prefix() -> str:
    return date.today().isoformat()


def _enrich_saisies_client(conn, saisies: list) -> None:
    """Complète client depuis planning_entries si absent sur la saisie."""
    missing_refs = {
        (s.get("no_dossier") or "").strip()
        for s in saisies
        if (s.get("no_dossier") or "").strip() and not (s.get("client") or "").strip()
    }
    if not missing_refs:
        return
    placeholders = ",".join("?" * len(missing_refs))
    rows = conn.execute(
        f"""SELECT trim(reference) AS reference, client
            FROM planning_entries
            WHERE trim(reference) IN ({placeholders})""",
        list(missing_refs),
    ).fetchall()
    client_map = {
        (r["reference"] or "").strip(): (r["client"] or "").strip()
        for r in rows
        if (r["client"] or "").strip()
    }
    for s in saisies:
        if (s.get("client") or "").strip():
            continue
        ref = (s.get("no_dossier") or "").strip()
        if ref in client_map:
            s["client"] = client_map[ref]


def _enrich_saisies_outils(conn, saisies: list) -> None:
    """Ajoute le numéro des outils démonté / monté sur les saisies qui en
    portent. Les colonnes stockent des identifiants : renommer une plaque dans
    Paramètres ne doit pas réécrire l'historique, mais l'écran doit afficher le
    numéro et non un entier."""
    ids = {
        int(s[cle])
        for s in saisies
        for cle in ("outil_avant_id", "outil_apres_id")
        if s.get(cle) not in (None, "")
    }
    if not ids:
        return
    placeholders = ",".join("?" * len(ids))
    try:
        rows = conn.execute(
            f"SELECT id, numero FROM outils WHERE id IN ({placeholders})", list(ids)
        ).fetchall()
    except Exception:
        return  # référentiel absent (base non migrée) : on n'affiche rien
    numeros = {r["id"]: r["numero"] for r in rows}
    for s in saisies:
        for cle, sortie in (("outil_avant_id", "outil_avant_numero"),
                            ("outil_apres_id", "outil_apres_numero")):
            val = s.get(cle)
            if val not in (None, ""):
                s[sortie] = numeros.get(int(val))


# ─── Timeline unifiee : mouvements MyStock (EP/SP/EM/SM) ─────────────────────
# Regle metier : seuls les mouvements rattaches a un dossier de production
# apparaissent dans la timeline MyProd. Les inventaires / ajustements /
# transferts inter-emplacements restent visibles uniquement dans MyStock.

_STOCK_PF_CODES = {"entree": "EP", "sortie": "SP"}   # mouvements_stock -> EP/SP
_STOCK_MP_CODES = {"entree": "EM", "sortie": "SM"}   # mp_mouvements    -> EM/SM

# Prefixe de note pose par besoins_matieres._destockage_auto_un.
_NOTE_DESTOCKAGE_AUTO = "Déstockage automatique"

_STOCK_LABELS = {
    "EP": "Entree Z1",
    "SP": "Sortie produit fini",
    "EM": "Entree matiere",
    "SM": "Sortie matiere",
}


def _normalize_stock_pf(row: dict) -> Optional[dict]:
    """Convertit une ligne mouvements_stock enrichie -> format saisie MyProd."""
    code = _STOCK_PF_CODES.get((row.get("type_mouvement") or "").strip())
    if not code:
        return None
    return {
        "id": row["id"],
        "kind": "stock_pf",
        "operateur": row.get("created_by") or "",
        "operateur_nom": row.get("created_by_name") or row.get("created_by") or "",
        "date_operation": row.get("created_at") or "",
        "operation": _STOCK_LABELS[code],
        "operation_code": code,
        "operation_severity": "info",
        "operation_category": "stock_pf",
        "machine": row.get("pe_machine") or "",
        "no_dossier": row.get("no_dossier") or "",
        "client": row.get("pe_client") or "",
        "designation": row.get("pe_description") or "",
        "quantite_traitee": row.get("quantite"),
        "quantite_avant": row.get("quantite_avant"),
        "quantite_apres": row.get("quantite_apres"),
        "emplacement": row.get("emplacement") or "",
        "produit_id": row.get("produit_id"),
        "produit_reference": row.get("produit_reference") or "",
        "produit_designation": row.get("produit_designation") or "",
        "produit_unite": row.get("produit_unite") or "",
        "note": row.get("note") or "",
        # Expose le marquage FSC : c'est lui qui change la conduite a tenir cote
        # ecran (annulation par sortie tracee, et non suppression) et qui permet
        # d'annoncer a l'operateur ce qui va reellement se passer.
        "fsc": 1 if int(row.get("fsc") or 0) == 1 else 0,
        "lot_id": row.get("lot_id"),
    }


def _normalize_stock_mp(row: dict) -> Optional[dict]:
    """Convertit une ligne mp_mouvements enrichie -> format saisie MyProd."""
    code = _STOCK_MP_CODES.get((row.get("type_mouvement") or "").strip())
    if not code:
        return None
    return {
        "id": row["id"],
        "kind": "stock_mp",
        "operateur": row.get("created_by_email") or "",  # backfill via users
        "operateur_nom": row.get("created_by_name") or "",
        "date_operation": row.get("created_at") or "",
        "operation": _STOCK_LABELS[code],
        "operation_code": code,
        "operation_severity": "info",
        "operation_category": "stock_mp",
        "machine": row.get("machine") or "",
        "no_dossier": row.get("no_dossier") or "",
        "client": row.get("client") or "",
        "designation": row.get("designation") or "",
        "quantite_traitee": row.get("quantite"),
        "quantite_avant": row.get("quantite_avant"),
        "quantite_apres": row.get("quantite_apres"),
        # Plus d'emplacement sur les matieres premieres : champs conserves a vide
        # pour ne pas casser un consommateur qui lirait encore la cle.
        "emplacement_source": "",
        "emplacement_dest": "",
        "matiere_id": row.get("matiere_id"),
        "matiere_reference": row.get("matiere_reference") or "",
        "matiere_designation": row.get("matiere_designation") or "",
        "matiere_categorie": row.get("matiere_categorie") or "",
        "ref_bl": row.get("ref_bl") or "",
        "prix_eur_m2": row.get("prix_eur_m2"),
        "laize_id": row.get("laize_id"),
        # Geste d'origine : « 1 palette » plutot que les 1 200 kg enregistres.
        "unite_saisie": row.get("unite_saisie") or "",
        "quantite_saisie": row.get("quantite_saisie"),
        "note": row.get("note") or "",
    }


def _fetch_stock_saisies_du_jour(
    conn,
    today: str,
    today_fr: str,
    *,
    user_id: Optional[int] = None,
    user_email: Optional[str] = None,
    sans_destockage_auto: bool = False,
) -> list:
    """Retourne la liste des mouvements stock du jour (EP/SP/EM/SM) rattaches
    a un dossier, filtres eventuellement par utilisateur (id pour MP, email
    pour PF). Format normalise identique aux saisies production_data.

    `sans_destockage_auto` ecarte les sorties matiere ecrites par le
    destockage a la cloture : elles portent le nom de l'operateur qui a saisi
    la fin de dossier, mais il ne les a pas faites. Elles restent dans MyProd.
    """
    saisies: list = []

    # -- Mouvements PF (mouvements_stock) --------------------------------------
    pf_where = ["ms.no_dossier IS NOT NULL", "trim(ms.no_dossier) != ''",
                "(ms.created_at LIKE ? OR ms.created_at LIKE ?)"]
    pf_args = [today + "%", today_fr + "%"]
    if user_email:
        pf_where.append("LOWER(TRIM(COALESCE(ms.created_by,''))) = LOWER(TRIM(?))")
        pf_args.append(user_email)
    pf_sql = f"""
        SELECT
          ms.id, ms.produit_id, ms.emplacement, ms.type_mouvement, ms.quantite,
          ms.quantite_avant, ms.quantite_apres, ms.note, ms.created_at,
          ms.created_by, ms.created_by_name, ms.no_dossier,
          COALESCE(ms.fsc,0) AS fsc, ms.lot_id,
          p.reference AS produit_reference,
          p.designation AS produit_designation,
          p.unite AS produit_unite,
          pe.client AS pe_client,
          pe.description AS pe_description,
          m.nom AS pe_machine
        FROM mouvements_stock ms
        LEFT JOIN produits p ON p.id = ms.produit_id
        LEFT JOIN planning_entries pe ON trim(pe.reference) = trim(ms.no_dossier)
        LEFT JOIN machines m ON m.id = pe.machine_id
        WHERE {" AND ".join(pf_where)}
    """
    for r in conn.execute(pf_sql, pf_args).fetchall():
        norm = _normalize_stock_pf(dict(r))
        if norm:
            saisies.append(norm)

    # -- Mouvements MP (mp_mouvements) -----------------------------------------
    mp_where = ["mm.no_dossier IS NOT NULL", "trim(mm.no_dossier) != ''",
                "(mm.created_at LIKE ? OR mm.created_at LIKE ?)"]
    mp_args = [today + "%", today_fr + "%"]
    if user_id is not None:
        mp_where.append("mm.created_by = ?")
        mp_args.append(int(user_id))
    if sans_destockage_auto:
        mp_where.append("COALESCE(mm.note,'') NOT LIKE ?")
        mp_args.append(_NOTE_DESTOCKAGE_AUTO + "%")
    mp_sql = f"""
        SELECT
          mm.id, mm.matiere_id, mm.type_mouvement, mm.quantite,
          mm.quantite_avant, mm.quantite_apres, mm.ref_bl, mm.note,
          mm.emplacement_source, mm.emplacement_dest,
          mm.created_at, mm.created_by, mm.created_by_name,
          mm.no_dossier, mm.machine, mm.client, mm.designation,
          mm.prix_eur_m2, mm.laize_id,
          mm.unite_saisie, mm.quantite_saisie,
          mp.reference AS matiere_reference,
          mp.designation AS matiere_designation,
          mp.categorie AS matiere_categorie,
          u.email AS created_by_email
        FROM mp_mouvements mm
        LEFT JOIN matieres_premieres mp ON mp.id = mm.matiere_id
        LEFT JOIN users u ON u.id = mm.created_by
        WHERE {" AND ".join(mp_where)}
    """
    for r in conn.execute(mp_sql, mp_args).fetchall():
        norm = _normalize_stock_mp(dict(r))
        if norm:
            saisies.append(norm)

    return saisies


def _merge_and_sort_timeline(saisies: list) -> list:
    """Tri final timeline : machine, date_operation, kind, id."""
    def key(s):
        return (
            (s.get("machine") or "").strip().lower(),
            s.get("date_operation") or "",
            str(s.get("kind") or ""),
            str(s.get("id") or ""),
        )
    saisies.sort(key=key)
    return saisies


def _resolve_date_operation(client_raw: Optional[str]) -> str:
    """Horodatage canonique avec secondes (client au clic ou serveur).

    Accepte l'heure envoyée par le navigateur si plausible (±24 h, pas >2 min futur).
    """
    now = datetime.now(_PARIS).replace(tzinfo=None)
    if client_raw:
        raw = str(client_raw).strip()
        if raw:
            dt = parse_datetime(raw)
            if dt is None:
                raise HTTPException(
                    status_code=400,
                    detail="Horodatage invalide (format attendu : YYYY-MM-DDTHH:MM:SS)",
                )
            delta = (dt - now).total_seconds()
            if delta > 120:
                raise HTTPException(
                    status_code=400,
                    detail="Horodatage dans le futur — vérifiez l'heure de l'appareil",
                )
            if delta < -86400:
                raise HTTPException(
                    status_code=400,
                    detail="Horodatage trop ancien",
                )
            return dt.strftime("%Y-%m-%dT%H:%M:%S")
    return now.strftime("%Y-%m-%dT%H:%M:%S")


# Catégorie du référentiel opérations → état machine.
#
# Invariant : le SEUL chemin vers "en_cours_production" est un code de
# catégorie `production` (03, 88). Avant août 2026, le code 01 renvoyait
# directement "en_cours_production" : l'écran affichait "En production" à un
# opérateur encore en calage, qui n'avait donc aucune raison de pointer son
# passage en production. Le temps était imputé au code 01 (catégorie
# `personnel`), que la rentabilité et le rapport hebdo ne comptent pas — du
# temps machine disparaissait des indicateurs sans que rien ne le signale.
#
# L'état se lit désormais dans la CATÉGORIE du référentiel, pas dans une plage
# numérique. L'ancienne plage 50–85 découpait les codes de calage en deux :
# 02/10/11/12 tombaient en "en_cours_production", 58/59/60/74/75 en
# "en_arret" — deux états pour un même geste d'atelier.
_ETAT_PAR_CATEGORIE = {
    "production": "en_cours_production",
    "calage": "en_calage",
    "arret": "en_arret",
    "appro": "en_arret",
    "nettoyage": "en_arret",
    "technique": "en_arret",
    "pause": "en_arret",
}


def _compute_etat(saisies: list, ops: Optional[dict] = None) -> str:
    """Calcule l'état machine à partir des saisies du jour (du plus vieux au plus récent).

    `ops` est le référentiel des codes opération (`load_operations_dict`). Sans
    lui, on retombe sur l'ancienne règle par plage numérique — le calcul reste
    correct mais moins fin sur les codes de calage.
    """
    if not saisies:
        return "sans_session"

    last = saisies[-1]
    code = str(last.get("operation_code") or "").strip()

    if code == "90":  # Annulation de dossier : le cycle est clos, comme un 89
        # Historiquement le code 90 annulait LA DERNIERE SAISIE : on l'ignorait
        # et on relisait celle d'avant. Il annule aujourd'hui LE DOSSIER, et
        # depuis le 07/09/2026 les saisies du cycle ne sont plus neutralisees.
        # Relire celle d'avant afficherait donc « En production » sur une
        # machine dont le dossier vient d'etre abandonne.
        return "fin_dossier"
    if code == "87":  # Départ personnel
        return "sans_session"
    if code == "86":  # Arrivée personnel
        return "arrive"
    if code == "01":  # Ouverture du dossier → calage, jamais production
        return "en_calage"
    if code == "89":  # Fin dossier
        return "fin_dossier"

    categorie = ""
    if ops:
        entry = ops.get(code) or {}
        categorie = str(entry.get("category") or "").strip().lower()
    if categorie:
        # Une catégorie inconnue ne peut pas déclarer la production.
        return _ETAT_PAR_CATEGORIE.get(categorie, "en_calage")

    # Repli sans référentiel : ancienne règle par plage numérique.
    if code in ("03", "88"):
        return "en_cours_production"
    try:
        if 50 <= int(code) <= 85:
            return "en_arret"
    except (ValueError, TypeError):
        pass

    return "en_calage"


def _get_active_dossier(saisies: list):
    """Retourne la ref du dossier actif (dernier Début sans Fin dossier correspondant).

    Une annulation (90) ferme le cycle exactement comme une fin de production
    (89). C'est nouveau : jusqu'au 07/09/2026 l'annulation neutralisait les
    saisies du cycle (`est_annule=1`) et c'est leur disparition qui rendait le
    dossier inactif. Elle ne les neutralise plus — le temps passé et la matière
    engagée sont réels et doivent rester dans les chiffres — donc c'est la
    trace 90, et elle seule, qui dit que le dossier n'est plus en cours.
    """
    active = None
    for s in saisies:
        code = str(s.get("operation_code") or "").strip()
        if code == "01":
            active = s.get("no_dossier")
        elif code in ("89", "90"):
            active = None
    return active


# Codes exclus du perimetre d'annulation d'un dossier :
# 86/87 = pointage personnel (arrivee/depart), 90 = trace d'annulation.
# Ils ne decrivent pas le travail sur le dossier et doivent survivre.
_CODES_HORS_ANNULATION = ("86", "87", "90")
# Codes de production reelle. Ils ne bloquent PAS l'annulation (un manque
# de matiere ou de mandrins peut survenir en pleine production), mais on
# les compte pour prevenir l'operateur dans la modal de confirmation.
_CODES_PRODUCTION_REELLE = ("03", "88")
_CODE_ANNULATION = "90"


def _saisies_non_annulees(saisies: list) -> list:
    """Filtre les saisies neutralisees par une annulation de dossier.

    Depuis le 07/09/2026 l'annulation ne pose plus `est_annule` : ce filtre ne
    voit donc plus rien passer. Il reste en place pour les bases qui n'auraient
    pas encore joue la migration `annulation_conserve_les_temps`.
    """
    return [s for s in saisies if not int(s.get("est_annule") or 0)]


def _date_op_tri(val) -> str:
    """Clé de tri ISO d'un date_operation, ISO ou historique « JJ/MM/AAAA… »."""
    s = str(val or "").strip()
    if len(s) >= 10 and s[2] == "/" and s[5] == "/":
        return s[6:10] + "-" + s[3:5] + "-" + s[0:2] + "T" + s[11:].strip()
    return s


def _saisies_autres_conducteurs(conn, ref: Optional[str], machine_nom: Optional[str],
                                operateurs: tuple) -> list:
    """Saisies faites par d'autres conducteurs sur le dossier en cours, même machine.

    Le conducteur qui reprend une machine doit voir ce que son collègue a déjà
    fait sur le dossier (calage, production, arrêts). Périmètre : le cycle en
    cours, c'est-à-dire tout ce qui suit la dernière fin de production avec
    dossier clôturé sur cette machine. Lecture seule : ces lignes ne pilotent
    ni l'état machine ni le dossier actif.
    """
    ref = (ref or "").strip()
    machine_nom = (machine_nom or "").strip()
    if not ref or not machine_nom:
        return []
    ops = {(o or "").strip().lower() for o in operateurs if (o or "").strip()}
    try:
        rows = conn.execute(
            """SELECT pd.*, COALESCE(u.nom, pd.operateur) AS operateur_nom
               FROM production_data pd
               LEFT JOIN users u ON (
                 trim(lower(u.operateur_lie)) = trim(lower(pd.operateur))
                 OR trim(lower(u.nom)) = trim(lower(pd.operateur)))
               WHERE trim(pd.no_dossier) = ?
                 AND trim(lower(COALESCE(pd.machine,''))) = trim(lower(?))""",
            (ref, machine_nom),
        ).fetchall()
    except Exception:
        logger.exception("[fabrication] saisies autres conducteurs")
        return []
    tout, vus = [], set()
    for r in rows:
        d = dict(r)
        if d.get("id") in vus:
            continue
        vus.add(d.get("id"))
        tout.append(d)
    tout.sort(key=lambda s: (_date_op_tri(s.get("date_operation")), s.get("id") or 0))
    # Début du cycle en cours : après la dernière clôture du dossier.
    debut = 0
    for i, s in enumerate(tout):
        if (str(s.get("operation_code") or "").strip() == "89"
                and int(s.get("fin_dossier") or 0)):
            debut = i + 1
    autres = []
    for s in tout[debut:]:
        if (s.get("operateur") or "").strip().lower() in ops:
            continue
        if int(s.get("est_annule") or 0):
            continue
        s["kind"] = "prod"
        s["autre_conducteur"] = True
        autres.append(s)
    return autres


def _is_fictif_dossier(no_dossier: Optional[str]) -> bool:
    ref = (no_dossier or "").strip()
    return ref.upper().startswith(_FICTIF_PREFIX)


def _fictif_of_display(no_dossier: str) -> str:
    """Numéro OF affiché (sans préfixe interne)."""
    ref = (no_dossier or "").strip()
    if _is_fictif_dossier(ref):
        return ref[len(_FICTIF_PREFIX) :].strip()
    return ref


def _normalize_fictif_no_dossier(raw: str) -> str:
    """Valide et normalise un n° OF fictif → FICTIF:<of>."""
    s = (raw or "").strip()
    if not s:
        raise HTTPException(
            status_code=400,
            detail="Numéro d'ordre de fabrication requis pour un dossier hors planning",
        )
    if s.upper().startswith(_FICTIF_PREFIX):
        s = s[len(_FICTIF_PREFIX) :].strip()
    if not s:
        raise HTTPException(
            status_code=400,
            detail="Numéro d'ordre de fabrication invalide",
        )
    if len(s) > 80:
        raise HTTPException(
            status_code=400,
            detail="Numéro d'ordre de fabrication trop long (80 caractères max)",
        )
    return _FICTIF_PREFIX + s


def _build_fictif_dossier_dict(no_dossier: str, machine: Optional[dict] = None) -> dict:
    of = _fictif_of_display(no_dossier)
    return {
        "reference": no_dossier.strip(),
        "fictif": True,
        "numero_of": of,
        "client": "",
        "description": "Dossier hors planning",
        "machine_nom": (machine or {}).get("nom"),
        "machine_code": (machine or {}).get("code"),
    }


# ─── Machine du jour (Planning RH) ────────────────────────────────────────────
# Depuis v1.11.0, la machine sur laquelle un opérateur saisit est prioritairement
# déterminée par le Planning RH (table rh_planning_postes). Cas d'usage :
# une équipe Cohésio 1 peut être détachée sur Cohésio 2 le temps d'une panne,
# sans qu'un admin ait à modifier la fiche user.
#
# Ordre de résolution :
#   1. Admin qui surcharge via body.machine_id (comportement historique)
#   2. wanted_id (switcher opérateur) s'il fait partie des machines RH du jour
#   3. Machine du créneau courant (matin ≤ 13h / après-midi 13-21h / nuit sinon)
#   4. Machine unique si un seul créneau planifié aujourd'hui
#   5. Fallback : effective_machine_id / users.machine_id (mono-machine legacy)

def _current_creneau(now: datetime) -> str:
    """Créneau selon l'heure Paris. Bornes alignées sur rh_machine_config par défaut."""
    h = now.hour
    if 5 <= h < 13:
        return "matin"
    if 13 <= h < 21:
        return "apres_midi"
    return "nuit"


def _iso_semaine(d: date) -> str:
    """Format identique à rh_planning_postes.semaine : 'YYYY-WNN' (ISO)."""
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def _rh_machines_du_jour(conn, user_id, now: datetime) -> list:
    """Machines RH planifiées aujourd'hui pour cet utilisateur, triées par créneau.
    Retourne [{machine_id, machine_nom, machine_code, creneau}]. Liste vide si rien.
    """
    try:
        uid = int(user_id) if user_id is not None else None
    except (TypeError, ValueError):
        uid = None
    if not uid:
        return []
    today = now.date()
    semaine = _iso_semaine(today)
    day_bit = 1 << today.weekday()   # Lun=1, Mar=2, Mer=4, Jeu=8, Ven=16, Sam=32, Dim=64
    rows = conn.execute(
        """SELECT p.machine_id,
                  m.nom  AS machine_nom,
                  m.code AS machine_code,
                  p.creneau
             FROM rh_planning_postes p
             LEFT JOIN machines m ON m.id = p.machine_id
            WHERE p.user_id = ?
              AND p.semaine = ?
              AND (p.jours & ?) != 0
              AND p.machine_id IS NOT NULL
              AND (m.actif = 1 OR m.actif IS NULL)
            ORDER BY CASE p.creneau
                       WHEN 'matin'      THEN 0
                       WHEN 'journee'    THEN 1
                       WHEN 'apres_midi' THEN 2
                       WHEN 'nuit'       THEN 3
                       ELSE 4 END,
                     m.nom COLLATE NOCASE""",
        (uid, semaine, day_bit),
    ).fetchall()
    return [dict(r) for r in rows]


def _suggest_rh_machine_id(machines: list, now: datetime) -> Optional[int]:
    """Choisit la machine correspondant au créneau courant parmi celles du jour."""
    if not machines:
        return None
    if len(machines) == 1:
        return machines[0]["machine_id"]
    cur = _current_creneau(now)
    for m in machines:
        if (m.get("creneau") or "") == cur:
            return m["machine_id"]
    for m in machines:
        if (m.get("creneau") or "") == "journee":
            return m["machine_id"]
    return machines[0]["machine_id"]


def _machine_relais_recente(conn, user_id, now: datetime) -> Optional[int]:
    """Machine reprise par ce conducteur via « Passer la main », si le relais
    date de moins de `FAB_RELAIS_VALIDITE_HEURES`. None sinon."""
    try:
        uid = int(user_id) if user_id is not None else None
    except (TypeError, ValueError):
        return None
    if not uid:
        return None
    depuis = (now.replace(tzinfo=None) - timedelta(hours=FAB_RELAIS_VALIDITE_HEURES)).strftime("%Y-%m-%dT%H:%M:%S")
    try:
        row = conn.execute(
            """SELECT machine_id FROM fab_relais
                WHERE vers_user_id = ? AND created_at >= ?
             ORDER BY created_at DESC, id DESC LIMIT 1""",
            (uid, depuis),
        ).fetchone()
    except Exception:
        return None  # base pas encore migrée
    return int(row["machine_id"]) if row and row["machine_id"] else None


def _machine_du_jour(
    user: dict, conn, *,
    wanted_id: Optional[int] = None,
    now: Optional[datetime] = None,
) -> Optional[int]:
    """Résout la machine à utiliser pour la saisie d'un opérateur.
    Voir docstring du bloc pour l'ordre de priorité. Retourne None si rien trouvable.
    """
    now = now or datetime.now(_PARIS)
    # Un relais (« Passer la main ») récent sur une machine fait foi avant le
    # Planning RH : le conducteur a repris CETTE machine, même s'il était
    # planifié ailleurs. Son sélecteur de machine du jour reste utilisable.
    relais = _machine_relais_recente(conn, user.get("id"), now)
    if relais and (not wanted_id or int(wanted_id) == relais):
        return relais
    machines = _rh_machines_du_jour(conn, user.get("id"), now)
    if machines:
        allowed = {m["machine_id"] for m in machines}
        if wanted_id and wanted_id in allowed:
            return int(wanted_id)
        return _suggest_rh_machine_id(machines, now)
    # Aucune ligne RH aujourd'hui → fallback historique
    fb = effective_machine_id(user) or user.get("machine_id")
    try:
        return int(fb) if fb else None
    except (TypeError, ValueError):
        return None


def _pick_machine_id_for_read(user: dict, wanted_id, conn) -> Optional[int]:
    """Comme _machine_du_jour, mais un admin peut librement pointer n'importe
    quelle machine via wanted_id (utilisé pour les endpoints en lecture :
    /session, /dossiers, /matieres, historique). L'opérateur reste contraint
    aux machines de son Planning RH du jour (fallback fiche user sinon)."""
    try:
        wanted = int(wanted_id) if wanted_id is not None else None
    except (TypeError, ValueError):
        wanted = None
    if is_admin(user) and wanted:
        return wanted
    return _machine_du_jour(user, conn, wanted_id=wanted)


def _machines_du_jour_payload(user: dict, conn, wanted_id: Optional[int] = None) -> dict:
    """Payload standard exposé à MyProd pour alimenter le switcher machine."""
    now = datetime.now(_PARIS)
    machines = _rh_machines_du_jour(conn, user.get("id"), now)
    current_id = _machine_du_jour(user, conn, wanted_id=wanted_id, now=now)
    return {
        "machines_du_jour": machines,
        "machine_id_courant": current_id,
        "creneau_courant": _current_creneau(now),
        "fallback_actif": not machines,
    }


def _resolve_machine(user: dict, body: dict, conn) -> dict:
    """
    Retourne le dict machine pour la saisie de production.
    - Admin : body.machine_id fait foi s'il est fourni (comportement historique).
    - Opérateur : Planning RH du jour → créneau courant → fallback users.machine_id.
      body.machine_id est traité comme un « wanted » (opérateur qui a switché
      manuellement via le picker) et n'est accepté que s'il fait partie des
      machines RH planifiées aujourd'hui.
    Lève 400 si aucune machine identifiable.
    """
    wanted: Optional[int] = None
    if body.get("machine_id") is not None:
        try:
            wanted = int(body["machine_id"])
        except (ValueError, TypeError):
            wanted = None

    if is_admin(user) and wanted:
        machine_id = wanted
    else:
        machine_id = _machine_du_jour(user, conn, wanted_id=wanted)

    if not machine_id:
        raise HTTPException(
            status_code=400,
            detail="Aucune machine liée à votre compte — sélectionnez une machine ou contactez un administrateur",
        )

    m = conn.execute("SELECT * FROM machines WHERE id=?", (machine_id,)).fetchone()
    if not m:
        raise HTTPException(status_code=400, detail=f"Machine introuvable (id={machine_id})")
    return dict(m)


def _machine_sql_match_params(machine_name: str, machine_code: str) -> tuple[str, str, str]:
    """Paramètres (nom, code, code) pour filtrer production_data.machine comme le planning."""
    mn = (machine_name or "").strip()
    mc = (machine_code or "").strip()
    return (mn, mc, mc)


def _first_01_date_iso_for_dossier_on_machine(
    conn, no_dossier: str, machine_name: str, machine_code: str
) -> Optional[str]:
    """Première saisie « Début de production » (01) pour ce dossier sur cette machine (MIN date_operation)."""
    if not (no_dossier or "").strip():
        return None
    mn, mc, mc2 = _machine_sql_match_params(machine_name, machine_code)
    row = conn.execute(
        """SELECT MIN(pd.date_operation) AS dt
           FROM production_data pd
           WHERE trim(pd.no_dossier) = trim(?)
             AND pd.operation_code = '01'
             AND COALESCE(pd.est_annule, 0) = 0
             AND (trim(pd.machine) = trim(?) OR (trim(?) != '' AND trim(pd.machine) = trim(?)))""",
        (no_dossier, mn, mc, mc2),
    ).fetchone()
    if not row or not row["dt"]:
        return None
    s = str(row["dt"]).strip()
    return s or None


def _valider_changement_outil(
    conn, *, outil_type, m_ctr, o_avant, o_apres, dernier_metrage, commentaire,
    en_place=None,
):
    """Les trois informations d'un changement d'outil, contrôlées ensemble.

    Partagée par la saisie (quand l'appelant les fournit d'emblée) et par la
    complétion depuis le poste. Rend le commentaire augmenté de la trace
    lisible — parce que c'est la colonne que tout le monde lit : retour de
    prod, point de production, export. Les identifiants en colonne sont le
    dossier de référence, pas ce qu'on consulte.

    `en_place` (`outils.en_place`) : quand les saisies disent ce qui est
    monté, l'outil démonté est celui-là, et pas un autre (décision du
    13/12/2026) — sinon les mètres depuis le démarrage partent sur le mauvais
    outil. « Aucun » en place (pas de cliché) : pose seule, sans démonté.
    """
    from app.services import outils as ref_outils

    nature = ref_outils.label_type(conn, outil_type).lower()
    if m_ctr is None:
        raise HTTPException(
            status_code=400,
            detail="Relevez le compteur machine au moment du changement.",
        )
    pose_seule = bool(en_place and en_place.get("aucun"))
    if pose_seule and o_avant is not None:
        raise HTTPException(
            status_code=400,
            detail=f"Aucune {nature} en place sur la machine : rien à démonter.",
        )
    if en_place and en_place.get("connu") and en_place.get("outil") \
            and o_avant != en_place["outil"]["id"]:
        raise HTTPException(
            status_code=400,
            detail=(f"La {nature} en place est {en_place['outil']['numero']} : "
                    f"c'est elle qui est démontée."),
        )
    if o_apres is None or (o_avant is None and not pose_seule):
        raise HTTPException(
            status_code=400,
            detail=f"Indiquez la {nature} démontée et la {nature} montée.",
        )
    # Même référence : refusée, sauf pour une nature qui l'admet
    # (`outil_types.meme_reference` — un cliché porte plusieurs tapis).
    meme = o_avant is not None and o_avant == o_apres
    if meme and not (ref_outils.get_type(conn, outil_type) or {}).get("meme_reference"):
        raise HTTPException(
            status_code=400,
            detail=f"La {nature} montée est la même que la {nature} démontée.",
        )
    outils_saisis = {}
    for oid, role in ((o_avant, "démontée"), (o_apres, "montée")):
        if oid is None:
            continue
        ou = ref_outils.get_outil(conn, oid)
        if not ou or ou["type_cle"] != outil_type:
            raise HTTPException(
                status_code=422,
                detail=f"La {nature} {role} n'est pas dans le référentiel.",
            )
        outils_saisis[role] = ou
    if dernier_metrage is not None and m_ctr < dernier_metrage:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Métrage invalide : le compteur machine était à {int(dernier_metrage):,} m "
                f"lors de la dernière saisie. "
                f"La valeur saisie ({int(m_ctr):,} m) ne peut pas être inférieure."
            ).replace(",", " "),
        )
    compteur_txt = f"{int(m_ctr):,}".replace(",", " ")
    trace = (
        f"{ref_outils.label_type(conn, outil_type)} "
        + (f"{outils_saisis['montée']['numero']} remonté" if meme else
           f"{outils_saisis['montée']['numero']} posé" if pose_seule else
           f"{outils_saisis['démontée']['numero']} → {outils_saisis['montée']['numero']}")
        + f" · compteur {compteur_txt} m"
    )
    reste = (commentaire or "").strip()
    return f"{trace} — {reste}" if reste else trace


def _en_place_machine(conn, outil_type, machine_obj, saisie_id=None):
    from app.services import outils as ref_outils

    return ref_outils.en_place(
        conn,
        machine_nom=machine_obj.get("nom") or "",
        machine_code=machine_obj.get("code") or "",
        type_cle=outil_type,
        avant_saisie_id=saisie_id,
    )


def _contexte_changement_outil(conn, outil_type, machine_obj, saisie_id=None):
    """Ce qu'il faut au poste pour compléter : la nature, le compteur machine
    et l'outil en place sur CETTE machine juste avant la saisie."""
    from app.services import outils as ref_outils

    ep = _en_place_machine(conn, outil_type, machine_obj, saisie_id)
    return {
        "outil_type": outil_type,
        "type_label": ref_outils.label_type(conn, outil_type),
        # La même référence peut-elle être remontée ? (le poste propose alors
        # « Même … » côté montée).
        "meme_reference": bool((ref_outils.get_type(conn, outil_type) or {}).get("meme_reference")),
        # Références = modèles (09/12/2026) : pas de case « Signaler HS ».
        "reference_modele": bool((ref_outils.get_type(conn, outil_type) or {}).get("reference_modele")),
        "machine": machine_obj.get("nom"),
        "dernier_metrage": (
            float(machine_obj["dernier_metrage"])
            if machine_obj.get("dernier_metrage") is not None else None
        ),
        "outil_actuel": ep["outil"],
        # Connu par les saisies : l'outil démonté est verrouillé sur celui-là
        # (13/12/2026). « Aucun » : pose seule, pas de champ démonté.
        "avant_verrouille": bool(ep["connu"] and ep["outil"]),
        "aucun_en_place": bool(ep["aucun"]),
    }


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/api/fabrication/operations")
def get_fabrication_operations(request: Request):
    """Référentiel codes opération (SQLite) — même source que Paramètres > Opérations."""
    user = get_current_user(request)
    _check_fab_access(user)
    from app.services.operations_config import categories_for_ui, load_operations_dict

    with get_db() as conn:
        ops = load_operations_dict(conn)
    return {"operations": ops, "categories": categories_for_ui()}


@router.get("/api/fabrication/machines")
def list_machines(request: Request):
    """Liste toutes les machines actives (pour le sélecteur admin)."""
    user = get_current_user(request)
    _check_fab_access(user)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, nom, code, dernier_metrage FROM machines WHERE actif=1 ORDER BY nom"
        ).fetchall()
    return {"machines": [dict(r) for r in rows],
            "vitesse_max_m_min": PROD_VITESSE_MAX_M_MIN}


@router.get("/api/fabrication/dernier-releve")
def get_dernier_releve(request: Request, machine_id: int = None):
    """Dernier relevé du compteur de la machine du poste, avec son heure :
    l'écran en tire le plafond (`_plafond_au`) au moment où il valide, sans
    le figer au chargement."""
    user = get_current_user(request)
    _check_fab_access(user)
    with get_db() as conn:
        body = {"machine_id": machine_id} if machine_id else {}
        try:
            machine = _resolve_machine(user, body, conn)
        except HTTPException:
            return {"precedent": None}
        maintenant = datetime.now(_PARIS).replace(tzinfo=None).strftime("%Y-%m-%dT%H:%M:%S")
        prec = _releve_precedent(conn, machine["nom"], maintenant)
        # Compteur lu sur l'automate (machine branchée seulement) : l'écran
        # remplit le champ, le conducteur n'a plus à le relever.
        auto = None
        try:
            from app.services import compteur_machine
            auto = compteur_machine.lire(conn, machine["nom"])
        except Exception:
            logger.exception("[fabrication] compteur machine illisible")
    if not prec:
        return {"precedent": None, "machine": machine["nom"], "compteur_machine": auto}
    return {"precedent": float(prec["ctr"]), "date_operation": prec["date_operation"],
            "machine": machine["nom"], "vitesse_max": PROD_VITESSE_MAX_M_MIN,
            "compteur_machine": auto}


@router.get("/api/fabrication/machines-du-jour")
def get_machines_du_jour(request: Request, machine_id: int = None):
    """Machines RH planifiées aujourd'hui pour l'utilisateur courant.
    Utilisé par MyProd pour afficher le switcher machine (matin C1 / aprem C2 …).
    Retourne {machines_du_jour: [...], machine_id_courant, creneau_courant, fallback_actif}.
    Si fallback_actif=True, l'utilisateur n'a aucune ligne RH aujourd'hui
    et on retombe sur users.machine_id (comportement mono-machine legacy)."""
    user = get_current_user(request)
    _check_fab_access(user)
    with get_db() as conn:
        payload = _machines_du_jour_payload(user, conn, wanted_id=machine_id)
        current_id = payload["machine_id_courant"]
        if current_id:
            m = conn.execute(
                "SELECT id, nom, code FROM machines WHERE id=?", (current_id,)
            ).fetchone()
            payload["machine_courant"] = dict(m) if m else None
        else:
            payload["machine_courant"] = None
    return payload


@router.get("/api/fabrication/fournisseurs-fsc")
def list_fournisseurs_fsc_fabrication(request: Request):
    """Fournisseurs FSC + infos guide traça (page fabrication, sans passer par /api/stock)."""
    user = get_current_user(request)
    _check_fab_access(user)
    with get_db() as conn:
        rows = conn.execute(
            """SELECT id, nom, licence, certificat, traca_photo_url, traca_explication, traca_exemple_code
               FROM fournisseurs_fsc ORDER BY nom COLLATE NOCASE ASC"""
        ).fetchall()
    return [dict(r) for r in rows]


def _produit_special(conn, dossiers) -> None:
    """Pose `produit_special` (libellé, ou None) sur chaque dossier : le
    conducteur doit savoir qu'un dossier sort de l'ordinaire. N'empêche jamais
    une lecture."""
    try:
        from app.services.planning_typologies import libelles
        noms = libelles(conn)
    except Exception:
        noms = {}
    for d in dossiers:
        if isinstance(d, dict):
            tid = d.get("typologie_id")
            d["produit_special"] = noms.get(tid) if tid is not None else None


@router.get("/api/fabrication/dossiers")
def list_dossiers(request: Request, machine_id: int = None):
    """Dossiers planning pour le picker début de production.

    Sans recherche (q vide) : uniquement statut attente ou en_cours, ordre position.
    Avec recherche (q) : même périmètre statut, filtre texte côté SQL.
    """
    user = get_current_user(request)
    _check_fab_access(user)

    q = (request.query_params.get("q") or "").strip()

    statut_sql = "pe.statut IN ('attente','en_cours')"
    order_sql = "pe.position ASC, pe.id ASC"
    params: list = []

    with get_db() as conn:
        mid = _pick_machine_id_for_read(user, machine_id, conn)
        if mid:
            where = f"pe.machine_id = ? AND {statut_sql}"
            params.append(mid)
            if q:
                like = f"%{q}%"
                where += (
                    " AND (LOWER(pe.reference) LIKE LOWER(?) OR LOWER(COALESCE(pe.client,'')) LIKE LOWER(?)"
                    " OR LOWER(COALESCE(pe.numero_of,'')) LIKE LOWER(?)"
                    " OR LOWER(COALESCE(pe.ref_produit,'')) LIKE LOWER(?)"
                    " OR LOWER(COALESCE(pe.description,'')) LIKE LOWER(?)"
                    " OR LOWER(COALESCE(pe.dos_rvgi,'')) LIKE LOWER(?))"
                )
                params.extend([like, like, like, like, like, like])
            rows = conn.execute(
                f"""SELECT pe.*, m.nom AS machine_nom, m.code AS machine_code
                    FROM planning_entries pe
                    JOIN machines m ON m.id = pe.machine_id
                    WHERE {where}
                    ORDER BY {order_sql}""",
                params,
            ).fetchall()
            machine = conn.execute(
                "SELECT * FROM machines WHERE id=?", (mid,)
            ).fetchone()
        else:
            # Admin sans machine : toutes machines, même filtre statut
            where = statut_sql
            if q:
                like = f"%{q}%"
                where += (
                    " AND (LOWER(pe.reference) LIKE LOWER(?) OR LOWER(COALESCE(pe.client,'')) LIKE LOWER(?)"
                    " OR LOWER(COALESCE(pe.numero_of,'')) LIKE LOWER(?)"
                    " OR LOWER(COALESCE(pe.ref_produit,'')) LIKE LOWER(?)"
                    " OR LOWER(COALESCE(pe.description,'')) LIKE LOWER(?)"
                    " OR LOWER(COALESCE(pe.dos_rvgi,'')) LIKE LOWER(?))"
                )
                params.extend([like, like, like, like, like, like])
            rows = conn.execute(
                f"""SELECT pe.*, m.nom AS machine_nom, m.code AS machine_code
                    FROM planning_entries pe
                    JOIN machines m ON m.id = pe.machine_id
                    WHERE {where}
                    ORDER BY m.nom ASC, {order_sql}""",
                params,
            ).fetchall()
            machine = None

        dossiers = [dict(r) for r in rows]
        _produit_special(conn, dossiers)
        return {
            "dossiers": dossiers,
            "machine": dict(machine) if machine else None,
        }


@router.get("/api/fabrication/session")
def get_session(request: Request, machine_id: int = None):
    """État de session actuel : saisies du jour, état courant, dossier actif."""
    user = get_current_user(request)
    _check_fab_access(user)

    # Opérateur : operateur_lie si défini, sinon nom de l'utilisateur
    operateur = user.get("operateur_lie") or ""
    if not operateur:
        operateur = user.get("nom") or ""

    today = _today_prefix()                          # "2026-04-16"
    today_fr = date.today().strftime("%d/%m/%Y")     # "16/04/2026"

    with get_db() as conn:
        # Résolution machine : Planning RH prioritaire, fallback fiche user.
        # Admin : machine_id (query param) fait foi.
        mid = _pick_machine_id_for_read(user, machine_id, conn)
        rh_payload = _machines_du_jour_payload(user, conn, wanted_id=machine_id)

        # Bloquer uniquement si pas d'opérateur ET pas de machine ET pas admin
        if not operateur and not mid and not is_admin(user):
            return {
                "saisies": [],
                "etat": "sans_session",
                "dossier": None,
                "last_saisie": None,
                "operateur": "",
                "machine": None,
                "machines_du_jour": rh_payload["machines_du_jour"],
                "machine_id_courant": rh_payload["machine_id_courant"],
                "creneau_courant": rh_payload["creneau_courant"],
                "fallback_actif": rh_payload["fallback_actif"],
            }

        if operateur:
            # Filtre : format ISO (YYYY-MM-DD…) OU format français (DD/MM/YYYY…)
            # Cherche soit par operateur_lie, soit par nom d'utilisateur
            rows = conn.execute(
                """SELECT * FROM production_data
                   WHERE (operateur = ? OR operateur = ?) AND (
                     date_operation LIKE ? OR date_operation LIKE ?
                   )
                   ORDER BY date_operation ASC, id ASC""",
                (operateur, user.get("nom") or operateur, today + "%", today_fr + "%"),
            ).fetchall()
        else:
            rows = []

        saisies = [dict(r) for r in rows]
        for s in saisies:
            s["kind"] = "prod"
        _enrich_saisies_client(conn, saisies)
        _enrich_saisies_outils(conn, saisies)
        # Etat et dossier actif : uniquement sur les saisies production_data
        # NON annulees. Les saisies annulees restent dans la timeline (barrees
        # cote UI) mais ne pilotent plus la machine a etats du footer.
        saisies_actives = _saisies_non_annulees(saisies)
        # Le référentiel pilote l'état : la catégorie du dernier code dit si la
        # machine produit, cale ou est arrêtée (cf. _ETAT_PAR_CATEGORIE).
        try:
            from app.services.operations_config import load_operations_dict

            _ops_ref = load_operations_dict(conn)
        except Exception:
            _ops_ref = None
        etat = _compute_etat(saisies_actives, _ops_ref)
        active_ref = _get_active_dossier(saisies_actives)
        # Mouvements stock du jour de l'operateur (EP/SP/EM/SM)
        user_email_scope = (user.get("email") or "").strip() or None
        user_id_scope = user.get("id")
        try:
            user_id_scope = int(user_id_scope) if user_id_scope is not None else None
        except (TypeError, ValueError):
            user_id_scope = None
        saisies.extend(_fetch_stock_saisies_du_jour(
            conn, today, today_fr,
            user_id=user_id_scope, user_email=user_email_scope,
            sans_destockage_auto=True,
        ))
        _enrich_saisies_client(conn, [s for s in saisies if not (s.get("client") or "").strip()])
        _merge_and_sort_timeline(saisies)

        # Récupérer le dossier actif depuis le planning
        dossier = None
        if active_ref:
            row = conn.execute(
                """SELECT pe.*, m.nom AS machine_nom, m.code AS machine_code
                   FROM planning_entries pe
                   JOIN machines m ON m.id = pe.machine_id
                   WHERE pe.reference = ?""",
                (active_ref,),
            ).fetchone()
            if row:
                dossier = dict(row)
                _produit_special(conn, [dossier])
                # Vitesse et calage du devis rattaché : le conducteur les lit
                # dans le pied de page en lançant le dossier.
                try:
                    from app.services.calage_cloture import devis_saisie
                    dossier["devis_prevu"] = devis_saisie(conn, row["id"], active_ref)
                except Exception:
                    dossier["devis_prevu"] = None
            elif _is_fictif_dossier(active_ref):
                dossier = _build_fictif_dossier_dict(active_ref, None)

        # Info machine
        machine = None
        if mid:
            m = conn.execute("SELECT * FROM machines WHERE id=?", (mid,)).fetchone()
            if m:
                machine = dict(m)

        if dossier and dossier.get("fictif") and machine:
            dossier["machine_nom"] = machine.get("nom")
            dossier["machine_code"] = machine.get("code")

        # Relais : ce que les autres conducteurs ont saisi sur ce dossier et
        # cette machine. La machine de la dernière saisie fait foi (c'est là
        # que le conducteur travaille), puis celle du planning.
        saisies_autres = []
        if active_ref:
            _mach_nom = None
            for _s in reversed(saisies_actives):
                if (_s.get("no_dossier") or "").strip() == active_ref.strip():
                    _mach_nom = (_s.get("machine") or "").strip() or None
                    break
            if not _mach_nom:
                _mach_nom = ((dossier or {}).get("machine_nom")
                             or (machine or {}).get("nom"))
            saisies_autres = _saisies_autres_conducteurs(
                conn, active_ref, _mach_nom, (operateur, user.get("nom") or ""))
            if saisies_autres:
                _enrich_saisies_client(conn, saisies_autres)

        # Mémoire produit : l'aperçu commande l'existence du bouton « Historique »
        # dans Saisieprod. `None` quand la référence n'a jamais été produite —
        # le bouton n'est alors pas rendu du tout.
        historique_produit = None
        if dossier:
            try:
                from app.services.produit_memoire import apercu_pour_dossier
                _ref_dos = (dossier.get("reference") or dossier.get("no_dossier") or "")
                _ap = apercu_pour_dossier(conn, _ref_dos)
                if _ap.get("disponible"):
                    historique_produit = _ap
            except Exception:
                historique_produit = None

        outil_a_completer = _outil_a_completer(conn, saisies_actives)

        return {
            "saisies": saisies,
            "saisies_autres": saisies_autres,
            "etat": etat,
            "outil_a_completer": outil_a_completer,
            "dossier": dossier,
            "historique_produit": historique_produit,
            "last_saisie": saisies[-1] if saisies else None,
            "operateur": operateur,
            "machine": machine,
            "machines_du_jour": rh_payload["machines_du_jour"],
            "machine_id_courant": rh_payload["machine_id_courant"],
            "creneau_courant": rh_payload["creneau_courant"],
            "fallback_actif": rh_payload["fallback_actif"],
            # Plafond machine : la page demande confirmation d'un compteur
            # qui donnerait une vitesse impossible.
            "vitesse_max_m_min": PROD_VITESSE_MAX_M_MIN,
        }


def _last_dossier_ref_today(saisies: list) -> Optional[str]:
    """Dernier dossier touche aujourd'hui (meme apres 89) — fallback pour deriver la machine."""
    last_ref = None
    for s in saisies:
        code = str(s.get("operation_code") or "").strip()
        if code in ("01", "89"):
            ref = (s.get("no_dossier") or "").strip()
            if ref:
                last_ref = ref
    return last_ref


def _machine_id_for_ref(conn, ref: Optional[str]) -> Optional[int]:
    if not ref:
        return None
    r = conn.execute(
        "SELECT machine_id FROM planning_entries WHERE reference=? LIMIT 1",
        (ref,),
    ).fetchone()
    return int(r["machine_id"]) if r and r["machine_id"] is not None else None


def _unite_vente_produit(conn, ref_produit) -> tuple:
    """Unite de vente MyStock d'une reference produit.

    Retourne (unite, connu). `connu=False` quand la reference n'existe pas
    encore dans `produits` : l'entree Z1 la creera avec l'unite par defaut.
    """
    ref = (ref_produit or "").strip().upper()
    if not ref or conn is None:
        return None, False
    try:
        row = conn.execute(
            "SELECT unite FROM produits WHERE UPPER(TRIM(reference)) = ? LIMIT 1",
            (ref,),
        ).fetchone()
    except Exception:
        return None, False
    if not row:
        return None, False
    return ((row["unite"] or "").strip() or STOCK_UNITE_VENTE_DEFAUT), True


def _with_unite_vente(d: dict, conn=None) -> dict:
    """Ajoute l'unite de vente au payload dossier (modale Entree Z1 MyStock).

    L'operateur doit savoir s'il saisit des bobines, des cartons ou des
    etiquettes : sans cette info la quantite tapee est ambigue.
    """
    unite, connu = _unite_vente_produit(conn, d.get("ref_produit"))
    d["unite_vente"] = unite
    d["produit_connu"] = connu
    d["unite_vente_defaut"] = STOCK_UNITE_VENTE_DEFAUT
    return d


def _hydrate_dossier_row(row, conn=None) -> dict:
    d = dict(row)
    d["fictif"] = False
    return _with_unite_vente(d, conn)


def _fictif_dossier_payload(ref: str, machine_nom: Optional[str] = None) -> dict:
    return {
        "no_dossier": ref,
        "client": None,
        "description": None,
        "ref_produit": None,
        "numero_of": _fictif_of_display(ref),
        "machine_nom": machine_nom,
        "statut_reel": None,
        "fictif": True,
        "unite_vente": None,
        "produit_connu": False,
        "unite_vente_defaut": STOCK_UNITE_VENTE_DEFAUT,
    }


@router.get("/api/fabrication/dossier-en-cours")
def get_dossier_en_cours(request: Request):
    """Dossier actif de l'operateur + 2 dossiers precedents terminees sur la machine.

    Utilise par MyStock (modal Entree Z1) pour pre-remplir et proposer un
    picker "Choisir un autre dossier". Reponse :

        {
          "dossier":        { ... } | null,   # dossier actif
          "precedents":     [ { ... }, ... ], # 2 max, statut_reel=reellement_termine
          "machine":        { id, nom, code } | null,
          "can_search_all": bool               # true pour admin (recherche libre)
        }

    Retrocompatible avec l'ancien front qui ne lit que `dossier`.
    """
    user = get_current_user(request)
    can_search_all = is_admin(user)

    operateur = (user.get("operateur_lie") or user.get("nom") or "").strip()
    empty = {"dossier": None, "precedents": [], "machine": None, "can_search_all": can_search_all}
    if not operateur and not can_search_all:
        return empty

    today = _today_prefix()
    today_fr = date.today().strftime("%d/%m/%Y")

    with get_db() as conn:
        saisies = []
        if operateur:
            rows = conn.execute(
                """SELECT * FROM production_data
                   WHERE (operateur = ? OR operateur = ?) AND (
                     date_operation LIKE ? OR date_operation LIKE ?
                   )
                   ORDER BY date_operation ASC, id ASC""",
                (operateur, user.get("nom") or operateur, today + "%", today_fr + "%"),
            ).fetchall()
            saisies = [dict(r) for r in rows]

        saisies = _saisies_non_annulees(saisies)
        active_ref = _get_active_dossier(saisies)
        fallback_ref = _last_dossier_ref_today(saisies) if not active_ref else None

        # Determine machine (priorite : dossier actif > dernier dossier du jour > profil)
        mid = _machine_id_for_ref(conn, active_ref) \
            or _machine_id_for_ref(conn, fallback_ref)
        if mid is None:
            try:
                emid = effective_machine_id(user)
                if emid is not None:
                    mid = int(emid)
            except (TypeError, ValueError):
                mid = None

        machine = None
        if mid is not None:
            mrow = conn.execute(
                "SELECT id, nom, code FROM machines WHERE id=?",
                (mid,),
            ).fetchone()
            if mrow:
                machine = dict(mrow)

        # Dossier actif
        dossier = None
        if active_ref:
            row = conn.execute(
                """SELECT pe.reference AS no_dossier,
                          pe.client,
                          pe.description,
                          pe.ref_produit,
                          pe.numero_of,
                          pe.statut_reel,
                          m.nom AS machine_nom
                   FROM planning_entries pe
                   LEFT JOIN machines m ON m.id = pe.machine_id
                   WHERE pe.reference = ?""",
                (active_ref,),
            ).fetchone()
            if row:
                dossier = _hydrate_dossier_row(row, conn)
            else:
                dossier = _fictif_dossier_payload(
                    active_ref,
                    machine.get("nom") if machine else None,
                )
                dossier["fictif"] = _is_fictif_dossier(active_ref)

        # 2 dossiers precedents terminees sur la meme machine (exclut le dossier actif)
        precedents = []
        if mid is not None:
            excl = active_ref or ""
            prev_rows = conn.execute(
                """SELECT pe.reference AS no_dossier,
                          pe.client,
                          pe.description,
                          pe.ref_produit,
                          pe.numero_of,
                          pe.statut_reel,
                          pe.updated_at,
                          m.nom AS machine_nom
                   FROM planning_entries pe
                   LEFT JOIN machines m ON m.id = pe.machine_id
                   WHERE pe.machine_id = ?
                     AND pe.statut_reel = 'reellement_termine'
                     AND pe.reference != ?
                   ORDER BY pe.updated_at DESC, pe.id DESC
                   LIMIT 2""",
                (mid, excl),
            ).fetchall()
            precedents = [_hydrate_dossier_row(r, conn) for r in prev_rows]

        # Mémoire produit : le bouton « Historique » de Saisieprod n'existe que
        # si la référence a déjà été produite. On renvoie donc l'aperçu, jamais
        # un objet vide « à afficher quand même » — un bouton toujours présent
        # qui ouvre « aucune donnée » perd sa crédibilité en trois ouvertures.
        historique = None
        if dossier:
            try:
                from app.services.produit_memoire import apercu_pour_dossier
                ref_dos = dossier.get("reference") or dossier.get("no_dossier") or ""
                apercu = apercu_pour_dossier(conn, ref_dos)
                if apercu.get("disponible"):
                    historique = apercu
            except Exception:
                historique = None

        return {
            "dossier": dossier,
            "precedents": precedents,
            "machine": machine,
            "can_search_all": can_search_all,
            "historique_produit": historique,
        }


@router.get("/api/fabrication/dossiers-search")
def search_dossiers(request: Request, q: str = "", limit: int = 20):
    """Recherche libre de dossiers pour la modale Z1.

    Reserve aux admins (direction, administration, superadmin). Cherche sur
    reference, client, description, numero_of ; renvoie les plus recents.
    """
    user = get_current_user(request)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Recherche libre reservee a l'administration")

    q = (q or "").strip()
    if len(q) < 2:
        return {"dossiers": []}

    try:
        limit = max(1, min(50, int(limit)))
    except (TypeError, ValueError):
        limit = 20

    pat = f"%{q}%"
    with get_db() as conn:
        rows = conn.execute(
            """SELECT pe.reference    AS no_dossier,
                      pe.client,
                      pe.description,
                      pe.ref_produit,
                      pe.numero_of,
                      pe.statut_reel,
                      pe.updated_at,
                      m.nom           AS machine_nom
               FROM planning_entries pe
               LEFT JOIN machines m ON m.id = pe.machine_id
               WHERE pe.reference   LIKE ?
                  OR pe.client      LIKE ?
                  OR pe.description LIKE ?
                  OR pe.numero_of   LIKE ?
               ORDER BY pe.updated_at DESC, pe.id DESC
               LIMIT ?""",
            (pat, pat, pat, pat, limit),
        ).fetchall()
        return {"dossiers": [_hydrate_dossier_row(r, conn) for r in rows]}


# Meme piege que la memoire produit : « 1068/0002 - Reliquat 2 » place dans le
# chemin est redecode avant le routage, la route ne correspond plus et la fiche
# dossier repond 404 sur la moitie des dossiers. Le numero passe donc aussi en
# parametre de requete ; la route en chemin reste servie pour les appels deja
# en vol et les dossiers sans slash.
@router.get("/api/fabrication/dossier-stats")
def get_dossier_stats_q(request: Request, no_dossier: str = ""):
    """Statistiques d'un dossier — variante ou le numero est un parametre."""
    return get_dossier_stats(no_dossier, request)


@router.get("/api/fabrication/dossier/{no_dossier}/stats")
def get_dossier_stats(no_dossier: str, request: Request):
    """Statistiques d'un dossier de production pour la fiche dossier.

    Agrege : entrees Z1 (qte / palettes utilisees) + matieres scannees.
    Lecture seule, accessible a fabrication et admin (vue interne).
    """
    user = get_current_user(request)
    _check_fab_access(user)

    no_dossier = (no_dossier or "").strip()
    if not no_dossier:
        raise HTTPException(status_code=400, detail="no_dossier requis")

    with get_db() as conn:
        # Entrees Z1 liees au dossier (mouvements_stock.no_dossier renseigne)
        z1_rows = conn.execute(
            """SELECT ms.id              AS mouvement_id,
                      ms.emplacement,
                      ms.type_mouvement,
                      ms.quantite,
                      ms.created_at,
                      ms.created_by_name,
                      p.reference        AS produit_reference,
                      p.designation      AS produit_designation,
                      p.unite            AS produit_unite
               FROM mouvements_stock ms
               JOIN produits p ON p.id = ms.produit_id
               WHERE ms.no_dossier = ?
               ORDER BY ms.created_at ASC, ms.id ASC""",
            (no_dossier,),
        ).fetchall()
        z1_mouvements = [dict(r) for r in z1_rows]
        z1_mvt_ids = [r["mouvement_id"] for r in z1_mouvements]

        # Total PF entre en Z1 pour ce dossier (entree uniquement, agrege par produit)
        pf_totals = [
            r for r in z1_mouvements
            if (r.get("emplacement") or "").upper() == "Z1"
            and (r.get("type_mouvement") or "") == "entree"
        ]

        # Palettes utilisees (jointes via mouvement_palettes -> matieres_premieres)
        palettes_agg: list[dict] = []
        if z1_mvt_ids:
            placeholders = ",".join("?" * len(z1_mvt_ids))
            pal_rows = conn.execute(
                f"""SELECT mp.matiere_id,
                           mat.reference   AS palette_reference,
                           mat.designation AS palette_designation,
                           mat.is_europe,
                           SUM(mp.nombre) AS nombre_total
                    FROM mouvement_palettes mp
                    JOIN mouvements_stock ms ON ms.id = mp.mouvement_id
                    JOIN matieres_premieres mat ON mat.id = mp.matiere_id
                    WHERE mp.mouvement_id IN ({placeholders})
                      AND ms.type_mouvement = 'entree'
                    GROUP BY mp.matiere_id, mat.reference, mat.designation, mat.is_europe
                    ORDER BY mat.is_europe DESC, mat.reference""",
                z1_mvt_ids,
            ).fetchall()
            palettes_agg = [dict(r) for r in pal_rows]

        # Matieres premieres scannees pour ce dossier (table existante fab_matieres_utilisees)
        mp_rows = conn.execute(
            """SELECT fmu.id,
                      fmu.code_barre,
                      fmu.scanned_at,
                      fmu.operateur,
                      fmu.machine_nom,
                      sr.fournisseur     AS fournisseur,
                      sr.certificat_fsc  AS certificat_fsc
               FROM fab_matieres_utilisees fmu
               LEFT JOIN stock_receptions sr
                 ON sr.id = (
                   SELECT i.reception_id
                   FROM stock_reception_items i
                   WHERE trim(i.code_barre) = trim(fmu.code_barre)
                   ORDER BY i.scanned_at DESC, i.id DESC
                   LIMIT 1
                 )
               WHERE fmu.no_dossier = ?
               ORDER BY fmu.scanned_at ASC, fmu.id ASC""",
            (no_dossier,),
        ).fetchall()
        mp_scannees = [dict(r) for r in mp_rows]

    return {
        "no_dossier": no_dossier,
        "z1_mouvements": z1_mouvements,
        "pf_totaux": pf_totals,
        "palettes": palettes_agg,
        "mp_scannees": mp_scannees,
        "nb_z1_entrees": sum(1 for r in pf_totals),
        "nb_palettes_total": sum(int(p.get("nombre_total") or 0) for p in palettes_agg),
        "nb_mp_scans": len(mp_scannees),
    }


@router.get("/api/fabrication/saisies-jour")
def list_saisies_jour_all(request: Request):
    """Vue admin (lecture seule) : toutes les saisies du jour, triées par machine puis heure."""
    user = get_current_user(request)
    _check_fab_access(user)
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Accès réservé à l'administration")

    today = _today_prefix()
    today_fr = date.today().strftime("%d/%m/%Y")
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT
              pd.*,
              COALESCE(u.nom, pd.operateur) AS operateur_nom
            FROM production_data pd
            LEFT JOIN users u
              ON (
                trim(lower(u.operateur_lie)) = trim(lower(pd.operateur))
                OR trim(lower(u.nom)) = trim(lower(pd.operateur))
              )
            WHERE (date_operation LIKE ? OR date_operation LIKE ?)
            ORDER BY trim(COALESCE(pd.machine,'')) COLLATE NOCASE ASC,
                     pd.date_operation ASC, pd.id ASC
            """,
            (today + "%", today_fr + "%"),
        ).fetchall()
        saisies = [dict(r) for r in rows]
        for s in saisies:
            s["kind"] = "prod"
        _enrich_saisies_client(conn, saisies)
        # Mouvements stock EP/SP/EM/SM du jour, tous operateurs
        saisies.extend(_fetch_stock_saisies_du_jour(conn, today, today_fr))
        _enrich_saisies_client(conn, [s for s in saisies if not (s.get("client") or "").strip()])
        _merge_and_sort_timeline(saisies)
    return {"saisies": saisies}


@router.post("/api/fabrication/saisie")
async def create_saisie(request: Request):
    """Crée une saisie de production. Autorisé pour le rôle Fabrication."""
    user = get_current_user(request)
    _check_fab_access(user)

    body = await request.json()

    op_str = (body.get("operation") or "").strip()
    if not op_str:
        raise HTTPException(status_code=400, detail="Opération manquante")

    seuil_franchi = None

    cl = classify_operation(op_str)

    # Opérateur : operateur_lie si défini, sinon nom de l'utilisateur
    # machine_id : préférence compte utilisateur (impersonation-aware)
    mid = effective_machine_id(user)
    
    operateur = user.get("operateur_lie") or ""
    if is_admin(user) and body.get("operateur"):
        operateur = str(body["operateur"]).strip()
    # Si pas d'opérateur_lié, utiliser le nom de l'utilisateur
    if not operateur:
        operateur = user.get("nom") or ""
    if not operateur:
        raise HTTPException(
            status_code=400,
            detail="Compte utilisateur sans nom — contacter un administrateur",
        )

    date_op = _resolve_date_operation(body.get("date_operation"))

    no_dossier  = (body.get("no_dossier")   or "").strip() or None
    client      = (body.get("client")       or "").strip() or None
    designation = (body.get("designation")  or "").strip() or None
    commentaire = (body.get("commentaire")  or "").strip() or None

    dossier_fictif = bool(body.get("dossier_fictif"))
    numero_of_fictif = (
        (body.get("numero_of_fictif") or body.get("numero_of") or "").strip()
    )
    if dossier_fictif:
        no_dossier = _normalize_fictif_no_dossier(numero_of_fictif or no_dossier or "")
        designation = designation or "Dossier hors planning"
    elif no_dossier and _is_fictif_dossier(no_dossier):
        no_dossier = _normalize_fictif_no_dossier(no_dossier)
        designation = designation or "Dossier hors planning"

    # fin_dossier : booléen transmis par la saisie Fin de production
    # True  → dossier réellement terminé (statut_reel = reellement_termine)
    # False → production entamée mais non clôturée (statut_reel = reellement_en_saisie)
    fin_dossier_flag = bool(body.get("fin_dossier", False))

    # Métrages : début → metrage_prevu, fin → metrage_reel
    metrage_debut  = body.get("metrage_debut")
    metrage_fin    = body.get("metrage_fin")
    qte_etiquettes = body.get("qte_etiquettes")

    # Changement d'outil (plaque, contre-partie, magnétique, cliché…) : relevé
    # du compteur au moment de la pose, outil démonté et outil monté. Le
    # compteur a sa propre colonne — metrage_prevu / metrage_reel veulent dire
    # « compteur au début / à la fin du dossier » partout ailleurs, et la
    # rentabilité les lit sans filtrer sur le code.
    metrage_compteur = body.get("metrage_compteur")
    outil_avant_id   = body.get("outil_avant_id")
    outil_apres_id   = body.get("outil_apres_id")

    def to_float(v):
        try:
            return float(str(v).replace(",", ".")) if v not in (None, "", "null") else None
        except Exception:
            return None

    def to_int(v):
        try:
            return int(v) if v not in (None, "", "null") else None
        except (TypeError, ValueError):
            return None

    m_debut = to_float(metrage_debut)
    m_fin   = to_float(metrage_fin)
    m_etiq  = to_float(qte_etiquettes)
    m_ctr   = to_float(metrage_compteur)
    o_avant = to_int(outil_avant_id)
    o_apres = to_int(outil_apres_id)

    with get_db() as conn:
        # ── Résolution machine (obligatoire pour toute saisie) ────────────────
        machine_obj = _resolve_machine(user, body, conn)
        machine_name = machine_obj["nom"]
        machine_id_resolved = machine_obj["id"]
        dernier_metrage = machine_obj.get("dernier_metrage")  # peut être None

        # v2.2.89 — Garde-fou : refuser UNIQUEMENT la saisie 03 (Production) ou
        # 88 (Reprise) si une alerte maintenance bloquante est due. Les autres
        # codes (calage, arrêt, pause…) passent normalement — l'opérateur doit
        # pouvoir enchaîner des calages sans être bloqué à chaque saisie.
        try:
            if cl["code"] in ("03", "88"):
                from app.routers.settings import _check_blocking_alert_due
                _blocking = _check_blocking_alert_due(conn, user, machine_name)
                if _blocking:
                    # v2.3.5 : inclure les alertes dans le detail — le front les
                    # affiche directement sans avoir à re-fetch un endpoint.
                    raise HTTPException(
                        status_code=423,
                        detail={
                            "message": "Une alerte maintenance bloquante est due sur cette machine. Valide-la avant de saisir Production.",
                            "alerts": _blocking,
                        },
                    )
        except HTTPException:
            raise
        except Exception:
            pass  # ne jamais bloquer la saisie sur une erreur du check

        # ── Validations métrages ──────────────────────────────────────────────
        if cl["code"] == "01":
            # Le compteur de depart n'est pas un champ de confort : la matiere
            # consommee et la vitesse du dossier se calculent par difference
            # avec le releve de fin. Le serveur ne validait ce metrage que s'il
            # arrivait, et l'ecran laissait passer un champ vide : un dossier
            # demarre sans releve sortait sans longueur, sans vitesse, et ne
            # pesait rien dans Besoins matieres. Aucune sortie de secours ici —
            # un compteur illisible se traite avec la maintenance, pas en
            # demarrant un dossier aveugle.
            if m_debut is None:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Relevé du compteur machine requis pour démarrer — sans "
                        "métrage de début, ni la vitesse ni la matière consommée "
                        "du dossier ne peuvent être calculées."
                    ),
                )
            if m_debut < 0:
                raise HTTPException(status_code=400, detail="Métrage invalide.")
            # Début dossier : métrage début >= dernier_metrage machine
            if dernier_metrage is not None and m_debut < dernier_metrage:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Métrage invalide : le compteur machine était à {int(dernier_metrage):,} m "
                        f"lors de la dernière saisie. "
                        f"La valeur saisie ({int(m_debut):,} m) ne peut pas être inférieure."
                    ).replace(",", " "),
                )

        if cl["code"] == "89" and m_fin is not None:
            # Fin dossier : métrage fin >= dernier_metrage machine
            if dernier_metrage is not None and m_fin < dernier_metrage:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Métrage invalide : le compteur machine était à {int(dernier_metrage):,} m "
                        f"lors de la dernière saisie. "
                        f"La valeur saisie ({int(m_fin):,} m) ne peut pas être inférieure."
                    ).replace(",", " "),
                )

            # Fin dossier : métrage fin >= métrage début du même dossier
            if no_dossier:
                mn, mc, mc2 = _machine_sql_match_params(machine_name, machine_obj.get("code") or "")
                debut_row = conn.execute(
                    """SELECT COALESCE(metrage_total_debut, metrage_prevu) AS ctr_debut
                       FROM production_data
                       WHERE trim(no_dossier) = trim(?) AND operation_code = '01'
                         AND COALESCE(est_annule, 0) = 0
                         AND (trim(machine) = trim(?) OR (trim(?) != '' AND trim(machine) = trim(?)))
                         AND COALESCE(metrage_total_debut, metrage_prevu) IS NOT NULL
                       ORDER BY date_operation ASC, id ASC LIMIT 1""",
                    (no_dossier, mn, mc, mc2),
                ).fetchone()
                if debut_row and debut_row["ctr_debut"] is not None:
                    m_debut_ref = float(debut_row["ctr_debut"])
                    if m_fin < m_debut_ref:
                        raise HTTPException(
                            status_code=400,
                            detail=(
                                f"Métrage invalide : le compteur en fin ({int(m_fin):,} m) "
                                f"ne peut pas être inférieur au compteur en début de dossier "
                                f"({int(m_debut_ref):,} m)."
                            ).replace(",", " "),
                        )

        # ── Calage déclaré à la clôture ───────────────────────────────────────
        # Les trois heures du dossier de prod papier. Validées AVANT l'insertion :
        # une déclaration incohérente renvoie l'opérateur à l'écran sans avoir
        # clôturé. L'heure de fin de prod devient celle de la saisie de clôture.
        calage_declare = None
        fin_prod_mesure = date_op
        fin_prod_motif = None
        if cl["code"] == "89" and fin_dossier_flag and no_dossier:
            from app.services import calage_cloture
            try:
                calage_declare = calage_cloture.lire_declaration(body.get("calage"))
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
            if calage_declare:
                heure, fin_prod_motif = calage_cloture.heure_fin_prod(
                    conn, no_dossier, machine_name, calage_declare,
                    datetime.now(_PARIS).replace(tzinfo=None),
                )
                if heure:
                    date_op = heure

        # Compteur hors de portée de la machine depuis le relevé précédent :
        # même refus qu'au changement d'outil et en correction.
        if cl["code"] == "01":
            _refuser_au_dela(_plafond_au(conn, machine_name, date_op), m_debut)
        elif cl["code"] == "89":
            _refuser_au_dela(_plafond_au(conn, machine_name, date_op), m_fin)

        # ── Changement d'outil ────────────────────────────────────────────────
        # Le code porte-t-il une nature d'outil ? La réponse vit dans le
        # référentiel (Paramètres › Opérations), jamais dans une liste de codes
        # écrite ici : ajouter « 91 - Changement Anilox » ne doit pas demander
        # une release.
        #
        # La saisie N'ATTEND PAS le formulaire. Un changement d'outil dure
        # plusieurs minutes et le conducteur cherche ses numéros pendant ce
        # temps-là : si l'heure ne partait qu'à la validation, elle serait
        # fausse de tout le temps de la recherche. On enregistre donc au clic,
        # on renvoie de quoi ouvrir le formulaire, et « Annuler » supprime la
        # ligne (DELETE .../changement-outil).
        from app.services import outils as ref_outils

        outil_type = ref_outils.codes_par_type(conn).get(cl["code"])
        outil_a_completer = bool(outil_type)
        if outil_type:
            fourni = (m_ctr is not None or o_avant is not None or o_apres is not None)
            if fourni:
                # Un appelant qui donne une des trois informations les donne
                # toutes : une saisie à moitié renseignée serait pire que rien.
                commentaire = _valider_changement_outil(
                    conn, outil_type=outil_type, m_ctr=m_ctr,
                    o_avant=o_avant, o_apres=o_apres,
                    dernier_metrage=dernier_metrage, commentaire=commentaire,
                    en_place=_en_place_machine(conn, outil_type, machine_obj),
                )
                outil_a_completer = False
        else:
            # Un code sans nature d'outil ne porte ni compteur ni outil : une
            # valeur qui traîne dans le corps de requête ne doit pas s'écrire.
            m_ctr = None
            o_avant = None
            o_apres = None

        # ── Insertion ─────────────────────────────────────────────────────────
        row_dict = {
            "operateur": operateur,
            "date_operation": date_op,
            "operation": op_str,
            "no_dossier": no_dossier,
            "machine": machine_name,
        }

        cursor = conn.execute(
            """INSERT INTO production_data
               (import_id, operateur, date_operation, operation, operation_code,
                operation_severity, operation_category, machine, no_dossier, client,
                designation, quantite_a_traiter, quantite_traitee, service,
                metrage_prevu, metrage_reel,
                metrage_total_debut, metrage_total_fin,
                metrage_compteur, outil_avant_id, outil_apres_id,
                commentaire, data, est_manuel, modifie_par, modifie_le, modifie_note)
               VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,NULL,NULL,?)""",
            (
                operateur, date_op,
                op_str, cl["code"], cl["severity"], cl["category"],
                machine_name, no_dossier, client, designation,
                0,
                m_etiq or 0,
                "fabrication",
                m_debut,          # metrage_prevu  (backward compat)
                m_fin,            # metrage_reel   (backward compat)
                m_debut,          # metrage_total_debut
                m_fin,            # metrage_total_fin
                m_ctr,            # metrage_compteur (changement d'outil)
                o_avant,          # outil_avant_id
                o_apres,          # outil_apres_id
                commentaire,
                json.dumps(row_dict, default=str),
                "Saisie opérateur fabrication",
            ),
        )
        conn.commit()
        new_id = cursor.lastrowid

        # ── Lien saisie → créneau du planning (voir lien_saisie_planning) ─────
        # Posé AVANT la synchro planning ci-dessous : un « Début de production »
        # se rattache au créneau en attente qu'il va passer en cours.
        try:
            from app.services.lien_saisie_planning import rattacher
            rattacher(conn, new_id)
            conn.commit()
        except Exception:
            logger.exception("[fabrication] rattachement planning non posé")

        # ── Début de production : l'outil confirmé (plaque…) ─────────────────
        # Seul l'écran « Démarrer un dossier » envoie `outils_demarrage`. Jamais
        # bloquant : le dossier démarre même si l'outil ne s'enregistre pas.
        outils_confirmes = []
        if cl["code"] == "01" and body.get("outils_demarrage"):
            try:
                from app.services import outils_demarrage
                outils_confirmes = outils_demarrage.enregistrer(
                    conn, saisie_id=new_id, choix=body.get("outils_demarrage"),
                    machine=machine_name, no_dossier=no_dossier,
                    date_operation=date_op, cree_par=operateur,
                    machine_id=machine_id_resolved,
                )
                if outils_confirmes:
                    phrase = outils_demarrage.trace(conn, outils_confirmes)
                    commentaire = f"{phrase} — {commentaire}" if commentaire else phrase
                    conn.execute(
                        "UPDATE production_data SET commentaire=? WHERE id=?",
                        (commentaire, new_id),
                    )
                conn.commit()
            except Exception:
                conn.rollback()
                outils_confirmes = []
                logger.exception("[fabrication] outil confirmé au démarrage non enregistré")

        # ── Aucun code matière scanné : la raison, attachée à la saisie ───────
        # Écrite après l'INSERT plutôt que dedans : la colonne n'est renseignée
        # que sur une fin de production, et l'ajouter à un INSERT qui sert cinq
        # autres codes ferait porter à tous une question qui n'est posée qu'ici.
        motif_absence = (body.get("matiere_absente_motif") or "").strip()
        if cl["code"] == "89" and motif_absence:
            try:
                conn.execute(
                    "UPDATE production_data SET matiere_absente_motif=? WHERE id=?",
                    (motif_absence[:500], new_id),
                )
                conn.commit()
            except Exception:
                # Base pas encore migrée : la saisie de l'opérateur passe quand
                # même. Perdre la raison est regrettable, refuser la fin de
                # production parce qu'une colonne manque ne l'est pas moins.
                logger.exception("[fabrication] motif d'absence de matière non enregistré")

        # ── Fin de production : le dossier est-il clôturé ? ──────────────────
        # « Dossier terminé » ou « À reprendre plus tard » : le choix pilote le
        # planning et la mémoire produit, et doit rester lisible après coup —
        # la liste des Saisies de MyProd marque les vraies fins de dossier.
        if cl["code"] == "89":
            try:
                conn.execute(
                    "UPDATE production_data SET fin_dossier=? WHERE id=?",
                    (1 if fin_dossier_flag else 0, new_id),
                )
                conn.commit()
            except Exception:
                logger.exception("[fabrication] fin_dossier non enregistré")

        # ── Calage déclaré : corriger les saisies, garder la déclaration ──────
        # Best-effort : la clôture est enregistrée, une erreur ici ne la défait
        # pas. Ce qui n'a pas pu être appliqué est dit dans la réponse.
        calage_resultat = None
        if calage_declare:
            try:
                calage_resultat = calage_cloture.appliquer(
                    conn, no_dossier=no_dossier, machine=machine_name,
                    declare=calage_declare, saisie_cloture_id=new_id,
                    fin_prod_mesure=fin_prod_mesure, fin_prod_motif=fin_prod_motif,
                    auteur=operateur,
                    signalement=(body.get("calage") or {}).get("signalement"),
                    maintenant=datetime.now(_PARIS).replace(tzinfo=None),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                logger.exception("[fabrication] calage déclaré non enregistré")

        # Écarts de saisie (signalement, heures non reportées, dossier fictif) :
        # la pastille MyProd s'allume maintenant, pas au passage des 30 minutes.
        if calage_declare or (no_dossier and no_dossier.startswith("FICTIF:")):
            try:
                from app.services import coherence
                coherence.rafraichir_saisies(conn)
            except Exception:
                logger.exception("[fabrication] écarts de saisie non rafraîchis")

        # ── Début de production : les bobines restées montées ────────────────
        # Seul l'écran « Démarrer un dossier » envoie `bobines_montees` : une
        # saisie 01 venue d'ailleurs (reprise après coup, import) ne dit rien
        # de ce qui est sur la machine MAINTENANT et ne doit rien hériter.
        bobines_heritees = None
        if cl["code"] == "01" and no_dossier and isinstance(body.get("bobines_montees"), dict):
            bobines_heritees = _reprendre_bobines_en_place(
                conn, machine_id_resolved, machine_name, no_dossier, operateur,
                body["bobines_montees"])

        # ── Mise à jour dernier_metrage machine ───────────────────────────────
        new_metrage = None
        if cl["code"] == "01" and m_debut is not None:
            new_metrage = m_debut
        elif cl["code"] == "89" and m_fin is not None:
            new_metrage = m_fin
        elif m_ctr is not None:
            # Changement d'outil : le relevé est un compteur machine au même
            # titre que les deux autres. Le laisser de côté ferait redescendre
            # le compteur au prochain début de dossier.
            new_metrage = m_ctr

        if new_metrage is not None:
            conn.execute(
                "UPDATE machines SET dernier_metrage=? WHERE id=?",
                (new_metrage, machine_id_resolved),
            )
            conn.commit()

        # ── Sync planning depuis saisie réelle (source de vérité prioritaire) ─
        if no_dossier and cl["code"] in ("01", "89"):
            try:
                pe_row = conn.execute(
                    """SELECT id, statut_reel, statut, duree_heures, planned_start, planned_end,
                              planned_end_manual
                       FROM planning_entries
                       WHERE machine_id = ? AND statut != 'termine'
                         AND (trim(reference) = trim(?) OR trim(COALESCE(numero_of,'')) = trim(?))
                       ORDER BY position ASC LIMIT 1""",
                    (machine_id_resolved, no_dossier, no_dossier),
                ).fetchone()
                if pe_row:
                    pe_id        = pe_row["id"]
                    current_reel = pe_row["statut_reel"] or "reellement_en_attente"
                    duree_h      = float(pe_row["duree_heures"] or 0)
                    manual_end   = int(pe_row["planned_end_manual"] or 0) == 1
                    now_iso      = datetime.now().isoformat()

                    if cl["code"] == "01" and current_reel != "reellement_termine":
                        conn.execute(
                            """UPDATE planning_entries SET statut='termine', statut_force=1,
                                   updated_at=?
                               WHERE machine_id=? AND statut='en_cours' AND id != ?""",
                            (now_iso, machine_id_resolved, pe_id),
                        )
                        mcode = str(machine_obj.get("code") or "")
                        start_iso = (
                            _first_01_date_iso_for_dossier_on_machine(
                                conn, no_dossier, machine_name, mcode
                            )
                            or date_op
                        )
                        dt_start = datetime.fromisoformat(start_iso)
                        if manual_end:
                            conn.execute(
                                """UPDATE planning_entries
                                   SET statut_reel   = 'reellement_en_saisie',
                                       statut        = 'en_cours',
                                       statut_force  = 1,
                                       planned_start = ?,
                                       updated_at    = ?
                                   WHERE id = ?""",
                                (start_iso, now_iso, pe_id),
                            )
                        else:
                            dt_end_new = _planned_end_iso_for_machine(
                                conn, machine_id_resolved, start_iso, duree_h
                            )
                            if not dt_end_new:
                                dt_end_new = (dt_start + timedelta(hours=duree_h)).strftime(
                                    "%Y-%m-%dT%H:%M:%S"
                                )
                            conn.execute(
                                """UPDATE planning_entries
                                   SET statut_reel   = 'reellement_en_saisie',
                                       statut        = 'en_cours',
                                       statut_force  = 1,
                                       planned_start = ?,
                                       planned_end   = ?,
                                       updated_at    = ?
                                   WHERE id = ?""",
                                (start_iso, dt_end_new, now_iso, pe_id),
                            )
                        conn.commit()

                    elif cl["code"] == "89":
                        if fin_dossier_flag:
                            elapsed = 0.0
                            try:
                                debut_iso = _first_01_date_iso_for_dossier_on_machine(
                                    conn,
                                    no_dossier,
                                    machine_name,
                                    str(machine_obj.get("code") or ""),
                                )
                                if debut_iso:
                                    dt_s = datetime.fromisoformat(debut_iso)
                                    dt_e = datetime.fromisoformat(date_op)
                                    elapsed = round((dt_e - dt_s).total_seconds() / 3600, 2)
                            except Exception:
                                pass

                            if elapsed > 0:
                                conn.execute(
                                    """UPDATE planning_entries
                                       SET statut_reel  = 'reellement_termine',
                                           statut       = 'termine',
                                           statut_force = 1,
                                           planned_end  = ?,
                                           duree_heures = ?,
                                           updated_at   = ?
                                       WHERE id = ?""",
                                    (date_op, elapsed, now_iso, pe_id),
                                )
                            else:
                                conn.execute(
                                    """UPDATE planning_entries
                                       SET statut_reel  = 'reellement_termine',
                                           statut       = 'termine',
                                           statut_force = 1,
                                           planned_end  = ?,
                                           updated_at   = ?
                                       WHERE id = ?""",
                                    (date_op, now_iso, pe_id),
                                )
                            conn.commit()

                            # Fin de production = fin de consommation : le
                            # dossier sort du stock maintenant, pas le jour où
                            # quelqu'un y repense. Best-effort de bout en bout
                            # — une saisie de production ne tombe jamais parce
                            # que le stock n'a pas pu suivre.
                            try:
                                from app.routers.besoins_matieres import destocker_a_la_cloture
                                verdict = destocker_a_la_cloture(conn, pe_id, user)
                                if verdict is not None:
                                    conn.commit()
                                    if verdict.get("etat") == "bloque":
                                        logger.info(
                                            "destockage cloture %s : non fait — %s",
                                            pe_id, verdict.get("motif"),
                                        )
                            except Exception as e:
                                logger.warning("destockage cloture %s : %s", pe_id, e)

                        else:
                            if current_reel == "reellement_en_attente":
                                conn.execute(
                                    """UPDATE planning_entries SET statut='attente', statut_force=0,
                                           planned_start=NULL, planned_end=NULL, updated_at=?
                                       WHERE machine_id=? AND statut='en_cours' AND id != ?""",
                                    (now_iso, machine_id_resolved, pe_id),
                                )
                                mcode = str(machine_obj.get("code") or "")
                                start_iso = (
                                    _first_01_date_iso_for_dossier_on_machine(
                                        conn, no_dossier, machine_name, mcode
                                    )
                                    or date_op
                                )
                                dt_start = datetime.fromisoformat(start_iso)
                                if manual_end:
                                    conn.execute(
                                        """UPDATE planning_entries
                                           SET statut_reel   = 'reellement_en_saisie',
                                               statut        = 'en_cours',
                                               statut_force  = 1,
                                               planned_start = ?,
                                               updated_at    = ?
                                           WHERE id = ?""",
                                        (start_iso, now_iso, pe_id),
                                    )
                                else:
                                    dt_end_new = _planned_end_iso_for_machine(
                                        conn, machine_id_resolved, start_iso, duree_h
                                    )
                                    if not dt_end_new:
                                        dt_end_new = (
                                            dt_start + timedelta(hours=duree_h)
                                        ).strftime("%Y-%m-%dT%H:%M:%S")
                                    conn.execute(
                                        """UPDATE planning_entries
                                           SET statut_reel   = 'reellement_en_saisie',
                                               statut        = 'en_cours',
                                               statut_force  = 1,
                                               planned_start = ?,
                                               planned_end   = ?,
                                               updated_at    = ?
                                           WHERE id = ?""",
                                        (start_iso, dt_end_new, now_iso, pe_id),
                                    )
                                conn.commit()

            except Exception:
                pass  # Ne jamais bloquer la saisie opérateur

        # ── Étiquettes : impression automatique (MyTools, règles par machine) ─
        # Fil séparé : la saisie ne l'attend pas et n'échoue jamais à cause de
        # lui. Un échec est consigné au journal d'impression (app/services/etiq_auto.py).
        try:
            from app.services.etiq_auto import apres_saisie
            apres_saisie(machine_id=machine_id_resolved, machine_nom=machine_name, code=cl["code"],
                         fin_dossier=fin_dossier_flag, no_dossier=no_dossier, operateur=operateur,
                         email=user.get("email"), saisie_id=new_id, quantite=m_etiq, metrage=m_fin,
                         client=client or "", designation=designation or "")
        except Exception:
            pass  # Ne jamais bloquer la saisie opérateur

        # ── Mémoire produit : figer la série à la clôture réelle ─────────────
        # Une production terminée devient une ligne d'historique rattachée à la
        # référence produit, consultable la prochaine fois qu'elle repasse.
        # Best-effort : une erreur ici ne doit jamais faire échouer la saisie
        # de l'opérateur — c'est un service, pas un contrôle.
        if cl["code"] == "89" and fin_dossier_flag and no_dossier:
            # L'info prod exigee a la cloture s'ecrit AVANT la serie : elle est
            # la reponse a « qu'est-ce qu'il faut savoir la prochaine fois ? »,
            # et la serie figee la restitue ensuite sur sa carte.
            # Un texte vide n'ecrase pas une info deja saisie en Tracabilite :
            # l'operateur qui n'a rien a ajouter ne doit pas effacer ce qu'un
            # autre a note avant lui.
            info_prod_saisie = (body.get("info_prod") or "").strip()
            if info_prod_saisie:
                try:
                    from app.services.produit_memoire import enregistrer_info_prod
                    enregistrer_info_prod(conn, no_dossier, info_prod_saisie, operateur)
                except Exception:
                    pass
            try:
                from app.services.produit_memoire import materialiser_serie
                materialiser_serie(conn, no_dossier, cloture_par=operateur)
            except Exception:
                pass

        # v2.2.83 — Fermeture auto des alertes périodiques : seuls 03 (Production)
        # et 88 (Reprise production) maintiennent le chrono actif. 01 (Début prod)
        # ne compte plus comme "production active" — comme demandé par Eugène.
        try:
            if cl["code"] not in ("03", "88") or fin_dossier_flag:
                from app.routers.settings import _auto_ack_periodic_alerts_on_arret
                # v2.3.31 : on passe l'id de la saisie qu'on vient d'insérer
                # pour que _is_periodic_alert_due puisse évaluer l'état de
                # la machine "avant" cette saisie (sinon la saisie non-prod
                # fausse le calcul et l'alerte est vue comme non-due).
                _auto_ack_periodic_alerts_on_arret(
                    conn, user, machine_name, no_dossier or "",
                    cl["code"], cl.get("label") or "", op_str,
                    exclude_saisie_id=new_id,
                )
        except Exception:
            pass  # ne jamais bloquer la saisie opérateur

        # ── Seuils d'arret : la repetition qui cesse d'etre de la routine ───
        # Un arret ne demande rien. Au-dela d'un seuil — repetition, duree, ou
        # nature de l'arret — la ligne part au rapport de prod, et une
        # explication n'est exigee que si le champ commentaire est vide.
        # Deux evaluations : la saisie qu'on vient d'ecrire (permanent,
        # repetition), puis l'arret que cette saisie vient de refermer, dont
        # la duree n'etait pas connue avant (arret long, duree cumulee).
        # Best-effort : un seuil n'est pas un controle, il ne bloque jamais.
        try:
            from app.services.arret_seuils import (
                evaluer_saisie as _seuil_evaluer,
                cloturer_precedent as _seuil_cloturer,
            )
            # Les deux evaluations tournent toujours : elles portent sur deux
            # lignes differentes (l'arret referme et celui qu'on vient d'ecrire).
            # Les court-circuiter ferait sauter un compteur en silence.
            seuil_precedent = _seuil_cloturer(conn, new_id)
            seuil_courant = _seuil_evaluer(conn, new_id)
            # A l'ecran, une seule question : celle qui attend une reponse.
            candidats = [c for c in (seuil_precedent, seuil_courant) if c]
            seuil_franchi = next(
                (c for c in candidats if c.get("explication_exigee")),
                candidats[0] if candidats else None,
            )
            if candidats:
                conn.commit()
        except Exception:
            seuil_franchi = None

        # ── Journée courte : le départ demande un motif ──────────────────
        # Une journée plus courte que SANITY_JOURNEE_MIN_H n'est pas une
        # erreur en soi (rendez-vous, demi-journée, renfort). Le score de
        # qualité de saisie ne la pénalise que si le motif manque : on le
        # demande ici, au moment où l'opérateur est encore devant l'écran.
        # Jamais bloquant, et l'arrêt en attente d'explication passe avant.
        if (
            cl["code"] == "87"
            and not commentaire
            and not (seuil_franchi and seuil_franchi.get("explication_exigee"))
        ):
            try:
                from config import SANITY_JOURNEE_MIN_H
                dt_dep = parse_datetime(date_op)
                arr = conn.execute(
                    """SELECT date_operation FROM production_data
                       WHERE operateur = ? AND operation_code = '86'
                         AND date_operation <= ? AND id <> ?
                       ORDER BY date_operation DESC, id DESC LIMIT 1""",
                    (operateur, date_op, new_id),
                ).fetchone()
                dt_arr = parse_datetime(arr["date_operation"]) if arr else None
                if dt_arr and dt_dep:
                    # un 87 entre ce 86 et maintenant : ce 86 appartient à une
                    # journée déjà fermée, on ne mesure rien
                    deja_ferme = conn.execute(
                        """SELECT 1 FROM production_data
                           WHERE operateur = ? AND operation_code = '87'
                             AND date_operation > ? AND date_operation <= ?
                             AND id <> ? LIMIT 1""",
                        (operateur, arr["date_operation"], date_op, new_id),
                    ).fetchone()
                    duree_h = (dt_dep - dt_arr).total_seconds() / 3600.0
                    if not deja_ferme and 0 <= duree_h < min(SANITY_JOURNEE_MIN_H, 16):
                        m = int(round(duree_h * 60))
                        seuil_franchi = {
                            "saisie_id": new_id,
                            "regle": "journee_courte",
                            "operation": op_str,
                            "operation_code": "87",
                            "explication_exigee": True,
                            "message": (
                                f"Journée de {m // 60} h {m % 60:02d}, moins de "
                                f"{SANITY_JOURNEE_MIN_H:g} h. Indiquez le motif du départ."
                            ),
                        }
            except Exception:
                pass

        row = conn.execute(
            "SELECT * FROM production_data WHERE id=?", (new_id,)
        ).fetchone()

        # « Production » qui ferme un calage : on propose de relever le
        # compteur. La différence avec le relevé du début donne la gâche de
        # calage, que rien d'autre ne mesure. Facultatif — la saisie est déjà
        # partie, le relevé se complète par PUT .../compteur-fin-calage.
        compteur_calage = None
        if cl["code"] == "03":
            try:
                prec = conn.execute(
                    """SELECT operation_category FROM production_data
                        WHERE id <> ? AND COALESCE(est_annule, 0) = 0
                          AND trim(machine) = trim(?)
                          AND (date_operation < ? OR (date_operation = ? AND id < ?))
                        ORDER BY date_operation DESC, id DESC LIMIT 1""",
                    (new_id, machine_name, date_op, date_op, new_id),
                ).fetchone()
                if prec and str(prec["operation_category"] or "").lower() == "calage":
                    compteur_calage = {
                        "saisie_id": new_id,
                        "dernier_metrage": (
                            float(dernier_metrage) if dernier_metrage is not None else None
                        ),
                    }
            except Exception:
                logger.exception("[fabrication] contrôle fin de calage indisponible")

        # Changement d'outil non renseigné : le poste doit ouvrir le formulaire
        # sur la ligne qui vient de partir. On lui donne tout d'un coup —
        # nature, compteur machine, outil en place — pour qu'il n'ait pas à
        # rappeler un second endpoint avant d'afficher quoi que ce soit.
        contexte_outil = None
        if outil_a_completer:
            try:
                contexte_outil = _contexte_changement_outil(
                    conn, outil_type, machine_obj, new_id
                )
                contexte_outil["saisie_id"] = new_id
                contexte_outil["plafond"] = _plafond_releve(conn, new_id)
            except Exception:
                logger.exception("[fabrication] contexte de changement d'outil indisponible")

    log_action(
        user=user,
        action="CREATE",
        module="fabrication",
        objet=f"Saisie {cl['code']} · {no_dossier or '—'} · {machine_name}",
        detail={"duree_heures": None, "metrage_reel": m_fin, "metrage_prevu": m_debut},
        ip=request.client.host if request.client else None,
    )
    reponse = {"success": True, "id": new_id, "saisie": dict(row)}
    if seuil_franchi and seuil_franchi.get("explication_exigee"):
        reponse["explication_requise"] = seuil_franchi
    if bobines_heritees is not None:
        reponse["bobines_heritees"] = bobines_heritees
    if contexte_outil:
        reponse["outil_requis"] = contexte_outil
    if outils_confirmes:
        reponse["outils_demarrage"] = outils_confirmes
    if compteur_calage:
        reponse["compteur_fin_calage"] = compteur_calage
    if calage_resultat:
        reponse["calage"] = calage_resultat
    return reponse


def _reprendre_bobines_en_place(conn, machine_id, machine_nom, no_dossier, operateur, choix):
    """Rattache au dossier qui démarre les bobines gardées sur la machine.

    `choix` vient de la carte « Matières en place » : `{"retirer": [ids]}`, les
    montages décochés. Tout le reste est repris (voir
    `bobines_montees.reprendre`).

    Le contrôle FSC s'applique aux bobines héritées comme à un scan : une
    glassine non certifiée gardée d'un dossier à l'autre fait baisser la
    revendication du dossier FSC, qu'on l'ait rescannée ou non. Les alertes
    sont rendues à l'écran, qui demande la raison comme au scan.

    Sous SAVEPOINT et best-effort : le démarrage du dossier est déjà écrit, un
    échec ici ne doit pas le défaire.
    """
    try:
        conn.execute("SAVEPOINT reprise_bobines")
    except Exception:
        return None
    try:
        res = bobines_montees.reprendre(
            conn, machine_id, no_dossier, retirer=(choix or {}).get("retirer") or [],
            par=operateur, machine_nom=machine_nom)
        alertes = []
        entry = conn.execute(
            "SELECT fsc_requis, fsc_type_requis FROM planning_entries WHERE reference=? LIMIT 1",
            (no_dossier,),
        ).fetchone()
        dossier_type = (entry["fsc_type_requis"] or "").strip() if entry and entry["fsc_requis"] else ""
        if dossier_type:
            label = _fsc_type_label(dossier_type)
            for b in res["rattachees"]:
                if not _check_fsc_compatibility(dossier_type, _bobine_fsc_type_for_matiere(conn, b["id"])):
                    alertes.append({"id": b["id"], "code_barre": b["code_barre"]})
            if alertes:
                res["alerte_fsc_message"] = (
                    "Bobine%s reprise%s sans revendication %s démontrée : %s. Le dossier %s exige %s."
                    % ("s" if len(alertes) > 1 else "", "s" if len(alertes) > 1 else "", label,
                       ", ".join(a["code_barre"] for a in alertes), no_dossier, label))
        res["alertes_fsc"] = alertes
        conn.execute("RELEASE SAVEPOINT reprise_bobines")
        conn.commit()
        return res
    except Exception:
        logger.warning("Reprise des bobines en place ignorée", exc_info=True)
        try:
            conn.execute("ROLLBACK TO SAVEPOINT reprise_bobines")
            conn.execute("RELEASE SAVEPOINT reprise_bobines")
        except Exception:
            pass
        return None


# ─── Annulation d'un dossier de production ────────────────────────────────────

@router.get("/api/fabrication/annulation-contexte")
def annulation_contexte(request: Request, machine_id: int = None):
    """Peut-on annuler le dossier en cours ? (aperçu affiché dans la modal)

    Renvoie le dossier actif, le nombre de saisies qui seraient neutralisées,
    le compteur machine relevé au début du cycle et le dernier compteur connu
    (pour pré-remplir et borner la saisie du métrage). Aucune écriture.
    """
    user = get_current_user(request)
    _check_fab_access(user)

    operateur = user.get("operateur_lie") or user.get("nom") or ""
    with get_db() as conn:
        ctx = _build_annulation_contexte(conn, user, operateur, machine_id)
    return {
        "annulable": ctx["annulable"],
        "raison": ctx["raison"],
        "no_dossier": ctx["no_dossier"],
        "client": ctx["client"],
        "designation": ctx["designation"],
        "machine": ctx["machine_nom"],
        "nb_saisies": len(ctx["rows"]),
        "nb_production": ctx["nb_production"],
        "debut": ctx["debut_iso"],
        "metrage_debut": ctx["metrage_debut"],
        "dernier_metrage": ctx["dernier_metrage"],
    }


def _build_annulation_contexte(conn, user: dict, operateur: str, machine_id) -> dict:
    """Contexte partagé entre l'aperçu (GET) et l'annulation (POST).

    Le « cycle » annulable = toutes les saisies du dossier actif sur la machine
    courante, depuis le dernier « Début de production » (01), hors pointage
    personnel (86/87) et hors traces d'annulation (90).

    Pas de double annulation possible : une fois la trace 90 posée, le dossier
    n'est plus « actif » (`_get_active_dossier` ferme sur 89 comme sur 90) et
    on sort plus haut sur « Aucun dossier en cours ».
    """
    out = {
        "annulable": False,
        "raison": "",
        "no_dossier": None,
        "client": None,
        "designation": None,
        "machine_nom": None,
        "machine_id": None,
        "machine_code": "",
        "rows": [],
        "debut_iso": None,
        "planning_entry": None,
        # Metrage : compteur machine au debut du cycle annule, et dernier
        # compteur connu de la machine (borne basse de la saisie operateur).
        "metrage_debut": None,
        "dernier_metrage": None,
        "nb_production": 0,
    }

    today = _today_prefix()
    today_fr = date.today().strftime("%d/%m/%Y")

    if not operateur:
        out["raison"] = "Compte sans opérateur lié — annulation impossible"
        return out

    rows_today = conn.execute(
        """SELECT * FROM production_data
           WHERE (operateur = ? OR operateur = ?) AND (
             date_operation LIKE ? OR date_operation LIKE ?
           )
           ORDER BY date_operation ASC, id ASC""",
        (operateur, user.get("nom") or operateur, today + "%", today_fr + "%"),
    ).fetchall()
    saisies = _saisies_non_annulees([dict(r) for r in rows_today])

    active_ref = _get_active_dossier(saisies)
    if not active_ref:
        out["raison"] = "Aucun dossier en cours"
        return out
    out["no_dossier"] = active_ref

    mid = _pick_machine_id_for_read(user, machine_id, conn)
    if mid is None:
        mid = _machine_id_for_ref(conn, active_ref)
    machine_row = None
    if mid is not None:
        machine_row = conn.execute(
            "SELECT id, nom, code, dernier_metrage FROM machines WHERE id=?", (mid,)
        ).fetchone()
    if not machine_row:
        out["raison"] = "Machine introuvable — annulation impossible"
        return out
    out["machine_id"] = int(machine_row["id"])
    out["machine_nom"] = machine_row["nom"]
    out["machine_code"] = (machine_row["code"] or "").strip()
    try:
        out["dernier_metrage"] = (
            float(machine_row["dernier_metrage"])
            if machine_row["dernier_metrage"] is not None else None
        )
    except (TypeError, ValueError):
        out["dernier_metrage"] = None

    # Debut du cycle courant : dernier 01 de ce dossier sur la machine. Le
    # filtre est_annule ne sert plus qu'aux bases pas encore migrees (il
    # n'est plus pose depuis le 07/09/2026) ; c'est la trace 90 qui ferme.
    mn, mc, mc2 = _machine_sql_match_params(out["machine_nom"], out["machine_code"])
    debut_row = conn.execute(
        """SELECT MAX(date_operation) AS dt FROM production_data
           WHERE trim(no_dossier) = trim(?)
             AND operation_code = '01'
             AND COALESCE(est_annule, 0) = 0
             AND (trim(machine) = trim(?) OR (trim(?) != '' AND trim(machine) = trim(?)))""",
        (active_ref, mn, mc, mc2),
    ).fetchone()
    debut_iso = str(debut_row["dt"]).strip() if debut_row and debut_row["dt"] else None
    if not debut_iso:
        out["raison"] = "Début de production introuvable pour ce dossier"
        return out
    out["debut_iso"] = debut_iso

    # Compteur machine releve au « Début de production » de ce cycle. C'est la
    # borne basse du metrage de fin, et la reference du metrage consomme.
    ctr_row = conn.execute(
        """SELECT COALESCE(metrage_total_debut, metrage_prevu) AS ctr
           FROM production_data
           WHERE trim(no_dossier) = trim(?)
             AND operation_code = '01'
             AND COALESCE(est_annule, 0) = 0
             AND date_operation = ?
             AND COALESCE(metrage_total_debut, metrage_prevu) IS NOT NULL
             AND (trim(machine) = trim(?) OR (trim(?) != '' AND trim(machine) = trim(?)))
           ORDER BY id DESC LIMIT 1""",
        (active_ref, debut_iso, mn, mc, mc2),
    ).fetchone()
    if ctr_row and ctr_row["ctr"] is not None:
        try:
            out["metrage_debut"] = float(ctr_row["ctr"])
        except (TypeError, ValueError):
            out["metrage_debut"] = None

    placeholders = ",".join("?" * len(_CODES_HORS_ANNULATION))
    cycle = conn.execute(
        f"""SELECT id, operation_code, operation, client, designation, date_operation
            FROM production_data
            WHERE trim(no_dossier) = trim(?)
              AND COALESCE(est_annule, 0) = 0
              AND date_operation >= ?
              AND operation_code NOT IN ({placeholders})
              AND (trim(machine) = trim(?) OR (trim(?) != '' AND trim(machine) = trim(?)))
            ORDER BY date_operation ASC, id ASC""",
        (active_ref, debut_iso, *_CODES_HORS_ANNULATION, mn, mc, mc2),
    ).fetchall()
    out["rows"] = [dict(r) for r in cycle]

    for r in out["rows"]:
        if not out["client"] and (r["client"] or "").strip():
            out["client"] = r["client"]
        if not out["designation"] and (r["designation"] or "").strip():
            out["designation"] = r["designation"]

    if not out["rows"]:
        out["raison"] = "Aucune saisie à annuler pour ce dossier"
        return out

    # L'annulation reste possible a tout moment du cycle (calage, production,
    # arret...) : un manque de matiere ou de mandrins peut survenir en pleine
    # production. On compte simplement les saisies de production reelle pour
    # avertir l'operateur avant de confirmer.
    out["nb_production"] = len([
        r for r in out["rows"]
        if str(r["operation_code"] or "").strip() in _CODES_PRODUCTION_REELLE
    ])

    out["planning_entry"] = conn.execute(
        """SELECT id, statut, statut_reel, annule_count
           FROM planning_entries
           WHERE machine_id = ? AND statut != 'termine'
             AND (trim(reference) = trim(?) OR trim(COALESCE(numero_of,'')) = trim(?))
           ORDER BY position ASC LIMIT 1""",
        (out["machine_id"], active_ref, active_ref),
    ).fetchone()

    out["annulable"] = True
    return out


@router.post("/api/fabrication/annuler-dossier")
async def annuler_dossier(request: Request):
    """Annule le dossier en cours, à n'importe quel stade du cycle.

    Les saisies du cycle (01 + calages, production, arrêts, appro…) ne sont PAS
    neutralisées : elles gardent `est_annule=0` et comptent partout comme
    n'importe quelle saisie. Elles reçoivent seulement `annule_le/par/motif`,
    qui trace le cycle sans rien retirer aux chiffres.

    Pourquoi (07/09/2026). Le cycle annulé garde son métrage — la trace 90
    porte les compteurs début et fin — et ses entrées Z1. Poser `est_annule=1`
    sur les saisies retirait leur DURÉE de toutes les lectures dossier
    (rentabilité, mémoire produit, point de production) sans retirer ce
    métrage : la vitesse d'un dossier annulé se calculait donc sur un métrage
    complet et un temps amputé. Cas réel : 9932376-377, 46 668 m rapportés à
    272 min au lieu de 571 → 171 m/min contre 82 réels. Le temps passé et la
    matière engagée sont réels : seule la livraison du dossier n'a pas eu lieu,
    et c'est le planning qui le dit.

    L'opérateur relève le compteur machine comme pour une fin de production.
    La trace « 90 - Annulation dossier » porte le compteur de début du cycle et
    ce compteur de fin : le métrage consommé reste mesurable, et la session
    apparaît dans les KPI marquée comme annulée.

    Le dossier repart ensuite en « attente » au planning, avec le motif.
    """
    user = get_current_user(request)
    _check_fab_access(user)

    body = await request.json()
    motif = (body.get("motif") or body.get("commentaire") or "").strip()
    if len(motif) < 5:
        raise HTTPException(
            status_code=400,
            detail="Motif d'annulation requis — 5 caractères minimum.",
        )
    if len(motif) > 500:
        motif = motif[:500]

    machine_id_param = body.get("machine_id")
    try:
        machine_id_param = int(machine_id_param) if machine_id_param is not None else None
    except (TypeError, ValueError):
        machine_id_param = None

    def _to_float(v):
        try:
            return float(str(v).replace(",", ".")) if v not in (None, "", "null") else None
        except (TypeError, ValueError):
            return None

    m_fin = _to_float(body.get("metrage_fin"))

    operateur = user.get("operateur_lie") or user.get("nom") or ""
    date_op = _resolve_date_operation(body.get("date_operation"))
    now_iso = datetime.now().isoformat()

    with get_db() as conn:
        ctx = _build_annulation_contexte(conn, user, operateur, machine_id_param)
        if not ctx["annulable"]:
            raise HTTPException(
                status_code=409,
                detail=ctx["raison"] or "Annulation impossible",
            )

        ref = ctx["no_dossier"]
        attendu = (body.get("no_dossier") or "").strip()
        if attendu and attendu != ref:
            raise HTTPException(
                status_code=409,
                detail=f"Le dossier en cours a changé ({ref}) — rechargez la page.",
            )

        # ── Métrage : mêmes garde-fous que la saisie « Fin de production » ──
        m_debut = ctx["metrage_debut"]
        dernier = ctx["dernier_metrage"]
        if m_fin is None and (m_debut is not None or dernier is not None):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Relevé du compteur machine requis — la matière consommée "
                    "avant l'annulation doit être enregistrée."
                ),
            )
        if m_fin is not None:
            if m_fin < 0:
                raise HTTPException(status_code=400, detail="Métrage invalide.")
            if dernier is not None and m_fin < dernier:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Métrage invalide : le compteur était à "
                        f"{int(dernier):,} m — valeur saisie trop petite."
                    ).replace(",", " "),
                )
            if m_debut is not None and m_fin < m_debut:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Métrage fin ({int(m_fin):,} m) inférieur au début de "
                        f"production ({int(m_debut):,} m)."
                    ).replace(",", " "),
                )

        ids = [int(r["id"]) for r in ctx["rows"]]
        placeholders = ",".join("?" * len(ids))
        # `est_annule` n'est volontairement pas pose : voir la docstring. On
        # marque le cycle (qui, quand, pourquoi) sans retirer ses minutes aux
        # lectures, sinon le metrage du cycle reste et son temps disparait.
        conn.execute(
            f"""UPDATE production_data
                   SET annule_le = ?,
                       annule_par = ?,
                       annule_motif = ?
                 WHERE id IN ({placeholders})""",
            (now_iso, operateur, motif, *ids),
        )

        # Trace visible dans la timeline opérateur et dans MyProd > Saisies.
        cl = classify_operation(f"{_CODE_ANNULATION} - Annulation dossier")
        metrage_consomme = (
            max(0.0, m_fin - m_debut)
            if (m_fin is not None and m_debut is not None) else None
        )
        trace_dict = {
            "no_dossier": ref,
            "motif": motif,
            "saisies_annulees": ids,
            "machine": ctx["machine_nom"],
            "metrage_debut": m_debut,
            "metrage_fin": m_fin,
            "metrage_consomme": metrage_consomme,
            "nb_saisies_production": ctx["nb_production"],
        }
        cur = conn.execute(
            """INSERT INTO production_data
                 (import_id, operateur, date_operation, operation, operation_code,
                  operation_severity, operation_category, service, machine, no_dossier,
                  client, designation, quantite_a_traiter, quantite_traitee,
                  metrage_prevu, metrage_reel, metrage_total_debut, metrage_total_fin,
                  commentaire, data, est_manuel, modifie_par, modifie_le, modifie_note,
                  est_annule, annule_le, annule_par, annule_motif)
               VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,0,0,?,?,?,?,?,?,0,NULL,NULL,?,0,?,?,?)""",
            (
                operateur, date_op,
                f"{_CODE_ANNULATION} - Annulation dossier", _CODE_ANNULATION,
                cl["severity"], cl["category"],
                "fabrication", ctx["machine_nom"], ref,
                ctx["client"], ctx["designation"],
                m_debut,          # metrage_prevu       (compat historique)
                m_fin,            # metrage_reel        (compat historique)
                m_debut,          # metrage_total_debut
                m_fin,            # metrage_total_fin
                f"Dossier annulé — {motif}",
                json.dumps(trace_dict, default=str),
                "Annulation dossier opérateur",
                now_iso, operateur, motif,
            ),
        )
        trace_id = cur.lastrowid
        try:
            from app.services.lien_saisie_planning import rattacher
            rattacher(conn, trace_id)
        except Exception:
            pass

        # Compteur machine : l'annulation fait foi comme une fin de production.
        if m_fin is not None and ctx["machine_id"] is not None:
            conn.execute(
                "UPDATE machines SET dernier_metrage=? WHERE id=?",
                (m_fin, ctx["machine_id"]),
            )

        # ── Retour du dossier au planning, en attente, avec le motif ──────────
        pe = ctx["planning_entry"]
        pe_id = None
        if pe:
            pe_id = int(pe["id"])
            conn.execute(
                """UPDATE planning_entries
                      SET statut             = 'attente',
                          statut_force       = 0,
                          statut_reel        = 'reellement_en_attente',
                          planned_start      = NULL,
                          planned_end        = NULL,
                          planned_end_manual = 0,
                          annule_count       = COALESCE(annule_count, 0) + 1,
                          annule_motif       = ?,
                          annule_par         = ?,
                          annule_le          = ?,
                          a_placer           = 1,
                          annulation_a_revoir = 1,
                          updated_at         = ?
                    WHERE id = ?""",
                (motif, operateur, now_iso, now_iso, pe_id),
            )
        conn.commit()

        if pe_id is not None:
            try:
                from app.routers.planning import _invalidate_attente_plans
                _invalidate_attente_plans(conn, ctx["machine_id"])
                conn.commit()
            except Exception:
                pass  # replanification best-effort, ne bloque jamais l'annulation

    log_action(
        user=user,
        action="UPDATE",
        module="fabrication",
        objet=f"Annulation dossier {ref} · {ctx['machine_nom']}",
        detail={
            "motif": motif,
            "saisies_annulees": len(ids),
            "metrage_debut": m_debut,
            "metrage_fin": m_fin,
            "metrage_consomme": metrage_consomme,
            "planning_entry_id": pe_id,
        },
        ip=request.client.host if request.client else None,
    )

    return {
        "success": True,
        "no_dossier": ref,
        "saisies_annulees": len(ids),
        "metrage_consomme": metrage_consomme,
        "trace_id": trace_id,
        "planning_entry_id": pe_id,
    }


# ─── Traçabilité matières ─────────────────────────────────────────────────────

# Claim exigé sur le dossier → claims de bobine qui le satisfont.
# Lecture : la clé est l'EXIGENCE, la valeur l'ensemble des matières
# acceptables. Un claim plus strict satisfait toujours un claim plus large
# (du FSC 100% passe partout), l'inverse jamais.
#
# `fsc_mix_credit` a été ajouté comme EXIGENCE : il était présent en valeur
# (une bobine Mix Credit satisfaisait une exigence Mix) mais absent en clé,
# donc un dossier exigeant du Mix Credit n'acceptait aucune bobine — le
# rapport de traçabilité l'aurait déclaré non conforme à 100%. Le cas ne se
# produisait pas tant que le type n'était pas sélectionnable ; il le devient.
FSC_CLAIM_HIERARCHY = {
    "fsc_100": {"fsc_100"},
    "fsc_mix": {"fsc_100", "fsc_mix_credit", "fsc_mix"},
    "fsc_mix_credit": {"fsc_100", "fsc_mix_credit"},
    "fsc_recycled": {"fsc_100", "fsc_recycled"},
}

# Libellés : source unique dans config.py (FSC_CLAIM_LABELS), plus de copie
# locale — celle-ci avait déjà divergé (fsc_mix_credit manquant).
_FSC_TYPE_LABELS = dict(FSC_CLAIM_LABELS)


def _fsc_type_label(fsc_type: str) -> str:
    t = (fsc_type or "").strip()
    return _FSC_TYPE_LABELS.get(t, t.replace("_", " ").upper() if t else "FSC")


def _check_fsc_compatibility(dossier_fsc_type: str, bobine_fsc_type: str | None) -> bool:
    """True si la bobine est compatible avec le type FSC requis sur le dossier."""
    if not bobine_fsc_type or bobine_fsc_type == "non_fsc":
        return False
    allowed = FSC_CLAIM_HIERARCHY.get((dossier_fsc_type or "").strip(), set())
    return bobine_fsc_type in allowed


def _bobine_fsc_type_for_matiere(conn, matiere_id: int) -> str:
    row = conn.execute(
        """SELECT COALESCE(sr.fsc_type_claim, 'non_fsc') AS bobine_fsc_type
           FROM fab_matieres_utilisees fmu
           LEFT JOIN stock_receptions sr ON sr.id = fmu.reception_id
           WHERE fmu.id=?""",
        (matiere_id,),
    ).fetchone()
    return (row["bobine_fsc_type"] if row else None) or "non_fsc"


def _fetch_matiere_row(conn, matiere_id: int) -> dict | None:
    row = conn.execute(
        """SELECT
             fmu.*,
             sr.id AS reception_id_found,
             COALESCE(sr.fournisseur, fmu.fournisseur_manual) AS fournisseur,
             COALESCE(sr.certificat_fsc, fmu.certificat_fsc_manual) AS certificat_fsc,
             ff.licence AS fournisseur_licence,
             (SELECT h.no_dossier FROM fab_matieres_utilisees h WHERE h.id = fmu.herite_de_id) AS herite_de_dossier,
             CASE
               WHEN sr.id IS NOT NULL THEN 'reception'
               WHEN fmu.fournisseur_manual IS NOT NULL THEN 'manual'
               ELSE NULL
             END AS liaison_mode_resolved
           FROM fab_matieres_utilisees fmu
           LEFT JOIN stock_receptions sr
             ON sr.id = (
               SELECT i.reception_id
               FROM stock_reception_items i
               WHERE trim(i.code_barre) = trim(fmu.code_barre)
               ORDER BY i.scanned_at DESC, i.id DESC
               LIMIT 1
             )
           LEFT JOIN fournisseurs_fsc ff
             ON ff.nom = COALESCE(sr.fournisseur, fmu.fournisseur_manual)
           WHERE fmu.id=?""",
        (matiere_id,),
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    if d.get("reception_id_found"):
        d["reception_id"] = d.get("reception_id_found")
        d["liaison_mode"] = "reception"
    else:
        d["liaison_mode"] = d.get("liaison_mode_resolved") or d.get("liaison_mode")
    d.pop("reception_id_found", None)
    d.pop("liaison_mode_resolved", None)
    return d


@router.get("/api/fabrication/matieres")
def list_matieres(request: Request, machine_id: int = None, no_dossier: str = None):
    """Retourne les matières scannées : pour une machine (session du jour) ou un dossier."""
    user = get_current_user(request)
    _check_fab_access(user)

    # Opérateur : operateur_lie si défini, sinon nom de l'utilisateur
    operateur = user.get("operateur_lie") or ""
    if not operateur:
        operateur = user.get("nom") or ""

    with get_db() as conn:
        mid = _pick_machine_id_for_read(user, machine_id, conn)
        select_sql = """
            SELECT
              fmu.*,
              sr.id AS reception_id_found,
              COALESCE(sr.fournisseur, fmu.fournisseur_manual) AS fournisseur,
              COALESCE(sr.certificat_fsc, fmu.certificat_fsc_manual) AS certificat_fsc,
              sr.fsc_type_claim AS fsc_type_claim,
              ff.id AS fournisseur_id,
              ff.licence AS fournisseur_licence,
              (SELECT h.no_dossier FROM fab_matieres_utilisees h WHERE h.id = fmu.herite_de_id) AS herite_de_dossier,
              CASE
                WHEN sr.id IS NOT NULL THEN 'reception'
                WHEN fmu.fournisseur_manual IS NOT NULL THEN 'manual'
                ELSE NULL
              END AS liaison_mode_resolved
            FROM fab_matieres_utilisees fmu
            LEFT JOIN stock_receptions sr
              ON sr.id = (
                SELECT i.reception_id
                FROM stock_reception_items i
                WHERE trim(i.code_barre) = trim(fmu.code_barre)
                ORDER BY i.scanned_at DESC, i.id DESC
                LIMIT 1
              )
            LEFT JOIN fournisseurs_fsc ff
              ON ff.nom = COALESCE(sr.fournisseur, fmu.fournisseur_manual)
        """
        if no_dossier:
            rows = conn.execute(
                select_sql + """
                   WHERE fmu.no_dossier = ?
                   ORDER BY fmu.scanned_at ASC""",
                (no_dossier,),
            ).fetchall()
        elif mid:
            today = _today_prefix()
            today_fr = date.today().strftime("%d/%m/%Y")
            rows = conn.execute(
                select_sql + """
                   WHERE fmu.machine_id = ? AND (fmu.scanned_at LIKE ? OR fmu.scanned_at LIKE ?)
                   ORDER BY fmu.scanned_at ASC""",
                (mid, today + "%", today_fr + "%"),
            ).fetchall()
        else:
            rows = []

    matieres = []
    for r in rows:
        d = dict(r)
        # Normalise: si une réception est trouvée, elle prime sur une éventuelle liaison manuelle
        if d.get("reception_id_found"):
            d["reception_id"] = d.get("reception_id_found")
            d["liaison_mode"] = "reception"
        else:
            d["liaison_mode"] = d.get("liaison_mode_resolved") or d.get("liaison_mode")
        d.pop("reception_id_found", None)
        d.pop("liaison_mode_resolved", None)
        matieres.append(d)
    return {"matieres": matieres}


@router.get("/api/fabrication/tracabilite/{no_dossier:path}")
def get_tracabilite_dossier(no_dossier: str, request: Request):
    """Rapport de traçabilité FSC complet pour un dossier.

    `:path` parce qu'une référence porte souvent un « / » (« 9932128/L1-3 »,
    « Stock 1153/0005 ») : encodé en %2F par le front, il est décodé avant le
    routage et la route sans `:path` répondait « Not Found »."""
    user = get_current_user(request)
    _check_fab_access(user)

    ref = (no_dossier or "").strip()
    if not ref:
        raise HTTPException(status_code=400, detail="Référence dossier manquante")

    with get_db() as conn:
        entry = conn.execute(
            """SELECT pe.reference, pe.client, pe.description, pe.statut, pe.machine_id,
                      pe.fsc_requis, pe.fsc_type_requis, pe.date_livraison, pe.numero_of,
                      m.nom AS machine_nom
               FROM planning_entries pe
               LEFT JOIN machines m ON m.id = pe.machine_id
               WHERE pe.reference=? LIMIT 1""",
            (ref,),
        ).fetchone()

        rows = conn.execute(
            """SELECT
                 fmu.id, fmu.code_barre, fmu.scanned_at, fmu.operateur,
                 fmu.machine_nom, fmu.liaison_mode,
                 fmu.fsc_warning, fmu.fsc_warning_note,
                 (SELECT h.no_dossier FROM fab_matieres_utilisees h WHERE h.id = fmu.herite_de_id) AS herite_de_dossier,
                 COALESCE(sr.fournisseur, fmu.fournisseur_manual) AS fournisseur,
                 COALESCE(sr.certificat_fsc, fmu.certificat_fsc_manual) AS certificat_fsc,
                 COALESCE(sr.fsc_type_claim, NULL) AS fsc_type_claim,
                 sr.id AS reception_id,
                 sr.created_at AS reception_date,
                 ff.id AS fournisseur_id,
                 ff.licence AS fournisseur_licence,
                 ff.certificat AS fournisseur_certificat
               FROM fab_matieres_utilisees fmu
               LEFT JOIN stock_receptions sr ON sr.id = (
                   SELECT i.reception_id FROM stock_reception_items i
                   WHERE trim(i.code_barre) = trim(fmu.code_barre)
                   ORDER BY i.scanned_at DESC, i.id DESC
                   LIMIT 1
               )
               LEFT JOIN fournisseurs_fsc ff
                 ON ff.id = sr.fournisseur_id
                 OR (sr.fournisseur_id IS NULL
                     AND ff.nom = COALESCE(sr.fournisseur, fmu.fournisseur_manual))
               WHERE fmu.no_dossier = ?
               ORDER BY fmu.scanned_at ASC""",
            (ref,),
        ).fetchall()

    fsc_requis = int(entry["fsc_requis"]) if entry and entry["fsc_requis"] else 0
    fsc_type_requis = (entry["fsc_type_requis"] if entry else None) or ""

    bobines = []
    nb_conformes = 0
    for r in rows:
        d = dict(r)
        # Libellé lisible (« FSC Mix Credit »), pas le code (« fsc_mix_credit »).
        d["fsc_claim_label"] = (_fsc_type_label(d["fsc_type_claim"])
                                if d.get("fsc_type_claim") else None)
        if fsc_requis:
            bobine_claim = d.get("fsc_type_claim")
            conforme = _check_fsc_compatibility(fsc_type_requis, bobine_claim)
            d["fsc_conforme"] = conforme
            if conforme:
                nb_conformes += 1
        else:
            d["fsc_conforme"] = None
        bobines.append(d)

    nb_total = len(bobines)

    # Ce que l'opérateur a répondu quand il a clôturé sans avoir scanné le
    # moindre code. Sans cette remontée, le rapport présente un dossier vide
    # sans dire si c'est un oubli ou un poste qui ne consomme pas de matière.
    # Definition unique, partagee avec le traceur (app/routers/traca.py) : le
    # rapport et le traceur ne peuvent pas diverger sur ce que l'operateur a
    # repondu. Import local : traca.py importe deja ce module.
    motifs_absence = []
    try:
        from app.routers.traca import motifs_absence_matiere
        with get_db() as conn2:
            motifs_absence = motifs_absence_matiere(conn2, ref)
    except Exception:
        # Colonne absente (base pas encore migrée) : le rapport reste lisible.
        motifs_absence = []
    with get_db() as conn3:
        non_rattachees = bobines_montees.non_rattachees(conn3, ref)

    if fsc_requis and nb_total > 0:
        statut_global = "conforme" if nb_conformes == nb_total else "non_conforme"
    elif fsc_requis and nb_total == 0:
        statut_global = "en_attente"
    else:
        statut_global = "non_applicable"

    dossier_out = dict(entry) if entry else {"reference": ref}
    if not entry and _is_fictif_dossier(ref):
        dossier_out = _build_fictif_dossier_dict(ref, None)

    # ── Parcours aval : ce que le rapport ne montrait pas ────────────────
    #
    # Le rapport s'arrêtait aux bobines scannées. Or « traçabilité FSC » veut
    # dire chaîne de contrôle COMPLÈTE : d'où vient la matière ET où est
    # parti le produit. Un rapport qui s'arrête à la consommation matière ne
    # démontre que la moitié de ce qu'un auditeur demande.
    #
    # On réutilise les fonctions du traceur (app/routers/traca.py) plutôt que
    # de réécrire les requêtes : une seule définition de la chaîne dans
    # l'application, et le rapport ne peut pas diverger du traceur.
    #
    # Import local et non en tête de module : traca.py importe déjà
    # fabrication.py (pour FSC_CLAIM_HIERARCHY), un import croisé au
    # chargement casserait le démarrage.
    #
    # Échec silencieux assumé : si le parcours aval n'est pas calculable, le
    # rapport de conformité matière — qui est la partie exigible en atelier —
    # doit continuer à sortir.
    parcours: dict = {"lots": [], "mouvements": [], "expeditions": [], "ruptures": []}
    try:
        from app.routers.traca import (
            _lots_du_dossier,
            _mouvements_des_lots,
            _expeditions_du_dossier,
        )

        ref_canon = (dossier_out.get("reference") or ref or "").strip()
        with get_db() as conn:
            lots = _lots_du_dossier(conn, ref_canon)
            parcours["lots"] = lots
            parcours["mouvements"] = _mouvements_des_lots(
                conn, [l["id"] for l in lots], ref_canon
            )
            parcours["expeditions"] = _expeditions_du_dossier(conn, ref_canon)
    except Exception:
        parcours["indisponible"] = True

    # Ruptures : ce que la chaîne ne démontre PAS. Affiché en tête du rapport
    # plutôt qu'en note de bas de page — une chaîne incomplète présentée comme
    # complète vaut moins qu'une absence de chaîne.
    if fsc_requis:
        if nb_total == 0:
            parcours["ruptures"].append(
                "Aucune bobine tracée : l'origine de la matière n'est pas démontrable."
            )
        elif nb_conformes < nb_total:
            parcours["ruptures"].append(
                f"{nb_total - nb_conformes} bobine(s) ne satisfont pas le claim exigé."
            )
        if not parcours["lots"]:
            parcours["ruptures"].append(
                "Aucun lot de produit fini rattaché — entrée en stock Z1 non faite, "
                "ou antérieure au suivi."
            )
        elif not parcours["expeditions"]:
            parcours["ruptures"].append(
                "Aucune expédition rattachée : la chaîne s'arrête au stock."
            )

    return {
        "dossier": dossier_out,
        "bobines": bobines,
        "parcours": parcours,
        "motifs_absence_matiere": motifs_absence,
        "bobines_non_rattachees": non_rattachees,
        "synthese": {
            "nb_bobines_total": nb_total,
            "motif_absence_matiere": (motifs_absence[0]["motif"] if motifs_absence else None),
            "nb_bobines_fsc_conformes": nb_conformes if fsc_requis else None,
            "nb_bobines_non_conformes": (nb_total - nb_conformes) if fsc_requis else None,
            "nb_lots": len(parcours["lots"]),
            "nb_lots_fsc": sum(1 for l in parcours["lots"] if int(l.get("fsc") or 0) == 1),
            "nb_expeditions": len(parcours["expeditions"]),
            "quantite_produite": sum(
                float(l.get("quantite_initiale") or 0) for l in parcours["lots"]
            ),
            "statut_global": statut_global,
            "genere_a": datetime.now(_PARIS).strftime("%Y-%m-%dT%H:%M:%S"),
        },
    }


@router.get("/api/fabrication/receptions/lookup")
def lookup_reception_for_barcode(
    request: Request, code_barre: str, no_dossier: str | None = None,
    machine_id: int | None = None,
):
    """Ce que l'application sait du fournisseur d'une bobine, avant de le demander.

    La réponse garde `found` pour ce qu'il a toujours voulu dire — la bobine est
    dans une réception, son origine est DÉMONTRÉE — et lui adjoint `origine`,
    qui est ce que la cascade a pu reconstituer quand la réception ne dit rien.
    Les deux ne se remplacent pas : la première ouvre l'écran de confirmation
    avec certificat, la seconde ne fait que pré-remplir une saisie qui reste
    déclarative.
    """
    user = get_current_user(request)
    _check_fab_access(user)
    code = (code_barre or "").strip()
    if not code:
        raise HTTPException(status_code=400, detail="Code barre manquant")
    code_notes: list = []
    try:
        from app.services import familles_code as _fc
        with get_db() as _c:
            code, code_notes = _fc.normaliser(code, conn=_c)
    except Exception:
        code_notes = []
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT r.id AS reception_id, r.fournisseur, r.certificat_fsc, r.fsc_type_claim,
                   ff.licence AS fournisseur_licence
            FROM stock_reception_items i
            JOIN stock_receptions r ON r.id = i.reception_id
            LEFT JOIN fournisseurs_fsc ff ON ff.nom = r.fournisseur
            WHERE trim(i.code_barre) = trim(?)
            ORDER BY i.scanned_at DESC, i.id DESC
            LIMIT 1
            """,
            (code,),
        ).fetchone()
    dossier = (no_dossier or "").strip() or None
    if not row:
        with get_db() as conn:
            try:
                origine = origine_bobine.resoudre(conn, code, dossier)
            except Exception:
                # Une détection en panne ne doit pas empêcher de scanner : on
                # retombe simplement sur la saisie manuelle d'avant.
                logger.warning("Résolution origine bobine échouée", exc_info=True)
                origine = None
            poste, doublon = _poste_et_doublon(conn, code, machine_id, dossier, origine)
        return {"found": False, "origine": origine, "poste": poste, "doublon_id": doublon,
                "code_barre": code, "code_notes": code_notes}
    d = dict(row)
    with get_db() as conn:
        poste, doublon = _poste_et_doublon(
            conn, code, machine_id, dossier,
            {"fournisseur": d.get("fournisseur"), "confiance": "certain"},
        )
    return {
        "found": True,
        "reception_id": d.get("reception_id"),
        "fournisseur": d.get("fournisseur"),
        "certificat_fsc": d.get("certificat_fsc"),
        "fsc_type_claim": d.get("fsc_type_claim") or "non_fsc",
        "fournisseur_licence": d.get("fournisseur_licence") or "",
        "poste": poste,
        "doublon_id": doublon,
        "code_barre": code,
        "code_notes": code_notes,
    }


def _poste_et_doublon(conn, code, machine_id, no_dossier, fournisseur):
    """Ce que l'écran de scan doit savoir en plus du fournisseur.

    - `poste` : la nature de la bobine et son poste de déroulement, ou None si
      la machine n'a pas de poste configuré — l'écran ne pose alors pas la
      question.
    - `doublon` : l'id du scan existant quand la bobine est déjà montée sur
      cette machine ET déjà scannée sur ce dossier. L'écran s'arrête là.
    """
    if not machine_id:
        return None, None
    try:
        if not poste_bobine.postes_machine(conn, machine_id):
            return None, None
        doublon = bobines_montees.scan_en_double(conn, machine_id, code, no_dossier)
        rep = poste_bobine.resoudre(conn, code, machine_id=machine_id,
                                    fournisseur=fournisseur, no_dossier=no_dossier)
        return rep, doublon
    except Exception:
        logger.warning("Résolution du poste de la bobine échouée", exc_info=True)
        return None, None


@router.post("/api/fabrication/matieres")
async def add_matiere(request: Request):
    """Enregistre un scan de code barre matière. Lié à la machine + dossier actif."""
    user = get_current_user(request)
    _check_fab_access(user)

    body = await request.json()

    # Confirmation d'une alerte FSC sur un scan déjà créé
    if body.get("fsc_warning_confirmed"):
        try:
            matiere_id_confirm = int(body.get("matiere_id"))
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Identifiant matière invalide")
        note = (body.get("fsc_warning_note") or "").strip()
        if not note:
            raise HTTPException(
                status_code=400,
                detail="Raison de l'utilisation obligatoire.",
            )
        with get_db() as conn:
            ex = conn.execute(
                "SELECT id FROM fab_matieres_utilisees WHERE id=?",
                (matiere_id_confirm,),
            ).fetchone()
            if not ex:
                raise HTTPException(status_code=404, detail="Scan introuvable")
            conn.execute(
                """UPDATE fab_matieres_utilisees
                   SET fsc_warning=1, fsc_warning_note=?
                   WHERE id=?""",
                (note, matiere_id_confirm),
            )
            conn.commit()
            d = _fetch_matiere_row(conn, matiere_id_confirm)
        return {
            "success": True,
            "id": matiere_id_confirm,
            "matiere": d,
            "warning": False,
            "warning_message": None,
        }

    code_barre = (body.get("code_barre") or "").strip()
    if not code_barre:
        raise HTTPException(status_code=400, detail="Code barre manquant")
    # Artefacts de scan (chiffre parasite, points, double lecture) corrigés
    # quand le code corrigé tombe dans une famille connue. Le code lu est
    # gardé : un audit doit pouvoir retrouver ce que le lecteur a rendu.
    code_barre_brut = None
    code_notes: list = []
    try:
        from app.services import familles_code as _fc
        with get_db() as _c:
            _neuf, code_notes = _fc.normaliser(code_barre, conn=_c)
        if _neuf != code_barre:
            code_barre_brut, code_barre = code_barre, _neuf
    except Exception:
        code_notes = []

    fournisseur_fsc_id = body.get("fournisseur_fsc_id")
    try:
        fournisseur_fsc_id = int(fournisseur_fsc_id) if fournisseur_fsc_id is not None else None
    except (ValueError, TypeError):
        fournisseur_fsc_id = None
    fournisseur_libre = str(body.get("fournisseur_libre") or "").strip()
    # Ce que l'écran a proposé et que l'opérateur a validé. Purement descriptif :
    # six mois plus tard, c'est la seule façon de distinguer une origine devinée
    # par l'application d'une origine que quelqu'un a réellement cherchée.
    origine_det = _norm_origine(body.get("origine_detection"), "saisie")
    origine_conf = _norm_confiance(body.get("origine_confiance"), "aucune")

    # Opérateur : operateur_lie si défini, sinon nom de l'utilisateur
    operateur = user.get("operateur_lie") or ""
    if not operateur:
        operateur = user.get("nom") or ""
    if is_admin(user) and body.get("operateur"):
        operateur = str(body["operateur"]).strip()

    no_dossier = (body.get("no_dossier") or "").strip() or None
    scanned_at = datetime.now(_PARIS).strftime("%Y-%m-%dT%H:%M:%S")

    with get_db() as conn:
        machine_obj = _resolve_machine(user, body, conn)
        machine_id_resolved = machine_obj["id"]
        machine_name = machine_obj["nom"]

        # Bobine déjà montée sur ce poste ET déjà scannée sur ce dossier : le
        # second scan n'apprend rien. Relevé du 07/05/2026 : le même code
        # enregistré douze fois en une minute sur Cohésio 2.
        # Un ajout depuis MyProd › Traçabilité complète un dossier APRÈS coup :
        # il ne dit rien de ce qui est monté sur la machine aujourd'hui.
        apres_coup = bool(body.get("tracabilite"))
        try:
            doublon_id = None if apres_coup else bobines_montees.scan_en_double(
                conn, machine_id_resolved, code_barre, no_dossier)
        except Exception:
            doublon_id = None
        if doublon_id:
            return {
                "success": True, "id": doublon_id,
                "matiere": _fetch_matiere_row(conn, doublon_id) or {},
                "warning": False, "warning_message": None,
                "doublon": True, "poste": None,
            }

        try:
            conn.execute("BEGIN")
            cursor = conn.execute(
                """INSERT INTO fab_matieres_utilisees
                   (machine_id, machine_nom, operateur, no_dossier, code_barre, scanned_at)
                   VALUES (?,?,?,?,?,?)""",
                (machine_id_resolved, machine_name, operateur, no_dossier, code_barre, scanned_at),
            )
            new_id = cursor.lastrowid
            if code_barre_brut:
                try:
                    conn.execute(
                        "UPDATE fab_matieres_utilisees SET code_barre_brut=? WHERE id=?",
                        (code_barre_brut, new_id))
                except Exception:
                    pass  # base sans la colonne : le code corrigé suffit
            fid = _resolve_fournisseur_fsc_id(conn, fournisseur_fsc_id, None)
            _link_matiere_to_reception(
                conn, new_id, code_barre, fid, fournisseur_libre,
                origine=origine_det, confiance=origine_conf,
            )
            montage = _monter_bobine_scannee(
                conn, new_id, machine_id_resolved, code_barre, no_dossier, operateur, body,
                monter=not apres_coup)

            fsc_warning = False
            fsc_warning_message = None
            if no_dossier:
                entry = conn.execute(
                    """SELECT fsc_requis, fsc_type_requis FROM planning_entries
                       WHERE reference=? LIMIT 1""",
                    (no_dossier,),
                ).fetchone()
                if entry and entry["fsc_requis"]:
                    dossier_type = (entry["fsc_type_requis"] or "").strip()
                    if dossier_type:
                        bobine_fsc = _bobine_fsc_type_for_matiere(conn, new_id)
                        if not _check_fsc_compatibility(dossier_type, bobine_fsc):
                            label = _fsc_type_label(dossier_type)
                            fsc_warning = True
                            # Deux situations tres differentes tombaient sous la
                            # meme phrase. Une bobine dont le fournisseur porte
                            # un certificat n'est pas « non certifiee » : c'est
                            # la revendication de CETTE livraison qui manque,
                            # faute de reception scannee. Dire l'un pour l'autre
                            # apprend a l'atelier a ignorer l'avertissement.
                            cert = conn.execute(
                                """SELECT COALESCE(sr.certificat_fsc,
                                                   fmu.certificat_fsc_manual) AS cert
                                     FROM fab_matieres_utilisees fmu
                                LEFT JOIN stock_receptions sr ON sr.id = fmu.reception_id
                                    WHERE fmu.id=?""",
                                (new_id,),
                            ).fetchone()
                            if cert and (cert["cert"] or "").strip():
                                fsc_warning_message = (
                                    f"Le fournisseur de cette bobine ({code_barre}) est "
                                    f"certifié, mais la revendication {label} de cette "
                                    f"livraison n'est pas démontrée : la bobine n'a pas "
                                    f"été scannée en réception. Le dossier {no_dossier} "
                                    f"exige {label}."
                                )
                            else:
                                fsc_warning_message = (
                                    f"Cette bobine ({code_barre}) n'est pas certifiée {label}. "
                                    f"Le dossier {no_dossier} requiert une certification {label}."
                                )

            conn.commit()
        except HTTPException:
            conn.rollback()
            raise
        except Exception:
            conn.rollback()
            raise

        d = _fetch_matiere_row(conn, new_id) or {}

    return {
        "success": True,
        "id": new_id,
        "matiere": d,
        "warning": fsc_warning,
        "warning_message": fsc_warning_message,
        "poste": montage,
        "code_notes": code_notes,
    }


def _monter_bobine_scannee(conn, fmu_id, machine_id, code_barre, no_dossier, operateur, body,
                           monter: bool = True):
    """Arrête la nature de la bobine scannée et la monte sur son poste.

    La nature vient de l'écran quand l'opérateur l'a choisie ou validée
    (`categorie_bobine`), sinon de la cascade de `poste_bobine`. Tout se passe
    sous un SAVEPOINT : un échec ici laisse le scan enregistré tel qu'avant ce
    chantier — perdre une bobine pour une question de poste serait absurde.

    `monter=False` (ajout après coup depuis la traçabilité) arrête la nature
    sans toucher à l'état de la machine.

    Rend ce que l'écran doit afficher : le poste arrêté, et `a_confirmer` quand
    la machine a des postes mais que rien n'a permis de trancher.
    """
    try:
        conn.execute("SAVEPOINT montage_bobine")
    except Exception:
        return None
    try:
        if not poste_bobine.postes_machine(conn, machine_id):
            conn.execute("RELEASE SAVEPOINT montage_bobine")
            return None
        cat = poste_bobine._norm_categorie(body.get("categorie_bobine"))
        if cat:
            src = str(body.get("poste_source") or "saisie").strip().lower()
            src = src if src in poste_bobine.SOURCES else "saisie"
            conf = _norm_confiance(body.get("poste_confiance"),
                                   "certain" if src == "saisie" else "probable")
            rep = {"categorie": cat, "poste": None, "source": src, "confiance": conf}
        else:
            f = conn.execute(
                """SELECT COALESCE(sr.fournisseur, fmu.fournisseur_manual) AS nom,
                          fmu.liaison_mode
                     FROM fab_matieres_utilisees fmu
                LEFT JOIN stock_receptions sr ON sr.id = fmu.reception_id
                    WHERE fmu.id=?""",
                (fmu_id,),
            ).fetchone()
            fourn = None
            if f and f["nom"]:
                fourn = {"fournisseur": f["nom"],
                         "confiance": "certain" if f["liaison_mode"] == "reception" else "probable"}
            rep = poste_bobine.resoudre(conn, code_barre, machine_id=machine_id,
                                        fournisseur=fourn, no_dossier=no_dossier)
            cat = rep.get("categorie")
        from config import poste_pour_categorie
        poste = rep.get("poste") or poste_pour_categorie(cat)
        conn.execute(
            """UPDATE fab_matieres_utilisees
                  SET categorie_bobine=?, poste=?, poste_source=?, poste_confiance=?
                WHERE id=?""",
            (cat, poste, rep.get("source") if poste else None,
             rep.get("confiance") if poste else None, fmu_id),
        )
        res = bobines_montees.monter(
            conn, machine_id, code_barre, categorie=cat, poste=poste,
            fab_matiere_id=fmu_id, no_dossier=no_dossier, par=operateur,
            source=rep.get("source"), confiance=rep.get("confiance"),
        ) if monter else {"action": "apres_coup", "demontees": []}
        if cat and rep.get("source") in poste_bobine.SOURCES_APPRISES:
            poste_bobine.apprendre_categorie(conn, code_barre, cat)
        conn.execute("RELEASE SAVEPOINT montage_bobine")
        return {
            "categorie": cat, "poste": poste,
            "source": rep.get("source") if poste else None,
            "a_confirmer": not poste,
            "action": res.get("action"),
            "demontees": [b.get("code_barre") for b in res.get("demontees") or []],
        }
    except Exception:
        logger.warning("Montage de la bobine scannée ignoré", exc_info=True)
        try:
            conn.execute("ROLLBACK TO SAVEPOINT montage_bobine")
            conn.execute("RELEASE SAVEPOINT montage_bobine")
        except Exception:
            pass
        return None


# Chemins de détection acceptés depuis le client. La valeur ne sert qu'à
# décrire COMMENT le fournisseur a été trouvé : elle n'ouvre aucun droit et ne
# change aucun calcul. On la filtre quand même — une colonne d'audit qui accepte
# n'importe quelle chaîne ne vaut plus rien comme colonne d'audit.
_ORIGINES = ("reception", "famille", "historique", "signature", "dossier", "saisie")
_CONFIANCES = ("certain", "probable", "suggere", "aucune")


def _norm_origine(valeur, defaut: str) -> str:
    v = str(valeur or "").strip().lower()
    return v if v in _ORIGINES else defaut


def _norm_confiance(valeur, defaut: str) -> str:
    v = str(valeur or "").strip().lower()
    return v if v in _CONFIANCES else defaut


def _reception_pour_code(conn, code_barre: str):
    """Reception stock qui porte ce code barre, ou None.

    Meme requete que `_link_matiere_to_reception` — la derniere reception
    scannee gagne — isolee ici pour qu'un appelant puisse SAVOIR si la bobine
    a une origine demontree sans avoir a la relier.
    """
    return conn.execute(
        """
        SELECT r.id AS reception_id
        FROM stock_reception_items i
        JOIN stock_receptions r ON r.id = i.reception_id
        WHERE trim(i.code_barre) = trim(?)
        ORDER BY i.scanned_at DESC, i.id DESC
        LIMIT 1
        """,
        (code_barre,),
    ).fetchone()


def _link_matiere_to_reception(
    conn,
    matiere_id: int,
    code_barre: str,
    fournisseur_fsc_id: int | None,
    fournisseur_libre: str | None = None,
    origine: str = "saisie",
    confiance: str = "aucune",
) -> None:
    """Lie un scan matière à une réception stock ou à un fournisseur (manuel).

    `fournisseur_libre` est le dernier recours de l'atelier : un nom tapé à la
    main, pour une bobine dont le fournisseur n'est pas dans l'annuaire. Il
    n'apporte AUCUN certificat — c'est une origine déclarée, pas une origine
    démontrée — et la bobine ressort donc en « non FSC », signalée en écart
    sur un dossier certifié. C'est le comportement voulu : mieux vaut une
    origine déclarée et visible comme telle qu'un scan refusé, qui laisserait
    la bobine hors de toute traçabilité.
    """
    rec = conn.execute(
        """
        SELECT r.id AS reception_id, r.fournisseur, r.certificat_fsc
        FROM stock_reception_items i
        JOIN stock_receptions r ON r.id = i.reception_id
        WHERE trim(i.code_barre) = trim(?)
        ORDER BY i.scanned_at DESC, i.id DESC
        LIMIT 1
        """,
        (code_barre,),
    ).fetchone()
    if rec and rec["reception_id"]:
        conn.execute(
            """UPDATE fab_matieres_utilisees
               SET reception_id=?, liaison_mode='reception',
                   fournisseur_manual=NULL, certificat_fsc_manual=NULL,
                   origine_detection='reception', origine_confiance='certain'
               WHERE id=?""",
            (int(rec["reception_id"]), matiere_id),
        )
        _apprendre_origine(conn, code_barre, rec["fournisseur"])
        return
    libre = (fournisseur_libre or "").strip()
    if not fournisseur_fsc_id and libre:
        # Un nom tape a la main qui existe DEJA dans l'annuaire doit rejoindre
        # sa fiche, certificat compris : sinon un simple choix d'ecran ferait
        # perdre une licence FSC que l'application connait.
        fournisseur_fsc_id = _resolve_fournisseur_fsc_id(conn, None, libre)
    if not fournisseur_fsc_id:
        if libre:
            conn.execute(
                """UPDATE fab_matieres_utilisees
                   SET reception_id=NULL, liaison_mode='manual',
                       fournisseur_manual=?, certificat_fsc_manual=NULL,
                       origine_detection=?, origine_confiance=?
                   WHERE id=?""",
                (libre[:120], origine, confiance, matiere_id),
            )
            _apprendre_origine(conn, code_barre, libre[:120])
            return
        raise HTTPException(
            status_code=409,
            detail="Fournisseur requis — liaison manuelle.",
        )
    f = conn.execute(
        "SELECT nom, certificat FROM fournisseurs_fsc WHERE id=?",
        (int(fournisseur_fsc_id),),
    ).fetchone()
    if not f:
        raise HTTPException(status_code=400, detail="Fournisseur introuvable")
    conn.execute(
        """UPDATE fab_matieres_utilisees
           SET reception_id=NULL, liaison_mode='manual',
               fournisseur_manual=?, certificat_fsc_manual=?,
               origine_detection=?, origine_confiance=?
           WHERE id=?""",
        (str(f["nom"]), str(f["certificat"] or ""), origine, confiance, matiere_id),
    )
    _apprendre_origine(conn, code_barre, str(f["nom"]))


def _apprendre_origine(conn, code_barre: str, fournisseur_nom) -> None:
    """Nourrit la mémoire des signatures à chaque identification arrêtée.

    Le geste qui coûte à l'opérateur — nommer le fournisseur d'une bobine — ne
    doit lui être demandé qu'une fois par forme de code. C'est ici que sa
    réponse devient une règle réutilisable ; sans cet appel, la détection
    n'apprendrait rien de l'usage et resterait figée sur le seed initial.

    Un échec ne remonte jamais : l'apprentissage est un bénéfice, pas une
    condition. Perdre un scan matière parce qu'une table d'index a bronché
    serait un très mauvais échange.
    """
    try:
        origine_bobine.apprendre(conn, code_barre, str(fournisseur_nom or ""))
    except Exception:
        logger.warning("Apprentissage signature bobine ignoré", exc_info=True)


def _scanned_at_corrige(valeur, actuel: str, maintenant: datetime):
    """Nouvel horodatage de scan, ou None s'il ne change pas.

    `valeur` : « AAAA-MM-JJTHH:MM » (champ datetime-local) ou avec secondes.
    Sert aux bobines ajoutées après coup à un dossier déjà produit : l'heure
    de scan doit dire quand la bobine a été passée, pas quand on l'a saisie.
    Refus : format invalide, date future, année avant 2020.
    """
    v = str(valeur or "").strip().replace(" ", "T")
    if not v:
        return None
    dt = None
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            dt = datetime.strptime(v[:19] if fmt.endswith("%S") else v[:16], fmt)
            break
        except ValueError:
            continue
    if dt is None:
        raise HTTPException(status_code=400,
                            detail="Heure de scan invalide — format AAAA-MM-JJ HH:MM.")
    if dt > maintenant:
        raise HTTPException(status_code=400, detail="Heure de scan dans le futur.")
    if dt.year < 2020:
        raise HTTPException(status_code=400,
                            detail="Heure de scan invalide — antérieure à 2020.")
    nouveau = dt.strftime("%Y-%m-%dT%H:%M:%S")
    if str(actuel or "")[:16] == nouveau[:16]:
        return None
    return nouveau


@router.get("/api/fabrication/matieres/operateurs")
def matieres_operateurs(request: Request):
    """Noms proposés pour corriger l'auteur d'un scan matière (superadmin).

    Les noms sous lesquels un scan s'enregistre : `operateur_lie` ou `nom` des
    comptes actifs, plus ceux déjà présents sur des scans (anciens comptes).
    Un refus (403) dit aussi à la fenêtre de ne pas montrer le champ.
    """
    user = get_current_user(request)
    if not is_superadmin(user):
        raise HTTPException(status_code=403, detail="Réservé au superadmin.")
    noms = set()
    with get_db() as conn:
        for r in conn.execute(
            "SELECT COALESCE(NULLIF(trim(operateur_lie),''), trim(nom)) AS n "
            "FROM users WHERE actif=1"
        ):
            if r["n"]:
                noms.add(r["n"])
        for r in conn.execute(
            "SELECT DISTINCT trim(operateur) AS n FROM fab_matieres_utilisees "
            "WHERE operateur IS NOT NULL AND trim(operateur) <> ''"
        ):
            noms.add(r["n"])
    return {"operateurs": sorted(noms, key=str.lower)}


@router.patch("/api/fabrication/matieres/{matiere_id}")
async def patch_matiere(matiere_id: int, request: Request):
    """Modifie le code barre d'un scan matière (et, au besoin, son heure de scan)."""
    user = get_current_user(request)
    _check_fab_access(user)

    body = await request.json()
    code_barre = (body.get("code_barre") or "").strip()
    if not code_barre:
        raise HTTPException(status_code=400, detail="Code barre manquant")

    from_tracabilite = bool(body.get("tracabilite"))
    fournisseur_fsc_id = body.get("fournisseur_fsc_id")
    origine_det = _norm_origine(body.get("origine_detection"), "saisie")
    origine_conf = _norm_confiance(body.get("origine_confiance"), "aucune")

    operateur = user.get("operateur_lie") or ""
    if not operateur:
        operateur = user.get("nom") or ""

    with get_db() as conn:
        ex = conn.execute(
            "SELECT * FROM fab_matieres_utilisees WHERE id=?", (matiere_id,)
        ).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Scan non trouvé")
        if not _can_edit_matiere_scan(
            user, dict(ex), operateur, from_tracabilite=from_tracabilite
        ):
            raise HTTPException(status_code=403, detail="Non autorisé")

        exd = dict(ex)
        prev_code = (exd.get("code_barre") or "").strip()
        fid = _resolve_fournisseur_fsc_id(
            conn, fournisseur_fsc_id, exd.get("fournisseur_manual")
        )

        # Bobine deja rattachee a une reception stock : son fournisseur est une
        # origine DEMONTREE, pas une saisie. `_link_matiere_to_reception` le
        # rappelle deja en ecrasant tout choix manuel, mais silencieusement —
        # l'ecran croyait avoir enregistre. On refuse franchement, et seulement
        # dans ce cas precis : corriger le code barre vers une reception reste
        # permis (c'est la reception qui gagne, et c'est voulu).
        if (
            fournisseur_fsc_id is not None
            and prev_code == code_barre
            and _reception_pour_code(conn, code_barre)
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Bobine liee a une reception stock — son fournisseur vient "
                    "du stock et ne se corrige pas ici. Corrigez la reception "
                    "dans MyStock, ou le code barre si le scan porte sur une "
                    "autre bobine."
                ),
            )

        scanned_at = _scanned_at_corrige(
            body.get("scanned_at"), exd.get("scanned_at"), datetime.now())

        # Auteur du scan : correction réservée au superadmin.
        nouvel_operateur = None
        if "operateur" in body:
            v = str(body.get("operateur") or "").strip()[:120]
            if v != (exd.get("operateur") or "").strip():
                if not is_superadmin(user):
                    raise HTTPException(
                        status_code=403,
                        detail="Seul le superadmin corrige l'auteur d'un scan.")
                if not v:
                    raise HTTPException(status_code=400,
                                        detail="Auteur du scan obligatoire.")
                nouvel_operateur = v

        if prev_code == code_barre and fid is None and not scanned_at and not nouvel_operateur:
            return {"success": True, "matiere": exd}

        try:
            conn.execute("BEGIN")
            if scanned_at:
                conn.execute(
                    "UPDATE fab_matieres_utilisees SET scanned_at=? WHERE id=?",
                    (scanned_at, matiere_id),
                )
            if nouvel_operateur:
                conn.execute(
                    "UPDATE fab_matieres_utilisees SET operateur=? WHERE id=?",
                    (nouvel_operateur, matiere_id),
                )
            if prev_code != code_barre:
                conn.execute(
                    "UPDATE fab_matieres_utilisees SET code_barre=? WHERE id=?",
                    (code_barre, matiere_id),
                )
                try:
                    bobines_montees.changer_code(conn, matiere_id, code_barre)
                except Exception:
                    logger.warning("Code de la bobine montée non suivi", exc_info=True)
            # Seule l'heure change : l'origine de la bobine n'a pas à être
            # recalculée (elle repasserait en « saisie »).
            if prev_code != code_barre or fid is not None:
                _link_matiere_to_reception(
                    conn, matiere_id, code_barre, fid,
                    origine=origine_det, confiance=origine_conf,
                )
            conn.commit()
        except HTTPException:
            conn.rollback()
            raise
        except Exception:
            conn.rollback()
            raise

        row = conn.execute(
            "SELECT * FROM fab_matieres_utilisees WHERE id=?", (matiere_id,)
        ).fetchone()

    log_action(
        user=user,
        action="UPDATE",
        module="fabrication",
        objet=f"Matière #{matiere_id} modifiée",
        detail=dict(
            {"no_dossier": ex["no_dossier"], "code_barre": code_barre},
            **({"scanned_at": {"avant": ex["scanned_at"], "apres": scanned_at}}
               if scanned_at else {}),
            **({"operateur": {"avant": ex["operateur"], "apres": nouvel_operateur}}
               if nouvel_operateur else {})),
        ip=request.client.host if request.client else None,
    )
    return {"success": True, "matiere": dict(row) if row else {}}


@router.delete("/api/fabrication/matieres/{matiere_id}")
def delete_matiere(matiere_id: int, request: Request, tracabilite: bool = False):
    """Supprime un scan de matière."""
    user = get_current_user(request)
    _check_fab_access(user)

    # Opérateur : operateur_lie si défini, sinon nom de l'utilisateur
    operateur = user.get("operateur_lie") or ""
    if not operateur:
        operateur = user.get("nom") or ""

    with get_db() as conn:
        ex = conn.execute(
            "SELECT * FROM fab_matieres_utilisees WHERE id=?", (matiere_id,)
        ).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Scan non trouvé")
        if not _can_edit_matiere_scan(
            user, dict(ex), operateur, from_tracabilite=tracabilite
        ):
            raise HTTPException(status_code=403, detail="Non autorisé")

        try:
            bobines_montees.annuler_scan(conn, matiere_id)
        except Exception:
            logger.warning("Montage du scan supprimé non défait", exc_info=True)
        conn.execute("DELETE FROM fab_matieres_utilisees WHERE id=?", (matiere_id,))
        conn.commit()

    log_action(
        user=user,
        action="DELETE",
        module="fabrication",
        objet=f"Matière #{matiere_id} supprimée",
        detail={"no_dossier": ex["no_dossier"], "code_barre": ex["code_barre"]},
        ip=request.client.host if request.client else None,
    )
    return {"success": True}


@router.post("/api/fabrication/dossiers/{no_dossier}/reprendre-bobines")
async def reprendre_bobines_dossier(no_dossier: str, request: Request):
    """Rattache au dossier les bobines montées sur la machine — rattrapage à la clôture.

    Le cas visé : un dossier démarré sans la carte « Matières en place » (avant
    la mise en service, ou poste configuré après le démarrage) et clôturé sans
    un seul scan, alors que la glassine de la veille est toujours sur la
    machine. Plutôt que de faire écrire « déjà scannée sur un dossier
    précédent », l'écran de fin de production propose de reprendre ces
    bobines. Même règle qu'au démarrage : `retirer` démonte, le reste est
    rattaché, la glassine d'un frontal complexe reste de côté.
    """
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()
    operateur = user.get("operateur_lie") or user.get("nom") or ""
    ref = (no_dossier or "").strip()
    if not ref:
        raise HTTPException(status_code=400, detail="Référence dossier manquante")
    with get_db() as conn:
        machine_obj = _resolve_machine(user, body, conn)
        res = _reprendre_bobines_en_place(
            conn, machine_obj["id"], machine_obj["nom"], ref, operateur,
            {"retirer": body.get("retirer") or []})
    if res is None:
        raise HTTPException(status_code=500, detail="Reprise des bobines impossible — scannez-les.")
    log_action(
        user=user, action="UPDATE", module="fabrication",
        objet=f"Bobines en place rattachées · {ref}",
        detail={"rattachees": [b["code_barre"] for b in res["rattachees"]],
                "retirees": res["retirees"]},
        ip=request.client.host if request.client else None,
    )
    return {"success": True, **res}


@router.get("/api/fabrication/dossiers/{no_dossier}/info-prod")
def get_info_prod_dossier(no_dossier: str, request: Request):
    """L'info prod d'un dossier — le commentaire libre qui lui est attache."""
    user = get_current_user(request)
    _check_fab_access(user)
    from app.services.produit_memoire import info_prod_dossier
    with get_db() as conn:
        return {"no_dossier": no_dossier, "info_prod": info_prod_dossier(conn, no_dossier)}


@router.put("/api/fabrication/dossiers/{no_dossier}/info-prod")
async def set_info_prod_dossier(no_dossier: str, request: Request):
    """Ecrit l'info prod d'un dossier.

    Pas de circuit de validation : qui voit la tracabilite ecrit, comme pour
    les notes produit. Le garde-fou est la tracabilite de l'ecriture — auteur
    et date sont conserves et affiches.
    """
    user = get_current_user(request)
    _check_fab_access(user)

    body = await request.json()
    texte = (body.get("texte") or "").strip()

    auteur = user.get("operateur_lie") or user.get("nom") or user.get("login") or ""

    from app.services.produit_memoire import enregistrer_info_prod
    with get_db() as conn:
        info = enregistrer_info_prod(conn, no_dossier, texte, auteur)

    log_action(
        user=user,
        action="UPDATE",
        module="fabrication",
        objet=f"Info prod dossier {no_dossier}",
        detail={"no_dossier": no_dossier, "efface": not texte},
        ip=request.client.host if request.client else None,
    )
    return {"success": True, "info_prod": info}



# ── Le dossier vu du produit (Traçabilité) ──────────────────────────────
# La traçabilité disait ce qui a été CONSOMMÉ sans jamais dire ce qui était
# PRÉVU. Or la question posée devant un dossier — en audit comme en atelier —
# est l'écart entre les deux : « il fallait du 76 g glassine, qu'est-ce qui est
# passé ? ». Le prévu se calcule à partir de la fiche technique du produit et
# de l'OF, par les fonctions de Besoins matières. On ne recalcule rien ici :
# deux écrans qui chiffrent séparément le même dossier finissent par en donner
# deux chiffres, et personne ne sait lequel croire.
_TRACA_KIND_LABEL = {
    "support": "Support",
    "glassine": "Glassine",
    "adhesif": "Adhésif",
    "mandrin": "Mandrin",
    "carton": "Carton",
    "palette": "Palette",
}


def _traca_contexte_produit(conn, dossier: Optional[dict]) -> dict:
    """Métrage, produit, format et matières nécessaires d'un dossier."""
    vide = {
        "metrage": None, "metrage_source": None, "metrage_manque": [],
        "produit_ref": None, "produit_designation": None,
        "format": None, "laize": None, "fiche_id": None, "matieres": [],
    }
    if not dossier or not dossier.get("id"):
        return vide

    from app.routers.besoins_matieres import (
        _SQL_PE_UN, _compute_besoins_dossier, _laize_dossier, _load_dossiers,
        _load_mapping, _metrage_dossier,
    )
    from app.routers.stock import stock_config_float

    rows = _load_dossiers(conn, _SQL_PE_UN, (dossier["id"],))
    if not rows:
        return vide
    pe = rows[0]

    met = _metrage_dossier(pe)
    besoins = _compute_besoins_dossier(
        pe, _load_mapping(conn), stock_config_float(conn, "mandrin_perte_coupe_pct")
    )

    # Format : celui du dossier d'abord (c'est lui qui part en production),
    # celui de la fiche en repli.
    def _fmt(v):
        """« 100.0 » → « 100 » : format_l/h sont des REAL, pas des cotes."""
        if v is None:
            return ""
        try:
            f = float(v)
        except (TypeError, ValueError):
            return str(v).strip()
        if not f:
            return ""
        return f"{f:g}"

    fl, fh = _fmt(dossier.get("format_l")), _fmt(dossier.get("format_h"))
    format_txt = (fl + " × " + fh) if (fl and fh) else (fl or fh) or None

    ft_designation = None
    if pe.get("ft_id"):
        try:
            r = conn.execute(
                "SELECT designation, format FROM fiches_techniques WHERE id=?",
                (pe["ft_id"],),
            ).fetchone()
            if r:
                ft_designation = (r["designation"] or "").strip() or None
                if not format_txt:
                    format_txt = (r["format"] or "").strip() or None
        except Exception:
            pass

    designation = ft_designation
    ref_produit = (dossier.get("ref_produit") or "").strip() or None
    if not designation and ref_produit:
        try:
            r = conn.execute(
                "SELECT designation FROM produits "
                "WHERE UPPER(TRIM(reference))=UPPER(?) LIMIT 1",
                (ref_produit,),
            ).fetchone()
            if r:
                designation = (r["designation"] or "").strip() or None
        except Exception:
            pass
    if not designation:
        designation = (dossier.get("description") or "").strip() or None

    matieres = [{
        "kind": b["kind"],
        "kind_label": _TRACA_KIND_LABEL.get(b["kind"], b["kind"]),
        "libelle": b["source_value"],
        "matiere_ref": b["matiere_ref"],
        "matiere_designation": b["matiere_designation"],
        "quantite": b["quantite"],
        "unite": b["unite"],
        "calculable": b["calculable"],
        "mapped": b["mapped"],
        "laize_mm": b.get("laize_mm"),
        "manque": b["manque"],
    } for b in besoins]

    return {
        "metrage": met.get("metrage"),
        "metrage_source": met.get("source"),
        "metrage_manque": met.get("manque") or [],
        "produit_ref": ref_produit,
        "produit_designation": designation,
        "format": format_txt,
        "laize": _laize_dossier(pe).get("laize"),
        "fiche_id": pe.get("ft_id"),
        "matieres": matieres,
    }


def _attacher_dates_prod(conn, dossiers: list) -> None:
    """Pose `date_prod_debut`, `date_prod_fin` et `date_prod_source` sur la liste.

    Les saisies font foi (`saisie`), celles de la machine du dossier d'abord :
    une meme reference peut avoir une passe sur DSI puis une au Repiquage. Les
    saisies d'une autre machine ne servent que si aucun autre dossier de meme
    reference ne les explique. Un dossier termine sans saisie (DSI saisit peu)
    prend les dates du planning (`planning`), un dossier a produire n'en a pas.
    """
    par_ref: dict = {}
    for r in conn.execute(
        """SELECT no_dossier, COALESCE(machine, '') AS machine,
                  MIN(date_operation) AS debut, MAX(date_operation) AS fin
             FROM production_data
            WHERE COALESCE(TRIM(no_dossier), '') <> ''
              AND COALESCE(date_operation, '') <> ''
              AND COALESCE(est_annule, 0) = 0
            GROUP BY no_dossier, COALESCE(machine, '')"""
    ).fetchall():
        par_ref.setdefault(r["no_dossier"], {})[r["machine"]] = (r["debut"], r["fin"])

    machines_de: dict = {}
    for r in conn.execute(
        """SELECT pe.reference, m.nom FROM planning_entries pe
             JOIN machines m ON m.id = pe.machine_id"""
    ).fetchall():
        machines_de.setdefault(r["reference"], set()).add(r["nom"])

    for d in dossiers:
        ref, machine = d.get("reference"), d.get("machine_nom")
        plan_debut, plan_fin = d.pop("planned_start", None), d.pop("planned_end", None)
        d["date_prod_debut"] = d["date_prod_fin"] = d["date_prod_source"] = None
        saisies = par_ref.get(ref, {})
        if machine in saisies:
            plages = [saisies[machine]]
        else:
            autres = machines_de.get(ref, set()) - {machine}
            plages = [v for k, v in saisies.items() if k not in autres]
        if plages:
            d["date_prod_debut"] = min(p[0] for p in plages)
            d["date_prod_fin"] = max(p[1] for p in plages)
            d["date_prod_source"] = "saisie"
        elif d.get("statut") == "termine" and (plan_fin or plan_debut):
            d["date_prod_debut"] = plan_debut or plan_fin
            d["date_prod_fin"] = plan_fin or plan_debut
            d["date_prod_source"] = "planning"


@router.get("/api/fabrication/traceability")
def get_traceability(request: Request, no_dossier: str = None, machine_id: int = None):
    """Vue traçabilité : dossiers avec matières utilisées + infos production."""
    user = get_current_user(request)
    _check_fab_access(user)

    with get_db() as conn:
        if no_dossier:
            # Détail d'un dossier
            pe_row = conn.execute(
                """SELECT pe.*, m.nom AS machine_nom FROM planning_entries pe
                   LEFT JOIN machines m ON m.id = pe.machine_id
                   WHERE pe.reference = ?""",
                (no_dossier,),
            ).fetchone()
            dossier = dict(pe_row) if pe_row else None

            matieres = conn.execute(
                """SELECT fmu.*, (SELECT h.no_dossier FROM fab_matieres_utilisees h WHERE h.id = fmu.herite_de_id) AS herite_de_dossier
                     FROM fab_matieres_utilisees fmu WHERE fmu.no_dossier = ?
                   ORDER BY fmu.scanned_at ASC""",
                (no_dossier,),
            ).fetchall()

            prod_rows = conn.execute(
                """SELECT operateur, date_operation, operation_code, machine,
                          metrage_prevu, metrage_reel, quantite_traitee
                   FROM production_data
                   WHERE no_dossier = ? AND COALESCE(est_annule, 0) = 0
                   ORDER BY date_operation ASC, id ASC""",
                (no_dossier,),
            ).fetchall()

            try:
                from app.services.produit_memoire import info_prod_dossier
                info = info_prod_dossier(conn, no_dossier)
            except Exception:
                info = None

            # Cloture sans aucun code matiere scanne : la reponse de
            # l'operateur appartient a la vue Tracabilite au meme titre que
            # les bobines. Sans elle, le detail affiche « aucune bobine » sans
            # dire si c'est un oubli ou un poste qui ne consomme pas de
            # frontal -- exactement la question que pose un audit FSC.
            try:
                from app.routers.traca import motifs_absence_matiere
                motifs_absence = motifs_absence_matiere(conn, no_dossier)
            except Exception:
                motifs_absence = []

            # Ce que le dossier devait produire et avec quoi. Sans le prevu,
            # la liste des bobines scannees ne se relit pas : on voit ce qui
            # est passe, jamais ce qui manque.
            try:
                contexte = _traca_contexte_produit(conn, dossier)
            except Exception:
                logger.exception("contexte produit indisponible (%s)", no_dossier)
                contexte = None

            return {
                "dossier": dossier,
                "matieres": [dict(r) for r in matieres],
                "production": [dict(r) for r in prod_rows],
                "info_prod": info,
                "motifs_absence_matiere": motifs_absence,
                "contexte_produit": contexte,
                "bobines_non_rattachees": bobines_montees.non_rattachees(conn, no_dossier),
            }
        else:
            # Liste des dossiers avec au moins une saisie ou matière
            mid = _pick_machine_id_for_read(user, machine_id, conn)
            # La colonne peut manquer sur une base pas encore migree : on la
            # teste une fois plutot que de laisser la liste entiere echouer.
            try:
                _pd_cols = {r["name"] for r in conn.execute(
                    "PRAGMA table_info(production_data)").fetchall()}
            except Exception:
                _pd_cols = set()
            _sel_motif = (
                """,
                           (SELECT pd2.matiere_absente_motif FROM production_data pd2
                             WHERE pd2.no_dossier = pe.reference
                               AND pd2.operation_code='89'
                               AND COALESCE(TRIM(pd2.matiere_absente_motif),'') <> ''
                             ORDER BY pd2.date_operation DESC LIMIT 1)
                             AS motif_absence_matiere"""
                if "matiere_absente_motif" in _pd_cols else
                ",\n                           NULL AS motif_absence_matiere"
            )
            where = "1=1"
            params: list = []
            if mid and not is_admin(user):
                where = "pe.machine_id = ?"
                params.append(mid)
            elif mid:
                where = "pe.machine_id = ?"
                params.append(mid)

            rows = conn.execute(
                f"""SELECT pe.id, pe.reference, pe.client, pe.description AS designation, pe.statut,
                           pe.position, pe.date_livraison, m.nom AS machine_nom,
                           pe.fsc_requis, pe.fsc_type_requis,
                           pe.ref_produit, pe.ref_produit_norm,
                           pe.planned_start, pe.planned_end,
                           oi.metrage        AS of_metrage,
                           oi.qte_etiquettes AS qte_etiquettes,
                           oi.laize          AS of_laize,
                           (SELECT COUNT(*) FROM fab_matieres_utilisees fmu
                            WHERE fmu.no_dossier = pe.reference) AS nb_matieres,
                           (SELECT COUNT(*) FROM production_data pd
                            WHERE pd.no_dossier = pe.reference AND pd.operation_code='89'
                              AND COALESCE(pd.est_annule, 0) = 0) AS nb_fins{_sel_motif}
                    FROM planning_entries pe
                    LEFT JOIN machines m ON m.id = pe.machine_id
                    LEFT JOIN of_imports oi ON oi.id = pe.of_import_id
                    WHERE {where}
                    ORDER BY pe.position DESC""",
                params,
            ).fetchall()

            dossiers = [dict(r) for r in rows]
            _attacher_dates_prod(conn, dossiers)

            # Metrage du dossier : l'OF le porte quand il existe, sinon on le
            # reconstitue depuis la geometrie de la fiche technique -- meme
            # calcul que Besoins matieres, par ses propres fonctions. Un
            # metrage recalcule ici finirait par contredire celui sur lequel
            # les matieres sont commandees.
            try:
                from app.routers.besoins_matieres import (
                    _metrage_dossier, attacher_fiches,
                )
                attacher_fiches(conn, dossiers)
                for d in dossiers:
                    met = _metrage_dossier(d)
                    d["metrage"] = met.get("metrage")
                    d["metrage_source"] = met.get("source")
                    # Les champs de la fiche ont servi au calcul, ils n'ont
                    # rien a faire dans une liste de 300 lignes.
                    for k in [k for k in d if k.startswith("ft_")]:
                        d.pop(k, None)
            except Exception:
                logger.exception("metrage tracabilite indisponible")
                for d in dossiers:
                    d.setdefault("metrage", None)
                    d.setdefault("metrage_source", None)

            # L'info prod se lit en colonne dans l'onglet Tracabilite. Une
            # lecture groupee plutot qu'une par ligne : la liste depasse
            # regulierement 250 dossiers.
            try:
                from app.services.produit_memoire import infos_prod_dossiers
                infos = infos_prod_dossiers(
                    conn, [d.get("reference") for d in dossiers]
                )
            except Exception:
                infos = {}
            for d in dossiers:
                info = infos.get(str(d.get("reference") or "").strip())
                d["info_prod"] = (info or {}).get("texte")
                d["info_prod_par"] = (info or {}).get("updated_par") or (info or {}).get("auteur")
                d["info_prod_le"] = (info or {}).get("updated_at") or (info or {}).get("created_at")

            return {"dossiers": dossiers}


@router.put("/api/fabrication/matieres/{matiere_id}/commentaire")
async def update_matiere_commentaire(matiere_id: int, request: Request):
    """Ajoute ou modifie le commentaire libre d'une bobine scannée."""
    user = get_current_user(request)
    _check_fab_access(user)

    body = await request.json()
    commentaire = (body.get("commentaire") or "").strip() or None
    from_tracabilite = bool(body.get("tracabilite"))

    operateur = user.get("operateur_lie") or ""
    if not operateur:
        operateur = user.get("nom") or ""

    with get_db() as conn:
        ex = conn.execute(
            "SELECT * FROM fab_matieres_utilisees WHERE id=?", (matiere_id,)
        ).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Scan non trouvé")
        if not _can_edit_matiere_scan(
            user, dict(ex), operateur, from_tracabilite=from_tracabilite
        ):
            raise HTTPException(status_code=403, detail="Non autorisé")

        conn.execute(
            "UPDATE fab_matieres_utilisees SET commentaire=? WHERE id=?",
            (commentaire, matiere_id),
        )
        conn.commit()

    log_action(
        user=user,
        action="UPDATE",
        module="fabrication",
        objet=f"Commentaire bobine #{matiere_id}",
        detail={"no_dossier": ex["no_dossier"], "code_barre": ex["code_barre"]},
        ip=request.client.host if request.client else None,
    )
    return {"success": True}


def _dernier_releve_avant(conn, saisie_id, date_operation, machine):
    """Dernier relevé du compteur machine ANTÉRIEUR à une saisie.

    On ne compare pas à `machines.dernier_metrage` quand une saisie plus
    récente l'a déjà fait avancer : corriger un relevé de la veille
    deviendrait impossible.

    Le DERNIER relevé, pas le plus grand : une seule faute de frappe dans
    l'historique (636 367 000 m saisis le 05/10/2026 sur Cohésio 1 au lieu de
    6 367 000) bloquait pour toujours tout relevé de la machine. Chaque saisie
    ne porte que son propre compteur : le début au 01, la fin au 89 / 90, le
    relevé intermédiaire ailleurs."""
    row = conn.execute(
        """SELECT ctr FROM (
               SELECT date_operation, id,
                      CASE WHEN operation_code = '01'
                             THEN COALESCE(metrage_total_debut, metrage_prevu)
                           WHEN operation_code IN ('89', '90')
                             THEN COALESCE(metrage_total_fin, metrage_reel)
                           ELSE metrage_compteur END AS ctr
                 FROM production_data
                WHERE id <> ? AND COALESCE(est_annule,0)=0 AND trim(machine)=trim(?)
                  AND (date_operation < ? OR (date_operation = ? AND id < ?))
           ) WHERE ctr IS NOT NULL
           ORDER BY date_operation DESC, id DESC LIMIT 1""",
        (saisie_id, machine, date_operation, date_operation, saisie_id),
    ).fetchone()
    return row[0] if row else None


@router.put("/api/fabrication/saisie/{saisie_id}/compteur-fin-calage")
async def releve_compteur_fin_calage(saisie_id: int, request: Request):
    """Compteur machine relevé au « 03 Production » qui ferme un calage.

    Le compteur du début de dossier et celui de la fin existent depuis
    longtemps ; celui-ci manquait. La différence avec le relevé du début est la
    gâche de calage."""
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()
    try:
        m = float(str(body.get("metrage_compteur")).replace(",", "."))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Compteur invalide — un nombre de mètres.")
    if m < 0:
        raise HTTPException(status_code=400, detail="Compteur invalide — un nombre de mètres.")
    with get_db() as conn:
        row = conn.execute("SELECT * FROM production_data WHERE id=?", (saisie_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Saisie non trouvée")
        user_operateur = user.get("operateur_lie") or user.get("nom") or ""
        if not is_admin(user) and row["operateur"] != user_operateur:
            raise HTTPException(status_code=403, detail="Non autorisé")
        if str(row["operation_code"] or "").strip() != "03":
            raise HTTPException(status_code=409, detail="Cette saisie n'est pas une reprise de production.")
        dernier = _dernier_releve_avant(conn, saisie_id, row["date_operation"], row["machine"])
        if dernier is not None and m < float(dernier):
            raise HTTPException(
                status_code=400,
                detail=(f"Compteur invalide : le dernier relevé était à {int(dernier):,} m "
                        f"— la valeur saisie ({int(m):,} m) ne peut pas être inférieure.").replace(",", " "),
            )
        _controler_plafond(conn, saisie_id, m)
        conn.execute("UPDATE production_data SET metrage_compteur=? WHERE id=?", (m, saisie_id))
        # Le relevé se lit aussi en commentaire, sur la ligne de calage que ce
        # « Production » ferme (calage_cloture.ecrire_mention_fin_calage).
        try:
            from app.services.calage_cloture import ecrire_mention_fin_calage
            ecrire_mention_fin_calage(conn, saisie_id)
        except Exception:
            logger.exception("[fabrication] commentaire de fin de calage non écrit")
        machine = conn.execute(
            "SELECT id, dernier_metrage FROM machines WHERE trim(nom) = trim(?) OR trim(code) = trim(?) LIMIT 1",
            (row["machine"] or "", row["machine"] or ""),
        ).fetchone()
        if machine and (machine["dernier_metrage"] is None or m > float(machine["dernier_metrage"])):
            conn.execute("UPDATE machines SET dernier_metrage=? WHERE id=?", (m, machine["id"]))
        conn.commit()
    log_action(
        user=user, action="SAISIE", module="fabrication",
        objet=f"Compteur fin de calage · saisie {saisie_id} · {row['machine']}",
        detail={"metrage_compteur": m, "no_dossier": row["no_dossier"]},
        ip=request.client.host if request.client else None,
    )
    return {"success": True, "metrage_compteur": m}


@router.get("/api/fabrication/arrets-detectes")
def get_arrets_detectes(request: Request, machine_id: Optional[int] = None):
    """Arrêts du jour repérés par la machine, sans cause et au-delà du seuil
    de saisie, pour le conducteur connecté. Vide sur une machine sans
    automate branché."""
    user = get_current_user(request)
    _check_fab_access(user)
    from app.services import arrets_detectes
    with get_db() as conn:
        try:
            machine = _resolve_machine(user, {"machine_id": machine_id} if machine_id else {}, conn)
        except HTTPException:
            return {"actif": False, "arrets": [], "codes": []}
        operateur = None if is_admin(user) else (user.get("operateur_lie") or user.get("nom") or "")
        try:
            arrets_detectes.ecrire_auto(conn, machine["nom"])
        except Exception:
            pass      # l'écriture automatique ne bloque jamais la saisie
        out = arrets_detectes.a_saisir(conn, machine["nom"], operateur)
    out["machine"] = machine["nom"]
    return out


@router.post("/api/fabrication/arrets-detectes/saisir")
async def post_arret_detecte(request: Request):
    """Le conducteur donne la cause d'un arrêt détecté : la ligne « Arrêt à
    préciser » écrite par la machine la prend, ou, à défaut, l'arrêt et la
    reprise sont écrits dans sa saisie, aux heures de la machine."""
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()
    try:
        evenement_id = int(body.get("evenement_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Arrêt manquant.")
    code = str(body.get("code") or "").strip()
    commentaire = str(body.get("commentaire") or "").strip()[:500]
    from app.services import arrets_detectes
    auteur = (user.get("nom") or user.get("email") or "").strip()
    with get_db() as conn:
        machine = _resolve_machine(user, body, conn)
        operateur = None if is_admin(user) else (user.get("operateur_lie") or user.get("nom") or "")
        try:
            res = arrets_detectes.saisir(conn, machine["nom"], operateur, evenement_id, code, commentaire,
                                         auteur, datetime.now(_PARIS).replace(tzinfo=None))
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e))
    log_action(
        user=user, action="SAISIE", module="fabrication",
        objet=f"Arrêt détecté saisi · {machine['nom']} · {res['debut'][11:16]}",
        detail={"evenement_id": evenement_id, "code": code, "reprise": res["reprise"],
                "saisies": res["ids"], "no_dossier": res["no_dossier"]},
        ip=request.client.host if request.client else None,
    )
    return {"success": True, **res}


@router.get("/api/fabrication/calage-cloture")
def get_calage_cloture(request: Request, no_dossier: str = "", machine_id: Optional[int] = None):
    """Les trois heures du dossier de prod papier, pré-remplies depuis les
    saisies, pour l'écran Calage de la clôture."""
    user = get_current_user(request)
    _check_fab_access(user)
    if not no_dossier.strip():
        raise HTTPException(status_code=400, detail="Dossier manquant.")
    from app.services import calage_cloture
    with get_db() as conn:
        machine = _resolve_machine(user, {"machine_id": machine_id} if machine_id else {}, conn)
        out = calage_cloture.proposer(
            conn, no_dossier.strip(), machine["nom"],
            datetime.now(_PARIS).replace(tzinfo=None),
        )
    out["no_dossier"] = no_dossier.strip()
    out["machine"] = machine["nom"]
    return out


def _saisie_changement_outil(conn, saisie_id, user):
    """Charge une saisie de changement d'outil et vérifie qu'elle est bien à
    cet utilisateur. Rend (ligne, nature, machine)."""
    from app.services import outils as ref_outils

    row = conn.execute(
        "SELECT * FROM production_data WHERE id=?", (saisie_id,)
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Saisie non trouvée")
    user_operateur = user.get("operateur_lie") or user.get("nom") or ""
    if not is_admin(user) and row["operateur"] != user_operateur:
        raise HTTPException(status_code=403, detail="Non autorisé")
    outil_type = ref_outils.codes_par_type(conn).get(str(row["operation_code"] or "").strip())
    if not outil_type:
        raise HTTPException(
            status_code=409,
            detail="Cette saisie ne porte pas de changement d'outil.",
        )
    machine = conn.execute(
        "SELECT * FROM machines WHERE trim(nom) = trim(?) OR trim(code) = trim(?) LIMIT 1",
        (row["machine"] or "", row["machine"] or ""),
    ).fetchone()
    if not machine:
        raise HTTPException(status_code=409, detail="Machine de la saisie introuvable.")
    return row, outil_type, dict(machine)


def _outil_a_completer(conn, saisies_actives: list) -> Optional[dict]:
    """Changement d'outil laissé sans compteur ni outils (page rechargée,
    tablette éteinte) : la session le rend pour que le formulaire se rouvre.
    On ne passe pas à autre chose sans l'avoir complété ou annulé (retour du
    11/12/2026). Seulement s'il est la dernière saisie du conducteur."""
    if not saisies_actives:
        return None
    last = saisies_actives[-1]
    if last.get("outil_apres_id") is not None or not last.get("id"):
        return None
    try:
        from app.services import outils as ref_outils
        code = str(last.get("operation_code") or "").strip()
        outil_type = ref_outils.codes_par_type(conn).get(code)
        if not outil_type:
            return None
        machine = conn.execute(
            "SELECT * FROM machines WHERE trim(nom) = trim(?) OR trim(code) = trim(?) LIMIT 1",
            (last.get("machine") or "", last.get("machine") or ""),
        ).fetchone()
        if not machine:
            return None
        ctx = _contexte_changement_outil(conn, outil_type, dict(machine))
        ctx["saisie_id"] = last["id"]
        ctx["plafond"] = _plafond_releve(conn, last["id"])
        ctx["code"] = code
        ctx["label"] = str(last.get("operation") or "").split(" - ", 1)[-1] or code
        return ctx
    except Exception:
        logger.exception("[fabrication] changement d'outil à compléter illisible")
        return None


def _reprise_apres_changement(conn, row) -> Optional[dict]:
    """Opération à relancer quand un changement d'outil est complété (retour
    du 11/12/2026) : la machine produisait avant le changement, elle reprend
    la production, sans que le conducteur ait à la pointer. Rien si une saisie
    est déjà venue après le changement, ou si la machine n'était pas en
    production (calage : c'est au conducteur de déclarer la production)."""
    machine = row["machine"] or ""
    date_op = row["date_operation"] or ""
    apres = conn.execute(
        """SELECT 1 FROM production_data
            WHERE machine=? AND COALESCE(est_annule,0)=0
              AND (date_operation > ? OR (date_operation = ? AND id > ?))
            LIMIT 1""",
        (machine, date_op, date_op, row["id"]),
    ).fetchone()
    if apres:
        return None
    avant = conn.execute(
        """SELECT operation_code, operation, no_dossier FROM production_data
            WHERE machine=? AND COALESCE(est_annule,0)=0
              AND (date_operation < ? OR (date_operation = ? AND id < ?))
            ORDER BY date_operation DESC, id DESC LIMIT 1""",
        (machine, date_op, date_op, row["id"]),
    ).fetchone()
    if not avant:
        return None
    if (avant["no_dossier"] or "").strip() != (row["no_dossier"] or "").strip():
        return None
    from app.services.operations_config import load_operations_dict
    code = str(avant["operation_code"] or "").strip()
    entry = (load_operations_dict(conn) or {}).get(code) or {}
    if str(entry.get("category") or "").strip().lower() != "production":
        return None
    label = entry.get("label") or str(avant["operation"] or "").split(" - ", 1)[-1] or code
    return {"code": code, "label": label}


@router.get("/api/fabrication/saisie/{saisie_id}/changement-outil")
def get_changement_outil(saisie_id: int, request: Request):
    """Rouvrir le formulaire sur une saisie déjà partie (rafraîchissement de
    page, ou reprise d'un changement resté incomplet)."""
    user = get_current_user(request)
    _check_fab_access(user)
    with get_db() as conn:
        row, outil_type, machine = _saisie_changement_outil(conn, saisie_id, user)
        ctx = _contexte_changement_outil(conn, outil_type, machine, saisie_id)
        ctx["saisie_id"] = saisie_id
        ctx["deja_complete"] = row["outil_apres_id"] is not None
        ctx["plafond"] = _plafond_releve(conn, saisie_id)
        return ctx


@router.put("/api/fabrication/saisie/{saisie_id}/changement-outil")
async def completer_changement_outil(saisie_id: int, request: Request):
    """Complète la saisie partie au clic : compteur relevé, outil démonté,
    outil monté. C'est ici, et pas à la création, que le compteur machine
    avance — tant que le conducteur n'a pas validé, rien n'est acquis."""
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()

    def to_float(v):
        try:
            return float(str(v).replace(",", ".")) if v not in (None, "", "null") else None
        except Exception:
            return None

    def to_int(v):
        try:
            return int(v) if v not in (None, "", "null") else None
        except (TypeError, ValueError):
            return None

    m_ctr = to_float(body.get("metrage_compteur"))
    o_avant = to_int(body.get("outil_avant_id"))
    o_apres = to_int(body.get("outil_apres_id"))
    # « Signaler HS » coché sous l'outil démonté (décision du 08/12/2026).
    hs_avant = body.get("hs_avant") in (True, 1, "1", "true")
    hs_motif = str(body.get("hs_motif") or "").strip()[:1000] or None
    if hs_avant and not hs_motif:
        raise HTTPException(400, "Motif obligatoire pour signaler un outil HS.")

    with get_db() as conn:
        row, outil_type, machine = _saisie_changement_outil(conn, saisie_id, user)

        # Correction d'un changement déjà saisi : la trace précédente est
        # reconstruite, pas empilée. Ce que le conducteur avait écrit à la
        # main, lui, est conservé — c'est la seule partie qu'on ne sait pas
        # régénérer.
        commentaire = (row["commentaire"] or "").strip()
        if row["outil_apres_id"] is not None and " — " in commentaire:
            commentaire = commentaire.split(" — ", 1)[1].strip()
        elif row["outil_apres_id"] is not None:
            commentaire = ""

        # Le compteur ne se compare pas à `machines.dernier_metrage` quand une
        # saisie plus récente l'a déjà fait avancer : on compare au dernier
        # relevé ANTÉRIEUR à cette saisie, sinon corriger un changement de la
        # veille deviendrait impossible.
        dernier = _dernier_releve_avant(conn, saisie_id, row["date_operation"], row["machine"])
        if m_ctr is not None:
            _controler_plafond(conn, saisie_id, m_ctr)

        commentaire = _valider_changement_outil(
            conn, outil_type=outil_type, m_ctr=m_ctr,
            o_avant=o_avant, o_apres=o_apres,
            dernier_metrage=dernier, commentaire=commentaire,
            en_place=_en_place_machine(conn, outil_type, machine, saisie_id),
        )
        reprise = None
        if row["outil_apres_id"] is None:
            try:
                reprise = _reprise_apres_changement(conn, row)
            except Exception:
                logger.exception("[fabrication] reprise après changement d'outil illisible")
        conn.execute(
            """UPDATE production_data
                  SET metrage_compteur=?, outil_avant_id=?, outil_apres_id=?,
                      commentaire=?
                WHERE id=?""",
            (m_ctr, o_avant, o_apres, commentaire, saisie_id),
        )
        hs_signale = False
        if hs_avant and o_avant:
            # Dans la même transaction que la saisie, mais sans jamais la
            # bloquer : un signalement raté se refait depuis MyProd.
            try:
                from app.services import outils_parc
                hs_signale = outils_parc.signaler_hs(
                    conn, outil_id=o_avant, motif=hs_motif,
                    qui=(row["operateur"] or user.get("nom") or user.get("email") or ""),
                    saisie_id=saisie_id)
            except Exception:
                logger.exception("signalement HS de l'outil %s non enregistré", o_avant)
        # Le compteur machine n'avance que s'il monte : corriger une saisie
        # ancienne ne doit pas faire reculer le compteur d'aujourd'hui.
        actuel = machine.get("dernier_metrage")
        if actuel is None or m_ctr > float(actuel):
            conn.execute(
                "UPDATE machines SET dernier_metrage=? WHERE id=?",
                (m_ctr, machine["id"]),
            )
        conn.commit()
        maj = conn.execute(
            "SELECT * FROM production_data WHERE id=?", (saisie_id,)
        ).fetchone()
        saisie = dict(maj)
        _enrich_saisies_outils(conn, [saisie])
        if hs_signale:
            # Email au labo (11/12/2026) : après l'écriture, dans un fil à part.
            try:
                from app.services import outils as _ref_outils, outils_hs_email
                o = _ref_outils.get_outil(conn, o_avant) or {}
                outils_hs_email.prevenir(
                    type_cle=o.get("type_cle"),
                    type_label=_ref_outils.label_type(conn, o.get("type_cle")),
                    numero=o.get("numero") or "", libelle=o.get("label"),
                    motif=hs_motif,
                    qui=(row["operateur"] or user.get("nom") or user.get("email") or ""),
                    le=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                    machine=row["machine"], dossier=row["no_dossier"], depuis="saisie")
            except Exception:
                logger.exception("email HS de l'outil %s non envoyé", o_avant)

    log_action(
        user=user, action="SAISIE", module="fabrication",
        objet=f"Changement d'outil · saisie {saisie_id} · {row['machine']}",
        detail={"commentaire": commentaire, "hs_avant": hs_signale or None},
        ip=request.client.host if request.client else None,
    )
    return {"success": True, "saisie": saisie, "hs_signale": hs_signale, "reprise": reprise}


@router.delete("/api/fabrication/saisie/{saisie_id}/changement-outil")
def annuler_changement_outil(saisie_id: int, request: Request):
    """« Annuler » sur le formulaire : la saisie partie au clic n'aurait pas dû
    partir, on la retire. Strictement bornée — une saisie déjà complétée, ou
    d'un autre jour, ne se supprime pas par ce chemin : elle se corrige dans
    MyProd › Saisies, où la modification laisse une trace."""
    user = get_current_user(request)
    _check_fab_access(user)
    with get_db() as conn:
        row, _outil_type, _machine = _saisie_changement_outil(conn, saisie_id, user)
        if row["outil_apres_id"] is not None:
            raise HTTPException(
                status_code=409,
                detail="Ce changement est déjà enregistré — corrigez-le dans Saisies.",
            )
        if str(row["date_operation"] or "")[:10] != _today_prefix()[:10]:
            raise HTTPException(
                status_code=409,
                detail="Cette saisie n'est pas du jour — corrigez-la dans Saisies.",
            )
        conn.execute("DELETE FROM production_data WHERE id=?", (saisie_id,))
        conn.commit()

    log_action(
        user=user, action="DELETE", module="fabrication",
        objet=f"Changement d'outil abandonné · saisie {saisie_id} · {row['machine']}",
        detail={"operation": row["operation"], "date_operation": row["date_operation"]},
        ip=request.client.host if request.client else None,
    )
    return {"success": True}


@router.put("/api/fabrication/saisie/{saisie_id}/commentaire")
async def update_commentaire(saisie_id: int, request: Request):
    """Ajoute ou modifie le commentaire d'une saisie existante."""
    user = get_current_user(request)
    _check_fab_access(user)

    body = await request.json()
    commentaire = (body.get("commentaire") or "").strip() or None

    with get_db() as conn:
        ex = conn.execute(
            "SELECT * FROM production_data WHERE id=?", (saisie_id,)
        ).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Saisie non trouvée")

        # Opérateur : operateur_lie si défini, sinon nom de l'utilisateur
        user_operateur = user.get("operateur_lie") or user.get("nom") or ""
        if not is_admin(user) and ex["operateur"] != user_operateur:
            raise HTTPException(status_code=403, detail="Non autorisé")

        # Commentaire seul : ne pas renseigner modifie_* (badge « Corrigé » réservé
        # aux modifications de données de production dans MyProd > Saisies).
        conn.execute(
            """UPDATE production_data SET commentaire=? WHERE id=?""",
            (commentaire, saisie_id),
        )
        # Si cette saisie avait franchi un seuil d'arret, le commentaire qu'on
        # vient d'ecrire EST l'explication attendue : on la rattache pour que
        # le rapport de prod la porte, et pour que la demande cesse.
        try:
            from app.services.arret_seuils import enregistrer_explication
            enregistrer_explication(conn, saisie_id, commentaire or "")
        except Exception:
            pass
        conn.commit()

    log_action(
        user=user,
        action="UPDATE",
        module="fabrication",
        objet=f"Commentaire saisie #{saisie_id}",
        detail={"no_dossier": ex["no_dossier"], "operation_code": ex["operation_code"]},
        ip=request.client.host if request.client else None,
    )
    return {"success": True}

def _releve_precedent(conn, machine, date_operation, saisie_id=None):
    """Dernier relevé du compteur sur la machine avant `date_operation` :
    {ctr, date_operation}. `saisie_id` exclut la saisie elle-même et départage
    deux saisies à la même seconde ; sans lui (saisie pas encore insérée),
    toute saisie de cette seconde compte comme antérieure."""
    borne = saisie_id if saisie_id is not None else 2 ** 62
    return conn.execute(
        """SELECT ctr, date_operation FROM (
               SELECT date_operation, id,
                      CASE WHEN operation_code = '01'
                             THEN COALESCE(metrage_total_debut, metrage_prevu)
                           WHEN operation_code IN ('89', '90')
                             THEN COALESCE(metrage_total_fin, metrage_reel)
                           ELSE metrage_compteur END AS ctr
                 FROM production_data
                WHERE id <> ? AND COALESCE(est_annule,0)=0 AND trim(machine)=trim(?)
                  AND (date_operation < ? OR (date_operation = ? AND id < ?))
           ) WHERE ctr IS NOT NULL
           ORDER BY date_operation DESC, id DESC LIMIT 1""",
        (saisie_id if saisie_id is not None else -1, machine or "",
         date_operation, date_operation, borne),
    ).fetchone()


def _plafond_au(conn, machine, date_operation, saisie_id=None):
    """Le plus grand compteur qu'un relevé fait à `date_operation` peut
    porter : le relevé précédent sur la machine, plus ce que la machine a pu
    produire depuis, à `PROD_VITESSE_MAX_M_MIN`. Une demi-heure au moins,
    comme le contrôle du besoin matière (`_alerte_metrage`) : une pause courte
    entre deux relevés ne doit pas faire refuser un compteur juste.

    Un chiffre de trop au clavier (7 234 444 444 au lieu de 723 444 444) fait
    avancer le compteur de milliards de mètres : refusé ici, il ne part ni
    dans le compteur machine, ni dans le métrage des dossiers suivants.
    Rend None sans relevé antérieur — rien à quoi comparer."""
    prec = _releve_precedent(conn, machine, date_operation, saisie_id)
    if not prec:
        return None
    d0, d1 = parse_datetime(prec["date_operation"]), parse_datetime(date_operation)
    if not d0 or not d1:
        return None
    minutes = max((d1 - d0).total_seconds() / 60.0, 30.0)
    return {
        "plafond": float(prec["ctr"]) + PROD_VITESSE_MAX_M_MIN * minutes,
        "precedent": float(prec["ctr"]),
        "minutes": minutes,
        "vitesse_max": PROD_VITESSE_MAX_M_MIN,
    }


def _plafond_releve(conn, saisie_id):
    """`_plafond_au` pour une saisie déjà enregistrée."""
    row = conn.execute(
        "SELECT date_operation, machine FROM production_data WHERE id=?", (saisie_id,)
    ).fetchone()
    if not row:
        return None
    return _plafond_au(conn, row["machine"], row["date_operation"], saisie_id)


def _refuser_au_dela(pl, m):
    """Refuse un compteur que la machine n'a pas pu atteindre."""
    if pl is None or m is None or m <= pl["plafond"]:
        return
    fr = lambda v: f"{int(round(v)):,}".replace(",", " ")
    h = pl["minutes"] / 60.0
    duree = f"{int(round(pl['minutes']))} min" if h < 1 else f"{h:.1f} h".replace(".", ",")
    raise HTTPException(
        status_code=400,
        detail=(f"Compteur invraisemblable : {fr(m - pl['precedent'])} m depuis le relevé "
                f"précédent ({fr(pl['precedent'])} m) en {duree}, au-delà de "
                f"{fr(pl['vitesse_max'])} m/min. Vérifiez le nombre de chiffres — "
                f"au plus {fr(pl['plafond'])} m."),
    )


def _controler_plafond(conn, saisie_id, m):
    _refuser_au_dela(_plafond_releve(conn, saisie_id), m)


def _prochain_releve_apres(conn, saisie_id, date_operation, machine):
    """Premier relevé du compteur machine POSTÉRIEUR à une saisie — le
    pendant de `_dernier_releve_avant`, pour qu'une correction ne fasse pas
    passer le compteur au-dessus d'un relevé déjà saisi après elle."""
    row = conn.execute(
        """SELECT ctr FROM (
               SELECT date_operation, id,
                      CASE WHEN operation_code = '01'
                             THEN COALESCE(metrage_total_debut, metrage_prevu)
                           WHEN operation_code IN ('89', '90')
                             THEN COALESCE(metrage_total_fin, metrage_reel)
                           ELSE metrage_compteur END AS ctr
                 FROM production_data
                WHERE id <> ? AND COALESCE(est_annule,0)=0 AND trim(machine)=trim(?)
                  AND (date_operation > ? OR (date_operation = ? AND id > ?))
           ) WHERE ctr IS NOT NULL
           ORDER BY date_operation ASC, id ASC LIMIT 1""",
        (saisie_id, machine, date_operation, date_operation, saisie_id),
    ).fetchone()
    return row[0] if row else None


# Le relevé que porte chaque saisie, selon son code : la colonne écrite, et
# celle qui la remplace quand elle est vide (anciennes saisies).
_CHAMPS_METRAGE = {
    "debut": ("metrage_total_debut", "metrage_prevu"),
    "fin": ("metrage_total_fin", "metrage_reel"),
    "compteur": ("metrage_compteur", None),
}


def _champs_metrage_permis(code: str) -> tuple:
    code = str(code or "").strip()
    if code == "01":
        return ("debut",)
    if code == "89":
        return ("fin",)
    if code == "90":
        return ("debut", "fin")
    return ("compteur",)


@router.put("/api/fabrication/saisie/{saisie_id}/metrage")
async def corriger_metrage_saisie(saisie_id: int, request: Request):
    """Le conducteur corrige le compteur relevé sur une de ses saisies.

    Seul le relevé bouge — ni l'heure, ni l'opération, ni le dossier : le reste
    se corrige dans MyProd › Saisies. La valeur doit rester entre le relevé
    précédent et le suivant sur la machine, sinon la production calculée entre
    deux saisies deviendrait négative. La correction est marquée (modifie_*)
    comme toute correction de donnée de production."""
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()
    champ = str(body.get("champ") or "").strip()
    try:
        m = float(str(body.get("valeur")).replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Métrage invalide — un nombre de mètres.")
    if m < 0:
        raise HTTPException(status_code=400, detail="Métrage invalide — un nombre de mètres.")

    fr = lambda v: f"{int(round(float(v))):,}".replace(",", " ")
    with get_db() as conn:
        ex = conn.execute("SELECT * FROM production_data WHERE id=?", (saisie_id,)).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Saisie non trouvée")
        user_operateur = user.get("operateur_lie") or user.get("nom") or ""
        if not is_admin(user) and ex["operateur"] != user_operateur:
            raise HTTPException(status_code=403, detail="Non autorisé")
        if int(ex["est_annule"] or 0):
            raise HTTPException(status_code=409, detail="Saisie annulée avec le dossier — modification impossible.")
        if str(ex["operation_code"] or "").strip() == "03":
            # La fin de calage réécrit aussi la mention de la ligne de calage.
            raise HTTPException(status_code=409, detail="Fin de calage : passer par le relevé de fin de calage.")
        permis = _champs_metrage_permis(ex["operation_code"])
        if champ not in permis:
            raise HTTPException(status_code=400, detail="Ce relevé ne se corrige pas sur cette saisie.")
        col, repli = _CHAMPS_METRAGE[champ]
        avant = ex[col] if ex[col] is not None else (ex[repli] if repli else None)

        prec = _dernier_releve_avant(conn, saisie_id, ex["date_operation"], ex["machine"])
        suiv = _prochain_releve_apres(conn, saisie_id, ex["date_operation"], ex["machine"])
        # Annulation : début et fin sur la même ligne, le début doit rester dessous.
        if champ == "fin":
            deb = ex["metrage_total_debut"] if ex["metrage_total_debut"] is not None else ex["metrage_prevu"]
            if deb is not None and str(ex["operation_code"] or "").strip() == "90":
                prec = max(float(prec), float(deb)) if prec is not None else float(deb)
        if champ == "debut" and str(ex["operation_code"] or "").strip() == "90":
            fin = ex["metrage_total_fin"] if ex["metrage_total_fin"] is not None else ex["metrage_reel"]
            if fin is not None:
                suiv = min(float(suiv), float(fin)) if suiv is not None else float(fin)
        if prec is not None and m < float(prec):
            raise HTTPException(
                status_code=400,
                detail=f"Métrage trop petit : le relevé précédent sur la machine est à {fr(prec)} m.",
            )
        if suiv is not None and m > float(suiv):
            raise HTTPException(
                status_code=400,
                detail=f"Métrage trop grand : le relevé suivant sur la machine est à {fr(suiv)} m.",
            )
        _controler_plafond(conn, saisie_id, m)

        # Changement d'outil : la trace du commentaire cite le compteur.
        commentaire = ex["commentaire"]
        if champ == "compteur" and commentaire and avant is not None:
            commentaire = commentaire.replace(f"compteur {fr(avant)} m", f"compteur {fr(m)} m", 1)

        note = f"Métrage corrigé au poste : {fr(avant) if avant is not None else '—'} → {fr(m)} m"
        conn.execute(
            f"""UPDATE production_data SET {col}=?, commentaire=?,
                       modifie_par=?, modifie_le=?, modifie_note=?
                 WHERE id=?""",
            (m, commentaire, user.get("email"), datetime.now().isoformat(), note, saisie_id),
        )
        try:
            from app.routers.saisies import _recaler_compteur_machine
            _recaler_compteur_machine(conn, ex["machine"])
        except Exception:
            logger.exception("[fabrication] recalage du compteur machine après correction")
        conn.commit()

    log_action(
        user=user, action="UPDATE", module="fabrication",
        objet=f"Métrage saisie #{saisie_id} · {ex['machine']}",
        detail={"no_dossier": ex["no_dossier"], "operation_code": ex["operation_code"],
                "champ": col, "avant": avant, "apres": m},
        ip=request.client.host if request.client else None,
    )
    return {"success": True, "champ": champ, "valeur": m}


# ─── Endpoints repiquage (code 03 sur machine Repiquage) ──────────────────────


def _is_machine_repiquage(name) -> bool:
    n = (str(name or "")).lower().strip()
    n = (n.replace("é", "e").replace("è", "e").replace("ê", "e")
          .replace("à", "a").replace("â", "a")
          .replace("î", "i").replace("ô", "o"))
    # Forme NFC simple (les accents passent aussi via chars composes)
    n = n.replace("é", "e").replace("è", "e").replace("ê", "e")
    n = n.replace("à", "a").replace("â", "a")
    n = n.replace("î", "i").replace("ô", "o")
    # Le type du poste (machines.type) décide ; le nom ne sert plus qu'à
    # retrouver le poste. Base sans la colonne : ancienne règle de nom.
    return _mtype.est_repiquage_nom_global(name)


@router.patch("/api/fabrication/saisie/{saisie_id}/repiquage")
async def update_saisie_repiquage(saisie_id: int, request: Request):
    """Modifie qte etiquettes + commentaire d'une saisie repiquage (code 03 sur machine Repiquage).

    Reserve a l'auteur de la saisie (ou admin). Refuse les autres saisies.
    """
    user = get_current_user(request)
    _check_fab_access(user)

    body = await request.json()
    qte_raw = body.get("qte_etiquettes")
    cartons_raw = body.get("nb_cartons")
    commentaire = (body.get("commentaire") or "").strip() or None

    try:
        qte = float(str(qte_raw).replace(",", ".")) if qte_raw not in (None, "", "null") else None
    except Exception:
        raise HTTPException(status_code=400, detail="Quantite d'etiquettes invalide")
    if qte is None or qte < 0:
        raise HTTPException(status_code=400, detail="Quantite d'etiquettes invalide")

    cartons = None
    if cartons_raw not in (None, "", "null"):
        try:
            cartons = int(float(str(cartons_raw).replace(",", ".")))
        except Exception:
            raise HTTPException(status_code=400, detail="Nombre de cartons invalide")
        if cartons < 0:
            raise HTTPException(status_code=400, detail="Nombre de cartons invalide")

    with get_db() as conn:
        ex = conn.execute(
            "SELECT * FROM production_data WHERE id=?", (saisie_id,)
        ).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Saisie non trouvee")
        op_code = (ex["operation_code"] or "").strip()
        if op_code != "03" or not _is_machine_repiquage(ex["machine"]):
            raise HTTPException(
                status_code=400,
                detail="Cet endpoint est reserve aux saisies repiquage (code 03 sur machine Repiquage)",
            )

        user_operateur = user.get("operateur_lie") or user.get("nom") or ""
        if not is_admin(user) and ex["operateur"] != user_operateur:
            raise HTTPException(status_code=403, detail="Non autorise")

        now_iso = datetime.now(_PARIS).strftime("%Y-%m-%dT%H:%M:%S")
        if cartons is not None:
            conn.execute(
                """UPDATE production_data
                   SET quantite_traitee=?, nb_cartons=?, commentaire=?,
                       modifie_par=?, modifie_le=?, modifie_note=?
                   WHERE id=?""",
                (
                    qte,
                    cartons,
                    commentaire,
                    user.get("nom") or user.get("email") or "",
                    now_iso,
                    "Modification saisie repiquage",
                    saisie_id,
                ),
            )
        else:
            conn.execute(
                """UPDATE production_data
                   SET quantite_traitee=?, commentaire=?,
                       modifie_par=?, modifie_le=?, modifie_note=?
                   WHERE id=?""",
                (
                    qte,
                    commentaire,
                    user.get("nom") or user.get("email") or "",
                    now_iso,
                    "Modification saisie repiquage",
                    saisie_id,
                ),
            )
        conn.commit()

    log_action(
        user=user,
        action="UPDATE",
        module="fabrication",
        objet=f"Saisie repiquage #{saisie_id} modifiee",
        detail={"no_dossier": ex["no_dossier"], "qte_etiquettes": qte, "nb_cartons": cartons},
        ip=request.client.host if request.client else None,
    )
    return {"success": True}


@router.delete("/api/fabrication/saisie/{saisie_id}/repiquage")
def delete_saisie_repiquage(saisie_id: int, request: Request):
    """Supprime une saisie repiquage (code 03 sur machine Repiquage).

    Reserve a l'auteur de la saisie (ou admin). Refuse les autres saisies.
    """
    user = get_current_user(request)
    _check_fab_access(user)

    with get_db() as conn:
        ex = conn.execute(
            "SELECT * FROM production_data WHERE id=?", (saisie_id,)
        ).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Saisie non trouvee")
        op_code = (ex["operation_code"] or "").strip()
        if op_code != "03" or not _is_machine_repiquage(ex["machine"]):
            raise HTTPException(
                status_code=400,
                detail="Cet endpoint est reserve aux saisies repiquage (code 03 sur machine Repiquage)",
            )

        user_operateur = user.get("operateur_lie") or user.get("nom") or ""
        if not is_admin(user) and ex["operateur"] != user_operateur:
            raise HTTPException(status_code=403, detail="Non autorise")

        conn.execute("DELETE FROM production_data WHERE id=?", (saisie_id,))
        conn.commit()

    log_action(
        user=user,
        action="DELETE",
        module="fabrication",
        objet=f"Saisie repiquage #{saisie_id} supprimee",
        detail={"no_dossier": ex["no_dossier"]},
        ip=request.client.host if request.client else None,
    )
    return {"success": True}


# -- Helpers compteur cartons repiquage --------------------------------------

# Filtre SQL pour ne considerer que les saisies repiquage (toutes variantes
# de nom de machine "Repiquage" / "rep" / etc.) Evite que des saisies code 03
# d'autres machines polluent les compteurs.
def _rep_machine_filter() -> str:
    # Saisies d'un poste de type « repiquage » (machines.type).
    return "(" + _mtype.sql_nom_repiquage_global("machine") + ")"


def _rep_get_equipe_members(conn, operateur: str):
    """Renvoie la liste des noms d'operateurs de l'equipe matin/aprem
    a laquelle appartient `operateur` aujourd'hui sur la machine Repiquage.

    Lit rh_planning_postes pour la semaine ISO en cours, machine 'Repiquage',
    et retourne la liste des user_nom du meme creneau (matin ou aprem) que
    l'operateur, le jour de la semaine etant inclus dans le bitmask `jours`.

    Renvoie None si l'operateur n'est pas trouve dans le planning (fallback).
    """
    if not operateur:
        return None
    today = date.today()
    try:
        iso_year, iso_week, iso_weekday = today.isocalendar()
    except (ValueError, AttributeError):
        return None
    semaine = f"{iso_year}-W{iso_week:02d}"
    day_bit = 1 << (iso_weekday - 1)  # 1..7, Lun=bit0

    # Trouver le machine_id Repiquage
    mach = conn.execute(
        "SELECT m.id FROM machines m WHERE m.actif=1 AND "
        + _mtype.sql_machine_repiquage(conn, "m") + " ORDER BY m.id"
    ).fetchone()
    if not mach:
        return None
    repiquage_machine_id = int(mach["id"])

    # 1) Trouver le creneau de l'operateur courant
    row = conn.execute(
        """SELECT p.creneau, p.jours
           FROM rh_planning_postes p
           JOIN users u ON u.id = p.user_id
           WHERE p.semaine = ? AND p.machine_id = ?
             AND trim(lower(u.nom)) = trim(lower(?))""",
        (semaine, repiquage_machine_id, operateur),
    ).fetchone()
    if not row:
        return None
    creneau = (row["creneau"] or "").strip()
    jours = int(row["jours"] or 0)
    if not (jours & day_bit):
        return None  # operateur present cette semaine mais pas ce jour

    # 2) Lister les operateurs sur le meme creneau ce jour-la
    members = conn.execute(
        """SELECT DISTINCT u.nom
           FROM rh_planning_postes p
           JOIN users u ON u.id = p.user_id
           WHERE p.semaine = ? AND p.machine_id = ?
             AND p.creneau = ?
             AND (p.jours & ?) != 0""",
        (semaine, repiquage_machine_id, creneau, day_bit),
    ).fetchall()
    noms = [m["nom"] for m in members if m["nom"]]
    if not noms:
        return None
    return noms


def _rep_today_isoformat() -> str:
    return datetime.now(_PARIS).strftime("%Y-%m-%dT%H:%M:%S")


def _rep_get_carton_courant(conn, no_dossier: str, operateur: str) -> int:
    row = conn.execute(
        "SELECT nb_etiquettes FROM repiquage_carton_courant "
        "WHERE no_dossier=? AND operateur=?",
        (no_dossier, operateur),
    ).fetchone()
    return int(row["nb_etiquettes"]) if row else 0


def _rep_set_carton_courant(conn, no_dossier: str, operateur: str, nb: int) -> None:
    now = _rep_today_isoformat()
    if nb <= 0:
        conn.execute(
            "DELETE FROM repiquage_carton_courant "
            "WHERE no_dossier=? AND operateur=?",
            (no_dossier, operateur),
        )
        return
    conn.execute(
        """INSERT INTO repiquage_carton_courant
              (no_dossier, operateur, nb_etiquettes, updated_at)
           VALUES (?, ?, ?, ?)
           ON CONFLICT(no_dossier, operateur) DO UPDATE SET
              nb_etiquettes=excluded.nb_etiquettes,
              updated_at=excluded.updated_at""",
        (no_dossier, operateur, int(nb), now),
    )


def _rep_get_etiq_par_carton(conn, no_dossier: str):
    # Priorite : l'entry sur la machine Repiquage (joint sur machines.nom).
    # Si pas trouve sur Repiquage, fallback sur n'importe quel entry du dossier
    # ayant le param defini (utile si Repiquage n'a pas l'entry mais que
    # l'admin a saisi le param ailleurs).
    row = conn.execute(
        "SELECT pe.etiquettes_par_carton FROM planning_entries pe "
        "LEFT JOIN machines m ON m.id = pe.machine_id "
        "WHERE trim(pe.reference) = trim(?) "
        "AND " + _mtype.sql_machine_repiquage(conn, "m") + " "
        "AND pe.etiquettes_par_carton IS NOT NULL "
        "ORDER BY pe.id DESC LIMIT 1",
        (no_dossier,),
    ).fetchone()
    if not row or row["etiquettes_par_carton"] is None:
        # Fallback : n'importe quel entry avec param defini
        row = conn.execute(
            "SELECT etiquettes_par_carton FROM planning_entries "
            "WHERE trim(reference) = trim(?) AND etiquettes_par_carton IS NOT NULL "
            "ORDER BY id DESC LIMIT 1",
            (no_dossier,),
        ).fetchone()
    if not row or row["etiquettes_par_carton"] is None:
        return None
    try:
        v = int(row["etiquettes_par_carton"])
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def _rep_get_or_create_saisie_03(conn, operateur: str, no_dossier: str, machine_name: str):
    today = _today_prefix()
    today_fr = date.today().strftime("%d/%m/%Y")
    sql = (
        "SELECT * FROM production_data "
        "WHERE trim(operateur)=trim(?) AND trim(no_dossier)=trim(?) "
        "  AND operation_code='03' AND " + _rep_machine_filter() + " "
        "  AND (date_operation LIKE ? OR date_operation LIKE ?) "
        "ORDER BY id DESC LIMIT 1"
    )
    row = conn.execute(sql, (operateur, no_dossier, today + "%", today_fr + "%")).fetchone()
    if row:
        return dict(row)

    pe_row = conn.execute(
        "SELECT client, description FROM planning_entries "
        "WHERE trim(reference)=trim(?) LIMIT 1",
        (no_dossier,),
    ).fetchone()
    client = (pe_row["client"] if pe_row else None) or None
    designation = (pe_row["description"] if pe_row else None) or None

    now_iso = _rep_today_isoformat()
    cur = conn.execute(
        """INSERT INTO production_data
           (operateur, date_operation, operation, operation_code,
            operation_severity, operation_category, machine,
            no_dossier, client, designation,
            quantite_a_traiter, quantite_traitee, nb_cartons,
            service, data, est_manuel)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
        (
            operateur, now_iso, "03 - Production", "03",
            "info", "production", machine_name,
            no_dossier, client, designation,
            0, 0, 0,
            "fabrication",
            json.dumps(
                {"operateur": operateur, "no_dossier": no_dossier,
                 "machine": machine_name, "source": "repiquage"},
                default=str,
            ),
        ),
    )
    new_id = cur.lastrowid
    try:
        from app.services.lien_saisie_planning import rattacher
        rattacher(conn, new_id)
    except Exception:
        pass
    return {
        "id": new_id,
        "operateur": operateur,
        "no_dossier": no_dossier,
        "machine": machine_name,
        "quantite_traitee": 0,
        "nb_cartons": 0,
    }


def _rep_increment_saisie_03(conn, saisie_id: int, delta_etiq: int, delta_cartons: int) -> None:
    if delta_etiq == 0 and delta_cartons == 0:
        return
    now_iso = _rep_today_isoformat()
    conn.execute(
        """UPDATE production_data
           SET quantite_traitee = COALESCE(quantite_traitee, 0) + ?,
               nb_cartons = COALESCE(nb_cartons, 0) + ?,
               modifie_le = ?
           WHERE id=?""",
        (delta_etiq, delta_cartons, now_iso, saisie_id),
    )


def _rep_aggregate(conn, no_dossier: str, operateur: str, today_only: bool):
    """Renvoie (nb_cartons, qte_etiq) sur le dossier - machine Repiquage.

    Compteur "jour" : limite a l'equipe (matin/aprem) de l'operateur courant
    via le planning_rh. Fallback : tous operateurs si l'operateur n'est pas
    trouve dans le planning ce jour-la.
    Compteur "cumul" : toutes dates, tous operateurs.
    Garanti par construction : Jour <= Cumul.
    """
    today = _today_prefix()
    today_fr = date.today().strftime("%d/%m/%Y")
    if today_only:
        equipe = _rep_get_equipe_members(conn, operateur)
        if equipe:
            placeholders = ",".join(["?"] * len(equipe))
            sql = (
                "SELECT COALESCE(SUM(nb_cartons),0) AS c, "
                "       COALESCE(SUM(quantite_traitee),0) AS e "
                "FROM production_data "
                "WHERE trim(no_dossier)=trim(?) AND operation_code='03' "
                "  AND " + _rep_machine_filter() + " "
                "  AND (date_operation LIKE ? OR date_operation LIKE ?) "
                "  AND trim(lower(operateur)) IN (" + placeholders + ")"
            )
            params = [no_dossier, today + "%", today_fr + "%"]
            params.extend([str(n).strip().lower() for n in equipe])
            row = conn.execute(sql, params).fetchone()
        else:
            # Fallback : pas d'equipe identifiee, on prend tout le jour
            sql = (
                "SELECT COALESCE(SUM(nb_cartons),0) AS c, "
                "       COALESCE(SUM(quantite_traitee),0) AS e "
                "FROM production_data "
                "WHERE trim(no_dossier)=trim(?) AND operation_code='03' "
                "  AND " + _rep_machine_filter() + " "
                "  AND (date_operation LIKE ? OR date_operation LIKE ?)"
            )
            row = conn.execute(sql, (no_dossier, today + "%", today_fr + "%")).fetchone()
    else:
        sql = (
            "SELECT COALESCE(SUM(nb_cartons),0) AS c, "
            "       COALESCE(SUM(quantite_traitee),0) AS e "
            "FROM production_data "
            "WHERE trim(no_dossier)=trim(?) AND operation_code='03' "
            "  AND " + _rep_machine_filter()
        )
        row = conn.execute(sql, (no_dossier,)).fetchone()
    return int(row["c"] or 0), int(row["e"] or 0)


def _rep_operateur(user: dict) -> str:
    op = (user.get("operateur_lie") or "").strip()
    if not op:
        op = (user.get("nom") or "").strip()
    if not op:
        raise HTTPException(
            status_code=400,
            detail="Compte sans nom — contactez un administrateur",
        )
    return op


# -- Endpoints compteur cartons repiquage ------------------------------------

@router.get("/api/fabrication/repiquage/carton-courant")
def get_carton_courant(request: Request, no_dossier: str):
    """Renvoie l'etat du carton courant + agregats jour/cumul pour ce dossier."""
    user = get_current_user(request)
    _check_fab_access(user)
    no_dossier = (no_dossier or "").strip()
    if not no_dossier:
        raise HTTPException(400, "no_dossier requis")

    operateur = _rep_operateur(user)
    with get_db() as conn:
        nb_courant = _rep_get_carton_courant(conn, no_dossier, operateur)
        etiq_par_carton = _rep_get_etiq_par_carton(conn, no_dossier)
        jour_c, jour_e = _rep_aggregate(conn, no_dossier, operateur, today_only=True)
        cum_c, cum_e = _rep_aggregate(conn, no_dossier, operateur, today_only=False)
        pe = conn.execute(
            "SELECT reference, client, description "
            "FROM planning_entries WHERE trim(reference)=trim(?) LIMIT 1",
            (no_dossier,),
        ).fetchone()
        dossier_info = dict(pe) if pe else None

    return {
        "no_dossier": no_dossier,
        "operateur": operateur,
        "nb_etiquettes_courant": nb_courant,
        "etiquettes_par_carton": etiq_par_carton,
        "jour": {"nb_cartons": jour_c, "qte_etiq": jour_e},
        "cumul": {"nb_cartons": cum_c, "qte_etiq": cum_e},
        "dossier": dossier_info,
    }


@router.post("/api/fabrication/repiquage/incrementer-carton-courant")
async def incrementer_carton_courant(request: Request):
    """Ajoute N etiquettes dans le carton courant.

    Si le total atteint/depasse `etiquettes_par_carton`, ferme automatiquement
    les cartons complets et reporte le reliquat dans le nouveau carton courant.
    """
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()

    no_dossier = (body.get("no_dossier") or "").strip()
    if not no_dossier:
        raise HTTPException(400, "no_dossier requis")
    try:
        delta = int(body.get("delta") or 0)
    except (TypeError, ValueError):
        raise HTTPException(400, "delta invalide")
    if delta <= 0:
        raise HTTPException(400, "delta doit etre positif")

    operateur = _rep_operateur(user)
    with get_db() as conn:
        machine_obj = _resolve_machine(user, body, conn)
        etiq_par_carton = _rep_get_etiq_par_carton(conn, no_dossier)
        nb_courant = _rep_get_carton_courant(conn, no_dossier, operateur)
        new_total = nb_courant + delta

        if etiq_par_carton and etiq_par_carton > 0:
            nb_cartons_fermes = new_total // etiq_par_carton
            reliquat = new_total % etiq_par_carton
        else:
            # Pas de parametrage : on accumule sans jamais fermer auto
            nb_cartons_fermes = 0
            reliquat = new_total

        if nb_cartons_fermes > 0:
            saisie = _rep_get_or_create_saisie_03(
                conn, operateur, no_dossier, machine_obj["nom"]
            )
            _rep_increment_saisie_03(
                conn,
                saisie["id"],
                nb_cartons_fermes * (etiq_par_carton or 0),
                nb_cartons_fermes,
            )

        _rep_set_carton_courant(conn, no_dossier, operateur, reliquat)
        conn.commit()

        jour_c, jour_e = _rep_aggregate(conn, no_dossier, operateur, today_only=True)
        cum_c, cum_e = _rep_aggregate(conn, no_dossier, operateur, today_only=False)

    log_action(
        user=user,
        action="UPDATE",
        module="fabrication",
        objet=f"Repiquage +{delta} etiq dossier {no_dossier}",
        detail={
            "delta_etiq": delta,
            "cartons_fermes_auto": nb_cartons_fermes,
            "reliquat": reliquat,
        },
        ip=request.client.host if request.client else None,
    )
    return {
        "success": True,
        "nb_etiquettes_courant": reliquat,
        "cartons_fermes_auto": nb_cartons_fermes,
        "etiquettes_par_carton": etiq_par_carton,
        "jour": {"nb_cartons": jour_c, "qte_etiq": jour_e},
        "cumul": {"nb_cartons": cum_c, "qte_etiq": cum_e},
    }


@router.post("/api/fabrication/repiquage/ajouter-cartons-complets")
async def ajouter_cartons_complets(request: Request):
    """Ajoute N cartons complets a la saisie du jour sans toucher au carton courant.

    Correspond au geste "+1 carton" choisi "Continuer quand meme" dans le modal.
    Necessite que etiquettes_par_carton soit defini.
    """
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()

    no_dossier = (body.get("no_dossier") or "").strip()
    if not no_dossier:
        raise HTTPException(400, "no_dossier requis")
    try:
        nb = int(body.get("nb") or 0)
    except (TypeError, ValueError):
        raise HTTPException(400, "nb invalide")
    if nb <= 0:
        raise HTTPException(400, "nb doit etre positif")

    operateur = _rep_operateur(user)
    with get_db() as conn:
        machine_obj = _resolve_machine(user, body, conn)
        etiq_par_carton = _rep_get_etiq_par_carton(conn, no_dossier)
        if not etiq_par_carton or etiq_par_carton <= 0:
            raise HTTPException(
                400,
                "Parametrage 'etiquettes par carton' manquant pour ce dossier. "
                "Definissez-le avant d'utiliser ce mode.",
            )

        saisie = _rep_get_or_create_saisie_03(
            conn, operateur, no_dossier, machine_obj["nom"]
        )
        _rep_increment_saisie_03(
            conn, saisie["id"], nb * etiq_par_carton, nb,
        )
        conn.commit()

        nb_courant = _rep_get_carton_courant(conn, no_dossier, operateur)
        jour_c, jour_e = _rep_aggregate(conn, no_dossier, operateur, today_only=True)
        cum_c, cum_e = _rep_aggregate(conn, no_dossier, operateur, today_only=False)

    log_action(
        user=user,
        action="UPDATE",
        module="fabrication",
        objet=f"Repiquage +{nb} cartons dossier {no_dossier}",
        detail={"nb_cartons": nb, "etiq_par_carton": etiq_par_carton},
        ip=request.client.host if request.client else None,
    )
    return {
        "success": True,
        "nb_etiquettes_courant": nb_courant,
        "etiquettes_par_carton": etiq_par_carton,
        "jour": {"nb_cartons": jour_c, "qte_etiq": jour_e},
        "cumul": {"nb_cartons": cum_c, "qte_etiq": cum_e},
    }


@router.post("/api/fabrication/repiquage/fermer-carton-courant")
async def fermer_carton_courant(request: Request):
    """Ferme le carton courant en le considerant comme plein.

    Geste "+1 carton" choisi "Fermer le carton" dans le modal : l'operateur
    declare qu'il vient de finir les etiquettes manquantes. On ajoute le
    complement (etiquettes_par_carton - nb_courant) puis +1 carton ferme.
    Necessite que etiquettes_par_carton soit defini.
    """
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()

    no_dossier = (body.get("no_dossier") or "").strip()
    if not no_dossier:
        raise HTTPException(400, "no_dossier requis")

    operateur = _rep_operateur(user)
    with get_db() as conn:
        machine_obj = _resolve_machine(user, body, conn)
        etiq_par_carton = _rep_get_etiq_par_carton(conn, no_dossier)
        if not etiq_par_carton or etiq_par_carton <= 0:
            raise HTTPException(
                400,
                "Parametrage 'etiquettes par carton' manquant pour ce dossier.",
            )

        nb_courant = _rep_get_carton_courant(conn, no_dossier, operateur)
        if nb_courant >= etiq_par_carton:
            # Pathologique : courant >= seuil. On clipote a etiq_par_carton.
            nb_courant = etiq_par_carton

        delta_etiq_a_ajouter = etiq_par_carton  # total du carton ferme
        # Note : les nb_courant etiq deja "presentes" dans le courant viennent
        # uniquement d'incrementer-carton-courant qui ne les a PAS encore
        # comptees dans production_data. On les ajoute donc maintenant.

        saisie = _rep_get_or_create_saisie_03(
            conn, operateur, no_dossier, machine_obj["nom"]
        )
        _rep_increment_saisie_03(
            conn, saisie["id"], delta_etiq_a_ajouter, 1,
        )
        _rep_set_carton_courant(conn, no_dossier, operateur, 0)
        conn.commit()

        jour_c, jour_e = _rep_aggregate(conn, no_dossier, operateur, today_only=True)
        cum_c, cum_e = _rep_aggregate(conn, no_dossier, operateur, today_only=False)

    log_action(
        user=user,
        action="UPDATE",
        module="fabrication",
        objet=f"Repiquage fermeture carton dossier {no_dossier}",
        detail={
            "etiq_completees": etiq_par_carton - nb_courant,
            "nb_courant_avant": nb_courant,
            "etiq_par_carton": etiq_par_carton,
        },
        ip=request.client.host if request.client else None,
    )
    return {
        "success": True,
        "nb_etiquettes_courant": 0,
        "etiquettes_par_carton": etiq_par_carton,
        "jour": {"nb_cartons": jour_c, "qte_etiq": jour_e},
        "cumul": {"nb_cartons": cum_c, "qte_etiq": cum_e},
    }


@router.post("/api/fabrication/repiquage/retirer-carton-complet")
async def retirer_carton_complet(request: Request):
    """Retire 1 carton complet de la saisie du jour (geste -1 carton).

    Refuse si la saisie du jour est a 0 carton (rien a retirer).
    Decremente quantite_traitee et nb_cartons de la ligne 03 du jour.
    """
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()

    no_dossier = (body.get("no_dossier") or "").strip()
    if not no_dossier:
        raise HTTPException(400, "no_dossier requis")

    operateur = _rep_operateur(user)
    with get_db() as conn:
        machine_obj = _resolve_machine(user, body, conn)
        etiq_par_carton = _rep_get_etiq_par_carton(conn, no_dossier)
        if not etiq_par_carton or etiq_par_carton <= 0:
            raise HTTPException(
                400,
                "Parametrage 'etiquettes par carton' manquant pour ce dossier.",
            )

        today = _today_prefix()
        today_fr = date.today().strftime("%d/%m/%Y")
        sql_ret = (
            "SELECT id, nb_cartons, quantite_traitee FROM production_data "
            "WHERE trim(operateur)=trim(?) AND trim(no_dossier)=trim(?) "
            "  AND operation_code='03' AND " + _rep_machine_filter() + " "
            "  AND (date_operation LIKE ? OR date_operation LIKE ?) "
            "ORDER BY id DESC LIMIT 1"
        )
        row = conn.execute(
            sql_ret, (operateur, no_dossier, today + "%", today_fr + "%")
        ).fetchone()
        if not row or int(row["nb_cartons"] or 0) <= 0:
            raise HTTPException(
                400,
                "Aucun carton a retirer aujourd'hui pour ce dossier.",
            )

        _rep_increment_saisie_03(
            conn, int(row["id"]), -etiq_par_carton, -1,
        )
        conn.commit()

        nb_courant = _rep_get_carton_courant(conn, no_dossier, operateur)
        jour_c, jour_e = _rep_aggregate(conn, no_dossier, operateur, today_only=True)
        cum_c, cum_e = _rep_aggregate(conn, no_dossier, operateur, today_only=False)

    log_action(
        user=user,
        action="UPDATE",
        module="fabrication",
        objet=f"Repiquage -1 carton dossier {no_dossier}",
        detail={"etiq_retirees": etiq_par_carton},
        ip=request.client.host if request.client else None,
    )
    return {
        "success": True,
        "nb_etiquettes_courant": nb_courant,
        "etiquettes_par_carton": etiq_par_carton,
        "jour": {"nb_cartons": jour_c, "qte_etiq": jour_e},
        "cumul": {"nb_cartons": cum_c, "qte_etiq": cum_e},
    }


@router.post("/api/fabrication/repiquage/ajuster-compteur")
async def ajuster_compteur(request: Request):
    """Ajuste manuellement le compteur jour ou cumul (admin uniquement).

    Body : {no_dossier, scope: 'jour'|'cumul', nb_cartons_cible: int}
    - scope='jour'  : ajuste la saisie 03 du jour de l'operateur (modifie ses cartons)
    - scope='cumul' : cree une ligne d'ajustement (positif ou negatif) datee
                       d'aujourd'hui pour atteindre la valeur cible sur le dossier.

    L'ajustement est trace via une saisie 03 marquee dans le commentaire.
    """
    user = get_current_user(request)
    if not is_admin(user):
        raise HTTPException(403, "Reserve aux administrateurs")
    body = await request.json()

    no_dossier = (body.get("no_dossier") or "").strip()
    if not no_dossier:
        raise HTTPException(400, "no_dossier requis")
    scope = (body.get("scope") or "").strip().lower()
    if scope not in ("jour", "cumul"):
        raise HTTPException(400, "scope doit etre 'jour' ou 'cumul'")
    try:
        cible = int(body.get("nb_cartons_cible"))
    except (TypeError, ValueError):
        raise HTTPException(400, "nb_cartons_cible invalide")
    if cible < 0:
        raise HTTPException(400, "nb_cartons_cible doit etre >= 0")

    operateur = _rep_operateur(user)
    with get_db() as conn:
        machine_obj = _resolve_machine(user, body, conn)
        etiq_par_carton = _rep_get_etiq_par_carton(conn, no_dossier) or 0

        if scope == "jour":
            # Ajuste la saisie 03 du jour de l'operateur courant
            saisie = _rep_get_or_create_saisie_03(
                conn, operateur, no_dossier, machine_obj["nom"]
            )
            actuel_cartons = int(saisie.get("nb_cartons") or 0)
            actuel_etiq = int(saisie.get("quantite_traitee") or 0)
            delta_cartons = cible - actuel_cartons
            # Recalcul cible etiquettes : cartons * epc (si defini) sinon proportionnel
            if etiq_par_carton > 0:
                cible_etiq = cible * etiq_par_carton
            else:
                cible_etiq = actuel_etiq + delta_cartons  # fallback
            delta_etiq = cible_etiq - actuel_etiq
            _rep_increment_saisie_03(
                conn, saisie["id"], delta_etiq, delta_cartons,
            )
        else:
            # scope == 'cumul' : on ajoute une ligne d'ajustement aujourd'hui
            cum_c, _cum_e = _rep_aggregate(
                conn, no_dossier, operateur, today_only=False,
            )
            delta_cartons = cible - cum_c
            if etiq_par_carton > 0:
                delta_etiq = delta_cartons * etiq_par_carton
            else:
                delta_etiq = delta_cartons
            if delta_cartons == 0 and delta_etiq == 0:
                return {"success": True, "unchanged": True}
            # Une ligne d'ajustement dediee (commentaire identifiant)
            pe_row = conn.execute(
                "SELECT client, description FROM planning_entries "
                "WHERE trim(reference)=trim(?) LIMIT 1",
                (no_dossier,),
            ).fetchone()
            client = (pe_row["client"] if pe_row else None) or None
            designation = (pe_row["description"] if pe_row else None) or None
            now_iso = _rep_today_isoformat()
            # Date d'operation : par defaut maintenant, sinon la date fournie
            # (utilisee pour reporter de la production sur une date passee).
            date_raw = (body.get("date_operation") or "").strip()
            if date_raw:
                # Accepte YYYY-MM-DD ou YYYY-MM-DDTHH:MM:SS
                try:
                    if "T" in date_raw:
                        dt_op = datetime.fromisoformat(date_raw[:19])
                    else:
                        # Date pure : on attache l'heure courante locale pour le tri
                        d_only = date.fromisoformat(date_raw[:10])
                        now_t = datetime.now(_PARIS).time()
                        dt_op = datetime.combine(d_only, now_t.replace(microsecond=0))
                    date_op_val = dt_op.strftime("%Y-%m-%dT%H:%M:%S")
                except ValueError:
                    raise HTTPException(400, "date_operation invalide")
            else:
                date_op_val = now_iso
            commentaire = (
                f"Ajustement manuel cumul par {user.get('nom') or user.get('email')} "
                f"(delta {delta_cartons:+d} cartons, {delta_etiq:+d} etiq.)"
            )
            if date_raw:
                commentaire += f" - date reportee : {date_raw[:10]}"
            conn.execute(
                """INSERT INTO production_data
                   (operateur, date_operation, operation, operation_code,
                    operation_severity, operation_category, machine,
                    no_dossier, client, designation,
                    quantite_a_traiter, quantite_traitee, nb_cartons,
                    service, data, est_manuel, commentaire,
                    modifie_par, modifie_le, modifie_note)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)""",
                (
                    operateur, date_op_val, "03 - Production", "03",
                    "info", "production", machine_obj["nom"],
                    no_dossier, client, designation,
                    0, delta_etiq, delta_cartons,
                    "fabrication",
                    json.dumps(
                        {
                            "operateur": operateur, "no_dossier": no_dossier,
                            "machine": machine_obj["nom"],
                            "source": "repiquage_ajustement_cumul",
                            "delta_cartons": delta_cartons, "delta_etiq": delta_etiq,
                            "date_reportee": date_raw[:10] if date_raw else None,
                        },
                        default=str,
                    ),
                    commentaire,
                    user.get("nom") or user.get("email") or "",
                    now_iso,
                    "Ajustement manuel cumul (admin)",
                ),
            )
            try:
                from app.services.lien_saisie_planning import rattacher
                rattacher(conn, conn.execute("SELECT last_insert_rowid()").fetchone()[0])
            except Exception:
                pass

        conn.commit()
        nb_courant = _rep_get_carton_courant(conn, no_dossier, operateur)
        jour_c, jour_e = _rep_aggregate(conn, no_dossier, operateur, today_only=True)
        cum_c2, cum_e2 = _rep_aggregate(conn, no_dossier, operateur, today_only=False)

    log_action(
        user=user,
        action="UPDATE",
        module="fabrication",
        objet=f"Repiquage ajustement {scope} dossier {no_dossier}",
        detail={"scope": scope, "nb_cartons_cible": cible},
        ip=request.client.host if request.client else None,
    )
    return {
        "success": True,
        "nb_etiquettes_courant": nb_courant,
        "etiquettes_par_carton": etiq_par_carton or None,
        "jour": {"nb_cartons": jour_c, "qte_etiq": jour_e},
        "cumul": {"nb_cartons": cum_c2, "qte_etiq": cum_e2},
    }


@router.get("/api/fabrication/repiquage/historique")
def get_repiquage_historique(request: Request, no_dossier: str):
    """Historique des saisies code 03 (Repiquage) pour un dossier.

    Renvoie toutes les lignes, tous operateurs, triees par date desc.
    Inclut un flag is_ajustement deduit du commentaire et de est_manuel.
    """
    user = get_current_user(request)
    _check_fab_access(user)
    no_dossier = (no_dossier or "").strip()
    if not no_dossier:
        raise HTTPException(400, "no_dossier requis")

    with get_db() as conn:
        rows = conn.execute(
            """SELECT pd.id, pd.operateur, pd.date_operation, pd.machine,
                      pd.quantite_traitee, pd.nb_cartons, pd.commentaire,
                      pd.est_manuel, pd.modifie_par, pd.modifie_le, pd.modifie_note,
                      pd.data
               FROM production_data pd
               WHERE pd.no_dossier = ? AND pd.operation_code = '03'
                 AND """ + _mtype.sql_nom_repiquage(conn, "pd.machine") + """
               ORDER BY pd.date_operation DESC, pd.id DESC""",
            (no_dossier,),
        ).fetchall()

    out = []
    for r in rows:
        d = dict(r)
        comm = (d.get("commentaire") or "").lower()
        d["is_ajustement"] = (
            int(d.get("est_manuel") or 0) == 1
            or "ajustement" in comm
        )
        out.append(d)
    return {"no_dossier": no_dossier, "saisies": out}


# -- Endpoints fil de discussion repiquage ----------------------------------

_REP_DISCUSSION_TYPES = ("observation", "dysfonctionnement", "commentaire")


@router.get("/api/fabrication/repiquage/discussion")
def get_repiquage_discussion(request: Request, no_dossier: str):
    """Liste les messages du fil pour un dossier (tri chronologique croissant)."""
    user = get_current_user(request)
    _check_fab_access(user)
    no_dossier = (no_dossier or "").strip()
    if not no_dossier:
        raise HTTPException(400, "no_dossier requis")
    with get_db() as conn:
        rows = conn.execute(
            """SELECT id, no_dossier, user_id, user_nom, type, message, created_at
               FROM repiquage_discussion
               WHERE trim(no_dossier) = trim(?)
               ORDER BY created_at ASC, id ASC""",
            (no_dossier,),
        ).fetchall()
    return {"no_dossier": no_dossier, "messages": [dict(r) for r in rows]}


@router.post("/api/fabrication/repiquage/discussion")
async def post_repiquage_discussion(request: Request):
    """Poste un message dans le fil. Si type=dysfonctionnement, notif superadmin."""
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()

    no_dossier = (body.get("no_dossier") or "").strip()
    if not no_dossier:
        raise HTTPException(400, "no_dossier requis")

    type_msg = (body.get("type") or "commentaire").strip().lower()
    if type_msg not in _REP_DISCUSSION_TYPES:
        raise HTTPException(400, f"type invalide (attendu : {', '.join(_REP_DISCUSSION_TYPES)})")

    message = (body.get("message") or "").strip()
    if not message:
        raise HTTPException(400, "Message requis")
    if len(message) > 4000:
        raise HTTPException(400, "Message trop long (max 4000 caracteres)")

    user_nom = (user.get("nom") or user.get("email") or "Operateur").strip()
    user_id = int(user.get("id")) if user.get("id") is not None else None
    now = datetime.now(_PARIS).strftime("%Y-%m-%dT%H:%M:%S")

    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO repiquage_discussion
               (no_dossier, user_id, user_nom, type, message, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (no_dossier, user_id, user_nom, type_msg, message, now),
        )
        new_id = cur.lastrowid

        # Notif superadmin pour les dysfonctionnements
        if type_msg == "dysfonctionnement":
            from config import SUPERADMIN_EMAIL
            try:
                pe = conn.execute(
                    "SELECT client FROM planning_entries "
                    "WHERE trim(reference)=trim(?) LIMIT 1",
                    (no_dossier,),
                ).fetchone()
                client_label = (pe["client"] if pe else "") or ""
                subject = f"[Repiquage] Dysfonctionnement signale - OF {no_dossier}"
                if client_label:
                    subject += f" ({client_label})"
                body_msg = (
                    f"L'operateur {user_nom} a signale un dysfonctionnement "
                    f"sur le dossier {no_dossier}"
                    + (f" ({client_label})" if client_label else "")
                    + f".\n\nMessage :\n{message}\n\n"
                    f"A consulter dans le fil de discussion du dossier."
                )
                conn.execute(
                    """INSERT INTO messages
                       (from_user_id, from_email, from_name, to_email, subject, body, created_at)
                       VALUES (?,?,?,?,?,?,?)""",
                    (
                        user_id,
                        (user.get("email") or "").strip().lower(),
                        f"[Repiquage] {user_nom}",
                        (SUPERADMIN_EMAIL or "").strip().lower(),
                        subject,
                        body_msg,
                        now,
                    ),
                )
            except Exception:
                # Ne jamais bloquer le post pour un echec de notif
                pass
        conn.commit()

        row = conn.execute(
            "SELECT id, no_dossier, user_id, user_nom, type, message, created_at "
            "FROM repiquage_discussion WHERE id=?",
            (new_id,),
        ).fetchone()

    log_action(
        user=user,
        action="CREATE",
        module="fabrication",
        objet=f"Discussion repiquage dossier {no_dossier}",
        detail={"type": type_msg, "len": len(message)},
        ip=request.client.host if request.client else None,
    )
    return dict(row) if row else {"success": True, "id": new_id}


@router.delete("/api/fabrication/repiquage/discussion/{msg_id}")
def delete_repiquage_discussion(msg_id: int, request: Request):
    """Supprime un message du fil. Reserve a l'auteur ou aux admins."""
    user = get_current_user(request)
    _check_fab_access(user)
    with get_db() as conn:
        ex = conn.execute(
            "SELECT id, user_id, user_nom FROM repiquage_discussion WHERE id=?",
            (msg_id,),
        ).fetchone()
        if not ex:
            raise HTTPException(404, "Message introuvable")

        is_author = (
            user.get("id") is not None
            and ex["user_id"] is not None
            and int(user["id"]) == int(ex["user_id"])
        )
        if not (is_admin(user) or is_author):
            raise HTTPException(403, "Non autorise")

        conn.execute("DELETE FROM repiquage_discussion WHERE id=?", (msg_id,))
        conn.commit()

    log_action(
        user=user,
        action="DELETE",
        module="fabrication",
        objet=f"Discussion repiquage message #{msg_id}",
        ip=request.client.host if request.client else None,
    )
    return {"success": True}


@router.get("/api/fabrication/repiquage/dossiers")
def list_dossiers_repiquage(request: Request):
    """Liste des dossiers planifies sur la machine Repiquage + cumul par dossier.

    Renvoie pour chaque dossier : ses infos planning + nb_cartons_cumul + qte_etiq_cumul
    + nb_cartons_jour + qte_etiq_jour (sur l'equipe matin/aprem de l'operateur courant).
    Pratique pour la grille de selection et la sidebar de switch rapide.
    """
    user = get_current_user(request)
    _check_fab_access(user)

    mid = effective_machine_id(user) or request.query_params.get("machine_id")
    if mid:
        try:
            mid = int(mid)
        except (TypeError, ValueError):
            mid = None

    operateur = (user.get("operateur_lie") or "").strip() or (user.get("nom") or "").strip()

    with get_db() as conn:
        # Resolution machine Repiquage : soit via mid, soit via nom canonique
        if mid:
            machine = conn.execute(
                "SELECT id, nom, code FROM machines WHERE id=? AND actif=1", (mid,)
            ).fetchone()
        else:
            machine = conn.execute(
                "SELECT m.id, m.nom, m.code FROM machines m WHERE m.actif=1 "
                "AND " + _mtype.sql_machine_repiquage(conn, "m") + " ORDER BY m.id"
            ).fetchone()
        if not machine:
            return {"dossiers": [], "machine": None}
        mid = int(machine["id"])

        rows = conn.execute(
            """SELECT pe.*, m.nom AS machine_nom, m.code AS machine_code
               FROM planning_entries pe
               JOIN machines m ON m.id = pe.machine_id
               WHERE pe.machine_id = ? AND pe.statut IN ('attente','en_cours')
               ORDER BY pe.position ASC, pe.id ASC""",
            (mid,),
        ).fetchall()

        dossiers = []
        for r in rows:
            d = dict(r)
            ref = (d.get("reference") or "").strip()
            if not ref:
                dossiers.append(d)
                continue
            cum_c, cum_e = _rep_aggregate(conn, ref, operateur, today_only=False)
            jour_c, jour_e = _rep_aggregate(conn, ref, operateur, today_only=True)
            d["nb_cartons_cumul"] = cum_c
            d["qte_etiq_cumul"] = cum_e
            d["nb_cartons_jour"] = jour_c
            d["qte_etiq_jour"] = jour_e
            dossiers.append(d)
        _rep_sources(conn, dossiers)

    return {"dossiers": dossiers, "machine": dict(machine)}


def _rep_sources(conn, dossiers) -> None:
    """La production d'origine de chaque dossier de repiquage (choisie au planning).

    L'atelier voit d'où viennent les étiquettes qu'il surimprime, et si leur
    impression est finie : un repiquage dont la production n'est pas terminée
    attend sa matière. Fin réelle = saisie 89 non annulée, sinon fin planifiée.
    """
    ids = sorted({int(d["repiquage_source_id"]) for d in dossiers if d.get("repiquage_source_id")})
    if not ids:
        return
    ph = ",".join("?" * len(ids))
    rows = conn.execute(
        "SELECT pe.id, pe.reference, pe.statut, pe.planned_end, m.nom AS machine, "
        "(SELECT MAX(pd.date_operation) FROM production_data pd WHERE pd.planning_entry_id = pe.id "
        "   AND pd.operation_code = '89' AND COALESCE(pd.est_annule, 0) = 0) AS fin_reelle "
        "FROM planning_entries pe LEFT JOIN machines m ON m.id = pe.machine_id "
        "WHERE pe.id IN (" + ph + ")", ids).fetchall()
    par_id = {r["id"]: dict(r) for r in rows}
    for d in dossiers:
        if d.get("repiquage_source_id"):
            d["repiquage_source"] = par_id.get(int(d["repiquage_source_id"]))


# =============================================================================
# MyProd x MyStock -- saisies EP / SP / EM / SM
# =============================================================================
# Endpoints permettant aux operateurs de creer des mouvements de stock
# (produits finis Z1, matieres premieres) directement depuis MyProd > Saisie
# de production. Chaque saisie est rattachee a un dossier de production
# (no_dossier obligatoire). Source de verite : MyStock (mouvements_stock +
# mp_mouvements).

_STOCK_CODES_PF = {"EP": "entree", "SP": "sortie"}
_STOCK_CODES_MP = {"EM": "entree", "SM": "sortie"}
_EP_DEFAULT_EMPLACEMENT = "Z1"


def _resolve_dossier_ctx(conn, no_dossier: str) -> dict:
    """Renvoie {machine, client, designation} depuis planning_entries.
    Vide si dossier fictif / inconnu -- pas d'erreur.
    """
    if not no_dossier:
        return {}
    row = conn.execute(
        """SELECT pe.client, pe.description, m.nom AS machine_nom
           FROM planning_entries pe
           LEFT JOIN machines m ON m.id = pe.machine_id
           WHERE trim(pe.reference) = trim(?)
           LIMIT 1""",
        (no_dossier,),
    ).fetchone()
    if not row:
        return {}
    d = dict(row)
    return {
        "machine": d.get("machine_nom") or "",
        "client": d.get("client") or "",
        "designation": d.get("description") or "",
    }


@router.post("/api/fabrication/saisie-stock")
async def create_saisie_stock(request: Request):
    """Cree une saisie stock (EP/SP/EM/SM) depuis MyProd.

    Ecrit dans mouvements_stock (EP/SP) ou mp_mouvements (EM/SM) en rattachant
    au dossier de production courant.
    """
    user = get_current_user(request)
    _check_fab_access(user)

    body = await request.json()
    code = (body.get("code") or "").strip().upper()
    if code not in _STOCK_CODES_PF and code not in _STOCK_CODES_MP:
        raise HTTPException(400, "Code invalide (attendu : EP / SP / EM / SM)")

    no_dossier = (body.get("no_dossier") or "").strip()
    if not no_dossier:
        raise HTTPException(400, "no_dossier obligatoire pour une saisie stock")

    note = (body.get("note") or "").strip() or None
    date_op = _resolve_date_operation(body.get("date_operation"))

    try:
        quantite = float(body.get("quantite") or 0)
    except (TypeError, ValueError):
        raise HTTPException(400, "Quantite invalide") from None
    if quantite <= 0:
        raise HTTPException(400, "Quantite doit etre positive")

    with get_db() as conn:
        ctx = _resolve_dossier_ctx(conn, no_dossier)
        machine = (body.get("machine") or "").strip() or ctx.get("machine") or ""
        client = ctx.get("client") or ""
        designation = ctx.get("designation") or ""

        # ── EP / SP : produits finis via _apply_stock_mouvement ───────────────
        if code in _STOCK_CODES_PF:
            type_mvt = _STOCK_CODES_PF[code]
            produit_id = body.get("produit_id")
            produit_ref_raw = (body.get("produit_reference") or "").strip()
            if not produit_id and produit_ref_raw:
                # Resolution reference -> id (recherche exacte, case-insensitive)
                row_p = conn.execute(
                    "SELECT id FROM produits WHERE LOWER(TRIM(reference)) = LOWER(TRIM(?)) LIMIT 1",
                    (produit_ref_raw,),
                ).fetchone()
                if not row_p:
                    raise HTTPException(404, f"Produit introuvable : {produit_ref_raw}")
                produit_id = int(row_p["id"])
            if not produit_id:
                raise HTTPException(400, "produit_id ou produit_reference obligatoire pour EP/SP")
            try:
                produit_id = int(produit_id)
            except (TypeError, ValueError):
                raise HTTPException(400, "produit_id invalide") from None

            empl_raw = (body.get("emplacement") or "").strip()
            if code == "EP" and not empl_raw:
                empl_raw = _EP_DEFAULT_EMPLACEMENT
            if not empl_raw:
                raise HTTPException(400, "emplacement obligatoire pour SP")
            if not _stock_is_valid_emplacement(empl_raw):
                raise HTTPException(400, f"Format emplacement invalide : {empl_raw}")
            emplacement = _stock_normalize_emplacement(empl_raw)

            # Palettes (EP uniquement)
            palettes_clean: list = []
            palettes_in = body.get("palettes") or []
            if code == "EP" and palettes_in:
                if not isinstance(palettes_in, list):
                    raise HTTPException(400, "palettes doit etre une liste")
                for it in palettes_in:
                    if not isinstance(it, dict):
                        continue
                    try:
                        mid = int(it.get("matiere_id"))
                        nb = int(it.get("nombre"))
                    except (TypeError, ValueError):
                        raise HTTPException(400, "palette : matiere_id et nombre numeriques requis") from None
                    if nb <= 0:
                        continue
                    palettes_clean.append((mid, nb))
                if palettes_clean:
                    ids = list({mid for mid, _ in palettes_clean})
                    ph = ",".join("?" * len(ids))
                    rows = conn.execute(
                        f"SELECT id, categorie FROM matieres_premieres WHERE id IN ({ph})",
                        ids,
                    ).fetchall()
                    found = {r["id"]: (r["categorie"] or "") for r in rows}
                    for mid, _ in palettes_clean:
                        if mid not in found:
                            raise HTTPException(400, f"Palette inconnue (matiere_id={mid})")
                        if (found[mid] or "").strip().lower() != "palette":
                            raise HTTPException(400, f"Reference {mid} n'est pas une palette")

            result, ref_audit, audit_action = _pf_apply_mouvement(
                conn, user, produit_id, emplacement, type_mvt, quantite, note or "",
                date_entree=None, no_dossier=no_dossier,
            )
            mvt_id = result.get("mouvement_id")
            if palettes_clean and mvt_id:
                now = datetime.now().isoformat()
                conn.executemany(
                    """INSERT INTO mouvement_palettes (mouvement_id, matiere_id, nombre, created_at)
                       VALUES (?,?,?,?)""",
                    [(mvt_id, mid, nb, now) for mid, nb in palettes_clean],
                )
            conn.commit()

            log_action(
                user=user, action=audit_action, module="fabrication",
                objet=f"{code} - {ref_audit} - {emplacement} - {quantite} - dossier {no_dossier}",
                detail={
                    "code": code, "kind": "stock_pf", "produit_id": produit_id,
                    "emplacement": emplacement, "quantite": quantite,
                    "no_dossier": no_dossier, "machine": machine,
                    "palettes": [{"matiere_id": m, "nombre": n} for m, n in palettes_clean],
                },
                ip=request.client.host if request.client else None,
            )
            return {
                "ok": True, "kind": "stock_pf", "id": mvt_id,
                "code": code, "no_dossier": no_dossier, "machine": machine,
                "client": client, "designation": designation,
                **result,
            }

        # ── EM / SM : matieres premieres via mp_mouvements ────────────────────
        type_mvt = _STOCK_CODES_MP[code]
        matiere_id = body.get("matiere_id")
        matiere_ref_raw = (body.get("matiere_reference") or "").strip()
        if not matiere_id and matiere_ref_raw:
            row_m = conn.execute(
                "SELECT id FROM matieres_premieres WHERE LOWER(TRIM(reference)) = LOWER(TRIM(?)) AND actif=1 LIMIT 1",
                (matiere_ref_raw,),
            ).fetchone()
            if not row_m:
                raise HTTPException(404, f"Matiere introuvable : {matiere_ref_raw}")
            matiere_id = int(row_m["id"])
        if not matiere_id:
            raise HTTPException(400, "matiere_id ou matiere_reference obligatoire pour EM/SM")
        try:
            matiere_id = int(matiere_id)
        except (TypeError, ValueError):
            raise HTTPException(400, "matiere_id invalide") from None

        laize_id_raw = body.get("laize_id")
        laize_id = None
        if laize_id_raw not in (None, ""):
            try:
                laize_id = int(laize_id_raw)
            except (TypeError, ValueError):
                raise HTTPException(400, "laize_id invalide") from None

        # Les matieres premieres ne se gerent plus par emplacement (decision produit,
        # cf. migration mp_adhesif_kg). Tout emplacement encore envoye par un client
        # non rafraichi est ignore : on n'ecrit plus que NULL.
        emplacement_source = None
        emplacement_dest = None
        ref_bl = (body.get("ref_bl") or "").strip() or None

        mp = conn.execute(
            """SELECT id, categorie,
                      unites_par_palette, cartons_par_palette, kg_par_carton
               FROM matieres_premieres WHERE id=? AND actif=1""",
            (matiere_id,),
        ).fetchone()
        if not mp:
            raise HTTPException(404, "Matiere non trouvee")
        laizee = _stock_mp_is_laizee(mp["categorie"])
        unite = _stock_mp_unite_gestion(mp["categorie"])

        # Unite de saisie (adhesifs : kg | carton | palette). L'operateur sort des
        # palettes completes et remet en stock des cartons ; sans conversion, un
        # « 1 » saisi vaudrait 1 kg au lieu de 1 200.
        unite_saisie = (body.get("unite_saisie") or "").strip().lower() or None
        cond_mp = _stock_mp_conditionnement_adhesif(mp)
        facteur_mp = _stock_mp_facteur_saisie(unite_saisie, mp["categorie"], cond_mp)
        quantite_saisie = quantite if unite_saisie else None
        if facteur_mp != 1.0:
            quantite = quantite * facteur_mp

        if laizee:
            if laize_id is None:
                raise HTTPException(400, "Laize obligatoire pour cette categorie")
            assoc = conn.execute(
                "SELECT 1 FROM mp_matiere_laizes WHERE matiere_id=? AND laize_id=?",
                (matiere_id, laize_id),
            ).fetchone()
            if not assoc:
                raise HTTPException(400, "Cette laize n'est pas associee a cette matiere")
            stock = conn.execute(
                "SELECT quantite FROM mp_stock_laize WHERE matiere_id=? AND laize_id=?",
                (matiere_id, laize_id),
            ).fetchone()
        else:
            stock = conn.execute(
                "SELECT quantite FROM mp_stock WHERE matiere_id=?",
                (matiere_id,),
            ).fetchone()
        quantite_avant = float(stock["quantite"]) if stock else 0.0

        if type_mvt == "entree":
            quantite_apres = quantite_avant + quantite
        else:
            quantite_apres = quantite_avant - quantite
            if quantite_apres < 0:
                raise HTTPException(
                    400,
                    f"Stock insuffisant -- actuel : {quantite_avant:g} {unite}",
                )

        created_by = user.get("id")
        created_by_name = (user.get("nom") or "").strip() or None

        if laizee:
            conn.execute(
                """INSERT INTO mp_stock_laize (matiere_id, laize_id, quantite, updated_at, updated_by_name)
                   VALUES (?,?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)
                   ON CONFLICT(matiere_id, laize_id) DO UPDATE SET
                     quantite=excluded.quantite,
                     updated_at=excluded.updated_at,
                     updated_by_name=excluded.updated_by_name""",
                (matiere_id, laize_id, quantite_apres, created_by_name),
            )
            total = conn.execute(
                "SELECT COALESCE(SUM(quantite),0) AS s FROM mp_stock_laize WHERE matiere_id=?",
                (matiere_id,),
            ).fetchone()
            conn.execute(
                """INSERT OR REPLACE INTO mp_stock(matiere_id,quantite,updated_at,updated_by_name)
                   VALUES (?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)""",
                (matiere_id, float(total["s"] or 0), created_by_name),
            )
        else:
            conn.execute(
                """INSERT OR REPLACE INTO mp_stock(matiere_id,quantite,updated_at,updated_by_name)
                   VALUES (?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)""",
                (matiere_id, quantite_apres, created_by_name),
            )

        cur = conn.execute(
            """INSERT INTO mp_mouvements
               (matiere_id, type_mouvement, quantite, quantite_avant, quantite_apres,
                ref_bl, note, emplacement_source, emplacement_dest,
                created_at, created_by, created_by_name, laize_id,
                no_dossier, machine, client, designation,
                unite_saisie, quantite_saisie)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                matiere_id, type_mvt, quantite, quantite_avant, quantite_apres,
                ref_bl, note, emplacement_source, emplacement_dest,
                date_op, created_by, created_by_name, laize_id,
                no_dossier, machine or None, client or None, designation or None,
                unite_saisie, quantite_saisie,
            ),
        )
        mvt_id = cur.lastrowid
        conn.commit()

        mat = conn.execute(
            "SELECT reference FROM matieres_premieres WHERE id=?",
            (matiere_id,),
        ).fetchone()
        ref_audit = (mat["reference"] if mat else str(matiere_id)) or ""

        log_action(
            user=user,
            action=("CREATE" if code == "EM" else "DELETE"),
            module="fabrication",
            objet=f"{code} - {ref_audit} - {quantite} - dossier {no_dossier}",
            detail={
                "code": code, "kind": "stock_mp",
                "matiere_id": matiere_id, "laize_id": laize_id,
                "quantite": quantite, "no_dossier": no_dossier, "machine": machine,
            },
            ip=request.client.host if request.client else None,
        )

        return {
            "ok": True, "kind": "stock_mp", "id": mvt_id,
            "code": code, "no_dossier": no_dossier, "machine": machine,
            "client": client, "designation": designation,
            "quantite_avant": quantite_avant, "quantite_apres": quantite_apres,
        }


# ── PATCH /api/fabrication/saisie-stock/{kind}/{mvt_id} ────────────────────
#
# Edition partielle d'une saisie stock EP/SP/EM/SM. Autorise uniquement les
# champs "surs" qui ne touchent pas au calcul de stock : note, ref_bl,
# no_dossier (+ refresh client/designation/machine), machine.
#
# Quantite, matiere_id, produit_id, laize_id, emplacement -> pas editables ici.
# L'operateur doit supprimer + recreer si besoin de changer un de ces champs.
# Cela evite tout risque de cascade recalcul sur mp_stock / stock_emplacements /
# lots_stock (FIFO).

_PATCH_SAFE_FIELDS_PF = {"note", "no_dossier"}
_PATCH_SAFE_FIELDS_MP = {"note", "ref_bl", "no_dossier"}
# Champs admin-only : necessitent une resolution particuliere (voir _resolve_operateur_patch)
_PATCH_ADMIN_FIELDS = {"operateur"}
_PATCH_LOCKED_FIELDS = {
    "quantite", "matiere_id", "produit_id", "laize_id",
    "emplacement", "emplacement_source", "emplacement_dest",
    "type_mouvement",
}


def _resolve_operateur_patch(conn, kind: str, operateur: Optional[str]) -> dict:
    """Resout un nom d'operateur (operateur_lie ou nom d'utilisateur) vers les
    colonnes a mettre a jour sur la ligne stock : created_by + created_by_name.

    - stock_pf : created_by est l'email (TEXT), created_by_name le nom.
    - stock_mp : created_by est l'id utilisateur (INTEGER), created_by_name le nom.

    Renvoie un dict pret a merger dans `updates`. Si operateur est None ou vide,
    on efface simplement created_by* (rarement souhaite, mais on l'autorise pour
    admin).
    """
    name = (operateur or "").strip() if operateur else ""
    if not name:
        if kind == "stock_pf":
            return {"created_by": None, "created_by_name": None}
        return {"created_by": None, "created_by_name": None}
    # Cherche l'utilisateur qui matche par operateur_lie OU par nom (case-insensitive)
    urow = conn.execute(
        """SELECT id, email, nom, operateur_lie FROM users
           WHERE LOWER(TRIM(COALESCE(operateur_lie,''))) = LOWER(TRIM(?))
              OR LOWER(TRIM(COALESCE(nom,''))) = LOWER(TRIM(?))
           LIMIT 1""",
        (name, name),
    ).fetchone()
    if not urow:
        # Pas d'utilisateur correspondant : on garde le nom mais on ne casse pas
        # la reference created_by (peut etre un operateur externe / libre-saisie).
        if kind == "stock_pf":
            return {"created_by_name": name}
        return {"created_by_name": name}
    urow = dict(urow)
    if kind == "stock_pf":
        return {"created_by": urow.get("email") or None, "created_by_name": name}
    # stock_mp : created_by est un INTEGER (users.id)
    try:
        uid = int(urow.get("id"))
    except (TypeError, ValueError):
        uid = None
    return {"created_by": uid, "created_by_name": name}


def _can_edit_saisie_stock(user: dict, row: dict, *, kind: str) -> bool:
    """Autorise admin partout, sinon meme utilisateur et meme jour."""
    if is_admin(user):
        return True
    if not is_fabrication(user):
        return False
    today = _today_prefix()
    created_at = str(row.get("created_at") or "")
    if not created_at.startswith(today):
        return False
    if kind == "stock_pf":
        return (row.get("created_by") or "").strip().lower() == (user.get("email") or "").strip().lower()
    # stock_mp : created_by = user.id (int)
    try:
        return int(row.get("created_by") or 0) == int(user.get("id") or 0)
    except (TypeError, ValueError):
        return False


@router.patch("/api/fabrication/saisie-stock/{kind}/{mvt_id}")
async def patch_saisie_stock(kind: str, mvt_id: int, request: Request):
    """Edition partielle d'une saisie stock. Champs surs uniquement."""
    user = get_current_user(request)
    _check_fab_access(user)

    kind = (kind or "").strip().lower()
    if kind not in ("stock_pf", "stock_mp"):
        raise HTTPException(400, "kind invalide (stock_pf ou stock_mp)")

    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "Body JSON attendu")

    locked = _PATCH_LOCKED_FIELDS & set(body.keys())
    if locked:
        raise HTTPException(
            400,
            "Champs non modifiables via PATCH (supprimer + recreer) : "
            + ", ".join(sorted(locked)),
        )

    with get_db() as conn:
        if kind == "stock_pf":
            row = conn.execute(
                "SELECT * FROM mouvements_stock WHERE id=?", (mvt_id,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Mouvement introuvable")
            row_d = dict(row)
            if not _can_edit_saisie_stock(user, row_d, kind=kind):
                raise HTTPException(403, "Edition non autorisee sur cette saisie")

            allowed = _PATCH_SAFE_FIELDS_PF
        else:
            row = conn.execute(
                "SELECT * FROM mp_mouvements WHERE id=?", (mvt_id,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Mouvement introuvable")
            row_d = dict(row)
            if not _can_edit_saisie_stock(user, row_d, kind=kind):
                raise HTTPException(403, "Edition non autorisee sur cette saisie")

            allowed = _PATCH_SAFE_FIELDS_MP

        updates: dict = {}
        for k in allowed:
            if k in body:
                v = body[k]
                if v is None:
                    updates[k] = None
                else:
                    v = str(v).strip()
                    updates[k] = v or None

        # Si no_dossier a change : rafraichir machine/client/designation
        if "no_dossier" in updates:
            new_dossier = updates["no_dossier"] or ""
            if new_dossier:
                ctx = _resolve_dossier_ctx(conn, new_dossier)
                if kind == "stock_mp":
                    updates["machine"] = ctx.get("machine") or None
                    updates["client"] = ctx.get("client") or None
                    updates["designation"] = ctx.get("designation") or None

        # Machine explicite dans le body (MP only, PF n'a pas de colonne machine)
        if kind == "stock_mp":
            for k in ("machine", "client", "designation"):
                if k in body:
                    v = body[k]
                    updates[k] = (str(v).strip() or None) if v is not None else None

        # Reassignation d'operateur (admin uniquement) : resout le nom vers
        # created_by (+ created_by_name) sur la ligne stock.
        if "operateur" in body:
            if not is_admin(user):
                raise HTTPException(
                    403,
                    "Reassignation d'operateur reservee aux administrateurs",
                )
            updates.update(_resolve_operateur_patch(conn, kind, body.get("operateur")))

        if not updates:
            return {"ok": True, "updated_fields": [], "id": mvt_id, "kind": kind}

        set_clause = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [mvt_id]
        table = "mouvements_stock" if kind == "stock_pf" else "mp_mouvements"
        conn.execute(f"UPDATE {table} SET {set_clause} WHERE id = ?", params)
        conn.commit()

        log_action(
            user=user, action="UPDATE", module="fabrication",
            objet=f"PATCH {kind} #{mvt_id} : " + ", ".join(sorted(updates.keys())),
            detail={"kind": kind, "id": mvt_id, "updates": updates},
            ip=request.client.host if request.client else None,
        )

    return {"ok": True, "updated_fields": sorted(updates.keys()), "id": mvt_id, "kind": kind}


# ── DELETE /api/fabrication/saisie-stock/{kind}/{mvt_id} ──────────────────
#
# Suppression d'une saisie stock EP/SP/EM/SM avec reversion propre du stock.
# Regles :
# - Meme jour + auteur ou admin (via _can_edit_saisie_stock)
# - Refus si un mouvement posterieur existe sur le meme produit (PF) ou la
#   meme matiere (MP) -- eviterait une incoherence stock non triviale
# - PF entree : DELETE lots_stock qui matchent + UPDATE stock_emplacements
# - PF sortie : refus (reversion FIFO complexe ; passer par /stock)
# - MP entree/sortie : UPDATE mp_stock (et mp_stock_laize si laizee) via
#   quantite_avant enregistree sur la ligne
# - Palettes : suppression explicite (par prudence, sans dependre du CASCADE)

def _pf_has_subsequent(conn, row: dict) -> bool:
    """Y a-t-il un mouvement PF posterieur sur le meme produit+emplacement ?"""
    r = conn.execute(
        """SELECT 1 FROM mouvements_stock
           WHERE produit_id = ? AND emplacement = ? AND id > ?
           LIMIT 1""",
        (row["produit_id"], row["emplacement"], row["id"]),
    ).fetchone()
    return r is not None


def _mp_has_subsequent(conn, row: dict) -> bool:
    """Y a-t-il un mouvement MP posterieur sur la meme matiere (+ laize) ?"""
    if row.get("laize_id") is not None:
        r = conn.execute(
            """SELECT 1 FROM mp_mouvements
               WHERE matiere_id = ? AND laize_id = ? AND id > ?
               LIMIT 1""",
            (row["matiere_id"], row["laize_id"], row["id"]),
        ).fetchone()
    else:
        r = conn.execute(
            """SELECT 1 FROM mp_mouvements
               WHERE matiere_id = ? AND (laize_id IS NULL) AND id > ?
               LIMIT 1""",
            (row["matiere_id"], row["id"]),
        ).fetchone()
    return r is not None


@router.delete("/api/fabrication/saisie-stock/{kind}/{mvt_id}")
def delete_saisie_stock(kind: str, mvt_id: int, request: Request):
    """Supprime une saisie stock avec reversion du stock."""
    user = get_current_user(request)
    _check_fab_access(user)

    kind = (kind or "").strip().lower()
    if kind not in ("stock_pf", "stock_mp"):
        raise HTTPException(400, "kind invalide (stock_pf ou stock_mp)")

    now = datetime.now().isoformat()

    with get_db() as conn:
        if kind == "stock_pf":
            row = conn.execute(
                "SELECT * FROM mouvements_stock WHERE id=?", (mvt_id,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Mouvement introuvable")
            row_d = dict(row)
            if not _can_edit_saisie_stock(user, row_d, kind=kind):
                raise HTTPException(403, "Suppression non autorisee sur cette saisie")

            if _pf_has_subsequent(conn, row_d):
                raise HTTPException(
                    400,
                    "Impossible de supprimer : un mouvement posterieur existe sur ce produit / emplacement. "
                    "Il faudrait d'abord supprimer les mouvements suivants."
                )

            type_mvt = (row_d.get("type_mouvement") or "").strip()
            if type_mvt == "sortie":
                raise HTTPException(
                    400,
                    "Suppression d'une sortie produit fini non supportee ici (reversion FIFO complexe). "
                    "Passer par MyStock pour ce cas particulier."
                )
            if type_mvt != "entree":
                raise HTTPException(
                    400,
                    f"Suppression non supportee pour type_mouvement={type_mvt!r}"
                )

            # ── Entree FSC : on annule par un mouvement inverse ─────────────
            # Effacer le lot et son mouvement supprimerait les deux maillons de
            # la chaine de preuve, ce qu'interdit la retention 5 ans. Mais
            # refuser tout court laisserait l'operateur bloque avec une saisie
            # fausse en stock — pire encore.
            #
            # On fait donc ce que ferait un magasinier : une SORTIE de meme
            # quantite, tracee, qui solde le lot. Le stock redescend a la bonne
            # valeur, l'erreur reste visible dans l'historique, et rien n'est
            # perdu. C'est la seule facon d'etre a la fois juste et utilisable.
            if int(row_d.get("fsc") or 0) == 1:
                produit_id = row_d["produit_id"]
                emplacement = row_d["emplacement"]
                quantite = float(row_d.get("quantite") or 0)

                lot_id = row_d.get("lot_id")
                lot = None
                if lot_id:
                    lot = conn.execute(
                        "SELECT * FROM lots_stock WHERE id=?", (lot_id,)
                    ).fetchone()
                if lot is None:
                    # Entree anterieure au rattachement lot_id : on retrouve le
                    # lot par les memes criteres que la reversion classique.
                    same_day = str(row_d.get("created_at") or "")[:10]
                    lot = conn.execute(
                        """SELECT * FROM lots_stock
                            WHERE produit_id=? AND emplacement=? AND created_by=?
                              AND quantite_initiale=? AND substr(created_at,1,10)=?
                            ORDER BY id DESC LIMIT 1""",
                        (produit_id, emplacement, row_d.get("created_by"),
                         quantite, same_day),
                    ).fetchone()

                # Si le lot a deja ete entame, une sortie de la quantite totale
                # creerait du stock negatif. On sort ce qui reste et on le dit.
                restant = float(dict(lot).get("quantite_restante") or 0) if lot else 0.0
                a_sortir = min(quantite, restant) if lot else quantite
                if lot and a_sortir <= 0:
                    raise HTTPException(
                        409,
                        "Annulation impossible : ce lot certifie est deja entierement "
                        "consomme. La quantite est partie en production ou en expedition ; "
                        "il n'y a plus rien a sortir."
                    )

                agg = conn.execute(
                    "SELECT quantite FROM stock_emplacements WHERE produit_id=? AND emplacement=?",
                    (produit_id, emplacement),
                ).fetchone()
                qte_avant = float(agg["quantite"] or 0) if agg else 0.0
                qte_apres = max(0.0, qte_avant - a_sortir)

                if lot:
                    conn.execute(
                        "UPDATE lots_stock SET quantite_restante=? WHERE id=?",
                        (max(0.0, restant - a_sortir), lot["id"]),
                    )
                if agg:
                    conn.execute(
                        """UPDATE stock_emplacements SET quantite=?, updated_at=?, updated_by=?
                            WHERE produit_id=? AND emplacement=?""",
                        (qte_apres, now, user.get("email") or "system",
                         produit_id, emplacement),
                    )

                note_annul = (
                    f"Annulation de l'entree #{mvt_id} du "
                    f"{str(row_d.get('created_at') or '')[:10]}"
                )
                if a_sortir < quantite:
                    note_annul += f" (entree {quantite:g}, sortie limitee au restant {a_sortir:g})"
                cur_annul = conn.execute(
                    """INSERT INTO mouvements_stock
                         (produit_id, emplacement, type_mouvement, quantite,
                          quantite_avant, quantite_apres, note, created_at,
                          created_by, created_by_name, no_dossier, fsc, lot_id)
                       VALUES (?,?,'sortie',?,?,?,?,?,?,?,?,1,?)""",
                    (produit_id, emplacement, a_sortir, qte_avant, qte_apres,
                     note_annul, now, user.get("email") or "system",
                     (user.get("nom") or "").strip() or None,
                     row_d.get("no_dossier"), (lot["id"] if lot else None)),
                )
                conn.commit()

                log_action(
                    user=user, action="UPDATE", module="fabrication",
                    objet=f"annulation FSC par sortie - entree #{mvt_id} - produit {produit_id} - {a_sortir}",
                    detail={
                        "kind": "stock_pf", "entree_id": mvt_id,
                        "sortie_id": cur_annul.lastrowid,
                        "produit_id": produit_id, "emplacement": emplacement,
                        "quantite_entree": quantite, "quantite_sortie": a_sortir,
                        "lot_id": (lot["id"] if lot else None),
                        "no_dossier": row_d.get("no_dossier"),
                    },
                    ip=request.client.host if request.client else None,
                )
                return {
                    "ok": True, "kind": "stock_pf", "id": mvt_id,
                    "mode": "sortie_compensatoire",
                    "sortie_id": cur_annul.lastrowid,
                    "quantite_sortie": a_sortir,
                    "quantite_apres_reversion": qte_apres,
                    "message": (
                        f"Entree FSC annulee par une sortie de {a_sortir:g}. "
                        "L'entree reste visible dans l'historique (retention FSC 5 ans)."
                    ),
                }

            # PF entree : rembobiner
            produit_id = row_d["produit_id"]
            emplacement = row_d["emplacement"]
            quantite = float(row_d.get("quantite") or 0)
            quantite_avant = float(row_d.get("quantite_avant") or 0)

            # 1) DELETE lots_stock crees par ce mouvement -- match sur
            #    produit + emplacement + created_by + quantite_initiale +
            #    date (troncature journee) pour eviter faux positifs.
            same_day = str(row_d.get("created_at") or "")[:10]
            conn.execute(
                """DELETE FROM lots_stock
                   WHERE produit_id=? AND emplacement=? AND created_by=?
                     AND quantite_initiale=? AND quantite_restante=?
                     AND substr(created_at,1,10)=?""",
                (produit_id, emplacement, row_d.get("created_by"),
                 quantite, quantite, same_day),
            )

            # 2) UPDATE stock_emplacements -> revenir a quantite_avant
            conn.execute(
                """UPDATE stock_emplacements
                   SET quantite=?, updated_at=?, updated_by=?
                   WHERE produit_id=? AND emplacement=?""",
                (quantite_avant, now, user.get("email") or "system",
                 produit_id, emplacement),
            )

            # 3) DELETE palettes puis mvt
            conn.execute(
                "DELETE FROM mouvement_palettes WHERE mouvement_id=?", (mvt_id,)
            )
            conn.execute("DELETE FROM mouvements_stock WHERE id=?", (mvt_id,))
            conn.commit()

            log_action(
                user=user, action="DELETE", module="fabrication",
                objet=f"delete stock_pf #{mvt_id} - produit {produit_id} - {emplacement} - {quantite}",
                detail={
                    "kind": "stock_pf", "id": mvt_id,
                    "produit_id": produit_id, "emplacement": emplacement,
                    "quantite": quantite, "no_dossier": row_d.get("no_dossier"),
                },
                ip=request.client.host if request.client else None,
            )
            return {"ok": True, "kind": "stock_pf", "id": mvt_id,
                    "quantite_apres_reversion": quantite_avant}

        # ── stock_mp ─────────────────────────────────────────────────────────
        row = conn.execute(
            "SELECT * FROM mp_mouvements WHERE id=?", (mvt_id,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Mouvement introuvable")
        row_d = dict(row)
        if not _can_edit_saisie_stock(user, row_d, kind=kind):
            raise HTTPException(403, "Suppression non autorisee sur cette saisie")

        if _mp_has_subsequent(conn, row_d):
            raise HTTPException(
                400,
                "Impossible de supprimer : un mouvement posterieur existe sur cette matiere. "
                "Supprimer d'abord les mouvements suivants."
            )

        type_mvt = (row_d.get("type_mouvement") or "").strip()
        if type_mvt not in ("entree", "sortie"):
            raise HTTPException(
                400,
                f"Suppression non supportee pour type_mouvement={type_mvt!r}"
            )

        matiere_id = row_d["matiere_id"]
        laize_id = row_d.get("laize_id")
        quantite_avant = float(row_d.get("quantite_avant") or 0)
        created_by_name = (user.get("nom") or "").strip() or None

        # Rembobinage : restaurer quantite_avant sur mp_stock / mp_stock_laize
        if laize_id is not None:
            conn.execute(
                """INSERT INTO mp_stock_laize (matiere_id, laize_id, quantite, updated_at, updated_by_name)
                   VALUES (?,?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)
                   ON CONFLICT(matiere_id, laize_id) DO UPDATE SET
                     quantite=excluded.quantite,
                     updated_at=excluded.updated_at,
                     updated_by_name=excluded.updated_by_name""",
                (matiere_id, laize_id, quantite_avant, created_by_name),
            )
            total = conn.execute(
                "SELECT COALESCE(SUM(quantite),0) AS s FROM mp_stock_laize WHERE matiere_id=?",
                (matiere_id,),
            ).fetchone()
            conn.execute(
                """INSERT OR REPLACE INTO mp_stock(matiere_id,quantite,updated_at,updated_by_name)
                   VALUES (?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)""",
                (matiere_id, float(total["s"] or 0), created_by_name),
            )
        else:
            conn.execute(
                """INSERT OR REPLACE INTO mp_stock(matiere_id,quantite,updated_at,updated_by_name)
                   VALUES (?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)""",
                (matiere_id, quantite_avant, created_by_name),
            )

        conn.execute("DELETE FROM mp_mouvements WHERE id=?", (mvt_id,))
        conn.commit()

        log_action(
            user=user, action="DELETE", module="fabrication",
            objet=f"delete stock_mp #{mvt_id} - matiere {matiere_id} - {type_mvt}",
            detail={
                "kind": "stock_mp", "id": mvt_id,
                "matiere_id": matiere_id, "laize_id": laize_id,
                "type_mouvement": type_mvt, "no_dossier": row_d.get("no_dossier"),
            },
            ip=request.client.host if request.client else None,
        )
        return {"ok": True, "kind": "stock_mp", "id": mvt_id,
                "quantite_apres_reversion": quantite_avant}
