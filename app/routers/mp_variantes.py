"""MyStock — variantes fournisseur d'une matière.

Toute la logique vit dans `app/services/mp_variantes.py` ; ce router tient
l'accès et le journal. Lecture : accès MyStock. Écriture : administrateurs
matières, comme la fiche matière elle-même.
"""
from fastapi import APIRouter, HTTPException, Request

from app.core.database import get_db
from config import ROLES_PRICING_WRITE
from app.routers.stock import require_stock, require_stock_matieres_admin
from app.services import mp_variantes as mv
from app.services.audit_service import log_action

router = APIRouter(tags=["stock-variantes"])


def _auteur(user: dict) -> str:
    return (user.get("nom") or user.get("email") or "").strip()


def _erreur(e: Exception):
    if isinstance(e, LookupError):
        raise HTTPException(404, str(e).strip("'\"")) from None
    raise HTTPException(400, str(e)) from None


@router.get("/api/stock/matieres/{matiere_id}/variantes")
def lister_variantes(matiere_id: int, request: Request, inactives: int = 0):
    user = require_stock(request)
    with get_db() as conn:
        try:
            out = mv.lister(conn, matiere_id, avec_inactives=bool(inactives))
        except (LookupError, ValueError) as e:
            _erreur(e)
        out["types_rvgi"] = mv.types_rvgi(conn)
        out["fournisseurs"] = [
            {"id": r["id"], "nom": r["nom"]}
            for r in conn.execute("SELECT id, nom FROM fournisseurs_fsc ORDER BY nom COLLATE NOCASE").fetchall()
        ]
    # Les prix s'écrivent par les endpoints Coûts matières, réservés aux mêmes rôles.
    out["peut_modifier_prix"] = user.get("role") in ROLES_PRICING_WRITE
    return out


@router.get("/api/stock/variantes-conditionnement")
def variantes_conditionnement(request: Request):
    """Variantes actives de toutes les matières, avec leur longueur de bobine.

    Sert à la modale « Ajuster le conditionnement » : une bobine ne fait pas la
    même longueur d'un fournisseur à l'autre. Une requête pour toute la liste,
    au lieu d'une par matière.
    """
    require_stock(request)
    with get_db() as conn:
        rows = conn.execute(
            """SELECT v.id, v.matiere_id, v.fournisseur_id, f.nom AS fournisseur_nom,
                      v.libelle_technique, v.ref_fournisseur, v.ml_bobine, v.principal
                 FROM mp_variantes v
                 LEFT JOIN fournisseurs_fsc f ON f.id = v.fournisseur_id
                WHERE v.actif = 1
                ORDER BY v.matiere_id, v.principal DESC, f.nom COLLATE NOCASE"""
        ).fetchall()
    return {"variantes": [dict(r) for r in rows]}


@router.get("/api/stock/mp-stock-fournisseurs")
def stock_fournisseurs(request: Request, matiere_id: int | None = None):
    """Stock RVGI par fournisseur, article et laize (toutes matières, ou une)."""
    require_stock(request)
    from app.services.stock_fournisseurs import stock_par_fournisseur
    with get_db() as conn:
        return stock_par_fournisseur(conn, matiere_id)


@router.get("/api/stock/commandes-matiere")
def commandes_matiere(request: Request):
    """Lignes de commande fournisseur RVGI non soldées, rattachées aux matières."""
    require_stock(request)
    from app.services.commandes_matiere import commandes_en_cours
    with get_db() as conn:
        return commandes_en_cours(conn)


@router.post("/api/stock/matieres/{matiere_id}/variantes")
async def creer_variante(matiere_id: int, request: Request):
    user = require_stock_matieres_admin(request)
    body = await request.json() or {}
    with get_db() as conn:
        try:
            vid = mv.creer(conn, matiere_id, body, _auteur(user))
        except (LookupError, ValueError) as e:
            _erreur(e)
        conn.commit()
        out = mv.lister(conn, matiere_id)
    log_action(user=user, request=request, module="stock", action="CREATE",
               objet=f"matiere:{matiere_id}:variante:{vid}",
               detail=str(body.get("libelle_technique") or "")[:200])
    return out


@router.put("/api/stock/variantes/{variante_id}")
async def modifier_variante(variante_id: int, request: Request):
    user = require_stock_matieres_admin(request)
    body = await request.json() or {}
    with get_db() as conn:
        try:
            r = mv.modifier(conn, variante_id, body, _auteur(user))
        except (LookupError, ValueError) as e:
            _erreur(e)
        conn.commit()
        out = mv.lister(conn, r["matiere_id"])
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet=f"matiere:{r['matiere_id']}:variante:{variante_id}",
               detail=", ".join(sorted(body))[:200])
    return out


@router.post("/api/stock/variantes/{variante_id}/principal")
def principal_variante(variante_id: int, request: Request):
    user = require_stock_matieres_admin(request)
    with get_db() as conn:
        try:
            res = mv.definir_principal(conn, variante_id, user_id=user.get("id"), user_name=_auteur(user))
        except (LookupError, ValueError) as e:
            _erreur(e)
        conn.commit()
        mid = conn.execute("SELECT matiere_id FROM mp_variantes WHERE id=?", (variante_id,)).fetchone()[0]
        out = mv.lister(conn, mid)
    out["principal"] = res
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet=f"matiere:{mid}:variante:{variante_id}",
               detail="Fournisseur principal · prix suivis : %d · sans prix : %d"
                      % (len(res["declinaisons_suivies"]), len(res["declinaisons_sans_prix"])))
    return out


@router.post("/api/stock/variantes/{variante_id}/prix")
async def prix_variante(variante_id: int, request: Request):
    """Prix d'achat d'un article. Réservé aux rôles qui écrivent dans Coûts matières."""
    user = require_stock(request)
    if user.get("role") not in ROLES_PRICING_WRITE:
        raise HTTPException(403, "Écriture des prix réservée à la Direction.")
    body = await request.json() or {}
    try:
        prix = float(body.get("prix"))
    except (TypeError, ValueError):
        raise HTTPException(400, "Prix invalide — valeur positive attendue.") from None
    with get_db() as conn:
        try:
            res = mv.definir_prix_article(conn, variante_id, prix, confirmer=bool(body.get("confirmer")),
                                          user_id=user.get("id"), user_name=_auteur(user))
        except (LookupError, ValueError) as e:
            _erreur(e)
        if res.get("a_confirmer"):
            return res
        conn.commit()
        mid = conn.execute("SELECT matiere_id FROM mp_variantes WHERE id=?", (variante_id,)).fetchone()[0]
        out = mv.lister(conn, mid)
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet=f"matiere:{mid}:variante:{variante_id}",
               detail=f"Prix d'achat {prix:g}" + (" · prix fournisseur mis à jour" if res.get("pousse") else ""))
    return out


@router.post("/api/stock/variantes/{variante_id}/deplacer")
async def deplacer_variante(variante_id: int, request: Request):
    """Range l'article sous une autre matière. Renvoie la liste de la matière d'origine."""
    user = require_stock_matieres_admin(request)
    body = await request.json() or {}
    with get_db() as conn:
        try:
            res = mv.deplacer(conn, variante_id, body.get("matiere_id"),
                              auteur=_auteur(user), user_id=user.get("id"))
        except (LookupError, ValueError) as e:
            _erreur(e)
        conn.commit()
        out = mv.lister(conn, res["matiere_origine"])
        cible = conn.execute("SELECT reference, designation FROM matieres_premieres WHERE id=?",
                             (res["matiere_cible"],)).fetchone()
    out["deplacement"] = {**res, "cible_libelle": (cible["designation"] or cible["reference"] or "")}
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet=f"matiere:{res['matiere_origine']}:variante:{variante_id}",
               detail=f"Article déplacé vers la matière {res['matiere_cible']}")
    return out


@router.post("/api/stock/variantes/{variante_id}/desactiver")
def desactiver_variante(variante_id: int, request: Request):
    user = require_stock_matieres_admin(request)
    with get_db() as conn:
        try:
            r = mv.desactiver(conn, variante_id, _auteur(user))
        except (LookupError, ValueError) as e:
            _erreur(e)
        conn.commit()
        out = mv.lister(conn, r["matiere_id"])
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet=f"matiere:{r['matiere_id']}:variante:{variante_id}", detail="Variante désactivée")
    return out


@router.post("/api/stock/variantes/{variante_id}/reactiver")
def reactiver_variante(variante_id: int, request: Request):
    user = require_stock_matieres_admin(request)
    with get_db() as conn:
        try:
            r = mv.reactiver(conn, variante_id, _auteur(user))
        except (LookupError, ValueError) as e:
            _erreur(e)
        conn.commit()
        out = mv.lister(conn, r["matiere_id"], avec_inactives=True)
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet=f"matiere:{r['matiere_id']}:variante:{variante_id}", detail="Variante réactivée")
    return out


@router.post("/api/stock/variantes/{variante_id}/laizes")
async def poser_laize_variante(variante_id: int, request: Request):
    """Le fournisseur de l'article livre cette laize ; métrage par bobine facultatif."""
    user = require_stock_matieres_admin(request)
    body = await request.json() or {}
    with get_db() as conn:
        try:
            mid = mv.poser_laize_fournisseur(conn, variante_id, body, _auteur(user))
        except (LookupError, ValueError) as e:
            _erreur(e)
        conn.commit()
        out = mv.lister(conn, mid)
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet=f"matiere:{mid}:variante:{variante_id}",
               detail="Laize fournisseur %s%s" % (
                   body.get("valeur_mm") or body.get("laize_id") or "",
                   (" · %s m/bobine" % body.get("ml_bobine")) if body.get("ml_bobine") not in (None, "") else ""))
    return out


@router.delete("/api/stock/variantes/{variante_id}/laizes/{laize_id}")
def retirer_laize_variante(variante_id: int, laize_id: int, request: Request):
    user = require_stock_matieres_admin(request)
    with get_db() as conn:
        try:
            mid = mv.retirer_laize_fournisseur(conn, variante_id, laize_id)
        except (LookupError, ValueError) as e:
            _erreur(e)
        conn.commit()
        out = mv.lister(conn, mid)
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet=f"matiere:{mid}:variante:{variante_id}", detail=f"Laize {laize_id} retirée du fournisseur")
    return out


@router.delete("/api/stock/variantes/{variante_id}/conditionnements/{cond_id}")
def retirer_conditionnement_variante(variante_id: int, cond_id: int, request: Request):
    user = require_stock_matieres_admin(request)
    with get_db() as conn:
        try:
            mid = mv.retirer_conditionnement(conn, variante_id, cond_id)
        except (LookupError, ValueError) as e:
            _erreur(e)
        conn.commit()
        out = mv.lister(conn, mid)
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet=f"matiere:{mid}:variante:{variante_id}", detail=f"Conditionnement {cond_id} retiré")
    return out
