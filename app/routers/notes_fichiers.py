"""MySifa — Mes notes : documents joints (bloc « fichier ») et import d'un
tableur en tableau.

Inclus AVANT app/routers/postit.py dans main.py : `/api/postits/fichiers/…`
serait sinon lu comme `/api/postits/{postit_id}`. Les droits passent par
`exiger_droit` sur la note qui porte le document.
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from config import UPLOAD_DIR
from database import get_db
from services.auth_service import get_current_user
from app.services.notes import exiger_droit, maintenant
from app.services import notes_fichiers as nf

router = APIRouter(tags=["postits"])


def _user_id(request: Request) -> int:
    return int(get_current_user(request)["id"])


async def _lire_envoi(fichier: UploadFile) -> bytes:
    limite = nf.FICHIER_MAX_MO * 1024 * 1024
    brut = await fichier.read(limite + 1)
    if len(brut) > limite:
        raise HTTPException(400, f"Document trop lourd — {nf.FICHIER_MAX_MO} Mo au plus.")
    return brut


@router.post("/api/postits/{postit_id}/fichiers")
async def joindre(postit_id: int, request: Request, fichier: UploadFile = File(...)):
    user_id = _user_id(request)
    brut = await _lire_envoi(fichier)
    nom = os.path.basename((fichier.filename or "document").replace("\\", "/"))[:200] or "document"
    try:
        ext, mime = nf.controler(nom, brut)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    with get_db() as conn:
        exiger_droit(conn, user_id, postit_id, "ecrire")
        relatif = os.path.join("notes", datetime.now().strftime("%Y/%m"), f"{uuid.uuid4().hex}.{ext}")
        complet = os.path.join(UPLOAD_DIR, relatif)
        os.makedirs(os.path.dirname(complet), exist_ok=True)
        with open(complet, "wb") as f:
            f.write(brut)
        cur = conn.execute(
            "INSERT INTO note_fichiers (note_id, user_id, chemin, nom, ext, mime, taille, cree_le) VALUES (?,?,?,?,?,?,?,?)",
            (postit_id, user_id, relatif, nom, ext, mime, len(brut), maintenant()),
        )
        conn.commit()
        fid = cur.lastrowid
    return {"id": fid, "nom": nom, "ext": ext, "taille": len(brut), "tableur": ext in nf.TABLEURS}


def _fichier(conn, user_id: int, fid: int) -> dict:
    row = conn.execute("SELECT * FROM note_fichiers WHERE id=?", (fid,)).fetchone()
    if not row:
        raise HTTPException(404, "Document introuvable.")
    exiger_droit(conn, user_id, row["note_id"], "lire")
    return dict(row)


@router.get("/api/postits/fichiers/{fid}")
def telecharger(fid: int, request: Request, apercu: int = 0):
    user_id = _user_id(request)
    with get_db() as conn:
        f = _fichier(conn, user_id, fid)
    chemin = os.path.join(UPLOAD_DIR, f["chemin"])
    if not os.path.isfile(chemin):
        raise HTTPException(404, "Document introuvable.")
    # Téléchargement par défaut. Seul un PDF (signature vérifiée à l'envoi)
    # s'affiche en ligne, pour l'aperçu dans la note.
    en_ligne = bool(apercu) and f["ext"] == "pdf"
    return FileResponse(chemin, media_type=nf.FORMATS.get(f["ext"], ("application/octet-stream",))[0],
                        filename=f["nom"], content_disposition_type="inline" if en_ligne else "attachment",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=86400"})


@router.get("/api/postits/fichiers/{fid}/tableau")
def fichier_en_tableau(fid: int, request: Request):
    user_id = _user_id(request)
    with get_db() as conn:
        f = _fichier(conn, user_id, fid)
    try:
        with open(os.path.join(UPLOAD_DIR, f["chemin"]), "rb") as fh:
            return nf.lire_grille(fh.read(), f["ext"])
    except FileNotFoundError:
        raise HTTPException(404, "Document introuvable.")
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/api/postits/{postit_id}/tableau-import")
async def importer_tableau(postit_id: int, request: Request, fichier: UploadFile = File(...)):
    """Convertit un CSV ou un XLSX en lignes de tableau, sans garder le fichier."""
    user_id = _user_id(request)
    brut = await _lire_envoi(fichier)
    try:
        ext, _ = nf.controler(fichier.filename or "", brut)
        grille = nf.lire_grille(brut, ext)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    with get_db() as conn:
        exiger_droit(conn, user_id, postit_id, "ecrire")
    return grille
