"""MySifa - Page MyProd (standalone)

Acces : /prod

Strategie de migration (Phase 2 - extraction du monolithe html.py) :
- Par defaut depuis 2m : PROD_STANDALONE=True dans config.py - sert PROD_HTML.
- PROD_STANDALONE=0 dans .env force un rollback vers le monolithe (debug).
"""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from config import (APP_VERSION, ENV_NAME, IS_STAGING, PROD_ARRIVEE_PLANNING_ROLES, PROD_STANDALONE,
                    ROLES_MACHINE_DIRECT)
from frontend.html import render_frontend_html
from services.auth_service import effective_role, get_current_user, user_has_app_access
from app.web.access_denied import access_denied_response


router = APIRouter()


# Arrivée sur le Planning de production pour les rôles qui pilotent. Côté
# navigateur, pas en redirection serveur : le serveur ne voit pas le #onglet
# des liens anciens (/prod#retour), qu'une redirection enverrait au planning.
# `replace` : le bouton Retour ne ramène pas sur /prod, qui renverrait ici.
_ARRIVEE_PLANNING = (
    '<script>if(!location.search&&!location.hash)location.replace("/planning");</script>'
)


def _build_prod_html(arrivee_planning: bool = False, machine_direct: bool = False) -> str:
    """Construit le HTML standalone /prod en injectant les variables runtime
    (APP_VERSION, ENV_NAME). Le bandeau et son sélecteur d'impersonation sont
    injectés par /static/mysifa_impersonate.js — self-contained."""
    # En v1 on ajoute la classe pour le padding-top du body (le JS la maintient
    # de son côté, mais on la pose dès le HTML pour éviter le saut visuel).
    staging_class = "has-staging-bandeau" if IS_STAGING else ""
    return (
        _PROD_HTML_TEMPLATE
        .replace("__V_LABEL__", f"v{APP_VERSION}")
        .replace("__ENV_NAME_VALUE__", ENV_NAME)
        .replace("__STAGING_BODY_CLASS__", staging_class)
        .replace("__ARRIVEE_PLANNING__", _ARRIVEE_PLANNING if arrivee_planning else "")
        # Sous-onglet Production › En direct : ROLES_MACHINE_DIRECT (config.py),
        # la même liste que celle qui garde /api/machine/direct.
        .replace("__MACHINE_DIRECT_OUVERT__", "true" if machine_direct else "false")
    )


@router.get("/prod", response_class=HTMLResponse)
def prod_page(request: Request):
    try:
        user = get_current_user(request)
    except HTTPException as e:
        if e.status_code == 401:
            return RedirectResponse(url="/?next=/prod", status_code=302)
        raise
    if not user_has_app_access(user, "prod"):
        return access_denied_response("MyProd")

    if PROD_STANDALONE:
        return HTMLResponse(
            content=_build_prod_html(effective_role(user) in PROD_ARRIVEE_PLANNING_ROLES,
                                     effective_role(user) in ROLES_MACHINE_DIRECT),
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )
    # Fallback : rendu via le monolithe html.py (comportement historique)
    return HTMLResponse(content=render_frontend_html("prod"))


# Template HTML brut, avec placeholders resolus par _build_prod_html().
# Cache-buster ?v=__V_LABEL__ sur tous les assets statiques : APP_VERSION
# change a chaque release, le browser recharge automatiquement le CSS/JS.
_PROD_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
__ARRIVEE_PLANNING__
<meta name="theme-color" content="#0a0e17">
<title>MyProd - MySifa</title>
<link rel="icon" href="/static/favicon.ico" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/static/favicon-32.png">
<link rel="apple-touch-icon" href="/static/mys_icon_180.png">
<link rel="stylesheet" href="/static/mysifa_theme.css?v=__V_LABEL__">
<link rel="stylesheet" href="/static/mysifa_user_chip.css?v=__V_LABEL__">
<!-- Sidebar commune (v3.3.0). support_widget.css est posé AVANT elle : sinon
     le composant l'ajoute en fin de <head> au premier clic sur « Contacter le
     support », et ses règles .support-btn repassent devant celles du pied. -->
<link rel="stylesheet" href="/static/support_widget.css">
<link rel="stylesheet" href="/static/mysifa_sidebar.css?v=__V_LABEL__">
<link rel="stylesheet" href="/static/motion.css?v=__V_LABEL__">
<!-- Suffixe de cache : APP_VERSION n'est jamais bumpee ici (le collaborateur
     s'en charge sur staging), or cette feuille porte desormais le style des
     intitules de section de la barre laterale. Sans suffixe, le navigateur
     ressert l'ancienne et la section s'affiche nue. -->
<link rel="stylesheet" href="/static/mysifa_myprod_shell.css?v=__V_LABEL__-pmem13-mob1-msb1">
<link rel="stylesheet" href="/static/mysifa_prod_core.css?v=__V_LABEL__-txt1-sais4-rent24-san3-sev1-opk2-ofl14-ofi1-oftbl1-etape2c1-scanl1-mstdir2-txl1-cmpa2-tz1">
<!-- Portrait telephone de MyProd > Production. Le socle mobile partage
     (prefixe .msf-) fournit les briques ; la feuille qui suit ne porte que
     ce qui appartient a MyProd (.mpm-) et quelques reprises du bureau. -->
<link rel="stylesheet" href="/static/mysifa_mobile.css?v=3">
<link rel="stylesheet" href="/static/mysifa_prod_mobile.css?v=__V_LABEL__-mpm7">
<link rel="stylesheet" href="/static/mysifa_retour_prod.css?v=__V_LABEL__-reu14">
<link rel="stylesheet" href="/static/mysifa_machine_direct.css?v=16">
<link rel="stylesheet" href="/static/mysifa_pesees.css?v=6">
<link rel="stylesheet" href="/static/mysifa_reunions.css?v=__V_LABEL__-reu19">
<link rel="stylesheet" href="/static/mysifa_print_modal.css?v=__V_LABEL__">
<script src="/static/motion.js?v=__V_LABEL__" defer></script>
<link rel="stylesheet" href="/static/mysifa_perf.css">
<script src="/static/mysifa_perf.js"></script>
</head>
<body class="__STAGING_BODY_CLASS__">
<script>window.__MYSIFA_ENV__="__ENV_NAME_VALUE__";window.__APP_VERSION__="__V_LABEL__";window.__MACHINE_DIRECT__=__MACHINE_DIRECT_OUVERT__;</script>
<div id="root">
  <div style="padding:40px;text-align:center;color:var(--text2);font-size:13px">
    Chargement...
  </div>
</div>
<script src="/static/mysifa_theme.js?v=__V_LABEL__"></script>
<script src="/static/mysifa_user_chip.js?v=__V_LABEL__"></script>
<script src="/static/mysifa_sidebar.js?v=__V_LABEL__"></script>
<script src="/static/mysifa_guides.js?v=__V_LABEL__-vl1"></script>
<!-- Historique des pesées par front : avant le Retour de prod, qui en pose les boutons. -->
<script src="/static/mysifa_pesees.js?v=7"></script>
<script src="/static/mysifa_retour_prod.js?v=__V_LABEL__-reu20"></script>
<script src="/static/mysifa_machine_suivi.js?v=3"></script>
<script src="/static/mysifa_machine_direct.js?v=15"></script>
<!-- Points de production : monte par l'onglet Reunions de MyProd. Charge
     AVANT le coeur, qui le cherche sur window au moment du rendu. -->
<script src="/static/mysifa_reunions.js?v=__V_LABEL__-reu19"></script>
<!-- Selecteur de pieces RVGI, partage avec le planning et MyExpe. Charge
     AVANT le coeur : la modale OF l'appelle des son premier rendu. -->
<script src="/static/mysifa_rvgi_picker.js?v=19"></script>
<!-- Selecteur de reference matiere MyStock : c'est lui qui remplace le
     texte libre des champs carton / mandrin / palette / adhesif / support. -->
<script src="/static/mysifa_ref_matiere.js?v=__V_LABEL__-rm3"></script>
<!-- Correction d'une bobine depuis l'onglet Tracabilite : la fenetre et
     son selecteur fournisseur, partages avec la saisie de production. -->
<script src="/static/mysifa_fournisseur_picker.js?v=1.0"></script>
<!-- Recherche d'encre a la saisie + pastille de teinte (referentiel
     Parametres > Fabrication > Impression). Autonome : aucun appel a faire. -->
<link rel="stylesheet" href="/static/mysifa_encre_picker.css?v=__V_LABEL__">
<script src="/static/mysifa_encre_picker.js?v=__V_LABEL__"></script>
<script src="/static/mysifa_bobine_edit.js?v=1.3"></script>
<!-- Export PDF des saisies par operateur et par session (appele par le core) -->
<script src="/static/mysifa_saisies_pdf.js?v=1"></script>
<!-- Export PDF du Traceur de tracabilite (appele par le core) -->
<script src="/static/mysifa_traceur_pdf.js?v=3"></script>
<!-- Panneau « Données de prod » d'un dossier (partage avec le destockage) -->
<script src="/static/mysifa_donnees_prod.js?v=22"></script>
<!-- Adresse de la page : onglet, filtres, tri et objet ouvert (url-etat.md). -->
<script src="/static/mysifa_url.js?v=4"></script>
<script src="/static/mysifa_confirm.js?v=4"></script>
<!-- Fiche rentabilite d'un dossier, devise contre reel (Pilotage de Rentabilite) -->
<link rel="stylesheet" href="/static/mysifa_rent_fiche.css?v=24">
<script src="/static/mysifa_rent_fiche.js?v=18"></script>
<!-- Rentabilite, mode Reel : repartition du prix de vente et du temps -->
<script src="/static/mysifa_rent_repartition.js?v=2"></script>
<!-- Rentabilite > Tableau de bord (nuage MB x cout horaire, causes, liste) -->
<script src="/static/mysifa_rent_tableau.js?v=20"></script>
<!-- Alerte au choix d'un devis au mauvais prix (partagee avec le Planning) -->
<link rel="stylesheet" href="/static/mysifa_devis_prix.css?v=1">
<script src="/static/mysifa_devis_prix.js?v=1"></script>
<!-- Rentabilite, devis au mauvais prix, avant mysifa_prod_core.js -->
<script src="/static/mysifa_rent_revoir.js?v=2"></script>
<!-- Rentabilite > lecture d'un devis : resultat, chaine du classeur, sensibilite -->
<script src="/static/mysifa_rent_devis.js?v=4"></script>
<!-- MyProd › Outils : parc d'outils par nature (plaques, magnetiques, cliches…) (avant le coeur : il charge les natures au demarrage) -->
<script src="/static/mysifa_prod_outils.js?v=25"></script>
<script src="/static/mysifa_prod_core.js?v=__V_LABEL__-of3-annul1-rent47-ecart3-sais4-bob5-msb1-san3-mpm3-ton1-vit5-sev1-url7-ecart4-cal1-clot7-fiche8-act1-grp1-cpt3-pes5-opk2-ofp91-rep2-gl1-cmd1-imp2-ft1-trcpdf1-fscl1-fce2-gof2-fca1-fch3-qsm3-tnt1-fnd4-gl4-enc7-ofmf2-ftb1-fcm1-ofi3-out9-aide1-ftc1-chat1-retour10-mat1-crois1-impr1-scanseul1-ongletscan1-oftbl1-scanimg2-arrondi1-prodscan2-ctl1-notes1-direct6-ofbulle0-tracol1-trcpdf2-access2-rech1-txl1-dbl2-ftr1-cmpa4-pm10"></script>
<!-- Repartir une fin de production sur plusieurs dossiers de la commande -->
<script src="/static/mysifa_repartition.js?v=2"></script>
<script src="/static/mysifa_print_modal.js?v=__V_LABEL__-lien1"></script>
<script src="/static/mysifa_impersonate.js?v=__V_LABEL__"></script>
<!-- v2.3.42 : viewer partagé du détail d'un ack d'alerte (identique à Maintenance) -->
<script src="/static/mysifa_ack_viewer.js?v=__V_LABEL__-ack6"></script>
<!-- Memoire produit : fiche par reference (partagee avec Saisieprod) -->
<script src="/static/mysifa_produit_memoire.js?v=__V_LABEL__-pmem37"></script>
<script src="/static/mysifa_cal_rappel.js?v=9"></script>
</body>
</html>"""
