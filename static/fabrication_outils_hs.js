/* Saisie Prod — signaler HS un outil en place, à tout moment du dossier.

   La case « Signaler HS » du changement d'outil ne suffit pas pour un cliché :
   le « Changement Cliché » n'est presque jamais saisi. Le bouton de la
   colonne de gauche liste ce qui est en place sur la machine (plaque, cliché…), d'après
   GET /api/fabrication/outils/en-place : aucune nature n'est écrite ici.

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
  const etat = {charge:false, outils:[], choisi:null, motif:'', erreur:'', envoi:false};
  fabPauseAutoRefresh(180000);
  set({outilsHs:etat});
  try{
    const d = await apiFetch('/api/fabrication/outils/en-place?machine_id='+encodeURIComponent(_outilsHsMachineId()||''));
    etat.outils = d.outils || [];
    etat.machine = d.machine; etat.dossier = d.dossier;
    const libres = etat.outils.filter(o => !o.hs);
    if(libres.length === 1) etat.choisi = libres[0].id;
  }catch(e){ etat.erreur = e.message; }
  etat.charge = true;
  if(S.outilsHs === etat) render();
}

async function envoyerOutilHs(){
  const etat = S.outilsHs;
  if(!etat || etat.envoi) return;
  const motif = String(etat.motif||'').trim();
  if(!etat.choisi){ showToast('Choisissez l\'outil HS.','danger'); return; }
  if(!motif){
    showToast('Motif obligatoire pour signaler un outil HS.','danger');
    const m = document.getElementById('outils-hs-motif'); if(m) m.focus();
    return;
  }
  etat.envoi = true; render();
  try{
    const r = await apiFetch('/api/fabrication/outils/hs',{
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({outil_id:etat.choisi, motif:motif, machine_id:_outilsHsMachineId()}),
    });
    set({outilsHs:null});
    showToast(r.outil.type_label+' '+r.outil.numero+' signalé HS.');
  }catch(e){
    etat.envoi = false; render();
    showToast('Erreur : '+e.message,'danger');
  }
}

function renderOutilsHsModal(){
  const etat = S.outilsHs;
  const fermer = ()=>set({outilsHs:null});
  let corps;
  if(!etat.charge) corps = h('div',{className:'fab-modal-sub'},'Chargement…');
  else if(etat.erreur) corps = h('div',{className:'fab-modal-sub'}, etat.erreur);
  else if(!etat.outils.length) corps = h('div',{className:'fab-modal-sub'},
    'Aucun outil connu en place sur cette machine. Signalez-le depuis MyProd › Outils.');
  else {
    const motif = h('textarea',{id:'outils-hs-motif', rows:'2', maxlength:'1000',
      placeholder:'Couleur ou zone touchée, casse, usure…'});
    motif.value = etat.motif;
    motif.addEventListener('input', e => { etat.motif = e.target.value; });
    corps = h('div',null,
      h('div',{className:'fab-field'},
        h('label',null,'Outil en place'),
        etat.outils.map(o => {
          const actif = etat.choisi === o.id;
          return h('button',{type:'button', className:'fab-outil-item', disabled:!!o.hs,
            'aria-pressed':String(actif),
            style:{width:'100%', marginBottom:'6px', borderRadius:'10px',
              border:'1px solid '+(actif?'var(--danger)':'var(--border)'), background:'var(--bg)'},
            onClick:()=>{ etat.choisi = o.id; render();
              requestAnimationFrame(()=>{ const m = document.getElementById('outils-hs-motif'); if(m) m.focus(); }); }},
            h('span',{className:'fab-outil-num'}, o.type_label+' '+o.numero),
            o.label ? h('span',{className:'fab-outil-lbl'}, o.label) : null,
            o.hs ? outilHsBadge(o.hs) : null);
        })),
      h('div',{className:'fab-field'}, h('label',null,'Motif'), motif));
  }
  const possible = etat.charge && etat.outils.some(o => !o.hs);
  return h('div',{className:'fab-modal-overlay', onClick:e=>{ if(e.target===e.currentTarget && !etat.envoi) fermer(); }},
    h('div',{className:'fab-modal'},
      h('div',{className:'fab-modal-title'}, svgIcon('alert',18),' Signaler un outil HS'),
      etat.machine ? h('div',{className:'fab-modal-sub'}, etat.machine+(etat.dossier ? ' · '+etat.dossier : '')) : null,
      corps,
      h('div',{className:'fab-modal-btns'},
        h('button',{type:'button', className:'fab-btn fab-btn-muted fab-btn-sm', disabled:etat.envoi, onClick:fermer},'Annuler'),
        possible ? h('button',{type:'button', className:'fab-btn fab-btn-danger', disabled:etat.envoi, onClick:envoyerOutilHs},
          'Signaler HS') : null)));
}
