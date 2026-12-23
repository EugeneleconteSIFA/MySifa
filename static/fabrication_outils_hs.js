/* Saisie Prod — signaler HS un outil en place, à tout moment du dossier.

   La case « Signaler HS » du changement d'outil ne suffit pas pour un cliché :
   le « Changement Cliché » n'est presque jamais saisi. Le bouton de la
   colonne de gauche liste ce qui est en place sur la machine (plaque, cliché…), d'après
   GET /api/fabrication/outils/en-place : aucune nature n'est écrite ici.
   « Autre outil » cherche dans tout le parc : cliché déjà démonté, par exemple.

   Le HS se lève depuis MyProd › Outils, pas d'ici.

   Script classique chargé AVANT le script principal : il ne lit S, h(),
   apiFetch()… qu'à l'appel. */

/* Pastille « HS » à côté d'un numéro (démarrage, recherche d'outil). */
function outilHsBadge(hs){
  const detail = [hs.le ? 'le '+fmtDate(hs.le) : '', hs.par ? 'par '+hs.par : ''].filter(Boolean).join(' ');
  return h('span',{style:{color:'var(--danger)',fontWeight:'700',fontSize:'12px'},
    title:('Signalé HS '+detail).trim()+(hs.motif ? ' : '+hs.motif : '')},
    'HS'+(hs.motif ? ' · '+hs.motif : ''));
}

function _outilsHsMachineId(){ return S.adminMachineId || (S.machine && S.machine.id) || null; }

function boutonOutilHs(){
  if(isRepiquageMode() || !_outilsHsMachineId()) return null;
  return h('button',{type:'button', className:'fab-btn fab-btn-ghost fab-btn-sm',
    style:{margin:'6px 8px', justifyContent:'center', flexShrink:'0'},
    title:'Plaque ou cliché abîmé : prévenir tout de suite',
    onClick:ouvrirOutilsHs}, svgIcon('alert',14),' Signaler un outil HS');
}

async function ouvrirOutilsHs(){
  const etat = {charge:false, outils:[], natures:[], choisi:null, motif:'', erreur:'', envoi:false,
                autre:false, type:'', q:'', res:null, jeton:0};
  fabPauseAutoRefresh(180000);
  set({outilsHs:etat});
  try{
    const d = await apiFetch('/api/fabrication/outils/en-place?machine_id='+encodeURIComponent(_outilsHsMachineId()||''));
    etat.outils = d.outils || [];
    etat.natures = d.natures || [];
    etat.machine = d.machine; etat.dossier = d.dossier;
    etat.type = (etat.natures[0]||{}).cle || '';
    const libres = etat.outils.filter(o => !o.hs);
    if(etat.outils.length === 1 && libres.length === 1) etat.choisi = libres[0];
    etat.autre = !libres.length;
  }catch(e){ etat.erreur = e.message; }
  etat.charge = true;
  if(S.outilsHs !== etat) return;
  render();
  if(etat.autre) chercherOutilHs();
}

function _outilsHsFocus(id){
  requestAnimationFrame(()=>{ const el = document.getElementById(id); if(el) el.focus(); });
}

function choisirOutilHs(o){
  const etat = S.outilsHs;
  etat.choisi = o; etat.autre = false; etat.q = ''; etat.res = null;
  render();
  _outilsHsFocus('outils-hs-motif');
}

async function chercherOutilHs(){
  const etat = S.outilsHs;
  if(!etat || !etat.type) return;
  const jeton = ++etat.jeton;
  let d;
  try{
    d = await apiFetch('/api/fabrication/outils/recherche?type='+encodeURIComponent(etat.type)
      +'&q='+encodeURIComponent(etat.q||''));
  }catch(e){ d = {resultats:[], _err:e.message}; }
  // Réponse en retard sur la frappe, ou fenêtre fermée : on l'ignore.
  if(S.outilsHs !== etat || jeton !== etat.jeton) return;
  etat.res = d;
  peuplerOutilsHs();
}

/* Les résultats se posent sans redessiner la fenêtre : le champ garde le focus. */
function peuplerOutilsHs(){
  const hote = document.getElementById('outils-hs-res');
  const etat = S.outilsHs;
  if(!hote || !etat || !etat.res) return;
  hote.innerHTML = '';
  if(etat.res._err){ hote.appendChild(h('div',{className:'fab-outil-vide'}, etat.res._err)); return; }
  const nature = etat.natures.find(n => n.cle === etat.type) || {};
  const liste = etat.res.resultats || [];
  if(!liste.length){
    hote.appendChild(h('div',{className:'fab-outil-vide'}, etat.q ? 'Aucun résultat pour « '+etat.q+' ».' : 'Aucun outil.'));
    return;
  }
  liste.forEach(o => hote.appendChild(h('button',{type:'button', className:'fab-outil-item', disabled:!!o.hs,
    onClick:()=>choisirOutilHs({numero:o.numero, label:o.label, type_cle:etat.type, type_label:nature.label||''})},
    h('span',{className:'fab-outil-num'}, o.numero),
    o.label ? h('span',{className:'fab-outil-lbl'}, o.label) : null,
    o.hs ? outilHsBadge(o.hs) : null)));
}

async function envoyerOutilHs(){
  const etat = S.outilsHs;
  if(!etat || etat.envoi) return;
  const motif = String(etat.motif||'').trim();
  if(!etat.choisi){ showToast('Choisissez l\'outil HS.','danger'); return; }
  if(!motif){
    showToast('Motif obligatoire pour signaler un outil HS.','danger');
    _outilsHsFocus('outils-hs-motif');
    return;
  }
  etat.envoi = true; render();
  const c = etat.choisi;
  try{
    const r = await apiFetch('/api/fabrication/outils/hs',{
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(Object.assign({motif:motif, machine_id:_outilsHsMachineId()},
        c.id ? {outil_id:c.id} : {type:c.type_cle, numero:c.numero})),
    });
    set({outilsHs:null});
    showToast(r.outil.type_label+' '+r.outil.numero+' signalé HS.');
  }catch(e){
    etat.envoi = false; render();
    showToast('Erreur : '+e.message,'danger');
  }
}

function _outilHsCarte(o){
  const etat = S.outilsHs;
  const actif = etat.choisi === o;
  // Un libellé qui répète la nature (« Plaque 2914 Plaque ») n'apprend rien.
  const libelle = o.label && o.label.toLowerCase() !== String(o.type_label).toLowerCase() ? o.label : null;
  return h('button',{type:'button', className:'fab-outil-item', disabled:!!o.hs, 'aria-pressed':String(actif),
    style:{width:'100%', marginBottom:'6px', borderRadius:'10px',
      border:'1px solid '+(actif?'var(--danger)':'var(--border)'), background:'var(--bg)'},
    onClick:()=>choisirOutilHs(o)},
    h('span',{className:'fab-outil-num'}, o.type_label+' '+o.numero),
    libelle ? h('span',{className:'fab-outil-lbl'}, libelle) : null,
    o.hs ? outilHsBadge(o.hs) : null);
}

function _outilHsRecherche(){
  const etat = S.outilsHs;
  const inp = h('input',{type:'search', autocomplete:'off', id:'outils-hs-q',
    placeholder:'Numéro ou libellé, ou scannez l\'étiquette', style:{background:'var(--card)'}});
  inp.value = etat.q;
  let minuteur = null;
  inp.addEventListener('input', e => {
    etat.q = e.target.value.trim();
    clearTimeout(minuteur);
    minuteur = setTimeout(chercherOutilHs, 200);
  });
  inp.addEventListener('keydown', e => {
    if(e.key === 'Escape'){ e.preventDefault(); e.stopPropagation(); inp.value = ''; etat.q = ''; chercherOutilHs(); }
  });
  setTimeout(peuplerOutilsHs, 0);
  return h('div',{className:'fab-field'},
    h('label',null,'Autre outil'),
    h('div',{style:{display:'flex', flexWrap:'wrap', gap:'8px', marginBottom:'8px'}},
      etat.natures.map(n => h('button',{type:'button',
        className:'fab-demarrage-btn'+(n.cle === etat.type ? ' is-actif' : ''),
        onClick:()=>{ etat.type = n.cle; etat.res = null; render(); chercherOutilHs(); _outilsHsFocus('outils-hs-q'); }}, n.label))),
    inp,
    h('div',{className:'fab-outil-res', id:'outils-hs-res'}));
}

function renderOutilsHsModal(){
  const etat = S.outilsHs;
  const fermer = ()=>set({outilsHs:null});
  const pret = etat.charge && !etat.erreur;
  let corps;
  if(!etat.charge) corps = h('div',{className:'fab-modal-sub'},'Chargement…');
  else if(etat.erreur) corps = h('div',{className:'fab-modal-sub'}, etat.erreur);
  else {
    const horsPlace = etat.choisi && !etat.outils.includes(etat.choisi) ? etat.choisi : null;
    const motif = h('textarea',{id:'outils-hs-motif', rows:'2', maxlength:'1000',
      placeholder:'Zone ou couleur touchée, casse, usure…'});
    motif.value = etat.motif;
    motif.addEventListener('input', e => { etat.motif = e.target.value; });
    corps = h('div',null,
      h('div',{className:'fab-field'},
        h('label',null,'Outil en place'),
        etat.outils.length ? etat.outils.map(_outilHsCarte)
          : h('div',{className:'fab-field-hint'},'Aucun outil connu en place sur cette machine.')),
      horsPlace ? h('div',{className:'fab-field'}, h('label',null,'Autre outil'), _outilHsCarte(horsPlace)) : null,
      etat.autre ? _outilHsRecherche()
        : h('div',{className:'fab-field'},
            h('button',{type:'button', className:'fab-demarrage-btn',
              onClick:()=>{ etat.autre = true; etat.choisi = null; render(); chercherOutilHs(); _outilsHsFocus('outils-hs-q'); }},
              svgIcon('search',14), horsPlace ? ' Changer' : ' Autre outil')),
      h('div',{className:'fab-field'}, h('label',null,'Motif'), motif));
  }
  return h('div',{className:'fab-modal-overlay', onClick:e=>{ if(e.target===e.currentTarget && !etat.envoi) fermer(); }},
    h('div',{className:'fab-modal'},
      h('div',{className:'fab-modal-title'}, svgIcon('alert',18),' Signaler un outil HS'),
      etat.machine ? h('div',{className:'fab-modal-sub'}, etat.machine+(etat.dossier ? ' · '+etat.dossier : '')) : null,
      corps,
      h('div',{className:'fab-modal-btns'},
        h('button',{type:'button', className:'fab-btn fab-btn-muted fab-btn-sm', disabled:etat.envoi, onClick:fermer},'Annuler'),
        pret ? h('button',{type:'button', className:'fab-btn fab-btn-danger', disabled:etat.envoi, onClick:envoyerOutilHs},
          'Signaler HS') : null)));
}
