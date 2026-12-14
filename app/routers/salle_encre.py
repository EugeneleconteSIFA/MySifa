"""Salle d'encre — API (MyStock › Plan entrepôt › salle).

Lecture : tout compte qui a MyStock. Écriture : mêmes droits que les
inventaires MyStock (le commercial lit seulement). Le stock RVGI n'est jamais
modifié : voir `app.services.salle_encre`.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from database import get_db
from app.routers.stock import require_stock, require_stock_write
from app.services import salle_encre as svc
from app.services import salle_encre_pdf
from app.services.audit_service import log_action

router = APIRouter()


def _ip(request: Request) -> Optional[str]:
    return request.client.host if request.client else None


def _auteur(user: dict) -> str:
    return (user.get("nom") or "").strip() or (user.get("email") or "")


def _salle(salle: str) -> str:
    try:
        return svc.salle_valide(salle)
    except svc.Refus as e:
        raise HTTPException(404, str(e)) from None


def _inv_salle(conn, inventaire_id: int) -> str:
    r = conn.execute("SELECT salle FROM encre_inventaires WHERE id=?", (inventaire_id,)).fetchone()
    if not r:
        raise HTTPException(404, "Inventaire introuvable.")
    return r["salle"]


@router.get("/api/stock/salles/{salle}")
def lire_salle(salle: str, request: Request, inventaire: Optional[int] = None):
    require_stock(request)
    s = _salle(salle)
    with get_db() as conn:
        return svc.etat_salle(conn, s, inventaire)


# ── Étagères ─────────────────────────────────────────────────────────

@router.post("/api/stock/salles/{salle}/etageres")
async def creer_etagere(salle: str, request: Request):
    user = require_stock_write(request)
    s = _salle(salle)
    body = await request.json()
    with get_db() as conn:
        try:
            eid = svc.enregistrer_etagere(conn, s, body or {}, _auteur(user))
        except svc.Refus as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    log_action(user=user, action="CREATE", module="stock", objet=f"Étagère {s} #{eid}",
               detail=body, ip=_ip(request))
    return {"ok": True, "id": eid}


@router.put("/api/stock/salles/{salle}/etageres/{etagere_id}")
async def modifier_etagere(salle: str, etagere_id: int, request: Request):
    user = require_stock_write(request)
    s = _salle(salle)
    body = await request.json()
    with get_db() as conn:
        try:
            svc.enregistrer_etagere(conn, s, body or {}, _auteur(user), etagere_id)
        except svc.Refus as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    log_action(user=user, action="UPDATE", module="stock", objet=f"Étagère {s} #{etagere_id}",
               detail=body, ip=_ip(request))
    return {"ok": True}


@router.delete("/api/stock/salles/{salle}/etageres/{etagere_id}")
def supprimer_etagere(salle: str, etagere_id: int, request: Request):
    user = require_stock_write(request)
    s = _salle(salle)
    with get_db() as conn:
        try:
            svc.retirer_etagere(conn, s, etagere_id, _auteur(user))
        except svc.Refus as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    log_action(user=user, action="DELETE", module="stock", objet=f"Étagère {s} #{etagere_id}",
               ip=_ip(request))
    return {"ok": True}


# ── Inventaires ──────────────────────────────────────────────────────

@router.post("/api/stock/salles/{salle}/inventaires")
async def ouvrir_inventaire(salle: str, request: Request):
    user = require_stock_write(request)
    s = _salle(salle)
    body = await request.json()
    with get_db() as conn:
        try:
            iid = svc.ouvrir(conn, s, (body or {}).get("date_comptage") or "", _auteur(user))
        except svc.Refus as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    log_action(user=user, action="CREATE", module="stock",
               objet=f"Inventaire encres #{iid} ({s})", detail=body, ip=_ip(request))
    return {"ok": True, "id": iid}


@router.post("/api/stock/encres-inventaires/{inventaire_id}/lignes")
async def ajouter_ligne(inventaire_id: int, request: Request):
    user = require_stock_write(request)
    body = await request.json()
    with get_db() as conn:
        _inv_salle(conn, inventaire_id)
        try:
            lid = svc.ajouter_ligne(conn, inventaire_id, body or {}, _auteur(user))
        except svc.Refus as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    return {"ok": True, "id": lid}


@router.put("/api/stock/encres-inventaires/{inventaire_id}/lignes/{ligne_id}")
async def modifier_ligne(inventaire_id: int, ligne_id: int, request: Request):
    user = require_stock_write(request)
    body = await request.json()
    with get_db() as conn:
        _inv_salle(conn, inventaire_id)
        try:
            svc.modifier_ligne(conn, inventaire_id, ligne_id, body or {}, _auteur(user))
        except svc.Refus as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    return {"ok": True}


@router.delete("/api/stock/encres-inventaires/{inventaire_id}/lignes/{ligne_id}")
def supprimer_ligne(inventaire_id: int, ligne_id: int, request: Request):
    require_stock_write(request)
    with get_db() as conn:
        _inv_salle(conn, inventaire_id)
        try:
            svc.supprimer_ligne(conn, inventaire_id, ligne_id)
        except svc.Refus as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    return {"ok": True}


@router.put("/api/stock/encres-inventaires/{inventaire_id}/vides")
async def marquer_vide(inventaire_id: int, request: Request):
    """Emplacement vérifié sans pot : coché dans la liste de l'inventaire."""
    user = require_stock_write(request)
    body = await request.json() or {}
    with get_db() as conn:
        _inv_salle(conn, inventaire_id)
        try:
            svc.marquer_vide(conn, inventaire_id, int(body.get("etagere_id") or 0),
                             body.get("niveau"), bool(body.get("vide")), _auteur(user))
        except svc.Refus as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    return {"ok": True}


@router.post("/api/stock/encres-inventaires/{inventaire_id}/cloturer")
def cloturer(inventaire_id: int, request: Request):
    user = require_stock_write(request)
    with get_db() as conn:
        s = _inv_salle(conn, inventaire_id)
        try:
            bilan = svc.cloturer(conn, inventaire_id, _auteur(user))
        except svc.Refus as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    log_action(user=user, action="INVENTAIRE", module="stock",
               objet=f"Inventaire encres #{inventaire_id} ({s})", detail=bilan, ip=_ip(request))
    return {"ok": True, **bilan}


@router.delete("/api/stock/encres-inventaires/{inventaire_id}")
def abandonner(inventaire_id: int, request: Request):
    user = require_stock_write(request)
    with get_db() as conn:
        s = _inv_salle(conn, inventaire_id)
        try:
            svc.abandonner(conn, inventaire_id)
        except svc.Refus as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    log_action(user=user, action="DELETE", module="stock",
               objet=f"Inventaire encres #{inventaire_id} ({s})", ip=_ip(request))
    return {"ok": True}


@router.get("/api/stock/encres-inventaires/{inventaire_id}/pdf")
def exporter_pdf(inventaire_id: int, request: Request):
    """PDF de l'inventaire : emplacements et pots comptés, puis écarts RVGI."""
    require_stock(request)
    with get_db() as conn:
        s = _inv_salle(conn, inventaire_id)
        etat = svc.etat_salle(conn, s, inventaire_id)
    inv = etat["inventaire"]
    if not inv or inv["id"] != inventaire_id:
        raise HTTPException(404, "Inventaire introuvable.")
    contenu = salle_encre_pdf.generer(etat)
    nom = f"inventaire-encres-{s.lower()}-{(inv['date_comptage'] or '')[:10]}.pdf"
    return Response(contenu, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{nom}"'})
