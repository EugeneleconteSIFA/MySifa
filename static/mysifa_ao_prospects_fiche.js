/*
 * MySifa — MyAO › Prospects : fiche en panneau latéral.
 *
 * Onglets Aperçu, Catalogue, Contacts, Échanges, Sources ; fiche précédente
 * et suivante (flèches de l'en-tête ou du clavier) dans l'ordre de la liste ;
 * prospects similaires (même groupe, puis même domaine et même pays) ;
 * favori (étoile) ; journal des échanges et date de relance.
 *
 * Chargé après mysifa_ao_prospects.js (espace partagé window.MyAOProspects).
 * Adresse : l'onglet ouvert va dans `fiche_onglet` (Aperçu par défaut).
 */
(function () {
  'use strict';
  const PR = window.MyAOProspects;
  if (!PR || PR.ficheHtml) return;
  const { P, $, esc, domaine, couleurSure, lib, urlSure, parId, dateFr, initiale, relanceEnRetard } = PR;

  const ONGLETS = [['apercu', 'Aperçu'], ['catalogue', 'Catalogue'], ['contacts', 'Contacts'], ['echanges', 'Échanges'], ['sources', 'Sources']];
  P.onglet = 'apercu';
  P.echanges = {};        // id du prospect → journal chargé

  function svgEtoile(pleine) {
    return '<svg class="pr-etoile" width="14" height="14" viewBox="0 0 24 24" fill="' + (pleine ? 'currentColor' : 'none') +
      '" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true">' +
      '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>';
  }
  const puces = l => (l || []).map(x => '<span class="pr-puce">' + esc(x) + '</span>').join('');
  const bloc = (titre, html) => (html ? '<div class="pr-bloc"><div class="pr-lab">' + esc(titre) + '</div>' + html + '</div>' : '');
  const vide = t => '<div class="pr-onglet-vide">' + esc(t) + '</div>';

  function relanceBadge(p) {
    if (!p.relance_le) return '';
    return '<span class="pr-relance' + (relanceEnRetard(p) ? ' retard' : '') + '">' +
      (relanceEnRetard(p) ? 'Relance en retard · ' : 'Relance le ') + esc(dateFr(p.relance_le)) + '</span>';
  }

  // Décor des vignettes : étoile de favori et relance.
  const boutonFavori = p =>
    '<button type="button" class="pr-fav' + (p.favori ? ' on' : '') + '" data-fav="' + escAttr(p.id) + '" title="' +
    (p.favori ? 'Retirer des favoris' : 'Ajouter aux favoris') + '" aria-pressed="' + !!p.favori + '">' + svgEtoile(!!p.favori) + '</button>';
  PR.decorVignette = p => boutonFavori(p) + (p.relance_le ? '<div class="pr-vg-relance">' + relanceBadge(p) + '</div>' : '');
  PR.clicVignette = (e, id) => {
    const b = e.target.closest && e.target.closest('[data-fav]');
    if (!b) return false;
    e.stopPropagation();
    basculerFavori(id);
    return true;
  };

  async function basculerFavori(id) {
    const p = parId(id);
    if (!p) return;
    try {
      const r = await api('/api/ao/prospects/' + p.id + '/favori', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ favori: !p.favori }) });
      PR.remplacer(r); PR.rafraichir();
      if (PR.vues[P.vue]) PR.rendreResultats();
    } catch (e) { showToast(e.message, 'danger'); }
  }

  // ── Voisins (ordre de la liste affichée) et similaires ─────────────
  function voisins(p) {
    const v = PR.visibles();
    const i = v.findIndex(x => x.id === p.id);
    if (i < 0) return { prec: null, suiv: null, rang: 0, total: v.length };
    return { prec: v[i - 1] || null, suiv: v[i + 1] || null, rang: i + 1, total: v.length };
  }
  function similaires(p) {
    const score = x => (p.groupe && x.groupe && x.groupe.toLowerCase() === p.groupe.toLowerCase() ? 4 : 0) +
      (x.domaine_code === p.domaine_code ? 2 : 0) + (x.pays && x.pays === p.pays ? 1 : 0);
    return P.liste.filter(x => x.id !== p.id).map(x => [score(x), x]).filter(([s]) => s >= 2)
      .sort((a, b) => b[0] - a[0] || a[1].nom.localeCompare(b[1].nom, 'fr')).slice(0, 6).map(([, x]) => x);
  }

  // ── Contenu des onglets ────────────────────────────────────────────
  function ongletApercu(p) {
    const sim = similaires(p);
    const score = '<div class="pr-score-bloc">' + (p.score != null
      ? PR.badgeScore(p) + '<div><b>Score de pertinence</b><span>' + esc(p.score_justification || '') + '</span>' +
        (p.score_le ? '<small>Calculé le ' + esc(dateFr(p.score_le)) + '</small>' : '') + '</div>'
      : '<div><b>Score de pertinence</b><span>Pas encore calculé : il compare la fiche aux matières achetées et au carnet fournisseurs.</span></div>') +
      '<button type="button" class="pr-btn" id="pr-score-un">' + (p.score != null ? 'Recalculer' : 'Calculer') + '</button></div>';
    return score + (p.activite ? '<p class="pr-activite">' + esc(p.activite) + '</p>' : vide('Activité non renseignée.')) +
      (p.incertitudes ? '<div class="pr-alerte">' + icon('alert-triangle', 14) + '<span>' + esc(p.incertitudes) + '</span></div>' : '') +
      '<div class="pr-blocs">' +
      bloc('Pertinence', p.pertinence_sifa ? '<div>' + esc(p.pertinence_sifa) + '</div>' : '') +
      bloc('Groupe', p.groupe ? '<div>' + esc(p.groupe) + '</div>' : '') +
      bloc('Adresse', p.adresse ? '<div>' + esc(p.adresse) + '</div>' : '') +
      bloc('Entités liées', puces(p.entites_liees)) +
      bloc('Notes', p.notes ? '<div class="pr-notes">' + esc(p.notes) + '</div>' : '') +
      '</div>' +
      (sim.length ? '<div class="pr-lab">Prospects similaires</div><div class="pr-similaires">' + sim.map(x =>
        '<button type="button" class="pr-sim" data-ouvrir="' + escAttr(x.id) + '"><span class="pr-sim-ico" style="--pr-c:' +
        couleurSure(domaine(x.domaine_code).couleur) + '">' + esc(initiale(x.nom)) + '</span><span class="pr-sim-txt"><b>' + esc(x.nom) +
        '</b><small>' + esc([x.ville, x.code_pays || x.pays].filter(Boolean).join(' · ')) +
        (x.groupe && p.groupe && x.groupe.toLowerCase() === p.groupe.toLowerCase() ? ' · même groupe' : '') + '</small></span></button>').join('') + '</div>' : '') +
      '<div class="pr-pied">' + esc(p.origine === 'ia' ? 'Fiche IA validée' : p.origine === 'salon' ? 'Reprise salon' : 'Saisie manuelle') +
      (p.created_at ? ' · ajoutée le ' + esc(dateFr(p.created_at)) : '') + (p.contacte_le ? ' · contacté le ' + esc(dateFr(p.contacte_le)) : '') + '</div>';
  }
  function ongletCatalogue(p) {
    const h = bloc('Catalogue', puces(p.catalogue)) + bloc('Certifications', puces(p.certifications)) + bloc('Salons', puces(p.salons));
    return h ? '<div class="pr-blocs pr-blocs-1">' + h + '</div>' : vide('Aucun produit ni certification renseigné. « Compléter par l\'IA » peut les chercher.');
  }
  function ongletContacts(p) {
    const c = p.contacts || {};
    const lignes = [
      ...(c.emails || []).map(e => ['Email', '<a href="mailto:' + escAttr(e) + '">' + esc(e) + '</a>']),
      ...(c.telephones || []).map(t => ['Téléphone', '<a href="tel:' + escAttr(t.replace(/[^0-9+]/g, '')) + '">' + esc(t) + '</a>']),
      ...(c.linkedin || []).filter(urlSure).map(u => ['LinkedIn', '<a href="' + escAttr(u) + '" target="_blank" rel="noopener">' + esc(u.replace(/^https?:\/\/(www\.)?/, '')) + '</a>']),
    ];
    const site = urlSure(p.site_web);
    if (site) lignes.unshift(['Site', '<a href="' + escAttr(site) + '" target="_blank" rel="noopener">' + esc(site.replace(/^https?:\/\/(www\.)?/, '')) + '</a>']);
    const pers = (c.personnes || []).map(x => '<div class="pr-personne"><b>' + esc(x.nom) + '</b>' + (x.fonction ? '<span>' + esc(x.fonction) + '</span>' : '') +
      (x.email ? '<a href="mailto:' + escAttr(x.email) + '">' + esc(x.email) + '</a>' : '') + '</div>').join('');
    if (!lignes.length && !pers) return vide('Aucun contact connu.');
    return (lignes.length ? '<dl class="pr-dl">' + lignes.map(([k, v]) => '<dt>' + esc(k) + '</dt><dd>' + v + '</dd>').join('') + '</dl>' : '') +
      (pers ? '<div class="pr-lab">Personnes</div>' + pers : '');
  }
  function ongletEchanges(p) {
    const j = P.echanges[p.id];
    const types = P.typesEchange.map(t => '<option value="' + escAttr(t.code) + '">' + esc(t.libelle) + '</option>').join('');
    return '<div class="pr-relance-ligne"><label for="pe-relance">Prochaine relance</label><input type="date" id="pe-relance" value="' + escAttr(p.relance_le || '') + '">' +
      '<button type="button" class="pr-btn" id="pe-relance-ok">Enregistrer</button>' + (p.relance_le ? '<button type="button" class="pr-lien" id="pe-relance-x">Retirer</button>' : '') + '</div>' +
      '<form class="pr-echange-form" id="pe-form" autocomplete="off"><div class="pr-echange-l"><select id="pe-type" aria-label="Type d\'échange">' + types + '</select>' +
      '<input type="date" id="pe-date" value="' + escAttr(PR.aujourdhui()) + '" aria-label="Date"></div>' +
      '<textarea id="pe-contenu" rows="2" maxlength="4000" placeholder="Ce qui a été dit, envoyé ou reçu…"></textarea>' +
      '<button type="submit" class="btn btn-accent btn-sm">Ajouter au journal</button></form>' +
      (!j ? '<div class="pr-onglet-vide">Chargement…</div>' : !j.length ? vide('Aucun échange consigné.') :
        '<ol class="pr-journal">' + j.map(e => '<li><div class="pr-journal-t"><b>' + esc(lib(P.typesEchange, e.type)) + '</b><span>' + esc(dateFr(e.date_echange)) +
          (e.auteur ? ' · ' + esc(e.auteur) : '') + '</span><button type="button" class="pr-journal-x" data-suppr="' + escAttr(e.id) + '" title="Supprimer">×</button></div>' +
          (e.contenu ? '<div class="pr-journal-c">' + esc(e.contenu) + '</div>' : '') + '</li>').join('') + '</ol>');
  }
  function ongletSources(p) {
    const s = (p.sources || []).filter(x => urlSure(x.url));
    return s.length ? '<ul class="pr-sources">' + s.map(x => '<li><a href="' + escAttr(x.url) + '" target="_blank" rel="noopener">' + esc(x.titre || x.url) + '</a>' +
      (x.titre ? '<small>' + esc(x.url.replace(/^https?:\/\//, '').slice(0, 60)) + '</small>' : '') + '</li>').join('') + '</ul>'
      : vide('Aucune source. Une fiche ajoutée par l\'IA garde les pages consultées.');
  }
  const CONTENU = { apercu: ongletApercu, catalogue: ongletCatalogue, contacts: ongletContacts, echanges: ongletEchanges, sources: ongletSources };

  function compteOnglet(p, k) {
    if (k === 'catalogue') return (p.catalogue || []).length + (p.certifications || []).length;
    if (k === 'contacts') { const c = p.contacts || {}; return (c.emails || []).length + (c.telephones || []).length + (c.personnes || []).length; }
    if (k === 'echanges') return p.nb_echanges || 0;
    if (k === 'sources') return (p.sources || []).length;
    return null;
  }

  // ── Panneau ────────────────────────────────────────────────────────
  function ficheHtml(p) {
    const d = domaine(p.domaine_code);
    const n = voisins(p);
    const four = p.fournisseur_id
      ? '<button type="button" class="pr-btn" id="pr-voir-four">' + icon('users', 14) + 'Fournisseur : ' + esc(p.fournisseur_nom || '#' + p.fournisseur_id) + '</button>'
      : '<button type="button" class="pr-btn" id="pr-convertir">' + icon('arrow-right', 14) + 'Passer en fournisseur</button>';
    const site = urlSure(p.site_web);
    if (!CONTENU[P.onglet]) P.onglet = 'apercu';
    return '<div class="pr-pan-tete">' +
      '<div class="pr-pan-nav"><button type="button" class="btn-icon" id="pr-prec" title="Fiche précédente (←)"' + (n.prec ? '' : ' disabled') + '>' + icon('arrow-left', 14) + '</button>' +
      '<span class="pr-pan-rang">' + (n.rang ? n.rang + ' / ' + n.total : '') + '</span>' +
      '<button type="button" class="btn-icon" id="pr-suiv" title="Fiche suivante (→)"' + (n.suiv ? '' : ' disabled') + '>' + icon('arrow-right', 14) + '</button></div>' +
      '<div class="pr-pan-d"><button type="button" class="btn-icon pr-fav-pan' + (p.favori ? ' on' : '') + '" id="pr-fav" title="' + (p.favori ? 'Retirer des favoris' : 'Ajouter aux favoris') + '">' + svgEtoile(!!p.favori) + '</button>' +
      '<button type="button" class="btn-icon" id="pr-fermer-fiche" title="Fermer (Échap)">×</button></div></div>' +
      '<div class="pr-fiche-tete">' + PR.pastilleLogo(p, 'pr-logo-fiche') +
      '<div><h2>' + esc(p.nom) + '</h2><div class="pr-fiche-lieu">' + esc([p.ville, p.pays].filter(Boolean).join(' · ')) + '</div>' +
      '<div class="pr-logo-actions"><label class="pr-lien" for="pr-logo-fichier">' + (p.logo_fichier ? 'Remplacer le logo' : 'Ajouter un logo') + '</label>' +
      '<input type="file" id="pr-logo-fichier" accept="image/png,image/jpeg,image/webp,image/gif,image/svg+xml,image/x-icon" hidden>' +
      (site && p.logo_source !== 'manuel' ? '<button type="button" class="pr-lien" id="pr-logo-site">Chercher sur le site</button>' : '') +
      (p.logo_fichier ? '<button type="button" class="pr-lien" id="pr-logo-x">Retirer</button>' : '') + '</div></div></div>' +
      '<div class="pr-badges"><span class="pr-badge"><span class="pr-pt" style="background:' + couleurSure(d.couleur) + '"></span>' + esc(d.libelle) + '</span>' +
      '<span class="pr-badge pr-conf-' + escAttr(p.confiance) + '">' + esc(lib(P.confiances, p.confiance)) + '</span>' +
      '<select id="pr-fiche-statut" class="pr-select-statut" aria-label="Étape du prospect">' + P.statuts.filter(s => s.actif || s.code === p.statut).map(s =>
        '<option value="' + escAttr(s.code) + '"' + (s.code === p.statut ? ' selected' : '') + '>' + esc(s.libelle) + '</option>').join('') + '</select>' +
      relanceBadge(p) + '</div>' +
      '<div class="pr-onglets" role="tablist">' + ONGLETS.map(([k, l]) => {
        const c = compteOnglet(p, k);
        return '<button type="button" role="tab" class="pr-onglet' + (P.onglet === k ? ' actif' : '') + '" data-onglet="' + k + '" aria-selected="' + (P.onglet === k) + '">' +
          esc(l) + (c ? ' <span class="pr-onglet-nb">' + c + '</span>' : '') + '</button>';
      }).join('') + '</div>' +
      '<div class="pr-onglet-corps" role="tabpanel" id="pr-onglet-corps">' + CONTENU[P.onglet](p) + '</div>' +
      '<div class="pr-pan-actions">' +
      (site ? '<a class="pr-btn" href="' + escAttr(site) + '" target="_blank" rel="noopener">' + icon('arrow-right', 14) + 'Site web</a>' : '') +
      '<button type="button" class="pr-btn pr-btn-accent" id="pr-email">' + icon('mail', 14) + 'Email</button>' + four +
      '<button type="button" class="pr-btn" id="pr-enrichir">' + icon('activity', 14) + 'Compléter par l\'IA</button>' +
      '<button type="button" class="pr-btn" id="pr-modifier">' + icon('edit', 14) + 'Modifier</button>' +
      '<button type="button" class="pr-btn pr-btn-danger" id="pr-supprimer" title="Supprimer">' + icon('trash', 14) + '</button></div>';
  }

  function brancherFiche(p, z) {
    const img = z.querySelector('.pr-fiche-tete img');
    if (img) img.onerror = () => { const b = img.parentNode; b.classList.remove('a-logo'); b.innerHTML = '<span>' + esc(initiale(p.nom)) + '</span>'; };
    brancherLogo(p);
    const n = voisins(p);
    $('pr-prec').onclick = () => { if (n.prec) PR.ouvrir(n.prec.id, true); };
    $('pr-suiv').onclick = () => { if (n.suiv) PR.ouvrir(n.suiv.id, true); };
    $('pr-fermer-fiche').onclick = () => PR.fermerFiche();
    $('pr-fav').onclick = () => basculerFavori(p.id);
    $('pr-fiche-statut').onchange = e => {
      const st = P.statuts.find(s => s.code === e.target.value);
      if (st && st.role === 'converti' && !p.fournisseur_id) { PR.rendreFiche(); PR.convertir(p); return; }
      PR.changerStatut(p.id, e.target.value);
    };
    z.querySelectorAll('[data-onglet]').forEach(b => { b.onclick = () => changerOnglet(b.dataset.onglet); });
    z.querySelectorAll('[data-ouvrir]').forEach(b => { b.onclick = () => PR.ouvrir(b.dataset.ouvrir, true); });
    $('pr-email').onclick = () => PR.ouvrirFenetre('email', p.id);
    $('pr-modifier').onclick = () => PR.ouvrirFenetre('modifier', p.id);
    $('pr-enrichir').onclick = () => PR.lancerRecherche(p.nom, p.id);
    $('pr-supprimer').onclick = () => PR.supprimer(p);
    if ($('pr-convertir')) $('pr-convertir').onclick = () => PR.convertir(p);
    if ($('pr-voir-four')) $('pr-voir-four').onclick = () => goToAoSection('fournisseurs');
    if (P.onglet === 'echanges') brancherEchanges(p);
    if ($('pr-score-un')) $('pr-score-un').onclick = async () => {
      const b = $('pr-score-un'); b.disabled = true; b.textContent = 'Calcul…';
      try { PR.remplacer(await api('/api/ao/prospects/' + p.id + '/score', { method: 'POST' })); PR.rafraichir(); showToast('Score calculé.', 'success'); }
      catch (e) { showToast(e.message, 'danger'); if ($('pr-score-un')) { b.disabled = false; b.textContent = 'Calculer'; } }
    };
  }

  // Logo : envoi manuel (jamais remplacé ensuite), recherche sur le site, retrait.
  function brancherLogo(p) {
    const maj = (r, msg) => { PR.remplacer(r); PR.rafraichir(); showToast(msg, 'success'); };
    $('pr-logo-fichier').onchange = async e => {
      const f = e.target.files[0];
      if (!f) return;
      const fd = new FormData();
      fd.append('fichier', f);
      try { maj(await api('/api/ao/prospects/' + p.id + '/logo', { method: 'POST', body: fd }), 'Logo enregistré.'); }
      catch (err) { showToast(err.message, 'danger'); }
    };
    if ($('pr-logo-site')) $('pr-logo-site').onclick = async () => {
      const b = $('pr-logo-site'); b.disabled = true; b.textContent = 'Recherche…';
      try { maj(await api('/api/ao/prospects/' + p.id + '/logo/recuperer', { method: 'POST' }), 'Logo récupéré.'); }
      catch (err) { showToast(err.message, 'danger'); if ($('pr-logo-site')) { b.disabled = false; b.textContent = 'Chercher sur le site'; } }
    };
    if ($('pr-logo-x')) $('pr-logo-x').onclick = async () => {
      if (!confirm('Retirer le logo ? L\'initiale le remplace, et il ne sera plus cherché automatiquement.')) return;
      try { maj(await api('/api/ao/prospects/' + p.id + '/logo', { method: 'DELETE' }), 'Logo retiré.'); }
      catch (err) { showToast(err.message, 'danger'); }
    };
  }

  function changerOnglet(k) {
    P.onglet = CONTENU[k] ? k : 'apercu';
    PR.rendreFiche();
  }

  async function chargerEchanges(p) {
    try {
      P.echanges[p.id] = await api('/api/ao/prospects/' + p.id + '/echanges');
    } catch (e) { P.echanges[p.id] = []; showToast(e.message, 'danger'); }
    if (P.sel === p.id && P.onglet === 'echanges') PR.rendreFiche();
  }
  function appliquerEchanges(r) {
    P.echanges[r.prospect.id] = r.echanges;
    PR.remplacer(r.prospect); PR.rafraichir();
  }
  function brancherEchanges(p) {
    if (!P.echanges[p.id]) { chargerEchanges(p); return; }
    $('pe-form').addEventListener('submit', async e => {
      e.preventDefault();
      try {
        appliquerEchanges(await api('/api/ao/prospects/' + p.id + '/echanges', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ type: $('pe-type').value, date: $('pe-date').value, contenu: $('pe-contenu').value }) }));
        showToast('Échange consigné.', 'success');
      } catch (err) { showToast(err.message, 'danger'); }
    });
    const relance = async v => {
      try {
        const r = await api('/api/ao/prospects/' + p.id + '/relance', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ relance_le: v }) });
        PR.remplacer(r); PR.rafraichir();
        showToast(v ? 'Relance enregistrée.' : 'Relance retirée.', 'success');
      } catch (err) { showToast(err.message, 'danger'); }
    };
    $('pe-relance-ok').onclick = () => relance($('pe-relance').value);
    if ($('pe-relance-x')) $('pe-relance-x').onclick = () => relance('');
    document.querySelectorAll('[data-suppr]').forEach(b => {
      b.onclick = async () => {
        if (!confirm('Supprimer cet échange du journal ?')) return;
        try { appliquerEchanges(await api('/api/ao/prospects/echanges/' + b.dataset.suppr, { method: 'DELETE' })); }
        catch (err) { showToast(err.message, 'danger'); }
      };
    });
  }

  // Flèches du clavier : fiche précédente / suivante quand le panneau est ouvert.
  document.addEventListener('keydown', e => {
    if (P.sel == null || !$('pr-fiche') || $('pr-fiche').hidden || $('pr-fen')) return;
    const t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    if (e.key === 'Escape') { PR.fermerFiche(); return; }
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    const n = voisins(parId(P.sel) || {});
    const cible = e.key === 'ArrowLeft' ? n.prec : n.suiv;
    if (cible) { e.preventDefault(); PR.ouvrir(cible.id, true); }
  });

  // Adresse : onglet de la fiche.
  (PR.etatEnPlus = PR.etatEnPlus || []).push(params => { if (P.sel != null && P.onglet !== 'apercu') params.fiche_onglet = P.onglet; return ''; });
  (PR.allerEnPlus = PR.allerEnPlus || []).push((u, complet) => {
    const o = u.get('fiche_onglet', null, Object.keys(CONTENU));
    if (o) P.onglet = o; else if (complet || u.get('prospect', null)) P.onglet = 'apercu';
  });

  Object.assign(PR, { ficheHtml, brancherFiche, svgEtoile, basculerFavori, changerOnglet, boutonFavori, relanceBadge });
})();
