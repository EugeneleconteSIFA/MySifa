"""MySifa — Page Saisie Production (Fabrication) v1.0

Route dédiée : /fabrication
Accessible : rôle fabrication + admins
Page standalone (architecture identique à stock_page.py).
"""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from config import (APP_VERSION, APP_ORG_NAME, FSC_WARNING_PROD, ROLES_AIDE_MACHINE,
                    MACHINE_CODE_ARRET_A_PRECISER, ROLES_MACHINE_DIRECT, STOCK_UNITE_VENTE_DEFAUT)
from app.services.auth_service import get_current_user, is_fabrication, is_admin, effective_role
from app.web.access_denied import access_denied_response
from app.web.traca_guide_js import TRACA_GUIDE_SCRIPT_BLOCK
# Étiquette d'avertissement FSC : gabarit + logique d'impression partagés
# avec le planning de production (app/web/planning_page.py).
from app.web.fsc_label_js import FSC_LABEL_SCRIPT_BLOCK
# v1.7 — modal partage pour impression de PDF (OF, fiches techniques) vers
# une imprimante bureautique via l'agent local. Cf. app/web/print_modal.py.
from app.web.print_modal import PRINT_MODAL_CSS, PRINT_MODAL_JS

router = APIRouter()


def _js_escape(s: str) -> str:
    """Escape pour usage dans une string JS single-quotée."""
    return (
        s.replace("\\", "\\\\")
         .replace("'", "\\'")
         .replace("\n", "\\n")
         .replace("\r", "")
    )


@router.get("/fabrication", response_class=HTMLResponse)
def fabrication_page(request: Request):
    try:
        user = get_current_user(request)
    except HTTPException as e:
        if e.status_code == 401:
            return RedirectResponse(url="/?next=/fabrication", status_code=302)
        raise
    if not (is_fabrication(user) or is_admin(user)):
        return access_denied_response("Saisie Production")
    # Substitution du placeholder de branding (org name paramétrable, défaut SIFA).
    html = FABRICATION_HTML.replace("__APP_ORG_NAME__", _js_escape(APP_ORG_NAME))
    html = html.replace(
        "__STOCK_UNITE_VENTE_DEFAUT__", _js_escape(STOCK_UNITE_VENTE_DEFAUT)
    )
    # Consigne FSC atelier : texte tenu dans config.py (FSC_WARNING_PROD), pas
    # dans le template. C'est une exigence de chaîne de contrôle FSC — elle ne
    # doit pas pouvoir être réécrite au fil des retouches d'interface.
    html = html.replace("__FSC_WARNING_PROD__", _js_escape(FSC_WARNING_PROD))
    # Onglet « Aide machine » : affiché selon ROLES_AIDE_MACHINE (config.py),
    # la même liste que celle qui garde l'API /api/aide-machine.
    html = html.replace("__AIDE_MACHINE_OUVERT__",
                        "true" if effective_role(user) in ROLES_AIDE_MACHINE else "false")
    # Onglet « En direct » (données automate) : ROLES_MACHINE_DIRECT, la même
    # liste que celle qui garde /api/machine/direct.
    html = html.replace("__MACHINE_DIRECT_OUVERT__",
                        "true" if effective_role(user) in ROLES_MACHINE_DIRECT else "false")
    html = html.replace("__CODE_ARRET_A_PRECISER__", _js_escape(MACHINE_CODE_ARRET_A_PRECISER))
    return HTMLResponse(
        content=html,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


FABRICATION_HTML = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, user-scalable=no">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="theme-color" content="#0a0e17">
<title>Saisie Production — MySifa</title>
<link rel="icon" type="image/png" sizes="512x512" href="/static/mys_icon_512.png">
<link rel="apple-touch-icon" href="/static/mys_icon_180.png">
<link rel="stylesheet" href="/static/support_widget.css">
<link rel="stylesheet" href="/static/mysifa_theme.css?v=__V_LABEL__">
<link rel="stylesheet" href="/static/mysifa_user_chip.css">
<link rel="stylesheet" href="/static/mysifa_sidebar.css?v=__V_LABEL__">
<link rel="stylesheet" href="/static/mysifa_stock_modals.css?v=fiche2-mp2">
<style>
*,*::before,*::after{margin:0;padding:0;box-sizing:border-box}
/* tokens : static/mysifa_theme.css — ici, seulement les écarts */
:root{--c1:#38bdf8;--footer-h:190px;}

html,body{height:100%;overflow:hidden}
body{font-family:'Segoe UI',system-ui,sans-serif;background:var(--bg);color:var(--text)}
::-webkit-scrollbar{width:4px;height:4px}
::-webkit-scrollbar-thumb{background:var(--border);border-radius:2px}
button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
button:focus:not(:focus-visible){outline:none}
input,select,textarea{font-family:inherit;color:var(--text)}

/* ── Root grid ──────────────────────────────────────────────── */
#root{
  display:grid;
  grid-template-columns:248px 1fr;
  grid-template-rows:1fr var(--footer-h);
  height:100vh;
  overflow:hidden;
}

/* ── Sidebar ────────────────────────────────────────────────── */
.fab-sidebar{
  grid-column:1;grid-row:1;
  background:var(--card);
  border-right:1px solid var(--border);
  display:flex;flex-direction:column;
  overflow:hidden;
}
.fab-sidebar-head{
  padding:14px 12px 10px;
  border-bottom:1px solid var(--border);
  flex-shrink:0;
}
.fab-sidebar-brand{font-size:14px;font-weight:800;line-height:1.2}
.fab-sidebar-brand span{color:var(--accent)}
.fab-sidebar-sub{font-size:10px;color:var(--muted);letter-spacing:1.2px;text-transform:uppercase;margin-top:2px}
.fab-sidebar-list{flex:1;overflow-y:auto;padding:6px 6px}
.fab-ops-group{margin-bottom:2px}
/* Titres de catégorie (.fab-ops-label) : format commun .msb-section de
   static/mysifa_sidebar.css (v3.3.0). L'ancienne règle (9px, --muted), chargée
   après le composant, l'écrasait. Seul écart : pas de filet sur le premier
   titre, l'en-tête de la sidebar en porte déjà un juste au-dessus. */
.fab-sidebar-list>.fab-ops-group:first-child>.msb-section{border-top-color:transparent;margin-top:0}
.fab-op-btn{
  display:flex;align-items:center;gap:8px;
  width:100%;padding:7px 8px;border-radius:6px;
  border:none;background:transparent;cursor:pointer;
  font-family:inherit;text-align:left;font-size:12px;
  color:var(--text2);transition:all .12s;
  user-select:none;
}
.fab-op-btn:hover{background:var(--accent-bg);color:var(--text)}
.fab-op-btn:active{transform:scale(.97)}
.fab-op-btn--disabled{opacity:.35;cursor:not-allowed}
.fab-op-btn--disabled:hover{background:transparent;color:var(--text2)}
.fab-op-code{
  font-family:monospace;font-size:11px;font-weight:700;
  min-width:24px;text-align:center;
}
.fab-op-label{font-size:12px;line-height:1.3;flex:1}
/* Pied (profil, support, thème, déconnexion, retour, version) : composant
   commun static/mysifa_sidebar.js depuis la v3.3.0. */

/* ── Main ───────────────────────────────────────────────────── */
.fab-main{
  grid-column:2;grid-row:1;
  display:flex;flex-direction:column;
  overflow:hidden;
}
.fab-main-head{
  padding:14px 20px 10px;
  border-bottom:1px solid var(--border);
  flex-shrink:0;
  display:flex;align-items:center;gap:12px;
}
.fab-main-title{font-size:15px;font-weight:800}
.fab-main-sub{font-size:11px;color:var(--muted);margin-left:auto}

/* ── Bandeau FSC atelier ─────────────────────────────────────────
   Posé en PREMIER ENFANT de .fab-main, pas dans le footer : le footer
   info (.fab-footer-info) est masqué en mode opérateur mobile, et cette
   consigne doit rester lisible sur tous les onglets et tous les écrans.
   flex-shrink:0 pour qu'il ne se fasse jamais écraser par le contenu. */
/* Ce bandeau doit se DÉTACHER de l'écran, pas s'y fondre : c'est la seule
   chose qui dit à l'opérateur que le dossier engage une certification. Un
   fond blanc dans les deux thèmes ne tenait pas cette promesse — sur
   l'interface claire, un bloc blanc bordé d'orange se lit comme un encadré
   de plus. On inverse donc selon le thème, et le contraste vient de
   l'opposition au fond de la page :

     interface claire (body.light) → aplat orange soutenu, texte blanc
     interface sombre (défaut)     → aplat clair, texte orange foncé

   Dans les deux cas le bord scintille pour accrocher l'œil de quelqu'un qui
   passe devant l'écran sans s'arrêter. */
@keyframes fscBandeauPulse{
  0%,100%{border-color:#fb923c;box-shadow:inset 0 0 0 2px rgba(251,146,60,.95), 0 0 10px rgba(251,146,60,.35)}
  50%    {border-color:#fed7aa;box-shadow:inset 0 0 0 2px rgba(251,146,60,.35), 0 0 4px rgba(251,146,60,.12)}
}
/* Sur aplat vert, un halo vert ne se verrait pas : c'est un lisere blanc
   qui bat, et l'ombre portee qui donne le relief. */
@keyframes fscBandeauPulseClair{
  0%,100%{border-color:#065f46;box-shadow:inset 0 0 0 2px rgba(255,255,255,.60), 0 0 12px rgba(4,120,87,.45)}
  50%    {border-color:#10b981;box-shadow:inset 0 0 0 2px rgba(255,255,255,.18), 0 0 4px rgba(4,120,87,.14)}
}
/* Produit spécial (Planning › fiche du dossier) : bandeau fixe en tête de
   tous les onglets, comme le FSC, sans pulsation — c'est une information à
   lire avant de lancer, pas une alerte. */
.fab-ps-bandeau{
  flex-shrink:0;display:flex;align-items:center;gap:10px;flex-wrap:wrap;
  margin:8px 12px;padding:9px 16px;font-size:12px;font-weight:700;line-height:1.4;
  background:color-mix(in srgb,var(--accent) 14%,var(--card));color:var(--text);
  border:2px solid var(--accent);border-radius:10px;
}
.fab-ps-badge{
  display:inline-flex;align-items:center;flex-shrink:0;padding:2px 8px;border-radius:5px;
  font-size:10px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;
  background:var(--accent);color:var(--bg);
}
.fab-picker-item--ps{border-right:3px solid var(--accent)}
.fab-fsc-bandeau{
  flex-shrink:0;
  display:flex;align-items:center;gap:10px;flex-wrap:wrap;
  margin:8px 12px;padding:9px 16px;
  font-size:12px;font-weight:700;line-height:1.4;
  background:#ffedd5;
  color:#7c2d12;
  border:2px solid #fb923c;border-radius:10px;
  animation:fscBandeauPulse 1.8s ease-in-out infinite;
}
.fab-fsc-bandeau .fab-fsc-badge{
  background:rgba(124,45,18,.12);color:#7c2d12;border-color:#c2410c;
}
.fab-fsc-bandeau .fab-fsc-bandeau-etat{
  background:rgba(124,45,18,.14);color:#7c2d12;
}

/* Interface claire : l'aplat passe du cote du bandeau, et il prend le vert
   du badge FSC plutot qu'un orange d'alerte — la consigne dit quelle matiere
   monter, pas qu'il y a un probleme ; l'ecart, lui, se lit sur le compteur en
   bout de ligne. #047857 sous du blanc gras tient un contraste de 5,0:1 —
   au-dessus du seuil AA, y compris sur le petit compteur de droite. */
body.light .fab-fsc-bandeau{
  background:#047857;
  color:#fff;
  border-color:#065f46;
  animation:fscBandeauPulseClair 1.8s ease-in-out infinite;
}
body.light .fab-fsc-bandeau .fab-fsc-badge{
  background:rgba(255,255,255,.20);color:#fff;border-color:rgba(255,255,255,.55);
}
body.light .fab-fsc-bandeau .fab-fsc-bandeau-etat{
  background:rgba(255,255,255,.24);color:#fff;
}

/* Écart = dossier FSC dont la traça matière est vide ou non conforme.
   On ne bloque pas la saisie (décision produit) : on rend l'écart
   impossible à ignorer, et il ressort tel quel dans le rapport d'audit.
   Même habillage — le scintillement marque déjà l'exigence, c'est le
   compteur en bout de ligne qui dit si elle est tenue — `is-ecart` reste
   posee sur le noeud pour qui voudrait l'exploiter, sans style propre. */
/* Le scintillement ne doit pas être imposé : bord fixe, même poids
   visuel, aucune animation. */
@media (prefers-reduced-motion: reduce){
  .fab-fsc-bandeau{animation:none;box-shadow:inset 0 0 0 2px rgba(251,146,60,.95)}
  body.light .fab-fsc-bandeau{animation:none;box-shadow:inset 0 0 0 2px rgba(255,255,255,.55)}
}
.fab-fsc-bandeau-txt{flex:1;min-width:180px}
.fab-fsc-bandeau-etat{
  font-size:11px;font-weight:800;letter-spacing:.3px;
  padding:2px 8px;border-radius:20px;flex-shrink:0;
}
.fab-fsc-badge{
  display:inline-flex;align-items:center;gap:4px;flex-shrink:0;
  padding:2px 8px;border-radius:5px;
  font-size:10px;font-weight:800;letter-spacing:.5px;
  background:rgba(52,211,153,.14);
  color:var(--success,#34d399);
  border:1px solid rgba(52,211,153,.45);
}
.fab-fsc-badge.is-ecart{
  background:rgba(251,146,60,.14);color:#fb923c;border-color:rgba(251,146,60,.45);
}
/* Variante « forte » du badge, reservee au footer de saisie : c'est le seul
   endroit ou le badge doit accrocher l'oeil d'un conducteur qui ne regarde
   pas l'ecran en face. Aplat plein + halo, la ou le badge de liste reste
   discret parce qu'il y en a vingt a la suite. */
.fab-fsc-badge--fort{
  padding:4px 11px;border-radius:6px;
  font-size:12px;letter-spacing:.9px;
  background:#047857;color:#fff;border-color:#065f46;
  box-shadow:0 0 0 3px rgba(4,120,87,.25);
  animation:fscBadgeFortPulse 2.2s ease-in-out infinite;
}
.fab-fsc-badge--fort.is-ecart{
  background:#c2410c;color:#fff;border-color:#7c2d12;
  box-shadow:0 0 0 3px rgba(194,65,12,.28);
  animation-name:fscBadgeFortPulseEcart;
}
@keyframes fscBadgeFortPulse{
  0%,100%{box-shadow:0 0 0 3px rgba(4,120,87,.30)}
  50%    {box-shadow:0 0 0 6px rgba(4,120,87,.06)}
}
@keyframes fscBadgeFortPulseEcart{
  0%,100%{box-shadow:0 0 0 3px rgba(194,65,12,.34)}
  50%    {box-shadow:0 0 0 6px rgba(194,65,12,.07)}
}
@media (prefers-reduced-motion: reduce){
  .fab-fsc-badge--fort{animation:none;box-shadow:0 0 0 3px rgba(4,120,87,.30)}
  .fab-fsc-badge--fort.is-ecart{animation:none;box-shadow:0 0 0 3px rgba(194,65,12,.34)}
}
.fab-dossier-ref-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.fab-etat-badge{
  font-size:10px;font-weight:700;padding:3px 10px;border-radius:20px;
  text-transform:uppercase;letter-spacing:.5px;
}
.fab-table-wrap{flex:1;overflow-y:auto;overflow-x:hidden;padding:0}
table.fab-table{width:100%;border-collapse:collapse}
table.fab-table th{
  position:sticky;top:0;z-index:10;
  background:var(--bg);
  font-size:10px;color:var(--muted);
  letter-spacing:1px;text-transform:uppercase;
  padding:8px 10px;text-align:left;
  border-bottom:1px solid var(--border);
  font-weight:700;
}
table.fab-table td{
  padding:8px 10px;font-size:13px;
  border-bottom:1px solid rgba(255,255,255,.04);
  vertical-align:middle;
  color:var(--text2);
}
table.fab-table tr:last-child td{border-bottom:none}
table.fab-table tr.fab-row-last td{
  background:color-mix(in srgb,var(--accent,#22d3ee) 4%,transparent);
}
body.light table.fab-table tr.fab-row-last td{
  background:color-mix(in srgb,var(--accent,#0891b2) 6%,transparent);
}
.fab-time{font-family:monospace;font-size:12px;font-weight:700;color:var(--text);white-space:nowrap;letter-spacing:.2px}
.fab-client-cell{display:inline-block;max-width:150px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;vertical-align:bottom}
/* Saisies : heure seule (la date n'apparaît que pour un autre jour), le code
   d'opération devient une pastille de couleur devant son libellé, et le
   commentaire prend la place qui reste — jamais de défilement horizontal. */
.fab-heure{display:flex;flex-direction:column;line-height:1.15}
.fab-heure-jour{font-size:10px;font-weight:600;color:var(--muted);font-family:inherit}
.fab-op-cell{display:inline-flex;align-items:center;gap:7px;white-space:nowrap}
table.fab-table .fab-metrage,table.fab-table .fab-metrage-btn{white-space:nowrap}
.fab-op-dot{flex:none;width:8px;height:8px;border-radius:50%}
table.fab-table td.fab-td-comment{width:100%;max-width:0}
.fab-machine-cell{white-space:nowrap;font-weight:600;color:var(--text)}
/* Vue admin : bascules de colonnes et de lignes (même dessin que MyProd › Saisies) */
.fab-admin-bascules{display:flex;flex-wrap:wrap;align-items:center;gap:8px 20px;padding:8px 12px;
  border-bottom:1px solid var(--border)}
.fab-bascules-groupe{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
.fab-bascules-lbl{font-size:10px;font-weight:700;letter-spacing:1px;text-transform:uppercase;color:var(--muted);margin-right:2px}
.fab-bascule{display:inline-flex;align-items:center;gap:7px;padding:5px 10px;border-radius:8px;
  border:1px solid var(--border);background:var(--card);color:var(--muted);font-size:12px;font-weight:600;
  cursor:pointer;white-space:nowrap;font-family:inherit}
.fab-bascule:hover{border-color:var(--accent);color:var(--text)}
.fab-bascule.on{color:var(--text)}
.fab-bascule-piste{position:relative;flex-shrink:0;width:26px;height:14px;border-radius:7px;
  background:var(--border);transition:background .15s}
.fab-bascule-pastille{position:absolute;top:2px;left:2px;width:10px;height:10px;border-radius:50%;
  background:var(--card);transition:transform .15s}
.fab-bascule.on .fab-bascule-piste{background:var(--accent)}
.fab-bascule.on .fab-bascule-pastille{transform:translateX(12px)}
/* Lignes : séparées des colonnes par un filet, en pilule, avec la pastille de leur catégorie */
.fab-bascules-lignes{border-left:1px solid var(--border);padding-left:20px}
.fab-bascule-ligne{border-radius:999px}
.fab-bascule-ligne:not(.on) .fab-op-dot{opacity:.4}
@media (max-width:900px){.fab-bascules-lignes{border-left:none;padding-left:0}}
table.fab-table td.fab-td-comment .fab-comment-cell{display:block;max-width:none}
.fab-op-chip{
  display:inline-flex;align-items:center;gap:5px;
  font-size:11px;font-weight:700;padding:2px 8px;border-radius:12px;
}
.fab-op-chip-code{font-family:monospace;font-weight:800;font-size:11px}
.fab-metrage{font-family:monospace;font-size:11px;color:var(--muted)}
/* Métrage corrigeable par le conducteur : la cellule entière est le bouton. */
.fab-metrage-btn{display:inline-flex;align-items:center;gap:6px;font-family:monospace;
  font-size:11px;color:var(--muted);background:var(--bg);border:1px solid var(--border);
  border-radius:6px;padding:3px 8px;cursor:pointer;transition:border-color .12s,color .12s}
.fab-metrage-btn:hover{border-color:var(--accent);color:var(--accent)}
.fab-metrage-btn svg{flex:none;opacity:.7}
.fab-comment-cell{font-size:11px;color:var(--muted);max-width:200px;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.fab-comment-btn{
  border:none;background:transparent;cursor:pointer;color:var(--muted);
  padding:3px 6px;border-radius:4px;font-size:11px;font-family:inherit;
  transition:all .1s;
}
.fab-comment-btn:hover{color:var(--accent);background:var(--accent-bg)}
.fab-empty{
  display:flex;flex-direction:column;align-items:center;justify-content:center;
  padding:60px 20px;color:var(--muted);gap:10px;
  font-size:13px;text-align:center;
}
.fab-empty-icon{font-size:36px;opacity:.4;display:flex;justify-content:center;margin-bottom:6px}
.fab-empty-icon svg{width:32px;height:32px}

/* ── Footer ─────────────────────────────────────────────────── */
.fab-footer{
  grid-column:1/-1;grid-row:2;
  background:var(--card);
  border-top:2px solid var(--border);
  display:grid;
  /* Colonne de gauche un peu plus large : c'est elle qui porte l'identite du
     dossier sur une seule ligne, autant lui donner de quoi l'afficher sans
     defilement dans le cas courant. */
  grid-template-columns:1.2fr auto 1fr;
  gap:16px;
  padding:12px 16px;
  overflow:hidden;
}
.fab-footer.fab-footer--admin{
  display:flex;align-items:center;justify-content:space-between;
  grid-template-columns:unset;flex-wrap:wrap;
}
/* Left: dossier info */
/* Deux lignes, et deux seulement : l'identite du dossier (reference, client,
   laize, format, livraison, OF, machine, ref produit) sur une ligne qui defile
   horizontalement, puis la consigne et les actions sur la suivante. La version
   empilee faisait grimper l'entete a trois ou quatre lignes des que les metas
   passaient a la ligne, et poussait hors de la bande la ligne d'actions — donc
   le bouton Produit et le signalement « deja produit », c'est-a-dire tout ce
   qui doit arreter le conducteur avant qu'il lance la machine. */
/* Colonne d'identite du dossier. `align-items:flex-start` fait que chaque
   bloc prend la largeur de son contenu et pas celle de la colonne : la
   consigne « Bobine » occupe la place de « Bobine », pas un pave vide de
   700 px de large. Seule l'entete est etiree, c'est elle qui defile. */
.fab-footer-info{
  display:flex;flex-direction:column;align-items:flex-start;
  gap:5px;
  overflow:hidden;
  min-width:0;min-height:0;
}
/* Regle de repartition de la colonne, et elle tient a une phrase : dans cette
   bande de hauteur fixe, TOUT est incompressible sauf la consigne. Un dossier
   avec dix lignes de consigne ne peut donc pas pousser le signalement « deja
   produit » hors du cadre — c'est la consigne qui se replie sur ses points de
   suspension (le survol et le clic en donnent l'integralite). */
.fab-footer-info > *{flex:0 0 auto}
.fab-footer-info > .fab-dossier-consigne{flex:0 1 auto;min-height:0}
/* Le footer est une bande de hauteur fixe (--footer-h) en overflow:hidden :
   tout ce qui depasse disparait sans bruit. D'ou l'entete sur une seule ligne
   qui defile horizontalement plutot qu'un pave de metas qui repasse a la
   ligne : la colonne garde une hauteur previsible, et rien ne se fait rogner
   par le bas. */
.fab-dossier-head{
  flex:0 0 auto;min-width:0;align-self:stretch;
  display:flex;align-items:center;flex-wrap:nowrap;gap:10px;
  white-space:nowrap;
  overflow-x:auto;overflow-y:hidden;
  scrollbar-width:thin;padding-bottom:2px;
}
.fab-dossier-head > *{flex:0 0 auto}
.fab-dossier-head::-webkit-scrollbar{height:4px}
.fab-dossier-head::-webkit-scrollbar-thumb{background:var(--border);border-radius:4px}
/* Boutons du dossier EN COURS (aujourd'hui : les deux boutons FSC). Ce qui
   concerne les dossiers passes vit dans .fab-memoire-row, juste au-dessus de
   la consigne. */
.fab-dossier-actions{
  min-width:0;
  display:flex;flex-wrap:wrap;align-items:center;
  gap:6px;padding-top:0;
}
.fab-dossier-ref{
  font-size:15px;font-weight:800;color:var(--accent);
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap;
}
.fab-dossier-client{
  font-size:13px;font-weight:700;color:var(--text);
  max-width:220px;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap;
}
.fab-dossier-meta{display:flex;flex-wrap:nowrap;gap:0 12px;margin-top:0}
/* 12 px et non 10 : ces champs se lisent debout devant la machine, pas assis
   devant l'ecran. Le libelle reste en capitales pour rester distinguable de la
   valeur sans avoir besoin d'une couleur supplementaire. */
.fab-meta-item{
  font-size:12px;color:var(--muted);
  display:flex;align-items:center;gap:5px;white-space:nowrap;
}
.fab-meta-label{font-weight:700;text-transform:uppercase;letter-spacing:.4px;font-size:11px;color:var(--text2)}
/* Seul dans la colonne : marge auto = reste centre verticalement, alors que
   la colonne, elle, aligne son contenu en haut. */
.fab-no-dossier{font-size:12px;color:var(--muted);font-style:italic;margin:auto 0}
/* Reference produit : c'est l'identite du PRODUIT, pas celle de la commande.
   Toujours affichee, et toujours cliquable — c'est la porte d'entree
   permanente vers la memoire produit, independante du bouton Historique
   qui, lui, ne parait que s'il y a quelque chose a voir. */
.fab-produit-btn{
  display:inline-flex;align-items:center;gap:5px;align-self:flex-start;
  background:var(--accent-bg);border:1px solid var(--accent);color:var(--accent);
  border-radius:8px;padding:3px 9px;margin-top:2px;
  font-size:11px;font-weight:800;letter-spacing:.3px;
  cursor:pointer;font-family:inherit;
}
.fab-produit-btn:hover{filter:brightness(1.12)}
.fab-produit-btn .fab-produit-lbl{
  font-weight:700;font-size:9px;text-transform:uppercase;letter-spacing:.5px;opacity:.75;
}
/* La consigne dossier etait tronquee sur une ligne : « ATTENTION : SI PALETTE
   TROP HAUTE - Cartons du... » ne dit rien de ce qu'il faut faire. Elle
   s'affiche desormais sur trois lignes, et se deplie entierement au clic. */
/* Taillee sur son texte, avec un plafond. Au-dela, le texte se termine par des
   points de suspension et le survol en donne l'integralite (attribut title).
   Le clic la rend defilante sur place, pour les ecrans tactiles ou le survol
   n'existe pas. */
.fab-dossier-consigne{
  min-width:0;min-height:0;margin-top:0;
  max-width:min(100%, 520px);
  font-size:13px;line-height:1.45;color:var(--text2);
  background:var(--bg);border:1px solid var(--border);border-left:3px solid var(--warn,#fbbf24);
  border-radius:8px;padding:6px 9px;cursor:pointer;
  display:-webkit-box;-webkit-box-orient:vertical;overflow:hidden;
  /* 4 lignes = ce que la bande laisse une fois l'entete et les actions posees,
     au corps de 13 px. C'est `-webkit-line-clamp` qui dessine les points de
     suspension ; sans nombre de lignes, le texte serait coupe net au bord. */
  -webkit-line-clamp:4;
}
/* Depliee au clic, elle defile a l'interieur de sa propre boite, bornee en
   hauteur : elle ne peut donc pas pousser le reste hors de la bande. */
.fab-dossier-consigne.is-open{-webkit-line-clamp:unset;max-height:130px;overflow-y:auto}
/* Pas de consigne : la case reste, elle le dit, mais elle cesse de crier —
   le liseré orange est reserve a une consigne qui existe vraiment. */
.fab-dossier-consigne.is-vide{
  border-left-color:var(--border);color:var(--muted);font-style:italic;cursor:default;
}
.fab-dossier-consigne.is-vide .fab-dossier-consigne-lbl{color:var(--muted)}
/* Etiquette en ligne, pas en bloc : en bloc elle consommait a elle seule la
   premiere des deux lignes visibles de la consigne. */
.fab-dossier-consigne-lbl{
  display:inline;font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;
  color:var(--warn,#fbbf24);margin-right:6px;
}

/* Center: action buttons */
.fab-footer-actions{
  display:flex;flex-direction:column;align-items:center;gap:8px;
  min-width:240px;
}
.fab-footer-btns{display:flex;gap:8px;flex-wrap:wrap;justify-content:center}
.fab-btn{
  display:inline-flex;align-items:center;gap:7px;
  padding:10px 18px;border-radius:10px;
  border:none;cursor:pointer;font-family:inherit;font-size:13px;
  font-weight:700;transition:all .15s;white-space:nowrap;
}
.fab-btn:hover{filter:brightness(1.1);transform:translateY(-1px)}
.fab-btn:active{transform:translateY(0);filter:brightness(.95)}
.fab-btn:disabled{opacity:.4;cursor:not-allowed;transform:none;filter:none}
.fab-btn-primary{background:var(--accent);color:var(--bg)}
.fab-btn-success{background:var(--success);color:var(--bg)}
.fab-btn-warn{background:var(--warn);color:var(--bg)}
.fab-btn-danger{background:var(--danger);color:#fff}
.fab-btn-ghost{background:var(--accent-bg);color:var(--accent);border:1px solid color-mix(in srgb,var(--accent,#22d3ee) 30%,transparent)}
.fab-btn-muted{background:transparent;color:var(--text2);border:1px solid var(--border)}
.fab-btn-muted:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}
.fab-btn-sm{padding:7px 12px;font-size:12px;border-radius:8px}

/* Theme toggle button */
.fab-theme-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;padding:8px 12px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text2);cursor:pointer;font-size:12px;font-family:inherit;transition:all .15s}
.fab-theme-btn:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}

/* Right: search + comment */
.fab-footer-tools{
  display:flex;flex-direction:column;gap:8px;justify-content:center;
  min-width:0;
}
.fab-search-wrap{display:flex;gap:6px;align-items:center;max-width:440px;width:100%}
.fab-search-input{
  flex:1;background:var(--bg);border:1.5px solid var(--border);
  border-radius:8px;padding:8px 12px;font-size:12px;color:var(--text);
  outline:none;transition:border-color .15s;font-family:inherit;
}
.fab-search-input:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)}
.fab-search-input::placeholder{color:var(--muted)}
.fab-search-btn{
  padding:8px 14px;background:var(--accent);color:#0a0e17;
  border:none;border-radius:8px;cursor:pointer;font-size:12px;
  font-weight:700;font-family:inherit;white-space:nowrap;transition:filter .15s;
}
.fab-search-btn:hover{filter:brightness(1.1)}
.fab-comment-row{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
/* Tout ce qui parle des dossiers PASSES vit dans la colonne de gauche, sous
   l'identite du dossier et au-dessus de la consigne. `flex:0 0 auto` (pose
   par la regle de repartition ci-dessus) le rend incompressible : c'est la
   garantie qu'il reste entierement visible quelle que soit la consigne. */
.fab-memoire-row{display:flex;gap:6px;align-items:center;flex-wrap:wrap;max-width:100%}
.fab-memoire-row:empty{display:none}
.fab-memoire-row .fab-produit-btn{margin-top:0}
/* Un cran plus grand qu'a droite : la colonne de gauche a la place, et ce
   bandeau se lit debout devant la machine. Il reste sur une seule ligne — le
   corps du texte est ce qui garantit qu'on le voit, pas sa surface. */
.fab-memoire-row .pmem-hist-btn{padding:6px 11px;gap:7px;max-width:100%}
.fab-memoire-row .pmem-hist-titre{font-size:12px}
.fab-memoire-row .pmem-hist-detail{font-size:11px}
.fab-memoire-row .pmem-hist-pastille{min-width:19px;height:19px;font-size:11px}
.fab-memoire-row .pmem-hist-tag{font-size:10px}
.fab-comment-hint{font-size:10px;color:var(--muted);flex:1}
.fab-footer-row2{
  display:flex;align-items:center;justify-content:center;gap:8px;
  padding:4px 0 0;width:100%;
}

/* ── Modals ─────────────────────────────────────────────────── */
.fab-modal-overlay{
  position:fixed;inset:0;background:rgba(0,0,0,.7);z-index:1000;
  display:flex;align-items:center;justify-content:center;
  padding:20px;
}
.fab-modal{
  background:var(--card);border:1px solid var(--border);border-radius:16px;
  padding:24px;min-width:320px;max-width:560px;width:100%;
  box-shadow:0 24px 64px rgba(0,0,0,.5);
  animation:fadeUp .18s ease-out;
  max-height:calc(100vh - 40px);overflow-y:auto;
}
@keyframes fadeUp{from{transform:translateY(8px);opacity:0}to{transform:translateY(0);opacity:1}}
.fab-modal-title{font-size:16px;font-weight:800;margin-bottom:16px;color:var(--text)}
.fab-modal-sub{font-size:12px;color:var(--muted);margin-bottom:16px;line-height:1.5}
.fab-field{margin-bottom:14px}
.fab-field label{font-size:11px;font-weight:700;color:var(--text2);display:block;
  margin-bottom:5px;text-transform:uppercase;letter-spacing:.5px}
.fab-field-hint{font-size:11px;color:var(--muted);margin:-2px 0 6px;line-height:1.4}
.fab-field input,.fab-field textarea,.fab-field select{
  width:100%;background:var(--bg);border:1.5px solid var(--border);
  border-radius:8px;padding:10px 12px;font-size:13px;color:var(--text);
  outline:none;font-family:inherit;transition:border-color .15s;
}
.fab-field input:focus,.fab-field textarea:focus,.fab-field select:focus{
  border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)
}
.fab-field textarea{resize:vertical;min-height:70px}
/* Compteur machine : champ texte numerique, pas d'input number. Les fleches
   +/- du navigateur mangeaient la place du chiffre, et un input number ne
   rend pas la position du curseur — chaque re-rendu le renvoyait en fin. */
.fab-metrage-wrap{position:relative}
.fab-field .fab-metrage-wrap input{background:var(--card);font-size:20px;font-weight:700;
  padding:10px 44px 10px 14px;font-variant-numeric:tabular-nums;letter-spacing:.5px}
.fab-metrage-unite{position:absolute;right:14px;top:50%;transform:translateY(-50%);
  font-size:14px;font-weight:700;color:var(--muted);pointer-events:none}
.fab-metrage-lu{font-size:12px;color:var(--muted);margin-top:6px;min-height:16px;
  font-variant-numeric:tabular-nums}
.fab-metrage-lu b{color:var(--text)}
.fab-metrage-lu.ok .fab-metrage-ecart{color:var(--success)}
.fab-metrage-lu.ko{color:var(--danger)}
/* Reprise du dernier releve au demarrage d'un dossier : seulement a partir
   du 2e dossier depuis l'arrivee (le compteur n'a pas bouge entre la fin du
   precedent et ce debut). Le premier dossier se releve sur la machine. */
.fab-metrage-ligne{display:flex;gap:8px;align-items:flex-start}
.fab-metrage-ligne>div:first-child{flex:1;min-width:0}
.fab-metrage-reprise{flex:none;display:inline-flex;align-items:center;justify-content:center;
  width:48px;height:48px;border-radius:10px;border:1px solid var(--border);background:var(--bg);
  color:var(--text);cursor:pointer}
.fab-metrage-reprise:hover{border-color:var(--accent);color:var(--accent)}
/* Moteur de saisie d'outil : resultats sous le champ de recherche. La liste
   reste dans le flux (pas en absolu) — sur un ecran d'atelier, un calque qui
   recouvre le champ suivant se ferme par accident au premier effleurement. */
.fab-outil-res{margin-top:6px;display:flex;flex-direction:column;gap:2px;
  max-height:190px;overflow-y:auto}
.fab-outil-res:empty{margin-top:0}
.fab-outil-item{display:flex;align-items:center;gap:8px;width:100%;
  background:var(--bg);border:1px solid var(--border);border-radius:7px;
  padding:8px 10px;font-family:inherit;font-size:13px;color:var(--text);
  text-align:left;cursor:pointer;transition:border-color .12s,background .12s}
.fab-outil-item:hover{border-color:var(--accent);background:var(--accent-bg)}
.fab-outil-item--creer{border-style:dashed;color:var(--accent)}
.fab-outil-num{font-weight:700;white-space:nowrap}
.fab-outil-lbl{color:var(--muted);font-size:12px;overflow:hidden;
  text-overflow:ellipsis;white-space:nowrap}
.fab-outil-badge{margin-left:auto;font-size:10px;text-transform:uppercase;
  letter-spacing:.4px;color:var(--muted);border:1px solid var(--border);
  border-radius:20px;padding:2px 7px;white-space:nowrap}
.fab-outil-vide{font-size:12px;color:var(--muted);padding:6px 2px}
.fab-outil-meme{margin-bottom:8px}
.fab-outil-carte{display:flex;align-items:center;gap:10px;padding:10px 12px;
  border:1px solid var(--border);border-radius:10px;background:var(--bg)}
.fab-outil-carte .fab-outil-num{font-size:16px}
.fab-outil-changer{margin-left:auto;flex:none;background:var(--card)}
.fab-outil-verrou{margin-left:auto;flex:none;display:inline-flex;color:var(--muted)}
.fab-outil-meme,.fab-outil-garder{background:var(--bg)}
.fab-outil-recherche{display:flex;gap:8px;align-items:center}
.fab-outil-recherche input{flex:1;min-width:0}
.fab-outil-choisi{display:flex;align-items:center;gap:5px;margin-top:6px;
  font-size:12px;font-weight:700;color:var(--success)}
/* Plaque confirmée au démarrage : la proposition de la fiche en gros, deux
   boutons, la recherche seulement si on change. */
.fab-demarrage-outil{background:var(--bg);border:1px solid var(--border);border-radius:10px;
  padding:10px 12px;margin-top:6px;display:flex;flex-direction:column;gap:8px}
.fab-demarrage-tete{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.fab-demarrage-nature{font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--text2)}
.fab-demarrage-source{font-size:12px;color:var(--muted)}
.fab-demarrage-choisi{display:flex;align-items:center;gap:8px;color:var(--success);flex-wrap:wrap}
.fab-demarrage-choisi.is-ecart{color:var(--warn)}
.fab-demarrage-num{font-size:22px;font-weight:800;color:var(--text);letter-spacing:.3px}
.fab-demarrage-ecart{font-size:12px;font-weight:700}
.fab-demarrage-vide{font-size:13px;color:var(--muted)}
.fab-demarrage-choix{display:flex;gap:8px;flex-wrap:wrap}
.fab-demarrage-btn{display:inline-flex;align-items:center;gap:4px;background:var(--card);
  border:1px solid var(--border);border-radius:8px;padding:9px 14px;font-family:inherit;
  font-size:13px;font-weight:700;color:var(--text);cursor:pointer;transition:border-color .12s,background .12s}
.fab-demarrage-btn:hover:not(:disabled){border-color:var(--accent)}
.fab-demarrage-btn:disabled{opacity:.45;cursor:default}
.fab-demarrage-btn.is-actif{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
.fab-modal-btns{
  display:flex;gap:8px;justify-content:flex-end;align-items:center;
  flex-wrap:wrap;margin-top:18px;
}
.fab-modal-btns .fab-btn{
  box-sizing:border-box;min-height:34px;padding:7px 14px;font-size:12px;
  line-height:1.25;border-radius:8px;
}
.fab-modal-btns .fab-btn-fictif{width:auto;flex:0 1 auto;margin-top:0}

/* Fin de production en écrans : passage animé, barre de progression. */
.fin-etape-entre{animation:finEntre .32s cubic-bezier(.2,.8,.2,1)}
.fin-etape-entre.arriere{animation-name:finEntreArriere}
@keyframes finEntre{from{opacity:0;transform:translateX(28px)}to{opacity:1;transform:none}}
@keyframes finEntreArriere{from{opacity:0;transform:translateX(-28px)}to{opacity:1;transform:none}}
.fin-progres{height:4px;border-radius:2px;background:var(--border);margin:0 0 16px;overflow:hidden}
.fin-progres-barre{height:100%;background:var(--accent);border-radius:2px}
.fin-progres-barre.anime{animation:finProgres .5s ease-out}
@keyframes finProgres{from{width:var(--fin-de)}}
.fin-pill-allume{animation:finPill 1.2s ease-out}
@keyframes finPill{0%{box-shadow:0 0 0 0 rgba(34,211,238,.55)}100%{box-shadow:0 0 0 10px rgba(34,211,238,0)}}
.reduce-anim .fin-etape-entre,.reduce-anim .fin-progres-barre.anime,.reduce-anim .fin-pill-allume{animation:none}
@media (prefers-reduced-motion:reduce){
  .fin-etape-entre,.fin-progres-barre.anime,.fin-pill-allume{animation:none}
}
.fin-lien-signal{display:inline-flex;align-items:center;gap:6px;padding:8px 12px;border-radius:8px;
  border:1px dashed var(--warn);background:var(--bg);color:var(--warn);font-family:inherit;
  font-size:13px;font-weight:700;cursor:pointer}
.fin-lien-signal:hover,.fin-lien-signal.actif{background:rgba(251,191,36,.10)}

/* Modals #mroot (design system) */
#mroot{position:fixed;inset:0;z-index:1100;pointer-events:none}
#mroot:empty{display:none;position:static;inset:auto;width:0;height:0;overflow:hidden;z-index:auto}
#mroot>*{pointer-events:auto}
#mroot .fab-modal{border-radius:12px}
.btn{
  border-radius:10px;padding:10px 18px;font-size:13px;font-weight:700;
  cursor:pointer;font-family:inherit;border:none;transition:opacity .15s,filter .15s;
}
.btn-accent{background:var(--accent);color:var(--bg)}
.btn-accent:hover:not(:disabled){filter:brightness(1.06)}
.btn-accent:disabled{opacity:.45;cursor:not-allowed}
.btn-ghost{
  background:transparent;color:var(--text2);
  border:1px solid var(--border);
}
.btn-ghost:hover{border-color:var(--accent);color:var(--accent)}

/* Dossier picker */
.fab-picker-list{
  max-height:300px;overflow-y:auto;margin:10px 0;
  display:flex;flex-direction:column;gap:4px;
}
.fab-picker-item{
  padding:10px 12px;border-radius:8px;border:1px solid var(--border);
  cursor:pointer;transition:all .12s;background:var(--bg);
  display:flex;flex-direction:column;gap:3px;
}
.fab-picker-item:hover{border-color:var(--accent);background:var(--accent-bg)}
.fab-picker-item--hi{border-color:var(--accent);background:var(--accent-bg);outline:2px solid color-mix(in srgb,var(--accent,#22d3ee) 35%,transparent);outline-offset:1px}
/* Dossier certifié dans le sélecteur : liseré vert à gauche. Discret sur
   une liste longue, mais suffisant pour repérer les dossiers FSC d'un coup
   d'œil sans les lire un par un. */
.fab-picker-item--fsc{border-left:3px solid var(--success,#34d399)}
.fab-picker-line1{font-size:13px;font-weight:800;color:var(--accent);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:flex;align-items:center;gap:4px;flex-wrap:wrap}
.fab-picker-line1 .fab-picker-ref{color:var(--accent)}
.fab-picker-line1 .fab-picker-sep{color:var(--muted);font-weight:400;margin:0 4px}
.fab-picker-line1 .fab-picker-client{color:var(--text);font-weight:600}
.fab-picker-line2{font-size:12px;color:var(--text2);margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fab-picker-meta{font-size:10px;color:var(--muted);display:flex;gap:10px;margin-top:2px;flex-wrap:wrap}
.fab-picker-empty{font-size:12px;color:var(--muted);padding:20px;text-align:center}
.fab-picker-search{
  width:100%;background:var(--bg);border:1.5px solid var(--border);
  border-radius:8px;padding:9px 12px;font-size:13px;color:var(--text);
  outline:none;font-family:inherit;margin-bottom:8px;
  transition:border-color .15s;
}
.fab-picker-search:focus{border-color:var(--accent)}
.fab-picker-hint{font-size:11px;color:var(--muted);margin:-4px 0 6px;line-height:1.45;padding:0 2px}
.fab-picker-hint-link{color:var(--accent);cursor:pointer;text-decoration:underline;text-underline-offset:2px;background:none;border:none;font:inherit;font-size:inherit;padding:0}
.fab-picker-hint-link:hover{opacity:.8}
.fab-btn-fictif{
  background:rgba(167,139,250,.18);color:#a78bfa;border:1px solid rgba(167,139,250,.45);
  font-weight:700;
}
.fab-btn-fictif:hover{background:rgba(167,139,250,.28);border-color:#a78bfa}
.fab-dossier-fictif,.fab-fictif-label{color:#a78bfa;font-weight:800}
.fab-dossier-ref.fab-dossier-fictif{font-size:15px}
table.fab-table tr.fab-row-fictif td{color:#a78bfa !important;font-weight:800 !important}
table.fab-table tr.fab-row-fictif .fab-time,
table.fab-table tr.fab-row-fictif .fab-metrage,
table.fab-table tr.fab-row-fictif .fab-comment-cell,
table.fab-table tr.fab-row-fictif td > span:not(.fab-op-chip-code){color:#a78bfa !important;font-weight:800 !important}
table.fab-table tr.fab-row-fictif .fab-op-chip{opacity:.95}
table.fab-table tr.fab-autres-toggle td{padding:0;border-bottom:1px solid var(--border)}
.fab-autres-btn{display:flex;align-items:center;gap:8px;width:100%;padding:9px 12px;border:none;background:var(--bg);
  color:var(--text2);font-family:inherit;font-size:12px;font-weight:700;cursor:pointer;text-align:left}
.fab-autres-btn:hover{color:var(--text)}
.fab-autres-chev{width:12px;color:var(--muted)}
.fab-autres-hint{margin-left:auto;color:var(--accent);font-weight:700}
table.fab-table tr.fab-row-autre td{opacity:.62;background:var(--bg)}
.fab-autre-tag{margin-left:8px;padding:1px 7px;border-radius:8px;border:1px solid var(--border);
  color:var(--text2);font-size:11px;font-weight:700;white-space:nowrap}
table.fab-table tr.fab-row-fictif.fab-row-last td{background:rgba(167,139,250,.1)}
body.light .fab-btn-fictif{background:rgba(124,58,237,.12);color:#7c3aed;border-color:rgba(124,58,237,.35)}
body.light table.fab-table tr.fab-row-fictif td,
body.light table.fab-table tr.fab-row-fictif .fab-time,
body.light table.fab-table tr.fab-row-fictif .fab-metrage,
body.light table.fab-table tr.fab-row-fictif .fab-comment-cell,
body.light table.fab-table tr.fab-row-fictif td > span:not(.fab-op-chip-code){color:#7c3aed !important}
body.light table.fab-table tr.fab-row-fictif.fab-row-last td{background:rgba(124,58,237,.08)}
body.light .fab-dossier-fictif,body.light .fab-fictif-label{color:#7c3aed}

/* Toast */
.fab-toast{
  position:fixed;bottom:210px;left:50%;
  transform:translateX(-50%);
  background:var(--card);border:1px solid var(--border);border-radius:10px;
  padding:10px 20px;font-size:13px;font-weight:600;
  box-shadow:0 8px 32px rgba(0,0,0,.4);z-index:2000;white-space:nowrap;
  animation:fadeUp .2s ease-out;
}

/* Loading overlay */
.fab-loading{
  position:fixed;inset:0;background:rgba(10,14,23,.8);z-index:3000;
  display:flex;align-items:center;justify-content:center;
  font-size:14px;font-weight:700;color:var(--accent);gap:12px;
}
.fab-spinner{
  width:20px;height:20px;border:2px solid var(--border);
  border-top-color:var(--accent);border-radius:50%;
  animation:spin .7s linear infinite;
}
@keyframes spin{to{transform:rotate(360deg)}}

/* Etat badges */
.eb-production{background:rgba(52,211,153,.15);color:#34d399}
.eb-arret{background:rgba(251,191,36,.15);color:#fbbf24}
.eb-arrive{background:rgba(56,189,248,.15);color:#38bdf8}
.eb-calage{background:var(--accent-bg);color:var(--accent)}
.eb-fin{background:rgba(167,139,250,.15);color:#a78bfa}
.eb-sans{background:rgba(148,163,184,.15);color:#94a3b8}

/* Category colors for ops */
.cat-production{color:#34d399}
.cat-personnel{color:#38bdf8}
.cat-calage{color:#a78bfa}
/* Saisie neutralisee par une annulation de dossier : lisible mais clairement inactive */
.fab-row-annule td{opacity:.5}
.fab-row-annule .fab-op-chip-code,.fab-row-annule .fab-time{text-decoration:line-through}
.fab-annule-tag{display:inline-block;margin-left:6px;padding:1px 6px;border-radius:4px;
  background:rgba(248,113,113,.14);color:#f87171;font-size:9px;font-weight:800;
  letter-spacing:.5px;text-transform:uppercase;vertical-align:middle}
.cat-arret{color:#fbbf24}
.cat-appro{color:#22d3ee}
.cat-nettoyage{color:#2dd4bf}
.cat-technique{color:#f87171}
.cat-pause{color:#94a3b8}
.cat-annulation{color:#e879f9}

/* ── Footer tab nav ─────────────────────────────────────────── */
.fab-tab-nav{
  display:inline-flex;border:1px solid var(--border);border-radius:10px;
  overflow:hidden;background:var(--bg);
}
.fab-tab-btn{
  width:72px;padding:7px 4px 5px;display:flex;flex-direction:column;
  align-items:center;gap:2px;background:none;border:none;cursor:pointer;
  font-family:inherit;font-size:9px;font-weight:800;
  text-transform:uppercase;letter-spacing:.5px;color:var(--muted);
  transition:color .15s,background .15s;
}
.fab-tab-btn+.fab-tab-btn{border-left:1px solid var(--border)}
.fab-tab-btn.active{color:var(--accent);background:var(--accent-bg)}
.fab-tab-btn:hover:not(.active){color:var(--text2);background:rgba(255,255,255,.04)}
.fab-tab-btn svg{opacity:.65}
.fab-tab-btn.active svg{opacity:1}

/* ── Tabs plus visibles pour opérateurs ─────────────────────── */
.fab-footer-tabs-row{
  display:flex;align-items:center;justify-content:center;width:100%;
  margin-bottom:2px;
}
.fab-tab-nav--prominent{
  border-width:1.5px;border-radius:12px;
  box-shadow:0 2px 6px rgba(0,0,0,.10);
}
.fab-tab-nav--prominent .fab-tab-btn{
  width:auto;min-width:82px;padding:9px 14px 7px;
  font-size:11px;letter-spacing:.6px;
  color:var(--text2);
}
.fab-tab-nav--prominent .fab-tab-btn svg{
  width:18px;height:18px;opacity:.85;margin-bottom:2px;
}
.fab-tab-nav--prominent .fab-tab-btn.active{
  color:var(--accent);background:var(--accent-bg);
  box-shadow:inset 0 -2px 0 var(--accent);
}
.fab-tab-nav--prominent .fab-tab-btn.active svg{opacity:1}

/* ── Panneau Stock natif (miroir de MyStock Production) ────── */
.fab-stock-native{
  display:flex;flex-direction:column;flex:1;min-height:0;overflow:auto;
  padding:20px 24px;gap:18px;
}
.fab-prod-head{margin-bottom:2px}
/* Onglet Qualité : deux sous-onglets, pesées (static/mysifa_pesees.css) et
   opérations de maintenance (static/mysifa_maint_saisie.css) ; tout
   l'onglet défile. */
/* Marge basse : le dock (outils en bas à droite) ne recouvre pas le bouton
   d'enregistrement en fin de défilement. */
.fab-qualite{display:flex;flex-direction:column;flex:1;min-height:0;overflow:auto;padding:20px 24px 96px;gap:14px}
/* Les blocs gardent leur hauteur : la vue des pesées est réglée pour
   remplir une fenêtre (flex:1, min-height:0), ici elle rétrécissait et
   débordait sous la section maintenance. */
.fab-qualite>*{flex-shrink:0}
.fab-qualite .pf-vue{flex:none;min-height:auto}
.fab-qualite .pf-corps{padding-bottom:4px}
/* Sous-onglets de Qualité : les cartes de l'onglet Stock, la carte ouverte
   marquée. Elles disent d'emblée que l'onglet a deux parties. */
.fab-qualite-nav{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}
.fab-qualite-nav .fab-prod-card[aria-pressed="true"]{border:2px solid var(--accent);background:var(--accent-bg);padding:15px 17px}
.fab-qualite-nav .fab-prod-card[aria-pressed="true"] .fab-prod-card-title{color:var(--accent)}
/* Test qualité à la demande : bandeau sous les deux cartes. */
.fab-tests-qualite{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;padding:14px 18px;border-radius:12px;border:1px solid var(--border);background:var(--card)}
.fab-tests-qualite-titre{font-size:15px;font-weight:700;color:var(--text)}
.fab-tests-qualite-sub{font-size:12px;color:var(--muted);margin-top:2px}
.fab-tests-qualite-btns{display:flex;gap:8px;flex-wrap:wrap}
.fab-tests-qualite .fab-btn-primary{color:white}
.fab-prod-card-pesees .fab-prod-card-ico{background:var(--accent)}
.fab-prod-card-maintenance .fab-prod-card-ico{background:var(--c4)}
.fab-prod-head-title{
  font-size:22px;font-weight:800;color:var(--text);margin:0 0 4px;letter-spacing:.3px;
}
.fab-prod-head-sub{font-size:13px;color:var(--muted);line-height:1.4}
.fab-prod-grid{
  display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;
}
.fab-prod-card{
  display:flex;align-items:center;gap:14px;padding:16px 18px;
  border-radius:14px;border:1px solid var(--border);
  background:var(--card);cursor:pointer;font-family:inherit;text-align:left;
  transition:all .15s;color:var(--text);
}
.fab-prod-card:hover{transform:translateY(-2px);box-shadow:0 8px 20px rgba(0,0,0,.10);border-color:var(--accent)}
.fab-prod-card:active{transform:translateY(0);filter:brightness(.97)}
.fab-prod-card-ico{
  width:44px;height:44px;border-radius:10px;flex-shrink:0;
  display:flex;align-items:center;justify-content:center;
  color:#fff;
}
.fab-prod-card-mp-in  .fab-prod-card-ico{background:#38bdf8}
.fab-prod-card-mp-out .fab-prod-card-ico{background:#fbbf24;color:#7c2d12}
.fab-prod-card-z1-in  .fab-prod-card-ico{background:#34d399}
.fab-prod-card-z1-out .fab-prod-card-ico{background:#f87171}
.fab-prod-card-title{font-size:14px;font-weight:800;color:var(--text);margin-bottom:2px;letter-spacing:.2px}
.fab-prod-card-sub{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;font-weight:700}

.fab-prod-z1-card{
  background:var(--card);border:1px solid var(--border);border-radius:14px;
  padding:14px 16px;
}
.fab-prod-z1-head{
  display:flex;align-items:center;justify-content:space-between;gap:12px;
  margin-bottom:10px;flex-wrap:wrap;
}
.fab-prod-z1-title{
  font-size:14px;font-weight:800;color:var(--text);
  display:flex;align-items:center;gap:8px;
}
.fab-prod-z1-sub{font-size:12px;color:var(--muted);margin-top:2px}
.fab-prod-z1-refresh{
  display:inline-flex;align-items:center;gap:6px;padding:7px 12px;border-radius:8px;
  border:1px solid var(--border);background:var(--bg);color:var(--text2);cursor:pointer;
  font-family:inherit;font-size:12px;font-weight:700;transition:all .15s;
}
.fab-prod-z1-refresh:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}
.fab-prod-empty{padding:32px 20px;text-align:center;color:var(--muted);font-size:13px}
.fab-prod-empty-hint{font-size:11px;color:var(--muted);opacity:.7;margin-top:6px}
.fab-prod-err{padding:20px;color:var(--danger);font-size:13px;text-align:center}
.fab-prod-z1-list{display:flex;flex-direction:column;gap:6px;margin-top:6px}
.fab-prod-z1-row{
  display:flex;align-items:center;gap:12px;padding:12px 14px;
  background:var(--bg);border:1px solid var(--border);border-radius:10px;
  transition:border-color .1s;
}
.fab-prod-z1-row:hover{border-color:var(--accent)}
.fab-prod-z1-left{flex:1;min-width:0}
.fab-prod-z1-ref{font-size:13px;font-weight:800;color:var(--accent);letter-spacing:.3px;
  display:flex;align-items:center;flex-wrap:wrap}
/* Liseré vert : sur une liste Z1 longue, il permet de compter les lignes
   certifiées sans lire chaque badge. */
.fab-prod-z1-row.is-fsc{border-left:3px solid var(--success,#34d399)}
.fab-prod-z1-des{font-size:12px;color:var(--text2);margin-top:1px;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fab-prod-z1-meta{display:flex;gap:12px;margin-top:4px;font-size:11px;color:var(--muted);flex-wrap:wrap}
.fab-prod-z1-meta span{display:inline-flex;align-items:center;gap:4px}
.fab-prod-z1-right{display:flex;flex-direction:column;align-items:flex-end;gap:6px;flex-shrink:0}
.fab-prod-z1-qty{font-size:16px;font-weight:800;color:var(--text);font-variant-numeric:tabular-nums}
.fab-prod-z1-actions{display:flex;gap:5px}
.fab-prod-z1-btn{
  display:inline-flex;align-items:center;gap:4px;padding:5px 10px;border-radius:6px;
  border:1px solid var(--border);background:var(--card);cursor:pointer;
  font-family:inherit;font-size:11px;font-weight:700;color:var(--text2);transition:all .12s;
}
.fab-prod-z1-btn-add:hover{border-color:var(--success);color:var(--success);background:rgba(52,211,153,.10)}
.fab-prod-z1-btn-edit:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}


/* ── Centrage sections footer ──────────────────────────────── */
.fab-footer{align-items:center}
.fab-footer-info{justify-content:flex-start;align-self:stretch}
.fab-footer-actions{align-items:center;justify-content:center;gap:6px}
/* Colonne de droite ancree en haut de la bande, comme la colonne de gauche :
   centree, elle flottait plus bas que le selecteur de machine et que les
   boutons du centre, et l'oeil ne trouvait plus de ligne d'horizon. */
.fab-footer-tools{align-items:stretch;justify-content:flex-start;align-self:stretch}

/* ── Pied de page en quatre zones (16/10/2026) ─────────────────
   Dossier · objectifs devis · actions · saisie. L'identite du dossier passe
   sur deux lignes au lieu d'une bande qui defile : on lit la reference et le
   client, puis les caracteristiques, sans chercher ce qui est hors champ. */
.fab-footer.fab-footer--devis{grid-template-columns:minmax(0,1.25fr) auto auto minmax(0,1fr)}
.fab-dossier-head{flex-wrap:wrap;row-gap:3px;white-space:normal;overflow:visible;padding-bottom:0}
.fab-dossier-ref{font-size:17px}
.fab-dossier-meta{flex-basis:100%;flex-wrap:wrap;gap:3px 14px}
.fab-dossier-consigne{-webkit-line-clamp:2}
/* Objectifs du devis : la cible du conducteur au lancement, en gros chiffres,
   separee du reste par deux filets. */
.fab-objectifs{
  display:flex;flex-direction:column;gap:6px;align-self:stretch;
  padding:0 16px;border-left:1px solid var(--border);border-right:1px solid var(--border);
}
.fab-objectifs-titre{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.4px;color:var(--muted)}
.fab-objectifs-tuiles{display:flex;gap:8px}
.fab-objectif{background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:8px 12px;min-width:112px}
.fab-objectif-lbl{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.4px;color:var(--text2)}
.fab-objectif-val{font-size:22px;font-weight:800;color:var(--text);line-height:1.2;white-space:nowrap}
.fab-objectif-val small{font-size:12px;font-weight:600;color:var(--muted);margin-left:3px}
/* Onglets et theme sur la meme ligne : le bouton de theme, seul sur sa
   ligne, etait coupe par le bas de la bande. */
.fab-footer-tabs-row{gap:8px}
.fab-footer-tools{justify-content:center}
.fab-search-wrap{max-width:none}
@media (max-width:900px){
  .fab-objectifs{display:none}
  .fab-footer.fab-footer--devis{grid-template-columns:1fr}
}
/* ── Onglet OF (import PDF) ─────────────────────────────────── */
.fab-of-panel{flex:1;display:flex;flex-direction:column;min-height:0;overflow:hidden}
.fab-of-toolbar{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 14px;border-bottom:1px solid var(--border);flex-wrap:wrap}
.fab-of-toolbar-title{font-size:15px;font-weight:700;color:var(--text)}
.fab-of-table-wrap{flex:1;overflow-y:auto;padding:0}
table.fab-of-table{width:100%;border-collapse:collapse;font-size:12px}
table.fab-of-table th{font-size:10px;color:var(--muted);font-weight:700;text-transform:uppercase;letter-spacing:.4px;
  padding:8px 10px;text-align:left;border-bottom:1px solid var(--border);background:var(--bg);position:sticky;top:0;z-index:1}
table.fab-of-table td{padding:8px 10px;border-bottom:1px solid var(--border);color:var(--text2);vertical-align:middle}
table.fab-of-table tr:last-child td{border-bottom:none}
.fab-of-statut{font-size:11px;font-weight:700;padding:2px 8px;border-radius:8px;display:inline-block}
.fab-of-statut--lie{color:var(--accent);background:var(--accent-bg)}
.fab-of-statut--nonlie{color:var(--muted);background:rgba(148,163,184,.10)}
.fab-of-actions{display:flex;gap:6px;align-items:center}
.fab-of-row-sub{font-size:11px;color:var(--muted);margin-top:3px;line-height:1.35}
.fab-of-dropzone{border:2px dashed var(--border);border-radius:12px;padding:32px 20px;text-align:center;
  background:var(--bg);cursor:pointer;transition:border-color .15s,background .15s}
.fab-of-dropzone:hover,.fab-of-dropzone.fab-of-dropzone--active{border-color:var(--accent);background:var(--accent-bg)}
.fab-of-dropzone-title{font-size:14px;font-weight:700;color:var(--text);margin-bottom:6px}
.fab-of-dropzone-sub{font-size:12px;color:var(--muted)}
.fab-of-preview-table{width:100%;border-collapse:collapse;font-size:12px;margin:12px 0}
.fab-of-preview-table th,.fab-of-preview-table td{padding:8px 10px;border-bottom:1px solid var(--border);text-align:left;vertical-align:middle}
.fab-of-preview-table th{width:38%;font-size:11px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.4px}
.fab-of-preview-table tr.fab-of-missing td{background:rgba(251,191,36,.08)}
.fab-of-preview-table input{width:100%;padding:8px 10px;border:1px solid var(--border);border-radius:8px;
  background:var(--bg);color:var(--text);font-size:13px;font-family:inherit}
.fab-of-preview-table input:focus{border-color:var(--accent);outline:none;box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)}
.fab-of-modal-wide{max-width:720px;width:100%;max-height:88vh;overflow-y:auto}
.fab-of-spinner{display:flex;align-items:center;justify-content:center;gap:10px;padding:40px;color:var(--muted);font-size:13px}

/* ── Print panel ─────────────────────────────────────────────── */
.fab-panel{
  flex:1;overflow-y:auto;padding:16px 20px;
  display:flex;flex-direction:column;gap:14px;
}
.fab-panel-title{font-size:14px;font-weight:800;color:var(--text);
  display:flex;align-items:center;gap:8px}
.fab-print-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.fab-print-card{
  border:1.5px solid var(--border);border-radius:12px;padding:14px 12px;
  background:var(--bg);cursor:pointer;text-align:center;transition:all .15s;
  display:flex;flex-direction:column;align-items:center;gap:6px;
}
.fab-print-card:hover{border-color:var(--accent);background:var(--accent-bg);transform:translateY(-1px)}
.fab-print-card-icon{font-size:24px;line-height:1;display:flex;justify-content:center;color:var(--accent)}
.fab-print-card-icon svg{width:26px;height:26px}
.fab-print-card-name{font-size:12px;font-weight:800;color:var(--text)}
.fab-print-card-format{font-size:10px;color:var(--muted)}

/* ── Traça panel ──────────────────────────────────────────────── */
.fab-traca-layout{display:flex;flex-direction:column;gap:12px;padding:12px 16px;flex:1;overflow:hidden}
.fab-traca-scan-row{display:flex;gap:8px;align-items:center;flex-shrink:0}
.fab-traca-manual{
  flex:1;background:var(--bg);border:1.5px solid var(--border);
  border-radius:8px;padding:9px 12px;font-size:13px;color:var(--text);
  outline:none;font-family:inherit;transition:border-color .15s;
}
.fab-traca-manual:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)}
.fab-traca-video-wrap{position:relative;border-radius:10px;overflow:hidden;background:#000;height:140px;flex-shrink:0}
.fab-traca-video-wrap video{width:100%;height:100%;object-fit:cover;display:block}
.fab-traca-scan-line{
  position:absolute;left:0;right:0;height:2px;background:color-mix(in srgb,var(--accent,#22d3ee) 80%,transparent);
  animation:scanLine 1.8s ease-in-out infinite;
}
@keyframes scanLine{0%{top:10%}50%{top:85%}100%{top:10%}}
.fab-traca-table-wrap{flex:1;overflow-y:auto;min-height:0}
table.fab-traca-table{width:100%;border-collapse:collapse;font-size:12px}
table.fab-traca-table th{font-size:10px;color:var(--muted);font-weight:700;
  text-transform:uppercase;letter-spacing:.4px;padding:6px 10px;
  border-bottom:1px solid var(--border);text-align:left;position:sticky;top:0;background:var(--card)}
table.fab-traca-table td{padding:7px 10px;border-bottom:1px solid var(--border)}
table.fab-traca-table tr:last-child td{border-bottom:none}
.fab-traca-code{font-family:monospace;font-weight:700;color:var(--accent)}
.fab-traca-supplier{font-weight:700;color:var(--text)}
.fab-traca-cert{font-family:monospace;font-weight:700;color:var(--text2);font-size:11px}
.fab-traca-link{font-size:11px;font-weight:800;letter-spacing:.3px;text-transform:uppercase}
.fab-traca-link.ok{color:var(--success)}
.fab-traca-link.bad{color:var(--danger)}
.fab-traca-actions{
  display:inline-flex;gap:6px;align-items:center;justify-content:flex-end;
}
.fab-traca-print,.fab-traca-del,.fab-traca-comment,.fab-traca-edit{
  display:inline-flex;align-items:center;justify-content:center;
  width:30px;height:30px;padding:0;border-radius:8px;
  background:rgba(148,163,184,.14);border:1px solid transparent;
  color:var(--text2);cursor:pointer;transition:all .12s;
}
.fab-traca-print{
  background:rgba(20,184,166,.14);color:var(--accent,#14b8a6);
}
.fab-traca-print:hover{
  background:var(--accent,#14b8a6);border-color:var(--accent,#14b8a6);color:#fff;
}
/* Ambre : le crayon corrige, il ne cree ni ne detruit. Ni le bleu du
   commentaire (qui ajoute), ni le rouge de la corbeille (qui retire). */
.fab-traca-edit{
  background:rgba(217,119,6,.14);color:var(--warn,#d97706);
}
.fab-traca-edit:hover{
  background:var(--warn,#d97706);border-color:var(--warn,#d97706);color:#fff;
}
.fab-traca-comment{
  background:rgba(59,130,246,.14);color:#3b82f6;
}
.fab-traca-comment:hover{
  background:#3b82f6;border-color:#3b82f6;color:#fff;
}
.fab-traca-comment.has-comment{
  background:rgba(59,130,246,.22);border-color:rgba(59,130,246,.35);color:#3b82f6;
}
.fab-traca-del{
  background:rgba(239,68,68,.12);color:#ef4444;
}
.fab-traca-del:hover{
  background:var(--danger,#ef4444);border-color:var(--danger,#ef4444);color:#fff;
}
.fab-traca-print:disabled{opacity:.5;cursor:not-allowed}
.fab-traca-fsc-warn{
  display:inline-flex;align-items:center;justify-content:center;
  margin-left:6px;color:var(--warn);font-weight:800;font-size:13px;
  cursor:help;vertical-align:middle;
}
.fab-traca-empty{text-align:center;padding:24px;color:var(--muted);font-size:12px}
.fab-traca-status{font-size:11px;color:var(--muted);display:flex;align-items:center;gap:6px;flex-shrink:0}
.fab-traca-saving{color:var(--accent)}

/* Alert banner */
.fab-alert{
  margin:10px 16px 0;padding:10px 14px;border-radius:8px;
  font-size:12px;font-weight:600;display:flex;align-items:center;gap:8px;
}
.fab-alert-warn{background:rgba(251,191,36,.15);border:1px solid rgba(251,191,36,.3);color:#fbbf24}
.fab-alert-danger{background:rgba(248,113,113,.15);border:1px solid rgba(248,113,113,.3);color:#f87171}

/* Mobile topbar (boutons : mysifa_mobile_topbar.css via mysifa_theme.css) */
.fab-topbar.mobile-topbar{z-index:200}
body.has-topbar .fab-main{padding-top:74px}
.fab-sidebar-overlay{
  display:none;position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:190;
}

/* ── Responsive vue Repiquage (mobile : layout compact + header/footer) ── */
@media(max-width:700px){
  /* HEADER MAIN : masquer le titre redondant (info déjà dans bandeau dossier) */
  .fab-main--repiquage-dossier .fab-main-head{display:none!important}
  /* Bandeau dossier : compact */
  .fab-main--repiquage-dossier > div[style*="background:var(--card)"]:nth-of-type(1){
    flex-direction:column;align-items:stretch;padding:6px 10px;gap:5px
  }
  /* Bouton +1 carton : compact, cible tactile 62px+ */
  .rep-btn-plus-un{
    min-height:62px!important;padding:8px 16px!important;
    font-size:13px!important;border-radius:10px!important;gap:2px!important
  }
  .rep-btn-plus-un span:first-child{font-size:22px!important;line-height:1!important}
  /* -1 carton : très compact */
  .rep-btn-moins-un{padding:5px 14px!important;font-size:11px!important;gap:4px!important}
  .rep-btn-moins-un span:first-child{font-size:12px!important}
  /* Carton courant : barre fine */
  .rep-carton-courant{max-width:none!important;padding:0 4px;gap:3px!important}
  .rep-carton-courant > div:first-child span:first-child{font-size:9px!important}
  .rep-carton-courant > div:first-child span:last-child{font-size:11px!important}
  .rep-carton-courant > div:last-child{height:6px!important;border-radius:3px!important}
  /* Quick-add : input + bouton inline */
  .rep-quick-add{max-width:none!important;padding:0 4px;gap:5px!important}
  .rep-quick-add > div{flex-direction:row!important;gap:5px!important}
  .rep-quick-add > div input{flex:1!important;min-width:0!important;padding:7px 9px!important;font-size:16px!important}
  .rep-quick-add > div button{padding:7px 10px!important;font-size:11px!important;min-width:80px!important;white-space:nowrap}
  /* Compteurs : horizontal partagé, gros et lisibles */
  .rep-compteurs{max-width:none!important;flex-direction:row!important;gap:6px!important;padding:0 4px;margin-top:0!important}
  .rep-compteurs > div{flex:1!important;min-width:0!important;padding:7px 9px!important}
  .rep-compteurs > div > div:first-child{font-size:9px!important;margin-bottom:1px!important}
  .rep-compteurs > div > div:last-child{font-size:12px!important;line-height:1.2!important}
  /* RÉORGANISATION verticale via flex order */
  .fab-main--repiquage-dossier > div[style*="overflowY:auto"]{
    padding:6px 6px 8px!important;gap:6px!important;
    display:flex!important;flex-direction:column!important;
  }
  .rep-btn-plus-un{order:1}
  .rep-btn-moins-un{order:2}
  .rep-compteurs{order:3}
  .rep-carton-courant{order:4}
  .rep-quick-add{order:5}
  /* Tabs : padding réduit */
  .fab-main--repiquage-dossier > div[style*="border-bottom:1px solid var(--border)"] button{
    padding:6px 10px!important;font-size:11px!important
  }
  /* ── FOOTER en mode Repiquage : masquer tout ce qui n'est pas pertinent ── */
  /* Masquer la searchbar et le bouton Commenter (réservés Cohésio) */
  body.fab-repiquage-mode .fab-footer-tools{display:none!important}
  /* Padding footer réduit */
  body.fab-repiquage-mode .fab-footer{
    padding:4px 8px max(4px, env(safe-area-inset-bottom, 0px))!important;
    gap:4px!important
  }
  /* Boutons footer plus compacts */
  body.fab-repiquage-mode .fab-footer-btns .fab-btn{
    padding:6px 12px!important;font-size:11px!important;border-radius:8px!important;gap:5px!important
  }
  body.fab-repiquage-mode .fab-footer-btns .fab-btn svg{width:13px!important;height:13px!important}
  /* Row2 (tabs print/traca/of + thème) : compactée */
  body.fab-repiquage-mode .fab-footer-row2{gap:4px!important;padding:0!important}
  body.fab-repiquage-mode .fab-footer-row2 .fab-tab-btn{padding:4px 8px!important;font-size:10px!important}
  body.fab-repiquage-mode .fab-theme-btn{padding:4px 8px!important;font-size:10px!important}
  body.fab-repiquage-mode .fab-footer-row2 svg{width:13px!important;height:13px!important}
  /* Sélecteur Machine admin : masqué (machine déjà fixée) */
  body.fab-repiquage-mode .fab-footer-actions > div:first-child > svg + span + select,
  body.fab-repiquage-mode .fab-footer-actions > div:first-child{display:none!important}
}

/* Responsive */
@media(max-width:900px){
  :root{--footer-h:auto}
  #root{
    grid-template-columns:1fr;
    grid-template-rows:1fr auto;
  }
  .fab-sidebar{
    grid-column:1;grid-row:1/-1;
    position:fixed;left:0;top:0;bottom:0;height:auto;
    width:260px;z-index:300;
    transform:translateX(-105%);
    transition:transform .18s ease;
    box-shadow:0 16px 48px rgba(0,0,0,.55);
  }
  body.sb-open .fab-sidebar{transform:translateX(0)}
  body.sb-open .fab-sidebar-overlay{display:block}
  .fab-main{
    grid-column:1;grid-row:1;
  }
  /* FAB / panneaux : décalage géré par mysifa_dock.js (minFabBaseBottom) */
  .fab-footer{
    grid-column:1;grid-row:2;
    grid-template-columns:1fr;
    min-height:unset;
    padding:8px 10px max(8px, env(safe-area-inset-bottom, 0px));
    gap:8px;
    border-top-width:1px;
  }
  .fab-footer-actions{min-width:0;width:100%}
  /* La colonne d'identite ne tient pas sur un telephone — mais le signalement
     « deja produit », si : c'est lui qui doit arreter le conducteur avant qu'il
     lance la machine. On masque donc le contenu de la colonne, pas la colonne.
     Sans signalement, `.fab-memoire-row:empty` s'efface et la colonne, sans
     gouttiere ni contenu, ne prend aucune place. */
  .fab-footer-info{display:flex;gap:0}
  .fab-footer-info > *:not(.fab-memoire-row){display:none}
  /* Le bandeau FSC, lui, NE disparaît PAS sur mobile — c'est tout l'intérêt
     de l'avoir sorti du footer info. On le densifie seulement. */
  .fab-fsc-bandeau{margin:6px 8px;padding:7px 11px;font-size:11px;gap:7px}
  .fab-fsc-bandeau-txt{min-width:140px}
  .fab-footer-tools{flex-direction:row;gap:6px;align-items:center;flex:1;min-width:0}
  .fab-comment-hint{display:none}
  /* Vue opérateur mobile : footer bas (2 lignes max) */
  body.fab-mode-operator .fab-footer-operator{
    padding:3px 8px max(3px, env(safe-area-inset-bottom, 0px));
    gap:3px;
    display:flex;
    flex-direction:row;
    flex-wrap:wrap;
    align-items:center;
    align-content:flex-end;
  }
  body.fab-mode-operator .fab-footer-operator .fab-footer-actions{
    display:contents;
  }
  body.fab-mode-operator .fab-footer-operator .fab-footer-btns{
    flex:0 0 100%;
    gap:4px;
    flex-wrap:nowrap;
    overflow-x:auto;
    -webkit-overflow-scrolling:touch;
    justify-content:flex-start;
    padding:0;
  }
  body.fab-mode-operator .fab-footer-operator .fab-btn{
    padding:5px 10px;
    font-size:10px;
    border-radius:7px;
    gap:4px;
    flex-shrink:0;
    line-height:1.2;
  }
  body.fab-mode-operator .fab-footer-operator .fab-btn svg{
    width:13px;height:13px;
  }
  body.fab-mode-operator .fab-footer-operator .fab-footer-tools{
    flex:1 1 0;
    min-width:0;
    gap:4px;
    flex-direction:row;
    align-items:center;
  }
  body.fab-mode-operator .fab-footer-operator .fab-comment-row{
    flex-shrink:0;
  }
  body.fab-mode-operator .fab-footer-operator .fab-comment-row .fab-btn{
    padding:5px 7px;
    min-width:32px;
    font-size:0;
    gap:0;
  }
  body.fab-mode-operator .fab-footer-operator .fab-comment-row .fab-btn svg{
    width:14px;height:14px;
  }
  body.fab-mode-operator .fab-footer-operator .fab-footer-row2{
    display:flex;
    align-items:center;
    gap:3px;
    flex-shrink:0;
    padding:0;
    width:auto;
  }
  body.fab-mode-operator .fab-footer-operator .fab-search-input{
    padding:5px 8px;
    font-size:11px;
    min-width:0;
    border-radius:7px;
  }
  body.fab-mode-operator .fab-footer-operator .fab-tab-nav{
    border-radius:7px;
    flex-shrink:0;
  }
  body.fab-mode-operator .fab-footer-operator .fab-tab-btn{
    width:auto;
    min-width:34px;
    padding:5px 6px;
    flex-direction:row;
    font-size:0;
    gap:0;
    letter-spacing:0;
  }
  body.fab-mode-operator .fab-footer-operator .fab-tab-btn svg{
    width:15px;height:15px;
    opacity:1;
  }
  body.fab-mode-operator .fab-footer-operator .fab-theme-btn{
    width:32px;height:32px;
    min-width:32px;
    padding:0;
    border-radius:7px;
    font-size:0;
    flex-shrink:0;
  }
  body.fab-mode-operator .fab-footer-operator .fab-theme-btn .fab-theme-label{
    display:none;
  }
  body.fab-mode-operator .fab-footer-operator .fab-theme-btn svg{
    width:14px;height:14px;
  }
  body.fab-mode-operator .fab-footer-operator.fab-footer--alt{
    padding:2px 8px max(2px, env(safe-area-inset-bottom, 0px));
    gap:2px;
    flex-wrap:nowrap;
    justify-content:center;
  }
  body.fab-mode-operator .fab-footer-operator.fab-footer--alt .fab-footer-row2{
    padding:0;
    flex:0 0 auto;
  }
  body.fab-mode-operator .fab-footer-operator.fab-footer--alt > div:first-child{
    flex:1 1 auto;
    min-width:0;
    padding:0;
  }
}
/* ── Popup Mise à jour ── */
.upd-overlay{position:fixed;inset:0;background:rgba(0,0,0,.65);z-index:9000;display:flex;align-items:center;justify-content:center;padding:16px}
.upd-card{background:var(--card);border:1px solid var(--border);border-radius:18px;padding:28px 28px 22px;width:min(540px,100%);max-height:88vh;overflow-y:auto;box-shadow:0 24px 64px rgba(0,0,0,.55)}
.upd-card h2{font-size:18px;margin:0 0 4px;color:var(--text)}
.upd-card .upd-sub{font-size:12px;color:var(--text2);margin:0 0 18px}
.upd-card .upd-body{font-size:13px;line-height:1.8;color:var(--text2)}
.upd-card .upd-body ul{padding-left:18px;margin:8px 0}
.upd-card .upd-body li{margin-bottom:6px}
.upd-card .upd-body strong{color:var(--text)}
.upd-card .upd-body kbd{background:rgba(255,255,255,.12);border-radius:4px;padding:1px 5px;font-family:monospace;font-size:11px}
.upd-ok-btn{display:block;width:100%;margin-top:20px;padding:13px;border-radius:12px;border:none;background:var(--accent);color:#0a0e17;font-size:14px;font-weight:800;cursor:pointer;font-family:inherit;transition:filter .15s}
.upd-ok-btn:hover{filter:brightness(1.08)}

/* Rapport FSC — export PDF */
.fab-fsc-traca-overlay{
  position:fixed;inset:0;background:rgba(0,0,0,.75);z-index:1200;
  display:flex;align-items:center;justify-content:center;padding:20px;
}
.fab-fsc-traca-box{
  background:var(--card);border:1px solid var(--border);border-radius:12px;
  padding:20px 22px;max-width:780px;width:100%;max-height:90vh;overflow-y:auto;
  box-shadow:0 24px 64px rgba(0,0,0,.5);
}
.fab-fsc-traca-table{width:100%;border-collapse:collapse;font-size:13px}
.fab-fsc-traca-table th{
  text-align:left;padding:8px;background:var(--bg);border-bottom:2px solid var(--border);
  font-size:11px;text-transform:uppercase;letter-spacing:.4px;color:var(--muted);
}
.fab-fsc-traca-table td{padding:8px;border-bottom:1px solid var(--border);vertical-align:top}
.fab-fsc-traca-statut{
  padding:10px 16px;border-radius:8px;margin-bottom:16px;font-weight:700;font-size:13px;
}
@media print{
  #root{display:none!important}
  .fab-sidebar,.fab-topbar,.fab-sidebar-overlay,.fab-footer{display:none!important}
  #mroot{position:static!important;inset:auto!important;pointer-events:auto!important;display:block!important}
  #mroot .fab-fsc-traca-overlay{position:static;background:none;padding:0}
  #mroot .fab-fsc-traca-box{box-shadow:none;max-height:none;border:none;max-width:none}
  #mroot .fab-fsc-traca-no-print{display:none!important}
}
</style>
<link rel="stylesheet" href="/static/mysifa_perf.css">
<script src="/static/mysifa_perf.js"></script>
</head>
<body>
<script src="/static/mysifa_theme.js"></script>
<script src="/static/mysifa_favicon_badge.js"></script>
<script src="/static/mysifa_user_chip.js"></script>
<script src="/static/mysifa_sidebar.js?v=__V_LABEL__"></script>
<script>window.__STOCK_UNITE_VENTE_DEFAUT__="__STOCK_UNITE_VENTE_DEFAUT__";</script>
<script src="/static/mysifa_stock_modals.js?v=unite3"></script>
<div id="root"></div>
<div id="mroot"></div>
<script src="/static/support_widget.js"></script>
<script>window.__MYSIFA_APP__='fabrication';</script>
<link rel="stylesheet" href="/static/mysifa_dock.css?v=3">
<link rel="stylesheet" href="/static/mysifa_pesees.css?v=6">
<link rel="stylesheet" href="/static/mysifa_aide_machine.css?v=1">
<link rel="stylesheet" href="/static/mysifa_machine_direct.css?v=16">
<link rel="stylesheet" href="/static/mysifa_maint_saisie.css?v=5">
<link rel="stylesheet" href="/static/mysifa_poids_colle.css?v=3">
<link rel="stylesheet" href="/static/mysifa_postit.css?v=12">
<link rel="stylesheet" href="/static/mysifa_cmdk.css">
<link rel="stylesheet" href="/static/mysifa_fournisseur_picker.css?v=1.0">
<script src="/static/mysifa_dock.js?v=5"></script>
<script src="/static/mysifa_postit.js?v=16"></script>
<script src="/static/mysifa_cmdk.js?v=3"></script>
<script src="/static/mysifa_fournisseur_picker.js?v=1.0"></script>
<script src="/static/mysifa_changement_laize.js?v=1"></script>
<script src="/static/mysifa_poste_bobine.js?v=1"></script>
<script src="/static/mysifa_bobine_edit.js?v=1.3"></script>
<script src="/static/mysifa_calc.js"></script>
<script src="/static/mysifa_ai_chat.js?v=5"></script>
<script src="/static/chat_mentions.js?v=2"></script>
<script src="/static/chat_widget.js?v=24"></script>
<script src="/static/chat_widget_v2.js?v=12"></script>
<script src="/static/mysifa_cal_rappel.js?v=9"></script>
<script src="/static/mysifa_alert_runtime.js?v=2.4.35"></script>
<!-- Contrôle produit : colonne fixe à droite de l'onglet Saisie (prochain contrôle, tests, historique). -->
<link rel="stylesheet" href="/static/mysifa_controle_panneau.css?v=8">
<script src="/static/mysifa_controle_panneau.js?v=8"></script>
<!-- Memoire produit : fiche par reference produit, partagee avec MyProd -->
<script src="/static/mysifa_produit_memoire.js?v=3.13"></script>
<!-- Au poste, la fiche s'ouvre sur le dernier OF scanne, les precedents a la demande. -->
<script>if(window.MySifaProduitMemoire)window.MySifaProduitMemoire.regler({ongletParDefaut:'documents',ofUnParUn:true});</script>
<!-- Adresse de la page : onglet, vue admin, repiquage, fenêtres de consultation (url-etat.md). -->
<script src="/static/mysifa_url.js?v=4"></script>
<script src="/static/fabrication_url.js?v=8"></script>
<!-- Plaque confirmée au démarrage du dossier. -->
<script src="/static/fabrication_outils_hs.js?v=2"></script>
<script src="/static/fabrication_outils_demarrage.js?v=5"></script>
<!-- Historique des pesées par front et widget Poids de colle (bouton du dock). -->
<script src="/static/mysifa_pesees.js?v=7"></script>
<!-- Onglet Aide machine : documentation, diagnostic IA, fiches atelier. -->
<script src="/static/mysifa_aide_machine.js?v=1"></script>
<script src="/static/mysifa_machine_suivi.js?v=3"></script>
<script src="/static/mysifa_machine_direct.js?v=15"></script>
<script src="/static/mysifa_maint_saisie.js?v=6"></script>
<script src="/static/mysifa_poids_colle.js?v=8"></script>
<script src="/static/mysifa_traceur_pdf.js?v=3"></script>
<script>
  // Dossier en cours pour le widget Poids de colle : lu à l'ouverture.
  window.mysifaPoidsColleContexte = function () {
    return { no_dossier: (S.dossier && (S.dossier.reference || S.dossier.no_dossier)) || '',
             machine: (S.machine && S.machine.nom) || '' };
  };
</script>
<script>
  // Démarre le polleur d'alertes maintenance dès que la page est prête.
  // Le runtime interroge /api/maintenance/alerts/active toutes les 15 s,
  // applique les réglages globaux (placement, taille, bloque-production),
  // et affiche les alertes dues sur l'écran de l'opérateur. À la validation,
  // POST sur /api/maintenance/alerts/{id}/ack — l'historique est tracé en DB.
  if (window.MysifaAlerts) {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', () => {
        MysifaAlerts.start();
        // v2.3.11 : listener global pour cacher le loading pendant qu'une
        // alerte bloquante est affichée. La fonction set(...) est globale
        // dans fabrication_page — si loading était true, on le passe à false.
        window.addEventListener('mysifa-saisie-awaiting-alert', () => {
          try {
            if(typeof set === 'function' && S && S.loading){
              set({loading: false});
            }
          } catch(_){}
        });
        window.addEventListener('mysifa-saisie-retrying', () => {
          try {
            if(typeof set === 'function' && S && !S.loading){
              set({loading: true});
            }
          } catch(_){}
        });
      });
    } else {
      MysifaAlerts.start();
    }
  }
</script>
<script>
'use strict';
/*__TRACA_GUIDE__*/
/*__FSC_LABEL__*/

/* ── Operations config (SQLite — Paramètres > Opérations) ───── */
let OPS = {};
const CAT_LABELS = {
  production:"Production",calage:"Calage",appro:"Approvisionnement",arret:"Arrêts machine",
  nettoyage:"Nettoyage",technique:"Interventions technique",pause:"Pauses",
  personnel:"Personnel",annulation:"Annulation",autre:"Autre"
};
const DEFAULT_CAT_ORDER = ["production","calage","appro","arret","nettoyage","technique","pause","personnel","annulation","autre"];
let CAT_ORDER = [...DEFAULT_CAT_ORDER];

function rebuildCatOrder(ops, serverCategories){
  const seen = new Set();
  const order = [];
  const add = (c)=>{
    if(!c || seen.has(c)) return;
    if(!Object.values(ops).some(o=>(o.category||'autre')===c)) return;
    order.push(c);
    seen.add(c);
  };
  (serverCategories && serverCategories.length ? serverCategories : DEFAULT_CAT_ORDER).forEach(add);
  Object.values(ops).forEach(o=>add(o.category||'autre'));
  CAT_ORDER = order.length ? order : [...DEFAULT_CAT_ORDER];
}

async function loadOperationsConfig(){
  try{
    const d = await apiFetch('/api/fabrication/operations');
    if(d && d.operations){
      OPS = d.operations;
      rebuildCatOrder(OPS, d.categories);
    }
  }catch(e){
    console.error('loadOperationsConfig', e);
    showToast('Référentiel opérations indisponible','danger');
  }
}

/* ── State ───────────────────────────────────────────────────── */
let S = {
  user: null,
  saisies: [],
  saisiesAdmin: [],
  adminAffichage: null,  // vue admin : colonnes et types de lignes affichés (fabAdminAffichage)
  saisieViewMode: (localStorage.getItem('mysifa.fab.viewmode')||'operator'), // operator | admin
  etat: 'loading',   // loading | sans_session | arrive | en_calage | en_cours_production | en_arret | fin_dossier
  dossier: null,     // planning_entry actif
  historiqueProduit: null,  // apercu memoire produit (null = pas de bouton)
  dossiers: [],      // liste pour picker
  machine: null,     // machine liée
  machines: [],      // liste machines (pour sélecteur admin)
  adminMachineId: null,  // machine sélectionnée par l'admin (override)
  // Machine du jour via Planning RH (v1.11.0)
  machinesDuJour: [],       // [{machine_id, machine_nom, machine_code, creneau}]
  machineIdCourant: null,   // machine suggérée par le serveur pour le créneau courant
  creneauCourant: '',       // 'matin' | 'apres_midi' | 'nuit'
  fallbackActif: true,      // true = utilisateur non planifié RH, fallback users.machine_id
  wantedMachineId: null,    // machine choisie manuellement via le switcher (persistée localStorage/jour)
  operateur: '',
  lastSaisie: null,

  // Modals
  showDossierPicker: false,
  pickerQuery: '',
  showFictifModal: false,
  fictifOf: '',
  showDebutModal: false,
  showFinModal: false,
  finEtape: 'choix',
  finCalage: null,
  finCalageVals: null,
  finCalageConfirme: false,
  vitesseMax: 0,                // plafond machine (m/min), fourni par le serveur
  debutCompteurConfirme: null,  // compteur deja signale improbable, confirme au 2e clic
  finCompteurConfirme: null,
  confirmCompteur: null,
  showCompteurCalage: false,
  compteurCalageCtx: null,
  compteurCalageVal: '',
  compteurCalageBusy: false,
  showCommentModal: false,
  metrageCorr: null,
  releveMachine: null,          // dernier relevé du compteur (/api/fabrication/dernier-releve)
  releveMachinePour: null,
  explicationSeuil: null,
  commentSaisieId: null,
  showTracaCommentModal: false,
  tracaCommentId: null,
  tracaCommentText: '',
  showRepiquageEditModal: false,
  repiquageEditSaisie: null,
  repiquageEditCartons: '',
  repiquageEditEtiq: '',
  repiquageEditCommentaire: '',
  // Commentaire obligatoire : la modale sert tous les codes qui ne disent rien
  // par leur seul libelle (voir CODES_COMMENTAIRE_OBLIGATOIRE).
  showOpCommentModal: false,
  opCommentOp: null,        // {code, label} de l'operation en attente
  opCommentTxt: '',
  // Changement d'outil : declenche par la nature portee par le code
  // (operation_codes.outil_type), jamais par une liste de codes ecrite ici.
  showOutilModal: false,
  outilsHs: null,           // fenêtre « Signaler un outil HS » (fabrication_outils_hs.js)
  outilOp: null,            // {code, label} de l'operation deja enregistree
  outilCtx: null,           // {saisie_id, outil_type, type_label, dernier_metrage, outil_actuel}
  outilMetrage: '',
  outilAvant: null,         // outil choisi cote demonte  {id, numero, label}
  outilApres: null,         // outil choisi cote monte
  outilQAvant: '',          // ce qui est tape dans le champ de recherche
  outilQApres: '',
  outilResAvant: null,      // derniere reponse du moteur de recherche
  outilResApres: null,
  outilBusy: false,
  outilHs: false,           // « Signaler HS » coché sous l'outil démonté
  outilHsMotif: '',
  // Annulation de dossier (marche arriere avant production reelle)
  showAnnulModal: false,
  annulMotif: '',
  annulMetrage: '',
  annulCtx: null,
  annulLoading: false,

  // Form values
  metrageDebut: '',
  metrageFinVal: '',
  nbEtiquettes: '',
  finDossierOui: null,  // null | true | false — sélecteur fin de dossier dans renderFinModal
  finNoteVal: '',       // info prod saisie à la clôture (obligatoire si dossier terminé)
  finNoteChargee: false, // l'info prod déjà enregistrée a-t-elle été relue ?
  // Combien de codes matiere ont ete scannes sur CE dossier. null tant
  // qu'on ne sait pas : un compteur a 0 par defaut ferait apparaitre la
  // question « pourquoi rien de scanne » avant meme d'avoir regarde.
  finNbMatieres: null,
  finMatiereMotif: '',
  commentText: '',
  searchQuery: '',

  // Footer tabs
  fabTab: 'saisie',   // 'saisie' | 'print' | 'traca' | 'qualite' | 'stats' (Stock) | 'of' | 'aide'
  stockProdZ1: {refs:[],total_unites:0,nb_refs:0}, // Z1 en attente sortie de prod
  stockProdLoading: false,

  // Import OF PDF
  ofImports: [],
  ofImportsLoading: false,
  ofImportModal: null,  // null | { step, file, parsed, parsing }
  ofSearch: '',
  ofPage: 0,
  ofTotal: 0,
  ofEditModal: null,
  ofSelected: new Set(),   // Set d'ids d'OFs sélectionnés
  ofSubTab: 'of',        // 'of' | 'fiche'
  qualiteSous: 'pesees', // onglet Qualité : 'pesees' | 'maintenance'
  ficheSearch: '',
  fichePage: 0,
  ficheTotal: 0,
  fiches: [],
  fichesLoading: false,
  ficheEditModal: null,
  ficheSelected: new Set(),   // Set d'ids de fiches sélectionnées

  // Traça matières
  tracaMatieres: [],
  // Synthèse FSC du dossier courant (statut_global, nb bobines conformes…).
  // Alimentée par _fscRefreshStatut() depuis le MÊME endpoint que le rapport
  // imprimable : une seule définition de « conforme » dans toute l'app.
  fscStatut: null,
  tracaLoading: false,
  tracaScanning: false,
  tracaStream: null,
  tracaManual: '',
  tracaAutoSaving: false,

  // Stats dossier (PF Z1 + palettes + MP scannees)
  dossierStats: null,
  dossierStatsLoading: false,
  tracaLastCode: null,  // anti-dup

  // UI
  sidebarOpen: false,
  loading: false,
  toast: null,
  toastType: 'success',

  // Pending op from picker
  _pendingPickerOp: null,

  // Repiquage — saisie de production par comptage de cartons
  repiquageDossiers: [],            // dossiers planning Repiquage (cache)
  repiquageDossiersLoaded: false,
  repiquageView: 'grid',            // 'grid' (liste dossiers) | 'dossier' (écran dédié)
  repiquageDossierActif: null,      // no_dossier ouvert
  repiquageEtat: null,              // {nb_etiquettes_courant, etiquettes_par_carton, jour, cumul, dossier}
  repiquageEtatLoading: false,
  repiquageAttentionOpen: false,    // modal "Attention carton en cours"
  repiquageEditParamOpen: false,    // modal édition paramétrage
  repiquageEditParamValue: '',
  repiquageAddEtiqValue: '',        // valeur de l'input "+ N étiq"
  repiquageAddCartonsValue: '',     // valeur de l'input "+ N cartons"
  repiquageAdjustOpen: false,       // modal ajustement admin
  repiquageAdjustScope: 'jour',     // 'jour' | 'cumul'
  repiquageAdjustMode: 'delta',     // 'delta' (ajouter/retirer) | 'cible' (définir valeur)
  repiquageAdjustValue: '',         // delta signé OU valeur cible selon le mode
  repiquageAdjustDate: '',          // date YYYY-MM-DD pour scope=cumul
  repiquageDossierTab: 'saisie',    // 'saisie' | 'historique' | 'discussion'
  repiquageHistorique: [],
  repiquageHistoriqueLoading: false,
  repiquageDiscussion: [],
  repiquageDiscussionLoading: false,
  repiquageDiscussionType: 'commentaire', // 'observation' | 'dysfonctionnement' | 'commentaire'
  repiquageDiscussionDraft: '',
  // Sortie tête d'impression (cat. autre / sous-section "tête d'impression")
  repiquageTetesList: [],           // matières premières disponibles
  repiquageTetesLoading: false,
  repiquageTeteSortieOpen: false,   // modal ouverte ?
  repiquageTeteSortieId: null,      // matière_id sélectionnée
  repiquageTeteSortieQty: '1',      // quantité (string)
  repiquageTeteSortieNote: '',
  repiquageTeteSortieBusy: false,
  // Compat (anciens états — gardés pour ne pas casser d'éventuelles refs)
  showRepiquageModal: false,
};

// ── Helpers Repiquage ──────────────────────────────────────────
function _normMachineName(raw){
  if(!raw) return '';
  return String(raw).toLowerCase()
    .replace(/[éèêë]/g,'e')
    .replace(/[àâä]/g,'a')
    .replace(/[ôö]/g,'o')
    .replace(/[ùûü]/g,'u')
    .replace(/[îï]/g,'i')
    .replace(/[ç]/g,'c')
    .trim();
}
function isMachineRepiquage(nom){
  const n = _normMachineName(nom);
  return n === 'repiquage' || n === 'rep' || n.startsWith('rep ');
}
function resolveEffectiveMachine(){
  // Renvoie la machine effective (objet) en fonction du contexte user/admin
  if(S.machine) return S.machine;
  const mid = (S.user && S.user.machine_id) || S.adminMachineId;
  if(mid && Array.isArray(S.machines)){
    return S.machines.find(m => m.id === mid) || null;
  }
  return null;
}
function isRepiquageMode(){
  const m = resolveEffectiveMachine();
  if(m && isMachineRepiquage(m.nom)) return true;
  // Fallback : user a un machine_nom et c'est Repiquage
  if(S.user && isMachineRepiquage(S.user.machine_nom)) return true;
  return false;
}

let FOURNISSEURS_FSC = [];
async function loadFournisseursFSC(){
  try{
    const data = await apiFetch('/api/fabrication/fournisseurs-fsc');
    FOURNISSEURS_FSC = Array.isArray(data) ? data : [];
  }catch(e){ FOURNISSEURS_FSC = []; }
}

/* ── Helpers ─────────────────────────────────────────────────── */
let _fabPollInterval = null;
let _fabRefreshPausedUntil = 0;

function fabPauseAutoRefresh(ms){
  _fabRefreshPausedUntil = Math.max(_fabRefreshPausedUntil, Date.now() + (ms||10000));
}

function escHtml(s){
  return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
function escAttr(s){
  return escHtml(s).replace(/'/g,'&#39;');
}

const FSC_CLAIM_LABELS = {
  fsc_100: 'FSC 100%',
  fsc_mix_credit: 'FSC Mix Credit',
  fsc_mix: 'FSC Mix',
  fsc_recycled: 'FSC Recycled',
  non_fsc: 'Non FSC',
};

function fscClaimLabel(claim){
  const c = (claim || 'non_fsc').trim();
  return FSC_CLAIM_LABELS[c] || c;
}

// Libellé d'une EXIGENCE de dossier. Distinct de fscClaimLabel() : celui-ci
// retombe sur « Non FSC » quand la valeur est vide (c'est le bon défaut pour
// une bobine reçue), ce qui donnerait l'absurdité « FSC · Non FSC » sur un
// dossier certifié dont le type n'a pas encore été choisi. Ici, vide = vide.
function fscTypeRequisLabel(t){
  const typ = (t || '').trim();
  if(!typ) return '';
  return FSC_CLAIM_LABELS[typ] || typ;
}

function fabIsModalOpen(){
  if(S.showRelais || S.showDossierPicker || S.showFictifModal || S.showDebutModal || S.showFinModal || S.showCommentModal || S.metrageCorr || S.showAnnulModal || S.showTracaCommentModal || S.showRepiquageEditModal || S.showOpCommentModal || S.showOutilModal || S.outilsHs || S.showCompteurCalage || S.confirmCompteur || S.repiquageAttentionOpen || S.repiquageEditParamOpen || S.repiquageAdjustOpen || S.repiquageTeteSortieOpen) return true;
  try{
    const mr = document.getElementById('mroot');
    if(mr && mr.firstElementChild) return true;
  }catch(e){}
  return false;
}

function fabIsUserBusy(){
  if(Date.now() < _fabRefreshPausedUntil) return true;
  if(S.loading || fabIsModalOpen()) return true;
  const ae = document.activeElement;
  if(!ae || !ae.isConnected) return false;
  if(ae.tagName==='INPUT' || ae.tagName==='TEXTAREA' || ae.tagName==='SELECT'){
    const root = document.getElementById('root');
    if(root && root.contains(ae)) return true;
  }
  return false;
}

function _fabCaptureUiState(){
  const wrap = document.querySelector('.fab-table-wrap');
  const ae = document.activeElement;
  return {
    scrollTop: wrap ? wrap.scrollTop : 0,
    mainScroll: document.querySelector('.fab-main')?.scrollTop ?? 0,
    focusId: ae?.id || null,
    selStart: ae?.selectionStart ?? null,
    selEnd: ae?.selectionEnd ?? null,
  };
}

function _fabRestoreUiState(ui){
  if(!ui) return;
  const apply = ()=>{
    const wrap = document.querySelector('.fab-table-wrap');
    if(wrap) wrap.scrollTop = ui.scrollTop ?? 0;
    const main = document.querySelector('.fab-main');
    if(main) main.scrollTop = ui.mainScroll ?? 0;
    if(ui.focusId){
      const el = document.getElementById(ui.focusId);
      if(el){
        el.focus();
        if(ui.selStart != null && typeof el.setSelectionRange==='function'){
          try{ el.setSelectionRange(ui.selStart, ui.selEnd ?? ui.selStart); }catch(e){}
        }
      }
    }
  };
  requestAnimationFrame(()=>requestAnimationFrame(apply));
}

function fabRenderPreserveUi(patch){
  const ui = _fabCaptureUiState();
  if(patch) Object.assign(S, patch);
  render();
  _fabRestoreUiState(ui);
}

function set(u){ Object.assign(S, u); render(); }
function api_path(p){ return p; }

/** Horodatage local avec secondes (tri / durées en base). */
function nowIsoLocal(){
  const d=new Date();
  const pad=n=>String(n).padStart(2,'0');
  return d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate())
    +'T'+pad(d.getHours())+':'+pad(d.getMinutes())+':'+pad(d.getSeconds());
}

function fmtTime(iso){
  if(!iso) return '--/--/---- --:--';
  const d = new Date(iso);
  if(isNaN(d)) return iso.slice(0,16)||'--';
  const dd = String(d.getDate()).padStart(2,'0');
  const mo = String(d.getMonth()+1).padStart(2,'0');
  const yr = d.getFullYear();
  const hh = String(d.getHours()).padStart(2,'0');
  const mm = String(d.getMinutes()).padStart(2,'0');
  return dd+'/'+mo+'/'+yr+' '+hh+':'+mm;
}
// Heure d'une saisie : « 09:55 ». La date ne s'ajoute (au-dessus, en petit)
// que pour une saisie d'un autre jour — un dossier peut commencer la veille.
function heureSaisie(iso){
  const d = iso ? new Date(iso) : null;
  if(!d || isNaN(d)) return h('span',{className:'fab-time'}, iso ? String(iso).slice(11,16) : '--:--');
  const hh = String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');
  const auj = new Date();
  const memeJour = d.getFullYear()===auj.getFullYear() && d.getMonth()===auj.getMonth() && d.getDate()===auj.getDate();
  if(memeJour) return h('span',{className:'fab-time',title:fmtTime(iso)}, hh);
  return h('span',{className:'fab-time fab-heure',title:fmtTime(iso)},
    h('span',{className:'fab-heure-jour'}, String(d.getDate()).padStart(2,'0')+'/'+String(d.getMonth()+1).padStart(2,'0')),
    hh);
}
function fmtDate(iso){
  if(!iso) return '';
  const d = new Date(iso);
  if(isNaN(d)) return iso.slice(0,10)||'';
  return d.toLocaleDateString('fr-FR',{day:'2-digit',month:'2-digit',year:'numeric'});
}
function fN(v){ if(v==null||v===''||isNaN(Number(v))) return '—'; return Number(v).toLocaleString('fr-FR'); }

// ── Vue admin : colonnes et types de lignes affichés ──────────────
// Préférence du poste (localStorage), reprise dans l'adresse :
// ?vue=admin&masquer=client,arrets&afficher=duree (fabrication_url.js).
// Heure, Opérateur et Opération restent toujours affichées.
const FAB_ADMIN_AFF_CLE = 'mysifa.fab.admin.affichage';
const FAB_ADMIN_COLONNES = [
  // [clé, libellé de la bascule, affichée par défaut, titre]
  ['machine','Machine',true,'Machine de la saisie'],
  ['dossier','Dossier',true,'Référence dossier'],
  ['client','Client',true,'Client du dossier'],
  ['duree','Durée',false,'Durée de l\'opération'],
  ['metrages','Métrages',true,'Métrage début, fin et compteur'],
  ['quantite','Quantité',false,'Étiquettes traitées (sinon reprises dans Métrages)'],
  ['commentaire','Commentaire',true,'Commentaire de la saisie'],
];
const FAB_ADMIN_LIGNES = [
  // [..., catégorie dont la bascule reprend la pastille de couleur]
  ['personnel','Personnel',true,'Arrivées et départs du personnel','personnel'],
  ['calages','Calages',true,'Calages et changements d\'outil','calage'],
  ['arrets','Arrêts',true,'Arrêts, pauses, nettoyages, attentes matière, interventions','arret'],
];
const FAB_ADMIN_AFF_TOUTES = FAB_ADMIN_COLONNES.concat(FAB_ADMIN_LIGNES);
function fabAdminAffDefaut(){
  const a = {};
  FAB_ADMIN_AFF_TOUTES.forEach(([k,,def])=>{ a[k] = def; });
  return a;
}
function fabAdminAffichage(){
  if(!S.adminAffichage){
    const a = fabAdminAffDefaut();
    try{
      const brut = JSON.parse(localStorage.getItem(FAB_ADMIN_AFF_CLE)||'null');
      if(brut && typeof brut==='object')
        Object.keys(a).forEach(k=>{ if(typeof brut[k]==='boolean') a[k] = brut[k]; });
    }catch(e){}
    S.adminAffichage = a;
  }
  return S.adminAffichage;
}
// Écarts au défaut, pour l'adresse : { masquer:[…], afficher:[…] }.
function fabAdminAffEcarts(){
  const a = fabAdminAffichage(), masquer = [], afficher = [];
  FAB_ADMIN_AFF_TOUTES.forEach(([k,,def])=>{
    if(def && !a[k]) masquer.push(k);
    if(!def && a[k]) afficher.push(k);
  });
  return { masquer, afficher };
}
// Applique l'adresse. Au démarrage (complet=false), une adresse sans
// masquer/afficher laisse la préférence du poste ; au Retour, elle remet le défaut.
function fabAdminAffLireUrl(masquer, afficher, complet){
  if(!complet && !masquer.length && !afficher.length) return false;
  const a = fabAdminAffDefaut();
  masquer.forEach(k=>{ if(k in a) a[k] = false; });
  afficher.forEach(k=>{ if(k in a) a[k] = true; });
  const avant = JSON.stringify(fabAdminAffichage());
  S.adminAffichage = a;
  return JSON.stringify(a) !== avant;
}
function fabAdminLigneVisible(s, a){
  const cat = s.operation_category||'';
  if(!a.personnel && cat==='personnel' && !String(s.no_dossier||'').trim()) return false;
  if(!a.calages && cat==='calage') return false;
  if(!a.arrets && ['arret','pause','technique','nettoyage','appro'].indexOf(cat)!==-1) return false;
  return true;
}
function fabDureeTexte(v){
  const hTot = parseFloat(v);
  if(!(hTot>0)) return '';
  const min = Math.round(hTot*60);
  if(min<60) return min+' min';
  return Math.floor(min/60)+' h'+(min%60 ? ' '+(min%60)+' min' : '');
}
function fabAdminBascule(cle, libelle, titre, cat){
  const on = !!fabAdminAffichage()[cle];
  return h('button',{type:'button',className:'fab-bascule'+(cat?' fab-bascule-ligne':'')+(on?' on':''),
      title:titre,'aria-pressed':on?'true':'false',
      onClick:()=>{
        const a = Object.assign({}, fabAdminAffichage());
        a[cle] = !a[cle];
        S.adminAffichage = a;
        try{ localStorage.setItem(FAB_ADMIN_AFF_CLE, JSON.stringify(a)); }catch(e){}
        render();
      }},
    h('span',{className:'fab-bascule-piste'},h('span',{className:'fab-bascule-pastille'})),
    cat ? h('span',{className:'fab-op-dot',style:{background:catColor(cat)}}) : null,
    libelle);
}
function renderFabAdminBascules(){
  return h('div',{className:'fab-admin-bascules'},
    h('div',{className:'fab-bascules-groupe'},
      h('span',{className:'fab-bascules-lbl'},'Colonnes'),
      ...FAB_ADMIN_COLONNES.map(([k,lib,,t])=>fabAdminBascule(k,lib,t))),
    h('div',{className:'fab-bascules-groupe fab-bascules-lignes'},
      h('span',{className:'fab-bascules-lbl'},'Lignes'),
      ...FAB_ADMIN_LIGNES.map(([k,lib,,t,cat])=>fabAdminBascule(k,lib,t,cat))));
}

const FAB_FICTIF_PREFIX = 'FICTIF:';

function isFictifDossierRef(ref){
  if(!ref) return false;
  return String(ref).trim().toUpperCase().startsWith(FAB_FICTIF_PREFIX);
}

function fictifOfDisplay(ref){
  if(!ref) return '';
  const s = String(ref).trim();
  if(isFictifDossierRef(s)) return s.slice(FAB_FICTIF_PREFIX.length);
  return s;
}

function fabDossierRefLabel(d){
  if(!d) return '';
  if(d.fictif || isFictifDossierRef(d.reference)) return 'OF fictif '+fictifOfDisplay(d.reference||d.numero_of||'');
  return d.reference||'';
}

function isFictifSaisieRow(s){
  if(isFictifDossierRef(s.no_dossier)) return true;
  if(isFictifDossierRef(s.reference)) return true;
  const d = S.dossier;
  if(d && (d.fictif || isFictifDossierRef(d.reference))){
    const ref = String(d.reference||'').trim();
    if(ref && String(s.no_dossier||'').trim()===ref) return true;
  }
  return false;
}

// Libellé d'un code opération : toujours le référentiel (table
// operation_codes / Paramètres › Opérations), jamais une chaîne en dur —
// une instance qui renomme un code doit voir son mot sur le bouton.
function opLabel(code, repli){
  const op = OPS[String(code)];
  return (op && op.label) ? op.label : (repli||'');
}

function isArretSaisie(s){
  if(!s) return false;
  if(String(s.operation_category||'').toLowerCase()==='arret') return true;
  const code = String(s.operation_code||'').trim();
  const op = code ? OPS[code] : null;
  return !!(op && op.category==='arret');
}

function catColor(cat){
  const m = {production:'var(--success)',personnel:'var(--c1)',calage:'var(--c2)',
    arret:'var(--warn)',appro:'var(--accent)',nettoyage:'#2dd4bf',
    technique:'var(--danger)',pause:'var(--muted)',annulation:'#e879f9'};
  return m[cat]||'var(--muted)';
}
function severityColor(sev){
  if(sev==='critique') return 'var(--danger)';
  if(sev==='attention') return 'var(--warn)';
  return null;
}

function etatLabel(e){
  const m = {
    loading:'Chargement…',
    sans_session:'Hors session',
    arrive:'Arrivé',
    en_calage:'Calage',
    en_cours_production:'En production',
    en_arret:'Arrêt en cours',
    fin_dossier:'Dossier terminé',
  };
  return m[e]||e;
}
function etatClass(e){
  const m = {
    sans_session:'eb-sans',arrive:'eb-arrive',
    en_calage:'eb-calage',
    en_cours_production:'eb-production',en_arret:'eb-arret',
    fin_dossier:'eb-fin',loading:'eb-sans',
  };
  return m[e]||'eb-sans';
}

/* ── DOM builder ─────────────────────────────────────────────── */
function h(tag, attrs, ...children){
  const el = document.createElement(tag);
  if(attrs) Object.entries(attrs).forEach(([k,v])=>{
    if(!v && v!==0 && v!==false) return;
    if(k==='className') el.className=v;
    else if(k==='style'&&typeof v==='object') Object.assign(el.style,v);
    else if(k.startsWith('on')) el.addEventListener(k.slice(2).toLowerCase(),v);
    else if(k==='disabled'||k==='checked'||k==='readonly'||k==='selected'){
      if(v) el.setAttribute(k,''); else el.removeAttribute(k);
    }
    else el.setAttribute(k,String(v));
  });
  children.flat(Infinity).forEach(c=>{
    if(c==null||c===false||c===undefined) return;
    el.appendChild(typeof c==='string'?document.createTextNode(c):c);
  });
  return el;
}
function txt(t){ return document.createTextNode(String(t||'')); }

function icon(name,size=16){
  const ICONS = {
    home:'<path d="M3 10.5L12 3l9 7.5"/><path d="M5 10v11h14V10"/><path d="M10 21v-6h4v6"/>',
    activity:'<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
    menu:'<line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="18" x2="21" y2="18"/>',
    x:'<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    check:'<polyline points="20 6 9 17 4 12"/>',
    copy:'<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    play:'<polygon points="5 3 19 12 5 21 5 3"/>',
    pause:'<rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/>',
    'flag-off':'<line x1="4" y1="4" x2="4" y2="20"/><path d="M4 15s4-4 8 0 8 0 8 0V4s-4 4-8 0-8 0-8 0"/>',
    flag:'<path d="M4 15s4-4 8 0 8 0 8 0V4s-4 4-8 0-8 0-8 0"/><line x1="4" y1="4" x2="4" y2="20"/>',
    user:'<circle cx="12" cy="8" r="4"/><path d="M20 21a8 8 0 1 0-16 0"/>',
    users:'<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    search:'<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    'message-square':'<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    'arrow-left':'<line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/>',
    clock:'<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    lock:'<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    tool:'<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    'log-out':'<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>',
    edit:'<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    alert:'<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    sun:'<circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>',
    moon:'<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    'plus-circle':'<circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="16"/><line x1="8" y1="12" x2="16" y2="12"/>',
    clipboard:'<path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><rect x="8" y="2" width="8" height="4" rx="1" ry="1"/>',
    printer:'<polyline points="6 9 6 2 18 2 18 9"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
    scan:'<rect x="3" y="3" width="5" height="5"/><rect x="16" y="3" width="5" height="5"/><rect x="3" y="16" width="5" height="5"/><line x1="21" y1="16" x2="21" y2="21"/><line x1="16" y1="21" x2="21" y2="21"/><line x1="11" y1="3" x2="11" y2="7"/><line x1="11" y1="11" x2="11" y2="17"/><line x1="3" y1="11" x2="7" y2="11"/><line x1="11" y1="11" x2="17" y2="11"/>',
    camera:'<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/>',
    'video-off':'<path d="M16 16v1a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h2"/><path d="M7.5 4H14a2 2 0 0 1 2 2v3.5"/><polyline points="22 8 22 16 18 13"/><line x1="2" y1="2" x2="22" y2="22"/>',
    trash:'<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4h6v2"/>',
    download:'<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
    file:'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/>',
    upload:'<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>',
    headset:'<path d="M4 12a8 8 0 0 1 16 0"/><path d="M6 12v5a2 2 0 0 0 2 2h1v-7H8a2 2 0 0 0-2 2z"/><path d="M18 12v5a2 2 0 0 1-2 2h-1v-7h1a2 2 0 0 1 2 2z"/>',
    eye:'<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>',
    grid:'<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/>',
    'minus-circle':'<circle cx="12" cy="12" r="10"/><line x1="8" y1="12" x2="16" y2="12"/>',
    box:'<path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/>',
    'log-in':'<path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/><polyline points="10 17 15 12 10 7"/><line x1="15" y1="12" x2="3" y2="12"/>',
    package:'<path d="M16.5 9.4l-9-5.19"/><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/>',
    'refresh-ccw':'<polyline points="1 4 1 10 7 10"/><polyline points="23 20 23 14 17 14"/><path d="M20.49 9A9 9 0 0 0 5.64 5.64L1 10"/><path d="M3.51 15a9 9 0 0 0 14.85 3.36L23 14"/>',
    users:'<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    'message-square':'<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    scale:'<path d="M12 3v18"/><path d="M5 21h14"/><path d="M4 7h16"/><path d="M7 7l-3 7a3 3 0 0 0 6 0z"/><path d="M17 7l-3 7a3 3 0 0 0 6 0z"/>',
    // Inspections des produits finis (onglet Qualité) et widget Poids de
    // colle (static/mysifa_poids_colle.js) : balance à afficheur, pastille « 5 ».
    balance:'<path d="M11.5 20H5.5a3 3 0 0 1-3-3V5.5a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v5"/><rect x="6" y="5.5" width="9" height="4" rx="1"/><path d="M6.5 16.5H9.5"/><circle cx="17.5" cy="17.5" r="5"/><path d="M19.2 14.6h-3l-.4 2.7c.4-.3.9-.4 1.4-.4a1.65 1.65 0 0 1 0 3.3c-.6 0-1.1-.2-1.5-.6" stroke-width="1.6"/>',
    // Onglet Qualité : un check au-dessus d'une main ouverte.
    book:'<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/><path d="M12 7v4M12 14h.01"/>',
    qualite:'<circle cx="12" cy="6" r="4.5"/><path d="m10 6 1.4 1.4 2.8-2.8"/><g transform="translate(0 2.5)"><path d="M11 14h2a2 2 0 1 0 0-4h-3c-.6 0-1.1.2-1.4.6L3 16"/><path d="m7 20 1.6-1.4c.3-.4.8-.6 1.4-.6h4c1.1 0 2.1-.4 2.8-1.2l4.6-4.4a2 2 0 0 0-2.75-2.91l-4.2 3.9"/><path d="m2 15 6 6"/></g>',
  };
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('width',String(size));svg.setAttribute('height',String(size));
  svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');
  svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','2');
  svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');
  svg.innerHTML = ICONS[name]||'';
  return svg;
}

function svgIcon(name,size=16){
  const el = document.createElement('span');
  el.style.display='inline-flex';el.style.alignItems='center';
  el.appendChild(icon(name,size));
  return el;
}

/* ── API calls ───────────────────────────────────────────────── */
async function apiFetch(path, opts={}){
  const r = await fetch(path, {credentials:'include', ...opts});
  if(r.status===401){ window.location.href='/'; return null; }
  // v2.3.6 : HTTP 423 = alerte maintenance bloquante. Affiche l'alerte,
  // attend l'ACK, puis RETENTE automatiquement la saisie (Production/Reprise).
  if(r.status===423){
    const e = await r.json().catch(()=>({}));
    console.log('[MysifaAlerts] 423 response :', e);
    let msg = 'Alerte maintenance à valider avant la saisie de production.';
    let hasBlockingAlerts = false;
    try {
      const detail = e.detail;
      if(typeof detail === 'string'){
        msg = detail;
      } else if(detail && typeof detail === 'object'){
        msg = detail.message || msg;
        const alerts = detail.alerts;
        if(Array.isArray(alerts) && alerts.length && window.MysifaAlerts && typeof window.MysifaAlerts.showBlockingAlerts === 'function'){
          console.log('[MysifaAlerts] 423 → afficher', alerts.length, 'alerte(s) bloquante(s)');
          await window.MysifaAlerts.showBlockingAlerts(alerts);
          hasBlockingAlerts = true;
        } else {
          console.warn('[MysifaAlerts] 423 mais aucune alerte dans le detail — fallback refresh');
          if(window.MysifaAlerts && typeof window.MysifaAlerts.refresh === 'function'){
            window.MysifaAlerts.refresh();
          }
        }
      }
    } catch(err){
      console.warn('[MysifaAlerts] error handling 423 :', err);
    }
    // v2.3.6 : attendre l'ACK de l'alerte puis retenter la saisie originale.
    // Si dismiss ou erreur → throw normalement.
    if(hasBlockingAlerts && window.MysifaAlerts && typeof window.MysifaAlerts.waitForBlockingAck === 'function'){
      // v2.3.11 : signaler à l'UI que la saisie attend une action de l'user
      // (le code appelant cache son spinner "Enregistrement...")
      window.dispatchEvent(new CustomEvent('mysifa-saisie-awaiting-alert'));
      try {
        console.log('[MysifaAlerts] 423 — waiting for ack before retry');
        await window.MysifaAlerts.waitForBlockingAck();
        console.log('[MysifaAlerts] alert acked — retrying saisie', path);
        // v2.3.11 : signaler à l'UI qu'on va retenter (peut ré-afficher spinner)
        window.dispatchEvent(new CustomEvent('mysifa-saisie-retrying'));
        return apiFetch(path, opts);
      } catch(waitErr){
        console.log('[MysifaAlerts] alert dismissed or error :', waitErr);
        window.dispatchEvent(new CustomEvent('mysifa-saisie-dismissed'));
      }
    }
    throw new Error(msg);
  }
  if(!r.ok){
    const e = await r.json().catch(()=>({}));
    throw new Error(e.detail||'Erreur '+r.status);
  }
  return r.json();
}

/* ── Machine du jour (Planning RH, v1.11.0) ─────────────────── */
function _fabDailyMachineKey(){
  const t = new Date();
  const pad = n => String(n).padStart(2,'0');
  return 'myprod_machine_'+t.getFullYear()+'-'+pad(t.getMonth()+1)+'-'+pad(t.getDate());
}
function _fabReadWantedMachineId(){
  try{
    const v = localStorage.getItem(_fabDailyMachineKey());
    return v ? (parseInt(v,10) || null) : null;
  }catch(e){ return null; }
}
function _fabWriteWantedMachineId(id){
  try{
    const currentKey = _fabDailyMachineKey();
    const toDelete = [];
    for(let i=0;i<localStorage.length;i++){
      const k = localStorage.key(i);
      if(k && k.indexOf('myprod_machine_')===0 && k!==currentKey) toDelete.push(k);
    }
    toDelete.forEach(k=>localStorage.removeItem(k));
    if(id) localStorage.setItem(currentKey, String(id));
    else localStorage.removeItem(currentKey);
  }catch(e){}
}

if(S.wantedMachineId === null){
  S.wantedMachineId = _fabReadWantedMachineId();
}

async function loadSession(opts){
  let url = '/api/fabrication/session';
  const qs = [];
  if(S.adminMachineId) qs.push('machine_id='+S.adminMachineId);
  else if(S.wantedMachineId) qs.push('machine_id='+S.wantedMachineId);
  if(qs.length) url += '?'+qs.join('&');
  const d = await apiFetch(url).catch(e=>{
    if(!opts?.silent) showToast('Erreur session: '+e.message,'danger');
    return null;
  });
  if(!d){
    if(opts?.silent) S.etat = 'sans_session';
    else set({etat:'sans_session'});
    return;
  }
  const patch = {
    saisies: d.saisies||[],
    saisiesAutres: Array.isArray(d.saisies_autres)?d.saisies_autres:[],
    etat: d.etat||'sans_session',
    dossier: d.dossier||null,
    historiqueProduit: d.historique_produit||null,
    lastSaisie: d.last_saisie||null,
    operateur: d.operateur||'',
    machine: d.machine||null,
    machinesDuJour: Array.isArray(d.machines_du_jour)?d.machines_du_jour:[],
    machineIdCourant: d.machine_id_courant||null,
    creneauCourant: d.creneau_courant||'',
    fallbackActif: !!d.fallback_actif,
    vitesseMax: Number(d.vitesse_max_m_min)||S.vitesseMax||0,
  };
  if(S.wantedMachineId && Array.isArray(d.machines_du_jour) && d.machines_du_jour.length){
    const stillValid = d.machines_du_jour.some(m=>m.machine_id===S.wantedMachineId);
    if(!stillValid){
      S.wantedMachineId = null;
      _fabWriteWantedMachineId(null);
    }
  }
  if(opts?.noRender){
    Object.assign(S, patch);
    _loadRepiquageDossiersIfNeeded();
    _fscRefreshStatut();
    _arretsDetectesRefresh();
    _rouvrirOutilIncomplet(d, true);
    return;
  }
  if(opts?.preserveUi){
    fabRenderPreserveUi(patch);
    _loadRepiquageDossiersIfNeeded();
    _fscRefreshStatut();
    _arretsDetectesRefresh();
    _rouvrirOutilIncomplet(d);
    return;
  }
  set(patch);
  _rouvrirOutilIncomplet(d);
  _loadRepiquageDossiersIfNeeded();
  // En arrière-plan : ne bloque pas l'affichage de la session. Le bandeau
  // apparaît dès que le dossier est connu, puis s'enrichit de l'état de la
  // traça au retour de l'appel.
  _fscRefreshStatut();
    _arretsDetectesRefresh();
}

/* Arrêts détectés par la machine et pas encore saisis (au-delà du seuil de
   saisie de la machine). Seule une machine avec un automate branché en
   renvoie : ailleurs la liste est vide et le bloc n'existe pas. En arrière-
   plan, sans toast : un échec laisse simplement le bloc tel quel. */
async function _arretsDetectesRefresh(){
  const mid = S.machineIdCourant || S.adminMachineId || S.wantedMachineId;
  try{
    const d = await apiFetch('/api/fabrication/arrets-detectes'+(mid?'?machine_id='+encodeURIComponent(mid):''));
    if(!d) return;
    const avant = JSON.stringify((S.arretsDet && S.arretsDet.arrets) || []);
    S.arretsDet = {arrets: d.arrets||[], codes: d.codes||[], machineId: mid};
    if(JSON.stringify(S.arretsDet.arrets) !== avant && !fabIsUserBusy()) fabRenderPreserveUi({});
  }catch(e){ /* silencieux */ }
}

async function saisirArretDetecte(a){
  const b = (S.arretsDetBrouillons||{})[a.evenement_id] || {};
  if(!b.code){ showToast('Choisissez la cause de l\u2019arrêt.','danger'); return; }
  if(S.arretsDetEnvoi) return;
  S.arretsDetEnvoi = a.evenement_id;
  fabRenderPreserveUi({});
  try{
    const r = await fetch('/api/fabrication/arrets-detectes/saisir',{method:'POST',credentials:'include',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({evenement_id:a.evenement_id, code:b.code, commentaire:b.com||'',
        machine_id:(S.arretsDet && S.arretsDet.machineId) || undefined})});
    const j = await r.json().catch(()=>({}));
    if(!r.ok) throw new Error((j && j.detail) || ('Enregistrement impossible ('+r.status+').'));
    delete S.arretsDetBrouillons[a.evenement_id];
    showToast(a.saisie_id ? 'Cause enregistrée.' : 'Arrêt de '+fmtTime(a.debut)+' saisi.');
    S.arretsDetEnvoi = null;
    await loadSession({preserveUi:true, silent:true});
  }catch(e){
    S.arretsDetEnvoi = null;
    showToast(e.message,'danger');
    fabRenderPreserveUi({});
  }
}

function renderArretsDetectes(){
  const L = S.arretsDet;
  if(!L || !L.arrets || !L.arrets.length) return null;
  S.arretsDetBrouillons = S.arretsDetBrouillons || {};
  const champ = {background:'var(--card)',border:'1px solid var(--border)',borderRadius:'8px',
    padding:'7px 9px',color:'var(--text)',fontFamily:'inherit',fontSize:'13px'};
  const lignes = L.arrets.map(a=>{
    const b = S.arretsDetBrouillons[a.evenement_id] = S.arretsDetBrouillons[a.evenement_id] || {code:'', com:''};
    const sel = h('select',{style:Object.assign({},champ,{minWidth:'200px'}),'aria-label':'Cause de l\u2019arrêt de '+fmtTime(a.debut)},
      h('option',{value:''},'Cause…'),
      ...(L.codes||[]).map(c=>{
        const o = h('option',{value:c.code}, c.code+' - '+(c.libelle||''));
        if(c.code===b.code) o.selected = true;
        return o;
      }));
    sel.addEventListener('change',()=>{ b.code = sel.value; });
    const com = h('input',{type:'text',maxlength:'200',placeholder:'Commentaire (facultatif)',value:b.com||'',
      style:Object.assign({},champ,{flex:'1',minWidth:'140px'})});
    com.addEventListener('input',()=>{ b.com = com.value; });
    const envoi = S.arretsDetEnvoi === a.evenement_id;
    const min = Math.round((a.duree_s||0)/60);
    return h('div',{style:{display:'flex',alignItems:'center',gap:'10px',flexWrap:'wrap',
        padding:'10px 0',borderTop:'1px solid var(--border)'}},
      h('span',{style:{fontFamily:'monospace',fontWeight:'700',minWidth:'118px'}},
        fmtTime(a.debut)+' → '+fmtTime(a.fin)),
      h('span',{style:{color:'var(--muted)',minWidth:'60px'}}, (min>=60 ? Math.floor(min/60)+' h '+String(min%60).padStart(2,'0') : min+' min')),
      a.dossier ? h('span',{style:{color:'var(--muted)'}},a.dossier) : null,
      (S.saisieViewMode==='admin' || !S.operateur || a.conducteur!==S.operateur) && a.conducteur
        ? h('span',{style:{color:'var(--muted)'}},a.conducteur) : null,
      sel, com,
      h('button',{type:'button',className:'fab-btn fab-btn-warn fab-btn-sm',disabled:!!S.arretsDetEnvoi,
        onClick:()=>saisirArretDetecte(a)}, envoi ? 'Enregistrement…' : (a.saisie_id ? 'Donner la cause' : 'Saisir')));
  });
  const n = L.arrets.length;
  const ecrits = L.arrets.every(a=>a.saisie_id);
  return h('div',{style:{margin:'0 0 12px',padding:'12px 16px 4px',borderRadius:'10px',
      border:'1px solid var(--warn)',background:'var(--card)'}},
    h('div',{style:{display:'flex',alignItems:'center',gap:'8px',fontWeight:'800',color:'var(--warn)',marginBottom:'2px'}},
      svgIcon('alert',15), n+' arrêt'+(n>1?'s':'')+' sans cause'),
    h('div',{className:'fab-field-hint',style:{marginBottom:'6px'}},
      ecrits ? 'Déjà dans vos saisies en « Arrêt à préciser ». Choisissez la cause.'
             : 'Choisissez la cause : l\u2019arrêt et la reprise sont ajoutés à vos saisies aux heures de la machine.'),
    ...lignes);
}

// Charge les dossiers Repiquage en arrière-plan si la machine effective est Repiquage.
// Idempotent : ne recharge pas si déjà chargé pour la machine courante.
function _loadRepiquageDossiersIfNeeded(){
  if(!isRepiquageMode()) return;
  if(S.repiquageDossiersLoaded) return;
  loadRepiquageDossiers().then(()=>{
    // Re-render uniquement si l'utilisateur n'est pas en train de manipuler une modal.
    if(!fabIsModalOpen || !fabIsModalOpen()) render();
  });
}

async function loadAdminSaisiesJour(opts){
  const d = await apiFetch('/api/fabrication/saisies-jour').catch(e=>{
    if(!opts?.silent) showToast('Erreur vue admin: '+e.message,'danger');
    return null;
  });
  if(!d){
    if(opts?.noRender) S.saisiesAdmin = [];
    else set({saisiesAdmin:[]});
    return;
  }
  if(opts?.noRender){
    S.saisiesAdmin = d.saisies||[];
    return;
  }
  set({saisiesAdmin: d.saisies||[]});
}

async function fabAutoRefresh(){
  if(fabIsUserBusy()) return;
  const ui = _fabCaptureUiState();
  await loadSession({noRender:true, silent:true});
  if(S.saisieViewMode==='admin') await loadAdminSaisiesJour({noRender:true, silent:true});
  render();
  _fabRestoreUiState(ui);
}

function startFabSessionPolling(){
  if(_fabPollInterval) return;
  _fabPollInterval = setInterval(()=>{ fabAutoRefresh(); }, 20000);
}

function stopFabSessionPolling(){
  if(_fabPollInterval){ clearInterval(_fabPollInterval); _fabPollInterval = null; }
}

function setSaisieViewMode(mode){
  const m = (mode==='admin') ? 'admin' : 'operator';
  localStorage.setItem('mysifa.fab.viewmode', m);
  set({saisieViewMode:m});
  if(m==='admin') loadAdminSaisiesJour();
}

function _pickerDossiersUrl(){
  const params = new URLSearchParams();
  const mid = (S.user && S.user.machine_id) || S.adminMachineId;
  if(mid) params.set('machine_id', String(mid));
  const qs = params.toString();
  return '/api/fabrication/dossiers'+(qs?'?'+qs:'');
}

async function loadDossiers(){
  const d = await apiFetch(_pickerDossiersUrl()).catch(()=>null);
  if(!d) return;
  S.dossiers = _pickerNormalizeList(d.dossiers||[]);
  if(S.showDossierPicker){
    _refreshPickerList();
    return;
  }
  set({dossiers: S.dossiers});
}

async function loadMachines(){
  const d = await apiFetch('/api/fabrication/machines').catch(()=>null);
  if(d) set({machines: d.machines||[], vitesseMax: Number(d.vitesse_max_m_min)||S.vitesseMax||0});
}

/* Un compteur dont l'ecart donnerait une vitesse impossible est presque
   toujours un chiffre en trop ou une ligne mal lue. On ne bloque pas (la
   machine a pu tourner hors dossier), on fait relire : une seconde validation
   de la meme valeur passe. Rend true si la saisie peut partir. */
/* Compteur improbable : une seconde fenêtre montre le calcul (métrage, durée,
   vitesse comparée au maximum de la machine) et demande de confirmer. Rend
   true si cette valeur a déjà été confirmée ; sinon ouvre la fenêtre et rend
   false. « Confirmer » relance l'action interrompue (`relance`). */
function compteurConfirme(cle, valeur, info, relance){
  if(S[cle] === valeur) return true;
  S.confirmCompteur = Object.assign({cle, valeur, relance}, info || {});
  render();
  return false;
}

function renderConfirmCompteurModal(){
  const c = S.confirmCompteur || {};
  const fermer = () => set({confirmCompteur:null});
  const ligne = (lib, val, fort) => h('div',{style:{display:'flex',justifyContent:'space-between',
      gap:'16px',padding:'8px 0',borderBottom:'1px solid var(--border)',fontSize:'14px'}},
    h('span',{style:{color:'var(--text2)'}},lib),
    h('span',{style:{fontWeight:fort?'800':'600',fontVariantNumeric:'tabular-nums',
      color:fort?'var(--danger)':'var(--text)'}},val));
  return h('div',{className:'fab-modal-overlay',style:{zIndex:'1200'},
      onClick:(e)=>{ if(e.target===e.currentTarget) fermer(); }},
    h('div',{className:'fab-modal',style:{maxWidth:'440px'}},
      h('div',{className:'fab-modal-title'},c.titre || 'Compteur à vérifier'),
      h('div',{className:'fab-modal-sub'}, c.bloquant
        ? 'La machine ne peut pas avoir produit autant depuis le relevé précédent. '
          +'Vérifiez le nombre de chiffres du compteur.'
        : 'Ce relevé donne une vitesse au-dessus de ce que la machine peut faire. '
          +'Vérifiez le compteur avant de confirmer.'),
      ...(c.lignes||[]).map(l => ligne(l[0], l[1], l[2])),
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',style:{background:'var(--bg)'},
          onClick:fermer},'Corriger le compteur'),
        c.bloquant ? null : h('button',{className:'fab-btn fab-btn-primary',style:{color:'white'},
          onClick:()=>{
            const r = c.relance;
            S[c.cle] = c.valeur;
            set({confirmCompteur:null});
            if(typeof r === 'function') r();
          }},'Confirmer ce compteur'))
    )
  );
}

async function triggerOp(opCode, opLabel, extra={}){
  const opStr = opCode+' - '+opLabel;
  set({loading:true});
  try{
    // v2.3.29 : préserve les données de l'alerte si l'op a commencé à
    // la remplir mais n'a pas cliqué Valider. Sinon le backend
    // _auto_ack_periodic_alerts_on_arret écrase l'ack avec un message
    // vide "Fermée auto : XX – …". Bypass pour 03 (reprise = productif,
    // pas d'auto-close) mais garde-fou sur tous les autres codes.
    if(opCode !== '03'){
      try {
        if(window.MysifaAlerts && typeof window.MysifaAlerts.flushOpenAcks === 'function'){
          await window.MysifaAlerts.flushOpenAcks();
        }
      } catch(_) {}
    }
    const body = {operation: opStr, date_operation: nowIsoLocal(), ...extra};
    if(S.dossier) body.no_dossier = S.dossier.reference;
    if(S.machine) body.machine = S.machine.nom;
    if(S.dossier) body.client = S.dossier.client||'';
    if(S.dossier) body.designation = S.dossier.description||'';
    // Machine sélectionnée : admin (query param) ou opérateur qui a switché via
    // le picker du jour (validé backend contre les machines RH planifiées).
    if(S.adminMachineId) body.machine_id = S.adminMachineId;
    else if(S.wantedMachineId) body.machine_id = S.wantedMachineId;

    const d = await apiFetch('/api/fabrication/saisie',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body: JSON.stringify(body),
    });
    if(d && d.success){
      showToast('Saisie enregistrée : '+opStr);
      // Seuil d'arrêt franchi sans commentaire : la saisie est enregistrée,
      // on demande l'explication juste après. Jamais bloquant.
      // Changement d'outil : la ligne est partie, il reste a dire avec quoi.
      if(d.outil_requis){
        ouvrirFormulaireOutil({code:opCode, label:opLabel}, d.outil_requis);
      }
      if(opFormulaire(opCode)==='changement_laize' && d.id && window.MySifaChangementLaize){
        fabPauseAutoRefresh(180000);
        MySifaChangementLaize.ouvrir({
          saisieId: d.id, titre: opStr,
          sousTitre: (S.machine && S.machine.nom) || '',
          api: apiFetch, toast: showToast,
          apres: async () => {
            fabPauseAutoRefresh(10000);
            await loadSession({noRender:true, silent:true});
            render();
          },
        });
      }
      // Production qui ferme un calage : relevé du compteur, facultatif.
      if(d.compteur_fin_calage){
        Object.assign(S, {showCompteurCalage:true, compteurCalageCtx:d.compteur_fin_calage,
                          compteurCalageVal:'', compteurCalageBusy:false});
        fabPauseAutoRefresh(120000);
      }
      if(d.explication_requise){
        const ex = d.explication_requise;
        Object.assign(S, {
          explicationSeuil: ex,
          showCommentModal: true,
          commentSaisieId: ex.saisie_id,
          commentText: '',
        });
      }
      // v2.2.66 : refresh immédiat des alertes — le backend a peut-être ack
      // automatiquement des périodiques (code non-productif ou fin_dossier).
      try {
        if(window.MysifaAlerts && typeof window.MysifaAlerts.refresh === 'function'){
          window.MysifaAlerts.refresh();
        }
      } catch(_) {}
    }
  }catch(e){
    showToast('Erreur : '+e.message,'danger');
  }finally{
    fabPauseAutoRefresh(10000);
    const ui = _fabCaptureUiState();
    Object.assign(S, {loading:false});
    await loadSession({noRender:true, silent:true});
    render();
    _fabRestoreUiState(ui);
  }
}

async function saveComment(){
  const id = S.commentSaisieId;
  if(!id) return;
  fabPauseAutoRefresh(10000);
  const ui = _fabCaptureUiState();
  set({loading:true});
  try{
    await apiFetch('/api/fabrication/saisie/'+id+'/commentaire',{
      method:'PUT',headers:{'Content-Type':'application/json'},
      body: JSON.stringify({commentaire: S.commentText}),
    });
    showToast('Commentaire enregistré');
    await loadSession({noRender:true, silent:true});
    Object.assign(S, {showCommentModal:false, commentText:'', commentSaisieId:null, explicationSeuil:null, loading:false});
    render();
    _fabRestoreUiState(ui);
  }catch(e){
    showToast('Erreur : '+e.message,'danger');
    set({loading:false});
  }
}

async function saveTracaComment(){
  const id = S.tracaCommentId;
  if(!id) return;
  set({loading:true});
  try{
    await apiFetch('/api/fabrication/matieres/'+id+'/commentaire',{
      method:'PUT',headers:{'Content-Type':'application/json'},
      body: JSON.stringify({commentaire: S.tracaCommentText||''}),
    });
    const cleaned = (S.tracaCommentText||'').trim();
    const m = Array.isArray(S.tracaMatieres) ? S.tracaMatieres.find(x=>x.id===id) : null;
    if(m) m.commentaire = cleaned || null;
    showToast('Commentaire enregistré');
    Object.assign(S, {showTracaCommentModal:false, tracaCommentText:'', tracaCommentId:null, loading:false});
    render();
  }catch(e){
    showToast('Erreur : '+e.message,'danger');
    set({loading:false});
  }
}

function showToast(msg, type='success'){
  set({toast:msg, toastType:type});
  setTimeout(()=>set({toast:null}),3200);
}

/* ── Machine switcher (multi-machines RH) ─────────────────────── */
const _CRENEAU_LABELS = {matin:'matin', apres_midi:'aprem', nuit:'nuit', journee:'journée'};
function renderMachineSwitcher(){
  const list = Array.isArray(S.machinesDuJour) ? S.machinesDuJour : [];
  if(list.length < 2) return null;
  const currentId = (S.machine && S.machine.id) || S.machineIdCourant || (list[0] && list[0].machine_id);
  return h('div',{className:'fab-machine-switcher',
      style:{padding:'6px 10px 8px',borderTop:'1px solid var(--border)',marginTop:'4px'}},
    h('div',{style:{fontSize:'9px',color:'var(--muted)',textTransform:'uppercase',
        letterSpacing:'.5px',marginBottom:'4px',fontWeight:'700'}},
      'Machine du jour · '+list.length
    ),
    h('select',{
      value: String(currentId||''),
      title: 'Changer de machine pour la journée',
      style:{width:'100%',padding:'6px 8px',fontSize:'12px',fontWeight:'600',
             background:'var(--bg)',color:'var(--text)',border:'1px solid var(--border)',
             borderRadius:'6px',cursor:'pointer',fontFamily:'inherit'},
      onChange: async (e)=>{
        const newId = parseInt(e.target.value,10) || null;
        if(!newId || newId===currentId) return;
        S.wantedMachineId = newId;
        _fabWriteWantedMachineId(newId);
        await loadSession({silent:false});
        const nom = (S.machine && S.machine.nom) || '—';
        showToast('Machine active : '+nom);
      },
    },
      ...list.map(m=>{
        const cLabel = _CRENEAU_LABELS[m.creneau]||m.creneau||'';
        return h('option',{value:String(m.machine_id)},
          (m.machine_nom||'?')+(cLabel?' — '+cLabel:'')
        );
      })
    )
  );
}

/* ── Sidebar ─────────────────────────────────────────────────── */
/* Pied commun a toutes les applis (static/mysifa_sidebar.js, v3.3.0).
   Le profil garde la machine sous le nom (ucSubtext) ; le support garde
   l'appel propre a la saisie (api:apiFetch, toast 'danger') ; le theme
   re-rend la page, pour le bouton clair/sombre du pied operateur. */
function fabSidebarFooter(machineName){
  if(!window.MySifaSidebar) return null;
  return MySifaSidebar.footer({
    app:'Saisie Prod', version:'__V_LABEL__',
    user: S.user ? Object.assign({}, S.user, { ucSubtext:machineName }) : undefined,
    onSupport:()=>{
      if(window.MySifaSupport && typeof window.MySifaSupport.open==='function'){
        window.MySifaSupport.open({user:S.user, page:'Saisie Production',
          notify:(m,t)=>showToast(m,t==='error'?'danger':'success'), api:apiFetch});
      }
    },
    onTheme:()=>render(),
  });
}

function renderSidebar(){
  // Mode Repiquage : pas de liste de codes opérations (les codes Cohésio sont sans objet
  // dans l'atelier Repiquage). On garde la structure visuelle de la sidebar pour préserver
  // l'harmonie avec la vue standard, et on affiche un message contextuel à la place.
  if(isRepiquageMode()){
    const machineName = S.machine ? S.machine.nom : 'Repiquage';
    const inDossierView = S.repiquageView === 'dossier' && S.repiquageDossierActif;
    const activeRef = S.repiquageDossierActif;
    const allDossiers = S.repiquageDossiers || [];
    const fmtNumSb = n => Number(n||0).toLocaleString('fr-FR');

    let listContent;
    if(inDossierView){
      // Liste de tous les dossiers, le actif highlighté, les autres cliquables
      if(!allDossiers.length){
        listContent = h('div',{style:{padding:'14px 10px',fontSize:'11px',color:'var(--muted)',fontStyle:'italic'}},
          'Aucun autre dossier au planning Repiquage.');
      } else {
        listContent = h('div',{style:{display:'flex',flexDirection:'column',gap:'4px'}},
          h('div',{style:{padding:'6px 10px 8px',fontSize:'9px',color:'var(--muted)',
            textTransform:'uppercase',letterSpacing:'1.5px',fontWeight:'700'}},
            'Dossiers Repiquage'),
          ...allDossiers.map(d => {
            const ref = d.reference || '—';
            const client = (d.client||'').trim();
            const isActive = ref === activeRef;
            const cumCartons = Number(d.nb_cartons_cumul||0);
            return h('button',{
              style:{
                border:'none',
                background: isActive ? 'var(--accent-bg)' : 'transparent',
                color: isActive ? 'var(--accent)' : 'var(--text2)',
                borderLeft: '3px solid '+(isActive?'var(--accent)':'transparent'),
                padding:'8px 10px', textAlign:'left', cursor:'pointer',
                fontFamily:'inherit', borderRadius:'0 6px 6px 0',
                display:'flex', flexDirection:'column', gap:'2px',
                transition:'background .12s',
              },
              onMouseEnter:(e)=>{ if(!isActive) e.currentTarget.style.background='color-mix(in srgb,var(--accent,#22d3ee) 6%,transparent)'; },
              onMouseLeave:(e)=>{ if(!isActive) e.currentTarget.style.background='transparent'; },
              onClick:()=>{ if(!isActive) openRepiquageDossier(ref); },
            },
              h('div',{style:{fontSize:'12px',fontWeight:'800',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}, ref),
              client ? h('div',{style:{fontSize:'10px',color:isActive?'var(--accent)':'var(--muted)',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap',fontWeight:'600'}}, client) : null,
              h('div',{style:{fontSize:'9px',color:'var(--muted)',fontFamily:'monospace'}},
                fmtNumSb(cumCartons)+' carton'+(cumCartons>1?'s':'')),
            );
          }),
          h('div',{style:{padding:'10px',marginTop:'4px',borderTop:'1px solid var(--border)'}},
            h('button',{
              style:{
                width:'100%', border:'1px solid var(--border)', background:'transparent',
                color:'var(--text2)', borderRadius:'8px', padding:'8px 10px',
                cursor:'pointer', fontFamily:'inherit', fontSize:'11px',
                display:'inline-flex', alignItems:'center', justifyContent:'center', gap:'5px',
              },
              onClick:closeRepiquageDossier,
            }, svgIcon('grid',12),' Voir la grille'),
          )
        );
      }
    } else {
      // Vue grille / arrivée : message contextuel
      listContent = h('div',{style:{padding:'14px 10px',fontSize:'12px',color:'var(--text2)',
        background:'var(--accent-bg)',borderRadius:'8px',margin:'6px 4px',
        borderLeft:'2px solid var(--accent)',lineHeight:'1.6'}},
        h('div',{style:{fontWeight:'700',color:'var(--text)',marginBottom:'4px'}},
          'Mode Repiquage'),
        S.etat==='sans_session'
          ? 'Commencez par enregistrer votre arrivée pour saisir une production.'
          : 'Sélectionnez un dossier dans la grille pour saisir votre production.'
      );
    }

    return h('nav',{className:'fab-sidebar'},
      h('div',{className:'fab-sidebar-head'},
        h('div',{className:'fab-sidebar-brand'},'Saisie',h('span',null,' Prod')),
        h('div',{className:'fab-sidebar-sub'},'Atelier Repiquage')
      ),
      h('div',{className:'fab-sidebar-list'}, listContent),
      // Sélecteur de machine du jour : au-dessus du pied commun.
      renderMachineSwitcher(),
      fabSidebarFooter(machineName)
    );
  }

  const grouped = {};
  CAT_ORDER.forEach(c=>{ grouped[c]=[]; });
  Object.entries(OPS).forEach(([code,op])=>{
    const c = op.category||'autre';
    if(!grouped[c]) grouped[c]=[];
    grouped[c].push({code,...op});
  });
  // Tri par code numérique dans chaque catégorie. L'ordre d'un objet JS ne
  // suffit pas : « 10 », « 11 », « 58 » sont des clés entières, rangées en
  // tête ; « 02 » (zéro de tête) ne l'est pas et passait en bas des calages.
  Object.values(grouped).forEach(liste=>liste.sort((x,y)=>
    (parseInt(x.code,10)||0)-(parseInt(y.code,10)||0) || String(x.code).localeCompare(String(y.code))));

  // Les opérations de la sidebar ne sont actives qu'en cours de production/arrêt
  // 'en_calage' ouvre la grille au meme titre que la production : c'est
  // pendant le calage que l'operateur pointe ses codes 02/10/11/58…
  const opsEnabled = S.etat==='en_calage' || S.etat==='en_cours_production' || S.etat==='en_arret';

  const groups = [];
  CAT_ORDER.forEach(cat=>{
    const ops = grouped[cat]||[];
    if(!ops.length) return;
    // Masquer les ops de personnel/annulation de la sidebar (gérées par les boutons footer)
    const sidebarExclude = new Set(['86','87','01','89','88','90']);
    const filteredOps = ops.filter(o=>!sidebarExclude.has(o.code));
    if(!filteredOps.length) return;
    const items = filteredOps.map(op=>{
      const btn = h('button',{
        className:'fab-op-btn'+(opsEnabled?'':' fab-op-btn--disabled'),
        title: opsEnabled ? 'Double-clic pour déclencher' : 'Commencez un dossier pour saisir des opérations',
        disabled: !opsEnabled,
      },
        h('span',{className:'fab-op-code', style:{color: opsEnabled ? catColor(op.category) : 'var(--muted)'}},op.code),
        h('span',{className:'fab-op-label'},op.label)
      );
      let clickTimer = null;
      btn.addEventListener('click',()=>{
        if(!opsEnabled) return;
        if(clickTimer){
          clearTimeout(clickTimer);
          clickTimer=null;
          handleOpTrigger(op.code, op.label, op.category);
        } else {
          clickTimer = setTimeout(()=>{clickTimer=null;},400);
        }
      });
      return btn;
    });
    if(!items.length) return;
    groups.push(
      h('div',{className:'fab-ops-group'},
        // msb-section : titre au format commun (texte dans le premier <span>).
        h('div',{className:'fab-ops-label msb-section'}, h('span',null,CAT_LABELS[cat]||cat)),
        ...items
      )
    );
  });

  if(!opsEnabled){
    groups.unshift(
      h('div',{style:{padding:'10px 8px 8px',fontSize:'11px',color:'var(--muted)',
        background:'rgba(255,255,255,.03)',borderRadius:'6px',margin:'0 0 8px',
        borderLeft:'2px solid var(--border)',lineHeight:'1.5'}},
        S.etat==='sans_session' ? 'Commencez par enregistrer votre arrivée.'
        : S.etat==='arrive' ? 'Sélectionnez un dossier pour commencer la saisie.'
        : S.etat==='fin_dossier' ? 'Dossier clôturé. Démarrez-en un autre, ou enregistrez votre départ.'
        : 'En attente…'
      )
    );
  }

  const machineName = S.machine ? S.machine.nom : (S.user&&S.user.machine_id?'Machine liée':'Sans machine');

  return h('nav',{className:'fab-sidebar'},
    h('div',{className:'fab-sidebar-head'},
      h('div',{className:'fab-sidebar-brand'},'Saisie',h('span',null,' Prod')),
      h('div',{className:'fab-sidebar-sub'},'by __APP_ORG_NAME__')
    ),
    h('div',{className:'fab-sidebar-list'},...groups),
    // Hors de la liste qui défile : visible à tout moment du dossier.
    boutonOutilHs(),
    // Sélecteur de machine du jour : au-dessus du pied commun.
    renderMachineSwitcher(),
    fabSidebarFooter(machineName)
  );
}

/* ── Annulation de dossier (marche arriere) ──────────────────── */
/* L'operateur a demarre un dossier (01) puis s'apercoit qu'il n'a pas les
   elements pour le realiser. Il peut annuler a tout moment du cycle : le
   dossier repart en attente au planning avec le motif saisi.
   07/09/2026 : les saisies du cycle ne sont PLUS neutralisees. Le temps passe
   et la matiere engagee sont reels — les neutraliser retirait leurs minutes
   des statistiques alors que le metrage du cycle (porte par la trace 90) y
   restait, ce qui gonflait la vitesse du dossier. Elles portent seulement
   `annule_motif`, qui les marque sans les retirer des totaux. */
function fabSaisiesProd(){
  return (S.saisies||[]).filter(s=>(s.kind===undefined||s.kind==='prod'));
}

function fabAnnulationPossible(){
  if(isRepiquageMode()) return false;
  if(S.etat!=='en_calage' && S.etat!=='en_cours_production' && S.etat!=='en_arret') return false;
  const ref = (S.dossier && String(S.dossier.reference||'').trim()) || '';
  if(!ref) return false;
  const rows = fabSaisiesProd().filter(s=>!Number(s.est_annule||0));
  let debutIdx = -1;
  for(let i=0;i<rows.length;i++){
    const c = String(rows[i].operation_code||'').trim();
    const nd = String(rows[i].no_dossier||'').trim();
    if(nd!==ref) continue;
    if(c==='01') debutIdx = i;
    // 89 et 90 ferment le cycle. Le 90 doit le fermer explicitement depuis
    // qu'il ne neutralise plus les saisies : sans lui, le bouton « Annuler le
    // dossier » resterait propose sur un dossier deja annule.
    else if(c==='89' || c==='90') debutIdx = -1;
  }
  // Pas de restriction sur l'avancement : un manque de matiere ou de
  // mandrins peut survenir en plein calage comme en pleine production.
  return debutIdx >= 0;
}

/* ── Passer la main ───────────────────────────────────────────────────────
   Le conducteur qui part choisit celui qui reprend ; celui-ci tape son code
   sur la tablette. L'écran enchaîne alors, sans rien d'autre à faire, ce que
   les conducteurs faisaient à la main :
     89 Fin de production « à reprendre plus tard » + 87 Départ personnel
       (au nom de celui qui part, compteur relevé une seule fois)
     bascule de session (POST /api/fabrication/relais/basculer)
     86 Arrivée personnel + 01 Démarrer le même dossier (même compteur)
       + la dernière opération en cours (au nom de celui qui arrive).
   Le code est vérifié AVANT la première saisie : un code faux ne laisse ni
   dossier arrêté ni machine sans conducteur. */

// Le dossier en cours. Hors planning, la session ne renvoie pas d'objet
// dossier : on reprend la référence portée par le dernier 01.
function relaisDossier(){
  if(S.dossier && S.dossier.reference) return S.dossier;
  const lignes = (S.saisies||[]).filter(s => !String(s.kind||'').startsWith('stock') && !Number(s.est_annule||0))
    .slice().sort((a,b)=>String(a.date_operation||'').localeCompare(String(b.date_operation||'')));
  let d = null;
  lignes.forEach(s=>{
    const c = String(s.operation_code||'').trim();
    if(c==='01' && String(s.no_dossier||'').trim())
      d = {reference:String(s.no_dossier).trim(), client:s.client||'', description:s.designation||''};
    else if(c==='89' || c==='90') d = null;
  });
  return d;
}

function relaisPossible(){
  // Admin compris (décision du 27/11/2026) : sa session est remplacée par
  // celle du conducteur qui reprend. Pas en vue Admin, qui est en lecture seule.
  return !!relaisDossier() && S.saisieViewMode!=='admin' && !isRepiquageMode();
}

function relaisMachineId(){
  return S.adminMachineId || (S.machine && S.machine.id) || S.wantedMachineId || S.machineIdCourant || null;
}

// Dernière opération du dossier depuis son démarrage, à reprendre après le 01.
// Production (03/88) → 03. Changement d'outil ou intervention de maintenance :
// rien — ce sont des gestes ponctuels, pas un état, et les rejouer
// réenregistrerait un outil ou une intervention.
function relaisOpAReprendre(){
  const dd = relaisDossier();
  const ref = String(dd && dd.reference || '').trim();
  const lignes = (S.saisies||[]).filter(s => !String(s.kind||'').startsWith('stock') && !Number(s.est_annule||0))
    .slice().sort((a,b)=>String(a.date_operation||'').localeCompare(String(b.date_operation||'')));
  let debut = -1;
  lignes.forEach((s,i)=>{
    if(String(s.operation_code||'').trim()==='01' && String(s.no_dossier||'').trim()===ref) debut = i;
  });
  if(debut < 0) return null;
  let der = null;
  lignes.slice(debut+1).forEach(s=>{
    const c = String(s.operation_code||'').trim();
    // Un code hors référentiel (mouvement de stock, ancienne ligne) ne se reprend pas.
    if(c && OPS[c] && c !== CODE_ARRET_A_PRECISER && ['01','86','87','89','90'].indexOf(c) === -1) der = s;
  });
  if(!der) return null;
  const code = String(der.operation_code).trim();
  const cat = String((OPS[code] && OPS[code].category) || der.operation_category || '').toLowerCase();
  if(cat === 'production') return {code:'03', label:opLabel('03','Production')};
  if(opOutilType(code) || opFormulaire(code)) return null;
  const op = {code, label:opLabel(code, String(der.operation||'').replace(/^\s*\d+\s*-?\s*/,'') || code)};
  if(CODES_COMMENTAIRE_OBLIGATOIRE[code] && der.commentaire) op.commentaire = der.commentaire;
  return op;
}

function relaisOuvrir(){
  fabPauseAutoRefresh(300000);
  set({showRelais:true, relaisEtape:'choix', relaisOps:null, relaisVers:null, relaisCode:'',
       relaisCompteur:'', relaisBusy:false, relaisErreur:'', relaisPas:null, relaisVerifie:false,
       finCompteurConfirme:null});
  const mid = relaisMachineId();
  apiFetch('/api/fabrication/relais/operateurs'+(mid?'?machine_id='+encodeURIComponent(mid):''))
    .then(d=>{ if(S.showRelais) fabRenderPreserveUi({relaisOps:(d && d.operateurs) || []}); })
    .catch(e=>{ if(S.showRelais) fabRenderPreserveUi({relaisOps:[], relaisErreur:e.message}); });
}

function relaisFermer(){
  if(S.relaisBusy) return;
  // Code vérifié mais relais pas mené au bout : la session préparée part.
  if(S.relaisVerifie) apiFetch('/api/fabrication/relais',{method:'DELETE'}).catch(()=>{});
  fabPauseAutoRefresh(5000);
  set({showRelais:false, relaisCode:'', relaisVerifie:false, relaisPas:null});
}

async function relaisLancer(){
  if(S.relaisBusy) return;
  const vers = S.relaisVers;
  if(!vers){ set({relaisEtape:'choix'}); return; }
  if(!String(S.relaisCode||'')){ set({relaisErreur:'Code de '+vers.nom+' requis.'}); return; }
  // Même contrôle du compteur qu'en fin de production (relevé précédent,
  // plafond, vitesse) ; la confirmation d'un relevé suspect relance ici.
  S.metrageFinVal = S.relaisCompteur;
  const compteur = finValiderCompteur(relaisLancer);
  if(compteur === null) return;

  const dos = relaisDossier();
  const mid = relaisMachineId();
  const reprise = relaisOpAReprendre();
  const pas = [
    {cle:'verif', label:'Code de '+vers.nom},
    {cle:'89', label:'89 Fin de production · à reprendre'},
    {cle:'87', label:'87 Départ personnel · '+(S.operateur||'')},
    {cle:'bascule', label:'Connexion de '+vers.nom},
    {cle:'86', label:'86 Arrivée personnel · '+vers.nom},
    {cle:'01', label:'01 '+opLabel('01','Démarrer un dossier')+' · '+dos.reference},
  ];
  if(reprise) pas.push({cle:'reprise', label:reprise.code+' '+reprise.label});
  pas.forEach(p=>{ p.etat = 'attente'; });
  fabRenderPreserveUi({relaisBusy:true, relaisErreur:'', relaisPas:pas});

  const marquer = (cle, etat) => {
    const p = pas.find(x=>x.cle===cle); if(p) p.etat = etat;
    fabRenderPreserveUi({relaisPas:pas.slice()});
  };
  // Une seconde d'écart entre deux saisies, à partir du clic : l'ordre des
  // lignes ne dépend jamais de leur id, et les durées restent nulles.
  let derniere = 0;
  const heure = () => {
    derniere = Math.max(Math.floor(Date.now()/1000), derniere + 1);
    const d = new Date(derniere * 1000);
    const pad = n => String(n).padStart(2,'0');
    return d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate())
      +'T'+pad(d.getHours())+':'+pad(d.getMinutes())+':'+pad(d.getSeconds());
  };
  const saisir = body => apiFetch('/api/fabrication/saisie',{
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify(Object.assign({date_operation: heure(), machine: S.machine ? S.machine.nom : null},
                                       mid ? {machine_id: mid} : {}, body)),
  });
  const dossierChamps = () => {
    const b = {no_dossier: dos.reference, client: dos.client||'', designation: dos.description||''};
    if(dos.fictif || isFictifDossierRef(dos.reference)){
      b.dossier_fictif = true;
      b.numero_of_fictif = fictifOfDisplay(dos.reference||dos.numero_of||'');
      b.designation = 'Dossier hors planning';
    }
    return b;
  };

  let cle = 'verif';
  let bascule = false;
  try{
    marquer('verif','cours');
    await apiFetch('/api/fabrication/relais/verifier',{
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({vers_user_id: vers.id, code: S.relaisCode, machine_id: mid}),
    });
    S.relaisVerifie = true;
    S.relaisCode = '';
    marquer('verif','ok');

    cle = '89'; marquer(cle,'cours');
    try{ if(window.MysifaAlerts && window.MysifaAlerts.flushOpenAcks) await window.MysifaAlerts.flushOpenAcks(); }catch(_){}
    await saisir(Object.assign(dossierChamps(), {operation:'89 - Fin de production', fin_dossier:false,
                                                  metrage_fin: compteur}));
    marquer(cle,'ok');

    cle = '87'; marquer(cle,'cours');
    await saisir({operation:'87 - Départ personnel'});
    marquer(cle,'ok');

    cle = 'bascule'; marquer(cle,'cours');
    await apiFetch('/api/fabrication/relais/basculer',{
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({machine_id: mid, no_dossier: dos.reference, compteur}),
    });
    bascule = true; S.relaisVerifie = false;
    marquer(cle,'ok');

    cle = '86'; marquer(cle,'cours');
    await saisir({operation:'86 - Arrivée personnel'});
    marquer(cle,'ok');

    cle = '01'; marquer(cle,'cours');
    // Les bobines montées restent : le dossier continue sur la même machine.
    await saisir(Object.assign(dossierChamps(), {operation:'01 - '+opLabel('01','Démarrer un dossier'),
                                                  metrage_debut: compteur, bobines_montees:{retirer:[]}}));
    marquer(cle,'ok');

    if(reprise){
      cle = 'reprise'; marquer(cle,'cours');
      const b = Object.assign(dossierChamps(), {operation: reprise.code+' - '+reprise.label});
      if(reprise.commentaire) b.commentaire = reprise.commentaire;
      await saisir(b);
      marquer(cle,'ok');
    }
    fabRenderPreserveUi({relaisEtape:'fait'});
    setTimeout(()=>location.reload(), 1400);
  }catch(e){
    marquer(cle,'erreur');
    S.relaisBusy = false;
    const msg = (e && e.message) || 'Erreur';
    if(cle === 'verif'){
      // Rien n'a été saisi : on reste sur l'écran du code.
      fabRenderPreserveUi({relaisErreur: msg, relaisPas:null, relaisCode:''});
      setTimeout(()=>{ const el = document.getElementById('relais-code'); if(el) el.focus(); }, 0);
      return;
    }
    fabRenderPreserveUi({relaisEtape:'erreur', relaisErreur: msg,
      relaisBascule: bascule});
  }
}

function renderRelaisModal(){
  const etape = S.relaisEtape || 'choix';
  const dos = relaisDossier() || {};
  const titre = h('div',{className:'fab-modal-title'},'Passer la main');
  const sous = h('div',{className:'fab-modal-sub'},
    'Dossier ', h('strong',null, fabDossierRefLabel(dos)),
    S.machine && S.machine.nom ? ' · '+S.machine.nom : '');
  const erreur = S.relaisErreur ? h('div',{className:'fab-field-hint',
    style:{color:'var(--danger)',fontWeight:'700',marginTop:'8px'}}, S.relaisErreur) : null;
  let corps, boutons;

  if(S.relaisPas && (S.relaisBusy || etape==='fait' || etape==='erreur')){
    const puce = {attente:'·', cours:'…', ok:'✓', erreur:'×'};
    const coul = {attente:'var(--muted)', cours:'var(--accent)', ok:'var(--success)', erreur:'var(--danger)'};
    corps = h('div',null,
      ...S.relaisPas.map(p=>h('div',{style:{display:'flex',gap:'10px',alignItems:'center',
          padding:'8px 0',borderBottom:'1px solid var(--border)',fontSize:'14px',
          color: p.etat==='attente' ? 'var(--muted)' : 'var(--text)'}},
        h('span',{style:{width:'18px',textAlign:'center',fontWeight:'800',color:coul[p.etat]}}, puce[p.etat]),
        h('span',null,p.label))),
      etape==='fait' ? h('div',{style:{marginTop:'12px',fontWeight:'700',color:'var(--success)'}},
        'Main passée à '+(S.relaisVers ? S.relaisVers.nom : '')+'.') : null,
      etape==='erreur' ? h('div',{className:'fab-field-hint',style:{color:'var(--danger)',fontWeight:'700',marginTop:'12px'}},
        S.relaisErreur+' — les étapes cochées sont enregistrées. '
        +(S.relaisBascule ? (S.relaisVers ? S.relaisVers.nom : 'Le nouveau conducteur')+' est connecté : terminer à la main.'
                          : 'Terminer à la main.')) : null);
    boutons = etape==='erreur'
      ? [h('button',{className:'fab-btn fab-btn-primary',onClick:()=>location.reload()},'Recharger')]
      : [];
  } else if(etape === 'choix'){
    const ops = S.relaisOps;
    corps = h('div',null,
      h('div',{style:{fontWeight:'800',fontSize:'15px',color:'var(--text)',marginBottom:'10px'}},
        'Qui reprend la machine ?'),
      ops == null ? h('div',{className:'fab-field-hint'},'Chargement…')
      : !ops.length ? h('div',{className:'fab-field-hint'},'Aucun autre conducteur au Planning RH.')
      : h('div',{style:{maxHeight:'55vh',overflowY:'auto'}},
          ...[['machine','Sur la machine aujourd\'hui'],['conducteur','Autres conducteurs'],['renfort','Renfort']].map(([g,titreG])=>{
            const liste = ops.filter(o=>o.groupe===g);
            if(!liste.length) return null;
            return h('div',{style:{marginBottom:'12px'}},
              h('div',{style:{fontSize:'11px',fontWeight:'700',letterSpacing:'.5px',textTransform:'uppercase',
                color: g==='machine' ? 'var(--accent)' : 'var(--muted)',margin:'0 0 6px'}}, titreG),
              h('div',{style:{display:'grid',gridTemplateColumns:'repeat(auto-fill,minmax(170px,1fr))',gap:'8px'}},
                ...liste.map(o=>h('button',{type:'button',className:'fab-btn',
                    style:{background: g==='machine' ? 'var(--accent-bg)' : 'var(--bg)',
                           border:'1px solid '+(g==='machine' ? 'var(--accent)' : 'var(--border)'),
                           color:'var(--text)',justifyContent:'flex-start',fontWeight:'700'},
                    onClick:()=>{
                      set({relaisVers:o, relaisEtape:'code', relaisErreur:'', relaisCode:''});
                      setTimeout(()=>{ const el = document.getElementById('relais-code'); if(el) el.focus(); }, 0);
                    }}, o.nom))));
          })),
      erreur);
    boutons = [h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',onClick:relaisFermer},'Annuler')];
  } else {
    const vers = S.relaisVers || {};
    const code = h('input',{type:'password',id:'relais-code',autocomplete:'off',
      placeholder:'Code de '+vers.nom});
    code.value = S.relaisCode || '';
    code.addEventListener('input', e=>{ S.relaisCode = e.target.value; });
    code.addEventListener('keydown', e=>{ if(e.key==='Enter'){ e.preventDefault();
      const c = document.getElementById('relais-compteur'); if(c && !c.value) c.focus(); else relaisLancer(); } });
    const machine = S.machine;
    if(!S.releveMachinePour) chargerDernierReleve();
    const cpt = champCompteur({id:'relais-compteur', valeur:S.relaisCompteur, auto:true,
      reference: machine ? machine.dernier_metrage : null, plafond: plafondCompteur(),
      onInput:v=>{ S.relaisCompteur = v; }});
    const reprise = relaisOpAReprendre();
    corps = h('div',null,
      h('div',{style:{display:'flex',alignItems:'center',gap:'8px',marginBottom:'12px'}},
        h('span',{style:{fontSize:'14px',color:'var(--text2)'}},'Reprend : '),
        h('strong',{style:{fontSize:'15px'}}, vers.nom),
        h('button',{type:'button',className:'fab-btn fab-btn-muted fab-btn-sm',style:{marginLeft:'auto',background:'var(--bg)'},
          onClick:()=>set({relaisEtape:'choix', relaisErreur:'', relaisCode:''})},'Changer')),
      h('div',{className:'fab-field'}, h('label',null,'Code de '+vers.nom), code),
      h('div',{className:'fab-field'},
        h('label',null,'Compteur machine actuel, en mètres — obligatoire'), cpt),
      h('div',{className:'fab-field-hint',style:{lineHeight:'1.6'}},
        'Enregistré : fin de production (dossier à reprendre) et départ de '+(S.operateur||'vous')
        +', puis arrivée de '+vers.nom+', démarrage du dossier'
        +(reprise ? ' et '+reprise.code+' '+reprise.label : '')+'.'),
      erreur);
    boutons = [
      h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',onClick:relaisFermer},'Annuler'),
      h('button',{className:'fab-btn fab-btn-primary',onClick:relaisLancer},
        svgIcon('users',15),' Passer la main'),
    ];
  }

  return h('div',{className:'fab-modal-overlay',onClick:(e)=>{ if(e.target===e.currentTarget) relaisFermer(); }},
    h('div',{className:'fab-modal',style:{maxWidth:'560px'}},
      titre, sous, h('div',{style:{marginTop:'12px'}}, corps),
      boutons.length ? h('div',{className:'fab-modal-btns'}, ...boutons) : null));
}

function renderAnnulerDossierBtn(){
  return h('button',{
    className:'fab-btn fab-btn-danger fab-btn-sm',
    title:'Annuler ce dossier et le remettre en attente au planning',
    onClick:openAnnulModal
  }, svgIcon('refresh-ccw',14),' Annuler le dossier');
}

async function openAnnulModal(){
  set({showAnnulModal:true, annulMotif:'', annulMetrage:'', annulCtx:null, annulLoading:true});
  fabPauseAutoRefresh(60000);
  try{
    let url = '/api/fabrication/annulation-contexte';
    const mid = S.adminMachineId || S.wantedMachineId;
    if(mid) url += '?machine_id='+encodeURIComponent(mid);
    const ctx = await apiFetch(url);
    set({annulCtx:ctx, annulLoading:false});
  }catch(err){
    showToast('Erreur : '+err.message,'danger');
    set({showAnnulModal:false, annulLoading:false});
  }
}

async function submitAnnulation(){
  const motif = String(S.annulMotif||'').trim();
  if(motif.length<5){
    showToast('Indiquez la raison de l\'annulation (5 caracteres minimum)','danger');
    return;
  }
  const ctx = S.annulCtx;
  if(!ctx || !ctx.annulable){
    showToast(((ctx&&ctx.raison)||'Annulation impossible'),'danger');
    return;
  }
  // Metrage : memes garde-fous que la saisie Fin de production.
  const rawM = String(S.annulMetrage||'').trim().replace(',','.');
  const mFin = rawM ? parseFloat(rawM) : null;
  const attenduM = (ctx.metrage_debut!=null || ctx.dernier_metrage!=null);
  if(attenduM && (mFin===null || isNaN(mFin))){
    showToast('Relevez le compteur machine avant de confirmer','danger');
    return;
  }
  if(mFin!==null && !isNaN(mFin)){
    if(ctx.dernier_metrage!=null && mFin < ctx.dernier_metrage){
      showToast('Metrage invalide : le compteur etait a '
        +Math.round(ctx.dernier_metrage).toLocaleString('fr-FR')
        +' m — valeur saisie trop petite','danger');
      return;
    }
    if(ctx.metrage_debut!=null && mFin < ctx.metrage_debut){
      showToast('Metrage fin ('+Math.round(mFin).toLocaleString('fr-FR')
        +' m) inferieur au debut de production ('
        +Math.round(ctx.metrage_debut).toLocaleString('fr-FR')+' m)','danger');
      return;
    }
  }
  set({loading:true});
  try{
    const body = {motif: motif, no_dossier: ctx.no_dossier, date_operation: nowIsoLocal()};
    if(mFin!==null && !isNaN(mFin)) body.metrage_fin = mFin;
    const mid = S.adminMachineId || S.wantedMachineId;
    if(mid) body.machine_id = mid;
    const r = await apiFetch('/api/fabrication/annuler-dossier',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body: JSON.stringify(body),
    });
    if(r && r.success){
      let msg = 'Dossier '+r.no_dossier+' annule — '+r.saisies_annulees+' saisie'
        +(r.saisies_annulees>1?'s':'')+' annulee'+(r.saisies_annulees>1?'s':'');
      if(r.metrage_consomme!=null)
        msg += ' · '+Math.round(r.metrage_consomme).toLocaleString('fr-FR')+' m consommes';
      showToast(msg);
      try { if(window.MysifaAlerts && typeof window.MysifaAlerts.refresh==='function') window.MysifaAlerts.refresh(); } catch(_){}
    }
    Object.assign(S,{showAnnulModal:false, annulMotif:'', annulMetrage:'', annulCtx:null});
  }catch(err){
    showToast('Erreur : '+err.message,'danger');
  }finally{
    fabPauseAutoRefresh(10000);
    Object.assign(S,{loading:false});
    await loadSession({noRender:true, silent:true});
    render();
  }
}

function renderAnnulModal(){
  const ctx = S.annulCtx;
  const ta = h('textarea',{
    id:'fab-annul-motif',
    placeholder:'Ex : bobine matiere manquante, cliche non conforme, OF incomplet...',
    rows:'3',
  });
  ta.value = S.annulMotif||'';
  ta.addEventListener('input',e=>{ S.annulMotif = e.target.value; });
  setTimeout(()=>document.getElementById('fab-annul-motif')?.focus(),60);

  const close = ()=>set({showAnnulModal:false, annulMotif:'', annulMetrage:'', annulCtx:null});

  const metInp = h('input',{type:'number',placeholder:'Ex: 15200',step:'1',min:'0',
    id:'fab-annul-metrage',style:{textAlign:'right'}});
  metInp.value = S.annulMetrage||'';
  metInp.addEventListener('input',e=>{ S.annulMetrage = e.target.value; });

  let corps;
  if(S.annulLoading){
    corps = h('div',{className:'fab-modal-sub'},'Verification du dossier en cours...');
  }else if(!ctx || !ctx.annulable){
    corps = h('div',{className:'fab-alert fab-alert-warn',style:{marginTop:'4px'}},
      svgIcon('alert',14),
      ((ctx&&ctx.raison)||'Annulation impossible'));
  }else{
    corps = h('div',null,
      h('div',{className:'fab-modal-sub'},
        'Dossier : ', h('strong',null, ctx.no_dossier||'—'),
        ctx.client ? (' — '+ctx.client) : '',
        ctx.machine ? h('span',{style:{color:'var(--muted)'}}, ' · '+ctx.machine) : null
      ),
      h('div',{style:{
        margin:'10px 0 4px 0',padding:'10px 12px',borderRadius:'10px',
        background:'rgba(248,113,113,.10)',border:'1px solid rgba(248,113,113,.35)',
        fontSize:'12.5px',lineHeight:'1.6',color:'var(--text2)',
      }},
        h('strong',{style:{color:'var(--text)'}},
          ctx.nb_saisies+' saisie'+(ctx.nb_saisies>1?'s':'')+' vont etre annulee'
          +(ctx.nb_saisies>1?'s':'')+'.'),
        h('br'),
        'Le dossier repartira en attente dans le planning de production, ',
        'avec un badge Annule et votre motif. Le temps passe et le metrage ',
        'consomme restent comptes dans les statistiques machine.'
      ),
      (ctx.nb_production>0) ? h('div',{className:'fab-alert fab-alert-warn',
        style:{marginBottom:'10px'}},
        svgIcon('alert',14),
        ctx.nb_production+' saisie'+(ctx.nb_production>1?'s':'')+' de production reelle'
        +(ctx.nb_production>1?' ont':' a')+' deja ete enregistree'
        +(ctx.nb_production>1?'s':'')+' sur ce dossier.'
      ) : null,
      (ctx.metrage_debut!=null || ctx.dernier_metrage!=null) ? h('div',{className:'fab-field'},
        h('label',null,(function(){
          let lbl = 'Metrage total de la machine — compteur a l\'annulation, en metres';
          if(ctx.metrage_debut!=null)
            lbl += '  (debut du dossier : '
              +Math.round(ctx.metrage_debut).toLocaleString('fr-FR')+' m)';
          else if(ctx.dernier_metrage!=null)
            lbl += '  (dernier enregistre : '
              +Math.round(ctx.dernier_metrage).toLocaleString('fr-FR')+' m)';
          return lbl;
        })()),
        metInp
      ) : null,
      h('div',{className:'fab-field'},
        h('label',null,'Raison de l\'annulation (obligatoire)'),
        ta
      )
    );
  }

  return h('div',{className:'fab-modal-overlay',onClick:(e)=>{if(e.target===e.currentTarget)close();}},
    h('div',{className:'fab-modal'},
      h('div',{className:'fab-modal-title'}, svgIcon('refresh-ccw',18),' Annuler le dossier'),
      corps,
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-muted fab-btn-sm', onClick:close},'Retour'),
        h('button',{
          className:'fab-btn fab-btn-danger',
          disabled: S.annulLoading || !ctx || !ctx.annulable,
          onClick: submitAnnulation
        }, svgIcon('check',15),' Confirmer l\'annulation')
      )
    )
  );
}

/* ── Op trigger logic ────────────────────────────────────────── */
/* Codes dont le libelle ne suffit pas : la saisie n'existe pas sans sa raison.
 * `quoi` sert d'invite — une question fermee ramene une reponse utilisable,
 * « Precisez » ramene « RAS ». */
const CODES_COMMENTAIRE_OBLIGATOIRE = {
  '50': {quoi:"Précisez la raison de l'arrêt", exemple:'Ex. panne moteur, bourrage…'},
  '64': {quoi:"Qu'est-ce qui a été fait, et par qui ?",
         exemple:'Ex. réglage tension bande par le service maintenance'},
};

function handleOpTrigger(code, label, cat){
  // Opérations nécessitant une action spéciale
  if(code==='01'){
    // Début dossier → picker dossier
    _pickerHi = -1;
    set({showDossierPicker:true, _pendingPickerOp:{code,label}, pickerQuery:'', dossiers:[]});
    loadDossiers();
    return;
  }
  if(code==='89'){
    // Fin dossier → modal metrage + étiquettes + info prod
    set(Object.assign({showFinModal:true, metrageFinVal:'', nbEtiquettes:''}, finReinitialiser()));
    // Une info prod peut déjà exister — saisie en Traçabilité avant le
    // lancement, ou par le conducteur du poste précédent. On la relit pour
    // que l'opérateur complète au lieu d'écraser sans le savoir.
    S.finMontees = null;
    loadInfoProdDossier();
    loadNbMatieresDossier();
    loadCalageCloture();
    return;
  }
  // Sur les dix-neuf codes d'arret, dix-sept se decrivent tout seuls : « Casse
  // bande », « Probleme UV1 » disent deja ce qui s'est passe. Deux ne disent
  // rien sans une phrase — c'est a ceux-la, et a eux seuls, qu'on demande un
  // commentaire. Exiger un texte partout ferait taper « RAS » partout, et on
  // aurait perdu la seule chose que ce champ apporte.
  // Opération de maintenance : intervention, machine, date et commentaire
  // d'abord, enregistrés dans MyMaintenance ; la saisie part ensuite, avec
  // l'intervention en commentaire. Annuler n'enregistre rien. C'est l'attribut
  // `formulaire` du code (Paramètres › Opérations) qui décide, pas son numéro.
  if(opFormulaire(code)==='maintenance' && window.MySifaMaintSaisie){
    void ouvrirOperationMaintenance(code, label);
    return;
  }
  // Changement de laize : comme un changement d'outil, la saisie part au
  // clic et triggerOp ouvre le formulaire (compteur, laize montée) derrière.
  if(opFormulaire(code)==='changement_laize'){
    triggerOp(code, label);
    return;
  }
  // Changement d'outil : la saisie part tout de suite (l'heure du clic est la
  // bonne), et triggerOp ouvre le formulaire sur la reponse du serveur.
  if(opOutilType(code)){
    triggerOp(code, label);
    return;
  }
  if(CODES_COMMENTAIRE_OBLIGATOIRE[code]){
    set({showOpCommentModal:true, opCommentOp:{code:code, label:label}, opCommentTxt:''});
    return;
  }
  if(code==='86'||code==='87'||code==='88'||code==='03'){
    // Actions directes
    triggerOp(code, label);
    return;
  }
  // Toutes les autres : direct
  if(['arret','calage','appro','nettoyage','pause','technique'].includes(cat)){
    triggerOp(code, label);
    return;
  }
  triggerOp(code, label);
}

/* ── Main table ──────────────────────────────────────────────── */
/* ── Tab navigation ──────────────────────────────────────────── */
async function switchFabTab(tab){
  // L'adresse (?onglet=) suit l'écran : static/fabrication_url.js.
  if(tab!=='traca' && S.tracaScanning) tracaStopCamera();
  set({fabTab:tab});
  if(tab==='traca'){
    await loadFournisseursFSC();
    const refCourante = S.dossier && S.dossier.reference ? String(S.dossier.reference) : '';
    if(S.tracaMatieres.length===0 || S.tracaMatieresPour !== refCourante) await loadMatieres();
  }
  if(tab==='of'){
    await loadOfImports();
    // Pré-charger les fiches si sous-onglet actif
    if(S.ofSubTab==='fiche') await loadFiches();
  }
  if(tab==='stats'){
    await loadStockProduction();
  }
  // Machines proposées pour une opération de maintenance (onglet Qualité).
  if((tab==='qualite' || tab==='aide') && !(S.machines || []).length) await loadMachines();
  // Tests qualité à la demande : relus à chaque entrée dans l'onglet.
  if(tab==='qualite') S.testsQualite = null;
}

var FAB_VALID_TABS=['saisie','print','traca','qualite','of','stats','aide','direct'];
function _readFabTab(){
  try{var h=(location.hash||'').replace(/^#/,'').trim();
    if(FAB_VALID_TABS.indexOf(h)!==-1)return h;}catch(e){}
  return 'saisie';
}
window.addEventListener('hashchange',function(){try{var t=_readFabTab();if(t!==S.fabTab)set({fabTab:t});}catch(e){}});
async function loadDossierStats(){
  const ref = S.dossier && (S.dossier.reference || S.dossier.no_dossier);
  if(!ref){
    set({dossierStats:null, dossierStatsLoading:false});
    return;
  }
  set({dossierStatsLoading:true});
  try{
    // Le numero de dossier porte un slash dans la moitie des cas : en
    // parametre de requete, il ne peut pas casser le routage.
    const d = await apiFetch('/api/fabrication/dossier-stats?no_dossier='+encodeURIComponent(ref));
    set({dossierStats:d, dossierStatsLoading:false});
  }catch(e){
    set({dossierStats:{_err: e.message || 'Erreur de chargement'}, dossierStatsLoading:false});
  }
}

/* ── Import OF PDF ───────────────────────────────────────────── */
const OF_FIELD_LABELS = {
  of_numero:'OF n°', date_creation:'Date création', delai_client:'Délai client',
  reference:'Référence', machine:'Machine', laize:'Laize', format:'Format',
  matiere:'Matière', ref_matiere:'Réf. matière', glassine:'Glassine',
  ref_adhesif:'Réf. adhésif', qte_adhesif_g:'Qté adhésif (g)', qte_adhesif_kg:'Qté adhésif (kg)',
  adhesif_label:'Adhésif', qte_au_mille:'Quantité au mille', nb_levees:'Nb levées',
  qte_etiquettes:'Qté étiquettes', qte_bobines:'Qté bobines', metrage:'Métrage',
  conditionnement:'Conditionnement', tolerance:'Tolérance', cartons_type:'Type cartons',
  nb_cartons:'Nb cartons', mandrins_dia:'Mandrins dia.', mandrin_longueur:'Mandrin long.',
  nb_mandrins:'Nb mandrins', nb_tubes:'Nb tubes', bobinettes_completes:'Bobinettes complètes',
  outil_1_forme:'Outil 1 — forme', outil_1_numero:'Outil 1 — n°', outil_1_angle:'Outil 1 — angle',
  outil_1_mag:'Outil 1 — mag.', outil_1_cp:'Outil 1 — CP', outil_1_hauteur:'Outil 1 — hauteur',
  outil_1_fournisseur:'Outil 1 — fournisseur', outil_2_forme:'Outil 2 — forme',
  outil_2_numero:'Outil 2 — n°', outil_2_angle:'Outil 2 — angle', outil_2_cp:'Outil 2 — CP',
  outil_alt_forme:'Outil alt. — forme', outil_alt_numero:'Outil alt. — n°',
  outil_alt_angle:'Outil alt. — angle', outil_alt_fournisseur:'Outil alt. — fournisseur',
};

function canAccessOfTab(){
  const r = S.user && S.user.role;
  return (r==='superadmin' || r==='direction' || r==='administration' || r==='administration_ventes' || r==='administration_technique');
}

function ofStatutLabel(lie){
  return lie ? 'Lié' : 'Non lié';
}

function ofStatutClass(lie){
  return lie ? 'fab-of-statut fab-of-statut--lie' : 'fab-of-statut fab-of-statut--nonlie';
}

async function loadOfImports(){
  set({ofImportsLoading:true});
  try{
    const q      = encodeURIComponent(S.ofSearch||'');
    const offset = (S.ofPage||0) * 50;
    const url    = `/api/of/list?limit=50&offset=${offset}${q?'&q='+q:''}`;
    const data   = await apiFetch(url);
    set({
      ofImports:       Array.isArray(data.rows) ? data.rows : [],
      ofTotal:         data.total || 0,
      ofImportsLoading: false,
    });
  }catch(e){
    set({ofImportsLoading:false});
    showToast(e.message||'Erreur chargement des OF','danger');
  }
}

async function loadFiches(){
  set({fichesLoading:true});
  try{
    const q      = encodeURIComponent(S.ficheSearch||'');
    const offset = (S.fichePage||0)*50;
    const url    = `/api/fiches-techniques/list?limit=50&offset=${offset}${q?'&q='+q:''}`;
    const data   = await apiFetch(url);
    set({fiches: Array.isArray(data.rows)?data.rows:[], ficheTotal:data.total||0, fichesLoading:false});
  }catch(e){
    set({fichesLoading:false});
    showToast(e.message||'Erreur chargement fiches techniques','danger');
  }
}

function openFicheEditModal(row){
  fabPauseAutoRefresh(120000);
  set({ficheEditModal:{...row}});
  renderFicheEditModal();
}
function closeFicheEditModal(){
  set({ficheEditModal:null});
  const mr=document.getElementById('mroot');
  if(mr) mr.innerHTML='';
}
async function saveFicheEdit(){
  const m=S.ficheEditModal;
  if(!m) return;
  const payload={
    reference:       document.getElementById('fce-ref')?.value.trim()||null,
    designation:     document.getElementById('fce-desig')?.value.trim()||null,
    client:          document.getElementById('fce-client')?.value.trim()||null,
    format:          document.getElementById('fce-format')?.value.trim()||null,
    eti_laize:       parseFloat(document.getElementById('fce-laize')?.value)||null,
    support:         document.getElementById('fce-matiere')?.value.trim()||null,
    adhesif:         document.getElementById('fce-adhesif')?.value.trim()||null,
    conditionnement: document.getElementById('fce-cond')?.value.trim()||null,
    notes:           document.getElementById('fce-notes')?.value.trim()||null,
  };
  try{
    await apiFetch('/api/fiches-techniques/'+m.id,{method:'PATCH',body:JSON.stringify(payload)});
    showToast('Fiche mise à jour.','success');
    closeFicheEditModal();
    await loadFiches();
  }catch(e){
    showToast(e.message||'Erreur mise à jour.','danger');
  }
}
function renderFicheEditModal(){
  const mr=document.getElementById('mroot');
  if(!mr) return;
  const m=S.ficheEditModal;
  if(!m){mr.innerHTML='';return;}
  function field(id,label,val,type='text'){
    return `<div style="margin-bottom:12px">
      <label style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);display:block;margin-bottom:5px">${label}</label>
      <input id="${id}" type="${type}" value="${escAttr(String(val||''))}"
        style="width:100%;background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:10px 14px;color:var(--text);font-size:13px;font-family:inherit;outline:none;box-sizing:border-box"
        onfocus="this.style.borderColor='var(--accent)'" onblur="this.style.borderColor='var(--border)'">
    </div>`;
  }
  const overlay=document.createElement('div');
  overlay.className='fab-modal-overlay';
  overlay.onclick=(e)=>{if(e.target===e.currentTarget)closeFicheEditModal();};
  overlay.innerHTML=`
    <div class="fab-modal" onclick="event.stopPropagation()" style="max-width:560px;width:100%">
      <div class="fab-modal-title">Modifier la fiche technique</div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:0 16px">
        ${field('fce-ref',    'Référence',      m.reference)}
        ${field('fce-desig',  'Désignation',    m.designation)}
        ${field('fce-client', 'Client',         m.client)}
        ${field('fce-format', 'Format',         m.format)}
        ${field('fce-laize',  'Laize eti. (mm)', m.eti_laize,'number')}
        ${field('fce-matiere','Support',         m.support||m.matiere)}
        ${field('fce-adhesif','Adhésif',         m.adhesif)}
        ${field('fce-cond',   'Conditionnement', m.conditionnement)}
      </div>
      ${field('fce-notes','Notes',m.notes)}
      <div class="fab-modal-btns">
        <button class="fab-btn fab-btn-ghost" onclick="closeFicheEditModal()">Annuler</button>
        <button class="fab-btn fab-btn-accent" onclick="saveFicheEdit()">Enregistrer</button>
      </div>
    </div>`;
  mr.innerHTML='';
  mr.appendChild(overlay);
}

function openOfEditModal(row){
  fabPauseAutoRefresh(120000);
  set({ofEditModal: {...row}});
  renderOfEditModal();
}

function closeOfEditModal(){
  set({ofEditModal:null});
  const mr = document.getElementById('mroot');
  if(mr) mr.innerHTML='';
}
window.closeOfEditModal = closeOfEditModal;

async function saveOfEdit(){
  const m = S.ofEditModal;
  if(!m) return;
  const payload = {
    of_numero:       document.getElementById('ofe-numero')?.value.trim()||null,
    reference:       document.getElementById('ofe-reference')?.value.trim()||null,
    machine:         document.getElementById('ofe-machine')?.value.trim()||null,
    delai_client:    document.getElementById('ofe-delai')?.value.trim()||null,
    format:          document.getElementById('ofe-format')?.value.trim()||null,
    date_creation:   document.getElementById('ofe-date')?.value.trim()||null,
    qte_etiquettes:  parseFloat(document.getElementById('ofe-qte')?.value)||null,
    qte_bobines:     parseFloat(document.getElementById('ofe-bobines')?.value)||null,
    metrage:         parseInt(document.getElementById('ofe-metrage')?.value)||null,
    matiere:         document.getElementById('ofe-matiere')?.value.trim()||null,
    conditionnement: document.getElementById('ofe-cond')?.value.trim()||null,
    outil_1_numero:  document.getElementById('ofe-outil')?.value.trim()||null,
    nb_mandrins:     parseInt(document.getElementById('ofe-mandrins')?.value)||null,
    nb_cartons:      parseInt(document.getElementById('ofe-cartons')?.value)||null,
    nb_tubes:        parseInt(document.getElementById('ofe-tubes')?.value)||null,
  };
  try{
    await apiFetch('/api/of/'+m.id, {method:'PATCH', body:JSON.stringify(payload)});
    showToast('OF mis à jour.','success');
    closeOfEditModal();
    await loadOfImports();
  }catch(e){
    showToast(e.message||'Erreur lors de la mise à jour.','danger');
  }
}
window.saveOfEdit = saveOfEdit;

function renderOfEditModal(){
  const mr = document.getElementById('mroot');
  if(!mr) return;
  const m = S.ofEditModal;
  if(!m){ mr.innerHTML=''; return; }

  function field(id, label, val, type='text'){
    return `<div style="margin-bottom:12px">
      <label style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);display:block;margin-bottom:5px">${label}</label>
      <input id="${id}" type="${type}" value="${escAttr(String(val||''))}"
        style="width:100%;background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:10px 14px;color:var(--text);font-size:13px;font-family:inherit;outline:none;box-sizing:border-box"
        onfocus="this.style.borderColor='var(--accent)'" onblur="this.style.borderColor='var(--border)'">
    </div>`;
  }

  const overlay = document.createElement('div');
  overlay.className = 'fab-modal-overlay';
  overlay.onclick = (e)=>{ if(e.target===e.currentTarget) closeOfEditModal(); };
  overlay.innerHTML = `
    <div class="fab-modal" onclick="event.stopPropagation()" style="max-width:520px;width:100%">
      <div class="fab-modal-title">Modifier l'OF</div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:0 16px">
        ${field('ofe-numero',   'OF n°',           m.of_numero)}
        ${field('ofe-reference','Référence',        m.reference)}
        ${field('ofe-date',     'Date création',    (m.date_creation||'').slice(0,10), 'date')}
        ${field('ofe-delai',    'Délai client',     m.delai_client)}
        ${field('ofe-machine',  'Machine',          m.machine)}
        ${field('ofe-format',   'Format',           m.format)}
        ${field('ofe-matiere',  'Matière',          m.matiere)}
        ${field('ofe-cond',     'Conditionnement',  m.conditionnement)}
        ${field('ofe-outil',    'N° plaque',        m.outil_1_numero)}
        ${field('ofe-qte',      'Qté étiquettes',   m.qte_etiquettes, 'number')}
        ${field('ofe-bobines',  'Qté bobines',      m.qte_bobines, 'number')}
        ${field('ofe-metrage',  'Métrage',          m.metrage, 'number')}
        ${field('ofe-mandrins', 'Nb mandrins',      m.nb_mandrins, 'number')}
        ${field('ofe-cartons',  'Nb cartons',       m.nb_cartons, 'number')}
        ${field('ofe-tubes',    'Nb tubes',         m.nb_tubes, 'number')}
      </div>
      <div class="fab-modal-btns">
        <button class="fab-btn fab-btn-ghost" onclick="closeOfEditModal()">Annuler</button>
        <button class="fab-btn fab-btn-accent" onclick="saveOfEdit()">Enregistrer</button>
      </div>
    </div>`;
  mr.innerHTML='';
  mr.appendChild(overlay);
}

function openOfImportModal(){
  fabPauseAutoRefresh(120000);
  set({ofImportModal:{step:1, file:null, parsed:null, parsing:false}});
  renderOfImportModal();
}

function closeOfImportModal(){
  const mr = document.getElementById('mroot');
  if(mr) mr.innerHTML = '';
  set({ofImportModal:null});
}

async function ofHandlePdfFile(file){
  if(!file || !/\.pdf$/i.test(file.name||'')){
    showToast('Fichier PDF requis.','danger');
    return;
  }
  set({ofImportModal:{step:1, file, parsed:null, parsing:true}});
  renderOfImportModal();
  const fd = new FormData();
  fd.append('file', file);
  try{
    const parsed = await fetch('/api/of/parse',{method:'POST',credentials:'include',body:fd})
      .then(async r=>{
        if(r.status===401){ window.location.href='/'; return null; }
        if(!r.ok){
          const e = await r.json().catch(()=>({}));
          throw new Error(e.detail||'Erreur '+r.status);
        }
        return r.json();
      });
    if(!parsed) return;
    set({ofImportModal:{step:2, file, parsed, parsing:false}});
    renderOfImportModal();
  }catch(e){
    set({ofImportModal:{step:1, file:null, parsed:null, parsing:false}});
    renderOfImportModal();
    showToast(e.message||'Analyse PDF impossible.','danger');
  }
}

async function ofValidateImport(){
  const m = S.ofImportModal;
  if(!m || !m.file || !m.parsed) return;
  const data = {};
  Object.keys(OF_FIELD_LABELS).forEach(k=>{
    const el = document.getElementById('of-f-'+k);
    const v = el ? el.value.trim() : '';
    data[k] = v === '' ? null : v;
  });
  const fd = new FormData();
  fd.append('file', m.file);
  fd.append('data', JSON.stringify(data));
  try{
    const r = await fetch('/api/of/validate',{method:'POST',credentials:'include',body:fd});
    if(r.status===401){ window.location.href='/'; return; }
    if(!r.ok){
      const e = await r.json().catch(()=>({}));
      throw new Error(e.detail||'Erreur '+r.status);
    }
    closeOfImportModal();
    showToast('OF importé.','success');
    if(S.fabTab==='of') await loadOfImports();
    else await switchFabTab('of');
  }catch(e){
    showToast(e.message||'Validation impossible.','danger');
  }
}

async function ofDeleteImport(id){
  if(!confirm('Supprimer cet import OF de la base ?')) return;
  try{
    await apiFetch('/api/of/'+id,{method:'DELETE'});
    showToast('Import supprimé.','success');
    await loadOfImports();
  }catch(e){
    showToast(e.message||'Suppression impossible.','danger');
  }
}

function renderOfPanel(){
  const PAGE_SIZE = 50;
  const total     = S.ofTotal || 0;
  const page      = S.ofPage  || 0;
  const totalPages= Math.max(1, Math.ceil(total / PAGE_SIZE));
  const start     = total === 0 ? 0 : page * PAGE_SIZE + 1;
  const end       = Math.min((page + 1) * PAGE_SIZE, total);

  // ── Searchbar (hors conteneur re-rendu) ───────────────────────
  const searchWrap = h('div',{style:{flex:'1',maxWidth:'320px',position:'relative'}},
    h('input',{
      id:          'of-search-input',
      type:        'text',
      placeholder: 'Rechercher (OF n°, référence, machine…)',
      value:       S.ofSearch||'',
      style:       'width:100%;background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:9px 14px 9px 36px;color:var(--text);font-size:13px;font-family:inherit;outline:none;box-sizing:border-box',
      oninput:     async function(e){
        const v = e.target.value;
        // Sauvegarder focus + caret
        const sel = [e.target.selectionStart, e.target.selectionEnd];
        set({ofSearch: v, ofPage: 0});
        await loadOfImports();
        // Restaurer focus
        requestAnimationFrame(()=>{
          const el = document.getElementById('of-search-input');
          if(el){ el.focus(); try{ el.setSelectionRange(sel[0],sel[1]); }catch(x){} }
        });
      },
      onkeydown: function(e){
        if(e.key==='Escape'){
          set({ofSearch:'',ofPage:0});
          loadOfImports();
          e.target.value='';
        }
      },
      onFocus:   function(e){ e.target.style.borderColor='var(--accent)'; },
      onBlur:    function(e){ e.target.style.borderColor='var(--border)'; },
    })
  );

  // ── Lignes du tableau ─────────────────────────────────────────
  const rows = (S.ofImports||[]).map(row=>{
    const stCls  = ofStatutClass(row.lie);
    const actBtns = [
      h('button',{
        className:'fab-btn fab-btn-ghost fab-btn-sm',
        title:'Modifier',
        onClick:()=>openOfEditModal(row),
      }, svgIcon('edit',14)),
    ];
    // Tous les OF s'impriment et se téléchargent : sans PDF d'origine, le
    // serveur génère l'OF sur le modèle atelier (15/11/2026).
    {
      // v1.7 — bouton imprimer (avant le telecharger PDF) : ouvre le popup
      // de choix imprimante + params, puis POST /api/print/pdf.
      actBtns.push(h('button',{
        className:'fab-btn fab-btn-ghost fab-btn-sm',
        title:'Imprimer',
        onClick:()=>openPrintModal({
          entityType:'of',
          entityId:row.id,
          title:'Imprimer OF '+(row.of_numero||('#'+row.id)),
          subtitle:(row.reference?('Ref '+row.reference+' — '):'') + (row.machine||''),
        }),
      }, svgIcon('printer',14)));
      actBtns.push(h('button',{
        className:'fab-btn fab-btn-ghost fab-btn-sm',
        title:'Télécharger PDF',
        onClick:()=>{ window.open('/api/of/'+row.id+'/pdf','_blank'); },
      }, svgIcon('download',14)));
      // Feuille aide conducteur (07/12/2026) : conditionnement + suivi des palettes.
      actBtns.push(h('button',{
        className:'fab-btn fab-btn-ghost fab-btn-sm',
        title:'Feuille aide conducteur',
        onClick:()=>{ window.open('/api/of/'+row.id+'/aide-conducteur','_blank'); },
      }, svgIcon('clipboard',14)));
    }
    if(S.user && S.user.role==='superadmin'){
      actBtns.push(h('button',{
        className:'fab-btn fab-btn-ghost fab-btn-sm',
        title:'Supprimer',
        onClick:()=>ofDeleteImport(row.id),
      }, svgIcon('trash',14)));
    }
    const dateCrea = row.date_creation ? row.date_creation.slice(0,10) : '—';
    const ofSub    = row.imported_by
      ? h('div',{className:'fab-of-row-sub'}, 'Ajouté par '+escHtml(row.imported_by))
      : null;
    return h('tr',null,
      h('td',{style:{width:'36px',paddingRight:'4px'}},
        h('input',{
          type:'checkbox',
          checked: S.ofSelected.has(row.id),
          style:'cursor:pointer',
          onChange: function(e){
            const sel = new Set(S.ofSelected);
            if(e.target.checked) sel.add(row.id); else sel.delete(row.id);
            set({ofSelected: sel});
            render();
          },
        })
      ),
      h('td',null,
        h('div',null, escHtml(row.of_numero||'—')),
        ofSub,
      ),
      h('td',null, escHtml(row.reference||'—')),
      h('td',null, escHtml(row.machine||'—')),
      h('td',null, escHtml(row.delai_client||'—')),
      h('td',null, row.qte_etiquettes!=null ? escHtml(String(row.qte_etiquettes)) : '—'),
      h('td',null, escHtml(dateCrea)),
      h('td',null, h('span',{className:stCls}, ofStatutLabel(row.lie))),
      h('td',null, h('div',{className:'fab-of-actions'}, ...actBtns)),
    );
  });

  const empty = h('tr',null,
    h('td',{colSpan:'9',style:{textAlign:'center',color:'var(--muted)',padding:'24px'}},
      S.ofImportsLoading
        ? 'Chargement…'
        : (S.ofSearch ? `Aucun résultat pour « ${escHtml(S.ofSearch)} »` : 'Aucun OF importé')
    )
  );

  // ── Pagination ────────────────────────────────────────────────
  const pagination = h('div',{style:{display:'flex',alignItems:'center',gap:'10px',padding:'12px 16px',borderTop:'1px solid var(--border)',fontSize:'12px',color:'var(--muted)'}},
    h('button',{
      className:'fab-btn fab-btn-ghost fab-btn-sm',
      disabled: page === 0,
      onClick: async ()=>{ if(page>0){ set({ofPage:page-1}); await loadOfImports(); } },
    },'← Préc.'),
    h('span',null, total===0 ? 'Aucun résultat' : `${start}–${end} sur ${total}`),
    h('button',{
      className:'fab-btn fab-btn-ghost fab-btn-sm',
      disabled: page >= totalPages - 1,
      onClick: async ()=>{ if(page<totalPages-1){ set({ofPage:page+1}); await loadOfImports(); } },
    },'Suiv. →'),
  );

  return h('div',{className:'fab-of-panel'},
    h('div',{className:'fab-of-toolbar'},
      h('div',{className:'fab-of-toolbar-title'},'Ordres de fabrication'),
      searchWrap,
      h('button',{className:'fab-btn fab-btn-accent',onClick:openOfImportModal},
        svgIcon('upload',14),' Importer un OF'),
      S.user && S.user.role==='superadmin' && S.ofSelected.size > 0
        ? h('button',{
            className:'fab-btn fab-btn-danger',
            style:'white-space:nowrap',
            onClick: async()=>{
              const n = S.ofSelected.size;
              if(!confirm(`Supprimer ${n} OF${n>1?'s':''} sélectionné${n>1?'s':''} ?`)) return;
              try{
                await apiFetch('/api/of/bulk',{
                  method:'DELETE',
                  body: JSON.stringify({ids:[...S.ofSelected]}),
                });
                showToast(`${n} OF${n>1?'s':''} supprimé${n>1?'s':''}.`,'success');
                set({ofSelected: new Set()});
                await loadOfImports();
              }catch(e){
                showToast(e.message||'Erreur suppression.','danger');
              }
            },
          },
          svgIcon('trash',14), ` Supprimer (${S.ofSelected.size})`
        )
        : null
    ),
    h('div',{className:'fab-of-table-wrap'},
      h('table',{className:'fab-of-table'},
        h('thead',null, h('tr',null,
          h('th',{style:{width:'36px',paddingRight:'4px'}},
            h('input',{
              type:'checkbox',
              title:'Tout sélectionner',
              checked: (S.ofImports||[]).length>0 && (S.ofImports||[]).every(r=>S.ofSelected.has(r.id)),
              style:'cursor:pointer',
              onChange: function(e){
                const ids = (S.ofImports||[]).map(r=>r.id);
                if(e.target.checked){ set({ofSelected: new Set(ids)}); }
                else { set({ofSelected: new Set()}); }
                render();
              },
            })
          ),
          h('th',null,'OF n°'), h('th',null,'Référence'), h('th',null,'Machine'),
          h('th',null,'Délai client'), h('th',null,'Qté étiquettes'), h('th',null,'Date création'),
          h('th',null,'Statut'), h('th',null,'Actions')
        )),
        h('tbody',null, ...(rows.length ? rows : [empty]))
      )
    ),
    pagination,
  );
}

function renderFichesPanel(){
  const PAGE_SIZE=50;
  const total=S.ficheTotal||0;
  const page=S.fichePage||0;
  const totalPages=Math.max(1,Math.ceil(total/PAGE_SIZE));
  const start=total===0?0:page*PAGE_SIZE+1;
  const end=Math.min((page+1)*PAGE_SIZE,total);

  const searchWrap=h('div',{style:{flex:'1',maxWidth:'320px',position:'relative'}},
    h('input',{
      id:'fiche-search-input',
      type:'text',
      placeholder:'Rechercher (référence, format, support, machine…)',
      value:S.ficheSearch||'',
      style:'width:100%;background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:9px 14px;color:var(--text);font-size:13px;font-family:inherit;outline:none;box-sizing:border-box',
      oninput:async function(e){
        const v=e.target.value;
        const sel=[e.target.selectionStart,e.target.selectionEnd];
        set({ficheSearch:v,fichePage:0});
        await loadFiches();
        requestAnimationFrame(()=>{
          const el=document.getElementById('fiche-search-input');
          if(el){el.focus();try{el.setSelectionRange(sel[0],sel[1]);}catch(x){}}
        });
      },
      onkeydown:function(e){
        if(e.key==='Escape'){set({ficheSearch:'',fichePage:0});loadFiches();e.target.value='';}
      },
      onFocus:function(e){ e.target.style.borderColor='var(--accent)'; },
      onBlur:function(e){ e.target.style.borderColor='var(--border)'; },
    })
  );

  const rows=(S.fiches||[]).map(row=>{
    const acts=[
      h('button',{className:'fab-btn fab-btn-ghost fab-btn-sm',title:'Prévisualiser PDF',onClick:()=>window.open('/api/fiches-techniques/'+row.id+'/pdf-preview','_blank')},svgIcon('file',14)),
      // v1.7 — bouton imprimer : ouvre le popup de choix imprimante + params,
      // puis POST /api/print/pdf avec entity_type='fiche'.
      h('button',{className:'fab-btn fab-btn-ghost fab-btn-sm',title:'Imprimer',onClick:()=>openPrintModal({
        entityType:'fiche',
        entityId:row.id,
        title:'Imprimer fiche '+(row.reference||('#'+row.id)),
        subtitle:[row.format,row.machine].filter(Boolean).join(' — '),
      })},svgIcon('printer',14)),
      h('button',{className:'fab-btn fab-btn-ghost fab-btn-sm',title:'Modifier',onClick:()=>openFicheEditModal(row)},svgIcon('edit',14)),
    ];
    if(S.user&&S.user.role==='superadmin'){
      acts.push(h('button',{
        className:'fab-btn fab-btn-ghost fab-btn-sm',title:'Supprimer',
        onClick:async()=>{
          if(!confirm('Supprimer cette fiche technique ?')) return;
          try{await apiFetch('/api/fiches-techniques/'+row.id,{method:'DELETE'});showToast('Fiche supprimée.','success');await loadFiches();}
          catch(e){showToast(e.message||'Erreur','danger');}
        },
      },svgIcon('trash',14)));
    }
    return h('tr',null,
      h('td',{style:{width:'36px',paddingRight:'4px'}},
        h('input',{
          type:'checkbox',
          checked: S.ficheSelected.has(row.id),
          style:'cursor:pointer',
          onChange: function(e){
            const sel=new Set(S.ficheSelected);
            if(e.target.checked) sel.add(row.id); else sel.delete(row.id);
            set({ficheSelected:sel});
            render();
          },
        })
      ),
      h('td',null,escHtml(row.reference||'—')),
      h('td',null,escHtml(row.format||'—')),
      h('td',null,row.eti_laize!=null?escHtml(String(row.eti_laize)+' mm'):'—'),
      h('td',null,escHtml(row.support||row.matiere||'—')),
      h('td',null,escHtml(row.machine||'—')),
      h('td',null,row.nb_couleurs!=null?escHtml(String(row.nb_couleurs)):'—'),
      h('td',null,escHtml(row.source||'—')),
      h('td',null,h('div',{className:'fab-of-actions'},...acts)),
    );
  });

  const empty=h('tr',null,
    h('td',{colSpan:'9',style:{textAlign:'center',color:'var(--muted)',padding:'24px'}},
      S.fichesLoading?'Chargement…':(S.ficheSearch?`Aucun résultat pour « ${escHtml(S.ficheSearch)} »`:'Aucune fiche technique importée')
    )
  );

  const pagination=h('div',{style:{display:'flex',alignItems:'center',gap:'10px',padding:'12px 16px',borderTop:'1px solid var(--border)',fontSize:'12px',color:'var(--muted)'}},
    h('button',{className:'fab-btn fab-btn-ghost fab-btn-sm',disabled:page===0,
      onClick:async()=>{if(page>0){set({fichePage:page-1});await loadFiches();}}
    },'← Préc.'),
    h('span',null,total===0?'Aucun résultat':`${start}–${end} sur ${total}`),
    h('button',{className:'fab-btn fab-btn-ghost fab-btn-sm',disabled:page>=totalPages-1,
      onClick:async()=>{if(page<totalPages-1){set({fichePage:page+1});await loadFiches();}}
    },'Suiv. →'),
  );

  return h('div',{className:'fab-of-panel'},
    h('div',{className:'fab-of-toolbar'},
      h('div',{className:'fab-of-toolbar-title'},'Fiches techniques'),
      searchWrap,
      S.user && S.user.role==='superadmin' && S.ficheSelected.size > 0
        ? h('button',{
            className:'fab-btn fab-btn-danger',
            style:'white-space:nowrap',
            onClick: async()=>{
              const n=S.ficheSelected.size;
              if(!confirm(`Supprimer ${n} fiche${n>1?'s':''} sélectionnée${n>1?'s':''} ?`)) return;
              try{
                await apiFetch('/api/fiches-techniques/bulk',{
                  method:'DELETE',
                  body:JSON.stringify({ids:[...S.ficheSelected]}),
                });
                showToast(`${n} fiche${n>1?'s':''} supprimée${n>1?'s':''}.`,'success');
                set({ficheSelected:new Set()});
                await loadFiches();
              }catch(e){
                showToast(e.message||'Erreur suppression.','danger');
              }
            },
          },
          svgIcon('trash',14), ` Supprimer (${S.ficheSelected.size})`
        )
        : null
    ),
    h('div',{className:'fab-of-table-wrap'},
      h('table',{className:'fab-of-table'},
        h('thead',null,h('tr',null,
          h('th',{style:{width:'36px',paddingRight:'4px'}},
            h('input',{
              type:'checkbox',
              title:'Tout sélectionner',
              checked: (S.fiches||[]).length>0 && (S.fiches||[]).every(r=>S.ficheSelected.has(r.id)),
              style:'cursor:pointer',
              onChange: function(e){
                const ids=(S.fiches||[]).map(r=>r.id);
                if(e.target.checked){ set({ficheSelected:new Set(ids)}); }
                else { set({ficheSelected:new Set()}); }
                render();
              },
            })
          ),
          h('th',null,'Référence'),h('th',null,'Format'),h('th',null,'Laize eti.'),
          h('th',null,'Support'),h('th',null,'Machine'),h('th',null,'Nb coul.'),
          h('th',null,'Source'),h('th',null,'Actions')
        )),
        h('tbody',null,...(rows.length?rows:[empty]))
      )
    ),
    pagination,
  );
}

function renderOfImportModal(){
  const mr = document.getElementById('mroot');
  if(!mr) return;
  const m = S.ofImportModal;
  if(!m){
    if(!S.showOpCommentModal && !S.ofEditModal && !S.ficheEditModal) mr.innerHTML = '';
    return;
  }
  mr.innerHTML = '';

  let body;
  if(m.parsing){
    body = h('div',{className:'fab-of-spinner'},
      h('div',{className:'fab-spinner'}), 'Analyse du PDF…');
  }else if(m.step===1){
    const fileInput = h('input',{type:'file',accept:'.pdf,application/pdf',style:{display:'none'},id:'of-file-input'});
    const pickFile = ()=>fileInput.click();
    fileInput.onchange = ()=>{
      const f = fileInput.files && fileInput.files[0];
      if(f) ofHandlePdfFile(f);
    };
    const dropzone = h('div',{
      className:'fab-of-dropzone',
      onClick:pickFile,
      onDragover:(e)=>{ e.preventDefault(); e.currentTarget.classList.add('fab-of-dropzone--active'); },
      onDragleave:(e)=>{ e.currentTarget.classList.remove('fab-of-dropzone--active'); },
      onDrop:(e)=>{
        e.preventDefault();
        e.currentTarget.classList.remove('fab-of-dropzone--active');
        const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if(f) ofHandlePdfFile(f);
      },
    },
      svgIcon('file',28),
      h('div',{className:'fab-of-dropzone-title'},'Déposer un PDF ici'),
      h('div',{className:'fab-of-dropzone-sub'},'ou cliquer pour sélectionner — .pdf uniquement')
    );
    body = h('div',null, fileInput, dropzone,
      h('div',{style:{marginTop:'14px',textAlign:'center'}},
        h('button',{className:'fab-btn fab-btn-ghost',onClick:pickFile},'Sélectionner un fichier')
      )
    );
  }else{
    const parsed = m.parsed || {};
    const previewRows = Object.keys(OF_FIELD_LABELS).map(k=>{
      const val = parsed[k];
      const missing = val == null || val === '';
      const display = val == null ? '' : String(val);
      return h('tr',{className:missing?'fab-of-missing':''},
        h('th',null, OF_FIELD_LABELS[k]),
        h('td',null,
          h('input',{type:'text',id:'of-f-'+k,value:display})
        )
      );
    });
    body = h('div',null,
      h('p',{className:'fab-modal-sub',style:{marginBottom:'8px'}},
        'Vérifiez les champs extraits. Les lignes surlignées indiquent une extraction manquante.'),
      h('table',{className:'fab-of-preview-table'},
        h('tbody',null, ...previewRows)
      ),
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-ghost',onClick:closeOfImportModal},'Annuler'),
        h('button',{className:'fab-btn fab-btn-accent',onClick:()=>ofValidateImport()},'Valider l\'import')
      )
    );
  }

  const overlay = h('div',{className:'fab-modal-overlay',onClick:(e)=>{
    if(e.target===e.currentTarget) closeOfImportModal();
  }},
    h('div',{className:'fab-modal fab-of-modal-wide',onClick:(e)=>e.stopPropagation()},
      h('div',{className:'fab-modal-title'},
        m.step===2 ? 'Prévisualisation OF' : 'Importer un OF PDF'),
      body
    )
  );
  mr.appendChild(overlay);
}

/* ── Print panel ─────────────────────────────────────────────── */
function _fabPrintWin(title, pageSize, css, bodyHtml){
  const w = window.open('','_blank','width=800,height=600');
  if(!w) return;
  w.document.write('<!DOCTYPE html><html><head><meta charset="UTF-8"><title>'+title+'</title><style>'
    +'@page{size:'+pageSize+';margin:0}body{margin:0;padding:0;font-family:Arial,sans-serif}'+css+'</style></head><body>'
    +bodyHtml+'<script>window.onload=function(){window.focus();window.print();}<\/script><script src="/static/mysifa_impersonate.js?v=3"><\/script></body></html>');
  w.document.close();
}

function _fabInp(id, label, placeholder, value){
  return '<div style="margin-bottom:10px"><label style="font-size:11px;font-weight:700;display:block;margin-bottom:3px">'+label+'</label>'
    +'<input id="'+id+'" type="text" value="'+String(value||'').replace(/"/g,'&quot;')+'" placeholder="'+placeholder+'" '
    +'style="width:100%;padding:8px 10px;border:1.5px solid #ccc;border-radius:6px;font-size:13px;font-family:inherit;box-sizing:border-box"></div>';
}

function openFabPrint(type){
  const dos = S.dossier;
  const ref = dos ? dos.reference : '';
  const client = dos ? (dos.client||'') : '';

  if(type==='id_bobine'){
    // Formulaire : ref + étiq/bobine + format
    const form = '<div style="font-family:Arial,sans-serif;padding:20px;max-width:380px">'
      +'<h3 style="margin:0 0 16px;font-size:15px">Identification bobine</h3>'
      +_fabInp('ref','Référence dossier','ex : 9931521',ref)
      +_fabInp('client','Client','ex : Acme',client)
      +'<div style="margin-bottom:10px"><label style="font-size:11px;font-weight:700;display:block;margin-bottom:3px">Format papier</label>'
      +'<select id="fmt" style="width:100%;padding:8px 10px;border:1.5px solid #ccc;border-radius:6px;font-size:13px">'
      +'<option value="40x20">40×20 mm</option><option value="40x30">40×30 mm</option></select></div>'
      +_fabInp('etiq','Étiquettes / bobine','ex : 500','')
      +'<button onclick="doPrint()" style="background:#0891b2;color:#fff;border:none;padding:10px 20px;border-radius:8px;font-size:13px;font-weight:700;cursor:pointer;width:100%">Imprimer</button></div>'
      +'<script>function doPrint(){'
      +'const ref=document.getElementById("ref").value.trim();'
      +'const client=document.getElementById("client").value.trim();'
      +'const etiq=document.getElementById("etiq").value.trim();'
      +'const fmt=document.getElementById("fmt").value;'
      +'const w=fmt==="40x30"?"40mm":"40mm";const h=fmt==="40x30"?"30mm":"20mm";'
      +'const pw=window.open("","_blank","width=600,height=400");'
      +'pw.document.write(\'<!DOCTYPE html><html><head><meta charset="UTF-8"><style>@page{size:\'+w+\' \'+h+\';margin:0}body{margin:0;padding:2mm;width:\'+w+\';height:\'+h+\';display:flex;flex-direction:column;justify-content:center;font-family:Arial,sans-serif;box-sizing:border-box}.r{font-size:11pt;font-weight:900;margin-bottom:1mm}.c{font-size:8pt;color:#333}.e{font-size:7pt;margin-top:1mm;color:#555}</style></head><body>\'+'
      +'\'<div class="r">\'+ref+\'</div>\'+'
      +'\'<div class="c">\'+client+\'</div>\'+'
      +'(etiq?\'<div class="e">\'+etiq+\' étiq/bob</div>\':"")'
      +'+"<script>window.onload=function(){window.print();}<\/script>"'
      +'+"</body></html>");pw.document.close();}'
      +'<\/script>';
    const fw = window.open('','_blank','width=440,height=340');
    fw.document.write('<!DOCTYPE html><html><head><meta charset="UTF-8"><style>body{font-family:Arial,sans-serif;background:#f9fafb;}</style></head><body>'+form+'</body></html>');
    fw.document.close();
    return;
  }

  if(type==='id_carton'){
    const form = '<div style="font-family:Arial,sans-serif;padding:20px;max-width:380px">'
      +'<h3 style="margin:0 0 16px;font-size:15px">Identification carton</h3>'
      +_fabInp('ref','Référence dossier','ex : 9931521',ref)
      +_fabInp('client','Client','ex : Acme',client)
      +_fabInp('bobs','Bobines / carton','ex : 12','')
      +_fabInp('etiq','Étiquettes / bobine','ex : 500','')
      +'<button onclick="doPrint()" style="background:#0891b2;color:#fff;border:none;padding:10px 20px;border-radius:8px;font-size:13px;font-weight:700;cursor:pointer;width:100%">Imprimer</button></div>'
      +'<script>function doPrint(){'
      +'const ref=document.getElementById("ref").value.trim();'
      +'const client=document.getElementById("client").value.trim();'
      +'const bobs=document.getElementById("bobs").value.trim();'
      +'const etiq=document.getElementById("etiq").value.trim();'
      +'const pw=window.open("","_blank","width=600,height=400");'
      +'pw.document.write(\'<!DOCTYPE html><html><head><meta charset="UTF-8"><style>@page{size:105mm 50mm;margin:0}body{margin:0;padding:3mm;width:105mm;height:50mm;font-family:Arial,sans-serif;box-sizing:border-box;display:flex;flex-direction:column;justify-content:center}.r{font-size:14pt;font-weight:900;margin-bottom:1mm}.c{font-size:9pt;color:#333}.m{font-size:8pt;color:#555;margin-top:2mm;display:flex;gap:8mm}</style></head><body>\'+'
      +'\'<div class="r">\'+ref+\'</div>\'+'
      +'\'<div class="c">\'+client+\'</div>\'+'
      +'(bobs||etiq?\'<div class="m">\'+(bobs?\'<span>\'+bobs+\' bob/carton</span>\':"")"+(etiq?\'<span>\'+etiq+\' étiq/bob</span>\':"")+"</div>":"")'
      +'+"<script>window.onload=function(){window.print();}<\/script>"'
      +'+"</body></html>");pw.document.close();}'
      +'<\/script>';
    const fw = window.open('','_blank','width=440,height=380');
    fw.document.write('<!DOCTYPE html><html><head><meta charset="UTF-8"><style>body{font-family:Arial,sans-serif;background:#f9fafb;}</style></head><body>'+form+'</body></html>');
    fw.document.close();
    return;
  }

  if(type==='nb_palettes_c'){
    const form = '<div style="font-family:Arial,sans-serif;padding:20px;max-width:380px">'
      +'<h3 style="margin:0 0 16px;font-size:15px">Compteur palette</h3>'
      +_fabInp('ref','Référence dossier','ex : 9931521',ref)
      +_fabInp('total','Nombre total de palettes','ex : 5','')
      +'<button onclick="doPrint()" style="background:#0891b2;color:#fff;border:none;padding:10px 20px;border-radius:8px;font-size:13px;font-weight:700;cursor:pointer;width:100%">Imprimer (1 étiquette / palette)</button></div>'
      +'<script>function doPrint(){'
      +'const ref=document.getElementById("ref").value.trim();'
      +'const n=parseInt(document.getElementById("total").value)||1;'
      +'let body="";'
      +'for(let i=1;i<=n;i++){'
      +'body+=\'<div class="lbl"><div class="ref">\'+ref+\'</div><div class="pal">PALETTE</div><div class="cnt">\'+i+\' / \'+n+\'</div></div>\';}'
      +'const pw=window.open("","_blank","width=600,height=400");'
      +'pw.document.write(\'<!DOCTYPE html><html><head><meta charset="UTF-8"><style>@page{size:105mm 50mm;margin:0}.lbl{page-break-after:always;margin:0;padding:3mm;width:105mm;height:50mm;font-family:Arial,sans-serif;box-sizing:border-box;display:flex;flex-direction:column;align-items:center;justify-content:center}.lbl:last-child{page-break-after:auto}.ref{font-size:10pt;font-weight:700;margin-bottom:2mm}.pal{font-size:18pt;font-weight:900;letter-spacing:2px}.cnt{font-size:13pt;font-weight:700;margin-top:3mm;color:#444}</style></head><body>\'+body+\'<script>window.onload=function(){window.print();}<\\/script></body></html>\');'
      +'pw.document.close();}'
      +'<\/script>';
    const fw = window.open('','_blank','width=440,height=320');
    fw.document.write('<!DOCTYPE html><html><head><meta charset="UTF-8"><style>body{font-family:Arial,sans-serif;background:#f9fafb;}</style></head><body>'+form+'</body></html>');
    fw.document.close();
    return;
  }
}

function renderPrintPanel(){
  const machine = S.machine || {};
  const machineName = machine.nom || '';
  const isCohesio = machineName.toLowerCase().includes('coh');

  const cards = [
    {type:'id_bobine', icon:'scan', name:'Identification bobine', format:'40×20 ou 40×30 mm'},
    {type:'id_carton', icon:'package', name:'Identification carton', format:'105×50 mm'},
  ];
  if(isCohesio || !machineName){
    cards.push({type:'nb_palettes_c', icon:'box', name:'Compteur palette', format:'105×50 mm'});
  }

  return h('div',{className:'fab-main'},
    h('div',{className:'fab-main-head'},
      h('span',{className:'fab-main-title'}, svgIcon('printer',16),' Impressions'),
      h('span',{className:'fab-main-sub'}, machineName || 'Toutes machines')
    ),
    h('div',{className:'fab-panel'},
      S.dossier ? h('div',{style:{fontSize:'12px',color:'var(--muted)',marginBottom:'4px'}},
        'Dossier actif : ',
        h('strong',{style:{color:(S.dossier.fictif||isFictifDossierRef(S.dossier.reference))?'#a78bfa':'var(--accent)'}},
          fabDossierRefLabel(S.dossier)),
        (S.dossier.client && !(S.dossier.fictif||isFictifDossierRef(S.dossier.reference))) ? (' — '+S.dossier.client) : ''
      ) : h('div',{style:{fontSize:'12px',color:'var(--muted)',marginBottom:'4px'}},
        'Pas de dossier actif — les champs seront vides par défaut'
      ),
      h('div',{className:'fab-print-grid'},
        ...cards.map(c=>h('div',{className:'fab-print-card',onClick:()=>openFabPrint(c.type)},
          h('div',{className:'fab-print-card-icon'},svgIcon(c.icon,26)),
          h('div',{className:'fab-print-card-name'},c.name),
          h('div',{className:'fab-print-card-format'},c.format)
        ))
      )
    )
  );
}

/* ── Bandeau FSC atelier ──────────────────────────────────────────
   Le dossier porte l'exigence (fsc_requis), la traça matière dit si elle
   est tenue. Les deux sont affichés en permanence, sur tous les onglets.

   Pourquoi interroger l'API plutôt que compter S.tracaMatieres : ce
   tableau n'est peuplé que quand l'opérateur ouvre l'onglet Traça, et il
   contient les bobines de la MACHINE, pas du DOSSIER. S'en servir aurait
   donné un bandeau « conforme » sur un dossier dont rien n'a été scanné.
   ────────────────────────────────────────────────────────────────── */
const FSC_WARNING_PROD = '__FSC_WARNING_PROD__';
// Arrêt écrit seul par la machine, en attente de sa cause : jamais repris par un relais.
const CODE_ARRET_A_PRECISER = '__CODE_ARRET_A_PRECISER__';
const AIDE_MACHINE_OUVERT = __AIDE_MACHINE_OUVERT__;
const MACHINE_DIRECT_OUVERT = __MACHINE_DIRECT_OUVERT__;
let _fscStatutRef = null;

function fscDossierRef(dos){
  return dos ? String(dos.reference || dos.numero_of || '').trim() : '';
}
function fscDossierRequis(dos){
  return !!(dos && (dos.fsc_requis === 1 || dos.fsc_requis === true));
}

async function _fscRefreshStatut(){
  const dos = S.dossier;
  const ref = fscDossierRef(dos);
  if(!fscDossierRequis(dos) || !ref){
    if(S.fscStatut !== null){ S.fscStatut = null; _fscStatutRef = null; render(); }
    return;
  }
  if(_fscStatutRef === ref && S.fscStatut) return;  // déjà à jour
  _fscStatutRef = ref;
  try{
    const d = await apiFetch('/api/fabrication/tracabilite/'+encodeURIComponent(ref));
    S.fscStatut = (d && d.synthese) ? d.synthese : null;
  }catch(e){
    // Échec réseau : on laisse le bandeau en état « à vérifier » plutôt que
    // d'afficher un faux « conforme ». Silencieux — pas de toast, l'opérateur
    // n'a rien demandé et le bandeau porte déjà l'information.
    S.fscStatut = null;
  }
  render();
}

// Invalide le cache : appelé après chaque bobine scannée ou supprimée, sinon
// le bandeau resterait en écart alors que l'opérateur vient de régulariser.
function _fscInvalidateStatut(){
  _fscStatutRef = null;
  _fscRefreshStatut();
}

/* ── Bandeau Produit spécial ──────────────────────────────────────
   Posé sur le dossier dans le planning (Test, Nouveau client…). */
function renderProduitSpecialBanner(){
  const ps = S.dossier && S.dossier.produit_special;
  if(!ps) return null;
  return h('div',{className:'fab-ps-bandeau',role:'status'},
    h('span',{className:'fab-ps-badge'},'Produit spécial'),
    h('span',{style:{flex:'1',minWidth:'180px'}}, ps),
    // Les exigences de production saisies au planning, quand il y en a :
    // c'est là que vit la consigne propre à ce produit.
    (S.dossier.exigences_production||'').trim()
      ? h('span',{style:{flexBasis:'100%',fontWeight:'600'}}, S.dossier.exigences_production.trim()) : null
  );
}

function renderFscBanner(){
  const dos = S.dossier;
  if(!fscDossierRequis(dos)) return null;

  const syn = S.fscStatut;
  const sg  = syn ? String(syn.statut_global || '') : '';
  const nbTotal = syn ? (syn.nb_bobines_total || 0) : 0;
  const nbEcart = syn ? (syn.nb_bobines_non_conformes || 0) : 0;
  // « en_attente » = dossier FSC sans aucune bobine scannée. C'est un écart
  // au même titre qu'une bobine non conforme : sans traça, le claim de
  // sortie n'est adossé à rien.
  const ecart = (sg === 'non_conforme') || (sg === 'en_attente') || (sg === '' && nbTotal === 0);

  let etatLbl = '';
  if(sg === 'non_conforme')      etatLbl = nbEcart + ' bobine(s) en écart';
  else if(sg === 'en_attente')   etatLbl = 'aucune bobine scannée';
  else if(sg === 'conforme')     etatLbl = nbTotal + ' bobine(s) conformes';
  else if(nbTotal === 0)         etatLbl = 'traça à vérifier';

  const typeLbl = fscTypeRequisLabel(dos.fsc_type_requis);

  return h('div',{
    className:'fab-fsc-bandeau'+(ecart?' is-ecart':''),
    role:'status',
  },
    h('span',{className:'fab-fsc-badge'+(ecart?' is-ecart':''),
      title:'Claim exigé sur ce dossier'+(typeLbl?' : '+typeLbl:'')},
      'FSC'+(typeLbl?' · '+typeLbl:'')),
    h('span',{className:'fab-fsc-bandeau-txt'}, FSC_WARNING_PROD),
    etatLbl ? h('span',{className:'fab-fsc-bandeau-etat'}, etatLbl) : null
  );
}

/* ── Traça matières panel ─────────────────────────────────────── */
async function loadMatieres(){
  set({tracaLoading:true});
  try{
    // Dossier en cours : on ne montre que ses bobines (scans et reprises).
    // Sans dossier : les scans du jour sur la machine, comme avant. Afficher
    // les scans du jour pendant un dossier mélangeait ceux du dossier
    // précédent avec les bobines reprises.
    const ref = S.dossier && S.dossier.reference ? String(S.dossier.reference) : '';
    const mid = (S.user&&S.user.machine_id) || S.adminMachineId;
    const url = ref
      ? '/api/fabrication/matieres?no_dossier='+encodeURIComponent(ref)+(mid?'&machine_id='+mid:'')
      : '/api/fabrication/matieres'+(mid?'?machine_id='+mid:'');
    const d = await apiFetch(url);
    set({tracaMatieres: d.matieres||[], tracaMatieresPour: ref});
  }catch(e){ showToast(e.message,'danger'); }
  finally{ set({tracaLoading:false}); }
}

function tracaBuildMatiereBody(codeBarre, extra){
  const body = {code_barre: codeBarre, ...(extra||{})};
  const mid = (S.user&&S.user.machine_id) || S.adminMachineId;
  if(mid) body.machine_id = mid;
  if(S.dossier) body.no_dossier = S.dossier.reference;
  return body;
}

function tracaApplyMatiereSaved(d, clean){
  S.tracaMatieres = [...S.tracaMatieres, d.matiere];
  // Le poste arrete et, s'il etait plein, la bobine qu'on vient de remplacer :
  // c'est ce qui permet a l'operateur de voir que l'application a compris.
  const p = d.poste;
  let msgPoste = 'Bobine enregistrée.';
  if(p && p.poste){
    msgPoste = 'Bobine enregistrée · poste ' + p.poste
      + ((p.demontees && p.demontees.length) ? ' · remplace ' + p.demontees.join(', ') : '') + '.';
  }
  S.tracaLastCode = clean;
  S.tracaManual = '';
  render();
  // La bobine qui vient d'être scannée change le statut FSC du dossier :
  // sans cette invalidation, le bandeau resterait bloqué sur « aucune bobine
  // scannée » alors que l'opérateur vient précisément de régulariser.
  _fscInvalidateStatut();
  showToast(msgPoste,'success');
}

function closeFscWarningModal(){
  const mr = document.getElementById('mroot');
  if(mr) mr.innerHTML = '';
}

function showFscWarningModal(message, onConfirm, onCancel){
  fabPauseAutoRefresh(60000);
  const mr = document.getElementById('mroot');
  if(!mr) return;
  mr.innerHTML = '';
  const noteTa = h('textarea',{
    attrs:{id:'fsc-warn-note',rows:'2',placeholder:'Ex : matière FSC en attente de livraison, autorisation responsable…'}
  });
  const overlay = h('div',{className:'fab-modal-overlay',onClick:(e)=>{
    if(e.target===e.currentTarget){ closeFscWarningModal(); if(onCancel) onCancel(); }
  }},
    h('div',{className:'fab-modal',style:{borderTop:'4px solid var(--danger)',maxWidth:'480px'},
      onClick:(e)=>e.stopPropagation()},
      h('div',{className:'fab-modal-title',style:{color:'var(--danger)'}},'Alerte certification FSC'),
      h('p',{className:'fab-modal-sub'},message),
      h('div',{className:'fab-field'},
        h('label',null,'Raison de l\'utilisation (obligatoire)'),
        noteTa
      ),
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-ghost',onClick:()=>{
          closeFscWarningModal(); if(onCancel) onCancel();
        }},'Annuler'),
        h('button',{className:'fab-btn fab-btn-danger',onClick:()=>{
          const note = document.getElementById('fsc-warn-note')?.value?.trim();
          if(!note){ showToast('La raison est obligatoire.','danger'); return; }
          closeFscWarningModal();
          if(onConfirm) onConfirm(note);
        }},'Confirmer quand même')
      )
    )
  );
  mr.appendChild(overlay);
  requestAnimationFrame(()=>document.getElementById('fsc-warn-note')?.focus());
}

async function tracaConfirmFscWarning(matiereId, note){
  const d = await apiFetch('/api/fabrication/matieres',{
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({
      matiere_id: matiereId,
      fsc_warning_confirmed: true,
      fsc_warning_note: note,
    }),
  });
  return d;
}

async function tracaHandleMatiereResponse(d, clean){
  if(!d || !d.success) return false;
  if(d.doublon){
    showToast('Bobine déjà enregistrée sur ce dossier.','info');
    return true;
  }
  if(d.warning){
    showFscWarningModal(d.warning_message||'Incompatibilité certification FSC.',
      async (note)=>{
        set({tracaAutoSaving:true});
        try{
          const d2 = await tracaConfirmFscWarning(d.id, note);
          if(d2 && d2.success && d2.matiere){
            tracaApplyMatiereSaved(d2, clean);
          }
        }catch(e){ showToast(e.message||'Erreur confirmation FSC.','danger'); }
        finally{ set({tracaAutoSaving:false}); }
      },
      async ()=>{
        try{
          await tracaDeleteMatiere(d.id);
          showToast('Scan annulé.','info');
        }catch(e){ showToast(e.message||'Erreur annulation.','danger'); }
      }
    );
    return true;
  }
  if(d.matiere){
    tracaApplyMatiereSaved(d, clean);
    return true;
  }
  return false;
}

async function tracaSaveCode(code){
  if(!code||!code.trim()) return;
  let clean = code.trim();
  set({tracaAutoSaving:true});
  try{
    // Le dossier part avec la question : les autres bobines de la meme serie
    // sont le dernier indice utile quand le code n'a jamais ete vu.
    const dossierRef = (S.dossier && S.dossier.reference) || '';
    // La machine part aussi : elle dit quels postes de deroulement existent,
    // et si la bobine y est deja montee.
    const macId = (S.user&&S.user.machine_id) || S.adminMachineId;
    const lookup = await apiFetch(
      '/api/fabrication/receptions/lookup?code_barre=' + encodeURIComponent(clean)
      + (dossierRef ? '&no_dossier=' + encodeURIComponent(dossierRef) : '')
      + (macId ? '&machine_id=' + encodeURIComponent(macId) : '')
    );
    // Le serveur corrige les artefacts de lecture (chiffre parasite, points,
    // double lecture) et signale un code suspect : on poursuit avec le code
    // corrigé et on le dit.
    if(lookup && lookup.code_barre) clean = lookup.code_barre;
    if(lookup && (lookup.code_notes||[]).length){
      showToast((lookup.code_notes||[]).join(' ')+(clean!==code.trim()?' Code retenu : '+clean:''),'info');
    }
    if(lookup && lookup.doublon_id){
      showToast('Bobine déjà enregistrée sur ce dossier.','info');
      return;
    }
    if(lookup && lookup.found){
      await tracaShowFicheConfirmation(clean, {
        fournisseur: lookup.fournisseur || '—',
        licence: lookup.fournisseur_licence || '—',
        fsc_type_claim: lookup.fsc_type_claim || 'non_fsc',
        poste: lookup.poste || null,
      });
    }else{
      await loadFournisseursFSC();
      await tracaShowFicheManuelle(clean, (lookup && lookup.origine) || null,
                                   (lookup && lookup.poste) || null);
    }
  }catch(e){
    showToast(e.message || 'Erreur scan.','danger');
  }
  finally{ set({tracaAutoSaving:false}); }
}

function tracaShowFicheConfirmation(codeBarre, infos){
  return new Promise((resolve) => {
    const overlay = document.createElement('div');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:9100;display:flex;align-items:center;justify-content:center;padding:16px';

    const fscBadge = infos.fsc_type_claim && infos.fsc_type_claim !== 'non_fsc'
      ? `<span style="background:var(--accent-bg);color:var(--accent);font-size:11px;font-weight:700;
                      padding:2px 8px;border-radius:6px">${escHtml(fscClaimLabel(infos.fsc_type_claim))}</span>`
      : `<span style="background:rgba(148,163,184,.15);color:var(--muted);font-size:11px;font-weight:700;
                      padding:2px 8px;border-radius:6px">Non FSC</span>`;

    overlay.innerHTML = `
      <div style="background:var(--card);border:1px solid var(--border);border-radius:16px;
                  padding:20px;max-width:400px;width:100%">
        <div style="font-size:13px;font-weight:700;color:var(--text);margin-bottom:4px">
          Bobine réceptionnée
        </div>
        <div style="font-size:11px;color:var(--muted);margin-bottom:16px;font-family:monospace">
          ${escHtml(codeBarre)}
        </div>

        <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:16px">
          <div style="background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:12px">
            <div style="font-size:10px;font-weight:700;text-transform:uppercase;
                        letter-spacing:.5px;color:var(--muted);margin-bottom:6px">Fournisseur</div>
            <div style="font-size:13px;font-weight:600;color:var(--text)">${escHtml(infos.fournisseur)}</div>
          </div>
          <div style="background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:12px">
            <div style="font-size:10px;font-weight:700;text-transform:uppercase;
                        letter-spacing:.5px;color:var(--muted);margin-bottom:6px">Licence FSC</div>
            <div style="font-size:13px;font-weight:600;color:var(--text);font-family:monospace">
              ${escHtml(infos.licence)}
            </div>
          </div>
        </div>

        <div style="margin-bottom:16px">${fscBadge}</div>
        ${window.MysPosteBobine ? window.MysPosteBobine.html(infos.poste) : ''}

        <div style="display:flex;gap:8px;justify-content:flex-end">
          <button type="button" class="btn btn-ghost" id="fiche-cancel" style="font-size:13px">Annuler</button>
          <button type="button" class="btn btn-accent" id="fiche-confirm" style="font-size:13px">Enregistrer le scan</button>
        </div>
      </div>`;

    document.body.appendChild(overlay);
    const choixPoste = window.MysPosteBobine
      ? window.MysPosteBobine.bind(overlay.querySelector('.mpb'), infos.poste) : null;

    overlay.querySelector('#fiche-cancel').onclick = () => {
      if(choixPoste) choixPoste.detach();
      overlay.remove();
      resolve(null);
    };

    overlay.querySelector('#fiche-confirm').onclick = async () => {
      if(choixPoste && choixPoste.manque()){
        showToast('Indiquez le poste : frontal, complexe ou glassine.','danger');
        return;
      }
      const extraPoste = choixPoste ? choixPoste.get() : {};
      if(choixPoste) choixPoste.detach();
      overlay.remove();
      set({tracaAutoSaving:true});
      try{
        const d = await apiFetch('/api/fabrication/matieres',{
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify(tracaBuildMatiereBody(codeBarre, extraPoste)),
        });
        await tracaHandleMatiereResponse(d, codeBarre);
      }catch(e){
        showToast(e.message || 'Erreur enregistrement.','danger');
      }finally{
        set({tracaAutoSaving:false});
      }
      resolve(true);
    };
  });
}

// `origine` est ce que le serveur a pu reconstituer du fournisseur a partir du
// seul code-barres (cf. app/services/origine_bobine.py). Il n'apporte AUCUN
// certificat : la modale pre-remplit et explique sur quoi elle se fonde, mais
// c'est toujours l'operateur qui arrete la reponse.
function tracaShowFicheManuelle(codeBarre, origine, poste){
  return new Promise((resolve) => {
    const list = Array.isArray(FOURNISSEURS_FSC) ? FOURNISSEURS_FSC : [];
    const overlay = document.createElement('div');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:9100;display:flex;align-items:center;justify-content:center;padding:16px';

    const dlId = 'fiche-fournisseurs-dl-'+Math.random().toString(36).slice(2,8);
    const opts = list.map(f =>
      `<option value="${escAttr(f.nom||'')}"></option>`
    ).join('');

    // Une detection muette se subit ; une detection qui dit sur quoi elle
    // repose se corrige. Le bandeau porte donc la regle en clair, et les
    // autres fournisseurs deja vus sous cette forme restent a un clic.
    const det = (origine && origine.trouve) ? origine : null;
    const detNom = det ? (det.fournisseur || '') : '';
    const CONF_MOT = {probable:'Détecté', suggere:'Probablement', ambigu:'Plusieurs pistes'};
    let bandeau = '';
    if(det){
      // Les autres fournisseurs deja vus sous cette forme de code. Trois au
      // plus : au-dela, une liste de pastilles redevient l'annuaire qu'on
      // cherchait justement a eviter.
      const autres = (det.candidats||[]).filter(c => c.nom && c.nom !== detNom);
      const chips = autres.slice(0,3).map(c =>
        `<button type="button" class="fiche-alt" data-nom="${escAttr(c.nom)}"
                 style="background:var(--card);border:1px solid var(--border);border-radius:999px;
                        padding:4px 11px;font:inherit;font-size:12px;color:var(--text2);
                        cursor:pointer">${escHtml(c.nom)}<span style="color:var(--muted)"> ${
                          c.observations||0}</span></button>`).join('');
      bandeau = `
        <div style="background:var(--bg);border:1px solid var(--border);
                    border-left:3px solid var(--accent);border-radius:10px;
                    padding:12px 14px;margin-bottom:16px">
          <div style="font-size:13px;font-weight:800;color:var(--accent);margin-bottom:4px">
            ${escHtml(CONF_MOT[det.confiance] || 'Piste')}${detNom ? ' · ' + escHtml(detNom) : ''}
          </div>
          <div style="font-size:12px;color:var(--text2);line-height:1.5">
            ${escHtml(det.explication || '')}
          </div>
          ${chips ? `<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px">
            <span style="font-size:12px;color:var(--muted);align-self:center">Sinon :</span>${chips}
          </div>` : ''}
        </div>`;
    }

    overlay.innerHTML = `
      <div style="background:var(--card);border:1px solid var(--border);border-radius:16px;
                  padding:24px;max-width:420px;width:100%">
        <div style="font-size:16px;font-weight:800;color:var(--text);margin-bottom:6px">
          Bobine non réceptionnée
        </div>
        <div style="font-size:13px;color:var(--muted);margin-bottom:16px;font-family:monospace">
          ${escHtml(codeBarre)}
        </div>
        ${det ? '' : `<div style="font-size:13px;color:var(--text2);line-height:1.5;margin-bottom:16px">
          Ce code n'est rattaché à aucune réception.
          Il sera quand même enregistré : indiquez de qui vient la bobine.
        </div>`}
        ${bandeau}
        ${window.MysPosteBobine ? window.MysPosteBobine.html(poste) : ''}

        <label style="font-size:11px;font-weight:800;text-transform:uppercase;
                      letter-spacing:.5px;color:var(--muted);display:block;margin-bottom:8px">
          Fournisseur (obligatoire)
        </label>
        <input id="fiche-fournisseur-input" type="text" list="${dlId}"
               placeholder="Tapez pour rechercher…" autocomplete="off" spellcheck="false"
               style="width:100%;padding:11px 12px;border:1px solid var(--border);border-radius:10px;
                      background:var(--bg);color:var(--text);font-size:14px;font-family:inherit;box-sizing:border-box"/>
        <datalist id="${dlId}">${opts}</datalist>

        <div id="fiche-portee" style="display:flex;align-items:center;justify-content:space-between;
                    gap:12px;margin:10px 0 18px;font-size:12px;color:var(--muted)">
          <span id="fiche-portee-txt">Fournisseurs de bobines et complexes</span>
          <button type="button" id="fiche-elargir"
                  style="background:none;border:none;padding:0;font:inherit;font-weight:700;
                         color:var(--accent);cursor:pointer;text-decoration:underline">
            Autre fournisseur
          </button>
        </div>

        <div id="fiche-libre-wrap" style="display:none;margin-bottom:12px">
          <label style="font-size:11px;font-weight:800;text-transform:uppercase;
                        letter-spacing:.5px;color:var(--muted);display:block;margin-bottom:8px">
            Nom du fournisseur, à la main
          </label>
          <input id="fiche-fournisseur-libre" type="text" maxlength="120"
                 placeholder="Nom du fournisseur" autocomplete="off" spellcheck="false"
                 style="width:100%;padding:11px 12px;border:1px solid var(--border);border-radius:10px;
                        background:var(--bg);color:var(--text);font-size:14px;font-family:inherit;box-sizing:border-box"/>
          <div style="font-size:12px;color:#c2410c;line-height:1.5;margin-top:8px">
            Hors annuaire : aucun certificat FSC ne sera rattaché.
            La bobine ressortira en « non FSC », signalée en écart.
          </div>
        </div>

        <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:20px">
          <div style="background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:12px 14px">
            <div style="font-size:11px;font-weight:800;text-transform:uppercase;
                        letter-spacing:.5px;color:var(--muted);margin-bottom:6px">Fournisseur</div>
            <div id="fiche-fournisseur-nom"
                 style="font-size:14px;font-weight:700;color:var(--muted)">—</div>
          </div>
          <div style="background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:12px 14px">
            <div style="font-size:11px;font-weight:800;text-transform:uppercase;
                        letter-spacing:.5px;color:var(--muted);margin-bottom:6px">Certificat FSC</div>
            <div id="fiche-fournisseur-licence"
                 style="font-size:14px;font-weight:700;color:var(--muted);font-family:monospace">—</div>
          </div>
        </div>

        <div style="display:flex;gap:10px;justify-content:flex-end">
          <button type="button" class="btn btn-ghost" id="fiche-manual-cancel" style="font-size:14px">Annuler</button>
          <button type="button" class="btn btn-accent" id="fiche-manual-confirm"
                  style="font-size:14px;opacity:.5" disabled
                  title="Choisissez un fournisseur dans la liste pour enregistrer">Enregistrer le scan</button>
        </div>
      </div>`;

    document.body.appendChild(overlay);
    const choixPoste = window.MysPosteBobine
      ? window.MysPosteBobine.bind(overlay.querySelector('.mpb'), poste) : null;

    const inp = overlay.querySelector('#fiche-fournisseur-input');
    const nomEl = overlay.querySelector('#fiche-fournisseur-nom');
    const licEl = overlay.querySelector('#fiche-fournisseur-licence');
    const btn = overlay.querySelector('#fiche-manual-confirm');

    // Une bobine, c'est un frontal, une glassine ou un complexe. Les mettre
    // en TETE de l'annuaire ne suffisait pas : l'operateur, au poste, voyait
    // quand meme defiler les fournisseurs de colle, de mandrins et de
    // palettes, et rien ne lui disait lesquels pouvaient etre la bonne
    // reponse. On filtre donc pour de bon, et on ouvre en deux temps :
    // « Autre fournisseur » rend l'annuaire complet, puis le champ libre.
    const CATS_BOBINE = ['frontal', 'glassine', 'complexe'];
    let ficheElargi = false;   // 1er palier : tout l'annuaire
    let ficheLibre  = false;   // 2e palier : nom tape a la main

    const porteeTxt = overlay.querySelector('#fiche-portee-txt');
    const elargirBtn = overlay.querySelector('#fiche-elargir');
    const libreWrap = overlay.querySelector('#fiche-libre-wrap');
    const libreInp = overlay.querySelector('#fiche-fournisseur-libre');

    // `attach` remplace l'input dans le DOM : `inp` en sort, la référence à
    // garder est `fournPickerFiche.input`.
    const fournPickerFiche = (window.MysFournisseurPicker && inp)
      ? window.MysFournisseurPicker.attach(inp, {
          valueMode: 'id',
          allowEmpty: false,
          placeholder: 'Nom, ville, licence\u2026',
          categories: CATS_BOBINE,
          // Lu a chaque frappe : basculer `ficheElargi` suffit a rouvrir
          // l'annuaire, sans reconstruire le champ ni perdre le focus.
          filter: (f) => ficheElargi
            || (f.categories || []).some(c => CATS_BOBINE.indexOf(c) !== -1),
        })
      : null;

    function findFournisseur(){
      // Le picker renvoie l'objet complet de son propre annuaire (licence
      // comprise) : plus besoin d'une correspondance exacte sur le nom.
      if (fournPickerFiche) return fournPickerFiche.get();
      const val = (inp?.value || '').trim().toLowerCase();
      if(!val) return null;
      return list.find(x => String(x.nom||'').toLowerCase() === val) || null;
    }
    function nomLibre(){
      return ficheLibre ? String(libreInp?.value || '').trim() : '';
    }
    function updateLicence(){
      const f = findFournisseur();
      const libre = nomLibre();
      if(f){
        if(nomEl){ nomEl.textContent = f.nom; nomEl.style.color = 'var(--text)'; }
        if(licEl){ licEl.textContent = f.licence || '—'; licEl.style.color = 'var(--text)'; }
        if(btn){ btn.disabled = false; btn.style.opacity = '1'; }
      }else if(libre){
        // Nom tape a la main : on affiche l'absence de licence au lieu de la
        // laisser vide. L'operateur doit voir ce qu'il perd en choisissant
        // cette voie, au moment ou il la choisit.
        if(nomEl){ nomEl.textContent = libre; nomEl.style.color = 'var(--text)'; }
        if(licEl){ licEl.textContent = 'hors annuaire'; licEl.style.color = '#c2410c'; }
        if(btn){ btn.disabled = false; btn.style.opacity = '1'; }
      }else{
        if(nomEl){ nomEl.textContent = '—'; nomEl.style.color = 'var(--muted)'; }
        if(licEl){ licEl.textContent = '—'; licEl.style.color = 'var(--muted)'; }
        if(btn){ btn.disabled = true; btn.style.opacity = '.5'; }
      }
    }

    // Ce qu'on inscrira dans la colonne d'origine. Il suit ce que l'operateur
    // FAIT, pas ce que l'ecran a propose : des qu'il choisit autre chose que la
    // detection, l'enregistrement redevient une saisie. Sans cette bascule, la
    // colonne dirait « detecte » sur des lignes que quelqu'un a corrigees a la
    // main — exactement l'inverse de ce qu'un audit vient y chercher.
    let origSource = det ? (det.source || 'saisie') : 'saisie';
    let origConf   = det ? (det.confiance || 'aucune') : 'aucune';
    function marquerSaisie(){ origSource = 'saisie'; origConf = 'aucune'; }

    // Ou va le focus, et donc ce que fait la touche Entree. C'est tout le geste
    // de l'atelier : douchette, Entree, bobine enregistree. Quand la reponse
    // est deja dans le champ, le focus va au bouton — focaliser la recherche
    // deroulerait l'annuaire par-dessus, et l'Entree suivante validerait le
    // PREMIER nom de la liste au lieu du fournisseur detecte.
    // Pose une seule fois : le pre-remplissage attend l'annuaire, le reste non,
    // et deux focus concurrents rouvriraient la liste qu'on vient de fermer.
    let focusPose = false;
    // Vrai quand le pre-remplissage attend l'annuaire : c'est LUI qui posera le
    // focus, une fois la reponse reellement dans le champ. Sans ce drapeau, le
    // frame suivant arriverait avant la fin du chargement, verrait un bouton
    // encore desactive et ouvrirait la liste — le bug qu'on corrige.
    let focusConfie = false;
    function placerFocus(){
      if(focusPose) return;
      focusPose = true;
      if(btn && !btn.disabled){
        try{ window.MysFournisseurPicker.close(); }catch(_){}
        btn.focus();
        return;
      }
      if(ficheLibre && libreInp) libreInp.focus();
      else if(fournPickerFiche) fournPickerFiche.focus();
      else if(inp) inp.focus();
    }

    // Pre-remplissage. Un nom detecte hors annuaire ouvre directement le champ
    // libre : le proposer dans un picker qui ne le contient pas ne remplirait rien.
    const preRempli = !!(det && detNom);
    if(preRempli){
      if(det.hors_annuaire){
        ouvrirChampLibre(detNom);
        updateLicence();
      }else if(fournPickerFiche){
        // `set()` differe son travail quand l'annuaire n'est pas encore
        // charge. Enchainer sur `load()` garantit que le nom ET la licence
        // sont poses avant qu'on regarde le resultat — sinon les deux cartes
        // du bas restent a « — » sur une bobine pourtant reconnue.
        const poser = () => {
          try{ fournPickerFiche.set(det.fournisseur_id || detNom, true); }catch(_){}
          // `set` n'ouvre rien, mais le champ a pu prendre le focus au
          // montage : on referme pour de bon. Une liste ouverte au-dessus
          // d'un champ deja rempli fait valider le PREMIER de la liste au
          // coup d'Entree suivant — c'est-a-dire n'importe qui.
          try{ window.MysFournisseurPicker.close(); }catch(_){}
          updateLicence();
          placerFocus();
        };
        const chargement = (window.MysFournisseurPicker && window.MysFournisseurPicker.load)
          ? window.MysFournisseurPicker.load() : null;
        if(chargement && chargement.then){
          focusConfie = true;
          chargement.then(poser).catch(poser);
        }else{
          poser();
        }
      }else if(inp){
        inp.value = detNom;
        updateLicence();
      }
    }

    // Bascule le champ sur le second palier, celui du nom tape a la main.
    // Extrait ici parce que trois chemins y menent : le bouton « Autre
    // fournisseur », le pre-remplissage d'un nom hors annuaire, et le clic
    // sur un candidat qui n'a pas de fiche.
    function ouvrirChampLibre(valeur){
      ficheElargi = true; ficheLibre = true;
      if(porteeTxt) porteeTxt.textContent = 'Fournisseur hors annuaire';
      if(elargirBtn) elargirBtn.style.display = 'none';
      if(libreWrap) libreWrap.style.display = '';
      if(fournPickerFiche) fournPickerFiche.clear(true);
      if(libreInp) libreInp.value = valeur || '';
    }

    // Pose un fournisseur DEPUIS SON NOM. Le picker est en mode `id` : lui
    // passer un nom lui fait tenter un Number() qui echoue, et il affiche
    // « Fournisseur introuvable (#Likexin) » — le champ reste vide et le
    // bouton desactive. On resout donc le nom en fiche avant, et on retombe
    // sur le champ libre quand l'annuaire ne connait pas ce nom-la.
    function choisirParNom(nom){
      const f = (window.MysFournisseurPicker && window.MysFournisseurPicker.byNom)
        ? window.MysFournisseurPicker.byNom(nom) : null;
      if(f && fournPickerFiche){
        if(!ficheElargi){
          // Un candidat peut sortir des categories bobine : l'imposer sans
          // elargir laisserait un champ rempli d'un nom que sa propre liste
          // refuse d'afficher.
          ficheElargi = true;
          if(porteeTxt) porteeTxt.textContent = 'Annuaire complet';
          fournPickerFiche.setCategories(CATS_BOBINE);
        }
        try{ fournPickerFiche.set(f.id, true); }catch(_){}
      }else if(f && inp){
        inp.value = f.nom;
      }else{
        ouvrirChampLibre(nom);
      }
      try{ window.MysFournisseurPicker.close(); }catch(_){}
      updateLicence();
    }

    // Les autres fournisseurs deja vus sous cette forme de code : un clic
    // suffit a corriger, sans rouvrir l'annuaire.
    overlay.querySelectorAll('.fiche-alt').forEach(b => {
      b.onclick = () => {
        marquerSaisie();
        choisirParNom(b.getAttribute('data-nom') || '');
      };
    });

    // Palier 1 : tout l'annuaire. Palier 2 : le champ libre. Deux clics, et
    // le second dit ce qu'il coute — l'operateur ne bascule pas hors
    // annuaire sans le savoir.
    if(elargirBtn){
      elargirBtn.onclick = () => {
        if(!ficheElargi){
          ficheElargi = true;
          if(porteeTxt) porteeTxt.textContent = 'Annuaire complet';
          elargirBtn.textContent = 'Vraiment pas dans la liste ?';
          // setCategories rejoue le rendu de la liste ouverte ; le focus la
          // rouvre si elle s'etait refermee au clic sur le bouton.
          if(fournPickerFiche){
            fournPickerFiche.setCategories(CATS_BOBINE);
            fournPickerFiche.focus();
          }
          return;
        }
        ficheLibre = true;
        if(porteeTxt) porteeTxt.textContent = 'Fournisseur hors annuaire';
        elargirBtn.style.display = 'none';
        if(libreWrap) libreWrap.style.display = '';
        if(fournPickerFiche) fournPickerFiche.clear(true);
        updateLicence();
        if(libreInp) requestAnimationFrame(() => libreInp.focus());
      };
    }
    if(libreInp){
      libreInp.addEventListener('input', () => { marquerSaisie(); updateLicence(); });
    }
    if (fournPickerFiche) {
      fournPickerFiche.opts.onSelect = () => {
        const f = fournPickerFiche.get();
        // Re-selectionner exactement le fournisseur detecte n'est pas une
        // correction : l'origine reste celle de la detection.
        if(!det || !f || String(f.nom||'') !== detNom) marquerSaisie();
        updateLicence();
      };
      fournPickerFiche.opts.onClear = () => { marquerSaisie(); updateLicence(); };
    }else if(inp){
      inp.addEventListener('input', updateLicence);
      inp.addEventListener('change', updateLicence);
    }

    // Le champ est insere au montage : il est pret au frame suivant.
    if(!focusConfie) requestAnimationFrame(placerFocus);

    overlay.querySelector('#fiche-manual-cancel').onclick = () => {
      if(choixPoste) choixPoste.detach();
      overlay.remove();
      resolve(null);
    };

    overlay.querySelector('#fiche-manual-confirm').onclick = async () => {
      const f = findFournisseur();
      const libre = nomLibre();
      if(!f && !libre) return;
      if(choixPoste && choixPoste.manque()){
        showToast('Indiquez le poste : frontal, complexe ou glassine.','danger');
        return;
      }
      // Le serveur rattache un nom libre a sa fiche s'il en trouve une : la
      // voie manuelle ne fait pas perdre une licence que l'annuaire connait.
      const extra = f
        ? {fournisseur_fsc_id: parseInt(f.id, 10)}
        : {fournisseur_libre: libre};
      extra.origine_detection = origSource;
      extra.origine_confiance = origConf;
      Object.assign(extra, choixPoste ? choixPoste.get() : {});
      if(choixPoste) choixPoste.detach();
      overlay.remove();
      set({tracaAutoSaving:true});
      try{
        const d = await apiFetch('/api/fabrication/matieres',{
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify(tracaBuildMatiereBody(codeBarre, extra)),
        });
        await tracaHandleMatiereResponse(d, codeBarre);
      }catch(e){
        showToast(e.message || 'Erreur enregistrement.','danger');
      }finally{
        set({tracaAutoSaving:false});
      }
      resolve(true);
    };
  });
}

function tracaAskFournisseur(){
  return new Promise((resolve) => {
    const list = Array.isArray(FOURNISSEURS_FSC) ? FOURNISSEURS_FSC : [];
    document.getElementById('traca-fournisseur-modal')?.remove();
    const backdrop=document.createElement('div');
    backdrop.id='traca-fournisseur-modal';
    backdrop.style.cssText='position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9200;display:flex;align-items:center;justify-content:center;padding:16px';
    const box=document.createElement('div');
    box.style.cssText='background:var(--card);border:1px solid var(--border);border-radius:16px;padding:18px;max-width:420px;width:100%';
    const dlId = 'tf-dl-'+Math.random().toString(36).slice(2,8);
    const opts = list
      .map(x=>`<option value="${escAttr(x.nom||'')}"></option>`)
      .join('');
    box.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:12px">
        <div style="font-size:14px;font-weight:800">Merci de renseigner le fournisseur</div>
        <button type="button" id="tf-close" style="background:none;border:none;cursor:pointer;color:var(--text2);font-size:20px;line-height:1;padding:2px 6px">&times;</button>
      </div>
      <div style="font-size:12px;color:var(--muted);line-height:1.6;margin-bottom:10px">
        Ce code-barres n'est lié à aucune réception matière.
      </div>
      <label style="font-size:10px;color:var(--muted);font-weight:800;letter-spacing:.4px;text-transform:uppercase;display:block;margin-bottom:6px">Fournisseur</label>
      <input id="tf-inp" type="text" list="${dlId}" placeholder="Tapez pour rechercher…"
             autocomplete="off" spellcheck="false"
             style="width:100%;padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-family:inherit;font-size:13px;box-sizing:border-box"/>
      <datalist id="${dlId}">${opts}</datalist>
      <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:14px">
        <button type="button" id="tf-cancel" class="fab-btn fab-btn-ghost fab-btn-sm">Annuler</button>
        <button type="button" id="tf-ok" class="fab-btn fab-btn-primary fab-btn-sm" disabled>Valider</button>
      </div>
    `;
    backdrop.appendChild(box);
    function close(v){ try{ backdrop.remove(); }catch(_){} resolve(v); }
    backdrop.onclick=(e)=>{ if(e.target===backdrop) close(null); };
    box.querySelector('#tf-close').onclick=()=>close(null);
    box.querySelector('#tf-cancel').onclick=()=>close(null);
    const inp = box.querySelector('#tf-inp');
    const ok = box.querySelector('#tf-ok');
    const tfPicker = (window.MysFournisseurPicker && inp)
      ? window.MysFournisseurPicker.attach(inp, {
          valueMode: 'id',
          allowEmpty: false,
          placeholder: 'Nom, ville, licence\u2026',
          categories: ['frontal', 'glassine', 'complexe'],
        })
      : null;
    function pick(){
      if (tfPicker) return tfPicker.get();
      const val = (inp.value||'').trim().toLowerCase();
      return list.find(x => String(x.nom||'').toLowerCase() === val) || null;
    }
    function refresh(){ ok.disabled = !pick(); }
    if (tfPicker) {
      tfPicker.opts.onSelect = refresh;
      tfPicker.opts.onClear = refresh;
    } else {
      inp.addEventListener('input', refresh);
      inp.addEventListener('change', refresh);
    }
    ok.onclick=()=>{ const f = pick(); close(f ? Number(f.id) : null); };
    document.body.appendChild(backdrop);
    // Le picker est inséré dans `box`, déjà rattaché : le focus part au frame
    // suivant, une fois le backdrop dans le document.
    if (tfPicker) requestAnimationFrame(()=>tfPicker.focus());
    else setTimeout(()=>inp.focus(), 50);
  });
}

async function tracaDeleteMatiere(id){
  try{
    await apiFetch('/api/fabrication/matieres/'+id,{method:'DELETE'});
    S.tracaMatieres = S.tracaMatieres.filter(m=>m.id!==id);
    render();
    _fscInvalidateStatut();
  }catch(e){ showToast(e.message,'danger'); }
}

// Réimprime l'étiquette d'identification d'une bobine scannée (format compact
// 107x50mm) pour la recoller sur une bobine remise en stock. Reuse le même
// endpoint /api/print/label + usage_key='reception_matiere' que la page Stock.
function _tracaBuildLabelData(m){
  const FSC_CLAIM_LABELS = {
    non_fsc: 'Non FSC', fsc_100: 'FSC 100%', fsc_mix_credit: 'FSC Mix Credit',
    fsc_mix: 'FSC Mix', fsc_recycled: 'FSC Recycled'
  };
  const claim = (m.fsc_type_claim || 'non_fsc');
  const fscBanner = claim === 'non_fsc' ? 'MATIERE NON FSC' : 'MATIERE FSC';
  const now = new Date();
  const pad = n => String(n).padStart(2,'0');
  const dateStr = pad(now.getDate())+'/'+pad(now.getMonth()+1)+'/'+now.getFullYear();
  const operateurNom = (S && S.user && S.user.nom) || 'Opérateur';
  const code = (m.code_barre || '').toString();
  const fournisseur = (m.fournisseur || m.fournisseur_manual || '').toString();
  return {
    lot_numero: code,
    fournisseur: fournisseur,
    fsc_label: FSC_CLAIM_LABELS[claim] || 'Non FSC',
    fsc_banner: fscBanner,
    ref_produit: '',
    ref_matiere: '',
    site: 'SIFA',
    code_barre: code,
    operateur_nom: operateurNom,
    date_reception: dateStr,
  };
}

/* ── Avertissement FSC à agrafer au dossier physique ───────────────
   Le bandeau à l'écran ne suit pas le dossier quand celui-ci circule dans
   l'atelier, ni quand l'écran est mobilisé par une autre machine. Cette
   feuille, elle, reste avec le dossier.

   Deux chemins : l'imprimante d'étiquettes configurée (usage
   `fsc_avertissement_dossier`, template éditable dans Paramètres →
   Imprimantes), et à défaut une impression navigateur A6 paysage. Le repli
   existe parce qu'une consigne de certification ne doit jamais être
   indisponible faute de configuration — mais il est explicitement présenté
   comme un repli, pour que la config soit faite.
   ────────────────────────────────────────────────────────────────── */
function _fscAvertissementData(dos){
  return {
    no_dossier: (dos && (dos.reference || dos.numero_of)) || '',
    numero_of: (dos && dos.numero_of) || '',
    client: (dos && dos.client) || '',
    ref_produit: (dos && (dos.ref_produit || dos.description)) || '',
    machine: (dos && dos.machine_nom) || (S.machine && S.machine.nom) || '',
    fsc_type_requis: fscTypeRequisLabel(dos && dos.fsc_type_requis) || 'FSC',
    operateur_nom: (S.user && S.user.nom) || S.operateur || '',
  };
}

async function imprimerAvertissementFsc(){
  const dos = S.dossier;
  if(!fscDossierRequis(dos)){ showToast('Ce dossier n\'est pas certifié FSC.','danger'); return; }
  // Gabarit et logique d'impression partagés avec le planning : voir
  // app/web/fsc_label_js.py. Rien de spécifique à la saisie de prod ici,
  // seulement la collecte des champs du dossier courant.
  await fscImprimerAvertissement(_fscAvertissementData(dos));
}

async function tracaReprintEtiquette(m){
  if(!m || !m.code_barre){ showToast('Code barre manquant','danger'); return; }
  const data = _tracaBuildLabelData(m);
  set({tracaAutoSaving:true});
  try{
    const r = await apiFetch('/api/print/label',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({usage_key:'reception_matiere', copies:1, data, variante:'compact'}),
    });
    showToast('Étiquette envoyée à '+(r.imprimante||'imprimante'),'success');
  }catch(e){
    const msg = e && e.message ? e.message : String(e);
    if(msg && (msg.includes('Aucune imprimante') || msg.includes('template'))){
      // Pas de défaut utilisateur : afficher le picker
      await _tracaShowPrinterPicker(m, data, msg);
    } else {
      showToast('Impression : '+msg,'danger');
    }
  } finally {
    set({tracaAutoSaving:false});
  }
}

async function _tracaShowPrinterPicker(m, data, warnMsg){
  let imprimantes = [];
  try{
    imprimantes = await apiFetch('/api/print/my-imprimantes');
  } catch(e){
    showToast('Impossible de charger la liste des imprimantes : '+e.message,'danger');
    return;
  }
  if(!imprimantes || !imprimantes.length){
    showToast('Aucune imprimante configurée dans MySifa. Contacte l\'admin.','danger');
    return;
  }
  return new Promise((resolve)=>{
    document.getElementById('traca-printer-picker')?.remove();
    const overlay = document.createElement('div');
    overlay.id = 'traca-printer-picker';
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:1200;display:flex;align-items:center;justify-content:center;padding:20px';
    overlay.addEventListener('click', e=>{ if(e.target===overlay){ overlay.remove(); resolve(); } });
    const card = document.createElement('div');
    card.style.cssText = 'background:var(--card);border:1px solid var(--border);border-radius:14px;padding:22px;max-width:440px;width:100%;max-height:90vh;overflow:auto';
    card.innerHTML = `
      <div style="font-size:16px;font-weight:700;color:var(--text);margin-bottom:6px">Choisir une imprimante</div>
      <div style="font-size:12px;color:var(--muted);margin-bottom:16px">${warnMsg ? String(warnMsg).replace(/</g,'&lt;') : 'Sélectionne l\'imprimante pour l\'étiquette de la bobine.'}</div>
      <select id="_tp-picker" style="width:100%;background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:10px 14px;color:var(--text);font-size:14px;font-family:inherit;outline:none;margin-bottom:12px">
        ${imprimantes.map(i=>`<option value="${i.id}">${(i.poste?i.poste+' — ':'')}${String(i.nom).replace(/</g,'&lt;')}</option>`).join('')}
      </select>
      <label style="display:flex;align-items:center;gap:8px;font-size:13px;color:var(--text2);margin-bottom:16px;cursor:pointer">
        <input type="checkbox" id="_tp-remember" checked style="width:16px;height:16px;cursor:pointer">
        Retenir comme imprimante par défaut pour la réception matière
      </label>
      <div style="display:flex;gap:8px;justify-content:flex-end">
        <button id="_tp-cancel" style="padding:9px 16px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text2);font-size:13px;font-family:inherit;font-weight:600;cursor:pointer">Annuler</button>
        <button id="_tp-go" style="padding:9px 16px;border-radius:10px;border:none;background:var(--accent);color:#000;font-size:13px;font-family:inherit;font-weight:700;cursor:pointer">Imprimer</button>
      </div>
    `;
    overlay.appendChild(card);
    document.body.appendChild(overlay);
    card.querySelector('#_tp-cancel').onclick = ()=>{ overlay.remove(); resolve(); };
    card.querySelector('#_tp-go').onclick = async ()=>{
      const impId = parseInt(card.querySelector('#_tp-picker').value,10);
      const remember = card.querySelector('#_tp-remember').checked;
      if(!impId){ resolve(); return; }
      try{
        const r = await apiFetch('/api/print/label',{
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify({usage_key:'reception_matiere', copies:1, imprimante_id:impId, data, variante:'compact'}),
        });
        if(remember){
          try{
            await apiFetch('/api/print/my-defaults',{
              method:'PUT',
              headers:{'Content-Type':'application/json'},
              body:JSON.stringify({defaults:{reception_matiere:impId}}),
            });
          }catch(e){}
        }
        showToast('Étiquette envoyée à '+(r.imprimante||'imprimante'),'success');
        overlay.remove();
        resolve();
      }catch(e){
        showToast('Erreur : '+(e&&e.message?e.message:String(e)),'danger');
      }
    };
  });
}

async function tracaStartCamera(){
  if(!navigator.mediaDevices?.getUserMedia){
    showToast('Caméra non disponible (page non HTTPS ?)','danger'); return;
  }
  set({tracaScanning:true});
  render(); // render d'abord pour que l'élément video existe
  const video = document.getElementById('tracaVideo');
  if(!video){ set({tracaScanning:false}); return; }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'}});
    video.srcObject = stream;
    S.tracaStream = stream;
    video.play();
    tracaScanLoop(video, stream);
  } catch(err) {
    set({tracaScanning:false});
    showToast('Caméra inaccessible','danger');
  }
}

function tracaStopCamera(){
  if(S.tracaStream){ S.tracaStream.getTracks().forEach(t=>t.stop()); }
  if(S.tracaBarcodeReader){ try{ S.tracaBarcodeReader.reset(); }catch(e){} S.tracaBarcodeReader=null; }
  set({tracaScanning:false, tracaStream:null});
}

async function _loadZXingTraca() {
  if(typeof ZXing !== 'undefined') return true;
  return new Promise(res => {
    const s = document.createElement('script');
    s.src = 'https://cdn.jsdelivr.net/npm/@zxing/library@0.19.1/umd/index.min.js';
    s.onload = () => res(true); s.onerror = () => res(false);
    document.head.appendChild(s);
  });
}

async function tracaScanLoop(video, stream){
  // Latence 1,5s — évite les scans parasites au démarrage
  const SCAN_DELAY_MS = 1500;
  const scanStartTime = Date.now();

  const isAndroidDev = /Android/.test(navigator.userAgent);
  const useNativeDetector = isAndroidDev && ('BarcodeDetector' in window);

  let lastCode = null; let lastTime = 0;
  const onTracaCode = async (code) => {
    if(Date.now() - scanStartTime < SCAN_DELAY_MS) return; // latence démarrage
    const now = Date.now();
    // Anti-dup : même code dans les 3 dernières secondes → ignorer
    if(code === lastCode && now - lastTime < 3000) return;
    lastCode = code; lastTime = now;
    await tracaSaveCode(code);
  };

  if(useNativeDetector) {
    // ── Android : BarcodeDetector (codes 1D) + ZXing decodeFromStream (QR) ──
    await _loadZXingTraca();
    if(typeof ZXing !== 'undefined') {
      const qrHints = new Map();
      qrHints.set(ZXing.DecodeHintType.POSSIBLE_FORMATS, [ZXing.BarcodeFormat.QR_CODE]);
      qrHints.set(ZXing.DecodeHintType.TRY_HARDER, true);
      const qrReader = new ZXing.BrowserMultiFormatReader(qrHints);
      S.tracaBarcodeReader = qrReader;
      qrReader.decodeFromStream(stream, video, (result) => { if(result && S.tracaScanning) onTracaCode(result.getText()); });
    }
    const detector = new BarcodeDetector({formats:['code_128','ean_13','ean_8','qr_code','data_matrix','pdf417','code_39','code_93']});
    async function tick(){
      if(!S.tracaScanning) return;
      try{
        const codes = await detector.detect(video);
        if(codes.length > 0) await onTracaCode(codes[0].rawValue);
      }catch(e){}
      if(S.tracaScanning) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);

  } else {
    // ── iOS + fallback : ZXing canvas loop tous formats ──────────────────────
    const ok = await _loadZXingTraca();
    if(!ok){ showToast('Scanner non disponible sur cet appareil','danger'); tracaStopCamera(); return; }
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d', {willReadFrequently:true});
    const hints = new Map();
    hints.set(ZXing.DecodeHintType.POSSIBLE_FORMATS, [ZXing.BarcodeFormat.CODE_128, ZXing.BarcodeFormat.EAN_13, ZXing.BarcodeFormat.EAN_8, ZXing.BarcodeFormat.QR_CODE, ZXing.BarcodeFormat.DATA_MATRIX, ZXing.BarcodeFormat.CODE_39]);
    hints.set(ZXing.DecodeHintType.TRY_HARDER, true);
    // MultiFormatReader.decodeWithState() et NON BrowserMultiFormatReader.decode() :
    // cette derniere attend un element <video>/<img>, pas un BinaryBitmap. Elle levait
    // un TypeError avale par le catch — le scan restait indefiniment « En attente… ».
    const reader = new ZXing.MultiFormatReader();
    reader.setHints(hints);
    S.tracaBarcodeReader = reader;
    // Passes alternees, une par tick : cadrage du viseur puis plus large, chacune
    // dans les deux orientations. Un echec coute ~150 ms, une lecture ~10 ms.
    const SCAN_PASSES = [
      { zoom: 0.56, rot: 0 }, { zoom: 0.56, rot: 90 },
      { zoom: 0.42, rot: 0 }, { zoom: 0.42, rot: 90 },
      { zoom: 0.75, rot: 0 }, { zoom: 0.75, rot: 90 },
    ];
    let passIndex = 0;
    const loop = () => {
      if(!S.tracaScanning) return;
      if(video.readyState < 2 || !video.videoWidth){ setTimeout(loop, 100); return; }
      try{
        // Recadrage sur le viseur + rotation : deux faces d'un meme constat.
        // (1) Le lecteur 1D binarise chaque ligne sur un histogramme GLOBAL. Une ligne qui
        //     traverse l'etiquette ET le fond (bois clair, carton sombre) prend un seuil qui
        //     noie les barres. Mesure sur une frame reelle en 720p : plein cadre -> echec,
        //     recadre sur le viseur -> lu en 5 ms.
        // (2) RGBLuminanceSource.isRotateSupported() vaut false : TRY_HARDER n'essaie donc
        //     JAMAIS l'orientation a 90 degres. Un code tenu a la verticale — le cas normal
        //     sur une bobine — etait illisible. On tourne nous-memes, canvas carre a l'appui.
        const pass = SCAN_PASSES[passIndex++ % SCAN_PASSES.length];
        const side = Math.min(Math.round(video.videoWidth * pass.zoom), video.videoHeight);
        const sx = (video.videoWidth - side) / 2, sy = (video.videoHeight - side) / 2;
        canvas.width = side; canvas.height = side;
        if (pass.rot) { ctx.translate(side / 2, side / 2); ctx.rotate(Math.PI / 2); ctx.translate(-side / 2, -side / 2); }
        ctx.drawImage(video, sx, sy, side, side, 0, 0, side, side);
        const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
        // getImageData rend du RGBA ; RGBLuminanceSource ne convertit que les
        // Int32Array. Sans cette conversion il lisait R,G,B,A comme 4 pixels gris.
        const gray = new Uint8ClampedArray(canvas.width * canvas.height);
        const px = img.data;
        for (let i = 0, j = 0; i < gray.length; i++, j += 4) gray[i] = (px[j] * 77 + px[j + 1] * 150 + px[j + 2] * 29) >> 8;
        const lum = new ZXing.RGBLuminanceSource(gray, canvas.width, canvas.height);
        const bmp = new ZXing.BinaryBitmap(new ZXing.HybridBinarizer(lum));
        const result = reader.decodeWithState(bmp);
        if(result) { onTracaCode(result.getText()); }
      }catch(e){}
      if(S.tracaScanning) setTimeout(loop, 60);
    };
    setTimeout(loop, 500);
  }
}

/* Correction d'une bobine deja scannee. La fenetre vit dans
   mysifa_bobine_edit.js, partagee avec l'outil de tracabilite de MyProd : le
   conducteur qui corrige un fournisseur retrouve le meme ecran des deux cotes.
   `tracabilite: false` — ici on est sur la machine, le back applique la regle
   normale (auteur du scan ou meme machine), pas l'elargissement fabrication. */
function tracaOuvrirEditBobine(m){
  if(!window.MysBobineEdit){
    showToast('Module de correction non charge — rechargez la page.','danger');
    return;
  }
  window.MysBobineEdit.ouvrir({
    matiere: m,
    tracabilite: false,
    toast: (msg,type)=>showToast(msg,type),
    onSaved: async ()=>{ await loadMatieres(); render(); },
  });
}

/* Catégorie de la bobine (frontal, complexe, glassine), modifiable à la main.
   Corriger ici remonte au poste de déroulement : la bobine change de poste
   sur la machine et la forme de son code est apprise pour les scans suivants. */
async function tracaChangerCategorie(m, categorie){
  if(!categorie || categorie === m.categorie_bobine) return;
  try{
    await apiFetch('/api/fabrication/matieres/'+m.id+'/poste',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({categorie}),
    });
    showToast('Catégorie enregistrée.','success');
    await loadMatieres();
  }catch(e){ showToast(e.message||'Erreur catégorie.','danger'); render(); }
}

function tracaCategorieSelect(m){
  const cat = m.categorie_bobine || '';
  const opts = [['frontal','Frontal'],['complexe','Complexe'],['glassine','Glassine']];
  const sel = h('select',{
    title: cat ? 'Modifier la catégorie de la bobine' : 'Catégorie inconnue — à définir',
    style:{background:'var(--bg)',color:cat?'var(--text)':'var(--muted)',fontFamily:'inherit',
      fontSize:'13px',fontWeight:'600',padding:'5px 8px',borderRadius:'8px',cursor:'pointer',
      border:'1px solid '+(cat?'var(--border)':'var(--warn)')},
    onChange:(e)=>tracaChangerCategorie(m, e.target.value),
  },
    cat ? null : h('option',{value:'',selected:true,disabled:true},'À définir'),
    ...opts.map(([v,l]) => h('option',{value:v,selected:v===cat},l))
  );
  return sel;
}

function renderTracaPanel(){
  const matieres = S.tracaMatieres;
  const machineName = (S.machine&&S.machine.nom)||(S.user&&S.user.machine_nom)||'—';

  // Build table rows
  const tableRows = matieres.length
    ? matieres.slice().reverse().map(m=>{
        const dt = m.scanned_at ? new Date(m.scanned_at) : null;
        const timeStr = dt&&!isNaN(dt) ? dt.toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit'}) : '—';
        const fournisseur = (m.fournisseur || m.fournisseur_manual || '').trim();
        const licence = (m.fournisseur_licence || '').trim();
        const mode = (m.liaison_mode || '').trim();
        const isLinked = mode === 'reception';
        const isManual = mode === 'manual';
        const linkBadge = isLinked
          ? h('span',{style:{fontSize:'10px',fontWeight:'700',padding:'2px 8px',borderRadius:'6px',
              background:'rgba(52,211,153,.12)',color:'var(--success)'}},'Réceptionné')
          : isManual
            ? h('span',{style:{fontSize:'10px',fontWeight:'700',padding:'2px 8px',borderRadius:'6px',
                background:'rgba(148,163,184,.15)',color:'var(--muted)'}},'Manuel')
            : h('span',{style:{color:'var(--muted)',fontStyle:'italic'}},'—');
        const fscWarn = m.fsc_warning === 1 || m.fsc_warning === true;
        return h('tr',null,
          h('td',null,
            h('span',{className:'fab-traca-code'},m.code_barre),
            fscWarn ? h('span',{className:'fab-traca-fsc-warn',title:m.fsc_warning_note||'Alerte certification FSC'},'\u26A0') : null
          ),
          h('td',null, h('button',{
            type:'button',
            className:'trac-four-btn',
            title:'Corriger cette bobine — fournisseur, code barre, commentaire',
            onClick:()=>tracaOuvrirEditBobine(m),
          }, fournisseur
              ? h('span',{className:'fab-traca-supplier'},fournisseur)
              : h('span',{style:{color:'var(--muted)',fontStyle:'italic'}},'—'))),
          h('td',null,tracaCategorieSelect(m)),
          h('td',null,licence ? h('span',{className:'fab-traca-licence',style:{fontFamily:'monospace',fontSize:'12px'}},licence) : h('span',{style:{color:'var(--muted)',fontStyle:'italic'}},'—')),
          h('td',null,linkBadge),
          h('td',null,m.no_dossier||h('span',{style:{color:'var(--muted)',fontStyle:'italic'}},'—')),
          h('td',null,m.herite_de_dossier
            ? h('span',{title:'Restée montée sur la machine, reprise sans rescan'},'Héritée · '+m.herite_de_dossier)
            : timeStr),
          h('td',{style:{whiteSpace:'nowrap',textAlign:'right'}},
            h('div',{className:'fab-traca-actions'},
              h('button',{className:'fab-traca-print',title:'Réimprimer étiquette (bobine à remettre en stock)',
                onClick:()=>tracaReprintEtiquette(m)},svgIcon('printer',14)),
              h('button',{className:'fab-traca-edit',title:'Corriger la bobine (fournisseur, code barre, commentaire)',
                'aria-label':'Corriger la bobine '+(m.code_barre||''),
                onClick:()=>tracaOuvrirEditBobine(m)},svgIcon('edit',14)),
              h('button',{
                className:'fab-traca-comment'+(m.commentaire?' has-comment':''),
                title: m.commentaire ? ('Commentaire : '+m.commentaire) : 'Ajouter un commentaire',
                onClick:()=>set({showTracaCommentModal:true, tracaCommentId:m.id, tracaCommentText:m.commentaire||''})
              }, svgIcon(m.commentaire?'edit':'message-square',14)),
              h('button',{className:'fab-traca-del',title:'Supprimer',
                onClick:()=>tracaDeleteMatiere(m.id)},svgIcon('trash',14))
            )
          )
        );
      })
    : [h('tr',null,h('td',{colSpan:'8',className:'fab-traca-empty'},
        S.tracaLoading ? 'Chargement…' : 'Aucune bobine scannée aujourd\'hui'
      ))];

  // Manual input
  const manualInp = h('input',{
    type:'text',className:'fab-traca-manual',
    placeholder:'Code barre manuel (Entrée)',
    value:S.tracaManual||'',
  });
  manualInp.addEventListener('input',e=>{ S.tracaManual=e.target.value; });
  manualInp.addEventListener('keydown',async e=>{
    if(e.key==='Enter'){e.preventDefault();await tracaSaveCode(S.tracaManual);}
  });

  const camBtn = S.tracaScanning
    ? h('button',{className:'fab-btn fab-btn-danger fab-btn-sm',onClick:()=>tracaStopCamera()},
        svgIcon('video-off',14),' Stopper')
    : h('button',{className:'fab-btn fab-btn-primary fab-btn-sm',onClick:()=>tracaStartCamera()},
        svgIcon('camera',14),' Scanner');

  const addBtn = h('button',{
    className:'fab-btn fab-btn-ghost fab-btn-sm',
    disabled:!(S.tracaManual&&S.tracaManual.trim()),
    onClick:()=>tracaSaveCode(S.tracaManual)
  }, svgIcon('plus-circle',14),' Ajouter');

  const tracaGuideBtn = h('button',{
    type:'button',
    style:{
      display:'flex',alignItems:'center',gap:'6px',padding:'6px 12px',borderRadius:'6px',
      border:'1.5px solid #fb923c',background:'rgba(251,146,60,.10)',color:'#fb923c',
      fontSize:'12px',fontWeight:'600',cursor:'pointer',fontFamily:'inherit',whiteSpace:'nowrap',
    },
    onMouseEnter:(e)=>{ e.currentTarget.style.opacity='0.75'; },
    onMouseLeave:(e)=>{ e.currentTarget.style.opacity='1'; },
    onClick:async ()=>{
      await loadFournisseursFSC();
      if(typeof showTracaGuide==='function') showTracaGuide(null, '', FOURNISSEURS_FSC);
    },
  }, svgIcon('scan',12),' Quel code scanner ?');

  return h('div',{className:'fab-main'},
    h('div',{className:'fab-main-head'},
      h('span',{className:'fab-main-title'}, svgIcon('scan',16),' Traçabilité matières'),
      S.dossier ? h('span',{style:{fontSize:'12px',fontWeight:'700',
          color:(S.dossier.fictif||isFictifDossierRef(S.dossier.reference))?'#a78bfa':'var(--accent)'}},
        fabDossierRefLabel(S.dossier)) : null,
      h('span',{className:'fab-main-sub'},machineName)
    ),
    // Le bandeau « Dossier FSC — <type> » qui vivait ici a été remplacé par
    // le bandeau global (renderFscBanner), injecté en tête de TOUS les
    // onglets par render(). Il n'en reste que le raccourci vers le rapport,
    // utile précisément quand on est dans l'onglet Traça.
    S.dossier && (S.dossier.fsc_requis === 1 || S.dossier.fsc_requis === true)
      ? h('div', {
          style: {
            display: 'flex', alignItems: 'center', justifyContent: 'flex-end',
            padding: '6px 14px', gap: '10px',
            borderBottom: '1px solid var(--border)',
          }
        },
        h('button', {
          className: 'fab-btn fab-btn-ghost fab-btn-sm',
          style: { fontSize: '11px', flexShrink: '0' },
          onClick: () => openTracabiliteModal(S.dossier.reference || S.dossier.numero_of || ''),
        }, 'Rapport traçabilité FSC')
      )
      : null,
    h('div',{className:'fab-traca-layout'},
      // Scan row
      h('div',{className:'fab-traca-scan-row'},
        manualInp,
        addBtn,
        camBtn,
        tracaGuideBtn
      ),
      // Camera preview
      S.tracaScanning ? h('div',{className:'fab-traca-video-wrap'},
        h('video',{id:'tracaVideo',autoplay:true,playsinline:true,muted:true}),
        h('div',{className:'fab-traca-scan-line'})
      ) : null,
      // Status
      S.tracaAutoSaving ? h('div',{className:'fab-traca-status fab-traca-saving'},
        h('div',{className:'fab-spinner',style:{width:'12px',height:'12px',borderWidth:'1.5px'}}),'Enregistrement…'
      ) : h('div',{className:'fab-traca-status'},
        matieres.length+' bobine'+(matieres.length!==1?'s':''),' enregistrée'+(matieres.length!==1?'s':''),' aujourd\'hui',
        S.dossier ? (' — Dossier '+fabDossierRefLabel(S.dossier)) : ''
      ),
      // Table
      h('div',{className:'fab-traca-table-wrap'},
        h('table',{className:'fab-traca-table'},
          h('thead',null,h('tr',null,
            h('th',null,'Code barre'),
            h('th',null,'Fournisseur'),
            h('th',null,'Catégorie'),
            h('th',null,'Licence FSC'),
            h('th',null,'Liaison'),
            h('th',null,'Dossier'),
            h('th',null,'Heure'),
            h('th',null,'')
          )),
          h('tbody',null,...tableRows)
        )
      )
    )
  );
}

function _fmtDateStockProd(iso){
  if(!iso) return '—';
  const s = String(iso);
  const d = s.slice(0,10).split('-');
  const hm = s.length >= 16 ? s.slice(11,16) : '';
  if(d.length===3) return d[2]+'/'+d[1]+(hm?' '+hm:'');
  return s;
}
function _fmtU(n, unit){
  const num = Number(n||0);
  const s = num.toLocaleString('fr-FR');
  return s + (unit ? ' '+unit : '');
}
async function loadStockProduction(){
  set({stockProdLoading:true});
  _loadStockEmplacements();
  try{
    const d = await apiFetch('/api/stock/sortie-prod');
    set({stockProdZ1: d || {refs:[],total_unites:0,nb_refs:0}, stockProdLoading:false});
  }catch(e){
    set({stockProdZ1: {refs:[],total_unites:0,nb_refs:0,_err: e.message||'Erreur de chargement.'},
         stockProdLoading:false});
  }
}
let _stockModalsWired = false;
function _wireStockModals(){
  if(_stockModalsWired) return;
  if(!window.MySifaStockModals){
    showToast('Modales de stock indisponibles — rechargez la page.','danger');
    return;
  }
  // Adaptateur : Saisie Prod n'a ni le meme constructeur DOM ni le meme
  // etat que MyStock. On ne fournit que ce qui est specifique a cette page ;
  // le module utilise ses helpers de rendu par defaut pour le reste.
  window.MySifaStockModals.configure({
    api: (path, opts) => apiFetch(path, opts),
    showToast: (msg, type) =>
      showToast(msg, (type === 'error' || type === 'danger') ? 'danger' : 'success'),
    getStockEmplacements: () => (S.stockEmplacements || []),
    emplacements: () => (S.stockEmplacements || []),
    stockAtEmpl: async (produitId, empl) => {
      if(!produitId || !empl) return 0;
      try{
        const d = await apiFetch('/api/stock/produits/' + produitId);
        const row = (d.emplacements||[]).find(
          e => String(e.emplacement||'').toUpperCase() === String(empl).toUpperCase());
        return row ? (parseFloat(row.quantite)||0) : 0;
      }catch(e){ return 0; }
    },
    // Saisie Prod n'expose aucune selection de produit / emplacement :
    // les champs correspondants restent vides cote modale, ce qui est le
    // comportement attendu pour une saisie atelier.
    state: () => ({ tab:'production', matieres: S.stockMatieres || null,
                    selProduit:null, selEmpl:null, selMatiere:null,
                    fabStockMode:true }),
    setMatieres: (v) => { S.stockMatieres = v; },
    uniteVenteDefaut: (window.__STOCK_UNITE_VENTE_DEFAUT__ || 'étiquette'),
    emplSortieProd: 'Z1',
    // Toute ecriture rafraichit la liste Z1 de la page, sans rechargement.
    reload: async () => { await loadStockProduction(); render(); },
  });
  _stockModalsWired = true;
}
function _stockGoTo(action, produit){
  // Ouvre la modale MyStock correspondante sans quitter Saisie Prod.
  // action = 'entree-mp' | 'sortie-mp' | 'entree-z1' | 'sortie-z1'
  // `produit` (facultatif) pre-remplit la modale : c'est ce que font les
  // boutons Ajouter / Retirer d'une ligne Z1, qui visent une reference precise.
  _wireStockModals();
  if(!_stockModalsWired) return;
  try{
    if(produit){
      const t = String(action||'').indexOf('sortie') === 0 ? 'sortie' : 'entree';
      window.MySifaStockModals.openPf(t, produit, 'Z1');
    } else {
      window.MySifaStockModals.open(action);
    }
  }catch(e){
    showToast(e?.message || 'Impossible d ouvrir la saisie.','danger');
  }
}
function _z1Produit(r){
  // Forme attendue par la modale produit fini de MyStock.
  return { id:r.id, reference:r.reference, designation:r.designation, unite:r.unite };
}
async function _loadStockEmplacements(){
  if(S.stockEmplacements) return;
  try{
    const d = await apiFetch('/api/stock/emplacements-list');
    S.stockEmplacements = Array.isArray(d) ? d.map(x => (x && x.emplacement) || x) : [];
  }catch(e){ S.stockEmplacements = []; }
}
function _buildStockActionCard(opts){
  return h('button',{
    className:'fab-prod-card fab-prod-card-'+opts.kind,
    type:'button',
    onClick:opts.onClick,
  },
    h('div',{className:'fab-prod-card-ico'}, svgIcon(opts.icon,22)),
    h('div',{className:'fab-prod-card-txt'},
      h('div',{className:'fab-prod-card-title'}, opts.title),
      h('div',{className:'fab-prod-card-sub'}, opts.sub),
    )
  );
}
function _renderStockZ1List(){
  const z1 = S.stockProdZ1 || {refs:[],total_unites:0,nb_refs:0};
  const currentName = String((S.user && S.user.nom) || '').trim().toLowerCase();

  const head = h('div',{className:'fab-prod-z1-head'},
    h('div',null,
      h('div',{className:'fab-prod-z1-title'},
        svgIcon('package',16),
        ' Contenu Z1 — En attente sortie de prod',
      ),
      h('div',{className:'fab-prod-z1-sub'},
        z1.nb_refs ?
          (z1.nb_refs + ' référence' + (z1.nb_refs>1?'s':'') + ' · '
           + Number(z1.total_unites||0).toLocaleString('fr-FR')
           + ' unité' + ((z1.total_unites||0)>1?'s':''))
          : 'Aucun produit en Z1.'
      ),
    ),
    h('button',{
      className:'fab-prod-z1-refresh',
      type:'button',
      title:'Rafraîchir',
      onClick:()=>loadStockProduction()
    }, svgIcon('refresh-ccw',14),' Actualiser'),
  );

  let body;
  if(S.stockProdLoading){
    body = h('div',{className:'fab-prod-empty'},'Chargement…');
  } else if(z1._err){
    body = h('div',{className:'fab-prod-err'}, z1._err);
  } else if(!z1.refs || !z1.refs.length){
    body = h('div',{className:'fab-prod-empty'},
      h('div',{style:{fontSize:'24px',color:'var(--muted)',marginBottom:'4px'}},'·'),
      h('div',null,'Aucune sortie de production enregistrée.'),
      h('div',{className:'fab-prod-empty-hint'},
        'Cliquez sur « Entrée Z1 » pour ajouter ce qui sort de production.'
      ),
    );
  } else {
    const rows = z1.refs.map(r => {
      const lineOp = String(r.dernier_operateur || '').trim().toLowerCase();
      const canEdit = currentName && lineOp && currentName === lineOp;
      const rightChildren = [
        h('div',{className:'fab-prod-z1-qty'}, _fmtU(r.quantite||0, r.unite||'')),
      ];
      if(canEdit){
        rightChildren.push(h('div',{className:'fab-prod-z1-actions'},
          h('button',{
            className:'fab-prod-z1-btn fab-prod-z1-btn-add',
            type:'button',
            title:'Ajouter une quantité à cette référence',
            onClick:(ev)=>{ ev.stopPropagation(); _stockGoTo('entree-z1', _z1Produit(r)); },
          }, svgIcon('plus-circle',12),' Ajouter'),
          h('button',{
            className:'fab-prod-z1-btn fab-prod-z1-btn-edit',
            type:'button',
            // « Retirer » et non « Modifier » : on corrige une quantité par un
            // mouvement de sortie trace, jamais en réécrivant le total. C'est
            // la seule correction compatible avec la traçabilité FSC, et elle
            // vaut pour tout le monde — pas seulement pour les lots certifiés.
            title:'Retirer une quantité de cette référence (sortie tracée)',
            onClick:(ev)=>{ ev.stopPropagation(); _stockGoTo('sortie-z1', _z1Produit(r)); },
          }, svgIcon('minus-circle',12),' Retirer'),
        ));
      }
      // `r.fsc` vient de /api/stock/sortie-prod, qui regroupe désormais par
      // (produit, segment FSC) : un même produit présent en certifié et en
      // non certifié sort sur deux lignes, et c'est ce badge qui les
      // distingue. Sans lui, l'écran afficherait deux lignes identiques avec
      // des quantités différentes.
      const rFsc = !!r.fsc;
      const rEcart = !!r.fsc_ecart;
      return h('div',{className:'fab-prod-z1-row'+(rFsc?' is-fsc':'')},
        h('div',{className:'fab-prod-z1-left'},
          h('div',{className:'fab-prod-z1-ref'},
            r.reference || '—',
            rFsc ? h('span',{
              className:'fab-fsc-badge'+(rEcart?' is-ecart':''),
              style:{marginLeft:'7px'},
              title: rEcart
                ? 'Produit FSC — traçabilité matière incomplète ou en écart sur le dossier d\'origine'
                : ('Produit certifié FSC' + (r.no_dossier ? ' — dossier ' + r.no_dossier : '')),
            }, 'FSC') : null
          ),
          h('div',{className:'fab-prod-z1-des'}, r.designation || ''),
          h('div',{className:'fab-prod-z1-meta'},
            h('span',{className:'fab-prod-z1-meta-date'},
              svgIcon('clock',11),' '+ _fmtDateStockProd(r.derniere_entree || r.date_fifo)),
            h('span',{className:'fab-prod-z1-meta-op'},
              svgIcon('users',11),' '+ (r.dernier_operateur || '—')),
          ),
        ),
        h('div',{className:'fab-prod-z1-right'}, ...rightChildren)
      );
    });
    body = h('div',{className:'fab-prod-z1-list'}, ...rows);
  }

  return h('div',{className:'fab-prod-z1-card'}, head, body);
}

// Entrée et sortie de matière première : réservées depuis que le stock MP
// s'alimente et se défalque tout seul. Le serveur refuse de toute façon
// (_STOCK_MP_MOUVEMENT_ROLES) — ici on ne montre pas un bouton qui ne peut
// que renvoyer une erreur. La sortie de tête d'impression du repiquage, elle,
// reste ouverte : c'est une consommation au poste, pas un mouvement décidé.
function _peutMouvementMp(){
  const r = S.user && S.user.role;
  return r === 'superadmin' || r === 'direction' || r === 'administration_technique';
}

function renderStatsPanel(){
  // Vue Stock native — miroir visuel de MyStock (buildProductionView),
  // sans iframe, alimentée par /api/stock/sortie-prod.  Les clics sur
  // les 4 cartes redirigent vers /stock?tab=production&auto=<action>
  // pour ouvrir la modale correspondante (les modales de MyStock ne
  // sont pas dupliquées ici).
  return h('div',{className:'fab-main fab-stock-native'},
    h('div',{className:'fab-prod-head'},
      h('h2',{className:'fab-prod-head-title'}, 'Production'),
      h('div',{className:'fab-prod-head-sub'},
        _peutMouvementMp()
          ? 'Saisie rapide des entrées/sorties matières premières et sortie de production (Z1).'
          : 'Sortie de production (Z1). Les matières premières entrent par les réceptions et sortent au déstockage des dossiers.'),
    ),
    h('div',{className:'fab-prod-grid'},
      ...(_peutMouvementMp() ? [
        _buildStockActionCard({
          kind:'mp-in',  icon:'log-in',      title:'Entrée MP',
          sub:'Réception matière',
          onClick:()=>_stockGoTo('entree-mp'),
        }),
        _buildStockActionCard({
          kind:'mp-out', icon:'log-out',     title:'Sortie MP',
          sub:'Consommation production',
          onClick:()=>_stockGoTo('sortie-mp'),
        }),
      ] : []),
      _buildStockActionCard({
        kind:'z1-in',  icon:'plus-circle', title:'Entrée Z1',
        sub:'Sortie de production',
        onClick:()=>_stockGoTo('entree-z1'),
      }),
      _buildStockActionCard({
        kind:'z1-out', icon:'edit',        title:'Sortie Z1',
        sub:'Corriger / retirer',
        onClick:()=>_stockGoTo('sortie-z1'),
      }),
    ),
    _renderStockZ1List()
  );
}

/* ── Onglet Qualité : pesées par front ───────────────────────────
   La vue vient de static/mysifa_pesees.js : un élément durable, rendu une
   fois et reposé à chaque render() — ses filtres, ses sections dépliées,
   son défilement et le texte en cours de frappe survivent au
   rafraîchissement automatique.
   Machine par défaut : celle de l'opérateur. */
// Défilement de l'onglet : le panneau est recréé à chaque render().
let _fabQualiteHaut = 0;
// Lien « Inspections des produits finis » du widget Poids de colle.
window.mysifaAllerInspections = () => { set({qualiteSous:'pesees'}); void switchFabTab('qualite'); };
function _fabQualiteSous(sous){
  if(sous === S.qualiteSous) return;
  _fabQualiteHaut = 0;
  set({qualiteSous: sous});
}
/* Test qualité à la demande : les alertes actives de la machine qui ont des
   mesures (GET /api/maintenance/alerts/a-la-demande). Le bouton ouvre la
   carte de l'alerte (MysifaAlerts.ouvrir) au moment choisi par l'opérateur ;
   sa validation est celle de l'alerte (même /ack, même historique). Étape
   de saisie : rien dans l'adresse. */
async function _fabChargerTestsQualite(machine){
  S.testsQualite = {machine, items:null, charge:true, erreur:''};
  let items = [], erreur = '';
  try{
    const d = await apiFetch('/api/maintenance/alerts/a-la-demande?machine='+encodeURIComponent(machine));
    items = (d && Array.isArray(d.items)) ? d.items : [];
  }catch(e){ erreur = (e && e.message) || 'Lecture impossible.'; }
  if(!S.testsQualite || S.testsQualite.machine !== machine) return;
  set({testsQualite:{machine, items, charge:false, erreur}});
}
function _fabLancerTestQualite(a){
  if(!window.MysifaAlerts || typeof window.MysifaAlerts.ouvrir !== 'function'){
    showToast('Module des alertes indisponible — rechargez la page.','danger');
    return;
  }
  void window.MysifaAlerts.ouvrir(a, {machine:(S.machine && S.machine.nom) || ''});
}
// Une réponse validée ajoute des mesures : la vue des inspections les relit.
window.addEventListener('mysifa-alerte-validee', ()=>{
  const P = window.MySifaPesees;
  if(S.fabTab==='qualite' && P && typeof P.recharger === 'function') P.recharger();
});
function _fabTestsQualiteBarre(machine){
  if(!machine) return null;
  const tq = S.testsQualite;
  if(!tq || tq.machine !== machine){ void _fabChargerTestsQualite(machine); return null; }
  if(tq.charge) return null;
  if(tq.erreur) return h('div',{className:'fab-prod-head-sub'},'Tests qualité indisponibles — '+tq.erreur);
  const items = tq.items || [];
  if(!items.length) return null;
  const seul = items.length === 1;
  return h('div',{className:'fab-tests-qualite'},
    h('div',null,
      h('div',{className:'fab-tests-qualite-titre'}, seul ? items[0].nom : 'Tests qualité'),
      h('div',{className:'fab-tests-qualite-sub'},
        'À faire au moment voulu, sans attendre l\'alerte. La validation compte comme celle de l\'alerte.')),
    h('div',{className:'fab-tests-qualite-btns'},
      ...items.map(a => h('button',{type:'button', className:'fab-btn fab-btn-primary',
          title:'Ouvrir le questionnaire « '+a.nom+' »', onClick:()=>_fabLancerTestQualite(a)},
        svgIcon('plus-circle',16), seul ? 'Faire le test maintenant' : a.nom))));
}
/* Onglet En direct : vue durable de static/mysifa_machine_direct.js, la
   machine de la session en tête. */
function renderDirectPanel(){
  const D = window.MySifaMachineDirect;
  if(!D) return h('div',{className:'fab-main fab-prod-head-sub'},'Module indisponible — recharger la page.');
  return h('div',{className:'fab-main'}, D.vue({machine:(S.machine && S.machine.nom) || ''}));
}
/* Onglet Aide machine : vue durable de static/mysifa_aide_machine.js. */
function renderAidePanel(){
  const A = window.MySifaAideMachine;
  if(!A) return h('div',{className:'fab-main fab-prod-head-sub'},'Module indisponible — recharger la page.');
  const d = S.dossier;
  return A.vue({machine:(S.machine && S.machine.nom) || '',
    machines:(S.machines || []).map(m => m.nom).filter(Boolean),
    noDossier:(d && (d.reference || d.no_dossier)) || ''});
}
function renderQualitePanel(){
  const P = window.MySifaPesees, MM = window.MySifaMaintSaisie;
  const machine = (S.machine && S.machine.nom) || '';
  const sous = S.qualiteSous === 'maintenance' ? 'maintenance' : 'pesees';
  const carte = (cle, icone, titre, texte) => h('button',{
      type:'button', className:'fab-prod-card fab-prod-card-'+cle,
      'aria-pressed': sous===cle ? 'true' : 'false', onClick:()=>_fabQualiteSous(cle)},
    h('div',{className:'fab-prod-card-ico'}, svgIcon(icone,22)),
    h('div',{className:'fab-prod-card-txt'},
      h('div',{className:'fab-prod-card-title'}, titre),
      h('div',{className:'fab-prod-card-sub'}, texte)));
  const wrap = h('div',{className:'fab-main fab-qualite',
      onScroll:e=>{ _fabQualiteHaut = e.currentTarget.scrollTop; }},
    h('div',{className:'fab-qualite-nav',role:'group','aria-label':'Qualité'},
      carte('pesees', 'balance', 'Inspections des produits finis', 'Pesées et mesures, dossier par dossier'),
      carte('maintenance', 'tool', 'Opérations de maintenance', 'Enregistrer une intervention')));
  const barre = _fabTestsQualiteBarre(machine);
  if(barre) wrap.appendChild(barre);
  // Opérations de maintenance : enregistrées dans MyMaintenance.
  if(sous === 'maintenance' && MM) wrap.appendChild(MM.vue({machine, role:(S.user && S.user.role) || '',
    machines:(S.machines || []).map(m => m.nom).filter(Boolean)}));
  else if(sous === 'pesees' && P) wrap.appendChild(P.vue({machine}));
  else wrap.appendChild(h('div',{className:'fab-prod-head-sub'},'Module indisponible.'));
  // Sortie puis remise dans la page, les vues perdent focus et défilement :
  // les modules les ont suivis et les rendent une fois la page reconstruite.
  queueMicrotask(()=>{
    if(wrap.isConnected) wrap.scrollTop = _fabQualiteHaut;
    if(P && sous === 'pesees') P.retablir();
  });
  return wrap;
}

function renderMain(){
  if(S.fabTab==='of'){
    return h('div',{className:'fab-of-panel',style:{display:'flex',flexDirection:'column',flex:'1',minHeight:0}},
      // Sous-navigation OF / Fiches techniques
      h('div',{style:{display:'flex',borderBottom:'1px solid var(--border)',padding:'0 16px',gap:'0',flexShrink:0}},
        h('button',{
          style:`padding:10px 16px;font-size:12px;font-weight:600;border:none;background:transparent;cursor:pointer;border-bottom:2px solid ${S.ofSubTab==='of'?'var(--accent)':'transparent'};color:${S.ofSubTab==='of'?'var(--accent)':'var(--muted)'};font-family:inherit`,
          onClick:()=>{ set({ofSubTab:'of'}); render(); },
        },'Ordres de fabrication'),
        h('button',{
          style:`padding:10px 16px;font-size:12px;font-weight:600;border:none;background:transparent;cursor:pointer;border-bottom:2px solid ${S.ofSubTab==='fiche'?'var(--accent)':'transparent'};color:${S.ofSubTab==='fiche'?'var(--accent)':'var(--muted)'};font-family:inherit`,
          onClick:async()=>{ set({ofSubTab:'fiche'}); await loadFiches(); render(); },
        },'Fiches techniques'),
      ),
      // Contenu du sous-onglet actif
      h('div',{style:{flex:'1',minHeight:0,overflow:'auto'}},
        S.ofSubTab==='fiche' ? renderFichesPanel() : renderOfPanel()
      ),
    );
  }
  if(S.fabTab==='print') return renderPrintPanel();
  if(S.fabTab==='traca') return renderTracaPanel();
  if(S.fabTab==='qualite') return renderQualitePanel();
  if(S.fabTab==='stats') return renderStatsPanel();
  if(S.fabTab==='aide') return renderAidePanel();
  if(S.fabTab==='direct') return renderDirectPanel();

  // Vue Repiquage : machine effective = Repiquage → vue simplifiée (saisies code 92)
  if(isRepiquageMode()) return renderRepiquageMain();

  const hasAlert = S.etat==='en_arret' && S.saisies.length>0;
  const arrLen = S.saisies.filter(s=>s.operation_category==='arret').length;

  let alert = null;
  if(S.etat==='en_arret'){
    const last = S.lastSaisie;
    const since = last ? fmtTime(last.date_operation) : '';
    alert = h('div',{className:'fab-alert fab-alert-warn'},
      svgIcon('alert',14),
      'Arrêt en cours depuis '+since+' — '+((S.lastSaisie&&S.lastSaisie.operation)||'')
    );
  }
  const isAdminUserMain = S.user && ((S.user.role==='superadmin'||S.user.role==='administration'||S.user.role==='administration_ventes'||S.user.role==='administration_technique'||S.user.role==='direction'));
  const canAdminView = !!isAdminUserMain;
  const isAdminView = canAdminView && S.saisieViewMode==='admin';
  if(S.operateur && !S.machine && !isAdminUserMain){
    alert = h('div',{className:'fab-alert fab-alert-warn'},
      svgIcon('alert',14),
      'Aucune machine liée à votre compte — contactez un administrateur'
    );
  }

  // Vue admin : colonnes et types de lignes choisis par les bascules.
  // Vue opérateur : colonnes fixes (Client, Métrages, Commentaire).
  const aff = isAdminView ? fabAdminAffichage() : null;
  const col = k => isAdminView ? !!aff[k] : (k==='client'||k==='metrages'||k==='commentaire');
  const rowsTous = isAdminView ? [...(S.saisiesAdmin||[])] : [...S.saisies]; // admin: global / opérateur: perso
  const rows = isAdminView ? rowsTous.filter(s=>fabAdminLigneVisible(s, aff)) : rowsTous;

  const tableHead = h('tr',null,
    h('th',null,'Heure'),
    ...(col('machine') ? [h('th',null,'Machine')] : []),
    ...(isAdminView ? [h('th',null,'Opérateur')] : []),
    ...(col('dossier') ? [h('th',null,'Dossier')] : []),
    ...(col('client') ? [h('th',null,'Client')] : []),
    h('th',null,'Opération'),
    ...(col('duree') ? [h('th',null,'Durée')] : []),
    ...(col('metrages') ? [h('th',null,'Métrages')] : []),
    ...(col('quantite') ? [h('th',null,'Quantité')] : []),
    ...(col('commentaire') ? [h('th',null,'Commentaire')] : []),
    ...(isAdminView ? [] : [h('th',null,'')])
  );
  const nbCols = tableHead.children ? tableHead.children.length : 6;

  // Relais : saisies d'un autre conducteur sur le dossier en cours, même
  // machine. Repliées par défaut, lecture seule, avant les saisies du jour.
  const autres = isAdminView ? [] : (S.saisiesAutres||[]);
  const autresRef = S.dossier ? String(S.dossier.reference||'') : '';
  const autresOuverts = !!autres.length && S.autresOuvertsRef===autresRef;
  const autresRows = autres.length ? [renderAutresToggle(autres, autresOuverts, autresRef),
    ...(autresOuverts ? autres.map(renderAutreRow) : [])] : [];

  const tableBody = rows.length
    ? rows.map((s,i)=>{
        const isLast = i===rows.length-1; // dernière saisie = en bas
        const code = s.operation_code||'';
        const cat = s.operation_category||'';
        const op = OPS[code]||{};
        const chipColor = severityColor(s.operation_severity) || catColor(cat);

        let metrageText = '';
        const mDeb = s.metrage_total_debut ?? s.metrage_prevu;
        const mFin = s.metrage_total_fin   ?? s.metrage_reel;
        if(mDeb!=null) metrageText += 'Déb. '+fN(mDeb)+' m';
        if(mFin!=null) metrageText += (metrageText?' | ':'')+' Fin '+fN(mFin)+' m';
        // Annulation de dossier : on affiche directement la matière consommée
        // avant l'annulation, c'est l'info utile pour l'opérateur.
        if(code==='90' && mDeb!=null && mFin!=null)
          metrageText += (metrageText?' | ':'')+'⇒ '+fN(Math.max(0,mFin-mDeb))+' m consommés';
        const qteText = (s.quantite_traitee&&Number(s.quantite_traitee)>0) ? fN(s.quantite_traitee)+' étiq.' : '';
        if(qteText && !col('quantite')) metrageText += (metrageText?' | ':'')+qteText;
        // Changement d'outil : le compteur releve. Les deux numeros, eux, sont
        // dans le commentaire de la saisie — c'est la colonne que tout le monde
        // lit, ici comme en retour de prod.
        if(s.metrage_compteur!=null) metrageText += (metrageText?' | ':'')+'Compteur '+fN(s.metrage_compteur)+' m';

        const commentBtn = isAdminView ? null : h('button',{
          className:'fab-comment-btn',
          title:'Ajouter/modifier un commentaire',
          onClick:()=>set({showCommentModal:true, commentSaisieId:s.id, commentText:s.commentaire||''})
        }, svgIcon(s.commentaire?'edit':'message-square',13));

        const opNom = (s.operateur_nom || s.operateur || '—');
        let clientNom = (s.client || '').trim();
        if(!clientNom){
          const ref = String(s.no_dossier||'').trim();
          if(ref && S.dossier && String(S.dossier.reference||'').trim()===ref)
            clientNom = (S.dossier.client||'').trim();
        }
        const fictifRow = isFictifSaisieRow(s);
        const annuleRow = !!Number(s.est_annule||0);
        // Saisie d'un cycle annule qui compte toujours : marquee, pas barree.
        const cycleAnnule = !annuleRow && !!String(s.annule_motif||'').trim()
                            && code !== '90';
        const opLblStyle = fictifRow
          ? null
          : {color:isLast?'var(--text)':'var(--text2)',fontWeight:isLast?'700':'500'};
        return h('tr',{className:'fab-table-row'+(isLast?' fab-row-last':'')+(fictifRow?' fab-row-fictif':'')+(annuleRow?' fab-row-annule':''),
          title: annuleRow ? ('Saisie annulee avec le dossier'+(s.annule_motif?' — '+s.annule_motif:''))
               : cycleAnnule ? ('Cycle annule — '+s.annule_motif+' · la saisie reste comptee') : undefined},
          h('td',null, heureSaisie(s.date_operation)),
          ...(col('machine') ? [h('td',null, s.machine
            ? h('span',{className:'fab-machine-cell'}, s.machine)
            : h('span',{style:{color:'var(--muted)',fontSize:'11px'}},'—'))] : []),
          ...(isAdminView ? [h('td',null, h('span',{style:fictifRow?undefined:{fontWeight:'800',color:'var(--text)'}}, opNom))] : []),
          ...(col('dossier') ? [h('td',null, String(s.no_dossier||'').trim()
            ? h('span',{className:'fab-client-cell',title:String(s.no_dossier)}, String(s.no_dossier))
            : h('span',{style:{color:'var(--muted)',fontSize:'11px'}},'—'))] : []),
          ...(col('client') ? [h('td',null, clientNom
            ? h('span',{className:'fab-client-cell',title:clientNom}, clientNom)
            : h('span',{style:{color:'var(--muted)',fontSize:'11px'}},'—'))] : []),
          h('td',null, h('span',{className:'fab-op-cell',title:'Code '+code},
            h('span',{className:'fab-op-dot',style:{background:chipColor}}),
            h('span',{...(opLblStyle?{style:opLblStyle}:{})}, op.label||s.operation||code)),
            annuleRow ? h('span',{className:'fab-annule-tag'},'Annulé') : null,
            cycleAnnule ? h('span',{className:'fab-annule-tag',style:{opacity:'.75'}},'Cycle annulé') : null),
          ...(col('duree') ? [h('td',null, fabDureeTexte(s.duree_heures)
            ? h('span',{className:'fab-metrage'}, fabDureeTexte(s.duree_heures))
            : h('span',{style:{color:'var(--muted)',fontSize:'11px'}},'—'))] : []),
          ...(col('metrages') ? [h('td',null, metrageText
            ? (!isAdminView && relevesCorrigeables(s).length
                ? h('button',{type:'button',className:'fab-metrage-btn',
                    title:'Corriger le métrage relevé',
                    onClick:()=>ouvrirCorrectionMetrage(s)},
                    metrageText, svgIcon('edit',11))
                : h('span',{className:'fab-metrage'},metrageText))
            : null)] : []),
          ...(col('quantite') ? [h('td',null, qteText
            ? h('span',{className:'fab-metrage'}, qteText)
            : h('span',{style:{color:'var(--muted)',fontSize:'11px'}},'—'))] : []),
          ...(col('commentaire') ? [h('td',{className:'fab-td-comment'}, s.commentaire
            ? h('span',{className:'fab-comment-cell',title:s.commentaire}, s.commentaire)
            : h('span',{style:{color:'var(--muted)',fontSize:'11px'}},'—')
          )] : []),
          ...(isAdminView ? [] : [h('td',null, commentBtn)])
        );
      })
    : [h('tr',null,
        h('td',{colspan:String(nbCols)},
          h('div',{className:'fab-empty'},
            h('div',{className:'fab-empty-icon'},svgIcon('file',32)),
            (isAdminView && rowsTous.length)
              ? 'Toutes les saisies du jour sont masquées par les bascules Lignes'
              : S.etat==='sans_session'
              ? 'Commencez par enregistrer votre arrivée'
              : 'Aucune saisie aujourd\'hui'
          )
        )
      )];

  return h('div',{className:'fab-main'},
    h('div',{className:'fab-main-head'},
      h('span',{className:'fab-main-title'}, S.dossier
        ? h('span',null,'Dossier : ',
            h('span',{className:(S.dossier.fictif||isFictifDossierRef(S.dossier.reference))?'fab-fictif-label':''},
              fabDossierRefLabel(S.dossier)))
        : "Saisie de production"
      ),
      canAdminView ? h('div',{style:{marginLeft:'auto',display:'flex',alignItems:'center',gap:'10px'}},
        h('div',{style:{display:'inline-flex',border:'1px solid var(--border)',borderRadius:'12px',overflow:'hidden',background:'var(--card)'}},
          h('button',{type:'button',onClick:()=>setSaisieViewMode('operator'),
            style:{border:'none',padding:'8px 12px',cursor:'pointer',fontFamily:'inherit',fontWeight:'800',fontSize:'12px',
              background:(!isAdminView)?'var(--accent-bg)':'transparent',color:(!isAdminView)?'var(--accent)':'var(--text2)'}},'Opérateur'),
          h('button',{type:'button',onClick:()=>setSaisieViewMode('admin'),
            style:{border:'none',padding:'8px 12px',cursor:'pointer',fontFamily:'inherit',fontWeight:'800',fontSize:'12px',
              background:(isAdminView)?'var(--accent-bg)':'transparent',color:(isAdminView)?'var(--accent)':'var(--text2)'}},'Admin')
        ),
        isAdminView ? h('span',{style:{fontSize:'11px',fontWeight:'800',color:'var(--muted)',letterSpacing:'.4px',textTransform:'uppercase'}},'Lecture seule') : null
      ) : null,
      alert ? null : null,
      h('span',{className:'fab-etat-badge '+etatClass(S.etat)}, etatLabel(S.etat)),
      h('span',{className:'fab-main-sub'},
        (isAdminView
          ? ((rows.length!==rowsTous.length ? rows.length+' / ' : '')+rowsTous.length+' saisie'+(rowsTous.length!==1?'s':'')+' aujourd\'hui (tous opérateurs)')
          : (S.saisies.length+' saisie'+(S.saisies.length!==1?'s':'')+' aujourd\'hui'))
      )
    ),
    alert,
    isAdminView ? renderFabAdminBascules() : null,
    renderArretsDetectes(),
    h('div',{className:'fab-table-wrap'},
      h('table',{className:'fab-table'},
        h('thead',null, tableHead),
        h('tbody',null, ...autresRows, ...tableBody)
      )
    )
  );
}

function renderAutresToggle(autres, ouvert, ref){
  const noms = [...new Set(autres.map(s=>(s.operateur_nom||s.operateur||'').trim()).filter(Boolean))];
  const n = autres.length;
  const txt = n+' saisie'+(n>1?'s':'')+' de '+(noms.join(', ')||'un autre conducteur')+' sur ce dossier';
  return h('tr',{className:'fab-autres-toggle'},
    h('td',{colspan:'6'},
      h('button',{type:'button',className:'fab-autres-btn','aria-expanded':ouvert?'true':'false',
        onClick:()=>set({autresOuvertsRef: ouvert ? null : ref})},
        h('span',{className:'fab-autres-chev'}, ouvert ? '▾' : '▸'),
        txt,
        h('span',{className:'fab-autres-hint'}, ouvert ? 'Masquer' : 'Afficher'))));
}

function renderAutreRow(s){
  const code = s.operation_code||'';
  const op = OPS[code]||{};
  const chipColor = severityColor(s.operation_severity) || catColor(s.operation_category||'');
  let metrageText = '';
  const mDeb = s.metrage_total_debut ?? s.metrage_prevu;
  const mFin = s.metrage_total_fin   ?? s.metrage_reel;
  if(mDeb!=null) metrageText += 'Déb. '+fN(mDeb)+' m';
  if(mFin!=null) metrageText += (metrageText?' | ':'')+' Fin '+fN(mFin)+' m';
  if(s.quantite_traitee&&Number(s.quantite_traitee)>0) metrageText += (metrageText?' | ':'')+fN(s.quantite_traitee)+' étiq.';
  if(s.metrage_compteur!=null) metrageText += (metrageText?' | ':'')+'Compteur '+fN(s.metrage_compteur)+' m';
  const opNom = (s.operateur_nom||s.operateur||'').trim();
  return h('tr',{className:'fab-table-row fab-row-autre',title:'Saisie de '+(opNom||'un autre conducteur')+' — lecture seule'},
    h('td',null, heureSaisie(s.date_operation)),
    h('td',null, s.client
      ? h('span',{className:'fab-client-cell',title:s.client}, s.client)
      : h('span',{style:{color:'var(--muted)',fontSize:'11px'}},'—')),
    h('td',null, h('span',{className:'fab-op-cell',title:'Code '+code},
        h('span',{className:'fab-op-dot',style:{background:chipColor}}),
        h('span',null, op.label||s.operation||code)),
      opNom ? h('span',{className:'fab-autre-tag'}, opNom) : null),
    h('td',null, metrageText ? h('span',{className:'fab-metrage'},metrageText) : null),
    h('td',{className:'fab-td-comment'}, s.commentaire
      ? h('span',{className:'fab-comment-cell',title:s.commentaire}, s.commentaire)
      : h('span',{style:{color:'var(--muted)',fontSize:'11px'}},'—')),
    h('td',null)
  );
}

/* ── Rapport traçabilité FSC ─────────────────────────────────── */
function closeTracabiliteModal(){
  const mr = document.getElementById('mroot');
  if(mr) mr.innerHTML = '';
}

function renderTracabiliteModal(data, noDossier){
  const mr = document.getElementById('mroot');
  if(!mr) return;
  mr.innerHTML = '';

  const syn = data.synthese || {};
  const sg = syn.statut_global || 'non_applicable';
  const statutColor = sg === 'conforme' ? 'var(--success)'
    : sg === 'non_conforme' ? 'var(--danger)' : 'var(--muted)';
  const statutBg = sg === 'conforme' ? 'rgba(52,211,153,.12)'
    : sg === 'non_conforme' ? 'rgba(248,113,113,.12)' : 'rgba(148,163,184,.12)';
  let statutText = 'Certification FSC non requise sur ce dossier';
  if(sg === 'conforme') statutText = 'Conforme FSC';
  else if(sg === 'non_conforme') {
    statutText = 'Non conforme — ' + (syn.nb_bobines_non_conformes ?? 0) + ' bobine(s) en écart';
  } else if(sg === 'en_attente') statutText = 'En attente — aucune bobine scannée';

  const dos = data.dossier || {};
  const typeReq = dos.fsc_type_requis ? fscTypeRequisLabel(dos.fsc_type_requis) : '—';

  const thead = h('tr',null,
    h('th',null,'Code barre'),
    h('th',null,'Fournisseur'),
    h('th',null,'Certificat FSC'),
    h('th',null,'Type claim'),
    h('th',null,'Statut'),
    h('th',null,'Scanné le')
  );
  const tbody = h('tbody');
  (data.bobines || []).forEach(b=>{
    const claim = b.fsc_type_claim || 'non_fsc';
    const claimBg = claim === 'fsc_100' ? 'rgba(52,211,153,.12)' : 'var(--accent-bg)';
    const claimColor = claim === 'fsc_100' ? 'var(--success)' : 'var(--accent)';
    let statutCell;
    if(b.fsc_conforme === true){
      statutCell = h('span',{style:{color:'var(--success)'}},'\u2713 Conforme');
    } else if(b.fsc_conforme === false){
      const ecart = '\u2717 Écart' + (b.fsc_warning ? ' (confirmé)' : '');
      statutCell = h('span',{style:{color:'var(--danger)'}}, ecart);
    } else {
      statutCell = h('span',{style:{color:'var(--muted)'}},'—');
    }
    const scanLbl = b.herite_de_dossier
      ? 'Héritée · ' + b.herite_de_dossier
      : (b.scanned_at || '') + (b.operateur ? ' · ' + b.operateur : '');
    tbody.appendChild(h('tr',null,
      h('td',{style:{fontFamily:'monospace',fontWeight:'700'}}, b.code_barre || '—'),
      h('td',null, b.fournisseur || '—'),
      h('td',null, b.certificat_fsc || '—'),
      h('td',null, h('span',{
        style:{
          fontSize:'11px',fontWeight:'600',padding:'2px 6px',borderRadius:'4px',
          background:claimBg,color:claimColor,
        },
      }, fscClaimLabel(claim))),
      h('td',null, statutCell),
      h('td',{style:{color:'var(--muted)',fontSize:'12px'}}, scanLbl || '—')
    ));
  });
  if(!data.bobines || !data.bobines.length){
    tbody.appendChild(h('tr',null,
      h('td',{colSpan:'6',style:{textAlign:'center',color:'var(--muted)',padding:'16px'}},
        'Aucune bobine scannée pour ce dossier')
    ));
  }

  // ── Parcours aval : lot Z1 → déplacements → expédition ──────────────
  // Le rapport s'arrêtait aux bobines consommées, c'est-à-dire à la moitié
  // amont de la chaîne. Un auditeur FSC demande aussi l'aval : ce dossier a
  // produit quoi, ce produit est parti où. Les données viennent du même
  // calcul que le traceur (voir app/routers/traca.py).
  const parc = data.parcours || {};
  const secTitle = (txt) => h('div',{style:{
    fontSize:'12px',fontWeight:'800',textTransform:'uppercase',letterSpacing:'.5px',
    color:'var(--muted)',margin:'18px 0 8px'}}, txt);

  const ruptures = (parc.ruptures || []);
  const bloqRuptures = ruptures.length ? h('div',{style:{
    border:'1px solid rgba(251,146,60,.45)',background:'rgba(251,146,60,.09)',
    borderRadius:'8px',padding:'10px 13px',margin:'12px 0',fontSize:'12px',color:'#c2410c'}},
    h('div',{style:{fontWeight:'800',marginBottom:'4px'}},'Ce que ce rapport ne démontre pas'),
    ...ruptures.map(r=>h('div',{style:{lineHeight:'1.55'}},'• '+r))
  ) : null;

  const parcoursBloc = h('div',null,
    bloqRuptures,
    secTitle('Produit fini issu de ce dossier'),
    (parc.lots && parc.lots.length)
      ? h('table',{className:'fab-fsc-traca-table'},
          h('thead',null,h('tr',null,
            h('th',null,'Référence'), h('th',null,'Lot'), h('th',null,'Emplacement'),
            h('th',null,'Produit'), h('th',null,'Reste'), h('th',null,'Claim'))),
          h('tbody',null, ...parc.lots.map(l=>h('tr',null,
            h('td',{style:{fontWeight:'700'}}, l.produit_ref || '—'),
            h('td',{style:{fontFamily:'monospace'}}, '#'+l.id),
            h('td',null, l.emplacement || '—'),
            h('td',null, (l.quantite_initiale ?? '—')+' '+(l.unite||'')),
            h('td',null, (l.quantite_restante ?? '—')+' '+(l.unite||'')),
            h('td',null, l.fsc
              ? h('span',{className:'fab-fsc-badge'+(l.fsc_ecart?' is-ecart':'')},
                  'FSC')
              : h('span',{style:{color:'var(--muted)'}},'—'))
          )))
        )
      : h('div',{style:{fontSize:'12px',color:'var(--muted)',padding:'6px 0'}},
          'Aucun lot rattaché à ce dossier.'),

    secTitle('Parcours en stock'),
    (parc.mouvements && parc.mouvements.length)
      ? h('table',{className:'fab-fsc-traca-table'},
          h('thead',null,h('tr',null,
            h('th',null,'Date'), h('th',null,'Mouvement'), h('th',null,'Emplacement'),
            h('th',null,'Quantité'), h('th',null,'Par'), h('th',null,'Source'))),
          h('tbody',null, ...parc.mouvements.slice(0,20).map(m=>h('tr',
            m.reconstitue ? {style:{opacity:'.62'}} : null,
            h('td',{style:{fontSize:'12px'}}, (m.created_at||'').replace('T',' ').slice(0,16)),
            h('td',null, m.type_mouvement === 'entree' ? 'Entrée'
                       : m.type_mouvement === 'sortie' ? 'Sortie' : (m.type_mouvement||'—')),
            h('td',null, m.emplacement || '—'),
            h('td',null, m.quantite != null ? String(m.quantite) : '—'),
            h('td',{style:{fontSize:'12px'}}, m.created_by_name || m.created_by || '—'),
            h('td',{style:{fontSize:'11px',color:'var(--muted)'}},
              m.reconstitue ? 'reconstitué' : 'saisi')
          )))
        )
      : h('div',{style:{fontSize:'12px',color:'var(--muted)',padding:'6px 0'}},
          'Aucun mouvement de stock enregistré.'),

    secTitle('Expédition'),
    (parc.expeditions && parc.expeditions.length)
      ? h('table',{className:'fab-fsc-traca-table'},
          h('thead',null,h('tr',null,
            h('th',null,'BL'), h('th',null,'Client'), h('th',null,'Transporteur'),
            h('th',null,'Enlèvement'), h('th',null,'Destination'), h('th',null,'Source'))),
          h('tbody',null, ...parc.expeditions.map(x=>h('tr',
            x.reconstitue ? {style:{opacity:'.62'}} : null,
            h('td',{style:{fontWeight:'700'}}, x.no_bl || ('#'+x.id)),
            h('td',null, x.client || '—'),
            h('td',null, x.transporteur || '—'),
            h('td',null, x.date_enlevement || '—'),
            h('td',null, x.code_postal_destination || '—'),
            h('td',{style:{fontSize:'11px',color:'var(--muted)'}},
              x.reconstitue ? 'reconstitué' : 'saisi')
          )))
        )
      : h('div',{style:{fontSize:'12px',color:'var(--muted)',padding:'6px 0'}},
          'Aucune expédition rattachée à ce dossier.')
  );

  // Cloture sans aucun code matiere scanne : ce que l'operateur a repondu.
  // L'API le renvoyait deja (motifs_absence_matiere) sans que le rapport
  // l'affiche — un dossier sans bobine sortait donc vide, sans dire si
  // c'etait un oubli ou un poste sans matiere. C'est exactement la question
  // que pose un audit FSC : elle ne peut pas rester en base.
  const motifsAbs = (data.motifs_absence_matiere || [])
    .filter(m => m && String(m.motif||'').trim());
  const motifsAbsenceBloc = motifsAbs.length
    ? h('div',{style:{border:'1px solid rgba(251,146,60,.45)',
        background:'rgba(251,146,60,.09)',borderRadius:'8px',padding:'10px 13px',
        margin:'12px 0 0',fontSize:'12.5px',color:'var(--text)'}},
        h('div',{style:{fontWeight:'800',fontSize:'11px',textTransform:'uppercase',
          letterSpacing:'.4px',color:'#c2410c',marginBottom:'6px'}},
          'Aucun code matière scanné — réponse de l\'opérateur'),
        ...motifsAbs.map(m => h('div',{style:{marginTop:'4px',lineHeight:'1.5'}},
          h('div',{style:{whiteSpace:'pre-wrap'}}, '« ' + String(m.motif).trim() + ' »'),
          h('div',{style:{fontSize:'11px',color:'var(--muted)',marginTop:'2px'}},
            [m.operateur || null,
             m.date_operation ? String(m.date_operation).replace('T',' ').slice(0,16) : null
            ].filter(Boolean).join(' · '))
        )),
        h('div',{style:{fontSize:'11px',color:'var(--muted)',marginTop:'7px',fontStyle:'italic'}},
          'Déclaratif : saisi à la clôture, non vérifiable par la chaîne.')
      )
    : null;

  // Glassine restee sur la machine sous un frontal complexe : une decision
  // d'atelier, pas un oubli — le rapport doit le dire.
  const nonRatt = (data.bobines_non_rattachees || []).filter(Boolean);
  const nonRattacheesBloc = nonRatt.length
    ? h('div',{style:{border:'1px solid var(--border)',background:'var(--bg)',borderRadius:'8px',
        padding:'10px 13px',margin:'12px 0 0',fontSize:'12.5px',color:'var(--text)'}},
        h('div',{style:{fontWeight:'800',fontSize:'11px',textTransform:'uppercase',
          letterSpacing:'.4px',color:'var(--muted)',marginBottom:'6px'}},
          'Sur la machine, non rattachées au dossier'),
        ...nonRatt.map(b => h('div',{style:{marginTop:'4px'}},
          h('span',{style:{fontFamily:'monospace',fontWeight:'700'}}, b.code_barre||''),
          h('span',{style:{color:'var(--muted)'}}, ' · '+(b.motif_label||b.motif||''))
        )))
    : null;

  const overlay = h('div',{className:'fab-fsc-traca-overlay fab-modal-overlay',onClick:(e)=>{
    if(e.target===e.currentTarget) closeTracabiliteModal();
  }},
    h('div',{className:'fab-fsc-traca-box fab-modal',onClick:(e)=>e.stopPropagation()},
      h('div',{className:'fab-fsc-traca-no-print',style:{display:'flex',justifyContent:'space-between',alignItems:'flex-start',gap:'12px',marginBottom:'16px',flexWrap:'wrap'}},
        h('div',null,
          h('div',{style:{fontSize:'16px',fontWeight:'700'}},'Rapport de traçabilité FSC'),
          h('div',{style:{color:'var(--muted)',fontSize:'13px',marginTop:'4px'}},'Dossier ', noDossier),
          dos.client ? h('div',{style:{fontSize:'12px',color:'var(--text2)',marginTop:'4px'}}, dos.client) : null,
          dos.fsc_requis ? h('div',{style:{fontSize:'12px',color:'var(--text2)',marginTop:'2px'}},
            'Certification requise : ', typeReq) : null
        ),
        h('div',{style:{display:'flex',gap:'8px',flexShrink:'0'}},
          h('button',{className:'fab-btn fab-btn-ghost fab-btn-sm',onClick:()=>{
            if(!window.MySifaTraceurPdf){ showToast('Module PDF non chargé — recharger la page.','danger'); return; }
            MySifaTraceurPdf.ouvrir(data.chaine, {editePar:(S.user && S.user.nom) || ''}, msg=>showToast(msg,'danger'));
          }},
            'Exporter PDF'),
          h('button',{className:'fab-btn fab-btn-ghost fab-btn-sm',onClick:closeTracabiliteModal},
            'Fermer')
        )
      ),
      h('div',{className:'fab-fsc-traca-statut',style:{
        background:statutBg,
        border:'1px solid '+statutColor,
        color:statutColor,
      }}, statutText),
      motifsAbsenceBloc,
      nonRattacheesBloc,
      h('div',{style:{
        fontSize:'12px',fontWeight:'800',textTransform:'uppercase',letterSpacing:'.5px',
        color:'var(--muted)',margin:'14px 0 8px'}}, 'Matière consommée'),
      h('table',{className:'fab-fsc-traca-table'},
        h('thead',null, thead),
        tbody
      ),
      parcoursBloc,
      h('div',{style:{marginTop:'16px',paddingTop:'12px',borderTop:'1px solid var(--border)',
        fontSize:'11px',color:'var(--muted)'}},
        'Généré le ', (syn.genere_a ? fmtTime(syn.genere_a) : '—'), ' · MySifa · SIFA')
    )
  );

  mr.appendChild(overlay);
}

async function openTracabiliteModal(noDossier){
  const ref = (noDossier || '').trim();
  if(!ref){ showToast('Référence dossier manquante.','danger'); return; }
  fabPauseAutoRefresh(120000);
  try{
    const data = await apiFetch('/api/fabrication/tracabilite/'+encodeURIComponent(ref));
    if(!data) return;
    renderTracabiliteModal(data, ref);
    try{ fabTracaOuverte(ref); fabSyncUrl(); }catch(e){}
  }catch(e){
    showToast(e.message || 'Rapport indisponible.','danger');
  }
}

/* ── Tabs footer : définitions + filtrage rôle ─────────────── */
function _fabTabDefs(){
  // Tab 'stats' est renommé "Stock" (icône package) pour donner
  // accès aux vues MyStock depuis la fabrication.
  return [
    {key:'saisie', icon:'edit',    label:'Saisie'},
    {key:'print',  icon:'printer', label:'Imprimer', adminOnly:true},
    {key:'traca',  icon:'scan',    label:'Traça'},
    {key:'qualite',icon:'qualite', label:'Qualité'},
    {key:'stats',  icon:'box',     label:'Stock'},
    // « Fiches et OF » : meme intitule que la section de la barre laterale
    // de MyProd. Ici l'onglet couvre bien les deux (sous-onglets OF et
    // Fiches techniques), il n'y a donc rien a scinder.
    {key:'of',     icon:'file',    label:'Fiches et OF', ofOnly:true},
    // Documentation machine, diagnostic assisté par l'IA, fiches atelier.
    // Ouvert selon ROLES_AIDE_MACHINE (config.py), superadmin pour l'instant.
    {key:'aide',   icon:'book',    label:'Aide machine', aideOnly:true},
    // Données automate en direct (OPC UA). ROLES_MACHINE_DIRECT (config.py).
    {key:'direct', icon:'activity', label:'En direct', directOnly:true},
  ];
}
function _isFabricationOperator(){
  const r = S.user && S.user.role;
  // Un pur opérateur fabrication OU un admin qui a explicitement
  // basculé en vue opérateur : on masque Imprimer et Fiches et OF.
  return r === 'fabrication' || S.saisieViewMode === 'operator';
}
function _visibleFabTabs(){
  const opView = _isFabricationOperator();
  return _fabTabDefs().filter(t => {
    if(t.adminOnly && opView) return false;
    if(t.ofOnly && (!canAccessOfTab() || opView)) return false;
    if(t.aideOnly && !AIDE_MACHINE_OUVERT) return false;
    if(t.directOnly && !MACHINE_DIRECT_OUVERT) return false;
    return true;
  });
}
function _renderFabTabNav(extraClass){
  const tabs = _visibleFabTabs().map(t =>
    h('button',{
      className:'fab-tab-btn'+(S.fabTab===t.key?' active':''),
      title:t.label,
      onClick:()=>{ void switchFabTab(t.key); }
    }, svgIcon(t.icon,16), t.label)
  );
  return h('div',{className:'fab-tab-nav'+(extraClass?' '+extraClass:'')}, ...tabs);
}

/* Reference produit du dossier en cours. `ref_produit_norm` est maintenue par
 * les triggers ; on retombe sur le libelle brut normalise cote client quand la
 * colonne n'a pas encore ete alimentee (backfill non lance). */
function fabRefProduit(d){
  if(!d) return null;
  const direct = (d.ref_produit_norm||'').trim();
  if(direct) return direct;
  if(window.MySifaProduitMemoire && d.ref_produit)
    return window.MySifaProduitMemoire.normRef(d.ref_produit);
  return null;
}

/* Bouton reference produit — la porte permanente vers la fiche, quand rien
 * d'autre ne la signale. Il ouvre la fiche produit meme vide : elle sait dire
 * pourquoi elle l'est (historique pas encore repris) plutot que de laisser
 * croire que le produit n'a jamais tourne.
 *
 * L'appelant ne le rend PAS quand le bandeau « Deja produit » est present : ce
 * bandeau ouvre deja cette meme fiche, en disant en plus ce qu'on y trouvera.
 * Deux portes pour une seule piece, et la plus discrete des deux vole
 * l'attention destinee au signal. La reference produit reste lisible sans lui :
 * elle est dans la ligne d'identite du dossier (« Ref. produit 1068/0001 »). */
function renderRefProduitBtn(){
  const ref = fabRefProduit(S.dossier);
  if(!ref || !window.MySifaProduitMemoire) return null;
  return h('button',{
    type:'button', className:'fab-produit-btn',
    title:'Fiche produit '+ref+' — productions passees, notes d\'atelier, OF scannes',
    onClick:()=>window.MySifaProduitMemoire.openFiche(ref)
  }, h('span',{className:'fab-produit-lbl'},'Produit'), ref);
}

/* ── Memoire produit ─────────────────────────────────────────────
 * Le bouton n'existe que si la reference a deja ete produite : c'est sa
 * presence seule qui porte l'information « ce produit est deja passe ».
 * Un bouton toujours affiche qui ouvrirait « aucune donnee » perdrait sa
 * credibilite en trois ouvertures — et personne ne le rouvrirait ensuite.
 */
function renderHistoriqueProduitBtn(){
  const ap = S.historiqueProduit;
  if(!ap || !ap.disponible) return null;
  if(!window.MySifaProduitMemoire) return null;
  const ref = (S.dossier && (S.dossier.reference || S.dossier.no_dossier)) || ap.no_dossier;
  // Rendu nu : il prend place dans .fab-memoire-row, colonne de gauche, sous
  // l'identite du dossier. Un wrapper a lui seul le poussait sur sa propre
  // ligne, hors de la bande visible du footer.
  return window.MySifaProduitMemoire.boutonHistorique(ap, ref) || null;
}

/* ── Footer ──────────────────────────────────────────────────── */
function renderFooter(){
  // Vue admin : lecture seule → ne pas afficher le footer d'actions (évite toute confusion).
  const isAdminUser = S.user && ((S.user.role==='superadmin'||S.user.role==='administration'||S.user.role==='administration_ventes'||S.user.role==='administration_technique'||S.user.role==='direction'));
  const isAdminView = !!isAdminUser && S.saisieViewMode==='admin';
  if(isAdminView){
    const adminTabNav = _renderFabTabNav();
    adminTabNav.style.marginLeft = 'auto';
    return h('div',{className:'fab-footer fab-footer--admin'},
      h('div',{style:{fontSize:'12px',color:'var(--muted)',fontWeight:'800',letterSpacing:'.4px',textTransform:'uppercase',flexShrink:0}},
        'Vue admin — lecture seule'),
      adminTabNav
    );
  }

  // Left: dossier info
  let infoSection;
  if(S.dossier){
    const d = S.dossier;
    const metas = [];
    if(d.laize) metas.push({label:'Laize',val:d.laize+' mm'});
    if(d.format_l&&d.format_h) metas.push({label:'Format',val:d.format_l+' × '+d.format_h+' mm'});
    if(d.date_livraison) metas.push({label:'Livraison',val:fmtDate(d.date_livraison)});
    // Le numero d'OF est deja la grande reference affichee a gauche dans
    // l'immense majorite des dossiers : le repeter en meta ne dit rien de
    // plus. On ne le montre que quand il differe reellement de la reference —
    // la seule fois ou l'information a une valeur.
    const fictifDos = d.fictif || isFictifDossierRef(d.reference);
    const refAffichee = String(d.reference||'').trim();
    if(d.numero_of && !fictifDos && String(d.numero_of).trim() !== refAffichee)
      metas.push({label:'N° OF',val:d.numero_of});
    if(d.machine_nom) metas.push({label:'Machine',val:d.machine_nom});
    const refProduit = fabRefProduit(d);
    if(refProduit) metas.push({label:'Réf. produit',val:refProduit});

    // Badge FSC accolé à la référence du dossier. Le bandeau porte déjà la
    // consigne complète ; ce badge sert au coup d'œil : « ce dossier est
    // certifié », visible sans lire la ligne de consigne.
    const fscOn = (d.fsc_requis === 1 || d.fsc_requis === true);
    const fscSyn = S.fscStatut;
    const fscSg = fscSyn ? String(fscSyn.statut_global || '') : '';
    const fscEcart = fscOn && (fscSg === 'non_conforme' || fscSg === 'en_attente'
                               || (fscSg === '' && !fscSyn));
    const fscTypeLbl = fscOn ? fscTypeRequisLabel(d.fsc_type_requis) : '';

    const fscDossier = (d.fsc_requis === 1 || d.fsc_requis === true);

    // Memoire produit : le signalement « deja produit » et, a defaut, le bouton
    // Produit. Le reagencement du footer a libere de la place a gauche : ce
    // bloc revient donc sous l'identite du dossier, la ou le conducteur lit
    // deja tout ce qui concerne ce qu'il s'apprete a lancer. Il est pose AVANT
    // la consigne : la consigne est le seul element de la colonne qui puisse
    // grandir, et c'est elle qui se comprime (voir .fab-dossier-consigne), pas
    // le signalement.
    const histBtn = renderHistoriqueProduitBtn();
    const memoireRow = h('div',{className:'fab-memoire-row'},
      histBtn ? null : renderRefProduitBtn(),
      histBtn
    );

    infoSection = h('div',{className:'fab-footer-info'},
      h('div',{className:'fab-dossier-head'},
        h('div',{className:'fab-dossier-ref-row'},
          h('div',{className:'fab-dossier-ref'+(fictifDos?' fab-dossier-fictif':'')},
            fictifDos ? ('OF fictif '+fictifOfDisplay(d.reference||d.numero_of||'')) : (d.reference||'—')),
          fscOn ? h('span',{
            className:'fab-fsc-badge fab-fsc-badge--fort'+(fscEcart?' is-ecart':''),
            title: fscEcart
              ? 'Certification FSC requise — traçabilité matière incomplète ou en écart'
              : ('Certification FSC requise'+(fscTypeLbl?' — '+fscTypeLbl:'')),
          }, 'FSC') : null
        ),
        h('div',{className:'fab-dossier-client'},
          fictifDos ? 'Dossier hors planning' : (d.client||'Client non renseigné')),
        h('div',{className:'fab-dossier-meta'},
          ...metas.map(m=>h('span',{className:'fab-meta-item'},
            h('span',{className:'fab-meta-label'},m.label),
            ' ',m.val
          ))
        )
      ),
      memoireRow,
      // La consigne se taille sur son texte, dans la limite de 520 px. Le
      // `title` porte le texte integral : au survol on a tout, sans clic et
      // sans deplier quoi que ce soit.
      h('div',{
        className:'fab-dossier-consigne'+(d.commentaire?'':' is-vide'),
        title: d.commentaire || '',
        onClick:function(e){ if(d.commentaire) e.currentTarget.classList.toggle('is-open'); }
      },
        h('span',{className:'fab-dossier-consigne-lbl'},'Consigne dossier'),
        d.commentaire || 'Aucune consigne sur ce dossier.'
      ),
      // Les boutons FSC du dossier EN COURS, en dernier : ils s'impriment ou
      // ouvrent un rapport, ils ne se lisent pas avant de lancer la machine.
      fscDossier ? h('div',{className:'fab-dossier-actions'},
        fscDossier ? h('button',{
          className:'fab-btn fab-btn-ghost fab-btn-sm',
          style:{fontSize:'11px'},
          onClick:()=>openTracabiliteModal(d.reference || d.numero_of || ''),
        },'Rapport traçabilité FSC') : null,
        fscDossier ? h('button',{
          className:'fab-btn fab-btn-ghost fab-btn-sm',
          style:{fontSize:'11px'},
          title:'Imprimer la consigne FSC à agrafer au dossier papier',
          onClick:imprimerAvertissementFsc,
        }, svgIcon('printer',12),' Avertissement FSC') : null
      ) : null
    );
  } else {
    infoSection = h('div',{className:'fab-footer-info'},
      h('div',{className:'fab-no-dossier'}, S.etat==='en_calage'||S.etat==='en_cours_production'||S.etat==='en_arret'
        ? 'Dossier actif (données non trouvées dans le planning)'
        : 'Aucun dossier actif')
    );
  }

  // Center: context buttons — machine à états stricte
  const btns = [];
  const e = S.etat;

  // Résoudre la machine effective (liée au compte ou sélectionnée par l'admin)
  // (déjà calculé plus haut)
  // Admin/direction/superadmin : machine liée au compte OU machine sélectionnée via le sélecteur
  const hasMachine = !!(S.user && S.user.machine_id) || !!(isAdminUser && S.adminMachineId);

  // ── Sélecteur machine admin ──────────────────────────────────────────────
  // Affiché dans la zone centre si l'utilisateur est admin et n'a pas de machine liée
  let machineSelectorRow = null;
  if(isAdminUser && !(S.user && S.user.machine_id)){
    const sel = h('select',{
      style:{
        background:'var(--bg)',border:'1.5px solid var(--border)',borderRadius:'8px',
        padding:'7px 10px',fontSize:'12px',color:'var(--text)',fontFamily:'inherit',
        outline:'none',cursor:'pointer',minWidth:'160px',
      }
    },
      h('option',{value:''},'— Sélectionner une machine —'),
      ...S.machines.map(m=>h('option',{value:String(m.id), selected: S.adminMachineId===m.id},
        m.nom+(m.dernier_metrage!=null?' ('+Math.round(m.dernier_metrage).toLocaleString('fr-FR')+' m)':'')
      ))
    );
    sel.addEventListener('change', async e=>{
      const mid = e.target.value ? parseInt(e.target.value) : null;
      set({adminMachineId: mid});
      await loadSession();
    });
    machineSelectorRow = h('div',{style:{display:'flex',alignItems:'center',gap:'8px',marginBottom:'4px'}},
      svgIcon('tool',13),
      h('span',{style:{fontSize:'11px',color:'var(--muted)'}},'Machine :'),
      sel
    );
  }

  // ── Mode Repiquage : aucun bouton d'action dans le footer ─────
  // La navigation se fait via la sidebar (grille + autres dossiers) et
  // le bouton Retour du bandeau dossier. L'arrivée personnel est implicite
  // lors de la 1re saisie 03 (etat passe en en_cours_production cote backend).
  if(isRepiquageMode()){
    // Aucun bouton pousse dans btns -> zone action vide en mode Repiquage
  }
  // ── État : pas encore arrivé (ou après départ) ──
  else if(e==='sans_session'||e==='loading'){
    btns.push(h('button',{
      className:'fab-btn fab-btn-primary',
      disabled: e==='loading' || !hasMachine,
      title: !hasMachine ? 'Sélectionnez une machine avant de commencer' : '',
      onClick:()=>triggerOp('86','Arrivée personnel')
    }, svgIcon('user',16),' Arrivée personnel'));
  }

  // ── État : arrivé, pas de dossier actif ──
  else if(e==='arrive'){
    btns.push(h('button',{
      className:'fab-btn fab-btn-success',
      onClick:()=>handleOpTrigger('01',opLabel('01','Démarrer un dossier'),'personnel')
    }, svgIcon('plus-circle',16),' '+opLabel('01','Démarrer un dossier')));
    btns.push(h('button',{
      className:'fab-btn fab-btn-muted fab-btn-sm',
      onClick:()=>triggerOp('87','Départ personnel')
    }, svgIcon('log-out',14),' Départ personnel'));
  }

  // ── État : dossier ouvert (calage en cours) ou machine en production ──
  // Mêmes actions dans les deux cas : ce qui change, c'est le badge d'état,
  // qui ne prétend plus que la machine produit tant qu'aucun code de
  // catégorie `production` (03/88) n'a été pointé.
  else if(e==='en_calage'||e==='en_cours_production'){
    btns.push(h('button',{
      className:'fab-btn fab-btn-warn',
      onClick:()=>handleOpTrigger('89','Fin de production','personnel')
    }, svgIcon('flag',16),' Fin de production'));
    if(fabAnnulationPossible()) btns.push(renderAnnulerDossierBtn());
    if(relaisPossible()) btns.push(h('button',{
      className:'fab-btn fab-btn-muted fab-btn-sm',
      title:'Fin de production, départ, arrivée du conducteur suivant et reprise du dossier',
      onClick:relaisOuvrir
    }, svgIcon('users',14),' Passer la main'));
  }

  // ── État : arrêt en cours ──
  else if(e==='en_arret'){
    btns.push(h('button',{
      className:'fab-btn fab-btn-success',
      onClick:()=>triggerOp('88','Reprise production')
    }, svgIcon('play',16),' Reprise production'));
    btns.push(h('button',{
      className:'fab-btn fab-btn-warn fab-btn-sm',
      onClick:()=>handleOpTrigger('89','Fin de production','personnel')
    }, svgIcon('flag',14),' Fin de production'));
    if(fabAnnulationPossible()) btns.push(renderAnnulerDossierBtn());
    if(relaisPossible()) btns.push(h('button',{
      className:'fab-btn fab-btn-muted fab-btn-sm',
      title:'Fin de production, départ, arrivée du conducteur suivant et reprise du dossier',
      onClick:relaisOuvrir
    }, svgIcon('users',14),' Passer la main'));
  }

  // ── État : dossier terminé ──
  else if(e==='fin_dossier'){
    btns.push(h('button',{
      className:'fab-btn fab-btn-success',
      onClick:()=>handleOpTrigger('01',opLabel('01','Démarrer un dossier'),'personnel')
    }, svgIcon('plus-circle',16),' Nouveau dossier'));
    btns.push(h('button',{
      className:'fab-btn fab-btn-muted fab-btn-sm',
      onClick:()=>triggerOp('87','Départ personnel')
    }, svgIcon('log-out',14),' Départ personnel'));
  }

  const centerSection = h('div',{className:'fab-footer-actions'},
    machineSelectorRow,
    h('div',{className:'fab-footer-btns'},...btns)
  );

  // Right: search + comment
  const searchInput = h('input',{
    type:'text',id:'fab-op-search',className:'fab-search-input',
    placeholder:'Code ou libellé op. (Entrée)',
    value: S.searchQuery||'',
  });
  searchInput.addEventListener('input',e=>{ S.searchQuery=e.target.value; });
  searchInput.addEventListener('keydown',e=>{
    if(e.key==='Enter'){
      e.preventDefault();
      handleSearchSubmit(S.searchQuery);
    }
  });

  const lastId = S.lastSaisie ? S.lastSaisie.id : null;
  const commentBtn = h('button',{
    className:'fab-btn fab-btn-ghost fab-btn-sm',
    disabled: !lastId,
    title:'Commenter la dernière saisie',
    onClick:()=>{ if(lastId) set({showCommentModal:true,commentSaisieId:lastId,commentText:(S.lastSaisie&&S.lastSaisie.commentaire)||''}); }
  }, svgIcon('message-square',14),' Commenter la saisie');

  // Deux gestes voisins, deux portées differentes — d'où deux boutons plutôt
  // qu'un menu. Le commentaire explique UNE saisie (« pourquoi cet arrêt de
  // 40 mn ») et vit dans la fiche du dossier. La note explique LE PRODUIT
  // (« contre-partie 2/10e plus bas, sinon casse échenillage ») et sera relue
  // au prochain passage de la référence, par quelqu'un d'autre.
  //
  // Le bouton n'existe que si le dossier est rattaché à une référence : une
  // note sans produit n'a nulle part où se ranger et disparaîtrait avec le
  // dossier. Même règle que le bouton Historique — un bouton qui échoue
  // systématiquement se lit comme un bug, pas comme une règle.
  const refNote = fabRefProduit(S.dossier);
  const noteBtn = (refNote && window.MySifaProduitMemoire && window.MySifaProduitMemoire.ouvrirNote)
    ? h('button',{
        className:'fab-btn fab-btn-ghost fab-btn-sm',
        title:'Ajouter une note au dossier de prod — texte, photo prise sur le moment '
             +'ou document, relus au prochain passage de '+refNote,
        onClick:()=>window.MySifaProduitMemoire.ouvrirNote({
          ref: refNote,
          noDossier: (S.dossier && (S.dossier.reference || S.dossier.no_dossier)) || null,
          machine: (S.dossier && S.dossier.machine_nom) || null,
          // La note fait exister l'historique du produit : le badge et le
          // bouton « Historique » doivent le refléter sans attendre le
          // prochain rafraîchissement.
          apres: ()=>loadSession({silent:true, preserveUi:true}),
        })
      }, svgIcon('edit',14),' Ajouter une note au dossier de prod')
    : null;

  // La colonne de droite ne porte plus que la saisie d'operation et le bouton
  // Commenter. La memoire produit est repartie a gauche, sous l'identite du
  // dossier : c'est la meme lecture (« ce que je m'apprete a lancer »), elle
  // n'avait pas a etre coupee en deux par toute la largeur de l'ecran.
  const toolsSection = h('div',{className:'fab-footer-tools'},
    h('div',{className:'fab-search-wrap'},
      searchInput,
    ),
    h('div',{className:'fab-comment-row'},
      commentBtn,
      noteBtn
    )
  );

  // Tab nav : maintenant positionné ENTRE les infos dossier et
  // le bouton "Fin de production" (dans centerSection, en tête).
  // Rendu identique quel que soit l'onglet actif -> footer unifié.
  const tabNav = _renderFabTabNav('fab-tab-nav--prominent');

  const isOperatorView = S.saisieViewMode === 'operator';

  // centerSection : la nav des onglets est empilée AU-DESSUS des
  // action buttons ("Fin de production", etc.), bien centrée et
  // agrandie pour être immédiatement visible.
  const actionsSection = h('div',{className:'fab-footer-actions'},
    machineSelectorRow,
    h('div',{className:'fab-footer-btns'},...btns),
    h('div',{className:'fab-footer-tabs-row'}, tabNav)
  );

  // Objectifs du devis rattache au dossier : vitesse et calage devises. La
  // zone n'existe que si un devis les chiffre — sans devis, rien a viser.
  const dv = S.dossier && S.dossier.devis_prevu;
  const dureeCalage = m => m < 60
    ? [String(m), h('small',null,'min')]
    : [Math.floor(m/60)+' h '+String(m%60).padStart(2,'0')];
  const objectifsSection = (dv && (dv.vitesse || dv.calage_mn))
    ? h('div',{className:'fab-objectifs',title:'Chiffres du devis rattaché au dossier'},
        h('div',{className:'fab-objectifs-titre'},'Objectifs devis'),
        h('div',{className:'fab-objectifs-tuiles'},
          dv.vitesse ? h('div',{className:'fab-objectif'},
            h('div',{className:'fab-objectif-lbl'},'Vitesse cible'),
            h('div',{className:'fab-objectif-val'}, fN(dv.vitesse), h('small',null,'m/min'))) : null,
          dv.calage_mn ? h('div',{className:'fab-objectif'},
            h('div',{className:'fab-objectif-lbl'},'Calage'),
            h('div',{className:'fab-objectif-val'}, ...dureeCalage(Math.round(dv.calage_mn)))) : null))
    : null;

  const footerCls = 'fab-footer' + (isOperatorView ? ' fab-footer-operator' : '')
                  + (objectifsSection ? ' fab-footer--devis' : '');
  return h('div',{className:footerCls},
    infoSection,
    objectifsSection,
    actionsSection,
    toolsSection
  );
}

function handleSearchSubmit(query){
  if(!query||!query.trim()) return;
  const q = query.trim().toLowerCase();
  let found = null;

  // Try numeric code first
  if(/^\d+$/.test(q)){
    const padded = q.padStart(2,'0');
    if(OPS[padded]) found = {code:padded, ...OPS[padded]};
    else if(OPS[q]) found = {code:q, ...OPS[q]};
  }

  // Try label match
  if(!found){
    const entries = Object.entries(OPS);
    // Exact match
    let m = entries.find(([c,o])=>o.label.toLowerCase()===q);
    if(!m) m = entries.find(([c,o])=>o.label.toLowerCase().includes(q));
    if(!m) m = entries.find(([c,o])=>c.startsWith(q));
    if(m) found = {code:m[0], ...m[1]};
  }

  if(found){
    // Vérifier qu'une machine est sélectionnée avant de déclencher l'opération
    const hasMachine = S.machine || S.adminMachineId || (S.user && S.user.machine_nom);
    if(!hasMachine && found.code!=='86' && found.code!=='87'){
      showToast('Sélectionnez une machine avant de saisir une opération','warn');
      return;
    }
    set({searchQuery:''});
    handleOpTrigger(found.code, found.label, found.category);
  } else {
    showToast('Opération introuvable : "'+query+'"','danger');
  }
}

/* ── Modals ──────────────────────────────────────────────────── */

// Picker dossier — liste rafraîchie sans re-render global (focus préservé)
let _pickerHi = -1;
let _pickerFiltered = [];

const _PICKER_ELIGIBLE_STATUTS = new Set(['attente','en_cours']);

function _pickerStatutOk(d){
  const st = String(d && d.statut || '').toLowerCase().trim();
  return _PICKER_ELIGIBLE_STATUTS.has(st);
}

/** Liste de base : attente + en_cours uniquement, ordre planning (position). */
function _pickerNormalizeList(list){
  return (list||[])
    .filter(_pickerStatutOk)
    .sort((a,b)=>{
      const pa = Number(a.position);
      const pb = Number(b.position);
      if(pa !== pb) return (isNaN(pa)?0:pa) - (isNaN(pb)?0:pb);
      return (Number(a.id)||0) - (Number(b.id)||0);
    });
}

function _pickerBaseDossiers(){
  return _pickerNormalizeList(S.dossiers);
}

function _normSearchStr(s){
  return String(s||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
}

function _pickerEntryMatches(d, q, qNorm){
  const fields = [
    d.reference, d.numero_of, d.client, d.ref_produit, d.description,
    d.dos_rvgi, d.machine_nom,
    d.format_l != null ? String(d.format_l) : '',
    d.format_h != null ? String(d.format_h) : '',
    d.laize != null ? String(d.laize) : '',
    d.date_livraison,
  ];
  return fields.some(f=>{
    if(f == null || f === '') return false;
    const s = String(f).toLowerCase();
    const sNorm = _normSearchStr(s);
    return s.includes(q) || sNorm.includes(qNorm);
  });
}

/** Sans recherche : liste complète éligible. Avec recherche : filtre dans le même périmètre. */
function _filterDossiers(q){
  const base = _pickerBaseDossiers();
  const raw = (q||'').trim();
  if(!raw) return base;
  const lq = raw.toLowerCase();
  const lqNorm = _normSearchStr(raw);
  return base.filter(d=>_pickerEntryMatches(d, lq, lqNorm));
}

function _refreshPickerList(){
  const list = document.getElementById('fab-picker-list-inner');
  if(!list) return;
  list.innerHTML = '';
  _buildPickerItems(S.pickerQuery).forEach(item=>list.appendChild(item));
}

function _buildPickerItems(q){
  const term = (q||'').trim();
  const filtered = _filterDossiers(term);
  _pickerFiltered = filtered;
  if(_pickerHi >= filtered.length) _pickerHi = filtered.length - 1;
  if(!filtered.length){
    const empty = document.createElement('div');
    empty.className = 'fab-picker-empty';
    const baseLen = _pickerBaseDossiers().length;
    if(!term){
      empty.textContent = baseLen===0
        ? 'Aucun dossier en attente ou en cours sur cette machine'
        : 'Aucun dossier disponible';
    }else{
      empty.textContent = 'Aucun résultat pour « '+term+' »';
    }
    return [empty];
  }
  return filtered.map((d,idx)=>{
    const refProd = d.ref_produit||d.description||'';
    const fmtParts = [];
    if(d.format_l) fmtParts.push(d.format_l+' mm');
    if(d.format_h) fmtParts.push(d.format_h+' mm');
    if(d.laize && !fmtParts.length) fmtParts.push('Laize '+d.laize+' mm');
    const line2 = [refProd, fmtParts.join(' x ')].filter(Boolean).join('  —  ');
    const metaParts = [];
    if(d.machine_nom) metaParts.push(d.machine_nom);
    if(d.date_livraison) metaParts.push('Livr. '+fmtDate(d.date_livraison));
    if(d.duree_heures) metaParts.push(d.duree_heures+' h');
    const hi = idx === _pickerHi;
    // Le badge FSC apparaît AVANT le démarrage, pas après : c'est au moment
    // de choisir son dossier que l'opérateur décide quelle bobine il va
    // monter. L'information arrivant une fois la production lancée serait
    // arrivée trop tard.
    const dFsc = (d.fsc_requis === 1 || d.fsc_requis === true);
    const dFscType = dFsc ? fscTypeRequisLabel(d.fsc_type_requis) : '';
    return h('div',{className:'fab-picker-item'+(hi?' fab-picker-item--hi':'')+(dFsc?' fab-picker-item--fsc':'')+(d.produit_special?' fab-picker-item--ps':''),onClick:()=>selectDossier(d)},
      h('div',{className:'fab-picker-line1'},
        h('span',{className:'fab-picker-ref'},d.reference),
        h('span',{className:'fab-picker-sep'},'|'),
        h('span',{className:'fab-picker-client'},d.client||'Client non renseigné'),
        dFsc ? h('span',{className:'fab-fsc-badge',
          title:'Certification FSC requise'+(dFscType?' — '+dFscType:'')},
          'FSC'+(dFscType?' · '+dFscType:'')) : null,
        d.produit_special ? h('span',{className:'fab-ps-badge',title:'Produit spécial · '+d.produit_special},
          'Spécial · '+d.produit_special) : null
      ),
      line2 ? h('div',{className:'fab-picker-line2'},line2) : null,
      metaParts.length ? h('div',{className:'fab-picker-meta'},
        ...metaParts.map(s=>h('span',null,s))
      ) : null
    );
  });
}

function renderDossierPickerModal(){
  const searchInp = h('input',{
    type:'text',
    id:'fab-picker-search',
    className:'fab-picker-search',
    placeholder:'Rechercher (réf dossier, client, OF, réf produit, format…)',
    autocomplete:'off',
    value: S.pickerQuery||'',
  });

  const hintLink = h('button',{className:'fab-picker-hint-link',
    onClick:()=>{
      set({showDossierPicker:false});
      if(window.MySifaSupport && typeof window.MySifaSupport.open==='function'){
        window.MySifaSupport.open({user:S.user, page:'Saisie Production — Recherche dossier',
          notify:(m,t)=>showToast(m,t==='error'?'danger':'success'), api:apiFetch});
      }
    }
  },'contacter le support');
  const searchHint = h('div',{className:'fab-picker-hint'},
    'Filtre en direct. Si vous ne trouvez pas votre dossier, ',
    hintLink, '.'
  );

  searchInp.addEventListener('input',e=>{
    S.pickerQuery = e.target.value;
    _pickerHi = -1;
    _refreshPickerList();
  });

  searchInp.addEventListener('keydown',e=>{
    const n = _pickerFiltered.length;
    if(e.key==='Escape'){
      e.preventDefault();
      S.pickerQuery = '';
      searchInp.value = '';
      _pickerHi = -1;
      _refreshPickerList();
      return;
    }
    if(!n) return;
    if(e.key==='ArrowDown'){
      e.preventDefault();
      _pickerHi = _pickerHi < 0 ? 0 : Math.min(_pickerHi + 1, n - 1);
      _refreshPickerList();
      document.querySelector('.fab-picker-item--hi')?.scrollIntoView({block:'nearest'});
    }else if(e.key==='ArrowUp'){
      e.preventDefault();
      _pickerHi = _pickerHi < 0 ? n - 1 : Math.max(_pickerHi - 1, 0);
      _refreshPickerList();
      document.querySelector('.fab-picker-item--hi')?.scrollIntoView({block:'nearest'});
    }else if(e.key==='Enter'){
      if(_pickerHi >= 0 && _pickerFiltered[_pickerHi]){
        e.preventDefault();
        selectDossier(_pickerFiltered[_pickerHi]);
      }
    }
  });

  const listEl = h('div',{className:'fab-picker-list',id:'fab-picker-list-inner'});

  requestAnimationFrame(()=>{
    _refreshPickerList();
    document.getElementById('fab-picker-search')?.focus();
  });

  return h('div',{className:'fab-modal-overlay',onClick:(e)=>{if(e.target===e.currentTarget)set({showDossierPicker:false});}},
    h('div',{className:'fab-modal'},
      h('div',{className:'fab-modal-title'},icon('plus-circle',18),' Sélectionner le dossier'),
      h('div',{className:'fab-modal-sub'},
        'Choisissez le dossier à démarrer parmi ceux disponibles dans le planning.'
      ),
      h('div',{id:'fab-picker-search-host'}, searchInp, searchHint),
      listEl,
      h('div',{className:'fab-modal-btns'},
        h('button',{
          type:'button',
          className:'fab-btn fab-btn-fictif fab-btn-sm',
          onClick:()=>set({showDossierPicker:false, showFictifModal:true, fictifOf:''}),
        },'Je ne trouve pas mon dossier'),
        h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',
          onClick:()=>set({showDossierPicker:false})},'Annuler')
      )
    )
  );
}

function openFictifDebut(){
  const raw = (S.fictifOf||'').trim();
  if(!raw){
    showToast('Saisissez un numéro d\'ordre de fabrication','danger');
    return;
  }
  const machine = S.machine || (S.adminMachineId && S.machines.find(m=>m.id===S.adminMachineId));
  const ref = FAB_FICTIF_PREFIX + raw;
  set({
    showFictifModal:false,
    fictifOf:'',
    _selectedDossier:{
      reference: ref,
      fictif: true,
      numero_of: raw,
      client: '',
      description: 'Dossier hors planning',
      machine_nom: machine ? machine.nom : '',
    },
    showDebutModal:true,
    metrageDebut:'',
  });
}

function renderFictifModal(){
  const inp = h('input',{
    type:'text',
    id:'fab-fictif-of',
    className:'fab-picker-search',
    placeholder:'Ex: 2026-12345',
    autocomplete:'off',
  });
  inp.value = S.fictifOf || '';
  inp.addEventListener('input', e=>{ S.fictifOf = e.target.value; });
  inp.addEventListener('keydown', e=>{
    if(e.key==='Enter'){ e.preventDefault(); openFictifDebut(); }
  });

  requestAnimationFrame(()=>document.getElementById('fab-fictif-of')?.focus());

  return h('div',{className:'fab-modal-overlay',onClick:(e)=>{if(e.target===e.currentTarget)set({showFictifModal:false, fictifOf:''});}},
    h('div',{className:'fab-modal'},
      h('div',{className:'fab-modal-title'},'Ordre de fabrication hors planning'),
      h('div',{className:'fab-modal-sub'},
        'Saisissez le numéro d\'OF pour démarrer un dossier non présent dans le planning. ',
        h('span',{className:'fab-fictif-label'},'Les saisies seront affichées en violet.')
      ),
      h('div',{className:'fab-field'},
        h('label',null,'N° ordre de fabrication (fictif)'),
        inp
      ),
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',
          onClick:()=>set({showFictifModal:false, fictifOf:'', showDossierPicker:true})},'Retour'),
        h('button',{className:'fab-btn fab-btn-fictif fab-btn-sm',
          onClick:openFictifDebut},'Continuer')
      )
    )
  );
}

function selectDossier(dossier){
  // After selecting dossier, ask for metrage début
  set({showDossierPicker:false, _selectedDossier:dossier, showDebutModal:true, metrageDebut:''});
}

/* ── Matières en place au démarrage d'un dossier ─────────────────────────
   Au changement de dossier, la carte liste ce qui est monté sur la machine,
   TOUT DÉCOCHÉ par défaut : sans action, la matière change et les bobines
   sont démontées. Cocher « Même laize, même matière » ne reprend que la
   dernière bobine montée de chaque poste — celle qui roule — et non les
   bobines déjà finies du dossier précédent. Les autres restent cochables une
   à une. Les bobines cochées sont rattachées sans rescan, les décochées
   démontées.
   Chargée une fois par dossier choisi ; sans poste configuré, rien ne s'affiche. */
async function loadDebutMontees(ref){
  const mid = (S.user&&S.user.machine_id) || S.adminMachineId;
  if(!mid){ S.debutMontees = {postes:[], en_attente:[]}; return; }
  try{
    const d = await apiFetch('/api/fabrication/machines/'+mid+'/bobines-montees'
      +(ref?'?no_dossier='+encodeURIComponent(ref):''));
    if(S.debutMonteesPour !== ref) return;
    S.debutMontees = d || {postes:[], en_attente:[]};
  }catch(e){
    if(S.debutMonteesPour !== ref) return;
    S.debutMontees = {postes:[], en_attente:[], erreur:true};
  }
  // Par défaut : rien n'est repris (changement de matière).
  const r = {};
  debutMonteesListe().forEach(b => { r[b.id] = true; });
  S.debutRetirer = r;
  if(S.showDebutModal) fabRenderPreserveUi({});
}

// La dernière bobine montée de chaque poste : celle qui roule.
function debutDernieresParPoste(liste){
  const par = {};
  liste.forEach(b => {
    const k = b.poste || '_attente';
    const cur = par[k];
    if(!cur || String(b.monte_at||'') > String(cur.monte_at||'')
       || (String(b.monte_at||'') === String(cur.monte_at||'') && b.id > cur.id)) par[k] = b;
  });
  return new Set(Object.values(par).map(b => b.id));
}

function debutMonteesListe(){
  const m = S.debutMontees;
  if(!m) return [];
  const out = [];
  (m.postes||[]).forEach(p => (p.bobines||[]).forEach(b => out.push(Object.assign({posteLabel:p.label}, b))));
  (m.en_attente||[]).forEach(b => out.push(Object.assign({posteLabel:'Poste inconnu'}, b)));
  return out;
}

// Laize lue dans le code de la bobine ≠ laize du dossier qui démarre.
function debutLaizeEcart(b){
  const m = S.debutMontees || {};
  const ld = parseFloat(m.dossier_laize_mm), lb = parseFloat(b && b.laize_mm);
  if(!(ld > 0) || !(lb > 0)) return null;
  return Math.abs(ld - lb) >= 1 ? {bobine: lb, dossier: ld} : null;
}

function renderDebutMatieres(){
  const m = S.debutMontees;
  if(m === null || m === undefined){
    return h('div',{className:'fab-field',style:{color:'var(--muted)',fontSize:'13px'}},'Matières en place : chargement…');
  }
  if(!(m.postes||[]).length) return null;
  const liste = debutMonteesListe();
  const retirer = S.debutRetirer || {};
  const titre = h('label',null,'Matières en place sur la machine');
  if(!liste.length){
    return h('div',{className:'fab-field'}, titre,
      h('div',{style:{fontSize:'13px',color:'var(--text2)',lineHeight:'1.5'}},
        'Aucune bobine montée connue. Scannez les bobines en place après le démarrage.'));
  }
  const dernieres = debutDernieresParPoste(liste);
  const toutes = liste.some(b => !retirer[b.id]) && liste.every(b => dernieres.has(b.id) ? !retirer[b.id] : true);
  const maitre = h('label',{style:{display:'flex',alignItems:'center',gap:'10px',cursor:'pointer',
      padding:'10px 12px',borderRadius:'10px',border:'1px solid var(--accent)',
      background:'var(--accent-bg)',color:'var(--accent)',fontWeight:'700',fontSize:'14px',marginBottom:'8px'}},
    h('input',{type:'checkbox',checked:toutes,style:{width:'18px',height:'18px'},
      onChange:(e)=>{
        const r = {};
        liste.forEach(b => {
          // Une bobine d'une autre laize n'est pas reprise d'office :
          // l'opérateur peut la cocher lui-même.
          if(!e.target.checked || !dernieres.has(b.id) || debutLaizeEcart(b)) r[b.id] = true;
        });
        set({debutRetirer:r});
      }}),
    h('span',null,'Même laize, même matière',
      h('span',{style:{display:'block',fontSize:'12px',fontWeight:'500',color:'var(--text2)',marginTop:'2px'}},
        'Reprend la bobine en cours sur chaque poste. Laisser décoché si la matière ou la laize change.')));

  const gardees = liste.filter(b => !retirer[b.id]);
  const frontaux = gardees.filter(b => b.poste === 'frontal');
  const complexeSeul = frontaux.length > 0 && frontaux.every(b => b.categorie === 'complexe')
    && !gardees.some(b => !b.poste);
  const CAT = {frontal:'Frontal', complexe:'Complexe', glassine:'Glassine'};

  const lignes = liste.map(b => {
    const garde = !retirer[b.id];
    const nonRattachee = garde && complexeSeul && b.poste === 'glassine';
    const quand = b.monte_at ? String(b.monte_at).slice(8,10)+'/'+String(b.monte_at).slice(5,7)+' '+String(b.monte_at).slice(11,16) : '';
    return h('label',{style:{display:'flex',alignItems:'flex-start',gap:'10px',cursor:'pointer',
        padding:'8px 12px',borderRadius:'10px',border:'1px solid var(--border)',background:'var(--bg)',
        marginBottom:'6px',opacity:garde?'1':'.55'}},
      h('input',{type:'checkbox',checked:garde,style:{width:'18px',height:'18px',marginTop:'2px'},
        onChange:(e)=>{
          const r = Object.assign({}, S.debutRetirer||{});
          if(e.target.checked) delete r[b.id]; else r[b.id] = true;
          set({debutRetirer:r});
        }}),
      h('div',{style:{flex:'1',minWidth:'0'}},
        h('div',{style:{fontSize:'13px',fontWeight:'700',color:'var(--text)'}},
          (b.posteLabel||'')+(b.categorie && CAT[b.categorie] && CAT[b.categorie]!==b.posteLabel ? ' · '+CAT[b.categorie] : ''),
          h('span',{style:{fontFamily:'monospace',fontWeight:'600',color:'var(--text2)',marginLeft:'8px'}}, b.code_barre||'')),
        h('div',{style:{fontSize:'12px',color:'var(--muted)',marginTop:'2px'}},
          [b.fournisseur, b.laize_mm ? 'laize '+b.laize_mm+' mm' : '', b.dernier_dossier ? 'dossier '+b.dernier_dossier : '', quand ? 'montée le '+quand : '']
            .filter(Boolean).join(' · ')),
        !garde ? h('div',{style:{fontSize:'12px',color:'var(--text2)',marginTop:'2px'}},'Retirée de la machine au démarrage.') : null,
        debutLaizeEcart(b) ? h('div',{style:{fontSize:'12px',color:'var(--warn)',fontWeight:'700',marginTop:'2px'}},
          'Laize '+Math.round(debutLaizeEcart(b).bobine)+' mm, le dossier est en '+Math.round(debutLaizeEcart(b).dossier)+' mm.') : null,
        nonRattachee ? h('div',{style:{fontSize:'12px',color:'var(--text2)',marginTop:'2px'}},
          'Reste sur la machine, non rattachée : le frontal est un complexe.') : null
      )
    );
  });
  return h('div',{className:'fab-field'}, titre, maitre, lignes);
}

async function debutConfirmerFscHeritees(heritees){
  const alertes = (heritees && heritees.alertes_fsc) || [];
  if(!alertes.length) return;
  showFscWarningModal(heritees.alerte_fsc_message || 'Bobines reprises sans revendication FSC démontrée.',
    async (note)=>{
      try{
        for(const a of alertes){ await tracaConfirmFscWarning(a.id, note); }
        showToast('Raison enregistrée.','success');
      }catch(e){ showToast(e.message||'Erreur confirmation FSC.','danger'); }
    },
    ()=>{ showToast('Bobines rattachées sans justification FSC — écart visible en traçabilité.','info'); }
  );
}

/* Compteur a reprendre au debut d'un dossier, ou null.
   Proposé seulement si l'opérateur a déjà démarré un dossier depuis sa
   dernière arrivée (86) : entre la fin du dossier précédent et ce début, le
   compteur n'a pas tourné. Au premier dossier du poste, la machine a pu
   tourner sous une autre équipe : le relevé se fait sur le compteur. */
function debutRepriseReleve(machine){
  const actives = (S.saisies||[]).filter(s => !String(s.kind||'').startsWith('stock') && !Number(s.est_annule||0));
  let depuis = 0;
  actives.forEach((s,i) => { if(String(s.operation_code||'').trim()==='86') depuis = i+1; });
  const dejaDemarre = actives.slice(depuis).some(s => String(s.operation_code||'').trim()==='01');
  if(!dejaDemarre) return null;
  const r = S.releveMachine;
  const v = (r && r.precedent!=null) ? r.precedent
          : (machine && machine.dernier_metrage!=null ? machine.dernier_metrage : null);
  return v!=null ? Math.round(Number(v)) : null;
}

function renderDebutModal(){
  const d = S._selectedDossier;
  const refChoisie = d ? (d.reference||'') : '';
  if(d && S.debutMonteesPour !== refChoisie){
    S.debutMonteesPour = refChoisie;
    S.debutMontees = null;
    S.debutRetirer = {};
    loadDebutMontees(refChoisie);
    // Plaque prévue par la fiche, à confirmer (static/fabrication_outils_demarrage.js).
    loadDebutOutils(refChoisie);
  }
  if(!S.releveMachinePour) chargerDernierReleve();
  const machDeb = S.machine||(S.adminMachineId&&S.machines.find(x=>x.id===S.adminMachineId));
  const inp = champCompteur({id:'debut-metrage', valeur:S.metrageDebut, auto:true,
    reference: machDeb ? machDeb.dernier_metrage : null, plafond: plafondCompteur(),
    onInput:v=>{ S.metrageDebut = v; }});
  setTimeout(()=>{
    const el = document.getElementById('debut-metrage');
    if(el && document.activeElement?.tagName!=='INPUT') el.focus();
  },0);
  const reprise = debutRepriseReleve(machDeb);

  const submit = async()=>{
    const dos = S._selectedDossier;
    if(!dos){ set({showDebutModal:false}); return; }

    // Validation locale : métrage < dernier_metrage machine
    const machine = S.machine || (S.adminMachineId && S.machines.find(m=>m.id===S.adminMachineId));
    const dernierM = machine ? machine.dernier_metrage : null;
    let mDebut = S.metrageDebut ? parseFloat(String(S.metrageDebut).replace(',','.')) : null;
    if(mDebut !== null && isNaN(mDebut)) mDebut = null;
    // Meme regle qu'en fin de production : sans compteur de depart, la matiere
    // consommee et la vitesse du dossier ne se calculent pas. La modale
    // laissait demarrer sur un champ vide, et le dossier sortait sans metrage.
    if(mDebut === null){
      showToast('Relevez le compteur machine — sans métrage de début, ni la vitesse '
               +'ni le besoin matière de ce dossier ne peuvent être calculés.','danger');
      return;
    }
    if(mDebut !== null && dernierM !== null && mDebut < dernierM){
      showToast('Métrage invalide : le compteur était à '+Math.round(dernierM).toLocaleString('fr-FR')+' m — valeur saisie trop petite','danger');
      return;
    }
    const plDeb = plafondCompteur();
    if(plDeb && mDebut > plDeb.plafond){ refuserAuDelaPlafond(mDebut, plDeb); return; }
    // Plus d'une heure a pleine vitesse depuis le dernier releve : suspect.
    const ecartDebut = (dernierM != null) ? mDebut - dernierM : 0;
    if(S.vitesseMax && ecartDebut > S.vitesseMax * 60
       && !compteurConfirme('debutCompteurConfirme', mDebut, {
            titre:'Compteur de début à vérifier',
            lignes:[
              ['Dernier relevé de la machine', Math.round(dernierM).toLocaleString('fr-FR')+' m'],
              ['Compteur saisi', Math.round(mDebut).toLocaleString('fr-FR')+' m'],
              ['Écart', Math.round(ecartDebut).toLocaleString('fr-FR')+' m', true],
              ['Soit, à la vitesse maximale ('+Math.round(S.vitesseMax)+' m/min)',
               finDureeTxt(Math.round(ecartDebut / S.vitesseMax))+' de production'],
            ]}, submit)){
      return;
    }

    set({showDebutModal:false, loading:true});
    try{
      const body = {
        operation:'01 - '+opLabel('01','Démarrer un dossier'),
        date_operation: nowIsoLocal(),
        no_dossier: dos.reference,
        machine: dos.machine_nom||'',
        client: dos.client||'',
        designation: dos.description||'',
      };
      if(dos.fictif || isFictifDossierRef(dos.reference)){
        body.dossier_fictif = true;
        body.numero_of_fictif = fictifOfDisplay(dos.reference||dos.numero_of||'');
        body.designation = 'Dossier hors planning';
      }
      body.metrage_debut = mDebut;
      if(S.adminMachineId) body.machine_id = S.adminMachineId;
      // N'est envoyé que si la carte a pu se charger : sans elle, le serveur
      // ne reprend rien plutôt que de deviner ce que l'opérateur voulait.
      if(S.debutMontees && (S.debutMontees.postes||[]).length && !S.debutMontees.erreur){
        const retirer = Object.keys(S.debutRetirer||{}).filter(k => S.debutRetirer[k]).map(Number);
        body.bobines_montees = {retirer: retirer};
      }
      const outilsDemarrage = debutOutilsPayload();
      if(outilsDemarrage) body.outils_demarrage = outilsDemarrage;
      const r = await apiFetch('/api/fabrication/saisie',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(body),
      });
      if(r&&r.success){
        const bh = r.bobines_heritees;
        const nRep = bh && bh.rattachees ? bh.rattachees.length : 0;
        const od = r.outils_demarrage || [];
        const txtOutils = od.map(o => o.aucun
          ? 'pas de '+String(o.label||'').toLowerCase()
          : String(o.label||'').toLowerCase()+' '+o.numero).join(', ');
        showToast('Dossier démarré'
          + (txtOutils ? ' · '+txtOutils : '')
          + (nRep ? ' · '+nRep+' bobine'+(nRep>1?'s':'')+' reprise'+(nRep>1?'s':'') : '') + '.');
        S.debutMonteesPour = null;
        if(bh) setTimeout(()=>debutConfirmerFscHeritees(bh), 400);
        // v2.2.67 : refresh alertes (code 01 = pas d'ack auto, mais on refresh
        // par cohérence avec les autres endpoints — pas de coût)
        try { if(window.MysifaAlerts && typeof window.MysifaAlerts.refresh==='function') window.MysifaAlerts.refresh(); } catch(_){}
        fabPauseAutoRefresh(10000);
        await loadSession({noRender:true, silent:true});
        try{ await loadMatieres(); }catch(_){}
      }
    }catch(e){
      showToast('Erreur : '+e.message,'danger');
    }finally{
      fabRenderPreserveUi({loading:false, _selectedDossier:null, metrageDebut:''});
    }
  };

  return h('div',{className:'fab-modal-overlay',onClick:(e)=>{if(e.target===e.currentTarget)set({showDebutModal:false});}},
    h('div',{className:'fab-modal'},
      h('div',{className:'fab-modal-title'},opLabel('01','Démarrer un dossier')),
      d ? h('div',{className:'fab-modal-sub'},
        'Dossier : ',
        h('strong',{className:(d.fictif||isFictifDossierRef(d.reference))?'fab-fictif-label':''},
          fabDossierRefLabel(d)),
        (d.client && !(d.fictif||isFictifDossierRef(d.reference))) ? (' — '+d.client) : ''
      ) : null,
      h('div',{className:'fab-field'},
        h('label',null,(()=>{
          const m = S.machine||(S.adminMachineId&&S.machines.find(x=>x.id===S.adminMachineId));
          const dm = m&&m.dernier_metrage!=null?'  (dernier enregistré : '+Math.round(m.dernier_metrage).toLocaleString('fr-FR')+' m)':'';
          return 'Métrage total de la machine — compteur au début, en mètres — obligatoire'+dm;
        })()),
        reprise==null ? inp : h('div',{className:'fab-metrage-ligne'},
          inp,
          h('button',{type:'button', className:'fab-metrage-reprise',
            title:'Reprendre le dernier relevé : '+reprise.toLocaleString('fr-FR')+' m',
            'aria-label':'Reprendre le dernier relevé : '+reprise.toLocaleString('fr-FR')+' m',
            onClick:()=>{
              S.metrageDebut = String(reprise);
              fabRenderPreserveUi({});
              setTimeout(()=>document.getElementById('debut-metrage')?.focus(),0);
            }}, svgIcon('copy',18)))
      ),
      renderDebutOutils(),
      renderDebutMatieres(),
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',
          onClick:()=>set({showDebutModal:false, _selectedDossier:null, debutMonteesPour:null})},
          'Annuler'),
        h('button',{className:'fab-btn fab-btn-success',
          onClick:submit},
          svgIcon('play',15),' Démarrer')
      )
    )
  );
}

/* Combien de bobines ont ete scannees sur ce dossier.

   On interroge l'API plutot que de compter S.tracaMatieres : ce tableau porte
   les bobines de la MACHINE et n'est peuple que si l'operateur a ouvert
   l'onglet Traca. S'en servir laisserait passer sans question un dossier dont
   rien n'a ete scanne — exactement le cas qu'on cherche a attraper.

   En cas d'echec reseau, on retombe sur -1 : « on ne sait pas ». La question
   n'est alors pas posee, parce qu'exiger une justification sur la foi d'une
   requete ratee bloquerait un operateur qui n'a rien a se reprocher. */
async function loadNbMatieresDossier(){
  const ref = S.dossier ? (S.dossier.reference||'') : '';
  if(!ref){ S.finNbMatieres = -1; return; }
  try{
    const d = await apiFetch('/api/fabrication/matieres?no_dossier='+encodeURIComponent(ref));
    S.finNbMatieres = Array.isArray(d && d.matieres) ? d.matieres.length : -1;
  }catch(e){ S.finNbMatieres = -1; }
  // Aucune bobine sur le dossier : ce qui est encore monte sur la machine est
  // presque toujours la reponse (la glassine gardee depuis le dossier
  // precedent). On le charge pour le proposer avant de demander pourquoi.
  if(S.finNbMatieres === 0){
    const mid = (S.user&&S.user.machine_id) || S.adminMachineId;
    try{
      const e = mid ? await apiFetch('/api/fabrication/machines/'+mid+'/bobines-montees') : null;
      const liste = [];
      ((e && e.postes) || []).forEach(p => (p.bobines||[]).forEach(b => liste.push(Object.assign({posteLabel:p.label}, b))));
      ((e && e.en_attente) || []).forEach(b => liste.push(Object.assign({posteLabel:'Poste inconnu'}, b)));
      S.finMontees = liste;
    }catch(_){ S.finMontees = []; }
  }
  if(S.showFinModal) fabRenderPreserveUi({});
}

async function loadInfoProdDossier(){
  const ref = S.dossier ? (S.dossier.reference||'') : '';
  if(!ref){ S.finNoteChargee = true; return; }
  try{
    const d = await apiFetch('/api/fabrication/dossiers/'+encodeURIComponent(ref)+'/info-prod');
    const txt = (d && d.info_prod && d.info_prod.texte) ? String(d.info_prod.texte) : '';
    // Ne pas écraser ce que l'opérateur a commencé à taper pendant la requête.
    if(!S.finNoteVal) S.finNoteVal = txt;
  }catch(e){ /* l'absence d'info prod n'est pas une erreur */ }
  S.finNoteChargee = true;
  if(S.showFinModal) fabRenderPreserveUi({});
}

/* ── Fin de production : une question, puis des écrans courts ─────────────
   La première question décide de tout le reste : « À reprendre plus tard »
   n'a besoin que du compteur, « Dossier terminé » déroule trois écrans
   (compteur, calage, clôture). Rien ne part avant le dernier : on peut
   revenir en arrière sans rien défaire. */

const FIN_ETAPES_CLOTURE = [
  {cle:'compteur', label:'Compteur'},
  {cle:'calage',   label:'Calage'},
  {cle:'cloture',  label:'Clôture'},
];

function finReinitialiser(){
  return {finDossierOui:null, finEtape:'choix', finNoteVal:'', finNoteChargee:false,
          finNbMatieres:null, finMatiereMotif:'', finCalage:null, finCalageVals:null,
          finCalageConfirme:false, finCompteurConfirme:null, finSignalOuvert:false,
          finSignalement:'', _finEtapeVue:null, _finModalVue:false};
}

/* Fin de calage lue sur la machine : début de la première marche longue et
   sans interruption, compteur qui avance. Proposée sous le champ, jamais
   imposée : le conducteur la prend d'un clic ou garde son heure. */
function finCalageMachine(p, vals){
  const iso = p && p.fin_calage_machine;
  if(!iso) return null;
  const jour = String(iso).slice(0,10), hm = String(iso).slice(11,16);
  const memeHeure = vals.fin && vals.fin.jour === jour && vals.fin.hm === hm;
  const auj = nowIsoLocal().slice(0,10);
  const quand = (jour === auj ? '' : finJourTxt(jour)+' ') + hm;
  return h('div',{className:'fab-field-hint',style:{display:'flex',alignItems:'center',gap:'10px',
      flexWrap:'wrap',margin:'-4px 0 12px'}},
    h('span',{style:{flex:'1',minWidth:'0'}},
      'Machine : production régulière dès '+quand+'.'),
    memeHeure
      ? h('span',{style:{fontWeight:'700',color:'var(--success)'}},'✓ Heure reprise')
      : h('button',{type:'button',className:'fab-btn fab-btn-muted fab-btn-sm',
          style:{background:'var(--bg)'},
          onClick:()=>{ vals.fin = {jour:jour, hm:hm}; fabRenderPreserveUi({}); }},
          'Prendre '+hm));
}

// Ordre des écrans, pour savoir dans quel sens animer le passage.
const FIN_ORDRE = ['choix','compteur','calage','cloture'];


function fermerFinModal(){
  set(Object.assign({showFinModal:false}, finReinitialiser()));
}

/* Les trois heures du dossier de prod papier, pré-remplies depuis les
   saisies. Ce que l'opérateur a déjà commencé à taper n'est pas écrasé. */
async function loadCalageCloture(){
  const ref = S.dossier ? (S.dossier.reference||'') : '';
  if(!ref){ S.finCalage = {erreur:true, jours:[]}; return; }
  let qs = '?no_dossier='+encodeURIComponent(ref);
  // La machine du dossier affiché d'abord : sans elle, un poste sans machine
  // choisie au sélecteur (administrateur, opérateur non planifié) recevait un
  // refus, et les trois heures restaient à recopier à la main.
  const mid = (S.machine && S.machine.id) || S.adminMachineId || S.wantedMachineId || S.machineIdCourant;
  if(mid) qs += '&machine_id='+encodeURIComponent(mid);
  try{
    S.finCalage = await apiFetch('/api/fabrication/calage-cloture'+qs);
  }catch(e){
    S.finCalage = {erreur:true, jours:[], message:(e && e.message) || ''};
  }
  if(!S.finCalageVals) S.finCalageVals = finCalageValsDepuis(S.finCalage);
  if(S.showFinModal) fabRenderPreserveUi({});
}

function finCalageValsDepuis(p){
  const auj = nowIsoLocal().slice(0,10);
  const part = (iso, jourDefaut) => iso
    ? {jour:String(iso).slice(0,10), hm:String(iso).slice(11,16)}
    : {jour:jourDefaut, hm:''};
  const jours = (p && p.jours && p.jours.length) ? p.jours : [auj];
  return {
    debut: part(p && p.debut_calage, jours[0]),
    fin:   part(p && p.fin_calage,   jours[0]),
    prod:  part(p && p.fin_prod,     auj),
  };
}

function finCalageIso(v){
  return (v && v.jour && /^\d{2}:\d{2}$/.test(v.hm||'')) ? v.jour+'T'+v.hm+':00' : null;
}

function finMinutesEntre(a, b){
  if(!a || !b) return null;
  return Math.round((new Date(b) - new Date(a)) / 60000);
}

/* Durée entre deux heures du dossier, sans les plages où il a quitté la
   machine sans être clôturé (89 de fin de poste, reprise le lendemain) :
   « coupures » de /api/fabrication/calage-cloture. */
function finMinutesDossier(a, b){
  const m = finMinutesEntre(a, b);
  if(m == null) return null;
  const ta = new Date(a).getTime(), tb = new Date(b).getTime();
  let hors = 0;
  ((S.finCalage && S.finCalage.coupures) || []).forEach(c => {
    const ca = new Date(c.debut).getTime(), cb = new Date(c.fin).getTime();
    const ch = Math.min(tb, cb) - Math.max(ta, ca);
    if(ch > 0) hors += ch;
  });
  return Math.round(m - hors / 60000);
}

function finDureeTxt(min){
  if(min==null || isNaN(min)) return '—';
  const sign = min < 0 ? '−' : '';
  const m = Math.abs(min);
  return sign + (m >= 60 ? Math.floor(m/60)+' h '+String(m%60).padStart(2,'0') : m+' min');
}

function finJourTxt(jour){
  const d = new Date(jour+'T12:00:00');
  if(isNaN(d)) return jour;
  return d.toLocaleDateString('fr-FR',{weekday:'short', day:'2-digit', month:'2-digit'});
}

/* Lit le compteur saisi. Rend le métrage, ou null après avoir dit pourquoi. */
function finValiderCompteur(relance){
  let mFin = S.metrageFinVal ? parseFloat(String(S.metrageFinVal).replace(',','.')) : null;
  if(mFin !== null && isNaN(mFin)) mFin = null;

  // Le metrage n'est pas un champ de confort : sans lui la serie produit sort
  // sans longueur ni vitesse, et le dossier ne pese rien dans Besoins
  // matieres. Aucune sortie de secours ici — un compteur illisible se traite
  // avec la maintenance, pas en cloturant un dossier vide.
  if(mFin === null){
    showToast('Relevez le compteur machine — sans métrage, ni la vitesse ni '
             +'le besoin matière de ce dossier ne peuvent être calculés.','danger');
    return null;
  }
  const machine = S.machine || (S.adminMachineId && S.machines.find(m=>m.id===S.adminMachineId));
  const dernierM = machine ? machine.dernier_metrage : null;
  if(dernierM !== null && dernierM !== undefined && mFin < dernierM){
    showToast('Métrage invalide : le compteur était à '+Math.round(dernierM).toLocaleString('fr-FR')+' m — valeur saisie trop petite','danger');
    return null;
  }
  const plFin = plafondCompteur();
  if(plFin && mFin > plFin.plafond){ refuserAuDelaPlafond(mFin, plFin); return null; }
  if(S.saisies.length){
    const debutRow = S.saisies.find(s=>s.operation_code==='01'&&(s.metrage_total_debut??s.metrage_prevu)!=null);
    const debutCtr = debutRow ? parseFloat(debutRow.metrage_total_debut ?? debutRow.metrage_prevu) : null;
    if(debutCtr !== null && mFin < debutCtr){
      showToast('Métrage fin ('+Math.round(mFin).toLocaleString('fr-FR')+' m) inférieur au début de production ('+Math.round(debutCtr).toLocaleString('fr-FR')+' m)','danger');
      return null;
    }
    // Metrage du dossier rapporte au temps ecoule depuis le demarrage : au-dela
    // du plafond machine, le compteur est mal releve.
    const minutes = debutRow ? finMinutesEntre(debutRow.date_operation, nowIsoLocal()) : null;
    if(debutCtr !== null && S.vitesseMax && minutes != null){
      const metres = mFin - debutCtr;
      const vit = metres / Math.max(minutes, 1);
      if(vit > S.vitesseMax
         && !compteurConfirme('finCompteurConfirme', mFin, {
              titre:'Métrage à vérifier',
              lignes:[
                ['Compteur au début du dossier', Math.round(debutCtr).toLocaleString('fr-FR')+' m'],
                ['Compteur saisi', Math.round(mFin).toLocaleString('fr-FR')+' m'],
                ['Métrage', Math.round(metres).toLocaleString('fr-FR')+' m'],
                ['Durée depuis le démarrage', finDureeTxt(minutes)],
                ['Vitesse calculée', Math.round(vit).toLocaleString('fr-FR')+' m/min', true],
                ['Vitesse maximale de la machine', Math.round(S.vitesseMax)+' m/min'],
              ]}, relance)){
        return null;
      }
    }
  }
  return mFin;
}

/* Les trois heures, contrôlées. Rend {debut_calage, fin_calage, fin_prod},
   ou null après avoir dit pourquoi. */
function finValiderCalage(){
  const v = S.finCalageVals || {};
  const d = finCalageIso(v.debut), f = finCalageIso(v.fin), p = finCalageIso(v.prod);
  if(!d || !f || !p){
    showToast('Recopiez les trois heures du dossier de prod : début de calage, fin de calage, fin de prod.','danger');
    return null;
  }
  if(d > f){ showToast('La fin de calage ne peut pas précéder le début de calage.','danger'); return null; }
  if(!(f <= p)){ showToast('La fin de prod ne peut pas précéder la fin de calage.','danger'); return null; }
  if(p > nowIsoLocal()){ showToast('La fin de prod ne peut pas être dans le futur.','danger'); return null; }
  const seuil = S.finCalage && S.finCalage.seuil_alerte_min;
  if(seuil && finMinutesDossier(d, f) > seuil && !S.finCalageConfirme){
    showToast('Calage inhabituellement long — vérifiez les heures, puis confirmez.','danger');
    return null;
  }
  return {debut_calage:d, fin_calage:f, fin_prod:p};
}

function renderFinModal(){
  const etape = S.finEtape || 'choix';
  const termine = S.finDossierOui === true;

  // ── Champs du compteur ────────────────────────────────────────────────────
  if(!S.releveMachinePour) chargerDernierReleve();
  const machFin = S.machine||(S.adminMachineId&&S.machines.find(x=>x.id===S.adminMachineId));
  const metInp = champCompteur({id:'fin-metrage', valeur:S.metrageFinVal, auto:true,
    reference: machFin ? machFin.dernier_metrage : null, plafond: plafondCompteur(),
    onInput:v=>{ S.metrageFinVal = v; }});

  const etiqInp = h('input',{type:'number',placeholder:'Ex: 50000',step:'1',min:'0',
    style:{textAlign:'right'}});
  etiqInp.value = S.nbEtiquettes||'';
  etiqInp.addEventListener('input',e=>{ S.nbEtiquettes=e.target.value; });

  const compteurBloc = h('div',null,
    h('div',{className:'fab-field'},
      h('label',null,'Compteur machine, en mètres'),
      (()=>{
        const m = S.machine||(S.adminMachineId&&S.machines.find(x=>x.id===S.adminMachineId));
        if(!m || m.dernier_metrage==null) return null;
        return h('div',{className:'fab-field-hint'},
          'Dernier relevé : '+Math.round(m.dernier_metrage).toLocaleString('fr-FR')+' m');
      })(),
      metInp
    ),
    h('div',{className:'fab-field'},
      h('label',null,'Étiquettes produites'),
      etiqInp
    )
  );

  // ── Info prod : ce que le prochain doit savoir ────────────────────────────
  // Un dossier qui se termine sans un mot laisse la production suivante
  // redécouvrir seule ce qu'on vient d'apprendre. La note est donc exigée dès
  // que le dossier est déclaré terminé — « R.A.S. » est une réponse valable,
  // le silence n'en est pas une.
  const noteInp = h('textarea',{
    rows:'2',
    placeholder:'À savoir pour la prochaine fois…',
    style:{width:'100%',fontFamily:'inherit',fontSize:'14px',padding:'10px 12px',
           borderRadius:'8px',border:'1px solid var(--border2)',background:'var(--bg)',
           color:'var(--text)',resize:'vertical',minHeight:'58px'},
  });
  noteInp.value = S.finNoteVal||'';
  noteInp.addEventListener('input',e=>{ S.finNoteVal=e.target.value; });

  const noteBloc = h('div',{className:'fab-field'},
    h('div',{style:{display:'flex',alignItems:'center',justifyContent:'space-between',
        gap:'8px',marginBottom:'6px'}},
      h('label',{style:{margin:0}},'Info prod'),
      h('button',{
        type:'button',
        className:'fab-btn fab-btn-muted fab-btn-sm',
        style:{background:'var(--bg)'},
        onClick:()=>{ S.finNoteVal='R.A.S.'; noteInp.value='R.A.S.'; noteInp.focus(); }
      },'R.A.S.')),
    noteInp
  );

  // ── Aucun code matiere scanne : on demande pourquoi ──────────────────────
  // Un dossier qui se termine sans une seule bobine scannee ne dit rien de la
  // matiere qui l'a produit. Ce n'est pas toujours une faute — un poste de
  // repiquage ne consomme pas de frontal, une bobine entamee la veille a pu
  // etre scannee sur le dossier precedent — mais dans la base l'oubli et la
  // raison legitime ont exactement la meme allure, et c'est precisement la
  // difference qu'un audit FSC vient chercher.
  //
  // Les deux reponses courantes sont proposees d'un clic : sans elles, la
  // question se ferait repondre « RAS » et on aurait perdu la seule chose
  // qu'elle apporte.
  const aucuneMatiere = (S.finNbMatieres === 0);

  const motifInp = h('textarea',{
    rows:'1',
    placeholder:'Autre raison…',
    style:{width:'100%',fontFamily:'inherit',fontSize:'14px',padding:'10px 12px',
           borderRadius:'8px',border:'1px solid var(--border2)',background:'var(--bg)',
           color:'var(--text)',resize:'vertical',minHeight:'42px'},
  });
  motifInp.value = S.finMatiereMotif||'';
  motifInp.addEventListener('input',e=>{ S.finMatiereMotif=e.target.value; });

  const mkMotifBtn = (txt) => h('button',{
    type:'button',
    className:'fab-btn fab-btn-muted fab-btn-sm',
    onClick:()=>{ S.finMatiereMotif=txt; motifInp.value=txt; motifInp.focus(); }
  }, txt);

  // Rattacher ce qui est encore monte : la vraie reponse, verifiable, a la
  // place d'une phrase declarative.
  const finMontees = (aucuneMatiere && Array.isArray(S.finMontees)) ? S.finMontees : [];
  const repriseBloc = finMontees.length ? h('div',{style:{marginBottom:'10px'}},
    h('div',{className:'fab-field-hint',style:{marginBottom:'6px'}},
      'Bobines encore montées sur la machine :'),
    ...finMontees.map(b => h('div',{style:{fontSize:'13px',padding:'4px 0',color:'var(--text)'}},
      h('strong',null,(b.posteLabel||'')+' '),
      h('span',{style:{fontFamily:'monospace'}}, b.code_barre||''),
      h('span',{style:{color:'var(--muted)'}}, b.dernier_dossier ? ' · dossier '+b.dernier_dossier : ''))),
    h('button',{type:'button',className:'fab-btn fab-btn-success fab-btn-sm',style:{marginTop:'8px'},
      onClick: async ()=>{
        const ref = S.dossier ? (S.dossier.reference||'') : '';
        if(!ref) return;
        const body = {};
        const mid = (S.user&&S.user.machine_id) || S.adminMachineId;
        if(mid) body.machine_id = mid;
        try{
          const r = await apiFetch('/api/fabrication/dossiers/'+encodeURIComponent(ref)+'/reprendre-bobines',{
            method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
          const n = (r && r.rattachees) ? r.rattachees.length : 0;
          showToast(n ? n+' bobine'+(n>1?'s':'')+' rattachée'+(n>1?'s':'')+' au dossier.' : 'Aucune bobine à rattacher.', n ? 'success' : 'info');
          if(r && (r.alertes_fsc||[]).length) setTimeout(()=>debutConfirmerFscHeritees(r), 400);
          S.finMontees = null;
          await loadNbMatieresDossier();
        }catch(e){ showToast(e.message||'Erreur de rattachement.','danger'); }
      }}, 'Rattacher ces bobines au dossier')
  ) : null;

  const matiereBloc = aucuneMatiere ? h('div',{className:'fab-field',
    style:{padding:'12px 14px',borderRadius:'10px',
           background:'rgba(251,191,36,.10)',border:'1px solid rgba(251,191,36,.4)'}},
    h('label',null,'Aucune bobine scannée — pourquoi ?'),
    repriseBloc,
    h('div',{style:{display:'flex',gap:'8px',flexWrap:'wrap',marginBottom:'8px'}},
      mkMotifBtn('Bobine deja scannee sur un dossier precedent'),
      mkMotifBtn('Poste sans matiere')
    ),
    motifInp
  ) : null;

  // ── Écran Calage : la ligne du dossier de prod papier ─────────────────────
  // Trois heures, dans l'ordre où l'opérateur les a notées, pré-remplies
  // depuis les saisies. Une heure se règle au doigt, en 24 h : on touche la
  // ligne, une grille d'heures et une grille de minutes s'ouvrent dessous —
  // pas de sélecteur du navigateur, qui affiche AM/PM selon la langue du poste
  // et se manipule mal sur une tablette d'atelier.
  const renderCalage = () => {
    const p = S.finCalage;
    if(!p) return h('div',{className:'fab-modal-sub'},'Chargement des heures du dossier…');
    if(!S.finCalageVals) S.finCalageVals = finCalageValsDepuis(p);
    const vals = S.finCalageVals;
    const seuil = p.seuil_alerte_min;

    const dureesDe = () => {
      const d = finCalageIso(vals.debut), f = finCalageIso(vals.fin), pr = finCalageIso(vals.prod);
      return {mc: finMinutesDossier(d, f), mp: finMinutesDossier(f, pr)};
    };
    const {mc} = dureesDe();

    // ── Durées, en tête ── (recalculées à chaque frappe, sans reconstruire l'écran)
    const grand = (couleur) => h('div',{style:{fontSize:'30px',fontWeight:'800',lineHeight:'1.1',
      color:couleur,fontVariantNumeric:'tabular-nums'}}, '');
    const elCalage = grand('var(--accent)'), elProd = grand('var(--text)');
    const tuile = (libelle, valeur) => h('div',{style:{flex:'1',padding:'12px 14px',
        borderRadius:'10px',background:'var(--bg)',border:'1px solid var(--border)'}},
      h('div',{style:{fontSize:'11px',fontWeight:'700',letterSpacing:'.5px',
        textTransform:'uppercase',color:'var(--muted)',marginBottom:'4px'}},libelle),
      valeur);
    const durees = h('div',{style:{display:'flex',gap:'10px',marginBottom:'14px'}},
      tuile('Calage', elCalage), tuile('Production', elProd));
    const majDurees = () => {
      const x = dureesDe();
      elCalage.textContent = finDureeTxt(x.mc);
      elProd.textContent = finDureeTxt(x.mp);
    };
    majDurees();

    const long = seuil && mc != null && mc > seuil;
    if(!long && S.finCalageConfirme) S.finCalageConfirme = false;
    const alerte = long ? h('div',{style:{display:'flex',alignItems:'center',gap:'10px',
        flexWrap:'wrap',padding:'10px 14px',borderRadius:'10px',marginBottom:'14px',
        background:'rgba(251,191,36,.10)',border:'1px solid rgba(251,191,36,.4)',
        fontSize:'13px',color:'var(--text)'}},
      h('span',{style:{flex:'1'}},'Calage inhabituel — habituellement '
        +finDureeTxt(Math.round(p.mediane_machine_min||0))+'.'),
      S.finCalageConfirme
        ? h('span',{style:{fontWeight:'700',color:'var(--success)'}},'✓ Confirmé')
        : h('button',{type:'button',className:'fab-btn fab-btn-muted fab-btn-sm',
            style:{background:'var(--bg)'},
            onClick:()=>{ S.finCalageConfirme = true; fabRenderPreserveUi({}); }},
            'Les heures sont justes')) : null;

    // ── Heures : date + heure 24 h tapée au clavier ──
    // Même saisie que la fenêtre de modification d'une saisie dans MyProd
    // (makeDateTimeFields) : un champ date, un champ texte HH:MM. Le sélecteur
    // d'heure du navigateur passe en AM/PM selon la langue du poste.
    const champ = {background:'var(--card)',border:'1.5px solid var(--border)',borderRadius:'8px',
      padding:'9px 10px',color:'var(--text)',fontFamily:'inherit'};
    const ligne = (cle, libelle) => {
      const v = vals[cle];
      const jour = h('input',{type:'date',lang:'fr',value:v.jour||'',
        style:Object.assign({},champ,{fontSize:'14px',minWidth:'0'})});
      jour.addEventListener('change',()=>{ v.jour = jour.value; majDurees(); });
      const heure = h('input',{type:'text',inputmode:'numeric',autocomplete:'off',maxlength:'5',
        placeholder:'HH:MM',value:v.hm||'',
        style:Object.assign({},champ,{width:'96px',textAlign:'center',fontSize:'20px',
          fontWeight:'800',fontVariantNumeric:'tabular-nums'})});
      heure.addEventListener('input',()=>{
        const c = heure.value.replace(/\D/g,'').slice(0,4);
        heure.value = c.length > 2 ? c.slice(0,2)+':'+c.slice(2) : c;
        v.hm = /^([01]\d|2[0-3]):[0-5]\d$/.test(heure.value) ? heure.value : '';
        heure.style.borderColor = (heure.value.length === 5 && !v.hm) ? 'var(--danger)' : 'var(--border)';
        majDurees();
      });
      // L'alerte de calage inhabituel se réévalue quand on quitte le champ.
      heure.addEventListener('change',()=>fabRenderPreserveUi({}));
      return h('div',{style:{display:'grid',gridTemplateColumns:'1fr 150px 96px 22px',gap:'8px',
          alignItems:'center',marginBottom:'10px'}},
        h('div',{style:{fontSize:'11px',fontWeight:'700',letterSpacing:'.5px',
          textTransform:'uppercase',color:'var(--text2)'}},libelle),
        jour, heure,
        h('span',{style:{display:'inline-flex',color:'var(--accent)'},title:'Modifiable'},svgIcon('edit',16)));
    };

    // ── Métrages : compteur avant calage, en fin de calage, en fin de prod ──
    const cDeb = p.compteur_debut, cCal = p.compteur_fin_calage;
    const cFinRaw = S.metrageFinVal ? parseFloat(String(S.metrageFinVal).replace(',','.')) : null;
    const cFin = (cFinRaw != null && isFinite(cFinRaw)) ? cFinRaw : null;
    const diff = (a, b) => (a != null && b != null && a >= b) ? a - b : null;
    const mCal = diff(cCal, cDeb), mProd = diff(cFin, cCal), mTot = diff(cFin, cDeb);
    const fm = v => v == null ? '—' : Math.round(v).toLocaleString('fr-FR')+' m';
    const metre = (libelle, v, accent) => h('div',{style:{flex:'1',minWidth:'0'}},
      h('div',{style:{fontSize:'11px',fontWeight:'700',letterSpacing:'.5px',
        textTransform:'uppercase',color:'var(--muted)'}},libelle),
      h('div',{style:{fontSize:'18px',fontWeight:'800',fontVariantNumeric:'tabular-nums',
        color: accent ? 'var(--accent)' : 'var(--text)'}}, fm(v)));
    const metrages = h('div',{style:{marginTop:'6px',paddingTop:'12px',borderTop:'1px solid var(--border)'}},
      h('div',{style:{display:'flex',gap:'10px'}},
        metre('Métrage calage', mCal, true),
        metre('Métrage production', mProd, false),
        metre('Métrage total', mTot, false)),
      cCal == null ? h('div',{className:'fab-field-hint',style:{marginTop:'4px'}},
        'Compteur non relevé en fin de calage.') : null);

    // ── Signaler un chiffrage incohérent ──
    const sigInp = h('textarea',{rows:'2',placeholder:'Ce qui ne colle pas…',
      style:{width:'100%',fontFamily:'inherit',fontSize:'14px',padding:'10px 12px',minHeight:'58px',
             borderRadius:'8px',border:'1px solid var(--warn)',background:'var(--bg)',
             color:'var(--text)',resize:'vertical',marginTop:'8px'}});
    sigInp.value = S.finSignalement || '';
    sigInp.addEventListener('input', e=>{ S.finSignalement = e.target.value; });
    const signal = h('div',{style:{marginTop:'12px'}},
      h('button',{type:'button',className:'fin-lien-signal'+(S.finSignalOuvert?' actif':''),
          onClick:()=>{ set({finSignalOuvert: !S.finSignalOuvert});
                        if(!S.finSignalOuvert) return;
                        setTimeout(()=>{ try{ document.querySelector('.fin-signal-txt').focus(); }catch(_){} }, 60); }},
        svgIcon('alert',15), ' Signaler un chiffrage incohérent'),
      S.finSignalOuvert ? (sigInp.classList.add('fin-signal-txt'), sigInp) : null);

    return h('div',null,
      durees,
      alerte,
      p.erreur ? h('div',{className:'fab-modal-sub'},'Heures des saisies indisponibles'
        + (p.message ? ' — '+p.message : '') + '. Recopiez-les du dossier de prod.') : null,
      ligne('debut','Début calage'),
      ligne('fin','Fin calage'),
      finCalageMachine(p, vals),
      ligne('prod','Fin de prod'),
      metrages,
      signal
    );
  };

  // ── Envoi ─────────────────────────────────────────────────────────────────
  const submit = async()=>{
    const mFin = finValiderCompteur(submit);
    if(mFin === null){ set({finEtape:'compteur'}); return; }

    let calage = null;
    if(termine){
      calage = finValiderCalage();
      if(!calage){ set({finEtape:'calage'}); return; }
    }

    // Validation : info prod obligatoire à la clôture. « À reprendre plus
    // tard » n'exige rien — le dossier n'est pas fini, il n'y a pas encore de
    // bilan à en tirer.
    const noteTxt = String(S.finNoteVal||'').trim();
    if(termine && !noteTxt){
      showToast('Notez ce qu\'il faut savoir sur ce dossier — « R.A.S. » si rien à signaler.','danger');
      return;
    }

    // Validation : la raison de l'absence de traca matiere. Exigee seulement
    // quand on SAIT qu'aucun code n'a ete scanne — une requete ratee laisse
    // `finNbMatieres` a -1 et ne bloque personne.
    const motifTxt = String(S.finMatiereMotif||'').trim();
    if(aucuneMatiere && !motifTxt){
      showToast('Aucun code matiere scanne sur ce dossier — indiquez pourquoi.','danger');
      return;
    }

    set({showFinModal:false, loading:true});
    try{
      // v2.3.29 : préserve les données de l'alerte que l'op aurait
      // commencée à remplir avant de cliquer Fin de production. Sans
      // ça, l'auto-close backend écrit "Fermée auto : 89 – …" à la
      // place des réponses saisies (bug qualité produits finis).
      try {
        if(window.MysifaAlerts && typeof window.MysifaAlerts.flushOpenAcks === 'function'){
          await window.MysifaAlerts.flushOpenAcks();
        }
      } catch(_) {}
      const body = {
        operation:'89 - Fin de production',
        date_operation: nowIsoLocal(),
        no_dossier: S.dossier ? S.dossier.reference : null,
        machine: S.machine ? S.machine.nom : null,
        client: S.dossier ? (S.dossier.client||'') : '',
        designation: S.dossier ? (S.dossier.description||'') : '',
        fin_dossier: termine,
      };
      if(termine && noteTxt) body.info_prod = noteTxt;
      if(calage){
        const sig = String(S.finSignalement||'').trim();
        if(sig) calage.signalement = sig;
        body.calage = calage;
      }
      if(aucuneMatiere && motifTxt) body.matiere_absente_motif = motifTxt;
      body.metrage_fin = mFin;
      if(S.nbEtiquettes) body.qte_etiquettes = parseFloat(String(S.nbEtiquettes).replace(',','.'));
      if(S.adminMachineId) body.machine_id = S.adminMachineId;
      const r = await apiFetch('/api/fabrication/saisie',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(body),
      });
      if(r&&r.success){
        const nonAppliques = (r.calage && r.calage.motifs) ? r.calage.motifs.length : 0;
        if(termine && nonAppliques){
          showToast('Dossier clôturé. Une partie des heures de calage n\'a pas pu être reportée sur les saisies — voir Retour de prod.','info');
        } else {
          showToast(termine ? 'Dossier clôturé.' : 'Arrêt enregistré. Le dossier reste au planning.');
        }
        // v2.2.67 : refresh alertes — code 89 déclenche l'ack auto backend v2.2.65
        try { if(window.MysifaAlerts && typeof window.MysifaAlerts.refresh==='function') window.MysifaAlerts.refresh(); } catch(_){}
        fabPauseAutoRefresh(10000);
        await loadSession({noRender:true, silent:true});
      }
    }catch(e){
      showToast('Erreur : '+e.message,'danger');
    }finally{
      fabRenderPreserveUi(Object.assign({loading:false, metrageFinVal:'', nbEtiquettes:''},
                                        finReinitialiser()));
    }
  };

  // ── Navigation ────────────────────────────────────────────────────────────
  const etapes = termine ? FIN_ETAPES_CLOTURE.map(e=>e.cle) : ['compteur'];
  const idx = etapes.indexOf(etape);
  const precedent = () => set({finEtape: idx > 0 ? etapes[idx-1] : 'choix'});
  const suivant = () => {
    if(etape === 'compteur' && finValiderCompteur(suivant) === null) return;
    if(etape === 'calage' && !finValiderCalage()) return;
    set({finEtape: etapes[idx+1]});
  };
  const dernier = idx === etapes.length - 1;

  const mkChoix = (val, label, consequence, colorVar, rgb) => h('button',{
      type:'button',
      style:{
        flex:'1',padding:'18px 12px',borderRadius:'12px',border:'2px solid',
        borderColor:`rgba(${rgb},.45)`,background:`rgba(${rgb},.08)`,
        color:`var(${colorVar})`,fontWeight:'800',fontSize:'16px',cursor:'pointer',
        fontFamily:'inherit',display:'flex',flexDirection:'column',alignItems:'center',
        gap:'6px',textAlign:'center',transition:'background .15s',
      },
      onClick:()=>set({finDossierOui:val, finEtape:'compteur'})
    },
    h('span',null,label),
    h('span',{style:{fontSize:'12px',fontWeight:'500',color:'var(--text2)'}},consequence)
  );

  // Fil d'étapes : où on en est, et ce qu'il reste.
  // Passage d'un écran à l'autre : il glisse, la barre avance, la pastille de
  // l'étape s'allume. Le conducteur VOIT qu'il a changé d'écran et qu'il en
  // reste — sans ça trois écrans se ressemblent et il valide en croyant avoir
  // fini. L'animation ne joue qu'au changement d'écran, pas à chaque rendu.
  const etapeAvant = S._finEtapeVue;
  const change = etapeAvant !== etape;
  const sens = (change && etapeAvant != null && FIN_ORDRE.indexOf(etape) < FIN_ORDRE.indexOf(etapeAvant))
    ? 'arriere' : 'avant';
  S._finEtapeVue = etape;
  const pct = i => Math.max(0, Math.min(100, ((i+1) / FIN_ETAPES_CLOTURE.length) * 100));
  const idxAvant = etapes.indexOf(etapeAvant);
  let progres = null;
  if(termine && etape !== 'choix'){
    const barre = h('div',{className:'fin-progres-barre'+(change?' anime':''),style:{width:pct(idx)+'%'}});
    barre.style.setProperty('--fin-de', (idxAvant >= 0 ? pct(idxAvant) : 0)+'%');
    progres = h('div',{className:'fin-progres'}, barre);
  }

  const fil = (etape !== 'choix') ? h('div',{style:{display:'flex',alignItems:'center',gap:'8px',
      flexWrap:'wrap',marginBottom:'10px',fontSize:'12px'}},
    h('button',{type:'button',className:'fab-btn fab-btn-muted fab-btn-sm',
        style:{background:'var(--bg)'},onClick:()=>set({finEtape:'choix'})},
      termine ? 'Dossier terminé' : 'À reprendre plus tard', ' · Changer'),
    termine ? h('div',{style:{display:'flex',gap:'6px',alignItems:'center',marginLeft:'auto'}},
      ...FIN_ETAPES_CLOTURE.map((e,i)=>h('span',{className:(i===idx && change)?'fin-pill-allume':'',style:{
          padding:'4px 10px',borderRadius:'20px',fontWeight:'700',
          border:'1px solid '+(i===idx?'var(--accent)':'var(--border)'),
          background: i===idx ? 'var(--accent-bg)' : 'var(--bg)',
          color: i===idx ? 'var(--accent)' : (i<idx ? 'var(--success)' : 'var(--muted)'),
        }}, (i<idx?'✓ ':(i+1)+' ')+e.label))) : null
  ) : null;

  let corps, boutons;
  if(etape === 'choix'){
    corps = h('div',null,
      h('div',{style:{fontWeight:'800',fontSize:'15px',color:'var(--text)',marginBottom:'12px'}},
        'Que devient ce dossier ?'),
      h('div',{style:{display:'flex',gap:'12px'}},
        mkChoix(true,  'Dossier terminé',      'Il sort du planning',  '--success', '52,211,153'),
        mkChoix(false, 'À reprendre plus tard', 'Il reste au planning', '--warn',    '251,191,36')
      ));
    boutons = [h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',onClick:fermerFinModal},'Annuler')];
  } else {
    if(etape === 'compteur') corps = h('div',null, compteurBloc, termine ? null : matiereBloc);
    else if(etape === 'calage') corps = renderCalage();
    else corps = h('div',null, matiereBloc, noteBloc);
    boutons = [
      h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',onClick:fermerFinModal},'Annuler'),
      h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',style:{background:'var(--bg)'},
        onClick:precedent},'← Retour'),
      dernier
        ? h('button',{className:'fab-btn '+(termine?'fab-btn-danger':'fab-btn-warn'),onClick:submit},
            svgIcon('flag',15),' '+(termine ? 'Clôturer le dossier' : 'Arrêter pour aujourd\'hui'))
        : h('button',{className:'fab-btn fab-btn-primary',onClick:suivant},'Suivant →'),
    ];
  }

  // La fenêtre entre en scène une fois. Les rendus suivants (un toucher sur la
  // grille des heures, un écran de plus) ne rejouent pas son apparition : elle
  // clignoterait à chaque geste.
  const premiere = !S._finModalVue;
  S._finModalVue = true;
  return h('div',{className:'fab-modal-overlay',onClick:(e)=>{if(e.target===e.currentTarget)fermerFinModal();}},
    h('div',{className:'fab-modal',style:premiere?null:{animation:'none'}},
      h('div',{className:'fab-modal-title'},opLabel('89','Fin de production')),
      S.dossier ? h('div',{className:'fab-modal-sub'},
        'Dossier ',
        h('strong',{className:(S.dossier.fictif||isFictifDossierRef(S.dossier.reference))?'fab-fictif-label':''},
          fabDossierRefLabel(S.dossier)),
        (S.dossier.client && !(S.dossier.fictif||isFictifDossierRef(S.dossier.reference))) ? (' — '+S.dossier.client) : ''
      ) : null,
      fil,
      progres,
      h('div',{className: change ? 'fin-etape-entre '+sens : ''}, corps),
      h('div',{className:'fab-modal-btns'}, ...boutons)
    )
  );
}

/* ── Compteur en fin de calage ───────────────────────────────────────────
   Le « 03 Production » qui suit un calage est déjà enregistré, à l'heure du
   clic. On propose seulement de relever le compteur : la différence avec le
   relevé du début de dossier est la gâche de calage. Facultatif — « Passer »
   ne coûte rien. */

function fermerCompteurCalage(){
  set({showCompteurCalage:false, compteurCalageCtx:null, compteurCalageVal:'', compteurCalageBusy:false});
}

async function enregistrerCompteurCalage(){
  const ctx = S.compteurCalageCtx;
  if(!ctx) return;
  const raw = String(S.compteurCalageVal||'').trim().replace(',','.');
  const m = raw ? parseFloat(raw) : NaN;
  if(isNaN(m) || m < 0){ showToast('Indiquez le compteur en mètres, ou passez.','danger'); return; }
  if(ctx.dernier_metrage != null && m < ctx.dernier_metrage){
    showToast('Compteur invalide : le dernier relevé était à '
      +Math.round(ctx.dernier_metrage).toLocaleString('fr-FR')+' m.','danger');
    return;
  }
  set({compteurCalageBusy:true});
  try{
    await apiFetch('/api/fabrication/saisie/'+ctx.saisie_id+'/compteur-fin-calage',{
      method:'PUT',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({metrage_compteur:m}),
    });
    showToast('Compteur enregistré.');
    fermerCompteurCalage();
    await loadSession({noRender:true, silent:true});
    render();
  }catch(e){
    showToast('Erreur : '+e.message,'danger');
    set({compteurCalageBusy:false});
  }
}

function renderCompteurCalageModal(){
  const ctx = S.compteurCalageCtx || {};
  if(!S.releveMachinePour) chargerDernierReleve();
  const lueCal = compteurMachineLu();
  const cmCal = S.releveMachine ? S.releveMachine.compteur_machine : null;
  if(lueCal && !S.compteurCalageVal && S.compteurAutoPose?.calage !== S.releveMachinePour){
    S.compteurAutoPose = Object.assign(S.compteurAutoPose||{}, {calage:S.releveMachinePour});
    S.compteurCalageVal = String(lueCal.valeur);
  }
  const inp = h('input',{type:'number',placeholder:'Ex: 14200',step:'1',min:'0',
    style:{textAlign:'right',fontSize:'18px'}});
  inp.value = S.compteurCalageVal||'';
  inp.addEventListener('input',e=>{ S.compteurCalageVal=e.target.value; });
  inp.addEventListener('keydown',e=>{ if(e.key==='Enter') enregistrerCompteurCalage(); });
  requestAnimationFrame(()=>{ try{ inp.focus(); }catch(_){} });
  return h('div',{className:'fab-modal-overlay',onClick:(e)=>{if(e.target===e.currentTarget)fermerCompteurCalage();}},
    h('div',{className:'fab-modal',style:{maxWidth:'420px'}},
      h('div',{className:'fab-modal-title'},'Fin de calage'),
      h('div',{className:'fab-modal-sub'},
        'Production démarrée. Relevez le compteur machine maintenant pour mesurer '
        +'la gâche de calage — facultatif.'),
      h('div',{className:'fab-field'},
        h('label',null,'Compteur machine, en mètres'),
        ctx.dernier_metrage != null
          ? h('div',{className:'fab-field-hint'},
              'Dernier relevé : '+Math.round(ctx.dernier_metrage).toLocaleString('fr-FR')+' m')
          : null,
        inp,
        (lueCal && String(lueCal.valeur)===String(S.compteurCalageVal))
          ? h('div',{className:'fab-field-hint'},'Lu sur la machine à '+fmtTime(lueCal.lu_le)+'.')
          : (cmCal && cmCal.valeur==null && cmCal.raison)
            ? h('div',{className:'fab-field-hint'},'Compteur machine indisponible : '+cmCal.raison+'.') : null),
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',style:{background:'var(--bg)'},
          disabled:!!S.compteurCalageBusy,onClick:fermerCompteurCalage},'Passer'),
        h('button',{className:'fab-btn fab-btn-primary',disabled:!!S.compteurCalageBusy,
          onClick:enregistrerCompteurCalage},'Enregistrer'))
    )
  );
}

/* ── Changement d'outil (plaque, contre-partie, magnétique, cliché…) ───────── */
/* Aucun code n'est écrit en dur ici : c'est le référentiel qui dit si un code
   monte un outil (operation_codes.outil_type, édité dans Paramètres). Ajouter
   « 91 - Changement Anilox » se fait donc sans toucher au front.

   La saisie part au CLIC, pas à la validation. Un changement d'outil dure
   plusieurs minutes et le conducteur cherche ses numéros pendant ce temps :
   si l'heure n'était écrite qu'à la fin, elle serait fausse de toute la durée
   de la recherche. Le formulaire s'ouvre donc derrière une saisie déjà
   enregistrée, et « Annuler » la supprime. */

function opFormulaire(code){
  const o = OPS && OPS[code];
  return (o && o.formulaire) ? String(o.formulaire) : '';
}
async function ouvrirOperationMaintenance(code, label){
  if(!(S.machines || []).length) await loadMachines();
  MySifaMaintSaisie.modale({
    titre: code+' - '+label,
    machine: (S.machine && S.machine.nom) || '',
    machines: (S.machines || []).map(m => m.nom).filter(Boolean),
    role: (S.user && S.user.role) || '',
    // Intervention reliée au code (maint_code) : préchoisie dans la fenêtre.
    intervention: (OPS && OPS[code] && OPS[code].maint_code) || '',
    apres: info => triggerOp(code, label,
      {commentaire: info.libelle + (info.commentaire ? ' — ' + info.commentaire : '')}),
  });
}

function opOutilType(code){
  const o = OPS && OPS[code];
  return (o && o.outil_type) ? String(o.outil_type) : '';
}

const OUTIL_ORIGINE_LABEL = {referentiel:'Déjà monté', rvgi:'RVGI', fiche:'Fiche technique'};
const _outilTimers = {avant:null, apres:null};

function ouvrirFormulaireOutil(op, ctx){
  Object.assign(S, {
    showOutilModal:true,
    outilOp:{code:(op&&op.code)||'', label:(op&&op.label)||''},
    outilCtx:ctx,
    outilMetrage:'',
    outilAvant: ctx && ctx.outil_actuel ? ctx.outil_actuel : null,
    outilApres: null,
    outilQAvant: ctx && ctx.outil_actuel ? ctx.outil_actuel.numero : '',
    outilQApres: '',
    outilResAvant: null,
    outilResApres: null,
    outilBusy:false,
    outilHs:false,
    outilHsMotif:'',
    outilEditAvant:false,
    outilEditApres:false,
  });
  fabPauseAutoRefresh(180000);
  render();
}

/* Changement d'outil laissé incomplet (page rechargée, tablette éteinte) :
   le formulaire se rouvre, on ne passe pas à autre chose sans compteur ni
   outils (retour du 11/12/2026). Il se quitte en enregistrant le changement
   ou en annulant la saisie. */
function _rouvrirOutilIncomplet(d, sansRendu){
  const ctx = d && d.outil_a_completer;
  if(!ctx || S.showOutilModal || isRepiquageMode()) return;
  if(sansRendu){
    Object.assign(S, {showOutilModal:true, outilOp:{code:ctx.code||'', label:ctx.label||''},
      outilCtx:ctx, outilMetrage:'', outilAvant:ctx.outil_actuel||null, outilApres:null,
      outilQAvant:ctx.outil_actuel?ctx.outil_actuel.numero:'', outilQApres:'',
      outilResAvant:null, outilResApres:null, outilBusy:false, outilHs:false, outilHsMotif:''});
    fabPauseAutoRefresh(180000);
    return;
  }
  ouvrirFormulaireOutil({code:ctx.code||'', label:ctx.label||''}, ctx);
}

function fermerFormulaireOutil(){
  Object.assign(S, {
    showOutilModal:false, outilOp:null, outilCtx:null, outilMetrage:'',
    outilAvant:null, outilApres:null, outilQAvant:'', outilQApres:'',
    outilResAvant:null, outilResApres:null, outilBusy:false,
    outilHs:false, outilHsMotif:'', outilEditAvant:false, outilEditApres:false,
  });
}

async function annulerChangementOutil(){
  const ctx = S.outilCtx;
  if(!ctx || !ctx.saisie_id){ fermerFormulaireOutil(); render(); return; }
  set({outilBusy:true});
  try{
    await apiFetch('/api/fabrication/saisie/'+ctx.saisie_id+'/changement-outil',
                   {method:'DELETE'});
    showToast('Saisie annulée.');
  }catch(e){
    showToast('Erreur : '+e.message,'danger');
  }
  fermerFormulaireOutil();
  await loadSession({noRender:true, silent:true});
  render();
}

async function enregistrerChangementOutil(){
  const ctx = S.outilCtx;
  if(!ctx) return;
  const nature = String(ctx.type_label||'outil').toLowerCase();
  const raw = String(S.outilMetrage||'').trim().replace(',','.');
  const m = raw ? parseFloat(raw) : NaN;
  if(isNaN(m)){
    showToast('Relevez le compteur machine au moment du changement.','danger');
    return;
  }
  if(ctx.dernier_metrage!=null && m < ctx.dernier_metrage){
    showToast('Métrage invalide : le compteur était à '
      +Math.round(ctx.dernier_metrage).toLocaleString('fr-FR')
      +' m — valeur saisie trop petite','danger');
    return;
  }
  if(ctx.plafond && m > ctx.plafond.plafond){
    showToast('Compteur invraisemblable : +'+Math.round(m - ctx.plafond.precedent).toLocaleString('fr-FR')
      +' m depuis le relevé précédent. Vérifiez le nombre de chiffres.','danger');
    return;
  }
  // Recherche ouverte avec un numéro tapé mais rien choisi dans la liste :
  // enregistrer garderait l'ancien outil sans que le conducteur le voie.
  if((S.outilEditAvant && String(S.outilQAvant||'').trim())
     || (S.outilEditApres && String(S.outilQApres||'').trim())){
    showToast('Choisissez la '+nature+' dans la liste, ou « Garder ».','danger');
    return;
  }
  // Rien en place (pas de cliché au démarrage) : pose seule, sans démonté.
  const poseSeule = !!ctx.aucun_en_place;
  if(!S.outilApres || (!S.outilAvant && !poseSeule)){
    showToast(poseSeule ? 'Indiquez la '+nature+' montée.'
      : 'Indiquez la '+nature+' démontée et la '+nature+' montée.','danger');
    return;
  }
  // Même référence : admise pour une nature qui le permet (un cliché porte
  // plusieurs tapis d'encrage), refusée sinon. Le serveur contrôle pareil.
  if(S.outilAvant && S.outilAvant.id === S.outilApres.id && !ctx.meme_reference){
    showToast('La '+nature+' montée est la même que la '+nature+' démontée.','danger');
    return;
  }
  if(S.outilHs && !String(S.outilHsMotif||'').trim()){
    showToast('Motif obligatoire pour signaler la '+nature+' HS.','danger');
    const mo = document.getElementById('outil-hs-motif'); if(mo) mo.focus();
    return;
  }
  set({outilBusy:true});
  let reprise = null;
  try{
    const rep = await apiFetch('/api/fabrication/saisie/'+ctx.saisie_id+'/changement-outil',{
      method:'PUT', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({
        metrage_compteur: m,
        outil_avant_id: poseSeule ? null : S.outilAvant.id,
        outil_apres_id: S.outilApres.id,
        hs_avant: !poseSeule && !!S.outilHs,
        hs_motif: S.outilHs ? String(S.outilHsMotif||'').trim() : '',
      }),
    });
    reprise = rep && rep.reprise;
    showToast(S.outilHs
      ? 'Changement enregistré · HS signalé sur '+S.outilAvant.numero+'.'
      : 'Changement enregistré.');
    fermerFormulaireOutil();
  }catch(e){
    showToast('Erreur : '+e.message,'danger');
    set({outilBusy:false});
    return;
  }
  // La machine produisait avant le changement : elle reprend la production
  // tout de suite, par la saisie normale (retour du 11/12/2026).
  if(reprise && reprise.code){
    await triggerOp(reprise.code, reprise.label || reprise.code);
    return;
  }
  await loadSession({noRender:true, silent:true});
  render();
}

/* Moteur de saisie : la recherche part vers le serveur, qui interroge d'un
   coup le référentiel local, le miroir RVGI et les fiches techniques. */
async function chercherOutil(role, terme){
  const ctx = S.outilCtx;
  if(!ctx) return;
  const cle = role==='avant' ? 'outilResAvant' : 'outilResApres';
  try{
    const d = await apiFetch('/api/fabrication/outils/recherche'
      +'?type='+encodeURIComponent(ctx.outil_type)
      +'&q='+encodeURIComponent(terme||''));
    S[cle] = d;
  }catch(e){
    S[cle] = {resultats:[], creation:null, _err:e.message};
  }
  peuplerResultatsOutil(role);
}

async function choisirOutil(role, entree){
  const ctx = S.outilCtx;
  if(!ctx) return;
  try{
    const outil = await apiFetch('/api/fabrication/outils',{
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({
        type: ctx.outil_type, numero: entree.numero,
        label: entree.label, origine: entree.origine,
      }),
    });
    if(role==='avant'){ S.outilAvant = outil; S.outilQAvant = outil.numero; S.outilResAvant = null; S.outilEditAvant = false; }
    else              { S.outilApres = outil; S.outilQApres = outil.numero; S.outilResApres = null; S.outilEditApres = false; }
    render();
  }catch(e){
    showToast('Erreur : '+e.message,'danger');
  }
}

function peuplerResultatsOutil(role){
  const hote = document.getElementById('outil-res-'+role);
  if(!hote) return;
  const d = role==='avant' ? S.outilResAvant : S.outilResApres;
  hote.innerHTML = '';
  if(!d) return;
  if(d._err){
    hote.appendChild(h('div',{className:'fab-outil-vide'}, d._err));
    return;
  }
  const lignes = [];
  if(d.creation){
    lignes.push(h('button',{
      type:'button', className:'fab-outil-item fab-outil-item--creer',
      onClick:()=>choisirOutil(role, {numero:d.creation, label:null, origine:'poste'}),
    },
      svgIcon('plus-circle',14),
      h('span',{className:'fab-outil-num'},'Créer l\'outil '+d.creation),
      h('span',{className:'fab-outil-badge'},'nouveau')
    ));
  }
  (d.resultats||[]).forEach(o=>{
    lignes.push(h('button',{
      type:'button', className:'fab-outil-item',
      onClick:()=>choisirOutil(role, o),
    },
      h('span',{className:'fab-outil-num'}, o.numero),
      o.label ? h('span',{className:'fab-outil-lbl'}, o.label) : null,
      o.hs ? outilHsBadge(o.hs) : null,
      h('span',{className:'fab-outil-badge'},
        OUTIL_ORIGINE_LABEL[o.origine] || o.origine)
    ));
  });
  if(!lignes.length){
    hote.appendChild(h('div',{className:'fab-outil-vide'},
      'Aucun outil ne correspond. Tapez le numéro pour le créer.'));
    return;
  }
  lignes.forEach(l=>hote.appendChild(l));
}

/* « Signaler HS » sous l'outil démonté (décision du 08/12/2026) : un outil
   est valide sauf signalé HS. On le constate en le démontant. Le HS se lève
   depuis MyProd › Outils, pas d'ici. */
function champSignalerHs(){
  const coche = !!S.outilHs;
  const motif = coche ? h('input',{type:'text', id:'outil-hs-motif', maxlength:'1000',
      placeholder:'Motif obligatoire (dent cassée, coupe irrégulière…)', value:S.outilHsMotif||'',
      required:true, style:{marginTop:'8px'},
      onInput:e=>{ S.outilHsMotif = e.target.value; }}) : null;
  return h('div',{style:{marginTop:'10px'}},
    h('label',{style:{display:'flex',alignItems:'center',gap:'10px',cursor:'pointer',
        padding:'10px 12px',borderRadius:'10px',fontWeight:'700',fontSize:'14px',
        border:'1px solid '+(coche?'var(--danger)':'var(--border)'),
        background:'var(--bg)', color:coche?'var(--danger)':'var(--text)'}},
      h('input',{type:'checkbox', checked:coche, style:{width:'18px',height:'18px'},
        onChange:e=>{
          S.outilHs = e.target.checked;
          render();
          if(S.outilHs) requestAnimationFrame(()=>{ const m = document.getElementById('outil-hs-motif'); if(m) m.focus(); });
        }}),
      'Signaler HS'),
    motif);
}

function champOutil(role, ctx){
  const nature = String(ctx.type_label||'Outil');
  const choisi = role==='avant' ? S.outilAvant : S.outilApres;
  const cleQ = role==='avant' ? 'outilQAvant' : 'outilQApres';
  const cleEdit = role==='avant' ? 'outilEditAvant' : 'outilEditApres';
  const titre = h('label',null, nature+(role==='avant'?' démontée':' montée'));

  // Démonté connu par les saisies (démarrage confirmé ou changement
  // précédent) : verrouillé, c'est forcément celui-là (13/12/2026).
  const verrou = role==='avant' && !!ctx.avant_verrouille && !!choisi;
  // Outil connu : une carte, un bouton pour en changer. Pas de champ.
  if(choisi && !S[cleEdit]){
    return h('div',{className:'fab-field'}, titre,
      h('div',{className:'fab-outil-carte'},
        h('span',{className:'fab-outil-num'}, choisi.numero),
        choisi.label ? h('span',{className:'fab-outil-lbl'}, choisi.label) : null,
        verrou ? h('span',{className:'fab-outil-verrou', title:'En place sur la machine'},
          svgIcon('lock',13)) :
        h('button',{type:'button', className:'fab-btn fab-btn-muted fab-btn-sm fab-outil-changer',
          onClick:()=>{
            S[cleEdit] = true; S[cleQ] = '';
            render();
            requestAnimationFrame(()=>{ const el = document.getElementById('outil-q-'+role); if(el) el.focus(); });
          }}, svgIcon('search',13),' Changer')),
      role==='avant' && !ctx.reference_modele ? champSignalerHs() : null
    );
  }

  const inp = h('input',{
    type:'search', autocomplete:'off', id:'outil-q-'+role,
    placeholder:'Numéro ou libellé, ou scannez l\'étiquette',
  });
  inp.value = S[cleQ] || '';
  inp.addEventListener('input', e=>{
    S[cleQ] = e.target.value;
    if(_outilTimers[role]) clearTimeout(_outilTimers[role]);
    _outilTimers[role] = setTimeout(()=>chercherOutil(role, S[cleQ]), 250);
  });
  inp.addEventListener('focus', ()=>{
    const d = role==='avant' ? S.outilResAvant : S.outilResApres;
    if(!d) chercherOutil(role, S[cleQ]);
  });
  inp.addEventListener('keydown', e=>{
    if(e.key === 'Escape' && choisi){ e.preventDefault(); S[cleEdit] = false; render(); }
  });

  // Côté montée, pour une nature qui l'admet (cliché : plusieurs tapis) :
  // remonter la référence démontée en un appui.
  const memeBtn = (role==='apres' && ctx.meme_reference && S.outilAvant)
    ? h('button',{type:'button', className:'fab-btn fab-btn-muted fab-btn-sm fab-outil-meme',
        onClick:()=>{
          S.outilApres = S.outilAvant; S.outilQApres = S.outilAvant.numero;
          S.outilResApres = null; S.outilEditApres = false; render();
        }},
        svgIcon('refresh-ccw',13),' Même référence')
    : null;

  return h('div',{className:'fab-field'},
    titre,
    memeBtn,
    h('div',{className:'fab-outil-recherche'}, inp,
      choisi ? h('button',{type:'button', className:'fab-btn fab-btn-muted fab-btn-sm fab-outil-garder',
        onClick:()=>{ S[cleEdit] = false; S[cleQ] = choisi.numero; render(); }}, 'Garder '+choisi.numero) : null),
    h('div',{className:'fab-outil-res', id:'outil-res-'+role})
  );
}

function renderOutilModal(){
  const op  = S.outilOp || {code:'', label:''};
  const ctx = S.outilCtx;
  const titre = h('div',{className:'fab-modal-title'},
    svgIcon('tool',18),' '+op.code+' — '+op.label);

  if(!ctx){
    return h('div',{className:'fab-modal-overlay'},
      h('div',{className:'fab-modal'}, titre,
        h('div',{className:'fab-modal-sub'},'Lecture du référentiel…')
      )
    );
  }

  const nature = String(ctx.type_label||'Outil');
  const dernier = ctx.dernier_metrage;
  if(!S.releveMachinePour) chargerDernierReleve();
  const metChamp = champCompteur({id:'outil-metrage', valeur:S.outilMetrage, auto:true,
    reference:dernier, plafond:ctx.plafond, onInput:v=>{ S.outilMetrage = v; }});

  const metBloc = h('div',{className:'fab-field'},
    h('label',{for:'outil-metrage'},'Compteur machine'),
    dernier!=null ? h('div',{className:'fab-field-hint'},
      'Dernier relevé : '+Math.round(dernier).toLocaleString('fr-FR')+' m') : null,
    metChamp
  );

  const modal = h('div',{className:'fab-modal-overlay'},
    h('div',{className:'fab-modal'},
      titre,
      h('div',{className:'fab-modal-sub'},
        ctx.aucun_en_place
          ? 'Heure enregistrée. Aucune '+nature.toLowerCase()+' en place : indiquez celle qui est posée.'
          : 'Heure enregistrée. Complétez le compteur et les '+nature.toLowerCase()+'s.'),
      metBloc,
      ctx.aucun_en_place ? null : champOutil('avant', ctx),
      champOutil('apres', ctx),
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-muted', disabled:!!S.outilBusy,
          onClick:annulerChangementOutil},'Annuler la saisie'),
        h('button',{className:'fab-btn fab-btn-primary', disabled:!!S.outilBusy,
          onClick:enregistrerChangementOutil},
          svgIcon('check',15),' Enregistrer le changement')
      )
    )
  );
  setTimeout(()=>{ peuplerResultatsOutil('avant'); peuplerResultatsOutil('apres'); },0);
  return modal;
}

function renderOpCommentModal(){
  const mr = document.getElementById('mroot');
  if(!mr) return;
  if(!S.showOpCommentModal){
    if(!S.ofImportModal && !S.ofEditModal && !S.ficheEditModal) mr.innerHTML = '';
    return;
  }
  mr.innerHTML = '';

  const op = S.opCommentOp || {code:'', label:''};
  const reg = CODES_COMMENTAIRE_OBLIGATOIRE[op.code] || {};

  let submitBtn;
  const ta = h('textarea',{ placeholder: reg.exemple || 'Précisez…', rows:'4' });
  ta.value = S.opCommentTxt || '';

  const syncSubmit = ()=>{
    const ok = !!(ta.value||'').trim();
    if(submitBtn) submitBtn.disabled = !ok;
  };

  ta.addEventListener('input',e=>{
    S.opCommentTxt = e.target.value;
    syncSubmit();
  });

  const fermer = ()=>set({showOpCommentModal:false, opCommentOp:null, opCommentTxt:''});

  async function confirmer(){
    const text = (ta.value||'').trim();
    if(!text) return;
    set({showOpCommentModal:false, opCommentOp:null, opCommentTxt:''});
    await triggerOp(op.code, op.label, {commentaire:text});
  }

  submitBtn = h('button',{
    className:'btn btn-accent',
    disabled:!((S.opCommentTxt||'').trim()),
    onClick:confirmer,
  },'Valider');

  mr.appendChild(
    h('div',{className:'fab-modal-overlay',onClick:(e)=>{if(e.target===e.currentTarget)fermer();}},
      h('div',{className:'fab-modal'},
        h('div',{className:'fab-modal-title'},svgIcon('alert',18),' '+op.code+' \u2014 '+op.label),
        h('div',{className:'fab-modal-sub'},
          "Sans commentaire, cette saisie ne dit que l'heure : le libell\u00e9 seul "
          +"ne permet ni de comprendre l'intervention plus tard, ni de la compter "
          +"avec ses semblables."
        ),
        h('div',{className:'fab-field'},
          h('label',null, reg.quoi || 'Pr\u00e9cisez'),
          ta
        ),
        h('div',{className:'fab-modal-btns'},
          h('button',{className:'btn btn-ghost',onClick:fermer},'Annuler'),
          submitBtn
        )
      )
    )
  );
  setTimeout(()=>ta.focus(),50);
}

/* Champ de relevé du compteur machine, partagé par le changement d'outil et
   la correction de métrage. Texte numérique avec un id : le curseur survit
   aux re-rendus (_fabRestoreUiState), et aucune flèche +/- ne recouvre le
   chiffre. Sous le champ, la valeur relue et son écart à `reference`. */
function champCompteur({id, valeur, reference, libelleRef, plafond, onInput, auto}){
  const inp = h('input',{type:'text', id, inputmode:'numeric', autocomplete:'off',
    placeholder: reference!=null ? String(Math.round(reference)) : 'Ex : 14200'});
  // Machine branchée : le compteur lu sur l'automate remplit le champ, une
  // fois par ouverture du formulaire. Effacé à la main, il ne revient pas.
  const lue = auto ? compteurMachineLu() : null;
  S.compteurAutoPose = S.compteurAutoPose || {};
  if(lue && (valeur==null || valeur==='') && S.compteurAutoPose[id] !== S.releveMachinePour){
    S.compteurAutoPose[id] = S.releveMachinePour;
    valeur = String(lue.valeur);
    if(onInput) onInput(valeur);
  }
  inp.value = valeur!=null ? String(valeur) : '';
  const cm = auto && S.releveMachine ? S.releveMachine.compteur_machine : null;
  const origine = (lue && String(lue.valeur)===inp.value)
    ? h('div',{className:'fab-field-hint'},'Lu sur la machine à '+fmtTime(lue.lu_le)+'.')
    : (cm && cm.valeur==null && cm.raison)
      ? h('div',{className:'fab-field-hint'},'Compteur machine indisponible : '+cm.raison+'.') : null;
  const lu = h('div',{className:'fab-metrage-lu'});
  const maj = ()=>{
    const v = inp.value ? parseInt(inp.value,10) : NaN;
    lu.className = 'fab-metrage-lu';
    lu.textContent = '';
    if(isNaN(v)) return;
    lu.appendChild(h('b',null, v.toLocaleString('fr-FR')+' m'));
    // Plafond physique fourni par le serveur (_plafond_releve) : même refus
    // qu'à l'enregistrement, mais dès la frappe.
    if(plafond && v > plafond.plafond){
      lu.classList.add('ko');
      lu.appendChild(txt(' — impossible : +'
        +Math.round(v - plafond.precedent).toLocaleString('fr-FR')
        +' m depuis le relevé précédent. Vérifiez le nombre de chiffres.'));
      return;
    }
    if(reference==null) return;
    const ecart = v - Math.round(reference);
    if(libelleRef){
      if(!ecart) return;
      lu.appendChild(txt(' · '));
      lu.appendChild(h('span',null,
        (ecart>0?'+':'−')+Math.abs(ecart).toLocaleString('fr-FR')+' m '+libelleRef));
    }else if(ecart < 0){
      lu.classList.add('ko');
      lu.appendChild(txt(' — inférieur au dernier relevé'));
    }else{
      lu.classList.add('ok');
      lu.appendChild(txt(' · '));
      lu.appendChild(h('span',{className:'fab-metrage-ecart'},
        '+'+ecart.toLocaleString('fr-FR')+' m depuis le dernier relevé'));
    }
  };
  inp.addEventListener('input',e=>{
    const el = e.target;
    const brut = el.value;
    const net = brut.replace(/[^0-9]/g,'');
    if(net !== brut){
      // Retire espaces, lettres, signes sans renvoyer le curseur en fin
      const pos = (el.selectionStart ?? brut.length);
      const avant = brut.slice(0,pos).replace(/[^0-9]/g,'').length;
      el.value = net;
      try{ el.setSelectionRange(avant, avant); }catch(_){}
    }
    if(onInput) onInput(net);
    maj();
  });
  maj();
  return h('div',null,
    h('div',{className:'fab-metrage-wrap'}, inp, h('span',{className:'fab-metrage-unite'},'m')),
    lu, origine
  );
}

/* Compteur de la machine lu sur l'automate, ramené à l'échelle des relevés
   conducteurs (app/services/compteur_machine.py). Null sans automate. */
function compteurMachineLu(){
  const d = S.releveMachine;
  return (d && d.compteur_machine && d.compteur_machine.valeur!=null) ? d.compteur_machine : null;
}

/* Relevés qu'une saisie porte et que son conducteur peut corriger.
   Même découpage que le serveur (_champs_metrage_permis) : début au 01, fin
   au 89, les deux au 90, le compteur ailleurs. On corrige, on n'ajoute pas :
   un relevé vide ne se propose pas. */
/* Dernier relevé de la machine du poste, rechargé à chaque ouverture d'un
   formulaire de compteur. Le plafond se calcule à l'heure où l'on valide —
   le formulaire peut rester ouvert longtemps. Même règle que le serveur
   (_plafond_au), qui reste seul juge : sans ce relevé, l'écran laisse passer
   et c'est lui qui refuse. */
function chargerDernierReleve(){
  const cle = String(S.adminMachineId||'poste')+'|'+Date.now();
  S.releveMachinePour = cle;
  S.releveMachine = null;
  const q = S.adminMachineId ? '?machine_id='+encodeURIComponent(S.adminMachineId) : '';
  apiFetch('/api/fabrication/dernier-releve'+q).then(d=>{
    if(S.releveMachinePour !== cle) return;
    S.releveMachine = d;
    fabRenderPreserveUi();
  }).catch(()=>{});
}

function plafondCompteur(){
  const d = S.releveMachine;
  if(!d || d.precedent==null || !d.date_operation || !d.vitesse_max) return null;
  const minutes = Math.max(finMinutesEntre(d.date_operation, nowIsoLocal()) || 0, 30);
  return {plafond: d.precedent + d.vitesse_max*minutes, precedent: d.precedent,
          minutes, vitesse_max: d.vitesse_max};
}

/* Fenêtre « compteur impossible » : mêmes lignes que la confirmation, sans
   le bouton qui passe outre. */
function refuserAuDelaPlafond(m, pl){
  S.confirmCompteur = {bloquant:true, titre:'Compteur impossible', lignes:[
    ['Relevé précédent de la machine', Math.round(pl.precedent).toLocaleString('fr-FR')+' m'],
    ['Compteur saisi', Math.round(m).toLocaleString('fr-FR')+' m'],
    ['Écart', Math.round(m - pl.precedent).toLocaleString('fr-FR')+' m', true],
    ['Au plus, à '+Math.round(pl.vitesse_max)+' m/min en '+finDureeTxt(Math.round(pl.minutes)),
     Math.round(pl.plafond).toLocaleString('fr-FR')+' m'],
  ]};
  render();
}

function relevesCorrigeables(s){
  if(!s || Number(s.est_annule||0)) return [];
  const code = String(s.operation_code||'').trim();
  const deb = s.metrage_total_debut ?? s.metrage_prevu;
  const fin = s.metrage_total_fin   ?? s.metrage_reel;
  const out = [];
  if((code==='01'||code==='90') && deb!=null) out.push({champ:'debut', label:'Compteur au début', valeur:parseFloat(deb)});
  if((code==='89'||code==='90') && fin!=null) out.push({champ:'fin', label:'Compteur à la fin', valeur:parseFloat(fin)});
  if(!['01','89','90'].includes(code) && s.metrage_compteur!=null)
    out.push({champ:'compteur', label:'Compteur relevé', valeur:parseFloat(s.metrage_compteur)});
  return out;
}

function ouvrirCorrectionMetrage(s){
  const champs = relevesCorrigeables(s);
  if(!champs.length) return;
  const valeurs = {};
  champs.forEach(c=>{ valeurs[c.champ] = String(Math.round(c.valeur)); });
  set({metrageCorr:{saisie:s, champs, valeurs, busy:false, focusPose:false}});
}

function renderMetrageCorrModal(){
  const mc = S.metrageCorr;
  const s = mc.saisie;
  const code = String(s.operation_code||'').trim();
  const op = OPS[code]||{};
  const fermer = ()=>set({metrageCorr:null});
  const blocs = mc.champs.map(c=>h('div',{className:'fab-field'},
    h('label',{for:'metrage-corr-'+c.champ}, c.label),
    h('div',{className:'fab-field-hint'},
      'Saisi : '+Math.round(c.valeur).toLocaleString('fr-FR')+' m.'),
    champCompteur({id:'metrage-corr-'+c.champ, valeur:mc.valeurs[c.champ],
      reference:c.valeur, libelleRef:'par rapport à la saisie',
      onInput:v=>{ mc.valeurs[c.champ] = v; }})
  ));
  // Focus posé une seule fois : ensuite c'est _fabRestoreUiState qui le garde.
  if(!mc.focusPose){
    mc.focusPose = true;
    setTimeout(()=>{
      const el = document.getElementById('metrage-corr-'+mc.champs[0].champ);
      if(el){ el.focus(); try{ el.select(); }catch(_){} }
    },50);
  }
  return h('div',{className:'fab-modal-overlay',onClick:(e)=>{if(e.target===e.currentTarget && !mc.busy) fermer();}},
    h('div',{className:'fab-modal'},
      h('div',{className:'fab-modal-title'}, svgIcon('edit',18),
        ' Corriger le métrage — '+code+' '+(op.label||s.operation||'')),
      h('div',{className:'fab-modal-sub'},
        'Saisie de '+fmtTime(s.date_operation)+(s.no_dossier?' · dossier '+s.no_dossier:'')
        +'. La valeur doit rester entre le relevé précédent et le suivant sur la machine. '
        +'La correction est signalée dans MyProd.'),
      ...blocs,
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-muted', disabled:!!mc.busy, onClick:fermer},'Annuler'),
        h('button',{className:'fab-btn fab-btn-primary', disabled:!!mc.busy, onClick:enregistrerCorrectionMetrage},
          svgIcon('check',15),' Enregistrer')
      )
    )
  );
}

async function enregistrerCorrectionMetrage(){
  const mc = S.metrageCorr;
  if(!mc || mc.busy) return;
  const s = mc.saisie;
  const code = String(s.operation_code||'').trim();
  const changes = mc.champs.filter(c=>String(mc.valeurs[c.champ]||'') !== String(Math.round(c.valeur)));
  if(!changes.length){ set({metrageCorr:null}); return; }
  if(changes.some(c=>!String(mc.valeurs[c.champ]||'').trim())){
    showToast('Métrage manquant — saisissez le compteur relevé.','danger');
    return;
  }
  fabPauseAutoRefresh(10000);
  mc.busy = true; render();
  try{
    for(const c of changes){
      const v = parseInt(mc.valeurs[c.champ],10);
      if(code==='03'){
        // Fin de calage : sa route réécrit aussi la mention de la ligne de calage.
        await apiFetch('/api/fabrication/saisie/'+s.id+'/compteur-fin-calage',{
          method:'PUT', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({metrage_compteur:v}),
        });
      }else{
        await apiFetch('/api/fabrication/saisie/'+s.id+'/metrage',{
          method:'PUT', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({champ:c.champ, valeur:v}),
        });
      }
    }
    await loadSession({noRender:true, silent:true});
    S.metrageCorr = null;
    showToast('Métrage corrigé.');
  }catch(e){
    mc.busy = false;
    showToast(e.message,'danger');
  }
}

function renderCommentModal(){
  // Deux usages pour une seule modale : le commentaire libre qu'un opérateur
  // ajoute quand il veut, et l'explication demandée quand un seuil d'arrêt a
  // été franchi sans qu'un mot ait été écrit. Dans le second cas la saisie est
  // déjà enregistrée : on demande, on ne bloque pas.
  const seuil = S.explicationSeuil || null;
  let submitBtn;

  const ta = h('textarea',{
    placeholder: seuil ? 'En deux mots…' : 'Votre commentaire…',
    rows: seuil ? '4' : '3',
  });
  ta.value = S.commentText||'';
  const syncSubmit = ()=>{
    if(submitBtn && seuil) submitBtn.disabled = !((ta.value||'').trim());
  };
  ta.addEventListener('input',e=>{ S.commentText=e.target.value; syncSubmit(); });
  setTimeout(()=>ta.focus(),50);

  const fermer = ()=>set({showCommentModal:false, explicationSeuil:null});

  submitBtn = h('button',{className:'fab-btn fab-btn-primary',
    disabled: !!seuil && !((S.commentText||'').trim()),
    onClick:saveComment},
    svgIcon('check',15),' Enregistrer');

  return h('div',{className:'fab-modal-overlay',onClick:(e)=>{if(e.target===e.currentTarget && !seuil) fermer();}},
    h('div',{className:'fab-modal'},
      h('div',{className:'fab-modal-title'},
        svgIcon('message-square',18),
        seuil ? (seuil.regle==='journee_courte' ? ' Motif du départ' : " Que s'est-il passé ?") : ' Commenter la saisie'),
      h('div',{className:'fab-modal-sub'},
        seuil ? (seuil.message||'') : 'Ce commentaire sera visible dans la fiche de production MyProd.'),
      h('div',{className:'fab-field'},
        seuil ? null : h('label',null,'Commentaire'),
        ta
      ),
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',
          onClick:fermer}, seuil ? 'Plus tard' : 'Annuler'),
        submitBtn
      )
    )
  );
}

function renderTracaCommentModal(){
  const ta = h('textarea',{placeholder:'Note libre sur cette bobine (anomalie, remise en stock…)',rows:'3'});
  ta.value = S.tracaCommentText||'';
  ta.addEventListener('input',e=>{ S.tracaCommentText=e.target.value; });
  setTimeout(()=>ta.focus(),50);

  const m = Array.isArray(S.tracaMatieres) ? S.tracaMatieres.find(x=>x.id===S.tracaCommentId) : null;
  const code = m ? (m.code_barre||'') : '';

  return h('div',{className:'fab-modal-overlay',onClick:(e)=>{if(e.target===e.currentTarget)set({showTracaCommentModal:false});}},
    h('div',{className:'fab-modal'},
      h('div',{className:'fab-modal-title'},svgIcon('message-square',18),' Commenter la bobine'),
      h('div',{className:'fab-modal-sub'},
        code ? ('Bobine '+code+' — note libre visible sur la traçabilité matières.')
             : 'Note libre visible sur la traçabilité matières.'
      ),
      h('div',{className:'fab-field'},
        h('label',null,'Commentaire'),
        ta
      ),
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',
          onClick:()=>set({showTracaCommentModal:false})},'Annuler'),
        h('button',{className:'fab-btn fab-btn-primary',
          onClick:saveTracaComment},
          svgIcon('check',15),' Enregistrer')
      )
    )
  );
}

/* ── Mobile topbar ───────────────────────────────────────────── */
function renderTopbar(){
  return h('div',{className:'mobile-topbar fab-topbar'},
    h('button',{type:'button',className:'mobile-menu-btn',onClick:()=>{
      S.sidebarOpen=!S.sidebarOpen;
      document.body.classList.toggle('sb-open',S.sidebarOpen);
      render();
    },'aria-label':'Menu'},icon('menu',20)),
    h('div',null,
      h('div',{className:'mobile-topbar-title'},'Saisie Prod')
    ),
    h('button',{type:'button',className:'mobile-home-btn',onClick:()=>{window.location.href='/';},'aria-label':'Accueil'},icon('home',20))
  );
}

/* ── Loading overlay ─────────────────────────────────────────── */
function renderLoading(){
  return h('div',{className:'fab-loading'},
    h('div',{className:'fab-spinner'}),
    'Enregistrement…'
  );
}

/* ── Repiquage : data + actions ─────────────────────────────── */
async function loadRepiquageDossiers(){
  const mid = (S.user && S.user.machine_id) || S.adminMachineId;
  // Endpoint dédié : renvoie les dossiers enrichis de leurs cumuls (cartons + étiq)
  // côté Repiquage. Si machine_id non fourni, le backend choisit Repiquage par défaut.
  const url = mid
    ? '/api/fabrication/repiquage/dossiers?machine_id='+mid
    : '/api/fabrication/repiquage/dossiers';
  try{
    const data = await apiFetch(url);
    S.repiquageDossiers = (data && data.dossiers) ? data.dossiers : [];
  }catch(e){
    S.repiquageDossiers = [];
  }
  S.repiquageDossiersLoaded = true;
}

async function loadRepiquageHistorique(no_dossier){
  if(!no_dossier){
    S.repiquageHistorique = [];
    return;
  }
  S.repiquageHistoriqueLoading = true;
  try{
    const url = '/api/fabrication/repiquage/historique?no_dossier='+encodeURIComponent(no_dossier);
    const data = await apiFetch(url);
    S.repiquageHistorique = (data && data.saisies) ? data.saisies : [];
  }catch(e){
    S.repiquageHistorique = [];
    showToast(e?.message||'Erreur chargement historique','danger');
  }finally{
    S.repiquageHistoriqueLoading = false;
  }
}

async function deleteRepiquageHistoriqueSaisie(saisieId){
  if(!saisieId) return;
  if(!confirm('Supprimer cette saisie ?')) return;
  set({loading:true});
  try{
    await apiFetch('/api/fabrication/saisie/'+saisieId+'/repiquage', {method:'DELETE'});
    if(S.repiquageDossierActif){
      await loadRepiquageHistorique(S.repiquageDossierActif);
      await loadRepiquageEtat(S.repiquageDossierActif);
    }
    showToast('Saisie supprimée', 'success');
  }catch(e){
    showToast(e?.message||'Erreur','danger');
  }finally{
    set({loading:false});
  }
}

function openRepiquageEditModal(row){
  if(!row) return;
  set({
    showRepiquageEditModal: true,
    repiquageEditSaisie: row,
    repiquageEditCartons: String(Number(row.nb_cartons)||0),
    repiquageEditEtiq: String(Number(row.quantite_traitee)||0),
    repiquageEditCommentaire: row.commentaire||'',
  });
}

async function saveRepiquageEditSaisie(){
  const row = S.repiquageEditSaisie;
  if(!row || !row.id) return;
  const cartons = Number(String(S.repiquageEditCartons||'').replace(',', '.'));
  const etiq = Number(String(S.repiquageEditEtiq||'').replace(',', '.'));
  if(!Number.isFinite(cartons) || cartons < 0){ showToast('Nombre de cartons invalide','danger'); return; }
  if(!Number.isFinite(etiq) || etiq < 0){ showToast('Nombre d\'étiquettes invalide','danger'); return; }
  set({loading:true});
  try{
    await apiFetch('/api/fabrication/saisie/'+row.id+'/repiquage', {
      method:'PATCH',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({
        qte_etiquettes: etiq,
        nb_cartons: cartons,
        commentaire: S.repiquageEditCommentaire||'',
      }),
    });
    if(S.repiquageDossierActif){
      await loadRepiquageHistorique(S.repiquageDossierActif);
      await loadRepiquageEtat(S.repiquageDossierActif);
    }
    showToast('Saisie modifiée','success');
    Object.assign(S, {
      showRepiquageEditModal:false, repiquageEditSaisie:null,
      repiquageEditCartons:'', repiquageEditEtiq:'', repiquageEditCommentaire:'',
      loading:false,
    });
    render();
  }catch(e){
    showToast(e?.message||'Erreur','danger');
    set({loading:false});
  }
}

function renderRepiquageEditModal(){
  const row = S.repiquageEditSaisie || {};

  const inpCartons = h('input',{type:'number',min:'0',step:'1',
    style:{width:'100%',padding:'10px 12px',border:'1px solid var(--border)',borderRadius:'8px',background:'var(--bg)',color:'var(--text)',fontFamily:'inherit',fontSize:'14px',boxSizing:'border-box'}});
  inpCartons.value = S.repiquageEditCartons||'';
  inpCartons.addEventListener('input',e=>{ S.repiquageEditCartons = e.target.value; });

  const inpEtiq = h('input',{type:'number',min:'0',step:'1',
    style:{width:'100%',padding:'10px 12px',border:'1px solid var(--border)',borderRadius:'8px',background:'var(--bg)',color:'var(--text)',fontFamily:'inherit',fontSize:'14px',boxSizing:'border-box'}});
  inpEtiq.value = S.repiquageEditEtiq||'';
  inpEtiq.addEventListener('input',e=>{ S.repiquageEditEtiq = e.target.value; });

  const ta = h('textarea',{placeholder:'Commentaire (facultatif)',rows:'3',
    style:{width:'100%',padding:'10px 12px',border:'1px solid var(--border)',borderRadius:'8px',background:'var(--bg)',color:'var(--text)',fontFamily:'inherit',fontSize:'13px',resize:'vertical',boxSizing:'border-box'}});
  ta.value = S.repiquageEditCommentaire||'';
  ta.addEventListener('input',e=>{ S.repiquageEditCommentaire = e.target.value; });

  setTimeout(()=>inpCartons.focus(),50);

  const opNom = row.operateur||'—';
  const dateStr = String(row.date_operation||'').replace('T',' ').slice(0,16);

  return h('div',{className:'fab-modal-overlay',onClick:(e)=>{if(e.target===e.currentTarget)set({showRepiquageEditModal:false});}},
    h('div',{className:'fab-modal',style:{maxWidth:'460px'}},
      h('div',{className:'fab-modal-title'},svgIcon('edit',18),' Modifier la saisie'),
      h('div',{className:'fab-modal-sub'},
        'Opérateur : '+opNom+' — '+dateStr
      ),
      h('div',{className:'fab-field'},
        h('label',null,'Cartons'),
        inpCartons
      ),
      h('div',{className:'fab-field'},
        h('label',null,'Étiquettes'),
        inpEtiq
      ),
      h('div',{className:'fab-field'},
        h('label',null,'Commentaire'),
        ta
      ),
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',
          onClick:()=>set({showRepiquageEditModal:false})},'Annuler'),
        h('button',{className:'fab-btn fab-btn-primary',
          onClick:saveRepiquageEditSaisie},
          svgIcon('check',15),' Enregistrer')
      )
    )
  );
}

async function loadRepiquageDiscussion(no_dossier){
  if(!no_dossier){
    S.repiquageDiscussion = [];
    return;
  }
  S.repiquageDiscussionLoading = true;
  try{
    const url = '/api/fabrication/repiquage/discussion?no_dossier='+encodeURIComponent(no_dossier);
    const data = await apiFetch(url);
    S.repiquageDiscussion = (data && data.messages) ? data.messages : [];
  }catch(e){
    S.repiquageDiscussion = [];
    showToast(e?.message||'Erreur chargement discussion','danger');
  }finally{
    S.repiquageDiscussionLoading = false;
  }
}

async function postRepiquageDiscussion(){
  if(!S.repiquageDossierActif) return;
  const message = (S.repiquageDiscussionDraft||'').trim();
  if(!message){
    showToast('Saisissez un message','danger');
    return;
  }
  set({loading:true});
  try{
    await apiFetch('/api/fabrication/repiquage/discussion', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({
        no_dossier: S.repiquageDossierActif,
        type: S.repiquageDiscussionType,
        message,
      }),
    });
    S.repiquageDiscussionDraft = '';
    await loadRepiquageDiscussion(S.repiquageDossierActif);
    showToast('Message ajouté', 'success');
  }catch(e){
    showToast(e?.message||'Erreur','danger');
  }finally{
    set({loading:false});
  }
}

async function deleteRepiquageDiscussion(msgId){
  if(!msgId) return;
  if(!confirm('Supprimer ce message ?')) return;
  set({loading:true});
  try{
    await apiFetch('/api/fabrication/repiquage/discussion/'+msgId, {method:'DELETE'});
    if(S.repiquageDossierActif){
      await loadRepiquageDiscussion(S.repiquageDossierActif);
    }
    showToast('Message supprimé', 'success');
  }catch(e){
    showToast(e?.message||'Erreur','danger');
  }finally{
    set({loading:false});
  }
}

function repiquageSwitchDossierTab(tab){
  set({repiquageDossierTab: tab});
  if(tab === 'historique' && S.repiquageDossierActif){
    loadRepiquageHistorique(S.repiquageDossierActif).then(()=>render());
  }
  if(tab === 'discussion' && S.repiquageDossierActif){
    loadRepiquageDiscussion(S.repiquageDossierActif).then(()=>render());
  }
}

async function loadRepiquageEtat(no_dossier){
  if(!no_dossier){
    S.repiquageEtat = null;
    return;
  }
  S.repiquageEtatLoading = true;
  try{
    const url = '/api/fabrication/repiquage/carton-courant?no_dossier='+encodeURIComponent(no_dossier);
    const data = await apiFetch(url);
    S.repiquageEtat = data || null;
  }catch(e){
    S.repiquageEtat = null;
    showToast(e?.message||'Erreur chargement état repiquage','danger');
  }finally{
    S.repiquageEtatLoading = false;
  }
}

// ── Sortie de stock — Têtes d'impression (catégorie "autre") ──────────
function _repTeteIsImpression(m){
  if(!m) return false;
  if(String(m.categorie||'').trim().toLowerCase() !== 'autre') return false;
  if(m.actif === 0) return false;
  const ss = String(m.sous_section||'').toLowerCase()
    .replace(/[éèêë]/g,'e').replace(/[àâä]/g,'a').replace(/[îï]/g,'i').replace(/[ôö]/g,'o');
  return ss.includes('tete') || ss.includes('impression') || ss.includes('head');
}

async function loadRepiquageTetes(){
  S.repiquageTetesLoading = true;
  try{
    const data = await apiFetch('/api/stock/matieres');
    const list = Array.isArray(data) ? data : [];
    S.repiquageTetesList = list.filter(_repTeteIsImpression);
  }catch(e){
    S.repiquageTetesList = [];
    showToast(e?.message||'Erreur chargement têtes d’impression','danger');
  }finally{
    S.repiquageTetesLoading = false;
  }
}

function openRepiquageTeteSortie(){
  set({
    repiquageTeteSortieOpen: true,
    repiquageTeteSortieId: null,
    repiquageTeteSortieQty: '1',
    repiquageTeteSortieNote: '',
    repiquageTeteSortieBusy: false,
  });
  loadRepiquageTetes().then(()=>{
    // Si une seule tête disponible, pré-sélection
    const lst = S.repiquageTetesList || [];
    if(lst.length === 1){ S.repiquageTeteSortieId = lst[0].id; }
    render();
  });
}

function closeRepiquageTeteSortie(){
  set({repiquageTeteSortieOpen:false, repiquageTeteSortieBusy:false});
}

async function submitRepiquageTeteSortie(){
  if(S.repiquageTeteSortieBusy) return;
  const id = S.repiquageTeteSortieId;
  const qty = parseFloat(String(S.repiquageTeteSortieQty||'').replace(',', '.'));
  if(!id){ showToast('Sélectionnez une tête d’impression','danger'); return; }
  if(!Number.isFinite(qty) || qty <= 0){ showToast('Quantité invalide','danger'); return; }
  const mat = (S.repiquageTetesList||[]).find(m => m.id === id);
  const stockActuel = mat ? (parseFloat(mat.quantite)||0) : 0;
  if(qty > stockActuel){
    showToast('Stock insuffisant — actuel : '+stockActuel+' u.','danger');
    return;
  }
  const noteParts = [];
  if(S.repiquageDossierActif) noteParts.push('Repiquage · '+S.repiquageDossierActif);
  const extra = String(S.repiquageTeteSortieNote||'').trim();
  if(extra) noteParts.push(extra);
  set({repiquageTeteSortieBusy:true});
  try{
    await apiFetch('/api/stock/matieres/mouvement', {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({
        matiere_id: id,
        type_mouvement: 'sortie',
        quantite: qty,
        note: noteParts.join(' — ') || null,
        emplacement_source: null,
      }),
    });
    showToast('Sortie enregistrée : '+qty+' u.', 'success');
    set({repiquageTeteSortieOpen:false, repiquageTeteSortieBusy:false});
    // Rafraîchit le stock disponible en arrière-plan
    loadRepiquageTetes();
  }catch(e){
    showToast(e?.message||'Erreur sortie de stock','danger');
    set({repiquageTeteSortieBusy:false});
  }
}

function openRepiquageGrid(){
  set({repiquageView:'grid', repiquageDossierActif:null, repiquageEtat:null});
  if(!S.repiquageDossiersLoaded){
    loadRepiquageDossiers().then(()=>render());
  }
}

function openRepiquageDossier(no_dossier){
  set({repiquageView:'dossier', repiquageDossierActif:no_dossier, repiquageDossierTab:'saisie'});
  loadRepiquageEtat(no_dossier).then(()=>render());
}

function closeRepiquageDossier(){
  set({repiquageView:'grid', repiquageDossierActif:null, repiquageEtat:null,
       repiquageAttentionOpen:false, repiquageEditParamOpen:false});
}

// Compat ancien footer : si on clique "Saisir production" → on amène à la grille
function openRepiquageModal(_editSaisie){
  openRepiquageGrid();
}

async function repiquagePlusUnCarton(){
  const e = S.repiquageEtat;
  if(!e || !S.repiquageDossierActif) return;
  if(!e.etiquettes_par_carton){
    showToast('Paramétrage manquant — saisissez d’abord les étiquettes par carton','danger');
    set({repiquageEditParamOpen:true, repiquageEditParamValue:''});
    return;
  }
  if((e.nb_etiquettes_courant||0) > 0){
    set({repiquageAttentionOpen:true});
  } else {
    await _repiquageAjouterCartonsComplets(1);
  }
}

async function _repiquageAjouterCartonsComplets(nb){
  if(!S.repiquageDossierActif) return;
  set({loading:true});
  try{
    const body = {no_dossier:S.repiquageDossierActif, nb};
    if(S.adminMachineId) body.machine_id = S.adminMachineId;
    await apiFetch('/api/fabrication/repiquage/ajouter-cartons-complets', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(body),
    });
    await loadRepiquageEtat(S.repiquageDossierActif);
    showToast('+ '+nb+' carton'+(nb>1?'s':''), 'success');
  }catch(e){
    showToast(e?.message||'Erreur','danger');
  }finally{
    set({loading:false});
  }
}

async function repiquageAjouterNCartons(n){
  if(!S.repiquageDossierActif) return;
  if(!n || n <= 0) return;
  if(!S.repiquageEtat?.etiquettes_par_carton){
    showToast('Paramétrage manquant — saisissez d\u2019abord les étiquettes par carton','danger');
    set({repiquageEditParamOpen:true, repiquageEditParamValue:''});
    return;
  }
  await _repiquageAjouterCartonsComplets(Math.floor(n));
  S.repiquageAddCartonsValue = '';
}

async function repiquageRetirerCarton(){
  if(!S.repiquageDossierActif) return;
  if(!S.repiquageEtat?.etiquettes_par_carton){
    showToast('Paramétrage manquant','danger');
    return;
  }
  const jourCartons = S.repiquageEtat?.jour?.nb_cartons || 0;
  if(jourCartons <= 0){
    showToast('Aucun carton à retirer aujourd\u2019hui','danger');
    return;
  }
  if(!confirm('Retirer 1 carton ?')) return;
  set({loading:true});
  try{
    const body = {no_dossier:S.repiquageDossierActif};
    if(S.adminMachineId) body.machine_id = S.adminMachineId;
    await apiFetch('/api/fabrication/repiquage/retirer-carton-complet', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(body),
    });
    await loadRepiquageEtat(S.repiquageDossierActif);
    showToast('-1 carton', 'success');
  }catch(e){
    showToast(e?.message||'Erreur','danger');
  }finally{
    set({loading:false});
  }
}

function repiquageOpenAdjust(scope){
  const e = S.repiquageEtat;
  if(!e) return;
  // Date par défaut = aujourd'hui (YYYY-MM-DD)
  const todayIso = new Date().toISOString().slice(0,10);
  // Mode par défaut = 'delta' (ajouter/retirer) — input vide, l'admin tape +N ou -N
  set({
    repiquageAdjustOpen: true,
    repiquageAdjustScope: scope,
    repiquageAdjustMode: 'delta',
    repiquageAdjustValue: '',
    repiquageAdjustDate: todayIso,
  });
}

async function repiquageSubmitAdjust(){
  if(!S.repiquageDossierActif) return;
  const e = S.repiquageEtat || {};
  const scope = S.repiquageAdjustScope || 'jour';
  const cur = scope === 'jour' ? (e.jour?.nb_cartons||0) : (e.cumul?.nb_cartons||0);
  const mode = S.repiquageAdjustMode || 'delta';
  const raw = (S.repiquageAdjustValue||'').toString().trim();
  // En mode delta on accepte le signe (+/-) ; en mode cible on refuse le négatif
  const n = parseInt(raw, 10);
  if(!Number.isFinite(n)){
    showToast('Valeur invalide','danger');
    return;
  }
  let cible;
  if(mode === 'delta'){
    if(n === 0){
      showToast('Delta nul — rien à ajuster','info');
      return;
    }
    cible = cur + n;
    if(cible < 0){
      showToast('Impossible : le résultat serait négatif ('+cible+' cartons)','danger');
      return;
    }
  } else {
    if(n < 0){
      showToast('La valeur cible doit être >= 0','danger');
      return;
    }
    cible = n;
  }
  set({loading:true});
  try{
    const body = {
      no_dossier: S.repiquageDossierActif,
      scope: S.repiquageAdjustScope,
      nb_cartons_cible: cible,
    };
    if(S.adminMachineId) body.machine_id = S.adminMachineId;
    if(S.repiquageAdjustScope === 'cumul' && S.repiquageAdjustDate){
      body.date_operation = S.repiquageAdjustDate;
    }
    await apiFetch('/api/fabrication/repiquage/ajuster-compteur', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(body),
    });
    set({repiquageAdjustOpen:false});
    await loadRepiquageEtat(S.repiquageDossierActif);
    if(S.repiquageDossierTab === 'historique'){
      await loadRepiquageHistorique(S.repiquageDossierActif);
    }
    let msg;
    if(mode === 'delta'){
      const abs = Math.abs(n);
      msg = (n>0 ? '+' : '−') + abs + ' carton' + (abs>1?'s':'');
    } else {
      msg = 'Compteur ajusté (' + cible + ' carton' + (cible>1?'s':'') + ')';
    }
    showToast(msg, 'success');
  }catch(e){
    showToast(e?.message||'Erreur','danger');
  }finally{
    set({loading:false});
  }
}

async function repiquageFermerCarton(){
  if(!S.repiquageDossierActif) return;
  if(!S.repiquageEtat?.etiquettes_par_carton){
    showToast('Paramétrage manquant','danger');
    return;
  }
  set({loading:true});
  try{
    const body = {no_dossier:S.repiquageDossierActif};
    if(S.adminMachineId) body.machine_id = S.adminMachineId;
    await apiFetch('/api/fabrication/repiquage/fermer-carton-courant', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(body),
    });
    set({repiquageAttentionOpen:false});
    await loadRepiquageEtat(S.repiquageDossierActif);
    showToast('Carton fermé', 'success');
  }catch(e){
    showToast(e?.message||'Erreur','danger');
  }finally{
    set({loading:false});
  }
}

async function repiquageContinuerQuandMeme(){
  set({repiquageAttentionOpen:false});
  await _repiquageAjouterCartonsComplets(1);
}

async function repiquageIncrementerCourant(delta){
  if(!S.repiquageDossierActif) return;
  if(!delta || delta <= 0) return;
  set({loading:true});
  try{
    const body = {no_dossier:S.repiquageDossierActif, delta:Math.floor(delta)};
    if(S.adminMachineId) body.machine_id = S.adminMachineId;
    await apiFetch('/api/fabrication/repiquage/incrementer-carton-courant', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(body),
    });
    S.repiquageAddEtiqValue = '';
    await loadRepiquageEtat(S.repiquageDossierActif);
  }catch(e){
    showToast(e?.message||'Erreur','danger');
  }finally{
    set({loading:false});
  }
}

function repiquageOpenEditParam(){
  const cur = S.repiquageEtat?.etiquettes_par_carton;
  set({
    repiquageEditParamOpen:true,
    repiquageEditParamValue: cur != null ? String(cur) : '',
  });
}

async function repiquageSubmitEditParam(){
  if(!S.repiquageDossierActif) return;
  const raw = (S.repiquageEditParamValue||'').toString().trim();
  let value = null;
  if(raw){
    const n = parseInt(raw, 10);
    if(!Number.isFinite(n) || n <= 0){
      showToast('Valeur invalide (entier > 0)','danger');
      return;
    }
    value = n;
  }
  // Recharge les dossiers AVANT le find : evite le cache obsolete (2e dossier
  // ajoute apres le chargement, etc.)
  set({loading:true});
  try{
    await loadRepiquageDossiers();
    let dos = (S.repiquageDossiers||[]).find(d => d.reference === S.repiquageDossierActif);
    let mid = (dos && dos.machine_id) || (S.user && S.user.machine_id) || S.adminMachineId;
    if(!mid){
      showToast('Machine introuvable','danger');
      return;
    }
    if(!dos || !dos.id){
      showToast('Dossier introuvable dans le planning','danger');
      return;
    }
    const r = await apiFetch('/api/planning/machines/'+mid+'/entries/'+dos.id+'/etiquettes-par-carton', {
      method:'PATCH', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({etiquettes_par_carton: value}),
    });
    if(!r || r.success !== true){
      throw new Error('Réponse inattendue du serveur');
    }
    set({repiquageEditParamOpen:false});
    await loadRepiquageDossiers();
    await loadRepiquageEtat(S.repiquageDossierActif);
    showToast('Paramétrage enregistré', 'success');
  }catch(e){
    showToast(e?.message||'Erreur lors de l\u2019enregistrement','danger');
  }finally{
    set({loading:false});
  }
}

/* ── Repiquage : vue principale (routeur grid / dossier) ────── */
function renderRepiquageMain(){
  if(S.repiquageView === 'dossier' && S.repiquageDossierActif){
    if(S.repiquageDossierTab === 'historique') return renderRepiquageHistoriqueView();
    if(S.repiquageDossierTab === 'discussion') return renderRepiquageDiscussionView();
    return renderRepiquageDossierView();
  }
  return renderRepiquageGrid();
}

function renderRepiquageGrid(){
  const dossiers = S.repiquageDossiers || [];
  const isAdminUserMain = S.user && ((S.user.role==='superadmin'||S.user.role==='administration'||S.user.role==='administration_ventes'||S.user.role==='administration_technique'||S.user.role==='direction'));
  const hasMachine = !!(S.user && S.user.machine_id) || !!(isAdminUserMain && S.adminMachineId);

  let alert = null;
  if(S.operateur && !hasMachine && !isAdminUserMain){
    alert = h('div',{className:'fab-alert fab-alert-warn'},
      svgIcon('alert',14),
      'Aucune machine liée à votre compte — contactez un administrateur'
    );
  }

  const fmtNum = n => Number(n||0).toLocaleString('fr-FR');
  // La production d'origine du dossier (choisie au planning) : d'où viennent
  // les étiquettes à repiquer, et si leur impression est finie.
  const repSourceLigne = src => {
    if (!src) return null;
    const fini = src.statut === 'termine';
    const fin = (src.fin_reelle || src.planned_end || '').slice(0,10).split('-').reverse().join('/');
    const txt = 'Issu de ' + (src.reference || '—') + (src.machine ? ' · ' + src.machine : '')
      + (fini ? ' · imprimé' + (fin ? ' le ' + fin : '') : (src.statut === 'en_cours' ? ' · impression en cours' : ' · impression à faire'));
    return h('div',{style:{fontSize:'11px',fontWeight:'700',color: fini ? 'var(--success)' : 'var(--warn)',
      overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}, txt);
  };

  const cards = dossiers.length
    ? dossiers.map(d => {
        const ref = d.reference || '—';
        const client = (d.client||'').trim();
        const desc = (d.description||'').trim();
        const epc = d.etiquettes_par_carton;
        const cumCartons = Number(d.nb_cartons_cumul||0);
        const cumEtiq = Number(d.qte_etiq_cumul||0);
        return h('div', {
          style:{
            background:'var(--card)', border:'1.5px solid var(--border)', borderRadius:'12px',
            padding:'18px 18px 16px', cursor:'pointer', transition:'all .15s',
            display:'flex', flexDirection:'column', gap:'8px', minHeight:'160px',
          },
          onMouseEnter:(e)=>{ e.currentTarget.style.borderColor='var(--accent)'; e.currentTarget.style.transform='translateY(-2px)'; },
          onMouseLeave:(e)=>{ e.currentTarget.style.borderColor='var(--border)'; e.currentTarget.style.transform=''; },
          onClick:()=>openRepiquageDossier(ref),
        },
          h('div',{style:{fontSize:'15px',fontWeight:'800',color:'var(--accent)'}}, ref),
          client ? h('div',{style:{fontSize:'13px',fontWeight:'700',color:'var(--text)',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}, client) : null,
          desc ? h('div',{style:{fontSize:'11px',color:'var(--muted)',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}, desc) : null,
          repSourceLigne(d.repiquage_source),
          // Cumul affiché (cartons + étiquettes) - séparateur visuel
          h('div',{style:{
            marginTop:'auto', padding:'8px 10px',
            background:'var(--accent-bg)', borderRadius:'8px',
            display:'flex', flexDirection:'column', gap:'2px',
          }},
            h('div',{style:{fontSize:'9px',color:'var(--muted)',textTransform:'uppercase',letterSpacing:'.4px',fontWeight:'700'}},
              'Cumul produit'),
            h('div',{style:{fontSize:'13px',fontWeight:'800',color:'var(--accent)'}},
              fmtNum(cumCartons)+' carton'+(cumCartons>1?'s':'')+' · '+fmtNum(cumEtiq)+' étiq.')
          ),
          h('div',{style:{fontSize:'10px',color:'var(--muted)',display:'flex',alignItems:'center',gap:'6px'}},
            svgIcon(epc?'check':'alert',11),
            epc ? fmtNum(epc)+' étiq./carton' : 'Paramétrage manquant'
          ),
        );
      })
    : [];

  return h('div',{className:'fab-main'},
    h('div',{className:'fab-main-head'},
      h('span',{className:'fab-main-title'}, 'Saisie production — Repiquage'),
      h('span',{className:'fab-etat-badge '+etatClass(S.etat)}, etatLabel(S.etat)),
      h('span',{className:'fab-main-sub'},
        dossiers.length+' dossier'+(dossiers.length!==1?'s':'')+' au planning'
      )
    ),
    alert,
    h('div',{style:{flex:'1',overflowY:'auto',padding:'18px 22px'}},
      dossiers.length
        ? h('div',{style:{
            display:'grid',
            gridTemplateColumns:'repeat(auto-fill, minmax(240px, 1fr))',
            gap:'14px',
          }}, ...cards)
        : h('div',{className:'fab-empty'},
            h('div',{className:'fab-empty-icon'},svgIcon('grid',32)),
            'Aucun dossier planifié sur la machine Repiquage'
          )
    )
  );
}

function renderRepiquageDossierView(){
  const e = S.repiquageEtat;
  const ref = S.repiquageDossierActif || '—';

  if(S.repiquageEtatLoading || !e){
    return h('div',{className:'fab-main'},
      h('div',{className:'fab-main-head'},
        h('button',{
          className:'fab-btn fab-btn-muted fab-btn-sm',
          onClick:closeRepiquageDossier,
          style:{marginRight:'12px'}
        }, svgIcon('arrow-left',14),' Retour'),
        h('span',{className:'fab-main-title'}, 'Dossier '+ref)
      ),
      h('div',{className:'fab-empty'},
        h('div',{className:'fab-spinner'}),
        'Chargement…'
      )
    );
  }

  const epc = e.etiquettes_par_carton;
  const courant = e.nb_etiquettes_courant || 0;
  const dossierInfo = e.dossier || {};
  const client = (dossierInfo.client||'').trim();
  const desc = (dossierInfo.description||'').trim();
  const fmtNum = n => Number(n||0).toLocaleString('fr-FR');

  const pctCourant = epc && epc > 0 ? Math.min(100, Math.round(courant * 100 / epc)) : 0;

  // Bandeau dossier + paramétrage (helper réutilisé par la vue historique)
  const headBanner = renderRepiquageHeadBanner(ref, dossierInfo, epc);

  // Bouton +1 carton géant (centre)
  const plusCartonBtn = h('button',{
    className:'rep-btn-plus-un',
    onClick:repiquagePlusUnCarton,
    style:{
      background:'var(--success)', color:'var(--bg)', border:'none',
      borderRadius:'16px', padding:'36px 24px', minHeight:'180px', width:'100%',
      maxWidth:'520px', fontFamily:'inherit', fontSize:'24px', fontWeight:'900',
      cursor:'pointer', letterSpacing:'.5px', textTransform:'uppercase',
      transition:'all .12s', display:'flex', flexDirection:'column',
      alignItems:'center', justifyContent:'center', gap:'8px',
    },
    onMouseDown:(e)=>{ e.currentTarget.style.transform='scale(.97)'; },
    onMouseUp:(e)=>{ e.currentTarget.style.transform=''; },
    onMouseLeave:(e)=>{ e.currentTarget.style.transform=''; },
  },
    h('span',{style:{fontSize:'42px',lineHeight:'1'}},'+1'),
    h('span',null,'CARTON COMPLET')
  );

  // Carton courant
  const cartonCourantBar = h('div',{className:'rep-carton-courant',style:{
    width:'100%', maxWidth:'520px', display:'flex', flexDirection:'column', gap:'8px',
  }},
    h('div',{style:{display:'flex',justifyContent:'space-between',alignItems:'baseline',gap:'12px'}},
      h('span',{style:{fontSize:'11px',color:'var(--muted)',fontWeight:'700',textTransform:'uppercase',letterSpacing:'.5px'}},
        'Carton en cours'),
      h('span',{style:{fontFamily:'monospace',fontWeight:'700',fontSize:'13px',color:'var(--text)'}},
        fmtNum(courant) + (epc ? ' / '+fmtNum(epc) : '') + ' étiq.'),
    ),
    h('div',{style:{height:'14px',background:'var(--border)',borderRadius:'7px',overflow:'hidden',position:'relative'}},
      h('div',{style:{
        height:'100%',
        width: (epc?pctCourant:0)+'%',
        background:'var(--accent)',
        transition:'width .25s',
      }})
    ),
  );

  // Input libre "+ N étiq" + bouton Ajouter
  const quickBtnStyle = {
    background:'var(--accent-bg)', color:'var(--accent)', border:'1px solid var(--accent)',
    borderRadius:'8px', padding:'10px 16px', fontFamily:'inherit', fontWeight:'700',
    fontSize:'13px', cursor:'pointer', minWidth:'72px',
  };
  const quickAdd = h('div',{className:'rep-quick-add',style:{
    display:'flex', flexDirection:'column', gap:'8px', alignItems:'stretch',
    width:'100%', maxWidth:'520px',
  }},
    // Ligne 1 : +N étiquettes
    h('div',{style:{display:'flex', gap:'8px', alignItems:'center'}},
      (function(){
        const inp = h('input',{
          type:'number', min:'1', step:'1',
          placeholder:'N étiquettes',
          style:{
            background:'var(--bg)', border:'1px solid var(--border)', borderRadius:'8px',
            padding:'10px 12px', fontSize:'13px', color:'var(--text)', fontFamily:'inherit',
            flex:'1', minWidth:'140px', outline:'none',
          },
        });
        inp.value = S.repiquageAddEtiqValue || '';
        inp.addEventListener('input', e=>{ S.repiquageAddEtiqValue = e.target.value; });
        inp.addEventListener('keydown', e=>{
          if(e.key === 'Enter'){
            e.preventDefault();
            const n = parseInt(S.repiquageAddEtiqValue||'0', 10);
            if(Number.isFinite(n) && n > 0) repiquageIncrementerCourant(n);
          }
        });
        return inp;
      })(),
      h('button',{style:quickBtnStyle, onClick:()=>{
        const n = parseInt(S.repiquageAddEtiqValue||'0', 10);
        if(Number.isFinite(n) && n > 0) repiquageIncrementerCourant(n);
      }},'Ajouter étiq.'),
    ),
    // Ligne 2 : +N cartons (vert, plus discret que le +1 carton géant)
    h('div',{style:{display:'flex', gap:'8px', alignItems:'center'}},
      (function(){
        const inp = h('input',{
          type:'number', min:'1', step:'1',
          placeholder:'N cartons',
          style:{
            background:'var(--bg)', border:'1px solid var(--border)', borderRadius:'8px',
            padding:'10px 12px', fontSize:'13px', color:'var(--text)', fontFamily:'inherit',
            flex:'1', minWidth:'140px', outline:'none',
          },
        });
        inp.value = S.repiquageAddCartonsValue || '';
        inp.addEventListener('input', e=>{ S.repiquageAddCartonsValue = e.target.value; });
        inp.addEventListener('keydown', e=>{
          if(e.key === 'Enter'){
            e.preventDefault();
            const n = parseInt(S.repiquageAddCartonsValue||'0', 10);
            if(Number.isFinite(n) && n > 0) repiquageAjouterNCartons(n);
          }
        });
        return inp;
      })(),
      h('button',{
        style:{
          background:'rgba(52,211,153,.12)', color:'var(--success)',
          border:'1px solid var(--success)',
          borderRadius:'8px', padding:'10px 16px', fontFamily:'inherit', fontWeight:'700',
          fontSize:'13px', cursor:'pointer', minWidth:'120px',
        },
        onClick:()=>{
          const n = parseInt(S.repiquageAddCartonsValue||'0', 10);
          if(Number.isFinite(n) && n > 0) repiquageAjouterNCartons(n);
        },
      },'Ajouter cartons'),
    ),
  );

  // Bouton -1 carton (rouge, plus petit que le +1 carton)
  const moinsUnCartonBtn = h('button',{
    className:'rep-btn-moins-un',
    onClick:repiquageRetirerCarton,
    style:{
      background:'transparent', color:'var(--danger)', border:'2px solid var(--danger)',
      borderRadius:'10px', padding:'12px 22px', fontFamily:'inherit', fontWeight:'800',
      fontSize:'14px', cursor:'pointer', letterSpacing:'.3px',
      transition:'all .12s', display:'inline-flex', alignItems:'center', gap:'8px',
      maxWidth:'520px',
    },
    onMouseEnter:(ev)=>{ ev.currentTarget.style.background='rgba(248,113,113,.10)'; },
    onMouseLeave:(ev)=>{ ev.currentTarget.style.background='transparent'; },
  },
    h('span',{style:{fontSize:'18px',lineHeight:'1'}},'-1'),
    h('span',null,'carton (annuler)')
  );

  // Compteurs jour / cumul
  const jour = e.jour || {nb_cartons:0, qte_etiq:0};
  const cumul = e.cumul || {nb_cartons:0, qte_etiq:0};
  const compteurStyle = {
    padding:'14px 18px', background:'var(--card)', border:'1px solid var(--border)',
    borderRadius:'10px', display:'flex', flexDirection:'column', gap:'4px',
    flex:'1 1 200px', minWidth:'200px',
  };
  const _isAdminCp = S.user && ((S.user.role==='superadmin'||S.user.role==='administration'||S.user.role==='administration_ventes'||S.user.role==='administration_technique'||S.user.role==='direction'));
  const _adjustBtn = (scope) => _isAdminCp ? h('button',{
    title:'Ajuster manuellement',
    style:{
      border:'1px solid var(--border)', background:'transparent', color:'var(--muted)',
      borderRadius:'6px', padding:'2px 6px', fontFamily:'inherit', fontSize:'11px',
      cursor:'pointer', display:'inline-flex', alignItems:'center', gap:'3px',
      marginLeft:'8px',
    },
    onClick:(ev)=>{ ev.stopPropagation(); repiquageOpenAdjust(scope); },
    onMouseEnter:(ev)=>{ ev.currentTarget.style.color='var(--accent)'; ev.currentTarget.style.borderColor='var(--accent)'; },
    onMouseLeave:(ev)=>{ ev.currentTarget.style.color='var(--muted)'; ev.currentTarget.style.borderColor='var(--border)'; },
  }, svgIcon('edit',11),' Ajuster') : null;

  const compteurs = h('div',{className:'rep-compteurs',style:{
    display:'flex', gap:'14px', flexWrap:'wrap', justifyContent:'stretch',
    width:'100%',
  }},
    h('div',{style:compteurStyle},
      h('div',{style:{fontSize:'10px',color:'var(--muted)',textTransform:'uppercase',letterSpacing:'.5px',fontWeight:'700',display:'flex',alignItems:'center'}},
        'Aujourd’hui', _adjustBtn('jour')),
      h('div',{style:{fontSize:'15px',fontWeight:'800',color:'var(--text)'}},
        fmtNum(jour.nb_cartons)+' carton'+(jour.nb_cartons>1?'s':'')+' · '+fmtNum(jour.qte_etiq)+' étiq.')
    ),
    h('div',{style:compteurStyle},
      h('div',{style:{fontSize:'10px',color:'var(--muted)',textTransform:'uppercase',letterSpacing:'.5px',fontWeight:'700',display:'flex',alignItems:'center'}},
        'Cumul dossier', _adjustBtn('cumul')),
      h('div',{style:{fontSize:'15px',fontWeight:'800',color:'var(--text)'}},
        fmtNum(cumul.nb_cartons)+' carton'+(cumul.nb_cartons>1?'s':'')+' · '+fmtNum(cumul.qte_etiq)+' étiq.')
    ),
  );

  // Bouton retour
  const retourRow = h('div',{style:{
    display:'flex', justifyContent:'center', marginTop:'10px',
  }},
    h('button',{
      className:'fab-btn fab-btn-muted fab-btn-sm',
      onClick:closeRepiquageDossier,
    }, svgIcon('arrow-left',14),' Changer de dossier')
  );

  // Bouton "Sortie tête d'impression" (catégorie autre)
  const teteSortieBtn = h('button',{
    style:{
      background:'transparent', color:'var(--accent)', border:'1.5px solid var(--accent)',
      borderRadius:'10px', padding:'12px 18px', fontFamily:'inherit', fontWeight:'700',
      fontSize:'12px', cursor:'pointer', letterSpacing:'.3px', textTransform:'uppercase',
      display:'inline-flex', alignItems:'center', justifyContent:'center', gap:'8px',
      width:'100%', transition:'all .12s',
    },
    onClick: openRepiquageTeteSortie,
    onMouseEnter:(ev)=>{ ev.currentTarget.style.background='var(--accent-bg)'; },
    onMouseLeave:(ev)=>{ ev.currentTarget.style.background='transparent'; },
  },
    svgIcon('box',13),' Sortie tête d’impression'
  );

  // Colonne gauche : saisie cartons (bouton +1, -1, carton en cours, quick add)
  const colSaisie = h('div',{className:'rep-col-saisie', style:{
    flex:'1 1 520px', minWidth:'0', maxWidth:'560px',
    display:'flex', flexDirection:'column', alignItems:'center', gap:'18px',
  }},
    plusCartonBtn,
    moinsUnCartonBtn,
    cartonCourantBar,
    quickAdd,
  );
  // Colonne droite : compteurs + bouton sortie tête d'impression
  const colSide = h('div',{className:'rep-col-side', style:{
    flex:'0 1 320px', minWidth:'260px',
    display:'flex', flexDirection:'column', alignItems:'stretch', gap:'14px',
  }},
    compteurs,
    teteSortieBtn,
  );
  return h('div',{className:'fab-main fab-main--repiquage-dossier'},
    h('div',{className:'fab-main-head'},
      h('span',{className:'fab-main-title'}, 'Saisie production — Repiquage'),
      h('span',{className:'fab-etat-badge '+etatClass(S.etat)}, etatLabel(S.etat)),
    ),
    headBanner,
    renderRepiquageTabs(),
    h('div',{className:'rep-layout-wrap', style:{
      flex:'1', overflowY:'auto', padding:'24px 20px',
      display:'flex', flexDirection:'row', gap:'24px',
      alignItems:'flex-start', justifyContent:'center', flexWrap:'wrap',
    }},
      colSaisie,
      colSide,
    )
  );
}

/* ── Repiquage : modal "Sortie tête d'impression" ─────────────── */
function renderRepiquageTeteSortieModal(){
  if(!S.repiquageTeteSortieOpen) return null;
  const loading = !!S.repiquageTetesLoading;
  const list = S.repiquageTetesList || [];
  const busy = !!S.repiquageTeteSortieBusy;
  const fmtNum = n => Number(n||0).toLocaleString('fr-FR');
  const selectedId = S.repiquageTeteSortieId;
  const selected = list.find(m => m.id === selectedId) || null;
  const stockActuel = selected ? (parseFloat(selected.quantite)||0) : null;

  // Sélecteur de tête
  const sel = h('select',{
    style:{
      background:'var(--bg)', border:'1.5px solid var(--border)', borderRadius:'8px',
      padding:'10px 12px', fontSize:'13px', color:'var(--text)', fontFamily:'inherit',
      width:'100%', outline:'none',
    },
    onChange:(ev)=>{
      const v = parseInt(ev.target.value, 10);
      S.repiquageTeteSortieId = Number.isFinite(v) ? v : null;
      render();
    },
  },
    h('option',{value:''}, list.length ? '— Choisir une tête —' : 'Aucune tête d’impression disponible'),
    ...list.map(m => h('option',{
      value:String(m.id),
      selected: m.id === selectedId ? true : null,
    }, (m.reference||'') + ' — ' + (m.designation||'') + ' (stock '+fmtNum(parseFloat(m.quantite)||0)+' u.)'))
  );

  // Quantité
  const qtyInp = h('input',{
    type:'number', min:'1', step:'1',
    placeholder:'Quantité (unités)',
    style:{
      background:'var(--bg)', border:'1.5px solid var(--border)', borderRadius:'8px',
      padding:'10px 12px', fontSize:'13px', color:'var(--text)', fontFamily:'inherit',
      width:'100%', outline:'none',
    },
  });
  qtyInp.value = S.repiquageTeteSortieQty || '';
  qtyInp.addEventListener('input', ev=>{ S.repiquageTeteSortieQty = ev.target.value; });

  // Note (optionnelle)
  const noteInp = h('input',{
    type:'text',
    placeholder:'Note (optionnel)',
    style:{
      background:'var(--bg)', border:'1.5px solid var(--border)', borderRadius:'8px',
      padding:'10px 12px', fontSize:'13px', color:'var(--text)', fontFamily:'inherit',
      width:'100%', outline:'none',
    },
  });
  noteInp.value = S.repiquageTeteSortieNote || '';
  noteInp.addEventListener('input', ev=>{ S.repiquageTeteSortieNote = ev.target.value; });

  const labelStyle = {
    fontSize:'11px', fontWeight:'700', color:'var(--muted)',
    textTransform:'uppercase', letterSpacing:'.5px', marginBottom:'4px', display:'block',
  };

  let body;
  if(loading){
    body = h('div',{className:'fab-empty', style:{padding:'30px 0'}},
      h('div',{className:'fab-spinner'}),
      'Chargement des têtes d’impression…'
    );
  } else if(!list.length){
    body = h('div',{style:{
      padding:'16px', background:'rgba(251,146,60,0.10)',
      border:'1px solid rgba(251,146,60,0.45)', borderRadius:'10px',
      color:'var(--text2)', fontSize:'13px', lineHeight:'1.5',
    }},
      h('strong',{style:{color:'var(--text)'}},'Aucune tête d’impression référencée.'),
      h('br'),
      'Ajoute la référence dans MyStock > Matières premières (catégorie « Autre », sous-section « Tête d’impression »).'
    );
  } else {
    body = h('div',{style:{display:'flex', flexDirection:'column', gap:'12px'}},
      h('div',null,
        h('label',{style:labelStyle},'Tête d’impression'),
        sel,
      ),
      h('div',null,
        h('label',{style:labelStyle},'Quantité à sortir'),
        qtyInp,
        selected && stockActuel != null
          ? h('div',{style:{fontSize:'11px', color:'var(--muted)', marginTop:'4px'}},
              'Stock actuel : '+fmtNum(stockActuel)+' u.')
          : null,
      ),
      h('div',null,
        h('label',{style:labelStyle},'Note (optionnel)'),
        noteInp,
      ),
      S.repiquageDossierActif ? h('div',{style:{fontSize:'11px', color:'var(--muted)'}},
        'Dossier associé : '+S.repiquageDossierActif) : null,
    );
  }

  return h('div',{
    className:'fab-modal-overlay',
    onClick:(ev)=>{ if(ev.target===ev.currentTarget) closeRepiquageTeteSortie(); },
  },
    h('div',{className:'fab-modal', style:{maxWidth:'480px'}},
      h('div',{className:'fab-modal-title'},
        svgIcon('box',16),' Sortie tête d’impression'),
      h('div',{className:'fab-modal-sub'},
        'Décrémente le stock de la tête d’impression utilisée pour ce dossier.'),
      h('div',{style:{marginTop:'14px'}}, body),
      h('div',{style:{
        display:'flex', justifyContent:'flex-end', gap:'8px', marginTop:'18px',
      }},
        h('button',{
          className:'fab-btn fab-btn-muted fab-btn-sm',
          onClick:closeRepiquageTeteSortie,
          disabled: busy ? true : null,
        }, 'Annuler'),
        h('button',{
          className:'fab-btn fab-btn-primary fab-btn-sm',
          onClick:submitRepiquageTeteSortie,
          disabled: (busy || !list.length || !selectedId) ? true : null,
        }, busy ? 'Enregistrement…' : 'Valider la sortie'),
      ),
    ),
  );
}

/* ── Repiquage : vue historique d'un dossier ────────────────── */
function renderRepiquageHistoriqueView(){
  const ref = S.repiquageDossierActif || '—';
  const e = S.repiquageEtat || {};
  const dossierInfo = e.dossier || {};
  const client = (dossierInfo.client||'').trim();
  const isAdminUser = S.user && ((S.user.role==='superadmin'||S.user.role==='administration'||S.user.role==='administration_ventes'||S.user.role==='administration_technique'||S.user.role==='direction'));
  const fmtNum = n => Number(n||0).toLocaleString('fr-FR');
  const fmtDateLong = iso => {
    if(!iso) return '—';
    const m = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/);
    if(m) return `${m[3]}/${m[2]}/${m[1]} ${m[4]}:${m[5]}`;
    const m2 = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if(m2) return `${m2[3]}/${m2[2]}/${m2[1]}`;
    return iso;
  };

  const rows = S.repiquageHistorique || [];
  const total = rows.reduce((acc, r) => ({
    cartons: acc.cartons + (Number(r.nb_cartons)||0),
    etiq: acc.etiq + (Number(r.quantite_traitee)||0),
  }), {cartons:0, etiq:0});

  const tabsRow = renderRepiquageTabs();
  const headBanner = renderRepiquageHeadBanner(ref, dossierInfo, e.etiquettes_par_carton);

  if(S.repiquageHistoriqueLoading){
    return h('div',{className:'fab-main'},
      h('div',{className:'fab-main-head'},
        h('span',{className:'fab-main-title'}, 'Saisie production — Repiquage'),
        h('span',{className:'fab-etat-badge '+etatClass(S.etat)}, etatLabel(S.etat))
      ),
      headBanner, tabsRow,
      h('div',{className:'fab-empty'},
        h('div',{className:'fab-spinner'}),
        'Chargement de l\u2019historique…'
      )
    );
  }

  const tableHead = h('tr',null,
    h('th',null,'Date'),
    h('th',null,'Opérateur'),
    h('th',null,'Cartons'),
    h('th',null,'Étiquettes'),
    h('th',null,'Type'),
    h('th',null,'Commentaire'),
    isAdminUser ? h('th',null,'') : null
  );

  const tableBody = rows.length
    ? rows.map(r => {
        const isAjust = !!r.is_ajustement;
        return h('tr',{className:'fab-table-row'},
          h('td',null, h('span',{className:'fab-time'}, fmtDateLong(r.date_operation))),
          h('td',null, h('span',{style:{fontWeight:'700',color:'var(--text)'}}, r.operateur||'—')),
          h('td',null, h('span',{style:{fontFamily:'monospace',fontWeight:'700',color: (Number(r.nb_cartons)||0)<0?'var(--danger)':'var(--text)'}},
            (Number(r.nb_cartons)||0).toLocaleString('fr-FR'))),
          h('td',null, h('span',{style:{fontFamily:'monospace',color: (Number(r.quantite_traitee)||0)<0?'var(--danger)':'var(--text2)'}},
            fmtNum(Math.abs(Number(r.quantite_traitee)||0)) + ' étiq.' + ((Number(r.quantite_traitee)||0)<0?' (−)':''))),
          h('td',null, isAjust
            ? h('span',{style:{fontSize:'10px',padding:'2px 8px',borderRadius:'10px',background:'rgba(251,191,36,.15)',color:'var(--warn)',fontWeight:'700',textTransform:'uppercase',letterSpacing:'.3px'}},'Ajustement')
            : h('span',{style:{fontSize:'10px',padding:'2px 8px',borderRadius:'10px',background:'var(--accent-bg)',color:'var(--accent)',fontWeight:'700',textTransform:'uppercase',letterSpacing:'.3px'}},'Saisie')),
          h('td',null, r.commentaire
            ? h('span',{className:'fab-comment-cell',title:r.commentaire}, r.commentaire)
            : h('span',{style:{color:'var(--muted)',fontSize:'11px'}},'—')),
          isAdminUser ? h('td',{style:{whiteSpace:'nowrap',textAlign:'right'}},
            h('button',{
              className:'fab-comment-btn',
              title:'Modifier la saisie',
              onClick:()=>openRepiquageEditModal(r),
              style:{color:'var(--accent)',marginRight:'2px'},
            }, svgIcon('edit',13)),
            h('button',{
              className:'fab-comment-btn',
              title:'Supprimer',
              onClick:()=>deleteRepiquageHistoriqueSaisie(r.id),
              style:{color:'var(--danger)'},
            }, svgIcon('trash',13))
          ) : null
        );
      })
    : [h('tr',null,
        h('td',{colspan: isAdminUser ? '7' : '6'},
          h('div',{className:'fab-empty'},
            h('div',{className:'fab-empty-icon'},svgIcon('file',32)),
            'Aucune saisie pour ce dossier'
          )
        )
      )];

  return h('div',{className:'fab-main'},
    h('div',{className:'fab-main-head'},
      h('span',{className:'fab-main-title'}, 'Saisie production — Repiquage'),
      h('span',{className:'fab-etat-badge '+etatClass(S.etat)}, etatLabel(S.etat)),
      h('span',{className:'fab-main-sub'},
        rows.length+' ligne'+(rows.length!==1?'s':'')+' · '+fmtNum(total.cartons)+' cartons · '+fmtNum(total.etiq)+' étiq.'
      )
    ),
    headBanner,
    tabsRow,
    h('div',{className:'fab-table-wrap'},
      h('table',{className:'fab-table'},
        h('thead',null, tableHead),
        h('tbody',null, ...tableBody)
      )
    )
  );
}

/* ── Repiquage : vue Discussion d'un dossier ────────────────── */
function renderRepiquageDiscussionView(){
  const ref = S.repiquageDossierActif || '—';
  const e = S.repiquageEtat || {};
  const dossierInfo = e.dossier || {};
  const isAdminUser = S.user && ((S.user.role==='superadmin'||S.user.role==='administration'||S.user.role==='administration_ventes'||S.user.role==='administration_technique'||S.user.role==='direction'));
  const currentUserId = S.user?.id;
  const headBanner = renderRepiquageHeadBanner(ref, dossierInfo, e.etiquettes_par_carton);
  const tabsRow = renderRepiquageTabs();

  const fmtDateLong = iso => {
    if(!iso) return '—';
    const m = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/);
    if(m) return `${m[3]}/${m[2]}/${m[1]} ${m[4]}:${m[5]}`;
    return iso;
  };

  const typeMeta = {
    observation:       {label:'Observation',       icon:'eye',           color:'var(--accent)'},
    dysfonctionnement: {label:'Dysfonctionnement', icon:'alert',         color:'var(--danger)'},
    commentaire:       {label:'Commentaire',       icon:'message-square',color:'var(--muted)'},
  };

  const msgs = S.repiquageDiscussion || [];

  // Liste des messages
  let messageList;
  if(S.repiquageDiscussionLoading){
    messageList = h('div',{className:'fab-empty'},
      h('div',{className:'fab-spinner'}),
      'Chargement…'
    );
  } else if(!msgs.length){
    messageList = h('div',{className:'fab-empty'},
      h('div',{className:'fab-empty-icon'},svgIcon('message-square',32)),
      'Aucun message pour ce dossier — soyez le premier à en poster un.'
    );
  } else {
    messageList = h('div',{style:{display:'flex',flexDirection:'column',gap:'10px'}},
      ...msgs.map(m => {
        const meta = typeMeta[m.type] || typeMeta.commentaire;
        const canDelete = isAdminUser || (currentUserId && m.user_id && currentUserId === m.user_id);
        return h('div',{style:{
          background:'var(--card)', border:'1px solid var(--border)', borderRadius:'10px',
          padding:'12px 14px', borderLeft:'4px solid '+meta.color,
        }},
          h('div',{style:{display:'flex',alignItems:'center',justifyContent:'space-between',gap:'10px',marginBottom:'6px',flexWrap:'wrap'}},
            h('div',{style:{display:'flex',alignItems:'center',gap:'8px',flexWrap:'wrap'}},
              h('span',{style:{fontWeight:'800',color:'var(--text)',fontSize:'13px'}}, m.user_nom||'—'),
              h('span',{style:{
                fontSize:'10px',padding:'2px 8px',borderRadius:'10px',
                background:meta.color+'22', color:meta.color, fontWeight:'700',
                textTransform:'uppercase', letterSpacing:'.3px',
                display:'inline-flex',alignItems:'center',gap:'4px',
              }}, svgIcon(meta.icon,10), meta.label),
              h('span',{style:{fontSize:'11px',color:'var(--muted)',fontFamily:'monospace'}},
                fmtDateLong(m.created_at)),
            ),
            canDelete ? h('button',{
              className:'fab-comment-btn',
              title:'Supprimer ce message',
              onClick:()=>deleteRepiquageDiscussion(m.id),
              style:{color:'var(--danger)'},
            }, svgIcon('trash',12)) : null
          ),
          h('div',{style:{fontSize:'13px',color:'var(--text2)',whiteSpace:'pre-wrap',lineHeight:'1.5'}},
            m.message||''),
        );
      })
    );
  }

  // Composer
  const typeBtnStyle = (active, color) => ({
    border:'1.5px solid '+(active?color:'var(--border)'),
    background: active ? (color+'22') : 'transparent',
    color: active ? color : 'var(--muted)',
    borderRadius:'8px', padding:'6px 12px', fontFamily:'inherit',
    fontSize:'12px', fontWeight:'700', cursor:'pointer',
    display:'inline-flex', alignItems:'center', gap:'5px',
  });

  const typePickerRow = h('div',{style:{display:'flex',gap:'6px',flexWrap:'wrap'}},
    h('button',{
      style: typeBtnStyle(S.repiquageDiscussionType==='commentaire', typeMeta.commentaire.color),
      onClick:()=>{ S.repiquageDiscussionType='commentaire'; render(); },
    }, svgIcon('message-square',12),' Commentaire'),
    h('button',{
      style: typeBtnStyle(S.repiquageDiscussionType==='observation', typeMeta.observation.color),
      onClick:()=>{ S.repiquageDiscussionType='observation'; render(); },
    }, svgIcon('eye',12),' Observation'),
    h('button',{
      style: typeBtnStyle(S.repiquageDiscussionType==='dysfonctionnement', typeMeta.dysfonctionnement.color),
      onClick:()=>{ S.repiquageDiscussionType='dysfonctionnement'; render(); },
    }, svgIcon('alert',12),' Dysfonctionnement'),
  );

  const ta = h('textarea',{
    placeholder:'Votre message…',
    rows:'3',
    style:{
      background:'var(--bg)', border:'1.5px solid var(--border)', borderRadius:'8px',
      padding:'10px 12px', fontSize:'13px', color:'var(--text)', fontFamily:'inherit',
      outline:'none', width:'100%', resize:'vertical', minHeight:'70px',
    },
  });
  ta.value = S.repiquageDiscussionDraft || '';
  ta.addEventListener('input', ev=>{ S.repiquageDiscussionDraft = ev.target.value; });
  ta.addEventListener('keydown', ev=>{
    if(ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)){
      ev.preventDefault();
      postRepiquageDiscussion();
    }
  });

  const composer = h('div',{style:{
    background:'var(--card)', borderTop:'1px solid var(--border)',
    padding:'14px 22px', display:'flex', flexDirection:'column', gap:'10px',
    flexShrink:0,
  }},
    typePickerRow,
    ta,
    h('div',{style:{display:'flex',justifyContent:'space-between',alignItems:'center',gap:'10px'}},
      h('span',{style:{fontSize:'11px',color:'var(--muted)'}},
        S.repiquageDiscussionType === 'dysfonctionnement'
          ? 'L\u2019administrateur sera notifié dans sa messagerie.'
          : 'Ctrl/⌘ + Entrée pour envoyer.'),
      h('button',{
        className:'fab-btn fab-btn-primary fab-btn-sm',
        onClick:postRepiquageDiscussion,
      }, svgIcon('check',13),' Envoyer'),
    ),
  );

  return h('div',{className:'fab-main'},
    h('div',{className:'fab-main-head'},
      h('span',{className:'fab-main-title'}, 'Saisie production — Repiquage'),
      h('span',{className:'fab-etat-badge '+etatClass(S.etat)}, etatLabel(S.etat)),
      h('span',{className:'fab-main-sub'},
        msgs.length+' message'+(msgs.length!==1?'s':'')
      )
    ),
    headBanner,
    tabsRow,
    h('div',{style:{flex:'1',overflowY:'auto',padding:'18px 22px'}},
      messageList
    ),
    composer
  );
}

/* Composants reutilises entre la vue saisie et la vue historique */
function renderRepiquageTabs(){
  const isAdminUser = S.user && ((S.user.role==='superadmin'||S.user.role==='administration'||S.user.role==='administration_ventes'||S.user.role==='administration_technique'||S.user.role==='direction'));
  const tabBtn = (key, label) => h('button',{
    style:{
      border:'none', background:'transparent', cursor:'pointer', fontFamily:'inherit',
      padding:'10px 16px', fontSize:'12px', fontWeight:'700',
      borderBottom: '2px solid '+(S.repiquageDossierTab===key?'var(--accent)':'transparent'),
      color: S.repiquageDossierTab===key?'var(--accent)':'var(--muted)',
    },
    onClick:()=>repiquageSwitchDossierTab(key),
  }, label);
  return h('div',{style:{
    display:'flex', borderBottom:'1px solid var(--border)', padding:'0 16px',
    gap:'4px', flexShrink:0, background:'var(--card)',
  }},
    tabBtn('saisie', 'Saisie'),
    isAdminUser ? tabBtn('historique', 'Historique') : null,
    tabBtn('discussion', 'Discussion'),
  );
}

function renderRepiquageHeadBanner(ref, dossierInfo, etiqParCarton){
  const client = (dossierInfo.client||'').trim();
  const desc = (dossierInfo.description||'').trim();
  const fmtNum = n => Number(n||0).toLocaleString('fr-FR');
  return h('div',{style:{
    display:'flex', alignItems:'center', justifyContent:'space-between',
    padding:'14px 22px', background:'var(--card)', borderBottom:'1px solid var(--border)',
    gap:'16px', flexWrap:'wrap',
  }},
    h('div',{style:{display:'flex', flexDirection:'column', gap:'2px', minWidth:'0'}},
      h('div',{style:{fontSize:'16px',fontWeight:'800',color:'var(--accent)'}}, ref),
      client ? h('div',{style:{fontSize:'13px',fontWeight:'700',color:'var(--text)'}}, client) : null,
      desc ? h('div',{style:{fontSize:'11px',color:'var(--muted)'}}, desc) : null,
    ),
    h('div',{style:{display:'flex', alignItems:'center', gap:'10px', flexWrap:'wrap'}},
      h('div',{
        style:{
          fontSize:'12px', color:'var(--text2)', padding:'6px 12px',
          background: etiqParCarton?'var(--accent-bg)':'rgba(248,113,113,.12)',
          border:'1px solid '+(etiqParCarton?'var(--accent)':'var(--danger)'),
          borderRadius:'8px', fontWeight:'700',
        }
      },
        etiqParCarton ? (fmtNum(etiqParCarton)+' étiq./carton') : 'Paramétrage manquant'
      ),
      h('button',{
        className:'fab-btn fab-btn-ghost fab-btn-sm',
        onClick:repiquageOpenEditParam,
      }, svgIcon('edit',13),' Modifier'),
      h('button',{
        className:'fab-btn fab-btn-muted fab-btn-sm',
        onClick:closeRepiquageDossier,
      }, svgIcon('arrow-left',13),' Retour'),
    ),
  );
}

/* ── Repiquage : modal "Attention carton en cours" ──────────── */
function renderRepiquageAttentionModal(){
  const e = S.repiquageEtat || {};
  const courant = e.nb_etiquettes_courant || 0;
  const epc = e.etiquettes_par_carton || 0;
  const reste = Math.max(0, epc - courant);
  const fmtNum = n => Number(n||0).toLocaleString('fr-FR');

  const optBtnStyle = {
    flex:'1', minWidth:'180px', display:'flex', flexDirection:'column', alignItems:'center',
    gap:'6px', padding:'18px 14px', borderRadius:'12px', border:'2px solid var(--border)',
    background:'var(--bg)', cursor:'pointer', fontFamily:'inherit', transition:'all .12s',
  };

  return h('div',{className:'fab-modal-overlay',onClick:(ev)=>{if(ev.target===ev.currentTarget)set({repiquageAttentionOpen:false});}},
    h('div',{className:'fab-modal', style:{maxWidth:'640px'}},
      h('div',{className:'fab-modal-title'},
        svgIcon('alert',18),' Carton en cours non fermé'),
      h('div',{className:'fab-modal-sub'},
        'Vous avez '+fmtNum(courant)+' étiquette'+(courant>1?'s':'')+' dans un carton non fermé (sur '+fmtNum(epc)+'). '
        + 'Que voulez-vous faire ?'
      ),
      h('div',{style:{display:'flex',gap:'12px',flexWrap:'wrap',marginTop:'14px'}},
        h('button',{
          style:Object.assign({},optBtnStyle,{borderColor:'var(--success)',color:'var(--success)'}),
          onClick:repiquageFermerCarton,
          onMouseEnter:(ev)=>{ev.currentTarget.style.background='rgba(52,211,153,.08)';},
          onMouseLeave:(ev)=>{ev.currentTarget.style.background='var(--bg)';},
        },
          h('div',{style:{fontSize:'14px',fontWeight:'800'}},'Fermer le carton'),
          h('div',{style:{fontSize:'11px',color:'var(--muted)',textAlign:'center',lineHeight:'1.4'}},
            'J’ai produit les '+fmtNum(reste)+' étiq. restantes. Le carton est plein, je le ferme.'),
        ),
        h('button',{
          style:Object.assign({},optBtnStyle,{borderColor:'var(--accent)',color:'var(--accent)'}),
          onClick:repiquageContinuerQuandMeme,
          onMouseEnter:(ev)=>{ev.currentTarget.style.background='var(--accent-bg)';},
          onMouseLeave:(ev)=>{ev.currentTarget.style.background='var(--bg)';},
        },
          h('div',{style:{fontSize:'14px',fontWeight:'800'}},'Continuer quand même'),
          h('div',{style:{fontSize:'11px',color:'var(--muted)',textAlign:'center',lineHeight:'1.4'}},
            'Carton entier produit à part. Le carton en cours reste à '+fmtNum(courant)+'.'),
        ),
      ),
      h('div',{style:{display:'flex',justifyContent:'flex-end',marginTop:'14px'}},
        h('button',{
          className:'fab-btn fab-btn-muted fab-btn-sm',
          onClick:()=>set({repiquageAttentionOpen:false}),
        },'Annuler'),
      ),
    )
  );
}

/* ── Repiquage : modal "Modifier paramétrage" ───────────────── */
function renderRepiquageEditParamModal(){
  const isAdminUser = S.user && ((S.user.role==='superadmin'||S.user.role==='administration'||S.user.role==='administration_ventes'||S.user.role==='administration_technique'||S.user.role==='direction'));
  const inp = h('input',{
    type:'number', min:'1', step:'1', placeholder:'Ex : 240',
    style:{
      background:'var(--bg)', border:'1.5px solid var(--border)', borderRadius:'8px',
      padding:'12px 14px', fontSize:'15px', color:'var(--text)', fontFamily:'inherit',
      outline:'none', width:'100%',
    }
  });
  inp.value = S.repiquageEditParamValue || '';
  inp.addEventListener('input', ev=>{ S.repiquageEditParamValue = ev.target.value; });
  inp.addEventListener('keydown', ev=>{
    if(ev.key === 'Enter'){ ev.preventDefault(); repiquageSubmitEditParam(); }
  });
  setTimeout(()=>inp.focus(), 50);

  return h('div',{className:'fab-modal-overlay',onClick:(ev)=>{if(ev.target===ev.currentTarget)set({repiquageEditParamOpen:false});}},
    h('div',{className:'fab-modal'},
      h('div',{className:'fab-modal-title'},
        svgIcon('edit',18),' Étiquettes par carton'),
      h('div',{className:'fab-modal-sub'},
        'Saisissez le nombre d’étiquettes contenues dans un carton plein pour ce dossier.'),
      h('div',{className:'fab-field',style:{marginBottom:'14px'}},
        h('label',{style:{textTransform:'uppercase',fontSize:'10px',fontWeight:'700',color:'var(--muted)',letterSpacing:'.5px',display:'block',marginBottom:'6px'}},
          'Étiquettes / carton'),
        inp,
      ),
      isAdminUser ? null : h('div',{style:{
        background:'rgba(251,191,36,.10)', border:'1px solid var(--warn)',
        borderRadius:'8px', padding:'10px 12px', fontSize:'12px', color:'var(--text2)',
        marginBottom:'14px', lineHeight:'1.5',
      }},
        svgIcon('alert',12),
        ' L’administrateur sera notifié de cette modification.'
      ),
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',
          onClick:()=>set({repiquageEditParamOpen:false})},'Annuler'),
        h('button',{className:'fab-btn fab-btn-primary',
          onClick:repiquageSubmitEditParam},
          svgIcon('check',15),' Enregistrer')
      )
    )
  );
}

/* ── Repiquage : modal "Ajuster compteur" (admin) ───────────── */
function renderRepiquageAdjustModal(){
  const scope = S.repiquageAdjustScope || 'jour';
  const mode  = S.repiquageAdjustMode || 'delta';
  const titreScope = scope === 'jour' ? 'Compteur du jour' : 'Compteur cumulé';
  const e = S.repiquageEtat || {};
  const cur = scope === 'jour' ? (e.jour?.nb_cartons||0) : (e.cumul?.nb_cartons||0);

  const setMode = (m) => {
    if(m === S.repiquageAdjustMode) return;
    S.repiquageAdjustMode = m;
    S.repiquageAdjustValue = '';
    render();
  };

  // Segmented control : Ajouter/Retirer  vs  Définir cible
  const segBtn = (m, label) => h('button',{
    onClick:(ev)=>{ ev.preventDefault(); setMode(m); },
    style:{
      flex:'1 1 0', padding:'8px 10px', fontSize:'12px', fontWeight:'700',
      fontFamily:'inherit', cursor:'pointer',
      border:'1.5px solid '+(mode===m ? 'var(--accent)' : 'var(--border)'),
      background: mode===m ? 'var(--accent-bg)' : 'transparent',
      color: mode===m ? 'var(--accent)' : 'var(--muted)',
      borderRadius:'8px', transition:'all .12s',
      textTransform:'uppercase', letterSpacing:'.4px',
    },
  }, label);

  const segmented = h('div',{style:{display:'flex', gap:'8px', marginBottom:'14px'}},
    segBtn('delta', 'Ajouter / Retirer'),
    segBtn('cible', 'Définir cible'),
  );

  // Input principal (delta signé OU cible absolue selon le mode)
  const inpAttrs = {
    type:'number', step:'1',
    placeholder: mode === 'delta' ? 'ex. 3  ou  -2' : 'ex. 25',
    style:{
      background:'var(--bg)', border:'1.5px solid var(--border)', borderRadius:'8px',
      padding:'12px 14px', fontSize:'18px', color:'var(--text)', fontFamily:'inherit',
      outline:'none', width:'100%', fontWeight:'700', textAlign:'center',
    },
  };
  if(mode === 'cible') inpAttrs.min = '0';
  const inp = h('input', inpAttrs);
  inp.value = S.repiquageAdjustValue || '';
  inp.addEventListener('input', ev=>{ S.repiquageAdjustValue = ev.target.value; });
  inp.addEventListener('keydown', ev=>{
    if(ev.key === 'Enter'){ ev.preventDefault(); repiquageSubmitAdjust(); }
  });
  setTimeout(()=>{ inp.focus(); inp.select?.(); }, 50);

  // Quick actions +/- (mode delta uniquement)
  const quickBtn = (delta) => h('button',{
    onClick:(ev)=>{
      ev.preventDefault();
      const curVal = parseInt((S.repiquageAdjustValue||'').toString(), 10);
      const base = Number.isFinite(curVal) ? curVal : 0;
      S.repiquageAdjustValue = String(base + delta);
      render();
    },
    style:{
      flex:'1 1 0', padding:'10px 6px', fontSize:'13px', fontWeight:'800',
      fontFamily:'inherit', cursor:'pointer', background:'transparent',
      color: delta>0 ? 'var(--success)' : 'var(--danger)',
      border:'1.5px solid ' + (delta>0 ? 'var(--success)' : 'var(--danger)'),
      borderRadius:'8px', transition:'all .12s',
    },
  }, (delta>0?'+':'')+delta);

  const quickRow = mode === 'delta' ? h('div',{style:{
    display:'flex', gap:'6px', marginTop:'10px', flexWrap:'wrap',
  }},
    quickBtn(-10), quickBtn(-5), quickBtn(-1),
    quickBtn(1),  quickBtn(5),  quickBtn(10),
  ) : null;

  // Aperçu du résultat
  const rawVal = parseInt((S.repiquageAdjustValue||'').toString(), 10);
  let apercuText = '';
  if(Number.isFinite(rawVal)){
    if(mode === 'delta'){
      const next = cur + rawVal;
      apercuText = 'Résultat : ' + Number(cur).toLocaleString('fr-FR')
        + ' → ' + Number(next).toLocaleString('fr-FR')
        + ' carton' + (Math.abs(next)>1?'s':'');
    } else {
      const delta = rawVal - cur;
      const signe = delta >= 0 ? '+' : '';
      apercuText = 'Delta appliqué : ' + signe + delta.toLocaleString('fr-FR')
        + ' carton' + (Math.abs(delta)>1?'s':'');
    }
  }
  const apercu = apercuText ? h('div',{style:{
    marginTop:'8px', fontSize:'12px', color:'var(--muted)', textAlign:'center',
  }}, apercuText) : null;

  const labelInput = mode === 'delta'
    ? 'Nombre de cartons à ajouter (positif) ou retirer (négatif)'
    : 'Nombre de cartons cible';

  const bandeauInfo = mode === 'delta'
    ? (scope === 'jour'
        ? ' Ajuste votre saisie du jour pour ce dossier.'
        : ' Une ligne d\u2019ajustement sera tracée à votre nom à la date indiquée.')
    : (scope === 'jour'
        ? ' Modifie directement votre saisie du jour pour ce dossier.'
        : ' Une ligne d\u2019ajustement sera tracée à votre nom à la date indiquée.');

  return h('div',{className:'fab-modal-overlay',onClick:(ev)=>{if(ev.target===ev.currentTarget)set({repiquageAdjustOpen:false});}},
    h('div',{className:'fab-modal'},
      h('div',{className:'fab-modal-title'},
        svgIcon('edit',18),' Ajuster — '+titreScope),
      h('div',{className:'fab-modal-sub'},
        'Valeur actuelle : '+Number(cur).toLocaleString('fr-FR')+' carton'+(cur>1?'s':'')+'.'
      ),
      segmented,
      h('div',{className:'fab-field',style:{marginBottom:'6px'}},
        h('label',{style:{textTransform:'uppercase',fontSize:'10px',fontWeight:'700',color:'var(--muted)',letterSpacing:'.5px',display:'block',marginBottom:'6px'}},
          labelInput),
        inp,
        quickRow,
        apercu,
      ),
      scope === 'cumul' ? h('div',{className:'fab-field',style:{marginTop:'14px', marginBottom:'6px'}},
        h('label',{style:{textTransform:'uppercase',fontSize:'10px',fontWeight:'700',color:'var(--muted)',letterSpacing:'.5px',display:'block',marginBottom:'6px'}},
          'Date de production'),
        (function(){
          const di = h('input',{
            type:'date',
            style:{
              background:'var(--bg)', border:'1.5px solid var(--border)', borderRadius:'8px',
              padding:'10px 12px', fontSize:'14px', color:'var(--text)', fontFamily:'inherit',
              outline:'none', width:'100%',
            },
          });
          di.value = S.repiquageAdjustDate || '';
          di.addEventListener('input', ev=>{ S.repiquageAdjustDate = ev.target.value; });
          return di;
        })(),
        h('span',{style:{fontSize:'11px',color:'var(--muted)',display:'block',marginTop:'4px'}},
          'Date à laquelle la production a été réalisée. Par défaut : aujourd’hui.')
      ) : null,
      h('div',{style:{
        background:'rgba(251,191,36,.10)', border:'1px solid var(--warn)',
        borderRadius:'8px', padding:'10px 12px', fontSize:'12px', color:'var(--text2)',
        marginTop:'14px', marginBottom:'14px', lineHeight:'1.5',
      }},
        svgIcon('alert',12),
        bandeauInfo
      ),
      h('div',{className:'fab-modal-btns'},
        h('button',{className:'fab-btn fab-btn-muted fab-btn-sm',
          onClick:()=>set({repiquageAdjustOpen:false})},'Annuler'),
        h('button',{className:'fab-btn fab-btn-primary',
          onClick:repiquageSubmitAdjust},
          svgIcon('check',15),' Enregistrer')
      )
    )
  );
}

/* Les boutons flottants (dock) se posent AU-DESSUS du pied de page, dont la
 * hauteur varie avec le dossier : mysifa_dock.js la lit dans
 * minFabBaseBottom(). On ne le relance que quand elle change. */
function _fabDockAuDessusDuFooter(){
  const f = document.querySelector('.fab-footer');
  const hauteur = f ? Math.round(f.getBoundingClientRect().height) : 0;
  if(hauteur === S._fabFooterH) return;
  S._fabFooterH = hauteur;
  try{ if(window.MySifaDock) window.MySifaDock.layout(); }catch(_){}
}

/* ── Main render ─────────────────────────────────────────────── */
function render(){
  const ui = _fabCaptureUiState();
  document.body.classList.toggle('fab-mode-operator', S.saisieViewMode === 'operator');
  document.body.classList.toggle('fab-mode-admin', S.saisieViewMode === 'admin');
  document.body.classList.toggle('fab-repiquage-mode', isRepiquageMode());
  document.body.classList.toggle('has-topbar', window.innerWidth <= 900);
  document.body.classList.toggle('sb-open', !!S.sidebarOpen);
  document.body.classList.add('mysifa-app-fabrication');
  requestAnimationFrame(_fabDockAuDessusDuFooter);
  const root = document.getElementById('root');
  root.innerHTML = '';

  if(S.etat==='loading' && !S.user){
    root.appendChild(h('div',{className:'fab-loading'},
      h('div',{className:'fab-spinner'}),
      'Chargement…'
    ));
    return;
  }

  root.appendChild(renderSidebar());
  // Le bandeau FSC est injecté en tête du panneau principal, quel que soit
  // l'onglet : renderMain() renvoie une racine différente par onglet (saisie,
  // traça, repiquage, OF…), on préfixe donc celle qui est rendue plutôt que
  // de dupliquer le bandeau dans chaque branche de renderMain().
  const mainEl = renderMain();
  const fscBanner = renderFscBanner();
  if(fscBanner && mainEl && mainEl.insertBefore){
    mainEl.insertBefore(fscBanner, mainEl.firstChild);
  }
  const psBanner = renderProduitSpecialBanner();
  if(psBanner && mainEl && mainEl.insertBefore){
    mainEl.insertBefore(psBanner, mainEl.firstChild);
  }
  root.appendChild(mainEl);
  root.appendChild(renderFooter());
  root.appendChild(renderTopbar());

  const overlay = h('div',{className:'fab-sidebar-overlay',onClick:()=>{
    S.sidebarOpen=false;
    document.body.classList.remove('sb-open');
    render();
  }});
  root.appendChild(overlay);

  if(S.showDossierPicker) root.appendChild(renderDossierPickerModal());
  if(S.showFictifModal)   root.appendChild(renderFictifModal());
  if(S.showDebutModal)    root.appendChild(renderDebutModal());
  if(S.showFinModal)      root.appendChild(renderFinModal());
  if(S.showRelais)        root.appendChild(renderRelaisModal());
  if(S.confirmCompteur)   root.appendChild(renderConfirmCompteurModal());
  if(S.showCompteurCalage) root.appendChild(renderCompteurCalageModal());
  if(S.showCommentModal)  root.appendChild(renderCommentModal());
  if(S.metrageCorr)       root.appendChild(renderMetrageCorrModal());
  if(S.showAnnulModal)    root.appendChild(renderAnnulModal());
  if(S.showTracaCommentModal) root.appendChild(renderTracaCommentModal());
  if(S.showRepiquageEditModal) root.appendChild(renderRepiquageEditModal());
  if(S.repiquageAttentionOpen) root.appendChild(renderRepiquageAttentionModal());
  if(S.repiquageEditParamOpen) root.appendChild(renderRepiquageEditParamModal());
  if(S.repiquageAdjustOpen) root.appendChild(renderRepiquageAdjustModal());
  if(S.repiquageTeteSortieOpen){
    const m = renderRepiquageTeteSortieModal();
    if(m) root.appendChild(m);
  }

  if(S.showOutilModal) root.appendChild(renderOutilModal());
  if(S.outilsHs) root.appendChild(renderOutilsHsModal());
  if(!S.showDebutModal && !S.showFinModal && !S.showRelais && !S.showOutilModal && !S.showCompteurCalage)
    S.releveMachinePour = null;

  renderOfImportModal();
  renderOpCommentModal();

  if(S.loading) root.appendChild(renderLoading());

  if(S.toast){
    const c = S.toastType==='danger'?'var(--danger)':'var(--success)';
    root.appendChild(h('div',{className:'fab-toast',style:{borderLeft:'3px solid '+c,color:c}},
      S.toast
    ));
  }

  bootFabWidgets();
  _fabRestoreUiState(ui);
}

// Onglets de la fabrication qui affichent la colonne Conformité.
const _FAB_TABS_CONTROLE = ['saisie','traca','stats','aide'];
function bootFabWidgets(){
  if(window.MySifaPoidsColle) window.MySifaPoidsColle.monter();
  // Contrôle produit : colonne fixe de l'onglet Saisie, hors de #root (un
  // contrôle à moitié rempli survit aux rendus). Recalée après chaque rendu.
  if(window.MySifaControle && S.user){
    window.MySifaControle.monter({
      machine: () => (S.machine && S.machine.nom) || '',
      // Pas de contrôle sans dossier ouvert (calage, production, arrêt) :
      // hors session, à l'arrivée ou entre deux dossiers, la colonne
      // disparaît (retour du 11/12/2026).
      // Aussi sur Traça, Stock et Aide machine (15/12/2026) : sur ces
      // onglets la carte flottait, rognée en bas d'écran.
      visible: () => _FAB_TABS_CONTROLE.includes(S.fabTab) && !isRepiquageMode()
        && (S.etat === 'en_calage' || S.etat === 'en_cours_production' || S.etat === 'en_arret'),
    });
  }
  if(S.user){
    window.__MYSIFA_USER__={nom:S.user.nom||'',role:S.user.role||''};
  }
  if(window.MySifaDock&&typeof window.MySifaDock.layout==='function'){
    window.MySifaDock.layout();
  }
}

/* ── Auth + init ─────────────────────────────────────────────── */
async function init(){
  render(); // show loading

  // Auth check
  let user = null;
  try{
    user = await apiFetch('/api/auth/me');
  }catch(e){
    window.location.href='/';
    return;
  }
  if(!user){ window.location.href='/'; return; }
  if(window.MySifaTheme)MySifaTheme.mergeFromUser(user);
  set({user});
  window.__MYSIFA_UID__=user.id;
  window.__MYSIFA_NOM__=user.nom||'';
  window.__MYSIFA_ROLE__=user.role||'';
  window.__MYSIFA_USER__={nom:user.nom||'',role:user.role||''};
  if(window._CW&&typeof window._CW.ensureReady==='function')await window._CW.ensureReady();
  else if(window._CW&&typeof window._CW.syncUser==='function')window._CW.syncUser();
  if(window.MySifaDock&&typeof window.MySifaDock.bootPageWidgets==='function'){
    window.MySifaDock.bootPageWidgets();
  }else{
    if(window._calc_mount)window._calc_mount();
    if(typeof initAiChatWidget==='function')initAiChatWidget();
    bootFabWidgets();
  }

  await loadFournisseursFSC();
  await loadOperationsConfig();
  render();

  // Charger la liste des machines (nécessaire pour le sélecteur admin)
  const isAdm = (user.role==='superadmin'||user.role==='administration'||user.role==='administration_ventes'||user.role==='administration_technique'||user.role==='direction');
  if(isAdm && !user.machine_id){
    await loadMachines();
  }

  // Load session
  await loadSession();
  // Adresse : onglet, vue admin, machine, repiquage, fenêtre (fabrication_url.js).
  // La vue admin demandée par l'adresse est posée ici, la liste est chargée
  // juste dessous comme pour la préférence enregistrée.
  try{
    if(window.MySifaUrl){
      const _n = fabLireNavigation(MySifaUrl.lire());
      if(isAdm && _n.admin) S.saisieViewMode = 'admin';
    }
  }catch(e){}
  // Vue admin (lecture) : charger la liste globale du jour si sélectionnée
  if(isAdm && S.saisieViewMode==='admin'){
    await loadAdminSaisiesJour();
  }
  try{ fabEnvelopper(); }catch(e){}
  try{ if(window.MySifaUrl) await fabAllerUrl(false); }catch(e){}
  _fabUrlPrete = true;
  fabSyncUrl();
  fabUrlObserver();

  // Vérifier les annonces de mise à jour
  checkUpdates();

  startFabSessionPolling();
}

// ── Popup mises à jour ────────────────────────────────────────────────────────
async function checkUpdates(){
  try{
    const updates=await fetch("/api/updates/pending?scope=fabrication",{credentials:"include"}).then(r=>r.ok?r.json():[]);
    if(!updates||!updates.length) return;
    showUpdatePopup(updates);
  }catch(e){}
}

function showUpdatePopup(updates){
  const overlay=document.createElement("div");
  overlay.className="upd-overlay";
  const ids=updates.map(u=>u.id);
  const firstTitle=updates[0].titre||"Nouveautés MySifa";
  const bodies=updates.map(u=>`<div class="upd-body">${u.message}</div>`).join("<hr style='border:none;border-top:1px solid var(--border);margin:16px 0'>");
  overlay.innerHTML=`
    <div class="upd-card">
      <h2 style="text-align:center">${firstTitle}</h2>
      <p class="upd-sub" style="text-align:center">Lisez les nouveautés ci-dessous, puis confirmez.</p>
      ${bodies}
      <button class="upd-ok-btn" onclick="acknowledgeUpdates([${ids.join(",")}],this.closest('.upd-overlay'))">
        J'ai compris
      </button>
    </div>`;
  document.body.appendChild(overlay);
}

async function acknowledgeUpdates(ids,overlay){
  try{
    await Promise.all(ids.map(id=>fetch(`/api/updates/${id}/acknowledge`,{method:"POST",credentials:"include"})));
  }catch(e){}
  if(overlay) overlay.remove();
}

init();
</script>
</body>
</html>"""

FABRICATION_HTML = FABRICATION_HTML.replace("/*__TRACA_GUIDE__*/", TRACA_GUIDE_SCRIPT_BLOCK)
FABRICATION_HTML = FABRICATION_HTML.replace("/*__FSC_LABEL__*/", FSC_LABEL_SCRIPT_BLOCK)

# v1.7 — Injection du modal partage d'impression PDF (CSS + JS) juste avant la
# fin du </head> et de </script>. On evite les placeholders et on injecte
# directement pour rester compatible avec toute modif ulterieure du template.
FABRICATION_HTML = FABRICATION_HTML.replace(
    "</style>",
    PRINT_MODAL_CSS + "\n</style>",
    1,  # premiere occurrence seulement (le </style> principal du <head>)
)
FABRICATION_HTML = FABRICATION_HTML.replace(
    "init();\n</script>",
    PRINT_MODAL_JS + "\ninit();\n</script>",
    1,
)

# Version des assets : le lien vers static/mysifa_theme.css doit changer
# d'URL à chaque version, sinon un navigateur qui a le fichier en cache
# depuis l'ancien régime (max-age=86400) continue de servir une feuille
# de style sans les tokens de couleur — la page s'affiche en noir et blanc.
FABRICATION_HTML = FABRICATION_HTML.replace("__V_LABEL__", "v" + APP_VERSION)
