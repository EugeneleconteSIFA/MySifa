"""
Données machine côté utilisateurs : vue en direct et référentiel.

  GET   /api/machine/direct[?machine_id=]        état en direct (ROLES_MACHINE_DIRECT)
  GET   /api/machine/arrets?source_id=&jour=      arrêts détectés d'un jour, rapprochés
                                                 de la saisie (ROLES_MACHINE_DIRECT)
                                                 + aujourd'hui : saisie en cours, proposition
  POST  /api/machine/saisie-assistee/arret       arrêt détecté → ligne d'arrêt (+ reprise)
  POST  /api/machine/saisie-assistee/reprise     machine repartie → production ou reprise
  GET   /api/machine/sources[?machine_id=]       sources et état du collecteur
  POST  /api/machine/sources                     nouvelle source (machine, adresse)
  PATCH /api/machine/sources/{id}                libellé, adresse, rythme, actif
  GET   /api/machine/sources/{id}/variables      variables et dernière valeur
  PATCH /api/machine/variables/{id}              libellé, unité, rôle, tuile, bande morte…

Édition : ROLES_MACHINE_SIGNAUX_EDITION (config.py). La réception des valeurs
envoyées par le collecteur est ailleurs : `app/routers/machine_signaux.py`
(clé API). Rien ici n'écrit dans les bases de valeurs. La saisie de
production n'est écrite que par les deux routes de saisie assistée, sur
validation explicite d'une personne (`app/services/saisie_assistee.py`).
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.core.database import get_db
from app.services import machine_signaux as ms
from app.services import saisie_assistee as sa
from app.services.audit_service import log_action
from app.services.auth_service import effective_role, get_current_user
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


@router.get("/arrets")
def arrets(request: Request, source_id: int, jour: Optional[str] = None):
    _lecture(request)
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from config import FUSEAU_HORAIRE
    aujourdhui = datetime.now(ZoneInfo(FUSEAU_HORAIRE)).strftime("%Y-%m-%d")
    jour = jour or aujourdhui
    try:
        with get_db() as conn:
            r = ms.arrets_du_jour(conn, source_id, jour)
            r["codes_arret"] = sa.codes_arret(conn)
            if jour == aujourdhui:
                r.update(sa.etat_saisie(conn, source_id))
            return r
    except (LookupError, ValueError) as e:
        _erreur(e)


def _nom(user: dict) -> str:
    return (user.get("nom") or user.get("email") or "").strip()


class ArretIn(BaseModel):
    source_id: int
    evenement_id: int
    code: str


@router.post("/saisie-assistee/arret")
def saisie_arret(body: ArretIn, request: Request):
    user = _lecture(request)
    try:
        with get_db() as conn:
            ids = sa.valider_arret(conn, body.source_id, body.evenement_id, body.code, _nom(user),
                                   compte=user.get("email"))
            lignes = [dict(r) for r in conn.execute(
                f"SELECT id, date_operation, operation, operateur, no_dossier, machine "
                f"FROM production_data WHERE id IN ({','.join('?' * len(ids))}) ORDER BY id", ids)]
    except sa.Conflit as e:
        raise HTTPException(status_code=409, detail=str(e))
    except (LookupError, ValueError) as e:
        _erreur(e)
    log_action(user=user, action="CREATE", module="machine_signaux",
               objet=f"Saisie assistée · arrêt {lignes[0]['date_operation'][11:16]} · {lignes[0]['machine']}",
               detail={"lignes": lignes, "evenement_id": body.evenement_id}, request=request)
    return {"ids": ids, "lignes": lignes}


class RepriseIn(BaseModel):
    source_id: int
    debut_ms: int


@router.post("/saisie-assistee/reprise")
def saisie_reprise(body: RepriseIn, request: Request):
    user = _lecture(request)
    try:
        with get_db() as conn:
            new_id = sa.valider_reprise(conn, body.source_id, body.debut_ms, _nom(user),
                                        compte=user.get("email"))
            ligne = dict(conn.execute(
                "SELECT id, date_operation, operation, operateur, no_dossier, machine "
                "FROM production_data WHERE id = ?", (new_id,)).fetchone())
    except sa.Conflit as e:
        raise HTTPException(status_code=409, detail=str(e))
    except (LookupError, ValueError) as e:
        _erreur(e)
    log_action(user=user, action="CREATE", module="machine_signaux",
               objet=f"Saisie assistée · {ligne['operation']} {ligne['date_operation'][11:16]} · {ligne['machine']}",
               detail={"ligne": ligne}, request=request)
    return {"id": new_id, "ligne": ligne}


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
