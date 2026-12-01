"""MyRH — écran Employés et Archives : liste + fiche (CSS et JS).

Remplace le grand tableau de l'Outil RH par une vue maître-détail :
- à gauche, la liste des employés (recherche, filtres, avancement du dossier) ;
- à droite, la fiche de l'employé choisi : identité, compte MySifa, contrat,
  formations et documents administratifs (cellules de compta_rh_outil_assets.py),
  actions Désactiver le compte, Archiver, Restaurer.
Vue Archives : même écran sur les employés sortis (date et motif de sortie).
Import des employés actuels : comptes MySifa actifs pas encore suivis.

Concaténé après les autres assets de l'Outil RH (app/web/compta_assets.py).
API : app/routers/rh_outil.py (suivi), app/routers/rh_outil_comptes.py
(import, compte, archives). Adresse : static/myrh_url.js.
"""

MYRH_EMPLOYES_CSS = r"""
/* MyRH — Employés : liste + fiche */
.rhe-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin-bottom:14px}
.rhe-kpi{display:flex;flex-direction:column;align-items:flex-start;gap:2px;text-align:left;background:var(--card);border:1px solid var(--border);border-radius:12px;padding:12px 14px;cursor:pointer;font-family:inherit;color:var(--text);transition:border-color .15s,background-color .15s}
.rhe-kpi:hover{border-color:var(--accent)}
.rhe-kpi.on{border-color:var(--accent);background:var(--accent-bg)}
.rhe-kpi[disabled]{cursor:default}
.rhe-kpi[disabled]:hover{border-color:var(--border)}
.rhe-kpi-v{font-size:22px;font-weight:700;line-height:1.1;font-variant-numeric:tabular-nums}
.rhe-kpi-l{font-size:11px;font-weight:600;color:var(--muted)}
.rhe-kpi.warn .rhe-kpi-v{color:var(--warn)}
.rhe-kpi.danger .rhe-kpi-v{color:var(--danger)}
.rhe-kpi.zero .rhe-kpi-v{color:var(--muted)}

.rhe-banner{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:12px 14px;margin-bottom:14px;border-radius:12px;border:1px solid var(--accent);background:var(--accent-bg);color:var(--text);font-size:13px}
.rhe-banner b{color:var(--accent)}
.rhe-banner .rho-btn{margin-left:auto}

.rhe-split{display:grid;grid-template-columns:minmax(280px,340px) minmax(0,1fr);gap:14px;align-items:start}
.rhe-pane{background:var(--card);border:1px solid var(--border);border-radius:12px;overflow:hidden}
.rhe-list-pane{position:sticky;top:14px;display:flex;flex-direction:column;max-height:calc(100vh - 40px)}
.rhe-list-head{padding:12px;border-bottom:1px solid var(--border);display:flex;flex-direction:column;gap:8px}
.rhe-search{position:relative}
.rhe-search span{position:absolute;left:11px;top:50%;transform:translateY(-50%);color:var(--muted);pointer-events:none}
.rhe-search input{width:100%;box-sizing:border-box;background:var(--card);border:1px solid var(--border);border-radius:10px;padding:9px 12px 9px 34px;color:var(--text);font-size:13px;font-family:inherit;outline:none;transition:border-color .15s,box-shadow .15s}
.rhe-search input:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-bg)}
.rhe-seg{display:flex;gap:3px;padding:3px;background:var(--bg);border:1px solid var(--border);border-radius:10px}
.rhe-seg button{flex:1;border:1px solid transparent;border-radius:7px;padding:5px 6px;font-size:11px;font-weight:700;font-family:inherit;cursor:pointer;background:var(--bg);color:var(--text2);white-space:nowrap;transition:background-color .15s,border-color .15s,color .15s}
.rhe-seg button:hover{color:var(--accent)}
.rhe-seg button.on{background:var(--card);border-color:var(--accent);color:var(--accent)}
.rhe-list-count{font-size:11px;font-weight:600;color:var(--muted);display:flex;justify-content:space-between;align-items:center}
.rhe-list-count button{border:none;background:var(--bg);color:var(--accent);font-family:inherit;font-size:11px;font-weight:700;cursor:pointer;padding:2px 8px;border-radius:6px}
.rhe-list{overflow-y:auto;flex:1;padding:6px}
.rhe-row{display:flex;align-items:center;gap:10px;width:100%;text-align:left;border:1px solid transparent;background:var(--card);border-radius:10px;padding:9px 10px;cursor:pointer;font-family:inherit;color:var(--text);transition:background-color .15s,border-color .15s}
.rhe-row:hover{background:var(--bg)}
.rhe-row.on{background:var(--accent-bg);border-color:var(--accent)}
.rhe-row:focus-visible{outline:none;border-color:var(--accent)}
.rhe-row-txt{flex:1;min-width:0}
.rhe-row-nom{font-size:13px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rhe-row-sub{font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rhe-row.off .rhe-row-nom{color:var(--muted)}
.rhe-row.off .rho-avatar{background:var(--bg);color:var(--muted)}
.rhe-row-side{display:flex;flex-direction:column;align-items:flex-end;gap:4px;flex-shrink:0}
.rhe-pct{font-size:11px;font-weight:700;color:var(--muted);font-variant-numeric:tabular-nums}
.rhe-pct.ok{color:var(--success)}
.rhe-bar{width:52px;height:4px;border-radius:4px;background:var(--border);overflow:hidden}
.rhe-bar i{display:block;height:100%;background:var(--warn);border-radius:4px}
.rhe-bar.ok i{background:var(--success)}
.rhe-flag{width:7px;height:7px;border-radius:50%;background:var(--danger);display:inline-block}
.rhe-flag.warn{background:var(--warn)}

/* Fiche */
.rhe-fiche{padding:0}
.rhe-fiche-head{display:flex;gap:16px;align-items:flex-start;flex-wrap:wrap;padding:20px 22px;border-bottom:1px solid var(--border)}
.rhe-fiche-av{width:56px;height:56px;border-radius:50%;background:var(--accent-bg);color:var(--accent);display:flex;align-items:center;justify-content:center;font-size:19px;font-weight:700;flex-shrink:0}
.rhe-fiche-av.off{background:var(--bg);color:var(--muted)}
.rhe-fiche-id{flex:1;min-width:220px}
.rhe-fiche-nom{font-size:19px;font-weight:700;color:var(--text);display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.rhe-fiche-meta{display:flex;flex-wrap:wrap;align-items:center;gap:6px 14px;margin-top:4px;font-size:12px;color:var(--muted)}
.rhe-fiche-meta .rho-arrivee{margin-top:0;font-size:12px}
.rhe-fiche-meta a{color:var(--muted);text-decoration:none}
.rhe-fiche-meta a:hover{color:var(--accent)}
.rhe-fiche-org{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:10px}
.rhe-fiche-org .rho-contrat,.rhe-fiche-org .rho-postes{margin:0}
.rhe-chip{display:inline-flex;align-items:center;gap:5px;font-size:11px;font-weight:700;border-radius:20px;padding:3px 10px;white-space:nowrap}
.rhe-chip.svc{color:var(--text2);background:var(--bg);border:1px solid var(--border)}
.rhe-chip.off{color:var(--danger);background:color-mix(in srgb,var(--danger) 12%,transparent)}
.rhe-chip.arch{color:var(--muted);background:var(--bg);border:1px solid var(--border)}
.rhe-actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.rhe-actions .rho-btn{background:var(--bg)}
.rhe-actions .rho-btn.danger:hover{color:var(--danger);border-color:var(--danger);background:color-mix(in srgb,var(--danger) 10%,transparent)}
.rhe-actions .rho-btn.accent{background:var(--accent)}
.rhe-actions .rho-del{padding:8px 9px}
.rhe-sortie{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:0 22px;margin-top:16px;padding:10px 14px;border-radius:10px;background:var(--bg);border:1px solid var(--border);font-size:12.5px;color:var(--text2)}
.rhe-sortie b{color:var(--text)}
.rhe-prog{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px;padding:16px 22px;border-bottom:1px solid var(--border);align-items:center}
.rhe-prog-it{display:flex;flex-direction:column;gap:6px}
.rhe-prog-l{display:flex;justify-content:space-between;font-size:11px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.5px}
.rhe-prog-l span:last-child{color:var(--text);font-variant-numeric:tabular-nums;text-transform:none;letter-spacing:0}
.rhe-prog .rhe-bar{width:100%;height:6px}
.rhe-prog-st{justify-self:end}
.rhe-sections{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:0}
.rhe-sec{padding:18px 22px;border-right:1px solid var(--border)}
.rhe-sec:last-child{border-right:none}
.rhe-sec-t{font-size:11px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;margin:0 0 12px;display:flex;align-items:center;gap:6px}
.rhe-sec .rho-items{min-width:0;gap:8px}
.rhe-sec .rho-item-lbl{font-size:13px}
.rhe-vide{padding:60px 20px;text-align:center;color:var(--muted);font-size:13px}
.rhe-vide b{display:block;color:var(--text);font-size:15px;margin-bottom:6px}
.rhe-back{display:none}

/* Élément : modifier l'intitulé */
.rho-item-ed{border:none;background:transparent;color:var(--muted);cursor:pointer;padding:2px 4px;border-radius:5px;opacity:0;display:inline-flex;transition:opacity .15s,color .15s}
.rho-item:hover .rho-item-ed,.rho-item-ed:focus-visible{opacity:1}
.rho-item-ed:hover{color:var(--accent);background:var(--accent-bg)}
@media (hover:none){.rho-item-ed{opacity:1}}
.rho-opt.creer{border-style:dashed;color:var(--accent)}

/* Import des employés actuels */
.rhe-imp-row{display:flex;align-items:center;gap:10px;padding:8px 10px;border:1px solid var(--border);border-radius:9px;background:var(--bg);cursor:pointer}
.rhe-imp-row:hover{border-color:var(--accent)}
.rhe-imp-row .rho-avatar{width:28px;height:28px;font-size:11px}
.rhe-imp-tools{display:flex;justify-content:space-between;align-items:center;margin:-2px 0 8px;font-size:12px;color:var(--muted)}
.rhe-imp-tools button{border:1px solid var(--border);background:var(--bg);color:var(--text2);font-family:inherit;font-size:11px;font-weight:700;border-radius:7px;padding:4px 9px;cursor:pointer}
.rhe-imp-tools button:hover{border-color:var(--accent);color:var(--accent)}
.rhe-check{display:flex;align-items:flex-start;gap:9px;margin-top:12px;font-size:13px;color:var(--text);cursor:pointer;line-height:1.4}
.rhe-check .rho-sub{display:block;margin-top:2px}

@media (max-width:1000px){
  .rhe-split{grid-template-columns:1fr}
  .rhe-list-pane{position:static;max-height:none}
  .rhe-split.sel .rhe-list-pane{display:none}
  .rhe-split:not(.sel) .rhe-fiche-pane{display:none}
  .rhe-back{display:inline-flex;margin-bottom:10px}
  .rhe-sec{border-right:none;border-bottom:1px solid var(--border)}
  .rhe-sec:last-child{border-bottom:none}
}
@media (max-width:600px){
  .rhe-kpis{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
  .rhe-kpi{padding:9px 11px}
  .rhe-kpi-v{font-size:18px}
  .rho-bar .rho-select{flex:1 1 140px;max-width:none}
  .rhe-kpi:first-child{grid-column:1 / -1;flex-direction:row;align-items:baseline;gap:8px}
  .rhe-fiche-head,.rhe-prog,.rhe-sec{padding-left:16px;padding-right:16px}
}
"""

MYRH_EMPLOYES_JS = r"""
// ══════════════════════════════════════════════════════════════════
// ── MyRH : Employés et Archives (liste + fiche) ───────────────────
// ══════════════════════════════════════════════════════════════════

// Avancement d'un dossier : éléments et justificatifs reçus / attendus.
function rheAvancement(m){
  let tot=0,ok=0;
  RH_OUTIL_LISTES.forEach(L=>(m[L.cle]||[]).forEach(x=>{
    tot++;if(rhOutilRecu(x))ok++;
    (x.justificatifs||[]).forEach(j=>{tot++;if(rhOutilRecu(j))ok++;});
  }));
  return {tot,ok,pct:tot?Math.round(ok*100/tot):0};
}
function rheListeAvancement(m,L){
  const it=m[L.cle]||[];
  return {tot:it.length,ok:it.filter(x=>rhOutilRecu(x)&&(x.justificatifs||[]).every(rhOutilRecu)).length};
}
function rheBarre(ok,tot){
  const p=tot?Math.round(ok*100/tot):0;
  const b=h('div',{className:'rhe-bar'+(tot&&ok===tot?' ok':'')},h('i'));
  b.firstChild.style.width=p+'%';
  return b;
}
function rheArchives(){return S.rhOnglet==='archives';}
function rheListe(){return (rheArchives()?S.rhOutilArchives:S.rhOutilMembres)||[];}
function rheSousTitre(m){
  return [m.service_label,(m.postes||[]).map(p=>p.libelle).join(', ')].filter(Boolean).join(' · ')||m.email||'';
}

// Filtres de la liste active, dans l'ordre : compte, dossier, service, contrat.
function rheFiltrer(list){
  if(rheArchives())return list;
  const fs=S.rhOutilFiltreService||'',fc=S.rhOutilFiltreContrat||'',fd=S.rhOutilFiltre||'tous',cp=S.rhCompte||'';
  return list.filter(m=>(!fs||m.service===fs)
    &&(!fc||(fc.startsWith('_')?rhOutilEtatContrat(m).cle===fc:m.contrat_type===fc))
    &&(fd==='tous'||rhOutilComplet(m)===(fd==='complet'))
    &&(!cp||(cp==='desactive'?!m.actif:!!m.actif)));
}
function rheRecherche(list){
  const q=rhOutilNorm(S.rhRecherche||'');
  if(!q)return list;
  return list.filter(m=>rhOutilNorm([m.nom,m.email,m.service_label,(m.postes||[]).map(p=>p.libelle).join(' '),m.motif_sortie].join(' ')).includes(q));
}
function rheChoisir(id){set({rhSel:id==null?null:String(id)});}

// ── Bandeau d'indicateurs (cliquables : chacun pose son filtre) ──
function rheKpis(list){
  const incomplets=list.filter(m=>!rhOutilComplet(m)).length;
  const proches=list.filter(m=>rhOutilEtatContrat(m).cle==='_proche').length;
  const vides=list.filter(m=>!m.contrat_type).length;
  const off=list.filter(m=>!m.actif).length;
  const tuile=(v,l,actif,ton,poser)=>h('button',{type:'button',className:'rhe-kpi'+(actif?' on':'')+(v?(ton?' '+ton:''):' zero'),
    'aria-pressed':String(!!actif),onClick:poser},
    h('span',{className:'rhe-kpi-v'},String(v)),h('span',{className:'rhe-kpi-l'},l));
  const fd=S.rhOutilFiltre||'tous',fc=S.rhOutilFiltreContrat||'',cp=S.rhCompte||'';
  const aucun=fd==='tous'&&!fc&&!cp&&!S.rhOutilFiltreService;
  // Widget d'accueil (app/services/blocs_registre.py) : totaux sur toute la
  // liste active, jamais sur la vue filtrée. Même calcul dans
  // static/mysifa_blocs_sources.js et app/services/accueil_releves.py.
  return h('div',{className:'rhe-kpis','data-bloc':'compta.rh.contrats',
      'data-bloc-valeur-fin-proche':String(proches),'data-bloc-valeur-a-renseigner':String(vides),
      'data-bloc-valeur-incomplets':String(incomplets)},
    tuile(list.length,'Employés suivis',aucun,'',()=>set({rhOutilFiltre:'tous',rhOutilFiltreContrat:'',rhCompte:'',rhOutilFiltreService:''})),
    tuile(incomplets,'Dossiers incomplets',fd==='incomplet','warn',()=>set({rhOutilFiltre:fd==='incomplet'?'tous':'incomplet'})),
    tuile(proches,'Fins de contrat proches',fc==='_proche','danger',()=>set({rhOutilFiltreContrat:fc==='_proche'?'':'_proche'})),
    tuile(vides,'Contrats à renseigner',fc==='_vide','warn',()=>set({rhOutilFiltreContrat:fc==='_vide'?'':'_vide'})),
    tuile(off,'Comptes désactivés',cp==='desactive','danger',()=>set({rhCompte:cp==='desactive'?'':'desactive'}))
  );
}

// ── Liste (gauche) ──
function rheListePane(vis,sel){
  const archives=rheArchives();
  const listEl=h('div',{className:'rhe-list',role:'listbox','aria-label':archives?'Employés archivés':'Employés'});
  const compteEl=h('div',{className:'rhe-list-count'});
  let rendus=[];
  // Repeint la liste seule : la recherche garde son focus.
  const peindre=()=>{
    rendus=rheRecherche(vis);
    const filtres=!archives&&((S.rhOutilFiltre||'tous')!=='tous'||S.rhOutilFiltreContrat||S.rhOutilFiltreService||S.rhCompte);
    compteEl.replaceChildren(...[
      h('span',null,rendus.length+(rendus.length===rheListe().length?'':' sur '+rheListe().length)+' employé'+(rendus.length>1?'s':'')),
      filtres?h('button',{type:'button',onClick:()=>set({rhOutilFiltre:'tous',rhOutilFiltreContrat:'',rhCompte:'',rhOutilFiltreService:''})},'Effacer les filtres'):null].filter(Boolean));
    listEl.replaceChildren(...(rendus.length?rendus.map(m=>{
      const av=rheAvancement(m);
      const proche=!archives&&rhOutilEtatContrat(m).cle==='_proche';
      return h('button',{type:'button',role:'option','aria-selected':String(sel&&sel.id===m.id),
          className:'rhe-row'+(sel&&sel.id===m.id?' on':'')+(m.actif?'':' off'),'data-rhe-id':String(m.id),
          onClick:()=>rheChoisir(m.id)},
        h('div',{className:'rho-avatar','aria-hidden':'true'},rhOutilInitiales(m.nom)),
        h('div',{className:'rhe-row-txt'},
          h('div',{className:'rhe-row-nom'},m.nom||'—'),
          h('div',{className:'rhe-row-sub'},archives
            ?'Sorti le '+(rhOutilJourFr(m.date_sortie)||'—')+(m.motif_sortie?' · '+m.motif_sortie:'')
            :(m.actif?'':'Compte désactivé · ')+rheSousTitre(m))),
        h('div',{className:'rhe-row-side'},
          h('span',{className:'rhe-pct'+(av.tot&&av.ok===av.tot?' ok':'')},
            proche?h('span',{className:'rhe-flag',title:'Fin de contrat proche ou dépassée',style:{marginRight:'5px'}}):null,
            av.tot?av.pct+' %':'—'),
          rheBarre(av.ok,av.tot)));
    }):[h('div',{className:'rho-empty'},S.rhRecherche?'Aucun résultat pour « '+S.rhRecherche+' ».'
        :archives?'Aucun employé archivé.':'Aucun employé ne correspond aux filtres.')]));
  };
  const search=h('input',{type:'search',id:'rhe-recherche',placeholder:'Rechercher (nom, email, service, poste)…',
    'aria-label':'Rechercher un employé',...RHO_NO_AUTOFILL});
  search.value=S.rhRecherche||'';
  search.addEventListener('input',()=>{S.rhRecherche=search.value;peindre();});
  search.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&search.value){e.preventDefault();search.value='';S.rhRecherche='';peindre();return;}
    if(e.key!=='ArrowDown'&&e.key!=='ArrowUp'&&e.key!=='Enter')return;
    e.preventDefault();if(!rendus.length)return;
    const i=rendus.findIndex(m=>sel&&m.id===sel.id);
    const j=e.key==='Enter'?Math.max(0,i):e.key==='ArrowDown'?Math.min(rendus.length-1,i+1):Math.max(0,i-1);
    rheChoisir(rendus[j].id);
  });
  const fd=S.rhOutilFiltre||'tous';
  const seg=archives?null:h('div',{className:'rhe-seg',role:'group','aria-label':'Dossier'},
    ...RHO_FILTRES.map(f=>h('button',{type:'button',className:fd===f.cle?'on':'','aria-pressed':String(fd===f.cle),
      onClick:()=>set({rhOutilFiltre:f.cle})},f.cle==='tous'?'Tous':f.cle==='complet'?'Complets':'Incomplets')));
  peindre();
  return h('div',{className:'rhe-pane rhe-list-pane'},
    h('div',{className:'rhe-list-head'},h('div',{className:'rhe-search'},iconEl('search',14),search),seg,compteEl),
    listEl);
}

// ── Fiche (droite) ──
function rheFiche(m){
  const archives=!!m.archive_le;
  const peut=!!S.rhPeutComptes;
  const moi=S.user&&String(S.user.id)===String(m.user_id);
  const actions=[];
  if(archives){
    actions.push(h('button',{type:'button',className:'rho-btn accent',onClick:()=>rheRestaurer(m)},iconEl('rotate-ccw',13),'Restaurer'));
  }else{
    if(peut&&!moi)actions.push(m.actif
      ?h('button',{type:'button',className:'rho-btn danger',title:'Le compte ne pourra plus se connecter',onClick:()=>rheCompte(m,false)},iconEl('user-x',13),'Désactiver le compte')
      :h('button',{type:'button',className:'rho-btn',onClick:()=>rheCompte(m,true)},iconEl('user-check',13),'Réactiver le compte'));
    actions.push(h('button',{type:'button',className:'rho-btn',title:'L’employé quitte l’entreprise',onClick:()=>rheArchiver(m)},iconEl('archive',13),'Archiver'));
  }
  actions.push(h('button',{type:'button',className:'rho-del',title:'Retirer du suivi (supprime le dossier RH)','aria-label':'Retirer du suivi',
    onClick:()=>rhOutilRetirerEmploye(m)},iconEl('trash',14)));
  const av=rheAvancement(m);
  const tags=[];
  if(!m.actif)tags.push(h('span',{className:'rhe-chip off'},iconEl('lock',11),'Compte désactivé'));
  if(archives)tags.push(h('span',{className:'rhe-chip arch'},iconEl('archive',11),'Archivé'));
  return h('div',{className:'rhe-pane rhe-fiche',role:'region','aria-label':'Fiche de '+(m.nom||'l’employé')},
    h('div',{className:'rhe-fiche-head'},
      h('div',{className:'rhe-fiche-av'+(m.actif?'':' off'),'aria-hidden':'true'},rhOutilInitiales(m.nom)),
      h('div',{className:'rhe-fiche-id'},
        h('div',{className:'rhe-fiche-nom'},m.nom||'—',...tags),
        h('div',{className:'rhe-fiche-meta'},
          m.email?h('a',{href:'mailto:'+m.email,title:'Écrire à '+m.email},iconEl('mail',12),' '+m.email):null,
          rhOutilArrivee(m)),
        h('div',{className:'rhe-fiche-org'},
          h('span',{className:'rhe-chip svc'},m.service_label||'Service non renseigné'),
          rhOutilPastilleContrat(m),
          rhOutilCellulePostes(m))),
      h('div',{className:'rhe-actions'},...actions)),
    archives?h('div',{className:'rhe-sortie'},iconEl('archive',14),
      h('span',null,'Sorti le ',h('b',null,rhOutilJourFr(m.date_sortie)||'—'),m.motif_sortie?' · '+m.motif_sortie:''),
      h('span',{className:'rho-sub'},'Archivé'+(m.archive_par?' par '+m.archive_par:'')+' le '+rhOutilDate(m.archive_le).slice(0,10))):null,
    h('div',{className:'rhe-prog'},
      ...RH_OUTIL_LISTES.map(L=>{const a=rheListeAvancement(m,L);
        return h('div',{className:'rhe-prog-it'},h('div',{className:'rhe-prog-l'},h('span',null,L.titre),h('span',null,a.ok+'/'+a.tot)),rheBarre(a.ok,a.tot));}),
      h('div',{className:'rhe-prog-st','data-rho-statut':String(m.id)},rhOutilBadge(m))),
    h('div',{className:'rhe-sections'},
      ...RH_OUTIL_LISTES.map(L=>h('section',{className:'rhe-sec'},
        h('h4',{className:'rhe-sec-t'},iconEl(L.cle==='formations'?'layers':'file-text',13),L.titre),
        rhOutilCelluleListe(L,m))))
  );
}

// ── Écran ──
function renderRhOutilTab(){
  const archives=rheArchives();
  if(!S.rhOutilLoaded&&!S._rhOutilAutoLoad){S._rhOutilAutoLoad=true;rhOutilLoad();}
  const actifs=S.rhOutilMembres||[];
  const ajouter=h('button',{type:'button',className:'rho-btn accent',onClick:()=>rhOutilNouvelEmploye()},iconEl('plus',13),'Ajouter un employé');
  if(!S.rhOutilLoaded)return h('div',{className:'card-empty'},'Chargement…');
  const list=rheListe();
  // Comptes actifs pas encore suivis : proposés à l'import.
  const nonSuivis=(S.rhOutilComptes||[]).filter(c=>c.actif&&!c.deja_ajoute).length;
  const fs=S.rhOutilFiltreService||'';
  const presents=new Set(actifs.map(m=>m.service));
  const selService=h('select',{className:'rho-select'+(fs?' on':''),'aria-label':'Filtrer par service'},
    h('option',{value:''},'Tous les services'),
    ...(S.rhOutilServices||[]).filter(sv=>presents.has(sv.code)).map(sv=>h('option',{value:sv.code},sv.label)));
  selService.value=fs;if(selService.value!==fs)selService.value='';
  selService.addEventListener('change',()=>set({rhOutilFiltreService:selService.value}));
  const fc=S.rhOutilFiltreContrat||'';
  const selContrat=h('select',{className:'rho-select'+(fc?' on':''),'aria-label':'Filtrer par contrat'},
    h('option',{value:''},'Tous les contrats'),
    ...(S.rhOutilContrats||[]).map(c=>h('option',{value:c},c)),
    h('option',{value:'_proche'},'Fin proche ou dépassée'),
    h('option',{value:'_vide'},'Statut à renseigner'));
  selContrat.value=fc;if(selContrat.value!==fc)selContrat.value='';
  selContrat.addEventListener('change',()=>set({rhOutilFiltreContrat:selContrat.value}));
  const bar=h('div',{className:'rho-bar'},
    archives?null:selService,archives?null:selContrat,
    h('div',{className:'rho-bar-spacer'}),
    archives?null:ajouter);
  const haut=[];
  if(!archives){
    if(nonSuivis)haut.push(h('div',{className:'rhe-banner',role:'status'},iconEl('users',16),
      h('span',null,h('b',null,nonSuivis+' compte'+(nonSuivis>1?'s':'')+' MySifa actif'+(nonSuivis>1?'s':'')),
        ' '+(nonSuivis>1?'ne sont':'n’est')+' pas encore suivi'+(nonSuivis>1?'s':'')+' dans MyRH.'),
      h('button',{type:'button',className:'rho-btn accent',onClick:()=>rheImporter()},'Importer les employés actuels')));
    if(actifs.length)haut.push(rheKpis(actifs));
  }
  if(!list.length){
    return h('div',null,...haut,bar,h('div',{className:'rhe-pane'},h('div',{className:'rhe-vide'},
      archives?[h('b',null,'Aucun employé archivé'),'Un employé qui quitte l’entreprise s’archive depuis sa fiche : son dossier reste consultable ici.']
        :[h('b',null,'Aucun employé suivi'),nonSuivis?'Importez les employés actuels ou ajoutez-en un.':'Ajoutez un premier employé.'])));
  }
  const vis=rheFiltrer(list);
  // Employé affiché : celui de l'adresse, sinon le premier de la liste
  // (sur grand écran seulement, sans l'écrire dans l'adresse).
  const choisi=S.rhSel?list.find(m=>String(m.id)===String(S.rhSel)):null;
  const large=window.matchMedia?!window.matchMedia('(max-width:1000px)').matches:true;
  const sel=choisi||(large?rheRecherche(vis)[0]||null:null);
  const ficheEl=sel?h('div',{className:'rhe-fiche-pane'},
      h('button',{type:'button',className:'rho-btn rhe-back',onClick:()=>rheChoisir(null)},iconEl('arrow-left',13),archives?'Archives':'Employés'),
      rheFiche(sel))
    :h('div',{className:'rhe-fiche-pane'},h('div',{className:'rhe-pane'},h('div',{className:'rhe-vide'},h('b',null,'Aucun employé choisi'),'Choisissez un employé dans la liste.')));
  // La recherche garde son focus après un rendu complet (coche, filtre…).
  const ae=document.activeElement;
  if(ae&&ae.id==='rhe-recherche'){const c0=ae.selectionStart,c1=ae.selectionEnd;
    requestAnimationFrame(()=>{const el=document.getElementById('rhe-recherche');if(el){el.focus();try{el.setSelectionRange(c0,c1);}catch(_){}}});}
  // La ligne choisie reste visible dans la liste.
  if(sel)requestAnimationFrame(()=>{const r=document.querySelector('.rhe-row.on');if(r&&r.scrollIntoView)r.scrollIntoView({block:'nearest'});});
  return h('div',null,...haut,bar,
    h('div',{className:'rhe-split'+(choisi?' sel':'')},rheListePane(vis,sel),ficheEl));
}

// ── Compte MySifa : désactiver / réactiver ──
function rheCompte(m,actif){
  rhOutilConfirmer(actif?{
    ton:'info',titre:'Réactiver le compte ?',nom:m.nom,sous:m.email,label:'Réactiver',
    texte:'L’employé peut de nouveau se connecter à MySifa avec son mot de passe actuel.',
    onConfirm:async()=>{
      try{await api('/api/rh-outil/membres/'+m.id+'/compte',rhOutilJson('PUT',{actif:true}));}
      catch(e){toast(e.message,'error');throw e;}
      await rhOutilLoad();toast('Compte réactivé.');
    }}:{
    titre:'Désactiver le compte ?',nom:m.nom,sous:m.email,label:'Désactiver',
    texte:'Le compte ne peut plus se connecter à MySifa : mot de passe refusé, sessions ouvertes fermées immédiatement. Le dossier RH et l’historique restent intacts ; le compte se réactive à tout moment.',
    onConfirm:async()=>{
      try{await api('/api/rh-outil/membres/'+m.id+'/compte',rhOutilJson('PUT',{actif:false}));}
      catch(e){toast(e.message,'error');throw e;}
      await rhOutilLoad();toast('Compte désactivé.');
    }});
}

// ── Archiver (départ) ──
function rheArchiver(m){
  const {ov,fermer}=rhOutilFenetre();
  const auj=rhOutilAujourdhui();
  const dSortie=m.contrat_fin&&m.contrat_fin<=auj?m.contrat_fin:auj;
  const sortie=h('input',{type:'date',className:'rho-input',value:dSortie,'aria-label':'Date de sortie'});
  const motif=h('select',{className:'rho-select','aria-label':'Motif de sortie'},
    h('option',{value:''},'Choisir…'),...(S.rhMotifs||[]).map(x=>h('option',{value:x},x)));
  const peutCompte=!!S.rhPeutComptes&&!!m.actif&&!(S.user&&String(S.user.id)===String(m.user_id));
  const box=h('input',{type:'checkbox',className:'rho-chk',checked:peutCompte});
  const err=h('div',{className:'rho-err',role:'alert'});
  const ok=h('button',{type:'button',className:'rho-btn accent'},iconEl('archive',13),'Archiver');
  ok.addEventListener('click',async()=>{
    if(!motif.value){err.textContent='Motif de sortie obligatoire.';motif.focus();return;}
    ok.disabled=true;err.textContent='';
    let r;
    try{r=await api('/api/rh-outil/membres/'+m.id+'/archive',rhOutilJson('PUT',{archive:true,date_sortie:sortie.value||null,motif:motif.value,compte:peutCompte&&box.checked}));}
    catch(e){err.textContent=e.message;ok.disabled=false;return;}
    fermer();
    set({rhSel:null});
    await rhOutilLoad();
    toast((m.nom||'Employé')+' archivé'+(r&&r.compte_desactive?' · compte désactivé':'')+'.');
  });
  ov.appendChild(rhOutilDialogue('Archiver '+(m.nom||'l’employé'),fermer,
    h('div',{className:'rho-cat-legend'},'L’employé quitte la liste active. Son dossier (formations, documents, pièces jointes) reste consultable dans Archives et peut être restauré.'),
    h('div',{className:'rho-form-grid'},
      h('div',{className:'rho-field'},h('label',null,'Date de sortie'),sortie),
      h('div',{className:'rho-field'},h('label',null,'Motif'),motif)),
    peutCompte?h('label',{className:'rhe-check'},box,h('span',null,'Désactiver aussi son compte MySifa',
      h('span',{className:'rho-sub'},'Connexion refusée et sessions fermées immédiatement.'))):
      (m.actif?h('div',{className:'rho-note'},'Le compte MySifa reste actif : le désactiver demande le droit de gérer les comptes (Paramètres).'):null),
    err,
    h('div',{className:'rho-dlg-foot'},h('button',{type:'button',className:'rho-btn',onClick:fermer},'Annuler'),ok)));
  document.body.appendChild(ov);
  requestAnimationFrame(()=>motif.focus());
}

// ── Restaurer ──
function rheRestaurer(m){
  const {ov,fermer}=rhOutilFenetre();
  const peutCompte=!!S.rhPeutComptes&&!m.actif;
  const box=h('input',{type:'checkbox',className:'rho-chk',checked:peutCompte});
  const err=h('div',{className:'rho-err',role:'alert'});
  const ok=h('button',{type:'button',className:'rho-btn accent'},iconEl('rotate-ccw',13),'Restaurer');
  ok.addEventListener('click',async()=>{
    ok.disabled=true;err.textContent='';
    let r;
    try{r=await api('/api/rh-outil/membres/'+m.id+'/archive',rhOutilJson('PUT',{archive:false,compte:peutCompte&&box.checked}));}
    catch(e){err.textContent=e.message;ok.disabled=false;return;}
    fermer();
    set({rhOnglet:'employes',rhSel:String(m.id)});
    await rhOutilLoad();
    toast((m.nom||'Employé')+' restauré'+(r&&r.compte_reactive?' · compte réactivé':'')+'.');
  });
  ov.appendChild(rhOutilDialogue('Restaurer '+(m.nom||'l’employé'),fermer,
    h('div',{className:'rho-cat-legend'},'L’employé revient dans la liste active avec son dossier complet.'),
    peutCompte?h('label',{className:'rhe-check'},box,h('span',null,'Réactiver aussi son compte MySifa',
      h('span',{className:'rho-sub'},'Il pourra de nouveau se connecter avec son mot de passe actuel.'))):null,
    err,
    h('div',{className:'rho-dlg-foot'},h('button',{type:'button',className:'rho-btn',onClick:fermer},'Annuler'),ok)));
  document.body.appendChild(ov);
  requestAnimationFrame(()=>ok.focus());
}

// ── Importer les employés actuels ──
// Comptes MySifa actifs pas encore suivis, tous cochés : on décoche les
// comptes qui ne sont pas des employés (comptes partagés, prestataires…).
function rheImporter(){
  const {ov,fermer}=rhOutilFenetre();
  const comptes=(S.rhOutilComptes||[]).filter(c=>c.actif&&!c.deja_ajoute);
  const coches=new Set(comptes.map(c=>c.user_id));
  let q='';
  const listEl=h('div',{className:'rho-list rho-scroll'});
  const nbEl=h('span');
  const ok=h('button',{type:'button',className:'rho-btn accent'});
  const err=h('div',{className:'rho-err',role:'alert'});
  const majBouton=()=>{
    const n=coches.size;
    ok.disabled=!n;
    ok.replaceChildren(iconEl('plus',13),n?'Ajouter '+n+' employé'+(n>1?'s':''):'Aucun compte coché');
    nbEl.textContent=n+' coché'+(n>1?'s':'')+' sur '+comptes.length;
  };
  const peindre=()=>{
    const n=rhOutilNorm(q);
    const vis=comptes.filter(c=>!n||rhOutilNorm(c.nom+' '+c.email+' '+c.service_label).includes(n));
    listEl.replaceChildren(...(vis.length?vis.map(c=>{
      const b=h('input',{type:'checkbox',className:'rho-chk',checked:coches.has(c.user_id),'aria-label':c.nom});
      b.addEventListener('change',()=>{b.checked?coches.add(c.user_id):coches.delete(c.user_id);majBouton();});
      return h('label',{className:'rhe-imp-row'},b,
        h('div',{className:'rho-avatar','aria-hidden':'true'},rhOutilInitiales(c.nom)),
        h('div',{style:{flex:1,minWidth:0}},h('div',{style:{fontSize:'13px',fontWeight:'600'}},c.nom||'—'),
          h('div',{className:'rho-sub'},[c.service_label,c.contrat_type,c.email].filter(Boolean).join(' · '))));
    }):[h('div',{className:'rho-empty'},'Aucun résultat pour « '+q+' ».')]));
  };
  const search=h('input',{type:'search',className:'rho-search',placeholder:'Rechercher (nom, email, service)…','data-rho-esc':'',...RHO_NO_AUTOFILL});
  search.addEventListener('input',()=>{q=search.value;peindre();});
  search.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();if(search.value){search.value=q='';peindre();}else fermer();}});
  const tout=v=>{comptes.forEach(c=>v?coches.add(c.user_id):coches.delete(c.user_id));peindre();majBouton();};
  ok.addEventListener('click',async()=>{
    ok.disabled=true;err.textContent='';
    let r;
    try{r=await api('/api/rh-outil/membres/importer',rhOutilJson('POST',{user_ids:[...coches]}));}
    catch(e){err.textContent=e.message;majBouton();return;}
    fermer();await rhOutilLoad();
    const n=(r&&r.ajoutes)||0,a=(r&&r.attribues)||0;
    toast(n+' employé'+(n>1?'s ajoutés':' ajouté')+(a?' · '+a+' élément'+(a>1?'s':'')+' attribué'+(a>1?'s':''):'')+'.');
  });
  ov.appendChild(rhOutilDialogueLarge('Importer les employés actuels',fermer,
    h('div',{className:'rho-cat-legend'},'Comptes MySifa actifs pas encore suivis. Décochez ceux qui ne sont pas des employés (comptes partagés, prestataires).'),
    search,
    h('div',{className:'rhe-imp-tools'},nbEl,h('span',{style:{display:'flex',gap:'6px'}},
      h('button',{type:'button',onClick:()=>tout(true)},'Tout cocher'),h('button',{type:'button',onClick:()=>tout(false)},'Tout décocher'))),
    listEl,
    h('div',{className:'rho-note'},'Aucun compte n’est créé ni modifié. La date d’arrivée reprend le début de contrat de la fiche Paie quand il existe ; les formations et documents exigés sont attribués comme pour un ajout un par un.'),
    err,
    h('div',{className:'rho-dlg-foot'},h('button',{type:'button',className:'rho-btn',onClick:fermer},'Annuler'),ok)));
  document.body.appendChild(ov);
  peindre();majBouton();
  requestAnimationFrame(()=>search.focus());
}

// ── Modifier l'intitulé d'une formation ou d'un document (catalogue) ──
function rhOutilRenommerElement(L,x){
  const {ov,fermer}=rhOutilFenetre();
  const inp=h('input',{type:'text',className:'rho-input',maxlength:'120',value:x.libelle||'',...RHO_NO_AUTOFILL});
  const err=h('div',{className:'rho-err',role:'alert'});
  const ok=h('button',{type:'button',className:'rho-btn accent'},'Enregistrer');
  const valider=async()=>{
    const v=inp.value.trim();
    if(!v){err.textContent='Intitulé vide.';return;}
    if(v===x.libelle){fermer();return;}
    ok.disabled=true;
    try{await api('/api/rh-outil/'+L.cle+'/catalogue/'+x.element_id,rhOutilJson('PUT',{libelle:v}));}
    catch(e){err.textContent=e.message;ok.disabled=false;return;}
    fermer();await rhOutilLoad();toast(L.renomme);
  };
  ok.addEventListener('click',valider);
  inp.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();valider();}});
  ov.appendChild(rhOutilDialogue(L.cle==='formations'?'Modifier la formation':'Modifier le document',fermer,
    h('div',{className:'rho-field'},h('label',null,'Intitulé'),inp),
    h('div',{className:'rho-note'},'Le nouvel intitulé s’applique à tous les employés qui ont cet élément. Catégorie, justificatifs et « exigé pour » se règlent dans ',
      h('a',{href:'#',style:{color:'var(--accent)'},onClick:e=>{e.preventDefault();fermer();set({rhOnglet:'catalogues',rhCatalogue:L.cle});rhOutilCataloguesRafraichir();}},'Catalogues'),'.'),
    err,
    h('div',{className:'rho-dlg-foot'},h('button',{type:'button',className:'rho-btn',onClick:fermer},'Annuler'),ok)));
  document.body.appendChild(ov);
  requestAnimationFrame(()=>{inp.focus();inp.select();});
}
"""
