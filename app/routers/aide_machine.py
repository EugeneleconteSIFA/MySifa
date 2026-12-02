"""MySifa — Aide machine (onglet de la Saisie Production).

Routes : /api/aide-machine/*
Accès  : ROLES_AIDE_MACHINE (config.py) — superadmin pendant la mise au point.
Édition des fiches et envoi de documents : ROLES_AIDE_MACHINE_EDITION.

- fiches de formation et de dépannage (`aide_machine_fiches`) ;
- documents machine rangés dans la GED, sous « Documentation machines »
  (voir app/services/aide_machine.py) ;
- diagnostic assisté par l'IA (app/services/aide_machine_ia.py), historique
  des questions et avis du conducteur.
"""
from __future__ import annotations

import json
import re
from typing import List, Optional

from fastapi import (APIRouter, BackgroundTasks, File, Form, HTTPException, Request,
                     UploadFile)
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.core.database import get_db
from app.routers import qualite_ged as ged
from app.services import aide_machine as am
from app.services import aide_machine_ia, ia_usage
from app.services.auth_service import effective_role, get_current_user
from config import (AIDE_MACHINE_IA_MODELE, ROLES_AIDE_MACHINE, ROLES_AIDE_MACHINE_EDITION,
                    aide_machine_themes)

router = APIRouter(prefix="/api/aide-machine", tags=["aide-machine"])

_PHOTO_MAX = 10 * 1024 * 1024
_INLINE = {"pdf", "png", "jpg", "jpeg", "webp", "gif"}


def _acces(request: Request) -> dict:
    user = get_current_user(request)
    if effective_role(user) not in ROLES_AIDE_MACHINE:
        raise HTTPException(status_code=403, detail="Aide machine réservée pour le moment au super admin.")
    return user


def _edition(request: Request) -> dict:
    user = _acces(request)
    if effective_role(user) not in ROLES_AIDE_MACHINE_EDITION:
        raise HTTPException(status_code=403, detail="Modification réservée au super admin.")
    return user


def _machine_connue(conn, machine: str) -> str:
    machine = (machine or "").strip()
    noms = {m["nom"] for m in am.machines_actives(conn)}
    if machine not in noms:
        raise HTTPException(status_code=400, detail="Machine inconnue — choisir une machine active.")
    return machine


# ─── Référentiel ─────────────────────────────────────────────────────

@router.get("/referentiel")
def referentiel(request: Request):
    user = _acces(request)
    with get_db() as conn:
        arbo = am.arborescence(conn, user.get("id"))
        machines = [m["nom"] for m in am.machines_actives(conn)]
    return {"themes": aide_machine_themes(), "machines": machines,
            "ged_racine_id": arbo["racine_id"], "ged_dossiers": arbo["machines"],
            "ged_toutes_id": arbo["toutes_id"],
            "edition": effective_role(user) in ROLES_AIDE_MACHINE_EDITION,
            "modele": AIDE_MACHINE_IA_MODELE}


# ─── Fiches ──────────────────────────────────────────────────────────

class FicheIn(BaseModel):
    titre: str
    theme: str = "formation"
    machines: List[str] = []
    equipement: str = ""
    contenu: str = ""
    ordre: Optional[int] = None


def _fiche_valide(conn, body: FicheIn) -> dict:
    titre = (body.titre or "").strip()[:160]
    if not titre:
        raise HTTPException(status_code=400, detail="Titre obligatoire.")
    if body.theme not in am.themes_valides():
        raise HTTPException(status_code=400, detail="Thème inconnu.")
    noms = {m["nom"] for m in am.machines_actives(conn)}
    inconnues = [m for m in body.machines if m not in noms]
    if inconnues:
        raise HTTPException(status_code=400, detail="Machine inconnue : " + ", ".join(inconnues) + ".")
    contenu = (body.contenu or "").strip()
    if len(contenu) > 60000:
        raise HTTPException(status_code=400, detail="Contenu trop long — 60 000 caractères au plus.")
    return {"titre": titre, "theme": body.theme, "machines": json.dumps(sorted(set(body.machines)), ensure_ascii=False),
            "equipement": (body.equipement or "").strip()[:80], "contenu": contenu}


@router.get("/fiches")
def lister_fiches(request: Request, machine: str = "", theme: str = "", q: str = ""):
    _acces(request)
    with get_db() as conn:
        return {"fiches": am.fiches(conn, machine=machine or None, theme=theme or None, q=q or None)}


@router.get("/fiches/{fid}")
def lire_fiche(fid: int, request: Request):
    _acces(request)
    with get_db() as conn:
        f = am.fiche(conn, fid)
    if not f or not f.get("actif"):
        raise HTTPException(status_code=404, detail="Fiche introuvable.")
    return f


@router.post("/fiches")
def creer_fiche(body: FicheIn, request: Request):
    user = _edition(request)
    with get_db() as conn:
        v = _fiche_valide(conn, body)
        ordre = body.ordre if body.ordre is not None else (
            conn.execute("SELECT COALESCE(MAX(ordre),0)+10 FROM aide_machine_fiches").fetchone()[0])
        now = am._now()
        cur = conn.execute(
            """INSERT INTO aide_machine_fiches (titre, theme, machines, equipement, contenu, ordre,
                   source, actif, cree_le, maj_le, maj_par) VALUES (?,?,?,?,?,?,?,1,?,?,?)""",
            (v["titre"], v["theme"], v["machines"], v["equipement"], v["contenu"], ordre,
             "Saisie dans MySifa", now, now, user.get("nom")))
        conn.commit()
        return am.fiche(conn, cur.lastrowid)


@router.put("/fiches/{fid}")
def modifier_fiche(fid: int, body: FicheIn, request: Request):
    user = _edition(request)
    with get_db() as conn:
        if not am.fiche(conn, fid):
            raise HTTPException(status_code=404, detail="Fiche introuvable.")
        v = _fiche_valide(conn, body)
        conn.execute(
            """UPDATE aide_machine_fiches SET titre=?, theme=?, machines=?, equipement=?, contenu=?,
                   ordre=COALESCE(?, ordre), maj_le=?, maj_par=? WHERE id=?""",
            (v["titre"], v["theme"], v["machines"], v["equipement"], v["contenu"], body.ordre,
             am._now(), user.get("nom"), fid))
        conn.commit()
        return am.fiche(conn, fid)


@router.delete("/fiches/{fid}")
def retirer_fiche(fid: int, request: Request):
    """Retrait doux : la fiche n'est plus proposée ni lue par l'IA."""
    user = _edition(request)
    with get_db() as conn:
        n = conn.execute("UPDATE aide_machine_fiches SET actif=0, maj_le=?, maj_par=? WHERE id=? AND actif=1",
                         (am._now(), user.get("nom"), fid)).rowcount
        conn.commit()
    if not n:
        raise HTTPException(status_code=404, detail="Fiche introuvable.")
    return {"ok": True}


# ─── Documents (GED) ─────────────────────────────────────────────────

@router.get("/documents")
def lister_documents(request: Request, machine: str = ""):
    user = _acces(request)
    with get_db() as conn:
        arbo = am.arborescence(conn, user.get("id"))
        docs = am.documents(conn, arbo, machine=machine or None)
    return {"documents": docs, "ged_racine_id": arbo["racine_id"]}


@router.post("/documents")
async def envoyer_documents(request: Request, background: BackgroundTasks,
                            machine: str = Form(""), fichiers: List[UploadFile] = File(...)):
    """Range les fichiers dans le dossier GED de la machine (« Toutes machines »
    si `machine` est vide). Texte extrait et indexé comme tout envoi GED."""
    user = _edition(request)
    crees, erreurs = [], []
    with get_db() as conn:
        arbo = am.arborescence(conn, user.get("id"))
        if machine:
            machine = _machine_connue(conn, machine)
            dossier = arbo["machines"][machine]
        else:
            dossier = arbo["toutes_id"]
        for up in fichiers:
            if not up or not up.filename:
                continue
            try:
                path, ext, size, sha = ged._store_upload(up)
            except HTTPException as e:
                erreurs.append({"nom": up.filename, "detail": str(e.detail)})
                continue
            nom = ged._uniq_file_name(conn, dossier, ged._clean_name(up.filename, "document"))
            now = am._now()
            cur = conn.execute(
                """INSERT INTO qualite_ged_files
                   (folder_id, nom, ext, mime_type, description, tags, link_type, link_id,
                    contenu_txt, index_status, created_at, created_by, updated_at, updated_by)
                   VALUES (?,?,?,?,NULL,'machine',NULL,NULL,'','pending',?,?,?,?)""",
                (dossier, nom, ext, up.content_type, now, user["id"], now, user["id"]))
            file_id = cur.lastrowid
            conn.execute(
                """INSERT INTO qualite_ged_file_versions
                   (file_id, version, storage_path, size_bytes, sha256, original_name,
                    is_current, commentaire, uploaded_at, uploaded_by)
                   VALUES (?,1,?,?,?,?,1,NULL,?,?)""",
                (file_id, path, size, sha, up.filename or nom, now, user["id"]))
            ged._fts_sync(conn, file_id, nom, "", "machine", "")
            conn.commit()
            if size <= ged.INLINE_SYNC_BYTES:
                ged._index_file(file_id, path, ext)
            else:
                background.add_task(ged._index_file, file_id, path, ext)
            crees.append({"id": file_id, "nom": nom})
    return {"crees": crees, "erreurs": erreurs}


@router.get("/documents/{file_id}/fichier")
def ouvrir_document(file_id: int, request: Request):
    """PDF et images s'ouvrent dans le navigateur, le reste se télécharge."""
    user = _acces(request)
    with get_db() as conn:
        arbo = am.arborescence(conn, user.get("id"))
        doc = am.document_dans_arbo(conn, arbo, file_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Document introuvable.")
        frow, v = ged._serve_version(conn, file_id, None, inline=True)
    ext = (doc.get("ext") or "").lower()
    safe = re.sub(r"[^A-Za-z0-9._ -]+", "_", frow["nom"] or "document")
    mode = "inline" if ext in _INLINE else "attachment"
    return FileResponse(v["storage_path"], media_type=frow["mime_type"] or "application/octet-stream",
                        headers={"Content-Disposition": f'{mode}; filename="{safe}"'})


# ─── Diagnostic ──────────────────────────────────────────────────────

@router.post("/demander")
async def demander(request: Request, question: str = Form(""), machine: str = Form(""),
                   no_dossier: str = Form(""), historique: str = Form(""),
                   photo: Optional[UploadFile] = File(None)):
    user = _acces(request)
    question = (question or "").strip()[:3000]
    if not question and not (photo and photo.filename):
        raise HTTPException(status_code=400, detail="Décrire le problème ou joindre une photo.")
    piece = None
    if photo and photo.filename:
        mime = (photo.content_type or "").lower()
        if mime not in aide_machine_ia.IMAGES:
            raise HTTPException(status_code=400, detail="Photo illisible — formats acceptés : JPG, PNG, WEBP, GIF.")
        contenu = await photo.read(_PHOTO_MAX + 1)
        if len(contenu) > _PHOTO_MAX:
            raise HTTPException(status_code=400, detail="Photo trop lourde — 10 Mo au plus.")
        piece = {"mime": mime, "contenu": contenu}
    try:
        hist = json.loads(historique) if historique else []
        hist = [h for h in hist if isinstance(h, dict)][-4:] if isinstance(hist, list) else []
    except ValueError:
        hist = []
    if not question:
        question = "Que signifie ce qui est affiché sur la photo, et que faire ?"
    with get_db() as conn:
        machine = _machine_connue(conn, machine)
        try:
            with ia_usage.suivi(user, "aide_machine", "fabrication"):
                rep = aide_machine_ia.demander(conn, machine=machine, question=question,
                                               no_dossier=no_dossier or None, historique=hist, photo=piece)
        except aide_machine_ia.AideMachineErreur as e:
            raise HTTPException(status_code=502, detail=str(e))
        cur = conn.execute(
            """INSERT INTO aide_machine_questions (user_id, user_nom, machine, no_dossier, question,
                   reponse, modele, avec_photo, cree_le) VALUES (?,?,?,?,?,?,?,?,?)""",
            (user.get("id"), user.get("nom"), machine, (no_dossier or None), question,
             json.dumps(rep, ensure_ascii=False), rep.get("modele"), 1 if piece else 0, am._now()))
        conn.commit()
    return {"id": cur.lastrowid, "question": question, **rep}


@router.get("/historique")
def historique(request: Request, machine: str = "", limite: int = 30):
    _acces(request)
    limite = max(1, min(int(limite or 30), 100))
    with get_db() as conn:
        rows = conn.execute(
            """SELECT id, user_nom, machine, no_dossier, question, reponse, avec_photo, avis, cree_le
                 FROM aide_machine_questions
                WHERE (?='' OR machine=?) ORDER BY id DESC LIMIT ?""",
            (machine, machine, limite)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["reponse"] = json.loads(d["reponse"] or "{}")
        except ValueError:
            d["reponse"] = {}
        out.append(d)
    return {"questions": out}


class AvisIn(BaseModel):
    utile: bool


@router.post("/questions/{qid}/avis")
def donner_avis(qid: int, body: AvisIn, request: Request):
    _acces(request)
    with get_db() as conn:
        n = conn.execute("UPDATE aide_machine_questions SET avis=? WHERE id=?",
                         (1 if body.utile else 0, qid)).rowcount
        conn.commit()
    if not n:
        raise HTTPException(status_code=404, detail="Question introuvable.")
    return {"ok": True}
