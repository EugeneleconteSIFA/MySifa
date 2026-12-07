"""Planning › Stock matière : stock libre des bobines au passage de chaque
dossier, recherche d'une matière (stock libre, emplacements, prix) et achats
de bobines à venir.

Lecture seule. Même périmètre que Besoins matières : les chiffres viennent du
même calcul, ils se montrent aux mêmes personnes — dont l'administration
technique, qui construit le planning.
"""
from fastapi import APIRouter, HTTPException, Query, Request

from database import get_db
from app.routers.stock import require_stock_matieres_admin
from app.services import planning_stock_matiere as psm

router = APIRouter()


@router.get("/api/planning/stock-matiere/acces")
def stock_matiere_acces(request: Request):
    """La page demande si elle doit proposer le bouton, sans rien calculer."""
    try:
        require_stock_matieres_admin(request)
    except HTTPException as e:
        if e.status_code == 401:
            raise
        return {"acces": False}
    return {"acces": True}


@router.get("/api/planning/stock-matiere")
def stock_matiere_projection(request: Request):
    """Stock libre de chaque bobine après chaque dossier du planning."""
    require_stock_matieres_admin(request)
    with get_db() as conn:
        return psm.projeter(conn)


@router.get("/api/planning/stock-matiere/recherche")
def stock_matiere_recherche(request: Request, q: str = Query("", max_length=80),
                            categorie: str = Query("", max_length=30)):
    """Matières laizées qui répondent à `q` (et à la catégorie choisie), laize
    par laize, avec leur prix. Rend aussi les catégories pour les pastilles."""
    require_stock_matieres_admin(request)
    with get_db() as conn:
        return {"q": q, "categorie": categorie or None,
                "categories": psm.categories_laizees(conn),
                "matieres": psm.rechercher(conn, q, categorie=categorie or None)}


@router.get("/api/planning/stock-matiere/besoins")
def stock_matiere_besoins(request: Request):
    """Besoin total du planning, une ligne par matière et par laize, avec le
    détail par machine, le stock en rayon et le solde."""
    require_stock_matieres_admin(request)
    with get_db() as conn:
        return psm.besoins_totaux(conn)


@router.get("/api/planning/stock-matiere/achats")
def stock_matiere_achats(request: Request):
    """Bobines commandées aux fournisseurs et pas encore reçues (miroir RVGI)."""
    require_stock_matieres_admin(request)
    with get_db() as conn:
        return psm.achats_a_venir(conn)
