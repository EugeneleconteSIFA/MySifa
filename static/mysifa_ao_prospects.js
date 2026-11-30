/*
 * MySifa — MyAO › Prospects fournisseurs (30/11/2026).
 *
 * Section montée par la page /ao (ao_page.py) quand S.section === 'prospects'.
 * État propre (P), jamais mêlé à S. Utilise les utilitaires de la page :
 * api(), escHtml(), escAttr(), icon(), showToast(), goToAoSection().
 *
 * Carte à gauche (static/mysifa_carte_monde.js), filtres et liste à droite,
 * fiche sous la carte ; une colonne sous 700 px.
 *
 * Adresse (url-etat.md) : exposée par MyAOProspects.adresse.etat() / aller(),
 * appelés par static/ao_url.js. Clés : domaine (multiple, seulement quand un
 * domaine est masqué), pays, confiance, statut, prospect ; fenêtres
 * brouillon, email, modifier_prospect, nouveau_prospect=manuel,
 * domaines=reglages. Hors adresse : recherche texte, confirmations.
 */
(function () {
  'use strict';
  if (window.MyAOProspects) return;

  const P = {
    charge: false, pret: null,
    liste: [], domaines: [], statuts: [], confiances: [], langues: [], brouillons: [],
    f: { masques: new Set(), pays: '', confiance: '', statut: '', q: '' },
    sel: null,
    fen: null,           // {type, id}
    brouillon: null,     // brouillon affiché
    email: null,         // email rédigé
    carte: null,
    sondage: 0,
  };

  // ── Utilitaires ────────────────────────────────────────────────────
  const $ = id => document.getElementById(id);
  const esc = s => escHtml(s == null ? '' : s);
  const domaine = code => P.domaines.find(d => d.code === code) || { code, libelle: code || 'Sans domaine', couleur: '' };
  const couleurSure = c => (/^#[0-9a-fA-F]{6}$/.test(c || '') ? c : 'var(--muted)');
  const lib = (liste, code) => { const x = liste.find(e => e.code === code); return x ? x.libelle : (code || ''); };
  const urlSure = u => (/^https?:\/\//i.test(String(u || '')) ? String(u) : '');
  const parId = id => P.liste.find(p => String(p.id) === String(id)) || null;

  async function charger() {
    const d = await api('/api/ao/prospects');
    P.liste = d.prospects || [];
    P.domaines = d.domaines || [];
    P.statuts = d.statuts || [];
    P.confiances = d.confiances || [];
    P.langues = d.langues || [];
    P.brouillons = d.brouillons || [];
    P.charge = true;
  }
  function assurerCharge() {
    if (!P.pret) P.pret = charger().catch(e => { P.pret = null; throw e; });
    return P.pret;
  }
  async function recharger() { P.pret = charger(); await P.pret; rendreTout(); }

  function visibles() {
    const q = P.f.q.trim().toLowerCase();
    return P.liste.filter(p => {
      if (P.f.masques.has(p.domaine_code || '')) return false;
      if (P.f.pays && (p.pays || '') !== P.f.pays) return false;
      if (P.f.confiance && p.confiance !== P.f.confiance) return false;
      if (P.f.statut && p.statut !== P.f.statut) return false;
      if (!q) return true;
      const texte = [p.nom, p.groupe, p.pays, p.ville, p.activite, p.pertinence_sifa, domaine(p.domaine_code).libelle,
        (p.catalogue || []).join(' '), (p.entites_liees || []).join(' ')].join(' ').toLowerCase();
      return texte.includes(q);
    });
  }

  // ── Montage de la section ──────────────────────────────────────────
  function monter(zone) {
    zone.innerHTML =
      '<div class="pr-page">' +
      '<div class="page-hdr pr-hdr"><div><h1>Prospects fournisseurs</h1><div class="pr-sous" id="pr-sous"></div></div>' +
      '<form class="pr-ia" id="pr-ia-form" autocomplete="off">' +
      '<input id="pr-ia-nom" type="text" maxlength="200" placeholder="Ajouter une société : nom, ville ou pays…" aria-label="Société à rechercher">' +
      '<button type="submit" class="btn btn-accent btn-sm">Chercher avec l\'IA</button></form>' +
      '<div class="pr-hdr-actions"><button type="button" class="pr-btn" id="pr-btn-manuel">' + icon('plus', 14) + 'Ajout manuel</button>' +
      '<button type="button" class="pr-btn" id="pr-btn-domaines">' + icon('tag', 14) + 'Domaines</button></div></div>' +
      '<div id="pr-brouillons" class="pr-brouillons"></div>' +
      '<div class="pr-grille"><div class="pr-gauche"><div class="pr-carte" id="pr-carte"></div>' +
      '<div class="pr-fiche" id="pr-fiche"></div></div>' +
      '<aside class="pr-droite">' +
      '<input id="pr-q" type="search" placeholder="Rechercher (nom, ville, pays, activité…)" aria-label="Rechercher un prospect">' +
      '<div class="pr-lab">Domaine</div><div id="pr-chips" class="pr-chips"></div>' +
      '<div class="pr-lab">Pays</div><select id="pr-pays" aria-label="Pays"></select>' +
      '<div class="pr-deux"><div><div class="pr-lab">Confiance</div><select id="pr-conf" aria-label="Confiance"></select></div>' +
      '<div><div class="pr-lab">Statut</div><select id="pr-statut" aria-label="Statut"></select></div></div>' +
      '<div class="pr-lab pr-compte"><span id="pr-nb"></span><button type="button" class="pr-lien" id="pr-raz">Tout afficher</button></div>' +
      '<div id="pr-liste" class="pr-liste" role="list"></div></aside></div></div>';

    if (P.carte) P.carte.detruire();
    P.carte = MySifaCarteMonde.creer($('pr-carte'), {
      couleur: p => couleurSure(domaine(p.domaine_code).couleur),
      titre: p => p.nom + (p.ville ? ' · ' + p.ville : ''),
      surPoint: p => ouvrir(p.id, true),
      surGroupe: l => { P.f.q = ''; $('pr-q').value = ''; ouvrir(l[0].id, false); showToast(l.length + ' prospects au même endroit : voir la liste.', 'info'); },
    });

    $('pr-ia-form').addEventListener('submit', e => { e.preventDefault(); lancerRecherche($('pr-ia-nom').value); });
    $('pr-btn-manuel').onclick = () => ouvrirFenetre('nouveau', 'manuel');
    $('pr-btn-domaines').onclick = () => ouvrirFenetre('domaines', 'reglages');
    const q = $('pr-q');
    q.value = P.f.q;
    q.addEventListener('input', () => { P.f.q = q.value; rendreResultats(); });
    q.addEventListener('keydown', e => { if (e.key === 'Escape') { q.value = ''; P.f.q = ''; rendreResultats(); } });
    $('pr-pays').onchange = e => { P.f.pays = e.target.value; rendreResultats(); };
    $('pr-conf').onchange = e => { P.f.confiance = e.target.value; rendreResultats(); };
    $('pr-statut').onchange = e => { P.f.statut = e.target.value; rendreResultats(); };
    $('pr-raz').onclick = () => { P.f = { masques: new Set(), pays: '', confiance: '', statut: '', q: '' }; q.value = ''; rendreFiltres(); rendreResultats(); };

    if (!P.charge) {
      $('pr-liste').innerHTML = '<div class="pr-vide">Chargement…</div>';
      $('pr-fiche').innerHTML = '';
      assurerCharge().then(rendreTout).catch(e => {
        if (e && e.status === 401) { redirectToLogin(); return; }
        $('pr-liste').innerHTML = '<div class="pr-vide">Erreur de chargement : ' + esc(e.message) + '</div>';
      });
    } else rendreTout();
  }
  const monte = () => !!$('pr-liste');

  function rendreTout() {
    if (!monte()) return;
    rendreFiltres(); rendreBrouillons(); rendreResultats(); rendreFiche();
  }

  function rendreFiltres() {
    if (!monte()) return;
    const n = {};
    P.liste.forEach(p => { n[p.domaine_code || ''] = (n[p.domaine_code || ''] || 0) + 1; });
    $('pr-chips').innerHTML = P.domaines.filter(d => d.actif || n[d.code]).map(d =>
      '<button type="button" class="pr-chip' + (P.f.masques.has(d.code) ? ' off' : '') + '" data-code="' + escAttr(d.code) + '" aria-pressed="' + (!P.f.masques.has(d.code)) + '">' +
      '<span class="pr-pt" style="background:' + couleurSure(d.couleur) + '"></span>' + esc(d.libelle) +
      ' <span class="pr-chip-nb">' + (n[d.code] || 0) + '</span></button>').join('');
    $('pr-chips').querySelectorAll('.pr-chip').forEach(b => {
      b.onclick = () => {
        const c = b.dataset.code;
        if (P.f.masques.has(c)) P.f.masques.delete(c); else P.f.masques.add(c);
        b.classList.toggle('off'); b.setAttribute('aria-pressed', String(!P.f.masques.has(c)));
        rendreResultats();
      };
    });
    const pays = [...new Set(P.liste.map(p => p.pays).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'fr'));
    $('pr-pays').innerHTML = '<option value="">Tous les pays</option>' + pays.map(x =>
      '<option value="' + escAttr(x) + '"' + (x === P.f.pays ? ' selected' : '') + '>' + esc(x) + ' (' + P.liste.filter(p => p.pays === x).length + ')</option>').join('');
    $('pr-conf').innerHTML = '<option value="">Toutes</option>' + P.confiances.map(c =>
      '<option value="' + escAttr(c.code) + '"' + (c.code === P.f.confiance ? ' selected' : '') + '>' + esc(c.libelle.replace(/^Confiance /, '')) + '</option>').join('');
    $('pr-statut').innerHTML = '<option value="">Tous</option>' + P.statuts.map(c =>
      '<option value="' + escAttr(c.code) + '"' + (c.code === P.f.statut ? ' selected' : '') + '>' + esc(c.libelle) + '</option>').join('');
    const nbPays = pays.length;
    $('pr-sous').textContent = P.liste.length + ' fiche' + (P.liste.length > 1 ? 's' : '') + ' · ' + nbPays + ' pays';
  }

  function rendreBrouillons() {
    const z = $('pr-brouillons');
    if (!z) return;
    const b = P.brouillons.filter(x => x.statut !== 'valide' && x.statut !== 'abandonne');
    z.innerHTML = b.length ? '<span class="pr-lab-inline">Recherches IA</span>' + b.map(x =>
      '<button type="button" class="pr-brouillon pr-b-' + escAttr(x.statut) + '" data-id="' + escAttr(x.id) + '">' +
      esc(x.requete) + ' · ' + esc(x.statut === 'en_cours' ? 'en cours' : x.statut === 'pret' ? 'à valider' : 'échec') + '</button>').join('') : '';
    z.querySelectorAll('.pr-brouillon').forEach(el => { el.onclick = () => ouvrirFenetre('brouillon', el.dataset.id); });
  }

  function rendreResultats() {
    if (!monte()) return;
    const v = visibles();
    $('pr-nb').textContent = v.length + ' prospect' + (v.length > 1 ? 's' : '');
    const filtre = P.f.masques.size || P.f.pays || P.f.confiance || P.f.statut || P.f.q;
    $('pr-raz').hidden = !filtre;
    const L = $('pr-liste');
    if (!v.length) {
      L.innerHTML = '<div class="pr-vide">' + (P.f.q ? 'Aucun résultat pour « ' + esc(P.f.q) + ' »' : 'Aucun prospect pour ces filtres.') + '</div>';
    } else {
      L.innerHTML = v.map(p => {
        const d = domaine(p.domaine_code);
        const statut = p.statut && p.statut !== 'a_contacter' ? '<span class="pr-st pr-st-' + escAttr(p.statut) + '">' + esc(lib(P.statuts, p.statut)) + '</span>' : '';
        return '<div class="pr-li' + (String(p.id) === String(P.sel) ? ' sel' : '') + '" role="listitem" tabindex="0" data-id="' + escAttr(p.id) + '">' +
          '<span class="pr-pt" style="background:' + couleurSure(d.couleur) + '"></span><div class="pr-li-txt"><div class="pr-li-nom">' + esc(p.nom) + '</div>' +
          '<div class="pr-li-sous">' + esc([p.ville, p.pays].filter(Boolean).join(' · ')) +
          (p.confiance === 'basse' ? ' · <span class="pr-txt-danger">confiance basse</span>' : '') + '</div></div>' + statut + '</div>';
      }).join('');
      L.querySelectorAll('.pr-li').forEach(el => {
        el.onclick = () => ouvrir(el.dataset.id, true);
        el.onkeydown = e => { if (e.key === 'Enter') ouvrir(el.dataset.id, true); };
      });
    }
    if (P.carte) { P.carte.points(v); P.carte.selection(P.sel); }
  }

  // ── Fiche ──────────────────────────────────────────────────────────
  function ouvrir(id, zoomer) {
    const p = parId(id);
    if (!p) return;
    P.sel = p.id;
    rendreFiche(); rendreResultats();
    if (zoomer && P.carte && p.lat != null) P.carte.centrer(p.lat, p.lon, 6);
    const sel = document.querySelector('.pr-li.sel');
    if (sel) sel.scrollIntoView({ block: 'nearest' });
    if (zoomer && window.innerWidth < 700) { const f = $('pr-fiche'); if (f) f.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
  }
  function fermerFiche() { P.sel = null; rendreFiche(); rendreResultats(); }

  function puces(l) { return (l || []).map(x => '<span class="pr-puce">' + esc(x) + '</span>').join(''); }
  function bloc(titre, html) { return html ? '<div class="pr-bloc"><div class="pr-lab">' + esc(titre) + '</div>' + html + '</div>' : ''; }

  function rendreFiche() {
    const z = $('pr-fiche');
    if (!z) return;
    const p = parId(P.sel);
    if (!p) { z.className = 'pr-fiche pr-fiche-vide'; z.textContent = 'Cliquer un point ou une ligne pour ouvrir la fiche.'; return; }
    z.className = 'pr-fiche';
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
    z.innerHTML =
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
      (p.created_at ? ' · ajoutée le ' + esc(dateFr(p.created_at)) : '') + (p.contacte_le ? ' · contacté le ' + esc(dateFr(p.contacte_le)) : '') + '</div>';

    $('pr-fermer-fiche').onclick = fermerFiche;
    $('pr-fiche-statut').onchange = e => changerStatut(p.id, e.target.value);
    $('pr-email').onclick = () => ouvrirFenetre('email', p.id);
    $('pr-modifier').onclick = () => ouvrirFenetre('modifier', p.id);
    $('pr-enrichir').onclick = () => lancerRecherche(p.nom, p.id);
    $('pr-supprimer').onclick = () => supprimer(p);
    if ($('pr-convertir')) $('pr-convertir').onclick = () => convertir(p);
    if ($('pr-voir-four')) $('pr-voir-four').onclick = () => goToAoSection('fournisseurs');
  }
  function dateFr(s) { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || ''); return m ? m[3] + '/' + m[2] + '/' + m[1] : ''; }

  function remplacer(p) {
    const i = P.liste.findIndex(x => x.id === p.id);
    if (i >= 0) P.liste[i] = p; else P.liste.push(p);
    P.liste.sort((a, b) => a.nom.localeCompare(b.nom, 'fr', { sensitivity: 'base' }));
  }

  async function changerStatut(id, statut) {
    try {
      const p = await api('/api/ao/prospects/' + id + '/statut', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ statut }) });
      remplacer(p); rendreFiltres(); rendreResultats(); rendreFiche();
      showToast('Statut enregistré.', 'success');
    } catch (e) { showToast(e.message, 'danger'); rendreFiche(); }
  }

  async function supprimer(p) {
    if (!confirm('Supprimer le prospect « ' + p.nom + ' » ? Cette action est définitive.')) return;
    try {
      await api('/api/ao/prospects/' + p.id, { method: 'DELETE' });
      P.liste = P.liste.filter(x => x.id !== p.id);
      P.sel = null;
      rendreTout();
      showToast('Prospect supprimé.', 'success');
    } catch (e) { showToast(e.message, 'danger'); }
  }

  async function convertir(p, lier) {
    if (!lier && !confirm('Créer « ' + p.nom + ' » dans le carnet fournisseurs ?')) return;
    try {
      const r = await api('/api/ao/prospects/' + p.id + '/convertir', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ lier_existant: !!lier }) });
      remplacer(r); rendreFiltres(); rendreResultats(); rendreFiche();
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
      rendreBrouillons();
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
    try { await assurerCharge(); } catch (e) { showToast(e.message, 'danger'); P.fen = null; return; }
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
    rendreBrouillons();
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
    rendreBrouillons();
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
      remplacer(p);
      if (o.brouillon) { P.brouillons = P.brouillons.filter(x => String(x.id) !== String(o.brouillon)); }
      fermerFenetre();
      P.sel = p.id;
      rendreTout();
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
        if (q && q.statut === 'a_contacter') setTimeout(() => changerStatut(p.id, 'contacte'), 300);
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
    const appliquer = doms => { P.domaines = doms; rendreFiltres(); rendreResultats(); rendreFiche(); fenDomaines(); };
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

  // ── Adresse (lue et écrite par static/ao_url.js) ───────────────────
  function etat() {
    const params = {};
    let nav = '';
    if (P.charge && P.f.masques.size) params.domaine = P.domaines.map(d => d.code).filter(c => !P.f.masques.has(c));
    if (P.f.pays) params.pays = P.f.pays;
    if (P.f.confiance) params.confiance = P.f.confiance;
    if (P.f.statut) params.statut = P.f.statut;
    if (P.sel != null) { params.prospect = String(P.sel); nav += '/prospect'; }
    // Fenêtre fermée par un autre chemin (closeModal de la page) : oubliée.
    if (P.fen && !fenetreVivante() && !P.ouvrant) P.fen = null;
    if (P.fen) { const cle = FENETRES[P.fen.type]; params[cle] = P.fen.id; nav += '/' + cle; }
    return { params, nav };
  }
  const CLES = ['domaine', 'pays', 'confiance', 'statut', 'prospect', ...Object.values(FENETRES)];

  async function aller(u, complet) {
    P.ouvrant = true;
    try {
      await assurerCharge();
      const codes = P.domaines.map(d => d.code);
      const doms = u.tous('domaine').filter(c => codes.includes(c));
      if (doms.length) P.f.masques = new Set(codes.filter(c => !doms.includes(c)));
      else if (complet) P.f.masques = new Set();
      const pays = u.get('pays', null);
      if (pays != null) P.f.pays = pays.slice(0, 80); else if (complet) P.f.pays = '';
      const conf = u.get('confiance', null, P.confiances.map(c => c.code));
      if (conf != null) P.f.confiance = conf; else if (complet) P.f.confiance = '';
      const st = u.get('statut', null, P.statuts.map(c => c.code));
      if (st != null) P.f.statut = st; else if (complet) P.f.statut = '';
      const pid = u.get('prospect', null);
      P.sel = pid && /^[0-9]+$/.test(pid) && parId(pid) ? Number(pid) : (complet || pid ? null : P.sel);
      rendreTout();
      if (P.sel != null && P.carte) { const p = parId(P.sel); if (p && p.lat != null) P.carte.centrer(p.lat, p.lon, 4); }
      let voulue = null;
      Object.keys(FENETRES).forEach(t => { const v = u.get(FENETRES[t], null); if (v && v.length <= 40 && /^[0-9a-z_]+$/i.test(v)) voulue = { type: t, id: v }; });
      const cour = fenetreVivante() ? P.fen : null;
      if (cour && (!voulue || cour.type !== voulue.type || cour.id !== voulue.id)) fermerFenetre();
      if (voulue && !(fenetreVivante() && P.fen.type === voulue.type && P.fen.id === voulue.id)) await ouvrirFenetre(voulue.type, voulue.id);
    } finally { P.ouvrant = false; }
  }

  window.MyAOProspects = {
    monter,
    adresse: { etat, aller, cles: CLES, quitter: () => { if (fenetreVivante()) fermerFenetre(); } },
    recharger,
  };
})();
