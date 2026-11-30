"""MySifa - Explorateur GED : selection multiple, menu contextuel, clavier.

Injecte dans /qualite juste apres GED_JS (qualite_ged_assets.py), dans le meme
<script> : les fonctions sont hoistees et visibles l'une de l'autre. Separe
parce que l'explorateur depassait deja 1 100 lignes.

Inspire des explorateurs de bureau (Finder en colonnes, Explorateur Windows,
Google Drive) :
- clic : selectionne (un dossier s'ouvre aussi a droite, comme dans Finder) ;
  Cmd/Ctrl+clic ajoute ou retire ; Maj+clic prend la plage ; case a cocher au
  survol ; double-clic ouvre un document ;
- clic droit : actions de l'element, de la selection ou du dossier vide ;
- barre de selection : telecharger (ZIP), deplacer vers, couper, corbeille ;
- clavier : fleches (Maj pour etendre), Entree, Espace (apercu), F2, Suppr ou
  Cmd+Retour arriere, Cmd/Ctrl+A, X, V, Z (annule la derniere corbeille), Echap.

Hors adresse, volontairement : la selection et le presse-papiers sont des
gestes en cours, pas des endroits ; la fenetre « Deplacer vers » est une etape
de ce geste (cf. url-etat.md).
"""

GED_SEL_JS = r"""
// ══════════════════════════════════════════════════════════════════════
// Explorateur : selection multiple, menu contextuel, raccourcis clavier
// ══════════════════════════════════════════════════════════════════════

S.ged.sel = {col: -1, keys: [], anchor: null, curseur: null};
S.ged.clip = null;          // {items:[{t:'f'|'d', id}]} : elements coupes
S.ged._garderScroll = false;
S.ged._voirSel = null;
S.ged._cibleEnvoi = null;
S.ged._annuler = null;      // {trash_id} : derniere mise a la corbeille

const GED_MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || '');
const GED_MOD = GED_MAC ? '⌘' : 'Ctrl+';
const GED_SUPPR = GED_MAC ? '⌘⌫' : 'Suppr';

const _gi = d => '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + d + '</svg>';
const GED_ICO = {
  ouvrir:   _gi('<path d="M14 3h7v7"/><path d="M10 14 21 3"/><path d="M21 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5"/>'),
  oeil:     _gi('<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>'),
  dl:       _gi('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>'),
  envoi:    _gi('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>'),
  crayon:   _gi('<path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4z"/>'),
  reglages: _gi('<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>'),
  version:  _gi('<polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/>'),
  lien:     _gi('<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>'),
  ciseaux:  _gi('<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><line x1="20" y1="4" x2="8.12" y2="15.88"/><line x1="14.47" y1="14.48" x2="20" y2="20"/><line x1="8.12" y1="8.12" x2="12" y2="12"/>'),
  coller:   _gi('<path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><rect x="8" y="2" width="8" height="4" rx="1"/>'),
  deplacer: _gi('<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/><polyline points="12 10 15 13 12 16"/><line x1="8" y1="13" x2="15" y2="13"/>'),
  dossier:  _gi('<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/><line x1="12" y1="11" x2="12" y2="17"/><line x1="9" y1="14" x2="15" y2="14"/>'),
  tout:     _gi('<polyline points="9 11 12 14 22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>'),
  aucun:    _gi('<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>'),
  actualiser: _gi('<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>'),
  corbeille: _gi('<polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>'),
};
const GED_COCHE_SVG = '<svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>';

// ─── Etat de la selection ────────────────────────────────────────────
function gedKey(t, id){ return t + ':' + id; }
function gedParseKey(k){ const p = String(k).split(':'); return {t: p[0], id: parseInt(p[1], 10)}; }
function gedSelVide(){ S.ged.sel = {col: -1, keys: [], anchor: null, curseur: null}; }
function gedSelItems(){ return S.ged.sel.keys.map(gedParseKey); }
function gedSelPoser(col, keys, anchor, curseur){
  S.ged.sel = {col, keys, anchor: anchor || keys[keys.length-1] || null,
               curseur: curseur || keys[keys.length-1] || null};
}

// Ordre affiche dans une colonne (dossiers puis fichiers), hors elements virtuels
function gedOrdreCol(i){
  const c = S.ged.cols[i];
  if(!c) return [];
  if(String(S.ged.path[i] || 0) === String(GED_NOTES_ID)) return [];
  return (c.folders || []).filter(f => f.virtuel !== 'notes').map(f => gedKey('d', f.id))
    .concat((c.files || []).filter(f => !f.note).map(f => gedKey('f', f.id)));
}

function gedNomItem(col, it){
  const c = S.ged.cols[col] || {};
  const x = it.t === 'd' ? (c.folders || []).find(f => f.id === it.id)
                         : (c.files || []).find(f => f.id === it.id);
  return x || {};
}

// Appelee en tete de gedRender : un element disparu (supprime, deplace,
// colonne refermee) sort de la selection.
function gedSelNettoyer(){
  const s = S.ged.sel;
  if(s.col < 0) return;
  if(s.col >= S.ged.cols.length || S.ged.mode !== 'browse'){ gedSelVide(); return; }
  const ordre = gedOrdreCol(s.col);
  s.keys = s.keys.filter(k => ordre.indexOf(k) !== -1);
  if(!s.keys.length) gedSelVide();
}

function gedEstSel(i, t, id){
  const s = S.ged.sel;
  if(s.col === i && s.keys.indexOf(gedKey(t, id)) !== -1) return ' sel';
  if(t === 'f' && S.ged.selFile === id) return ' sel';
  return '';
}
function gedEstCoupe(t, id){
  const c = S.ged.clip;
  return (c && c.items.some(x => x.t === t && x.id === id)) ? ' cut' : '';
}
function gedCaseHtml(i, t, id){
  const on = S.ged.sel.col === i && S.ged.sel.keys.indexOf(gedKey(t, id)) !== -1;
  return `<span class="ged-case${on ? ' on' : ''}" role="checkbox" aria-checked="${on}" title="Sélectionner"
    onclick="event.stopPropagation();gedBasculer(${i},'${t}',${id})">${on ? GED_COCHE_SVG : ''}</span>`;
}

// Redessine sans perdre le defilement des colonnes
function gedRendreSel(){ S.ged._garderScroll = true; gedRender(); }

function gedApresRendu(){
  const k = S.ged._voirSel;
  S.ged._voirSel = null;
  if(!k) return;
  const el = document.querySelector('#ged-cols .ged-row[data-k="' + k + '"]');
  if(el) el.scrollIntoView({block: 'nearest', inline: 'nearest'});
}

// Ferme les colonnes a droite de col (clic sur un document, comme Finder)
function gedFermerApres(col){
  if(S.ged.path.length > col + 1){
    S.ged.path = S.ged.path.slice(0, col + 1);
    S.ged.cols = S.ged.cols.slice(0, col + 1);
  }
}

// ─── Souris ──────────────────────────────────────────────────────────
function gedClicLigne(ev, i, t, id){
  const k = gedKey(t, id);
  const s = S.ged.sel;
  const mod = ev.metaKey || ev.ctrlKey;
  if(ev.shiftKey && s.col === i && s.anchor){
    const ordre = gedOrdreCol(i);
    const a = ordre.indexOf(s.anchor), b = ordre.indexOf(k);
    if(a !== -1 && b !== -1){
      const plage = ordre.slice(Math.min(a, b), Math.max(a, b) + 1);
      const keys = mod ? Array.from(new Set(s.keys.concat(plage))) : plage;
      S.ged.sel = {col: i, keys, anchor: s.anchor, curseur: k};
      return gedRendreSel();
    }
  }
  if(mod) return gedBasculer(i, t, id);
  gedSelPoser(i, [k], k);
  if(t === 'd') return gedSelectFolder(i, id);
  gedFermerApres(i);
  gedRendreSel();
}

function gedBasculer(i, t, id){
  const k = gedKey(t, id);
  const s = S.ged.sel;
  const keys = s.col === i ? s.keys.slice() : [];
  const at = keys.indexOf(k);
  if(at === -1) keys.push(k); else keys.splice(at, 1);
  if(keys.length) S.ged.sel = {col: i, keys, anchor: k, curseur: k};
  else gedSelVide();
  gedRendreSel();
}

function gedViderSelection(){
  if(!S.ged.sel.keys.length) return;
  gedSelVide();
  gedRendreSel();
}

function gedToutSel(col){
  const ordre = gedOrdreCol(col);
  if(!ordre.length) return;
  S.ged.sel = {col, keys: ordre.slice(), anchor: ordre[0], curseur: ordre[ordre.length-1]};
  gedRendreSel();
}

// Clic dans le vide d'une colonne : deselectionne
function gedClicVide(ev){
  if(ev.target === ev.currentTarget) gedViderSelection();
}

// ─── Barre de selection (bas de l'explorateur) ───────────────────────
function gedBarreSelHtml(){
  const items = gedSelItems();
  if(!items.length){
    const clip = S.ged.clip
      ? ` · <b>${S.ged.clip.items.length} coupé${S.ged.clip.items.length > 1 ? 's' : ''}</b> : ${GED_MOD}V dans un dossier pour déplacer, Échap pour annuler`
      : '';
    return `<div class="ged-hint-bar">Clic : sélectionner · ${GED_MOD}clic ou Maj+clic : plusieurs · double-clic : ouvrir · clic droit : actions · glisser des fichiers dans une colonne pour les ajouter${clip}</div>`;
  }
  const n = items.length;
  const unFichier = n === 1 && items[0].t === 'f';
  const b = (label, ico, action, cls) =>
    `<button type="button" class="ged-selbar-b${cls ? ' ' + cls : ''}" onclick="${action}">${ico}${escHtml(label)}</button>`;
  return `<div class="ged-selbar">
    <span class="ged-selbar-n">${n} sélectionné${n > 1 ? 's' : ''}</span>
    ${unFichier ? b('Ouvrir', GED_ICO.ouvrir, 'gedOpenFile(' + items[0].id + ')') : ''}
    ${b(n > 1 || items[0].t === 'd' ? 'Télécharger (ZIP)' : 'Télécharger', GED_ICO.dl, 'gedLotZip()')}
    ${b('Déplacer vers…', GED_ICO.deplacer, 'gedChoisirDestination()')}
    ${b('Couper', GED_ICO.ciseaux, 'gedCouper()')}
    ${b('Corbeille', GED_ICO.corbeille, 'gedLotCorbeille()', 'danger')}
    <span class="ged-selbar-sp"></span>
    ${b('Désélectionner', GED_ICO.aucun, 'gedViderSelection()')}
  </div>`;
}

// ─── Actions sur un ou plusieurs elements ────────────────────────────
async function gedMsgErreur(r, def){
  try{ const j = await r.json(); if(j && typeof j.detail === 'string') return j.detail; }catch(e){}
  return def;
}

function gedLotZip(items){
  items = items || gedSelItems();
  if(!items.length) return;
  if(items.length === 1 && items[0].t === 'f'){
    window.location.href = '/api/qualite/ged/files/' + items[0].id + '/download';
    return;
  }
  if(items.length === 1) return gedZip(items[0].id);
  const f = items.filter(x => x.t === 'f').map(x => x.id).join(',');
  const d = items.filter(x => x.t === 'd').map(x => x.id).join(',');
  showToast('Préparation du ZIP…', 'info');
  window.location.href = '/api/qualite/ged/lot/zip?fichiers=' + f + '&dossiers=' + d;
}

async function gedLotCorbeille(col, items){
  if(col === undefined){ col = S.ged.sel.col; items = gedSelItems(); }
  if(!items || !items.length) return;
  let msg;
  if(items.length === 1){
    const x = gedNomItem(col, items[0]);
    const n = (x.nb_files || 0) + (x.nb_folders || 0);
    msg = 'Mettre « ' + (x.nom || 'cet élément') + ' »'
        + (items[0].t === 'd' && n ? ' et son contenu (' + n + ' élément' + (n > 1 ? 's' : '') + ')' : '')
        + ' à la corbeille ?';
  } else {
    msg = 'Mettre ces ' + items.length + ' éléments à la corbeille ?';
  }
  if(!confirm(msg)) return;
  try{
    const r = await api('/api/qualite/ged/lot/corbeille', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        fichiers: items.filter(x => x.t === 'f').map(x => x.id),
        dossiers: items.filter(x => x.t === 'd').map(x => x.id),
      })
    });
    if(!r.ok){ showToast(await gedMsgErreur(r, 'Mise à la corbeille impossible.'), 'danger'); return; }
    const d = await r.json();
    S.ged._annuler = {trash_id: d.trash_id};
    const ds = items.filter(x => x.t === 'd').map(x => x.id);
    const at = S.ged.path.findIndex((id, k) => k > 0 && ds.indexOf(id) !== -1);
    if(at !== -1){ S.ged.path = S.ged.path.slice(0, at); S.ged.cols = S.ged.cols.slice(0, at); }
    if(S.ged.detail && items.some(x => x.t === 'f' && x.id === S.ged.detail.id)){
      S.ged.detail = null; S.ged.selFile = null;
    }
    gedSelVide();
    await gedRefresh();
    showToast((items.length > 1 ? items.length + ' éléments mis' : 'Mis') + ' à la corbeille · ' + GED_MOD + 'Z pour annuler.', 'success');
  }catch(e){ if(e.message !== 'unauth') showToast('Erreur réseau.', 'danger'); }
}

async function gedAnnulerCorbeille(){
  const a = S.ged._annuler;
  S.ged._annuler = null;
  if(!a) return;
  try{
    const r = await api('/api/qualite/ged/trash/' + encodeURIComponent(a.trash_id) + '/restore', {method: 'POST'});
    if(!r.ok){ showToast('Restauration impossible.', 'danger'); return; }
    await gedRefresh();
    showToast('Restauré.', 'success');
  }catch(e){ if(e.message !== 'unauth') showToast('Erreur réseau.', 'danger'); }
}

async function gedDeplacerLot(items, cible){
  cible = cible || 0;
  let ok = 0, err = null;
  for(const it of items){
    if(it.t === 'd' && it.id === cible){ err = 'Un dossier ne peut pas aller dans lui-même.'; continue; }
    const url = it.t === 'd' ? '/api/qualite/ged/folders/' + it.id : '/api/qualite/ged/files/' + it.id;
    const body = it.t === 'd' ? {move: true, parent_id: cible || null} : {move: true, folder_id: cible || null};
    try{
      const r = await api(url, {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
      if(r.ok){
        ok++;
        if(it.t === 'd'){
          const at = S.ged.path.indexOf(it.id);
          if(at > 0){ S.ged.path = S.ged.path.slice(0, at); S.ged.cols = S.ged.cols.slice(0, at); }
        }
      } else {
        err = await gedMsgErreur(r, 'Déplacement impossible.');
      }
    }catch(e){
      if(e.message === 'unauth') return;
      err = 'Erreur réseau.';
    }
  }
  gedSelVide();
  S.ged.clip = null;
  await gedRefresh();
  if(ok) showToast(ok > 1 ? ok + ' éléments déplacés.' : 'Déplacé.', 'success');
  if(err) showToast(err, 'danger');
}

function gedCouper(items){
  items = items || gedSelItems();
  if(!items.length) return;
  S.ged.clip = {items: items.slice()};
  gedRendreSel();
  showToast((items.length > 1 ? items.length + ' éléments coupés' : 'Élément coupé')
            + ' · ' + GED_MOD + 'V dans un dossier pour le déplacer.', 'info');
}

function gedColler(cible){
  if(!S.ged.clip) return;
  gedDeplacerLot(S.ged.clip.items, cible);
}

// Dossier vise par Coller au clavier : celui de la colonne active
function gedDossierDeTravail(){
  const s = S.ged.sel;
  if(s.col >= 0){
    const items = gedSelItems();
    if(items.length === 1 && items[0].t === 'd') return items[0].id;
    return S.ged.path[s.col] || 0;
  }
  return gedCwd();
}

async function gedRenommer(col, it){
  if(it.t === 'd') return gedRenameFolder(col, it.id);
  const x = gedNomItem(col, it);
  const nom = prompt('Renommer le document :', x.nom || '');
  if(nom === null || !nom.trim() || nom.trim() === x.nom) return;
  try{
    const r = await api('/api/qualite/ged/files/' + it.id, {
      method: 'PUT', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({nom: nom.trim()})
    });
    if(!r.ok){ showToast(await gedMsgErreur(r, 'Renommage impossible.'), 'danger'); return; }
    S.ged._garderScroll = true;
    await gedRefresh();
    showToast('Renommé.', 'success');
  }catch(e){ if(e.message !== 'unauth') showToast('Erreur réseau.', 'danger'); }
}

async function gedNouveauDossierDans(parent, col){
  const nom = prompt('Nom du nouveau dossier :', '');
  if(nom === null) return;
  if(!nom.trim()){ showToast('Nom vide.', 'danger'); return; }
  try{
    const r = await api('/api/qualite/ged/folders', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({parent_id: parent || null, nom: nom.trim()})
    });
    if(!r.ok){ showToast(await gedMsgErreur(r, 'Création impossible.'), 'danger'); return; }
    const d = await r.json();
    // Le dossier parent n'est pas forcement ouvert (clic droit sur une ligne) :
    // on l'ouvre pour montrer le nouveau dossier, selectionne.
    const ouvert = S.ged.path.indexOf(parent || 0);
    if(ouvert === -1 && parent) await gedSelectFolder(col, parent);
    else await gedRefresh();
    const c2 = S.ged.path.indexOf(parent || 0);
    if(c2 !== -1 && d && d.id){
      gedSelPoser(c2, [gedKey('d', d.id)]);
      S.ged._voirSel = gedKey('d', d.id);
      gedRendreSel();
    }
    showToast('Dossier créé.', 'success');
  }catch(e){ if(e.message !== 'unauth') showToast('Erreur réseau.', 'danger'); }
}

function gedEnvoyerDans(fid){
  S.ged._cibleEnvoi = fid || 0;
  const inp = document.getElementById('ged-file-input');
  if(inp) inp.click();
}
function gedCibleEnvoi(){
  const c = S.ged._cibleEnvoi;
  S.ged._cibleEnvoi = null;
  return c === null || c === undefined ? gedCwd() : c;
}

function gedCopierLien(dossier, fichier){
  const url = location.origin + '/qualite?vue=certifications&section=explorateur'
    + (dossier ? '&dossier=' + dossier : '') + (fichier ? '&fichier=' + fichier : '');
  const fini = () => showToast('Lien copié.', 'success');
  if(navigator.clipboard && navigator.clipboard.writeText){
    navigator.clipboard.writeText(url).then(fini, () => prompt('Lien :', url));
  } else {
    prompt('Lien :', url);
  }
}

// ─── Fenetre « Deplacer vers » ───────────────────────────────────────
async function gedChoisirDestination(items){
  items = items || gedSelItems();
  if(!items.length) return;
  let d;
  try{
    const r = await api('/api/qualite/ged/tree');
    if(!r.ok){ showToast('Arborescence indisponible.', 'danger'); return; }
    d = await r.json();
  }catch(e){ if(e.message !== 'unauth') showToast('Erreur réseau.', 'danger'); return; }
  const enfants = {};
  (d.folders || []).forEach(f => { const p = f.parent_id || 0; (enfants[p] = enfants[p] || []).push(f); });
  const exclus = new Set(items.filter(x => x.t === 'd').map(x => x.id));
  const lignes = [{id: 0, nom: 'Racine', niv: 0, off: false}];
  (function parcourir(pid, niv, off){
    (enfants[pid] || []).forEach(f => {
      const o = off || exclus.has(f.id);   // un dossier deplace et sa descendance
      lignes.push({id: f.id, nom: f.nom, niv, off: o});
      parcourir(f.id, niv + 1, o);
    });
  })(0, 1, false);
  S.ged._dest = {items, lignes, choix: null, q: ''};
  const n = items.length;
  _refMroot().innerHTML = `
    <div class="modal-backdrop" onclick="if(event.target===this)closeMroot()">
      <div class="modal" style="max-width:460px">
        <div class="modal-hd"><h3>Déplacer ${n > 1 ? n + ' éléments' : '« ' + escHtml(gedNomItem(S.ged.sel.col, items[0]).nom || 'l\'élément') + ' »'} vers…</h3>
          <button class="modal-x" onclick="closeMroot()">&times;</button></div>
        <div class="modal-bd">
          <input type="text" id="ged-dest-q" class="ged-dest-q" placeholder="Filtrer les dossiers par nom…" autocomplete="off"
                 oninput="S.ged._dest.q=this.value;gedDestListe()" onkeydown="gedDestClavier(event)">
          <div class="ged-dest-list" id="ged-dest-list"></div>
        </div>
        <div class="modal-ft">
          <button class="btn btn-ghost" onclick="closeMroot()">Annuler</button>
          <button class="btn btn-accent" id="ged-dest-ok" disabled onclick="gedDestValider()">Déplacer ici</button>
        </div>
      </div>
    </div>`;
  gedDestListe();
  requestAnimationFrame(() => { const q = document.getElementById('ged-dest-q'); if(q) q.focus(); });
}

function gedDestVisibles(){
  const D = S.ged._dest;
  if(!D) return [];
  const q = (D.q || '').trim().toLowerCase();
  return D.lignes.filter(l => !q || l.id === 0 || String(l.nom).toLowerCase().indexOf(q) !== -1);
}

function gedDestListe(){
  const D = S.ged._dest;
  const box = document.getElementById('ged-dest-list');
  if(!D || !box) return;
  const q = (D.q || '').trim();
  const vis = gedDestVisibles();
  box.innerHTML = vis.length > 1 || !q ? vis.map(l => `
    <div class="ged-dest-row${l.off ? ' off' : ''}${D.choix === l.id ? ' on' : ''}" data-id="${l.id}"
         style="padding-left:${10 + (q ? 0 : l.niv * 16)}px"
         ${l.off ? 'title="Un dossier ne peut pas aller dans lui-même"' : `onclick="gedDestChoisir(${l.id})" ondblclick="gedDestChoisir(${l.id});gedDestValider()"`}>
      <span class="ged-row-ico folder">${GED_FOLDER_SVG}</span>
      <span class="ged-row-name">${escHtml(l.nom)}</span>
    </div>`).join('')
    : `<div class="ged-col-empty">Aucun dossier pour « ${escHtml(q)} »</div>`;
  const ok = document.getElementById('ged-dest-ok');
  if(ok) ok.disabled = D.choix === null;
  const sel = box.querySelector('.ged-dest-row.on');
  if(sel) sel.scrollIntoView({block: 'nearest'});
}

function gedDestChoisir(id){
  const D = S.ged._dest;
  if(!D) return;
  const l = D.lignes.find(x => x.id === id);
  if(!l || l.off) return;
  D.choix = id;
  gedDestListe();
}

function gedDestClavier(e){
  const D = S.ged._dest;
  if(!D) return;
  if(e.key === 'ArrowDown' || e.key === 'ArrowUp'){
    e.preventDefault();
    const vis = gedDestVisibles().filter(l => !l.off);
    if(!vis.length) return;
    let i = vis.findIndex(l => l.id === D.choix);
    i = i === -1 ? (e.key === 'ArrowDown' ? 0 : vis.length - 1)
                 : Math.max(0, Math.min(vis.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)));
    D.choix = vis[i].id;
    gedDestListe();
  } else if(e.key === 'Enter'){
    e.preventDefault();
    if(D.choix !== null) gedDestValider();
  } else if(e.key === 'Escape'){
    e.preventDefault();
    if(D.q){ D.q = ''; e.target.value = ''; gedDestListe(); } else closeMroot();
  }
}

function gedDestValider(){
  const D = S.ged._dest;
  if(!D || D.choix === null) return;
  S.ged._dest = null;
  closeMroot();
  gedDeplacerLot(D.items, D.choix);
}

// ─── Menu contextuel ─────────────────────────────────────────────────
function gedMenuFermer(){
  const m = document.getElementById('ged-ctx');
  if(m) m.remove();
}

function gedMenuOuvrir(x, y, entrees){
  gedMenuFermer();
  const m = document.createElement('div');
  m.id = 'ged-ctx';
  m.className = 'ged-ctx';
  m.setAttribute('role', 'menu');
  entrees.forEach(e => {
    if(!e) return;
    if(e === '-'){ const s = document.createElement('div'); s.className = 'ged-ctx-sep'; m.appendChild(s); return; }
    if(e.titre !== undefined){
      const h = document.createElement('div'); h.className = 'ged-ctx-hd'; h.textContent = e.titre;
      m.appendChild(h); return;
    }
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'ged-ctx-it' + (e.danger ? ' danger' : '');
    b.setAttribute('role', 'menuitem');
    b.innerHTML = e.ico || '';     // icone : constante du module, jamais une saisie
    const l = document.createElement('span'); l.className = 'ged-ctx-lbl'; l.textContent = e.label; b.appendChild(l);
    if(e.kbd){ const k = document.createElement('span'); k.className = 'ged-ctx-kbd'; k.textContent = e.kbd; b.appendChild(k); }
    if(e.off) b.disabled = true;
    b.onclick = () => { gedMenuFermer(); e.action(); };
    m.appendChild(b);
  });
  m.addEventListener('keydown', gedMenuClavier);
  m.addEventListener('contextmenu', ev => ev.preventDefault());
  document.body.appendChild(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.max(6, Math.min(x, window.innerWidth - r.width - 6)) + 'px';
  m.style.top = Math.max(6, (y + r.height > window.innerHeight - 6) ? y - r.height : y) + 'px';
  const first = m.querySelector('.ged-ctx-it:not([disabled])');
  if(first) first.focus({preventScroll: true});
}

function gedMenuClavier(e){
  const m = document.getElementById('ged-ctx');
  if(!m) return;
  const its = Array.from(m.querySelectorAll('.ged-ctx-it:not([disabled])'));
  const i = its.indexOf(document.activeElement);
  if(e.key === 'ArrowDown' || e.key === 'ArrowUp'){
    e.preventDefault(); e.stopPropagation();
    const n = its.length;
    its[(i + (e.key === 'ArrowDown' ? 1 : -1) + n) % n].focus();
  } else if(e.key === 'Home' || e.key === 'End'){
    e.preventDefault(); e.stopPropagation();
    its[e.key === 'Home' ? 0 : its.length - 1].focus();
  } else if(e.key === 'Escape' || e.key === 'Tab'){
    e.preventDefault(); e.stopPropagation();
    gedMenuFermer();
  } else if(e.key === 'Enter' || e.key === ' '){
    e.stopPropagation();   // le bouton se declenche seul ; le clavier de l'explorateur n'y touche pas
  }
}

function gedEntreesFichier(col, id){
  const it = {t: 'f', id};
  const f = gedNomItem(col, it);
  return [
    {titre: f.nom || 'Document'},
    {label: 'Ouvrir', kbd: 'Entrée', ico: GED_ICO.ouvrir, action: () => gedOpenFile(id)},
    gedIsPreviewable(f.ext) ? {label: 'Aperçu', kbd: 'Espace', ico: GED_ICO.oeil, action: () => gedPreview(id)} : null,
    {label: 'Télécharger', ico: GED_ICO.dl, action: () => { window.location.href = '/api/qualite/ged/files/' + id + '/download'; }},
    '-',
    {label: 'Renommer', kbd: 'F2', ico: GED_ICO.crayon, action: () => gedRenommer(col, it)},
    {label: 'Modifier les propriétés', ico: GED_ICO.reglages, action: () => gedEditMeta(id)},
    {label: 'Nouvelle version', ico: GED_ICO.version, action: () => gedAskVersion(id)},
    {label: 'Copier le lien', ico: GED_ICO.lien, action: () => gedCopierLien(S.ged.path[col] || 0, id)},
    '-',
    {label: 'Couper', kbd: GED_MOD + 'X', ico: GED_ICO.ciseaux, action: () => gedCouper([it])},
    {label: 'Déplacer vers…', ico: GED_ICO.deplacer, action: () => gedChoisirDestination([it])},
    '-',
    {label: 'Mettre à la corbeille', kbd: GED_SUPPR, ico: GED_ICO.corbeille, danger: true, action: () => gedLotCorbeille(col, [it])},
  ];
}

function gedEntreesDossier(col, id){
  const it = {t: 'd', id};
  const f = gedNomItem(col, it);
  const clip = S.ged.clip;
  return [
    {titre: f.nom || 'Dossier'},
    {label: 'Ouvrir', kbd: 'Entrée', ico: GED_ICO.ouvrir, action: () => gedEntrerDossier(col, id)},
    {label: 'Nouveau sous-dossier', ico: GED_ICO.dossier, action: () => gedNouveauDossierDans(id, col)},
    {label: 'Envoyer des fichiers ici', ico: GED_ICO.envoi, action: () => gedEnvoyerDans(id)},
    clip ? {label: 'Coller ici (' + clip.items.length + ')', kbd: GED_MOD + 'V', ico: GED_ICO.coller, action: () => gedColler(id)} : null,
    '-',
    {label: 'Renommer', kbd: 'F2', ico: GED_ICO.crayon, action: () => gedRenommer(col, it)},
    {label: 'Propriétés', ico: GED_ICO.reglages, action: () => gedFolderProps(id)},
    {label: 'Télécharger en ZIP', ico: GED_ICO.dl, action: () => gedZip(id)},
    {label: 'Copier le lien', ico: GED_ICO.lien, action: () => gedCopierLien(id, null)},
    '-',
    {label: 'Couper', kbd: GED_MOD + 'X', ico: GED_ICO.ciseaux, action: () => gedCouper([it])},
    {label: 'Déplacer vers…', ico: GED_ICO.deplacer, action: () => gedChoisirDestination([it])},
    '-',
    {label: 'Mettre à la corbeille', kbd: GED_SUPPR, ico: GED_ICO.corbeille, danger: true, action: () => gedLotCorbeille(col, [it])},
  ];
}

function gedEntreesLot(col, items){
  return [
    {titre: items.length + ' éléments sélectionnés'},
    {label: 'Télécharger en ZIP', ico: GED_ICO.dl, action: () => gedLotZip(items)},
    {label: 'Couper', kbd: GED_MOD + 'X', ico: GED_ICO.ciseaux, action: () => gedCouper(items)},
    {label: 'Déplacer vers…', ico: GED_ICO.deplacer, action: () => gedChoisirDestination(items)},
    '-',
    {label: 'Tout sélectionner', kbd: GED_MOD + 'A', ico: GED_ICO.tout, action: () => gedToutSel(col)},
    {label: 'Désélectionner', kbd: 'Échap', ico: GED_ICO.aucun, action: () => gedViderSelection()},
    '-',
    {label: 'Mettre à la corbeille', kbd: GED_SUPPR, ico: GED_ICO.corbeille, danger: true, action: () => gedLotCorbeille(col, items)},
  ];
}

function gedEntreesColonne(col){
  const fid = S.ged.path[col] || 0;
  const c = S.ged.cols[col] || {};
  const clip = S.ged.clip;
  return [
    {titre: col === 0 ? 'Racine' : ((c.folder && c.folder.nom) || 'Dossier')},
    {label: 'Nouveau dossier', ico: GED_ICO.dossier, action: () => gedNouveauDossierDans(fid, col)},
    {label: 'Envoyer des fichiers ici', ico: GED_ICO.envoi, action: () => gedEnvoyerDans(fid)},
    clip ? {label: 'Coller ici (' + clip.items.length + ')', kbd: GED_MOD + 'V', ico: GED_ICO.coller, action: () => gedColler(fid)} : null,
    '-',
    {label: 'Tout sélectionner', kbd: GED_MOD + 'A', ico: GED_ICO.tout, off: !gedOrdreCol(col).length, action: () => gedToutSel(col)},
    {label: 'Télécharger en ZIP', ico: GED_ICO.dl, action: () => gedZip(fid)},
    fid ? {label: 'Propriétés du dossier', ico: GED_ICO.reglages, action: () => gedFolderProps(fid)} : null,
    {label: 'Copier le lien', ico: GED_ICO.lien, action: () => gedCopierLien(fid, null)},
    '-',
    {label: 'Actualiser', ico: GED_ICO.actualiser, action: () => gedRefresh()},
  ];
}

function gedMenuContexte(ev){
  if(gedActiveTab() !== 'explorer' || S.ged.mode !== 'browse') return;
  const wrap = ev.target.closest && ev.target.closest('#ged-cols');
  if(!wrap) return;
  const colEl = ev.target.closest('.ged-col[data-col]');
  if(!colEl) return;          // colonne « Mes notes » : menu du navigateur sur ses liens
  const col = parseInt(colEl.getAttribute('data-col'), 10);
  ev.preventDefault();
  const row = ev.target.closest('.ged-row[data-k]');
  if(!row) return gedMenuOuvrir(ev.clientX, ev.clientY, gedEntreesColonne(col));
  const k = row.getAttribute('data-k');
  const s = S.ged.sel;
  // Comme dans un explorateur de bureau : clic droit hors de la selection =
  // la selection devient cet element.
  if(!(s.col === col && s.keys.indexOf(k) !== -1)){
    gedSelPoser(col, [k], k);
    gedRendreSel();
  }
  const items = gedSelItems();
  if(items.length > 1) return gedMenuOuvrir(ev.clientX, ev.clientY, gedEntreesLot(col, items));
  const it = items[0];
  gedMenuOuvrir(ev.clientX, ev.clientY, it.t === 'd' ? gedEntreesDossier(col, it.id) : gedEntreesFichier(col, it.id));
}

// ─── Clavier ─────────────────────────────────────────────────────────
let _gedNavJeton = 0;

// Dossier pointe au clavier : son contenu s'affiche a droite (Finder)
async function gedApercuDossier(col, id){
  const j = ++_gedNavJeton;
  const c = await gedFetchCol(id);
  if(j !== _gedNavJeton || !c) return;
  S.ged.path = S.ged.path.slice(0, col + 1).concat([id]);
  S.ged.cols = S.ged.cols.slice(0, col + 1).concat([c]);
  gedRender();
}

// Entree / fleche droite sur un dossier : on y descend, premier element choisi
async function gedEntrerDossier(col, id){
  if(S.ged.path[col + 1] !== id){
    const j = ++_gedNavJeton;
    const c = await gedFetchCol(id);
    if(j !== _gedNavJeton || !c) return;
    S.ged.path = S.ged.path.slice(0, col + 1).concat([id]);
    S.ged.cols = S.ged.cols.slice(0, col + 1).concat([c]);
  }
  const ordre = gedOrdreCol(col + 1);
  if(!ordre.length){ gedSelPoser(col, [gedKey('d', id)]); gedRender(); return; }
  gedSelPoser(col + 1, [ordre[0]]);
  S.ged._voirSel = ordre[0];
  const p = gedParseKey(ordre[0]);
  if(p.t === 'd') return gedApercuDossier(col + 1, p.id);
  gedRender();
}

function gedColActive(){
  const s = S.ged.sel;
  return s.col >= 0 ? s.col : Math.max(0, S.ged.cols.length - 1);
}

function gedDeplacerCurseur(dir, etendre){
  const col = gedColActive();
  const ordre = gedOrdreCol(col);
  if(!ordre.length) return;
  const s = S.ged.sel;
  const cur = (s.col === col && s.keys.length) ? (s.curseur || s.keys[s.keys.length - 1]) : null;
  let idx = cur ? ordre.indexOf(cur) : -1;
  idx = idx === -1 ? (dir > 0 ? 0 : ordre.length - 1) : Math.max(0, Math.min(ordre.length - 1, idx + dir));
  const k = ordre[idx];
  if(etendre && s.col === col && s.anchor){
    const a = Math.max(0, ordre.indexOf(s.anchor));
    S.ged.sel = {col, keys: ordre.slice(Math.min(a, idx), Math.max(a, idx) + 1), anchor: s.anchor, curseur: k};
  } else {
    gedSelPoser(col, [k], k, k);
  }
  S.ged._voirSel = k;
  const it = gedParseKey(k);
  if(!etendre && it.t === 'd') return gedApercuDossier(col, it.id);
  if(!etendre) gedFermerApres(col);
  gedRendreSel();
}

function gedSaisie(t){
  return !!(t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)));
}

function gedClavier(e){
  if(gedActiveTab() !== 'explorer' || S.ged.mode !== 'browse') return;
  if(!document.getElementById('ged-cols')) return;
  if(document.getElementById('ged-ctx')) return;
  const mr = document.getElementById('mroot');
  if(mr && mr.innerHTML.trim()){
    // Espace referme l'apercu ouvert par Espace, comme un coup d'oeil
    if(e.key === ' ' && !gedSaisie(e.target) && mr.querySelector('.ged-modal-preview')){
      e.preventDefault(); closeMroot();
    }
    return;
  }
  if(S.ged.detail || gedSaisie(e.target)) return;
  const mod = e.metaKey || e.ctrlKey;
  const s = S.ged.sel;
  const items = gedSelItems();
  const k = e.key;
  if(mod && !e.altKey){
    const l = k.toLowerCase();
    if(l === 'a'){ e.preventDefault(); gedToutSel(gedColActive()); return; }
    if(l === 'x'){ if(items.length){ e.preventDefault(); gedCouper(); } return; }
    if(l === 'v'){ if(S.ged.clip){ e.preventDefault(); gedColler(gedDossierDeTravail()); } return; }
    if(l === 'z' && !e.shiftKey){ if(S.ged._annuler){ e.preventDefault(); gedAnnulerCorbeille(); } return; }
  }
  if(k === 'Escape'){
    if(items.length){ e.preventDefault(); gedViderSelection(); }
    else if(S.ged.clip){ e.preventDefault(); S.ged.clip = null; gedRendreSel(); }
    return;
  }
  if(k === 'ArrowDown' || k === 'ArrowUp'){
    e.preventDefault();
    gedDeplacerCurseur(k === 'ArrowDown' ? 1 : -1, e.shiftKey);
    return;
  }
  if(k === 'ArrowRight' || k === 'Enter'){
    if(items.length !== 1) return;
    e.preventDefault();
    if(items[0].t === 'd') gedEntrerDossier(s.col, items[0].id);
    else if(k === 'Enter') gedOpenFile(items[0].id);
    return;
  }
  if(k === 'ArrowLeft'){
    if(s.col <= 0) return;
    e.preventDefault();
    const parent = gedKey('d', S.ged.path[s.col]);
    gedFermerApres(s.col);
    gedSelPoser(s.col - 1, [parent]);
    S.ged._voirSel = parent;
    gedRendreSel();
    return;
  }
  if(k === ' '){
    if(items.length !== 1 || items[0].t !== 'f') return;
    e.preventDefault();
    const f = gedNomItem(s.col, items[0]);
    if(gedIsPreviewable(f.ext)) gedPreview(items[0].id); else gedOpenFile(items[0].id);
    return;
  }
  if(k === 'F2'){
    if(items.length === 1){ e.preventDefault(); gedRenommer(s.col, items[0]); }
    return;
  }
  if(k === 'Delete' || (k === 'Backspace' && e.metaKey)){
    if(items.length){ e.preventDefault(); gedLotCorbeille(); }
  }
}

if(!window.__gedSelLie){
  window.__gedSelLie = true;
  document.addEventListener('keydown', gedClavier);
  document.addEventListener('contextmenu', gedMenuContexte);
  document.addEventListener('mousedown', ev => {
    const m = document.getElementById('ged-ctx');
    if(m && !m.contains(ev.target)) gedMenuFermer();
  }, true);
  window.addEventListener('blur', gedMenuFermer);
  window.addEventListener('resize', gedMenuFermer);
  document.addEventListener('scroll', ev => {
    const m = document.getElementById('ged-ctx');
    if(m && !m.contains(ev.target)) gedMenuFermer();
  }, true);
}

(function injectGedSelCSS(){
  if(document.getElementById('ged-sel-css')) return;
  const st = document.createElement('style');
  st.id = 'ged-sel-css';
  st.textContent = `
  .ged-row{padding-left:4px}
  .ged-case{flex:0 0 16px;width:16px;height:16px;display:flex;align-items:center;justify-content:center;
    border:1.5px solid var(--border);border-radius:4px;background:var(--card);color:white;opacity:0;
    transition:opacity .12s,background .12s,border-color .12s}
  .ged-case:hover{border-color:var(--accent)}
  .ged-case.on{background:var(--accent);border-color:var(--accent);opacity:1}
  .ged-row:hover .ged-case,.ged-sel-active .ged-case{opacity:1}
  @media (hover:none){ .ged-case{opacity:1} }
  .ged-row.sel{background:var(--accent-bg);color:var(--accent)}
  .ged-row.cut{opacity:.45}
  .ged-row.cut .ged-row-name{font-style:italic}

  .ged-selbar{display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding:7px 12px;
    border-top:1px solid var(--border);background:var(--accent-bg)}
  .ged-selbar-n{font-size:12px;font-weight:700;color:var(--accent);margin-right:6px}
  .ged-selbar-b{display:inline-flex;align-items:center;gap:5px;padding:5px 10px;font-size:11.5px;font-weight:600;
    border-radius:8px;border:1px solid var(--border);background:var(--card);color:var(--text2);cursor:pointer;
    font-family:inherit;transition:color .12s,border-color .12s}
  .ged-selbar-b:hover{border-color:var(--accent);color:var(--accent)}
  .ged-selbar-b.danger:hover{border-color:var(--danger);color:var(--danger)}
  .ged-selbar-sp{flex:1}

  .ged-ctx{position:fixed;z-index:9500;min-width:230px;max-width:300px;padding:5px;background:var(--card);
    border:1px solid var(--border);border-radius:10px;box-shadow:0 12px 36px rgba(0,0,0,.28);font-size:12.5px;
    animation:gedFade .1s ease-out}
  .ged-ctx-hd{padding:6px 10px 5px;font-size:10.5px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;
    color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .ged-ctx-it{display:flex;align-items:center;gap:9px;width:100%;padding:7px 10px;border:none;border-radius:7px;
    background:transparent;color:var(--text2);font:inherit;text-align:left;cursor:pointer}
  .ged-ctx-it:hover,.ged-ctx-it:focus{background:var(--accent-bg);color:var(--accent);outline:none}
  .ged-ctx-it.danger:hover,.ged-ctx-it.danger:focus{background:color-mix(in srgb,var(--danger) 12%,transparent);color:var(--danger)}
  .ged-ctx-it[disabled]{opacity:.4;cursor:default;background:transparent;color:var(--text2)}
  .ged-ctx-it svg{flex:0 0 auto}
  .ged-ctx-lbl{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .ged-ctx-kbd{flex:0 0 auto;font-size:10.5px;color:var(--muted);font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
  .ged-ctx-sep{height:1px;background:var(--border);margin:4px 6px}

  .modal-bd input.ged-dest-q{background:var(--card);margin-bottom:10px}
  .ged-dest-list{max-height:50vh;overflow-y:auto;border:1px solid var(--border);border-radius:8px;padding:4px;background:var(--card)}
  .ged-dest-row{display:flex;align-items:center;gap:7px;padding:6px 10px;border-radius:6px;cursor:pointer;
    color:var(--text2);font-size:12.5px;user-select:none}
  .ged-dest-row:hover{background:var(--accent-bg);color:var(--accent)}
  .ged-dest-row.on{background:var(--accent);color:white}
  .ged-dest-row.on .ged-row-ico.folder{color:white}
  .ged-dest-row.off{opacity:.4;cursor:not-allowed}
  .ged-dest-row.off:hover{background:transparent;color:var(--text2)}
  `;
  document.head.appendChild(st);
})();
"""
