"""SIFA — Page Planning v1.1 (standalone)

Ajouter dans main.py :
    from frontend.planning_page import router as planning_page_router
    app.include_router(planning_page_router)

Accès : /planning  ou  /planning?machine=<id SQLite réel>
"""

import json
from typing import Optional

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from services.auth_service import get_current_user, user_has_app_access
from config import (
    APP_META_DESCRIPTION,
    APP_PLANNING_PAGE_TITLE,
    APP_VERSION,
    FSC_CLAIM_DEFAUT,
    FSC_CLAIM_LABELS,
    FSC_CLAIMS_REQUERABLES,
    THEME_COLOR_META,
)
from app.web.access_denied import access_denied_response
# Étiquette d'avertissement FSC : gabarit + impression partagés avec la
# saisie de production (app/web/fabrication_page.py).
from app.web.fsc_label_js import FSC_LABEL_SCRIPT_BLOCK

router = APIRouter()


@router.get("/planning", response_class=HTMLResponse)
def planning_page(request: Request, machine: Optional[int] = None):
    try:
        user = get_current_user(request)
    except HTTPException as e:
        if e.status_code == 401:
            nxt = "/planning"
            if machine is not None:
                nxt = f"/planning?machine={machine}"
            return RedirectResponse(url=f"/?next={nxt}", status_code=302)
        raise
    if not user_has_app_access(user, "planning"):
        return access_denied_response("Planning (MyProd)")
    # 0 = laisser le JS choisir l’id réel après /api/planning/machines (évite de forcer
    # ?machine=1 implicite alors que l’id SQLite « Cohésio 1 » n’est pas 1 en prod).
    ssr_mid = str(machine) if machine is not None else "0"
    of_admin_js = (
        "true"
        if user.get("role") in {"superadmin", "direction", "administration", "administration_ventes", "administration_technique"}
        else "false"
    )
    # Claims FSC injectés depuis config.py plutôt que réécrits en dur dans le
    # JS : la liste vivait auparavant à trois endroits du fichier (le <select>,
    # le validateur de dossierFields, le libellé du badge) et il en manquait
    # un — fsc_mix_credit était absent partout, donc silencieusement écrasé en
    # fsc_mix à chaque réouverture d'un dossier Mix Credit.
    fsc_req_js = json.dumps(
        [[c, FSC_CLAIM_LABELS.get(c, c)] for c in FSC_CLAIMS_REQUERABLES],
        ensure_ascii=False,
    )
    html = (
        PLANNING_HTML.replace("__MACHINE_ID__", ssr_mid)
        .replace("__IS_OF_ADMIN__", of_admin_js)
        .replace("__PLANNING_TITLE__", APP_PLANNING_PAGE_TITLE)
        .replace("__META_DESCRIPTION__", APP_META_DESCRIPTION)
        .replace("__THEME_COLOR__", THEME_COLOR_META)
        .replace("__V_LABEL__", f"v{APP_VERSION}")
        .replace("__FSC_REQ_OPTIONS__", fsc_req_js)
        .replace("__FSC_CLAIM_DEFAUT__", FSC_CLAIM_DEFAUT)
        .replace("/*__FSC_LABEL__*/", FSC_LABEL_SCRIPT_BLOCK)
    )
    return HTMLResponse(content=html)


PLANNING_HTML = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="description" content="__META_DESCRIPTION__">
<meta name="theme-color" content="__THEME_COLOR__">
<link rel="icon" type="image/png" sizes="512x512" href="/static/mys_icon_512.png">
<link rel="apple-touch-icon" href="/static/mys_icon_180.png">
<link rel="icon" type="image/png" sizes="192x192" href="/static/mys_icon_192.png">
<title>__PLANNING_TITLE__</title>
<script src="https://cdn.sheetjs.com/xlsx-0.20.3/package/dist/xlsx.full.min.js"></script>
<link rel="stylesheet" href="/static/support_widget.css">
<link rel="stylesheet" href="/static/mysifa_theme.css?v=__V_LABEL__">
<link rel="stylesheet" href="/static/mysifa_user_chip.css">
<link rel="stylesheet" href="/static/mysifa_sidebar.css?v=__V_LABEL__">
<link rel="stylesheet" href="/static/planning_stock_matiere.css?v=10">
<link rel="stylesheet" href="/static/motion.css">
<!-- Cette feuille n'avait aucun cache-buster : une modification n'arrivait
     jamais sur un poste qui l'avait deja chargee. -->
<link rel="stylesheet" href="/static/mysifa_myprod_shell.css?v=__V_LABEL__-pmem13-mob1-msb1">
<style>
*,*::before,*::after{margin:0;padding:0;box-sizing:border-box}
/* tokens : static/mysifa_theme.css — ici, seulement les écarts */
:root{--blue:#38bdf8;--purple:#a78bfa;--mono:ui-monospace,'Cascadia Code',monospace;--sans:'Segoe UI',system-ui,sans-serif;--bg-dark:#080c12;--border2:#334155;--dim:#cbd5e1;--green:var(--success);--red:var(--danger);--amber:var(--warn);--slot-l1:#1e293b;--slot-l2:#334155;--slot-l3:#475569;--slot-l1-h:#020617;--slot-l2-h:#0f172a;--slot-l3-h:#1e293b;--tip-k:#cbd5e1;--tip-v:#f1f5f9;--tip-lbl:#e2e8f0;--fd-label:#e2e8f0;}
body.light{--blue:#0ea5e9;--purple:#7c3aed;--bg-dark:#e2e8f0;--border2:#cbd5e1;--dim:#64748b;--slot-l1:#0f172a;--slot-l2:#1e293b;--slot-l3:#334155;--slot-l1-h:#020617;--slot-l2-h:#0f172a;--slot-l3-h:#1e293b;--tip-k:#475569;--tip-v:#0f172a;--tip-lbl:#334155;--fd-label:#334155;}
/* Boutons d'en-tête de la fenêtre dossier : icône + libellé, même gabarit. */
.dossier-hdr-btn{display:flex;align-items:center;gap:6px;height:36px;padding:0 12px;
  border-radius:6px;border:1.5px solid var(--border2);background:var(--card);
  color:var(--text2);font-size:12px;font-weight:600;cursor:pointer;
  font-family:inherit;white-space:nowrap;flex-shrink:0;max-width:220px;
  transition:border-color .15s,color .15s,background .15s}
.dossier-hdr-btn span{overflow:hidden;text-overflow:ellipsis}
.dossier-hdr-btn:hover{border-color:var(--accent);color:var(--accent);background:var(--bg)}
.dossier-hdr-btn.is-rouge{border-color:var(--danger);color:var(--danger)}
.dossier-hdr-btn.is-orange{border-color:var(--warn);color:var(--warn)}
.dossier-hdr-btn.is-vert{border-color:var(--success);color:var(--success)}
body{font-family:var(--sans);background:var(--bg);color:var(--text);min-height:100vh}
::-webkit-scrollbar{width:6px}::-webkit-scrollbar-track{background:var(--bg)}::-webkit-scrollbar-thumb{background:var(--border);border-radius:3px}
/* Sidebar / logo / nav-btn / topbar / responsive : déplacés dans mysifa_myprod_shell.css (PR 1 « unifier MyProd »). */
.tip-cols{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:8px}
.tip-col-hdr{font-size:11px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;color:var(--accent);margin-bottom:8px;padding-bottom:5px;border-bottom:1.5px solid var(--accent)}
@media (max-width:540px){.tip-cols{grid-template-columns:1fr}}
/* Infobulle en quatre sections : deux colonnes, deux rangées. Les valeurs
   longues (frontal, conditionnement) passent à la ligne au lieu d'élargir. */
.tip:has(.tip-quad){max-width:min(640px,calc(100vw - 32px))}
.tip-quad{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 20px;margin-top:8px}
.tip-quad .tip-grid{padding-top:0;border-top:none}
.tip-quad .tip-grid .v{font-family:inherit;font-weight:600;overflow-wrap:anywhere}
.tip-v-fort{color:var(--accent)!important}
.tip-v-alerte{color:var(--danger)!important;font-weight:700}
.tip-vide{font-size:11px;color:var(--muted);font-style:italic}
.tip-devis-pt{display:inline-block;width:8px;height:8px;border-radius:50%;margin-left:6px;vertical-align:middle}
.tip-devis-rouge{background:var(--danger)}
.tip-devis-orange{background:var(--warn)}
.tip-devis-vert{background:var(--success)}
.tip-devis-lib{font-size:10px;font-weight:700;color:var(--warn);margin-left:5px;text-transform:none;letter-spacing:0}
@media (max-width:1100px){.tip-quad{gap:10px 14px}.tip-quad .tip-grid{font-size:10.5px}}
/* Infobulle posée sur la page : fixe, au-dessus de tout, jamais plus haute
   que l'écran. Version resserrée quand l'écran est bas. */
.tip.tip-ecran{position:fixed;z-index:9500;max-height:calc(100vh - 16px);overflow:hidden}
.tip.tip-serre{padding:10px 14px}
.tip.tip-serre .tip-hdr{margin-bottom:6px}
.tip.tip-serre .tip-quad{gap:8px 16px;margin-top:4px}
.tip.tip-serre .tip-col-hdr{margin-bottom:4px;padding-bottom:3px;font-size:10px}
.tip.tip-serre .tip-grid{gap:3px 10px;font-size:10.5px}
.tip.tip-serre .tip-exig,.tip.tip-serre .tip-annule{margin-top:6px;padding:5px 8px}
/* Fenêtre devis du planning : par-dessus la fiche dossier (z 1000). */
.dvp-voile{position:fixed;inset:0;z-index:9100;background:rgba(0,0,0,.45);
  display:flex;align-items:center;justify-content:center;padding:16px}
.dvp-boite{width:100%;max-width:600px;max-height:calc(100vh - 32px);overflow-y:auto;
  background:var(--card);border:1px solid var(--border2);border-radius:16px;padding:20px 22px;
  box-shadow:0 24px 64px rgba(0,0,0,.45)}
.dvp-attente{padding:28px;text-align:center;color:var(--muted);font-size:13px}
.dvp-tete{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:12px}
.dvp-titre{font-size:17px;font-weight:800;color:var(--text)}
.dvp-sous{font-size:12px;color:var(--muted);margin-top:3px}
.dvp-fermer{width:36px;height:36px;border-radius:10px;border:1px solid var(--border2);background:var(--bg);
  color:var(--text2);font-size:20px;line-height:1;cursor:pointer;flex-shrink:0;font-family:inherit}
.dvp-etat{display:flex;align-items:center;gap:10px;flex-wrap:wrap;font-size:13px;font-weight:600;
  padding:12px 14px;border-radius:10px;margin-bottom:14px;border:1px solid var(--border2);background:var(--bg)}
.dvp-etat-lib{flex:1;min-width:160px}
.dvp-doute{display:block;margin-top:2px;font-size:12px;font-weight:400;color:var(--text)}
.dvp-pt{width:9px;height:9px;border-radius:50%;flex-shrink:0;background:var(--muted)}
.dvp-etat.is-rouge{color:var(--danger);border-color:var(--danger)}
.dvp-etat.is-rouge .dvp-pt{background:var(--danger)}
.dvp-etat.is-orange{color:var(--warn);border-color:var(--warn)}
.dvp-etat.is-orange .dvp-pt{background:var(--warn)}
.dvp-etat.is-vert{color:var(--success);border-color:var(--success)}
.dvp-etat.is-vert .dvp-pt{background:var(--success)}
.dvp-actions{display:flex;gap:8px}
.dvp-btn{padding:7px 12px;border-radius:8px;border:1px solid var(--border2);background:var(--card);
  color:var(--text2);font-size:12.5px;font-weight:600;cursor:pointer;font-family:inherit;white-space:nowrap}
.dvp-btn:hover{border-color:var(--accent);color:var(--accent)}
.dvp-btn-plein{background:var(--accent);border-color:var(--accent);color:white}
.dvp-btn-plein:hover{color:white;filter:brightness(1.05)}
.dvp-btn-danger{color:var(--danger);border-color:var(--danger)}
.dvp-btn-danger:hover{color:var(--danger);border-color:var(--danger);background:var(--bg)}
.dvp-courant{display:flex;align-items:center;gap:10px;padding:12px 14px;border-radius:10px;
  border:1px solid var(--border2);background:var(--bg);margin-bottom:10px}
.dvp-courant-txt{flex:1;min-width:0}
.dvp-cherche{display:flex;align-items:center;gap:10px;padding:0 12px;border:1px solid var(--border2);
  border-radius:10px;background:var(--card);color:var(--muted)}
.dvp-cherche:focus-within{border-color:var(--accent)}
.dvp-cherche input{flex:1;min-width:0;border:0;outline:none;background:transparent;color:var(--text);
  font-size:14px;padding:11px 0;font-family:inherit}
.dvp-liste{display:flex;flex-direction:column;gap:4px;margin-top:8px;padding:6px;
  border:1px solid var(--border2);border-radius:10px;max-height:min(360px,45vh);overflow-y:auto}
.dvp-liste-t{font-size:11px;font-weight:700;color:var(--text2);text-transform:uppercase;letter-spacing:.5px;padding:6px 10px 2px}
.dvp-vide{font-size:13px;color:var(--muted);padding:12px}
.dvp-item{display:flex;flex-direction:column;gap:4px;text-align:left;width:100%;padding:11px 14px;
  border-radius:8px;border:1px solid transparent;background:transparent;cursor:pointer;font-family:inherit}
.dvp-item:hover{background:var(--accent-bg);border-color:var(--accent)}
.dvp-item.is-lie{border-color:var(--accent)}
.dvp-item.is-rejete{opacity:.55}
.dvp-item-tete{display:flex;align-items:center;gap:10px;min-width:0}
.dvp-client{font-size:15px;font-weight:700;color:var(--text);flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dvp-details{font-size:13px;color:var(--text2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dvp-criteres{display:flex;flex-wrap:wrap;gap:2px 12px;font-size:12px;color:var(--text2)}
.dvp-criteres .is-ok{color:var(--success)}
.dvp-criteres .is-non{color:var(--danger)}
.dvp-criteres .is-inconnu{color:var(--muted)}
.dvp-tag{font-size:10px;font-weight:700;color:var(--accent);text-transform:uppercase;letter-spacing:.04em}
.dvp-tag.is-rejete{color:var(--danger)}
.dvp-score{font-size:12px;font-weight:700;padding:2px 8px;border-radius:10px;font-variant-numeric:tabular-nums;flex-shrink:0}
.dvp-score.is-fort{color:var(--success)}
.dvp-score.is-moyen{color:var(--warn)}
.dvp-score.is-nul{color:var(--muted)}
.dvp-score.is-contraire{color:var(--danger)}
.dvp-pied{display:flex;justify-content:flex-end;margin-top:14px}
@media (max-width:560px){
  .dvp-voile{align-items:flex-end;padding:0}
  .dvp-boite{border-radius:16px 16px 0 0;max-height:88vh;padding-bottom:calc(16px + env(safe-area-inset-bottom,0px))}
  .dvp-actions{width:100%}.dvp-actions .dvp-btn{flex:1;min-height:40px}
}
/* Panneau du bas (téléphone) : les mêmes sections, repliables. */
.rd-voile{position:fixed;inset:0;z-index:9000;background:rgba(0,0,0,.45);
  display:flex;align-items:flex-end;justify-content:center}
.rd-feuille{width:100%;max-width:560px;max-height:85vh;overflow-y:auto;
  background:var(--card);border-radius:16px 16px 0 0;padding:8px 16px 16px;
  padding-bottom:calc(16px + env(safe-area-inset-bottom,0px));
  box-shadow:0 -12px 40px rgba(0,0,0,.35);animation:rdMonte .18s ease}
@keyframes rdMonte{from{transform:translateY(24px);opacity:.6}to{transform:none;opacity:1}}
.rd-poignee{width:40px;height:4px;border-radius:2px;background:var(--border2);margin:2px auto 10px}
.rd-tete{display:flex;align-items:center;gap:10px;margin-bottom:10px}
.rd-barre{width:6px;align-self:stretch;min-height:36px;border-radius:3px;flex-shrink:0}
.rd-titres{flex:1;min-width:0}
.rd-client{font-size:16px;font-weight:800;color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.rd-ref{font-size:12px;color:var(--muted);font-family:var(--mono);margin-top:2px}
.rd-fermer{width:36px;height:36px;border-radius:10px;border:1px solid var(--border2);
  background:var(--bg);color:var(--text2);font-size:20px;line-height:1;cursor:pointer;flex-shrink:0}
.rd-sec{border:1px solid var(--border2);border-radius:10px;margin-top:8px;background:var(--bg)}
.rd-sec summary{list-style:none;display:flex;align-items:center;gap:10px;
  padding:12px 14px;cursor:pointer;min-height:44px;box-sizing:border-box}
.rd-sec summary::-webkit-details-marker{display:none}
.rd-sec summary::after{content:"";width:8px;height:8px;border-right:2px solid var(--muted);
  border-bottom:2px solid var(--muted);transform:rotate(45deg);flex-shrink:0;margin-left:auto;transition:transform .15s}
.rd-sec[open] summary::after{transform:rotate(-135deg)}
.rd-sec-t{font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;color:var(--accent);white-space:nowrap}
.rd-sec-r{font-size:12.5px;color:var(--text2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.rd-sec[open] .rd-sec-r{display:none}
.rd-sec-c{padding:0 14px 12px}
.rd-sec-c .tip-grid{font-size:13px;padding-top:0;border-top:none;gap:8px 14px}
.rd-sec-c .tip-grid .v{font-family:inherit;font-weight:600;overflow-wrap:anywhere}
.rd-feuille .tip-exig{margin:0 0 4px}
.rd-actions{margin-top:14px}
.rd-actions .btn{width:100%;min-height:46px}
.planning-container{max-width:1400px;margin:0 auto}

/* Contact support (messagerie interne) */
.contact-ov{position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:950;display:flex;align-items:center;justify-content:center;padding:18px}
.contact-box{width:100%;max-width:560px;background:var(--card);border:1px solid var(--border);border-radius:16px;padding:18px 18px 16px;box-shadow:0 24px 64px rgba(0,0,0,.4);position:relative}
.contact-box h3{font-size:16px;font-weight:800;margin:0 0 12px;padding-right:34px}
.contact-close{position:absolute;top:14px;right:14px;width:32px;height:32px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--muted);cursor:pointer;display:flex;align-items:center;justify-content:center;font-size:18px;line-height:1}
.contact-close:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}
.contact-box label{display:block;font-size:10px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;margin:10px 0 4px}
.contact-box input,.contact-box textarea{width:100%;background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:10px 12px;color:var(--text);font-size:13px;font-family:inherit;outline:none}
.contact-box textarea{min-height:140px;resize:vertical}
.contact-box input:focus,.contact-box textarea:focus{border-color:var(--accent)}
.contact-actions{display:flex;gap:10px;justify-content:flex-end;margin-top:14px}
.btn-sec{background:transparent;border:1px solid var(--border);color:var(--muted);border-radius:12px;
  padding:12px 14px;font-size:13px;font-weight:700;cursor:pointer;font-family:inherit;transition:box-shadow .2s,border-color .15s,color .15s,filter .15s}
.btn-sec:hover{box-shadow:0 0 0 1px color-mix(in srgb,var(--accent,#22d3ee) 32%,transparent),0 0 20px color-mix(in srgb,var(--accent,#22d3ee) 20%,transparent);border-color:color-mix(in srgb,var(--accent,#22d3ee) 45%,transparent);color:var(--accent)}
.btn-sec:active{transform:translateY(1px)}
.btn-ghost{background:transparent;border:1px solid var(--border);border-radius:8px;padding:9px 14px;font-size:12px;font-weight:600;
  color:var(--text2);cursor:pointer;font-family:inherit;transition:border-color .15s,color .15s,box-shadow .2s,transform .05s}
.btn-ghost:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg);
  box-shadow:0 0 0 1px color-mix(in srgb,var(--accent,#22d3ee) 22%,transparent),0 0 18px color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)}
.btn-ghost:active{transform:translateY(1px)}
.btn{background:var(--accent);color:var(--bg);border:none;border-radius:12px;padding:12px 16px;font-size:13px;font-weight:800;cursor:pointer;font-family:inherit}
.btn:disabled{opacity:.7;cursor:not-allowed}
.btn:hover{filter:brightness(1.05)}

.header{padding:0 0 20px;margin-bottom:4px;border-bottom:1px solid var(--border);display:flex;align-items:center;
  justify-content:space-between;flex-wrap:wrap;gap:12px}
.h-left{display:flex;align-items:center;gap:16px}
.m-title{font-size:22px;font-weight:700;color:var(--text)}
.m-sel{
  font-size:14px;font-weight:800;color:var(--text);
  font-family:var(--mono);
  background:var(--card);border:1px solid var(--border2);border-radius:12px;
  padding:10px 12px;cursor:pointer;outline:none;
  transition:all .15s;max-width:min(520px,72vw)
}
.m-sel:hover{border-color:var(--accent);background:var(--accent-bg)}
.m-sel:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)}
.m-sel option{background:var(--card);color:var(--text)}
.m-sub{font-size:12px;color:var(--muted)}
.h-right{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.gear-btn{
  width:36px;height:36px;border-radius:10px;display:inline-flex;align-items:center;justify-content:center;
  border:1px solid var(--border2);background:var(--card);color:var(--dim);cursor:pointer;
  transition:all .15s;font-size:16px;line-height:1
}
.gear-btn:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}
.cmt-del-btn{color:var(--danger)!important;border-color:rgba(248,113,113,.35)!important}
.cmt-del-btn:hover{border-color:var(--danger)!important;color:var(--danger)!important;background:rgba(248,113,113,.12)!important}
.reset-days-btn{
  height:36px;border-radius:10px;display:inline-flex;align-items:center;justify-content:center;
  padding:0 12px;gap:8px;
  border:1px solid rgba(248,113,113,.35);
  background:rgba(248,113,113,.10);
  color:rgba(248,113,113,.95);
  cursor:pointer;font-size:12px;font-family:var(--mono);font-weight:700;
  transition:all .15s;line-height:1;white-space:nowrap
}
.reset-days-btn:hover{border-color:rgba(248,113,113,.55);background:rgba(248,113,113,.16)}
.reset-days-btn:active{transform:translateY(1px)}

.sat-tog{display:flex;align-items:center;gap:10px;padding:8px 16px;border-radius:10px;cursor:pointer;
  border:1px solid var(--border2);background:var(--card);transition:all .3s;user-select:none}
.sat-tog.on{background:#1a1a3a;border-color:rgba(124,58,237,.4)}
.track{width:38px;height:20px;border-radius:10px;position:relative;background:#3a3a5a;transition:background .3s}
.sat-tog.on .track{background:var(--purple)}
.thumb{width:16px;height:16px;border-radius:50%;background:#fff;position:absolute;top:2px;left:2px;
  transition:left .3s;box-shadow:0 1px 4px rgba(0,0,0,.3)}
.sat-tog.on .thumb{left:20px}
.sat-lbl{font-size:12px;font-weight:600;font-family:var(--mono);color:#6b7280;transition:color .3s}
.sat-tog.on .sat-lbl{color:#c4b5fd}

.badge{padding:8px 16px;border-radius:10px;font-size:13px;font-family:var(--mono)}
.badge-run{background:#0f2a1a;border:1px solid #166534;color:#86efac;display:flex;align-items:center;gap:8px}
body.light .badge-run{background:rgba(16,185,129,.14);border-color:#059669;color:#047857}
.badge-run .dot{width:8px;height:8px;border-radius:50%;background:var(--green);animation:pulse 2s infinite}
.badge-info{background:var(--card);border:1px solid var(--border2);color:var(--dim)}

.sec{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:24px;margin-bottom:28px}
.sec-hdr{display:flex;align-items:center;justify-content:space-between;margin-bottom:20px;flex-wrap:wrap;gap:12px}
.sec-title{font-size:16px;font-weight:600;color:var(--text2)}

.wk-nav{display:flex;gap:0;align-items:center}
.wk-nav button{padding:6px 12px;background:var(--card);border:1px solid var(--border2);
  color:var(--dim);cursor:pointer;font-size:14px;font-family:var(--mono)}
.wk-nav button:first-child{border-radius:8px 0 0 8px}
.wk-nav button:last-child{border-radius:0 8px 8px 0}
.wk-nav button:hover{background:var(--border)}
.wk-nav .today{padding:6px 16px;font-size:12px}

.wk-lbl{font-size:13px;font-weight:600;font-family:var(--mono);margin-bottom:8px}
.wk-lbl.cur{color:var(--blue)}.wk-lbl.nxt{color:var(--dim)}
.tl-wrap{position:relative;margin-bottom:16px}
.dh{display:flex;margin-bottom:4px}
.dh-cell{text-align:center;padding:6px 0;font-size:12px;font-weight:600;font-family:var(--mono);
  color:var(--muted);border-bottom:1px solid var(--border)}
.dh-cell.today{color:var(--blue);border-bottom:2px solid var(--accent)}
.dh-cell.sat{color:#c084fc;border-bottom:2px solid rgba(124,58,237,.3)}
.dh-cell small{display:block;font-size:10px;opacity:.6;margin-top:2px}
.dh-hours-btn{display:block;margin:2px auto 0;padding:2px 8px;border-radius:6px;border:1px solid var(--border2);
  background:transparent;color:var(--muted);font-size:10px;font-family:var(--mono);cursor:pointer;opacity:.85;transition:all .15s}
.dh-hours-btn:hover{color:var(--accent);border-color:var(--accent);background:var(--accent-bg);opacity:1}
.tl-bar{position:relative;height:84px;background:var(--bg-dark);border-radius:8px;
  border:1px solid var(--border);overflow:visible}
.d-bg{position:absolute;top:0;bottom:0;z-index:1;pointer-events:none}
.d-bg.a0{background:rgba(148,163,184,.02)}
.d-bg.a1{background:rgba(148,163,184,.16)}
body.light .d-bg.a0{background:rgba(2,6,23,.015)}
body.light .d-bg.a1{background:rgba(2,6,23,.085)}
.d-sep{position:absolute;top:0;bottom:0;width:2px;background:rgba(148,163,184,.45);z-index:2;pointer-events:none}
body.light .d-sep{background:rgba(71,85,105,.35)}
.d-sep::after{content:'';position:absolute;top:0;bottom:0;left:-6px;width:14px;background:linear-gradient(90deg,color-mix(in srgb,var(--accent,#22d3ee) 0%,transparent),color-mix(in srgb,var(--accent,#22d3ee) 8%,transparent),color-mix(in srgb,var(--accent,#22d3ee) 0%,transparent));opacity:.35}
.slot{position:absolute;top:8px;bottom:8px;border-radius:6px;display:flex;align-items:center;
  justify-content:center;cursor:pointer;transition:all .15s;overflow:visible;padding:3px 6px}
.slot[draggable="true"]{cursor:grab}
.slot[draggable="true"]:active{cursor:grabbing}
.slot-resize-handle{position:absolute;right:-10px;top:2px;bottom:2px;width:36px;box-sizing:border-box;cursor:ew-resize;display:flex;
  align-items:center;justify-content:center;opacity:0;transition:opacity .15s;z-index:10}
.slot-resize-handle:active{cursor:ew-resize}
.slot:hover .slot-resize-handle,.slot-resize-handle:hover{opacity:1}
.slot-resize-handle::after{content:'⇔';font-size:17px;font-weight:700;line-height:1;color:rgba(255,255,255,.88);pointer-events:none}
body.light .slot-resize-handle::after{color:rgba(30,41,59,.85)}
.slot-resize-preview{position:absolute;top:4px;right:34px;background:var(--card);border:1px solid var(--border2);
  border-radius:4px;padding:2px 7px;font-size:11px;color:var(--text);white-space:nowrap;pointer-events:none;z-index:100}
.slot.slot-termine-movable{cursor:grab}
.slot.slot-termine-movable:active{cursor:grabbing}
.p-toast{position:fixed;bottom:22px;right:22px;z-index:20000;max-width:min(420px,92vw);padding:11px 16px;border-radius:10px;
  font-size:13px;font-weight:600;box-shadow:0 10px 36px rgba(0,0,0,.45);border:1px solid var(--border2);animation:p-toast-in .2s ease}
.p-toast.success{background:rgba(34,197,94,.14);color:var(--ok, #22c55e)}
.p-toast.danger{background:rgba(248,113,113,.14);color:var(--danger)}
.p-toast.info{background:rgba(56,189,248,.12);color:var(--accent)}
@keyframes p-toast-in{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:translateY(0)}}
.slot:hover{top:5px;bottom:5px;z-index:20}
.slot-inner{display:flex;flex-direction:column;align-items:center;justify-content:center;line-height:1.15;
  text-align:center;max-width:100%;pointer-events:none}
.slot .line1{font-size:13px;color:var(--slot-l1);font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.slot .line2{font-size:10px;font-weight:600;color:var(--slot-l2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.slot .line3{font-size:9px;font-weight:500;color:var(--slot-l3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%;margin-top:1px}
.slot:hover .line1{color:var(--slot-l1-h)}
.slot:hover .line2{color:var(--slot-l2-h)}
.slot:hover .line3{color:var(--slot-l3-h)}
.slot:hover .line1,.slot:hover .line2,.slot:hover .line3{text-shadow:0 0 1px rgba(255,255,255,.85),0 1px 2px rgba(0,0,0,.12)}
body.light .slot:hover .line1,body.light .slot:hover .line2,body.light .slot:hover .line3{text-shadow:0 1px 1px rgba(255,255,255,.9),0 0 1px rgba(0,0,0,.08)}
.slot-vert-txt{font-size:9px;font-weight:700;color:var(--slot-l1);overflow:hidden;max-height:100%;pointer-events:none;white-space:nowrap}
.slot:hover .slot-vert-txt{color:var(--slot-l1-h);text-shadow:0 0 1px rgba(255,255,255,.85),0 1px 2px rgba(0,0,0,.12)}
.slot .line-exig{display:block;width:calc(100% - 4px);max-width:100%;margin-top:4px;padding:3px 5px;border-radius:5px;
  background:#fef08a;color:#713f12;font-size:10px;font-weight:800;line-height:1.25;text-align:center;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;border:1.5px solid #eab308;
  box-shadow:0 1px 4px rgba(0,0,0,.35);letter-spacing:.2px}
body.light .slot .line-exig{background:#fef9c3;color:#713f12;border-color:#ca8a04}
.slot .line-no-of{display:block;width:calc(100% - 4px);max-width:100%;margin-top:4px;padding:3px 5px;border-radius:5px;
  font-size:10px;font-style:italic;color:var(--muted);background:rgba(148,163,184,.12);
  border:1px solid rgba(148,163,184,.25);text-align:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:500}
/* Dossier annule en production : signal fort, visible d'un coup d'oeil sur
   la timeline. On passe par border + box-shadow (et pas outline) pour ne
   pas entrer en conflit avec le surlignage de recherche, qui utilise
   outline. Les !important battent le style inline du slot (border/shadow
   couleur machine) : c'est voulu, l'annulation prime sur la couleur. */
.slot.slot-annule{border:2px solid #ef4444!important;
  box-shadow:0 0 0 2px rgba(239,68,68,.55),0 3px 14px rgba(239,68,68,.5)!important;z-index:9}
.slot.slot-annule:hover{box-shadow:0 0 0 3px rgba(239,68,68,.85),0 5px 20px rgba(239,68,68,.62)!important}
body.light .slot.slot-annule{border-color:#dc2626!important;
  box-shadow:0 0 0 2px rgba(220,38,38,.45),0 3px 14px rgba(220,38,38,.38)!important}
/* Relance après annulation : le cadre rouge clignote tant qu'elle reste à
   placer. Le clignotement passe par outline : border et box-shadow sont en
   !important ci-dessous, et une déclaration !important bat une animation. */
.slot.slot-annule{outline:3px solid var(--danger);outline-offset:1px;animation:relanceClign 1.4s ease-in-out infinite}
@keyframes relanceClign{0%,100%{outline-color:var(--danger)}50%{outline-color:transparent}}
.perf-eco .slot.slot-annule,.reduce-anim .slot.slot-annule{animation:none}
.slot .line-relance{display:block;width:calc(100% - 4px);max-width:100%;margin-top:4px;padding:3px 5px;border-radius:5px;
  background:var(--danger);color:white;font-size:10px;font-weight:800;line-height:1.25;text-align:center;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tr.tr-relance-annul{outline:2px solid var(--danger);outline-offset:-2px;animation:relanceLigne 1.4s ease-in-out infinite}
@keyframes relanceLigne{0%,100%{outline-color:var(--danger)}50%{outline-color:transparent}}
.perf-eco .tr.tr-relance-annul,.reduce-anim .tr.tr-relance-annul{animation:none}
.tr-relance{display:inline-block;margin-top:2px;font-size:9px;font-weight:800;padding:2px 6px;border-radius:4px;
  background:var(--danger);color:white;white-space:nowrap}
.badge-annule{background:#ef4444;color:#fff;font-size:10px;font-weight:800;
  padding:1px 6px;border-radius:4px;margin-left:4px;vertical-align:middle;letter-spacing:.4px;
  text-transform:uppercase;border:1px solid rgba(255,255,255,.35);
  box-shadow:0 1px 4px rgba(239,68,68,.55)}
body.light .badge-annule{background:#dc2626;color:#fff;border-color:rgba(255,255,255,.5)}
.tip-annule{margin-top:10px;padding:8px 10px;border-radius:8px;background:rgba(248,113,113,.16);
  border:1.5px solid var(--danger);font-size:12px;font-weight:700;color:var(--danger);line-height:1.4}
.tip-annule .k{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.5px;color:var(--text2);margin-bottom:4px;font-weight:600}
.tip-exig{margin-top:10px;padding:8px 10px;border-radius:8px;background:rgba(251,191,36,.18);border:1.5px solid var(--warn);
  font-size:12px;font-weight:700;color:var(--warn);line-height:1.4}
.tip-gel{margin-top:8px;margin-bottom:8px;padding:8px 10px;border-radius:8px;background:var(--bg);border-left:3px solid var(--warn);
  font-size:12px;color:var(--text2);line-height:1.45}
.tip-gel .k{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.5px;color:var(--warn);margin-bottom:3px;font-weight:700}
.tip-conc{margin-top:8px;margin-bottom:8px;padding:8px 10px;border-radius:8px;background:var(--bg);border-left:3px solid var(--danger);
  font-size:12px;color:var(--text2);line-height:1.45}
.tip-conc .k{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.5px;color:var(--danger);margin-bottom:3px;font-weight:700}
.tip-conc table{border-collapse:collapse;margin-top:2px}
.tip-conc td{padding:1px 10px 1px 0;font-size:12px;vertical-align:top}
.tip-conc td.l{color:var(--muted);font-weight:600}
.tip-conc td.of{color:var(--danger);font-weight:700}
.tip-exig .k{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.5px;color:var(--text2);margin-bottom:4px;font-weight:600}
.tip-alerte{margin-top:8px;margin-bottom:8px;padding:8px 10px;border-radius:8px;background:var(--bg);border-left:3px solid var(--danger);
  font-size:12px;color:var(--text2);line-height:1.45}
.tip-alerte .k{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.5px;color:var(--danger);margin-bottom:3px;font-weight:700}
.tip-alerte .n{margin-top:5px}
.tip-alerte .n:first-of-type{margin-top:0}
.tip-alerte .t{color:var(--text);font-weight:600;white-space:pre-wrap}
.tip-alerte .m{font-size:11px;color:var(--muted)}
.tip-alerte a{color:var(--accent);font-weight:600;text-decoration:none}
.tip-alerte a:hover{text-decoration:underline}
.now-l{position:absolute;top:0;bottom:0;width:2px;background:var(--red);z-index:15;box-shadow:0 0 8px var(--red)}
.now-d{position:absolute;top:-4px;left:-4px;width:10px;height:10px;border-radius:50%;background:var(--red)}

.tip{position:absolute;z-index:100;background:var(--card);border:1px solid var(--border2);border-radius:12px;padding:14px 18px;
  min-width:240px;max-width:520px;pointer-events:none;animation:tipIn .15s ease;
  box-shadow:0 12px 40px rgba(0,0,0,.6)}
.tip:has(.tip-cols){max-width:600px}
/* Survol « OF et fiches » : aperçu de l'OF (PDF), haut comme l'écran le permet. */
.tip.tip-of{width:min(620px,46vw);max-width:none;padding:12px 14px}
.pco-tip-etat{display:flex;flex-direction:column;gap:6px;padding:8px 10px;border-radius:8px;background:var(--bg);margin-bottom:10px;font-size:12px}
.pco-tip-txt{font-weight:700;color:var(--text)}
.pco-tip-etat.psm-manque .pco-tip-txt{color:var(--danger)}
.pco-tip-etat.psm-juste .pco-tip-txt{color:var(--warn)}
.pco-tip-etat.psm-ok .pco-tip-txt{color:var(--success)}
.pco-tip-docs{display:flex;align-items:center;gap:16px;color:var(--text2);font-weight:600}
.pco-tip-doc{display:inline-flex;align-items:center;gap:6px}
.pco-tip-docs .pco-seg{display:inline-block;width:18px;height:4px;border-radius:2px;flex:none}
.pco-tip-pdf{position:relative;height:min(760px,calc(100vh - 190px));border:1px solid var(--border);border-radius:8px;overflow:hidden;background:var(--bg)}
.pco-tip-attente{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:12px;color:var(--muted)}
.pco-tip-iframe{position:absolute;inset:0;width:100%;height:100%;border:none;background:white}
.pco-tip-vide{padding:18px 10px;font-size:12px;color:var(--muted);text-align:center}
.tip-hdr{display:flex;align-items:center;gap:10px;margin-bottom:10px}
.tip-bar{width:6px;height:32px;border-radius:3px;flex-shrink:0}
.tip-ref{font-size:13px;font-weight:700;color:var(--text);font-family:var(--mono)}
.tip-lbl{font-size:12px;color:var(--tip-lbl);margin-top:2px;font-weight:500}
.tip-grid{display:grid;grid-template-columns:auto 1fr;gap:6px 12px;font-size:11px;
  border-top:1px solid var(--border2);padding-top:10px;align-items:start}
.tip-grid .k{color:var(--tip-k);font-weight:600;white-space:nowrap;padding-top:1px}
.tip-grid .v{color:var(--tip-v);font-family:var(--mono);font-weight:500;
  word-wrap:break-word;overflow-wrap:anywhere;line-height:1.45}
/* Vue 2 colonnes : font standard pour les phrases longues (Conditionnement…) */
.tip-cols .tip-grid .v{font-family:inherit;font-weight:600}
.tip-cols .tip-grid{padding-top:0;border-top:none}
.tip-livraison{margin-top:8px;padding:4px 0 2px;font-size:12px;color:var(--text);font-weight:600;line-height:1.35}
.tip-livraison+.tip-grid{border-top:none;padding-top:6px}

.cmt-btn{display:inline-flex;align-items:center;justify-content:center;padding:3px 6px;border-radius:6px;
  border:1px solid var(--border2);background:transparent;color:var(--muted);cursor:pointer;flex-shrink:0;transition:all .15s}
.cmt-btn:hover,.cmt-btn.has-cmt{color:var(--accent);border-color:var(--accent);background:var(--accent-bg)}
.cmt-dot{display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--accent);margin-left:4px;vertical-align:middle}
.wk-lbl.has-cmt,.dh-cell.has-cmt .dh-date-lbl{color:var(--accent)}
.wk-hdr-row{display:flex;align-items:flex-start;gap:8px;margin-bottom:8px}
.wk-hdr-actions{display:flex;align-items:center;gap:6px;flex-shrink:0;height:28px}
.wk-hdr-text{flex:1;min-width:0;display:flex;flex-direction:column;align-items:flex-start;text-align:left;justify-content:center;min-height:28px}
.wk-hdr-text--solo{align-items:flex-start;text-align:left;justify-content:center}
.wk-hdr-text--solo .wk-lbl{width:100%;text-align:left;margin-bottom:0}
.wk-hdr-row.has-wk-cmt .wk-hdr-text{align-items:flex-start;text-align:left;min-height:0;justify-content:flex-start}
.wk-hdr-row.has-wk-cmt .wk-lbl{margin:0;line-height:1.35;width:100%;text-align:left}
.cal-cmt-text{color:var(--blue);font-weight:700;font-size:11px;line-height:1.35;word-break:break-word;max-width:100%}
.wk-hdr-text .wk-cmt-text{text-align:left;margin:2px 0 0;padding:0;width:100%}
.dh-cell .cal-cmt-text,.day-cmt-text{text-align:center}
.day-cmt-text{padding:3px 6px 5px;width:100%}

.legend{display:flex;flex-wrap:wrap;gap:12px;margin-top:16px;padding-top:16px;border-top:1px solid var(--border)}
.lg-i{display:flex;align-items:center;gap:6px;font-size:11px;color:var(--dim)}
.lg-d{width:14px;height:14px;border-radius:4px;cursor:pointer;transition:transform .15s,box-shadow .15s;flex-shrink:0;border:1.5px solid rgba(148,163,184,.35)}
.lg-d:hover{transform:scale(1.3);box-shadow:0 0 0 2px rgba(255,255,255,.5)}
body.light .lg-d{border-color:rgba(71,85,105,.3)}
.lg-i span{font-family:var(--mono)}
/* ── Planning tab nav ── */
.planning-tab-nav{
  display:inline-flex;border:1px solid var(--border);border-radius:10px;
  overflow:hidden;background:var(--bg);
}
.planning-tab-btn{
  width:auto;min-width:72px;padding:7px 12px 5px;display:flex;flex-direction:row;
  align-items:center;gap:6px;background:none;border:none;cursor:pointer;
  font-family:inherit;font-size:12px;font-weight:700;
  text-transform:uppercase;letter-spacing:.3px;color:var(--muted);
  transition:color .15s,background .15s;
}
.planning-tab-btn+.planning-tab-btn{border-left:1px solid var(--border)}
.planning-tab-btn.active{color:var(--accent);background:var(--accent-bg)}
.planning-tab-btn:hover:not(.active){color:var(--text2);background:rgba(255,255,255,.04)}
.planning-tab-btn svg{opacity:.65}
.planning-tab-btn.active svg{opacity:1}
/* ── OF panel ── */
.planning-of-panel{flex:1;display:flex;flex-direction:column;min-height:0;overflow:hidden;padding:16px 20px}
.planning-of-toolbar{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 14px;border-bottom:1px solid var(--border);flex-wrap:wrap;margin-bottom:16px}
.planning-of-toolbar-title{font-size:15px;font-weight:700;color:var(--text)}
.planning-of-table-wrap{flex:1;overflow-y:auto;padding:0}
table.planning-of-table{width:100%;border-collapse:collapse;font-size:12px}
table.planning-of-table th{font-size:10px;color:var(--muted);font-weight:700;text-transform:uppercase;letter-spacing:.4px;
  padding:8px 10px;text-align:left;border-bottom:1px solid var(--border);background:var(--bg);position:sticky;top:0;z-index:1}
table.planning-of-table td{padding:8px 10px;border-bottom:1px solid var(--border);color:var(--text2);vertical-align:middle}
table.planning-of-table tr:last-child td{border-bottom:none}
.planning-of-statut{font-size:11px;font-weight:700;padding:2px 8px;border-radius:8px;display:inline-block}
.planning-of-statut--lie{color:var(--accent);background:var(--accent-bg)}
.planning-of-statut--nonlie{color:var(--muted);background:rgba(148,163,184,.10)}
.planning-of-actions{display:flex;gap:6px;align-items:center}
.planning-of-row-sub{font-size:11px;color:var(--muted);margin-top:3px;line-height:1.35}
.planning-of-empty{text-align:center;padding:40px 20px;color:var(--muted);font-size:13px}
/* ── Color picker popup ── */
.cpk{position:fixed;z-index:9999;background:var(--card);border:1px solid var(--border2);border-radius:12px;
  padding:10px;box-shadow:0 8px 32px rgba(0,0,0,.45);display:flex;flex-direction:column;gap:8px;min-width:180px}
.cpk-title{font-size:10px;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;font-weight:700;padding:0 2px}
.cpk-grid{display:grid;grid-template-columns:repeat(7,22px);gap:5px}
.cpk-sw{width:22px;height:22px;border-radius:5px;border:2px solid transparent;cursor:pointer;transition:transform .12s,border-color .12s}
.cpk-sw:hover{transform:scale(1.2);border-color:rgba(255,255,255,.5)}
.cpk-sw.sel{border-color:#fff;transform:scale(1.15)}
.cpk-reset{font-size:10px;color:var(--muted);background:transparent;border:1px solid var(--border2);border-radius:6px;
  padding:4px 8px;cursor:pointer;text-align:center;font-family:inherit;transition:color .15s,border-color .15s}
.cpk-reset:hover{color:var(--accent);border-color:var(--accent)}

.th{display:grid;grid-template-columns:22px 14px minmax(110px,1.3fr) minmax(55px,.65fr) minmax(72px,.82fr) minmax(62px,.72fr) 38px minmax(62px,.6fr) minmax(80px,.9fr) 42px minmax(95px,.88fr) minmax(120px,auto);
  gap:6px;padding:10px 10px;background:var(--bg-dark);border-radius:10px 10px 0 0;
  font-size:10px;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;font-weight:600;font-family:var(--mono);align-items:center}
.th>span{min-width:0}
.th .act-c{text-align:center}
#tbody{
  /* Plus haut pour afficher ~10 dossiers visibles */
  max-height:min(820px, calc(100vh - 260px));
  overflow:auto;
  border-radius:0 0 10px 10px;
  scroll-behavior:auto;
  overscroll-behavior:contain;
}
.show-termine-btn{padding:7px 14px;font-size:11px;color:var(--muted);cursor:pointer;text-align:center;
  border-bottom:1px solid var(--border);background:var(--bg);user-select:none;letter-spacing:.3px}
.show-termine-btn:hover{color:var(--accent);background:var(--accent-bg)}
.tr{display:grid;grid-template-columns:22px 14px minmax(110px,1.3fr) minmax(55px,.65fr) minmax(72px,.82fr) minmax(62px,.72fr) 38px minmax(62px,.6fr) minmax(80px,.9fr) 42px minmax(95px,.88fr) minmax(120px,auto);
  gap:6px;padding:10px 10px;border-bottom:1px solid var(--border);font-size:12px;align-items:center;
  cursor:grab;transition:background .2s;background:var(--bg-dark)}
.tr:first-child{background:var(--accent-bg)}
.tr.dov{background:var(--accent-bg);opacity:.95}.tr.dra{opacity:.5}
.tr.sel{background:var(--accent-bg);box-shadow:inset 0 0 0 2px var(--accent)}
.slot.sel{outline:3px solid var(--accent);outline-offset:2px;z-index:25}
.sel-barre{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:500;display:flex;align-items:center;gap:12px;
  padding:8px 10px 8px 16px;border-radius:10px;background:var(--card);border:1px solid var(--accent);color:var(--text);
  font-size:12px;box-shadow:0 6px 24px rgba(0,0,0,.35)}
.sel-barre button{display:flex;align-items:center;justify-content:center;gap:6px;background:var(--accent);border:none;color:var(--bg);
  border-radius:7px;height:28px;padding:0 10px 0 8px;cursor:pointer;font-size:12px;font-weight:700;font-family:inherit}
.sel-barre button:hover{filter:brightness(1.12)}
.sel-ghost{position:fixed;top:-100px;left:-100px;padding:6px 12px;border-radius:8px;background:var(--accent);color:var(--bg);font-size:12px;font-weight:700}
.tr.drop-before{box-shadow:0 -3px 0 0 var(--accent) inset}
.tr.drop-after{box-shadow:0 3px 0 0 var(--accent) inset}
/* Nouvel indicateur de drop précis - ligne horizontale */
.drop-indicator{position:absolute;left:0;right:0;height:3px;background:var(--accent);border-radius:2px;pointer-events:none;z-index:100;box-shadow:0 0 8px var(--accent);animation:dropPulse 1s ease-in-out infinite}
.drop-indicator::before{content:'';position:absolute;left:-6px;top:-4px;width:12px;height:12px;border-radius:50%;background:var(--accent);border:2px solid var(--card)}
.drop-indicator::after{content:'';position:absolute;right:-6px;top:-4px;width:12px;height:12px;border-radius:50%;background:var(--accent);border:2px solid var(--card)}
@keyframes dropPulse{0%,100%{opacity:1}50%{opacity:.6}}
.dh-handle{color:var(--muted);font-size:14px;cursor:grab;user-select:none}
body.light .tr{background:var(--card)}
body.light .tr:first-child{background:var(--accent-bg)}
body.light .th{background:var(--bg)}
.cd{width:8px;height:8px;border-radius:50%}
.ref{font-family:var(--mono);font-weight:600;color:var(--text2)}
.cell-mini{font-size:11px;color:var(--text2);font-family:var(--mono);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ref.run{color:var(--blue)}
.lbl{overflow:hidden;max-width:100%}
.lbl-main{display:block;font-weight:600;color:var(--text);font-size:13px;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.lbl-sub{display:block;font-size:11px;color:var(--muted);font-family:var(--mono);margin-top:2px;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.lbl-meta{display:block;font-size:11px;color:var(--text2);margin-top:2px;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.fmt{font-family:var(--mono);color:var(--dim);font-size:12px}
.dur{font-family:var(--mono);color:var(--dim)}
.st{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border-radius:20px;font-size:11px;font-weight:600}
.st.run{background:#0f2a1a;color:var(--green);border:1px solid #166534}
.st.att{background:#1a1520;color:var(--amber);border:1px solid #78350f}
.st.ter{background:var(--card);color:#6b7280;border:1px solid var(--border2)}
.statut-select{width:100%;min-width:110px;max-width:140px;padding:6px 10px;background:var(--bg);border:1px solid var(--border2);
  border-radius:10px;color:var(--text2);font-size:11px;font-family:var(--mono);outline:none}
.statut-select:focus{border-color:var(--accent);color:var(--text)}
.acts{display:grid;grid-template-columns:repeat(3,1fr);gap:4px}
.acts .ab{width:32px;height:30px;display:flex;align-items:center;justify-content:center;padding:0}
.ab{padding:4px 8px;background:transparent;border:1px solid var(--border2);color:var(--text2);
  cursor:pointer;border-radius:6px;font-family:var(--mono);display:flex;align-items:center;justify-content:center}
.ab svg{width:14px;height:14px;flex-shrink:0}
.ab:hover{background:var(--accent-bg);color:var(--accent)}
.ab.del{color:var(--red)}.ab.del:hover{background:rgba(248,113,113,.12)}
.ab.mov{display:none}
@media (max-width:900px){.ab.mov{display:flex}}
.ab:disabled{opacity:.4;cursor:not-allowed;color:var(--muted)}
.ab:disabled:hover{background:transparent;color:var(--muted);border-color:var(--border2)}
/* Tooltip actions */
.ab[title]{position:relative;overflow:visible}
.ab[title]:hover::after{
  content:attr(title);position:absolute;bottom:calc(100% + 7px);left:50%;transform:translateX(-50%);
  background:var(--card);border:1px solid var(--border2);border-radius:7px;
  padding:5px 9px;font-size:10px;color:var(--text2);white-space:nowrap;
  pointer-events:none;z-index:200;box-shadow:0 4px 16px rgba(0,0,0,.35);
  font-family:var(--sans);font-weight:500;letter-spacing:0}
.ab[title]:hover::before{
  content:'';position:absolute;bottom:calc(100% + 2px);left:50%;transform:translateX(-50%);
  border:5px solid transparent;border-top-color:var(--border2);pointer-events:none;z-index:200}

.btn-p{padding:8px 20px;background:var(--accent);color:var(--bg);border:none;border-radius:8px;
  cursor:pointer;font-size:13px;font-weight:600;font-family:var(--mono);display:flex;align-items:center;gap:8px}
.btn-p:hover{filter:brightness(1.08)}
body.light .btn-p{color:#fff}

.mo{position:fixed;inset:0;background:rgba(0,0,0,.6);display:flex;align-items:center;
  justify-content:center;z-index:1000;backdrop-filter:blur(4px)}
.md{background:var(--card);border:1px solid var(--border2);border-radius:16px;padding:32px;
  width:480px;max-width:90vw;box-shadow:0 24px 80px rgba(0,0,0,.5)}
.md--compact{padding:22px 24px;width:min(460px,95vw)}
.md--compact .md-hdr{margin-bottom:14px!important}
.md--compact .fd{margin-bottom:10px}
.md--compact .fd label{margin-bottom:4px;font-size:11px}
.md--compact .fd input,.md--compact .fd select{padding:7px 10px;font-size:13px}
.md--compact .fd-row{gap:8px!important}
.md--compact .dur-b{margin-top:4px}
.md--compact .md-acts{margin-top:18px}
.md.md--stats{width:min(720px,95vw);max-height:90vh;overflow-y:auto}
/* Historique des modifications (static/planning_historique.js) */
.hist-btn{display:inline-flex;align-items:center;gap:6px;padding:7px 12px;border-radius:8px;border:1px solid var(--border2);
  background:var(--card);color:var(--text);font-size:12px;font-weight:600;font-family:inherit;cursor:pointer;transition:background .15s}
.hist-btn:hover{background:var(--bg);color:var(--accent)}
.md.md--hist{width:min(860px,95vw);height:min(820px,90vh);display:flex;flex-direction:column;padding:24px 28px}
.hist-hdr{display:flex;align-items:center;justify-content:space-between;gap:12px}
.hist-hdr h3{margin:0;font-size:18px;font-family:var(--mono);color:var(--text);display:flex;align-items:center;gap:8px}
.hist-sub{font-size:12px;color:var(--muted);margin:8px 0 14px}
.hist-filtres{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;padding:10px;border-radius:10px;
  background:var(--accent-bg);border:1px solid var(--accent)}
.hist-filtres select{padding:8px 30px 8px 12px;border:1.5px solid var(--accent);border-radius:8px;background-color:var(--card);
  color:var(--text);font-size:13px;font-weight:600;font-family:inherit;outline:none;cursor:pointer}
.hist-filtres select.hist-actif{background-color:var(--accent);border-color:var(--accent);color:white}
.hist-search{flex:1;min-width:220px;position:relative;display:flex;align-items:center}
.hist-search svg{position:absolute;left:11px;color:var(--accent);pointer-events:none}
.hist-search input{width:100%;box-sizing:border-box;padding:9px 12px 9px 34px;border:1.5px solid var(--accent);border-radius:8px;
  background:var(--card);color:var(--text);font-size:13px;font-weight:500;font-family:inherit;outline:none}
.hist-search input::placeholder{color:var(--text2)}
.hist-filtres select:focus,.hist-search input:focus{box-shadow:0 0 0 3px var(--accent-bg);border-color:var(--accent)}
.hist-compte{font-size:12px;font-weight:600;color:var(--text2);margin-bottom:6px;min-height:14px}
.hist-liste{overflow-y:auto;flex:1;min-height:200px;padding-right:4px}
.hist-vide{padding:40px 0;text-align:center;color:var(--muted);font-size:13px}
.hist-jour{position:sticky;top:0;background:var(--card);z-index:1;padding:12px 0 6px;font-size:11px;font-weight:700;
  text-transform:uppercase;letter-spacing:.5px;color:var(--accent);border-bottom:1px solid var(--border2)}
.hist-item{display:flex;gap:12px;padding:12px 12px 12px 12px;margin:6px 0;border-radius:10px;
  background:var(--bg);border:1px solid var(--border2);border-left:4px solid var(--hist-u)}
.hist-item--inchange{opacity:.55}
.hist-av{width:38px;height:38px;border-radius:50%;flex-shrink:0;display:flex;align-items:center;justify-content:center;
  background:var(--hist-u);color:white;font-size:13px;font-weight:800;letter-spacing:.3px}
.hist-corps{flex:1;min-width:0}
.hist-tete{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.hist-qui{font-size:15px;font-weight:800;color:var(--hist-u)}
.hist-heure{font-family:var(--mono);font-size:13px;font-weight:700;color:var(--text2)}
.hist-type{margin-left:auto;font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--hist-c);
  padding:2px 8px;border-radius:999px;border:1px solid var(--hist-c)}
.hist-machine{font-size:11px;font-weight:600;padding:1px 7px;border-radius:6px;background:var(--accent-bg);color:var(--accent)}
.hist-quoi{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:6px 0 2px}
.hist-geste{font-size:14px;font-weight:700;color:var(--text);overflow-wrap:anywhere}
.hist-dossier{font-family:var(--mono);font-size:13px;font-weight:700;padding:2px 8px;border-radius:6px;
  background:var(--card);color:var(--text);border:1.5px solid var(--text2)}
.hist-inch{font-size:11px;color:var(--muted)}
.hist-diff{display:grid;grid-template-columns:minmax(110px,auto) auto auto 1fr;align-items:center;gap:4px 8px;
  margin-top:8px;padding:8px 10px;border-radius:8px;background:var(--card);border:1px solid var(--border2);font-size:12.5px}
.hist-col{font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--muted)}
.hist-champ{color:var(--text2);font-weight:600}
.hist-val{grid-column:2 / -1;color:var(--text);font-weight:600;overflow-wrap:anywhere}
.hist-avant{color:var(--danger);text-decoration:line-through;font-weight:600;padding:1px 6px;border-radius:5px;
  background:color-mix(in srgb,var(--danger) 12%,transparent);justify-self:start}
.hist-fleche{color:var(--muted);font-weight:700}
.hist-apres{color:var(--success);font-weight:800;padding:1px 6px;border-radius:5px;
  background:color-mix(in srgb,var(--success) 14%,transparent);justify-self:start;overflow-wrap:anywhere}
.hist-plus{text-align:center;padding:14px 0}
@media (max-width:640px){.md.md--hist{padding:18px 16px}.hist-filtres select{flex:1 1 45%}
  .hist-diff{grid-template-columns:1fr auto 1fr}.hist-diff .hist-champ{grid-column:1 / -1}.hist-diff .hist-col,.hist-diff>span:empty{display:none}
  .hist-type{margin-left:0}}
.ds-section{margin:20px 0 0;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.6px;color:var(--muted);display:flex;align-items:center;gap:6px}
.ds-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:10px;margin-top:10px}
.ds-stat{background:var(--bg);border:1px solid var(--border2);border-radius:10px;padding:12px 14px}
.ds-stat-lbl{font-size:10px;color:var(--muted);text-transform:uppercase;letter-spacing:.4px;margin-bottom:4px}
.ds-stat-val{font-size:20px;font-weight:800;font-family:var(--mono);color:var(--text)}
.ds-time-kpi{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:10px}
.ds-time-card{background:var(--bg);border:1px solid var(--border2);border-radius:10px;padding:14px 16px}
.ds-tc-lbl{font-size:11px;color:var(--muted);margin-bottom:6px;display:flex;align-items:center;gap:6px}
.ds-tc-val{font-size:18px;font-weight:700;font-family:var(--mono);color:var(--text)}
.ds-tbl{width:100%;border-collapse:collapse;font-size:12px;margin-top:10px}
.ds-tbl th,.ds-tbl td{padding:8px 10px;text-align:left;border-bottom:1px solid var(--border2)}
.ds-tbl th{font-size:10px;text-transform:uppercase;letter-spacing:.4px;color:var(--muted);font-weight:600}
.ds-tbl td{font-family:var(--mono);color:var(--text2)}
.ds-tbl-wrap{overflow-x:auto;margin-top:8px;border:1px solid var(--border2);border-radius:10px}
.ds-empty{padding:24px;text-align:center;color:var(--muted);font-size:13px}
.ds-cat-calage{color:var(--warn)}
.ds-cat-production{color:var(--success)}
.ds-cat-arret{color:var(--danger)}
.ds-cat-nettoyage{color:var(--accent)}
.md h3{color:var(--text);font-size:18px;font-family:var(--mono);margin-bottom:24px}
.fd{margin-bottom:14px}
.fd label{display:block;margin-bottom:6px;color:var(--dim);font-size:12px;text-transform:uppercase;letter-spacing:1px}
.fd input,.fd select{width:100%;padding:10px 14px;background:var(--bg);border:1px solid var(--border2);
  border-radius:8px;color:var(--text);font-size:14px;font-family:var(--mono);outline:none}
.fd select option{background:var(--card);color:var(--text)}
.dur-b{margin-top:6px;height:4px;border-radius:2px;background:var(--border);overflow:hidden}
.dur-f{height:100%;border-radius:2px;background:linear-gradient(90deg,#059669,#d97706,#dc2626);transition:width .2s}
.dossier-fgrid{display:grid;grid-template-columns:1fr;gap:12px}
@media(min-width:901px){.dossier-fgrid--2{grid-template-columns:1fr 1fr}}
.dossier-fgrid .fd--full{grid-column:1/-1}
.dossier-fgrid .fd{margin-bottom:0}
.dossier-sections{display:grid;grid-template-columns:1fr;gap:0}
.dossier-section{margin:0!important;padding:14px 0 0}
.dossier-section:first-child{padding-top:0}
.dossier-section:not(:first-child){border-top:1px solid var(--border)}
.dossier-section-label{font-size:10px;text-transform:uppercase;letter-spacing:.6px;font-weight:700;color:var(--accent);margin-bottom:12px;display:block}
.dossier-section > .fd{margin-bottom:16px}
.dossier-section > .fd:last-child{margin-bottom:0}
@media (min-width:901px){
  .dossier-sections{grid-template-columns:1fr 1fr;column-gap:18px;row-gap:0}
  .dossier-section{padding-top:0}
  .dossier-section:nth-child(2){border-top:none}
  /* Toutes les rangées après la première : la 5e section (Particularités et
     commentaires) collait aux cases de la Livraison. */
  .dossier-section:nth-child(n+3){border-top:1px solid var(--border);padding-top:14px;margin-top:14px!important}
}
.md.md--dossier{width:min(860px,95vw);max-height:calc(100vh - 56px);overflow-y:auto;padding:22px 24px}
.md--dossier .dossier-section-label{
  font-family:var(--sans);font-size:15px;font-weight:700;text-transform:none;letter-spacing:0;
  color:var(--text);margin-bottom:14px;padding-left:11px;border-left:3px solid var(--accent);line-height:1.3}
.md--dossier .fd label{
  color:var(--fd-label);font-family:var(--sans);font-size:12px;font-weight:600;
  text-transform:none;letter-spacing:.2px;margin-bottom:7px}
.md--dossier .fd input,.md--dossier .fd select,.md--dossier .fd textarea{
  font-family:var(--sans)}
.md--dossier .dossier-check-lbl{
  display:flex;align-items:center;gap:10px;cursor:pointer;font-size:13px;font-weight:600;
  color:var(--fd-label);font-family:var(--sans);text-transform:none;letter-spacing:0;margin-bottom:0}
.md--dossier .dossier-sub-lbl{
  font-size:12px;font-weight:600;color:var(--fd-label);font-family:var(--sans);
  text-transform:none;letter-spacing:.2px;display:block;margin-bottom:8px}
.md--dossier .dossier-ta{
  width:100%;padding:9px 10px;border:1px solid var(--border2);border-radius:10px;
  background:var(--bg);color:var(--text);font-size:13px;font-family:var(--sans);
  resize:none;outline:none;min-height:54px}
.md--dossier .dossier-ta:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-bg)}
/* Fenêtre dossier sans défilement sur écran d'ordinateur (retour du
   07/12/2026) : trois colonnes au lieu de deux, espacements resserrés.
   Colonne 1 : informations générales ; 2 : fiche produit puis repiquage ;
   3 : livraison puis particularités. Le défilement reste le filet de sécurité
   d'un écran bas. */
@media (min-width:901px){
  .md.md--dossier{padding:18px 22px}
  .md--dossier .md-hdr{margin-bottom:12px!important}
  .md--dossier .dossier-section-label{margin-bottom:10px}
  .md--dossier .fd label{margin-bottom:5px}
  .md--dossier .fd input,.md--dossier .fd select{padding:8px 12px}
  .md--dossier .dossier-section > .fd{margin-bottom:11px}
  .md--dossier .dossier-section > .fd:last-child{margin-bottom:0}
  .md--dossier .dossier-fgrid{gap:10px}
  .md--dossier .md-acts{margin-top:16px}
}
@media (min-width:1100px){
  .md.md--dossier{width:min(1240px,96vw)}
  .md--dossier .dossier-sections{grid-template-columns:1.1fr 1fr 1fr;column-gap:22px}
  .md--dossier .dossier-section:nth-child(1){grid-column:1;grid-row:1 / span 2}
  .md--dossier .dossier-section:nth-child(2){grid-column:2;grid-row:1}
  .md--dossier .dossier-section:nth-child(3){grid-column:3;grid-row:1;border-top:none;padding-top:0;margin-top:0!important}
  .md--dossier .dossier-section:nth-child(4){grid-column:2;grid-row:2}
  .md--dossier .dossier-section:nth-child(5){grid-column:3;grid-row:2}
  .md--dossier .dossier-section:nth-child(n+4){border-top:1px solid var(--border);padding-top:12px;margin-top:12px!important}
}
.md-acts{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;margin-top:28px}
/* Croix de fermeture de toute fenêtre de modalHTML (26/11/2026 : sur
   téléphone, seul « Annuler », tout en bas, fermait la fenêtre dossier). */
.md-x{flex-shrink:0;width:32px;height:32px;border-radius:8px;border:1px solid var(--border);background:var(--bg);
  color:var(--text2);font-size:20px;line-height:1;cursor:pointer;font-family:inherit;display:flex;align-items:center;justify-content:center}
.md-x:hover{border-color:var(--danger);color:var(--danger)}
@media (max-width:900px){
  /* Fenêtre dossier : en-tête (titre, boutons, croix) et pied (Annuler,
     Enregistrer) restent visibles pendant le défilement. */
  .md.md--dossier{width:100%;max-width:calc(100vw - 16px);max-height:calc(100dvh - 16px);padding:0 14px}
  .md--dossier .md-hdr{position:sticky;top:0;z-index:3;background:var(--card);
    margin:0 -14px 14px!important;padding:12px 14px 10px;border-bottom:1px solid var(--border)}
  .md--dossier .md-acts{position:sticky;bottom:0;z-index:3;background:var(--card);
    margin:16px -14px 0!important;padding:10px 14px max(10px, env(safe-area-inset-bottom));border-top:1px solid var(--border)}
  .md--dossier .md-hdr h3{font-size:15px!important}
}
.btn-s{padding:10px 24px;background:transparent;color:var(--dim);border:1px solid var(--border2);
  border-radius:8px;cursor:pointer;font-size:14px;font-family:var(--mono)}
.empty{text-align:center;padding:48px;color:var(--muted);font-size:14px;width:100%}

@keyframes pulse{0%,100%{opacity:1}50%{opacity:.5}}
@keyframes tipIn{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:translateY(0)}}
@keyframes slideIn{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:translateY(0)}}
/* Dossier réellement en cours : contour accent (thème) */
@keyframes activePulse{
  0%,100%{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-bg)}
  50%{border-color:var(--border2);box-shadow:none}
}

/* ── Dossier certifié FSC dans la timeline ────────────────────────
   Anneau vert pulsant, posé en ::after pour ne jamais entrer en
   conflit avec les `border` / `box-shadow` inline du slot (couleur du
   dossier, pulsation du dossier actif). pointer-events:none pour ne pas
   voler le drag & drop ni les tooltips au slot lui-même. */
@keyframes fscRingPulse{
  0%,100%{box-shadow:0 0 0 2px rgba(16,185,129,.95), 0 0 9px 2px rgba(16,185,129,.45)}
  50%    {box-shadow:0 0 0 3px rgba(16,185,129,.55), 0 0 14px 4px rgba(16,185,129,.20)}
}
.slot.slot-fsc::after{
  content:'';position:absolute;inset:0;border-radius:inherit;
  pointer-events:none;z-index:6;
  animation:fscRingPulse 1.9s ease-in-out infinite;
}
/* Le scintillement attire l'œil sur un écran d'atelier consulté de loin,
   mais il ne doit pas être imposé à qui le supporte mal : anneau fixe. */
@media (prefers-reduced-motion: reduce){
  .slot.slot-fsc::after{animation:none;box-shadow:0 0 0 2px rgba(16,185,129,.95)}
}
/* À l'impression du planning, un halo ne sort pas : bordure franche. */
@media print{
  .slot.slot-fsc::after{animation:none;box-shadow:0 0 0 2px #0f7c3a}
}
/* Timeline search highlighting */
.slot.tl-match{outline:3px solid rgba(255,255,255,.9);outline-offset:2px;z-index:12}
.slot.tl-no-match{opacity:0.18;filter:grayscale(50%)}
/* Un dossier trouve par la recherche redevient pleinement lisible, meme
   s'il est termine (sinon l'attenuation .55 + grayscale le rend illisible
   pile au moment ou on le cherche). */
.slot.slot-reel-termine.tl-match{opacity:1!important;filter:none!important}
.slot.tl-match-current{z-index:25;transform:scale(1.045)}
.slot.tl-match-current .line1{font-weight:800}
.slot.slot-reel-termine.tl-match-current{opacity:1!important;filter:none!important}
#tbody.has-search .tr.tr-reel-termine{opacity:1;filter:none}
.slot.tl-drop-over{outline:3px solid var(--accent);outline-offset:3px;z-index:30;filter:brightness(1.15)}
/* Dossier montré par ?voir= (lien « À positionner » de la liste des OF). */
.voir-flash{outline:3px solid var(--accent)!important;outline-offset:2px;animation:voirFlash 1s ease-in-out 3}
.voir-aide{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:6px 0;padding:8px 12px;border-radius:8px;
  border:1px solid var(--accent);background:var(--accent-bg);color:var(--text);font-size:12.5px;font-weight:600}
.voir-aide button{border:none;background:none;color:var(--muted);font-size:16px;line-height:1;cursor:pointer;font-family:inherit}
@keyframes voirFlash{50%{outline-color:transparent}}
/* À placer au planning — zébré */
.tr.tr-aplacer{background:repeating-linear-gradient(135deg,var(--bg-dark),var(--bg-dark) 10px,color-mix(in srgb,var(--accent,#22d3ee) 7%,transparent) 10px,color-mix(in srgb,var(--accent,#22d3ee) 7%,transparent) 20px)!important}
body.light .tr.tr-aplacer{background:repeating-linear-gradient(135deg,var(--card),var(--card) 10px,color-mix(in srgb,var(--accent,#0891b2) 8%,transparent) 10px,color-mix(in srgb,var(--accent,#0891b2) 8%,transparent) 20px)!important}
.slot.slot-aplacer{background-image:repeating-linear-gradient(135deg,transparent,transparent 5px,rgba(0,0,0,.12) 5px,rgba(0,0,0,.12) 10px)!important}
/* Réellement terminé (saisie opérateur confirmée) */
.slot.slot-reel-termine{opacity:.55!important;filter:grayscale(35%) brightness(.82)!important}
.tr.tr-reel-termine{opacity:.45;filter:grayscale(40%)}
/* ── Popup Mise à jour ── */
.upd-overlay{position:fixed;inset:0;background:rgba(0,0,0,.65);z-index:9000;display:flex;align-items:center;justify-content:center;padding:16px}
.upd-card{background:var(--card);border:1px solid var(--border2);border-radius:18px;padding:28px 28px 22px;width:min(560px,100%);max-height:88vh;overflow-y:auto;box-shadow:0 24px 64px rgba(0,0,0,.55)}
.upd-card h2{font-size:18px;margin:0 0 4px}
.upd-card .upd-sub{font-size:12px;color:var(--dim);margin:0 0 18px}
.upd-card .upd-body{font-size:13px;line-height:1.7;color:var(--fg2)}
.upd-card .upd-body ul{padding-left:18px;margin:8px 0}
.upd-card .upd-body li{margin-bottom:6px}
.upd-card .upd-body strong{color:var(--fg)}
.upd-card .upd-body kbd{background:rgba(255,255,255,.12);border-radius:4px;padding:1px 5px;font-family:monospace;font-size:11px}
.upd-ok-btn{display:block;width:100%;margin-top:20px;padding:13px;border-radius:12px;border:none;background:var(--accent);color:#0a0e17;font-size:14px;font-weight:800;cursor:pointer;font-family:inherit;transition:filter .15s}
.upd-ok-btn:hover{filter:brightness(1.08)}
body.light .upd-card kbd{background:rgba(0,0,0,.1)}
.view-tabs{display:flex;gap:0;align-items:center}
.view-tab{padding:6px 14px;background:var(--card);border:1px solid var(--border2);color:var(--dim);
  cursor:pointer;font-size:12px;font-family:var(--mono);transition:all .15s}
.view-tab:first-child{border-radius:8px 0 0 8px}
.view-tab:last-child{border-radius:0 8px 8px 0}
.view-tab:not(:first-child){margin-left:-1px}
.view-tab.active{background:var(--accent-bg);color:var(--accent);border-color:var(--accent);z-index:1;position:relative}
.view-tab:hover:not(.active){background:var(--border);color:var(--text2)}
.planning-vue-sel{
  appearance:none;-webkit-appearance:none;
  font-size:16px;font-weight:600;color:var(--text2);
  background:var(--card);border:1px solid var(--border);border-radius:10px;
  padding:8px 36px 8px 14px;cursor:pointer;max-width:100%;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='%2394a3b8' stroke-width='2'%3E%3Cpath d='M6 9l6 6 6-6'/%3E%3C/svg%3E");
  background-repeat:no-repeat;background-position:right 12px center;
  transition:border-color .15s,box-shadow .15s
}
.planning-vue-sel:hover{border-color:var(--accent)}
.planning-vue-sel:focus{border-color:var(--accent);outline:none;box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)}
.of-dropzone{border:2px dashed var(--border);border-radius:12px;padding:36px 20px;text-align:center;cursor:pointer;transition:border-color .15s,background .15s}
.of-dropzone:hover,.of-dropzone.of-dropzone--active{border-color:var(--accent);background:var(--accent-bg)}

/* ── Sécurité des bords (encoche, arrondis, dynamic island) ────────────
   Sur iPhone en portrait, la barre d'adresse et la lunette laissent des
   « oreilles » : sans env(safe-area-inset), le contenu se retrouve sous
   la barre. On applique les insets à la topbar sticky (padding gauche
   /droite) et au main. */
@media (max-width:900px){
  /* Les gouttieres laterales et leur inset d'encoche viennent desormais de
     mysifa_myprod_shell.css (variables --msf-gl / --msf-gr sur .main). Ici,
     seulement ce qui est propre au planning. */
  .main{
    padding-bottom:max(24px, env(safe-area-inset-bottom));
  }
  /* Le bandeau staging (fixed 24 px) et la topbar sont deux zones
     empilées. Sans la classe, la topbar ne sait pas laisser sa place. */
  body.has-staging-bandeau .mobile-topbar{top:24px}
}

@media (max-width:900px){
  /* La topbar du planning est sticky (mysifa_myprod_shell.css) : ni
     compensation de 74 px, ni gouttière ici. Elle colle au haut de l'écran
     et la marge latérale unique vient du shell — l'agenda ne doit donc pas
     rajouter la sienne, sinon on empile deux gouttières. */
  .main > .plan-agenda{padding-left:0;padding-right:0}
  .header{padding:0 0 14px}
  .sec{padding:16px}
  .wk-nav button{padding:6px 10px}
  .tl-bar{height:78px}
  .dh-cell{font-size:11px}
  /* Sidebar en tiroir */
  .sidebar{position:fixed;left:0;top:0;bottom:0;height:auto;max-height:100vh;z-index:300;
    transform:translateX(-105%);transition:transform .18s ease;
    box-shadow:0 16px 48px rgba(0,0,0,.55)}
  body.sb-open .sidebar{transform:translateX(0)}
}
.of-preview-overlay{position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9000;
  display:flex;align-items:center;justify-content:center;padding:16px}
.of-preview-modal{background:var(--card);border:1px solid var(--border);border-radius:14px;
  width:100%;max-width:860px;max-height:90vh;display:flex;flex-direction:column;overflow:hidden}
.of-preview-header{display:flex;align-items:center;justify-content:space-between;
  padding:14px 18px;border-bottom:1px solid var(--border);flex-shrink:0}
.of-preview-title{font-size:15px;font-weight:700;color:var(--text)}
.of-preview-actions{display:flex;gap:8px;align-items:center}
.of-preview-iframe{flex:1;border:none;min-height:480px;width:100%}
.of-empty-state{display:flex;flex-direction:column;align-items:center;justify-content:center;
  gap:14px;padding:48px 24px;text-align:center}
.of-empty-state-icon{color:var(--muted);opacity:.5}
.of-empty-state-msg{font-size:14px;color:var(--muted);line-height:1.6}
/* Fiche technique d'un dossier : choisie à la main ou automatique (07/12/2026). */
.ftc-barre{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:8px 18px;border-bottom:1px solid var(--border);font-size:12px;color:var(--text2)}
.ftc-barre b{color:var(--text)}
.ftc-mode{padding:1px 8px;border-radius:999px;font-size:11px;font-weight:700;background:var(--bg);border:1px solid var(--border);color:var(--muted)}
.ftc-mode.main{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
.ftc-barre .ftc-esp{flex:1}
.ftc-btn{padding:6px 12px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-family:inherit;font-size:12px;font-weight:600;cursor:pointer}
.ftc-btn:hover{border-color:var(--accent);color:var(--accent)}
.ftc-btn.prim{background:var(--accent);border-color:var(--accent);color:white}
.ftc-btn.prim:hover{filter:brightness(1.05);color:white}
.ftc-actions{display:flex;gap:8px;flex-wrap:wrap;justify-content:center}
.ftc-choix{padding:12px 18px;border-bottom:1px solid var(--border)}
.ftc-choix input{width:100%;box-sizing:border-box;padding:9px 12px;border-radius:10px;border:1px solid var(--border);background:var(--card);color:var(--text);font-family:inherit;font-size:13px}
.ftc-choix input:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-bg)}
.ftc-res{max-height:280px;overflow:auto;margin-top:8px;display:flex;flex-direction:column;gap:4px}
.ftc-ligne{display:flex;justify-content:space-between;gap:10px;align-items:center;padding:8px 10px;border-radius:8px;border:1px solid var(--border);background:var(--card);cursor:pointer;text-align:left;font-family:inherit;color:var(--text)}
.ftc-ligne:hover,.ftc-ligne.vise{border-color:var(--accent);background:var(--accent-bg)}
.ftc-ligne small{display:block;font-size:11px;color:var(--muted);margin-top:2px}
.ftc-ligne .ftc-act{font-size:11px;font-weight:700;color:var(--accent);flex-shrink:0}
.ftc-vide{font-size:12px;color:var(--muted);padding:8px 2px}
.of-tabs-bar{display:flex;gap:0;border-bottom:1px solid var(--border);flex-shrink:0;padding:0 18px}
.of-tab-btn{padding:10px 16px;font-size:13px;font-weight:600;color:var(--muted);background:none;
  border:none;border-bottom:2px solid transparent;cursor:pointer;font-family:inherit;
  margin-bottom:-1px;transition:color .15s,border-color .15s}
.of-tab-btn:hover{color:var(--text)}
.of-tab-btn.active{color:var(--accent);border-bottom-color:var(--accent)}
.of-tab-pane{flex:1;display:flex;flex-direction:column;overflow:hidden}
.of-tab-pane.hidden{display:none}
/* Écart OF / fiche technique (app/services/of_fiche_accord.py) */
.of-accord{margin:10px 18px 0;padding:10px 14px;border-radius:10px;font-size:12.5px;line-height:1.5;
  background:var(--danger);color:white;flex-shrink:0}
.of-accord-titre{font-weight:700;margin-bottom:4px}
.of-accord-lignes{display:grid;grid-template-columns:auto 1fr 1fr;gap:2px 12px;margin-top:6px}
.of-accord-lignes span{overflow-wrap:anywhere}
.of-accord-lignes .tete{font-weight:700;opacity:.85}
.of-conc{margin:10px 18px 0;padding:10px 14px;border-radius:10px;font-size:12.5px;line-height:1.5;
  border:1px solid var(--danger);background:var(--card);color:var(--text);flex-shrink:0}
.of-conc .of-accord-titre{color:var(--danger)}
.of-conc-lignes{display:grid;grid-template-columns:auto 1fr 1fr auto;gap:2px 12px;margin-top:6px}
.of-conc-lignes span{overflow-wrap:anywhere}
.of-conc-lignes .tete{font-weight:700;color:var(--muted)}
.of-conc-actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px}
.of-conc-actions button{padding:6px 12px;border-radius:8px;border:none;background:var(--accent);color:white;
  font:inherit;font-size:12px;font-weight:700;cursor:pointer}
.of-conc-actions button:disabled{opacity:.5;cursor:wait}
.of-tab-btn .of-tab-alerte{display:inline-block;width:7px;height:7px;border-radius:50%;
  background:var(--danger);margin-left:6px;vertical-align:middle}
/* ══════════════════════════════════════════════════════════════════════
   Planning — agenda vertical mobile (sous 700 px)
   ------------------------------------------------------------------
   Le rendu bureau reste intact. Ici, on garde le même modèle temps
   (heures ouvrées, calculées par computeTlWeekModel) mais on projette
   l'axe sur la VERTICALE : le temps descend, les jours s'empilent.
   Une carte a une hauteur proportionnelle à sa durée en heures ouvrées
   (PX_PAR_H = 18 px/h, plancher à 64 px pour que le nom du dossier ait
   toujours la place de tenir).
   ══════════════════════════════════════════════════════════════════════ */
.plan-agenda{padding:8px 12px 100px}
.plan-agenda-machines{
  display:flex;gap:7px;overflow-x:auto;-webkit-overflow-scrolling:touch;
  scrollbar-width:none;padding:6px 0 10px;
}
.plan-agenda-machines::-webkit-scrollbar{display:none}
.plan-agenda-chip{
  flex:0 0 auto;height:38px;display:inline-flex;align-items:center;gap:6px;padding:0 15px;
  border-radius:19px;border:1px solid var(--border);background:var(--card);color:var(--text2);
  font-weight:600;font-size:13px;line-height:1;font-family:inherit;white-space:nowrap;cursor:pointer;
}
.plan-agenda-chip:hover{background:var(--bg)}
.plan-agenda-chip.on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent);font-weight:700}
.plan-agenda-wknav{
  display:flex;gap:7px;padding:0 0 12px;align-items:center;
}
.plan-agenda-wknav .plan-agenda-chip{flex:1;justify-content:center}
.plan-agenda-wknav .wknav-arrow{width:44px;flex:0 0 44px;padding:0;justify-content:center}
.plan-agenda-daybar{
  position:sticky;top:0;z-index:5;
  display:flex;align-items:center;gap:10px;
  padding:9px 4px 8px;margin:6px 0 8px;
  background:var(--bg);border-bottom:1px solid var(--border);
}
.plan-agenda-daybar b{
  font-size:12px;font-weight:800;letter-spacing:.09em;text-transform:uppercase;color:var(--text);
  flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
}
.plan-agenda-daybar .win{
  font-size:11px;color:var(--muted);font-family:ui-monospace,'Cascadia Code',monospace;
  white-space:nowrap;
}
.plan-agenda-daybar .charge{
  width:56px;height:5px;flex:0 0 56px;border-radius:3px;background:var(--border);overflow:hidden;
}
.plan-agenda-daybar .charge i{display:block;height:100%;background:var(--accent)}
.plan-agenda-daybar .charge i.hot{background:var(--warn)}
.plan-agenda-daybar.today b{color:var(--accent)}
.plan-agenda-day{position:relative;padding-left:50px;margin-bottom:4px}
.plan-agenda-hours{
  position:absolute;left:0;top:0;bottom:0;width:44px;
  pointer-events:none;
}
.plan-agenda-hours i{
  position:absolute;right:6px;font-style:normal;font-size:10px;color:var(--muted);
  font-family:ui-monospace,'Cascadia Code',monospace;transform:translateY(-50%);
}
.plan-agenda-tl{position:relative}
.plan-agenda-grid{
  position:absolute;left:0;right:0;height:1px;background:var(--border);opacity:.5;
}
.plan-agenda-slot{
  position:absolute;left:0;right:0;
  border-radius:10px;padding:7px 11px 7px 14px;overflow:hidden;
  color:#0f172a;display:flex;flex-direction:column;justify-content:center;gap:1px;
  cursor:pointer;
}
.plan-agenda-slot .rail{position:absolute;left:0;top:0;bottom:0;width:5px;background:rgba(15,23,42,.4)}
.plan-agenda-slot .l1{font-size:14px;font-weight:800;letter-spacing:-.2px;
  display:flex;align-items:center;gap:6px;padding-right:60px;min-width:0}
.plan-agenda-slot .l1 em{font-style:normal;overflow:hidden;text-overflow:ellipsis;
  white-space:nowrap;min-width:0;flex:1}
.plan-agenda-slot .l2{font-size:11.5px;font-weight:600;color:#334155;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.plan-agenda-slot .l3{font-size:10.5px;font-weight:600;color:#475569;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:flex;gap:8px;align-items:center}
.plan-agenda-slot .dur{
  position:absolute;right:10px;top:8px;font-size:11.5px;font-weight:800;color:#1e293b;
  font-family:ui-monospace,'Cascadia Code',monospace;
}
.plan-agenda-slot .exig{
  margin-top:3px;background:#fef08a;border:1px solid #eab308;color:#713f12;
  font-size:10px;font-weight:800;border-radius:5px;padding:2px 6px;align-self:flex-start;
  max-width:100%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
}
.plan-agenda-slot.done{opacity:.5;filter:grayscale(35%)}
.plan-agenda-slot.live{outline:2px solid var(--accent);outline-offset:-2px}
.plan-agenda-slot.fsc{box-shadow:0 0 0 2px rgba(16,185,129,.95)}
.plan-agenda-slot.hatch::after{content:"";position:absolute;inset:0;pointer-events:none;
  background:repeating-linear-gradient(135deg,transparent 0 7px,rgba(15,23,42,.14) 7px 14px)}
.plan-agenda-slot.canc{outline:2px solid var(--danger);outline-offset:-2px;animation:relanceLigne 1.4s ease-in-out infinite}
.perf-eco .plan-agenda-slot.canc,.reduce-anim .plan-agenda-slot.canc{animation:none}
.plan-agenda-slot .exig.relance{background:var(--danger);border-color:var(--danger);color:white}
.plan-agenda-slot.short .exig.relance{display:block}
.plan-agenda-slot.canc::before{
  content:"";position:absolute;top:8px;bottom:8px;left:50%;width:2px;
  background:var(--danger);opacity:.35;transform:rotate(-8deg);
}
.plan-agenda-slot.short{padding:5px 11px 5px 14px}
.plan-agenda-slot.short .l2,.plan-agenda-slot.short .l3,
.plan-agenda-slot.short .exig{display:none}
.plan-agenda-slot.short .l1{font-size:12.5px;padding-right:50px}
.plan-agenda-now{
  position:absolute;left:0;right:0;height:2px;z-index:4;
  background:var(--danger);box-shadow:0 0 8px var(--danger);
  pointer-events:none;
}
.plan-agenda-now b{
  position:absolute;left:-50px;top:-9px;background:var(--danger);color:#ffffff;
  font-size:9.5px;font-weight:800;border-radius:9px;padding:2px 6px;
  font-family:ui-monospace,'Cascadia Code',monospace;
}
.plan-agenda-off{
  padding:22px 12px;text-align:center;color:var(--muted);font-size:12.5px;
  border:1px dashed var(--border);border-radius:10px;margin-bottom:8px;
}
/* ── Mode paysage : jours empilés en portrait → jours en colonnes ─── */
.plan-agenda--paysage{padding:8px 12px 12px}
.plan-agenda--paysage .plan-agenda-machines,
.plan-agenda--paysage .plan-agenda-wknav{margin-bottom:8px}
.plan-agenda-week{
  display:grid;grid-auto-flow:column;
  grid-auto-columns:minmax(160px, 1fr);
  gap:8px;
  overflow-x:auto;-webkit-overflow-scrolling:touch;
  scrollbar-width:thin;padding-bottom:8px;
}
.plan-agenda-week::-webkit-scrollbar{height:6px}
.plan-agenda-week::-webkit-scrollbar-thumb{background:var(--border);border-radius:3px}
.plan-agenda-wcol{
  display:flex;flex-direction:column;min-width:0;
  border:1px solid var(--border);border-radius:12px;background:var(--card);
  overflow:hidden;
}
.plan-agenda-wcol-head{
  padding:8px 10px;border-bottom:1px solid var(--border);background:var(--card);
  display:flex;flex-direction:column;gap:4px;flex:0 0 auto;
}
.plan-agenda-wcol-head b{font-size:12.5px;font-weight:800;color:var(--text);letter-spacing:-.15px}
.plan-agenda-wcol-head .sub{display:flex;align-items:center;gap:6px;font-size:10.5px;color:var(--muted)}
.plan-agenda-wcol-head .sub .win{font-family:ui-monospace,'Cascadia Code',monospace}
.plan-agenda-wcol-head .charge{
  flex:1;height:4px;border-radius:2px;background:var(--border);overflow:hidden;
}
.plan-agenda-wcol-head .charge i{display:block;height:100%;background:var(--accent)}
.plan-agenda-wcol-head .charge i.hot{background:var(--warn)}
.plan-agenda-wcol.today .plan-agenda-wcol-head b{color:var(--accent)}
.plan-agenda-wcol-body{
  flex:1 1 auto;min-height:0;position:relative;
  padding:6px 4px 6px 40px;overflow-y:auto;-webkit-overflow-scrolling:touch;
}
.plan-agenda-wcol .plan-agenda-hours{width:36px}
.plan-agenda-wcol .plan-agenda-hours i{font-size:9px;right:5px}
.plan-agenda-wcol .plan-agenda-slot{left:0;right:0}
.plan-agenda-wcol .plan-agenda-slot .dur{font-size:10px;top:5px;right:6px}
.plan-agenda-wcol .plan-agenda-slot .l1{font-size:12px;padding-right:38px;gap:4px}
.plan-agenda-wcol .plan-agenda-slot .l2,
.plan-agenda-wcol .plan-agenda-slot .l3{font-size:10px}
.plan-agenda-wcol .plan-agenda-off{padding:12px 8px;font-size:11px;margin:6px 4px}

.plan-agenda-fab{
  position:fixed;right:16px;bottom:calc(20px + env(safe-area-inset-bottom));
  width:54px;height:54px;border-radius:50%;border:0;cursor:pointer;
  background:var(--accent);color:var(--bg);z-index:100;
  display:flex;align-items:center;justify-content:center;
  box-shadow:0 8px 22px color-mix(in srgb,var(--accent) 34%,transparent);
}
/* La topbar mobile porte déjà le titre en mode <900px ; on cache le header
   plein pour libérer la hauteur sur l'agenda. */
@media (max-width:700px){
  body.has-topbar .planning-container .header{display:none}
  body.has-topbar .planning-container>section.sec{display:none}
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
<script src="/static/mysifa_rvgi_picker.js?v=19"></script>
<script src="/static/motion.js" defer></script>
<div class="sidebar-overlay" id="sb-ov"></div>
<div id="app"></div>
<script src="/static/support_widget.js"></script>
<script>window.__MYSIFA_APP__='planning';</script>
<link rel="stylesheet" href="/static/mysifa_mobile.css?v=3">
<link rel="stylesheet" href="/static/mysifa_dock.css?v=3">
<link rel="stylesheet" href="/static/mysifa_postit.css?v=12">
<link rel="stylesheet" href="/static/mysifa_cmdk.css">
<script src="/static/mysifa_dock.js?v=5"></script>
<script src="/static/mysifa_postit.js?v=16"></script>
<script src="/static/mysifa_cmdk.js?v=3"></script>
<script src="/static/mysifa_calc.js"></script>
<script src="/static/mysifa_ai_chat.js?v=5"></script>
<script src="/static/chat_mentions.js?v=2"></script>
<script src="/static/chat_widget.js?v=24"></script>
<script src="/static/chat_widget_v2.js?v=12"></script>
<script src="/static/mysifa_cal_rappel.js?v=9"></script>
<script src="/static/mysifa_guides.js?v=__V_LABEL__-vl1"></script>
<!-- Adresse de la page : machine, vue, horizon, semaine, fenêtre ouverte (url-etat.md). -->
<script src="/static/mysifa_url.js?v=4"></script>
<script src="/static/planning_url.js?v=8"></script>
<script src="/static/mysifa_bulles.js?v=1"></script>
<script src="/static/planning_stock_matiere.js?v=13"></script>
<script src="/static/planning_controle_of.js?v=2"></script>
<script src="/static/planning_historique.js?v=4"></script>
<link rel="stylesheet" href="/static/mysifa_devis_prix.css?v=1">
<script src="/static/mysifa_devis_prix.js?v=1"></script>
<script src="/static/mysifa_traceur_pdf.js?v=3"></script>
<script>
// Handler d'erreurs installé *avant* le script principal (capte aussi les erreurs de parsing).
function showFatal(message, lineno, colno, extra){
  try{
    const msg = message ? String(message) : "Erreur inconnue";
    const loc = (lineno||colno) ? (`\\n\\nLigne: ${lineno||'?'}, Col: ${colno||'?'}`) : "";
    const more = extra ? (`\\n\\n${String(extra)}`) : "";
    const pre = document.createElement("pre");
    pre.style.cssText="position:fixed;inset:12px;z-index:9999;background:rgba(17,24,39,.96);color:#f1f5f9;border:1px solid rgba(148,163,184,.25);border-radius:14px;padding:14px;overflow:auto;font:12px/1.45 ui-monospace,Consolas,monospace;white-space:pre-wrap";
    pre.textContent="MySifa / Planning — erreur JS\\n\\n"+msg+loc+more+"\\n\\nOuvrez la console (F12) pour le détail.";
    document.body.appendChild(pre);
  }catch(e){}
}
window.addEventListener("error", (e)=>showFatal(e.message, e.lineno, e.colno, (e.error && e.error.stack) ? e.error.stack : ""));
window.addEventListener("unhandledrejection", (e)=>{
  const r=e.reason;
  let extra="";
  if(r instanceof Error) extra=r.message+(r.stack?("\\n"+r.stack):"");
  else if(r&&typeof r.json==="function") extra="Réponse HTTP "+(r.status||"?")+" — détail dans la console (F12)";
  else extra=String(r||"");
  showFatal("Promise rejection", 0, 0, extra);
});
</script>
<script>
/*__FSC_LABEL__*/
let MID=__MACHINE_ID__;
const DN=["Dim","Lun","Mar","Mer","Jeu","Ven","Sam"];
const MIND=0.75,MAXD=720;
const CC=["#93c5fd","#c4b5fd","#6ee7b7","#fde68a","#fca5a5","#67e8f9","#a5b4fc","#bbf7d0","#f0abfc","#fdba74"];
// Palette étendue pour le picker de couleurs (pastels en premier, saturés ensuite)
const PALETTE=[
  // Pastels (cohérents avec la palette par défaut)
  "#93c5fd","#c4b5fd","#6ee7b7","#fde68a","#fca5a5","#67e8f9",
  "#a5b4fc","#bbf7d0","#f0abfc","#fdba74","#99f6e4","#fef08a",
  "#bfdbfe","#ddd6fe","#a7f3d0","#fecaca","#fed7aa","#e9d5ff",
  // Saturés (pour surcharge manuelle)
  "#3b82f6","#8b5cf6","#10b981","#f59e0b","#ef4444","#06b6d4",
  "#6366f1","#22c55e","#d946ef","#f97316","#64748b","#94a3b8",
];
const MACHINE_ORDER=["Cohésio 1","Cohésio 2","DSI","Repiquage"];
const DEFAULTS_BY_KEY={
  "C1":{pair:{week:{s:5,e:20},fri:{s:7,e:19}},impair:{week:{s:5,e:20},fri:{s:7,e:19}}}, // Cohésio 1
  // Cohésio 2
  // - semaine paire  : lun–jeu 05:00–13:00 ; ven 06:00–13:00
  // - semaine impaire: lun–jeu 13:00–20:00 ; ven 14:00–20:00
  "C2":{pair:{week:{s:5,e:13},fri:{s:6,e:13}},impair:{week:{s:13,e:20},fri:{s:14,e:20}}},
  "DSI":{pair:{week:{s:8,e:14},fri:{s:8,e:14}},impair:{week:{s:8,e:14},fri:{s:8,e:14}}}, // DSI
  "REP":{pair:{week:{s:6,e:20},fri:{s:7,e:19}},impair:{week:{s:6,e:20},fri:{s:7,e:19}}}, // Repiquage
};
const DAY_API={1:"lundi",2:"mardi",3:"mercredi",4:"jeudi",5:"vendredi",6:"samedi"};
const DAY_FIELD={1:"horaires_lundi",2:"horaires_mardi",3:"horaires_mercredi",4:"horaires_jeudi",5:"horaires_vendredi",6:"horaires_samedi"};
const PLANNING_VUES=[
  {key:"prod", label:"Planning : Production"},
  {key:"expe", label:"Planning : Expédition"},
  {key:"prod_expe", label:"Planning : Production + Expédition"},
];
function parsePlanningVueParam(){
  const v=new URLSearchParams(location.search||"").get("vue");
  if(v==="expe") return "expe";
  if(v==="prod_expe") return "prod_expe";
  return "prod";
}
function planningVueLabel(){
  const item=PLANNING_VUES.find(x=>x.key===S.planningVue);
  return item?item.label:"Planning : Production";
}
function planningVueTopbarTitle(){ return planningVueLabel(); }
function renderPlanningVueSelect(){
  return `<select class="planning-vue-sel" aria-label="Mode planning" onchange="setPlanningVue(this.value)">${
    PLANNING_VUES.map(v=>`<option value="${escAttr(v.key)}"${S.planningVue===v.key?" selected":""}>${escHtml(v.label)}</option>`).join("")
  }</select>`;
}
function setPlanningVue(key){
  if(!PLANNING_VUES.some(x=>x.key===key)) key="prod";
  const sp=new URLSearchParams(location.search||"");
  if(key==="expe") sp.set("vue","expe");
  else if(key==="prod_expe") sp.set("vue","prod_expe");
  else sp.delete("vue");
  location.href="/planning?"+sp.toString();
}
function setPlanningTab(tab){
  S.planningTab=tab;
  render();
}
function renderPlanningMobileTopbar(sub){
  const subTxt=sub||"Timeline machines, dossiers et horaires";
  return `<div class="mobile-topbar"><button type="button" class="mobile-menu-btn" onclick="toggleSidebar()" aria-label="Menu"><span style="display: inline-flex; align-items: center; flex-shrink: 0;">${icon('menu',20)}</span></button><div><div class="mobile-topbar-title">${escHtml(planningVueTopbarTitle())}</div><div class="mobile-topbar-sub">${escHtml(subTxt)}</div></div><button type="button" class="mobile-home-btn" onclick="location.href='/'" aria-label="Accueil"><span style="display: inline-flex; align-items: center; flex-shrink: 0;">${icon('home',20)}</span></button></div>`;
}
function appendPlanningVueParam(sp){
  if(S.planningVue==="expe") sp.set("vue","expe");
  else if(S.planningVue==="prod_expe") sp.set("vue","prod_expe");
  return sp;
}
let _planView=localStorage.getItem("mysifa.planning.view")||"2w";
let S={machine:null,machines:[],entries:[],timeline:[],wo:0,loading:true,holidays:{},dayWorked:{},dayHoraires:{},weekComments:{},dayComments:{},view:_planView,
  planningVue:parsePlanningVueParam(),
  planningTab:"timeline",
  contactOpen:false,contactSubject:"",contactMessage:"",contactSending:false,searchQuery:"",tlSearchQuery:"",tlSearchIdx:0,activeDossier:null,
  tlTotalDays:5,machineHoursPerDay:16};
// Adresse de la page (machine, vue, horizon, semaine, fenêtre ouverte) :
// static/planning_url.js, chargé avant ce script.
let _allTlMatches=[];
let ME=null;
let PENDING_OF_COUNT=0;
// Pastilles Production et Rentabilite : memes compteurs et memes routes que la
// sidebar de MyProd (loadProdEcartsCount / loadDevisATraiterCount).
let ECARTS_COUNT=0;
let DEVIS_A_TRAITER_COUNT=0;
// Natures d'outil de la section « Outils » (meme source que MyProd).
let OUTILS_NATURES=[];
let CAN_EDIT=false;
let IS_DIR_OR_SUPER=false;
// Rôle « commercial » : lecture seule sur le planning + accès à la modal dossier en consultation
// (champs désactivés, boutons Enregistrer/Supprimer/À destocker masqués, œil OF conservé).
let IS_PLANNING_RO_ROLE=false;
const IS_OF_ADMIN=__IS_OF_ADMIN__;
let SHOW_DOSSIERS=false;
let _autoScrollKey=null;
let _suppressAutoScroll=false;
let _showAllTermine=false;   // true = montrer tous les terminés; false = seulement les 2 derniers
const TERMINE_KEEP=2;        // nombre de terminés toujours visibles en bas de la pile

async function parseApiError(res){
  let msg="Erreur "+res.status;
  try{
    const j=await res.json();
    const d=j&&j.detail;
    if(typeof d==="string") msg=d;
    else if(Array.isArray(d)) msg=d.map(x=>(x&&x.msg)?x.msg:JSON.stringify(x)).join(" ");
    else if(d&&typeof d==="object"&&d.message) msg=d.message;
    else if(d) msg=JSON.stringify(d);
  }catch(_){}
  const err=new Error(msg);
  err.status=res.status;
  return err;
}
function apiErrorMessage(e,fallback){
  if(e&&e.message) return e.message;
  return fallback||"Erreur";
}
// ── Gel des dossiers dont le camion part bientôt ────────────────────────────
//
// Passé H-48 de l'enlèvement, un geste qui repousse un dossier n'est plus
// refusé ni accepté en silence : le serveur renvoie 409 avec le code
// "gel_transport" et la liste de ce qui casse, et c'est ici qu'on demande à
// l'écran de l'assumer. La confirmation est renvoyée dans le MÊME geste,
// enrichi de `confirme_gel` et du motif — pas dans un second endpoint : le
// planning n'a ainsi qu'un seul chemin d'écriture, déjà journalisé.
//
// La fenêtre vit dans son propre conteneur, jamais dans #mroot : le gel se
// déclenche souvent depuis une modale déjà ouverte (insertion d'un dossier),
// et réécrire #mroot la ferait disparaître sous les doigts du planificateur.
let _gelResolve=null;
function fermerGel(valide){
  if(valide){
    const motif=(document.getElementById("gel-motif")?.value||"").trim();
    if(!motif){
      const h=document.getElementById("gel-hint");
      if(h){ h.textContent="Motif requis — une phrase suffit, elle part au journal."; h.style.color="var(--danger)"; }
      document.getElementById("gel-motif")?.focus();
      return;
    }
    const root=document.getElementById("gelroot"); if(root) root.remove();
    const r=_gelResolve; _gelResolve=null; if(r) r(motif);
    return;
  }
  const root=document.getElementById("gelroot"); if(root) root.remove();
  const r=_gelResolve; _gelResolve=null; if(r) r(null);
}
function demanderConfirmationGel(d){
  return new Promise(resolve=>{
    _gelResolve=resolve;
    const vieux=document.getElementById("gelroot"); if(vieux) vieux.remove();
    const lst=Array.isArray(d.dossiers)?d.dossiers:[];
    const lignes=lst.map(x=>`<li style="margin:0 0 8px;line-height:1.45">${escHtml(x.message||"")}</li>`).join("");
    const el=document.createElement("div");
    el.id="gelroot";
    el.innerHTML=`<div class="mo" style="z-index:1200" onclick="if(event.target===this)fermerGel(false)">
      <div class="md" style="width:640px">
        <h3 style="margin:0 0 6px;font-size:18px;font-family:var(--mono);color:var(--text)">Dossier gelé</h3>
        <p style="margin:0 0 14px;font-size:13px;color:var(--muted)">${escHtml(d.message||"")}</p>
        <ul style="margin:0 0 18px;padding-left:18px;font-size:13px;color:var(--text)">${lignes}</ul>
        <div class="fd"><label>Motif</label>
          <textarea id="gel-motif" rows="3" placeholder="Ex : accord client obtenu pour livrer le 12, urgence machine sur le dossier amont…"
            style="width:100%;padding:10px 12px;border:1px solid var(--border2);border-radius:10px;background:var(--bg);color:var(--text);font-size:13px;font-family:inherit;resize:vertical;outline:none"></textarea></div>
        <div id="gel-hint" style="font-size:12px;color:var(--muted);margin:6px 0 16px">Le motif est enregistré au journal des actions avec votre nom.</div>
        <div class="md-acts" style="display:flex;align-items:center;justify-content:flex-end;gap:10px">
          <button class="btn-s" onclick="fermerGel(false)">Ne rien changer</button>
          <button class="btn-p" onclick="fermerGel(true)">J'ai compris, je maintiens</button>
        </div>
      </div></div>`;
    document.body.appendChild(el);
    setTimeout(()=>{document.getElementById("gel-motif")?.focus();},30);
  });
}
// Le même geste, signé : dans le corps quand il y en a un, en paramètre d'URL
// pour les rares endpoints qui n'en ont pas (remise des jours par défaut).
function gelSigner(p,o,motif){
  const out={...o};
  if(typeof out.body==="string"&&out.body.trim().startsWith("{")){
    try{
      const b=JSON.parse(out.body);
      b.confirme_gel=true; b.motif_gel=motif;
      out.body=JSON.stringify(b);
      return {p,o:out};
    }catch(_){}
  }
  const sep=p.includes("?")?"&":"?";
  return {p:p+sep+"confirme_gel=1&motif_gel="+encodeURIComponent(motif),o:out};
}
async function _apiAppel(p,o,gelPossible){
  const r=await fetch(`/api/planning${p}`,{credentials:"include",headers:{"Content-Type":"application/json",...(o.headers||{})},...o});
  if(!r.ok){
    if(r.status===409&&gelPossible){
      let d=null;
      try{ const j=await r.clone().json(); d=j&&j.detail; }catch(_){}
      if(d&&d.code==="gel_transport"){
        const motif=await demanderConfirmationGel(d);
        if(motif===null){
          const e=new Error("Geste annulé — rien n'a bougé.");
          e.status=409; e.gelAnnule=true;
          throw e;
        }
        const suite=gelSigner(p,o,motif);
        return _apiAppel(suite.p,suite.o,false);
      }
    }
    throw await parseApiError(r);
  }
  const ct=r.headers.get("content-type")||"";
  if(ct.includes("application/json")) return r.json();
  return null;
}
function api(p,o={}){ return _apiAppel(p,o,true); }

/* Les routes qui ne vivent PAS sous /api/planning. `api()` préfixe tout par
   /api/planning : appeler /api/rvgi/... avec lui donne
   /api/planning/api/rvgi/... — un 404 silencieux, avalé par le catch de
   l'appelant. C'est ce qui faisait perdre le rattachement RVGI de tout
   dossier créé depuis la modale (voir rvgiPoserEnAttente). */
async function apiAbs(p,o={}){
  const r=await fetch(p,{credentials:"include",
    headers:{"Content-Type":"application/json",...(o.headers||{})},...o});
  if(!r.ok) throw await parseApiError(r);
  const ct=r.headers.get("content-type")||"";
  return ct.includes("application/json")?r.json():null;
}

let _pToastTimer=null;
function showToast(message,type){
  const t=type==="danger"?"danger":type==="info"?"info":"success";
  let el=document.getElementById("p-toast");
  if(!el){
    el=document.createElement("div");
    el.id="p-toast";
    el.className="p-toast";
    document.body.appendChild(el);
  }
  el.className="p-toast "+t;
  el.textContent=message;
  el.style.display="block";
  if(_pToastTimer) clearTimeout(_pToastTimer);
  _pToastTimer=setTimeout(()=>{el.style.display="none";_pToastTimer=null;},3400);
}

async function packTerminesToNow(){
  if(!CAN_EDIT||!MID) return;
  if(!confirm("Recaler les dossiers terminés les uns derrière les autres (fin = maintenant) ?")) return;
  try{
    const res=await fetch(`/api/planning/machines/${MID}/pack-termines`,{
      method:"POST",
      credentials:"include",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({})
    });
    if(!res.ok){
      const j=await res.json().catch(()=>({}));
      const d=j.detail;
      const msg=typeof d==="string"?d:(Array.isArray(d)?d.map(x=>x.msg||JSON.stringify(x)).join(" "):"Erreur recalage terminés.");
      showToast(msg,"danger");
      return;
    }
    const j=await res.json().catch(()=>({}));
    showToast(`Terminés recalés (${j.updated||0}).`,"success");
  }catch(_){
    showToast("Erreur réseau.","danger");
  }
  await load();
}

async function packAttenteAfterEnCours(){
  if(!CAN_EDIT||!MID) return;
  if(!confirm("Recaler les dossiers en attente les uns derrière les autres (après le dossier en cours) ?")) return;
  try{
    const res=await fetch(`/api/planning/machines/${MID}/pack-attente`,{
      method:"POST",
      credentials:"include",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({})
    });
    if(!res.ok){
      const j=await res.json().catch(()=>({}));
      const d=j.detail;
      const msg=typeof d==="string"?d:(Array.isArray(d)?d.map(x=>x.msg||JSON.stringify(x)).join(" "):"Erreur recalage en attente.");
      showToast(msg,"danger");
      return;
    }
    const j=await res.json().catch(()=>({}));
    showToast(`En attente recalés (${j.updated||0}).`,"success");
  }catch(_){
    showToast("Erreur réseau.","danger");
  }
  await load();
}

async function packTerminesBeforeEnCoursAll(){
  if(!CAN_EDIT) return;
  if(!confirm("Replacer les dossiers terminés avant le dossier en cours sur chaque machine ?")) return;
  try{
    const res=await fetch(`/api/planning/pack-termines-before-en-cours`,{
      method:"POST",
      credentials:"include",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({})
    });
    if(!res.ok){
      const j=await res.json().catch(()=>({}));
      const d=j.detail;
      const msg=typeof d==="string"?d:(Array.isArray(d)?d.map(x=>x.msg||JSON.stringify(x)).join(" "):"Erreur recalage terminés (toutes machines).");
      showToast(msg,"danger");
      return;
    }
    const j=await res.json().catch(()=>({}));
    const arr=Array.isArray(j.machines)?j.machines:[];
    const tot=arr.reduce((s,x)=>s+(Number(x.updated)||0),0);
    showToast(`Terminés replacés (total: ${tot}).`,"success");
  }catch(_){
    showToast("Erreur réseau.","danger");
  }
  await load();
}

(function initSlotResize(){
  if(window.__mysifaPlanResize) return;
  window.__mysifaPlanResize=true;
  let resizing=null;
  const MIN_DUREE_H=0.75; // aligné avec la validation backend (planning.update_entry)
  const MAX_DUREE_H=720;
  document.addEventListener("mousedown",function(e){
    if(!CAN_EDIT||!MID) return;
    const handle=e.target&&e.target.closest&&e.target.closest("[data-resize='1']");
    if(!handle) return;
    const slot=handle.closest(".slot");
    if(!slot) return;
    const tlBar=slot.closest(".tl-bar");
    if(!tlBar) return;
    const eidStr=String(handle.dataset.eid||"");
    let entry=(S.timeline||[]).find(s=>String(s.entry_id||"")===eidStr);
    if(!entry&&S.entries&&S.entries.length){
      const ent=S.entries.find(x=>String(x.id)===eidStr);
      if(ent) entry={entry_id:ent.id,duree_heures:ent.duree_heures};
    }
    if(!entry) return;
    // Modèle semaine : sert à convertir les pixels en heures OUVRÉES.
    // Le delta de durée est ainsi correct même si le slot est tronqué
    // (dossier à cheval sur 2 semaines) — on ajoute des heures, on ne
    // fait plus de règle de trois sur la largeur visible.
    const tlWrap=slot.closest(".tl-wrap");
    const mon=tlWrap?new Date(+tlWrap.dataset.mon):null;
    let weekTot=null;
    if(mon&&!isNaN(mon.getTime())){
      const wm=computeTlWeekModel(mon);
      if(!wm.err&&wm.tot>0) weekTot=wm.tot;
    }
    if(weekTot==null) return;
    e.preventDefault();
    e.stopPropagation();
    const tlRect=tlBar.getBoundingClientRect();
    const pxPerPct=tlRect.width/100||1;
    const startWpct=parseFloat(slot.style.width)||1;
    const startDuree=Math.max(MIN_DUREE_H,parseFloat(entry.duree_heures)||MIN_DUREE_H);
    const _prevCursor=slot.style.cursor||"";
    const preview=document.createElement("div");
    preview.className="slot-resize-preview";
    preview.textContent=fmtDur(startDuree);
    slot.appendChild(preview);
    slot.style.cursor="ew-resize";
    resizing={
      slot,
      eid:eidStr,
      startX:e.clientX,
      startWpct,
      pxPerPct,
      startDuree,
      weekTot,
      preview,
      _prevCursor
    };
  },true);
  document.addEventListener("mousemove",function(e){
    if(!resizing) return;
    const dx=e.clientX-resizing.startX;
    // px → % de la barre semaine → heures ouvrées de la semaine
    const deltaH=(dx/resizing.pxPerPct)/100*resizing.weekTot;
    const newDuree=Math.min(MAX_DUREE_H,Math.max(MIN_DUREE_H,resizing.startDuree+deltaH));
    const snapped=Math.round(newDuree*4)/4; // aperçu = valeur qui sera enregistrée (pas de quart d'heure fantôme)
    const effDeltaPct=((newDuree-resizing.startDuree)/resizing.weekTot)*100;
    // La largeur peut dépasser la fin de semaine pendant le drag : au relâchement,
    // le rechargement redécoupe le slot sur la/les semaine(s) suivante(s).
    resizing.slot.style.width=Math.max(0.5,resizing.startWpct+effDeltaPct)+"%";
    resizing.preview.textContent=fmtDur(snapped);
    resizing._liveNewDuree=newDuree;
  });
  document.addEventListener("mouseup",async function(){
    if(!resizing) return;
    const{slot,eid,preview,startDuree,startWpct,_prevCursor}=resizing;
    preview.remove();
    slot.style.cursor=_prevCursor||"";
    const live=resizing._liveNewDuree;
    resizing=null;
    if(live==null){
      slot.style.width=startWpct+"%";
      return;
    }
    const rounded=Math.min(MAX_DUREE_H,Math.max(MIN_DUREE_H,Math.round(live*4)/4));
    if(Math.abs(rounded-startDuree)<1e-6){
      slot.style.width=startWpct+"%";
      return;
    }
    // Durée seule : le backend recalcule planned_end en heures ouvrées machine
    // (il traverse les semaines, dimanches et jours non travaillés exclus).
    // planned_end_manual:false purge aussi un éventuel ancien override manuel.
    const payload={duree_heures:rounded,planned_end_manual:false};
    let ok=false;
    try{
      const res=await fetch(`/api/planning/machines/${MID}/entries/${eid}`,{
        method:"PUT",
        credentials:"include",
        headers:{"Content-Type":"application/json"},
        body:JSON.stringify(payload)
      });
      if(!res.ok){
        const j=await res.json().catch(()=>({}));
        const d=j.detail;
        const msg=typeof d==="string"?d:(Array.isArray(d)?d.map(x=>x.msg||JSON.stringify(x)).join(" "):"Erreur mise à jour durée.");
        showToast(msg,"danger");
      }else{
        showToast("Durée mise à jour : "+fmtDur(rounded),"success");
        ok=true;
      }
    }catch(_){
      showToast("Erreur réseau.","danger");
    }
    if(!ok){
      slot.style.width=startWpct+"%";
      return;
    }
    await load();
  });
})();

function fmtPlanningIso(d){
  if(!d||!(d instanceof Date)||isNaN(d.getTime())) return"";
  const y=d.getFullYear(),mo=String(d.getMonth()+1).padStart(2,"0"),da=String(d.getDate()).padStart(2,"0");
  const hh=String(d.getHours()).padStart(2,"0"),mi=String(d.getMinutes()).padStart(2,"0"),ss=String(d.getSeconds()).padStart(2,"0");
  return y+"-"+mo+"-"+da+"T"+hh+":"+mi+":"+ss;
}

(function initTermineTlSlide(){
  if(window.__mysifaTermineSlide) return;
  window.__mysifaTermineSlide=true;
  let st=null;
  document.addEventListener("mousedown",function(e){
    if(!CAN_EDIT||!MID) return;
    if(e.target&&e.target.closest&&e.target.closest("[data-resize='1']")) return;
    const slot=e.target&&e.target.closest&&e.target.closest("#tl-blocks-container .slot.slot-termine-movable");
    if(!slot) return;
    const tlBar=slot.closest(".tl-bar"),tlWrap=slot.closest(".tl-wrap");
    if(!tlBar||!tlWrap) return;
    const p0=slot.dataset.plannedStart,p1=slot.dataset.plannedEnd;
    if(!p0||!p1) return;
    const o0=new Date(p0),o1=new Date(p1);
    if(isNaN(o0.getTime())||isNaN(o1.getTime())) return;
    const mon=new Date(+tlWrap.dataset.mon);
    if(isNaN(mon.getTime())) return;
    e.preventDefault();
    try{hideTip();}catch(_){}
    const tlRect=tlBar.getBoundingClientRect();
    const origLeftPct=parseFloat(slot.style.left)||0;
    const wPct=parseFloat(slot.style.width)||0.5;
    st={
      slot,
      eid:String(slot.dataset.eid||""),
      startX:e.clientX,
      tlRect,
      origLeftPct,
      wPct,
      origStartMs:o0.getTime(),
      origEndMs:o1.getTime()
    };
  });
  document.addEventListener("mousemove",function(e){
    if(!st) return;
    const dx=e.clientX-st.startX;
    if(Math.abs(dx)<3) return;
    st.moved=true;
    const tw=st.tlRect.width||1;
    const rawLeft=st.origLeftPct+dx/tw*100;
    const newLeft=Math.max(0,Math.min(100-st.wPct,rawLeft));
    st.slot.style.left=newLeft+"%";
    st._effLeft=newLeft;
  });
  document.addEventListener("mouseup",async function(){
    if(!st) return;
    const ctx=st;
    st=null;
    if(!ctx.moved){
      ctx.slot.style.left=ctx.origLeftPct+"%";
      return;
    }
    const newLeft=ctx._effLeft!=null?ctx._effLeft:ctx.origLeftPct;
    const tlWrap2=ctx.slot.closest(".tl-wrap");
    const mon=new Date(+(tlWrap2&&tlWrap2.dataset?tlWrap2.dataset.mon:NaN));
    let ns,ne,skip=false;
    if(isNaN(mon.getTime())) skip=true;
    else{
      const wm=computeTlWeekModel(mon);
      if(wm.err){
        const weekEnd=addD(mon,7);
        const weekSpanMs=weekEnd.getTime()-mon.getTime();
        if(weekSpanMs<=0) skip=true;
        else{
          const effMs=((newLeft-ctx.origLeftPct)/100)*weekSpanMs;
          if(Math.abs(effMs)<3e4) skip=true;
          else{ns=new Date(ctx.origStartMs+effMs);ne=new Date(ctx.origEndMs+effMs);}
        }
      }else{
        const{tot,cols}=wm;
        const sp0=(ctx.origLeftPct/100)*tot;
        const ep0=((ctx.origLeftPct+ctx.wPct)/100)*tot;
        const dWork=ep0-sp0;
        const sp1=(newLeft/100)*tot;
        const ep1=Math.min(tot,sp1+dWork);
        if(Math.abs(sp1-sp0)<0.03) skip=true;
        else{ns=invCumulativeWorkH(sp1,cols,tot);ne=invCumulativeWorkH(ep1,cols,tot);}
      }
    }
    const ps=fmtPlanningIso(ns),pe=fmtPlanningIso(ne);
    ctx.slot.style.left=ctx.origLeftPct+"%";
    if(skip||!ps||!pe) return;
    try{
      const res=await fetch(`/api/planning/machines/${MID}/entries/${ctx.eid}`,{
        method:"PUT",
        credentials:"include",
        headers:{"Content-Type":"application/json"},
        body:JSON.stringify({planned_start:ps,planned_end:pe})
      });
      if(!res.ok){
        const j=await res.json().catch(()=>({}));
        const d=j.detail;
        const msg=typeof d==="string"?d:(Array.isArray(d)?d.map(x=>x.msg||JSON.stringify(x)).join(" "):"Impossible de déplacer le créneau.");
        showToast(msg,"danger");
      }else{
        showToast("Créneau déplacé.","success");
      }
    }catch(_){
      showToast("Erreur réseau.","danger");
    }
    await load();
  });
})();

async function load(){
  if(!MID){
    console.warn("Planning: aucune machine sélectionnée (MID=0)");
    S.loading=false;
    render();
    return;
  }
  S.loading=true;_showAllTermine=false;render();
  try{
    const showDossiers = !!(ME && isAdmin(ME));
    // Le rôle « commercial » a besoin de S.entries pour ouvrir la modal dossier
    // en lecture seule via double-clic sur un slot (mais ne voit pas la liste latérale).
    const loadEntriesForRO = !!(ME && ME.role==="commercial");
    // Important: la timeline persiste planned_start/planned_end en DB.
    // Pour que les statuts calculés (en_cours/termine) soient à jour après un reorder,
    // on charge d'abord la timeline, puis la liste des entrées (admin + commercial RO).
    const [m, tl, activeDoss] = await Promise.all([
      api(`/machines/${MID}`),
      api(`/machines/${MID}/timeline`),
      loadActiveDossier()
    ]);
    S.machine = m;
    S.timeline = (tl && tl.slots) ? tl.slots : [];
    // Dossiers qui contredisent leur OF : chargé à part, une panne n'empêche
    // pas le planning de s'afficher.
    apiAbs('/api/of-planning/concordance?machine_id='+encodeURIComponent(MID))
      .then(r=>{ S.concordance=(r&&r.dossiers)||{}; render(); })
      .catch(()=>{ S.concordance={}; });
    S.activeDossier = activeDoss;
    chargerDevisPlanning();
    if(showDossiers || loadEntriesForRO){
      const en = await api(`/machines/${MID}/entries`);
      S.entries = en || [];
    }else{
      S.entries = [];
    }
    await Promise.all([loadHolidays(),loadDayWorked(),loadDayHoraires(),loadCalendarComments()]);
    // Stock matière des bobines : chargé à part, une panne n'empêche pas le
    // planning de s'afficher (static/planning_stock_matiere.js).
    pcoApresChargement();
    psmApresChargement().catch(()=>{});
    // Cohésio 2: les horaires alternent paire/impair → ne pas les "figer" en base.
  }catch(e){console.error(e)}
  S.loading=false;render();
}

async function loadDayWorked(){
  const mon=addD(getMon(new Date()),S.wo*7);
  const nb=S.view==="1w"?6:S.view==="4w"?27:13;
  const start=ymd(mon), end=ymd(addD(mon,nb));
  const rows=await api(`/machines/${MID}/day-work?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`);
  const map={};
  (rows||[]).forEach(r=>{map[String(r.date)]=!!(+r.is_worked);});
  S.dayWorked=map;
}

async function loadDayHoraires(){
  const mon=addD(getMon(new Date()),S.wo*7);
  const nb=S.view==="1w"?6:S.view==="4w"?27:13;
  const start=ymd(mon), end=ymd(addD(mon,nb));
  const rows=await api(`/machines/${MID}/day-horaires?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`);
  const map={};
  (rows||[]).forEach(r=>{
    map[String(r.date)]={
      s:r.heure_debut, e:r.heure_fin,
      je: (+r.journee_entiere===1)?1:0
    };
  });
  S.dayHoraires=map;
}

async function loadHolidays(){
  const mon=addD(getMon(new Date()),S.wo*7);
  const start=ymd(mon);
  const nb=S.view==="1w"?6:S.view==="4w"?27:13;
  const end=ymd(addD(mon,nb));
  const rows=await api(`/machines/${MID}/holidays?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`);
  const map={};
  (rows||[]).forEach(r=>{map[String(r.date)]=!!(+r.is_off);});
  S.holidays=map;
}

async function loadCalendarComments(){
  if(!MID) return;
  const mon=addD(getMon(new Date()),S.wo*7);
  const nb=S.view==="1w"?6:S.view==="4w"?27:13;
  const start=ymd(mon), end=ymd(addD(mon,nb));
  try{
    const data=await api(`/machines/${MID}/calendar-comments?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`);
    S.weekComments=(data&&data.week_comments)||{};
    S.dayComments=(data&&data.day_comments)||{};
  }catch(e){
    S.weekComments={};
    S.dayComments={};
  }
}

async function loadActiveDossier(){
  if(!MID) return null;
  try{
    const data=await api(`/machines/${MID}/active-dossier`);
    return data.dossier||null;
  }catch(e){ return null; }
}

async function setDayNonTravail(dateStr,isSaturday,nonTravailChecked){
  if(!CAN_EDIT) return;
  if(isSaturday){
    await api(`/machines/${MID}/day-work`,{method:"PUT",body:JSON.stringify({date:dateStr,is_worked:nonTravailChecked?0:1})});
  }else{
    await api(`/machines/${MID}/holidays`,{method:"PUT",body:JSON.stringify({date:dateStr,is_off:nonTravailChecked?1:0})});
    await api(`/machines/${MID}/day-work`,{method:"PUT",body:JSON.stringify({date:dateStr,is_worked:nonTravailChecked?0:1})});
  }
  await load();
}

async function resetDefaultDaysCohesio2(){
  if(!CAN_EDIT) return;
  if(machineKey()!=="C2") return;
  if(!confirm("Réinitialiser Cohésio 2 : remettre tous les jours sur la base des réglages (horaires + samedi travaillé) ?\\n\\nCela supprime les jours off et overrides (samedi) saisis manuellement pour cette machine.")) return;
  try{
    await api(`/machines/${MID}/reset-default-days`,{method:"POST"});
    await load();
  }catch(e){
    console.error(e);
    alert("Réinitialisation impossible (voir console).");
  }
}

function isDefaultMachineHoursC2(m){
  if(!m) return false;
  // Valeurs « génériques » issues du schéma (pas spécifiques Cohésio 2)
  return String(m.horaires_lundi||"").trim()==="5,21"
    && String(m.horaires_mardi||"").trim()==="5,21"
    && String(m.horaires_mercredi||"").trim()==="5,21"
    && String(m.horaires_jeudi||"").trim()==="5,21"
    && String(m.horaires_vendredi||"").trim()==="6,20";
}

function hhmmFromFloat(f){
  const h=Math.floor(f+1e-6),m=Math.round((f-h)*60);
  const hh=h+(m>=60?1:0),mm=((m%60)+60)%60;
  return pad(hh)+":"+pad(mm);
}

async function bootstrapCohesio2HoursFromDefaultsIfNeeded(){
  // Désactivé volontairement.
  // Cohésio 2 alterne les horaires selon semaine paire/impair.
  // Écrire un seul bloc horaires_* en base fige un seul planning et provoque des mélanges.
  return;
}

function colorForId(id){
  const custom=localStorage.getItem("mysifa.slot.color."+id);
  if(custom) return custom;
  const n=(id*2654435761)>>>0;
  return CC[n%CC.length];
}
// Couleur d'un dossier du planning. Une relance après annulation prend celle
// du passage annulé (annulation_source_id), sauf couleur choisie à la main
// sur la relance elle-même.
function couleurDossier(s,repli){
  const id=Number(s&&(s.entry_id||s.id))||repli||0;
  const src=Number(s&&s.annulation_source_id)||0;
  if(!src||localStorage.getItem("mysifa.slot.color."+id)) return colorForId(id);
  return colorForId(src);
}

// ── Color picker ─────────────────────────────────────────────────
let _cpkEl=null,_cpkEntryId=null;
function openColorPicker(entryId,anchorEl){
  closeColorPicker();
  _cpkEntryId=entryId;
  const cur=colorForId(entryId);
  const div=document.createElement("div");
  div.className="cpk";
  div.innerHTML=`<div class="cpk-title">Couleur du dossier</div>
<div class="cpk-grid">${PALETTE.map(c=>`<div class="cpk-sw${c===cur?" sel":""}" style="background:${c}" title="${c}" onclick="pickColor(${entryId},'${c}')"></div>`).join("")}</div>
<button class="cpk-reset" onclick="pickColor(${entryId},null)">Réinitialiser</button>`;
  document.body.appendChild(div);
  _cpkEl=div;
  // Positionner au-dessus/dessous de l'ancre
  const rect=anchorEl.getBoundingClientRect();
  const dw=div.offsetWidth||190,dh=div.offsetHeight||160;
  let left=rect.left,top=rect.bottom+6;
  if(left+dw>window.innerWidth-8) left=window.innerWidth-dw-8;
  if(top+dh>window.innerHeight-8) top=rect.top-dh-6;
  div.style.left=Math.max(8,left)+"px";
  div.style.top=Math.max(8,top)+"px";
  // Fermer au clic extérieur
  setTimeout(()=>document.addEventListener("click",_cpkOutside,{once:true,capture:true}),0);
}
function _cpkOutside(e){
  if(_cpkEl&&!_cpkEl.contains(e.target)) closeColorPicker();
  else setTimeout(()=>document.addEventListener("click",_cpkOutside,{once:true,capture:true}),0);
}
function closeColorPicker(){
  if(_cpkEl){_cpkEl.remove();_cpkEl=null;}
  document.removeEventListener("click",_cpkOutside,{capture:true});
}
function pickColor(entryId,color){
  if(color) localStorage.setItem("mysifa.slot.color."+entryId,color);
  else localStorage.removeItem("mysifa.slot.color."+entryId);
  closeColorPicker();
  load(); // redessine la timeline + légende
}

const pad=n=>String(n).padStart(2,"0");
function ymdate(d){return d.getFullYear()+"-"+pad(d.getMonth()+1)+"-"+pad(d.getDate());}
const ymd=ymdate;

// ── Filtrage intelligent des entrées ─────────────────────────────
function filterEntries(entries, query){
  if(!query||!query.trim()) return entries||[];
  const q=String(query).toLowerCase().trim();
  const qNorm=q.normalize("NFD").replace(/[\u0300-\u036f]/g,"");
  return (entries||[]).filter(e=>{
    const fields=[
      e.client,e.reference,e.numero_of,e.ref_produit,e.description,
      e.format_l?String(e.format_l):"",e.format_h?String(e.format_h):"",
      e.laize?String(e.laize):"",e.date_livraison
    ];
    return fields.some(f=>{
      if(!f) return false;
      const s=String(f).toLowerCase();
      const sNorm=s.normalize("NFD").replace(/[\u0300-\u036f]/g,"");
      return s.includes(q)||sNorm.includes(qNorm);
    });
  });
}

// Widget d'accueil (app/services/blocs_registre.py) : valeurs clés de la liste
// des dossiers de la machine, recalculées à chaque rendu. Même calcul dans
// static/mysifa_blocs_sources.js (planning.dossiers).
function majBlocDossiers(){
  const sec=document.getElementById("sec-dossiers");
  if(!sec) return;
  const all=S.entries||[];
  const cours=all.find(e=>e.statut==="en_cours");
  const att=all.filter(e=>e.statut==="attente");
  const h=att.reduce((t,e)=>t+(parseFloat(e.duree_heures)||0),0);
  sec.setAttribute("data-bloc-valeur-en-cours",cours?String(cours.reference||""):"");
  sec.setAttribute("data-bloc-valeur-attente",String(att.length));
  sec.setAttribute("data-bloc-valeur-charge",h.toFixed(1).replace(".",",")+" h");
  sec.setAttribute("data-bloc-nombre-charge",String(Math.round(h*10)/10));
}
function renderEntries(){
  const tbody=document.getElementById("tbody");
  if(!tbody) return;
  majBlocDossiers();
  const sl=S.timeline;
  const filtered=filterEntries(S.entries,S.searchQuery);
  // Recherche active : on retire l'attenuation des lignes terminees (CSS)
  // et on leve le plafond TERMINE_KEEP, sinon un dossier termine qu'on
  // cherche explicitement peut ne pas apparaitre du tout dans la liste.
  const hasSearchQ=!!(S.searchQuery&&S.searchQuery.trim());
  tbody.classList.toggle("has-search", hasSearchQ);

  // ── Sauvegarde du scroll courant (avant toute modification du DOM) ────────
  const prevScroll=tbody.scrollTop;

  if(filtered.length===0){
    tbody.innerHTML=S.searchQuery?'<div class="empty">Aucun résultat pour \"'+escAttr(S.searchQuery)+'\"</div>':'<div class="empty">Aucun dossier au planning</div>';
    setupDD();setupStatutSelects();selAppliquer();
    return;
  }

  // ── Partition terminés / actifs ───────────────────────────────────────────
  // On recherche dans la liste COMPLÈTE (S.entries) pour conserver les bons data-idx.
  const terminated=filtered.filter(e=>e.statut==="termine");
  const active=filtered.filter(e=>e.statut!=="termine");
  const activeRun=active.filter(e=>e.statut==="en_cours");
  const activeWait=active.filter(e=>e.statut!=="en_cours");
  const showAllTerm=_showAllTermine||hasSearchQ;
  const hiddenCount=showAllTerm?0:Math.max(0,terminated.length-TERMINE_KEEP);
  const visibleTerminated=showAllTerm?terminated:terminated.slice(-TERMINE_KEEP);
  // Ordre UX attendu : "En cours" puis "En attente", puis les derniers "Terminé" en bas.
  // Ne pas trier S.entries : on reconstruit uniquement l'ordre d'affichage (data-idx reste cohérent).
  const visible=[...activeRun,...activeWait,...visibleTerminated];

  // ── Construction HTML ─────────────────────────────────────────────────────
  let html="";
  if(hiddenCount>0){
    html+=`<div class="show-termine-btn" onclick="_showAllTermine=true;renderEntries()">▲ ${hiddenCount} dossier${hiddenCount>1?"s":""} terminé${hiddenCount>1?"s":""} masqué${hiddenCount>1?"s":""} — cliquer pour afficher</div>`;
  } else if(_showAllTermine&&terminated.length>TERMINE_KEEP){
    html+=`<div class="show-termine-btn" onclick="_showAllTermine=false;renderEntries()">▼ Masquer les anciens dossiers terminés</div>`;
  }
  html+=visible.map(e=>{
    // Toujours utiliser l'index ORIGINAL de S.entries pour que data-idx soit cohérent
    // avec le drag & drop et l'auto-scroll (qui travaillent sur S.entries complet).
    const origIdx=S.entries.findIndex(x=>x.id===e.id);
    return mkRow(e,origIdx,sl);
  }).join("");
  tbody.innerHTML=html;

  // ── Restauration du scroll : on ne bouge pas si l'utilisateur avait déjà scrollé ──
  // autoScrollDossiersIfNeeded() s'occupera du scroll initial (changement de dossier actif).
  if(prevScroll>0) tbody.scrollTop=prevScroll;

  setupDD();
  setupStatutSelects();
  selAppliquer();
}
function escAttr(s){return String(s??"").replace(/&/g,"&amp;").replace(/"/g,"&quot;").replace(/</g,"&lt;");}
function escHtml(s){
  return String(s??"")
    .replace(/&/g,"&amp;")
    .replace(/</g,"&lt;")
    .replace(/>/g,"&gt;");
}

// ── Icônes SVG (Feather style) ───────────────────────────────────
function icon(name,size=16){
  const a=`width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"`;
  const p={
    'menu': '<line x1="3" y1="12" x2="21" y2="12"></line><line x1="3" y1="6" x2="21" y2="6"></line><line x1="3" y1="18" x2="21" y2="18"></line>',
    'bar-chart-2': '<line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/>',
    'activity': '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    'flag': '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" y1="22" x2="4" y2="15"/>',
    'outil': '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><line x1="20" y1="4" x2="8.12" y2="15.88"/><line x1="14.47" y1="14.48" x2="20" y2="20"/><line x1="8.12" y1="8.12" x2="12" y2="12"/>',
    'outil-decoupe': '<rect x="3" y="3" width="18" height="18" rx="2"/><rect x="6.5" y="6.5" width="4" height="4" rx="1"/><rect x="13.5" y="6.5" width="4" height="4" rx="1"/><rect x="6.5" y="13.5" width="4" height="4" rx="1"/><rect x="13.5" y="13.5" width="4" height="4" rx="1"/>',
    'outil-cylindre': '<ellipse cx="6" cy="12" rx="3" ry="8"/><path d="M6 4h12c1.7 0 3 3.6 3 8s-1.3 8-3 8H6"/><ellipse cx="6" cy="12" rx="1" ry="2.5"/>',
    'outil-contre-partie': '<rect x="3" y="3.5" width="18" height="7.5" rx="3.75"/><rect x="3" y="13" width="18" height="7.5" rx="3.75"/><line x1="7" y1="7.25" x2="17" y2="7.25"/><line x1="7" y1="16.75" x2="17" y2="16.75"/>',
    'outil-pelicut': '<path d="M4 4h13l3 3v13H4z"/><path d="M17 4v3h3"/><rect x="7.5" y="10.5" width="9" height="6" rx="2" stroke-dasharray="2 2"/>',
    'outil-sheeter': '<ellipse cx="6" cy="12" rx="3" ry="8"/><path d="M6 4h12c1.7 0 3 3.6 3 8s-1.3 8-3 8H6"/><line x1="13" y1="4" x2="13" y2="20"/><polyline points="11 9 13 11 15 9"/>',
    'outil-cliche': '<path d="M9 3h6v5l3 4H6l3-4z"/><rect x="4" y="12" width="16" height="4" rx="1"/><line x1="5" y1="20" x2="19" y2="20"/>',
    'droplet': '<path d="M12 2.7l5.7 5.7a8 8 0 1 1-11.4 0z"/>',
    'file-check': '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><polyline points="9 15 11 17 15 13"/>',
    'file-text': '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/>',
    'scanner': '<rect x="3" y="13" width="18" height="7" rx="2"/><line x1="7" y1="16.5" x2="17" y2="16.5"/><path d="M6 10V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v5"/>',
    'package': '<line x1="16.5" y1="9.4" x2="7.5" y2="4.21"/><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/>',
    'wrench': '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    'calendar': '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>',
    'trending-up': '<polyline points="23 6 13.5 15.5 8.5 10.5 1 18"/><polyline points="17 6 23 6 23 12"/>',
    'users': '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    'sun': '<circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>',
    'moon': '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    'log-out': '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>',
    'edit': '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    'settings': '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    'home': '<path d="M3 10.5L12 3l9 7.5"/><path d="M5 10v11h14V10"/><path d="M10 21v-6h4v6"/>',
    'layers': '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
    'file': '<path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><polyline points="13 2 13 9 20 9"/>',
    'arrow-up': '<line x1="12" y1="19" x2="12" y2="5"/><polyline points="5 12 12 5 19 12"/>',
    'chevrons-up': '<polyline points="17 11 12 6 7 11"/><polyline points="17 18 12 13 7 18"/>',
    'arrow-down': '<line x1="12" y1="5" x2="12" y2="19"/><polyline points="19 12 12 19 5 12"/>',
    'copy': '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 0 2 2v1"/>',
    'scissors': '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><line x1="20" y1="4" x2="8.12" y2="15.88"/><line x1="14.47" y1="14.48" x2="20" y2="20"/><line x1="8.12" y1="8.12" x2="12" y2="12"/>',
    'repeat': '<polyline points="17 1 21 5 17 9"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><polyline points="7 23 3 19 7 15"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/>',
    'trash-2': '<polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><line x1="10" y1="11" x2="10" y2="17"/><line x1="14" y1="11" x2="14" y2="17"/>',
    'corner-down-right': '<polyline points="15 10 20 15 15 20"/><path d="M4 4v7a4 4 0 0 0 4 4h12"/>',
    'ban': '<circle cx="12" cy="12" r="10"/><line x1="4.93" y1="4.93" x2="19.07" y2="19.07"/>',
    'search': '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    'printer': '<polyline points="6 9 6 2 18 2 18 9"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
    'chevron-left': '<polyline points="15 18 9 12 15 6"/>',
    'chevron-right': '<polyline points="9 18 15 12 9 6"/>',
    'download': '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
    'upload': '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>',
    'message-square': '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    'play': '<polygon points="5 3 19 12 5 21 5 3"/>',
    'alert-triangle': '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    'clock': '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    'box': '<path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/>',
    'truck': '<path d="M3 7h11v10H3z"/><path d="M14 10h4l3 3v4h-7z"/><circle cx="7.5" cy="17" r="2"/><circle cx="17.5" cy="17" r="2"/>',
  };
  return `<svg ${a} aria-hidden="true" style="display:inline-block;vertical-align:middle;flex-shrink:0">${p[name]||p['calendar']}</svg>`;
}
const fd=d=>`${pad(d.getDate())}/${pad(d.getMonth()+1)}`;
const fdt=d=>`${DN[d.getDay()]} ${pad(d.getDate())}/${pad(d.getMonth()+1)} ${d.getHours()}h`;
function getMon(d){const x=new Date(d),dy=x.getDay();x.setDate(x.getDate()-dy+(dy===0?-6:1));x.setHours(0,0,0,0);return x}
function wkNum(d){const x=new Date(Date.UTC(d.getFullYear(),d.getMonth(),d.getDate()));const n=x.getUTCDay()||7;
  x.setUTCDate(x.getUTCDate()+4-n);const y=new Date(Date.UTC(x.getUTCFullYear(),0,1));return Math.ceil(((x-y)/864e5+1)/7)}
function addD(d,n){const r=new Date(d);r.setDate(r.getDate()+n);return r}
function fmtDl(s){if(!s)return"—";const p=String(s).slice(0,10).split("-");return p.length===3?p[2]+"/"+p[1]+"/"+p[0]:s;}
function fmtLivraisonLong(s){
  if(!s)return"";
  const iso=String(s).slice(0,10);
  if(!/^\d{4}-\d{2}-\d{2}$/.test(iso))return String(s);
  try{
    const d=new Date(iso+"T12:00:00");
    return d.toLocaleDateString("fr-FR",{weekday:"long",day:"numeric",month:"long",year:"numeric"});
  }catch(e){return iso;}
}
function semaineKey(d){
  const x=new Date(Date.UTC(d.getFullYear(),d.getMonth(),d.getDate()));
  const n=x.getUTCDay()||7;
  x.setUTCDate(x.getUTCDate()+4-n);
  const y=x.getUTCFullYear();
  const w=Math.ceil(((x-Date.UTC(y,0,1))/864e5+1)/7);
  return `${y}-W${String(w).padStart(2,"0")}`;
}
function weekCommentBtn(sk,monTs){
  const has=!!((S.weekComments||{})[sk]||"").trim();
  const title=has?"Commentaire semaine":"Ajouter un commentaire semaine";
  return `<button type="button" class="cmt-btn${has?" has-cmt":""}" onclick="event.stopPropagation();openWeekCommentModal('${escAttr(sk)}',${monTs})" title="${escAttr(title)}">${icon("message-square",12)}</button>`;
}
function weekHeaderRow(mn,lblCls){
  const wn=wkNum(mn);
  const sk=semaineKey(mn);
  const weekCmt=((S.weekComments||{})[sk]||"").trim();
  const hasCmt=!!weekCmt;
  const wkParamBtn=CAN_EDIT?`<button type="button" class="gear-btn" style="padding:3px 6px;flex-shrink:0" onclick="openWeekSettingsModal(${mn.getTime()})" title="Paramètres semaine S${wn}">${icon("settings",13)}</button>`:"";
  const lbl=`<div class="wk-lbl ${lblCls}${hasCmt?" has-cmt":""}" style="margin-bottom:0;cursor:pointer" onclick="openWeekCommentModal('${escAttr(sk)}',${mn.getTime()})" title="Commentaire semaine S${wn}">S${wn} — ${fd(mn)} au ${fd(addD(mn,4))}</div>`;
  const actions=`<div class="wk-hdr-actions">${wkParamBtn}${weekCommentBtn(sk,mn.getTime())}</div>`;
  const textCls=hasCmt?"wk-hdr-text":"wk-hdr-text wk-hdr-text--solo";
  const cmtHtml=hasCmt?`<div class="cal-cmt-text wk-cmt-text">${escHtml(weekCmt)}</div>`:"";
  return `<div class="wk-hdr-row${hasCmt?" has-wk-cmt":""}">
    ${actions}
    <div class="${textCls}">${lbl}${cmtHtml}</div>
  </div>`;
}
function fmtDur(h){const hrs=Math.floor(+h||0);const mins=Math.round(((+h||0)-hrs)*60);return mins>0?`${hrs}h${String(mins).padStart(2,"0")}`:`${hrs}h`}
function fmtQty(n){if(n==null||n===""||isNaN(n))return"";return Math.round(Number(n)).toLocaleString("fr-FR");}

// Durée "ouvrée" entre 2 timestamps (créneaux de production), pour l'affichage uniquement.
// IMPORTANT: ne pas impacter la timeline (taille slots, positions, etc.).
function workHoursBetween(startDt,endDt){
  try{
    if(!(startDt instanceof Date) || !(endDt instanceof Date)) return null;
    if(!(startDt<endDt)) return 0;
    let cur = new Date(startDt);
    cur.setSeconds(0,0);
    const end = new Date(endDt);
    end.setSeconds(0,0);
    let total = 0;
    while(cur < end){
      const day = new Date(cur); day.setHours(0,0,0,0);
      const ds = ymdate(day);
      const di = day.getDay(); // 0..6 (lun=1 ... sam=6)
      if(di === 0){ cur = addD(day,1); continue; } // dimanche
      const isOff = isPlanningDayOff(di, ds);
      if(isOff){ cur = addD(day,1); continue; }
      const wh = getWhForDate(di, day, ds);
      const ws = new Date(day.getTime() + (wh.s||0)*36e5);
      const we = new Date(day.getTime() + (wh.e||0)*36e5);
      const segS = (cur > ws) ? cur : ws;
      const segE = (end < we) ? end : we;
      if(segE > segS) total += (segE - segS) / 36e5;
      cur = addD(day,1);
    }
    return total;
  }catch(e){
    return null;
  }
}

function parseHorairesPair(raw,di){
  const fb=[5,21];
  const d=String(raw??"").trim();
  if(!d)return{s:fb[0],e:fb[1]};
  const parts=d.split(",");
  if(parts.length<2)return{s:fb[0],e:fb[1]};
  function toH(x){
    x=String(x).trim();
    if(x.indexOf(":")>=0){const hp=x.split(":");return(+hp[0]||0)+((+hp[1]||0)/60);}
    return parseInt(x,10)||0;
  }
  let s=toH(parts[0]),e=toH(parts[1]);
  if(!(e>s))return{s:fb[0],e:fb[1]};
  return{s,e};
}
function floatFromTimeInput(hm){
  const s=String(hm||"").trim();
  if(!s||s.indexOf(":")<0)return null;
  const [h,m]=s.split(":");
  const hh=+h,mm=+m;
  if(!isFinite(hh)||!isFinite(mm))return null;
  return hh+(mm/60);
}
function timeInputFromFloat(f){
  const h=Math.floor(f+1e-6),m=Math.round((f-h)*60);
  const hh=h+(m>=60?1:0),mm=((m%60)+60)%60;
  return pad(hh)+":"+pad(mm);
}
function machineKey(){
  const m=S.machine||{};
  // Le type du poste (machines.type) décide du repiquage, plus le nom.
  if(m.type==="repiquage") return "REP";
  const raw=String(m.code||m.nom||String(MID)||"").trim();
  const norm=raw
    .normalize("NFD").replace(/[\u0300-\u036f]/g,"") // remove accents (Cohésio -> Cohesio)
    .toLowerCase();
  // Map human names → known default keys
  if(norm.includes("cohesio 1")||norm==="c1") return "C1";
  if(norm.includes("cohesio 2")||norm==="c2") return "C2";
  if(norm.includes("repiquage")||norm==="rep") return "REP";
  if(norm.includes("dsi")) return "DSI";
  return raw;
}
function hasSaisieReelle(){
  const mk=machineKey();
  return mk==="C1" || mk==="C2";
}
function normalizeParityDefs(raw){
  if(!raw||typeof raw!=="object") return null;
  const out={pair:{},impair:{}};
  for(const par of ["pair","impair"]){
    const block=raw[par];
    if(!block) return null;
    for(const slot of ["week","fri"]){
      const w=block[slot];
      let s,e;
      if(Array.isArray(w)&&w.length>=2){s=+w[0];e=+w[1];}
      else if(w&&typeof w==="object"){s=+w.s;e=+w.e;}
      else return null;
      if(!isFinite(s)||!isFinite(e)||e<=s) return null;
      out[par][slot]={s,e};
    }
  }
  return out;
}
function getMachineDefaults(){
  const mk=machineKey();
  const m=S.machine;
  if(m&&m.horaires_parity){
    try{
      const j=typeof m.horaires_parity==="string"?JSON.parse(m.horaires_parity):m.horaires_parity;
      const norm=normalizeParityDefs(j);
      if(norm) return norm;
    }catch(e){}
  }
  const key=`mysifa.planning.defaults.${mk}`;
  try{
    const raw=localStorage.getItem(key);
    if(raw){
      const norm=normalizeParityDefs(JSON.parse(raw));
      if(norm) return norm;
    }
  }catch(e){}
  return DEFAULTS_BY_KEY[mk]||DEFAULTS_BY_KEY["C1"];
}
function saveMachineDefaults(defs){
  const mk=machineKey();
  const key=`mysifa.planning.defaults.${mk}`;
  localStorage.setItem(key,JSON.stringify(defs));
}
function isWeekPair(d){
  const w=wkNum(d);
  return (w%2)===0;
}
/** Jour non travaillé — aligné backend (fériés + planning_day_worked). */
function isPlanningDayOff(di,ds){
  const isSat=di===6;
  if(isSat) return !S.dayWorked[ds];
  if(!!S.holidays[ds]) return true;
  if(Object.prototype.hasOwnProperty.call(S.dayWorked||{},ds)&&!S.dayWorked[ds]) return true;
  return false;
}
/** forEdit=true : horaires pour formulaire (modale semaine / jour), même si jour non travaillé. */
function getWhForDate(di,dateObj,ds,forEdit){
  if(!forEdit&&ds&&isPlanningDayOff(di,ds)) return null;
  // Priorité 1 : override ponctuel par date (planning_day_horaires)
  if(ds && S.dayHoraires && S.dayHoraires[ds]){
    return S.dayHoraires[ds];
  }
  // Priorité 1bis : journée entière par défaut sur la machine (00:00 → 23:59).
  // S'applique aux jours travaillés uniquement (les day-off restent day-off).
  if(S.machine && +S.machine.journee_entiere===1){
    return {s:0, e:24, je:1};
  }
  const mk=machineKey();
  const mrec=S.machine;
  // Priorité 2 : horaires paire/impaire — seulement si enregistrés en base
  // (horaires_parity), lun–ven uniquement : aligné backend
  // (_hours_for_date_factory applique la parité avant les horaires hebdo, jamais le samedi).
  if(di>=1&&di<=5&&mrec&&mrec.horaires_parity){
    const defs=getMachineDefaults();
    const par=isWeekPair(dateObj)?"pair":"impair";
    const isFri=(di===5);
    const w=isFri?(defs[par].fri):(defs[par].week);
    return {s:w.s,e:w.e};
  }
  // Priorité 3 : horaires hebdo par jour (machines.horaires_*)
  const m=S.machine,key=DAY_FIELD[di];
  const raw=m&&m[key]!=null?String(m[key]):"";
  if(raw&&raw.trim()){
    return parseHorairesPair(raw,di);
  }
  // Repli samedi : défaut backend (_parse_horaires_val "6,18")
  if(di===6) return {s:6,e:18};
  // Repli lun–ven : défauts paire/impair (localStorage ou constantes)
  const defs=getMachineDefaults();
  const par=isWeekPair(dateObj)?"pair":"impair";
  const isFri=(di===5);
  const w=isFri?(defs[par].fri):(defs[par].week);
  return {s:w.s,e:w.e};
}
function fmtHm(f){
  const h=Math.floor(f+1e-6),m=Math.round((f-h)*60);
  let mm=m,hh=h;
  if(mm>=60){hh+=Math.floor(mm/60);mm=mm%60;}
  if(mm<=0)return hh+"h";
  return pad(hh)+":"+pad(mm);
}
function fmtWindow(s,e){return fmtHm(s)+"–"+fmtHm(e);}
function fracToTimeInput(f){
  const h=Math.floor(f+1e-6),m=Math.round((f-h)*60)%60;
  return pad(h)+":"+pad(m);
}
function isHHMM(s){return /^\d{2}:\d{2}$/.test(String(s||"").trim());}

/* ── Devis du dossier (bouton de la fenêtre d'édition) ─────────────
   Le bouton dit l'état sans qu'on ait à cliquer : rouge sans devis, orange
   proposé, vert validé — les couleurs du Pilotage. Le clic ouvre la fenêtre
   de rattachement PAR-DESSUS la fiche dossier, sans quitter le planning
   (retour du 16/10/2026) : mêmes routes que MyProd › Rentabilité, même
   recherche classée, mêmes gestes (Confirmer, Rejeter, Détacher, choisir). */
let _devisPlan=null;   // {id, lien, sugg, q, jeton}
function ouvrirDevisDossier(id){ ouvrirDevisPlanning(Number(id)); }

async function ouvrirDevisPlanning(id){
  // Ouverte depuis la fiche dossier : elle la remplace dans l'adresse ; la
  // refermer y revient (même mécanique que l'aperçu OF).
  if(!document.getElementById("devis-plan-voile")){
    S._urlSousDevis=(S.urlModale&&S.urlModale.cle!=="devis")?S.urlModale:null;
  }
  planningModaleOuverte("devis",id);
  _devisPlan={id:Number(id), lien:null, sugg:[], q:"", jeton:0};
  let voile=document.getElementById("devis-plan-voile");
  if(!voile){
    voile=document.createElement("div");
    voile.id="devis-plan-voile"; voile.className="dvp-voile";
    voile.addEventListener("click",e=>{ if(e.target===voile) fermerDevisPlanning(); });
    document.body.appendChild(voile);
    document.addEventListener("keydown",_devisPlanEchap,true);
  }
  voile.innerHTML=`<div class="dvp-boite" role="dialog" aria-modal="true" aria-label="Devis du dossier"><div class="dvp-attente">Chargement…</div></div>`;
  await _devisPlanCharger();
}
function _devisPlanEchap(e){
  if(e.key!=="Escape"||!document.getElementById("devis-plan-voile")) return;
  // Échap ferme d'abord la liste de recherche si on est dedans, puis la fenêtre.
  const champ=document.getElementById("dvp-q");
  if(document.activeElement===champ&&champ.value){ champ.value=""; _devisPlanChercher(""); }
  else fermerDevisPlanning();
  e.stopPropagation(); e.preventDefault();
}
function fermerDevisPlanning(sansAdresse){
  const v=document.getElementById("devis-plan-voile");
  if(v) v.remove();
  document.removeEventListener("keydown",_devisPlanEchap,true);
  if(v&&S.urlModale&&S.urlModale.cle==="devis"){
    const sous=S._urlSousDevis; S._urlSousDevis=null;
    S.urlModale=(sous&&document.querySelector("#mroot .mo"))?sous:null;
    if(!sansAdresse) planningSyncUrl();
  }
  if(_devisPlan){ const id=_devisPlan.id; _devisPlan=null; rafraichirBoutonDevis(id); }
}
async function _devisPlanCharger(){
  const st=_devisPlan; if(!st) return;
  try{
    const [lien,sugg]=await Promise.all([
      apiAbs("/api/rentabilite/links/"+st.id),
      apiAbs("/api/rentabilite/planning/"+st.id+"/devis-suggeres?limit=6")
    ]);
    if(_devisPlan!==st) return;
    st.lien=lien||{devis_id:null,no_dossiers:[]}; _devisPlanRanger(sugg);
  }catch(e){
    const b=document.querySelector("#devis-plan-voile .dvp-boite");
    if(b) b.innerHTML=`<div class="dvp-attente">${escHtml(apiErrorMessage(e,"Devis indisponibles."))}</div>
      <div class="dvp-pied"><button type="button" class="btn-ghost" onclick="fermerDevisPlanning()">Fermer</button></div>`;
    return;
  }
  _devisPlanRendre();
}
// Le devis lié est dans l'encadré du haut (`st.lie`), pas dans « Autres devis ».
function _devisPlanRanger(r){
  const st=_devisPlan, id=Number(st.lien&&st.lien.devis_id)||0;
  st.sugg=Array.isArray(r)?r:[];
  if(st.q) return;
  st.lie=st.sugg.find(x=>Number(x.devis_id)===id)||null;
  st.sugg=st.sugg.filter(x=>Number(x.devis_id)!==id).slice(0,5);
}
function _devisPlanEtat(l){ return !l||!l.devis_id?"rouge":((l.origine==="auto"&&!l.valide_at)?"orange":"vert"); }
function _devisPlanDetails(d){
  const j=String(d.date_devis||"").slice(0,10).split("-");
  return [
    (d.format_v&&d.format_h)?(d.format_v+"×"+d.format_h+" mm"):null,
    d.papier||null,
    d.qte_etiquettes?fmtQty(d.qte_etiquettes)+" ex":null,
    j.length===3?j[2]+"/"+j[1]+"/"+j[0]:null
  ].filter(Boolean).join(" · ");
}
// ✓ concorde, ≠ diffère, ? inconnu : même lecture que MyProd › Rentabilité.
function _devisPlanCriteres(criteres){
  if(!criteres||!criteres.length) return "";
  const signes={ok:"✓",non:"≠",inconnu:"?"};
  return `<span class="dvp-criteres">${criteres.map(c=>{
    const etat=signes[c.etat]?c.etat:"inconnu";
    return `<span class="is-${etat}" title="${escAttr(c.cle+(c.detail?" : "+c.detail:""))}">${signes[etat]} ${escHtml(c.cle)}</span>`;
  }).join("")}</span>`;
}
function _devisPlanListe(){
  const st=_devisPlan; if(!st) return "";
  if(!st.sugg.length) return `<div class="dvp-vide">${st.q?"Aucun résultat pour « "+escHtml(st.q)+" »":st.lien&&st.lien.devis_id?"Aucun autre devis au format de ce dossier.":"Aucun devis au format de ce dossier. Tape un client ou un nom de fichier."}</div>`;
  const lieId=st.lien&&st.lien.devis_id;
  return (st.q?"":`<div class="dvp-liste-t">${lieId?"Autres devis ressemblants":"Aucun devis sûr — voici les plus ressemblants"}</div>`)+st.sugg.map(x=>{
    const sc=Math.round(Number(x.score)||0);
    const lie=Number(x.devis_id)===Number(st.lien&&st.lien.devis_id);
    const ton=x.contradiction?"contraire":(sc>=58?"fort":(sc>0?"moyen":"nul"));
    return `<button type="button" class="dvp-item${lie?" is-lie":""}${x.rejete?" is-rejete":""}" title="${escAttr(x.filename||"")}"
        onclick="_devisPlanChoisir(${Number(x.devis_id)})">
      <span class="dvp-item-tete"><span class="dvp-client">${escHtml(x.client||"(client non lu)")}</span>
        ${lie?`<span class="dvp-tag">lié</span>`:""}${x.rejete?`<span class="dvp-tag is-rejete">rejeté</span>`:""}
        <span class="dvp-score is-${ton}" title="${escAttr(x.motif?"Concordance : "+x.motif:"")}">${sc?sc+" %":"—"}</span></span>
      <span class="dvp-details">${escHtml(_devisPlanDetails(x))}</span>
      ${_devisPlanCriteres(x.criteres)}
    </button>`;
  }).join("");
}
function _devisPlanRendre(){
  const st=_devisPlan; const b=document.querySelector("#devis-plan-voile .dvp-boite");
  if(!st||!b) return;
  const l=st.lien||{}; const etat=_devisPlanEtat(l);
  const s=_SLOTS_PAR_ID[st.id]||(S.entries||[]).find(e=>Number(e.id)===st.id)||{};
  const fm=s.format_l&&s.format_h?`${s.format_l}×${s.format_h} mm`:"";
  const lib=etat==="rouge"?"Aucun devis rattaché"
          :etat==="orange"?"Rattachement proposé — à confirmer"
          :l.valide_par==="auto:identique"?"Validé automatiquement — format, laize, client et matière identiques"
          :l.valide_par==="auto:prix"?"Validé automatiquement — format, client et prix de la commande identiques":"Rattaché et validé";
  const actions=etat==="orange"
    ?`<button type="button" class="dvp-btn dvp-btn-plein" onclick="_devisPlanAction('valider')">Confirmer</button>
      <button type="button" class="dvp-btn dvp-btn-danger" onclick="_devisPlanAction('rejeter')">Rejeter</button>`
    :etat==="vert"?`<button type="button" class="dvp-btn dvp-btn-danger" onclick="_devisPlanAction('rejeter')">Détacher</button>`:"";
  const d=l.devis||null;
  const lieInfo=d?(st.lie||d):null;
  b.innerHTML=`<div class="dvp-tete">
      <div><div class="dvp-titre">${escHtml((s.client||"").trim()||"Dossier")}</div>
        <div class="dvp-sous">${escHtml([s.numero_of||s.reference,fm].filter(Boolean).join(" · "))}</div></div>
      <button type="button" class="dvp-fermer" onclick="fermerDevisPlanning()" aria-label="Fermer">×</button>
    </div>
    <div class="dvp-etat is-${etat}" title="${escAttr(l.motif||"")}">
      <span class="dvp-pt"></span><span class="dvp-etat-lib">${lib}${etat==="orange"&&l.doute?`<span class="dvp-doute">À vérifier : ${escHtml(l.doute)}</span>`:""}</span>
      ${actions?`<span class="dvp-actions">${actions}</span>`:""}
    </div>
    ${lieInfo?`<div class="dvp-courant">
        <div class="dvp-courant-txt"><div class="dvp-client">${escHtml(lieInfo.client||"Devis lié")}</div>
          <div class="dvp-details">${escHtml(_devisPlanDetails(lieInfo))}</div>
          ${_devisPlanCriteres(lieInfo.criteres)}</div>
        <button type="button" class="dvp-btn" onclick="_devisPlanChoisir(null)">Retirer</button>
      </div>`:""}
    <div class="dvp-cherche">
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
      <input id="dvp-q" type="text" autocomplete="off" placeholder="Rechercher un devis (client, format, papier, date…)" value="${escAttr(st.q)}">
    </div>
    <div class="dvp-liste" id="dvp-liste">${_devisPlanListe()}</div>
    <div class="dvp-pied"><button type="button" class="btn-ghost" onclick="fermerDevisPlanning()">Fermer</button></div>`;
  const champ=document.getElementById("dvp-q");
  let minuteur=null;
  champ.addEventListener("input",()=>{ clearTimeout(minuteur); minuteur=setTimeout(()=>_devisPlanChercher(champ.value),180); });
  if(etat!=="vert") requestAnimationFrame(()=>champ.focus());
}
async function _devisPlanChercher(q){
  const st=_devisPlan; if(!st) return;
  st.q=String(q||"").trim(); const t=++st.jeton;
  let r=[];
  try{ r=await apiAbs("/api/rentabilite/planning/"+st.id+"/devis-suggeres?limit="+(st.q?30:6)+(st.q?"&q="+encodeURIComponent(st.q):"")); }catch(_){ r=[]; }
  if(!_devisPlan||t!==st.jeton) return;
  _devisPlanRanger(r);
  const liste=document.getElementById("dvp-liste");
  if(liste) liste.innerHTML=_devisPlanListe();
}
// Un devis au mauvais prix s'annonce avant d'enregistrer (mysifa_devis_prix.js) ; null = annulé.
async function _devisPlanPrix(st,devisId){
  return window.MySifaDevisPrix?window.MySifaDevisPrix.verifier({entryId:st.id,devisId,api:apiAbs}):{devisId,prix:null};
}
async function _devisPlanPrixVu(st,choix){
  if(choix.prix!=null) await apiAbs("/api/rentabilite/links/"+st.id+"/prix-confirme",{method:"PUT",body:JSON.stringify({prix:choix.prix})});
}
async function _devisPlanChoisir(devisId){
  const st=_devisPlan; if(!st) return;
  const choix=await _devisPlanPrix(st,devisId); if(!choix) return;
  devisId=choix.devisId;
  try{
    await apiAbs("/api/rentabilite/links/"+st.id,{method:"PUT",
      body:JSON.stringify({devis_id:devisId,no_dossiers:(st.lien&&st.lien.no_dossiers)||[]})});
    await _devisPlanPrixVu(st,choix);
    showToast(devisId?"Devis rattaché.":"Devis retiré.");
  }catch(e){ showToast(apiErrorMessage(e,"Rattachement impossible."),"danger"); return; }
  await _devisPlanApres();
}
async function _devisPlanAction(quoi){
  const st=_devisPlan; if(!st) return;
  const lieId=Number(st.lien&&st.lien.devis_id)||null;
  const choix=quoi==="valider"?await _devisPlanPrix(st,lieId):null;
  if(quoi==="valider"&&!choix) return;
  if(choix&&Number(choix.devisId)!==lieId){ await _devisPlanChoisir(choix.devisId); return; }
  try{
    if(quoi==="valider"){ await apiAbs("/api/rentabilite/links/"+st.id+"/valider",{method:"POST"}); await _devisPlanPrixVu(st,choix); }
    else await apiAbs("/api/rentabilite/links/"+st.id,{method:"DELETE"});
    showToast(quoi==="valider"?"Rattachement confirmé.":"Rattachement retiré.");
  }catch(e){ showToast(apiErrorMessage(e,"Action impossible."),"danger"); return; }
  await _devisPlanApres();
}
async function _devisPlanApres(){
  const st=_devisPlan; if(!st) return;
  st.q="";
  rafraichirBoutonDevis(st.id);
  chargerDevisPlanning(true);
  await _devisPlanCharger();
}
async function rafraichirBoutonDevis(id){
  const btn=document.getElementById('dossier-devis-btn-'+id);
  if(!btn) return;
  let l=null;
  try{
    const r=await fetch('/api/rentabilite/links/'+id,{credentials:'include'});
    if(!r.ok){ if(r.status===403) btn.remove(); return; }
    l=await r.json();
  }catch(_){ return; }
  const b=document.getElementById('dossier-devis-btn-'+id);
  if(!b||!l) return;
  const etat=!l.devis_id?'rouge':((l.origine==='auto'&&!l.valide_at)?'orange':'vert');
  b.classList.remove('is-rouge','is-orange','is-vert');
  b.classList.add('is-'+etat);
  const lib=b.querySelector('span');
  const client=(l.devis&&l.devis.client)||'';
  // Libellé court (retour du 07/12/2026) : le nom du devis allongeait la
  // barre d'en-tête ; il passe dans l'infobulle.
  if(lib) lib.textContent='Devis';
  const nomDevis=client?' : '+client:'';
  b.title=etat==='rouge'?'Aucun devis rattaché — ouvrir le rattachement'
        :etat==='orange'?'Devis proposé automatiquement, à confirmer'+nomDevis+(l.motif?' — '+l.motif:'')
        :'Devis rattaché'+nomDevis+(String(l.valide_par||'').startsWith('auto:')?' (validé automatiquement)':'');
}

function isAdmin(u){return u&&(u.role==="direction"||u.role==="administration"||u.role==="administration_ventes"||u.role==="administration_technique"||u.role==="superadmin");}
function canAccessOfTab(){return isAdmin(ME);}
function isComptaUser(u){return !!(u&&u.role==="comptabilite");}
function canPlanningNav(u){return !!(u&&u.app_access&&u.app_access.planning);}
/* Pied de sidebar commun a toutes les applis (static/mysifa_sidebar.js, v3.3.0).
 * La barre est reconstruite en innerHTML a chaque render() : on pose un
 * emplacement que le composant remplit. Les reglages sont repris a chaque
 * rendu, car le lien « Retour MyExpé » depend de la vue courante. Le support
 * garde la messagerie interne du Planning (openSupport). */
let _msbUserPose=null;
function planningSidebarFooterHtml(){
  if(!window.MySifaSidebar) return '<div class="sidebar-bottom"></div>';
  const avecExpe=(S.planningVue==='expe'||S.planningVue==='prod_expe');
  MySifaSidebar.configure({
    backs: avecExpe ? [{label:'Retour MyExpé', href:'/expe'}] : [],
    onSupport: openSupport,
    onTheme: render,
  });
  // L'utilisateur est deja en memoire : evite un second /api/auth/me.
  if(ME && _msbUserPose!==ME){ _msbUserPose=ME; MySifaSidebar.setUser(ME); }
  return MySifaSidebar.footerHtml({app:'Planning', version:'__V_LABEL__'});
}
function renderSidebar(){
  if(!ME){
    return `<nav class="sidebar"><div class="logo" title="Accueil MyProd" onclick="location.href='/prod?page=menu'"><div class="logo-brand">My<span>Prod</span></div><div class="logo-sub">by SIFA</div></div>
      <div style="padding:10px 12px;color:var(--muted);font-size:12px">Chargement…</div>
      <div class="sidebar-bottom msb-footer"><a class="nav-btn back-mysifa" href="/">← Retour <span class="wm">My<span>Sifa</span></span></a><div class="version">Planning · __V_LABEL__</div></div></nav>`;
  }
  const admin=isAdmin(ME);
  const comptaOnly=isComptaUser(ME);
  const items=[
    ...(canPlanningNav(ME)?[{key:"_planning",label:"Planning",icon:"calendar",href:"/planning"}]:[]),
    ...(comptaOnly?[]:[
      {key:"production",label:"Production",icon:"wrench",href:"/prod?page=production",withEcartsBadge:true},
      {key:"traceabilite",label:"Traçabilité",icon:"layers",href:"/prod?page=traceabilite"},
      ...(admin?[{key:"rentabilite",label:"Rentabilité",icon:"trending-up",href:"/prod?page=rentabilite",withDevisBadge:true}]:[]),
      // Meme section que la barre laterale de MyProd : le Planning garde sa
      // propre implementation de sidebar, elle doit donc etre tenue a jour en
      // meme temps, sinon on repart de deux navigations differentes.
      ...(canAccessOfTab()?[
        {section:"Fiches et OF"},
        {key:"of",label:"OF",icon:"file",href:"/prod?page=of",withPendingBadge:true},
        {key:"fiches",label:"Fiches techniques",icon:"file-text",href:"/prod?page=fiches"},
        {key:"scans",label:"Scans d'OF",icon:"scanner",href:"/prod?page=scans"},
      ]:[]),
      // Section « Outils » de MyProd, une entree par nature active.
      ...(OUTILS_NATURES.length?[
        {section:"Outils"},
        {key:"outils_derniers",label:"Vue générale",icon:"activity",href:"/prod?page=outils&vue=derniers"},
        ...OUTILS_NATURES.map(n=>({key:"outils_"+n.cle,label:n.label_pluriel||n.label,icon:n.icone||"outil",href:"/prod?page=outils&nature="+encodeURIComponent(n.cle)})),
      ]:[]),
    ]),
  ];
  return`<nav class="sidebar msb-nav"><div class="logo" title="Accueil MyProd" onclick="location.href='/prod?page=menu'"><div class="logo-brand">My<span>Prod</span></div><div class="logo-sub">by SIFA</div></div>${
    (()=>{ let section=null; return items.map(i=>{
      // Meme intitule repliable que dans MyProd : chevron, bascule au clic,
      // etat conserve dans NAV_REPLIEES.
      if(i.section){
        section = i.section;
        const replie = !!NAV_REPLIEES[i.section];
        const chevron = '<span class="ngl-chevron"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="6 9 12 15 18 9"/></svg></span>';
        // msb-section : format de titre commun a toutes les applis (v3.3.0).
        return `<div class="nav-section-label msb-section msb-toggle${replie?" ngl-collapsed":""}" data-section="${i.section}" onclick="toggleNavSection(this.dataset.section)"><span>${i.section}</span>${chevron}</div>`;
      }
      const pastille=(n,titre)=>`<span style="margin-left:auto;padding:1px 7px;border-radius:9px;background:var(--danger);color:white;font-size:10px;font-weight:700;line-height:1.5;flex-shrink:0" title="${titre}">${n>999?"999+":n}</span>`;
      const badge=(i.withPendingBadge && PENDING_OF_COUNT>0) ? pastille(PENDING_OF_COUNT, PENDING_OF_COUNT+" OF à associer manuellement")
        : (i.withEcartsBadge && ECARTS_COUNT>0) ? pastille(ECARTS_COUNT, ECARTS_COUNT+" écart"+(ECARTS_COUNT>1?"s":"")+" de saisie à traiter")
        : (i.withDevisBadge && DEVIS_A_TRAITER_COUNT>0) ? pastille(DEVIS_A_TRAITER_COUNT, DEVIS_A_TRAITER_COUNT+" dossier"+(DEVIS_A_TRAITER_COUNT>1?"s":"")+" à venir sans devis")
        : "";
      const cache = (section && NAV_REPLIEES[section]) ? ' style="display:none"' : '';
      return `<button type="button" class="nav-btn${i.key==="_planning"?" active":""}"${cache} onclick="location.href='${i.href}'"><span style="display:inline-flex;align-items:center;gap:10px;width:100%">${icon(i.icon,16)}<span>${i.label}</span>${badge}</span></button>`;
    }).join(""); })()
  }${planningSidebarFooterHtml()}</nav>`;
}
/* Sections repliees de la barre laterale. L'etat vit ici, hors du rendu :
 * la barre du Planning est reconstruite a chaque render(), mais elle relit
 * cet objet, donc le repli survit. On bascule aussi le DOM directement, pour
 * ne pas re-rendre la page entiere sur un clic de sidebar. */
var NAV_REPLIEES = {};
function toggleNavSection(nom){
  NAV_REPLIEES[nom] = !NAV_REPLIEES[nom];
  const replie = !!NAV_REPLIEES[nom];
  document.querySelectorAll('.sidebar .nav-section-label').forEach(function(el){
    if((el.dataset.section||'') !== nom) return;
    el.classList.toggle('ngl-collapsed', replie);
    let sib = el.nextElementSibling;
    // On s'arrete au prochain intitule ET au pied de page : sans cette
    // seconde borne, le repli emporterait Retour MySifa, le profil, le
    // theme et la deconnexion avec lui.
    while(sib
          && !sib.classList.contains('nav-section-label')
          && !sib.classList.contains('sidebar-bottom')){
      if(sib.classList.contains('nav-btn')) sib.style.display = replie ? 'none' : '';
      sib = sib.nextElementSibling;
    }
  });
}

async function loadPendingOfCount(){
  if(!canAccessOfTab())return;
  try{
    const r=await fetch("/api/admin/of-link-pending/count",{credentials:"include"});
    if(!r.ok){PENDING_OF_COUNT=0;return;}
    const data=await r.json();
    PENDING_OF_COUNT=Number(data&&data.count||0);
    try{render();}catch(e){}
  }catch(e){PENDING_OF_COUNT=0;}
}
// Ecarts de saisie (admin) et dossiers a venir sans devis (superadmin) : un
// echec laisse la pastille absente plutot qu'une erreur.
async function loadNavCounts(){
  if(!ME || !isAdmin(ME) || isComptaUser(ME)) return;
  const lire=async url=>{ try{ const r=await fetch(url,{credentials:"include"}); return r.ok?await r.json():null; }catch(e){ return null; } };
  const [ec,dv]=await Promise.all([
    lire("/api/prod/ecarts/count"),
    ME.role==="superadmin" ? lire("/api/rentabilite/a-venir-sans-devis/count") : Promise.resolve(null),
  ]);
  const ne=Number(ec&&ec.n||0), nd=Number(dv&&dv.total||0);
  if(ne===ECARTS_COUNT && nd===DEVIS_A_TRAITER_COUNT) return;
  ECARTS_COUNT=ne; DEVIS_A_TRAITER_COUNT=nd;
  try{render();}catch(e){}
}
// Natures d'outil : un refus (role sans acces) laisse la section absente.
async function loadOutilsNatures(){
  if(!ME || isComptaUser(ME)) return;
  try{
    const r=await fetch("/api/prod/outils/natures",{credentials:"include"});
    if(!r.ok) return;
    const d=await r.json();
    const n=(d&&d.natures)||[];
    if(JSON.stringify(n)===JSON.stringify(OUTILS_NATURES)) return;
    OUTILS_NATURES=n;
    try{render();}catch(e){}
  }catch(e){}
}
function renderPlanningOfPanel(){
  return `<div class="planning-of-panel">
    <div class="planning-of-toolbar">
      <div class="planning-of-toolbar-title">Fiches et OF</div>
      <div style="font-size:12px;color:var(--muted)">Accès aux ordres de fabrication et fiches techniques</div>
    </div>
    <div class="planning-of-empty">
      <div style="font-size:24px;margin-bottom:12px">${icon('file',32)}</div>
      <div>La fonctionnalité Fiches et OF est disponible via l'onglet OF dans le menu Production.</div>
      <div style="margin-top:8px"><a href="/prod?page=of" style="color:var(--accent);text-decoration:none;font-weight:700">Accéder à OF →</a></div>
    </div>
  </div>`;
}

function openSupport(){
  if(!ME) return;
  S.contactOpen=true;
  render();
}
function closeSupport(){
  S.contactOpen=false;
  S.contactSending=false;
  render();
}
async function sendSupport(){
  if(S.contactSending) return;
  const subject=String(S.contactSubject||"").trim();
  const message=String(S.contactMessage||"").trim();
  if(!message){ alert("Message obligatoire"); return; }
  S.contactSending=true; render();
  try{
    const r=await fetch("/api/messages/contact",{method:"POST",credentials:"include",headers:{"Content-Type":"application/json"},body:JSON.stringify({subject,message})});
    if(!r.ok){ throw new Error("err"); }
    S.contactOpen=false;
    S.contactSending=false;
    S.contactSubject="";
    S.contactMessage="";
    render();
    alert("Message envoyé au support");
  }catch(e){
    S.contactSending=false; render();
    alert("Envoi impossible");
  }
}

function renderContactModal(){
  if(!S.contactOpen) return "";
  return `<div class="contact-ov" onclick="if(event.target===this)closeSupport()">
    <div class="contact-box" onclick="event.stopPropagation()">
      <button type="button" class="contact-close" onclick="closeSupport()">×</button>
      <h3>Contacter le support</h3>
      <label>Objet (facultatif)</label>
      <input type="text" value="${escAttr(S.contactSubject||"")}" oninput="S.contactSubject=this.value" placeholder="Ex: Problème sur MyStock…">
      <label>Message *</label>
      <textarea oninput="S.contactMessage=this.value" placeholder="Décris ton besoin, avec contexte.">${escHtml(S.contactMessage||"")}</textarea>
      <div class="contact-actions">
        <button type="button" class="btn-ghost" onclick="closeSupport()">Annuler</button>
        <button type="button" class="btn" onclick="sendSupport()" ${S.contactSending?"disabled":""}>${S.contactSending?"Envoi…":"Envoyer"}</button>
      </div>
    </div>
  </div>`;
}

// Rendu mobile : vrai en dessous de 700 px. Un écouteur matchMedia
// re-render à la rotation du téléphone — sans lui, on resterait sur la
// mise en page évaluée au moment du premier render().
// Rendu mobile : vrai en dessous de 900 px de large — soit un téléphone
// en portrait, soit un téléphone en paysage (~852x393). Sans étendre à
// 900 px, la rotation retombait sur la timeline bureau, illisible sur
// 393 px de haut.
var _planMqMobile=null, _planMqPortrait=null;
function _planMobileSetup(){
  if(_planMqMobile) return;
  _planMqMobile=window.matchMedia('(max-width:900px)');
  _planMqPortrait=window.matchMedia('(orientation:portrait)');
  var _maj=function(){ if(typeof render==='function') render(); };
  [_planMqMobile,_planMqPortrait].forEach(function(mq){
    if(mq.addEventListener) mq.addEventListener('change',_maj);
    else if(mq.addListener) mq.addListener(_maj);
  });
}
function planningEnAgenda(){
  try{ _planMobileSetup(); return !!_planMqMobile.matches; }
  catch(e){ return false; }
}
function planningEnPaysage(){
  try{ _planMobileSetup(); return !!(_planMqPortrait && !_planMqPortrait.matches); }
  catch(e){ return false; }
}

/* ── Agenda vertical (mobile) ─────────────────────────────────────────
   Un bloc par jour ouvré. Chaque jour a sa propre échelle en heures
   ouvrées (window.s → window.e), à raison de PX_PAR_H px par heure,
   avec un plancher qui garantit qu'un dossier court reste lisible.
   Les slots utilisent le même modèle temps que le tableau bureau
   (computeTlWeekModel.gp), pour qu'un dossier soit à la même position
   dans les deux vues. */
var PLAN_AGENDA_PXH = 18;
var PLAN_AGENDA_MIN_H = 56;

function planAgendaSlotClass(s){
  var cls='';
  if(s.statut==='termine') cls+=' done';
  else if(s.statut==='en_cours') cls+=' live';
  var noOf=(s.numero_of||s.reference||'').trim().toLowerCase();
  var activeNo=S.activeDossier?(S.activeDossier.no_dossier||'').trim().toLowerCase():'';
  if(activeNo && noOf && activeNo===noOf) cls+=' live';
  if((s.fsc_requis===1||s.fsc_requis===true)) cls+=' fsc';
  if(Number(s.a_placer||0)===1 || Number(s.valide||0)===0) cls+=' hatch';
  if(typeof isRelanceAnnulation==='function' && isRelanceAnnulation(s)) cls+=' canc';
  return cls;
}

/* Rendu d'UN jour ouvré. Utilisé aussi bien en mode empilé qu'en colonnes.
   pxParHeure et minHeightSlot sont paramétrables pour densifier la colonne
   paysage (moins de hauteur disponible qu'un scroll vertical portrait). */
function renderPlanAgendaJour(col, todayIso, pxParHeure, minHeightSlot){
  const dayW=col.e-col.s;
  const tlH=Math.max(minHeightSlot*2, Math.round(dayW*pxParHeure));
  const daySlots=(S.timeline||[]).filter(s=>{
    const ss=new Date(s.start), se=new Date(s.end);
    return se>col.date && ss<addD(col.date,1);
  });
  const items=daySlots.map((s,idx)=>{
    const ss=new Date(s.start), se=new Date(s.end);
    const sod=new Date(col.date); sod.setHours(0,0,0,0);
    const hStart=Math.max(col.s, Math.min(col.e, (ss-sod)/36e5));
    const hEnd  =Math.max(col.s, Math.min(col.e, (se-sod)/36e5));
    if(hEnd-hStart<=0.02) return '';
    const top=Math.round((hStart-col.s)*pxParHeure);
    const rawH=(hEnd-hStart)*pxParHeure;
    const height=Math.max(minHeightSlot, Math.round(rawH));
    const co=couleurDossier(s,idx+1);
    _SLOTS_PAR_ID[s.entry_id||idx]=s;
    const cli=(s.client||'').trim()||(s.numero_of||s.reference||'—');
    const fm=s.format_l&&s.format_h?`${s.format_l} × ${s.format_h} mm`:'';
    const lz=s.laize?`${s.laize} mm`:'';
    const l2=[fm,lz].filter(Boolean).join(' · ');
    const startTxt=hhmmFromFloat(hStart);
    const endTxt=hhmmFromFloat(hEnd);
    const of=(s.numero_of||s.reference||'').trim();
    const l3parts=[`${startTxt} → ${endTxt}`];
    if(of) l3parts.push('OF '+of);
    if(s.date_livraison) l3parts.push('livr. '+s.date_livraison);
    const exig=s.exigences_production?String(s.exigences_production).trim():'';
    const short=height<80;
    const dur=fmtDur(s.duree_heures||0);
    const cls=planAgendaSlotClass(s)+(short?' short':'');
    return `<div class="plan-agenda-slot${cls}"
      style="top:${top}px;height:${height-3}px;background:${co}"
      data-eid="${s.entry_id||idx}"
      onclick="hideTip();ouvrirResumeDossier(${s.entry_id||idx});event.stopPropagation()">
      <div class="rail"></div>
      <div class="dur">${escHtml(dur)}</div>
      <div class="l1"><em>${escHtml(cli)}</em>${fscBadgeHtml(s)}${psBadgeHtml(s)}${transportBadgeHtml(s)}${gelBadgeHtml(s)}${concBadgeHtml(s)}${alerteBadgeHtml(s)}${annuleBadgeHtml(s)}</div>
      ${l2?`<div class="l2">${escHtml(l2)}</div>`:''}
      <div class="l3">${l3parts.map(escHtml).join(' · ')}</div>
      ${exig?`<div class="exig" title="${escAttr(exig)}">${escHtml(exig)}</div>`:''}
      ${relanceAnnulationHtml(s,"exig relance")}
    </div>`;
  }).join('');
  let grid='', times='';
  const step=2;
  const s0=Math.ceil(col.s/step)*step;
  for(let hh=s0; hh<=col.e; hh+=step){
    const y=Math.round((hh-col.s)*pxParHeure);
    grid+=`<div class="plan-agenda-grid" style="top:${y}px"></div>`;
    times+=`<i style="top:${y}px">${String(hh).padStart(2,'0')}:00</i>`;
  }
  let nowLine='';
  if(col.ds===todayIso){
    const nowDt=new Date();
    const localH=(nowDt-new Date(col.ds+'T00:00:00'))/36e5;
    if(localH>=col.s && localH<=col.e){
      const y=Math.round((localH-col.s)*pxParHeure);
      nowLine=`<div class="plan-agenda-now" style="top:${y}px"><b>${hhmmFromFloat(localH)}</b></div>`;
    }
  }
  const totalPrevu=daySlots.reduce((t,s)=>{
    const ss=new Date(s.start), se=new Date(s.end);
    const sod=new Date(col.date); sod.setHours(0,0,0,0);
    const hs=Math.max(col.s, Math.min(col.e, (ss-sod)/36e5));
    const he=Math.max(col.s, Math.min(col.e, (se-sod)/36e5));
    return t+Math.max(0,he-hs);
  },0);
  const pct=Math.min(100, Math.round(100*totalPrevu/dayW));
  return {
    slots: items || '<div class="plan-agenda-off" style="margin:8px 0 0">Aucun dossier planifié</div>',
    grid, times, nowLine, tlH,
    totalPrevu, pct, hourLbl: col.hourLbl||''
  };
}

function renderPlanningAgenda(){
  const a=document.getElementById("app");
  const machinesChips = (S.machines||[]).map(x=>
    `<button type="button" class="plan-agenda-chip${x.id===MID?' on':''}"
       onclick="changeMachine(${x.id})">${escHtml(x.nom||'')}</button>`
  ).join('');
  if(!MID || !(S.machines&&S.machines.length)){
    a.innerHTML=`<div class="app">${renderSidebar()}<main class="main">${renderPlanningMobileTopbar()}
      <div class="planning-container plan-agenda">
        <p style="color:var(--muted);padding:24px 4px 0">Aucune machine associée à votre compte.</p>
      </div>${renderContactModal()}</main></div><div id="mroot"></div>`;
    return;
  }
  const mon=addD(getMon(new Date()),S.wo*7);
  const model=computeTlWeekModel(mon);
  const wkLbl=S.wo===0?`S${wkNum(mon)} · cette semaine`
             :S.wo===-1?`S${wkNum(mon)} · précédente`
             :S.wo===1?`S${wkNum(mon)} · prochaine`
             :`S${wkNum(mon)}`;
  const wkNav=`<div class="plan-agenda-wknav">
    <button type="button" class="plan-agenda-chip wknav-arrow"
      onclick="S.wo--;load()" aria-label="Semaine précédente">${icon('chevron-left',18)}</button>
    <button type="button" class="plan-agenda-chip${S.wo===0?' on':''}"
      onclick="S.wo=0;load()">${escHtml(wkLbl)}</button>
    <button type="button" class="plan-agenda-chip wknav-arrow"
      onclick="S.wo++;load()" aria-label="Semaine suivante">${icon('chevron-right',18)}</button>
  </div>`;

  const todayIso=ymd(new Date());
  const paysage=planningEnPaysage();
  // Densité : le portrait scrolle librement (18 px/h). Le paysage tient
  // dans ~250 px de hauteur utile, on descend à 12 px/h et le plancher
  // à 44 px pour qu'un dossier court reste tapable.
  const PX=paysage?12:PLAN_AGENDA_PXH;
  const MINH=paysage?44:PLAN_AGENDA_MIN_H;

  let daysHtml='';
  if(model.err){
    daysHtml=`<div class="plan-agenda-off">Aucune journée travaillée cette semaine.</div>`;
  }else if(paysage){
    // Mode colonnes : une colonne par jour ouvré. La grille scrolle
    // horizontalement si les 5 colonnes ne tiennent pas.
    const cols=(model.cols||[]).map(col=>{
      const j=renderPlanAgendaJour(col, todayIso, PX, MINH);
      const isToday=col.ds===todayIso;
      const short=fmtLivraisonLong(col.ds).replace(/\s\d{4}$/,'');
      const cap=short.charAt(0).toUpperCase()+short.slice(1);
      return `<div class="plan-agenda-wcol${isToday?' today':''}">
        <div class="plan-agenda-wcol-head">
          <b>${escHtml(cap)}</b>
          <div class="sub"><span class="win">${escHtml(j.hourLbl)}</span>
            <span class="charge"><i class="${j.pct>=98?'hot':''}" style="width:${j.pct}%"></i></span>
            <span class="win">${j.totalPrevu.toFixed(1)}h</span></div>
        </div>
        <div class="plan-agenda-wcol-body">
          <div class="plan-agenda-hours">${j.times}</div>
          <div class="plan-agenda-tl" style="height:${j.tlH}px">
            ${j.grid}${j.slots}${j.nowLine}
          </div>
        </div>
      </div>`;
    }).join('');
    daysHtml=`<div class="plan-agenda-week">${cols}</div>`;
  }else{
    // Mode empilé (portrait) : les jours descendent, chacun avec sa barre.
    (model.cols||[]).forEach(col=>{
      const j=renderPlanAgendaJour(col, todayIso, PX, MINH);
      const isToday=col.ds===todayIso;
      const dayLbl=fmtLivraisonLong(col.ds);
      const dayCap=dayLbl.charAt(0).toUpperCase()+dayLbl.slice(1);
      daysHtml+=`<div class="plan-agenda-daybar${isToday?' today':''}">
        <b>${escHtml(dayCap)}</b>
        <span class="win">${escHtml(j.hourLbl)}</span>
        <span class="charge"><i class="${j.pct>=98?'hot':''}" style="width:${j.pct}%"></i></span>
        <span class="win">${j.totalPrevu.toFixed(1)} h</span>
      </div>
      <div class="plan-agenda-day">
        <div class="plan-agenda-hours">${j.times}</div>
        <div class="plan-agenda-tl" style="height:${j.tlH}px">
          ${j.grid}${j.slots}${j.nowLine}
        </div>
      </div>`;
    });
  }

  const cls='planning-container plan-agenda'+(paysage?' plan-agenda--paysage':'');
  a.innerHTML=`<div class="app">${renderSidebar()}<main class="main">${renderPlanningMobileTopbar()}
    <div class="${cls}" data-page-enter>
      <div class="plan-agenda-machines">${machinesChips}</div>
      ${wkNav}
      ${daysHtml}
      ${CAN_EDIT?`<button type="button" class="plan-agenda-fab" onclick="openEdit(null)" aria-label="Ajouter un dossier">${icon('plus',26)}</button>`:''}
    </div>${renderContactModal()}</main></div><div id="mroot"></div>`;
}

function render(){
  const a=document.getElementById("app");
  if(S.loading){
    a.innerHTML=`<div class="app">${renderSidebar()}<main class="main">${renderPlanningMobileTopbar()}<div class="planning-container" data-page-enter style="display:flex;align-items:center;justify-content:center;min-height:50vh;color:var(--muted)">Chargement…</div>${renderContactModal()}</main></div><div id="mroot"></div>`;
    return;
  }
  const m=S.machine||{nom:"?"};
  CAN_EDIT = isAdmin(ME);
  IS_DIR_OR_SUPER = !!(ME && (ME.role==="superadmin" || ME.role==="direction"));
  IS_PLANNING_RO_ROLE = !!(ME && ME.role==="commercial");
  const IS_COMPTA_RO = !!(ME && ME.role==="comptabilite");
  SHOW_DOSSIERS = CAN_EDIT;
  // Sous 700 px, l'agenda vertical remplace tout le rendu bureau.
  // Réutilise les mêmes données (S.machines, S.timeline, S.activeDossier)
  // et les mêmes actions (changeMachine, openEdit, load).
  if(planningEnAgenda()){ renderPlanningAgenda(); return; }
  let runLbl="";
  if(SHOW_DOSSIERS){
    const run=S.entries.find(e=>e.statut==="en_cours");
    runLbl=run?(run.client||run.numero_of||run.reference||""):"";
  }else{
    const runSlot=(S.timeline||[]).find(s=>s.statut==="en_cours");
    runLbl=runSlot?(runSlot.client||runSlot.numero_of||runSlot.reference||""):"";
  }
  const totH=S.entries.filter(e=>e.statut!=="termine").reduce((s,e)=>s+e.duree_heures,0);
  const nb=S.entries.filter(e=>e.statut!=="termine").length;
  const sl=S.timeline;
  const m1=addD(getMon(new Date()),S.wo*7),m2=addD(m1,7);
  const w1=wkNum(m1),w2=wkNum(m2);
  const nw=S.view==="1w"?1:S.view==="4w"?4:2;
  const navLbl=S.wo===0?"actuelle":`S${w1}`;
  let tlBlocks="";
  for(let wi=0;wi<nw;wi++){
    const mn=addD(m1,wi*7);
    const lblCls=wi===0?"cur":"nxt";
    tlBlocks+=`<div ${wi<nw-1?'style="margin-bottom:16px"':""}>
      ${weekHeaderRow(mn,lblCls)}
      ${mkTL(mn,sl)}
    </div>`;
  }

  if(SHOW_DOSSIERS){
    try{
      const ent = S.entries || [];
      let firstNonTerm = ent.findIndex(e => (e && e.statut) !== "termine");
      let anchorIdx;
      if(firstNonTerm === -1) anchorIdx = Math.max(0, ent.length - 2);
      else anchorIdx = Math.max(0, firstNonTerm - 2);
      S._scrollAnchorIdx = anchorIdx;
    }catch(e){ S._scrollAnchorIdx = null; }
  }else S._scrollAnchorIdx = null;

  if(!MID || !(S.machines&&S.machines.length)){
    const fabMsg=`<p style="color:var(--muted);line-height:1.5;margin:0">Aucune machine n’est associée à votre compte pour l’instant. Les machines s’affichent lorsque le champ <strong>machine</strong> de vos <strong>saisies de production</strong> correspond au nom ou au code d’une machine du planning, ou lorsqu’une machine par défaut est renseignée sur votre fiche utilisateur.</p>`;
    const admMsg=`<p style="color:var(--muted);line-height:1.5;margin:0">Aucune machine active n’est disponible dans l’application.</p>`;
    const isFab=ME&&ME.role==="fabrication";
    a.innerHTML=`<div class="app">${renderSidebar()}<main class="main">${renderPlanningMobileTopbar()}<div class="planning-container" data-page-enter style="max-width:560px;margin:40px auto;padding:0 16px;color:var(--text)">
      <h1 style="font-size:18px;margin:0 0 12px">Planning</h1>
      ${isFab?fabMsg:admMsg}
    </div>${renderContactModal()}</main></div><div id="mroot"></div>`;
    return;
  }

  // Motion : cascade d'entree au changement d'onglet / vue uniquement.
  const _moPlanKey=(S.planningTab||'')+'|'+(S.view||'')+'|'+(S.planningVue||'');
  const _moPlanEnter=(window._moPlanLastKey!==_moPlanKey);
  window._moPlanLastKey=_moPlanKey;
  const _moPlanAttr=_moPlanEnter?' data-page-enter':'';
  a.innerHTML=`<div class="app">${renderSidebar()}<main class="main">${renderPlanningMobileTopbar()}<div class="planning-container"${_moPlanAttr}>
  <header class="header">
    <div class="h-left">
      <div>
        <select class="m-sel" onchange="changeMachine(this.value)" aria-label="Sélection de la machine">
          ${(S.machines||[]).map(x=>`<option value="${x.id}" ${x.id===MID?"selected":""}>${escAttr(x.nom||'')}</option>`).join("")}
        </select>
        <div class="m-sub">${escHtml(planningVueLabel())} — MyProd by SIFA</div>
      </div>
    </div>
    <div class="h-right">
      ${CAN_EDIT&&machineKey()==="C2"?`<button type="button" class="reset-days-btn" onclick="resetDefaultDaysCohesio2()" title="Réinitialiser jours (Cohésio 2)">↺ Base jours</button>`:""}
      ${SHOW_DOSSIERS?`<button type="button" class="reset-days-btn" onclick="packAttenteAfterEnCours()" title="Recaler les en attente derrière le en cours">⇥ En attente</button>`:""}
      ${SHOW_DOSSIERS?`<button type="button" class="reset-days-btn" onclick="packTerminesToNow()" title="Recaler les terminés jusqu'à maintenant">⇤ Terminés</button>`:""}
      ${SHOW_DOSSIERS?`<button type="button" class="reset-days-btn" onclick="packTerminesBeforeEnCoursAll()" title="Replacer les terminés avant le en cours (toutes machines)">⇤ Terminés → en cours</button>`:""}
      ${CAN_EDIT?`<button type="button" class="hist-btn" onclick="openHistoriqueModal('machine')" title="Qui a modifié quoi sur le planning, et quand">${icon('clock',14)} Historique des modifications</button>`:""}
      ${CAN_EDIT?`<button type="button" class="gear-btn" onclick="openDefaultsModal()" title="Réglages horaires par défaut" aria-label="Réglages">${icon('settings',16)}</button>`:""}
      ${IS_COMPTA_RO?`<div class="badge" style="background:var(--accent-bg);color:var(--accent);border:1px solid var(--border)">Lecture seule</div>`:""}
      ${runLbl?`<div class="badge badge-run"><div class="dot"></div>${escAttr(runLbl)}</div>`:""}
      ${SHOW_DOSSIERS?`<div class="badge badge-info">${totH}h · ${nb} dossiers</div>`:""}
    </div>
  </header>
  <div style="padding:0 0 16px">
    <div class="planning-tab-nav">
      <button type="button" class="planning-tab-btn ${S.planningTab==='timeline'?' active':''}" onclick="setPlanningTab('timeline')">${icon('calendar',16)} Timeline</button>
    </div>
  </div>
    <section class="sec"${_moPlanAttr}>
      <div class="sec-hdr">
        ${renderPlanningVueSelect()}
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
          <div class="view-tabs">
            <button type="button" class="view-tab ${S.view==="1w"?"active":""}" onclick="setView('1w')">Semaine</button>
            <button type="button" class="view-tab ${S.view==="2w"?"active":""}" onclick="setView('2w')">2 semaines</button>
            <button type="button" class="view-tab ${S.view==="4w"?"active":""}" onclick="setView('4w')">4 semaines</button>
          </div>
          <div class="wk-nav">
            <button type="button" onclick="S.wo--;load()">◀</button>
            <button type="button" class="today" onclick="S.wo=0;load()">${navLbl}</button>
            <button type="button" onclick="S.wo++;load()">▶</button>
          </div>
          ${CAN_EDIT&&hasSaisieReelle()?`<button type="button" class="btn-s" onclick="openImportOrphan()" style="display:inline-flex;align-items:center;gap:5px;padding:6px 12px;font-size:11px" title="Ajouter un dossier terminé depuis les saisies de production"><span style="font-size:15px;line-height:1">+</span> Importer dossier</button>`:""}
        </div>
      </div>
      <div style="font-size:11px;color:var(--muted);margin:-8px 0 12px">Gérez les jours et horaires via l'icône ⚙ de chaque semaine.</div>
      <div style="margin-bottom:12px;display:flex;align-items:center;gap:10px;flex-wrap:wrap">
        <div style="position:relative;max-width:360px;flex:1;min-width:160px">
          <input type="text" id="tl-search" placeholder="Rechercher dans la timeline (client, OF, réf produit…)" value="${escAttr(S.tlSearchQuery||"")}"
            oninput="S.tlSearchIdx=0;S.tlSearchQuery=this.value;renderTL()"
            onkeydown="if(event.key==='Enter'){event.shiftKey?tlSearchPrev():tlSearchNext();event.preventDefault()}"
            style="width:100%;padding:8px 34px 8px 12px;border:1px solid var(--border2);border-radius:8px;background:var(--bg);color:var(--text);font-size:12px;font-family:var(--mono);outline:none">
          <button type="button" onclick="tlSearchNext()" title="Résultat suivant (Entrée)"
            style="position:absolute;right:8px;top:50%;transform:translateY(-50%);background:transparent;border:none;color:var(--muted);cursor:pointer;padding:2px;display:flex;align-items:center;line-height:1">
            ${icon('search',14)}
          </button>
        </div>
        ${psmBoutonsHtml()}${pcoBoutonHtml()}
        <span id="tl-match-count" style="font-size:12px;font-weight:700;color:#67e8f9;font-family:var(--mono);display:none;white-space:nowrap"></span>
        <div id="tl-other-machines" style="display:none;align-items:center;gap:6px;flex-wrap:wrap"></div>
        <div id="tl-match-nav" style="display:none;align-items:center;gap:6px">
          <button type="button" onclick="tlSearchPrev()" title="Précédent (Shift+Entrée)"
            style="display:flex;align-items:center;gap:4px;font-size:11px;padding:5px 10px;border-radius:6px;border:1px solid var(--border2);background:transparent;color:var(--text2);cursor:pointer;font-family:inherit">
            ${icon('chevron-left',13)} Préc.
          </button>
          <button type="button" onclick="tlSearchNext()" title="Suivant (Entrée)"
            style="display:flex;align-items:center;gap:4px;font-size:11px;padding:5px 10px;border-radius:6px;border:1px solid var(--border2);background:transparent;color:var(--text2);cursor:pointer;font-family:inherit">
            Suiv. ${icon('chevron-right',13)}
          </button>
          <button type="button" onclick="S.tlSearchQuery='';S.tlSearchIdx=0;document.getElementById('tl-search').value='';renderTL()"
            style="font-size:11px;padding:5px 10px;border-radius:6px;border:1px solid var(--border2);background:transparent;color:var(--muted);cursor:pointer;font-family:inherit">✕</button>
        </div>
      </div>
      <div id="tl-blocks-container">${tlBlocks}</div>
      <div class="legend" id="tl-legend"></div>
    </section>
    ${SHOW_DOSSIERS?`<section class="sec"${_moPlanAttr} id="sec-dossiers" data-bloc="planning.dossiers" data-bloc-objet="${MID}" data-bloc-objet-libelle="${escAttr((S.machine&&S.machine.nom)||'')}">
      <div class="sec-hdr" data-bloc-entete>
        <div class="sec-title">Dossiers de production</div>
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
          <div style="position:relative;max-width:360px;flex:1;min-width:160px">
            <input type="text" id="planning-search" placeholder="Rechercher (client, ref, OF, réf produit, format…)" value="${escAttr(S.searchQuery)}"
              oninput="S.searchQuery=this.value;renderEntries();"
              style="width:100%;padding:8px 34px 8px 12px;border:1px solid var(--border2);border-radius:8px;background:var(--bg);color:var(--text);font-size:12px;font-family:var(--mono);outline:none">
            <span style="position:absolute;right:10px;top:50%;transform:translateY(-50%);color:var(--muted);font-size:14px">🔍</span>
          </div>
          <div id="list-other-machines" style="display:none;align-items:center;gap:6px;flex-wrap:wrap"></div>
          ${CAN_EDIT?`<button type="button" class="btn-p" onclick="openAdd()"><span style="font-size:18px;line-height:1">+</span> Ajouter</button>`:""}
          <button type="button" class="btn-s" onclick="exportDossiers()" style="display:inline-flex;align-items:center;gap:6px;padding:8px 14px;font-size:12px">${icon('download',14)} Exporter</button>
        </div>
      </div>
      <div class="th"><span></span><span></span><span>Client</span><span>Format</span><span>Ref OF</span><span>Ref prod.</span><span>Laize</span><span>Livraison</span><span>Commentaire</span><span>Durée</span><span>Statut</span><span class="act-c">Actions</span></div>
      <div id="tbody"></div>
    </section>`:""}
  ${renderContactModal()}</div></main></div><div id="mroot"></div>`;
  if(SHOW_DOSSIERS) renderEntries();
  buildLegend(sl, m1, nw);
  if(SHOW_DOSSIERS) autoScrollDossiersIfNeeded();
  // Nouveau container → réinitialise le flag de liaison DnD timeline
  _tlDDContainerBound=false;
  // Réappliquer la recherche timeline + DnD après re-render complet
  requestAnimationFrame(()=>{computeAllTlMatches();updateTlMatchInfo();setupTlDD();});
  // Motion : (re)scan apres chaque render — pose --i pour les cascades et
  // arme les Observers. No-op si window.Motion absent (defer non charge).
  try{ if(window.Motion) window.Motion.scan(document); }catch(_){}
  // L'adresse suit ce qui vient d'être affiché.
  planningSyncUrl();
}

// ── Timeline search — scan ALL slots (across all week offsets) ──────────────
function computeAllTlMatches(){
  const q=(S.tlSearchQuery||"").toLowerCase().trim();
  if(!q){_allTlMatches=[];return;}
  _allTlMatches=(S.timeline||[]).filter(s=>{
    const cli=(s.client||"").trim()||(s.numero_of||s.reference||"");
    const fm=s.format_l&&s.format_h?`${s.format_l} × ${s.format_h} mm`:"";
    const lz=s.laize?String(s.laize):"";
    const fields=[cli,s.numero_of||"",s.reference||"",s.ref_produit||"",s.description||"",fm,lz].map(f=>f.toLowerCase());
    return fields.some(f=>f.includes(q));
  });
  scheduleCrossMachineSearch();
}

// ── Cross-machine search (chips) ─────────────────────────────────────────────
let _xmsT=null;
let _xmsInflight=null;
let _xmsLastKey="";
async function crossMachineSearchNow(){
  if(!MID) return;
  const q1=(S.searchQuery||"").trim();
  const q2=(S.tlSearchQuery||"").trim();
  const key=(q1||"")+"\n"+(q2||"")+"\n"+String(MID||"");
  if(key===_xmsLastKey) return;
  _xmsLastKey=key;

  // Rien à chercher → cacher les chips.
  const tlEl=document.getElementById("tl-other-machines");
  const lsEl=document.getElementById("list-other-machines");
  if(!q1 && !q2){
    if(tlEl) tlEl.style.display="none";
    if(lsEl) lsEl.style.display="none";
    return;
  }

  const q = (q2 || q1).trim();
  if(!q){
    if(tlEl) tlEl.style.display="none";
    if(lsEl) lsEl.style.display="none";
    return;
  }

  if(_xmsInflight) return await _xmsInflight;
  _xmsInflight=(async()=>{
    try{
      const rows=await api(`/search?q=`+encodeURIComponent(q)+`&limit_per_machine=3`);
      const list=Array.isArray(rows)?rows:[];
      const other=list.filter(r=>String(r.machine_id)!==String(MID) && (r.count||0)>0);

      function mkChip(r){
        const label=(r.count||0)+' dossier'+((r.count||0)>1?'s':'')+' en '+(r.nom||('Machine '+r.machine_id));
        const b=document.createElement("button");
        b.type="button";
        b.className="btn-s";
        b.textContent=label;
        b.style.padding="6px 10px";
        b.style.fontSize="11px";
        b.style.borderRadius="999px";
        b.style.whiteSpace="nowrap";
        b.title="Ouvrir cette machine avec la même recherche";
        b.onclick=()=>{
          const sp=new URLSearchParams();
          sp.set("machine", String(r.machine_id));
          if(q1) sp.set("q", q1);
          if(q2) sp.set("tlq", q2);
          sp.set("auto","1");
          appendPlanningVueParam(sp);
          location.href="/planning?"+sp.toString();
        };
        return b;
      }

      // Timeline chips
      if(tlEl){
        tlEl.innerHTML="";
        if(other.length){
          other.forEach(r=>tlEl.appendChild(mkChip(r)));
          tlEl.style.display="flex";
        }else tlEl.style.display="none";
      }
      // List chips
      if(lsEl){
        lsEl.innerHTML="";
        if(other.length){
          other.forEach(r=>lsEl.appendChild(mkChip(r)));
          lsEl.style.display="flex";
        }else lsEl.style.display="none";
      }
    }catch(e){
      if(tlEl) tlEl.style.display="none";
      if(lsEl) lsEl.style.display="none";
    }
  })();
  try{return await _xmsInflight;}finally{_xmsInflight=null;}
}
function scheduleCrossMachineSearch(){
  if(_xmsT) clearTimeout(_xmsT);
  _xmsT=setTimeout(()=>{_xmsT=null;crossMachineSearchNow();},280);
}

function woForSlot(s){
  // Calcule le S.wo qui rend ce slot visible (aligne la semaine du slot sur la vue)
  const slotMon=getMon(new Date(s.start));
  const curMon=getMon(new Date());
  const diffDays=Math.round((slotMon.getTime()-curMon.getTime())/864e5);
  return Math.floor(diffDays/7);
}

function updateTlMatchInfo(){
  const n=_allTlMatches.length;
  const q=!!(S.tlSearchQuery&&S.tlSearchQuery.trim());
  if(S.tlSearchIdx>=n) S.tlSearchIdx=Math.max(0,n-1);
  // Compteur
  const cntEl=document.getElementById("tl-match-count");
  if(cntEl){
    cntEl.textContent=q?(n>0?`${S.tlSearchIdx+1} / ${n}`:"0 résultat"):"";
    cntEl.style.display=q?"inline":"none";
  }
  // Boutons nav
  const navEl=document.getElementById("tl-match-nav");
  if(navEl) navEl.style.display=(q&&n>0)?"flex":"none";
  // Highlight : cyan sur le courant, blanc atténué sur les autres visibles
  const curId=n>0?String(_allTlMatches[S.tlSearchIdx].entry_id):"";
  document.querySelectorAll("#tl-blocks-container .slot").forEach(el=>{
    const isMatch=el.classList.contains("tl-match");
    const isCur=isMatch && el.dataset.eid===curId;
    el.classList.toggle("tl-match-current", isCur);
    if(!isMatch) return;
    el.style.outline=isCur?"4px solid var(--accent)":"3px solid rgba(255,255,255,.7)";
    el.style.outlineOffset=isCur?"3px":"2px";
  });
  // Scroll vers le slot courant (s'il est dans le DOM)
  if(curId){
    const curDom=document.querySelector(`#tl-blocks-container .slot[data-eid="${curId}"]`);
    if(curDom) requestAnimationFrame(()=>curDom.scrollIntoView({behavior:"smooth",block:"nearest"}));
  }
}

async function tlNavTo(rawIdx){
  if(!_allTlMatches.length) return;
  const n=_allTlMatches.length;
  S.tlSearchIdx=((rawIdx%n)+n)%n;
  const s=_allTlMatches[S.tlSearchIdx];
  // Si le slot est hors de la vue courante → déplacer la vue
  const targetWo=woForSlot(s);
  const nw=S.view==="1w"?1:S.view==="4w"?4:2;
  const m1=addD(getMon(new Date()),S.wo*7);
  const viewEnd=addD(m1,nw*7);
  const ss=new Date(s.start),se=new Date(s.end);
  const visible=ss<viewEnd&&se>m1;
  if(!visible){
    S.wo=targetWo;
    try{ await Promise.all([loadDayWorked(),loadDayHoraires(),loadHolidays()]); }catch(e){}
  }
  renderTL();
}
function tlSearchNext(){ tlNavTo(S.tlSearchIdx+1); }
function tlSearchPrev(){ tlNavTo(S.tlSearchIdx-1); }

function renderTL(){
  computeAllTlMatches();
  const m1=addD(getMon(new Date()),S.wo*7);
  const nw=S.view==="1w"?1:S.view==="4w"?4:2;
  const sl=S.timeline;
  let tlBlocks="";
  for(let wi=0;wi<nw;wi++){
    const mn=addD(m1,wi*7);
    const lblCls=wi===0?"cur":"nxt";
    tlBlocks+=`<div ${wi<nw-1?'style="margin-bottom:16px"':""}>
      ${weekHeaderRow(mn,lblCls)}
      ${mkTL(mn,sl)}
    </div>`;
  }
  const container=document.getElementById("tl-blocks-container");
  if(container) container.innerHTML=tlBlocks;
  buildLegend(sl, m1, nw);
  requestAnimationFrame(()=>{updateTlMatchInfo();setupTlDD();selAppliquer();});
}

// ── Drag & Drop timeline slots ──
// Les listeners dragover/drop sont sur le conteneur (stable) et non sur les slots
// (recréés à chaque render). _tlDDContainerBound évite les doublons de listeners.
let _tlDragEid=null;
let _tlBloc=null;
let _tlDDContainerBound=false;

// ── Sélection multiple de dossiers ──
// Cmd/Ctrl+clic ajoute ou retire un dossier, Maj+clic sélectionne la plage
// (ordre du planning), Échap ou clic simple vide la sélection. Glisser un
// dossier sélectionné déplace tout le bloc, dans l'ordre actuel des dossiers,
// comme un seul dossier. Seuls les dossiers en attente sont sélectionnables.
let _selAncre=null;
function selPeutContenir(id){
  const e=(S.entries||[]).find(x=>x.id===id);
  return !!e && e.statut!=="en_cours" && e.statut!=="termine";
}
function selPrune(){
  if(!S.selection) S.selection=new Set();
  for(const id of Array.from(S.selection)) if(!selPeutContenir(id)) S.selection.delete(id);
}
function selAppliquer(){
  selPrune();
  document.querySelectorAll("#tbody .tr[data-eid], #tl-blocks-container .slot[data-eid]").forEach(el=>{
    el.classList.toggle("sel", S.selection.has(+el.dataset.eid));
  });
  selMajBarre();
}
function selVider(){
  _selAncre=null;
  if(!S.selection||!S.selection.size) return;
  S.selection.clear();
  selAppliquer();
}
function selMajBarre(){
  let bar=document.getElementById("sel-barre");
  const n=S.selection?S.selection.size:0;
  if(!n){ if(bar) bar.remove(); return; }
  if(!bar){
    bar=document.createElement("div");
    bar.id="sel-barre";
    bar.className="sel-barre";
    document.body.appendChild(bar);
  }
  bar.innerHTML=`<span>${n} dossier${n>1?"s":""} sélectionné${n>1?"s":""} · glisser pour déplacer le bloc</span>`+
    `<button type="button" onclick="selVider()" title="Désélectionner (Échap)">`+
    `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>Désélectionner</button>`;
}
function selClic(ev, eid){
  selPrune();
  if(ev.shiftKey && _selAncre!=null){
    const ids=(S.entries||[]).map(e=>e.id);
    const a=ids.indexOf(_selAncre), b=ids.indexOf(eid);
    if(a>=0&&b>=0){
      const lo=Math.min(a,b), hi=Math.max(a,b);
      for(let i=lo;i<=hi;i++) if(selPeutContenir(ids[i])) S.selection.add(ids[i]);
    }
  }else if(!selPeutContenir(eid)){
    showToast("Dossier en cours ou terminé — il ne se déplace pas.","info");
    return;
  }else{
    if(S.selection.has(eid)) S.selection.delete(eid); else S.selection.add(eid);
    _selAncre=eid;
  }
  selAppliquer();
}
// Dossiers emportés par un drag qui part de eid : toute la sélection si eid en fait partie.
function selBlocPour(eid){
  selPrune();
  if(S.selection.has(eid) && S.selection.size>1){
    const set=S.selection;
    return (S.entries||[]).map(e=>e.id).filter(id=>set.has(id));
  }
  return [eid];
}
// Nouvel ordre : le bloc (dans son ordre actuel) posé avant anchorId, après
// si after, ou en fin de liste si anchorId est null.
function ordreAvecBloc(ids, bloc, anchorId, after){
  const set=new Set(bloc);
  const blk=ids.filter(id=>set.has(id));
  const rest=ids.filter(id=>!set.has(id));
  let pos=anchorId==null?rest.length:rest.indexOf(anchorId);
  if(pos<0) return null;
  if(anchorId!=null&&after) pos++;
  rest.splice(pos,0,...blk);
  return rest;
}
function dragImageBloc(ev, n){
  if(n<2||!ev.dataTransfer||!ev.dataTransfer.setDragImage) return;
  const g=document.createElement("div");
  g.className="sel-ghost";
  g.textContent=n+" dossiers";
  document.body.appendChild(g);
  ev.dataTransfer.setDragImage(g,12,12);
  setTimeout(()=>g.remove(),0);
}
// ── Actions rapides sur la sélection ──
// Un bouton d'action cliqué sur un dossier qui fait partie d'une sélection de
// plusieurs dossiers agit sur toute la sélection. Hors sélection : le dossier seul.
function selBlocAction(id){
  selPrune();
  return (S.selection.has(id)&&S.selection.size>1)?selBlocPour(id):null;
}
async function reorderBloc(ids, okMsg){
  if(!reorderKeepsLocked(S.entries.map(e=>e.id), ids)){
    showToast("Déplacement impossible — l'ordre des dossiers déjà produits changerait.","danger");
    return;
  }
  const savedTbodyScroll=document.getElementById("tbody")?.scrollTop??0;
  _suppressAutoScroll=true;
  try{
    await api(`/machines/${MID}/reorder`,{method:"POST",body:JSON.stringify({entry_ids:ids})});
    await load();
    showToast(okMsg,"success");
  }catch(e){
    showToast(apiErrorMessage(e,"Réordonnancement impossible."),"danger");
    await load();
  }finally{
    _suppressAutoScroll=false;
    requestAnimationFrame(()=>requestAnimationFrame(()=>{
      const tbody=document.getElementById("tbody");
      if(tbody&&savedTbodyScroll>0) tbody.scrollTop=savedTbodyScroll;
    }));
  }
}
// Monter / descendre : le bloc, regroupé, passe par-dessus le dossier en
// attente voisin (avant le premier du bloc, ou après le dernier).
async function moveBloc(bloc, delta){
  const l=S.entries||[];
  const ids=l.map(e=>e.id);
  const set=new Set(bloc);
  const pos=ids.map((id,k)=>set.has(id)?k:-1).filter(k=>k>=0);
  let anchor=null;
  if(delta<0){
    for(let j=pos[0]-1;j>=0;j--) if(!estVerrouille(l[j])&&!set.has(ids[j])){ anchor=ids[j]; break; }
  }else{
    for(let j=pos[pos.length-1]+1;j<l.length;j++) if(!estVerrouille(l[j])&&!set.has(ids[j])){ anchor=ids[j]; break; }
  }
  if(anchor==null){
    showToast(delta<0?"Déjà les prochains dossiers à produire.":"Déjà les derniers dossiers en attente.","info");
    return;
  }
  const ordre=ordreAvecBloc(ids, bloc, anchor, delta>0);
  if(ordre) await reorderBloc(ordre, "Ordre enregistré.");
}
async function blocEnTete(bloc){
  const l=S.entries||[];
  const set=new Set(bloc);
  const premier=l.find(e=>!estVerrouille(e)&&!set.has(e.id));
  if(!premier){ showToast("Déjà les prochains dossiers à produire.","info"); return; }
  const ordre=ordreAvecBloc(l.map(e=>e.id), bloc, premier.id, false);
  if(ordre) await reorderBloc(ordre, `${bloc.length} dossiers passés en tête.`);
}
async function supprimerDepuisLigne(id){
  if(!CAN_EDIT) return;
  const bloc=selBlocAction(id);
  if(!bloc){ if(confirm("Supprimer ?")) delEntry(id); return; }
  if(!confirm(`Supprimer les ${bloc.length} dossiers sélectionnés ?`)) return;
  let ko=0;
  for(const eid of bloc){
    try{ await api(`/machines/${MID}/entries/${eid}`,{method:"DELETE"}); }catch(e){ ko++; }
  }
  selVider();
  await load();
  if(ko) showToast(`${bloc.length-ko} dossiers supprimés, ${ko} refusés.`,"danger");
  else showToast(`${bloc.length} dossiers supprimés.`,"success");
}
function _selCible(ev){
  if(!CAN_EDIT) return null;
  const t=ev.target;
  if(!t||!t.closest) return null;
  if(t.closest("button,select,input,textarea,a,.slot-resize-handle")) return null;
  return t.closest("#tbody .tr[data-eid], #tl-blocks-container .slot[data-eid]");
}
// Dossier saisi à la souris : l'infobulle disparaît et ne revient qu'au
// relâchement, sinon elle masque la zone où l'on veut déposer le dossier.
let _tipBloque=false;
document.addEventListener("mousedown",ev=>{
  if(ev.button!==0||!ev.target||!ev.target.closest) return;
  if(ev.target.closest("#tl-blocks-container .slot[data-eid]")){ _tipBloque=true; hideTip(); }
},true);
document.addEventListener("mouseup",()=>{ _tipBloque=false; },true);
document.addEventListener("dragend",()=>{ _tipBloque=false; hideTip(); },true);
// Maj/Cmd+mousedown : empêcher la sélection de texte du navigateur.
document.addEventListener("mousedown",ev=>{
  if((ev.shiftKey||ev.metaKey||ev.ctrlKey) && _selCible(ev)) ev.preventDefault();
},true);
document.addEventListener("click",ev=>{
  const el=_selCible(ev);
  if(!el) return;
  if(ev.metaKey||ev.ctrlKey||ev.shiftKey){
    ev.preventDefault();
    ev.stopPropagation();
    selClic(ev, +el.dataset.eid);
  }else{
    selVider();
  }
},true);
document.addEventListener("keydown",ev=>{
  if(ev.key!=="Escape"||!S.selection||!S.selection.size) return;
  const mr=document.getElementById("mroot");
  if(mr&&mr.firstElementChild) return;
  selVider();
});
function lockedPositionsFromIds(ids){
  const locked = (S.entries||[]).filter(e=>e.statut==="en_cours"||e.statut==="termine").map(e=>e.id);
  const pos={};
  locked.forEach(id=>{ const i=ids.indexOf(id); if(i>=0) pos[id]=i; });
  return pos;
}
// Même règle que _ordre_verrouille_respecte côté serveur : la tête de liste
// (terminés / en cours avant le premier dossier en attente) est figée, un
// dossier en cours garde sa place, les terminés gardent leur ordre entre eux.
// Un terminé resté en bas de liste ne bloque plus les dossiers en attente.
function reorderKeepsLocked(idsBefore, idsAfter){
  const st={};
  (S.entries||[]).forEach(e=>{ st[e.id]=e.statut; });
  const isLk=id=>st[id]==="en_cours"||st[id]==="termine";
  let tete=0;
  while(tete<idsBefore.length&&isLk(idsBefore[tete])) tete++;
  for(let i=0;i<tete;i++){ if(idsAfter[i]!==idsBefore[i]) return false; }
  const a=idsBefore.filter(isLk), b=idsAfter.filter(isLk);
  return a.length===b.length&&a.every((id,i)=>id===b[i]);
}
function setupTlDD(){
  if(!CAN_EDIT) return;
  const container=document.getElementById("tl-blocks-container");
  if(!container) return;

  // dragstart / dragend : toujours sur les slots (nouveaux éléments après chaque render)
  document.querySelectorAll("#tl-blocks-container .slot[draggable='true']").forEach(el=>{
    el.addEventListener("dragstart",ev=>{
      if(ev.target&&ev.target.closest&&ev.target.closest(".slot-resize-handle")){ev.preventDefault();return;}
      hideTip();
      _tlDragEid=+el.dataset.eid;
      _tlBloc=selBlocPour(_tlDragEid);
      const set=new Set(_tlBloc);
      document.querySelectorAll("#tl-blocks-container .slot[data-eid]").forEach(s=>{
        if(set.has(+s.dataset.eid)) s.style.opacity="0.45";
      });
      ev.dataTransfer.effectAllowed="move";
      ev.dataTransfer.setData("text/plain",String(_tlDragEid));
      dragImageBloc(ev,_tlBloc.length);
    });
    el.addEventListener("dragend",()=>{
      document.querySelectorAll("#tl-blocks-container .slot[data-eid]").forEach(s=>{ s.style.opacity=""; });
      _tlDragEid=null;
      _tlBloc=null;
      document.querySelectorAll("#tl-blocks-container .slot.tl-drop-over").forEach(e=>e.classList.remove("tl-drop-over"));
    });
  });

  // dragover / drop : une seule fois par container (render() reset _tlDDContainerBound)
  if(_tlDDContainerBound) return;
  _tlDDContainerBound=true;

  container.addEventListener("dragover",ev=>{
    if(!_tlDragEid) return;
    ev.preventDefault();
    ev.dataTransfer.dropEffect="move";
    const target=ev.target.closest(".slot[data-eid]");
    document.querySelectorAll("#tl-blocks-container .slot.tl-drop-over").forEach(e=>e.classList.remove("tl-drop-over"));
    if(target && !(_tlBloc||[_tlDragEid]).includes(+target.dataset.eid)){
      target.classList.add("tl-drop-over");
    }
    // Stock matière : effet du déplacement annoncé avant de lâcher.
    if(target) psmApercuDrag(ev,target); else psmApercuMasquer();
  });
  container.addEventListener("dragleave",ev=>{
    if(!container.contains(ev.relatedTarget)){
      document.querySelectorAll("#tl-blocks-container .slot.tl-drop-over").forEach(e=>e.classList.remove("tl-drop-over"));
      psmApercuMasquer();
    }
  });
  container.addEventListener("drop",async ev=>{
    ev.preventDefault();
    document.querySelectorAll("#tl-blocks-container .slot.tl-drop-over").forEach(e=>e.classList.remove("tl-drop-over"));
    const target=ev.target.closest(".slot[data-eid]");
    const fromEid=_tlDragEid;
    const bloc=_tlBloc||[fromEid];
    _tlDragEid=null;
    _tlBloc=null;
    if(!target||!fromEid) return;
    const targetStat=(target.dataset&&target.dataset.statut)?String(target.dataset.statut):"";
    const eid=+target.dataset.eid;
    if(bloc.includes(eid)) return;
    const fromE=(S.entries||[]).find(x=>x.id===fromEid);
    if(fromE&&(fromE.statut==="en_cours"||fromE.statut==="termine")){
      showToast("Dossier en cours ou terminé — il garde sa place.","info");
      return;
    }
    const idsBefore=S.entries.map(e=>e.id);
    const fromIdx=idsBefore.indexOf(bloc[0]);
    const toIdx=idsBefore.indexOf(eid);
    if(fromIdx<0||toIdx<0) return;
    // Lâché sur un dossier en cours / terminé : « à produire juste après lui ».
    // Sinon, comme pour un dossier seul : après la cible si on descend, avant si on monte.
    const after=(targetStat && targetStat!=="attente") || fromIdx<toIdx;
    const ids=ordreAvecBloc(idsBefore, bloc, eid, after);
    if(!ids) return;
    if(!reorderKeepsLocked(idsBefore, ids)){
      showToast("Déplacement impossible — l'ordre des dossiers déjà produits changerait.","danger");
      await load();
      return;
    }
    try{
      await api(`/machines/${MID}/reorder`,{method:"POST",body:JSON.stringify({entry_ids:ids})});
      await load();
      showToast("Ordre enregistré.","success");
    }catch(e){
      showToast(apiErrorMessage(e,"Réordonnancement impossible."),"danger");
      await load();
    }
  });
}

// ── Repère « déstocké dans RVGI » ────────────────────────────────────────
//
// Décision d'Eugène du 10/09/2026 : le déstockage du planning et celui de
// MyStock sont DISJOINTS. Ce bouton reste le repère de la collègue qui
// déstocke dans l'ERP (point gris sur le créneau) ; il n'écrit aucun
// mouvement de stock. Le stock MySifa sort par MyStock › Déstockage.
async function toggleDestockage(entryId){
  if(!CAN_EDIT) return;
  try{
    const r=await api(`/machines/${MID}/entries/${entryId}/destockage`,{method:"PUT"});
    (S.timeline||[]).forEach(s=>{if((s.entry_id||0)===entryId) s.destockage_rvgi=r.destockage_rvgi;});
    const ent=(S.entries||[]).find(x=>x.id===entryId);
    if(ent) ent.destockage_rvgi=r.destockage_rvgi;
    renderTL();
    updateDestockBtn(entryId, r.destockage_rvgi);
  }catch(e){
    console.error("toggleDestockage",e);
    toast(apiErrorMessage(e, "Repère de déstockage non enregistré."));
  }
}

function toast(msg){
  try{ if(typeof showToast==="function"){ showToast(msg); return; } }catch(e){}
  console.log(msg);
}

function updateDestockBtn(entryId, val){
  const btn=document.getElementById("destock-btn-"+entryId);
  if(!btn) return;
  const done=val==="done";
  btn.style.borderColor=done?"#38bdf8":"#fb923c";
  btn.style.background=done?"rgba(56,189,248,.12)":"rgba(251,146,60,.10)";
  btn.style.color=done?"#38bdf8":"#fb923c";
  btn.title=done?DESTOCK_TITRE_FAIT:DESTOCK_TITRE_A_FAIRE;
  const ico=done?'<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>':'<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 7V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v2"/></svg>';
  btn.innerHTML=ico+'<span>'+(done?"Destocké":"À destocker")+'</span>';
}
const DESTOCK_TITRE_FAIT="Déstocké dans RVGI — cliquer pour retirer le repère (ne touche pas au stock MySifa)";
const DESTOCK_TITRE_A_FAIRE="Marquer comme déstocké dans RVGI — repère visuel, ne touche pas au stock MySifa";

async function resetSaisieFromModal(entryId){
  if(!IS_DIR_OR_SUPER) return;
  if(!confirm("Remettre ce dossier en attente et effacer le statut de saisie réelle ?")) return;
  try{
    await api(`/machines/${MID}/entries/${entryId}/reset-saisie`,{method:"POST"});
    closeM();load();
  }catch(e){
    let msg="Erreur lors du reset.";
    try{const j=await e.json();if(j&&j.detail)msg=typeof j.detail==="string"?j.detail:JSON.stringify(j.detail);}catch(x){}
    alert(msg);
  }
}

function buildLegend(sl, m1, nw){
  const lgEl=document.getElementById("tl-legend");
  if(!lgEl) return;
  // Fenêtre de temps affichée
  const viewStart=m1, viewEnd=addD(m1, nw*7);
  // Slots visibles dans la fenêtre (en dédupliquant par entry_id)
  const seen=new Set();
  const visible=[];
  (sl||[]).forEach(s=>{
    const ss=new Date(s.start), se=new Date(s.end);
    if(ss<viewEnd && se>viewStart && !seen.has(s.entry_id)){
      seen.add(s.entry_id);
      visible.push(s);
    }
  });
  if(!visible.length){ lgEl.innerHTML=""; return; }
  lgEl.innerHTML=visible.map(s=>{
    const co=couleurDossier(s,0);
    const lb=escAttr(s.client||s.numero_of||s.reference||"—");
    return`<div class="lg-i">
      <div class="lg-d" style="background:${co}" title="Changer la couleur"
        onclick="openColorPicker(${s.entry_id},this);event.stopPropagation()"></div>
      <span>${lb}</span>
    </div>`;
  }).join("");
}

function autoScrollDossiersIfNeeded(){
  try{
    if(_suppressAutoScroll) return;
    const ent = S.entries || [];
    if(!ent.length) return;
    const main = document.querySelector(".main");
    const tbody = document.getElementById("tbody");
    if(!main || !tbody) return;

    // ── Clé basée uniquement sur le dossier en_cours ──────────────────────
    // On ne veut PAS re-scroller après un simple reorder ou edit — seulement
    // quand le dossier actif change (ou au premier chargement de cette machine).
    const enCoursId = (ent.find(e=>e.statut==="en_cours")||{}).id ?? "none";
    const key = `${MID}|${enCoursId}`;
    if(_autoScrollKey === key) return;
    _autoScrollKey = key;

    // Attendre que le DOM soit réellement peint (desktop/mobile).
    const scrollIt = ()=>{
      const row = tbody.querySelector('[data-scroll-anchor="1"]') || tbody.querySelector(`.tr[data-idx="${S._scrollAnchorIdx}"]`);
      if(!row) return;
      // Important: on NE scroll PAS la page (.main). On scroll uniquement la zone #tbody.
      try{ main.scrollTop = 0; }catch(e){}
      try{
        const tb = tbody.getBoundingClientRect();
        const rb = row.getBoundingClientRect();
        const targetTop = (rb.top - tb.top) + tbody.scrollTop;
        tbody.scrollTop = Math.max(0, targetTop - 2);
      }catch(e){}
    };
    requestAnimationFrame(()=>requestAnimationFrame(scrollIt));
  }catch(e){}
}

function setSidebarOpen(open){
  document.body.classList.toggle("sb-open", !!open);
}
function toggleSidebar(){
  setSidebarOpen(!document.body.classList.contains("sb-open"));
}
try{
  const ov=document.getElementById("sb-ov");
  if(ov) ov.addEventListener("click",()=>setSidebarOpen(false));
}catch(e){}

/** Modèle semaine timeline (heures ouvrées cumulées + gp) — partagé par mkTL et le déplacement des terminés. */
function computeTlWeekModel(mon){
  const we=addD(mon,7),HF=.42,days=[];
  for(let i=0;i<7;i++){
    const d=addD(mon,i),di=d.getDay();
    if(di===0)continue;
    const ds=ymd(d);
    const isSat=di===6;
    const off=isPlanningDayOff(di,ds);
    const w=getWhForDate(di,d,ds);
    if(!w)continue;
    const dayT=off?0:(w.e-w.s);
    const hourLbl=off?"—":fmtWindow(w.s,w.e);
    const nonTravail=off;
    days.push({date:d,di,ds,s:w.s,e:w.e,tWork:dayT,flex:off?HF:dayT,off,hourLbl,nonTravail,isSat});
  }
  if(!days.length) return{err:"nodays"};
  const tot=days.reduce((s,d)=>s+d.tWork,0);
  if(tot<=0) return{err:"notot"};
  let c=0;
  const cols=days.filter(d=>d.tWork>0).map(d=>{const cs=c;c+=d.tWork;return{...d,cs,ce:c}});
  const wkStart=new Date(mon);wkStart.setHours(0,0,0,0);
  function gp(dt){
    let acc=0,t=dt.getTime();
    if(t<wkStart.getTime())return 0;
    for(const col of cols){
      const sod=new Date(col.date);sod.setHours(0,0,0,0);
      const dStart=new Date(sod.getTime()+col.s*36e5);
      const dEnd=new Date(sod.getTime()+col.e*36e5);
      if(t>=dEnd.getTime()){acc+=col.tWork;continue;}
      if(t<dStart.getTime())return acc;
      const h=(dt-sod)/36e5;
      const hh=Math.max(col.s,Math.min(col.e,h));
      return acc+(hh-col.s);
    }
    return Math.min(acc,tot);
  }
  return{err:null,we,days,tot,cols,wkStart,gp};
}

/** h = heures ouvrées cumulées depuis le lundi 0h de la semaine [0,tot[ → Date locale */
function invCumulativeWorkH(h,cols,tot){
  const H=Math.max(0,Math.min(Number(h)||0,tot-1e-9));
  for(let i=0;i<cols.length;i++){
    const col=cols[i];
    if(H<col.cs-1e-9) continue;
    if(H>col.ce+1e-9) continue;
    const into=Math.max(0,Math.min(H-col.cs,col.tWork-1e-9));
    const sod=new Date(col.date);sod.setHours(0,0,0,0);
    const hourDec=col.s+into;
    return new Date(sod.getTime()+hourDec*36e5);
  }
  const last=cols[cols.length-1];
  const sod=new Date(last.date);sod.setHours(0,0,0,0);
  return new Date(sod.getTime()+last.e*36e5);
}

function mkTL(mon,slots){
  const wm=computeTlWeekModel(mon);
  if(wm.err==="nodays")return'<div style="color:var(--dim);padding:8px;font-size:13px">Aucun jour ouvré</div>';
  if(wm.err==="notot")return'<div style="color:var(--muted);padding:8px;font-size:13px">Aucun créneau calculable (semaine entièrement non travaillée ou fermée).</div>';
  const{we,days,tot,cols,wkStart,gp}=wm;
  const now=new Date(),ts=now.toDateString();
  const ws=slots.filter(s=>{const ss=new Date(s.start),se=new Date(s.end);return ss<we&&se>mon});

  let h=`<div class="tl-wrap" data-mon="${mon.getTime()}"><div class="dh">`;
  days.filter(d=>!d.off).forEach(d=>{
    const td=d.date.toDateString()===ts,sa=d.di===6;
    const dayCmt=((S.dayComments||{})[d.ds]||"").trim();
    const hasDayCmt=!!dayCmt;
    h+=`<div class="dh-cell ${td?"today":""} ${sa?"sat":""}${hasDayCmt?" has-cmt":""}" style="flex:${d.tWork}">
      <div style="display:flex;flex-direction:column;align-items:center;gap:2px">
        <div class="dh-date-lbl" style="cursor:pointer" onclick="openDayCommentModal('${d.ds}',${d.di})" title="Commentaire jour">${DN[d.di]} ${fd(d.date)}</div>
        <div style="display:flex;align-items:center;gap:4px;justify-content:center">
          ${CAN_EDIT?`<button type="button" class="dh-hours-btn" onclick="event.stopPropagation();openHorairesModal('${d.ds}',${d.di})">${escAttr(d.hourLbl)}</button>`:`<small>${escAttr(d.hourLbl)}</small>`}
          <button type="button" class="cmt-btn${hasDayCmt?" has-cmt":""}" onclick="event.stopPropagation();openDayCommentModal('${d.ds}',${d.di})" title="${hasDayCmt?"Modifier le commentaire":"Commentaire jour"}">${icon("message-square",11)}</button>
        </div>
        ${dayCmt?`<div class="cal-cmt-text day-cmt-text">${escHtml(dayCmt)}</div>`:""}
      </div>
    </div>`;;
  });
  h+=`</div><div class="tl-bar">`;
  cols.forEach((col,i)=>{
    const l=(col.cs/tot)*100, w=((col.ce-col.cs)/tot)*100;
    h+=`<div class="d-bg ${(i%2)===0?'a0':'a1'}" style="left:${l}%;width:${w}%"></div>`;
  });
  cols.slice(1).forEach(col=>{h+=`<div class="d-sep" style="left:${(col.cs/tot)*100}%"></div>`;});

  const tlQ=(S.tlSearchQuery||"").toLowerCase().trim();
  /** Dossier sur >=2 semaines calendaires : ne pas afficher un segment dont la duree ouvree visible sur cette semaine est < 0,5 h. */
  const TL_MIN_VISIBLE_H_WHEN_SPLIT = 0.5;
  ws.forEach((s,idx)=>{
    const ss=new Date(s.start),se=new Date(s.end);
    const cs=ss<mon?mon:ss,ce=se>we?we:se;
    let sp=gp(cs),ep=gp(ce);
    if(ep<sp){ const t=sp;sp=ep;ep=t; }
    const visibleWorkH = ep - sp;
    const spansMultipleWeeks = getMon(ss).getTime() !== getMon(se).getTime();
    // IMPORTANT: un dossier "terminé" peut légitimement chevaucher 2 semaines.
    // On n'applique pas le seuil de masquage sur les terminés (affichage uniquement).
    if(spansMultipleWeeks && (s.statut!=="termine") && visibleWorkH < TL_MIN_VISIBLE_H_WHEN_SPLIT) return;
    const l=(sp/tot)*100,w=Math.max(.5,((ep-sp)/tot)*100);
    const co=couleurDossier(s,idx+1);
    _SLOTS_PAR_ID[s.entry_id||idx]=s;
    const fm=s.format_l&&s.format_h?`${s.format_l} × ${s.format_h} mm`:"";
    const lz=s.laize?`${s.laize} mm`:"";
    // Ligne 2 : format + laize (vue prod)
    const line2Txt=[fm,lz].filter(Boolean).join(" | ");
    // Ligne 3 : date livraison + commentaire (vue prod)
    const dateLiv=s.date_livraison?`à livrer pour ${s.date_livraison}`:"";
    const com=s.commentaire?String(s.commentaire).trim():"";
    const line3Parts=[dateLiv,com].filter(Boolean);
    const line3Txt=line3Parts.join(" | ");
    const exig=s.exigences_production?String(s.exigences_production).trim():"";
    const subTxt=line2Txt; // pour compatibilité tooltip
    const fmTip=fm||"—";
    const st=s.statut==="en_cours"?"En cours":s.statut==="termine"?"Terminé":"En attente";
    const cli=(s.client||"").trim()||(s.numero_of||s.reference||"—");
    const qteEtiq=(s.has_of&&s.qte_etiquettes!=null&&s.qte_etiquettes!==0)?s.qte_etiquettes:null;
    const meta=[s.numero_of||s.reference,s.ref_produit,s.description].filter(Boolean).join(" | ");
    const noOf=(s.numero_of||s.reference||"").trim().toLowerCase();
    const activeNo=S.activeDossier?(S.activeDossier.no_dossier||"").trim().toLowerCase():"";
    const isActive=!!(activeNo&&noOf&&activeNo===noOf);
    // Search match
    let matchCls="";
    if(tlQ){
      const fields=[cli,s.numero_of||"",s.reference||"",s.ref_produit||"",s.description||"",fm,lz,s.laize?String(s.laize):"",exig,com].map(f=>f.toLowerCase());
      matchCls=fields.some(f=>f.includes(tlQ))?"tl-match":"tl-no-match";
    }
    // Zébré « à placer / non validé » : levé seulement si placé (a_placer=0) ET validé (valide=1)
    const aplacerCls=(Number(s.a_placer||0)===0&&Number(s.valide||0)===1)?"":"slot-aplacer";
    const reelTermineCls=(hasSaisieReelle() && (s.statut_reel==="reellement_termine") && s.statut!=="en_cours")||s.statut==="termine"?"slot-reel-termine":"";
    const destock=s.destockage_rvgi==="done";
    const reelForDrag=hasSaisieReelle() ? ((s.statut_reel||"reellement_en_attente")==="reellement_en_attente") : true;
    const canDragSlot=CAN_EDIT&&s.statut!=="en_cours"&&s.statut!=="termine"&&reelForDrag;
    const canResizeSlot=CAN_EDIT&&s.statut!=="termine"&&(s.statut==="en_cours"||(s.statut==="attente"&&reelForDrag));
    const termineSlideCls=(CAN_EDIT&&s.statut==="termine")?"slot-termine-movable":"";
    const annuleSlot=isAnnuleEntry(s);
    const annuleCls=isRelanceAnnulation(s)?"slot-annule":"";
    // Anneau vert animé sur les dossiers certifiés. Rendu par un ::after et
    // non par `border` / `box-shadow` : ces deux propriétés sont posées en
    // style INLINE sur le slot (couleur du dossier, pulsation du dossier
    // actif), et un style inline gagne toujours contre une classe — l'anneau
    // aurait simplement disparu sur le dossier en cours.
    const fscCls=(s.fsc_requis===1||s.fsc_requis===true)?"slot-fsc":"";
    const resizeHint="Bord droit : ajuster la durée. Reste du créneau : réordonner (si disponible).";
    const resizeHandle=canResizeSlot?`<div class="slot-resize-handle" data-eid="${s.entry_id||idx}" data-resize="1" title="${escAttr(resizeHint)}"></div>`:"";
    const termineTitle=termineSlideCls?"Dossier terminé — glisser pour décaler le créneau sur la ligne de temps":"";
    const sr = hasSaisieReelle() ? (s.statut_reel||"reellement_en_attente") : "reellement_en_attente";
    const durAff = (s.statut==="termine") ? (workHoursBetween(ss,se) ?? s.duree_heures) : s.duree_heures;

    // ── Vue Expédition : luminosité palettes + infos expé ─────────────
    const isExpeVue = S.planningVue==="expe" || S.planningVue==="prod_expe";
    const nbPalettes = (s.nb_palettes!=null && s.nb_palettes!==undefined) ? s.nb_palettes : null;
    let expeBrightnessStyle="";
    if(isExpeVue && nbPalettes!==null){
      expeBrightnessStyle = nbPalettes>=6 ? "" : "filter:brightness(0.4);";
    }
    // Repiquage : une production « pour repiquage », ou un repiquage et sa
    // production d'origine (repiquage_source, choisie dans le formulaire).
    const repTxt=s.repiquage_source
      ? "Repique "+(s.repiquage_source.reference||"")+(s.repiquage_source.machine?" ("+s.repiquage_source.machine+")":"")
      : (s.pour_repiquage
        ? "Pour repiquage"+((s.repiquages||[]).length?" · "+s.repiquages.map(x=>(x.reference||"")+" "+({attente:"à faire",en_cours:"en cours",termine:"fait"}[x.statut]||"")).join(", "):" · repiquage à planifier")
        : "");
    // Date de livraison imposée — la date passe en rouge dans le slot et le tooltip
    const dlImp=!!s.date_livraison_imposee;
    const dlRed=dlImp?"color:var(--danger);font-weight:700":"";
    // Lignes en vue expé : line2 = date livraison + département, line3 = RDV si coché
    let line2SlotHtml="", line3SlotHtml="";
    if(isExpeVue){
      const dlPart=s.date_livraison?`<span style="${dlRed}">${escHtml(s.date_livraison)}</span>`:"";
      const deptPart=s.departement_livraison?escHtml(s.departement_livraison):"";
      const parts=[dlPart,deptPart].filter(Boolean);
      line2SlotHtml=parts.length?parts.join(" · "):"";
      line3SlotHtml=s.prise_rdv?"RDV à prendre":"";
    } else {
      line2SlotHtml=line2Txt?escHtml(line2Txt):"";
      const dateLivHtml=s.date_livraison?`<span style="${dlRed}">${escHtml("à livrer pour "+s.date_livraison)}</span>`:"";
      const comHtml=com?escHtml(com):"";
      const repHtml=repTxt?`<span style="color:var(--accent);font-weight:700">${escHtml(repTxt)}</span>`:"";
      const l3parts=[repHtml,dateLivHtml,comHtml].filter(Boolean);
      line3SlotHtml=l3parts.length?l3parts.join(" | "):"";
    }

    h+=`<div class="slot ${matchCls} ${aplacerCls} ${reelTermineCls} ${termineSlideCls} ${annuleCls} ${fscCls}" data-eid="${s.entry_id||idx}" data-statut="${escAttr(s.statut||"attente")}" data-statut-reel="${escAttr(sr)}" ${canDragSlot?'draggable="true"':''} style="left:${l}%;width:${w}%;background:${co};box-shadow:0 2px 8px ${co}55;${expeBrightnessStyle}${isActive?"border:2px solid var(--accent);animation:activePulse 2.2s ease-in-out infinite;":"border:1.5px solid rgba(148,163,184,.35);"}"
      onmouseenter="showTip(event,this)" onmousemove="moveTip(event)" onmouseleave="hideTip()"
      ondblclick="hideTip();openEdit(${s.entry_id||idx});event.stopPropagation()"
      data-livraison="${escAttr(fmtLivraisonLong(s.date_livraison||""))}" data-ref="${escAttr(cli)}" data-lbl="${escAttr(meta)}" data-rfp="${escAttr(s.ref_produit||"")}" data-fmt="${escAttr(fmTip)}" data-dur="${escAttr(fmtDur(durAff))}" data-exigences="${escAttr(exig)}" data-qte-etiq="${escAttr(qteEtiq!=null?fmtQty(qteEtiq):"")}" data-nb-palettes="${escAttr(nbPalettes!=null?String(nbPalettes):"")}"`+
      ` data-rep="${escAttr(repTxt)}" data-prise-rdv="${s.prise_rdv?'1':'0'}" data-dept="${escAttr(s.departement_livraison||"")}" data-dl-imp="${dlImp?'1':'0'}" data-support="${escAttr(s.ft_support||"")}" data-adhesif="${escAttr(s.ft_adhesif||"")}" data-palette-type="${escAttr(s.ft_palette_type||"")}" data-mandrin="${escAttr(s.ft_mandrin_dia||"")}" data-cond="${escAttr(s.ft_conditionnement_phrase||"")}" data-laize="${escAttr(s.laize?String(s.laize)+' mm':"")}"`+
      ` data-tr="${s.transport?'1':'0'}" data-tr-transp="${escAttr((s.transport&&s.transport.transporteur)||"")}" data-tr-date="${escAttr((s.transport&&s.transport.date_enlevement)||"")}" data-tr-pal="${escAttr(s.transport&&s.transport.palettes!=null?String(s.transport.palettes):"")}" data-tr-limite="${escAttr((s.transport&&s.transport.limite)||"")}" data-tr-tension="${escAttr((s.transport&&s.transport.tension)||"")}" data-tr-marge="${escAttr(s.transport&&s.transport.marge_heures?String(s.transport.marge_heures):"")}" data-tr-nb="${escAttr(String((s.transport&&s.transport.departs&&s.transport.departs.length)||0))}"`+
      ` data-annule="${annuleSlot?'1':'0'}" data-annule-motif="${escAttr(s.annule_motif||"")}" data-annule-par="${escAttr(s.annule_par||"")}" data-annule-count="${escAttr(String(s.annule_count||0))}"`+
      ` data-planned-start="${escAttr(String(s.start||""))}" data-planned-end="${escAttr(String(s.end||""))}"
      data-deb="${escAttr(fdt(ss))}" data-fin="${escAttr(fdt(se))}" data-st="${escAttr(st)}" data-co="${escAttr(co)}"${termineTitle?` title="${escAttr(termineTitle)}"`:""}>
      ${destock?`<div style="position:absolute;top:4px;right:4px;width:10px;height:10px;border-radius:50%;background:rgba(71,85,105,.9);pointer-events:none;z-index:5;flex-shrink:0"></div>`:""}
      ${resizeHandle}
      ${psmSlotHtml(s)}${pcoSlotHtml(s)}
      ${w>5?`<div class="slot-inner"><span class="line1">${escAttr(cli)}${fscBadgeHtml(s)}${psBadgeHtml(s)}${transportBadgeHtml(s)}${gelBadgeHtml(s)}${concBadgeHtml(s)}${alerteBadgeHtml(s)}${annuleBadgeHtml(s)}</span>${line2SlotHtml?`<span class="line2">${line2SlotHtml}</span>`:""}${line3SlotHtml?`<span class="line3">${line3SlotHtml}</span>`:""}${(()=>{const _isExpe=(S.planningVue==="expe"||S.planningVue==="prod_expe");if(_isExpe){return qteEtiq==null?`<span class="line-no-of">pas d'OF lié</span>`:"";}return exig?`<span class="line-exig" title="${escAttr(exig)}">${escAttr(exig)}</span>`:"";})()}${relanceAnnulationHtml(s)}</div>`:w>1.8?`<div style="overflow:hidden;height:100%;display:flex;align-items:center;justify-content:center"><div class="slot-vert-txt" style="writing-mode:vertical-rl;text-orientation:mixed;transform:rotate(180deg)">${escAttr((cli.slice(0,6)+(cli.length>6?".":"")).toUpperCase())}</div></div>`:""}</div>`;
  });

  const np=gp(now);
  if(np>0&&np<tot){
    let state="En pause";
    try{
      for(const col of cols){
        const sod=new Date(col.date);sod.setHours(0,0,0,0);
        const dStart=new Date(sod.getTime()+col.s*36e5);
        const dEnd=new Date(sod.getTime()+col.e*36e5);
        if(now>=dStart && now<=dEnd){ state="En prod"; break; }
      }
    }catch(e){}
    const tLabel=`${pad(now.getHours())}:${pad(now.getMinutes())}`;
    h+=`<div class="now-l" style="left:${(np/tot)*100}%"
      onmouseenter="showNowTip(event,this)" onmousemove="moveNowTip(event)" onmouseleave="hideNowTip()"
      data-time="${tLabel}" data-state="${state}"><div class="now-d"></div></div>`;
  }
  h+=`</div></div>`;return h;
}

function mkRow(e,i,slots){
  const fm=e.format_l&&e.format_h?`${e.format_l}×${e.format_h}`:"—";
  const sc=e.statut==="en_cours"?"run":e.statut==="termine"?"ter":"att";
  const sl={run:"En cours",ter:"Terminé",att:"En attente"}[sc];
  const isLocked=(e.statut==="en_cours"||e.statut==="termine");
  const isAnchor = (S._scrollAnchorIdx!=null) && (i===S._scrollAnchorIdx);
  const co=couleurDossier(e,i+1);
  const cli=(e.client||"").trim()||"—";
  const of=escAttr(e.numero_of||e.reference||"—");
  const rfp=escAttr(e.ref_produit||"")||"—";
  const lz=e.laize!=null&&e.laize!==""?escAttr(String(e.laize)):"—";
  const reelAvance=hasSaisieReelle() && (e.statut_reel==="reellement_en_saisie"||e.statut_reel==="reellement_termine");
  const statutLockedForReel=reelAvance && !IS_DIR_OR_SUPER;
  const showStatutSelect=CAN_EDIT&&!statutLockedForReel&&((!isLocked)||IS_DIR_OR_SUPER);
  const statutCell=!showStatutSelect
    ? `<span class="st ${sc}">${sc==="run"?'<span style="width:6px;height:6px;border-radius:50%;background:var(--green);animation:pulse 2s infinite;display:inline-block"></span>':""}${sl} 🔒</span>`
    : `<select class="statut-select" data-eid="${e.id}" data-current="${escAttr(e.statut||"attente")}">
         <option value="attente" ${e.statut==="attente"?"selected":""}>Attente</option>
         <option value="en_cours" ${e.statut==="en_cours"?"selected":""}>En cours</option>
         <option value="termine" ${e.statut==="termine"?"selected":""}>Terminé</option>
       </select>`;
  const com=escAttr(e.commentaire||"");
  const aplacerRowCls=(Number(e.a_placer||0)===0&&Number(e.valide||0)===1)?"":"tr-aplacer";
  const reelTermineRowCls=(hasSaisieReelle() && e.statut_reel==="reellement_termine")?"tr-reel-termine":"";
  const reelBadge=(()=>{
    if(!hasSaisieReelle()) return "";
    const r=e.statut_reel||"reellement_en_attente";
    if(r==="reellement_termine") return`<span style="font-size:9px;padding:2px 6px;border-radius:4px;background:rgba(148,163,184,.15);color:var(--muted);font-weight:600;letter-spacing:.5px;white-space:nowrap">✓ saisie terminé</span>`;
    if(r==="reellement_en_saisie") return`<span style="font-size:9px;padding:2px 6px;border-radius:4px;background:rgba(52,211,153,.12);color:var(--success);font-weight:600;letter-spacing:.5px;white-space:nowrap">⚙ en saisie</span>`;
    return"";
  })();
  return`<div class="tr ${aplacerRowCls} ${reelTermineRowCls} ${isRelanceAnnulation(e)?"tr-relance-annul":""}" draggable="true" data-eid="${e.id}" data-idx="${i}" ${isAnchor?'data-scroll-anchor="1"':''}
    data-statut="${escAttr(e.statut||'attente')}"
    style="animation:slideIn .3s ease ${i*.03}s both;${i===0?`border-left:3px solid ${co}`:"border-left:3px solid transparent"};${isLocked?"cursor:not-allowed;opacity:.9":""}">
    <span class="dh-handle">⠿</span>
    <div><div class="cd" style="background:${co}"></div></div>
    <span class="lbl-main">${escAttr(cli)}${fscBadgeHtml(e)}${psBadgeHtml(e)}${alerteBadgeHtml(e)}${annuleBadgeHtml(e)}${isRelanceAnnulation(e)?`<br>${relanceAnnulationHtml(e,"tr-relance")}`:""}${reelBadge?`<br><span style="display:inline-block;margin-top:2px">${reelBadge}</span>`:""}</span>
    <span class="cell-mini">${escAttr(fm)}${fm!=="—"?" mm":""}</span>
    <span class="cell-mini">${of}</span>
    <span class="cell-mini">${rfp}</span>
    <span class="cell-mini">${lz}</span>
    <span class="cell-mini">${escAttr(fmtDl(e.date_livraison||""))}</span>
    <span class="cell-mini" style="font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${com}">${com}</span>
    <span class="cell-mini">${fmtDur((e.statut==="termine" && e.planned_start && e.planned_end)?(workHoursBetween(new Date(e.planned_start), new Date(e.planned_end)) ?? e.duree_heures):e.duree_heures)}</span>
    ${statutCell}
    <div class="acts">
      ${CAN_EDIT?(()=>{
        const BAN=icon('ban',14);
        const blkSwitch=isLocked;
        const blkUp=isLocked||attenteVoisine(i,-1)<0;
        const blkDown=isLocked||attenteVoisine(i,+1)<0;
        const blkTete=isLocked||estEnTete(i);
        const blkSplit=isLocked;
        // Insertion refusée seulement au milieu des dossiers déjà produits.
        const blkInsert=i<longueurTete()-1;
        const blkDel=e.statut==="termine";
        return`
      <button type="button" class="ab" onclick="openEdit(${e.id})" title="Modifier">${icon('edit',14)}</button>
      <button type="button" class="ab" onclick="duplicateEntry(${e.id})" title="Dupliquer">${icon('copy',14)}</button>
      <button type="button" class="ab${blkSwitch?" disabled-btn":""}" ${blkSwitch?`disabled title="Non disponible — dossier verrouillé"`:`onclick="openSwitchMachine(${e.id})" title="Changer de machine"`}>${blkSwitch?BAN:icon('repeat',14)}</button>
      <button type="button" class="ab${blkTete?" disabled-btn":""}" ${blkTete?`disabled title="${isLocked?"Non disponible — dossier verrouillé":"Déjà le prochain dossier à produire"}"`:`onclick="passerEnTete(${e.id})" title="Passer en tête — prochain dossier à produire"`}>${blkTete?BAN:icon('chevrons-up',14)}</button>
      <button type="button" class="ab mov${blkUp?" disabled-btn":""}" ${blkUp?`disabled title="Non disponible"`:`onclick="moveEntry(${e.id},-1)" title="Monter"`}>${blkUp?BAN:icon('arrow-up',14)}</button>
      <button type="button" class="ab mov${blkDown?" disabled-btn":""}" ${blkDown?`disabled title="Non disponible"`:`onclick="moveEntry(${e.id},+1)" title="Descendre"`}>${blkDown?BAN:icon('arrow-down',14)}</button>
      <button type="button" class="ab${blkSplit?" disabled-btn":""}" ${blkSplit?`disabled title="Non disponible — dossier verrouillé"`:`onclick="splitEntry(${e.id})" title="Diviser en 2"`}>${blkSplit?BAN:icon('scissors',14)}</button>
      <button type="button" class="ab${blkInsert?" disabled-btn":""}" ${blkInsert?`disabled title="Non disponible"`:`onclick="openInsert(${e.id})" title="Insérer après"`}>${blkInsert?BAN:icon('corner-down-right',14)}</button>
      ${e.statut==="termine"
        ?`<button type="button" class="ab" disabled title="Non disponible — dossier terminé">${BAN}</button>`
        :e.statut==="en_cours"
          ?`<button type="button" class="ab del" onclick="if(confirm('Supprimer ce dossier en cours ? Le suivant passera automatiquement en cours.'))delEntry(${e.id})" title="Supprimer (en cours)">${icon('trash-2',14)}</button>`
          :`<button type="button" class="ab del" onclick="supprimerDepuisLigne(${e.id})" title="Supprimer">${icon('trash-2',14)}</button>`
      }`;
      })():""}
    </div></div>`;
}

async function moveEntry(entryId,delta){
  if(!CAN_EDIT) return;
  const bloc=selBlocAction(entryId);
  if(bloc) return moveBloc(bloc,delta);
  const idx = S.entries.findIndex(e=>e.id===entryId);
  if(idx<0) return;
  const cur = S.entries[idx];
  if(!cur || cur.statut==="en_cours" || cur.statut==="termine") return;
  // La liste affiche les dossiers en attente à la suite : monter / descendre,
  // c'est échanger avec le dossier EN ATTENTE voisin, en passant par-dessus les
  // terminés restés en bas de liste et le dossier en cours. Jusqu'au 11/09/2026
  // la flèche s'arrêtait net sur eux, sans rien dire.
  const ni = attenteVoisine(idx, delta);
  if(ni<0){ showToast(delta<0?"Déjà le prochain dossier à produire.":"Déjà le dernier dossier en attente.","info"); return; }

  const ids=S.entries.map(e=>e.id);
  const [m]=ids.splice(idx,1);
  ids.splice(ni,0,m);
  if(!reorderKeepsLocked(S.entries.map(e=>e.id), ids)){
    showToast("Déplacement impossible — l'ordre des dossiers déjà produits changerait.","danger");
    return;
  }
  const savedScroll = document.querySelector(".main")?.scrollTop ?? 0;
  const savedTbodyScroll = document.getElementById("tbody")?.scrollTop ?? 0;
  _suppressAutoScroll = true;
  try{
    await api(`/machines/${MID}/reorder`,{method:"POST",body:JSON.stringify({entry_ids:ids})});
    await load();
    showToast("Ordre enregistré.","success");
  }catch(e){
    showToast(apiErrorMessage(e,"Réordonnancement impossible."),"danger");
    await load();
  }finally{
    _suppressAutoScroll = false;
    requestAnimationFrame(()=>requestAnimationFrame(()=>{
      const main=document.querySelector(".main");
      if(main) main.scrollTop=savedScroll;
      const tbody=document.getElementById("tbody");
      if(tbody&&savedTbodyScroll>0) tbody.scrollTop=savedTbodyScroll;
    }));
  }
}

// ── Place d'un dossier dans la file ──────────────────────────────────────
// S.entries est dans l'ordre des positions ; l'écran, lui, montre l'en-cours
// puis les dossiers en attente à la suite. Ces trois aides font le pont.
function estVerrouille(e){ return !!e&&(e.statut==="en_cours"||e.statut==="termine"); }
function longueurTete(){
  const l=S.entries||[]; let n=0;
  while(n<l.length&&estVerrouille(l[n])) n++;
  return n;
}
function attenteVoisine(i,delta){
  const l=S.entries||[];
  for(let j=i+delta;j>=0&&j<l.length;j+=delta){ if(!estVerrouille(l[j])) return j; }
  return -1;
}
function estEnTete(i){
  const l=S.entries||[];
  const e=l[i];
  return !!e&&!estVerrouille(e)&&attenteVoisine(i,-1)<0&&Number(e.a_placer||0)===0;
}
async function passerEnTete(entryId){
  if(!CAN_EDIT) return;
  const bloc=selBlocAction(entryId);
  if(bloc) return blocEnTete(bloc);
  const savedTbodyScroll=document.getElementById("tbody")?.scrollTop??0;
  _suppressAutoScroll=true;
  try{
    await api(`/machines/${MID}/entries/${entryId}/deplacer`,{method:"POST",body:JSON.stringify({en_tete:true})});
    await load();
    showToast("Dossier passé en tête.","success");
  }catch(e){
    showToast(apiErrorMessage(e,"Déplacement impossible."),"danger");
    await load();
  }finally{
    _suppressAutoScroll=false;
    requestAnimationFrame(()=>{
      const tbody=document.getElementById("tbody");
      if(tbody&&savedTbodyScroll>0) tbody.scrollTop=savedTbodyScroll;
    });
  }
}

// Diamètre du mandrin, extrait du libellé de la fiche technique.
// « Tube 1500x76 » décrit un tube de 1 500 mm de long en diamètre 76 : sur un
// slot, seul le diamètre parle à l'opérateur, la longueur du tube appartient à
// la fiche matière. Libellé brut conservé si aucun nombre n'est lisible.
function mandrinDiaTxt(raw){
  const s=String(raw||"").trim();
  if(!s) return "";
  const sep=s.match(/[x×*]\s*(\d+(?:[.,]\d+)?)/i);
  const n=sep?sep[1]:((s.match(/\d+(?:[.,]\d+)?/g)||[]).pop());
  if(!n) return s;
  return String(n).replace(",",".")+" mm";
}

/* ── Les quatre sections d'un dossier (16/10/2026) ──────────────────
   Infos générales, techniques (fiche technique), de production (OF) et
   devis. Construites UNE fois ici, et rendues de deux façons : l'infobulle
   de la frise sur ordinateur, le panneau du bas sur téléphone, où le survol
   n'existe pas. Chaque section donne aussi un résumé d'une ligne : c'est ce
   que le téléphone montre tant que la section est repliée. */
let _SLOTS_PAR_ID={};
let _DEVIS_PAR_ENTREE=null, _devisLuA=0;

/* Les devis rattachés, pour toute la machine en une requête. Réservé à qui
   a accès à la Rentabilité : sur un 403, la section Devis n'existe pas. */
async function chargerDevisPlanning(force){
  if(!(ME&&isAdmin(ME))) return;
  if(!force && _DEVIS_PAR_ENTREE && Date.now()-_devisLuA<60000) return;
  try{
    const l=await apiAbs('/api/rentabilite/links');
    const m={};
    (l||[]).forEach(x=>{ m[Number(x.planning_entry_id)]=x; });
    _DEVIS_PAR_ENTREE=m; _devisLuA=Date.now();
  }catch(_){ /* pas d'accès : pas de section Devis */ }
}

function infosDossierSections(s){
  const L=(k,v,cls)=>({k,v:String(v),cls:cls||""});
  // Techniques : la fiche technique.
  const tech=[];
  if(s.laize) tech.push(L("Laize",s.laize+" mm"));
  if(s.ft_support) tech.push(L("Frontal",s.ft_support));
  // OF et fiche en désaccord (app/services/of_fiche_accord.py) : la valeur
  // affichée est celle du document le plus récent, et on le dit.
  const ec=s.fiche_ecart;
  if(ec&&ec.champs&&ec.champs.length){
    tech.push(L(ec.autre_produit?"Fiche douteuse":"Écart OF / fiche",
      ec.champs.join(", ").toLowerCase()+(ec.source==="of"?" · OF retenu":" · fiche retenue, vérifier l'OF"),"alerte"));
  }
  if(s.ft_adhesif) tech.push(L("Adhésif",s.ft_adhesif));
  if(s.ft_nb_couleurs) tech.push(L("Couleurs",s.ft_nb_couleurs));
  const man=mandrinDiaTxt(s.ft_mandrin_dia);
  if(man) tech.push(L("Ø mandrin",man));
  if(s.ft_etiq_bobine) tech.push(L("Étiq. / bobine",fmtQty(s.ft_etiq_bobine)));
  if(s.ft_enroulement) tech.push(L("Enroulement",s.ft_enroulement));
  if(s.ft_palette_type) tech.push(L("Type palette",s.ft_palette_type));
  // Production : l'OF.
  const prod=[];
  if(s.of_numero) prod.push(L("N° OF",s.of_numero));
  if(s.qte_etiquettes) prod.push(L("Qté étiquettes",fmtQty(s.qte_etiquettes),"fort"));
  if(s.of_metrage) prod.push(L("Métrage",fmtQty(s.of_metrage)+" m"));
  if(s.of_bobines) prod.push(L("Bobines",fmtQty(s.of_bobines)));
  if(s.of_levees) prod.push(L("Levées",s.of_levees));
  if(s.of_outil) prod.push(L("Outil",s.of_outil));
  const cond=s.of_conditionnement||s.ft_conditionnement_phrase;
  if(cond) prod.push(L("Conditionnement",cond));
  // Devis : les deux chiffres qui se comparent à l'atelier.
  let devis=null;
  if(_DEVIS_PAR_ENTREE){
    const l=_DEVIS_PAR_ENTREE[Number(s.entry_id)];
    if(!l||!l.devis_id){
      devis={rows:[],etat:"rouge",vide:"Aucun devis lié",resume:"Aucun devis lié"};
    }else{
      const d=l.devis||{};
      const rows=[];
      if(d.vitesse) rows.push(L("Vitesse théorique",fmtQty(d.vitesse)+" m/mn","fort"));
      if(d.calage_mn) rows.push(L("Calage devisé",fmtDur(Number(d.calage_mn)/60)));
      const etat=(l.origine==="auto"&&!l.valide_at)?"orange":"vert";
      devis={rows,etat,client:d.client||"",
        vide:rows.length?"":"Vitesse et calage non lus dans le devis",
        resume:rows.map(r=>r.v).join(" · ")||"Devis lié"};
    }
  }
  // Livraison : ce que le dossier et ses départs MyExpé en disent.
  const liv=[];
  if(s.departement_livraison) liv.push(L("Département",s.departement_livraison));
  if(s.prise_rdv) liv.push(L("RDV client","À prendre","alerte"));
  if(s.nb_palettes!=null) liv.push(L("Palettes prévues",fmtQty(s.nb_palettes)));
  const deps=Array.isArray(s.livraison)?s.livraison:[];
  const jourCourt=iso=>{ if(!iso) return ""; const d=new Date(iso+"T12:00:00");
    return isNaN(d)?iso:d.toLocaleDateString("fr-FR",{weekday:"short",day:"2-digit",month:"2-digit"}); };
  const STATUT_DEPART={prevu:"Prévu",en_attente:"En attente",valide:"Validé"};
  const palTxt=p=>p!=null&&p!==""?fmtQty(p)+" pal.":"";
  if(deps.length===1){
    const dp=deps[0];
    liv.push(L("Enlèvement",dp.rdv_transporteur?"RDV pris par le transporteur":jourCourt(dp.date_enlevement)));
    if(dp.transporteur) liv.push(L("Transporteur",dp.transporteur));
    if(dp.cp) liv.push(L("Destination",dp.cp));
    if(dp.date_livraison&&dp.date_livraison!==String(s.date_livraison||"").slice(0,10)) liv.push(L("Livraison prévue",jourCourt(dp.date_livraison)));
    if(palTxt(dp.palettes)) liv.push(L("Palettes départ",palTxt(dp.palettes)));
    if(dp.no_bl) liv.push(L("N° BL",dp.no_bl));
    if(STATUT_DEPART[dp.statut]) liv.push(L("Départ",STATUT_DEPART[dp.statut]));
  }else{
    deps.forEach((dp,i)=>liv.push(L("Départ "+(i+1),[
      dp.rdv_transporteur?"RDV transporteur":jourCourt(dp.date_enlevement),
      dp.transporteur,dp.cp,palTxt(dp.palettes),STATUT_DEPART[dp.statut]||""
    ].filter(Boolean).join(" · "))));
  }
  const dep0=deps[0];
  const resumeLiv=dep0?[dep0.rdv_transporteur?"RDV transporteur":jourCourt(dep0.date_enlevement),dep0.transporteur].filter(Boolean).join(" · ")
    +(deps.length>1?" · "+deps.length+" départs":""):"Aucun départ réservé";
  const resume=(rows,max)=>rows.slice(0,max||2).map(r=>r.v).join(" · ");
  return {
    liv:{rows:liv,departs:deps.length,resume:resumeLiv},
    tech:{rows:tech,resume:resume([tech.find(r=>r.k==="Frontal"),tech.find(r=>r.k==="Laize")].filter(Boolean))||resume(tech)},
    prod:{rows:prod,resume:resume([prod.find(r=>r.k==="Qté étiquettes"),prod.find(r=>r.k==="Métrage")].filter(Boolean))||resume(prod)},
    devis
  };
}
function grilleInfos(rows){
  return rows.map(r=>`<span class="k">${escHtml(r.k)}</span><span class="v${r.cls?" tip-v-"+r.cls:""}">${escHtml(r.v)}</span>`).join("");
}
function enteteDevisInfos(dv){
  if(!dv) return "";
  const lib=dv.etat==="orange"?"à confirmer":dv.etat==="vert"?"":"";
  return `<span class="tip-devis-pt tip-devis-${dv.etat}"></span>${lib?`<span class="tip-devis-lib">${lib}</span>`:""}`;
}

/* ── Panneau du bas (téléphone) ─────────────────────────────────────
   Toucher un dossier de l'agenda ouvrait directement la fenêtre d'édition :
   sur téléphone, on ne voyait jamais ces informations. Le panneau les
   montre d'abord, sections repliées sur leur résumé d'une ligne, et le
   bouton du bas ouvre le dossier comme avant. */
function fermerResumeDossier(){
  document.getElementById("resume-dossier")?.remove();
  document.removeEventListener("keydown",_resumeEchap);
}
function _resumeEchap(e){ if(e.key==="Escape") fermerResumeDossier(); }
function ouvrirResumeDossier(eid){
  fermerResumeDossier();
  const s=_SLOTS_PAR_ID[eid];
  if(!s){ openEdit(eid); return; }
  const sec=infosDossierSections(s);
  const co=couleurDossier(s,eid);
  const st=s.statut==="en_cours"?"En cours":s.statut==="termine"?"Terminé":"En attente";
  const quand=iso=>{ if(!iso) return ""; const d=new Date(iso);
    return d.toLocaleDateString("fr-FR",{weekday:"short",day:"2-digit",month:"2-digit"})+" "
         +d.toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"}); };
  const fm=s.format_l&&s.format_h?`${s.format_l} × ${s.format_h} mm`:"";
  const gen=[];
  if(s.ref_produit) gen.push({k:"Réf produit",v:s.ref_produit});
  if(fm) gen.push({k:"Format",v:fm});
  gen.push({k:"Durée",v:fmtDur(s.duree_heures||0)});
  if(s.start) gen.push({k:"Début",v:quand(s.start)});
  if(s.end) gen.push({k:"Fin",v:quand(s.end)});
  if(s.date_livraison) gen.push({k:"Livraison",v:s.date_livraison+(s.date_livraison_imposee?" (imposée)":"")});
  gen.push({k:"Statut",v:st});
  const exig=(s.exigences_production||"").trim();
  const section=(titre,resume,corps,ouverte,extraTitre)=>`<details class="rd-sec"${ouverte?" open":""}>
      <summary><span class="rd-sec-t">${titre}${extraTitre||""}</span><span class="rd-sec-r">${escHtml(resume||"")}</span></summary>
      <div class="rd-sec-c">${corps}</div></details>`;
  const vide=t=>`<div class="tip-vide">${escHtml(t)}</div>`;
  const html=`<div class="rd-feuille" role="dialog" aria-modal="true" aria-label="Informations du dossier">
      <div class="rd-poignee"></div>
      <div class="rd-tete">
        <div class="rd-barre" style="background:${co}"></div>
        <div class="rd-titres">
          <div class="rd-client">${escHtml((s.client||"").trim()||"—")}</div>
          <div class="rd-ref">${escHtml([s.numero_of||s.reference,s.ref_produit].filter(Boolean).join(" · "))}</div>
        </div>
        <button type="button" class="rd-fermer" onclick="fermerResumeDossier()" aria-label="Fermer">×</button>
      </div>
      ${alerteTipHtml(s,true)}
      ${exig?`<div class="tip-exig"><span class="k">Exigences de production</span>${escHtml(exig)}</div>`:""}
      ${section("Infos générales",st+" · "+fmtDur(s.duree_heures||0),`<div class="tip-grid">${grilleInfos(gen)}</div>`,true)}
      ${section("Infos techniques",sec.tech.resume||"Fiche technique non trouvée",sec.tech.rows.length?`<div class="tip-grid">${grilleInfos(sec.tech.rows)}</div>`:vide("Aucune fiche technique reliée à cette référence."),false)}
      ${section("Infos de production",sec.prod.resume||"OF non relié",sec.prod.rows.length?`<div class="tip-grid">${grilleInfos(sec.prod.rows)}</div>`:vide("Aucun OF relié à ce dossier."),false)}
      ${section("Infos de livraison",sec.liv.resume,(sec.liv.rows.length?`<div class="tip-grid">${grilleInfos(sec.liv.rows)}</div>`:"")+(sec.liv.departs?"":vide("Aucun départ MyExpé rattaché à ce dossier.")),false)}
      ${sec.devis?section("Infos devis",sec.devis.resume,sec.devis.rows.length?`<div class="tip-grid">${grilleInfos(sec.devis.rows)}</div>`:vide(sec.devis.vide),false," "+enteteDevisInfos(sec.devis)):""}
      <div class="rd-actions">
        <button type="button" class="btn" onclick="fermerResumeDossier();openEdit(${Number(s.entry_id||eid)})">${CAN_EDIT?"Modifier le dossier":"Ouvrir le dossier"}</button>
      </div>
    </div>`;
  const voile=document.createElement("div");
  voile.id="resume-dossier"; voile.className="rd-voile";
  voile.innerHTML=html;
  voile.addEventListener("click",e=>{ if(e.target===voile) fermerResumeDossier(); });
  // Une section ouverte à la fois : sur un écran de téléphone, quatre
  // sections dépliées ensemble se lisent en faisant défiler, plus d'un regard.
  const secs=[...voile.querySelectorAll(".rd-sec")];
  secs.forEach(d=>d.addEventListener("toggle",()=>{
    if(d.open) secs.forEach(o=>{ if(o!==d) o.open=false; });
  }));
  document.body.appendChild(voile);
  document.addEventListener("keydown",_resumeEchap);
}

// ── Tooltip ──
let tipEl=null;
let _hoveredSlotEid=null;
function showTip(ev,el){hideTip();if(_tlDragEid!=null||_ddDragIdx!=null||_tipBloque)return;const d=el.dataset;_hoveredSlotEid=d.eid?+d.eid:null;tipEl=document.createElement("div");tipEl.className="tip";
  tipEl.style.borderColor=(d.co||"#888")+"55";
  const sub=d.lbl?`<div class="tip-lbl">${d.lbl}</div>`:"";
  // Bandes « OF et fiches » ou « Stock matière » allumées (retour du
  // 07/12/2026) : le survol ne montre que ce que la bande contrôle — l'aperçu
  // de l'OF, ou le stock des matières du dossier. L'infobulle complète
  // revient dès que la bande est éteinte.
  const tipHdr=`<div class="tip-hdr"><div class="tip-bar" style="background:${d.co||"#888"}"></div><div><div class="tip-ref">${d.ref||"—"}</div>${sub}</div></div>`;
  const sTip=d.eid?_SLOTS_PAR_ID[d.eid]:null;
  if(sTip&&sTip.entry_id&&window.PCO&&PCO.actif&&typeof pcoTipHtml==="function"){
    tipEl.classList.add("tip-of","tip-ecran");
    tipEl.innerHTML=tipHdr+gelTipHtml(sTip)+concTipHtml(sTip)+alerteTipHtml(sTip)+pcoTipHtml(sTip);
    document.body.appendChild(tipEl);moveTip(ev);
    if(typeof pcoTipCharger==="function") pcoTipCharger(tipEl);
    return;
  }
  if(sTip&&sTip.entry_id&&window.PSM&&PSM.actif&&typeof psmTipHtml==="function"){
    const stk=psmTipHtml(d.eid);
    tipEl.classList.add("tip-ecran");
    tipEl.innerHTML=tipHdr+gelTipHtml(sTip)+concTipHtml(sTip)+alerteTipHtml(sTip)+(stk||`<div class="tip-vide">${PSM.data?"Aucune matière à suivre sur ce dossier.":"Stock matière en cours de chargement…"}</div>`);
    document.body.appendChild(tipEl);moveTip(ev);
    return;
  }
  const liv=(d.livraison||"").trim();
  const exigTip=(d.exigences||"").trim();
  const isExpeVueTip=S.planningVue==="expe"||S.planningVue==="prod_expe";
  const nbPalTip=(d.nbPalettes||"").trim();
  const deptTip=(d.dept||"").trim();
  const rdvTip=d.priseRdv==="1";
  const dlImpTip=d.dlImp==="1";
  // Vue expé : on retire 'Palettes prévues' de la colonne générale (déplacé dans Infos expéditions)
  const expeTipRows=isExpeVueTip?`${deptTip?`<span class="k">Département</span><span class="v">${escHtml(deptTip)}</span>`:""}${rdvTip?`<span class="k">RDV</span><span class="v" style="color:var(--warn);font-weight:600">À prendre</span>`:""}`:"" ;
  const livStyle=dlImpTip?"color:var(--danger);font-weight:700":"";
  const livSuffix=dlImpTip?' <span style="font-size:10px;font-weight:600;text-transform:uppercase;letter-spacing:.5px">(imposée)</span>':"";
  // Colonne gauche : infos générales (réf produit, format, dates, statut)
  const colGen = `${d.rfp?`<span class="k">Réf produit</span><span class="v">${d.rfp}</span>`:""}
    <span class="k">Format</span><span class="v">${d.fmt||"—"}</span>
    <span class="k">Durée</span><span class="v">${d.dur||""}</span>
    <span class="k">Début</span><span class="v">${d.deb||""}</span>
    <span class="k">Fin</span><span class="v">${d.fin||""}</span>
    <span class="k">Statut</span><span class="v" style="color:${d.st==="En cours"?"var(--green)":d.st==="Terminé"?"var(--muted)":"var(--amber)"};font-weight:600">${d.st||""}</span>
    ${(()=>{const r=d.statutReel||"";if(r==="reellement_termine")return`<span class="k">Saisie</span><span class="v" style="color:var(--muted)">✓ Terminé</span>`;if(r==="reellement_en_saisie")return`<span class="k">Saisie</span><span class="v" style="color:var(--success)">⚙ En cours</span>`;return"";})()}
    ${(d.rep||"").trim()?`<span class="k">Repiquage</span><span class="v" style="color:var(--accent);font-weight:600">${escHtml(d.rep)}</span>`:""}
    ${expeTipRows}`;
  // Colonne droite : infos techniques (frontal/adhésif depuis fiche, qté étiquettes)
  const supTxt=(d.support||"").trim();
  const adhTxt=(d.adhesif||"").trim();
  const palTxt=(d.paletteType||"").trim();
  const manTxt=mandrinDiaTxt(d.mandrin);
  const qteTxt=(d.qteEtiq||"").trim();
  const condTxt=(d.cond||"").trim();
  // Colonne technique (vue prod)
  const lzTxt=(d.laize||"").trim();
  const colTech = `${lzTxt?`<span class="k">Laize</span><span class="v">${escHtml(lzTxt)}</span>`:""}
    ${supTxt?`<span class="k">Frontal</span><span class="v">${escHtml(supTxt)}</span>`:""}
    ${adhTxt?`<span class="k">Adhésif</span><span class="v">${escHtml(adhTxt)}</span>`:""}
    ${manTxt?`<span class="k">Ø mandrin</span><span class="v">${escHtml(manTxt)}</span>`:""}
    ${palTxt?`<span class="k">Type palette</span><span class="v">${escHtml(palTxt)}</span>`:""}
    ${qteTxt?`<span class="k">Qté étiquettes</span><span class="v" style="color:var(--accent);font-weight:600">${escHtml(qteTxt)}</span>`:""}`;
  // Colonne expédition (vue expé)
  const colExpe = `${nbPalTip?`<span class="k">Nb palettes</span><span class="v" style="color:${+nbPalTip>=6?'var(--success)':'var(--muted)'};font-weight:700">${escHtml(nbPalTip)}</span>`:""}
    ${palTxt?`<span class="k">Type palette</span><span class="v">${escHtml(palTxt)}</span>`:""}
    <span class="k">Qté étiquettes</span><span class="v" style="color:${qteTxt?'var(--accent)':'var(--muted)'};font-weight:${qteTxt?600:500};font-style:${qteTxt?'normal':'italic'}">${qteTxt?escHtml(qteTxt):"pas d'OF relié"}</span>
    ${condTxt?`<span class="k">Conditionnement</span><span class="v">${escHtml(condTxt)}</span>`:""}`;
  const hasTech = !!(lzTxt || supTxt || adhTxt || palTxt || manTxt || qteTxt);
  const hasExpe = !!(nbPalTip || palTxt || qteTxt || condTxt);
  // Branchement selon la vue : expé → 'Infos expéditions', sinon → 'Infos techniques'
  const showExpeCol = isExpeVueTip && hasExpe;
  const showTechCol = !isExpeVueTip && hasTech;
  const colSide = showExpeCol ? colExpe : (showTechCol ? colTech : null);
  const colTitle = showExpeCol ? 'Infos expéditions' : 'Infos techniques';
  // Vue prod : quatre sections (générales, techniques, production, devis).
  // La vue expé garde ses deux colonnes, centrées sur l'enlèvement.
  const sObj=_SLOTS_PAR_ID[d.eid];
  let quad="";
  if(!isExpeVueTip && sObj){
    const sec=infosDossierSections(sObj);
    const bloc=(titre,corps,extra)=>`<div class="tip-sec"><div class="tip-col-hdr">${titre}${extra||""}</div>${corps}</div>`;
    const parts=[bloc("Infos générales",`<div class="tip-grid">${colGen}</div>`)];
    parts.push(bloc("Infos techniques",sec.tech.rows.length?`<div class="tip-grid">${grilleInfos(sec.tech.rows)}</div>`:`<div class="tip-vide">Fiche technique non trouvée</div>`));
    parts.push(bloc("Infos de production",sec.prod.rows.length?`<div class="tip-grid">${grilleInfos(sec.prod.rows)}</div>`:`<div class="tip-vide">Aucun OF relié</div>`));
    parts.push(bloc("Infos de livraison",(sec.liv.rows.length?`<div class="tip-grid">${grilleInfos(sec.liv.rows)}</div>`:"")+(sec.liv.departs?"":`<div class="tip-vide">Aucun départ réservé</div>`)));
    if(sec.devis) parts.push(bloc("Infos devis",sec.devis.rows.length?`<div class="tip-grid">${grilleInfos(sec.devis.rows)}</div>`:`<div class="tip-vide">${escHtml(sec.devis.vide)}</div>`," "+enteteDevisInfos(sec.devis)));
    quad=`<div class="tip-quad">${parts.join("")}</div>`;
  }
  const bodyHtml = quad ? quad : colSide
    ? `<div class="tip-cols">
         <div><div class="tip-col-hdr">Infos générales</div><div class="tip-grid">${colGen}</div></div>
         <div><div class="tip-col-hdr">${colTitle}</div><div class="tip-grid">${colSide}</div></div>
       </div>`
    : `<div class="tip-grid">${colGen}${qteTxt?`<span class="k">Qté étiquettes</span><span class="v" style="color:var(--accent);font-weight:600">${escHtml(qteTxt)}</span>`:""}</div>`;
  tipEl.innerHTML=`<div class="tip-hdr"><div class="tip-bar" style="background:${d.co||"#888"}"></div><div><div class="tip-ref">${d.ref||"—"}</div>${sub}</div></div>
    ${liv?`<div class="tip-livraison" style="${livStyle}">Livraison : ${escHtml(liv)}${livSuffix}</div>`:""}
    ${d.tr==="1"?(()=>{
      const col=trCouleur({tension:d.trTension});
      const pal=d.trPal?(Number(d.trPal).toLocaleString("fr-FR")+" palettes"):"palettes non précisées";
      const transp=(d.trTransp||"").trim()||"transporteur non précisé";
      const lim=(d.trLimite||"").trim();
      const limTxt=lim?(trFmtDate(lim.slice(0,10))+" à "+lim.slice(11,16).replace(":","h").replace("h00","h")):"";
      const marge=Number(d.trMarge||0);
      const nb=Number(d.trNb||0);
      const etat=d.trTension==="depasse"?"Fin de production après l'enlèvement"
                :d.trTension==="juste"?"Moins d'une journée de battement"
                :"Marge suffisante";
      return `<div class="tip-transport" style="margin-top:8px;padding:8px 10px;border-radius:8px;background:var(--bg);border-left:3px solid ${col}">
        <span class="k" style="color:${col}">Transport réservé</span>
        <div style="font-size:12px;color:var(--text2);margin-top:2px">${escHtml(transp)} · ${escHtml(pal)}</div>
        ${limTxt?`<div style="font-size:12px;color:var(--text2)">À terminer avant le ${escHtml(limTxt)}</div>`:""}
        ${marge>0?`<div style="font-size:11px;color:var(--muted)">Marge de production ajoutée : ${escHtml(marge.toLocaleString("fr-FR"))} h</div>`:""}
        ${nb>1?`<div style="font-size:11px;color:var(--muted)">${nb} départs réservés sur ce dossier</div>`:""}
        <div style="font-size:11px;color:${col};font-weight:600;margin-top:2px">${escHtml(etat)}</div>
      </div>`;
    })():""}
    ${gelTipHtml(_SLOTS_PAR_ID[d.eid])}
    ${concTipHtml(_SLOTS_PAR_ID[d.eid])}
    ${alerteTipHtml(_SLOTS_PAR_ID[d.eid])}
    ${d.annule==="1"?`<div class="tip-annule"><span class="k">Dossier annulé en production${(d.annuleCount&&+d.annuleCount>1)?" (×"+escHtml(d.annuleCount)+")":""}</span>${escHtml((d.annuleMotif||"").trim()||"Motif non renseigné")}${(d.annulePar||"").trim()?`<div style="margin-top:4px;font-size:10px;font-weight:600;color:var(--text2)">par ${escHtml(d.annulePar)}</div>`:""}</div>`:""}
    ${(exigTip && !isExpeVueTip)?`<div class="tip-exig"><span class="k">Exigences de production</span>${escHtml(exigTip)}</div>`:""}
    ${bodyHtml}
    ${psmTipHtml(d.eid)}
    ${CAN_EDIT&&d.st!=="Terminé"?`<div style="margin-top:10px;font-size:10px;color:var(--muted);text-align:center;letter-spacing:.5px">↵ Entrée · double-clic pour modifier</div>`:""}`
  // Posée sur la page entière, en position fixe : rattachée à la frise, elle
  // était coupée en bas d'écran dès que le dossier survolé était bas
  // (retour du 16/10/2026). moveTip la garde toujours entière à l'écran.
  tipEl.classList.add("tip-ecran");
  document.body.appendChild(tipEl);moveTip(ev)}
/* Place l'infobulle là où elle tient ENTIÈRE : au-dessus du curseur, sinon
   dessous, sinon à côté et calée verticalement dans l'écran. Si elle est
   plus haute que l'écran (portable bas), elle passe en version resserrée. */
function moveTip(ev){if(!tipEl)return;
  const vw=window.innerWidth, vh=window.innerHeight, m=8, g=16;
  if(!tipEl.classList.contains("tip-serre")&&tipEl.offsetHeight>vh-2*m) tipEl.classList.add("tip-serre");
  const w=tipEl.offsetWidth, h=tipEl.offsetHeight, cx=ev.clientX, cy=ev.clientY;
  let x=cx+g; if(x+w>vw-m) x=cx-g-w;
  if(x<m) x=Math.max(m,Math.min(vw-w-m,cx-w/2));
  let y=cy-h-g;
  if(y<m){
    y=cy+g;
    if(y+h>vh-m) y=Math.max(m,Math.min(vh-h-m,cy-h/2));
  }
  tipEl.style.left=x+"px";tipEl.style.top=y+"px"}
function hideTip(){if(tipEl){tipEl.remove();tipEl=null;}_hoveredSlotEid=null;}
document.addEventListener("keydown",ev=>{
  if(ev.key==="Enter"&&_hoveredSlotEid!=null&&CAN_EDIT){
    hideTip();
    openEdit(_hoveredSlotEid);
    ev.preventDefault();
  }
});

// ── Tooltip "ligne maintenant" ──
let nowTipEl=null;
function showNowTip(ev,el){
  hideNowTip();
  const d=el.dataset||{};
  nowTipEl=document.createElement("div");
  nowTipEl.className="tip";
  nowTipEl.style.borderColor="rgba(248,113,113,.35)";
  nowTipEl.innerHTML=`<div class="tip-hdr"><div class="tip-bar" style="background:var(--red)"></div><div>
    <div class="tip-ref">${escAttr(d.time||"—")}</div>
    <div class="tip-lbl">${escAttr(d.state||"")}</div>
  </div></div>`;
  el.closest(".tl-wrap").appendChild(nowTipEl);
  moveNowTip(ev);
}
function moveNowTip(ev){
  if(!nowTipEl)return;
  const c=nowTipEl.parentElement.getBoundingClientRect();
  let x=ev.clientX-c.left+12,y=ev.clientY-c.top-nowTipEl.offsetHeight-12;
  if(x+nowTipEl.offsetWidth>c.width)x=c.width-nowTipEl.offsetWidth-8;
  if(x<0)x=8;
  if(y<0)y=ev.clientY-c.top+20;
  nowTipEl.style.left=x+"px";
  nowTipEl.style.top=y+"px";
}
function hideNowTip(){if(nowTipEl){nowTipEl.remove();nowTipEl=null}}

// ── Drag & Drop ──
// Variables globales pour le DnD de la liste des dossiers
let _ddDragIdx=null;      // Index de l'élément draggué dans S.entries
let _ddDropIdx=null;      // Index d'insertion calculé
let _ddBloc=null;         // Ids déplacés ensemble (sélection multiple)
let _ddIndicator=null;    // Élément DOM de l'indicateur de drop
let _ddAutoScrollInterval=null; // Timer pour l'auto-scroll

function setupDD(){
  if(!CAN_EDIT) return;

  const tbody=document.getElementById("tbody");
  if(!tbody) return;
  if(tbody.dataset.ddBound==="1") return;
  tbody.dataset.ddBound="1";

  // Créer l'indicateur de drop s'il n'existe pas
  if(!_ddIndicator){
    _ddIndicator=document.createElement("div");
    _ddIndicator.className="drop-indicator";
    _ddIndicator.style.display="none";
    tbody.style.position="relative";
    tbody.appendChild(_ddIndicator);
  }

  // Récupérer toutes les lignes visibles (filtrées)
  const getVisibleRows=()=>Array.from(tbody.querySelectorAll(".tr[draggable]"));

  // Nettoyage
  function clearState(){
    _ddDragIdx=null;
    _ddDropIdx=null;
    _ddBloc=null;
    if(_ddIndicator) _ddIndicator.style.display="none";
    tbody.querySelectorAll(".tr.dra").forEach(r=>r.classList.remove("dra"));
    tbody.querySelectorAll(".tr.dov").forEach(r=>r.classList.remove("dov"));
    stopAutoScroll();
  }

  // Arrêter l'auto-scroll
  function stopAutoScroll(){
    if(_ddAutoScrollInterval){
      clearInterval(_ddAutoScrollInterval);
      _ddAutoScrollInterval=null;
    }
  }

  // Démarrer l'auto-scroll
  function startAutoScroll(direction){
    stopAutoScroll();
    const scrollSpeed=8; // pixels par frame
    _ddAutoScrollInterval=setInterval(()=>{
      const currentScroll=tbody.scrollTop;
      const maxScroll=tbody.scrollHeight-tbody.clientHeight;
      if(direction==="up" && currentScroll>0){
        tbody.scrollTop=Math.max(0,currentScroll-scrollSpeed);
      }else if(direction==="down" && currentScroll<maxScroll){
        tbody.scrollTop=Math.min(maxScroll,currentScroll+scrollSpeed);
      }
    },16);
  }

  // Mettre à jour la position de l'indicateur
  function updateIndicator(yPosition){
    if(!_ddIndicator) return;
    _ddIndicator.style.display="block";
    _ddIndicator.style.top=yPosition+"px";
  }

  // Calculer l'index d'insertion basé sur la position Y
  function calculateDropIndex(clientY){
    const rows=getVisibleRows();
    if(rows.length===0) return 0;

    const tbodyRect=tbody.getBoundingClientRect();
    const relativeY=clientY-tbodyRect.top+tbody.scrollTop;

    // Trouver la ligne survolée
    for(let i=0;i<rows.length;i++){
      const row=rows[i];
      const rect=row.getBoundingClientRect();
      const rowTop=rect.top-tbodyRect.top+tbody.scrollTop;
      const rowBottom=rowTop+rect.height;

      // Si on est au-dessus de cette ligne, insérer avant
      if(relativeY<rowTop+rect.height/2){
        // Convertir l'index visible en index réel
        const realIdx=parseInt(row.dataset.idx,10);
        return {insertIdx:realIdx,indicatorY:rowTop-1};
      }
    }

    // Si on est en dessous de toutes les lignes, insérer à la fin
    const lastRow=rows[rows.length-1];
    const lastRect=lastRow.getBoundingClientRect();
    const lastBottom=(lastRect.top-tbodyRect.top+tbody.scrollTop)+lastRect.height;
    const lastRealIdx=parseInt(lastRow.dataset.idx,10);
    return {insertIdx:lastRealIdx+1,indicatorY:lastBottom-1};
  }

  // Event delegation sur le tbody
  tbody.addEventListener("dragstart",(e)=>{
    const row=e.target.closest(".tr[draggable]");
    if(!row) return;
    const st = (row.dataset&&row.dataset.statut)?String(row.dataset.statut):"";
    if(st==="en_cours" || st==="termine"){
      e.preventDefault();
      showToast("Déplacement impossible — dossier en cours/terminé.","info");
      return;
    }
    _ddDragIdx=parseInt(row.dataset.idx,10);
    _ddBloc=selBlocPour(+row.dataset.eid);
    const set=new Set(_ddBloc);
    tbody.querySelectorAll(".tr[data-eid]").forEach(r=>{ if(set.has(+r.dataset.eid)) r.classList.add("dra"); });
    row.classList.add("dra");
    e.dataTransfer.effectAllowed="move";
    dragImageBloc(e,_ddBloc.length);
  });

  tbody.addEventListener("dragover",(e)=>{
    e.preventDefault();
    if(_ddDragIdx===null) return;
    e.dataTransfer.dropEffect="move";

    // Auto-scroll quand on approche des bords
    const tbodyRect=tbody.getBoundingClientRect();
    const relativeY=e.clientY-tbodyRect.top;
    const scrollZone=40; // pixels depuis le bord pour déclencher l'auto-scroll

    if(relativeY<scrollZone){
      startAutoScroll("up");
    }else if(relativeY>tbodyRect.height-scrollZone){
      startAutoScroll("down");
    }else{
      stopAutoScroll();
    }

    // Calculer et afficher l'indicateur
    const result=calculateDropIndex(e.clientY);
    _ddDropIdx=result.insertIdx;
    updateIndicator(result.indicatorY);

    // Highlight visuel sur la ligne survolée
    const targetRow=e.target.closest(".tr[draggable]");
    tbody.querySelectorAll(".tr.dov").forEach(r=>r.classList.remove("dov"));
    if(targetRow) targetRow.classList.add("dov");
  });

  tbody.addEventListener("dragleave",(e)=>{
    if(!tbody.contains(e.relatedTarget)){
      stopAutoScroll();
    }
  });

  tbody.addEventListener("drop",async (e)=>{
    e.preventDefault();
    stopAutoScroll();

    if(_ddDragIdx===null || _ddDropIdx===null){
      clearState();
      return;
    }

    // Le bloc (un dossier, ou toute la sélection) se pose avant le premier
    // dossier hors bloc situé à l'index d'insertion, ou en fin de liste.
    const idsBefore=S.entries.map(en=>en.id);
    const bloc=_ddBloc||[idsBefore[_ddDragIdx]];
    const blocSet=new Set(bloc);
    let anchorId=null;
    for(let k=Math.max(0,_ddDropIdx);k<idsBefore.length;k++){
      if(!blocSet.has(idsBefore[k])){ anchorId=idsBefore[k]; break; }
    }
    const ids=ordreAvecBloc(idsBefore, bloc, anchorId, false);

    // Ne rien faire si on drop au même endroit
    if(!ids || ids.every((id,k)=>id===idsBefore[k])){
      clearState();
      return;
    }

    // Sauvegarder les positions de scroll
    const savedScroll=document.querySelector(".main")?.scrollTop??0;
    const savedTbodyScroll=tbody.scrollTop??0;

    if(!reorderKeepsLocked(idsBefore, ids)){
      clearState();
      showToast("Déplacement impossible — cela déplacerait un dossier en cours/terminé.","danger");
      await load();
      return;
    }

    clearState();
    _suppressAutoScroll=true;

    let reorderOk=false;
    try{
      await api(`/machines/${MID}/reorder`,{method:"POST",body:JSON.stringify({entry_ids:ids})});
      reorderOk=true;
    }catch(err){
      console.error("Reorder failed",err);
      showToast(apiErrorMessage(err,"Réordonnancement impossible."),"danger");
    }
    try{
      await load();
    }catch(e){
      console.error("load after reorder",e);
    }
    _suppressAutoScroll=false;
    if(reorderOk) showToast("Ordre enregistré.","success");
    requestAnimationFrame(()=>{
      const main=document.querySelector(".main");
      if(main) main.scrollTop=savedScroll;
      if(tbody&&savedTbodyScroll>0) tbody.scrollTop=savedTbodyScroll;
    });
  });

  tbody.addEventListener("dragend",()=>{
    clearState();
  });
}

function setupStatutSelects(){
  if(!CAN_EDIT) return;
  document.querySelectorAll(".statut-select").forEach(sel=>{
    sel.addEventListener("change", async function(){
      const eid=this.dataset.eid;
      const newStat=this.value;
      const oldStat=this.dataset.current||"attente";
      const el=this;
      const doUpdate=async(override=false)=>{
        try{
          const data=await api(`/machines/${MID}/entries/${eid}/statut`,{
            method:"PUT",
            body:JSON.stringify({statut:newStat,force:true,override})
          });
          if(data.warning&&data.code==="NO_SAISIE"){
            const confirmed=confirm(data.message+"\n\nCliquer OK pour terminer quand même, Annuler pour stopper.");
            if(confirmed) await doUpdate(true);
            else{
              el.value=oldStat;
              showToast("Action annulée.","info");
            }
            return;
          }
          if(hasSaisieReelle() && data.saisie_found===false && newStat==="termine"){
            showToast("Dossier terminé — aucune saisie de production associée.","info");
          }else if(hasSaisieReelle() && data.saisie_found===true && newStat==="termine"){
            showToast("Dossier terminé — saisie trouvée.","success");
          }else{
            showToast("Statut mis à jour.","success");
          }
          el.dataset.current=newStat;
          await load();
        }catch(err){
          let msg="Erreur statut.";
          try{
            if(err&&typeof err.json==="function"){
              const j=await err.json();
              const d=j.detail;
              msg=typeof d==="string"?d:(Array.isArray(d)?d.map(x=>x.msg||JSON.stringify(x)).join(" "):msg);
            }
          }catch(x){}
          showToast(typeof msg==="string"?msg:JSON.stringify(msg),"danger");
          el.value=oldStat;
          await load();
        }
      };
      await doUpdate();
    });
  });
}

// ── API actions ──
async function delEntry(id){await api(`/machines/${MID}/entries/${id}`,{method:"DELETE"});load()}
async function splitEntry(id){
  if(!CAN_EDIT) return;
  const bloc=selBlocAction(id);
  if(bloc){
    if(!confirm(`Spliter les ${bloc.length} dossiers sélectionnés en 2 (mêmes infos) avec durée /2 ?`)) return;
    let ko=0;
    for(const eid of bloc){
      try{ await api(`/machines/${MID}/entries/${eid}/split`,{method:"POST"}); }catch(e){ ko++; }
    }
    await load();
    if(ko) showToast(`${bloc.length-ko} dossiers divisés, ${ko} refusés.`,"danger");
    else showToast(`${bloc.length} dossiers divisés.`,"success");
    return;
  }
  const e=S.entries.find(x=>x.id===id);
  if(!e) return;
  if(e.statut==="en_cours"||e.statut==="termine") return alert("Dossier verrouillé");
  if(!confirm("Spliter ce dossier en 2 (mêmes infos) avec durée /2 ?")) return;
  try{
    await api(`/machines/${MID}/entries/${id}/split`,{method:"POST"});
    await load();
  }catch(e){
    console.error(e);
    alert("Split impossible");
    await load();
  }
}

// ── Duplicate entry ──
function duplicateEntry(id){
  if(!CAN_EDIT) return;
  const e=S.entries.find(x=>x.id===id);
  if(!e) return;
  _dossierEditId=null;  // duplication : nouveau dossier, pas d'enregistrement à la volée
  document.getElementById("mroot").innerHTML=modalHTML(
    "Dupliquer le dossier",
    dossierFields(e.numero_of||e.reference||"",e.client||"",e.ref_produit||"",e.laize||"",e.date_livraison||"",e.commentaire||"",e.exigences_production||"",e.format_l||"",e.format_h||"",e.duree_heures,"attente",false,1,e.fsc_requis||0,e.fsc_type_requis||"",e.departement_livraison||"",e.prise_rdv||0,e.date_livraison_imposee||0,0,e.etiquettes_par_carton??null,null,e.pour_repiquage||0,null),
    "Ajouter","submitDuplicate()"
  ,"","",false,"md--dossier");
}
async function submitDuplicate(){
  const d=getFormData(false);
  if(!d.numero_of){ showToast("Numéro d'OF requis.","danger"); return; }
  if(!await confirmerRefEnAttente(d.ref_produit)) return;
  await api(`/machines/${MID}/entries`,{method:"POST",body:JSON.stringify({reference:d.numero_of,...d})});
  closeM();load();
}

// ── Switch machine ──
let _switchEntryId=null;
let _switchBloc=null;     // ids déplacés ensemble (sélection multiple), dans l'ordre du planning
function openSwitchMachine(entryId){
  if(!CAN_EDIT) return;
  const e=S.entries.find(x=>x.id===entryId);
  if(!e) return;
  if(e.statut==="en_cours"||e.statut==="termine") return alert("Dossier verrouille - impossible de changer de machine");
  _switchEntryId=entryId;
  _switchBloc=selBlocAction(entryId);
  const otherMachines=S.machines.filter(m=>m.id!==MID);
  if(otherMachines.length===0) return alert("Aucune autre machine disponible");
  const machineOptions=otherMachines.map(m=>`<option value="${m.id}">${escAttr(m.nom||'')}</option>`).join("");
  document.getElementById("mroot").innerHTML=`<div class="mo" onclick="if(event.target===this)closeM()"><div class="md"><h3>Changer de machine</h3>
    <div class="fd"><label>Selectionner la machine cible</label>
    <select id="f-target-machine" style="width:100%;padding:10px 14px;background:var(--bg);border:1px solid var(--border2);border-radius:8px;color:var(--text);font-size:14px;font-family:var(--mono)">
      ${machineOptions}
    </select></div>
    <div class="md-acts"><button class="btn-s" onclick="closeM()">Annuler</button>
    <button class="btn-p" onclick="showTargetDossiers()">Continuer</button></div></div></div>`;
}
async function showTargetDossiers(){
  const targetMachineId=parseInt(document.getElementById("f-target-machine").value);
  if(!targetMachineId) return;
  const e=S.entries.find(x=>x.id===_switchEntryId);
  if(!e) return closeM();
  const cible=(S.machines||[]).find(m=>m.id===targetMachineId);
  document.getElementById("mroot").innerHTML=`<div class="mo" onclick="if(event.target===this)closeM()"><div class="md" style="width:600px;max-width:95vw;"><h3>Où placer le dossier sur ${escHtml(cible?.nom||"la machine cible")} ?</h3>
    <p style="font-size:12px;color:var(--muted);margin:-12px 0 12px">Cliquez sur un dossier pour placer <strong>${_switchBloc?`les ${_switchBloc.length} dossiers sélectionnés`:escHtml(e.client||e.numero_of||'')}</strong> juste après lui${_switchBloc?", dans leur ordre actuel":""}.</p>
    <div id="switch-dossier-list" style="max-height:400px;overflow:auto;border:1px solid var(--border2);border-radius:8px;">
      <div style="padding:20px;text-align:center;color:var(--muted)">Chargement…</div>
    </div>
    <div class="md-acts"><button class="btn-s" onclick="closeM()">Annuler</button></div></div></div>`;
  try{
    const targetEntries=await api(`/machines/${targetMachineId}/entries`);
    const listEl=document.getElementById("switch-dossier-list");
    // Même lecture que la liste du planning : l'en-cours, puis la file d'attente.
    const all=targetEntries||[];
    const pendingEntries=[...all.filter(en=>en.statut==="en_cours"),...all.filter(en=>en.statut==="attente")];
    const ligneTete=`<div style="padding:10px 12px;border-bottom:1px solid var(--border2);background:var(--accent-bg);cursor:pointer;" onclick="confirmSwitch(${targetMachineId},{en_tete:true})">
        <strong>En tête de production</strong> <span style="color:var(--muted);font-size:12px">— prochain dossier à produire</span>
      </div>`;
    const ligneFin=`<div style="padding:10px 12px;cursor:pointer;background:var(--bg);color:var(--muted)" onmouseover="this.style.background='var(--accent-bg)'" onmouseout="this.style.background='var(--bg)'" onclick="confirmSwitch(${targetMachineId},{})">
        En fin de liste
      </div>`;
    if(pendingEntries.length===0){
      listEl.innerHTML=ligneTete+`<div style="padding:16px;text-align:center;color:var(--muted)">Aucun dossier en cours ou en attente sur cette machine.</div>`;
      return;
    }
    listEl.innerHTML=ligneTete+pendingEntries.map(en=>{
      const fm=en.format_l&&en.format_h?`${en.format_l}×${en.format_h}`:"—";
      const stat=en.statut==="en_cours"?`<span class="st run">En cours</span>`:`<span class="st att">En attente</span>`;
      return`<div style="padding:10px 12px;border-bottom:1px solid var(--border2);cursor:pointer;background:var(--bg);" onmouseover="this.style.background='var(--accent-bg)'" onmouseout="this.style.background='var(--bg)'" onclick="confirmSwitch(${targetMachineId},{apres_id:${Number(en.id)}})">
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
            <span style="font-weight:600">${escHtml(en.client||"—")}</span>
            <span style="color:var(--muted);font-size:12px">· OF ${escHtml(en.numero_of||en.reference||"—")}</span>
            <span style="color:var(--muted);font-size:12px">· ${escHtml(fm)}</span>
            <span style="margin-left:auto;font-size:12px">${stat}</span>
          </div>
          <div style="font-size:11px;color:var(--muted);margin-top:4px">Placer juste après ce dossier</div>
        </div>`;
    }).join("")+ligneFin;
  }catch(err){
    document.getElementById("switch-dossier-list").innerHTML=`<div style="padding:20px;text-align:center;color:var(--danger)">Erreur de chargement</div>`;
  }
}
async function confirmSwitch(targetMachineId,place){
  if(!_switchEntryId) return;
  if(_switchBloc) return confirmSwitchBloc(targetMachineId,place);
  if(!confirm("Confirmer le déplacement de ce dossier vers l'autre machine ?")) return;
  // Une seule écriture côté serveur : la ligne change de machine en gardant son
  // id (commandes RVGI rattachées, départs MyExpé, split, déstockage). Jusqu'au
  // 11/09/2026 l'écran supprimait puis recréait le dossier en deux appels ; un
  // refus au second appel faisait disparaître le dossier.
  try{
    await api(`/machines/${MID}/entries/${_switchEntryId}/changer-machine`,{
      method:"POST",
      body:JSON.stringify({machine_cible:targetMachineId,...(place||{})})
    });
    closeM();
    _switchEntryId=null;
    showToast("Dossier déplacé.","success");
    load();
  }catch(err){
    showToast(apiErrorMessage(err,"Déplacement impossible — le dossier n'a pas bougé."),"danger");
  }
}

// Sélection : chaque dossier change de machine à son tour. Le premier prend
// la place choisie, les suivants se rangent juste après le précédent.
async function confirmSwitchBloc(targetMachineId,place){
  const bloc=_switchBloc||[];
  if(!confirm(`Confirmer le déplacement des ${bloc.length} dossiers vers l'autre machine ?`)) return;
  closeM();
  let prev=null, ok=0;
  for(const eid of bloc){
    const p=(prev!=null&&(place.en_tete||place.apres_id))?{apres_id:prev}:(place||{});
    try{
      await api(`/machines/${MID}/entries/${eid}/changer-machine`,{
        method:"POST",
        body:JSON.stringify({machine_cible:targetMachineId,...p})
      });
      prev=eid; ok++;
    }catch(err){
      showToast(apiErrorMessage(err,"Déplacement interrompu."),"danger");
      break;
    }
  }
  _switchEntryId=null;
  _switchBloc=null;
  selVider();
  if(ok===bloc.length) showToast(`${ok} dossiers déplacés.`,"success");
  else showToast(`${ok} dossiers déplacés sur ${bloc.length}.`,"danger");
  load();
}

// ── Modals ──
function durBar(v){return((v-MIND)/(MAXD-MIND)*100)+"%"}

function modalHTML(title,fields,submitLabel,onSubmitFn,headerAction="",footerLeft="",compact=false,extraMdClass=""){
  const cls=`md${compact?' md--compact':''}${extraMdClass?(' '+extraMdClass):''}`;
  return`<div class="mo" onclick="if(event.target===this)closeM()"><div class="${cls}">
    <div class="md-hdr" style="display:flex;align-items:flex-start;margin-bottom:24px;gap:12px">
      <div style="flex:1;min-width:0;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
        <h3 style="margin:0;font-size:18px;font-family:var(--mono);color:var(--text);line-height:1.3">${title}</h3>
        ${headerAction?`<div style="min-width:0;max-width:100%">${headerAction}</div>`:""}
      </div>
      <button type="button" class="md-x" aria-label="Fermer" title="Fermer" onclick="closeM()">×</button>
    </div>
    ${fields}
    <div class="md-acts" style="display:flex;align-items:center;justify-content:${footerLeft?"space-between":"flex-end"};gap:10px;flex-wrap:wrap">
      ${footerLeft?`<div>${footerLeft}</div>`:""}
      <div style="display:flex;align-items:center;gap:10px">
        <button class="btn-s" onclick="closeM()">Annuler</button>
        <button class="btn-p" onclick="${onSubmitFn}">${submitLabel}</button>
      </div>
    </div></div></div>`
}

/* Certification FSC dans la modale dossier : la case (et le type requis) est
   enregistrée immédiatement, sans attendre « Enregistrer ». C'est ce qui permet
   aux boutons FSC de l'en-tête (Rapport FSC / Étiquette FSC) d'apparaître dès
   la coche : ils dépendent de fsc_requis côté dossier, pas de l'état du
   formulaire. En création (_dossierEditId null) il n'y a rien à enregistrer,
   la valeur part avec le POST. */
let _dossierEditId=null;
let _planningNeedsReload=false;

function onFscRequisChange(){
  const chk=document.getElementById("fsc-requis-chk");
  const wrap=document.getElementById("fsc-type-wrap");
  if(!chk||!wrap) return;
  wrap.style.display=chk.checked?"block":"none";
  persistFscDepuisModale();
}

function onFscTypeRequisChange(){
  persistFscDepuisModale();
}

function refreshFscHeaderButtons(id){
  const host=document.getElementById("dossier-fsc-hdr");
  if(!host) return;
  const e=S.entries.find(x=>x.id===id);
  if(!e) return;
  host.innerHTML=fscRapportBtnHtml(e)+fscPrintBtnHtml(id,e);
}

async function persistFscDepuisModale(){
  const id=_dossierEditId;
  if(!id||!CAN_EDIT) return;
  const chk=document.getElementById("fsc-requis-chk");
  if(!chk) return;
  const e=S.entries.find(x=>x.id===id);
  if(!e) return;
  const on=!!chk.checked;
  const typ=on?(document.getElementById("fsc-type-requis")?.value||FSC_CLAIM_DEFAUT):"";
  const prevRequis=Number(e.fsc_requis===true?1:(e.fsc_requis||0));
  const prevType=e.fsc_type_requis||"";
  const nextRequis=on?1:0;
  if(prevRequis===nextRequis && prevType===typ) return;

  // Mise à jour optimiste : les boutons d'en-tête suivent la case sans latence.
  e.fsc_requis=nextRequis;
  e.fsc_type_requis=typ;
  refreshFscHeaderButtons(id);
  try{
    const payload={fsc_requis:nextRequis,fsc_type_requis:typ};
    // Le PUT réécrit dos_rvgi à partir du body : on le renvoie tel quel pour
    // ne pas l'effacer au passage.
    if(e.dos_rvgi) payload.dos_rvgi=e.dos_rvgi;
    await api(`/machines/${MID}/entries/${id}`,{method:"PUT",body:JSON.stringify(payload)});
    (S.timeline||[]).forEach(s=>{
      if((s.entry_id||0)===id){ s.fsc_requis=nextRequis; s.fsc_type_requis=typ; }
    });
    // Le planning derrière la modale (pastille FSC, anneau du créneau) est
    // rafraîchi à la fermeture : re-render immédiat = modale détruite.
    _planningNeedsReload=true;
    showToast(on?"Certification FSC enregistrée.":"Certification FSC retirée.","success");
  }catch(err){
    e.fsc_requis=prevRequis;
    e.fsc_type_requis=prevType;
    chk.checked=prevRequis===1;
    const wrap=document.getElementById("fsc-type-wrap");
    if(wrap) wrap.style.display=prevRequis===1?"block":"none";
    refreshFscHeaderButtons(id);
    showToast(apiErrorMessage(err,"Enregistrement de la certification FSC impossible."),"danger");
  }
}

/* Dossier annule par un operateur depuis MyProd : le badge n'apparait que
   tant que le dossier est reparti en attente (aucune saisie reelle en cours).
   Le motif reste consultable dans le tooltip et la modal d'edition. */
function isAnnuleEntry(e){
  if(!e) return false;
  if(!(e.annule_le||"").toString().trim()) return false;
  if(e.statut==="termine") return false;
  const r=e.statut_reel||"reellement_en_attente";
  return r==="reellement_en_attente";
}
/* Relance après annulation, pas encore replacée : cadre rouge clignotant et
   mention « Ajout auto ». Tout tombe dès que « À placer au planning » est
   décoché (le serveur éteint annulation_a_revoir au même moment). */
function isRelanceAnnulation(e){
  return !!e && Number(e.annulation_a_revoir||0)===1 && Number(e.a_placer||0)===1 && e.statut!=="termine";
}
function relanceAnnulationHtml(e,cls){
  if(!isRelanceAnnulation(e)) return "";
  return `<span class="${cls||"line-relance"}" title="${escAttr(annuleTitle(e))}">Ajout auto suite à annulation dossier</span>`;
}
function annuleTitle(e){
  if(!e) return "";
  const nb=Number(e.annule_count||0);
  let t="Dossier annule en production";
  if(nb>1) t+=" ("+nb+" fois)";
  if((e.annule_motif||"").trim()) t+=" — "+e.annule_motif;
  if((e.annule_par||"").trim()) t+=" (par "+e.annule_par+")";
  return t;
}
function annuleBadgeHtml(e){
  // Passage annulé resté au planning (créneau terminé, marqué annulé) : même
  // badge, sans le contour des dossiers repartis en attente.
  const passageAnnule = !!e && e.statut==="termine" && !!(e.annule_le||"").toString().trim();
  if(!isAnnuleEntry(e) && !passageAnnule) return "";
  const nb=Number(e.annule_count||0);
  const lbl=nb>1?("Annulé ×"+nb):"Annulé";
  return `<span class="badge-annule" title="${escAttr(annuleTitle(e))}">${lbl}</span>`;
}
// Source unique des claims FSC exigibles sur un dossier, injectée depuis
// config.py (FSC_CLAIMS_REQUERABLES). Ne jamais réintroduire de liste en dur
// ici : c'est exactement ce qui avait fait disparaître fsc_mix_credit.
const FSC_REQ_OPTIONS=__FSC_REQ_OPTIONS__;
const FSC_CLAIM_DEFAUT="__FSC_CLAIM_DEFAUT__";
const FSC_REQ_CODES=FSC_REQ_OPTIONS.map(o=>o[0]);
const FSC_REQ_LABELS=Object.fromEntries(FSC_REQ_OPTIONS);

// ── Transport réservé ───────────────────────────────────────────────────────
// Le camion n'apparaît que sur les dossiers réellement contraints : un départ
// à venir d'au moins le seuil de palettes réglé dans Paramètres. En dessous,
// le planning ne change pas — c'est la règle décidée avec SIFA, pas un oubli.
function trFmtDate(iso){
  const s=String(iso||"").trim();
  if(s.length<10) return s;
  return s.slice(8,10)+"/"+s.slice(5,7)+"/"+s.slice(0,4);
}
function trFmtHeure(h){
  const v=Number(h);
  if(!isFinite(v)) return "";
  const hh=Math.floor(v), mm=Math.round((v-hh)*60);
  return mm?(hh+"h"+String(mm).padStart(2,"0")):(hh+"h");
}
function trCouleur(t){
  const s=(t&&t.tension)||"ok";
  return s==="depasse"?"var(--danger)":(s==="juste"?"var(--warn)":"var(--success)");
}
function trLibelle(t){
  if(!t) return "";
  const transp=(t.transporteur||"").trim()||"transporteur non précisé";
  const pal=(t.palettes!=null)?(" · "+Number(t.palettes).toLocaleString("fr-FR")+" palettes"):"";
  return "Transport réservé — "+transp+" · enlèvement le "+trFmtDate(t.date_enlevement)
       +" avant "+trFmtHeure(t.heure_limite)+pal;
}
// Le cadenas n'apparaît que dans la fenêtre de gel — donc rarement, et
// toujours sur les dossiers qu'il ne faut plus tirer. Un repère permanent sur
// tous les dossiers avec camion n'apprendrait rien à personne.
function gelLibelle(g){
  const transp=(g.transporteur||"").trim();
  const h=Number(g.gel_heures);
  const fenetre=isFinite(h)?(" (H-"+String(h).replace(/[.,]0$/,"")+")"):"";
  return "Dossier gelé"+fenetre+" — enlèvement le "+trFmtDate(g.date_enlevement)
    +(transp?(" · "+transp):"")+". Le repousser demande un motif.";
}
/* Dossier qui contredit son OF (produit, délai, laize, format) : pastille
   « OF » rouge sur le créneau, le détail au survol ; le panneau OF du
   dossier propose de reporter les valeurs (26/11/2026). */
function concBadgeHtml(s){
  const c=(S.concordance||{})[String(s&&(s.entry_id||s.id))];
  if(!c||!(c.ecarts||[]).length) return "";
  const tip="Écart avec l'OF "+(c.of_numero||"")+" : "+c.ecarts.map(e=>e.libelle+" "+e.avant+" (dossier) / "+e.apres+" (OF)").join(" · ");
  return `<span class="slot-conc" title="${escAttr(tip)}"`
    +` style="display:inline-flex;align-items:center;color:var(--danger);background:var(--card);border:1px solid var(--danger);`
    +`border-radius:6px;padding:0 5px;margin:0 4px 0 6px;font-size:10px;font-weight:800;vertical-align:middle;line-height:15px">OF</span>`;
}
/* Notes produit signalées au planning (15/12/2026) : une production qui a
   posé problème (réclamation client, défaut) le rappelle sur chaque dossier
   à produire de la même référence produit. Les notes s'écrivent dans
   MyProd › Fiches techniques ou la mémoire produit, avec photos et documents ;
   le planning ne fait que les montrer. */
function alertesProduit(s){
  if(!s) return [];
  if(Array.isArray(s.alertes_produit)) return s.alertes_produit;
  // Ligne de la liste des dossiers (S.entries) : les notes sont portées par
  // le créneau de la frise, retrouvé par l'id du dossier.
  if(s.id!=null&&!s.entry_id){
    const sl=(S.timeline||[]).find(x=>x&&x.entry_id===s.id);
    if(sl&&Array.isArray(sl.alertes_produit)) return sl.alertes_produit;
  }
  return [];
}
function refProduitNorm(s){
  if(s&&s.ref_produit_norm) return s.ref_produit_norm;
  const sl=s&&s.id!=null?(S.timeline||[]).find(x=>x&&x.entry_id===s.id):null;
  return (sl&&sl.ref_produit_norm)||"";
}
function lienNotesProduit(s){
  return "/prod?produit="+encodeURIComponent(refProduitNorm(s))+"&produit_onglet=savoirs";
}
function alerteBadgeHtml(s){
  const a=alertesProduit(s);
  if(!a.length) return "";
  const tip="À savoir sur ce produit : "+a.map(n=>(n.type_label||"Note")+" — "+String(n.texte||"").slice(0,120)).join(" · ");
  const ico='<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>';
  return `<span class="slot-alerte" title="${escAttr(tip)}"`
    +` style="display:inline-flex;align-items:center;gap:2px;color:var(--danger);background:var(--card);border:1px solid var(--danger);`
    +`border-radius:6px;padding:1px 4px;margin:0 4px 0 6px;font-size:10px;font-weight:800;vertical-align:middle;line-height:13px">${ico}${a.length>1?a.length:""}</span>`;
}
/* `avecLien` : dans une fenêtre cliquable (dossier, résumé), un lien ouvre
   les notes complètes avec leurs photos ; l'infobulle de survol n'en a pas. */
function alerteTipHtml(s,avecLien){
  const a=alertesProduit(s);
  if(!a.length) return "";
  const date=iso=>{ const t=String(iso||""); return t.length>=10?t.slice(8,10)+"/"+t.slice(5,7)+"/"+t.slice(0,4):""; };
  const blocsHtml=a.map(n=>{
    const txt=String(n.texte||"");
    const court=avecLien||txt.length<=260?txt:txt.slice(0,260)+"…";
    const meta=[n.type_label||"Note",n.auteur,date(n.created_at),
      n.no_dossier_source?"dossier "+n.no_dossier_source:"",
      n.nb_pieces?(n.nb_pieces+" pièce"+(n.nb_pieces>1?"s":"")+" jointe"+(n.nb_pieces>1?"s":"")):""].filter(Boolean).join(" · ");
    return `<div class="n"><div class="t">${escHtml(court)}</div><div class="m">${escHtml(meta)}</div></div>`;
  }).join("");
  const ref=refProduitNorm(s);
  const lien=avecLien&&ref
    ?`<div style="margin-top:6px"><a href="${escAttr(lienNotesProduit(s))}" target="_blank" rel="noopener">Voir les notes et photos ↗</a></div>`:"";
  return `<div class="tip-alerte"><span class="k">À savoir sur ce produit${ref?" · "+escHtml(ref):""}</span>${blocsHtml}${lien}</div>`;
}
/* La pastille « OF » rouge expliquée dans l'infobulle (retour du 07/12/2026) :
   comme le cadenas, son title ne s'affichait jamais sous l'infobulle. */
function concTipHtml(s){
  const c=(S.concordance||{})[String(s&&(s.entry_id||s.id))];
  if(!c||!(c.ecarts||[]).length) return "";
  const lignes=c.ecarts.map(e=>`<tr><td class="l">${escHtml(e.libelle||"")}</td>`
    +`<td>${escHtml(e.avant==null||e.avant===""?"—":String(e.avant))}</td>`
    +`<td class="of">${escHtml(e.apres==null||e.apres===""?"—":String(e.apres))}</td></tr>`).join("");
  return `<div class="tip-conc"><span class="k">Écart avec l'OF${c.of_numero?" "+escHtml(c.of_numero):""}</span>`
    +`<table><tr><td></td><td class="l">Dossier</td><td class="l">OF</td></tr>${lignes}</table>`
    +`<div style="margin-top:4px;font-size:11px;color:var(--muted)">Le panneau OF du dossier propose de reporter les valeurs de l'OF.</div></div>`;
}
/* Le cadenas expliqué dans l'infobulle du dossier (retour du 07/12/2026) :
   au survol du créneau, son title seul ne s'affichait jamais. */
function gelTipHtml(s){
  const g=s&&s.gel;
  if(!g) return "";
  const transp=(g.transporteur||"").trim();
  const h=Number(g.gel_heures);
  const fenetre=isFinite(h)?("à moins de "+String(h).replace(/[.,]0$/,"")+" h de l'enlèvement"):"proche de l'enlèvement";
  return `<div class="tip-gel"><span class="k">Dossier gelé</span>`
    +`Le camion part le ${escHtml(trFmtDate(g.date_enlevement))}${transp?" ("+escHtml(transp)+")":""} : le dossier est ${escHtml(fenetre)}. `
    +`Le repousser ou le déplacer demande désormais un motif, pour ne pas manquer le départ.</div>`;
}
function gelBadgeHtml(s){
  const g=s&&s.gel;
  if(!g) return "";
  const cad='<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>';
  return `<span class="slot-gel" title="${escAttr(gelLibelle(g))}"`
    +` style="display:inline-flex;align-items:center;justify-content:center;`
    +`color:var(--warn);background:var(--card);border:1px solid var(--warn);border-radius:6px;`
    +`padding:2px 5px;margin:0 4px 0 6px;vertical-align:middle;line-height:0">${cad}</span>`;
}
function transportBadgeHtml(s){
  const t=s&&s.transport;
  if(!t) return "";
  const col=trCouleur(t);
  const id=Number(t.depart_id)||0;
  // Pastille posée sur le fond de carte, pas sur la couleur du créneau : les
  // slots sont pastel et changent de teinte à chaque dossier, une icône
  // simplement colorée s'y noyait. Fond neutre + contour et camion à la
  // couleur de tension = lisible sur n'importe quel créneau, dans les deux
  // thèmes, sans une seule couleur codée en dur.
  const camion='<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1 3h13v13H1z"/><path d="M14 8h4l3 3v5h-7z"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="19" r="2"/></svg>';
  const clic=id?` onclick="event.stopPropagation();ouvrirDepartExpe(${id})"`:"";
  return `<span class="slot-camion" title="${escAttr(trLibelle(t))}"${clic}`
    +` style="display:inline-flex;align-items:center;justify-content:center;`
    +`color:${col};background:var(--card);border:1px solid ${col};border-radius:6px;`
    +`padding:2px 5px;margin:0 4px 0 8px;vertical-align:middle;line-height:0;`
    +`${id?'cursor:pointer;':''}">${camion}</span>`;
}
// Le départ s'ouvre dans MyExpé, onglet Départs programmés, modale déjà ouverte
// sur la ligne concernée. Nouvel onglet : le planificateur ne perd pas sa vue.
function ouvrirDepartExpe(departId){
  if(!departId) return;
  window.open("/expe?depart="+encodeURIComponent(departId)+"#suivi_departs","_blank","noopener");
}

/* Produit spécial : pastille « Spécial » sur le dossier, la nature au survol. */
function psBadgeHtml(e){
  if(!e||e.typologie_id==null) return "";
  const t=(S.typologies||[]).find(x=>String(x.id)===String(e.typologie_id));
  const title="Produit spécial"+(t?" · "+t.libelle:"");
  return `<span title="${escAttr(title)}" style="background:var(--accent);color:var(--bg);font-size:10px;font-weight:700;padding:1px 5px;border-radius:4px;margin-left:4px;vertical-align:middle">Spécial</span>`;
}

function fscBadgeHtml(e){
  if(!e||!(e.fsc_requis===1||e.fsc_requis===true)) return "";
  const typeLbl=fscTypeRequisLabel(e.fsc_type_requis);
  const title="Certification FSC requise"+(typeLbl?" — "+typeLbl:"");
  return `<span title="${escAttr(title)}" style="background:var(--accent-bg);color:var(--accent);font-size:10px;font-weight:700;padding:1px 5px;border-radius:4px;margin-left:4px;vertical-align:middle">FSC</span>`;
}

function fscTypeRequisLabel(t){
  const typ=(t||"").trim();
  return FSC_REQ_LABELS[typ]||typ;
}

// ── Rattachement RVGI du dossier ────────────────────────────────────────────
// Le « Numéro d'OF » d'un dossier EST un numéro de commande RVGI. Le champ
// cherche donc dans RVGI pendant qu'on le tape — pas un bouton à côté : le
// geste attendu est de taper le numéro, il devait rattacher tout seul.
//
// La saisie libre reste possible, et « Commande introuvable » n'apparaît que
// lorsqu'il n'y a rien à proposer. Le miroir a jusqu'à douze heures de retard :
// une commande passée ce matin n'y est pas, et ce n'est pas une faute.
let _rvgiEnAttente=null;   // sélection faite avant que le dossier existe

function rvgiBrancherChamp(){
  const champ=document.getElementById('f-of');
  if(!champ||!window.MysRvgiPicker||champ.dataset.rvgiPret)return;
  champ.dataset.rvgiPret='1';
  const lireId=()=>{const v=(champ.getAttribute('data-entry')||'').trim();return v?Number(v):null;};
  MysRvgiPicker.attacher(champ,{
    mode:'commande', objet:'dossier', objetId:lireId,
    // On ne réécrit jamais un numéro déjà saisi : c'est la clé que le reste
    // de MySifa joint en texte.
    remplir:!champ.value.trim(),
    onChange:(res)=>{
      rvgiInjecterProduit(res);
      if(res.enregistre){
        MysRvgiPicker.resume(document.getElementById('f-of-res'),'dossier',lireId(),null,rvgiOptsResume());
      }else{
        _rvgiEnAttente={lignes:res.lignes||[],etat:res.etat||null};
        rvgiPeindreEnAttente(_rvgiEnAttente);
      }
    },
    onErreur:(e)=>showToast(e.message||"Rattachement impossible.","danger")
  });
}

// Ce que RVGI sait déjà du produit, versé dans la fiche.
//
// Deux règles, et elles ne se négocient pas :
//
// 1. **On ne remplit que le vide.** Ce qui a été tapé gagne toujours contre ce
//    que l'ERP propose — un OF corrigé à la main l'a été pour une raison, et
//    l'écraser en silence ferait produire le mauvais format.
// 2. **On ne remplit que si le produit est unique.** Deux articles différents
//    dans la sélection n'ont ni la même laize ni le même format : le sélecteur
//    ne renvoie alors aucun produit, et on ne devine pas.
//
// Laize et machine viennent de la fiche de fabrication, qui n'existe que pour
// un article commandé sur trois. Le champ reste vide dans ce cas : c'est
// l'état réel de RVGI, pas un oubli de notre part.
function rvgiInjecterProduit(res){
  const p=res&&res.produit;
  const remplis=[];
  const poser=(id,val,label)=>{
    const el=document.getElementById(id);
    if(!el||val==null||val==='')return;
    if(String(el.value||'').trim()!=='')return;   // jamais par-dessus une saisie
    el.value=String(val);
    remplis.push(label);
  };
  if(res&&res.client)poser('f-cli',res.client,'client');
  if(p){
    poser('f-rp',p.article,'réf produit');
    poser('f-laize',p.laize,'laize');
    poser('f-fl',p.largeur,'largeur');
    poser('f-fh',p.hauteur,'hauteur');
  }
  if(remplis.length&&typeof showToast==='function'){
    showToast('Repris de RVGI : '+remplis.join(', ')+'.','success');
  }
}

function rvgiPeindreEnAttente(res){
  const z=document.getElementById('f-of-res');
  if(!z)return;
  const n=(res.lignes||[]).length;
  z.className='mrp-res';
  z.innerHTML=n
    ? '<span class="e partiel">à enregistrer</span><span>'+n+' pièce'+(n>1?'s':'')+
      ' RVGI — rattachée'+(n>1?'s':'')+' à la création du dossier</span>'
    : '<span class="e a_rattacher">à rattacher</span><span>commande introuvable — le dossier ira dans la liste à traiter</span>';
}

// Après la création d'un dossier : on pose ce qui avait été choisi avant
// qu'il ait un id. Un échec ici ne doit pas faire croire que le dossier n'a
// pas été créé — il l'a été.
async function rvgiPoserEnAttente(nouvelId){
  if(!_rvgiEnAttente||!nouvelId)return;
  const paquet=_rvgiEnAttente;_rvgiEnAttente=null;
  try{
    await apiAbs('/api/rvgi/rattachements',{method:'POST',body:JSON.stringify({
      objet:'dossier',objet_id:Number(nouvelId),
      lignes:paquet.lignes||[],etat:paquet.etat||null})});
  }catch(e){
    showToast("Dossier créé, mais le rattachement RVGI n'a pas été enregistré. "+
              "Rouvre le dossier pour le refaire.","danger");
  }
}

// Une commande rattachée par erreur se détache depuis le résumé (croix sur
// chaque pièce). Le planning derrière la modale est rechargé à la fermeture.
function rvgiOptsResume(){
  return {
    detacher:true,
    onChange:(r)=>{
      _planningNeedsReload=true;
      showToast(r.detache==='tout'?"Commandes détachées.":"Commande "+r.detache+" détachée.","success");
    },
    onErreur:(e)=>showToast(e.message||"Détachement impossible.","danger")
  };
}

function rvgiRafraichirResume(entryId){
  rvgiBrancherChamp();
  if(!window.MysRvgiPicker)return;
  const z=document.getElementById('f-of-res');
  if(!z)return;
  if(entryId)MysRvgiPicker.resume(z,'dossier',entryId,null,rvgiOptsResume());
  else if(_rvgiEnAttente)rvgiPeindreEnAttente(_rvgiEnAttente);
  else z.innerHTML='';
}

/* Produit spécial (Test, Nouveau client…) : référentiel de Paramètres ›
   Atelier › Produits spéciaux (table planning_typologies). « Non » par défaut.
   Le conducteur le voit en bandeau dans Saisie Prod. Une typologie désactivée
   n'est plus proposée, sauf au dossier qui la porte déjà. Tant que la liste
   n'est pas chargée, le champ n'est pas envoyé : un enregistrement fait trop
   tôt ne remet pas le produit spécial à « Non ». */
function typoOptionsHtml(cur){
  const curS=cur==null?"":String(cur);
  const liste=(S.typologies||[]).filter(t=>t.actif||String(t.id)===curS);
  return '<option value="">Non</option>'+liste.map(t=>
    `<option value="${t.id}" ${String(t.id)===curS?"selected":""}>${escHtml(t.libelle)}</option>`).join("");
}
async function chargerTypologies(){
  try{
    const d=await apiAbs("/api/planning/typologies");
    S.typologies=(d&&d.typologies)||[];
  }catch(e){return;}
  const sel=document.getElementById("f-typo");
  if(sel){const v=sel.dataset.cur!=null?sel.dataset.cur:sel.value;sel.innerHTML=typoOptionsHtml(v||null);}
}

function dossierFields(numero_of,client,ref_produit,laize,date_livraison,commentaire,exigences_production,fl,fh,dur,statut,showStatut,aPlacer=1,fscRequis=0,fscType="",deptLivraison="",priseRdv=0,dlImposee=0,valide=0,etiqParCarton=null,entryId=null,pourRepiquage=0,repSourceId=null,typologieId=null){
  const fscOn=fscRequis===1||fscRequis===true;
  const fscTyp=(fscType&&FSC_REQ_CODES.includes(fscType))?fscType:FSC_CLAIM_DEFAUT;
  const rdvOn=priseRdv===1||priseRdv===true;
  const dlImpOn=dlImposee===1||dlImposee===true;
  const valideOn=valide===1||valide===true;
  const dlVal=/^\d{4}-\d{2}-\d{2}$/.test(date_livraison)?date_livraison:"";
  // Le HTML rendu ici est injecté par l'appelant juste après, de façon
  // synchrone : un timeout à 0 suffit pour brancher le champ, et évite de
  // toucher aux cinq endroits qui construisent cette modale.
  setTimeout(()=>{rvgiBrancherChamp();if(entryId)rvgiRafraichirResume(entryId);},0);
  return`
    <div class="dossier-sections">
      <div class="dossier-section">
        <span class="dossier-section-label">Informations générales</span>
        <div class="fd"><label>Numéro d'OF</label>
          <input id="f-of" value="${escAttr(numero_of)}" placeholder="Tape un n° de commande, un client, un article…"
                 data-entry="${entryId==null?'':escAttr(String(entryId))}">
          <div id="f-of-res" class="mrp-res"></div>
        </div>
        <div class="fd"><label>Client</label><input id="f-cli" value="${escAttr(client)}" placeholder="Nom du client"></div>
        <div class="fd"><label>Durée (${MIND}–${MAXD}h)</label>
          <input type="number" id="f-dur" min="${MIND}" max="${MAXD}" step="0.25" value="${dur}" oninput="document.getElementById('f-dur-fill').style.width=((Math.max(${MIND},Math.min(${MAXD},+this.value||${MIND}))-${MIND})/(${MAXD}-${MIND})*100)+'%'">
          <div class="dur-b"><div class="dur-f" id="f-dur-fill" style="width:${durBar(dur)}"></div></div>
        </div>
        ${showStatut?`<div class="fd"><label>Statut</label><select id="f-stat">
          <option value="attente" ${statut==="attente"?"selected":""}>En attente</option>
          <option value="en_cours" ${statut==="en_cours"?"selected":""}>En cours</option>
          <option value="termine" ${statut==="termine"?"selected":""}>Terminé</option>
        </select></div>`:""}
        <div class="fd"><label>Produit spécial</label><select id="f-typo" data-cur="${typologieId==null?"":escAttr(String(typologieId))}">${typoOptionsHtml(typologieId)}</select></div>
        <div class="fd">
          <div style="display:flex;flex-wrap:wrap;gap:18px;align-items:center">
            <label class="dossier-check-lbl" style="margin:0">
              <input type="checkbox" id="f-aplacer" ${aPlacer?"checked":""} style="width:16px;height:16px;accent-color:var(--accent);cursor:pointer">
              À placer au planning
            </label>
            <label class="dossier-check-lbl" style="margin:0">
              <input type="checkbox" id="f-valide" ${valideOn?"checked":""} style="width:16px;height:16px;accent-color:var(--success);cursor:pointer">
              Dossier validé
            </label>
          </div>
          ${aPlacer?`<div style="margin-top:6px;font-size:11.5px;color:var(--muted);line-height:1.45">En fin de file, à positionner : glissez le dossier à sa place dans la liste ou sur la timeline, puis décochez « À placer au planning ». Il garde la position choisie.</div>`:""}
        </div>
      </div>
      <div class="dossier-section">
        <span class="dossier-section-label">Fiche produit</span>
        <div class="dossier-fgrid dossier-fgrid--2">
          <div class="fd"><label>Réf produit</label><input id="f-rp" value="${escAttr(ref_produit)}" placeholder="REF-PROD"></div>
          <div class="fd"><label>Laize (mm)</label><input type="number" id="f-laize" value="${escAttr(laize)}" placeholder="510"></div>
          <div class="fd"><label>Largeur (mm)</label><input type="number" id="f-fl" value="${escAttr(fl)}" placeholder="100"></div>
          <div class="fd"><label>Hauteur (mm)</label><input type="number" id="f-fh" value="${escAttr(fh)}" placeholder="70"></div>
          ${machineKey()==="REP"?`<div class="fd fd--full">
            <label>Étiquettes par carton (Repiquage)</label>
            <input type="number" id="f-epc" min="1" step="1" value="${etiqParCarton!=null?escAttr(String(etiqParCarton)):''}" placeholder="Ex : 240">
            <span style="font-size:11px;color:var(--muted);display:block;margin-top:4px">Paramétrage utilisé par la saisie de production Repiquage pour compter les cartons. Laisser vide si non concerné.</span>
          </div>`:""}
          <div class="fd fd--full">
            <span class="dossier-sub-lbl">Certification FSC</span>
            <div style="display:flex;align-items:center;gap:12px">
              <input type="checkbox" id="fsc-requis-chk" ${fscOn?"checked":""} onchange="onFscRequisChange()" style="width:16px;height:16px;accent-color:var(--accent);cursor:pointer">
              <label for="fsc-requis-chk" class="dossier-check-lbl" style="margin:0">Certification FSC requise sur ce dossier</label>
            </div>
            <div id="fsc-type-wrap" style="display:${fscOn?"block":"none"};margin-top:8px">
              <label class="dossier-sub-lbl" style="margin-bottom:4px">Type requis</label>
              <select id="fsc-type-requis" class="form-sel" style="width:100%" onchange="onFscTypeRequisChange()">
                ${FSC_REQ_OPTIONS.map(([v,lbl])=>`<option value="${escAttr(v)}" ${fscTyp===v?"selected":""}>${escHtml(lbl)}</option>`).join("")}
              </select>
            </div>
          </div>
        </div>
      </div>
      <div class="dossier-section">
        <span class="dossier-section-label">Livraison</span>
        <div class="dossier-fgrid dossier-fgrid--2">
          <div class="fd"><label>Date de livraison</label><input type="date" id="f-dl" value="${escAttr(dlVal)}"></div>
          <div class="fd"><label>Département de livraison</label><input id="f-dept" value="${escAttr(deptLivraison)}" placeholder="Ex : 75, 69, Rhône…"></div>
          <div class="fd fd--full">
            <div style="display:flex;flex-wrap:wrap;gap:18px;align-items:center">
              <label class="dossier-check-lbl" style="margin:0">
                <input type="checkbox" id="f-rdv" ${rdvOn?"checked":""} style="width:16px;height:16px;accent-color:var(--accent);cursor:pointer">
                Prendre un Rendez-Vous
              </label>
              <label class="dossier-check-lbl" style="margin:0">
                <input type="checkbox" id="f-dl-imp" ${dlImpOn?"checked":""} style="width:16px;height:16px;accent-color:var(--danger);cursor:pointer">
                Date de livraison imposée
              </label>
            </div>
          </div>
        </div>
      </div>
      ${repiquageSection(entryId,pourRepiquage,repSourceId)}
      <div class="dossier-section">
        <span class="dossier-section-label">Particularités et commentaires</span>
        <div class="fd"><label>Commentaire</label><input id="f-com" value="${escAttr(commentaire)}" placeholder="Bobine, contraintes, etc."></div>
        <div class="fd"><label>Exigences de production</label><textarea id="f-exig" class="dossier-ta" rows="2" placeholder="Consignes impératives pour l'atelier (visibles en priorité sur la timeline)">${escHtml(exigences_production||"")}</textarea></div>
      </div>
    </div>`
}

// Repiquage dans le formulaire du dossier :
// - poste d'impression : la case « Prod pour repiquage » (les étiquettes
//   attendent un repiquage pour la même commande) ;
// - poste de repiquage (machines.type) : la production d'origine, choisie
//   parmi les dossiers cochés, la plus probable d'abord (même dossier, même
//   article), chargée par /api/planning/repiquage/sources.
function repiquageSection(entryId,pourRepiquage,repSourceId){
  if(machineKey()==="REP"){
    setTimeout(()=>chargerSourcesRepiquage(entryId,repSourceId),0);
    return `<div class="dossier-section">
        <span class="dossier-section-label">Repiquage</span>
        <div class="fd fd--full">
          <label for="f-rep-src">Production d'origine</label>
          <select id="f-rep-src" class="form-sel" style="width:100%" data-actuelle="${repSourceId!=null?escAttr(String(repSourceId)):''}">
            <option value="">Chargement…</option>
          </select>
          <span style="font-size:11px;color:var(--muted);display:block;margin-top:4px">Le dossier d'impression dont ce repiquage surimprime les étiquettes. Seuls les dossiers cochés « Prod pour repiquage » sont proposés.</span>
        </div>
      </div>`;
  }
  const on=pourRepiquage===1||pourRepiquage===true;
  return `<div class="dossier-section">
      <span class="dossier-section-label">Repiquage</span>
      <label class="dossier-check-lbl" style="margin:0">
        <input type="checkbox" id="f-pour-rep" ${on?"checked":""} style="width:16px;height:16px;accent-color:var(--accent);cursor:pointer">
        Prod pour repiquage — les étiquettes seront repiquées avant de partir
      </label>
    </div>`;
}
async function chargerSourcesRepiquage(entryId,actuelle,essai=0){
  const sel=document.getElementById("f-rep-src");
  // La fenêtre est posée dans la page après la construction du formulaire :
  // on attend le champ (au plus ~2 s) au lieu de le manquer.
  if(!sel){ if(essai<40) setTimeout(()=>chargerSourcesRepiquage(entryId,actuelle,essai+1),50); return; }
  try{
    const r=await fetch("/api/planning/repiquage/sources"+(entryId?"?entry_id="+encodeURIComponent(entryId):""),{credentials:"include"});
    const d=r.ok?await r.json():{sources:[]};
    if(!document.body.contains(sel))return;
    const st={attente:"en attente",en_cours:"en cours",termine:"terminé"};
    sel.innerHTML="";
    const vide=document.createElement("option");vide.value="";vide.textContent="— Aucune production d'origine —";sel.appendChild(vide);
    (d.sources||[]).forEach(x=>{
      const o=document.createElement("option");
      o.value=String(x.id);
      o.textContent=[(x.reference||"Dossier "+x.id),x.machine,x.ref_produit,x.client,st[x.statut]||x.statut].filter(Boolean).join(" · ")
        +(x.meme_reference?" · même dossier":x.meme_article?" · même article":"")
        +(x.deja_repique?" · déjà repiqué":"");
      if(actuelle!=null&&String(actuelle)===String(x.id))o.selected=true;
      sel.appendChild(o);
    });
    if(!(d.sources||[]).length){vide.textContent="Aucune production cochée « pour repiquage »";}
  }catch(e){sel.innerHTML='<option value="">Liste indisponible</option>';}
}

function getFormData(withStatut){
  const d={
    numero_of:(document.getElementById("f-of").value||"").trim(),
    client:document.getElementById("f-cli").value||"",
    ref_produit:document.getElementById("f-rp").value||"",
    format_l:parseFloat(document.getElementById("f-fl").value)||null,
    format_h:parseFloat(document.getElementById("f-fh").value)||null,
    laize:parseFloat(document.getElementById("f-laize").value)||null,
    date_livraison:document.getElementById("f-dl").value||"",
    commentaire:document.getElementById("f-com").value||"",
    exigences_production:(document.getElementById("f-exig")?.value||"").trim(),
    duree_heures:Math.max(MIND,Math.min(MAXD,parseFloat(document.getElementById("f-dur").value)||8)),
    a_placer:document.getElementById("f-aplacer")?.checked?1:0,
    valide:document.getElementById("f-valide")?.checked?1:0,
    departement_livraison:(document.getElementById("f-dept")?.value||"").trim(),
    prise_rdv:document.getElementById("f-rdv")?.checked?1:0,
    ...(document.getElementById("f-typo")&&S.typologies?{typologie_id:document.getElementById("f-typo").value?parseInt(document.getElementById("f-typo").value,10):null}:{}),
    ...(document.getElementById("f-pour-rep")?{pour_repiquage:document.getElementById("f-pour-rep").checked?1:0}:{}),
    ...(document.getElementById("f-rep-src")&&document.getElementById("f-rep-src").options.length>0&&document.getElementById("f-rep-src").options[0].textContent!=="Chargement…"
      ?{repiquage_source_id:document.getElementById("f-rep-src").value?parseInt(document.getElementById("f-rep-src").value,10):null}:{}),
    date_livraison_imposee:document.getElementById("f-dl-imp")?.checked?1:0,
    etiquettes_par_carton:(()=>{
      const v=document.getElementById("f-epc")?.value;
      if(v==null||String(v).trim()==='')return null;
      const n=parseInt(String(v).trim(),10);
      return (Number.isFinite(n)&&n>0)?n:null;
    })(),
  };
  const fscChk=document.getElementById("fsc-requis-chk");
  const fscOn=!!(fscChk&&fscChk.checked);
  d.fsc_requis=fscOn?1:0;
  d.fsc_type_requis=fscOn?(document.getElementById("fsc-type-requis")?.value||FSC_CLAIM_DEFAUT):"";
  if(withStatut)d.statut=document.getElementById("f-stat").value;
  return d;
}

let _addTab='manual';
let _addOfFile=null,_addOfParsed=null,_addOfParsing=false;
/* Pré-remplissage venu d'un OF déjà enregistré dans MySifa (bouton « Créer
   directement un dossier de prod » de MyProd). Différent de _addOfParsed, qui
   est la lecture d'un PDF déposé à l'instant : ici l'OF EXISTE, on connaît son
   id, ses commandes rattachées et sa fiche technique. */
let _addPrefill=null;

function addOfDelaiToDateInput(raw){
  const s=(raw!=null?String(raw):'').trim();
  const m=s.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
  if(m) return `${m[3]}-${String(m[2]).padStart(2,'0')}-${String(m[1]).padStart(2,'0')}`;
  return /^\d{4}-\d{2}-\d{2}$/.test(s)?s:'';
}

function dossierFieldsFromOfParsed(p){
  const numero=(p.of_numero!=null?String(p.of_numero):'').trim();
  const ref=(p.reference!=null?String(p.reference):'').trim();
  const laize=p.laize!=null?String(p.laize):'';
  let fl='',fh='';
  const fmt=(p.format!=null?String(p.format):'').trim();
  const fm=fmt.match(/(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)/i);
  if(fm){ fl=fm[1].replace(',','.'); fh=fm[2].replace(',','.'); }
  const dl=addOfDelaiToDateInput(p.delai_client);
  const com=[p.matiere,p.conditionnement].filter(Boolean).map(x=>String(x).trim()).join(' — ');
  return dossierFields(numero,'',ref,laize,dl,com,'',fl,fh,8,'attente',false);
}

function renderAddModalBody(){
  if(_addTab==='manual'){
    const p=_addPrefill&&_addPrefill.dossier;
    if(p){
      return dossierFields(p.numero_of||'',p.client||'',p.ref_produit||'',
        p.laize!=null?String(p.laize):'',p.date_livraison||'',p.commentaire||'','',
        p.format_l!=null?String(p.format_l):'',p.format_h!=null?String(p.format_h):'',
        8,'attente',false,p.a_placer==null?1:p.a_placer,0,'','',0,0,0,
        p.etiquettes_par_carton==null?null:p.etiquettes_par_carton,null);
    }
    return dossierFields('','','','','','','','','',8,'attente',false);
  }
  if(_addOfParsing){
    return `<div style="padding:32px 16px;text-align:center;color:var(--muted);font-size:13px">Analyse en cours…</div>`;
  }
  if(!_addOfParsed){
    return `<div class="of-dropzone" id="add-of-dropzone"
      onclick="document.getElementById('add-of-file-input').click()"
      ondragover="event.preventDefault();this.classList.add('of-dropzone--active')"
      ondragleave="this.classList.remove('of-dropzone--active')"
      ondrop="addOfHandleDrop(event)">
      <div style="display:flex;justify-content:center;margin-bottom:10px;color:var(--accent)">${icon('upload',28)}</div>
      <div style="font-size:14px;font-weight:700;color:var(--text);margin-bottom:6px">Déposer le PDF de l'OF ici</div>
      <div style="font-size:12px;color:var(--muted)">ou cliquer pour sélectionner</div>
      <div style="font-size:11px;color:var(--muted);margin-top:8px">.pdf uniquement</div>
    </div>
    <input type="file" accept=".pdf" id="add-of-file-input" style="display:none"
      onchange="addOfHandleFile(this.files[0])">`;
  }
  return `<div style="font-size:12px;color:var(--text2);margin-bottom:14px;padding:10px 12px;background:var(--accent-bg);border:1px solid var(--border);border-radius:8px">Vérifiez les informations avant de valider</div>`
    +dossierFieldsFromOfParsed(_addOfParsed);
}

function renderAddModal(){
  _dossierEditId=null;  // création : la case FSC part avec le POST, rien à enregistrer à la volée
  // Venant d'un OF existant, les deux onglets n'ont plus de sens : le
  // document est déjà là, et proposer d'en déposer un autre inviterait à
  // créer un doublon.
  const tabs=_addPrefill?'':`<div class="view-tabs" style="margin-bottom:18px">
    <button type="button" class="view-tab ${_addTab==='manual'?'active':''}" onclick="openAddSwitchTab('manual')">Manuel</button>
    <button type="button" class="view-tab ${_addTab==='of'?'active':''}" onclick="openAddSwitchTab('of')">Depuis un OF PDF</button>
  </div>`;
  const titre=_addPrefill
    ? ("Nouveau dossier — OF "+escHtml(String((_addPrefill.dossier&&_addPrefill.dossier.numero_of)||'')))
    : "Ajouter un dossier";
  const footerBtn=_addTab==='manual'
    ? `<button type="button" class="btn-p" onclick="submitAdd()"><span style="font-size:18px;line-height:1">+</span> Ajouter</button>`
    : (_addOfParsed?`<button type="button" class="btn-p" onclick="submitAddFromOf()">Valider et créer le dossier</button>`:'');
  document.getElementById("mroot").innerHTML=`<div class="mo modal-backdrop">
    <div class="md md--dossier" style="max-width:860px;width:100%;max-height:92vh;overflow-y:auto;padding:28px 32px">
      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:16px;gap:12px">
        <h3 style="margin:0;font-size:18px;font-family:var(--mono);color:var(--text)">${titre}</h3>
        <button type="button" onclick="closeM()" aria-label="Fermer"
          style="background:none;border:none;color:var(--muted);cursor:pointer;font-size:22px;line-height:1;font-family:inherit">×</button>
      </div>
      ${tabs}
      <div id="add-modal-body">${renderAddModalBody()}</div>
      <div style="display:flex;justify-content:flex-end;align-items:center;gap:10px;margin-top:24px;flex-wrap:wrap">
        <button type="button" class="btn-s" onclick="closeM()">Annuler</button>
        ${footerBtn}
      </div>
    </div>
  </div>`;
}

function openAdd(){
  if(!CAN_EDIT) return;
  _addTab='manual';
  _addOfFile=null;_addOfParsed=null;_addOfParsing=false;_addPrefill=null;
  _rvgiEnAttente=null;
  renderAddModal();
}

function openAddSwitchTab(tab){
  _addTab=tab;
  _addOfFile=null;_addOfParsed=null;_addOfParsing=false;_addPrefill=null;
  renderAddModal();
}

/* Ouvre la modale « nouveau dossier » remplie depuis un OF de MySifa.

   Le bouton de MyProd n'écrit rien de lui-même : la machine, la place dans la
   file et la durée sont des arbitrages de planification que l'OF ne porte pas.
   Ce qu'il apporte, c'est tout le reste — et les lignes de commande, posées en
   attente pour être rattachées au dossier dès sa création. */
function planningMontrerDossier(id){
  const cibles=[...document.querySelectorAll('.tr[data-eid="'+id+'"],.slot[data-eid="'+id+'"]')];
  if(!cibles.length){ showToast("Dossier introuvable sur cette machine.","info"); return; }
  const tr=cibles.find(c=>c.classList.contains('tr'))||cibles[0];
  try{ tr.scrollIntoView({block:'center',behavior:'smooth'}); }catch(e){ tr.scrollIntoView(); }
  cibles.forEach(c=>{ c.classList.add('voir-flash'); setTimeout(()=>c.classList.remove('voir-flash'),3200); });
  // Consigne juste au-dessus du dossier, pas en toast (retour du 28/11/2026 :
  // en orange, posé sur la barre d'outils, il se lisait comme une erreur).
  if(tr.classList.contains('tr')&&tr.parentNode){
    document.querySelectorAll('.voir-aide').forEach(x=>x.remove());
    const aide=document.createElement('div');
    aide.className='voir-aide';
    aide.innerHTML='Glissez ce dossier à sa place dans la file, puis décochez « À placer au planning » dans sa fiche : il garde la position choisie. <button type="button" aria-label="Masquer">×</button>';
    aide.querySelector('button').onclick=()=>aide.remove();
    tr.parentNode.insertBefore(aide,tr);
    setTimeout(()=>aide.remove(),12000);
  }
}
async function openAddDepuisOf(ofId){
  if(!CAN_EDIT) return;
  let p=null;
  try{
    p=await apiAbs('/api/of/'+encodeURIComponent(ofId)+'/dossier-prefill');
  }catch(e){
    showToast(apiErrorMessage(e,"OF introuvable."),"danger");
    return;
  }
  // Lien « depuis-of » rouvert alors que l'OF a déjà son dossier à produire
  // (26/11/2026) : on n'en ouvre pas un second.
  if(p&&p.dossier_existant){
    showToast("Cet OF a déjà son dossier "+(p.dossier_existant.reference||"")+" au planning.","info");
    if(p.dossier_existant.machine_id===MID){ try{ openEdit(p.dossier_existant.id); }catch(e){} }
    return;
  }
  if(p&&p.bloque){ showToast("OF "+p.bloque+" : pas de nouveau dossier.","danger"); return; }
  _addTab='manual';
  _addOfFile=null;_addOfParsed=null;_addOfParsing=false;
  _addPrefill=p;
  _rvgiEnAttente=(p.commandes&&p.commandes.length)?{lignes:p.commandes,etat:null}:null;
  renderAddModal();
}

function addOfHandleDrop(evt){
  evt.preventDefault();
  const dz=document.getElementById('add-of-dropzone');
  if(dz) dz.classList.remove('of-dropzone--active');
  const f=evt.dataTransfer?.files?.[0];
  if(f && f.name.toLowerCase().endsWith('.pdf')) addOfHandleFile(f);
  else showToast('Fichier PDF requis.','danger');
}

async function addOfHandleFile(file){
  if(!file) return;
  if(!file.name.toLowerCase().endsWith('.pdf')){ showToast('Fichier PDF requis.','danger'); return; }
  _addOfFile=file;
  _addOfParsing=true;
  _addOfParsed=null;
  renderAddModal();
  const fd=new FormData();
  fd.append('file',file);
  try{
    const r=await fetch('/api/of/parse',{method:'POST',credentials:'include',body:fd});
    if(!r.ok) throw new Error('parse');
    _addOfParsed=await r.json();
    _addOfParsing=false;
    renderAddModal();
  }catch(e){
    _addOfFile=null;_addOfParsed=null;_addOfParsing=false;
    showToast('Erreur lecture PDF.','danger');
    renderAddModal();
  }
}

function buildAddOfValidatePayload(){
  const data={...(_addOfParsed||{})};
  const d=getFormData(false);
  if(d.numero_of) data.of_numero=d.numero_of;
  if(d.ref_produit) data.reference=d.ref_produit;
  if(d.laize!=null) data.laize=d.laize;
  if(d.format_l&&d.format_h) data.format=`${d.format_l} x ${d.format_h} mm`;
  if(d.date_livraison){
    const p=d.date_livraison.split('-');
    if(p.length===3) data.delai_client=`${p[2]}/${p[1]}/${p[0]}`;
  }
  return data;
}

async function submitAddFromOf(){
  if(!_addOfFile || !_addOfParsed) return;
  const d=getFormData(false);
  if(!d.numero_of){ showToast("Numéro d'OF requis.","danger"); return; }
  if(!await confirmerRefEnAttente(d.ref_produit)) return;
  let addRes=null;
  try{
    addRes=await api(`/machines/${MID}/entries`,{method:"POST",body:JSON.stringify({reference:d.numero_of,...d})});
  }catch(e){
    showToast(apiErrorMessage(e,"Ajout impossible."),"danger");
    return;
  }
  await rvgiPoserEnAttente(addRes&&addRes.id);
  const fd=new FormData();
  fd.append('file',_addOfFile);
  fd.append('data',JSON.stringify(buildAddOfValidatePayload()));
  try{
    const r=await fetch('/api/of/validate',{method:'POST',credentials:'include',body:fd});
    if(!r.ok) throw new Error('validate');
    closeM();load();
    if(addRes&&addRes.warning&&addRes.warning.message){ showToast(addRes.warning.message,"danger"); }
    else { showToast('Dossier ajouté.','success'); }
  }catch(e){
    closeM();load();
    showToast('Dossier créé — liaison OF impossible. Vérifiez le numéro d\'OF.','info');
  }
}

/* Relie explicitement le dossier créé à l'OF dont il est issu.

   L'auto-rapprochement par numéro existe déjà côté serveur, mais il ne se
   déclenche que si les numéros coïncident. Ici on SAIT de quel OF vient le
   dossier : le deviner à nouveau serait rouvrir la porte à l'ambiguïté que
   l'onglet « Mappings à valider » sert justement à trancher. */
async function lierOfAuDossier(prefill,nouvelId){
  if(!prefill||!prefill.of_id||!nouvelId) return;
  try{
    await apiAbs('/api/admin/planning-of-links',{method:'POST',
      body:JSON.stringify({planning_id:Number(nouvelId),of_ids:[Number(prefill.of_id)]})});
  }catch(e){
    showToast("Dossier créé, mais le lien vers l'OF n'a pas pu être posé. "+
              "Rattachez-le depuis l'onglet OF.","danger");
  }
}

/* Réf produit déjà en attente.

   À la création d'un dossier, on regarde si la même réf produit a déjà un
   dossier en attente, sur cette machine ou une autre. Rien n'est bloqué :
   la fenêtre informe, le planificateur crée quand même ou revient au
   formulaire. Comme la fenêtre du gel, elle vit hors de #mroot pour ne pas
   effacer le formulaire en cours. Une erreur de lecture laisse passer. */
let _refAttResolve=null;
function fermerRefAttente(continuer){
  const root=document.getElementById("refattroot"); if(root) root.remove();
  document.removeEventListener("keydown",_refAttTouche,true);
  const r=_refAttResolve; _refAttResolve=null; if(r) r(!!continuer);
}
function _refAttTouche(ev){
  if(ev.key==="Escape"){ ev.preventDefault(); ev.stopPropagation(); fermerRefAttente(false); }
}
function _refAttDate(s){
  const m=String(s||"").match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m?`${m[3]}/${m[2]}/${m[1]}`:"";
}
async function confirmerRefEnAttente(refProduit,exclureId){
  const ref=String(refProduit||"").trim();
  if(!ref) return true;
  let lst=[];
  try{
    const q=`/dossiers-attente-ref?ref=${encodeURIComponent(ref)}`+(exclureId?`&exclure_id=${encodeURIComponent(exclureId)}`:"");
    const d=await api(q);
    lst=(d&&Array.isArray(d.dossiers))?d.dossiers:[];
  }catch(_){ return true; }
  if(!lst.length) return true;
  return new Promise(resolve=>{
    _refAttResolve=resolve;
    const vieux=document.getElementById("refattroot"); if(vieux) vieux.remove();
    const lignes=lst.map(x=>{
      const ici=Number(x.machine_id)===Number(MID);
      const det=[x.client,
        x.machine_nom?(x.machine_nom+(ici?" (cette machine)":"")):"",
        x.date_livraison?"livraison "+_refAttDate(x.date_livraison):""].filter(Boolean).join(" · ");
      return `<li style="margin:0 0 8px;line-height:1.45">
        <span style="font-family:var(--mono);font-weight:700;color:var(--text)">${escHtml(x.numero_of||("Dossier "+x.id))}</span>
        <span style="color:var(--muted)"> · ${escHtml(det)}</span></li>`;
    }).join("");
    const n=lst.length;
    const el=document.createElement("div");
    el.id="refattroot";
    el.innerHTML=`<div class="mo" style="z-index:1200" onclick="if(event.target===this)fermerRefAttente(false)">
      <div class="md" style="width:560px">
        <h3 style="margin:0 0 6px;font-size:18px;font-family:var(--mono);color:var(--text)">Réf produit déjà en attente</h3>
        <p style="margin:0 0 14px;font-size:13px;color:var(--muted)">${n>1?n+" dossiers en attente portent":"Un dossier en attente porte"} la réf <strong style="color:var(--text)">${escHtml(ref)}</strong>.</p>
        <ul style="margin:0 0 18px;padding-left:18px;font-size:13px;color:var(--text)">${lignes}</ul>
        <div class="md-acts" style="display:flex;align-items:center;justify-content:flex-end;gap:10px">
          <button class="btn-s" onclick="fermerRefAttente(false)">Revenir au formulaire</button>
          <button class="btn-p" id="refatt-ok" onclick="fermerRefAttente(true)">Créer quand même</button>
        </div>
      </div></div>`;
    document.body.appendChild(el);
    document.addEventListener("keydown",_refAttTouche,true);
    setTimeout(()=>{document.getElementById("refatt-ok")?.focus();},30);
  });
}

async function submitAdd(){
  const d=getFormData(false);
  if(!d.numero_of){ showToast("Numéro d'OF requis.","danger"); return; }
  if(!await confirmerRefEnAttente(d.ref_produit)) return;
  const prefill=_addPrefill;
  try{
    const res=await api(`/machines/${MID}/entries`,{method:"POST",body:JSON.stringify({reference:d.numero_of,...d})});
    await rvgiPoserEnAttente(res&&res.id);
    await lierOfAuDossier(prefill,res&&res.id);
    closeM();load();
    if(res&&res.warning&&res.warning.message){ showToast(res.warning.message,"danger"); }
    else { showToast("Dossier ajouté.","success"); }
  }catch(e){
    showToast(apiErrorMessage(e,"Ajout impossible."),"danger");
  }
}

/* Boutons FSC de l'en-tête de la modale dossier. Deux fabriques dédiées :
   la modale les pose à l'ouverture, et refreshFscHeaderButtons() les rejoue
   à la volée quand la case FSC est cochée/décochée. */
function fscRapportBtnHtml(e){
  if(!e||!(e.fsc_requis===1||e.fsc_requis===true)) return "";
  const refFscEnc=encodeURIComponent((e.reference||e.numero_of||"").trim());
  return `<button type="button" onclick="closeM(true);openFscRapport(decodeURIComponent('${escAttr(refFscEnc)}'))"
      style="display:flex;align-items:center;gap:6px;padding:6px 12px;border-radius:6px;
             border:1.5px solid var(--accent);background:var(--accent-bg);color:var(--accent);
             font-size:12px;font-weight:600;cursor:pointer;font-family:inherit;white-space:nowrap"
      onmouseenter="this.style.opacity='.75'" onmouseleave="this.style.opacity='1'">
      Rapport FSC
    </button>`;
}

// Impression de l'étiquette d'avertissement FSC (100×50 mm, N&B) depuis le
// planning : c'est ici que le dossier est préparé et sa pochette montée,
// donc c'est ici que l'étiquette doit pouvoir sortir — sans attendre que
// l'opérateur ait démarré la production pour la trouver dans MyProd.
function fscPrintBtnHtml(id,e){
  if(!e||!(e.fsc_requis===1||e.fsc_requis===true)) return "";
  return `<button type="button" onclick="printFscAvertissement(${id})"
      title="Imprimer l'etiquette d'avertissement FSC a coller sur le dossier"
      style="display:flex;align-items:center;gap:6px;padding:6px 12px;border-radius:6px;
             border:1.5px solid var(--success,#34d399);background:rgba(52,211,153,.10);
             color:var(--success,#34d399);
             font-size:12px;font-weight:600;cursor:pointer;font-family:inherit;white-space:nowrap"
      onmouseenter="this.style.opacity='.75'" onmouseleave="this.style.opacity='1'">
      ${icon('printer',14)} Étiquette FSC
    </button>`;
}

/* Étiquette d'avertissement FSC (100×50 mm, N&B) depuis la modale dossier.
   Le gabarit et la logique d'impression vivent dans app/web/fsc_label_js.py,
   partagés avec la saisie de production : une seule définition de
   l'étiquette pour les deux points d'impression. */
function printFscAvertissement(id){
  const e=S.entries.find(x=>x.id===id);
  if(!e){ showToast("Dossier introuvable.","danger"); return; }
  if(!(e.fsc_requis===1||e.fsc_requis===true)){
    showToast("Ce dossier n'est pas certifié FSC.","danger");
    return;
  }
  const mach=(S.machines||[]).find(m=>m.id===e.machine_id);
  fscImprimerAvertissement({
    no_dossier: (e.reference||e.numero_of||"").trim(),
    numero_of: e.numero_of||"",
    client: e.client||"",
    ref_produit: e.ref_produit||e.description||"",
    machine: (mach&&mach.nom)||"",
    fsc_type_requis: fscTypeRequisLabel(e.fsc_type_requis)||"FSC",
    operateur_nom: (window.__MYSIFA_NOM__||""),
  });
}

async function openFscRapport(noDossier){
  const ref=(noDossier||"").trim();
  if(!ref){ showToast("Référence dossier manquante.","danger"); return; }
  planningModaleOuverte("fsc",ref);
  try{
    const res=await fetch("/api/fabrication/tracabilite/"+encodeURIComponent(ref),{
      credentials:"include",
      headers:{"Content-Type":"application/json"},
    });
    if(!res.ok) throw await parseApiError(res);
    const ct=res.headers.get("content-type")||"";
    const data=ct.includes("application/json")?await res.json():null;
    if(!data) return;
    const syn=data.synthese||{};
    const bobines=data.bobines||[];
    const dos=data.dossier||{};
    const typeReq=fscTypeRequisLabel(dos.fsc_type_requis||"");
    const sg=syn.statut_global||"";
    const isConforme=sg==="conforme";
    const isNonConforme=sg==="non_conforme";
    const statutColor=isConforme?"var(--success)":isNonConforme?"var(--danger)":"var(--muted)";
    const genHuman=(()=>{
      const raw=String(syn.genere_a||"").trim();
      if(!raw) return "";
      try{
        const d=new Date(raw);
        if(isNaN(d)) return raw.replace("T"," ").slice(0,16);
        const dd=pad(d.getDate()),mo=pad(d.getMonth()+1),yr=d.getFullYear();
        const hh=pad(d.getHours()),mm=pad(d.getMinutes());
        return dd+"/"+mo+"/"+yr+" "+hh+":"+mm;
      }catch(e){return raw.replace("T"," ").slice(0,16);}
    })();
    const statutText=isConforme
      ? ("Conforme FSC — "+(syn.nb_bobines_fsc_conformes??0)+"/"+(syn.nb_bobines_total??0)+" bobine(s)")
      : isNonConforme
        ? ("Non conforme — "+(syn.nb_bobines_non_conformes??0)+" bobine(s) en écart")
        : ((syn.nb_bobines_total??0)===0?"Aucune bobine scannée":"Non applicable");

    const lignes=bobines.map(b=>{
      const confBadge=b.fsc_conforme===true
        ? `<span style="color:var(--success);font-weight:700">\u2713</span>`
        : b.fsc_conforme===false
          ? `<span style="color:var(--danger);font-weight:700">\u2717${b.fsc_warning?" (confirmé)":""}</span>`
          : `<span style="color:var(--muted)">\u2014</span>`;
      const scan=(b.scanned_at||"").slice(0,16).replace("T"," ");
      return `<tr style="border-bottom:1px solid var(--border2)">
        <td style="padding:7px 8px;font-family:var(--mono);font-size:12px">${escAttr(b.code_barre||"")}</td>
        <td style="padding:7px 8px;font-size:12px">${escAttr(b.fournisseur||"\u2014")}</td>
        <td style="padding:7px 8px;font-size:12px">${escAttr(b.fsc_type_claim||"Non FSC")}</td>
        <td style="padding:7px 8px;font-size:12px">${confBadge}</td>
        <td style="padding:7px 8px;font-size:11px;color:var(--muted)">${escAttr(scan)}</td>
      </tr>`;
    }).join("");

    document.getElementById("mroot").innerHTML=`
      <div class="mo" onclick="if(event.target===this)closeM()" style="z-index:2000">
        <div class="md" onclick="event.stopPropagation()" style="width:min(760px,95vw);max-width:760px;max-height:88vh;overflow-y:auto;padding:24px 28px">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:14px;flex-wrap:wrap">
            <div>
              <div style="font-size:15px;font-weight:700;color:var(--text)">Rapport traçabilité FSC</div>
              <div style="font-size:12px;color:var(--muted);margin-top:2px">
                ${escAttr(ref)}${dos.client?" — "+escAttr(dos.client):""}
                ${typeReq?" \u00b7 Requis : "+escAttr(typeReq):""}
              </div>
            </div>
            <div style="display:flex;gap:8px;flex-shrink:0;flex-wrap:wrap">
              <button type="button" class="btn-s" id="fsc-rapport-pdf" style="font-size:12px">Exporter PDF</button>
              <button type="button" class="btn-s" style="font-size:12px" onclick="closeM()">Fermer</button>
            </div>
          </div>
          <div style="padding:10px 14px;border-radius:8px;margin-bottom:14px;font-weight:700;font-size:13px;
            background:${statutColor}20;border:1px solid ${statutColor};color:${statutColor}">
            ${statutText}
          </div>
          <table style="width:100%;border-collapse:collapse;font-size:13px">
            <thead>
              <tr style="border-bottom:2px solid var(--border2)">
                <th style="text-align:left;padding:7px 8px;font-size:10px;text-transform:uppercase;letter-spacing:.4px;color:var(--muted);font-weight:700">Code barre</th>
                <th style="text-align:left;padding:7px 8px;font-size:10px;text-transform:uppercase;letter-spacing:.4px;color:var(--muted);font-weight:700">Fournisseur</th>
                <th style="text-align:left;padding:7px 8px;font-size:10px;text-transform:uppercase;letter-spacing:.4px;color:var(--muted);font-weight:700">Claim</th>
                <th style="text-align:left;padding:7px 8px;font-size:10px;text-transform:uppercase;letter-spacing:.4px;color:var(--muted);font-weight:700">Statut</th>
                <th style="text-align:left;padding:7px 8px;font-size:10px;text-transform:uppercase;letter-spacing:.4px;color:var(--muted);font-weight:700">Scanné le</th>
              </tr>
            </thead>
            <tbody>${lignes||'<tr><td colspan="5" style="padding:20px;text-align:center;color:var(--muted);font-size:12px">Aucune bobine scannée sur ce dossier.</td></tr>'}</tbody>
          </table>
          <div style="margin-top:14px;padding-top:10px;border-top:1px solid var(--border2);font-size:11px;color:var(--muted)">
            Généré le ${escAttr(genHuman||syn.genere_a||"")} \u00b7 MySifa \u00b7 SIFA
          </div>
        </div>
      </div>`;
    document.getElementById("fsc-rapport-pdf").onclick=()=>{
      if(!window.MySifaTraceurPdf){ showToast("Module PDF non chargé — recharger la page.","danger"); return; }
      MySifaTraceurPdf.ouvrir(data.chaine,{editePar:window.__MYSIFA_NOM__||""},msg=>showToast(msg,"danger"));
    };
  }catch(err){
    showToast(apiErrorMessage(err,"Rapport FSC indisponible."),"danger");
  }
}

function openEdit(id){
  if(!CAN_EDIT && !IS_PLANNING_RO_ROLE) return;
  const e=S.entries.find(x=>x.id===id);if(!e)return;
  planningModaleOuverte("dossier",e.id);
  const RO=(!CAN_EDIT && IS_PLANNING_RO_ROLE);
  // Dossier existant : la case FSC s'enregistre à la volée (voir
  // persistFscDepuisModale). Remis à null par closeM().
  _dossierEditId=RO?null:id;

  const isLocked=(e.statut==="en_cours"||e.statut==="termine");
  const isTermine=e.statut==="termine";
  const statLabel=isTermine?"Terminé":e.statut==="en_cours"?"En cours":"";
  const statColor=isTermine?"var(--danger)":"var(--accent)";

  setTimeout(()=>rvgiRafraichirResume(e.id??null),0);
  const fieldsHtml=dossierFields(e.numero_of||e.reference||"",e.client||"",e.ref_produit||"",e.laize||"",e.date_livraison||"",e.commentaire||"",e.exigences_production||"",e.format_l||"",e.format_h||"",e.duree_heures,e.statut,true,e.a_placer??1,e.fsc_requis||0,e.fsc_type_requis||"",e.departement_livraison||"",e.prise_rdv||0,e.date_livraison_imposee||0,e.valide??0,e.etiquettes_par_carton??null,e.id??null,e.pour_repiquage||0,e.repiquage_source_id??null,e.typologie_id??null);

  // Bouton déstockage compact en en-tête
  // Repère RVGI (collègue qui déstocke dans l'ERP) — disjoint du stock MySifa.
  const destockDone=(e.destockage_rvgi||"todo")==="done";
  const destockBg=destockDone?"rgba(56,189,248,.12)":"rgba(251,146,60,.10)";
  const destockBorder=destockDone?"#38bdf8":"#fb923c";
  const destockColor=destockBorder;
  const destockIcon=destockDone
    ?`<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`
    :`<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 7V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v2"/></svg>`;
  const destockLabel=destockDone?"Destocké":"À destocker";
  const destockTitre=destockDone?DESTOCK_TITRE_FAIT:DESTOCK_TITRE_A_FAIRE;
  const reelNonDefault=hasSaisieReelle() && e.statut_reel && e.statut_reel!=="reellement_en_attente";
  const resetBlock=(hasSaisieReelle() && IS_DIR_OR_SUPER && reelNonDefault)?`<button type="button" class="btn-reset-saisie" data-eid="${id}" onclick="resetSaisieFromModal(${id})" style="margin-top:8px;width:100%;padding:7px;border-radius:6px;border:1px solid rgba(248,113,113,.4);background:rgba(248,113,113,.08);color:var(--danger);font-size:11px;cursor:pointer;font-family:inherit;display:flex;align-items:center;justify-content:center;gap:6px">${icon('repeat',12)} Réinitialiser la saisie réelle</button>`:"";
  const annuleBlock=((e.annule_le||"").toString().trim())?`<div style="margin-bottom:12px;padding:9px 12px;border-radius:8px;
    background:rgba(248,113,113,.10);border:1px solid rgba(248,113,113,.40);font-size:11.5px;line-height:1.55;color:var(--text2)">
    <div style="font-size:10px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;color:var(--danger);margin-bottom:3px">
      ${isAnnuleEntry(e)?"Dossier annulé en production":"Déjà annulé en production"}${Number(e.annule_count||0)>1?` — ${Number(e.annule_count)} fois`:""}
    </div>
    <div style="color:var(--text);font-weight:600">${escAttr((e.annule_motif||"").trim()||"Motif non renseigné")}</div>
    <div style="margin-top:3px;font-size:10.5px;color:var(--muted)">${escAttr(e.annule_par||"—")}${(e.annule_le||"")?" · "+escAttr(String(e.annule_le).slice(0,16).replace("T"," ")):""}</div>
    ${isAdmin(ME)?`<button type="button" onclick="annulerAnnulationPlanning(${id})" style="margin-top:8px;padding:6px 10px;border-radius:6px;border:1px solid rgba(248,113,113,.45);background:transparent;color:var(--danger);font-size:11px;font-weight:600;cursor:pointer;font-family:inherit">Annuler l'annulation</button>`:""}
  </div>`:"";
  /* Boutons d'en-tête : une icône ET un mot (retour du 16/10/2026). Une icône
     seule — un histogramme, un œil — obligeait à survoler pour savoir où elle
     menait. Même gabarit pour les trois, couleur seulement pour l'état. */
  const btnEntete=(onclick,titre,ico,libelle,extra)=>`<button type="button" onclick="${onclick}" title="${titre}"
    ${extra||""} class="dossier-hdr-btn">${ico}<span>${libelle}</span></button>`;
  const statsBtn=isTermine?btnEntete(`openDossierStatsModal(${id})`,"Statistiques de production du dossier : temps, métrage, arrêts",icon('bar-chart-2',15),"Stats prod"):"";
  const ofEyeBtn=btnEntete(`openOfPreview(${id})`,"Voir l'OF et la fiche technique reliés à ce dossier",icon('file-text',15),"OF · fiche");
  // Devis : réservé à ceux qui ont accès à la Rentabilité (direction,
  // administration, superadmin). Le bouton naît neutre, puis prend la couleur
  // de l'état du rattachement dès que la liaison est lue.
  const devisBtn=isAdmin(ME)?btnEntete(`ouvrirDevisDossier(${id})`,"Voir ou relier le devis de ce dossier",icon('file-check',15),"Devis",`id="dossier-devis-btn-${id}"`):"";
  if(devisBtn) setTimeout(()=>rafraichirBoutonDevis(id),0);
  // Boutons FSC de l'en-tête : isolés dans un conteneur dédié pour pouvoir
  // être re-rendus seuls quand la case « Certification FSC requise » change,
  // sans reconstruire la modale (et donc sans perdre la saisie en cours).
  // display:contents — le conteneur ne crée pas de boîte : quand il est vide
  // (dossier non FSC) il n'ajoute pas d'espace dans la barre d'en-tête.
  const fscHdr=`<span id="dossier-fsc-hdr" style="display:contents">${fscRapportBtnHtml(e)}${fscPrintBtnHtml(id,e)}</span>`;
  // En lecture seule (commercial) : on masque le bouton « À destocker » et on ne garde que l'œil OF.
  const destockActionBtn=RO?"":`<button type="button" id="destock-btn-${id}" onclick="toggleDestockage(${id})"
    title="${destockTitre}"
    style="display:flex;align-items:center;gap:6px;padding:6px 12px;border-radius:6px;border:1.5px solid ${destockBorder};background:${destockBg};color:${destockColor};font-size:12px;font-weight:600;cursor:pointer;transition:all .2s;font-family:inherit;white-space:nowrap"
    onmouseenter="this.style.opacity='.75'" onmouseleave="this.style.opacity='1'">
    ${destockIcon}
    <span>${destockLabel}</span>
  </button>`;
  // Signaler une erreur : ouvert à tous, lecture seule comprise — celui qui
  // voit l'erreur n'est pas forcément celui qui la corrige. Le signalement
  // rejoint MyProd › Erreurs & Qualité (file Cohérence, famille prod).
  const signalerBtn=btnEntete(`ouvrirSignalerErreurDossier(${id})`,"Signaler une erreur sur ce dossier : elle rejoint « À traiter » dans MyProd › Erreurs & Qualité",icon('flag',15),"Signaler");
  const headerAction=`<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">${fscHdr}${statsBtn}${ofEyeBtn}${devisBtn}${destockActionBtn}${signalerBtn}</div>`;

  // Traçabilité création/modification
  const fmtDate=(iso)=>{
    if(!iso) return null;
    const d=new Date(iso);
    return d.toLocaleDateString('fr-FR',{day:'2-digit',month:'2-digit'});
  };
  const fmtDateTime=(iso)=>{
    if(!iso) return null;
    const d=new Date(iso);
    return d.toLocaleDateString('fr-FR',{day:'2-digit',month:'2-digit'})+' '+d.toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit'});
  };
  const createdAt=fmtDate(e.created_at);
  const updatedAt=fmtDateTime(e.updated_at);
  const createdBy=e.created_by||"—";
  const updatedBy=e.updated_by||e.created_by||"—";
  const traceParts=[];
  if(createdAt) traceParts.push(`créé par ${escAttr(createdBy)} le ${createdAt}`);
  if(updatedAt && e.updated_at!==e.created_at) traceParts.push(`Dernière modification le ${escAttr(updatedAt)} par ${escAttr(updatedBy)}`);
  const traceHtml=traceParts.length?`<div style="margin-top:16px;padding-top:12px;border-top:1px solid var(--border2);font-size:11px;color:var(--muted);line-height:1.5">${traceParts.join(' | ')}</div>`:"";

  const titlePrefix=statLabel?`<span style="color:${statColor};font-size:11px;font-weight:600;letter-spacing:.5px;text-transform:uppercase;margin-right:6px">${statLabel}</span>`:"";

  const delBtn=RO?""
    :isTermine
    ?`<button type="button" disabled style="display:flex;align-items:center;gap:5px;padding:6px 12px;border-radius:6px;border:1px solid var(--border2);background:transparent;color:var(--muted);font-size:12px;cursor:not-allowed;opacity:.4;font-family:inherit" title="Suppression impossible — dossier terminé">${icon('trash-2',14)} Supprimer</button>`
    :`<button type="button" onclick="if(confirm('Supprimer ce dossier ?')){closeM();delEntry(${id})}" style="display:flex;align-items:center;gap:5px;padding:6px 12px;border-radius:6px;border:1px solid var(--danger);background:rgba(248,113,113,.08);color:var(--danger);font-size:12px;font-weight:600;cursor:pointer;transition:all .15s;font-family:inherit" onmouseenter="this.style.background='rgba(248,113,113,.18)'" onmouseleave="this.style.background='rgba(248,113,113,.08)'" title="Supprimer ce dossier">${icon('trash-2',14)} Supprimer</button>`;

  // En lecture seule : « Fermer » au lieu d'Enregistrer.
  const submitLabel = RO ? "Fermer" : "Enregistrer";
  const submitFn    = RO ? "closeM()" : `submitEdit(${id})`;

  document.getElementById("mroot").innerHTML=modalHTML(
    `${titlePrefix}${(e.numero_of||e.reference)||''}`,
    alerteTipHtml(_SLOTS_PAR_ID[id]||e,true)+annuleBlock+fieldsHtml+traceHtml+resetBlock,
    submitLabel, submitFn,
    headerAction,
    delBtn,
    true,
    "md--dossier"
  );

  // En lecture seule : désactiver tous les champs de saisie du modal.
  if(RO){
    const root=document.getElementById("mroot");
    if(root){
      root.querySelectorAll(".dossier-sections input, .dossier-sections textarea, .dossier-sections select").forEach(el=>{
        try{
          el.disabled=true;
          if(el.tagName==="TEXTAREA"||(el.tagName==="INPUT" && !["checkbox","radio"].includes(el.type))){
            el.setAttribute("readonly","readonly");
          }
        }catch(_){}
      });
    }
  }
}

async function submitEditDuree(id){
  const dur=parseFloat(document.getElementById("f-dur").value)||0;
  if(dur<MIND||dur>720)return alert(`Durée entre ${MIND} et 720h`);
  try{
    await api(`/machines/${MID}/entries/${id}`,{method:"PUT",body:JSON.stringify({duree_heures:dur})});
    closeM();load();
  }catch(err){
    let msg="Modification impossible.";
    try{const j=await err.json();if(j&&j.detail)msg=typeof j.detail==="string"?j.detail:JSON.stringify(j.detail);}catch(x){}
    alert(msg);
  }
}

async function submitEdit(id){
  const d=getFormData(true);
  if(!d.numero_of)return alert("Numéro d'OF requis");
  try{
    await api(`/machines/${MID}/entries/${id}`,{method:"PUT",body:JSON.stringify({reference:d.numero_of,...d})});
    closeM();load();
  }catch(err){
    let msg="Modification impossible.";
    try{const j=await err.json();if(j&&j.detail)msg=typeof j.detail==="string"?j.detail:JSON.stringify(j.detail);}catch(x){}
    alert(msg);
  }
}

/* Signaler une erreur sur un dossier (fenêtre posée par-dessus celle du
   dossier, sans la toucher). Étape d'un geste en cours : pas d'adresse. */
function ouvrirSignalerErreurDossier(entryId){
  const e=(S.entries||[]).find(x=>String(x.id)===String(entryId))||{};
  const champ=document.getElementById('f-of');
  const ref=String(e.numero_of||e.reference||(champ&&champ.value)||"").trim();
  if(!ref){ showToast("Dossier sans numéro d'OF — rien à signaler.","danger"); return; }
  fermerSignalerErreurDossier();
  const ov=document.createElement('div');
  ov.className='of-preview-overlay';
  ov.id='signaler-erreur-overlay';
  ov.onclick=function(evt){ if(evt.target===ov) fermerSignalerErreurDossier(); };
  ov.innerHTML=`<div class="of-preview-modal" role="dialog" aria-modal="true" style="max-width:480px;width:92vw;height:auto">
    <div class="of-preview-header">
      <span class="of-preview-title" style="display:inline-flex;align-items:center;gap:8px">${icon('flag',15)} Signaler une erreur</span>
      <button type="button" onclick="fermerSignalerErreurDossier()" title="Fermer" style="background:none;border:none;color:var(--muted);cursor:pointer;font-size:20px;line-height:1;font-family:inherit">×</button>
    </div>
    <div style="padding:14px 18px 18px">
      <p style="font-size:12px;color:var(--muted);margin:0 0 10px;line-height:1.5">Dossier <strong style="color:var(--text)">${escHtml(ref)}</strong>. Le signalement rejoint « À traiter » dans MyProd › Erreurs &amp; Qualité.</p>
      <textarea id="signaler-erreur-txt" rows="4" maxlength="800" placeholder="Ce qui est faux : client, format, laize, durée, date de livraison…"
        style="width:100%;box-sizing:border-box;padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:var(--card);color:var(--text);font-family:inherit;font-size:13px;resize:vertical"></textarea>
      <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px">
        <button type="button" onclick="fermerSignalerErreurDossier()" style="padding:8px 14px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-family:inherit;font-size:13px;cursor:pointer">Annuler</button>
        <button type="button" id="signaler-erreur-ok" style="padding:8px 16px;border-radius:8px;border:none;background:var(--accent);color:white;font-family:inherit;font-size:13px;font-weight:700;cursor:pointer">Signaler</button>
      </div>
    </div>
  </div>`;
  document.body.appendChild(ov);
  const txt=document.getElementById('signaler-erreur-txt');
  const ok=document.getElementById('signaler-erreur-ok');
  ok.onclick=async ()=>{
    const c=(txt.value||"").trim();
    if(c.length<5){ showToast("Décrire l'erreur — 5 caractères minimum.","danger"); txt.focus(); return; }
    ok.disabled=true;
    try{
      await apiAbs('/api/prod/ecarts/signaler',{method:'POST',body:JSON.stringify({no_dossier:ref,commentaire:c})});
    }catch(err){ ok.disabled=false; showToast(apiErrorMessage(err,"Signalement impossible."),"danger"); return; }
    fermerSignalerErreurDossier();
    showToast("Erreur signalée.","success");
  };
  ov._clavier=evt=>{ if(evt.key==='Escape'){ evt.stopPropagation(); fermerSignalerErreurDossier(); } };
  document.addEventListener('keydown',ov._clavier,true);
  requestAnimationFrame(()=>txt.focus());
}
function fermerSignalerErreurDossier(){
  const ov=document.getElementById('signaler-erreur-overlay');
  if(!ov) return;
  if(ov._clavier) document.removeEventListener('keydown',ov._clavier,true);
  ov.remove();
}

async function openOfPreview(entryId){
  // Ouvert depuis la fenêtre du dossier : il la remplace dans l'adresse ; la
  // refermer y revient (closeOfPreview).
  S._urlSousOf=(S.urlModale&&S.urlModale.cle!=="of")?S.urlModale:null;
  planningModaleOuverte("of",entryId);
  const ov=document.createElement('div');
  ov.className='of-preview-overlay';
  ov.id='of-preview-overlay';
  ov.onclick=function(evt){ if(evt.target===ov) closeOfPreview(); };
  document.body.appendChild(ov);

  ov.innerHTML=`<div class="of-preview-modal">
    <div class="of-preview-header">
      <span class="of-preview-title">Ordre de fabrication</span>
      <button onclick="closeOfPreview()" style="background:none;border:none;color:var(--muted);
        cursor:pointer;font-size:20px;line-height:1;font-family:inherit">×</button>
    </div>
    <div style="display:flex;align-items:center;justify-content:center;padding:48px;color:var(--muted);font-size:13px">
      Chargement…
    </div>
  </div>`;

  let data;
  try{
    const r=await fetch('/api/of/planning/'+entryId,{credentials:'include'});
    data=await r.json();
  }catch(e){
    ov.querySelector('.of-preview-modal').innerHTML+=
      `<div style="padding:24px;color:var(--danger);font-size:13px">Erreur de chargement.</div>`;
    return;
  }

  // ── Stocker l'état pour le multi-OF (sous-onglets, picker, etc.)
  window._ofPlanningState = {
    entryId: entryId,
    ofs: Array.isArray(data.ofs) ? data.ofs.slice() : [],
    activeOfId: null,
    pickerOpen: false,
    pickerSearch: '',
    pickerResults: [],
    pickerLoading: false,
    fiche_id: data.fiche_id || null,
    fiche_forcee: !!data.fiche_forcee,
    fiche_reference: data.fiche_reference || null,
    ref_produit: data.ref_produit || null,
    entry_numero_of: data.entry_numero_of || null,
  };
  if(window._ofPlanningState.ofs.length > 0){
    window._ofPlanningState.activeOfId = window._ofPlanningState.ofs[0].id;
  }

  // ── Contenu de l'onglet OF (multi-OF) ─────────────────────────────
  const ofTabContent = renderPlanningOfPaneInner();

  // ── Contenu de l'onglet Fiche technique ──────────────────────────
  const ficheId = data.fiche_id || null;
  const refProduit = data.ref_produit || null;

  // L'OF actif et la fiche se contredisent : bandeau au-dessus des onglets, et
  // l'aperçu de la fiche reçoit l'OF pour que le plus récent fasse foi.
  const accord = data.fiche_accord || null;
  const ecartOfFiche = !!(accord && !accord.accord);
  const accordHtml = ecartOfFiche ? renderOfFicheAccord(accord) : '';

  let ficheTabContent;
  if(ficheId){
    const ofQs = data.of_actif_id ? ('?of_id='+encodeURIComponent(data.of_actif_id)) : '';
    // Chargée à la première ouverture de l'onglet, pas dans un onglet masqué :
    // Safari met un PDF chargé à 0 px à l'échelle de 0 px et l'affichait en
    // vignette au milieu du cadre (retour du 26/11/2026).
    ficheTabContent=ftcBarreHtml(entryId, data)
      +`<div id="ftc-choix-zone"></div>`
      +`<iframe class="of-preview-iframe" data-src="/api/fiches-techniques/${ficheId}/pdf-preview${ofQs}"></iframe>`;
  }else{
    const msgFiche = refProduit
      ? `Aucune fiche technique trouvée pour la référence <strong style="color:var(--text)">${escHtml(refProduit)}</strong>.`
      : `Aucune référence produit renseignée sur ce dossier.`;
    ficheTabContent=`<div class="of-empty-state">
      <div class="of-empty-state-icon">
        <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor"
             stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
          <rect x="3" y="3" width="18" height="18" rx="2" ry="2"/>
          <line x1="3" y1="9" x2="21" y2="9"/>
          <line x1="9" y1="21" x2="9" y2="9"/>
        </svg>
      </div>
      <div class="of-empty-state-msg">${msgFiche}</div>
      ${IS_OF_ADMIN ? `<div class="ftc-actions">
        <button type="button" class="ftc-btn prim" onclick="ftcChoixOuvrir(${entryId})">Choisir une fiche existante</button>
        <button type="button" class="ftc-btn" onclick="ftcCreer(${entryId})" title="Formulaire de création de MyProd, dans un nouvel onglet ; la fiche créée est reliée à ce dossier">Créer la fiche</button>
      </div>` : ''}
    </div><div id="ftc-choix-zone"></div>`;
  }

  // ── Titres header (titre OF = OF actif courant) ─────────────────
  const titleOf    = computePlanningOfTitle();
  const titleFiche = refProduit ? `Fiche technique — ${escHtml(refProduit)}` : 'Fiche technique';

  // ── Bouton téléchargement PDF de l'OF actif ─────────────────────
  const dlBtn = computePlanningOfDlBtn();

  // ── Barre d'onglets (masquée si pas de ref_produit) ───────────────
  // Toujours affichés : un dossier sans référence produit doit pouvoir
  // recevoir une fiche choisie à la main (07/12/2026).
  const showTabs = true;
  // Stocker les titres dans une variable globale pour éviter tout pb d'échappement dans onclick
  // Feuille aide conducteur (07/12/2026) : conditionnement en gros caractères
  // et grille de suivi des palettes, depuis la fiche et l'OF actif.
  const titleAide = refProduit ? `Feuille aide conducteur — ${escHtml(refProduit)}` : 'Feuille aide conducteur';
  window._ofPreviewTitles = {of: titleOf, fiche: titleFiche, aide: titleAide};
  const tabsBar = showTabs
    ? `<div class="of-tabs-bar">
        <button class="of-tab-btn active" id="of-tab-btn-of"
          onclick="switchOfPreviewTab('of')">OF</button>
        <button class="of-tab-btn" id="of-tab-btn-fiche"
          onclick="switchOfPreviewTab('fiche')">Fiche technique${ecartOfFiche ? '<span class="of-tab-alerte" title="Écart avec l\'OF"></span>' : ''}</button>
        ${ficheId ? `<button class="of-tab-btn" id="of-tab-btn-aide"
          onclick="switchOfPreviewTab('aide')">Aide conducteur</button>` : ''}
      </div>`
    : '';

  ov.innerHTML=`<div class="of-preview-modal" style="max-height:92vh">
    <div class="of-preview-header">
      <span class="of-preview-title" id="of-preview-title-txt">${titleOf}</span>
      <div class="of-preview-actions">
        <span id="of-dl-btn-wrap">${dlBtn}</span>
        <button onclick="closeOfPreview()" style="background:none;border:none;color:var(--muted);
          cursor:pointer;font-size:22px;line-height:1;font-family:inherit;padding:0 4px">×</button>
      </div>
    </div>
    ${tabsBar}
    ${accordHtml}
    <div id="of-conc-zone">${data.concordance ? renderOfConcordance(entryId, data.concordance) : ''}</div>
    <div class="of-tab-pane" id="of-tab-pane-of">${ofTabContent}</div>
    <div class="of-tab-pane hidden" id="of-tab-pane-fiche">${ficheTabContent}</div>
    ${ficheId ? `<div class="of-tab-pane hidden" id="of-tab-pane-aide"><iframe class="of-preview-iframe" data-src="/api/fiches-techniques/${ficheId}/aide-conducteur${data.of_actif_id ? ('?of_id='+encodeURIComponent(data.of_actif_id)) : ''}"></iframe></div>` : ''}
  </div>`;
}

/* L'OF actif et ce dossier à produire se contredisent (produit, délai, laize,
   format), contrôlé à chaque ouverture et plus seulement au moment de relier
   (26/11/2026). Les valeurs reportables passent par la même route que
   l'étape Planning de la fenêtre OF. */
function renderOfConcordance(entryId, c){
  const ecs = c.ecarts || [];
  const reportables = ecs.filter(e => e.modifiable).map(e => e.champ);
  const produit = ecs.some(e => e.champ === 'ref_produit');
  const lignes = ecs.map(e => `<span>${escHtml(e.libelle)}</span><span>${escHtml(e.avant)}</span><span>${escHtml(e.apres)}</span>`+
    `<span style="color:var(--muted)">${e.motif ? escHtml(e.motif) : ''}</span>`).join('');
  const peut = (typeof IS_OF_ADMIN !== 'undefined' && IS_OF_ADMIN);
  return `<div class="of-conc" role="alert">
    <div class="of-accord-titre">L'OF ${escHtml(c.of_numero||'')} et ce dossier se contredisent</div>
    <div class="of-conc-lignes">
      <span class="tete"></span><span class="tete">Dossier</span><span class="tete">OF</span><span class="tete"></span>
      ${lignes}
    </div>
    ${produit ? `<div style="margin-top:6px;color:var(--text2)">Produit différent : si ce n'est pas le bon OF, retirez-le (croix de son onglet) et reliez le bon.</div>` : ''}
    ${peut && reportables.length ? `<div class="of-conc-actions">
      <button type="button" onclick="planningReporterOf(${entryId}, ${Number(c.of_id)}, '${escAttr(reportables.join(','))}', this)">Reporter les valeurs de l'OF sur le dossier</button>
      <span style="color:var(--muted)">${escHtml(ecs.filter(e => e.modifiable).map(e => e.libelle).join(', '))}</span>
    </div>` : ''}
  </div>`;
}
async function planningReporterOf(entryId, ofId, champs, btn){
  if(btn) btn.disabled = true;
  try{
    const r = await fetch('/api/of/'+encodeURIComponent(ofId)+'/planning', {method:'POST', credentials:'include',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({action:'relier', entry_id: entryId, champs: String(champs||'').split(',').filter(Boolean)})});
    const j = await r.json().catch(()=>({}));
    if(!r.ok) throw new Error(j.detail || 'Report impossible.');
    const zone = document.getElementById('of-conc-zone');
    if(zone) zone.innerHTML = '';
    showToast(j.message || 'Valeurs reportées.', 'success');
    try{ load(); }catch(e){}
  }catch(e){
    if(btn) btn.disabled = false;
    showToast((e && e.message) || 'Report impossible.', 'danger');
  }
}

function renderOfFicheAccord(a){
  const titre = a.autre_produit
    ? 'Fiche technique d\'un autre produit ?'
    : 'L\'OF et la fiche technique se contredisent';
  const lignes = (a.ecarts||[]).map(e =>
    `<span>${escHtml(e.libelle)}</span><span>${escHtml(e.of)}</span><span>${escHtml(e.fiche)}</span>`
  ).join('');
  return `<div class="of-accord" role="alert">
    <div class="of-accord-titre">${titre}</div>
    <div>${escHtml(a.message||'')}</div>
    <div class="of-accord-lignes">
      <span class="tete"></span><span class="tete">OF</span><span class="tete">Fiche</span>
      ${lignes}
    </div>
  </div>`;
}

/* ── Fiche technique choisie à la main (07/12/2026) ─────────────────────
   Comme pour l'OF : choisir une fiche existante, ou la créer dans MyProd.
   Le choix est enregistré sur le dossier (PUT /api/of/planning/{id}/fiche)
   et remplace le choix automatique partout : besoins matières, déstockage,
   aide conducteur, étiquettes. */
function ftcBarreHtml(entryId, data){
  const ref = data.fiche_reference || '';
  const main = !!data.fiche_forcee;
  return `<div class="ftc-barre">
    <span>Fiche <b>${escHtml(ref || ('#'+data.fiche_id))}</b></span>
    <span class="ftc-mode${main?' main':''}" title="${main?'Choisie à la main sur ce dossier : elle sert à tous les calculs.':'Trouvée par la référence produit, la machine et la laize du dossier.'}">${main?'choisie à la main':'automatique'}</span>
    <span class="ftc-esp"></span>
    ${IS_OF_ADMIN ? `<button type="button" class="ftc-btn" onclick="ftcChoixOuvrir(${entryId})">Changer de fiche</button>
    <button type="button" class="ftc-btn" onclick="ftcCreer(${entryId})" title="Formulaire de création de MyProd, dans un nouvel onglet ; la fiche créée est reliée à ce dossier">Créer une fiche</button>
    ${main?`<button type="button" class="ftc-btn" onclick="ftcAuto(${entryId})" title="Oublier le choix et revenir à la fiche trouvée par la référence produit">Choix automatique</button>`:''}` : ''}
  </div>`;
}
let _ftc = {entryId:null, rows:[], vise:-1, jeton:0, timer:null};
function ftcChoixOuvrir(entryId){
  const zone = document.getElementById('ftc-choix-zone');
  if(!zone) return;
  if(zone.firstChild){ zone.innerHTML=''; return; }
  const st = window._ofPlanningState || {};
  _ftc = {entryId, rows:[], vise:-1, jeton:0, timer:null};
  zone.innerHTML = `<div class="ftc-choix">
    <input type="text" id="ftc-q" autocomplete="off" placeholder="Rechercher une fiche (référence, format, support, machine…)" value="${escAttr(st.ref_produit||'')}">
    <div class="ftc-res" id="ftc-res"><div class="ftc-vide">Recherche…</div></div>
  </div>`;
  const q = document.getElementById('ftc-q');
  q.addEventListener('input', ()=>{ clearTimeout(_ftc.timer); _ftc.timer=setTimeout(ftcChercher,200); });
  q.addEventListener('keydown', e=>{
    if(e.key==='Escape'){ e.stopPropagation(); e.preventDefault(); if(q.value){ q.value=''; ftcChercher(); } else zone.innerHTML=''; return; }
    if(!_ftc.rows.length) return;
    if(e.key==='ArrowDown'||e.key==='ArrowUp'){
      e.preventDefault();
      _ftc.vise = Math.max(0, Math.min(_ftc.rows.length-1, _ftc.vise + (e.key==='ArrowDown'?1:-1)));
      ftcPeindre();
    }else if(e.key==='Enter' && _ftc.vise>=0){
      e.preventDefault(); ftcPrendre(_ftc.rows[_ftc.vise].id);
    }
  });
  requestAnimationFrame(()=>{ q.focus(); q.select(); });
  ftcChercher();
}
async function ftcChercher(){
  const q = document.getElementById('ftc-q');
  if(!q) return;
  const t = q.value.trim(), monJeton = ++_ftc.jeton;
  let r = null;
  try{
    const resp = await fetch('/api/fiches-techniques/list?limit=40'+(t?'&q='+encodeURIComponent(t):''), {credentials:'include'});
    r = await resp.json();
    if(!resp.ok) throw new Error((r&&r.detail)||'Recherche impossible.');
  }catch(e){
    if(monJeton===_ftc.jeton){ const res=document.getElementById('ftc-res'); if(res) res.innerHTML='<div class="ftc-vide" style="color:var(--danger)">'+escHtml(e.message||'Recherche impossible.')+'</div>'; }
    return;
  }
  if(monJeton!==_ftc.jeton) return;
  const actuelle = (window._ofPlanningState||{}).fiche_id;
  _ftc.rows = ((r&&r.rows)||[]).sort((a,b)=>(b.id===actuelle)-(a.id===actuelle));
  _ftc.vise = _ftc.rows.length?0:-1;
  ftcPeindre(t);
}
function ftcPeindre(t){
  const res = document.getElementById('ftc-res');
  if(!res) return;
  if(t===undefined){ const q=document.getElementById('ftc-q'); t=q?q.value.trim():''; }
  if(!_ftc.rows.length){ res.innerHTML = `<div class="ftc-vide">${t?'Aucun résultat pour « '+escHtml(t)+' ».':'Aucune fiche.'}</div>`; return; }
  const actuelle = (window._ofPlanningState||{}).fiche_id;
  res.innerHTML = _ftc.rows.map((f,i)=>{
    const det = [f.designation, f.format, f.support, f.machine, f.laize?('laize '+f.laize):''].filter(Boolean).map(x=>escHtml(String(x))).join(' · ');
    return `<button type="button" class="ftc-ligne${i===_ftc.vise?' vise':''}" data-i="${i}">
      <span style="min-width:0"><b>${escHtml(f.reference||('#'+f.id))}</b><small>${det||'—'}</small></span>
      <span class="ftc-act">${f.id===actuelle?'Fiche actuelle':'Choisir'}</span></button>`;
  }).join('');
  res.querySelectorAll('[data-i]').forEach(b=>b.addEventListener('click',()=>ftcPrendre(_ftc.rows[Number(b.dataset.i)].id)));
}
async function ftcEnregistrer(entryId, ficheId){
  const r = await fetch('/api/of/planning/'+encodeURIComponent(entryId)+'/fiche', {method:'PUT', credentials:'include',
    headers:{'Content-Type':'application/json'}, body: JSON.stringify({fiche_id: ficheId})});
  const j = await r.json().catch(()=>({}));
  if(!r.ok) throw new Error(j.detail || 'Enregistrement impossible.');
  return j;
}
// Rouvre la fenêtre sur l'onglet Fiche, avec la fiche à jour, et rafraîchit
// le planning (survol « Infos techniques », stock matière).
async function ftcRecharger(entryId){
  closeOfPreview(true);
  await openOfPreview(entryId);
  switchOfPreviewTab('fiche');
  try{ load(); }catch(e){}
}
async function ftcPrendre(ficheId){
  const entryId = _ftc.entryId;
  if(!entryId || !ficheId) return;
  try{
    const j = await ftcEnregistrer(entryId, ficheId);
    showToast('Fiche '+(j.reference||'')+' reliée au dossier.', 'success');
    await ftcRecharger(entryId);
  }catch(e){ showToast((e&&e.message)||'Enregistrement impossible.', 'danger'); }
}
async function ftcAuto(entryId){
  try{
    await ftcEnregistrer(entryId, null);
    showToast('Fiche : retour au choix automatique.', 'success');
    await ftcRecharger(entryId);
  }catch(e){ showToast((e&&e.message)||'Enregistrement impossible.', 'danger'); }
}
/* « Créer la fiche » : MyProd › Fiches techniques dans un nouvel onglet,
   formulaire prérempli depuis le dossier ; la fiche enregistrée y est reliée
   au dossier. Au retour sur cet onglet, la fenêtre se recharge. */
function ftcCreer(entryId){
  window.open('/prod?page=fiches&fiche=dossier-'+encodeURIComponent(entryId), '_blank', 'noopener');
  if(!window._ftcRetourBranche){
    window._ftcRetourBranche = true;
    window.addEventListener('focus', function(){
      const st = window._ofPlanningState;
      const ov = document.getElementById('of-preview-overlay');
      if(!st || !ov || st._ftcAttente == null) return;
      const id = st._ftcAttente; st._ftcAttente = null;
      ftcRecharger(id).catch(function(){});
    });
  }
  const st = window._ofPlanningState;
  if(st) st._ftcAttente = entryId;
}

function switchOfPreviewTab(tab){
  const titleEl   = document.getElementById('of-preview-title-txt');
  const dlWrap    = document.getElementById('of-dl-btn-wrap');
  const titles    = window._ofPreviewTitles || {};
  const defauts   = {of:'Ordre de fabrication', fiche:'Fiche technique', aide:'Feuille aide conducteur'};
  if(!document.getElementById('of-tab-pane-'+tab)) return;
  ['of','fiche','aide'].forEach(function(t){
    const pane = document.getElementById('of-tab-pane-'+t);
    const btn  = document.getElementById('of-tab-btn-'+t);
    const actif = t===tab;
    if(pane){
      pane.classList.toggle('hidden', !actif);
      // PDF chargé à la première ouverture de l'onglet (Safari, 26/11/2026).
      const cadre = actif ? pane.querySelector('iframe[data-src]') : null;
      if(cadre && !cadre.getAttribute('src')) requestAnimationFrame(function(){ cadre.src = cadre.getAttribute('data-src'); });
    }
    if(btn) btn.classList.toggle('active', actif);
  });
  if(titleEl) titleEl.innerHTML = titles[tab] || defauts[tab];
  if(dlWrap) dlWrap.style.display = tab==='of' ? '' : 'none';
}

function closeOfPreview(sansAdresse){
  const ov=document.getElementById('of-preview-overlay');
  if(ov) ov.remove();
  if(ov&&S.urlModale&&S.urlModale.cle==="of"){
    // La fenêtre du dossier reste dessous si l'aperçu a été ouvert depuis elle.
    const sous=S._urlSousOf; S._urlSousOf=null;
    S.urlModale=(sous&&document.querySelector("#mroot .mo"))?sous:null;
    if(!sansAdresse) planningSyncUrl();
  }
  window._ofPlanningState = null;
}

function _ofPlanningActiveOf(){
  const st = window._ofPlanningState; if(!st) return null;
  const id = st.activeOfId;
  return (st.ofs || []).find(o => o.id === id) || null;
}

function computePlanningOfTitle(){
  const st = window._ofPlanningState;
  if(!st) return 'Ordre de fabrication';
  const a = _ofPlanningActiveOf();
  if(a){
    const num = escHtml(a.of_numero || '—');
    const ref = a.reference ? ' — '+escHtml(a.reference) : '';
    return `OF ${num}${ref}`;
  }
  const exp = st.entry_numero_of ? escHtml(st.entry_numero_of) : '—';
  return `OF ${exp}`;
}

function computePlanningOfDlBtn(){
  const a = _ofPlanningActiveOf();
  // Tous les OF se téléchargent : sans PDF d'origine, le serveur génère l'OF
  // sur le modèle atelier (15/11/2026).
  if(!a) return '';
  return `<a href="/api/of/${a.id}/pdf" target="_blank" download
          style="display:flex;align-items:center;gap:6px;padding:6px 14px;border-radius:8px;
                 border:1.5px solid var(--accent);background:var(--accent-bg);color:var(--accent);
                 font-size:12px;font-weight:700;text-decoration:none;white-space:nowrap">
         <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"
              stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
           <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
           <polyline points="7 10 12 15 17 10"/>
           <line x1="12" y1="15" x2="12" y2="3"/>
         </svg>
         Télécharger
       </a>`;
}

function renderPlanningOfPaneInner(){
  const st = window._ofPlanningState;
  if(!st) return '';
  const isAdmin = (typeof IS_OF_ADMIN !== 'undefined' && IS_OF_ADMIN);
  const ofs = st.ofs || [];

  // Pas d'OF (refonte du 22/11/2026, revue le 26/11/2026). Les OF qui
  // correspondent au dossier sont cherchés d'office et proposés en tête, à
  // relier d'un clic : plus de carte « Relier un OF existant » à ouvrir pour
  // découvrir qu'il y en avait un. Restent deux gestes (créer, importer) et
  // une recherche par numéro pour un OF que la correspondance n'a pas trouvé.
  if(ofs.length === 0){
    if(!st.depuis && !st.depuisCharge) planningOfChargerDepuis();
    const dep = st.depuis || {};
    const dos = dep.dossier || {};
    const sugg = dep.suggestions || [];
    const choix = sugg.filter(o => o.selectionnable !== false);
    const ecartes = sugg.length - choix.length;
    const muted = 'font-size:12px;color:var(--muted)';
    const detail = [dos.ref_produit ? 'produit '+escHtml(dos.ref_produit) : '', dos.machine ? escHtml(dos.machine) : '',
      dos.date_livraison ? 'livraison '+escHtml(_ofpJour(dos.date_livraison)) : ''].filter(Boolean).join(' · ');
    const carte = (opts) => `<button type="button" onclick="${opts.onclick}" ${opts.dis?'disabled':''}
        style="display:flex;gap:12px;align-items:flex-start;text-align:left;padding:14px;border-radius:10px;
               border:1px solid ${opts.on?'var(--accent)':'var(--border)'};background:${opts.on?'var(--accent-bg)':'var(--bg)'};
               color:var(--text);cursor:${opts.dis?'default':'pointer'};font-family:inherit;opacity:${opts.dis?'.55':'1'};min-width:0">
        <span style="flex-shrink:0;color:${opts.on?'var(--accent)':'var(--text2)'};margin-top:1px">${opts.icon}</span>
        <span style="min-width:0"><span style="display:block;font-size:13px;font-weight:700;color:${opts.on?'var(--accent)':'var(--text)'}">${opts.titre}</span>
        <span style="display:block;${muted};margin-top:3px;overflow-wrap:anywhere">${opts.desc}</span></span></button>`;
    const svg = (p) => `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${p}</svg>`;
    const descCreer = dep.fiche
      ? 'Fiche '+escHtml(dep.fiche.reference||'')+((dep.commandes||[]).length?' · commande '+escHtml(dep.commandes.map(c=>c.numero+(c.ligne?'/L'+c.ligne:'')).join(', ')):'')
      : 'Prérempli depuis ce dossier, dans MyProd';
    // Correspondances, en tête quand il y en a : relier l'OF existant passe
    // avant en créer un second.
    let correspondances = '';
    if(!st.depuis){
      correspondances = `<div style="${muted}">Recherche des OF qui correspondent à ce dossier…</div>`;
    }else if(choix.length){
      correspondances = `<div style="border:1px solid var(--accent);border-radius:10px;background:var(--accent-bg);padding:12px 12px 6px">
          <div style="font-size:13px;font-weight:700;color:var(--accent);margin:0 2px 8px">${choix.length>1 ? choix.length+' OF correspondent à ce dossier' : 'Un OF correspond à ce dossier'}</div>
          ${choix.map(o => _ofpProposition(o, isAdmin)).join('')}
        </div>`;
    }
    const noteEcartes = (st.depuis && ecartes)
      ? `<div style="${muted}">${ecartes} OF du même numéro ou produit écarté${ecartes>1?'s':''} : déjà produit${ecartes>1?'s':''} ou relié${ecartes>1?'s':''} ailleurs.</div>` : '';
    const actions = isAdmin ? `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px;width:100%">
        ${carte({onclick:`planningOfCreer(${st.entryId})`, on:!!st.depuis && !choix.length, titre:"Créer l'OF",
          icon:svg('<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="12" y1="12" x2="12" y2="18"/><line x1="9" y1="15" x2="15" y2="15"/>'),
          desc:descCreer})}
        ${carte({onclick:`openOfImportFromPlanning(${st.entryId})`, on:false, titre:'Importer un PDF',
          icon:svg('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>'),
          desc:'Un OF reçu ou scanné en PDF'})}
      </div>
      ${st.pickerOpen ? renderPlanningOfPickerHtml()
        : `<button type="button" onclick="planningOfChercherAutre()" style="align-self:flex-start;border:none;background:none;padding:0;color:var(--accent);font:inherit;font-size:13px;font-weight:600;cursor:pointer;text-decoration:underline">${choix.length ? 'Relier un autre OF' : 'Relier un OF existant'} par son numéro</button>`}`
      : `<div style="${muted}">Le rattachement d'un OF est réservé à l'administration.</div>`;
    return `<div style="display:flex;flex-direction:column;gap:14px;padding:22px 24px;max-width:880px;margin:0 auto;width:100%;box-sizing:border-box">
      <div>
        <div style="font-size:15px;font-weight:700;color:var(--text)">Aucun OF relié à ce dossier</div>
        <div style="${muted};margin-top:4px">Numéro attendu : <strong style="color:var(--text)">${escHtml(st.entry_numero_of||'non renseigné')}</strong>${detail?' · '+detail:''}</div>
      </div>
      ${correspondances}
      ${noteEcartes}
      ${actions}
    </div>`;
  }

  // Au moins 1 OF : barre de sous-onglets + iframe + (admin) picker
  const subTabs = ofs.map(o => {
    const isActive = (o.id === st.activeOfId);
    const closeBtn = isAdmin
      ? `<span onclick="event.stopPropagation();removeOfFromCurrentPlanning(${o.id})"
             style="margin-left:6px;padding:1px 5px;border-radius:50%;color:var(--muted);cursor:pointer;font-size:13px;line-height:1"
             onmouseenter="this.style.background='var(--danger)';this.style.color='#fff'"
             onmouseleave="this.style.background='';this.style.color='var(--muted)'"
             title="Retirer cet OF du dossier">×</span>`
      : '';
    return `<button type="button" onclick="switchPlanningOfSubtab(${o.id})"
        style="display:inline-flex;align-items:center;padding:6px 12px;border-radius:8px;
               border:1px solid var(--border);background:${isActive?'var(--accent-bg)':'var(--bg)'};
               color:${isActive?'var(--accent)':'var(--text2)'};
               font-size:12px;font-weight:${isActive?'700':'600'};cursor:pointer;font-family:inherit;white-space:nowrap">
        ${escHtml(o.of_numero||'OF #'+o.id)}${closeBtn}</button>`;
  }).join('');

  const addBtn = isAdmin
    ? `<button type="button" onclick="togglePlanningOfPicker()"
          style="display:inline-flex;align-items:center;gap:4px;padding:6px 12px;border-radius:8px;
                 border:1px dashed var(--accent);background:transparent;color:var(--accent);
                 font-size:12px;font-weight:700;cursor:pointer;font-family:inherit;white-space:nowrap">
         ${st.pickerOpen ? 'Fermer' : '+ OF'}
       </button>`
    : '';

  const activeOf = _ofPlanningActiveOf();
  const iframeHtml = activeOf
    ? `<iframe class="of-preview-iframe" src="/api/of/${activeOf.id}/pdf-preview?v=${encodeURIComponent(activeOf.date_import || '')}"></iframe>`
    : '<div style="padding:24px;color:var(--muted);text-align:center">Sélectionne un OF</div>';

  const pickerHtml = st.pickerOpen ? renderPlanningOfPickerHtml() : '';

  return `<div style="display:flex;flex-direction:column;height:100%">
    <div style="display:flex;gap:6px;padding:8px 12px;border-bottom:1px solid var(--border);
                background:var(--card);flex-wrap:wrap;align-items:center">
      ${subTabs}${addBtn}
    </div>
    ${pickerHtml}
    <div style="flex:1;min-height:0">${iframeHtml}</div>
  </div>`;
}

function _ofpJour(iso){
  const s = String(iso||'');
  return /^\d{4}-\d{2}-\d{2}/.test(s) ? s.slice(8,10)+'/'+s.slice(5,7)+'/'+s.slice(0,4) : s;
}
function _ofpQte(q){
  const n = Number(q);
  return (q==null || q==='' || !isFinite(n)) ? '' : n.toLocaleString('fr-FR')+' étiq.';
}
/* Préremplissage et correspondances du dossier, une fois par ouverture. */
async function planningOfChargerDepuis(){
  const st = window._ofPlanningState; if(!st) return;
  st.depuisCharge = true;
  try{
    const r = await fetch('/api/of/planning/dossier/'+encodeURIComponent(st.entryId), {credentials:'include'});
    if(r.ok) st.depuis = await r.json();
  }catch(e){}
  if(window._ofPlanningState === st) _rerenderPlanningOfPane();
}
/* « Créer l'OF » : MyProd dans un nouvel onglet, sur ce dossier. Au retour
   sur cet onglet, le panneau se recharge pour montrer l'OF relié. */
function planningOfCreer(entryId){
  window.open('/prod?page=of&of=dossier-'+encodeURIComponent(entryId), '_blank', 'noopener');
  if(!window._ofpRetourBranche){
    window._ofpRetourBranche = true;
    window.addEventListener('focus', function(){
      const st = window._ofPlanningState;
      if(st && !(st.ofs||[]).length) refreshPlanningOfData().catch(function(){});
    });
  }
}
/* Un OF qui correspond au dossier, proposé d'office : un bouton le relie. */
function _ofpProposition(o, isAdmin){
  const infos = [o.reference?escHtml(o.reference):'', o.machine?escHtml(o.machine):'', o.delai?'délai '+escHtml(o.delai):'', _ofpQte(o.qte)].filter(Boolean).join(' · ');
  const cree = o.cree_le ? 'créé le '+escHtml(o.cree_le)+(o.par?' par '+escHtml(o.par):'') : '';
  return `<div style="display:flex;justify-content:space-between;align-items:center;gap:12px;padding:10px 12px;margin-bottom:6px;border-radius:8px;border:1px solid var(--border);background:var(--card)">
      <div style="min-width:0">
        <div style="font-size:13px;font-weight:700;color:var(--text)">${escHtml(o.of_numero||'OF #'+o.id)}
          ${o.raison?`<span style="margin-left:6px;padding:1px 7px;border-radius:999px;background:var(--bg);border:1px solid var(--border);font-size:11px;font-weight:600;color:var(--text2)">${escHtml(o.raison)}</span>`:''}</div>
        <div style="font-size:12px;color:var(--muted);margin-top:2px;overflow-wrap:anywhere">${[infos,cree].filter(Boolean).join(' · ')||'—'}</div>
        ${o.note?'<div style="font-size:12px;color:var(--text2);margin-top:2px;font-weight:600">'+escHtml(o.note)+'</div>':''}
      </div>
      <span style="display:flex;gap:6px;flex-shrink:0">
        <a href="/prod?page=of&of=${encodeURIComponent(o.id)}" target="_blank" rel="noopener" style="padding:7px 10px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text2);font-size:12px;font-weight:600;text-decoration:none;white-space:nowrap">Voir ↗</a>
        ${isAdmin?`<button type="button" onclick="planningOfRelierDirect(${o.id})" style="padding:7px 14px;border-radius:8px;border:none;background:var(--accent);color:white;cursor:pointer;font-size:12px;font-weight:700;font-family:inherit;white-space:nowrap">Relier</button>`:''}
      </span>
    </div>`;
}
function planningOfRelierDirect(id){
  const st = window._ofPlanningState; if(!st) return;
  st.pickerSel = new Set([id]);
  submitAttachOfsToPlanning();
}
function planningOfChercherAutre(){
  togglePlanningOfPicker();
  requestAnimationFrame(function(){ const el = document.getElementById('planning-of-picker-search'); if(el) el.focus(); });
}
/* Une ligne d'OF du sélecteur : toute la ligne se clique (comme le choix
   des commandes RVGI), aucune case à cocher. */
function _ofpLigne(o, st){
  // L'état vient du serveur (etat_des_of) : un OF déjà produit ou déjà relié
  // ici se voit mais ne se choisit pas (22/11/2026).
  const choisissable = o.selectionnable !== false;
  const sel = choisissable && st.pickerSel && st.pickerSel.has(o.id);
  const ton = o.etat==='produit' ? 'var(--danger)' : (o.etat==='deja' ? 'var(--muted)' : 'var(--warn)');
  const infos = [o.reference?escHtml(o.reference):'', o.machine?escHtml(o.machine):'', o.delai?'délai '+escHtml(o.delai):'', _ofpQte(o.qte)].filter(Boolean).join(' · ');
  const cree = o.cree_le ? 'créé le '+escHtml(o.cree_le)+(o.par?' par '+escHtml(o.par):'') : '';
  return `<div role="option" tabindex="${choisissable?0:-1}" aria-selected="${sel?'true':'false'}" aria-disabled="${choisissable?'false':'true'}" ${choisissable?`onclick="planningOfPickerBasculer(${o.id})" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();planningOfPickerBasculer(${o.id})}"`:''}
      style="display:flex;justify-content:space-between;align-items:center;gap:12px;padding:9px 12px;margin-bottom:6px;border-radius:8px;
             border:1px solid ${sel?'var(--accent)':'var(--border)'};background:${sel?'var(--accent-bg)':'var(--card)'};
             box-shadow:${sel?'inset 3px 0 0 var(--accent)':'none'};cursor:${choisissable?'pointer':'not-allowed'};opacity:${choisissable?'1':'.6'}">
      <div style="min-width:0">
        <div style="font-size:13px;font-weight:700;color:${sel?'var(--accent)':'var(--text)'}">${escHtml(o.of_numero||'OF #'+o.id)}
          ${o.raison?`<span style="margin-left:6px;padding:1px 7px;border-radius:999px;background:var(--bg);border:1px solid var(--border);font-size:11px;font-weight:600;color:var(--text2)">${escHtml(o.raison)}</span>`:''}</div>
        <div style="font-size:12px;color:var(--muted);margin-top:2px;overflow-wrap:anywhere">${infos||'—'}</div>
        ${o.note?'<div style="font-size:12px;color:'+ton+';margin-top:2px;font-weight:600">'+escHtml(o.note)+'</div>':''}
      </div>
      <div style="font-size:11px;color:var(--muted);white-space:nowrap;text-align:right">${cree}</div>
    </div>`;
}
function renderPlanningOfPickerHtml(){
  const st = window._ofPlanningState;
  if(!st) return '';
  st.pickerSel = st.pickerSel || new Set();
  const sugg = ((st.depuis||{}).suggestions)||[];
  const cherche = (st.pickerSearch||'').trim();
  // Sans recherche : les seules correspondances du dossier. Plus de liste
  // d'« OF récents » sans rapport, qui invitait à l'erreur (22/11/2026).
  let lignes = '', titre = '';
  const vide = t => `<div style="padding:14px;text-align:center;color:var(--muted);font-size:13px">${t}</div>`;
  if(st.pickerLoading){
    lignes = vide('Recherche…');
  }else{
    // Dossier sans OF : les correspondances sont déjà proposées au-dessus,
    // la recherche ne sert qu'au numéro tapé.
    const sansOf = !(st.ofs||[]).length;
    const liste = cherche ? (st.pickerResults||[]) : (sansOf ? [] : sugg);
    titre = cherche ? 'Résultats' : (sansOf ? '' : 'Correspondances');
    lignes = liste.length ? liste.map(o => _ofpLigne(o, st)).join('')
      : vide(cherche ? `Aucun OF pour « ${escHtml(cherche)} »`
        : (sansOf ? "Tapez un numéro d'OF, une référence produit ou une machine." : "Aucun OF ne correspond à ce dossier : créez-le, ou cherchez par numéro."));
  }
  const n = st.pickerSel.size;
  return `<div style="border:1px solid var(--border);border-radius:10px;background:var(--bg);padding:12px;width:100%;box-sizing:border-box;text-align:left">
    <input id="planning-of-picker-search" type="text" value="${escAttr(st.pickerSearch||'')}"
      placeholder="Chercher un OF (numéro, référence produit, machine)"
      oninput="onPlanningOfPickerSearchInput(this.value)"
      onkeydown="if(event.key==='Escape'){this.value='';onPlanningOfPickerSearchInput('')}"
      style="width:100%;box-sizing:border-box;background:var(--card);border:1px solid var(--border);border-radius:8px;
             padding:9px 12px;color:var(--text);font-size:13px;font-family:inherit;outline:none">
    ${titre?`<div style="font-size:11px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;color:var(--muted);margin:12px 2px 6px">${titre}</div>`:'<div style="height:8px"></div>'}
    <div role="listbox" aria-multiselectable="true" style="max-height:300px;overflow-y:auto">${lignes}</div>
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-top:10px;flex-wrap:wrap">
      <span style="font-size:12px;color:var(--muted)">${n ? n+' OF sélectionné'+(n>1?'s':'') : 'Cliquez sur un OF pour le choisir'}</span>
      <span style="display:flex;gap:8px">
        <button type="button" onclick="togglePlanningOfPicker()" style="padding:8px 14px;border-radius:8px;border:1px solid var(--border);background:var(--card);color:var(--text);cursor:pointer;font-size:13px;font-weight:600;font-family:inherit">Fermer</button>
        <button type="button" onclick="submitAttachOfsToPlanning()" ${n?'':'disabled'} style="padding:8px 14px;border-radius:8px;border:none;background:var(--accent);color:white;cursor:${n?'pointer':'default'};opacity:${n?'1':'.5'};font-size:13px;font-weight:700;font-family:inherit">Relier au dossier</button>
      </span>
    </div>
  </div>`;
}
function planningOfPickerBasculer(id){
  const st = window._ofPlanningState; if(!st) return;
  st.pickerSel = st.pickerSel || new Set();
  if(st.pickerSel.has(id)) st.pickerSel.delete(id); else st.pickerSel.add(id);
  const liste = document.querySelector('#of-tab-pane-of [role="listbox"]');
  const haut = liste ? liste.scrollTop : 0;
  _rerenderPlanningOfPane();
  const l2 = document.querySelector('#of-tab-pane-of [role="listbox"]');
  if(l2) l2.scrollTop = haut;
}

function _rerenderPlanningOfPane(){
  const pane = document.getElementById('of-tab-pane-of');
  if(pane) pane.innerHTML = renderPlanningOfPaneInner();
  const titleEl = document.getElementById('of-preview-title-txt');
  if(titleEl) titleEl.innerHTML = computePlanningOfTitle();
  const dlWrap = document.getElementById('of-dl-btn-wrap');
  if(dlWrap) dlWrap.innerHTML = computePlanningOfDlBtn();
}

function switchPlanningOfSubtab(ofId){
  const st = window._ofPlanningState; if(!st) return;
  st.activeOfId = ofId;
  _rerenderPlanningOfPane();
}

function togglePlanningOfPicker(){
  const st = window._ofPlanningState; if(!st) return;
  st.pickerOpen = !st.pickerOpen;
  // Les correspondances du dossier se chargent aussi depuis « + OF ».
  if(st.pickerOpen && !st.depuis && !st.depuisCharge) planningOfChargerDepuis();
  if(st.pickerOpen && (st.pickerResults||[]).length === 0){
    searchOfsForPlanningPicker('');
    return;
  }
  _rerenderPlanningOfPane();
}

let _planningOfPickerDeb = null;
function onPlanningOfPickerSearchInput(value){
  const st = window._ofPlanningState; if(!st) return;
  st.pickerSearch = value;
  clearTimeout(_planningOfPickerDeb);
  _planningOfPickerDeb = setTimeout(() => searchOfsForPlanningPicker(value), 200);
}

async function searchOfsForPlanningPicker(term){
  const st = window._ofPlanningState; if(!st) return;
  // Sans terme : rien à chercher, le sélecteur montre les correspondances.
  if(!(term||'').trim()){ st.pickerResults = []; st.pickerLoading = false; _rerenderPlanningOfPane(); return; }
  st.pickerLoading = true; _rerenderPlanningOfPane();
  try{
    // La recherche dit, OF par OF, s'il peut servir à CE dossier.
    const r = await fetch('/api/of/planning/dossier/'+encodeURIComponent(st.entryId)+'/recherche?q='+encodeURIComponent(term), {credentials:'include'});
    const data = await r.json();
    st.pickerResults = Array.isArray(data && data.items) ? data.items : [];
  }catch(e){
    st.pickerResults = [];
  }
  st.pickerLoading = false; _rerenderPlanningOfPane();
  // Restore focus + caret
  requestAnimationFrame(() => {
    const el = document.getElementById('planning-of-picker-search');
    if(el){ try{ el.focus(); el.setSelectionRange(el.value.length, el.value.length); }catch(e){} }
  });
}

async function submitAttachOfsToPlanning(){
  const st = window._ofPlanningState; if(!st) return;
  const ofIds = Array.from(st.pickerSel || []).filter(x => !isNaN(x));
  if(!ofIds.length){ showToast('Choisissez au moins un OF.','info'); return; }
  try{
    const r = await fetch('/api/admin/planning-of-links', {
      method: 'POST',
      credentials: 'include',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({planning_id: st.entryId, of_ids: ofIds}),
    });
    if(!r.ok){ const j = await r.json().catch(()=>({})); throw new Error(j.detail||'Erreur'); }
    st.pickerSel = new Set();
    // Re-fetch data complète pour avoir la nouvelle liste
    await refreshPlanningOfData();
    showToast(ofIds.length>1 ? ofIds.length+' OF reliés au dossier.' : 'OF relié au dossier.');
  }catch(e){
    showToast((e && e.message) || 'Erreur enregistrement','danger');
  }
}

async function removeOfFromCurrentPlanning(ofId){
  const st = window._ofPlanningState; if(!st) return;
  if(!confirm('Retirer cet OF du dossier ?')) return;
  try{
    const r = await fetch('/api/admin/planning-of-links', {
      method: 'DELETE',
      credentials: 'include',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({planning_id: st.entryId, of_id: ofId}),
    });
    if(!r.ok){ const j = await r.json().catch(()=>({})); throw new Error(j.detail||'Erreur'); }
    await refreshPlanningOfData();
  }catch(e){
    alert((e && e.message) || 'Erreur enregistrement');
  }
}

async function refreshPlanningOfData(){
  const st = window._ofPlanningState; if(!st) return;
  try{
    const r = await fetch('/api/of/planning/' + st.entryId, {credentials:'include'});
    const data = await r.json();
    st.ofs = Array.isArray(data.ofs) ? data.ofs.slice() : [];
    st.fiche_id = data.fiche_id || null;
    // Si l'OF actif n'est plus dans la liste, prendre le premier
    const stillExists = st.ofs.some(o => o.id === st.activeOfId);
    if(!stillExists){
      st.activeOfId = st.ofs.length > 0 ? st.ofs[0].id : null;
    }
    st.pickerOpen = false;
    st.pickerSearch = '';
    st.pickerResults = [];
    _rerenderPlanningOfPane();
    // Refresh aussi le badge si la fonction existe
    try{ if(typeof loadPendingOfCount === 'function') loadPendingOfCount(); }catch(e){}
  }catch(e){}
}

let _ofPlanningFile=null, _ofPlanningParsed=null, _ofPlanningEntryId=null;

async function openOfImportFromPlanning(entryId){
  _ofPlanningFile=null; _ofPlanningParsed=null; _ofPlanningEntryId=entryId;
  closeOfPreview();

  const ov=document.createElement('div');
  ov.className='of-preview-overlay';
  ov.id='of-planning-import-overlay';
  ov.innerHTML=`<div class="of-preview-modal" style="max-width:560px">
    <div class="of-preview-header">
      <span class="of-preview-title">Importer un OF</span>
      <button onclick="closeOfPlanningImport()" style="background:none;border:none;
        color:var(--muted);cursor:pointer;font-size:22px;line-height:1;font-family:inherit">×</button>
    </div>
    <div style="padding:24px">
      <div id="of-pl-dropzone"
           style="border:2px dashed var(--border);border-radius:12px;padding:36px 20px;
                  text-align:center;cursor:pointer;transition:all .15s"
           onclick="document.getElementById('of-pl-file').click()"
           ondragover="event.preventDefault();this.style.borderColor='var(--accent)';this.style.background='var(--accent-bg)'"
           ondragleave="this.style.borderColor='var(--border)';this.style.background=''"
           ondrop="ofPlanningHandleDrop(event)">
        <div style="font-size:14px;font-weight:700;color:var(--text);margin-bottom:6px">
          Déposer le PDF de l'OF ici
        </div>
        <div style="font-size:12px;color:var(--muted)">ou cliquer pour parcourir</div>
        <input type="file" id="of-pl-file" accept=".pdf" style="display:none"
               onchange="ofPlanningHandleFile(this.files[0])">
      </div>
      <div id="of-pl-status" style="margin-top:12px;font-size:12px;color:var(--muted);text-align:center"></div>
    </div>
  </div>`;
  document.body.appendChild(ov);
}

function closeOfPlanningImport(){
  const ov=document.getElementById('of-planning-import-overlay');
  if(ov) ov.remove();
}

function ofPlanningHandleDrop(evt){
  evt.preventDefault();
  const dz=document.getElementById('of-pl-dropzone');
  if(dz){ dz.style.borderColor='var(--border)'; dz.style.background=''; }
  const f=evt.dataTransfer?.files?.[0];
  if(f && f.name.toLowerCase().endsWith('.pdf')) ofPlanningHandleFile(f);
  else showToast('Fichier PDF requis.','danger');
}

async function ofPlanningHandleFile(file){
  if(!file) return;
  _ofPlanningFile=file;
  const st=document.getElementById('of-pl-status');
  if(st) st.textContent='Analyse du PDF en cours…';

  const fd=new FormData();
  fd.append('file',file);
  let parsed;
  try{
    const r=await fetch('/api/of/parse',{method:'POST',credentials:'include',body:fd});
    if(!r.ok){ const j=await r.json(); throw new Error(j.detail||'Erreur parsing'); }
    parsed=await r.json();
  }catch(e){
    if(st) st.textContent='';
    showToast(e.message||'Erreur lecture PDF.','danger');
    return;
  }

  let entryNoOf='';
  try{
    const re=await fetch('/api/of/planning/'+_ofPlanningEntryId,{credentials:'include'});
    const de=await re.json();
    entryNoOf=(de.entry_numero_of||'').trim();
  }catch(e){}

  const pdfNoOf=(parsed.of_numero||'').trim();

  // Stocker dès maintenant pour que 'C'est correct' puisse enchaîner directement
  _ofPlanningParsed=parsed;

  if(entryNoOf && pdfNoOf && entryNoOf.toLowerCase()!==pdfNoOf.toLowerCase()){
    const ov2=document.createElement('div');
    ov2.className='of-preview-overlay';
    ov2.id='of-mismatch-overlay';
    ov2.innerHTML=`<div class="of-mismatch-modal">
      <div style="font-size:15px;font-weight:700;color:var(--warn)">
        ⚠ Numéros d'OF différents
      </div>
      <div style="font-size:13px;color:var(--text2);line-height:1.6">
        Le PDF importé correspond à l'OF
        <strong style="color:var(--warn)">${escHtml(pdfNoOf||'inconnu')}</strong>,
        mais ce dossier est associé à l'OF
        <strong style="color:var(--text)">${escHtml(entryNoOf)}</strong>.
        <br><br>
        Si c'est volontaire (correction de référence, OF reliquat, etc.) tu peux continuer.
        Sinon, annule et vérifie le fichier.
      </div>
      <div style="display:flex;justify-content:flex-end;gap:10px">
        <button onclick="(function(){const o=document.getElementById('of-mismatch-overlay');if(o)o.remove();closeOfPlanningImport();})()"
          style="padding:9px 20px;border-radius:8px;border:1.5px solid var(--border);
                 background:transparent;color:var(--text);font-size:13px;font-weight:600;
                 cursor:pointer;font-family:inherit">
          Annuler
        </button>
        <button onclick="(function(){const o=document.getElementById('of-mismatch-overlay');if(o)o.remove();ofPlanningShowValidationForm();})()"
          style="padding:9px 20px;border-radius:8px;border:none;background:var(--accent);
                 color:#000;font-size:13px;font-weight:700;cursor:pointer;font-family:inherit">
          C'est correct
        </button>
      </div>
    </div>`;
    document.body.appendChild(ov2);
    return;
  }

  ofPlanningShowValidationForm();
}

function ofPlanningShowValidationForm(){
  const p=_ofPlanningParsed||{};
  const OF_FIELD_LABELS={
    of_numero:'OF n°', date_creation:'Date création', delai_client:'Délai client',
    reference:'Référence', machine:'Machine', laize:'Laize (mm)',
    format:'Format', matiere:'Matière', qte_etiquettes:'Qté étiquettes',
    qte_bobines:'Qté bobines', metrage:'Métrage',
    conditionnement:'Conditionnement', nb_mandrins:'Nb mandrins',
  };
  const rows=Object.entries(OF_FIELD_LABELS).map(([k,lbl])=>{
    const val=p[k]!=null?String(p[k]):'';
    const missing=!val;
    return `<tr style="${missing?'background:rgba(251,191,36,.06)':''}">
      <td style="padding:7px 10px;font-size:11px;font-weight:700;color:var(--muted);
                 text-transform:uppercase;letter-spacing:.4px;width:40%">${escHtml(lbl)}</td>
      <td style="padding:7px 10px">
        <input id="of-pl-field-${k}" value="${escAttr(val)}" data-key="${k}"
               style="width:100%;padding:7px 10px;border:1px solid ${missing?'var(--warn)':'var(--border)'};
                      border-radius:8px;background:var(--bg);color:var(--text);font-size:13px;
                      font-family:inherit;box-sizing:border-box">
      </td>
    </tr>`;
  }).join('');

  const ov=document.getElementById('of-planning-import-overlay');
  if(!ov) return;
  ov.querySelector('.of-preview-modal').innerHTML=`
    <div class="of-preview-header">
      <span class="of-preview-title">Vérifier et valider l'OF</span>
      <button onclick="closeOfPlanningImport()" style="background:none;border:none;
        color:var(--muted);cursor:pointer;font-size:22px;line-height:1;font-family:inherit">×</button>
    </div>
    <div style="flex:1;overflow-y:auto;padding:0 24px">
      <table style="width:100%;border-collapse:collapse;margin:12px 0">${rows}</table>
    </div>
    <div style="padding:16px 24px;border-top:1px solid var(--border);display:flex;
                justify-content:flex-end;gap:10px">
      <button onclick="closeOfPlanningImport()"
        style="padding:9px 18px;border-radius:8px;border:1.5px solid var(--border);
               background:transparent;color:var(--text);font-size:13px;font-weight:600;
               cursor:pointer;font-family:inherit">
        Annuler
      </button>
      <button onclick="ofPlanningSubmitImport()"
        style="padding:9px 20px;border-radius:8px;border:none;background:var(--accent);
               color:#000;font-size:13px;font-weight:700;cursor:pointer;font-family:inherit">
        Valider l'import
      </button>
    </div>`;
}

async function ofPlanningSubmitImport(){
  if(!_ofPlanningFile || !_ofPlanningParsed) return;
  const data={..._ofPlanningParsed};
  document.querySelectorAll('[id^="of-pl-field-"]').forEach(inp=>{
    data[inp.dataset.key]=inp.value.trim()||null;
  });

  const fd=new FormData();
  fd.append('file',_ofPlanningFile);
  fd.append('data',JSON.stringify(data));
  try{
    const r=await fetch('/api/of/validate',{method:'POST',credentials:'include',body:fd});
    if(!r.ok){ const j=await r.json(); throw new Error(j.detail||'Erreur import'); }
    const res=await r.json().catch(()=>({}));
    closeOfPlanningImport();
    // Recharger le panneau : sans ça l'iframe restait sur l'OF précédent et
    // l'utilisateur croyait que son nouvel aperçu n'avait pas été pris en compte.
    if(res && res.id){ try{ const st=window._ofPlanningState; if(st) st.activeOfId=res.id; }catch(e){} }
    await refreshPlanningOfData();
    showToast(res && res.replaced
      ? 'OF remplacé et relié au dossier.'
      : 'OF importé et relié au dossier.','success');
  }catch(e){
    showToast(e.message||'Erreur lors de l\'import.','danger');
  }
}

function openInsert(afterId){
  if(!CAN_EDIT) return;
  // Inséré à un endroit précis : le dossier est placé, pas « à placer » —
  // sinon la timeline le renverrait en fin de file.
  document.getElementById("mroot").innerHTML=modalHTML(
    "Insérer un dossier après",
    dossierFields("","","","","","","","","",8,"attente",false,0),
    "Insérer",`submitInsert(${afterId})`
  ,"","",false,"md--dossier");
}
async function submitInsert(afterId){
  const d=getFormData(false);
  if(!d.numero_of){ showToast("Numéro d'OF requis.","danger"); return; }
  if(!await confirmerRefEnAttente(d.ref_produit)) return;
  try{
    await api(`/machines/${MID}/insert-after/${afterId}`,{method:"POST",body:JSON.stringify({reference:d.numero_of,...d})});
    closeM();load();
    showToast("Dossier inséré.","success");
  }catch(e){
    showToast(apiErrorMessage(e,"Insertion impossible."),"danger");
  }
}

function fMin(m){
  if(m==null||m===""||isNaN(m)) return "—";
  const n=Number(m);
  const hh=Math.floor(n/60),mm=Math.round(n%60);
  return hh>0?hh+"h "+String(mm).padStart(2,"0")+"min":mm+"min";
}
function fN(n){
  if(n==null||n===""||isNaN(n)) return "0";
  const x=Number(n);
  return x>=1e6?x.toLocaleString("fr-FR"):String(Math.round(x*10)/10);
}
function dsCatCls(cat){
  const c=String(cat||"").toLowerCase();
  if(c==="calage") return "ds-cat-calage";
  if(c==="production") return "ds-cat-production";
  if(c==="arret") return "ds-cat-arret";
  if(c==="nettoyage") return "ds-cat-nettoyage";
  return "";
}
function renderDossierStatsBody(d){
  if(!d) return '<div class="ds-empty">Chargement…</div>';
  const tt=d.temps_totaux||{};
  const q=d.quantites||{};
  // Temps machine engagee = production + arrets. C'est une grandeur utile,
  // mais elle etait affichee sous le mot « Production », juste au-dessus d'un
  // tableau ou le meme mot designait la production nette : deux chiffres, un
  // seul nom, sur le meme ecran. Elle a desormais son propre libelle.
  const prodInclArrets=Number(tt.production_min||0)+Number(tt.arret_min||0);
  if(!d.nb_saisies){
    return '<div class="ds-empty">Aucune saisie de production trouvée pour ce dossier sur cette machine.</div>';
  }
  let html=`<div class="ds-stats">
    <div class="ds-stat"><div class="ds-stat-lbl">Durée totale</div><div class="ds-stat-val">${fMin(tt.duree_totale_min)}</div></div>
    <div class="ds-stat"><div class="ds-stat-lbl">Saisies</div><div class="ds-stat-val">${fN(d.nb_saisies)}</div></div>
    <div class="ds-stat"><div class="ds-stat-lbl">Étiquettes</div><div class="ds-stat-val">${fN(q.etiquettes)}</div></div>
    <div class="ds-stat"><div class="ds-stat-lbl">Métrage</div><div class="ds-stat-val">${fN(q.metrage_m)} m</div></div>
    <div class="ds-stat"><div class="ds-stat-lbl">Vitesse</div><div class="ds-stat-val">${d.vitesse_aberrante?'<span style="color:var(--danger);font-weight:400">erreur saisie</span>':(Number(d.vitesse_m_min)>0?Number(d.vitesse_m_min).toFixed(2)+' m/min':'—')}</div></div>
  </div>`;
  html+=`<div class="ds-section">${icon("clock",13)} Temps</div>
  <div class="ds-time-kpi">
    <div class="ds-time-card"><div class="ds-tc-lbl">${icon("wrench",12)} Calage</div><div class="ds-tc-val">${fMin(tt.calage_min)}</div></div>
    <div class="ds-time-card"><div class="ds-tc-lbl">${icon("play",12)} Production</div><div class="ds-tc-val">${fMin(tt.production_min)}</div></div>
    <div class="ds-time-card"><div class="ds-tc-lbl">${icon("alert-triangle",12)} Arrêts</div><div class="ds-tc-val">${fMin(tt.arret_min)}</div></div>
    ${Number(tt.nettoyage_min||0)>0?`<div class="ds-time-card"><div class="ds-tc-lbl">${icon("droplet",12)} Nettoyage</div><div class="ds-tc-val">${fMin(tt.nettoyage_min)}</div></div>`:""}
    <div class="ds-time-card" title="Production + arrêts — le temps pendant lequel la machine était engagée sur le dossier"><div class="ds-tc-lbl">${icon("activity",12)} Machine engagée</div><div class="ds-tc-val">${fMin(prodInclArrets)}</div></div>
  </div>`;
  const cats=d.by_category||[];
  if(cats.length){
    html+=`<div class="ds-section">${icon("layers",13)} Répartition par catégorie</div>
    <div class="ds-tbl-wrap"><table class="ds-tbl"><thead><tr><th>Catégorie</th><th>Durée</th></tr></thead><tbody>`;
    cats.forEach(c=>{
      if(!c.minutes) return;
      html+=`<tr><td class="${dsCatCls(c.category)}">${escHtml(c.label||c.category)}</td><td>${fMin(c.minutes)}</td></tr>`;
    });
    html+=`</tbody></table></div>`;
  }
  const ops=d.by_operation||[];
  if(ops.length){
    html+=`<div class="ds-section">${icon("bar-chart-2",13)} Répartition par code opération</div>
    <div class="ds-tbl-wrap"><table class="ds-tbl"><thead><tr><th>Code</th><th>Opération</th><th>Cat.</th><th>Saisies</th><th>Durée</th></tr></thead><tbody>`;
    ops.forEach(r=>{
      html+=`<tr>
        <td style="font-weight:700;color:var(--text)">${escHtml(r.code)}</td>
        <td>${escHtml(r.label||"")}</td>
        <td class="${dsCatCls(r.category)}">${escHtml(r.category||"")}</td>
        <td>${fN(r.count)}</td>
        <td>${fMin(r.minutes)}</td>
      </tr>`;
    });
    html+=`</tbody></table></div>`;
  }
  const ops2=d.operateurs||[];
  if(ops2.length){
    html+=`<div class="ds-section">${icon("users",13)} Opérateurs</div>
    <div class="ds-tbl-wrap"><table class="ds-tbl"><thead><tr><th>Opérateur</th><th>Saisies</th><th>Calage</th><th>Prod</th><th>Arrêts</th><th>Nettoyage</th><th>Total</th></tr></thead><tbody>`;
    ops2.forEach(r=>{
      html+=`<tr>
        <td style="font-weight:600;color:var(--text)">${escHtml(r.operateur||"?")}</td>
        <td>${fN(r.nb_saisies)}</td>
        <td>${fMin(r.calage_min)}</td>
        <td>${fMin(r.prod_min)}</td>
        <td>${fMin(r.arret_min)}</td>
        <td>${fMin(r.nettoyage_min)}</td>
        <td>${fMin(r.minutes)}</td>
      </tr>`;
    });
    html+=`</tbody></table></div>`;
  }
  return html;
}
async function openDossierStatsModal(entryId){
  const e=S.entries.find(x=>x.id===entryId);
  planningModaleOuverte("stats",entryId);
  const ref=(e&&(e.numero_of||e.reference))||"Dossier";
  document.getElementById("mroot").innerHTML=`<div class="mo" onclick="if(event.target===this)closeM()"><div class="md md--stats">
    <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:20px;gap:12px">
      <h3 style="margin:0;font-size:18px;font-family:var(--mono);color:var(--text);display:flex;align-items:center;gap:8px">${icon("bar-chart-2",18)} ${escHtml(ref)}</h3>
      <button type="button" class="btn-s" onclick="closeM()">Fermer</button>
    </div>
    <div id="ds-body"><div class="ds-empty">Chargement des statistiques…</div></div>
  </div></div>`;
  try{
    const d=await api(`/machines/${MID}/entries/${entryId}/production-stats`);
    const el=document.getElementById("ds-body");
    if(el) el.innerHTML=renderDossierStatsBody(d);
  }catch(err){
    const el=document.getElementById("ds-body");
    const msg=err&&err.message?err.message:"Erreur lors du chargement";
    if(el) el.innerHTML=`<div class="ds-empty">${escHtml(msg)}</div>`;
  }
}

// ── Annuler l'annulation d'un dossier ───────────────────────────
// Même rétablissement que MyProd > Saisies : la saisie d'annulation du créneau
// redevient la fin de production, les saisies du cycle perdent la mention
// « cycle annulé », le créneau retrouve son état (en cours si la machine tourne
// encore dessus) et la mémoire produit est remise d'aplomb.
async function annulerAnnulationPlanning(entryId){
  let ap;
  try{ ap=await apiAbs(`/api/saisies/planning/${entryId}/annulation`); }
  catch(e){ showToast(apiErrorMessage(e,"Lecture de l'annulation impossible."),"danger"); return; }
  if(!ap||!ap.retablissable){ showToast((ap&&ap.raison)||"Rétablissement impossible.","danger"); return; }
  const old=document.getElementById("annul-retab-ov"); if(old) old.remove();
  const sansChoix=ap.sans_trace||ap.conversion||(ap.trace_deja_fin&&ap.fin_dossier!=null);
  const lignes=ap.sans_trace?`<p style="margin:0 0 10px;color:var(--text2)">${escHtml(ap.raison)}</p>`:
    `<div style="font-size:12px;line-height:1.7;margin-bottom:10px">
      <div><span style="color:var(--muted)">Dossier</span> · <b>${escHtml(ap.no_dossier||"-")}</b> · ${escHtml(ap.machine||"")}</div>
      <div><span style="color:var(--muted)">Annulation</span> · ${escHtml(String(ap.date||"").slice(0,16).replace("T"," "))} · ${escHtml(ap.motif||"")}</div>
      <div><span style="color:var(--muted)">Saisies du cycle</span> · ${Number(ap.nb_saisies||0)}</div>
    </div>
    <p style="margin:0 0 10px;font-size:11.5px;color:var(--muted)">La saisie d'annulation redevient la fin de production${ap.conversion?" d'origine":""}, les saisies du cycle perdent la mention « cycle annulé ». Si la machine tourne encore sur ce dossier, il repasse en cours.</p>`;
  const choix=sansChoix?"":`<div style="margin:6px 0 4px;font-weight:600;font-size:12px">À la fin de production, le dossier était :</div>
    <label style="display:flex;gap:8px;align-items:center;font-size:12px;cursor:pointer"><input type="radio" name="annul-retab-fin" value="1"> Terminé</label>
    <label style="display:flex;gap:8px;align-items:center;font-size:12px;cursor:pointer;margin-top:4px"><input type="radio" name="annul-retab-fin" value="0"> À reprendre plus tard</label>`;
  const ov=document.createElement("div");
  ov.id="annul-retab-ov";
  ov.style.cssText="position:fixed;inset:0;z-index:12000;background:rgba(0,0,0,.5);display:flex;align-items:center;justify-content:center;padding:16px";
  ov.innerHTML=`<div style="width:100%;max-width:460px;background:var(--card,var(--bg));border:1px solid var(--border2);border-radius:12px;padding:16px 18px">
    <h3 style="margin:0 0 12px;font-size:15px">Annuler l'annulation du dossier</h3>
    ${lignes}${choix}
    <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px">
      <button type="button" class="btn-s" id="annul-retab-no">Fermer</button>
      <button type="button" class="btn-p" id="annul-retab-ok">Annuler l'annulation</button>
    </div></div>`;
  ov.addEventListener("click",ev=>{ if(ev.target===ov) ov.remove(); });
  document.body.appendChild(ov);
  ov.querySelector("#annul-retab-no").onclick=()=>ov.remove();
  ov.querySelector("#annul-retab-ok").onclick=async()=>{
    let fin=null;
    if(!sansChoix){
      const r=ov.querySelector('input[name="annul-retab-fin"]:checked');
      if(!r){ showToast("Préciser si le dossier était terminé ou à reprendre.","danger"); return; }
      fin=r.value==="1";
    }
    const btn=ov.querySelector("#annul-retab-ok"); btn.disabled=true;
    try{
      const res=await apiAbs(`/api/saisies/planning/${entryId}/annuler-annulation`,{method:"POST",body:JSON.stringify({fin_dossier:fin})});
      ov.remove();
      closeM();
      await load();
      showToast(res&&res.planning==="en_cours"?"Annulation retirée — dossier de nouveau en cours.":"Annulation retirée.","success");
    }catch(e){ btn.disabled=false; showToast(apiErrorMessage(e,"Rétablissement impossible."),"danger"); }
  };
}

// `sansAdresse` : fermeture technique — Retour du navigateur, ou fenêtre qui
// en remplace aussitôt une autre (closeM(true);openFscRapport(…)) : sans lui,
// le recul d'historique de la fermeture refermerait la nouvelle fenêtre.
// Appelée sans argument partout ailleurs (onclick="closeM()").
function closeM(sansAdresse){
  document.getElementById("mroot").innerHTML="";
  if(typeof _histFermee==="function") _histFermee();
  if(S.urlModale&&S.urlModale.cle!=="of"){
    S.urlModale=null;
    if(!sansAdresse) planningSyncUrl();
  }
  _dossierEditId=null;
  // Un enregistrement à la volée (case FSC) a modifié le dossier : le planning
  // est rechargé maintenant que la modale est fermée, badge FSC compris.
  if(_planningNeedsReload){ _planningNeedsReload=false; load(); }
}

function exportDossiers(){
  if(!S.entries||!S.entries.length) return alert("Aucun dossier à exporter");
  const statLabel=s=>s==="en_cours"?"En cours":s==="termine"?"Terminé":"En attente";
  const reelLabel=r=>{
    if(r==="reellement_termine") return "Saisie terminée";
    if(r==="reellement_en_saisie") return "En saisie";
    return "";
  };
  const rows=S.entries.map(e=>{
    const base={
    "Client":       e.client||"",
    "Format":       e.format_l&&e.format_h?`${e.format_l}×${e.format_h} mm`:"",
    "Réf OF":       e.numero_of||e.reference||"",
    "Réf produit":  e.ref_produit||"",
    "Laize":        e.laize!=null?e.laize:"",
    "Livraison":    e.date_livraison||"",
    "Commentaire":  e.commentaire||"",
    "Exigences prod.": e.exigences_production||"",
    "Durée (h)":    e.duree_heures||0,
    "Statut":       statLabel(e.statut),
    "Déstocké RVGI": e.destockage_rvgi==="done"?"Oui":"Non",
    };
    if(hasSaisieReelle()) base["Saisie réelle"]=reelLabel(e.statut_reel);
    return base;
  });
  const ws=XLSX.utils.json_to_sheet(rows);
  const colW=[18,16,14,14,8,12,24,10,12,14,10];
  ws["!cols"]=colW.map(w=>({wch:w}));
  const wb=XLSX.utils.book_new();
  const mName=(S.machine&&S.machine.nom)||"planning";
  XLSX.utils.book_append_sheet(wb,ws,mName.slice(0,31));
  const d=new Date();
  const ts=`${d.getFullYear()}${String(d.getMonth()+1).padStart(2,"0")}${String(d.getDate()).padStart(2,"0")}`;
  XLSX.writeFile(wb,`planning_${mName.replace(/[^a-zA-Z0-9]/g,"_")}_${ts}.xlsx`);
}

async function openImportOrphan(){
  if(!CAN_EDIT) return;
  document.getElementById("mroot").innerHTML=`<div class="mo" onclick="if(event.target===this)closeM()"><div class="md" style="max-width:620px">
    <h3 style="margin:0 0 6px;font-size:16px;font-family:var(--mono)">Importer un dossier depuis les saisies</h3>
    <p style="margin:0 0 16px;font-size:12px;color:var(--muted)">Dossiers saisis en production sur cette machine, non encore au planning.</p>
    <div id="orphan-list" style="max-height:50vh;overflow-y:auto"><div style="padding:24px;text-align:center;color:var(--muted)">Chargement…</div></div>
    <div class="md-acts" style="display:flex;justify-content:flex-end;margin-top:16px"><button class="btn-s" onclick="closeM()">Fermer</button></div>
  </div></div>`;
  try{
    const r=await api(`/machines/${MID}/orphan-dossiers`);
    const list=r.dossiers||[];
    const el=document.getElementById("orphan-list");
    if(!el) return;
    if(list.length===0){
      el.innerHTML='<div style="padding:24px;text-align:center;color:var(--muted)">Aucun dossier orphelin trouvé sur cette machine.</div>';
      return;
    }
    el.innerHTML=`<table style="width:100%;border-collapse:collapse;font-size:12px">
      <thead><tr style="border-bottom:2px solid var(--border2);text-align:left">
        <th style="padding:8px 6px;color:var(--muted);font-weight:600">Réf / OF</th>
        <th style="padding:8px 6px;color:var(--muted);font-weight:600">Client</th>
        <th style="padding:8px 6px;color:var(--muted);font-weight:600">Début</th>
        <th style="padding:8px 6px;color:var(--muted);font-weight:600">Fin</th>
        <th style="padding:8px 6px;color:var(--muted);font-weight:600">Durée</th>
        <th style="padding:8px 6px"></th>
      </tr></thead><tbody>${list.map(d=>{
        const fdt=s=>{if(!s)return"—";try{const x=new Date(s);return x.toLocaleDateString("fr-FR",{day:"2-digit",month:"2-digit"})+" "+x.toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"})}catch(e){return s}};
        const dur=d.duree_reelle?d.duree_reelle.toFixed(1)+"h":"—";
        const st=d.has_end?'<span style="color:var(--muted)">Terminé</span>':'<span style="color:var(--accent)">En cours</span>';
        return`<tr style="border-bottom:1px solid var(--border)">
          <td style="padding:8px 6px;font-weight:600;font-family:var(--mono)">${escAttr(d.no_dossier)}</td>
          <td style="padding:8px 6px">${escAttr(d.client||"—")}</td>
          <td style="padding:8px 6px;font-size:11px">${fdt(d.first_start)}</td>
          <td style="padding:8px 6px;font-size:11px">${fdt(d.last_end)}</td>
          <td style="padding:8px 6px;font-family:var(--mono)">${dur}</td>
          <td style="padding:8px 6px;text-align:right">
            <button type="button" class="btn-p" style="padding:5px 12px;font-size:11px" onclick="submitImportOrphan('${escAttr(d.no_dossier)}',this)">Ajouter</button>
          </td>
        </tr>`;
      }).join("")}</tbody></table>`;
  }catch(e){
    const el=document.getElementById("orphan-list");
    if(el) el.innerHTML='<div style="padding:24px;text-align:center;color:var(--danger)">Erreur de chargement.</div>';
  }
}

async function submitImportOrphan(ref,btn){
  if(!CAN_EDIT) return;
  btn.disabled=true;btn.textContent="…";
  try{
    await api(`/machines/${MID}/import-orphan`,{method:"POST",body:JSON.stringify({no_dossier:ref})});
    closeM();load();
  }catch(e){
    btn.disabled=false;btn.textContent="Ajouter";
    let msg="Erreur lors de l'import.";
    try{const j=await e.json();if(j&&j.detail)msg=typeof j.detail==="string"?j.detail:JSON.stringify(j.detail);}catch(x){}
    alert(msg);
  }
}

function changeMachine(v){
  const id=parseInt(v,10);
  if(!id||!isFinite(id))return;
  localStorage.setItem("mysifa.planning.lastMachine",String(id));
  const sp=new URLSearchParams();
  sp.set("machine",String(id));
  appendPlanningVueParam(sp);
  location.href="/planning?"+sp.toString();
}

function setView(v){
  S.view=v;
  localStorage.setItem("mysifa.planning.view",v);
  load();
}

function openHorairesModal(ds, di){
  if(!CAN_EDIT) return;
  if(!S.machine) return;
  if(ds) planningModaleOuverte("horaires",ds);
  // Lire les horaires actuels pour cette date (override ou hebdo)
  const dateObj = ds ? new Date(ds) : new Date();
  const wh=getWhForDate(di,dateObj,ds,true);
  const s=wh.s,e=wh.e;
  const dn = {1:"Lundi",2:"Mardi",3:"Mercredi",4:"Jeudi",5:"Vendredi",6:"Samedi"}[di]||"Jour";
  // Afficher la date lisible
  const dateLabel = ds ? new Date(ds+'T12:00:00').toLocaleDateString('fr-FR',{weekday:'long',day:'numeric',month:'long'}) : dn;
  const hasOverride = !!(ds && S.dayHoraires && S.dayHoraires[ds]);
  const isJe = !!(hasOverride && S.dayHoraires[ds].je===1);
  document.getElementById("mroot").innerHTML=modalHTML(
    `Plage horaire — ${dateLabel}`,
    `<p style="font-size:12px;color:var(--muted);margin:-8px 0 12px">
      Horaire pour ce jour uniquement${hasOverride?' <span style="color:var(--accent);font-weight:700">· Override actif</span>':''}.
    </p>
    <label style="display:flex;align-items:center;gap:8px;padding:10px 12px;border:1px solid var(--border);border-radius:10px;background:var(--bg);cursor:pointer;margin-bottom:14px;font-size:13px">
      <input type="checkbox" id="f-h-je" ${isJe?'checked':''} onchange="onDayJeToggle()">
      <span style="font-weight:600;color:var(--text)">Journée entière (3 équipes 8 h — 00:00 → 23:59)</span>
    </label>
    <div class="fd"><label>Début (HH:MM)</label><input type="text" inputmode="numeric" placeholder="07:00" id="f-h-start" value="${fracToTimeInput(s)}" ${isJe?'disabled':''}></div>
    <div class="fd"><label>Fin de journée (HH:MM)</label><input type="text" inputmode="numeric" placeholder="19:00" id="f-h-end" value="${fracToTimeInput(e)}" ${isJe?'disabled':''}></div>
    ${hasOverride?`<div style="margin-top:10px;text-align:right"><button type="button" class="btn-s" style="color:var(--danger);border-color:var(--danger)" onclick="resetHorairesDate('${ds}')">Réinitialiser au modèle hebdo</button></div>`:''}`,
    "Enregistrer",
    `submitHoraires('${ds}')`
  );
}

function onDayJeToggle(){
  const je=document.getElementById("f-h-je");
  const s=document.getElementById("f-h-start");
  const e=document.getElementById("f-h-end");
  if(!je||!s||!e) return;
  if(je.checked){
    s.value="00:00"; e.value="23:59";
    s.disabled=true; e.disabled=true;
  } else {
    s.disabled=false; e.disabled=false;
  }
}
async function submitHoraires(ds){
  if(!CAN_EDIT) return;
  const jeBox=document.getElementById("f-h-je");
  const je=jeBox&&jeBox.checked?1:0;
  let hd, hf;
  if(je===1){
    hd=0; hf=24;
  } else {
    const st=(document.getElementById("f-h-start").value||"").trim();
    const en=(document.getElementById("f-h-end").value||"").trim();
    if(!st||!en) return void alert("Indiquez début et fin.");
    if(!isHHMM(st)||!isHHMM(en)) return void alert("Format attendu : HH:MM (24h). Exemple : 07:00");
    const toFrac = hhmm => { const [h,m]=hhmm.split(":").map(Number); return h+m/60; };
    hd = toFrac(st); hf = toFrac(en);
    if(hf <= hd) return void alert("L'heure de fin doit être après le début.");
  }
  try{
    await api(`/machines/${MID}/day-horaires`,{method:"PUT",body:JSON.stringify({date:ds,heure_debut:hd,heure_fin:hf,journee_entiere:je})});
    closeM(); load();
  }catch(err){
    let msg="Modification impossible.";
    try{const j=await err.json();if(j&&j.detail)msg=typeof j.detail==="string"?j.detail:JSON.stringify(j.detail);}catch(x){}
    alert(msg);
  }
}
async function resetHorairesDate(ds){
  try{
    await api(`/machines/${MID}/day-horaires`,{method:"PUT",body:JSON.stringify({date:ds,heure_debut:null})});
    closeM(); load();
  }catch(err){ alert("Impossible de réinitialiser."); }
}


// ── Commentaires timeline (semaine / jour) ──
function commentModalDeleteBtn(onDeleteFn,hasExisting){
  if(!hasExisting||!onDeleteFn) return "";
  return `<button type="button" class="gear-btn cmt-del-btn" onclick="${onDeleteFn}" title="Supprimer le commentaire" aria-label="Supprimer le commentaire">${icon("trash-2",15)}</button>`;
}
function openWeekCommentModal(sk,monTs){
  const mon=monTs?new Date(monTs):getMon(new Date());
  planningModaleOuverte("commentaire_semaine",ymdate(mon));
  const wn=wkNum(mon);
  const existing=((S.weekComments||{})[sk]||"").trim();
  const readOnly=!CAN_EDIT;
  const footerLeft=readOnly?"":commentModalDeleteBtn(`deleteWeekComment('${escAttr(sk)}')`,!!existing);
  document.getElementById("mroot").innerHTML=modalHTML(
    `Commentaire — Semaine S${wn}`,
    `<p style="font-size:12px;color:var(--muted);margin:-8px 0 12px">Note visible sur la timeline pour toute la semaine S${wn}.</p>
    <div class="fd"><label>Commentaire</label><textarea id="f-wk-cmt" rows="4" placeholder="Ex : maintenance prévue, priorité client…" style="width:100%;padding:10px 12px;border:1px solid var(--border2);border-radius:10px;background:var(--bg);color:var(--text);font-size:13px;font-family:inherit;resize:vertical;outline:none"${readOnly?" readonly":""}>${escHtml(existing)}</textarea></div>`,
    readOnly?"Fermer":"Enregistrer",
    readOnly?"closeM()":`submitWeekComment('${escAttr(sk)}')`,
    "",
    footerLeft
  );
}
async function deleteWeekComment(sk){
  if(!CAN_EDIT) return;
  if(!confirm("Supprimer le commentaire de cette semaine ?")) return;
  try{
    await api(`/machines/${MID}/week-comment`,{method:"PUT",body:JSON.stringify({semaine:sk,comment:""})});
    const m={...(S.weekComments||{})};
    delete m[sk];
    S.weekComments=m;
    closeM();
    renderTL();
  }catch(err){
    let msg="Suppression impossible.";
    try{const j=await err.json();if(j&&j.detail)msg=typeof j.detail==="string"?j.detail:JSON.stringify(j.detail);}catch(x){}
    alert(msg);
  }
}
async function submitWeekComment(sk){
  if(!CAN_EDIT) return;
  const comment=(document.getElementById("f-wk-cmt")?.value||"").trim();
  try{
    await api(`/machines/${MID}/week-comment`,{method:"PUT",body:JSON.stringify({semaine:sk,comment})});
    if(comment) S.weekComments={...(S.weekComments||{}),[sk]:comment};
    else{const m={...(S.weekComments||{})};delete m[sk];S.weekComments=m;}
    closeM();renderTL();
  }catch(err){
    let msg="Enregistrement impossible.";
    try{const j=await err.json();if(j&&j.detail)msg=typeof j.detail==="string"?j.detail:JSON.stringify(j.detail);}catch(x){}
    alert(msg);
  }
}
function openDayCommentModal(ds,di){
  if(ds) planningModaleOuverte("commentaire_jour",ds);
  const dn={1:"Lundi",2:"Mardi",3:"Mercredi",4:"Jeudi",5:"Vendredi",6:"Samedi"}[di]||"Jour";
  const dateLabel=ds?new Date(ds+"T12:00:00").toLocaleDateString("fr-FR",{weekday:"long",day:"numeric",month:"long",year:"numeric"}):dn;
  const existing=((S.dayComments||{})[ds]||"").trim();
  const readOnly=!CAN_EDIT;
  const footerLeft=readOnly?"":commentModalDeleteBtn(`deleteDayComment('${escAttr(ds)}')`,!!existing);
  document.getElementById("mroot").innerHTML=modalHTML(
    `Commentaire — ${dateLabel}`,
    `<p style="font-size:12px;color:var(--muted);margin:-8px 0 12px">Note du jour affichée sur la timeline.</p>
    <div class="fd"><label>Commentaire</label><textarea id="f-day-cmt" rows="4" placeholder="Ex : réunion matin, manque matière…" style="width:100%;padding:10px 12px;border:1px solid var(--border2);border-radius:10px;background:var(--bg);color:var(--text);font-size:13px;font-family:inherit;resize:vertical;outline:none"${readOnly?" readonly":""}>${escHtml(existing)}</textarea></div>`,
    readOnly?"Fermer":"Enregistrer",
    readOnly?"closeM()":`submitDayComment('${escAttr(ds)}')`,
    "",
    footerLeft
  );
}
async function deleteDayComment(ds){
  if(!CAN_EDIT) return;
  if(!confirm("Supprimer le commentaire de ce jour ?")) return;
  try{
    await api(`/machines/${MID}/day-comment`,{method:"PUT",body:JSON.stringify({date:ds,comment:""})});
    const m={...(S.dayComments||{})};
    delete m[ds];
    S.dayComments=m;
    closeM();
    renderTL();
  }catch(err){
    let msg="Suppression impossible.";
    try{const j=await err.json();if(j&&j.detail)msg=typeof j.detail==="string"?j.detail:JSON.stringify(j.detail);}catch(x){}
    alert(msg);
  }
}
async function submitDayComment(ds){
  if(!CAN_EDIT) return;
  const comment=(document.getElementById("f-day-cmt")?.value||"").trim();
  try{
    await api(`/machines/${MID}/day-comment`,{method:"PUT",body:JSON.stringify({date:ds,comment})});
    if(comment) S.dayComments={...(S.dayComments||{}),[ds]:comment};
    else{const m={...(S.dayComments||{})};delete m[ds];S.dayComments=m;}
    closeM();renderTL();
  }catch(err){
    let msg="Enregistrement impossible.";
    try{const j=await err.json();if(j&&j.detail)msg=typeof j.detail==="string"?j.detail:JSON.stringify(j.detail);}catch(x){}
    alert(msg);
  }
}

// ── Paramètres semaine ──
function openWeekSettingsModal(monTs){
  if(!CAN_EDIT) return;
  const mon=new Date(monTs);
  planningModaleOuverte("reglages_semaine",ymdate(mon));
  const wn=wkNum(mon);
  const DN_FULL={1:"Lundi",2:"Mardi",3:"Mercredi",4:"Jeudi",5:"Vendredi",6:"Samedi"};
  let rows="";
  for(let i=0;i<6;i++){
    const d=addD(mon,i);
    const di=d.getDay();
    if(di===0) continue;
    const ds=ymd(d);
    const isSat=di===6;
    const worked=!isPlanningDayOff(di,ds);
    const wh=getWhForDate(di,d,ds,true);
    const startVal=fracToTimeInput(wh.s);
    const endVal=fracToTimeInput(wh.e);
    const hasOv=!!(S.dayHoraires&&S.dayHoraires[ds]);
    rows+=`<div style="display:grid;grid-template-columns:72px 90px 1fr 1fr;gap:6px 10px;align-items:center;padding:7px 0;border-bottom:1px solid var(--border)">
      <span style="font-size:12px;font-weight:600;color:var(--text)">${DN_FULL[di]||""}</span>
      <label style="display:flex;align-items:center;gap:6px;font-size:12px;cursor:pointer;color:var(--text2)">
        <input type="checkbox" id="wks-w-${ds}" ${worked?"checked":""}> travaillé
      </label>
      <input type="text" inputmode="numeric" id="wks-s-${ds}" value="${startVal}" placeholder="07:00"
        style="padding:5px 8px;border:1px solid var(--border2);border-radius:6px;background:var(--bg);color:var(--text);font-size:12px;font-family:var(--mono);outline:none;width:100%;min-width:0;box-sizing:border-box"${hasOv?' title="Override actif"':''}>
      <input type="text" inputmode="numeric" id="wks-e-${ds}" value="${endVal}" placeholder="19:00"
        style="padding:5px 8px;border:1px solid var(--border2);border-radius:6px;background:var(--bg);color:var(--text);font-size:12px;font-family:var(--mono);outline:none;width:100%;min-width:0;box-sizing:border-box">
    </div>`;
  }
  // Semaine "journée entière" active si tous les jours travaillés ont un override je=1
  let allJe=true, someWorked=false;
  for(let i=0;i<6;i++){
    const d=addD(mon,i);
    const di=d.getDay();
    if(di===0) continue;
    const ds=ymd(d);
    const worked=!isPlanningDayOff(di,ds);
    if(!worked) continue;
    someWorked=true;
    const ov=S.dayHoraires&&S.dayHoraires[ds];
    if(!ov || +ov.je!==1){ allJe=false; break; }
  }
  const weekJe=someWorked && allJe;
  document.getElementById("mroot").innerHTML=modalHTML(
    `Paramètres — Semaine S${wn}`,
    `<p style="font-size:12px;color:var(--muted);margin:-8px 0 12px">Jours travaillés et horaires précis pour la semaine S${wn}. Ces réglages supplantent les horaires par défaut.</p>
    <label style="display:flex;align-items:center;gap:8px;padding:10px 12px;border:1px solid var(--border);border-radius:10px;background:var(--bg);cursor:pointer;margin-bottom:12px;font-size:13px">
      <input type="checkbox" id="wks-je-all" ${weekJe?'checked':''} onchange="onWeekJeToggle()">
      <span style="font-weight:600;color:var(--text)">Toute la semaine en journée entière (3 équipes 8 h)</span>
    </label>
    <div style="display:grid;grid-template-columns:72px 90px 1fr 1fr;gap:4px 10px;padding:0 0 6px;border-bottom:1px solid var(--border2)">
      <span style="font-size:10px;color:var(--muted)">Jour</span>
      <span style="font-size:10px;color:var(--muted)">État</span>
      <span style="font-size:10px;color:var(--muted)">Début</span>
      <span style="font-size:10px;color:var(--muted)">Fin</span>
    </div>${rows}`,
    "Enregistrer",`submitWeekSettings(${monTs})`
  );
  if(weekJe) onWeekJeToggle();
}

function onWeekJeToggle(){
  const box=document.getElementById("wks-je-all");
  if(!box) return;
  const on=box.checked;
  document.querySelectorAll('[id^="wks-s-"]').forEach(el=>{
    if(on){ el.value="00:00"; el.disabled=true; }
    else { el.disabled=false; }
  });
  document.querySelectorAll('[id^="wks-e-"]').forEach(el=>{
    if(on){ el.value="23:59"; el.disabled=true; }
    else { el.disabled=false; }
  });
}

async function submitWeekSettings(monTs){
  if(!CAN_EDIT) return;
  const mon=new Date(monTs);
  const toFrac=hhmm=>{const [h,m]=hhmm.split(":").map(Number);return h+m/60;};
  const errors=[];
  const ops=[];
  for(let i=0;i<6;i++){
    const d=addD(mon,i);
    const di=d.getDay();
    if(di===0) continue;
    const ds=ymd(d);
    const isSat=di===6;
    const wEl=document.getElementById(`wks-w-${ds}`);
    const sEl=document.getElementById(`wks-s-${ds}`);
    const eEl=document.getElementById(`wks-e-${ds}`);
    if(!wEl) continue;
    const worked=wEl.checked;
    const st=(sEl?.value||"").trim();
    const en=(eEl?.value||"").trim();
    if(st&&(!isHHMM(st)||!isHHMM(en))){errors.push(`Format horaire invalide — ${ds}`);continue;}
    ops.push({ds,isSat,worked,st,en,je: (document.getElementById("wks-je-all")?.checked?1:0)});
  }
  if(errors.length){alert(errors.join("\n"));return;}
  try{
    for(const op of ops){
      if(op.isSat){
        await api(`/machines/${MID}/day-work`,{method:"PUT",body:JSON.stringify({date:op.ds,is_worked:op.worked?1:0})});
      }else{
        await api(`/machines/${MID}/holidays`,{method:"PUT",body:JSON.stringify({date:op.ds,is_off:op.worked?0:1})});
        await api(`/machines/${MID}/day-work`,{method:"PUT",body:JSON.stringify({date:op.ds,is_worked:op.worked?1:0})});
      }
      if(op.worked){
        if(op.je===1){
          await api(`/machines/${MID}/day-horaires`,{method:"PUT",body:JSON.stringify({date:op.ds,heure_debut:0,heure_fin:24,journee_entiere:1})});
        } else if(op.st&&op.en){
          const hd=toFrac(op.st),hf=toFrac(op.en);
          if(hf>hd) await api(`/machines/${MID}/day-horaires`,{method:"PUT",body:JSON.stringify({date:op.ds,heure_debut:hd,heure_fin:hf,journee_entiere:0})});
        }
      }
    }
    closeM(); load();
  }catch(err){
    let msg="Modification impossible.";
    try{const j=await err.json();if(j&&j.detail)msg=typeof j.detail==="string"?j.detail:JSON.stringify(j.detail);}catch(x){}
    alert(msg);
  }
}

function openDefaultsModal(){
  planningModaleOuverte("reglages","machine");
  const defs=getMachineDefaults();
  const enBase=!!(S.machine&&S.machine.horaires_parity);
  function row(lbl,id,val){
    return `<div class="fd"><label>${lbl} (HH:MM)</label><input type="text" inputmode="numeric" placeholder="07:00" id="${id}" value="${timeInputFromFloat(val)}"></div>`;
  }
  const f=`
    <p style="font-size:12px;color:var(--muted);margin:-8px 0 16px">
      ${enBase
        ? "Horaires de production enregistrés en base pour cette machine. Ils déterminent la largeur des jours sur la timeline, semaine paire et semaine impaire."
        : "Aucun horaire paire / impaire enregistré pour cette machine : les valeurs ci-dessous sont des propositions, sans effet sur la timeline tant qu'elles ne sont pas enregistrées."}
    </p>
    <div class="fd-row" style="display:grid;grid-template-columns:1fr 1fr;gap:12px">
      <div style="border:1px solid var(--border2);border-radius:14px;padding:14px">
        <div style="font-family:var(--mono);font-size:12px;color:var(--text);margin-bottom:10px">Semaine paire</div>
        ${row("Semaine paire — début","dp-w-s",defs.pair.week.s)}
        ${row("Semaine paire — fin","dp-w-e",defs.pair.week.e)}
        ${row("Vendredi (paire) — début","dp-f-s",defs.pair.fri.s)}
        ${row("Vendredi (paire) — fin","dp-f-e",defs.pair.fri.e)}
      </div>
      <div style="border:1px solid var(--border2);border-radius:14px;padding:14px">
        <div style="font-family:var(--mono);font-size:12px;color:var(--text);margin-bottom:10px">Semaine impaire</div>
        ${row("Semaine impaire — début","di-w-s",defs.impair.week.s)}
        ${row("Semaine impaire — fin","di-w-e",defs.impair.week.e)}
        ${row("Vendredi (impaire) — début","di-f-s",defs.impair.fri.s)}
        ${row("Vendredi (impaire) — fin","di-f-e",defs.impair.fri.e)}
      </div>
    </div>
    <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:14px">
      <button class="btn-s" onclick="resetDefaults()">Réinitialiser</button>
    </div>
  `;
  const lbl=(S.machine&&S.machine.nom)?S.machine.nom:("Machine "+MID);
  document.getElementById("mroot").innerHTML=modalHTML(
    `Réglages — ${escAttr(lbl)}`,
    f,
    "Enregistrer",
    "submitDefaults()"
  );
}
async function resetDefaults(){
  if(!confirm("Remplacer les horaires de cette machine par les valeurs d'usine ?\n\nLes horaires saisis jour par jour ne sont pas touchés.")) return;
  const mk=machineKey();
  const d=DEFAULTS_BY_KEY[mk]||DEFAULTS_BY_KEY["C1"];
  saveMachineDefaults(d);
  try{
    if(MID){
      await api(`/machines/${MID}/horaires-parity`,{method:"PUT",body:JSON.stringify(d)});
      if(mk!=="C2"){
        const p=d.pair||d.impair||null;
        const week=p&&p.week?p.week:null;
        const fri=p&&p.fri?p.fri:null;
        const hs=(week&&isFinite(week.s))?week.s:null, he=(week&&isFinite(week.e))?week.e:null;
        const fs=(fri&&isFinite(fri.s))?fri.s:hs, fe=(fri&&isFinite(fri.e))?fri.e:he;
        function hmPair(a,b){
          if(a==null||b==null) return null;
          return timeInputFromFloat(a)+","+timeInputFromFloat(b);
        }
        const payload={
          horaires_lundi:hmPair(hs,he),
          horaires_mardi:hmPair(hs,he),
          horaires_mercredi:hmPair(hs,he),
          horaires_jeudi:hmPair(hs,he),
          horaires_vendredi:hmPair(fs,fe),
        };
        Object.keys(payload).forEach(k=>{ if(!payload[k]) delete payload[k]; });
        if(Object.keys(payload).length){
          await api(`/machines/${MID}/horaires-bulk`,{method:"PUT",body:JSON.stringify(payload)});
        }
      }
    }
  }catch(e){
    console.error(e);
    alert("Enregistrement des horaires impossible.");
  }
  closeM();
  await load();
}
async function submitDefaults(){
  function v(id){
    const raw=(document.getElementById(id).value||"").trim();
    if(!isHHMM(raw)) return null;
    const f=floatFromTimeInput(raw);
    return (f==null)?0:f;
  }
  const nd={
    pair:{week:{s:v("dp-w-s"),e:v("dp-w-e")},fri:{s:v("dp-f-s"),e:v("dp-f-e")}},
    impair:{week:{s:v("di-w-s"),e:v("di-w-e")},fri:{s:v("di-f-s"),e:v("di-f-e")}},
  };
  function okRange(r){return isFinite(r.s)&&isFinite(r.e)&&r.e>r.s&&r.s>=0&&r.e<=24;}
  if([nd.pair.week,nd.pair.fri,nd.impair.week,nd.impair.fri].some(r=>r.s==null||r.e==null)){
    return alert("Format attendu : HH:MM (24h). Exemple : 07:00");
  }
  if(!okRange(nd.pair.week)||!okRange(nd.pair.fri)||!okRange(nd.impair.week)||!okRange(nd.impair.fri)){
    return alert("Plages invalides (fin > début, entre 0 et 24).");
  }
  saveMachineDefaults(nd);
  try{
    const mk=machineKey();
    if(MID){
      await api(`/machines/${MID}/horaires-parity`,{method:"PUT",body:JSON.stringify(nd)});
      if(mk!=="C2"){
        const p=nd.pair||nd.impair||null;
        const week=p&&p.week?p.week:null;
        const fri=p&&p.fri?p.fri:null;
        const hs=(week&&isFinite(week.s))?week.s:null, he=(week&&isFinite(week.e))?week.e:null;
        const fs=(fri&&isFinite(fri.s))?fri.s:hs, fe=(fri&&isFinite(fri.e))?fri.e:he;
        function hmPair(a,b){
          if(a==null||b==null) return null;
          return timeInputFromFloat(a)+","+timeInputFromFloat(b);
        }
        const payload={
          horaires_lundi:hmPair(hs,he),
          horaires_mardi:hmPair(hs,he),
          horaires_mercredi:hmPair(hs,he),
          horaires_jeudi:hmPair(hs,he),
          horaires_vendredi:hmPair(fs,fe),
        };
        Object.keys(payload).forEach(k=>{ if(!payload[k]) delete payload[k]; });
        if(Object.keys(payload).length){
          await api(`/machines/${MID}/horaires-bulk`,{method:"PUT",body:JSON.stringify(payload)});
        }
      }
    }
  }catch(e){
    console.error(e);
    alert("Enregistrement des horaires impossible.");
  }
  closeM();
  await load();
}

// ─── Guide in-app Planning machine (moteur partagé mysifa_guides.js) ───
const PLANNING_GUIDES = {
  'planning-overview': { steps: [
    {
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/><rect x="7" y="13" width="4" height="5" rx="1" fill="currentColor" stroke="none"/></svg>`,
      title: 'Planning machine',
      body: `Le planning organise les <strong>dossiers de production par machine</strong> sur un axe de temps. Chaque machine a sa propre timeline ; les dossiers s'y enchaînent dans l'ordre où ils seront produits.`,
      extra: `<div class="mguide-tasks"><div class="mguide-svc"><div class="mguide-svc-hd"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>Ce que vous pouvez faire ici</div><ul class="mguide-svc-list"><li>Choisir une machine et un horizon (semaine, 2 ou 4 semaines).</li><li>Lire l'enchaînement des dossiers sur la timeline.</li><li>Réordonner les dossiers par glisser-déposer.</li><li>Ajuster les horaires d'un jour et gérer les jours off.</li></ul></div></div>`
    },
    {
      title: 'Choisir la machine et l\'horizon',
      body: `La <span class="mguide-hl">machine</span> se choisit dans le menu latéral (Cohésio 1, Cohésio 2, DSI, Repiquage). En haut de la timeline, l'<span class="mguide-hl">horizon</span> : <span class="mguide-tag">Semaine</span> <span class="mguide-tag">2 semaines</span> <span class="mguide-tag">4 semaines</span>, et les flèches naviguent de période en période.`,
      illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
        <rect x="8" y="10" width="88" height="152" rx="8" fill="var(--card)" stroke="var(--border)"/>
        <text x="18" y="27" font-size="8" fill="var(--muted)">MACHINE</text>
        <rect x="14" y="32" width="76" height="22" rx="6" fill="var(--accent-bg)" stroke="var(--accent)"/><text x="22" y="47" font-size="9" fill="var(--accent)" font-weight="700">Cohésio 1</text>
        <rect x="14" y="58" width="76" height="22" rx="6" fill="transparent" stroke="var(--border)"/><text x="22" y="73" font-size="9" fill="var(--text2)">Cohésio 2</text>
        <rect x="14" y="84" width="76" height="22" rx="6" fill="transparent" stroke="var(--border)"/><text x="22" y="99" font-size="9" fill="var(--text2)">DSI</text>
        <rect x="14" y="110" width="76" height="22" rx="6" fill="transparent" stroke="var(--border)"/><text x="22" y="125" font-size="9" fill="var(--text2)">Repiquage</text>
        <text x="108" y="26" font-size="8" fill="var(--muted)">HORIZON</text>
        <rect x="108" y="32" width="62" height="24" rx="6" fill="var(--accent-bg)" stroke="var(--accent)"/><text x="139" y="48" font-size="9" fill="var(--accent)" text-anchor="middle" font-weight="700">Semaine</text>
        <rect x="170" y="32" width="76" height="24" fill="var(--card)" stroke="var(--border)"/><text x="208" y="48" font-size="9" fill="var(--text2)" text-anchor="middle">2 semaines</text>
        <rect x="246" y="32" width="76" height="24" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="284" y="48" font-size="9" fill="var(--text2)" text-anchor="middle">4 semaines</text>
        <rect x="108" y="66" width="26" height="24" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="121" y="83" font-size="12" fill="var(--text2)" text-anchor="middle">&#9664;</text>
        <rect x="136" y="66" width="132" height="24" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="202" y="82" font-size="9" fill="var(--text)" text-anchor="middle" font-weight="700">Semaine 12 · 2026</text>
        <rect x="270" y="66" width="26" height="24" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="283" y="83" font-size="12" fill="var(--text2)" text-anchor="middle">&#9654;</text>
        <text x="108" y="112" font-size="9" fill="var(--muted)">La machine et l'horizon sont mémorisés</text>
        <text x="108" y="126" font-size="9" fill="var(--muted)">d'une visite à l'autre.</text>
      </svg>`
    },
    {
      title: 'Lire un dossier dans la timeline',
      body: `Chaque <strong>barre</strong> est un dossier, posée sur les jours travaillés ; sa largeur reflète la durée. Le badge <span class="mguide-tag">Xh · N dossiers</span> résume la charge. Le dossier <span class="mguide-hl">en cours</span> est mis en avant.`,
      illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
        <rect x="232" y="8" width="100" height="18" rx="9" fill="var(--accent-bg)"/><text x="282" y="21" font-size="9" fill="var(--accent)" text-anchor="middle" font-weight="700">48h · 6 dossiers</text>
        <g font-size="8" fill="var(--muted)"><text x="34" y="40">Lun</text><text x="90" y="40">Mar</text><text x="146" y="40">Mer</text><text x="202" y="40">Jeu</text><text x="258" y="40">Ven</text></g>
        <rect x="14" y="46" width="312" height="112" rx="8" fill="var(--bg)" stroke="var(--border)"/>
        <g stroke="var(--border)"><line x1="70" y1="46" x2="70" y2="158"/><line x1="126" y1="46" x2="126" y2="158"/><line x1="182" y1="46" x2="182" y2="158"/><line x1="238" y1="46" x2="238" y2="158"/><line x1="294" y1="46" x2="294" y2="158"/></g>
        <rect x="20" y="56" width="98" height="32" rx="6" fill="#334155" stroke="var(--accent)" stroke-width="2"/><text x="69" y="73" font-size="9" fill="#ffffff" text-anchor="middle" font-weight="700">DOS-4821 · Client A</text><text x="69" y="84" font-size="7" fill="#cbd5e1" text-anchor="middle">en cours</text>
        <rect x="124" y="96" width="150" height="30" rx="6" fill="#1e293b" stroke="var(--border)"/><text x="199" y="115" font-size="9" fill="#e2e8f0" text-anchor="middle" font-weight="700">DOS-4822 · Client B</text>
        <rect x="46" y="132" width="92" height="20" rx="6" fill="#0f172a" stroke="var(--border)" opacity="0.75"/><text x="92" y="146" font-size="8" fill="#94a3b8" text-anchor="middle">DOS-4790 · terminé</text>
      </svg>`
    },
    {
      title: 'Réordonner par glisser-déposer',
      body: `Attrapez une barre et <span class="mguide-hl">glissez-la</span> pour changer l'ordre de passage ; une poignée <span class="mguide-tag">&#8660;</span> à droite permet d'ajuster la durée. Le planning se recale automatiquement autour du dossier en cours.`,
      illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
        <rect x="14" y="28" width="312" height="116" rx="8" fill="var(--bg)" stroke="var(--border)"/>
        <g stroke="var(--border)"><line x1="92" y1="28" x2="92" y2="144"/><line x1="170" y1="28" x2="170" y2="144"/><line x1="248" y1="28" x2="248" y2="144"/></g>
        <rect x="24" y="42" width="86" height="28" rx="6" fill="#1e293b" stroke="var(--border)"/><text x="67" y="60" font-size="9" fill="#e2e8f0" text-anchor="middle">DOS-4790</text>
        <rect x="150" y="88" width="120" height="32" rx="6" fill="#334155" stroke="var(--accent)" stroke-width="2" stroke-dasharray="5 3"/><text x="205" y="107" font-size="9" fill="#ffffff" text-anchor="middle" font-weight="700">DOS-4822</text>
        <circle cx="264" cy="104" r="8" fill="var(--accent)"/><text x="264" y="108" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="800">&#8660;</text>
        <path d="M120 96 L148 100" stroke="var(--accent)" stroke-width="2" fill="none" stroke-linecap="round" marker-end="url(#pdr)"/>
        <defs><marker id="pdr" markerWidth="8" markerHeight="8" refX="4" refY="4" orient="auto"><path d="M1 1 L7 4 L1 7 Z" fill="var(--accent)"/></marker></defs>
        <text x="18" y="162" font-size="10" fill="var(--muted)">Glissez pour réordonner · poignée droite pour la durée.</text>
      </svg>`
    },
    {
      title: 'Horaires, jours off et recherche',
      body: `L'icône <span class="mguide-tag">&#9881;</span> de chaque semaine règle les <strong>horaires</strong> et les <strong>jours off</strong> (exclus du calcul). La <span class="mguide-hl">recherche timeline</span> retrouve un dossier par client, OF ou référence produit.`,
      illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
        <rect x="14" y="10" width="190" height="22" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="24" y="25" font-size="9" fill="var(--text)" font-weight="700">Semaine 12 · 16–22 mars</text>
        <rect x="210" y="10" width="26" height="22" rx="6" fill="var(--accent-bg)" stroke="var(--accent)"/><text x="223" y="26" font-size="12" fill="var(--accent)" text-anchor="middle">&#9881;</text>
        <rect x="14" y="42" width="72" height="66" rx="7" fill="var(--card)" stroke="var(--border)"/><text x="50" y="58" font-size="8" fill="var(--muted)" text-anchor="middle" font-weight="700">Vendredi</text><rect x="22" y="66" width="56" height="20" rx="5" fill="var(--accent-bg)" stroke="var(--accent)"/><text x="50" y="80" font-size="8" fill="var(--accent)" text-anchor="middle" font-weight="700">06:00–14:00</text>
        <rect x="94" y="42" width="72" height="66" rx="7" fill="var(--bg)" stroke="var(--border)" stroke-dasharray="4 3"/><text x="130" y="58" font-size="8" fill="var(--muted)" text-anchor="middle" font-weight="700">Samedi</text><text x="130" y="82" font-size="8" fill="var(--muted)" text-anchor="middle">Jour off</text>
        <rect x="174" y="42" width="152" height="66" rx="7" fill="var(--card)" stroke="var(--border)"/><text x="184" y="58" font-size="8" fill="var(--muted)">Réglages horaires par défaut</text><rect x="184" y="66" width="132" height="16" rx="4" fill="var(--bg)" stroke="var(--border)"/><rect x="184" y="86" width="90" height="16" rx="4" fill="var(--bg)" stroke="var(--border)"/>
        <rect x="14" y="120" width="312" height="26" rx="7" fill="var(--bg)" stroke="var(--border)"/><circle cx="30" cy="133" r="6" fill="none" stroke="var(--muted)" stroke-width="1.6"/><path d="M34 137 L39 142" stroke="var(--muted)" stroke-width="1.6" stroke-linecap="round"/><text x="46" y="137" font-size="9" fill="var(--muted)">Rechercher dans la timeline (client, OF, réf produit…)</text>
      </svg>`
    }
  ]}
};

function initPlanningGuides(){
  try{
    if(!window.MySifaGuides) return;
    MySifaGuides.configure({role:(window.__MYSIFA_ROLE__||"")});
    MySifaGuides.registerMany(PLANNING_GUIDES);
    MySifaGuides.boot().then(function(){ MySifaGuides.autoOpen('planning-overview'); });
  }catch(e){}
}

async function boot(){
  document.body.classList.add("has-topbar");
  // Bandeau staging (rouge) : posé sur body pour que le CSS puisse
  // décaler la topbar mobile et le padding du main quand v1 est en ligne.
  if((window.__MYSIFA_ENV__==='v1')||/^v1\./i.test((window.location&&window.location.hostname)||'')){
    document.body.classList.add("has-staging-bandeau");
  }
  try{ render(); }catch(e){}
  let r;
  try{r=await fetch("/api/auth/me",{credentials:"include"});}catch(e){location.href="/";return;}
  if(!r.ok){location.href="/";return;}
  ME=await r.json();
  if(ME&&ME.id){
    window.__MYSIFA_UID__=ME.id;
    window.__MYSIFA_NOM__=ME.nom||"";
    window.__MYSIFA_ROLE__=ME.role||"";
    window.__MYSIFA_USER__={nom:ME.nom||"",role:ME.role||""};
    if(window._CW&&typeof window._CW.ensureReady==="function")await window._CW.ensureReady();
    else if(window._CW&&typeof window._CW.syncUser==="function")window._CW.syncUser();
    if(window.MySifaDock&&typeof window.MySifaDock.bootPageWidgets==="function")window.MySifaDock.bootPageWidgets();
    else if(window.MySifaDock&&typeof window.MySifaDock.layout==="function")window.MySifaDock.layout();
  }
  if(window.MySifaTheme)MySifaTheme.mergeFromUser(ME);
  // Badge 'Mappings OF à valider' pour admin/direction/superadmin
  try{ loadPendingOfCount(); }catch(e){}
  try{ loadNavCounts(); }catch(e){}
  try{ loadOutilsNatures(); }catch(e){}
  try{
    const list=await api(`/machines`);
    const byName=new Map((list||[]).map(m=>[String(m.nom||""),m]));
    const ordered=[];
    MACHINE_ORDER.forEach(n=>{if(byName.has(n))ordered.push(byName.get(n));});
    (list||[]).forEach(m=>{if(!ordered.find(x=>x.id===m.id))ordered.push(m);});
    S.machines=ordered;

    const sp=new URLSearchParams(location.search||"");
    S.planningVue=parsePlanningVueParam();
    const raw=sp.get("machine");
    // Pré-remplissage recherche depuis URL (navigation cross-machine).
    const qParam=sp.get("q");
    const tlqParam=sp.get("tlq");
    if(typeof qParam==="string" && qParam.trim()) S.searchQuery=qParam;
    if(typeof tlqParam==="string" && tlqParam.trim()) S.tlSearchQuery=tlqParam;
    const num=raw?parseInt(raw,10):NaN;
    const ids=new Set(ordered.map(m=>m.id));
    const saved=parseInt(localStorage.getItem("mysifa.planning.lastMachine")||"",10);
    if(!ordered.length){
      MID=0;
    }else if(isFinite(num)&&ids.has(num)){
      MID=num;
    }else if(isFinite(num)&&num>=1&&num<=4){
      const wantedName=MACHINE_ORDER[num-1];
      const wanted=ordered.find(m=>String(m.nom||"")===wantedName);
      if(wanted) MID=wanted.id;
    }else if(isFinite(saved)&&ids.has(saved)){
      MID=saved;
    }else{
      const wanted=ordered[0];
      if(wanted) MID=wanted.id;
    }
  }catch(e){console.error(e);MID=0;}
  try{ planningLireUrl(false); }catch(e){}
  await load();
  // Si on arrive via un chip cross-machine, naviguer directement vers le 1er match.
  try{
    const sp=new URLSearchParams(location.search||"");
    if(sp.get("auto")==="1" && (S.tlSearchQuery||"").trim()){
      setTimeout(()=>{try{computeAllTlMatches();if(_allTlMatches&&_allTlMatches.length) tlNavTo(0);}catch(e){}},220);
    }
    // Toujours recalculer les chips après le 1er load.
    scheduleCrossMachineSearch();
    // Arrivée depuis le bouton « Créer directement un dossier de prod » de
    // MyProd : la machine est déjà dans l'URL, il reste à ouvrir la modale.
    const depuisOf=sp.get("depuis-of");
    if(depuisOf&&/^\d+$/.test(depuisOf)){
      setTimeout(()=>{try{openAddDepuisOf(parseInt(depuisOf,10));}catch(e){}},260);
    }
    // « voir » (lien « À positionner » de la liste des OF, 28/11/2026) : le
    // dossier est montré dans la file, sans ouvrir sa fiche, pour être
    // glissé à sa place. Un seul usage, comme depuis-of.
    const voir=sp.get("voir");
    if(voir&&/^\d+$/.test(voir)) setTimeout(()=>{try{planningMontrerDossier(Number(voir));}catch(e){}},300);
  }catch(e){}
  // Les paramètres d'un seul usage sont lus : l'adresse peut maintenant suivre
  // l'écran, et rouvrir la fenêtre qu'elle demande (?dossier=, ?of=, ?stats=).
  _urlPrete=true;
  planningSyncUrl();
  try{ planningAppliquerModaleUrl(); }catch(e){}
  // Vérifier les annonces de mise à jour après le chargement initial
  checkUpdates();
  try{ initPlanningGuides(); }catch(e){}
  chargerTypologies();
  // Actualise le dossier actif + allonge le slot en_cours toutes les 30 s
  setInterval(async()=>{
    if(!MID) return;
    // Ne pas interrompre une saisie (ajout/édition) en cours dans une modale.
    // Le refresh provoque un re-render et peut faire perdre la saisie.
    try{
      const mr=document.getElementById("mroot");
      const modalOpen=!!(mr && mr.firstElementChild);
      const ae=document.activeElement;
      const inModal=!!(ae && mr && mr.contains(ae));
      const typing=!!(ae && (ae.tagName==="INPUT"||ae.tagName==="TEXTAREA"||ae.tagName==="SELECT") && ae.isConnected);
      if(modalOpen && (inModal || typing)) return;
    }catch(e){}
    try{
      // 1. Vérifier si la durée du dossier en_cours a grandi (live-refresh)
      const lr=await api(`/machines/${MID}/live-refresh`,{method:"POST"});
      if(lr&&lr.updated){
        await load();
        return; // load() actualise aussi activeDossier
      }
    }catch(e){}
    try{
      // 2. Sinon, juste mettre à jour le dossier actif affiché
      const d=await api(`/machines/${MID}/active-dossier`);
      const prev=S.activeDossier?S.activeDossier.no_dossier:null;
      const next=d.dossier?d.dossier.no_dossier:null;
      if(prev!==next){S.activeDossier=d.dossier||null;render();}
    }catch(e){}
  },30000);
}

// ── Popup mises à jour ────────────────────────────────────────────────────────
async function checkUpdates(){
  try{
    const updates=await fetch("/api/updates/pending?scope=planning",{credentials:"include"}).then(r=>r.ok?r.json():[]);
    if(!updates||!updates.length) return;
    showUpdatePopup(updates);
  }catch(e){}
}

function showUpdatePopup(updates){
  const overlay=document.createElement("div");
  overlay.className="upd-overlay";
  const ids=updates.map(u=>u.id);
  const firstTitle=updates[0].titre||"Nouveautés MySifa";
  const bodies=updates.map(u=>`<div class="upd-body">${u.message}</div>`).join("<hr style='border:none;border-top:1px solid var(--border2);margin:16px 0'>");
  overlay.innerHTML=`
    <div class="upd-card">
      <div style="font-size:28px;margin-bottom:8px;text-align:center">🎉</div>
      <h2 style="text-align:center">${firstTitle}</h2>
      <p class="upd-sub" style="text-align:center">Lisez les nouveautés ci-dessous, puis confirmez.</p>
      ${bodies}
      <button class="upd-ok-btn" onclick="acknowledgeUpdates([${ids.join(",")}],this.closest('.upd-overlay'))">
        ✅ J'ai compris — C'est parti !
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

boot();
</script>
<script src="/static/mysifa_impersonate.js?v=3"></script>
</body>
</html>
"""
