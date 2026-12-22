"""Doublons possibles entre OF : comparer, réunir, ou dire qu'ils sont distincts.

La détection et la réunion vivent dans `app/services/of_doublons.py`.
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from database import get_db
from app.routers.of_import import (
    _archive_of_pdf, _invalidate_pending_count_cache, _now_paris_iso, _require_of_access,
)
from app.routers.of_planning import dossiers_des_of
from app.services import of_doublons as svc
from app.services.audit_service import log_action
from app.services.documents_verite import CHAMPS_CALCUL_OF, libelle_champ

router = APIRouter(tags=["of-doublons"])


def _id(v: Any) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="OF invalide.")


def _paire(conn, a: int, b: int) -> tuple:
    if a == b:
        raise HTTPException(status_code=400, detail="Choisissez deux OF différents.")
    lignes = [conn.execute("SELECT * FROM of_imports WHERE id=?", (i,)).fetchone() for i in (a, b)]
    if None in lignes:
        raise HTTPException(status_code=404, detail="Un des deux OF n'existe plus.")
    return tuple(dict(l) for l in lignes)


def _sens(garde: Dict[str, Any], retire: Dict[str, Any]) -> Dict[str, Any]:
    e = svc.ecarts(garde, retire)
    return {
        "numero": svc.numero_retenu(garde["of_numero"], retire["of_numero"]),
        "repris": [libelle_champ(c) for c in e["repris"]],
        "perdus": [{"libelle": libelle_champ(c), "garde": garde[c], "retire": retire[c]} for c in e["perdus"]],
    }


@router.get("/api/of/doublons/apercu")
def apercu(request: Request, a: int, b: int):
    """Les deux OF côte à côte, et ce que donnerait la réunion dans chaque sens."""
    _require_of_access(request)
    with get_db() as conn:
        oa, ob = _paire(conn, a, b)
        dossiers = dossiers_des_of(conn, [a, b])
        conseil = svc.garde_conseille(conn, oa, ob)
    return {
        "conseil": conseil,
        "ofs": [{
            "id": o["id"], "of_numero": o["of_numero"], "produit": svc.produit(o) or o["reference"],
            "machine": o["machine"], "qte_etiquettes": o["qte_etiquettes"], "delai_client": o["delai_client"],
            "origine": svc.origine(o), "pdf": bool(o["pdf_filename"]), "termine": bool(o["termine"]),
            "dossiers": [{"reference": d["reference"], "statut": d["statut"]} for d in dossiers.get(o["id"], [])],
            "si_garde": _sens(o, autre),
        } for o, autre in ((oa, ob), (ob, oa))],
    }


def _a_relire(conn, perdus, garde: Dict[str, Any], retire: Dict[str, Any], numero: Any) -> list:
    """Ce qu'il faut regarder avant de réunir. Une paire qui en a n'est pas cochée."""
    out = []
    if svc.autre_machine(garde["machine"], retire["machine"]):
        out.append("machine différente")
    if any(c in CHAMPS_CALCUL_OF and isinstance(garde[c], (int, float)) and isinstance(retire[c], (int, float))
           for c in perdus):
        out.append("chiffres différents")
    autres = [r for o in (garde, retire) for r in svc.dossiers_autre_ligne(conn, o["id"], numero)]
    if autres:
        out.append("dossiers d'une autre ligne reliés (%s)" % ", ".join(autres))
    return out


@router.get("/api/of/doublons/surs")
def surs(request: Request):
    """Les doublons presque sûrs, à relire en liste puis réunir d'un coup."""
    _require_of_access(request)
    out = []
    with get_db() as conn:
        for p in svc.paires_sures(conn):
            conseil = svc.garde_conseille(conn, p["a"], p["b"])
            garde, retire = (p["a"], p["b"]) if p["a"]["id"] == conseil else (p["b"], p["a"])
            perdus = svc.ecarts(garde, retire)["perdus"]
            numero = svc.numero_retenu(garde["of_numero"], retire["of_numero"])
            out.append({
                "garde": garde["id"], "retire": retire["id"],
                "numero_garde": garde["of_numero"], "numero_retire": retire["of_numero"],
                "origine_garde": svc.origine(garde), "origine_retire": svc.origine(retire),
                "numero": numero,
                "produit": svc.produit(garde), "qte_etiquettes": garde["qte_etiquettes"],
                "delai_client": garde["delai_client"],
                "perdus": [{"libelle": libelle_champ(c), "garde": garde[c], "retire": retire[c]} for c in perdus],
                "a_relire": _a_relire(conn, perdus, garde, retire, numero),
            })
    out.sort(key=lambda x: -max(x["garde"], x["retire"]))
    return {"paires": out}


@router.post("/api/of/doublons/reunir-surs")
async def reunir_surs(request: Request):
    """Réunit les paires cochées. Chacune est revérifiée, et réussit ou échoue seule."""
    user = _require_of_access(request)
    body = await request.json()
    demandees = body.get("paires")
    if not isinstance(demandees, list) or not demandees:
        raise HTTPException(status_code=400, detail="Aucun doublon coché.")
    demandees = [(_id(p.get("garde")), _id(p.get("retire"))) for p in demandees if isinstance(p, dict)]
    with get_db() as conn:
        admises = {frozenset((p["a"]["id"], p["b"]["id"])) for p in svc.paires_sures(conn)}
    faits, refuses = 0, 0
    for garde, retire in demandees:
        paire = frozenset((garde, retire))
        if paire not in admises:
            refuses += 1
            continue
        admises.discard(paire)
        try:
            _reunir(request, user, garde, retire)
            faits += 1
        except Exception as e:
            print("[MySifa] réunion OF #%d et #%d impossible (%s)." % (garde, retire, type(e).__name__))
            refuses += 1
    return {"reunis": faits, "refuses": refuses}


@router.post("/api/of/doublons/reunir")
async def reunir(request: Request):
    user = _require_of_access(request)
    body = await request.json()
    return _reunir(request, user, _id(body.get("garde")), _id(body.get("retire")))


def _reunir(request: Request, user: dict, garde: int, retire: int) -> Dict[str, Any]:
    qui = (user.get("nom") or user.get("email") or "").strip() or None
    with get_db() as conn:
        _paire(conn, garde, retire)
        try:
            res = svc.reunir(conn, garde, retire, qui, _now_paris_iso())
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    _archive_of_pdf(res.pop("pdf_a_archiver"))
    try:
        _invalidate_pending_count_cache()
    except Exception:
        pass
    log_action(user=user, action="UPDATE", module="of",
               objet="OF %s réuni avec %s" % (res["of_numero"] or "#%d" % garde,
                                             res["numero_retire"] or "#%d" % retire),
               detail={"garde_id": garde, "retire_id": retire, "repris": res["repris"]}, request=request)
    return res


@router.post("/api/of/doublons/ecarter")
async def ecarter(request: Request):
    """« Ce sont deux OF différents » : la paire n'est plus signalée."""
    user = _require_of_access(request)
    body = await request.json()
    a, b = sorted((_id(body.get("a")), _id(body.get("b"))))
    with get_db() as conn:
        oa, ob = _paire(conn, a, b)
        conn.execute("INSERT OR IGNORE INTO of_doublons_ecartes (of_a, of_b, par, le) VALUES (?,?,?,?)",
                     (a, b, user.get("nom") or user.get("email"), _now_paris_iso()))
        conn.commit()
    log_action(user=user, action="UPDATE", module="of",
               objet="OF %s et %s : deux OF différents" % (oa["of_numero"] or "#%d" % a, ob["of_numero"] or "#%d" % b),
               detail={"a": a, "b": b}, request=request)
    return {"ok": True}
