/*
 * MySifa — Planning RH › RH › Heures : récapitulatif du mois pour la paie.
 *
 * Chargé AVANT le script principal de /planning-rh : il ne fait que déclarer
 * des fonctions. S, api(), render(), toast(), icon(), escHtml()… appartiennent
 * au script principal. API : app/routers/planning_rh_heures.py.
 *
 * Les heures arrivent en minutes ; rien n'est recalculé ici.
 */

function prhHrEtat() {
  if (!S.hr) S.hr = { mois: '', data: null, charge: false, enCours: false, ouvert: null, detail: null, semaines: {}, form: null, onglet: 'regles' };
  if (!S.hr.mois) S.hr.mois = prhHrMoisCourant();
  return S.hr;
}
function prhHrMoisCourant() { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0'); }
function prhHrMoisTxt(m) {
  const [a, n] = m.split('-').map(Number);
  const t = new Date(a, n - 1, 1).toLocaleDateString('fr-FR', { month: 'long', year: 'numeric' });
  return t.charAt(0).toUpperCase() + t.slice(1);
}
function prhHrDuree(m) {
  if (!m) return '–';
  const a = Math.abs(m);
  return (m < 0 ? '-' : '') + Math.floor(a / 60) + 'h' + String(a % 60).padStart(2, '0');
}
function prhHrJours(n) { return n ? String(n).replace('.', ',') : '–'; }
function prhHrDate(iso) { return new Date(iso + 'T12:00:00').toLocaleDateString('fr-FR', { weekday: 'short', day: '2-digit', month: '2-digit' }); }
function prhHrPct(v) { return String(v || '').replace('.', ','); }

// ── Chargement ────────────────────────────────────────────────────
async function prhHrCharger() {
  const h = prhHrEtat();
  h.enCours = true;
  const mois = h.mois;
  try {
    const d = await api('/heures?mois=' + mois);
    if (h.mois !== mois) return;
    h.data = d;
    if (h.ouvert && d.salaries.some(s => s.user_id === h.ouvert)) h.detail = await api('/heures/salarie/' + h.ouvert + '?mois=' + mois);
    else { h.ouvert = null; h.detail = null; }
    h.erreur = '';
  } catch (e) { h.erreur = e.message || 'Chargement impossible.'; }
  finally { if (h.mois === mois) { h.charge = true; h.enCours = false; if (S.tab === 'heures') render(); } }
}
function prhHrMois(delta) {
  const h = prhHrEtat();
  const [a, n] = h.mois.split('-').map(Number);
  const d = delta === 0 ? new Date() : new Date(a, n - 1 + delta, 1);
  h.mois = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0');
  h.charge = false; h.detail = null; h.semaines = {};
  render();
}
async function prhHrOuvrir(uid) {
  const h = prhHrEtat();
  if (h.ouvert === uid) { h.ouvert = null; h.detail = null; render(); return; }
  h.ouvert = uid; h.detail = null; h.semaines = {};
  render();
  try {
    const d = await api('/heures/salarie/' + uid + '?mois=' + h.mois);
    if (h.ouvert === uid) { h.detail = d; render(); }
  } catch (e) { toast(e.message, 'error'); h.ouvert = null; render(); }
}
function prhHrSemaine(num, ouverte) { prhHrEtat().semaines[num] = !ouverte; render(); }

async function prhHrEnvoyer(chemin, methode, corps, message) {
  try {
    await api('/heures' + chemin, { method: methode, headers: { 'Content-Type': 'application/json' }, body: corps ? JSON.stringify(corps) : undefined });
    if (message) toast(message, 'success');
    await prhHrCharger();
    return true;
  } catch (e) { toast(e.message, 'error'); return false; }
}

// ── Onglet ────────────────────────────────────────────────────────
function buildHeuresTab() {
  const h = prhHrEtat();
  const wrap = document.createElement('div'); wrap.className = 'rh-conges-wrap rh-hr';
  if (!h.charge) {
    if (!h.enCours) prhHrCharger();
    wrap.innerHTML = '<div class="rh-loading"><div class="rh-spinner"></div> Chargement…</div>';
    return wrap;
  }
  const d = h.data || { salaries: [], reglages: {} };
  const rg = d.reglages || {};
  const lien = p => '/api/rh/heures/' + p + 'mois=' + h.mois;
  const nbVerif = d.salaries.reduce((a, s) => a + s.a_verifier, 0);

  const barre = document.createElement('div'); barre.className = 'rh-hr-barre';
  barre.innerHTML = `
    <div class="rh-wk-nav">
      <button type="button" onclick="prhHrMois(-1)" title="Mois précédent" aria-label="Mois précédent">${icon('chevron_left', 14)}</button>
      <button type="button" class="rh-wk-today" onclick="prhHrMois(0)">Ce mois</button>
      <button type="button" onclick="prhHrMois(1)" title="Mois suivant" aria-label="Mois suivant">${icon('chevron_right', 14)}</button>
    </div>
    <strong class="rh-hr-mois">${prhHrMoisTxt(h.mois)}</strong>
    <span class="rh-hr-vide"></span>
    ${S.isEditor ? `
      <label class="rh-icon-btn rh-hr-import">${icon('plus', 13)} Importer les pointages
        <input type="file" accept=".pdf,.csv,.txt,.xlsx" onchange="prhHrImporter(this)"></label>
      <button type="button" class="rh-icon-btn" onclick="prhHrFormRecup()">${icon('plus', 13)} Heures dues</button>` : ''}
    ${d.salaries.length ? `
      <a class="rh-icon-btn" href="${lien('export?')}" download>${icon('printer', 13)} Récap Excel</a>
      <a class="rh-icon-btn" href="${lien('fiches?')}" download title="Un onglet par salarié, modifiable">${icon('printer', 13)} Fiches Excel</a>
      <a class="rh-icon-btn" href="${lien('fiches?format=pdf&')}" download title="Un seul fichier, une page par salarié">${icon('printer', 13)} Fiches PDF</a>` : ''}
    <button type="button" class="rh-icon-btn" onclick="prhHrReglages()">${icon('settings', 13)} Réglages</button>`;
  wrap.appendChild(barre);

  const avis = [], zone = document.createElement('div');
  if (h.erreur) avis.push(['danger', escHtml(h.erreur), '']);
  if (!d.dernier_import) avis.push(['warn', 'Aucun pointage importé.', '']);
  if (d.dernier_import && !rg.taux_nuit_pct) avis.push(['warn', 'Taux de nuit manquant : les heures de nuit sont comptées, sans majoration.',
    '<button type="button" class="rh-icon-btn" onclick="prhHrReglages(\'regles\')">Saisir</button>']);
  const soldes = d.salaries.filter(s => s.solde > 0);
  if (soldes.length) avis.push(['warn', `Récupération à rattraper avant la fin du mois : ${soldes.map(s => escHtml(s.nom + ' ' + s.prenom) + ' (' + prhHrDuree(s.solde) + ')').join(', ')}.`, '']);
  avis.forEach(([t, txt, btn]) => {
    const a = document.createElement('div'); a.className = 'rh-hr-avis ' + t;
    a.innerHTML = `${icon('alert', 14)}<span>${txt}</span>${btn}`;
    zone.appendChild(a);
  });
  if (avis.length) wrap.appendChild(zone);

  const sec = document.createElement('div'); sec.className = 'rh-section';
  sec.setAttribute('data-bloc', 'planning-rh.heures');
  sec.setAttribute('data-bloc-valeur-a-verifier', String(nbVerif));
  sec.setAttribute('data-bloc-valeur-soldes', String(soldes.length));
  const nbCols = 12;
  sec.innerHTML = `<div class="rh-dm-scroll"><table class="rh-table rh-hr-table">
    <thead>
      <tr><th rowspan="2">Salarié</th><th rowspan="2">Heures</th><th colspan="2">Heures sup</th>
        <th rowspan="2">Nuit${rg.taux_nuit_pct ? ' ' + prhHrPct(rg.taux_nuit_pct) + ' %' : ''}</th><th colspan="3">Récupération</th>
        <th rowspan="2">CP</th><th rowspan="2">Maladie</th><th rowspan="2">À vérifier</th><th rowspan="2"></th></tr>
      <tr><th>${prhHrPct(rg.taux1_pct)} %</th><th>${prhHrPct(rg.taux2_pct)} %</th><th>Due</th><th>Faite</th><th>Solde</th></tr>
    </thead>
    <tbody>${d.salaries.length ? d.salaries.map(s => prhHrLigne(s, h, nbCols, lien)).join('')
      : `<tr><td colspan="${nbCols}" class="rh-empty">Aucun salarié planifié ni pointé sur ce mois.</td></tr>`}</tbody>
  </table></div>`;
  wrap.appendChild(sec);
  return wrap;
}

function prhHrLigne(s, h, nbCols, lien) {
  const ouvert = h.ouvert === s.user_id;
  const nom = escHtml((s.nom + ' ' + s.prenom).trim());
  return `<tr class="rh-hr-sal${ouvert ? ' ouvert' : ''}" onclick="prhHrOuvrir(${s.user_id})">
      <td><button type="button" class="rh-hr-plier" aria-expanded="${ouvert}">${icon('chevron_right', 12)}<span>${nom}</span></button>${s.badges.length ? '' : `<button type="button" class="rh-hr-tag rh-hr-lien" onclick="event.stopPropagation();prhHrReglages('badges')" title="Relier son badge de pointeuse">sans badge</button>`}</td>
      <td>${prhHrDuree(s.travail)}</td><td>${prhHrDuree(s.hs1)}</td><td>${prhHrDuree(s.hs2)}</td><td>${prhHrDuree(s.nuit)}</td>
      <td>${prhHrDuree(s.du)}</td><td>${prhHrDuree(s.fait)}</td><td class="${s.solde > 0 ? 'rh-hr-alerte' : ''}">${prhHrDuree(s.solde)}</td>
      <td>${prhHrJours(s.absences.CP)}</td><td>${prhHrJours(s.absences.maladie)}</td>
      <td>${s.a_verifier ? `<span class="rh-hr-verif">${s.a_verifier}</span>` : '–'}</td>
      <td onclick="event.stopPropagation()"><a class="rh-icon-btn" href="${lien('fiches?user_id=' + s.user_id + '&')}" download title="Télécharger la fiche de ${nom}">Fiche</a></td>
    </tr>${ouvert ? `<tr class="rh-hr-det"><td colspan="${nbCols}"><div class="rh-hr-det-in">${h.detail ? prhHrDetail(h.detail, h) : '<div class="rh-loading"><div class="rh-spinner"></div> Chargement…</div>'}</div></td></tr>` : ''}`;
}

// ── Détail d'un salarié ───────────────────────────────────────────
function prhHrDetail(d, h) {
  const rc = d.recup;
  const props = rc.propositions || [];
  const prop = props.length && S.isEditor ? `<div class="rh-hr-bloc"><b>${prhHrDuree(rc.solde)} à récupérer</b>
      <span>Dépassements qui peuvent les couvrir :</span>
      ${props.map(p => `<button type="button" class="rh-icon-btn" onclick="prhHrValiderRecup(${d.user_id},'${p.jour}',${p.minutes})" title="Compter en récupération plutôt qu'en heures sup">${icon('check', 12)} ${prhHrDate(p.jour)} · ${prhHrDuree(p.minutes)}</button>`).join('')}</div>` : '';
  const mvts = (rc.mouvements || []).length ? `<div class="rh-hr-bloc"><b>Récupération du mois</b>
      ${rc.mouvements.map(m => `<span class="rh-hr-mvt">${prhHrDate(m.jour)} · ${m.sens === 'du' ? 'due' : 'faite'} ${prhHrDuree(m.minutes)}${m.motif ? ' · ' + escHtml(m.motif) : ''} · ${escHtml(m.cree_par || '')}
        ${S.isEditor ? `<button type="button" onclick="prhHrAnnulerRecup(${m.id})" title="Annuler" aria-label="Annuler">${icon('x', 11)}</button>` : ''}</span>`).join('')}</div>` : '';
  const sems = d.semaines.map(s => {
    const verif = s.jours.filter(j => j.a_verifier).length;
    const ouverte = h.semaines[s.numero] !== undefined ? h.semaines[s.numero] : verif > 0;
    return `<tbody class="rh-hr-sem${s.comptee ? '' : ' hors'}">
      <tr class="rh-hr-sem-tete" onclick="prhHrSemaine(${s.numero},${ouverte})">
        <td colspan="4"><button type="button" class="rh-hr-plier" aria-expanded="${ouverte}">${icon('chevron_right', 12)}<span>Semaine ${s.numero}</span></button>
          ${s.comptee ? '' : '<span class="rh-hr-tag">comptée le mois suivant</span>'}</td>
        <td>${prhHrDuree(s.travail)}</td><td>${prhHrDuree(s.hs1 + s.hs2)}</td><td>${prhHrDuree(s.nuit)}</td><td>${prhHrDuree(s.recup)}</td>
        <td>${verif ? `<span class="rh-hr-verif">${verif} à vérifier</span>` : ''}</td></tr>
      ${ouverte ? s.jours.map(j => prhHrLigneJour(j, d.user_id)).join('') : ''}</tbody>`;
  }).join('');
  const histo = (d.historique || []).length ? `<details class="rh-hr-histo"><summary>Historique des corrections (${d.historique.length})</summary>
      <ul>${d.historique.map(c => `<li>${prhHrDate(c.jour)} · ${prhHrCorrTxt(c)} · ${escHtml(c.motif)} · ${escHtml(c.cree_par || '')}, ${prhHrQuand(c.cree_le)}${c.annulee_le ? ` · <i>remplacée ou annulée par ${escHtml(c.annulee_par || '')}, ${prhHrQuand(c.annulee_le)}</i>` : ''}</li>`).join('')}</ul></details>` : '';
  return `${prop}${mvts}<table class="rh-hr-jours"><thead><tr><th>Jour</th><th>Pointages</th><th>Prévu</th><th>Retenu</th><th>Heures</th><th>Sup</th><th>Nuit</th><th>Récup</th><th>Remarque</th></tr></thead>${sems}</table>${histo}`;
}
function prhHrQuand(iso) { const d = new Date(iso); return d.toLocaleDateString('fr-FR') + ' ' + d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' }); }
function prhHrCorrTxt(c) {
  const n = JSON.parse(c.nouvelle || '{}');
  if (c.nature === 'verifie') return 'vérifié';
  const t = `${escHtml(n.debut)}–${escHtml(n.fin)}`;
  return c.nature === 'horaire' ? `horaire du jour ${t}, pause ${Number(n.pause) || 0} min` : `heures corrigées ${t} (pointé : ${escHtml(c.ancienne || 'rien')})`;
}

function prhHrLigneJour(j, uid) {
  const vide = !j.travail && !j.pointages.length && !j.absences.length && !j.motifs.length && !j.ferie && !j.horaire;
  if (vide) return '';
  const rem = [];
  j.absences.forEach(a => rem.push(escHtml(a.libelle) + (a.part < 1 ? ' (½ j)' : '')));
  if (j.ferie) rem.push(escHtml(j.ferie));
  j.motifs.forEach(m => rem.push(escHtml(m)));
  j.corrections.forEach(c => rem.push(`${c.nature === 'verifie' ? (j.verifie ? 'vérifié' : '') : c.nature === 'horaire' ? 'horaire du jour saisi' : 'heures corrigées'}${c.nature === 'verifie' && !j.verifie ? '' : ' par ' + escHtml(c.par || '')}`));
  return `<tr class="rh-hr-jour${j.a_verifier ? ' verif' : ''}">
    <td>${prhHrDate(j.jour)}</td>
    <td>${j.pointages.join(' · ') || '–'}</td>
    <td>${j.horaire ? j.horaire.debut + '–' + j.horaire.fin : '–'}</td>
    <td>${j.fin ? j.debut + '–' + j.fin : '–'}</td>
    <td>${prhHrDuree(j.travail)}</td><td>${prhHrDuree(j.hs)}</td><td>${prhHrDuree(j.nuit)}</td><td>${prhHrDuree(j.recup)}</td>
    <td class="rh-hr-rem"><div><span>${rem.filter(Boolean).join(' · ')}</span>${S.isEditor ? `<span class="rh-hr-act">
      ${j.a_verifier ? `<button type="button" class="rh-icon-btn" onclick="prhHrVerifier(${uid},'${j.jour}')" title="Garder les heures retenues">${icon('check', 12)} OK</button>` : ''}
      <button type="button" class="rh-icon-btn" onclick="prhHrFormJour(${uid},'${j.jour}')">Corriger</button></span>` : ''}</div></td></tr>`;
}

// ── Actions ───────────────────────────────────────────────────────
function prhHrVerifier(uid, jour) { return prhHrEnvoyer('/corrections', 'POST', { user_id: uid, jour, nature: 'verifie' }, 'Jour vérifié.'); }
function prhHrValiderRecup(uid, jour, minutes) { return prhHrEnvoyer('/recup', 'POST', { user_id: uid, jour, sens: 'fait', minutes }, 'Récupération enregistrée.'); }
function prhHrAnnulerRecup(id) { return prhHrEnvoyer('/recup/' + id, 'DELETE', null, 'Mouvement annulé.'); }

async function prhHrImporter(champ) {
  const f = champ.files && champ.files[0];
  if (!f) return;
  const corps = new FormData(); corps.append('fichier', f);
  try {
    const r = await api('/heures/import', { method: 'POST', body: corps });
    toast(`${r.nb_nouveaux} pointage${r.nb_nouveaux > 1 ? 's' : ''} ajouté${r.nb_nouveaux > 1 ? 's' : ''} sur ${r.nb_lus} lus.`, 'success');
    await prhHrCharger();
  } catch (e) { toast(e.message, 'error'); }
  champ.value = '';
}

// ── Fenêtres ──────────────────────────────────────────────────────
function _prhHrFenetre(titre, corps, actions) {
  const ov = document.createElement('div'); ov.className = 'rh-modal-ov';
  ov.addEventListener('mousedown', e => { if (e.target === ov) { S.modal = null; render(); } });
  const box = document.createElement('div'); box.className = 'rh-modal-box rh-hr-modal';
  box.innerHTML = `<button type="button" class="rh-modal-close" onclick="S.modal=null;render();" aria-label="Fermer">${icon('x', 16)}</button><h3>${titre}</h3>${corps}
    <div class="rh-modal-acts"><button type="button" class="rh-btn secondary" onclick="S.modal=null;render();">Fermer</button>${actions || ''}</div>`;
  ov.appendChild(box);
  return ov;
}
function prhHrChamp(cle, val) { prhHrEtat().form[cle] = val; }
function _prhHrChampEsc(cle, lib, val, attr) {
  return `<div class="rh-field"><label>${lib}</label><input value="${escHtml(val == null ? '' : val)}" oninput="prhHrChamp('${cle}',this.value)" ${attr || ''}></div>`;
}

function prhHrFormJour(uid, jour) {
  const h = prhHrEtat();
  const j = h.detail.semaines.flatMap(s => s.jours).find(x => x.jour === jour);
  const hor = j.horaire || {};
  h.form = { user_id: uid, jour, nature: 'pointage', debut: j.debut || hor.debut || '', fin: j.fin || hor.fin || '', hDebut: hor.debut || j.debut || '', hFin: hor.fin || j.fin || '', pause: hor.pause != null ? hor.pause : 0, motif: '' };
  S.modal = 'heures_jour'; render();
}
function prhHrNature(n) { prhHrEtat().form.nature = n; render(); }
function buildHeuresJourModal() {
  const h = prhHrEtat(), f = h.form;
  if (!f || !h.detail) { S.modal = null; return null; }
  const j = h.detail.semaines.flatMap(s => s.jours).find(x => x.jour === f.jour);
  const hor = f.nature === 'horaire';
  const corr = j.corrections.filter(c => c.nature !== 'verifie' || j.verifie);
  return _prhHrFenetre(`${escHtml(h.detail.nom + ' ' + h.detail.prenom)} · ${prhHrDate(f.jour)}`, `
    <p class="rh-hr-pointe">Pointé : ${j.pointages.join(' · ') || 'rien'}</p>
    <div class="rh-range-tabs rh-hr-nature">
      <button type="button" class="rh-range-tab${hor ? '' : ' active'}" onclick="prhHrNature('pointage')" title="Fixe les heures retenues">Corriger les heures</button>
      <button type="button" class="rh-range-tab${hor ? ' active' : ''}" onclick="prhHrNature('horaire')" title="Change l'horaire prévu ce jour-là : le temps pointé en dehors n'est pas compté">Changer l'horaire du jour</button>
    </div>
    <div class="rh-hr-grille">
      ${hor ? _prhHrChampEsc('hDebut', 'Début prévu', f.hDebut, 'placeholder="5:25"') + _prhHrChampEsc('hFin', 'Fin prévue', f.hFin, 'placeholder="13:00"') + _prhHrChampEsc('pause', 'Pause (min)', f.pause, 'type="number" min="0" max="180"')
      : _prhHrChampEsc('debut', 'Arrivée', f.debut, 'placeholder="5:25"') + _prhHrChampEsc('fin', 'Départ', f.fin, 'placeholder="13:00"')}
    </div>
    ${_prhHrChampEsc('motif', 'Motif', f.motif, 'maxlength="300"')}
    ${corr.length ? `<div class="rh-hr-bloc">${corr.map(c => `<span class="rh-hr-mvt">${c.nature === 'horaire' ? 'Horaire du jour' : c.nature === 'verifie' ? 'Vérifié' : 'Heures corrigées'} · ${escHtml(c.motif)} · ${escHtml(c.par || '')}
      <button type="button" onclick="prhHrAnnulerCorr(${c.id})" title="Annuler" aria-label="Annuler">${icon('x', 11)}</button></span>`).join('')}</div>` : ''}`,
    '<button type="button" class="rh-btn primary" onclick="prhHrEnregistrerJour()">Enregistrer</button>');
}
async function prhHrEnregistrerJour() {
  const f = prhHrEtat().form, hor = f.nature === 'horaire';
  const c = { user_id: f.user_id, jour: f.jour, nature: f.nature, motif: f.motif, debut: hor ? f.hDebut : f.debut, fin: hor ? f.hFin : f.fin };
  if (hor) c.pause = f.pause;
  if (await prhHrEnvoyer('/corrections', 'POST', c, 'Correction enregistrée.')) { S.modal = null; render(); }
}
async function prhHrAnnulerCorr(id) {
  if (await prhHrEnvoyer('/corrections/' + id, 'DELETE', null, 'Correction annulée.')) { S.modal = null; render(); }
}

function prhHrFormRecup() {
  const h = prhHrEtat();
  h.form = { jour: h.mois === prhHrMoisCourant() ? toLocalDateStr(new Date()) : h.mois + '-01', heures: '', motif: '', ids: {} };
  S.modal = 'heures_recup'; render();
}
function prhHrCocher(id, v) { prhHrEtat().form.ids[id] = v; }
function buildHeuresRecupModal() {
  const h = prhHrEtat(), f = h.form;
  if (!f || !h.data) { S.modal = null; return null; }
  return _prhHrFenetre('Heures dues', `
    <div class="rh-hr-grille">${_prhHrChampEsc('jour', 'Jour non travaillé', f.jour, 'type="date"')}${_prhHrChampEsc('heures', "Nombre d'heures", f.heures, 'inputmode="decimal" placeholder="2,5"')}</div>
    ${_prhHrChampEsc('motif', 'Motif', f.motif, 'maxlength="300" placeholder="Fin à 18h"')}
    <div class="rh-field"><label>Salariés</label><div class="rh-hr-coches">${h.data.salaries.map(s => `<label><input type="checkbox" ${f.ids[s.user_id] ? 'checked' : ''} onchange="prhHrCocher(${s.user_id},this.checked)"> ${escHtml(s.nom + ' ' + s.prenom)}</label>`).join('')}</div></div>`,
    '<button type="button" class="rh-btn primary" onclick="prhHrEnregistrerRecup()">Enregistrer</button>');
}
async function prhHrEnregistrerRecup() {
  const f = prhHrEtat().form;
  const ids = Object.keys(f.ids).filter(i => f.ids[i]).map(Number);
  if (!ids.length) { toast('Cocher au moins un salarié.', 'error'); return; }
  if (await prhHrEnvoyer('/recup', 'POST', { user_ids: ids, jour: f.jour, sens: 'du', heures: f.heures, motif: f.motif }, 'Heures dues enregistrées.')) { S.modal = null; render(); }
}

// Réglages : règles, horaires par salarié, badges.
async function prhHrReglages(onglet) {
  const h = prhHrEtat();
  h.onglet = onglet || 'regles';
  try {
    const [r, ho, b] = await Promise.all([api('/heures/reglages'), api('/heures/horaires'), api('/heures/badges')]);
    if (!h.data) h.data = await api('/heures?mois=' + h.mois);
    h.rg = { motifs: r.motifs, horaires: ho.horaires, badges: b.badges, personnel: h.data.salaries.map(s => ({ id: s.user_id, nom: (s.nom + ' ' + s.prenom).trim() })) };
    h.form = Object.assign({}, r.reglages, { m: {}, h: prhHrHoraireVide() });
    r.motifs.forEach(m => { h.form.m[m.code] = !!m.compte_seuil; });
    S.modal = 'heures_reglages'; render();
  } catch (e) { toast(e.message, 'error'); }
}
function prhHrHoraireVide() { return { user_id: '', libelle: '', debut: '', fin: '', debut_ven: '', fin_ven: '', pause_min: '20', date_effet: prhHrEtat().mois + '-01' }; }
function prhHrOngletReglages(o) { prhHrEtat().onglet = o; render(); }
function prhHrModele(continu) {
  const f = prhHrEtat().form;
  Object.assign(f.h, { libelle: continu ? 'journée continue' : 'journée', debut: f.journee_debut, fin: f.journee_fin, debut_ven: '', fin_ven: '', pause_min: continu ? f.continue_pause_min : f.journee_pause_min });
  render();
}
function buildHeuresReglagesModal() {
  const h = prhHrEtat(), f = h.form, rg = h.rg;
  if (!f || !rg) { S.modal = null; return null; }
  const ro = S.isEditor ? '' : 'disabled';
  const o = h.onglet;
  const personnes = sel => `<option value="">Choisir…</option>${rg.personnel.map(p => `<option value="${p.id}"${String(p.id) === String(sel || '') ? ' selected' : ''}>${escHtml(p.nom)}</option>`).join('')}`;
  const hi = (cle, lib, attr) => `<div class="rh-field"><label>${lib}</label><input value="${escHtml(f.h[cle] || '')}" oninput="prhHrEtat().form.h['${cle}']=this.value" ${attr || ''}></div>`;
  let corps = '', actions = '';
  if (o === 'regles') {
    const cases = rg.motifs.map(m => `<label><input type="checkbox" ${ro} ${f.m[m.code] ? 'checked' : ''} onchange="prhHrEtat().form.m['${escHtml(m.code)}']=this.checked"> ${escHtml(m.libelle)}</label>`).join('');
    corps = `<div class="rh-hr-grille">
      ${_prhHrChampEsc('seuil1_h', 'Heures sup au-delà de (h)', f.seuil1_h, ro)}${_prhHrChampEsc('taux1_pct', 'Premier taux (%)', f.taux1_pct, ro)}
      ${_prhHrChampEsc('seuil2_h', 'Second taux au-delà de (h)', f.seuil2_h, ro)}${_prhHrChampEsc('taux2_pct', 'Second taux (%)', f.taux2_pct, ro)}
      ${_prhHrChampEsc('nuit_debut', 'Nuit : début', f.nuit_debut, ro)}${_prhHrChampEsc('nuit_fin', 'Nuit : fin', f.nuit_fin, ro)}
      ${_prhHrChampEsc('taux_nuit_pct', 'Taux de nuit (%)', f.taux_nuit_pct, ro + ' placeholder="à saisir"')}${_prhHrChampEsc('tolerance_min', "Ramené à l'horaire jusqu'à (min)", f.tolerance_min, ro)}
      ${_prhHrChampEsc('avance_min', 'Avance comptée en plus à partir de (min)', f.avance_min, ro)}
      ${_prhHrChampEsc('doublon_min', 'Doublon si moins de (min)', f.doublon_min, ro)}${_prhHrChampEsc('jour_reference_h', 'Jour de congé sans planning (h)', f.jour_reference_h, ro)}
      ${_prhHrChampEsc('journee_debut', 'Journée : début', f.journee_debut, ro)}${_prhHrChampEsc('journee_fin', 'Journée : fin', f.journee_fin, ro)}
      ${_prhHrChampEsc('journee_pause_min', 'Pause journée (min)', f.journee_pause_min, ro)}${_prhHrChampEsc('continue_pause_min', 'Pause journée continue (min)', f.continue_pause_min, ro)}</div>
      <div class="rh-field"><label>Comptent dans le seuil des heures sup</label><div class="rh-hr-coches">
        ${cases}
        <label><input type="checkbox" ${ro} ${f.feries_dans_seuil === '1' ? 'checked' : ''} onchange="prhHrChamp('feries_dans_seuil',this.checked?'1':'0')"> Jours fériés</label></div></div>`;
    actions = S.isEditor ? '<button type="button" class="rh-btn primary" onclick="prhHrEnregistrerReglages()">Enregistrer</button>' : '';
  } else if (o === 'horaires') {
    corps = `<div class="rh-dm-scroll"><table class="rh-table"><thead><tr><th>Salarié</th><th>Horaire</th><th>Vendredi</th><th>Pause</th><th>Depuis le</th><th></th></tr></thead><tbody>
      ${rg.horaires.map(x => `<tr><td>${escHtml(x.nom)}</td><td>${escHtml(x.debut)}–${escHtml(x.fin)} · ${escHtml(x.libelle)}</td><td>${x.debut_ven ? escHtml(x.debut_ven) + '–' + escHtml(x.fin_ven) : 'idem'}</td><td>${x.pause_min} min</td><td>${new Date(x.date_effet + 'T12:00:00').toLocaleDateString('fr-FR')}</td>
        <td>${S.isEditor ? `<button type="button" class="rh-icon-btn" onclick="prhHrSupprimerHoraire(${x.id})" aria-label="Supprimer">${icon('trash', 12)}</button>` : ''}</td></tr>`).join('') || '<tr><td colspan="6" class="rh-empty">Tous les salariés suivent l\'horaire du planning.</td></tr>'}</tbody></table></div>
      ${S.isEditor ? `<div class="rh-hr-ajout"><div class="rh-hr-modeles"><b>Ajouter un horaire</b>
        <button type="button" class="rh-icon-btn" onclick="prhHrModele(false)">Journée</button><button type="button" class="rh-icon-btn" onclick="prhHrModele(true)">Journée continue</button></div>
        <div class="rh-field"><label>Salarié</label><select onchange="prhHrEtat().form.h.user_id=this.value">${personnes(f.h.user_id)}</select></div>
        <div class="rh-hr-grille">${hi('debut', 'Début', 'placeholder="8:00"')}${hi('fin', 'Fin', 'placeholder="16:00"')}${hi('debut_ven', 'Vendredi : début', 'placeholder="idem"')}${hi('fin_ven', 'Vendredi : fin', 'placeholder="idem"')}
        ${hi('pause_min', 'Pause (min)')}${hi('date_effet', 'À partir du', 'type="date"')}</div></div>` : ''}`;
    actions = S.isEditor ? '<button type="button" class="rh-btn primary" onclick="prhHrAjouterHoraire()">Ajouter</button>' : '';
  } else {
    corps = `<div class="rh-dm-scroll"><table class="rh-table"><thead><tr><th>Badge</th><th>Nom dans la pointeuse</th><th>Salarié MySifa</th></tr></thead><tbody>
      ${rg.badges.map((b, i) => `<tr><td>${escHtml(b.badge)}</td><td>${escHtml(b.nom_pointeuse || '')}</td><td><select class="rh-hr-sel" ${ro} onchange="prhHrRelier(${i},this.value)">${personnes(b.user_id)}${b.user_id && !rg.personnel.some(p => p.id === b.user_id) ? `<option value="${b.user_id}" selected>${escHtml(b.nom || '')}</option>` : ''}</select></td></tr>`).join('') || '<tr><td colspan="3" class="rh-empty">Les badges apparaissent au premier import.</td></tr>'}</tbody></table></div>`;
  }
  return _prhHrFenetre('Réglages des heures', `<div class="rh-range-tabs rh-hr-nature">
    ${[['regles', 'Règles'], ['horaires', 'Horaires par salarié'], ['badges', 'Badges']].map(([k, l]) => `<button type="button" class="rh-range-tab${o === k ? ' active' : ''}" onclick="prhHrOngletReglages('${k}')">${l}</button>`).join('')}</div>${corps}`, actions);
}
async function prhHrEnregistrerReglages() {
  const f = Object.assign({}, prhHrEtat().form), motifs = f.m;
  delete f.m; delete f.h;
  if (await prhHrEnvoyer('/reglages', 'PUT', { reglages: f, motifs }, 'Réglages enregistrés.')) { S.modal = null; render(); }
}
async function prhHrAjouterHoraire() {
  const f = prhHrEtat().form.h;
  if (!f.user_id) { toast('Choisir un salarié.', 'error'); return; }
  if (await prhHrEnvoyer('/horaires', 'POST', f, 'Horaire enregistré.')) await prhHrReglages('horaires');
}
async function prhHrSupprimerHoraire(id) {
  if (await prhHrEnvoyer('/horaires/' + id, 'DELETE', null, 'Horaire supprimé.')) await prhHrReglages('horaires');
}
async function prhHrRelier(i, uid) {
  const b = prhHrEtat().rg.badges[i];
  if (await prhHrEnvoyer('/badges/' + encodeURIComponent(b.badge), 'PUT', { user_id: uid ? Number(uid) : null }, 'Badge relié.')) await prhHrReglages('badges');
}
