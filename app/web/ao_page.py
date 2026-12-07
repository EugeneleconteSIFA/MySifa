"""MySifa — Appels d'offre (page interne /ao)."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from config import APP_VERSION, BASE_URL
from app.services.auth_service import get_current_user
from app.web.access_denied import access_denied_response
from app.web.ao_produit_form import AO_PRODUIT_FORM_CSS, AO_PRODUIT_FORM_JS

router = APIRouter()

_AO_ROLES = frozenset({"superadmin", "direction"})


@router.get("/ao", response_class=HTMLResponse)
def ao_page(request: Request):
    try:
        user = get_current_user(request)
    except HTTPException as e:
        if e.status_code == 401:
            return RedirectResponse(url="/?next=/ao", status_code=302)
        raise
    if user.get("role") not in _AO_ROLES:
        return access_denied_response("Appels d'offre")
    html = AO_HTML.replace("__V_LABEL__", f"v{APP_VERSION}")
    html = html.replace("__BASE_URL__", json.dumps(BASE_URL))
    html = html.replace("__USER_JSON__", json.dumps({
        "id": user.get("id"),
        "nom": user.get("nom"),
        "email": user.get("email"),
        "role": user.get("role"),
        "app_access": user.get("app_access"),
    }))
    return HTMLResponse(
        content=html,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


AO_HTML = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="theme-color" content="#0a0e17">
<title>Appels d'offre — MySifa</title>
<link rel="icon" type="image/png" sizes="192x192" href="/static/mys_icon_192.png">
<link rel="stylesheet" href="/static/mysifa_theme.css?v=__V_LABEL__">
<link rel="stylesheet" href="/static/mysifa_user_chip.css">
<link rel="stylesheet" href="/static/mysifa_sidebar.css?v=__V_LABEL__">
<link rel="stylesheet" href="/static/support_widget.css">
<style>
/* tokens : static/mysifa_theme.css — ici, seulement les écarts */
body.light{--muted:#64748b;--accent-bg:rgba(8,145,178,.1);}
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%;overflow:hidden}
body{font-family:'Segoe UI',system-ui,sans-serif;background:var(--bg);color:var(--text)}
.app{display:flex;height:100vh;width:100%;overflow:hidden}
.sidebar{width:220px;flex-shrink:0;background:var(--card);border-right:1px solid var(--border);padding:20px 12px;display:flex;flex-direction:column;overflow-y:auto;scrollbar-width:none}
/* Pied de sidebar : static/mysifa_sidebar.css (v3.3.0). La sidebar a ici 12px de marge
   latérale : le pied la déborde pour que son filet aille d'un bord à l'autre, comme sur MyStock. */
.sidebar>.msb-footer{margin-left:-12px;margin-right:-12px;padding-left:12px;padding-right:12px}
.sidebar::-webkit-scrollbar{width:0}
.logo{padding:0 8px;margin-bottom:24px}
.logo-brand{font-size:15px;font-weight:800}.logo-brand span{color:var(--accent)}
.logo-sub{font-size:10px;color:var(--muted);letter-spacing:1.5px;text-transform:uppercase;margin-top:2px}
.nav-btn{display:flex;align-items:center;gap:10px;width:100%;padding:10px 12px;border-radius:8px;border:none;background:transparent;color:var(--text2);font-size:13px;font-weight:500;cursor:pointer;font-family:inherit;text-align:left;margin-bottom:2px;transition:background .15s,color .15s}
.nav-btn svg{flex-shrink:0}
.nav-btn:hover,.nav-btn.active{background:var(--accent-bg);color:var(--accent)}
/* Titres de section et pied : static/mysifa_sidebar.css (v3.3.0). Le retrait
   des sous-entrées doit passer devant le padding commun de .msb-nav .nav-btn. */
.msb-nav .nav-btn.nav-btn-sub{padding-left:28px;font-size:12px}
.sidebar-nav{padding:4px 0;flex:1;min-height:0;overflow-y:auto;-webkit-overflow-scrolling:touch}
.sidebar-nav::-webkit-scrollbar{width:4px}
.sidebar-nav::-webkit-scrollbar-thumb{background:var(--border);border-radius:2px}
.main{flex:1;display:flex;flex-direction:column;min-width:0;overflow:hidden}
.mobile-topbar{display:none;align-items:center;gap:12px;padding:12px 16px;border-bottom:1px solid var(--border);background:var(--card);flex-shrink:0}
.mobile-menu-btn,.mobile-home-btn{width:40px;height:40px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text);cursor:pointer;display:flex;align-items:center;justify-content:center}
.mobile-topbar-title{font-size:15px;font-weight:700}
.mobile-topbar-sub{font-size:11px;color:var(--muted)}
.scroll-area{flex:1;overflow:auto;padding:20px 24px 32px}
.sidebar-overlay{display:none;position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:200}
body.sb-open .sidebar-overlay{display:block}
@media(max-width:900px){
  .sidebar{position:fixed;left:0;top:0;bottom:0;z-index:300;transform:translateX(-105%);transition:transform .18s ease;height:100vh}
  body.sb-open .sidebar{transform:translateX(0)}
  .mobile-topbar{display:flex}
  /* Le bandeau rouge de staging est fixe et haut de 24px : la topbar, fixe
     elle aussi, se pose dessous au lieu de passer derriere. */
  body.has-staging-bandeau .mobile-topbar{top:24px}
  body.has-staging-bandeau.has-topbar .main{padding-top:98px}
}
.page-hdr{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;margin-bottom:20px;flex-wrap:wrap}
.page-hdr h1{font-size:20px;font-weight:800}
.btn{padding:10px 18px;border-radius:10px;border:none;font-weight:700;font-size:13px;cursor:pointer;font-family:inherit;transition:filter .15s}
.btn:hover{filter:brightness(1.05)}
a.btn,a.btn:hover{text-decoration:none}
.btn-accent{background:var(--accent);color:var(--bg)}
.btn-ghost{background:transparent;border:1px solid var(--border);color:var(--text2)}
.btn-danger{background:var(--danger);color:#fff}
.btn-sm{padding:6px 12px;font-size:12px}
.btn-icon{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text2);cursor:pointer;font-family:inherit;vertical-align:middle;transition:all .15s}
.btn-icon:hover{background:var(--accent-bg);color:var(--accent);border-color:var(--accent)}
.btn-icon.btn-del-ao:hover,.btn-icon.btn-del-f:hover{background:rgba(248,113,113,.12);color:var(--danger);border-color:var(--danger)}
.ao-actions-cell{text-align:right;white-space:nowrap}
.ao-actions-cell .btn{vertical-align:middle}
.ao-params-panel{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:6px 12px;margin-left:auto;box-shadow:0 1px 2px rgba(0,0,0,.04);display:flex;flex-wrap:wrap;align-items:center;gap:6px 14px}
.ao-params-panel h3{margin:0;font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--accent)}
.ao-params-panel .app-group{display:flex;flex-direction:column;gap:2px}
.ao-params-panel .app-group .app-row{margin:0;display:flex;align-items:center;gap:6px}
.ao-params-panel .app-group .app-row label{flex:0 0 auto;font-size:11px}
.ao-params-panel .app-group .app-row input[type=number]{width:80px;flex:0 0 auto;padding:4px 8px;font-size:12px}
.ao-params-panel .app-group .app-help{margin:0;font-size:10px;line-height:1.3;font-style:italic;color:var(--muted)}
@media(max-width:820px){.ao-params-panel{margin-left:0;width:100%}}
.ao-params-panel .app-row{display:flex;align-items:center;gap:10px;margin-bottom:8px}
.ao-params-panel .app-row:last-child{margin-bottom:0}
.ao-params-panel label{flex:0 0 130px;font-size:12px;font-weight:600;color:var(--text2)}
.ao-params-panel input[type=number]{flex:1;padding:6px 10px;font-size:13px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-family:inherit}
.ao-params-panel .app-suffix{font-size:12px;color:var(--muted);min-width:20px}
.ao-params-panel .app-help{font-size:11px;color:var(--muted);line-height:1.4;margin-top:6px;font-style:italic}
.ao-list-ref-link{color:var(--accent);text-decoration:none;font-weight:700}
.ao-list-ref-link:hover{text-decoration:underline}
.filter-tabs{display:flex;gap:8px;margin-bottom:16px;flex-wrap:wrap}
.filter-tab{padding:8px 14px;border-radius:10px;border:1px solid var(--border);background:var(--card);color:var(--text2);font-size:12px;font-weight:600;cursor:pointer;font-family:inherit;box-shadow:0 1px 2px rgba(0,0,0,.04)}
.filter-tab.active{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
.data-table{width:100%;border-collapse:collapse;font-size:13px}
.data-table th,.data-table td{padding:12px 10px;border-bottom:1px solid var(--border);text-align:left}
.data-table th{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);font-weight:600}
.badge{display:inline-block;padding:3px 10px;border-radius:999px;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.3px}
.badge-muted{background:rgba(148,163,184,.15);color:var(--muted)}
.badge-warn{background:rgba(251,191,36,.15);color:var(--warn)}
.badge-success{background:rgba(52,211,153,.15);color:var(--success)}
.eng-chip{display:inline-block;font-size:11px;font-weight:600;padding:2px 7px;border-radius:6px;white-space:nowrap;line-height:1.5}
.eng-on{background:rgba(52,211,153,.15);color:var(--success)}
.eng-strong{background:color-mix(in srgb,var(--accent,#22d3ee) 15%,transparent);color:var(--accent)}
.eng-doubt{background:rgba(251,191,36,.15);color:var(--warn)}
.eng-off{background:rgba(148,163,184,.12);color:var(--muted)}
.eng-when{font-size:10px;color:var(--muted);margin-top:3px}
.tl{display:flex;flex-direction:column;gap:0}
.tl-row{display:flex;gap:10px;padding:9px 0;border-bottom:1px solid var(--border)}
.tl-row:last-child{border-bottom:none}
.tl-dot{width:8px;height:8px;border-radius:50%;background:var(--accent);margin-top:5px;flex-shrink:0}
.tl-doubt .tl-dot{background:var(--muted)}
.tl-doubt .tl-lib{color:var(--muted)}
.tl-lib{font-size:13px;font-weight:600;color:var(--text)}
.tl-meta{font-size:11px;color:var(--muted);margin-top:2px}
.tl-motif{font-size:11px;color:var(--warn);margin-top:3px}
.tl-motif-ok{color:var(--muted)}
.tl-note{margin-top:14px;padding-top:12px;border-top:1px solid var(--border);font-size:11px;color:var(--muted);line-height:1.6}
.empty-state{padding:48px 24px;text-align:center;color:var(--muted)}
.empty-state strong{display:block;color:var(--text2);font-size:15px;margin-bottom:8px}
.detail-tabs{display:flex;gap:8px;margin:16px 0;flex-wrap:wrap;align-items:center}
.detail-tab{padding:8px 14px;border-radius:10px;border:1px solid var(--border);background:var(--card);color:var(--text2);font-size:12px;font-weight:600;cursor:pointer;font-family:inherit;box-shadow:0 1px 2px rgba(0,0,0,.04)}
.detail-tab.active{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
.card{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:20px;margin-bottom:16px}
.breadcrumb{font-size:12px;color:var(--muted);margin-bottom:12px}
.breadcrumb a{color:var(--accent);cursor:pointer;text-decoration:none}
.detail-hdr{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin-bottom:8px}
.detail-hdr h2{font-size:18px;font-weight:800}
.detail-hdr .nav-pager{margin-left:auto;display:flex;align-items:center;gap:4px;font-size:12px;color:var(--muted);background:var(--card);border:1px solid var(--border);border-radius:10px;padding:3px 4px;box-shadow:0 1px 2px rgba(0,0,0,.03)}
.detail-hdr .nav-pager .nav-pos{padding:0 10px;font-weight:700;color:var(--text);white-space:nowrap;font-size:13px}
.nav-pager .btn-icon{width:30px;height:30px;border-radius:8px;color:var(--text2);transition:background .15s,color .15s}
.nav-pager .btn-icon:hover{background:var(--accent-bg);color:var(--accent)}
.nav-pager .btn-icon[disabled]{opacity:.35;cursor:not-allowed;pointer-events:none}
.detail-meta{font-size:13px;color:var(--text2);line-height:1.6}
.detail-actions{display:flex;gap:10px;flex-wrap:wrap;margin:16px 0}
input,select,textarea{width:100%;background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:12px 16px;color:var(--text);font-size:14px;font-family:inherit}
input:focus,select:focus,textarea:focus{border-color:var(--accent);outline:none;box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)}
label{display:block;font-size:12px;font-weight:600;color:var(--text2);margin-bottom:6px;text-transform:uppercase;letter-spacing:.5px}
.field{margin-bottom:14px}
.form-row{display:grid;grid-template-columns:1fr 1fr;gap:12px}
@media(max-width:600px){.form-row{grid-template-columns:1fr}}
.modal-overlay{position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:500;display:flex;align-items:center;justify-content:center;padding:20px}
.modal{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:24px;max-width:480px;width:100%;max-height:90vh;overflow:auto}
.modal h3{font-size:16px;font-weight:700;margin-bottom:16px}
.modal.modal-wide{max-width:560px}
.modal-actions{display:flex;gap:10px;justify-content:flex-end;margin-top:20px}
.comp-table{width:100%;border-collapse:collapse;font-size:12px}
.comp-table th,.comp-table td{padding:10px 8px;border:1px solid var(--border);text-align:center;vertical-align:middle}
.comp-table th{background:var(--bg);font-size:10px;text-transform:uppercase;color:var(--muted);white-space:nowrap}
.comp-table td.ref{text-align:left;font-weight:600}
.comp-table td.txt-left{text-align:left}
.comp-cell-best{background:var(--accent-bg);color:var(--accent);font-weight:700}
.comp-table input[type=number],.comp-table select{font-size:12px;padding:6px 8px;min-width:0}
.comp-table .inp-coef,.comp-table .inp-marge{width:60px;max-width:60px;text-align:right;padding:6px 6px}
.comp-table .inp-dev-devis,.comp-table .inp-devise-fourni{max-width:74px}
.comp-table th.comp-th-coef,.comp-table td.comp-td-coef,.comp-table th.comp-th-marge,.comp-table td.comp-td-marge{min-width:60px;width:60px}
/* Colonnes volontairement étroites (demande UX) */
.comp-table th.comp-col-etiqbob,.comp-table td.comp-col-etiqbob{width:58px;min-width:52px}
.comp-table th.comp-col-uquot,.comp-table td.comp-col-uquot{width:96px;min-width:90px}
.comp-table .inp-unite-quot{max-width:none;min-width:84px;font-size:11px;padding:4px 4px}
/* Barre de scroll horizontale TOUJOURS visible (l'utilisateur doit voir qu'il
   peut défiler). overflow-x:scroll force la piste ; le style ::-webkit force
   l'affichage même sur macOS (overlay scrollbars masquées par défaut). */
.comp-scroll{overflow-x:scroll;overflow-y:visible;padding-bottom:2px}
.comp-scroll::-webkit-scrollbar{height:12px;-webkit-appearance:none}
.comp-scroll::-webkit-scrollbar-track{background:var(--bg);border-radius:6px}
.comp-scroll::-webkit-scrollbar-thumb{background:var(--muted);border-radius:6px;border:2px solid var(--bg)}
.comp-scroll::-webkit-scrollbar-thumb:hover{background:var(--accent)}
.comp-scroll{scrollbar-width:thin;scrollbar-color:var(--muted) var(--bg)}
.comp-scroll{cursor:grab}
.comp-scroll.is-dragging{cursor:grabbing;user-select:none}
.comp-scroll input,.comp-scroll select,.comp-scroll button{cursor:auto}
.comp-scroll button,.comp-scroll .btn-fiche-alerte{cursor:pointer}
.comp-condi-label{font-size:11px;font-weight:600;color:var(--text2);white-space:nowrap}
/* Colonnes Frontal / Adhésif / Fournisseur : compactes mais lisibles, texte sur
   2-3 lignes (pas 5-6). On coupe seulement les mots vraiment trop longs. */
.comp-table th.comp-col-fa,.comp-table td.comp-col-fa{width:118px;min-width:100px;max-width:140px;white-space:normal;overflow-wrap:break-word;line-height:1.3}
.comp-table th.comp-col-fourn,.comp-table td.comp-col-fourn{width:120px;min-width:100px;max-width:150px;white-space:normal;overflow-wrap:break-word;line-height:1.3}
/* Colonne Marge brute : étroite, valeur + dernier prix de vente empilés */
.comp-table th.comp-col-margeb,.comp-table td.comp-col-margeb{width:80px;min-width:72px;max-width:86px;white-space:normal;word-break:break-word}
.ao-hdr-btn{background:var(--card);border:1px solid var(--border);color:var(--text);transition:background .15s,border-color .15s}
.ao-hdr-btn:hover{background:var(--bg);border-color:var(--accent);color:var(--accent)}
.prod-ref-link,.ao-ligne-ref-link{color:var(--accent);text-decoration:none;font-weight:600;border-bottom:1px dashed transparent;transition:border-color .15s}
.prod-ref-link:hover,.ao-ligne-ref-link:hover{border-bottom-color:var(--accent)}
input[type=file]{background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:0;font-family:inherit;color:var(--text2);cursor:pointer;font-size:13px;overflow:hidden;max-width:100%}
input[type=file]::file-selector-button{background:var(--accent-bg);color:var(--accent);border:0;border-right:1px solid var(--border);padding:10px 16px;font-weight:600;font-size:13px;font-family:inherit;cursor:pointer;margin-right:12px;transition:background .15s,color .15s}
input[type=file]::file-selector-button:hover{background:var(--accent);color:var(--card)}
/* Boutons carte fournisseur : contraste net (fond var(--card) qui contraste avec le fond var(--bg) de la carte) */
.fourni-card{background:var(--bg);border:1px solid var(--border);border-radius:12px;padding:12px 14px;margin-bottom:10px}
.fourni-card .btn-ghost.btn-sm{background:var(--card);border:1px solid var(--border);color:var(--text);box-shadow:0 1px 2px rgba(0,0,0,.04);transition:background .15s,border-color .15s,color .15s,box-shadow .15s}
.fourni-card .btn-ghost.btn-sm:hover{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
.fourni-card .btn-add-contact{background:var(--accent-bg)!important;border-color:var(--accent)!important;color:var(--accent)!important;font-weight:700}
.fourni-card .btn-add-contact:hover{background:var(--accent)!important;color:var(--card)!important}
.fourni-card .btn-del-fourni:hover{background:rgba(248,113,113,.12)!important;border-color:var(--danger)!important;color:var(--danger)!important}
.ao-series-toggle{padding:3px 6px;color:var(--accent);background:var(--accent-bg);border:1px solid var(--accent-bg);border-radius:6px;vertical-align:middle;cursor:pointer;transition:background .15s,border-color .15s,transform .1s}
.ao-series-toggle:hover{background:var(--accent);color:var(--card);border-color:var(--accent);transform:translateY(-1px)}
.ao-series-toggle:active{transform:translateY(0)}
.ao-series-badge{display:inline-block;font-size:10px;padding:1px 6px;border-radius:999px;background:var(--accent-bg);color:var(--accent);font-weight:600;margin-left:6px}
.ao-series-badge.warn{background:rgba(251,191,36,.15);color:var(--warn,#a16207)}
/* Ligne d'AO dont la référence ne correspond à aucun produit du catalogue. */
.ao-orphan-badge{display:inline-flex;align-items:center;gap:3px;font-size:10px;padding:1px 6px;
border-radius:999px;background:rgba(220,38,38,.13);color:var(--danger,#dc2626);font-weight:700;
margin-left:6px;cursor:help;vertical-align:middle}
.ao-lignes-table tr.ao-ligne-orpheline > td{background:rgba(220,38,38,.045)}
.ao-lignes-table tr.ao-serie-sub td{background:var(--bg);border-top:1px dashed var(--border);font-size:12px;padding:6px 8px}
.ao-lignes-table tr.ao-serie-sub td:first-child{border-top:none;background:transparent}
.comp-table tr.comp-serie-sub td{background:var(--bg);font-size:11px;padding:6px 8px;color:var(--text2)}
.comp-table tr.comp-serie-sub td.serie-label{text-align:left;padding-left:24px}
.comp-table tr.comp-total-serie td{background:var(--accent-bg);font-weight:700;color:var(--accent)}
/* Comparatif : un bloc par produit, separe du suivant par une bande vide ;
   les cinq dernieres colonnes (cote SIFA, vente) sont teintees et ouvertes
   par une bordure epaisse pour ne pas les confondre avec l'achat. */
.comp-table tr.comp-head-grp th{font-size:10px;letter-spacing:.05em;padding:6px 8px;color:var(--text2)}
.comp-table th.comp-grp-sifa,.comp-table th.comp-sifa{background:var(--accent-bg);color:var(--accent)}
.comp-table th.comp-sifa-start,.comp-table tr.comp-offre td:nth-last-child(5){border-left:3px solid var(--accent)}
.comp-table tr.comp-offre td:nth-last-child(-n+5){background:color-mix(in srgb,var(--accent-bg) 50%,transparent)}
.comp-table tr.comp-offre td.comp-cell-best{background:var(--accent-bg)}
.comp-table td.comp-prod{vertical-align:top;background:var(--card)}
.comp-table tr.comp-grp-sep td{height:14px;padding:0;background:var(--bg);border-left:0;border-right:0}
.msg-list{display:flex;flex-direction:column;gap:10px;max-height:360px;overflow-y:auto;margin-bottom:16px}
.bubble{max-width:85%;padding:12px 14px;border-radius:12px;font-size:13px;line-height:1.5}
.bubble.interne{align-self:flex-end;margin-left:auto;background:var(--accent-bg);border:1px solid var(--accent)}
.bubble.fournisseur{align-self:flex-start;background:var(--card);border:1px solid var(--border)}
.bubble .meta{font-size:11px;color:var(--muted);margin-bottom:4px}
/* Le coin bas-droit est occupe par les FAB (guides, chat, IA) qui montent
   jusqu'a z-index 19990 : la note doit passer au-dessus, et son fond doit
   etre OPAQUE — les variantes teintees en rgba laissaient transparaitre les
   boutons, ce qui donnait l'impression d'une note passee dessous. */
#toast{position:fixed;bottom:max(20px,env(safe-area-inset-bottom,0px));right:max(20px,env(safe-area-inset-right,0px));padding:12px 18px;border-radius:10px;font-size:13px;font-weight:600;z-index:99990;display:none;max-width:min(420px,calc(100vw - 32px));box-shadow:0 8px 32px rgba(0,0,0,.45);pointer-events:none;background:var(--card)}
#toast.show{display:block;pointer-events:auto}
#toast.success{background:var(--success);color:var(--bg)}
#toast.danger{background:var(--danger);color:#fff}
#toast.info{background:color-mix(in srgb,var(--accent) 14%,var(--card));color:var(--accent);border:1px solid var(--accent)}
#toast.warn{background:color-mix(in srgb,var(--warn) 20%,var(--card));color:var(--warn);border:1px solid var(--warn)}
.prod-list-table .prod-ref-cell{font-family:ui-monospace,monospace;font-size:14px;font-weight:700;color:var(--text)}
.prod-list-table .prod-info-cell{font-size:12px;color:var(--text2);line-height:1.5}
.prod-list-table .prod-info-cell strong{color:var(--text);font-weight:700}
.prod-list-table .prod-actions-cell{text-align:right;white-space:nowrap}
""" + AO_PRODUIT_FORM_CSS + r"""
/* ══════════════════════════════════════════════════════════════════
   Portrait telephone — MyAO (21 septembre 2026)

   Les composants viennent du socle partage (static/mysifa_mobile.css,
   prefixe .msf-), charge dans le <head> de cette page. Ici, seulement ce
   qui appartient a MyAO : la mise en page des cartes et les ecrans de
   saisie ramenes a une colonne.

   Le conteneur de defilement est .scroll-area et la topbar mobile de cette
   page est dans le flux : les elements collants se calent donc a 0.
   ══════════════════════════════════════════════════════════════════ */

/* Carte d'un appel d'offres dans la liste */
.ao-carte-lignes{margin-top:2px}
.ao-carte-ligne{display:flex;gap:8px;align-items:baseline;margin-top:5px}
.ao-carte-ligne .ao-carte-ref{flex:1;min-width:0;font-size:12.5px;color:var(--text2);line-height:1.4}
.ao-carte-ligne .ao-carte-qte{font-size:12.5px;font-weight:700;white-space:nowrap;
  font-family:ui-monospace,monospace;font-variant-numeric:tabular-nums}
.ao-carte-av{display:flex;align-items:center;gap:9px;margin-top:10px}
.ao-carte-av .msf-gauge{flex:1;width:auto}
.ao-carte-av .msf-gauge i.complet{background:var(--success)}
.ao-carte-reponses{font-size:11.5px;font-weight:700;color:var(--muted);white-space:nowrap}
.ao-carte-reponses.complet{color:var(--success)}
.ao-carte-echeance.tard{color:var(--warn);font-weight:700}
.ao-carte-act{display:flex;gap:8px;margin-top:11px;justify-content:flex-end;flex-wrap:wrap}
.ao-carte-act .btn{min-height:40px;display:inline-flex;align-items:center}
.ao-carte-act .btn-icon{width:40px;height:40px}

/* En-tete compact d'un appel d'offres en portrait */
.ao-det-m{padding:2px 0 10px}
.ao-det-m-titre{font-size:14px;font-weight:700;line-height:1.45;margin-bottom:8px}
.ao-det-m-chips{display:flex;flex-wrap:wrap;gap:6px}
.ao-det-m-resp{font-size:11.5px;color:var(--muted);margin-top:7px}
.ao-det-m-pager{margin-top:9px;display:flex;justify-content:flex-end}

/* Devises melangees dans un comparatif : le classement ne veut plus rien dire */
.ao-comp-alerte{
  display:flex;gap:7px;align-items:flex-start;margin:0 0 10px;padding:9px 11px;
  border-radius:10px;font-size:11.5px;line-height:1.5;
  background:color-mix(in srgb,var(--warn) 14%,transparent);
  border:1px solid color-mix(in srgb,var(--warn) 45%,transparent);color:var(--warn);
}
.ao-comp-alerte svg{flex:0 0 auto;margin-top:1px}

/* Carte d'un produit du catalogue */
.prod-carte{padding:0}
.prod-carte-tete{
  display:block;width:100%;text-align:left;background:none;border:0;
  padding:12px 13px 2px;color:inherit;font:inherit;cursor:pointer;
}
.prod-carte-tete .msf-card-title{color:var(--accent);white-space:normal;line-height:1.35}
.prod-carte-tete .msf-kv dd{font-weight:600;font-size:12.5px;text-align:right}
.prod-carte-act{display:flex;gap:7px;align-items:center;padding:10px 13px 12px}
.prod-carte-act .btn{flex:1;min-height:42px}
.prod-carte-act .btn-icon{width:42px;height:42px;flex:0 0 42px}

/* Carte d'une ligne produit */
.ao-lcarte-titre{font-size:13.5px;font-weight:700;line-height:1.45;margin:2px 0 10px}
.ao-lcarte-act{display:flex;gap:8px;margin-top:11px}
.ao-lcarte-act .btn{flex:1;min-height:44px}
.ao-lcarte-series{margin-top:10px;padding-top:10px;border-top:1px dashed var(--border)}
.ao-lcarte-serie{display:flex;gap:8px;align-items:baseline;padding:6px 0;font-size:12.5px}
.ao-lcarte-serie b{flex:1;min-width:0}

/* Carte d'un fournisseur invite */
.ao-fcarte-eng{display:flex;flex-wrap:wrap;gap:5px;margin-top:9px}
.ao-fcarte-act{display:flex;gap:7px;margin-top:11px;align-items:center}
.ao-fcarte-act .btn{flex:1;min-height:44px}
.ao-fcarte-act .btn-icon{width:44px;height:44px;flex:0 0 44px}

/* Comparateur en cartes : le contexte de la ligne, puis les offres classees */
.ao-comp-ligne{margin:0 0 12px;border-color:var(--accent)}
.ao-comp-ligne .ao-comp-ligne-ref{font-size:13px;font-weight:700;line-height:1.45}
.ao-comp-vide{margin-bottom:14px}
.ao-offre-act{display:flex;gap:8px;margin-top:11px}
.ao-offre-act .btn{flex:1;min-height:44px}
.ao-offre-reglage{display:flex;align-items:center;gap:8px;padding:7px 0;
  border-bottom:1px solid var(--border);font-size:12.5px}
.ao-offre-reglage:last-child{border-bottom:0}
.ao-offre-reglage label{flex:1;min-width:0;margin:0;font-size:12px;font-weight:600;
  color:var(--muted);text-transform:none;letter-spacing:0}
.ao-offre-reglage input,.ao-offre-reglage select{
  width:auto;max-width:120px;min-height:40px;padding:8px 10px;font-size:15px;text-align:right}
.ao-offre-serie{font-size:11.5px;color:var(--muted);line-height:1.5;
  padding:6px 0;border-top:1px dashed var(--border)}

@media(max-width:700px){
  /* La page respire moins : sur 390 px, 24 px de marge de chaque cote
     mangent un huitieme de la largeur utile. */
  .scroll-area{padding:10px 12px 24px}
  .page-hdr{margin-bottom:10px;gap:10px}
  .page-hdr h1{font-size:18px}
  .page-hdr .btn{width:100%;min-height:44px}

  /* Filtres de liste et onglets de detail : defilants, jamais a la ligne.
     Cinq onglets plus deux compteurs ne tiennent pas sur 390 px. */
  .filter-tabs,.detail-tabs{
    flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;
    gap:6px;margin:10px 0 12px;padding-bottom:2px;
  }
  .filter-tabs::-webkit-scrollbar,.detail-tabs::-webkit-scrollbar{display:none}
  .filter-tab,.detail-tab{flex:0 0 auto;min-height:40px;white-space:nowrap}
  .detail-tabs{position:sticky;top:0;z-index:18;background:var(--bg);padding-top:8px}

  /* En-tete de detail compact : la reference est deja dans la topbar. */
  .breadcrumb{display:none}
  .detail-hdr{gap:8px;margin-bottom:6px}
  .detail-hdr h2{font-size:17px}
  .detail-hdr .nav-pager{margin-left:auto}
  .detail-meta{font-size:12px}
  /* Deux boutons secondaires par ligne, l'action principale seule et pleine
     largeur : « Clôturer l'AO » n'a pas a occuper un ecran a lui tout seul,
     mais il doit rester le seul bouton plein. */
  .detail-actions{gap:8px;margin:12px 0}
  .detail-actions .btn{flex:1 1 calc(50% - 4px);min-height:42px;justify-content:center;
    display:inline-flex;align-items:center;gap:6px;font-size:12.5px}
  .detail-actions .btn-accent{flex:1 1 100%;min-height:46px;font-size:13.5px}

  /* Parametres de l'AO : sous les onglets, pleine largeur, champs a la
     taille du pouce. Ils ne sont consultes qu'a la marge — ils ferment la
     liste des onglets plutot que de la couper en deux. */
  .ao-params-m{margin:0 0 12px;border:1px solid var(--border);border-radius:10px;
    background:var(--card);overflow:hidden}
  .ao-params-m>summary{
    display:flex;align-items:center;gap:8px;min-height:44px;padding:0 12px;
    font-size:12.5px;font-weight:700;color:var(--text2);cursor:pointer;list-style:none}
  .ao-params-m>summary::-webkit-details-marker{display:none}
  .ao-params-m[open]>summary{border-bottom:1px solid var(--border)}
  .ao-params-panel{width:100%;margin:0;padding:10px 12px;border:0;border-radius:0;
    box-shadow:none;background:transparent;
    flex-direction:column;align-items:stretch;gap:10px}
  .ao-params-panel .app-group .app-row{gap:10px}
  .ao-params-panel .app-group .app-row label{flex:1;font-size:12px}
  .ao-params-panel .app-group .app-row input[type=number]{
    width:110px;min-height:44px;font-size:16px;text-align:right}

  /* Formulaires et modales : une colonne, cibles a 44 px, plein ecran. */
  .form-row{grid-template-columns:1fr}
  input,select,textarea{font-size:16px;min-height:46px}
  textarea{min-height:88px}
  .modal-overlay{padding:0;align-items:flex-end}
  .modal{max-width:none;width:100%;max-height:92dvh;border-radius:16px 16px 0 0;padding:18px 16px}
  .modal.modal-wide{max-width:none}
  .modal-actions{flex-direction:column-reverse;gap:8px}
  .modal-actions .btn{width:100%;min-height:46px}
  .card{padding:14px 13px;margin-bottom:12px}

  /* Les tableaux qui restent (timeline, historiques) defilent plutot que de
     compresser leurs colonnes a l'illisible. */
  .data-table{font-size:12px}
  .data-table th,.data-table td{padding:9px 7px}
}

</style>
<link rel="stylesheet" href="/static/mysifa_mobile.css?v=3">
<link rel="stylesheet" href="/static/mysifa_perf.css">
<script src="/static/mysifa_perf.js"></script>
</head>
<body class="has-topbar">
<div class="app" id="root"></div>
<div id="mroot"></div>
<div id="toast"></div>
<script src="/static/mysifa_theme.js"></script>
<script src="/static/mysifa_user_chip.js"></script>
<script src="/static/mysifa_sidebar.js?v=__V_LABEL__"></script>
<script src="/static/support_widget.js"></script>
<!-- Recherche d'encre a la saisie + pastille de teinte (referentiel
     Parametres > Fabrication > Impression). Autonome : aucun appel a faire. -->
<link rel="stylesheet" href="/static/mysifa_encre_picker.css?v=__V_LABEL__">
<script src="/static/mysifa_encre_picker.js?v=__V_LABEL__"></script>
<link rel="stylesheet" href="/static/mysifa_dock.css?v=3">
<link rel="stylesheet" href="/static/mysifa_postit.css?v=12">
<link rel="stylesheet" href="/static/mysifa_cmdk.css">
<link rel="stylesheet" href="/static/mysifa_ai_chat.css?v=7">
<script>window.__MYSIFA_APP__='ao';</script>
<script src="/static/mysifa_dock.js?v=5"></script>
<script src="/static/mysifa_postit.js?v=16"></script>
<script src="/static/mysifa_cmdk.js?v=3"></script>
<script src="/static/mysifa_ai_chat.js?v=5"></script>
<script src="/static/chat_mentions.js?v=2"></script>
<script src="/static/chat_widget.js?v=24"></script>
<script src="/static/chat_widget_v2.js?v=12"></script>
<script src="/static/mysifa_cal_rappel.js?v=9"></script>
<!-- Adresse de la page : section, AO ouvert, onglet, produit, fenêtre (url-etat.md). -->
<script src="/static/mysifa_url.js?v=4"></script>
<script src="/static/ao_url.js?v=3"></script>
<!-- Section Prospects : carte du monde maison + module (état propre). -->
<link rel="stylesheet" href="/static/mysifa_ao_prospects.css?v=7">
<script src="/static/mysifa_carte_monde.js?v=3"></script>
<script src="/static/mysifa_ao_prospects.js?v=7"></script>
<script src="/static/mysifa_ao_prospects_fenetres.js?v=5"></script>
<script src="/static/mysifa_ao_prospects_fiche.js?v=3"></script>
<script src="/static/mysifa_ao_prospects_vues.js?v=3"></script>
<script>
const BASE_URL = __BASE_URL__;
const S = {
  section: 'ao',
  view: 'list',
  tab: 'comparaison',
  aos: [],
  filtre: 'tous',
  ao: null,
  detail: null,
  comparaison: null,
  messages: [],
  messages_fourni: null,
  polling: null,
  sidebarOpen: false,
  user: __USER_JSON__,
  modal: null,
  modalData: {},
  carnet: [],
  carnetClients: [],
  produits: [],
  produitsSearch: '',
  produitView: 'list',
  produitForm: null,
  matieres: {},
  nonLus: {},
  openSeriesLignes: new Set(),
  fournisseurs: [],
  fournisseursSearch: '',
  openFourniIds: new Set()
};

const ROLE_LABELS = {direction:'Direction',administration:'Administration',commercial:'Commercial',superadmin:'Super admin'};

function escHtml(s) {
  const d = document.createElement('div');
  d.textContent = s == null ? '' : String(s);
  return d.innerHTML;
}
function escAttr(s) { return escHtml(s).replace(/"/g, '&quot;'); }

function icon(name, size) {
  size = size || 16;
  const p = {
    clipboard: '<path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><rect x="8" y="2" width="8" height="4" rx="1"/>',
    wrench: '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    package: '<line x1="16.5" y1="9.4" x2="7.5" y2="4.21"/><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/>',
    calculator: '<rect x="6" y="2.5" width="12" height="19" rx="2"/><line x1="8" y1="7" x2="16" y2="7"/>',
    truck: '<path d="M3 7h11v10H3z"/><path d="M14 10h4l3 3v4h-7z"/><circle cx="7.5" cy="17" r="2"/><circle cx="17.5" cy="17" r="2"/>',
    users: '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>',
    'file-text': '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/>',
    'download': '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
    edit: '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    menu: '<line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="18" x2="21" y2="18"/>',
    home: '<path d="M3 10.5L12 3l9 7.5"/><path d="M5 10v11h14V10"/>',
    'log-out': '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>',
    sun: '<circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>',
    moon: '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    plus: '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>',
    'arrow-left': '<line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/>',
    'arrow-right': '<line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/>',
    mail: '<path d="M4 6h16v12H4z"/><path d="M4 7l8 6 8-6"/>',
    calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="3" y1="10" x2="21" y2="10"/>',
    grid: '<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/>',
    user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    'building-2': '<path d="M6 22V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18Z"/><path d="M6 12H4a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h2"/><path d="M18 9h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-2"/><path d="M10 6h4"/><path d="M10 10h4"/><path d="M10 14h4"/><path d="M10 18h4"/>',
    'chevron-right': '<polyline points="9 18 15 12 9 6"/>',
    'chevron-down': '<polyline points="6 9 12 15 18 9"/>',
    'corner-down-right': '<polyline points="15 10 20 15 15 20"/><path d="M4 4v7a4 4 0 0 0 4 4h12"/>',
    'alert-triangle': '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    activity: '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    'message-square': '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    check: '<polyline points="20 6 9 17 4 12"/>',
    star: '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    globe: '<circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
    tag: '<path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/>'
  };
  return '<svg width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="flex-shrink:0">'+(p[name]||'')+'</svg>';
}

function showToast(msg, type) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.className = 'show ' + (type || 'info');
  clearTimeout(showToast._tm);
  showToast._tm = setTimeout(() => { t.className = ''; }, 3500);
}

async function api(path, options) {
  const r = await fetch(path, { credentials: 'include', ...options });
  if (!r.ok) {
    let d = 'Erreur ' + r.status;
    try { const j = await r.json(); d = j.detail || d; } catch(e) {}
    const err = new Error(typeof d === 'string' ? d : JSON.stringify(d));
    err.status = r.status;
    throw err;
  }
  if (r.status === 204) return null;
  return r.json();
}

function redirectToLogin() {
  location.href = '/?next=/ao';
}

function statutBadge(s) {
  const m = {brouillon:['badge-muted','Brouillon'],envoyee:['badge-warn','Envoyée'],cloturee:['badge-success','Clôturée']};
  const x = m[s] || ['badge-muted', s || ''];
  return '<span class="badge '+x[0]+'">'+escHtml(x[1])+'</span>';
}
function fourniBadge(s) {
  const m = {invite:['badge-muted','Invité'],ouvert:['badge-warn','Ouvert'],repondu:['badge-success','Répondu'],decline:['badge-muted','Décliné']};
  const x = m[s] || ['badge-muted', s || ''];
  return '<span class="badge '+x[0]+'">'+escHtml(x[1])+'</span>';
}
function formatEur(n) {
  if (n == null || isNaN(n)) return '—';
  return Number(n).toLocaleString('fr-FR', {minimumFractionDigits:2, maximumFractionDigits:2}) + ' €';
}
function formatMoney(n, devise) {
  if (n == null || isNaN(n)) return '—';
  const d = (devise || 'EUR').toUpperCase();
  const sym = d === 'USD' ? '$' : '€';
  return Number(n).toLocaleString('fr-FR', {minimumFractionDigits:2, maximumFractionDigits:4}) + ' ' + sym;
}
function formatUniteQuot(u) {
  const m = {mille: 'Au mille', bobine: 'Par bobine'};
  return m[(u || '').toLowerCase()] || (u || '—');
}
function formatInt(n) {
  if (n == null || n === '' || isNaN(n)) return '—';
  return Number(n).toLocaleString('fr-FR', {maximumFractionDigits:0});
}

function buildAoSidebarNavStructure() {
  const sec = S.section;
  return [
    {kind:'btn', section:'ao', icon:'clipboard', label:'Appel d\'offre'},
    {kind:'btn', section:'produits', icon:'package', label:'Produits'},
    {kind:'btn', section:'fournisseurs', icon:'users', label:'Fournisseurs'},
    {kind:'btn', section:'prospects', icon:'globe', label:'Prospects'},
  ].map(n => (n.kind === 'btn' ? {...n, active: sec === n.section} : n));
}

function aoMobileTitle() {
  const m = {
    ao: S.view === 'detail' && S.ao ? [S.ao.reference, 'Appel d\'offre'] : ['Appels d\'offres', 'Appel d\'offre'],
    produits: ['Produits', 'Référentiel'],
    fournisseurs: ['Fournisseurs', 'Référentiel'],
    prospects: ['Prospects', 'Fournisseurs à démarcher'],
  };
  const x = m[S.section] || ['MyAO', 'Appels d\'offres'];
  return {title: x[0], sub: x[1]};
}

function goToAoSection(section) {
  if (S.section === section) { closeSidebar(); return; }
  if (S.polling) { clearInterval(S.polling); S.polling = null; }
  S.section = section;
  if (section !== 'produits') {
    S.produitView = 'list';
    S.produitForm = null;
  }
  if (section !== 'ao') {
    S.view = 'list';
    S.ao = null;
    S.detail = null;
  }
  if (section === 'fournisseurs') {
    loadFournisseurs().then(() => render()).catch(() => render());
  }
  closeSidebar();
  render();
}

async function loadFournisseurs() {
  try {
    S.fournisseurs = await api('/api/ao/picker/fournisseurs-with-contacts');
  } catch(e) {
    S.fournisseurs = [];
    showToast('Erreur chargement fournisseurs.', 'danger');
  }
}

// Ouvre la fiche produit à partir d'une référence, depuis n'importe quelle
// section. Si returnCtx est fourni, on note le contexte pour proposer un
// retour à l'AO source depuis le bouton "Retour catalogue" (closeProduitForm).
async function openProduitByRef(ref, returnCtx) {
  const key = String(ref || '').trim().toLowerCase();
  if (!key) return;
  // S'assurer que S.produits est chargé
  if (!S.produits || S.produits.length === 0) {
    try { await loadProduits(); } catch(e) { /* ignoré */ }
  }
  const p = (S.produits || []).find(x => String(x.ref || '').trim().toLowerCase() === key);
  if (!p) {
    showToast('Fiche produit introuvable pour la référence « ' + ref + ' ».', 'danger');
    return;
  }
  if (returnCtx) {
    S._returnFromProduit = returnCtx;
  } else {
    S._returnFromProduit = null;
  }
  S.section = 'produits';
  await openProduitForm(p);
}

function openSupport() {
  if (window.MySifaSupport && typeof window.MySifaSupport.open === 'function') {
    window.MySifaSupport.open({
      user: S.user,
      page: 'MyAO',
      notify: (m, t) => showToast(m, t === 'error' ? 'danger' : (t || 'info')),
      api
    });
  } else {
    showToast('Support indisponible.', 'danger');
  }
}

function renderAoSidebarNavHtml() {
  let html = '';
  buildAoSidebarNavStructure().forEach(n => {
    if (n.kind === 'sep') {
      html += '<div class="nav-section-label msb-section"><span>'+escHtml(n.label)+'</span></div>';
      return;
    }
    const cls = 'nav-btn'+(n.sub?' nav-btn-sub':'')+(n.active?' active':'');
    html += '<button type="button" class="'+cls+'" data-section="'+escAttr(n.section)+'">'+icon(n.icon,16)+'<span>'+escHtml(n.label)+'</span></button>';
  });
  return html;
}

function renderSectionPlaceholder(title, hint) {
  return '<div class="page-hdr"><h1>'+escHtml(title)+'</h1></div>'+
    '<div class="card empty-state"><strong>'+escHtml(title)+'</strong>'+escHtml(hint)+'</div>';
}

function langueBadge(l) {
  const lang = (l === 'en') ? 'en' : 'fr';
  const lbl = lang === 'en' ? 'EN' : 'FR';
  return '<span style="display:inline-block;padding:2px 8px;border-radius:6px;background:var(--accent-bg);color:var(--accent);font-size:11px;font-weight:700;letter-spacing:.5px">'+lbl+'</span>';
}

function renderCarnet() {
  const list = S.carnet || [];
  let rows = '';
  list.forEach(c => {
    rows += '<tr><td>'+escHtml(c.societe||'—')+'</td><td>'+escHtml(c.nom)+'</td><td>'+escHtml(c.email||'—')+'</td><td>'+escHtml(c.adresse||'—')+'</td><td>'+langueBadge(c.langue)+'</td><td>'+
      '<button class="btn btn-ghost btn-sm btn-edit-carnet" data-id="'+c.id+'">Modifier</button> '+
      '<button class="btn btn-ghost btn-sm btn-del-carnet" data-id="'+c.id+'">Supprimer</button></td></tr>';
  });
  const table = list.length
    ? '<div class="card"><table class="data-table"><thead><tr><th>Société</th><th>Nom</th><th>Email</th><th>Adresse</th><th>Langue</th><th></th></tr></thead><tbody>'+rows+'</tbody></table></div>'
    : '<div class="card empty-state"><strong>Aucun fournisseur dans le carnet.</strong></div>';
  return '<div class="page-hdr"><h1>Carnet fournisseurs</h1>'+
    '<button class="btn btn-accent" type="button" id="btn-add-carnet">'+icon('plus',14)+' Ajouter</button></div>'+table;
}

function renderCarnetClients() {
  const list = S.carnetClients || [];
  let rows = '';
  list.forEach(c => {
    rows += '<tr><td>'+escHtml(c.nom)+'</td><td>'+escHtml(c.notes||'—')+'</td><td>'+
      '<button class="btn btn-ghost btn-sm btn-edit-carnet-client" data-id="'+c.id+'">Modifier</button> '+
      '<button class="btn btn-ghost btn-sm btn-del-carnet-client" data-id="'+c.id+'">Supprimer</button></td></tr>';
  });
  const table = list.length
    ? '<div class="card"><table class="data-table"><thead><tr><th>Nom</th><th>Notes</th><th></th></tr></thead><tbody>'+rows+'</tbody></table></div>'
    : '<div class="card empty-state"><strong>Aucun client dans le carnet.</strong></div>';
  return '<div class="page-hdr"><h1>Carnet clients</h1>'+
    '<button class="btn btn-accent" type="button" id="btn-add-carnet-client">'+icon('plus',14)+' Ajouter</button></div>'+table;
}

function filteredProduits() {
  const q = (S.produitsSearch || '').trim().toLowerCase();
  if (!q) return S.produits || [];
  return (S.produits || []).filter(p => {
    return (p.ref || '').toLowerCase().includes(q) ||
      String((p.fiche && p.fiche.ref_sifa) || '').toLowerCase().includes(q);
  });
}

function formatProduitImpressions(p) {
  const f = (p && p.fiche) || {};
  if (!f.impressions) {
    return '<span style="color:var(--muted)">Non</span>';
  }
  const imp = f.impressions_detail || {};
  const recto = parseInt(imp.recto, 10) || 0;
  const verso = parseInt(imp.verso, 10) || 0;
  if (!recto && !verso) {
    return '<span style="color:var(--muted)">—</span>';
  }
  const parts = [];
  if (recto) parts.push('<strong>'+recto+'</strong> recto');
  if (verso) parts.push('<strong>'+verso+'</strong> verso');
  if (imp.aplat) {
    const pct = (imp.aplat_pourcent !== '' && imp.aplat_pourcent != null) ? (' '+imp.aplat_pourcent+'%') : '';
    parts.push('<span style="color:var(--muted)">aplat'+escHtml(pct)+'</span>');
  }
  return parts.join(' · ');
}

function formatProduitConditionnement(p) {
  const f = (p && p.fiche) || {};
  const bob = f.bobines || {};
  const cond = f.conditionnement || {};
  const cart = cond.carton || {};
  const pal = cond.palette || {};
  const nbEt = parseInt(bob.nb_etiquettes, 10);
  const diam = parseFloat(bob.diametre_bobine);
  const bpc = parseInt(cart.bobines_carton, 10);
  const cpp = parseInt(pal.cartons_palette, 10);
  const parts = [];
  if (!isNaN(diam) && diam > 0) parts.push('Ø '+formatInt(diam)+' mm');
  if (!isNaN(nbEt) && nbEt > 0) parts.push('<strong>'+formatInt(nbEt)+'</strong> étiq./bobine');
  if (!isNaN(bpc) && bpc > 0) parts.push('<strong>'+formatInt(bpc)+'</strong> bob./carton');
  if (!isNaN(cpp) && cpp > 0) parts.push('<strong>'+formatInt(cpp)+'</strong> cartons/palette');
  if (!parts.length) return '<span style="color:var(--muted)">—</span>';
  return parts.join(' · ');
}

function matiereNameById(cat, id, libre) {
  if (!id) {
    // Composant hors MyStock : sa désignation libre, en italique pour qu'on ne
    // la confonde pas avec une référence du stock.
    const txt = String(libre || '').trim();
    return txt ? '<em title="Hors MyStock">'+escHtml(txt)+'</em>' : '<span style="color:var(--muted)">\u2014</span>';
  }
  const list = (S.matieres && S.matieres[cat]) || [];
  const m = list.find(x => String(x.id) === String(id));
  if (!m) return '#' + id;
  const ref = m.reference || '';
  const des = m.designation || '';
  return escHtml(ref + (des ? (ref ? ' \u2014 ' : '') + des : ''));
}

// Fiche technique MyProd rattachée : pastille cliquable (changer, détacher) ou
// invitation à rattacher — cas d'un produit chiffré en AO avant d'exister.
function produitFicheTechniqueChip(p) {
  const ref = String((p.fiche && p.fiche.ref_sifa) || '').trim();
  return ref
    ? '<button type="button" class="prod-ft-chip btn-ft-produit" data-id="'+p.id+'" title="Changer ou détacher la fiche technique">'+escHtml(ref)+'</button>'
    : '<button type="button" class="prod-ft-none btn-ft-produit" data-id="'+p.id+'" title="Rattacher une fiche technique MyProd">'+icon('plus',12)+' Rattacher</button>';
}

function renderProduitsRows() {
  const ae = document.activeElement;
  const focusId = ae?.id;
  const caretStart = ae?.selectionStart;
  const caretEnd = ae?.selectionEnd;
  const el = document.getElementById('produits-list');
  if (!el) return;
  const q = (S.produitsSearch || '').trim();
  const list = filteredProduits();
  if (!list.length) {
    el.innerHTML = q
      ? '<div class="empty-state" style="padding:32px 16px"><strong>Aucun résultat pour « '+escHtml(q)+' »</strong></div>'
      : '<div class="empty-state" style="padding:32px 16px"><strong>Aucun produit dans le catalogue.</strong></div>';
  } else {
    if (aoCartes()) {
    /* Sept colonnes de reference, client, matieres, impressions et
       conditionnement : au telephone, le tableau se lit a la loupe. La carte
       garde la reference en titre — c'est par elle qu'on cherche un produit —
       et range le reste en paires libelle / valeur. */
    el.innerHTML = list.map(p => {
      const mat = (p.fiche && p.fiche.matiere) || {};
      const frontalTxt = matiereNameById('frontal', mat.frontal_id, mat.frontal_libre);
      const adhesifTxt = matiereNameById('adhesif', mat.adhesif_id, mat.adhesif_libre);
      return '<article class="msf-card prod-carte">'+
        '<button type="button" class="prod-ref-link prod-carte-tete" data-id="'+p.id+'">'+
          '<div class="msf-card-head">'+
            '<span class="msf-card-title">'+escHtml(p.ref)+'</span>'+
            '<span class="msf-chevron">'+icon('chevron-right',16)+'</span></div>'+
          (p.client_nom ? '<div class="msf-card-sub"><span>'+escHtml(p.client_nom)+'</span></div>' : '')+
          '<dl style="margin:8px 0 0">'+
            '<div class="msf-kv"><dt>Frontal</dt><dd>'+frontalTxt+'</dd></div>'+
            '<div class="msf-kv"><dt>Adhésif</dt><dd>'+adhesifTxt+'</dd></div>'+
            '<div class="msf-kv"><dt>Impressions</dt><dd>'+formatProduitImpressions(p)+'</dd></div>'+
            '<div class="msf-kv"><dt>Bobine</dt><dd>'+formatProduitConditionnement(p)+'</dd></div>'+
          '</dl>'+
        '</button>'+
        '<div class="msf-kv" style="padding:0 14px"><dt>Fiche technique</dt><dd>'+produitFicheTechniqueChip(p)+'</dd></div>'+
        '<div class="prod-carte-act">'+
          '<button class="btn btn-ghost btn-sm btn-edit-produit" data-id="'+p.id+'">Modifier</button>'+
          '<button class="btn btn-ghost btn-sm btn-dup-produit" data-id="'+p.id+'" data-ref="'+escAttr(p.ref||'')+'">Dupliquer</button>'+
          '<button class="btn btn-ghost btn-sm btn-export-produit" data-id="'+p.id+'">PDF</button>'+
          '<button class="btn-icon btn-del-produit" data-id="'+p.id+'" title="Supprimer" aria-label="Supprimer">'+icon('trash',16)+'</button>'+
        '</div>'+
      '</article>';
    }).join('');
    } else {
    let rows = '';
    list.forEach(p => {
      const mat = (p.fiche && p.fiche.matiere) || {};
      const clientTxt = p.client_nom ? escHtml(p.client_nom) : '<span style="color:var(--muted)">\u2014</span>';
      const frontalTxt = matiereNameById('frontal', mat.frontal_id, mat.frontal_libre);
      const adhesifTxt = matiereNameById('adhesif', mat.adhesif_id, mat.adhesif_libre);
      rows += '<tr>'+
        '<td class="prod-ref-cell"><a href="#" class="prod-ref-link" data-id="'+p.id+'">'+escHtml(p.ref)+'</a></td>'+
        '<td>'+clientTxt+'</td>'+
        '<td>'+produitFicheTechniqueChip(p)+'</td>'+
        '<td>'+frontalTxt+'</td>'+
        '<td>'+adhesifTxt+'</td>'+
        '<td class="prod-info-cell">'+formatProduitImpressions(p)+'</td>'+
        '<td class="prod-info-cell">'+formatProduitConditionnement(p)+'</td>'+
        '<td class="prod-actions-cell">'+
        '<button class="btn btn-ghost btn-sm btn-edit-produit" data-id="'+p.id+'">Modifier</button> '+
        '<button class="btn btn-ghost btn-sm btn-dup-produit" data-id="'+p.id+'" data-ref="'+escAttr(p.ref||'')+'">Dupliquer</button> '+
        '<button class="btn btn-ghost btn-sm btn-export-produit" data-id="'+p.id+'">PDF</button> '+
        '<button class="btn btn-ghost btn-sm btn-del-produit" data-id="'+p.id+'">Supprimer</button></td></tr>';
    });
    el.innerHTML = '<table class="data-table prod-list-table">'+
      '<thead><tr>'+
      '<th>Référence</th>'+
      '<th>Client</th>'+
      '<th>Fiche technique</th>'+
      '<th>Frontal</th>'+
      '<th>Adhésif</th>'+
      '<th>Impressions</th>'+
      '<th>Conditionnement bobine</th>'+
      '<th></th>'+
      '</tr></thead><tbody>'+rows+'</tbody></table>';
    }
    el.querySelectorAll('.btn-edit-produit, .prod-ref-link').forEach(b => {
      b.addEventListener('click', (e) => {
        e.preventDefault();
        const p = (S.produits||[]).find(x => String(x.id) === String(b.dataset.id));
        if (p) openProduitForm(p);
      });
    });
    el.querySelectorAll('.btn-ft-produit').forEach(b => {
      b.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); openRattacherFicheModal(b.dataset.id); });
    });
    el.querySelectorAll('.btn-dup-produit').forEach(b => {
      b.addEventListener('click', async () => {
        b.disabled = true;
        try {
          const dup = await api('/api/ao/produits/'+b.dataset.id+'/dupliquer', {method:'POST'});
          showToast('Produit dupliqué — '+dup.ref, 'success');
          await loadProduits();
          renderProduitsRows();
        } catch(e) {
          showToast(e.message || 'Erreur à la duplication.', 'danger');
        } finally {
          b.disabled = false;
        }
      });
    });
    el.querySelectorAll('.btn-export-produit').forEach(b => {
      b.addEventListener('click', () => window.open('/api/ao/produits/'+b.dataset.id+'/pdf-fournisseur', '_blank'));
    });
    el.querySelectorAll('.btn-del-produit').forEach(b => {
      b.addEventListener('click', async () => {
        if (!confirm('Supprimer ce produit du catalogue ?')) return;
        try {
          await api('/api/ao/produits/'+b.dataset.id, {method:'DELETE'});
          showToast('Produit supprimé.', 'success');
          await loadProduits();
          renderProduitsRows();
        } catch(e) { showToast(e.message, 'danger'); }
      });
    });
  }
  if (focusId) {
    const foc = document.getElementById(focusId);
    if (foc) {
      foc.focus();
      if (caretStart != null) try { foc.setSelectionRange(caretStart, caretEnd); } catch(e) {}
    }
  }
}

function renderProduits() {
  return '<div class="page-hdr"><h1>Catalogue produits</h1>'+
    '<button class="btn btn-accent" type="button" id="btn-add-produit">'+icon('plus',14)+' Ajouter un produit</button></div>'+
    '<div class="card">'+
    '<input type="search" id="produits-search" placeholder="Rechercher (référence produit, fiche technique)…" value="'+escAttr(S.produitsSearch||'')+'" style="width:100%;margin-bottom:14px;background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:12px 16px;color:var(--text);font-size:14px">'+
    '<div id="produits-list"></div></div>';
}

function bindProduitsEvents() {
  renderProduitsRows();
  const search = document.getElementById('produits-search');
  search?.addEventListener('input', () => {
    S.produitsSearch = search.value;
    renderProduitsRows();
  });
  search?.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      S.produitsSearch = '';
      search.value = '';
      renderProduitsRows();
      search.focus();
    }
  });
  document.getElementById('btn-add-produit')?.addEventListener('click', () => openProduitSourceModal());
}

// ─── Section Fournisseurs ─────────────────────────────────────────
function renderFournisseursSection() {
  const q = (S.fournisseursSearch || '').trim().toLowerCase();
  const all = S.fournisseurs || [];
  const filtered = q
    ? all.filter(f =>
        (f.nom||'').toLowerCase().includes(q) ||
        (f.ville||'').toLowerCase().includes(q) ||
        (f.contacts||[]).some(c => (c.nom||'').toLowerCase().includes(q) ||
                                    (c.emails||[]).join(' ').toLowerCase().includes(q)))
    : all;
  // Tri : nombre de contacts décroissant, puis nom alphabétique (accent-insensible)
  const list = filtered.slice().sort((a, b) => {
    const na = (a.contacts || []).length;
    const nb = (b.contacts || []).length;
    if (na !== nb) return nb - na;
    const an = (a.nom || '').toLocaleLowerCase('fr');
    const bn = (b.nom || '').toLocaleLowerCase('fr');
    return an.localeCompare(bn, 'fr');
  });
  return '<div class="page-hdr"><h1>Fournisseurs</h1>'+
    '<button class="btn btn-accent" type="button" id="btn-add-fourni-ref">'+icon('plus',14)+' Ajouter un fournisseur</button></div>'+
    '<div class="card">'+
    '<input type="search" id="fournis-search" placeholder="Rechercher (nom, ville, contact, email…)" value="'+escAttr(S.fournisseursSearch||'')+'" style="width:100%;margin-bottom:14px;background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:12px 16px;color:var(--text);font-size:14px">'+
    (list.length === 0
      ? '<div class="empty-state" style="padding:24px 8px">'+(q?'Aucun résultat pour « '+escHtml(q)+' »':'Aucun fournisseur.')+'</div>'
      : '<div id="fournis-list">'+list.map(f => renderFourniCard(f)).join('')+'</div>')+
    '</div>';
}

function renderFourniCard(f) {
  const isOpen = S.openFourniIds && S.openFourniIds.has(f.id);
  const contacts = f.contacts || [];
  const nb = contacts.length;
  const chev = '<button class="ao-series-toggle btn-icon btn-fourni-toggle" data-id="'+f.id+'" title="'+(isOpen?'Masquer contacts':'Afficher contacts')+'">'+icon(isOpen?'chevron-down':'chevron-right',14)+'</button>';
  // Meta : ville + licence FSC (compteur de contacts affiché séparément)
  const metaBits = [];
  if (f.ville) metaBits.push(escHtml(f.ville));
  if (f.licence) metaBits.push('<span style="font-family:ui-monospace,monospace;font-size:11px">'+escHtml(f.licence)+'</span>');
  const metaHtml = metaBits.length ? '<span style="color:var(--muted);font-size:12px">'+metaBits.join(' · ')+'</span>' : '';
  // Compteur de contacts : accent bold quand > 0, muted quand 0
  const contactCount = nb > 0
    ? '<span style="font-size:12px;font-weight:700;color:var(--accent);background:var(--accent-bg);padding:2px 8px;border-radius:999px">'+nb+' contact'+(nb>1?'s':'')+'</span>'
    : '<span style="font-size:12px;color:var(--muted)">0 contact</span>';
  let contactsHtml = '';
  if (isOpen) {
    if (!nb) {
      contactsHtml = '<div style="padding:10px 14px 6px;color:var(--muted);font-size:12px">Aucun contact enregistré pour ce fournisseur.</div>';
    } else {
      contactsHtml = '<table class="data-table" style="margin-top:8px"><thead><tr>'+
        '<th>Nom</th><th>Fonction</th><th>Emails</th><th>Téléphones</th><th>Langue</th><th></th></tr></thead><tbody>'+
        contacts.map(c => {
          const star = c.is_principal ? ' <span style="color:var(--accent);font-size:12px" title="Principal">★</span>' : '';
          const emails = (c.emails||[]).map(escHtml).join('<br>') || '—';
          const tels = (c.tels||[]).map(escHtml).join('<br>') || '—';
          const lang = (c.langue||'fr').toUpperCase();
          return '<tr><td><strong>'+escHtml(c.nom||'—')+'</strong>'+star+'</td>'+
            '<td>'+escHtml(c.fonction||'—')+'</td>'+
            '<td style="font-size:11px">'+emails+'</td>'+
            '<td style="font-size:11px">'+tels+'</td>'+
            '<td>'+escHtml(lang)+'</td>'+
            '<td style="text-align:right;white-space:nowrap">'+
              '<button class="btn btn-ghost btn-sm btn-edit-contact" data-fid="'+f.id+'" data-cid="'+c.id+'">Modifier</button> '+
              '<button class="btn btn-ghost btn-sm btn-del-contact" data-fid="'+f.id+'" data-cid="'+c.id+'">Supprimer</button>'+
            '</td></tr>';
        }).join('')+'</tbody></table>';
    }
  }
  return '<div class="fourni-card">'+
    '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">'+
      chev+
      '<strong style="font-size:14px">'+escHtml(f.nom)+'</strong>'+
      metaHtml+
      contactCount+
      '<span style="margin-left:auto;display:flex;gap:6px;flex-wrap:wrap">'+
        '<button class="btn btn-ghost btn-sm btn-add-contact" data-fid="'+f.id+'" title="Ajouter un contact">'+icon('plus',12)+' Contact</button>'+
        '<button class="btn btn-ghost btn-sm btn-edit-fourni" data-id="'+f.id+'">Modifier</button>'+
        '<button class="btn btn-ghost btn-sm btn-del-fourni" data-id="'+f.id+'" data-nom="'+escAttr(f.nom||'')+'">Supprimer</button>'+
      '</span>'+
    '</div>'+
    contactsHtml+
    '</div>';
}

function bindFournisseursEvents() {
  const search = document.getElementById('fournis-search');
  search?.addEventListener('input', () => {
    S.fournisseursSearch = search.value;
    render();
    // rendre le focus après re-render
    requestAnimationFrame(() => {
      const s2 = document.getElementById('fournis-search');
      if (s2) { s2.focus(); s2.selectionStart = s2.selectionEnd = s2.value.length; }
    });
  });
  document.getElementById('btn-add-fourni-ref')?.addEventListener('click', () => openModalFourniRef(null));
  document.querySelectorAll('.btn-fourni-toggle').forEach(b => b.addEventListener('click', () => {
    const id = parseInt(b.dataset.id, 10);
    if (!S.openFourniIds) S.openFourniIds = new Set();
    if (S.openFourniIds.has(id)) S.openFourniIds.delete(id);
    else S.openFourniIds.add(id);
    render();
  }));
  document.querySelectorAll('.btn-edit-fourni').forEach(b => b.addEventListener('click', () => {
    const f = (S.fournisseurs||[]).find(x => x.id === parseInt(b.dataset.id, 10));
    if (f) openModalFourniRef(f);
  }));
  document.querySelectorAll('.btn-del-fourni').forEach(b => b.addEventListener('click', async () => {
    const nom = b.dataset.nom || '';
    if (!confirm('Désactiver le fournisseur « ' + nom + ' » ? Il sera masqué mais l\'historique est préservé.')) return;
    try {
      await api('/api/ao/picker/fournisseurs/' + b.dataset.id, {method:'DELETE'});
      showToast('Fournisseur désactivé.', 'success');
      await loadFournisseurs(); render();
    } catch(e) { showToast(e.message, 'danger'); }
  }));
  document.querySelectorAll('.btn-add-contact').forEach(b => b.addEventListener('click', () => {
    const fid = parseInt(b.dataset.fid, 10);
    openModalContact(fid, null);
  }));
  document.querySelectorAll('.btn-edit-contact').forEach(b => b.addEventListener('click', () => {
    const fid = parseInt(b.dataset.fid, 10);
    const cid = parseInt(b.dataset.cid, 10);
    const f = (S.fournisseurs||[]).find(x => x.id === fid);
    const c = f && (f.contacts||[]).find(x => x.id === cid);
    if (c) openModalContact(fid, c);
  }));
  document.querySelectorAll('.btn-del-contact').forEach(b => b.addEventListener('click', async () => {
    if (!confirm('Supprimer ce contact ?')) return;
    const fid = b.dataset.fid;
    const cid = b.dataset.cid;
    try {
      await api('/api/ao/picker/fournisseurs/'+fid+'/contacts/'+cid, {method:'DELETE'});
      showToast('Contact supprimé.', 'success');
      await loadFournisseurs(); render();
    } catch(e) { showToast(e.message, 'danger'); }
  }));
}

function openModalFourniRef(edit) {
  S.modal = 'fourni-ref';
  S.modalData = edit
    ? {id: edit.id, nom: edit.nom||'', licence: edit.licence||'', certificat: edit.certificat||'', ville: edit.ville||'', langue_default: edit.langue_default||'fr'}
    : {id: null, nom: '', licence: '', certificat: '', ville: '', langue_default: 'fr'};
  renderModal();
}

function openModalContact(fournisseurId, edit) {
  S.modal = 'contact-ref';
  S.modalData = edit
    ? {fournisseur_id: fournisseurId, id: edit.id, nom: edit.nom||'', fonction: edit.fonction||'',
       emails: (edit.emails||[]).join(', '), tels: (edit.tels||[]).join(', '),
       langue: edit.langue||'fr', is_principal: !!edit.is_principal}
    : {fournisseur_id: fournisseurId, id: null, nom:'', fonction:'', emails:'', tels:'', langue:'fr', is_principal: false};
  renderModal();
}

function bindCarnetEvents() {
  document.getElementById('btn-add-carnet')?.addEventListener('click', () => openModalCarnetEntry(null));
  document.querySelectorAll('.btn-edit-carnet').forEach(b => {
    b.addEventListener('click', () => {
      const c = (S.carnet||[]).find(x => String(x.id) === String(b.dataset.id));
      if (c) openModalCarnetEntry(c);
    });
  });
  document.querySelectorAll('.btn-del-carnet').forEach(b => {
    b.addEventListener('click', async () => {
      if (!confirm('Supprimer cette entrée du carnet ?')) return;
      try {
        await api('/api/ao/carnet-fournisseurs/'+b.dataset.id, {method:'DELETE'});
        showToast('Entrée supprimée.', 'success');
        await loadCarnet();
        render();
      } catch(e) { showToast(e.message, 'danger'); }
    });
  });
}

function bindCarnetClientsEvents() {
  document.getElementById('btn-add-carnet-client')?.addEventListener('click', () => openModalCarnetClientEntry(null));
  document.querySelectorAll('.btn-edit-carnet-client').forEach(b => {
    b.addEventListener('click', () => {
      const c = (S.carnetClients||[]).find(x => String(x.id) === String(b.dataset.id));
      if (c) openModalCarnetClientEntry(c);
    });
  });
  document.querySelectorAll('.btn-del-carnet-client').forEach(b => {
    b.addEventListener('click', async () => {
      if (!confirm('Supprimer cette entrée du carnet ?')) return;
      try {
        await api('/api/ao/carnet-clients/'+b.dataset.id, {method:'DELETE'});
        showToast('Entrée supprimée.', 'success');
        await loadCarnetClients();
        render();
      } catch(e) { showToast(e.message, 'danger'); }
    });
  });
}

function toggleSidebar() {
  S.sidebarOpen = !S.sidebarOpen;
  document.body.classList.toggle('sb-open', S.sidebarOpen);
}
function closeSidebar() { S.sidebarOpen = false; document.body.classList.remove('sb-open'); }

async function loadList() {
  const url = S.filtre === 'corbeille' ? '/api/ao?filter=corbeille' : '/api/ao';
  S.aos = await api(url);
}

async function loadCarnet() {
  S.carnet = await api('/api/ao/carnet-fournisseurs');
}

async function loadCarnetClients() {
  S.carnetClients = await api('/api/ao/carnet-clients');
}

async function loadProduits() {
  S.produits = await api('/api/ao/produits');
}

async function loadDetail(id) {
  S.detail = await api('/api/ao/' + id);
  S.ao = S.detail.ao;
  try {
    const nl = await api('/api/ao/' + id + '/non-lus');
    // Format enrichi (backend récent) : {_unread, _totals, ...clés fournisseurs}
    S.nonLus = nl._unread || {};
    S.msgTotals = nl._totals || {};
    // Rétrocompat : recopier les clés fournisseurs à la racine pour anciens lecteurs
    if (!nl._unread) {
      const cleaned = {};
      for (const k of Object.keys(nl)) if (k[0] !== '_') cleaned[k] = nl[k];
      S.nonLus = cleaned;
      S.msgTotals = {};
    }
  } catch(e) {
    S.nonLus = {};
    S.msgTotals = {};
  }
  // Charger les pièces jointes pour compter dans l'onglet Documents
  try {
    S.detail.pieces_jointes = await api('/api/ao/' + id + '/pieces-jointes');
  } catch(e) {
    S.detail.pieces_jointes = [];
  }
  if (S.tab === 'comparaison') await loadComparaison(id);
  if (S.tab === 'messages' && S.messages_fourni) await loadMessages(id, S.messages_fourni);
}

async function loadComparaison(id) {
  S.comparaison = await api('/api/ao/' + id + '/comparaison');
}

async function loadMessages(aoId, fourniId) {
  S.messages = await api('/api/ao/' + aoId + '/fournisseurs/' + fourniId + '/messages');
}

function filteredAos() {
  const f = S.filtre;
  if (f === 'corbeille') return S.aos || [];
  if (f === 'tous') return S.aos;
  return S.aos.filter(a => a.statut === f);
}

function openDetail(id) {
  S.section = 'ao';
  S.view = 'detail';
  // On arrive sur les demandes de prix : c'est l'onglet qu'on consulte. Un AO
  // sans ligne produit n'a rien a comparer — on ouvre alors les lignes.
  S.tab = 'comparaison';
  S.messages_fourni = null;
  S.comparaison = null;
  return loadDetail(id).then(() => {
    if (!((S.detail && S.detail.lignes) || []).length) S.tab = 'lignes';
    render();
  });
}

function backToList() {
  if (S.polling) { clearInterval(S.polling); S.polling = null; }
  S.view = 'list';
  S.ao = null;
  S.detail = null;
  loadList().then(() => render());
}

function setTab(tab) {
  S.tab = tab;
  if (S.view === 'detail' && S.ao) {
    const id = S.ao.id;
    if (tab === 'comparaison') loadComparaison(id).then(() => render());
    else if (tab === 'messages') {
      const fournis = S.detail.fournisseurs || [];
      if (!S.messages_fourni && fournis.length) S.messages_fourni = fournis[0].id;
      if (S.messages_fourni) {
        loadMessages(id, S.messages_fourni).then(async () => {
          try {
            S.nonLus = await api('/api/ao/' + id + '/non-lus');
          } catch(e) {
            S.nonLus = {};
          }
          startMsgPolling();
          render();
        });
      } else render();
    } else {
      if (S.polling) { clearInterval(S.polling); S.polling = null; }
      render();
    }
  } else render();
}

function startMsgPolling() {
  if (S.polling) clearInterval(S.polling);
  S.polling = setInterval(() => {
    if (S.view === 'detail' && S.tab === 'messages' && S.ao && S.messages_fourni) {
      loadMessages(S.ao.id, S.messages_fourni).then(() => {
        // Redessine dans le conteneur de l'onglet, jamais dans la carte
        // elle-même (sinon une carte de plus toutes les 30 s), en gardant le
        // brouillon en cours, son curseur et la position de défilement.
        const wrap = document.getElementById('tab-messages-wrap');
        if (!wrap) return;
        const liste = wrap.querySelector('.msg-list');
        const st = liste ? liste.scrollTop : 0;
        const ta = document.getElementById('msg-body');
        const brouillon = ta ? ta.value : '';
        const focus = ta && document.activeElement === ta;
        const c0 = ta ? ta.selectionStart : null, c1 = ta ? ta.selectionEnd : null;
        renderMessagerieContent(wrap);
        bindMessagerieEvents();
        const liste2 = wrap.querySelector('.msg-list');
        if (liste2) liste2.scrollTop = st;
        const ta2 = document.getElementById('msg-body');
        if (ta2) {
          ta2.value = brouillon;
          if (focus) { ta2.focus(); try { ta2.setSelectionRange(c0, c1); } catch(e) {} }
        }
      }).catch(() => {});
    }
  }, 30000);
}

function closeModal() { S.modal = null; S.modalData = {}; document.getElementById('mroot').innerHTML = ''; }

function openModalCreate() {
  S.modal = 'create';
  S.modalData = {titre:'',description:'',date_limite:'',responsable_email: S.user?.email || ''};
  renderModal();
}
function openModalLigne(edit) {
  S.modal = 'ligne';
  S.modalData = edit ? {...edit} : {ref_produit:'',designation:'',quantite:'',unite:'étiquettes',notes:''};
  renderModal();
}
function openModalSerie(ligneId, edit) {
  S.modal = 'serie';
  S.modalData = edit
    ? {ligne_id: ligneId, id: edit.id, libelle: edit.libelle||'', quantite: edit.quantite||0, notes: edit.notes||''}
    : {ligne_id: ligneId, id: null, libelle: '', quantite: '', notes: ''};
  renderModal();
}
function openModalFourni() {
  S.modal = 'fourni';
  S.modalData = {nom_fournisseur:'',email_contact:''};
  renderModal();
}
function openModalCarnetEntry(edit) {
  S.modal = 'carnet-entry';
  S.modalData = edit ? {...edit} : {nom:'', societe:'', email:'', adresse:'', notes:'', langue:'fr'};
  renderModal();
}
function openModalCarnetClientEntry(edit) {
  S.modal = 'carnet-client-entry';
  S.modalData = edit ? {...edit} : {nom:'', notes:''};
  renderModal();
}
function openModalConfirmEnvoi(n) {
  S.modal = 'confirm-envoi';
  S.modalData = {n};
  renderModal();
}
function openModalConfirmDelete(id, ref, statut) {
  S.modal = 'confirm-delete-ao';
  S.modalData = {id, ref, statut};
  renderModal();
}
function openModalDuplicate(id, ref, titre) {
  S.modal = 'duplicate-ao';
  // Les fournisseurs ne sont plus jamais dupliques (choix produit) : pas de chargement,
  // pas de section liste, la modal reste synchrone.
  S.modalData = {id, ref, titre, with_pieces_jointes: false};
  renderModal();
}
function openModalPickClient(onPick) {
  S.modal = 'pick-client';
  S.modalData = {search: '', results: [], loading: true, onPick};
  renderModal();
  pickClientFetch('');
}
function openModalCreateClient(onCreated) {
  S.modal = 'create-client';
  S.modalData = {
    tab: 'identite', onCreated,
    raison_sociale:'', code:'', numero:'', etat:'Normal', siret:'', tva:'',
    adresse1:'', adresse2:'', cp:'', ville:'', pays:'', code_pays:'',
    telephone:'', email:'', contact_nom:'', contact_fonction:'', contact_email:'', contact_tel:'',
    representant:'', notes:''
  };
  renderModal();
}
async function pickClientFetch(q) {
  if (!S.modalData) return;
  S.modalData.search = q || '';
  S.modalData.loading = true;
  pickClientRenderList();
  try {
    const params = new URLSearchParams({search: q || '', limit: '40'});
    const res = await api('/api/ao/picker/clients?' + params.toString());
    if (S.modal === 'pick-client') {
      S.modalData.results = res || [];
      S.modalData.loading = false;
      pickClientRenderList();
    }
  } catch(e) {
    if (S.modal === 'pick-client') {
      S.modalData.loading = false;
      S.modalData.results = [];
      pickClientRenderList();
      showToast(e.message || 'Erreur de recherche.', 'danger');
    }
  }
}
function pickClientRenderList() {
  const el = document.getElementById('m-pick-cli-list');
  if (!el) return;
  if (S.modalData.loading && !(S.modalData.results || []).length) {
    el.innerHTML = '<div class="pf-pick-empty">Chargement…</div>';
    return;
  }
  const list = S.modalData.results || [];
  if (!list.length) {
    const q = (S.modalData.search || '').trim();
    el.innerHTML = q
      ? '<div class="pf-pick-empty">Aucun résultat pour « '+escHtml(q)+' »</div>'
      : '<div class="pf-pick-empty">Aucun client dans le référentiel.</div>';
    return;
  }
  let h = '';
  list.forEach(c => {
    const meta = [c.code, c.ville, c.pays].filter(Boolean).map(escHtml).join(' · ');
    h += '<div class="pf-pick-item" data-id="'+c.id+'">'+
      '<div class="pi-main">'+escHtml(c.raison_sociale || 'Sans raison sociale')+'</div>'+
      (meta ? '<div class="pi-meta">'+meta+'</div>' : '')+
      '</div>';
  });
  el.innerHTML = h;
  el.querySelectorAll('.pf-pick-item').forEach(it => {
    it.addEventListener('click', () => {
      const id = it.dataset.id;
      const cli = (S.modalData.results || []).find(x => String(x.id) === String(id));
      const cb = S.modalData.onPick;
      closeModal();
      if (cli && typeof cb === 'function') cb(cli);
    });
  });
}

function renderModal() {
  const m = document.getElementById('mroot');
  m.innerHTML = '';
  if (!S.modal) return;
  const ov = document.createElement('div');
  ov.className = 'modal-overlay';
  ov.onclick = e => { if (e.target === ov) closeModal(); };
  const box = document.createElement('div');
  box.className = 'modal';
  if (S.modal === 'create') {
    box.innerHTML = '<h3>Nouvel appel d\'offres</h3>'+
      '<div class="field"><label>Titre</label><input id="m-titre" value="'+escAttr(S.modalData.titre)+'"></div>'+
      '<div class="field"><label>Description</label><textarea id="m-desc" rows="3">'+escHtml(S.modalData.description)+'</textarea></div>'+
      '<div class="form-row"><div class="field"><label>Date limite</label><input type="date" id="m-limite" value="'+escAttr(S.modalData.date_limite)+'"></div>'+
      '<div class="field"><label>Email responsable</label><input type="email" id="m-email" value="'+escAttr(S.modalData.responsable_email)+'"></div></div>'+
      '<div class="modal-actions"><button class="btn btn-ghost" type="button" id="m-cancel">Annuler</button><button class="btn btn-accent" type="button" id="m-ok">Créer</button></div>';
    ov.appendChild(box); m.appendChild(ov);
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      const titre = document.getElementById('m-titre').value.trim();
      const email = document.getElementById('m-email').value.trim();
      if (!titre || !email) { showToast('Titre et email responsable obligatoires.', 'danger'); return; }
      try {
        const ao = await api('/api/ao', {method:'POST', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({titre, description: document.getElementById('m-desc').value.trim() || null,
            date_limite: document.getElementById('m-limite').value || null, responsable_email: email})});
        closeModal();
        showToast('Appel d\'offre créé.', 'success');
        openDetail(ao.id);
      } catch(e) { showToast(e.message, 'danger'); }
    };
  } else if (S.modal === 'ligne') {
    const editId = S.modalData.id;
    let prodOpts = '<option value="">— Saisie manuelle —</option>';
    (S.produits||[]).forEach(p => {
      prodOpts += '<option value="'+p.id+'">'+escHtml(p.ref)+' — '+escHtml(p.designation)+'</option>';
    });
    const saveCatHtml = editId ? '' :
      '<label style="font-size:12px;color:var(--muted);display:flex;align-items:center;gap:6px;cursor:pointer;margin-bottom:14px">'+
      '<input type="checkbox" id="m-save-produit"> Enregistrer dans le catalogue</label>';
    box.innerHTML = '<h3>'+(editId?'Modifier':'Ajouter')+' une ligne</h3>'+
      '<div class="field"><label>Produit du catalogue</label><select id="m-produit-pick">'+prodOpts+'</select></div>'+
      '<div class="field"><label>Réf. produit</label><input id="m-ref" value="'+escAttr(S.modalData.ref_produit||'')+'"></div>'+
      '<div class="field"><label>Désignation</label><input id="m-des" value="'+escAttr(S.modalData.designation||'')+'"></div>'+
      '<div class="form-row"><div class="field"><label>Quantité d\'étiquettes</label><input type="number" step="1" min="0" id="m-qte" value="'+escAttr(S.modalData.quantite)+'"></div>'+
      '<div class="field"><label>Unité (interne)</label><input id="m-unite" value="'+escAttr(S.modalData.unite||'étiquettes')+'"></div></div>'+
      '<div class="field"><label>Notes</label><input id="m-notes" value="'+escAttr(S.modalData.notes||'')+'"></div>'+
      saveCatHtml+
      '<div class="modal-actions"><button class="btn btn-ghost" id="m-cancel">Annuler</button><button class="btn btn-accent" id="m-ok">Enregistrer</button></div>';
    ov.appendChild(box); m.appendChild(ov);
    const pickEl = document.getElementById('m-produit-pick');
    const refEl = document.getElementById('m-ref');
    const desEl = document.getElementById('m-des');
    const uniteEl = document.getElementById('m-unite');
    const notesEl = document.getElementById('m-notes');
    const saveCb = document.getElementById('m-save-produit');
    pickEl.onchange = () => {
      const id = pickEl.value;
      if (id) {
        const p = (S.produits||[]).find(x => String(x.id) === String(id));
        if (p) {
          refEl.value = p.ref || '';
          desEl.value = p.designation || '';
          uniteEl.value = p.unite || 'étiquettes';
          if (p.notes) notesEl.value = p.notes;
        }
        if (saveCb) { saveCb.checked = false; saveCb.disabled = true; }
      } else if (saveCb) {
        saveCb.disabled = false;
      }
    };
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      const ref = refEl.value.trim();
      const designation = desEl.value.trim();
      if (!ref || !designation) { showToast('Référence et désignation obligatoires.', 'danger'); return; }
      // produit_id quand la ligne vient du catalogue : c'est lui qui rattache la
      // ligne au produit. À défaut, le serveur retombe sur la référence — la
      // saisie libre reste possible, mais la ligne sera marquée orpheline.
      const body = {ref_produit: ref, designation,
        produit_id: pickEl.value || (S.modalData && S.modalData.produit_id) || null,
        quantite: parseFloat(document.getElementById('m-qte').value), unite: uniteEl.value.trim(),
        notes: notesEl.value.trim() || null};
      try {
        const path = '/api/ao/'+S.ao.id+'/lignes'+(editId?'/'+editId:'');
        await api(path, {method: editId?'PUT':'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
        if (!editId && !pickEl.value && saveCb && saveCb.checked) {
          await api('/api/ao/produits', {method:'POST', headers:{'Content-Type':'application/json'},
            body: JSON.stringify({ref, designation, fiche: defaultProduitFiche()})});
          await loadProduits();
        }
        closeModal(); showToast('Ligne enregistrée.', 'success');
        await loadDetail(S.ao.id); render();
      } catch(e) { showToast(e.message, 'danger'); }
    };
  } else if (S.modal === 'serie') {
    const md = S.modalData;
    const editing = md.id != null;
    // Récupère la ligne mère pour rappeler la quantité cible et la somme des autres séries
    const ligne = (S.detail.lignes||[]).find(x => x.id === md.ligne_id);
    const otherSum = ligne ? (ligne.series||[]).filter(s => s.id !== md.id).reduce((a,s)=>a+Number(s.quantite||0),0) : 0;
    const qteTarget = ligne ? Number(ligne.quantite||0) : 0;
    const remaining = Math.max(0, qteTarget - otherSum);
    const helper = ligne
      ? '<p style="font-size:11px;color:var(--muted);line-height:1.4;margin:0 0 10px">Ligne : <strong style="color:var(--text2)">'+escHtml(ligne.ref_produit)+'</strong> — quantité totale <strong>'+formatInt(qteTarget)+'</strong> · reste à répartir <strong>'+formatInt(remaining)+'</strong></p>'
      : '';
    box.innerHTML = '<h3>'+(editing?'Modifier':'Ajouter')+' une série</h3>'+
      helper+
      '<div class="field"><label>Libellé de la série</label><input id="m-s-libelle" placeholder="Ex. Vert · Rouge · Impression A" value="'+escAttr(md.libelle||'')+'"></div>'+
      '<div class="field"><label>Quantité d\'étiquettes</label><input type="number" step="1" min="0" id="m-s-qte" value="'+escAttr(md.quantite!=null?md.quantite:'')+'"></div>'+
      '<div class="field"><label>Notes (optionnel — visible côté fournisseur)</label><textarea id="m-s-notes" rows="2" placeholder="Ex. Impression spécifique, marquage, code-barres…">'+escHtml(md.notes||'')+'</textarea></div>'+
      '<div class="modal-actions"><button class="btn btn-ghost" id="m-cancel">Annuler</button><button class="btn btn-accent" id="m-ok">Enregistrer</button></div>';
    ov.appendChild(box); m.appendChild(ov);
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      const libelle = document.getElementById('m-s-libelle').value.trim();
      const qte = parseFloat(document.getElementById('m-s-qte').value);
      const notes = document.getElementById('m-s-notes').value.trim();
      if (!libelle) { showToast('Libellé obligatoire.', 'danger'); return; }
      if (isNaN(qte) || qte < 0) { showToast('Quantité invalide.', 'danger'); return; }
      const body = {libelle, quantite: qte, notes: notes || null};
      try {
        const base = '/api/ao/'+S.ao.id+'/lignes/'+md.ligne_id+'/series';
        const path = editing ? (base+'/'+md.id) : base;
        await api(path, {method: editing?'PUT':'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
        closeModal(); showToast('Série enregistrée.', 'success');
        if (!S.openSeriesLignes) S.openSeriesLignes = new Set();
        S.openSeriesLignes.add(md.ligne_id);
        await loadDetail(S.ao.id); render();
      } catch(e) { showToast(e.message, 'danger'); }
    };
  } else if (S.modal === 'saisie-manuelle') {
    const md = S.modalData;
    const ctx = md.ctx || {};
    if (md.step === 'warn') {
      box.innerHTML = '<h3 style="color:var(--warn,#a16207);display:flex;align-items:center;gap:8px">'+
        icon('wrench',18)+' Saisie manuelle</h3>'+
        '<div style="background:rgba(251,191,36,.12);border:1px solid rgba(251,191,36,.4);border-radius:10px;padding:14px 16px;margin-bottom:16px;font-size:13px;line-height:1.6;color:var(--text)">'+
          '<strong>Attention</strong> — vous allez saisir <strong>manuellement</strong> le prix communiqué par <strong>'+escHtml(ctx.nom_fournisseur||'')+'</strong> pour la référence <strong>'+escHtml(ctx.ref_produit||'')+'</strong> (email, téléphone…).<br><br>'+
          'Cette saisie sera enregistrée comme une réponse fournisseur classique. Le statut du fournisseur passera à <em>« Répondu »</em> et il ne pourra plus soumettre d\'offre via son portail sans écraser la vôtre.'+
        '</div>'+
        '<div class="modal-actions"><button class="btn btn-ghost" id="m-cancel">Annuler</button><button class="btn btn-accent" id="m-ok">J\'ai compris — continuer</button></div>';
      ov.appendChild(box); m.appendChild(ov);
      document.getElementById('m-cancel').onclick = closeModal;
      document.getElementById('m-ok').onclick = () => { md.step = 'form'; renderModal(); };
    } else {
      // Étape 2 : formulaire de saisie
      box.innerHTML = '<h3>Saisir le prix — '+escHtml(ctx.nom_fournisseur||'')+'</h3>'+
        '<p style="font-size:12px;color:var(--muted);margin:0 0 14px">Référence : <strong style="color:var(--text2)">'+escHtml(ctx.ref_produit||'')+'</strong></p>'+
        '<div class="form-row">'+
        '<div class="field"><label>Quotation</label><input type="number" step="0.0001" min="0" id="m-sm-quotation" value="'+escAttr(md.quotation||'')+'" placeholder="Ex. 0.196"></div>'+
        '<div class="field"><label>Devise</label><select id="m-sm-devise">'+
          '<option value="EUR"'+(md.devise==='EUR'?' selected':'')+'>EUR</option>'+
          '<option value="USD"'+(md.devise==='USD'?' selected':'')+'>USD</option>'+
        '</select></div>'+
        '</div>'+
        '<div class="field"><label>Unité</label>'+
          '<div style="display:flex;gap:16px;padding:6px 0">'+
            '<label style="display:flex;align-items:center;gap:6px;cursor:pointer;font-size:13px"><input type="radio" name="m-sm-unite" value="mille"'+(md.unite_quotation==='mille'?' checked':'')+'> Au mille</label>'+
            '<label style="display:flex;align-items:center;gap:6px;cursor:pointer;font-size:13px"><input type="radio" name="m-sm-unite" value="bobine"'+(md.unite_quotation==='bobine'?' checked':'')+'> Par bobine</label>'+
          '</div>'+
        '</div>'+
        '<div class="form-row">'+
        '<div class="field"><label>Délai (jours, optionnel)</label><input type="number" step="1" min="0" id="m-sm-delai" value="'+escAttr(md.delai_jours||'')+'"></div>'+
        '<div class="field"><label>Commentaire (optionnel)</label><input id="m-sm-com" value="'+escAttr(md.commentaire||'')+'"></div>'+
        '</div>'+
        '<div class="modal-actions"><button class="btn btn-ghost" id="m-cancel">Annuler</button><button class="btn btn-accent" id="m-ok">Enregistrer la quotation</button></div>';
      ov.appendChild(box); m.appendChild(ov);
      document.getElementById('m-cancel').onclick = closeModal;
      document.getElementById('m-ok').onclick = async () => {
        const q = parseFloat(document.getElementById('m-sm-quotation').value);
        if (isNaN(q) || q <= 0) { showToast('Quotation invalide.', 'danger'); return; }
        const dev = document.getElementById('m-sm-devise').value;
        const uEl = document.querySelector('input[name="m-sm-unite"]:checked');
        const unite = uEl ? uEl.value : 'mille';
        const delaiRaw = document.getElementById('m-sm-delai').value.trim();
        const delai = delaiRaw ? parseInt(delaiRaw, 10) : null;
        const com = document.getElementById('m-sm-com').value.trim();
        const body = {
          ao_fournisseur_id: ctx.ao_fournisseur_id,
          quotation: q,
          devise: dev,
          unite_quotation: unite,
          delai_jours: (delai !== null && !isNaN(delai)) ? delai : null,
          commentaire: com || null
        };
        try {
          await api('/api/ao/'+S.ao.id+'/lignes/'+ctx.ligne_id+'/reponses-manuelles',
            {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
          closeModal();
          showToast('Quotation manuelle enregistrée.', 'success');
          await loadComparaison(S.ao.id);
          await loadDetail(S.ao.id);
          render();
        } catch(e) { showToast(e.message || 'Erreur enregistrement.', 'danger'); }
      };
    }
  } else if (S.modal === 'fourni-ref') {
    const md = S.modalData;
    const editing = md.id != null;
    box.innerHTML = '<h3>'+(editing?'Modifier':'Ajouter')+' un fournisseur</h3>'+
      '<div class="field"><label>Nom / Raison sociale</label><input id="m-fr-nom" value="'+escAttr(md.nom||'')+'"></div>'+
      '<div class="form-row">'+
      '<div class="field"><label>Ville / Pays</label><input id="m-fr-ville" value="'+escAttr(md.ville||'')+'" placeholder="Ex. Milan, Italie"></div>'+
      '<div class="field"><label>Langue par défaut</label><select id="m-fr-langue">'+
        ['fr','en','it','es','de'].map(l => '<option value="'+l+'"'+(md.langue_default===l?' selected':'')+'>'+l.toUpperCase()+'</option>').join('')+
      '</select></div>'+
      '</div>'+
      '<div class="form-row">'+
      '<div class="field"><label>Licence FSC (optionnel)</label><input id="m-fr-licence" value="'+escAttr(md.licence||'')+'"></div>'+
      '<div class="field"><label>Certificat FSC (optionnel)</label><input id="m-fr-certificat" value="'+escAttr(md.certificat||'')+'"></div>'+
      '</div>'+
      '<div class="modal-actions"><button class="btn btn-ghost" id="m-cancel">Annuler</button><button class="btn btn-accent" id="m-ok">Enregistrer</button></div>';
    ov.appendChild(box); m.appendChild(ov);
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      const nom = document.getElementById('m-fr-nom').value.trim();
      if (!nom) { showToast('Nom obligatoire.', 'danger'); return; }
      const body = {
        nom,
        ville: document.getElementById('m-fr-ville').value.trim() || null,
        langue_default: document.getElementById('m-fr-langue').value,
        licence: document.getElementById('m-fr-licence').value.trim() || null,
        certificat: document.getElementById('m-fr-certificat').value.trim() || null
      };
      try {
        if (editing) {
          await api('/api/ao/picker/fournisseurs/'+md.id, {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
        } else {
          await api('/api/ao/picker/fournisseurs', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
        }
        closeModal(); showToast('Fournisseur enregistré.', 'success');
        await loadFournisseurs(); render();
      } catch(e) { showToast(e.message || 'Erreur.', 'danger'); }
    };
  } else if (S.modal === 'contact-ref') {
    const md = S.modalData;
    const editing = md.id != null;
    box.innerHTML = '<h3>'+(editing?'Modifier':'Ajouter')+' un contact</h3>'+
      '<div class="form-row">'+
      '<div class="field"><label>Nom</label><input id="m-c-nom" value="'+escAttr(md.nom||'')+'"></div>'+
      '<div class="field"><label>Fonction</label><input id="m-c-fonction" value="'+escAttr(md.fonction||'')+'" placeholder="Ex. Commercial export"></div>'+
      '</div>'+
      '<div class="field"><label>Emails (séparés par virgule)</label><input id="m-c-emails" value="'+escAttr(md.emails||'')+'" placeholder="john@ex.com, contact@ex.com"></div>'+
      '<div class="field"><label>Téléphones (séparés par virgule)</label><input id="m-c-tels" value="'+escAttr(md.tels||'')+'"></div>'+
      '<div class="form-row">'+
      '<div class="field"><label>Langue</label><select id="m-c-langue">'+
        ['fr','en','it','es','de'].map(l => '<option value="'+l+'"'+(md.langue===l?' selected':'')+'>'+l.toUpperCase()+'</option>').join('')+
      '</select></div>'+
      '<div class="field" style="align-self:end"><label style="font-size:12px;color:var(--text2);display:flex;align-items:center;gap:6px;cursor:pointer;padding-bottom:12px">'+
        '<input type="checkbox" id="m-c-principal"'+(md.is_principal?' checked':'')+'> Contact principal</label></div>'+
      '</div>'+
      '<div class="modal-actions"><button class="btn btn-ghost" id="m-cancel">Annuler</button><button class="btn btn-accent" id="m-ok">Enregistrer</button></div>';
    ov.appendChild(box); m.appendChild(ov);
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      const nom = document.getElementById('m-c-nom').value.trim();
      if (!nom) { showToast('Nom obligatoire.', 'danger'); return; }
      const body = {
        nom,
        fonction: document.getElementById('m-c-fonction').value.trim() || null,
        emails: document.getElementById('m-c-emails').value,
        tels: document.getElementById('m-c-tels').value,
        langue: document.getElementById('m-c-langue').value,
        is_principal: document.getElementById('m-c-principal').checked
      };
      try {
        const base = '/api/ao/picker/fournisseurs/'+md.fournisseur_id+'/contacts';
        const path = editing ? (base+'/'+md.id) : base;
        await api(path, {method: editing?'PUT':'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
        closeModal(); showToast('Contact enregistré.', 'success');
        if (!S.openFourniIds) S.openFourniIds = new Set();
        S.openFourniIds.add(md.fournisseur_id);
        await loadFournisseurs(); render();
      } catch(e) { showToast(e.message || 'Erreur.', 'danger'); }
    };
  } else if (S.modal === 'fourni') {
    box.className = 'modal modal-wide';
    let carnetOpts = '<option value="">— Saisie manuelle —</option>';
    (S.carnet||[]).forEach(c => {
      const lbl = (c.societe ? escHtml(c.societe)+' — ' : '')+escHtml(c.nom);
      carnetOpts += '<option value="'+c.id+'">'+lbl+'</option>';
    });
    box.innerHTML = '<h3>Ajouter un fournisseur</h3>'+
      '<div class="field"><label>Sélectionner depuis le carnet</label>'+
      '<select id="m-carnet-pick">'+carnetOpts+'</select></div>'+
      '<div id="m-fourni-form">'+
      '<div class="field"><label>Société</label><input id="m-societe"></div>'+
      '<div class="field"><label>Nom</label><input id="m-nom"></div>'+
      '<div class="field"><label>Email</label><input type="email" id="m-mail"></div>'+
      '<div class="field"><label>Langue de l\'email d\'invitation</label>'+
      '<select id="m-langue"><option value="fr">Français</option><option value="en">English</option></select></div>'+
      '<div class="field"><label>Adresse</label><textarea id="m-adresse" rows="2"></textarea></div></div>'+
      '<label style="font-size:12px;color:var(--muted);display:flex;align-items:center;gap:6px;cursor:pointer;margin-bottom:14px">'+
      '<input type="checkbox" id="m-save-carnet"> Enregistrer dans le carnet</label>'+
      '<div class="modal-actions"><button class="btn btn-ghost" id="m-cancel">Annuler</button><button class="btn btn-accent" id="m-ok">Ajouter</button></div>';
    ov.appendChild(box); m.appendChild(ov);
    const pickEl = document.getElementById('m-carnet-pick');
    const societeEl = document.getElementById('m-societe');
    const nomEl = document.getElementById('m-nom');
    const mailEl = document.getElementById('m-mail');
    const adresseEl = document.getElementById('m-adresse');
    const langueEl = document.getElementById('m-langue');
    const saveCb = document.getElementById('m-save-carnet');
    pickEl.onchange = () => {
      const id = pickEl.value;
      if (id) {
        const c = (S.carnet||[]).find(x => String(x.id) === String(id));
        if (c) {
          societeEl.value = c.societe || '';
          nomEl.value = c.nom || '';
          mailEl.value = c.email || '';
          adresseEl.value = c.adresse || '';
          langueEl.value = (c.langue === 'en') ? 'en' : 'fr';
        }
        saveCb.checked = false;
        saveCb.disabled = true;
      } else {
        saveCb.disabled = false;
      }
    };
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      const nom = nomEl.value.trim();
      const email = mailEl.value.trim();
      const langue = (langueEl.value === 'en') ? 'en' : 'fr';
      if (!nom || !email) { showToast('Nom et email obligatoires.', 'danger'); return; }
      const label = societeEl.value.trim() || nom;
      try {
        await api('/api/ao/'+S.ao.id+'/fournisseurs', {method:'POST', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({nom_fournisseur: label, email_contact: email, langue})});
        const manual = !pickEl.value;
        if (manual && saveCb.checked) {
          await api('/api/ao/carnet-fournisseurs', {method:'POST', headers:{'Content-Type':'application/json'},
            body: JSON.stringify({
              nom,
              email: email,
              societe: societeEl.value.trim() || null,
              adresse: adresseEl.value.trim() || null,
              langue
            })});
          await loadCarnet();
        }
        closeModal(); showToast('Fournisseur ajouté.', 'success');
        await loadDetail(S.ao.id); render();
      } catch(e) { showToast(e.message, 'danger'); }
    };
  } else if (S.modal === 'carnet-entry') {
    const editId = S.modalData.id;
    const curLang = (S.modalData.langue === 'en') ? 'en' : 'fr';
    box.className = 'modal modal-wide';
    box.innerHTML = '<h3>'+(editId?'Modifier':'Ajouter')+' au carnet</h3>'+
      '<div class="field"><label>Société</label><input id="m-c-societe" value="'+escAttr(S.modalData.societe||'')+'"></div>'+
      '<div class="field"><label>Nom</label><input id="m-c-nom" value="'+escAttr(S.modalData.nom||'')+'"></div>'+
      '<div class="field"><label>Email</label><input type="email" id="m-c-email" value="'+escAttr(S.modalData.email||'')+'"></div>'+
      '<div class="field"><label>Langue de l\'email d\'invitation</label>'+
      '<select id="m-c-langue">'+
        '<option value="fr"'+(curLang==='fr'?' selected':'')+'>Français</option>'+
        '<option value="en"'+(curLang==='en'?' selected':'')+'>English</option>'+
      '</select></div>'+
      '<div class="field"><label>Adresse</label><textarea id="m-c-adresse" rows="2">'+escHtml(S.modalData.adresse||'')+'</textarea></div>'+
      '<div class="field"><label>Notes</label><textarea id="m-c-notes" rows="2">'+escHtml(S.modalData.notes||'')+'</textarea></div>'+
      '<div class="modal-actions"><button class="btn btn-ghost" id="m-cancel">Annuler</button><button class="btn btn-accent" id="m-ok">Enregistrer</button></div>';
    ov.appendChild(box); m.appendChild(ov);
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      const body = {
        societe: document.getElementById('m-c-societe').value.trim() || null,
        nom: document.getElementById('m-c-nom').value.trim(),
        email: document.getElementById('m-c-email').value.trim() || null,
        adresse: document.getElementById('m-c-adresse').value.trim() || null,
        notes: document.getElementById('m-c-notes').value.trim() || null,
        langue: (document.getElementById('m-c-langue').value === 'en') ? 'en' : 'fr'
      };
      if (!body.nom) { showToast('Nom obligatoire.', 'danger'); return; }
      try {
        if (editId) {
          await api('/api/ao/carnet-fournisseurs/'+editId, {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
        } else {
          await api('/api/ao/carnet-fournisseurs', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
        }
        closeModal(); showToast('Carnet enregistré.', 'success');
        await loadCarnet(); render();
      } catch(e) { showToast(e.message, 'danger'); }
    };
  } else if (S.modal === 'carnet-client-entry') {
    const editId = S.modalData.id;
    box.innerHTML = '<h3>'+(editId?'Modifier':'Ajouter')+' au carnet</h3>'+
      '<div class="field"><label>Nom</label><input id="m-cc-nom" value="'+escAttr(S.modalData.nom||'')+'"></div>'+
      '<div class="field"><label>Notes</label><textarea id="m-cc-notes" rows="2">'+escHtml(S.modalData.notes||'')+'</textarea></div>'+
      '<div class="modal-actions"><button class="btn btn-ghost" id="m-cancel">Annuler</button><button class="btn btn-accent" id="m-ok">Enregistrer</button></div>';
    ov.appendChild(box); m.appendChild(ov);
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      const body = {
        nom: document.getElementById('m-cc-nom').value.trim(),
        notes: document.getElementById('m-cc-notes').value.trim() || null
      };
      if (!body.nom) { showToast('Nom obligatoire.', 'danger'); return; }
      try {
        if (editId) {
          await api('/api/ao/carnet-clients/'+editId, {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
        } else {
          await api('/api/ao/carnet-clients', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
        }
        closeModal(); showToast('Carnet enregistré.', 'success');
        await loadCarnetClients(); render();
      } catch(e) { showToast(e.message, 'danger'); }
    };
  } else if (S.modal === 'confirm-envoi') {
    box.innerHTML = '<h3>Confirmer l\'envoi</h3><p style="font-size:14px;color:var(--text2);line-height:1.6">Cette action enverra les emails aux '+S.modalData.n+' fournisseur(s). Confirmer ?</p>'+
      '<div class="modal-actions"><button class="btn btn-ghost" id="m-cancel">Annuler</button><button class="btn btn-accent" id="m-ok">Envoyer</button></div>';
    ov.appendChild(box); m.appendChild(ov);
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      try {
        const r = await api('/api/ao/'+S.ao.id+'/envoyer', {method:'POST'});
        closeModal();
        showToast('Envoyés : '+r.envoyes+(r.erreurs?' — Erreurs : '+r.erreurs:''), r.erreurs?'warn':'success');
        await loadDetail(S.ao.id); render();
      } catch(e) { showToast(e.message, 'danger'); }
    };
  } else if (S.modal === 'confirm-delete-ao') {
    const st = S.modalData.statut;
    const stLabel = st === 'brouillon' ? 'Brouillon' : st === 'envoyee' ? 'Envoyée' : st === 'cloturee' ? 'Clôturée' : st;
    const warn = (st === 'envoyee' || st === 'cloturee')
      ? '<div style="background:rgba(248,113,113,.08);border:1px solid rgba(248,113,113,.3);border-radius:8px;padding:12px;margin-bottom:14px;font-size:12px;color:var(--danger);line-height:1.5">'+
        '<strong>Attention</strong> — cet appel d\'offres est au statut « '+escHtml(stLabel)+' ». La suppression effacera aussi tous les fournisseurs, leurs réponses, messages et documents associés. Cette action est irréversible.</div>'
      : '';
    box.innerHTML = '<h3>Supprimer l\'appel d\'offres</h3>'+
      '<p style="font-size:14px;color:var(--text2);line-height:1.6;margin-bottom:14px">Supprimer <strong>'+escHtml(S.modalData.ref)+'</strong> ?</p>'+
      warn+
      '<div class="modal-actions"><button class="btn btn-ghost" type="button" id="m-cancel">Annuler</button><button class="btn btn-danger" type="button" id="m-ok">Supprimer</button></div>';
    ov.appendChild(box); m.appendChild(ov);
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      try {
        await api('/api/ao/'+S.modalData.id, {method:'DELETE'});
        closeModal();
        showToast('Appel d\'offre supprimé.', 'success');
        await loadList(); render();
      } catch(e) { showToast(e.message, 'danger'); }
    };
  } else if (S.modal === 'duplicate-ao') {
    const md = S.modalData;
    const defaultTitre = (md.titre || '') + ' (copie)';
    box.innerHTML = '<h3>Dupliquer l\'appel d\'offres</h3>'+
      '<p style="font-size:13px;color:var(--muted);line-height:1.5;margin-bottom:14px">Source : <strong style="color:var(--text2)">'+escHtml(md.ref)+'</strong></p>'+
      '<div class="field"><label>Titre du nouvel appel d\'offres</label>'+
      '<input id="m-dup-titre" value="'+escAttr(defaultTitre)+'"></div>'+
      '<label style="font-size:12px;color:var(--text2);display:flex;align-items:center;gap:8px;cursor:pointer;margin-bottom:14px">'+
      '<input type="checkbox" id="m-dup-pj"> Recopier les documents joints</label>'+
      '<p style="font-size:11px;color:var(--muted);line-height:1.5;margin-bottom:14px">Le nouvel appel d\'offres sera cree en <strong style="color:var(--text2)">brouillon</strong>. Les fournisseurs et les reponses ne sont pas recopies — ajoutez les fournisseurs a la main sur le nouvel AO.</p>'+
      '<div class="modal-actions"><button class="btn btn-ghost" type="button" id="m-cancel">Annuler</button><button class="btn btn-accent" type="button" id="m-ok">Dupliquer et ouvrir</button></div>';
    ov.appendChild(box); m.appendChild(ov);
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      const titre = document.getElementById('m-dup-titre').value.trim();
      if (!titre) { showToast('Titre obligatoire.', 'danger'); return; }
      const body = {
        titre,
        with_fournisseurs: false,
        fournisseur_ids: [],
        with_pieces_jointes: document.getElementById('m-dup-pj').checked,
      };
      try {
        const ao = await api('/api/ao/'+md.id+'/dupliquer',
          {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
        closeModal();
        showToast('Appel d\'offre dupliqué — '+ao.reference, 'success');
        await loadList();
        openDetail(ao.id);
      } catch(e) { showToast(e.message, 'danger'); }
    };
  } else if (S.modal === 'pick-client') {
    box.className = 'modal modal-wide';
    box.innerHTML = '<h3>Sélectionner un client</h3>'+
      '<div class="field"><input type="search" id="m-pick-cli-search" placeholder="Rechercher (raison sociale, code, ville, email…)" autocomplete="off"></div>'+
      '<div class="pf-pick-list" id="m-pick-cli-list"><div class="pf-pick-empty">Chargement…</div></div>'+
      '<div class="modal-actions" style="justify-content:space-between">'+
      '<button class="btn btn-ghost" type="button" id="m-pick-cli-create">+ Nouveau client</button>'+
      '<button class="btn btn-ghost" type="button" id="m-cancel">Annuler</button>'+
      '</div>';
    ov.appendChild(box); m.appendChild(ov);
    document.getElementById('m-cancel').onclick = closeModal;
    pickClientRenderList();
    const inp = document.getElementById('m-pick-cli-search');
    let tm = null;
    inp.addEventListener('input', () => {
      clearTimeout(tm);
      tm = setTimeout(() => pickClientFetch(inp.value), 180);
    });
    inp.addEventListener('keydown', e => {
      if (e.key === 'Escape') { inp.value=''; pickClientFetch(''); }
    });
    requestAnimationFrame(() => { inp.focus(); });
    document.getElementById('m-pick-cli-create').onclick = () => {
      const onPick = S.modalData.onPick;
      openModalCreateClient((cli) => {
        if (typeof onPick === 'function') onPick(cli);
      });
    };
  } else if (S.modal === 'create-client') {
    box.className = 'modal modal-wide';
    const d = S.modalData;
    const tab = d.tab || 'identite';
    const tabs = [
      ['identite','Identité'],
      ['adresse','Adresse'],
      ['contact','Contact'],
      ['notes','Notes']
    ];
    const tabsHtml = '<div class="pf-tabs-cli">'+tabs.map(t =>
      '<button type="button" data-tab="'+t[0]+'" class="'+(tab===t[0]?'active':'')+'">'+escHtml(t[1])+'</button>'
    ).join('')+'</div>';

    let body = '';
    if (tab === 'identite') {
      body = '<div class="pf-cli-grid">'+
        '<div class="full"><label>Raison sociale *</label><input id="m-cli-raison" value="'+escAttr(d.raison_sociale||'')+'"></div>'+
        '<div><label>Code</label><input id="m-cli-code" value="'+escAttr(d.code||'')+'"></div>'+
        '<div><label>N°</label><input type="number" id="m-cli-numero" value="'+escAttr(d.numero||'')+'"></div>'+
        '<div><label>État</label><select id="m-cli-etat">'+
          ['Normal','Bloqué','Inactif'].map(s => '<option value="'+s+'"'+(d.etat===s?' selected':'')+'>'+s+'</option>').join('')+
          '</select></div>'+
        '<div><label>SIRET</label><input id="m-cli-siret" value="'+escAttr(d.siret||'')+'"></div>'+
        '<div class="full"><label>N° TVA</label><input id="m-cli-tva" value="'+escAttr(d.tva||'')+'"></div>'+
        '</div>';
    } else if (tab === 'adresse') {
      body = '<div class="pf-cli-grid">'+
        '<div class="full"><label>Adresse 1</label><input id="m-cli-adresse1" value="'+escAttr(d.adresse1||'')+'"></div>'+
        '<div class="full"><label>Adresse 2</label><input id="m-cli-adresse2" value="'+escAttr(d.adresse2||'')+'"></div>'+
        '<div><label>Code postal</label><input id="m-cli-cp" value="'+escAttr(d.cp||'')+'"></div>'+
        '<div><label>Ville</label><input id="m-cli-ville" value="'+escAttr(d.ville||'')+'"></div>'+
        '<div><label>Code pays</label><input id="m-cli-code-pays" maxlength="3" value="'+escAttr(d.code_pays||'')+'"></div>'+
        '<div><label>Pays</label><input id="m-cli-pays" value="'+escAttr(d.pays||'')+'"></div>'+
        '</div>';
    } else if (tab === 'contact') {
      body = '<div class="pf-cli-grid">'+
        '<div><label>Téléphone</label><input id="m-cli-tel" value="'+escAttr(d.telephone||'')+'"></div>'+
        '<div><label>Email</label><input type="email" id="m-cli-email" value="'+escAttr(d.email||'')+'"></div>'+
        '<div class="full" style="font-size:11px;color:var(--muted);margin-top:4px">Contact principal</div>'+
        '<div><label>Nom du contact</label><input id="m-cli-contact-nom" value="'+escAttr(d.contact_nom||'')+'"></div>'+
        '<div><label>Fonction</label><input id="m-cli-contact-fonction" value="'+escAttr(d.contact_fonction||'')+'"></div>'+
        '<div><label>Email contact</label><input type="email" id="m-cli-contact-email" value="'+escAttr(d.contact_email||'')+'"></div>'+
        '<div><label>Téléphone contact</label><input id="m-cli-contact-tel" value="'+escAttr(d.contact_tel||'')+'"></div>'+
        '</div>';
    } else if (tab === 'notes') {
      body = '<div class="pf-cli-grid">'+
        '<div class="full"><label>Représentant</label><input id="m-cli-rep" value="'+escAttr(d.representant||'')+'"></div>'+
        '<div class="full"><label>Notes internes</label><textarea id="m-cli-notes" rows="6" placeholder="Remarques, conditions particulières…">'+escHtml(d.notes||'')+'</textarea></div>'+
        '</div>';
    }

    box.innerHTML = '<h3>Nouveau client</h3>'+tabsHtml+body+
      '<div class="modal-actions">'+
      '<button class="btn btn-ghost" type="button" id="m-cancel">Annuler</button>'+
      '<button class="btn btn-accent" type="button" id="m-ok">Créer le client</button>'+
      '</div>';
    ov.appendChild(box); m.appendChild(ov);

    function persistCurrentTab() {
      const get = id => document.getElementById(id)?.value;
      if (tab === 'identite') {
        d.raison_sociale = get('m-cli-raison')||'';
        d.code = get('m-cli-code')||'';
        d.numero = get('m-cli-numero')||'';
        d.etat = get('m-cli-etat')||'Normal';
        d.siret = get('m-cli-siret')||'';
        d.tva = get('m-cli-tva')||'';
      } else if (tab === 'adresse') {
        d.adresse1 = get('m-cli-adresse1')||'';
        d.adresse2 = get('m-cli-adresse2')||'';
        d.cp = get('m-cli-cp')||'';
        d.ville = get('m-cli-ville')||'';
        d.code_pays = get('m-cli-code-pays')||'';
        d.pays = get('m-cli-pays')||'';
      } else if (tab === 'contact') {
        d.telephone = get('m-cli-tel')||'';
        d.email = get('m-cli-email')||'';
        d.contact_nom = get('m-cli-contact-nom')||'';
        d.contact_fonction = get('m-cli-contact-fonction')||'';
        d.contact_email = get('m-cli-contact-email')||'';
        d.contact_tel = get('m-cli-contact-tel')||'';
      } else if (tab === 'notes') {
        d.representant = get('m-cli-rep')||'';
        d.notes = get('m-cli-notes')||'';
      }
    }

    document.querySelectorAll('.pf-tabs-cli button').forEach(b => {
      b.addEventListener('click', () => {
        persistCurrentTab();
        d.tab = b.dataset.tab;
        renderModal();
      });
    });
    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      persistCurrentTab();
      if (!(d.raison_sociale||'').trim()) {
        d.tab = 'identite';
        renderModal();
        showToast('Raison sociale obligatoire.', 'danger');
        return;
      }
      const body = {
        raison_sociale: d.raison_sociale.trim(),
        code: d.code?.trim() || null,
        numero: d.numero ? Number(d.numero) : null,
        etat: d.etat || 'Normal',
        siret: d.siret?.trim() || null,
        tva: d.tva?.trim() || null,
        adresse1: d.adresse1?.trim() || null,
        adresse2: d.adresse2?.trim() || null,
        cp: d.cp?.trim() || null,
        ville: d.ville?.trim() || null,
        pays: d.pays?.trim() || null,
        code_pays: d.code_pays?.trim() || null,
        telephone: d.telephone?.trim() || null,
        email: d.email?.trim() || null,
        contact_nom: d.contact_nom?.trim() || null,
        contact_fonction: d.contact_fonction?.trim() || null,
        contact_email: d.contact_email?.trim() || null,
        contact_tel: d.contact_tel?.trim() || null,
        representant: d.representant?.trim() || null,
        notes: d.notes?.trim() || null,
      };
      try {
        const cli = await api('/api/ao/picker/clients', {
          method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)
        });
        const cb = d.onCreated;
        closeModal();
        showToast('Client créé.', 'success');
        if (typeof cb === 'function') cb(cli);
      } catch(e) { showToast(e.message || 'Erreur à la création.', 'danger'); }
    };
  }
}

/* Rendu en cartes : le portrait telephone.

   Vrai en dessous de 700 px. MyAO ne retire rien au mobile — il
   redistribue : une ligne de tableau devient une carte, les colonnes
   deviennent une hierarchie. Les crochets d'evenement sont rigoureusement
   ceux du tableau (.btn-view, .btn-dup-ao, .btn-edit-ligne, .inp-coef...),
   donc bindListEvents() et bindDetailEvents() n'ont pas a savoir laquelle
   des deux mises en page est a l'ecran. Deux jeux de liaisons pour deux
   mises en page, c'est un correctif applique d'un cote seulement.

   Le choix se fait au moment du render : sans cet ecouteur, une rotation du
   telephone ne changerait rien. Meme mecanique que expeEnCartes()
   (app/web/expe_assets.py) et prCartes() (static/pricing_app.js). */
let _aoMqCartes = null;
function aoCartes() {
  try {
    if (!_aoMqCartes) {
      _aoMqCartes = window.matchMedia('(max-width:700px)');
      const maj = () => { try { render(); } catch(e) {} };
      if (_aoMqCartes.addEventListener) _aoMqCartes.addEventListener('change', maj);
      else if (_aoMqCartes.addListener) _aoMqCartes.addListener(maj);
    }
    return !!_aoMqCartes.matches;
  } catch(e) { return false; }
}

/* Un appel d'offres, en carte.

   Huit colonnes redistribuees : l'identite en haut (reference + statut), le
   contenu au milieu (une ligne par produit, sa quantite alignee a droite en
   chiffres tabulaires), le contexte en bas (client, echeance, transport), et
   l'avancement en jauge. « 6 fournisseurs / 2 reponses » ne se lit pas au
   telephone ; une jauge, si — et elle passe au vert quand tout le monde a
   repondu. */
function aoCarteHtml(a) {
  const ref = escAttr(a.reference||'');
  const titre = escAttr(a.titre||'');
  const inCorbeille = S.filtre === 'corbeille';
  const nf = Number(a.nb_fournisseurs||0);
  const nr = Number(a.nb_reponses||0);
  const pct = nf > 0 ? Math.round(nr / nf * 100) : 0;
  const complet = nf > 0 && nr >= nf;
  // Une echeance passee sans reponse complete s'ambre. Aucune regle de
  // gestion derriere : un rappel, comme l'age du prix dans Couts matieres.
  const tard = a.date_limite && !complet
    && String(a.date_limite) < new Date().toISOString().slice(0,10);

  const lignes = a.lignes_summary || [];
  const corps = lignes.length
    ? '<div class="ao-carte-lignes">'+lignes.map(l =>
        '<div class="ao-carte-ligne"><span class="ao-carte-ref">'+
          (l.ref ? escHtml(l.ref) : '—')+'</span>'+
          (l.qte != null ? '<span class="ao-carte-qte">'+formatInt(l.qte)+'</span>' : '')+
        '</div>').join('')+'</div>'
    : '<div class="ao-carte-lignes"><div class="ao-carte-ligne"><span class="ao-carte-ref">'+
        escHtml(a.titre||'—')+'</span></div></div>';

  const bouts = [];
  if (a.clients) bouts.push('<span>'+escHtml(a.clients)+'</span>');
  const contexte = '<div class="msf-card-sub" style="margin-top:9px">'+
    bouts.join('')+
    (a.date_limite ? '<span class="ao-carte-echeance'+(tard?' tard':'')+'">'+
      escHtml(a.date_limite)+'</span>' : '')+
    (a.prix_transport_pct ? '<span>transport '+escHtml(a.prix_transport_pct)+' %</span>' : '')+
    '</div>';

  const avancement = '<div class="ao-carte-av">'+
    '<span class="msf-gauge"><i class="'+(complet?'complet':'')+'" style="width:'+pct+'%"></i></span>'+
    '<span class="ao-carte-reponses'+(complet?' complet':'')+'">'+nr+'/'+nf+' réponses</span>'+
    '</div>';

  const actions = inCorbeille
    ? '<button class="btn btn-ghost btn-sm btn-restore-ao" data-id="'+a.id+'">Restaurer</button>'+
      '<button class="btn-icon btn-del-ao-def" data-id="'+a.id+'" data-ref="'+ref+'" title="Supprimer definitivement" style="color:var(--danger)">'+icon('trash',16)+'</button>'
    : (a.statut === 'envoyee'
        ? '<button class="btn btn-ghost btn-sm btn-cloturer-ao" data-id="'+a.id+'" data-ref="'+ref+'" title="Clôturer cet appel d\'offres">Clôturer</button>'
        : '')+
      '<button class="btn-icon btn-dup-ao" data-id="'+a.id+'" data-ref="'+ref+'" data-titre="'+titre+'" title="Dupliquer">'+icon('copy',16)+'</button>'+
      '<button class="btn-icon btn-del-ao" data-id="'+a.id+'" data-ref="'+ref+'" data-statut="'+escAttr(a.statut||'')+'" title="Supprimer">'+icon('trash',16)+'</button>';

  // La zone d'identite ouvre le detail ; les actions sont hors de ce bouton,
  // pour qu'un « Supprimer » ne se transforme jamais en « Ouvrir ».
  return '<article class="msf-card ao-carte">'+
    '<button type="button" class="btn-view" data-id="'+a.id+'" '+
      'style="display:block;width:100%;text-align:left;background:none;border:0;padding:0;'+
      'color:inherit;font:inherit;cursor:pointer">'+
      '<div class="msf-card-head">'+
        '<span class="msf-card-title msf-num" style="flex:0 0 auto">'+escHtml(a.reference)+'</span>'+
        statutBadge(a.statut)+
        '<span style="flex:1"></span>'+
        '<span class="msf-chevron">'+icon('chevron-right',16)+'</span>'+
      '</div>'+corps+contexte+avancement+
    '</button>'+
    '<div class="ao-carte-act">'+actions+'</div>'+
    '</article>';
}

function renderList() {
  const list = filteredAos();
  let rows = '';
  list.forEach(a => {
    const ref = escAttr(a.reference||'');
    const titre = escAttr(a.titre||'');
    const cliTxt = a.clients ? escHtml(a.clients) : '<span style="color:var(--muted)">—</span>';
    const refsTxt = a.refs_produits ? escHtml(a.refs_produits) : '<span style="color:var(--muted)">—</span>';
    const inCorbeille = S.filtre === 'corbeille';
    const canCloturer = (a.statut === 'envoyee');
    const cloturerBtn = canCloturer
      ? '<button class="btn btn-ghost btn-sm btn-cloturer-ao" data-id="'+a.id+'" data-ref="'+ref+'" title="Clôturer cet appel d\'offres">Clôturer</button> '
      : '';
    const actions = inCorbeille
      ? '<button class="btn btn-ghost btn-sm btn-restore-ao" data-id="'+a.id+'">Restaurer</button> '+
        '<button class="btn-icon btn-del-ao-def" data-id="'+a.id+'" data-ref="'+ref+'" title="Supprimer definitivement" style="color:var(--danger)">'+icon('trash',14)+'</button>'
      : '<button class="btn btn-ghost btn-sm btn-view" data-id="'+a.id+'">Voir</button> '+
        cloturerBtn+
        '<button class="btn-icon btn-dup-ao" data-id="'+a.id+'" data-ref="'+ref+'" data-titre="'+titre+'" title="Dupliquer">'+icon('copy',14)+'</button> '+
        '<button class="btn-icon btn-del-ao" data-id="'+a.id+'" data-ref="'+ref+'" data-statut="'+escAttr(a.statut||'')+'" title="Supprimer">'+icon('trash',14)+'</button>';
    // Titre auto : une ligne par ref (ref — qty formatée), sinon fallback sur a.titre
    let titreHtml = '';
    const lignes = a.lignes_summary || [];
    if (lignes.length) {
      titreHtml = '<div style="font-size:12px;line-height:1.5">'+
        lignes.map(l => '<div>'+(l.ref ? '<a href="#" class="ao-prod-ref-link" data-ref="'+escAttr(l.ref)+'" style="color:var(--accent);text-decoration:none" title="Ouvrir la fiche produit">'+escHtml(l.ref)+'</a>' : '—')+(l.qte != null ? ' <span style="color:var(--muted)">— '+formatInt(l.qte)+'</span>' : '')+'</div>').join('')+
        '</div>';
    } else {
      titreHtml = '<span style="color:var(--muted)">'+escHtml(a.titre||'—')+'</span>';
    }
    rows += '<tr><td><a href="#" class="ao-list-ref-link btn-view" data-id="'+a.id+'">'+escHtml(a.reference)+'</a></td>'+
      '<td>'+titreHtml+'</td>'+
      '<td>'+cliTxt+'</td>'+
      '<td>'+statutBadge(a.statut)+'</td>'+
      '<td>'+escHtml(a.date_limite||'—')+'</td>'+
      '<td>'+escHtml(a.nb_fournisseurs)+'</td>'+
      '<td>'+escHtml(a.nb_reponses)+'</td>'+
      '<td class="ao-actions-cell">'+actions+'</td></tr>';
  });
  return '<div class="page-hdr"><h1>Appels d\'offres</h1><button class="btn btn-accent" type="button" id="btn-new-ao">'+icon('plus',14)+' Nouvel appel d\'offres</button></div>'+
    // Widget d'accueil (app/services/blocs_registre.py) : même lecture dans
    // static/mysifa_blocs_sources.js (ao.appels). Hors corbeille seulement.
    (function(){
      if(S.filtre==='corbeille') return '<div class="filter-tabs">';
      const all=S.aos||[];
      const env=all.filter(a=>a.statut==='envoyee');
      const rep=env.reduce((t,a)=>t+(Number(a.nb_reponses)||0),0);
      return '<div class="filter-tabs" data-bloc="ao.appels"'+
        ' data-bloc-valeur-envoyees="'+env.length+'"'+
        ' data-bloc-valeur-brouillons="'+all.filter(a=>a.statut==='brouillon').length+'"'+
        ' data-bloc-valeur-reponses="'+rep+'">';
    })()+
    ['tous','brouillon','envoyee','cloturee','corbeille'].map(f=>'<button class="filter-tab'+(S.filtre===f?' active':'')+'" data-f="'+f+'">'+escHtml(f==='tous'?'Tous':f==='brouillon'?'Brouillon':f==='envoyee'?'Envoyée':f==='cloturee'?'Clôturée':'Corbeille')+'</button>').join('')+
    '</div>'+
    (list.length
      ? (aoCartes()
          ? '<div class="ao-cartes">'+list.map(aoCarteHtml).join('')+'</div>'
          : '<div class="card"><table class="data-table"><thead><tr><th>Référence</th><th>Titre</th><th>Client</th><th>Statut</th><th>Date limite</th><th>Fournisseurs</th><th>Réponses</th><th style="text-align:right">Actions</th></tr></thead><tbody>'+rows+'</tbody></table></div>')
      : '<div class="card empty-state"><strong>Aucun appel d\'offres</strong>Créez un premier appel d\'offres pour inviter vos fournisseurs.</div>');
}

function buildNavPagerHtml(list, currentId, labelSingular) {
  const arr = Array.isArray(list) ? list : [];
  const total = arr.length;
  if (total <= 1) return '';
  const idx = arr.findIndex(x => String(x.id) === String(currentId));
  if (idx < 0) return '';
  const prevDis = idx <= 0 ? ' disabled' : '';
  const nextDis = idx >= total - 1 ? ' disabled' : '';
  const titlePrev = labelSingular ? ('Précédent — '+labelSingular) : 'Précédent';
  const titleNext = labelSingular ? ('Suivant — '+labelSingular) : 'Suivant';
  return '<div class="nav-pager">'+
    '<button type="button" class="btn-icon btn-nav-prev"'+prevDis+' title="'+escAttr(titlePrev)+'">'+icon('arrow-left',14)+'</button>'+
    '<span class="nav-pos">'+(idx+1)+' / '+total+'</span>'+
    '<button type="button" class="btn-icon btn-nav-next"'+nextDis+' title="'+escAttr(titleNext)+'">'+icon('arrow-right',14)+'</button>'+
    '</div>';
}

function formatTransportHelper(pct) {
  const p = parseFloat(pct) || 0;
  const base = 50000;
  const t = base * p / 100;
  const fmt = v => v.toLocaleString('fr-FR', {maximumFractionDigits: 0});
  return 'Pour ' + fmt(base) + ' EUR de marchandise : ' + fmt(t) + ' EUR de transport';
}

async function saveAoTransport(aoId, pct) {
  try {
    await api('/api/ao/' + aoId + '/params', {
      method: 'PATCH', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({prix_transport_pct: pct})
    });
    if (S.ao) S.ao.prix_transport_pct = pct;
    if (S.view === 'detail' && S.tab === 'comparaison' && S.ao) {
      await loadComparaison(S.ao.id);
      render();
    }
  } catch(e) { showToast(e.message || 'Erreur transport.', 'danger'); }
}

async function loadEurUsdRate() {
  try {
    const r = await api('/api/ao/config/eur-usd');
    const el = document.getElementById('app-eur-usd');
    if (el && r && typeof r.eur_usd_rate === 'number') el.value = r.eur_usd_rate || '';
  } catch(e) { /* silencieux */ }
}

async function saveEurUsdRate(rate) {
  try {
    await api('/api/ao/config/eur-usd', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({eur_usd_rate: rate})
    });
    showToast('Taux EUR/USD mis a jour.', 'success');
    if (S.view === 'detail' && S.tab === 'comparaison' && S.ao) {
      await loadComparaison(S.ao.id);
      render();
    }
  } catch(e) { showToast(e.message || 'Erreur EUR/USD.', 'danger'); }
}

/* Les onglets et le panneau de parametres : identiques en bureau et en
   portrait, seule leur place change. Une seule definition — deux copies,
   c'est un onglet ajoute d'un cote seulement. */
function aoTabsEtParamsHtml(ao, d) {
  return '<div class="detail-tabs">'+
    (() => {
      const totalNonLus = Object.values(S.nonLus || {}).reduce((a, b) => a + b, 0);
      // Totaux : messages tous fournisseurs + documents (PJ AO)
      const msgTotal = Object.values(S.msgTotals || {}).reduce((a, b) => a + b, 0);
      const docTotal = (d.pieces_jointes || []).length;
      const mkBadge = (total, unread) => {
        if (!total && !unread) return '';
        const bg = unread > 0 ? 'var(--danger)' : 'var(--accent-bg)';
        const col = unread > 0 ? '#fff' : 'var(--accent)';
        const brd = unread > 0 ? 'transparent' : 'var(--accent)';
        const txt = unread > 0 ? escHtml(unread + '/' + total) : escHtml(total);
        return ' <span class="tab-count" style="background:'+bg+';color:'+col+';border:1px solid '+brd+';font-size:10px;padding:1px 7px;border-radius:999px;font-weight:700;margin-left:4px">'+txt+'</span>';
      };
      const labels = {
        lignes:'Lignes',fournisseurs:'Fournisseurs',comparaison:'Demandes de prix',
        messages:'Messagerie'+mkBadge(msgTotal, totalNonLus),
        documents:'Documents'+mkBadge(docTotal, 0)
      };
      return ['lignes','fournisseurs','comparaison','messages','documents'].map(t =>
        '<button class="detail-tab'+(S.tab===t?' active':'')+'" data-tab="'+t+'">'+labels[t]+'</button>'
      ).join('');
    })()+(aoCartes()
      ? '</div><details class="ao-params-m"><summary>'+icon('settings',14)+
        ' Transport et taux de change</summary>'
      : '')+'<div class="ao-params-panel">'+
      '<div class="app-group">'+
        '<div class="app-row"><label for="app-transport">Prix transport</label>'+
          '<input type="number" id="app-transport" step="0.1" min="0" max="100" value="'+escAttr(ao.prix_transport_pct||0)+'">'+
          '<span class="app-suffix">%</span></div>'+
        '<div class="app-help" id="app-transport-help">'+formatTransportHelper(ao.prix_transport_pct||0)+'</div>'+
      '</div>'+
      '<div class="app-group">'+
        '<div class="app-row"><label for="app-eur-usd">Taux EUR/USD</label>'+
          '<input type="number" id="app-eur-usd" step="0.0001" min="0" placeholder="1.0850">'+
          '<span class="app-suffix"></span></div>'+
      '</div>'+
    '</div>'+(aoCartes() ? '</details>' : '</div>');
}

function renderDetailHeader() {
  const ao = S.ao;
  const d = S.detail;
  const st = ao.statut;
  const lignes = (d.lignes||[]).length;
  const fournis = (d.fournisseurs||[]).length;
  let actions = '<button class="btn ao-hdr-btn" type="button" id="btn-back">'+icon('arrow-left',14)+' Retour liste</button>' +
    ' <a class="btn ao-hdr-btn" href="/api/ao/'+ao.id+'/export.pdf" target="_blank" title="Exporter en PDF">'+icon('file-text',14)+' Export PDF</a>';
  if (st === 'brouillon') {
    const dis = (lignes < 1 || fournis < 1) ? ' disabled' : '';
    actions += '<button class="btn btn-accent" type="button" id="btn-envoyer"'+dis+'>Envoyer aux fournisseurs</button>';
  } else if (st === 'envoyee') {
    // Fournisseurs ajoutés après le premier envoi (date_envoi IS NULL, statut='invite')
    const nonenvoyes = (d.fournisseurs||[]).filter(f => !f.date_envoi && f.statut === 'invite').length;
    if (nonenvoyes > 0) {
      actions += '<button class="btn btn-accent" type="button" id="btn-envoyer">Envoyer aux nouveaux ('+nonenvoyes+')</button>';
    }
  }
  if (st === 'envoyee') actions += '<button class="btn btn-accent" type="button" id="btn-cloturer">Clôturer l\'AO</button>';
  const navPager = buildNavPagerHtml(filteredAos(), ao.id, 'appel d\'offres');

  /* En portrait, la reference est deja dans la topbar : la repeter en gros
     titre coutait un ecran avant d'arriver aux onglets. Ne restent que le
     titre de l'AO et ce qui se lit en un coup d'oeil, en pastilles. */
  if (aoCartes()) {
    const chips = [
      statutBadge(st),
      ao.date_limite ? '<span class="msf-badge">Limite ' + escHtml(ao.date_limite) + '</span>' : '',
      '<span class="msf-badge">' + escHtml(d.nb_reponses) + '/' + fournis + ' réponses</span>',
      lignes ? '<span class="msf-badge">' + lignes + ' ligne' + (lignes > 1 ? 's' : '') + '</span>' : ''
    ].filter(Boolean).join('');
    return '<div class="ao-det-m">'+
        '<div class="ao-det-m-titre">'+escHtml(ao.titre||'')+'</div>'+
        '<div class="ao-det-m-chips">'+chips+'</div>'+
        (ao.responsable_email ? '<div class="ao-det-m-resp">'+escHtml(ao.responsable_email)+'</div>' : '')+
        (navPager ? '<div class="ao-det-m-pager">'+navPager+'</div>' : '')+
      '</div>'+
      '<div class="detail-actions">'+actions+'</div>'+
      aoTabsEtParamsHtml(ao, d);
  }

  return '<div class="breadcrumb"><a href="#" id="bc-list">Appels d\'offres</a> &gt; '+escHtml(ao.reference)+' — '+escHtml(ao.titre)+'</div>'+
    '<div class="detail-hdr"><h2>'+escHtml(ao.reference)+'</h2>'+statutBadge(st)+navPager+'</div>'+
    '<div class="detail-meta">'+escHtml(ao.titre)+'<br>Date limite : '+escHtml(ao.date_limite||'—')+' · Responsable : '+escHtml(ao.responsable_email||'—')+' · Réponses : '+escHtml(d.nb_reponses)+'</div>'+
    '<div class="detail-actions">'+actions+'</div>'+
    aoTabsEtParamsHtml(ao, d);
}

/* Une ligne produit, en carte.

   Sept colonnes qui se relisent de haut en bas. La quantite est le chiffre
   qu'on vient chercher : elle est en gros. Les series restent sous leur
   ligne, comme sur le tableau, parce qu'une serie n'existe pas seule. */
function aoLigneCarteHtml(l, canEditSeries, rang) {
  // La position vient de la base et commence a 0 sur les AO anciens :
  // « Ligne 0 » se lit comme un bug. Le rang d'affichage prend le relais.
  rang = (l.position != null && Number(l.position) > 0) ? l.position : rang;
  const series = Array.isArray(l.series) ? l.series : [];
  const nbS = series.length;
  const isOpen = S.openSeriesLignes && S.openSeriesLignes.has(l.id);
  const orphan = l.produit_introuvable
    ? '<span class="ao-orphan-badge" title="Aucun produit du catalogue ne porte cette référence.'
      + ' Le fournisseur ne recevra ni fiche technique ni BAT, et l\'envoi de l\'AO sera refusé.'
      + ' Créez le produit ou corrigez la ligne.">'+icon('alert-triangle',11)+' Produit introuvable</span>'
    : '';
  let badgeSeries = '';
  if (nbS > 0) {
    const sum = Number(l.series_qty_sum||0), q = Number(l.quantite||0);
    const ok = Math.abs(sum - q) < 0.5;
    badgeSeries = ' <span class="ao-series-badge'+(ok?'':' warn')+'" title="'+
      (ok?'Séries cohérentes':'Somme séries ≠ quantité ligne')+'">'+nbS+' série'+(nbS>1?'s':'')+
      (ok?'':' · Δ '+formatInt(sum-q))+'</span>';
  }

  let bloc = '';
  if (nbS > 0 || canEditSeries) {
    const chev = '<button class="ao-series-toggle btn-icon" data-id="'+l.id+'" '+
      'title="'+(isOpen?'Masquer les séries':(nbS?'Afficher les séries':'Ajouter une série'))+'" '+
      'aria-expanded="'+(isOpen?'true':'false')+'">'+icon(isOpen?'chevron-down':'chevron-right',16)+'</button>';
    bloc = '<div class="ao-lcarte-series">'+
      '<div style="display:flex;align-items:center;gap:8px">'+chev+
        '<span style="flex:1;font-size:12px;color:var(--muted)">'+
          (nbS ? nbS+' série'+(nbS>1?'s':'') : 'Aucune série')+'</span></div>';
    if (isOpen) {
      series.forEach(s => {
        bloc += '<div class="ao-lcarte-serie"><b>'+escHtml(s.libelle||'—')+
          (s.notes?' <span style="color:var(--muted);font-weight:400">· '+escHtml(s.notes)+'</span>':'')+'</b>'+
          '<span class="msf-num">'+escHtml(formatInt(s.quantite))+'</span>'+
          (canEditSeries
            ? '<button class="btn btn-ghost btn-sm btn-edit-serie" data-lid="'+l.id+'" data-sid="'+s.id+'">Modifier</button>'
            : '')+
          '</div>';
      });
      if (canEditSeries) {
        bloc += '<button class="btn btn-ghost btn-sm btn-add-serie" data-lid="'+l.id+'" '+
          'style="width:100%;min-height:44px;margin-top:6px">'+icon('plus',14)+' Ajouter une série</button>';
      }
    }
    bloc += '</div>';
  }

  const acts = canEditSeries
    ? '<div class="ao-lcarte-act">'+
        '<button class="btn btn-ghost btn-sm btn-edit-ligne" data-id="'+l.id+'">Modifier</button>'+
        '<button class="btn btn-ghost btn-sm btn-del-ligne" data-id="'+l.id+'">Supprimer</button></div>'
    : '';

  return '<article class="msf-card'+(l.produit_introuvable?' ao-ligne-orpheline':'')+'" data-lid="'+l.id+'">'+
    '<div class="msf-card-head">'+
      '<span class="msf-badge">Ligne '+escHtml(rang)+'</span>'+orphan+badgeSeries+'</div>'+
    '<div class="ao-lcarte-titre">'+
      '<a href="#" class="ao-ligne-ref-link" data-ref="'+escAttr(l.ref_produit||'')+'">'+
      escHtml(l.ref_produit)+'</a></div>'+
    '<dl style="margin:0">'+
      '<div class="msf-kv msf-kv--fort"><dt>Quantité d\'étiquettes</dt><dd>'+escHtml(formatInt(l.quantite))+
        ' <span style="font-size:11px;color:var(--muted);font-weight:600">'+escHtml(l.unite||'')+'</span></dd></div>'+
      '<div class="msf-kv"><dt>Client</dt><dd>'+escHtml(l.client_nom||'—')+'</dd></div>'+
      '<div class="msf-kv"><dt>Étiq. / bobine</dt><dd>'+formatInt(l.etiquettes_par_bobine)+'</dd></div>'+
      (l.notes ? '<div class="msf-kv"><dt>Notes</dt><dd style="font-weight:500">'+escHtml(l.notes)+'</dd></div>' : '')+
    '</dl>'+bloc+acts+'</article>';
}

function renderLignes() {
  const st = S.ao.statut;
  const canEditSeries = (st === 'brouillon' || st === 'envoyee');
  const lignes = S.detail.lignes || [];
  const rows = lignes.map(l => {
    const series = Array.isArray(l.series) ? l.series : [];
    const nbS = series.length;
    const isOpen = S.openSeriesLignes && S.openSeriesLignes.has(l.id);
    const chev = nbS > 0
      ? '<button class="ao-series-toggle btn-icon" data-id="'+l.id+'" title="'+(isOpen?'Masquer les séries':'Afficher les séries')+'" aria-expanded="'+(isOpen?'true':'false')+'">'+icon(isOpen?'chevron-down':'chevron-right',14)+'</button> '
      : (canEditSeries ? '<button class="ao-series-toggle btn-icon" data-id="'+l.id+'" title="Ajouter une série" aria-expanded="false">'+icon('chevron-right',14)+'</button> ' : '');
    const qtyTxt = escHtml(formatInt(l.quantite))+' '+escHtml(l.unite||'');
    let seriesBadge = '';
    if (nbS > 0) {
      const sum = Number(l.series_qty_sum||0);
      const q = Number(l.quantite||0);
      const ok = Math.abs(sum - q) < 0.5;
      seriesBadge = ' <span class="ao-series-badge'+(ok?'':' warn')+'" title="'+(ok?'Séries cohérentes':'Somme séries ≠ quantité ligne')+'">'+nbS+' série'+(nbS>1?'s':'')+(ok?'':' · Δ '+formatInt(sum-q))+'</span>';
    }
    const acts = canEditSeries
      ? '<button class="btn btn-ghost btn-sm btn-edit-ligne" data-id="'+l.id+'">Modifier</button> <button class="btn btn-ghost btn-sm btn-del-ligne" data-id="'+l.id+'">Supprimer</button>'
      : '';
    const refLink = '<a href="#" class="ao-ligne-ref-link" data-ref="'+escAttr(l.ref_produit||'')+'">'+escHtml(l.ref_produit)+'</a>';
    // Ligne orpheline : la référence ne correspond à aucun produit du catalogue.
    // Sans ce badge, la seule trace visible était un client et un étiq./bobine à
    // « — », qu'on lisait comme une fiche produit incomplète plutôt que comme un
    // produit absent. L'envoi de l'AO est refusé tant qu'il en reste une.
    const orphanBadge = l.produit_introuvable
      ? ' <span class="ao-orphan-badge" title="Aucun produit du catalogue ne porte cette référence.'
        + ' Le fournisseur ne recevra ni fiche technique ni BAT, et l\'envoi de l\'AO sera refusé.'
        + ' Créez le produit ou corrigez la ligne.">'+icon('alert-triangle',11)+' Produit introuvable</span>'
      : '';
    let mainRow = '<tr class="ao-ligne-row'+(l.produit_introuvable?' ao-ligne-orpheline':'')+'" data-lid="'+l.id+'"><td>'+escHtml(l.position)+'</td>'+
      '<td>'+chev+refLink+orphanBadge+seriesBadge+'</td>'+
      '<td>'+escHtml(l.client_nom||'—')+'</td>'+
      '<td>'+formatInt(l.etiquettes_par_bobine)+'</td>'+
      '<td>'+qtyTxt+'</td>'+
      '<td>'+escHtml(l.notes||'')+'</td>'+
      '<td>'+acts+'</td></tr>';
    if (isOpen) {
      let sBody = '';
      series.forEach((s, i) => {
        const editBtn = canEditSeries ? '<button class="btn btn-ghost btn-sm btn-edit-serie" data-lid="'+l.id+'" data-sid="'+s.id+'">Modifier</button> <button class="btn btn-ghost btn-sm btn-del-serie" data-lid="'+l.id+'" data-sid="'+s.id+'">Supprimer</button>' : '';
        sBody += '<tr class="ao-serie-sub"><td></td><td style="padding-left:32px;color:var(--text2)">'+icon('corner-down-right',12)+' <strong>'+escHtml(s.libelle||'—')+'</strong>'+(s.notes?' <span style="color:var(--muted);font-size:11px">· '+escHtml(s.notes)+'</span>':'')+'</td><td></td><td></td><td>'+escHtml(formatInt(s.quantite))+'</td><td></td><td>'+editBtn+'</td></tr>';
      });
      if (canEditSeries) {
        sBody += '<tr class="ao-serie-sub"><td></td><td colspan="6" style="padding-left:32px"><button class="btn btn-ghost btn-sm btn-add-serie" data-lid="'+l.id+'">'+icon('plus',12)+' Ajouter une série</button></td></tr>';
      }
      mainRow += sBody;
    }
    return mainRow;
  }).join('');
  const addBtn = (st==='brouillon')
    ? '<button class="btn btn-accent btn-sm" type="button" id="btn-add-ligne" style="margin-bottom:12px">'+icon('plus',14)+' Ajouter une ligne</button>'
    : '';
  if (aoCartes()) {
    const cartes = lignes.map((l, i) => aoLigneCarteHtml(l, canEditSeries, i + 1)).join('');
    return (addBtn ? '<div style="margin-bottom:12px">'+addBtn+'</div>' : '')+
      (cartes || '<div class="msf-empty">Aucune ligne</div>');
  }
  return '<div class="card">'+addBtn+
    '<table class="data-table ao-lignes-table"><thead><tr><th>#</th><th>Réf.</th><th>Client</th><th>Étiq. / bobine</th><th>Qté d\'étiquettes</th><th>Notes</th><th></th></tr></thead><tbody>'+
    (rows||'<tr><td colspan="7" style="color:var(--muted)">Aucune ligne</td></tr>')+'</tbody></table></div>';
}

// ── Engagement fournisseur (email ouvert / portail consulte) ──
//
// Délibérément en deux signaux distincts, et non en un seul statut : ils n'ont
// pas la même valeur de preuve. Le portail est certain (personne n'ouvre cette
// page par hasard) ; l'ouverture d'email est un INDICE — Outlook bloque les
// images par défaut (faux négatif), Apple Mail et les passerelles antispam les
// préchargent (faux positif, filtré côté serveur par ao_evenements). Les fondre
// en « vu / pas vu » donnerait une certitude qu'on n'a pas.
function depuisDate(s) {
  if (!s) return '';
  const d = new Date(String(s).replace(' ', 'T'));
  if (isNaN(d)) return '';
  const min = Math.floor((Date.now() - d.getTime()) / 60000);
  if (min < 1) return "à l'instant";
  if (min < 60) return 'il y a ' + min + ' min';
  const h = Math.floor(min / 60);
  if (h < 24) return 'il y a ' + h + ' h';
  const j = Math.floor(h / 24);
  return 'il y a ' + j + ' j';
}

function engagementCell(f) {
  const e = f.engagement || {};
  if (!f.date_envoi) return '<span style="color:var(--muted)">—</span>';
  let out = '';
  const nbMail = e.nb_ouvertures_email || 0;
  if (nbMail > 0) {
    out += '<span class="eng-chip eng-on" title="Dernière ouverture : '+escAttr(e.email_ouvert_dernier||'')+'">'+
      'Email ouvert'+(nbMail > 1 ? ' ×'+nbMail : '')+'</span>';
  } else if (e.ouvertures_ecartees > 0) {
    // Le motif est affiché, pas seulement compté : « non confirmée » sans
    // raison oblige à ouvrir la timeline pour comprendre.
    const pourquoi = e.motif_ecarte ? ' — ' + e.motif_ecarte : '';
    out += '<span class="eng-chip eng-doubt" title="'+escAttr(e.ouvertures_ecartees +
      ' chargement(s) du pixel écarté(s)' + pourquoi)+'">Ouverture non confirmée</span>';
  } else {
    out += '<span class="eng-chip eng-off">Pas d\'ouverture détectée</span>';
  }
  const nbP = e.nb_visites_portail || 0;
  if (nbP > 0) {
    out += ' <span class="eng-chip eng-strong">Portail'+(nbP > 1 ? ' ×'+nbP : '')+'</span>';
  }
  const dernier = e.dernier_signal;
  if (dernier) out += '<div class="eng-when">'+escHtml(depuisDate(dernier))+'</div>';
  return out;
}

function renderFournisseurs() {
  const ao = S.ao;
  const fournis = S.detail.fournisseurs || [];
  const base = (BASE_URL || window.location.origin).replace(/\/$/,'');
  let rows = fournis.map(f => {
    const lien = base+'/portail/ao/'+f.token;
    const nb = S.nonLus[String(f.id)] || 0;
    const unreadBadge = nb > 0
      ? ' <span style="background:var(--danger);color:#fff;font-size:10px;padding:1px 6px;border-radius:999px;font-weight:700;display:inline-block">'+escHtml(nb)+' msg</span>'
      : '';
    // Actions en icones : cinq boutons libelles debordaient sur deux lignes et
    // ecrasaient les colonnes de dates. `title` + `aria-label` gardent
    // l'action nommee au survol et pour les lecteurs d'ecran.
    const actBtn = (cls, ico, libelle, attr) =>
      '<button class="btn-icon '+cls+'" '+attr+' title="'+escAttr(libelle)+'" aria-label="'+escAttr(libelle)+'">'+icon(ico,14)+'</button>';
    let act = actBtn('btn-copy', 'copy', 'Copier le lien portail', 'data-token="'+escAttr(f.token)+'"')+
      actBtn('btn-msg', 'message-square', 'Messagerie'+(nb > 0 ? ' — '+nb+' non lu(s)' : ''), 'data-id="'+f.id+'"');
    if (f.date_envoi) act += actBtn('btn-tl', 'activity', 'Suivi d\'engagement', 'data-id="'+f.id+'"');
    if (f.statut !== 'repondu') act += actBtn('btn-edit-f', 'edit', 'Modifier', 'data-id="'+f.id+'"');
    if (f.statut !== 'repondu') act += actBtn('btn-del-f', 'trash', 'Supprimer', 'data-id="'+f.id+'"');
    act = '<div style="display:flex;gap:6px;justify-content:flex-end;white-space:nowrap">'+act+'</div>';
    return '<tr><td>'+escHtml(f.nom_fournisseur)+'</td><td>'+escHtml(f.email_contact)+'</td><td>'+fourniBadge(f.statut)+unreadBadge+'</td>'+
      '<td>'+engagementCell(f)+'</td>'+
      '<td>'+escHtml(f.date_envoi||'—')+'</td><td>'+escHtml(f.date_reponse||'—')+'</td><td>'+act+'</td></tr>';
  }).join('');
  const ajouter = ao.statut !== 'cloturee'
    ? '<button class="btn btn-accent btn-sm" id="btn-add-f" style="margin-bottom:12px">'+icon('plus',14)+' Ajouter un fournisseur</button>'
    : '';

  if (aoCartes()) {
    /* Les deux signaux d'engagement restent distincts : le portail est
       certain, l'ouverture d'email n'est qu'un indice. Les fondre en
       « vu / pas vu » donnerait une certitude qu'on n'a pas. */
    const cartes = fournis.map(f => {
      const nb = S.nonLus[String(f.id)] || 0;
      const e = f.engagement || {};
      let eng = '';
      if (f.date_envoi) {
        const nbMail = e.nb_ouvertures_email || 0;
        if (nbMail > 0) {
          eng += '<span class="eng-chip eng-on" title="Dernière ouverture : '+escAttr(e.email_ouvert_dernier||'')+'">Email ouvert'+(nbMail>1?' ×'+nbMail:'')+'</span>';
        } else if (e.ouvertures_ecartees > 0) {
          const pourquoi = e.motif_ecarte ? ' — ' + e.motif_ecarte : '';
          eng += '<span class="eng-chip eng-doubt" title="'+escAttr(e.ouvertures_ecartees+
            ' chargement(s) du pixel écarté(s)'+pourquoi)+'">Ouverture non confirmée</span>';
        } else {
          eng += '<span class="eng-chip eng-off">Pas d\'ouverture détectée</span>';
        }
        const nbP = e.nb_visites_portail || 0;
        if (nbP > 0) eng += '<span class="eng-chip eng-strong">Portail'+(nbP>1?' ×'+nbP:'')+'</span>';
        if (e.dernier_signal) eng += '<span class="eng-chip eng-off">'+escHtml(depuisDate(e.dernier_signal))+'</span>';
      }
      let act = '<button class="btn btn-ghost btn-sm btn-msg" data-id="'+f.id+'">'+icon('message-square',15)+' Messagerie'+
        (nb>0?' ('+nb+')':'')+'</button>'+
        '<button class="btn-icon btn-copy" data-token="'+escAttr(f.token)+'" title="Copier le lien portail" aria-label="Copier le lien portail">'+icon('copy',16)+'</button>';
      if (f.date_envoi) act += '<button class="btn-icon btn-tl" data-id="'+f.id+'" title="Suivi d\'engagement" aria-label="Suivi d\'engagement">'+icon('activity',16)+'</button>';
      if (f.statut !== 'repondu') {
        act += '<button class="btn-icon btn-edit-f" data-id="'+f.id+'" title="Modifier" aria-label="Modifier">'+icon('edit',16)+'</button>'+
               '<button class="btn-icon btn-del-f" data-id="'+f.id+'" title="Supprimer" aria-label="Supprimer">'+icon('trash',16)+'</button>';
      }
      return '<article class="msf-card">'+
        '<div class="msf-card-head">'+
          '<span class="msf-card-title">'+escHtml(f.nom_fournisseur)+'</span>'+
          fourniBadge(f.statut)+
          (nb>0?'<span class="msf-badge msf-badge--danger">'+escHtml(nb)+' msg</span>':'')+'</div>'+
        '<div class="msf-card-sub"><span>'+escHtml(f.email_contact)+'</span></div>'+
        (eng ? '<div class="ao-fcarte-eng">'+eng+'</div>' : '')+
        '<div class="msf-card-sub" style="margin-top:8px">'+
          '<span>Envoi '+escHtml(f.date_envoi||'—')+'</span>'+
          '<span>Réponse '+escHtml(f.date_reponse||'—')+'</span></div>'+
        '<div class="ao-fcarte-act">'+act+'</div>'+
        '</article>';
    }).join('');
    return (ajouter ? '<div>'+ajouter+'</div>' : '')+
      (cartes || '<div class="msf-empty">Aucun fournisseur</div>');
  }

  return '<div class="card">'+ajouter+
    '<table class="data-table"><thead><tr><th>Nom</th><th>Email</th><th>Statut</th><th>Engagement</th><th>Envoi</th><th>Réponse</th><th></th></tr></thead><tbody>'+
    (rows||'<tr><td colspan="7" style="color:var(--muted)">Aucun fournisseur</td></tr>')+'</tbody></table></div>';
}

// ── Timeline d'un fournisseur ──
async function openTimelineModal(fid) {
  const m = document.getElementById('mroot');
  if (!m) return;
  m.innerHTML = '';
  const ov = document.createElement('div'); ov.className = 'modal-overlay';
  const box = document.createElement('div'); box.className = 'modal';
  box.style.maxWidth = '560px';
  box.innerHTML = '<h3 style="margin:0 0 14px">Suivi fournisseur</h3>'+
    '<div id="tl-body" style="color:var(--muted);font-size:13px">Chargement…</div>'+
    '<div style="margin-top:18px;text-align:right"><button class="btn btn-ghost" id="tl-close">Fermer</button></div>';
  ov.appendChild(box); m.appendChild(ov);
  ov.addEventListener('click', (ev) => { if (ev.target === ov) closeModal(); });
  document.getElementById('tl-close').onclick = closeModal;

  try {
    const d = await api('/api/ao/'+S.ao.id+'/fournisseurs/'+fid+'/evenements');
    const evts = d.evenements || [];
    const head = '<div style="font-size:13px;color:var(--text);font-weight:600;margin-bottom:2px">'+
      escHtml(d.fournisseur && d.fournisseur.nom || '')+'</div>'+
      '<div style="font-size:12px;color:var(--muted);margin-bottom:14px">'+
      escHtml(d.fournisseur && d.fournisseur.email || '')+'</div>';
    let body;
    if (!evts.length) {
      body = '<div style="color:var(--muted);font-size:13px">Aucun événement enregistré.</div>';
    } else {
      body = '<div class="tl">'+evts.map(e => {
        const cls = e.fiable ? '' : ' tl-doubt';
        // Un événement RETENU peut aussi porter un motif (proxy de webmail) :
        // l'info est utile, elle ne doit pas disparaître de la timeline.
        const motif = !e.fiable
          ? '<div class="tl-motif">Écarté — '+escHtml(e.motif||'signal non fiable')+'</div>'
          : (e.motif ? '<div class="tl-motif tl-motif-ok">'+escHtml(e.motif)+'</div>' : '');
        return '<div class="tl-row'+cls+'">'+
          '<div class="tl-dot"></div>'+
          '<div class="tl-main"><div class="tl-lib">'+escHtml(e.libelle)+'</div>'+
          '<div class="tl-meta">'+escHtml(e.date||'')+' · '+escHtml(e.canal||'')+'</div>'+
          motif+'</div></div>';
      }).join('')+'</div>'+
      '<div class="tl-note">Une ouverture d\'email n\'est pas une preuve de lecture : les images sont '+
      'bloquées par défaut dans Outlook (ouverture invisible) et préchargées par Apple Mail et '+
      'les filtres antispam (ouverture fictive, écartée ci-dessus). La consultation du portail, elle, est certaine.</div>';
    }
    document.getElementById('tl-body').innerHTML = head + body;
  } catch (e) {
    document.getElementById('tl-body').innerHTML =
      '<div style="color:var(--danger);font-size:13px">'+escHtml(e.message||'Erreur')+'</div>';
  }
}






// ── Cloture AO avec picker fournisseur retenu ──
async function openCloturerAoModal() {
  const ao = S.ao;
  const d = S.detail;
  const fournis = (d && d.fournisseurs) || [];
  const rep = fournis.filter(f => f.statut === 'repondu');
  const m = document.getElementById('mroot');
  if (!m) return;
  m.innerHTML = '';
  const ov = document.createElement('div'); ov.className = 'modal-overlay';
  const box = document.createElement('div'); box.className = 'modal';
  const hasReponses = rep.length > 0;
  let html = '<h3>Cloturer l\'appel d\'offres</h3>' +
    '<p style="font-size:12px;color:var(--muted);margin-bottom:14px">Cloture le AO et notifie optionnellement le fournisseur retenu par email.</p>';
  if (hasReponses) {
    html += '<div class="field"><label>Fournisseur retenu (optionnel)</label>' +
      '<select id="m-retenu"><option value="">— Aucun (juste cloturer) —</option>';
    rep.forEach(f => {
      html += '<option value="' + f.id + '">' + escHtml(f.nom_fournisseur) + ' &lt;' + escHtml(f.email_contact) + '&gt;</option>';
    });
    html += '</select></div>' +
      '<div class="field"><label>Message personnalise (optionnel)</label>' +
      '<textarea id="m-msg" rows="3" placeholder="Ajoute un message qui sera insere dans l\'email au fournisseur retenu."></textarea></div>';
  } else {
    html += '<p class="sub" style="color:var(--muted)">Aucun fournisseur n\'a repondu pour l\'instant — la cloture ne notifiera personne.</p>';
  }
  html += '<div class="modal-actions">' +
    '<button class="btn btn-ghost" id="m-cancel">Annuler</button>' +
    '<button class="btn btn-accent" id="m-ok">Cloturer</button></div>';
  box.innerHTML = html;
  ov.appendChild(box); m.appendChild(ov);
  document.getElementById('m-cancel').onclick = closeModal;
  document.getElementById('m-ok').onclick = async () => {
    const retenu = hasReponses ? (document.getElementById('m-retenu').value || null) : null;
    const msg = hasReponses ? (document.getElementById('m-msg').value.trim() || null) : null;
    try {
      await api('/api/ao/' + ao.id + '/cloturer', {
        method: 'PATCH', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({fournisseur_retenu_id: retenu ? parseInt(retenu, 10) : null, message_perso: msg})
      });
      closeModal();
      showToast('AO cloture' + (retenu ? ' — email envoye au fournisseur retenu' : '') + '.', 'success');
      await loadDetail(ao.id); render();
    } catch (e) { showToast(e.message || 'Erreur', 'danger'); }
  };
}

// ── Wizard creation AO en 3 etapes ──
function openQuickProduitModal(onCreated) {
  // Modal nestable qui se pose sur tout (wizard inclus) via z-index eleve
  const existing = document.getElementById('quick-produit-modal');
  if (existing) existing.remove();

  const overlay = document.createElement('div');
  overlay.id = 'quick-produit-modal';
  overlay.style.cssText = 'position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,.55);z-index:99999;display:flex;align-items:flex-start;justify-content:center;padding-top:80px;overflow-y:auto';

  const modal = document.createElement('div');
  modal.style.cssText = 'background:var(--card);border:1px solid var(--border);border-radius:12px;padding:20px 24px;width:min(520px,92vw);box-shadow:0 20px 60px rgba(0,0,0,.35);color:var(--text)';
  modal.innerHTML = '<h3 style="margin:0 0 14px 0;font-size:16px;font-weight:700">Nouveau produit</h3>'+
    '<div style="margin-bottom:12px"><label style="font-size:12px;font-weight:600;color:var(--text2);display:block;margin-bottom:4px">Reference *</label>'+
    '<input id="qp-ref" type="text" placeholder="Ex: 1145/0050" style="width:100%;padding:8px 10px;font-size:14px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);box-sizing:border-box;font-family:inherit" autocomplete="off"></div>'+
    '<div style="margin-bottom:12px"><label style="font-size:12px;font-weight:600;color:var(--text2);display:block;margin-bottom:4px">Designation</label>'+
    '<input id="qp-des" type="text" placeholder="Ex: Etiquettes 101,6x152,4mm" style="width:100%;padding:8px 10px;font-size:14px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);box-sizing:border-box;font-family:inherit" autocomplete="off"></div>'+
    '<div style="margin-bottom:12px"><label style="font-size:12px;font-weight:600;color:var(--text2);display:block;margin-bottom:4px">Client (optionnel)</label>'+
    '<div style="position:relative">'+
    '<input id="qp-client-search" type="text" placeholder="Tape un nom (min 2 lettres)..." autocomplete="off" style="width:100%;padding:8px 10px;font-size:14px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);box-sizing:border-box;font-family:inherit">'+
    '<div id="qp-client-results" style="display:none;position:absolute;left:0;right:0;top:100%;background:var(--card);border:1px solid var(--border);border-radius:0 0 8px 8px;max-height:180px;overflow:auto;z-index:2"></div>'+
    '<div id="qp-client-selected" style="display:none;margin-top:6px;padding:6px 10px;background:var(--accent-bg,color-mix(in srgb,var(--accent,#22d3ee) 8%,transparent));border:1px solid var(--border);border-radius:8px;font-size:13px"></div>'+
    '</div></div>'+
    '<div style="margin-bottom:16px"><label style="font-size:12px;font-weight:600;color:var(--text2);display:block;margin-bottom:4px">Unite</label>'+
    '<select id="qp-unite" style="width:100%;padding:8px 10px;font-size:14px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-family:inherit">'+
    '<option value="unite">unite</option><option value="etiquettes">etiquettes</option><option value="bobine">bobine</option><option value="palette">palette</option>'+
    '</select></div>'+
    '<div style="display:flex;justify-content:flex-end;gap:8px">'+
    '<button type="button" id="qp-cancel" class="btn btn-ghost">Annuler</button>'+
    '<button type="button" id="qp-save" class="btn btn-accent">Creer</button>'+
    '</div>';
  overlay.appendChild(modal);
  document.body.appendChild(overlay);

  let selectedClient = null;
  const cleanup = () => overlay.remove();

  document.getElementById('qp-cancel').onclick = () => { cleanup(); };
  overlay.onclick = (e) => { if (e.target === overlay) cleanup(); };

  // Client picker inline
  const searchInp = document.getElementById('qp-client-search');
  const resultsDiv = document.getElementById('qp-client-results');
  const selectedDiv = document.getElementById('qp-client-selected');
  let searchTimer = null;
  searchInp.addEventListener('input', () => {
    const q = searchInp.value.trim();
    clearTimeout(searchTimer);
    if (q.length < 2) { resultsDiv.style.display = 'none'; return; }
    searchTimer = setTimeout(async () => {
      try {
        const rows = await api('/api/ao/picker/clients?search=' + encodeURIComponent(q) + '&limit=15');
        if (!rows || !rows.length) {
          resultsDiv.innerHTML = '<div style="padding:8px 10px;color:var(--muted);font-size:12px">Aucun client</div>';
          resultsDiv.style.display = 'block';
          return;
        }
        resultsDiv.innerHTML = rows.map(c => {
          const label = c.raison_sociale || c.nom || ('Client #' + c.id);
          return '<div class="qp-cli-row" data-cid="'+c.id+'" data-label="'+escAttr(label)+'" style="padding:8px 10px;cursor:pointer;font-size:12px;border-bottom:1px solid var(--border)"><strong>'+escHtml(label)+'</strong></div>';
        }).join('');
        resultsDiv.style.display = 'block';
        resultsDiv.querySelectorAll('.qp-cli-row').forEach(row => {
          row.onclick = () => {
            selectedClient = {id: parseInt(row.dataset.cid, 10), label: row.dataset.label};
            selectedDiv.innerHTML = '<strong>' + escHtml(selectedClient.label) + '</strong> <button type="button" id="qp-cli-clear" style="border:none;background:transparent;color:var(--danger);cursor:pointer;padding:0 4px">x</button>';
            selectedDiv.style.display = 'block';
            searchInp.style.display = 'none';
            resultsDiv.style.display = 'none';
            document.getElementById('qp-cli-clear').onclick = () => {
              selectedClient = null;
              selectedDiv.style.display = 'none';
              searchInp.style.display = '';
              searchInp.value = '';
            };
          };
        });
      } catch(e) {
        resultsDiv.innerHTML = '<div style="padding:8px 10px;color:var(--danger);font-size:12px">Erreur: '+escHtml(e.message||String(e))+'</div>';
        resultsDiv.style.display = 'block';
      }
    }, 220);
  });

  document.getElementById('qp-save').onclick = async () => {
    const ref = (document.getElementById('qp-ref').value || '').trim();
    const designation = (document.getElementById('qp-des').value || '').trim();
    const unite = document.getElementById('qp-unite').value || 'unite';
    if (!ref) { showToast('Reference obligatoire.', 'danger'); return; }
    const saveBtn = document.getElementById('qp-save');
    saveBtn.disabled = true;
    try {
      const body = {ref: ref, designation: designation || ref, unite: unite};
      if (selectedClient) body.client_id = selectedClient.id;
      const created = await api('/api/ao/produits', {
        method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify(body)
      });
      try { await loadProduits(); } catch(e) {}
      showToast('Produit ' + (created.ref || ref) + ' cree.', 'success');
      cleanup();
      if (typeof onCreated === 'function') onCreated(created);
    } catch(e) {
      showToast(e.message || 'Erreur creation produit.', 'danger');
      saveBtn.disabled = false;
    }
  };

  // Focus ref field
  setTimeout(() => document.getElementById('qp-ref')?.focus(), 50);
}

async function openCreateAoWizard(initialState) {
  const m = document.getElementById('mroot');
  if (!m) return;
  m.innerHTML = '';
  const ov = document.createElement('div'); ov.className = 'modal-overlay';
  const box = document.createElement('div'); box.className = 'modal modal-wide wizard-ao';
  box.style.maxWidth = '760px';
  box.style.width = '92vw';

  let state;
  const _hasValidInitial = initialState && Array.isArray(initialState.lignes) && initialState.info;
  if (_hasValidInitial) {
    state = initialState;
    if (typeof state.step !== 'number') state.step = 2;
  } else {
    state = {
    step: 1,
    info: {
      titre: '',
      description: '',
      date_limite: '',
      responsable_email: (S.user && S.user.email) || '',
      client_id: null,
      client_label: '',
    },
    lignes: [{ ref_produit: '', designation: '', quantite: '', unite: 'etiquettes', notes: '' }],
    // fournisseurs: liste d'objets ajoutes {nom_fournisseur, email_contact, langue, fournisseur_id?, fournisseur_contact_id?}
    fournisseurs: [],
    availableFournisseurs: [],
    availableProduits: S.produits || [],
    selectedContactKeys: new Set(),
    manualFourni: { nom: '', email: '', langue: 'fr' },
    _autoP: false,
    showFournisAll: false,  // par défaut : masquer les fournisseurs sans contact enregistré
    };
  }

  // Charge fournisseurs+contacts et produits en parallele (skip si etat existant)
  if (!_hasValidInitial) {
    try {
      const [fours] = await Promise.all([
        api('/api/ao/picker/fournisseurs-with-contacts'),
      ]);
      state.availableFournisseurs = fours || [];
    } catch (e) {
      showToast('Erreur chargement donnees: ' + (e.message || e), 'danger');
    }
    // Auto-preselect contacts principaux
    state.availableFournisseurs.forEach(f => (f.contacts || []).forEach(c => {
      if (c.is_principal) state.selectedContactKeys.add(f.id + ':' + c.id);
    }));
  }

  function renderStepIndicator() {
    const steps = ['Infos AO', 'Produits', 'Fournisseurs'];
    // Style breadcrumb avec fleches (chevron) — pas de bordures type boutons
    let html = '<div style="display:flex;align-items:center;margin-bottom:20px;font-size:14px;user-select:none">';
    steps.forEach((label, i) => {
      const n = i + 1;
      const isActive = state.step === n;
      const isDone = state.step > n;
      const color = isActive ? 'var(--accent)' : (isDone ? 'var(--ok)' : 'var(--muted)');
      const weight = isActive ? '700' : (isDone ? '600' : '500');
      const badge = isDone
        ? '<span style="display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;border-radius:50%;background:var(--ok);color:#fff;font-size:11px;margin-right:8px">✓</span>'
        : '<span style="display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;border-radius:50%;background:' + (isActive ? 'var(--accent)' : 'transparent') + ';color:' + (isActive ? '#fff' : color) + ';border:' + (isActive ? 'none' : '1.5px solid ' + color) + ';font-size:11px;font-weight:700;margin-right:8px">' + n + '</span>';
      html += '<span style="display:inline-flex;align-items:center;color:' + color + ';font-weight:' + weight + '">' + badge + label + '</span>';
      if (i < steps.length - 1) {
        html += '<span style="margin:0 12px;color:var(--muted);font-size:16px">›</span>';
      }
    });
    html += '</div>';
    return html;
  }

  function renderStep1() {
    const info = state.info;
    const clientBtn = info.client_id
      ? '<div style="display:flex;align-items:center;gap:8px;padding:6px 10px;background:var(--bg);border:1px solid var(--border);border-radius:8px"><strong>' + escHtml(info.client_label || '') + '</strong>' +
        '<button type="button" class="btn btn-ghost btn-sm" id="w-client-clear" style="padding:2px 8px">×</button></div>'
      : '<div style="position:relative">' +
        '<input type="text" id="w-client-search" placeholder="Tape un nom de client (min 2 lettres)..." autocomplete="off" style="width:100%">' +
        '<div id="w-client-results" style="display:none;position:absolute;left:0;right:0;top:100%;background:var(--card);border:1px solid var(--border);border-radius:0 0 8px 8px;max-height:200px;overflow:auto;z-index:20"></div>' +
        '</div>';
    return '<p style="font-size:12px;color:var(--muted);margin-bottom:14px;font-style:italic">Le titre est généré automatiquement à partir des produits sélectionnés à l\'étape suivante.</p>' +
      '<div class="field"><label>Client (optionnel)</label>' + clientBtn + '</div>' +
      '<div class="field"><label>Description</label>' +
      '<textarea id="w-desc" rows="3" placeholder="Contexte, contraintes...">' + escHtml(info.description) + '</textarea></div>' +
      '<div class="form-row">' +
      '<div class="field"><label>Date limite</label>' +
      '<input type="date" id="w-limite" value="' + escAttr(info.date_limite) + '"></div>' +
      '<div class="field"><label>Email responsable *</label>' +
      '<input type="email" id="w-email" value="' + escAttr(info.responsable_email) + '"></div>' +
      '</div>';
  }

  function renderStep2() {
    const prodOpts = '<option value="">— saisie manuelle —</option>' +
      '<option value="__CREATE__">+ Creer un nouveau produit</option>' +
      (state.availableProduits || []).map(p =>
        '<option value="' + p.id + '">' + escHtml(p.ref) + ' — ' + escHtml(p.designation) + '</option>'
      ).join('');
    let html = '<p style="font-size:13px;color:var(--muted);margin-bottom:10px">Ajoute une ou plusieurs lignes produits. Le champ <strong>Ref produit</strong> et la <strong>quantite</strong> sont obligatoires.</p>' +
      '<div style="overflow-x:auto"><table style="width:100%;font-size:12px">' +
      '<thead><tr>' +
      '<th style="text-align:left;padding:4px;color:var(--muted)">Catalogue</th>' +
      '<th style="text-align:left;padding:4px;color:var(--muted)">Ref *</th>' +
      '<th style="text-align:left;padding:4px;color:var(--muted)">Designation</th>' +
      '<th style="text-align:left;padding:4px;color:var(--muted)">Qte *</th>' +
      '<th style="text-align:left;padding:4px;color:var(--muted)">Notes</th>' +
      '<th></th></tr></thead><tbody>';
    state.lignes.forEach((ln, i) => {
      html += '<tr class="w-ligne-row" data-idx="' + i + '">' +
        '<td style="padding:2px"><select class="w-l-pick" style="width:100%;font-size:11px">' + prodOpts + '</select></td>' +
        '<td style="padding:2px"><input class="w-l-ref" value="' + escAttr(ln.ref_produit) + '" style="width:100%;font-size:11px"></td>' +
        '<td style="padding:2px"><input class="w-l-des" value="' + escAttr(ln.designation) + '" style="width:100%;font-size:11px"></td>' +
        '<td style="padding:2px"><input class="w-l-qte" type="number" step="1" min="0" value="' + escAttr(ln.quantite) + '" style="width:80px;font-size:11px"></td>' +
        '<td style="padding:2px"><input class="w-l-notes" value="' + escAttr(ln.notes || '') + '" style="width:100%;font-size:11px"></td>' +
        '<td style="padding:2px"><button type="button" class="btn btn-ghost btn-sm w-l-del" style="font-size:11px;padding:2px 8px" title="Supprimer">×</button></td>' +
        '</tr>';
    });
    html += '</tbody></table></div>' +
      '<button type="button" class="btn btn-ghost btn-sm" id="w-l-add" style="margin-top:8px">+ Ajouter une ligne</button>';
    return html;
  }

  function renderStep3() {
    const allFours = state.availableFournisseurs;
    const withContacts = allFours.filter(f => (f.contacts || []).length > 0);
    const withoutContacts = allFours.filter(f => !((f.contacts || []).length));
    const showAll = !!state.showFournisAll;
    const fours = showAll ? allFours : withContacts;
    const nManualAdded = state.fournisseurs.filter(f => !f.fournisseur_id).length;
    let filterBar = '';
    if (withoutContacts.length > 0) {
      const label = showAll
        ? 'Masquer les ' + withoutContacts.length + ' fournisseur' + (withoutContacts.length > 1 ? 's' : '') + ' sans contact'
        : 'Afficher les ' + withoutContacts.length + ' fournisseur' + (withoutContacts.length > 1 ? 's' : '') + ' sans contact';
      filterBar = '<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:8px">' +
        '<p style="font-size:13px;color:var(--muted);margin:0">Selectionne au moins un contact fournisseur.</p>' +
        '<button type="button" class="btn btn-ghost btn-sm" id="w-toggle-empty" style="font-size:11px;padding:4px 10px">' + escHtml(label) + '</button>' +
        '</div>';
    } else {
      filterBar = '<p style="font-size:13px;color:var(--muted);margin-bottom:10px">Selectionne au moins un contact fournisseur.</p>';
    }
    let html = filterBar +
      '<div style="max-height:300px;overflow:auto;border:1px solid var(--border);border-radius:8px;padding:6px">';
    if (!fours.length) {
      const msg = allFours.length
        ? 'Aucun fournisseur avec contact enregistre. Ajoute un contact depuis le carnet fournisseurs ou utilise la saisie manuelle ci-dessous.'
        : 'Aucun fournisseur enregistre en base. Utilise la saisie manuelle ci-dessous.';
      html += '<div style="padding:20px;color:var(--muted);text-align:center;font-size:12px;line-height:1.5">' + escHtml(msg) + '</div>';
    } else {
      fours.forEach(f => {
        const contacts = f.contacts || [];
        html += '<div style="padding:6px 8px;border-bottom:1px solid var(--border)">' +
          '<div style="font-weight:600;font-size:12px">' + escHtml(f.nom) +
          (f.ville ? ' <span style="font-size:10px;color:var(--muted)">' + escHtml(f.ville) + '</span>' : '') +
          '</div>';
        if (!contacts.length) {
          html += '<div style="font-size:11px;color:var(--muted);margin:2px 0">Aucun contact enregistre.</div>';
        } else {
          contacts.forEach(c => {
            const key = f.id + ':' + c.id;
            const emails = (c.emails || []).join(', ');
            const principal = c.is_principal ? ' <span style="font-size:10px;color:var(--accent)">★</span>' : '';
            html += '<label style="display:flex;align-items:center;gap:6px;padding:2px 0;font-size:11px;cursor:pointer">' +
              '<input type="checkbox" class="w-fc" data-key="' + escAttr(key) + '"' + (state.selectedContactKeys.has(key) ? ' checked' : '') + '>' +
              '<span><strong>' + escHtml(c.nom || '—') + '</strong>' + principal +
              (emails ? ' <span style="color:var(--muted)">· ' + escHtml(emails) + '</span>' : '') + '</span></label>';
          });
        }
        html += '</div>';
      });
    }
    html += '</div>';
    html += '<div style="margin-top:12px;padding:10px;border:1px dashed var(--border);border-radius:8px">' +
      '<div style="font-size:12px;font-weight:600;margin-bottom:8px">Ou ajouter un contact manuel</div>' +
      '<div class="form-row">' +
      '<div class="field"><label style="font-size:11px">Nom / societe</label><input class="w-mf-nom" value="' + escAttr(state.manualFourni.nom) + '" placeholder="Nom fournisseur"></div>' +
      '<div class="field"><label style="font-size:11px">Email</label><input type="email" class="w-mf-email" value="' + escAttr(state.manualFourni.email) + '"></div>' +
      '</div>' +
      '<div class="form-row" style="align-items:end">' +
      '<div class="field"><label style="font-size:11px">Langue</label>' +
      '<select class="w-mf-langue"><option value="fr"' + (state.manualFourni.langue === 'fr' ? ' selected' : '') + '>FR</option>' +
      '<option value="en"' + (state.manualFourni.langue === 'en' ? ' selected' : '') + '>EN</option></select></div>' +
      '<div class="field"><button type="button" class="btn btn-ghost btn-sm" id="w-mf-add">+ Ajouter ce contact</button></div>' +
      '</div>';
    if (nManualAdded > 0) {
      html += '<ul style="font-size:11px;color:var(--muted);margin:8px 0 0;padding-left:18px">' +
        state.fournisseurs.filter(f => !f.fournisseur_id).map(f =>
          '<li>' + escHtml(f.nom_fournisseur) + ' — ' + escHtml(f.email_contact) + '</li>'
        ).join('') + '</ul>';
    }
    html += '</div>';
    return html;
  }

  function commitStep1FromDOM() {
    // Titre auto-généré : plus de champ dans le wizard
    state.info.description = (document.getElementById('w-desc')?.value || '').trim();
    state.info.date_limite = document.getElementById('w-limite')?.value || '';
    state.info.responsable_email = (document.getElementById('w-email')?.value || '').trim();
  }
  function computeAutoTitre() {
    // Titre = concaténation compacte des refs pour le fallback DB.
    // L'affichage détaillé (une ligne par ref) se fait côté renderList via lignes_summary.
    const refs = (state.lignes || [])
      .map(l => (l.ref_produit || '').trim())
      .filter(Boolean);
    if (!refs.length) return 'Nouvel appel d\'offres';
    return refs.join(' · ');
  }
  function commitStep2FromDOM() {
    const rows = box.querySelectorAll('.w-ligne-row');
    state.lignes = [];
    rows.forEach(row => {
      state.lignes.push({
        ref_produit: (row.querySelector('.w-l-ref')?.value || '').trim(),
        // Le produit choisi dans le catalogue est transmis par son id : la ligne
        // reste rattachée même si sa référence change par la suite.
        produit_id: (row.querySelector('.w-l-pick')?.value || '') || null,
        designation: (row.querySelector('.w-l-des')?.value || '').trim(),
        quantite: (row.querySelector('.w-l-qte')?.value || '').trim(),
        unite: 'etiquettes',
        notes: (row.querySelector('.w-l-notes')?.value || '').trim(),
      });
    });
  }
  function commitStep3ManualFromDOM() {
    const nom = (box.querySelector('.w-mf-nom')?.value || '').trim();
    const email = (box.querySelector('.w-mf-email')?.value || '').trim();
    const langue = box.querySelector('.w-mf-langue')?.value || 'fr';
    state.manualFourni = { nom, email, langue };
  }

  function validateStep(n) {
    if (n === 1) {
      if (!state.info.responsable_email) return 'Email responsable obligatoire.';
    }
    if (n === 2) {
      const valid = state.lignes.filter(l => l.ref_produit && l.quantite);
      if (!valid.length) return 'Ajoute au moins une ligne avec ref produit et quantite.';
    }
    if (n === 3) {
      if (!state.selectedContactKeys.size && !state.fournisseurs.length) {
        return 'Selectionne au moins un contact fournisseur ou ajoute-en un manuellement.';
      }
    }
    return null;
  }

  function render() {
    // Style scope au wizard : inputs et polices plus grandes
    let content = '<style>' +
      '.wizard-ao h3{font-size:18px;margin-bottom:6px}' +
      '.wizard-ao .field label{font-size:13px;color:var(--text);font-weight:600;margin-bottom:4px;display:block}' +
      '.wizard-ao .field input,.wizard-ao .field select,.wizard-ao .field textarea{width:100%;padding:9px 12px;font-size:14px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-family:inherit;box-sizing:border-box}' +
      '.wizard-ao .field textarea{min-height:64px;resize:vertical}' +
      '.wizard-ao .field{margin-bottom:12px}' +
      '.wizard-ao .form-row{display:grid;grid-template-columns:1fr 1fr;gap:12px}' +
      '.wizard-ao table input,.wizard-ao table select{padding:6px 8px;font-size:13px;border-radius:6px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-family:inherit;box-sizing:border-box;width:100%}' +
      '.wizard-ao table th{padding:8px 6px !important;font-size:11px;text-transform:uppercase;letter-spacing:.5px}' +
      '.wizard-ao table td{padding:4px 6px !important;vertical-align:middle}' +
      '.wizard-ao .w-l-del{color:var(--danger)}' +
      '.wizard-ao p{font-size:13px;line-height:1.5}' +
      '.wizard-ao label{font-size:13px}' +
      '.wizard-ao .modal-actions button{padding:10px 16px;font-size:14px}' +
      '</style>' +
      '<h3>Nouvel appel d\'offres</h3>' + renderStepIndicator();
    if (state.step === 1) content += renderStep1();
    else if (state.step === 2) content += renderStep2();
    else if (state.step === 3) content += renderStep3();
    const isLast = state.step === 3;
    content += '<div class="modal-actions" style="margin-top:16px;justify-content:space-between">' +
      '<div>' +
      (state.step > 1 ? '<button type="button" class="btn btn-ghost" id="w-prev">← Precedent</button>' : '') +
      '</div><div style="display:flex;gap:6px">' +
      '<button type="button" class="btn btn-ghost" id="w-cancel">Annuler</button>' +
      (isLast
        ? '<button type="button" class="btn btn-accent" id="w-submit">Creer l\'AO</button>'
        : '<button type="button" class="btn btn-accent" id="w-next">Suivant →</button>') +
      '</div></div>';
    box.innerHTML = content;

    // Step 1 client picker inline autocomplete
    if (state.step === 1) {
      const searchInp = document.getElementById('w-client-search');
      const resultsDiv = document.getElementById('w-client-results');
      let searchTimer = null;
      if (searchInp && resultsDiv) {
        searchInp.addEventListener('input', () => {
          const q = searchInp.value.trim();
          clearTimeout(searchTimer);
          if (q.length < 2) {
            resultsDiv.style.display = 'none';
            return;
          }
          searchTimer = setTimeout(async () => {
            try {
              const rows = await api('/api/ao/picker/clients?search=' + encodeURIComponent(q) + '&limit=20');
              if (!rows || !rows.length) {
                resultsDiv.innerHTML = '<div style="padding:8px 10px;color:var(--muted);font-size:12px">Aucun client trouve.</div>';
                resultsDiv.style.display = 'block';
                return;
              }
              resultsDiv.innerHTML = rows.map(c => {
                const label = c.raison_sociale || c.nom || ('Client #' + c.id);
                const meta = [c.code, c.ville, c.pays].filter(Boolean).join(' · ');
                return '<div class="w-client-row" data-cid="' + c.id + '" data-clabel="' + escAttr(label) + '" style="padding:8px 10px;cursor:pointer;font-size:12px;border-bottom:1px solid var(--border)">' +
                  '<strong>' + escHtml(label) + '</strong>' +
                  (meta ? '<div style="color:var(--muted);font-size:10px">' + escHtml(meta) + '</div>' : '') +
                  '</div>';
              }).join('');
              resultsDiv.style.display = 'block';
              resultsDiv.querySelectorAll('.w-client-row').forEach(row => {
                row.onclick = () => {
                  commitStep1FromDOM();
                  state.info.client_id = parseInt(row.dataset.cid, 10);
                  state.info.client_label = row.dataset.clabel;
                  render();
                };
                row.onmouseenter = () => { row.style.background = 'var(--accent-bg, color-mix(in srgb,var(--accent,#22d3ee) 8%,transparent))'; };
                row.onmouseleave = () => { row.style.background = ''; };
              });
            } catch (e) {
              resultsDiv.innerHTML = '<div style="padding:8px 10px;color:var(--danger);font-size:12px">Erreur: ' + escHtml(e.message || String(e)) + '</div>';
              resultsDiv.style.display = 'block';
            }
          }, 220);
        });
      }
      const clr = document.getElementById('w-client-clear');
      if (clr) clr.onclick = () => { commitStep1FromDOM(); state.info.client_id = null; state.info.client_label = ''; render(); };
    }

    // Step 2 : add / delete row + prefill from catalogue
    if (state.step === 2) {
      document.getElementById('w-l-add').onclick = () => {
        commitStep2FromDOM();
        state.lignes.push({ ref_produit: '', designation: '', quantite: '', unite: 'etiquettes', notes: '' });
        render();
      };
      box.querySelectorAll('.w-l-del').forEach((btn, idx) => {
        btn.onclick = () => {
          commitStep2FromDOM();
          state.lignes.splice(idx, 1);
          if (!state.lignes.length) state.lignes.push({ ref_produit: '', designation: '', quantite: '', unite: 'etiquettes', notes: '' });
          render();
        };
      });
      box.querySelectorAll('.w-l-pick').forEach((sel, idx) => {
        sel.onchange = async () => {
          const pid = sel.value;
          if (pid === '__CREATE__') {
            sel.value = '';
            commitStep2FromDOM();
            // Save wizard state + hook, close modal, switch to full produit form
            S._pendingWizardHook = {
              lineIdx: idx,
              onSaved: (created) => {
                state.availableProduits = S.produits || [];
                state.lignes[idx].ref_produit = created.ref;
                state.lignes[idx].designation = created.designation || '';
                openCreateAoWizard(state);
              },
              onCanceled: () => {
                openCreateAoWizard(state);
              }
            };
            // Close wizard modal (mroot)
            m.innerHTML = '';
            // Switch to produits section + open produit form
            S.section = 'produits';
            await openProduitForm(null);
            return;
          }
          if (!pid) return;
          const p = (state.availableProduits || []).find(x => String(x.id) === String(pid));
          if (!p) return;
          const row = box.querySelectorAll('.w-ligne-row')[idx];
          row.querySelector('.w-l-ref').value = p.ref || '';
          row.querySelector('.w-l-des').value = p.designation || '';
          if (!row.querySelector('.w-l-qte').value) row.querySelector('.w-l-qte').value = '';
        };
      });
      // Auto-select des selects w-l-pick base sur state.lignes[idx].ref_produit
      box.querySelectorAll('.w-l-pick').forEach((sel, idx) => {
        const ref = state.lignes[idx] && state.lignes[idx].ref_produit;
        if (ref) {
          const p = (state.availableProduits || []).find(x => x.ref === ref);
          if (p) sel.value = String(p.id);
        }
      });
    }

    // Step 3 : contact checkboxes + manual add
    if (state.step === 3) {
      const toggleBtn = document.getElementById('w-toggle-empty');
      if (toggleBtn) toggleBtn.onclick = () => {
        state.showFournisAll = !state.showFournisAll;
        render();
      };
      box.querySelectorAll('.w-fc').forEach(cb => {
        cb.onchange = () => {
          const k = cb.dataset.key;
          if (cb.checked) state.selectedContactKeys.add(k);
          else state.selectedContactKeys.delete(k);
        };
      });
      document.getElementById('w-mf-add').onclick = () => {
        commitStep3ManualFromDOM();
        const mf = state.manualFourni;
        if (!mf.nom || !mf.email) { showToast('Nom et email obligatoires.', 'danger'); return; }
        state.fournisseurs.push({
          nom_fournisseur: mf.nom, email_contact: mf.email, langue: mf.langue,
        });
        state.manualFourni = { nom: '', email: '', langue: 'fr' };
        render();
      };
    }

    // Nav
    document.getElementById('w-cancel').onclick = closeModal;
    if (state.step > 1) {
      document.getElementById('w-prev').onclick = () => {
        if (state.step === 1) commitStep1FromDOM();
        if (state.step === 2) commitStep2FromDOM();
        if (state.step === 3) commitStep3ManualFromDOM();
        state.step -= 1;
        render();
      };
    }
    const nextBtn = document.getElementById('w-next');
    if (nextBtn) {
      nextBtn.onclick = () => {
        if (state.step === 1) commitStep1FromDOM();
        if (state.step === 2) commitStep2FromDOM();
        if (state.step === 3) commitStep3ManualFromDOM();
        const err = validateStep(state.step);
        if (err) { showToast(err, 'danger'); return; }
        state.step += 1;
        render();
      };
    }
    const submitBtn = document.getElementById('w-submit');
    if (submitBtn) {
      submitBtn.onclick = async () => {
        commitStep3ManualFromDOM();
        // Recheck all steps
        for (let s = 1; s <= 3; s++) {
          const err = validateStep(s);
          if (err) { showToast('Etape ' + s + ' : ' + err, 'danger'); state.step = s; render(); return; }
        }
        submitBtn.disabled = true;
        try {
          // 1. Create AO
          const aoBody = {
            titre: computeAutoTitre(),
            description: state.info.description || null,
            date_limite: state.info.date_limite || null,
            responsable_email: state.info.responsable_email,
            client_id: state.info.client_id || null,
          };
          const ao = await api('/api/ao', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(aoBody)});
          // 2. Add lignes
          for (const ln of state.lignes.filter(l => l.ref_produit && l.quantite)) {
            await api('/api/ao/' + ao.id + '/lignes', {
              method: 'POST', headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({
                ref_produit: ln.ref_produit, produit_id: ln.produit_id || null,
                designation: ln.designation || ln.ref_produit,
                quantite: parseFloat(ln.quantite), unite: ln.unite || 'etiquettes', notes: ln.notes || null,
              })
            });
          }
          // 3. Add fournisseurs from selected contacts
          for (const key of state.selectedContactKeys) {
            const [fId, cId] = key.split(':').map(Number);
            const f = state.availableFournisseurs.find(x => x.id === fId); if (!f) continue;
            const c = (f.contacts || []).find(x => x.id === cId); if (!c) continue;
            const email = (c.emails && c.emails[0]) || ''; if (!email) continue;
            await api('/api/ao/' + ao.id + '/fournisseurs', {
              method: 'POST', headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({
                nom_fournisseur: f.nom + ' — ' + (c.nom || ''), email_contact: email,
                langue: c.langue || f.langue_default || 'fr',
                fournisseur_id: fId, fournisseur_contact_id: cId,
              })
            });
          }
          // 4. Add manual fournisseurs
          for (const mf of state.fournisseurs) {
            await api('/api/ao/' + ao.id + '/fournisseurs', {
              method: 'POST', headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({
                nom_fournisseur: mf.nom_fournisseur, email_contact: mf.email_contact, langue: mf.langue,
              })
            });
          }
          closeModal();
          showToast('AO cree — ' + ao.reference, 'success');
          await openDetail(ao.id);
        } catch (e) {
          submitBtn.disabled = false;
          showToast(e.message || 'Erreur creation AO', 'danger');
        }
      };
    }
  }

  ov.appendChild(box); m.appendChild(ov);
  render();
}


// ── Phase 3 v2 : modal picker fournisseurs (avec quick-add contact) ──
async function _reloadFournisseursCache(state) {
  try {
    state.fournisseurs = await api('/api/ao/picker/fournisseurs-with-contacts');
  } catch (e) {
    state.fournisseurs = [];
    showToast('Erreur chargement fournisseurs: ' + (e.message || e), 'danger');
  }
}

async function _quickAddContact(fournisseurId, box, onDone) {
  // Mini modal inline pour ajouter un contact rapidement
  const wrap = document.createElement('div');
  wrap.style.cssText = 'position:absolute;left:0;right:0;top:0;bottom:0;background:rgba(0,0,0,.4);display:flex;align-items:center;justify-content:center;z-index:10;border-radius:12px';
  wrap.innerHTML = '<div style="background:var(--card);padding:16px;border-radius:10px;border:1px solid var(--border);min-width:320px;max-width:400px">' +
    '<h4 style="margin:0 0 12px;font-size:14px">Ajouter un contact rapide</h4>' +
    '<div class="field"><label>Nom du contact</label><input id="qac-nom" placeholder="Prenom Nom" style="width:100%"></div>' +
    '<div class="field"><label>Email</label><input type="email" id="qac-email" placeholder="contact@..." style="width:100%"></div>' +
    '<div class="field"><label>Langue</label>' +
    '<select id="qac-langue"><option value="fr">Francais</option><option value="en">English</option></select></div>' +
    '<label style="display:flex;align-items:center;gap:6px;font-size:12px;margin-bottom:10px;cursor:pointer">' +
    '<input type="checkbox" id="qac-principal" checked> Contact principal</label>' +
    '<div style="display:flex;gap:6px;justify-content:flex-end">' +
    '<button class="btn btn-ghost btn-sm" id="qac-cancel">Annuler</button>' +
    '<button class="btn btn-accent btn-sm" id="qac-ok">Creer</button>' +
    '</div></div>';
  box.style.position = 'relative';
  box.appendChild(wrap);
  const cleanup = () => wrap.remove();
  wrap.querySelector('#qac-cancel').onclick = cleanup;
  wrap.querySelector('#qac-ok').onclick = async () => {
    const nom = wrap.querySelector('#qac-nom').value.trim();
    const email = wrap.querySelector('#qac-email').value.trim();
    if (!nom || !email) { showToast('Nom et email obligatoires.', 'danger'); return; }
    const payload = {
      nom,
      emails: [email],
      langue: wrap.querySelector('#qac-langue').value,
      is_principal: wrap.querySelector('#qac-principal').checked,
    };
    try {
      await api('/api/fournisseurs/' + fournisseurId + '/contacts', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
      });
      showToast('Contact ajoute.', 'success');
      cleanup();
      if (onDone) await onDone();
    } catch (e) { showToast(e.message || 'Erreur', 'danger'); }
  };
  wrap.querySelector('#qac-nom').focus();
}

async function openAddFournisseurModalV2() {
  const m = document.getElementById('mroot');
  if (!m) return;
  m.innerHTML = '';
  const ov = document.createElement('div'); ov.className = 'modal-overlay';
  const box = document.createElement('div'); box.className = 'modal modal-wide';

  const state = {
    search: '',
    showEmpty: false,
    selectedContacts: new Set(),
    manualTab: false,
    _autoP: false,
    fournisseurs: [],
    expandedFour: new Set(),
  };

  await _reloadFournisseursCache(state);

  function render() {
    // "Déjà dans l'AO" : on grise (et on n'auto-sélectionne pas) les contacts
    // déjà invités. Match sur (fournisseur_id:contact_id) EN PREMIER, mais
    // beaucoup d'entrées AO n'ont pas de fournisseur_contact_id renseigné
    // (fournisseurs ajoutés en saisie manuelle / carnet, ou avant le lien
    // contact) → repli sur l'EMAIL, clé métier fiable (1 contact = 1 email
    // d'invitation). Sans ce repli, des contacts pourtant présents dans l'AO
    // n'étaient pas grisés (ex. Delia, Cynthia à côté d'Orin Wang).
    const aoFournis = (S.detail && S.detail.fournisseurs) || [];
    const alreadyInAo = new Set(
      aoFournis.map(af => (af.fournisseur_id || '') + ':' + (af.fournisseur_contact_id || ''))
               .filter(k => k !== ':')
    );
    const alreadyEmails = new Set(
      aoFournis.map(af => (af.email_contact || '').trim().toLowerCase()).filter(Boolean)
    );
    function contactInAo(f, c) {
      if (alreadyInAo.has(f.id + ':' + c.id)) return true;
      return (c.emails || []).some(e => alreadyEmails.has((e || '').trim().toLowerCase()));
    }
    if (!state._autoP && !state.selectedContacts.size) {
      state._autoP = true;
      state.fournisseurs.forEach(f => (f.contacts || []).forEach(c => {
        const key = f.id + ':' + c.id;
        // Auto-sélectionne le contact principal SAUF s'il est déjà dans l'AO
        if (c.is_principal && !contactInAo(f, c)) {
          state.selectedContacts.add(key);
        }
      }));
    }
    state._contactInAo = contactInAo;
    let filtered = state.search
      ? state.fournisseurs.filter(f => {
          const q = state.search.toLowerCase();
          return (f.nom || '').toLowerCase().includes(q)
            || (f.ville || '').toLowerCase().includes(q)
            || (f.contacts || []).some(c => (c.nom || '').toLowerCase().includes(q));
        })
      : state.fournisseurs;
    // Filtre : uniquement fournisseurs avec >=1 contact (sauf toggle showEmpty)
    if (!state.showEmpty) {
      filtered = filtered.filter(f => ((f.contacts || []).length > 0));
    }

    let html = '<h3>Ajouter un fournisseur</h3>' +
      '<div style="display:flex;gap:6px;margin-bottom:12px">' +
      '<button type="button" class="btn ' + (state.manualTab ? 'btn-ghost' : 'btn-accent') + ' btn-sm" id="tab-base">Depuis la base</button>' +
      '<button type="button" class="btn ' + (state.manualTab ? 'btn-accent' : 'btn-ghost') + ' btn-sm" id="tab-manual">Saisie manuelle</button>' +
      '</div>';

    if (state.manualTab) {
      html += '<div class="field"><label>Nom fournisseur / societe</label><input id="m-nom-manual"></div>' +
        '<div class="field"><label>Email</label><input type="email" id="m-mail-manual"></div>' +
        '<div class="field"><label>Langue AO</label>' +
        '<select id="m-langue-manual"><option value="fr">Francais</option><option value="en">English</option></select></div>';
    } else {
      html += '<div class="field"><input id="m-search" placeholder="Rechercher fournisseur, ville, contact..." value="' + escAttr(state.search) + '" autocomplete="off"></div>' +
        '<div style="display:flex;align-items:center;justify-content:space-between;margin:8px 0;gap:8px;flex-wrap:wrap">'+
        '<label style="display:flex;align-items:center;gap:6px;font-size:12px;color:var(--muted);cursor:pointer">'+
        '<input type="checkbox" id="m-show-empty"'+(state.showEmpty?' checked':'')+'> Afficher fournisseurs sans contact</label>'+
        '<button type="button" class="btn btn-ghost btn-sm" id="m-create-four" style="font-size:12px">+ Creer un fournisseur</button>'+
        '</div>' +
        '<div style="max-height:400px;overflow:auto;border:1px solid var(--border);border-radius:10px;padding:6px" id="m-list">';
      if (!filtered.length) {
        html += '<div style="padding:20px;color:var(--muted);text-align:center">Aucun fournisseur.</div>';
      } else {
        filtered.forEach(f => {
          const contacts = f.contacts || [];
          const fscBadge = f.has_fsc ? '<span style="font-size:10px;background:rgba(52,211,153,.15);color:var(--ok);padding:1px 6px;border-radius:6px;margin-left:6px">FSC</span>' : '';
          const villeBadge = f.ville ? '<span style="font-size:10px;color:var(--muted);margin-left:8px">' + escHtml(f.ville) + '</span>' : '';
          html += '<div class="four-row" style="padding:8px 10px;border-bottom:1px solid var(--border)">' +
            '<div style="display:flex;align-items:center;justify-content:space-between">' +
            '<div style="font-weight:600">' + escHtml(f.nom) + fscBadge + villeBadge + '</div>' +
            '<button type="button" class="btn btn-ghost btn-sm" data-quickadd="' + f.id + '" style="font-size:11px;padding:2px 8px" title="Ajouter un contact rapidement">+ Contact</button>' +
            '</div>';
          if (!contacts.length) {
            html += '<div style="font-size:11px;color:var(--muted);margin:4px 0 2px">Aucun contact enregistre — clique + Contact pour en ajouter.</div>';
          } else {
            contacts.forEach(c => {
              const key = f.id + ':' + c.id;
              const alreadyIn = state._contactInAo ? state._contactInAo(f, c) : false;
              const emails = (c.emails || []).join(', ');
              const principal = c.is_principal ? '<span style="font-size:10px;background:color-mix(in srgb,var(--accent,#22d3ee) 15%,transparent);color:var(--accent);padding:1px 6px;border-radius:6px;margin-left:4px">★</span>' : '';
              const badgeIn = alreadyIn ? ' <span style="font-size:10px;background:var(--accent-bg);color:var(--accent);padding:1px 6px;border-radius:6px;margin-left:4px;font-weight:600">déjà dans l\'AO</span>' : '';
              const cbAttrs = alreadyIn ? ' checked disabled' : (state.selectedContacts.has(key) ? ' checked' : '');
              const lblStyle = alreadyIn ? 'opacity:.5;cursor:not-allowed' : 'cursor:pointer';
              html += '<label style="display:flex;align-items:center;gap:8px;padding:5px 0;font-size:12px;' + lblStyle + '">' +
                '<input type="checkbox" data-contact-key="' + escAttr(key) + '"' + cbAttrs + ' style="width:14px;height:14px">' +
                '<span><strong>' + escHtml(c.nom || '—') + '</strong>' + principal + badgeIn +
                (emails ? ' <span style="color:var(--muted)">· ' + escHtml(emails) + '</span>' : '') +
                ' <span style="color:var(--muted)">· ' + (c.langue || 'fr').toUpperCase() + '</span></span></label>';
            });
          }
          html += '</div>';
        });
      }
      html += '</div>';
      html += '<p style="font-size:11px;color:var(--muted);margin-top:8px">Astuce : cliquer <strong>+ Contact</strong> sur un fournisseur pour lui ajouter un contact sans passer par Parametres.</p>';
    }

    html += '<div class="modal-actions" style="margin-top:14px">' +
      '<button class="btn btn-ghost" id="m-cancel">Annuler</button>' +
      '<button class="btn btn-accent" id="m-ok">Ajouter</button></div>';

    box.innerHTML = html;

    document.getElementById('tab-base').onclick = () => { state.manualTab = false; render(); };
    document.getElementById('tab-manual').onclick = () => { state.manualTab = true; render(); };

    if (!state.manualTab) {
      const s = document.getElementById('m-search');
      if (s) s.addEventListener('input', () => { state.search = s.value; render(); });
      box.querySelector('#m-show-empty')?.addEventListener('change', e => {
        state.showEmpty = e.target.checked;
        render();
      });
      box.querySelector('#m-create-four')?.addEventListener('click', async () => {
        const nom = (prompt('Nom du fournisseur (societe) :') || '').trim();
        if (!nom) return;
        const ville = (prompt('Ville (optionnel) :') || '').trim();
        try {
          await api('/api/settings/fournisseurs-fsc', {
            method: 'POST', headers: {'Content-Type':'application/json'},
            body: JSON.stringify({nom: nom, ville: ville || null, actif: 1})
          });
          await _reloadFournisseursCache(state);
          state.showEmpty = true;
          state.search = nom;
          render();
          showToast('Fournisseur ' + nom + ' cree.', 'success');
        } catch(e) { showToast(e.message || 'Erreur creation fournisseur.', 'danger'); }
      });
      box.querySelectorAll('[data-contact-key]').forEach(cb => {
        cb.onchange = () => {
          const k = cb.dataset.contactKey;
          if (cb.checked) state.selectedContacts.add(k);
          else state.selectedContacts.delete(k);
        };
      });
      box.querySelectorAll('[data-quickadd]').forEach(btn => {
        btn.onclick = () => {
          const fid = parseInt(btn.dataset.quickadd, 10);
          _quickAddContact(fid, box, async () => {
            await _reloadFournisseursCache(state);
            render();
          });
        };
      });
    }

    document.getElementById('m-cancel').onclick = closeModal;
    document.getElementById('m-ok').onclick = async () => {
      if (state.manualTab) {
        const nom = document.getElementById('m-nom-manual').value.trim();
        const email = document.getElementById('m-mail-manual').value.trim();
        const langue = document.getElementById('m-langue-manual').value;
        if (!nom || !email) { showToast('Nom et email obligatoires.', 'danger'); return; }
        try {
          await api('/api/ao/' + S.ao.id + '/fournisseurs', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ nom_fournisseur: nom, email_contact: email, langue })
          });
          closeModal();
          await loadDetail(S.ao.id);
          window.render(); // render global (le local est celui de la modale fermée)
          showToast('Fournisseur ajoute', 'success');
        } catch (e) { showToast(e.message || 'Erreur', 'danger'); }
      } else {
        if (!state.selectedContacts.size) { showToast('Selectionne au moins un contact.', 'danger'); return; }
        let ok = 0, ko = 0;
        for (const key of state.selectedContacts) {
          const [fId, cId] = key.split(':').map(Number);
          const f = state.fournisseurs.find(x => x.id === fId); if (!f) continue;
          const c = (f.contacts || []).find(x => x.id === cId); if (!c) continue;
          const email = (c.emails && c.emails[0]) || '';
          if (!email) { ko++; continue; }
          const label = f.nom + ' — ' + (c.nom || '');
          const langue = c.langue || f.langue_default || 'fr';
          try {
            await api('/api/ao/' + S.ao.id + '/fournisseurs', {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                nom_fournisseur: label, email_contact: email, langue,
                fournisseur_id: fId, fournisseur_contact_id: cId
              })
            });
            ok++;
          } catch (e) { ko++; }
        }
        closeModal();
        await loadDetail(S.ao.id);
        // window.render = render global de la page (le `render` local est celui
        // de la modale, détruite par closeModal → TypeError sur tab-base).
        window.render();
        showToast(ok + ' ajoute(s)' + (ko ? ', ' + ko + ' en echec' : ''), ok ? 'success' : 'danger');
      }
    };
  }
  ov.appendChild(box); m.appendChild(ov);
  render();
}

async function openEditFournisseurAoModal(fourniId) {
  const f = (S.detail && S.detail.fournisseurs || []).find(x => x.id === fourniId);
  if (!f) return;
  const m = document.getElementById('mroot'); if (!m) return;
  m.innerHTML = '';
  const ov = document.createElement('div'); ov.className = 'modal-overlay';
  const box = document.createElement('div'); box.className = 'modal';
  box.innerHTML = '<h3>Modifier ' + escHtml(f.nom_fournisseur) + '</h3>' +
    '<p style="font-size:12px;color:var(--muted);margin-top:-6px;margin-bottom:12px">Ne concerne que cet AO. Pour éditer globalement, va dans Paramètres.</p>' +
    '<div class="field"><label>Nom / société affiché</label><input id="me-nom" value="' + escAttr(f.nom_fournisseur || '') + '"></div>' +
    '<div class="field"><label>Email</label><input type="email" id="me-mail" value="' + escAttr(f.email_contact || '') + '"></div>' +
    '<div class="field"><label>Langue</label>' +
    '<select id="me-langue"><option value="fr"' + (f.langue !== 'en' ? ' selected' : '') + '>Français</option>' +
    '<option value="en"' + (f.langue === 'en' ? ' selected' : '') + '>English</option></select></div>' +
    '<div class="modal-actions"><button class="btn btn-ghost" id="me-cancel">Annuler</button>' +
    '<button class="btn btn-accent" id="me-ok">Enregistrer</button></div>';
  ov.appendChild(box); m.appendChild(ov);
  document.getElementById('me-cancel').onclick = closeModal;
  document.getElementById('me-ok').onclick = async () => {
    const body = {
      nom_fournisseur: document.getElementById('me-nom').value.trim(),
      email_contact: document.getElementById('me-mail').value.trim(),
      langue: document.getElementById('me-langue').value,
    };
    if (!body.nom_fournisseur || !body.email_contact) {
      showToast('Nom et email obligatoires.', 'danger'); return;
    }
    try {
      await api('/api/ao/' + S.ao.id + '/fournisseurs/' + fourniId, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });
      closeModal();
      await loadDetail(S.ao.id);
      showToast('Modifié', 'success');
    } catch (e) { showToast(e.message || 'Erreur', 'danger'); }
  };
}


async function saveReponsePricing(reponseId, patch) {
  const aoId = S.ao && S.ao.id;
  if (!aoId || !reponseId) return null;
  const updated = await api('/api/ao/'+aoId+'/reponses/'+reponseId, {
    method: 'PATCH',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(patch)
  });
  if (S.comparaison && S.comparaison.rows) {
    const row = S.comparaison.rows.find(x => String(x.reponse_id) === String(reponseId));
    if (row) {
      Object.assign(row, {
        coef: updated.coef,
        devise_prix_devis: updated.devise_prix_devis,
        prix_vente: updated.prix_vente,
        prix_au_mille: updated.prix_au_mille,
        prix_calcule: updated.prix_calcule,
        transport_amount: updated.transport_amount
      });
      const devF = (updated.devise || row.devise || 'EUR').toUpperCase();
      const pvCell = document.querySelector('[data-pv="'+reponseId+'"]');
      if (pvCell) pvCell.textContent = formatMoney(updated.prix_vente, updated.devise_prix_devis);
      const trCell = document.querySelector('[data-tr="'+reponseId+'"]');
      if (trCell) trCell.textContent = formatMoney(updated.transport_amount, devF);
    }
  }
  return updated;
}

/* Le comparateur, en portrait.

   Le tableau porte vingt colonnes : reference, frontal, adhesif,
   etiq./bobine, quantite, fournisseur, quotation, devise, unite, prix
   calcule, transport, prix au mille, coef, devise devis, prix d'achat,
   conditionnement, prix d'achat conditionne, marge, prix de vente, marge
   brute. Elles ne tiennent pas sur 390 px, et n'ont pas a y tenir.

   Une carte par offre, classees par prix au mille, avec l'ecart au meilleur
   ECRIT plutot qu'a deduire en suivant une ligne des yeux. Les dix-sept
   colonnes restantes ne disparaissent pas : elles deviennent des blocs de
   calcul qui se finissent chacun par leur total — un chiffre qu'on ne peut
   pas refaire de tete passe pour un chiffre faux.

   Le contexte de la ligne (quantite, etiq./bobine, transport de l'AO)
   conditionne tous les calculs en dessous : il reste en haut au lieu d'etre
   trois colonnes recopiees a chaque offre. */
function renderComparaisonCartes() {
  const c = S.comparaison;
  const rows = c.rows || [];
  if (!S.openOffres) S.openOffres = {};

  const UV_LABELS = {mille:'Au mille', etiquette:'Étiquette', bobine:'Bobine', carton:'Carton', palette:'Palette'};
  function condiLabel(r) {
    const t = r.unite_vente_type || 'mille';
    const q = Number(r.unite_vente_qte || 1) || 1;
    const base = UV_LABELS[t] || t;
    if (t === 'mille') return base;
    return (q > 1 ? (q + ' · ') : '') + base;
  }

  const parLigne = new Map();
  rows.forEach(r => {
    const k = String(r.ligne_id);
    if (!parLigne.has(k)) parLigne.set(k, []);
    parLigne.get(k).push(r);
  });

  let out = '';
  let noLigne = 0;
  const nbLignes = parLigne.size;
  parLigne.forEach(offres => {
    noLigne += 1;
    const r0 = offres[0];

    /* On ne classe pas 1,28 € contre 1,43 $ : le moins-disant sort faux.
       `prix_achat_mille_dd` est le prix d'achat au mille DEJA converti dans la
       devise du devis par le serveur (transport inclus, sans coef ni marge) —
       c'est la seule valeur comparable d'une offre a l'autre. Le prix dans la
       devise du fournisseur reste lisible en sous-titre : c'est ce qu'il
       facturera, et il n'a pas a disparaitre. */
    const cmp = (r) => (r.prix_achat_mille_dd != null ? r.prix_achat_mille_dd : r.prix_au_mille);
    const devCmp = (r) => ((r.prix_achat_mille_dd != null
      ? (r.devise_prix_devis || 'EUR') : (r.devise || 'EUR')).toUpperCase());
    const devises = [...new Set(offres.filter(x => cmp(x) != null).map(devCmp))];
    const devUnique = devises.length === 1 ? devises[0] : null;

    // Les offres sans reponse ferment la liste : on ne classe pas un prix
    // qui n'existe pas.
    const triees = offres.slice().sort((a, b) => {
      const av = cmp(a), bv = cmp(b);
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      return av - bv;
    });
    const meilleur = triees.find(x => cmp(x) != null);
    const best = meilleur ? cmp(meilleur) : null;

    out += '<div class="msf-card ao-comp-ligne">'+
      (nbLignes > 1 ? '<div class="msf-card-sub" style="margin-bottom:6px"><span>Ligne '+
        noLigne+' sur '+nbLignes+'</span></div>' : '')+
      '<div class="ao-comp-ligne-ref">'+escHtml(r0.ref_produit||'—')+'</div>'+
      '<div class="msf-card-sub" style="margin-top:7px">'+
        '<span>'+formatInt(r0.quantite_etiquettes)+' étiq.</span>'+
        '<span>'+formatInt(r0.etiquettes_par_bobine)+' étiq./bob.</span>'+
        (S.ao && S.ao.prix_transport_pct ? '<span>transport '+escHtml(S.ao.prix_transport_pct)+' %</span>' : '')+
      '</div>'+
      ((r0.frontal || r0.adhesif) ? '<div class="msf-card-sub"><span>'+
        escHtml(r0.frontal||'—')+' · '+escHtml(r0.adhesif||'—')+'</span></div>' : '')+
      '</div>';

    out += '<div class="msf-sect"><b>'+triees.length+' offre'+(triees.length>1?'s':'')+
      ' · classées par prix d\'achat au mille'+
      (devUnique ? ', en '+escHtml(devUnique) : '')+'</b></div>';
    if (!devUnique && devises.length > 1) {
      // Deux devises de devis sur la meme ligne : le classement melange des
      // unites. On le dit plutot que de laisser croire au moins-disant.
      out += '<div class="ao-comp-alerte">'+icon('alert-triangle',13)+
        ' Devises de devis différentes ('+escHtml(devises.join(' / '))+') : '+
        'le classement n\'est pas comparable. Alignez la devise du devis sur chaque offre.</div>';
    }

    triees.forEach((r, i) => {
      const rid = r.reponse_id;
      const noRep = rid == null || rid === '';
      const devF = (r.devise || 'EUR').toUpperCase();
      const devD = (r.devise_prix_devis || 'EUR').toUpperCase();
      const cle = String(rid || ('x' + r.ligne_id + '-' + r.fourni_id));
      const ouvert = !!S.openOffres[cle];
      const valeur = cmp(r);
      const estBest = !noRep && best != null && valeur === best && !!devUnique;
      const ecart = (!noRep && best && valeur != null && best > 0 && devUnique)
        ? ((valeur - best) / best * 100) : null;

      const resume = noRep
        ? 'pas encore de prix'
        : 'devis '+formatMoney(r.quotation, devF)+' / '+escHtml(r.unite_quotation||'mille')+
          (r.delai_jours ? ' · '+escHtml(r.delai_jours)+' j' : ' · sans délai');

      let tete = '<button type="button" class="msf-offre-h ao-offre-toggle" data-offre="'+escAttr(cle)+'">'+
        '<span class="msf-offre-rang">'+(noRep ? '—' : (i+1))+'</span>'+
        '<span class="msf-offre-id"><b>'+escHtml(r.nom_fournisseur||'')+'</b><span>'+resume+'</span></span>'+
        '<span class="msf-offre-prix"><b>'+(noRep ? '—' : formatMoney(valeur, devCmp(r)))+'</b>'+
          '<span>'+(noRep ? 'sans réponse' : (estBest ? 'meilleure'
            : (ecart != null ? '+'+ecart.toLocaleString('fr-FR',{maximumFractionDigits:1})+' %'
               : 'achat / mille')))+'</span></span>'+
        '<span class="msf-chevron">'+icon(ouvert?'chevron-down':'chevron-right',16)+'</span>'+
        '</button>';

      let corps = '';
      if (ouvert) {
        if (noRep) {
          corps = '<div class="msf-offre-b"><div class="ao-offre-act">'+
            '<button type="button" class="btn btn-accent btn-sm btn-saisir-prix" '+
              'data-lid="'+escAttr(r.ligne_id||'')+'" data-fid="'+escAttr(r.fourni_id||'')+'" '+
              'data-fournisseur="'+escAttr(r.nom_fournisseur||'')+'" data-ref="'+escAttr(r.ref_produit||'')+'">'+
              icon('edit',15)+' Saisir le prix reçu</button></div></div>';
        } else {
          const uvType = r.unite_vente_type || 'mille';
          const besoinFiche = (uvType !== 'mille' && uvType !== 'etiquette') && (r.etiq_par_condi == null);
          const condiCorps = besoinFiche
            ? '<span class="btn-fiche-alerte" data-ref="'+escAttr(r.ref_produit||'')+'" '+
              'style="display:inline-flex;align-items:center;gap:4px;font-size:11px;color:var(--warn);'+
              'background:color-mix(in srgb,var(--warn) 14%,transparent);'+
              'border:1px solid color-mix(in srgb,var(--warn) 45%,transparent);padding:3px 8px;'+
              'border-radius:6px;cursor:pointer" title="Conditionnement manquant dans la fiche produit — touchez pour compléter">'+
              icon('wrench',11)+' Compléter la fiche</span>'
            : escHtml(condiLabel(r));

          let brute;
          if (!r.has_produit) {
            brute = '<div class="msf-kv"><dt>Marge brute</dt><dd style="color:var(--warn);font-size:11.5px;font-weight:600">Produit non existant</dd></div>';
          } else if (r.dernier_prix_vente == null) {
            brute = '<div class="msf-kv"><dt>Marge brute</dt><dd class="msf-muted" style="font-size:11.5px;font-weight:600">Dernier prix de vente à renseigner</dd></div>';
          } else {
            const pct = r.marge_brute_pct;
            brute = '<div class="msf-kv"><dt>Dernier prix de vente</dt><dd>'+formatMoney(r.dernier_prix_vente, devD)+'</dd></div>'+
              '<div class="msf-kv msf-kv--fort"><dt>Marge brute</dt><dd style="color:'+
                (pct == null ? 'var(--muted)' : (pct >= 0 ? 'var(--success)' : 'var(--danger)'))+'">'+
                (pct == null ? '—' : (pct>=0?'+':'')+pct.toLocaleString('fr-FR',{maximumFractionDigits:1})+' %')+
              '</dd></div>';
          }

          const sb = Array.isArray(r.series_breakdown) ? r.series_breakdown : [];
          const series = sb.map(s => '<div class="ao-offre-serie">'+icon('corner-down-right',11)+
            ' <strong style="color:var(--text2)">'+escHtml(s.libelle||'—')+'</strong> — '+
            formatInt(s.quantite)+' étiq. · calculé '+formatMoney(s.prix_calcule, devF)+
            ' · vente/mille '+formatMoney(s.prix_vente, devD)+'</div>').join('');

          corps = '<div class="msf-offre-b">'+
            '<div class="msf-calc"><div class="msf-calc-t">Du devis au prix au mille</div><dl style="margin:0">'+
              '<div class="msf-kv"><dt>Quotation</dt><dd>'+formatMoney(r.quotation, devF)+' / '+escHtml(r.unite_quotation||'mille')+'</dd></div>'+
              '<div class="msf-kv"><dt>Prix calculé</dt><dd>'+formatMoney(r.prix_calcule, devF)+'</dd></div>'+
              '<div class="msf-kv"><dt>Transport</dt><dd data-tr="'+escAttr(rid||'')+'">'+formatMoney(r.transport_amount, devF)+'</dd></div>'+
              '<div class="msf-kv msf-kv--tot msf-kv--fort"><dt>Prix / mille</dt><dd>'+formatMoney(r.prix_au_mille, devF)+'</dd></div>'+
            '</dl></div>'+
            '<div class="msf-calc"><div class="msf-calc-t">Du prix d\'achat au prix de vente</div><dl style="margin:0">'+
              '<div class="msf-kv"><dt>Prix d\'achat</dt><dd data-pv="'+escAttr(rid)+'">'+
                formatMoney(r.prix_achat_mille_dd != null ? r.prix_achat_mille_dd : r.prix_au_mille, devD)+'</dd></div>'+
              '<div class="msf-kv"><dt>Conditionnement</dt><dd>'+condiCorps+'</dd></div>'+
              '<div class="msf-kv"><dt>Prix d\'achat conditionné</dt><dd>'+
                (r.prix_achat_conditionne != null ? formatMoney(r.prix_achat_conditionne, devD) : '—')+'</dd></div>'+
              '<div class="msf-kv msf-kv--tot msf-kv--fort"><dt>Prix de vente</dt><dd>'+
                (r.prix_vente_final != null ? formatMoney(r.prix_vente_final, devD) : '—')+'</dd></div>'+
            '</dl></div>'+
            '<div class="msf-calc"><div class="msf-calc-t">Marge brute</div><dl style="margin:0">'+brute+'</dl></div>'+
            '<div class="msf-calc"><div class="msf-calc-t">Réglages de cette offre</div>'+
              '<div class="ao-offre-reglage"><label>Devise du fournisseur</label>'+
                '<select class="inp-devise-fourni" data-rep="'+escAttr(rid||'')+'">'+
                  '<option value="EUR"'+(((r.devise||'EUR').toUpperCase())==='EUR'?' selected':'')+'>EUR</option>'+
                  '<option value="USD"'+(((r.devise||'EUR').toUpperCase())==='USD'?' selected':'')+'>USD</option>'+
                '</select></div>'+
              '<div class="ao-offre-reglage"><label>Unité de quotation</label>'+
                '<select class="inp-unite-quot" data-rep="'+escAttr(rid||'')+'">'+
                  '<option value="mille"'+(r.unite_quotation==='mille'?' selected':'')+'>Mille</option>'+
                  '<option value="bobine"'+(r.unite_quotation==='bobine'?' selected':'')+'>Bobine</option>'+
                '</select></div>'+
              '<div class="ao-offre-reglage"><label>Coefficient</label>'+
                '<input type="number" step="0.01" min="0.01" class="inp-coef" inputmode="decimal" '+
                  'data-rep="'+escAttr(rid||'')+'" value="'+escAttr(r.coef != null ? r.coef : 1)+'"></div>'+
              '<div class="ao-offre-reglage"><label>Devise du devis</label>'+
                '<select class="inp-dev-devis" data-rep="'+escAttr(rid||'')+'">'+
                  '<option value="EUR"'+(devD==='EUR'?' selected':'')+'>EUR</option>'+
                  '<option value="USD"'+(devD==='USD'?' selected':'')+'>USD</option>'+
                '</select></div>'+
              '<div class="ao-offre-reglage"><label>Marge</label>'+
                '<input type="number" step="0.01" min="0.01" class="inp-marge" inputmode="decimal" '+
                  'data-rep="'+escAttr(rid||'')+'" value="'+escAttr(r.marge != null ? r.marge : 1)+'"></div>'+
            '</div>'+
            series+
            '</div>';
        }
      }

      out += '<article class="msf-offre'+(estBest && !noRep ? ' msf-offre--best' : '')+'">'+tete+corps+'</article>';
    });
  });

  const fxNote = c.eur_usd_rate
    ? '<p style="font-size:11px;color:var(--muted);margin-top:14px;line-height:1.6">Taux EUR/USD : '+
      Number(c.eur_usd_rate).toLocaleString('fr-FR', {maximumFractionDigits:4})+
      ' — conversion appliquée sur le <strong>prix d\'achat</strong> si les devises diffèrent.</p>'
    : '<p style="font-size:11px;color:var(--muted);margin-top:14px;line-height:1.6">Prix de vente = prix d\'achat conditionné × coef × marge. Unité de vente définie dans la fiche produit.</p>';
  return out + fxNote;
}

function renderComparaison() {
  const c = S.comparaison;
  if (!c) return '<div class="card" style="color:var(--muted)">Chargement…</div>';
  const rows = c.rows || [];
  if (!rows.length) {
    const nLignes = (c.lignes || []).length;
    const nFournis = (c.fournisseurs || []).length;
    let msg = 'Ajoutez des lignes et des fournisseurs à cet appel d\'offres.';
    if (!nLignes) msg = 'Ajoutez des lignes produit à cet appel d\'offres.';
    else if (!nFournis) msg = 'Ajoutez des fournisseurs invités.';
    return '<div class="card empty-state"><strong>Demandes de prix</strong>'+escHtml(msg)+'</div>';
  }
  if (aoCartes()) return renderComparaisonCartes();
  // Les offres arrivent triees par ligne produit puis par fournisseur : on
  // les regroupe par produit pour que chaque comparatif forme un bloc, et le
  // meilleur prix au mille est cherche DANS le bloc — comparer le prix d'une
  // etiquette 44 x 44 a celui d'une 75 x 80 n'a pas de sens.
  const groupes = [];
  rows.forEach(r => {
    const k = r.ligne_id != null && r.ligne_id !== '' ? 'l'+r.ligne_id : 'r'+(r.ref_produit||'');
    const g = groupes[groupes.length-1];
    if (g && g.k === k) g.rows.push(r); else groupes.push({k: k, rows: [r]});
  });
  // Trois familles de colonnes : le produit, ce que le fournisseur facture
  // (achat), ce que SIFA en fait (vente). Le bandeau du haut les nomme, une
  // bordure epaisse marque la frontiere achat / vente.
  const head = '<tr class="comp-head-grp">'+
    '<th colspan="5" class="comp-grp-produit">Produit</th>'+
    '<th colspan="10" class="comp-grp-fourn">Côté fournisseur · achat</th>'+
    '<th colspan="5" class="comp-grp-sifa comp-sifa-start">Côté SIFA · vente</th></tr>'+
    '<tr>'+
    '<th>Réf. produit</th><th class="comp-col-fa">Frontal</th><th class="comp-col-fa">Adhésif</th>'+
    '<th class="comp-col-etiqbob">Étiq. / bob.</th><th>Quantité d\'étiquettes</th><th class="comp-col-fourn">Fournisseur</th>'+
    '<th>Quotation</th><th>Devise</th><th class="comp-col-uquot">Unité</th>'+
    '<th>Prix calculé</th><th>Transport</th><th>Prix / mille</th>'+
    '<th>Prix d\'achat</th><th>Condi.</th><th>Prix achat condi.</th>'+
    '<th class="comp-sifa comp-sifa-start">Devise devis</th><th class="comp-sifa comp-th-coef">Coef</th>'+
    '<th class="comp-sifa comp-th-marge">Marge</th><th class="comp-sifa">Prix de vente</th>'+
    '<th class="comp-sifa comp-col-margeb">Marge brute</th></tr>';
  const NB_COLS = 20;
  const NB_COLS_PRODUIT = 5;
  // Libellé lisible de l'unité de vente (définie dans la fiche produit).
  const UV_LABELS = {mille:'Au mille', etiquette:'Étiquette', bobine:'Bobine', carton:'Carton', palette:'Palette'};
  function condiLabel(r) {
    const t = r.unite_vente_type || 'mille';
    const q = Number(r.unite_vente_qte || 1) || 1;
    const base = UV_LABELS[t] || t;
    if (t === 'mille') return base;             // "Au mille"
    return (q > 1 ? (q + ' · ') : '') + base;   // "100 · Bobine" ou "Carton"
  }
  let body = '';
  groupes.forEach((g, gi) => {
    let bestMille = null;
    g.rows.forEach(r => {
      if (r.prix_au_mille != null && (bestMille == null || r.prix_au_mille < bestMille)) bestMille = r.prix_au_mille;
    });
    // Les cellules produit couvrent toutes les lignes du bloc, sous-lignes de
    // series comprises.
    const span = g.rows.reduce((n, r) => n + 1 + (Array.isArray(r.series_breakdown) ? r.series_breakdown.length : 0), 0);
    if (gi > 0) body += '<tr class="comp-grp-sep" aria-hidden="true"><td colspan="'+NB_COLS+'"></td></tr>';
    g.rows.forEach((r, ri) => {
      const best = bestMille != null && r.prix_au_mille === bestMille;
      const cls = best ? ' comp-cell-best' : '';
      const devF = (r.devise || 'EUR').toUpperCase();
      const devD = (r.devise_prix_devis || 'EUR').toUpperCase();
      const rid = r.reponse_id;
      const noRep = rid == null || rid === '';
      const dis = noRep ? ' disabled' : '';
      // Quotation cell : bouton "Saisir prix" si pas de réponse enregistrée
      const quotationCell = noRep
        ? '<td><button type="button" class="btn btn-ghost btn-sm btn-saisir-prix" data-lid="'+escAttr(r.ligne_id||'')+'" data-fid="'+escAttr(r.fourni_id||'')+'" data-fournisseur="'+escAttr(r.nom_fournisseur||'')+'" data-ref="'+escAttr(r.ref_produit||'')+'" style="font-size:11px;padding:4px 8px;color:var(--accent);border:1px dashed var(--accent);background:var(--accent-bg)">'+icon('edit',12)+' Saisir</button></td>'
        : '<td class="'+cls.trim()+'">'+formatMoney(r.quotation, devF)+'</td>';
      // Condi. : lecture seule, unité de vente issue de la fiche produit.
      // Si l'unité exige des données de conditionnement absentes (etiq_par_condi
      // null pour un type carton/palette/bobine), on invite à compléter la fiche.
      const uvType = r.unite_vente_type || 'mille';
      const needsFiche = (uvType !== 'mille' && uvType !== 'etiquette') && (r.etiq_par_condi == null);
      const condiCell = needsFiche
        ? '<td><span class="btn-fiche-alerte" data-ref="'+escAttr(r.ref_produit||'')+'" style="display:inline-flex;align-items:center;gap:4px;font-size:11px;color:var(--warn,#a16207);background:rgba(251,191,36,.12);border:1px solid rgba(251,191,36,.4);padding:3px 8px;border-radius:6px;cursor:pointer" title="Conditionnement manquant dans la fiche produit — clique pour compléter">'+icon('wrench',11)+' Compléter</span></td>'
        : '<td><span class="comp-condi-label">'+escHtml(condiLabel(r))+'</span></td>';
      // Prix d'achat conditionné (devise devis, par unité de vente). Calculé serveur.
      const condiPrixCell = (r.prix_achat_conditionne != null)
        ? '<td>'+formatMoney(r.prix_achat_conditionne, devD)+'</td>'
        : '<td style="color:var(--muted)">—</td>';
      // Prix de vente final = prix d'achat conditionné × coef × marge. Calculé serveur.
      const prixVenteCell = (r.prix_vente_final != null)
        ? '<td class="'+cls.trim()+'" style="font-weight:700">'+formatMoney(r.prix_vente_final, devD)+'</td>'
        : '<td style="color:var(--muted)">—</td>';
      // Marge brute (%) = (dernier prix de vente − prix d'achat condi.) / prix d'achat condi.
      // Colonne étroite : texte sur plusieurs lignes. Dernier prix de vente en sous-titre.
      let margeBruteCell;
      if (!r.has_produit) {
        margeBruteCell = '<td class="comp-col-margeb"><span style="font-size:10px;color:var(--warn,#a16207);line-height:1.25;display:inline-block">Produit non existant</span></td>';
      } else if (r.dernier_prix_vente == null) {
        margeBruteCell = '<td class="comp-col-margeb"><span style="font-size:10px;color:var(--muted);line-height:1.25;display:inline-block">Dernier prix de vente à renseigner</span></td>';
      } else if (r.marge_brute_pct == null) {
        margeBruteCell = '<td class="comp-col-margeb"><span style="color:var(--muted)">—</span><div style="font-size:10px;color:var(--accent);line-height:1.2;margin-top:2px">PV '+formatMoney(r.dernier_prix_vente, devD)+'</div></td>';
      } else {
        const pct = r.marge_brute_pct;
        const col = pct >= 0 ? 'var(--success,#16a34a)' : 'var(--danger)';
        margeBruteCell = '<td class="comp-col-margeb">'+
          '<div style="font-size:14px;font-weight:700;color:'+col+';line-height:1.1">'+(pct>=0?'+':'')+pct.toLocaleString('fr-FR',{maximumFractionDigits:1})+'&nbsp;%</div>'+
          '<div style="font-size:10px;color:var(--accent);margin-top:2px;line-height:1.2">PV '+formatMoney(r.dernier_prix_vente, devD)+'</div>'+
          '</td>';
      }
      const rs = ' rowspan="'+span+'"';
      const produitCells = ri > 0 ? '' :
        '<td class="ref comp-prod"'+rs+'>'+escHtml(r.ref_produit)+'</td>'+
        '<td class="txt-left comp-col-fa comp-prod"'+rs+' style="font-size:11px;color:var(--text2)">'+escHtml(r.frontal||'—')+'</td>'+
        '<td class="txt-left comp-col-fa comp-prod"'+rs+' style="font-size:11px;color:var(--text2)">'+escHtml(r.adhesif||'—')+'</td>'+
        '<td class="comp-col-etiqbob comp-prod"'+rs+'>'+formatInt(r.etiquettes_par_bobine)+'</td>'+
        '<td class="comp-prod"'+rs+'>'+formatInt(r.quantite_etiquettes)+'</td>';
      body += '<tr class="comp-offre" data-reponse-id="'+escAttr(rid||'')+'">'+
        produitCells+
        '<td class="txt-left comp-col-fourn">'+escHtml(r.nom_fournisseur||'')+'</td>'+
        quotationCell+
        '<td><select class="inp-devise-fourni" data-rep="'+escAttr(rid||'')+'"'+dis+' title="Devise de la quotation fournisseur">'+
          '<option value="EUR"'+(devF==='EUR'?' selected':'')+'>EUR</option>'+
          '<option value="USD"'+(devF==='USD'?' selected':'')+'>USD</option>'+
        '</select></td>'+
        '<td class="comp-col-uquot">'+'<select class="inp-unite-quot" data-rep="'+escAttr(rid||'')+'"'+dis+'>'+'<option value="mille"'+(r.unite_quotation==='mille'?' selected':'')+'>Mille</option>'+'<option value="bobine"'+(r.unite_quotation==='bobine'?' selected':'')+'>Bobine</option>'+'</select>'+((r.unite_quotation_original && r.unite_quotation !== r.unite_quotation_original) ? ' <span style="font-size:9px;padding:1px 4px;background:var(--warning-bg,rgba(234,179,8,.15));color:var(--warning,#a16207);border-radius:4px;font-weight:600">m</span>' : '')+'</td>'+
        '<td>'+formatMoney(r.prix_calcule, devF)+'</td>'+
        '<td style="color:var(--text2);font-size:11px" data-tr="'+escAttr(rid||'')+'">'+formatMoney(r.transport_amount, devF)+'</td>'+
        '<td class="'+cls.trim()+'">'+formatMoney(r.prix_au_mille, devF)+'</td>'+
        '<td class="'+cls.trim()+'" data-pv="'+escAttr(rid)+'">'+formatMoney(r.prix_achat_mille_dd != null ? r.prix_achat_mille_dd : r.prix_au_mille, devD)+'</td>'+
        condiCell+
        condiPrixCell+
        '<td><select class="inp-dev-devis" data-rep="'+escAttr(rid||'')+'"'+dis+'>'+
          '<option value="EUR"'+(devD==='EUR'?' selected':'')+'>EUR</option>'+
          '<option value="USD"'+(devD==='USD'?' selected':'')+'>USD</option>'+
        '</select></td>'+
        '<td class="comp-td-coef"><input type="number" step="0.01" min="0.01" class="inp-coef" data-rep="'+escAttr(rid||'')+'" value="'+escAttr(r.coef != null ? r.coef : 1)+'"'+dis+'></td>'+
        '<td class="comp-td-marge"><input type="number" step="0.01" min="0.01" class="inp-marge" data-rep="'+escAttr(rid||'')+'" value="'+escAttr(r.marge != null ? r.marge : 1)+'"'+dis+'></td>'+
        prixVenteCell+
        margeBruteCell+
        '</tr>';
      // Détail par série sous la ligne — ligne d'info pleine largeur (robuste au
      // nombre de colonnes) : libellé + qté + prix calculé + prix de vente/mille.
      const sb = Array.isArray(r.series_breakdown) ? r.series_breakdown : [];
      if (sb.length > 0) {
        sb.forEach(s => {
          body += '<tr class="comp-serie-sub">'+
            '<td class="serie-label" colspan="'+(NB_COLS - NB_COLS_PRODUIT)+'">'+icon('corner-down-right',11)+' <strong style="color:var(--text2)">'+escHtml(s.libelle||'—')+'</strong>'+(s.notes?' <span style="color:var(--muted)">· '+escHtml(s.notes)+'</span>':'')+' — '+formatInt(s.quantite)+' étiq. · Prix calculé '+formatMoney(s.prix_calcule, devF)+' · Prix vente/mille '+formatMoney(s.prix_vente, devD)+'</td>'+
            '</tr>';
        });
      }
    });
  });
  const fxNote = c.eur_usd_rate
    ? '<p style="font-size:11px;color:var(--muted);margin-top:10px">Taux EUR/USD : '+Number(c.eur_usd_rate).toLocaleString('fr-FR', {maximumFractionDigits:4})+' — conversion appliquée sur le <strong>prix d\'achat</strong> si les devises diffèrent. Prix de vente = prix d\'achat conditionné × coef × marge.</p>'
    : '<p style="font-size:11px;color:var(--muted);margin-top:10px">Prix de vente = prix d\'achat conditionné × coef × marge. Unité de vente (Condi.) définie dans la fiche produit.</p>';
  return '<div class="card"><div class="comp-scroll"><table class="comp-table"><thead>'+head+'</thead><tbody>'+body+'</tbody></table></div>'+fxNote+'</div>';
}

/* Glisser pour faire defiler le comparatif.

   Vingt colonnes ne tiennent pas a l'ecran : on attrape le tableau a la
   souris et on le tire de cote, sans aller chercher la barre de defilement
   en bas. Ecouteurs poses une fois sur le document — le tableau est
   reconstruit a chaque render(). Un clic sur un champ, une liste ou un
   bouton garde son comportement ; un glisser ne declenche pas de clic. */
(function () {
  let drag = null;
  document.addEventListener('mousedown', e => {
    if (e.button !== 0 || !e.target.closest) return;
    const box = e.target.closest('.comp-scroll');
    if (!box || box.scrollWidth <= box.clientWidth) return;
    if (e.target.closest('input,select,textarea,button,a,label,.btn-fiche-alerte')) return;
    drag = {box: box, x: e.clientX, left: box.scrollLeft, moved: false};
  });
  document.addEventListener('mousemove', e => {
    if (!drag) return;
    const dx = e.clientX - drag.x;
    if (!drag.moved) {
      if (Math.abs(dx) < 4) return;
      drag.moved = true;
      drag.box.classList.add('is-dragging');
    }
    drag.box.scrollLeft = drag.left - dx;
    e.preventDefault();
  });
  document.addEventListener('mouseup', () => {
    if (!drag) return;
    const moved = drag.moved;
    drag.box.classList.remove('is-dragging');
    drag = null;
    if (moved) {
      const stop = ev => { ev.stopPropagation(); ev.preventDefault(); };
      document.addEventListener('click', stop, {capture: true, once: true});
      setTimeout(() => document.removeEventListener('click', stop, {capture: true}), 0);
    }
  });
})();

function renderMessagerieContent(container) {
  const fournis = S.detail.fournisseurs || [];
  let sel = '<select id="msg-fourni-sel"><option value="">— Fournisseur —</option>';
  fournis.forEach(f => {
    sel += '<option value="'+f.id+'"'+(S.messages_fourni==f.id?' selected':'')+'>'+escHtml(f.nom_fournisseur)+'</option>';
  });
  sel += '</select>';
  let bubbles = '';
  (S.messages||[]).forEach(m => {
    const cls = m.expediteur === 'interne' ? 'interne' : 'fournisseur';
    bubbles += '<div class="bubble '+cls+'"><div class="meta">'+escHtml(m.auteur_nom||m.expediteur)+' · '+escHtml(m.date)+'</div>'+escHtml(m.message)+'</div>';
  });
  container.innerHTML = '<div class="card"><div class="field"><label>Fournisseur</label>'+sel+'</div>'+
    '<div class="msg-list" style="display:flex;flex-direction:column">'+bubbles+'</div>'+
    '<div class="field"><label>Message</label><textarea id="msg-body" rows="3"></textarea></div>'+
    '<button class="btn btn-accent" type="button" id="btn-send-msg">Envoyer</button></div>';
}

// Écouteurs propres à la messagerie : posés après chaque dessin de son
// contenu (rendu complet ou rafraîchissement), jamais par bindDetailEvents,
// qui ne doit tourner qu'une fois par rendu.
function bindMessagerieEvents() {
  document.getElementById('msg-fourni-sel')?.addEventListener('change', e => {
    S.messages_fourni = parseInt(e.target.value, 10) || null;
    if (S.messages_fourni) loadMessages(S.ao.id, S.messages_fourni).then(() => render());
  });
  document.getElementById('btn-send-msg')?.addEventListener('click', async () => {
    const msg = document.getElementById('msg-body').value.trim();
    if (!msg) return;
    try {
      await api('/api/ao/'+S.ao.id+'/fournisseurs/'+S.messages_fourni+'/messages',
        {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({message: msg})});
      document.getElementById('msg-body').value = '';
      showToast('Message envoyé.', 'success');
      await loadMessages(S.ao.id, S.messages_fourni); render();
    } catch(e) { showToast(e.message, 'danger'); }
  });
}

function renderMessagerie() {
  return '<div id="tab-messages"></div>';
}

function renderDocuments() {
  const aoId = S.ao.id;
  return api('/api/ao/'+aoId+'/pieces-jointes').then(pjs => {
    let rows = (pjs||[]).map(pj => '<tr><td>'+escHtml(pj.filename)+'</td><td>'+Math.round((pj.taille_octets||0)/1024)+' Ko</td><td>'+escHtml(pj.date)+'</td>'+
      '<td><a class="btn btn-ghost btn-sm" href="/api/ao/'+aoId+'/pieces-jointes/'+pj.id+'/download">Télécharger</a> '+
      '<button class="btn btn-ghost btn-sm btn-del-pj" data-id="'+pj.id+'">Supprimer</button></td></tr>').join('');
    if (aoCartes()) {
      const lignes = (pjs||[]).map(pj =>
        '<div class="msf-row" style="cursor:default">'+
          '<span class="msf-row-ico'+(pj.vu_par_fournisseur?'':' msf-row-ico--muted')+'">'+icon('file-text',16)+'</span>'+
          '<span class="msf-row-txt"><b>'+escHtml(pj.filename)+'</b>'+
            '<span>'+Math.round((pj.taille_octets||0)/1024)+' Ko · '+escHtml(pj.date)+
            (pj.vu_par_fournisseur?' · vu par le fournisseur':'')+'</span></span>'+
          '<a class="btn-icon" href="/api/ao/'+aoId+'/pieces-jointes/'+pj.id+'/download" '+
            'title="Télécharger" aria-label="Télécharger" style="width:40px;height:40px">'+icon('download',16)+'</a>'+
          '<button class="btn-icon btn-del-pj" data-id="'+pj.id+'" title="Supprimer" '+
            'aria-label="Supprimer" style="width:40px;height:40px">'+icon('trash',16)+'</button>'+
        '</div>').join('');
      return '<input type="file" id="pj-file" style="display:none">'+
        '<button class="btn btn-accent" id="btn-pj-upload" style="width:100%;min-height:46px;margin-bottom:12px">'+
          icon('plus',15)+' <span id="btn-pj-upload-label">Choisir un document</span></button>'+
        '<div id="pj-file-name" style="font-size:12px;color:var(--muted);margin-bottom:12px"></div>'+
        '<div class="msf-rows">'+(lignes||'<div class="msf-empty">Aucun document</div>')+'</div>'+
        '<p style="font-size:11px;color:var(--muted);margin-top:12px">Taille max. 10 Mo par fichier.</p>';
    }
    return '<div class="card"><p style="font-size:12px;color:var(--muted);margin-bottom:12px">Taille max. 10 Mo par fichier.</p>'+
      '<input type="file" id="pj-file" style="display:none">'+
      '<button class="btn btn-accent btn-sm" id="btn-pj-upload">'+icon('plus',14)+' <span id="btn-pj-upload-label">Choisir un document</span></button>'+
      '<span id="pj-file-name" style="margin-left:12px;font-size:12px;color:var(--muted)"></span>'+
      '<table class="data-table" style="margin-top:16px"><thead><tr><th>Fichier</th><th>Taille</th><th>Date</th><th></th></tr></thead><tbody>'+
      (rows||'<tr><td colspan="4" style="color:var(--muted)">Aucun document</td></tr>')+'</tbody></table></div>';
  });
}

function bindListEvents() {
  document.getElementById('btn-new-ao')?.addEventListener('click', openCreateAoWizard);
  document.querySelectorAll('.filter-tab').forEach(b => b.addEventListener('click', async () => {
    S.filtre = b.dataset.f;
    try { await loadList(); } catch(e) { showToast(e.message || 'Erreur de chargement.', 'danger'); }
    render();
  }));
  document.querySelectorAll('.btn-view').forEach(b => b.addEventListener('click', () => openDetail(parseInt(b.dataset.id,10))));
  // Réf produit cliquable dans le titre → ouvre la fiche produit
  document.querySelectorAll('.ao-prod-ref-link').forEach(a => a.addEventListener('click', e => {
    e.preventDefault(); e.stopPropagation();
    openProduitByRef(a.dataset.ref);
  }));
  document.querySelectorAll('.btn-restore-ao').forEach(b => b.addEventListener('click', async () => {
    const id = parseInt(b.dataset.id, 10);
    try {
      await api('/api/ao/' + id + '/restaurer', {method: 'POST'});
      showToast('AO restaure.', 'success');
      await loadList();
      render();
    } catch(e) { showToast(e.message || 'Erreur restauration.', 'danger'); }
  }));
  document.querySelectorAll('.btn-del-ao-def').forEach(b => b.addEventListener('click', async () => {
    const id = parseInt(b.dataset.id, 10);
    const ref = b.dataset.ref || '';
    if (!confirm('Supprimer DEFINITIVEMENT l\'AO ' + ref + ' ? Cette action est irreversible.')) return;
    try {
      await api('/api/ao/' + id + '/definitif', {method: 'DELETE'});
      showToast('AO supprime definitivement.', 'success');
      await loadList();
      render();
    } catch(e) { showToast(e.message || 'Erreur suppression definitive.', 'danger'); }
  }));
  document.querySelectorAll('.btn-del-ao').forEach(b => b.addEventListener('click', (e) => {
    e.stopPropagation();
    openModalConfirmDelete(parseInt(b.dataset.id,10), b.dataset.ref, b.dataset.statut);
  }));
  document.querySelectorAll('.btn-dup-ao').forEach(b => b.addEventListener('click', (e) => {
    e.stopPropagation();
    openModalDuplicate(parseInt(b.dataset.id,10), b.dataset.ref, b.dataset.titre);
  }));
  document.querySelectorAll('.btn-cloturer-ao').forEach(b => b.addEventListener('click', async (e) => {
    e.stopPropagation();
    const id = parseInt(b.dataset.id, 10);
    const ref = b.dataset.ref || '';
    if (!confirm('Clôturer l\'appel d\'offres ' + ref + ' ? Les fournisseurs ne pourront plus répondre.')) return;
    try {
      await api('/api/ao/' + id + '/cloturer', {method:'PATCH', headers:{'Content-Type':'application/json'}, body: JSON.stringify({})});
      showToast('Appel d\'offre clôturé.', 'success');
      await loadList();
      render();
    } catch(err) { showToast(err.message || 'Erreur clôture.', 'danger'); }
  }));
}

function bindDetailEvents() {
  document.getElementById('btn-back')?.addEventListener('click', backToList);
  document.getElementById('bc-list')?.addEventListener('click', e => { e.preventDefault(); backToList(); });
  document.querySelectorAll('.detail-tab').forEach(b => b.addEventListener('click', () => setTab(b.dataset.tab)));
  // AO params panel : transport % + EUR/USD
  (function bindAoParamsPanel(){
    const inpT = document.getElementById('app-transport');
    const help = document.getElementById('app-transport-help');
    if (inpT) {
      inpT.addEventListener('input', () => { if (help) help.textContent = formatTransportHelper(inpT.value); });
      inpT.addEventListener('change', () => {
        const v = Math.max(0, Math.min(100, parseFloat(inpT.value) || 0));
        inpT.value = v;
        if (S.ao) saveAoTransport(S.ao.id, v);
      });
    }
    const inpU = document.getElementById('app-eur-usd');
    if (inpU) {
      loadEurUsdRate();
      inpU.addEventListener('change', () => {
        const v = parseFloat(inpU.value);
        if (!isNaN(v) && v > 0) saveEurUsdRate(v);
      });
    }
  })();
  document.querySelectorAll('.detail-hdr .btn-nav-prev, .detail-hdr .btn-nav-next').forEach(btn => {
    btn.addEventListener('click', () => {
      const arr = filteredAos();
      const idx = arr.findIndex(x => String(x.id) === String(S.ao.id));
      if (idx < 0) return;
      const target = btn.classList.contains('btn-nav-prev') ? arr[idx-1] : arr[idx+1];
      if (target) openDetail(target.id);
    });
  });
  document.getElementById('btn-envoyer')?.addEventListener('click', () => {
    // Nombre pertinent = ceux qui seront réellement contactés côté backend
    // (POST /envoyer ne traite que statut='invite' AND date_envoi IS NULL).
    const st = S.ao ? S.ao.statut : null;
    const n = st === 'brouillon'
      ? (S.detail.fournisseurs||[]).length
      : (S.detail.fournisseurs||[]).filter(f => !f.date_envoi && f.statut === 'invite').length;
    openModalConfirmEnvoi(n);
  });
  document.getElementById('btn-cloturer')?.addEventListener('click', openCloturerAoModal);
  document.getElementById('btn-add-ligne')?.addEventListener('click', () => openModalLigne(null));
  document.querySelectorAll('.btn-edit-ligne').forEach(b => {
    b.addEventListener('click', () => {
      const l = (S.detail.lignes||[]).find(x => x.id == b.dataset.id);
      if (l) openModalLigne(l);
    });
  });
  document.querySelectorAll('.btn-del-ligne').forEach(b => b.addEventListener('click', async () => {
    if (!confirm('Supprimer cette ligne ?')) return;
    try {
      await api('/api/ao/'+S.ao.id+'/lignes/'+b.dataset.id, {method:'DELETE'});
      showToast('Ligne supprimée.', 'success');
      await loadDetail(S.ao.id); render();
    } catch(e) { showToast(e.message, 'danger'); }
  }));
  // Ref produit cliquable dans la liste des lignes d'un AO → ouvre la fiche produit
  document.querySelectorAll('.ao-ligne-ref-link').forEach(a => a.addEventListener('click', async (e) => {
    e.preventDefault();
    const ref = a.dataset.ref || '';
    const aoId = S.ao?.id;
    await openProduitByRef(ref, aoId ? {section: 'ao', ao_id: aoId} : null);
  }));
  // Séries — déplier / plier
  document.querySelectorAll('.ao-series-toggle').forEach(b => b.addEventListener('click', () => {
    const id = parseInt(b.dataset.id, 10);
    if (!S.openSeriesLignes) S.openSeriesLignes = new Set();
    if (S.openSeriesLignes.has(id)) S.openSeriesLignes.delete(id);
    else S.openSeriesLignes.add(id);
    render();
  }));
  document.querySelectorAll('.btn-add-serie').forEach(b => b.addEventListener('click', () => {
    const lid = parseInt(b.dataset.lid, 10);
    openModalSerie(lid, null);
  }));
  document.querySelectorAll('.btn-edit-serie').forEach(b => b.addEventListener('click', () => {
    const lid = parseInt(b.dataset.lid, 10);
    const sid = parseInt(b.dataset.sid, 10);
    const ligne = (S.detail.lignes||[]).find(x => x.id === lid);
    const serie = ligne && (ligne.series||[]).find(x => x.id === sid);
    if (serie) openModalSerie(lid, serie);
  }));
  document.querySelectorAll('.btn-del-serie').forEach(b => b.addEventListener('click', async () => {
    if (!confirm('Supprimer cette série ?')) return;
    const lid = parseInt(b.dataset.lid, 10);
    const sid = parseInt(b.dataset.sid, 10);
    try {
      await api('/api/ao/'+S.ao.id+'/lignes/'+lid+'/series/'+sid, {method:'DELETE'});
      showToast('Série supprimée.', 'success');
      await loadDetail(S.ao.id); render();
    } catch(e) { showToast(e.message, 'danger'); }
  }));
  document.getElementById('btn-add-f')?.addEventListener('click', openAddFournisseurModalV2);
  document.querySelectorAll('.btn-copy').forEach(b => b.addEventListener('click', () => {
    const f = (S.detail.fournisseurs||[]).find(x => x.token === b.dataset.token);
    const url = (BASE_URL||location.origin).replace(/\/$/,'')+'/portail/ao/'+b.dataset.token;
    navigator.clipboard.writeText(url).then(() => showToast('Lien copié.', 'success')).catch(() => showToast('Copie impossible', 'danger'));
  }));
  document.querySelectorAll('.btn-msg').forEach(b => b.addEventListener('click', () => {
    S.messages_fourni = parseInt(b.dataset.id, 10);
    setTab('messages');
  }));
  document.querySelectorAll('.btn-tl').forEach(b => b.addEventListener('click', () => {
    openTimelineModal(parseInt(b.dataset.id, 10));
  }));
  document.querySelectorAll('.btn-edit-f').forEach(b => {
    b.onclick = () => openEditFournisseurAoModal(parseInt(b.dataset.id, 10));
  });
  document.querySelectorAll('.btn-del-f').forEach(b => b.addEventListener('click', async () => {
    if (!confirm('Supprimer ce fournisseur ?')) return;
    try {
      await api('/api/ao/'+S.ao.id+'/fournisseurs/'+b.dataset.id, {method:'DELETE'});
      showToast('Fournisseur supprimé.', 'success');
      await loadDetail(S.ao.id); render();
    } catch(e) { showToast(e.message, 'danger'); }
  }));
  // Bouton document tout-en-un : premier clic ouvre le file picker ; onchange déclenche l'upload direct.
  const pjFile = document.getElementById('pj-file');
  const pjBtnLabel = document.getElementById('btn-pj-upload-label');
  const pjFileName = document.getElementById('pj-file-name');
  const pjBtn = document.getElementById('btn-pj-upload');
  if (pjBtn && pjFile) {
    pjBtn.addEventListener('click', async () => {
      const f = pjFile.files[0];
      if (!f) {
        // Pas de fichier : ouvre le picker
        pjFile.click();
        return;
      }
      // Sinon : upload direct
      if (f.size > 10*1024*1024) { showToast('Fichier trop volumineux (max 10 Mo).', 'danger'); return; }
      pjBtn.disabled = true;
      const fd = new FormData();
      fd.append('file', f);
      try {
        await api('/api/ao/'+S.ao.id+'/pieces-jointes', {method:'POST', body: fd});
        showToast('Document ajouté.', 'success');
        render();
      } catch(e) {
        showToast(e.message, 'danger');
        pjBtn.disabled = false;
      }
    });
    pjFile.addEventListener('change', async () => {
      const f = pjFile.files[0];
      if (!f) { if (pjBtnLabel) pjBtnLabel.textContent = 'Choisir un document'; if (pjFileName) pjFileName.textContent = ''; return; }
      if (f.size > 10*1024*1024) { showToast('Fichier trop volumineux (max 10 Mo).', 'danger'); pjFile.value = ''; return; }
      // Upload direct au moment où le fichier est sélectionné
      if (pjFileName) pjFileName.textContent = f.name;
      if (pjBtnLabel) pjBtnLabel.textContent = 'Ajouter le document';
      pjBtn.disabled = true;
      const fd = new FormData();
      fd.append('file', f);
      try {
        await api('/api/ao/'+S.ao.id+'/pieces-jointes', {method:'POST', body: fd});
        showToast('Document ajouté.', 'success');
        render();
      } catch(e) {
        showToast(e.message, 'danger');
        pjBtn.disabled = false;
      }
    });
  }
  document.querySelectorAll('.btn-del-pj').forEach(b => b.addEventListener('click', async () => {
    if (!confirm('Supprimer ce document ?')) return;
    try {
      await api('/api/ao/'+S.ao.id+'/pieces-jointes/'+b.dataset.id, {method:'DELETE'});
      showToast('Document supprimé.', 'success');
      render();
    } catch(e) { showToast(e.message, 'danger'); }
  }));
  // Depliant d'une offre : on garde sa place dans la liste, donc on ne
  // recharge rien — seul l'etat local change et la vue se redessine.
  document.querySelectorAll('.ao-offre-toggle').forEach(b => {
    b.addEventListener('click', () => {
      if (!S.openOffres) S.openOffres = {};
      const k = b.dataset.offre;
      if (S.openOffres[k]) delete S.openOffres[k]; else S.openOffres[k] = 1;
      render();
    });
  });
  // Devise de la quotation fournisseur : corrigée par SIFA quand le
  // fournisseur a coché la mauvaise. Tous les prix en découlent → recalcul.
  document.querySelectorAll('.inp-devise-fourni').forEach(sel => {
    sel.addEventListener('change', async () => {
      const rid = sel.dataset.rep;
      if (!rid) return;
      try {
        await saveReponsePricing(rid, {devise: sel.value});
        if (S.ao) { await loadComparaison(S.ao.id); render(); }
        showToast('Devise fournisseur enregistrée.', 'success');
      } catch(e) { showToast(e.message || 'Erreur devise.', 'danger'); }
    });
  });
  document.querySelectorAll('.inp-unite-quot').forEach(sel => {
    sel.addEventListener('change', async () => {
      const rid = sel.dataset.rep;
      if (!rid) return;
      try {
        await saveReponsePricing(rid, {unite_quotation: sel.value});
        // refetch entire comparaison pour recalculer les prix
        if (S.ao) { await loadComparaison(S.ao.id); render(); }
      } catch(e) { showToast(e.message || 'Erreur unite.', 'danger'); }
    });
  });
  document.querySelectorAll('.inp-coef').forEach(inp => {
    inp.addEventListener('change', async () => {
      const rid = inp.dataset.rep;
      const v = parseFloat(inp.value);
      if (!rid || isNaN(v) || v <= 0) { showToast('Coefficient invalide.', 'danger'); return; }
      try {
        await saveReponsePricing(rid, {coef: v});
        // refetch pour recalculer le prix de vente affiché
        if (S.ao) { await loadComparaison(S.ao.id); render(); }
      } catch(e) { showToast(e.message, 'danger'); }
    });
  });
  document.querySelectorAll('.inp-dev-devis').forEach(sel => {
    sel.addEventListener('change', async () => {
      const rid = sel.dataset.rep;
      if (!rid) return;
      try {
        await saveReponsePricing(rid, {devise_prix_devis: sel.value});
        showToast('Devise enregistrée.', 'success');
      } catch(e) { showToast(e.message, 'danger'); }
    });
  });
  // Marge : multiplicateur commercial par réponse (prix de vente = condi × coef × marge)
  document.querySelectorAll('.inp-marge').forEach(inp => {
    inp.addEventListener('change', async () => {
      const rid = inp.dataset.rep;
      const v = parseFloat(inp.value);
      if (!rid || isNaN(v) || v <= 0) { showToast('Marge invalide.', 'danger'); return; }
      try {
        await saveReponsePricing(rid, {marge: v});
        // refetch pour recalculer le prix de vente affiché
        if (S.ao) { await loadComparaison(S.ao.id); render(); }
      } catch(e) { showToast(e.message, 'danger'); }
    });
  });
  // Alerte "Compléter fiche" : ouvre le formulaire produit
  document.querySelectorAll('.btn-fiche-alerte').forEach(b => b.addEventListener('click', async () => {
    const ref = b.dataset.ref || '';
    await openProduitByRef(ref, {section: 'ao', ao_id: S.ao ? S.ao.id : null});
  }));
  // Bouton "Saisir" — saisie manuelle d'une quotation reçue hors portail (email/tel)
  document.querySelectorAll('.btn-saisir-prix').forEach(b => b.addEventListener('click', () => {
    openModalSaisieManuelle({
      ligne_id: parseInt(b.dataset.lid, 10),
      ao_fournisseur_id: parseInt(b.dataset.fid, 10),
      nom_fournisseur: b.dataset.fournisseur || '',
      ref_produit: b.dataset.ref || ''
    });
  }));
}

function openModalSaisieManuelle(ctx) {
  S.modal = 'saisie-manuelle';
  // Étape 1 : avertissement, puis étape 2 : formulaire
  S.modalData = {step: 'warn', ctx: ctx, quotation: '', devise: 'EUR', unite_quotation: 'bobine', delai_jours: '', commentaire: ''};
  renderModal();
}

function render() {
  const ae = document.activeElement;
  const focusId = ae?.id;
  const caretStart = ae?.selectionStart;
  const caretEnd = ae?.selectionEnd;
  const scrollEl = document.getElementById('scroll-area');
  const scrollTop = scrollEl ? scrollEl.scrollTop : 0;

  const root = document.getElementById('root');
  const mob = aoMobileTitle();
  const navHtml = renderAoSidebarNavHtml();

  root.innerHTML =
    '<div class="sidebar-overlay" id="sb-overlay"></div>'+
    '<nav class="sidebar"><div class="logo"><div class="logo-brand">My<span>AO</span></div><div class="logo-sub">by SIFA</div></div>'+
    '<div class="sidebar-nav msb-nav">'+navHtml+'</div>'+
    // Pied commun (static/mysifa_sidebar.js) : l'emplacement se remplit dès son insertion.
    '<div class="sidebar-bottom msb-footer" data-msb-footer data-msb-app="MyAO" data-msb-version="__V_LABEL__"></div></nav>'+
    '<div class="main"><div class="mobile-topbar">'+
    '<button type="button" class="mobile-menu-btn" id="btn-menu">'+icon('menu',20)+'</button>'+
    '<div><div class="mobile-topbar-title">'+escHtml(mob.title)+'</div><div class="mobile-topbar-sub">'+escHtml(mob.sub)+'</div></div>'+
    '<button type="button" class="mobile-home-btn" id="btn-home-m">'+icon('home',20)+'</button></div>'+
    '<div class="scroll-area" id="scroll-area"></div></div>';

  document.getElementById('sb-overlay').onclick = closeSidebar;
  document.getElementById('btn-menu').onclick = toggleSidebar;
  document.getElementById('btn-home-m').onclick = () => location.href = '/';
  document.querySelectorAll('.sidebar .nav-btn[data-section]').forEach(b => {
    b.onclick = () => goToAoSection(b.dataset.section);
  });

  const area = document.getElementById('scroll-area');
  if (S.section === 'produits') {
    if (S.produitView === 'form' && S.produitForm) {
      area.innerHTML = renderProduitForm();
      bindProduitFormEvents();
    } else {
      area.innerHTML = renderProduits();
      bindProduitsEvents();
    }
  } else if (S.section === 'fournisseurs') {
    area.innerHTML = renderFournisseursSection();
    bindFournisseursEvents();
  } else if (S.section === 'prospects') {
    // Section autonome : static/mysifa_ao_prospects.js (son état, sa carte).
    if (window.MyAOProspects) MyAOProspects.monter(area);
    else area.innerHTML = '<div class="card empty-state"><strong>Prospects indisponibles</strong>Recharger la page.</div>';
  } else if (S.view === 'list') {
    area.innerHTML = renderList();
    bindListEvents();
  } else if (S.detail && S.ao) {
    let tabHtml = renderDetailHeader();
    if (S.tab === 'lignes') tabHtml += renderLignes();
    else if (S.tab === 'fournisseurs') tabHtml += renderFournisseurs();
    else if (S.tab === 'comparaison') tabHtml += renderComparaison();
    else if (S.tab === 'messages') tabHtml += '<div id="tab-messages-wrap"></div>';
    else if (S.tab === 'documents') tabHtml += '<div id="tab-docs">Chargement…</div>';
    area.innerHTML = tabHtml;
    bindDetailEvents();
    if (S.tab === 'messages') {
      const wrap = document.getElementById('tab-messages-wrap');
      if (wrap) { renderMessagerieContent(wrap); bindMessagerieEvents(); }
    } else if (S.tab === 'documents') {
      renderDocuments().then(html => {
        const el = document.getElementById('tab-docs');
        if (el) { el.outerHTML = html; bindDetailEvents(); }
      });
    }
  } else {
    area.innerHTML = '<div class="card empty-state"><strong>Chargement…</strong></div>';
  }

  const newScroll = document.getElementById('scroll-area');
  if (newScroll) newScroll.scrollTop = scrollTop;
  if (focusId) {
    const el = document.getElementById(focusId);
    if (el) {
      el.focus();
      if (caretStart != null) try { el.setSelectionRange(caretStart, caretEnd); } catch(e) {}
    }
  }
}

""" + AO_PRODUIT_FORM_JS + r"""
(async function init() {
  const embedded = S.user && S.user.id;
  // Pied commun : le support garde la fenêtre MyAO (toasts « danger », api de
  // la page) et la bascule de thème re-rend la page, comme l'ancien bouton.
  if (window.MySifaSidebar) MySifaSidebar.configure({ onSupport: openSupport, onTheme: render });
  try {
    const me = await api('/api/auth/me');
    if (me && me.id) {
      S.user = me;
    } else if (!embedded) {
      redirectToLogin();
      return;
    }
  } catch (e) {
    if (e.status === 401 || !embedded) {
      redirectToLogin();
      return;
    }
  }
  const u = S.user || {};
  if (u.id && window.MySifaSidebar) MySifaSidebar.setUser(u);
  if (u.id) {
    window.__MYSIFA_UID__ = u.id;
    window.__MYSIFA_NOM__ = u.nom || '';
    window.__MYSIFA_ROLE__ = u.role || '';
    window.__MYSIFA_USER__ = { nom: u.nom || '', role: u.role || '' };
  }
  if (window._CW && typeof window._CW.syncUser === 'function') window._CW.syncUser();
  if (window.MySifaDock && typeof window.MySifaDock.bootPageWidgets === 'function') {
    window.MySifaDock.bootPageWidgets();
  }
  const loads = await Promise.allSettled([loadList(), loadCarnet(), loadProduits(), loadMatieresForProduit()]);
  const labels = ['appels d\'offres', 'carnet fournisseurs', 'produits', 'matières'];
  const errors = [];
  loads.forEach((res, i) => {
    if (res.status === 'rejected') {
      if (res.reason && res.reason.status === 401) errors.push({ auth: true });
      else errors.push({ msg: (res.reason && res.reason.message) || labels[i] });
    }
  });
  if (errors.some(x => x.auth)) {
    redirectToLogin();
    return;
  }
  if (errors.length) {
    showToast('Chargement partiel : ' + errors.map(x => x.msg).join(' · '), 'danger');
    if (!S.aos) S.aos = [];
    if (!S.carnet) S.carnet = [];
    if (!S.produits) S.produits = [];
    if (!S.matieres) S.matieres = {};
  }
  render();
  // Adresse : section, AO, onglet, produit, fenêtre (static/ao_url.js).
  try { if (typeof aoDemarrerUrl === 'function') await aoDemarrerUrl(); } catch (e) {}
})();
</script>
<script src="/static/mysifa_impersonate.js?v=3"></script>
</body>
</html>"""
