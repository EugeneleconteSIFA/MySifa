"""MyQualité — Non-conformités : liste, fiche, archives, création.

Injecté dans app/web/qualite_page.py (`__NC_CSS__` dans le <style>,
`__NC_JS__` dans le script principal). Partage l'état `S`, `api()`,
`escHtml()`, `fmtDate()` et `showToast()` de la page.

Parcours voulu simple, lisible par quelqu'un qui arrive :
  liste des NC en cours (client, produit, dernière étape, alerte si rien n'a
  bougé depuis NC_RELANCE_JOURS jours) → fiche d'une NC en sections
  (la NC, photos et documents, cause, actions correctives, suivi) →
  « Clôturer et archiver » / « Rouvrir » ; bouton « Archives » sur la liste.
"""

NC_CSS = r"""
.ncx .btn-ghost{background:var(--card)}
.ncx .card .btn-ghost,.ncx .modal .btn-ghost{background:var(--bg)}
.ncx .btn-ghost:hover{background:var(--bg)}
.ncx .card .btn-ghost:hover,.ncx .modal .btn-ghost:hover{background:var(--card)}
.ncx .btn-accent{color:white}
.ncx .form-input,.ncx .form-select,.ncx .form-textarea{background:var(--card)}
.ncx .form-input:disabled,.ncx .form-select:disabled,.ncx .form-textarea:disabled{color:var(--text2);cursor:default}

.nc-kpis{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:16px}
.nc-kpi{flex:1 1 180px;background:var(--card);border:1px solid var(--border);border-radius:12px;padding:14px 16px;display:flex;align-items:center;gap:12px}
.nc-kpi-val{font-size:26px;font-weight:800;line-height:1;color:var(--text)}
.nc-kpi-lbl{font-size:12px;color:var(--text2);line-height:1.35}
.nc-kpi.warn{border-color:color-mix(in srgb,var(--warn) 55%,var(--border))}
.nc-kpi.warn .nc-kpi-val{color:var(--warn)}

.nc-list{display:flex;flex-direction:column;gap:8px}
.nc-row{display:grid;grid-template-columns:minmax(170px,1.1fr) minmax(130px,.8fr) minmax(220px,2fr) 150px;gap:16px;align-items:center;background:var(--card);border:1px solid var(--border);border-left:4px solid var(--border);border-radius:12px;padding:12px 16px;cursor:pointer;text-align:left;font-family:inherit;color:var(--text);width:100%;transition:border-color .15s,background .15s}
.nc-row:hover{border-color:var(--accent);background:var(--bg)}
.nc-row.relance{border-left-color:var(--warn)}
.nc-row-head{display:none}
.nc-cell-lbl{display:none;font-size:10px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;margin-bottom:2px}
.nc-client{font-weight:700;font-size:14px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.nc-num{font-family:ui-monospace,monospace;font-size:11px;color:var(--muted);margin-top:3px}
.nc-prod{font-size:13px;color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.nc-etape{font-size:13px;color:var(--text2);line-height:1.4;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.nc-etape-vide{color:var(--muted);font-style:italic}
.nc-quand{font-size:12px;color:var(--text2);text-align:right}
.nc-quand-date{font-family:ui-monospace,monospace}
.nc-pill{display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:999px;font-size:11px;font-weight:700;white-space:nowrap}
.nc-pill.warn{background:color-mix(in srgb,var(--warn) 14%,transparent);color:var(--warn)}
.nc-pill.ok{background:color-mix(in srgb,var(--ok) 14%,transparent);color:var(--ok)}
.nc-pill.neutre{background:var(--bg);color:var(--text2);border:1px solid var(--border)}
.nc-pill.accent{background:var(--accent-bg);color:var(--accent)}
.nc-list-head{display:grid;grid-template-columns:minmax(170px,1.1fr) minmax(130px,.8fr) minmax(220px,2fr) 150px;gap:16px;padding:0 20px 2px;font-size:11px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.5px}
.nc-list-head div:last-child{text-align:right}
@media (max-width:900px){
  .nc-list-head{display:none}
  .nc-row{grid-template-columns:1fr;gap:8px}
  .nc-cell-lbl{display:block}
  .nc-quand{text-align:left}
}

.nc-head{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap;margin-bottom:14px}
.nc-head-title{font-size:22px;font-weight:800;letter-spacing:-.4px;line-height:1.2}
.nc-head-sub{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px;font-size:12px;color:var(--muted)}
.nc-head-actions{display:flex;gap:8px;flex-wrap:wrap}
.nc-banner{display:flex;gap:10px;align-items:center;padding:12px 16px;border-radius:12px;margin-bottom:16px;font-size:13px;font-weight:600;background:color-mix(in srgb,var(--warn) 12%,transparent);color:var(--warn);border:1px solid color-mix(in srgb,var(--warn) 40%,transparent)}
.nc-banner.archive{background:var(--card);color:var(--text2);border-color:var(--border)}
.nc-layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(320px,400px);gap:16px;align-items:start}
.nc-layout>.nc-col-suivi{position:sticky;top:16px}
@media (max-width:1180px){.nc-layout{grid-template-columns:1fr}.nc-layout>.nc-col-suivi{position:static}}
.nc-sec-title{display:flex;align-items:center;gap:10px;font-size:13px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;margin-bottom:14px;color:var(--text)}
.nc-sec-num{width:24px;height:24px;border-radius:50%;background:var(--accent-bg);color:var(--accent);display:inline-flex;align-items:center;justify-content:center;font-size:12px;flex-shrink:0}
.nc-sec-hint{font-size:12px;color:var(--muted);margin:-8px 0 12px 34px;line-height:1.4}
.nc-check{display:flex;align-items:center;gap:12px;padding:12px 14px;border:1.5px solid var(--border);border-radius:10px;cursor:pointer;background:var(--bg);font-size:13px;font-weight:600;color:var(--text);user-select:none}
.nc-check input{width:18px;height:18px;accent-color:var(--ok);cursor:pointer;flex-shrink:0}
.nc-check.on{border-color:var(--ok);background:color-mix(in srgb,var(--ok) 10%,transparent)}
.nc-check-sub{font-size:11px;font-weight:400;color:var(--muted);margin-left:auto}
@media (max-width:700px){.ncx .form-grid{grid-template-columns:1fr}.ncx .form-grid .col-2{grid-column:auto}}

.nc-photos{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:10px;margin-top:14px}
.nc-photo{position:relative;border-radius:10px;overflow:hidden;border:1px solid var(--border);aspect-ratio:4/3;background:var(--bg)}
.nc-photo img{width:100%;height:100%;object-fit:cover;display:block;cursor:zoom-in}
.nc-photo-del{position:absolute;top:6px;right:6px;width:26px;height:26px;border-radius:8px;border:none;background:var(--card);color:var(--text2);cursor:pointer;display:flex;align-items:center;justify-content:center;opacity:.92}
.nc-photo-del:hover{color:var(--danger)}
.nc-docs{display:flex;flex-direction:column;gap:6px;margin-top:12px}
.nc-doc{display:flex;align-items:center;gap:10px;padding:9px 12px;border:1px solid var(--border);border-radius:10px;background:var(--bg);font-size:13px}
.nc-doc a{color:var(--text);text-decoration:none;font-weight:600;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.nc-doc a:hover{color:var(--accent)}
.nc-doc-meta{font-size:11px;color:var(--muted);white-space:nowrap}
.nc-doc-del{background:none;border:none;color:var(--muted);cursor:pointer;padding:2px;display:flex}
.nc-doc-del:hover{color:var(--danger)}
.ncx .upload-zone{padding:16px;background:var(--bg)}

.nc-add{display:flex;flex-direction:column;gap:8px;padding-bottom:14px;margin-bottom:6px;border-bottom:1px solid var(--border)}
.nc-add-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.nc-add-row .form-input{width:auto;flex:0 0 150px}
.nc-tl{list-style:none;margin:0;padding:0}
.nc-tl li{position:relative;padding:12px 0 12px 22px;border-bottom:1px solid var(--border)}
.nc-tl li:last-child{border-bottom:none}
.nc-tl li::before{content:"";position:absolute;left:3px;top:17px;width:9px;height:9px;border-radius:50%;background:var(--border)}
.nc-tl li:first-child::before{background:var(--accent);box-shadow:0 0 0 3px var(--accent-bg)}
.nc-tl-head{display:flex;gap:8px;align-items:baseline;flex-wrap:wrap;font-size:12px;color:var(--muted)}
.nc-tl-date{font-weight:700;color:var(--text);font-family:ui-monospace,monospace}
.nc-tl-texte{font-size:13px;color:var(--text);line-height:1.5;margin-top:4px;white-space:pre-wrap;word-break:break-word}
.nc-tl-tools{margin-left:auto;display:flex;gap:2px}
.nc-tl-tools button{background:none;border:none;color:var(--muted);cursor:pointer;padding:3px;border-radius:6px;display:flex}
.nc-tl-tools button:hover{color:var(--accent);background:var(--bg)}
.nc-tl-tools button.del:hover{color:var(--danger)}

.nc-tl li.majeure::before{background:var(--warn);box-shadow:0 0 0 3px color-mix(in srgb,var(--warn) 22%,transparent)}
.nc-tl li.drag{background:var(--accent-bg);border-radius:8px}
.nc-tl-pj{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.nc-tl-pj img{width:54px;height:54px;object-fit:cover;border-radius:8px;border:1px solid var(--border);cursor:zoom-in;display:block}
.nc-tl-pj a.doc{display:inline-flex;align-items:center;gap:6px;max-width:100%;padding:5px 9px;border:1px solid var(--border);border-radius:8px;background:var(--bg);font-size:12px;font-weight:600;color:var(--text);text-decoration:none}
.nc-tl-pj a.doc span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:200px}
.nc-tl-pj a.doc:hover{color:var(--accent);border-color:var(--accent)}
.nc-tl-trace{display:flex;flex-direction:column;gap:2px;margin-top:8px;font-size:11px;color:var(--muted)}
.nc-tl-trace b{color:var(--text2);font-weight:600}
.nc-tl-actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.nc-maj-opts{display:none;flex-direction:column;gap:6px;padding:10px 12px;border:1px solid color-mix(in srgb,var(--warn) 45%,var(--border));border-radius:10px;background:color-mix(in srgb,var(--warn) 7%,transparent)}
.nc-add.maj .nc-maj-opts{display:flex}
.nc-opt{display:flex;align-items:flex-start;gap:8px;font-size:12px;color:var(--text);cursor:pointer;line-height:1.4}
.nc-opt input{margin-top:1px;accent-color:var(--accent);cursor:pointer;flex-shrink:0}
.nc-opt small{display:block;color:var(--muted);font-size:11px}
.nc-maj-toggle{display:inline-flex;align-items:center;gap:7px;padding:6px 10px;border:1px solid var(--border);border-radius:8px;background:var(--bg);font-size:12px;font-weight:700;color:var(--text2);cursor:pointer;user-select:none}
.nc-maj-toggle input{accent-color:var(--warn);cursor:pointer}
.nc-add.maj .nc-maj-toggle{border-color:var(--warn);color:var(--warn);background:color-mix(in srgb,var(--warn) 10%,transparent)}
.nc-add.drag{background:var(--accent-bg);border-radius:10px}
.nc-dest{display:flex;flex-wrap:wrap;gap:5px;align-items:center;margin:-2px 0 4px 22px}
.nc-dest-chip{display:inline-flex;align-items:center;gap:4px;padding:2px 4px 2px 9px;border-radius:999px;border:1px solid var(--border);background:var(--card);font-size:11px;color:var(--text)}
.nc-dest-chip button{border:none;background:none;color:var(--muted);cursor:pointer;padding:1px 3px;display:flex;border-radius:50%}
.nc-dest-chip button:hover{color:var(--danger)}
.nc-dest select{font-size:11px;padding:3px 6px;border:1px dashed var(--border);border-radius:999px;background:var(--card);color:var(--text2);font-family:inherit;max-width:160px;cursor:pointer}
.nc-dest-lien{border:none;background:none;padding:2px 4px;font-size:11px;font-weight:600;color:var(--accent);cursor:pointer;font-family:inherit}
.nc-dest-lien:hover{text-decoration:underline}
.nc-dest-vide{font-size:11px;color:var(--warn)}
.nc-mail-chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
.nc-mail-chip{padding:3px 9px;border-radius:999px;border:1px solid var(--border);background:var(--bg);font-size:11px;color:var(--text2);cursor:pointer;font-family:inherit}
.nc-mail-chip:hover{border-color:var(--accent);color:var(--accent)}
.nc-mail-pj{display:flex;flex-direction:column;gap:6px;max-height:180px;overflow:auto;padding:8px 10px;border:1px solid var(--border);border-radius:10px;background:var(--bg)}
.nc-row.nonvue .nc-client::before{content:"";display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--accent);margin-right:7px;vertical-align:middle}
.nc-row.nonvue .nc-client{font-weight:800}
/* Cadre IA : thème violet commun (static/mysifa_ia.css, classes .ia-zone / .ia-btn / .ia-travail). */
.nc-ia{display:flex;flex-direction:column;gap:10px;padding:14px 16px;border-radius:12px;margin-bottom:16px}
.nc-ia-titre{display:flex;align-items:center;gap:8px;font-size:13px;font-weight:800;color:var(--iav-1)}
.nc-ia-titre svg{color:var(--iav-2)}
.ncx .nc-ia .upload-zone{background:var(--card);padding:14px;border-color:var(--iav-bord);color:var(--iav-1)}
.ncx .nc-ia .upload-zone:hover,.ncx .nc-ia .upload-zone.drag{border-color:var(--iav-2);background:var(--iav-bg)}
.nc-ia details summary{font-size:12px;font-weight:600;color:var(--iav-1);cursor:pointer}
.nc-ia details[open] summary{margin-bottom:8px}
.nc-ia-etat{font-size:12px;line-height:1.5;color:var(--text2)}
.nc-ia-etat:empty{display:none}
.nc-ia-etat ul{margin:4px 0 0;padding-left:18px}
.nc-ia-etat .warn{color:var(--warn);font-weight:600}
.nc-ia-encours{display:flex;align-items:center;gap:10px;font-weight:600;color:var(--iav-1)}
.nc-ia-encours .spin{width:16px;height:16px;margin:0;border-top-color:var(--iav-2)}
.ncx .nc-ia-rempli{border-color:var(--iav-2)!important;box-shadow:0 0 0 3px var(--iav-bg)}
.nc-files-pending{display:flex;flex-direction:column;gap:6px;margin-top:10px}
.nc-file-pending{display:flex;align-items:center;gap:10px;font-size:12px;padding:7px 10px;border:1px solid var(--border);border-radius:8px;background:var(--bg)}
.nc-file-pending span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.nc-file-pending img{width:34px;height:34px;object-fit:cover;border-radius:6px}
.nc-zoom{position:fixed;inset:0;background:rgba(0,0,0,.85);z-index:1100;display:flex;align-items:center;justify-content:center;padding:24px;cursor:zoom-out}
.nc-zoom img{max-width:100%;max-height:100%;border-radius:8px}
.nc-ap-ov{position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:1100;display:flex;align-items:center;justify-content:center;padding:2vh 2vw}
.nc-ap{background:var(--card);border:1px solid var(--border);border-radius:12px;width:min(1100px,96vw);height:94vh;display:flex;flex-direction:column;overflow:hidden}
.nc-ap-tete{display:flex;align-items:center;gap:8px;padding:10px 12px;border-bottom:1px solid var(--border);flex-wrap:wrap}
.nc-ap-nom{flex:1;min-width:0;display:flex;flex-direction:column}
.nc-ap-nom b{font-size:14px;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nc-ap-nom small{font-size:12px;color:var(--muted)}
.nc-ap-btn{display:inline-flex;align-items:center;gap:6px;background:var(--bg);border:1px solid var(--border);color:var(--text);border-radius:8px;padding:6px 10px;font-size:13px;font-weight:600;cursor:pointer;text-decoration:none;line-height:1}
.nc-ap-btn:hover{border-color:var(--accent);color:var(--accent)}
.nc-ap-pos{font-size:12px;color:var(--muted);min-width:44px;text-align:center}
.nc-ap-corps{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;background:var(--bg)}
.nc-ap-corps iframe{width:100%;height:100%;border:0;background:white}
.nc-ap-corps img{max-width:100%;max-height:100%;object-fit:contain}
.nc-ap-etat{color:var(--muted);font-size:13px;padding:24px;text-align:center}
"""

NC_JS = r"""
// ══════════════════════════════════════════════════════════════════
// ── Non-conformités (app/web/qualite_nc_assets.py) ─────────────────
// ══════════════════════════════════════════════════════════════════
const NC_ICO = {
  plus: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>',
  archive: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="4" width="20" height="5" rx="1"/><path d="M4 9v10a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9"/><line x1="10" y1="13" x2="14" y2="13"/></svg>',
  back: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><polyline points="15 18 9 12 15 6"/></svg>',
  pdf: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="12" y1="18" x2="12" y2="12"/><polyline points="9 15 12 18 15 15"/></svg>',
  rouvrir: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/></svg>',
  poubelle: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/></svg>',
  crayon: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>',
  croix: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>',
  alerte: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>',
  upload: '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>',
  doc: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>',
  trombone: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21.4 11.1l-9.2 9.2a6 6 0 0 1-8.5-8.5l9.2-9.2a4 4 0 0 1 5.7 5.7l-9.2 9.2a2 2 0 0 1-2.8-2.8l8.5-8.5"/></svg>',
  mail: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="4" width="20" height="16" rx="2"/><polyline points="22 6 12 13 2 6"/></svg>',
  drapeau: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" y1="22" x2="4" y2="15"/></svg>',
  ia: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/></svg>',
  telecharger: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>',
  check: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
};

function _ncRo(){ return !!S.isQualiteReadonly; }
function _ncDis(){ return _ncRo() ? ' disabled' : ''; }
function _ncToday(){ const d=new Date(); return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0'); }
function _ncIsImage(f){ return /^image\//.test(f.mime_type||'') && f.mime_type!=='image/svg+xml' || /\.(jpe?g|png|gif|webp|bmp)$/i.test(f.original_name||''); }
function _ncProduit(n){ return n.ref_client || n.descriptif_produit || ''; }
function _ncJours(n){
  const j=n.jours_sans_action;
  if(j==null) return '';
  if(j<=0) return "aujourd'hui";
  if(j===1) return 'hier';
  return 'il y a '+j+' j';
}
function _ncFocus(){
  const ae=document.activeElement;
  return ae&&ae.id?{id:ae.id,s:ae.selectionStart,e:ae.selectionEnd}:null;
}
function _ncRefocus(f){
  if(!f) return;
  const el=document.getElementById(f.id);
  if(el){el.focus();if(f.s!=null){try{el.setSelectionRange(f.s,f.e);}catch(e){}}}
}

// ── Chargement ─────────────────────────────────────────────────────
async function loadNCs(){
  try{
    const arch=!!S.ncArchives;
    const r=await api('/api/qualite/nc'+(arch?'?archives=1':''));
    if(!r.ok){showToast('Chargement des NC impossible.','danger');return;}
    const d=await r.json();
    if(arch!==!!S.ncArchives) return;   // on a changé de liste entre-temps
    S.ncs=d;
    if(S.view==='list') renderList();
  }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');}
}
function ncSetArchives(on){
  S.ncArchives=!!on; S.search=''; S.ncs=[];
  const c=document.getElementById('content'); if(c) c.innerHTML='<div class="empty"><div class="spin"></div></div>';
  if(S.view!=='list') setView('list'); else renderList();
  loadNCs();
}

// ── Liste ──────────────────────────────────────────────────────────
function filteredNCs(){
  let list=S.ncs.slice();
  const q=(S.search||'').trim().toLowerCase();
  if(q){
    list=list.filter(n=>[n.numero,n.client_fournisseur,n.ref_client,n.descriptif_produit,n.no_dossier,n.numero_ar,n.description,
      n.derniere_etape&&n.derniere_etape.texte].some(v=>(v||'').toLowerCase().includes(q)));
  }
  if(S.ncArchives){
    list.sort((a,b)=>String(b.date_cloture||'').localeCompare(String(a.date_cloture||'')));
  } else {
    // Les NC à faire avancer d'abord (la plus en retard en tête), puis la plus récente.
    list.sort((a,b)=>(b.a_relancer-a.a_relancer) || (b.a_relancer ? (b.jours_sans_action-a.jours_sans_action) : String(b.derniere_action_at||'').localeCompare(String(a.derniere_action_at||''))));
  }
  return list;
}
function onSearch(v){
  S.search=v;
  const box=document.getElementById('nc-list-box');
  if(box) box.innerHTML=_ncListBody(); else renderList();
}

function _ncListBody(){
  const list=filteredNCs();
  if(!list.length){
    const q=(S.search||'').trim();
    return `<div class="empty">
      <div class="empty-title">${q?'Aucun résultat pour « '+escHtml(q)+' »':(S.ncArchives?'Aucune NC archivée':'Aucune NC en cours')}</div>
      <div class="empty-sub">${(!q&&!S.ncArchives&&!_ncRo())?'Ouvrez une NC avec le bouton « Nouvelle NC ».':''}</div>
    </div>`;
  }
  const head=`<div class="nc-list-head"><div>Client</div><div>Produit</div><div>Où on en est</div><div>${S.ncArchives?'Clôturée':'Dernière action'}</div></div>`;
  const rows=list.map(n=>{
    const et=n.derniere_etape;
    const etape=et?escHtml(et.texte):'<span class="nc-etape-vide">Aucune étape de suivi</span>';
    let quand;
    if(S.ncArchives){
      quand=`<span class="nc-quand-date">${escHtml(fmtDate(n.date_cloture))}</span>`;
    } else {
      quand=`<div class="nc-quand-date">${escHtml(fmtDate(n.derniere_action_at))}</div>`
        +(n.a_relancer
          ? `<div style="margin-top:4px"><span class="nc-pill warn" title="Aucune étape de suivi depuis plus de ${n.relance_jours} jours">${NC_ICO.alerte} À faire avancer · ${n.jours_sans_action} j</span></div>`
          : `<div style="margin-top:3px;color:var(--muted)">${escHtml(_ncJours(n))}</div>`);
    }
    const ar=(!S.ncArchives&&n.type_nc==='client'&&!n.ar_client_envoye)?' · <span style="color:var(--warn)">accusé de réception à envoyer</span>':'';
    const nv=n.non_vue?' nonvue':'';
    return `<button type="button" class="nc-row${(!S.ncArchives&&n.a_relancer)?' relance':''}${nv}" onclick="openDetail(${n.id})"${n.non_vue?' title="Modifiée depuis votre dernière visite"':''}>
      <div><div class="nc-cell-lbl">Client</div><div class="nc-client" title="${escAttr(n.client_fournisseur||'')}">${escHtml(n.client_fournisseur||'—')}</div><div class="nc-num">${escHtml(n.numero||'')}${ar}</div></div>
      <div><div class="nc-cell-lbl">Produit</div><div class="nc-prod" title="${escAttr(_ncProduit(n))}">${escHtml(_ncProduit(n)||'—')}</div></div>
      <div><div class="nc-cell-lbl">Où on en est</div><div class="nc-etape">${etape}</div></div>
      <div class="nc-quand"><div class="nc-cell-lbl">${S.ncArchives?'Clôturée':'Dernière action'}</div>${quand}</div>
    </button>`;
  }).join('');
  return head+'<div class="nc-list">'+rows+'</div>';
}

function renderList(){
  const f=_ncFocus();
  const enCours=S.ncArchives?[]:S.ncs;
  const nRel=enCours.filter(n=>n.a_relancer).length;
  const nAr=enCours.filter(n=>n.type_nc==='client'&&!n.ar_client_envoye).length;
  const st=k=>enCours.filter(n=>n.statut===k).length;
  const kpis=S.ncArchives?'':`
    <div class="nc-kpis" data-bloc="qualite.nc.statuts"
      data-bloc-valeur-ouvertes="${enCours.length}"
      data-bloc-valeur-a-relancer="${nRel}"
      data-bloc-valeur-en-analyse="${st('en_analyse')}"
      data-bloc-valeur-action-corrective="${st('action_corrective')}"
      data-bloc-valeur-en-verification="${st('en_verification')}"
      data-bloc-valeur-non-lues="${S.unread||0}">
      <div class="nc-kpi"><div class="nc-kpi-val">${enCours.length}</div><div class="nc-kpi-lbl">NC en cours</div></div>
      <div class="nc-kpi${nRel?' warn':''}"><div class="nc-kpi-val">${nRel}</div><div class="nc-kpi-lbl">à faire avancer<br><span style="color:var(--muted)">rien depuis plus de ${(enCours[0]&&enCours[0].relance_jours)||7} jours</span></div></div>
      <div class="nc-kpi${nAr?' warn':''}"><div class="nc-kpi-val">${nAr}</div><div class="nc-kpi-lbl">accusé de réception client<br><span style="color:var(--muted)">pas encore envoyé</span></div></div>
    </div>`;
  const actions=S.ncArchives
    ? `<button type="button" class="btn btn-ghost" onclick="ncSetArchives(false)">${NC_ICO.back} NC en cours</button>`
    : `<button type="button" class="btn btn-ghost" onclick="ncSetArchives(true)">${NC_ICO.archive} Archives</button>
       <button type="button" class="btn btn-ghost qual-write" onclick="openImportModal()">Importer xlsx</button>
       <button type="button" class="btn btn-accent qual-write" onclick="openCreateModal()">${NC_ICO.plus} Nouvelle NC</button>`;
  document.getElementById('content').innerHTML=`<div class="ncx">
    <div class="page-header">
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
        <div>
          <div class="page-title">${S.ncArchives?'NC <span>archivées</span>':'Non-<span>conformités</span>'}</div>
          <div class="page-subtitle">${S.ncArchives?'NC clôturées. Une NC archivée peut être rouverte depuis sa fiche.':'Une ligne par NC en cours : client, produit et la dernière étape du suivi.'}</div>
        </div>
        <button type="button" class="qual-help-btn" data-guide="nc-list" onclick="openGuide('nc-list')" title="Guide Non-conformités" aria-label="Guide Non-conformités">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></svg>
        </button>
      </div>
      <div class="header-actions" style="display:flex;gap:8px;flex-wrap:wrap">${actions}</div>
    </div>
    ${kpis}
    <div class="toolbar">
      <div class="search-wrap">
        <span class="search-ico"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg></span>
        <input type="text" id="search-input" class="search-input" placeholder="Rechercher (client, référence produit, n° NC, observation…)" value="${escAttr(S.search||'')}" oninput="onSearch(this.value)" onkeydown="if(event.key==='Escape'){this.value='';onSearch('');}">
      </div>
    </div>
    <div id="nc-list-box">${_ncListBody()}</div>
  </div>`;
  _ncRefocus(f);
}

// ── Fiche ──────────────────────────────────────────────────────────
async function openDetail(id){
  S.view='detail'; S.ncEditSuivi=null;
  if(!S.current||S.current.id!==id){ S.current=null; S.currentFiles=[]; _ncEtapeReset(); renderDetail(); }
  try{
    const r=await api('/api/qualite/nc/'+id);
    if(!r.ok){showToast('NC introuvable.','danger');return;}
    S.current=await r.json();
    document.getElementById('mobile-sub').textContent=S.current.client_fournisseur||S.current.numero||'NC';
    await loadFiles(id);
    renderDetail();
    // Ouvrir la NC la marque vue : compteur MyQualité et pastille de la liste.
    const l=(S.ncs||[]).find(x=>x.id===id); if(l) l.non_vue=false;
    loadUnread();
  }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');}
}
async function loadFiles(id){
  try{const r=await api('/api/qualite/nc/'+id+'/fichiers');if(r.ok) S.currentFiles=await r.json();}catch(e){}
}
function setDetailTab(){ renderDetail(); }

function _ncChamp(label, field, val, opts){
  opts=opts||{};
  const type=opts.type||'text';
  const id='ncf-'+field;
  const ph=opts.ph?` placeholder="${escAttr(opts.ph)}"`:'';
  const cls=opts.col2?' class="col-2"':'';
  if(type==='textarea'){
    return `<div${cls}><label class="form-label" for="${id}">${escHtml(label)}</label>
      <textarea class="form-textarea" id="${id}" rows="${opts.rows||3}"${ph}${_ncDis()} oninput="saveField('${field}',this.value)">${escHtml(val||'')}</textarea></div>`;
  }
  const extra=opts.picker?`<button type="button" class="btn btn-ghost btn-sm qual-write" onclick="openDossierPicker('${id}')">Rechercher</button>`:'';
  const input=`<input type="${type}" class="form-input" id="${id}" value="${escAttr(val||'')}"${ph}${_ncDis()} ${type==='date'?'onchange':'oninput'}="saveField('${field}',this.value)"${opts.picker?` onchange="saveField('${field}',this.value)"`:''}>`;
  return `<div${cls}><label class="form-label" for="${id}">${escHtml(label)}</label>${extra?`<div style="display:flex;gap:6px">${input}${extra}</div>`:input}</div>`;
}

function renderDetail(){
  const root=document.getElementById('content');
  if(!S.current){root.innerHTML='<div class="empty"><div class="spin"></div></div>';return;}
  const f=_ncFocus();
  const n=S.current;
  const archivee=n.statut==='cloturee';
  const ro=_ncRo();

  const pills=[];
  pills.push(archivee?`<span class="nc-pill neutre">Archivée le ${escHtml(fmtDate(n.date_cloture))}</span>`:`<span class="nc-pill accent">En cours</span>`);
  pills.push(n.ar_client_envoye?`<span class="nc-pill ok">${NC_ICO.check} Accusé de réception envoyé</span>`:`<span class="nc-pill warn">Accusé de réception non envoyé</span>`);
  pills.push(`<span>${escHtml(n.numero||'')}</span>`);
  if(n.date_nc) pills.push(`<span>NC du ${escHtml(fmtDate(n.date_nc))}</span>`);

  const actions=[`<a class="btn btn-ghost btn-sm" href="/api/qualite/nc/${n.id}/pdf" target="_blank" rel="noopener">${NC_ICO.pdf} Fiche PDF</a>`];
  if((S.currentFiles||[]).length)
    actions.push(`<a class="btn btn-ghost btn-sm" href="/api/qualite/nc/${n.id}/pdf?pieces=1" target="_blank" rel="noopener" title="Fiche suivie des photos, emails, PDF et documents joints, étapes comprises">${NC_ICO.pdf} Fiche + pièces jointes</a>`);
  if(!ro){
    actions.push(archivee
      ? `<button type="button" class="btn btn-accent btn-sm" onclick="ncRouvrir()">${NC_ICO.rouvrir} Rouvrir la NC</button>`
      : `<button type="button" class="btn btn-accent btn-sm" onclick="ncConfirmerCloture()">${NC_ICO.archive} Clôturer et archiver</button>`);
    actions.push(`<button type="button" class="btn btn-ghost btn-sm" onclick="openDelModal(${n.id})" title="Supprimer définitivement">${NC_ICO.poubelle}</button>`);
  }

  let banner='';
  if(archivee) banner=`<div class="nc-banner archive">${NC_ICO.archive} Cette NC est clôturée et archivée. « Rouvrir la NC » la remet dans la liste des NC en cours.</div>`;
  else if(n.a_relancer) banner=`<div class="nc-banner">${NC_ICO.alerte} Aucune avancée depuis ${n.jours_sans_action} jours. Ajoutez une étape dans le suivi pour dire où on en est.</div>`;

  const titre=n.client_fournisseur||n.titre||n.numero;
  const prod=_ncProduit(n);

  // 1 · La NC
  const arOn=!!n.ar_client_envoye;
  const secNC=`<div class="card">
    <div class="nc-sec-title"><span class="nc-sec-num">1</span>La non-conformité</div>
    <div class="form-grid">
      ${_ncChamp('Date de la NC','date_nc',n.date_nc,{type:'date'})}
      ${_ncChamp('Client','client_fournisseur',n.client_fournisseur,{ph:'Nom du client'})}
      ${_ncChamp('Référence produit','ref_client',n.ref_client,{ph:'ex : 91/0001'})}
      ${_ncChamp('N° de commande (AR)','numero_ar',n.numero_ar,{ph:'ex : 9930854'})}
      ${_ncChamp('Quantité concernée','quantite_concernee',n.quantite_concernee,{ph:'ex : 150 000 ex'})}
      <div><label class="form-label" for="ncf-pilote_id">Responsable du suivi</label>
        <select class="form-select" id="ncf-pilote_id"${_ncDis()} onchange="saveField('pilote_id',this.value?parseInt(this.value):null)">
          <option value="">—</option>${S.users.map(u=>`<option value="${u.id}"${n.pilote_id==u.id?' selected':''}>${escHtml(u.nom)}</option>`).join('')}
        </select></div>
      ${_ncChamp('Observation','description',n.description,{type:'textarea',rows:4,col2:true,ph:'Ce qui a été constaté, par qui, sur quelle quantité…'})}
      <div class="col-2">
        <label class="nc-check${arOn?' on':''}">
          <input type="checkbox"${arOn?' checked':''}${_ncDis()} onchange="ncToggleAr(this.checked)">
          Accusé de réception NC client envoyé
          ${arOn&&n.ar_client_envoye_at?`<span class="nc-check-sub">le ${escHtml(fmtDate(n.ar_client_envoye_at))}</span>`:''}
        </label>
      </div>
      <div><label class="form-label" for="ncf-type_nc">Origine</label>
        <select class="form-select" id="ncf-type_nc"${_ncDis()} onchange="saveField('type_nc',this.value)">
          ${TYPES.map(t=>`<option value="${t.k}"${n.type_nc===t.k?' selected':''}>${escHtml(t.label)}</option>`).join('')}
        </select></div>
      <div><label class="form-label" for="ncf-gravite">Gravité</label>
        <select class="form-select" id="ncf-gravite"${_ncDis()} onchange="saveField('gravite',this.value)">
          ${GRAVITES.map(g=>`<option value="${g.k}"${n.gravite===g.k?' selected':''}>${escHtml(g.label)}</option>`).join('')}
        </select></div>
    </div>
  </div>`;

  // 2 · Photos et documents
  const files=(S.currentFiles||[]).filter(x=>!x.suivi_id);
  const imgs=files.filter(_ncIsImage), docs=files.filter(x=>!_ncIsImage(x));
  const url=fid=>`/api/qualite/nc/${n.id}/fichiers/${fid}`;
  const secFiles=`<div class="card">
    <div class="nc-sec-title"><span class="nc-sec-num">2</span>Photos et documents${files.length?` <span class="nc-pill neutre">${files.length}</span>`:''}</div>
    <div class="nc-sec-hint">Photos du défaut, boucle d'emails avec le client, bon de livraison…</div>
    <label class="upload-zone qual-write" ondragover="onDragOver(event)" ondragleave="onDragLeave(event)" ondrop="onDrop(event, ${n.id})">
      <div style="display:flex;justify-content:center;margin-bottom:6px">${NC_ICO.upload}</div>
      <div style="font-size:13px">Glisser des fichiers ici, ou cliquer pour choisir</div>
      <input type="file" multiple onchange="onFileInput(event, ${n.id})">
    </label>
    ${imgs.length?`<div class="nc-photos">${imgs.map(x=>`<div class="nc-photo">
        <img src="${url(x.id)}" alt="${escAttr(x.original_name||'')}" loading="lazy" onclick="ncApercu(${x.id})">
        <button type="button" class="nc-photo-del qual-write" title="Supprimer la photo" onclick="delFichier(${x.id})">${NC_ICO.croix}</button>
      </div>`).join('')}</div>`:''}
    ${docs.length?`<div class="nc-docs">${docs.map(x=>`<div class="nc-doc">${NC_ICO.doc}
        <a href="${url(x.id)}" target="_blank" rel="noopener" title="${escAttr(x.original_name||'')}" onclick="event.preventDefault();ncApercu(${x.id})">${escHtml(x.original_name||'')}</a>
        <span class="nc-doc-meta">${escHtml(fmtDate(x.uploaded_at))}</span>
        <button type="button" class="nc-doc-del qual-write" title="Supprimer" onclick="delFichier(${x.id})">${NC_ICO.croix}</button>
      </div>`).join('')}</div>`:''}
    ${(!files.length&&ro)?'<div class="form-hint">Aucun fichier.</div>':''}
  </div>`;

  // 3 · Cause
  const secCause=`<div class="card">
    <div class="nc-sec-title"><span class="nc-sec-num">3</span>Cause de la NC</div>
    <div class="nc-sec-hint">Pourquoi c'est arrivé : la cause d'origine, pas seulement le symptôme.</div>
    <div class="form-grid cols-1">${_ncChamp('Cause','analyse_causes',n.analyse_causes,{type:'textarea',rows:4,ph:'ex : adhésif standard utilisé au lieu de l\'adhésif grand froid'})}</div>
  </div>`;

  // 4 · Actions correctives
  const secActions=`<div class="card">
    <div class="nc-sec-title"><span class="nc-sec-num">4</span>Actions correctives</div>
    <div class="form-grid cols-1">
      ${_ncChamp('Ce qu\'on fait pour corriger','action_corrective',n.action_corrective,{type:'textarea',rows:3,ph:'ex : réimpression de la commande, avoir au client…'})}
      ${_ncChamp('Ce qu\'on change pour que ça ne se reproduise pas','action_preventive',n.action_preventive,{type:'textarea',rows:3,ph:'ex : contrôle de l\'adhésif à la prise de commande'})}
    </div>
  </div>`;

  // 5 · Suivi
  const suivis=n.suivis||[];
  const E=S.ncEtape||_ncEtapeReset();
  const addForm=ro?'':`<div class="nc-add${E.majeure?' maj':''}" id="nc-add" ondragover="event.preventDefault();this.classList.add('drag')" ondragleave="this.classList.remove('drag')" ondrop="event.preventDefault();this.classList.remove('drag');ncEtapeAjouterFichiers(event.dataTransfer.files)">
      <label class="form-label" for="nc-suivi-texte" style="margin:0">Nouvelle étape</label>
      <textarea class="form-textarea" id="nc-suivi-texte" rows="2" placeholder="Où on en est : échantillons reçus, client relancé, avoir émis…" oninput="S.ncEtape.texte=this.value" onkeydown="if(event.key==='Enter'&&(event.ctrlKey||event.metaKey)){event.preventDefault();ncAjouterSuivi();}">${escHtml(E.texte||'')}</textarea>
      <div class="nc-files-pending" id="nc-etape-files" style="margin-top:0"></div>
      <div class="nc-add-row">
        <label class="btn btn-ghost btn-sm" title="Photo, PDF, email (.msg, .eml)… Glisser-déposer aussi accepté." style="cursor:pointer">${NC_ICO.trombone} Joindre
          <input type="file" multiple hidden onchange="ncEtapeAjouterFichiers(this.files);this.value=''"></label>
        <label class="nc-maj-toggle" title="Avoir, retour de marchandise, décision, réponse officielle au client…">
          <input type="checkbox" id="nc-etape-majeure"${E.majeure?' checked':''} onchange="ncEtapeMajeure(this.checked)">${NC_ICO.drapeau} Étape majeure</label>
      </div>
      <div class="nc-maj-opts">
        <label class="nc-opt"><input type="checkbox"${E.prevenir?' checked':''} onchange="S.ncEtape.prevenir=this.checked">
          <span>Prévenir par email</span></label>
        <div class="nc-dest" id="nc-etape-dest"></div>
        <label class="nc-opt"><input type="checkbox"${(E.client==null?n.type_nc==='client':E.client)?' checked':''} onchange="S.ncEtape.client=this.checked">
          <span>Écrire au client ensuite<small>Le message est proposé, vous le relisez avant l'envoi.</small></span></label>
      </div>
      <div class="nc-add-row">
        <input type="date" class="form-input" id="nc-suivi-date" value="${escAttr(E.date||_ncToday())}" max="${_ncToday()}" title="Date de l'action" onchange="S.ncEtape.date=this.value">
        <button type="button" class="btn btn-accent btn-sm" id="nc-suivi-btn" onclick="ncAjouterSuivi()">${NC_ICO.plus} Ajouter l'étape</button>
      </div>
    </div>`;
  const furl=fid=>`/api/qualite/nc/${n.id}/fichiers/${fid}`;
  const tl=suivis.length?`<ul class="nc-tl">${suivis.map(s=>{
      if(S.ncEditSuivi===s.id){
        return `<li${s.majeure?' class="majeure"':''}><div class="nc-add" style="border:none;margin:0;padding:0">
          <textarea class="form-textarea" id="nc-edit-texte" rows="2">${escHtml(s.texte||'')}</textarea>
          <label class="nc-opt"><input type="checkbox" id="nc-edit-majeure"${s.majeure?' checked':''}> Étape majeure</label>
          <div class="nc-add-row"><input type="date" class="form-input" id="nc-edit-date" value="${escAttr(s.date_action||'')}" max="${_ncToday()}">
            <button type="button" class="btn btn-accent btn-sm" onclick="ncEnregistrerSuivi(${s.id})">Enregistrer</button>
            <button type="button" class="btn btn-ghost btn-sm" onclick="S.ncEditSuivi=null;renderDetail()">Annuler</button></div>
        </div></li>`;
      }
      const tools=ro?'':`<span class="nc-tl-tools"><label title="Joindre un fichier à cette étape" style="display:flex;padding:3px;border-radius:6px;cursor:pointer;color:var(--muted)">${NC_ICO.trombone}<input type="file" multiple hidden onchange="ncJoindreEtape(${s.id},this.files);this.value=''"></label><button type="button" title="Écrire au client" onclick="ncEmailClient(${s.id})">${NC_ICO.mail}</button><button type="button" title="Modifier" onclick="S.ncEditSuivi=${s.id};renderDetail();requestAnimationFrame(()=>document.getElementById('nc-edit-texte')?.focus())">${NC_ICO.crayon}</button><button type="button" class="del" title="Supprimer l'étape" onclick="ncSupprimerSuivi(${s.id})">${NC_ICO.croix}</button></span>`;
      const pj=(s.fichiers||[]).length?`<div class="nc-tl-pj">${s.fichiers.map(x=>_ncIsImage(x)
          ? `<img src="${furl(x.id)}" alt="${escAttr(x.original_name||'')}" title="${escAttr(x.original_name||'')}" loading="lazy" onclick="ncApercu(${x.id})">`
          : `<a class="doc" href="${furl(x.id)}" target="_blank" rel="noopener" title="${escAttr(x.original_name||'')}" onclick="event.preventDefault();ncApercu(${x.id})">${NC_ICO.doc}<span>${escHtml(x.original_name||'')}</span></a>`).join('')}</div>`:'';
      const trace=[];
      if(s.email_client_at) trace.push(`${NC_ICO.mail} Email au client le ${escHtml(fmtDateTime(s.email_client_at))} · <b>${escHtml(s.email_client_dest||'')}</b>`);
      if(s.email_interne_at) trace.push(`${NC_ICO.mail} Direction et administration prévenues le ${escHtml(fmtDateTime(s.email_interne_at))}`);
      const act=(!ro&&s.majeure&&(!s.email_client_at||!s.email_interne_at))?`<div class="nc-tl-actions">
          ${!s.email_client_at?`<button type="button" class="btn btn-ghost btn-sm" onclick="ncEmailClient(${s.id})">${NC_ICO.mail} Écrire au client</button>`:''}
          ${!s.email_interne_at?`<button type="button" class="btn btn-ghost btn-sm" onclick="ncPrevenir(${s.id})">Prévenir la direction</button>`:''}
        </div>`:'';
      const drop=ro?'':` ondragover="event.preventDefault();this.classList.add('drag')" ondragleave="this.classList.remove('drag')" ondrop="event.preventDefault();this.classList.remove('drag');ncJoindreEtape(${s.id},event.dataTransfer.files)"`;
      return `<li${s.majeure?' class="majeure"':''}${drop}><div class="nc-tl-head"><span class="nc-tl-date">${escHtml(fmtDate(s.date_action))}</span><span>${escHtml(s.auteur_nom||'')}</span>${s.majeure?`<span class="nc-pill warn">${NC_ICO.drapeau} Majeure</span>`:''}${tools}</div>
        <div class="nc-tl-texte">${escHtml(s.texte||'')}</div>${pj}${trace.length?`<div class="nc-tl-trace">${trace.map(t=>`<div>${t}</div>`).join('')}</div>`:''}${act}</li>`;
    }).join('')}</ul>`:'<div class="form-hint">Aucune étape pour le moment.</div>';
  const secSuivi=`<div class="card">
    <div class="nc-sec-title"><span class="nc-sec-num">5</span>Suivi</div>
    <div class="nc-sec-hint">Une étape à chaque avancée. La plus récente est en haut.</div>
    ${addForm}${tl}
  </div>`;

  // Compléments existants : prise de connaissance par service, validations.
  const meIsAdmin=S.me&&['administration','administration_ventes','administration_technique','direction','superadmin'].includes(S.me.role);
  const secValid=`<div class="card">
    <div class="card-title">Validations</div>
    <div class="valid-grid">
      ${validBox('Direction Qualité', n.validation_qualite_nom, n.validation_qualite_at, 'qualite', meIsAdmin)}
      ${validBox('Direction Industrielle', n.validation_industrielle_nom, n.validation_industrielle_at, 'industrielle', meIsAdmin)}
    </div>
  </div>`;

  root.innerHTML=`<div class="ncx">
    <button type="button" class="detail-back" onclick="ncRetourListe()">${NC_ICO.back} ${archivee?'Retour aux archives':'Retour à la liste'}</button>
    <div class="nc-head">
      <div>
        <div class="nc-head-title">${escHtml(titre||'')}${prod?` <span style="color:var(--muted);font-weight:600">· ${escHtml(prod)}</span>`:''}</div>
        <div class="nc-head-sub">${pills.join('')}</div>
      </div>
      <div class="nc-head-actions">${actions.join('')}</div>
    </div>
    ${banner}
    <div class="nc-layout">
      <div>${secNC}${secFiles}${secCause}${secActions}${ackCardHtml(n)}${secValid}</div>
      <div class="nc-col-suivi">${secSuivi}</div>
    </div>
  </div>`;
  _ncRefocus(f);
  _ncEtapeRenderFichiers();
  if(E.majeure){ _ncRenderDest(); _ncChargerDestInternes(); }
}

function ncRetourListe(){
  const arch=S.current&&S.current.statut==='cloturee';
  S.current=null;
  if(!!S.ncArchives!==!!arch){ ncSetArchives(arch); return; }
  setView('list'); loadNCs();
}
let _saveTimers={};
function saveField(field, value){
  if(_ncRo()||!S.current) return;
  S.current[field]=value;
  const id=S.current.id;
  clearTimeout(_saveTimers[field]);
  _saveTimers[field]=setTimeout(async()=>{
    try{
      const body={};body[field]=value;
      const r=await api('/api/qualite/nc/'+id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      if(!r.ok){const d=await r.json().catch(()=>({}));showToast(d.detail||'Enregistrement impossible.','danger');return;}
      const d=await r.json();
      if(S.current&&S.current.id===id){
        // Ne pas écraser une frappe en cours dans un autre champ.
        ['statut','date_cloture','titre','updated_at','service_acks','ar_client_envoye','ar_client_envoye_at','pilote_nom','a_relancer','jours_sans_action','derniere_action_at'].forEach(k=>{S.current[k]=d[k];});
      }
    }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');}
  }, 500);
}

async function ncToggleAr(on){
  if(_ncRo()||!S.current) return;
  try{
    const r=await api('/api/qualite/nc/'+S.current.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({ar_client_envoye:!!on})});
    if(!r.ok){showToast('Enregistrement impossible.','danger');return;}
    S.current=await r.json(); renderDetail();
    showToast(on?'Accusé de réception noté comme envoyé.':'Accusé de réception noté comme non envoyé.','success');
  }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');}
}

async function _ncSuiviRequete(path, method, body, ok){
  if(_ncRo()||!S.current) return false;
  try{
    const r=await api(path,{method,headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
    if(!r.ok){const d=await r.json().catch(()=>({}));showToast(d.detail||'Enregistrement impossible.','danger');return false;}
    const files=S.currentFiles;
    S.current=await r.json(); S.currentFiles=files; S.ncEditSuivi=null;
    renderDetail(); if(ok) showToast(ok,'success');
    return true;
  }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');return false;}
}
// Brouillon de la nouvelle étape : survit aux redessins de la fiche.
function _ncEtapeReset(){
  // client : null = selon l'origine de la NC ; dest : null = liste par défaut, sinon ids choisis pour cet envoi
  S.ncEtape={texte:'',date:null,majeure:false,prevenir:true,client:null,dest:null,fichiers:[]};
  return S.ncEtape;
}
// Personnes prévenues d'une étape majeure : {liste:[{id,nom,precision}], personnalisee, candidats:[{id,nom,precision}]}
// precision : renseignée pour deux comptes au même nom (domaine de l'adresse ou identifiant).
function _ncDestLibelle(c){ return c&&c.nom ? c.nom+(c.precision?' · '+c.precision:'') : ''; }
function _ncDestDefaut(){ return ((S.ncDestInternes&&S.ncDestInternes.liste)||[]).map(u=>u.id); }
function _ncDestChoisis(){ const E=S.ncEtape; return (E&&E.dest)?E.dest:_ncDestDefaut(); }
function _ncDestInternes(){
  const D=S.ncDestInternes; if(!D) return '';
  const noms=_ncDestChoisis().map(id=>_ncDestLibelle(D.candidats.find(c=>c.id===id))).filter(Boolean);
  return noms.join(', ');
}
async function _ncChargerDestInternes(force){
  if((S.ncDestInternes&&!force)||_ncRo()) return;
  try{ const r=await api('/api/qualite/nc-destinataires-internes'); if(r.ok){ S.ncDestInternes=await r.json(); _ncRenderDest(); } }catch(e){}
}
function _ncRenderDest(){
  const box=document.getElementById('nc-etape-dest'); const D=S.ncDestInternes;
  if(!box) return;
  box.innerHTML='';
  if(!D){ box.textContent='…'; return; }
  const choisis=_ncDestChoisis();
  const nom=id=>_ncDestLibelle(D.candidats.find(c=>c.id===id))||'?';
  choisis.slice().sort((a,b)=>nom(a).localeCompare(nom(b))).forEach(id=>{
    const c=document.createElement('span'); c.className='nc-dest-chip';
    const t=document.createElement('span'); t.textContent=nom(id); c.appendChild(t);
    const b=document.createElement('button'); b.type='button'; b.title='Retirer'; b.innerHTML=NC_ICO.croix;
    b.onclick=()=>{ S.ncEtape.dest=_ncDestChoisis().filter(x=>x!==id); _ncRenderDest(); };
    c.appendChild(b); box.appendChild(c);
  });
  if(!choisis.length){ const v=document.createElement('span'); v.className='nc-dest-vide'; v.textContent='Personne ne sera prévenu.'; box.appendChild(v); }
  const restants=D.candidats.filter(c=>!choisis.includes(c.id));
  if(restants.length){
    const sel=document.createElement('select'); sel.title='Ajouter une personne';
    const o0=document.createElement('option'); o0.value=''; o0.textContent='+ Ajouter…'; sel.appendChild(o0);
    restants.forEach(c=>{ const o=document.createElement('option'); o.value=String(c.id); o.textContent=_ncDestLibelle(c); sel.appendChild(o); });
    sel.onchange=()=>{ const id=parseInt(sel.value); if(id){ S.ncEtape.dest=_ncDestChoisis().concat([id]); _ncRenderDest(); } };
    box.appendChild(sel);
  }
  const defaut=_ncDestDefaut();
  const differe=choisis.length!==defaut.length||choisis.some(id=>!defaut.includes(id));
  if(differe&&choisis.length){
    const l=document.createElement('button'); l.type='button'; l.className='nc-dest-lien';
    l.textContent='Enregistrer comme liste par défaut'; l.onclick=ncDestEnregistrerDefaut; box.appendChild(l);
    const r=document.createElement('button'); r.type='button'; r.className='nc-dest-lien';
    r.textContent='Revenir à la liste par défaut'; r.onclick=()=>{ S.ncEtape.dest=null; _ncRenderDest(); }; box.appendChild(r);
  }
}
async function ncDestEnregistrerDefaut(){
  const ids=_ncDestChoisis();
  try{
    const r=await api('/api/qualite/nc-destinataires-internes',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({user_ids:ids})});
    const d=await r.json().catch(()=>({}));
    if(!r.ok){ showToast(d.detail||'Enregistrement impossible.','danger'); return; }
    S.ncDestInternes=d; S.ncEtape.dest=null; _ncRenderDest();
    showToast('Liste par défaut enregistrée.','success');
  }catch(e){ if(e.message!=='unauth') showToast('Erreur réseau.','danger'); }
}
function ncEtapeMajeure(on){
  S.ncEtape.majeure=!!on;
  document.getElementById('nc-add')?.classList.toggle('maj',!!on);
  if(on){ _ncRenderDest(); _ncChargerDestInternes(); }
}
function ncEtapeAjouterFichiers(list){
  if(_ncRo()) return;
  for(const f of Array.from(list||[])) S.ncEtape.fichiers.push(f);
  _ncEtapeRenderFichiers();
}
function _ncEtapeRenderFichiers(){
  const box=document.getElementById('nc-etape-files'); if(!box||!S.ncEtape) return;
  (S._ncEtapeApercus||[]).forEach(u=>URL.revokeObjectURL(u)); S._ncEtapeApercus=[];
  box.innerHTML='';
  S.ncEtape.fichiers.forEach((f,i)=>{
    const row=document.createElement('div'); row.className='nc-file-pending';
    if(/^image\//.test(f.type)){ const u=URL.createObjectURL(f); S._ncEtapeApercus.push(u); const im=document.createElement('img'); im.src=u; im.alt=''; row.appendChild(im); }
    else { const sp=document.createElement('span'); sp.innerHTML=NC_ICO.doc; sp.style.flex='0 0 auto'; row.appendChild(sp); }
    const nm=document.createElement('span'); nm.textContent=f.name; row.appendChild(nm);
    const b=document.createElement('button'); b.type='button'; b.className='nc-doc-del'; b.title='Retirer'; b.innerHTML=NC_ICO.croix;
    b.onclick=()=>{ S.ncEtape.fichiers.splice(i,1); _ncEtapeRenderFichiers(); };
    row.appendChild(b); box.appendChild(row);
  });
}
async function _ncEnvoyerFichiersEtape(ncId, sid, fichiers){
  let ko=0;
  for(const f of fichiers){
    try{
      const fd=new FormData(); fd.append('file',f); fd.append('suivi_id',String(sid));
      const r=await api('/api/qualite/nc/'+ncId+'/fichiers',{method:'POST',body:fd});
      if(!r.ok){ko++;continue;}
      const list=await r.json(); if(S.current&&S.current.id===ncId) S.currentFiles=list;
    }catch(e){ko++;}
  }
  return ko;
}
async function _ncRecharger(){
  if(!S.current) return;
  const id=S.current.id;
  try{ const r=await api('/api/qualite/nc/'+id); if(r.ok&&S.current&&S.current.id===id) S.current=await r.json(); }catch(e){}
}
async function ncAjouterSuivi(){
  if(_ncRo()||!S.current) return;
  const E=S.ncEtape||_ncEtapeReset();
  const t=document.getElementById('nc-suivi-texte'), d=document.getElementById('nc-suivi-date');
  const texte=(t&&t.value||'').trim();
  if(!texte){showToast('Décrire l\'étape avant de l\'ajouter.','danger');t&&t.focus();return;}
  const btn=document.getElementById('nc-suivi-btn'); if(btn){btn.disabled=true;btn.textContent='Enregistrement…';}
  const ncId=S.current.id;
  try{
    const r=await api('/api/qualite/nc/'+ncId+'/suivis',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({texte,date_action:d&&d.value||null,majeure:!!E.majeure})});
    if(!r.ok){const x=await r.json().catch(()=>({}));showToast(x.detail||'Enregistrement impossible.','danger');return;}
    const res=await r.json(); const sid=res.suivi_cree_id;
    const files=S.currentFiles; S.current=res; S.currentFiles=files;
    const msgs=[];
    if(E.fichiers.length){
      if(btn) btn.textContent='Envoi des fichiers…';
      const ko=await _ncEnvoyerFichiersEtape(ncId, sid, E.fichiers);
      if(ko) msgs.push(ko+' fichier(s) non envoyé(s)');
    }
    let prevenue=false;
    if(E.majeure&&E.prevenir){
      if(btn) btn.textContent='Email à la direction…';
      try{
        const p=await api('/api/qualite/nc/'+ncId+'/suivis/'+sid+'/prevenir',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user_ids:E.dest})});
        if(p.ok) prevenue=true; else {const x=await p.json().catch(()=>({})); msgs.push(x.detail||'direction non prévenue');}
      }catch(e){msgs.push('direction non prévenue');}
    }
    const ecrire=E.majeure&&(E.client==null?S.current.type_nc==='client':E.client);
    _ncEtapeReset(); S.ncEditSuivi=null;
    await _ncRecharger(); renderDetail();
    if(msgs.length) showToast('Étape ajoutée — '+msgs.join(', ')+'.','danger');
    else showToast(prevenue?'Étape ajoutée, direction prévenue.':'Étape ajoutée.','success');
    if(ecrire) ncEmailClient(sid);
  }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');}
  finally{const b=document.getElementById('nc-suivi-btn'); if(b){b.disabled=false;b.innerHTML=NC_ICO.plus+' Ajouter l\'étape';}}
}
async function ncJoindreEtape(sid, list){
  if(_ncRo()||!S.current) return;
  const fichiers=Array.from(list||[]); if(!fichiers.length) return;
  const ko=await _ncEnvoyerFichiersEtape(S.current.id, sid, fichiers);
  await _ncRecharger(); renderDetail();
  showToast(ko?(ko+' fichier(s) non envoyé(s).'):(fichiers.length>1?fichiers.length+' fichiers joints à l\'étape.':'Fichier joint à l\'étape.'), ko?'danger':'success');
}
async function ncPrevenir(sid){
  if(_ncRo()||!S.current) return;
  await _ncChargerDestInternes();
  if(!confirm('Envoyer cette étape par email à : '+(_ncDestInternes()||'—')+' ?')) return;
  await _ncSuiviRequete('/api/qualite/nc/'+S.current.id+'/suivis/'+sid+'/prevenir','POST',null,'Direction et administration prévenues.');
}
async function ncEnregistrerSuivi(sid){
  const texte=(document.getElementById('nc-edit-texte')?.value||'').trim();
  const date_action=document.getElementById('nc-edit-date')?.value||null;
  const majeure=!!document.getElementById('nc-edit-majeure')?.checked;
  if(!texte){showToast('Le texte de l\'étape est vide.','danger');return;}
  await _ncSuiviRequete('/api/qualite/nc/'+S.current.id+'/suivis/'+sid,'PUT',{texte,date_action,majeure},'Étape modifiée.');
}

// ── Email au client depuis une étape ──────────────────────────────
async function ncEmailClient(sid){
  if(_ncRo()||!S.current) return;
  const n=S.current;
  const et=(n.suivis||[]).find(x=>x.id===sid); if(!et) return;
  let d;
  try{
    const r=await api('/api/qualite/nc/'+n.id+'/suivis/'+sid+'/email-client');
    if(!r.ok){const x=await r.json().catch(()=>({}));showToast(x.detail||'Préparation impossible.','danger');return;}
    d=await r.json();
  }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');return;}
  const files=S.currentFiles||[];
  const pj=files.length?`<div class="nc-mail-pj">${files.map(f=>`<label class="nc-opt"><input type="checkbox" class="nc-mail-f" value="${f.id}"${f.suivi_id===sid?' checked':''}> <span>${escHtml(f.original_name||'')}${f.suivi_id===sid?'<small>joint à cette étape</small>':''}</span></label>`).join('')}</div>`
    :'<div class="form-hint">Aucun fichier sur cette NC.</div>';
  const chips=(d.contacts||[]).length?`<div class="nc-mail-chips">${d.contacts.map(a=>`<button type="button" class="nc-mail-chip" data-a="${escAttr(a)}" onclick="ncMailAjouterDest(this.dataset.a)">+ ${escHtml(a)}</button>`).join('')}</div>`:'';
  _ncMroot().innerHTML=`<div class="modal-ov" onclick="if(event.target===this)ncFermerModale()"><div class="modal lg ncx" onclick="event.stopPropagation()">
    <button type="button" class="modal-close" onclick="ncFermerModale()">×</button>
    <div class="modal-title">Écrire au client</div>
    ${d.deja_envoye_at?`<div class="nc-banner archive" style="margin-bottom:12px">${NC_ICO.mail} Déjà envoyé le ${escHtml(fmtDateTime(d.deja_envoye_at))} à ${escHtml(d.deja_envoye_dest||'')}.</div>`:''}
    <div class="form-grid cols-1">
      <div><label class="form-label" for="nc-mail-a">À</label>
        <input type="text" class="form-input" id="nc-mail-a" value="${escAttr((d.destinataires||[]).join(', '))}" placeholder="adresse@client.fr — plusieurs adresses séparées par une virgule">${chips}</div>
      <div><label class="form-label" for="nc-mail-cc">Copie</label>
        <input type="text" class="form-input" id="nc-mail-cc" value="" placeholder="facultatif"></div>
      <div><label class="form-label" for="nc-mail-objet">Objet</label>
        <input type="text" class="form-input" id="nc-mail-objet" value="${escAttr(d.objet||'')}"></div>
      <div><label class="form-label" for="nc-mail-msg">Message</label>
        <textarea class="form-textarea" id="nc-mail-msg" rows="11">${escHtml(d.message||'')}</textarea></div>
      <div><label class="form-label">Pièces jointes</label>${pj}</div>
    </div>
    <div class="form-hint" style="margin-top:8px">Les réponses du client arrivent dans votre boîte email.</div>
    <div class="modal-actions">
      <button type="button" class="btn btn-ghost" onclick="ncFermerModale()">Annuler</button>
      <button type="button" class="btn btn-accent" id="nc-mail-btn" onclick="ncEnvoyerEmailClient(${sid})">${NC_ICO.mail} Envoyer</button>
    </div>
  </div></div>`;
  requestAnimationFrame(()=>{ const a=document.getElementById('nc-mail-a'); if(a&&!a.value) a.focus(); });
}
function ncMailAjouterDest(a){
  const el=document.getElementById('nc-mail-a'); if(!el) return;
  const l=el.value.split(/[,;]/).map(x=>x.trim()).filter(Boolean);
  if(!l.some(x=>x.toLowerCase()===String(a).toLowerCase())) l.push(a);
  el.value=l.join(', ');
}
async function ncEnvoyerEmailClient(sid){
  if(_ncRo()||!S.current) return;
  const v=id=>(document.getElementById(id)?.value||'').trim();
  const liste=x=>x.split(/[,;\s]+/).map(a=>a.trim()).filter(Boolean);
  const body={destinataires:liste(v('nc-mail-a')),copie:liste(v('nc-mail-cc')),objet:v('nc-mail-objet'),message:v('nc-mail-msg'),
    fichiers:Array.from(document.querySelectorAll('.nc-mail-f:checked')).map(c=>parseInt(c.value))};
  if(!body.destinataires.length){showToast('Indiquer l\'adresse du client.','danger');document.getElementById('nc-mail-a')?.focus();return;}
  if(!body.objet||!body.message){showToast('Objet et message obligatoires.','danger');return;}
  const btn=document.getElementById('nc-mail-btn'); if(btn){btn.disabled=true;btn.textContent='Envoi…';}
  try{
    const r=await api('/api/qualite/nc/'+S.current.id+'/suivis/'+sid+'/email-client',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(!r.ok){const x=await r.json().catch(()=>({}));showToast(x.detail||'Envoi impossible.','danger');return;}
    const files=S.currentFiles; S.current=await r.json(); S.currentFiles=files;
    ncFermerModale(); renderDetail(); showToast('Email envoyé au client.','success');
  }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');}
  finally{const b=document.getElementById('nc-mail-btn'); if(b){b.disabled=false;b.innerHTML=NC_ICO.mail+' Envoyer';}}
}
async function ncSupprimerSuivi(sid){
  if(!confirm('Supprimer cette étape du suivi ?')) return;
  await _ncSuiviRequete('/api/qualite/nc/'+S.current.id+'/suivis/'+sid,'DELETE',null,'Étape supprimée.');
}

function ncConfirmerCloture(){
  if(_ncRo()||!S.current) return;
  const n=S.current;
  const manque=[];
  if(!(n.analyse_causes||'').trim()) manque.push('la cause');
  if(!(n.action_corrective||'').trim()) manque.push('les actions correctives');
  if(n.type_nc==='client'&&!n.ar_client_envoye) manque.push('l\'accusé de réception client');
  _ncMroot().innerHTML=`<div class="modal-ov" onclick="if(event.target===this)ncFermerModale()"><div class="modal ncx" style="max-width:460px" onclick="event.stopPropagation()">
    <button type="button" class="modal-close" onclick="ncFermerModale()">×</button>
    <div class="modal-title">Clôturer et archiver cette NC ?</div>
    <p style="font-size:13px;color:var(--text2);line-height:1.6;margin:0">Elle quitte la liste des NC en cours et rejoint les archives. Elle pourra être rouverte à tout moment.</p>
    ${manque.length?`<div class="nc-banner" style="margin:14px 0 0">${NC_ICO.alerte} Non renseigné : ${escHtml(manque.join(', '))}.</div>`:''}
    <div class="modal-actions">
      <button type="button" class="btn btn-ghost" onclick="ncFermerModale()">Annuler</button>
      <button type="button" class="btn btn-accent" onclick="ncCloturer()">${NC_ICO.archive} Clôturer et archiver</button>
    </div>
  </div></div>`;
}
// #mroot n'existe pas dans le gabarit de MyQualité : chaque fenêtre le crée
// au besoin. Sans lui, l'aperçu d'une pièce jointe ne s'ouvrait jamais.
function _ncMroot(){ return document.getElementById('mroot')||(function(){ const d=document.createElement('div'); d.id='mroot'; document.body.appendChild(d); return d; })(); }
function ncFermerModale(){ const m=document.getElementById('mroot'); if(m) m.innerHTML=''; _ncApercuLiberer(); }

// ─── Aperçu d'une pièce jointe ──────────────────────────────────────
// Photo affichée telle quelle ; tout le reste (PDF, email .eml/.msg, Word,
// texte) passe par /apercu, qui rend un PDF : rien de déposé n'est affiché en HTML.
function _ncApercuLiberer(){ if(S.ncApercuBlob){ URL.revokeObjectURL(S.ncApercuBlob); S.ncApercuBlob=null; } }
async function ncApercu(fid){
  if(!S.current) return;
  const n=S.current, files=S.currentFiles||[];
  const f=files.find(x=>x.id===fid); if(!f) return;
  _ncApercuLiberer();
  const i=files.indexOf(f);
  const brut=`/api/qualite/nc/${n.id}/fichiers/${f.id}`;
  const et=f.suivi_id?(n.suivis||[]).find(s=>s.id===f.suivi_id):null;
  const ou=et?`Étape du ${fmtDate(et.date_action)}`:'Pièce de la NC';
  const nav=files.length>1?`<button type="button" class="nc-ap-btn" title="Pièce précédente" onclick="ncApercu(${files[(i-1+files.length)%files.length].id})">‹</button><span class="nc-ap-pos">${i+1} / ${files.length}</span><button type="button" class="nc-ap-btn" title="Pièce suivante" onclick="ncApercu(${files[(i+1)%files.length].id})">›</button>`:'';
  _ncMroot().innerHTML=`<div class="nc-ap-ov" onclick="if(event.target===this)ncFermerModale()"><div class="nc-ap" onclick="event.stopPropagation()">
    <div class="nc-ap-tete">
      <div class="nc-ap-nom"><b id="nc-ap-titre"></b><small>${escHtml(ou)} · ${escHtml(fmtDate(f.uploaded_at))}</small></div>
      ${nav}
      <a class="nc-ap-btn" href="${brut}" download title="Télécharger le fichier d'origine">${NC_ICO.telecharger} Télécharger</a>
      <button type="button" class="nc-ap-btn" title="Fermer" onclick="ncFermerModale()">×</button>
    </div>
    <div class="nc-ap-corps" id="nc-ap-corps"><div class="nc-ap-etat">Chargement…</div></div>
  </div></div>`;
  document.getElementById('nc-ap-titre').textContent=f.original_name||'Fichier';
  const corps=document.getElementById('nc-ap-corps');
  if(_ncIsImage(f)){
    corps.innerHTML=`<img src="${brut}" alt="">`;
    return;
  }
  try{
    const r=await api(brut+'/apercu');
    if(document.getElementById('nc-ap-corps')!==corps) return;
    if(!r.ok){
      const x=await r.json().catch(()=>({}));
      corps.innerHTML=`<div class="nc-ap-etat"></div>`;
      corps.firstChild.textContent=x.detail||'Aperçu impossible — téléchargez le fichier.';
      return;
    }
    S.ncApercuBlob=URL.createObjectURL(await r.blob());
    corps.innerHTML=`<iframe src="${S.ncApercuBlob}" title="Aperçu"></iframe>`;
  }catch(e){ if(e.message!=='unauth'){ corps.innerHTML='<div class="nc-ap-etat">Erreur réseau.</div>'; } }
}
async function ncCloturer(){
  ncFermerModale();
  const ok=await _ncSuiviRequete('/api/qualite/nc/'+S.current.id+'/cloturer','POST',null,'NC clôturée et archivée.');
  if(ok) S.ncs=S.ncs.filter(x=>x.id!==S.current.id);
}
async function ncRouvrir(){
  await _ncSuiviRequete('/api/qualite/nc/'+S.current.id+'/rouvrir','POST',null,'NC rouverte.');
}

// Fichiers de la fiche
function onDragOver(e){e.preventDefault();e.currentTarget.classList.add('drag');}
function onDragLeave(e){e.currentTarget.classList.remove('drag');}
async function onDrop(e, ncId){
  e.preventDefault();e.currentTarget.classList.remove('drag');
  for(const f of Array.from(e.dataTransfer.files||[])) await uploadFile(ncId, f, true);
  renderDetail(); showToast('Fichier(s) ajouté(s).','success');
}
async function onFileInput(e, ncId){
  const files=Array.from(e.target.files||[]);
  for(const f of files) await uploadFile(ncId, f, true);
  e.target.value='';
  if(files.length){ renderDetail(); showToast(files.length>1?files.length+' fichiers ajoutés.':'Fichier ajouté.','success'); }
}
async function uploadFile(ncId, file, silencieux){
  if(_ncRo()) return false;
  try{
    const fd=new FormData();fd.append('file', file);
    const r=await api('/api/qualite/nc/'+ncId+'/fichiers',{method:'POST',body:fd});
    if(!r.ok){const d=await r.json().catch(()=>({}));showToast((d.detail||'Envoi impossible')+' : '+file.name,'danger');return false;}
    const list=await r.json();
    if(S.current&&S.current.id===ncId) S.currentFiles=list;
    if(!silencieux){ renderDetail(); showToast('Fichier ajouté.','success'); }
    return true;
  }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');return false;}
}
async function delFichier(fileId){
  if(_ncRo()||!S.current) return;
  if(!confirm('Supprimer ce fichier ?')) return;
  try{
    const r=await api('/api/qualite/nc/'+S.current.id+'/fichiers/'+fileId,{method:'DELETE'});
    if(!r.ok){showToast('Suppression impossible.','danger');return;}
    await loadFiles(S.current.id);renderDetail();showToast('Fichier supprimé.','info');
  }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');}
}

// Prise de connaissance par service et validations (inchangées).
function ackCardHtml(n){
  if(!S.ackServices||!S.ackServices.length) return '';
  const acks=n.service_acks||{};
  const items=S.ackServices.map(function(s){
    const a=acks[s.key];
    const sub=a?(escHtml(a.user_nom||'?')+' · '+escHtml(fmtDateTime(a.ack_at))):'En attente';
    return '<div class="ack-card-item'+(S.myAckService===s.key?' mine':'')+'">'
      +'<span class="ack-dot'+(a?' done':'')+'" style="color:'+s.color+'"></span>'
      +'<div class="ack-card-info"><div class="ack-card-label">'+escHtml(s.label)+'</div><div class="ack-card-sub">'+sub+'</div></div></div>';
  }).join('');
  let actions='';
  if(S.myAckService){
    const mine=acks[S.myAckService];
    actions=mine
      ? '<div class="ack-card-actions"><span style="font-size:12px;color:var(--ok);font-weight:600">✓ Votre service a pris connaissance de cette NC le '+escHtml(fmtDateTime(mine.ack_at))+'</span><button type="button" class="btn btn-ghost btn-sm" onclick="unackCurrentNC()">Retirer</button></div>'
      : '<div class="ack-card-actions"><button type="button" class="btn btn-accent btn-sm" onclick="ackCurrentNC()">Marquer comme lu</button><span style="font-size:11px;color:var(--muted)">au nom de votre service</span></div>';
  }
  return '<div class="card"><div class="card-title">Prise de connaissance par service</div><div class="ack-card-row">'+items+'</div>'+actions+'</div>';
}
async function _ncAck(method, msg){
  if(!S.current) return;
  try{
    const r=await api('/api/qualite/nc/'+S.current.id+'/ack',{method});
    if(!r.ok){showToast('Enregistrement impossible.','danger');return;}
    const d=await r.json(); S.current.service_acks=d.service_acks; renderDetail(); showToast(msg,'success');
  }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');}
}
function ackCurrentNC(){ return _ncAck('POST','Prise de connaissance enregistrée.'); }
function unackCurrentNC(){ return _ncAck('DELETE','Prise de connaissance retirée.'); }

function validBox(label, name, at, kind, canSign){
  const signed=!!name;
  return `<div class="valid-box${signed?' signed':''}">
    <div class="valid-box-title">${escHtml(label)}</div>
    ${signed?`<div class="valid-box-name">${escHtml(name)}</div><div class="valid-box-date">Signé le ${escHtml(fmtDateTime(at))}</div>`:'<div style="font-size:12px;color:var(--muted)">En attente de signature</div>'}
    ${(canSign&&!_ncRo())?`<div class="valid-box-actions">${signed?`<button type="button" class="btn btn-ghost btn-sm" onclick="revokeValid('${kind}')">Retirer la signature</button>`:`<button type="button" class="btn btn-ok btn-sm" onclick="signValid('${kind}')">Signer</button>`}</div>`:''}
  </div>`;
}
async function _ncValid(kind, revoke, msg){
  if(_ncRo()||!S.current) return;
  try{
    const r=await api('/api/qualite/nc/'+S.current.id+'/valider',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind,revoke})});
    if(!r.ok){const d=await r.json().catch(()=>({}));showToast(d.detail||'Enregistrement impossible.','danger');return;}
    const files=S.currentFiles; S.current=await r.json(); S.currentFiles=files; renderDetail(); showToast(msg,'success');
  }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');}
}
function signValid(kind){ return _ncValid(kind,false,'Signature enregistrée.'); }
function revokeValid(kind){ if(confirm('Retirer la signature ?')) return _ncValid(kind,true,'Signature retirée.'); }

// ── Création ───────────────────────────────────────────────────────
function openCreateModal(){
  if(_ncRo()) return;
  S.ncNouveauxFichiers=[];
  ['c-client','c-refprod','c-ar','c-desc','c-qte','c-ia-texte'].forEach(id=>{const el=document.getElementById(id);if(el){el.value='';el.classList.remove('nc-ia-rempli');}});
  ['c-date','c-type','c-grav'].forEach(id=>document.getElementById(id)?.classList.remove('nc-ia-rempli'));
  const g=document.getElementById('c-grav'); if(g) g.value='mineure';
  const ie=document.getElementById('c-ia-etat'); if(ie) ie.innerHTML='';
  S.ncIaEnCours=false;
  document.getElementById('c-date').value=_ncToday();
  document.getElementById('c-date').max=_ncToday();
  document.getElementById('c-type').value='client';
  const ar=document.getElementById('c-arclient'); ar.checked=false; ar.closest('.nc-check').classList.remove('on');
  _ncRenderNouveauxFichiers();
  document.getElementById('create-modal').style.display='flex';
  requestAnimationFrame(()=>document.getElementById('c-client').focus());
  // « Créer une NC » depuis un message de la messagerie (chat_widget_plus.js) :
  // le texte du message attend dans localStorage, deux minutes au plus.
  try{
    const brut=localStorage.getItem('mysifa-nc-depuis-message');
    if(brut){
      localStorage.removeItem('mysifa-nc-depuis-message');
      const o=JSON.parse(brut);
      const desc=document.getElementById('c-desc');
      if(o&&o.texte&&desc&&Date.now()-Number(o.at||0)<120000) desc.value=String(o.texte).slice(0,4000);
    }
  }catch(e){}
}
function closeCreateModal(){document.getElementById('create-modal').style.display='none';S.ncNouveauxFichiers=[];}
function ncAjouterNouveauxFichiers(list){
  for(const f of Array.from(list||[])) S.ncNouveauxFichiers.push(f);
  _ncRenderNouveauxFichiers();
}
function ncRetirerNouveauFichier(i){ S.ncNouveauxFichiers.splice(i,1); _ncRenderNouveauxFichiers(); }
function _ncRenderNouveauxFichiers(){
  const box=document.getElementById('c-files'); if(!box) return;
  (S._ncApercus||[]).forEach(u=>URL.revokeObjectURL(u)); S._ncApercus=[];
  box.innerHTML='';
  (S.ncNouveauxFichiers||[]).forEach((f,i)=>{
    const row=document.createElement('div'); row.className='nc-file-pending';
    if(/^image\//.test(f.type)){ const u=URL.createObjectURL(f); S._ncApercus.push(u); const im=document.createElement('img'); im.src=u; im.alt=''; row.appendChild(im); }
    else { const s=document.createElement('span'); s.innerHTML=NC_ICO.doc; s.style.flex='0 0 auto'; row.appendChild(s); }
    const nm=document.createElement('span'); nm.textContent=f.name; row.appendChild(nm);
    const b=document.createElement('button'); b.type='button'; b.className='nc-doc-del'; b.title='Retirer'; b.innerHTML=NC_ICO.croix; b.onclick=()=>ncRetirerNouveauFichier(i); row.appendChild(b);
    box.appendChild(row);
  });
}
// ── Plainte client lue par l'IA ───────────────────────────────────
function ncIaDeposer(list){
  const l=Array.from(list||[]); if(!l.length) return;
  ncAjouterNouveauxFichiers(l);
  ncIaAnalyser();
}
async function ncIaAnalyser(){
  if(_ncRo()||S.ncIaEnCours) return;
  const etat=document.getElementById('c-ia-etat');
  const texte=(document.getElementById('c-ia-texte')?.value||'').trim();
  const fichiers=S.ncNouveauxFichiers||[];
  if(!fichiers.length&&!texte){showToast('Déposer la plainte ou coller le texte de l\'email.','danger');return;}
  S.ncIaEnCours=true;
  document.getElementById('c-ia')?.classList.add('ia-travail');
  if(etat) etat.innerHTML='<div class="nc-ia-encours"><div class="spin"></div>Lecture de la plainte…</div>';
  const btn=document.getElementById('create-btn'); if(btn) btn.disabled=true;
  try{
    const fd=new FormData();
    fichiers.forEach(f=>fd.append('fichiers',f));
    fd.append('texte',texte);
    const r=await api('/api/qualite/nc-analyse-plainte',{method:'POST',body:fd});
    const d=await r.json().catch(()=>({}));
    if(!r.ok){ if(etat) etat.innerHTML=`<span class="warn">${escHtml(d.detail||'Lecture impossible.')}</span>`; return; }
    _ncIaRemplir(d.champs||{});
    const c=d.champs||{};
    const points=(c.a_verifier||[]).concat(d.notes||[]);
    let h='<strong>Fiche remplie par l\'IA</strong> — les champs encadrés viennent de la plainte, relisez-les avant de créer la NC.';
    if(c.contact) h+=`<div style="margin-top:4px">Contact client : ${escHtml(c.contact)}</div>`;
    if(points.length) h+=`<div class="warn" style="margin-top:6px">À vérifier</div><ul>${points.map(x=>`<li>${escHtml(x)}</li>`).join('')}</ul>`;
    if(etat) etat.innerHTML=h;
  }catch(e){ if(e.message!=='unauth'){ if(etat) etat.innerHTML='<span class="warn">Erreur réseau — réessayez.</span>'; } }
  finally{ S.ncIaEnCours=false; if(btn) btn.disabled=false; document.getElementById('c-ia')?.classList.remove('ia-travail'); }
}
function _ncIaRemplir(c){
  const poser=(id,val)=>{
    const el=document.getElementById(id); if(!el||val==null||val==='') return;
    el.value=val; el.classList.add('nc-ia-rempli');
    el.addEventListener('input',()=>el.classList.remove('nc-ia-rempli'),{once:true});
    el.addEventListener('change',()=>el.classList.remove('nc-ia-rempli'),{once:true});
  };
  poser('c-client',c.client);
  poser('c-refprod',c.ref_produit);
  poser('c-ar',c.numero_commande);
  poser('c-qte',c.quantite_concernee);
  if(c.date_nc&&c.date_nc<=_ncToday()) poser('c-date',c.date_nc);
  let obs=c.observation||'';
  if(obs&&c.contact) obs+='\n\nSignalé par '+c.contact+'.';
  poser('c-desc',obs);
  poser('c-type',c.type_nc);
  poser('c-grav',c.gravite);
}

async function submitCreate(){
  if(_ncRo()) return;
  const v=id=>(document.getElementById(id).value||'').trim();
  const body={
    date_nc:v('c-date')||null,
    client_fournisseur:v('c-client')||null,
    ref_client:v('c-refprod')||null,
    numero_ar:v('c-ar')||null,
    description:v('c-desc')||null,
    type_nc:document.getElementById('c-type').value,
    gravite:document.getElementById('c-grav')?.value||'mineure',
    quantite_concernee:v('c-qte')||null,
    ar_client_envoye:document.getElementById('c-arclient').checked,
  };
  if(!body.client_fournisseur){showToast('Indiquer le client.','danger');document.getElementById('c-client').focus();return;}
  if(!body.description){showToast('Décrire ce qui a été observé.','danger');document.getElementById('c-desc').focus();return;}
  const btn=document.getElementById('create-btn');
  btn.disabled=true;btn.textContent='Création…';
  try{
    const r=await api('/api/qualite/nc',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(!r.ok){const d=await r.json().catch(()=>({}));showToast(d.detail||'Création impossible.','danger');return;}
    const nc=await r.json();
    const fichiers=(S.ncNouveauxFichiers||[]).slice();
    let ko=0;
    for(let i=0;i<fichiers.length;i++){
      btn.textContent='Envoi des fichiers '+(i+1)+'/'+fichiers.length+'…';
      if(!(await uploadFile(nc.id, fichiers[i], true))) ko++;
    }
    closeCreateModal();
    showToast(ko?('NC créée — '+ko+' fichier(s) non envoyé(s).'):'NC créée.', ko?'danger':'success');
    S.ncArchives=false;
    loadNCs();
    openDetail(nc.id);
  }catch(e){if(e.message!=='unauth')showToast('Erreur réseau.','danger');}
  finally{btn.disabled=false;btn.textContent='Créer la NC';}
}
"""

# Fenêtre de création : remplace le contenu de #create-modal de la page.
NC_CREATE_MODAL = r"""<div class="modal-ov" id="create-modal" style="display:none" onclick="if(event.target===this)closeCreateModal()">
  <div class="modal lg ncx" onclick="event.stopPropagation()">
    <button type="button" class="modal-close" onclick="closeCreateModal()">×</button>
    <div class="modal-title">Nouvelle non-conformité</div>
    <div class="nc-ia ia-zone qual-write" id="c-ia">
      <div class="nc-ia-titre"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/></svg> Remplir depuis la plainte du client <span class="ia-badge">IA</span></div>
      <label class="upload-zone" ondragover="event.preventDefault();this.classList.add('drag')" ondragleave="this.classList.remove('drag')" ondrop="event.preventDefault();this.classList.remove('drag');ncIaDeposer(event.dataTransfer.files)">
        <div style="font-size:13px">Glisser la plainte ici, ou cliquer pour choisir</div>
        <input type="file" multiple onchange="ncIaDeposer(this.files);this.value=''">
      </label>
      <details>
        <summary>ou coller le texte de l'email</summary>
        <textarea class="form-textarea" id="c-ia-texte" rows="5" placeholder="Copier-coller l'email du client, avec son en-tête (de, date, objet) si possible"></textarea>
        <div style="display:flex;justify-content:flex-end;margin-top:8px"><button type="button" class="btn btn-sm ia-btn" onclick="ncIaAnalyser()">Analyser</button></div>
      </details>
      <div class="nc-ia-etat" id="c-ia-etat"></div>
    </div>
    <div class="form-grid">
      <div>
        <label class="form-label" for="c-date">Date</label>
        <input type="date" class="form-input" id="c-date">
      </div>
      <div>
        <label class="form-label" for="c-client">Client</label>
        <input type="text" class="form-input" id="c-client" placeholder="Nom du client" autocomplete="off">
      </div>
      <div>
        <label class="form-label" for="c-refprod">Référence produit</label>
        <input type="text" class="form-input" id="c-refprod" placeholder="ex : 91/0001">
      </div>
      <div>
        <label class="form-label" for="c-ar">N° de commande AR <span style="text-transform:none;color:var(--muted);font-weight:400">(facultatif)</span></label>
        <input type="text" class="form-input" id="c-ar" placeholder="ex : 9930854">
      </div>
      <div>
        <label class="form-label" for="c-qte">Quantité concernée <span style="text-transform:none;color:var(--muted);font-weight:400">(facultatif)</span></label>
        <input type="text" class="form-input" id="c-qte" placeholder="ex : 150 000 ex">
      </div>
      <div>
        <label class="form-label" for="c-grav">Gravité</label>
        <select class="form-select" id="c-grav">
          <option value="mineure">Mineure</option>
          <option value="majeure">Majeure</option>
          <option value="critique">Critique</option>
        </select>
      </div>
      <div class="col-2">
        <label class="form-label" for="c-desc">Observation</label>
        <textarea class="form-textarea" id="c-desc" rows="4" placeholder="Ce qui a été constaté, par qui, sur quelle quantité…"></textarea>
      </div>
      <div class="col-2">
        <label class="form-label">Photos et documents</label>
        <label class="upload-zone" ondragover="event.preventDefault();this.classList.add('drag')" ondragleave="this.classList.remove('drag')" ondrop="event.preventDefault();this.classList.remove('drag');ncAjouterNouveauxFichiers(event.dataTransfer.files)">
          <div style="font-size:13px">Glisser les photos ou la boucle d'emails ici, ou cliquer pour choisir</div>
          <input type="file" multiple onchange="ncAjouterNouveauxFichiers(this.files);this.value=''">
        </label>
        <div class="nc-files-pending" id="c-files"></div>
      </div>
      <div class="col-2">
        <label class="nc-check">
          <input type="checkbox" id="c-arclient" onchange="this.closest('.nc-check').classList.toggle('on',this.checked)">
          Accusé de réception NC client envoyé
        </label>
      </div>
      <div>
        <label class="form-label" for="c-type">Origine</label>
        <select class="form-select" id="c-type">
          <option value="client">Client (réclamation)</option>
          <option value="interne">Interne (production)</option>
          <option value="fournisseur">Fournisseur</option>
          <option value="logistique">Logistique / expédition</option>
        </select>
      </div>
    </div>
    <div class="modal-actions">
      <button type="button" class="btn btn-ghost" onclick="closeCreateModal()">Annuler</button>
      <button type="button" class="btn btn-accent" id="create-btn" onclick="submitCreate()">Créer la NC</button>
    </div>
  </div>
</div>"""
