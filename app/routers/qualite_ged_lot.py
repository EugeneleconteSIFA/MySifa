"""MySifa - Explorateur GED : actions sur une selection de plusieurs elements.

Route prefix : /api/qualite/ged/lot

Pourquoi un endpoint groupe plutot qu'une boucle cote navigateur :
- Corbeille : un seul trash_id pour tout ce qui part dans le meme geste. La
  corbeille affiche alors une seule ligne, et « Restaurer » remet tout en place
  d'un coup, comme l'annulation d'un explorateur de bureau.
- ZIP : un seul telechargement. Le navigateur bloque une rafale de
  telechargements lances l'un apres l'autre.

Le deplacement, lui, reutilise PUT /files/{id} et PUT /folders/{id} : chaque
element a son propre controle (cycle, nom en double) et son message d'erreur.
"""
from __future__ import annotations

import io
import os
import re
import uuid
import zipfile
from typing import List

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from app.core.database import get_db
from app.routers.qualite_ged import (
    ZIP_MAX_BYTES, _breadcrumb_from, _current_version, _descendants,
    _folder_map, _fts_delete, _now, _require_ged, _strip_accents,
)

router = APIRouter()

LOT_MAX = 500


class Lot(BaseModel):
    fichiers: List[int] = []
    dossiers: List[int] = []


def _ids(raw: str) -> List[int]:
    out = []
    for p in (raw or "").split(","):
        p = p.strip()
        if p.isdigit():
            out.append(int(p))
    return out


def _controle_taille(fichiers: list, dossiers: list) -> None:
    if not fichiers and not dossiers:
        raise HTTPException(status_code=400, detail="Aucun element selectionne.")
    if len(fichiers) + len(dossiers) > LOT_MAX:
        raise HTTPException(status_code=400,
                            detail=f"Selection trop grande - {LOT_MAX} elements au plus.")


@router.post("/api/qualite/ged/lot/corbeille")
def ged_lot_corbeille(body: Lot, request: Request):
    """Met a la corbeille fichiers et dossiers (recursivement) sous un meme
    trash_id."""
    user = _require_ged(request)
    fichiers = sorted(set(i for i in body.fichiers if i > 0))
    dossiers = sorted(set(i for i in body.dossiers if i > 0))
    _controle_taille(fichiers, dossiers)
    trash_id = uuid.uuid4().hex
    now = _now()
    with get_db() as conn:
        tous_dossiers = set()
        for d in dossiers:
            ok = conn.execute(
                "SELECT 1 FROM qualite_ged_folders WHERE id=? AND deleted_at IS NULL", (d,)
            ).fetchone()
            if ok:
                tous_dossiers.add(d)
                tous_dossiers.update(_descendants(conn, d))
        n = 0
        if tous_dossiers:
            ids = sorted(tous_dossiers)
            qm = ",".join("?" * len(ids))
            touches = [r["id"] for r in conn.execute(
                f"SELECT id FROM qualite_ged_files WHERE folder_id IN ({qm}) "
                f"AND deleted_at IS NULL", ids).fetchall()]
            conn.execute(
                f"UPDATE qualite_ged_files SET deleted_at=?, deleted_by=?, trash_id=? "
                f"WHERE folder_id IN ({qm}) AND deleted_at IS NULL",
                [now, user["id"], trash_id] + ids,
            )
            cur = conn.execute(
                f"UPDATE qualite_ged_folders SET deleted_at=?, deleted_by=?, trash_id=? "
                f"WHERE id IN ({qm}) AND deleted_at IS NULL",
                [now, user["id"], trash_id] + ids,
            )
            n += cur.rowcount
            for fid in touches:
                _fts_delete(conn, fid)
        for f in fichiers:
            cur = conn.execute(
                "UPDATE qualite_ged_files SET deleted_at=?, deleted_by=?, trash_id=? "
                "WHERE id=? AND deleted_at IS NULL",
                (now, user["id"], trash_id, f),
            )
            if cur.rowcount:
                n += 1
                _fts_delete(conn, f)
        conn.commit()
    if not n:
        raise HTTPException(status_code=404, detail="Elements introuvables.")
    return {"ok": True, "trash_id": trash_id, "count": n}


@router.get("/api/qualite/ged/lot/zip")
def ged_lot_zip(request: Request, fichiers: str = "", dossiers: str = ""):
    """ZIP d'une selection : chaque dossier avec son arborescence, chaque
    fichier a la racine de l'archive (version courante)."""
    _require_ged(request)
    f_ids = _ids(fichiers)
    d_ids = _ids(dossiers)
    _controle_taille(f_ids, d_ids)
    with get_db() as conn:
        fmap = _folder_map(conn)
        entrees = []   # (file_id, nom, chemin dans l'archive)
        for d in d_ids:
            if d not in fmap:
                continue
            base_depth = len(_breadcrumb_from(fmap, d)) - 1
            ids = [d] + _descendants(conn, d)
            rel = {i: "/".join(b["nom"] for b in _breadcrumb_from(fmap, i)[base_depth:])
                   for i in ids}
            qm = ",".join("?" * len(ids))
            for r in conn.execute(
                f"SELECT id, nom, folder_id FROM qualite_ged_files "
                f"WHERE deleted_at IS NULL AND folder_id IN ({qm})", ids
            ).fetchall():
                entrees.append((r["id"], r["nom"], rel.get(r["folder_id"], "")))
        if f_ids:
            qm = ",".join("?" * len(f_ids))
            for r in conn.execute(
                f"SELECT id, nom FROM qualite_ged_files "
                f"WHERE deleted_at IS NULL AND id IN ({qm})", f_ids
            ).fetchall():
                entrees.append((r["id"], r["nom"], ""))

        total = 0
        vus = set()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for fid, nom, sous in entrees:
                v = _current_version(conn, fid)
                if not v or not v["storage_path"] or not os.path.exists(v["storage_path"]):
                    continue
                total += v["size_bytes"] or 0
                if total > ZIP_MAX_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="Selection trop volumineuse pour un export ZIP (limite 300 Mo).",
                    )
                arc = f"{sous}/{nom}" if sous else nom
                # Deux fichiers de meme nom pris dans deux dossiers differents
                # atterrissent tous deux a la racine : on suffixe le second.
                base, ext = os.path.splitext(arc)
                k = 2
                while arc in vus:
                    arc = f"{base} ({k}){ext}"
                    k += 1
                vus.add(arc)
                zf.write(v["storage_path"], arcname=arc)
        data = buf.getvalue()

    if len(d_ids) == 1 and not f_ids and d_ids[0] in fmap:
        nom_zip = fmap[d_ids[0]]["nom"]
    else:
        nom_zip = "GED-selection"
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", _strip_accents(nom_zip)) or "selection"
    return Response(
        content=data, media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={safe}.zip"},
    )
