"""Portail MySifa — assets CSS/JS (injectés dans app/web/html.py). Pas de route FastAPI ici."""

PORTAL_MAIN_CSS = r"""
/* ── Portail MySifa ─────────────────────────────────────────────── */
.portal-page{position:relative;z-index:1;min-height:100vh;display:flex;flex-direction:column;
  align-items:center;justify-content:flex-start;gap:32px;padding:48px 20px 32px}
.portal-logo{text-align:center}
.portal-logo .brand{font-size:42px;font-weight:800;letter-spacing:-2px}
.portal-logo .brand span{color:var(--accent)}
.portal-logo .tagline{font-size:14px;color:var(--muted);margin-top:8px;letter-spacing:1px}
.portal-search{width:100%;max-width:720px}
.portal-search form{display:flex;gap:10px;align-items:center}
.portal-search input{
  flex:1;
  background:var(--card);
  border:1.5px solid var(--border);
  border-radius:14px;
  padding:14px 16px;
  color:var(--text);
  font-size:14px;
  font-family:inherit;
  outline:none;
  transition:border-color .15s, box-shadow .15s;
}
.portal-search input:focus{border-color:var(--accent);box-shadow:0 0 0 4px color-mix(in srgb,var(--accent,#22d3ee) 14%,transparent)}
.portal-search-input-wrap{position:relative;flex:1}
.portal-search-input-wrap input{width:100%;box-sizing:border-box;padding-left:46px}
.portal-search-glogo{position:absolute;left:14px;top:50%;transform:translateY(-50%);width:20px;height:20px;pointer-events:none;display:flex;align-items:center;justify-content:center}
.portal-search .portal-search-submit{position:absolute;left:-9999px;top:auto;width:1px;height:1px;overflow:hidden}
.portal-search button{
  background:var(--accent);
  color:var(--bg);
  border:none;
  border-radius:14px;
  padding:14px 16px;
  font-size:13px;
  font-weight:800;
  cursor:pointer;
  font-family:inherit;
  display:inline-flex;
  align-items:center;
  gap:8px;
  transition:filter .15s, box-shadow .15s, transform .05s;
}
.portal-search button:hover{filter:brightness(1.05);box-shadow:0 0 0 4px color-mix(in srgb,var(--accent,#22d3ee) 18%,transparent)}
.portal-search button:active{transform:translateY(1px)}
.portal-search-hint{font-size:11px;color:var(--muted);margin-top:8px;text-align:left}
.portal-settings-corner{
  position:fixed;top:20px;right:20px;z-index:100;
  width:52px;height:52px;border-radius:16px;
  display:flex;align-items:center;justify-content:center;
  background:var(--card);border:1px solid var(--border);cursor:pointer;
  color:var(--text2);transition:border-color .15s,background .15s,box-shadow .15s,transform .05s,color .15s;
  padding:0;font-family:inherit}
.portal-settings-corner:hover{
  border-color:var(--accent);background:var(--accent-bg);color:var(--accent);
  box-shadow:0 8px 28px color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)}
.portal-settings-corner:active{transform:translateY(1px)}
.portal-settings-corner:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.portal-corner-stack{position:fixed;top:20px;right:20px;z-index:120;display:flex;flex-direction:column;gap:10px}
/* Important: must be relative so the badge positions on the right button. */
.portal-corner-stack .portal-settings-corner{position:relative;top:auto;right:auto}
/* Marque RVGI du bouton ERP. Le fichier source est bleu sur fond transparent :
   lisible sur le thème clair, trop sombre sur le thème sombre. Deux fichiers,
   un seul affiché — plutôt qu'un filtre CSS qui abîmerait la découpe de
   l'oiseau (elle est faite dans l'alpha, pas en blanc). */
.rvgi-mark{display:inline-flex;align-items:center;flex-shrink:0}
.rvgi-mark img{width:40px;height:auto;display:block}
.rvgi-mark .rvgi-clair{display:none}
body.light .rvgi-mark .rvgi-sombre{display:none}
body.light .rvgi-mark .rvgi-clair{display:block}
.portal-corner-badge{position:absolute;top:8px;left:8px;min-width:18px;height:18px;padding:0 5px;border-radius:999px;
  background:rgba(248,113,113,.95);color:#fff;font-size:10px;font-weight:800;font-family:monospace;
  display:inline-flex;align-items:center;justify-content:center;box-shadow:0 6px 18px rgba(0,0,0,.25)}
.portal-prof-ring.prof-ring{
  position:absolute;top:-5px;left:-5px;z-index:2;pointer-events:none;
  width:30px;height:30px;background:transparent;border:none;border-radius:50%;
  box-shadow:none;
}
.portal-humeur-badge{
  position:absolute;bottom:-4px;left:-4px;z-index:3;pointer-events:none;
  font-size:16px;line-height:1;
  filter:drop-shadow(0 1px 3px rgba(0,0,0,.55));
}
.portal-prof-ring.prof-ring svg{width:30px;height:30px}
.portal-prof-ring .prof-ring-label{opacity:1;font-size:8px}
.prof-ring{position:relative;flex-shrink:0;width:34px;height:34px}
.prof-ring svg{display:block;width:34px;height:34px}
.prof-ring-track{stroke:var(--border)}
.prof-ring-bar{stroke:var(--accent);stroke-linecap:round;transition:stroke-dashoffset .25s ease}
.prof-ring[data-tier="low"] .prof-ring-bar{stroke:var(--danger)}
.prof-ring[data-tier="mid"] .prof-ring-bar{stroke:var(--warn)}
.prof-ring[data-tier="high"] .prof-ring-bar{stroke:var(--ok)}
.prof-ring-label{
  position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
  font-size:9px;font-weight:800;color:var(--text);letter-spacing:-.02em;
  opacity:0;pointer-events:none;
}
.portal-apps{display:flex;gap:14px;flex-wrap:wrap;justify-content:center;align-items:stretch}
.portal-apps--reorderable .portal-app:not(.portal-app--busy){cursor:grab;touch-action:manipulation;
  -webkit-touch-callout:none;-webkit-user-select:none;user-select:none}
.portal-apps--reorderable .portal-app--dragging{cursor:grabbing;opacity:.92;z-index:5;
  box-shadow:0 12px 36px rgba(0,0,0,.35);transform:scale(1.02)}
.portal-apps--reorderable .portal-app--placeholder{
  cursor:default;
  background:transparent;
  border:2px dashed color-mix(in srgb,var(--accent,#22d3ee) 55%,transparent);
  box-shadow:none!important;
  transform:none!important;
}
body.light .portal-apps--reorderable .portal-app--placeholder{border-color:color-mix(in srgb,var(--accent,#0891b2) 55%,transparent)}
.portal-apps--reorderable .portal-app--placeholder:hover{
  border-color:color-mix(in srgb,var(--accent,#22d3ee) 75%,transparent);
  background:color-mix(in srgb,var(--accent,#22d3ee) 6%,transparent);
  box-shadow:none!important;
  transform:none!important;
}
body.light .portal-apps--reorderable .portal-app--placeholder:hover{background:color-mix(in srgb,var(--accent,#0891b2) 6%,transparent)}
.portal-apps--reorderable .portal-app--placeholder .portal-ph-plus{
  font-size:28px;
  font-weight:900;
  color:var(--muted);
  line-height:1;
  margin-bottom:4px;
}
.portal-apps--reorderable .portal-app--placeholder .portal-ph-label{
  font-size:11px;
  font-weight:800;
  color:var(--muted);
  text-transform:uppercase;
  letter-spacing:.6px;
}
.portal-apps--reorderable .portal-app--disabled{cursor:grab}
.portal-apps-hint{font-size:11px;color:var(--muted);text-align:center;margin:8px 0 0;width:100%;line-height:1.35}
.portal-app{display:flex;flex-direction:column;align-items:center;gap:6px;
  background-color:var(--card);border:1px solid var(--border);border-radius:14px;
  padding:14px 10px;cursor:pointer;transition:all .2s;text-decoration:none;
  width:140px;height:140px;flex:0 0 140px;box-sizing:border-box;
  justify-content:flex-start;aspect-ratio:1/1}
.portal-app--disabled{cursor:default;opacity:.6;position:relative}
.portal-app--disabled:hover{border-color:var(--border);background-color:var(--card)}
.badge-dev{position:absolute;top:8px;right:8px;font-size:9px;font-weight:700;padding:2px 8px;border-radius:20px;background:var(--warn);color:#0a0e17;text-transform:uppercase;letter-spacing:.5px}
.portal-app:hover{border-color:var(--accent);background-color:var(--card);
  transform:translateY(-3px);box-shadow:0 10px 32px color-mix(in srgb,var(--accent,#22d3ee) 14%,transparent)}
.portal-app--busy{pointer-events:none;opacity:.8;position:relative;transform:none!important;box-shadow:none!important}
.portal-app--busy::after{
  content:'Chargement…';position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
  background:rgba(10,14,23,.72);border-radius:16px;font-size:12px;font-weight:700;color:var(--accent);letter-spacing:.02em}
body.light .portal-app--busy::after{background:rgba(255,255,255,.88);color:var(--accent)}
.portal-app-icon{display:flex;align-items:center;justify-content:center;line-height:1;flex-shrink:0;position:relative}
.portal-app-badge{position:absolute;top:-6px;right:-12px;min-width:22px;height:20px;padding:0 7px;border-radius:999px;background:var(--danger);color:#fff;font-size:11px;font-weight:800;font-family:ui-monospace,monospace;display:inline-flex;align-items:center;justify-content:center;box-shadow:0 0 0 2px var(--card);line-height:1;letter-spacing:.5px}
.portal-app-name{font-size:14px;font-weight:800;color:var(--text);flex-shrink:0;text-align:center;line-height:1.2}
.portal-app-desc{font-size:10px;color:var(--muted);text-align:center;max-width:100%;line-height:1.3;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
  flex:0 0 auto;margin:0;width:100%}
.portal-user{font-size:12px;color:var(--muted);display:flex;align-items:center;gap:8px}
.portal-logout{background:none;border:none;color:var(--muted);cursor:pointer;
  font-size:12px;font-family:inherit;text-decoration:underline;
  display:inline-flex;align-items:center;gap:6px;line-height:1;padding:4px 6px;border-radius:6px;
  transition:color .15s,box-shadow .2s,background .15s}
.portal-logout:hover{color:var(--accent);text-shadow:0 0 12px color-mix(in srgb,var(--accent,#22d3ee) 45%,transparent);background:color-mix(in srgb,var(--accent,#22d3ee) 8%,transparent)}
.portal-logout:hover:last-of-type{color:var(--danger);text-shadow:0 0 12px rgba(248,113,113,.4);background:rgba(248,113,113,.08)}
body.light .portal-logout:hover{text-shadow:0 0 12px color-mix(in srgb,var(--accent,#0891b2) 35%,transparent)}
body.light .portal-logout:hover:last-of-type{text-shadow:0 0 12px rgba(220,38,38,.35)}

/* ── Hover tuiles d'application — pastille icône qui passe du fond accent translucide au plein accent ── */
.portal-app{transition:transform .34s cubic-bezier(.22,.61,.36,1),box-shadow .34s cubic-bezier(.22,.61,.36,1),border-color .34s cubic-bezier(.22,.61,.36,1),background-color .34s cubic-bezier(.22,.61,.36,1)}
.portal-app:hover{transform:translateY(-3px);box-shadow:0 12px 26px rgba(27,37,71,.10);border-color:color-mix(in srgb,var(--accent) 30%,var(--border))}
.portal-app-icon{background:var(--accent-bg);color:var(--accent);width:50px;height:50px;border-radius:13px;transition:background .34s cubic-bezier(.22,.61,.36,1),color .34s cubic-bezier(.22,.61,.36,1)}
.portal-app:hover .portal-app-icon{background:var(--accent);color:#fff}
.portal-app--disabled:hover .portal-app-icon{background:var(--accent-bg);color:var(--accent)}

/* ── Pill bar (haut droite) — fusion des 5 cartes corner en un seul cylindre ── */
.portal-corner-stack{padding:8px 6px;background:var(--card);border:1px solid var(--border);border-radius:20px;
  box-shadow:0 8px 32px rgba(0,0,0,.18),inset 0 1px 0 rgba(255,255,255,.04);gap:2px}
body.light .portal-corner-stack{box-shadow:0 8px 32px rgba(15,23,42,.10)}
.portal-corner-stack .portal-settings-corner{
  width:44px;height:44px;border-radius:12px;background:transparent;border:1px solid transparent;
  color:var(--muted);box-shadow:none;transition:background .15s,color .15s,border-color .15s}
.portal-corner-stack .portal-settings-corner:hover{
  background:var(--accent-bg);color:var(--accent);border-color:transparent;box-shadow:none}
.portal-corner-stack .portal-settings-corner:focus-visible{outline:none;box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#22d3ee) 25%,transparent);background:var(--accent-bg);color:var(--accent)}
.portal-corner-stack .portal-corner-badge{top:4px;left:4px;box-shadow:0 0 0 2px var(--card)}
.portal-corner-stack .portal-prof-ring.prof-ring{top:-2px;left:-2px;width:24px;height:24px}
.portal-corner-stack .portal-prof-ring.prof-ring svg{width:24px;height:24px}
.portal-corner-stack .portal-humeur-badge{bottom:-2px;left:-2px}
/* Chevron masquer / afficher la barre. Replié, seul le chevron reste. Bureau
   uniquement : sous 900 px la barre change de disposition et ne se replie pas. */
.portal-corner-stack .portal-corner-toggle{height:28px}
.portal-corner-stack .portal-corner-toggle svg{transition:transform .2s}
.portal-corner-stack--replie > :not(.portal-corner-toggle){display:none!important}
.portal-corner-stack--replie .portal-corner-toggle{height:44px}
.portal-corner-stack--replie .portal-corner-toggle svg{transform:rotate(180deg)}
@media (max-width:900px){
  .portal-corner-stack .portal-corner-toggle{display:none!important}
  .portal-corner-stack--replie > :not(.portal-corner-toggle){display:revert!important}
}

/* ── Volets du portail : un panneau flottant, jamais coupé ──────────────
   Première version : le volet était un enfant de son déclencheur, en position
   absolue. Conséquence, il héritait de sa place dans la page — une tuile en bas
   d'écran ouvrait un volet qui sortait par le bas, et les dernières entrées
   devenaient inatteignables. Le défilement interne ne réglait rien : encore
   fallait-il que la souris tombe dessus.
   Le volet vit donc maintenant dans le corps du document, en position fixe, et
   c'est le JS qui le place dans la fenêtre (portalVoletPlacer). Il ne peut plus
   déborder. Un enfant en `position:fixed` d'un élément transformé se
   positionnerait par rapport à celui-ci — et les tuiles ont justement un
   `transform` au survol : d'où le déplacement dans <body>, et non un simple
   changement de position.
   Les couleurs restent celles du thème : un sous-menu n'est pas un endroit où
   introduire une palette. */
.portal-vol{position:relative;display:flex}
.portal-vol-pop{position:fixed;top:0;left:0;width:288px;max-width:calc(100vw - 24px);
  background:var(--card);border:1px solid var(--border);border-radius:14px;
  padding:0 0 6px;box-shadow:0 18px 46px rgba(0,0,0,.28);
  z-index:9000;display:none;text-align:left;
  /* Filet de sécurité : une liste plus haute que l'écran défile, mais avec le
     placement ci-dessous et deux colonnes, on n'y arrive quasiment jamais. */
  overflow-y:auto;overscroll-behavior:contain}
body.light .portal-vol-pop{box-shadow:0 18px 46px rgba(15,23,42,.14)}
.portal-vol-pop.ouvert{display:block}
.portal-vol-pop::-webkit-scrollbar{width:8px}
.portal-vol-pop::-webkit-scrollbar-thumb{background:var(--border);border-radius:99px}
/* Liste longue : deux colonnes plutôt qu'un panneau qui descend jusqu'en bas.
   Un groupe par colonne — on lit toujours « Produits » d'un côté et
   « Matières » de l'autre, jamais une colonne coupée au milieu d'un groupe. */
.portal-vol-pop--large{width:520px}
.portal-vol-corps--2col{display:grid;grid-template-columns:1fr 1fr;gap:0 4px;align-items:start}
/* Un groupe = un bloc insécable : en deux colonnes il bascule entier. */
.portal-vol-bloc{min-width:0}
.portal-vol-corps--colonnes .portal-vol-bloc{break-inside:avoid}
.portal-vol-corps--colonnes{column-count:2;column-gap:4px}
.portal-vol-corps--colonnes .portal-vol-item{break-inside:avoid}
.portal-vol-tete{display:flex;align-items:center;gap:9px;padding:11px 13px;
  background:var(--accent-bg);border-bottom:1px solid var(--border)}
.portal-vol-tete-ico{width:26px;height:26px;border-radius:8px;flex-shrink:0;
  display:flex;align-items:center;justify-content:center;
  background:var(--accent);color:var(--bg)}
.portal-vol-tete b{display:block;font-size:13px;font-weight:800;color:var(--text);line-height:1.2}
.portal-vol-tete i{display:block;font-style:normal;font-size:10.5px;color:var(--muted);margin-top:1px}
.portal-vol-groupe{font-size:9.5px;font-weight:800;letter-spacing:.13em;text-transform:uppercase;
  color:var(--muted);padding:10px 12px 5px}
.portal-vol-item{display:flex;align-items:center;gap:10px;width:calc(100% - 12px);margin:0 6px;
  text-align:left;background:none;border:none;border-radius:10px;padding:7px 8px;
  cursor:pointer;color:var(--text2);font:inherit;transition:background .12s}
.portal-vol-item:hover{background:var(--accent-bg)}
.portal-vol-item-ico{width:28px;height:28px;border-radius:9px;flex-shrink:0;
  display:flex;align-items:center;justify-content:center;
  background:var(--accent-bg);color:var(--accent);transition:background .12s,color .12s}
.portal-vol-item:hover .portal-vol-item-ico{background:var(--accent);color:var(--bg)}
.portal-vol-item-txt{min-width:0;flex:1}
.portal-vol-item b{display:block;font-size:12.5px;font-weight:700;color:var(--text);line-height:1.25}
.portal-vol-item i{display:block;font-style:normal;font-size:10.5px;color:var(--muted);margin-top:1px;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.portal-vol-item:hover b{color:var(--accent)}
.portal-vol-tag{flex-shrink:0;font-size:10px;font-weight:800;font-family:ui-monospace,monospace;
  padding:2px 7px;border-radius:999px;background:var(--accent-bg);color:var(--accent)}
.portal-vol-sep{height:1px;background:var(--border);margin:7px 10px}
.portal-vol-pied{display:flex;align-items:center;gap:8px;width:calc(100% - 12px);margin:2px 6px 0;
  border:none;border-radius:10px;padding:9px 10px;cursor:pointer;font:inherit;
  font-size:12px;font-weight:800;background:var(--accent-bg);color:var(--accent);
  transition:background .15s,color .15s}
.portal-vol-pied:hover{background:var(--accent);color:var(--bg)}
.portal-vol-vide{padding:12px 10px;font-size:11.5px;color:var(--muted)}
/* Le volet est une commodité souris et clavier : sur un écran tactile étroit,
   les mêmes raccourcis s'ouvrent par un appui maintenu sur la tuile
   (portalTuileFeuille). */
@media (max-width:900px){.portal-vol-pop{display:none!important}}

/* ── Tuiles : volet, épinglage, sections ──────────────────────────────── */
.portal-app{position:relative}
.portal-app:hover,.portal-app.ouvert{z-index:5}
.portal-app-chev,.portal-app-star{position:absolute;top:6px;width:22px;height:22px;
  border-radius:7px;border:none;background:none;padding:0;cursor:pointer;
  display:none;align-items:center;justify-content:center;color:var(--muted)}
.portal-app-star{left:6px}
.portal-app-chev{right:6px}
.portal-app:hover .portal-app-chev,.portal-app:hover .portal-app-star,
.portal-app.ouvert .portal-app-chev{display:flex}
.portal-app-chev:hover{background:var(--accent-bg);color:var(--accent)}
.portal-app-star:hover{background:var(--accent-bg);color:var(--warn)}
.portal-app-star.on{display:flex;color:var(--warn)}
.portal-apps-sec{display:flex;align-items:center;gap:10px;width:100%;margin:0 0 10px;padding:0 4px}
.portal-apps-sec h3{margin:0;font-size:10px;font-weight:800;letter-spacing:.14em;
  text-transform:uppercase;color:var(--muted)}
.portal-apps-sec .portal-apps-sec-trait{flex:1;height:1px;background:var(--border)}
.portal-apps-sec .portal-apps-sec-aide{font-size:11px;color:var(--muted)}
.portal-apps-sec-btn{background:var(--card);border:1px solid var(--border);border-radius:8px;
  padding:4px 10px;font:inherit;font-size:11px;font-weight:700;color:var(--text2);
  cursor:pointer;display:inline-flex;align-items:center;gap:6px;
  transition:background .15s,color .15s,border-color .15s}
.portal-apps-sec-btn:hover{background:var(--accent-bg);color:var(--accent);border-color:var(--accent)}
/* !important : les blocs mobiles (portrait, paysage) redeclarent
   `.portal-apps{display:grid}` plus bas dans la feuille. A specificite egale,
   c'est eux qui gagnaient — le bouton « Afficher / Masquer les autres »
   basculait la classe sans que rien ne disparaisse. */
.portal-apps--repliees{display:none!important}
.portal-apps--favoris{margin-bottom:22px}
.portal-apps-section{width:100%}
/* Rangée vide et titre sans objet : seulement pendant un glissement, comme cible. */
.portal-apps-section--vide,.portal-apps-sec--glisse{display:none}
.portal-apps-block--glisse .portal-apps-section--vide{display:block}
.portal-apps-block--glisse .portal-apps-sec--glisse{display:flex}
.portal-apps-block--glisse .portal-apps--repliees{display:flex!important}
.portal-apps-block--glisse .portal-apps-section--vide .portal-apps{min-height:96px;align-content:center;
  border:2px dashed color-mix(in srgb,var(--accent,#22d3ee) 55%,transparent);border-radius:14px}
.portal-apps-block--glisse .portal-apps-section--vide .portal-apps:empty::before{content:attr(data-vide);
  grid-column:1 / -1;align-self:center;width:100%;padding:0 12px;text-align:center;font-size:13px;font-weight:600;color:var(--muted)}

/* ── ⌘K badge in the Google search input ── */
.portal-search button.portal-search-cmdk-badge,
.portal-search-cmdk-badge{
  position:absolute;right:14px;top:50%;transform:translateY(-50%);
  display:inline-flex;align-items:center;gap:3px;padding:4px 9px;
  background:transparent!important;border:none!important;border-radius:0!important;
  color:var(--muted)!important;box-shadow:none!important;
  font-family:ui-monospace,'Cascadia Code',monospace;font-size:11px;font-weight:700;
  letter-spacing:.04em;line-height:1;cursor:pointer;user-select:none;
  transition:color .15s;pointer-events:auto;z-index:2}
.portal-search button.portal-search-cmdk-badge:hover,
.portal-search-cmdk-badge:hover{color:var(--accent)!important;filter:none!important;box-shadow:none!important}
.portal-search button.portal-search-cmdk-badge:active,
.portal-search-cmdk-badge:active{transform:translateY(-50%)!important}
.portal-search .portal-search-input-wrap input{padding-right:80px}

@media (max-width:900px){
  /* Portail mobile / tablette : layout vertical, tuiles compactes */
  .portal-page{padding:20px 16px 28px;gap:16px}
  .portal-logo{order:1}
  .portal-logo .brand{font-size:34px;letter-spacing:-1.5px}
  .portal-logo .tagline{font-size:12px;margin-top:4px}
  .portal-corner-stack{
    order:2;
    position:static;
    top:auto;
    right:auto;
    z-index:auto;
    flex-direction:row;
    flex-wrap:wrap;
    justify-content:center;
    gap:8px;
    width:100%;
    margin:0;
  }
  .portal-corner-stack .portal-settings-corner{
    width:40px;
    height:40px;
    border-radius:12px;
  }
  .portal-prof-ring.prof-ring{width:40px;height:40px}
  .portal-search{
    order:3;
    width:100%;
    max-width:100%;
    margin-top:8px;
  }
  .portal-apps-block{order:4;width:100%;max-width:100%}
  .portal-user{order:5;font-size:11px}
  .portal-apps-hint{font-size:10px;margin-top:6px}
  .portal-apps{
    display:grid;
    grid-template-columns:repeat(3, minmax(0, 1fr));
    gap:8px;
    width:100%;
    max-width:100%;
    margin:0 auto;
    justify-items:stretch;
  }
  .portal-app{
    width:auto;
    flex:none;
    height:auto;
    min-height:0;
    aspect-ratio:1;
    max-height:96px;
    padding:8px 4px;
    gap:5px;
    border-radius:12px;
    align-items:center;
    justify-content:center;
  }
  .portal-app:hover{
    transform:none;
    box-shadow:none;
  }
  .portal-app-desc{display:none}
  .portal-app-name{
    font-size:13px;
    font-weight:700;
    line-height:1.15;
    letter-spacing:.01em;
  }
  .portal-app-icon svg{width:28px;height:28px}
  .badge-dev{top:4px;right:4px;font-size:8px;padding:1px 6px}
  .portal-apps--reorderable .portal-app--placeholder .portal-ph-plus{font-size:20px}
  .portal-apps--reorderable .portal-app--placeholder .portal-ph-label{font-size:9px}
}
@media (min-width:520px) and (max-width:900px){
  .portal-apps{
    grid-template-columns:repeat(4, minmax(0, 1fr));
    max-width:min(100%, 560px);
    gap:10px;
  }
  .portal-app{max-height:88px}
}

/* Portail — mobile paysage : header logo + search + corner 3×2, tuiles compactes, footer desktop */
@media (max-width:900px) and (orientation:landscape){
  .portal-page{
    --portal-land-corner:34px;
    --portal-land-corner-gap:4px;
    --portal-land-header-h:calc(var(--portal-land-corner) * 2 + var(--portal-land-corner-gap));
    --portal-land-tile-w:134px;
    --portal-land-tile-h:118px;
    --portal-land-gap:8px;
    display:grid;
    grid-template-columns:auto minmax(0,1fr) auto;
    grid-template-rows:auto minmax(0,1fr) auto;
    gap:6px 10px;
    padding:max(4px,env(safe-area-inset-top,0px)) max(10px,env(safe-area-inset-right,0px)) max(6px,env(safe-area-inset-bottom,0px)) max(10px,env(safe-area-inset-left,0px));
    min-height:100dvh;
    max-height:100dvh;
    height:100dvh;
    overflow:hidden;
    align-items:stretch;
    justify-content:stretch;
    background:var(--bg);
  }
  .portal-logo{
    grid-row:1;
    grid-column:1;
    align-self:center;
    justify-self:start;
    order:unset;
    margin:0;
    text-align:left;
    padding:0 4px 0 2px;
    height:auto;
    display:flex;
    align-items:center;
  }
  .portal-logo .brand{
    font-size:32px;
    font-weight:800;
    letter-spacing:-1.2px;
    line-height:1;
    color:var(--text);
  }
  .portal-logo .brand span{color:var(--accent)}
  .portal-logo .tagline{display:none}
  .portal-search{
    display:flex!important;
    grid-row:1;
    grid-column:2;
    order:unset;
    align-self:center;
    justify-self:center;
    width:100%;
    max-width:min(88%,520px);
    margin:0 auto;
    min-width:0;
    height:auto;
    flex-direction:column;
    justify-content:center;
  }
  .portal-search form{width:100%;align-items:center}
  .portal-search-hint{display:none}
  .portal-search-input-wrap{width:100%}
  .portal-search-input-wrap input{
    width:100%;
    min-height:unset;
    max-height:unset;
    padding:10px 12px;
    padding-left:38px;
    font-size:13px;
    border-radius:12px;
    border-width:1.5px;
    background:var(--card);
    border-color:var(--border);
    color:var(--text);
    box-sizing:border-box;
  }
  .portal-search-input-wrap input:focus{
    border-color:var(--accent);
    box-shadow:0 0 0 4px var(--accent-bg);
  }
  .portal-search-glogo{
    left:11px;
    width:18px;
    height:18px;
  }
  .portal-search-glogo svg{width:18px;height:18px}
  .portal-corner-stack{
    grid-row:1;
    grid-column:3;
    order:unset;
    align-self:center;
    justify-self:end;
    position:static;
    display:grid;
    grid-template-columns:repeat(3,var(--portal-land-corner));
    grid-template-rows:repeat(2,var(--portal-land-corner));
    gap:var(--portal-land-corner-gap);
    width:calc(var(--portal-land-corner) * 3 + var(--portal-land-corner-gap) * 2);
    height:var(--portal-land-header-h);
    margin:0;
  }
  .portal-corner-stack .portal-settings-corner{
    width:100%;
    height:100%;
    min-width:0;
    min-height:0;
    border-radius:8px;
    padding:0;
    background:var(--card);
    border:1px solid var(--border);
    color:var(--text2);
  }
  .portal-corner-stack .portal-settings-corner:hover{
    border-color:var(--accent);
    background:var(--accent-bg);
    color:var(--accent);
  }
  .portal-corner-stack .portal-settings-corner svg{width:16px;height:16px}
  .portal-prof-ring.prof-ring{width:22px;height:22px;top:-2px;left:-2px}
  .portal-prof-ring.prof-ring svg{width:22px;height:22px}
  .portal-corner-badge{top:2px;left:2px;min-width:14px;height:14px;font-size:8px}
  .portal-humeur-badge{bottom:-2px;left:-2px;font-size:13px}
  .portal-apps-block{
    grid-row:2;
    grid-column:1 / -1;
    order:unset;
    min-height:0;
    height:100%;
    width:100%;
    max-width:none;
    margin:0;
    padding:4px 0;
    overflow:hidden;
    display:flex;
    align-items:center;
    justify-content:center;
    box-sizing:border-box;
  }
  .portal-apps-hint{display:none}
  .portal-apps{
    display:grid;
    grid-template-rows:repeat(2,var(--portal-land-tile-h));
    grid-auto-flow:column;
    grid-auto-columns:var(--portal-land-tile-w);
    gap:var(--portal-land-gap);
    width:max-content;
    max-width:100%;
    height:auto;
    max-height:100%;
    margin:0 auto;
    padding:0 4px;
    overflow-x:auto;
    overflow-y:hidden;
    -webkit-overflow-scrolling:touch;
    scrollbar-width:thin;
    scrollbar-color:var(--border) transparent;
    box-sizing:border-box;
    align-content:center;
  }
  .portal-apps::-webkit-scrollbar{height:4px}
  .portal-apps::-webkit-scrollbar-thumb{background:var(--border);border-radius:2px}
  .portal-app{
    width:var(--portal-land-tile-w);
    height:var(--portal-land-tile-h);
    min-width:56px;
    min-height:56px;
    max-width:var(--portal-land-tile-w);
    max-height:var(--portal-land-tile-h);
    flex:none;
    aspect-ratio:unset;
    padding:10px 8px;
    gap:6px;
    border-radius:14px;
    background-color:var(--card);
    border:1px solid var(--border);
    box-sizing:border-box;
    justify-content:center;
  }
  .portal-app:hover{
    transform:none;
    border-color:var(--accent);
    background-color:var(--card);
    box-shadow:none;
  }
  .portal-app-name{
    font-size:12px;
    font-weight:800;
    line-height:1.15;
    color:var(--text);
    max-width:100%;
    overflow:hidden;
    text-overflow:ellipsis;
    white-space:nowrap;
  }
  .portal-app-desc{
    display:-webkit-box;
    -webkit-box-orient:vertical;
    -webkit-line-clamp:2;
    overflow:hidden;
    font-size:10px;
    color:var(--muted);
    text-align:center;
    line-height:1.25;
    max-width:100%;
    flex:0 1 auto;
    margin:0;
    white-space:normal;
  }
  .portal-app-icon svg{width:22px;height:22px;color:var(--text2)}
  .portal-app:hover .portal-app-icon svg{color:var(--accent)}
  .portal-apps--reorderable .portal-app--placeholder{
    width:var(--portal-land-tile-w);
    height:var(--portal-land-tile-h);
    min-width:56px;
    min-height:56px;
    border:2px dashed var(--border);
    background:transparent;
    box-shadow:none;
  }
  .portal-apps--reorderable .portal-app--placeholder:hover{
    border-color:var(--accent);
    background:var(--accent-bg);
  }
  .portal-apps--reorderable .portal-app--placeholder .portal-ph-plus{font-size:22px;color:var(--muted)}
  .portal-apps--reorderable .portal-app--placeholder .portal-ph-label{font-size:10px;color:var(--muted)}
  /* Footer identique au desktop */
  .portal-user{
    grid-row:3;
    grid-column:1 / -1;
    order:unset;
    font-size:12px;
    color:var(--muted);
    display:flex;
    align-items:center;
    gap:8px;
    justify-content:center;
    flex-wrap:wrap;
    height:auto;
    min-height:unset;
    max-height:none;
    margin:0;
    padding:6px 8px 2px;
    border-top:none;
    background:transparent;
    flex-shrink:0;
    overflow:visible;
    box-sizing:border-box;
  }
  .portal-user>span:first-of-type{
    display:inline-flex;
    align-items:center;
    gap:8px;
    max-width:40vw;
    overflow:hidden;
    text-overflow:ellipsis;
    white-space:nowrap;
  }
  .portal-logout{
    background:none;
    border:none;
    border-radius:6px;
    padding:4px 6px;
    font-size:12px;
    font-weight:inherit;
    min-height:unset;
    text-decoration:underline;
    color:var(--muted);
    box-sizing:border-box;
  }
  .portal-logout:hover{
    color:var(--accent);
    background:var(--accent-bg);
    text-shadow:0 0 12px var(--accent-bg);
    border:none;
  }
  .portal-logout:last-of-type:hover{
    color:var(--danger);
    background:var(--accent-bg);
    text-shadow:0 0 12px var(--accent-bg);
  }
  body.light .portal-logout:hover{text-shadow:0 0 12px var(--accent-bg)}
  .portal-logout .theme-label{display:inline}
  .portal-logout .theme-ico,
  .portal-logout svg{width:16px;height:16px;flex-shrink:0}
}
/* ── MyTraduction (DeepL) — bouton corner + modal ─────────────────── */
.portal-deepl-corner{position:relative}
.portal-deepl-corner:hover{border-color:var(--accent);background:var(--accent-bg);color:var(--accent)}
body.light .portal-deepl-corner:hover{border-color:var(--accent);background:var(--accent-bg);color:var(--accent)}
.portal-deepl-corner svg{color:var(--muted)}
.portal-deepl-corner:hover svg{color:var(--accent)}
body.light .portal-deepl-corner svg{color:var(--muted)}
.portal-deepl-corner:hover svg{color:var(--accent)}
.mytraduction-overlay{
  position:fixed;inset:0;background:rgba(10,14,23,.72);z-index:9998;
  display:flex;align-items:center;justify-content:center;padding:24px;
  animation:mytFadeIn .18s ease
}
body.light .mytraduction-overlay{background:rgba(15,23,42,.55)}
@keyframes mytFadeIn{from{opacity:0}to{opacity:1}}
.mytraduction-modal{
  background:var(--card);border:1px solid var(--border);border-radius:14px;
  width:100%;max-width:960px;max-height:90vh;display:flex;flex-direction:column;
  box-shadow:0 30px 80px rgba(0,0,0,.55);
  animation:mytSlideUp .22s ease
}
body.light .mytraduction-modal{box-shadow:0 20px 60px rgba(15,23,42,.20)}
@keyframes mytSlideUp{from{opacity:0;transform:translateY(20px)}to{opacity:1;transform:translateY(0)}}
.mytraduction-header{
  display:flex;align-items:center;justify-content:space-between;
  padding:18px 22px;border-bottom:1px solid var(--border)
}
.mytraduction-title{display:flex;align-items:center;gap:12px}
.mytraduction-title-brand{font-size:17px;font-weight:700;color:var(--text)}
.mytraduction-title-tag{
  font-size:11px;font-weight:600;color:#0f2b46;background:rgba(15,43,70,.10);
  padding:3px 8px;border-radius:6px;letter-spacing:.5px
}
body.light .mytraduction-title-tag{background:rgba(15,43,70,.08)}
.mytraduction-close{
  background:transparent;border:0;color:var(--muted);cursor:pointer;
  padding:6px;border-radius:8px;transition:all .15s
}
.mytraduction-close:hover{background:var(--bg);color:var(--text)}
.mytraduction-lang-row{
  display:grid;grid-template-columns:1fr auto 1fr;gap:12px;align-items:center;
  padding:14px 22px;border-bottom:1px solid var(--border)
}
.mytraduction-lang-picker{
  display:flex;align-items:center;gap:8px
}
.mytraduction-lang-picker select{
  flex:1;background:var(--bg);border:1px solid var(--border);border-radius:8px;
  padding:9px 12px;color:var(--text);font-size:13px;cursor:pointer
}
.mytraduction-lang-picker select:focus{
  outline:none;border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)
}
.mytraduction-swap-btn{
  background:var(--bg);border:1px solid var(--border);border-radius:10px;
  width:38px;height:38px;display:flex;align-items:center;justify-content:center;
  cursor:pointer;color:var(--text2);transition:all .15s
}
.mytraduction-swap-btn:hover{border-color:var(--accent);color:var(--accent);transform:rotate(180deg)}
.mytraduction-body{
  display:grid;grid-template-columns:1fr 1fr;gap:16px;padding:18px 22px;
  overflow-y:auto;flex:1;min-height:280px
}
.mytraduction-pane{display:flex;flex-direction:column;gap:8px;min-width:0}
.mytraduction-pane-label{
  font-size:11px;font-weight:600;color:var(--muted);
  text-transform:uppercase;letter-spacing:.5px
}
.mytraduction-pane-actions{display:flex;align-items:center;gap:6px;margin-left:auto}
.mytraduction-pane-header{display:flex;align-items:center;gap:8px}
.mytraduction-icon-btn{
  background:transparent;border:0;color:var(--muted);cursor:pointer;
  padding:4px 6px;border-radius:6px;font-size:11px;
  display:inline-flex;align-items:center;gap:4px;transition:all .15s
}
.mytraduction-icon-btn:hover{background:var(--bg);color:var(--text)}
.mytraduction-icon-btn:disabled{opacity:.4;cursor:not-allowed}
.mytraduction-textarea{
  width:100%;box-sizing:border-box;flex:1;min-height:220px;
  background:var(--bg);border:1px solid var(--border);border-radius:10px;
  padding:12px 14px;color:var(--text);font-size:14px;font-family:inherit;
  line-height:1.5;resize:vertical
}
.mytraduction-textarea:focus{
  outline:none;border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)
}
.mytraduction-textarea:read-only{background:var(--card)}
.mytraduction-footer{
  display:flex;align-items:center;justify-content:space-between;gap:16px;
  padding:14px 22px;border-top:1px solid var(--border);flex-wrap:wrap
}
.mytraduction-usage{
  font-size:11px;color:var(--muted);display:flex;align-items:center;gap:10px
}
.mytraduction-usage-cached{color:var(--success);font-weight:600}
.mytraduction-btn{
  background:var(--accent);color:var(--bg);border:0;border-radius:10px;
  padding:10px 22px;font-weight:700;font-size:13px;cursor:pointer;
  display:inline-flex;align-items:center;gap:8px;transition:filter .15s
}
.mytraduction-btn:hover{filter:brightness(1.05)}
.mytraduction-btn:disabled{opacity:.5;cursor:not-allowed;filter:none}
.mytraduction-btn.loading{pointer-events:none;opacity:.7}
@media(max-width:720px){
  .mytraduction-overlay{padding:0}
  .mytraduction-modal{max-height:100vh;border-radius:0;max-width:100%}
  .mytraduction-body{grid-template-columns:1fr;gap:12px}
  .mytraduction-lang-row{grid-template-columns:1fr;gap:8px}
  .mytraduction-swap-btn{margin:0 auto;transform:rotate(90deg)}
  .mytraduction-swap-btn:hover{transform:rotate(270deg)}
}

/* ══════════════════════════════════════════════════════════════════════
   Portail mobile — refonte du 03/09/2026
   ----------------------------------------------------------------------
   La mise en page mobile du portail fonctionnait deja. Ce qui lui manquait,
   c'est de DIRE quelque chose : quatorze tuiles identiques et deux badges.
   Ces blocs n'existent qu'en dessous de 900 px — sur le bureau, la barre
   d'icones du coin porte deja les memes compteurs.
   ══════════════════════════════════════════════════════════════════════ */

.portal-mcol,.portal-msearch,.portal-atelier,.portal-mobile-hello{display:none}

@media (max-width:900px){

  /* En-tete : l'avatar ouvre la feuille profil, le bonjour donne la date. */
  .portal-mobile-header{align-items:center;gap:11px}
  .portal-mobile-hello{display:block;flex:1;min-width:0}
  .portal-mobile-hello b{
    display:block;font-size:18px;font-weight:800;letter-spacing:-.4px;line-height:1.15;
    color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
  }
  .portal-mobile-hello span{
    display:block;font-size:11.5px;color:var(--muted);margin-top:1px;
    white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
  }

  /* Colonne contexte : recherche + a traiter. Un seul conteneur pour que le
     paysage puisse la poser dans une cellule de grille. */
  .portal-mcol{display:flex;flex-direction:column;gap:12px;order:3;width:100%}

  /* Faux champ de recherche : ouvre la palette de commandes, pas le clavier.
     Chercher un n° de BL est cent fois plus frequent au telephone que
     chercher sur le web — Google passe en repli, dans la pastille de droite. */
  .portal-msearch{
    display:flex;align-items:center;gap:9px;width:100%;
    height:46px;padding:0 10px 0 13px;
    border:1px solid var(--border);border-radius:10px;background:var(--card);
    color:var(--muted);font:inherit;font-size:13.5px;text-align:left;cursor:pointer;
  }
  .portal-msearch:hover{border-color:var(--accent)}
  .portal-msearch svg{flex:0 0 auto}
  .portal-msearch-label{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .portal-msearch-google{
    flex:0 0 auto;display:inline-flex;align-items:center;gap:5px;
    height:30px;padding:0 9px;border-radius:8px;
    border:1px solid var(--border);background:var(--bg);
    font-weight:600;font-size:11px;line-height:1;font-family:inherit;color:var(--text2);cursor:pointer;
  }
  .portal-msearch-google:hover{border-color:var(--accent);color:var(--accent)}
  .portal-msearch-google svg{width:14px;height:14px}

  /* A traiter : les compteurs deja servis un par un, rendus tapables. */
  .portal-atraiter{width:100%}
  .portal-apps-block--glisse .portal-apps--repliees{display:grid!important}
  /* Feuille d'une tuile (appui maintenu) : titre, epingle, raccourcis du module. */
  .portal-feuille-titre{padding:2px 22px 10px;font-size:15px;font-weight:800;color:var(--text);
    border-bottom:1px solid var(--border);margin-bottom:6px}
  .portal-feuille-corps{padding:4px 2px 0;border-top:1px solid var(--border);margin-top:6px}
  .portal-feuille-corps .portal-vol-item{min-height:48px}
  /* Rien à traiter : le bloc s'efface, les tuiles remontent. */
  .portal-bloc--ancien .msf-sect b::after{content:' · actualisation…';font-weight:500;
    text-transform:none;letter-spacing:0}
  .portal-bloc--ancien .portal-atraiter-body,.portal-bloc--ancien .portal-atelier-body{opacity:.72}
  .portal-atraiter--vide{display:none}

  /* Atelier maintenant : etat instantane des machines. */
  .portal-atelier{display:block;order:6;width:100%}
  .portal-atelier-body{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:2px 13px}
  .portal-mach{
    display:flex;align-items:center;gap:10px;
    min-height:46px;padding:7px 0;border-bottom:1px solid var(--border);
  }
  .portal-mach:last-child{border-bottom:0}
  .portal-mach-dot{width:9px;height:9px;flex:0 0 9px;border-radius:50%;background:var(--muted)}
  .portal-mach-dot--prod{background:var(--success)}
  .portal-mach-dot--planifie{background:var(--warn)}
  .portal-mach-nom{
    width:82px;flex:0 0 82px;font-size:12.5px;font-weight:700;letter-spacing:-.1px;color:var(--text);
    white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
  }
  .portal-mach-qui{
    flex:1;min-width:0;font-size:11.5px;color:var(--text2);
    white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
  }
  .portal-mach-qui em{font-style:normal;color:var(--muted)}
  .portal-mach-pct{
    flex:0 0 auto;font-size:11px;color:var(--muted);white-space:nowrap;
    font-family:ui-monospace,'Cascadia Code',monospace;font-variant-numeric:tabular-nums;
  }

  /* Badge de tuile : porte par toutes les tuiles qui ont un compteur, plus
     seulement MyQualite et Coffre RH. */
  .portal-app-badge{box-shadow:0 0 0 2px var(--card)}

  /* Un bloc sans donnee ne laisse pas un titre orphelin. */
  .portal-atelier--vide{display:none!important}

  /* Chevron et etoile restent au bureau : a 22 px sur une tuile de 96, on les
     touche en voulant ouvrir l'application. Au doigt, les raccourcis du module
     et l'epinglage passent par l'appui maintenu (portalTuileFeuille). */
  .portal-app .portal-app-chev,.portal-app .portal-app-star{display:none!important}
  /* Au doigt, :hover s'allume des qu'on pose le doigt, y compris pour faire
     defiler, et reste allume ensuite. La couleur ne vient plus que de la classe
     posee par attachPortalReorder quand l'appui est franc. */
  .portal-app{-webkit-tap-highlight-color:transparent}
  .portal-app:hover{border-color:var(--border)}
  .portal-app:hover .portal-app-icon{background:var(--accent-bg);color:var(--accent)}
  .portal-app.portal-app--appui{border-color:var(--accent)}
  .portal-app.portal-app--appui .portal-app-icon{background:var(--accent);color:#fff}
  .portal-app--disabled.portal-app--appui{border-color:var(--border)}
  .portal-apps-sec-btn{min-height:34px}

  /* Ligne machine : c'est un bouton, on annule le style natif. */
  .portal-mach{
    width:100%;background:none;border:0;border-bottom:1px solid var(--border);
    color:inherit;font:inherit;text-align:left;cursor:pointer;
  }
  .portal-mach:last-child{border-bottom:0}
  .portal-mach:active{background:var(--bg)}

  /* Les blocs mobiles s'alignent sur la largeur de la grille de tuiles,
     sinon le portail donne l'impression de deux mises en page superposees. */
  .portal-mcol,.portal-atelier{
    max-width:100%;margin-left:auto;margin-right:auto;
  }
}

@media (min-width:520px) and (max-width:900px){
  .portal-mcol,.portal-atelier{max-width:min(100%,560px)}
}
/* Telephone : les tableaux de bord sont un ecran a part, pas un bloc pose
   au-dessus des applications (bouton en haut a gauche, mysifa_accueil.js). */
@media (max-width:899px){
  body.mysifa-accueil-on:not(.mysifa-accueil-repliee) #root:has(.portal-page){display:none}
}

/* Portrait : l'ordre de lecture est bonjour → chercher → ce qui m'attend →
   mes apps → l'atelier. */
@media (max-width:900px) and (orientation:portrait){
  .portal-page{gap:14px}
  .portal-mobile-header{margin-bottom:2px}
}

/* ── Paysage : deux colonnes. Le defilement horizontal des tuiles disparait,
      les quatorze applications tiennent a l'ecran. Ce bloc vient APRES le
      bloc paysage historique : a specificite egale, c'est lui qui gagne. ── */
@media (max-width:900px) and (orientation:landscape){
  .portal-page{
    display:grid;
    grid-template-columns:auto minmax(0,1fr);
    grid-template-rows:auto minmax(0,1fr);
    gap:8px 14px;
    align-content:stretch;
    height:100dvh;
    min-height:0;
    overflow:hidden;
    padding:max(6px,env(safe-area-inset-top,0px)) max(12px,env(safe-area-inset-right,0px)) max(8px,env(safe-area-inset-bottom,0px)) max(12px,env(safe-area-inset-left,0px));
  }
  .portal-mobile-header{
    display:flex;grid-column:1;grid-row:1;
    max-width:34vw;margin:0;align-items:center;gap:10px;
  }
  .portal-mobile-hello b{font-size:15px}
  .portal-mobile-hello span{font-size:10.5px}
  /* En paysage, « A traiter » prenait la moitie de l'ecran pour trois lignes.
     Couche, l'accueil sert d'abord a ouvrir une application : on ne garde de
     la colonne mobile que la recherche, posee au centre de l'en-tete. */
  .portal-atraiter{display:none!important}
  .portal-mcol{
    grid-column:2;grid-row:1;
    min-height:0;overflow:visible;gap:0;padding:0;
    justify-content:center;
    width:100%;max-width:min(100%,430px);margin:0 auto;
  }
  .portal-msearch{height:38px;font-size:12.5px;border-radius:10px;padding:0 8px 0 11px}
  .portal-msearch-google{height:26px;font-size:10.5px;padding:0 8px}
  /* Les memes acces sont dans la feuille de l'avatar, comme en portrait : a huit
     icones, cette barre debordait sur les tuiles. */
  .portal-corner-stack{display:none!important}
  /* Le bloc paysage historique laissait ce conteneur en display:flex centre.
     Les deux en-tetes de section et les deux grilles de tuiles devenaient des
     items d'une meme ligne : ecrases, superposes, illisibles. Ici il empile. */
  .portal-apps-block{
    grid-column:1 / -1;grid-row:2;
    display:block;
    min-height:0;height:100%;
    overflow-x:hidden;overflow-y:auto;
    width:100%;max-width:100%;margin:0;padding:0 0 4px;
    align-items:stretch;justify-content:flex-start;
  }
  .portal-apps-sec{width:100%;margin:0 0 5px;padding:0 2px}
  .portal-apps-sec h3{font-size:9px;white-space:nowrap}
  .portal-apps-sec-btn{
    font-size:10px;padding:3px 8px;min-height:28px;
    white-space:nowrap;flex:0 0 auto;
  }
  .portal-apps--favoris{margin-bottom:8px}
  .portal-apps{
    display:grid;grid-auto-flow:row;
    grid-template-columns:repeat(auto-fill,minmax(104px,1fr));
    grid-template-rows:none;
    gap:8px;width:100%;max-width:100%;overflow:visible;
    justify-content:stretch;
  }
  .portal-app{
    width:auto;height:auto;min-width:0;max-width:none;
    min-height:0;max-height:none;flex:none;aspect-ratio:auto;
    padding:7px 4px 6px;gap:4px;border-radius:12px;
  }
  .portal-app-icon{width:30px;height:30px;border-radius:9px}
  .portal-app-icon svg{width:17px;height:17px}
  .portal-app-name{font-size:10.5px}
  .portal-app-desc{display:none}
  .portal-logo,.portal-search,.portal-user,.portal-apps-hint,
  .portal-atelier{display:none!important}
}

/* Téléphone, colonne repliée : les boutons des tableaux de bord (déplier,
   guide) s'affichent à droite du « Bonjour » (portalTdbBoutons). Les vrais boutons
   restent dans #mysifa-accueil, hors de l'écran : static/mysifa_accueil.js
   n'est pas modifié, et leur comportement non plus. */
@media (max-width:899px){
  .portal-tdb-btns{display:flex;align-items:center;gap:6px;flex:none;margin-left:auto}
  .portal-tdb-btns .mac-btn,.portal-tdb-btns button{height:34px;min-width:34px}
  body.portal-tdb-deplaces #mysifa-accueil.repliee .mac-tete > .mac-repli,
  body.portal-tdb-deplaces #mysifa-accueil.repliee .mac-tete > .mac-guide,
  body.portal-tdb-deplaces #mysifa-accueil.repliee .mac-tete > .mac-perso{
    position:absolute!important;left:-10000px!important;top:auto!important}
  body.portal-tdb-deplaces #mysifa-accueil .mac-tete{flex-wrap:nowrap}
}

"""

PORTAL_MAIN_JS = r"""
function portalProfileRingEl(pct){
  const wrap=document.createElement('span');
  wrap.innerHTML=profileRingHtml(pct);
  const ring=wrap.firstElementChild;
  if(ring)ring.classList.add('portal-prof-ring');
  return ring;
}

// ── MyTraduction (DeepL) — modal accessible depuis le portail ────
window._myTraductionState = window._myTraductionState || {
  langs: null, loading: false, keyHandler: null
};

async function _mytLoadLangs(){
  if(window._myTraductionState.langs) return window._myTraductionState.langs;
  try{
    const r = await fetch('/api/translate/langs', {credentials:'include'});
    if(!r.ok) throw new Error('Chargement langues impossible');
    const d = await r.json();
    window._myTraductionState.langs = d.langs || [];
    return window._myTraductionState.langs;
  }catch(e){
    window._myTraductionState.langs = [
      {code:'FR',label:'Français'},{code:'EN',label:'Anglais'},
      {code:'DE',label:'Allemand'},{code:'ES',label:'Espagnol'},
      {code:'IT',label:'Italien'},{code:'NL',label:'Néerlandais'}
    ];
    return window._myTraductionState.langs;
  }
}

async function _mytFetchUsage(){
  try{
    const r = await fetch('/api/translate/usage', {credentials:'include'});
    if(!r.ok) return null;
    return await r.json();
  }catch(e){ return null; }
}

function _mytFormatUsage(u){
  if(!u) return '';
  const parts = [];
  if(u.deepl_limit && u.deepl_used != null){
    const pct = Math.round((u.deepl_used / u.deepl_limit) * 100);
    parts.push(`Quota DeepL : ${u.deepl_used.toLocaleString('fr-FR')} / ${u.deepl_limit.toLocaleString('fr-FR')} car. (${pct}%)`);
  }
  if(u.cache_hits > 0){
    parts.push(`<span class="mytraduction-usage-cached">${u.cache_hits} depuis cache ce mois</span>`);
  }
  return parts.join(' · ');
}

async function openMyTraduction(){
  if(document.querySelector('.mytraduction-overlay')) return;
  const langs = await _mytLoadLangs();

  const langOptions = (selected) => langs.map(l =>
    `<option value="${l.code}"${l.code===selected?' selected':''}>${l.label} (${l.code})</option>`
  ).join('');

  const saved = (function(){
    try{ return JSON.parse(localStorage.getItem('mytraduction_prefs')||'{}'); }catch(e){ return {}; }
  })();
  const defaultSource = saved.source || 'auto';
  const defaultTarget = saved.target || 'EN';

  const overlay = document.createElement('div');
  overlay.className = 'mytraduction-overlay';
  overlay.innerHTML = `
    <div class="mytraduction-modal" role="dialog" aria-modal="true" aria-label="MyTraduction — DeepL">
      <div class="mytraduction-header">
        <div class="mytraduction-title">
          <span class="mytraduction-title-brand">MyTraduction</span>
          <span class="mytraduction-title-tag">powered by DeepL</span>
        </div>
        <button type="button" class="mytraduction-close" aria-label="Fermer" title="Fermer (Échap)">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>
        </button>
      </div>
      <div class="mytraduction-lang-row">
        <div class="mytraduction-lang-picker">
          <select id="myt-source" aria-label="Langue source">
            <option value="auto"${defaultSource==='auto'?' selected':''}>Détection auto</option>
            ${langOptions(defaultSource)}
          </select>
        </div>
        <button type="button" class="mytraduction-swap-btn" id="myt-swap" title="Inverser les langues">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="17 1 21 5 17 9"></polyline><path d="M3 11V9a4 4 0 0 1 4-4h14"></path><polyline points="7 23 3 19 7 15"></polyline><path d="M21 13v2a4 4 0 0 1-4 4H3"></path></svg>
        </button>
        <div class="mytraduction-lang-picker">
          <select id="myt-target" aria-label="Langue cible">
            ${langOptions(defaultTarget)}
          </select>
        </div>
      </div>
      <div class="mytraduction-body">
        <div class="mytraduction-pane">
          <div class="mytraduction-pane-header">
            <span class="mytraduction-pane-label">Texte source</span>
            <div class="mytraduction-pane-actions">
              <button type="button" class="mytraduction-icon-btn" id="myt-paste" title="Coller depuis le presse-papier">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"></path><rect x="8" y="2" width="8" height="4" rx="1" ry="1"></rect></svg>
                Coller
              </button>
              <button type="button" class="mytraduction-icon-btn" id="myt-clear" title="Effacer">
                Effacer
              </button>
            </div>
          </div>
          <textarea id="myt-input" class="mytraduction-textarea" placeholder="Collez ou écrivez votre texte ici…"></textarea>
        </div>
        <div class="mytraduction-pane">
          <div class="mytraduction-pane-header">
            <span class="mytraduction-pane-label">Traduction</span>
            <div class="mytraduction-pane-actions">
              <button type="button" class="mytraduction-icon-btn" id="myt-copy" title="Copier la traduction" disabled>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
                Copier
              </button>
            </div>
          </div>
          <textarea id="myt-output" class="mytraduction-textarea" readonly placeholder="La traduction apparaîtra ici…"></textarea>
        </div>
      </div>
      <div class="mytraduction-footer">
        <div class="mytraduction-usage" id="myt-usage">Chargement usage…</div>
        <button type="button" class="mytraduction-btn" id="myt-translate">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 8l6 6"></path><path d="M4 14l6-6 2-3"></path><path d="M2 5h12"></path><path d="M7 2h1"></path><path d="M22 22l-5-10-5 10"></path><path d="M14 18h6"></path></svg>
          Traduire
        </button>
      </div>
    </div>
  `;
  document.body.appendChild(overlay);

  const $ = (id) => document.getElementById(id);
  const input = $('myt-input');
  const output = $('myt-output');
  const btnTranslate = $('myt-translate');
  const btnCopy = $('myt-copy');
  const btnClose = overlay.querySelector('.mytraduction-close');
  const btnPaste = $('myt-paste');
  const btnClear = $('myt-clear');
  const btnSwap = $('myt-swap');
  const selSource = $('myt-source');
  const selTarget = $('myt-target');
  const usageEl = $('myt-usage');

  setTimeout(() => input.focus(), 50);

  _mytFetchUsage().then(u => {
    usageEl.innerHTML = _mytFormatUsage(u) || 'Prêt à traduire.';
  });

  const closeModal = () => {
    overlay.remove();
    if(window._myTraductionState.keyHandler){
      document.removeEventListener('keydown', window._myTraductionState.keyHandler);
      window._myTraductionState.keyHandler = null;
    }
  };

  window._myTraductionState.keyHandler = (e) => {
    if(e.key === 'Escape'){ closeModal(); }
    else if((e.ctrlKey||e.metaKey) && e.key === 'Enter'){
      e.preventDefault(); btnTranslate.click();
    }
  };
  document.addEventListener('keydown', window._myTraductionState.keyHandler);

  overlay.addEventListener('click', (e) => {
    if(e.target === overlay) closeModal();
  });
  btnClose.addEventListener('click', closeModal);

  btnClear.addEventListener('click', () => {
    input.value = ''; output.value = ''; btnCopy.disabled = true; input.focus();
  });

  btnPaste.addEventListener('click', async () => {
    try{
      const txt = await navigator.clipboard.readText();
      input.value = txt; input.focus();
    }catch(e){
      if(typeof showToast==='function') showToast('Presse-papier inaccessible.','info');
    }
  });

  btnSwap.addEventListener('click', () => {
    const s = selSource.value;
    const t = selTarget.value;
    if(s === 'auto'){
      if(typeof showToast==='function') showToast('Détection auto activée — sélectionnez une langue source pour inverser.','info');
      return;
    }
    selSource.value = t;
    selTarget.value = s;
    if(output.value){
      input.value = output.value;
      output.value = '';
      btnCopy.disabled = true;
    }
  });

  btnCopy.addEventListener('click', async () => {
    if(!output.value) return;
    try{
      await navigator.clipboard.writeText(output.value);
      if(typeof showToast==='function') showToast('Traduction copiée.','success');
    }catch(e){
      if(typeof showToast==='function') showToast('Copie impossible.','danger');
    }
  });

  const persistPrefs = () => {
    try{
      localStorage.setItem('mytraduction_prefs', JSON.stringify({
        source: selSource.value, target: selTarget.value
      }));
    }catch(e){}
  };

  btnTranslate.addEventListener('click', async () => {
    const text = (input.value||'').trim();
    if(!text){
      if(typeof showToast==='function') showToast('Saisissez un texte à traduire.','info');
      input.focus(); return;
    }
    if(selSource.value === selTarget.value){
      if(typeof showToast==='function') showToast('Langue source et cible identiques.','info');
      return;
    }
    persistPrefs();
    btnTranslate.classList.add('loading');
    btnTranslate.disabled = true;
    output.value = 'Traduction en cours…';
    btnCopy.disabled = true;
    try{
      const body = {
        text,
        target_lang: selTarget.value,
        source_lang: selSource.value === 'auto' ? null : selSource.value,
        formality: 'default'
      };
      const r = await fetch('/api/translate', {
        method:'POST',
        credentials:'include',
        headers:{'Content-Type':'application/json'},
        body: JSON.stringify(body)
      });
      const data = await r.json();
      if(!r.ok){
        output.value = '';
        const msg = (data && data.detail) || 'Erreur de traduction.';
        if(typeof showToast==='function') showToast(msg,'danger');
        return;
      }
      output.value = data.translated || '';
      btnCopy.disabled = !output.value;
      if(data.cached){
        if(typeof showToast==='function') showToast('Traduction chargée depuis le cache.','info');
      }
      _mytFetchUsage().then(u => {
        usageEl.innerHTML = _mytFormatUsage(u) || 'Prêt à traduire.';
      });
    }catch(e){
      output.value = '';
      if(typeof showToast==='function') showToast('Réseau indisponible.','danger');
    }finally{
      btnTranslate.classList.remove('loading');
      btnTranslate.disabled = false;
    }
  });
}



function portalOrderTileSpecs(specs, order){
  const byId=new Map(specs.map(s=>[s.id,s]));
  const out=[];
  const seen=new Set();
  if(Array.isArray(order)){
    order.forEach(id=>{
      const sp=byId.get(id);
      if(sp&&!seen.has(id)){out.push(sp);seen.add(id);}
    });
  }
  specs.forEach(sp=>{
    if(!seen.has(sp.id)){out.push(sp);seen.add(sp.id);}
  });
  return out;
}
function portalGetDragInsertBefore(container,x,y){
  const elems=[...container.querySelectorAll('.portal-app')].filter(ch=>
    ch.style.display!=='none' && !ch.classList.contains('portal-app--placeholder')
  );
  if(!elems.length)return null;
  // Regrouper par ligne (flex-wrap) selon la coordonnée top, puis choisir la ligne
  // la plus proche du curseur en Y. Cela évite les cas "bords extérieurs" où un
  // test de tolérance peut rater la bonne ligne.
  const rowTol=10;
  const rows=[];
  elems.forEach(el=>{
    const b=el.getBoundingClientRect();
    if(!b||!b.width||!b.height)return;
    const top=b.top;
    const r=rows.find(g=>Math.abs(g.top-top)<=rowTol);
    if(r)r.items.push({el,b});
    else rows.push({top,items:[{el,b}]});
  });
  if(!rows.length)return null;
  rows.forEach(r=>{
    r.items.sort((a,b)=>a.b.left-b.b.left);
    r.centerY=r.items.reduce((acc,it)=>acc+(it.b.top+it.b.height/2),0)/r.items.length;
  });
  rows.sort((a,b)=>a.centerY-b.centerY);
  let bestRow=rows[0], bestDy=Math.abs(y-rows[0].centerY);
  for(const r of rows){
    const dy=Math.abs(y-r.centerY);
    if(dy<bestDy){bestDy=dy;bestRow=r;}
  }
  const rowItems=bestRow.items;
  const first=rowItems[0], last=rowItems[rowItems.length-1];
  const firstMid=first.b.left+first.b.width/2;
  const lastMid=last.b.left+last.b.width/2;
  // Extrémité gauche
  if(x<firstMid)return first.el;
  // Extrémité droite: insérer "après la dernière tuile de la ligne"
  if(x>lastMid){
    let maxIdx=-1;
    for(const it of rowItems){
      const idx=elems.indexOf(it.el);
      if(idx>maxIdx)maxIdx=idx;
    }
    return (maxIdx>=0 && maxIdx+1<elems.length) ? elems[maxIdx+1] : null;
  }
  // Milieu de ligne: première tuile dont le milieu est à droite du curseur
  for(const it of rowItems){
    const mid=it.b.left+it.b.width/2;
    if(x<mid)return it.el;
  }
  // Fallback: après la ligne
  let maxIdx=-1;
  for(const it of rowItems){
    const idx=elems.indexOf(it.el);
    if(idx>maxIdx)maxIdx=idx;
  }
  return (maxIdx>=0 && maxIdx+1<elems.length) ? elems[maxIdx+1] : null;
}
async function savePortalAppsOrder(ids){
  try{
    // Pas de message : la tuile à sa nouvelle place suffit, et un message redessine
    // le portail à son apparition et à sa disparition, sous un doigt qui glisse déjà
    // la tuile suivante.
    await api('/api/auth/me',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({portal_apps_order:ids})});
    S.user={...S.user,portal_apps_order:ids};
  }catch(e){toast(e.message||'Enregistrement impossible','danger');}
}
// Appui maintenu puis lâché sur une tuile, au doigt : ce que la souris trouve au
// survol (étoile, raccourcis du module). Même feuille que le menu de l'avatar.
function portalTuileFeuille(tile){
  const sheet=document.getElementById('msf-sheet-root');
  const bd=document.getElementById('msf-sheet-backdrop');
  const id=tile.getAttribute('data-portal-id');
  if(!sheet||!bd||!id)return;
  const nomEl=tile.querySelector('.portal-app-name');
  const fav=(S.user&&Array.isArray(S.user.portal_apps_favoris))?S.user.portal_apps_favoris:[];
  const estFav=fav.indexOf(id)!==-1;
  const icoEtoile=document.createElement('span');
  icoEtoile.style.display='inline-flex';
  icoEtoile.innerHTML='<svg width="18" height="18" viewBox="0 0 24 24" fill="'+(estFav?'currentColor':'none')+
    '" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" aria-hidden="true">'+
    '<path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9Z"/></svg>';
  const btnFav=h('button',{
    type:'button',
    className:'msf-sheet-item',
    onClick:()=>{
      closeProfileSheet();
      savePortalAppsFavoris(estFav?fav.filter(x=>x!==id):fav.concat([id]));
    }
  },
    h('span',{className:'msf-sheet-item-ico'},icoEtoile),
    h('span',{className:'msf-sheet-item-label'},estFav?'Retirer des favoris':'Ajouter aux favoris')
  );
  sheet.innerHTML='';
  sheet.appendChild(h('div',{className:'msf-sheet-handle'}));
  sheet.appendChild(h('div',{className:'portal-feuille-titre'},nomEl?nomEl.textContent:''));
  sheet.appendChild(h('div',{className:'msf-sheet-list'},btnFav));
  portalChargerVolets().then(volets=>{
    const volet=(volets.tuiles||{})[id];
    if(!volet||!(volet.groupes||[]).length||!sheet.classList.contains('open'))return;
    const corps=h('div',{className:'portal-feuille-corps'});
    portalVoletRemplirCorps(corps,volet);
    sheet.appendChild(corps);
  });
  bd.classList.add('open');
  bd.setAttribute('aria-hidden','false');
  sheet.classList.add('open');
  // Le navigateur peut émettre un clic tardif au lâcher, sur le voile qui vient
  // d'apparaître : seul un appui commencé sur le voile referme.
  let appuiVoile=false;
  bd.onpointerdown=()=>{appuiVoile=true;};
  bd.onclick=()=>{if(appuiVoile)closeProfileSheet();};
}
// Glissement qui change les favoris : ordre et favoris partent ensemble, et
// l'écran suit sans attendre la réponse.
function savePortalDisposition(ids,favs){
  S.user={...S.user,portal_apps_order:ids,portal_apps_favoris:favs};
  render();
  ++_portalFavDernier;
  const envoi=_portalFavFile.then(()=>api('/api/auth/me',{method:'PUT',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({portal_apps_order:ids,portal_apps_favoris:favs})}));
  _portalFavFile=envoi.catch(()=>{});
  envoi.catch(e=>{toast(e.message||'Enregistrement impossible','danger');});
}
/* « À traiter » et « Atelier maintenant » : le portail se dessine plusieurs fois,
   et sur un téléphone ces deux blocs sont ce qu'on vient lire. Chaque dessin les
   remplit aussitôt avec les derniers chiffres connus, marqués comme anciens tant
   que la réponse n'est pas là, puis une seule requête les actualise. La première
   est lancée dès le <head> de la page (window.__portailAvance, html.py). */
const PORTAL_BLOC_FRAIS_MS=30000;
const PORTAL_BLOC_GARDE_MS=24*3600*1000;
const PORTAL_BLOC_URLS={'a-traiter':'/api/portail/a-traiter','atelier':'/api/portail/atelier'};
const _portalBlocs={};
function _portalBlocCle(cle){
  // Le rôle simulé par un superadmin ne voit pas les mêmes chiffres que le sien.
  return 'mysifa_portail_bloc_'+cle+'_'+(S.user&&S.user.id)+'_'+((S.user&&S.user.effective_role)||'');
}
function portalBlocsOublier(){
  Object.keys(_portalBlocs).forEach(k=>delete _portalBlocs[k]);
  try{
    Object.keys(localStorage).forEach(k=>{if(k.indexOf('mysifa_portail_bloc_')===0)localStorage.removeItem(k);});
  }catch(e){}
}
function portalBlocCharger(cle,dessiner){
  const stock=_portalBlocCle(cle);
  let b=_portalBlocs[stock];
  if(!b){
    b=_portalBlocs[stock]={d:null,frais:0,prom:null};
    try{
      const lu=JSON.parse(localStorage.getItem(stock)||'null');
      if(lu&&Date.now()-lu.t<PORTAL_BLOC_GARDE_MS)b.d=lu.d;
    }catch(e){}
  }
  const aJour=Date.now()-b.frais<PORTAL_BLOC_FRAIS_MS;
  if(b.d)dessiner(b.d,aJour);
  if(aJour)return;
  if(!b.prom){
    const avance=window.__portailAvance&&window.__portailAvance[cle];
    if(avance)window.__portailAvance[cle]=null;
    b.prom=(avance||fetch(PORTAL_BLOC_URLS[cle],{credentials:'include'}).then(r=>r.ok?r.json():null).catch(()=>null))
      .then(d=>{
        b.prom=null;
        if(d){
          b.d=d;b.frais=Date.now();
          try{localStorage.setItem(stock,JSON.stringify({t:b.frais,d}));}catch(e){}
        }
        return d;
      });
  }
  // Un dessin plus récent a pu remplacer celui-ci : il s'est abonné de son côté.
  b.prom.then(d=>{if(d)dessiner(d,true);});
}
function attachPortalReorder(appsWrap){
  if(appsWrap._portalDndBound)return;
  appsWrap._portalDndBound=true;
  const DRAG_THRESHOLD=6;
  // Au doigt, un appui qui glisse est un défilement : le déplacement ne s'arme
  // qu'après un appui maintenu sans bouger, comme sur l'écran d'accueil d'un
  // téléphone. Le navigateur garde la main sur le défilement jusque-là.
  const TOUCH_HOLD_MS=500;
  const TOUCH_SLOP=10;
  // Délai avant de colorer la tuile : un doigt qui part faire défiler a déjà
  // bougé, seul un appui franc l'atteint. Un appui bref colore au lâcher.
  const TOUCH_APPUI_MS=130;
  let dragState=null;

  function ensurePlaceholder(){
    let ph=document.querySelector('.portal-apps .portal-app--placeholder');
    if(ph)return ph;
    ph=document.createElement('div');
    ph.className='portal-app portal-app--placeholder';
    ph.setAttribute('aria-hidden','true');
    ph.innerHTML='<div class="portal-ph-plus">+</div><div class="portal-ph-label">Déplacer ici</div>';
    return ph;
  }

  function clearDocumentListeners(){
    document.removeEventListener('pointermove',onPointerMove,true);
    document.removeEventListener('pointerup',onPointerUp,true);
    document.removeEventListener('pointercancel',onPointerUp,true);
    document.removeEventListener('touchend',onTouchFin,true);
    document.removeEventListener('touchcancel',onTouchFin,true);
  }

  function armTouchHold(tile){
    const top0=tile.getBoundingClientRect().top;
    dragState.appuiTimer=setTimeout(()=>{tile.classList.add('portal-app--appui');},TOUCH_APPUI_MS);
    dragState.holdTimer=setTimeout(()=>{
      if(!dragState||dragState.tile!==tile||dragState.active)return;
      // Portail reconstruit pendant l'appui, ou page qui a défilé sous le doigt
      // sans que le navigateur l'ait signalé : ce n'est plus cette tuile qu'on tient.
      if(!tile.isConnected||Math.abs(tile.getBoundingClientRect().top-top0)>TOUCH_SLOP){abandonDrag();return;}
      activateDrag(tile,{clientX:dragState.startX,clientY:dragState.startY});
      if(navigator.vibrate){try{navigator.vibrate(12);}catch(err){}}
    },TOUCH_HOLD_MS);
  }

  function clearTouchPress(st){
    clearTimeout(st.holdTimer);
    clearTimeout(st.appuiTimer);
    st.tile.classList.remove('portal-app--appui');
  }

  function abandonDrag(){
    if(dragState)clearTouchPress(dragState);
    dragState=null;
    clearDocumentListeners();
  }

  function activateDrag(tile,e){
    const rect=tile.getBoundingClientRect();
    dragState.offX=e.clientX-rect.left;
    dragState.offY=e.clientY-rect.top;
    dragState.active=true;
    document.addEventListener('touchend',onTouchFin,true);
    document.addEventListener('touchcancel',onTouchFin,true);

    const ghost=tile.cloneNode(true);
    ghost.classList.add('portal-app--ghost');
    ghost.setAttribute('aria-hidden','true');
    ghost.style.cssText=[
      'position:fixed',
      'left:'+rect.left+'px',
      'top:'+rect.top+'px',
      'width:'+rect.width+'px',
      'height:'+rect.height+'px',
      'margin:0',
      'z-index:10000',
      'pointer-events:none',
      'cursor:grabbing',
      'opacity:.92',
      'transform:scale(1.02)',
      'box-shadow:0 12px 36px rgba(0,0,0,.35)',
    ].join(';');
    document.body.appendChild(ghost);
    dragState.ghost=ghost;
    dragState.rect=rect;
    // Au doigt, la tuile ne quitte sa place qu'au premier déplacement : un appui
    // maintenu puis lâché ne fait qu'ouvrir sa feuille, et Safari ne perd pas le
    // doigt posé sur un élément devenu invisible.
    if(!dragState.touch)libererPlace(tile,rect);
  }

  function libererPlace(tile,rect){
    const ph=ensurePlaceholder();
    ph.style.width=rect.width+'px';
    ph.style.minHeight=rect.height+'px';
    appsWrap.insertBefore(ph,tile);
    tile.style.display='none';
    dragState.placeholder=ph;
    const bloc=appsWrap.closest('.portal-apps-block');
    if(bloc)bloc.classList.add('portal-apps-block--glisse');
    lancerDefilement();
  }

  function movePlaceholder(clientX,clientY){
    const ph=dragState&&dragState.placeholder;
    if(!ph)return;
    // La rangée visée est la plus proche du doigt, verticalement.
    const bloc=appsWrap.closest('.portal-apps-block');
    let cible=appsWrap, ecart=Infinity;
    (bloc?bloc.querySelectorAll('.portal-apps--reorderable'):[appsWrap]).forEach(z=>{
      const r=z.getBoundingClientRect();
      if(!r.width||!r.height)return;
      const d=clientY<r.top?r.top-clientY:(clientY>r.bottom?clientY-r.bottom:0);
      if(d<ecart){ecart=d;cible=z;}
    });
    const after=portalGetDragInsertBefore(cible,clientX,clientY);
    if(after==null||after===ph)cible.appendChild(ph);
    else cible.insertBefore(ph,after);
  }

  // Le doigt près d'un bord fait défiler : l'autre rangée peut être hors de l'écran.
  function lancerDefilement(){
    const st=dragState;
    const bloc=appsWrap.closest('.portal-apps-block');
    const interne=bloc&&getComputedStyle(bloc).overflowY==='auto'&&bloc.scrollHeight>bloc.clientHeight;
    const pas=()=>{
      if(dragState!==st)return;
      const y=st.dernierY;
      if(y!=null){
        const haut=interne?bloc.getBoundingClientRect().top+40:96;
        const bas=interne?bloc.getBoundingClientRect().bottom-40:innerHeight-120;
        const v=y<haut?-Math.min(14,(haut-y)/4+3):(y>bas?Math.min(14,(y-bas)/4+3):0);
        if(v){
          if(interne)bloc.scrollTop+=v;else window.scrollBy(0,v);
          movePlaceholder(st.dernierX,y);
        }
      }
      requestAnimationFrame(pas);
    };
    requestAnimationFrame(pas);
  }

  function finishDrag(ev){
    if(!dragState)return;
    const {tile,active,ghost,placeholder:ph,touch,moved}=dragState;
    clearTouchPress(dragState);
    dragState=null;
    clearDocumentListeners();
    const blocGlisse=appsWrap.closest('.portal-apps-block');
    if(blocGlisse)blocGlisse.classList.remove('portal-apps-block--glisse');
    if(!active){
      // Appui bref : la tuile s'allume le temps que l'application s'ouvre.
      if(touch&&ev&&ev.type==='pointerup'){
        tile.classList.add('portal-app--appui');
        setTimeout(()=>{tile.classList.remove('portal-app--appui');},600);
      }
      return;
    }

    tile.style.display='';
    if(ph&&ph.parentNode){
      ph.parentNode.insertBefore(tile,ph);
      ph.parentNode.removeChild(ph);
    }
    if(ghost&&ghost.parentNode)ghost.parentNode.removeChild(ghost);
    // Doigt levé sans avoir bougé : le navigateur peut émettre un clic tardif.
    if(touch){
      _portalDragSuppressClick=true;
      setTimeout(()=>{_portalDragSuppressClick=false;},450);
      if(!moved){
        // Après le clic tardif, sinon il tomberait sur la feuille, sous le doigt.
        if(ev&&ev.type==='pointerup')setTimeout(()=>{portalTuileFeuille(tile);},80);
        return;
      }
    }

    // L'ordre enregistré est celui des DEUX rangées (favoris puis le reste) :
    // ne remonter que le conteneur qu'on vient de manipuler effacerait l'autre.
    const ids=portalOrdreComplet();
    const prev=(S.user&&S.user.portal_apps_order)?S.user.portal_apps_order:[];
    const same=prev.length===ids.length&&prev.every((v,i)=>v===ids[i]);
    const favAvant=(S.user&&Array.isArray(S.user.portal_apps_favoris))?S.user.portal_apps_favoris:[];
    const favs=[];
    document.querySelectorAll('.portal-apps--favoris .portal-app[data-portal-id]').forEach(n=>favs.push(n.getAttribute('data-portal-id')));
    const favChange=favs.length!==favAvant.length||favs.some(v=>favAvant.indexOf(v)===-1);
    if(favChange||!same){
      _portalDragSuppressClick=true;
      setTimeout(()=>{_portalDragSuppressClick=false;},450);
      if(favChange)savePortalDisposition(ids,favs);
      else savePortalAppsOrder(ids);
    }
  }

  function onPointerMove(e){
    if(!dragState||e.pointerId!==dragState.pointerId)return;
    const dx=e.clientX-dragState.startX;
    const dy=e.clientY-dragState.startY;
    if(!dragState.active){
      if(dragState.touch){
        if(Math.abs(dx)>TOUCH_SLOP||Math.abs(dy)>TOUCH_SLOP)abandonDrag();
        return;
      }
      if(Math.abs(dx)<DRAG_THRESHOLD&&Math.abs(dy)<DRAG_THRESHOLD)return;
      activateDrag(dragState.tile,e);
    }
    e.preventDefault();
    // Tuile attrapée au doigt : c'est touchmove qui la déplace.
    if(dragState.touch)return;
    deplacerFantome(e.clientX,e.clientY);
  }

  function deplacerFantome(x,y){
    dragState.dernierX=x;
    dragState.dernierY=y;
    const {ghost,offX,offY}=dragState;
    ghost.style.left=(x-offX)+'px';
    ghost.style.top=(y-offY)+'px';
    movePlaceholder(x,y);
  }

  // Safari peut annuler les événements pointeur sur un appui long (pointercancel)
  // alors que le doigt est toujours posé : une fois la tuile attrapée, seuls les
  // événements touch décident de la suite.
  function onTouchFin(){
    if(dragState&&dragState.active&&dragState.touch)finishDrag({type:'pointerup'});
  }

  function onPointerUp(e){
    if(!dragState||e.pointerId!==dragState.pointerId)return;
    if(dragState.active&&dragState.touch)return;
    finishDrag(e);
  }

  appsWrap.addEventListener('dragstart',e=>e.preventDefault());
  // Une fois la tuile attrapée, le doigt la déplace : la page ne défile plus.
  // À poser avant le début du geste, Safari ignore un écouteur ajouté en cours.
  appsWrap.addEventListener('touchmove',e=>{
    if(!dragState||!dragState.active||!dragState.touch)return;
    if(e.cancelable)e.preventDefault();
    const t=e.touches[0];
    if(!t)return;
    if(!dragState.moved){
      if(Math.abs(t.clientX-dragState.startX)<=TOUCH_SLOP&&Math.abs(t.clientY-dragState.startY)<=TOUCH_SLOP)return;
      dragState.moved=true;
      libererPlace(dragState.tile,dragState.rect);
    }
    deplacerFantome(t.clientX,t.clientY);
  },{passive:false});
  appsWrap.addEventListener('contextmenu',e=>{
    if(dragState&&dragState.touch)e.preventDefault();
  });

  appsWrap.addEventListener('pointerdown',e=>{
    if(e.button!==0)return;
    if(e.target.closest('.portal-vol-pop,.portal-app-chev,.portal-app-star'))return;
    const tile=e.target.closest('.portal-app');
    if(!tile||!appsWrap.contains(tile))return;
    if(tile.classList.contains('portal-app--busy'))return;
    if(tile.getAttribute('draggable')==='false')return;
    dragState={
      tile,
      startX:e.clientX,
      startY:e.clientY,
      active:false,
      pointerId:e.pointerId,
      touch:e.pointerType!=='mouse',
    };
    document.addEventListener('pointermove',onPointerMove,true);
    document.addEventListener('pointerup',onPointerUp,true);
    document.addEventListener('pointercancel',onPointerUp,true);
    if(dragState.touch)armTouchHold(tile);
  });
}

// ── Notifications par service ────────────────────────────────────────────
// Pastille rouge en haut à droite de l'icône de l'appli concernée (réceptions à
// intégrer sur MyStock, départs à valider sur MyExpé…). Qui voit quoi se règle
// dans Paramètres › Notifications ; le comptage est fait par le serveur
// (app/services/notifications.py) et disparaît quand le travail est fait.
// Le résultat est gardé entre deux rendus du portail pour que la pastille ne
// clignote pas à chaque re-render.
let _portalNotifs=null, _portalNotifsAt=0, _portalNotifsTimer=null;
function _portalNotifsPoser(){
  const parApp={};
  ((_portalNotifs&&_portalNotifs.items)||[]).forEach(i=>{
    const g=parApp[i.app]||(parApp[i.app]={n:0,lignes:[]});
    g.n+=Number(i.n||0);
    g.lignes.push(i.libelle);
  });
  document.querySelectorAll('.portal-app[data-portal-id]').forEach(tuile=>{
    const ico=tuile.querySelector('.portal-app-icon');
    if(!ico)return;
    const g=parApp[tuile.getAttribute('data-portal-id')];
    // MyExpé a déjà son emplacement de pastille ; les autres pastilles à id
    // (MyQualité, coffre RH) ont leur propre compteur et ne sont pas touchées.
    let b=ico.querySelector('#portal-expe-badge, .portal-notif-badge');
    if(!b){
      if(!g||ico.querySelector('.portal-app-badge'))return;
      b=h('span',{className:'portal-app-badge portal-notif-badge'},'0');
      ico.appendChild(b);
    }
    if(g&&g.n>0){
      b.style.display='inline-flex';
      b.textContent=g.n>99?'99+':String(g.n);
      tuile.title=g.lignes.join('\n');
    }else{
      b.style.display='none';
      tuile.removeAttribute('title');
    }
  });
}
function portalNotifsCharger(force){
  _portalNotifsPoser();
  if(!_portalNotifsTimer){
    _portalNotifsTimer=setInterval(()=>{
      if(document.hidden||!document.querySelector('.portal-app'))return;
      portalNotifsCharger(true);
    },60000);
  }
  if(!force&&Date.now()-_portalNotifsAt<30000)return;
  _portalNotifsAt=Date.now();
  fetch('/api/notifications',{credentials:'include'})
    .then(r=>r.ok?r.json():null)
    .then(d=>{if(d){_portalNotifs=d;_portalNotifsPoser();}})
    .catch(()=>{});
}

function portalRailReplie(){
  try{return localStorage.getItem('mysifa_portal_rail_replie')==='1';}catch(e){return false;}
}
function renderPortal(){
  const aa = S.user && S.user.app_access ? S.user.app_access : null;
  const urole = S.user && S.user.role ? S.user.role : '';
  const isSuper = urole === 'superadmin';
  const isStock = aa ? !!aa.stock : (isSuper || !!(urole && ['direction','administration','administration_ventes','administration_technique','logistique','expedition','commercial'].includes(urole)));
  const isProd  = aa ? !!aa.prod : (isSuper || !!(urole && ['direction','administration','administration_ventes','administration_technique','fabrication','expedition','commercial'].includes(urole)));
  const isCompta = aa ? !!aa.compta : (isSuper || !!(urole && ['direction','administration','administration_ventes','administration_technique','comptabilite'].includes(urole)));
  // MyRH : droits servis par /api/auth/me (config.ROLES_MYRH + exceptions).
  const isMyRH = aa ? !!aa.myrh : isSuper;
  const isExpe = aa ? !!aa.expe : (isSuper || !!(urole && ['direction','administration','administration_ventes','administration_technique','expedition','logistique','commercial'].includes(urole)));
  const isFab = aa ? !!aa.fabrication : (isSuper || urole==='fabrication' || !!(urole && ['direction','administration','administration_ventes','administration_technique'].includes(urole)));
  // MyTools (ex-MyPrint, 21/10/2026) : étiquettes, formulaires, éditeur PDF,
  // traducteur. Ouverte à tout utilisateur connecté — l'éditeur PDF et le
  // traducteur sont pour tous ; chaque outil applique ses propres droits
  // dans /tools (app/web/tools_page.py, droits_outils).
  const isPrint = !!urole;
  const isCom = urole==='commercial';
  const isRH   = aa ? !!aa.planning_rh : (isSuper || !!(urole && ['direction','administration','administration_ventes','administration_technique','fabrication','logistique','expedition','comptabilite'].includes(urole)));
  const isComptaPlan = urole === 'comptabilite';
  const isPaie = isSuper || !!(urole && ['direction','administration','administration_ventes','administration_technique','comptabilite'].includes(urole));
  const isPricing = aa ? !!(aa.pricing ?? aa.devis) : (isSuper || urole==='direction');
  // Paramètres : accès sectionné (config.py ROLES_SETTINGS_* → union ROLES_SETTINGS).
  // aa.settings reflète déjà cette union côté serveur (default_app_access_for_role),
  // donc l'icône suit exactement ce que can_access_settings() autorise sur /settings.
  // Gestionnaire de tâches : niveau lu dans la matrice (access_map), pas dans
  // le rôle. Ouvrir l'app à un service se fait dans Paramètres → Accès, et
  // l'icône doit suivre sans qu'on retouche cette ligne.
  const amap = (S.user && S.user.access_map) || null;
  const nivTaches = (amap && amap.taches && amap.taches._app) || (isSuper ? 'admin' : 'none');
  const isTaches = nivTaches !== 'none';
  const isSettings = aa ? !!aa.settings : (isSuper || !!(urole && ['direction','administration','administration_ventes','administration_technique','comptabilite'].includes(urole)));
  const isAo = isSuper || urole === 'direction' || urole === 'administration_technique';
  const isBAT = isSuper || !!(urole && ['direction','administration','administration_ventes','administration_technique','commercial'].includes(urole));
  const isQualite = isSuper || !!(urole && ['direction','administration','administration_ventes','administration_technique','commercial'].includes(urole));
  // Rapport hebdo : intégré comme 4e onglet dans MyProd → Production (pas de tuile portail séparée).
  const isCoffreRH = isSuper || urole === 'comptabilite';
  const _uident = (S.user && S.user.identifiant) ? String(S.user.identifiant).trim().toLowerCase() : '';
  const isMaintenance = isSuper || (urole && ['direction','administration','administration_ventes','administration_technique','fabrication'].includes(urole));
  const isLight=document.body.classList.contains('light');

  const order=(S.user&&Array.isArray(S.user.portal_apps_order))?S.user.portal_apps_order:[];
  const tileSpecs=[];

  if(isFab){
    const id='fabrication';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app',
      'data-portal-id':id,
      draggable:'true',
      onClick:()=>{if(_portalDragSuppressClick)return;window.location.href='/fabrication';}
    },
      h('div',{className:'portal-app-icon'},iconEl('edit',28)),
      h('div',{className:'portal-app-name'},'Saisie Prod'),
      h('div',{className:'portal-app-desc'},'Saisie opérateur — machine')
    )});
  }


  if(isProd){
    const id='prod';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app'+(S.portalLoading==='prod'?' portal-app--busy':''),
      'data-portal-id':id,
      draggable:S.portalLoading==='prod'?'false':'true',
      onClick:async()=>{if(_portalDragSuppressClick)return;window.location.href=isComptaPlan?'/planning':'/prod';}
    },
      h('div',{className:'portal-app-icon'},iconEl('wrench',28)),
      h('div',{className:'portal-app-name'},'MyProd'),
      h('div',{className:'portal-app-desc'},isComptaPlan?'Planning production — lecture seule':'Suivi de production & Planning')
    )});
  }

  if(isStock){
    const id='stock';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app'+(S.portalLoading==='stock'?' portal-app--busy':''),
      'data-portal-id':id,
      draggable:S.portalLoading==='stock'?'false':'true',
      onClick:async()=>{if(_portalDragSuppressClick)return;window.location.href='/stock';}
    },
      h('div',{className:'portal-app-icon'},iconEl('package',28)),
      h('div',{className:'portal-app-name'},'MyStock'),
      h('div',{className:'portal-app-desc'},'Gestion des stocks produits')
    )});
  }

  if(isPrint){
    const id='print';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app',
      'data-portal-id':id,
      draggable:'true',
      onClick:()=>{if(_portalDragSuppressClick)return;window.location.href='/tools';}
    },
      h('div',{className:'portal-app-icon'},iconEl('mytools',28)),
      h('div',{className:'portal-app-name'},'MyTools'),
      h('div',{className:'portal-app-desc'},'Étiquettes, formulaires, PDF, traduction')
    )});
  }

  // Réunions : réservé à la direction, l'administration et au superadmin
  // (ROLES_REUNIONS, config.py) ; chaque réunion reste filtrée par sa visibilité.
  if(isSuper || ['direction','administration','administration_ventes','administration_technique'].includes(urole)){
    const id='reunions';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app',
      'data-portal-id':id,
      draggable:'true',
      onClick:()=>{if(_portalDragSuppressClick)return;window.location.href='/reunions';}
    },
      h('div',{className:'portal-app-icon'},iconEl('reunions',28)),
      h('div',{className:'portal-app-name'},'Réunions'),
      h('div',{className:'portal-app-desc'},'Comptes-rendus, décisions, actions')
    )});
  }

  // ADV : ouverte à ROLES_ADV_LECTURE (config.py) — l'ADV, les commerciaux et
  // l'expédition voient le carnet, la logistique n'a que l'onglet Prépa : pour
  // elle, l'appli s'appelle « Prépa » et s'ouvre sur les préparations.
  // Bulle rouge (/api/adv/badges) : préparations urgentes pour la logistique et
  // l'expédition, commandes en retard pour les autres — les siennes seulement
  // pour qui en suit (réglage « Qui suit quoi » de l'ADV).
  if(isSuper || ['direction','administration','administration_ventes','administration_technique','logistique','expedition','commercial'].includes(urole)){
    const id='adv';
    const prepaSeule=!isSuper && urole==='logistique';
    const advIcoEl=h('div',{className:'portal-app-icon'},iconEl('clipboard',28));
    advIcoEl.appendChild(h('span',{className:'portal-app-badge',id:'portal-adv-badge',style:{display:'none'}},'0'));
    tileSpecs.push({id,el:h('div',{
      className:'portal-app',
      'data-portal-id':id,
      draggable:'true',
      onClick:()=>{if(_portalDragSuppressClick)return;window.location.href=prepaSeule?'/adv?onglet=prepa':'/adv';}
    },
      advIcoEl,
      h('div',{className:'portal-app-name'},prepaSeule?'Prépa':'ADV'),
      h('div',{className:'portal-app-desc'},prepaSeule?'Préparations à faire':'Carnet de commandes & préparations')
    )});
    setTimeout(()=>{
      fetch('/api/adv/badges',{credentials:'include'})
        .then(r=>r.ok?r.json():null)
        .then(d=>{
          const el=document.getElementById('portal-adv-badge');
          if(!el||!d) return;
          const n=d.nombre||0;
          if(n>0){
            el.style.display='inline-flex';
            el.textContent=n>99?'99+':String(n);
            el.title=d.vue==='prepa'
              ?n+' préparation'+(n>1?'s':'')+' urgente'+(n>1?'s':'')
              :n+(d.perso?' de vos commandes':' commande'+(n>1?'s':''))+' en retard ('+(d.retard||0)+' ligne'+((d.retard||0)>1?'s':'')+')';
          } else el.style.display='none';
        })
        .catch(()=>{});
    },0);
  }

  // Messagerie: icône dans le coin (sous Paramètres) pour le super admin

  if(isCompta){
    const id='compta';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app'+(S.portalLoading==='compta'?' portal-app--busy':''),
      'data-portal-id':id,
      draggable:S.portalLoading==='compta'?'false':'true',
      onClick:async()=>{if(_portalDragSuppressClick)return;window.location.href='/compta';}
    },
      h('div',{className:'portal-app-icon'},iconEl('calculator',28)),
      h('div',{className:'portal-app-name'},'MyCompta'),
      h('div',{className:'portal-app-desc'},'Comptabilité — accès réservé')
    )});
  }

  if(isMyRH){
    const id='myrh';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app'+(S.portalLoading==='myrh'?' portal-app--busy':''),
      'data-portal-id':id,
      draggable:S.portalLoading==='myrh'?'false':'true',
      onClick:async()=>{if(_portalDragSuppressClick)return;window.location.href='/rh';}
    },
      h('div',{className:'portal-app-icon'},iconEl('users',28)),
      h('div',{className:'portal-app-name'},'MyRH'),
      h('div',{className:'portal-app-desc'},'Suivi des nouveaux employés')
    )});
  }

  if(isExpe){
    const id='expe';
    // Pastille des departs a valider : alimentee par les notifications par
    // service (portalNotifsCharger), visible du seul service destinataire.
    const eIcoEl=h('div',{className:'portal-app-icon'},iconEl('truck',28));
    eIcoEl.appendChild(h('span',{className:'portal-app-badge',id:'portal-expe-badge',style:{display:'none'}},'0'));
    tileSpecs.push({id,el:h('div',{
      className:'portal-app'+(S.portalLoading==='expe'?' portal-app--busy':''),
      'data-portal-id':id,
      draggable:S.portalLoading==='expe'?'false':'true',
      onClick:async()=>{if(_portalDragSuppressClick)return;window.location.href='/expe';}
    },
      eIcoEl,
      h('div',{className:'portal-app-name'},'MyExpé'),
      h('div',{className:'portal-app-desc'},
        ((urole==='logistique'||urole==='commercial')&&!isSuper)?'Expédition & suivi — lecture seule':'Expédition & Suivi')
    )});
  }

  if(isRH){
    const id='planning_rh';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app',
      'data-portal-id':id,
      draggable:'true',
      onClick:()=>{if(_portalDragSuppressClick)return;window.location.href='/planning-rh';}
    },
      h('div',{className:'portal-app-icon'},iconEl('users',28)),
      h('div',{className:'portal-app-name'},'Planning RH'),
      h('div',{className:'portal-app-desc'},'Planning personnel & Congés')
    )});
  }

  if(isPricing){
    const id='pricing';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app',
      'data-portal-id':id,
      draggable:'true',
      onClick:()=>{if(_portalDragSuppressClick)return;window.location.href='/pricing';}
    },
      h('div',{className:'portal-app-icon'},iconEl('file-text',28)),
      h('div',{className:'portal-app-name'},'Coûts matières'),
      h('div',{className:'portal-app-desc'},'Matières, produits et calcul €/m²')
    )});
  }

  if(isAo){
    const id='ao';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app',
      'data-portal-id':id,
      draggable:'true',
      onClick:()=>{if(_portalDragSuppressClick)return;window.location.href='/ao';}
    },
      h('div',{className:'portal-app-icon'},iconEl('clipboard',28)),
      h('div',{className:'portal-app-name'},'MyAO'),
      h('div',{className:'portal-app-desc'},'Appels d\'offre fournisseurs')
    )});
  }

  if(isBAT){
    const id='bat';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app',
      'data-portal-id':id,
      draggable:'true',
      onClick:()=>{if(_portalDragSuppressClick)return;window.location.href='/bat';}
    },
      h('div',{className:'portal-app-icon'},iconEl('palette',28)),
      h('div',{className:'portal-app-name'},'MyBAT'),
      h('div',{className:'portal-app-desc'},'Bons À Tirer — suivi client')
    )});
  }

  if(isQualite){
    const id='qualite';
    const qIcoEl=h('div',{className:'portal-app-icon'},iconEl('shield-check',28));
    const qBadge=h('span',{className:'portal-app-badge','id':'portal-qualite-badge',style:{display:'none'}},'0');
    qIcoEl.appendChild(qBadge);
    tileSpecs.push({id,el:h('div',{
      className:'portal-app',
      'data-portal-id':id,
      draggable:'true',
      onClick:()=>{if(_portalDragSuppressClick)return;window.location.href='/qualite';}
    },
      qIcoEl,
      h('div',{className:'portal-app-name'},'MyQualité'),
      h('div',{className:'portal-app-desc'},'Non-conformités & audits client')
    )});
    // Charger le compteur des badges Qualité (NC + audits + affectations)
    setTimeout(()=>{
      fetch('/api/qualite/badges',{credentials:'include'})
        .then(r=>r.ok?r.json():null)
        .then(d=>{
          if(!d) return;
          const el=document.getElementById('portal-qualite-badge');
          if(!el) return;
          const total=(d.nc_unread||0)+(d.audits_unread||0)+(d.audits_assigned_open||0);
          if(total>0){el.style.display='inline-flex';el.textContent=total>99?'99+':String(total);}
          else el.style.display='none';
        })
        .catch(()=>{});
    },0);
  }

  // Coffre RH — accessible a tout utilisateur pour ses bulletins et notes de frais
  {
    const id='coffre';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app',
      'data-portal-id':id,
      draggable:'true',
      onClick:()=>{if(_portalDragSuppressClick)return;window.location.href='/coffre';}
    },
      h('div',{className:'portal-app-icon'},iconEl('lock',28)),
      h('div',{className:'portal-app-name'},'Mon coffre'),
      h('div',{className:'portal-app-desc'},'Bulletins de paie & notes de frais')
    )});
  }

  if(isCoffreRH){
    const id='rh_coffre';
    const rhIcoEl=h('div',{className:'portal-app-icon'},iconEl('folder',28));
    const rhBadge=h('span',{className:'portal-app-badge','id':'portal-rh-coffre-badge',style:{display:'none'}},'0');
    rhIcoEl.appendChild(rhBadge);
    tileSpecs.push({id,el:h('div',{
      className:'portal-app',
      'data-portal-id':id,
      draggable:'true',
      onClick:()=>{if(_portalDragSuppressClick)return;window.location.href='/rh/coffre';}
    },
      rhIcoEl,
      h('div',{className:'portal-app-name'},'Coffre RH'),
      h('div',{className:'portal-app-desc'},'Depot bulletins & validation notes de frais')
    )});
    // Compteur de NDF a traiter (statut=soumise)
    setTimeout(()=>{
      fetch('/api/rh-coffre/badges',{credentials:'include'})
        .then(r=>r.ok?r.json():null)
        .then(d=>{
          if(!d) return;
          const el=document.getElementById('portal-rh-coffre-badge');
          if(!el) return;
          const n=Number(d.ndf_soumises||0);
          if(n>0){el.style.display='inline-flex';el.textContent=n>99?'99+':String(n);}
          else el.style.display='none';
        })
        .catch(()=>{});
    },0);
  }

  if(isMaintenance){
    const id='maintenance';
    tileSpecs.push({id,el:h('div',{
      className:'portal-app',
      'data-portal-id':id,
      draggable:'true',
      onClick:()=>{if(_portalDragSuppressClick)return;window.location.href='/maintenance';}
    },
      h('div',{className:'portal-app-icon'},iconEl('toolbox',28)),
      h('div',{className:'portal-app-name'},'Maintenance'),
      h('div',{className:'portal-app-desc'},'Suivi et planification (en cours)')
    )});
  }

  const orderedTiles=portalOrderTileSpecs(tileSpecs,order);
  // Pastilles de notifications : posées une fois les tuiles dans le DOM.
  setTimeout(()=>portalNotifsCharger(false),0);
  const apps=orderedTiles.map(s=>s.el);
  // Favoris : une tuile épinglée quitte la grille complète. Elle n'existe qu'à
  // un seul endroit — sinon on la voit deux fois, et on ne sait plus laquelle
  // on est en train de déplacer.
  const favIds=(S.user&&Array.isArray(S.user.portal_apps_favoris))?S.user.portal_apps_favoris:[];
  const favTiles=orderedTiles.filter(t=>favIds.indexOf(t.id)!==-1);
  const restTiles=orderedTiles.filter(t=>favIds.indexOf(t.id)===-1);
  const favWrap=h('div',{className:'portal-apps portal-apps--reorderable portal-apps--favoris','data-vide':'Déposer ici pour ajouter aux favoris'},...favTiles.map(t=>t.el));
  const appsWrap=h('div',{className:'portal-apps portal-apps--reorderable','data-vide':'Déposer ici pour retirer des favoris'},...restTiles.map(t=>t.el));
  const secTitre=(titre,fin)=>h('div',{className:'portal-apps-sec'},
    h('h3',null,titre),
    h('span',{className:'portal-apps-sec-trait'}),
    fin||null
  );
  // Replier les applications non épinglées. Le choix reste sur le poste
  // (localStorage) : c'est un confort d'affichage, pas une préférence de
  // compte — un opérateur qui replie l'atelier ne le replie pas pour lui-même
  // sur les autres machines, et personne n'a besoin de le retrouver ailleurs.
  const CLE_REPLI='mysifa_portail_autres_repliees';
  const lireRepli=()=>{try{return localStorage.getItem(CLE_REPLI)==='1';}catch(e){return false;}};
  const ecrireRepli=(v)=>{try{localStorage.setItem(CLE_REPLI,v?'1':'0');}catch(e){}};
  const btnRepli=h('button',{type:'button',className:'portal-apps-sec-btn'});
  const majRepli=(replie)=>{
    appsWrap.classList.toggle('portal-apps--repliees',replie);
    btnRepli.textContent=replie
      ?('Afficher les '+restTiles.length+' autres')
      :'Masquer les autres';
    btnRepli.setAttribute('aria-expanded',replie?'false':'true');
    btnRepli.title=replie
      ?'Réafficher les applications non épinglées'
      :'Ne garder que les favoris à l\'écran';
  };
  btnRepli.addEventListener('click',()=>{
    const replie=!appsWrap.classList.contains('portal-apps--repliees');
    ecrireRepli(replie);majRepli(replie);
  });
  const _surTelephone=window.matchMedia('(max-width:900px)').matches;
  // Les deux rangées existent toujours : une tuile glissée doit pouvoir rejoindre
  // celle qui est vide. Une rangée vide ne s'affiche que pendant le glissement.
  const appsBlock=h('div',{className:'portal-apps-block',style:{width:'100%',maxWidth:'900px',margin:'0 auto'}},
    h('div',{className:'portal-apps-section'+(favTiles.length?'':' portal-apps-section--vide')},
      secTitre('Favoris'),
      favWrap
    ),
    h('div',{className:'portal-apps-section'+(restTiles.length?'':' portal-apps-section--vide')},
      (()=>{
        const t=secTitre('Toutes les applications',(favTiles.length&&restTiles.length)?btnRepli:null);
        if(!(favTiles.length&&restTiles.length))t.classList.add('portal-apps-sec--glisse');
        return t;
      })(),
      appsWrap
    ),
    apps.length?h('div',{className:'portal-apps-hint'},
      _surTelephone
        ?'Maintenir une tuile puis la glisser : pour la déplacer, l\'ajouter aux favoris ou l\'en retirer. La lâcher sans bouger ouvre ses raccourcis.'
        :'Glisser une tuile pour réorganiser les accès, l\'ajouter aux favoris ou l\'en retirer. L\'étoile, au survol, fait de même (ordre et favoris enregistrés pour votre compte).'):null
  );
  // Le repli n'a de sens qu'avec des favoris : sans eux, tout masquer laisserait
  // un portail vide.
  if(favTiles.length&&restTiles.length)majRepli(lireRepli());
  setTimeout(()=>{
    attachPortalReorder(appsWrap);
    attachPortalReorder(favWrap);
    portalAttacherVolets();
  },0);

  function logPortalGoogleSearch(query){
    if(!S.user||!query) return;
    fetch('/api/portal/google-search',{
      method:'POST',
      credentials:'include',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({q:query}),
    }).catch(()=>{});
  }
  function openGoogle(q){
    const query = String(q||'').trim();
    if(!query) return;
    logPortalGoogleSearch(query);
    const url = 'https://www.google.com/search?q=' + encodeURIComponent(query);
    // Ouvre un nouvel onglet (Chrome)
    window.open(url, '_blank', 'noopener');
  }

  const gForm = h('form',{onSubmit:(e)=>{
    e.preventDefault();
    const inp = e.target && e.target.querySelector && e.target.querySelector('input');
    openGoogle(inp ? inp.value : '');
  }});
  // Placeholder de la recherche : Kernse (palette de commandes) ou MySifa (Google)
  const _isKernse = document.body.classList.contains('kernse-theme');
  const _searchPlaceholder = _isKernse
    ? 'Tapez une commande, un dossier, une réf produit…'
    : 'Rechercher sur Google…';
  const gInp = h('input',{type:'search',placeholder:_searchPlaceholder,autocomplete:'off',spellcheck:'false'});
  gInp.addEventListener('keydown',(e)=>{
    if(e.key==='Enter'){
      e.preventDefault();
      openGoogle(gInp.value);
    }
  });
  const gLogoEl = document.createElement('span');
  gLogoEl.className = 'portal-search-glogo';
  gLogoEl.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20"><path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4"/><path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/><path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z" fill="#FBBC05"/><path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335"/></svg>';
  const gInputWrap = h('div',{className:'portal-search-input-wrap'});
  gInputWrap.appendChild(gLogoEl);
  gInputWrap.appendChild(gInp);
  // ⌘K / Ctrl+K shortcut hint — clicking opens the command palette
  const _cmdkBadge=h('button',{
    type:'button',
    className:'portal-search-cmdk-badge',
    'aria-label':'Ouvrir la palette de commandes',
    title:'Palette de commandes',
    'data-cmdk-open':'1',
    onClick:(ev)=>{ev.preventDefault();if(window.MysifaCmdK)window.MysifaCmdK.open();}
  },document.createTextNode(/Mac|iPod|iPhone|iPad/.test(navigator.platform||'')?'⌘ K':'Ctrl K'));
  gInputWrap.appendChild(_cmdkBadge);
  gForm.appendChild(gInputWrap);
  // Bouton invisible pour conserver le submit natif du form (Entrée)
  gForm.appendChild(h('input',{type:'submit',className:'portal-search-submit',value:'Rechercher'}));
  const gBox = h('div',{className:'portal-search'},
    gForm,
    h('div',{className:'portal-search-hint'},'Astuce : tape puis Entrée pour ouvrir Google.')
  );

  const profPct=profileCompletionPercent(S.user);
  const profRingBadge=(profPct<100)?portalProfileRingEl(profPct):null;
  const profTitle=profPct<100?('Mon profil — '+profPct+' % complété'):'Mon profil';
  // Badge humeur sur l'icône profil
  const _todayIso=(()=>{const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');})();
  const _humeurVal=(S.user&&S.user.humeur_active&&S.user.humeur_valeur&&S.user.humeur_date===_todayIso)?S.user.humeur_valeur:null;
  const profHumeurBadge=_humeurVal?(()=>{const sp=document.createElement('span');sp.className='portal-humeur-badge';sp.textContent=_humeurVal;return sp;})():null;

  // ── Header mobile (portrait) : logo + Google icone + badge profil ──
  const _mobInitials=(function(){
    const nom=(S.user&&S.user.nom)||'';
    const parts=String(nom).trim().split(/\s+/).filter(Boolean);
    if(!parts.length) return 'EL';
    if(parts.length===1) return parts[0].slice(0,2).toUpperCase();
    return (parts[0][0]+parts[parts.length-1][0]).toUpperCase();
  })();
  const _mobFirstName=(function(){
    const nom=String((S.user&&S.user.nom)||'').trim();
    return nom.split(/\s+/)[0]||'';
  })();
  const _googleLogoSvg=(()=>{const w=document.createElement('span');w.className='mob-google-svg';w.innerHTML='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20"><path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4"/><path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/><path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z" fill="#FBBC05"/><path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335"/></svg>';return w;})();
  // Refonte mobile 03/09/2026 : Google n'est plus l'action principale de la
  // recherche du portail, il devient une pastille dans le champ. Le bouton
  // garde son comportement (modal de recherche Google), il change de place.
  const _mobGoogleBtn=h('button',{
    type:'button',
    className:'portal-msearch-google',
    'aria-label':'Rechercher sur Google',
    title:'Rechercher sur Google',
    onClick:(e)=>{e.stopPropagation();openGoogleSearch(e&&e.currentTarget?e.currentTarget:null);}
  }, _googleLogoSvg, document.createTextNode('Google'));
  // Avatar : photo si dispo, sinon initiales ; badge humeur si active + aujourd'hui
  const _mobTodayIso=(()=>{const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');})();
  const _mobAvatarUrl=(S.user&&S.user.avatar_url)?String(S.user.avatar_url).trim():'';
  const _mobHumeur=(S.user&&S.user.humeur_active&&S.user.humeur_valeur&&S.user.humeur_date===_mobTodayIso)?String(S.user.humeur_valeur):'';
  const _mobAvatarInner=_mobAvatarUrl?h('img',{src:_mobAvatarUrl,alt:'',draggable:'false'}):document.createTextNode(_mobInitials);
  const _mobAvatarEl=h('span',{className:'portal-mobile-profile-avatar'},_mobAvatarInner);
  if(_mobHumeur){
    const hb=document.createElement('span');
    hb.className='portal-mobile-profile-humeur';
    hb.textContent=_mobHumeur;
    _mobAvatarEl.appendChild(hb);
  }
  const _mobProfileBtn=h('button',{
    type:'button',
    className:'portal-mobile-profile-btn',
    'aria-label':'Menu profil',
    onClick:()=>{openProfileSheet();}
  },
    _mobAvatarEl,
    h('span',{className:'portal-mobile-profile-name'},_mobFirstName)
  );
  // La marque sort de l'en-tete mobile : sur un telephone, savoir ou on est
  // n'est pas la question, savoir ce qui attend l'est. L'avatar passe a
  // gauche (il ouvre la feuille profil) et le prenom quitte le bouton
  // puisqu'il est deja dans le bonjour.
  const _mobDateTxt=(function(){
    const d=new Date();
    const J=['dimanche','lundi','mardi','mercredi','jeudi','vendredi','samedi'];
    const M=['janvier','février','mars','avril','mai','juin','juillet','août',
             'septembre','octobre','novembre','décembre'];
    const j=J[d.getDay()];
    const txt=j.charAt(0).toUpperCase()+j.slice(1)+' '+d.getDate()+' '+M[d.getMonth()];
    // Numero de semaine ISO 8601 : on se cale sur le jeudi de la semaine.
    const t=new Date(Date.UTC(d.getFullYear(),d.getMonth(),d.getDate()));
    t.setUTCDate(t.getUTCDate()+4-(t.getUTCDay()||7));
    const an=new Date(Date.UTC(t.getUTCFullYear(),0,1));
    const sem=Math.ceil(((t-an)/86400000+1)/7);
    return txt+' · semaine '+sem;
  })();
  const _mobileHeader=h('div',{className:'portal-mobile-header'},
    _mobProfileBtn,
    h('div',{className:'portal-mobile-hello'},
      h('b',null,_mobFirstName?('Bonjour '+_mobFirstName):'Bonjour'),
      h('span',null,_mobDateTxt)
    )
  );


  /* ══ Blocs mobiles : recherche unifiée, « À traiter », atelier ══════════
     Montés dans le DOM en permanence mais affichés seulement sous 900 px
     (voir PORTAL_MAIN_CSS) : sur le bureau, la barre d'icônes du coin porte
     déjà les mêmes compteurs et la grille tient sans aide.
     Aucun chiffre n'est recalculé ici : /api/portal/a-traiter délègue aux
     endpoints de badge existants et /api/portal/atelier reprend le calcul
     d'avancement du planning — deux écrans ne doivent jamais donner deux
     chiffres pour le même dossier. */
  const _pl=(n,s1,s2)=>(Number(n)>1?s2:s1);
  const _hFmt=(v)=>{
    const t=Math.round(Number(v||0)*60), hh=Math.floor(t/60), mm=t%60;
    return mm?(hh+'h'+String(mm).padStart(2,'0')):(hh+'h');
  };

  // Le champ de recherche mobile ouvre la palette de commandes, pas Google :
  // au téléphone on cherche un n° de BL, pas le web. Google reste dans la
  // pastille de droite.
  const _mobSearchBtn=h('button',{
    type:'button',
    className:'portal-msearch',
    'aria-label':'Rechercher un dossier, une référence, un client',
    onClick:()=>{if(window.MysifaCmdK)window.MysifaCmdK.open();}
  },
    iconEl('search',18),
    h('span',{className:'portal-msearch-label'},'Dossier, réf., client, module…'),
    _mobGoogleBtn
  );

  const _atraiterBody=h('div',{className:'portal-atraiter-body'});
  const _atraiterBlock=h('div',{className:'portal-atraiter portal-atraiter--vide'},
    h('div',{className:'msf-sect'},h('b',null,'À traiter')),
    _atraiterBody
  );
  const _mobCol=h('div',{className:'portal-mcol'},_mobSearchBtn,_atraiterBlock);

  function _atRow(o){
    return h('button',{
      type:'button',
      className:'msf-row',
      onClick:()=>{window.location.href=o.href;}
    },
      h('span',{className:'msf-row-ico'+(o.ton?' msf-row-ico--'+o.ton:'')},iconEl(o.icone,18)),
      h('span',{className:'msf-row-txt'},h('b',null,o.titre),h('span',null,o.sous)),
      h('span',{className:'msf-row-n',style:{color:o.couleur||'var(--accent)'}},String(o.n)),
      iconEl('chevron-right',17)
    );
  }

  portalBlocCharger('a-traiter',(d,frais)=>{
        const e=d.expe||{}, q=d.qualite||{}, rh=d.rh_coffre||{}, tk=d.taches||{};

        // La pastille de la tuile MyExpé suit les notifications par service
        // (portalNotifsCharger) : seul le service destinataire la voit.

        const rows=[];
        const nExpe=Number(e.en_attente||0);
        if(nExpe>0){
          const retard=Number(e.en_retard||0), auj=Number(e.aujourdhui||0);
          let sous='MyExpé';
          if(retard>0) sous='MyExpé · '+retard+' en retard';
          else if(auj>0) sous='MyExpé · '+auj+" aujourd'hui";
          rows.push(_atRow({
            icone:'truck',
            ton:retard>0?'danger':null,
            couleur:retard>0?'var(--danger)':'var(--accent)',
            titre:nExpe+' '+_pl(nExpe,'départ à valider','départs à valider'),
            sous:sous, n:nExpe, href:'/expe'
          }));
        }

        const nQ=Number(q.nc_unread||0)+Number(q.audits_unread||0);
        const nAff=Number(q.audits_assigned_open||0);
        if(nQ>0){
          rows.push(_atRow({
            icone:'shield-check', ton:'danger', couleur:'var(--danger)',
            titre:nQ+' '+_pl(nQ,'message qualité non lu','messages qualité non lus'),
            sous:'MyQualité · non-conformités et audits', n:nQ, href:'/qualite'
          }));
        }else if(nAff>0){
          rows.push(_atRow({
            icone:'shield-check', ton:'warn', couleur:'var(--warn)',
            titre:nAff+' '+_pl(nAff,'audit qui vous est affecté','audits qui vous sont affectés'),
            sous:'MyQualité', n:nAff, href:'/qualite'
          }));
        }

        const nNdf=Number(rh.ndf_soumises||0);
        if(nNdf>0){
          rows.push(_atRow({
            icone:'folder', ton:'warn', couleur:'var(--warn)',
            titre:nNdf+' '+_pl(nNdf,'note de frais à valider','notes de frais à valider'),
            sous:'Coffre RH', n:nNdf, href:'/rh/coffre'
          }));
        }

        const nT=Number(tk.count||0), tR=Number(tk.en_retard||0);
        if(nT>0){
          rows.push(_atRow({
            icone:'clipboard',
            ton:tR>0?'danger':'muted',
            couleur:tR>0?'var(--danger)':'var(--text2)',
            titre:nT+' '+_pl(nT,'tâche assignée','tâches assignées'),
            sous:tR>0?('Gestionnaire de tâches · '+tR+' en retard'):'Gestionnaire de tâches',
            n:nT, href:'/taches'
          }));
        }

        while(_atraiterBody.firstChild)_atraiterBody.removeChild(_atraiterBody.firstChild);
        _atraiterBody.className='portal-atraiter-body'+(rows.length?' msf-rows':'');
        rows.forEach(r=>_atraiterBody.appendChild(r));
        _atraiterBlock.classList.toggle('portal-atraiter--vide',!rows.length);
        _atraiterBlock.classList.toggle('portal-bloc--ancien',!frais);
  });

  // ── Atelier maintenant ────────────────────────────────────────────────
  const _atelierBody=h('div',{className:'portal-atelier-body'});
  const _atelierBlock=h('div',{className:'portal-atelier portal-atelier--vide'},
    h('div',{className:'msf-sect'},
      h('b',null,'Atelier maintenant'),
      h('button',{type:'button',onClick:()=>{window.location.href='/planning';}},'Ouvrir le planning')
    ),
    _atelierBody
  );
  portalBlocCharger('atelier',(d,frais)=>{
        const ms=Array.isArray(d.machines)?d.machines:[];
        while(_atelierBody.firstChild)_atelierBody.removeChild(_atelierBody.firstChild);
        _atelierBlock.classList.toggle('portal-atelier--vide',!ms.length);
        _atelierBlock.classList.toggle('portal-bloc--ancien',!frais);
        ms.forEach(m=>{
          const quiEl=h('span',{className:'portal-mach-qui'});
          if(m.etat==='libre'){
            quiEl.appendChild(h('em',null,'Aucun dossier en cours'));
          }else{
            const qui=String(m.client||m.no_dossier||'').trim()||'—';
            quiEl.appendChild(document.createTextNode(qui));
            if(m.etat==='planifie'){
              // Un dossier en_cours au planning sans saisie ouverte : c'est
              // exactement ce qu'on veut voir depuis son téléphone.
              quiEl.appendChild(document.createTextNode(' '));
              quiEl.appendChild(h('em',null,'· pas de saisie ouverte'));
            }else if(m.duree_heures){
              quiEl.appendChild(document.createTextNode(' · '+_hFmt(m.duree_heures)));
            }
          }
          // Bloc capturable en widget d'accueil (app/services/blocs_registre.py) :
          // une machine précise, suivie par son id.
          const _etatLib={prod:'En production',planifie:'Planifié, sans saisie',libre:'Libre'};
          _atelierBody.appendChild(h('button',{
            type:'button',
            className:'portal-mach',
            'data-bloc':'portail.atelier.machine',
            'data-bloc-objet':String(m.id),
            'data-bloc-objet-libelle':String(m.nom||''),
            'data-bloc-valeur-etat':_etatLib[m.etat]||String(m.etat||''),
            'data-bloc-ton-etat':String(m.ton||'neutre'),
            'data-bloc-valeur-avancement':(m.avancement_pct!==null&&m.avancement_pct!==undefined)?String(m.avancement_pct):'',
            onClick:()=>{window.location.href='/planning?machine='+encodeURIComponent(m.id);}
          },
            h('span',{className:'portal-mach-dot'+(m.etat&&m.etat!=='libre'?' portal-mach-dot--'+m.etat:'')}),
            h('span',{className:'portal-mach-nom'},String(m.nom||'')),
            quiEl,
            h('span',{className:'portal-mach-pct'},(m.avancement_pct!==null&&m.avancement_pct!==undefined)?(m.avancement_pct+' %'):'—')
          ));
        });
  });

  const portalEl=h('div',{className:'portal-page'},
    _mobileHeader,
    _mobCol,
    h('div',{className:'portal-corner-stack'+(portalRailReplie()?' portal-corner-stack--replie':'')},
      (function(){
        const btn=document.createElement('button');
        btn.type='button';
        btn.className='portal-settings-corner portal-corner-toggle';
        const maj=()=>{
          const r=btn.parentNode&&btn.parentNode.classList.contains('portal-corner-stack--replie');
          btn.title=r?'Afficher les options':'Masquer les options';
          btn.setAttribute('aria-label',btn.title);
          btn.setAttribute('aria-expanded',r?'false':'true');
        };
        btn.innerHTML='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 15 12 9 18 15"/></svg>';
        btn.onclick=()=>{
          const st=btn.parentNode;if(!st)return;
          const r=st.classList.toggle('portal-corner-stack--replie');
          try{localStorage.setItem('mysifa_portal_rail_replie',r?'1':'0');}catch(e){}
          maj();
        };
        // Le parent n'existe qu'une fois inséré : titre posé au tour suivant.
        setTimeout(maj,0);
        return btn;
      })(),
      h('button',{
        type:'button',
        className:'portal-settings-corner',
        'aria-label':profTitle,
        title:profTitle,
        'data-volet':'profil',
        onClick:()=>{window.location.href='/profil';}
      },profRingBadge,profHumeurBadge,iconEl('user',24)),
      isSettings?h('button',{
        type:'button',
        className:'portal-settings-corner',
        'aria-label':'Paramètres',
        title:'Paramètres',
        'data-volet':'settings',
        onClick:()=>{window.location.href='/settings';}
      },iconEl('sliders',24)):null,
      isTaches?h('button',{
        type:'button',
        className:'portal-settings-corner',
        'aria-label':'Gestionnaire de tâches',
        title:'Gestionnaire de tâches',
        'data-volet':'taches',
        onClick:()=>{window.location.href='/taches';}
      },
        (S.tachesCount>0)?h('span',{className:'portal-corner-badge'},S.tachesCount>9?'9+':String(S.tachesCount)):null,
        (function(){
          const w=document.createElement('span');
          w.style.display='inline-flex';w.style.alignItems='center';w.style.flexShrink='0';
          w.innerHTML='<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>';
          return w;
        })()
      ):null,
      isSuper?h('button',{
        type:'button',
        className:'portal-settings-corner',
        'aria-label':'Messagerie',
        title:'Messagerie',
        'data-volet':'messages',
        onClick:async()=>{
          set({app:'messages'});
          await loadMessagesUnread().catch(()=>{});
          await loadMessages().catch(()=>{});
        }
      },
        (S.msgUnread>0)?h('span',{className:'portal-corner-badge'},S.msgUnread>9?'9+':String(S.msgUnread)):null,
        iconEl('mail',24)
      ):null,
      // Calendrier ouvert a tous les services : le filtrage se fait cote
      // serveur (CALENDRIER_PAGE_ROLES), aucun role n'est exclu ici.
      h('button',{
        type:'button',
        className:'portal-settings-corner',
        'aria-label':'Calendrier',
        title:'Calendrier',
        'data-volet':'calendrier',
        onClick:()=>{window.location.href='/calendrier';}
      },
        (S.calInvitCount>0)?h('span',{className:'portal-corner-badge'},S.calInvitCount>9?'9+':String(S.calInvitCount)):null,
        iconEl('calendar',24)
      ),
      // Explorateur de documents : la GED de MyQualité (Certifications ›
      // Explorateur), ouverte directement depuis la barre. Mêmes rôles que la
      // tuile MyQualité.
      isQualite?h('button',{
        type:'button',
        className:'portal-settings-corner',
        'aria-label':'Explorateur de documents',
        title:'Explorateur de documents',
        'data-volet':'explorateur',
        onClick:()=>{window.location.href='/qualite?vue=certifications&section=explorateur';}
      },iconEl('folder',24)):null,
      (isSuper||urole==='direction')?h('button',{
        type:'button',
        className:'portal-settings-corner',
        'aria-label':'Base de données',
        title:'Base de données',
        'data-volet':'db',
        onClick:()=>{window.location.href='/db';}
      },iconEl('database',24)):null,
      // ERP : lecture seule du miroir de RVGI. Direction, administration,
      // expedition et superadmin — c'est `ROLES_ERP` (config.py). L'expedition
      // y a ete ajoutee le 31/08/2026 : elle lit le miroir pour retrouver le BL
      // qu'elle expedie et faire completer un depart par son numero de commande.
      // Volontairement absent du sheet mobile : l'ecran est une grille dense,
      // il n'a pas de sens sur un telephone.
      // Le volet de survol n'est plus construit ici : `portalAttacherVolets()`
      // pose le meme gabarit que sur les autres icones, et remplit celui-ci
      // depuis /api/erp/menu (les ecrans RVGI dependent du miroir, pas du
      // catalogue des volets).
      (isSuper||urole==='direction'||urole==='administration'||urole==='administration_ventes'||urole==='administration_technique'||urole==='expedition')?h('button',{
        type:'button',
        className:'portal-settings-corner',
        'aria-label':'ERP',
        title:'ERP — lecture RVGI',
        'data-volet':'erp',
        onClick:()=>{window.location.href='/erp';}
      },
        (function(){
          const w=document.createElement('span');
          w.className='rvgi-mark';
          w.innerHTML='<img class="rvgi-sombre" src="/static/rvgi_mark_clair.png?v=3" alt="RVGI">'+
                      '<img class="rvgi-clair" src="/static/rvgi_mark.png?v=3" alt="RVGI">';
          return w;
        })()
      ):null,
      (function(){
        const btn=document.createElement('button');
        btn.type='button';
        btn.className='portal-settings-corner portal-deepl-corner';
        btn.setAttribute('aria-label','MyTraduction (DeepL)');
        btn.title='Traduire — DeepL';
        btn.innerHTML='<span style="display:inline-flex;align-items:center;flex-shrink:0"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 8l6 6"/><path d="M4 14l6-6 2-3"/><path d="M2 5h12"/><path d="M7 2h1"/><path d="M22 22l-5-10-5 10"/><path d="M14 18h6"/></svg></span>';
        btn.onclick=()=>{if(typeof openMyTraduction==='function')openMyTraduction();};
        return btn;
      })()
    ),
    // ── Header : MySifa historique OU Kernse DA (icône K + wordmark
    // top-left, welcome "Bonjour <Prénom>, par où commence-t-on ?" central,
    // date mono top-right). Détection via body.kernse-theme, injectée par
    // html.py quand KERNSE_THEME=1.
    (function renderPortalHeader(){
      if(document.body.classList.contains('kernse-theme')){
        // — SVG K styled icon —
        const kIcon = h('div',{className:'k-logo-icon'});
        kIcon.innerHTML = '<svg viewBox="0 0 32 32" fill="none" aria-hidden="true"><rect x="6" y="5" width="4" height="22" rx="1.5" fill="#ffffff"/><path d="M11 15 L20 5 L26 5 L15 15.5 L26 27 L20 27 L11 17 Z" fill="#F2652B"/></svg>';
        // — Date "MER. 08 JUIL. 2026" mono uppercase —
        const _now = new Date();
        const _jours = ['DIM.','LUN.','MAR.','MER.','JEU.','VEN.','SAM.'];
        const _mois  = ['JANV.','FÉVR.','MARS','AVR.','MAI','JUIN','JUIL.','AOÛT','SEPT.','OCT.','NOV.','DÉC.'];
        const _dstr  = _jours[_now.getDay()]+' '+String(_now.getDate()).padStart(2,'0')+' '+_mois[_now.getMonth()]+' '+_now.getFullYear();
        // — Prénom (première partie du nom) —
        const _fullNom = (S.user && S.user.nom) ? String(S.user.nom).trim() : '';
        const _prenom  = _fullNom ? _fullNom.split(/\s+/)[0] : '';
        return h('div',{className:'k-portal-header-block'},
          h('div',{className:'k-portal-topline'},
            h('div',{className:'k-portal-brand-row'},
              kIcon,
              h('div',{className:'k-wordmark'},'__APP_NAME_PREFIX__',h('span',null,'__APP_NAME_SUFFIX__'))
            ),
            h('div',{className:'k-portal-date'},_dstr)
          ),
          h('h1',{className:'k-portal-welcome'},
            _prenom ? 'Bonjour '+_prenom+', par où ' : 'Bonjour, par où ',
            h('em',{className:'k-portal-welcome-hl'},'commence-t-on'),
            ' ?'
          )
        );
      }
      return h('div',{className:'portal-logo'},
        h('div',{className:'brand'},'__APP_NAME_PREFIX__',h('span',null,'__APP_NAME_SUFFIX__')),
        h('div',{className:'tagline'},'__APP_TAGLINE__')
      );
    })(),
    gBox,
    appsBlock,
    _atelierBlock,
    h('div',{className:'portal-user'},
      h('span',{style:{display:'inline-flex',alignItems:'center',gap:'8px'}},iconEl('user',14),document.createTextNode(' '+((S.user&&S.user.nom)?S.user.nom:''))),
      // Rejouer la présentation du portail. Visible en permanence : la visite
      // automatique ne passe qu'une fois, et quelqu'un qui l'a fermée trop vite
      // n'a sinon aucun moyen de la retrouver.
      h('button',{className:'portal-logout portal-tour-btn',type:'button',
        title:'Revoir la présentation du portail',
        onClick:()=>{if(window.MySifaPortailTour)window.MySifaPortailTour.ouvrir();}},
        h('span',{className:'portal-tour-pastille'},'Nouveau'),
        document.createTextNode('Découvrir le portail')
      ),
      // Maquette du futur site vitrine (/website), pour la montrer en interne.
      h('button',{className:'portal-logout',type:'button',title:'Voir la maquette du site vitrine',
        onClick:()=>{window.location.href='/website';}},
        h('span',{className:'theme-ico'},iconEl('globe',16)),
        h('span',{className:'theme-label'},'Site')
      ),
      h('button',{className:'portal-logout',onClick:()=>{MySifaTheme.toggleMode();render();}},
        h('span',{className:'theme-ico'},iconEl(isLight?'sun':'moon',16)),
        h('span',{className:'theme-label'},isLight?'Mode clair':'Mode sombre')
      ),
      h('button',{className:'portal-logout',onClick:doLogout},'Déconnexion')
    )
  );
  return portalEl;
}
/* ── Volets du portail ───────────────────────────────────────────────────
   Un volet est le sous-menu qui s'ouvre au survol : sur les icônes du rail
   (il part vers la gauche, la barre est collée au bord droit) et sur les
   tuiles (il descend). Le contenu vient du serveur — /api/portail/volets, déjà
   filtré par rôle : le portail ne connaît aucun écran de SIFA, ce qui laisse
   une instance Kernse recevoir les siens sans qu'une ligne de JS ne change.
   L'ERP est l'exception, et pour une bonne raison : ses entrées dépendent de
   ce que le miroir RVGI contient réellement, et c'est /api/erp/menu qui le
   sait. Le catalogue n'en déclare que l'enveloppe. */
let _portalVolets=null;
let _portalVoletsProm=null;
function portalChargerVolets(){
  if(_portalVolets)return Promise.resolve(_portalVolets);
  if(_portalVoletsProm)return _portalVoletsProm;
  _portalVoletsProm=fetch('/api/portail/volets',{credentials:'include'})
    .then(r=>r.ok?r.json():null)
    .then(d=>{_portalVolets=(d&&d.volets)?d.volets:{rail:{},tuiles:{}};return _portalVolets;})
    .catch(()=>{_portalVoletsProm=null;return {rail:{},tuiles:{}};});
  return _portalVoletsProm;
}
/* Les compteurs affichés dans un volet sont ceux que le portail a DÉJÀ
   chargés. Le catalogue nomme une source, il ne donne jamais de nombre : un
   badge inventé est pire que pas de badge. Source inconnue = rien affiché. */
function portalVoletCompteur(source){
  if(source==='taches')return Number(S.tachesCount||0);
  if(source==='messages')return Number(S.msgUnread||0);
  if(source==='calendrier')return Number(S.calInvitCount||0);
  return 0;
}
function portalVoletItem(entree){
  const b=document.createElement('button');
  b.type='button';
  b.className='portal-vol-item';
  b.setAttribute('role','menuitem');

  const ico=document.createElement('span');
  ico.className='portal-vol-item-ico';
  ico.appendChild(iconEl(entree.icone||'chevron-right',16));
  b.appendChild(ico);

  const txt=document.createElement('span');
  txt.className='portal-vol-item-txt';
  const t=document.createElement('b');
  t.textContent=entree.label||'';
  txt.appendChild(t);
  if(entree.resume){
    const r=document.createElement('i');
    r.textContent=entree.resume;
    txt.appendChild(r);
  }
  b.appendChild(txt);

  const n=entree.compteur?portalVoletCompteur(entree.compteur):0;
  if(n>0){
    const tag=document.createElement('span');
    tag.className='portal-vol-tag';
    tag.textContent=n>99?'99+':String(n);
    b.appendChild(tag);
  }

  b.addEventListener('click',ev=>{
    ev.preventDefault();ev.stopPropagation();
    window.location.href=entree.url;
  });
  return b;
}
function portalVoletPop(volet,variante){
  const pop=document.createElement('div');
  pop.className='portal-vol-pop';
  pop.setAttribute('role','menu');
  pop.addEventListener('click',ev=>ev.stopPropagation());

  const tete=document.createElement('div');
  tete.className='portal-vol-tete';
  const ti=document.createElement('span');
  ti.className='portal-vol-tete-ico';
  ti.appendChild(iconEl(volet.icone||'grid',15));
  tete.appendChild(ti);
  const tt=document.createElement('span');
  const tb=document.createElement('b');
  tb.textContent=volet.titre||'';
  tt.appendChild(tb);
  if(volet.resume){
    const ts=document.createElement('i');
    ts.textContent=volet.resume;
    tt.appendChild(ts);
  }
  tete.appendChild(tt);
  pop.appendChild(tete);

  const corps=document.createElement('div');
  corps.className='portal-vol-corps';
  pop.appendChild(corps);
  portalVoletRemplirCorps(corps,volet);
  // Au-delà de six entrées réparties en plusieurs groupes : deux colonnes, un
  // groupe par colonne — jamais un groupe coupé en deux.
  const nbEntrees=(volet.groupes||[]).reduce((n,g)=>n+g.entrees.length,0);
  if(nbEntrees>=6&&(volet.groupes||[]).length>1){
    pop.classList.add('portal-vol-pop--large');
    corps.classList.add('portal-vol-corps--2col');
  }else if(nbEntrees>10){
    // Un seul groupe, mais très long (le menu ERP d'un superadmin) : les
    // entrées coulent sur deux colonnes plutôt que de faire défiler.
    pop.classList.add('portal-vol-pop--large');
    corps.classList.add('portal-vol-corps--colonnes');
  }

  if(volet.pied&&volet.pied.url){
    const sep=document.createElement('div');
    sep.className='portal-vol-sep';
    pop.appendChild(sep);
    const pied=document.createElement('button');
    pied.type='button';
    pied.className='portal-vol-pied';
    pied.setAttribute('role','menuitem');
    pied.appendChild(iconEl('external',15));
    pied.appendChild(document.createTextNode(volet.pied.label||'Ouvrir'));
    pied.addEventListener('click',ev=>{
      ev.preventDefault();ev.stopPropagation();
      window.location.href=volet.pied.url;
    });
    pop.appendChild(pied);
  }
  return pop;
}
function portalVoletRemplirCorps(corps,volet){
  corps.textContent='';
  (volet.groupes||[]).forEach(g=>{
    if(!g.entrees||!g.entrees.length)return;
    const bloc=document.createElement('div');
    bloc.className='portal-vol-bloc';
    const t=document.createElement('div');
    t.className='portal-vol-groupe';
    t.textContent=g.titre||'';
    bloc.appendChild(t);
    g.entrees.forEach(e=>bloc.appendChild(portalVoletItem(e)));
    corps.appendChild(bloc);
  });
}
/* Le volet ERP est rempli au premier survol seulement : le portail ne paie
   rien pour un volet que personne n'ouvre, et un miroir absent laisse une
   phrase plutôt qu'un volet vide. */
function portalVoletErpBrancher(wrap,pop,volet){
  const corps=pop.querySelector('.portal-vol-corps');
  let charge=false;
  const remplir=async()=>{
    if(charge)return;charge=true;
    corps.textContent='';
    const attente=document.createElement('div');
    attente.className='portal-vol-vide';
    attente.textContent='Chargement…';
    corps.appendChild(attente);
    let m={tdb:[],ecrans:[]};
    try{
      const r=await fetch('/api/erp/menu',{credentials:'include'});
      if(!r.ok)throw new Error('menu indisponible');
      m=(await r.json()).menu||m;
    }catch(e){
      corps.textContent='';
      const ko=document.createElement('div');
      ko.className='portal-vol-vide';
      ko.textContent='Menu ERP indisponible.';
      corps.appendChild(ko);
      charge=false;   // un échec réseau ne doit pas figer le volet
      return;
    }
    const groupes=[];
    if((m.tdb||[]).length){
      groupes.push({titre:'Tableaux de bord',entrees:(m.tdb||[]).map(t=>({
        cle:'erp_'+t.cle,label:t.label,url:'/erp#/'+t.cle,icone:'trending-up'}))});
    }
    if((m.ecrans||[]).length){
      groupes.push({titre:'Mes écrans RVGI',entrees:(m.ecrans||[]).map(e=>({
        cle:'erp_'+e.cle,label:e.label,resume:e.resume||'',url:'/erp#/'+e.cle,icone:'grid'}))});
    }
    portalVoletRemplirCorps(corps,{groupes:groupes,titre:volet.titre});
  };
  wrap.addEventListener('mouseenter',remplir);
  wrap.addEventListener('focusin',remplir);
}
/* Placement du panneau flottant. Deux règles, dans cet ordre :
   1. le panneau ne sort jamais de la fenêtre — il se pose sous le déclencheur
      s'il y a la place, au-dessus sinon, et se recale toujours horizontalement ;
   2. il ne défile pas si on peut l'éviter — au-delà de six entrées il passe en
      deux colonnes, ce qui divise sa hauteur par deux.
   C'est la réponse au défaut de la première version : un volet ancré à sa tuile
   héritait de la position de la tuile, et une tuile en bas de page ouvrait un
   menu dont la fin était hors de l'écran, sans moyen d'y accéder. */
function portalVoletPlacer(dec,pop){
  const M=12;                       // marge minimale avec les bords
  const ECART=8;                    // écart entre le déclencheur et le panneau
  const vw=window.innerWidth, vh=window.innerHeight;
  const d=dec.getBoundingClientRect();

  pop.style.maxHeight=Math.round(vh-2*M)+'px';
  const p=pop.getBoundingClientRect();   // mesuré panneau visible, donc réel
  const rail=dec.classList.contains('portal-vol--rail');
  let l,t;
  if(rail){
    // Barre d'icônes : le panneau part vers la gauche, aligné sur le bouton.
    l=d.left-p.width-ECART;
    if(l<M)l=Math.min(d.right+ECART,vw-p.width-M);
    t=d.top-6;
  }else{
    // Tuile : dessous si la place suffit, sinon dessus, sinon au plus haut —
    // dans tous les cas le panneau reste entier.
    l=d.left+d.width/2-p.width/2;
    const dessous=vh-d.bottom-ECART-M;
    const dessus=d.top-ECART-M;
    if(p.height<=dessous)t=d.bottom+ECART;
    else if(p.height<=dessus)t=d.top-ECART-p.height;
    else{
      // Ni dessous ni dessus : à côté de la tuile plutôt que par-dessus —
      // un volet qui recouvre sa tuile empêche de cliquer dessus (retour du
      // 23/10 sur MyTools). En dernier recours seulement, au plus haut.
      t=d.top+d.height/2-p.height/2;
      if(vw-d.right-ECART-M>=p.width)l=d.right+ECART;
      else if(d.left-ECART-M>=p.width)l=d.left-ECART-p.width;
      else t=M;
    }
  }
  pop.style.left=Math.round(Math.max(M,Math.min(l,vw-p.width-M)))+'px';
  pop.style.top=Math.round(Math.max(M,Math.min(t,vh-p.height-M)))+'px';
}

/* Survol : l'ouverture attend un court instant (on ne déclenche pas un volet
   en traversant la barre), la fermeture aussi (on a le temps d'aller du bouton
   au volet en passant par le vide). C'était le reproche fait au :hover pur :
   le menu se refermait avant qu'on l'atteigne. */
const PORTAL_VOL_OUVRIR=110;
const PORTAL_VOL_FERMER=380;
function portalVoletBrancherSurvol(wrap,pop){
  // Le panneau est sorti de son déclencheur : les tuiles portent un `transform`
  // au survol, et un enfant en position fixe s'ancrerait sur elles plutôt que
  // sur la fenêtre.
  if(pop.parentNode!==document.body)document.body.appendChild(pop);
  let tOuvrir=null,tFermer=null;
  const annuler=()=>{if(tOuvrir){clearTimeout(tOuvrir);tOuvrir=null;}
                     if(tFermer){clearTimeout(tFermer);tFermer=null;}};
  // Le volet est ancré à son déclencheur : il suit la page quand elle défile,
  // mais sa hauteur et son sens d'ouverture ont été calculés pour la position
  // d'avant. Sans ce recalcul, un défilement de quelques crans suffit à faire
  // sortir la fin de la liste sous le bord de l'écran — l'entrée est là, on la
  // voit, et elle n'est plus cliquable.
  const replacer=()=>{
    if(!pop.classList.contains('ouvert'))return;
    const r=wrap.getBoundingClientRect();
    // Déclencheur sorti de l'écran : le volet n'a plus d'ancrage visible.
    if(r.bottom<0||r.top>window.innerHeight){fermerNet();return;}
    portalVoletPlacer(wrap,pop);
  };
  const ecouter=(actif)=>{
    const m=actif?'addEventListener':'removeEventListener';
    window[m]('scroll',replacer,true);
    window[m]('resize',replacer);
  };
  const fermerNet=()=>{annuler();wrap.classList.remove('ouvert');
                       pop.classList.remove('ouvert');ecouter(false);};
  const ouvrir=(immediat)=>{
    annuler();
    const faire=()=>{
      tOuvrir=null;
      document.querySelectorAll('.portal-vol.ouvert').forEach(n=>{
        if(n!==wrap&&n._portalVoletFermer)n._portalVoletFermer();
        else if(n!==wrap)n.classList.remove('ouvert');
      });
      wrap.classList.add('ouvert');
      pop.classList.add('ouvert');
      portalVoletPlacer(wrap,pop);
      ecouter(true);
    };
    if(immediat)faire();else tOuvrir=setTimeout(faire,PORTAL_VOL_OUVRIR);
  };
  const fermer=()=>{
    annuler();
    tFermer=setTimeout(fermerNet,PORTAL_VOL_FERMER);
  };
  wrap.addEventListener('mouseenter',()=>ouvrir(false));
  wrap.addEventListener('mouseleave',fermer);
  // Le volet est un enfant du conteneur : y entrer annule la fermeture en
  // cours, y compris quand le curseur a coupé par un coin.
  pop.addEventListener('mouseenter',annuler);
  pop.addEventListener('mouseleave',fermer);
  wrap.addEventListener('focusin',()=>ouvrir(true));
  wrap.addEventListener('focusout',ev=>{
    if(!wrap.contains(ev.relatedTarget))fermer();
  });
  wrap._portalVoletOuvrir=()=>ouvrir(true);
  wrap._portalVoletFermer=fermerNet;
}
function portalVoletChevron(tile){
  const b=document.createElement('button');
  b.type='button';
  b.className='portal-app-chev';
  b.title='Raccourcis du module';
  b.setAttribute('aria-label','Raccourcis du module');
  b.appendChild(iconEl('chevron-down',15));
  b.addEventListener('pointerdown',ev=>ev.stopPropagation());
  b.addEventListener('click',ev=>{
    ev.preventDefault();ev.stopPropagation();
    const ouvert=tile.classList.contains('ouvert');
    document.querySelectorAll('.portal-vol.ouvert').forEach(n=>{
      if(n._portalVoletFermer)n._portalVoletFermer();else n.classList.remove('ouvert');
    });
    if(!ouvert&&tile._portalVoletOuvrir)tile._portalVoletOuvrir();
  });
  return b;
}
let _portalFavFile=Promise.resolve(), _portalFavDernier=0;
async function savePortalAppsFavoris(ids){
  // Deux touchers rapprochés : enregistrés dans l'ordre, et seule la réponse du
  // dernier redessine, sinon la précédente rétablirait un état déjà dépassé.
  const n=++_portalFavDernier;
  const envoi=_portalFavFile.then(()=>api('/api/auth/me',{method:'PUT',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({portal_apps_favoris:ids})}));
  _portalFavFile=envoi.catch(()=>{});
  try{
    await envoi;
    if(n!==_portalFavDernier)return;
    S.user={...S.user,portal_apps_favoris:ids};
    render();
  }catch(e){toast(e.message||'Enregistrement impossible','danger');}
}
function portalVoletEtoile(tile,id){
  const fav=(S.user&&Array.isArray(S.user.portal_apps_favoris))?S.user.portal_apps_favoris:[];
  const actif=fav.indexOf(id)!==-1;
  const b=document.createElement('button');
  b.type='button';
  b.className='portal-app-star'+(actif?' on':'');
  b.title=actif?'Retirer des favoris':'Épingler aux favoris';
  b.setAttribute('aria-label',b.title);
  b.innerHTML='<svg width="15" height="15" viewBox="0 0 24 24" fill="'+(actif?'currentColor':'none')+
    '" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" aria-hidden="true">'+
    '<path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9Z"/></svg>';
  b.addEventListener('pointerdown',ev=>ev.stopPropagation());
  b.addEventListener('click',ev=>{
    ev.preventDefault();ev.stopPropagation();
    const cur=(S.user&&Array.isArray(S.user.portal_apps_favoris))?S.user.portal_apps_favoris.slice():[];
    const i=cur.indexOf(id);
    if(i===-1)cur.push(id);else cur.splice(i,1);
    savePortalAppsFavoris(cur);
  });
  return b;
}
/* L'ordre enregistré est celui des deux rangées, favoris d'abord, dans l'ordre
   du DOM. C'est aussi celui que `portalOrderTileSpecs` relira au rendu
   suivant : une tuile dépinglée revient donc là où elle était. */
function portalOrdreComplet(){
  const out=[];
  document.querySelectorAll('.portal-apps--reorderable .portal-app').forEach(n=>{
    if(n.classList.contains('portal-app--placeholder'))return;
    const id=n.getAttribute('data-portal-id');
    if(id&&out.indexOf(id)===-1)out.push(id);
  });
  return out;
}
function portalAttacherVolets(){
  // Les panneaux vivent dans <body>, hors de l'arbre que `render()` remplace :
  // sans ce ménage, chaque rendu en laisserait une copie derrière lui.
  document.querySelectorAll('body > .portal-vol-pop').forEach(n=>n.remove());
  // Étoiles : elles ne dépendent pas du catalogue, elles sont posées tout de
  // suite. Un module sans volet reste épinglable.
  document.querySelectorAll('.portal-apps .portal-app[data-portal-id]').forEach(tile=>{
    if(tile.querySelector(':scope > .portal-app-star'))return;
    tile.appendChild(portalVoletEtoile(tile,tile.getAttribute('data-portal-id')));
  });
  portalChargerVolets().then(volets=>{
    const rail=volets.rail||{};
    document.querySelectorAll('.portal-settings-corner[data-volet]').forEach(btn=>{
      const v=rail[btn.getAttribute('data-volet')];
      if(!v)return;
      if(btn.parentNode&&btn.parentNode.classList&&btn.parentNode.classList.contains('portal-vol'))return;
      const wrap=document.createElement('div');
      wrap.className='portal-vol portal-vol--rail';
      btn.parentNode.insertBefore(wrap,btn);
      wrap.appendChild(btn);
      const pop=portalVoletPop(v,v.cle);
      wrap.appendChild(pop);
      portalVoletBrancherSurvol(wrap,pop);
      if(v.source==='erp')portalVoletErpBrancher(wrap,pop,v);
    });
    const tuiles=volets.tuiles||{};
    document.querySelectorAll('.portal-apps .portal-app[data-portal-id]').forEach(tile=>{
      const v=tuiles[tile.getAttribute('data-portal-id')];
      if(!v)return;
      if(tile.querySelector(':scope > .portal-vol-pop'))return;
      tile.classList.add('portal-vol','portal-vol--tuile');
      tile.appendChild(portalVoletChevron(tile));
      const popTuile=portalVoletPop(v,tile.getAttribute('data-portal-id'));
      tile.appendChild(popTuile);
      portalVoletBrancherSurvol(tile,popTuile);
    });
  });
}

// ── Téléphone : boutons des tableaux de bord à droite du « Bonjour » ──────
// Demande du 08/11/2026 : gagner la ligne de boutons sous « Mes tableaux de
// bord ». Le portail reconstruit son en-tête à chaque rendu : y déplacer les
// vrais boutons les détruirait. On y pose des copies qui cliquent l'original,
// resté dans #mysifa-accueil (hors de l'écran). Une copie n'existe que si son
// original est affiché, et seulement colonne repliée : « tableau » (déplier)
// et le guide. Dépliée, la colonne cache l'accueil et garde ses boutons.
const _TDB_TEL=window.matchMedia('(max-width:899px)');
function portalTdbBoutons(){
  const hdr=document.querySelector('.portal-mobile-header');
  // Seulement colonne repliée : dépliée, elle remplace l'accueil (Bonjour
  // compris) et ses boutons doivent rester chez elle, « Revenir aux
  // applications » en tête.
  const tete=document.querySelector('#mysifa-accueil.repliee .mac-tete');
  if(!_TDB_TEL.matches||!hdr||!tete){
    document.body.classList.remove('portal-tdb-deplaces');
    document.querySelectorAll('.portal-tdb-btns').forEach(e=>e.remove());
    return;
  }
  document.body.classList.add('portal-tdb-deplaces');
  let box=hdr.querySelector('.portal-tdb-btns');
  if(!box){box=document.createElement('div');box.className='portal-tdb-btns';hdr.appendChild(box);}
  const origs=[tete.querySelector('.mac-repli'),tete.querySelector('.mac-guide > *'),tete.querySelector('.mac-perso')]
    .filter(o=>o&&getComputedStyle(o).display!=='none');
  const sig=origs.map(o=>o.outerHTML).join('|');
  if(box._sig===sig)return;
  box._sig=sig;
  box.textContent='';
  origs.forEach(o=>{
    const c=o.cloneNode(true);
    c.removeAttribute('id');
    c.removeAttribute('onclick');
    c.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();o.click();});
    box.appendChild(c);
  });
}
(function(){
  if(location.pathname!=='/')return;
  let prevu=null;
  const planifier=()=>{clearTimeout(prevu);prevu=setTimeout(portalTdbBoutons,40);};
  try{
    new MutationObserver(planifier).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['class']});
  }catch(e){}
  if(_TDB_TEL.addEventListener)_TDB_TEL.addEventListener('change',planifier);
  planifier();
})();
"""
