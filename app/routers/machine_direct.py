"""
Données machine côté utilisateurs : vue en direct et référentiel.

  GET   /api/machine/direct[?machine_id=]        état en direct (ROLES_MACHINE_DIRECT)
  GET   /api/machine/arrets?source_id=&jour=      arrêts détectés d'un jour, rapprochés
                                                 de la saisie (ROLES_MACHINE_DIRECT)
  GET   /api/machine/journal?source_id=&jour=     journal automatique production / arrêt /
                                                 calage d'un jour (+ aujourd'hui : dossier en cours)
  POST  /api/machine/journal/qualifier           cause et contexte d'un arrêt (base machine)
  POST  /api/machine/journal/declarer            arrivée, départ ou dossier du conducteur
  POST  /api/machine/journal/declaration/retirer déclaration faite par erreur
  GET   /api/machine/periode, /dossier, /journee données machine des tableaux de bord MyProd
                                                 (vue globale de la production)
  GET   /api/machine/sources[?machine_id=]       sources et état du collecteur
  POST  /api/machine/sources                     nouvelle source (machine, adresse)
  PATCH /api/machine/sources/{id}                libellé, adresse, rythme, actif
  GET   /api/machine/sources/{id}/variables      variables et dernière valeur
  PATCH /api/machine/variables/{id}              libellé, unité, rôle, tuile, bande morte…

Édition : ROLES_MACHINE_SIGNAUX_EDITION (config.py). La réception des valeurs
envoyées par le collecteur est ailleurs : `app/routers/machine_signaux.py`
(clé API). Rien ici n'écrit dans la saisie de production : le journal
automatique et ses qualifications vivent dans la base des données machine
(`app/services/machine_journal.py`), « dans notre coin » tant qu'il n'est
pas éprouvé.
"""
from __future__ import annotations

from typing import Any, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.core.database import get_db
from app.services import machine_signaux as ms
from app.services import machine_journal as mj
from app.services.audit_service import log_action
from app.services import machine_periode as mp
from app.services.auth_service import can_view_all_prod, effective_role, get_current_user
from config import ROLES_MACHINE_DIRECT, ROLES_MACHINE_SIGNAUX_EDITION

router = APIRouter(prefix="/api/machine", tags=["machine"])


def _lecture(request: Request) -> dict:
    user = get_current_user(request)
    if effective_role(user) not in ROLES_MACHINE_DIRECT:
        raise HTTPException(status_code=403, detail="Vue en direct réservée pour le moment au super admin.")
    return user


def _edition(request: Request) -> dict:
    user = get_current_user(request)
    if effective_role(user) not in ROLES_MACHINE_SIGNAUX_EDITION:
        raise HTTPException(status_code=403, detail="Données automate : réservé au super admin.")
    return user


def _erreur(e: Exception):
    if isinstance(e, LookupError):
        raise HTTPException(status_code=404, detail=str(e))
    raise HTTPException(status_code=400, detail=str(e))


@router.get("/direct")
def direct(request: Request, machine_id: Optional[int] = None):
    _lecture(request)
    with get_db() as conn:
        return {"sources": ms.etat_direct(conn, machine_id)}


def _vue_production(request: Request) -> None:
    """Même accès que le statut des machines dans MyProd."""
    if not can_view_all_prod(get_current_user(request)):
        raise HTTPException(status_code=403, detail="Accès non autorisé.")


@router.get("/periode")
def periode(request: Request, date_from: Optional[str] = None, date_to: Optional[str] = None,
            machine: Optional[List[str]] = Query(default=None),
            operateur: Optional[List[str]] = Query(default=None),
            no_dossier: Optional[List[str]] = Query(default=None)):
    _vue_production(request)
    try:
        with get_db() as conn:
            return mp.periode(conn, date_from, date_to, machine, operateur, no_dossier)
    except ValueError:
        raise HTTPException(status_code=400, detail="Date invalide — format attendu AAAA-MM-JJ.")


@router.get("/dossier")
def dossier(request: Request, no_dossier: str):
    _vue_production(request)
    with get_db() as conn:
        return mp.dossier(conn, no_dossier)


@router.get("/journee")
def journee(request: Request, machine: str):
    _vue_production(request)
    with get_db() as conn:
        return mp.journee(conn, machine)


@router.get("/arrets")
def arrets(request: Request, source_id: int, jour: Optional[str] = None):
    _lecture(request)
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from config import FUSEAU_HORAIRE
    jour = jour or datetime.now(ZoneInfo(FUSEAU_HORAIRE)).strftime("%Y-%m-%d")
    try:
        with get_db() as conn:
            return ms.arrets_du_jour(conn, source_id, jour)
    except (LookupError, ValueError) as e:
        _erreur(e)


@router.get("/suivi")
def suivi(request: Request, source_id: int):
    """Poste en cours : état, indicateurs, TRS et frise du jour
    (app/services/machine_suivi.py)."""
    _lecture(request)
    from app.services import machine_suivi
    try:
        with get_db() as conn:
            return machine_suivi.suivi(conn, source_id)
    except (LookupError, ValueError) as e:
        _erreur(e)


@router.get("/journal")
def journal(request: Request, source_id: int, jour: Optional[str] = None):
    _lecture(request)
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from config import FUSEAU_HORAIRE
    aujourdhui = datetime.now(ZoneInfo(FUSEAU_HORAIRE)).strftime("%Y-%m-%d")
    jour = jour or aujourdhui
    try:
        with get_db() as conn:
            r = mj.journal(conn, source_id, jour)
            # Détail des arrêts (alarmes, minute d'avant) : celui de l'étape 5.
            detail = ms.arrets_du_jour(conn, source_id, jour)
            r["arrets"] = {str(a["id"]): {"causes": a["causes"], "avant": a["avant"]}
                           for a in detail["arrets"]}
            r["variables"] = detail["variables"]
            r["seuil_s"] = detail["seuil_s"]
            r["avant_s"] = detail["avant_s"]
            r["codes_arret"] = mj.codes_arret(conn)
            r["dossier"] = mj.dossier_en_cours(conn, source_id) if jour == aujourdhui else None
            r["suggestions"] = mj.suggestions(conn, source_id) if jour == aujourdhui else None
            return r
    except (LookupError, ValueError) as e:
        _erreur(e)


class QualifIn(BaseModel):
    source_id: int
    evenement_id: int
    # Ligne du journal qui regroupe plusieurs arrêts (essais de marche entre
    # eux) : la qualification s'applique à chacun.
    evenement_ids: list[int] = []
    code: str = ""
    commentaire: str = ""


@router.post("/journal/qualifier")
def qualifier(body: QualifIn, request: Request):
    user = _lecture(request)
    try:
        with get_db() as conn:
            ids = list(dict.fromkeys([body.evenement_id] + list(body.evenement_ids)))[:200]
            for eid in ids:
                q = mj.qualifier(conn, body.source_id, eid, body.code, body.commentaire,
                                 (user.get("nom") or user.get("email") or "").strip())
    except (LookupError, ValueError) as e:
        _erreur(e)
    log_action(user=user, action="UPDATE", module="machine_signaux",
               objet=f"Arrêt détecté n° {body.evenement_id}",
               detail={"qualification": q}, request=request)
    return {"qualification": q}


class DeclarationIn(BaseModel):
    source_id: int
    type: str
    conducteur: str = ""
    no_dossier: str = ""
    heure: str = ""


@router.post("/journal/declarer")
def declarer(body: DeclarationIn, request: Request):
    user = _lecture(request)
    try:
        with get_db() as conn:
            d = mj.declarer(conn, body.source_id, body.type, (user.get("nom") or user.get("email") or "").strip(),
                            conducteur=body.conducteur, no_dossier=body.no_dossier, heure=body.heure)
    except (LookupError, ValueError) as e:
        _erreur(e)
    log_action(user=user, action="CREATE", module="machine_signaux",
               objet=f"Déclaration {d['type']} n° {d['id']}", detail={"declaration": d}, request=request)
    return {"declaration": d}


class RetraitIn(BaseModel):
    source_id: int
    id: int


@router.post("/journal/declaration/retirer")
def retirer_declaration(body: RetraitIn, request: Request):
    user = _lecture(request)
    try:
        d = mj.retirer_declaration(body.source_id, body.id)
    except LookupError as e:
        _erreur(e)
    log_action(user=user, action="DELETE", module="machine_signaux",
               objet=f"Déclaration {d['type']} n° {d['id']}", detail={"declaration": d}, request=request)
    return {"retiree": d}


@router.get("/sources")
def sources(request: Request, machine_id: Optional[int] = None):
    _edition(request)
    with get_db() as conn:
        return {"sources": ms.sources(conn, machine_id), "roles": list(ms.ROLES)}


class SourceIn(BaseModel):
    machine_id: int
    libelle: str
    adresse: str
    espace: Optional[str] = None
    intervalle_ms: int = 1000


@router.post("/sources")
def creer_source(body: SourceIn, request: Request):
    user = _edition(request)
    champs = body.model_dump() if hasattr(body, "model_dump") else body.dict()
    machine_id = champs.pop("machine_id")
    try:
        with get_db() as conn:
            sid = ms.creer_source(conn, machine_id, champs)
    except (LookupError, ValueError) as e:
        _erreur(e)
    log_action(user=user, action="CREATE", module="machine_signaux",
               objet=f"Source automate · {body.libelle}",
               detail={"adresse": body.adresse, "machine_id": machine_id}, request=request)
    return {"id": sid}


@router.patch("/sources/{source_id}")
def modifier_source(source_id: int, champs: dict[str, Any], request: Request):
    user = _edition(request)
    try:
        with get_db() as conn:
            avant, apres = ms.modifier_source(conn, source_id, champs)
    except (LookupError, ValueError, TypeError) as e:
        _erreur(e if not isinstance(e, TypeError) else ValueError("Valeur invalide."))
    diff = {k: {"avant": avant.get(k), "apres": apres.get(k)}
            for k in champs if avant.get(k) != apres.get(k)}
    log_action(user=user, action="UPDATE", module="machine_signaux",
               objet=f"Source automate · {apres['libelle']}", detail=diff, request=request)
    return apres


@router.get("/sources/{source_id}/variables")
def variables(source_id: int, request: Request):
    _edition(request)
    with get_db() as conn:
        if not ms.source(conn, source_id):
            raise HTTPException(status_code=404, detail=f"Source {source_id} inconnue.")
        return {"variables": ms.variables_source(conn, source_id), "roles": list(ms.ROLES)}


@router.patch("/variables/{var_id}")
def modifier_variable(var_id: int, champs: dict[str, Any], request: Request):
    user = _edition(request)
    try:
        with get_db() as conn:
            avant, apres = ms.modifier_variable(conn, var_id, champs)
    except (LookupError, ValueError, TypeError) as e:
        _erreur(e if not isinstance(e, TypeError) else ValueError("Valeur invalide."))
    diff = {k: {"avant": avant.get(k), "apres": apres.get(k)}
            for k in champs if avant.get(k) != apres.get(k)}
    log_action(user=user, action="UPDATE", module="machine_signaux",
               objet=f"Variable automate · {apres['libelle'] or apres['nom']}",
               detail=diff, request=request)
    return apres
