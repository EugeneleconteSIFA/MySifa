"""MyExpé — assets CSS/JS (injectés dans app/web/html.py). Pas de route FastAPI ici."""
import json

from config import DEPART_DOCUMENT_TAILLE_MAX, DEPART_TYPES_DOCUMENT, EXPE_DEVIS_PAYS_DEFAUT
from app.services.expe_destination import code_pays_defaut, pays_destination
from app.web.expe_france_delais_data import DELAIS_FRANCE_JSON
from app.web.expe_france_map_svg import (
    EXPE_FRANCE_SVG_MARKUP,
    EXPE_FRANCE_REGIONS_SVG_MARKUP,
)

EXPE_TRANSPORTEURS_CSS = r"""
/* ── MyExpé — transporteurs ── */
.expe-trp-panel .btn,.expe-trp-modal .btn,.expe-trp-panel .btn-accent,.expe-trp-modal .btn-accent{margin-top:0;border-radius:10px;padding:10px 18px;font-weight:700}
.btn-accent{background:var(--accent);color:var(--bg);border:none;border-radius:10px;padding:10px 18px;font-size:13px;font-weight:700;
  cursor:pointer;font-family:inherit;transition:filter .15s}
.btn-accent:hover:not(:disabled){filter:brightness(1.05)}
.btn-accent:disabled{opacity:.5;cursor:not-allowed}

.expe-trp-overlay{position:fixed;inset:0;background:color-mix(in srgb,var(--bg) 55%,transparent);z-index:11500;
  opacity:0;pointer-events:none;transition:opacity .2s}
.expe-trp-overlay.open{opacity:1;pointer-events:auto}
.expe-trp-panel{position:fixed;top:0;right:0;bottom:0;width:min(720px,100vw);max-width:100%;
  background:var(--card);border-left:1px solid var(--border);z-index:11501;display:flex;flex-direction:column;
  transform:translateX(105%);transition:transform .22s ease;box-shadow:-12px 0 40px color-mix(in srgb,var(--bg) 80%,transparent)}
.expe-trp-panel.open{transform:translateX(0)}
.expe-trp-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:16px 18px;border-bottom:1px solid var(--border);flex-shrink:0}
.expe-trp-head h2{font-size:15px;font-weight:800;color:var(--text);margin:0;flex:1;min-width:120px}
.expe-trp-search{flex:1;min-width:180px;max-width:320px;padding:12px 16px;background:var(--bg);border:1px solid var(--border);
  border-radius:10px;color:var(--text);font-size:14px;font-family:inherit;outline:none}
.expe-trp-search:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 12%,transparent)}
.expe-trp-body{flex:1;overflow-y:auto;padding:14px 18px 24px}
.expe-trp-close{padding:8px 10px;border-radius:10px;border:1px solid var(--border);background:transparent;color:var(--text2);
  cursor:pointer;display:inline-flex;align-items:center;justify-content:center}
.expe-trp-close:hover{border-color:var(--accent);color:var(--accent)}

.expe-trp-table-wrap{overflow-x:auto;border:1px solid var(--border);border-radius:12px;background:var(--card)}
.expe-trp-table-wrap table.table-std{margin:0}
.expe-trp-table-wrap table.table-std td{vertical-align:middle}
.expe-trp-row-inactive td{opacity:.55}
.expe-trp-name{font-size:13px;font-weight:800;color:var(--text);line-height:1.3;white-space:nowrap}
.expe-trp-actions{display:inline-flex;align-items:center;gap:4px;flex-shrink:0}
.expe-trp-cell-badges{display:flex;flex-wrap:wrap;gap:4px;align-items:center}
.expe-trp-zone{font-size:10px;font-weight:700;padding:2px 7px;border-radius:6px;background:var(--accent-bg);
  color:var(--accent);border:1px solid color-mix(in srgb,var(--accent) 28%,transparent);letter-spacing:.2px;white-space:nowrap}
.expe-trp-contact-col{display:flex;flex-direction:column;gap:4px;font-size:12px;color:var(--text2);
  line-height:1.45;min-width:240px;max-width:340px}
.expe-trp-contact-line{display:flex;align-items:center;gap:6px;min-width:0;color:var(--text2);
  text-decoration:none}
.expe-trp-contact-line svg{flex-shrink:0;color:var(--muted)}
.expe-trp-contact-line .lbl{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
  color:inherit}
/* Une adresse email ne se tronque jamais : une adresse coupée ne sert à rien.
   Trop longue pour la colonne, elle passe à la ligne, de préférence avant le
   « @ » (<wbr>), sinon n'importe où. */
.expe-trp-contact-email-row{align-items:flex-start}
.expe-trp-contact-email-row svg{margin-top:3px}
.expe-trp-contact-email-row .lbl{white-space:normal;overflow:visible;text-overflow:clip;
  overflow-wrap:anywhere;line-height:1.35}
.expe-trp-contact-line.tel-link{color:var(--text2)}
.expe-trp-contact-line.tel-link:hover{color:var(--accent)}
.expe-trp-contact-line.tel-link:hover svg{color:var(--accent)}
.expe-trp-contact-line .lbl.tel{font-variant-numeric:tabular-nums;font-family:ui-monospace,SFMono-Regular,monospace;
  font-size:11.5px;color:var(--text)}
.expe-trp-contact-line a.lbl{color:var(--accent);font-weight:600}
.expe-trp-contact-line a.lbl:hover{text-decoration:underline}
.expe-trp-emails-badge{flex-shrink:0;font-size:10px;font-weight:700;padding:1px 6px;border-radius:5px;
  background:var(--accent-bg);color:var(--accent);border:1px solid color-mix(in srgb,var(--accent) 28%,transparent);
  letter-spacing:.2px}
.expe-trp-portail-chip{display:inline-flex;align-items:center;gap:5px;padding:3px 8px;border-radius:6px;
  background:color-mix(in srgb,var(--accent) 14%,transparent);
  border:1px solid color-mix(in srgb,var(--accent) 38%,transparent);
  color:var(--accent);font-size:11px;font-weight:700;text-decoration:none;letter-spacing:.2px;
  max-width:100%;overflow:hidden}
.expe-trp-portail-chip:hover{background:color-mix(in srgb,var(--accent) 22%,transparent);text-decoration:none}
.expe-trp-portail-chip svg{flex-shrink:0}
.expe-trp-portail-chip .lbl{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
/* Mini-actions : masquées au repos pour laisser lire le contact, révélées au survol de la ligne. */
.expe-trp-contact-acts{display:flex;gap:4px;margin-top:2px;flex-wrap:nowrap;height:24px;
  opacity:0;pointer-events:none;transition:opacity .12s}
tr:hover .expe-trp-contact-acts,
.expe-trp-contact-acts:focus-within{opacity:1;pointer-events:auto}
@media (hover:none){.expe-trp-contact-acts{opacity:1;pointer-events:auto}}
.expe-trp-act{display:inline-flex;align-items:center;justify-content:center;width:24px;height:24px;
  border:1px solid var(--border);background:var(--card);color:var(--muted);border-radius:6px;
  cursor:pointer;padding:0;text-decoration:none;transition:border-color .12s,color .12s,background .12s}
.expe-trp-act:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg);text-decoration:none}
.expe-trp-act svg{display:block}
.expe-trp-tarif a{color:var(--accent);font-weight:600;text-decoration:none;font-size:12px;display:inline-flex;align-items:center;gap:5px}
.expe-trp-tarif a:hover{text-decoration:underline}
.expe-trp-badge-inactif{font-size:10px;font-weight:700;padding:2px 7px;border-radius:6px;background:color-mix(in srgb,var(--muted) 18%,transparent);
  color:var(--muted);border:1px solid var(--border);margin-left:8px;vertical-align:middle}
.expe-trp-empty{padding:24px;text-align:center;color:var(--muted);font-size:13px}
.expe-trp-page-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:14px}
.expe-trp-page-head .expe-trp-search{flex:1;min-width:200px;max-width:400px}
/* Liste à gauche, fiche à droite (17/12/2026) */
.expe-trp-split{display:grid;grid-template-columns:minmax(260px,320px) minmax(0,1fr);gap:16px;align-items:start;margin-bottom:16px}
@media(max-width:1000px){.expe-trp-split{grid-template-columns:1fr}}
.expe-trp-volet{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:12px;display:flex;flex-direction:column;gap:10px;
  position:sticky;top:12px;max-height:calc(100vh - 120px)}
@media(max-width:1000px){.expe-trp-volet{position:static;max-height:none}}
.expe-trp-volet-head{display:flex;gap:8px;align-items:center}
.expe-trp-volet-head .expe-trp-search{flex:1;min-width:0;background:var(--card)}
.expe-trp-volet-head .btn{padding:9px 12px;white-space:nowrap}
.expe-trp-filtres{display:flex;gap:6px;flex-wrap:wrap}
.expe-trp-filtre{font:inherit;font-size:12px;font-weight:600;padding:4px 10px;border-radius:999px;background:var(--bg);color:var(--text2);border:1px solid var(--border);cursor:pointer}
.expe-trp-filtre:hover{border-color:var(--accent)}
.expe-trp-filtre.active{background:var(--accent-bg);color:var(--accent);border-color:var(--accent)}
.expe-trp-filtre-n{color:var(--muted);margin-left:5px;font-weight:500}
.expe-trp-filtre.active .expe-trp-filtre-n{color:inherit}
.expe-trp-lignes{display:flex;flex-direction:column;gap:2px;overflow:auto;min-height:0;margin:0 -4px;padding:0 4px}
.expe-trp-li{display:flex;align-items:center;gap:10px;width:100%;text-align:left;font:inherit;padding:9px 10px;border-radius:10px;
  border:1px solid transparent;background:var(--card);color:var(--text);cursor:pointer}
.expe-trp-li:hover{background:var(--bg)}
.expe-trp-li.sel{background:var(--accent-bg);border-color:var(--accent)}
.expe-trp-li.inactif .expe-trp-li-txt,.expe-trp-li.inactif .expe-trp-li-dot{opacity:.55}
.expe-trp-li-dot{width:10px;height:10px;border-radius:50%;flex:none}
.expe-trp-li-txt{flex:1;min-width:0;display:flex;flex-direction:column;gap:1px}
.expe-trp-li-nom{font-weight:700;font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.expe-trp-li-sub{font-size:12px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.expe-trp-li.sel .expe-trp-li-sub{color:var(--accent)}
.expe-trp-detail{min-width:0;display:flex;flex-direction:column;gap:14px}
.expe-trp-vide{background:var(--card);border:1px dashed var(--border);border-radius:12px;padding:48px 20px;text-align:center;color:var(--muted);font-size:13px}
.expe-trp-fh{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:16px 18px;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.expe-trp-fh-pastille{width:40px;height:40px;border-radius:10px;flex:none;border:1px solid var(--border)}
.expe-trp-fh-id{flex:1;min-width:200px}
.expe-trp-fh-id h2{margin:0;font-size:19px;font-weight:800;color:var(--text)}
.expe-trp-chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}
.expe-trp-chip{font-size:12px;font-weight:600;padding:3px 10px;border-radius:999px;background:var(--bg);color:var(--text2);border:1px solid var(--border)}
.expe-trp-chip.ac{background:var(--accent-bg);color:var(--accent);border-color:var(--accent)}
.expe-trp-fh-note{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--muted)}
.expe-trp-fh-actions{display:flex;gap:8px;align-items:center}
.expe-trp-btn-sec{background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:10px;padding:8px 14px;font-weight:700;font-size:13px;cursor:pointer}
.expe-trp-btn-sec:hover{border-color:var(--accent);color:var(--accent)}
.expe-trp-btn-petit{padding:5px 12px;font-size:12px}
.expe-trp-btn-icone{padding:7px 9px;display:inline-flex;align-items:center}
.expe-trp-detail>.expe-trp-tabs{margin-bottom:0}
.expe-trp-fiche-grille{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:start}
@media(max-width:1280px){.expe-trp-fiche-grille{grid-template-columns:1fr}}
.expe-trp-fc{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:16px 18px;min-width:0}
.expe-trp-fc.edition{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-bg)}
.expe-trp-fc-head{display:flex;align-items:center;gap:10px;margin-bottom:12px;min-height:28px}
.expe-trp-fc-head h3{flex:1;margin:0;font-size:15px;font-weight:700;color:var(--text)}
.expe-trp-fc .expe-trp-sec{margin-bottom:0}
.expe-trp-fc .expe-trp-sec>.expe-trp-sec-title{display:none}
.expe-trp-fc .expe-trp-field input,.expe-trp-fc .expe-trp-field select{background:var(--card)}
.expe-trp-kv{display:grid;grid-template-columns:130px minmax(0,1fr);gap:9px 14px;font-size:13px;margin:0;align-items:baseline}
.expe-trp-kv dt{color:var(--muted)}
.expe-trp-kv dd{margin:0;color:var(--text);overflow-wrap:anywhere}
.expe-trp-kv a,.expe-trp-fc a{color:var(--accent);text-decoration:none}
.expe-trp-kv a:hover,.expe-trp-fc a:hover{text-decoration:underline}
.expe-trp-volet-head .btn-accent{color:white}
.expe-trp-liste-v{display:flex;flex-direction:column;gap:3px}
.expe-trp-muted{color:var(--muted)}
.expe-trp-alerte{color:var(--warn);font-weight:600;cursor:help}
.expe-trp-fc-actions{display:flex;gap:8px;justify-content:flex-end;margin-top:14px;padding-top:12px;border-top:1px solid var(--border)}
.expe-trp-panneau-onglet{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:16px 18px;min-width:0;overflow-x:auto}
.expe-trp-svc{font-size:10px;font-weight:700;padding:2px 7px;border-radius:6px;background:var(--bg);border:1px solid var(--border);color:var(--text2);white-space:nowrap}
.expe-trp-portail{display:inline-flex;align-items:center;gap:5px;font-size:12px;font-weight:600;color:var(--accent);text-decoration:none}
.expe-trp-portail:hover{text-decoration:underline}
.expe-trp-num{font-variant-numeric:tabular-nums;font-family:ui-monospace,SFMono-Regular,monospace;font-size:12px}

.expe-trp-modal-overlay{position:fixed;inset:0;background:color-mix(in srgb,var(--bg) 60%,transparent);z-index:12000;
  display:flex;align-items:center;justify-content:center;padding:16px}
.expe-trp-modal{width:100%;max-width:560px;max-height:min(92vh,900px);overflow:auto;background:var(--card);
  border:1px solid var(--border);border-radius:12px;padding:18px 18px 16px;position:relative}
.expe-trp-modal h3{font-size:15px;font-weight:800;margin:0 0 14px;color:var(--text)}
.expe-trp-sec{margin-bottom:16px}
.expe-trp-sec-title{font-size:11px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;margin-bottom:10px}
.expe-trp-field{margin-bottom:10px}
.expe-trp-field label{display:block;font-size:10px;font-weight:700;color:var(--muted);text-transform:uppercase;
  letter-spacing:.5px;margin-bottom:6px}
.expe-trp-field input[type="text"],.expe-trp-field input[type="email"],.expe-trp-field input[type="tel"],
.expe-trp-field input[type="number"]{width:100%;padding:12px 16px;background:var(--card);border:1px solid var(--border);
  border-radius:10px;color:var(--text);font-size:14px;font-family:inherit;outline:none}
.expe-trp-field input:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 12%,transparent)}
.expe-trp-checks{display:flex;flex-direction:column;gap:8px}
.expe-trp-check{display:flex;align-items:center;gap:10px;font-size:13px;color:var(--text);cursor:pointer}
.expe-trp-check input{width:16px;height:16px;accent-color:var(--accent)}
.expe-trp-drop{border:2px dashed var(--border);border-radius:12px;padding:20px;text-align:center;background:var(--bg);
  cursor:pointer;transition:border-color .15s,background .15s}
.expe-trp-drop:hover,.expe-trp-drop.drag{border-color:var(--accent);background:var(--accent-bg)}
.expe-trp-drop-hint{font-size:12px;color:var(--muted);margin-top:6px;line-height:1.5}
.expe-trp-tarif-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:8px}
.expe-trp-modal-actions{display:flex;gap:10px;justify-content:flex-end;margin-top:16px;padding-top:14px;border-top:1px solid var(--border)}
.expe-trp-tabs{display:flex;gap:6px;margin-bottom:14px;border-bottom:1px solid var(--border)}
.expe-trp-tab{padding:8px 14px;font-size:12px;font-weight:700;color:var(--muted);background:transparent;border:none;border-bottom:2px solid transparent;cursor:pointer}
.expe-trp-tab.active{color:var(--accent);border-bottom-color:var(--accent);background:var(--accent-bg)}
.expe-trp-tarif-banner{display:flex;flex-wrap:wrap;align-items:center;gap:10px;padding:12px 14px;background:color-mix(in srgb,var(--warn) 12%,transparent);border:1px solid color-mix(in srgb,var(--warn) 35%,transparent);border-radius:10px;margin-bottom:12px;font-size:13px;color:var(--text2)}
.expe-trp-tarif-actions{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}
.expe-trp-tarif-sec{margin-bottom:18px}
.expe-trp-tarif-sec-h{display:flex;align-items:center;gap:8px;font-size:11px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px}
.expe-trp-badge-actif{font-size:10px;font-weight:700;padding:2px 8px;border-radius:6px;background:color-mix(in srgb,var(--success) 15%,transparent);color:var(--success)}
.expe-trp-tarif-table-wrap{overflow-x:auto;border:1px solid var(--border);border-radius:10px}
.expe-trp-tarif-table-wrap table.table-std{margin:0;font-size:12px}
.expe-trp-tarif-table-wrap table.table-std th,.expe-trp-tarif-table-wrap table.table-std td{padding:8px 10px}
/* Grilles tarifaires (onglet Tarifs) */
.expe-grille-aide{margin:-6px 0 14px;font-size:12px;color:var(--muted);line-height:1.45}
.expe-grille-vide{color:var(--muted);font-size:13px;margin:0;padding:6px 0}
.expe-grille-liste{display:flex;flex-direction:column;gap:10px}
.expe-grille-carte{border:1px solid var(--border);border-radius:12px;padding:12px 14px;background:var(--card)}
.expe-grille-carte.brouillon{border-color:color-mix(in srgb,var(--warn) 45%,var(--border))}
.expe-grille-carte.archivee{opacity:.75}
.expe-grille-tete{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.expe-grille-titre{font-weight:700;font-size:13.5px;color:var(--text)}
.expe-grille-statut{font-size:10px;font-weight:700;padding:2px 8px;border-radius:6px;letter-spacing:.3px;text-transform:uppercase}
.expe-grille-statut.active{background:color-mix(in srgb,var(--success) 15%,transparent);color:var(--success)}
.expe-grille-statut.brouillon{background:color-mix(in srgb,var(--warn) 15%,transparent);color:var(--warn)}
.expe-grille-carte.programmee{border-color:color-mix(in srgb,var(--accent) 45%,var(--border))}
.expe-grille-statut.programmee{background:var(--accent-bg);color:var(--accent)}
.expe-revalo{border:1px solid var(--accent);border-radius:12px;padding:12px 14px;background:var(--card);margin-bottom:14px}
.expe-revalo-ligne{display:flex;flex-wrap:wrap;align-items:flex-end;gap:12px}
.expe-revalo label{display:flex;flex-direction:column;gap:4px;font-size:11px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.5px}
.expe-revalo input[type=number],.expe-revalo input[type=date]{background:var(--card);border:1px solid var(--border);border-radius:8px;
  padding:7px 10px;color:var(--text);font-size:13px}
.expe-revalo input[type=number]{width:90px}
.expe-revalo input:focus{outline:none;border-color:var(--accent)}
.expe-revalo-coches{display:flex;flex-direction:column;gap:6px;margin-top:12px}
.expe-revalo .expe-revalo-coche{flex-direction:row;align-items:center;gap:8px;font-size:12.5px;font-weight:400;
  color:var(--text2);text-transform:none;letter-spacing:0;cursor:pointer}
.expe-revalo-btn{background:var(--bg);border:1px solid var(--border);color:var(--text2)}
.expe-revalo-btn:hover:not(:disabled){border-color:var(--accent);color:var(--accent)}
.expe-revalo-btn.on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
.expe-revalo-btn:disabled{opacity:.45;cursor:default}
.expe-revalo-acts{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.expe-grille-statut.archivee{background:color-mix(in srgb,var(--muted) 18%,transparent);color:var(--muted)}
.expe-grille-meta{font-size:12px;color:var(--muted);margin-top:4px;overflow-wrap:anywhere}
.expe-grille-comp{font-size:12.5px;color:var(--text2);margin-top:6px;font-weight:600}
.expe-grille-acts{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:10px}
.expe-grille-btn{border:1px solid var(--border);background:var(--bg);color:var(--text2);border-radius:8px;
  padding:6px 12px;font-size:12px;font-weight:700;cursor:pointer;transition:background .12s,border-color .12s,color .12s}
.expe-grille-btn:hover:not(:disabled){background:var(--card);border-color:var(--accent);color:var(--accent)}
.expe-grille-btn:disabled{opacity:.45;cursor:default}
.expe-grille-btn.on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
.expe-grille-btn.danger:hover:not(:disabled){border-color:var(--danger);color:var(--danger)}
.expe-grille-cta{padding:6px 14px;font-size:12px}
.expe-grille-select{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:5px 8px;
  font-size:12px;color:var(--text)}
.expe-grille-vue{margin-top:12px}
.expe-grille-q{width:100%;max-width:320px;box-sizing:border-box;background:var(--card);border:1px solid var(--border);
  border-radius:10px;padding:8px 12px;font-size:13px;color:var(--text);margin-bottom:10px}
.expe-grille-q:focus{outline:none;border-color:var(--accent)}
.expe-grille-scroll{max-height:420px;overflow:auto}
.expe-grille-table th{position:sticky;top:0;background:var(--card);z-index:1;text-align:right;white-space:nowrap}
.expe-grille-table td{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.expe-grille-table th.expe-grille-zone,.expe-grille-table td.expe-grille-zone{text-align:left;position:sticky;left:0;
  background:var(--card);font-weight:700;z-index:2}
.expe-grille-unite{display:block;font-size:9px;font-weight:600;text-transform:none;letter-spacing:0;color:var(--muted)}
.expe-grille-nc{color:var(--muted)}
.expe-grille-ecart{display:block;font-size:10px;font-weight:700}
.expe-grille-ecart.up{color:var(--danger)}
.expe-grille-ecart.down{color:var(--success)}
.expe-grille-ecart.eq{color:var(--muted)}
.expe-grille-pages{display:flex;align-items:center;gap:8px;margin-top:8px;font-size:12px;color:var(--muted)}
.expe-grille-pages span{margin-right:auto}

/* ── Portail séparé + multi-emails (modal transporteur) ── */
.expe-trp-portail-inp-wrap{display:flex;gap:8px;align-items:stretch;width:100%}
.expe-trp-portail-inp-wrap input[type="url"]{flex:1;padding:12px 16px;background:var(--bg);border:1px solid var(--border);
  border-radius:10px;color:var(--text);font-size:14px;font-family:inherit;outline:none}
.expe-trp-portail-inp-wrap input[type="url"]:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 12%,transparent)}
.expe-trp-portail-open{display:inline-flex;align-items:center;gap:5px;padding:10px 14px !important;border:1px solid var(--border);
  border-radius:10px;background:var(--card);color:var(--text2);font-size:12px;font-weight:600;text-decoration:none;
  white-space:nowrap}
.expe-trp-portail-open:hover{border-color:var(--accent);color:var(--accent);text-decoration:none}
.expe-trp-emails-list{display:flex;flex-direction:column;gap:6px;margin-bottom:8px}
.expe-trp-email-row{display:flex;gap:6px;align-items:center}
.expe-trp-email-row input[type="email"]{flex:1;padding:12px 16px;background:var(--bg);border:1px solid var(--border);
  border-radius:10px;color:var(--text);font-size:14px;font-family:inherit;outline:none}
.expe-trp-email-row input[type="email"]:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 12%,transparent)}
.expe-trp-email-rm{flex-shrink:0;width:36px;height:36px;display:inline-flex;align-items:center;justify-content:center;
  border:1px solid var(--border);background:var(--card);color:var(--muted);border-radius:10px;cursor:pointer;
  transition:border-color .15s,color .15s}
.expe-trp-email-rm:hover{border-color:var(--danger);color:var(--danger)}
.expe-trp-email-add{font-size:12px;padding:6px 12px !important;border:1px dashed var(--border) !important;
  background:transparent !important;color:var(--text2) !important;border-radius:10px;display:inline-flex;
  align-items:center;gap:6px;cursor:pointer}
.expe-trp-email-add:hover{border-color:var(--accent) !important;color:var(--accent) !important}
/* Téléphones multiples : numéro + service */
.expe-trp-tel-svc-inline{color:var(--muted);font-size:11px;font-weight:500;margin-left:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.expe-trp-tels-list{display:flex;flex-direction:column;gap:6px;margin-bottom:8px}
.expe-trp-tel-row{display:grid;grid-template-columns:minmax(140px,1fr) minmax(140px,1.2fr) 36px;gap:6px;align-items:center}
.expe-trp-tel-row input{padding:12px 16px;background:var(--bg);border:1px solid var(--border);
  border-radius:10px;color:var(--text);font-size:14px;font-family:inherit;outline:none;min-width:0}
.expe-trp-tel-row input:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 12%,transparent)}
.expe-trp-tel-rm{flex-shrink:0;width:36px;height:36px;display:inline-flex;align-items:center;justify-content:center;
  border:1px solid var(--border);background:var(--card);color:var(--muted);border-radius:10px;cursor:pointer;
  transition:border-color .15s,color .15s}
.expe-trp-tel-rm:hover{border-color:var(--danger);color:var(--danger)}
.expe-trp-tel-add{font-size:12px;padding:6px 12px !important;border:1px dashed var(--border) !important;
  background:transparent !important;color:var(--text2) !important;border-radius:10px;display:inline-flex;
  align-items:center;gap:6px;cursor:pointer}
.expe-trp-tel-add:hover{border-color:var(--accent) !important;color:var(--accent) !important}
@media(max-width:520px){
  .expe-trp-tel-row{grid-template-columns:1fr 36px;grid-template-rows:auto auto;gap:6px}
  .expe-trp-tel-row .expe-trp-tel-svc{grid-column:1/2}
  .expe-trp-tel-rm{grid-row:1/3;grid-column:2/3;height:auto;align-self:stretch}
}
@media(max-width:640px){
  .expe-trp-panel{width:100%}
  .expe-trp-head{padding:12px 14px}
  .expe-trp-search{max-width:none;width:100%;order:3}
}

/* ── Tag coloré transporteur ── */
.expe-trp-tag {
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
  line-height: 1.4;
}

/* Picker de couleur */
.trp-cpk-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}
.trp-cpk-sw {
  width: 22px;
  height: 22px;
  border-radius: 5px;
  cursor: pointer;
  border: 2px solid transparent;
  transition: transform 0.1s, border-color 0.1s;
  flex-shrink: 0;
}
.trp-cpk-sw:hover { transform: scale(1.15); border-color: var(--text); }
.trp-cpk-sw.sel { border-color: var(--text); box-shadow: 0 0 0 2px var(--accent); }
.trp-cpk-none {
  background: var(--bg);
  border: 2px dashed var(--border) !important;
  position: relative;
}
.trp-cpk-none::after {
  content: '×';
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 14px;
  color: var(--muted);
  font-weight: 700;
}
"""

EXPE_TRANSPORTEURS_JS = r"""
// ── MyExpé — référentiel transporteurs (état T) ─────────────────
const T={
  list:[],
  filter:'',
  panelOpen:false,
  pageLoaded:false,
  loading:false,
  modalOpen:false,
  editId:null,
  form:{},
  saving:false,
  tarifFile:null,
  uploadDrag:false,
  modalTab:'fiche',
  tarifs_grilles:[],
  tarifs_frais:[],
  tarifs_loading:false,
  tarifs_import:false,
  tarifs_ouverte:null,
  tarifs_mat:null,
  tarifs_q:'',
  tarifs_offset:0,
  tarifs_avert:[],
  // Fiche ouverte dans la page (liste à gauche, fiche à droite) plutôt qu'en
  // fenêtre, et section de la fiche en cours de modification.
  inline:false,
  section:null,
  typeFiltre:''
};

const TRP_PALETTE = [
  "#93c5fd","#c4b5fd","#6ee7b7","#fde68a","#fca5a5","#67e8f9",
  "#a5b4fc","#bbf7d0","#f0abfc","#fdba74","#99f6e4","#fef08a",
  "#bfdbfe","#ddd6fe","#a7f3d0","#fecaca","#fed7aa","#e9d5ff",
  "#3b82f6","#8b5cf6","#10b981","#f59e0b","#ef4444","#06b6d4",
  "#6366f1","#22c55e","#d946ef","#f97316","#64748b","#94a3b8",
];

function trpTag(nom, couleur) {
  const bg = couleur || 'var(--accent-bg)';
  const isHex = bg && bg.startsWith('#');
  let textColor = 'var(--text)';
  if (isHex) {
    const r = parseInt(bg.slice(1,3),16);
    const g = parseInt(bg.slice(3,5),16);
    const b = parseInt(bg.slice(5,7),16);
    const lum = (0.299*r + 0.587*g + 0.114*b) / 255;
    textColor = lum > 0.55 ? '#1e293b' : '#f1f5f9';
  }
  const el = document.createElement('span');
  el.className = 'expe-trp-tag';
  el.style.background = bg;
  el.style.color = textColor;
  el.textContent = nom || '—';
  return el;
}

function getTrpColor(transporteurId) {
  const tr = (T.list || []).find(x => Number(x.id) === Number(transporteurId));
  return tr ? (tr.couleur || '') : '';
}

function escHtml(t){
  return String(t==null?'':t).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}
function escAttr(t){
  return escHtml(t).replace(/"/g,'&quot;');
}

function expePilotageVisible(){
  // Onglet en rodage : direction et super administrateur uniquement. Le filtre
  // qui protege est cote serveur (config.ROLES_EXPE_PILOTAGE) — ici on evite
  // seulement de proposer une entree de menu qui repondrait 403.
  const r=(S.user&&(S.user.effective_role||S.user.role))||
          (typeof window.__USER_ROLE__==='string'?window.__USER_ROLE__:'')||'';
  return r==='superadmin'||r==='direction';
}

function expeCanWrite(){
  const r=(S.user&&S.user.role)||(typeof window.__USER_ROLE__==='string'?window.__USER_ROLE__:'')||'';
  return r==='superadmin'||r==='direction'||r==='administration'||r==='administration_ventes'||r==='administration_technique'||r==='expedition';
}

function expeTrpIconPhone(size){
  const s=size||14;
  const el=document.createElementNS('http://www.w3.org/2000/svg','svg');
  el.setAttribute('width',s);el.setAttribute('height',s);el.setAttribute('viewBox','0 0 24 24');
  el.setAttribute('fill','none');el.setAttribute('stroke','currentColor');el.setAttribute('stroke-width','2');
  el.innerHTML='<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.127.96.361 1.903.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.907.339 1.85.573 2.81.7A2 2 0 0 1 22 16.92z"/>';
  return el;
}

function expeTrpZonesBadges(tr){
  const z=[];
  if(tr.zone_france)z.push('France');
  if(tr.zone_france_hors_paris)z.push('Hors Paris');
  if(tr.zone_affretement)z.push('Affrètement');
  if(tr.zone_messagerie)z.push('Messagerie');
  return z;
}

function expeTrpServiceBadges(tr){
  if(!tr)return [];
  const out=[];
  if(Number(tr.accepte_poids))out.push('Poids');
  if(Number(tr.accepte_palette))out.push('Palette');
  if(tr.palette_max!=null&&tr.palette_max!=='')out.push('Max '+tr.palette_max+' pal.');
  return out;
}

function expeTrpIsPortailUrl(v){
  const s=String(v||'').trim().toLowerCase();
  return s.startsWith('http://')||s.startsWith('https://');
}

function expeTrpOpenContact(tr){
  const emails=expeTrpReadEmails(tr);
  const portail=expeTrpReadPortail(tr);
  if(emails.length){
    const nom=(tr&&tr.nom)||'';
    const s=encodeURIComponent('Demande de tarif SIFA - '+nom);
    const b=encodeURIComponent('Bonjour,\n\nNous souhaitons obtenir un tarif pour un départ.\n\nCordialement,\nSIFA Roubaix');
    window.location.href='mailto:'+emails.join(',')+'?subject='+s+'&body='+b;
    return;
  }
  if(portail){
    window.open(portail,'_blank','noopener');
    return;
  }
  if(typeof expeOpenContact==='function'&&tr&&tr.nom)expeOpenContact(tr.nom);
}

function expeTrpFiltered(){
  const q=(T.filter||'').trim().toLowerCase();
  const norm=s=>{
    try{return (s||'').toLowerCase().normalize('NFD').replace(/\p{M}/gu,'');}
    catch(e){return (s||'').toLowerCase();}
  };
  const qq=norm(q);
  let rows=(T.list||[]).slice();
  if(qq){
    rows=rows.filter(tr=>norm(tr.nom||'').includes(qq));
  }
  rows.sort((a,b)=>{
    const aa=(a.actif!=null?Number(a.actif):1)?1:0;
    const bb=(b.actif!=null?Number(b.actif):1)?1:0;
    if(bb!==aa)return bb-aa;
    return String(a.nom||'').localeCompare(String(b.nom||''),'fr');
  });
  return rows;
}

async function loadTransporteurs(){
  T.loading=true;
  renderTransporteurs();
  try{
    const rows=await api('/api/expe/transporteurs');
    T.list=Array.isArray(rows)?rows:[];
  }catch(e){
    showToast(e.message||'Chargement impossible','danger');
    T.list=[];
  }
  T.loading=false;
  renderTransporteurs();
}

// Re-render qui rend la main au champ en cours de saisie.
//
// Bug d'origine : la preservation ne couvrait que les deux searchbars du
// referentiel, nommement listees. Or `loadTransporteurs()` declenche DEUX
// render() — un au depart, un au retour de l'API — et le comparateur charge
// la liste des transporteurs en arrivant sur l'onglet (il lui faut les
// couleurs). Quiconque tapait son code postal avant la fin de cet appel
// voyait ses quatre champs se vider et le curseur sauter : « le comparateur
// ne marche pas quand j'ecris vite ». La liste blanche est donc remplacee par
// une regle generale — tout champ focalise portant un id est restitue.
function renderTransporteurs(){
  const ae=document.activeElement;
  const estSaisie=ae&&(ae.tagName==='INPUT'||ae.tagName==='TEXTAREA'||ae.tagName==='SELECT');
  const focusId=estSaisie&&ae.id?ae.id:null;
  const caretStart=ae&&typeof ae.selectionStart==='number'?ae.selectionStart:null;
  const caretEnd=ae&&typeof ae.selectionEnd==='number'?ae.selectionEnd:null;
  render();
  if(focusId){
    requestAnimationFrame(()=>{
      const el=document.getElementById(focusId);
      if(el){
        try{
          el.focus();
          if(caretStart!=null)el.setSelectionRange(caretStart,caretEnd!=null?caretEnd:caretStart);
        }catch(e){}
      }
    });
  }
}

function openExpeTranspPanel(){
  T.panelOpen=true;
  if(!T.list.length&&!T.loading)void loadTransporteurs();
  else render();
}

function closeExpeTranspPanel(){
  T.panelOpen=false;
  render();
}

function expeTrpReadEmails(tr){
  if(!tr)return [];
  if(Array.isArray(tr.contact_emails))return tr.contact_emails.filter(e=>e&&String(e).includes('@'));
  if(typeof tr.contact_emails==='string'&&tr.contact_emails.trim()){
    const s=tr.contact_emails.trim();
    if(s.startsWith('[')){
      try{const arr=JSON.parse(s);return Array.isArray(arr)?arr.filter(e=>e&&String(e).includes('@')):[];}catch(e){}
    }
    return s.split(/[,;\n\r\t]+/).map(v=>v.trim()).filter(v=>v.includes('@'));
  }
  // Fallback ancien champ
  const legacy=(tr.contact_email||'').trim();
  if(legacy&&legacy.includes('@')&&!/^https?:\/\//i.test(legacy))return [legacy];
  return [];
}

function expeTrpReadPortail(tr){
  if(!tr)return '';
  const p=(tr.contact_portail_url||'').trim();
  if(p)return p;
  const legacy=(tr.contact_email||'').trim();
  if(/^https?:\/\//i.test(legacy))return legacy;
  return '';
}

// Lit la liste de téléphones [{numero, service}] depuis un transporteur.
// Supporte : Array déjà normalisé, string JSON, string séparée par , ; ou saut de ligne.
// Fallback : contact_tel legacy en single-entry.
function expeTrpReadTels(tr){
  if(!tr)return [];
  const norm=arr=>{
    const out=[];
    const seen=new Set();
    (arr||[]).forEach(item=>{
      let numero='';let service='';
      if(item&&typeof item==='object'){
        numero=String(item.numero||item.tel||'').trim();
        service=String(item.service||item.label||'').trim();
      }else{
        numero=String(item||'').trim();
      }
      if(!numero)return;
      // Rejette les résidus de sérialisation ("[]", "null", "-") : un vrai numéro a au moins 6 chiffres.
      if((numero.match(/\d/g)||[]).length<6)return;
      const key=numero+'|'+service.toLowerCase();
      if(seen.has(key))return;
      seen.add(key);
      out.push({numero:numero,service:service});
    });
    return out;
  };
  if(Array.isArray(tr.contact_tels))return norm(tr.contact_tels);
  if(typeof tr.contact_tels==='string'&&tr.contact_tels.trim()){
    const s=tr.contact_tels.trim();
    if(s.startsWith('[')){
      try{const arr=JSON.parse(s);if(Array.isArray(arr))return norm(arr);}catch(e){}
    }
    return norm(s.split(/[,;\n\r\t]+/));
  }
  const legacy=(tr.contact_tel||'').trim();
  if(legacy)return norm(legacy.split(/[,;\n\r\t]+/));
  return [];
}

// Le formulaire d'un transporteur existant, tiré de la liste : ouvrir la
// fiche, annuler une section ou recharger après enregistrement repartent tous
// de la même source.
function expeTrpFormDepuis(tr){
  const emails=expeTrpReadEmails(tr);
  const tels=expeTrpReadTels(tr);
  return {
    nom:tr.nom||'',
    taxe_carburant_pct:tr.taxe_carburant_pct!=null?String(tr.taxe_carburant_pct):'0',
    contact_nom:tr.contact_nom||'',
    contact_portail_url:expeTrpReadPortail(tr),
    contact_emails:emails.length?emails:[''],
    contact_tels:tels.length?tels:[{numero:'',service:''}],
    contact_tel:tr.contact_tel||'',
    zone_france:!!Number(tr.zone_france),
    zone_france_hors_paris:!!Number(tr.zone_france_hors_paris),
    zone_affretement:!!Number(tr.zone_affretement),
    zone_messagerie:!!Number(tr.zone_messagerie),
    palette_max:tr.palette_max!=null&&tr.palette_max!==''?String(tr.palette_max):'',
    messagerie_grille_palettes_max:tr.messagerie_grille_palettes_max!=null?Number(tr.messagerie_grille_palettes_max):null,
    actif:tr.actif==null?true:!!Number(tr.actif),
    tarif_filename:tr.tarif_filename||'',
    tarif_url:tr.tarif_url||'',
    couleur:tr.couleur||'',
    langue:(tr.langue||'fr')
  };
}

// Sur l'onglet Transporteurs, en largeur d'ordinateur, la fiche s'ouvre dans
// la page. Ailleurs (panneau latéral, retour aux devis, téléphone, création)
// elle garde sa fenêtre.
function expeTrpFicheEnPage(){
  return S.expeTab==='transporteurs'&&!T.panelOpen&&!S._resumeDevisEnvoi&&!expeEnCartes();
}

function expeTrpFicheInline(){
  return !!(T.modalOpen&&T.inline&&T.editId!=null&&S.expeTab==='transporteurs'&&!expeEnCartes());
}

function openTransporteurModal(id){
  const isEdit=id!=null&&id!=='';
  if(isEdit){
    const tr=(T.list||[]).find(x=>Number(x.id)===Number(id));
    if(!tr){showToast('Transporteur introuvable','danger');return;}
    T.editId=tr.id;
    T.form=expeTrpFormDepuis(tr);
  }else{
    T.editId=null;
    T.form={
      nom:'',taxe_carburant_pct:'0',contact_nom:'',
      contact_portail_url:'',contact_emails:[''],contact_tels:[{numero:'',service:''}],contact_tel:'',
      zone_france:true,zone_france_hors_paris:false,zone_affretement:false,zone_messagerie:false,
      palette_max:'',messagerie_grille_palettes_max:null,
      actif:true,tarif_filename:'',tarif_url:'',couleur:'',langue:'fr'
    };
  }
  T.tarifFile=null;
  T.modalTab='fiche';
  T.section=null;
  T.inline=isEdit&&expeTrpFicheEnPage();
  if(T.inline)expeTrpRetenir(T.editId);
  _tarifsReset();
  T.modalOpen=true;
  render();
}

function closeTransporteurModal(){
  T.modalOpen=false;
  T.inline=false;
  T.section=null;
  T.editId=null;
  T.tarifFile=null;
  T.modalTab='fiche';
  _tarifsReset();
  // Reprise de l'ecran devis si on est venu de la (bouton Nouveau
  // transporteur) : le modal d'envoi comme le wizard de creation sont remis
  // en place tels quels, saisie comprise.
  if(S._resumeDevisEnvoi){
    const r=S._resumeDevisEnvoi;
    S._resumeDevisEnvoi=null;
    S.expeDevisModal=r.modal||{type:'envoi',demandeId:r.demandeId,checks:r.checks||{}};
  }
  render();
}

function setTransporteurModalTab(tab){
  T.modalTab=tab;
  if(tab==='tarifs'&&T.editId!=null)void loadTarifsTransporteur(T.editId);
  else if(tab==='note'&&T.editId!=null)void expeChargerHistoriqueNote(T.editId);
  else render();
}

// ─── Onglet Tarifs : grilles versionnées ────────────────────────────
// L'onglet ne charge jamais toutes les lignes de prix (42 000 chez Ceva) :
// le résumé des grilles d'abord, puis une page de zones de la grille ouverte.

function _tarifsReset(){
  T.tarifs_grilles=[];
  T.tarifs_frais=[];
  T.tarifs_ouverte=null;
  T.tarifs_mat=null;
  T.tarifs_q='';
  T.tarifs_offset=0;
  T.tarifs_avert=[];
  T.tarifs_revalo=null;
}

async function loadTarifsTransporteur(transporteurId){
  T.tarifs_loading=true;
  render();
  try{
    const data=await api('/api/expe/transporteurs/'+transporteurId+'/tarifs');
    T.tarifs_grilles=(data&&data.grilles)||[];
    T.tarifs_frais=(data&&data.frais)||[];
    if(T.tarifs_ouverte!=null&&!T.tarifs_grilles.some(g=>Number(g.id)===Number(T.tarifs_ouverte))){
      T.tarifs_ouverte=null;T.tarifs_mat=null;
    }
  }catch(e){
    showToast(e.message||'Chargement des tarifs impossible.','danger');
    T.tarifs_grilles=[];
    T.tarifs_frais=[];
  }
  T.tarifs_loading=false;
  render();
  if(T.tarifs_ouverte!=null)void chargerMatriceGrille();
}

function _tarifNombre(v){
  if(v==null||v==='')return '';
  const n=parseFloat(v);
  return isNaN(n)?'':n.toLocaleString('fr-FR',{minimumFractionDigits:2,maximumFractionDigits:2});
}

function _tarifPct(v){
  if(v==null)return '—';
  const n=parseFloat(v);
  return (n>0?'+':'')+n.toLocaleString('fr-FR',{minimumFractionDigits:1,maximumFractionDigits:1})+' %';
}

function _tarifDate(iso){
  const m=String(iso||'').match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m?m[3]+'/'+m[2]+'/'+m[1]:'';
}

const _TARIF_METHODES={
  pdf_tableau:'tableau PDF',excel_tableau:'tableau Excel',csv:'CSV MySifa',csv_tableau:'tableau CSV',
  excel_compte100346:'Excel (Compte 100346)',excel_ceva:'Excel (CEVA)',excel_transbenelux:'Excel (TRANSBENELUX)',
  ia:'assistant IA',reprise:'reprise des tarifs existants',revalorisation:'revalorisation d\'une grille active'
};

async function importerGrilleTarif(file){
  if(!file||T.editId==null)return;
  const fd=new FormData();
  fd.append('file',file);
  T.tarifs_import=true;
  T.tarifs_avert=[];
  render();
  try{
    const res=await api('/api/expe/transporteurs/'+T.editId+'/tarifs/importer',{method:'POST',body:fd});
    if(res){
      const gs=res.grilles||[];
      const n=gs.reduce((a,g)=>a+(Number(g.nb_lignes)||0),0);
      showToast(gs.length+' grille(s) lue(s), '+n+' prix — à contrôler avant activation.','success');
      T.tarifs_avert=res.avertissements||[];
      if(gs.length){T.tarifs_ouverte=gs[0].id;T.tarifs_q='';T.tarifs_offset=0;T.tarifs_mat=null;}
    }
  }catch(e){
    showToast(e.message||'Lecture du fichier impossible.','danger');
  }
  T.tarifs_import=false;
  await loadTarifsTransporteur(T.editId);
}

async function changerEtatGrille(g,geste){
  if(T.editId==null)return;
  if(geste==='activer'){
    const c=g.comparaison||{};
    const msg='Activer « '+(g.libelle||'')+' » ?\n\n'
      +(c.cellules_comparees?c.cellules_comparees+' prix actifs des mêmes zones et tranches seront remplacés'
        +(c.ecart_moyen_pct!=null?' (écart moyen '+_tarifPct(c.ecart_moyen_pct)+')':'')+'.\n':'Aucun prix actif n\'est remplacé.\n')
      +'Retour possible : archiver la grille rétablit les prix remplacés.';
    if(!confirm(msg))return;
  }else if(geste==='archiver'){
    if(!confirm('Archiver « '+(g.libelle||'')+' » ?\n\nSes prix ne sont plus utilisés par le comparateur. Les prix qu\'elle avait remplacés redeviennent actifs.'))return;
  }else if(geste==='supprimer'){
    if(!confirm('Supprimer « '+(g.libelle||'')+' » et ses '+(g.nb_lignes||0)+' prix ?\n\nCette suppression est définitive.'))return;
  }
  const url='/api/expe/transporteurs/'+T.editId+'/tarifs/grilles/'+g.id+(geste==='supprimer'?'':'/'+geste);
  try{
    const res=await api(url,{method:geste==='supprimer'?'DELETE':'POST'});
    if(geste==='activer')showToast((res.activees||0)+' prix activés'+(res.remplacees?' · '+res.remplacees+' remplacés':'')+'.','success');
    else if(geste==='archiver')showToast('Grille archivée'+(res.retablies?' · '+res.retablies+' prix rétablis':'')+'.','success');
    else showToast('Grille supprimée.','success');
    if(geste==='supprimer'&&Number(T.tarifs_ouverte)===Number(g.id)){T.tarifs_ouverte=null;T.tarifs_mat=null;}
  }catch(e){
    showToast(e.message||'Action impossible.','danger');
  }
  await loadTarifsTransporteur(T.editId);
}

async function changerTypeGrille(g,type){
  if(T.editId==null||type===g.type_envoi)return;
  try{
    await api('/api/expe/transporteurs/'+T.editId+'/tarifs/grilles/'+g.id,{
      method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({type_envoi:type})
    });
    showToast('Type d\'envoi modifié.','success');
  }catch(e){
    showToast(e.message||'Modification impossible.','danger');
  }
  await loadTarifsTransporteur(T.editId);
}

function ouvrirGrille(id){
  if(Number(T.tarifs_ouverte)===Number(id)){T.tarifs_ouverte=null;T.tarifs_mat=null;render();return;}
  T.tarifs_ouverte=id;T.tarifs_q='';T.tarifs_offset=0;T.tarifs_mat=null;
  render();
  void chargerMatriceGrille();
}

let _tarifsQTimer=null;
async function chargerMatriceGrille(){
  if(T.editId==null||T.tarifs_ouverte==null)return;
  const id=T.tarifs_ouverte;
  const qs='?q='+encodeURIComponent(T.tarifs_q||'')+'&offset='+(T.tarifs_offset||0)+'&limite=60';
  try{
    const m=await api('/api/expe/transporteurs/'+T.editId+'/tarifs/grilles/'+id+'/matrice'+qs);
    if(Number(T.tarifs_ouverte)!==Number(id))return;
    T.tarifs_mat=m;
  }catch(e){
    showToast(e.message||'Lecture de la grille impossible.','danger');
    T.tarifs_mat=null;
  }
  // Seul le tableau est redessiné : la recherche garde le focus et la saisie.
  const box=document.getElementById('expe-grille-mat');
  if(box)box.replaceWith(expeGrilleMatriceEl());
  else render();
}

function expeGrilleMatriceEl(){
  const m=T.tarifs_mat;
  const wrap=h('div',{id:'expe-grille-mat',className:'expe-grille-mat'});
  if(!m){wrap.appendChild(h('p',{className:'expe-grille-vide'},'Chargement…'));return wrap;}
  if(!m.zones.length){
    wrap.appendChild(h('p',{className:'expe-grille-vide'},T.tarifs_q?'Aucune zone pour « '+T.tarifs_q+' ».':'Grille vide.'));
    return wrap;
  }
  const brouillon=m.grille&&(m.grille.statut==='brouillon'||m.grille.statut==='programmee');
  const head=h('tr',null,h('th',{className:'expe-grille-zone'},'Zone'),
    ...m.tranches.map(t=>h('th',{title:t.unite==='au_100kg'?'Prix aux 100 kg':(t.unite==='au_kg'?'Prix au kg':'Forfait')},
      t.libelle,h('span',{className:'expe-grille-unite'},t.unite==='au_100kg'?'/100 kg':(t.unite==='au_kg'?'/kg':'forfait')))));
  const body=m.zones.map(z=>{
    const lib=z.zone_type==='departement'?z.zone_valeur:(z.zone_type==='code_postal'?'CP '+z.zone_valeur:z.zone_valeur);
    return h('tr',null,h('td',{className:'expe-grille-zone'},lib),
      ...z.prix.map((p,i)=>{
        const a=z.ancien?z.ancien[i]:null;
        if(p==null)return h('td',{className:'expe-grille-nc'},'—');
        if(!brouillon||a==null||!parseFloat(a))return h('td',null,_tarifNombre(p));
        const d=(parseFloat(p)/parseFloat(a)-1)*100;
        const cls=Math.abs(d)<0.05?'eq':(d>0?'up':'down');
        return h('td',{title:'Prix actif : '+_tarifNombre(a)},_tarifNombre(p),
          h('span',{className:'expe-grille-ecart '+cls},cls==='eq'?'=':_tarifPct(d)));
      }));
  });
  wrap.appendChild(h('div',{className:'expe-trp-tarif-table-wrap expe-grille-scroll'},
    h('table',{className:'table-std expe-grille-table'},h('thead',null,head),h('tbody',null,...body))));
  const debut=m.offset+1, fin=m.offset+m.zones.length;
  wrap.appendChild(h('div',{className:'expe-grille-pages'},
    h('span',null,'Zones '+debut+'–'+fin+' sur '+m.total),
    h('button',{type:'button',className:'expe-grille-btn',disabled:m.offset<=0,
      onClick:()=>{T.tarifs_offset=Math.max(0,m.offset-60);void chargerMatriceGrille();}},'Précédentes'),
    h('button',{type:'button',className:'expe-grille-btn',disabled:fin>=m.total,
      onClick:()=>{T.tarifs_offset=m.offset+60;void chargerMatriceGrille();}},'Suivantes')
  ));
  return wrap;
}

const _TARIF_STATUTS={brouillon:['Brouillon','brouillon'],programmee:['Programmée','programmee'],active:['Active','active'],archivee:['Archivée','archivee']};

// ─── Revalorisation : hausse en % des grilles actives, à date d'effet ──
// Le transporteur annonce « +6 % au 1er janvier » sans grille neuve : les
// grilles actives sont copiées, prix multipliés, et s'activent seules ce jour-là.

function _revaloDateDefaut(){
  const d=new Date();
  return (d.getFullYear()+1)+'-01-01';
}

function expeRevaloOuvrir(){
  T.tarifs_revalo={pct:'',date:_revaloDateDefaut(),frais:false,exclues:{},envoi:false};
  render();
  requestAnimationFrame(()=>{const el=document.getElementById('expe-revalo-pct');if(el)el.focus();});
}

function expeRevaloFermer(){
  T.tarifs_revalo=null;
  render();
}

async function expeRevaloEnvoyer(){
  const r=T.tarifs_revalo;
  if(!r||r.envoi||T.editId==null)return;
  // Le champ fait foi : après un rechargement, le navigateur peut y remettre
  // la saisie précédente sans déclencher d'événement.
  const elP=document.getElementById('expe-revalo-pct'), elD=document.getElementById('expe-revalo-date');
  if(elP)r.pct=elP.value;
  if(elD)r.date=elD.value;
  const pct=parseFloat(String(r.pct).replace(',','.'));
  if(isNaN(pct)||pct===0||pct<=-50||pct>100){showToast('Pourcentage invalide — valeur entre -50 et 100, différente de 0.','danger');return;}
  if(!/^\d{4}-\d{2}-\d{2}$/.test(r.date||'')){showToast('Date d\'effet obligatoire.','danger');return;}
  const actives=(T.tarifs_grilles||[]).filter(g=>g.statut==='active');
  const ids=actives.filter(g=>!r.exclues[g.id]).map(g=>g.id);
  if(!ids.length){showToast('Aucune grille cochée.','danger');return;}
  r.envoi=true;
  render();
  try{
    const res=await api('/api/expe/transporteurs/'+T.editId+'/tarifs/revaloriser',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({pct:pct,date_effet:r.date,frais:!!r.frais,grilles:ids})
    });
    const n=(res.grilles||[]).length;
    showToast(res.activees
      ?n+' grille(s) revalorisée(s), en vigueur dès aujourd\'hui.'
      :n+' grille(s) programmée(s) au '+_tarifDate(r.date)+'.','success');
    T.tarifs_revalo=null;
  }catch(e){
    showToast(e.message||'Revalorisation impossible.','danger');
    if(T.tarifs_revalo)T.tarifs_revalo.envoi=false;
  }
  await loadTarifsTransporteur(T.editId);
}

function expeRevaloPanneau(){
  const r=T.tarifs_revalo;
  const actives=(T.tarifs_grilles||[]).filter(g=>g.statut==='active');
  const fraisFixes=(T.tarifs_frais||[]).filter(f=>f.mode==='forfait_expedition'||f.mode==='par_palette');
  const pct=h('input',{type:'number',id:'expe-revalo-pct',step:'0.1',min:'-49',max:'100',value:r.pct,placeholder:'6'});
  pct.addEventListener('input',e=>{r.pct=e.target.value;});
  pct.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();void expeRevaloEnvoyer();}});
  const date=h('input',{type:'date',id:'expe-revalo-date',value:r.date});
  date.addEventListener('input',e=>{r.date=e.target.value;});
  const coche=(checked,libelle,surChange)=>{
    const c=h('input',{type:'checkbox',checked:checked});
    c.addEventListener('change',e=>surChange(e.target.checked));
    return h('label',{className:'expe-revalo-coche'},c,libelle);
  };
  const coches=actives.map(g=>coche(!r.exclues[g.id],
    (g.libelle||'')+' · '+(g.nb_actives||0).toLocaleString('fr-FR')+' prix',
    v=>{if(v)delete r.exclues[g.id];else r.exclues[g.id]=true;}));
  if(fraisFixes.length){
    coches.push(coche(!!r.frais,
      'Appliquer aussi aux frais annexes fixes ('+fraisFixes.map(f=>f.libelle).join(', ')+')',
      v=>{r.frais=v;}));
  }
  return h('div',{className:'expe-revalo'},
    h('div',{className:'expe-trp-tarif-sec-h'},'Revaloriser les tarifs'),
    h('div',{className:'expe-revalo-ligne'},
      h('label',null,'Hausse (%)',pct),
      h('label',null,'Date d\'effet',date)
    ),
    h('div',{className:'expe-revalo-coches'},...coches),
    h('p',{className:'expe-grille-aide',style:{margin:'10px 0 0'}},
      'Chaque grille cochée est copiée, prix et minimums augmentés. La copie s\'active seule à la date d\'effet ; '
      +'l\'archiver ensuite rétablit les prix actuels. Les frais en pourcentage (gasoil) ne sont pas relevés : ils suivent le prix.'),
    h('div',{className:'expe-revalo-acts'},
      h('button',{type:'button',className:'btn btn-accent',disabled:!!r.envoi,onClick:()=>void expeRevaloEnvoyer()},
        r.envoi?'Revalorisation…':'Programmer la hausse'),
      h('button',{type:'button',className:'expe-grille-btn',onClick:expeRevaloFermer},'Annuler')
    )
  );
}

function expeGrilleCarte(g){
  const [stLib,stCls]=_TARIF_STATUTS[g.statut]||[g.statut,''];
  const ouverte=Number(T.tarifs_ouverte)===Number(g.id);
  const meta=[
    (g.nb_zones||0)+' zone(s)',
    (g.nb_tranches||0)+' tranche(s)',
    (g.nb_lignes||0).toLocaleString('fr-FR')+' prix',
    g.date_effet?'effet '+_tarifDate(g.date_effet):null,
    g.source_filename||null,
    g.methode_lecture?'lu : '+(_TARIF_METHODES[g.methode_lecture]||g.methode_lecture):null
  ].filter(Boolean).join(' · ');
  const kids=[
    h('div',{className:'expe-grille-tete'},
      h('span',{className:'expe-grille-titre'},g.libelle||''),
      h('span',{className:'expe-grille-statut '+stCls},stLib)
    ),
    h('div',{className:'expe-grille-meta'},meta)
  ];
  if(g.statut==='programmee'){
    kids.push(h('div',{className:'expe-grille-comp'},
      'S\'active le '+_tarifDate(g.date_effet)
      +(g.revalo_pct!=null?' · revalorisation '+_tarifPct(g.revalo_pct):'')
      +(Number(g.revalo_frais)?', frais annexes fixes compris':'')));
  }
  if((g.statut==='brouillon'||g.statut==='programmee')&&g.comparaison){
    const c=g.comparaison;
    const txt=c.cellules_comparees
      ?'Par rapport aux prix actifs : '+_tarifPct(c.ecart_moyen_pct)+' en moyenne (de '+_tarifPct(c.ecart_min_pct)+' à '+_tarifPct(c.ecart_max_pct)+'), sur '+c.cellules_comparees+' prix comparés'
      :'Aucun prix actif comparable : la grille ne remplace rien.';
    kids.push(h('div',{className:'expe-grille-comp'},txt
      +(c.zones_nouvelles?' · '+c.zones_nouvelles+' zone(s) nouvelle(s)':'')));
  }
  if(g.statut==='active'&&Number(g.nb_remplacees)>0){
    kids.push(h('div',{className:'expe-grille-meta'},g.nb_remplacees+' prix remplacés par une grille plus récente'));
  }
  const acts=[h('button',{type:'button',className:'expe-grille-btn'+(ouverte?' on':''),onClick:()=>ouvrirGrille(g.id)},ouverte?'Fermer':'Voir la grille')];
  if(expeCanWrite()){
    if(g.statut==='brouillon'){
      acts.push(h('select',{className:'expe-grille-select',title:'Type d\'envoi',
        onChange:e=>void changerTypeGrille(g,e.target.value)},
        ...[['messagerie','Messagerie'],['affretement','Affrètement'],['ramasse','Ramasse'],['express_intl','Express international']]
          .map(([v,l])=>h('option',{value:v,selected:v===g.type_envoi},l))));
      acts.push(h('button',{type:'button',className:'btn btn-accent expe-grille-cta',onClick:()=>void changerEtatGrille(g,'activer')},'Activer'));
      acts.push(h('button',{type:'button',className:'expe-grille-btn danger',onClick:()=>void changerEtatGrille(g,'supprimer')},'Supprimer'));
    }else if(g.statut==='programmee'){
      acts.push(h('button',{type:'button',className:'expe-grille-btn',onClick:()=>void changerEtatGrille(g,'activer')},'Activer maintenant'));
      acts.push(h('button',{type:'button',className:'expe-grille-btn danger',onClick:()=>void changerEtatGrille(g,'supprimer')},'Supprimer'));
    }else if(g.statut==='active'){
      acts.push(h('button',{type:'button',className:'expe-grille-btn',onClick:()=>void changerEtatGrille(g,'archiver')},'Archiver'));
    }else{
      acts.push(h('button',{type:'button',className:'expe-grille-btn',onClick:()=>void changerEtatGrille(g,'activer')},'Réactiver'));
      acts.push(h('button',{type:'button',className:'expe-grille-btn danger',onClick:()=>void changerEtatGrille(g,'supprimer')},'Supprimer'));
    }
  }
  kids.push(h('div',{className:'expe-grille-acts'},...acts));
  if(ouverte){
    const rech=h('input',{type:'search',id:'expe-grille-q',className:'expe-grille-q',
      placeholder:'Département, code postal ou pays',value:T.tarifs_q||''});
    rech.addEventListener('input',e=>{
      T.tarifs_q=e.target.value;T.tarifs_offset=0;
      clearTimeout(_tarifsQTimer);_tarifsQTimer=setTimeout(()=>void chargerMatriceGrille(),250);
    });
    kids.push(h('div',{className:'expe-grille-vue'},rech,expeGrilleMatriceEl()));
  }
  return h('div',{className:'expe-grille-carte '+stCls+(ouverte?' ouverte':'')},...kids);
}

async function viderTarifsTransporteur(){
  if(T.editId==null)return;
  const nG=(T.tarifs_grilles||[]).length;
  const nF=(T.tarifs_frais||[]).length;
  if(!nG&&!nF){showToast('Aucun tarif à supprimer.','info');return;}
  const nL=(T.tarifs_grilles||[]).reduce((a,g)=>a+(Number(g.nb_lignes)||0),0);
  if(!confirm('Supprimer tous les tarifs de ce transporteur ?\n\n'+nG+' grille(s), '+nL+' prix, '+nF+' frais annexe(s).\n\nCette suppression est définitive.'))return;
  try{
    const res=await api('/api/expe/transporteurs/'+T.editId+'/tarifs',{method:'DELETE'});
    showToast('Tarifs supprimés ('+(res.deleted_lignes||0)+' prix, '+(res.deleted_frais||0)+' frais).','success');
  }catch(e){
    showToast(e.message||'Suppression impossible.','danger');
  }
  _tarifsReset();
  await loadTarifsTransporteur(T.editId);
}

function renderTarifsOnglet(){
  if(T.tarifs_loading&&!(T.tarifs_grilles||[]).length){
    return h('div',{className:'expe-grille-vide'},'Chargement…');
  }
  const kids=[];
  if(expeCanWrite()){
    const inp=h('input',{type:'file',accept:'.pdf,.xlsx,.xlsm,.csv',style:{display:'none'}});
    inp.addEventListener('change',e=>{
      const f=e.target.files&&e.target.files[0];
      if(f)void importerGrilleTarif(f);
      e.target.value='';
    });
    const aTarifs=(T.tarifs_grilles||[]).length>0||(T.tarifs_frais||[]).length>0;
    kids.push(h('div',{className:'expe-trp-tarif-actions'},
      h('button',{type:'button',className:'btn btn-accent',disabled:!!T.tarifs_import,onClick:()=>inp.click()},
        iconEl('upload',13),' ',T.tarifs_import?'Lecture du fichier…':'Importer une grille'),
      h('button',{type:'button',className:'btn expe-revalo-btn'+(T.tarifs_revalo?' on':''),
        disabled:!(T.tarifs_grilles||[]).some(g=>g.statut==='active')||!!T.tarifs_import,
        title:'Hausse en % des grilles actives, à une date d\'effet',
        onClick:()=>T.tarifs_revalo?expeRevaloFermer():expeRevaloOuvrir()},'Revaloriser'),
      h('button',{type:'button',className:'btn btn-danger',disabled:!aTarifs||!!T.tarifs_import,
        onClick:()=>void viderTarifsTransporteur()},'Vider les tarifs'),
      inp
    ));
    kids.push(h('p',{className:'expe-grille-aide'},
      'PDF, Excel ou CSV. Le fichier est lu sur le serveur ; chaque tableau de prix devient une grille en brouillon, '
      +'inutilisée par le comparateur tant qu\'elle n\'est pas activée.'));
    if(T.tarifs_revalo)kids.push(expeRevaloPanneau());
  }
  if((T.tarifs_avert||[]).length){
    kids.push(h('div',{className:'expe-trp-tarif-banner'},
      h('span',null,'Lecture partielle : '+T.tarifs_avert.join(' '))));
  }
  const gs=T.tarifs_grilles||[];
  kids.push(h('div',{className:'expe-trp-tarif-sec'},
    h('div',{className:'expe-trp-tarif-sec-h'},'Grilles'),
    gs.length?h('div',{className:'expe-grille-liste'},...gs.map(expeGrilleCarte))
      :h('p',{className:'expe-grille-vide'},'Aucune grille. Importer le fichier de tarifs du transporteur.')
  ));
  const fraisRows=(T.tarifs_frais||[]);
  if(fraisRows.length){
    const fHead=h('tr',null,
      h('th',null,'Libellé'),h('th',null,'Mode'),h('th',null,'Valeur'),
      h('th',null,'Mini'),h('th',null,'Inclus auto')
    );
    const fBody=fraisRows.map(fr=>h('tr',null,
      h('td',null,fr.libelle||''),
      h('td',null,fr.mode||''),
      h('td',null,String(fr.valeur!=null?fr.valeur:'')),
      h('td',null,fr.mini!=null&&fr.mini!==''?String(fr.mini):'—'),
      h('td',null,h('input',{type:'checkbox',disabled:true,checked:!!Number(fr.applique_defaut)}))
    ));
    kids.push(h('div',{className:'expe-trp-tarif-sec'},
      h('div',{className:'expe-trp-tarif-sec-h'},'Frais annexes'),
      h('div',{className:'expe-trp-tarif-table-wrap'},
        h('table',{className:'table-std'},h('thead',null,fHead),h('tbody',null,...fBody))
      )
    ));
  }else{
    kids.push(h('div',{className:'expe-trp-tarif-sec'},
      h('div',{className:'expe-trp-tarif-sec-h'},'Frais annexes'),
      h('p',{className:'expe-grille-vide'},'Aucun frais annexe.')
    ));
  }
  return h('div',null,...kids);
}

// Capacité saisie dans la fiche : vide = sans limite (null), un entier >= 1
// sinon. Toute autre saisie rend undefined, que l'enregistrement refuse.
function expeTrpCapaciteSaisie(){
  const v=String(T.form.palette_max==null?'':T.form.palette_max).trim().replace(',','.');
  if(!v)return null;
  const n=Number(v);
  return Number.isInteger(n)&&n>=1?n:undefined;
}

function expeTrpBodyFromForm(){
  const emails=(T.form.contact_emails||[])
    .map(e=>(e||'').trim())
    .filter(e=>e&&e.includes('@'));
  const tels=(T.form.contact_tels||[])
    .map(t=>({numero:((t&&t.numero)||'').trim(),service:((t&&t.service)||'').trim()}))
    .filter(t=>t.numero);
  return {
    nom:(T.form.nom||'').trim(),
    taxe_carburant_pct:(T.form.taxe_carburant_pct||'').trim()||'0',
    contact_nom:(T.form.contact_nom||'').trim()||null,
    contact_portail_url:(T.form.contact_portail_url||'').trim()||null,
    contact_emails:emails,
    contact_tels:tels,
    zone_france:T.form.zone_france?1:0,
    zone_france_hors_paris:T.form.zone_france_hors_paris?1:0,
    zone_affretement:T.form.zone_affretement?1:0,
    zone_messagerie:T.form.zone_messagerie?1:0,
    palette_max:expeTrpCapaciteSaisie(),
    couleur:T.form.couleur||null,
    langue:T.form.langue||'fr',
    actif:T.form.actif?1:0
  };
}

async function saveTransporteur(){
  if(T.saving)return;
  const body=expeTrpBodyFromForm();
  if(!body.nom){showToast('Nom du transporteur obligatoire','danger');return;}
  if(body.palette_max===undefined){showToast('Capacité invalide — nombre entier de palettes, 1 ou plus, ou vide pour sans limite.','danger');return;}
  T.saving=true;
  render();
  try{
    let saved;
    if(T.editId!=null){
      saved=await api('/api/expe/transporteurs/'+T.editId,{
        method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
      });
      showToast('Transporteur modifié.','success');
    }else{
      saved=await api('/api/expe/transporteurs',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
      });
      showToast('Transporteur enregistré.','success');
    }
    if(T.tarifFile&&saved&&saved.id){
      await uploadTarif(saved.id,T.tarifFile);
    }
    T.saving=false;
    if(T.inline&&T.editId!=null){
      const id=T.editId;
      T.section=null;
      await loadTransporteurs();
      const tr=(T.list||[]).find(x=>Number(x.id)===Number(id));
      if(tr)T.form=expeTrpFormDepuis(tr);
      render();
      return;
    }
    // Si on revient sur le modal envoi devis, pre-cocher le nouveau transporteur.
    const wasFromDevis=!!S._resumeDevisEnvoi;
    const newTrpId=saved&&saved.id?Number(saved.id):null;
    closeTransporteurModal();
    await loadTransporteurs();
    const md=S.expeDevisModal;
    if(wasFromDevis&&newTrpId&&md&&(md.type==='envoi'||md.type==='nouvelle')){
      if(!md.checks)md.checks={};
      md.checks['t'+newTrpId]={checked:true,kind:'actif',id:newTrpId};
      render();
    }
  }catch(e){
    T.saving=false;
    showToast(e.message||'Enregistrement impossible','danger');
    render();
  }
}

async function uploadTarif(id,file){
  if(!file||!id)return;
  const ext=(file.name||'').split('.').pop().toLowerCase();
  const ok=['pdf','xlsx','xls','jpg','jpeg','png','webp','gif'];
  if(!ok.includes(ext)){
    showToast('Format non accepté (PDF, Excel, image).','danger');
    return;
  }
  if(file.size>10*1024*1024){
    showToast('Fichier trop volumineux (max 10 Mo).','danger');
    return;
  }
  const fd=new FormData();
  fd.append('fichier',file);
  try{
    await api('/api/expe/transporteurs/'+id+'/tarif',{method:'POST',body:fd});
    showToast('Tarif enregistré.','success');
    await loadTransporteurs();
    if(T.editId!=null&&Number(T.editId)===Number(id)){
      const tr=(T.list||[]).find(x=>Number(x.id)===Number(id));
      if(tr){
        T.form.tarif_filename=tr.tarif_filename||'';
        T.form.tarif_url=tr.tarif_url||'';
      }
      if(T.modalOpen)render();
    }
  }catch(e){
    showToast(e.message||'Upload impossible','danger');
  }
}

async function deleteTarif(id){
  if(!confirm('Supprimer le fichier tarif ?'))return;
  try{
    await api('/api/expe/transporteurs/'+id+'/tarif',{method:'DELETE'});
    showToast('Tarif supprimé.','success');
    if(T.editId!=null&&Number(T.editId)===Number(id)){
      T.form.tarif_filename='';
      T.form.tarif_url='';
    }
    await loadTransporteurs();
  }catch(e){
    showToast(e.message||'Suppression impossible','danger');
  }
}

function expeTrpTarifUrl(id){
  return '/api/expe/transporteurs/'+id+'/tarif';
}

async function toggleActif(id,actif){
  const tr=(T.list||[]).find(x=>Number(x.id)===Number(id));
  if(!tr)return;
  const next=actif?1:0;
  if(!next){
    if(!confirm('Désactiver ce transporteur ?'))return;
  }
  try{
    await api('/api/expe/transporteurs/'+id,{
      method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({actif:next})
    });
    showToast(next?'Transporteur réactivé.':'Transporteur désactivé.','success');
    await loadTransporteurs();
  }catch(e){
    showToast(e.message||'Mise à jour impossible','danger');
  }
}

function expeTrpBadgesCell(badges,cls){
  if(!badges||!badges.length)return h('span',{style:{color:'var(--muted)'}},'—');
  return h('div',{className:'expe-trp-cell-badges'},...badges.map(b=>h('span',{className:cls||'expe-trp-zone'},b)));
}

function expeFormatPhoneFR(s){
  const raw=String(s||'').trim();
  if(!raw)return '';
  const digits=raw.replace(/[^0-9+]/g,'');
  // Numéro français à 10 chiffres commençant par 0 → "06 19 76 54 32"
  if(/^0\d{9}$/.test(digits)){
    return digits.match(/.{1,2}/g).join(' ');
  }
  // Format international +33 6 19 76 54 32
  if(/^\+33\d{9}$/.test(digits)){
    const rest=digits.slice(3);
    return '+33 '+rest[0]+' '+rest.slice(1).match(/.{1,2}/g).join(' ');
  }
  return raw;
}

function expeTelHref(s){
  const digits=String(s||'').replace(/[^0-9+]/g,'');
  return digits?'tel:'+digits:null;
}

function expeTrpCopyText(text,label){
  if(!text)return;
  const done=()=>showToast((label||'Copié')+' : '+text,'success');
  try{
    if(navigator.clipboard&&navigator.clipboard.writeText){
      navigator.clipboard.writeText(text).then(done,()=>{});
      return;
    }
  }catch(e){}
  const ta=document.createElement('textarea');
  ta.value=text;ta.style.position='fixed';ta.style.opacity='0';
  document.body.appendChild(ta);ta.select();
  try{document.execCommand('copy');done();}catch(e){}
  document.body.removeChild(ta);
}

// Email affiché avec un point de coupure avant le « @ » : sur une colonne
// étroite, l'adresse passe à la ligne entre l'identifiant et le domaine.
function expeTrpEmailMorceaux(email){
  const i=String(email||'').lastIndexOf('@');
  if(i<=0)return [String(email||'')];
  return [email.slice(0,i),h('wbr'),email.slice(i)];
}

function expeTrpContactCell(tr){
  const emails=expeTrpReadEmails(tr);
  const portail=expeTrpReadPortail(tr);
  const nom=(tr.contact_nom||'').trim();
  const tels=expeTrpReadTels(tr);
  const tel=tels.length?tels[0].numero:'';
  if(!portail&&!nom&&!tel&&!emails.length)return h('span',{style:{color:'var(--muted)'}},'—');

  const cell=h('div',{className:'expe-trp-contact-col'});

  // 1. Portail en chip distinctif (toujours en haut quand présent)
  if(portail){
    const label=nom||'Portail transporteur';
    const chip=h('a',{className:'expe-trp-portail-chip',href:portail,target:'_blank',rel:'noopener',
      title:portail,onClick:e=>e.stopPropagation()},
      iconEl('external',11),h('span',{className:'lbl'},escHtml(label)));
    cell.appendChild(chip);
  }

  // 2. Nom du contact (uniquement si pas déjà affiché dans le chip portail)
  if(nom&&!portail){
    cell.appendChild(h('div',{className:'expe-trp-contact-line',title:nom},
      iconEl('user',12),h('span',{className:'lbl'},escHtml(nom))));
  }

  // 3. Téléphones formatés — 1er numéro + badge +N si plusieurs, tooltip = liste complète
  if(tels.length){
    const fmtList=tels.map(t=>{
      const f=expeFormatPhoneFR(t.numero);
      return t.service?(f+' — '+t.service):f;
    });
    const first=tels[0];
    const firstFmt=expeFormatPhoneFR(first.numero);
    const firstSvc=first.service||'';
    const more=tels.length-1;
    const tipText=fmtList.join('\n');
    const href=expeTelHref(first.numero);
    const telKids=[
      expeTrpIconPhone(12),
      h('span',{className:'lbl tel'},escHtml(firstFmt))
    ];
    if(firstSvc){
      telKids.push(h('span',{className:'expe-trp-tel-svc-inline'},' · '+escHtml(firstSvc)));
    }
    if(more>0){
      telKids.push(h('span',{className:'expe-trp-emails-badge',title:tipText},'+'+more));
    }
    if(href){
      cell.appendChild(h('a',{className:'expe-trp-contact-line tel-link',href:href,
        title:tipText,onClick:e=>e.stopPropagation()},...telKids));
    }else{
      cell.appendChild(h('div',{className:'expe-trp-contact-line',title:tipText},...telKids));
    }
  }

  // 4. Email — première adresse + badge +N (tooltip = liste complète)
  if(emails.length){
    const first=emails[0];
    const more=emails.length-1;
    const tipText=emails.join(', ');
    const row=h('div',{className:'expe-trp-contact-line expe-trp-contact-email-row',title:tipText});
    row.appendChild(iconEl('mail',12));
    row.appendChild(h('a',{className:'lbl',href:'mailto:'+encodeURIComponent(emails.join(',')),
      title:tipText,onClick:e=>e.stopPropagation()},...expeTrpEmailMorceaux(first)));
    if(more>0){
      row.appendChild(h('span',{className:'expe-trp-emails-badge',title:tipText},'+'+more));
    }
    cell.appendChild(row);
  }

  // 5. Mini-actions (icônes) — toujours visibles si on a tel ou emails
  const actionable=tel||emails.length;
  if(actionable){
    const acts=h('div',{className:'expe-trp-contact-acts'});
    if(emails.length){
      acts.appendChild(h('button',{type:'button',className:'expe-trp-act',title:'Écrire à '+(emails.length>1?'tous':emails[0]),
        onClick:e=>{e.stopPropagation();expeTrpOpenContact(tr);}},iconEl('mail',12)));
      acts.appendChild(h('button',{type:'button',className:'expe-trp-act',title:'Copier '+(emails.length>1?'les emails':'l’email'),
        onClick:e=>{e.stopPropagation();expeTrpCopyText(emails.join(', '),emails.length>1?'Emails copiés':'Email copié');}},
        iconEl('copy',12)));
    }
    if(tel){
      const href=expeTelHref(tel);
      if(href){
        acts.appendChild(h('a',{className:'expe-trp-act',href:href,title:'Appeler '+expeFormatPhoneFR(tel),
          onClick:e=>e.stopPropagation()},expeTrpIconPhone(12)));
      }
      const copyText=tels.map(t=>{
        const f=expeFormatPhoneFR(t.numero);
        return t.service?(f+' ('+t.service+')'):f;
      }).join(', ');
      const copyTitle=tels.length>1?'Copier les téléphones':'Copier le téléphone';
      const copyToast=tels.length>1?'Téléphones copiés':'Téléphone copié';
      acts.appendChild(h('button',{type:'button',className:'expe-trp-act',title:copyTitle,
        onClick:e=>{e.stopPropagation();expeTrpCopyText(copyText,copyToast);}},
        iconEl('copy',12)));
    }
    cell.appendChild(acts);
  }
  return cell;
}

function renderExpeTranspList(){
  const rows=expeTrpFiltered();
  if(T.loading&&!rows.length){
    return h('div',{className:'expe-trp-empty'},'Chargement…');
  }
  if(!rows.length){
    const q=(T.filter||'').trim();
    return h('div',{className:'expe-trp-empty'},
      q?'Aucun résultat pour « '+escHtml(q)+' »':'Aucun transporteur enregistré.'
    );
  }
  const head=h('tr',null,
    h('th',null,'Transporteur'),
    h('th',null,'Note'),
    h('th',null,'Zones'),
    h('th',null,'Comparateur'),
    h('th',null,'Carburant'),
    h('th',null,'Contact'),
    h('th',null,'Tarif'),
    expeCanWrite()?h('th',{style:{width:'1%',whiteSpace:'nowrap'}},''):null
  );
  const body=rows.map(tr=>{
    const inactive=!Number(tr.actif);
    const zones=expeTrpZonesBadges(tr);
    const taxe=tr.taxe_carburant_pct!=null?Number(tr.taxe_carburant_pct):0;
    const services=expeTrpServiceBadges(tr);
    const isActive=!!Number(tr.actif);
    const curColor=tr.couleur||'';
    const nameCell=h('td',null,
      curColor?trpTag(tr.nom||'',tr.couleur):h('span',{className:'expe-trp-name'},escHtml(tr.nom||'')),
      inactive?h('span',{className:'expe-trp-badge-inactif'},'Inactif'):null
    );
    const tarifCell=tr.tarif_url
      ? h('td',{className:'expe-trp-tarif'},
          h('a',{href:expeTrpTarifUrl(tr.id),target:'_blank',rel:'noopener'},iconEl('file',12),' ',escHtml(tr.tarif_filename||'Tarif')))
      : h('td',{style:{color:'var(--muted)',fontSize:'12px'}},'—');
    const actionCell=expeCanWrite()?h('td',{style:{whiteSpace:'nowrap'}},
      h('div',{className:'expe-trp-actions'},
        h('button',{type:'button',className:'btn-ghost',title:'Modifier',onClick:()=>openTransporteurModal(tr.id)},iconEl('edit',14)),
        h('button',{type:'button',className:'btn-ghost',title:isActive?'Désactiver':'Réactiver',
          onClick:()=>toggleActif(tr.id,isActive?0:1)},iconEl('sliders',14))
      )
    ):null;
    const noteCell=h('td',null,
      h('div',{className:'expe-note-cell'},
        expeNoteBadge(tr),
        h('span',{className:'expe-note-cell-txt'},
          Number(tr.note_nb_avis||0)?(Number(tr.note_nb_avis)+' avis'):'note de départ')
      )
    );
    return h('tr',{className:inactive?'expe-trp-row-inactive':''},
      nameCell,
      noteCell,
      h('td',null,expeTrpBadgesCell(zones,'expe-trp-zone')),
      h('td',null,expeTrpBadgesCell(services,'expe-trp-svc')),
      h('td',{className:'expe-trp-num'},escHtml(String(taxe))+' %'),
      h('td',null,expeTrpContactCell(tr)),
      tarifCell,
      actionCell
    );
  });
  if(expeEnCartes()){
    return h('div',{className:'expe-cartes',style:{padding:'0 4px'}},
      ...rows.map(expeCarteTransp)
    );
  }
  return h('div',{className:'expe-trp-table-wrap'},
    h('table',{className:'table-std expe-trp-table'},h('thead',null,head),h('tbody',null,...body))
  );
}

function renderExpeTranspPanel(){
  const overlay=h('div',{className:'expe-trp-overlay'+(T.panelOpen?' open':'')});
  fermerSurFond(overlay,closeExpeTranspPanel);
  const panel=h('div',{className:'expe-trp-panel'+(T.panelOpen?' open':'')});
  const search=h('input',{
    id:'expe-trp-search',
    type:'search',
    className:'expe-trp-search',
    placeholder:'Rechercher un transporteur…',
    value:T.filter||'',
    onInput:e=>{T.filter=e.target.value;renderTransporteurs();}
  });
  search.addEventListener('keydown',e=>{
    if(e.key==='Escape'){T.filter='';renderTransporteurs();}
  });
  const headKids=[
    h('h2',null,'Transporteurs'),
    search,
  ];
  if(expeCanWrite()){
    headKids.splice(1,0,h('button',{type:'button',className:'btn btn-accent',onClick:()=>openTransporteurModal(null)},iconEl('plus',14),' Ajouter'));
  }
  panel.appendChild(h('div',{className:'expe-trp-head'},...headKids,
    h('button',{type:'button',className:'expe-trp-close',title:'Fermer',onClick:closeExpeTranspPanel},iconEl('x',18))
  ));
  const body=h('div',{className:'expe-trp-body'});
  body.appendChild(renderExpeTranspList());
  panel.appendChild(body);
  overlay.appendChild(panel);
  return overlay;
}

// Capacité du transporteur, en palettes : au-delà, le comparateur le déclare
// « capacité dépassée ». Vide = sans limite. Quand elle dépasse la grille
// messagerie à la palette, la fiche le dit : entre les deux, aucun prix.
function expeTrpChampCapacite(f){
  const grille=f.messagerie_grille_palettes_max;
  const aide=h('div',{className:'expe-trp-drop-hint'});
  const majAide=()=>{
    const n=expeTrpCapaciteSaisie();
    aide.textContent=(grille!=null&&n!=null&&n!==undefined&&n>grille)
      ?'La grille messagerie à la palette s\'arrête à '+grille+' palette'+(grille>1?'s':'')
        +' : de '+(grille+1)+' à '+n+', le comparateur n\'aura pas de prix.'
      :'';
    aide.style.display=aide.textContent?'':'none';
  };
  const inp=h('input',{type:'number',id:'expe-trp-capacite',min:'1',step:'1',
    value:f.palette_max!=null?String(f.palette_max):'',placeholder:'Sans limite'});
  inp.addEventListener('input',e=>{T.form.palette_max=e.target.value;majAide();});
  majAide();
  return h('div',{className:'expe-trp-field',style:{marginTop:'12px'}},
    h('label',{htmlFor:'expe-trp-capacite'},'Capacité max (palettes)'),inp,aide);
}

// Les sections du formulaire (identité, contact, zones, fichier tarif),
// partagées par la fenêtre et par la fiche ouverte dans la page.
function expeTrpSectionsForm(f,isEdit){
  const mkText=(label,key,opts)=>{
    const o=opts||{};
    const inp=h('input',{type:o.type||'text',value:f[key]!=null?String(f[key]):'',
      placeholder:o.placeholder||'',step:o.step,min:o.min});
    inp.addEventListener('input',e=>{T.form[key]=e.target.value;});
    return h('div',{className:'expe-trp-field'},h('label',null,label),inp);
  };
  const mkCheck=(label,key)=>{
    const cb=h('input',{type:'checkbox'});
    cb.checked=!!f[key];
    cb.addEventListener('change',e=>{T.form[key]=e.target.checked;});
    const row=h('label',{className:'expe-trp-check'},cb,h('span',null,label));
    return row;
  };
  // Langue des emails. Le pack de traduction FR/EN existait déjà mais
  // n'était jamais utilisé faute de savoir à qui écrire dans quelle langue :
  // le mail partait bilingue, les deux versions empilées.
  const langueSel=h('select',{style:{width:'100%',padding:'12px 16px',background:'var(--bg)',
    border:'1px solid var(--border)',borderRadius:'10px',color:'var(--text)',fontSize:'14px'}});
  [['fr','Français'],['en','English']].forEach(([v,l])=>{
    const o=h('option',{value:v},l);
    if((T.form.langue||'fr')===v)o.selected=true;
    langueSel.appendChild(o);
  });
  langueSel.addEventListener('change',e=>{T.form.langue=e.target.value;});
  const ident=h('div',{className:'expe-trp-sec'},
    h('div',{className:'expe-trp-sec-title'},'Identité'),
    mkText('Nom du transporteur *','nom'),
    mkText('Taxe carburant %','taxe_carburant_pct',{type:'number',step:'0.1',min:'0'}),
    h('div',{className:'expe-trp-field'},h('label',null,'Langue des emails'),langueSel)
  );
  const curColor=T.form.couleur||'';
  const swatches=TRP_PALETTE.map(c=>{
    const sw=document.createElement('div');
    sw.className='trp-cpk-sw'+(c===curColor?' sel':'');
    sw.style.background=c;
    sw.title=c;
    sw.addEventListener('click',()=>{
      T.form.couleur=c;
      render();
    });
    return sw;
  });
  const noColorBtn=document.createElement('div');
  noColorBtn.className='trp-cpk-sw trp-cpk-none'+(!curColor?' sel':'');
  noColorBtn.title='Aucune couleur';
  noColorBtn.addEventListener('click',()=>{
    T.form.couleur='';
    render();
  });
  const cpkGrid=document.createElement('div');
  cpkGrid.className='trp-cpk-grid';
  cpkGrid.appendChild(noColorBtn);
  swatches.forEach(sw=>cpkGrid.appendChild(sw));
  const preview=curColor
    ?trpTag(T.form.nom||'Aperçu',curColor)
    :h('span',{style:{color:'var(--muted)',fontSize:'12px'}},'Aucune couleur sélectionnée');
  const colorSec=h('div',{className:'expe-trp-field'},
    h('label',null,'Couleur du transporteur'),
    cpkGrid,
    h('div',{style:{marginTop:'8px'}},preview)
  );
  ident.appendChild(colorSec);
  // Portail (URL séparée)
  const portailVal=T.form.contact_portail_url||'';
  const portailInp=h('input',{type:'url',value:portailVal,placeholder:'https://…'});
  portailInp.addEventListener('input',e=>{T.form.contact_portail_url=e.target.value;});
  const portailRow=h('div',{className:'expe-trp-field expe-trp-portail-row'},
    h('label',null,'Portail transporteur (URL)'),
    h('div',{className:'expe-trp-portail-inp-wrap'},
      portailInp,
      portailVal?h('a',{className:'btn btn-ghost expe-trp-portail-open',href:portailVal,target:'_blank',rel:'noopener'},
        iconEl('external',14),' Ouvrir'):null
    )
  );

  // Liste d'emails dynamique
  if(!Array.isArray(T.form.contact_emails))T.form.contact_emails=[''];
  if(!T.form.contact_emails.length)T.form.contact_emails=[''];
  const emailsList=h('div',{className:'expe-trp-emails-list'});
  T.form.contact_emails.forEach((val,idx)=>{
    const inp=h('input',{type:'email',value:val||'',placeholder:'nom@domaine.fr'});
    inp.addEventListener('input',e=>{
      const arr=(T.form.contact_emails||[]).slice();
      arr[idx]=e.target.value;
      T.form.contact_emails=arr;
    });
    const removeBtn=h('button',{type:'button',className:'expe-trp-email-rm',title:'Retirer cette adresse',
      onClick:()=>{
        const arr=(T.form.contact_emails||[]).slice();
        arr.splice(idx,1);
        T.form.contact_emails=arr.length?arr:[''];
        render();
      }},iconEl('x',12));
    emailsList.appendChild(h('div',{className:'expe-trp-email-row'},inp,removeBtn));
  });
  const addEmailBtn=h('button',{type:'button',className:'btn btn-ghost expe-trp-email-add',
    onClick:()=>{
      const arr=(T.form.contact_emails||[]).slice();
      arr.push('');
      T.form.contact_emails=arr;
      render();
    }},iconEl('plus',12),' Ajouter une adresse');
  const emailsField=h('div',{className:'expe-trp-field'},
    h('label',null,'Adresses email'),
    emailsList,
    addEmailBtn
  );

  // Liste de téléphones dynamique : [{numero, service}]
  if(!Array.isArray(T.form.contact_tels)){
    // Migration legacy : si l'ancien champ contact_tel existe (string), on l'utilise
    const legacy=(T.form.contact_tel||'').trim();
    T.form.contact_tels=legacy?[{numero:legacy,service:''}]:[{numero:'',service:''}];
  }
  if(!T.form.contact_tels.length)T.form.contact_tels=[{numero:'',service:''}];
  const telsList=h('div',{className:'expe-trp-tels-list'});
  T.form.contact_tels.forEach((entry,idx)=>{
    const numVal=(entry&&entry.numero)||'';
    const svcVal=(entry&&entry.service)||'';
    const numInp=h('input',{type:'tel',value:numVal,placeholder:'06.68.69.18.03',className:'expe-trp-tel-num'});
    numInp.addEventListener('input',e=>{
      const arr=(T.form.contact_tels||[]).slice();
      const cur=Object.assign({},arr[idx]||{});
      cur.numero=e.target.value;
      arr[idx]=cur;
      T.form.contact_tels=arr;
    });
    const svcInp=h('input',{type:'text',value:svcVal,placeholder:'Service ou nom (facultatif)',className:'expe-trp-tel-svc'});
    svcInp.addEventListener('input',e=>{
      const arr=(T.form.contact_tels||[]).slice();
      const cur=Object.assign({},arr[idx]||{});
      cur.service=e.target.value;
      arr[idx]=cur;
      T.form.contact_tels=arr;
    });
    const removeTelBtn=h('button',{type:'button',className:'expe-trp-tel-rm',title:'Retirer ce numéro',
      onClick:()=>{
        const arr=(T.form.contact_tels||[]).slice();
        arr.splice(idx,1);
        T.form.contact_tels=arr.length?arr:[{numero:'',service:''}];
        render();
      }},iconEl('x',12));
    telsList.appendChild(h('div',{className:'expe-trp-tel-row'},numInp,svcInp,removeTelBtn));
  });
  const addTelBtn=h('button',{type:'button',className:'btn btn-ghost expe-trp-tel-add',
    onClick:()=>{
      const arr=(T.form.contact_tels||[]).slice();
      arr.push({numero:'',service:''});
      T.form.contact_tels=arr;
      render();
    }},iconEl('plus',12),' Ajouter un numéro');
  const telsField=h('div',{className:'expe-trp-field'},
    h('label',null,'Téléphones'),
    telsList,
    addTelBtn
  );

  const contact=h('div',{className:'expe-trp-sec'},
    h('div',{className:'expe-trp-sec-title'},'Contact'),
    mkText('Nom du contact','contact_nom'),
    portailRow,
    emailsField,
    telsField
  );
  const zones=h('div',{className:'expe-trp-sec'},
    h('div',{className:'expe-trp-sec-title'},'Zones desservies'),
    h('div',{className:'expe-trp-checks'},
      mkCheck('France','zone_france'),
      mkCheck('France hors Paris','zone_france_hors_paris'),
      mkCheck('Affrètement','zone_affretement'),
      mkCheck('Messagerie / Ramasse','zone_messagerie')
    ),
    expeTrpChampCapacite(f)
  );
  let fichier;
  if(isEdit){
    const tarifSec=h('div',{className:'expe-trp-sec'},
      h('div',{className:'expe-trp-sec-title'},'Fichier tarif source')
    );
    if(f.tarif_url){
      const row=h('div',{className:'expe-trp-tarif-row'},
        h('span',{style:{fontSize:'13px',color:'var(--text2)'}},iconEl('file',14),' ',escHtml(f.tarif_filename||'Fichier tarif')),
        h('a',{className:'btn btn-ghost',href:expeTrpTarifUrl(T.editId),target:'_blank',rel:'noopener'},'Voir'),
        h('button',{type:'button',className:'btn btn-danger',onClick:()=>deleteTarif(T.editId)},'Supprimer')
      );
      tarifSec.appendChild(row);
    }
    const drop=h('div',{className:'expe-trp-drop'+(T.uploadDrag?' drag':'')},
      h('div',{style:{fontSize:'13px',color:'var(--text2)'}},iconEl('upload',20),' Déposer un fichier ou cliquer'),
      h('div',{className:'expe-trp-drop-hint'},'Formats acceptés : PDF, Excel, image · max 10 Mo')
    );
    const fileInp=h('input',{type:'file',accept:'.pdf,.xlsx,.xls,.jpg,.jpeg,.png,.webp,.gif',style:{display:'none'}});
    const onPick=async file=>{
      if(!file)return;
      if(T.editId!=null){await uploadTarif(T.editId,file);}
      else{T.tarifFile=file;showToast('Fichier prêt — enregistrez pour envoyer.','info');render();}
    };
    fileInp.addEventListener('change',e=>{const file=e.target.files&&e.target.files[0];void onPick(file);});
    drop.addEventListener('click',()=>fileInp.click());
    drop.addEventListener('dragover',e=>{e.preventDefault();T.uploadDrag=true;render();});
    drop.addEventListener('dragleave',()=>{T.uploadDrag=false;render();});
    drop.addEventListener('drop',e=>{
      e.preventDefault();T.uploadDrag=false;
      const file=e.dataTransfer.files&&e.dataTransfer.files[0];
      void onPick(file);
    });
    if(T.tarifFile){
      drop.appendChild(h('div',{style:{marginTop:'8px',fontSize:'12px',color:'var(--accent)',fontWeight:'600'}},
        'Sélectionné : '+escHtml(T.tarifFile.name)));
    }
    tarifSec.appendChild(drop);
    tarifSec.appendChild(fileInp);
    fichier=tarifSec;
  }else{
    fichier=h('div',{className:'expe-trp-sec'},
      h('div',{className:'expe-trp-sec-title'},'Fichier tarif source'),
      h('p',{className:'expe-trp-drop-hint'},'Après création, ouvrez la fiche pour déposer un fichier tarif.')
    );
  }
  return {ident,contact,zones,fichier};
}

function renderExpeTransporteurModal(){
  if(!T.modalOpen)return null;
  // Fiche en page : pas de fenêtre. Si l'écran passe en cartes (téléphone),
  // la même fiche reprend sa fenêtre ; sur un autre onglet, elle attend.
  if(T.inline&&(expeTrpFicheInline()||S.expeTab!=='transporteurs'))return null;
  const isEdit=T.editId!=null;
  const f=T.form||{};
  const overlay=h('div',{className:'expe-trp-modal-overlay'});
  fermerSurFond(overlay,closeTransporteurModal);
  const box=h('div',{className:'expe-trp-modal'});
  box.appendChild(h('h3',null,isEdit?'Modifier le transporteur':'Ajouter un transporteur'));
  if(isEdit){
    box.appendChild(h('div',{className:'expe-trp-tabs'},
      h('button',{type:'button',className:'expe-trp-tab'+(T.modalTab==='fiche'?' active':''),onClick:()=>setTransporteurModalTab('fiche')},'Fiche'),
      h('button',{type:'button',className:'expe-trp-tab'+(T.modalTab==='tarifs'?' active':''),onClick:()=>setTransporteurModalTab('tarifs')},'Tarifs'),
      h('button',{type:'button',className:'expe-trp-tab'+(T.modalTab==='note'?' active':''),onClick:()=>setTransporteurModalTab('note')},'Suivi qualité')
    ));
  }
  if(isEdit&&T.modalTab==='tarifs'){
    box.appendChild(renderTarifsOnglet());
  }else if(isEdit&&T.modalTab==='note'){
    box.appendChild(renderExpeTrpNoteOnglet());
  }else{
    const sx=expeTrpSectionsForm(f,isEdit);
    box.appendChild(sx.ident);
    box.appendChild(sx.contact);
    box.appendChild(sx.zones);
    box.appendChild(sx.fichier);
  }
  const onFicheTab=!isEdit||T.modalTab==='fiche';
  box.appendChild(h('div',{className:'expe-trp-modal-actions'},
    h('button',{type:'button',className:'btn btn-ghost',onClick:closeTransporteurModal},'Annuler'),
    onFicheTab?h('button',{type:'button',className:'btn btn-accent',disabled:!!T.saving,onClick:()=>saveTransporteur()},
      T.saving?'Enregistrement…':'Enregistrer'):null
  ));
  overlay.appendChild(box);
  return overlay;
}

// ─── Référentiel : liste à gauche, fiche ouverte à droite ───────────
// Choix du 17/12/2026 (maquette « piste A ») : la fiche ne passe plus par une
// fenêtre. Elle se lit sur place, et chaque section se modifie à part — un
// numéro de téléphone ne demande plus de rouvrir tout le formulaire.

const EXPE_TRP_FILTRES=[
  {cle:'',lib:'Tous',test:()=>true},
  {cle:'messagerie',lib:'Messagerie',test:tr=>!!Number(tr.zone_messagerie)&&!!Number(tr.actif)},
  {cle:'affretement',lib:'Affrètement',test:tr=>!!Number(tr.zone_affretement)&&!!Number(tr.actif)},
  {cle:'inactifs',lib:'Inactifs',test:tr=>!Number(tr.actif)}
];

function expeTrpTypes(tr){
  const t=[];
  if(Number(tr.zone_messagerie))t.push('Messagerie');
  if(Number(tr.zone_affretement))t.push('Affrètement');
  return t;
}

// Passer d'un transporteur à l'autre garde l'onglet ouvert (Tarifs, Suivi
// qualité) : on compare des grilles, on ne recommence pas par la fiche.
function expeTrpChoisir(id){
  if(T.inline&&Number(T.editId)===Number(id))return;
  if(T.section&&!confirm('Modifications non enregistrées. Les abandonner ?'))return;
  const onglet=T.inline&&expeCanWrite()?(T.modalTab||'fiche'):'fiche';
  openTransporteurModal(id);
  if(onglet!=='fiche'&&T.modalOpen)setTransporteurModalTab(onglet);
}

function expeTrpVisibles(){
  const filtre=EXPE_TRP_FILTRES.find(x=>x.cle===T.typeFiltre)||EXPE_TRP_FILTRES[0];
  return expeTrpFiltered().filter(filtre.test);
}

// La page s'ouvre toujours sur une fiche (retour du 17/12/2026) : la
// dernière consultée sur ce poste, sinon la première de la liste. Posé dans
// l'état sans render() : appelé pendant le rendu de l'onglet.
const EXPE_TRP_DERNIER='mysifa.expe.transporteur';
function expeTrpRetenir(id){try{localStorage.setItem(EXPE_TRP_DERNIER,String(id));}catch(e){}}
function expeTrpOuvrirParDefaut(){
  if(T.modalOpen||T.loading||!expeTrpFicheEnPage())return;
  // L'adresse peut demander une fiche précise : elle passe d'abord.
  if(typeof _expeUrlPrete!=='undefined'&&!_expeUrlPrete)return;
  const rows=expeTrpVisibles();
  if(!rows.length)return;
  let dernier=null;
  try{dernier=Number(localStorage.getItem(EXPE_TRP_DERNIER));}catch(e){}
  const tr=rows.find(x=>Number(x.id)===dernier)||rows[0];
  T.editId=tr.id;
  T.form=expeTrpFormDepuis(tr);
  T.tarifFile=null;
  T.modalTab='fiche';
  T.section=null;
  T.inline=true;
  _tarifsReset();
  T.modalOpen=true;
}

function expeTrpVolet(){
  const search=h('input',{
    id:'expe-trp-page-search',
    type:'search',
    className:'expe-trp-search',
    placeholder:'Rechercher…','aria-label':'Rechercher un transporteur',
    value:T.filter||'',
    onInput:e=>{T.filter=e.target.value;renderTransporteurs();}
  });
  search.addEventListener('keydown',e=>{
    if(e.key==='Escape'){T.filter='';renderTransporteurs();}
  });
  const tous=expeTrpFiltered();
  const filtre=EXPE_TRP_FILTRES.find(x=>x.cle===T.typeFiltre)||EXPE_TRP_FILTRES[0];
  const pastilles=h('div',{className:'expe-trp-filtres'},
    ...EXPE_TRP_FILTRES.map(x=>h('button',{type:'button',
      className:'expe-trp-filtre'+(x.cle===filtre.cle?' active':''),
      onClick:()=>{T.typeFiltre=x.cle;renderTransporteurs();}},
      x.lib,h('span',{className:'expe-trp-filtre-n'},String(tous.filter(x.test).length)))));
  const rows=expeTrpVisibles();
  let lignes;
  if(T.loading&&!rows.length){
    lignes=h('div',{className:'expe-trp-empty'},'Chargement…');
  }else if(!rows.length){
    const q=(T.filter||'').trim();
    lignes=h('div',{className:'expe-trp-empty'},
      q?'Aucun résultat pour « '+q+' »':(T.list.length?'Aucun transporteur dans ce filtre.':'Aucun transporteur enregistré.'));
  }else{
    const selId=expeTrpFicheInline()?Number(T.editId):null;
    lignes=h('div',{className:'expe-trp-lignes'},...rows.map(tr=>{
      const inactif=!Number(tr.actif);
      const sous=expeTrpTypes(tr);
      if(inactif)sous.push('Inactif');
      const attrs={type:'button',
        className:'expe-trp-li'+(Number(tr.id)===selId?' sel':'')+(inactif?' inactif':''),
        onClick:()=>expeTrpChoisir(tr.id)};
      if(Number(tr.id)===selId)attrs['aria-current']='true';
      return h('button',attrs,
        h('span',{className:'expe-trp-li-dot',style:{background:tr.couleur||'var(--border)'}}),
        h('span',{className:'expe-trp-li-txt'},
          h('span',{className:'expe-trp-li-nom'},tr.nom||'—'),
          h('span',{className:'expe-trp-li-sub'},sous.join(' · ')||'Aucune zone')),
        expeNoteBadge(tr));
    }));
  }
  return h('aside',{className:'expe-trp-volet'},
    h('div',{className:'expe-trp-volet-head'},
      search,
      expeCanWrite()?h('button',{type:'button',className:'btn btn-accent',title:'Ajouter un transporteur',
        onClick:()=>openTransporteurModal(null)},iconEl('plus',14),' Ajouter'):null),
    pastilles,
    lignes);
}

function expeTrpLigneKv(lib,val){
  return [h('dt',null,lib),h('dd',null,val==null||val===''?'—':val)];
}

// Une section de la fiche : lecture, ou formulaire avec ses deux boutons.
// Une seule section se modifie à la fois — l'enregistrement envoie la fiche
// entière, une deuxième section ouverte serait enregistrée sans qu'on le voie.
function expeTrpCarteSection(titre,cle,lecture,form,tr){
  const edition=cle&&T.section===cle;
  const head=h('div',{className:'expe-trp-fc-head'},h('h3',null,titre),
    cle&&expeCanWrite()&&!T.section?h('button',{type:'button',className:'btn expe-trp-btn-sec expe-trp-btn-petit',
      onClick:()=>{T.form=expeTrpFormDepuis(tr);T.section=cle;render();}},'Modifier'):null);
  if(!edition)return h('section',{className:'expe-trp-fc'},head,lecture);
  return h('section',{className:'expe-trp-fc edition'},head,form,
    h('div',{className:'expe-trp-fc-actions'},
      h('button',{type:'button',className:'btn expe-trp-btn-sec',disabled:!!T.saving,
        onClick:()=>{T.form=expeTrpFormDepuis(tr);T.section=null;render();}},'Annuler'),
      h('button',{type:'button',className:'btn btn-accent',disabled:!!T.saving,onClick:()=>saveTransporteur()},
        T.saving?'Enregistrement…':'Enregistrer')));
}

function expeTrpFicheLecture(tr){
  const sx=expeTrpSectionsForm(T.form||{},true);
  const taxe=tr.taxe_carburant_pct!=null?String(tr.taxe_carburant_pct).replace('.',',')+' %':'—';
  const ident=h('dl',{className:'expe-trp-kv'},
    ...expeTrpLigneKv('Nom',tr.nom||''),
    ...expeTrpLigneKv('Taxe carburant',taxe),
    ...expeTrpLigneKv('Langue des emails',(tr.langue||'fr')==='en'?'English':'Français'),
    ...expeTrpLigneKv('Couleur',tr.couleur?trpTag(tr.nom||'',tr.couleur):'Aucune'));

  const emails=expeTrpReadEmails(tr);
  const tels=expeTrpReadTels(tr).filter(t=>t&&String(t.numero||'').trim());
  const portail=expeTrpReadPortail(tr);
  const contact=h('dl',{className:'expe-trp-kv'},
    ...expeTrpLigneKv('Interlocuteur',tr.contact_nom||''),
    ...expeTrpLigneKv('Emails',emails.length?h('div',{className:'expe-trp-liste-v'},
      ...emails.map(e=>h('a',{href:'mailto:'+e},e))):''),
    ...expeTrpLigneKv('Téléphones',tels.length?h('div',{className:'expe-trp-liste-v'},
      ...tels.map(t=>h('span',null,h('a',{href:'tel:'+String(t.numero).replace(/[^0-9+]/g,'')},t.numero),
        t.service?h('span',{className:'expe-trp-muted'},' · '+t.service):null))):''),
    ...expeTrpLigneKv('Portail',portail?h('a',{href:portail,target:'_blank',rel:'noopener'},'Ouvrir le portail'):''));

  const zonesLib=expeTrpZonesBadges(tr);
  const cap=tr.palette_max!=null&&tr.palette_max!==''?Number(tr.palette_max):null;
  const grille=tr.messagerie_grille_palettes_max!=null?Number(tr.messagerie_grille_palettes_max):null;
  const acceptes=[];
  if(Number(tr.accepte_poids))acceptes.push('Poids');
  if(Number(tr.accepte_palette))acceptes.push('Palette');
  let grilleVal='';
  if(grille!=null){
    const ecart=cap!=null&&cap>grille?(grille+1===cap?String(cap):(grille+1)+' à '+cap):'';
    grilleVal=h('span',null,'jusqu\'à '+grille+' palette'+(grille>1?'s':''),
      ecart?h('span',{className:'expe-trp-alerte',
        title:'Le comparateur n\'a pas de prix messagerie pour '+ecart+' palettes.'},
        ' · '+ecart+' sans prix'):null);
  }
  const zones=h('div',null,
    h('div',{className:'expe-trp-chips',style:{margin:'0 0 12px'}},
      ...(zonesLib.length?zonesLib.map(z=>h('span',{className:'expe-trp-chip'},z))
        :[h('span',{className:'expe-trp-muted'},'Aucune zone')])),
    h('dl',{className:'expe-trp-kv'},
      ...expeTrpLigneKv('Capacité max',cap!=null?cap+' palette'+(cap>1?'s':''):'Sans limite'),
      ...expeTrpLigneKv('Grille palettes',grilleVal),
      ...expeTrpLigneKv('Tarifs acceptés',acceptes.join(' · '))));

  let fichier;
  if(expeCanWrite()){
    fichier=sx.fichier;
  }else{
    fichier=tr.tarif_url
      ?h('a',{href:expeTrpTarifUrl(tr.id),target:'_blank',rel:'noopener'},iconEl('file',14),' ',tr.tarif_filename||'Fichier tarif')
      :h('span',{className:'expe-trp-muted'},'Aucun fichier.');
  }
  return h('div',{className:'expe-trp-fiche-grille'},
    expeTrpCarteSection('Identité et tarification','ident',ident,sx.ident,tr),
    expeTrpCarteSection('Contact','contact',contact,sx.contact,tr),
    expeTrpCarteSection('Zones et capacité','zones',zones,sx.zones,tr),
    expeTrpCarteSection('Fichier tarif source',null,fichier,null,tr));
}

function expeTrpFichePage(){
  const tr=(T.list||[]).find(x=>Number(x.id)===Number(T.editId));
  if(!tr)return h('div',{className:'expe-trp-vide'},'Transporteur introuvable.');
  const actif=!!Number(tr.actif);
  const chips=expeTrpTypes(tr).map(t=>h('span',{className:'expe-trp-chip ac'},t));
  if(tr.taxe_carburant_pct!=null)chips.push(h('span',{className:'expe-trp-chip'},
    'Carburant '+String(tr.taxe_carburant_pct).replace('.',',')+' %'));
  if(tr.palette_max!=null&&tr.palette_max!=='')chips.push(h('span',{className:'expe-trp-chip'},'Max '+tr.palette_max+' pal.'));
  if(!actif)chips.push(h('span',{className:'expe-trp-chip'},'Inactif'));
  const nbAvis=Number(tr.note_nb_avis||0);
  const tete=h('div',{className:'expe-trp-fh'},
    h('span',{className:'expe-trp-fh-pastille',style:{background:tr.couleur||'var(--bg)'}}),
    h('div',{className:'expe-trp-fh-id'},
      h('h2',null,tr.nom||'—'),
      h('div',{className:'expe-trp-chips'},...chips)),
    h('div',{className:'expe-trp-fh-note'},expeNoteBadge(tr),
      h('span',null,nbAvis?(nbAvis+' avis'):'note de départ')),
    h('div',{className:'expe-trp-fh-actions'},
      expeCanWrite()?h('button',{type:'button',className:'btn expe-trp-btn-sec',
        onClick:()=>toggleActif(tr.id,actif?0:1)},actif?'Désactiver':'Réactiver'):null));
  const onglets=[['fiche','Fiche']];
  if(expeCanWrite()){onglets.push(['tarifs','Tarifs']);onglets.push(['note','Suivi qualité']);}
  const tab=onglets.some(o=>o[0]===T.modalTab)?T.modalTab:'fiche';
  const barre=h('div',{className:'expe-trp-tabs',role:'tablist'},
    ...onglets.map(([k,l])=>h('button',{type:'button',role:'tab','aria-selected':tab===k?'true':'false',
      className:'expe-trp-tab'+(tab===k?' active':''),
      onClick:()=>{
        if(tab===k)return;
        if(T.section&&!confirm('Modifications non enregistrées. Les abandonner ?'))return;
        T.section=null;setTransporteurModalTab(k);
      }},l)));
  let contenu;
  if(tab==='tarifs')contenu=h('div',{className:'expe-trp-panneau-onglet'},renderTarifsOnglet());
  else if(tab==='note')contenu=h('div',{className:'expe-trp-panneau-onglet'},renderExpeTrpNoteOnglet());
  else contenu=expeTrpFicheLecture(tr);
  return h('div',{className:'expe-trp-detail'},tete,barre,contenu);
}

function renderExpeTransporteurs(){
  if(!T.pageLoaded&&!T.loading){
    T.pageLoaded=true;
    void loadTransporteurs();
  }
  if(!N.thematiquesChargees&&!N.thematiquesEnCours)void expeChargerThematiques();
  if(!expeEnCartes()){
    expeTrpOuvrirParDefaut();
    const droite=expeTrpFicheInline()?expeTrpFichePage()
      :h('div',{className:'expe-trp-detail'},h('div',{className:'expe-trp-vide'},
        T.loading?'Chargement…':'Aucun transporteur dans cette liste.'));
    return h('div',{className:'expe-trp-page'},
      h('div',{className:'expe-trp-split'},expeTrpVolet(),droite),
      renderExpeThematiquesSection()
    );
  }
  const search=h('input',{
    id:'expe-trp-page-search',
    type:'search',
    className:'expe-trp-search',
    placeholder:'Rechercher un transporteur…',
    value:T.filter||'',
    onInput:e=>{T.filter=e.target.value;renderTransporteurs();}
  });
  search.addEventListener('keydown',e=>{
    if(e.key==='Escape'){T.filter='';renderTransporteurs();}
  });
  const headKids=[
    search,
    h('button',{type:'button',className:'btn btn-ghost',onClick:openExpeTranspPanel},iconEl('layers',14),' Panneau latéral'),
    expeCanWrite()?h('button',{type:'button',className:'btn btn-accent',onClick:()=>openTransporteurModal(null)},iconEl('plus',14),' Ajouter'):null
  ];
  return h('div',{className:'expe-trp-page'},
    h('div',{className:'expe-trp-page-head'},...headKids),
    renderExpeTranspList(),
    renderExpeThematiquesSection()
  );
}
"""

EXPE_COMPARATEUR_CSS = r"""
/* ── MyExpé — comparateur tarifs (API) ── */
.expe-cmp-wrap{max-width:640px}
.expe-cmp-title{font-size:15px;font-weight:700;color:var(--text);margin:0 0 14px}
.expe-cmp-form{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:18px 20px;margin-bottom:4px}
.expe-cmp-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px 12px;margin-bottom:16px}
@media(max-width:520px){.expe-cmp-grid{grid-template-columns:1fr}}
.expe-cmp-label{display:flex;flex-direction:column;gap:6px;font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--text2)}
.expe-cmp-inp{background:color-mix(in srgb,var(--bg) 88%,var(--card));border:1px solid var(--border);border-radius:10px;
  padding:12px 16px;color:var(--text);font-size:14px;font-family:inherit;outline:none;width:100%;
  transition:border-color .15s,box-shadow .15s,background .15s}
.expe-cmp-inp:hover{background:color-mix(in srgb,var(--bg) 72%,var(--card));border-color:color-mix(in srgb,var(--accent) 25%,var(--border))}
.expe-cmp-inp:focus{background:var(--bg);border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 12%,transparent)}
.expe-cmp-inp:is(select){cursor:pointer;appearance:none;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='%2394a3b8' stroke-width='2'%3E%3Cpath d='M6 9l6 6 6-6'/%3E%3C/svg%3E");
  background-repeat:no-repeat;background-position:right 14px center;padding-right:40px}
body.light .expe-cmp-inp{background:var(--bg)}
body.light .expe-cmp-inp:hover{background:color-mix(in srgb,var(--bg) 94%,var(--border))}
body.light .expe-cmp-inp:focus{background:var(--card)}
.expe-cmp-form-actions{display:flex;justify-content:flex-start}
.expe-cmp-btn{background:var(--accent);color:var(--bg);border:none;border-radius:10px;padding:12px 24px;font-weight:700;font-size:14px;cursor:pointer;font-family:inherit}
.expe-cmp-btn:hover:not(:disabled){filter:brightness(1.05)}
.expe-cmp-btn:disabled{opacity:.5;cursor:not-allowed}
.expe-cmp-results{margin-top:24px}
.expe-cmp-card{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:16px;position:relative}
.expe-cmp-card.best{border-color:var(--accent)}
.expe-cmp-card-cont{margin-left:8px;border-left:2px solid var(--border);border-top-left-radius:0;border-bottom-left-radius:0}
.expe-cmp-badge{position:absolute;top:12px;right:12px;background:var(--accent);color:var(--bg);font-size:11px;font-weight:700;padding:3px 8px;border-radius:6px}
.expe-cmp-methode-badge{display:inline-block;background:var(--accent-bg);color:var(--accent);border-radius:6px;font-size:11px;font-weight:600;padding:2px 8px}
.expe-cmp-card-header{display:flex;flex-direction:column;align-items:flex-start;gap:4px;margin-bottom:8px}
.expe-cmp-card-name{font-size:15px;font-weight:700;color:var(--text)}
.expe-cmp-card-ident{display:inline-flex;align-items:center;gap:8px;flex-wrap:wrap}
.expe-cmp-card-price-row{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.expe-cmp-card-price{font-size:18px;font-weight:700;color:var(--text)}
.expe-cmp-card.best .expe-cmp-card-price{color:var(--accent)}
.expe-cmp-card-price-ht{font-size:12px;color:var(--muted)}
.expe-cmp-cards{display:flex;flex-direction:column;gap:8px}
.expe-cmp-ne-row{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:12px 16px;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
"""

EXPE_COMPARATEUR_JS = r"""
// Pays du comparateur : (code ISO, libellé), depuis EXPE_PAYS_DESTINATION.
const EXPE_CMP_PAYS=__EXPE_CMP_PAYS__;
const EXPE_CMP_PAYS_DEFAUT=__EXPE_CMP_PAYS_DEFAUT__;

// ── MyExpé — comparateur tarifs (API expe_tarifs) ─────────────────

function expeCompareIcon(size){
  const s=size||16;
  const el=document.createElementNS('http://www.w3.org/2000/svg','svg');
  el.setAttribute('width',s);el.setAttribute('height',s);el.setAttribute('viewBox','0 0 24 24');
  el.setAttribute('fill','none');el.setAttribute('stroke','currentColor');el.setAttribute('stroke-width','2');
  el.setAttribute('stroke-linecap','round');el.setAttribute('stroke-linejoin','round');
  el.innerHTML='<line x1="2" y1="12" x2="22" y2="12"/><path d="M6 12l-4 8h8L6 12z"/><path d="M18 12l-4 8h8L18 12z"/><line x1="12" y1="2" x2="12" y2="12"/>';
  return el;
}

function renderResultatsComparateur(data){
  // Memorise avant de dessiner : un render() global reconstruit le conteneur
  // et ferait disparaitre la comparaison qu'on vient de lancer.
  if(data!==undefined)S.comparateur_resultats=data;
  const el=document.getElementById('cmp-resultats');
  if(!el)return;
  if(!data){el.innerHTML='';return;}
  const elig=data.eligibles||[];
  const noelig=data.non_eligibles||[];
  if(!elig.length&&!noelig.length){
    el.innerHTML='<p style="color:var(--muted);font-size:13px">Aucun résultat.</p>';
    return;
  }
  let html='';
  if(data.departement_deduit){
    html+='<p style="font-size:12px;color:var(--muted);margin:0 0 16px">Département déduit du code postal : <strong>'+escHtml(data.departement_deduit)+'</strong></p>';
  }else if(data.zone_deduite){
    html+='<p style="font-size:12px;color:var(--muted);margin:0 0 16px">'+escHtml(data.pays_libelle||data.pays||'')
      +' · zone tarifaire déduite du code postal : <strong>'+escHtml(data.zone_deduite)+'</strong></p>';
  }
  if(elig.length){
    const nbTrp=new Set(elig.map(e=>e.transporteur_id)).size;
    html+='<div style="margin-bottom:24px"><div style="font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--text2);margin-bottom:10px">'
      +nbTrp+' transporteur'+(nbTrp>1?'s':'')+' éligible'+(nbTrp>1?'s':'')
      +'</div><div class="expe-cmp-cards">';
    elig.forEach((e,i)=>{
      const mc=!!e.moins_cher;
      const prev=i>0?elig[i-1]:null;
      const isCont=prev&&prev.transporteur_id===e.transporteur_id;
      const methode=e.methode_tarification||'';
      const cardCls='expe-cmp-card'+(mc?' best':'')+(isCont?' expe-cmp-card-cont':'');
      let header='';
      if(!isCont){
        // La note de confiance est posée à côté du nom : le prix seul ne suffit
        // pas à choisir, et personne n'ira l'ouvrir dans le référentiel au
        // moment de comparer.
        let ident='';
        const couleur=getTrpColor(e.transporteur_id);
        if(couleur){
          const bg=couleur;
          const r2=parseInt(bg.slice(1,3),16),g2=parseInt(bg.slice(3,5),16),b2=parseInt(bg.slice(5,7),16);
          const lum=(0.299*r2+0.587*g2+0.114*b2)/255;
          const fg=lum>0.55?'#1e293b':'#f1f5f9';
          ident+='<span class="expe-trp-tag" style="background:'+escHtml(bg)+';color:'+fg+'">'+escHtml(e.transporteur)+'</span>';
        }else{
          ident+='<span class="expe-cmp-card-name">'+escHtml(e.transporteur)+'</span>';
        }
        header+='<span class="expe-cmp-card-ident">'+expeNoteBadgeHtml(e)+ident+'</span>';
      }
      if(methode){
        header+='<span class="expe-cmp-methode-badge">'+escHtml(methode)+'</span>';
      }
      html+='<div class="'+cardCls+'">'
        +(mc?'<span class="expe-cmp-badge">Moins cher</span>':'')
        +(header?'<div class="expe-cmp-card-header">'+header+'</div>':'')
        +'<div class="expe-cmp-card-price-row">'
        +'<span class="expe-cmp-card-price">'+Number(e.prix_ht).toFixed(2)+' €</span>'
        +'<span class="expe-cmp-card-price-ht">HT</span></div>'
        +'<details style="font-size:12px;color:var(--text2)"><summary style="cursor:pointer;color:var(--muted);margin-bottom:4px">Détail du calcul</summary>'
        +'<div style="margin-top:8px;padding:10px;background:var(--bg);border-radius:8px;display:flex;flex-direction:column;gap:4px">'
        +'<div>Méthode : '+escHtml(methode)+'</div>'
        +'<div>Base : '+escHtml((e.detail_calcul&&e.detail_calcul.base)||'')+'</div>'
        +((e.detail_calcul&&e.detail_calcul.frais)||[]).map(fr=>'<div>'+escHtml(fr.libelle)+' : '+escHtml(fr.detail)+'</div>').join('')
        +'<div style="border-top:1px solid var(--border);margin-top:6px;padding-top:6px;font-weight:700;color:var(--text)">Total : '+Number(e.prix_ht).toFixed(2)+' € HT</div>'
        +'</div></details></div>';
    });
    html+='</div></div>';
  }
  if(noelig.length){
    html+='<details style="margin-top:8px"><summary style="font-size:12px;color:var(--muted);cursor:pointer">'
      +noelig.length+' transporteur'+(noelig.length>1?'s':'')+' non éligible'+(noelig.length>1?'s':'')+' — voir les raisons</summary>'
      +'<div style="margin-top:8px;display:flex;flex-direction:column;gap:6px">';
    noelig.forEach(ne=>{
      html+='<div class="expe-cmp-ne-row"><span class="expe-cmp-card-ident" style="font-size:13px;color:var(--text2)">'
        +expeNoteBadgeHtml(ne)+escHtml(ne.transporteur)+'</span>'
        +'<span style="font-size:12px;color:var(--muted)">'+escHtml(ne.raison)+'</span></div>';
    });
    html+='</div></details>';
  }
  el.innerHTML=html;
}

async function lancerComparateur(){
  const poids=parseFloat(document.getElementById('cmp-poids')&&document.getElementById('cmp-poids').value)||0;
  const nb_palette=parseFloat(document.getElementById('cmp-pal')&&document.getElementById('cmp-pal').value)||0;
  const cp=(document.getElementById('cmp-cp')&&document.getElementById('cmp-cp').value||'').trim();
  const type_envoi=document.getElementById('cmp-type')&&document.getElementById('cmp-type').value||'messagerie';
  const pays_destination=document.getElementById('cmp-pays')&&document.getElementById('cmp-pays').value||EXPE_CMP_PAYS_DEFAUT;
  if(!cp){showToast('Code postal destination obligatoire','danger');return;}
  if(!poids&&!nb_palette){showToast('Saisir au moins un poids ou un nombre de palettes','danger');return;}
  S.comparateur_form={poids_total_kg:poids,nb_palette,code_postal_destination:cp,pays_destination,type_envoi};
  const btn=document.getElementById('btn-comparer');
  const resEl=document.getElementById('cmp-resultats');
  if(btn){btn.disabled=true;btn.textContent='Calcul en cours...';}
  if(resEl)resEl.innerHTML='<p style="color:var(--muted);font-size:13px">Calcul en cours...</p>';
  try{
    const data=await api('/api/expe/comparateur',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({poids_total_kg:poids,nb_palette,code_postal_destination:cp,pays_destination,type_envoi})
    });
    renderResultatsComparateur(data);
  }catch(e){
    showToast(e.message||'Erreur lors du calcul','danger');
    S.comparateur_resultats=null;
    if(resEl)resEl.innerHTML='';
  }finally{
    if(btn){btn.disabled=false;btn.textContent='Comparer';}
  }
}

function renderExpeComparateurTarifs(){
  const f=S.comparateur_form||{};
  // Chaque frappe est recopiee dans S.comparateur_form. Sans cela, la valeur
  // ne vivait que dans le DOM : le moindre render() reconstruisait le
  // formulaire depuis un S vide et effacait la saisie en cours.
  const champKey={'cmp-poids':'poids_total_kg','cmp-pal':'nb_palette','cmp-cp':'code_postal_destination',
    'cmp-pays':'pays_destination','cmp-type':'type_envoi'};
  const memoriser=(id,valeur)=>{
    if(!S.comparateur_form)S.comparateur_form={};
    const k=champKey[id];
    if(k)S.comparateur_form[k]=valeur;
  };
  const mkInp=(id,type,val,placeholder,extra)=>{
    const o=extra||{};
    const inp=h('input',{id,type,value:val!=null&&val!==''?String(val):'',placeholder,className:'expe-cmp-inp'});
    if(o.step)inp.step=o.step;
    if(o.min!=null)inp.min=o.min;
    inp.addEventListener('input',e=>memoriser(id,e.target.value));
    return inp;
  };
  const typeSel=h('select',{id:'cmp-type',className:'expe-cmp-inp'},
    h('option',{value:'messagerie',selected:(f.type_envoi||'messagerie')==='messagerie'},'Messagerie'),
    h('option',{value:'ramasse',selected:f.type_envoi==='ramasse'},'Ramasse'),
    h('option',{value:'affretement',selected:f.type_envoi==='affretement'},'Affrètement')
  );
  // Pays : référentiel de config (EXPE_PAYS_DESTINATION). Hors France, la
  // recherche passe par les zones préfixées du code pays (BE10, NL30…).
  const paysSel=h('select',{id:'cmp-pays',className:'expe-cmp-inp'},
    ...EXPE_CMP_PAYS.map(([code,lib])=>h('option',{value:code,
      selected:(f.pays_destination||EXPE_CMP_PAYS_DEFAUT)===code},lib)));
  paysSel.addEventListener('change',e=>memoriser('cmp-pays',e.target.value));
  const btn=h('button',{id:'btn-comparer',type:'button',className:'expe-cmp-btn'},'Comparer');
  btn.addEventListener('click',()=>void lancerComparateur());
  const resetBtn=h('button',{type:'button',className:'btn-ghost',style:{marginLeft:'8px'}},'Remettre à 0');
  resetBtn.addEventListener('click',()=>{
    document.getElementById('cmp-poids').value='';
    document.getElementById('cmp-pal').value='';
    document.getElementById('cmp-cp').value='';
    document.getElementById('cmp-type').value='messagerie';
    document.getElementById('cmp-pays').value=EXPE_CMP_PAYS_DEFAUT;
    document.getElementById('cmp-resultats').innerHTML='';
    S.comparateur_resultats=null;
    S.comparateur_form={poids_total_kg:'',nb_palette:'',code_postal_destination:'',
      pays_destination:EXPE_CMP_PAYS_DEFAUT,type_envoi:'messagerie'};
  });
  const grid=h('div',{className:'expe-cmp-grid'},
    h('label',{className:'expe-cmp-label'},'Poids total (kg)',mkInp('cmp-poids','number',f.poids_total_kg,'ex : 340',{step:'0.1',min:'0'})),
    h('label',{className:'expe-cmp-label'},'Nombre de palettes',mkInp('cmp-pal','number',f.nb_palette,'ex : 3',{step:'1',min:'0'})),
    h('label',{className:'expe-cmp-label'},'Code postal destination',mkInp('cmp-cp','text',f.code_postal_destination,'ex : 75011')),
    h('label',{className:'expe-cmp-label'},'Pays',paysSel),
    h('label',{className:'expe-cmp-label'},'Type d\'envoi',typeSel)
  );
  [].forEach.call(grid.querySelectorAll('input'),inp=>{
    inp.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();void lancerComparateur();}});
  });
  [typeSel,paysSel].forEach(s=>s.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();void lancerComparateur();}}));
  typeSel.addEventListener('change',e=>memoriser('cmp-type',e.target.value));
  const wrap=h('div',{id:'section-comparateur',className:'expe-cmp-wrap'},
    h('h2',{className:'expe-cmp-title'},'Comparer les transporteurs'),
    h('div',{className:'expe-cmp-form'},
      grid,
      h('div',{className:'expe-cmp-form-actions'},btn,resetBtn)
    ),
    h('div',{id:'cmp-resultats',className:'expe-cmp-results'})
  );
  if(S.comparateur_resultats){
    requestAnimationFrame(()=>renderResultatsComparateur(S.comparateur_resultats));
  }
  return wrap;
}

// Type d'envoi proposé pour un nombre de palettes. Plus de seuil écrit dans
// le code : la messagerie reste proposée tant qu'un transporteur actif de
// messagerie a une grille à la palette qui couvre ce nombre, dans la limite
// de sa capacité. Les grilles qui montent, le seuil monte avec elles.
// Liste des transporteurs pas encore chargée : rien à comparer, on garde le
// type demandé (messagerie par défaut) plutôt que de deviner un camion.
function expeSeuilPalettesMessagerie(){
  let seuil=0;
  for(const tr of (T.list||[])){
    if(!Number(tr.actif)||!Number(tr.zone_messagerie))continue;
    let cap=tr.messagerie_grille_palettes_max!=null?Number(tr.messagerie_grille_palettes_max):0;
    if(tr.palette_max!=null&&tr.palette_max!=='')cap=Math.min(cap,Number(tr.palette_max));
    if(cap>seuil)seuil=cap;
  }
  return seuil;
}
function expeTypeEnvoiPourPalettes(nb,defaut){
  const n=Number(nb)||0;
  const repli=defaut||'messagerie';
  if(n<=0||!(T.list||[]).length)return repli;
  return n>expeSeuilPalettesMessagerie()?'affretement':repli;
}

async function ouvrirComparateurDepuisDepart(departId,poids,nb_palette,cp){
  try{ if(!T.list.length&&!T.loading)await loadTransporteurs(); }catch(_e){}
  const typeEnvoi=expeTypeEnvoiPourPalettes(nb_palette);
  S.comparateur_form={
    poids_total_kg:poids,
    nb_palette:nb_palette,
    code_postal_destination:cp,
    pays_destination:EXPE_CMP_PAYS_DEFAUT,
    type_envoi:typeEnvoi,
    _source_depart_id:departId
  };
  set({expeTab:'comparateur'});
  requestAnimationFrame(()=>{
    requestAnimationFrame(()=>{
      const fPoids=document.getElementById('cmp-poids');
      const fPal=document.getElementById('cmp-pal');
      const fCp=document.getElementById('cmp-cp');
      const fType=document.getElementById('cmp-type');
      if(fPoids)fPoids.value=poids||'';
      if(fPal)fPal.value=nb_palette||'';
      if(fCp)fCp.value=cp||'';
      if(fType)fType.value=typeEnvoi;
      const fPays=document.getElementById('cmp-pays');
      if(fPays)fPays.value=EXPE_CMP_PAYS_DEFAUT;
      if(typeof lancerComparateur==='function')void lancerComparateur();
    });
  });
}
""".replace("__EXPE_CMP_PAYS__", json.dumps([list(p) for p in pays_destination()], ensure_ascii=False)).replace(
    "__EXPE_CMP_PAYS_DEFAUT__", json.dumps(code_pays_defaut())
)

EXPE_DEVIS_JS = r"""
// ── MyExpé — devis & prospects ───────────────────────────────────

function expeDevisIcon(size){
  const s=size||16;
  const el=document.createElementNS('http://www.w3.org/2000/svg','svg');
  el.setAttribute('width',s);el.setAttribute('height',s);el.setAttribute('viewBox','0 0 24 24');
  el.setAttribute('fill','none');el.setAttribute('stroke','currentColor');el.setAttribute('stroke-width','2');
  el.setAttribute('stroke-linecap','round');el.setAttribute('stroke-linejoin','round');
  el.innerHTML='<path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"/><polyline points="22,6 12,13 2,6"/>';
  return el;
}

function ouvrirDevisDepuisDepart(departId,poids,nb_palette,cp){
  set({expeTab:'devis'});
  requestAnimationFrame(()=>{
    void ouvrirModalNouvelleDemande({
      id:departId,
      poids_total_kg:poids,
      nb_palette:nb_palette,
      code_postal_destination:cp
    });
  });
}

function fermerExpeDevisModal(){
  set({expeDevisModal:null});
}

async function chargerDemandes(){
  const statut=S.devis_filtre||'ouverte';
  const q=(S.devis_q||'').trim();
  const jeton=(S._devisChargeJeton=(S._devisChargeJeton||0)+1);
  let rows;
  try{
    rows=await api('/api/expe/devis/demandes?statut='+encodeURIComponent(statut)
      +(q?'&q='+encodeURIComponent(q):''))||[];
  }catch(e){
    showToast(e.message||'Chargement impossible','danger');
    rows=[];
  }
  // Une frappe rapide lance plusieurs requêtes : seule la dernière s'affiche.
  if(jeton!==S._devisChargeJeton)return;
  S.devis_demandes=rows;
  // Le champ de recherche est reconstruit par render() : on lui rend le
  // focus et la position du curseur si l'utilisateur était en train de taper.
  const ae=document.activeElement;
  const garder=ae&&ae.id==='expe-devis-search';
  const c0=garder?ae.selectionStart:null, c1=garder?ae.selectionEnd:null;
  render();
  if(garder){
    const el=document.getElementById('expe-devis-search');
    if(el){el.focus();try{el.setSelectionRange(c0,c1);}catch(_e){}}
  }
}

let _expeDevisSearchT=null;
function planifierRechercheDevis(){
  if(_expeDevisSearchT)clearTimeout(_expeDevisSearchT);
  _expeDevisSearchT=setTimeout(()=>{void chargerDemandes();},300);
}

async function chargerProspects(){
  try{
    S.prospects=await api('/api/expe/prospects')||[];
  }catch(e){
    showToast(e.message||'Chargement impossible','danger');
    S.prospects=[];
  }
  render();
}

// Wizard en trois écrans : les infos générales, les détails et la pièce
// jointe, puis les transporteurs — d'où l'envoi peut partir directement.
// L'ancien formulaire d'un bloc obligeait à créer d'abord, puis à rouvrir la
// demande pour l'envoyer : deux gestes pour une seule intention.
async function ouvrirModalNouvelleDemande(departPreRempli){
  const d=departPreRempli||{};
  // La liste sert à proposer le type d'envoi : chargée avant le formulaire.
  if(d.nb_palette){ try{ if(!T.list.length&&!T.loading)await loadTransporteurs(); }catch(_e){} }
  set({expeDevisModal:{type:'nouvelle',step:1,departId:d.id||null,checks:{},form:{
    client:d.client||'',
    poids_total_kg:d.poids_total_kg!=null?String(d.poids_total_kg):'',
    nb_palette:d.nb_palette!=null?String(d.nb_palette):'',
    code_postal_destination:d.code_postal_destination||'',
    pays_destination:d.pays_destination||EXPE_DEVIS_PAYS_DEFAUT,
    adresse_livraison:d.adresse_livraison||'',
    type_envoi:expeTypeEnvoiPourPalettes(d.nb_palette,d.type_envoi||'messagerie'),
    type_palette:'',
    contraintes:'',
    piece_jointe_file:null
  }}});
  // Chargés dès l'ouverture, pas à l'arrivée sur l'étape 3 : une liste vide
  // qui se remplit sous les yeux fait douter de ce qui est coché.
  try{ if(!T.list.length&&!T.loading)await loadTransporteurs(); }catch(_e){}
  try{ if(!S.prospects||!S.prospects.length)await chargerProspects(); }catch(_e){}
  render();
}

// Pays accolé au code postal, seulement quand il sort du pays par défaut :
// « 31200 · France » sur chaque ligne n'apprendrait rien à personne.
// Texte brut : il part dans un nœud texte via h(), jamais dans innerHTML.
function expeDevisPaysSuffixe(d){
  const p=String((d&&d.pays_destination)||'').trim();
  return p&&p.toLowerCase()!==String(EXPE_DEVIS_PAYS_DEFAUT||'').toLowerCase()?' · '+p:'';
}

function expeWizEtape1Valide(m){
  const f=m.form||{};
  if(!(f.client||'').trim()){showToast('Client obligatoire','danger');return false;}
  if(!(f.code_postal_destination||'').trim()){showToast('Code postal destination obligatoire','danger');return false;}
  if(!(f.pays_destination||'').trim()){showToast('Pays obligatoire','danger');return false;}
  return true;
}

// Traduction des cases cochées en charge utile d'envoi. Partagée par le
// wizard et le modal d'envoi : dupliquer ce tri, c'est se retrouver un jour
// avec un prospect envoyé d'un côté et ignoré de l'autre.
function expeDevisSelection(checks){
  const trpIds=[],extras=[];
  Object.keys(checks||{}).forEach(k=>{
    const c=checks[k];
    if(!c||!c.checked)return;
    if(c.kind==='actif')trpIds.push(Number(c.id));
    else extras.push({nom:c.nom,email:c.email});
  });
  return {trpIds,extras};
}

// Liste de destinataires (transporteurs actifs + prospects), avec sa
// maître-case. Même raison : une seule liste, pour que les deux écrans
// montrent exactement le même monde.
function expeDevisListeDestinataires(m,opts){
  const o=opts||{};
  if(!m.checks)m.checks={};
  const checks=m.checks;
  const trps=(T.list||[]).filter(t=>{
    if(!Number(t.actif))return false;
    return expeTrpReadEmails(t).length>0;
  });
  const prospects=(S.prospects||[]).filter(p=>p.statut_demarchage!=='ecarte'&&p.contact_email&&String(p.contact_email).includes('@'));
  const allKeys=[];
  trps.forEach(t=>allKeys.push('t'+t.id));
  prospects.forEach(pp=>allKeys.push('p'+pp.id));
  const allChecked=allKeys.length>0&&allKeys.every(k=>checks[k]&&checks[k].checked);
  const noneChecked=allKeys.every(k=>!checks[k]||!checks[k].checked);
  const masterCb=h('input',{type:'checkbox'});
  masterCb.checked=allChecked;
  masterCb.indeterminate=!allChecked&&!noneChecked;
  masterCb.addEventListener('change',e=>{
    const val=!!e.target.checked;
    trps.forEach(t=>{
      const k='t'+t.id;
      if(checks[k]==null)checks[k]={checked:val,kind:'actif',id:t.id};
      else checks[k].checked=val;
    });
    prospects.forEach(pp=>{
      const k='p'+pp.id;
      if(checks[k]==null)checks[k]={checked:val,kind:'prospect',nom:pp.nom,email:pp.contact_email};
      else checks[k].checked=val;
    });
    render();
  });
  const wrap=h('div',null);
  wrap.appendChild(h('label',{className:'expe-devis-envoi-row',style:{background:'var(--accent-bg)',borderRadius:'8px',fontWeight:'700'}},
    masterCb,
    h('span',{style:{fontSize:'13px',color:'var(--text)'}},allChecked?'Tout désélectionner':'Tout sélectionner'),
    h('span',{style:{fontSize:'11px',color:'var(--muted)',marginLeft:'auto'}},allKeys.length+' destinataire'+(allKeys.length>1?'s':''))
  ));
  if(o.onNouveau){
    wrap.appendChild(h('div',{style:{display:'flex',justifyContent:'flex-end',margin:'8px 0'}},
      h('button',{type:'button',className:'btn-ghost',
        style:{fontSize:'12px',color:'var(--accent)',padding:'6px 10px',border:'1px dashed var(--accent)',borderRadius:'8px',cursor:'pointer',background:'var(--bg)'},
        onClick:o.onNouveau,
        title:'Créer un nouveau transporteur — cet écran se rouvrira après création'
      },iconEl('plus',12),' Nouveau transporteur')));
  }
  const list=h('div',{className:'expe-devis-envoi-list'});
  trps.forEach(t=>{
    const key='t'+t.id;
    if(checks[key]==null)checks[key]={checked:true,kind:'actif',id:t.id};
    const cb=h('input',{type:'checkbox'});
    cb.checked=!!checks[key].checked;
    cb.addEventListener('change',e=>{checks[key].checked=e.target.checked;render();});
    const ems=expeTrpReadEmails(t);
    const emailsLabel=ems.length<=1?ems[0]:ems[0]+' (+'+(ems.length-1)+')';
    list.appendChild(h('label',{className:'expe-devis-envoi-row',title:ems.join(', ')},
      cb,
      h('span',{style:{fontWeight:'600',fontSize:'13px'}},escHtml(t.nom)),
      h('span',{style:{fontSize:'12px',color:'var(--muted)'}},escHtml(emailsLabel))
    ));
  });
  if(!trps.length&&!prospects.length){
    list.appendChild(h('div',{style:{color:'var(--muted)',fontSize:'13px',fontStyle:'italic',padding:'12px 4px'}},
      'Aucun transporteur actif avec une adresse email.'));
  }
  if(prospects.length){
    list.appendChild(h('div',{className:'expe-devis-envoi-sep'},'Prospects'));
    prospects.forEach(p=>{
      const key='p'+p.id;
      if(checks[key]==null)checks[key]={checked:false,kind:'prospect',nom:p.nom,email:p.contact_email};
      const cb=h('input',{type:'checkbox'});
      cb.checked=!!checks[key].checked;
      cb.addEventListener('change',e=>{checks[key].checked=e.target.checked;render();});
      list.appendChild(h('label',{className:'expe-devis-envoi-row'},
        cb,
        h('span',{style:{fontWeight:'600',fontSize:'13px'}},escHtml(p.nom)),
        h('span',{style:{fontSize:'12px',color:'var(--muted)'}},escHtml(p.contact_email)),
        h('span',{style:{fontSize:'11px',color:'var(--warn)'}},'prospect')
      ));
    });
  }
  wrap.appendChild(list);
  return wrap;
}

async function validerNouvelleDemande(envoyer){
  const m=S.expeDevisModal;
  if(!m||m.type!=='nouvelle'||m._busy)return;
  const f=m.form||{};
  const cp=(f.code_postal_destination||'').trim();
  const client=(f.client||'').trim();
  // Le wizard peut être quitté par « Créer » depuis la 3e étape : on
  // revérifie ici et on ramène à l'étape fautive plutôt que d'échouer avec un
  // toast qui ne dit pas où corriger.
  if(!client){showToast('Client obligatoire','danger');m.step=1;render();return;}
  if(!cp){showToast('Code postal destination obligatoire','danger');m.step=1;render();return;}
  const pays=(f.pays_destination||'').trim();
  if(!pays){showToast('Pays obligatoire','danger');m.step=1;render();return;}
  let sel={trpIds:[],extras:[]};
  if(envoyer){
    sel=expeDevisSelection(m.checks);
    if(!sel.trpIds.length&&!sel.extras.length){
      showToast('Sélectionner au moins un transporteur','danger');m.step=3;render();return;
    }
  }
  m._busy=true;render();
  try{
    const demande=await api('/api/expe/devis/demandes',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        client,
        depart_id:m.departId||null,
        poids_total_kg:parseFloat(f.poids_total_kg)||null,
        nb_palette:parseFloat(f.nb_palette)||null,
        code_postal_destination:cp,
        pays_destination:pays,
        adresse_livraison:(f.adresse_livraison||'').trim()||null,
        type_envoi:f.type_envoi||'messagerie',
        type_palette:(f.type_palette||'').trim()||null,
        contraintes:(f.contraintes||'').trim()||null,
        date_limite:(f.date_limite||'').trim()||null
      })
    });
    // Nouveau client saisi : le cache de suggestions est invalidé pour que la
    // demande suivante le propose au lieu de laisser rouvrir une graphie.
    _expeClientsCache=null;
    // Si un fichier a été sélectionné, on l'upload après la création.
    // Le second appel ne bloque pas la création si l'upload échoue (on prévient).
    const fileObj=f.piece_jointe_file;
    if(fileObj&&fileObj instanceof File){
      try{
        const fd=new FormData();
        fd.append('files',fileObj);
        const r=await fetch('/api/expe/devis/demandes/'+demande.id+'/pieces-jointes',{
          method:'POST',
          credentials:'include',
          body:fd
        });
        if(!r.ok){
          const txt=await r.text().catch(()=>String(r.status));
          showToast('Demande créée mais pièce jointe non sauvée : '+(txt||r.status),'danger');
        }
      }catch(e){
        showToast('Demande créée mais pièce jointe non sauvée : '+(e.message||e),'danger');
      }
    }
    // L'envoi est un appel distinct de la création. Si les emails échouent,
    // la demande existe déjà et se renvoie depuis le détail — l'inverse,
    // perdre une saisie parce qu'un serveur de messagerie tousse, serait
    // impardonnable.
    let res=null;
    if(envoyer){
      try{
        res=await api('/api/expe/devis/demandes/'+demande.id+'/envoyer',{
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify({transporteur_ids:sel.trpIds,transporteur_extras:sel.extras})
        });
      }catch(e){
        showToast('Demande créée, envoi impossible : '+(e.message||e),'danger');
      }
    }
    fermerExpeDevisModal();
    if(res){
      showToast('Demande créée · '+res.envoyes+' email'+(res.envoyes>1?'s':'')+' envoyé'+(res.envoyes>1?'s':'')+'.','success');
      if(res.echecs>0)showToast(res.echecs+' échec(s) : '+((res.destinataires_ko||[]).join(', ')),'danger');
    }else if(!envoyer){
      showToast('Demande créée.','success');
    }
    await chargerDemandes();
    await ouvrirDetailDemande(demande.id);
  }catch(e){
    if(m)m._busy=false;
    showToast(e.message||'Erreur','danger');
    render();
  }
}

async function ouvrirDetailDemande(demandeId){
  try{
    const data=await api('/api/expe/devis/demandes/'+demandeId);
    set({expeDevisModal:{type:'detail',demandeId,demande:data.demande,
      reponses:data.reponses||[],pieces_jointes:data.pieces_jointes||[],
      revisions:data.revisions||[],deja_envoyee:!!data.deja_envoyee}});
  }catch(e){
    showToast(e.message||'Chargement impossible','danger');
  }
}

async function ouvrirModalEnvoi(demandeId){
  if(!T.list.length&&!T.loading)await loadTransporteurs();
  set({expeDevisModal:{type:'envoi',demandeId,checks:{}}});
}

async function confirmerEnvoi(demandeId){
  const m=S.expeDevisModal;
  if(!m||m.type!=='envoi'||m._sending)return;  // anti-double-clic
  const {trpIds,extras}=expeDevisSelection(m.checks);
  if(!trpIds.length&&!extras.length){
    showToast('Sélectionner au moins un transporteur','danger');
    return;
  }
  m._sending=true;render();
  try{
    const res=await api('/api/expe/devis/demandes/'+demandeId+'/envoyer',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({transporteur_ids:trpIds,transporteur_extras:extras})
    });
    fermerExpeDevisModal();
    showToast(res.envoyes+' email'+(res.envoyes>1?'s':'')+' envoyé'+(res.envoyes>1?'s':'')+'.','success');
    if(res.echecs>0)showToast(res.echecs+' échec(s) : '+((res.destinataires_ko||[]).join(', ')),'danger');
    await chargerDemandes();
    await ouvrirDetailDemande(demandeId);
  }catch(e){
    if(m)m._sending=false;
    showToast(e.message||'Erreur envoi','danger');
    render();
  }
}

// La saisie s'ouvre sur les valeurs déjà connues : elle sert autant à
// enregistrer une première réponse qu'à corriger un prix mal recopié ou à
// compléter un commentaire trois jours plus tard.
function ouvrirSaisieReponse(r,demandeId){
  const rep=(r&&typeof r==='object')?r:{id:r};
  set({expeDevisModal:{type:'saisie',reponseId:rep.id,demandeId,
    nom:rep.nom_transporteur||'',
    form:{
      prix:rep.prix!=null?String(rep.prix):'',
      delai:rep.delai_jours!=null?String(rep.delai_jours):'',
      comment:rep.commentaire||'',
      sans_suite:rep.statut==='sans_suite'
    }}});
}

async function validerSaisieReponse(reponseId,demandeId){
  const m=S.expeDevisModal;
  const f=(m&&m.form)||{};
  const sansSuite=!!f.sans_suite;
  const brutPrix=(f.prix==null?'':String(f.prix)).trim();
  const prix=brutPrix===''?null:parseFloat(brutPrix);
  if(prix!=null&&isNaN(prix)){showToast('Prix invalide','danger');return;}
  const comment=(f.comment||'').trim();
  // Trois vides valent refus : sans prix, sans « sans suite » et sans
  // commentaire, il n'y a rien à enregistrer — autant le dire tout de suite
  // plutôt que de laisser croire qu'une saisie vide a été prise en compte.
  if(prix==null&&!sansSuite&&!comment){
    showToast('Renseigner un prix, un commentaire, ou cocher « sans suite ».','danger');
    return;
  }
  const brutDelai=(f.delai==null?'':String(f.delai)).trim();
  try{
    await api('/api/expe/devis/reponses/'+reponseId,{
      method:'PUT',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        prix:sansSuite?null:prix,
        delai_jours:(sansSuite||brutDelai==='')?null:(parseInt(brutDelai,10)||null),
        commentaire:comment||null,
        sans_suite:sansSuite
      })
    });
    showToast(sansSuite?'Sans suite enregistré.':(prix!=null?'Réponse enregistrée.':'Commentaire enregistré.'),'success');
    await ouvrirDetailDemande(demandeId);
  }catch(e){
    showToast(e.message||'Erreur','danger');
  }
}

// Édition du commentaire directement dans le comparatif. L'input remplace la
// cellule sur place et le résultat est réinjecté sans passer par render() :
// un re-render global reconstruirait le tableau et ferait perdre le focus au
// premier caractère saisi — le piège documenté dans CLAUDE.md.
function editerCommentaireInline(cellule,r,demandeId){
  if(cellule.querySelector('input'))return;
  const avant=r.commentaire||'';
  const inp=document.createElement('input');
  inp.type='text';
  inp.className='expe-devis-inp';
  inp.value=avant;
  inp.placeholder='Commentaire';
  inp.style.fontSize='12px';
  inp.style.padding='6px 8px';
  inp.maxLength=2000;
  const ancien=Array.prototype.slice.call(cellule.childNodes);
  const restaurer=()=>{
    cellule.innerHTML='';
    ancien.forEach(n=>cellule.appendChild(n));
  };
  let fini=false;
  const enregistrer=async()=>{
    if(fini)return;
    const val=inp.value.trim();
    if(val===avant.trim()){fini=true;restaurer();return;}
    fini=true;
    inp.disabled=true;
    try{
      await api('/api/expe/devis/reponses/'+r.id,{
        method:'PUT',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({commentaire:val||null})
      });
      r.commentaire=val;
      showToast('Commentaire enregistré.','success');
      await ouvrirDetailDemande(demandeId);
    }catch(e){
      showToast(e.message||'Erreur','danger');
      fini=false;
      inp.disabled=false;
      restaurer();
    }
  };
  inp.addEventListener('keydown',e=>{
    if(e.key==='Enter'){e.preventDefault();void enregistrer();}
    else if(e.key==='Escape'){e.preventDefault();fini=true;restaurer();}
  });
  inp.addEventListener('blur',()=>{void enregistrer();});
  cellule.innerHTML='';
  cellule.appendChild(inp);
  inp.focus();
  try{inp.setSelectionRange(inp.value.length,inp.value.length);}catch(_e){}
}

function retenirReponse(reponseId,demandeId){
  // Ouvre un modal dedie pour saisir commentaire + fichier optionnel avant
  // de confirmer la retenue. La retenue est declenchee via
  // confirmerRetenirAvecFichier().
  set({expeDevisModal:{type:'retenir',reponseId,demandeId,form:{
    commentaire:'',
    fichier:null,
    prevenir_autres:true,
    inflight:false
  }}});
}

async function confirmerRetenirAvecFichier(reponseId,demandeId){
  const m=S.expeDevisModal;
  if(!m||m.type!=='retenir'||m.inflight)return;
  m.inflight=true;render();
  try{
    const fd=new FormData();
    const c=(m.form.commentaire||'').trim();
    if(c)fd.append('commentaire',c);
    if(m.form.fichier&&m.form.fichier instanceof File){
      fd.append('fichier',m.form.fichier);
    }
    fd.append('prevenir_autres',m.form.prevenir_autres===false?'0':'1');
    const r=await fetch('/api/expe/devis/reponses/'+reponseId+'/retenir',{
      method:'POST',
      credentials:'include',
      body:fd
    });
    if(!r.ok){
      const txt=await r.text().catch(()=>String(r.status));
      throw new Error(txt||('HTTP '+r.status));
    }
    const res=await r.json();
    let msg='Transporteur retenu. Départ créé dans Suivi des départs.';
    if(res&&res.email_envoye)msg+=' Email envoyé à '+(res.email_destinataire||'—')+'.';
    else if(res&&res.email_error)msg+=' Email non envoyé ('+res.email_error+').';
    const nPrev=Number(res&&res.autres_prevenus)||0;
    const echecs=(res&&Array.isArray(res.autres_echecs))?res.autres_echecs:[];
    if(nPrev)msg+=' '+nPrev+' autre'+(nPrev>1?'s':'')+' transporteur'+(nPrev>1?'s':'')+' prévenu'+(nPrev>1?'s':'')+'.';
    if(echecs.length)msg+=' Non prévenu'+(echecs.length>1?'s':'')+' : '+echecs.join(', ')+'.';
    showToast(msg,echecs.length?'info':'success');
    fermerExpeDevisModal();
    const newDepartId=res&&res.depart_id?Number(res.depart_id):null;
    S.expeDepartHighlightId=newDepartId;
    set({expeTab:'suivi_departs',expeDepartSubTab:'jour'});
    await loadExpeDepartJour();
    if(newDepartId){
      setTimeout(()=>{
        if(S.expeDepartHighlightId===newDepartId){
          S.expeDepartHighlightId=null;
          render();
        }
      },1300);
    }
  }catch(e){
    if(m)m.inflight=false;
    showToast(e.message||'Erreur','danger');
    render();
  }
}

async function cloturerDemande(demandeId,ev){
  if(ev&&ev.stopPropagation)ev.stopPropagation();
  if(!confirm('Clôturer cette demande ? Elle sera déplacée dans l’historique.'))return;
  try{
    await api('/api/expe/devis/demandes/'+demandeId+'/cloturer',{method:'POST'});
    showToast('Demande clôturée.','success');
    fermerExpeDevisModal();
    await chargerDemandes();
  }catch(e){
    showToast(e.message||'Erreur','danger');
  }
}

function devisRefLabel(d){
  if(!d)return '';
  const rev=Number(d.revision)||0;
  return (d.reference?('Demande '+d.reference):('Demande #'+d.id))+(rev?' · rév. '+rev:'');
}

// Table des libelles UI pour le type de palette. Les cles techniques (europe,
// perdue, autre, vrac) sont partagees avec le backend + le portail transporteur.
const EXPE_PALETTE_LABELS_FR = {
  '': 'Non precise',
  europe: 'Palette Europe (EUR/EPAL)',
  perdue: 'Palette perdue',
  autre: 'Autre palette',
  vrac: 'Sans palette (vrac)'
};
function expePaletteLabel(code){
  const k=(code||'').toString().trim().toLowerCase();
  return EXPE_PALETTE_LABELS_FR[k]||k;
}

function ouvrirModalProspect(prospectId){
  const p=prospectId?(S.prospects||[]).find(x=>Number(x.id)===Number(prospectId)):null;
  set({expeDevisModal:{type:'prospect',prospectId:prospectId||null,form:p?{
    nom:p.nom||'',statut_demarchage:p.statut_demarchage||'a_contacter',
    type_service:p.type_service||'messagerie',contact_email:p.contact_email||'',
    contact_tel:p.contact_tel||'',zone_couverte:p.zone_couverte||'',
    capacite_max_pal:p.capacite_max_pal!=null?String(p.capacite_max_pal):'',
    notes:p.notes||''
  }:{
    nom:'',statut_demarchage:'a_contacter',type_service:'messagerie',
    contact_email:'',contact_tel:'',zone_couverte:'',capacite_max_pal:'',notes:''
  }}});
}

async function sauvegarderProspect(){
  const m=S.expeDevisModal;
  if(!m||m.type!=='prospect')return;
  const f=m.form||{};
  const nom=(f.nom||'').trim();
  if(!nom){showToast('Nom obligatoire','danger');return;}
  const body={
    nom,statut_demarchage:f.statut_demarchage,type_service:f.type_service,
    contact_email:(f.contact_email||'').trim()||null,
    contact_tel:(f.contact_tel||'').trim()||null,
    zone_couverte:(f.zone_couverte||'').trim()||null,
    capacite_max_pal:parseInt(f.capacite_max_pal,10)||null,
    notes:(f.notes||'').trim()||null
  };
  try{
    if(m.prospectId){
      await api('/api/expe/prospects/'+m.prospectId,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      showToast('Prospect modifié.','success');
    }else{
      await api('/api/expe/prospects',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      showToast('Prospect ajouté.','success');
    }
    fermerExpeDevisModal();
    await chargerProspects();
  }catch(e){
    showToast(e.message||'Erreur','danger');
  }
}

async function supprimerProspect(prospectId){
  if(!confirm('Supprimer ce prospect ?'))return;
  try{
    await api('/api/expe/prospects/'+prospectId,{method:'DELETE'});
    showToast('Prospect supprimé.','success');
    fermerExpeDevisModal();
    await chargerProspects();
  }catch(e){
    showToast(e.message||'Suppression impossible','danger');
  }
}

function expeDevisMeilleursReponses(reps){
  // Une offre « à confirmer » porte sur une version antérieure de la demande :
  // la désigner moins-disante comparerait deux demandes différentes.
  const list=(reps||[]).filter(r=>r.statut!=='refusee'&&!r.a_confirmer);
  const avecPrix=list.filter(r=>r.prix!=null);
  const avecDelai=list.filter(r=>r.delai_jours!=null);
  const bestPrix=avecPrix.length?Math.min(...avecPrix.map(r=>Number(r.prix))):null;
  const bestDelai=avecDelai.length?Math.min(...avecDelai.map(r=>Number(r.delai_jours))):null;
  return {bestPrix,bestDelai};
}

function expeDevisCellValeur(txt,isBest){
  return isBest?h('strong',null,txt):txt;
}

function expeDevisStatutLabel(st){
  const m={
    envoyee:{t:'Envoyée',c:'var(--muted)'},
    ouvert:{t:'Ouverte',c:'var(--warn)'},
    recue:{t:'Reçue',c:'var(--accent)'},
    retenue:{t:'Retenue',c:'var(--success)'},
    refusee:{t:'Refusée',c:'var(--muted)',strike:true},
    sans_suite:{t:'Sans suite',c:'var(--muted)'},
    echec:{t:'Échec envoi',c:'var(--danger)'}
  };
  return m[st]||{t:st||'—',c:'var(--muted)'};
}

function expeDevisSuiviTag(d){
  const env=Number(d.nb_envoyes)||0;
  const rep=Number(d.nb_recus)||0;
  // Compté à part : une demande dont tous les destinataires ont répondu
  // « je ne prends pas » afficherait sinon « 3 envoyés » et rien d'autre,
  // indiscernable d'un silence — alors que c'est le moment d'en solliciter
  // d'autres, pas d'attendre.
  const ss=Number(d.nb_sans_suite)||0;
  if(!env&&!rep&&!ss)return null;
  const parts=[];
  if(env)parts.push(env+' envoyé'+(env>1?'s':''));
  if(rep)parts.push(rep+' réponse'+(rep>1?'s':''));
  if(ss)parts.push(ss+' sans suite');
  const ac=Number(d.nb_a_confirmer)||0;
  if(ac)parts.push(ac+' à confirmer');
  return h('span',{className:'expe-devis-pill '+(ac?'warn':'accent'),
    title:ac?'Offres reçues avant la dernière modification de la demande':''},parts.join(' / '));
}

// Pastille d'échéance. Le retard est rouge, l'imminence ambre, le reste gris :
// une date sans code couleur oblige à la comparer mentalement à aujourd'hui
// sur chaque carte, ce que personne ne fait en balayant une liste.
function expeDevisEcheanceTag(d){
  const dl=(d.date_limite||'').slice(0,10);
  if(!dl)return null;
  if(d.statut!=='ouverte')return h('span',{className:'expe-devis-pill muted'},'Limite '+dl);
  const auj=expeParisDayISO();
  let cls='muted', txt='Limite '+dl;
  if(dl<auj){ cls='danger'; txt='En retard — '+dl; }
  else{
    const j=Math.round((new Date(dl+'T00:00:00')-new Date(auj+'T00:00:00'))/86400000);
    if(j===0){ cls='warn'; txt="Limite aujourd'hui"; }
    else if(j<=2){ cls='warn'; txt='Limite J-'+j; }
  }
  return h('span',{className:'expe-devis-pill '+cls,title:'Date limite de réponse'},txt);
}

async function dupliquerDemande(id,ev){
  if(ev)ev.stopPropagation();
  try{
    const d=await api('/api/expe/devis/demandes/'+id+'/dupliquer',{method:'POST',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({copier_pieces_jointes:true})});
    const n=(d.destinataires_precedents||[]).length;
    showToast('Demande '+(d.reference||'')+' créée'+(n?' — '+n+' destinataire(s) à re-sélectionner':''));
    S.devis_filtre='ouverte';
    await chargerDemandes();
    void ouvrirDetailDemande(d.id);
  }catch(e){ showToast(e.message||'Duplication impossible','danger'); }
}

async function restaurerDemande(id,ev){
  if(ev)ev.stopPropagation();
  try{
    await api('/api/expe/devis/demandes/'+id+'/restaurer',{method:'POST'});
    showToast('Demande restaurée');
    await chargerDemandes();
  }catch(e){ showToast(e.message||'Restauration impossible','danger'); }
}

async function purgerDemande(id,ev){
  if(ev)ev.stopPropagation();
  if(!confirm('Supprimer DÉFINITIVEMENT cette demande, ses réponses et ses fichiers ?\nCette action est irréversible.'))return;
  try{
    await api('/api/expe/devis/demandes/'+id+'/purger',{method:'DELETE'});
    showToast('Demande supprimée définitivement');
    await chargerDemandes();
  }catch(e){ showToast(e.message||'Suppression impossible','danger'); }
}

async function supprimerDemandeDevis(id,ev){
  if(ev)ev.stopPropagation();
  if(!confirm('Mettre cette demande à la corbeille ? Elle reste restaurable.'))return;
  try{
    await api('/api/expe/devis/demandes/'+id,{method:'DELETE'});
    showToast('Demande mise à la corbeille');
    fermerExpeDevisModal();
    await chargerDemandes();
  }catch(e){ showToast(e.message||'Suppression impossible','danger'); }
}

// Liste des clients déjà employés — chargée une fois par session et partagée
// par tous les champs client. Le but n'est pas de contraindre la saisie mais
// d'éviter qu'un même client existe en trois graphies.
let _expeClientsCache=null;
async function expeClientsSuggestions(){
  if(_expeClientsCache)return _expeClientsCache;
  try{
    const d=await api('/api/expe/devis/clients-suggestions');
    _expeClientsCache=d.clients||[];
  }catch(_e){ _expeClientsCache=[]; }
  return _expeClientsCache;
}

// Combobox client. Le <datalist> natif était le choix simple, mais son menu
// est rendu par le navigateur : ni la police, ni les couleurs, ni le thème
// sombre de MySifa ne s'y appliquent, et il tombait en blanc sur blanc. On
// redessine donc la liste nous-mêmes.
//
// La liste est en `position:fixed` et non `absolute` : le modal a
// `overflow:auto`, une liste en flux absolu s'y ferait couper au bord.
function expeClientCombo(inp){
  const wrap=h('div',{className:'expe-combo'});
  inp.classList.add('expe-devis-inp');
  inp.setAttribute('autocomplete','off');
  const menu=h('div',{className:'expe-combo-menu'});
  let items=[], idx=-1, ouvert=false;

  const placer=()=>{
    const r=inp.getBoundingClientRect();
    menu.style.left=r.left+'px';
    menu.style.width=r.width+'px';
    // Sous le champ, sauf s'il n'y a pas la place : au-dessus alors.
    const dispoBas=window.innerHeight-r.bottom;
    if(dispoBas<180&&r.top>dispoBas){
      menu.style.top='auto';
      menu.style.bottom=(window.innerHeight-r.top+4)+'px';
      menu.style.maxHeight=Math.min(240,r.top-12)+'px';
    }else{
      menu.style.bottom='auto';
      menu.style.top=(r.bottom+4)+'px';
      menu.style.maxHeight=Math.min(240,dispoBas-12)+'px';
    }
  };
  const fermer=()=>{ ouvert=false; idx=-1; try{menu.remove();}catch(_e){} };
  const choisir=v=>{
    inp.value=v;
    inp.dispatchEvent(new Event('input',{bubbles:true}));
    fermer(); inp.focus();
  };
  const surligne=()=>{
    Array.from(menu.children).forEach((el,i)=>el.classList.toggle('on',i===idx));
    if(idx>=0&&menu.children[idx])menu.children[idx].scrollIntoView({block:'nearest'});
  };
  const ouvrir=async()=>{
    const all=await expeClientsSuggestions();
    const q=(inp.value||'').trim().toLowerCase();
    items=q?all.filter(c=>c.toLowerCase().indexOf(q)>=0).slice(0,40):all.slice(0,40);
    menu.innerHTML='';
    if(!items.length){
      // Pas de menu vide qui flotte : s'il n'y a rien à proposer, le champ
      // reste un champ texte ordinaire.
      fermer(); return;
    }
    items.forEach((c,i)=>{
      const o=h('div',{className:'expe-combo-item'},c);
      o.addEventListener('mousedown',e=>{e.preventDefault();choisir(c);});
      o.addEventListener('mouseenter',()=>{idx=i;surligne();});
      menu.appendChild(o);
    });
    if(!ouvert){ document.body.appendChild(menu); ouvert=true; }
    placer(); idx=-1; surligne();
  };

  inp.addEventListener('input',()=>{ void ouvrir(); });
  inp.addEventListener('focus',()=>{ void ouvrir(); });
  inp.addEventListener('blur',()=>{ setTimeout(fermer,120); });
  inp.addEventListener('keydown',e=>{
    if(!ouvert){
      if(e.key==='ArrowDown'){ e.preventDefault(); void ouvrir(); }
      return;
    }
    if(e.key==='ArrowDown'){ e.preventDefault(); idx=Math.min(idx+1,items.length-1); surligne(); }
    else if(e.key==='ArrowUp'){ e.preventDefault(); idx=Math.max(idx-1,0); surligne(); }
    else if(e.key==='Enter'&&idx>=0){ e.preventDefault(); choisir(items[idx]); }
    else if(e.key==='Escape'){ fermer(); }
  });
  window.addEventListener('scroll',()=>{ if(ouvert)placer(); },true);
  window.addEventListener('resize',()=>{ if(ouvert)placer(); });
  wrap.appendChild(inp);
  return wrap;
}

// ── Engagement transporteur (email ouvert / portail consulté) ──
//
// Deux signaux distincts, et non un statut unique : ils n'ont pas la même
// valeur de preuve. Le portail est certain — personne n'ouvre cette page par
// hasard. L'ouverture d'email est un INDICE : Outlook bloque les images par
// défaut (faux négatif), Apple Mail et les passerelles antispam les
// préchargent (faux positif, filtré côté serveur par expe_evenements). Les
// fondre en « vu / pas vu » donnerait une certitude qu'on n'a pas.
function expeDepuisDate(s){
  if(!s)return '';
  const d=new Date(String(s).replace(' ','T'));
  if(isNaN(d))return '';
  const min=Math.floor((Date.now()-d.getTime())/60000);
  if(min<1)return "à l'instant";
  if(min<60)return 'il y a '+min+' min';
  const hh=Math.floor(min/60);
  if(hh<24)return 'il y a '+hh+' h';
  return 'il y a '+Math.floor(hh/24)+' j';
}

function expeEngagementCell(r){
  const e=r.engagement||{};
  if(!r.sent_at)return h('span',{style:{color:'var(--muted)'}},'—');
  const parts=[];
  const nbMail=Number(e.nb_ouvertures_email)||0;
  // Les ouvertures reconnues comme les nôtres (créateur en copie du mail) ne
  // sont pas cachées, elles sont dites à part : masquer le doute le rendrait
  // invisible au moment où il faut décider de relancer ou non.
  const nbInt=Number(e.ouvertures_internes)||0;
  const suffixeInt=nbInt>0?' +'+nbInt+' interne'+(nbInt>1?'s':''):'';
  if(nbMail>0){
    parts.push(h('span',{className:'expe-eng-chip expe-eng-on',
      title:'Dernière ouverture : '+(e.email_ouvert_dernier||'')+
        (nbInt>0?' · '+nbInt+' ouverture(s) interne(s) écartée(s)':'')},
      'Email ouvert'+(nbMail>1?' ×'+nbMail:'')+suffixeInt));
  }else if(nbInt>0){
    parts.push(h('span',{className:'expe-eng-chip expe-eng-doubt',
      title:nbInt+' ouverture(s) venue(s) de chez nous — le transporteur, lui, n’a rien ouvert'},
      'Ouvert par nous seulement'+(nbInt>1?' ×'+nbInt:'')));
  }else if((Number(e.ouvertures_ecartees)||0)>0){
    // Le motif est affiché, pas seulement compté : « non confirmée » sans
    // raison oblige à ouvrir la timeline pour comprendre.
    parts.push(h('span',{className:'expe-eng-chip expe-eng-doubt',
      title:e.ouvertures_ecartees+' chargement(s) du pixel écarté(s)'+(e.motif_ecarte?' — '+e.motif_ecarte:'')},
      'Ouverture non confirmée'));
  }else{
    parts.push(h('span',{className:'expe-eng-chip expe-eng-off'},"Pas d'ouverture détectée"));
  }
  const nbP=Number(e.nb_visites_portail)||0;
  if(nbP>0){
    parts.push(h('span',{className:'expe-eng-chip expe-eng-strong'},'Portail'+(nbP>1?' ×'+nbP:'')));
  }
  const wrap=h('div',{className:'expe-eng-wrap'},...parts);
  if(e.dernier_signal){
    wrap.appendChild(h('div',{className:'expe-eng-when'},expeDepuisDate(e.dernier_signal)));
  }
  return wrap;
}

// Popover d'édition de la date limite. Détaché du modal « Modifier » parce
// que décaler une échéance reste légitime après envoi, contrairement au reste
// de l'entête.
function ouvrirEditionDateLimite(d,ancre){
  const pop=h('div',{className:'expe-pop'});
  const inp=h('input',{type:'date',className:'expe-devis-inp',
    value:(d.date_limite||'').slice(0,10),style:{padding:'8px 12px',fontSize:'13px'}});
  const fermer=()=>{try{pop.remove();}catch(_e){} document.removeEventListener('mousedown',dehors,true);};
  const dehors=e=>{ if(!pop.contains(e.target)&&e.target!==ancre)fermer(); };
  const enregistrer=async(val)=>{
    try{
      await api('/api/expe/devis/demandes/'+d.id+'/date-limite',{method:'PATCH',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({date_limite:val||null})});
      showToast(val?'Date limite mise à jour':'Date limite retirée');
      fermer();
      await ouvrirDetailDemande(d.id); await chargerDemandes();
    }catch(e){ showToast(e.message||'Erreur','danger'); }
  };
  pop.appendChild(h('div',{className:'expe-pop-t'},'Date limite de réponse'));
  pop.appendChild(inp);
  pop.appendChild(h('div',{className:'expe-pop-foot'},
    d.date_limite?h('button',{type:'button',className:'btn-ghost',
      style:{fontSize:'12px',color:'var(--danger)'},onClick:()=>void enregistrer('')},'Retirer'):null,
    h('button',{type:'button',className:'btn-ghost',style:{fontSize:'12px',marginLeft:'auto'},
      onClick:fermer},'Annuler'),
    h('button',{type:'button',className:'btn btn-accent',style:{fontSize:'12px',padding:'6px 14px'},
      onClick:()=>void enregistrer(inp.value)},'Enregistrer')));
  document.body.appendChild(pop);
  const r=ancre.getBoundingClientRect();
  pop.style.top=(Math.min(r.bottom+6,window.innerHeight-160))+'px';
  pop.style.left=(Math.min(r.left,window.innerWidth-280))+'px';
  inp.focus();
  // La touche Entrée valide : sur un champ date, c'est le geste attendu.
  inp.addEventListener('keydown',e=>{
    if(e.key==='Enter'){e.preventDefault();void enregistrer(inp.value);}
    else if(e.key==='Escape'){fermer();}
  });
  setTimeout(()=>document.addEventListener('mousedown',dehors,true),0);
}

// Champs dont la modification oblige les transporteurs à re-chiffrer : miroir
// de CHAMPS_RECHIFFRAGE (app/services/expe_devis_revision.py). Ne sert qu'à
// annoncer ce qui va se passer avant d'enregistrer ; c'est le serveur qui
// classe réellement la modification.
const EXPE_DEVIS_CHAMPS_RECHIFFRAGE=['code_postal_destination','pays_destination','type_envoi','poids_total_kg','nb_palette','type_palette'];
const EXPE_DEVIS_CHAMPS_INFORMATION=['contraintes','adresse_livraison'];
// Pays proposé à la création (config EXPE_DEVIS_PAYS_DEFAUT).
const EXPE_DEVIS_PAYS_DEFAUT=__EXPE_DEVIS_PAYS_DEFAUT__;
const EXPE_DEVIS_CHAMPS_LIBELLES={code_postal_destination:'CP destination',pays_destination:'Pays',
  adresse_livraison:'Adresse de livraison',type_envoi:"Type d'envoi",
  poids_total_kg:'Poids',nb_palette:'Palettes',type_palette:'Type de palette',contraintes:'Contraintes',client:'Client'};

// Modification de l'entête. Avant tout envoi, c'est une simple correction.
// Après envoi, la demande garde sa référence et passe en révision suivante :
// les transporteurs sollicités reçoivent la demande à jour (le serveur décide
// s'il faut re-chiffrer ou seulement informer, selon les champs touchés).
// `detail` = réponse de GET /devis/demandes/{id}, quand l'appelant l'a.
function ouvrirEditionDemande(d,detail){
  const md=S.expeDevisModal;
  const reps=(detail&&detail.reponses)
    ||(md&&md.type==='detail'&&String(md.demandeId)===String(d.id)?md.reponses:null)||[];
  const envoyee=!!((detail&&detail.deja_envoyee)||reps.some(r=>r.sent_at));
  const aPrevenir=reps.filter(r=>r.sent_at&&!['echec','refusee','retenue'].includes(r.statut)).length;
  const ov=h('div',{className:'expe-devis-modal-overlay',style:{zIndex:'12200'}});
  const box=h('div',{className:'expe-devis-modal',style:{maxWidth:'560px'}});
  const close=()=>{try{ov.remove();}catch(_e){}};
  const inp=(v,opts)=>h('input',Object.assign({className:'expe-devis-inp',type:'text',
    value:(v==null?'':String(v))},opts||{}));
  const cli=inp(d.client,{placeholder:'Nom du client',autocomplete:'off'});
  const cp=inp(d.code_postal_destination);
  const pays=inp(d.pays_destination||EXPE_DEVIS_PAYS_DEFAUT);
  const adr=h('textarea',{className:'expe-devis-inp',rows:2,placeholder:'Société, rue, ville…'});
  adr.value=d.adresse_livraison||'';
  const poids=inp(d.poids_total_kg,{type:'number',step:'0.1'});
  const pal=inp(d.nb_palette,{type:'number',step:'1'});
  const contr=inp(d.contraintes,{placeholder:'Délai, RDV…'});
  const dl=inp((d.date_limite||'').slice(0,10),{type:'date'});
  const typeSel=h('select',{className:'expe-devis-inp'},
    ...['messagerie','ramasse','affretement'].map(v=>{
      const o=h('option',{value:v},v.charAt(0).toUpperCase()+v.slice(1));
      if((d.type_envoi||'')===v)o.selected=true; return o;}));
  const palSel=h('select',{className:'expe-devis-inp'},
    ...[['','— Non précisé —'],['europe','Palette Europe (EUR/EPAL)'],['perdue','Palette perdue'],
        ['autre','Autre palette'],['vrac','Sans palette (vrac)']].map(([v,l])=>{
      const o=h('option',{value:v},l);
      if((d.type_palette||'')===v)o.selected=true; return o;}));
  const msg=envoyee?h('textarea',{className:'expe-devis-inp',rows:3,
    placeholder:'Message ajouté en tête de l’email (optionnel)'}):null;
  const nombre=v=>{ if(v==null||String(v).trim()==='')return null; const n=parseFloat(v); return isFinite(n)?n:null; };
  const valeurs=()=>({
    client:cli.value.trim(), code_postal_destination:cp.value.trim(),
    pays_destination:pays.value.trim(), adresse_livraison:adr.value.trim()||null,
    poids_total_kg:nombre(poids.value), nb_palette:nombre(pal.value),
    type_envoi:typeSel.value, type_palette:palSel.value||null,
    contraintes:contr.value.trim()||null
  });
  const norm=(k,v)=>(k==='poids_total_kg'||k==='nb_palette')?nombre(v):(String(v==null?'':v).trim()||null);
  const champsModifies=()=>{ const v=valeurs(); return Object.keys(v).filter(k=>norm(k,d[k])!==norm(k,v[k])); };
  const pluriel=n=>n+' transporteur'+(n>1?'s':'');
  const hint=h('div',{className:'expe-devis-revision-hint'});
  const majHint=()=>{
    if(!envoyee)return;
    const ch=champsModifies();
    let txt='Aucune modification pour le moment.', ton='muted';
    if(ch.some(k=>EXPE_DEVIS_CHAMPS_RECHIFFRAGE.includes(k))){
      txt='Révision '+((Number(d.revision)||0)+1)+' : '+pluriel(aPrevenir)+' recevr'+(aPrevenir>1?'ont':'a')
        +' la demande à jour. Les offres déjà reçues passeront « à confirmer ».';
      ton='warn';
    }else if(ch.some(k=>EXPE_DEVIS_CHAMPS_INFORMATION.includes(k))){
      txt=pluriel(aPrevenir)+' ser'+(aPrevenir>1?'ont':'a')+' informé'+(aPrevenir>1?'s':'')
        +'. Les offres déjà reçues restent valables.';
      ton='accent';
    }else if(ch.includes('client')){
      txt='Le client n’est pas transmis aux transporteurs : personne ne sera prévenu.';
    }
    hint.textContent=txt;
    hint.dataset.ton=ton;
  };
  [cli,cp,pays,adr,poids,pal,contr].forEach(el=>el.addEventListener('input',majHint));
  [typeSel,palSel].forEach(el=>el.addEventListener('change',majHint));
  box.appendChild(h('div',{className:'expe-devis-modal-head'},
    h('span',{style:{fontWeight:'700',fontSize:'15px'}},(envoyee?'Modifier et prévenir — ':'Modifier ')+devisRefLabel(d)),
    h('button',{type:'button',className:'btn-ghost expe-devis-close',onClick:close},iconEl('x',16))));
  box.appendChild(h('div',{style:{fontSize:'12px',color:'var(--muted)',marginBottom:'12px'}},
    envoyee
      ?'La demande garde sa référence et ses offres. Destination, pays, type d’envoi, poids et palettes demandent un nouveau prix ; l’adresse de livraison et les contraintes sont transmises pour information.'
      :'Aucune demande n’est encore partie : la correction ne prévient personne.'));
  box.appendChild(h('div',{className:'expe-devis-grid'},
    h('label',{className:'expe-devis-label',style:{gridColumn:'1 / -1'}},'Client *',expeClientCombo(cli)),
    h('label',{className:'expe-devis-label'},'CP destination *',cp),
    h('label',{className:'expe-devis-label'},'Pays *',pays),
    h('label',{className:'expe-devis-label',style:{gridColumn:'1 / -1'}},'Adresse de livraison',adr),
    h('label',{className:'expe-devis-label'},'Date limite',dl),
    h('label',{className:'expe-devis-label'},'Poids (kg)',poids),
    h('label',{className:'expe-devis-label'},'Palettes',pal),
    h('label',{className:'expe-devis-label'},"Type d'envoi",typeSel),
    h('label',{className:'expe-devis-label'},'Type de palette',palSel),
    h('label',{className:'expe-devis-label',style:{gridColumn:'1 / -1'}},'Contraintes',contr),
    msg?h('label',{className:'expe-devis-label',style:{gridColumn:'1 / -1'}},'Message aux transporteurs',msg):null
  ));
  if(envoyee){ box.appendChild(hint); majHint(); }
  const btnOk=h('button',{type:'button',className:'btn btn-accent'},envoyee?'Enregistrer et prévenir':'Enregistrer');
  btnOk.addEventListener('click',async()=>{
    const v=valeurs();
    if(!v.client){showToast('Client obligatoire','danger');return;}
    if(!v.code_postal_destination){showToast('Code postal obligatoire','danger');return;}
    if(!v.pays_destination){showToast('Pays obligatoire','danger');return;}
    btnOk.disabled=true;
    try{
      if(!envoyee){
        await api('/api/expe/devis/demandes/'+d.id,{method:'PUT',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify(Object.assign({},v,{date_limite:dl.value||null}))});
        showToast('Demande modifiée');
      }else{
        const ch=champsModifies();
        const dlModifiee=(dl.value||'')!==((d.date_limite||'').slice(0,10));
        if(!ch.length&&!dlModifiee){ showToast('Aucune modification.','info'); btnOk.disabled=false; return; }
        // La date limite garde sa propre route : la décaler ne change pas ce
        // sur quoi les transporteurs ont chiffré.
        if(dlModifiee){
          await api('/api/expe/devis/demandes/'+d.id+'/date-limite',{method:'PATCH',
            headers:{'Content-Type':'application/json'},
            body:JSON.stringify({date_limite:dl.value||null})});
        }
        if(ch.length){
          const res=await api('/api/expe/devis/demandes/'+d.id+'/reviser',{method:'POST',
            headers:{'Content-Type':'application/json'},
            body:JSON.stringify(Object.assign({},v,{message:(msg&&msg.value.trim())||null}))});
          const ko=Number(res.echecs)||0;
          let txt='Demande modifiée.';
          if(res.mode==='rechiffrage')txt='Révision '+res.revision+' envoyée à '+pluriel(Number(res.envoyes)||0)+'.';
          else if(res.mode==='information')txt=pluriel(Number(res.envoyes)||0)+' informé'+((Number(res.envoyes)||0)>1?'s':'')+'.';
          if(ko)txt+=' Échec d’envoi : '+(res.destinataires_ko||[]).join(', ')+'.';
          showToast(txt,ko?'danger':'success');
        }else{
          showToast('Date limite mise à jour');
        }
      }
      _expeClientsCache=null;
      close(); await ouvrirDetailDemande(d.id); await chargerDemandes();
    }catch(e){ btnOk.disabled=false; showToast(e.message||'Modification impossible','danger'); }
  });
  box.appendChild(h('div',{className:'expe-devis-modal-foot'},
    h('button',{type:'button',className:'btn btn-ghost',onClick:close},'Annuler'),btnOk));
  ov.appendChild(box);
  fermerSurFond(ov,close);
  document.body.appendChild(ov);
}

async function copierLienPortail(reponseId){
  try{
    const d=await api('/api/expe/devis/reponses/'+reponseId+'/lien-portail');
    let ok=false;
    try{ await navigator.clipboard.writeText(d.lien); ok=true; }catch(_e){ ok=false; }
    if(ok)showToast('Lien portail copié — '+d.email);
    // Le presse-papier est refusé hors contexte sécurisé et sur certains
    // navigateurs mobiles : plutôt qu'un échec muet, on affiche le lien pour
    // qu'il reste sélectionnable à la main.
    else prompt('Lien portail de '+d.email+' :', d.lien);
  }catch(e){ showToast(e.message||'Lien indisponible','danger'); }
}

async function retirerDestinataire(r,demandeId){
  if(!confirm('Retirer '+(r.nom_transporteur||r.destinataire_email||'ce destinataire')+' de la demande ?'))return;
  try{
    await api('/api/expe/devis/reponses/'+r.id,{method:'DELETE'});
    showToast('Destinataire retiré');
    await ouvrirDetailDemande(demandeId); await chargerDemandes();
  }catch(e){ showToast(e.message||'Retrait impossible','danger'); }
}

function ouvrirRelanceDevis(r,demandeId){
  const ov=h('div',{className:'expe-devis-modal-overlay',style:{zIndex:'12200'}});
  const box=h('div',{className:'expe-devis-modal',style:{maxWidth:'480px'}});
  const close=()=>{try{ov.remove();}catch(_e){}};
  const msg=h('textarea',{className:'expe-devis-inp',rows:4,
    placeholder:'Message à ajouter en tête de la relance (optionnel)',
    style:{resize:'vertical',minHeight:'88px',fontFamily:'inherit'}});
  box.appendChild(h('div',{className:'expe-devis-modal-head'},
    h('span',{style:{fontWeight:'700',fontSize:'15px'}},'Relancer '+escHtml(r.nom_transporteur||'')),
    h('button',{type:'button',className:'btn-ghost expe-devis-close',onClick:close},iconEl('x',16))));
  box.appendChild(h('div',{style:{fontSize:'12px',color:'var(--muted)',marginBottom:'12px'}},
    escHtml(r.destinataire_email||'')+
    (r.relances?' · '+r.relances+' relance'+(r.relances>1?'s':'')+' déjà envoyée'+(r.relances>1?'s':''):'')+
    (r.last_relance_at?' · dernière le '+(r.last_relance_at||'').slice(0,10):'')));
  box.appendChild(h('label',{className:'expe-devis-label'},'Message',msg));
  box.appendChild(h('div',{className:'expe-devis-modal-foot'},
    h('button',{type:'button',className:'btn btn-ghost',onClick:close},'Annuler'),
    h('button',{type:'button',className:'btn btn-accent',onClick:async()=>{
      try{
        await api('/api/expe/devis/reponses/'+r.id+'/relancer',{method:'POST',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify({message:msg.value.trim()||null})});
        showToast('Relance envoyée');
        close(); await ouvrirDetailDemande(demandeId);
      }catch(e){ showToast(e.message||'Relance impossible','danger'); }
    }},'Envoyer la relance')));
  ov.appendChild(box);
  fermerSurFond(ov,close);
  document.body.appendChild(ov);
}

async function ouvrirTimelineDevis(reponseId){
  // Overlay autonome empilé au-dessus du modal de détail : passer par
  // S.expeDevisModal fermerait le détail, et on perdrait le contexte au
  // moment précis où on veut le croiser avec la timeline.
  const ov=h('div',{className:'expe-devis-modal-overlay',style:{zIndex:'12200'}});
  const box=h('div',{className:'expe-devis-modal',style:{maxWidth:'560px'}});
  const body=h('div',{id:'expe-tl-body',style:{color:'var(--muted)',fontSize:'13px'}},'Chargement…');
  const close=()=>{try{ov.remove();}catch(_e){}};
  box.appendChild(h('div',{className:'expe-devis-modal-head'},
    h('span',{style:{fontWeight:'700',fontSize:'15px'}},'Suivi transporteur'),
    h('button',{type:'button',className:'btn-ghost expe-devis-close',onClick:close},iconEl('x',16))));
  box.appendChild(body);
  box.appendChild(h('div',{className:'expe-devis-modal-foot'},
    h('button',{type:'button',className:'btn btn-ghost',onClick:close},'Fermer')));
  ov.appendChild(box);
  fermerSurFond(ov,close);
  document.body.appendChild(ov);
  // Le contenu est redessiné après chaque reclassement : rouvrir la modale
  // empilerait un second overlay et ferait perdre le fil de la lecture.
  const charger=async()=>{
    try{
      const d=await api('/api/expe/devis/reponses/'+reponseId+'/evenements');
      const dest=d.destinataire||{};
      const evts=d.evenements||[];
      body.innerHTML='';
      body.appendChild(h('div',{style:{fontSize:'13px',fontWeight:'700',color:'var(--text)'}},escHtml(dest.nom||'')));
      body.appendChild(h('div',{style:{fontSize:'12px',color:'var(--muted)',marginBottom:'14px'}},escHtml(dest.email||'')));
      if(!evts.length){
        body.appendChild(h('div',{style:{color:'var(--muted)',fontSize:'13px'}},'Aucun événement enregistré.'));
        return;
      }
      const tl=h('div',{className:'expe-tl'});
      evts.forEach(ev=>{
        const row=h('div',{className:'expe-tl-row'+(ev.fiable?'':' expe-tl-doubt')});
        row.appendChild(h('div',{className:'expe-tl-dot'}));
        const main=h('div',{className:'expe-tl-main'});
        main.appendChild(h('div',{className:'expe-tl-lib'},escHtml(ev.libelle||'')));
        main.appendChild(h('div',{className:'expe-tl-meta'},escHtml(ev.date||'')+' · '+escHtml(ev.canal||'')+
          (ev.ip?' · '+escHtml(ev.ip):'')));
        // Un événement RETENU peut aussi porter un motif (proxy de webmail) :
        // l'info est utile, elle ne doit pas disparaître de la timeline.
        if(!ev.fiable){
          main.appendChild(h('div',{className:'expe-tl-motif'},'Écarté — '+escHtml(ev.motif||'signal non fiable')));
        }else if(ev.motif){
          main.appendChild(h('div',{className:'expe-tl-motif expe-tl-motif-ok'},escHtml(ev.motif)));
        }
        // Reclassement manuel : le filtre par IP ne voit que ce qui part de
        // nos locaux, une lecture sur Outlook Web ou sur mobile arrive par
        // les serveurs Microsoft. Celui qui a le mail sous les yeux tranche.
        if(ev.type==='email_ouvert'&&expeCanWrite()&&(ev.fiable||ev.interne)){
          const versInterne=!ev.interne;
          const btn=h('button',{type:'button',className:'btn-ghost expe-tl-btn',
            title:versInterne
              ?'Cette ouverture vient de nous (créateur en copie) — la sortir du compteur'
              :'Rendre cette ouverture au transporteur',
            onClick:async()=>{
              btn.disabled=true;
              try{
                await api('/api/expe/devis/evenements/'+ev.id+'/interne',{
                  method:'POST',
                  headers:{'Content-Type':'application/json'},
                  body:JSON.stringify({interne:versInterne})
                });
                showToast(versInterne?'Ouverture marquée interne.':'Ouverture rendue au transporteur.','success');
                await charger();
                if(S.expeDevisModal&&S.expeDevisModal.type==='detail')await ouvrirDetailDemande(S.expeDevisModal.demandeId);
              }catch(e){
                btn.disabled=false;
                showToast(e.message||'Erreur','danger');
              }
            }},versInterne?"C'était nous":'Finalement non');
          main.appendChild(btn);
        }
        row.appendChild(main);
        tl.appendChild(row);
      });
      body.appendChild(tl);
      body.appendChild(h('div',{className:'expe-tl-note'},
        "Une ouverture d'email n'est pas une preuve de lecture : les images sont bloquées par défaut "+
        "dans Outlook (ouverture invisible) et préchargées par Apple Mail et les filtres antispam "+
        "(ouverture fictive, écartée ci-dessus). Le créateur de la demande étant en copie, sa propre "+
        "relecture charge le même pixel : marquez-la « C'était nous » pour la sortir du compteur. "+
        "La consultation du portail, elle, est certaine — les visites internes n'y sont jamais comptées."));
    }catch(e){
      body.innerHTML='';
      body.appendChild(h('div',{style:{color:'var(--danger)',fontSize:'13px'}},escHtml(e.message||'Erreur')));
    }
  };
  await charger();
}

function renderExpeDevisModal(){
  const m=S.expeDevisModal;
  if(!m)return null;
  const overlay=h('div',{className:'expe-devis-modal-overlay'});
  fermerSurFond(overlay,fermerExpeDevisModal);
  // Le détail porte un comparatif à sept colonnes : à 720 px il faut faire
  // défiler pour atteindre les actions. On l'élargit, sans toucher aux autres
  // modales qui, elles, n'ont qu'un formulaire à afficher.
  const box=h('div',{className:'expe-devis-modal'+(m.type==='detail'?' expe-devis-modal--large':'')});
  const closeBtn=h('button',{type:'button',className:'btn-ghost expe-devis-close',onClick:fermerExpeDevisModal},iconEl('x',16));

  if(m.type==='nouvelle'){
    const f=m.form||{};
    if(!m.step)m.step=1;
    if(!m.checks)m.checks={};
    box.classList.add('expe-wiz');
    const mk=(label,key,opts)=>{
      const o=opts||{};
      const inp=h('input',{type:o.type||'text',className:'expe-devis-inp',value:f[key]!=null?String(f[key]):''});
      if(o.step)inp.step=o.step;
      if(o.min!=null)inp.min=o.min;
      if(o.placeholder)inp.placeholder=o.placeholder;
      inp.addEventListener('input',e=>{m.form[key]=e.target.value;});
      return h('label',{className:'expe-devis-label'},label,inp);
    };
    box.appendChild(h('div',{className:'expe-devis-modal-head'},
      h('span',{style:{fontWeight:'700',fontSize:'15px'}},'Nouvelle demande de devis'),closeBtn));

    // Fil des étapes. Cliquable uniquement vers l'arrière : sauter en avant
    // court-circuiterait la vérification du client et du code postal, et on
    // arriverait à l'envoi avec une demande incomplète.
    const stepper=h('div',{className:'expe-wiz-steps'});
    ['Général','Détails','Transporteurs'].forEach((lbl,i)=>{
      const n=i+1;
      const cls='expe-wiz-step'+(m.step===n?' actif':'')+(m.step>n?' fait':'');
      const el=h('div',{className:cls},h('span',{className:'expe-wiz-num'},String(n)),h('span',null,lbl));
      if(m.step>n){
        el.style.cursor='pointer';
        el.addEventListener('click',()=>{m.step=n;render();});
      }
      stepper.appendChild(el);
      if(i<2)stepper.appendChild(h('div',{className:'expe-wiz-sep'}));
    });
    box.appendChild(stepper);

    if(m.step===1){
      box.appendChild(h('div',{className:'expe-devis-grid'},
        (()=>{
          const c=h('input',{type:'text',className:'expe-devis-inp',value:f.client||'',
            placeholder:'Nom du client',autocomplete:'off'});
          c.addEventListener('input',e=>{m.form.client=e.target.value;});
          return h('label',{className:'expe-devis-label',style:{gridColumn:'1 / -1'}},'Client *',
            expeClientCombo(c));
        })(),
        mk('CP destination *','code_postal_destination',{placeholder:'Ex. 31200'}),
        mk('Pays *','pays_destination',{placeholder:EXPE_DEVIS_PAYS_DEFAUT}),
        mk('Poids (kg)','poids_total_kg',{type:'number',step:'0.1',min:'0'}),
        mk('Palettes','nb_palette',{type:'number',step:'1',min:'0'})
      ));
    }else if(m.step===2){
      const typeSel=h('select',{className:'expe-devis-inp'},
        h('option',{value:'messagerie',selected:(f.type_envoi||'messagerie')==='messagerie'},'Messagerie'),
        h('option',{value:'ramasse',selected:f.type_envoi==='ramasse'},'Ramasse'),
        h('option',{value:'affretement',selected:f.type_envoi==='affretement'},'Affrètement')
      );
      typeSel.addEventListener('change',e=>{m.form.type_envoi=e.target.value;});
      const palSel=h('select',{className:'expe-devis-inp'},
        h('option',{value:'',selected:!f.type_palette},'— Non précisé —'),
        h('option',{value:'europe',selected:f.type_palette==='europe'},'Palette Europe (EUR/EPAL)'),
        h('option',{value:'perdue',selected:f.type_palette==='perdue'},'Palette perdue'),
        h('option',{value:'autre',selected:f.type_palette==='autre'},'Autre palette'),
        h('option',{value:'vrac',selected:f.type_palette==='vrac'},'Sans palette (vrac)')
      );
      palSel.addEventListener('change',e=>{m.form.type_palette=e.target.value;});
      box.appendChild(h('div',{className:'expe-devis-grid'},
        h('label',{className:'expe-devis-label'},'Type d\'envoi',typeSel),
        h('label',{className:'expe-devis-label'},'Type de palette',palSel),
        (()=>{
          const c=h('textarea',{className:'expe-devis-inp',rows:2,placeholder:'Société, rue, ville…'});
          c.value=f.adresse_livraison||'';
          c.addEventListener('input',e=>{m.form.adresse_livraison=e.target.value;});
          return h('label',{className:'expe-devis-label',style:{gridColumn:'1 / -1'}},'Adresse de livraison',c);
        })(),
        (()=>{
          const c=h('input',{type:'date',className:'expe-devis-inp',value:f.date_limite||''});
          c.addEventListener('change',e=>{m.form.date_limite=e.target.value;});
          return h('label',{className:'expe-devis-label'},'Date limite de réponse',c);
        })(),
        (()=>{
          const c=h('input',{type:'text',className:'expe-devis-inp',value:f.contraintes||'',placeholder:'Délai, RDV…'});
          c.addEventListener('input',e=>{m.form.contraintes=e.target.value;});
          return h('label',{className:'expe-devis-label',style:{gridColumn:'1 / -1'}},'Contraintes',c);
        })(),
        (()=>{
          // Pièce jointe : input file natif caché, déclenché par un bouton stylé
          // cohérent avec le design system (btn btn-ghost). Max 20 Mo côté serveur.
          const fileInp=h('input',{type:'file',style:{display:'none'}});
          const btnLbl=h('span',null,m.form.piece_jointe_file?'Changer de fichier':'Sélectionner un fichier');
          const btn=h('button',{type:'button',className:'btn btn-ghost',onClick:()=>fileInp.click()},btnLbl);
          const info=h('div',{style:{fontSize:'12px',color:'var(--muted)',marginTop:'6px'}},
            m.form.piece_jointe_file?('Sélectionné : '+(m.form.piece_jointe_file.name||'')):'Optionnel — max 20 Mo'
          );
          fileInp.addEventListener('change',e=>{
            const ff=(e.target.files&&e.target.files[0])||null;
            m.form.piece_jointe_file=ff;
            btnLbl.textContent=ff?'Changer de fichier':'Sélectionner un fichier';
            info.textContent=ff?('Sélectionné : '+(ff.name||'')):'Optionnel — max 20 Mo';
          });
          return h('label',{className:'expe-devis-label',style:{gridColumn:'1 / -1'}},'Pièce jointe',
            h('div',{style:{display:'flex',flexDirection:'column',alignItems:'flex-start',gap:'2px'}},btn,info,fileInp)
          );
        })()
      ));
    }else{
      box.appendChild(h('p',{style:{fontSize:'12px',color:'var(--muted)',margin:'0 0 12px'}},
        'Expéditeur : ',
        h('strong',null,'le service expéditions'),
        ' · vous êtes en copie. Les réponses reviennent sur la boîte partagée.'
      ));
      box.appendChild(expeDevisListeDestinataires(m,{
        onNouveau:()=>{
          // Le modal transporteur passe au-dessus : on met le wizard de côté
          // au lieu de le perdre, et on le rouvre à l'étape 3 après création.
          S._resumeDevisEnvoi={modal:m};
          set({expeDevisModal:null});
          openTransporteurModal(null);
        }
      }));
    }

    const wizFoot=h('div',{className:'expe-devis-modal-foot'});
    if(m.step>1){
      wizFoot.appendChild(h('button',{type:'button',className:'btn btn-ghost',
        onClick:()=>{m.step-=1;render();}},'← Précédent'));
    }else{
      wizFoot.appendChild(h('button',{type:'button',className:'btn btn-ghost',onClick:fermerExpeDevisModal},'Annuler'));
    }
    if(m.step<3){
      wizFoot.appendChild(h('button',{type:'button',className:'btn btn-accent',
        onClick:()=>{
          if(m.step===1&&!expeWizEtape1Valide(m))return;
          m.step+=1;render();
        }},'Suivant →'));
    }else{
      const btnSeul=h('button',{type:'button',className:'btn btn-ghost',
        title:'Enregistrer la demande sans prévenir les transporteurs — les emails partiront depuis le détail',
        onClick:()=>void validerNouvelleDemande(false)},'Créer sans envoyer');
      const btnEnvoi=h('button',{type:'button',className:'btn btn-accent',
        onClick:()=>void validerNouvelleDemande(true)},m._busy?'Envoi en cours…':'Créer et envoyer');
      if(m._busy){
        btnEnvoi.disabled=true;btnEnvoi.style.opacity='.65';btnEnvoi.style.cursor='wait';
        btnSeul.disabled=true;
      }
      wizFoot.appendChild(btnSeul);
      wizFoot.appendChild(btnEnvoi);
    }
    box.appendChild(wizFoot);
  }else if(m.type==='detail'){
    const d=m.demande||{};
    const reps=m.reponses||[];
    box.appendChild(h('div',{className:'expe-devis-modal-head'},
      h('span',{style:{fontWeight:'700',fontSize:'15px'}},devisRefLabel(d)+' — '+escHtml(d.code_postal_destination||'')
        +expeDevisPaysSuffixe(d)),
      closeBtn));
    box.appendChild(h('div',{style:{fontSize:'12px',color:'var(--muted)',marginBottom:'10px'}},
      (d.client?escHtml(d.client)+' · ':'')+
      (d.poids_total_kg?d.poids_total_kg+' kg · ':'')+
      (d.nb_palette?d.nb_palette+' pal. · ':'')+
      escHtml(d.type_envoi||'')+
      (d.type_palette?' · '+escHtml(expePaletteLabel(d.type_palette)):'')+
      (d.contraintes?' · '+escHtml(d.contraintes):'')
    ));
    if(d.adresse_livraison){
      box.appendChild(h('div',{style:{fontSize:'12px',color:'var(--text2)',marginTop:'-4px',marginBottom:'10px',
        whiteSpace:'pre-line',display:'flex',gap:'6px',alignItems:'flex-start'}},
        h('span',{style:{fontWeight:'700',color:'var(--muted)'}},'Livraison :'),
        h('span',null,d.adresse_livraison)));
    }
    // Échéance + compteur de réponses : « il en manque combien » est la
    // question qu'on se pose en ouvrant le détail, elle ne doit pas obliger à
    // compter les lignes du tableau.
    (function(){
      const bar=h('div',{style:{display:'flex',gap:'8px',flexWrap:'wrap',alignItems:'center',marginBottom:'14px'}});
      const modifiable=expeCanWrite()&&d.statut==='ouverte';
      // Une seule représentation de l'échéance, pas deux. Il y avait la
      // pastille ET un champ date juste en dessous : outre le doublon,
      // l'`input type=date` déclenche son `change` sur une saisie clavier
      // partielle, donc une date tapée à la main partait au serveur avant
      // d'être finie. La pastille devient le point d'entrée, et l'édition
      // passe par un popover qui ne valide qu'à la demande.
      const ech=expeDevisEcheanceTag(d)
        ||(modifiable?h('span',{className:'expe-devis-pill muted'},'Sans date limite'):null);
      if(ech){
        if(modifiable){
          ech.classList.add('expe-pill-edit');
          ech.title='Modifier la date limite';
          ech.addEventListener('click',ev=>{ev.stopPropagation();ouvrirEditionDateLimite(d,ech);});
        }
        bar.appendChild(ech);
      }
      const env=reps.filter(r=>r.sent_at).length;
      const rec=reps.filter(r=>r.prix!=null).length;
      if(env){
        bar.appendChild(h('span',{className:'expe-devis-pill '+(rec>=env?'ok':'accent')},
          rec+' / '+env+' réponse'+(env>1?'s':'')+(rec>=env?' — toutes reçues':'')));
      }
      const ac=reps.filter(r=>r.a_confirmer).length;
      if(ac){
        bar.appendChild(h('span',{className:'expe-devis-pill warn',
          title:'Offres reçues avant la révision '+(Number(d.revision)||0)},ac+' à confirmer'));
      }
      if(bar.childElementCount)box.appendChild(bar);
    })();

    // Modifications après envoi : ce qui a changé, quand, et qui a été prévenu.
    (function(){
      const revs=m.revisions||[];
      if(!revs.length)return;
      const wrap=h('div',{className:'expe-devis-revisions'},
        h('div',{className:'expe-devis-pj-titre'},'Modifications après envoi'));
      revs.forEach(rv=>{
        const champs=(rv.changements||[]).map(c=>{
          const f=x=>x==null||x===''?'—':(c.champ==='type_palette'?expePaletteLabel(x):String(x))+(c.champ==='poids_total_kg'?' kg':'');
          return (EXPE_DEVIS_CHAMPS_LIBELLES[c.champ]||c.champ)+' : '+f(c.avant)+' → '+f(c.apres);
        }).join(' · ');
        const prev=Number(rv.nb_envoyes)||0, ko=Number(rv.nb_echecs)||0;
        wrap.appendChild(h('div',{className:'expe-devis-revision'},
          h('span',{className:'expe-devis-pill '+(rv.rechiffrage?'warn':'muted')},
            rv.rechiffrage?'Révision '+rv.revision:'Information'),
          h('span',{className:'expe-devis-revision-date'},String(rv.created_at||'').slice(0,16).replace('T',' ')),
          h('span',{className:'expe-devis-revision-champs'},champs),
          h('span',{className:'expe-devis-revision-date'},
            prev+' prévenu'+(prev>1?'s':'')+(ko?' · '+ko+' échec'+(ko>1?'s':''):''))));
      });
      box.appendChild(wrap);
    })();

    // Pièces jointes — liste, ajout, suppression. Auparavant une seule
    // colonne : le second fichier chassait le premier sans le dire.
    (function(){
      const pjs=m.pieces_jointes||[];
      const sifa=pjs.filter(p=>p.origine==='sifa');
      const trp=pjs.filter(p=>p.origine==='transporteur');
      const wrap=h('div',{className:'expe-devis-pj'});
      const lignePJ=(p,supprimable)=>h('div',{className:'expe-devis-pj-item'},
        h('a',{href:'/api/expe/devis/pieces-jointes/'+p.id,target:'_blank',rel:'noopener',
          className:'expe-devis-pj-lien'},iconEl('paperclip',12),escHtml(p.filename||'fichier')),
        p.taille_octets?h('span',{className:'expe-devis-pj-taille'},
          Math.max(1,Math.round(p.taille_octets/1024))+' Ko'):null,
        (supprimable&&expeCanWrite())?h('button',{type:'button',className:'expe-pal-eur-act expe-pal-eur-act--bad',
          style:{width:'22px',height:'22px'},title:'Supprimer',
          onClick:async()=>{
            if(!confirm('Supprimer '+(p.filename||'ce fichier')+' ?'))return;
            try{
              await api('/api/expe/devis/pieces-jointes/'+p.id,{method:'DELETE'});
              showToast('Pièce jointe supprimée'); await ouvrirDetailDemande(d.id);
            }catch(e){ showToast(e.message||'Erreur','danger'); }
          }},iconEl('x',11)):null
      );
      if(sifa.length||d.statut==='ouverte'){
        wrap.appendChild(h('div',{className:'expe-devis-pj-titre'},'Documents joints à la demande'));
        sifa.forEach(p=>wrap.appendChild(lignePJ(p,d.statut==='ouverte')));
        if(!sifa.length)wrap.appendChild(h('div',{className:'expe-devis-pj-vide'},'Aucun document.'));
        if(expeCanWrite()&&d.statut==='ouverte'){
          const fi=h('input',{type:'file',multiple:true,style:{display:'none'}});
          fi.addEventListener('change',async e=>{
            const fs=Array.from(e.target.files||[]);
            if(!fs.length)return;
            const fd=new FormData();
            fs.forEach(f2=>fd.append('files',f2));
            try{
              const r=await fetch('/api/expe/devis/demandes/'+d.id+'/pieces-jointes',
                {method:'POST',credentials:'include',body:fd});
              if(!r.ok)throw new Error(await r.text().catch(()=>String(r.status)));
              showToast(fs.length+' fichier(s) ajouté(s)');
              await ouvrirDetailDemande(d.id); await chargerDemandes();
            }catch(err){ showToast(err.message||'Envoi impossible','danger'); }
          });
          wrap.appendChild(h('button',{type:'button',className:'btn-ghost',
            style:{fontSize:'12px',padding:'4px 10px',marginTop:'6px'},
            onClick:()=>fi.click()},iconEl('plus',12),' Ajouter des fichiers'));
          wrap.appendChild(fi);
        }
      }
      if(trp.length){
        wrap.appendChild(h('div',{className:'expe-devis-pj-titre',style:{marginTop:'10px'}},
          'Fichiers déposés par les transporteurs'));
        trp.forEach(p=>{
          const rep=reps.find(r=>String(r.id)===String(p.reponse_id));
          const l=lignePJ(p,false);
          if(rep)l.appendChild(h('span',{className:'expe-devis-pj-taille'},'— '+escHtml(rep.nom_transporteur||'')));
          wrap.appendChild(l);
        });
      }
      if(wrap.childElementCount)box.appendChild(wrap);
    })();

    (function(){
      const barre=h('div',{style:{marginBottom:'16px',display:'flex',gap:'8px',flexWrap:'wrap'}});
      if(d.statut==='ouverte'&&expeCanWrite()){
        barre.appendChild(h('button',{type:'button',className:'btn btn-accent',
          onClick:()=>void ouvrirModalEnvoi(d.id)},'Envoyer les demandes'));
      }
      if(reps.length){
        barre.appendChild(h('button',{type:'button',className:'btn btn-ghost',
          title:'Comparatif imprimable (nouvelle fenêtre)',
          onClick:()=>window.open('/api/expe/devis/demandes/'+d.id+'/imprimer','_blank','noopener')
        },iconEl('printer',12),' Imprimer le comparatif'));
      }
      if(expeCanWrite()){
        barre.appendChild(h('button',{type:'button',className:'btn btn-ghost',
          title:'Créer une nouvelle demande à partir de celle-ci',
          onClick:()=>void dupliquerDemande(d.id)},iconEl('copy',12),' Dupliquer'));
      }
      // Avant envoi : simple correction. Après envoi : la demande passe en
      // révision suivante et les transporteurs sollicités sont prévenus — on
      // ne clôture plus pour dupliquer.
      if(d.statut==='ouverte'&&expeCanWrite()){
        const envoyee=m.deja_envoyee||reps.some(r=>r.sent_at);
        barre.appendChild(h('button',{type:'button',className:'btn btn-ghost',
          title:envoyee?'Modifier la demande et prévenir les transporteurs sollicités':"Corriger l'entête de la demande",
          onClick:()=>ouvrirEditionDemande(d,{reponses:reps,deja_envoyee:envoyee})},
          iconEl('edit',12),envoyee?' Modifier et prévenir':' Modifier'));
      }
      if(d.statut==='ouverte'&&expeCanWrite()){
        barre.appendChild(h('button',{type:'button',className:'btn btn-ghost',
          style:{color:'var(--danger)',borderColor:'var(--danger)',background:'transparent'},
          title:'Clôturer cette demande (déplace dans l’historique)',
          onClick:()=>void cloturerDemande(d.id)},iconEl('check-circle',12),' Clôturer'));
      }
      if(expeCanWrite()&&!d.deleted_at){
        barre.appendChild(h('button',{type:'button',className:'btn-ghost',
          style:{fontSize:'12px',color:'var(--muted)',marginLeft:'auto'},
          title:'Mettre à la corbeille (restaurable)',
          onClick:()=>void supprimerDemandeDevis(d.id)},iconEl('x',12),' Corbeille'));
      }
      if(barre.childElementCount)box.appendChild(barre);
    })();
    const {bestPrix,bestDelai}=expeDevisMeilleursReponses(reps);
    const head=h('tr',null,
      h('th',null,'Transporteur'),h('th',null,'Statut'),h('th',null,'Engagement'),h('th',null,'Prix HT'),
      h('th',null,'Délai'),h('th',null,'Commentaire'),h('th',null,'')
    );
    const body=reps.length?reps.map(r=>{
      const sl=expeDevisStatutLabel(r.statut);
      const acts=[];
      if(r.statut==='recue'&&expeCanWrite())acts.push(h('button',{type:'button',className:'btn-ghost',style:{fontSize:'12px',color:'var(--success)'},onClick:()=>{
        if(r.a_confirmer&&!confirm('Cette offre porte sur une version antérieure de la demande. La retenir quand même ?'))return;
        void retenirReponse(r.id,d.id);
      }},'Retenir'));
      // Plus de restriction au statut : un transporteur qui a consulté le
      // portail sans y répondre envoie souvent son prix par mail, et une
      // offre reçue se corrige. La restriction aux lignes « envoyée » privait
      // précisément ces cas-là de saisie.
      if(expeCanWrite()&&d.statut==='ouverte'){
        const dejaChiffre=(r.prix!=null);
        acts.push(h('button',{type:'button',className:'btn-ghost',style:{fontSize:'12px'},
          title:dejaChiffre?'Corriger la réponse saisie':'Saisir une réponse reçue par email',
          onClick:()=>ouvrirSaisieReponse(r,d.id)},dejaChiffre?'Corriger':'Saisir réponse'));
      }
      if(r.sent_at)acts.push(h('button',{type:'button',className:'btn-ghost',style:{fontSize:'12px',padding:'4px 6px'},
        title:"Suivi d'engagement",onClick:()=>void ouvrirTimelineDevis(r.id)},iconEl('activity',13)));
      const silencieux=(r.statut==='envoyee'||r.statut==='ouvert'||r.statut==='echec');
      if(d.statut==='ouverte'&&(silencieux||r.a_confirmer)&&r.sent_at&&expeCanWrite()){
        acts.push(h('button',{type:'button',className:'btn-ghost',style:{fontSize:'12px',padding:'4px 6px'},
          title:(r.a_confirmer?'Relancer pour confirmation du prix':'Relancer')+(r.relances?' ('+r.relances+' déjà envoyée'+(r.relances>1?'s':'')+')':''),
          onClick:()=>ouvrirRelanceDevis(r,d.id)},iconEl('mail',13)));
      }
      if(r.sent_at)acts.push(h('button',{type:'button',className:'btn-ghost',style:{fontSize:'12px',padding:'4px 6px'},
        title:'Copier le lien portail de ce transporteur',
        onClick:()=>void copierLienPortail(r.id)},iconEl('link',13)));
      if(d.statut==='ouverte'&&r.statut!=='recue'&&r.statut!=='retenue'&&expeCanWrite()){
        acts.push(h('button',{type:'button',className:'btn-ghost',
          style:{fontSize:'12px',padding:'4px 6px',color:'var(--danger)'},
          title:'Retirer ce destinataire de la demande',
          onClick:()=>void retirerDestinataire(r,d.id)},iconEl('x',13)));
      }
      const prixTxt=r.prix!=null?Number(r.prix).toFixed(2)+' €':'—';
      const delTxt=r.delai_jours!=null?'J+'+r.delai_jours:'—';
      const isBestPrix=r.prix!=null&&bestPrix!=null&&Number(r.prix)===bestPrix;
      const isBestDelai=r.delai_jours!=null&&bestDelai!=null&&Number(r.delai_jours)===bestDelai;
      const commentParts=[];
      if(r.commentaire)commentParts.push(h('div',null,escHtml(r.commentaire)));
      else if(expeCanWrite()&&d.statut==='ouverte'){
        commentParts.push(h('div',{style:{color:'var(--muted)',fontStyle:'italic'}},'+ Commentaire'));
      }
      if(r.statut==='retenue'&&r.retention_comment){
        commentParts.push(h('div',{style:{marginTop:'4px',padding:'6px 8px',background:'var(--accent-bg)',borderRadius:'6px',color:'var(--text2)'}},
          h('strong',{style:{color:'var(--accent)'}},'Message envoyé : '),
          escHtml(r.retention_comment)
        ));
      }
      if(r.statut==='retenue'&&r.retention_file_path){
        commentParts.push(h('a',{
          href:'/api/expe/devis/reponses/'+r.id+'/retention-fichier',
          target:'_blank',rel:'noopener',
          style:{display:'inline-block',marginTop:'4px',fontSize:'12px',color:'var(--accent)',textDecoration:'none'}
        },'Pièce jointe : '+escHtml(r.retention_file_filename||'fichier')));
      }
      return h('tr',null,
        h('td',{style:{fontWeight:'600'}},escHtml(r.nom_transporteur||'—')),
        h('td',null,h('span',{style:{color:sl.c,textDecoration:sl.strike?'line-through':'none'}},sl.t),
          r.a_confirmer?h('span',{className:'expe-devis-pill warn',style:{marginLeft:'6px'},
            title:'Offre donnée sur la révision '+(Number(r.revision_offre)||0)+' — la demande a changé depuis'},'À confirmer'):null),
        h('td',null,expeEngagementCell(r)),
        h('td',r.a_confirmer?{style:{color:'var(--muted)'}}:null,expeDevisCellValeur(prixTxt,isBestPrix)),
        h('td',null,expeDevisCellValeur(delTxt,isBestDelai)),
        (()=>{
          const cell=h('td',{style:{fontSize:'12px',color:'var(--text2)'}},...commentParts);
          if(expeCanWrite()&&d.statut==='ouverte'){
            cell.style.cursor='pointer';
            cell.title='Cliquer pour éditer le commentaire';
            // Un lien de pièce jointe posé dans la même cellule doit rester
            // cliquable : sans ce garde-fou, ouvrir le fichier basculait la
            // cellule en édition au lieu de le télécharger.
            cell.addEventListener('click',ev=>{
              if(ev.target&&ev.target.closest&&ev.target.closest('a'))return;
              editerCommentaireInline(cell,r,d.id);
            });
          }
          return cell;
        })(),
        h('td',null,...acts)
      );
    }):[h('tr',null,h('td',{colSpan:7,style:{color:'var(--muted)',fontStyle:'italic'}},'Aucune réponse.'))];
    box.appendChild(h('div',{className:'expe-devis-table-wrap expe-devis-comp-wrap'},
      h('table',{className:'table-std expe-devis-comp'},h('thead',null,head),h('tbody',null,...body))
    ));
  }else if(m.type==='envoi'){
    if(!m.checks)m.checks={};
    box.appendChild(h('div',{className:'expe-devis-modal-head'},
      h('span',{style:{fontWeight:'700',fontSize:'15px'}},'Envoyer les demandes de tarif'),closeBtn));
    box.appendChild(h('p',{style:{fontSize:'12px',color:'var(--muted)',margin:'0 0 12px'}},
      'Expéditeur : ',
      h('strong',null,'le service expéditions'),
      ' · vous êtes en copie. Les réponses reviennent sur la boîte partagée.'
    ));
    box.appendChild(expeDevisListeDestinataires(m,{
      onNouveau:()=>{
        // Le modal envoi (z=12100) masque le modal transporteur (z=12000) :
        // on ferme l'envoi mais on sauve l'etat pour reprise apres creation.
        S._resumeDevisEnvoi={modal:m};
        set({expeDevisModal:null});
        openTransporteurModal(null);
      }
    }));
    const envAnnuler=h('button',{type:'button',className:'btn btn-ghost',onClick:fermerExpeDevisModal},'Annuler');
    const envBtn=h('button',{type:'button',className:'btn btn-accent',onClick:()=>void confirmerEnvoi(m.demandeId)},m._sending?'Envoi en cours…':'Envoyer');
    if(m._sending){
      envBtn.disabled=true;
      envBtn.style.opacity='.65';
      envBtn.style.cursor='wait';
      envAnnuler.disabled=true;
    }
    box.appendChild(h('div',{className:'expe-devis-modal-foot'},envAnnuler,envBtn));
  }else if(m.type==='saisie'){
    const f=m.form||{};
    box.appendChild(h('div',{className:'expe-devis-modal-head'},
      h('span',{style:{fontWeight:'700',fontSize:'15px'}},
        'Réponse reçue'+(m.nom?' — '+m.nom:'')),closeBtn));
    box.appendChild(h('p',{style:{fontSize:'12px',color:'var(--muted)',margin:'0 0 14px',lineHeight:'1.6'}},
      "Prix et délai sont facultatifs : un commentaire seul suffit à noter ce que le transporteur a répondu."));
    const prix=h('input',{type:'number',step:'0.01',min:'0',className:'expe-devis-inp',value:f.prix,
      placeholder:'Laisser vide si pas de prix'});
    prix.addEventListener('input',e=>{f.prix=e.target.value;});
    const del=h('input',{type:'number',min:'0',className:'expe-devis-inp',value:f.delai});
    del.addEventListener('input',e=>{f.delai=e.target.value;});
    const com=h('textarea',{className:'expe-devis-inp',rows:3,
      placeholder:'Ex. « ne dessert pas cette zone », « attend le poids exact »',
      style:{resize:'vertical',minHeight:'72px',fontFamily:'inherit'}});
    com.value=f.comment||'';
    com.addEventListener('input',e=>{f.comment=e.target.value;});
    // Case « sans suite » : elle grise le prix plutôt que de le refuser au
    // moment d'enregistrer. Un champ visiblement neutralisé se comprend seul,
    // un message d'erreur au clic oblige à deviner la règle.
    const ss=h('input',{type:'checkbox'});
    ss.checked=!!f.sans_suite;
    const majSansSuite=()=>{
      prix.disabled=ss.checked; del.disabled=ss.checked;
      prix.style.opacity=ss.checked?'.5':'1';
      del.style.opacity=ss.checked?'.5':'1';
    };
    ss.addEventListener('change',e=>{f.sans_suite=e.target.checked;majSansSuite();});
    box.appendChild(h('div',{className:'expe-devis-grid'},
      h('label',{className:'expe-devis-label',title:'Taxe carburant, surcharges et frais annexes inclus : ajouter la taxe si le transporteur l\'a donnée à part.'},'Prix HT tout compris (€)',prix),
      h('label',{className:'expe-devis-label'},'Délai (j. ouvrés)',del),
      h('label',{className:'expe-devis-label',style:{gridColumn:'1 / -1'}},'Commentaire',com)
    ));
    box.appendChild(h('label',{style:{display:'flex',alignItems:'center',gap:'8px',
      fontSize:'13px',color:'var(--text2)',margin:'4px 0 12px',cursor:'pointer'}},
      ss,
      h('span',null,'Ne chiffre pas cette demande — classer ',
        h('strong',{style:{color:'var(--text)'}},'Sans suite'))
    ));
    majSansSuite();
    box.appendChild(h('div',{className:'expe-devis-modal-foot'},
      h('button',{type:'button',className:'btn btn-ghost',onClick:()=>void ouvrirDetailDemande(m.demandeId)},'Retour'),
      h('button',{type:'button',className:'btn btn-accent',onClick:()=>void validerSaisieReponse(m.reponseId,m.demandeId)},'Enregistrer')
    ));
  }else if(m.type==='retenir'){
    const f=m.form||{};
    box.appendChild(h('div',{className:'expe-devis-modal-head'},
      h('span',{style:{fontWeight:'700',fontSize:'15px'}},'Retenir cette offre'),closeBtn));
    box.appendChild(h('p',{style:{fontSize:'13px',color:'var(--text2)',margin:'0 0 14px',lineHeight:'1.55'}},
      'Un email de confirmation sera envoyé au transporteur avec le récap de la mission. Vous pouvez y joindre un commentaire libre et une pièce jointe (bon de commande, instructions particulières…).'
    ));
    const com=h('textarea',{className:'expe-devis-inp',rows:4,placeholder:'Message à joindre à l\'email de confirmation (optionnel)',style:{resize:'vertical',minHeight:'96px',fontFamily:'inherit'}});
    com.value=f.commentaire||'';
    com.addEventListener('input',e=>{f.commentaire=e.target.value;});
    // Piece jointe : input file cache, bouton stylé
    const fileInp=h('input',{type:'file',style:{display:'none'}});
    const btnLbl=h('span',null,f.fichier?'Changer de fichier':'Sélectionner un fichier');
    const pjBtn=h('button',{type:'button',className:'btn btn-ghost',onClick:()=>fileInp.click()},btnLbl);
    const pjInfo=h('div',{style:{fontSize:'12px',color:'var(--muted)',marginTop:'6px'}},
      f.fichier?('Sélectionné : '+(f.fichier.name||'')):'Optionnel — max 20 Mo'
    );
    fileInp.addEventListener('change',e=>{
      const ff=(e.target.files&&e.target.files[0])||null;
      f.fichier=ff;
      btnLbl.textContent=ff?'Changer de fichier':'Sélectionner un fichier';
      pjInfo.textContent=ff?('Sélectionné : '+(ff.name||'')):'Optionnel — max 20 Mo';
    });
    box.appendChild(h('div',{className:'expe-devis-grid',style:{gridTemplateColumns:'1fr'}},
      h('label',{className:'expe-devis-label'},'Message pour le transporteur',com),
      h('label',{className:'expe-devis-label'},'Pièce jointe',
        h('div',{style:{display:'flex',flexDirection:'column',alignItems:'flex-start',gap:'2px'}},pjBtn,pjInfo,fileInp)
      )
    ));
    // Les autres transporteurs sollicites apprennent l'issue : « offre non
    // retenue » s'ils ont chiffre, « plus d'actualite » s'ils n'ont pas
    // encore repondu. Coche par defaut — un transporteur laisse sans nouvelles
    // relance, ou pire, bloque un camion.
    const prev=h('input',{type:'checkbox'});
    prev.checked=f.prevenir_autres!==false;
    prev.addEventListener('change',e=>{f.prevenir_autres=e.target.checked;});
    box.appendChild(h('label',{style:{display:'flex',alignItems:'flex-start',gap:'8px',
      fontSize:'13px',color:'var(--text2)',margin:'4px 0 14px',cursor:'pointer',lineHeight:'1.5'}},
      prev,
      h('span',null,
        h('strong',{style:{color:'var(--text)'}},'Prévenir les autres transporteurs'),
        h('br'),
        'Offre non retenue pour ceux qui ont chiffré, demande plus d\'actualité pour ceux qui n\'ont pas répondu.')
    ));
    const cancelBtn=h('button',{type:'button',className:'btn btn-ghost',onClick:fermerExpeDevisModal},'Annuler');
    const confirmBtn=h('button',{type:'button',className:'btn btn-accent',
      onClick:()=>void confirmerRetenirAvecFichier(m.reponseId,m.demandeId)
    },m.inflight?'Envoi…':'Retenir et envoyer');
    if(m.inflight){
      confirmBtn.disabled=true;
      confirmBtn.style.opacity='.65';
      confirmBtn.style.cursor='wait';
      cancelBtn.disabled=true;
    }
    box.appendChild(h('div',{className:'expe-devis-modal-foot'},cancelBtn,confirmBtn));
    }else if(m.type==='prospect'){
    const f=m.form||{};
    const mk=(label,key,opts)=>{
      const o=opts||{};
      let el;
      if(o.select){
        el=o.select;
      }else{
        el=h('input',{type:o.type||'text',className:'expe-devis-inp',value:f[key]!=null?String(f[key]):''});
        el.addEventListener('input',e=>{f[key]=e.target.value;});
      }
      return h('label',{className:'expe-devis-label',style:o.full?{gridColumn:'1 / -1'}:null},label,el);
    };
    const statSel=h('select',{className:'expe-devis-inp'},
      ...['a_contacter','en_discussion','reference','ecarte'].map(v=>{
        const labels={a_contacter:'A contacter',en_discussion:'En discussion',reference:'Référence',ecarte:'Ecarté'};
        return h('option',{value:v,selected:(f.statut_demarchage||'a_contacter')===v},labels[v]);
      })
    );
    statSel.addEventListener('change',e=>{f.statut_demarchage=e.target.value;});
    const typeSel=h('select',{className:'expe-devis-inp'},
      h('option',{value:'messagerie',selected:(f.type_service||'messagerie')==='messagerie'},'Messagerie'),
      h('option',{value:'affretement',selected:f.type_service==='affretement'},'Affrètement'),
      h('option',{value:'les_deux',selected:f.type_service==='les_deux'},'Les deux')
    );
    typeSel.addEventListener('change',e=>{f.type_service=e.target.value;});
    box.appendChild(h('div',{className:'expe-devis-modal-head'},
      h('span',{style:{fontWeight:'700',fontSize:'15px'}},m.prospectId?'Modifier le prospect':'Nouveau prospect'),closeBtn));
    box.appendChild(h('div',{className:'expe-devis-grid'},
      mk('Nom du transporteur *','nom',{full:true}),
      mk('Statut','statut_demarchage',{select:statSel}),
      mk('Type de service','type_service',{select:typeSel}),
      mk('Email','contact_email',{type:'email'}),
      mk('Téléphone','contact_tel'),
      mk('Zone couverte','zone_couverte'),
      mk('Capacité max (pal.)','capacite_max_pal',{type:'number'}),
      mk('Notes','notes',{full:true})
    ));
    if(m.prospectId&&expeCanWrite()){
      box.appendChild(h('button',{type:'button',className:'btn-ghost',style:{color:'var(--danger)',fontSize:'12px',marginBottom:'12px'},
        onClick:()=>void supprimerProspect(m.prospectId)},'Supprimer ce prospect'));
    }
    box.appendChild(h('div',{className:'expe-devis-modal-foot'},
      h('button',{type:'button',className:'btn btn-ghost',onClick:fermerExpeDevisModal},'Annuler'),
      h('button',{type:'button',className:'btn btn-accent',onClick:()=>void sauvegarderProspect()},m.prospectId?'Enregistrer':'Créer')
    ));
  }

  overlay.appendChild(box);
  return overlay;
}

function renderExpeDevisSection(){
  const demandes=S.devis_demandes||[];
  const filtre=S.devis_filtre||'ouverte';
  const q=(S.devis_q||'').trim();
  const emptyMsg=q
    ? 'Aucun résultat pour « '+q+' »'
    : filtre==='historique'
    ? 'Aucune demande clôturée.'
    : (filtre==='corbeille' ? 'La corbeille est vide.'
      : (filtre==='toutes' ? 'Aucune demande enregistrée.' : 'Aucune demande en cours.'));
  // Le moteur de guide remplit ce créneau lui-même (`bookBtn`) : il décide
  // seul de qui voit le bouton, on ne duplique pas cette règle ici.
  const guideSlot=h('span',{id:'expe-devis-guide-slot'});
  requestAnimationFrame(()=>{try{expeDevisInitGuide();}catch(_e){}});
  const head=h('div',{className:'expe-devis-page-head'},
    h('div',{style:{display:'flex',alignItems:'center',gap:'10px'}},
      expeCanWrite()?h('button',{type:'button',className:'btn btn-accent',onClick:()=>void ouvrirModalNouvelleDemande(null)},iconEl('plus',14),' Nouvelle demande'):null,
      guideSlot
    ),
    h('div',{className:'expe-devis-filtre'},
      ...[['ouverte','Ouvertes'],['historique','Historique'],['toutes','Toutes'],['corbeille','Corbeille']]
        .map(([k,lbl])=>h('button',{type:'button',
          className:'btn-ghost'+(filtre===k?' active-filtre':'')+(k==='corbeille'?' expe-devis-filtre--trash':''),
          onClick:()=>{S.devis_filtre=k;void chargerDemandes();}},lbl))
    )
  );
  const recherche=h('input',{
    id:'expe-devis-search',
    type:'search',
    className:'expe-devis-search',
    placeholder:'Rechercher (réf., client, CP, pays, transporteur, contraintes…)',
    value:S.devis_q||'',
    onInput:e=>{S.devis_q=e.target.value;planifierRechercheDevis();},
    onKeydown:e=>{
      if(e.key==='Escape'&&S.devis_q){
        e.preventDefault();
        S.devis_q='';e.target.value='';
        if(_expeDevisSearchT)clearTimeout(_expeDevisSearchT);
        void chargerDemandes();
      }
    }
  });
  let list;
  if(!demandes.length){
    list=h('p',{style:{color:'var(--muted)',fontSize:'13px',margin:'24px 0'}},emptyMsg);
  }else{
    list=h('div',{className:'expe-devis-cards'},
      ...demandes.map(d=>{
        const pills=[];
        const ech=expeDevisEcheanceTag(d);
        if(ech)pills.push(ech);
        const suivi=expeDevisSuiviTag(d);
        if(suivi)pills.push(suivi);
        if(d.nb_pieces_jointes)pills.push(h('span',{className:'expe-devis-pill muted expe-devis-pill-pj',
          title:d.nb_pieces_jointes+' pièce(s) jointe(s)'},
          iconEl('paperclip',11),String(d.nb_pieces_jointes)));
        if(d.deleted_at)pills.push(h('span',{className:'expe-devis-pill danger'},'Corbeille'));
        else if(d.statut==='cloturee')pills.push(h('span',{className:'expe-devis-pill muted'},'Clôturée'));
        const actions=[];
        if(d.deleted_at&&expeCanWrite()){
          // Deux gestes pour détruire : restaurer est à portée de clic,
          // purger demande d'être venu jusqu'à la corbeille.
          actions.push(h('button',{type:'button',className:'btn-ghost',
            style:{fontSize:'12px',padding:'4px 8px'},title:'Restaurer cette demande',
            onClick:e=>void restaurerDemande(d.id,e)},iconEl('rotate-ccw',12),' Restaurer'));
          actions.push(h('button',{type:'button',className:'btn-ghost',
            style:{fontSize:'12px',color:'var(--danger)',padding:'4px 8px'},
            title:'Supprimer définitivement (fichiers compris)',
            onClick:e=>void purgerDemande(d.id,e)},iconEl('x',12),' Purger'));
        }else if(expeCanWrite()){
          actions.push(h('button',{type:'button',className:'btn-ghost',
            style:{fontSize:'12px',padding:'4px 8px'},title:'Dupliquer cette demande',
            onClick:e=>void dupliquerDemande(d.id,e)},iconEl('copy',12)));
          if(d.statut==='ouverte'){
            actions.push(h('button',{
              type:'button',
              className:'btn-ghost',
              style:{fontSize:'12px',color:'var(--danger)',padding:'4px 8px'},
              title:'Clôturer cette demande (déplace dans l’historique)',
              onClick:e=>void cloturerDemande(d.id,e)
            },iconEl('check-circle',12),' Clôturer'));
          }
        }
        const card=h('div',{className:'expe-devis-card',onClick:()=>void ouvrirDetailDemande(d.id)},
          h('div',{style:{display:'flex',justifyContent:'space-between',alignItems:'flex-start',gap:'12px'}},
            h('div',null,
              h('div',{style:{fontSize:'13px',fontWeight:'700',color:'var(--text)',marginBottom:'4px'}},
                devisRefLabel(d)+' — '+escHtml(d.code_postal_destination||'CP inconnu')+expeDevisPaysSuffixe(d)+' — '+escHtml(d.type_envoi||'')),
              // Le client d'abord : c'est par lui qu'on retrouve une demande de
              // memoire, pas par son numero. Ligne dediee et non fondue dans la
              // ligne meta grise, qui elle ne porte que du gabarit.
              d.client?h('div',{style:{fontSize:'12px',fontWeight:'600',color:'var(--text2)',marginBottom:'3px',
                display:'flex',alignItems:'center',gap:'5px'}},
                iconEl('users',11),escHtml(d.client)):null,
              h('div',{style:{fontSize:'12px',color:'var(--muted)'}},
                (d.poids_total_kg?d.poids_total_kg+' kg ':'')+
                (d.nb_palette?d.nb_palette+' pal. ':'')+
                (d.type_palette?'· '+escHtml(expePaletteLabel(d.type_palette))+' ':'')+
                '· '+(d.created_at||'').slice(0,10)
              )
            ),
            h('div',{style:{display:'flex',gap:'6px',flexWrap:'wrap',alignItems:'center'}},...pills,...actions)
          ),
          d.contraintes?h('div',{style:{marginTop:'8px',fontSize:'12px',color:'var(--text2)'}},escHtml(d.contraintes)):null
        );
        return card;
      })
    );
  }
  return h('div',{id:'section-devis'},head,recherche,list);
}

function renderExpeProspectsSection(){
  const rows=S.prospects||[];
  const LABELS={
    a_contacter:{label:'A contacter',color:'var(--warn)'},
    en_discussion:{label:'En discussion',color:'var(--accent)'},
    reference:{label:'Référence',color:'var(--success)'},
    ecarte:{label:'Ecarté',color:'var(--muted)'}
  };
  const head=h('div',{style:{display:'flex',justifyContent:'flex-end',marginBottom:'12px'}},
    expeCanWrite()?h('button',{type:'button',className:'btn btn-accent',onClick:()=>ouvrirModalProspect(null)},'Ajouter un prospect'):null
  );
  const thead=h('tr',null,
    h('th',null,'Nom'),h('th',null,'Zone'),h('th',null,'Service'),
    h('th',null,'Capacité'),h('th',null,'Statut'),h('th',null,'Email'),h('th',null,'')
  );
  const tbody=rows.length?rows.map(p=>{
    const s=LABELS[p.statut_demarchage]||{label:p.statut_demarchage,color:'var(--muted)'};
    const rowCls=p.statut_demarchage==='ecarte'?'expe-prospect-ecarte':'';
    return h('tr',{className:rowCls},
      h('td',{style:{fontWeight:'600'}},escHtml(p.nom)),
      h('td',null,escHtml(p.zone_couverte||'—')),
      h('td',null,escHtml(p.type_service||'—')),
      h('td',null,p.capacite_max_pal!=null?p.capacite_max_pal+' pal.':'—'),
      h('td',null,h('span',{style:{color:s.color,fontWeight:'600',fontSize:'12px'}},escHtml(s.label))),
      h('td',{style:{fontSize:'12px',color:'var(--text2)'}},escHtml(p.contact_email||'—')),
      expeCanWrite()?h('td',null,h('button',{type:'button',className:'btn-ghost',title:'Modifier',onClick:e=>{e.stopPropagation();ouvrirModalProspect(p.id);}},iconEl('edit',14))):h('td',null,'—')
    );
  }):[h('tr',null,h('td',{colSpan:7,style:{color:'var(--muted)',fontStyle:'italic'}},'Aucun prospect.'))];
  if(expeEnCartes()){
    return h('div',{id:'section-prospects'},
      head,
      rows.length
        ? h('div',{className:'expe-cartes'},...rows.map(expeCarteProspect))
        : h('div',{className:'msf-empty'},'Aucun prospect.')
    );
  }
  return h('div',{id:'section-prospects'},
    head,
    h('div',{className:'expe-prospects-table-wrap'},
      h('table',{className:'table-std expe-prospects-table'},h('thead',null,thead),h('tbody',null,...tbody))
    )
  );
}
""".replace("__EXPE_DEVIS_PAYS_DEFAUT__", json.dumps(EXPE_DEVIS_PAYS_DEFAUT))

EXPE_DEVIS_CSS = r"""
/* ── MyExpé — devis & prospects ── */
.expe-devis-modal-overlay{position:fixed;inset:0;background:color-mix(in srgb,var(--bg) 60%,transparent);z-index:12100;
  display:flex;align-items:center;justify-content:center;padding:16px}
.expe-devis-modal{width:100%;max-width:720px;max-height:min(92vh,900px);overflow:auto;background:var(--card);
  border:1px solid var(--border);border-radius:12px;padding:18px}
.expe-devis-modal--large{max-width:min(1180px,96vw)}
/* Comparatif : les deux colonnes qui portent le sens restent en place quand
   le tableau défile horizontalement. Sans la première, on lit « pas
   d'ouverture détectée » sans savoir de QUI il s'agit ; sans la dernière,
   les actions sortent de l'écran — c'est exactement ce qui arrivait. */
.expe-devis-comp th:first-child,.expe-devis-comp td:first-child{
  position:sticky;left:0;z-index:2;background:var(--card)}
.expe-devis-comp th:last-child,.expe-devis-comp td:last-child{
  position:sticky;right:0;z-index:2;background:var(--card);white-space:nowrap;text-align:right}
.expe-devis-comp th:first-child,.expe-devis-comp th:last-child{z-index:3}
/* Filet d'ombre : signale que le contenu passe DESSOUS la colonne figée,
   sinon la superposition se lit comme un défaut d'alignement. */
.expe-devis-comp td:first-child::after,.expe-devis-comp th:first-child::after{
  content:'';position:absolute;top:0;right:0;bottom:0;width:6px;pointer-events:none;
  background:linear-gradient(to right,color-mix(in srgb,var(--bg) 45%,transparent),transparent)}
.expe-devis-comp td:last-child::before,.expe-devis-comp th:last-child::before{
  content:'';position:absolute;top:0;left:0;bottom:0;width:6px;pointer-events:none;
  background:linear-gradient(to left,color-mix(in srgb,var(--bg) 45%,transparent),transparent)}
/* Le hover de ligne repeint les cellules ordinaires : les cellules figées
   doivent suivre, sinon la ligne survolée apparaît coupée en trois. */
.expe-devis-comp tr:hover td:first-child,.expe-devis-comp tr:hover td:last-child{
  background:color-mix(in srgb,var(--accent-bg) 100%,var(--card))}
.expe-devis-comp td:last-child .btn-ghost{padding:4px 7px}
.expe-devis-comp td:last-child>*{margin-left:3px}
/* Téléphone : le comparatif devient une liste de fiches. En tableau, sept colonnes dans
   360 px coupaient le statut (« Envc ») et cachaient prix et délai sous les colonnes figées. */
@media(max-width:900px){
  .expe-devis-modal{padding:14px 12px}
  .expe-devis-comp-wrap{overflow:visible!important;border:0!important;background:none!important}
  .expe-devis-comp,.expe-devis-comp tbody{display:block;width:100%;min-width:0!important}
  .expe-devis-comp thead{display:none}
  .expe-devis-comp tr{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:8px 12px;padding:12px;margin-bottom:8px;
    background:var(--card);border:1px solid var(--border);border-radius:10px}
  .expe-devis-comp td,.expe-devis-comp td:first-child,.expe-devis-comp td:last-child,
  .expe-devis-comp tr:hover td,.expe-devis-comp tr:hover td:first-child,.expe-devis-comp tr:hover td:last-child{
    display:block;position:static;width:auto;min-width:0;max-width:none;padding:0!important;border:0!important;
    white-space:normal;text-align:left;background:none!important;overflow-wrap:anywhere}
  .expe-devis-comp td:first-child::after,.expe-devis-comp td:last-child::before{content:none}
  .expe-devis-comp td:first-child{font-size:14px}
  .expe-devis-comp td[colspan]{grid-column:1/-1}
  .expe-devis-comp td:nth-child(2){text-align:right;font-size:12px}
  .expe-devis-comp td:nth-child(3),.expe-devis-comp td:nth-child(6),.expe-devis-comp td:nth-child(7){grid-column:1/-1}
  .expe-devis-comp td:empty{display:none}
  .expe-devis-comp td:nth-child(4)::before,.expe-devis-comp td:nth-child(5)::before{display:block;margin-bottom:2px;
    font-size:10px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted)}
  .expe-devis-comp td:nth-child(4)::before{content:'Prix HT'}
  .expe-devis-comp td:nth-child(5)::before{content:'Délai'}
  .expe-devis-comp td:last-child{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding-top:10px!important;
    border-top:1px solid var(--border)!important}
  .expe-devis-comp td:last-child>*{margin-left:0}
  .expe-devis-comp td:last-child .btn-ghost{min-width:40px;min-height:40px;padding:6px 10px;background:var(--bg)}
  /* Fenêtres : hauteur de l'écran réellement visible, et validation toujours à portée
     (vh compte aussi la barre de Safari, qui cachait le bas). */
  .expe-devis-modal,.expe-trp-modal{max-height:calc(100dvh - 32px)}
  .expe-devis-modal>.expe-devis-modal-foot{position:sticky;bottom:-14px;z-index:4;flex-wrap:wrap;background:var(--card);
    margin:14px 0 -14px;padding:10px 0 max(14px,env(safe-area-inset-bottom,0px))}
  .expe-trp-modal>.expe-trp-modal-actions{position:sticky;bottom:-16px;z-index:4;flex-wrap:wrap;background:var(--card);
    margin:14px 0 -16px;padding:10px 0 max(16px,env(safe-area-inset-bottom,0px))}
  /* Envoi : le nom puis l'adresse, l'un sous l'autre. Côte à côte, l'adresse sortait à droite. */
  .expe-devis-envoi-list{overflow-x:hidden}
  .expe-devis-envoi-list .expe-devis-envoi-row{display:grid;grid-template-columns:auto minmax(0,1fr);gap:1px 10px}
  .expe-devis-envoi-list .expe-devis-envoi-row>input{grid-row:span 2}
  .expe-devis-envoi-list .expe-devis-envoi-row>span{grid-column:2;min-width:0;overflow-wrap:anywhere}
  .expe-devis-envoi-row[style*="accent-bg"]{padding-left:10px;padding-right:10px}
  /* Sous-onglets à la ligne : en bande défilante, les derniers n'étaient pas devinables. */
  .expe-subnav{display:grid!important;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:6px;overflow:visible!important}
  .expe-subnav .nav-tab{justify-content:center;min-width:0;white-space:normal;text-align:center}
  /* Calcul de poids : les cinq colonnes tiennent, le poids de la ligne reste visible. */
  .expe-poids-table{table-layout:fixed}
  .expe-poids-table th{white-space:normal;font-size:9.5px!important;letter-spacing:0;padding:4px 2px!important;overflow-wrap:anywhere}
  .expe-poids-table th:first-child{width:20px}
  .expe-poids-table td{padding:3px 2px!important}
  .expe-poids-table input{padding:8px 5px!important;min-width:0}
  .expe-pal-statut{width:100%;background:var(--card);border:1px solid var(--border);border-radius:10px;padding:10px 12px;
    color:var(--text);font-size:14px;font-family:inherit}
}
.expe-devis-modal-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;gap:12px}
.expe-devis-close{padding:6px 8px}
.expe-devis-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:16px}
@media(max-width:520px){.expe-devis-grid{grid-template-columns:1fr}}
.expe-devis-label{display:flex;flex-direction:column;gap:6px;font-size:12px;font-weight:600;text-transform:uppercase;
  letter-spacing:.5px;color:var(--text2)}
.expe-devis-inp{background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:12px 16px;
  color:var(--text);font-size:14px;font-family:inherit;outline:none;width:100%}
.expe-devis-inp:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 12%,transparent)}
.expe-devis-modal-foot{display:flex;justify-content:flex-end;gap:8px;margin-top:16px;padding-top:14px;border-top:1px solid var(--border)}
.expe-devis-page-head{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;margin-bottom:16px}
.expe-devis-filtre{display:flex;gap:6px}
.expe-devis-search{width:100%;max-width:560px;box-sizing:border-box;margin:0 0 14px;padding:10px 14px;border-radius:10px;
  border:1px solid var(--border);background:var(--card);color:var(--text);font-size:13px;transition:border-color .15s}
.expe-devis-search:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-bg)}
/* Fond opaque et non transparent : posés sur le fond pointillé de la page,
   ces boutons se lisaient comme du texte flottant plutôt que comme un
   groupe de bascules. */
.expe-devis-filtre .btn-ghost{background:var(--card)}
.expe-devis-filtre .active-filtre{background:var(--accent-bg);color:var(--accent);border-color:var(--accent)}
.expe-devis-cards{display:flex;flex-direction:column;gap:8px}
.expe-devis-card{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:16px 20px;cursor:pointer;
  transition:border-color .15s}
.expe-devis-card:hover{border-color:var(--accent)}
.expe-devis-pill{font-size:11px;font-weight:700;padding:3px 10px;border-radius:20px;white-space:nowrap}
.expe-devis-pill.accent{background:var(--accent-bg);color:var(--accent)}
.expe-devis-pill.muted{background:color-mix(in srgb,var(--muted) 12%,transparent);color:var(--muted)}
.expe-devis-pill.ok{background:color-mix(in srgb,var(--success) 15%,transparent);color:var(--success)}
.expe-devis-pill.warn{background:color-mix(in srgb,var(--warn) 16%,transparent);color:var(--warn)}
.expe-devis-pill.danger{background:color-mix(in srgb,var(--danger) 16%,transparent);color:var(--danger)}
.expe-devis-revision-hint{margin:12px 0 0;padding:10px 12px;border-radius:10px;font-size:12px;line-height:1.5;
  color:var(--text2);background:color-mix(in srgb,var(--muted) 10%,transparent)}
.expe-devis-revision-hint[data-ton=warn]{background:color-mix(in srgb,var(--warn) 14%,transparent);color:var(--text)}
.expe-devis-revision-hint[data-ton=accent]{background:var(--accent-bg);color:var(--text)}
.expe-devis-revisions{margin:0 0 16px}
.expe-devis-revision{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:6px 0;
  border-bottom:1px solid var(--border);font-size:12px}
.expe-devis-revision-date{color:var(--muted);font-variant-numeric:tabular-nums}
.expe-devis-revision-champs{color:var(--text2);flex:1;min-width:200px}
.expe-devis-filtre--trash.active-filtre{background:color-mix(in srgb,var(--danger) 12%,transparent);
  color:var(--danger);border-color:var(--danger)}
/* Pièces jointes d'une demande */
.expe-devis-pj{background:var(--bg);border:1px solid var(--border);border-radius:10px;
  padding:10px 14px;margin-bottom:14px}
.expe-devis-pj-titre{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;
  color:var(--muted);margin-bottom:6px}
.expe-devis-pj-item{display:flex;align-items:center;gap:8px;padding:3px 0}
.expe-devis-pj-lien{font-size:13px;color:var(--accent);text-decoration:none}
.expe-devis-pj-lien:hover{text-decoration:underline}
.expe-devis-pj-taille{font-size:11px;color:var(--muted)}
.expe-devis-pj-vide{font-size:12px;color:var(--muted);font-style:italic}
.expe-devis-pj-lien{display:inline-flex;align-items:center;gap:6px}
.expe-devis-pill-pj{display:inline-flex;align-items:center;gap:4px}
/* Combobox client — le menu du <datalist> natif ignore le thème MySifa.
   Menu en position:fixed : le modal a overflow:auto, un menu en flux absolu
   s'y ferait couper au bord. */
.expe-combo{position:relative;width:100%}
.expe-combo-menu{position:fixed;z-index:12400;overflow-y:auto;background:var(--card);
  border:1px solid var(--border);border-radius:10px;padding:4px;
  box-shadow:0 12px 32px color-mix(in srgb,var(--bg) 60%,transparent)}
.expe-combo-item{padding:8px 12px;border-radius:7px;font-size:13px;color:var(--text);
  cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.expe-combo-item.on{background:var(--accent-bg);color:var(--accent)}
/* Popover d'édition rapide (date limite) */
.expe-pop{position:fixed;z-index:12400;min-width:250px;background:var(--card);
  border:1px solid var(--border);border-radius:12px;padding:14px;
  box-shadow:0 16px 40px color-mix(in srgb,var(--bg) 65%,transparent)}
.expe-pop-t{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;
  color:var(--muted);margin-bottom:8px}
.expe-pop-foot{display:flex;gap:6px;align-items:center;margin-top:12px}
.expe-pill-edit{cursor:pointer}
.expe-pill-edit:hover{outline:1px solid var(--accent);outline-offset:1px}
.expe-devis-table-wrap{overflow-x:auto;border:1px solid var(--border);border-radius:10px}
.expe-devis-table-wrap table.table-std{margin:0;font-size:13px}
/* Engagement transporteur — chips 11px, un signal par chip */
.expe-eng-wrap{display:flex;flex-direction:column;gap:3px;align-items:flex-start}
.expe-eng-chip{display:inline-block;font-size:11px;font-weight:600;padding:2px 7px;border-radius:6px;
  white-space:nowrap;line-height:1.5}
.expe-eng-on{background:color-mix(in srgb,var(--success) 15%,transparent);color:var(--success)}
.expe-eng-strong{background:color-mix(in srgb,var(--accent) 15%,transparent);color:var(--accent)}
.expe-eng-doubt{background:color-mix(in srgb,var(--warn) 15%,transparent);color:var(--warn)}
.expe-eng-off{background:color-mix(in srgb,var(--muted) 12%,transparent);color:var(--muted)}
.expe-eng-when{font-size:10px;color:var(--muted)}
/* Timeline d'engagement */
.expe-tl{display:flex;flex-direction:column}
.expe-tl-row{display:flex;gap:10px;padding:9px 0;border-bottom:1px solid var(--border)}
.expe-tl-row:last-child{border-bottom:none}
.expe-tl-dot{width:8px;height:8px;border-radius:50%;background:var(--accent);margin-top:5px;flex-shrink:0}
.expe-tl-main{flex:1;min-width:0}
.expe-tl-doubt .expe-tl-dot{background:var(--muted)}
.expe-tl-doubt .expe-tl-lib{color:var(--muted)}
.expe-tl-lib{font-size:13px;font-weight:600;color:var(--text)}
.expe-tl-meta{font-size:11px;color:var(--muted);margin-top:2px}
.expe-tl-motif{font-size:11px;color:var(--warn);margin-top:3px}
.expe-tl-motif-ok{color:var(--muted)}
/* Bouton posé DANS la modale (fond --card) : son repos prend --bg pour
   contraster, et le hover repasse sur --card. Un fond transparent le rendrait
   invisible tant que le curseur n'est pas dessus. */
.expe-tl-btn{margin-top:6px;font-size:11px;font-weight:600;padding:4px 10px;border-radius:8px;
  background:var(--bg);border:1px solid var(--border);color:var(--text2);cursor:pointer;
  transition:background .15s,border-color .15s,color .15s}
.expe-tl-btn:hover{background:var(--card);border-color:var(--accent);color:var(--accent)}
.expe-tl-btn:disabled{opacity:.5;cursor:wait}
/* Fil des etapes du wizard de creation. Etat courant en accent, etapes
   franchies en succes et cliquables pour revenir corriger. */
.expe-wiz-steps{display:flex;align-items:center;gap:6px;margin:0 0 18px}
.expe-wiz-step{display:flex;align-items:center;gap:7px;font-size:12px;font-weight:600;
  color:var(--muted);padding:6px 12px;border-radius:9px;border:1px solid var(--border);
  background:var(--bg);white-space:nowrap}
.expe-wiz-step .expe-wiz-num{display:inline-flex;align-items:center;justify-content:center;
  width:19px;height:19px;border-radius:50%;background:var(--border);color:var(--text2);
  font-size:11px;font-weight:700}
.expe-wiz-step.actif{color:var(--accent);border-color:var(--accent);background:var(--accent-bg)}
.expe-wiz-step.actif .expe-wiz-num{background:var(--accent);color:var(--bg)}
.expe-wiz-step.fait{color:var(--text2)}
.expe-wiz-step.fait .expe-wiz-num{background:var(--success);color:var(--bg)}
.expe-wiz-step.fait:hover{border-color:var(--accent);color:var(--accent)}
.expe-wiz-sep{flex:1;height:1px;background:var(--border);min-width:10px}
.expe-wiz .expe-devis-envoi-list{max-height:46vh}
@media(max-width:640px){
  .expe-wiz-steps{gap:4px}
  .expe-wiz-step{padding:5px 8px;font-size:11px}
  .expe-wiz-step span:not(.expe-wiz-num){display:none}
  .expe-wiz-step.actif span:not(.expe-wiz-num){display:inline}
}
.expe-tl-note{margin-top:14px;padding-top:12px;border-top:1px solid var(--border);font-size:11px;
  color:var(--muted);line-height:1.6}
.expe-prospects-table-wrap{overflow-x:auto;border:1px solid var(--border);border-radius:12px;background:var(--card)}
.expe-prospects-table-wrap table.expe-prospects-table{margin:0;font-size:13px}
.expe-prospects-table-wrap .expe-prospects-table th{
  background:color-mix(in srgb,var(--bg) 50%,var(--card));
  border-bottom:1px solid var(--border);
  padding:10px 14px;
}
.expe-prospects-table-wrap .expe-prospects-table td{
  padding:10px 14px;
  border-bottom:1px solid color-mix(in srgb,var(--border) 65%,transparent);
  vertical-align:middle;
  color:var(--text);
}
.expe-prospects-table tbody tr:nth-child(even) td{
  background:color-mix(in srgb,var(--muted) 7%,transparent);
}
.expe-prospects-table tbody tr:hover td{
  background:color-mix(in srgb,var(--accent) 11%,transparent);
}
.expe-prospects-table tbody tr.expe-prospect-ecarte td{
  color:var(--text2);
  background:color-mix(in srgb,var(--muted) 5%,transparent);
}
.expe-prospects-table tbody tr.expe-prospect-ecarte:nth-child(even) td{
  background:color-mix(in srgb,var(--muted) 10%,transparent);
}
.expe-prospects-table tbody tr:last-child td{border-bottom:none}
body.light .expe-prospects-table tbody tr:nth-child(even) td{
  background:color-mix(in srgb,var(--border) 40%,var(--card));
}
body.light .expe-prospects-table tbody tr:hover td{
  background:color-mix(in srgb,var(--accent) 9%,var(--card));
}
.expe-devis-envoi-list{max-height:320px;overflow-y:auto;margin-bottom:12px}
.expe-devis-envoi-row{display:flex;align-items:center;gap:10px;padding:8px 0;border-bottom:1px solid var(--border);cursor:pointer;font-size:13px}
.expe-devis-envoi-sep{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);margin:12px 0 4px}
"""

EXPE_CARTE_FRANCE_CSS = r"""
/* ── MyExpé — carte France délais (widget dock, style calculette) ── */
.expe-carte-fab-icon{width:22px;height:22px;flex-shrink:0;background-color:var(--bg);
  mask:url(/static/expe_france_fab_icon.png) center/contain no-repeat;
  -webkit-mask:url(/static/expe_france_fab_icon.png) center/contain no-repeat}
.expe-carte-panel{width:min(920px,calc(100vw - 48px));max-height:min(720px,calc(100dvh - 100px))}
.expe-carte-panel-body{flex:1;min-height:0;overflow:auto;display:flex;flex-direction:column;gap:12px;padding:12px 14px 14px}
.expe-carte-toolbar-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap;flex-shrink:0}
.expe-carte-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap;flex-shrink:0}
.expe-carte-search{flex:1;min-width:200px;max-width:360px;padding:12px 16px;background:var(--bg);border:1px solid var(--border);
  border-radius:10px;color:var(--text);font-size:14px;font-family:inherit;outline:none}
.expe-carte-search:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 12%,transparent)}
.expe-carte-body{flex:1;overflow:auto;padding:14px 18px 18px;display:grid;grid-template-columns:1fr minmax(200px,260px);gap:18px;align-items:start}
@media(max-width:900px){.expe-carte-body{grid-template-columns:1fr}}
.expe-carte-map-col{min-width:0}
.expe-carte-svg-wrap{width:100%;min-height:400px;max-height:700px;overflow:hidden;display:flex;align-items:center;justify-content:center;
  background:var(--bg);border:1px solid var(--border);border-radius:12px;padding:8px}
.expe-carte-svg{width:100%;height:auto;max-height:680px;display:block}
.expe-carte-svg path,.expe-carte-svg rect[id]{cursor:pointer;stroke:var(--border);stroke-width:1.2;transition:fill .15s,stroke .15s,filter .15s}
.expe-carte-svg path:hover,.expe-carte-svg rect[id]:hover{filter:brightness(1.08)}
.expe-carte-dept--highlight{stroke:var(--accent)!important;stroke-width:2.5!important;filter:drop-shadow(0 0 6px color-mix(in srgb,var(--accent) 45%,transparent))}
.expe-carte-dept--selected{stroke:var(--text)!important;stroke-width:2!important}
.expe-carte-legend{display:flex;flex-direction:column;gap:10px;font-size:12px;color:var(--text2)}
.expe-carte-legend-title{font-size:11px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.5px}
.expe-carte-legend-item{display:flex;align-items:center;gap:10px}
.expe-carte-swatch{width:14px;height:14px;border-radius:4px;flex-shrink:0;border:1px solid var(--border)}
.expe-carte-hint{font-size:11px;color:var(--muted);line-height:1.5;margin-top:4px}
.expe-carte-toolbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.expe-carte-edit-bar{margin-top:12px;padding:12px;background:var(--bg);border:1px solid var(--border);border-radius:10px;display:none;gap:10px;flex-wrap:wrap;align-items:flex-end}
.expe-carte-edit-bar.open{display:flex}
.expe-carte-edit-bar label{font-size:10px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.4px;display:block;margin-bottom:4px}
.expe-carte-edit-bar input,.expe-carte-edit-bar select{padding:10px 12px;background:var(--card);border:1px solid var(--border);border-radius:10px;color:var(--text);font-size:13px;font-family:inherit}
.expe-carte-tooltip{position:fixed;z-index:13000;pointer-events:none;padding:8px 12px;background:var(--card);border:1px solid var(--border);
  border-radius:10px;font-size:12px;color:var(--text);box-shadow:0 8px 24px color-mix(in srgb,var(--bg) 50%,transparent);max-width:280px;line-height:1.45}
.expe-carte-msg{font-size:12px;color:var(--warn);min-height:18px;margin-top:6px}
@media(max-width:900px){
  .expe-carte-panel{width:auto;max-height:none}
  .expe-carte-svg-wrap{min-height:280px;max-height:420px}
}
"""

EXPE_CARTE_FRANCE_JS = (
    r"""
// ── MyExpé — carte France (état C) ───────────────────────────────
const DELAIS_FRANCE_DEFAULT = """
    + DELAIS_FRANCE_JSON
    + r""";
const EXPE_FRANCE_SVG_MARKUP = """
    + json.dumps(EXPE_FRANCE_SVG_MARKUP)
    + r""";
// Carte des régions — écran Référentiel › Zone géographique. Elle vit ici, à
// côté de celle des départements, parce que les deux sont injectées dans le
// même bundle et doivent rester lisibles au même endroit.
const EXPE_FRANCE_REGIONS_SVG_MARKUP = """
    + json.dumps(EXPE_FRANCE_REGIONS_SVG_MARKUP)
    + r""";
const EXPE_ZONE_COLORS = {
  france: 'var(--accent)',
  france_hors_paris: 'var(--warn)',
  affretement: '#a78bfa',
  messagerie: 'var(--success)'
};
const EXPE_ZONE_LABELS = {
  france: 'France',
  france_hors_paris: 'France hors Paris',
  affretement: 'Affrètement',
  messagerie: 'Messagerie / Ramasse'
};

const C = {
  panelOpen: false,
  search: '',
  editMode: false,
  editDept: null,
  highlighted: null,
  selected: null,
  msg: ''
};

let DELAIS_FRANCE = {};

function expeCanEditDelais(){
  return expeCanWrite()&&((S.user&&S.user.role)==='superadmin'||(S.user&&S.user.role)==='direction');
}

async function expeLoadDelaisFromAPI(typeEnvoi){
  typeEnvoi=typeEnvoi||'default';
  try{
    const data=await api('/api/expe/delais?type_envoi='+encodeURIComponent(typeEnvoi));
    DELAIS_FRANCE=Object.assign({},JSON.parse(JSON.stringify(DELAIS_FRANCE_DEFAULT)),data||{});
  }catch(e){
    console.warn('[expe] Impossible de charger les délais depuis l\'API, utilisation des défauts.',e);
    DELAIS_FRANCE=JSON.parse(JSON.stringify(DELAIS_FRANCE_DEFAULT));
  }
}

async function expeResetDelais(){
  if(!confirm('Réinitialiser tous les délais aux valeurs par défaut ? Cette action s\'applique à tous les utilisateurs.'))return;
  try{
    await api('/api/expe/delais/reset',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({type_envoi:'default'})});
    await expeLoadDelaisFromAPI();
    applyDelaisToMap();
    showToast('Délais réinitialisés.','success');
    refreshExpeCartePanel();
  }catch(e){
    showToast(e.message||'Erreur lors de la réinitialisation','danger');
  }
}

function getDeptData(num){
  const k=String(num||'').trim();
  return DELAIS_FRANCE[k]||null;
}

function expeNorm(s){
  try{return (s||'').toLowerCase().normalize('NFD').replace(/\p{M}/gu,'').trim();}
  catch(e){return (s||'').toLowerCase().trim();}
}

function expeZoneFill(zone){
  return EXPE_ZONE_COLORS[zone]||EXPE_ZONE_COLORS.france;
}

function applyDelaisToMap(){
  const host=document.getElementById('expe-carte-svg-host');
  if(!host)return;
  host.querySelectorAll('path[id], rect[id][data-dept]').forEach(el=>{
    const id=el.getAttribute('data-dept')||el.id;
    const d=getDeptData(id);
    if(!d)return;
    el.setAttribute('fill',expeZoneFill(d.zone));
    el.setAttribute('stroke','var(--border)');
    el.setAttribute('stroke-width','1.2');
  });
}

function showTooltipDept(numDept,x,y){
  let tip=document.getElementById('expe-carte-tooltip');
  if(!tip){
    tip=document.createElement('div');
    tip.id='expe-carte-tooltip';
    tip.className='expe-carte-tooltip';
    document.body.appendChild(tip);
  }
  const d=getDeptData(numDept);
  if(!d){tip.style.display='none';return;}
  tip.innerHTML=escHtml(numDept)+' — '+escHtml(d.label)+'<br><span style="color:var(--text2)">Délai : </span><strong>'+escHtml(d.delai)+'</strong>';
  tip.style.display='block';
  const pad=14;
  let left=(x||0)+pad;
  let top=(y||0)+pad;
  const rect=tip.getBoundingClientRect();
  if(left+rect.width>window.innerWidth-8)left=window.innerWidth-rect.width-8;
  if(top+rect.height>window.innerHeight-8)top=(y||0)-rect.height-pad;
  tip.style.left=left+'px';
  tip.style.top=top+'px';
}

function hideTooltipDept(){
  const tip=document.getElementById('expe-carte-tooltip');
  if(tip)tip.style.display='none';
}

function highlightDept(numDept){
  const host=document.getElementById('expe-carte-svg-host');
  if(!host)return;
  C.highlighted=numDept;
  host.querySelectorAll('.expe-carte-dept--highlight').forEach(el=>el.classList.remove('expe-carte-dept--highlight'));
  const id=String(numDept);
  let el=host.querySelector('[id="'+id+'"]');
  if(!el)el=host.querySelector('[data-dept="'+id+'"]');
  if(el){
    el.classList.add('expe-carte-dept--highlight');
    try{el.scrollIntoView({block:'nearest',inline:'nearest',behavior:'smooth'});}catch(e){}
    const r=el.getBoundingClientRect();
    showTooltipDept(id,r.left+r.width/2,r.top);
  }
}

function setExpeCarteOpen(open){
  C.panelOpen=!!open;
  const panel=document.getElementById('expe-carte-panel');
  const fab=document.getElementById('expe-carte-fab');
  if(panel)panel.style.display=open?'flex':'none';
  if(fab)fab.classList.toggle('expe-carte-fab-active',open);
  if(open){
    refreshExpeCartePanel();
    queueMicrotask(()=>void initCarteExpe());
  }else{
    C.editMode=false;
    hideTooltipDept();
  }
  if(window.MySifaDock&&typeof window.MySifaDock.layout==='function')window.MySifaDock.layout();
}
window.setExpeCarteOpen=setExpeCarteOpen;

function bindMapEvents(host){
  const onEnter=(el,e)=>{
    const id=el.getAttribute('data-dept')||el.id;
    showTooltipDept(id,e.clientX,e.clientY);
  };
  const onMove=(el,e)=>{
    const id=el.getAttribute('data-dept')||el.id;
    showTooltipDept(id,e.clientX,e.clientY);
  };
  host.querySelectorAll('path[id], rect[id][data-dept]').forEach(el=>{
    el.addEventListener('mouseenter',e=>onEnter(el,e));
    el.addEventListener('mousemove',e=>onMove(el,e));
    el.addEventListener('mouseleave',()=>{if(C.highlighted!==(el.getAttribute('data-dept')||el.id))hideTooltipDept();});
    el.addEventListener('click',e=>{
      e.stopPropagation();
      const id=el.getAttribute('data-dept')||el.id;
      C.selected=id;
      if(C.editMode&&expeCanEditDelais()){
        C.editDept=id;
        highlightDept(id);
        refreshExpeCartePanel();
        queueMicrotask(()=>initCarteExpe());
        return;
      }
      highlightDept(id);
    });
  });
}

async function initCarteExpe(){
  const host=document.getElementById('expe-carte-svg-host');
  if(!host||!C.panelOpen)return;
  if(!host.querySelector('svg.expe-carte-svg')){
    host.innerHTML=EXPE_FRANCE_SVG_MARKUP;
    bindMapEvents(host);
  }
  await expeLoadDelaisFromAPI();
  applyDelaisToMap();
  if(C.highlighted)highlightDept(C.highlighted);
}

async function searchDept(query){
  const q=(query||'').trim();
  C.msg='';
  if(!q){C.highlighted=null;hideTooltipDept();applyDelaisToMap();refreshExpeCartePanel();return;}
  const norm=expeNorm(q);
  const qu=q.toUpperCase();
  if(DELAIS_FRANCE[qu]){C.msg='';highlightDept(qu);refreshExpeCartePanel();return;}
  if(DELAIS_FRANCE[q]){C.msg='';highlightDept(q);refreshExpeCartePanel();return;}
  const key=Object.keys(DELAIS_FRANCE).find(k=>k.toUpperCase()===qu);
  if(key){C.msg='';highlightDept(key);refreshExpeCartePanel();return;}
  for(const [k,v] of Object.entries(DELAIS_FRANCE)){
    if(expeNorm(v.label).includes(norm)||expeNorm(k)===norm){
      C.msg='';
      highlightDept(k);
      refreshExpeCartePanel();
      return;
    }
  }
  try{
    const url='https://geo.api.gouv.fr/communes?nom='+encodeURIComponent(q)+'&fields=departement&limit=5';
    const res=await fetch(url);
    if(!res.ok)throw new Error('API indisponible');
    const data=await res.json();
    if(Array.isArray(data)&&data.length){
      const dep=(data[0].departement&&data[0].departement.code)||(data[0].codeDepartement)||'';
      if(dep&&DELAIS_FRANCE[dep]){highlightDept(dep);return;}
    }
  }catch(e){}
  C.msg='Département introuvable — vérifier le numéro ou le nom';
  showToast(C.msg,'danger');
  refreshExpeCartePanel();
}

async function saveEditDelais(){
  if(!C.editDept||!expeCanEditDelais())return;
  const delInp=document.getElementById('expe-carte-edit-delai');
  const zoneSel=document.getElementById('expe-carte-edit-zone');
  const delai=(delInp&&delInp.value||'').trim();
  const zone=zoneSel&&zoneSel.value;
  if(!delai){showToast('Délai obligatoire','danger');return;}
  if(!DELAIS_FRANCE[C.editDept]){
    DELAIS_FRANCE[C.editDept]={label:C.editDept,zone:'france',delai:'J+2'};
  }
  DELAIS_FRANCE[C.editDept].delai=delai;
  DELAIS_FRANCE[C.editDept].zone=zone||DELAIS_FRANCE[C.editDept].zone;
  applyDelaisToMap();
  highlightDept(C.editDept);
  try{
    await api('/api/expe/delais',{
      method:'PUT',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        overrides:{[C.editDept]:{delai:delai,zone:DELAIS_FRANCE[C.editDept].zone}},
        type_envoi:'default'
      })
    });
    showToast('Délai enregistré.','success');
  }catch(e){
    showToast(e.message||'Erreur — délai non sauvegardé','danger');
    await expeLoadDelaisFromAPI();
    applyDelaisToMap();
    if(C.highlighted)highlightDept(C.highlighted);
  }
}

function renderExpeCarteLegend(){
  const zones=['france','france_hors_paris','affretement','messagerie'];
  const samples={};
  zones.forEach(z=>{
    const found=Object.values(DELAIS_FRANCE).find(d=>d.zone===z);
    samples[z]=found?found.delai:'J+2';
  });
  return h('div',{className:'expe-carte-legend'},
    h('div',{className:'expe-carte-legend-title'},'Légende'),
    ...zones.map(z=>h('div',{className:'expe-carte-legend-item'},
      h('span',{className:'expe-carte-swatch',style:{background:expeZoneFill(z)}}),
      h('span',null,EXPE_ZONE_LABELS[z]+' — '+samples[z])
    )),
    h('div',{className:'expe-carte-hint'},'Départs depuis Roubaix (59 — Nord). Survolez un département pour voir les délais.')
  );
}

function refreshExpeCartePanel(){
  const body=document.getElementById('expe-carte-panel-body');
  if(!body||!C.panelOpen)return;
  const ae=document.activeElement;
  const focusId=ae&&ae.id;
  const caretStart=ae&&ae.selectionStart;
  const caretEnd=ae&&ae.selectionEnd;
  const hadSvg=!!document.getElementById('expe-carte-svg-host')?.querySelector('svg.expe-carte-svg');
  const canEdit=expeCanEditDelais();
  const search=h('input',{
    id:'expe-carte-search',
    type:'search',
    className:'expe-carte-search',
    placeholder:'Département (59) ou ville (Lille, Nord…)',
    value:C.search||'',
    onInput:e=>{C.search=e.target.value;},
    onKeydown:e=>{if(e.key==='Enter'){e.preventDefault();void searchDept(C.search);}if(e.key==='Escape'){e.preventDefault();C.search='';C.msg='';C.highlighted=null;hideTooltipDept();applyDelaisToMap();refreshExpeCartePanel();}}
  });
  const toolbar=h('div',{className:'expe-carte-toolbar'},
    h('button',{type:'button',className:'btn btn-ghost',onClick:()=>void searchDept(C.search)},iconEl('search',14),' Rechercher'),
    canEdit?h('button',{type:'button',className:'btn btn-ghost'+(C.editMode?' is-active':''),style:C.editMode?{borderColor:'var(--accent)',color:'var(--accent)'}:null,
      onClick:()=>{C.editMode=!C.editMode;C.editDept=null;refreshExpeCartePanel();queueMicrotask(()=>initCarteExpe());}},iconEl('edit',14),' Modifier les délais'):null,
    canEdit?h('button',{type:'button',className:'btn btn-ghost',onClick:()=>void expeResetDelais()},'Réinitialiser'):null
  );
  const mapHost=h('div',{id:'expe-carte-svg-host',className:'expe-carte-svg-wrap'});
  const msgEl=h('div',{className:'expe-carte-msg'},C.msg||'');
  const editBar=h('div',{className:'expe-carte-edit-bar'+(C.editDept&&C.editMode?' open':'')});
  if(C.editDept&&C.editMode){
    const d=getDeptData(C.editDept)||{label:C.editDept,delai:'J+2',zone:'france'};
    const delInp=h('input',{id:'expe-carte-edit-delai',type:'text',value:d.delai});
    const zoneSel=h('select',{id:'expe-carte-edit-zone'},
      ...Object.keys(EXPE_ZONE_LABELS).map(z=>h('option',{value:z,selected:d.zone===z},EXPE_ZONE_LABELS[z]))
    );
    editBar.appendChild(h('div',null,h('label',null,'Département'),h('div',{style:{fontSize:'13px',fontWeight:'700',color:'var(--text)'}},escHtml(C.editDept)+' — '+escHtml(d.label))));
    editBar.appendChild(h('div',null,h('label',null,'Délai'),delInp));
    editBar.appendChild(h('div',null,h('label',null,'Zone'),zoneSel));
    editBar.appendChild(h('button',{type:'button',className:'btn btn-accent',style:{alignSelf:'flex-end'},onClick:()=>void saveEditDelais()},'Enregistrer'));
  }
  const inner=h('div',null,
    h('div',{className:'expe-carte-toolbar-row'},search,toolbar),
    h('div',{className:'expe-carte-body'},
      h('div',{className:'expe-carte-map-col'},mapHost,msgEl,editBar),
      renderExpeCarteLegend()
    )
  );
  body.replaceChildren(inner);
  if(focusId){
    const el=document.getElementById(focusId);
    if(el){
      el.focus();
      if(caretStart!=null){try{el.setSelectionRange(caretStart,caretEnd);}catch(e){}}
    }
  }
  if(!hadSvg)queueMicrotask(()=>void initCarteExpe());
  else{void expeLoadDelaisFromAPI().then(()=>{applyDelaisToMap();if(C.highlighted)highlightDept(C.highlighted);});}
}
"""
)


EXPE_MAIN_CSS = r"""
/* ── MyExpé ─────────────────────────────────────────────────────── */
.expe-fields{display:grid;grid-template-columns:repeat(4,minmax(150px,1fr));gap:12px}
@media(max-width:1100px){.expe-fields{grid-template-columns:repeat(2,minmax(150px,1fr))}}
@media(max-width:520px){.expe-fields{grid-template-columns:1fr}}
.expe-field label{display:block;font-size:10px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.6px;margin-bottom:6px}
.expe-field input,.expe-field select{width:100%;padding:10px 14px;background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--text);font-size:14px;font-family:inherit;outline:none}
.expe-field input:focus,.expe-field select:focus{border-color:var(--accent)}
/* Rattachement production — occupe toute la largeur : c'est la première
   décision du formulaire, pas un champ parmi douze. */
.expe-field--wide{grid-column:1/-1}
/* Colisage multi-types : nombre + bouton de retrait sur une ligne. */
.expe-pal-nb-row{display:flex;gap:6px;align-items:center}
.expe-pal-nb-row input{flex:1;min-width:0}
.expe-pal-del{flex:0 0 auto;width:34px;height:38px;border-radius:8px;border:1px solid var(--border);
  background:var(--bg);color:var(--muted);font-size:18px;line-height:1;cursor:pointer}
.expe-pal-del:hover{color:var(--danger);border-color:var(--danger)}
.expe-pal-add{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.expe-pal-total{font-size:12px;font-weight:600;color:var(--muted)}
.expe-field--wide select,.expe-field--wide .expe-field-note{max-width:440px;margin-top:6px}
/* Cases à cocher — `.expe-field label` est un intitulé de champ (bloc, majuscules,
   10px) et `.expe-field input` fait 100 % de large : appliqués tels quels à une
   case, ils produisaient une case étirée et un libellé en capitales rejeté à
   droite. Les deux règles ci-dessous rendent la case et son libellé à leur
   nature — la case Palette Europe en souffrait déjà. */
.expe-field input[type=checkbox]{width:16px;height:16px;flex:0 0 16px;padding:0;margin:0;
  accent-color:var(--accent);cursor:pointer}
.expe-check{display:flex;align-items:flex-start;gap:10px;padding:6px 0}
.expe-check label{display:inline;margin:0;font-size:13px;font-weight:500;color:var(--text);
  text-transform:none;letter-spacing:0;line-height:1.4;cursor:pointer}
.expe-check label small{display:block;font-size:11.5px;font-weight:400;color:var(--muted);
  text-transform:none;letter-spacing:0;margin-top:2px}
.expe-field-note{font-size:12px;color:var(--muted);line-height:1.4}
.expe-rattach-ok{display:inline-flex;align-items:center;gap:8px;padding:8px 12px;border-radius:8px;
  background:var(--accent-bg,rgba(58,123,213,.1));color:var(--accent);font-size:12.5px;font-weight:600}
.expe-rattach-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:2px 0 4px}
.expe-rattach-sep{font-size:12px;color:var(--muted)}
/* Badge FSC — même langage visuel que `.fab-fsc-badge` de MyProd : un dossier
   certifié doit se reconnaître à l'identique d'un écran à l'autre. */
.expe-fsc-badge{display:inline-flex;align-items:center;gap:4px;flex-shrink:0;
  padding:2px 8px;border-radius:5px;font-size:10px;font-weight:800;letter-spacing:.5px;
  background:rgba(52,211,153,.14);color:var(--success,#34d399);
  border:1px solid rgba(52,211,153,.45)}
.expe-fsc-badge--mixte{background:rgba(251,146,60,.14);color:#fb923c;border-color:rgba(251,146,60,.45)}

/* Sections du formulaire — même langage que la fiche dossier du planning :
   un titre à barre bleue, deux colonnes, pas de cadre. Douze champs à plat
   ne se lisent pas ; les mêmes douze rangés par question le font. */
.expe-form-sections{display:grid;grid-template-columns:1fr 1fr;gap:0 24px}
@media(max-width:820px){.expe-form-sections{grid-template-columns:1fr}}
.expe-sec{padding:16px 0 0;min-width:0}
.expe-sec--wide{grid-column:1/-1;padding-top:0}
.expe-sec-title{font-size:14.5px;font-weight:700;color:var(--text);margin-bottom:12px;
  padding-left:11px;border-left:3px solid var(--accent);line-height:1.3}
.expe-sec .expe-fields{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.expe-sec--wide .expe-fields{grid-template-columns:1fr}
@media(max-width:520px){.expe-sec .expe-fields{grid-template-columns:1fr}}

/* Dossiers rattachés : une puce par dossier, retirable. */
.expe-dossier-chips{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:8px}
.expe-dossier-chip{display:inline-flex;align-items:center;gap:8px;padding:6px 8px 6px 12px;
  border-radius:8px;background:var(--accent-bg,rgba(58,123,213,.1));color:var(--accent);
  font-size:12.5px;font-weight:600}
.expe-dossier-chip button{background:none;border:none;color:inherit;cursor:pointer;
  font-size:15px;line-height:1;padding:0 2px;opacity:.65}
.expe-dossier-chip button:hover{opacity:1}

/* Ligne dépliable du tableau des départs. */
.expe-departs-table tbody tr.expe-row-main{cursor:pointer}
.expe-row-chevron{display:inline-block;width:12px;color:var(--muted);transition:transform .15s ease;
  font-size:10px}
.expe-row-chevron.is-open{transform:rotate(90deg)}
.expe-row-detail-cell{background:var(--bg);padding:0!important}
.expe-row-detail{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));
  gap:12px 22px;padding:12px 16px 14px 30px}
.expe-row-detail dt{font-size:10px;font-weight:700;color:var(--muted);text-transform:uppercase;
  letter-spacing:.5px;margin-bottom:3px}
.expe-row-detail dd{margin:0;font-size:13px;color:var(--text)}
.expe-dep-docs{padding:4px 16px 14px 30px;display:flex;flex-direction:column;gap:6px}
.expe-row-detail-cell .expe-dep-doc{max-width:720px}
.expe-dep-docs-titre{font-size:10px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.5px}
.expe-dep-docs-actions{display:flex;flex-wrap:wrap;gap:6px}
.expe-dep-docs-ajout{display:inline-flex;align-items:center;gap:7px;padding:9px 16px;border-radius:10px;
  border:1px solid var(--accent);background:var(--card);color:var(--accent);font-family:inherit;font-size:13px;
  font-weight:700;cursor:pointer;white-space:nowrap;transition:background .15s}
.expe-dep-docs-ajout:hover{background:var(--accent-bg)}
.expe-dep-docs--modal{padding:0}
.expe-sec--docs{padding-top:16px}
.expe-dep-doc-attente{color:var(--text2);font-style:italic}
/* Cellule N° BL : numéro, badge RVGI et état du fichier sur UNE ligne. Le
   numéro se coupe (« … », complet au survol de la cellule) plutôt que de
   pousser les badges à la ligne et de doubler la hauteur de la rangée. */
.expe-bl-cell{display:flex;align-items:center;gap:6px;flex-wrap:nowrap;min-width:0;white-space:nowrap}
.expe-bl-num{min-width:0;overflow:hidden;text-overflow:ellipsis}
.expe-bl-cell>.expe-bl-arc,.expe-bl-cell>.expe-bl-etat{flex-shrink:0;margin-left:0}
.expe-bl-etat{display:inline-flex;align-items:center;gap:3px;padding:2px 8px;border-radius:999px;
  border:1px dashed var(--border);background:var(--card);color:var(--muted);font-family:'Segoe UI',system-ui,sans-serif;
  font-size:11px;font-weight:700;cursor:pointer;vertical-align:middle;white-space:nowrap;transition:background .15s}
.expe-bl-etat:hover{border-style:solid;border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}
.expe-bl-etat.a-bl{border:1px solid var(--success);background:var(--success);color:white}
button.expe-bl-etat.a-bl:hover{filter:brightness(1.06);background:var(--success);color:white}
span.expe-bl-etat{cursor:default}
.expe-dep-docs-vide{font-size:12px;color:var(--muted)}
.expe-dep-doc{display:flex;align-items:center;gap:10px;font-size:13px;min-height:40px;padding:5px 6px 5px 10px;
  border:1px solid var(--border);border-radius:10px;background:var(--card)}
.expe-dep-doc-type{flex-shrink:0;padding:2px 9px;border-radius:999px;font-size:11px;font-weight:700;
  background:var(--accent-bg);color:var(--accent);white-space:nowrap}
.expe-dep-doc-type--bl{background:color-mix(in srgb,var(--success) 16%,transparent);color:var(--success)}
.expe-dep-doc-nom{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.expe-dep-doc a{color:var(--accent);text-decoration:none}
.expe-dep-doc a:hover{text-decoration:underline}
.expe-dep-doc-meta{flex-shrink:0;color:var(--muted);font-size:12px;white-space:nowrap;max-width:40%;
  overflow:hidden;text-overflow:ellipsis}
.expe-dep-doc-retirer{display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;
  border-radius:7px;border:1px solid var(--border);background:var(--card);color:var(--danger);cursor:pointer}
.expe-dep-doc-retirer:hover{background:var(--bg)}
.expe-dep-doc-btn{flex-shrink:0;display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;
  border-radius:7px;border:1px solid var(--border);background:var(--card);color:var(--text2)}
.expe-dep-doc-btn:hover{border-color:var(--accent);color:var(--accent)}
.expe-dep-doc-retirer{flex-shrink:0}
.expe-help{font-size:10px;color:var(--muted);margin-top:4px}
.expe-departs-table tbody tr:nth-child(even) td{background:rgba(148,163,184,.06)}
.expe-departs-table tbody tr:hover td{background:color-mix(in srgb,var(--accent,#22d3ee) 6%,transparent)}
.expe-dep-actions-td{max-width:none!important;overflow:visible;text-overflow:clip;white-space:normal;vertical-align:middle}

/* Tableau départs (suivi + historique) : largeur forcée à 100% du conteneur via
   table-layout:fixed + colgroup en %. Les cellules trop longues sont tronquées
   (ellipsis) avec tooltip natif (title), sauf colonnes texte principales qui
   peuvent s'enrouler sur 2 lignes. Objectif : plus jamais de scroll horizontal. */
.expe-departs-tbl-wrap{overflow-x:auto;overflow-y:visible}
.expe-departs-tbl-wrap>table{width:100%;table-layout:fixed}
.expe-departs-table,.expe-hist-table{width:100%;font-size:12px;table-layout:fixed}
.expe-departs-table th,.expe-departs-table td,
.expe-hist-table th,.expe-hist-table td{padding:8px 6px;overflow:hidden;
  text-overflow:ellipsis;white-space:nowrap;vertical-align:middle}
.expe-departs-table th,.expe-hist-table th{padding:10px 6px;font-size:10px;letter-spacing:.3px}
/* Colonnes texte principales : autorise wrap sur 2 lignes plutôt que d'ellipser.
   Depuis le passage à 9 colonnes + ligne dépliable, seuls le client et le n° de
   BL peuvent encore déborder — le reste est dans le dépliant, où rien n'est
   tronqué. */
.expe-departs-table td:nth-child(4),   /* Client (suivi) */
.expe-departs-table td:nth-child(6),   /* N° BL (suivi) */
.expe-departs-table td:nth-child(7),   /* Palettes + type (suivi) */
.expe-hist-table td:nth-child(4),      /* Client (histo) */
.expe-hist-table td:nth-child(5),      /* N° BL (histo) */
.expe-hist-table td:nth-child(7)       /* Palettes + type (histo) */
{white-space:normal;word-break:break-word;overflow-wrap:anywhere;overflow:hidden}
/* La ligne de détail ne doit jamais hériter du tronquage du tableau. */
.expe-departs-table td.expe-row-detail-cell,
.expe-hist-table td.expe-row-detail-cell{white-space:normal;overflow:visible;
  text-overflow:clip;max-width:none}
/* Colonne actions : jamais tronquée (les boutons doivent rester cliquables) */
.expe-departs-table td.expe-dep-actions-td,
.expe-hist-table td.expe-dep-actions-td{overflow:visible;white-space:normal;padding:6px 6px}
/* Compact sur écrans étroits */
@media(max-width:1400px){
  .expe-departs-table,.expe-hist-table{font-size:11.5px}
  .expe-departs-table th,.expe-departs-table td,
  .expe-hist-table th,.expe-hist-table td{padding:6px 4px}
  .expe-departs-table th,.expe-hist-table th{padding:8px 4px;font-size:9.5px}
}
/* Boutons d'action compactés (colonne actions = 12% du tableau seulement) */
.expe-departs-table .expe-dep-valider-btn,
.expe-departs-table .expe-dep-invalider-btn,
.expe-hist-table .expe-dep-valider-btn,
.expe-hist-table .expe-dep-invalider-btn{padding:7px 14px;font-size:11.5px}
.expe-departs-table .expe-dep-actions-cell,
.expe-hist-table .expe-dep-actions-cell{gap:16px}
.expe-day-sep-row td.expe-day-sep-cell {
  padding: 28px 14px 12px !important;
  background: var(--bg) !important;
  border-top: 2px solid var(--border);
}
.expe-departs-table tbody tr.expe-day-sep-row:hover td{background:var(--bg)!important}
.expe-day-sep-label {
  font-size: 12px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.6px;
  color: var(--text2);
}
.expe-day-sep-label--rdv{color:var(--accent)}
.expe-cartes .msf-daybar--rdv b{color:var(--accent)}
/* Cellule d'actions : une seule rangee, Modifier, Documents, menu « ⋯ »,
   puis Valider / Invalider. Les autres gestes sont nommes dans le menu (voir
   expeDepartActionsRangee). `width:max-content` + `margin-left:auto` : la
   cellule se cale sur son contenu et reste collee a droite. */
.expe-dep-actions-cell{display:flex;flex-direction:row;align-items:flex-start;
  justify-content:flex-end;gap:16px;width:max-content;max-width:100%;margin-left:auto}
.expe-dep-actions-cell .btn-ghost,
.expe-dep-actions-cell .btn-danger,
.expe-dep-actions-cell .expe-avis-btn{width:32px;height:32px;padding:0;margin:0;
  display:flex;align-items:center;justify-content:center;border-radius:8px}
.expe-dep-valider-btn{margin:0;padding:8px 12px;font-size:11px;font-weight:700;border-radius:10px;
  white-space:nowrap;flex-shrink:0}
.expe-dep-invalider-btn{margin:0;padding:8px 12px;font-size:11px;font-weight:700;border-radius:10px;
  white-space:nowrap;flex-shrink:0;background:color-mix(in srgb,var(--warn) 18%,transparent);
  border:1px solid color-mix(in srgb,var(--warn) 45%,var(--border));color:var(--warn)}
.expe-dep-invalider-btn:hover{filter:brightness(1.06)}
/* Rangée unique : Modifier, Documents, « ⋯ », Valider / Invalider. */
.expe-dep-rangee{align-items:center;gap:6px;flex-wrap:nowrap}
.expe-departs-table .expe-dep-rangee,.expe-hist-table .expe-dep-rangee{gap:6px}
.expe-dep-rangee .expe-dep-valider-btn,.expe-dep-rangee .expe-dep-invalider-btn{margin-left:4px}
.expe-dep-docs-btn{position:relative}
.expe-dep-docs-btn.a-docs{color:var(--accent);border-color:var(--accent)}
.expe-dep-docs-n{position:absolute;top:-6px;right:-6px;min-width:16px;height:16px;padding:0 4px;border-radius:999px;
  background:var(--accent);color:white;font-size:10px;font-weight:700;line-height:16px;text-align:center}
.expe-dep-plus.est-ouvert{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
.expe-dep-menu{position:fixed;z-index:12000;min-width:240px;padding:5px;background:var(--card);
  border:1px solid var(--border);border-radius:10px;box-shadow:0 12px 32px color-mix(in srgb,var(--text) 14%,transparent)}
.expe-dep-menu-item{display:flex;align-items:center;gap:10px;width:100%;padding:8px 10px;border:none;border-radius:7px;
  background:var(--card);color:var(--text);font-family:inherit;font-size:13px;font-weight:600;text-align:left;cursor:pointer}
.expe-dep-menu-item:hover,.expe-dep-menu-item:focus-visible{background:var(--bg);outline:none}
.expe-dep-menu-ico{display:inline-flex;align-items:center;justify-content:center;width:18px;color:var(--muted)}
.expe-dep-menu-item.ok .expe-dep-menu-ico{color:var(--success)}
.expe-dep-menu-item.alerte .expe-dep-menu-ico{color:var(--danger)}
.expe-dep-menu-item.danger,.expe-dep-menu-item.danger .expe-dep-menu-ico{color:var(--danger)}
.expe-dep-menu-sep{height:1px;background:var(--border);margin:4px 6px}
/* Fenêtre au gabarit de Maintenance (maintenance_page.py, .modal-*), avec
   des noms préfixés : le gabarit commun html.py porte déjà ses propres .modal-*. */
.expe-mod-overlay{position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:12400;display:flex;align-items:center;
  justify-content:center;padding:20px;backdrop-filter:blur(2px)}
.expe-mod-card{background:var(--card);border:1px solid var(--border);border-radius:14px;width:100%;max-width:640px;
  max-height:90vh;display:flex;flex-direction:column;box-shadow:0 20px 60px rgba(0,0,0,.45);overflow:hidden}
.expe-mod-head{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:18px 22px;
  border-bottom:1px solid var(--border)}
.expe-mod-titres{min-width:0}
.expe-mod-title{font-size:14px;font-weight:700;color:var(--text);text-transform:uppercase;letter-spacing:.5px}
.expe-mod-sub{font-size:12px;color:var(--muted);margin-top:3px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.expe-mod-close{background:var(--card);border:none;color:var(--muted);cursor:pointer;padding:6px;border-radius:8px;
  display:inline-flex;align-items:center;transition:.15s;flex-shrink:0}
.expe-mod-close:hover{color:var(--danger);background:var(--bg)}
.expe-mod-body{padding:20px 22px;overflow-y:auto;flex:1;min-height:0}
.expe-mod-body .expe-avis-field:last-child{margin-bottom:0}
.expe-mod-foot{display:flex;justify-content:flex-end;gap:8px;padding:14px 22px;border-top:1px solid var(--border);
  background:var(--bg)}
/* Fenêtre du départ : tout doit tenir sans défiler sur un écran de portable
   (retour du 01/12/2026). Hauteur quasi pleine, espacements resserrés. */
.expe-mod-card--large{max-width:940px;max-height:calc(100vh - 24px)}
.expe-mod-card--large .expe-mod-head{padding:12px 22px}
.expe-mod-card--large .expe-mod-foot{padding:10px 22px}
.expe-mod-form{display:flex;flex-direction:column;flex:1;min-height:0;margin:0}
.expe-mod-form .expe-mod-body{padding:2px 22px 14px}
.expe-mod-card--large .expe-sec-title{margin-bottom:8px}
.expe-mod-card--large .expe-sec .expe-fields{gap:8px 12px}
.expe-mod-card--large .expe-field label{margin-bottom:4px}
.expe-mod-card--large .expe-field input:not([type=checkbox]),.expe-mod-card--large .expe-field select{
  min-height:38px;padding:7px 12px}
/* Champs sur fond blanc (règle du design system), hauteur commune input/select. */
.expe-mod-card .expe-field input:not([type=checkbox]),.expe-mod-card .expe-field select,
.expe-mod-card .expe-field textarea{background:var(--card);min-height:42px}
.expe-mod-card .expe-sec{padding-top:14px}
.expe-mod-card .expe-sec--docs{padding-top:14px}
.expe-docs-ajout-ligne{display:flex;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:4px}
.expe-docs-ajout-lbl{font-size:12px;color:var(--muted);margin-right:2px}
.expe-docs-mini{display:inline-flex;align-items:center;gap:4px;padding:5px 11px;border-radius:999px;border:1px solid var(--border);
  background:var(--bg);color:var(--text2);font-family:inherit;font-size:12px;font-weight:600;cursor:pointer;transition:background .15s}
.expe-docs-mini:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}
.expe-docs-types{display:flex;flex-wrap:wrap;gap:8px}
.expe-docs-type{padding:9px 16px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text2);
  font-family:inherit;font-size:13px;font-weight:700;cursor:pointer;transition:background .15s}
.expe-docs-type:hover{border-color:var(--accent);color:var(--accent)}
.expe-docs-type.actif{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
.expe-docs-zone{display:flex;flex-direction:column;align-items:center;gap:10px;padding:22px 16px;border-radius:12px;
  border:2px dashed var(--border);background:var(--bg);text-align:center;transition:border-color .15s,background .15s}
.expe-docs-zone.glisse{border-color:var(--accent);background:var(--accent-bg)}
.expe-docs-zone-ico{color:var(--accent);display:inline-flex}
.expe-docs-zone-txt{font-size:13px;color:var(--text2)}
.expe-docs-choisir,.expe-docs-valider{color:white}
.expe-docs-zone-aide{font-size:11.5px;color:var(--muted)}
.expe-docs-liste-titre{margin:20px 0 8px}
.expe-docs-liste{display:flex;flex-direction:column;gap:6px}
.expe-docs-liste .expe-dep-doc,.expe-dep-docs--modal .expe-dep-doc{background:var(--bg)}
.expe-hist-pager{display:flex;align-items:center;justify-content:flex-end;gap:8px;flex-wrap:wrap;
  padding:12px 18px;border-top:1px solid var(--border)}
.expe-hist-pager .page-btn{padding:6px 12px;border-radius:7px;border:1px solid var(--border);
  background:transparent;color:var(--text2);cursor:pointer;font-size:12px;font-family:inherit}
.expe-hist-pager .page-btn:hover:not(:disabled){border-color:var(--accent);color:var(--accent)}
.expe-hist-pager .page-btn:disabled{opacity:.35;cursor:not-allowed}
.expe-hist-pager .page-info{font-size:12px;color:var(--muted);padding:0 4px;white-space:nowrap}
/* Infobulle des boutons d'action — un noeud unique pose sur <body>.
   Le tableau des departs vit dans un conteneur `overflow-x:auto`, et une
   infobulle en `::after` y est fatalement rognee des qu'elle depasse un bord :
   c'est ce qui la coupait a droite et la faisait passer sous la derniere
   ligne. En `position:fixed` sur <body>, elle echappe a tout ancetre qui
   rogne, et peut basculer au-dessus ou en dessous selon la place. */
.expe-tip{position:fixed;top:0;left:0;z-index:13500;pointer-events:none;
  background:var(--card);border:1px solid var(--border);border-radius:9px;
  padding:9px 14px;font-size:12.5px;font-weight:500;color:var(--text);line-height:1.45;
  width:max-content;max-width:300px;text-align:center;opacity:0;transition:opacity .12s;
  box-shadow:0 8px 26px color-mix(in srgb,var(--bg) 55%,transparent)}
.expe-tip.on{opacity:1}
.expe-hist-table th{padding:6px 10px;font-size:9px}

/* MyExpé — onglets internes modal Ajouter départ */
.expe-form-tabs{display:flex;gap:4px;margin-bottom:14px;border-bottom:1px solid var(--border);padding-bottom:0}
.expe-form-tab{background:transparent;border:none;color:var(--muted);font-size:13px;font-weight:600;padding:10px 16px;cursor:pointer;border-bottom:2px solid transparent;display:inline-flex;align-items:center;gap:6px;transition:color .15s,border-color .15s}
.expe-form-tab:hover{color:var(--text2)}
.expe-form-tab.active{color:var(--accent);border-bottom-color:var(--accent)}

/* Retour de la recherche ERP sous le champ ARC. Discret par defaut : c'est une
   confirmation, pas une alerte — et « commande inconnue » est une reponse
   normale quand on saisit un depart hors commande. */
.expe-arc-res{font-size:11.5px;line-height:1.5;margin-top:5px;color:var(--muted);min-height:16px}
.expe-arc-res.muet{color:var(--muted)}
.expe-arc-res.trouve{color:var(--text2)}
.expe-arc-res-tete{font-weight:600;color:var(--text2);
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.expe-arc-res-pied{color:var(--accent);margin-top:2px}

/* MyExpé — picker dossier */
.expe-picker-wrap{display:flex;flex-direction:column;gap:10px}
.expe-picker-hint{font-size:11px;color:var(--muted);line-height:1.5;padding:0 2px}
.expe-picker-search{width:100%;padding:10px 14px;border:1px solid var(--border);background:var(--bg);color:var(--text);border-radius:10px;font-size:13px;outline:none;transition:border-color .15s}
.expe-picker-search:focus{border-color:var(--accent)}
.expe-picker-list{max-height:420px;overflow-y:auto;border:1px solid var(--border);border-radius:10px;background:var(--bg);padding:6px}
.expe-picker-section{font-size:10px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.6px;padding:8px 6px 4px}
.expe-picker-item{padding:10px 12px;margin:2px 0;border:1px solid var(--border);border-radius:8px;cursor:pointer;background:var(--card);transition:border-color .15s,background .15s}
.expe-picker-item:hover{border-color:var(--accent);background:var(--accent-bg)}
.expe-picker-item--active{border-left:3px solid var(--accent)}
.expe-picker-line1{font-size:13px;font-weight:700;display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.expe-picker-ref{color:var(--accent);font-family:monospace}
.expe-picker-sep{color:var(--muted);font-weight:400}
.expe-picker-client{color:var(--text)}
.expe-picker-line2{font-size:12px;color:var(--text2);margin-top:3px}
.expe-picker-meta{font-size:10px;color:var(--muted);display:flex;gap:8px;margin-top:5px;flex-wrap:wrap;align-items:center}
.expe-picker-statut{padding:2px 8px;border-radius:10px;font-weight:700;text-transform:uppercase;letter-spacing:.3px;font-size:9px}
.expe-picker-statut--en_cours{background:color-mix(in srgb,var(--accent,#22d3ee) 18%,transparent);color:var(--accent)}
.expe-picker-statut--attente{background:rgba(251,191,36,.18);color:var(--warn)}
.expe-picker-statut--termine{background:rgba(52,211,153,.18);color:var(--success,#34d399)}
.expe-picker-warn{background:rgba(248,113,113,.15);color:var(--danger);padding:2px 8px;border-radius:10px;font-weight:600;font-size:9px;text-transform:uppercase;letter-spacing:.3px}
.expe-picker-empty{padding:24px 12px;text-align:center;color:var(--muted);font-size:13px}

/* MyExpé — sidebar sections collapsibles */
.expe-sidebar-sections{display:flex;flex-direction:column;gap:2px}
/* Apparence des titres : .msb-section (static/mysifa_sidebar.css, v3.3.0). Ici,
   seulement la remise à zéro du <button> : bordure gauche/droite/basse (le
   filet du haut vient du composant) et police héritée. */
.expe-sec-header{border-right:0;border-bottom:0;border-left:0;font-family:inherit;text-align:left}
.expe-sec-body{display:flex;flex-direction:column;gap:2px;padding-bottom:4px}

/* MyExpé — Palettes Europe */
.expe-pal-eur-totaux{display:grid;grid-template-columns:repeat(4,minmax(140px,1fr));gap:12px;margin-bottom:14px}
@media(max-width:760px){.expe-pal-eur-totaux{grid-template-columns:repeat(2,1fr)}}
.expe-pal-eur-tot-card{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:14px 18px}
.expe-pal-eur-tot-card--ok{border-left:3px solid var(--success,#34d399)}
.expe-pal-eur-tot-card--warn{border-left:3px solid var(--warn)}
.expe-pal-eur-tot-card--bad{border-left:3px solid var(--danger)}
.expe-pal-eur-tot-lbl{font-size:10px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.6px;margin-bottom:6px}
.expe-pal-eur-tot-val{font-size:24px;font-weight:800;color:var(--text);font-family:monospace}
.expe-pal-eur-recap{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px}
.expe-pal-eur-recap-card{background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:12px 14px}
.expe-pal-eur-recap-card--debt{border-left:3px solid var(--warn)}
.expe-pal-eur-recap-client{font-size:13px;font-weight:700;color:var(--text);margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid var(--border)}
.expe-pal-eur-recap-row{display:flex;justify-content:space-between;align-items:center;padding:3px 0;font-size:12px}
.expe-pal-eur-recap-row--solde{margin-top:6px;padding-top:6px;border-top:1px solid var(--border);font-weight:700}
.expe-pal-eur-recap-lbl{color:var(--text2)}
.expe-pal-eur-recap-val{font-family:monospace;font-weight:600;color:var(--text)}
.expe-pal-eur-recap-val--ok{color:var(--success,#34d399)}
.expe-pal-eur-recap-val--bad{color:var(--danger)}
.expe-pal-eur-recap-val--warn{color:var(--warn)}
.expe-pal-eur-badge{padding:3px 10px;border-radius:12px;font-weight:700;text-transform:uppercase;letter-spacing:.3px;font-size:10px;white-space:nowrap}
.expe-pal-eur-badge--en_attente{background:rgba(251,191,36,.18);color:var(--warn)}
.expe-pal-eur-badge--retournee{background:rgba(52,211,153,.18);color:var(--success,#34d399)}
.expe-pal-eur-badge--perdue{background:rgba(248,113,113,.18);color:var(--danger)}
/* Badge — départ créé depuis un devis retenu (traçabilité) */
.expe-badge-devis{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:6px;font-size:10px;font-weight:700;letter-spacing:.3px;text-transform:uppercase;white-space:nowrap;background:color-mix(in srgb,var(--accent) 15%,transparent);color:var(--accent);border:1px solid color-mix(in srgb,var(--accent) 35%,transparent);vertical-align:middle;cursor:pointer;transition:background .15s,transform .1s;font-family:inherit}.expe-badge-devis:hover{background:color-mix(in srgb,var(--accent) 30%,transparent)}.expe-badge-devis:active{transform:scale(.96)}@keyframes expeDepartFlash{0%{background:color-mix(in srgb,var(--accent) 55%,transparent);box-shadow:inset 0 0 0 2px var(--accent)}60%{background:color-mix(in srgb,var(--accent) 20%,transparent);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--accent) 40%,transparent)}100%{background:transparent;box-shadow:none}}.expe-depart-hl td{animation:expeDepartFlash 1.1s ease-out both}
.expe-badge-devis-wrap{display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap}
.expe-bl-arc{display:inline-flex;align-items:center;padding:1px 7px;border-radius:6px;font-size:10px;font-weight:700;letter-spacing:.3px;text-transform:uppercase;white-space:nowrap;font-family:'Segoe UI',system-ui,sans-serif;vertical-align:middle;cursor:default;border:1px solid transparent}
.expe-bl-arc--ok{background:color-mix(in srgb,var(--success) 15%,transparent);color:var(--success);border-color:color-mix(in srgb,var(--success) 35%,transparent)}
.expe-bl-arc--auto{background:var(--accent-bg);color:var(--accent);border-color:color-mix(in srgb,var(--accent) 35%,transparent)}
.expe-bl-arc--non{background:color-mix(in srgb,var(--muted) 12%,transparent);color:var(--muted);border-color:color-mix(in srgb,var(--muted) 30%,transparent)}
.expe-pal-eur-acts-cell{white-space:nowrap;text-align:right}
.expe-pal-eur-acts{display:inline-flex;gap:4px;justify-content:flex-end}
.expe-pal-eur-act{width:30px;height:30px;padding:0;display:inline-flex;align-items:center;justify-content:center;
  background:transparent;border:1px solid var(--border);border-radius:7px;cursor:pointer;color:var(--text2);
  transition:border-color .15s,color .15s,background .15s}
.expe-pal-eur-act:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-bg)}
.expe-pal-eur-act--ok:hover{border-color:var(--success,#34d399);color:var(--success,#34d399);background:rgba(52,211,153,.12)}
.expe-pal-eur-act--bad:hover{border-color:var(--danger);color:var(--danger);background:rgba(248,113,113,.12)}
/* Comptes courants transporteurs + relevé de compte */
.expe-pal-eur-trp-table td,.expe-pal-eur-journal td{padding:9px 12px;font-size:13px}
.expe-pal-eur-trp-row--debt td{background:color-mix(in srgb,var(--warn) 5%,transparent)}
.expe-pal-eur-row-report td{background:color-mix(in srgb,var(--muted) 8%,transparent);font-style:italic}
.expe-pal-eur-solde-head{display:flex;justify-content:space-between;align-items:center;padding:12px 16px;
  margin-bottom:14px;background:var(--bg);border:1px solid var(--border);border-radius:10px;
  font-size:12px;font-weight:600;color:var(--text2);text-transform:uppercase;letter-spacing:.5px}
.expe-pal-eur-solde-val{font-size:22px;font-family:monospace;font-weight:800;color:var(--text);
  text-transform:none;letter-spacing:0}
.expe-pal-eur-solde-val--debt{color:var(--warn)}
.expe-pal-eur-trp-row{cursor:pointer}
.expe-pal-eur-trp-row:hover td{background:var(--accent-bg)}
.expe-pal-eur-row-mois td{background:color-mix(in srgb,var(--accent) 10%,transparent);color:var(--accent);
  font-size:11px;font-weight:800;text-transform:uppercase;letter-spacing:.7px;padding:7px 12px}
.expe-pal-eur-row-total td{background:color-mix(in srgb,var(--muted) 10%,transparent);font-weight:800;
  border-top:1px solid var(--border);font-size:12px}
.expe-pal-eur-detail{font-size:11px;color:var(--muted);margin-top:2px}
.expe-pal-nat{display:inline-block;font-size:10px;font-weight:700;padding:2px 7px;border-radius:6px;white-space:nowrap}
.expe-pal-nat--out{background:color-mix(in srgb,var(--warn) 15%,transparent);color:var(--warn)}
.expe-pal-nat--ok{background:color-mix(in srgb,var(--success) 15%,transparent);color:var(--success)}
.expe-pal-nat--bad{background:color-mix(in srgb,var(--danger) 15%,transparent);color:var(--danger)}
.expe-pal-nat--neutral{background:color-mix(in srgb,var(--muted) 14%,transparent);color:var(--muted)}
/* En-têtes de tableau triables */
.expe-sort-th{cursor:pointer;user-select:none;white-space:nowrap}
.expe-sort-th:hover{color:var(--accent)}
.expe-sort-th--on{color:var(--accent)}
.expe-sort-arrow{margin-left:5px;font-size:9px;opacity:.55}
.expe-sort-th--on .expe-sort-arrow{opacity:1}
.expe-hist-table td{padding:6px 10px;max-width:140px}
.expe-hist-table td:nth-child(1){max-width:110px} /* Validé le */
.expe-hist-table td:nth-child(2){max-width:120px} /* Par */
.expe-hist-table td:nth-child(4){max-width:160px} /* Client */
.expe-hist-table td:nth-child(5){max-width:160px} /* Réf SIFA */
.expe-hist-table td:nth-child(7){max-width:140px} /* Cde transp. */
.expe-hist-table td:nth-child(8){max-width:140px} /* N° BL */
.expe-hist-table td:nth-child(9){max-width:140px} /* Transp. */
.expe-top3{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px;margin-bottom:18px}
.expe-score{background:var(--card);border:1px solid var(--border);border-radius:14px;overflow:hidden;position:relative}
.expe-score .stripe{height:4px}
.expe-score .body{padding:16px 20px}
.expe-score .carrier{font-size:18px;font-weight:800;letter-spacing:-.5px}
.expe-score .price{font-size:28px;font-weight:800;font-family:monospace;margin:8px 0}
.expe-score .price .unit{font-size:13px;font-weight:500;color:var(--muted);margin-left:4px}
.expe-score .medal{font-size:24px;flex-shrink:0}
.expe-note{font-size:10px;color:rgba(148,163,184,.8);margin-top:12px}

/* ── Sous 700 px : une ligne de tableau devient une carte ─────────────────
   Neuf colonnes en table-layout:fixed sur 390 px, c'est un nom de client sur
   deux coupé à l'ellipse. Au-delà de 700 px le tableau reste le bon outil :
   on ne remplace pas, on ajoute un second rendu. La bascule se fait en JS
   (expeEnCartes()), pas en display:none — un tableau caché reste construit. */
.expe-cartes{display:flex;flex-direction:column;gap:9px}
.expe-carte{padding:0;overflow:hidden}
.expe-carte-tete{
  display:block;width:100%;text-align:left;padding:12px 13px;
  background:none;border:0;color:inherit;font:inherit;cursor:pointer;
}
.expe-carte-tete:hover{background:var(--bg)}
.expe-carte .msf-card-head{margin-bottom:6px}
.expe-carte-refs{margin-top:5px}
.expe-carte .expe-badge-devis{cursor:default}
.expe-carte-refs .expe-carte-bl{font-family:ui-monospace,'Cascadia Code',monospace}
.expe-carte-detail{padding:0 13px 12px}
.expe-carte-detail .expe-dep-docs{padding:12px 0 0}
.expe-carte-detail .expe-dep-doc-meta{display:none}
.expe-carte-pied{display:flex;gap:8px;padding:0 13px 12px}
.expe-carte-pied .btn{flex:1;height:44px;border-radius:10px;font-size:14px;font-weight:800}
.expe-carte-plus{
  width:44px;height:44px;flex:0 0 44px;border-radius:10px;
  border:1px solid var(--border);background:var(--bg);color:var(--text2);
  display:flex;align-items:center;justify-content:center;cursor:pointer;
}
.expe-carte-plus:hover{border-color:var(--accent);color:var(--accent)}
.expe-carte-plus.est-ouvert{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
/* Les actions de ligne font 26 px au bureau. Au doigt, c'est en dessous du
   plancher de 44 px : Supprimer et Valider seraient à quelques pixels. */
.expe-carte-actions{
  display:flex;flex-wrap:wrap;gap:8px;
  padding:12px 13px;border-top:1px solid var(--border);
}
.expe-carte-actions .expe-dep-ab{
  width:44px;height:44px;min-width:44px;border-radius:10px;
  display:inline-flex;align-items:center;justify-content:center;
}
.expe-carte-actions .expe-dep-ab svg{width:18px;height:18px}
.expe-carte-actions--liste{flex-direction:column;flex-wrap:nowrap;gap:2px;padding:8px 9px}
.expe-carte-action{min-height:44px;font-size:14px}

/* ── Compte transporteur : le solde est ce qu'on vient chercher ─────────── */
.expe-carte-solde{
  margin-left:auto;text-align:right;font-family:ui-monospace,'Cascadia Code',monospace;
  font-variant-numeric:tabular-nums;font-weight:800;
}
.expe-carte-solde b{display:block;font-size:22px;letter-spacing:-.5px;line-height:1.05}
.expe-carte-solde small{
  display:block;font-size:9.5px;font-weight:700;letter-spacing:.06em;
  text-transform:uppercase;color:var(--muted);margin-top:2px;
}
.expe-carte--debt .expe-carte-solde b{color:var(--warn)}
.expe-carte--ok .expe-carte-solde b{color:var(--success)}
.expe-carte-flux{
  display:flex;flex-wrap:wrap;gap:8px 16px;
  padding:0 13px 12px;font-size:12px;color:var(--text2);
}
.expe-carte-flux b{
  color:var(--text);font-weight:700;
  font-family:ui-monospace,'Cascadia Code',monospace;font-variant-numeric:tabular-nums;
}
.expe-carte-flux .flux-ok b{color:var(--success)}
.expe-carte-flux .flux-bad b{color:var(--danger)}

/* ── Départ Palette Europe : bouton primaire « Retournée » ──────────────── */
.expe-carte-palfields{
  display:grid;grid-template-columns:1fr 1fr;gap:9px;padding:0 13px 12px;
}
.expe-carte-palfields label{
  display:block;font-size:10px;font-weight:700;letter-spacing:.06em;
  text-transform:uppercase;color:var(--muted);margin-bottom:4px;
}
.expe-carte-palfields input{
  width:100%;padding:9px 10px;font-size:14px;border-radius:8px;
  border:1px solid var(--border);background:var(--bg);color:var(--text);
}
.expe-carte-palfields .col-full{grid-column:1/-1}

/* ── Transporteur en carte : nom à gauche, note à droite ────────────────── */
.expe-carte-note{
  margin-left:auto;display:flex;align-items:center;gap:7px;flex:0 0 auto;
}
.expe-carte-note-txt{font-size:10.5px;color:var(--muted);white-space:nowrap}
.expe-carte-zones{
  display:flex;flex-wrap:wrap;gap:4px;padding:0 13px 12px;
}

/* ── Prospect : statut coloré, email tapable ────────────────────────────── */
.expe-carte-statut{
  margin-left:auto;font-size:11px;font-weight:700;
  padding:3px 8px;border-radius:5px;white-space:nowrap;
}
.expe-carte--ecarte{opacity:.6}


/* MyExpé — mobile : titres de page / sections déjà dans la topbar */
@media (max-width:900px){
  body.mysifa-app-expe .main .container > h1,
  body.mysifa-app-expe .main .container > .subtitle{
    display:none!important;
  }
  body.mysifa-app-expe .expe-mobile-hide-head{display:none!important}
  body.mysifa-app-expe .card-header:has(> .expe-mobile-hide-head:only-child){display:none}
  body.mysifa-app-expe .card-header:has(> h3.expe-mobile-hide-head){
    min-height:0;
    padding-top:10px;
    padding-bottom:10px;
  }
}
"""

EXPE_MAIN_JS = r"""
var EXPE_VALID_TABS=['pilotage','emails','suivi_departs','palettes_europe','comparateur','devis','poids','transporteurs','carburant','zones','prospects'];
var _expeHashRestored=false;
function _readExpeHash(){
  try{var h=(location.hash||'').replace(/^#/,'').trim();
    if(EXPE_VALID_TABS.indexOf(h)!==-1)return h;}catch(e){}
  return null;
}
function _syncExpeHash(){
  try{var t=S&&S.expeTab;
    if(t&&EXPE_VALID_TABS.indexOf(t)!==-1){
      var target='#'+t;if(location.hash!==target)history.replaceState(null,'',target);
    }}catch(e){}
}
window.addEventListener('hashchange',function(){
  try{var h=_readExpeHash();
    if(h&&S&&h!==S.expeTab){S.expeTab=h;if(typeof renderExpe==='function')renderExpe();}}catch(e){}
});
// ── MyExpé ────────────────────────────────────────────────────────
const EXPE_CONTACTS_KEY='mysifa_transport_contacts';
const EXPE_DEFAULT_CONTACTS={
  'Coupé':{type:'url',value:'https://coupe.station-chargeur.com/coupe/',label:'Portail Coupé'},
  'Ceva':{type:'url',value:'https://connect.gefco.net/psc-portal/login.html#LogIn',label:'Portail Ceva/Gefco'},
  'Coquelle':{type:'email',value:'eugeneleconte@outlook.com',label:'Mail Coquelle'},
  'Dimotrans':{type:'email',value:'eugeneleconte@outlook.com',label:'Mail Dimotrans'},
};
const EXPE_COLORS={'Coupé':'#22d3ee','Coquelle':'#a78bfa','Ceva':'#34d399','Dimotrans':'#fbbf24'};
function expeCC(c){return EXPE_COLORS[c]||'#94a3b8';}
function expeLoadContacts(){
  try{return {...EXPE_DEFAULT_CONTACTS,...JSON.parse(localStorage.getItem(EXPE_CONTACTS_KEY)||'{}')};}
  catch(e){return {...EXPE_DEFAULT_CONTACTS};}
}
function expeEnsureContacts(){if(!S.expeContacts)S.expeContacts=expeLoadContacts();return S.expeContacts;}
function expeOpenContact(carrier){
  if(typeof T!=='undefined'&&Array.isArray(T.list)){
    const tr=T.list.find(x=>String(x.nom||'')===String(carrier||''));
    if(tr&&typeof expeTrpOpenContact==='function'){expeTrpOpenContact(tr);return;}
  }
  const c=expeEnsureContacts()[carrier];if(!c)return;
  if(c.type==='url')window.open(c.value,'_blank','noopener');
  else{
    const s=encodeURIComponent('Demande de tarif SIFA - '+carrier);
    const b=encodeURIComponent('Bonjour,\n\nNous souhaitons obtenir un tarif pour :\n- Département : '+(S.expeDept||'')+'\n- Poids : '+(S.expeKg||'?')+' kg\n- Palettes : '+(S.expeNbPal||'?')+'\n\nCordialement,\nSIFA Roubaix');
    window.location.href='mailto:'+c.value+'?subject='+s+'&body='+b;
  }
}
async function ensureExpeRawData(){
  if(S.expeRaw||S.expeRawLoading)return;
  S.expeRawLoading=true;S.expeRawError=null;render();
  try{
    const r=await fetch('/static/transport_tarifs.json?v=4',{credentials:'same-origin'});
    if(!r.ok)throw new Error('HTTP '+r.status);
    S.expeRaw=await r.json();S.expeRawLoading=false;render();
  }catch(e){S.expeRawLoading=false;S.expeRawError='Impossible de charger les grilles.';render();}
}

// ── Calcul poids ─────────────────────────────────────────────────
function _calcCoupePoids(raw,dept,kg){
  const p=raw.coupe_poids&&raw.coupe_poids[dept];if(!p)return null;
  const b=raw.coupe_poids_brackets;
  for(let i=0;i<b.length;i++){
    if(kg<=b[i]){
      if(i<10)return p[i];
      return p[i]!=null?(kg/100)*p[i]:null;
    }
  }
  return null;
}
function _calcCevaPoids(raw,dept,kg){
  const p=raw.ceva_poids&&raw.ceva_poids[dept];if(!p)return null;
  const b=raw.ceva_poids_brackets;
  for(let i=0;i<b.length;i++){
    if(kg<=b[i]){
      if(i<10)return p[i];
      return p[i]!=null?(kg/100)*p[i]:null;
    }
  }
  return null;
}

// ── Calcul palette ───────────────────────────────────────────────
function _calcCoupePal(raw,dept,n){
  const p=raw.coupe_pal&&raw.coupe_pal[dept];
  if(!p||n<1||n>5)return null;
  return p[n-1]||null;
}
function _calcCevaPal(raw,dept,n){
  const p=raw.ceva_pal&&raw.ceva_pal[dept];
  if(!p||n<1||n>4)return null;
  return p[n-1]||null;
}
function _calcCoquellePal(raw,dept,n){
  const p=raw.coquelle_pal&&raw.coquelle_pal[dept];
  if(!p||n<1||n>33)return null;
  return p[n-1]||null;
}
function _calcDimotransPal(raw,dept,n){
  const p=raw.dimotrans_pal&&raw.dimotrans_pal[dept];
  if(!p||n<1||n>28)return null;
  return p[Math.min(n,28)-1]||null;
}

function expeCompute(){
  if(!S.expeRaw){toast('Grilles non chargées','warn');return;}
  const raw=S.expeRaw;
  const d=String(S.expeDept||'').trim().padStart(2,'0');
  const kg=Number(S.expeKg)||0;
  const nbPal=parseInt(S.expeNbPal,10)||0;
  const fuel=(Number(S.expeFuelPct)||0)/100;
  const r2=v=>v!=null?Math.round(v*100)/100:null;
  const af=v=>v!=null?r2(v*(1+fuel)):null;

  const poids=[];
  if(kg>0){
    [{c:'Coupé',fn:_calcCoupePoids},{c:'Ceva',fn:_calcCevaPoids}].forEach(({c,fn})=>{
      const p=af(fn(raw,d,kg));
      if(p!=null&&p>0)poids.push({carrier:c,price:p});
    });
    poids.sort((a,b)=>a.price-b.price);
  }
  const palette=[];
  if(nbPal>0){
    [
      {c:'Coupé',fn:_calcCoupePal,max:5},
      {c:'Coquelle',fn:_calcCoquellePal,max:33},
      {c:'Ceva',fn:_calcCevaPal,max:4},
      {c:'Dimotrans',fn:_calcDimotransPal,max:28},
    ].forEach(({c,fn})=>{
      const p=af(fn(raw,d,nbPal));
      if(p!=null&&p>0)palette.push({carrier:c,price:p});
    });
    palette.sort((a,b)=>a.price-b.price);
  }
  set({expeResults:{dept:d,kg,nbPal,fuel:Number(S.expeFuelPct)||0,poids,palette}});
}

// ── UI helpers ───────────────────────────────────────────────────
function renderExpeScore(item,rank){
  const col=expeCC(item.carrier);
  const medals=['\u{1F947}','\u{1F948}','\u{1F949}'];
  return h('div',{className:'expe-score'},
    h('div',{className:'stripe',style:{background:col}}),
    h('div',{className:'body'},
      h('div',{style:{display:'flex',justifyContent:'space-between',alignItems:'flex-start'}},
        h('div',{className:'carrier',style:{color:col}},item.carrier),
        rank<3?h('span',{className:'medal'},medals[rank]):null
      ),
      h('div',{className:'price',style:{color:'var(--text)'}},
        item.price.toFixed(2),
        h('span',{className:'unit'},'\u20ac HT')
      ),
      h('button',{className:'btn-ghost',
        style:{width:'100%',borderColor:col+'55',color:col},
        onClick:()=>expeOpenContact(item.carrier)
      },expeEnsureContacts()[item.carrier]&&expeEnsureContacts()[item.carrier].type==='url'?'Portail':'Contacter')
    )
  );
}
function renderExpeRankTable(title,rows){
  if(!rows||!rows.length)return h('div',{className:'card-empty'},'Aucun tarif disponible.');
  return h('div',{className:'card',style:{marginTop:10}},
    h('div',{className:'card-header'},h('h3',null,title+' ('+rows.length+')')),
    h('div',{style:{overflowX:'auto'}},
      h('table',{style:{minWidth:500}},
        h('thead',null,h('tr',null,
          h('th',null,'#'),h('th',null,'Transporteur'),h('th',null,'Prix HT'),h('th',null,'Contact')
        )),
        h('tbody',null,...rows.map((r,i)=>{
          const col=expeCC(r.carrier);
          return h('tr',null,
            h('td',null,String(i+1)),
            h('td',null,h('span',{style:{fontWeight:700,color:col}},r.carrier)),
            h('td',null,h('span',{style:{fontFamily:'monospace',fontWeight:800,color:col}},r.price.toFixed(2)+' \u20ac')),
            h('td',null,h('button',{className:'btn-ghost',style:{borderColor:col+'44',color:col},
              onClick:()=>expeOpenContact(r.carrier)
            },expeEnsureContacts()[r.carrier]&&expeEnsureContacts()[r.carrier].type==='url'?'Portail':'Email'))
          );
        }))
      )
    )
  );
}
function renderExpeContactModal(){
  const cur=JSON.parse(JSON.stringify(expeEnsureContacts()));
  const overlay=h('div',{className:'contact-modal-overlay'});
  const box=h('div',{className:'contact-modal',style:{maxWidth:520}});
  box.appendChild(h('div',{className:'contact-modal-head'},
    h('h3',null,'Contacts transporteurs'),
    h('button',{className:'contact-close-btn',onClick:()=>set({expeShowContacts:false})},'\u2715')
  ));
  const body=h('div',{className:'contact-modal-body',style:{display:'grid',gap:10}});
  Object.keys(cur).forEach(name=>{
    const row=h('div',{style:{border:'1px solid var(--border)',borderRadius:10,padding:10}});
    row.appendChild(h('div',{style:{fontSize:13,fontWeight:700,color:expeCC(name),marginBottom:8}},name));
    const sel=h('select',{className:'form-sel',style:{width:110}},
      h('option',{value:'email',selected:cur[name].type==='email'},'Email'),
      h('option',{value:'url',selected:cur[name].type==='url'},'Site web'));
    const inp=h('input',{value:cur[name].value||'',placeholder:cur[name].type==='url'?'https://...':'contact@...',style:{flex:1,minWidth:0}});
    sel.addEventListener('change',e=>{cur[name].type=e.target.value;});
    inp.addEventListener('input',e=>{cur[name].value=e.target.value;});
    row.appendChild(h('div',{style:{display:'flex',gap:8,flexWrap:'wrap'}},sel,inp));
    body.appendChild(row);
  });
  box.appendChild(body);
  box.appendChild(h('div',{className:'contact-modal-actions'},
    h('button',{className:'btn-ghost',onClick:()=>set({expeShowContacts:false})},'Annuler'),
    h('button',{className:'btn-sm',onClick:()=>{
      try{localStorage.setItem(EXPE_CONTACTS_KEY,JSON.stringify(cur));}catch(e){}
      set({expeContacts:{...EXPE_DEFAULT_CONTACTS,...cur},expeShowContacts:false});
    }},'Enregistrer')
  ));
  overlay.appendChild(box);
  fermerSurFond(overlay,()=>set({expeShowContacts:false}));
  return overlay;
}
function renderExpeComparateur(){
  return renderExpeComparateurTarifs();
}
__EXPE_COMPARATEUR_JS__
__EXPE_DEVIS_JS__
__EXPE_DEVIS_GUIDE_JS__
__EXPE_TRANSPORTEURS_JS__
__EXPE_CARTE_FRANCE_JS__
__EXPE_NOTES_JS__
__EXPE_THEMATIQUES_JS__
__EXPE_ZONES_JS__
__EXPE_PILOTAGE_JS__
__EXPE_EMAILS_JS__
__EXPE_CARBURANT_JS__
function renderExpePoids(){
  const rows=S.expePoidsRows||[];
  const fKg=v=>v.toFixed(3)+'\u00a0kg';
  const wNum=x=>{const v=parseFloat(x);return Number.isFinite(v)?v:0;};

  // Palettes : une ligne par style (un envoi mélange souvent Europe, perdue…).
  if(!(S.expePaletteTypes||[]).length) void loadExpePaletteTypes();
  if(!Array.isArray(S.expePoidsPalLignes)||!S.expePoidsPalLignes.length) S.expePoidsPalLignes=[{mid:'',nb:'',kg:''}];
  const palLignes=S.expePoidsPalLignes;
  const palTypes=S.expePaletteTypes||[];
  const palType=mid=>palTypes.find(t=>String(t.id)===String(mid))||null;
  // Poids unitaire : celui de la référence MyStock, sinon la saisie de la ligne.
  const _palKg=l=>{
    const t=l&&l.mid&&l.mid!=='autre'?palType(l.mid):null;
    const v=t&&parseFloat(t.poids_palette_kg);
    if(v>0) return v;
    return wNum(l&&l.kg);
  };
  const palLigneEls=[];

  // Recalcul sans rerender (garde le focus dans les inputs)
  const weightEls=[];
  let etiqTotalEl=null, palTotalEl=null, grandTotalEl=null, grandPalPartEl=null;
  function recalc(){
    const gram=wNum(S.expePoidsGram)||155;
    const coeff=wNum(S.expePoidsCoeff)||1.05;
    let etiqTotal=0;
    for(let i=0;i<rows.length;i++){
      const r=rows[i]||{};
      const q=wNum(r.qty), l=wNum(r.laize), d=wNum(r.dev);
      const w = (q&&l&&d) ? (q*l*d*coeff*gram/1e6) : null;
      if(w!=null) etiqTotal += w;
      if(weightEls[i]) weightEls[i].textContent = w!=null ? fKg(w) : '—';
      if(weightEls[i]){
        weightEls[i].style.opacity = w!=null ? '1' : '0.25';
        weightEls[i].style.fontWeight = w!=null ? '600' : 'normal';
      }
    }
    let palTotal=0;
    for(let i=0;i<palLignes.length;i++){
      const l=palLignes[i]||{};
      const nb=wNum(l.nb), kg=_palKg(l);
      const t=(nb>0&&kg>0)?nb*kg:null;
      if(t!=null) palTotal+=t;
      if(palLigneEls[i]){
        palLigneEls[i].textContent = t!=null ? fKg(t) : '—';
        palLigneEls[i].style.opacity = t!=null ? '1' : '0.25';
      }
    }
    const grandTotal=etiqTotal+palTotal;
    if(etiqTotalEl) etiqTotalEl.textContent = etiqTotal>0 ? fKg(etiqTotal) : '—';
    if(palTotalEl) palTotalEl.textContent = palTotal>0 ? fKg(palTotal) : '—';
    if(grandTotalEl) grandTotalEl.textContent = grandTotal>0 ? grandTotal.toFixed(3)+'\u00a0kg' : '—';
    if(grandPalPartEl) grandPalPartEl.textContent = (grandTotal>0&&palTotal>0) ? ('dont palette\u00a0: '+fKg(palTotal)) : '';
  }

  const inp=(val,cb,extra={})=>{
    const el=h('input',Object.assign({type:'number',min:'0',step:'any',placeholder:'0',value:val,
      style:{width:'100%',padding:'0.3rem 0.5rem',borderRadius:'6px',border:'1px solid var(--border)',
             background:'var(--card)',color:'var(--fg)',fontSize:'0.85rem',boxSizing:'border-box'}},extra));
    el.addEventListener('input',e=>cb(e.target.value));
    return el;
  };
  const paramCard=h('div',{className:'card',style:{marginBottom:'1rem'}},
    h('div',{className:'card-header'},h('span',null,'Paramètres')),
    h('div',{style:{padding:'1rem 1rem 1.25rem'}},
      h('div',{style:{marginBottom:'1rem'}},
        h('div',{style:{display:'flex',alignItems:'center',gap:'0.5rem'}},
          (()=>{
            const el=h('input',{type:'number',min:'1',step:'any',placeholder:'155',
              value:S.expePoidsGram||'',
              style:{width:'90px',padding:'0.3rem 0.5rem',borderRadius:'6px',border:'1px solid var(--border)',
                     background:'var(--card)',color:'var(--fg)',fontSize:'0.85rem'}});
            el.addEventListener('input',e=>{S.expePoidsGram=e.target.value;recalc();});
            return el;
          })(),
          h('span',{style:{fontSize:'0.85rem',opacity:0.75}},'g/m²')
        )
      ),
      h('div',null,
        h('label',{style:{display:'block',fontSize:'0.75rem',opacity:0.65,marginBottom:'0.45rem'}},'Coefficient'),
        (()=>{const el=h('input',{type:'number',step:'0.01',min:'0.1',value:S.expePoidsCoeff,
          style:{width:'90px',padding:'0.3rem 0.5rem',borderRadius:'6px',border:'1px solid var(--border)',
                 background:'var(--card)',color:'var(--fg)',fontSize:'0.85rem'}});
          el.addEventListener('input',e=>{S.expePoidsCoeff=e.target.value;recalc();});return el;})()
      )
    )
  );

  const thStyle={padding:'0.4rem 0.5rem',textAlign:'left',fontSize:'0.75rem',opacity:0.6,fontWeight:'600',borderBottom:'1px solid var(--border)'};
  const tdStyle={padding:'0.3rem 0.4rem',verticalAlign:'middle'};
  const thead=h('thead',null,h('tr',null,
    h('th',{style:{...thStyle,width:'1.8rem',textAlign:'center'}},'#'),
    h('th',{style:thStyle},'Qté (mille)'),
    h('th',{style:thStyle},'Laize (mm)'),
    h('th',{style:thStyle},'Développé (mm)'),
    h('th',{style:{...thStyle,textAlign:'right'}},'Poids (kg)')
  ));
  const tbody=h('tbody',null,...rows.map((r,i)=>{
    const updateRow=(key,val)=>{
      if(!S.expePoidsRows) S.expePoidsRows=[];
      if(!S.expePoidsRows[i]) S.expePoidsRows[i]={qty:'',laize:'',dev:''};
      S.expePoidsRows[i][key]=val;
      recalc();
    };
    const wEl=h('span',null,'—');
    weightEls[i]=wEl;
    return h('tr',null,
      h('td',{style:{...tdStyle,textAlign:'center',fontSize:'0.75rem',opacity:0.4}},String(i+1)),
      h('td',{style:tdStyle},inp(r.qty,v=>updateRow('qty',v))),
      h('td',{style:tdStyle},inp(r.laize,v=>updateRow('laize',v))),
      h('td',{style:tdStyle},inp(r.dev,v=>updateRow('dev',v))),
      h('td',{style:{...tdStyle,textAlign:'right',fontWeight:'normal',opacity:0.25,fontSize:'0.85rem',whiteSpace:'nowrap'}},wEl)
    );
  }));

  const resetBtn=h('button',{className:'btn-ghost',style:{padding:'0.25rem 0.65rem',fontSize:'0.8rem',marginRight:'0.4rem'}},'Remettre à 0');
  resetBtn.addEventListener('click',()=>{
    set({expePoidsRows:[{qty:'',laize:'',dev:''},{qty:'',laize:'',dev:''},{qty:'',laize:'',dev:''},{qty:'',laize:'',dev:''}],
         expePoidsPalLignes:[{mid:'',nb:'',kg:''}]});
  });
  const addBtn=h('button',{style:{padding:'0.25rem 0.65rem',fontSize:'0.8rem',borderRadius:'6px',cursor:'pointer',
    border:'1px solid var(--border)',background:'transparent',color:'var(--fg)'}},'+\u00a0Ligne');
  addBtn.addEventListener('click',()=>set({expePoidsRows:[...rows,{qty:'',laize:'',dev:''}]}));
  const delBtn=(rows.length>1)?h('button',{style:{padding:'0.25rem 0.65rem',fontSize:'0.8rem',borderRadius:'6px',cursor:'pointer',
    border:'1px solid var(--border)',background:'transparent',color:'var(--fg)',marginLeft:'0.4rem'}},'\u2212\u00a0Ligne'):null;
  if(delBtn)delBtn.addEventListener('click',()=>set({expePoidsRows:rows.slice(0,-1)}));

  const rowsCard=h('div',{className:'card',style:{marginBottom:'1rem'}},
    h('div',{className:'card-header',style:{display:'flex',alignItems:'center',justifyContent:'space-between'}},
      h('span',null,'Étiquettes'),
      h('div',null,resetBtn,addBtn,delBtn||null)
    ),
    h('div',{style:{overflowX:'auto',padding:'0.25rem 0.75rem 0.75rem'}},
      h('table',{className:'expe-poids-table',style:{width:'100%',borderCollapse:'collapse',fontSize:'0.88rem'}},thead,tbody)
    ),
    (()=>{
      etiqTotalEl=h('strong',null,'—');
      return h('div',{style:{padding:'0.1rem 1rem 0.75rem',textAlign:'right',fontSize:'0.88rem',opacity:0.75}},
        'Sous-total étiquettes\u00a0: ',etiqTotalEl
      );
    })()
  );

  const palInpStyle={width:'100%',padding:'0.3rem 0.5rem',borderRadius:'6px',border:'1px solid var(--border)',
    background:'var(--card)',color:'var(--fg)',fontSize:'0.85rem',boxSizing:'border-box'};
  const palBody=h('tbody',null,...palLignes.map((l,i)=>{
    const t=l.mid&&l.mid!=='autre'?palType(l.mid):null;
    const kgRef=t&&parseFloat(t.poids_palette_kg)>0?parseFloat(t.poids_palette_kg):null;
    const sel=h('select',{className:'form-sel',style:palInpStyle},
      h('option',{value:'',selected:!l.mid},S.expePaletteTypesLoading?'Chargement…':'Choisir une palette'),
      ...palTypes.map(pt=>h('option',{value:String(pt.id),selected:String(pt.id)===String(l.mid)},
        (pt.reference||'')+(pt.designation&&pt.designation!==pt.reference?' · '+pt.designation:'')
        +(parseFloat(pt.poids_palette_kg)>0?' ('+fN(parseFloat(pt.poids_palette_kg))+' kg)':''))),
      h('option',{value:'autre',selected:l.mid==='autre'},'Autre (poids saisi)')
    );
    sel.addEventListener('change',e=>{
      const lignes=S.expePoidsPalLignes.slice();
      lignes[i]={...lignes[i],mid:e.target.value};
      set({expePoidsPalLignes:lignes});
    });
    const nbEl=h('input',{type:'number',min:'0',step:'1',placeholder:'0',value:l.nb,style:palInpStyle});
    nbEl.addEventListener('input',e=>{S.expePoidsPalLignes[i].nb=e.target.value;recalc();});
    let kgCell;
    if(kgRef!=null){
      kgCell=h('span',{title:'Poids renseigné sur la référence dans MyStock',style:{fontSize:'0.85rem'}},fN(kgRef)+' kg');
    }else{
      kgCell=h('input',{type:'number',min:'0',step:'any',placeholder:t?'Non renseigné':'0',value:l.kg,style:palInpStyle,
        title:t?'Poids absent de la référence MyStock : saisir le poids, ou le renseigner dans MyStock › Matières premières':''});
      kgCell.addEventListener('input',e=>{S.expePoidsPalLignes[i].kg=e.target.value;recalc();});
    }
    const totEl=h('span',null,'—');
    palLigneEls[i]=totEl;
    const delEl=palLignes.length>1?h('button',{type:'button',title:'Retirer cette ligne','aria-label':'Retirer cette ligne',
      style:{padding:'0.15rem 0.45rem',borderRadius:'6px',cursor:'pointer',border:'1px solid var(--border)',
             background:'var(--bg)',color:'var(--muted)',fontSize:'0.85rem'},
      onClick:()=>set({expePoidsPalLignes:S.expePoidsPalLignes.filter((_,k)=>k!==i)})},'×'):null;
    return h('tr',null,
      h('td',{style:{...tdStyle,minWidth:'180px'}},sel),
      h('td',{style:{...tdStyle,width:'80px'}},nbEl),
      h('td',{style:{...tdStyle,width:'110px'}},kgCell),
      h('td',{style:{...tdStyle,textAlign:'right',opacity:0.25,fontSize:'0.85rem',whiteSpace:'nowrap'}},totEl),
      h('td',{style:{...tdStyle,width:'2rem',textAlign:'center'}},delEl)
    );
  }));
  const palAddBtn=h('button',{type:'button',style:{padding:'0.25rem 0.65rem',fontSize:'0.8rem',borderRadius:'6px',cursor:'pointer',
    border:'1px solid var(--border)',background:'var(--bg)',color:'var(--fg)'},
    onClick:()=>set({expePoidsPalLignes:[...S.expePoidsPalLignes,{mid:'',nb:'',kg:''}]})},'+ Palette');
  const palCard=h('div',{className:'card',style:{marginBottom:'1rem'}},
    h('div',{className:'card-header',style:{display:'flex',alignItems:'center',justifyContent:'space-between'}},
      h('span',null,'Palettes (optionnel)'),palAddBtn),
    h('div',{style:{overflowX:'auto',padding:'0.25rem 0.75rem 0.75rem'}},
      h('table',{className:'expe-poids-table',style:{width:'100%',borderCollapse:'collapse',fontSize:'0.88rem'}},
        h('thead',null,h('tr',null,
          h('th',{style:thStyle},'Référence palette'),
          h('th',{style:thStyle},'Nb'),
          h('th',{style:thStyle},'Poids / palette'),
          h('th',{style:{...thStyle,textAlign:'right'}},'Poids (kg)'),
          h('th',{style:thStyle},'')
        )),
        palBody)
    ),
    (()=>{
      palTotalEl=h('strong',null,'—');
      return h('div',{style:{padding:'0.1rem 1rem 0.75rem',textAlign:'right',fontSize:'0.88rem',opacity:0.75}},
        'Poids total des palettes : ',palTotalEl
      );
    })()
  );

  const totalCard=h('div',{className:'card',style:{textAlign:'center',padding:'1.5rem 1rem',
    background:'var(--accent)',color:'#fff',borderRadius:'12px',marginBottom:'0.5rem'}},
    h('div',{style:{fontSize:'0.78rem',letterSpacing:'0.08em',opacity:0.85,marginBottom:'0.4rem'}},'POIDS TOTAL ESTIMÉ'),
    (()=>{
      grandTotalEl=h('div',{style:{fontSize:'2.4rem',fontWeight:'700',letterSpacing:'-1px',lineHeight:1.1}},'—');
      grandPalPartEl=h('div',{style:{fontSize:'0.8rem',opacity:0.8,marginTop:'0.35rem'}},'');
      return h('div',null,grandTotalEl,grandPalPartEl);
    })()
  );

  const root=h('div',{style:{maxWidth:'680px'}},
    h('p',{style:{opacity:0.55,fontSize:'0.82rem',marginBottom:'1.25rem',fontStyle:'italic'}},
      'Formule\u00a0: Qté\u2009(mille)\u2009×\u2009Laize\u2009×\u2009Développé\u2009×\u2009Coeff\u2009×\u2009Grammage\u2009/\u20091\u202f000\u202f000'),
    paramCard,rowsCard,palCard,totalCard
  );
  // Initial calc after DOM is built
  queueMicrotask(recalc);
  return root;
}

function expeParisDayISO(){
  try{return new Date().toLocaleDateString('sv-SE',{timeZone:'Europe/Paris'});}
  catch(e){const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');}
}
async function loadExpePaletteTypes(){
  if(S.app!=='expe')return;
  if(S.expePaletteTypesLoading) return;
  if((S.expePaletteTypes||[]).length) return;
  set({expePaletteTypesLoading:true});
  try{
    const rows=await api('/api/expe/matieres-palettes');
    set({expePaletteTypes:Array.isArray(rows)?rows:[],expePaletteTypesLoading:false});
  }catch(e){
    set({expePaletteTypesLoading:false});
  }
}
function expePaletteTypeLabel(row){
  if(!row) return '—';
  if((row.type_colis||'').trim().toLowerCase()==='vrac') return 'Vrac';
  if(row.type_palette_label) return row.type_palette_label;
  const id=row.type_palette_matiere_id;
  if(id==null||id==='') return '—';
  const items=S.expePaletteTypes||[];
  const m=items.find(x=>String(x.id)===String(id));
  if(!m) return '—';
  return (m.reference||'').trim() || '—';
}
// Le planning de production connaît la contrainte transport ; MyExpé se
// contente de la dire. Réserver reste possible : une date de fin de production
// est une prévision, on ne bloque pas une expédition sur une prévision.
function expeAvertirTransport(rep){
  try{
    const av=rep&&rep.avertissements;
    if(!av||!av.length) return;
    av.forEach(m=>toast(m,'error'));
  }catch(e){}
}
// Ouverture directe d'un départ depuis le camion du planning : /expe?depart=<id>
let _expeDepartOuvertParUrl=false;
function _expeOuvrirDepartDepuisUrl(){
  if(_expeDepartOuvertParUrl) return;
  let id=0;
  try{ id=Number(new URLSearchParams(location.search).get('depart')||0); }catch(e){ return; }
  if(!id) return;
  const row=(S.expeDepartList||[]).find(r=>Number(r.id)===id);
  if(!row) return;
  _expeDepartOuvertParUrl=true;
  expeOpenDepartModal(row,'edit');
}

// Widget d'accueil (mysifa_blocs.js) : rafraîchir les départs programmés
// sans recharger toute la page MyExpé chaque minute.
window.mysifaBlocsRafraichir=function(){
  if(S.expeTab==='suivi_departs'&&(S.expeDepartSubTab||'jour')==='jour')return loadExpeDepartJour();
  location.reload();
};

async function loadExpeDepartJour(){
  if(S.app!=='expe')return;
  void loadExpePaletteTypes();
  if(_expeJourInflight)return await _expeJourInflight;
  _expeJourInflight=(async()=>{
    set({expeDepartLoading:true});
    try{
      const rows=await api('/api/expe/departs/jour');
      set({expeDepartList:Array.isArray(rows)?rows:[],expeDepartLoading:false});
      _expeOuvrirDepartDepuisUrl();
    }catch(e){
      set({expeDepartLoading:false});
      toast(e.message||'Chargement impossible','error');
    }
  })();
  try{return await _expeJourInflight;}finally{_expeJourInflight=null;}
}
async function loadExpeDepartHistorique(resetPage){
  if(S.app!=='expe')return;
  void loadExpePaletteTypes();
  if(resetPage) S.expeDepartHistPage=1;
  // Préserver le focus/caret de la searchbar pendant les re-renders (chargement + résultats)
  const qEl = document.getElementById('expe-hist-search');
  const hadFocus = !!(qEl && document.activeElement === qEl);
  const caret = (hadFocus && typeof qEl.selectionStart === 'number') ? [qEl.selectionStart, qEl.selectionEnd] : null;

  set({expeDepartHistLoading:true});
  try{
    const qq=(S.expeDepartHistQ||'').trim();
    const page=S.expeDepartHistPage||1;
    const data=await api('/api/expe/departs/historique?q='+encodeURIComponent(qq)+'&page='+page+'&limit=50');
    const rows=Array.isArray(data)?data:(data&&data.rows)||[];
    set({
      expeDepartHist:rows,
      expeDepartHistTotal:data&&data.total!=null?data.total:rows.length,
      expeDepartHistPage:data&&data.page!=null?data.page:page,
      expeDepartHistPages:data&&data.pages!=null?data.pages:1,
      expeDepartHistLoading:false
    });
  }catch(e){
    set({expeDepartHistLoading:false});
    toast(e.message||'Chargement impossible','error');
  }
  if(hadFocus){
    requestAnimationFrame(()=>{
      const ne = document.getElementById('expe-hist-search');
      if(!ne) return;
      try{
        ne.focus();
        if(caret){
          const a=Math.min(caret[0]!=null?caret[0]:0, ne.value.length);
          const b=Math.min(caret[1]!=null?caret[1]:a, ne.value.length);
          ne.setSelectionRange(a,b);
        }
      }catch(e){}
    });
  }
}
function scheduleExpeHistSearch(){
  if(_expeHistSearchT)clearTimeout(_expeHistSearchT);
  _expeHistSearchT=setTimeout(()=>{loadExpeDepartHistorique(true);},380);
}
function expeHistChangePage(delta){
  const pages=S.expeDepartHistPages||1;
  const next=(S.expeDepartHistPage||1)+delta;
  if(next<1||next>pages)return;
  S.expeDepartHistPage=next;
  void loadExpeDepartHistorique();
}
async function expeValiderDepart(id){
  try{
    await api('/api/expe/departs/'+id+'/valider',{method:'POST'});
    toast('Départ validé — entrée dans l\'historique');
    await loadExpeDepartJour();
  }catch(e){toast(e.message||'Validation impossible','error');}
}
async function expeInvaliderDepart(id){
  if(!confirm('Remettre ce départ dans le suivi du jour ?\n\nIl disparaîtra de l\'historique et pourra être modifié ou validé à nouveau.')) return;
  try{
    await api('/api/expe/departs/'+id+'/invalider',{method:'POST'});
    toast('Départ remis dans le suivi du jour');
    await loadExpeDepartHistorique();
    if((S.expeDepartSubTab||'jour')==='jour') await loadExpeDepartJour();
  }catch(e){toast(e.message||'Action impossible','error');}
}

function expeOpenDepartModal(prefill, mode){
  const dayVal=(S.expeDepartJourDate&&String(S.expeDepartJourDate).trim())||expeParisDayISO();
  const src = prefill || {};
  const srcDate = (src.date_enlevement||'') ? String(src.date_enlevement).slice(0,10) : '';
  void loadExpePaletteTypes();
  // En édition ou duplication : onglet manuel direct ; nouveau départ : onglet picker dossier
  const isEdit = !!(mode==='edit' && src && src.id);
  const initialTab = (mode==='new' && !prefill) ? 'dossier' : 'manuel';
  // Départ multi-types : la première ligne alimente les champs habituels, les
  // suivantes les lignes « type de palette » ajoutées sous le colisage.
  const palLignes = (Array.isArray(src.palettes) && src.palettes.length>1) ? src.palettes : null;
  const _nbStr = v => (v!=null && v!=='') ? String(v) : '';
  S.expeDepartPickerRattachOnly = false;
  // Un depart qu'on ouvre ne herite pas des cases cochees pour le precedent.
  S.expeDepartRattachEnAttente = null;
  S.expeDepartRattachLignes = {};
  // Documents : ceux du départ en modification, aucun en création ou en
  // duplication (un BL ne se recopie pas d'un départ à l'autre).
  S.expeDepartDocs = isEdit ? (Array.isArray(src.documents) ? src.documents.slice() : []) : [];
  S.expeDepartDocsEnAttente = [];
  S.expeDepartDocsModifies = false;
  if(isEdit) void expeChargerRattachements(src.id);
  if(isEdit) void expeModalDocsCharger(src.id);
  if(initialTab==='dossier'){
    void loadExpeDepartDossiers();
  }
  set({
    expeDepartModalOpen:true,
    expeDepartEditId: isEdit ? src.id : null,
    expeDepartFormTab: initialTab,
    expeDepartDossierQuery:'',
    expeDepartDossierHi:-1,
    expeDepartForm:{
      date_enlevement: srcDate || dayVal,
      affreteurs: src.affreteurs||'',
      transporteur: src.transporteur||'',
      client: src.client||'',
      code_postal_destination: src.code_postal_destination||'',
      ref_sifa: src.ref_sifa||'',
      arc: src.arc||'',
      no_cde_transport: src.no_cde_transport||'',
      no_bl: src.no_bl||'',
      type_palette_matiere_id: palLignes ? String(palLignes[0].type_palette_matiere_id)
        : (src.type_colis||'').trim().toLowerCase()==='vrac'
        ? '__vrac__'
        : (src.type_palette_matiere_id!=null && src.type_palette_matiere_id!=='')
          ? String(src.type_palette_matiere_id) : '',
      nb_palette: palLignes ? _nbStr(palLignes[0].nb_palette) : _nbStr(src.nb_palette),
      palettes_extra: palLignes ? palLignes.slice(1).map(l=>({
        type_palette_matiere_id:String(l.type_palette_matiere_id),
        nb_palette:_nbStr(l.nb_palette)})) : [],
      // Un départ lu sans son détail de colisage ne doit pas l'effacer.
      palettes_charges: (!isEdit || Array.isArray(src.palettes)) ? 1 : 0,
      poids_total_kg: (src.poids_total_kg!=null && src.poids_total_kg!=='') ? String(src.poids_total_kg) : '',
      date_livraison: (src.date_livraison||'') ? String(src.date_livraison).slice(0,10) : '',
      date_chargement: (src.date_chargement||'') ? String(src.date_chargement).slice(0,10) : '',
      planning_entry_id: (src.planning_entry_id!=null && src.planning_entry_id!=='') ? String(src.planning_entry_id) : '',
      dossiers: Array.isArray(src.dossiers) ? src.dossiers.slice() : [],
      dossier_ref: src.planning_dossier_ref || src.planning_numero_of || '',
      fsc_requis: src.fsc_requis ? 1 : 0,
      fsc_type_requis: src.fsc_type_requis || '',
      sans_dossier: src.sans_dossier ? 1 : 0,
      sans_dossier_motif: src.sans_dossier_motif || '',
      sans_dossier_note: src.sans_dossier_note || '',
      palette_europe: src.palette_europe ? 1 : 0,
      rdv_transporteur: Number(src.rdv_transporteur) ? 1 : 0,
    }
  });
}
function expeCloseDepartModal(){
  S.expeDepartRattachEnAttente = null;
  S.expeDepartRattachLignes = {};
  S.expeDepartDocsEnAttente = [];
  // Des documents ont été joints ou retirés : la liste derrière se met à jour.
  if(S.expeDepartDocsModifies){
    S.expeDepartDocsModifies = false;
    setTimeout(()=>void expeDepartDocsRecharger(),0);
  }
  set({expeDepartModalOpen:false, expeDepartEditId:null, expeDepartFormTab:'dossier',
       expeDepartPickerRattachOnly:false});
}

// ── Rattachements RVGI d'un depart ──────────────────────────────────────────
//
// Deux choses a tenir, et elles ne se confondent pas :
//
// 1. Ce qui est rattache MAINTENANT, par nature de piece. Le selecteur
//    REMPLACE la selection a chaque validation : sans cette memoire, ajouter
//    un deuxieme ARC effacerait le premier, et le champ afficherait deux
//    numeros la ou la base n'en porterait plus qu'un.
// 2. Ce qui attend un id. Un depart en creation n'existe pas encore cote
//    serveur : le selecteur rend sa selection a l'ecran, qui la pose apres
//    l'enregistrement. Les BL et les lignes de commande sont deux
//    enregistrements distincts, donc deux tiroirs — un seul ferait que cocher
//    un ARC effacerait le BL coche trois secondes plus tot.
function expeNoterRattach(piece, res){
  const lignes = (res && res.lignes) || [];
  const cache = S.expeDepartRattachLignes || {};
  cache[piece] = lignes.map(l=>({numero:l.numero, ligne:l.ligne, qte:l.qte,
                                 vu_qte:l.vu_qte, vu_article:l.vu_article,
                                 vu_client:l.vu_client}));
  S.expeDepartRattachLignes = cache;
  if(!(res && res.enregistre)){
    const att = S.expeDepartRattachEnAttente || {};
    att[piece] = {lignes:lignes, etat:(res && res.etat) || null};
    S.expeDepartRattachEnAttente = att;
  }
}

function expeRattachInitial(piece){
  return (S.expeDepartRattachLignes || {})[piece] || [];
}

// A l'ouverture d'un depart existant : ce que la base porte deja, pour que le
// selecteur le rende coche. Un echec est silencieux — le resume sous le champ
// dira ce qui manque, et la saisie ne doit pas s'arreter pour autant.
async function expeChargerRattachements(departId){
  S.expeDepartRattachLignes = {};
  if(!departId) return;
  try{
    const r = await api('/api/rvgi/rattachements/depart/'+encodeURIComponent(departId));
    const out = {};
    (r.rattachements||[]).forEach(x=>{
      (out[x.piece] = out[x.piece] || []).push({
        numero:x.numero, ligne:x.ligne, qte:x.qte,
        vu_qte:x.vu_qte, vu_article:x.vu_article, vu_client:x.vu_client});
    });
    S.expeDepartRattachLignes = out;
  }catch(e){}
}

// Charge la liste des dossiers disponibles pour le picker MyExpé
async function loadExpeDepartDossiers(force){
  if(S.expeDepartDossiersLoading) return;
  if(!force && (S.expeDepartDossiers||[]).length) return;
  set({expeDepartDossiersLoading:true});
  try{
    const data = await api('/api/expe/dossiers-disponibles');
    const list = (data && Array.isArray(data.dossiers)) ? data.dossiers : [];
    set({expeDepartDossiers:list, expeDepartDossiersLoading:false});
  }catch(e){
    set({expeDepartDossiersLoading:false});
    toast(e.message||'Chargement des dossiers impossible','error');
  }
}

// Filtre + tri pour le picker (recherche libre)
function _expeFilterDossiers(q){
  const list = S.expeDepartDossiers || [];
  const term = (q||'').trim().toLowerCase();
  if(!term) return list.slice();
  const norm = s => String(s||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
  const lqNorm = norm(term);
  return list.filter(d=>{
    const fields = [
      d.reference, d.client, d.ref_produit, d.description,
      d.numero_of, d.machine_nom, d.date_livraison,
    ];
    return fields.some(f=>{
      if(f==null||f==='') return false;
      const s = String(f).toLowerCase();
      return s.includes(term) || norm(s).includes(lqNorm);
    });
  });
}

// Au clic sur un dossier : pré-remplit le form et bascule onglet "Saisie manuelle"
function expeSelectDossier(d){
  if(!d) return;
  const f = S.expeDepartForm || {};
  // Deux usages du même picker, et ils ne doivent pas se confondre :
  //
  //   création    → le dossier PRÉREMPLIT le départ (ARC, client, réf produit,
  //                 livraison). C'est le gain de saisie.
  //   rattachement→ on relie un départ DÉJÀ saisi à son dossier, sans rien
  //                 écraser. Écraser ici reviendrait à réécrire un ARC ou un
  //                 client déjà validés pour la seule raison qu'on répare un
  //                 lien de traçabilité — inacceptable sur de l'historique.
  const rattachSeul = !!S.expeDepartPickerRattachOnly;
  if(!rattachSeul){
    // ARC = pe.reference (numéro de dossier). On surcharge toujours.
    f.arc = d.reference || f.arc || '';
    f.client = d.client || f.client || '';
    f.ref_sifa = d.ref_produit || f.ref_sifa || '';
    f.date_livraison = (d.date_livraison||'').slice(0,10) || f.date_livraison || '';
  }
  // On AJOUTE à la liste : un départ peut couvrir plusieurs OF, et le cas est
  // courant (consolidation de commandes, OF scindé en lignes). Remplacer
  // silencieusement le dossier précédent ferait disparaître une ligne de la
  // chaîne de contrôle sans que personne ne le voie.
  const liste = Array.isArray(f.dossiers) ? f.dossiers.slice() : [];
  if(!liste.some(x=>String(x.planning_entry_id)===String(d.id))){
    liste.push({planning_entry_id:d.id, reference:(d.reference||d.numero_of||''),
                fsc_requis:d.fsc_requis?1:0, fsc_type_requis:d.fsc_type_requis||''});
  }
  f.dossiers = liste;
  f.planning_entry_id = liste.length ? String(liste[0].planning_entry_id) : '';
  f.dossier_ref = liste.length ? (liste[0].reference||'') : '';
  // Le dossier prime : une déclaration « non lié à une production » devient
  // sans objet dès qu'un dossier est désigné.
  f.sans_dossier = 0; f.sans_dossier_motif = ''; f.sans_dossier_note = '';
  f.fsc_requis = d.fsc_requis ? 1 : 0;
  f.fsc_type_requis = d.fsc_type_requis || '';
  if(rattachSeul){
    set({expeDepartForm:f, expeDepartFormTab:'manuel', expeDepartPickerRattachOnly:false});
    toast('Dossier '+(d.reference||d.numero_of||'')+' rattaché ('+liste.length+' au total)');
    return;
  }
  // Estimation nb palettes via fiche technique si dispo (cartons sol × hauteur ÷ ratio)
  // Si pas de donnée fiche : laisser vide pour saisie manuelle
  if(!f.nb_palette){
    const nSol = parseFloat(d.ft_palette_nb_cartons_sol || d.ft_nb_au_sol || 0);
    const nHaut = parseFloat(d.ft_palette_nb_cartons_hauteur || d.ft_nb_etage || 0);
    if(nSol > 0 && nHaut > 0){
      // Fiche technique donne 1 palette ; quantité réelle dépend de l'OF
      f.nb_palette = '1';
    }
  }
  // type_palette : si fiche technique donne palette_type connu, essayer de matcher la réf MyStock
  if(!f.type_palette_matiere_id && d.ft_palette_type){
    const pt = String(d.ft_palette_type||'').toLowerCase().trim();
    const items = S.expePaletteTypes || [];
    const match = items.find(m=>{
      const ref = String(m.reference||'').toLowerCase();
      const des = String(m.designation||'').toLowerCase();
      return pt && (ref.includes(pt) || des.includes(pt) || pt.includes(ref));
    });
    if(match){
      f.type_palette_matiere_id = String(match.id);
      if(match.is_europe) f.palette_europe = 1;
    }
  }
  set({expeDepartForm:f, expeDepartFormTab:'manuel'});
  toast('Champs préremplis depuis le dossier '+(d.reference||''));
}

// Recherche dans le picker — re-render incrémental sans reconstruire la searchbar
function _expeRefreshDossierPickerList(){
  const list = document.getElementById('expe-picker-list-inner');
  if(!list) return;
  list.innerHTML = '';
  _expeBuildDossierPickerItems(S.expeDepartDossierQuery).forEach(el=>list.appendChild(el));
}

function _expeBuildDossierPickerItems(q){
  const filtered = _expeFilterDossiers(q);
  if(!filtered.length){
    const empty = document.createElement('div');
    empty.className = 'expe-picker-empty';
    empty.textContent = q ? ('Aucun résultat pour « '+q+' »')
                          : (S.expeDepartDossiersLoading ? 'Chargement…' : 'Aucun dossier disponible');
    return [empty];
  }
  const sectionLabel = (sec)=>{
    if(sec==='en_cours') return 'En cours';
    if(sec==='prochain') return 'Prochain en attente';
    if(sec==='termine_recent') return 'Récemment terminés';
    return 'Autres dossiers';
  };
  const sectionOrder = ['en_cours','prochain','termine_recent','autre'];
  // Regrouper par section uniquement si pas de recherche active
  const groups = {};
  filtered.forEach(d=>{
    const k = d.displayed_section || 'autre';
    (groups[k] = groups[k]||[]).push(d);
  });
  const els = [];
  sectionOrder.forEach(sec=>{
    const arr = groups[sec];
    if(!arr || !arr.length) return;
    if(!q){
      const lbl = document.createElement('div');
      lbl.className = 'expe-picker-section';
      lbl.textContent = sectionLabel(sec);
      els.push(lbl);
    }
    arr.forEach(d=>{
      const dossierBlocked = d.departs_count && d.departs_count > 0;
      const ref = d.reference || '—';
      const client = d.client || 'Client non renseigné';
      const refProd = d.ref_produit || d.description || '';
      const livr = d.date_livraison ? d.date_livraison.slice(0,10) : '';
      const wrap = document.createElement('div');
      wrap.className = 'expe-picker-item'+(sec==='en_cours'?' expe-picker-item--active':'');
      wrap.onclick = ()=>expeSelectDossier(d);
      const line1 = document.createElement('div');
      line1.className = 'expe-picker-line1';
      line1.innerHTML = '<span class="expe-picker-ref">'+escHtml(ref)+'</span>'
                     + '<span class="expe-picker-sep">·</span>'
                     + '<span class="expe-picker-client">'+escHtml(client)+'</span>'
                     + expeFscBadgeHtml(d);
      wrap.appendChild(line1);
      const line2 = document.createElement('div');
      line2.className = 'expe-picker-line2';
      const parts = [];
      if(refProd) parts.push(escHtml(refProd));
      if(d.machine_nom) parts.push(escHtml(d.machine_nom));
      if(livr) parts.push('Livr. '+escHtml(livr));
      line2.innerHTML = parts.join('  ·  ');
      if(parts.length) wrap.appendChild(line2);
      const meta = document.createElement('div');
      meta.className = 'expe-picker-meta';
      const statutLbl = d.statut==='en_cours'?'En cours'
                      : d.statut==='termine'?'Terminé'
                      : d.statut==='attente'?'En attente':(d.statut||'');
      meta.innerHTML = '<span class="expe-picker-statut expe-picker-statut--'+escAttr(d.statut||'')+'">'+escHtml(statutLbl)+'</span>'
                     + (dossierBlocked ? '<span class="expe-picker-warn">Déjà expédié ('+d.departs_count+')</span>' : '');
      wrap.appendChild(meta);
      els.push(wrap);
    });
  });
  return els;
}

function renderExpeDepartModal(){
  if(!S.expeDepartModalOpen) return null;
  const dayVal=(S.expeDepartJourDate&&String(S.expeDepartJourDate).trim())||expeParisDayISO();
  const f=S.expeDepartForm||{};
  const isEdit = !!S.expeDepartEditId;
  const formTab = S.expeDepartFormTab || (isEdit ? 'manuel' : 'dossier');

  function mk(label,key,type,ph){
    const i=h('input',{type:type||'text',placeholder:ph||'',value:(f[key]!=null?String(f[key]):''),name:key});
    i.addEventListener('input',e=>{S.expeDepartForm[key]=e.target.value; expeScheduleSaveLocal();});
    return h('div',{className:'expe-field'},h('label',null,label),i);
  }

  // ── N° BL : le champ cherche dans RVGI pendant qu'on le tape ─────────────
  // Un départ peut porter plusieurs BL — c'est déjà le cas dans les données,
  // écrit « 9938763 + 9938764 » à la main. Ici, taper le numéro le rattache
  // pour de vrai. Et comme le départ connaît son dossier, RVGI sait déjà
  // quels BL livrent ses commandes : ce sont eux qui remontent en premier.
  const blInput=h('input',{type:'text',name:'no_bl',
                           placeholder:'Tape un n° de BL, de commande, un client…',
                           value:(f.no_bl!=null?String(f.no_bl):'')});
  blInput.addEventListener('input',e=>{S.expeDepartForm.no_bl=e.target.value; expeScheduleSaveLocal();});
  const blResume=h('div',{className:'mrp-res'});
  const blField=h('div',{className:'expe-field'},h('label',null,'N° BL'),blInput,blResume);

  if(window.MysRvgiPicker){
    MysRvgiPicker.attacher(blInput,{
      mode:'livraison', objet:'depart',
      objetId:()=>S.expeDepartEditId?Number(S.expeDepartEditId):null,
      dossierId:()=>S.expeDepartForm&&S.expeDepartForm.planning_entry_id
        ?Number(S.expeDepartForm.planning_entry_id):null,
      initial:()=>expeRattachInitial('livraison'),
      remplir:false,   // c'est nous qui composons « 9938763 + 9938764 »
      onChange:(res)=>{
        expeNoterRattach('livraison',res);
        // Le champ reste la vitrine, dans la forme que l'équipe écrit déjà.
        // Il REFLÈTE la sélection au lieu de s'y ajouter : décocher un BL doit
        // se voir ici aussi, sinon le champ affiche un numéro que la base ne
        // porte plus.
        const nums=[];
        (res.lignes||[]).forEach(l=>{
          const n=String(l.numero||'').trim();
          if(n&&nums.indexOf(n)<0)nums.push(n);
        });
        if(nums.length){
          blInput.value=nums.join(' + ');
          S.expeDepartForm.no_bl=blInput.value;
          expeScheduleSaveLocal();
        }
        if(res.enregistre){
          MysRvgiPicker.resume(blResume,'depart',Number(S.expeDepartEditId),'livraison');
        }else{
          blResume.className='mrp-res';
          blResume.innerHTML=nums.length
            ? '<span class="e partiel">à enregistrer</span><span>'+nums.length+
              ' BL — rattaché'+(nums.length>1?'s':'')+' à l\'enregistrement du départ</span>'
            : '<span class="e a_rattacher">à rattacher</span><span>BL introuvable dans le miroir</span>';
        }
      },
      onErreur:(e)=>toast(e.message||'Rattachement impossible','error')
    });
    if(S.expeDepartEditId){
      setTimeout(()=>MysRvgiPicker.resume(blResume,'depart',Number(S.expeDepartEditId),'livraison'),0);
    }
  }

  // ── ARC : les lignes de commande que ce depart emporte ───────────────────
  //
  // Un depart couvre rarement une commande entiere et une seule. L'equipe
  // ecrivait donc « 9932128 + 9932131 » a la main dans ce champ, sans que rien
  // ne relie ces numeros a quoi que ce soit. Le champ coche desormais les
  // lignes pour de vrai — meme geste que le N° BL juste au-dessus, meme
  // sequence que la saisie : les dossiers de prod, puis le BL, puis les ARC.
  //
  // Rattacher une ligne de commande a un depart ne dit PAS qu'elle est
  // produite : ca dit qu'elle part. Le serveur range ces rattachements a part,
  // et la tuile « lignes sans dossier » de MyERP continue de les compter.
  //
  // La commande sait deja chez qui la marchandise part et quand elle est
  // attendue. Le retaper est une source d'erreur, et une erreur de code postal
  // se paie en livraison. Regle unique : on ne remplit QUE ce qui est vide.
  // Ecraser une saisie manuelle serait pire que ne rien faire — l'expediteur a
  // parfois une bonne raison de deroger a l'adresse de la commande.
  const clientField=mk('Client','client');
  const cpField=mk('Code postal / destination','code_postal_destination');
  const livField=mk('Date livraison (prévue)','date_livraison','date');
  const chargField=mk('Date de chargement','date_chargement','date');

  function _arcRemplir(champ,cle,valeur){
    const inp=champ.querySelector('input');
    if(!inp||!valeur)return false;
    if(String(inp.value||'').trim())return false;
    inp.value=valeur;
    S.expeDepartForm[cle]=valeur;
    return true;
  }
  function _arcDateFr(iso){
    const s=String(iso||'').slice(0,10);
    if(s.length!==10)return s;
    return s.slice(8,10)+'/'+s.slice(5,7)+'/'+s.slice(0,4);
  }

  const arcInput=h('input',{type:'text',name:'arc',
    placeholder:'N° de commande — coche les lignes, complète le reste',
    value:(f.arc!=null?String(f.arc):'')});
  const arcResume=h('div',{className:'expe-arc-res'});
  const arcRatt=h('div',{className:'mrp-res'});
  let _arcTimer=null;
  let _arcDernier=null;

  // Le champ peut porter « 9932128 + 9932131 » : le preremplissage client /
  // destination se fait sur la PREMIERE commande, la seule dont on soit sur
  // qu'elle decrive la livraison. Les suivantes ne redemandent rien — deux
  // commandes d'un meme camion vont au meme endroit, sinon ce ne serait pas
  // le meme camion.
  function _arcPremier(){
    const m=String(S.expeDepartForm.arc||'').match(/[0-9]{3,}/);
    return m?m[0]:'';
  }

  async function arcChercher(){
    const num=_arcPremier();
    if(num===_arcDernier)return;
    _arcDernier=num;
    arcResume.className='expe-arc-res';
    if(!num){arcResume.textContent='';return;}
    arcResume.textContent='Recherche dans l\'ERP…';
    let d=null;
    try{
      d=await api('/api/rvgi/commande?numero='+encodeURIComponent(num));
    }catch(e){
      arcResume.className='expe-arc-res muet';
      arcResume.textContent='ERP injoignable — saisie manuelle.';
      return;
    }
    if(!d||!d.trouve||!d.commande){
      arcResume.className='expe-arc-res muet';
      arcResume.textContent=(d&&d.miroir===false)
        ?'ERP indisponible — saisie manuelle.'
        :'Commande inconnue dans l\'ERP — saisie manuelle.';
      return;
    }
    const cde=d.commande;
    const remplis=[];
    if(_arcRemplir(clientField,'client',cde.client))remplis.push('client');
    if(_arcRemplir(cpField,'code_postal_destination',cde.code_postal))remplis.push('code postal');
    if(_arcRemplir(livField,'date_livraison',cde.date_livraison))remplis.push('date de livraison');
    expeScheduleSaveLocal();
    // Le resume ne repete pas ce qui est deja a l'ecran : le numero est dans le
    // champ juste au-dessus, la date vient d'etre recopiee dans son champ. Il
    // sert a confirmer qu'on a bien la bonne commande, pas a la recopier.
    const tete=[cde.client].filter(Boolean);
    if(cde.code_postal)tete.push(cde.code_postal+(cde.ville?(' '+cde.ville):''));
    if(cde.soldee)tete.push('commande soldée');
    arcResume.className='expe-arc-res trouve';
    arcResume.innerHTML='';
    arcResume.appendChild(h('div',{className:'expe-arc-res-tete'},tete.join(' · ')));
    arcResume.appendChild(h('div',{className:'expe-arc-res-pied'},
      remplis.length
        ?('Complété automatiquement : '+remplis.join(', ')+'.')
        :'Rien complété — les champs étaient déjà renseignés.'));
  }

  arcInput.addEventListener('input',e=>{
    S.expeDepartForm.arc=e.target.value;
    expeScheduleSaveLocal();
    if(_arcTimer)clearTimeout(_arcTimer);
    _arcTimer=setTimeout(()=>void arcChercher(),450);
  });
  arcInput.addEventListener('blur',()=>{
    if(_arcTimer)clearTimeout(_arcTimer);
    void arcChercher();
  });
  const arcField=h('div',{className:'expe-field'},
    h('label',null,'ARC (lignes de commande)'),arcInput,arcResume,arcRatt);

  if(window.MysRvgiPicker){
    MysRvgiPicker.attacher(arcInput,{
      mode:'commande', objet:'depart',
      objetId:()=>S.expeDepartEditId?Number(S.expeDepartEditId):null,
      // Les dossiers deja rattaches au depart : leurs commandes remontent en
      // tete du selecteur, sans etre cochees. Ce qui monte reellement dans le
      // camion, c'est l'expediteur qui le sait.
      dossiers:()=>(Array.isArray(S.expeDepartForm.dossiers)?S.expeDepartForm.dossiers:[])
                     .map(x=>Number(x.planning_entry_id)).filter(Boolean),
      initial:()=>expeRattachInitial('commande'),
      remplir:false,   // c'est nous qui composons « 9932128 + 9932131 »
      onChange:(res)=>{
        expeNoterRattach('commande',res);
        const nums=[];
        (res.lignes||[]).forEach(l=>{
          const n=String(l.numero||'').trim();
          if(n&&nums.indexOf(n)<0)nums.push(n);
        });
        if(nums.length){
          // Le champ reste la vitrine, dans la forme que l'equipe ecrit deja.
          // Remplacement et non ajout : le selecteur envoie l'etat voulu, et
          // decocher une ligne doit se voir ici aussi.
          arcInput.value=nums.join(' + ');
          S.expeDepartForm.arc=arcInput.value;
          expeScheduleSaveLocal();
          _arcDernier=null;
          void arcChercher();
        }
        if(res.enregistre){
          MysRvgiPicker.resume(arcRatt,'depart',Number(S.expeDepartEditId),'commande');
        }else{
          const n=(res.lignes||[]).length;
          arcRatt.className='mrp-res';
          arcRatt.innerHTML=n
            ? '<span class="e partiel">à enregistrer</span><span>'+n+
              ' ligne'+(n>1?'s':'')+' de commande — rattachée'+(n>1?'s':'')+
              ' à l\'enregistrement du départ</span>'
            : '<span class="e a_rattacher">à rattacher</span><span>commande introuvable dans le miroir</span>';
        }
      },
      onErreur:(e)=>toast(e.message||'Rattachement impossible','error')
    });
    if(S.expeDepartEditId){
      setTimeout(()=>MysRvgiPicker.resume(arcRatt,'depart',Number(S.expeDepartEditId),'commande'),0);
    }
  }

  const paletteItems=S.expePaletteTypes||[];
  const palSel=h('select',{name:'type_palette_matiere_id'});
  palSel.appendChild(h('option',{value:''},'— Sélectionner —'));
  paletteItems.forEach(m=>{
    const lbl=(m.reference||'').trim()||('Réf. #'+m.id);
    const opt=h('option',{value:String(m.id)},lbl);
    if(String(f.type_palette_matiere_id||'')===String(m.id)) opt.selected=true;
    palSel.appendChild(opt);
  });
  const vracOpt=h('option',{value:'__vrac__'},'Vrac');
  if(f.type_palette_matiere_id==='__vrac__') vracOpt.selected=true;
  palSel.appendChild(vracOpt);
  // Le suivi de retour n'a de sens que pour une palette consignée. Sur un
  // type Europe on le coche d'office — c'est le cas normal, et l'oubli de la
  // case était la première cause de palettes non réclamées ; sur tout autre
  // type la question ne se pose pas, donc la case disparaît.
  function _palEstEurope(idVal){
    if(String(idVal||'')==='__vrac__') return false;
    const m=(S.expePaletteTypes||[]).find(x=>String(x.id)===String(idVal||''));
    return !!(m && Number(m.is_europe));
  }
  // Lot mixte (Europe + perdues…) : une seule ligne Europe suffit à suivre
  // le retour — le serveur ne comptera que la part Europe.
  function _palAucuneEurope(){
    const fm=S.expeDepartForm||{};
    const ids=[fm.type_palette_matiere_id]
      .concat((fm.palettes_extra||[]).map(l=>l.type_palette_matiere_id));
    return !ids.some(_palEstEurope);
  }
  palSel.addEventListener('change',e=>{
    S.expeDepartForm.type_palette_matiere_id=e.target.value;
    if(e.target.value==='__vrac__') S.expeDepartForm.palettes_extra=[];
    S.expeDepartForm.palette_europe = _palAucuneEurope() ? 0 : 1;
    expeScheduleSaveLocal();
    render();
  });
  const estEurope = !_palAucuneEurope();
  const palField=h('div',{className:'expe-field'},
    h('label',null,'Type de palette'),
    palSel
  );
  if(!paletteItems.length && S.expePaletteTypesLoading){
    palField.appendChild(h('div',{style:{fontSize:'12px',color:'var(--muted)',marginTop:'4px'}},'Chargement des références…'));
  }else if(!paletteItems.length){
    palField.appendChild(h('div',{style:{fontSize:'12px',color:'var(--muted)',marginTop:'4px'}},
      'Aucune référence palette active (MyStock > Matières premières).'));
  }

  // ── Colisage multi-types ─────────────────────────────────────
  // Un lot part souvent sur des palettes Europe ET des palettes perdues. Chaque
  // type ajouté est une ligne « type + nombre » ; le nombre total du départ est
  // la somme des lignes.
  const extras = Array.isArray(f.palettes_extra) ? f.palettes_extra : [];
  const estVrac = String(f.type_palette_matiere_id||'')==='__vrac__';
  const _palNum = v => { const n=parseFloat(String(v==null?'':v).replace(',','.')); return isNaN(n)?0:n; };
  const _palFmt = n => String(Math.round(n*100)/100).replace('.',',');
  const palTotalNote = h('span',{className:'expe-pal-total'});
  function majPalTotal(){
    const fm=S.expeDepartForm||{};
    const tot=_palNum(fm.nb_palette)+(fm.palettes_extra||[]).reduce((a,l)=>a+_palNum(l.nb_palette),0);
    palTotalNote.textContent = (fm.palettes_extra||[]).length
      ? 'Total : '+_palFmt(tot)+' palette'+(tot>1?'s':'') : '';
  }
  const extraFields = [];
  extras.forEach((l,idx)=>{
    const sel=h('select',{name:'type_palette_extra_'+idx});
    sel.appendChild(h('option',{value:''},'— Sélectionner —'));
    paletteItems.forEach(m=>{
      const opt=h('option',{value:String(m.id)},(m.reference||'').trim()||('Réf. #'+m.id));
      if(String(l.type_palette_matiere_id||'')===String(m.id)) opt.selected=true;
      sel.appendChild(opt);
    });
    sel.addEventListener('change',e=>{
      S.expeDepartForm.palettes_extra[idx].type_palette_matiere_id=e.target.value;
      S.expeDepartForm.palette_europe = _palAucuneEurope() ? 0 : 1;
      expeScheduleSaveLocal();
      render();
    });
    const nb=h('input',{type:'number',min:'0',step:'1',placeholder:'ex: 2',
      value:(l.nb_palette!=null?String(l.nb_palette):''),name:'nb_palette_extra_'+idx});
    nb.addEventListener('input',e=>{
      S.expeDepartForm.palettes_extra[idx].nb_palette=e.target.value;
      majPalTotal();
      expeScheduleSaveLocal();
    });
    const del=h('button',{type:'button',className:'expe-pal-del',
      title:'Retirer ce type de palette','aria-label':'Retirer ce type de palette',
      onClick:()=>{
        S.expeDepartForm.palettes_extra.splice(idx,1);
        S.expeDepartForm.palette_europe = _palAucuneEurope() ? 0 : 1;
        expeScheduleSaveLocal();
        render();
      }},'×');
    extraFields.push(
      h('div',{className:'expe-field'},h('label',null,'Type de palette '+(idx+2)),sel),
      h('div',{className:'expe-field'},h('label',null,'Nombre de palettes'),
        h('div',{className:'expe-pal-nb-row'},nb,del))
    );
  });
  const addPalField = estVrac ? null : h('div',{className:'expe-field expe-field--wide expe-pal-add'},
    h('button',{type:'button',className:'btn-ghost',
      style:{fontSize:'12px',padding:'6px 12px'},
      onClick:()=>{
        if(!Array.isArray(S.expeDepartForm.palettes_extra)) S.expeDepartForm.palettes_extra=[];
        S.expeDepartForm.palettes_extra.push({type_palette_matiere_id:'',nb_palette:''});
        expeScheduleSaveLocal();
        render();
      }},'+ Ajouter un type de palette'),
    palTotalNote
  );
  majPalTotal();

  // Gabarit des fenêtres de Maintenance (comme « Documents du départ ») :
  // en-tête fixe, corps qui défile, pied grisé qui porte les actions — le
  // bouton d'enregistrement reste visible quelle que soit la hauteur.
  const overlay=h('div',{className:'expe-mod-overlay',style:{zIndex:12000}});
  fermerSurFond(overlay,expeCloseDepartModal);

  const box=h('div',{className:'expe-mod-card expe-mod-card--large',role:'dialog','aria-modal':'true'});
  const _jourFr=d=>{const j=String(d||'').slice(0,10).split('-');return j.length===3?j[2]+'/'+j[1]+'/'+j[0]:'';};
  const sousTitre=isEdit
    ? [f.client,f.no_bl?'BL '+f.no_bl:'',f.date_enlevement?'enlèvement du '+_jourFr(f.date_enlevement):''].filter(Boolean).join(' · ')
    : 'Enlèvement prévu le '+_jourFr(f.date_enlevement||dayVal);
  const header=h('div',{className:'expe-mod-head'},
    h('div',{className:'expe-mod-titres'},
      h('div',{className:'expe-mod-title'},isEdit?'Modifier un départ':'Ajouter un départ'),
      h('div',{className:'expe-mod-sub'},sousTitre)),
    h('button',{type:'button',className:'expe-mod-close',title:'Fermer','aria-label':'Fermer',
      onClick:expeCloseDepartModal},iconEl('x',18)));

  const form=h('form',{className:'expe-mod-form',onSubmit:async(e)=>{
    e.preventDefault();
    if(S.expeDepartSubmitting) return;
    const dateEnl = (S.expeDepartForm.date_enlevement||'').trim() || dayVal;
    const body={
      date_enlevement: dateEnl,
      affreteurs:(S.expeDepartForm.affreteurs||'').trim()||null,
      transporteur:(S.expeDepartForm.transporteur||'').trim()||null,
      client:(S.expeDepartForm.client||'').trim()||null,
      code_postal_destination:(S.expeDepartForm.code_postal_destination||'').trim()||null,
      ref_sifa:(S.expeDepartForm.ref_sifa||'').trim()||null,
      arc:(S.expeDepartForm.arc||'').trim()||null,
      no_cde_transport:(S.expeDepartForm.no_cde_transport||'').trim()||null,
      no_bl:(S.expeDepartForm.no_bl||'').trim()||null,
      type_palette_matiere_id:(S.expeDepartForm.type_palette_matiere_id||'')==='__vrac__'?null:(S.expeDepartForm.type_palette_matiere_id||'').trim()||null,
      type_colis:(S.expeDepartForm.type_palette_matiere_id||'')==='__vrac__'?'vrac':null,
      nb_palette:(S.expeDepartForm.nb_palette||'').trim()||null,
      poids_total_kg:(S.expeDepartForm.poids_total_kg||'').trim()||null,
      date_livraison:(S.expeDepartForm.date_livraison||'').trim()||null,
      date_chargement:(S.expeDepartForm.date_chargement||'').trim()||null,
      dossiers:(Array.isArray(S.expeDepartForm.dossiers)?S.expeDepartForm.dossiers:[])
                 .map(x=>x.planning_entry_id),
      sans_dossier: S.expeDepartForm.sans_dossier ? 1 : 0,
      sans_dossier_motif:(S.expeDepartForm.sans_dossier_motif||'').trim()||null,
      sans_dossier_note:(S.expeDepartForm.sans_dossier_note||'').trim()||null,
      palette_europe: S.expeDepartForm.palette_europe ? 1 : 0,
      rdv_transporteur: S.expeDepartForm.rdv_transporteur ? 1 : 0
    };
    if(!body.date_enlevement){toast("Date d'enlèvement obligatoire",'error');return;}
    // Colisage multi-types : les lignes ajoutées + la ligne principale.
    // Toujours envoyé : une liste vide ramène un départ à un seul type.
    const _fm=S.expeDepartForm;
    const _extras=(Array.isArray(_fm.palettes_extra)?_fm.palettes_extra:[])
      .filter(l=>String(l.type_palette_matiere_id||'')||String(l.nb_palette||'').trim());
    if(_fm.palettes_charges || _extras.length) body.palettes=[];
    if(_extras.length && body.type_colis!=='vrac'){
      if(!body.type_palette_matiere_id){toast('Choisissez le premier type de palette','error');return;}
      if(_extras.some(l=>!String(l.type_palette_matiere_id||''))){
        toast('Type de palette manquant sur une ligne de colisage','error');return;
      }
      body.palettes=[{type_palette_matiere_id:body.type_palette_matiere_id,nb_palette:body.nb_palette}]
        .concat(_extras.map(l=>({type_palette_matiere_id:String(l.type_palette_matiere_id),
                                 nb_palette:String(l.nb_palette||'').trim()||null})));
    }
    // Contrôle côté écran : l'API refuse de toute façon, mais autant le dire
    // avant d'avoir tout ressaisi.
    if(!(body.dossiers||[]).length && !body.sans_dossier){
      toast('Sélectionnez le dossier, ou cochez « Envoi non lié à une production »','error');
      return;
    }
    if(body.sans_dossier && !body.sans_dossier_motif){
      toast('Précisez le motif de l\'envoi non lié à une production','error');
      return;
    }
    if(body.sans_dossier_motif==='autre' && !body.sans_dossier_note){
      toast('Motif « Autre » : précisez la raison','error');
      return;
    }
    set({expeDepartSubmitting:true});
    try{
      if(isEdit){
        const maj=await api('/api/expe/departs/'+S.expeDepartEditId,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
        toast('Départ modifié');
        expeAvertirTransport(maj);
      }else{
        const cree=await api('/api/expe/departs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
        // Le rattachement RVGI attendait que le départ ait un id : on le pose
        // maintenant. Un échec ici ne remet pas le départ en cause — il existe.
        const att=S.expeDepartRattachEnAttente||{};
        S.expeDepartRattachEnAttente=null;
        if(cree&&cree.id){
          // Une pièce par requête : le serveur remplace la nature visée et ne
          // touche pas à l'autre. Un échec sur les ARC ne doit pas emporter
          // les BL déjà posés, donc chaque envoi a son propre message.
          for(const piece of ['livraison','commande']){
            const paquet=att[piece];
            if(!paquet)continue;
            try{
              await api('/api/rvgi/rattachements',{method:'POST',
                headers:{'Content-Type':'application/json'},
                body:JSON.stringify({objet:'depart',objet_id:Number(cree.id),
                                     piece:piece,
                                     lignes:paquet.lignes||[],etat:paquet.etat||null})});
            }catch(e){
              toast("Départ enregistré, mais le rattachement "+
                    (piece==='commande'?'des lignes de commande':'des BL')+
                    " a échoué — rouvre-le pour le refaire.",'error');
            }
          }
        }
        if(cree&&cree.id&&(S.expeDepartDocsEnAttente||[]).length){
          await expeModalDocsEnvoyerAttente(cree.id);
        }
        toast('Départ enregistré');
        expeAvertirTransport(cree);
      }
      set({expeDepartSubmitting:false});
      expeCloseDepartModal();
      if((S.expeDepartSubTab||'jour')==='historique') await loadExpeDepartHistorique();
      else await loadExpeDepartJour();
    }catch(err){
      set({expeDepartSubmitting:false});
      toast(err.message||'Erreur','error');
    }
  }});

  // Case à cocher palette Europe (modifiable manuellement)
  const europeCheck = h('input',{type:'checkbox',id:'expe-form-pal-europe'});
  europeCheck.checked = !!(f.palette_europe);
  europeCheck.addEventListener('change',e=>{
    S.expeDepartForm.palette_europe = e.target.checked ? 1 : 0;
    expeScheduleSaveLocal();
  });
  const europeField = estEurope ? h('div',{className:'expe-field'},
    h('label',null,'Palette Europe (consignée)'),
    h('div',{className:'expe-check'},
      europeCheck,
      h('label',{htmlFor:'expe-form-pal-europe'},'Suivre le retour dans l\'onglet Palettes Europe')
    )
  ) : null;

  // Prise de RDV par transporteur : le transporteur fixe la date de livraison
  // avec le client. Le départ quitte alors les sections par jour du suivi et
  // passe dans la section « Prise de RDV », jusqu'à ce qu'on décoche.
  const rdvCheck = h('input',{type:'checkbox',id:'expe-form-rdv-trp'});
  rdvCheck.checked = !!(f.rdv_transporteur);
  rdvCheck.addEventListener('change',e=>{
    S.expeDepartForm.rdv_transporteur = e.target.checked ? 1 : 0;
    expeScheduleSaveLocal();
  });
  const rdvField = h('div',{className:'expe-field'},
    h('label',null,'Prise de RDV'),
    h('div',{className:'expe-check'},
      rdvCheck,
      h('label',{htmlFor:'expe-form-rdv-trp'},'Prise de RDV par transporteur')
    )
  );

  // ── Rattachement production ────────────────────────────────────
  // Un départ remonte à un dossier de fabrication, ou dit pourquoi il n'y
  // remonte pas. Sans l'un des deux, l'expédition est indémontrable en audit
  // FSC — et c'était le cas de 2764 départs sur 2783 avant ce champ.
  const MOTIFS_SANS_DOSSIER = [
    ['stock_ancien',    'Stock ancien — production antérieure au suivi'],
    ['sous_traitance',  'Sous-traitance / façonnage extérieur'],
    ['negoce',          'Négoce — produit fini acheté'],
    ['echantillon',     'Échantillon, présérie ou maquette'],
    ['retour_client',   'Retour ou réexpédition client'],
    ['non_marchandise', 'Envoi non marchand (palettes vides, matériel, documents)'],
    ['autre',           'Autre (préciser)'],
  ];
  const dossiersListe = Array.isArray(f.dossiers) ? f.dossiers : [];
  const aDossier = dossiersListe.length > 0;
  // Claims hétérogènes sur un même départ : la mention FSC ne peut plus être
  // globale, elle devra être portée ligne par ligne sur la facture.
  const claimsSet = new Set(dossiersListe.map(x=>Number(x.fsc_requis)?(x.fsc_type_requis||'fsc'):'non_fsc'));
  const fscMixte = claimsSet.size > 1;
  const sansDossierCheck = h('input',{type:'checkbox',id:'expe-form-sans-dossier'});
  sansDossierCheck.checked = !aDossier && !!(f.sans_dossier);
  sansDossierCheck.disabled = aDossier;   // un départ rattaché n'a rien à déclarer
  void sansDossierCheck;
  sansDossierCheck.addEventListener('change',e=>{
    S.expeDepartForm.sans_dossier = e.target.checked ? 1 : 0;
    if(!e.target.checked){
      S.expeDepartForm.sans_dossier_motif = '';
      S.expeDepartForm.sans_dossier_note = '';
    }
    expeScheduleSaveLocal();
    render();
  });
  const motifSel = h('select',{name:'sans_dossier_motif'});
  motifSel.appendChild(h('option',{value:''},'— Motif —'));
  MOTIFS_SANS_DOSSIER.forEach(([v,lbl])=>{
    const o=h('option',{value:v},lbl);
    if(String(f.sans_dossier_motif||'')===v) o.selected=true;
    motifSel.appendChild(o);
  });
  motifSel.addEventListener('change',e=>{
    S.expeDepartForm.sans_dossier_motif = e.target.value;
    expeScheduleSaveLocal();
    render();
  });
  const motifNote = h('input',{type:'text',placeholder:'Préciser la raison',
    value:(f.sans_dossier_note!=null?String(f.sans_dossier_note):'')});
  motifNote.addEventListener('input',e=>{
    S.expeDepartForm.sans_dossier_note = e.target.value;
    expeScheduleSaveLocal();
  });

  // Ouvre le picker en mode « rattachement seul » : on relie, on n'écrase pas.
  function ouvrirPickerRattachement(){
    set({expeDepartFormTab:'dossier', expeDepartPickerRattachOnly:true,
         expeDepartDossierQuery:'', expeDepartDossierHi:-1});
    void loadExpeDepartDossiers();
  }
  const btnRattacher = (txt)=>h('button',{type:'button',className:'btn-ghost',
    style:{fontSize:'12px',padding:'6px 12px'},onClick:ouvrirPickerRattachement},
    iconEl('folder',13),' ',txt);

  const rattachKids = [];
  if(aDossier){
    const chips = dossiersListe.map(d=>h('span',{className:'expe-dossier-chip'},
      iconEl('folder',12),' ',(d.reference||('#'+d.planning_entry_id)),
      Number(d.fsc_requis)?h('span',{className:'expe-fsc-badge'},
        'FSC'+(EXPE_FSC_LABELS[d.fsc_type_requis]?' · '+EXPE_FSC_LABELS[d.fsc_type_requis]:'')):null,
      h('button',{type:'button',title:'Retirer ce dossier',onClick:(e)=>{
        e.stopPropagation();
        S.expeDepartForm.dossiers = dossiersListe.filter(
          x=>String(x.planning_entry_id)!==String(d.planning_entry_id));
        expeScheduleSaveLocal(); render();
      }},'×')
    ));
    rattachKids.push(h('div',{className:'expe-dossier-chips'},...chips));
    if(fscMixte){
      rattachKids.push(h('div',{className:'expe-field-note',
        style:{color:'#c2410c',fontWeight:'600'}},
        'Vente mixte : ce départ couvre du certifié et du non certifié. '
        + 'Le claim FSC devra être porté ligne par ligne sur la facture, jamais globalement.'));
    }
    rattachKids.push(h('div',{className:'expe-rattach-row'},
      btnRattacher('Ajouter un dossier'),
      h('button',{type:'button',className:'btn-ghost',
        style:{fontSize:'12px',padding:'6px 12px'},
        onClick:()=>{
          S.expeDepartForm.dossiers=[];
          expeScheduleSaveLocal(); render();
        }},'Tout détacher')
    ));
  }else{
    const lbl = h('label',{htmlFor:'expe-form-sans-dossier'},
      'Envoi non lié à une production',
      h('small',null,'Stock ancien, sous-traitance, échantillon, palettes vides…'));
    rattachKids.push(h('div',{className:'expe-rattach-row'},
      btnRattacher('Rattacher à un dossier'),
      h('span',{className:'expe-rattach-sep'},'ou')
    ));
    rattachKids.push(h('div',{className:'expe-check'}, sansDossierCheck, lbl));
    if(f.sans_dossier){
      rattachKids.push(motifSel);
      if(String(f.sans_dossier_motif||'')==='autre') rattachKids.push(motifNote);
    }
  }
  const rattachField = h('div',{className:'expe-field expe-field--wide'},
    h('div',null,...rattachKids)
  );

  // Nombre de la première ligne : met aussi le total à jour.
  const mkNbPal = mk('Nombre de palettes','nb_palette','number','ex: 2');
  mkNbPal.querySelector('input').addEventListener('input',()=>majPalTotal());

  // Quatre questions, dans l'ordre où on les pose vraiment : d'où ça vient,
  // qui l'emporte et quand, chez qui ça va, et ce qu'il y a dessus. Les mêmes
  // champs qu'avant — c'est le regroupement qui rend la saisie lisible.
  const sec = (titre, ...champs) => h('div',{className:'expe-sec'},
    h('div',{className:'expe-sec-title'},titre),
    h('div',{className:'expe-fields'},...champs.filter(Boolean))
  );

  const fields=h('div',{className:'expe-form-sections'},
    h('div',{className:'expe-sec expe-sec--wide'},
      h('div',{className:'expe-sec-title'},'Rattachement production'),
      h('div',{className:'expe-fields'},rattachField)
    ),
    // L'ordre suit la saisie reelle : on part du transport, on donne les
    // references de la commande — qui completent le client et la destination
    // toutes seules — puis on verifie ce qui a ete rempli, et on finit par ce
    // qu'il y a sur le camion. « References documentaires » remonte donc face a
    // « Enlevement », avant « Client et livraison » qu'elle alimente.
    sec('Enlèvement et transport',
      mk("Date d'enlèvement",'date_enlevement','date'),
      rdvField,
      mk('Transporteur','transporteur'),
      mk('Affréteurs','affreteurs'),
      mk('N° Récépissé','no_cde_transport')
    ),
    sec('Références documentaires',
      blField,
      arcField,
      mk('Réf. SIFA','ref_sifa')
    ),
    sec('Client et livraison',
      clientField,
      cpField,
      livField,
      chargField
    ),
    sec('Colisage',
      palField,
      mkNbPal,
      ...extraFields,
      addPalField,
      mk('Poids total (kg)','poids_total_kg','number','ex: 1325'),
      europeField
    ),
    h('div',{className:'expe-sec expe-sec--wide expe-sec--docs'},
      h('div',{className:'expe-sec-title'},'Documents'),
      expeModalDocsZone()
    )
  );


  // Onglets internes : "Depuis un dossier" / "Saisie manuelle" — masqués en édition
  const tabsNav = !isEdit ? h('div',{className:'expe-form-tabs'},
    h('button',{type:'button',
      className:'expe-form-tab'+(formTab==='dossier'?' active':''),
      onClick:()=>{
        set({expeDepartFormTab:'dossier', expeDepartPickerRattachOnly:false,
             expeDepartDossierQuery:'', expeDepartDossierHi:-1});
        void loadExpeDepartDossiers();
      }},
      iconEl('folder',13),' Depuis un dossier'),
    h('button',{type:'button',
      className:'expe-form-tab'+(formTab==='manuel'?' active':''),
      onClick:()=>set({expeDepartFormTab:'manuel'})},
      iconEl('edit',13),' Saisie manuelle')
  ) : null;

  // Picker dossier — accessible en création (onglet) ET en modification
  // (bouton « Rattacher à un dossier » du bloc Rattachement production).
  let pickerBody = null;
  if(formTab==='dossier'){
    const searchInp = h('input',{
      type:'text',
      id:'expe-picker-search',
      className:'expe-picker-search',
      placeholder:'Rechercher (réf dossier, client, réf produit, OF…)',
      autoComplete:'off',
      value:S.expeDepartDossierQuery||'',
    });
    searchInp.addEventListener('input',e=>{
      S.expeDepartDossierQuery = e.target.value;
      _expeRefreshDossierPickerList();
    });
    const listEl = h('div',{className:'expe-picker-list',id:'expe-picker-list-inner'});
    requestAnimationFrame(()=>{
      _expeRefreshDossierPickerList();
      document.getElementById('expe-picker-search')?.focus();
    });
    pickerBody = h('div',{className:'expe-picker-wrap'},
      h('div',{className:'expe-picker-hint'},
        S.expeDepartPickerRattachOnly
          ? 'Sélectionnez le dossier de fabrication à l\'origine de cet envoi. Seul le rattachement est enregistré — aucun champ déjà saisi ne sera modifié.'
          : 'Sélectionnez un dossier pour préremplir ARC, client, réf. SIFA, type et nb de palettes, livraison prévue. Vous pourrez ensuite ajuster manuellement.'),
      searchInp,
      listEl,
      h('div',{style:{display:'flex',justifyContent:'flex-end',marginTop:'10px'}},
        h('button',{type:'button',className:'btn-ghost',
          style:{fontSize:'12px',padding:'6px 12px'},
          onClick:()=>set({expeDepartFormTab:'manuel',expeDepartPickerRattachOnly:false})},
          S.expeDepartPickerRattachOnly ? '← Revenir au formulaire' : 'Continuer en saisie manuelle →')
      )
    );
  }

  const actions=h('div',{className:'expe-mod-foot'},
    h('button',{type:'button',className:'btn btn-ghost',onClick:expeCloseDepartModal},'Annuler'),
    formTab!=='dossier'
      ? h('button',{type:'submit',className:'btn btn-accent expe-docs-valider',disabled:!!S.expeDepartSubmitting},
          S.expeDepartSubmitting?'Enregistrement…':'Enregistrer le départ')
      : null
  );

  const corps=h('div',{className:'expe-mod-body'});
  if(tabsNav) corps.appendChild(tabsNav);
  if(pickerBody) corps.appendChild(pickerBody);
  if(formTab!=='dossier') corps.appendChild(fields);
  form.appendChild(corps);
  form.appendChild(actions);
  box.appendChild(header);
  box.appendChild(form);
  overlay.appendChild(box);
  return overlay;
}

// Résolution couleur transporteur : JOIN DB en priorité, sinon lookup par nom dans T.list
function trpColorFromRow(r){
  if(r.transporteur_couleur)return r.transporteur_couleur;
  const nom=(r.transporteur||'').trim().toLowerCase();
  if(!nom)return '';
  const t=(T.list||[]).find(x=>(x.nom||'').trim().toLowerCase()===nom);
  return t?(t.couleur||''):'';
}

// Cellule d'actions d'une ligne de depart.
//
// `paires` sont les gestes qui vont deux par deux : ils s'empilent l'un sous
// l'autre, ce qui les designe comme une paire sans separateur. `fin` porte les
// actions isolees, posees sur une ligne, avec le bouton de validation dessous.
// Une liste plate ne disait rien de tout cela — l'oeil ne distinguait pas
// « supprimer » de « dupliquer », poses cote a cote et de meme taille.

// ── MyExpé : suivi des palettes Europe ────────────────────────
async function loadExpePalettesEurope(){
  if(S.app!=='expe')return;
  if(S.expePalettesEuropeLoading) return;
  set({expePalettesEuropeLoading:true});
  try{
    const params = new URLSearchParams();
    if(S.expePalettesEuropeStatutFilter) params.set('statut', S.expePalettesEuropeStatutFilter);
    if(S.expePalettesEuropeClientFilter) params.set('client', S.expePalettesEuropeClientFilter);
    if(S.expePalettesEuropeQuery) params.set('q', S.expePalettesEuropeQuery);
    const qs = params.toString();
    const data = await api('/api/expe/palettes-europe'+(qs?'?'+qs:''));
    set({expePalettesEuropeData:data, expePalettesEuropeLoading:false});
  }catch(e){
    set({expePalettesEuropeLoading:false});
    toast(e.message||'Chargement palettes Europe impossible','error');
  }
}

async function expeChangePaletteEuropeStatut(departId, statut, dateRetour){
  try{
    const body = {statut: statut};
    if(dateRetour !== undefined) body.date_retour = dateRetour;
    await api('/api/expe/departs/'+departId+'/palette-europe', {
      method:'PATCH',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify(body)
    });
    toast('Statut palette mis à jour');
    await loadExpePalettesEurope();
  }catch(e){
    toast(e.message||'Mise à jour impossible','error');
  }
}

function _expePalEuropeStatutLabel(s){
  if(s==='retournee') return 'Retournée';
  if(s==='perdue') return 'Perdue';
  return 'En attente';
}

function _expePalEuropeStatutBadge(s){
  const lbl = _expePalEuropeStatutLabel(s);
  const cls = 'expe-pal-eur-badge expe-pal-eur-badge--'+(s||'en_attente');
  return h('span',{className:cls},lbl);
}

// ── Palettes Europe : compte courant transporteur ──────────────────
//
// Le suivi métier réel est un compte courant PAR TRANSPORTEUR, pas par
// client : c'est le transporteur qui emporte les palettes et à qui on les
// réclame. Le récap client reste accessible — il sert à identifier d'où part
// la fuite — mais il ne peut pas porter un solde, faute de contrepartie
// (un client ne « rend » rien, il n'a jamais eu de compte ouvert chez nous).
//
//   solde = report + données − rendues − perdues

function _expePalNum(v){ const n=Number(v); return isFinite(n)?n:0; }

function _expePalFmt(v){
  const n=_expePalNum(v);
  return (Math.round(n*100)/100).toLocaleString('fr-FR');
}

const EXPE_PAL_SENS_LABELS = {
  report:"Solde d'ouverture",
  donnee:'Palettes remises',
  rendue:'Restitution'
};

const EXPE_PAL_MOIS = ['janvier','février','mars','avril','mai','juin',
  'juillet','août','septembre','octobre','novembre','décembre'];

function _expePalMoisLabel(ym){
  if(!ym||ym.length<7) return 'Sans date';
  const m=parseInt(ym.slice(5,7),10);
  const lbl=EXPE_PAL_MOIS[m-1]||ym.slice(5,7);
  return lbl.charAt(0).toUpperCase()+lbl.slice(1)+' '+ym.slice(0,4);
}

// Distinguo visuel : une restitution et un départ ne se lisent pas de la même
// façon dans une colonne de dates. La pastille porte le sens du mouvement,
// pas son statut — le statut est dans la ligne de détail.
function _expePalNatureTag(l){
  if(l.type==='depart'){
    const perdue=_expePalNum(l.perdues)>0;
    const rendue=_expePalNum(l.rendues)>0;
    const cls=perdue?'expe-pal-nat--bad':(rendue?'expe-pal-nat--ok':'expe-pal-nat--out');
    return h('span',{className:'expe-pal-nat '+cls},perdue?'Départ · perdue':(rendue?'Départ · rendue':'Départ'));
  }
  const map={report:'expe-pal-nat--neutral',donnee:'expe-pal-nat--out',rendue:'expe-pal-nat--ok'};
  return h('span',{className:'expe-pal-nat '+(map[l.sens]||'expe-pal-nat--neutral')},
    EXPE_PAL_SENS_LABELS[l.sens]||l.sens||'Mouvement');
}

// Compte d'un transporteur, capturable en widget d'accueil : l'objet suivi
// est la clé du compte (« id:12 », ou « nom:… » pour un transporteur hors
// référentiel), celle que /api/expe/palettes-europe renvoie.
function _expePalBlocTrp(t){
  if(!t||!t.key)return {};
  const solde=_expePalNum(t.solde);
  return {
    'data-bloc':'expe.palettes.transporteur',
    'data-bloc-objet':String(t.key),
    'data-bloc-objet-libelle':t.transporteur||'—',
    'data-bloc-valeur-solde':_expePalFmt(solde),
    'data-bloc-nombre-solde':String(solde),
    'data-bloc-valeur-donnees':_expePalFmt(t.donnees),
    'data-bloc-nombre-donnees':String(_expePalNum(t.donnees)),
    'data-bloc-valeur-rendues':_expePalFmt(t.rendues),
    'data-bloc-nombre-rendues':String(_expePalNum(t.rendues)),
    'data-bloc-valeur-litiges':_expePalFmt(t.nb_pal_contestees),
    'data-bloc-nombre-litiges':String(_expePalNum(t.nb_pal_contestees))
  };
}

async function loadExpePalContestations(){
  if(S.app!=='expe')return;
  try{
    const st = S.expePalContestStatut||'ouverte';
    const data = await api('/api/expe/palettes-europe/contestations'+(st?'?statut='+encodeURIComponent(st):''));
    set({expePalContestations:data});
  }catch(e){
    toast(e.message||'Chargement des contestations impossible','error');
  }
}

function _expePalTrpParams(t){
  const p = new URLSearchParams();
  if(t.transporteur_id!=null) p.set('transporteur_id', String(t.transporteur_id));
  else p.set('transporteur', t.transporteur||'');
  return p.toString();
}

async function ouvrirJournalPalettes(t){
  const ov=h('div',{className:'expe-devis-modal-overlay',style:{zIndex:'12200'}});
  const box=h('div',{className:'expe-devis-modal',style:{maxWidth:'900px'}});
  const body=h('div',{style:{color:'var(--muted)',fontSize:'13px'}},'Chargement…');
  const close=()=>{try{ov.remove();}catch(_e){}};
  box.appendChild(h('div',{className:'expe-devis-modal-head'},
    h('div',null,
      h('div',{style:{fontWeight:'700',fontSize:'15px'}},'Relevé de compte — '+escHtml(t.transporteur||'—')),
      h('div',{style:{fontSize:'12px',color:'var(--muted)',marginTop:'2px'}},'Palettes Europe · solde recalculé à chaque ligne')),
    h('button',{type:'button',className:'btn-ghost expe-devis-close',onClick:close},iconEl('x',16))));
  box.appendChild(body);
  box.appendChild(h('div',{className:'expe-devis-modal-foot'},
    expeCanWrite()?h('button',{type:'button',className:'btn btn-ghost',
      onClick:()=>{close(); ouvrirSaisieMouvementPalettes(t);}},iconEl('plus',13),' Saisir un mouvement'):null,
    h('button',{type:'button',className:'btn btn-ghost',onClick:close},'Fermer')));
  ov.appendChild(box);
  fermerSurFond(ov,close);
  document.body.appendChild(ov);
  try{
    const d = await api('/api/expe/palettes-europe/journal?'+_expePalTrpParams(t));
    const lignes = d.lignes||[];
    body.innerHTML='';
    body.appendChild(h('div',{className:'expe-pal-eur-solde-head'},
      h('span',null,'Solde actuel'),
      h('strong',{className:'expe-pal-eur-solde-val'+(_expePalNum(d.solde)>0?' expe-pal-eur-solde-val--debt':'')},
        _expePalFmt(d.solde)+' pal.')
    ));
    if(!lignes.length){
      body.appendChild(h('div',{style:{padding:'18px',color:'var(--muted)',textAlign:'center'}},'Aucun mouvement enregistré.'));
    }else{
      const supprimerMvt=async(id)=>{
        if(!confirm('Supprimer ce mouvement ? Le solde sera recalculé.'))return;
        try{
          await api('/api/expe/palettes-europe/mouvements/'+id,{method:'DELETE'});
          toast('Mouvement supprimé');
          close(); await loadExpePalettesEurope(); ouvrirJournalPalettes(t);
        }catch(e){ toast(e.message||'Suppression impossible','error'); }
      };
      const head=h('tr',null,
        h('th',null,'Date'),h('th',null,'Nature'),h('th',null,'Client / libellé'),
        h('th',null,'Réf.'),h('th',{style:{textAlign:'right'}},'Données'),
        h('th',{style:{textAlign:'right'}},'Rendues'),h('th',{style:{textAlign:'right'}},'Solde'),h('th',null,''));
      const corps=[];
      // Le relevé est découpé par mois, comme les onglets de l'Excel : c'est
      // l'unité à laquelle on rapproche les comptes avec un transporteur. Le
      // report d'ouverture reste hors mois — il n'appartient à aucun d'eux.
      let moisCourant=null, mDon=0, mRen=0, mSolde=0;
      const cloreMois=()=>{
        if(moisCourant===null)return;
        corps.push(h('tr',{className:'expe-pal-eur-row-total'},
          h('td',{colSpan:4},'Total '+_expePalMoisLabel(moisCourant)),
          h('td',{style:{textAlign:'right',fontFamily:'monospace'}},mDon?_expePalFmt(mDon):'—'),
          h('td',{style:{textAlign:'right',fontFamily:'monospace'}},mRen?_expePalFmt(mRen):'—'),
          h('td',{style:{textAlign:'right',fontFamily:'monospace'}},_expePalFmt(mSolde)),
          h('td',null,'')));
        moisCourant=null; mDon=0; mRen=0;
      };
      lignes.forEach(l=>{
        const rendu=_expePalNum(l.rendues)+_expePalNum(l.perdues);
        if(l.sens==='report'){
          cloreMois();
          corps.push(h('tr',{className:'expe-pal-eur-row-report'},
            h('td',{style:{whiteSpace:'nowrap'}},l.date||'—'),
            h('td',null,_expePalNatureTag(l)),
            h('td',{colSpan:2},'Antériorité reprise du suivi précédent'),
            h('td',{style:{textAlign:'right',fontFamily:'monospace'}},_expePalFmt(l.donnees)),
            h('td',null,''),
            h('td',{style:{textAlign:'right',fontFamily:'monospace',fontWeight:'700'}},_expePalFmt(l.solde)),
            h('td',{style:{textAlign:'right'}},expeCanWrite()?h('button',{type:'button',
              className:'expe-pal-eur-act expe-pal-eur-act--bad',title:'Supprimer ce mouvement',
              onClick:()=>void supprimerMvt(l.id)},iconEl('x',12)):null)));
          mSolde=_expePalNum(l.solde);
          return;
        }
        const mois=(l.date||'').slice(0,7);
        if(mois!==moisCourant){
          cloreMois();
          moisCourant=mois;
          corps.push(h('tr',{className:'expe-pal-eur-row-mois'},
            h('td',{colSpan:8},_expePalMoisLabel(mois))));
        }
        mDon+=_expePalNum(l.donnees); mRen+=rendu; mSolde=_expePalNum(l.solde);
        // Détail sous le libellé : statut de la palette, date de retour, note.
        // Sans lui, deux lignes « SATO 4 pal. » à quinze jours d'écart sont
        // indiscernables, et c'est justement ce qu'on cherche à trancher au
        // moment de rapprocher les comptes.
        const details=[];
        if(l.type==='depart'){
          details.push(_expePalEuropeStatutLabel(l.statut));
          if(l.date_retour) details.push('retour '+l.date_retour);
        }
        if(l.note) details.push(l.note);
        corps.push(h('tr',null,
          h('td',{style:{whiteSpace:'nowrap'}},l.date||'—'),
          h('td',null,_expePalNatureTag(l)),
          h('td',null,
            h('div',{style:{fontWeight:'600'}},escHtml(l.libelle||'—')),
            details.length?h('div',{className:'expe-pal-eur-detail'},escHtml(details.join(' · '))):null),
          h('td',{style:{fontFamily:'monospace',fontSize:'12px'}},escHtml(l.reference||'—')),
          h('td',{style:{textAlign:'right',fontFamily:'monospace'}},l.donnees?_expePalFmt(l.donnees):''),
          h('td',{style:{textAlign:'right',fontFamily:'monospace',color:'var(--success)'}},rendu?_expePalFmt(rendu):''),
          h('td',{style:{textAlign:'right',fontFamily:'monospace',fontWeight:'700'}},_expePalFmt(l.solde)),
          h('td',{style:{textAlign:'right'}},
            (l.type==='mouvement'&&expeCanWrite())?h('button',{type:'button',
              className:'expe-pal-eur-act expe-pal-eur-act--bad',title:'Supprimer ce mouvement',
              onClick:()=>void supprimerMvt(l.id)},iconEl('x',12)):null)
        ));
      });
      cloreMois();
      body.appendChild(h('div',{style:{overflowX:'auto'}},
        h('table',{className:'table-std expe-pal-eur-journal'},h('thead',null,head),h('tbody',null,...corps))));
    }
    const contest=(d.contestations||[]).filter(c=>c.statut==='ouverte');
    if(contest.length){
      body.appendChild(h('div',{style:{marginTop:'18px',fontSize:'12px',fontWeight:'700',color:'var(--warn)'}},
        contest.length+' contestation'+(contest.length>1?'s':'')+' ouverte'+(contest.length>1?'s':'')+
        ' · '+_expePalFmt(contest.reduce((a,c)=>a+_expePalNum(c.nb_palette),0))+' pal.'));
    }
  }catch(e){
    body.innerHTML='';
    body.appendChild(h('div',{style:{color:'var(--danger)'}},escHtml(e.message||'Erreur')));
  }
}

function _expePalTrpOptions(selectedId, selectedNom){
  const sel=h('select',{className:'expe-devis-inp',id:'pal-mvt-trp'});
  sel.appendChild(h('option',{value:''},'— Choisir un transporteur —'));
  (T.list||[]).filter(t=>Number(t.actif)).forEach(t=>{
    const o=h('option',{value:String(t.id)},t.nom);
    if(String(selectedId)===String(t.id))o.selected=true;
    sel.appendChild(o);
  });
  // Un transporteur historique absent du référentiel doit rester saisissable :
  // son compte existe, le priver de saisie reviendrait à le figer.
  if(selectedId==null&&selectedNom){
    const o=h('option',{value:'__libre__'},selectedNom+' (hors référentiel)');
    o.selected=true;
    sel.appendChild(o);
  }
  return sel;
}

function ouvrirSaisieMouvementPalettes(t){
  t = t || {};
  const ov=h('div',{className:'expe-devis-modal-overlay',style:{zIndex:'12300'}});
  const box=h('div',{className:'expe-devis-modal',style:{maxWidth:'520px'}});
  const close=()=>{try{ov.remove();}catch(_e){}};
  const sensSel=h('select',{className:'expe-devis-inp'});
  [['rendue','Restitution — le transporteur nous rend des palettes'],
   ['report',"Solde d'ouverture — dette antérieure à MySifa"],
   ['donnee','Remise hors départ — palettes confiées sans départ saisi']]
    .forEach(([v,l])=>sensSel.appendChild(h('option',{value:v},l)));
  const trpSel=_expePalTrpOptions(t.transporteur_id, t.transporteur);
  const nomLibre=h('input',{className:'expe-devis-inp',type:'text',placeholder:'Nom du transporteur',
    value:(t.transporteur_id==null?(t.transporteur||''):'')});
  const nomWrap=h('label',{className:'expe-devis-label',style:{display:t.transporteur_id==null&&t.transporteur?'flex':'none'}},
    'Nom (hors référentiel)',nomLibre);
  trpSel.addEventListener('change',()=>{
    nomWrap.style.display = (trpSel.value==='__libre__'||trpSel.value==='') ? 'flex' : 'none';
  });
  const dateInp=h('input',{className:'expe-devis-inp',type:'date',value:expeParisDayISO()});
  const nbInp=h('input',{className:'expe-devis-inp',type:'number',min:'0',step:'1',placeholder:'0'});
  const refInp=h('input',{className:'expe-devis-inp',type:'text',placeholder:'Récépissé, bon de retour…'});
  const noteInp=h('input',{className:'expe-devis-inp',type:'text',placeholder:'Note (optionnel)'});
  box.appendChild(h('div',{className:'expe-devis-modal-head'},
    h('span',{style:{fontWeight:'700',fontSize:'15px'}},'Mouvement de palettes Europe'),
    h('button',{type:'button',className:'btn-ghost expe-devis-close',onClick:close},iconEl('x',16))));
  box.appendChild(h('div',{className:'expe-devis-grid',style:{gridTemplateColumns:'1fr'}},
    h('label',{className:'expe-devis-label'},'Nature *',sensSel),
    h('label',{className:'expe-devis-label'},'Transporteur *',trpSel),
    nomWrap,
    h('label',{className:'expe-devis-label'},'Date *',dateInp),
    h('label',{className:'expe-devis-label'},'Nombre de palettes *',nbInp),
    h('label',{className:'expe-devis-label'},'Référence',refInp),
    h('label',{className:'expe-devis-label'},'Note',noteInp)
  ));
  box.appendChild(h('div',{className:'expe-devis-modal-foot'},
    h('button',{type:'button',className:'btn btn-ghost',onClick:close},'Annuler'),
    h('button',{type:'button',className:'btn btn-accent',onClick:async()=>{
      const nb=Number(nbInp.value);
      if(!(nb>0)){ toast('Nombre de palettes obligatoire','error'); return; }
      const body={sens:sensSel.value, date_mvt:dateInp.value, nb_palette:nb,
        reference:refInp.value, note:noteInp.value};
      if(trpSel.value&&trpSel.value!=='__libre__') body.transporteur_id=Number(trpSel.value);
      else body.transporteur=nomLibre.value.trim();
      if(!body.transporteur_id&&!body.transporteur){ toast('Transporteur obligatoire','error'); return; }
      try{
        await api('/api/expe/palettes-europe/mouvements',{method:'POST',
          headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
        toast('Mouvement enregistré');
        close(); await loadExpePalettesEurope();
      }catch(e){ toast(e.message||'Enregistrement impossible','error'); }
    }},'Enregistrer')));
  ov.appendChild(box);
  fermerSurFond(ov,close);
  document.body.appendChild(ov);
}

function ouvrirSaisieContestation(prefill){
  prefill = prefill || {};
  const ov=h('div',{className:'expe-devis-modal-overlay',style:{zIndex:'12300'}});
  const box=h('div',{className:'expe-devis-modal',style:{maxWidth:'520px'}});
  const close=()=>{try{ov.remove();}catch(_e){}};
  const trpSel=_expePalTrpOptions(prefill.transporteur_id, prefill.transporteur);
  const nomLibre=h('input',{className:'expe-devis-inp',type:'text',placeholder:'Nom du transporteur',
    value:(prefill.transporteur_id==null?(prefill.transporteur||''):'')});
  const nomWrap=h('label',{className:'expe-devis-label',style:{display:prefill.transporteur_id==null&&prefill.transporteur?'flex':'none'}},
    'Nom (hors référentiel)',nomLibre);
  trpSel.addEventListener('change',()=>{
    nomWrap.style.display = (trpSel.value==='__libre__'||trpSel.value==='') ? 'flex' : 'none';
  });
  const dateInp=h('input',{className:'expe-devis-inp',type:'date',value:prefill.date||expeParisDayISO()});
  const recepInp=h('input',{className:'expe-devis-inp',type:'text',placeholder:'N° récépissé',value:prefill.recepisse||''});
  const clientInp=h('input',{className:'expe-devis-inp',type:'text',placeholder:'Client livré',value:prefill.client||''});
  const nbInp=h('input',{className:'expe-devis-inp',type:'number',min:'0',step:'1',value:prefill.nb_palette||''});
  const causeInp=h('input',{className:'expe-devis-inp',type:'text',value:'Palette non rendue'});
  box.appendChild(h('div',{className:'expe-devis-modal-head'},
    h('span',{style:{fontWeight:'700',fontSize:'15px'}},'Contestation de palette Europe'),
    h('button',{type:'button',className:'btn-ghost expe-devis-close',onClick:close},iconEl('x',16))));
  box.appendChild(h('div',{className:'expe-devis-grid',style:{gridTemplateColumns:'1fr'}},
    h('label',{className:'expe-devis-label'},'Transporteur *',trpSel),
    nomWrap,
    h('label',{className:'expe-devis-label'},'Date *',dateInp),
    h('label',{className:'expe-devis-label'},'Récépissé',recepInp),
    h('label',{className:'expe-devis-label'},'Client',clientInp),
    h('label',{className:'expe-devis-label'},'Nombre de palettes *',nbInp),
    h('label',{className:'expe-devis-label'},'Cause',causeInp)
  ));
  box.appendChild(h('div',{className:'expe-devis-modal-foot'},
    h('button',{type:'button',className:'btn btn-ghost',onClick:close},'Annuler'),
    h('button',{type:'button',className:'btn btn-accent',onClick:async()=>{
      const nb=Number(nbInp.value);
      if(!(nb>0)){ toast('Nombre de palettes obligatoire','error'); return; }
      const body={date_contestation:dateInp.value, nb_palette:nb,
        recepisse:recepInp.value, client:clientInp.value, cause:causeInp.value};
      if(prefill.depart_id) body.depart_id=prefill.depart_id;
      if(trpSel.value&&trpSel.value!=='__libre__') body.transporteur_id=Number(trpSel.value);
      else body.transporteur=nomLibre.value.trim();
      if(!body.transporteur_id&&!body.transporteur){ toast('Transporteur obligatoire','error'); return; }
      try{
        await api('/api/expe/palettes-europe/contestations',{method:'POST',
          headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
        toast('Contestation enregistrée');
        close(); await loadExpePalettesEurope(); await loadExpePalContestations();
      }catch(e){ toast(e.message||'Enregistrement impossible','error'); }
    }},'Enregistrer')));
  ov.appendChild(box);
  fermerSurFond(ov,close);
  document.body.appendChild(ov);
}

async function expePatchContestation(id, patch){
  try{
    await api('/api/expe/palettes-europe/contestations/'+id,{method:'PATCH',
      headers:{'Content-Type':'application/json'},body:JSON.stringify(patch)});
    toast('Contestation mise à jour');
    await loadExpePalContestations();
    await loadExpePalettesEurope();
  }catch(e){ toast(e.message||'Mise à jour impossible','error'); }
}

/* ── Palettes Europe : les deux champs de saisie inline ──────────────────
   Sortis de la boucle du tableau pour que la carte mobile les reprenne à
   l'identique — même débounce de 800 ms, même PATCH, même rechargement.
   Deux implémentations du même champ, c'est une note qui s'enregistre sur un
   écran et se perd sur l'autre. */
/* Actions d'une ligne palette Europe. Sorties de la boucle du tableau : la
   carte mobile a besoin des mêmes quatre boutons, aux mêmes conditions de
   statut. Les réécrire aurait donné un écran où « réinitialiser » manque. */
function expePalActionsBoutons(r, statut){
  return [
    statut!=='retournee' ? h('button',{type:'button',className:'expe-pal-eur-act expe-pal-eur-act--ok',
      title:'Marquer comme retournée (date du jour)',
      onClick:()=>expeChangePaletteEuropeStatut(r.id,'retournee',expeParisDayISO())
    },iconEl('check-circle',14)) : null,
    statut!=='perdue' ? h('button',{type:'button',className:'expe-pal-eur-act expe-pal-eur-act--bad',
      title:'Marquer comme perdue',
      onClick:()=>{
        if(!confirm('Marquer cette palette comme perdue ?')) return;
        expeChangePaletteEuropeStatut(r.id,'perdue', null);
      }
    },iconEl('x',14)) : null,
    statut!=='en_attente' ? h('button',{type:'button',className:'expe-pal-eur-act',
      title:'Réinitialiser le statut (en attente)',
      onClick:()=>expeChangePaletteEuropeStatut(r.id,'en_attente', '')
    },iconEl('rotate-ccw',13)) : null,
    // Ouvrir une contestation depuis le départ : c'est là qu'on a le
    // récépissé et le client sous les yeux, les ressaisir serait une
    // occasion d'erreur pour rien.
    expeCanWrite() ? h('button',{type:'button',className:'expe-pal-eur-act',
      title:'Ouvrir une contestation sur ce départ',
      onClick:()=>ouvrirSaisieContestation({
        transporteur_id:r.transporteur_id, transporteur:r.transporteur,
        depart_id:r.id, client:r.client, recepisse:r.arc||r.no_bl,
        nb_palette:r.nb_palette, date:(r.date_enlevement||'').slice(0,10)
      })
    },iconEl('alert-circle',13)) : null
  ].filter(Boolean);
}

function expePalNoteInput(r){
  const noteInp = h('input',{
    type:'text',
    placeholder:'Note…',
    value:r.palette_europe_note||'',
    style:{width:'100%',padding:'4px 8px',fontSize:'11px',background:'var(--bg)',
      border:'1px solid var(--border)',borderRadius:'6px',color:'var(--text)'}
  });
  let _noteT = null;
  noteInp.addEventListener('input',e=>{
    const v = e.target.value;
    if(_noteT) clearTimeout(_noteT);
    _noteT = setTimeout(async()=>{
      try{
        await api('/api/expe/departs/'+r.id+'/palette-europe',{
          method:'PATCH',
          headers:{'Content-Type':'application/json'},
          body: JSON.stringify({note: v})
        });
      }catch(e){ /* silencieux */ }
    }, 800);
  });
  return noteInp;
}

function expePalDateRetourInput(r, statut){
  const dateInp = h('input',{
    type:'date',
    value:(r.palette_europe_date_retour||'').slice(0,10),
    style:{padding:'4px 8px',fontSize:'12px',background:'var(--bg)',
      border:'1px solid var(--border)',borderRadius:'6px',color:'var(--text)'}
  });
  dateInp.addEventListener('change',async(e)=>{
    const v = e.target.value;
    try{
      await api('/api/expe/departs/'+r.id+'/palette-europe',{
        method:'PATCH',
        headers:{'Content-Type':'application/json'},
        body: JSON.stringify({date_retour: v, statut: v ? 'retournee' : statut})
      });
      toast('Date retour enregistrée');
      await loadExpePalettesEurope();
    }catch(e){ toast(e.message||'Erreur','error'); }
  });
  return dateInp;
}

function renderExpePalettesEurope(){
  const data = S.expePalettesEuropeData || {departs:[], recap_clients:[], recap_transporteurs:[], totaux:{}};
  let departs = data.departs || [];
  const recap = data.recap_clients || [];
  const recapTrp = data.recap_transporteurs || [];
  const tot = data.totaux || {};
  // Par défaut le compte transporteur : c'est la vue sur laquelle on décide
  // (qui rappeler), les autres servent à instruire.
  const subTab = S.expePalEurSubTab || 'transporteurs';

  // Sous-onglets
  const subTabs = [
    {key:'transporteurs', label:'Comptes transporteurs', icon:'truck'},
    {key:'suivi', label:'Départs détaillés', icon:'clipboard'},
    {key:'contest', label:'Contestations', icon:'alert-circle'},
    {key:'recap', label:'Récap clients', icon:'users'},
  ];
  const subNav = h('div',{className:'nav-tabs expe-subnav',style:{marginBottom:'16px'}},
    ...subTabs.map(t=>h('button',{
      type:'button',
      className:'nav-tab'+(subTab===t.key?' active':''),
      onClick:()=>{
        if(t.key==='contest'&&!S.expePalContestations) void loadExpePalContestations();
        set({expePalEurSubTab:t.key});
      }
    },iconEl(t.icon,14),' ',t.label))
  );

  // Bandeau totaux — le solde en tête : c'est le chiffre qu'on vient chercher.
  const soldeTot = _expePalNum(tot.solde_transporteurs);
  // Widget d'accueil (app/services/blocs_registre.py) : les totaux ne
  // dépendent d'aucun filtre de l'écran, le widget lit les mêmes.
  const totauxBloc = S.expePalettesEuropeData ? {
    'data-bloc':'expe.palettes.totaux',
    'data-bloc-valeur-solde':_expePalFmt(soldeTot),
    'data-bloc-nombre-solde':String(soldeTot),
    'data-bloc-valeur-envoyees':String(tot.nb_pal_envoyees||0),
    'data-bloc-valeur-retournees':String(tot.nb_pal_retournees||0),
    'data-bloc-valeur-litiges':_expePalFmt(tot.nb_pal_contestees),
    'data-bloc-nombre-litiges':String(_expePalNum(tot.nb_pal_contestees))
  } : {};
  const totauxBlock = h('div',Object.assign({className:'expe-pal-eur-totaux'},totauxBloc),
    h('div',{className:'expe-pal-eur-tot-card'+(soldeTot>0?' expe-pal-eur-tot-card--warn':' expe-pal-eur-tot-card--ok')},
      h('div',{className:'expe-pal-eur-tot-lbl'},'Solde dû par les transporteurs'),
      h('div',{className:'expe-pal-eur-tot-val'},_expePalFmt(soldeTot))
    ),
    h('div',{className:'expe-pal-eur-tot-card'},
      h('div',{className:'expe-pal-eur-tot-lbl'},'Total envoyées'),
      h('div',{className:'expe-pal-eur-tot-val'},String(tot.nb_pal_envoyees||0))
    ),
    h('div',{className:'expe-pal-eur-tot-card expe-pal-eur-tot-card--ok'},
      h('div',{className:'expe-pal-eur-tot-lbl'},'Retournées'),
      h('div',{className:'expe-pal-eur-tot-val'},String(tot.nb_pal_retournees||0))
    ),
    h('div',{className:'expe-pal-eur-tot-card expe-pal-eur-tot-card--bad'},
      h('div',{className:'expe-pal-eur-tot-lbl'},'En litige'),
      h('div',{className:'expe-pal-eur-tot-val'},_expePalFmt(tot.nb_pal_contestees))
    )
  );

  // Bloc principal : un poste de compte courant par transporteur
  const trpHead = h('tr',null,
    ...['Transporteur','Report','Données','Rendues','Perdues','Solde','Litiges','Dernier mvt',''].map(x=>h('th',null,x))
  );
  const trpRows = recapTrp.length ? recapTrp.map(t=>{
    const solde=_expePalNum(t.solde);
    return h('tr',Object.assign({className:'expe-pal-eur-trp-row'+(solde>0?' expe-pal-eur-trp-row--debt':''),
      title:'Ouvrir le relevé de compte',
      onClick:e=>{
        // Les boutons d'action de la dernière colonne ont leur propre effet :
        // sans ce garde-fou, un clic sur « saisir un mouvement » ouvrirait
        // aussi le relevé derrière la modale.
        if(e.target.closest('button')) return;
        void ouvrirJournalPalettes(t);
      }},_expePalBlocTrp(t)),
      h('td',{style:{fontWeight:'700'}},
        (c=>c?trpTag(t.transporteur||'—',c):(t.transporteur||'—'))(
          (function(){
            const ref=(T.list||[]).find(x=>String(x.id)===String(t.transporteur_id));
            return ref?ref.couleur:null;
          })()
        )),
      h('td',{style:{textAlign:'right',fontFamily:'monospace',color:'var(--muted)'}},t.report?_expePalFmt(t.report):'—'),
      h('td',{style:{textAlign:'right',fontFamily:'monospace'}},_expePalFmt(t.donnees)),
      h('td',{style:{textAlign:'right',fontFamily:'monospace',color:'var(--success)'}},_expePalFmt(t.rendues)),
      h('td',{style:{textAlign:'right',fontFamily:'monospace',color:'var(--danger)'}},t.perdues?_expePalFmt(t.perdues):'—'),
      h('td',{style:{textAlign:'right',fontFamily:'monospace',fontWeight:'800',
        color:solde>0?'var(--warn)':'var(--text)'}},_expePalFmt(solde)),
      h('td',{style:{textAlign:'right'}},
        t.nb_contestations?h('span',{className:'expe-pal-eur-badge expe-pal-eur-badge--perdue',
          title:t.nb_contestations+' contestation(s) ouverte(s)'},_expePalFmt(t.nb_pal_contestees)+' pal.'):'—'),
      h('td',{style:{fontSize:'12px',color:'var(--muted)',whiteSpace:'nowrap'}},t.dernier_mouvement||'—'),
      h('td',{style:{textAlign:'right',whiteSpace:'nowrap'}},
        h('button',{type:'button',className:'expe-pal-eur-act',title:'Relevé de compte',
          onClick:()=>void ouvrirJournalPalettes(t)},iconEl('clipboard',13)),
        expeCanWrite()?h('button',{type:'button',className:'expe-pal-eur-act expe-pal-eur-act--ok',
          title:'Saisir une restitution',
          onClick:()=>ouvrirSaisieMouvementPalettes(t)},iconEl('plus',13)):null)
    );
  }) : [h('tr',null,h('td',{colSpan:9,style:{color:'var(--muted)',padding:'18px',textAlign:'center'}},
    S.expePalettesEuropeLoading?'Chargement…':'Aucun compte palette Europe ouvert.'))];

  // Sous 700 px, les deux sous-onglets où on décide (comptes + départs) passent
  // en cartes. Les deux autres (contestations et récap clients) gardent leur
  // rendu actuel : le récap est déjà en cartes, les contestations sont rares
  // et rester au tableau évite d'ajouter deux nouveaux composants pour rien.
  const modeCartes = expeEnCartes();

  const trpBlock = h('div',{className:'card'},
    h('div',{className:'card-header',style:{display:'flex',gap:'10px',alignItems:'center',flexWrap:'wrap'}},
      h('h3',{className:'expe-mobile-hide-head'},'Comptes transporteurs'),
      h('div',{style:{display:'flex',gap:'8px',alignItems:'center',marginLeft:'auto',flexWrap:'wrap'}},
        expeCanWrite()?h('button',{type:'button',className:'btn btn-ghost',style:{fontSize:'12px',padding:'6px 12px'},
          onClick:()=>ouvrirSaisieMouvementPalettes(null)},iconEl('plus',13),' Mouvement'):null,
        expeCanWrite()?h('button',{type:'button',className:'btn btn-ghost',style:{fontSize:'12px',padding:'6px 12px'},
          onClick:()=>ouvrirSaisieContestation(null)},iconEl('alert-circle',13),' Contestation'):null
      )
    ),
    h('div',{style:{padding:'0 18px 10px',fontSize:'11px',color:'var(--muted)'}},
      'Solde = report + données − rendues − perdues. Une palette contestée reste dans le solde tant que le litige n’est pas tranché.'),
    modeCartes
      ? h('div',{style:{padding:'12px'}},
          recapTrp.length
            ? h('div',{className:'expe-cartes'},...recapTrp.map(expeCarteCompteTrp))
            : h('div',{className:'msf-empty'},
                S.expePalettesEuropeLoading?'Chargement…':'Aucun compte palette Europe ouvert.'))
      : h('div',{style:{overflowX:'auto'}},
          h('table',{className:'table-std expe-pal-eur-trp-table'},h('thead',null,trpHead),h('tbody',null,...trpRows)))
  );

  // Bloc contestations — le registre qui sert à réclamer
  const cData = S.expePalContestations || {contestations:[], totaux:{}};
  const cRows = (cData.contestations||[]);
  const contestFiltre = h('select',{
    className:'expe-pal-statut',
    value:S.expePalContestStatut||'ouverte',
    onChange:e=>{ S.expePalContestStatut=e.target.value; void loadExpePalContestations(); }
  });
  [['ouverte','Ouvertes'],['resolue','Résolues'],['abandonnee','Abandonnées'],['','Toutes']].forEach(([v,l])=>{
    const o=h('option',{value:v},l);
    if((S.expePalContestStatut||'ouverte')===v)o.selected=true;
    contestFiltre.appendChild(o);
  });
  const contestBlock = h('div',{className:'card'},
    h('div',{className:'card-header',style:{display:'flex',gap:'10px',alignItems:'center',flexWrap:'wrap'}},
      h('h3',{className:'expe-mobile-hide-head'},'Contestations de palettes'),
      h('div',{style:{display:'flex',gap:'8px',alignItems:'center',marginLeft:'auto'}},
        contestFiltre,
        expeCanWrite()?h('button',{type:'button',className:'btn btn-ghost',style:{fontSize:'12px',padding:'6px 12px'},
          onClick:()=>ouvrirSaisieContestation(null)},iconEl('plus',13),' Ajouter'):null)
    ),
    h('div',{style:{overflowX:'auto'}},
      h('table',{className:'table-std'},
        h('thead',null,h('tr',null,...['Date','Transporteur','Récépissé','Client','Pal.','Cause','Statut',''].map(x=>h('th',null,x)))),
        h('tbody',null,...(cRows.length?cRows.map(c=>h('tr',null,
          h('td',{style:{whiteSpace:'nowrap'}},(c.date_contestation||'').slice(0,10)),
          h('td',{style:{fontWeight:'600'}},escHtml(c.transporteur_nom||'—')),
          h('td',{style:{fontFamily:'monospace',fontSize:'12px'}},escHtml(c.recepisse||'—')),
          h('td',null,escHtml(c.client||'—')),
          h('td',{style:{textAlign:'right',fontWeight:'700'}},_expePalFmt(c.nb_palette)),
          h('td',{style:{fontSize:'12px',color:'var(--text2)'}},escHtml(c.cause||'—')),
          h('td',null,h('span',{className:'expe-pal-eur-badge expe-pal-eur-badge--'+
            (c.statut==='ouverte'?'en_attente':(c.statut==='resolue'?'retournee':'perdue'))},
            c.statut==='ouverte'?'Ouverte':(c.statut==='resolue'?'Résolue':'Abandonnée'))),
          h('td',{className:'expe-pal-eur-acts-cell'},expeCanWrite()?h('div',{className:'expe-pal-eur-acts'},
            c.statut!=='resolue'?h('button',{type:'button',className:'expe-pal-eur-act expe-pal-eur-act--ok',
              title:'Marquer résolue (palettes récupérées ou remboursées)',
              onClick:()=>void expePatchContestation(c.id,{statut:'resolue'})},iconEl('check-circle',13)):null,
            c.statut!=='abandonnee'?h('button',{type:'button',className:'expe-pal-eur-act expe-pal-eur-act--bad',
              title:'Abandonner la réclamation',
              onClick:()=>{ if(confirm('Abandonner cette réclamation ?')) void expePatchContestation(c.id,{statut:'abandonnee'}); }
            },iconEl('x',13)):null,
            c.statut!=='ouverte'?h('button',{type:'button',className:'expe-pal-eur-act',title:'Rouvrir',
              onClick:()=>void expePatchContestation(c.id,{statut:'ouverte'})},iconEl('rotate-ccw',12)):null
          ):null)
        )):[h('tr',null,h('td',{colSpan:8,style:{color:'var(--muted)',padding:'18px',textAlign:'center'}},
          'Aucune contestation pour ce filtre.'))]))
      ))
  );

  // Filtres
  const statutSel = h('select',{
    className:'expe-pal-statut',
    value:S.expePalettesEuropeStatutFilter||'',
    onChange:e=>{
      S.expePalettesEuropeStatutFilter = e.target.value;
      void loadExpePalettesEurope();
    }
  });
  ['','en_attente','retournee','perdue'].forEach(v=>{
    const lbl = v===''?'Tous statuts':_expePalEuropeStatutLabel(v);
    const opt = h('option',{value:v},lbl);
    if((S.expePalettesEuropeStatutFilter||'')===v) opt.selected=true;
    statutSel.appendChild(opt);
  });

  const searchInp = h('input',{
    id:'expe-pal-eur-search',
    type:'search',
    placeholder:'Rechercher (client, ARC, BL…)',
    value:S.expePalettesEuropeQuery||'',
    style:{flex:'1',minWidth:'240px',padding:'8px 12px',borderRadius:'8px',
      border:'1px solid var(--border)',background:'var(--bg)',color:'var(--text)',fontSize:'13px'}
  });
  let _palEurSearchT = null;
  searchInp.addEventListener('input',e=>{
    S.expePalettesEuropeQuery = e.target.value;
    if(_palEurSearchT) clearTimeout(_palEurSearchT);
    _palEurSearchT = setTimeout(()=>void loadExpePalettesEurope(), 380);
  });

  // Vue récap par client (cards)
  const recapCards = recap.length ? h('div',{className:'expe-pal-eur-recap'},
    ...recap.map(r=>{
      const solde = (parseFloat(r.nb_pal_en_attente)||0);
      return h('div',{className:'expe-pal-eur-recap-card'+(solde>0?' expe-pal-eur-recap-card--debt':'')},
        h('div',{className:'expe-pal-eur-recap-client'},r.client||'—'),
        h('div',{className:'expe-pal-eur-recap-row'},
          h('span',{className:'expe-pal-eur-recap-lbl'},'Envoyées'),
          h('span',{className:'expe-pal-eur-recap-val'},String(r.nb_pal_envoyees||0))
        ),
        h('div',{className:'expe-pal-eur-recap-row'},
          h('span',{className:'expe-pal-eur-recap-lbl'},'Retournées'),
          h('span',{className:'expe-pal-eur-recap-val expe-pal-eur-recap-val--ok'},String(r.nb_pal_retournees||0))
        ),
        h('div',{className:'expe-pal-eur-recap-row'},
          h('span',{className:'expe-pal-eur-recap-lbl'},'Perdues'),
          h('span',{className:'expe-pal-eur-recap-val expe-pal-eur-recap-val--bad'},String(r.nb_pal_perdues||0))
        ),
        h('div',{className:'expe-pal-eur-recap-row expe-pal-eur-recap-row--solde'},
          h('span',{className:'expe-pal-eur-recap-lbl'},'En attente'),
          h('span',{className:'expe-pal-eur-recap-val'+(solde>0?' expe-pal-eur-recap-val--warn':'')},String(solde))
        ),
        h('button',{type:'button',className:'btn-ghost',
          style:{fontSize:'11px',padding:'4px 8px',marginTop:'8px',width:'100%'},
          onClick:()=>{S.expePalettesEuropeClientFilter = r.client || ''; void loadExpePalettesEurope();}
        },'Filtrer ses départs')
      );
    })
  ) : h('div',{style:{padding:'18px',color:'var(--muted)',fontSize:'13px',textAlign:'center'}},
    'Aucune palette Europe enregistrée.');

  // Tableau des départs palette Europe — en-têtes triables.
  // Le tri est CLIENT et non serveur : la liste est déjà entièrement chargée
  // (elle est bornée par les filtres), un aller-retour réseau pour réordonner
  // une centaine de lignes serait un temps d'attente sans contrepartie.
  const PAL_COLS = [
    {lbl:'Date enl.',   key:'date_enlevement', type:'txt'},
    {lbl:'Client',      key:'client',          type:'txt'},
    {lbl:'Transp.',     key:'transporteur',    type:'txt'},
    {lbl:'ARC',         key:'arc',             type:'txt'},
    {lbl:'N° BL',       key:'no_bl',           type:'txt'},
    {lbl:'Pal.',        key:'nb_palette',      type:'num'},
    {lbl:'Statut',      key:'palette_europe_statut', type:'txt'},
    {lbl:'Date retour', key:'palette_europe_date_retour', type:'txt'},
    {lbl:'Note',        key:null},
    {lbl:'Actions',     key:null},
  ];
  const sortKey = S.expePalSortKey || 'date_enlevement';
  const sortDir = S.expePalSortDir || 'desc';
  const head = h('tr',null,
    ...PAL_COLS.map(c=>{
      if(!c.key) return h('th',null,c.lbl);
      const actif = sortKey===c.key;
      const th = h('th',{className:'expe-sort-th'+(actif?' expe-sort-th--on':''),
        title:'Trier par '+c.lbl,
        onClick:()=>set({
          expePalSortKey:c.key,
          // Reclic sur la même colonne = on inverse. Colonne différente = on
          // repart en croissant, sauf sur les dates où le récent d'abord est
          // ce qu'on veut voir neuf fois sur dix.
          expePalSortDir: actif ? (sortDir==='asc'?'desc':'asc')
                                : (c.key.indexOf('date')===0||c.key.indexOf('_date')>0?'desc':'asc')
        })});
      th.appendChild(document.createTextNode(c.lbl));
      th.appendChild(h('span',{className:'expe-sort-arrow'}, actif?(sortDir==='asc'?'▲':'▼'):'⇅'));
      return th;
    })
  );
  const _palSortType = (PAL_COLS.find(c=>c.key===sortKey)||{}).type || 'txt';
  departs = departs.slice().sort((a,b)=>{
    let va=a[sortKey], vb=b[sortKey];
    if(_palSortType==='num'){
      va=_expePalNum(va); vb=_expePalNum(vb);
    }else{
      // Les cellules vides finissent toujours en bas, quel que soit le sens :
      // une ligne sans date de retour n'est ni « avant » ni « après », elle
      // n'a rien à dire et ne doit pas polluer le haut du tableau.
      va=(va==null?'':String(va)).toLowerCase(); vb=(vb==null?'':String(vb)).toLowerCase();
      if(!va&&vb) return 1;
      if(va&&!vb) return -1;
    }
    if(va<vb) return sortDir==='asc'?-1:1;
    if(va>vb) return sortDir==='asc'?1:-1;
    return (a.id||0)-(b.id||0);
  });
  const bodyRows = departs.length ? departs.map(r=>{
    const statut = r.palette_europe_statut || 'en_attente';
    const noteInp = expePalNoteInput(r);
    const dateInp = expePalDateRetourInput(r, statut);
    return h('tr',null,
      h('td',null,(r.date_enlevement||'').slice(0,10)),
      h('td',null,r.client||'—'),
      h('td',null,(c=>c?trpTag(r.transporteur||'—',c):(r.transporteur||'—'))(trpColorFromRow(r))),
      h('td',{style:{fontFamily:'monospace',fontSize:'12px'}},r.arc||'—'),
      h('td',{style:{fontFamily:'monospace',fontSize:'12px'}},r.no_bl||'—'),
      h('td',{style:{textAlign:'right',fontWeight:'700'}},r.nb_palette!=null?String(r.nb_palette):'—'),
      h('td',null,_expePalEuropeStatutBadge(statut)),
      h('td',null,dateInp),
      h('td',{style:{minWidth:'140px'}},noteInp),
      h('td',{className:'expe-pal-eur-acts-cell'},
        h('div',{className:'expe-pal-eur-acts'},...expePalActionsBoutons(r, statut))
      )
    );
  }) : [h('tr',null,h('td',{colSpan:10,style:{color:'var(--muted)',padding:'18px',textAlign:'center'}},
    S.expePalettesEuropeLoading?'Chargement…':'Aucun départ palette Europe pour ces filtres'))];

  // Bloc Suivi : filtre + tableau détaillé
  const suiviBlock = h('div',{className:'card'},
    h('div',{className:'card-header',style:{display:'flex',gap:'10px',alignItems:'center',flexWrap:'wrap'}},
      h('h3',{className:'expe-mobile-hide-head'},'Départs détaillés'),
      h('div',{style:{display:'flex',gap:'10px',alignItems:'center',marginLeft:'auto',flexWrap:'wrap'}},
        statutSel,
        searchInp,
        S.expePalettesEuropeClientFilter ? h('button',{type:'button',className:'btn-ghost',
          style:{fontSize:'12px',padding:'4px 10px'},
          onClick:()=>{S.expePalettesEuropeClientFilter=''; void loadExpePalettesEurope();}
        },'× Filtre : '+S.expePalettesEuropeClientFilter) : null
      )
    ),
    modeCartes
      ? h('div',{style:{padding:'12px'}},
          departs.length
            ? h('div',{className:'expe-cartes'},...departs.map(expeCartePalDepart))
            : h('div',{className:'msf-empty'},
                S.expePalettesEuropeLoading?'Chargement…':'Aucun départ palette Europe pour ces filtres'))
      : h('div',{style:{overflowX:'auto'}},
          h('table',{className:'table-std expe-departs-table'},
            h('thead',null,head),
            h('tbody',null,...bodyRows)
          )
    )
  );

  // Bloc Récap : cards par client
  const recapBlock = h('div',{className:'card'},
    h('div',{className:'card-header'},
      h('h3',{className:'expe-mobile-hide-head'},'Récap par client'),
      h('div',{style:{fontSize:'11px',color:'var(--muted)',marginLeft:'auto'}},
        recap.length+' client'+(recap.length>1?'s':'')+' avec palette Europe')
    ),
    h('div',{style:{padding:'14px 18px'}}, recapCards)
  );

  const blocs = {transporteurs:trpBlock, contest:contestBlock, recap:recapBlock, suivi:suiviBlock};
  return h('div',null,
    subNav,
    totauxBlock,
    blocs[subTab] || trpBlock
  );
}

function renderExpeSuiviDeparts(){
  const btnBarStyle={display:'flex',gap:'10px',alignItems:'center',flexWrap:'wrap'};
  const btnPairStyle={
    minWidth:'160px',
    padding:'10px 16px',
    fontSize:'13px',
    borderRadius:'10px',
    fontWeight:'800',
    whiteSpace:'nowrap',
    display:'inline-flex',
    alignItems:'center',
    justifyContent:'center',
    gap:'8px',
    lineHeight:1
  };
  const topBar=h('div',{className:'card',style:{marginBottom:'12px'},'data-bloc-entete':''},
    h('div',{className:'card-header',style:{display:'flex',justifyContent:'flex-start',alignItems:'center',gap:'12px',flexWrap:'wrap'}},
      h('h3',{className:'expe-mobile-hide-head'},'Départs programmés'),
      expeCanWrite()?h('div',{style:btnBarStyle},
        h('button',{className:'btn',type:'button',style:btnPairStyle,onClick:()=>expeOpenDepartModal(null,'new')},iconEl('plus',14),' Ajouter')
      ):null
    )
  );
  // Sous 700 px, le tableau n'est pas construit du tout : un tableau caché
  // en display:none reste assemblé à chaque rendu, pour rien.
  // Bloc capturable en widget d'accueil (app/services/blocs_registre.py).
  const blocAttrs={'data-bloc':'expe.departs.programmes','data-bloc-valeur-lignes':String((S.expeDepartList||[]).length)};
  if(expeEnCartes()) return h('div',blocAttrs,topBar,expeCartesDeparts('jour'));
  const rows=expeDepartsOrdonnes(S.expeDepartList);
  // Sept colonnes au lieu de quatorze. Le reste n'a pas disparu : il est dans
  // le dépliant. Quatorze colonnes dont la moitié est tronquée par une ellipse
  // ne renseignent sur rien — un n° de BL coupé à « 993870… » ne permet ni de
  // lire, ni de comparer, ni de retrouver.
  const head=h('tr',null,
    ...['','Date enl.','Transporteur','Client','Destination','N° BL','Pal.','Dossier',''].map(t=>h('th',null,t))
  );
  const COLSPAN = 9;
  const formatDateFr = expeDateFr;
  let prevDate=null;
  const bodyRows=[];
  rows.forEach(r=>{
    const dateEnl=(r.date_enlevement||'').slice(0,10);
    const groupe=expeDepartGroupe(r);
    if(groupe!==prevDate){
      bodyRows.push(
        h('tr',{className:'expe-day-sep-row'},
          h('td',{colSpan:COLSPAN,className:'expe-day-sep-cell'},
            groupe==='rdv'
              ? h('span',{className:'expe-day-sep-label expe-day-sep-label--rdv'},EXPE_RDV_LIBELLE)
              : h('span',{className:'expe-day-sep-label'},formatDateFr(dateEnl))
          )
        )
      );
      prevDate=groupe;
    }
    const isHl=S.expeDepartHighlightId&&Number(S.expeDepartHighlightId)===Number(r.id);
    const ouvert = expeRowIsOpen(r.id);
    bodyRows.push(h('tr',{className:'expe-row-main'+(isHl?' expe-depart-hl':''),
        onClick:(e)=>{ if(!e.target.closest('button')) expeToggleRow(r.id); }},
      h('td',{style:{width:'22px',textAlign:'center'}},
        h('span',{className:'expe-row-chevron'+(ouvert?' is-open':'')},'▶')),
      h('td',{title:dateEnl},dateEnl),
      h('td',{title:r.transporteur||''},(c=>c?trpTag(r.transporteur||'—',c):(r.transporteur||'—'))(trpColorFromRow(r))),
      h('td',{title:r.client||''},h('span',{className:'expe-badge-devis-wrap'},r.client||'—',expeDevisBadge(r))),
      h('td',{style:{fontSize:'12px'},title:r.code_postal_destination||''},r.code_postal_destination||'—'),
      h('td',{style:{fontFamily:'monospace',fontSize:'12px'},title:r.no_bl||''},
        h('span',{className:'expe-bl-cell'},h('span',{className:'expe-bl-num'},r.no_bl||'—'),expeBlArcBadge(r),expeDepartBoutonBl(r))),
      h('td',{title:expePaletteTypeLabel(r)||''},
        (r.nb_palette!=null?String(r.nb_palette):'—'),
        h('span',{style:{color:'var(--muted)',fontSize:'11px'}},' '+(expePaletteTypeLabel(r)||''))),
      h('td',null,expeDossierCell(r)),
      expeCanWrite()?(function(){
        return h('td',{className:'expe-dep-actions-td'},expeDepartActionsRangee(r,'jour'));
      })():h('td',null,'—')
    ));
    if(ouvert) bodyRows.push(expeRowDetail(r, COLSPAN));
  });
  const body=rows.length?bodyRows:[h('tr',null,h('td',{colSpan:COLSPAN,style:{color:'var(--muted)'}},S.expeDepartLoading?'Chargement…':'Aucun départ en attente pour ce jour'))];
  // Colgroup : force la répartition des largeurs (table-layout:fixed). Toutes en % pour
  // s'adapter à la largeur du conteneur sans jamais dépasser.
  const departsCols=[
    ['chev','3%'],['date','9%'],['transp','8%'],['client','18%'],['dest','8%'],
    ['bl','17%'],['pal','9%'],['dossier','13%'],['acts','15%']
  ];
  const colgroup=h('colgroup',null,...departsCols.map(([c,w])=>h('col',{className:'expe-col-'+c,style:{width:w}})));
  const listCard=h('div',{className:'card'},
    h('div',{className:'card-header','data-bloc-entete':''},h('h3',{className:'expe-mobile-hide-head'},'Départs programmés (en attente de validation)')),
    h('div',{className:'expe-departs-tbl-wrap'},h('table',{className:'table-std expe-departs-table'},colgroup,h('thead',null,head),h('tbody',null,...body)))
  );
  return h('div',blocAttrs,topBar,listCard);
}

// ── Prise de RDV par transporteur ────────────────────────────────
// Un départ coché « Prise de RDV par transporteur » attend que le transporteur
// fixe la date avec le client : il n'appartient à aucun jour. Le suivi le range
// dans une section à part, en tête, avant les sections par jour.
const EXPE_RDV_LIBELLE='Prise de RDV par transporteur';
function expeDepartGroupe(r){
  return Number(r&&r.rdv_transporteur) ? 'rdv' : (r&&r.date_enlevement||'').slice(0,10);
}
function expeDepartsOrdonnes(rows){
  const l=Array.isArray(rows)?rows:[];
  return l.filter(r=>Number(r.rdv_transporteur)).concat(l.filter(r=>!Number(r.rdv_transporteur)));
}

// Libellés des claims — copie locale du référentiel de config.py. MyExpé ne
// sert pas à choisir un claim, seulement à le lire : un mot suffit.
const EXPE_FSC_LABELS = {
  fsc_100:'FSC 100%', fsc_mix:'FSC Mix', fsc_mix_credit:'FSC Mix Credit',
  fsc_recycled:'FSC Recycled'
};

function expeFscBadge(r){
  if(!r || !Number(r.fsc_requis)) return null;
  const t = (r.fsc_type_requis||'').trim();
  const lbl = EXPE_FSC_LABELS[t] || '';
  return h('span',{className:'expe-fsc-badge',
    title:'Dossier certifié'+(lbl?' — '+lbl:'')+'. La matière consommée doit être conforme.'},
    'FSC', lbl?' · '+lbl:'');
}

function expeFscBadgeHtml(d){
  if(!d || !Number(d.fsc_requis)) return '';
  const t = (d.fsc_type_requis||'').trim();
  const lbl = EXPE_FSC_LABELS[t] || '';
  return '<span class="expe-fsc-badge">FSC'+(lbl?' · '+escHtml(lbl):'')+'</span>';
}

// ── Ligne dépliable ──────────────────────────────────────────────
// Le tableau garde ce qu'on compare d'une ligne à l'autre ; le dépliant porte
// ce qu'on lit sur UNE ligne à la fois. Rien n'est supprimé, tout est lisible.
/* Rendu carte : vrai en dessous de 700 px.

   Le choix est fait au moment du render(), donc une rotation du téléphone ne
   changerait rien sans cet écouteur — c'est le défaut de tous les rendus
   conditionnels du dépôt (html.py:5243, planning_rh_page.py:1422). */
var _expeMqCartes=null;
function expeEnCartes(){
  try{
    if(!_expeMqCartes){
      _expeMqCartes=window.matchMedia('(max-width:700px)');
      var _maj=function(){ if(S.app==='expe' && typeof render==='function') render(); };
      if(_expeMqCartes.addEventListener)_expeMqCartes.addEventListener('change',_maj);
      else if(_expeMqCartes.addListener)_expeMqCartes.addListener(_maj);
    }
    return !!_expeMqCartes.matches;
  }catch(e){ return false; }
}

function expeDateFr(iso){
  if(!iso||iso.length<10)return iso||'—';
  const d=new Date(iso+'T00:00:00');
  const jours=['Dimanche','Lundi','Mardi','Mercredi','Jeudi','Vendredi','Samedi'];
  const mois=['janvier','février','mars','avril','mai','juin','juillet','août','septembre','octobre','novembre','décembre'];
  return jours[d.getDay()]+' '+d.getDate()+' '+mois[d.getMonth()]+' '+d.getFullYear();
}

/* Bouton principal d'un départ : Valider (programmé) ou Invalider (historique).
   Les autres actions sont dans expeDepartMenuItems, une seule liste pour le
   menu « ⋯ » du tableau et pour la carte sur téléphone : deux listes, c'est une
   action qui existe sur un écran et pas sur l'autre sans que personne ne s'en
   aperçoive. */
function expeDepartBoutons(r, ctx){
  const hist = ctx==='historique';
  const principal = hist
    ? h('button',{className:'btn expe-dep-invalider-btn',type:'button',
        title:'Annuler la validation et remettre ce départ dans le suivi du jour',
        onClick:()=>void expeInvaliderDepart(r.id)},'Invalider')
    : h('button',{className:'btn expe-dep-valider-btn',type:'button',
        title:'Valider ce départ et l\'archiver dans l\'historique',
        onClick:()=>expeValiderDepart(r.id)},'Valider');
  return {principal:principal};
}

// ── Rangée d'actions d'une ligne de départ (tableaux, bureau) ─────────
// Une seule rangée : Modifier, Documents, le menu « ⋯ », puis Valider ou
// Invalider. Le reste (dupliquer, comparer, devis, avis, supprimer) vit dans
// le menu, nommé en toutes lettres. Supprimer y est séparé et en rouge, loin
// de Modifier. Le menu est posé sur <body> en position fixe : le tableau est
// dans un conteneur `overflow-x:auto` qui rognerait tout ce qui en dépasse
// (même raison que l'infobulle, voir expeTipShow).
function expeDepartMenuItems(r, ctx){
  const hist = ctx==='historique';
  const recharger = hist ? loadExpeDepartHistorique : loadExpeDepartJour;
  const items=[];
  items.push({icone:iconEl('copy',16),libelle:'Dupliquer',
    action:()=>expeOpenDepartModal(r,'new')});
  if(!hist && r.code_postal_destination && (r.poids_total_kg||r.nb_palette)){
    items.push({icone:expeCompareIcon(16),libelle:'Comparer les tarifs',
      action:()=>ouvrirComparateurDepuisDepart(r.id,parseFloat(r.poids_total_kg)||0,parseFloat(r.nb_palette)||0,String(r.code_postal_destination||''))});
  }
  if(!hist && r.code_postal_destination){
    items.push({icone:expeDevisIcon(16),libelle:'Demander un devis',
      action:()=>ouvrirDevisDepuisDepart(r.id,parseFloat(r.poids_total_kg)||0,parseFloat(r.nb_palette)||0,String(r.code_postal_destination||''))});
  }
  if(r.source_devis_demande_id){
    items.push({icone:iconEl('external',16),libelle:'Rouvrir la demande de devis',
      action:()=>{set({expeTab:'devis'});setTimeout(()=>void ouvrirDetailDemande(r.source_devis_demande_id),50);}});
  }
  if(r.transporteur||r.transporteur_id){
    items.push({sep:true});
    items.push({icone:expeIconPouce(16),libelle:'Apprécier le transporteur',cls:'ok',
      action:()=>expeOuvrirAvis(r,'appreciation')});
    items.push({icone:expeIconAlerte(16),libelle:'Signaler un incident',cls:'alerte',
      action:()=>expeOuvrirAvis(r,'alerte')});
  }
  items.push({sep:true});
  items.push({icone:iconEl('trash',16),libelle:'Supprimer le départ',cls:'danger',
    action:async()=>{
      if(!confirm('Supprimer ce départ ?')) return;
      try{
        await api('/api/expe/departs/'+r.id,{method:'DELETE'});
        toast('Départ supprimé');
        await recharger();
      }catch(e){toast(e.message||'Suppression impossible','error');}
    }});
  return items;
}

let _expeMenuEl=null, _expeMenuBtn=null;
function expeMenuFermer(){
  if(_expeMenuEl){_expeMenuEl.remove();_expeMenuEl=null;}
  if(_expeMenuBtn){_expeMenuBtn.classList.remove('est-ouvert');_expeMenuBtn.setAttribute('aria-expanded','false');_expeMenuBtn=null;}
  document.removeEventListener('mousedown',_expeMenuDehors,true);
  document.removeEventListener('keydown',_expeMenuTouche,true);
  window.removeEventListener('scroll',expeMenuFermer,true);
  window.removeEventListener('resize',expeMenuFermer);
}
function _expeMenuDehors(e){
  if(_expeMenuEl&&_expeMenuEl.contains(e.target))return;
  if(_expeMenuBtn&&_expeMenuBtn.contains(e.target))return;
  expeMenuFermer();
}
function _expeMenuTouche(e){
  if(!_expeMenuEl)return;
  const boutons=[..._expeMenuEl.querySelectorAll('button')];
  const i=boutons.indexOf(document.activeElement);
  if(e.key==='Escape'){e.preventDefault();const b=_expeMenuBtn;expeMenuFermer();if(b)b.focus();}
  else if(e.key==='ArrowDown'){e.preventDefault();(boutons[i+1]||boutons[0]).focus();}
  else if(e.key==='ArrowUp'){e.preventDefault();(boutons[i-1]||boutons[boutons.length-1]).focus();}
}
function expeMenuOuvrir(btn, items){
  const dejaOuvert=_expeMenuBtn===btn;
  expeMenuFermer();
  expeTipHide();
  if(dejaOuvert)return;
  const menu=h('div',{className:'expe-dep-menu',role:'menu'},
    ...items.map(it=>it.sep
      ?h('div',{className:'expe-dep-menu-sep'})
      :h('button',{type:'button',role:'menuitem',className:'expe-dep-menu-item'+(it.cls?' '+it.cls:''),
          onClick:e=>{e.stopPropagation();expeMenuFermer();it.action();}},
          h('span',{className:'expe-dep-menu-ico'},it.icone),h('span',null,it.libelle))));
  // Un séparateur en tête ou en double ne sépare rien.
  [...menu.children].forEach((c,i,a)=>{
    if(c.className==='expe-dep-menu-sep'&&(i===0||i===a.length-1||a[i-1].className==='expe-dep-menu-sep'))c.remove();
  });
  document.body.appendChild(menu);
  const rb=btn.getBoundingClientRect(), rm=menu.getBoundingClientRect(), marge=8;
  let haut=rb.bottom+6;
  if(haut+rm.height>window.innerHeight-marge)haut=Math.max(marge,rb.top-rm.height-6);
  let gauche=rb.right-rm.width;
  gauche=Math.max(marge,Math.min(gauche,window.innerWidth-rm.width-marge));
  menu.style.top=Math.round(haut)+'px';
  menu.style.left=Math.round(gauche)+'px';
  _expeMenuEl=menu;_expeMenuBtn=btn;
  btn.classList.add('est-ouvert');btn.setAttribute('aria-expanded','true');
  document.addEventListener('mousedown',_expeMenuDehors,true);
  document.addEventListener('keydown',_expeMenuTouche,true);
  window.addEventListener('scroll',expeMenuFermer,true);
  window.addEventListener('resize',expeMenuFermer);
  const premier=menu.querySelector('button');
  if(premier)premier.focus();
}

// « 1 BL · 2 Facture transporteur » — détail du trombone, dans l'ordre des types.
function expeDocsResume(docs){
  const n={};
  (docs||[]).forEach(d=>{n[d.type_doc]=(n[d.type_doc]||0)+1;});
  return Object.keys(EXPE_DEP_TYPES_DOC).filter(t=>n[t])
    .map(t=>n[t]+' '+EXPE_DEP_TYPES_DOC[t]).join(' · ');
}

function expeDepartActionsRangee(r, ctx){
  const nDocs=(r.documents||[]).length;
  const b=expeDepartBoutons(r, ctx);
  const modifier=h('button',{className:'btn-ghost expe-dep-ab',type:'button',
    title:'Modifier ce départ',onClick:()=>expeOpenDepartModal(r,'edit')},iconEl('edit',16));
  const docs=h('button',{className:'btn-ghost expe-dep-ab expe-dep-docs-btn'+(nDocs?' a-docs':''),type:'button',
    title:nDocs?('Documents du départ : '+expeDocsResume(r.documents)):'Joindre des documents',
    onClick:e=>{e.stopPropagation();expeOuvrirDocuments(r);}},
    iconEl('paperclip',16),nDocs?h('span',{className:'expe-dep-docs-n'},String(nDocs)):null);
  const plus=h('button',{className:'btn-ghost expe-dep-ab expe-dep-plus',type:'button',
    title:'Autres actions','aria-haspopup':'menu','aria-expanded':'false',
    onClick:e=>{e.stopPropagation();expeMenuOuvrir(e.currentTarget,expeDepartMenuItems(r,ctx));}},
    iconEl('more-horizontal',18));
  return h('div',{className:'expe-dep-actions-cell expe-dep-rangee'},modifier,docs,plus,b.principal);
}

function expeRowIsOpen(id){
  return !!(S.expeDepartRowsOpen && S.expeDepartRowsOpen[String(id)]);
}
function expeToggleRow(id){
  const cur = Object.assign({}, S.expeDepartRowsOpen||{});
  const k = String(id);
  if(cur[k]) delete cur[k]; else cur[k]=1;
  set({expeDepartRowsOpen:cur});
}

function expeDossierCell(r){
  const ds = Array.isArray(r.dossiers) ? r.dossiers : [];
  if(!ds.length){
    if(Number(r.sans_dossier)) return h('span',{className:'expe-field-note',
      title:'Envoi déclaré non lié à une production'},'Hors prod.');
    return h('span',{style:{color:'#c2410c',fontWeight:'600',fontSize:'11.5px'},
      title:'Ni dossier rattaché, ni motif déclaré'},'À rattacher');
  }
  const premier = ds[0].reference || ('#'+ds[0].planning_entry_id);
  const reste = ds.length>1 ? ' +'+(ds.length-1) : '';
  return h('span',{className:'expe-badge-devis-wrap',
    title:ds.map(x=>x.reference||('#'+x.planning_entry_id)).join(' · ')},
    h('span',{style:{fontFamily:'monospace',fontSize:'12px'}},premier+reste),
    Number(r.fsc_mixte)
      ? h('span',{className:'expe-fsc-badge expe-fsc-badge--mixte',
          title:'Vente mixte : claim à porter ligne par ligne'},'FSC mixte')
      : expeFscBadge(r));
}

function expeDetailPaires(r){
  const ds = Array.isArray(r.dossiers) ? r.dossiers : [];
  const dossiersTxt = ds.length
    ? ds.map(x=>(x.reference||('#'+x.planning_entry_id))
        + (Number(x.fsc_requis)?' (FSC'+(EXPE_FSC_LABELS[x.fsc_type_requis]?' '+EXPE_FSC_LABELS[x.fsc_type_requis]:'')+')':'')).join('  ·  ')
    : (Number(r.sans_dossier)
        ? 'Non lié à une production — '+(EXPE_MOTIF_LABELS[r.sans_dossier_motif]||r.sans_dossier_motif||'motif non précisé')
        : 'Aucun dossier rattaché, aucun motif déclaré');
  return [
    ['Dossiers de production', dossiersTxt],
    ['ARC', r.arc],
    ['Réf. SIFA', r.ref_sifa],
    ['N° récépissé', r.no_cde_transport],
    ['Affréteurs', r.affreteurs],
    ['Type de palette', expePaletteTypeLabel(r)],
    ['Poids total', r.poids_total_kg!=null?(r.poids_total_kg+' kg'):null],
    ['Livraison prévue', (r.date_livraison||'').slice(0,10)],
    ['Chargement', (r.date_chargement||'').slice(0,10)],
    ['Prise de RDV', Number(r.rdv_transporteur)?'Par le transporteur':'—'],
    ['Palette Europe', Number(r.palette_europe)?'Suivie au retour':'—']
  ];
}

function expeDetailDl(r, cls){
  const dl = (lbl, val) => h('div',null,
    h('dt',null,lbl), h('dd',null, (val==null||val==='')?'—':String(val)));
  return h('dl',{className:cls||'expe-row-detail'},
    ...expeDetailPaires(r).map(p=>dl(p[0],p[1])));
}

function expeRowDetail(r, colspan){
  return h('tr',{className:'expe-row-detail-row'},
    h('td',{colSpan:colspan,className:'expe-row-detail-cell'}, expeDetailDl(r), expeDepartDocuments(r))
  );
}

// ── Documents d'un départ (BL, facture transporteur, autre) ─────────
// Même geste que les pièces fournisseur d'une réception MyStock. Un départ
// programmé ou validé porte ses documents ; invalidé, il les garde. On les
// joint depuis trois endroits : le bouton à côté du N° BL, le dépliant de la
// ligne, et la fenêtre de création / modification du départ.
const EXPE_DEP_TYPES_DOC = __DEPART_TYPES_DOC__;

function expeDepartDocsRecharger(){
  if((S.expeDepartSubTab||'jour')==='historique') return loadExpeDepartHistorique(false);
  return loadExpeDepartJour();
}

function expeChoisirFichierDoc(cb){
  const inp=document.createElement('input');
  inp.type='file';
  inp.accept='.pdf,.jpg,.jpeg,.png';
  inp.style.display='none';
  inp.addEventListener('change',()=>{
    const f=inp.files&&inp.files[0];
    inp.remove();
    if(f) cb(f);
  });
  document.body.appendChild(inp);
  inp.click();
}

async function expeEnvoyerDocDepart(departId, typeDoc, f){
  const fd=new FormData();
  fd.append('type_doc',typeDoc);
  fd.append('fichier',f);
  return await api('/api/expe/departs/'+departId+'/documents',{method:'POST',body:fd});
}

async function expeDepartRetirerDocument(departId, d){
  if(!confirm('Retirer « '+(d.nom_origine||'ce fichier')+' » du départ ?')) return null;
  try{
    const res=await api('/api/expe/departs/'+departId+'/documents/'+d.id,{method:'DELETE'});
    if(!res) return null;
    showToast('Document retiré.','success');
    return res;
  }catch(e){
    showToast(e.message||'Retrait impossible.','danger');
    return null;
  }
}

// Colonne N° BL : l'état du BL et lui seul. Les autres documents (facture,
// autre) se comptent sur le trombone de la rangée d'actions, pas ici.
//   pas de BL joint → « + BL » bordé (ouvre la fenêtre sur le type BL) ;
//   BL joint        → « BL ✓ » plein, nom du fichier au survol.
// `statique` : version sans bouton, pour la tête de carte (déjà un bouton).
function expeDepartBoutonBl(r, statique){
  const bls=(r.documents||[]).filter(d=>d.type_doc==='bl');
  const aBl=bls.length>0;
  const ecrire=expeCanWrite();
  const titre=aBl
    ?'BL joint : '+bls.map(d=>d.nom_origine||'fichier').join(', ')
    :'Joindre le fichier du BL';
  const contenu=aBl?['BL ✓']:[iconEl('plus',12),'BL'];
  if(statique||!ecrire){
    return aBl?h('span',{className:'expe-bl-etat a-bl',title:titre},...contenu):null;
  }
  return h('button',{type:'button',className:'expe-bl-etat'+(aBl?' a-bl':''),
    title:titre,'aria-label':titre,
    onClick:e=>{e.stopPropagation();expeOuvrirDocuments(r,'bl');}},...contenu);
}

// Une ligne de document. `href` absent = fichier en attente d'envoi.
function expeDocLigne(typeDoc, nom, href, meta, surRetrait){
  // Une ligne par fichier, quelle que soit la longueur du nom : il est coupé
  // et se lit en entier au survol. Type en pastille, date et auteur à droite.
  // Le nom ouvre l'aperçu dans un nouvel onglet (lecteur PDF ou image du
  // navigateur) ; l'icône à côté télécharge le fichier.
  const ligne=h('div',{className:'expe-dep-doc'},
    h('span',{className:'expe-dep-doc-type expe-dep-doc-type--'+typeDoc},EXPE_DEP_TYPES_DOC[typeDoc]||typeDoc),
    href?h('a',{className:'expe-dep-doc-nom',href:href+'?apercu=1',target:'_blank',rel:'noopener',
             title:'Voir '+(nom||'le fichier')},nom||'fichier')
        :h('span',{className:'expe-dep-doc-nom expe-dep-doc-attente',title:nom||''},nom||'fichier'),
    h('span',{className:'expe-dep-doc-meta',title:meta||''},meta||''));
  if(href){
    ligne.appendChild(h('a',{className:'expe-dep-doc-btn',href:href,download:'',
      title:'Télécharger','aria-label':'Télécharger '+(nom||'le fichier')},iconEl('download',14)));
  }
  if(surRetrait){
    ligne.appendChild(h('button',{type:'button',className:'expe-dep-doc-retirer',
      title:'Retirer le document','aria-label':'Retirer le document',
      onClick:e=>{e.preventDefault();e.stopPropagation();surRetrait();}},iconEl('trash',13)));
  }
  return ligne;
}

function expeDocMeta(d){
  const j=String(d.depose_le||'').slice(0,10).split('-');
  const date=j.length===3?j[2]+'/'+j[1]+'/'+j[0]:'';
  return date+(d.depose_par?' · '+d.depose_par:'');
}

function expeDepartDocuments(r){
  const docs=(r&&r.documents)||[];
  const ecrire=expeCanWrite();
  const bloc=h('div',{className:'expe-dep-docs','data-depart-docs':String(r.id),onClick:e=>e.stopPropagation()},
    h('div',{className:'expe-dep-docs-titre'},'Documents'+(docs.length?' ('+docs.length+')':'')));
  if(!docs.length){
    bloc.appendChild(h('div',{className:'expe-dep-docs-vide'},'Aucun document joint.'));
  }
  docs.forEach(d=>bloc.appendChild(expeDocLigne(d.type_doc,d.nom_origine,
    API+'/api/expe/departs/'+r.id+'/documents/'+d.id,expeDocMeta(d),null)));
  if(ecrire){
    bloc.appendChild(h('div',{className:'expe-dep-docs-actions'},
      h('button',{type:'button',className:'expe-dep-docs-ajout',
        onClick:e=>{e.stopPropagation();expeOuvrirDocuments(r);}},
        iconEl('paperclip',14),docs.length?'Gérer les documents':'Joindre des documents')));
  }
  return bloc;
}

// ── Fenêtre « Documents du départ » ───────────────────────────────────
// Ouverte par le trombone de la ligne, le bouton BL à côté du numéro et le
// bouton du dépliant. On choisit le type, puis le fichier (bouton ou glisser-
// déposer, plusieurs à la fois) ; la liste des pièces jointes est dessous.
// Adresse : `documents=<id du départ>` (static/expe_url.js).
const EXPE_DEP_DOC_MAX_MO = __DEPART_DOC_MAX_MO__;

function _expeDepartParId(id){
  return [].concat(S.expeDepartList||[],S.expeDepartHist||[]).find(x=>String(x.id)===String(id))||null;
}

function expeOuvrirDocuments(r, typeDoc){
  if(!r||r.id==null)return;
  expeMenuFermer();
  S.expeDocsModal={departId:r.id,type:(typeDoc&&EXPE_DEP_TYPES_DOC[typeDoc])?typeDoc:'bl',
    docs:(r.documents||[]).slice(),envoi:0,glisse:false};
  render();
  void (async()=>{
    try{
      const res=await api('/api/expe/departs/'+r.id+'/documents');
      const m=S.expeDocsModal;
      if(res&&m&&String(m.departId)===String(r.id)){m.docs=res.documents||[];_expeDocsPropager();render();}
    }catch(e){}
  })();
}

function expeFermerDocuments(){
  if(!S.expeDocsModal)return;
  S.expeDocsModal=null;
  render();
}

// La ligne du tableau suit tout de suite : compteur du trombone, dépliant.
function _expeDocsPropager(){
  const m=S.expeDocsModal; if(!m)return;
  [].concat(S.expeDepartList||[],S.expeDepartHist||[]).forEach(x=>{
    if(String(x.id)===String(m.departId))x.documents=m.docs.slice();
  });
}

async function expeDocsEnvoyer(fichiers){
  const m=S.expeDocsModal;
  if(!m||!fichiers||!fichiers.length)return;
  const type=m.type;
  let ok=0;
  for(const f of fichiers){
    m.envoi++;render();
    try{
      const res=await expeEnvoyerDocDepart(m.departId,type,f);
      if(res){m.docs=res.documents||m.docs;ok++;}
    }catch(e){
      showToast((f.name||'Fichier')+' : '+(e.message||'dépôt impossible.'),'danger');
    }
    m.envoi--;
  }
  _expeDocsPropager();
  if(ok)showToast(ok>1?ok+' documents joints.':(EXPE_DEP_TYPES_DOC[type]||'Document')+' joint.','success');
  render();
}

function renderExpeDocumentsModal(){
  const m=S.expeDocsModal;
  if(!m)return null;
  const r=_expeDepartParId(m.departId)||{id:m.departId};
  const ecrire=expeCanWrite();
  // Gabarit des fenêtres de Maintenance : en-tête (titre en capitales, fermer),
  // corps défilant, pied grisé qui porte l'action.
  const overlay=h('div',{className:'expe-mod-overlay'});
  overlay.addEventListener('click',e=>{if(e.target===overlay)expeFermerDocuments();});
  const card=h('div',{className:'expe-mod-card',role:'dialog','aria-modal':'true'});
  const ref=[r.client,r.no_bl?'BL '+r.no_bl:'',r.transporteur,(r.date_enlevement||'').slice(0,10)].filter(Boolean).join(' · ');
  card.appendChild(h('div',{className:'expe-mod-head'},
    h('div',{className:'expe-mod-titres'},
      h('div',{className:'expe-mod-title'},'Documents du départ'),
      h('div',{className:'expe-mod-sub'},ref||('Départ #'+m.departId))),
    h('button',{type:'button',className:'expe-mod-close',title:'Fermer','aria-label':'Fermer',
      onClick:expeFermerDocuments},iconEl('x',18))));
  const box=h('div',{className:'expe-mod-body'});
  card.appendChild(box);

  if(ecrire){
    box.appendChild(h('div',{className:'expe-avis-field'},
      h('label',null,'Type de document'),
      h('div',{className:'expe-docs-types'},
        ...Object.keys(EXPE_DEP_TYPES_DOC).map(t=>h('button',{type:'button',
          className:'expe-docs-type'+(m.type===t?' actif':''),
          'aria-pressed':m.type===t?'true':'false',
          onClick:()=>{m.type=t;render();}},EXPE_DEP_TYPES_DOC[t])))));

    const inp=h('input',{type:'file',accept:'.pdf,.jpg,.jpeg,.png',multiple:'multiple',style:{display:'none'}});
    inp.addEventListener('change',()=>{const fs=[...(inp.files||[])];inp.value='';void expeDocsEnvoyer(fs);});
    const zone=h('div',{className:'expe-docs-zone'+(m.glisse?' glisse':'')},
      h('span',{className:'expe-docs-zone-ico'},iconEl('upload',22)),
      h('div',{className:'expe-docs-zone-txt'},
        m.envoi?'Envoi en cours…':'Glisser le fichier ici, ou'),
      h('button',{type:'button',className:'btn btn-accent expe-docs-choisir',disabled:!!m.envoi,
        onClick:()=>inp.click()},'Choisir un fichier'),
      h('div',{className:'expe-docs-zone-aide'},
        'Joint comme : '+(EXPE_DEP_TYPES_DOC[m.type]||m.type)+' · PDF, JPG ou PNG · '+EXPE_DEP_DOC_MAX_MO+' Mo maximum'),
      inp);
    zone.addEventListener('dragover',e=>{e.preventDefault();if(!m.glisse){m.glisse=true;zone.classList.add('glisse');}});
    zone.addEventListener('dragleave',e=>{if(!zone.contains(e.relatedTarget)){m.glisse=false;zone.classList.remove('glisse');}});
    zone.addEventListener('drop',e=>{
      e.preventDefault();m.glisse=false;zone.classList.remove('glisse');
      const fs=[...((e.dataTransfer&&e.dataTransfer.files)||[])];
      if(fs.length)void expeDocsEnvoyer(fs);
    });
    box.appendChild(zone);
  }

  const docs=m.docs||[];
  box.appendChild(h('div',{className:'expe-dep-docs-titre expe-docs-liste-titre'},
    'Joints à ce départ'+(docs.length?' ('+docs.length+')':'')));
  const liste=h('div',{className:'expe-docs-liste'});
  if(!docs.length)liste.appendChild(h('div',{className:'expe-dep-docs-vide'},'Aucun document joint.'));
  docs.forEach(d=>liste.appendChild(expeDocLigne(d.type_doc,d.nom_origine,
    API+'/api/expe/departs/'+m.departId+'/documents/'+d.id,expeDocMeta(d),
    ecrire?async()=>{
      const res=await expeDepartRetirerDocument(m.departId,d);
      if(res&&S.expeDocsModal===m){m.docs=res.documents||[];_expeDocsPropager();render();}
    }:null)));
  box.appendChild(liste);

  // Chaque fichier part dès qu'il est choisi : « Valider » referme la fenêtre,
  // il n'y a rien d'autre à enregistrer. Désactivé le temps d'un envoi.
  card.appendChild(h('div',{className:'expe-mod-foot'},
    h('button',{type:'button',className:'btn btn-accent expe-docs-valider',disabled:!!m.envoi,
      onClick:expeFermerDocuments},m.envoi?'Envoi en cours…':'Valider')));
  overlay.appendChild(card);
  return overlay;
}

// ── Documents dans la fenêtre de création / modification ──────────────
// Modification : le départ existe, chaque fichier part tout de suite et la
// liste se redessine seule (sans reconstruire la fenêtre ni perdre la saisie).
// Création : les fichiers attendent l'enregistrement du départ, puis partent
// avec son id. La liste de la page est rechargée à la fermeture.
function expeModalDocsDeposer(typeDoc){
  expeChoisirFichierDoc(async f=>{
    if(!S.expeDepartEditId){
      S.expeDepartDocsEnAttente=(S.expeDepartDocsEnAttente||[]).concat([{type_doc:typeDoc,fichier:f}]);
      expeModalDocsRafraichir();
      return;
    }
    try{
      const res=await expeEnvoyerDocDepart(S.expeDepartEditId,typeDoc,f);
      if(!res) return;
      S.expeDepartDocs=res.documents||[];
      S.expeDepartDocsModifies=true;
      showToast((EXPE_DEP_TYPES_DOC[typeDoc]||'Document')+' joint.','success');
      expeModalDocsRafraichir();
    }catch(e){
      showToast(e.message||'Dépôt impossible.','danger');
    }
  });
}

function expeModalDocsRemplir(zone){
  zone.textContent='';
  const ecrire=expeCanWrite();
  if(ecrire){
    zone.appendChild(h('div',{className:'expe-docs-ajout-ligne'},
      h('span',{className:'expe-docs-ajout-lbl'},'Joindre un fichier :'),
      ...Object.keys(EXPE_DEP_TYPES_DOC).map(t=>h('button',{type:'button',className:'expe-docs-mini',
        title:'Joindre un fichier PDF, JPG ou PNG comme '+EXPE_DEP_TYPES_DOC[t],
        onClick:e=>{e.preventDefault();expeModalDocsDeposer(t);}},iconEl('plus',12),EXPE_DEP_TYPES_DOC[t]))));
  }
  const docs=S.expeDepartEditId?(S.expeDepartDocs||[]):[];
  const attente=S.expeDepartDocsEnAttente||[];
  docs.forEach(d=>zone.appendChild(expeDocLigne(d.type_doc,d.nom_origine,
    API+'/api/expe/departs/'+S.expeDepartEditId+'/documents/'+d.id,expeDocMeta(d),
    ecrire?async()=>{
      const res=await expeDepartRetirerDocument(S.expeDepartEditId,d);
      if(res){S.expeDepartDocs=res.documents||[];S.expeDepartDocsModifies=true;expeModalDocsRafraichir();}
    }:null)));
  attente.forEach((a,i)=>zone.appendChild(expeDocLigne(a.type_doc,a.fichier.name,null,
    'joint à l\'enregistrement du départ',
    ()=>{S.expeDepartDocsEnAttente=attente.filter((_,j)=>j!==i);expeModalDocsRafraichir();})));
  // La ligne « Joindre un fichier » dit déjà qu'il n'y a rien : pas de
  // phrase de plus, qui coûterait une ligne de hauteur.
  if(!docs.length&&!attente.length&&!ecrire){
    zone.appendChild(h('div',{className:'expe-dep-docs-vide'},'Aucun document joint.'));
  }
}

function expeModalDocsRafraichir(){
  const zone=document.getElementById('expe-modal-docs');
  if(zone) expeModalDocsRemplir(zone);
}

function expeModalDocsZone(){
  const zone=h('div',{id:'expe-modal-docs',className:'expe-dep-docs expe-dep-docs--modal'});
  expeModalDocsRemplir(zone);
  return zone;
}

async function expeModalDocsCharger(departId){
  try{
    const res=await api('/api/expe/departs/'+departId+'/documents');
    if(res&&Number(S.expeDepartEditId)===Number(departId)){
      S.expeDepartDocs=res.documents||[];
      expeModalDocsRafraichir();
    }
  }catch(e){ /* la liste reste celle de la ligne */ }
}

// Après la création : envoie les fichiers en attente. Un échec ne remet pas
// le départ en cause, il existe — on le dit, et on passe au suivant.
async function expeModalDocsEnvoyerAttente(departId){
  const attente=S.expeDepartDocsEnAttente||[];
  S.expeDepartDocsEnAttente=[];
  let ko=0;
  for(const a of attente){
    try{ await expeEnvoyerDocDepart(departId,a.type_doc,a.fichier); }
    catch(e){ ko++; }
  }
  if(ko) toast('Départ enregistré, mais '+ko+' document'+(ko>1?'s n\'ont':' n\'a')+' pas pu être joint — rouvre-le pour recommencer.','error');
}

/* ── Carte de départ (mobile) ─────────────────────────────────────────
   Trois niveaux : qui transporte et pour qui, où et combien, les références.
   Le dépliant est le même que celui du tableau (expeDetailDl), l'action
   primaire est sous le pouce, et les six autres se déplient au bouton ⋯
   plutôt que de tenir en 26 px les unes contre les autres. */
function expeCarteDepart(r, ctx){
  const hist = ctx==='historique';
  const cle = (hist?'h':'')+r.id;
  const ouvert = expeRowIsOpen(cle);
  const actionsOuvertes = String(S.expeCarteActions||'')===String(cle);
  const coul = trpColorFromRow(r);
  const pal = (r.nb_palette!=null?String(r.nb_palette)+' pal.':null);
  const typePal = expePaletteTypeLabel(r)||'';
  const meta = [];
  if(r.code_postal_destination) meta.push(r.code_postal_destination);
  if(pal) meta.push(pal+(typePal?' '+typePal:''));
  const b = expeCanWrite() ? expeDepartBoutons(r, ctx) : null;
  const secondaires = b ? [{icone:iconEl('edit',16),libelle:'Modifier',action:()=>expeOpenDepartModal(r,'edit')}]
    .concat(expeDepartMenuItems(r, ctx))
    .map(it=>it.sep
      ? h('div',{className:'expe-dep-menu-sep'})
      : h('button',{type:'button',className:'expe-dep-menu-item expe-carte-action'+(it.cls?' '+it.cls:''),
          onClick:()=>{set({expeCarteActions:null});it.action();}},
          h('span',{className:'expe-dep-menu-ico'},it.icone),h('span',null,it.libelle))) : [];
  const badgeDevis = r.source_devis_reponse_id
    ? h('span',{className:'expe-badge-devis',title:'Départ créé depuis un devis retenu'},'issu d’un devis')
    : null;
  return h('div',{className:'msf-card expe-carte'},
    h('button',{type:'button',className:'expe-carte-tete',
      'aria-expanded':ouvert?'true':'false',
      onClick:()=>expeToggleRow(cle)},
      h('span',{className:'msf-card-head'},
        coul?trpTag(r.transporteur||'—',coul):h('span',null,r.transporteur||'—'),
        h('span',{className:'msf-card-title'},r.client||'—'),
        badgeDevis,
        h('span',{className:'msf-chevron'},iconEl(ouvert?'chevron-down':'chevron-right',17))
      ),
      h('span',{className:'msf-card-sub'},
        ...(meta.length?[meta.join(' · ')]:['—']),
        hist?h('span',{className:'msf-badge'},'Validé '+((r.validated_at||'').replace('T',' ').slice(0,16)||'—')):null
      ),
      h('span',{className:'msf-card-sub expe-carte-refs'},
        h('span',{className:'expe-carte-bl'},'BL '+(r.no_bl||'—')),
        expeBlArcBadge(r),
        expeDepartBoutonBl(r,true),
        expeDossierCell(r)
      )
    ),
    ouvert?h('div',{className:'expe-carte-detail'},expeDetailDl(r,'msf-dl'),expeDepartDocuments(r)):null,
    b?h('div',{className:'expe-carte-pied'},
      b.principal,
      h('button',{type:'button',
        className:'expe-carte-plus'+(actionsOuvertes?' est-ouvert':''),
        title:'Autres actions','aria-label':'Autres actions',
        onClick:()=>set({expeCarteActions:actionsOuvertes?null:cle})},iconEl('sliders',18))
    ):null,
    (b&&actionsOuvertes)?h('div',{className:'expe-carte-actions expe-carte-actions--liste'},...secondaires):null
  );
}

function expeCartesDeparts(ctx){
  const hist = ctx==='historique';
  const rows = hist ? (S.expeDepartHist || []) : expeDepartsOrdonnes(S.expeDepartList);
  const chargement = hist ? S.expeDepartHistLoading : S.expeDepartLoading;
  if(!rows.length){
    return h('div',{className:'msf-empty'},
      chargement?'Chargement…'
        :(hist?'Aucune entrée (ou affiner la recherche)':'Aucun départ en attente pour ce jour'));
  }
  const out=[];
  let prev=null;
  rows.forEach(r=>{
    if(!hist){
      const d=expeDepartGroupe(r);
      if(d!==prev){
        const jour=rows.filter(x=>expeDepartGroupe(x)===d);
        const nbPal=jour.reduce((t,x)=>t+(Number(x.nb_palette)||0),0);
        out.push(h('div',{className:'msf-daybar'+(d==='rdv'?' msf-daybar--rdv':'')},
          h('b',null,d==='rdv'?EXPE_RDV_LIBELLE:expeDateFr(d)),
          h('span',null,jour.length+(jour.length>1?' départs':' départ')+(nbPal?' · '+nbPal+' pal.':''))));
        prev=d;
      }
    }
    out.push(expeCarteDepart(r,ctx));
  });
  return h('div',{className:'expe-cartes'},...out);
}

/* ── Compte transporteur (Palettes Europe) en carte ─────────────────────
   Une pastille transporteur à gauche, le solde en gros à droite. Les
   quatre chiffres du bureau (report, données, rendues, perdues) passent
   dessous, en ligne. La carte est tapable (relevé de compte), le + est
   un bouton distinct pour saisir un mouvement. */
function expeCarteCompteTrp(t){
  const solde = _expePalNum(t.solde);
  const cls = solde>0 ? ' expe-carte--debt' : (solde<0 ? '' : ' expe-carte--ok');
  const coul = (function(){
    const ref=(T.list||[]).find(x=>String(x.id)===String(t.transporteur_id));
    return ref?ref.couleur:null;
  })();
  const flux = h('div',{className:'expe-carte-flux'},
    t.report ? h('span',null,'Report ',h('b',null,_expePalFmt(t.report))) : null,
    h('span',null,'Données ',h('b',null,_expePalFmt(t.donnees))),
    h('span',{className:'flux-ok'},'Rendues ',h('b',null,_expePalFmt(t.rendues))),
    Number(t.perdues) ? h('span',{className:'flux-bad'},'Perdues ',h('b',null,_expePalFmt(t.perdues))) : null,
    t.nb_contestations ? h('span',null,h('span',{className:'msf-badge msf-badge--danger'},
      _expePalFmt(t.nb_pal_contestees)+' en litige')) : null
  );
  return h('div',Object.assign({className:'msf-card expe-carte'+cls},_expePalBlocTrp(t)),
    h('button',{type:'button',className:'expe-carte-tete',
      onClick:()=>void ouvrirJournalPalettes(t)},
      h('span',{className:'msf-card-head'},
        coul?trpTag(t.transporteur||'—',coul):h('span',{style:{fontWeight:'700'}},t.transporteur||'—'),
        h('span',{className:'expe-carte-solde'},
          h('b',null,_expePalFmt(solde)),
          h('small',null,solde>0?'palettes dues':(solde<0?'crédit':'à jour'))
        )
      ),
      t.dernier_mouvement ? h('span',{className:'msf-card-sub',style:{marginTop:'5px'}},
        'Dernier mouvement : ',t.dernier_mouvement) : null
    ),
    flux,
    expeCanWrite() ? h('div',{className:'expe-carte-pied'},
      h('button',{type:'button',className:'btn expe-dep-valider-btn',
        onClick:()=>void ouvrirJournalPalettes(t)},iconEl('clipboard',16),' Relevé de compte'),
      h('button',{type:'button',className:'expe-carte-plus',
        title:'Saisir une restitution','aria-label':'Saisir une restitution',
        onClick:e=>{e.stopPropagation();ouvrirSaisieMouvementPalettes(t);}},iconEl('plus',18))
    ) : null
  );
}

/* ── Départs détaillés (Palettes Europe) en carte ────────────────────────
   Bouton primaire = « Retournée » : c'est le geste de 9 fois sur 10.
   La date de retour et la note restent éditables en place — les mêmes
   helpers que le tableau (expePalDateRetourInput, expePalNoteInput). */
function expeCartePalDepart(r){
  const statut = r.palette_europe_statut || 'en_attente';
  const coul = trpColorFromRow(r);
  const meta = [];
  if(r.date_enlevement) meta.push((r.date_enlevement||'').slice(0,10));
  if(r.nb_palette!=null) meta.push(r.nb_palette+' pal.');
  const refs = [];
  if(r.arc) refs.push(h('span',{style:{fontFamily:'ui-monospace,monospace'}},'ARC '+r.arc));
  if(r.no_bl) refs.push(h('span',{style:{fontFamily:'ui-monospace,monospace'}},'BL '+r.no_bl));
  const noteInp = expePalNoteInput(r);
  const dateInp = expePalDateRetourInput(r, statut);
  return h('div',{className:'msf-card expe-carte'},
    h('div',{className:'expe-carte-tete',style:{cursor:'default'}},
      h('span',{className:'msf-card-head'},
        coul?trpTag(r.transporteur||'—',coul):h('span',null,r.transporteur||'—'),
        h('span',{className:'msf-card-title'},r.client||'—'),
        _expePalEuropeStatutBadge(statut)
      ),
      h('span',{className:'msf-card-sub'},meta.join(' · ')||'—'),
      refs.length ? h('span',{className:'msf-card-sub expe-carte-refs'},...refs) : null
    ),
    h('div',{className:'expe-carte-palfields'},
      h('div',null,h('label',null,'Date de retour'),dateInp),
      h('div',null,h('label',null,'Statut actuel'),
        h('div',{style:{padding:'9px 10px'}},_expePalEuropeStatutLabel(statut))),
      h('div',{className:'col-full'},h('label',null,'Note'),noteInp)
    ),
    expeCanWrite() ? h('div',{className:'expe-carte-actions'},
      statut!=='retournee' ? h('button',{type:'button',className:'btn expe-dep-valider-btn',style:{flex:'1',height:'44px'},
        onClick:()=>expeChangePaletteEuropeStatut(r.id,'retournee',expeParisDayISO())
      },iconEl('check-circle',18),' Retournée') : null,
      statut!=='perdue' ? h('button',{type:'button',className:'btn-danger expe-dep-ab',title:'Marquer comme perdue',
        onClick:()=>{
          if(!confirm('Marquer cette palette comme perdue ?')) return;
          expeChangePaletteEuropeStatut(r.id,'perdue', null);
        }
      },iconEl('x',18)) : null,
      statut!=='en_attente' ? h('button',{type:'button',className:'btn-ghost expe-dep-ab',title:'Réinitialiser',
        onClick:()=>expeChangePaletteEuropeStatut(r.id,'en_attente', '')
      },iconEl('rotate-ccw',17)) : null,
      h('button',{type:'button',className:'btn-ghost expe-dep-ab',title:'Ouvrir une contestation',
        onClick:()=>ouvrirSaisieContestation({
          transporteur_id:r.transporteur_id, transporteur:r.transporteur,
          depart_id:r.id, client:r.client, recepisse:r.arc||r.no_bl,
          nb_palette:r.nb_palette, date:(r.date_enlevement||'').slice(0,10)
        })
      },iconEl('alert-circle',17))
    ) : null
  );
}

/* ── Transporteur en carte ─────────────────────────────────────────────
   Le nom en pastille, la note (avec son badge) à droite. Les zones et
   services en dessous. Tap sur la carte = modifier ; le tarif en lien
   distinct pour ne pas déclencher la modale. */
function expeCarteTransp(tr){
  const inactive=!Number(tr.actif);
  const zones=expeTrpZonesBadges(tr);
  const services=expeTrpServiceBadges(tr);
  const taxe=tr.taxe_carburant_pct!=null?Number(tr.taxe_carburant_pct):0;
  const nbAvis=Number(tr.note_nb_avis||0);
  return h('div',{className:'msf-card expe-carte'+(inactive?' expe-carte--ecarte':'')},
    h('button',{type:'button',className:'expe-carte-tete',
      onClick:()=>expeCanWrite() && openTransporteurModal(tr.id)},
      h('span',{className:'msf-card-head'},
        tr.couleur?trpTag(tr.nom||'',tr.couleur):h('span',{className:'msf-card-title'},tr.nom||''),
        inactive?h('span',{className:'msf-badge'},'Inactif'):null,
        h('span',{className:'expe-carte-note'},
          expeNoteBadge(tr),
          h('span',{className:'expe-carte-note-txt'},nbAvis?(nbAvis+' avis'):'note de départ')
        )
      ),
      h('span',{className:'msf-card-sub'},
        h('span',null,String(taxe)+' % carburant'),
        expeTrpContactCell(tr)
      )
    ),
    (zones.length||services.length) ? h('div',{className:'expe-carte-zones'},
      ...zones.map(z=>h('span',{className:'msf-badge msf-badge--accent'},z)),
      ...services.map(sv=>h('span',{className:'msf-badge'},sv))
    ) : null,
    (tr.tarif_url||expeCanWrite()) ? h('div',{className:'expe-carte-actions'},
      tr.tarif_url ? h('a',{href:expeTrpTarifUrl(tr.id),target:'_blank',rel:'noopener',
        className:'btn-ghost expe-dep-ab',style:{textDecoration:'none',padding:'0 12px',width:'auto',gap:'6px'},
        onClick:e=>e.stopPropagation()},iconEl('file',16),' Tarif') : null,
      expeCanWrite() ? h('button',{type:'button',className:'btn-ghost expe-dep-ab',
        title:Number(tr.actif)?'Désactiver':'Réactiver',
        onClick:e=>{e.stopPropagation();toggleActif(tr.id,Number(tr.actif)?0:1);}
      },iconEl('sliders',17)) : null
    ) : null
  );
}

/* ── Prospect en carte ─────────────────────────────────────────────────
   escHtml() est utilisé ici comme dans le tableau : c'est le comportement
   actuel (double-échappement sur & < > possible), ne pas « corriger »
   dans ce chantier. */
function expeCarteProspect(p){
  const LABELS={
    a_contacter:{label:'A contacter',color:'var(--warn)',bg:'color-mix(in srgb,var(--warn) 16%,transparent)'},
    en_discussion:{label:'En discussion',color:'var(--accent)',bg:'var(--accent-bg)'},
    reference:{label:'Référence',color:'var(--success)',bg:'color-mix(in srgb,var(--success) 16%,transparent)'},
    ecarte:{label:'Ecarté',color:'var(--muted)',bg:'transparent'}
  };
  const st = LABELS[p.statut_demarchage] || {label:p.statut_demarchage,color:'var(--muted)',bg:'transparent'};
  const meta = [];
  if(p.zone_couverte) meta.push(escHtml(p.zone_couverte));
  if(p.type_service) meta.push(escHtml(p.type_service));
  if(p.capacite_max_pal!=null) meta.push(p.capacite_max_pal+' pal.');
  return h('div',{className:'msf-card expe-carte'+(p.statut_demarchage==='ecarte'?' expe-carte--ecarte':'')},
    h('button',{type:'button',className:'expe-carte-tete',
      onClick:()=>expeCanWrite() && ouvrirModalProspect(p.id)},
      h('span',{className:'msf-card-head'},
        h('span',{className:'msf-card-title'},escHtml(p.nom||'')),
        h('span',{className:'expe-carte-statut',style:{color:st.color,background:st.bg}},escHtml(st.label))
      ),
      meta.length ? h('span',{className:'msf-card-sub'},meta.join(' · ')) : null,
      p.contact_email ? h('span',{className:'msf-card-sub'},
        h('a',{href:'mailto:'+p.contact_email,style:{color:'var(--accent)',textDecoration:'none'},
          onClick:e=>e.stopPropagation()},escHtml(p.contact_email))
      ) : null
    )
  );
}


const EXPE_MOTIF_LABELS = {
  stock_ancien:'Stock ancien', sous_traitance:'Sous-traitance', negoce:'Négoce',
  echantillon:'Échantillon / présérie', retour_client:'Retour client',
  non_marchandise:'Envoi non marchand', autre:'Autre'
};

// Badge BL × ARC du suivi des départs : le BL est-il relié à sa commande dans
// RVGI ? L'état et sa raison viennent du serveur (`bl_arc`, calculé par
// app/services/expe_bl_arc.py) ; seul l'historique ne le reçoit pas, le badge
// y est donc absent plutôt que faux.
const EXPE_BL_ARC={
  lie:{t:'Lié',c:'ok'},
  lie_auto:{t:'Lié auto',c:'auto'},
  non_lie:{t:'Non lié',c:'non'}
};
function expeBlArcBadge(r){
  const b=r&&r.bl_arc;
  const def=b&&EXPE_BL_ARC[b.etat];
  if(!def)return null;
  return h('span',{className:'expe-bl-arc expe-bl-arc--'+def.c,
    title:'BL × ARC — '+(b.detail||def.t)},def.t);
}

function expeDevisBadge(r){
  if(!r||!r.source_devis_reponse_id) return null;
  const demandeId=r.source_devis_demande_id;
  const canOpen=!!demandeId;
  const tip=canOpen
    ? 'Départ créé depuis un devis retenu — cliquer pour rouvrir la demande source'
    : 'Départ créé automatiquement à partir d’un devis retenu';
  return h('button',{
    type:'button',
    className:'expe-badge-devis',
    title:tip,
    onClick:e=>{
      e.stopPropagation();
      if(!canOpen)return;
      set({expeTab:'devis'});
      setTimeout(()=>void ouvrirDetailDemande(demandeId),50);
    }
  },'issu d’un devis');
}

function renderExpeHistoriqueDeparts(){
  const qInp=h('input',{
    id:'expe-hist-search',
    type:'search',
    placeholder:'Réf. SIFA, client, ARC, BL, type palette, transporteur…',
    value:S.expeDepartHistQ||'',
    style:{width:'100%',maxWidth:expeEnCartes()?'none':'560px',padding:'12px',borderRadius:'10px',border:'1px solid var(--border)',background:'var(--bg)',color:'var(--text)',marginBottom:expeEnCartes()?'0':'12px'},
    onInput:e=>{
      // Ne pas déclencher un render à chaque caractère (sinon perte de focus).
      S.expeDepartHistQ = e.target.value;
      scheduleExpeHistSearch();
    }
  });
  const rows=S.expeDepartHist||[];
  const total=S.expeDepartHistTotal||0;
  const page=S.expeDepartHistPage||1;
  const pages=S.expeDepartHistPages||1;
  const limit=50;
  const from=total===0?0:(page-1)*limit+1;
  const to=Math.min(page*limit,total);
  const HCOLSPAN = 9;
  const head=h('tr',null,
    ...['','Validé le','Date enl.','Client','N° BL','Transporteur','Pal.','Dossier',''].map(t=>h('th',null,t))
  );
  const bodyRows=[];
  rows.forEach(r=>{
    const ouvert = expeRowIsOpen('h'+r.id);
    bodyRows.push(h('tr',{className:'expe-row-main',
      onClick:(e)=>{ if(!e.target.closest('button')) expeToggleRow('h'+r.id); }},
    h('td',{style:{width:'22px',textAlign:'center'}},
      h('span',{className:'expe-row-chevron'+(ouvert?' is-open':'')},'▶')),
    h('td',{style:{fontSize:'12px',whiteSpace:'nowrap'},title:(r.validated_at||'')},(r.validated_at||'').replace('T',' ').slice(0,16)||'—'),
    h('td',{title:(r.date_enlevement||'').slice(0,10)},(r.date_enlevement||'').slice(0,10)),
    h('td',{title:r.client||''},h('span',{className:'expe-badge-devis-wrap'},r.client||'—',expeDevisBadge(r))),
    h('td',{style:{fontFamily:'monospace',fontSize:'12px'},title:r.no_bl||''},
      h('span',{className:'expe-bl-cell'},h('span',{className:'expe-bl-num'},r.no_bl||'—'),expeDepartBoutonBl(r))),
    h('td',{title:r.transporteur||''},(c=>c?trpTag(r.transporteur||'—',c):(r.transporteur||'—'))(trpColorFromRow(r))),
    h('td',{title:expePaletteTypeLabel(r)||''},
      (r.nb_palette!=null?String(r.nb_palette):'—'),
      h('span',{style:{color:'var(--muted)',fontSize:'11px'}},' '+(expePaletteTypeLabel(r)||''))),
    h('td',null,expeDossierCell(r)),
    expeCanWrite()?(function(){
      return h('td',{className:'expe-dep-actions-td'},expeDepartActionsRangee(r,'historique'));
    })():h('td',null,'—')
    ));
    if(ouvert) bodyRows.push(expeRowDetail(r, HCOLSPAN));
  });
  const body=rows.length?bodyRows:[h('tr',null,h('td',{colSpan:HCOLSPAN,style:{color:'var(--muted)'}},S.expeDepartHistLoading?'Chargement…':'Aucune entrée (ou affiner la recherche)'))];
  const pager=h('div',{className:'expe-hist-pager'},
    h('span',{className:'page-info'},
      total===0?'Aucun résultat':(from+'–'+to+' / '+total.toLocaleString('fr')+(pages>1?' · page '+page+'/'+pages:''))
    ),
    h('button',{type:'button',className:'page-btn',disabled:page<=1,onClick:()=>expeHistChangePage(-1)},'‹ Précédent'),
    h('button',{type:'button',className:'page-btn',disabled:page>=pages,onClick:()=>expeHistChangePage(1)},'Suivant ›')
  );
  const carteRecherche=h('div',{className:'card',style:{marginBottom:'12px',padding:'14px 18px'}},
    h('h3',{style:{fontSize:'14px',fontWeight:'700',marginBottom:'8px'}},'Recherche'),
    h('div',{className:'expe-help',style:{marginBottom:'8px'}},'Mots séparés par des espaces : tous doivent être trouvés (ref., client, ARC, BL, etc.). Insensible à la casse. Résultats paginés par 50.'),
    qInp
  );
  // En cartes, la recherche est le sujet de l'écran : elle monte en tête, sans
  // l'encadré d'aide qui prend un tiers de la hauteur utile d'un téléphone.
  if(expeEnCartes()){
    return h('div',null,
      h('div',{className:'card',style:{marginBottom:'12px',padding:'12px 13px'}},qInp),
      expeCartesDeparts('historique'),
      pager
    );
  }
  return h('div',null,
    carteRecherche,
    h('div',{className:'card'},
      h('div',{className:'card-header'},h('h3',{className:'expe-mobile-hide-head'},'Historique des départs validés')),
      h('div',{className:'expe-departs-tbl-wrap'},h('table',{className:'table-std expe-hist-table'},
        h('colgroup',null,
          h('col',{style:{width:'3%'}}),   // chevron
          h('col',{style:{width:'12%'}}),  // Validé le
          h('col',{style:{width:'9%'}}),   // Date enl.
          h('col',{style:{width:'19%'}}),  // Client
          h('col',{style:{width:'14%'}}),  // N° BL
          h('col',{style:{width:'10%'}}),  // Transporteur
          h('col',{style:{width:'9%'}}),   // Pal.
          h('col',{style:{width:'10%'}}),  // Dossier
          h('col',{style:{width:'12%'}})   // Actions
        ),
        h('thead',null,head),h('tbody',null,...body))),
      pager
    )
  );
}

function renderExpeSuiviDepartsWithSubtabs(){
  const sub=S.expeDepartSubTab||'jour';
  const tabs=[
    {key:'jour',label:'Départs programmés',icon:'clipboard'},
    {key:'historique',label:'Historique',icon:'folder'},
  ];
  const subNav=h('div',{className:'nav-tabs',style:{marginBottom:'16px'}},
    ...tabs.map(t=>h('button',{
      type:'button',
      className:'nav-tab'+(sub===t.key?' active':''),
      onClick:()=>set({expeDepartSubTab:t.key})
    },iconEl(t.icon,14),' ',t.label))
  );
  const body=sub==='historique'?renderExpeHistoriqueDeparts():renderExpeSuiviDeparts();
  // Modal monté au niveau parent : reste accessible quel que soit le sous-onglet
  // (sinon, modifier une ligne depuis l'Historique forçait à revenir sur "Départs du jour").
  return h('div',null,subNav,body,renderExpeDepartModal());
}

// ── Infobulles des boutons d'action ──────────────────────────────
//
// Le tableau des departs vit dans un conteneur `overflow-x:auto` : une
// infobulle en `::after` y est fatalement rognee des qu'elle depasse un bord.
// Un noeud unique pose sur <body> en `position:fixed` echappe a tout ancetre
// qui rogne, et bascule au-dessus ou en dessous selon la place disponible.
let _expeTipEl=null;

function expeTipNode(){
  if(!_expeTipEl){
    _expeTipEl=document.createElement('div');
    _expeTipEl.className='expe-tip';
    document.body.appendChild(_expeTipEl);
  }
  return _expeTipEl;
}

function expeTipHide(){
  if(_expeTipEl)_expeTipEl.classList.remove('on');
}

function expeTipShow(cible){
  const texte=cible.getAttribute('data-tip')||'';
  if(!texte){expeTipHide();return;}
  const el=expeTipNode();
  el.textContent=texte;
  el.classList.add('on');
  const marge=8, ecart=10;
  const r=cible.getBoundingClientRect();
  const t=el.getBoundingClientRect();
  // Au-dessus par defaut ; en dessous s'il n'y a pas la place, plutot que de
  // sortir par le haut de la fenetre.
  let haut=r.top-t.height-ecart;
  if(haut<marge)haut=r.bottom+ecart;
  let gauche=r.left+r.width/2-t.width/2;
  gauche=Math.max(marge,Math.min(gauche,window.innerWidth-t.width-marge));
  el.style.top=Math.round(haut)+'px';
  el.style.left=Math.round(gauche)+'px';
}

function expeTipCible(cible){
  if(!cible||!cible.closest)return null;
  return cible.closest('.expe-dep-ab,.expe-dep-valider-btn,.expe-dep-invalider-btn');
}

document.addEventListener('mouseover',e=>{
  const c=expeTipCible(e.target);
  if(!c)return;
  // Le `title` natif ferait doublon avec la notre : on le deplace des le
  // premier survol. Les boutons etant recrees a chaque render, l'operation se
  // rejoue toute seule sur les nouveaux noeuds.
  if(c.hasAttribute('title')){
    c.setAttribute('data-tip',c.getAttribute('title'));
    c.removeAttribute('title');
  }
  expeTipShow(c);
});

document.addEventListener('mouseout',e=>{
  const c=expeTipCible(e.target);
  if(!c)return;
  // Passer sur l'icone a l'interieur du bouton n'est pas une sortie.
  if(e.relatedTarget&&c.contains(e.relatedTarget))return;
  expeTipHide();
});

document.addEventListener('click',expeTipHide,true);
window.addEventListener('scroll',expeTipHide,true);
window.addEventListener('resize',expeTipHide);

function renderExpe(){
  // Premier rendu : l'adresse (onglet, filtres, objet, fenêtre) est lue par
  // static/expe_url.js — l'ancien #onglet y est encore compris.
  if(!_expeHashRestored){_expeHashRestored=true;
    if(typeof expeDemarrerUrl==='function') expeDemarrerUrl();
    else {var _ht=_readExpeHash();if(_ht){S.expeTab=_ht;}}}
  if(S.expeTab==='historique_departs'){
    S.expeTab='suivi_departs';
    S.expeDepartSubTab='historique';
  }
  if(S.expeTab==='dashboard')S.expeTab='suivi_departs';
  if(S.expeTab==='pilotage'&&!expePilotageVisible())S.expeTab='suivi_departs';
  if(S.expeTab==='emails'&&!expePilotageVisible())S.expeTab='suivi_departs';
  const tab=S.expeTab||'suivi_departs';
  // L'adresse suit l'écran (expe_url.js) : plus d'écriture de #onglet, qui
  // effaçait l'état d'historique du helper.
  if(typeof expeSyncUrl!=='function') _syncExpeHash();
  const sub=S.expeDepartSubTab||'jour';
  const loadKey=tab==='suivi_departs'?tab+'_'+sub:tab;
  if(loadKey!==_expeLastRenderedInnerTab){
    _expeLastRenderedInnerTab=loadKey;
    if(tab==='suivi_departs'){
      if(!T.list.length&&!T.loading)void loadTransporteurs();
      if(sub==='jour')void loadExpeDepartJour();
      else void loadExpeDepartHistorique();
    }else if(tab==='comparateur'){if(!T.list.length&&!T.loading)void loadTransporteurs();}
    else if(tab==='zones'){if(!T.list.length&&!T.loading)void loadTransporteurs();}
    // Les prospects sont chargés ici aussi : le modal d'envoi les propose
    // comme destinataires, mais sans ce chargement leur section restait vide
    // tant qu'on n'était pas passé par l'onglet Prospects dans la session.
    else if(tab==='devis'){void chargerDemandes();if(!T.list.length&&!T.loading)void loadTransporteurs();if(!S.prospects)void chargerProspects();}
    else if(tab==='prospects'){void chargerProspects();}
    // Rechargée à chaque entrée : une saisie peut arriver du portail à tout moment.
    else if(tab==='carburant'){void loadExpeCarburant();}
    else if(tab==='transporteurs'&&!T.pageLoaded){T.pageLoaded=true;void loadTransporteurs();}
    else if(tab==='palettes_europe'){void loadExpePalettesEurope();}
    // Le pilotage recharge a chaque entree dans l'onglet : les jalons bougent
    // en continu (un BL edite dans RVGI, un depart valide par un collegue) et
    // un tableau de bord perime induit en erreur plus qu'il n'aide.
    else if(tab==='pilotage'){void loadExpePilotage();if(!T.list.length&&!T.loading)void loadTransporteurs();}
    // Rechargé à chaque entrée : l'agent relève la boîte toutes les 5 minutes.
    else if(tab==='emails'){void loadExpeEmails();}
  }

  const sidebar=h('nav',{className:'sidebar msb-nav'},
    h('div',{className:'logo'},
      h('div',{className:'logo-brand'},'My',h('span',null,'Expé')),
      h('div',{className:'logo-sub'},'by __APP_ORG_NAME__')
    ),
    // Sections collapsibles
    (()=>{
      const SECTIONS = [
        { key:'ops', label:'Opérations', items:[
          ...(expePilotageVisible()?[{tab:'pilotage',ico:'activity',label:'Pilotage'}]:[]),
          ...(expePilotageVisible()?[{tab:'emails',ico:'mail',label:'Emails commandes'}]:[]),
          {tab:'suivi_departs',  ico:'clipboard', label:'Départs'},
          {tab:'palettes_europe',ico:'pallet',    label:'Palettes Europe'},
        ]},
        // Ordre = ordre reel du travail : on pese, puis on chiffre sur grille,
        // puis on va chercher un prix chez les transporteurs quand la grille
        // ne suffit pas. Ne pas reordonner sans cette raison-la.
        { key:'prep', label:'Préparation envoi', items:[
          {tab:'poids',      ico:'calculator',label:'Calcul poids'},
          {tab:'comparateur',ico:'sliders',   label:'Comparateur tarifs'},
          {tab:'devis',      ico:'mail',      label:'Devis transporteurs'},
        ]},
        { key:'ref', label:'Référentiel', items:[
          {tab:'transporteurs',ico:'truck',label:'Transporteurs'},
          {tab:'carburant',    ico:'trending-up',label:'Taxe carburant'},
          {tab:'zones',        ico:'map-pin',label:'Zone géographique'},
          {tab:'prospects',    ico:'users',label:'Prospects'},
        ]},
      ];
      const lsKey = (k)=>'mysifa.expe.section.'+k;
      const isCollapsed = (k)=>{
        try{ return localStorage.getItem(lsKey(k)) === 'collapsed'; }catch(e){ return false; }
      };
      const toggleSection = (k)=>{
        try{
          const cur = isCollapsed(k);
          localStorage.setItem(lsKey(k), cur?'expanded':'collapsed');
        }catch(e){}
        render();
      };
      const wrap = h('div',{className:'expe-sidebar-sections'});
      SECTIONS.forEach(sec=>{
        const collapsed = isCollapsed(sec.key);
        const hasActive = sec.items.some(it=>it.tab===tab);
        // Titre au format commun (.msb-section) : libellé en premier pour le
        // décalage au survol, chevron à droite que ngl-collapsed fait pivoter.
        const header = h('button',{
          type:'button',
          className:'expe-sec-header msb-section msb-toggle'+(collapsed?' collapsed ngl-collapsed':'')+(hasActive?' has-active':''),
          onClick:()=>toggleSection(sec.key),
          'aria-expanded': String(!collapsed)
        },
          h('span',{className:'expe-sec-label msb-section-txt'},sec.label),
          h('span',{className:'expe-sec-chev ngl-chevron'},iconEl('chevron-down',12))
        );
        wrap.appendChild(header);
        if(!collapsed){
          const body = h('div',{className:'expe-sec-body'});
          sec.items.forEach(it=>{
            body.appendChild(
              h('button',{
                className:'nav-btn'+(tab===it.tab?' active':''),
                onClick:()=>set({expeTab:it.tab})
              }, iconEl(it.ico,15), '  ', it.label)
            );
          });
          wrap.appendChild(body);
        }
      });
      return wrap;
    })(),
    renderExpePlanningNav(),
    // Pied commun à toutes les applis (static/mysifa_sidebar.js, v3.3.0). Le
    // support garde la fenêtre de contact de la coquille (S.contactOpen) et la
    // déconnexion celle de la coquille, qui vide l'état et revient au login.
    window.MySifaSidebar
      ? MySifaSidebar.footer({
          app:'MyExpé', version:'__V_LABEL__', user:S.user,
          onSupport:()=>set({contactOpen:true}),
          onTheme:()=>render(),
          onLogout:doLogout,
        })
      : h('div',{className:'sidebar-bottom'})
  );
  const topbar=h('div',{className:'mobile-topbar'},
    h('button',{type:'button',className:'mobile-menu-btn',onClick:toggleSidebar,'aria-label':'Menu'},iconEl('menu',20)),
    h('div',null,
      h('div',{className:'mobile-topbar-title'},'MyExpé'),
      h('div',{className:'mobile-topbar-sub'},
        tab==='pilotage'?'Pilotage des expéditions':
        tab==='emails'?'Emails commandes':
        tab==='suivi_departs'?(sub==='historique'?'Historique départs':'Départs programmés'):
        tab==='palettes_europe'?'Suivi des palettes Europe consignées':
        tab==='transporteurs'?'Transporteurs':tab==='carburant'?'Taxe carburant':tab==='zones'?'Zone géographique':tab==='devis'?'Demandes de devis':tab==='prospects'?'Prospects transporteurs':tab==='poids'?'Calcul poids':'Comparateur tarifs')
    ),
    h('button',{type:'button',className:'mobile-home-btn',onClick:()=>{window.location.href='/'},'aria-label':'Accueil'},iconEl('home',20))
  );

  const content=tab==='pilotage'?renderExpePilotage():
    tab==='emails'?renderExpeEmails():
    tab==='suivi_departs'?renderExpeSuiviDepartsWithSubtabs():
    tab==='palettes_europe'?renderExpePalettesEurope():
    tab==='transporteurs'?renderExpeTransporteurs():tab==='poids'?renderExpePoids():
    tab==='zones'?renderExpeZones():
    tab==='carburant'?renderExpeCarburant():
    tab==='devis'?renderExpeDevisSection():tab==='prospects'?renderExpeProspectsSection():
    renderExpeComparateur();
  // Motion : cascade d'entree au changement d'onglet uniquement. On pose
  // data-page-enter sur la .container (topbar, h1, sous-titre, contenu
  // cascadent ensemble) — effet plus visible que sur le seul wrapper du tab.
  const _moExpeKey=tab+'|'+(tab==='suivi_departs'?sub:'');
  const _moExpeEnter=(window._moExpeLastKey!==_moExpeKey);
  window._moExpeLastKey=_moExpeKey;
  // 2e niveau : data-page-enter sur le contenu du tab — les sous-onglets et
  // les cartes internes cascadent en parallele de la cascade .container.
  if(_moExpeEnter && content && content.nodeType===1){
    try{ content.setAttribute('data-page-enter',''); }catch(_){}
  }
  const contentWrap=content;

  return h('div',null,
    S.sidebarOpen?h('div',{className:'sidebar-overlay',onClick:closeSidebar}):null,
    h('div',{className:'app'},
      sidebar,
      h('main',{className:'main'},
        h('div',Object.assign({className:'container'},_moExpeEnter?{'data-page-enter':''}:{},(tab==='suivi_departs'||tab==='palettes_europe'||tab==='pilotage'||tab==='emails'||tab==='transporteurs')?{style:{maxWidth:'1600px'}}:{}),
          topbar,
          h('h1',null,'MyExpé'),
          !expeCanWrite()?h('div',{className:'readonly-notice',style:{marginBottom:'12px'}},iconEl('eye',13),' Lecture seule — consultation des départs, transporteurs et délais'):null,
          h('div',{className:'subtitle'},
            tab==='pilotage'?'Ce qui part bientôt : transport commandé, enlèvement, bon de livraison'
            :tab==='emails'?'Boîte des commandes triée par l’agent : catégorie, commandes RVGI, suivi du traitement'
            :tab==='suivi_departs'?(sub==='historique'?'Recherche multi-critères sur les départs validés'
              :'Enregistrement des enlèvements et validation vers l\'historique')
            :tab==='palettes_europe'?'Compte courant des palettes Europe — combien chaque transporteur nous doit'
            :tab==='comparateur'?'Comparaison des transporteurs selon les grilles tarifaires actives en base'
            :tab==='devis'?'Prospection parallèle — demandes de tarif aux transporteurs'
            :tab==='prospects'?'Transporteurs hors référentiel — suivi de démarchage'
            :tab==='poids'?'Estimation du poids d\'un envoi d\'étiquettes'
            :tab==='carburant'?'Taxe carburant de chaque transporteur — saisie sur le portail transporteur ou à la main'
            :tab==='zones'?'Transporteurs à prioriser par destination, selon l\'historique et la note de confiance'
            :'Référentiel transporteurs, zones et tarifs'),
          contentWrap
        )
      )
    ),
    renderExpeTranspPanel(),
    renderExpeTransporteurModal(),
    renderExpeDevisModal(),
    renderExpeAvisModal(),
    renderExpeDocumentsModal(),
    renderExpeCarburantModal(),
    S.expeShowContacts?renderExpeContactModal():null
  );
}
"""

# Types de documents d'un départ : référentiel de config.py, jamais recopié dans le JS.
EXPE_MAIN_JS = (EXPE_MAIN_JS
                .replace("__DEPART_TYPES_DOC__", json.dumps(DEPART_TYPES_DOCUMENT))
                .replace("__DEPART_DOC_MAX_MO__", str(DEPART_DOCUMENT_TAILLE_MAX // (1024 * 1024))))
