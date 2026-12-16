"""MyStock — tâches périodiques sur les produits finis (lecture et déclenchement).

Le rythme automatique est dans `app/services/stock_taches.py`. Ces routes
servent à voir ce que le rapport contiendrait, à l'envoyer tout de suite, et
à prévisualiser ou appliquer la remise en forme des désignations.
"""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.core.database import get_db
from app.routers.stock import require_stock_matieres_admin
from app.services import pf_libelles, pf_valo_alertes, stock_taches
from app.services.auth_service import require_superadmin

router = APIRouter()


@router.get("/api/stock/taches/valo-alertes")
def valo_alertes(request: Request):
    """Les valorisations suspectes, telles que le rapport les listerait."""
    require_stock_matieres_admin(request)
    with get_db() as conn:
        return pf_valo_alertes.detecter(conn)


@router.get("/api/stock/taches/valo-alertes/apercu", response_class=HTMLResponse)
def valo_alertes_apercu(request: Request):
    """L'email tel qu'il partirait."""
    require_stock_matieres_admin(request)
    from config import public_base_url

    with get_db() as conn:
        mail = pf_valo_alertes.construire_email(pf_valo_alertes.detecter(conn), public_base_url())
    return HTMLResponse(mail["html"])


@router.post("/api/stock/taches/valo-alertes/envoyer")
def valo_alertes_envoyer(request: Request):
    """Envoie le rapport maintenant, sans décaler l'envoi automatique."""
    require_superadmin(request)
    with get_db() as conn:
        return stock_taches.envoyer_valo_alertes(conn, declencheur="manuel")


@router.get("/api/stock/taches/libelles")
def libelles_apercu(request: Request):
    """Ce que la prochaine remise en forme des désignations changerait."""
    require_stock_matieres_admin(request)
    from app.services import erp_mirror

    with get_db() as conn:
        if erp_mirror.miroir_present():
            with erp_mirror.get_erp_db() as erp:
                changements = pf_libelles.proposer(conn, erp)
        else:
            changements = pf_libelles.proposer(conn, None)
    return {"nb": len(changements), "changements": changements}


@router.post("/api/stock/taches/libelles/appliquer")
def libelles_appliquer(request: Request):
    require_superadmin(request)
    with get_db() as conn:
        return stock_taches.appliquer_libelles(conn, declencheur="manuel")


@router.get("/api/stock/taches/historique")
def historique(request: Request):
    require_stock_matieres_admin(request)
    with get_db() as conn:
        return {"passages": stock_taches.historique(conn)}
