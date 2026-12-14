"""Salle d'encre — API (MyStock › Plan entrepôt › salle).

Lecture : tout compte qui a MyStock. Écriture : mêmes droits que les
inventaires MyStock (le commercial lit seulement). Le stock RVGI n'est jamais
modifié : voir `app.services.salle_encre`.
"""

from __future__ import annotations

from typing import Optional

import html
import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import Response

from database import get_db
from app.routers.stock import require_stock, require_stock_write
from app.services import salle_encre as svc
from app.services import salle_encre_pdf
from app.services.audit_service import log_action

router = APIRouter()
logger = logging.getLogger(__name__)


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


@router.get("/api/stock/salles-encre")
def lister_salles(request: Request):
    """Salles à étagères et leur échéance d'inventaire (menu de MyStock)."""
    require_stock(request)
    with get_db() as conn:
        return {"salles": svc.salles_inventoriees(conn)}


@router.put("/api/stock/salles/{salle}/frequence")
async def regler_frequence(salle: str, request: Request):
    user = require_stock_write(request)
    s = _salle(salle)
    body = await request.json() or {}
    with get_db() as conn:
        avant = svc.frequence(conn, s)
        try:
            j = svc.regler_frequence(conn, s, body.get("frequence_jours"), _auteur(user))
        except svc.Refus as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
        ech = svc.echeance(conn, s)
    log_action(user=user, action="UPDATE", module="stock",
               objet=f"Fréquence d'inventaire de la salle {s}",
               detail={"avant": avant, "apres": j}, ip=_ip(request))
    return {"ok": True, "echeance": ech}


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


@router.put("/api/stock/encres-inventaires/{inventaire_id}/vides")
async def marquer_vide(inventaire_id: int, request: Request):
    """« Aucun pot » sur un emplacement : vérifié, rien dessus (ou retrait de la marque)."""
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
    log_action(user=user, action="UPDATE", module="stock",
               objet=f"Inventaire des encres #{inventaire_id} — emplacement {body.get('etagere_id')}/{body.get('niveau')}",
               detail={"aucun_pot": bool(body.get("vide"))}, ip=_ip(request))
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


def _fkg(v) -> str:
    return f"{float(v or 0):,.1f}".replace(",", " ").replace(".", ",") + " kg"


def _envoyer_cloture(salle: str, inventaire_id: int, auteur: str) -> None:
    """PDF de l'inventaire clos, envoyé aux destinataires de config.py.

    Tâche de fond : un envoi lent ou en échec ne bloque ni ne défait la clôture.
    """
    from config import ENCRE_INVENTAIRE_DESTINATAIRES
    from app.services.email_service import send_email
    if not ENCRE_INVENTAIRE_DESTINATAIRES:
        return
    try:
        with get_db() as conn:
            etat = svc.etat_salle(conn, salle, inventaire_id)
        inv = etat["inventaire"]
        contenu = salle_encre_pdf.generer(etat)
        jour = (inv["date_comptage"] or "")[:10]
        jj = "/".join(reversed(jour.split("-"))) if jour else ""
        compte = sum(r["compte_kg"] for r in inv["recap"])
        rvgi = sum(r["stock_rvgi_kg"] for r in inv["recap"])
        nb_ecarts = sum(1 for r in inv["recap"] if abs(r["ecart_kg"]) > 0.001)
        nom_salle = html.escape(etat["salle"]["libelle"])
        corps = (
            f"<p>Inventaire des encres de la salle <b>{nom_salle}</b> du {jj}, clos par "
            f"{html.escape(auteur)}.</p>"
            f"<table cellpadding='6' style='border-collapse:collapse'>"
            f"<tr><td>Compté</td><td><b>{_fkg(compte)}</b></td></tr>"
            f"<tr><td>Stock RVGI à la clôture</td><td><b>{_fkg(rvgi)}</b></td></tr>"
            f"<tr><td>Écart</td><td><b>{_fkg(compte - rvgi)}</b></td></tr>"
            f"<tr><td>Encres en écart</td><td><b>{nb_ecarts}</b></td></tr></table>"
            "<p>Le détail par emplacement et les écarts sont dans le PDF joint. "
            "RVGI fait foi : les écarts confirmés se corrigent dans RVGI.</p>"
        )
        ok = send_email(
            ENCRE_INVENTAIRE_DESTINATAIRES,
            f"Inventaire des encres du {jj} — {etat['salle']['libelle']}",
            corps,
            attachments=[{"filename": f"inventaire-encres-{salle.lower()}-{jour}.pdf",
                          "content": contenu, "mime": "application/pdf"}],
        )
        if not ok:
            logger.error("Inventaire encres #%s : envoi du PDF en échec", inventaire_id)
    except Exception:
        logger.exception("Inventaire encres #%s : envoi du PDF impossible", inventaire_id)


@router.post("/api/stock/encres-inventaires/{inventaire_id}/cloturer")
def cloturer(inventaire_id: int, request: Request, taches: BackgroundTasks):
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
    from config import ENCRE_INVENTAIRE_DESTINATAIRES
    taches.add_task(_envoyer_cloture, s, inventaire_id, _auteur(user))
    return {"ok": True, **bilan, "envoye_a": ENCRE_INVENTAIRE_DESTINATAIRES}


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


@router.get("/api/stock/salles/{salle}/feuille-comptage")
def feuille_comptage(salle: str, request: Request):
    """Feuille vierge à imprimer : inventaire à la main, emplacement par emplacement."""
    require_stock(request)
    s = _salle(salle)
    with get_db() as conn:
        try:
            etat = svc.etat_salle(conn, s)
        except svc.Refus as e:
            raise HTTPException(404, str(e)) from None
    contenu = salle_encre_pdf.generer_feuille(etat)
    # inline : le PDF s'ouvre dans le navigateur, prêt à imprimer.
    return Response(contenu, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="feuille-comptage-encres-{s.lower()}.pdf"'})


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
