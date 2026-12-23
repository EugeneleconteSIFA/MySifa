import csv
import io
import json
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import sqlite3
from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from database import get_db
from services.auth_service import get_current_user, user_has_app_access
from app.services import compta_factor
from app.services.compta_factor import (
    cle_libelle as _libelle_key,
    norm as _norm,
    norm_code_vendeur as _norm_code_vendeur,
)

router = APIRouter()


def _require_compta(request: Request) -> dict:
    u = get_current_user(request)
    if not user_has_app_access(u, "compta"):
        raise HTTPException(status_code=403, detail="Accès réservé à MyCompta")
    return u


@router.get("/api/compta/acheteurs")
def list_acheteurs(request: Request, q: str = ""):
    _require_compta(request)
    qq = _norm(q)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM compta_acheteurs ORDER BY raison_sociale ASC"
        ).fetchall()
    out = [dict(r) for r in rows]
    if qq:
        out = [
            r
            for r in out
            if qq in _norm(r.get("raison_sociale") or "")
            or qq in _norm(r.get("identifiant") or "")
        ]
    return out


@router.post("/api/compta/acheteurs")
async def upsert_acheteurs(request: Request):
    _require_compta(request)
    body = await request.json()
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list) or len(items) == 0:
        raise HTTPException(status_code=400, detail="items requis")
    now = datetime.now().isoformat()
    with get_db() as conn:
        for it in items:
            if not isinstance(it, dict):
                continue
            code_vendeur = (it.get("code_vendeur") or "").strip() or None
            identifiant = str(it.get("identifiant") or "").strip()
            rs = str(it.get("raison_sociale") or "").strip()
            if not identifiant or not rs:
                continue
            conn.execute(
                """INSERT INTO compta_acheteurs (code_vendeur,identifiant,raison_sociale,created_at,updated_at)
                   VALUES (?,?,?,?,?)
                   ON CONFLICT(code_vendeur,identifiant) DO UPDATE SET
                     raison_sociale=excluded.raison_sociale,
                     updated_at=excluded.updated_at
                """,
                (code_vendeur, identifiant, rs, now, now),
            )
        conn.commit()
    return {"success": True}


@router.delete("/api/compta/acheteurs/{acheteur_id}")
def delete_acheteur(acheteur_id: int, request: Request):
    _require_compta(request)
    with get_db() as conn:
        conn.execute("DELETE FROM compta_acheteurs WHERE id=?", (acheteur_id,))
        conn.commit()
    return {"success": True}


@router.put("/api/compta/acheteurs/{acheteur_id}")
async def update_acheteur(acheteur_id: int, request: Request):
    _require_compta(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON invalide")
    code_vendeur = (body.get("code_vendeur") or "").strip() or None
    identifiant = str(body.get("identifiant") or "").strip()
    rs = str(body.get("raison_sociale") or "").strip()
    if not identifiant or not rs:
        raise HTTPException(status_code=400, detail="identifiant et raison_sociale requis")
    now = datetime.now().isoformat()
    with get_db() as conn:
        ex = conn.execute(
            "SELECT id FROM compta_acheteurs WHERE id=?",
            (acheteur_id,),
        ).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Acheteur introuvable")
        try:
            conn.execute(
                """UPDATE compta_acheteurs
                   SET code_vendeur=?, identifiant=?, raison_sociale=?, updated_at=?
                   WHERE id=?""",
                (code_vendeur, identifiant, rs, now, acheteur_id),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(
                status_code=409,
                detail="Conflit: un acheteur existe déjà avec ce code vendeur + identifiant",
            )
    return {"success": True}


# ── Relevés factor : (code vendeur, codification) → journal et compte ────
def _releve_valide(it: dict) -> tuple:
    code = _norm_code_vendeur(it.get("code_vendeur"))
    codif = str(it.get("codification") or "").strip().upper()
    journal = str(it.get("journal") or "").strip().upper()
    num = str(it.get("numero_compte") or "").strip()
    if not code or not codif or not journal or not num:
        raise HTTPException(
            status_code=400,
            detail="Code vendeur, codification, journal et numéro de compte obligatoires.",
        )
    return code, codif, journal, num, str(it.get("libelle") or "").strip() or None


@router.get("/api/compta/releves-factor")
def list_releves_factor(request: Request):
    _require_compta(request)
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM compta_releves_factor ORDER BY id").fetchall()
    return [dict(r) for r in rows]


@router.post("/api/compta/releves-factor")
async def create_releve_factor(request: Request):
    _require_compta(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON invalide")
    vals = _releve_valide(body)
    with get_db() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO compta_releves_factor "
                "(code_vendeur, codification, journal, numero_compte, libelle) VALUES (?,?,?,?,?)",
                vals,
            )
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail=f"Le relevé {vals[0]} {vals[1]} existe déjà.")
    return {"success": True, "id": cur.lastrowid}


@router.put("/api/compta/releves-factor/{releve_id}")
async def update_releve_factor(releve_id: int, request: Request):
    _require_compta(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON invalide")
    vals = _releve_valide(body)
    with get_db() as conn:
        try:
            cur = conn.execute(
                "UPDATE compta_releves_factor SET code_vendeur=?, codification=?, journal=?, "
                "numero_compte=?, libelle=?, updated_at=? WHERE id=?",
                (*vals, datetime.now().isoformat(), releve_id),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail=f"Le relevé {vals[0]} {vals[1]} existe déjà.")
    if not cur.rowcount:
        raise HTTPException(status_code=404, detail="Relevé introuvable.")
    return {"success": True}


@router.delete("/api/compta/releves-factor/{releve_id}")
def delete_releve_factor(releve_id: int, request: Request):
    _require_compta(request)
    with get_db() as conn:
        conn.execute("DELETE FROM compta_releves_factor WHERE id=?", (releve_id,))
        conn.commit()
    return {"success": True}


@router.get("/api/compta/comptes")
def list_comptes(request: Request, q: str = ""):
    _require_compta(request)
    qq = _norm(q)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM compta_comptes ORDER BY libelle_condense ASC"
        ).fetchall()
    out = [dict(r) for r in rows]
    if qq:
        out = [
            r
            for r in out
            if qq in _norm(r.get("libelle_condense") or "")
            or qq in _norm(r.get("numero_compte") or "")
        ]
    return out


@router.post("/api/compta/comptes")
async def upsert_comptes(request: Request):
    _require_compta(request)
    body = await request.json()
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list) or len(items) == 0:
        raise HTTPException(status_code=400, detail="items requis")
    now = datetime.now().isoformat()
    with get_db() as conn:
        for it in items:
            if not isinstance(it, dict):
                continue
            lib = str(it.get("libelle_condense") or "").strip()
            num = str(it.get("numero_compte") or "").strip()
            if not lib or not num:
                continue
            key = _libelle_key(lib)
            conn.execute(
                """INSERT INTO compta_comptes (libelle_condense,libelle_key,numero_compte,created_at,updated_at)
                   VALUES (?,?,?,?,?)
                   ON CONFLICT(libelle_key) DO UPDATE SET
                     libelle_condense=excluded.libelle_condense,
                     numero_compte=excluded.numero_compte,
                     updated_at=excluded.updated_at
                """,
                (lib, key, num, now, now),
            )
        conn.commit()
    return {"success": True}


@router.delete("/api/compta/comptes/{compte_id}")
def delete_compte(compte_id: int, request: Request):
    _require_compta(request)
    with get_db() as conn:
        conn.execute("DELETE FROM compta_comptes WHERE id=?", (compte_id,))
        conn.commit()
    return {"success": True}


@router.put("/api/compta/comptes/{compte_id}")
async def update_compte(compte_id: int, request: Request):
    _require_compta(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON invalide")
    lib = str(body.get("libelle_condense") or "").strip()
    num = str(body.get("numero_compte") or "").strip()
    if not lib or not num:
        raise HTTPException(status_code=400, detail="libelle_condense et numero_compte requis")
    key = _libelle_key(lib)
    if not key:
        raise HTTPException(status_code=400, detail="Libellé invalide")
    now = datetime.now().isoformat()
    with get_db() as conn:
        ex = conn.execute("SELECT id FROM compta_comptes WHERE id=?", (compte_id,)).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Compte introuvable")
        try:
            conn.execute(
                """UPDATE compta_comptes
                   SET libelle_condense=?, libelle_key=?, numero_compte=?, updated_at=?
                   WHERE id=?""",
                (lib, key, num, now, compte_id),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(
                status_code=409,
                detail="Conflit: un libellé existe déjà (clé de libellé déjà utilisée)",
            )
    return {"success": True}


def _sheet_by_name(wb, candidates: List[str]) -> Optional[str]:
    for cand in candidates:
        if cand in wb.sheetnames:
            return cand
    # case-insensitive fallback
    lower = {str(n).strip().lower(): n for n in wb.sheetnames}
    for cand in candidates:
        n = lower.get(str(cand).strip().lower())
        if n:
            return n
    return None


def _find_header_row(ws, required_headers: List[str], max_scan_rows: int = 30) -> Tuple[int, Dict[str, int]]:
    req = [str(x) for x in required_headers]
    for r_i, row in enumerate(ws.iter_rows(min_row=1, max_row=max_scan_rows, values_only=True), start=1):
        if not row:
            continue
        headers = [("" if v is None else str(v).strip()) for v in row]
        if not any(headers):
            continue
        idx = {h: i for i, h in enumerate(headers) if h}
        if all(h in idx for h in req):
            return r_i, idx
    raise HTTPException(status_code=400, detail="En-têtes introuvables dans la feuille Excel")


def _decode_bytes(contents: bytes) -> str:
    # cp1252 before latin-1: latin-1 never fails but mangles Factor exports (apostrophe → U+0092)
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return contents.decode(enc)
        except UnicodeDecodeError:
            continue
    return contents.decode("utf-8", errors="replace")


def _parse_delimited_text(text: str) -> List[List[str]]:
    t = (text or "").strip()
    if not t:
        raise HTTPException(status_code=400, detail="Contenu vide")
    sample = t[:8192]
    delimiter = ";"
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        first = t.split("\n", 1)[0]
        if "\t" in first:
            delimiter = "\t"
        elif ";" in first:
            delimiter = ";"
        elif "," in first:
            delimiter = ","
    reader = csv.reader(io.StringIO(t), delimiter=delimiter)
    rows: List[List[str]] = []
    for row in reader:
        if not row or all(not str(c or "").strip() for c in row):
            continue
        rows.append([str(c or "").strip() for c in row])
    if not rows:
        raise HTTPException(status_code=400, detail="Aucune ligne lisible dans le contenu")
    return rows


def _load_table_from_bytes(contents: bytes, filename: str = "") -> List[List[Any]]:
    fn = (filename or "").lower()
    if fn.endswith(".csv") or fn.endswith(".txt"):
        return _parse_delimited_text(_decode_bytes(contents))
    if not fn.endswith((".xlsx", ".xlsm", ".xls")):
        head = contents[:2048]
        if b";" in head or b"\t" in head or (b"," in head and b"\n" in head):
            try:
                return _parse_delimited_text(_decode_bytes(contents))
            except HTTPException:
                pass
    return _load_table_from_excel(contents)


def _load_table_from_excel(contents: bytes) -> List[List[Any]]:
    wb = _load_wb_from_upload(contents)
    sheet_name = _sheet_by_name(wb, ["IMPORT DU FACTOR", "Import du factor", "IMPORT", "FACTOR"])
    if not sheet_name and len(getattr(wb, "sheetnames", []) or []) == 1:
        sheet_name = wb.sheetnames[0]
    if not sheet_name:
        raise HTTPException(
            status_code=400,
            detail="Onglet 'IMPORT DU FACTOR' introuvable (ou fichier multi-feuilles non reconnu)",
        )
    ws = wb[sheet_name]
    return [list(row) for row in ws.iter_rows(values_only=True)]


def _transform_factor(fichiers: List[Tuple[str, List[List[Any]]]]) -> Dict[str, Any]:
    with get_db() as conn:
        corr = compta_factor.Correspondances(
            [dict(r) for r in conn.execute("SELECT * FROM compta_releves_factor ORDER BY id")],
            [dict(r) for r in conn.execute("SELECT libelle_key, numero_compte FROM compta_comptes")],
            [dict(r) for r in conn.execute(
                "SELECT code_vendeur, identifiant, raison_sociale FROM compta_acheteurs ORDER BY id")],
        )
    try:
        return compta_factor.transformer(fichiers, corr)
    except compta_factor.FactorIllisible as e:
        raise HTTPException(status_code=400, detail=str(e))


def _load_wb_from_upload(contents: bytes):
    from io import BytesIO
    from openpyxl import load_workbook

    try:
        return load_workbook(BytesIO(contents), read_only=True, data_only=True)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Excel invalide: {e}")


@router.post("/api/compta/transform")
async def transform_factor(request: Request, files: List[UploadFile] = File(...)):
    """Un ou plusieurs relevés du factor : un résultat par relevé reconnu."""
    _require_compta(request)
    tables: List[Tuple[str, List[List[Any]]]] = []
    for f in files:
        nom = f.filename or "import.xlsx"
        try:
            table = _load_table_from_bytes(await f.read(), nom)
            compta_factor.lire_lignes(table)
        except HTTPException as e:
            raise HTTPException(status_code=e.status_code, detail=f"{nom} : {e.detail}")
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"{nom} : {e}")
        tables.append((nom, table))
    return _transform_factor(tables)


@router.post("/api/compta/transform-paste")
async def transform_factor_paste(request: Request):
    _require_compta(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON invalide")
    text = str(body.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Collez au moins une ligne (en-têtes Factor inclus)")
    return _transform_factor([("Lignes collées", _parse_delimited_text(text))])


@router.post("/api/compta/import-acheteurs")
async def import_acheteurs_from_excel(request: Request, file: UploadFile = File(...)):
    _require_compta(request)
    contents = await file.read()
    wb = _load_wb_from_upload(contents)
    sheet_name = _sheet_by_name(wb, ["ACHETEURS", "acheteurs", "Acheteurs"])
    if not sheet_name:
        raise HTTPException(status_code=400, detail="Onglet 'ACHETEURS' introuvable")
    ws = wb[sheet_name]

    header_row, idx = _find_header_row(ws, ["Identifiant", "Raison sociale"])
    i_ident = idx["Identifiant"]
    i_rs = idx["Raison sociale"]
    # Code vendeur: soit une colonne explicitement, soit la 1ère colonne si différente des deux
    i_code = idx.get("Code vendeur", 0)

    now = datetime.now().isoformat()
    inserted = skipped = 0
    with get_db() as conn:
        for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
            if not row or all(v in (None, "") for v in row):
                continue
            code_v = str(row[i_code] or "").strip() or None
            ident = str(row[i_ident] or "").strip()
            rs = str(row[i_rs] or "").strip()
            if not ident or not rs:
                skipped += 1
                continue
            # UPSERT
            cur = conn.execute(
                """INSERT INTO compta_acheteurs (code_vendeur,identifiant,raison_sociale,created_at,updated_at)
                   VALUES (?,?,?,?,?)
                   ON CONFLICT(code_vendeur,identifiant) DO UPDATE SET
                     raison_sociale=excluded.raison_sociale,
                     updated_at=excluded.updated_at
                """,
                (code_v, ident, rs, now, now),
            )
            inserted += 1 if cur.rowcount == 1 else 0
        conn.commit()
    return {"success": True, "inserted": inserted, "updated": None, "skipped": skipped}


@router.post("/api/compta/import-comptes")
async def import_comptes_from_excel(request: Request, file: UploadFile = File(...)):
    _require_compta(request)
    contents = await file.read()
    wb = _load_wb_from_upload(contents)
    sheet_name = _sheet_by_name(wb, ["TABLE DES COMPTES", "Table des comptes", "table des comptes"])
    if not sheet_name:
        raise HTTPException(status_code=400, detail="Onglet 'TABLE DES COMPTES' introuvable")
    ws = wb[sheet_name]

    header_row, idx = _find_header_row(ws, ["Libellé condensé", "Numéro de compte"])
    i_lib = idx["Libellé condensé"]
    i_num = idx["Numéro de compte"]

    now = datetime.now().isoformat()
    inserted = skipped = 0
    with get_db() as conn:
        for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
            if not row or all(v in (None, "") for v in row):
                continue
            lib = str(row[i_lib] or "").strip()
            num = str(row[i_num] or "").strip()
            if not lib or not num:
                skipped += 1
                continue
            key = _libelle_key(lib)
            cur = conn.execute(
                """INSERT INTO compta_comptes (libelle_condense,libelle_key,numero_compte,created_at,updated_at)
                   VALUES (?,?,?,?,?)
                   ON CONFLICT(libelle_key) DO UPDATE SET
                     libelle_condense=excluded.libelle_condense,
                     numero_compte=excluded.numero_compte,
                     updated_at=excluded.updated_at
                """,
                (lib, key, num, now, now),
            )
            inserted += 1 if cur.rowcount == 1 else 0
        conn.commit()
    return {"success": True, "inserted": inserted, "updated": None, "skipped": skipped}



# ── Comparaison factures : analyse des ventes RVGI / grand-livre CW ──────
# Chaque comparaison est enregistrée (table compta_comparaisons) et se rouvre
# par son id. Une comparaison corrigée se REVÉRIFIE en ne redéposant que le
# fichier refait : l'autre côté est relu dans `donnees` (factures lues, jamais
# le PDF). Chaque revérification est une nouvelle version du même dossier
# (dossier_id = id de la v1). Un écart normal se justifie pour tout le
# dossier, tant que ses montants ne changent pas (compta_comparaisons_justifs).
_CMP_TAILLE_MAX = 20 * 1024 * 1024
_CMP_HISTORIQUE = 50
_CMP_TYPES = {"rvgi": "l'analyse des ventes RVGI", "cw": "le grand-livre CW"}


def _cmp_maintenant() -> str:
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%dT%H:%M:%S")


async def _cmp_lire_upload(f: UploadFile) -> bytes:
    data = await f.read()
    if len(data) > _CMP_TAILLE_MAX:
        raise HTTPException(status_code=400, detail="Fichier trop volumineux — 20 Mo maximum.")
    return data


def _cmp_justifs(conn, dossier_id: int) -> Dict[str, dict]:
    rows = conn.execute(
        "SELECT j.cle, j.signature, j.commentaire, j.cree_le, u.nom FROM compta_comparaisons_justifs j "
        "LEFT JOIN users u ON u.id = j.cree_par WHERE j.dossier_id = ?",
        (dossier_id,),
    ).fetchall()
    return {r["cle"]: {"signature": r["signature"], "commentaire": r["commentaire"],
                       "par": r["nom"], "le": r["cree_le"]} for r in rows}


def _cmp_ligne(conn, cmp_id: int):
    row = conn.execute(
        "SELECT c.*, u.nom AS cree_par_nom FROM compta_comparaisons c "
        "LEFT JOIN users u ON u.id = c.cree_par WHERE c.id = ?",
        (cmp_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Comparaison introuvable.")
    return row


def _cmp_resultat(row) -> dict:
    """Résultat enregistré. Les comparaisons faites avant les versions
    (09/11/2026) n'ont pas de clé par ligne : elle se reconstitue, avec la
    même règle que le service (numéro|date, côté RVGI d'abord)."""
    res = json.loads(row["resultat"])
    for l in res.get("lignes", []):
        if "cle" not in l:
            l["cle"] = f"{l.get('numero')}|{l.get('date')}"
    return res


def _cmp_a_traiter(conn, v, justifs: Dict[str, dict]) -> int:
    """Écarts à traiter d'une version, justifications déduites. Une
    comparaison d'avant les versions n'a pas la colonne `ecarts` : on la
    relit dans son résultat."""
    from app.services.compta_comparaison_factures import compter_a_traiter, ecarts_compacts

    if v["ecarts"]:
        ecarts = json.loads(v["ecarts"])
    else:
        r = conn.execute("SELECT resultat FROM compta_comparaisons WHERE id = ?", (v["id"],)).fetchone()
        ecarts = ecarts_compacts(_cmp_resultat(r))
    return compter_a_traiter(ecarts, justifs)


def _cmp_enregistrer(conn, user: dict, res: dict, fichiers: list,
                     dossier_id: Optional[int] = None, version: int = 1) -> int:
    from app.services.compta_comparaison_factures import ecarts_compacts

    donnees = res.pop("donnees", None)
    per = res.get("periode_rvgi") or res.get("periode_cw") or (None, None)
    ecarts = ecarts_compacts(res)
    cur = conn.execute(
        "INSERT INTO compta_comparaisons (cree_le, cree_par, fichiers, periode_du, periode_au, "
        "nb_ecarts, resultat, dossier_id, version, donnees, ecarts) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (_cmp_maintenant(), user.get("id"), json.dumps(fichiers, ensure_ascii=False),
         per[0], per[1], len(ecarts), json.dumps(res, ensure_ascii=False), dossier_id, version,
         json.dumps(donnees, ensure_ascii=False) if donnees else None,
         json.dumps(ecarts, ensure_ascii=False)),
    )
    cid = cur.lastrowid
    if dossier_id is None:
        conn.execute("UPDATE compta_comparaisons SET dossier_id = ? WHERE id = ?", (cid, cid))
    conn.commit()
    return cid


def _cmp_detail(conn, cmp_id: int) -> dict:
    """Une version, justifications appliquées, avec la liste des versions du dossier."""
    from app.services.compta_comparaison_factures import appliquer_justifications

    row = _cmp_ligne(conn, cmp_id)
    dossier = row["dossier_id"] or row["id"]
    justifs = _cmp_justifs(conn, dossier)
    res = _cmp_resultat(row)
    appliquer_justifications(res, justifs)
    versions = conn.execute(
        "SELECT id, version, cree_le, ecarts, nb_ecarts FROM compta_comparaisons "
        "WHERE dossier_id = ? ORDER BY version",
        (dossier,),
    ).fetchall()
    res.update({
        "id": row["id"],
        "dossier_id": dossier,
        "version": row["version"] or 1,
        "cree_le": row["cree_le"],
        "cree_par": row["cree_par_nom"],
        "fichiers": json.loads(row["fichiers"] or "[]"),
        "reverifiable": bool(row["donnees"]),
        "versions": [{
            "id": v["id"], "version": v["version"] or 1, "cree_le": v["cree_le"],
            "nb_a_traiter": _cmp_a_traiter(conn, v, justifs),
        } for v in versions],
    })
    return res


@router.post("/api/compta/comparaison-factures")
async def comparaison_factures(
    request: Request,
    doc_a: UploadFile = File(...),
    doc_b: UploadFile = File(...),
):
    """Compare deux PDF (ordre indifférent : chacun est reconnu) et enregistre
    le résultat comme version 1 d'un nouveau dossier."""
    user = _require_compta(request)
    from app.services.compta_comparaison_factures import DocumentNonReconnu, comparer_pdf

    a = await _cmp_lire_upload(doc_a)
    b = await _cmp_lire_upload(doc_b)
    try:
        res = comparer_pdf(a, b)
    except DocumentNonReconnu as e:
        raise HTTPException(status_code=400, detail=str(e))
    fichiers = [
        {"nom": (doc_a.filename or "document.pdf")[:200], "type": res["types"][0]},
        {"nom": (doc_b.filename or "document.pdf")[:200], "type": res["types"][1]},
    ]
    with get_db() as conn:
        cid = _cmp_enregistrer(conn, user, res, fichiers)
        return _cmp_detail(conn, cid)


@router.post("/api/compta/comparaisons/{cmp_id}/reverifier")
async def comparaison_reverifier(
    request: Request,
    cmp_id: int,
    doc_a: UploadFile = File(...),
    doc_b: Optional[UploadFile] = File(None),
):
    """Revérifie une comparaison avec le ou les fichiers corrigés : chaque PDF
    déposé remplace le côté qu'il représente, l'autre est relu de la version
    `cmp_id`. Crée la version suivante du dossier, avec le bilan des
    corrections par rapport à `cmp_id`."""
    user = _require_compta(request)
    from app.services.compta_comparaison_factures import (
        DocumentNonReconnu, bilan, comparer, lire_document,
    )

    with get_db() as conn:
        row = _cmp_ligne(conn, cmp_id)
    if not row["donnees"]:
        raise HTTPException(
            status_code=400,
            detail="Comparaison enregistrée avant la revérification — lance une nouvelle comparaison avec les deux PDF.",
        )
    donnees = json.loads(row["donnees"])
    fichiers = {f["type"]: f for f in json.loads(row["fichiers"] or "[]") if f.get("type")}
    vus = set()
    for up in [f for f in (doc_a, doc_b) if f is not None]:
        data = await _cmp_lire_upload(up)
        try:
            t, d = lire_document(data)
        except DocumentNonReconnu as e:
            raise HTTPException(status_code=400, detail=str(e))
        if t in vus:
            raise HTTPException(status_code=400, detail=f"Les deux documents sont {_CMP_TYPES[t]} — un seul de chaque.")
        vus.add(t)
        donnees[t] = d
        fichiers[t] = {"nom": (up.filename or "document.pdf")[:200], "type": t, "corrige": True}

    res = comparer(donnees["rvgi"], donnees["cw"])
    res["types"] = ["rvgi", "cw"]
    res["donnees"] = donnees
    precedent = _cmp_resultat(row)
    res["bilan"] = bilan(precedent, res)
    res["bilan"].update(precedente_id=row["id"], precedente_version=row["version"] or 1,
                        remplaces=sorted(vus))
    dossier = row["dossier_id"] or row["id"]
    with get_db() as conn:
        version = conn.execute(
            "SELECT COALESCE(MAX(version), 1) + 1 FROM compta_comparaisons WHERE dossier_id = ?",
            (dossier,),
        ).fetchone()[0]
        cid = _cmp_enregistrer(conn, user, res,
                               [fichiers[t] for t in ("rvgi", "cw") if t in fichiers],
                               dossier_id=dossier, version=version)
        return _cmp_detail(conn, cid)


@router.get("/api/compta/comparaisons")
def comparaisons_liste(request: Request):
    """Une ligne par dossier (sa dernière version), avec la progression du
    nombre d'écarts à traiter de version en version."""
    _require_compta(request)
    with get_db() as conn:
        dossiers = [r[0] for r in conn.execute(
            "SELECT dossier_id FROM compta_comparaisons GROUP BY dossier_id "
            "ORDER BY MAX(id) DESC LIMIT ?", (_CMP_HISTORIQUE,),
        ).fetchall()]
        sortie = []
        for d in dossiers:
            versions = conn.execute(
                "SELECT c.id, c.version, c.cree_le, c.fichiers, c.periode_du, c.periode_au, "
                "c.ecarts, c.nb_ecarts, u.nom AS cree_par_nom FROM compta_comparaisons c "
                "LEFT JOIN users u ON u.id = c.cree_par WHERE c.dossier_id = ? ORDER BY c.version",
                (d,),
            ).fetchall()
            justifs = _cmp_justifs(conn, d)
            progression = [_cmp_a_traiter(conn, v, justifs) for v in versions]
            der = versions[-1]
            sortie.append({
                "id": der["id"],
                "dossier_id": d,
                "version": der["version"] or 1,
                "cree_le": der["cree_le"],
                "cree_par": der["cree_par_nom"],
                "fichiers": json.loads(der["fichiers"] or "[]"),
                "periode": [der["periode_du"], der["periode_au"]] if der["periode_du"] else None,
                "nb_ecarts": progression[-1],
                "progression": progression,
            })
    return sortie


@router.get("/api/compta/comparaisons/{cmp_id}")
def comparaison_detail(request: Request, cmp_id: int):
    _require_compta(request)
    with get_db() as conn:
        return _cmp_detail(conn, cmp_id)


@router.delete("/api/compta/comparaisons/{cmp_id}")
def comparaison_supprimer(request: Request, cmp_id: int):
    """Supprime tout le dossier : ses versions et ses justifications."""
    _require_compta(request)
    with get_db() as conn:
        row = _cmp_ligne(conn, cmp_id)
        dossier = row["dossier_id"] or row["id"]
        conn.execute("DELETE FROM compta_comparaisons WHERE dossier_id = ? OR id = ?", (dossier, dossier))
        conn.execute("DELETE FROM compta_comparaisons_justifs WHERE dossier_id = ?", (dossier,))
        conn.commit()
    return {"success": True}


@router.put("/api/compta/comparaisons/{cmp_id}/justifications")
async def comparaison_justifier(request: Request, cmp_id: int):
    """Justifie un écart de la version `cmp_id` pour tout le dossier."""
    user = _require_compta(request)
    from app.services.compta_comparaison_factures import est_ecart, signature

    body = await request.json()
    cle = str(body.get("cle") or "")
    commentaire = str(body.get("commentaire") or "").strip()
    if not commentaire:
        raise HTTPException(status_code=400, detail="Commentaire obligatoire — dire pourquoi l'écart est normal.")
    if len(commentaire) > 300:
        raise HTTPException(status_code=400, detail="Commentaire trop long — 300 caractères au plus.")
    with get_db() as conn:
        row = _cmp_ligne(conn, cmp_id)
        ligne = next((l for l in _cmp_resultat(row)["lignes"]
                      if l.get("cle") == cle and est_ecart(l)), None)
        if not ligne:
            raise HTTPException(status_code=404, detail="Écart introuvable dans cette comparaison.")
        dossier = row["dossier_id"] or row["id"]
        conn.execute(
            "INSERT INTO compta_comparaisons_justifs (dossier_id, cle, signature, commentaire, cree_par, cree_le) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(dossier_id, cle) DO UPDATE SET signature = excluded.signature, "
            "commentaire = excluded.commentaire, cree_par = excluded.cree_par, cree_le = excluded.cree_le",
            (dossier, cle, signature(ligne), commentaire, user.get("id"), _cmp_maintenant()),
        )
        conn.commit()
        return _cmp_detail(conn, cmp_id)


@router.delete("/api/compta/comparaisons/{cmp_id}/justifications")
def comparaison_dejustifier(request: Request, cmp_id: int, cle: str):
    _require_compta(request)
    with get_db() as conn:
        row = _cmp_ligne(conn, cmp_id)
        conn.execute(
            "DELETE FROM compta_comparaisons_justifs WHERE dossier_id = ? AND cle = ?",
            (row["dossier_id"] or row["id"], cle),
        )
        conn.commit()
        return _cmp_detail(conn, cmp_id)
