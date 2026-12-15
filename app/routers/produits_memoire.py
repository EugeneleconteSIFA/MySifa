"""MySifa — Memoire produit.

Routes /api/produits/* : la fiche d'une reference produit (series passees,
scans d'OF termines, savoirs d'atelier) et les points d'entree qui l'ouvrent
depuis Saisieprod et depuis MyProd.

Trois principes tenus par ce module :

1. **Rien ne bloque une saisie de production.** Les appels declenches par la
   fabrication sont best-effort cote appelant ; ici on se contente de ne
   jamais lever pour une raison qui ne concerne pas la lecture demandee.
2. **Un savoir ne se supprime pas, il se perime.** `obsolete=1` garde la trace
   d'un reglage qui ne vaut plus — l'effacer laisserait quelqu'un le
   redecouvrir.
3. **Un scan ne se supprime pas non plus.** `statut='ecarte'` pour un document
   illisible ou hors sujet. Seule exception (29/11/2026) : un fichier depose
   par erreur, supprime par `DELETE /api/produits/documents/{id}`, trace au
   journal.
"""

from __future__ import annotations

import hashlib
import os
import re
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, Header, Request, UploadFile
from fastapi.responses import FileResponse, Response

from config import UPLOAD_DIR
from database import get_db
from app.services.audit_service import log_action
from app.services.auth_service import (
    get_current_user, is_admin, is_superadmin, require_superadmin,
)
from app.services import produit_memoire as pm

router = APIRouter()

SCAN_UPLOAD_DIR = os.path.join(UPLOAD_DIR, "of_scans")
SAVOIR_UPLOAD_DIR = os.path.join(UPLOAD_DIR, "savoirs")

# Une photo d'atelier redimensionnee cote navigateur pese moins de 1 Mo ; la
# limite est celle d'un depot depuis un poste (capture d'ecran, PDF de fiche).
PIECE_TAILLE_MAX = 25 * 1024 * 1024
PIECES_PAR_NOTE_MAX = 8

# Ce qui s'ouvre sans rien installer sur un poste d'atelier. Le reste se
# refuse : une note d'atelier n'est pas une GED, et un .exe depose par erreur
# dans data/uploads/ est un probleme qu'on n'a pas envie d'avoir.
_PIECE_EXT_IMAGE = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".bmp"}
_PIECE_EXT_DOC = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".csv", ".txt", ".eml", ".msg"}
# Emails (15/12/2026, note depuis un document) : toujours servis en
# telechargement — un email porte du HTML, jamais affiche dans la page.
_PIECE_EXT_TELECHARGEMENT = {".eml", ".msg"}
_PIECE_MIME = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp", ".heic": "image/heic",
    ".heif": "image/heif", ".bmp": "image/bmp", ".pdf": "application/pdf",
    ".txt": "text/plain", ".csv": "text/csv",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".eml": "message/rfc822", ".msg": "application/vnd.ms-outlook",
}

# Numero d'OF SIFA : meme pre-filtre que le pont Access et que l'import PDF.
_OF_RACINE_RE = re.compile(r"\b(99\d{5})\b")
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def _user_login(user: dict) -> str:
    return str(user.get("email") or user.get("nom") or user.get("id") or "?")


def _auteur(user: dict) -> str:
    return str(user.get("nom") or user.get("email") or "?")


def _ref_ou_404(ref: str) -> str:
    r = (ref or "").strip()
    if not r:
        raise HTTPException(status_code=400, detail="Reference produit requise.")
    return r


# ─── Fiche produit ────────────────────────────────────────────────────────────

@router.get("/api/produits")
def liste_produits(request: Request, q: str = "", machine: str = "",
                   min_series: int = 1, limit: int = 200):
    """Liste des references ayant au moins une serie materialisee."""
    user = get_current_user(request)
    params: list = []
    where = ["1=1"]
    if q.strip():
        where.append("(ps.ref_produit_norm LIKE ? OR LOWER(COALESCE(ps.designation,'')) LIKE LOWER(?)"
                     " OR LOWER(COALESCE(ps.client,'')) LIKE LOWER(?))")
        like = f"%{q.strip()}%"
        params += [like, like, like]
    if machine.strip():
        where.append("LOWER(TRIM(COALESCE(ps.machine,''))) = LOWER(TRIM(?))")
        params.append(machine.strip())

    sql = f"""
        SELECT ps.ref_produit_norm,
               COUNT(*)                                   AS nb_series,
               MAX(COALESCE(ps.date_fin, ps.date_debut))  AS derniere_production,
               GROUP_CONCAT(DISTINCT ps.machine)          AS machines,
               GROUP_CONCAT(DISTINCT ps.client)           AS clients
        FROM produit_series ps
        WHERE {' AND '.join(where)}
        GROUP BY ps.ref_produit_norm
        HAVING COUNT(*) >= ?
        ORDER BY derniere_production DESC
        LIMIT ?
    """
    params += [max(1, int(min_series)), max(1, min(int(limit), 1000))]

    with get_db() as conn:
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
        for r in rows:
            r["machines"] = [m for m in (r.get("machines") or "").split(",") if m]
            r["clients"] = [c for c in (r.get("clients") or "").split(",") if c]
            ident = pm.identite_produit(conn, r["ref_produit_norm"])
            r["designation"] = ident.get("designation")
            r["nb_savoirs"] = conn.execute(
                "SELECT COUNT(*) AS n FROM produit_savoirs "
                "WHERE ref_produit_norm=? AND obsolete=0", (r["ref_produit_norm"],)
            ).fetchone()["n"]
            r["nb_documents"] = conn.execute(
                "SELECT COUNT(*) AS n FROM produit_documents "
                "WHERE ref_produit_norm=? AND statut!='ecarte'", (r["ref_produit_norm"],)
            ).fetchone()["n"]
    with get_db() as conn:
        couverture = pm.taux_rattachement(conn)
    return {"produits": rows, "total": len(rows), "peut_ecrire": True,
            "est_admin": is_admin(user), "est_superadmin": is_superadmin(user),
            "couverture": couverture}


@router.get("/api/produits/rattachement")
def couverture_rattachement(request: Request):
    """Taux de rattachement dossier -> produit. L'indicateur de verite du module."""
    get_current_user(request)
    with get_db() as conn:
        return pm.taux_rattachement(conn)


@router.post("/api/produits/rattrapage")
def lancer_rattrapage(request: Request, limit: int = 0, refaire: bool = False,
                      offset: int = 0):
    """Materialise les series manquantes. Reserve au superadmin (long).

    Appelable par lots (`limit` + `offset`) : sur plusieurs annees d'historique
    une passe unique depasserait le timeout de la passerelle, et chaque lot
    etant commite, une interruption ne perd rien de ce qui est deja fait.
    """
    require_superadmin(request)
    with get_db() as conn:
        return pm.rattraper_series(conn, limit=limit or None, refaire=refaire,
                                   offset=offset)


@router.get("/api/produits/documents")
def liste_documents_scannes(request: Request, q: str = "", limit: int = 300):
    """Tous les OF scannes, rattaches ou non — la vue « ce qu'on a deja ».

    La file de rattachement ne montre que les echecs. Elle ne dit rien de ce
    qui est arrive, et c'est pourtant la question la plus frequente : « ce
    dossier a-t-il ete scanne ? ».
    """
    get_current_user(request)
    params: list = []
    where = ["d.statut != 'ecarte'"]
    if q.strip():
        like = f"%{q.strip()}%"
        where.append(
            "(d.of_numero LIKE ? OR d.ref_produit_norm LIKE ? OR d.no_dossier LIKE ?"
            " OR LOWER(COALESCE(d.fichier_origine,'')) LIKE LOWER(?)"
            " OR LOWER(COALESCE(s.client,'')) LIKE LOWER(?))"
        )
        params += [like, like, like, like, like]
    params.append(max(1, min(int(limit), 2000)))

    from app.services.of_scan_lecture import sql_produit_ok as _produit_ok
    with get_db() as conn:
        # Scan sans numéro arrivé avant son OF : relié dès qu'on regarde (12/12/2026).
        try:
            from app.services.of_scan_lecture import rattraper_par_nom
            rattraper_par_nom(conn)
        except Exception:
            pass
        rows = conn.execute(
            f"""SELECT d.id, d.of_numero, d.no_dossier, d.ref_produit_norm, d.statut,
                       d.nb_pages, d.fichier_origine, d.chemin_origine,
                       d.date_document, d.importe_le, d.importe_par,
                       o.machine AS of_machine, o.laize AS of_laize, o.format AS of_format,
                       o.qte_etiquettes AS of_qte_etiquettes,
                       -- L'OF du scan (11/12/2026), pour le lien « Voir l'OF » :
                       -- relié, sinon le même numéro (comme _SQL_SCAN_DE_OF de
                       -- of_import.py), sinon le SEUL OF dont le numéro contient
                       -- celui du scan (« 9931999 » → « Solde 9931999 + Stock »).
                       -- Plusieurs candidats : pas de lien plutôt qu'un au hasard.
                       -- Toujours un OF du même produit (12/12/2026).
                       COALESCE(d.of_import_id,
                                (SELECT o2.id FROM of_imports o2
                                  WHERE TRIM(COALESCE(d.of_numero, '')) <> ''
                                    AND LOWER(TRIM(o2.of_numero)) = LOWER(TRIM(d.of_numero))
                                    AND {_produit_ok('o2')}
                                  ORDER BY o2.id DESC LIMIT 1),
                                (SELECT CASE WHEN COUNT(*) = 1 THEN MAX(o3.id) END
                                   FROM of_imports o3
                                  WHERE length(TRIM(COALESCE(d.of_numero, ''))) >= 6
                                    AND o3.of_numero LIKE '%' || TRIM(d.of_numero) || '%'
                                    AND {_produit_ok('o3')})) AS of_id,
                       s.machine AS serie_machine, s.client AS serie_client,
                       s.etiquettes AS serie_etiquettes, s.metrage_m AS serie_metrage_m
                  FROM produit_documents d
                  LEFT JOIN of_imports    o ON o.id = d.of_import_id
                  LEFT JOIN produit_series s ON s.no_dossier = d.no_dossier
                 WHERE {' AND '.join(where)}
                 ORDER BY {_SQL_DATE_TRI} DESC, d.id DESC
                 LIMIT ?""",
            params,
        ).fetchall()
        total = conn.execute(
            "SELECT COUNT(*) AS n FROM produit_documents WHERE statut != 'ecarte'"
        ).fetchone()["n"]
        a_rattacher = conn.execute(
            "SELECT COUNT(*) AS n FROM produit_documents WHERE statut = 'a_rattacher'"
        ).fetchone()["n"]
        try:
            attendus = len(_of_attendus(conn, ""))
        except Exception:
            attendus = None

        docs = []
        for r in rows:
            d = dict(r)
            try:
                _completer_depuis_of(conn, d)
            except Exception:
                pass
            d["machine"] = d.get("serie_machine") or d.get("dossier_machine") or d.get("of_machine")
            d["client"] = d.get("serie_client")
            d["etiquettes"] = d.get("serie_etiquettes") or d.get("of_qte_etiquettes")
            docs.append(d)
    return {"documents": docs, "total": int(total or 0),
            "a_rattacher": int(a_rattacher or 0), "attendus": attendus, "affiches": len(docs)}


def _completer_depuis_of(conn, d: dict) -> None:
    """Colonnes OF, Dossier et Production d'un scan (12/12/2026) : elles ne
    lisaient que ce que l'import avait écrit (lien enregistré, dossier trouvé
    ce jour-là). Elles suivent désormais l'OF trouvé (`of_id` : relié, même
    numéro, numéro contenu, nom du fichier) et le dossier du planning relié à
    cet OF. Affichage seulement : rien n'est écrit. `of_deduit` /
    `dossier_deduit` disent ce qui ne vient pas du scan lui-même."""
    oid = d.get("of_id")
    if not oid:
        return
    # Le numéro manquant se prend aussi quand la jointure a déjà donné
    # machine et quantité (scan relié sans numéro dans son nom) : sinon la
    # colonne OF affichait « Voir l'OF » au lieu du numéro (12/12/2026).
    if (d.get("of_machine") is None or d.get("of_qte_etiquettes") is None
            or not str(d.get("of_numero") or "").strip()):
        o = conn.execute(
            "SELECT of_numero, machine, laize, format, qte_etiquettes FROM of_imports WHERE id = ?",
            (oid,),
        ).fetchone()
        if o:
            d["of_machine"] = d.get("of_machine") or o["machine"]
            d["of_laize"] = d.get("of_laize") or o["laize"]
            d["of_format"] = d.get("of_format") or o["format"]
            d["of_qte_etiquettes"] = d.get("of_qte_etiquettes") or o["qte_etiquettes"]
            if not str(d.get("of_numero") or "").strip() and o["of_numero"]:
                d["of_numero"] = o["of_numero"]
                d["of_deduit"] = True
    pe = conn.execute(
        "SELECT pe.reference, m.nom AS machine FROM planning_entries pe "
        "LEFT JOIN machines m ON m.id = pe.machine_id "
        "WHERE (pe.of_import_id = ? OR pe.id IN "
        "(SELECT planning_entry_id FROM planning_of_links WHERE of_import_id = ?)) "
        "ORDER BY (pe.statut = 'termine') DESC, pe.id DESC LIMIT 1",
        (oid, oid),
    ).fetchone()
    if not pe:
        return
    d["dossier_machine"] = pe["machine"]
    if not str(d.get("no_dossier") or "").strip() and pe["reference"]:
        d["no_dossier"] = pe["reference"]
        d["dossier_deduit"] = True
        if not d.get("serie_etiquettes"):
            s = conn.execute(
                "SELECT machine, client, etiquettes, metrage_m FROM produit_series "
                "WHERE no_dossier = ? LIMIT 1", (pe["reference"],),
            ).fetchone()
            if s:
                d["serie_machine"], d["serie_client"] = s["machine"], s["client"]
                d["serie_etiquettes"], d["serie_metrage_m"] = s["etiquettes"], s["metrage_m"]


# Tri des scans (28/11/2026) : `date_document` mêle « 30/06/2026 » (59 scans)
# et l'ISO (414). Trié comme du texte, « 30/06 » passait devant « 27/05 » mais
# aussi devant « 26/06 » : l'ordre suivait le jour du mois, pas la date.
_SQL_DATE_TRI = (
    "CASE WHEN substr(COALESCE(d.date_document,''),3,1) = '/' "
    "THEN substr(d.date_document,7,4)||'-'||substr(d.date_document,4,2)||'-'||substr(d.date_document,1,2) "
    "ELSE COALESCE(d.date_document, d.importe_le) END"
)


# Dossiers d'un OF (`?` deux fois : l'id de l'OF) : premier OF ou OF en second.
_SQL_PE_DE_OF = ("(of_import_id = ? OR id IN "
                 "(SELECT planning_entry_id FROM planning_of_links WHERE of_import_id = ?))")


def _of_attendus(conn, q: str = "", limite: int = 500) -> list:
    """OF terminés au planning (tous leurs dossiers) dont aucun scan n'est
    arrivé, le plus récemment terminé d'abord. Même définition que l'icône
    « scan attendu » de la liste des OF (`termine` de /api/of/list)."""
    from app.routers.of_import import _SQL_SCAN_DE_OF
    params: list = []
    filtre = ""
    if (q or "").strip():
        like = "%" + q.strip() + "%"
        filtre = ("AND (o.of_numero LIKE ? OR o.reference LIKE ? OR t.dossier LIKE ? "
                  "OR LOWER(COALESCE(t.client,'')) LIKE LOWER(?))")
        params += [like, like, like, like]
    rows = conn.execute(
        f"""WITH x AS (
              -- Dossiers d'un OF : premier OF (of_import_id) ou OF en second
              -- (planning_of_links), comme la liste des OF (29/11/2026).
              SELECT of_import_id AS of_id, id AS pe_id FROM planning_entries WHERE of_import_id IS NOT NULL
              UNION
              SELECT of_import_id, planning_entry_id FROM planning_of_links),
            y AS (SELECT x.of_id, pe.* FROM x JOIN planning_entries pe ON pe.id = x.pe_id),
            t AS (
              SELECT y.of_id, MAX(y.planned_end) AS fin,
                     (SELECT y2.reference FROM y y2 WHERE y2.of_id = y.of_id ORDER BY y2.planned_end DESC, y2.id DESC LIMIT 1) AS dossier,
                     (SELECT y2.client FROM y y2 WHERE y2.of_id = y.of_id ORDER BY y2.planned_end DESC, y2.id DESC LIMIT 1) AS client,
                     (SELECT m.nom FROM y y2 JOIN machines m ON m.id = y2.machine_id
                       WHERE y2.of_id = y.of_id ORDER BY y2.planned_end DESC, y2.id DESC LIMIT 1) AS machine
                FROM y
               GROUP BY y.of_id
              HAVING MIN(CASE WHEN y.statut = 'termine' THEN 1 ELSE 0 END) = 1)
            SELECT o.id, o.of_numero, o.reference, o.qte_etiquettes, t.fin, t.dossier, t.client, t.machine
              FROM t JOIN of_imports o ON o.id = t.of_id
             WHERE NOT EXISTS (SELECT 1 FROM produit_documents d WHERE d.statut != 'ecarte' AND ({_SQL_SCAN_DE_OF}))
               {filtre}
             ORDER BY t.fin DESC, o.id DESC
             LIMIT ?""", params + [int(limite)]).fetchall()
    return [dict(r) for r in rows]


@router.get("/api/produits/documents/attendus")
def liste_scans_attendus(request: Request, q: str = ""):
    """Les OF terminés qui attendent encore leur scan (onglet « Attendus »)."""
    get_current_user(request)
    with get_db() as conn:
        rows = _of_attendus(conn, q)
    for r in rows:
        r["ref_produit_norm"] = pm._norm(str(r.get("reference") or "").split(" - ")[0])
    return {"of": rows, "total": len(rows)}


@router.get("/api/produits/fiches-non-reliees")
def fiches_non_reliees(request: Request, q: str = "", limit: int = 500):
    """Fiches techniques qu'aucun OF et aucune production ne rejoint.

    Deux causes, qui n'appellent pas la meme action et sont donc distinguees :
    une reference illisible dans le libelle de la fiche (le rapprochement ne
    peut pas fonctionner), ou une fiche parfaitement lisible mais jamais
    produite (rien a corriger — c'est peut-etre juste un produit dormant).
    """
    get_current_user(request)
    with get_db() as conn:
        ft_cols = {r["name"] for r in conn.execute(
            "PRAGMA table_info(fiches_techniques)").fetchall()}
        if "ref_produit_norm" not in ft_cols:
            return {"fiches": [], "total": 0}
        champs = [c for c in ("id", "reference", "ref_produit_norm", "designation",
                              "client", "format", "laize", "support", "matiere",
                              "machine", "nb_couleurs", "source", "date_import")
                  if c in ft_cols]
        params: list = []
        where = ["""(ft.ref_produit_norm IS NULL OR TRIM(ft.ref_produit_norm) = ''
                     OR (NOT EXISTS (SELECT 1 FROM of_imports o
                                      WHERE TRIM(COALESCE(o.reference,'')) = ft.ref_produit_norm)
                         AND NOT EXISTS (SELECT 1 FROM produit_series s
                                          WHERE s.ref_produit_norm = ft.ref_produit_norm)))"""]
        if q.strip():
            like = f"%{q.strip()}%"
            where.append("(LOWER(COALESCE(ft.reference,'')) LIKE LOWER(?)"
                         " OR LOWER(COALESCE(ft.designation,'')) LIKE LOWER(?))")
            params += [like, like]
        params.append(max(1, min(int(limit), 2000)))
        rows = conn.execute(
            "SELECT " + ", ".join("ft." + c for c in champs) +
            " FROM fiches_techniques ft WHERE " + " AND ".join(where) +
            " ORDER BY ft.reference LIMIT ?",
            params,
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["motif"] = ("ref_illisible" if not (d.get("ref_produit_norm") or "").strip()
                      else "jamais_produite")
        out.append(d)
    return {"fiches": out, "total": len(out)}


@router.get("/api/produits/documents/a-rattacher")
def documents_a_rattacher(request: Request, limit: int = 200):
    """File des scans dont le numero d'OF n'a pas pu etre lu automatiquement."""
    get_current_user(request)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM produit_documents WHERE statut='a_rattacher' "
            "ORDER BY datetime(importe_le) DESC, id DESC LIMIT ?",
            (max(1, min(int(limit), 500)),),
        ).fetchall()
        total = conn.execute(
            "SELECT COUNT(*) AS n FROM produit_documents WHERE statut='a_rattacher'"
        ).fetchone()["n"]
    return {"documents": [dict(r) for r in rows], "total": int(total or 0)}


@router.get("/api/produits/dossiers/recherche")
def rechercher_dossiers(request: Request, q: str = "", limit: int = 12):
    """Candidats de rattachement pour un scan, cherches au fil de la frappe.

    Le champ de rattachement demandait jusqu'ici un numero de dossier connu
    par coeur : sur un scan dont l'OF n'a pas ete lu, personne ne l'a. On
    cherche donc sur tout ce que le document peut porter — numero de dossier,
    numero d'OF, reference produit, client — et on renvoie pour chaque
    candidat la reference produit que le rattachement produira REELLEMENT
    (via `contexte_dossier`, la meme fonction que le POST). Afficher autre
    chose que ce qui sera ecrit serait une promesse que l'ecran ne tient pas.
    """
    get_current_user(request)
    terme = (q or "").strip()
    if len(terme) < 2:
        return {"dossiers": [], "total": 0}

    n = max(1, min(int(limit), 50))
    like = f"%{terme}%"
    prefixe = f"{terme}%"

    with get_db() as conn:
        pe_cols = pm._cols(conn, "planning_entries")
        if not pe_cols:
            return {"dossiers": [], "total": 0}

        champs = ["pe.id AS pe_id", "pe.reference", "pe.client", "pe.description"]
        for c in ("numero_of", "ref_produit", "ref_produit_norm", "planned_start",
                  "date_livraison", "statut"):
            if c in pe_cols:
                champs.append("pe." + c)

        cherchables = ["pe.reference", "pe.client", "pe.description"]
        for c in ("numero_of", "ref_produit", "ref_produit_norm"):
            if c in pe_cols:
                cherchables.append("pe." + c)
        ou = " OR ".join(
            f"LOWER(COALESCE({c},'')) LIKE LOWER(?)" for c in cherchables
        )
        params = [like] * len(cherchables)

        # Un dossier tape en entier doit sortir en tete, avant les dossiers
        # dont le libelle contient la meme suite de chiffres par hasard.
        rang = ("CASE WHEN LOWER(pe.reference) LIKE LOWER(?) THEN 0 "
                "WHEN LOWER(COALESCE(pe.numero_of,'')) LIKE LOWER(?) THEN 1 "
                "ELSE 2 END" if "numero_of" in pe_cols
                else "CASE WHEN LOWER(pe.reference) LIKE LOWER(?) THEN 0 ELSE 2 END")
        params += [prefixe, prefixe] if "numero_of" in pe_cols else [prefixe]

        sql = (
            "SELECT " + ", ".join(champs) + ", m.nom AS machine_nom, " + rang + " AS rang "
            "FROM planning_entries pe LEFT JOIN machines m ON m.id = pe.machine_id "
            f"WHERE {ou} ORDER BY rang, pe.id DESC LIMIT ?"
        )
        rows = conn.execute(sql, params + [n]).fetchall()

        vus = set()
        out = []
        for r in rows:
            d = dict(r)
            dossier = (d.get("reference") or "").strip()
            if not dossier or dossier in vus:
                continue
            vus.add(dossier)
            ctx = pm.contexte_dossier(conn, dossier)
            out.append({
                "no_dossier": dossier,
                "numero_of": d.get("numero_of"),
                "client": ctx.get("client") or d.get("client"),
                "designation": ctx.get("designation") or d.get("description"),
                "machine": ctx.get("machine") or d.get("machine_nom"),
                "statut": d.get("statut"),
                "date": d.get("planned_start") or d.get("date_livraison"),
                "ref_produit_norm": ctx.get("ref_produit_norm"),
            })

    return {"dossiers": out, "total": len(out)}


@router.get("/api/produits/documents/{doc_id}/pdf")
def document_pdf(doc_id: int, request: Request):
    get_current_user(request)
    with get_db() as conn:
        row = conn.execute(
            "SELECT fichier, fichier_origine FROM produit_documents WHERE id=?", (doc_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Document introuvable.")
    from app.services.fichiers_secours import chemin_lecture
    path = chemin_lecture(SCAN_UPLOAD_DIR, row["fichier"])
    if not path:
        raise HTTPException(status_code=404, detail="Fichier absent du serveur.")
    # Pas de `filename=` : FileResponse poserait alors un Content-Disposition
    # « attachment » et le scan se telechargerait au lieu de s'ouvrir dans
    # l'apercu cote a cote de la file de rattachement.
    #
    # Un scan ne change jamais : le fichier est ecrit une fois a l'import et
    # l'identifiant ne se reattribue pas. On autorise donc le cache du
    # navigateur — c'est ce qui rend la seconde ouverture d'un meme OF
    # instantanee, la ou chaque clic repartait jusqu'ici du serveur. `private`
    # parce que le document est derriere une session.
    return FileResponse(
        path, media_type="application/pdf",
        headers={"Cache-Control": "private, max-age=86400"},
    )


_PAGE_CACHE: dict = {}


@router.get("/api/produits/documents/{doc_id}/page/{n}.png")
def document_page_png(doc_id: int, n: int, request: Request):
    """Une page du scan en image (12/12/2026) : l'onglet « Scan OF » de la
    fenêtre de l'OF l'affiche comme la feuille de l'OF, à pleine largeur et
    dans le défilement de la fenêtre, là où un PDF en cadre gardait son propre
    ascenseur. Un scan ne change jamais : cache navigateur d'un jour."""
    get_current_user(request)
    with get_db() as conn:
        row = conn.execute("SELECT fichier FROM produit_documents WHERE id=?", (doc_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Document introuvable.")
    from app.services.fichiers_secours import chemin_lecture
    path = chemin_lecture(SCAN_UPLOAD_DIR, row["fichier"])
    if not path:
        raise HTTPException(status_code=404, detail="Fichier absent du serveur.")
    entetes = {"Cache-Control": "private, max-age=86400"}
    ext = os.path.splitext(str(path))[1].lower()
    if ext != ".pdf":
        if n != 1:
            raise HTTPException(status_code=404, detail="Page introuvable.")
        return FileResponse(path, media_type=_PIECE_MIME.get(ext, "application/octet-stream"), headers=entetes)
    cle = (doc_id, n)
    if cle not in _PAGE_CACHE:
        import io
        import pypdfium2  # dépendance de pdfplumber, déjà installée
        doc = pypdfium2.PdfDocument(str(path))
        try:
            if n < 1 or n > len(doc):
                raise HTTPException(status_code=404, detail="Page introuvable.")
            image = doc[n - 1].render(scale=2).to_pil()
        finally:
            doc.close()
        out = io.BytesIO()
        image.convert("RGB").save(out, format="JPEG", quality=82, optimize=True)
        if len(_PAGE_CACHE) > 40:
            _PAGE_CACHE.clear()
        _PAGE_CACHE[cle] = out.getvalue()
    return Response(content=_PAGE_CACHE[cle], media_type="image/jpeg", headers=entetes)


@router.post("/api/produits/documents/{doc_id}/rattacher")
async def rattacher_document(doc_id: int, request: Request):
    """Rattachement manuel d'un scan a un dossier (ou mise a l'ecart)."""
    user = get_current_user(request)
    body = await request.json()
    no_dossier = (body.get("no_dossier") or "").strip()
    ecarter = bool(body.get("ecarter"))
    note = (body.get("note") or "").strip() or None

    with get_db() as conn:
        doc = conn.execute("SELECT * FROM produit_documents WHERE id=?", (doc_id,)).fetchone()
        if not doc:
            raise HTTPException(status_code=404, detail="Document introuvable.")

        if ecarter:
            conn.execute(
                "UPDATE produit_documents SET statut='ecarte', note=?, "
                "rattache_par=?, rattache_le=? WHERE id=?",
                (note, _auteur(user), pm.now_iso(), doc_id),
            )
            conn.commit()
            return {"success": True, "statut": "ecarte"}

        if not no_dossier:
            raise HTTPException(status_code=400, detail="Numero de dossier requis.")
        ctx = pm.contexte_dossier(conn, no_dossier)
        if not ctx.get("ref_produit_norm"):
            raise HTTPException(
                status_code=400,
                detail=f"Dossier {no_dossier} rattachable a aucune reference produit.",
            )
        conn.execute(
            "UPDATE produit_documents SET no_dossier=?, ref_produit_norm=?, of_import_id=?, "
            "statut='rattache', note=?, rattache_par=?, rattache_le=? WHERE id=?",
            (no_dossier, ctx["ref_produit_norm"], ctx.get("of_import_id"), note,
             _auteur(user), pm.now_iso(), doc_id),
        )
        conn.commit()
    log_action(user=user, action="UPDATE", module="produits",
               objet=f"Scan OF #{doc_id} rattache a {no_dossier}", detail=None,
               ip=request.client.host if request.client else None)
    return {"success": True, "statut": "rattache", "ref_produit_norm": ctx["ref_produit_norm"]}


@router.delete("/api/produits/documents/{doc_id}")
def supprimer_document(doc_id: int, request: Request):
    """Supprime un scan depose par erreur (29/11/2026, demande de Loic : le
    « retirer » qui le renvoyait dans « A rattacher » ne faisait que deplacer
    le probleme). La ligne et le PDF local sont effaces, le geste est trace au
    journal (OF, dossier, nom du fichier). Le dossier de secours n'est jamais
    touche : sur v1 c'est celui de la prod. Un scan illisible mais legitime
    s'ecarte toujours (`rattacher` avec `ecarter`)."""
    user = get_current_user(request)
    with get_db() as conn:
        doc = conn.execute("SELECT * FROM produit_documents WHERE id=?", (doc_id,)).fetchone()
        if not doc:
            raise HTTPException(status_code=404, detail="Scan introuvable.")
        conn.execute("DELETE FROM produit_documents WHERE id=?", (doc_id,))
        conn.commit()
    nom = os.path.basename(str(doc["fichier"] or ""))
    if nom and nom not in (".", ".."):
        try:
            os.remove(os.path.join(SCAN_UPLOAD_DIR, nom))
        except OSError:
            pass
    quoi = doc["of_numero"] or doc["no_dossier"] or "sans OF"
    log_action(user=user, action="DELETE", module="produits",
               objet=f"Scan OF #{doc_id} supprime ({quoi})",
               detail=f"Fichier : {doc['fichier_origine'] or nom}",
               ip=request.client.host if request.client else None)
    return {"success": True}


@router.post("/api/produits/documents")
async def deposer_document(request: Request, file: UploadFile = File(...),
                           no_dossier: str = Form(""), of_numero: str = Form(""),
                           chemin_origine: str = Form(""), date_fichier: str = Form(""),
                           of_import_id: str = Form("")):
    """Depot manuel d'un scan depuis l'interface (secours de l'agent local).

    `of_import_id` : depot depuis la ligne d'un OF (« scan attendu », liste des
    OF, 26/11/2026). Le scan est rattache a CET OF quel que soit le nom du
    fichier."""
    user = get_current_user(request)
    content = await file.read()
    of_id = int(of_import_id) if str(of_import_id or "").strip().isdigit() else None
    return _enregistrer_scan(content, file.filename or "scan.pdf",
                             importe_par=_auteur(user),
                             no_dossier=no_dossier, of_numero=of_numero,
                             chemin_origine=chemin_origine, date_fichier=date_fichier,
                             of_impose=of_id)


# ─── Depot par l'agent local (dossier reseau surveille) ──────────────────────

@router.post("/api/bridge/of-scan")
async def bridge_of_scan(file: UploadFile = File(...),
                         fichier_origine: str = Form(""),
                         of_numero: str = Form(""),
                         chemin_origine: str = Form(""),
                         date_fichier: str = Form(""),
                         x_api_key: Optional[str] = Header(None, alias="X-Api-Key")):
    """Depot d'un OF termine scanne par l'agent qui surveille le dossier reseau.

    Meme authentification que le pont Access (cle API + scope). L'agent
    n'a aucune connaissance metier : il envoie le PDF, le serveur decide.
    """
    from app.routers.api_bridge import _require_scope
    _require_scope(x_api_key, "scan:write")
    content = await file.read()
    return _enregistrer_scan(content, fichier_origine or file.filename or "scan.pdf",
                             importe_par="agent:scan", of_numero=of_numero,
                             chemin_origine=chemin_origine, date_fichier=date_fichier)


def _of_par_ligne_ou_produit(conn, numero: str, ligne: Optional[int], ref_nom: Optional[str]):
    """L'OF d'une commande à plusieurs lignes, d'après ce que dit le nom du
    scan. Candidats : les OF dont le numéro contient celui du nom. Départage
    par la ligne citée (« L1 »), sinon par le produit (référence de l'OF, ou
    ligne RVGI de son numéro). Un seul candidat restant, ou None : jamais un
    choix au hasard."""
    num = str(numero or "").strip()
    if not num:
        return None
    rows = [dict(r) for r in conn.execute(
        "SELECT id, of_numero, reference FROM of_imports WHERE of_numero LIKE ? ORDER BY id DESC LIMIT 30",
        ("%" + num + "%",))]
    if not rows:
        return None
    if ligne:
        par_ligne = []
        for r in rows:
            m = pm._LIGNE_SCAN_RE.search(str(r["of_numero"] or ""))
            if m and int(m.group(1)) == int(ligne):
                par_ligne.append(r)
        if len(par_ligne) == 1:
            return par_ligne[0]
        if par_ligne:
            rows = par_ligne
    if ref_nom:
        try:
            from app.routers.of_planning import produit_de_l_of
        except Exception:
            produit_de_l_of = None
        par_produit = []
        for r in rows:
            p = produit_de_l_of(conn, r) if produit_de_l_of else None
            if p and str(p).lower() == str(ref_nom).lower():
                par_produit.append(r)
        if len(par_produit) == 1:
            return par_produit[0]
        return None
    return rows[0] if len(rows) == 1 and not ligne else None


def _lire_of_numero(content: bytes) -> tuple[Optional[str], bool]:
    """Numero d'OF lu dans le PDF, et si le PDF portait du texte.

    Reutilise exactement la chaine d'extraction de l'import OF
    (`pdfplumber` + le motif `of_numero`). Un scan sans OCR ne rend aucun
    texte : ce n'est pas une erreur, c'est le cas nominal tant que l'option
    « PDF consultable » du copieur n'est pas activee — le document part alors
    dans la file de rattachement manuel.
    """
    try:
        from app.routers.of_import import _extract_pdf_text, _PATTERNS
        texte = _extract_pdf_text(content) or ""
    except Exception:
        return None, False
    if not texte.strip():
        return None, False
    m = re.search(_PATTERNS["of_numero"], texte, re.IGNORECASE | re.MULTILINE)
    if m:
        return str(m.group(1)).strip(), True
    m = _OF_RACINE_RE.search(texte)
    return (m.group(1) if m else None), True


def _nom_fichier_sur(nom: str, of_numero: Optional[str]) -> str:
    base = _SAFE_NAME_RE.sub("_", os.path.basename(nom or "scan.pdf")) or "scan.pdf"
    if not base.lower().endswith(".pdf"):
        base += ".pdf"
    prefixe = _SAFE_NAME_RE.sub("_", of_numero) if of_numero else "scan"
    stamp = pm.now_iso().replace(":", "").replace("-", "")
    return f"{prefixe}_{stamp}_{base}"[:180]


def _enregistrer_scan(content: bytes, nom_origine: str, importe_par: str,
                      no_dossier: str = "", of_numero: str = "",
                      chemin_origine: str = "", date_fichier: str = "",
                      of_impose: Optional[int] = None) -> dict:
    """Enregistre un scan d'OF termine et le rattache au mieux.

    Ordre de resolution, du plus fiable au moins fiable :

    1. **Le nom du fichier.** Les scans de l'atelier sont nommes a la main et
       ce nom porte le numero d'OF et la reference produit
       (« 9932140 (marche 748) 420-0018 »). C'est du texte, pas une image :
       aucune OCR ne peut faire mieux.
    2. **Le numero d'OF** ainsi lu, qui donne le dossier via `of_imports` puis
       `planning_entries`, donc la serie exacte.
    3. **La reference produit** du nom, quand aucun OF ne correspond : le
       document se rattache au produit sans se rattacher a une production
       precise. C'est deja utile.
    4. **Le texte du PDF**, en dernier recours, si le copieur a fait de l'OCR.

    La deduplication se fait sur le CONTENU (sha-256) : un fichier renomme ou
    deplace d'un dossier d'annee a l'autre reste le meme document.

    `of_impose` court-circuite tout : l'utilisateur a depose le scan depuis la
    ligne de l'OF, il n'y a rien a deviner. Le dossier retenu est le dernier
    dossier TERMINE de l'OF (un OF repris garde un dossier a produire).
    """
    if not content:
        raise HTTPException(status_code=400, detail="Fichier vide.")
    if not (nom_origine or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Fichier PDF requis.")

    empreinte = hashlib.sha256(content).hexdigest()
    with get_db() as conn:
        deja = conn.execute(
            "SELECT id, statut, ref_produit_norm, no_dossier, of_numero "
            "FROM produit_documents WHERE empreinte = ?", (empreinte,)
        ).fetchone()
    if deja:
        d = dict(deja)
        # Deja recu mais orphelin (file « A rattacher »), redepose depuis la
        # ligne d'un OF : on le rattache a cet OF au lieu de dire « doublon ».
        if of_impose and d.get("statut") == "a_rattacher":
            with get_db() as conn:
                o = conn.execute("SELECT id, of_numero, reference FROM of_imports WHERE id=?",
                                 (of_impose,)).fetchone()
                if o:
                    pe = conn.execute(
                        "SELECT reference FROM planning_entries WHERE " + _SQL_PE_DE_OF + " "
                        "ORDER BY (statut='termine') DESC, id DESC LIMIT 1", (o["id"], o["id"])).fetchone()
                    ref = pm._norm(str(o["reference"] or "").split(" - ")[0])
                    if pe:
                        ref = pm.contexte_dossier(conn, pe["reference"]).get("ref_produit_norm") or ref
                    conn.execute(
                        "UPDATE produit_documents SET of_import_id=?, of_numero=?, no_dossier=COALESCE(?, no_dossier), "
                        "ref_produit_norm=COALESCE(?, ref_produit_norm), statut=CASE WHEN COALESCE(?, ref_produit_norm) "
                        "IS NOT NULL THEN 'rattache' ELSE statut END WHERE id=?",
                        (o["id"], o["of_numero"], pe["reference"] if pe else None, ref, ref, d["id"]))
                    conn.commit()
                    d.update({"success": True, "doublon": True, "rattache_a_of": o["of_numero"],
                              "statut": "rattache" if ref else d.get("statut"),
                              "message": "Scan deja recu, rattache a l'OF %s." % o["of_numero"]})
                    return d
        d.update({"success": True, "doublon": True,
                  "message": "Deja enregistre (contenu identique)."})
        return d

    impose = None
    if of_impose:
        with get_db() as conn:
            r = conn.execute("SELECT id, of_numero, reference FROM of_imports WHERE id=?",
                             (of_impose,)).fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="OF introuvable.")
            impose = dict(r)
            pe = conn.execute(
                "SELECT reference FROM planning_entries WHERE " + _SQL_PE_DE_OF + " "
                "ORDER BY (statut='termine') DESC, id DESC LIMIT 1", (of_impose, of_impose)).fetchone()
            impose["dossier"] = pe["reference"] if pe else None
        of_numero = impose["of_numero"] or of_numero
        no_dossier = no_dossier or impose["dossier"] or ""

    infos = pm.analyser_nom_scan(nom_origine)
    numero = (of_numero or "").strip() or infos.get("of_numero") or None
    ref_nom = infos.get("ref_produit_norm")
    if impose:
        # La reference de l'OF prime sur celle qu'on lirait dans le nom.
        ref_nom = pm._norm(str(impose.get("reference") or "").split(" - ")[0]) or ref_nom

    # Le texte du PDF ne sert que si le nom n'a rien donne : sur un scan sans
    # OCR il est vide, ce qui est le cas nominal et non une erreur.
    avait_texte = False
    if not numero:
        lu, avait_texte = _lire_of_numero(content)
        numero = numero or lu
    else:
        try:
            _, avait_texte = _lire_of_numero(content)
        except Exception:
            avait_texte = False

    os.makedirs(SCAN_UPLOAD_DIR, exist_ok=True)
    fichier = _nom_fichier_sur(nom_origine, numero)
    with open(os.path.join(SCAN_UPLOAD_DIR, fichier), "wb") as fh:
        fh.write(content)

    nb_pages = None
    try:
        import pdfplumber
        from io import BytesIO
        with pdfplumber.open(BytesIO(content)) as pdf:
            nb_pages = len(pdf.pages)
    except Exception:
        pass

    with get_db() as conn:
        dossier = (no_dossier or "").strip() or None
        ref_norm = None
        of_import_id = impose["id"] if impose else None

        if not dossier and numero:
            exacts = conn.execute(
                "SELECT id, of_numero, reference FROM of_imports "
                "WHERE trim(lower(COALESCE(of_numero,''))) = trim(lower(?)) "
                "ORDER BY id DESC LIMIT 2",
                (numero,),
            ).fetchall()
            row = exacts[0] if len(exacts) == 1 else None
            if len(exacts) > 1:
                # Plusieurs OF au même numéro (une commande, un OF par ligne :
                # 9932170, 12/12/2026) : la ligne ou le produit du nom
                # départagent, jamais le plus récent au hasard.
                row = _of_par_ligne_ou_produit(conn, numero, infos.get("ligne"), ref_nom)
            elif not row:
                # Pas d'OF à ce numéro exact : l'OF d'une ligne (« 9932957 -
                # L1 ») se retrouve par la ligne ou le produit du nom
                # (28/11/2026). Un seul candidat, ou rien.
                row = _of_par_ligne_ou_produit(conn, numero, infos.get("ligne"), ref_nom)
                if row:
                    numero = row["of_numero"]
            if row:
                of_import_id = row["id"]
                pe = conn.execute(
                    "SELECT reference FROM planning_entries WHERE " + _SQL_PE_DE_OF + " "
                    "ORDER BY (statut='termine') DESC, id DESC LIMIT 1", (of_import_id, of_import_id)
                ).fetchone()
                if pe:
                    dossier = pe["reference"]

        # Nom sans numéro de commande (« Marché 726 960-0001 », « Stock
        # 961-0008 ») : l'OF du produit dont le numéro ressemble au nom
        # (12/12/2026). Un seul, sinon rien.
        if not dossier and not numero and not of_import_id and ref_nom:
            try:
                from app.services.of_scan_lecture import of_par_nom
                of_import_id = of_par_nom(conn, nom_origine, ref_nom, (date_fichier or "").strip() or None)
            except Exception:
                of_import_id = None
            if of_import_id:
                pe = conn.execute(
                    "SELECT reference FROM planning_entries WHERE " + _SQL_PE_DE_OF + " "
                    "ORDER BY (statut='termine') DESC, id DESC LIMIT 1", (of_import_id, of_import_id)
                ).fetchone()
                if pe:
                    dossier = pe["reference"]

        if dossier:
            ctx = pm.contexte_dossier(conn, dossier)
            ref_norm = ctx.get("ref_produit_norm")
            of_import_id = of_import_id or ctx.get("of_import_id")

        # Aucun dossier retrouve, mais le nom porte la reference : on rattache
        # au produit. Le document n'appartient a aucune serie, il appartient
        # quand meme au produit — et c'est ce que quelqu'un vient y chercher.
        origine_ref = "dossier" if ref_norm else None
        if not ref_norm and ref_nom:
            ref_norm = ref_nom
            origine_ref = "nom_fichier"

        statut = "rattache" if ref_norm else "a_rattacher"
        maintenant = pm.now_iso()
        d_fichier = (date_fichier or "").strip() or None
        # La date qui sert au tri est celle de la PRODUCTION, pas celle du
        # depot : sept scans deposes le meme apres-midi couvrent plusieurs
        # mois d'atelier, et une liste triee sur la date d'import n'ordonne
        # rien du tout.
        d_document = pm.date_document(conn, dossier, of_import_id, d_fichier, maintenant)
        cur = conn.execute(
            """INSERT INTO produit_documents
               (ref_produit_norm, no_dossier, of_numero, of_import_id, type, fichier,
                fichier_origine, chemin_origine, nb_pages, taille_octets, texte_extrait,
                empreinte, statut, date_fichier, date_document, importe_le, importe_par)
               VALUES (?,?,?,?,'of_termine',?,?,?,?,?,?,?,?,?,?,?,?)""",
            (ref_norm, dossier, numero, of_import_id, fichier,
             os.path.basename(nom_origine or ""), (chemin_origine or "").strip() or None,
             nb_pages, len(content), 1 if avait_texte else 0, empreinte,
             statut, d_fichier, d_document, maintenant, importe_par),
        )
        conn.commit()
        doc_id = cur.lastrowid

    if ref_norm:
        message = "Rattache a " + str(ref_norm)
        if origine_ref == "nom_fichier":
            message += " (reference lue dans le nom du fichier, sans dossier)"
    else:
        message = "Ni numero d'OF ni reference dans le nom — file de rattachement."

    return {
        "success": True, "doublon": False, "id": doc_id, "statut": statut,
        "of_numero": numero, "no_dossier": dossier, "ref_produit_norm": ref_norm,
        "origine_ref": origine_ref, "texte_extrait": avait_texte,
        "date_document": d_document,
        "message": message,
    }


# ─── Savoirs ─────────────────────────────────────────────────────────────────

@router.get("/api/produits/savoirs/types")
def types_savoir(request: Request):
    get_current_user(request)
    return {"types": [{"cle": t, "label": pm.LABELS_TYPE_SAVOIR[t]} for t in pm.TYPES_SAVOIR]}


@router.post("/api/produits/savoirs/proposer")
async def proposer_note_document(request: Request, file: UploadFile = File(...),
                                 ref: str = Form("")):
    """Lit un document (email, PDF, photo, Word) et propose une note de 2 ou 3
    phrases. N'ecrit rien : le formulaire de note se remplit, l'utilisateur
    relit et enregistre. Les photos jointes a un email reviennent en base64
    pour partir en pieces jointes avec le document (15/12/2026)."""
    user = get_current_user(request)
    r = _ref_ou_404(ref)
    content = await file.read()
    if len(content) > PIECE_TAILLE_MAX:
        raise HTTPException(status_code=400,
                            detail=f"Fichier trop lourd ({PIECE_TAILLE_MAX // (1024 * 1024)} Mo max).")
    from app.services import ia_usage, savoir_note_ia
    try:
        with ia_usage.suivi(user, "note_produit", "prod"):
            res = savoir_note_ia.proposer(r, file.filename or "document", content,
                                          file.content_type or "")
    except savoir_note_ia.NoteDocumentErreur as e:
        raise HTTPException(status_code=422, detail=str(e))
    import base64
    res["photos"] = [{"nom": n, "mime": m, "base64": base64.b64encode(d).decode()}
                     for n, d, m in res.get("photos") or []]
    return res


@router.put("/api/produits/savoirs/{savoir_id}")
async def modifier_savoir(savoir_id: int, request: Request):
    user = get_current_user(request)
    body = await request.json()
    with get_db() as conn:
        row = conn.execute("SELECT * FROM produit_savoirs WHERE id=?", (savoir_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Savoir introuvable.")
        if row["auteur"] != _auteur(user) and not is_admin(user):
            raise HTTPException(status_code=403, detail="Modification reservee a l'auteur.")

        champs, vals = [], []
        if "texte" in body:
            txt = (body.get("texte") or "").strip()
            if not txt:
                raise HTTPException(status_code=400, detail="Texte vide.")
            champs.append("texte=?"); vals.append(txt)
        if "type" in body:
            t = (body.get("type") or "autre").strip()
            champs.append("type=?"); vals.append(t if t in pm.TYPES_SAVOIR else "autre")
        if "machine" in body:
            champs.append("machine=?"); vals.append((body.get("machine") or "").strip() or None)
        if "alerte_planning" in body:
            champs.append("alerte_planning=?"); vals.append(1 if body.get("alerte_planning") else 0)
        if "epingle" in body:
            if not is_admin(user):
                raise HTTPException(status_code=403, detail="Epinglage reserve a l'administration.")
            champs.append("epingle=?"); vals.append(1 if body.get("epingle") else 0)
        if not champs:
            return {"success": True, "inchange": True}

        champs += ["updated_at=?", "updated_par=?"]
        vals += [pm.now_iso(), _auteur(user), savoir_id]
        conn.execute(f"UPDATE produit_savoirs SET {', '.join(champs)} WHERE id=?", vals)
        conn.commit()
    return {"success": True}


@router.post("/api/produits/savoirs/{savoir_id}/obsolete")
async def perimer_savoir(savoir_id: int, request: Request):
    """Un savoir perime se marque, il ne s'efface pas : le lire evite de le redecouvrir."""
    user = get_current_user(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    motif = (body.get("motif") or "").strip() or None
    remettre = bool(body.get("remettre"))
    with get_db() as conn:
        row = conn.execute("SELECT * FROM produit_savoirs WHERE id=?", (savoir_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Savoir introuvable.")
        if row["auteur"] != _auteur(user) and not is_admin(user):
            raise HTTPException(status_code=403, detail="Action reservee a l'auteur.")
        conn.execute(
            "UPDATE produit_savoirs SET obsolete=?, obsolete_motif=?, updated_at=?, updated_par=? "
            "WHERE id=?",
            (0 if remettre else 1, None if remettre else motif,
             pm.now_iso(), _auteur(user), savoir_id),
        )
        conn.commit()
    return {"success": True, "obsolete": 0 if remettre else 1}


@router.post("/api/produits/savoirs/{savoir_id}/utile")
def voter_utile(savoir_id: int, request: Request):
    """Vote « ca m'a servi ». Sans validation hierarchique, c'est l'usage qui trie."""
    user = get_current_user(request)
    login = _user_login(user)
    with get_db() as conn:
        row = conn.execute("SELECT id FROM produit_savoirs WHERE id=?", (savoir_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Savoir introuvable.")
        deja = conn.execute(
            "SELECT 1 FROM produit_savoirs_utile WHERE savoir_id=? AND user_login=?",
            (savoir_id, login),
        ).fetchone()
        if deja:
            conn.execute(
                "DELETE FROM produit_savoirs_utile WHERE savoir_id=? AND user_login=?",
                (savoir_id, login),
            )
        else:
            conn.execute(
                "INSERT OR IGNORE INTO produit_savoirs_utile (savoir_id, user_login, created_at) "
                "VALUES (?,?,?)", (savoir_id, login, pm.now_iso()),
            )
        n = conn.execute(
            "SELECT COUNT(*) AS n FROM produit_savoirs_utile WHERE savoir_id=?", (savoir_id,)
        ).fetchone()["n"]
        conn.execute("UPDATE produit_savoirs SET utile_count=? WHERE id=?", (n, savoir_id))
        conn.commit()
    return {"success": True, "utile_count": int(n or 0), "vote_utilisateur": not bool(deja)}


# ─── Pieces jointes d'une note ───────────────────────────────────────────────
#
# Une note d'atelier montre autant qu'elle raconte : le defaut en rive gauche
# se photographie, il ne se decrit pas. La photo est prise sur le moment, au
# poste, et rejoint la note plutot qu'un telephone.

def _piece_ou_404(conn, piece_id: int):
    row = conn.execute(
        "SELECT p.*, s.auteur AS savoir_auteur, s.ref_produit_norm "
        "FROM produit_savoirs_pieces p "
        "JOIN produit_savoirs s ON s.id = p.savoir_id WHERE p.id=?", (piece_id,)
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Piece jointe introuvable.")
    return row


@router.post("/api/produits/savoirs/{savoir_id}/pieces")
async def ajouter_piece(savoir_id: int, request: Request, file: UploadFile = File(...)):
    """Depot d'une piece jointe sur une note existante.

    La note est creee d'abord, ses pieces ensuite : une photo qui n'arrive pas
    (reseau d'atelier) ne doit pas emporter le texte avec elle.
    """
    user = get_current_user(request)
    nom = os.path.basename(file.filename or "piece")
    ext = os.path.splitext(nom)[1].lower()
    if ext not in _PIECE_EXT_IMAGE and ext not in _PIECE_EXT_DOC:
        raise HTTPException(
            status_code=400,
            detail="Format non accepte (photo, PDF, Word, Excel ou texte).",
        )
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Fichier vide.")
    if len(content) > PIECE_TAILLE_MAX:
        raise HTTPException(
            status_code=400,
            detail=f"Fichier trop lourd ({PIECE_TAILLE_MAX // (1024 * 1024)} Mo max).",
        )

    with get_db() as conn:
        note = conn.execute(
            "SELECT id, auteur, ref_produit_norm FROM produit_savoirs WHERE id=?", (savoir_id,)
        ).fetchone()
        if not note:
            raise HTTPException(status_code=404, detail="Note introuvable.")
        if note["auteur"] != _auteur(user) and not is_admin(user):
            raise HTTPException(status_code=403, detail="Depot reserve a l'auteur de la note.")
        deja = conn.execute(
            "SELECT COUNT(*) AS n FROM produit_savoirs_pieces WHERE savoir_id=?", (savoir_id,)
        ).fetchone()["n"]
        if int(deja or 0) >= PIECES_PAR_NOTE_MAX:
            raise HTTPException(
                status_code=400,
                detail=f"{PIECES_PAR_NOTE_MAX} pieces au maximum par note.",
            )

        os.makedirs(SAVOIR_UPLOAD_DIR, exist_ok=True)
        stamp = pm.now_iso().replace(":", "").replace("-", "").replace(" ", "_")
        sur = _SAFE_NAME_RE.sub("_", os.path.splitext(nom)[0])[:60] or "piece"
        fichier = f"note{savoir_id}_{stamp}_{sur}{ext}"[:180]
        with open(os.path.join(SAVOIR_UPLOAD_DIR, fichier), "wb") as fh:
            fh.write(content)

        # Le mime du navigateur est indicatif : certains postes mobiles
        # n'envoient rien sur une photo prise sur le moment. L'extension, elle,
        # est toujours la — c'est elle qui decide de la vignette.
        mime = file.content_type or _PIECE_MIME.get(ext) or "application/octet-stream"
        cur = conn.execute(
            """INSERT INTO produit_savoirs_pieces
               (savoir_id, fichier, fichier_origine, mime, taille_octets,
                est_image, auteur, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (savoir_id, fichier, nom, mime, len(content),
             1 if ext in _PIECE_EXT_IMAGE else 0, _auteur(user), pm.now_iso()),
        )
        conn.commit()
        piece_id = cur.lastrowid
    return {"success": True, "id": piece_id, "fichier_origine": nom,
            "est_image": ext in _PIECE_EXT_IMAGE, "taille_octets": len(content)}


@router.get("/api/produits/savoirs/pieces/{piece_id}")
def lire_piece(piece_id: int, request: Request):
    get_current_user(request)
    with get_db() as conn:
        row = _piece_ou_404(conn, piece_id)
    from app.services.fichiers_secours import chemin_lecture
    chemin = chemin_lecture(SAVOIR_UPLOAD_DIR, row["fichier"])
    if not chemin:
        raise HTTPException(status_code=404, detail="Fichier absent du serveur.")
    # Pas de `filename=` : la photo s'ouvre dans la page plutot que de se
    # telecharger. Le fichier ne change jamais apres son depot, donc le cache
    # du navigateur est sur — `private`, la piece est derriere une session.
    ext = os.path.splitext(str(row["fichier"] or ""))[1].lower()
    if ext in _PIECE_EXT_TELECHARGEMENT:
        return FileResponse(
            chemin, media_type="application/octet-stream",
            filename=row["fichier_origine"] or row["fichier"],
            headers={"Cache-Control": "private, max-age=86400"},
        )
    return FileResponse(
        chemin, media_type=row["mime"] or "application/octet-stream",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.delete("/api/produits/savoirs/pieces/{piece_id}")
def supprimer_piece(piece_id: int, request: Request):
    """Une piece deposee par erreur s'efface — c'est la difference avec la note,
    qui se perime et se relit. Une photo floue, elle, n'apprend rien."""
    user = get_current_user(request)
    with get_db() as conn:
        row = _piece_ou_404(conn, piece_id)
        if row["savoir_auteur"] != _auteur(user) and not is_admin(user):
            raise HTTPException(status_code=403, detail="Suppression reservee a l'auteur.")
        conn.execute("DELETE FROM produit_savoirs_pieces WHERE id=?", (piece_id,))
        conn.commit()
        fichier = row["fichier"]
    try:
        os.remove(os.path.join(SAVOIR_UPLOAD_DIR, fichier))
    except OSError:
        pass
    return {"success": True}


# ─── Commentaires a promouvoir ───────────────────────────────────────────────

@router.get("/api/produits/commentaires-a-promouvoir")
def commentaires_a_promouvoir(request: Request, limit: int = 100):
    """Les commentaires d'operateurs jamais transformes en savoir.

    C'est la matiere premiere la moins chere du module : elle est deja saisie,
    elle n'attend qu'un geste de relecture.
    """
    get_current_user(request)
    with get_db() as conn:
        pd_cols = {r["name"] for r in conn.execute("PRAGMA table_info(production_data)").fetchall()}
        where = ["trim(COALESCE(pd.commentaire,'')) != ''"]
        if "est_annule" in pd_cols:
            where.append("COALESCE(pd.est_annule,0)=0")
        where.append("pd.id NOT IN (SELECT saisie_source_id FROM produit_savoirs "
                     "WHERE saisie_source_id IS NOT NULL)")
        rows = conn.execute(
            f"""SELECT pd.id, pd.date_operation, pd.operateur, pd.machine, pd.no_dossier,
                       pd.operation, pd.operation_code, pd.commentaire
                FROM production_data pd
                WHERE {' AND '.join(where)}
                ORDER BY pd.date_operation DESC, pd.id DESC LIMIT ?""",
            (max(1, min(int(limit), 500)),),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            ctx = pm.contexte_dossier(conn, d.get("no_dossier") or "")
            d["ref_produit_norm"] = ctx.get("ref_produit_norm")
            out.append(d)
    return {"commentaires": out, "total": len(out)}


@router.post("/api/produits/commentaires/{saisie_id}/promouvoir")
async def promouvoir_commentaire(saisie_id: int, request: Request):
    user = get_current_user(request)
    body = await request.json()
    texte = (body.get("texte") or "").strip()
    type_savoir = (body.get("type") or "autre").strip()
    with get_db() as conn:
        row = conn.execute(
            "SELECT id, no_dossier, machine, operateur, commentaire FROM production_data WHERE id=?",
            (saisie_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Saisie introuvable.")
        texte = texte or (row["commentaire"] or "").strip()
        if not texte:
            raise HTTPException(status_code=400, detail="Texte vide.")
        ctx = pm.contexte_dossier(conn, row["no_dossier"] or "")
        ref = ctx.get("ref_produit_norm")
        if not ref:
            raise HTTPException(
                status_code=400,
                detail="Dossier rattachable a aucune reference produit.",
            )
        conn.execute(
            """INSERT INTO produit_savoirs
               (ref_produit_norm, type, texte, machine, no_dossier_source, saisie_source_id,
                auteur, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (ref, type_savoir if type_savoir in pm.TYPES_SAVOIR else "autre", texte,
             row["machine"], row["no_dossier"], saisie_id,
             (row["operateur"] or _auteur(user)), pm.now_iso()),
        )
        conn.commit()
    return {"success": True, "ref_produit_norm": ref}


# ─── Historique vu depuis un dossier (Saisieprod) ────────────────────────────

# Un numero de dossier porte souvent un slash (« 1068/0002 - Reliquat 2 »).
# Place dans le chemin, meme encode en %2F, il est redecode avant le routage :
# l'URL /api/produits/dossier/1068%2F0002/historique arrive comme trois
# segments, ne correspond plus a cette route, et tombe sur la route fourre-tout
# /api/produits/{ref:path} qui repondait « Aucun dossier de production rattache
# a la reference dossier/1068/0002 - .../historique ». Le numero passe donc en
# parametre de requete, ou aucun caractere n'a de sens pour le routeur. Les deux
# routes en chemin restent servies : elles marchent pour les dossiers sans
# slash, et un onglet ouvert avant la mise a jour ne doit pas casser.
@router.get("/api/produits/dossier-apercu")
def apercu_dossier_q(request: Request, no_dossier: str = ""):
    """Le bouton « Historique » existe-t-il pour ce dossier ?"""
    return _apercu_dossier(no_dossier, request)


@router.get("/api/produits/dossier-historique")
def historique_dossier_q(request: Request, no_dossier: str = ""):
    """Le panneau ouvert par le bouton : les series des AUTRES dossiers."""
    return _historique_dossier(no_dossier, request)


@router.get("/api/produits/dossier/{no_dossier}/apercu")
def apercu_dossier(no_dossier: str, request: Request):
    """Le bouton « Historique » existe-t-il pour ce dossier ?"""
    return _apercu_dossier(no_dossier, request)


@router.get("/api/produits/dossier/{no_dossier}/historique")
def historique_dossier(no_dossier: str, request: Request):
    """Le panneau ouvert par le bouton : les series des AUTRES dossiers."""
    return _historique_dossier(no_dossier, request)


def _apercu_dossier(no_dossier: str, request: Request):
    user = get_current_user(request)
    with get_db() as conn:
        return pm.apercu_pour_dossier(conn, no_dossier, user_login=_user_login(user))


def _historique_dossier(no_dossier: str, request: Request):
    user = get_current_user(request)
    with get_db() as conn:
        ctx = pm.contexte_dossier(conn, no_dossier)
        ref = ctx.get("ref_produit_norm")
        # L'info prod du dossier ouvert se lit en tete du panneau : c'est la
        # consigne qui concerne la production en cours, pas l'historique.
        info = pm.info_prod_dossier(conn, no_dossier)
        if not ref:
            if not info:
                return {"disponible": False, "ref_produit_norm": None}
            return {
                "disponible": True, "ref_produit_norm": None,
                "no_dossier": (no_dossier or "").strip(),
                "info_prod": info, "series": [], "savoirs": [], "documents": [],
                "contexte": ctx, "est_admin": is_admin(user),
                "est_superadmin": is_superadmin(user), "moi": _auteur(user),
            }
        data = pm.resume_produit(conn, ref, user_login=_user_login(user),
                                 exclure_dossier=(no_dossier or "").strip())
        data["info_prod"] = info
    data["disponible"] = True
    data["no_dossier"] = (no_dossier or "").strip()
    data["contexte"] = ctx
    data["est_admin"] = is_admin(user)
    data["est_superadmin"] = is_superadmin(user)
    data["moi"] = _auteur(user)
    return data


# ─── Fiche produit (routes parametrees en dernier) ───────────────────────────

@router.get("/api/produits/{ref:path}/series")
def series_produit(ref: str, request: Request, limit: int = 0):
    get_current_user(request)
    r = _ref_ou_404(ref)
    with get_db() as conn:
        return {"ref_produit_norm": r,
                "series": pm.series_produit(conn, r, limit=limit or None)}


@router.get("/api/produits/{ref:path}/savoirs")
def liste_savoirs(ref: str, request: Request, obsoletes: bool = False):
    user = get_current_user(request)
    r = _ref_ou_404(ref)
    with get_db() as conn:
        return {"ref_produit_norm": r,
                "savoirs": pm.savoirs_produit(conn, r, inclure_obsoletes=obsoletes,
                                              user_login=_user_login(user))}


@router.post("/api/produits/{ref:path}/savoirs")
async def creer_savoir(ref: str, request: Request):
    """Creation d'un savoir. Publie immediatement, sans validation.

    Le garde-fou n'est pas un circuit d'approbation mais la tracabilite :
    auteur et date sont toujours affiches, et l'auteur peut corriger.
    """
    user = get_current_user(request)
    r = _ref_ou_404(ref)
    body = await request.json()
    texte = (body.get("texte") or "").strip()
    if not texte:
        raise HTTPException(status_code=400, detail="Texte requis.")
    type_savoir = (body.get("type") or "autre").strip()
    machine = (body.get("machine") or "").strip() or None
    no_dossier = (body.get("no_dossier") or "").strip() or None
    # Signalee au planning : la note s'affiche sur les prochains dossiers de
    # cette reference, la ou on decide de les produire (15/12/2026).
    alerte = 1 if body.get("alerte_planning") else 0

    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO produit_savoirs
               (ref_produit_norm, type, texte, machine, no_dossier_source, auteur, created_at,
                alerte_planning)
               VALUES (?,?,?,?,?,?,?,?)""",
            (r, type_savoir if type_savoir in pm.TYPES_SAVOIR else "autre", texte,
             machine, no_dossier, _auteur(user), pm.now_iso(), alerte),
        )
        conn.commit()
        savoir_id = cur.lastrowid
        savoirs = pm.savoirs_produit(conn, r, user_login=_user_login(user))
    return {"success": True, "id": savoir_id, "savoirs": savoirs}


@router.get("/api/produits/{ref:path}/documents")
def liste_documents(ref: str, request: Request):
    get_current_user(request)
    r = _ref_ou_404(ref)
    with get_db() as conn:
        return {"ref_produit_norm": r, "documents": pm.documents_produit(conn, r)}


@router.get("/api/produits/{ref:path}")
def fiche_produit(ref: str, request: Request):
    user = get_current_user(request)
    r = _ref_ou_404(ref)
    with get_db() as conn:
        # Ouvrir la fiche vaut demande explicite : on materialise d'abord les
        # productions passees de cette reference, plafond large. La fiche n'a
        # plus a s'excuser d'etre vide en renvoyant vers un rattrapage global.
        pm.assurer_series_reference(conn, r, plafond=300)
        data = pm.resume_produit(conn, r, user_login=_user_login(user))
        # Une fiche vide a deux causes tres differentes : la reference n'a
        # jamais tourne, ou elle a tourne mais le rattrapage n'a pas encore ete
        # lance. Repondre « aucune donnee » dans le second cas fait douter de
        # l'outil quelqu'un qui sait qu'il a produit ce produit.
        data["a_materialiser"] = pm.dossiers_non_materialises(conn, r)
    vide = (not data["nb_series"] and not data["savoirs"]
            and not data["documents"] and not data["a_materialiser"])
    if vide:
        raise HTTPException(
            status_code=404,
            detail=f"Aucun dossier de production rattache a la reference {r}.",
        )
    data["est_admin"] = is_admin(user)
    data["est_superadmin"] = is_superadmin(user)
    data["moi"] = _auteur(user)
    return data
