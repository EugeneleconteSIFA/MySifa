"""MySifa — Planning RH (Personnel) v1.0

Route : /planning-rh
Vue configurateur (direction/superadmin) : grille semaines × postes/machines,
  gestion congés, navigation multi-semaines, impression.
Vue opérateur (fabrication/logistique) : planning personnel hebdomadaire.
"""
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

from app.services.auth_service import get_current_user
import json as _json

from config import APP_VERSION, FERIES_NATIONAUX_FR, ROLES_PLANNING_RH_VIEW

router = APIRouter()


@router.get("/planning-rh", response_class=HTMLResponse)
def planning_rh_page(request: Request):
    try:
        user = get_current_user(request)
    except HTTPException as e:
        if e.status_code == 401:
            return RedirectResponse(url="/?next=/planning-rh", status_code=302)
        raise
    from app.services.auth_service import user_has_app_access
    if not user_has_app_access(user, "planning_rh"):
        from app.web.access_denied import access_denied_response
        return access_denied_response("Planning RH")
    return HTMLResponse(
        content=PLANNING_RH_HTML,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


PLANNING_RH_HTML = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, user-scalable=no">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="theme-color" content="#0a0e17">
<title>Planning RH — MySifa</title>
<link rel="icon" type="image/svg+xml" href="/static/planning_rh_favicon.svg">
<link rel="icon" type="image/png" sizes="32x32" href="/static/planning_rh_favicon-32.png">
<link rel="apple-touch-icon" sizes="180x180" href="/static/planning_rh_favicon-180.png">
<link rel="manifest" href="/manifest-planning-rh.webmanifest">
<meta name="apple-mobile-web-app-title" content="Planning RH">
<link rel="stylesheet" href="/static/support_widget.css">
<link rel="stylesheet" href="/static/mysifa_theme.css?v=__V_LABEL__">
<link rel="stylesheet" href="/static/mysifa_user_chip.css">
<link rel="stylesheet" href="/static/mysifa_sidebar.css?v=__V_LABEL__">
<link rel="stylesheet" href="/static/planning_rh_heures.css?v=2">
<style>
*,*::before,*::after{margin:0;padding:0;box-sizing:border-box}
/* tokens : static/mysifa_theme.css — ici, seulement les écarts */
:root{--c1:#38bdf8;--sidebar-w:220px;}

html,body{height:100%;overflow:hidden}
body{font-family:'Segoe UI',system-ui,sans-serif;background:var(--bg);color:var(--text)}
::-webkit-scrollbar{width:5px;height:5px}
::-webkit-scrollbar-thumb{background:var(--border);border-radius:3px}
button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
button:focus:not(:focus-visible){outline:none}
input,select,textarea{font-family:inherit;color:var(--text)}

/* ── Layout (aligné MyProd / Planning / MyExpé) ───────── */
.app{display:flex;height:100vh;overflow:hidden;width:100%}
.sidebar-overlay{display:none;position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:899}
body.sb-open .sidebar-overlay{display:block}
.mobile-topbar{flex-shrink:0}
.logo{padding:0 8px;margin-bottom:32px}
.logo-brand{font-size:15px;font-weight:800}.logo-brand span{color:var(--accent)}
.logo-sub{font-size:10px;color:var(--muted);letter-spacing:1.5px;text-transform:uppercase}
/* Menu et pied de sidebar : static/mysifa_sidebar.css (v3.3.0). */

/* ── Sidebar ──────────────────────────────────────────── */
.sidebar{
  width:var(--sidebar-w);flex-shrink:0;
  background:var(--card);border-right:1px solid var(--border);
  display:flex;flex-direction:column;overflow:hidden;height:100vh;
  padding:20px 12px;
}
/* Pied de sidebar : static/mysifa_sidebar.css (v3.3.0). La sidebar a ici 12px de marge
   latérale : le pied la déborde pour que son filet aille d'un bord à l'autre, comme sur MyStock. */
.sidebar>.msb-footer{margin-left:-12px;margin-right:-12px;padding-left:12px;padding-right:12px}
#rh-sb-nav{flex:1;overflow-y:auto;padding:4px 0;min-height:0}
.rh-nav-btn{
  display:flex;align-items:center;gap:9px;width:100%;padding:9px 10px;
  border-radius:8px;border:none;background:transparent;
  color:var(--text2);cursor:pointer;font-size:13px;font-weight:500;
  font-family:inherit;transition:all .15s;margin-bottom:2px;text-align:left;
}
.rh-nav-btn:hover,.rh-nav-btn.active{background:var(--accent-bg);color:var(--accent)}
/* View toggle Atelier / RH (visible seulement si l'utilisateur a les deux accès) */
.rh-view-toggle{display:flex;gap:0;padding:2px;margin:0 0 12px;border:1px solid var(--border);border-radius:10px;background:var(--bg)}
.rh-view-toggle-btn{
  flex:1;display:inline-flex;align-items:center;justify-content:center;gap:6px;
  padding:8px 10px;border:none;border-radius:8px;background:transparent;
  color:var(--text2);cursor:pointer;font-family:inherit;font-size:12px;font-weight:600;
  transition:all .15s;letter-spacing:.2px;
}
.rh-view-toggle-btn:hover{color:var(--text)}
.rh-view-toggle-btn.active{background:var(--accent-bg);color:var(--accent);box-shadow:0 0 0 1px var(--accent) inset}
.nav-btn{display:flex;align-items:center;gap:10px;padding:10px 12px;border-radius:8px;
  border:none;background:transparent;color:var(--text2);cursor:pointer;font-size:13px;
  font-weight:500;width:100%;text-align:left;font-family:inherit;transition:all .15s;margin-bottom:2px}
.nav-btn:hover,.nav-btn.active{background:var(--accent-bg);color:var(--accent)}
/* ── Main ──────────────────────────────────────────── */
.main.rh-main{flex:1;display:flex;flex-direction:column;overflow:hidden;min-width:0;min-height:0}
.rh-hdr{
  padding:14px 20px 12px;border-bottom:1px solid var(--border);
  display:flex;align-items:center;gap:12px;flex-wrap:wrap;flex-shrink:0;
  background:var(--card);
}
.rh-hdr-title{font-size:18px;font-weight:800;flex:1;min-width:120px}
.rh-hdr-title span{color:var(--accent)}
.rh-hdr-right{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.rh-hdr-nav-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.rh-hdr-range{font-size:12px;color:var(--muted);font-weight:600;white-space:nowrap}

/* Nav semaines */
.rh-wk-nav{display:flex;align-items:center;gap:0}
.rh-wk-nav button{
  padding:6px 10px;background:var(--card);border:1px solid var(--border);
  color:var(--text2);cursor:pointer;font-size:13px;font-family:inherit;
  transition:all .15s;
}
.rh-wk-nav button:first-child{border-radius:8px 0 0 8px}
.rh-wk-nav button:last-child{border-radius:0 8px 8px 0}
.rh-wk-nav button:not(:first-child){margin-left:-1px}
.rh-wk-nav button:hover{background:var(--accent-bg);color:var(--accent);border-color:var(--accent);z-index:1;position:relative}
.rh-wk-today{font-size:11px;padding:6px 12px!important}

/* Range tabs */
.rh-range-tabs{display:flex;align-items:center;gap:0}
.rh-range-tab{
  padding:6px 12px;background:var(--card);border:1px solid var(--border);
  color:var(--text2);cursor:pointer;font-size:12px;font-weight:600;
  font-family:inherit;transition:all .15s;
}
.rh-range-tab:first-child{border-radius:8px 0 0 8px}
.rh-range-tab:last-child{border-radius:0 8px 8px 0}
.rh-range-tab:not(:first-child){margin-left:-1px}
.rh-range-tab.active{background:var(--accent-bg);color:var(--accent);border-color:var(--accent);z-index:1;position:relative}
.rh-range-tab:hover:not(.active){background:var(--border)}

/* Print + detail btns */
.rh-icon-btn{
  display:inline-flex;align-items:center;justify-content:center;gap:6px;
  padding:6px 12px;border-radius:8px;border:1px solid var(--border);
  background:var(--card);color:var(--text2);cursor:pointer;font-size:12px;
  font-family:inherit;font-weight:600;transition:all .15s;white-space:nowrap;
}
.rh-icon-btn:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}
.rh-icon-btn.active{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}

/* ── Content ──────────────────────────────────────────── */
.rh-content{flex:1;overflow:auto;padding:16px 20px}

/* ── Planning grid ──────────────────────────────────── */
.rh-grid-wrap{overflow:auto;border-radius:12px;border:1px solid var(--border)}
.rh-grid{border-collapse:collapse;width:100%;min-width:600px}
.rh-grid th,.rh-grid td{border:1px solid var(--border)}
.rh-grid thead th{
  background:var(--card);padding:10px 12px;font-size:11px;
  font-weight:700;text-transform:uppercase;letter-spacing:.7px;
  color:var(--muted);text-align:center;position:sticky;top:0;z-index:5;
  white-space:nowrap;
}
.rh-grid thead th.rh-poste-col{text-align:left;width:180px;position:sticky;left:0;z-index:6;background:var(--card)}
.rh-grid thead th.rh-week-col{min-width:160px}
.rh-week-num{font-size:13px;font-weight:800;color:var(--text)}
.rh-week-dates{font-size:10px;color:var(--muted);margin-top:2px}
.rh-week-col.current-week{background:var(--accent-bg)!important}
.rh-week-col.current-week .rh-week-num{color:var(--accent)}

/* Machine section header */
.rh-machine-hdr td{
  padding:8px 12px;font-size:12px;font-weight:800;
  text-transform:uppercase;letter-spacing:1px;
  background:var(--bg);color:var(--text2);
}
.rh-machine-dot{
  display:inline-block;width:8px;height:8px;border-radius:50%;
  margin-right:8px;vertical-align:middle;
}

/* Créneau subheader */
.rh-creneau-hdr td{
  padding:5px 12px 5px 20px;font-size:10px;font-weight:700;
  text-transform:uppercase;letter-spacing:.8px;
  background:var(--card);color:var(--muted);
}
.rh-creneau-hdr .rh-creneau-hrs{font-weight:400;font-size:9px;opacity:.7;margin-left:6px}

/* Poste row */
.rh-poste-row td{
  padding:6px 8px;vertical-align:middle;background:var(--bg);
}
.rh-poste-label{
  padding:6px 12px 6px 28px!important;font-size:12px;font-weight:600;
  color:var(--text2);white-space:nowrap;
  position:sticky;left:0;z-index:2;background:var(--bg)!important;
  vertical-align:middle;
}
.rh-poste-label-inner{
  display:flex;align-items:center;justify-content:space-between;gap:8px;
}
.rh-label-content{flex:1}
.rh-cell{min-height:36px;display:flex;flex-wrap:wrap;gap:5px;align-items:center;padding:4px 6px}
.rh-chip{
  display:inline-flex;align-items:center;gap:5px;padding:4px 8px;
  border-radius:20px;font-size:12px;font-weight:600;background:var(--accent-bg);
  color:var(--accent);border:1px solid color-mix(in srgb,var(--accent,#22d3ee) 25%,transparent);
  transition:all .15s;
}
.rh-chip.warn{background:rgba(251,191,36,.12);color:var(--warn);border-color:rgba(251,191,36,.3)}
.rh-chip.sat{background:rgba(167,139,250,.12);color:var(--c2);border-color:rgba(167,139,250,.35)}
.rh-dd-day-btn.sat-on{background:rgba(167,139,250,.12);border-color:var(--c2);color:var(--c2)}
.rh-dd-day-btn.sat-on:not(.conge):hover{background:rgba(167,139,250,.18)}
.rh-chip-inner{display:flex;flex-direction:column;gap:1px;line-height:1.2;min-width:0}
.rh-chip-name{white-space:nowrap}
.rh-conge-inline-badge{
  font-size:9px;font-weight:600;color:var(--warn);white-space:nowrap;
  letter-spacing:0.01em;
}
.rh-horaire-inline-badge{
  font-size:9px;font-weight:700;color:var(--accent);white-space:nowrap;letter-spacing:0.01em;
}
.rh-chip-del{
  display:inline-flex;align-items:center;justify-content:center;
  width:14px;height:14px;border-radius:50%;border:none;background:transparent;
  color:inherit;cursor:pointer;font-size:11px;opacity:.7;padding:0;
  transition:opacity .15s;
}
.rh-chip-del:hover{opacity:1}
.rh-add-btn{
  display:inline-flex;align-items:center;justify-content:center;
  width:26px;height:26px;border-radius:8px;border:1px dashed var(--border);
  background:transparent;color:var(--muted);cursor:pointer;font-size:16px;
  transition:all .15s;
}
.rh-add-btn:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}
.rh-dup-btn{
  display:inline-flex;align-items:center;justify-content:center;
  width:22px;height:22px;border-radius:6px;border:1px solid var(--success);
  background:var(--success-bg);color:var(--success);cursor:pointer;font-size:14px;
  transition:all .15s;margin-left:4px;
}
.rh-dup-btn:hover{background:var(--success);color:var(--bg)}
.rh-sep-row{border:none}
.rh-sep-cell{
  padding:8px 12px;background:var(--accent-bg);border:1px solid var(--border);
  text-align:center;
}
.rh-sep-dup-btn{
  background:var(--card);border:1px solid var(--accent);color:var(--accent);
  border-radius:8px;padding:6px 12px;font-size:12px;font-weight:600;
  cursor:pointer;display:inline-flex;align-items:center;gap:6px;
  transition:all .15s;
}
.rh-sep-dup-btn:hover{background:var(--accent);color:var(--bg)}
.rh-sep-dup-icon{font-size:14px}
.rh-machine-toolbar{
  display:flex;gap:8px;padding:8px 12px;background:var(--bg);
  border-bottom:1px solid var(--border);
}
.rh-toolbar-btn{
  background:var(--card);border:1px solid var(--border);color:var(--text);
  border-radius:6px;padding:6px 12px;font-size:12px;font-weight:600;
  cursor:pointer;display:inline-flex;align-items:center;gap:6px;
  transition:all .15s;
}
.rh-toolbar-btn:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}
.rh-toolbar-icon{font-size:14px}
.rh-row-dup-btn{
  background:transparent;border:1px solid #666;color:#666;
  border-radius:4px;width:18px;height:18px;font-size:12px;font-weight:700;
  cursor:pointer;display:inline-flex;align-items:center;justify-content:center;
  transition:all .15s;
}
.rh-row-dup-btn:hover{border-color:var(--accent);color:var(--accent)}
.rh-row-btns{
  display:inline-flex;gap:4px;margin-left:8px;vertical-align:middle;
}
.rh-row-del-btn{
  background:transparent;border:1px solid #666;color:#666;
  border-radius:4px;width:18px;height:18px;font-size:14px;font-weight:700;
  cursor:pointer;display:inline-flex;align-items:center;justify-content:center;
  transition:all .15s;
}
.rh-row-del-btn:hover{border-color:var(--danger);color:var(--danger)}

/* Congé indicator on cell */
.rh-conge-badge{
  display:inline-flex;align-items:center;gap:4px;padding:3px 7px;
  border-radius:20px;font-size:11px;font-weight:600;
  background:rgba(251,191,36,.12);color:var(--warn);
  border:1px solid rgba(251,191,36,.25);white-space:nowrap;
}

/* ── Congés tab ──────────────────────────────────────── */
.rh-conges-wrap{display:flex;flex-direction:column;gap:20px}
.rh-section{background:var(--card);border:1px solid var(--border);border-radius:12px;overflow:hidden}
.rh-section-hdr{
  padding:12px 16px;border-bottom:1px solid var(--border);
  display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;
}
.rh-section-title{font-size:13px;font-weight:700;color:var(--text2);text-transform:uppercase;letter-spacing:.7px}
.rh-table{width:100%;border-collapse:collapse}
.rh-table th{
  padding:9px 12px;font-size:10px;font-weight:700;text-transform:uppercase;
  letter-spacing:.6px;color:var(--muted);background:var(--bg);text-align:left;
  border-bottom:1px solid var(--border);
}
.rh-table td{padding:9px 12px;font-size:13px;border-bottom:1px solid var(--border);vertical-align:middle}
.rh-table tr:last-child td{border-bottom:none}
.rh-table tr:hover td{background:rgba(255,255,255,.02)}
body.light .rh-table tr:hover td{background:rgba(0,0,0,.02)}
.rh-solde-bar{
  display:flex;align-items:center;gap:8px;
}
.rh-bar-wrap{flex:1;height:6px;background:var(--border);border-radius:3px;overflow:hidden;min-width:60px}
.rh-bar-fill{height:100%;border-radius:3px;background:var(--success);transition:width .3s}
.rh-bar-fill.warn{background:var(--warn)}
.rh-bar-fill.danger{background:var(--danger)}
.rh-badge{
  display:inline-flex;align-items:center;padding:2px 8px;border-radius:10px;
  font-size:11px;font-weight:600;background:var(--accent-bg);color:var(--text2);
}
.rh-badge.cp{background:var(--accent-bg);color:var(--accent)}
.rh-badge.rtt{background:rgba(167,139,250,.12);color:var(--c2)}
.rh-badge.mal{background:rgba(248,113,113,.12);color:var(--danger)}
.rh-badge.aut{background:rgba(148,163,184,.12);color:var(--muted)}
.rh-badge.pose{background:rgba(251,191,36,.12);color:var(--warn)}
.rh-badge.valide{background:rgba(52,211,153,.12);color:var(--success)}
.rh-badge.refuse{background:rgba(248,113,113,.12);color:var(--danger)}
.rh-act-btn{
  padding:4px 10px;border-radius:6px;border:1px solid var(--border);
  background:var(--bg);color:var(--text2);cursor:pointer;font-size:11px;
  font-family:inherit;font-weight:600;transition:all .15s;
}
.rh-act-btn:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}
.rh-act-btn.del:hover{border-color:var(--danger);color:var(--danger);background:rgba(248,113,113,.08)}
.rh-act-btn.ok{border-color:var(--success);color:var(--success)}
.rh-act-btn.ok:hover{background:var(--success);color:white}
.rh-act-btn svg{vertical-align:-1px}
.rh-act-btn.ico{display:inline-flex;align-items:center;justify-content:center;padding:5px 7px}
/* Demandes des employés (static/planning_rh_demandes.js) */
.rh-badge.dm-en_attente{background:var(--accent-bg);color:var(--warn)}
.rh-badge.dm-validee{background:var(--accent-bg);color:var(--success)}
.rh-badge.dm-refusee{background:var(--accent-bg);color:var(--danger)}
.rh-badge.dm-annulee{background:var(--accent-bg);color:var(--muted)}
.rh-dm-scroll{overflow-x:auto}
.rh-dm-com{color:var(--muted);font-size:12px;max-width:280px;white-space:pre-wrap;word-break:break-word}
.rh-dm-note{color:var(--muted);font-size:11px;margin-top:3px}
.rh-dm-aide{color:var(--muted);font-size:11px}
.rh-dm-pills{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.rh-dm-pill{padding:6px 12px;border-radius:8px;border:1px solid var(--border);background:var(--bg);
  color:var(--text2);font-family:inherit;font-size:12px;font-weight:600;cursor:pointer}
.rh-dm-pill:hover{background:var(--card)}
.rh-dm-pill.active{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
.rh-dm-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.rh-dm-check{display:flex!important;align-items:center;gap:8px;text-transform:none!important;letter-spacing:0!important;
  font-size:13px!important;font-weight:500!important;color:var(--text)!important;margin-bottom:6px!important}
.rh-dm-check input{width:auto!important}
.rh-dm-edit{margin-top:16px;padding-top:16px;border-top:1px solid var(--border)}
.rh-dm-inactif td{opacity:.55}
.rh-nav-count{margin-left:auto;min-width:18px;height:18px;padding:0 5px;border-radius:9px;background:var(--danger);
  color:white;font-size:10px;font-weight:700;display:inline-flex;align-items:center;justify-content:center}
@media(max-width:600px){.rh-dm-grid{grid-template-columns:1fr}}
.rh-dm-grid[hidden]{display:none}
.rh-dm-absents{margin-top:4px;font-size:11px;color:var(--muted);display:flex;align-items:center;gap:4px}
.rh-dm-absents.depasse{color:var(--danger);font-weight:600}
.rh-dm-recues{border-color:var(--accent)}
/* Formulaire de congé et calendrier (static/planning_rh_conges.js) */
.rh-cg-grid{padding:16px;display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;align-items:end}
.rh-cg-jours{display:flex;align-items:center;gap:10px;min-height:42px;font-size:13px;color:var(--text2)}
.rh-cg-jours strong{color:var(--text);font-size:15px}
.rh-cg-jours input{max-width:110px}
.rh-cg-lien{background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--accent);
  font-size:11px;font-weight:600;padding:4px 10px;cursor:pointer}
.rh-cg-lien:hover{border-color:var(--accent)}
.rh-cg-tag{margin-left:6px;padding:1px 6px;border-radius:6px;background:var(--accent-bg);color:var(--accent);
  font-size:10px;letter-spacing:0;text-transform:none}
.rh-cg-aide{grid-column:span 2;align-self:center}
.rh-cg-dont{color:var(--muted);font-size:11px}
.rh-cal-wrap{padding:12px 16px 16px}
.rh-cal-barre{display:flex;align-items:center;gap:16px;flex-wrap:wrap;margin-bottom:12px}
.rh-cal-nav{display:flex;align-items:center;gap:6px}
.rh-cal-titre{font-weight:700;font-size:14px;min-width:130px;text-align:center;text-transform:capitalize}
.rh-cal-filtre{font-size:12px;color:var(--text2)}
.rh-cal-legende{display:flex;gap:12px;flex-wrap:wrap;font-size:11px;color:var(--muted);margin-left:auto}
.rh-cal-legende span{display:inline-flex;align-items:center;gap:5px}
.rh-cal-legende i{display:inline-block;width:12px;height:12px;border-radius:3px}
.rh-cal-scroll{overflow-x:auto;border:1px solid var(--border);border-radius:10px}
.rh-cal{border-collapse:separate;border-spacing:0;width:100%;font-size:12px}
.rh-cal th,.rh-cal td{border-bottom:1px solid var(--border);padding:0}
.rh-cal-nom{position:sticky;left:0;z-index:1;background:var(--card);text-align:left;font-weight:600;
  padding:6px 10px!important;white-space:nowrap;border-right:1px solid var(--border)}
.rh-cal-j{min-width:24px;height:34px;font-size:11px;font-weight:600;color:var(--text2);text-align:center}
.rh-cal-j span{display:block;font-size:9px;font-weight:500;color:var(--muted)}
.rh-cal-j.off{color:var(--muted)}
.rh-cal-j.auj{color:var(--accent)}
.rh-cal-c{height:26px;min-width:24px;border-left:1px solid var(--border)}
.rh-cal-c.off,.rh-cal-pied.off{background:var(--bg)}
.rh-cal-c.auj{box-shadow:inset 0 0 0 2px var(--accent)}
.rh-cal-c.on{cursor:default}
.rh-cal-c.on.cp{background:var(--accent)}
.rh-cal-c.on.rtt{background:var(--c2)}
.rh-cal-c.on.abs{background:var(--c3)}
.rh-cal-c.on.pose{opacity:.45}
.rh-cal-c.on[onclick]{cursor:pointer}
.rh-cal-c.on[onclick]:hover{filter:brightness(1.1)}
.rh-cal-tot{text-align:center;font-weight:700;color:var(--text2);padding:0 8px!important;border-left:1px solid var(--border)}
.rh-cal-pied{text-align:center;font-weight:700;color:var(--text2);height:28px;border-left:1px solid var(--border)}
.rh-cal tfoot th,.rh-cal tfoot td{border-bottom:none}
@media(max-width:700px){.rh-cg-grid{grid-template-columns:1fr}.rh-cg-aide{grid-column:auto}.rh-cal-legende{margin-left:0}}
/* Fermetures collectives (static/planning_rh_fermetures.js) */
.rh-fm-natures{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 14px}
.rh-fm-nature{flex:1;min-width:180px;padding:9px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text2);font:inherit;font-size:13px;font-weight:600;cursor:pointer;transition:border-color .15s,background .15s}
.rh-fm-nature:hover{border-color:var(--accent)}
.rh-fm-nature.on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
.rh-fm-box{max-width:820px}
.rh-fm-ligne{cursor:pointer}
.rh-fm-ligne:hover td{background:var(--accent-bg)}
.rh-fm-grid3{display:grid;grid-template-columns:2fr 2fr 1fr;gap:12px}
.rh-fm-resume{display:flex;flex-wrap:wrap;gap:6px;color:var(--text2);font-size:13px}
.rh-fm-mini{color:var(--muted);font-size:11px;font-weight:400}
.rh-fm-pers-hdr{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;
  margin:8px 0;font-size:12px;font-weight:600;color:var(--text2)}
.rh-fm-pers-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:4px 12px;
  max-height:260px;overflow-y:auto;padding:8px;border:1px solid var(--border);border-radius:10px;background:var(--bg)}
.rh-fm-pers{display:flex;align-items:center;gap:8px;font-size:13px;cursor:pointer;padding:3px 0}
.rh-fm-pers input{width:auto}
.rh-fm-pers.off{opacity:.55;cursor:default}
.rh-fm-sel,.rh-fm-nb{background:var(--card);border:1px solid var(--border);border-radius:8px;color:var(--text);
  padding:5px 8px;font-size:12px}
.rh-fm-nb{width:70px}
.rh-fm-alerte{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;
  padding:10px 12px;margin-bottom:12px;border:1px solid var(--warn);border-radius:10px;font-size:12px;color:var(--text2)}
.rh-fm-box .rh-badge{white-space:nowrap}
.rh-badge.rh-fm-couvert{background:var(--accent-bg);color:var(--success)}
.rh-badge.rh-fm-deja_absent{background:var(--accent-bg);color:var(--muted)}
.rh-badge.rh-fm-a_ajouter{background:var(--accent-bg);color:var(--warn)}
.rh-badge.rh-fm-exclu{background:var(--accent-bg);color:var(--muted)}
.rh-fm-lien{background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--accent);
  font-size:11px;padding:2px 8px;cursor:pointer;display:inline-flex;align-items:center;gap:4px}
.rh-fm-lien:hover{border-color:var(--accent)}
@media(max-width:600px){.rh-fm-grid3{grid-template-columns:1fr}}
/* Outils du responsable (static/planning_rh_outils.js) */
.rh-pub{display:inline-flex;align-items:center;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700;background:var(--accent-bg)}
.rh-pub.brouillon{color:var(--muted)}
.rh-pub.publie{color:var(--success)}
.rh-pub.modifie{color:var(--warn)}
.rh-notes-bandeau{display:flex;flex-direction:column;gap:8px;margin-bottom:14px}
.rh-note{display:grid;grid-template-columns:1fr auto;gap:2px 12px;align-items:center;padding:10px 14px;
  background:var(--card);border:1px solid var(--border);border-left:3px solid var(--accent);border-radius:10px}
.rh-note.important{border-left-color:var(--danger)}
.rh-note-meta{font-size:11px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.4px}
.rh-note-texte{grid-column:1;font-size:14px;color:var(--text);white-space:pre-wrap;word-break:break-word}
.rh-note-acts{grid-column:2;grid-row:1/span 2;display:flex;gap:6px}
.rh-gen-apercu{margin-top:4px;padding:12px;background:var(--bg);border-radius:10px;font-size:13px;display:flex;flex-direction:column;gap:6px}
.rh-gen-ignorees{font-size:12px;color:var(--text2);max-height:160px;overflow:auto}
.rh-equite td{min-width:84px}
.rh-eq-cell{display:flex;flex-direction:column;gap:3px;font-weight:600}
.rh-eq-cell i{display:block;height:4px;border-radius:2px;background:var(--accent);opacity:.45;min-width:2px}
.rh-eq-cell.haut{color:var(--warn)}
.rh-eq-cell.haut i{background:var(--warn);opacity:.8}
.rh-equite tfoot td{font-weight:700;color:var(--muted);border-top:1px solid var(--border)}
/* Vue employé sur ordinateur */
.rh-emp{max-width:1180px;margin:0 auto;display:flex;flex-direction:column;gap:16px}
.rh-emp-barre{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.rh-emp-titre{flex:1;font-size:14px;font-weight:700;color:var(--text);min-width:200px}
.rh-emp-semaines{display:grid;gap:16px}
.rh-emp-carte{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:18px;display:flex;flex-direction:column;gap:14px}
.rh-emp-carte.courante{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-bg)}
.rh-emp-tete{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}
.rh-emp-sem{font-size:17px;font-weight:800;color:var(--text)}
.rh-emp-cette{font-size:11px;font-weight:700;color:var(--accent);margin-left:6px;text-transform:uppercase;letter-spacing:.4px}
.rh-emp-postes{display:flex;flex-direction:column;gap:6px}
.rh-emp-poste{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.rh-emp-machine{font-size:15px;font-weight:700;color:var(--text)}
.rh-emp-creneau{padding:3px 10px;border-radius:8px;font-size:12px;font-weight:700;background:var(--accent-bg);color:var(--accent)}
.rh-emp-creneau.c-nuit,.rh-emp-etat.c-nuit{color:var(--c4)}
.rh-emp-creneau.c-aprem,.rh-emp-etat.c-aprem{color:var(--c2)}
.rh-emp-jours{display:grid;gap:6px}
.rh-emp-jour{display:flex;flex-direction:column;gap:4px;padding:10px 8px;border-radius:10px;min-width:0;background:var(--bg);border:1px solid var(--border);min-height:78px}
.rh-emp-jour.aujourdhui{border-color:var(--accent)}
.rh-emp-jour.conge{background:var(--accent-bg)}
.rh-emp-jour.repos{opacity:.6}
.rh-emp-jlib{font-size:11px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.4px}
.rh-emp-jlib b{color:var(--text);font-size:13px}
.rh-emp-etat{font-size:13px;font-weight:700;color:var(--accent)}
.rh-emp-etat.conge{color:var(--warn)}
.rh-emp-etat.repos{color:var(--muted)}
.rh-emp-heures{font-size:11px;color:var(--text2);font-variant-numeric:tabular-nums}
.rh-emp-heures.amenage{color:var(--accent);font-weight:700}
.rh-emp-maint{display:inline-flex;align-items:center;gap:4px;margin-top:2px;padding:3px 6px;border-radius:6px;border:1px solid var(--border);
  background:var(--card);color:var(--text2);font-size:11px;font-family:inherit;cursor:pointer}
.rh-emp-maint:hover{border-color:var(--accent);color:var(--accent)}
.rh-emp-vide{font-size:13px;color:var(--muted)}
.rh-empty{text-align:center;padding:32px;color:var(--muted);font-size:13px}

/* ── Toast ──────────────────────────────────────────── */
#rh-toast{
  position:fixed;bottom:24px;left:50%;transform:translateX(-50%);
  padding:12px 20px;border-radius:12px;font-size:13px;font-weight:600;
  box-shadow:0 8px 32px rgba(0,0,0,.4);z-index:9999;
  pointer-events:none;transition:opacity .3s;opacity:0;
  white-space:nowrap;
}
#rh-toast.show{opacity:1}
#rh-toast.success{background:#0d2a1a;color:var(--success);border:1px solid rgba(52,211,153,.3)}
#rh-toast.error{background:#2a0d0d;color:var(--danger);border:1px solid rgba(248,113,113,.3)}
#rh-toast.warn{background:#2a200d;color:var(--warn);border:1px solid rgba(251,191,36,.3)}
body.light #rh-toast.success{background:#ecfdf5;color:#065f46;border-color:#6ee7b7}
body.light #rh-toast.error{background:#fef2f2;color:#991b1b;border-color:#fca5a5}
body.light #rh-toast.warn{background:#fffbeb;color:#92400e;border-color:#fcd34d}

/* ── Modal ──────────────────────────────────────────── */
.rh-modal-ov{
  position:fixed;inset:0;background:rgba(0,0,0,.65);z-index:1000;
  display:flex;align-items:center;justify-content:center;padding:16px;
  backdrop-filter:blur(4px);
}
.rh-modal-box{
  background:var(--card);border:1px solid var(--border);border-radius:16px;
  padding:24px;width:100%;max-width:480px;
  box-shadow:0 24px 80px rgba(0,0,0,.5);
  max-height:90vh;overflow-y:auto;
}
.rh-modal-box h3{font-size:16px;font-weight:800;margin-bottom:16px;padding-right:32px}
.rh-modal-close{
  position:absolute;top:14px;right:14px;width:30px;height:30px;
  border-radius:8px;border:1px solid var(--border);background:transparent;
  color:var(--muted);cursor:pointer;font-size:18px;display:flex;
  align-items:center;justify-content:center;
}
.rh-modal-close:hover{border-color:var(--danger);color:var(--danger);background:rgba(248,113,113,.08)}
.rh-modal-box{position:relative}
.rh-field{margin-bottom:14px}
.rh-field label{
  display:block;font-size:11px;font-weight:700;text-transform:uppercase;
  letter-spacing:.6px;color:var(--muted);margin-bottom:6px;
}
.rh-field input,.rh-field select,.rh-field textarea{
  width:100%;padding:9px 12px;background:var(--card);
  border:1px solid var(--border);border-radius:8px;
  color:var(--text);font-size:13px;outline:none;transition:border-color .15s;
}
.rh-field select option{background:var(--card);color:var(--text)}
.rh-field input:focus,.rh-field select:focus,.rh-field textarea:focus{border-color:var(--accent)}
.rh-modal-acts{display:flex;gap:10px;justify-content:flex-end;margin-top:20px}
.rh-btn{
  padding:9px 20px;border-radius:8px;border:none;cursor:pointer;
  font-size:13px;font-weight:700;font-family:inherit;transition:all .15s;
}
.rh-btn.primary{background:var(--accent);color:white}
.rh-btn.danger{background:var(--danger);color:white}
.rh-btn.danger:hover{filter:brightness(1.08)}
.rh-btn.primary:hover{filter:brightness(1.08)}
.rh-btn.secondary{background:var(--bg);border:1px solid var(--border);color:var(--text2)}
.rh-btn.secondary:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}
.rh-btn:disabled{opacity:.5;cursor:not-allowed}

/* Alerte samedi non travaillé (production) — au-dessus modales, toast et dock */
.rh-samedi-warn-ov{
  position:fixed;inset:0;background:rgba(0,0,0,.7);z-index:12000;
  display:flex;align-items:center;justify-content:center;padding:16px;
  backdrop-filter:blur(4px);
}
.rh-samedi-warn-box{
  background:var(--card);border:1px solid rgba(251,191,36,.35);border-radius:16px;
  padding:28px 32px;width:100%;max-width:440px;
  box-shadow:0 24px 80px rgba(0,0,0,.5);text-align:center;
}
.rh-samedi-warn-icon{
  display:inline-flex;align-items:center;justify-content:center;
  width:52px;height:52px;border-radius:50%;
  background:rgba(251,191,36,.12);color:var(--warn);margin-bottom:16px;
}
.rh-samedi-warn-box h3{
  font-size:16px;font-weight:800;color:var(--text);margin:0 0 12px;padding:0;
}
.rh-samedi-warn-box p{
  font-size:13px;line-height:1.65;color:var(--text2);margin:0 0 24px;text-align:left;
}
.rh-samedi-warn-box .rh-modal-acts{margin-top:0;justify-content:center}

/* Modale détail jours */
.rh-dd-modal-box{
  background:var(--card);border-radius:16px;padding:28px 32px;
  width:min(760px,95vw);max-height:88vh;overflow-y:auto;
  position:relative;box-shadow:0 16px 48px rgba(0,0,0,.45);
}
.rh-dd-modal-box h3{font-size:15px;font-weight:800;margin-bottom:4px;padding-right:36px}
.rh-dd-subtitle{font-size:12px;color:var(--muted);margin-bottom:20px}
.rh-dd-table{width:100%;border-collapse:collapse;font-size:13px}
.rh-dd-table th{
  padding:8px 10px;text-align:center;font-size:11px;font-weight:700;
  text-transform:uppercase;letter-spacing:.5px;color:var(--muted);
  border-bottom:1px solid var(--border);
}
.rh-dd-table th.rh-dd-name-col{text-align:left}
.rh-dd-table td{padding:6px 8px;border-bottom:1px solid rgba(255,255,255,.04);text-align:center;vertical-align:middle}
.rh-dd-table td.rh-dd-name-col{text-align:left;font-weight:600;font-size:13px;white-space:nowrap;padding-right:16px}
.rh-dd-day-btn{
  width:42px;height:36px;border-radius:8px;border:1px solid var(--border);
  background:transparent;cursor:pointer;font-size:11px;font-weight:700;
  color:var(--muted);transition:all .15s;
}
.rh-dd-day-btn.on{background:color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent);border-color:var(--accent);color:var(--accent)}
.rh-dd-day-btn.conge{background:rgba(234,179,8,.08);border-color:rgba(234,179,8,.3);color:var(--warn);cursor:default;font-size:9px}
.rh-dd-day-btn:not(.conge):hover{border-color:var(--accent);color:var(--accent);background:color-mix(in srgb,var(--accent,#22d3ee) 6%,transparent)}
.rh-dd-day-hdr{font-size:11px}
.rh-dd-day-date{font-size:10px;color:var(--muted);font-weight:400;margin-top:2px}
.rh-dd-eye-btn{
  display:inline-flex;align-items:center;justify-content:center;
  width:22px;height:22px;border-radius:6px;border:1px solid var(--border);
  background:transparent;color:var(--muted);cursor:pointer;font-size:13px;
  transition:all .15s;vertical-align:middle;
}
.rh-dd-eye-btn:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}

/* Person search list in modal */
.rh-person-list{display:flex;flex-direction:column;gap:4px;max-height:280px;overflow-y:auto;margin-top:8px}
.rh-person-item{
  display:flex;align-items:center;justify-content:space-between;
  padding:8px 12px;border-radius:8px;border:1px solid var(--border);
  cursor:pointer;transition:all .15s;
}
.rh-person-item:hover:not(.blocked){border-color:var(--accent);background:var(--accent-bg)}
.rh-person-item.blocked{opacity:.5;cursor:not-allowed}
.rh-person-item.warn{border-color:var(--warn);background:rgba(234,179,8,.06)}
.rh-person-item.warn:hover{border-color:var(--warn);background:rgba(234,179,8,.13)}
.rh-person-name{font-size:13px;font-weight:600;color:var(--text)}
.rh-person-info{font-size:11px;color:var(--muted);margin-top:2px}
.rh-person-status{font-size:11px;font-weight:600}
.rh-person-status.ok{color:var(--success)}
.rh-person-status.blocked{color:var(--danger)}
.rh-person-status.conge{color:var(--danger)}
.rh-person-status.warn{color:var(--warn)}
.rh-search-inp{
  width:100%;padding:9px 12px;background:var(--bg);border:1px solid var(--border);
  border-radius:8px;color:var(--text);font-size:13px;outline:none;
  margin-bottom:8px;
}
.rh-search-inp:focus{border-color:var(--accent)}

/* ── Opérateur view ──────────────────────────────────── */
.rh-op-wrap{max-width:520px;margin:0 auto;padding:8px 0}
.rh-op-card{
  background:var(--card);border:1px solid var(--border);border-radius:14px;
  padding:20px;margin-bottom:16px;
}
.rh-op-card-title{
  font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.8px;
  color:var(--muted);margin-bottom:12px;display:flex;align-items:center;gap:7px;
}
.rh-op-no-plan{
  padding:28px;text-align:center;color:var(--muted);font-size:13px;
  border:1px dashed var(--border);border-radius:10px;
}
.rh-op-row{display:flex;align-items:center;gap:10px;padding:6px 0;border-bottom:1px solid var(--border)}
.rh-op-row:last-child{border-bottom:none}
.rh-op-key{font-size:12px;color:var(--muted);min-width:110px}
.rh-op-val{font-size:13px;font-weight:600;color:var(--text)}
.rh-op-val.accent{color:var(--accent)}
.rh-op-wk-nav{display:flex;align-items:center;gap:10px;margin-bottom:16px}
.rh-op-wk-lbl{font-size:14px;font-weight:700;flex:1;text-align:center}
.rh-op-nav-btn{
  padding:6px 14px;border-radius:8px;border:1px solid var(--border);
  background:var(--card);color:var(--text2);cursor:pointer;font-size:13px;
  font-family:inherit;transition:all .15s;
}
.rh-op-nav-btn:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}

/* ── Print ──────────────────────────────────────────── */
@media print{
  body{background:#fff!important;color:#000!important;overflow:auto!important;font-size:9px}
  html,body{height:auto!important;overflow:visible!important}
  .app{display:block!important;height:auto!important;overflow:visible!important}
  .sidebar,.mobile-topbar,.sidebar-overlay,.rh-hdr,.rh-conges-wrap .rh-section:not(.print-target){display:none!important}
  .rh-main{overflow:visible!important;padding:0!important;margin:0!important}
  .rh-content{overflow:visible!important;padding:0!important;margin:0!important}
  .rh-grid-wrap{border:none!important;overflow:visible!important;padding:0!important;margin:0!important}

  .rh-machine-block{page-break-inside:avoid;margin-bottom:8px}
  .rh-machine-section-hdr{padding:4px 8px;margin-bottom:4px;font-size:11px}
  .rh-grid{border:1px solid #000!important;border-collapse:collapse!important;width:100%}
  .rh-grid th{font-size:8px!important;padding:2px 4px!important;border:1px solid #000!important;background:#f5f5f5!important}
  .rh-grid td{font-size:8px!important;padding:0!important;border:1px solid #ddd!important}

  .rh-poste-col{width:70px!important;padding:2px 4px!important}
  .rh-week-col{min-width:45px!important}
  .rh-poste-label{padding:2px 4px!important;font-size:8px!important;white-space:normal!important;background:transparent!important}
  .rh-label-content{font-size:8px}
  .rh-week-hdr{padding:4px 8px;font-size:10px}
  .rh-creneau-hdr td{padding:2px 4px!important;font-size:8px}
  .rh-chip{font-size:7px!important;padding:1px 3px!important;border:1px solid #000!important}
  .rh-chip-name{font-size:7px!important}
  .rh-conge-inline-badge{font-size:6px!important;color:#7a5200!important}
  .rh-conge-badge{font-size:7px!important;padding:1px 3px!important}
  .rh-dd-eye-btn{display:none!important}
  .rh-add-btn,.rh-chip-del,.rh-row-btns,.rh-act-btn{display:none!important}
  /* Cellules avec détail jour : masquer chips, afficher mini-tableau */
  .rh-cell--has-detail .rh-chip{display:none!important}
  .rh-cell--has-detail .rh-dd-eye-btn{display:none!important}
  .rh-cell-print-detail{display:block!important}
  .rh-print-day-tbl{border-collapse:collapse;font-size:6px;width:100%}
  .rh-print-day-tbl th{border:1px solid #999;padding:1px 2px;text-align:center;font-weight:700;background:#e8e8e8!important;font-size:5.5px}
  .rh-print-day-tbl td{border:1px solid #ccc;padding:1px 2px;text-align:center;font-size:6px}
  .rh-print-day-tbl td.rh-pdt-name{text-align:left;font-weight:700;font-size:6px;white-space:nowrap;max-width:60px;overflow:hidden;text-overflow:ellipsis}
  .rh-print-day-tbl .rh-pdt-on{color:#000;font-weight:900}
  .rh-print-day-tbl .rh-pdt-off{color:#bbb}
  .rh-print-day-tbl .rh-pdt-conge{color:#888;font-style:italic;font-size:5px}
  .rh-section.print-target{display:block!important}
  .rh-section-hdr .rh-icon-btn{display:none!important}
  .print-header{display:block!important;margin-bottom:8px;font-size:12px;font-weight:800}
  #rh-content.rh-impr-planning>*:not(.rh-print-pivot-wrap){display:none!important}
  .rh-print-pivot-wrap{display:block}
  .rh-print-header{font-size:14px;font-weight:800;margin-bottom:12px}
  .rh-pivot-table{border-collapse:collapse;width:100%;margin-bottom:16px}
  .rh-pivot-table th,.rh-pivot-table td{border:1px solid #000;font-size:9px;padding:3px 5px}
  .rh-pivot-table th{background:#e0e0e0!important;font-weight:bold!important}

  @page{margin:0.5cm;size:A4 landscape}
}
.print-header{display:none}
@media screen{.rh-print-pivot-wrap{display:none}}
.rh-cell-print-detail{display:none} /* visible uniquement en impression */

/* ── Topbar mobile : titre + barre d'outils ───────────── */
.rh-mobile-toolbar{display:none}
.rh-mobile-range-lbl{
  font-size:10px;font-weight:600;color:var(--muted);
  max-width:min(140px,32vw);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;
}
.rh-icon-btn--icon-only{min-width:36px;padding:6px 10px}
.rh-icon-btn--icon-only .rh-icon-btn-label{display:none}

/* ── Responsive (même seuil que les autres apps MySifa) ─ */
@media(max-width:900px){
  .mobile-topbar{
    display:flex;flex-direction:column;align-items:stretch;gap:0;
    position:fixed;top:0;left:0;right:0;z-index:120;
    background:var(--bg);padding:8px 12px 10px;border-bottom:1px solid var(--border);
  }
  .rh-mobile-toolbar{
    display:flex;align-items:center;justify-content:center;
    flex-wrap:wrap;gap:6px;padding-top:8px;margin-top:8px;
    border-top:1px solid var(--border);
  }
  .rh-mobile-toolbar .rh-wk-nav button{padding:6px 8px;font-size:12px}
  .rh-mobile-toolbar .rh-range-tab{padding:5px 10px;font-size:11px}
  .rh-mobile-toolbar .rh-icon-btn{font-size:11px;padding:5px 8px}
  .rh-mobile-toolbar .rh-annee-sel{font-size:11px;padding:4px 8px}
  body.has-topbar .main.rh-main{padding-top:118px}
  .rh-hdr{display:none!important}
  .rh-op-wrap>.rh-op-wk-nav{display:none!important}
  .sidebar{
    position:fixed;left:0;top:0;bottom:0;z-index:900;
    transform:translateX(-105%);transition:transform .18s ease;
    box-shadow:0 16px 48px rgba(0,0,0,.55);
  }
  body.sb-open .sidebar{transform:translateX(0)}
  .rh-content{padding:12px 14px}
  /* Chaque machine défile seule, son titre reste en place, et une machine à un
     seul poste ne défile pas du tout. */
  .rh-grid-wrap{overflow:visible}
  .rh-machine-block{overflow-x:auto;-webkit-overflow-scrolling:touch}
  .rh-machine-section-hdr{position:sticky;left:0;z-index:7}
  .rh-grid{min-width:0}
  .rh-grid thead th.rh-poste-col{width:88px;min-width:88px;max-width:88px;white-space:normal;padding:8px;font-size:9.5px;line-height:1.25}
  .rh-grid thead th.rh-week-col{min-width:150px}
  .rh-poste-label{padding:6px 6px 6px 8px!important;white-space:normal;width:88px;min-width:88px;max-width:88px}
  .rh-poste-label-inner{flex-direction:column;align-items:flex-start;gap:4px}
  /* La colonne reste figée pendant le défilement : un fond translucide y laisse
     passer les noms de la colonne voisine. */
  .rh-grid .rh-cur-week-row .rh-poste-label{background:color-mix(in srgb,var(--accent) 13%,var(--bg))!important}
}

/* ── Loading ──────────────────────────────────────────── */
.rh-loading{display:flex;align-items:center;justify-content:center;padding:60px;color:var(--muted);font-size:13px;gap:10px}
.rh-spinner{width:20px;height:20px;border:2px solid var(--border);border-top-color:var(--accent);border-radius:50%;animation:spin .7s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}

/* ── Année selector ──────────────────────────────────── */
.rh-annee-sel{
  padding:5px 10px;background:var(--bg);border:1px solid var(--border);
  border-radius:8px;color:var(--text);font-size:12px;font-family:inherit;outline:none;
}
.rh-annee-sel:focus{border-color:var(--accent)}

/* ── Grille inversée (colonne=poste, ligne=horaire) ── */
.rh-machine-block{border-bottom:2px solid var(--border)}
.rh-machine-block:last-child{border-bottom:none}
.rh-machine-section-hdr{
  padding:8px 14px;font-size:13px;font-weight:800;text-transform:uppercase;
  letter-spacing:1px;background:var(--card);color:var(--text);
  display:flex;align-items:center;border-bottom:1px solid var(--border);
}
.rh-week-cur{color:var(--accent)}
.rh-cur-week-row td{background:var(--accent-bg)!important}
.rh-cur-week-row .rh-poste-label{background:var(--accent-bg)!important}


/* ── Cross-app sidebar section ──────────────────────── */
.rh-sb-section-title{
  font-size:9px;font-weight:700;text-transform:uppercase;letter-spacing:1px;
  color:var(--muted);padding:0 10px 4px;margin-top:12px;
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
<script src="/static/support_widget.js"></script>
<script>window.__MYSIFA_APP__='planning_rh';</script>
<link rel="stylesheet" href="/static/mysifa_dock.css?v=3">
<link rel="stylesheet" href="/static/mysifa_postit.css?v=12">
<link rel="stylesheet" href="/static/mysifa_cmdk.css">
<script src="/static/mysifa_dock.js?v=5"></script>
<script src="/static/mysifa_postit.js?v=16"></script>
<script src="/static/mysifa_cmdk.js?v=3"></script>
<script src="/static/mysifa_guides.js?v=2"></script>
<!-- Adresse de la page : vue, onglet, semaine, horizon, fenêtre ouverte (url-etat.md). -->
<script src="/static/mysifa_url.js?v=4"></script>
<script src="/static/planning_rh_url.js?v=6"></script>
<script src="/static/planning_rh_impression.js?v=1"></script>
<!-- Demandes des employés et motifs d'absence (onglet Demandes). -->
<script src="/static/planning_rh_demandes.js?v=6"></script>
<!-- Formulaire de congé (jours tirés des dates) et calendrier des absences. -->
<script src="/static/planning_rh_conges.js?v=2"></script>
<!-- Fermetures collectives (fermeture annuelle, pont) : un congé posé à chacun. -->
<script src="/static/planning_rh_fermetures.js?v=2"></script>
<!-- Outils du responsable (génération, publication, notes, équité) et vue employé. -->
<script src="/static/planning_rh_outils.js?v=3"></script>
<!-- Heures par salarié pour la paie (vue RH, onglet Heures). -->
<script src="/static/planning_rh_heures.js?v=3"></script>
<script src="/static/mysifa_ai_chat.js?v=5"></script>
<script src="/static/chat_mentions.js?v=2"></script>
<script src="/static/chat_widget.js?v=24"></script>
<script src="/static/chat_widget_v2.js?v=12"></script>
<script src="/static/mysifa_cal_rappel.js?v=9"></script>
<div id="root" class="app">
  <div class="sidebar-overlay" id="rh-sb-overlay" onclick="closeSidebar()"></div>
  <nav class="sidebar" id="rh-sb">
    <div class="logo">
      <div class="logo-brand">Planning <span>RH</span></div>
      <div class="logo-sub">by SIFA</div>
    </div>
    <div id="rh-sb-nav" class="msb-nav"><!-- injecté JS --></div>
    <!-- Pied commun (static/mysifa_sidebar.js), rempli au chargement. -->
    <div class="sidebar-bottom msb-footer" id="rh-sb-bot" data-msb-footer data-msb-app="Planning RH" data-msb-version="__V_LABEL__"></div>
  </nav>
  <main class="main rh-main">
    <div class="mobile-topbar" id="rh-mobile-topbar"><!-- injecté JS --></div>
    <div class="rh-hdr" id="rh-hdr"><!-- injecté JS --></div>
    <div class="rh-content" id="rh-content"><!-- injecté JS --></div>
  </main>
</div>
<div id="rh-toast"></div>
<div id="rh-modal-root"></div>
<div id="rh-alert-root"></div>

<script>
// ── Constantes grille ─────────────────────────────────────
const GRID_DEF = [
  { code:'RESP', label:"Chef d'atelier", color:'var(--c5)', special:true,
    creneaux:[ { key:'journee', label:'Journée', hours:null, postes:['resp_atelier'] } ]
  },
  { code:'LOG', label:'Logistique / Expédition', color:'var(--accent)', special:true,
    creneaux:[ { key:'journee', label:'Journée', hours:'08:00 – 16:00', postes:['logistique'], multi:true } ]
  },
  // Personnes sans poste fixe, disponibles pour remplacer ou renforcer.
  { code:'TOUR', label:'Polyvalent', color:'var(--muted)', special:true,
    creneaux:[ { key:'journee', label:'Journée', hours:null, postes:['tournant'], multi:true } ]
  },
  { code:'C1',  label:'Cohésio 1',             color:'var(--c1)',
    creneaux:[
      { key:'matin', label:'Matin',       hours:'05:25 – 13:00', hours_fri:'06:40 – 13:00', postes:['conducteur','aide'] },
      { key:'aprem', label:'Après-midi',  hours:'13:00 – 20:35', hours_fri:'13:00 – 19:20', postes:['conducteur','aide'] }
    ]
  },
  { code:'C2',  label:'Cohésio 2',             color:'var(--c2)',
    creneaux:[
      { key:'matin', label:'Matin',       hours:'05:25 – 13:00', hours_fri:'06:40 – 13:00', postes:['conducteur','aide'] },
      { key:'aprem', label:'Après-midi',  hours:'13:00 – 20:35', hours_fri:'13:00 – 19:20', postes:['conducteur','aide'] }
    ]
  },
  { code:'DSI', label:'DSI',                   color:'var(--c3)',
    creneaux:[
      { key:'matin', label:'Matin',       hours:null, postes:['conducteur'] },
      { key:'aprem', label:'Après-midi',  hours:null, postes:['conducteur'] }
    ]
  },
  { code:'REP', label:'Repiquage',             color:'var(--c4)',
    creneaux:[
      { key:'matin', label:'Matin',       hours:null, postes:['conducteur'] },
      { key:'aprem', label:'Après-midi',  hours:null, postes:['conducteur'] }
    ]
  },
];

// Retourne les créneaux effectifs d'une machine, en s'appuyant sur rh_machine_config
// quand disponible. Défauts codés (GRID_DEF.creneaux) utilisés pour les machines
// sans config, ou pour LOG / RESP (rôles pilotés à part).
function getEffectiveCreneaux(mdef){
  if(!mdef) return [];
  if(mdef.special) return mdef.creneaux;                 // LOG, RESP, TOUR
  if(!S.machines || !S.machineConfigs) return mdef.creneaux;
  const mac = S.machines.find(x=>x.code===mdef.code);
  if(!mac) return mdef.creneaux;
  const cfg = (S.machineConfigs||[]).find(c=>c.machine_id===mac.id||String(c.machine_id)===String(mac.id));
  if(!cfg) return mdef.creneaux;
  // Postes : hérités des créneaux codés (matin/aprem définissent les mêmes postes).
  const basePostes = (mdef.creneaux[0]&&mdef.creneaux[0].postes)?mdef.creneaux[0].postes:['conducteur'];
  // Horaire du vendredi : réglé par machine (vide = comme les autres jours).
  const ven=k=>cfg[k+'_debut_ven']&&cfg[k+'_fin_ven']?(cfg[k+'_debut_ven']+' – '+cfg[k+'_fin_ven']):null;
  const out=[];
  if(+cfg.matin_actif===1){
    out.push({key:'matin',label:'Matin',
      hours:(cfg.matin_debut+' – '+cfg.matin_fin),
      hours_fri:ven('matin'), postes:basePostes});
  }
  if(+cfg.aprem_actif===1){
    out.push({key:'aprem',label:'Après-midi',
      hours:(cfg.aprem_debut+' – '+cfg.aprem_fin),
      hours_fri:ven('aprem'), postes:basePostes});
  }
  if(+cfg.nuit_actif===1){
    out.push({key:'nuit',label:'Nuit',
      hours:(cfg.nuit_debut+' – '+cfg.nuit_fin),
      hours_fri:null, postes:basePostes});
  }
  // Aucun créneau actif : on retombe sur les défauts pour éviter une machine muette.
  if(!out.length) return mdef.creneaux;
  return out;
}

const POSTE_LABELS = {
  conducteur:'Conducteur', aide:'Aide-conducteur',
  resp_atelier:"Chef d'atelier", logistique:'Logistique', tournant:'Polyvalent'
};
// Postes sans machine : chacun a sa ligne dédiée dans la grille.
const SPECIAL_POSTE_CODES = { logistique:'LOG', resp_atelier:'RESP', tournant:'TOUR' };
function isSpecialRowAssignment(a, machineCode){
  return SPECIAL_POSTE_CODES[a.poste]===machineCode;
}
const TYPE_CONGE_LABELS = { CP:'Congés payés', maladie:'Maladie', autre:'Autre' };
// Jours fériés nationaux {AAAA-MM-JJ: libellé}, tirés de config.FERIES_NATIONAUX_FR.
window.PRH_FERIES = __PRH_FERIES__;
// Nationaux gardés à part : les fériés saisis (fermeture « Jour férié ») s'y ajoutent au chargement.
window.PRH_FERIES_NATIONAUX = Object.assign({}, window.PRH_FERIES);
const STATUT_CONGE_LABELS = { pose:'Posé', valide:'Validé', refuse:'Refusé' };

// ── Helpers bitmask jours (Lun=bit0 … Ven=bit4, Sam=bit5 ; 31=lun–ven, 32=samedi) ──
const JOURS_LABELS  = ['Lun','Mar','Mer','Jeu','Ven','Sam'];
const JOURS_LONGS   = ['Lundi','Mardi','Mercredi','Jeudi','Vendredi','Samedi'];
const JOURS_MASK_WEEK = 31;
const JOURS_MASK_ALL  = 63;
const JOURS_BIT_SAMEDI = 32;
const JOURS_FULL_WEEK = 31;

function joursToFlags(jours){ // bitmask → [bool×6]
  return JOURS_LABELS.map((_,i)=>!!((jours>>i)&1));
}
function joursFromFlags(flags){ // [bool×6] → bitmask
  return flags.reduce((acc,v,i)=>v?acc|(1<<i):acc, 0);
}
function joursToList(jours){ // bitmask → ['Lun','Mer',…,'Sam']
  return JOURS_LABELS.filter((_,i)=>(jours>>i)&1);
}
function joursToDisplay(jours){ // '' si lun–ven complets sans samedi, sinon liste des jours
  const wk=jours&JOURS_MASK_WEEK;
  const sat=!!(jours&JOURS_BIT_SAMEDI);
  if(wk===JOURS_FULL_WEEK&&!sat) return '';
  const parts=[];
  if(wk<JOURS_FULL_WEEK) parts.push(...JOURS_LABELS.slice(0,5).filter((_,i)=>(wk>>i)&1));
  if(sat) parts.push('Sam');
  return parts.join(', ');
}
function chipClassForJours(joursVal){
  if(joursVal&JOURS_BIT_SAMEDI) return ' sat';
  if((joursVal&JOURS_MASK_WEEK)<JOURS_FULL_WEEK) return ' warn';
  return '';
}
function toLocalDateStr(d){
  const y=d.getFullYear();
  const m=String(d.getMonth()+1).padStart(2,'0');
  const day=String(d.getDate()).padStart(2,'0');
  return `${y}-${m}-${day}`;
}
function weekSaturdayDate(ws){
  const mon=weekMonday(ws);
  const sat=new Date(mon);
  sat.setDate(mon.getDate()+5);
  return toLocalDateStr(sat);
}
async function isSamediProdTravaille(machineId,semaine){
  if(!machineId) return true;
  try{
    const q=new URLSearchParams({machine_id:String(machineId),semaine});
    const r=await fetch(`${API}/samedi-prod-travaille?${q}`,{credentials:'include'});
    if(!r.ok) return false;
    const data=await r.json();
    return !!data.samedi_travaille;
  }catch(e){ return false; }
}
function closeSamediProdWarn(){
  document.getElementById('rh-samedi-warn-active')?.remove();
  const root=document.getElementById('rh-alert-root');
  if(root) root.innerHTML='';
  if(typeof S._afterSamediWarn==='function'){
    const fn=S._afterSamediWarn;
    S._afterSamediWarn=null;
    fn();
  }
}
function warnSamediProdNonTravaille(afterClose){
  closeSamediProdWarn();
  if(typeof afterClose==='function') S._afterSamediWarn=afterClose;
  const ov=document.createElement('div');
  ov.className='rh-samedi-warn-ov';
  ov.id='rh-samedi-warn-active';
  ov.setAttribute('role','dialog');
  ov.setAttribute('aria-modal','true');
  ov.setAttribute('aria-labelledby','rh-samedi-warn-title');
  const box=document.createElement('div');
  box.className='rh-samedi-warn-box';
  box.innerHTML=
    '<div class="rh-samedi-warn-icon">'+icon('alert',28)+'</div>'+
    '<h3 id="rh-samedi-warn-title">Samedi non travaillé en production</h3>'+
    '<p>Le samedi n\'est pas marqué comme travaillé dans le planning de production '+
    '(MyProd › Planning). Contactez le gestionnaire du planning production pour activer '+
    'le samedi sur cette machine et cette semaine.</p>'+
    '<div class="rh-modal-acts">'+
    '<button type="button" class="rh-btn primary" id="rh-samedi-warn-ok">Compris</button>'+
    '</div>';
  ov.appendChild(box);
  document.body.appendChild(ov);
  const btn=document.getElementById('rh-samedi-warn-ok');
  if(btn){
    btn.onclick=closeSamediProdWarn;
    requestAnimationFrame(()=>btn.focus());
  }
  return true;
}
async function alertSamediProdIfNeeded(machineId,semaine,jours,prevJours,afterClose){
  if(!(jours&JOURS_BIT_SAMEDI)) return false;
  if((prevJours!==undefined)&&(prevJours&JOURS_BIT_SAMEDI)) return false;
  const mid=machineId??null;
  if(!mid) return false;
  const ok=await isSamediProdTravaille(mid,semaine);
  if(!ok) return warnSamediProdNonTravaille(afterClose);
  return false;
}
// Bitmask des jours de congé d'un opérateur sur une semaine donnée
function congeCouvreSamedi(userId, ws){
  const sam=new Date(weekMonday(ws)); sam.setDate(sam.getDate()+5);
  const iso=toLocalDateStr(sam);
  return userCongesThisWeek(userId,ws).some(c=>c.date_debut<=iso&&c.date_fin>=iso);
}
function congeJoursBitmask(userId, ws){
  const conges=userCongesThisWeek(userId,ws);
  if(!conges.length) return 0;
  const mon=weekMonday(ws);
  const fri=new Date(mon); fri.setDate(mon.getDate()+4);
  let mask=0;
  conges.forEach(c=>{
    const deb=new Date(c.date_debut+'T00:00:00');
    const fin=new Date(c.date_fin+'T00:00:00');
    let cur=new Date(Math.max(deb.getTime(),mon.getTime()));
    const end=new Date(Math.min(fin.getTime(),fri.getTime()));
    while(cur<=end){
      const dow=cur.getDay();
      if(dow>=1&&dow<=5) mask|=(1<<(dow-1));
      cur.setDate(cur.getDate()+1);
    }
  });
  return mask;
}
// Jours lun–ven où la personne ne peut pas travailler : férié ou fermeture collective.
function joursFermes(userId,ws){
  const mon=weekMonday(ws), feries=window.PRH_FERIES||{};
  let masque=0;
  for(let i=0;i<5;i++){
    const d=new Date(mon); d.setDate(mon.getDate()+i);
    const iso=toLocalDateStr(d);
    const ferme=feries[iso]||S.conges.some(c=>c.fermeture_id&&c.user_id===userId&&c.statut!=='refuse'&&c.date_debut<=iso&&c.date_fin>=iso);
    if(ferme) masque|=1<<i;
  }
  return masque;
}
// Jours affichés d'une affectation : ceux enregistrés, moins les congés de la semaine
// (comme la vue « Répartition par jour », où un congé l'emporte). Tous les jours ouverts
// travaillés = semaine complète, rien à préciser (ex. lun–jeu quand le vendredi est férié).
function joursAffiches(a,ws){
  const sem=ws||a.semaine;
  let j=(a.jours!==undefined?a.jours:31)&~congeJoursBitmask(a.user_id,sem);
  if(((j&JOURS_MASK_WEEK)|joursFermes(a.user_id,sem))===JOURS_FULL_WEEK) j|=JOURS_FULL_WEEK;
  return j;
}

// ── État global ────────────────────────────────────────
const S = {
  user: null, isEditor: false, tab: 'planning',
  isReadOnlyAdmin: false,
  // Deux vues distinctes : 'atelier' (planning postes + congés fabrication/logistique)
  // ou 'rh' (congés + soldes de TOUS les employés — comptabilité / direction / superadmin).
  view: 'atelier',
  hasAtelier: false, hasRH: false,
  canEditAtelier: false, canEditRH: false,
  viewRange: 2, baseOffset: 0, detailMode: false,
  machines: [], personnel: [], planning: [], conges: [], soldes: [],
  myMaintenance: [], myMaintDetail: null,   // v2.2.59 : créneaux de maintenance de l'user courant
  annee: new Date().getFullYear(),
  modal: null, toast: null, loading: false,
  opOffset: 0,          // opérateur : décalage semaine
  opViewRange: 2,       // opérateur : plage de vue (1, 2 ou 4 semaines — 4 desktop)
  editConge: null,      // congé en cours d'édition
  editSolde: null,      // solde en cours d'édition
  congeForm: prhCongeFormVide(),
  congesAffichage: 'liste', // 'liste' | 'calendrier' (Congés posés)
  congesMois: '',           // mois du calendrier AAAA-MM (vide = mois courant)
  congesCalAbsents: false,  // calendrier : seulement les employés absents du mois
  soldeForm: { user_id:'', quota_cp:25, quota_rtt:0, note:'' },
  personSearch: '',
  modalTarget: null,     // { semaine, machineCode, poste, creneau, machineId }
  dayDetailTarget: null, // { semaine, machineCode, poste, creneau, machineId }
  dayDetailEdit: {},     // { [planId]: joursFlags [bool×6] }
  machineConfigs: [],    // Config équipes par machine (rh_machine_config)
  machineConfigSelected: null, // machine_id sélectionnée dans le modal réglages
  machineConfigDraft: null, // brouillon en cours d'édition
  machineConfigsLoaded: false, // évite un fetch au premier rendu si déjà chargé
};

// ── Helpers semaines ───────────────────────────────────
function getISOWeek(d){
  const dt=new Date(d); dt.setHours(0,0,0,0);
  dt.setDate(dt.getDate()+3-(dt.getDay()+6)%7);
  const w1=new Date(dt.getFullYear(),0,4);
  return{year:dt.getFullYear(),week:1+Math.round(((dt-w1)/86400000-3+(w1.getDay()+6)%7)/7)};
}
function weekStr(d){const{year,week}=getISOWeek(d);return`${year}-W${String(week).padStart(2,'0')}`;}
function weekMonday(ws){
  const[ys,wn]=ws.split('-W');
  const y=parseInt(ys),w=parseInt(wn);
  const jan4=new Date(y,0,4);
  const sw1=new Date(jan4); sw1.setDate(jan4.getDate()-(jan4.getDay()+6)%7);
  const mon=new Date(sw1); mon.setDate(sw1.getDate()+(w-1)*7);
  return mon;
}
function addWeeks(ws,n){const m=weekMonday(ws);m.setDate(m.getDate()+n*7);return weekStr(m);}
function fmtDateShort(d){return`${d.getDate().toString().padStart(2,'0')}/${(d.getMonth()+1).toString().padStart(2,'0')}`;}
function fmtDateFull(iso){if(!iso)return'';const d=new Date(iso);return`${d.getDate().toString().padStart(2,'0')}/${(d.getMonth()+1).toString().padStart(2,'0')}/${d.getFullYear()}`;}
function fmtWeekLabel(ws){
  const mon=weekMonday(ws),sun=new Date(mon);sun.setDate(mon.getDate()+6);
  const wn=ws.split('W')[1];
  return`S${wn} · ${fmtDateShort(mon)}–${fmtDateShort(sun)}`;
}
function fmtWeekLong(ws){
  const mon=weekMonday(ws),sun=new Date(mon);sun.setDate(mon.getDate()+6);
  const wn=ws.split('W')[1]; const yr=ws.split('-W')[0];
  const mois=['janv.','févr.','mars','avr.','mai','juin','juil.','août','sept.','oct.','nov.','déc.'];
  return`Semaine ${wn} — ${mon.getDate()} ${mois[mon.getMonth()]} au ${sun.getDate()} ${mois[sun.getMonth()]} ${yr}`;
}
function getWeeksToShow(){
  // For operators in read-only view, use opViewRange and opOffset
  const isOperator = !S.isEditor && !S.isReadOnlyAdmin && S.user;
  const range = isOperator ? S.opViewRange : S.viewRange;
  const offset = isOperator ? S.opOffset : S.baseOffset;
  const base=addWeeks(weekStr(new Date()),offset);
  return Array.from({length:range},(_,i)=>addWeeks(base,i));
}
function isCurrentWeek(ws){return ws===weekStr(new Date());}

// ── Helpers planning ───────────────────────────────────
function planningKey(a){
  let mc=a.machine_code;
  if(!mc&&a.machine_id){
    // fallback : retrouver le code depuis S.machines (cas où la JOIN n'a pas retourné le code)
    const m=S.machines.find(x=>x.id===a.machine_id||x.id===Number(a.machine_id));
    if(m)mc=m.code;
  }
  if(!mc){ mc=SPECIAL_POSTE_CODES[a.poste]||'NULL'; }
  return`${mc}|${a.creneau}|${a.poste}|${a.semaine}`;
}
function getAssignments(machineCode,creneau,poste,semaine){
  return S.planning.filter(a=>planningKey(a)===`${machineCode}|${creneau}|${poste}|${semaine}`);
}
function getMachineId(code){
  if(Object.values(SPECIAL_POSTE_CODES).includes(code))return null;
  const m=S.machines.find(x=>x.code===code);
  return m?(Number(m.id)||m.id):null;
}
function resolveRhMachineId(target,assignment){
  if(!target&&!assignment) return null;
  let id=target?.machineId??assignment?.machine_id??null;
  if(id!=null&&id!=='') return Number(id)||id;
  if(target?.machineCode) return getMachineId(target.machineCode);
  return null;
}
function userCongesThisWeek(userId,ws){
  const mon=weekMonday(ws); const sun=new Date(mon); sun.setDate(mon.getDate()+6);
  const monS=toLocalDateStr(mon); const sunS=toLocalDateStr(sun);
  return S.conges.filter(c=>c.user_id===userId&&c.statut!=='refuse'&&c.date_debut<=sunS&&c.date_fin>=monS);
}
// Retourne les noms abrégés des jours ouvrés couverts par les congés de la semaine ws
function getCongesJoursThisWeek(conges,ws){
  const JOURS=['Lun','Mar','Mer','Jeu','Ven'];
  const mon=weekMonday(ws);
  const fri=new Date(mon); fri.setDate(mon.getDate()+4);
  const days=new Set();
  conges.forEach(c=>{
    const deb=new Date(c.date_debut+'T00:00:00');
    const fin=new Date(c.date_fin+'T00:00:00');
    let cur=new Date(Math.max(deb.getTime(),mon.getTime()));
    const end=new Date(Math.min(fin.getTime(),fri.getTime()));
    while(cur<=end){
      const dow=cur.getDay(); // 1=Lun … 5=Ven
      if(dow>=1&&dow<=5) days.add(JOURS[dow-1]);
      cur.setDate(cur.getDate()+1);
    }
  });
  return JOURS.filter(j=>days.has(j));
}
function userAssignmentsThisWeek(userId,ws){
  return S.planning.filter(p=>p.user_id===userId&&p.semaine===ws);
}
function userBusyDaysMask(userId,ws){
  return userAssignmentsThisWeek(userId,ws).reduce((m,a)=>m|(a.jours!==undefined?a.jours:31),0);
}
function userAssignedInCell(userId,target){
  const key=`${target.machineCode}|${target.creneau}|${target.poste}|${target.semaine}`;
  return S.planning.some(p=>p.user_id===userId&&planningKey(p)===key);
}
function userFreeDaysMask(userId,ws){
  return JOURS_MASK_WEEK & ~userBusyDaysMask(userId,ws) & ~congeJoursBitmask(userId,ws);
}

// ── API ────────────────────────────────────────────────
const API='/api/rh';
async function api(path,opts={}){
  const r=await fetch(API+path,{credentials:'include',...opts});
  if(r.status===401){window.location.href='/';return null;}
  if(!r.ok){
    // Un détail structuré (conflit à confirmer) garde son message lisible,
    // et l'erreur porte le statut et le détail pour qui veut y répondre.
    const e=await r.json().catch(()=>({}));
    const msg=typeof e.detail==='string'?e.detail:((e.detail&&e.detail.message)||'Erreur '+r.status);
    const err=new Error(msg); err.status=r.status; err.detail=e.detail; throw err;
  }
  return r.json();
}

async function loadMachines(){
  try{
    const d=await api('/machines');
    if(d&&d.machines) S.machines=d.machines;
  }catch(e){
    try{
      const d=await fetch('/api/planning/machines',{credentials:'include'}).then(r=>r.json());
      if(Array.isArray(d)) S.machines=d;
      else if(d&&d.machines) S.machines=d.machines;
    }catch(_){}
  }
}

// Fériés saisis dans Planning RH (aucun congé) : ajoutés aux nationaux de window.PRH_FERIES.
async function prhChargerFeries(){
  try{
    const d=await api('/jours-feries');
    window.PRH_FERIES=Object.assign({},window.PRH_FERIES_NATIONAUX||{},(d&&d.feries)||{});
  }catch(e){}
}

async function loadData(){
  S.loading=true; render();
  try{
    await prhChargerFeries();
    const scope = (S.view==='rh') ? 'rh' : 'atelier';
    const weeks=getWeeksToShow();
    const from=weeks[0]; const to=weeks[weeks.length-1];
    if(scope==='rh'){
      // Vue RH : personnel + congés de tous les employés. Pas de planning postes ni de config machines.
      const [pers,conges]=await Promise.all([
        api('/personnel?scope=rh').catch(()=>({personnel:[]})),
        api('/conges?scope=rh').catch(()=>({conges:[]})),
      ]);
      S.personnel=pers?.personnel||[];
      S.planning=[];
      S.conges=conges?.conges||[];
      // Congés est la seule vue possible en RH → forcer le tab courant
      if(S.tab!=='conges' && S.tab!=='demandes' && S.tab!=='heures') S.tab='conges';
    } else {
      const [pers,plan,conges,mcfgs]=await Promise.all([
        api('/personnel').catch(()=>({personnel:[]})),
        api(`/planning?from_week=${from}&to_week=${to}`).catch(()=>({planning:[]})),
        api('/conges').catch(()=>({conges:[]})),
        api('/machine-configs').catch(()=>({configs:[]})),
      ]);
      S.personnel=pers?.personnel||[];
      S.planning=plan?.planning||[];
      S.conges=conges?.conges||[];
      S.machineConfigs=mcfgs?.configs||[];
      S.machineConfigsLoaded=true;
      // Horaires aménagés validés, publications et notes d'équipe.
      if(typeof prhChargerHoraires==='function') await prhChargerHoraires(from,to);
      if(typeof prhOutilsCharger==='function') await prhOutilsCharger(from,to);
      // v2.2.59 : charger les créneaux de maintenance de l'user courant si opérateur
      const _isOp = S.user && !S.isEditor && !S.isReadOnlyAdmin;
      if(_isOp){
        try {
          const md = await api(`/my-maintenance?from_week=${from}&to_week=${to}`);
          S.myMaintenance = md?.events || [];
        } catch(_) { S.myMaintenance = []; }
      } else {
        S.myMaintenance = [];
      }
    }
  }catch(e){toast('Erreur chargement : '+e.message,'error');}
  S.loading=false; render();
}

async function loadSoldes(){
  try{
    const scope = (S.view==='rh') ? 'rh' : 'atelier';
    const d=await api(`/soldes?annee=${S.annee}&scope=${scope}`);
    if(d)S.soldes=d.soldes||[];
  } catch(e){toast('Erreur soldes : '+e.message,'error');}
  render();
}

async function addAssignment(target, force=false){
  const p=target.person;
  const payload={
    user_id:p.id, semaine:target.semaine,
    machine_id:target.machineId, poste:target.poste, creneau:target.creneau,
    force:!!force
  };
  if(target.jours!==undefined) payload.jours=target.jours;

  async function doPost(pld){
    return fetch(API+'/planning',{
      credentials:'include', method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify(pld)
    });
  }

  let resp;
  try{ resp=await doPost(payload); }
  catch(e){ toast('Erreur réseau : '+e.message,'error'); S.modal=null; render(); return; }

  if(resp.status===409){
    let err={};
    try{ err=await resp.json(); }catch(_){}

    if(err.can_force){
      const isAssign=err.conflict_type==='assignment';
      const days=isAssign
        ? (Array.isArray(err.busy_days)&&err.busy_days.length?err.busy_days.join(', '):'?')
        : (Array.isArray(err.conge_days)&&err.conge_days.length?err.conge_days.join(', '):'?');
      const msg=isAssign
        ? `${p.nom} est déjà affecté(e) le(s) ${days} cette semaine.\n\nAffecter pour les autres jours ?`
        : `${p.nom} est absent(e) le(s) ${days} (${err.conge_type||'congé'}).\n\nAffecter quand même pour les autres jours ?`;
      const ok=confirm(msg);
      if(ok){
        const extra={...payload, force:true};
        if(isAssign) extra.jours=userFreeDaysMask(p.id,target.semaine);
        let resp2;
        try{ resp2=await doPost(extra); }
        catch(e){ toast('Erreur réseau : '+e.message,'error'); S.modal=null; render(); return; }
        if(resp2.ok){
          const d=await resp2.json().catch(()=>null);
          if(d){
            S.planning.push(d);
            toast(p.nom+(isAssign?' affecté (jours libres)':' affecté (congé partiel)'),'success');
            const mid=resolveRhMachineId(target,d);
            const alerted=await alertSamediProdIfNeeded(mid,target.semaine,d.jours!==undefined?d.jours:31,0,()=>{S.modal=null;render();});
            if(!alerted){S.modal=null;render();}
          } else { S.modal=null; render(); }
          return;
        }
        const e2=await resp2.json().catch(()=>({}));
        toast(typeof e2.detail==='string'?e2.detail:'Erreur affectation','error');
        S.modal=null; render(); return;
      }
      // Annulé → garder la modale ouverte, rafraîchir la liste
      renderPersonList(); return;
    }

    // Blocage dur (semaine entière ou déjà affecté)
    const msg=typeof err.detail==='string'?err.detail:'Conflit planning';
    toast(msg,'error');
    S.modal=null; render(); return;
  }

  if(!resp.ok){
    const e=await resp.json().catch(()=>({}));
    toast(typeof e.detail==='string'?e.detail:'Erreur '+resp.status,'error');
    S.modal=null; render(); return;
  }

  const d=await resp.json().catch(()=>null);
  if(d){
    S.planning.push(d);
    toast(p.nom+' affecté','success');
    const mid=resolveRhMachineId(target,d);
    const alerted=await alertSamediProdIfNeeded(mid,target.semaine,d.jours!==undefined?d.jours:31,0,()=>{S.modal=null;render();});
    if(!alerted){S.modal=null;render();}
    return;
  }
  S.modal=null; render();
}

async function removeAssignment(id){
  try{
    await api('/planning/'+id,{method:'DELETE'});
    S.planning=S.planning.filter(p=>p.id!==id);
    toast('Affectation supprimée','success');
  }catch(e){toast(e.message,'error');}
  render();
}

async function duplicateAssignmentsToNextWeek(semaine, machineCode, poste, creneau, machineId){
  const nextWeek = addWeeks(semaine, 1);
  const assignments = getAssignments(machineCode, creneau, poste, semaine);
  if(!assignments.length){
    toast('Aucune affectation à dupliquer','warn');
    return;
  }
  // Pour Cohésio, alterner matin/aprem
  let targetCreneau = creneau;
  if(machineCode === 'C1' || machineCode === 'C2'){
    targetCreneau = creneau === 'matin' ? 'aprem' : 'matin';
  }
  let count = 0;
  for(const a of assignments){
    try{
      const d = await api('/planning',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({
          user_id:a.user_id,semaine:nextWeek,
          machine_id:machineId,poste:poste,creneau:targetCreneau,
          jours:a.jours!==undefined?a.jours:31
        })
      });
      if(d){S.planning.push(d);count++;}
    }catch(e){toast('Erreur pour '+a.user_nom+': '+e.message,'error');}
  }
  if(count>0) toast(count+' affectation(s) copiée(s) vers '+nextWeek,'success');
  render();
}

async function duplicateAllAssignmentsToNextWeek(semaine, machineCode, machineId){
  const nextWeek = addWeeks(semaine, 1);
  const weekAssignments = S.planning.filter(a => a.semaine === semaine && (a.machine_code === machineCode || isSpecialRowAssignment(a, machineCode)));
  if(!weekAssignments.length){
    toast('Aucune affectation à dupliquer','warn');
    return;
  }
  let count = 0;
  for(const a of weekAssignments){
    // Pour Cohésio, alterner matin/aprem
    let targetCreneau = a.creneau;
    if(machineCode === 'C1' || machineCode === 'C2'){
      targetCreneau = a.creneau === 'matin' ? 'aprem' : 'matin';
    }
    try{
      const d = await api('/planning',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({
          user_id:a.user_id,semaine:nextWeek,
          machine_id:machineId,poste:a.poste,creneau:targetCreneau,
          jours:a.jours!==undefined?a.jours:31
        })
      });
      if(d){S.planning.push(d);count++;}
    }catch(e){toast('Erreur pour '+a.user_nom+': '+e.message,'error');}
  }
  if(count>0) toast(count+' affectation(s) copiée(s) vers '+nextWeek,'success');
  render();
}

async function deleteRowAssignments(semaine, machineCode, creneau){
  const rowAssignments = S.planning.filter(a => a.semaine === semaine && (a.machine_code === machineCode || isSpecialRowAssignment(a, machineCode)) && a.creneau === creneau);
  if(!rowAssignments.length){
    toast('Aucune affectation à supprimer','warn');
    return;
  }
  let count = 0;
  for(const a of rowAssignments){
    try{
      await api('/planning/'+a.id,{method:'DELETE'});
      S.planning = S.planning.filter(p => p.id !== a.id);
      count++;
    }catch(e){toast('Erreur pour '+a.user_nom+': '+e.message,'error');}
  }
  if(count>0) toast(count+' affectation(s) supprimée(s)','success');
  render();
}

async function submitConge(force){
  const f=S.congeForm;
  if(!f.user_id||!f.date_debut||!f.date_fin){toast('Employé, date de début et date de fin obligatoires.','error');return;}
  if(f.nb_manuel&&!(parseFloat(f.nb_jours)>0)){toast('Nombre de jours invalide — valeur supérieure à 0.','error');return;}
  const corps=prhCongeCorps();
  if(force===true) corps.force=true;
  try{
    if(S.editConge){
      await api('/conges/'+S.editConge.id,{
        method:'PUT',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(corps)
      });
      toast('Congé mis à jour','success');
    }else{
      const d=await api('/conges',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(corps)
      });
      if(d)S.conges.unshift(d);
      toast('Congé ajouté','success');
    }
    S.modal=null; S.editConge=null;
    S.congeForm=prhCongeFormVide();
    await loadData();
    await loadSoldes();
  }catch(e){
    if(e.status===409&&e.detail&&e.detail.conflict_type==='planning'&&force!==true){
      if(confirm(e.message)) return submitConge(true);
      return;
    }
    toast(e.message,'error');
  }
  render();
}

async function deleteConge(id){
  if(!confirm('Supprimer ce congé ?'))return;
  try{
    await api('/conges/'+id,{method:'DELETE'});
    S.conges=S.conges.filter(c=>c.id!==id);
    toast('Congé supprimé','success');
    loadSoldes();
  }catch(e){toast(e.message,'error');}
  render();
}

async function submitSolde(){
  const f=S.soldeForm;
  if(!f.user_id){toast('Sélectionnez un employé','error');return;}
  try{
    await api('/soldes',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({...f,annee:S.annee})});
    toast('Solde mis à jour','success');
    S.modal=null; S.editSolde=null;
    await loadSoldes();
  }catch(e){toast(e.message,'error');}
  render();
}

// ── Fonctions utilisateur ──────────────────────────────
async function loadMe(){
  try{const d=await fetch('/api/auth/me',{credentials:'include'}).then(r=>r.json());
  if(d&&d.role){
    S.user=d;
    if(window.MySifaTheme)MySifaTheme.mergeFromUser(d);
    // Profil du pied commun + libellé du thème (le mode vient d'être relu en base).
    if(window.MySifaSidebar){MySifaSidebar.setUser(d);MySifaSidebar.refreshTheme();}
    window.__MYSIFA_UID__=d.id;
    window.__MYSIFA_NOM__=d.nom||'';
    window.__MYSIFA_ROLE__=d.role||'';
    window.__MYSIFA_USER__={nom:d.nom||'',role:d.role||''};
    if(window._CW&&typeof window._CW.ensureReady==='function')await window._CW.ensureReady();
    else if(window._CW&&typeof window._CW.syncUser==='function')window._CW.syncUser();
    if(window.MySifaDock&&typeof window.MySifaDock.bootPageWidgets==='function'){
      window.MySifaDock.bootPageWidgets();
    }else if(typeof initAiChatWidget==='function'){
      initAiChatWidget();
      if(window.MySifaDock&&typeof window.MySifaDock.layout==='function')window.MySifaDock.layout();
    }
    const hasPlanningRHOverride = d.access_overrides && d.access_overrides.planning_rh === true;
    const email = String(d.email||'').trim().toLowerCase();
    const role = d.role || '';

    // — Rôles atelier (vue historique) —
    const ATELIER_VIEW_ROLES = ['direction','fabrication','logistique','expedition','superadmin',
                                 'administration','administration_ventes','administration_technique'];
    const ATELIER_EDIT_ROLES = ['direction','superadmin'];
    const isMlesaffre = (email==='mlesaffre@sifa.pro');
    S.hasAtelier = ATELIER_VIEW_ROLES.includes(role) || hasPlanningRHOverride || isMlesaffre;
    S.canEditAtelier = ATELIER_EDIT_ROLES.includes(role) || hasPlanningRHOverride || isMlesaffre;

    // — Rôles vue RH (nouvelle) : gestion des congés de tous les employés —
    const HR_VIEW_ROLES = ['comptabilite','direction','superadmin'];
    const HR_EDIT_ROLES = ['comptabilite','direction','superadmin'];
    S.hasRH = HR_VIEW_ROLES.includes(role);
    S.canEditRH = HR_EDIT_ROLES.includes(role);

    // Vue par défaut : atelier si dispo, sinon RH (comptabilité tombera d'office ici).
    // On respecte un choix mémorisé si l'utilisateur a les deux accès.
    let stored=null; try{ stored=localStorage.getItem('mysifa.planning_rh.view'); }catch(_){}
    // Ouverture depuis un indicateur d'accueil : la vue capturée l'emporte.
    try{
      const scope=new URLSearchParams(location.search||'').get('bloc_scope');
      if(scope==='rh' || scope==='atelier'){
        stored=scope;
        window.__mysifaFiltresLus=true;
        if(window.MySifaBlocs&&window.MySifaBlocs.retirerFiltres&&!window.MySifaBlocs.embarque)window.MySifaBlocs.retirerFiltres();
      }
    }catch(_){}
    if(S.hasAtelier && S.hasRH){
      S.view = (stored==='rh' || stored==='atelier') ? stored : 'atelier';
    } else if(S.hasAtelier){
      S.view = 'atelier';
    } else if(S.hasRH){
      S.view = 'rh';
    } else {
      S.view = 'atelier';
    }
    _applyViewPermissions();
  }}
  catch(e){}
}

// Bascule S.isEditor / S.isReadOnlyAdmin selon la vue courante.
// Les composants de rendu existants lisent S.isEditor — on l'aligne à chaque bascule.
function _applyViewPermissions(){
  const role = (S.user&&S.user.role)||'';
  if(S.view==='rh'){
    S.isEditor = S.canEditRH;
    S.isReadOnlyAdmin = S.hasRH && !S.canEditRH;
    if(S.tab==='planning') S.tab='conges';
  } else {
    if(S.tab==='heures') S.tab='planning';
    S.isEditor = S.canEditAtelier;
    const isAdminRole = ['administration','administration_ventes','administration_technique','comptabilite'].includes(role);
    S.isReadOnlyAdmin = isAdminRole && S.hasAtelier && !S.canEditAtelier;
  }
}

// Bascule la vue Atelier ↔ RH et recharge les données de la vue cible.
async function switchView(target){
  if(target!==S.view && (target==='atelier'||target==='rh')){
    if(target==='atelier' && !S.hasAtelier) return;
    if(target==='rh' && !S.hasRH) return;
    S.view=target;
    try{ localStorage.setItem('mysifa.planning_rh.view', target); }catch(_){}
    _applyViewPermissions();
    render();
    await loadData();
    if(S.tab==='conges') await loadSoldes();
  }
}

// ── Rendu principal ────────────────────────────────────
function rhDesktopRangeOpts(){
  return window.innerWidth>900?[1,2,4]:[1,2];
}
function rhClampViewRange(){
  const opts=rhDesktopRangeOpts();
  if(!opts.includes(S.viewRange)) S.viewRange=opts[opts.length-1];
  if(!opts.includes(S.opViewRange)) S.opViewRange=opts[opts.length-1];
}
function rhSyncMobileLayout(){
  const mob=window.innerWidth<=900;
  document.body.classList.toggle('has-topbar',mob);
  const isOp=S.user&&!S.isEditor&&!S.isReadOnlyAdmin;
  document.body.classList.toggle('rh-view-operator',mob&&!!isOp);
  rhClampViewRange();
}
function render(){
  rhSyncMobileLayout();
  renderSidebar();
  renderMobileTopbar();
  renderHeader();
  renderContent();
}
function rhMobileRangeLabel(){
  if(S.user&&!S.isEditor&&!S.isReadOnlyAdmin){
    const base=addWeeks(weekStr(new Date()),S.opOffset);
    const weeks=Array.from({length:S.opViewRange},(_,i)=>addWeeks(base,i));
    return weeks.length===1?fmtWeekLong(weeks[0]):`${fmtWeekLabel(weeks[0])} → ${fmtWeekLabel(weeks[weeks.length-1])}`;
  }
  const weeks=getWeeksToShow();
  return weeks.length===1?fmtWeekLong(weeks[0]):`${fmtWeekLabel(weeks[0])} → ${fmtWeekLabel(weeks[weeks.length-1])}`;
}

function rhMobileToolbarHtml(){
  if(window.innerWidth>900)return '';
  const isOp=S.user&&!S.isEditor&&!S.isReadOnlyAdmin;
  const isEditor=S.isEditor||S.isReadOnlyAdmin;
  const rangeLbl=rhMobileRangeLabel();
  const parts=[];

  if(S.tab==='demandes'||S.tab==='equite'||S.tab==='heures') return '';
  if(isOp){
    parts.push(`<div class="rh-wk-nav">
      <button type="button" onclick="S.opOffset-=S.opViewRange;loadData();" title="Précédent" aria-label="Précédent">${icon('chevron_left',14)}</button>
      ${S.opOffset!==0?`<button type="button" class="rh-wk-today" onclick="S.opOffset=0;loadData();">Aujourd'hui</button>`:''}
      <button type="button" onclick="S.opOffset+=S.opViewRange;loadData();" title="Suivant" aria-label="Suivant">${icon('chevron_right',14)}</button>
    </div>`);
    parts.push(`<span class="rh-mobile-range-lbl">${rangeLbl}</span>`);
    parts.push(`<div class="rh-range-tabs">${rhDesktopRangeOpts().map(n=>`<button type="button" class="rh-range-tab${S.opViewRange===n?' active':''}" onclick="S.opViewRange=${n};loadData();">${n} sem.</button>`).join('')}</div>`);
    return `<div class="rh-mobile-toolbar">${parts.join('')}</div>`;
  }

  if(!isEditor)return '';

  if(S.tab==='planning'){
    parts.push(`<div class="rh-wk-nav">
      <button type="button" onclick="navWeeks(-S.viewRange)" title="Période précédente" aria-label="Précédent">${icon('chevron_left',14)}</button>
      <button type="button" class="rh-wk-today" onclick="navWeeks(0)">Aujourd'hui</button>
      <button type="button" onclick="navWeeks(S.viewRange)" title="Période suivante" aria-label="Suivant">${icon('chevron_right',14)}</button>
    </div>`);
    parts.push(`<span class="rh-mobile-range-lbl">${rangeLbl}</span>`);
    parts.push(`<div class="rh-range-tabs">${rhDesktopRangeOpts().map(n=>`<button type="button" class="rh-range-tab${S.viewRange===n?' active':''}" onclick="setRange(${n})">${n} sem.</button>`).join('')}</div>`);
    parts.push(`<button type="button" class="rh-icon-btn rh-icon-btn--icon-only" onclick="printPlanning()" title="Imprimer le planning" aria-label="Imprimer">${icon('printer',14)}<span class="rh-icon-btn-label"> Imprimer</span></button>`);
  } else if(S.tab==='conges'){
    parts.push(`<select class="rh-annee-sel" onchange="changeAnnee(this.value)" aria-label="Année">
      ${[S.annee-1,S.annee,S.annee+1].map(y=>`<option value="${y}"${y===S.annee?' selected':''}>${y}</option>`).join('')}
    </select>`);
    parts.push(`<button type="button" class="rh-icon-btn rh-icon-btn--icon-only" onclick="printConges()" title="Imprimer" aria-label="Imprimer">${icon('printer',14)}<span class="rh-icon-btn-label"> Imprimer</span></button>`);
  }
  return parts.length?`<div class="rh-mobile-toolbar">${parts.join('')}</div>`:'';
}

function renderMobileTopbar(){
  const bar=document.getElementById('rh-mobile-topbar');
  if(!bar)return;
  const isOp=S.user&&!S.isEditor&&!S.isReadOnlyAdmin;
  const sub=S.tab==='heures'?'RH · Heures':S.tab==='demandes'?'Demandes':S.tab==='equite'?'Équité':(isOp?'Ma semaine':(S.view==='rh'?'RH · Congés & soldes':(S.tab==='conges'?'Congés':'Planning')));
  const toolbar=window.innerWidth<=900?rhMobileToolbarHtml():'';
  bar.innerHTML=`
    <div class="rh-mobile-topbar-row">
      <button type="button" class="mobile-menu-btn" onclick="toggleSidebar()" aria-label="Menu">${icon('menu',20)}</button>
      <div>
        <div class="mobile-topbar-title">Planning RH</div>
        <div class="mobile-topbar-sub">${sub}</div>
      </div>
      <button type="button" class="mobile-home-btn" onclick="window.location.href='/'" aria-label="Accueil">${icon('home',20)}</button>
    </div>
    ${toolbar}
  `;
}

// v2.2.59 : escape HTML helper
function escHtml(s){
  if(s == null) return '';
  return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function icon(name,sz=14){
  const icons={
    calendar:'<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>',
    clock:'<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15.5 14"/>',
    umbrella:'<path d="M12 2a10 10 0 0 1 10 10H2A10 10 0 0 1 12 2z"/><line x1="12" y1="12" x2="12" y2="19"/>',
    users:'<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    sun:'<circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>',
    moon:'<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    home:'<path d="M3 10.5L12 3l9 7.5"/><path d="M5 10v11h14V10"/><path d="M10 21v-6h4v6"/>',
    plus:'<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    printer:'<polyline points="6 9 6 2 18 2 18 9"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
    edit:'<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    trash:'<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4h6v2"/>',
    chevron_left:'<polyline points="15 18 9 12 15 6"/>',
    chevron_right:'<polyline points="9 18 15 12 9 6"/>',
    menu:'<line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="18" x2="21" y2="18"/>',
    'log-out':'<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>',
    x:'<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    check:'<polyline points="20 6 9 17 4 12"/>',
    mail:'<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    alert:'<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    wrench:'<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    settings:'<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
  };
  return`<svg width="${sz}" height="${sz}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${icons[name]||''}</svg>`;
}

// ── Sidebar ────────────────────────────────────────────
function renderSidebar(){
  const nav=document.getElementById('rh-sb-nav');
  if(!nav)return;
  const isOp=S.user&&!S.isEditor;

  const showBoth = S.hasAtelier && S.hasRH;
  const viewToggle = showBoth ? `
    <div class="rh-view-toggle" role="group" aria-label="Basculer entre les vues">
      <button type="button" class="rh-view-toggle-btn${S.view==='atelier'?' active':''}" onclick="switchView('atelier')">
        ${icon('calendar',12)} Atelier
      </button>
      <button type="button" class="rh-view-toggle-btn${S.view==='rh'?' active':''}" onclick="switchView('rh')">
        ${icon('users',12)} RH
      </button>
    </div>
  ` : '';

  // Vue Atelier : Planning + Congés (comportement historique)
  // Vue RH     : Congés uniquement (soldes intégrés dans la même page)
  const seul = (typeof prhDemandesSeules==='function') && prhDemandesSeules();
  const showPlanningTab = (S.view==='atelier') && !seul;
  const showCongesTab = !seul && ((S.view==='rh') || S.isEditor || S.isReadOnlyAdmin);
  const nbDm = (S.dm && S.dm.nbAttente) || 0;

  nav.innerHTML=`
    ${viewToggle}
    ${showPlanningTab?`<button class="rh-nav-btn nav-btn${S.tab==='planning'?' active':''}" onclick="setTab('planning')">
      ${icon('calendar',14)} Planning
    </button>`:''}
    ${showCongesTab?`<button class="rh-nav-btn nav-btn${S.tab==='conges'?' active':''}" onclick="setTab('conges')">
      ${icon('umbrella',14)} Congés${S.view==='rh'?' & soldes':''}
    </button>`:''}
    ${S.view==='rh'?`<button class="rh-nav-btn nav-btn${S.tab==='heures'?' active':''}" onclick="setTab('heures')">
      ${icon('clock',14)} Heures
    </button>`:''}
    ${(S.view==='atelier'&&(S.isEditor||S.isReadOnlyAdmin))?`<button class="rh-nav-btn nav-btn${S.tab==='equite'?' active':''}" onclick="setTab('equite')">
      ${icon('users',14)} Équité
    </button>`:''}
    <button class="rh-nav-btn nav-btn${S.tab==='demandes'?' active':''}" onclick="setTab('demandes')">
      ${icon('mail',14)} Demandes${nbDm?`<span class="rh-nav-count">${nbDm}</span>`:''}
    </button>
  `;

}

// ── Header ────────────────────────────────────────────
function renderHeader(){
  const hdr=document.getElementById('rh-hdr');
  if(!hdr)return;
  const isEditor=S.isEditor || S.isReadOnlyAdmin;

  if(window.innerWidth<=900){
    hdr.innerHTML='';
    return;
  }

  if(S.tab==='demandes'){
    hdr.innerHTML='<div class="rh-hdr-title">Planning <span>RH</span> · Demandes</div>'
      +(S.isEditor||S.isReadOnlyAdmin?`<div class="rh-hdr-right"><select class="rh-annee-sel" onchange="changeAnnee(this.value)">${[S.annee-1,S.annee,S.annee+1].map(y=>`<option value="${y}"${y===S.annee?' selected':''}>${y}</option>`).join('')}</select></div>`:'');
    return;
  }
  if(S.tab==='heures'){
    hdr.innerHTML='<div class="rh-hdr-title"><span>RH</span> · Heures</div>';
    return;
  }
  if(!isEditor){
    hdr.innerHTML='<div class="rh-hdr-title">Planning RH · <span>Ma semaine</span></div>';
    return;
  }

  const weeks=getWeeksToShow();
  const rangeLabel=weeks.length===1?fmtWeekLong(weeks[0]):`${fmtWeekLabel(weeks[0])} → ${fmtWeekLabel(weeks[weeks.length-1])}`;
  const titleSuffix = (S.view==='rh') ? '<span>RH</span> · Congés & soldes' : 'Planning <span>RH</span>';

  const isRHView = (S.view==='rh');
  hdr.innerHTML=`
    <div class="rh-hdr-title" style="display:flex;align-items:center;gap:10px">${titleSuffix}${(window.MySifaGuides?MySifaGuides.bookBtn((S.user&&!S.isEditor&&!S.isReadOnlyAdmin)?'planningrh-operator':'planningrh-overview'):'')}</div>
    <div class="rh-hdr-right">
      ${!isRHView&&S.tab!=='equite'?`<div class="rh-hdr-nav-row">
        <div class="rh-wk-nav">
          <button type="button" onclick="navWeeks(-S.viewRange)" title="Période précédente">${icon('chevron_left',14)}</button>
          <button type="button" class="rh-wk-today" onclick="navWeeks(0)">Aujourd'hui</button>
          <button type="button" onclick="navWeeks(S.viewRange)" title="Période suivante">${icon('chevron_right',14)}</button>
        </div>
        ${S.tab==='planning'?`
          <button type="button" class="rh-icon-btn" onclick="printPlanning()" title="Imprimer le planning">
            ${icon('printer',13)} Imprimer
          </button>
          <button type="button" class="rh-icon-btn rh-icon-btn--icon-only" onclick="openMachineConfigModal()" title="Configurer les équipes par machine" aria-label="Réglages équipes">
            ${icon('settings',14)}<span class="rh-icon-btn-label"> Réglages</span>
          </button>
          ${typeof prhOutilsBoutonsEntete==='function'?prhOutilsBoutonsEntete():''}
        `:''}
      </div>
      <span class="rh-hdr-range">${rangeLabel}</span>
      <div class="rh-range-tabs">
        ${rhDesktopRangeOpts().map(n=>`<button type="button" class="rh-range-tab${S.viewRange===n?' active':''}" onclick="setRange(${n})">${n} sem.</button>`).join('')}
      </div>`:''}
      ${S.tab==='conges'||S.tab==='equite'?`
        <select class="rh-annee-sel" onchange="changeAnnee(this.value)">
          ${[S.annee-1,S.annee,S.annee+1].map(y=>`<option value="${y}"${y===S.annee?' selected':''}>${y}</option>`).join('')}
        </select>
        ${S.tab==='conges'?`<button type="button" class="rh-icon-btn" onclick="printConges()">
          ${icon('printer',13)} Imprimer
        </button>`:''}
      `:''}
    </div>
  `;
}

// ── Content ────────────────────────────────────────────
function renderContent(){
  const c=document.getElementById('rh-content');
  if(!c)return;
  if(S.loading){c.innerHTML=`<div class="rh-loading"><div class="rh-spinner"></div> Chargement…</div>`;renderModals();return;}
  if(S.tab==='demandes'){c.innerHTML='';c.appendChild(buildDemandesTab());renderModals();return;}
  if(S.tab==='heures'&&S.view==='rh'){
    // Le tableau est reconstruit à chaque action : garder la position de lecture.
    const y=c.scrollTop, yw=window.scrollY;
    c.innerHTML='';c.appendChild(buildHeuresTab());c.scrollTop=y;window.scrollTo(0,yw);
    renderModals();return;
  }
  if(!S.isEditor && !S.isReadOnlyAdmin){
    c.innerHTML='';
    // Ordinateur : vue employé en cartes (planning_rh_outils.js) ; téléphone : vue historique.
    if(window.innerWidth>900&&typeof prhVueEmployeBureau==='function'){c.appendChild(prhVueEmployeBureau());}
    else{
      const opW=Array.from({length:S.opViewRange},(_,i)=>addWeeks(addWeeks(weekStr(new Date()),S.opOffset),i));
      const bn=(typeof prhBandeauNotes==='function')?prhBandeauNotes(opW):null;
      if(bn)c.appendChild(bn);
      c.appendChild(buildOperatorView());
    }
    renderModals();return;
  }
  if(S.tab==='equite'&&S.view==='atelier'){c.innerHTML='';c.appendChild(buildEquiteTab());renderModals();return;}
  // Vue RH : pas de planning postes -> forcer conges
  if(S.view==='rh' && S.tab==='planning') S.tab='conges';
  if(S.tab==='planning'){
    c.innerHTML='';
    const bn=(typeof prhBandeauNotes==='function')?prhBandeauNotes(getWeeksToShow()):null;
    if(bn)c.appendChild(bn);
    c.appendChild(buildPlanningGrid());
  }
  else if(S.tab==='conges'){c.innerHTML='';c.appendChild(buildCongesTab());}
  renderModals();
}

// ── Grille planning (configurateur) ───────────────────
// Nouvelle disposition : colonnes = postes, lignes = semaine × créneau
function buildPlanningGrid(){
  const weeks=getWeeksToShow();
  const outer=document.createElement('div');

  const ph=document.createElement('div');
  ph.className='print-header';
  ph.textContent='Planning du personnel — '+fmtWeekLabel(weeks[0])+(weeks.length>1?' au '+fmtWeekLabel(weeks[weeks.length-1]):'');
  outer.appendChild(ph);

  const gw=document.createElement('div');
  gw.className='rh-grid-wrap';

  GRID_DEF.forEach(mdef=>{
    const effCreneaux = getEffectiveCreneaux(mdef);
    // Postes uniques (union de tous les creneaux de cette machine)
    const allPostes=[];
    effCreneaux.forEach(cr=>{
      cr.postes.forEach(p=>{if(!allPostes.includes(p))allPostes.push(p);});
    });

    const block=document.createElement('div');
    block.className='rh-machine-block';

    // En-tête machine
    const mhdr=document.createElement('div');
    mhdr.className='rh-machine-section-hdr';
    mhdr.innerHTML=`<span class="rh-machine-dot" style="background:${mdef.color}"></span>${mdef.label}`;
    block.appendChild(mhdr);

    const table=document.createElement('table');
    table.className='rh-grid';

    // Thead : Semaine/Créneau | Poste1 | Poste2 | ...
    const thead=document.createElement('thead');
    const headRow=document.createElement('tr');
    const thLabel=document.createElement('th');
    thLabel.className='rh-poste-col';
    thLabel.textContent='Semaine / Créneau';
    headRow.appendChild(thLabel);
    allPostes.forEach(poste=>{
      const th=document.createElement('th');
      th.className='rh-week-col';
      th.textContent=POSTE_LABELS[poste]||poste;
      headRow.appendChild(th);
    });
    thead.appendChild(headRow);
    table.appendChild(thead);

    const tbody=document.createElement('tbody');

    // Une ligne par (semaine × créneau)
    weeks.forEach((ws, idx)=>{
      const isCur=isCurrentWeek(ws);
      const wn=ws.split('W')[1];
      const mon=weekMonday(ws),sun=new Date(mon);sun.setDate(mon.getDate()+6);

      effCreneaux.forEach(cr=>{
        const row=document.createElement('tr');
        row.className='rh-poste-row'+(isCur?' rh-cur-week-row':'');

        // Label de ligne
        const lbl=document.createElement('td');
        lbl.className='rh-poste-label';
        // Inner wrapper for flex layout
        const lblInner=document.createElement('div');
        lblInner.className='rh-poste-label-inner';
        if(S.detailMode){
          const hrsStr=cr.hours
            ?`<div style="font-size:9px;color:var(--muted);font-weight:400;margin-top:1px">Lun-Jeu ${cr.hours}${cr.hours_fri?' · Ven '+cr.hours_fri:''}</div>`
            :'';
          lblInner.innerHTML=`<div class="rh-label-content"><div class="${isCur?'rh-week-cur':''}"><strong>S${wn}</strong> <span style="font-weight:400;font-size:10px">${fmtDateShort(mon)}–${fmtDateShort(sun)}</span></div><div style="font-size:11px;color:var(--muted)">${cr.label}</div>${hrsStr}</div>`;
        }else{
          lblInner.innerHTML=`<div class="rh-label-content"><div class="${isCur?'rh-week-cur':''}"><strong>S${wn}</strong></div><div style="font-size:11px;color:var(--muted)">${cr.label}</div></div>`;
        }
        // Boutons d'action dans la première colonne
        if(S.isEditor){
          const btns=document.createElement('div');
          btns.className='rh-row-btns';
          // Vérifier s'il y a des affectations dans cette ligne (tous postes)
          let hasAssignments=false;
          allPostes.forEach(poste=>{
            const ass=getAssignments(mdef.code,cr.key,poste,ws);
            if(ass.length>0)hasAssignments=true;
          });
          // Bouton de suppression (seulement s'il y a des affectations)
          if(hasAssignments){
            const delBtn=document.createElement('button');
            delBtn.className='rh-row-del-btn';
            delBtn.title='Supprimer toutes les affectations';
            delBtn.innerHTML='×';
            delBtn.onclick=()=>deleteRowAssignments(ws,mdef.code,cr.key);
            btns.appendChild(delBtn);
          }
          // Bouton de duplication (sauf dernière semaine)
          if(idx < weeks.length - 1){
            const dupBtn=document.createElement('button');
            dupBtn.className='rh-row-dup-btn';
            dupBtn.title='Copier vers semaine suivante';
            dupBtn.innerHTML='↓';
            dupBtn.onclick=()=>duplicateAllAssignmentsToNextWeek(ws,mdef.code,getMachineId(mdef.code));
            btns.appendChild(dupBtn);
          }
          if(btns.children.length>0)lblInner.appendChild(btns);
        }
        lbl.appendChild(lblInner);
        row.appendChild(lbl);

        // Cellule par poste
        allPostes.forEach(poste=>{
          const td=document.createElement('td');
          if(!cr.postes.includes(poste)){
            // Poste absent de ce créneau : cellule grisée
            td.style.cssText='background:var(--bg);opacity:.2';
            row.appendChild(td);
            return;
          }
          const cell=document.createElement('div');
          cell.className='rh-cell';

          const assignments=getAssignments(mdef.code,cr.key,poste,ws);
          assignments.forEach(a=>{
            // Jours travaillés : affectation moins congés (joursAffiches)
            const joursVal=joursAffiches(a,ws);
            const hasPartialJours=((joursVal&JOURS_MASK_WEEK)<JOURS_FULL_WEEK)||!!(joursVal&JOURS_BIT_SAMEDI);

            const chip=document.createElement('span');
            chip.className='rh-chip'+chipClassForJours(joursVal);

            // Contenu interne : nom + jours travaillés si partiel
            const inner=document.createElement('span');
            inner.className='rh-chip-inner';
            const nameSpan=document.createElement('span');
            nameSpan.className='rh-chip-name';
            nameSpan.textContent=a.user_nom;
            inner.appendChild(nameSpan);
            if(hasPartialJours){
              const badge=document.createElement('span');
              badge.className='rh-conge-inline-badge';
              badge.textContent=joursToList(joursVal).join(', ')||'Absent';
              inner.appendChild(badge);
            }
            const hzBadge=(typeof prhBadgeHoraire==='function')?prhBadgeHoraire(a.user_id,ws):null;
            if(hzBadge) inner.appendChild(hzBadge);
            chip.appendChild(inner);

            if(S.isEditor){
              const delBtn=document.createElement('button');
              delBtn.className='rh-chip-del';
              delBtn.title='Retirer '+a.user_nom;
              delBtn.innerHTML='×';
              delBtn.onclick=(e)=>{e.stopPropagation();removeAssignment(a.id);};
              chip.appendChild(delBtn);
            }
            cell.appendChild(chip);
          });

          // Icône œil — sur chaque espace d'affectation (éditeur)
          if(S.isEditor){
            const eyeBtn=document.createElement('button');
            eyeBtn.className='rh-dd-eye-btn';
            eyeBtn.title=assignments.length
              ?'Répartition par jour'
              :'Répartition par jour — ajoutez une personne avec +';
            eyeBtn.innerHTML=`<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>`;
            const cellTarget={
              semaine:ws,machineCode:mdef.code,poste,creneau:cr.key,
              machineId:getMachineId(mdef.code)||assignments[0]?.machine_id||null,
            };
            eyeBtn.onclick=()=>{
              if(assignments.length) openDayDetailModal(cellTarget);
              else openAddPersonModal(cellTarget);
            };
            cell.appendChild(eyeBtn);
          }

          const hasPartialAny=assignments.some(a=>{
            const j=a.jours!==undefined?a.jours:31;
            return (j&JOURS_MASK_WEEK)<JOURS_FULL_WEEK||(j&JOURS_BIT_SAMEDI);
          });
          const needsPrintDetail=assignments.length>0&&(assignments.length>=2||hasPartialAny);

          // Bloc impression jour-par-jour (caché à l'écran, visible en print)
          if(needsPrintDetail){
            cell.classList.add('rh-cell--has-detail');
            const printDetail=document.createElement('div');
            printDetail.className='rh-cell-print-detail';
            const tbl=document.createElement('table'); tbl.className='rh-print-day-tbl';
            // En-tête : initiales des jours
            const hdrRow=document.createElement('tr');
            const th0=document.createElement('th'); th0.textContent=''; hdrRow.appendChild(th0);
            ['L','M','M','J','V','S'].forEach(l=>{
              const th=document.createElement('th'); th.textContent=l; hdrRow.appendChild(th);
            });
            tbl.appendChild(hdrRow);
            // Une ligne par opérateur
            assignments.forEach(a=>{
              const joursVal=a.jours!==undefined?a.jours:31;
              const congeMask=congeJoursBitmask(a.user_id,ws);
              const tr=document.createElement('tr');
              // Nom (prénom initial + nom tronqué)
              const tdName=document.createElement('td'); tdName.className='rh-pdt-name';
              // Afficher prénom + initiale nom si possible, sinon juste le nom brut
              const parts=a.user_nom.trim().split(' ');
              tdName.textContent=parts.length>=2
                ? parts[0]+' '+parts.slice(1).map(p=>p[0]+'.').join(' ')
                : a.user_nom;
              tdName.title=a.user_nom;
              tr.appendChild(tdName);
              // Cases jours
              for(let i=0;i<6;i++){
                const td=document.createElement('td');
                const isConge=i<5&&!!((congeMask>>i)&1);
                const isOn=!!((joursVal>>i)&1);
                if(isConge){
                  td.className='rh-pdt-conge'; td.textContent='cp';
                } else if(isOn){
                  td.className='rh-pdt-on'; td.textContent='●';
                } else {
                  td.className='rh-pdt-off'; td.textContent='—';
                }
                tr.appendChild(td);
              }
              tbl.appendChild(tr);
            });
            printDetail.appendChild(tbl);
            cell.appendChild(printDetail);
          }

          if(S.isEditor){
            const addBtn=document.createElement('button');
            addBtn.className='rh-add-btn';
            addBtn.title='Ajouter';
            addBtn.innerHTML='+';
            addBtn.onclick=()=>openAddPersonModal({
              semaine:ws,machineCode:mdef.code,poste,creneau:cr.key,
              machineId:getMachineId(mdef.code)||assignments[0]?.machine_id||null,
            });
            cell.appendChild(addBtn);
          }

          td.appendChild(cell);
          row.appendChild(td);
        });

        tbody.appendChild(row);
      });
    });

    table.appendChild(tbody);
    block.appendChild(table);
    gw.appendChild(block);
  });

  outer.appendChild(gw);
  return outer;
}

// ── Modal ajout personne ───────────────────────────────
function openAddPersonModal(target){
  S.modalTarget=target; S.personSearch=''; S.modal='add_person'; render();
  setTimeout(()=>{const i=document.getElementById('rh-person-search');if(i)i.focus();},60);
}

function buildAddPersonModal(){
  if(S.modal!=='add_person'||!S.modalTarget)return null;
  const t=S.modalTarget;
  const ov=document.createElement('div'); ov.className='rh-modal-ov';
  ov.addEventListener('mousedown',e=>{if(e.target===ov){S.modal=null;render();}});

  const box=document.createElement('div'); box.className='rh-modal-box';
  const title=POSTE_LABELS[t.poste]||t.poste;
  const wkLabel=fmtWeekLabel(t.semaine);
  box.innerHTML=`
    <button class="rh-modal-close" onclick="S.modal=null;render();">${icon('x',16)}</button>
    <h3>Affecter — ${title}<br><small style="font-size:12px;font-weight:400;color:var(--muted)">${wkLabel}</small></h3>
    <input id="rh-person-search" class="rh-search-inp" type="text" placeholder="Rechercher un employé…"
      value="${S.personSearch}"
      oninput="S.personSearch=this.value;renderPersonList();">
    <div id="rh-person-list" class="rh-person-list"></div>
  `;
  ov.appendChild(box);

  setTimeout(()=>renderPersonList(),0);
  return ov;
}

function renderPersonList(){
  const el=document.getElementById('rh-person-list');
  if(!el)return;
  const t=S.modalTarget;
  const q=S.personSearch.toLowerCase().trim();
  let persons=S.personnel;
  if(q)persons=persons.filter(p=>p.nom.toLowerCase().includes(q)||p.role.toLowerCase().includes(q));

  if(!persons.length){el.innerHTML='<div class="rh-empty">Aucun employé trouvé</div>';return;}

  el.innerHTML='';
  persons.forEach(p=>{
    const assignedHere=userAssignedInCell(p.id,t);
    const busyMask=userBusyDaysMask(p.id,t.semaine);
    const assignJours=joursToList(busyMask);
    const assignFullWeek=(busyMask&JOURS_MASK_WEEK)===JOURS_FULL_WEEK;
    const assignPartiel=busyMask>0&&!assignFullWeek;
    const conges=userCongesThisWeek(p.id,t.semaine);

    // Déterminer si le congé couvre toute la semaine ou seulement certains jours
    let congeJours=[];
    let congeFullWeek=false;
    let congePartiel=false;
    if(conges.length){
      congeJours=getCongesJoursThisWeek(conges,t.semaine);
      if(congeJours.length>=5) congeFullWeek=true;
      else congePartiel=true;
    }

    // Pris du lundi au vendredi mais samedi libre : on peut l'ajouter pour le samedi.
    // Lundi–vendredi entièrement pris (affectations et congés confondus) mais
    // samedi libre : on peut l'ajouter pour le samedi.
    const semainePrise=((busyMask|congeJoursBitmask(p.id,t.semaine))&JOURS_MASK_WEEK)===JOURS_FULL_WEEK;
    const samediLibre=semainePrise&&!assignedHere&&!congeFullWeek&&!(busyMask&JOURS_BIT_SAMEDI)&&!congeCouvreSamedi(p.id,t.semaine);
    const blocked=assignedHere||congeFullWeek||(assignFullWeek&&!samediLibre);
    const warn=!blocked&&(congePartiel||assignPartiel||samediLibre);
    const freeMask=samediLibre?JOURS_BIT_SAMEDI:userFreeDaysMask(p.id,t.semaine);

    const item=document.createElement('div');
    item.className='rh-person-item'+(blocked?' blocked':'')+(warn?' warn':'');

    let titleTip='';
    if(assignedHere) titleTip='Déjà affecté sur ce poste / créneau';
    else if(samediLibre) titleTip='Pris du lundi au vendredi (affectations ou congés) — cliquer pour l\'ajouter le samedi';
    else if(assignFullWeek) titleTip='Affecté toute la semaine sur un autre poste';
    else if(assignPartiel) titleTip='Affecté : '+assignJours.join(', ')+' — cliquer pour les autres jours';
    else if(congeFullWeek) titleTip='En congé toute la semaine';
    else if(congePartiel) titleTip='En congé : '+congeJours.join(', ')+' — cliquer pour affecter quand même';
    item.title=titleTip;

    let statusHtml='<span class="rh-person-status ok">✓ Disponible</span>';
    if(assignedHere) statusHtml='<span class="rh-person-status blocked">Déjà sur ce poste</span>';
    else if(samediLibre) statusHtml='<span class="rh-person-status warn">Pris lun–ven · samedi libre</span>';
    else if(assignFullWeek) statusHtml='<span class="rh-person-status blocked">Affecté — semaine entière</span>';
    else if(assignPartiel) statusHtml=`<span class="rh-person-status warn">Affecté : ${assignJours.join(', ')}</span>`;
    else if(congeFullWeek) statusHtml=`<span class="rh-person-status conge">Congé — semaine entière</span>`;
    else if(congePartiel) statusHtml=`<span class="rh-person-status warn">Congé : ${congeJours.join(', ')}</span>`;

    item.innerHTML=`
      <div><div class="rh-person-name">${p.nom}</div><div class="rh-person-info">${p.role}</div></div>
      ${statusHtml}
    `;
    if(!blocked){
      const clickTarget={...t,person:p};
      if(warn&&freeMask) clickTarget.jours=freeMask;
      item.onclick=()=>{addAssignment(clickTarget);};
    }
    el.appendChild(item);
  });
}

// ── Modale détail jours ────────────────────────────────
function openDayDetailModal(target){
  S.dayDetailTarget=target;
  // Initialiser l'état d'édition depuis les jours actuels de chaque affectation
  const assignments=getAssignments(target.machineCode,target.creneau,target.poste,target.semaine);
  S.dayDetailEdit={};
  assignments.forEach(a=>{
    S.dayDetailEdit[a.id]=joursToFlags(a.jours!==undefined?a.jours:31);
  });
  S.modal='day_detail'; render();
}

function buildDayDetailModal(){
  if(S.modal!=='day_detail'||!S.dayDetailTarget) return null;
  const t=S.dayDetailTarget;
  const assignments=getAssignments(t.machineCode,t.creneau,t.poste,t.semaine);

  const ov=document.createElement('div'); ov.className='rh-modal-ov';
  ov.addEventListener('mousedown',e=>{if(e.target===ov){S.modal=null;render();}});

  const box=document.createElement('div'); box.className='rh-dd-modal-box';

  // En-tête
  const machDef=GRID_DEF.find(m=>m.code===t.machineCode)||{label:t.machineCode};
  const crDef=(getEffectiveCreneaux(machDef)||[]).find(c=>c.key===t.creneau)||{label:t.creneau};
  const posteLbl=POSTE_LABELS[t.poste]||t.poste;
  const mon=weekMonday(t.semaine);
  const wkN=t.semaine.split('W')[1];

  const hdr=document.createElement('div');
  hdr.innerHTML=`
    <button class="rh-modal-close" onclick="S.modal=null;render();">${icon('x',16)}</button>
    <h3>Répartition par jour</h3>
    <div class="rh-dd-subtitle">${machDef.label} · ${crDef.label} · ${posteLbl} — Semaine ${wkN}</div>
  `;
  box.appendChild(hdr);

  // Construire les dates Lun–Sam de la semaine
  const dayDates=Array.from({length:6},(_,i)=>{
    const d=new Date(mon); d.setDate(mon.getDate()+i); return d;
  });
  const fmtDate=d=>`${d.getDate().toString().padStart(2,'0')}/${(d.getMonth()+1).toString().padStart(2,'0')}`;

  // Tableau
  const table=document.createElement('table'); table.className='rh-dd-table';

  // En-tête colonnes
  const thead=document.createElement('thead');
  const thRow=document.createElement('tr');
  const th0=document.createElement('th'); th0.className='rh-dd-name-col'; th0.textContent='Opérateur';
  thRow.appendChild(th0);
  dayDates.forEach((d,i)=>{
    const th=document.createElement('th');
    th.innerHTML=`<div class="rh-dd-day-hdr">${JOURS_LABELS[i]}</div><div class="rh-dd-day-date">${fmtDate(d)}</div>`;
    thRow.appendChild(th);
  });
  thead.appendChild(thRow); table.appendChild(thead);

  // Corps : une ligne par opérateur
  const tbody=document.createElement('tbody');
  assignments.forEach(a=>{
    const flags=S.dayDetailEdit[a.id]||(()=>{
      const f=joursToFlags(a.jours!==undefined?a.jours:31);
      S.dayDetailEdit[a.id]=f; return f;
    })();
    const congeMask=congeJoursBitmask(a.user_id,t.semaine);

    const tr=document.createElement('tr');
    const tdName=document.createElement('td'); tdName.className='rh-dd-name-col';
    tdName.textContent=a.user_nom; tr.appendChild(tdName);

    flags.forEach((isOn,i)=>{
      const isSat=i===5;
      const isConge=!isSat&&!!((congeMask>>i)&1);
      const td=document.createElement('td');
      const btn=document.createElement('button');
      const btnOn=isSat?(isOn?' sat-on':''):(isOn?' on':'');
      btn.className='rh-dd-day-btn'+(isConge?' conge':btnOn);
      btn.title=isConge?'Congé':(isSat?'Samedi — cliquer pour basculer':'Cliquer pour basculer');

      if(isConge){
        const cg=userCongesThisWeek(a.user_id,t.semaine)[0];
        btn.textContent=cg?cg.type_conge.toUpperCase():'CP';
      } else {
        btn.textContent=isOn?'✓':'—';
        btn.onclick=async()=>{
          S.dayDetailEdit[a.id][i]=!S.dayDetailEdit[a.id][i];
          const on=S.dayDetailEdit[a.id][i];
          btn.className='rh-dd-day-btn'+(isSat?(on?' sat-on':''):(on?' on':''));
          btn.textContent=on?'✓':'—';
          if(isSat&&on) await alertSamediProdIfNeeded(resolveRhMachineId(t,a),t.semaine,JOURS_BIT_SAMEDI,0);
        };
      }
      td.appendChild(btn); tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
  table.appendChild(tbody);
  box.appendChild(table);

  // Boutons d'action
  const acts=document.createElement('div'); acts.className='rh-modal-acts';
  const btnCancel=document.createElement('button');
  btnCancel.className='rh-btn secondary'; btnCancel.textContent='Annuler';
  btnCancel.onclick=()=>{S.modal=null;render();};
  const btnSave=document.createElement('button');
  btnSave.className='rh-btn primary'; btnSave.textContent='Enregistrer';
  btnSave.onclick=()=>saveDayDetail(assignments);
  acts.appendChild(btnCancel); acts.appendChild(btnSave);
  box.appendChild(acts);

  ov.appendChild(box); return ov;
}

async function saveDayDetail(assignments){
  let hasError=false;
  let showedAlert=false;
  const t=S.dayDetailTarget;
  const finish=()=>{S.modal=null;render();};
  for(const a of assignments){
    const flags=S.dayDetailEdit[a.id];
    if(!flags) continue;
    const jours=joursFromFlags(flags);
    const prevJours=a.jours!==undefined?a.jours:31;
    if(jours===prevJours) continue;
    if(jours===0){ toast('Au moins un jour doit rester coché','error'); return; }
    try{
      const resp=await fetch(API+'/planning/'+a.id,{
        credentials:'include',method:'PUT',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({jours})
      });
      if(resp.ok){
        const updated=await resp.json().catch(()=>null);
        if(updated){
          const idx=S.planning.findIndex(p=>p.id===a.id);
          if(idx>=0) S.planning[idx]={...S.planning[idx],jours:updated.jours};
        }
        const mid=resolveRhMachineId(t,a);
        if(await alertSamediProdIfNeeded(mid,t?.semaine,jours,prevJours,finish)) showedAlert=true;
      } else { hasError=true; }
    } catch(e){ hasError=true; }
  }
  if(hasError) toast('Une ou plusieurs modifications ont échoué','error');
  else toast('Répartition mise à jour','success');
  if(!showedAlert) finish();
}

// ── Congés tab ─────────────────────────────────────────
// Widget d'accueil (app/services/blocs_registre.py) : la vue (atelier / RH)
// rejoint l'adresse capturée ; static/mysifa_blocs_sources.js
// (planning-rh.conges) refait le même comptage.
window.mysifaBlocsContexte=function(){return {bloc_scope:S.view==='rh'?'rh':'atelier'};};
function buildCongesTab(){
  const wrap=document.createElement('div'); wrap.className='rh-conges-wrap';
  {
    const _d=new Date();
    const auj=_d.getFullYear()+'-'+String(_d.getMonth()+1).padStart(2,'0')+'-'+String(_d.getDate()).padStart(2,'0');
    const actifs=(S.conges||[]).filter(c=>c.statut!=='refuse');
    wrap.setAttribute('data-bloc','planning-rh.conges');
    wrap.setAttribute('data-bloc-valeur-absents',String(actifs.filter(c=>c.date_debut<=auj&&c.date_fin>=auj).length));
    wrap.setAttribute('data-bloc-valeur-a-valider',String((S.conges||[]).filter(c=>c.statut==='pose').length));
  }

  // === Section 1: Soldes ===
  const soldesSection=document.createElement('div'); soldesSection.className='rh-section print-target';
  soldesSection.innerHTML=`
    <div class="rh-section-hdr">
      <span class="rh-section-title">${icon('users',13)} Soldes congés ${S.annee}${S.view==='rh'?' · Tous les services':''}</span>
      <span style="display:flex;gap:6px;flex-wrap:wrap">
      ${S.canEditRH?`<button class="rh-icon-btn" onclick="prhOuvrirFermetures()">
        ${icon('calendar',12)} Fermetures collectives
      </button>`:''}
      ${S.isEditor?`<button class="rh-icon-btn" onclick="openSoldeModal(null)">
        ${icon('edit',12)} Modifier un solde
      </button>`:''}
      </span>
    </div>
  `;
  const soldeTable=document.createElement('table'); soldeTable.className='rh-table';
  soldeTable.innerHTML=`<thead><tr>
    <th>Employé</th><th>CP — Quota</th><th>CP — Posé</th><th>CP — Restant</th>
    <th>Maladie</th>
    ${S.isEditor?'<th>Actions</th>':''}
  </tr></thead>`;
  const stbody=document.createElement('tbody');
  if(!S.soldes.length){
    stbody.innerHTML=`<tr><td colspan="${S.isEditor?6:5}" class="rh-empty">${S.view==='rh'?'Aucun employé actif trouvé':'Aucun employé planifiable — vérifiez les rôles utilisateurs'}</td></tr>`;
  }else{
    S.soldes.forEach(s=>{
      const pctCP=s.quota_cp>0?Math.min(100,s.poses_cp/s.quota_cp*100):0;
      const fillCls=pctCP>=100?'danger':pctCP>=80?'warn':'';
      const tr=document.createElement('tr');
      tr.innerHTML=`
        <td style="font-weight:600">${s.user_nom}${S.view==='rh'&&s.user_role?` <span style="color:var(--muted);font-weight:400;font-size:11px">· ${s.user_role}</span>`:''}</td>
        <td>${s.quota_cp}j</td>
        <td><span class="rh-badge cp">${s.poses_cp}j</span></td>
        <td onclick="openSoldeModal(${s.user_id})" style="cursor:pointer" title="Cliquer pour modifier">
          <div class="rh-solde-bar">
            <div class="rh-bar-wrap"><div class="rh-bar-fill ${fillCls}" style="width:${pctCP}%"></div></div>
            <span style="font-size:12px;font-weight:700;color:${s.restant_cp<0?'var(--danger)':s.restant_cp<5?'var(--warn)':'var(--success)'}">${s.restant_cp}j</span>
          </div>
        </td>
        <td><span class="rh-badge mal">${s.poses_maladie}j</span></td>
        ${S.isEditor?`<td><button class="rh-act-btn" onclick="openSoldeModal(${s.user_id})">Modifier</button></td>`:''}
      `;
      stbody.appendChild(tr);
    });
  }
  soldeTable.appendChild(stbody);
  soldesSection.appendChild(soldeTable);
  wrap.appendChild(soldesSection);

  // === Section 2: Ajouter un congé (configurateur) ===
  if(S.isEditor){
    const addSection=document.createElement('div'); addSection.className='rh-section';
    addSection.innerHTML=`
      <div class="rh-section-hdr">
        <span class="rh-section-title">${icon(S.editConge?'edit':'plus',13)} ${S.editConge?'Modifier un congé':'Ajouter un congé'}</span>
        ${S.editConge?`<button class="rh-icon-btn" onclick="cancelEditConge()">Annuler</button>`:''}
      </div>
      ${prhCongeFormHtml()}
      <div style="padding:0 16px 16px;display:flex;justify-content:flex-end">
        <button class="rh-btn primary" onclick="submitConge()">
          ${icon('check',13)} ${S.editConge?'Enregistrer':'Ajouter le congé'}
        </button>
      </div>
    `;
    prhCongeFormBrancher(addSection);
    wrap.appendChild(addSection);
  }

  // === Section 3: Liste des congés ===
  const listSection=document.createElement('div'); listSection.className='rh-section print-target';
  listSection.innerHTML=`
    <div class="rh-section-hdr">
      <span class="rh-section-title">${icon('umbrella',13)} ${S.congesAffichage==='calendrier'?'Calendrier des absences':'Congés posés '+S.annee}${S.view==='rh'?' · Tous les services':''}</span>
      ${prhCongesBasculeHtml()}
    </div>
  `;
  if(S.congesAffichage==='calendrier'){
    const cal=document.createElement('div'); cal.className='rh-cal-wrap';
    cal.innerHTML=prhCalendrierHtml();
    listSection.appendChild(cal);
    wrap.appendChild(listSection);
    return wrap;
  }
  const congesThisYear=S.conges.filter(c=>{
    const y=c.date_debut?c.date_debut.split('-')[0]:null;
    return y==String(S.annee)||c.date_fin&&c.date_fin.split('-')[0]==String(S.annee);
  });

  const congeTable=document.createElement('table'); congeTable.className='rh-table';
  congeTable.innerHTML=`<thead><tr>
    <th>Employé</th><th>Début</th><th>Fin</th><th>Jours</th><th>Type</th>
    <th>Note</th><th>Statut</th>${S.isEditor?'<th>Actions</th>':''}
  </tr></thead>`;
  const ctbody=document.createElement('tbody');
  if(!congesThisYear.length){
    ctbody.innerHTML=`<tr><td colspan="${S.isEditor?8:7}" class="rh-empty">Aucun congé pour ${S.annee}</td></tr>`;
  }else{
    congesThisYear.forEach(c=>{
      const tr=document.createElement('tr');
      tr.innerHTML=`
        <td style="font-weight:600">${c.user_nom}${S.view==='rh'&&c.user_role?` <span style="color:var(--muted);font-weight:400;font-size:11px">· ${c.user_role}</span>`:''}</td>
        <td>${fmtDateFull(c.date_debut)}</td>
        <td>${fmtDateFull(c.date_fin)}</td>
        <td style="white-space:nowrap">${prhCongeJoursHtml(c)}</td>
        <td><span class="rh-badge ${c.type_conge.toLowerCase()}">${TYPE_CONGE_LABELS[c.type_conge]||c.type_conge}</span></td>
        <td style="color:var(--muted);font-size:12px">${c.fermeture_id&&S.canEditRH
          ?`<button class="rh-fm-lien" onclick="prhFmOuvrir(${Number(c.fermeture_id)})" title="Ouvrir la fermeture collective">${icon('calendar',11)} ${escHtml(c.fermeture_libelle||c.note||'Fermeture')}</button>`
          :(escHtml(c.note)||'—')}</td>
        <td><span class="rh-badge ${c.statut}">${STATUT_CONGE_LABELS[c.statut]||c.statut}</span></td>
        ${S.isEditor?`<td style="white-space:nowrap">
          <button class="rh-act-btn ico" onclick="editConge(${c.id})" title="Modifier" aria-label="Modifier le congé">${icon('edit',13)}</button>
          <button class="rh-act-btn ico del" onclick="deleteConge(${c.id})" title="Supprimer" aria-label="Supprimer le congé">${icon('trash',13)}</button>
        </td>`:''}
      `;
      ctbody.appendChild(tr);
    });
  }
  congeTable.appendChild(ctbody);
  listSection.appendChild(congeTable);
  wrap.appendChild(listSection);

  return wrap;
}

// ── Modal solde ────────────────────────────────────────
function openSoldeModal(userId){
  if(userId){
    const s=S.soldes.find(x=>x.user_id===userId)||{user_id:userId,quota_cp:25,quota_rtt:0,note:''};
    S.soldeForm={user_id:userId,quota_cp:s.quota_cp,quota_rtt:s.quota_rtt,note:s.note||''};
  }else{
    S.soldeForm={user_id:'',quota_cp:25,quota_rtt:0,note:''};
  }
  S.modal='solde'; render();
}

function buildSoldeModal(){
  const ov=document.createElement('div'); ov.className='rh-modal-ov';
  ov.addEventListener('mousedown',e=>{if(e.target===ov){S.modal=null;render();}});
  const box=document.createElement('div'); box.className='rh-modal-box';
  box.innerHTML=`
    <button class="rh-modal-close" onclick="S.modal=null;render();">${icon('x',16)}</button>
    <h3>Modifier le solde de congés</h3>
    <div class="rh-field">
      <label>Employé *</label>
      <select onchange="S.soldeForm.user_id=this.value">
        <option value="">Sélectionner…</option>
        ${S.personnel.map(p=>`<option value="${p.id}"${S.soldeForm.user_id==p.id?' selected':''}>${S.view==='rh'&&p.role?'['+p.role+'] ':''}${p.nom}</option>`).join('')}
      </select>
    </div>
    <div class="rh-field">
      <label>Quota CP (jours)</label>
      <input type="number" min="0" step="0.5" value="${S.soldeForm.quota_cp}"
        onchange="S.soldeForm.quota_cp=parseFloat(this.value)||0">
      <small style="color:var(--muted);font-size:11px">Mettez 0 pour désactiver les congés payés</small>
    </div>
    <div class="rh-field">
      <label>Note</label>
      <input type="text" value="${escHtml(S.soldeForm.note||'')}" placeholder="Optionnel"
        onchange="S.soldeForm.note=this.value">
    </div>
    <div class="rh-modal-acts">
      <button class="rh-btn secondary" onclick="S.modal=null;render();">Annuler</button>
      <button class="rh-btn primary" onclick="submitSolde()">${icon('check',13)} Enregistrer</button>
    </div>
  `;
  ov.appendChild(box);
  return ov;
}

function editConge(id){
  const c=S.conges.find(x=>x.id===id);
  if(!c)return;
  S.editConge=c;
  S.congeForm=prhCongeFormDepuis(c);
  render();
  // Scroll to form
  setTimeout(()=>{const f=document.querySelector('.rh-section:nth-child(2)');if(f)f.scrollIntoView({behavior:'smooth'});},60);
}
function cancelEditConge(){S.editConge=null;S.congeForm=prhCongeFormVide();render();}

// v2.2.59 : modal détail d'un créneau de maintenance (vue opérateur RH) ──
async function openMyMaintDetail(eventId){
  try {
    const r = await fetch('/api/maintenance/events/' + eventId, {credentials:'include'});
    if(!r.ok) throw new Error('Erreur ' + r.status);
    const d = await r.json();
    S.myMaintDetail = d.event || d;
    S.modal = 'my_maint_detail';
    render();
  } catch(e) {
    toast('Impossible de charger le créneau : ' + e.message, 'error');
  }
}

function buildMyMaintDetailModal(){
  if(S.modal !== 'my_maint_detail' || !S.myMaintDetail) return null;
  const ev = S.myMaintDetail;
  const ov = document.createElement('div'); ov.className = 'rh-modal-ov';
  ov.addEventListener('mousedown', e => { if(e.target===ov){ S.modal=null; S.myMaintDetail=null; render(); }});
  const box = document.createElement('div'); box.className = 'rh-dd-modal-box';
  box.style.cssText += ';max-width:640px;max-height:85vh;overflow-y:auto';

  const _dt = new Date(ev.date_prevue + 'T00:00:00');
  const _dLbl = _dt.toLocaleDateString('fr-FR', {weekday:'long', day:'numeric', month:'long', year:'numeric'});
  const _hLbl = (ev.heure_debut||'') + (ev.heure_fin?(' – '+ev.heure_fin):'');

  const hdr = document.createElement('div');
  hdr.innerHTML =
    `<button class="rh-modal-close" onclick="S.modal=null;S.myMaintDetail=null;render();">${icon('x',16)}</button>`+
    `<h3>${icon('wrench',18)} Créneau de maintenance</h3>`+
    `<div class="rh-dd-subtitle" style="text-transform:capitalize">${escHtml(_dLbl)} · ${escHtml(_hLbl)}</div>`;
  box.appendChild(hdr);

  // Machines
  const macLine = document.createElement('div');
  macLine.style.cssText = 'margin:14px 0 6px;padding:10px 12px;background:var(--bg);border-radius:8px;font-size:13px';
  macLine.innerHTML = `<span style="color:var(--muted);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.5px">Machine(s)</span><div style="margin-top:4px;font-weight:700;color:var(--text)">${escHtml(ev.machine||'—')}</div>`;
  box.appendChild(macLine);

  // Opérateurs assignés
  if(ev.operators && ev.operators.length){
    const opLine = document.createElement('div');
    opLine.style.cssText = 'margin:6px 0;padding:10px 12px;background:var(--bg);border-radius:8px;font-size:13px';
    const opNames = ev.operators.map(o => escHtml(o.nom || o.name || '?')).join(' · ');
    opLine.innerHTML = `<span style="color:var(--muted);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.5px">Opérateurs assignés</span><div style="margin-top:4px;color:var(--text)">${opNames}</div>`;
    box.appendChild(opLine);
  }

  // Opérations
  const opsWrap = document.createElement('div');
  opsWrap.style.cssText = 'margin-top:12px';
  const opsLbl = document.createElement('div');
  opsLbl.style.cssText = 'font-size:11px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;margin-bottom:6px';
  opsLbl.textContent = 'Opérations (' + (ev.ops||[]).length + ')';
  opsWrap.appendChild(opsLbl);
  (ev.ops || []).forEach(op => {
    const opRow = document.createElement('div');
    const isDone = (op.statut === 'termine');
    opRow.style.cssText = 'display:flex;justify-content:space-between;align-items:flex-start;gap:10px;padding:9px 12px;background:'+(isDone?'rgba(52,211,153,.10)':'var(--bg)')+';border-left:3px solid '+(isDone?'var(--ok,#34d399)':'var(--border)')+';border-radius:6px;margin-bottom:5px;font-size:13px';
    const _lbl = op.code_label || op.label || op.code_libelle || op.code || '';
    const _mac = op.machine || op.machines_csv || '';
    opRow.innerHTML =
      '<div style="flex:1;min-width:0">'+
        '<div style="font-weight:600;color:var(--text)">'+escHtml(_lbl)+'</div>'+
        (_mac ? '<div style="font-size:11px;color:var(--muted);margin-top:2px">'+escHtml(_mac)+'</div>' : '')+
      '</div>'+
      '<span style="font-size:11px;font-weight:700;padding:2px 8px;border-radius:4px;flex-shrink:0;'+(isDone?'background:var(--ok,#34d399);color:#fff':'background:var(--card);color:var(--muted);border:1px solid var(--border)')+'">'+(isDone?'✓ Terminé':'À faire')+'</span>';
    opsWrap.appendChild(opRow);
  });
  if(!(ev.ops||[]).length){
    const empty = document.createElement('div');
    empty.style.cssText = 'padding:10px 12px;color:var(--muted);font-style:italic;font-size:12px';
    empty.textContent = 'Aucune opération dans ce créneau.';
    opsWrap.appendChild(empty);
  }
  box.appendChild(opsWrap);

  // Actions
  const acts = document.createElement('div');
  acts.className = 'rh-modal-acts';
  acts.innerHTML =
    `<a href="/maintenance#planning" style="padding:8px 14px;border-radius:6px;background:var(--bg);border:1px solid var(--border);color:var(--text);text-decoration:none;font-size:13px;font-weight:600">Ouvrir dans MyMaintenance →</a>`+
    `<button type="button" style="padding:8px 14px;border-radius:6px;background:var(--accent);color:#fff;border:none;font-size:13px;font-weight:700;cursor:pointer" onclick="S.modal=null;S.myMaintDetail=null;render();">Fermer</button>`;
  box.appendChild(acts);

  ov.appendChild(box);
  return ov;
}

// ── Vue opérateur ──────────────────────────────────────
function buildOperatorView(){
  const wrap=document.createElement('div'); wrap.className='rh-op-wrap';
  const baseWeek=addWeeks(weekStr(new Date()),S.opOffset);
  const weeks=Array.from({length:S.opViewRange},(_,i)=>addWeeks(baseWeek,i));

  // Nav semaine + sélecteur de plage
  const nav=document.createElement('div'); nav.className='rh-op-wk-nav';
  nav.innerHTML=`
    <button class="rh-op-nav-btn" onclick="S.opOffset-=S.opViewRange;loadData();">${icon('chevron_left',14)}</button>
    <div class="rh-op-wk-lbl">${S.opViewRange===1?fmtWeekLong(weeks[0]):fmtWeekLong(weeks[0])+' → '+fmtWeekLong(weeks[weeks.length-1])}</div>
    <button class="rh-op-nav-btn" onclick="S.opOffset+=S.opViewRange;loadData();">${icon('chevron_right',14)}</button>
  `;
  if(S.opOffset!==0){
    const todayBtn=document.createElement('button');
    todayBtn.className='rh-op-nav-btn'; todayBtn.textContent='Cette semaine';
    todayBtn.onclick=()=>{S.opOffset=0;loadData();};
    nav.appendChild(todayBtn);
  }
  
  // Sélecteur de plage (1/2/4 semaines — 4 sem. desktop uniquement)
  const rangeSelector=document.createElement('div');
  rangeSelector.className='rh-op-range-tabs';
  rangeSelector.style.cssText='display:flex;gap:4px;margin-left:12px;';
  rhDesktopRangeOpts().forEach(n=>{
    const btn=document.createElement('button');
    btn.className='rh-op-range-btn'+(S.opViewRange===n?' active':'');
    btn.textContent=n+' sem.';
    btn.style.cssText='padding:4px 8px;font-size:11px;border:1px solid var(--border);border-radius:6px;background:'+(S.opViewRange===n?'var(--accent)':'var(--card)')+';color:'+(S.opViewRange===n?'#fff':'var(--text1)')+';cursor:pointer;font-weight:600;';
    btn.onclick=()=>{S.opViewRange=n;loadData();};
    rangeSelector.appendChild(btn);
  });
  nav.appendChild(rangeSelector);
  wrap.appendChild(nav);

  // Planning des semaines
  const planCard=document.createElement('div'); planCard.className='rh-op-card';
  planCard.innerHTML=`<div class="rh-op-card-title">${icon('calendar',13)} Mon planning (${S.opViewRange} semaine${S.opViewRange>1?'s':''})</div>`;

  let hasAnyPlan=false;
  weeks.forEach(ws=>{
    const myPlans=S.planning.filter(p=>S.user&&p.user_id===S.user.id&&p.semaine===ws);
    const weekHeader=document.createElement('div');
    weekHeader.className='rh-op-week-header';
    weekHeader.style.cssText='font-size:12px;font-weight:700;color:var(--muted);margin:8px 0 4px;padding-top:4px;border-top:1px solid var(--border);';
    weekHeader.textContent=fmtWeekLong(ws);
    if(isCurrentWeek(ws)) weekHeader.innerHTML+=' <span style="color:var(--accent)">(cette semaine)</span>';
    planCard.appendChild(weekHeader);
    
    if(myPlans.length){
      hasAnyPlan=true;
      myPlans.forEach((myPlan,pi)=>{
        if(pi>0){
          const sep=document.createElement('div');
          sep.style.cssText='border-top:1px dashed var(--border);margin:8px 0;';
          planCard.appendChild(sep);
        }
        const joursVal=joursAffiches(myPlan);
        const joursLbl=joursToDisplay(joursVal)||((joursVal&63)?'':'Absent');
        const rows=[
          {k:'Machine',v:myPlan.machine_nom||'—'},
          {k:'Poste',v:POSTE_LABELS[myPlan.poste]||myPlan.poste},
          {k:'Créneau',v:myPlan.creneau==='matin'?'Matin':myPlan.creneau==='aprem'?'Après-midi':myPlan.creneau==='nuit'?'Nuit':'Journée'},
        ];
        if(joursLbl) rows.push({k:'Jours',v:joursLbl});
        const gdef=GRID_DEF.find(g=>g.code===myPlan.machine_code||isSpecialRowAssignment(myPlan,g.code));
        if(gdef){
          const cr=getEffectiveCreneaux(gdef).find(c=>c.key===myPlan.creneau);
          if(cr&&cr.hours) rows.push({k:'Horaires',v:cr.hours});
        }
        rows.forEach(r=>{
          const row=document.createElement('div'); row.className='rh-op-row';
          row.innerHTML=`<span class="rh-op-key">${r.k}</span><span class="rh-op-val accent">${r.v}</span>`;
          planCard.appendChild(row);
        });
      });
    }
    // Horaire aménagé validé de la semaine (planning_rh_demandes.js).
    if(S.user&&typeof prhHorairesSemaine==='function'){
      prhHorairesSemaine(S.user.id,ws).forEach(h=>{
        const row=document.createElement('div'); row.className='rh-op-row';
        const k=document.createElement('span'); k.className='rh-op-key'; k.textContent='Horaire aménagé';
        const v=document.createElement('span'); v.className='rh-op-val accent';
        v.textContent=(h.heure_debut||'')+'–'+(h.heure_fin||'')+' · '+(h.date_debut===h.date_fin?fmtDateFull(h.date_debut):fmtDateFull(h.date_debut)+' → '+fmtDateFull(h.date_fin));
        row.appendChild(k); row.appendChild(v); planCard.appendChild(row);
      });
    }
    if(!myPlans.length){
      const noPlanDiv=document.createElement('div');
      noPlanDiv.className='rh-op-no-plan';
      noPlanDiv.style.cssText='font-size:12px;color:var(--muted);font-style:italic;padding:4px 0;';
      noPlanDiv.textContent='Aucune affectation';
      planCard.appendChild(noPlanDiv);
    }
    // v2.2.59 : créneaux de maintenance de la semaine
    const _wkMon = weekMonday(ws);
    const _wkSun = new Date(_wkMon); _wkSun.setDate(_wkMon.getDate()+6);
    const _isoMon = _wkMon.toISOString().slice(0,10);
    const _isoSun = _wkSun.toISOString().slice(0,10);
    const wkMaint = (S.myMaintenance||[]).filter(m => m.date_prevue >= _isoMon && m.date_prevue <= _isoSun);
    if(wkMaint.length){
      const maintLbl = document.createElement('div');
      maintLbl.style.cssText='margin-top:10px;padding-top:8px;border-top:1px dashed var(--border);font-size:11px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;display:flex;align-items:center;gap:6px;margin-bottom:6px';
      maintLbl.innerHTML = `${icon('wrench',12)} Créneaux de maintenance`;
      planCard.appendChild(maintLbl);
      wkMaint.forEach(m => {
        const chip = document.createElement('div');
        chip.className = 'rh-op-maint-chip';
        const isDone = (m.ops_count>0 && m.ops_termine >= m.ops_count);
        chip.style.cssText = 'display:flex;justify-content:space-between;align-items:center;gap:10px;padding:9px 12px;background:'+(isDone?'rgba(52,211,153,.10)':'var(--accent-bg)')+';border-left:3px solid '+(isDone?'var(--ok,#34d399)':'var(--accent)')+';border-radius:6px;margin-bottom:4px;cursor:pointer;transition:filter .15s,transform .12s';
        chip.onmouseover = () => { chip.style.filter = 'brightness(1.08)'; chip.style.transform = 'translateX(2px)'; };
        chip.onmouseout = () => { chip.style.filter = ''; chip.style.transform = ''; };
        chip.onclick = () => openMyMaintDetail(m.id);
        const _dt = new Date(m.date_prevue + 'T00:00:00');
        const _dLbl = _dt.toLocaleDateString('fr-FR', {weekday:'short', day:'numeric', month:'short'});
        const _hLbl = (m.heure_debut||'') + (m.heure_fin?(' – '+m.heure_fin):'');
        const _progress = m.ops_count ? (m.ops_termine + '/' + m.ops_count + ' op.') : (m.ops_count + ' op.');
        chip.innerHTML =
          '<div style="flex:1;min-width:0">'+
            '<div style="font-weight:700;color:var(--text);font-size:13px">'+escHtml(_dLbl.charAt(0).toUpperCase()+_dLbl.slice(1))+' · '+escHtml(_hLbl)+'</div>'+
            '<div style="font-size:11px;color:var(--muted);margin-top:2px">'+escHtml(m.machine||'—')+' · '+escHtml(_progress)+(isDone?' <span style="color:var(--ok,#34d399);font-weight:700">✓</span>':'')+'</div>'+
          '</div>'+
          '<span style="color:var(--muted);font-size:16px;flex-shrink:0">›</span>';
        planCard.appendChild(chip);
      });
    }
  });
  if(!hasAnyPlan && weeks.length===1){
    planCard.innerHTML+=`<div class="rh-op-no-plan">Aucune affectation cette semaine</div>`;
  }
  wrap.appendChild(planCard);

  // Congés à venir
  const congeCard=document.createElement('div'); congeCard.className='rh-op-card';
  congeCard.innerHTML=`<div class="rh-op-card-title">${icon('umbrella',13)} Mes congés</div>`;
  const myConges=S.conges.filter(c=>S.user&&c.user_id===S.user.id&&c.statut!=='refuse');
  if(myConges.length){
    myConges.forEach(c=>{
      const row=document.createElement('div'); row.className='rh-op-row';
      row.innerHTML=`
        <span class="rh-op-key">${fmtDateFull(c.date_debut)} → ${fmtDateFull(c.date_fin)}</span>
        <span class="rh-op-val">${c.nb_jours}j <span class="rh-badge ${c.type_conge.toLowerCase()}">${TYPE_CONGE_LABELS[c.type_conge]||c.type_conge}</span></span>
      `;
      congeCard.appendChild(row);
    });
  }else{
    congeCard.innerHTML+=`<div class="rh-op-no-plan">Aucun congé enregistré</div>`;
  }
  wrap.appendChild(congeCard);

  return wrap;
}

// ══════════════════════════════════════════════════════════
// Modale — configuration des équipes par machine (matin/aprem/nuit)
// ══════════════════════════════════════════════════════════
async function loadMachineConfigs(){
  try{
    const r=await api('/machine-configs');
    S.machineConfigs=(r&&r.configs)||[];
    S.machineConfigsLoaded=true;
  }catch(e){
    S.machineConfigs=[];
    toast('Chargement config équipes impossible : '+e.message,'error');
  }
}

async function openMachineConfigModal(){
  if(!S.isEditor){ toast('Modification réservée aux configurateurs.','error'); return; }
  if(!S.machineConfigsLoaded){ await loadMachineConfigs(); }
  if(!S.machineConfigs.length){ toast('Aucune machine active.','error'); return; }
  S.machineConfigSelected = S.machineConfigSelected || S.machineConfigs[0].machine_id;
  S.machineConfigDraft = _cloneMachineConfig(_findMachineConfig(S.machineConfigSelected));
  S.modal='machine_config';
  render();
}

function _findMachineConfig(mid){
  return (S.machineConfigs||[]).find(c=>c.machine_id===mid || String(c.machine_id)===String(mid));
}

function _cloneMachineConfig(cfg){
  if(!cfg) return null;
  return JSON.parse(JSON.stringify(cfg));
}

function onMachineConfigSelect(mid){
  const id=parseInt(mid,10);
  if(!isFinite(id)) return;
  S.machineConfigSelected=id;
  S.machineConfigDraft=_cloneMachineConfig(_findMachineConfig(id));
  render();
}

function onMcShiftToggle(shift){
  const d=S.machineConfigDraft; if(!d) return;
  const key=shift+'_actif';
  d[key]=d[key]?0:1;
  render();
}

function onMcShiftInput(shift,which,val){
  const d=S.machineConfigDraft; if(!d) return;
  d[shift+'_'+which]=val;
}

function onMcModeChange(mode){
  const d=S.machineConfigDraft; if(!d) return;
  d.mode_alternance=(mode==='alterne')?'alterne':'identique';
  render();
}

function _isHHMM(v){ return /^\d{1,2}:\d{2}$/.test(String(v||'').trim()); }

async function saveMachineConfig(){
  const d=S.machineConfigDraft; if(!d) return;
  const shifts=[['matin','Matin'],['aprem','Après-midi'],['nuit','Nuit']];
  for(const [k,lbl] of shifts){
    if(!_isHHMM(d[k+'_debut'])||!_isHHMM(d[k+'_fin'])){
      toast(lbl+' : format horaire attendu HH:MM','error'); return;
    }
  }
  const anyActive=(d.matin_actif|d.aprem_actif|d.nuit_actif);
  if(!anyActive){
    if(!confirm('Aucune équipe active pour cette machine — confirmer ?')) return;
  }
  try{
    await api('/machine-configs/'+d.machine_id,{
      method:'PUT',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        matin_actif:d.matin_actif, matin_debut:d.matin_debut, matin_fin:d.matin_fin,
        aprem_actif:d.aprem_actif, aprem_debut:d.aprem_debut, aprem_fin:d.aprem_fin,
        nuit_actif:d.nuit_actif,   nuit_debut:d.nuit_debut,   nuit_fin:d.nuit_fin,
        matin_debut_ven:d.matin_debut_ven||'', matin_fin_ven:d.matin_fin_ven||'',
        aprem_debut_ven:d.aprem_debut_ven||'', aprem_fin_ven:d.aprem_fin_ven||'',
        samedi_debut:d.samedi_debut||'', samedi_fin:d.samedi_fin||'', pause_min:d.pause_min,
        mode_alternance:d.mode_alternance
      })
    });
    // Mettre à jour le cache
    const idx=(S.machineConfigs||[]).findIndex(c=>c.machine_id===d.machine_id);
    if(idx>=0) S.machineConfigs[idx]={...S.machineConfigs[idx],...d};
    toast('Configuration enregistrée.');
    S.modal=null; render();
  }catch(e){
    toast('Enregistrement impossible : '+(e.message||''),'error');
  }
}

function buildMachineConfigModal(){
  if(S.modal!=='machine_config') return null;
  if(!S.machineConfigDraft) return null;
  const d=S.machineConfigDraft;
  const machinesOpts=(S.machineConfigs||[]).map(c=>
    `<option value="${c.machine_id}"${c.machine_id===d.machine_id?' selected':''}>${c.nom||('Machine '+c.machine_id)}</option>`
  ).join('');

  function shiftBlock(key, label){
    const actif=!!d[key+'_actif'];
    const dbt=d[key+'_debut']||'';
    const fin=d[key+'_fin']||'';
    return `
      <div style="border:1px solid var(--border);border-radius:12px;padding:12px 14px;margin-bottom:10px;background:var(--bg)">
        <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-size:13px;font-weight:600;color:var(--text)">
          <input type="checkbox" ${actif?'checked':''} onchange="onMcShiftToggle('${key}')">
          ${label}
        </label>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px">
          <div class="fd" style="margin:0">
            <label style="font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.5px">Début (HH:MM)</label>
            <input type="text" inputmode="numeric" placeholder="05:00" value="${dbt}" ${actif?'':'disabled'}
              oninput="onMcShiftInput('${key}','debut',this.value)"
              style="width:100%;padding:8px 10px;border:1px solid var(--border2);border-radius:8px;background:var(--card);color:var(--text);font-family:var(--mono);font-size:13px">
          </div>
          <div class="fd" style="margin:0">
            <label style="font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.5px">Fin (HH:MM)</label>
            <input type="text" inputmode="numeric" placeholder="13:00" value="${fin}" ${actif?'':'disabled'}
              oninput="onMcShiftInput('${key}','fin',this.value)"
              style="width:100%;padding:8px 10px;border:1px solid var(--border2);border-radius:8px;background:var(--card);color:var(--text);font-family:var(--mono);font-size:13px">
          </div>
        </div>
      </div>`;
  }

  const modeIdentique = d.mode_alternance!=='alterne';
  const champCourt=(cle,lbl,ph)=>`<div class="rh-field" style="margin:0"><label>${lbl}</label>
    <input type="text" inputmode="numeric" placeholder="${ph}" value="${escHtml(d[cle]==null?'':d[cle])}" oninput="S.machineConfigDraft['${cle}']=this.value"></div>`;

  const ov=document.createElement('div'); ov.className='rh-modal-ov';
  ov.addEventListener('mousedown',e=>{if(e.target===ov){S.modal=null;render();}});
  const box=document.createElement('div'); box.className='rh-modal-box';
  box.style.maxWidth='560px';
  box.innerHTML=`
    <button class="rh-modal-close" onclick="S.modal=null;render();">${icon('x',16)}</button>
    <h3>Réglages équipes — par machine</h3>
    <p style="font-size:12px;color:var(--muted);margin:-6px 0 14px">
      Créneaux affichés dans le planning RH pour la machine sélectionnée. Le mode d'alternance
      active la rotation d'équipes A/B (semaines paires / impaires).
    </p>
    <div class="fd" style="margin-bottom:14px">
      <label style="font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.5px">Machine</label>
      <select onchange="onMachineConfigSelect(this.value)"
        style="width:100%;padding:10px 12px;border:1px solid var(--border2);border-radius:10px;background:var(--card);color:var(--text);font-size:14px">
        ${machinesOpts}
      </select>
    </div>
    ${shiftBlock('matin','Équipe matin')}
    ${shiftBlock('aprem','Équipe après-midi')}
    ${shiftBlock('nuit','Équipe nuit (3×8)')}
    <div style="border:1px solid var(--border);border-radius:12px;padding:12px 14px;margin-bottom:10px;background:var(--bg)">
      <div style="font-size:13px;font-weight:600;color:var(--text);margin-bottom:10px">Vendredi, samedi et pause</div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
        ${champCourt('matin_debut_ven','Vendredi matin : début','idem')}${champCourt('matin_fin_ven','Vendredi matin : fin','idem')}
        ${champCourt('aprem_debut_ven','Vendredi après-midi : début','idem')}${champCourt('aprem_fin_ven','Vendredi après-midi : fin','idem')}
        ${champCourt('samedi_debut','Samedi : début','aucun')}${champCourt('samedi_fin','Samedi : fin','aucun')}
        ${champCourt('pause_min','Pause déduite (min)','20')}
      </div>
    </div>
    <div style="border:1px solid var(--border);border-radius:12px;padding:12px 14px;margin-top:10px;background:var(--bg)">
      <div style="font-size:12px;font-weight:600;color:var(--text);text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px">
        Mode d'alternance
      </div>
      <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-size:13px;margin-bottom:6px;color:var(--text)">
        <input type="radio" name="mc-mode" ${modeIdentique?'checked':''} onchange="onMcModeChange('identique')">
        Créneaux identiques chaque semaine
      </label>
      <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-size:13px;color:var(--text)">
        <input type="radio" name="mc-mode" ${!modeIdentique?'checked':''} onchange="onMcModeChange('alterne')">
        Alternance équipes A / B (rotation semaine paire / impaire)
      </label>
    </div>
    <div class="rh-modal-acts">
      <button type="button" class="rh-icon-btn" onclick="S.modal=null;render();">Annuler</button>
      <button type="button" class="rh-icon-btn active" onclick="saveMachineConfig()">Enregistrer</button>
    </div>
  `;
  ov.appendChild(box);
  return ov;
}

// ── Modals rendu ───────────────────────────────────────
function renderModals(){
  const mr=document.getElementById('rh-modal-root');
  if(!mr)return;
  if(S.modal==='add_person'){
    const m=buildAddPersonModal();
    mr.innerHTML=''; if(m)mr.appendChild(m);
  }else if(S.modal==='solde'){
    const m=buildSoldeModal();
    mr.innerHTML=''; if(m)mr.appendChild(m);
  }else if(S.modal==='day_detail'){
    const m=buildDayDetailModal();
    mr.innerHTML=''; if(m)mr.appendChild(m);
  }else if(S.modal==='machine_config'){
    const m=buildMachineConfigModal();
    mr.innerHTML=''; if(m)mr.appendChild(m);
  }else if(S.modal==='my_maint_detail'){
    const m=buildMyMaintDetailModal();
    mr.innerHTML=''; if(m)mr.appendChild(m);
  }else if(['demande','refus','motifs','seuils','generer','publication','note','fermetures','heures_jour','heures_recup','heures_reglages'].includes(S.modal)){
    // Saisies libres relues depuis l'état : reconstruire ne perd rien.
    const fab={demande:buildDemandeModal,refus:buildRefusModal,motifs:buildMotifsModal,seuils:buildSeuilsModal,
      generer:buildGenererModal,publication:buildPublicationModal,note:buildNoteModal,
      fermetures:buildFermeturesModal,heures_jour:buildHeuresJourModal,heures_recup:buildHeuresRecupModal,
      heures_reglages:buildHeuresReglagesModal}[S.modal];
    const m=fab();
    mr.innerHTML=''; if(m)mr.appendChild(m);
  }else{
    mr.innerHTML='';
  }
}

// ── Toast ──────────────────────────────────────────────
let _toastTimer=null;
function toast(msg,type='success'){
  const el=document.getElementById('rh-toast');
  if(!el)return;
  el.textContent=msg; el.className='show '+type;
  clearTimeout(_toastTimer);
  _toastTimer=setTimeout(()=>{el.className='';},3500);
}

// ── Actions ────────────────────────────────────────────
var PRH_VALID_TABS=['planning','conges','demandes','equite','heures'];
function _readPrhTab(){
  try{var h=(location.hash||'').replace(/^#/,'').trim();
    if(PRH_VALID_TABS.indexOf(h)!==-1)return h;}catch(e){}
  return 'planning';
}
function setTab(t, opts){
  var silent=!!(opts&&opts.silent);
  // La vue RH ne propose que l'onglet Congés — bloquer la bascule vers Planning
  if(S.view==='rh' && t==='planning') t='conges';
  if(S.view!=='rh' && t==='heures') t='planning';
  S.tab=t;
  // L'adresse (?onglet=) suit l'écran : static/planning_rh_url.js.
  closeSidebar();
  if(t==='conges'&&!S.soldes.length)loadSoldes();
  if(t==='demandes'&&typeof prhChargerDemandes==='function'){S.dm&&(S.dm.charge=false);}
  render();
}
function setRange(n){S.viewRange=n;loadData();}
function navWeeks(n){
  if(n===0)S.baseOffset=0;
  else S.baseOffset+=n;
  loadData();
}
function toggleDetail(){S.detailMode=!S.detailMode;render();}
function changeAnnee(y){S.annee=parseInt(y);loadSoldes();render();}
function toggleSidebar(){document.body.classList.toggle('sb-open');}
function openSidebar(){document.body.classList.add('sb-open');}
function closeSidebar(){document.body.classList.remove('sb-open');}
window.addEventListener('resize',()=>{
  const prevVR=S.viewRange, prevOp=S.opViewRange;
  rhSyncMobileLayout();
  if(S.viewRange!==prevVR||S.opViewRange!==prevOp) loadData();
  renderMobileTopbar();
  renderHeader();
});
function printPlanning(){
  const c=document.getElementById('rh-content');
  if(!c)return;
  const printLayout=buildPrintPivotLayout();
  // L'application installée sur iPhone ignore window.print() : voir planning_rh_impression.js.
  if(window.RhImpression&&RhImpression.estPwaIos()){
    const weeks=getWeeksToShow();
    const num=w=>w.split('W')[1];
    const nom='Planning-RH-S'+num(weeks[0])+(weeks.length>1?'-S'+num(weeks[weeks.length-1]):'')+'.pdf';
    RhImpression.versPdf(printLayout,nom,toast);
    return;
  }
  // Sur téléphone window.print() rend la main avant que la fenêtre d'impression ne lise la
  // page : le document reste en place jusqu'à afterprint, invisible à l'écran (@media screen).
  c.querySelectorAll(':scope>.rh-print-pivot-wrap').forEach(n=>n.remove());
  c.classList.add('rh-impr-planning');
  c.appendChild(printLayout);
  window.addEventListener('afterprint',()=>{
    printLayout.remove();
    c.classList.remove('rh-impr-planning');
  },{once:true});
  window.print();
}

function fmtWeekLabelPrint(ws){
  const mon=weekMonday(ws),sun=new Date(mon);sun.setDate(mon.getDate()+6);
  const wn=ws.split('W')[1];
  return`S${wn} · ${fmtDateShort(mon)}–${fmtDateShort(sun)}`;
}

function buildPrintPivotLayout(){
  const weeks=getWeeksToShow();
  const wrap=document.createElement('div');
  wrap.className='rh-print-pivot-wrap';

  const header=document.createElement('div');
  header.className='rh-print-header';
  header.style.cssText='text-align:center;font-size:18px;font-weight:bold;margin-bottom:16px';
  const weekLabel1=fmtWeekLabelPrint(weeks[0]);
  const weekLabel2=weeks.length>1?fmtWeekLabelPrint(weeks[weeks.length-1]):'';
  header.innerHTML='Planning du personnel — '+weekLabel1+(weeks.length>1?' au '+weekLabel2:'');
  wrap.appendChild(header);
  
  // Group 1: LOG, RESP, TOUR (journee only)
  const group1Machines=GRID_DEF.filter(m=>['LOG','RESP','TOUR'].includes(m.code)&&printMachineOccupee(m,weeks));
  if(group1Machines.length){
    wrap.appendChild(buildPivotTable(group1Machines,weeks,false));
  }
  
  // Spacer row between groups
  const spacer=document.createElement('div');
  spacer.style.cssText='height:20px';
  wrap.appendChild(spacer);
  
  // Group 2: C1, C2, REP, DSI — tous en matin/après-midi
  const group2Machines=GRID_DEF.filter(m=>['C1','C2','REP','DSI'].includes(m.code)&&printMachineOccupee(m,weeks));
  if(group2Machines.length){
    wrap.appendChild(buildPivotTable(group2Machines,weeks,true));
  }
  
  // Bas de page : congés à gauche, notes d'équipe de la période à droite
  const bas=document.createElement('div');
  bas.style.cssText='display:flex;gap:28px;align-items:flex-start;margin-top:24px;padding-top:16px;border-top:2px solid #e0e0e0'; // hex-ok (impression)
  bas.appendChild(buildPrintCongesList(weeks));
  const notes=buildPrintNotes(weeks);
  if(notes) bas.appendChild(notes);
  wrap.appendChild(bas);

  return wrap;
}

// Une machine sans aucune affectation sur la période n'est pas imprimée.
function printMachineOccupee(m,weeks){
  const crs=[...(m.creneaux||[]),...getEffectiveCreneaux(m)];
  return weeks.some(ws=>crs.some(cr=>(cr.postes||[]).some(p=>getAssignments(m.code,cr.key,p,ws).length)));
}

// Notes d'équipe qui touchent la période (bouton « Note » du responsable).
function buildPrintNotes(weeks){
  if(typeof prhNotesSemaine!=='function') return null;
  const vues=new Set(), notes=[];
  weeks.forEach(ws=>prhNotesSemaine(ws).forEach(n=>{ if(!vues.has(n.id)){ vues.add(n.id); notes.push(n); } }));
  if(!notes.length) return null;
  const bloc=document.createElement('div');
  bloc.style.cssText='flex:1;font-size:14px;line-height:1.45;color:#000;border-left:1.5px solid #ddd;padding-left:16px;margin-top:30px'; // hex-ok (impression)
  notes.forEach(n=>{
    const p=document.createElement('p');
    p.style.cssText='margin:0 0 8px;white-space:pre-line'+(n.importance==='important'?';font-weight:bold':'');
    if(n.cible_type!=='tous'&&n.cible_libelle){
      const b=document.createElement('b');
      b.textContent=n.cible_libelle+' · ';
      p.appendChild(b);
    }
    p.appendChild(document.createTextNode(n.texte||''));
    bloc.appendChild(p);
  });
  return bloc;
}

function buildPrintCongesList(weeks){
  const section=document.createElement('div');
  
  const title=document.createElement('div');
  title.style.cssText='font-size:14px;font-weight:bold;color:#333;margin-bottom:12px';
  title.textContent='Congés sur la période';
  section.appendChild(title);
  
  // Get date range of displayed weeks
  const firstWeekStart=weekMonday(weeks[0]);
  const lastWeekEnd=new Date(weekMonday(weeks[weeks.length-1]));
  lastWeekEnd.setDate(lastWeekEnd.getDate()+6);
  
  const rangeStart=firstWeekStart.toISOString().split('T')[0];
  const rangeEnd=lastWeekEnd.toISOString().split('T')[0];
  
  // Filter congés that overlap with this range (and not refused)
  const periodConges=S.conges.filter(c=>{
    if(c.statut==='refuse')return false;
    // Une fermeture collective concerne tout le monde : ce n'est pas une absence à signaler.
    if(c.fermeture_id)return false;
    return c.date_debut<=rangeEnd && c.date_fin>=rangeStart;
  });
  
  if(!periodConges.length){
    const emptyMsg=document.createElement('div');
    emptyMsg.style.cssText='font-size:11px;color:#666;font-style:italic';
    emptyMsg.textContent='Aucun congé sur cette période';
    section.appendChild(emptyMsg);
    return section;
  }
  
  // Sort by date start
  periodConges.sort((a,b)=>a.date_debut.localeCompare(b.date_debut));
  
  // Create table for congés
  const table=document.createElement('table');
  table.style.cssText='border-collapse:collapse;font-size:10px';
  
  // Helper for short date format (DD/MM)
  const fmtDateShortFromIso=(iso)=>{
    if(!iso)return'';
    const d=new Date(iso);
    return`${d.getDate().toString().padStart(2,'0')}/${(d.getMonth()+1).toString().padStart(2,'0')}`;
  };

  // Header
  const thead=document.createElement('thead');
  thead.innerHTML=`
    <tr style="background:#f5f5f5">
      <th style="border:1px solid #000;padding:4px 6px;text-align:left;font-weight:bold;width:150px">Employé</th>
      <th style="border:1px solid #000;padding:4px 6px;text-align:left;font-weight:bold;width:70px">Du</th>
      <th style="border:1px solid #000;padding:4px 6px;text-align:left;font-weight:bold;width:70px">Au</th>
      <th style="border:1px solid #000;padding:4px 6px;text-align:center;font-weight:bold;width:50px">Jours</th>
    </tr>
  `;
  table.appendChild(thead);
  
  // Body
  const tbody=document.createElement('tbody');
  periodConges.forEach((c,idx)=>{
    const user=S.personnel.find(p=>p.id===c.user_id);
    const userName=user?user.nom:'Employé #'+c.user_id;
    const bgColor=idx%2===0?'#ffffff':'#f9f9f9';
    
    const tr=document.createElement('tr');
    tr.style.background=bgColor;
    tr.innerHTML=`<td style="border:1px solid #000;padding:4px 6px;width:150px">${escHtml(userName)}</td>
      <td style="border:1px solid #000;padding:4px 6px;width:70px">${fmtDateShortFromIso(c.date_debut)}</td>
      <td style="border:1px solid #000;padding:4px 6px;width:70px">${fmtDateShortFromIso(c.date_fin)}</td>
      <td style="border:1px solid #000;padding:4px 6px;text-align:center;width:50px">${c.nb_jours}j</td>
    `;
    tbody.appendChild(tr);
  });
  table.appendChild(tbody);
  
  section.appendChild(table);
  return section;
}

function getPrenom(userNom){
  return userNom.trim().split(' ')[0];
}
function formatPrintName(a){
  const prenom=getPrenom(a.user_nom);
  const joursVal=joursAffiches(a);
  const lbl=joursToDisplay(joursVal)||((joursVal&63)?'':'absent');
  if(lbl) return prenom+' ('+lbl+')';
  return prenom;
}
function buildPivotTable(machines,weeks,hasMatinAprem){
  const table=document.createElement('table');
  table.className='rh-pivot-table';
  table.style.cssText='border-collapse:collapse;width:100%;margin-bottom:16px';
  
  // Calculate total UNIQUE postes per machine for colspan
  const machineCols=[];
  machines.forEach(m=>{
    const uniquePostes=[];
    const effCr = getEffectiveCreneaux(m);
    effCr.forEach(cr=>{
      cr.postes.forEach(p=>{
        if(!uniquePostes.includes(p))uniquePostes.push(p);
      });
    });
    // Injecter les créneaux effectifs sur la machine pour l'usage downstream
    machineCols.push({machine:m,posteCount:uniquePostes.length,uniquePostes,effCreneaux:effCr});
  });
  
  const thead=document.createElement('thead');
  
  // Couleur grise standard pour DSI, matin, semaines impaires
  const GREY_BG = '#e8e8e8';

  // Row 1: Machine headers with colspan
  const machineRow=document.createElement('tr');
  // Week column - no top/left/right border (first cell), keep bottom - FORCER transparent
  const emptyTh=document.createElement('th');
  emptyTh.style.cssText='border-top:none;border-left:none;border-right:none;border-bottom:1px solid #000;background:transparent!important;font-size:9px;padding:2px 4px;font-weight:bold;min-width:36px';
  emptyTh.rowSpan=hasMatinAprem?2:1;
  machineRow.appendChild(emptyTh);

  if(hasMatinAprem){
    // Creneau column - no top/left border (transparent left to merge with week col), keep bottom/right - FORCER transparent
    const creneauTh=document.createElement('th');
    creneauTh.style.cssText='border-top:none;border-left:1px solid transparent;border-bottom:1px solid #000;border-right:1px solid #000;background:transparent!important;font-size:9px;padding:2px;font-weight:bold;min-width:24px';
    creneauTh.rowSpan=2;
    machineRow.appendChild(creneauTh);
  }

  machineCols.forEach((mc,idx)=>{
    const th=document.createElement('th');
    // Smaller width for RESP and DSI columns
    const isNarrow=['RESP','DSI'].includes(mc.machine.code);
    // Bordure plus épaisse entre machines (3px) sauf première
    const borderLeft=idx===0?'1px':'3px';
    // Taille de police augmentée pour les machines
    th.style.cssText='border-top:1px solid #000;border-bottom:1px solid #000;border-left:'+borderLeft+' solid #000;border-right:1px solid #000;background:#e8e8e8;font-size:12px;padding:4px 6px;font-weight:bold;text-align:center;min-width:'+(isNarrow?'50px':'70px');
    th.colSpan=mc.posteCount;
    th.textContent=mc.machine.label;
    machineRow.appendChild(th);
  });
  thead.appendChild(machineRow);
  
  // Row 2: Poste headers (unique postes only) - only for matin/aprem tables
  if(hasMatinAprem){
    const posteRow=document.createElement('tr');
    machineCols.forEach((mc,midx)=>{
      mc.uniquePostes.forEach((p,pidx)=>{
        const th=document.createElement('th');
        // Bordure plus épaisse à gauche du premier poste de chaque machine (sauf première)
        const isFirstPosteOfMachine=pidx===0;
        const borderLeft=(isFirstPosteOfMachine&&midx>0)?'3px':'1px';
        th.style.cssText='border-top:1px solid #000;border-bottom:1px solid #000;border-left:'+borderLeft+' solid #000;border-right:1px solid #000;background:#e8e8e8;font-size:9px;padding:3px 5px;font-weight:bold';
        th.textContent=POSTE_LABELS[p]||p;
        posteRow.appendChild(th);
      });
    });
    thead.appendChild(posteRow)
  }
  table.appendChild(thead);
  
  const tbody=document.createElement('tbody');
  
  weeks.forEach((ws,weekIdx)=>{
    const wn=ws.split('W')[1];
    const isEvenWeek=weekIdx%2===0;
    
    if(hasMatinAprem){
      // Two rows per week: matin and après-midi
      const creneauxList=[
        {key:'matin',label:'Matin'},
        {key:'aprem',label:'Après-midi'}
      ];
      
      creneauxList.forEach((cr,crIdx)=>{
        const row=document.createElement('tr');
        const isFirstRow=crIdx===0;
        // Matin = gris standard, Aprem = transparent (tableau 2)
        const bgColor=cr.key==='matin'?GREY_BG:'transparent';

        // Week number cell with date details (only on first row, rowspan=2) - left black, right none - dates soulignées - background transparent
        if(isFirstRow){
          const weekCell=document.createElement('td');
          const mon=weekMonday(ws),sun=new Date(mon);sun.setDate(mon.getDate()+6);
          const wn=ws.split('W')[1];
          const weekLabelHtml=`S${wn} · ${fmtDateShort(mon)}–${fmtDateShort(sun)}`;
          weekCell.style.cssText='border-top:none;border-bottom:1px solid #000;border-left:1px solid #000;border-right:none;font-size:8px;padding:1px 2px;background:transparent;font-weight:bold;vertical-align:middle;width:50px;white-space:nowrap;overflow:hidden';
          weekCell.rowSpan=2;
          weekCell.innerHTML=weekLabelHtml;
          row.appendChild(weekCell);
        }

        // Creneau label cell - no top/left border, transparent left to merge with week
        const creneauCell=document.createElement('td');
        creneauCell.style.cssText='border-top:none;border-left:1px solid transparent;border-bottom:1px solid #000;border-right:1px solid #000;font-size:8px;padding:2px;background:'+bgColor+';font-weight:bold;min-width:24px';
        creneauCell.textContent=cr.label;
        row.appendChild(creneauCell);
        
        // Add cells for each machine's unique postes
        machineCols.forEach((mc,midx)=>{
          const m=mc.machine;
          const machineCreneaux=m.creneaux.find(c=>c.key===cr.key);

          if(machineCreneaux){
            // Machine has this creneau (C1, C2) - iterate through UNIQUE postes
            mc.uniquePostes.forEach((poste,pidx)=>{
              const td=document.createElement('td');
              // Bordure plus épaisse à gauche du premier poste de chaque machine (sauf première)
              const borderLeft=(pidx===0&&midx>0)?'3px':'1px';
              // Colonne DSI = gris standard (comme demandé)
              const isDSI=m.code==='DSI';
              const cellBg=isDSI?GREY_BG:bgColor;
              td.style.cssText='border-top:1px solid #000;border-bottom:1px solid #000;border-left:'+borderLeft+' solid #000;border-right:1px solid #000;font-size:9px;padding:3px 5px;min-width:60px;background:'+cellBg;
              // Check if this poste exists in current creneau
              if(machineCreneaux.postes.includes(poste)){
                const ass=getAssignments(m.code,cr.key,poste,ws);
                if(ass.length){
                  if(ass.length===1){
                    const chip=document.createElement('span');
                    chip.style.cssText='display:inline-block;font-size:11px;padding:2px 4px;background:transparent;margin:1px;font-weight:bold;color:#000';
                    chip.textContent=formatPrintName(ass[0]);
                    td.appendChild(chip);
                  }else{
                    const list=document.createElement('div');
                    list.style.cssText='display:flex;flex-direction:column;gap:1px';
                    ass.forEach(a=>{
                      const line=document.createElement('div');
                      line.style.cssText='font-size:10px;line-height:1.2;color:#000;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:bold';
                      line.textContent=formatPrintName(a);
                      list.appendChild(line);
                    });
                    td.appendChild(list);
                  }
                }
              }
              row.appendChild(td);
            });
          }else if(m.creneaux.length===1 && m.creneaux[0].key==='journee' && isFirstRow){
            // DSI-like machine with only journee - merge both rows
            const journeeCr=m.creneaux[0];
            const isDSI=m.code==='DSI';
            journeeCr.postes.forEach((poste,pidx)=>{
              const td=document.createElement('td');
              // Bordure plus épaisse à gauche du premier poste de chaque machine (sauf première)
              const borderLeft=(pidx===0&&midx>0)?'3px':'1px';
              // DSI = gris standard
              const cellBg=isDSI?GREY_BG:bgColor;
              td.style.cssText='border-top:1px solid #000;border-bottom:1px solid #000;border-left:'+borderLeft+' solid #000;border-right:1px solid #000;font-size:9px;padding:3px 5px;min-width:50px;background:'+cellBg+';vertical-align:middle';
              td.rowSpan=2;
              const ass=getAssignments(m.code,'journee',poste,ws);
              if(ass.length){
                if(ass.length===1){
                  const chip=document.createElement('span');
                  chip.style.cssText='display:inline-block;font-size:11px;padding:2px 4px;background:transparent;margin:1px;font-weight:bold;color:#000';
                  chip.textContent=formatPrintName(ass[0]);
                  td.appendChild(chip);
                }else{
                  const list=document.createElement('div');
                  list.style.cssText='display:flex;flex-direction:column;gap:1px';
                  ass.forEach(a=>{
                    const line=document.createElement('div');
                    line.style.cssText='font-size:10px;line-height:1.2;color:#000;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:bold';
                    line.textContent=formatPrintName(a);
                    list.appendChild(line);
                  });
                  td.appendChild(list);
                }
              }
              row.appendChild(td);
            });
          }
          // For journee-only machines on second row: cells were merged, skip
        });
        
        tbody.appendChild(row);
      });
    }else{
      // One row per week (LOG, RESP, REP) - Tableau 1
      const row=document.createElement('tr');
      // Semaines impaires = gris standard, paires = transparent
      const bgColor=isEvenWeek?'transparent':GREY_BG;

      // Week number cell with date details - full black borders - background transparent, dates soulignées
      const weekCell=document.createElement('td');
      const mon=weekMonday(ws),sun=new Date(mon);sun.setDate(mon.getDate()+6);
      const wn=ws.split('W')[1];
      const weekLabelHtml=`S${wn} · ${fmtDateShort(mon)}–${fmtDateShort(sun)}`;
      weekCell.style.cssText='border:1px solid #000;font-size:9px;padding:2px 4px;background:transparent;font-weight:bold;min-width:60px';
      weekCell.innerHTML=weekLabelHtml;
      row.appendChild(weekCell);

      // Add cells for each machine/poste (all use 'journee')
      machines.forEach((m,midx)=>{
        const journeeCr=m.creneaux.find(c=>c.key==='journee');
        if(journeeCr){
          journeeCr.postes.forEach((poste,pidx)=>{
            const td=document.createElement('td');
            // Bordure plus épaisse à gauche du premier poste de chaque machine (sauf première)
            const isFirstPosteOfMachine=pidx===0;
            const borderLeft=(isFirstPosteOfMachine&&midx>0)?'3px':'1px';
            // Smaller width for RESP columns
            const isNarrow=m.code==='RESP';
            // Colonne DSI = gris standard
            const isDSI=m.code==='DSI';
            const cellBg=isDSI?GREY_BG:bgColor;
            td.style.cssText='border-top:1px solid #000;border-bottom:1px solid #000;border-left:'+borderLeft+' solid #000;border-right:1px solid #000;font-size:9px;padding:3px 5px;min-width:'+(isNarrow?'50px':'60px')+';background:'+cellBg;
            const ass=getAssignments(m.code,'journee',poste,ws);
            if(ass.length){
              // Une équipe à la journée tient sur une ligne : noms côte à côte.
              const chip=document.createElement('span');
              chip.style.cssText='display:inline-block;font-size:11px;padding:2px 4px;background:transparent;margin:1px;font-weight:bold;color:#000';
              chip.textContent=ass.map(formatPrintName).join(' · ');
              td.appendChild(chip);
            }
            row.appendChild(td);
          });
        }
      });

      tbody.appendChild(row);
    }
  });
  
  table.appendChild(tbody);
  return table;
}

function userCongesThisWeekForUser(userId,ws){
  if(!userId)return[];
  const mon=weekMonday(ws);
  const sun=new Date(mon);sun.setDate(mon.getDate()+6);
  const monS=mon.toISOString().split('T')[0];
  const sunS=sun.toISOString().split('T')[0];
  return S.conges.filter(c=>c.user_id===userId&&c.statut!=='refuse'&&c.date_debut<=sunS&&c.date_fin>=monS);
}
function printConges(){
  document.querySelectorAll('.rh-section').forEach(s=>s.classList.remove('print-target'));
  document.querySelectorAll('.rh-conges-wrap .rh-section').forEach(s=>s.classList.add('print-target'));
  if(window.RhImpression&&RhImpression.estPwaIos()){
    const copie=document.createElement('div');
    document.querySelectorAll('.rh-conges-wrap .rh-section').forEach(s=>copie.appendChild(s.cloneNode(true)));
    RhImpression.versPdf(copie,'Conges-'+S.annee+'.pdf',toast,true);
    return;
  }
  window.print();
}

// ─── Guides in-app Planning RH (moteur partagé mysifa_guides.js) ───
const PLANNINGRH_GUIDES = {
  'planningrh-overview': { steps: [
    {
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>`,
      title: 'Planning RH',
      body: `Planning RH gère <strong>l'affectation du personnel</strong> et les <strong>congés</strong>. Deux vues en haut — <span class="mguide-tag">Atelier</span> et <span class="mguide-tag">RH</span> — chacune avec ses onglets <span class="mguide-hl">Planning</span> et <span class="mguide-hl">Congés</span>. La vue RH n'apparaît que pour les profils habilités.`,
      extra: `<div class="mguide-tasks"><div class="mguide-svc"><div class="mguide-svc-hd"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>Ce que vous pouvez faire ici</div><ul class="mguide-svc-list"><li>Affecter le personnel aux postes, semaine par semaine.</li><li>Enregistrer et valider les demandes de congés.</li><li>Ajuster les soldes de congés par employé.</li></ul></div></div>`
    },
    {
      title: 'Grille, congés et soldes',
      body: `Dans <strong>Atelier › Planning</strong>, cliquez une cellule pour affecter une personne à un poste. Dans <strong>Congés</strong>, validez ou refusez les demandes — un congé validé se répercute sur le planning et le solde. La <strong>vue RH</strong> réunit les soldes de tous les services. Chaque employé, lui, voit sa propre semaine en lecture seule.`,
      illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
        <rect x="8" y="12" width="150" height="28" rx="8" fill="var(--bg)" stroke="var(--border)"/>
        <rect x="12" y="16" width="71" height="20" rx="6" fill="var(--accent)"/><text x="47" y="30" font-size="9" fill="#fff" font-weight="700" text-anchor="middle">Atelier</text>
        <text x="120" y="30" font-size="9" fill="var(--text2)" text-anchor="middle">RH</text>
        <rect x="166" y="12" width="80" height="28" rx="6" fill="var(--accent-bg)" stroke="var(--accent)"/><text x="206" y="30" font-size="9" fill="var(--accent)" text-anchor="middle" font-weight="700">Planning</text>
        <rect x="250" y="12" width="80" height="28" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="290" y="30" font-size="9" fill="var(--text2)" text-anchor="middle">Congés</text>
        <g font-size="8">
          <rect x="8" y="50" width="46" height="18" rx="4" fill="var(--bg)" stroke="var(--border)"/><text x="12" y="63" fill="var(--muted)">Poste</text>
          <text x="80" y="63" fill="var(--muted)" text-anchor="middle">S12</text><text x="140" y="63" fill="var(--muted)" text-anchor="middle">S13</text><text x="200" y="63" fill="var(--muted)" text-anchor="middle">S14</text>
          <rect x="8" y="70" width="46" height="24" rx="4" fill="var(--bg)" stroke="var(--border)"/><text x="12" y="85" fill="var(--text2)">Cohésio 1</text>
          <rect x="58" y="70" width="52" height="24" rx="4" fill="var(--accent-bg)" stroke="var(--accent)"/><text x="84" y="85" fill="var(--accent)" text-anchor="middle" font-weight="700">Dupont</text>
          <rect x="116" y="70" width="52" height="24" rx="4" fill="var(--accent-bg)" stroke="var(--accent)"/><text x="142" y="85" fill="var(--accent)" text-anchor="middle" font-weight="700">Dupont</text>
          <rect x="174" y="70" width="52" height="24" rx="4" fill="var(--bg)" stroke="var(--border)"/>
        </g>
        <rect x="8" y="104" width="324" height="20" rx="5" fill="var(--bg)" stroke="var(--border)"/><text x="16" y="118" font-size="9" fill="var(--muted)">Vue RH · soldes tous services</text>
        <g font-size="8"><rect x="8" y="128" width="324" height="18" rx="4" fill="var(--card)" stroke="var(--border)"/><text x="16" y="141" fill="var(--text)">Dupont · Fabrication</text><text x="316" y="141" fill="var(--accent)" text-anchor="end" font-weight="700">restant 12</text>
        <rect x="8" y="150" width="324" height="18" rx="4" fill="var(--card)" stroke="var(--border)"/><text x="16" y="163" fill="var(--text)">Martin · Logistique</text><text x="316" y="163" fill="var(--accent)" text-anchor="end" font-weight="700">restant 18</text></g>
      </svg>`
    }
  ]},

  'planningrh-operator': { steps: [
    {
      icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>`,
      title: 'Ma semaine',
      body: `Cette vue vous montre <strong>votre planning</strong> : les postes et créneaux sur lesquels vous êtes affecté. Elle est en <span class="mguide-hl">lecture seule</span> — seules les personnes habilitées modifient l'affectation.`,
      extra: `<div class="mguide-tasks"><div class="mguide-svc"><div class="mguide-svc-hd"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>Ce que vous pouvez faire</div><ul class="mguide-svc-list"><li>Voir votre affectation de la semaine.</li><li>Naviguer d'une semaine à l'autre.</li><li>Vérifier vos créneaux avant de venir.</li></ul></div></div>`
    },
    {
      title: 'Naviguer entre les semaines',
      body: `Utilisez les flèches <span class="mguide-tag">‹</span> <span class="mguide-tag">›</span> pour passer d'une semaine à l'autre, et <span class="mguide-hl">Aujourd'hui</span> pour revenir à la semaine en cours. Le sélecteur <span class="mguide-tag">1 / 2 sem.</span> élargit l'affichage.`,
      illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
        <rect x="70" y="16" width="24" height="24" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="82" y="33" font-size="13" fill="var(--text2)" text-anchor="middle">‹</text>
        <rect x="100" y="16" width="90" height="24" rx="6" fill="var(--accent-bg)" stroke="var(--accent)"/><text x="145" y="32" font-size="10" fill="var(--accent)" text-anchor="middle" font-weight="700">Aujourd'hui</text>
        <rect x="196" y="16" width="24" height="24" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="208" y="33" font-size="13" fill="var(--text2)" text-anchor="middle">›</text>
        <rect x="234" y="16" width="44" height="24" rx="6" fill="var(--accent)"/><text x="256" y="32" font-size="9" fill="#fff" text-anchor="middle" font-weight="700">1 sem.</text>
        <rect x="282" y="16" width="30" height="24" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="297" y="32" font-size="9" fill="var(--text2)" text-anchor="middle">2</text>
        <rect x="40" y="56" width="260" height="100" rx="10" fill="var(--card)" stroke="var(--border)"/>
        <text x="56" y="80" font-size="11" fill="var(--text)" font-weight="800">Semaine 12 · 16 – 22 mars</text>
        <text x="56" y="108" font-size="10" fill="var(--muted)">Votre affectation s'affiche ici,</text>
        <text x="56" y="126" font-size="10" fill="var(--muted)">jour par jour.</text>
      </svg>`
    },
    {
      title: 'Lire votre affectation',
      body: `Chaque bloc indique le <strong>poste</strong> et le <strong>créneau</strong> où vous êtes attendu (journée ou équipe). Si une case est vide, vous n'êtes pas planifié ce jour-là. En cas d'erreur, signalez-le à votre responsable.`,
      illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
        <g font-size="9">
          <text x="46" y="24" fill="var(--muted)" text-anchor="middle">Lun</text><text x="110" y="24" fill="var(--muted)" text-anchor="middle">Mar</text><text x="174" y="24" fill="var(--muted)" text-anchor="middle">Mer</text><text x="238" y="24" fill="var(--muted)" text-anchor="middle">Jeu</text><text x="300" y="24" fill="var(--muted)" text-anchor="middle">Ven</text>
        </g>
        <rect x="16" y="34" width="60" height="70" rx="8" fill="var(--accent-bg)" stroke="var(--accent)"/>
        <text x="46" y="62" font-size="9" fill="var(--accent)" text-anchor="middle" font-weight="700">Cohésio 1</text>
        <text x="46" y="78" font-size="8" fill="var(--accent)" text-anchor="middle">Matin</text>
        <rect x="80" y="34" width="60" height="70" rx="8" fill="var(--accent-bg)" stroke="var(--accent)"/>
        <text x="110" y="62" font-size="9" fill="var(--accent)" text-anchor="middle" font-weight="700">Cohésio 1</text>
        <text x="110" y="78" font-size="8" fill="var(--accent)" text-anchor="middle">Matin</text>
        <rect x="144" y="34" width="60" height="70" rx="8" fill="var(--bg)" stroke="var(--border)" stroke-dasharray="4 3"/>
        <text x="174" y="72" font-size="8" fill="var(--muted)" text-anchor="middle">—</text>
        <rect x="208" y="34" width="60" height="70" rx="8" fill="rgba(52,211,153,.15)" stroke="var(--ok,#34d399)"/>
        <text x="238" y="62" font-size="9" fill="var(--ok,#34d399)" text-anchor="middle" font-weight="700">DSI</text>
        <text x="238" y="78" font-size="8" fill="var(--ok,#34d399)" text-anchor="middle">Journée</text>
        <rect x="272" y="34" width="56" height="70" rx="8" fill="var(--bg)" stroke="var(--border)" stroke-dasharray="4 3"/>
        <text x="300" y="72" font-size="8" fill="var(--muted)" text-anchor="middle">—</text>
        <text x="16" y="130" font-size="10" fill="var(--muted)">Case vide = non planifié ce jour-là.</text>
      </svg>`
    }
  ]}
};

function initPlanningRhGuides(){
  try{
    if(!window.MySifaGuides) return;
    MySifaGuides.configure({role:(window.__MYSIFA_ROLE__||'')});
    MySifaGuides.registerMany(PLANNINGRH_GUIDES);
    MySifaGuides.boot().then(function(){
      var isOperator = S.user && !S.isEditor && !S.isReadOnlyAdmin;
      MySifaGuides.autoOpen(isOperator ? 'planningrh-operator' : 'planningrh-overview');
    });
  }catch(e){}
}

// ── Init ───────────────────────────────────────────────
// Pied commun : la bascule de thème re-rend la page comme l'ancien bouton ;
// support et déconnexion gardent le comportement par défaut du composant.
if(window.MySifaSidebar)MySifaSidebar.configure({onTheme:render});
(async()=>{
  await loadMe();
  if(S.view==='rh'){ S.tab='conges'; }
  var _initPrhTab=_readPrhTab(); if(_initPrhTab!=='planning'){S.tab=_initPrhTab;}
  // Motifs d'absence (libellés des congés) et demandes (planning_rh_demandes.js).
  try{ await prhChargerMotifs(); }catch(e){}
  try{ prhCompterAValider(); }catch(e){}
  if(S.isEditor || S.isReadOnlyAdmin)S.viewRange=2; else S.viewRange=1;
  // Adresse : vue, onglet, semaine, horizon, détail, année (planning_rh_url.js).
  try{ if(typeof prhLireUrl==='function') prhLireUrl(false); }catch(e){}
  // Compte sans planning ni gestion des congés : seulement ses demandes.
  if(prhDemandesSeules()){
    S.tab='demandes'; render();
    try{ if(typeof prhDemarrerUrl==='function') await prhDemarrerUrl(); }catch(e){}
    return;
  }
  if(S.view!=='rh'){ await loadMachines(); }
  await loadData();
  if(S.tab==='conges')await loadSoldes();
  try{ if(typeof prhDemarrerUrl==='function') await prhDemarrerUrl(); }catch(e){}
  try{ initPlanningRhGuides(); }catch(e){}
})();
window.addEventListener('hashchange',function(){try{setTab(_readPrhTab(),{silent:true});}catch(e){}});
</script>
<script src="/static/mysifa_impersonate.js?v=3"></script>
</body>
</html>"""

# Version des assets : le lien vers static/mysifa_theme.css doit changer
# d'URL à chaque version, sinon un navigateur qui a le fichier en cache
# depuis l'ancien régime (max-age=86400) continue de servir une feuille
# de style sans les tokens de couleur — la page s'affiche en noir et blanc.
PLANNING_RH_HTML = PLANNING_RH_HTML.replace("__V_LABEL__", "v" + APP_VERSION)
# Jours fériés nationaux pour le calcul des jours ouvrés côté navigateur
# (même source que le serveur : config.FERIES_NATIONAUX_FR).
PLANNING_RH_HTML = PLANNING_RH_HTML.replace(
    "__PRH_FERIES__",
    _json.dumps({d: lib for annee in FERIES_NATIONAUX_FR.values() for d, lib in annee}, ensure_ascii=False),
)
