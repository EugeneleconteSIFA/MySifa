/*
 * MySifa — MyAO › Prospects : fiche, recherche IA, brouillons, formulaires,
 * email de contact, domaines. Chargé après mysifa_ao_prospects.js, dont il
 * reçoit l'espace partagé (window.MyAOProspects, noté PR).
 *
 * Fenêtres et leur clé d'adresse : brouillon, email, modifier_prospect,
 * nouveau_prospect=manuel, domaines=reglages.
 */
(function () {
  'use strict';
  const PR = window.MyAOProspects;
  if (!PR || PR.ouvrirFenetre) return;
  const { P, $, esc, domaine, couleurSure, lib, urlSure, parId, dateFr } = PR;

  function puces(l) { return (l || []).map(x => '<span class="pr-puce">' + esc(x) + '</span>').join(''); }
  function bloc(titre, html) { return html ? '<div class="pr-bloc"><div class="pr-lab">' + esc(titre) + '</div>' + html + '</div>' : ''; }

  function ficheHtml(p) {
    const d = domaine(p.domaine_code);
    const c = p.contacts || {};
    const contacts = [
      ...(c.emails || []).map(e => '<a href="mailto:' + escAttr(e) + '">' + esc(e) + '</a>'),
      ...(c.telephones || []).map(t => '<a href="tel:' + escAttr(t.replace(/[^0-9+]/g, '')) + '">' + esc(t) + '</a>'),
      ...(c.linkedin || []).filter(urlSure).map(u => '<a href="' + escAttr(u) + '" target="_blank" rel="noopener">LinkedIn</a>'),
    ].join('<span class="pr-sep">·</span>');
    const personnes = (c.personnes || []).map(x => '<div>' + esc(x.nom) + (x.fonction ? ' — ' + esc(x.fonction) : '') +
      (x.email ? ' · <a href="mailto:' + escAttr(x.email) + '">' + esc(x.email) + '</a>' : '') + '</div>').join('');
    const sources = (p.sources || []).filter(s => urlSure(s.url)).map(s =>
      '<li><a href="' + escAttr(s.url) + '" target="_blank" rel="noopener">' + esc(s.titre || s.url) + '</a></li>').join('');
    const site = urlSure(p.site_web);
    const four = p.fournisseur_id
      ? '<button type="button" class="pr-btn" id="pr-voir-four">' + icon('users', 14) + 'Fournisseur : ' + esc(p.fournisseur_nom || '#' + p.fournisseur_id) + '</button>'
      : '<button type="button" class="pr-btn" id="pr-convertir">' + icon('arrow-right', 14) + 'Passer en fournisseur</button>';
    return (
      '<div class="pr-fiche-tete"><div><h2>' + esc(p.nom) + '</h2><div class="pr-fiche-lieu">' +
      esc([p.ville, p.pays].filter(Boolean).join(' · ')) + (p.groupe ? ' · groupe ' + esc(p.groupe) : '') + '</div></div>' +
      '<div class="pr-badges"><span class="pr-badge"><span class="pr-pt" style="background:' + couleurSure(d.couleur) + '"></span>' + esc(d.libelle) + '</span>' +
      '<span class="pr-badge pr-conf-' + escAttr(p.confiance) + '">' + esc(lib(P.confiances, p.confiance)) + '</span>' +
      '<select id="pr-fiche-statut" class="pr-select-statut" aria-label="Statut du prospect">' + P.statuts.map(s =>
        '<option value="' + escAttr(s.code) + '"' + (s.code === p.statut ? ' selected' : '') + '>' + esc(s.libelle) + '</option>').join('') + '</select>' +
      '<button type="button" class="btn-icon" id="pr-fermer-fiche" title="Fermer la fiche">' + icon('arrow-left', 14) + '</button></div></div>' +
      (p.activite ? '<p class="pr-activite">' + esc(p.activite) + '</p>' : '') +
      (p.incertitudes ? '<div class="pr-alerte">' + icon('alert-triangle', 14) + '<span>' + esc(p.incertitudes) + '</span></div>' : '') +
      '<div class="pr-actions">' +
      (site ? '<a class="pr-btn" href="' + escAttr(site) + '" target="_blank" rel="noopener">' + icon('arrow-right', 14) + 'Site web</a>' : '') +
      '<button type="button" class="pr-btn pr-btn-accent" id="pr-email">' + icon('mail', 14) + 'Email de contact</button>' + four +
      '<button type="button" class="pr-btn" id="pr-enrichir">' + icon('activity', 14) + 'Compléter par l\'IA</button>' +
      '<button type="button" class="pr-btn" id="pr-modifier">' + icon('edit', 14) + 'Modifier</button>' +
      '<button type="button" class="pr-btn pr-btn-danger" id="pr-supprimer">' + icon('trash', 14) + 'Supprimer</button></div>' +
      '<div class="pr-blocs">' +
      bloc('Pertinence', p.pertinence_sifa ? '<div>' + esc(p.pertinence_sifa) + '</div>' : '') +
      bloc('Contacts', contacts ? '<div class="pr-contacts">' + contacts + '</div>' : '') +
      bloc('Personnes', personnes) +
      bloc('Adresse', p.adresse ? '<div>' + esc(p.adresse) + '</div>' : '') +
      bloc('Catalogue', puces(p.catalogue)) +
      bloc('Certifications', puces(p.certifications)) +
      bloc('Salons', puces(p.salons)) +
      bloc('Entités liées', puces(p.entites_liees)) +
      bloc('Notes', p.notes ? '<div class="pr-notes">' + esc(p.notes) + '</div>' : '') +
      bloc('Sources', sources ? '<ul class="pr-sources">' + sources + '</ul>' : '') +
      '</div><div class="pr-pied">' + esc(p.origine === 'ia' ? 'Fiche IA validée' : p.origine === 'salon' ? 'Reprise salon' : 'Saisie manuelle') +
      (p.created_at ? ' · ajoutée le ' + esc(dateFr(p.created_at)) : '') + (p.contacte_le ? ' · contacté le ' + esc(dateFr(p.contacte_le)) : '') + '</div>');
  }
  function brancherFiche(p) {

    $('pr-fermer-fiche').onclick = () => PR.fermerFiche();
    $('pr-fiche-statut').onchange = e => PR.changerStatut(p.id, e.target.value);
    $('pr-email').onclick = () => ouvrirFenetre('email', p.id);
    $('pr-modifier').onclick = () => ouvrirFenetre('modifier', p.id);
    $('pr-enrichir').onclick = () => lancerRecherche(p.nom, p.id);
    $('pr-supprimer').onclick = () => supprimer(p);
    if ($('pr-convertir')) $('pr-convertir').onclick = () => convertir(p);
    if ($('pr-voir-four')) $('pr-voir-four').onclick = () => goToAoSection('fournisseurs');
  }

  async function supprimer(p) {
    if (!confirm('Supprimer le prospect « ' + p.nom + ' » ? Cette action est définitive.')) return;
    try {
      await api('/api/ao/prospects/' + p.id, { method: 'DELETE' });
      P.liste = P.liste.filter(x => x.id !== p.id);
      P.sel = null;
      PR.rendreTout();
      showToast('Prospect supprimé.', 'success');
    } catch (e) { showToast(e.message, 'danger'); }
  }

  async function convertir(p, lier) {
    if (!lier && !confirm('Créer « ' + p.nom + ' » dans le carnet fournisseurs ?')) return;
    try {
      const r = await api('/api/ao/prospects/' + p.id + '/convertir', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ lier_existant: !!lier }) });
      PR.remplacer(r); PR.rendreFacettes(); PR.rendreResultats(); PR.rendreFiche();
      if (typeof loadFournisseurs === 'function') loadFournisseurs();
      showToast('Fournisseur créé dans le carnet.', 'success');
    } catch (e) {
      if (e.status === 409 && /rattacher/.test(e.message) && !lier) {
        if (confirm(e.message)) convertir(p, true);
        return;
      }
      showToast(e.message, 'danger');
    }
  }


  // ── Recherche IA ───────────────────────────────────────────────────
  async function lancerRecherche(texte, prospectId) {
    const requete = String(texte || '').trim();
    if (requete.length < 2) { showToast('Saisir le nom d\'une société.', 'danger'); return; }
    try {
      const r = await api('/api/ao/prospects/recherche', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ requete, prospect_id: prospectId || null }) });
      if ($('pr-ia-nom') && !prospectId) $('pr-ia-nom').value = '';
      P.brouillons.unshift({ id: r.id, requete, statut: 'en_cours', prospect_id: prospectId || null });
      PR.rendreBrouillons();
      ouvrirFenetre('brouillon', r.id);
    } catch (e) { showToast(e.message, 'danger'); }
  }

  // ── Fenêtres ───────────────────────────────────────────────────────
  const FENETRES = { brouillon: 'brouillon', email: 'email', modifier: 'modifier_prospect', nouveau: 'nouveau_prospect', domaines: 'domaines' };

  function cadre(titre, corps, large) {
    const m = $('mroot');
    m.innerHTML = '<div class="modal-overlay pr-voile" id="pr-fen"><div class="modal pr-modal' + (large ? ' pr-modal-large' : '') +
      '" role="dialog" aria-modal="true" aria-label="' + escAttr(titre) + '"><div class="pr-modal-tete"><h3>' + esc(titre) + '</h3>' +
      '<button type="button" class="btn-icon" id="pr-fen-x" title="Fermer">×</button></div><div id="pr-fen-corps">' + corps + '</div></div></div>';
    $('pr-fen-x').onclick = () => fermerFenetre();
    $('pr-fen').addEventListener('mousedown', e => { if (e.target.id === 'pr-fen') fermerFenetre(); });
  }
  function fenetreVivante() { return P.fen && $('pr-fen'); }
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && fenetreVivante()) fermerFenetre(); });

  function fermerFenetre() {
    P.fen = null; P.brouillon = null; P.email = null;
    clearTimeout(P.sondage);
    const f = $('pr-fen');
    if (f) $('mroot').innerHTML = '';
  }

  async function ouvrirFenetre(type, id) {
    if (!FENETRES[type]) return;
    P.ouvrant = true;
    try { await ouvrirFenetre_(type, id); } finally { P.ouvrant = false; }
  }
  async function ouvrirFenetre_(type, id) {
    if (fenetreVivante()) fermerFenetre();
    if (typeof S !== 'undefined' && S.modal && typeof closeModal === 'function') closeModal();
    P.fen = { type, id: String(id) };
    try { await PR.assurerCharge(); } catch (e) { showToast(e.message, 'danger'); P.fen = null; return; }
    if (type === 'brouillon') return fenBrouillon(id);
    if (type === 'email') return fenEmail(id);
    if (type === 'modifier') { const p = parId(id); if (!p) { P.fen = null; showToast('Prospect introuvable.', 'danger'); return; } return fenFormulaire('Modifier le prospect', p, { pid: p.id }); }
    if (type === 'nouveau') return fenFormulaire('Nouveau prospect', { confiance: 'moyenne', langue: 'en', domaine_code: (P.domaines.find(d => d.actif) || {}).code }, {});
    if (type === 'domaines') return fenDomaines();
  }

  // Brouillon IA : attente, échec, puis fiche à valider.
  async function fenBrouillon(id) {
    let b;
    try { b = await api('/api/ao/prospects/brouillons/' + encodeURIComponent(id)); }
    catch (e) { P.fen = null; showToast(e.message, 'danger'); return; }
    if (!P.fen || P.fen.type !== 'brouillon' || P.fen.id !== String(id)) return;
    P.brouillon = b;
    const i = P.brouillons.findIndex(x => String(x.id) === String(id));
    if (i >= 0) P.brouillons[i] = Object.assign(P.brouillons[i], { statut: b.statut, erreur: b.erreur });
    PR.rendreBrouillons();
    const titre = 'Recherche IA · ' + b.requete;
    if (b.statut === 'en_cours') {
      if (!$('pr-attente')) cadre(titre, '<div class="pr-attente" id="pr-attente"><span class="pr-roue"></span><div><strong>Recherche en cours</strong>' +
        '<div class="pr-muted">Claude cherche la société sur le web et lit son site. Compter une à deux minutes. La fenêtre peut être fermée : la recherche continue et reste dans « Recherches IA ».</div></div></div>');
      P.sondage = setTimeout(() => { if (P.fen && P.fen.type === 'brouillon' && P.fen.id === String(id)) fenBrouillon(id); }, 3000);
      return;
    }
    if (b.statut === 'erreur' || !b.fiche) {
      cadre(titre, '<div class="pr-alerte">' + icon('alert-triangle', 14) + '<span>' + esc(b.erreur || 'Recherche sans résultat.') + '</span></div>' +
        '<div class="modal-actions"><button type="button" class="pr-btn" id="pr-b-abandon">Retirer</button>' +
        '<button type="button" class="btn btn-accent btn-sm" id="pr-b-relancer">Relancer</button></div>');
      $('pr-b-abandon').onclick = () => abandonner(b.id);
      $('pr-b-relancer').onclick = async () => { await abandonner(b.id, true); lancerRecherche(b.requete, b.prospect_id); };
      return;
    }
    if (b.statut !== 'pret') { fermerFenetre(); showToast('Brouillon déjà traité.', 'info'); return; }
    const cible = b.prospect_id ? parId(b.prospect_id) : null;
    const entete =
      '<div class="pr-info">Fiche proposée par l\'IA : vérifier chaque champ avant d\'enregistrer. ' +
      (cible ? 'Elle remplacera la fiche « ' + esc(cible.nom) + ' » (les notes sont conservées).' : '') + '</div>' +
      ((b.proches || []).length ? '<div class="pr-alerte">' + icon('alert-triangle', 14) + '<span>Déjà en base, noms proches : ' +
        b.proches.map(x => esc(x.nom + (x.ville ? ' (' + x.ville + ')' : ''))).join(', ') + '</span></div>' : '');
    fenFormulaire(titre, b.fiche, { pid: b.prospect_id, brouillon: b.id, entete });
  }
  async function abandonner(id, silencieux) {
    try { await api('/api/ao/prospects/brouillons/' + id + '/abandonner', { method: 'POST' }); } catch (e) { /* déjà retiré */ }
    P.brouillons = P.brouillons.filter(x => String(x.id) !== String(id));
    PR.rendreBrouillons();
    if (!silencieux) { fermerFenetre(); showToast('Brouillon retiré.', 'info'); }
  }

  // Formulaire commun : nouveau, modification, validation d'un brouillon.
  function champ(id, label, val, attrs) {
    return '<div class="field"><label for="' + id + '">' + esc(label) + '</label><input id="' + id + '" value="' + escAttr(val == null ? '' : val) + '"' + (attrs || '') + '></div>';
  }
  function zone(id, label, val, rows) {
    return '<div class="field"><label for="' + id + '">' + esc(label) + '</label><textarea id="' + id + '" rows="' + (rows || 3) + '">' + esc(val || '') + '</textarea></div>';
  }
  function choix(id, label, liste, val) {
    return '<div class="field"><label for="' + id + '">' + esc(label) + '</label><select id="' + id + '">' + liste.map(x =>
      '<option value="' + escAttr(x.code) + '"' + (x.code === val ? ' selected' : '') + '>' + esc(x.libelle) + '</option>').join('') + '</select></div>';
  }
  function fenFormulaire(titre, f, o) {
    const c = f.contacts || { emails: f.emails, telephones: f.telephones, linkedin: f.linkedin, personnes: f.personnes };
    const doms = P.domaines.filter(d => d.actif || d.code === f.domaine_code);
    const sourcesHtml = (f.sources || []).filter(s => urlSure(s.url)).map(s =>
      '<li><a href="' + escAttr(s.url) + '" target="_blank" rel="noopener">' + esc(s.titre || s.url) + '</a></li>').join('');
    cadre(titre, (o.entete || '') +
      (o.brouillon ? '<div class="pr-badges pr-badges-g"><span class="pr-badge pr-conf-' + escAttr(f.confiance) + '">' + esc(lib(P.confiances, f.confiance)) + '</span></div>' : '') +
      (o.brouillon && sourcesHtml ? '<details class="pr-details" open><summary>Sources (' + (f.sources || []).length + ')</summary><ul class="pr-sources">' + sourcesHtml + '</ul></details>' : '') +
      '<div class="form-row">' + champ('pf-nom', 'Nom', f.nom, ' maxlength="200" required') + champ('pf-groupe', 'Groupe', f.groupe) + '</div>' +
      '<div class="form-row">' + choix('pf-domaine', 'Domaine', doms, f.domaine_code) + choix('pf-confiance', 'Confiance', P.confiances, f.confiance) + '</div>' +
      '<div class="form-row">' + champ('pf-pays', 'Pays', f.pays) + champ('pf-code-pays', 'Code pays (ISO)', f.code_pays, ' maxlength="2"') + '</div>' +
      '<div class="form-row">' + champ('pf-ville', 'Ville', f.ville) + champ('pf-site', 'Site web', f.site_web, ' type="url" placeholder="https://"') + '</div>' +
      champ('pf-adresse', 'Adresse', f.adresse) +
      '<div class="form-row">' + champ('pf-lat', 'Latitude', f.lat, ' type="number" step="any" min="-90" max="90"') + champ('pf-lon', 'Longitude', f.lon, ' type="number" step="any" min="-180" max="180"') + '</div>' +
      zone('pf-activite', 'Activité', f.activite, 3) + zone('pf-pertinence', 'Pertinence pour nos achats', f.pertinence_sifa, 2) +
      zone('pf-incertitudes', 'Incertitudes', f.incertitudes, 2) +
      '<div class="form-row">' + zone('pf-emails', 'Emails (un par ligne)', (c.emails || []).join('\n'), 2) + zone('pf-tels', 'Téléphones (un par ligne)', (c.telephones || []).join('\n'), 2) + '</div>' +
      zone('pf-personnes', 'Personnes (une par ligne : nom ; fonction ; email)', (c.personnes || []).map(x => [x.nom, x.fonction, x.email].filter(v => v != null).join(' ; ')).join('\n'), 2) +
      zone('pf-linkedin', 'LinkedIn (une adresse par ligne)', (c.linkedin || []).join('\n'), 1) +
      '<div class="form-row">' + zone('pf-catalogue', 'Catalogue (un par ligne)', (f.catalogue || []).join('\n'), 3) + zone('pf-certifs', 'Certifications (une par ligne)', (f.certifications || []).join('\n'), 3) + '</div>' +
      '<div class="form-row">' + zone('pf-salons', 'Salons (un par ligne)', (f.salons || []).join('\n'), 2) + zone('pf-entites', 'Entités liées (une par ligne)', (f.entites_liees || []).join('\n'), 2) + '</div>' +
      zone('pf-sources', 'Sources (une par ligne : adresse ; titre)', (f.sources || []).map(s => s.url + (s.titre ? ' ; ' + s.titre : '')).join('\n'), 3) +
      '<div class="form-row">' + choix('pf-langue', 'Langue du premier contact', P.langues, f.langue || 'en') + '<div></div></div>' +
      (o.brouillon ? '' : zone('pf-notes', 'Notes internes', f.notes, 2)) +
      '<div class="modal-actions">' + (o.brouillon ? '<button type="button" class="pr-btn" id="pf-abandon">Abandonner</button>' : '') +
      '<button type="button" class="pr-btn" id="pf-annuler">Annuler</button>' +
      '<button type="button" class="btn btn-accent btn-sm" id="pf-ok">' + (o.brouillon ? 'Valider et enregistrer' : 'Enregistrer') + '</button></div>', true);
    $('pf-annuler').onclick = () => fermerFenetre();
    if ($('pf-abandon')) $('pf-abandon').onclick = () => abandonner(o.brouillon);
    $('pf-ok').onclick = () => enregistrer(o);
    requestAnimationFrame(() => { const n = $('pf-nom'); if (n && !n.value) n.focus(); });
  }
  function lireFormulaire() {
    const v = id => ($(id) ? $(id).value.trim() : '');
    const par = id => v(id).split('\n').map(x => x.trim()).filter(Boolean);
    const corps = {
      nom: v('pf-nom'), groupe: v('pf-groupe'), domaine_code: v('pf-domaine'), confiance: v('pf-confiance'),
      pays: v('pf-pays'), code_pays: v('pf-code-pays'), ville: v('pf-ville'), site_web: v('pf-site'), adresse: v('pf-adresse'),
      lat: v('pf-lat') === '' ? null : parseFloat(v('pf-lat')), lon: v('pf-lon') === '' ? null : parseFloat(v('pf-lon')),
      activite: v('pf-activite'), pertinence_sifa: v('pf-pertinence'), incertitudes: v('pf-incertitudes'),
      emails: par('pf-emails'), telephones: par('pf-tels'), linkedin: par('pf-linkedin'),
      personnes: par('pf-personnes').map(l => { const x = l.split(';').map(s => s.trim()); return { nom: x[0] || '', fonction: x[1] || '', email: x[2] || '' }; }),
      catalogue: par('pf-catalogue'), certifications: par('pf-certifs'), salons: par('pf-salons'), entites_liees: par('pf-entites'),
      sources: par('pf-sources').map(l => { const i = l.indexOf(';'); return i < 0 ? { url: l } : { url: l.slice(0, i).trim(), titre: l.slice(i + 1).trim() }; }),
      langue: v('pf-langue'),
    };
    if ($('pf-notes')) corps.notes = v('pf-notes');
    return corps;
  }
  async function enregistrer(o) {
    const corps = lireFormulaire();
    if (!corps.nom) { showToast('Nom du prospect obligatoire.', 'danger'); return; }
    if ((corps.lat == null) !== (corps.lon == null)) { showToast('Latitude et longitude vont ensemble.', 'danger'); return; }
    if (o.brouillon) corps.brouillon_id = o.brouillon;
    const btn = $('pf-ok'); if (btn) btn.disabled = true;
    try {
      const p = await api('/api/ao/prospects' + (o.pid ? '/' + o.pid : ''), {
        method: o.pid ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corps) });
      PR.remplacer(p);
      if (o.brouillon) { P.brouillons = P.brouillons.filter(x => String(x.id) !== String(o.brouillon)); }
      fermerFenetre();
      P.sel = p.id;
      PR.rendreTout();
      if (P.carte && p.lat != null) P.carte.centrer(p.lat, p.lon, 4);
      showToast('Prospect enregistré.', 'success');
    } catch (e) { showToast(e.message, 'danger'); if (btn) btn.disabled = false; }
  }

  // Email de premier contact : rédigé par MySifa, envoyé depuis la messagerie de l'utilisateur.
  function fenEmail(id) {
    const p = parId(id);
    if (!p) { P.fen = null; showToast('Prospect introuvable.', 'danger'); return; }
    cadre('Email de contact · ' + p.nom,
      '<div class="pr-info">MySifa rédige le modèle ; l\'envoi part de votre messagerie (Outlook), rien n\'est envoyé d\'ici.</div>' +
      '<div class="form-row">' + choix('pe-langue', 'Langue', P.langues, p.langue || 'en') +
      '<div class="field"><label for="pe-consigne">Précision (facultatif)</label><input id="pe-consigne" maxlength="400" placeholder="ex. rencontré au salon, intéressé par le thermique"></div></div>' +
      '<div class="modal-actions pr-actions-g"><button type="button" class="btn btn-accent btn-sm" id="pe-rediger">Rédiger le modèle</button></div>' +
      '<div id="pe-resultat"></div>', true);
    $('pe-rediger').onclick = () => redigerEmail(p);
  }
  async function redigerEmail(p) {
    const btn = $('pe-rediger');
    btn.disabled = true; btn.textContent = 'Rédaction…';
    try {
      const m = await api('/api/ao/prospects/' + p.id + '/email', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ langue: $('pe-langue').value, consigne: $('pe-consigne').value }) });
      if (!P.fen || P.fen.type !== 'email') return;
      P.email = m;
      $('pe-resultat').innerHTML =
        (m.ia ? '' : '<div class="pr-info">Modèle standard : la rédaction IA est indisponible.</div>') +
        champ('pe-a', 'À', (m.a || [])[0] || '', ' type="email" placeholder="adresse du destinataire"') +
        champ('pe-objet', 'Objet', m.objet || '') + zone('pe-corps', 'Message', m.corps || '', 10) +
        '<div class="modal-actions"><button type="button" class="pr-btn" id="pe-copier">' + icon('copy', 14) + 'Copier le texte</button>' +
        '<a class="btn btn-accent btn-sm pr-mailto" id="pe-mailto" href="#">' + icon('mail', 14) + 'Ouvrir dans la messagerie</a></div>';
      const maj = () => {
        $('pe-mailto').href = 'mailto:' + encodeURIComponent($('pe-a').value.trim()).replace(/%40/g, '@') +
          '?subject=' + encodeURIComponent($('pe-objet').value) + '&body=' + encodeURIComponent($('pe-corps').value);
      };
      ['pe-a', 'pe-objet', 'pe-corps'].forEach(i => $(i).addEventListener('input', maj));
      maj();
      $('pe-copier').onclick = async () => {
        try { await navigator.clipboard.writeText($('pe-objet').value + '\n\n' + $('pe-corps').value); showToast('Texte copié.', 'success'); }
        catch (e) { showToast('Copie impossible : sélectionner le texte à la main.', 'danger'); }
      };
      $('pe-mailto').addEventListener('click', () => {
        const q = parId(p.id);
        if (q && q.statut === 'a_contacter') setTimeout(() => PR.changerStatut(p.id, 'contacte'), 300);
      });
    } catch (e) { showToast(e.message, 'danger'); }
    finally { if ($('pe-rediger')) { btn.disabled = false; btn.textContent = 'Rédiger à nouveau'; } }
  }

  // Domaines : référentiel éditable.
  function fenDomaines() {
    const ligne = d => '<tr data-id="' + escAttr(d.id) + '"><td><input type="color" class="pd-couleur" value="' + escAttr(couleurSure(d.couleur).startsWith('#') ? d.couleur : '') + '" aria-label="Couleur"></td>' +
      '<td><input class="pd-libelle" value="' + escAttr(d.libelle) + '" maxlength="80" aria-label="Libellé"></td>' +
      '<td><input class="pd-ordre" type="number" value="' + escAttr(d.ordre) + '" aria-label="Ordre"></td>' +
      '<td><input type="checkbox" class="pd-actif"' + (d.actif ? ' checked' : '') + ' aria-label="Actif"></td>' +
      '<td class="pd-act"><button type="button" class="pr-btn pd-ok">Enregistrer</button><button type="button" class="btn-icon pd-suppr" title="Supprimer">' + icon('trash', 14) + '</button></td></tr>';
    const dernier = P.domaines[P.domaines.length - 1];
    cadre('Domaines des prospects',
      '<div class="pr-info">La couleur est celle du point sur la carte. Un domaine utilisé ne se supprime pas : le désactiver.</div>' +
      '<div class="pr-table-scroll"><table class="data-table pr-table-dom"><thead><tr><th>Couleur</th><th>Libellé</th><th>Ordre</th><th>Actif</th><th></th></tr></thead><tbody>' +
      P.domaines.map(ligne).join('') + '</tbody></table></div>' +
      '<div class="pr-lab">Ajouter un domaine</div><div class="pd-ajout"><input type="color" id="pd-n-couleur" value="' + escAttr(dernier ? couleurSure(dernier.couleur) : '') + '" aria-label="Couleur">' +
      '<input id="pd-n-libelle" maxlength="80" placeholder="Libellé, ex. Encres"><button type="button" class="btn btn-accent btn-sm" id="pd-n-ok">Ajouter</button></div>', true);
    const appliquer = doms => { P.domaines = doms; PR.rendreFacettes(); PR.rendreResultats(); PR.rendreFiche(); fenDomaines(); };
    $('pr-fen-corps').querySelectorAll('tr[data-id]').forEach(tr => {
      const id = tr.dataset.id;
      tr.querySelector('.pd-ok').onclick = async () => {
        try {
          appliquer(await api('/api/ao/prospects/domaines/' + id, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
            libelle: tr.querySelector('.pd-libelle').value, couleur: tr.querySelector('.pd-couleur').value,
            ordre: tr.querySelector('.pd-ordre').value, actif: tr.querySelector('.pd-actif').checked }) }));
          showToast('Domaine enregistré.', 'success');
        } catch (e) { showToast(e.message, 'danger'); }
      };
      tr.querySelector('.pd-suppr').onclick = async () => {
        if (!confirm('Supprimer ce domaine ?')) return;
        try { appliquer(await api('/api/ao/prospects/domaines/' + id, { method: 'DELETE' })); showToast('Domaine supprimé.', 'success'); }
        catch (e) { showToast(e.message, 'danger'); }
      };
    });
    $('pd-n-ok').onclick = async () => {
      try {
        appliquer(await api('/api/ao/prospects/domaines', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ libelle: $('pd-n-libelle').value, couleur: $('pd-n-couleur').value, ordre: (P.domaines.length + 1) * 10 }) }));
        showToast('Domaine ajouté.', 'success');
      } catch (e) { showToast(e.message, 'danger'); }
    };
  }



  // ── Adresse des fenêtres ───────────────────────────────────────────
  function etatFenetre(params) {
    // Fenêtre fermée par un autre chemin (closeModal de la page) : oubliée.
    if (P.fen && !fenetreVivante() && !P.ouvrant) P.fen = null;
    if (!P.fen) return '';
    const cle = FENETRES[P.fen.type];
    params[cle] = P.fen.id;
    return '/' + cle;
  }
  async function allerFenetre(u) {
    let voulue = null;
    Object.keys(FENETRES).forEach(t => { const v = u.get(FENETRES[t], null); if (v && v.length <= 40 && /^[0-9a-z_]+$/i.test(v)) voulue = { type: t, id: v }; });
    const cour = fenetreVivante() ? P.fen : null;
    if (cour && (!voulue || cour.type !== voulue.type || cour.id !== voulue.id)) fermerFenetre();
    if (voulue && !(fenetreVivante() && P.fen.type === voulue.type && P.fen.id === voulue.id)) await ouvrirFenetre(voulue.type, voulue.id);
  }

  Object.assign(PR, {
    ficheHtml, brancherFiche, lancerRecherche, ouvrirFenetre, fermerFenetre, cadre, champ, zone, choix,
    etatFenetre, allerFenetre, fenetres: FENETRES,
    fermerFenetreSiOuverte: () => { if (fenetreVivante()) fermerFenetre(); },
  });
})();
