"""Produits spéciaux du planning (table planning_typologies) : liste pour le
formulaire de dossier, édition dans Paramètres › Atelier › Produits spéciaux."""
from fastapi import APIRouter, HTTPException, Request

from database import get_db
from app.services.audit_service import log_action
from app.routers.planning import require_planning_view
from app.services import planning_typologies as pt
from app.services.auth_service import require_settings_fabrication

router = APIRouter()


@router.get("/api/planning/typologies")
def typologies(request: Request):
    """Tout le référentiel ; le formulaire ne propose que les actifs."""
    require_planning_view(request)
    with get_db() as conn:
        return {"typologies": pt.lister(conn)}


@router.get("/api/planning/typologies/admin")
def typologies_admin(request: Request):
    require_settings_fabrication(request)
    with get_db() as conn:
        liste = pt.lister(conn)
        for t in liste:
            t["nb_dossiers"] = pt.nb_dossiers(conn, t["id"])
    return {"typologies": liste}


@router.post("/api/planning/typologies/admin")
async def creer_typologie(request: Request):
    user = require_settings_fabrication(request)
    body = await request.json()
    with get_db() as conn:
        try:
            t = pt.enregistrer(conn, None, body)
        except ValueError as e:
            raise HTTPException(400, str(e))
    log_action(user=user, action="CREATE", module="planning",
               objet=f"Produit spécial · {t['libelle']}", detail=t, request=request)
    return t


@router.put("/api/planning/typologies/admin/{typo_id}")
async def modifier_typologie(typo_id: int, request: Request):
    user = require_settings_fabrication(request)
    body = await request.json()
    with get_db() as conn:
        try:
            t = pt.enregistrer(conn, typo_id, body)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except LookupError as e:
            raise HTTPException(404, str(e))
    log_action(user=user, action="UPDATE", module="planning",
               objet=f"Produit spécial · {t['libelle']}", detail=t, request=request)
    return t


@router.delete("/api/planning/typologies/admin/{typo_id}")
def supprimer_typologie(typo_id: int, request: Request):
    user = require_settings_fabrication(request)
    with get_db() as conn:
        lib = pt.libelle(conn, typo_id)
        try:
            resultat = pt.supprimer(conn, typo_id)
        except LookupError as e:
            raise HTTPException(404, str(e))
    log_action(user=user, action="DELETE" if resultat == "supprime" else "UPDATE", module="planning",
               objet=f"Produit spécial · {lib}", detail={"resultat": resultat}, request=request)
    return {"resultat": resultat}
