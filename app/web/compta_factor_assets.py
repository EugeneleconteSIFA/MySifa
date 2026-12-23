"""MyCompta — Import Factor et Relevés factor (JS).

Concaténé dans COMPTA_MAIN_JS (app/web/compta_assets.py), avant renderCompta()
qui appelle renderComptaFactor(), renderComptaReleves() et
renderComptaReleveModal(). API : /api/compta/transform, /transform-paste et
/api/compta/releves-factor (app/routers/compta.py) ; calcul dans
app/services/compta_factor.py.
"""

COMPTA_FACTOR_JS = r"""
// ── IMPORT FACTOR ────────────────────────────────────────────────
// Plusieurs fichiers d'un coup : un résultat par relevé reconnu (code vendeur
// + codification), chacun avec son journal et son compte de centralisation.
// S.comptaSource garde les fichiers (ou le texte collé) pour recalculer après
// la saisie d'un compte manquant. Hors adresse : dépend d'un fichier.
const COMPTA_FACTOR_MOTIFS={
  acheteur_inconnu:{lib:'Acheteur sans compte',ton:'danger'},
  compte_manquant:{lib:'Libellé sans compte',ton:'danger'},
  doublon:{lib:'Plusieurs comptes',ton:'warn'},
  siret:{lib:'SIRET utilisé comme compte',ton:'warn'},
  nom_rapproche:{lib:'Nom tronqué rapproché',ton:'warn'},
};
const comptaPluriel=(n,mot)=>n+' '+mot+(n>1?'s':'');

async function comptaCalculer(source,relance){
  let r;
  if(source.texte!=null){
    r=await api('/api/compta/transform-paste',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:source.texte})});
  }else{
    const fd=new FormData();
    source.fichiers.forEach(f=>fd.append('files',f));
    r=await api('/api/compta/transform',{method:'POST',body:fd});
  }
  if(!r) return null;
  set({comptaResult:r,comptaSource:source,comptaDetail:relance?(S.comptaDetail||{}):{}});
  return r;
}
async function comptaTransformPaste(text){
  const t=String(text||'').trim();
  if(!t){toast('Collez au moins une ligne.','error');return;}
  S.comptaPasteText=t;
  try{ if(await comptaCalculer({texte:t})) toast('Relevé transformé.'); }
  catch(e){toast(e.message,'error');}
}
async function comptaTransform(liste){
  const fichiers=[...(liste||[])];
  if(!fichiers.length) return;
  try{
    const r=await comptaCalculer({fichiers});
    if(!r) return;
    const n=r.releves.length;
    toast(n?comptaPluriel(n,'relevé')+' transformé'+(n>1?'s':'')+'.':'Aucun relevé reconnu.',n?'success':'error');
    fichiers.forEach(f=>comptaCopieTrace(f,r));
  }catch(e){toast(e.message,'error');}
}
// Copie du fichier importé, renommée avec période, vendeur et erreurs (trace).
function comptaCopieTrace(file,r){
  try{
    const rel=r.releves.filter(x=>x.fichier===file.name);
    const dates=rel.flatMap(x=>x.rows.map(l=>{
      const m=/^(\d{2})\/(\d{2})\/(\d{4})$/.exec(l.date||'');
      return m?(m[3]+'-'+m[2]+'-'+m[1]):String(l.date||'').slice(0,10);
    })).filter(d=>/^\d{4}-\d{2}-\d{2}$/.test(d)).sort();
    const vendeurs=[...new Set(rel.map(x=>x.code_vendeur))];
    const erreurs=rel.reduce((s,x)=>s+x.points.filter(p=>p.bloquant).reduce((a,p)=>a+p.nb,0),0);
    const m=/^(.*?)(\.[A-Za-z0-9]+)?$/.exec(file.name||'factor.xlsx');
    const nom=[m[1],new Date().toISOString().slice(0,10),
      dates.length?('du_'+dates[0]+'_au_'+dates[dates.length-1]):'',
      vendeurs.length?('vendeurs-'+vendeurs.join('-')):'','erreurs-'+erreurs]
      .filter(Boolean).join('_').replace(/[\\/:*?"<>|]+/g,'_')+(m[2]||'.xlsx');
    const a=Object.assign(document.createElement('a'),{href:URL.createObjectURL(file),download:nom});
    document.body.appendChild(a); a.click();
    setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove();},800);
  }catch(e){}
}
// Compte saisi dans les contrôles : enregistré dans Acheteurs ou Table des
// comptes, puis tous les relevés déposés sont recalculés.
async function comptaPoserCompte(p,compte){
  const num=String(compte||'').trim();
  if(!num){toast('Numéro de compte obligatoire.','error');return;}
  const libelle=p.motif==='compte_manquant';
  const item=libelle?{libelle_condense:p.nom,numero_compte:num}
    :{code_vendeur:p.code_vendeur,identifiant:num,raison_sociale:p.nom};
  try{
    await api('/api/compta/'+(libelle?'comptes':'acheteurs'),{method:'POST',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({items:[item]})});
    S.comptaSaisies={};S.comptaFocus=null;
    await comptaCalculer(S.comptaSource,true);
    toast('Compte enregistré, relevés recalculés.');
  }catch(e){toast(e.message,'error');}
}

function comptaFactorPoint(p){
  const m=COMPTA_FACTOR_MOTIFS[p.motif]||{lib:p.motif,ton:'warn'};
  const saisie=p.motif!=='nom_rapproche';
  // Un rendu (toast, rafraîchissement) reconstruit la page : la saisie en cours
  // vit dans S, sinon elle serait perdue.
  const saisies=S.comptaSaisies||(S.comptaSaisies={});
  const cle=p.motif+'|'+p.code_vendeur+'|'+p.nom;
  const champ=saisie?h('input',{type:'text',className:'form-sel','aria-label':'Compte pour '+p.nom,
    placeholder:'Compte',value:saisies[cle]||'',id:'compta-pt-'+cle.replace(/[^a-z0-9]+/gi,'-'),style:{width:'170px',boxSizing:'border-box',padding:'8px 12px'}}):null;
  if(champ){
    champ.addEventListener('input',()=>{saisies[cle]=champ.value;});
    champ.addEventListener('focus',()=>{S.comptaFocus=champ.id;});
    champ.addEventListener('blur',()=>setTimeout(()=>{if(champ.isConnected&&S.comptaFocus===champ.id)S.comptaFocus=null;},0));
    champ.addEventListener('keydown',e=>{if(e.key==='Enter')comptaPoserCompte(p,champ.value);});
  }
  return h('div',{style:{display:'flex',alignItems:'center',gap:'10px',flexWrap:'wrap',padding:'8px 0',borderBottom:'1px solid var(--border)'}},
    comptaCmpPastilleTon(m.lib,m.ton,true),
    h('div',{style:{flex:'1 1 260px',minWidth:0,fontSize:'13px',color:'var(--text)'}},p.nom,
      h('span',{style:{color:'var(--muted)',fontSize:'12px'}},' · '+comptaPluriel(p.nb,'ligne')
        +(p.compte?(' · '+(p.motif==='doublon'?p.comptes_possibles.join(' ou ')+', retenu : ':'')+p.compte):''))),
    saisie?h('div',{style:{display:'flex',gap:'8px',alignItems:'center',marginLeft:'auto'}},champ,h('button',{type:'button',className:'btn-ghost',style:{background:'var(--bg)'},
      title:p.motif==='doublon'?'Réserve ce compte à cet établissement':'',
      onClick:()=>comptaPoserCompte(p,champ.value)},'Enregistrer')):null
  );
}

function comptaMontant(v){
  const n=Number(v);
  return n?new Intl.NumberFormat('fr-FR',{minimumFractionDigits:2,maximumFractionDigits:2}).format(n):'';
}
function comptaFactorTable(rows){
  const droite={textAlign:'right',whiteSpace:'nowrap'};
  return h('div',{className:'cw-table'},h('div',{className:'tbl-scroll bot'},
    h('table',{style:{minWidth:'680px'}},
      h('thead',null,h('tr',null,h('th',null,'Date'),h('th',null,'Code vendeur'),h('th',null,'Compte'),
        h('th',null,'Libellé'),h('th',{style:droite},'Débit'),h('th',{style:droite},'Crédit'))),
      h('tbody',null,...rows.map(l=>{
        const m=l.problem?COMPTA_FACTOR_MOTIFS[l.problem]:null;
        return h('tr',{className:m?(m.ton==='danger'?'cw-row-bad':'cw-row-warn'):'',title:m?m.lib:''},
          h('td',null,l.date),h('td',null,l.code_vendeur),h('td',null,l.compte),h('td',null,l.libelle),
          h('td',{style:droite},comptaMontant(l.debit)),h('td',{style:droite},comptaMontant(l.credit)));
      }))
    )));
}

function comptaFactorReleve(r,i){
  const ouvert=!!(S.comptaDetail||{})[i];
  const copier=h('button',{type:'button',className:'btn-sm',disabled:r.bloque||!r.nb_lignes,
    style:(r.bloque||!r.nb_lignes)?{opacity:.45,cursor:'not-allowed'}:{},
    title:r.bloque?'Compte manquant : complétez les lignes en rouge avant de copier':'',
    onClick:async()=>{
      try{await navigator.clipboard.writeText(r.cw_text);toast('Copié — à coller dans le journal '+r.journal+'.');}
      catch(e){toast('Copie impossible.','error');}
    }},iconEl('copy',13),' Copier pour CW');
  const donnee=(lib,val)=>h('div',null,
    h('div',{style:{fontSize:'10px',fontWeight:'600',textTransform:'uppercase',letterSpacing:'.5px',color:'var(--muted)'}},lib),
    h('div',{style:{fontSize:'14px',fontWeight:'700',color:'var(--text)',fontVariantNumeric:'tabular-nums'}},val));
  return h('div',{className:'card'},
    h('div',{className:'card-header'},
      h('h3',{title:r.fichier},(r.libelle||'Relevé')+' ('+r.code_vendeur+' '+r.codification+')'),
      r.en_double?comptaCmpPastilleTon('Relevé déposé deux fois','danger',true):null,
      h('div',{style:{display:'flex',gap:'8px'}},
        h('button',{type:'button',className:'btn-ghost',style:{background:'var(--bg)'},'aria-expanded':String(ouvert),
          onClick:()=>set({comptaDetail:{...(S.comptaDetail||{}),[i]:!ouvert}})},ouvert?'Masquer les écritures':'Voir les écritures'),
        copier)),
    h('div',{style:{padding:'14px 20px'}},
      h('div',{style:{display:'flex',gap:'32px',flexWrap:'wrap'}},
        donnee('Journal',r.journal),donnee('Compte',r.compte),donnee('Lignes',r.nb_lignes),
        donnee('Débit',comptaMontant(r.total_debit)||'0,00'),donnee('Crédit',comptaMontant(r.total_credit)||'0,00')),
      r.points.length?h('div',{style:{marginTop:'12px',borderTop:'1px solid var(--border)'}},...r.points.map(comptaFactorPoint)):null,
      ouvert?h('div',{style:{marginTop:'14px'}},comptaFactorTable(r.rows)):null));
}

// Lignes non reprises, avec leur motif. « Sans miroir » : l'opération n'est
// dans aucun autre relevé déposé, donc dans aucune écriture.
function comptaFactorEcartees(liste){
  if(!liste.length) return null;
  const motif=e=>e.motif==='meme_compte'?'même compte des deux côtés'
    :e.motif==='vendeur_inconnu'?'code vendeur sans relevé configuré'
    :'codification sans relevé configuré';
  return h('div',{className:'card'},
    h('div',{className:'card-header'},h('h3',null,'Lignes non reprises')),
    h('div',{style:{padding:'8px 20px 14px'}},...liste.map(e=>h('div',{style:{padding:'8px 0',borderBottom:'1px solid var(--border)'}},
      h('div',{style:{display:'flex',gap:'10px',alignItems:'center',flexWrap:'wrap',fontSize:'13px',color:'var(--text)'}},
        h('strong',null,e.code_vendeur+' '+(e.codification||'sans codification')),
        h('span',{style:{color:'var(--muted)'}},comptaPluriel(e.nb,'ligne')+' · '+motif(e)),
        e.nb_sans_miroir
          ?comptaCmpPastilleTon(e.nb_sans_miroir+' absente'+(e.nb_sans_miroir>1?'s':'')+' des autres relevés déposés','warn',true)
          :comptaCmpPastilleTon('Reprises dans un autre relevé','success',true)),
      ...e.lignes.map(l=>h('div',{style:{fontSize:'12px',color:l.sans_miroir?'var(--text)':'var(--muted)',marginTop:'4px'}},
        l.date+' · '+l.libelle+' · '+(l.debit?('débit '+comptaMontant(l.debit)):('crédit '+comptaMontant(l.credit)))))
    ))));
}

function renderComptaFactor(){
  const mode=S.comptaFactorMode||'file';
  const btnMode=(m,ic,lib)=>h('button',{type:'button',className:mode===m?'btn-sm':'btn-ghost',
    style:mode===m?{}:{background:'var(--card)'},onClick:()=>set({comptaFactorMode:m})},iconEl(ic,13),' '+lib);
  let depot;
  if(mode==='paste'){
    const ta=h('textarea',{className:'form-sel','aria-label':'Lignes du factor',
      style:{width:'100%',minHeight:'180px',fontFamily:'ui-monospace,monospace',fontSize:'12px',resize:'vertical',boxSizing:'border-box'},
      placeholder:'Lignes du factor, en-têtes compris. Séparateur ; , ou tabulation.'});
    ta.value=S.comptaPasteText||'';
    ta.addEventListener('input',()=>{S.comptaPasteText=ta.value;});
    depot=h('div',{className:'card',style:{padding:'14px 18px'}},ta,
      h('div',{style:{display:'flex',gap:'8px',marginTop:'10px',flexWrap:'wrap'}},
        h('button',{type:'button',className:'btn-ghost',style:{background:'var(--bg)'},onClick:async()=>{
          try{set({comptaPasteText:(await navigator.clipboard.readText())||''});}
          catch(e){toast('Impossible de lire le presse-papiers.','error');}
        }},iconEl('clipboard',13),' Lire le presse-papiers'),
        h('button',{type:'button',className:'btn-sm',onClick:()=>comptaTransformPaste(ta.value)},iconEl('upload',13),' Transformer')));
  }else{
    const inp=h('input',{type:'file',multiple:'',accept:'.xlsx,.xlsm,.xls,.csv,.txt',style:{display:'none'}});
    inp.addEventListener('change',()=>comptaTransform(inp.files));
    const zone=h('div',{className:'drop-zone'},
      h('div',{className:'dz-icon'},iconEl('cloud-upload',36)),
      h('div',{className:'dz-title'},'Déposez les relevés du factor'),
      h('div',{className:'dz-sub'},'Un ou plusieurs fichiers, CSV ou Excel'));
    zone.addEventListener('click',()=>inp.click());
    zone.addEventListener('dragover',e=>{e.preventDefault();zone.classList.add('drag');});
    zone.addEventListener('dragleave',()=>zone.classList.remove('drag'));
    zone.addEventListener('drop',e=>{e.preventDefault();zone.classList.remove('drag');comptaTransform(e.dataTransfer.files);});
    depot=h('div',null,zone,inp);
  }
  // Un re-rendu (toast qui disparaît) ne fait pas perdre le curseur : render()
  // vide la page avant d'arriver ici, d'où l'id retenu dans S.
  if(S.comptaFocus) setTimeout(()=>{
    const el=document.getElementById(S.comptaFocus);
    if(el&&el!==document.activeElement){el.focus({preventScroll:true});el.setSelectionRange(el.value.length,el.value.length);}
  },0);
  const r=S.comptaResult;
  return h('div',null,
    h('div',{style:{display:'flex',gap:'8px',marginBottom:'12px'}},btnMode('file','upload','Fichiers'),btnMode('paste','clipboard','Coller')),
    depot,
    ...(r?r.releves.map(comptaFactorReleve):[]),
    r?comptaFactorEcartees(r.ecartees):null);
}

// ── RELEVÉS FACTOR (journal et compte par relevé) ────────────────
// L'adresse garde « onglet=banques » et « banque=<id> » (liens existants).
async function loadComptaReleves(){try{const d=await api('/api/compta/releves-factor');if(d)set({comptaReleves:d});}catch(e){toast(e.message,'error');}}
function closeComptaReleveModal(){set({comptaEditReleveId:null});}
async function comptaEnregistrerReleve(id,v){
  if(!v.code_vendeur.trim()||!v.codification.trim()||!v.journal.trim()||!v.numero_compte.trim()){
    toast('Code vendeur, codification, journal et compte obligatoires.','error');return;
  }
  try{
    await api('/api/compta/releves-factor'+(id?('/'+id):''),{method:id?'PUT':'POST',
      headers:{'Content-Type':'application/json'},body:JSON.stringify(v)});
    toast('Relevé enregistré.');
    set({comptaEditReleveId:null});
    await loadComptaReleves();
    if(S.comptaSource) await comptaCalculer(S.comptaSource,true);
  }catch(e){toast(e.message,'error');}
}
async function comptaSupprimerReleve(r){
  if(!confirm('Supprimer le relevé '+r.code_vendeur+' '+r.codification+' ? Ses lignes ne seront plus reprises.')) return;
  try{await api('/api/compta/releves-factor/'+r.id,{method:'DELETE'});loadComptaReleves();}catch(e){toast(e.message,'error');}
}
function comptaReleveChamps(r){
  const c=(ph,val)=>h('input',{type:'text',placeholder:ph,value:val||''});
  const f={code_vendeur:c('98',r.code_vendeur),codification:c('CAF ou CCV',r.codification),
    journal:c('VLF',r.journal),numero_compte:c('519320000000',r.numero_compte),libelle:c('Facultatif',r.libelle)};
  const libs={code_vendeur:'Code vendeur',codification:'Codification',journal:'Journal',numero_compte:'Compte de centralisation',libelle:'Libellé'};
  return {noeuds:Object.keys(f).map(k=>h('div',null,h('label',null,libs[k]),f[k])),
    lire:()=>Object.fromEntries(Object.keys(f).map(k=>[k,f[k].value]))};
}
function renderComptaReleves(){
  const liste=S.comptaReleves||[];
  const ch=comptaReleveChamps({});
  return h('div',null,
    h('div',{className:'compta-add-bar'},
      h('h3',null,'Ajouter un relevé'),
      h('div',{className:'compta-add-bar-fields'},...ch.noeuds),
      h('div',{className:'compta-add-bar-actions'},
        h('button',{type:'button',className:'btn-sm',onClick:()=>comptaEnregistrerReleve(null,ch.lire())},'Ajouter'))),
    liste.length?h('div',{className:'card'},
      h('div',{className:'card-header'},h('h3',null,'Relevés factor ('+liste.length+')')),
      h('div',{style:{padding:'10px 16px'}},...liste.map(r=>h('div',{className:'import-row'},
        h('div',{style:{flex:1}},
          h('div',{style:{fontSize:'13px',fontWeight:'600'}},r.code_vendeur+' '+r.codification+(r.libelle?(' · '+r.libelle):'')),
          h('div',{style:{fontSize:'12px',color:'var(--muted)'}},'Journal '+r.journal+' · compte '+r.numero_compte)),
        h('button',{type:'button',className:'btn-ghost',style:{background:'var(--bg)'},onClick:()=>set({comptaEditReleveId:r.id})},iconEl('edit',13),' Modifier'),
        h('button',{type:'button',className:'btn-danger',onClick:()=>comptaSupprimerReleve(r)},iconEl('trash',13),' Supprimer')))))
      :h('div',{className:'card-empty'},'Aucun relevé configuré : l\'import factor ne reprendra aucune ligne.'));
}
function renderComptaReleveModal(){
  const r=(S.comptaReleves||[]).find(x=>String(x.id)===String(S.comptaEditReleveId));
  if(!r) return null;
  const ch=comptaReleveChamps(r);
  const fond=h('div',{className:'add-row-modal',style:{zIndex:12000}},
    h('div',{className:'add-row-form',style:{maxWidth:'560px'}},
      h('button',{type:'button',className:'add-row-close','aria-label':'Fermer',onClick:closeComptaReleveModal},'×'),
      h('h3',null,'Modifier un relevé'),
      h('div',{className:'form-row'},ch.noeuds[0],ch.noeuds[1]),
      h('div',{className:'form-row'},ch.noeuds[2],ch.noeuds[3]),
      h('div',{className:'form-row'},ch.noeuds[4]),
      h('div',{className:'form-actions'},
        h('button',{type:'button',className:'btn-ghost',style:{background:'var(--bg)'},onClick:closeComptaReleveModal},'Annuler'),
        h('button',{type:'button',className:'btn-sm',onClick:()=>comptaEnregistrerReleve(r.id,ch.lire())},'Enregistrer'))));
  fond.addEventListener('click',e=>{if(e.target===fond)closeComptaReleveModal();});
  return fond;
}
"""
