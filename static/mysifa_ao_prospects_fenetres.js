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
  const FENETRES = { brouillon: 'brouillon', email: 'email', modifier: 'modifier_prospect', nouveau: 'nouveau_prospect', domaines: 'domaines', statuts: 'etapes', importer: 'importer', comparer: 'comparer', emails: 'emails' };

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
    if (type === 'statuts') return fenStatuts();
    if (type === 'importer') return fenImport();
    if (type === 'comparer') return fenComparer(id);
    if (type === 'emails') return fenEmails(id);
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
    const titre = (b.type === 'import' ? 'Import · ' : b.type === 'complement' ? 'Complément IA · ' : b.type === 'decouverte' ? 'Nouvelles sociétés · ' : 'Recherche IA · ') + b.requete;
    if (b.statut === 'en_cours' || b.statut === 'en_attente') {
      const quoi = b.type === 'import' ? 'Claude lit le document puis vérifie la société sur le web.'
        : b.statut === 'en_attente' ? 'Fiche en file d\'attente du complément en masse.' : 'Claude cherche la société sur le web et lit son site.';
      if (!$('pr-attente')) cadre(titre, '<div class="pr-attente" id="pr-attente"><span class="pr-roue"></span><div><strong>' +
        (b.statut === 'en_attente' ? 'En attente' : 'Lecture en cours') + '</strong>' +
        '<div class="pr-muted">' + esc(quoi) + ' Compter une à deux minutes. La fenêtre peut être fermée : le travail continue et reste dans la barre IA.</div></div></div>');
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
    if (b.type === 'decouverte') return fenDecouverte(b);
    const cible = b.prospect_id ? parId(b.prospect_id) : null;
    const NOMS = { catalogue: 'catalogue', contacts: 'contacts', certifications: 'certifications', sources: 'sources', salons: 'salons',
      entites_liees: 'entités liées', activite: 'activité', adresse: 'adresse', site_web: 'site web', coordonnees: 'position', confiance: 'confiance',
      groupe: 'groupe', pertinence_sifa: 'pertinence', ville: 'ville', pays: 'pays', code_pays: 'code pays', incertitudes: 'incertitudes', domaine_code: 'domaine' };
    const entete =
      '<div class="pr-info">' + (b.type === 'import' ? 'Fiche lue dans « ' + esc(b.fichier_nom || 'le document') + ' » puis vérifiée sur le web' : 'Fiche proposée par l\'IA') +
      ' : vérifier chaque champ avant d\'enregistrer. ' +
      (cible ? 'Elle complète la fiche « ' + esc(cible.nom) + ' » : rien de ce qui était saisi n\'est remplacé.' : '') + '</div>' +
      (cible && b.champs ? '<div class="pr-champs">' + (b.champs.length ? 'Complété : ' + b.champs.map(c => '<span class="pr-puce">' + esc(NOMS[c] || c) + '</span>').join('')
        : 'L\'IA n\'a rien trouvé de plus que la fiche actuelle.') + '</div>' : '') +
      blocDoublons(b.doublons || []);
    fenFormulaire(titre, b.fiche, { pid: b.prospect_id, brouillon: b.id, entete });
    brancherDoublons(b.id);
  }

  // Doublons et homonymes : fusionner dans une fiche existante, ou créer.
  function blocDoublons(l) {
    if (!l.length) return '';
    return '<div class="pr-doublons"><div class="pr-doublons-t">' + icon('alert-triangle', 14) +
      '<span>Fiches déjà en base qui ressemblent à celle-ci. Fusionner complète la fiche existante ; « Enregistrer » crée une nouvelle fiche.</span></div>' +
      l.map(c => '<div class="pr-doublon"><div><b>' + esc(c.nom) + '</b><small>' + esc([c.ville, c.pays].filter(Boolean).join(' · ')) + ' — ' +
        esc(c.raisons.join(', ')) + (c.homonyme ? ' · autre lieu : homonyme probable' : '') + '</small></div>' +
        '<button type="button" class="pr-btn" data-fusion="' + escAttr(c.id) + '">Fusionner dans cette fiche</button></div>').join('') + '</div>';
  }
  function brancherDoublons(brouillonId) {
    document.querySelectorAll('[data-fusion]').forEach(bt => {
      bt.onclick = async () => {
        const cible = parId(bt.dataset.fusion);
        if (!confirm('Compléter « ' + (cible ? cible.nom : 'la fiche') + ' » avec cette fiche ? Les champs déjà saisis ne changent pas.')) return;
        try {
          const r = await api('/api/ao/prospects/' + bt.dataset.fusion + '/fusionner', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ fiche: lireFormulaire(), brouillon_id: brouillonId || null }) });
          PR.remplacer(r.prospect);
          if (brouillonId) P.brouillons = P.brouillons.filter(x => String(x.id) !== String(brouillonId));
          showToast(r.champs.length ? 'Fiche fusionnée.' : 'Rien de nouveau : fiche inchangée.', 'success');
          apresBrouillon(brouillonId, r.prospect.id);
        } catch (e) { showToast(e.message, 'danger'); }
      };
    });
  }
  // Après un brouillon traité : le suivant s'il en reste (validation en série).
  function apresBrouillon(brouillonId, pid) {
    const suivant = brouillonId ? PR.brouillonSuivant(brouillonId) : null;
    fermerFenetre();
    if (pid != null) P.sel = pid;
    PR.rendreTout();
    const p = parId(pid);
    if (p && P.carte && p.lat != null) P.carte.centrer(p.lat, p.lon, 4);
    if (suivant) ouvrirFenetre('brouillon', suivant.id);
  }
  async function abandonner(id, silencieux) {
    try { await api('/api/ao/prospects/brouillons/' + id + '/abandonner', { method: 'POST' }); } catch (e) { /* déjà retiré */ }
    P.brouillons = P.brouillons.filter(x => String(x.id) !== String(id));
    PR.rendreBrouillons();
    if (!silencieux) { showToast('Brouillon retiré.', 'info'); apresBrouillon(id, null); }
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
    cadre(titre, (o.entete || '') + '<div id="pf-doublons"></div>' +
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
    // Création à la main : doublons et homonymes d'abord, une seule fois.
    if (!o.pid && !o.brouillon && !o.doublonsVus) {
      try {
        const l = await api('/api/ao/prospects/doublons', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ fiche: corps }) });
        o.doublonsVus = true;
        if (l.length) {
          const z = $('pf-doublons');
          if (z) { z.innerHTML = blocDoublons(l); brancherDoublons(null); z.scrollIntoView({ block: 'nearest' }); }
          if (btn) { btn.disabled = false; btn.textContent = 'Créer quand même'; }
          return;
        }
      } catch (e) { /* contrôle indisponible : on crée */ }
    }
    try {
      const p = await api('/api/ao/prospects' + (o.pid ? '/' + o.pid : ''), {
        method: o.pid ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corps) });
      PR.remplacer(p);
      if (o.brouillon) { P.brouillons = P.brouillons.filter(x => String(x.id) !== String(o.brouillon)); }
      showToast('Prospect enregistré.', 'success');
      apresBrouillon(o.brouillon, p.id);
    } catch (e) { showToast(e.message, 'danger'); if (btn) btn.disabled = false; }
  }

  // Email de premier contact : rédigé par MySifa, envoyé depuis la messagerie de l'utilisateur.
  function fenEmail(id) {
    const p = parId(id);
    if (!p) { P.fen = null; showToast('Prospect introuvable.', 'danger'); return; }
    cadre('Email de contact · ' + p.nom,
      '<div class="pr-info">MySifa rédige le modèle ; l\'envoi part de votre messagerie (Outlook), rien n\'est envoyé d\'ici.</div>' +
      '<div class="form-row">' + choix('pe-objectif', 'Objectif', P.objectifsEmail, 'presentation') + choix('pe-langue', 'Langue', P.langues, p.langue || 'en') + '</div>' +
      '<div class="form-row">' +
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
        body: JSON.stringify({ langue: $('pe-langue').value, consigne: $('pe-consigne').value, objectif: $('pe-objectif').value }) });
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
      // L'envoi part de la messagerie de l'utilisateur ; MySifa consigne l'email au journal.
      $('pe-mailto').addEventListener('click', async () => {
        try {
          const r = await api('/api/ao/prospects/' + p.id + '/email/envoye', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ objet: $('pe-objet').value, objectif: $('pe-objectif').value }) });
          PR.remplacer(r); delete P.echanges[p.id]; PR.rafraichir();
          showToast('Email consigné au journal.', 'success');
        } catch (e) { showToast(e.message, 'danger'); }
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



  // Étapes du pipeline : référentiel éditable. Une étape à rôle (début,
  // contacté, fournisseur, écarté) est lue par l'application : elle se
  // renomme et se réordonne, mais ne se désactive ni ne se supprime.
  const ROLES = { initial: 'Étape de départ', contacte: 'Posée au premier email', converti: 'Posée par « Passer en fournisseur »', ecarte: 'Prospect écarté' };
  function fenStatuts() {
    const ligne = s => '<tr data-id="' + escAttr(s.id) + '"><td><input class="ps-libelle" value="' + escAttr(s.libelle) + '" maxlength="60" aria-label="Libellé"></td>' +
      '<td><input class="ps-ordre" type="number" value="' + escAttr(s.ordre) + '" aria-label="Ordre"></td>' +
      '<td><input type="checkbox" class="ps-actif"' + (s.actif ? ' checked' : '') + (s.role ? ' disabled' : '') + ' aria-label="Active"></td>' +
      '<td class="ps-role">' + esc(ROLES[s.role] || '') + '</td>' +
      '<td class="pd-act"><button type="button" class="pr-btn ps-ok">Enregistrer</button>' +
      (s.role ? '' : '<button type="button" class="btn-icon ps-suppr" title="Supprimer">' + icon('trash', 14) + '</button>') + '</td></tr>';
    cadre('Étapes du pipeline',
      '<div class="pr-info">Les colonnes du kanban, dans l\'ordre. Une étape portée par des prospects ne se supprime pas : la désactiver.</div>' +
      '<div class="pr-table-scroll"><table class="data-table pr-table-dom"><thead><tr><th>Libellé</th><th>Ordre</th><th>Active</th><th>Rôle</th><th></th></tr></thead><tbody>' +
      P.statuts.map(ligne).join('') + '</tbody></table></div>' +
      '<div class="pr-lab">Ajouter une étape</div><div class="pd-ajout"><input id="ps-n-libelle" maxlength="60" placeholder="Libellé, ex. Audit fournisseur">' +
      '<button type="button" class="btn btn-accent btn-sm" id="ps-n-ok">Ajouter</button></div>', true);
    const appliquer = l => { P.statuts = l; PR.rafraichir(); fenStatuts(); };
    $('pr-fen-corps').querySelectorAll('tr[data-id]').forEach(tr => {
      const id = tr.dataset.id;
      tr.querySelector('.ps-ok').onclick = async () => {
        try {
          appliquer(await api('/api/ao/prospects/statuts/' + id, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
            libelle: tr.querySelector('.ps-libelle').value, ordre: tr.querySelector('.ps-ordre').value, actif: tr.querySelector('.ps-actif').checked }) }));
          showToast('Étape enregistrée.', 'success');
        } catch (e) { showToast(e.message, 'danger'); }
      };
      const x = tr.querySelector('.ps-suppr');
      if (x) x.onclick = async () => {
        if (!confirm('Supprimer cette étape ?')) return;
        try { appliquer(await api('/api/ao/prospects/statuts/' + id, { method: 'DELETE' })); showToast('Étape supprimée.', 'success'); }
        catch (e) { showToast(e.message, 'danger'); }
      };
    });
    $('ps-n-ok').onclick = async () => {
      try {
        appliquer(await api('/api/ao/prospects/statuts', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ libelle: $('ps-n-libelle').value, ordre: (P.statuts.length + 1) * 10 }) }));
        showToast('Étape ajoutée.', 'success');
      } catch (e) { showToast(e.message, 'danger'); }
    };
  }

  // Import d'une plaquette, d'une carte de visite ou d'un catalogue : chaque
  // fichier devient un brouillon lu par Claude, validé comme une recherche.
  function fenImport() {
    cadre('Importer une plaquette',
      '<div class="pr-info">Photo ou PDF d\'une plaquette, d\'une carte de visite ou d\'un catalogue (15 Mo au plus par fichier). ' +
      'Claude en tire une fiche brouillon, à vérifier avant l\'enregistrement.</div>' +
      '<label class="pr-depot" id="pi-depot" for="pi-fichiers">' + icon('download', 22) + '<strong>Déposer les fichiers ici</strong>' +
      '<span>ou cliquer pour choisir — sur téléphone, l\'appareil photo est proposé</span>' +
      '<input type="file" id="pi-fichiers" accept="image/jpeg,image/png,image/webp,application/pdf" multiple hidden></label>' +
      '<div id="pi-liste" class="pi-liste"></div>');
    const envoyer = async fichiers => {
      const l = [...fichiers].slice(0, 20);
      if (!l.length) return;
      const zone = $('pi-liste');
      const ids = [];
      for (const f of l) {
        const ligne = document.createElement('div');
        ligne.className = 'pi-ligne';
        ligne.textContent = f.name + ' · envoi…';
        zone.appendChild(ligne);
        const fd = new FormData();
        fd.append('fichier', f);
        try {
          const r = await api('/api/ao/prospects/import', { method: 'POST', body: fd });
          ids.push(r.id);
          P.brouillons.unshift({ id: r.id, requete: f.name.replace(/\.[a-z0-9]{2,4}$/i, ''), statut: 'en_cours', type: 'import' });
          ligne.textContent = f.name + ' · lecture lancée';
        } catch (e) { ligne.textContent = f.name + ' · ' + e.message; ligne.classList.add('ko'); }
      }
      PR.rendreBrouillons();
      if (ids.length) { showToast(ids.length + ' document(s) en lecture.', 'success'); ouvrirFenetre('brouillon', ids[0]); }
    };
    const d = $('pi-depot');
    $('pi-fichiers').onchange = e => envoyer(e.target.files);
    d.addEventListener('dragover', e => { e.preventDefault(); d.classList.add('survol'); });
    d.addEventListener('dragleave', () => d.classList.remove('survol'));
    d.addEventListener('drop', e => { e.preventDefault(); d.classList.remove('survol'); envoyer(e.dataTransfer.files); });
  }

  // Découverte : sociétés trouvées sur le web pour une demande sans résultat.
  function fenDecouverte(b) {
    const l = (b.fiche && b.fiche.societes) || [];
    cadre('Nouvelles sociétés · ' + b.requete,
      '<div class="pr-info">Sociétés trouvées sur le web. « Ajouter » lance la recherche habituelle : la fiche arrive en brouillon à valider.</div>' +
      (l.length ? '<div class="pr-decouvertes">' + l.map((x, i) => '<div class="pr-decouverte"><div><b>' + esc(x.nom) + '</b><small>' +
        esc([x.ville, x.pays].filter(Boolean).join(' · ')) + (urlSure(x.site_web) ? ' · <a href="' + escAttr(x.site_web) + '" target="_blank" rel="noopener">' +
        esc(x.site_web.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '')) + '</a>' : '') + '</small><span>' + esc(x.resume) + '</span></div>' +
        (x.deja ? '<button type="button" class="pr-btn" data-voir="' + escAttr(x.deja) + '">Déjà en base</button>'
          : '<button type="button" class="pr-btn pr-btn-accent" data-ajout="' + i + '">Ajouter</button>') + '</div>').join('') + '</div>'
        : '<div class="pr-onglet-vide">Aucune société trouvée. Reformuler la demande.</div>') +
      '<div class="modal-actions"><button type="button" class="pr-btn" id="pd-retirer">Retirer cette liste</button></div>', true);
    $('pr-fen-corps').querySelectorAll('[data-ajout]').forEach(bt => {
      bt.onclick = async () => {
        const x = l[Number(bt.dataset.ajout)];
        bt.disabled = true; bt.textContent = 'Recherche lancée';
        try {
          const r = await api('/api/ao/prospects/recherche', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ requete: x.nom, indice: [x.ville, x.pays, x.site_web].filter(Boolean).join(', ') }) });
          P.brouillons.unshift({ id: r.id, requete: x.nom, statut: 'en_cours', type: 'recherche' });
          PR.rendreBrouillons();
        } catch (e) { bt.disabled = false; bt.textContent = 'Ajouter'; showToast(e.message, 'danger'); }
      };
    });
    $('pr-fen-corps').querySelectorAll('[data-voir]').forEach(bt => { bt.onclick = () => { fermerFenetre(); PR.ouvrir(bt.dataset.voir, true); }; });
    $('pd-retirer').onclick = () => abandonner(b.id);
  }

  // Comparateur : 2 ou 3 prospects côte à côte, et synthèse IA sur une question.
  function fenComparer(id) {
    const ps = String(id).split('_').map(x => parId(x)).filter(Boolean).slice(0, 3);
    if (ps.length < 2) { P.fen = null; showToast('Choisir 2 ou 3 prospects.', 'danger'); return; }
    const c = p => p.contacts || {};
    const lignes = [
      ['Domaine', p => esc(domaine(p.domaine_code).libelle)],
      ['Lieu', p => esc([p.ville, p.pays].filter(Boolean).join(' · '))],
      ['Score', p => (p.score != null ? PR.badgeScore(p) + ' <small>' + esc(p.score_justification || '') + '</small>' : '<span class="pr-muted">non calculé</span>')],
      ['Confiance', p => esc(lib(P.confiances, p.confiance))],
      ['Étape', p => PR.badgeStatut(p.statut) || esc(lib(P.statuts, p.statut))],
      ['Activité', p => esc(p.activite || '')],
      ['Catalogue', p => (p.catalogue || []).map(x => '<span class="pr-puce">' + esc(x) + '</span>').join('') || '<span class="pr-muted">inconnu</span>'],
      ['Certifications', p => (p.certifications || []).map(x => '<span class="pr-puce">' + esc(x) + '</span>').join('') || '<span class="pr-muted">aucune connue</span>'],
      ['Contacts', p => { const n = (c(p).emails || []).length + (c(p).telephones || []).length + (c(p).personnes || []).length; return n ? n + ' connu' + (n > 1 ? 's' : '') : '<span class="pr-muted">aucun</span>'; }],
      ['Échanges', p => (p.nb_echanges ? p.nb_echanges + (p.dernier_echange ? ' · dernier le ' + esc(dateFr(p.dernier_echange)) : '') : '<span class="pr-muted">aucun</span>')],
      ['Incertitudes', p => esc(p.incertitudes || '')],
    ];
    cadre('Comparer ' + ps.length + ' prospects',
      '<div class="pr-table-scroll"><table class="pr-comparer"><thead><tr><th></th>' + ps.map(p => '<th><button type="button" class="pr-lien" data-voir="' + escAttr(p.id) + '">' + esc(p.nom) + '</button></th>').join('') +
      '</tr></thead><tbody>' + lignes.map(([l, f]) => '<tr><th>' + esc(l) + '</th>' + ps.map(p => '<td>' + f(p) + '</td>').join('') + '</tr>').join('') + '</tbody></table></div>' +
      '<div class="pr-lab">Question à l\'IA</div><div class="pd-ajout"><input id="pc-question" maxlength="400" placeholder="Lequel pour du papier thermique, et pourquoi ?">' +
      '<button type="button" class="btn btn-accent btn-sm" id="pc-ok">Synthèse IA</button></div><div id="pc-synthese"></div>', true);
    $('pr-fen-corps').querySelectorAll('[data-voir]').forEach(bt => { bt.onclick = () => { fermerFenetre(); PR.ouvrir(bt.dataset.voir, true); }; });
    $('pc-ok').onclick = async () => {
      const b = $('pc-ok'); b.disabled = true; b.textContent = 'Analyse…';
      $('pc-synthese').innerHTML = '<div class="pr-attente"><span class="pr-roue"></span><div class="pr-muted">Claude compare les fiches aux achats de l\'entreprise…</div></div>';
      try {
        const r = await api('/api/ao/prospects/comparer', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ids: ps.map(p => p.id), question: $('pc-question').value }) });
        const z = $('pc-synthese');
        if (z) { z.innerHTML = '<div class="pr-synthese"></div>'; z.firstChild.textContent = r.synthese; }
      } catch (e) { if ($('pc-synthese')) $('pc-synthese').innerHTML = ''; showToast(e.message, 'danger'); }
      finally { if ($('pc-ok')) { b.disabled = false; b.textContent = 'Synthèse IA'; } }
    };
  }

  // ── Actions groupées sur la sélection ──────────────────────────────
  // Changer l'étape : étape interne d'un geste, hors adresse.
  function fenEtapeGroupe(ids) {
    P.fen = { type: 'etape_groupe', id: '' };
    const etapes = P.statuts.filter(x => x.actif && x.role !== 'converti');
    cadre('Changer l\'étape de ' + ids.length + ' prospect' + (ids.length > 1 ? 's' : ''),
      choix('pg-etape', 'Nouvelle étape', etapes, etapes[0] && etapes[0].code) +
      '<div class="pr-muted">« Fournisseur » se pose fiche par fiche : il crée l\'entrée du carnet.</div>' +
      '<div class="modal-actions"><button type="button" class="pr-btn" id="pg-annuler">Annuler</button>' +
      '<button type="button" class="btn btn-accent btn-sm" id="pg-ok">Appliquer</button></div>');
    $('pg-annuler').onclick = () => fermerFenetre();
    $('pg-ok').onclick = async () => {
      try {
        const l = await api('/api/ao/prospects/groupe/statut', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ids, statut: $('pg-etape').value }) });
        l.forEach(PR.remplacer);
        fermerFenetre(); PR.rafraichir();
        showToast(l.length + ' prospect' + (l.length > 1 ? 's' : '') + ' mis à jour.', 'success');
      } catch (e) { showToast(e.message, 'danger'); }
    };
  }
  async function completerGroupe(ids) {
    if (!confirm('Compléter ' + ids.length + ' fiche(s) par l\'IA ? Chaque résultat arrivera en brouillon à valider.')) return;
    try {
      P.lot = await api('/api/ao/prospects/enrichir', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ids }) });
      PR.rechargerBrouillons();
      showToast('Complément lancé.', 'success');
    } catch (e) { showToast(e.message, 'danger'); }
  }
  // Emails : un email par prospect, dans sa langue ; chacun s'ouvre dans la
  // messagerie de l'utilisateur et se consigne au journal.
  function fenEmails(id) {
    const ps = String(id).split('_').map(x => parId(x)).filter(Boolean).slice(0, 20);
    if (!ps.length) { P.fen = null; return; }
    cadre(ps.length + ' email' + (ps.length > 1 ? 's' : '') + ' de contact',
      '<div class="pr-info">Un email par prospect, dans sa langue. Chacun s\'ouvre dans votre messagerie : rien n\'est envoyé d\'ici.</div>' +
      '<div class="form-row">' + choix('pm-objectif', 'Objectif', P.objectifsEmail, 'presentation') +
      '<div class="field"><label for="pm-consigne">Précision (facultatif)</label><input id="pm-consigne" maxlength="400" placeholder="ex. rencontré au salon de Bruxelles"></div></div>' +
      '<div class="modal-actions pr-actions-g"><button type="button" class="btn btn-accent btn-sm" id="pm-rediger">Rédiger les emails</button></div>' +
      '<div class="pm-liste">' + ps.map(p => '<div class="pm-ligne" data-pm="' + escAttr(p.id) + '"><div class="pm-tete"><b>' + esc(p.nom) + '</b><small>' +
        esc(lib(P.langues, p.langue)) + ' · ' + esc((p.contacts.emails || [])[0] || 'pas d\'email connu') + '</small></div><div class="pm-corps"></div></div>').join('') + '</div>', true);
    $('pm-rediger').onclick = async () => {
      const b = $('pm-rediger'); b.disabled = true;
      for (const p of ps) {
        const z = document.querySelector('[data-pm="' + p.id + '"] .pm-corps');
        if (!z) return;
        z.textContent = 'Rédaction…';
        try {
          const m = await api('/api/ao/prospects/' + p.id + '/email', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ langue: p.langue, objectif: $('pm-objectif').value, consigne: $('pm-consigne').value }) });
          const a = (m.a || [])[0] || '';
          z.innerHTML = '<details><summary>' + esc(m.objet) + '</summary><div class="pm-texte"></div></details>' +
            '<a class="pr-btn pr-btn-accent" href="mailto:' + escAttr(a) + '?subject=' + encodeURIComponent(m.objet) + '&body=' + encodeURIComponent(m.corps) + '">' +
            icon('mail', 14) + 'Ouvrir</a>';
          z.querySelector('.pm-texte').textContent = m.corps;
          z.querySelector('a').addEventListener('click', async () => {
            try {
              PR.remplacer(await api('/api/ao/prospects/' + p.id + '/email/envoye', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ objet: m.objet, objectif: $('pm-objectif') ? $('pm-objectif').value : '' }) }));
              delete P.echanges[p.id]; PR.rafraichir();
              z.closest('.pm-ligne').classList.add('envoye');
            } catch (e) { showToast(e.message, 'danger'); }
          });
        } catch (e) { z.textContent = e.message; }
      }
      if ($('pm-rediger')) { b.disabled = false; b.textContent = 'Rédiger à nouveau'; }
    };
  }
  PR.actionsGroupees = [
    { cle: 'etape', libelle: 'Changer l\'étape', faire: fenEtapeGroupe },
    { cle: 'completer', libelle: 'Compléter par l\'IA', faire: completerGroupe },
    { cle: 'emails', libelle: 'Emails', faire: ids => ouvrirFenetre('emails', ids.slice(0, 20).join('_')) },
  ];

  // ── Adresse des fenêtres ───────────────────────────────────────────
  function etatFenetre(params) {
    // Fenêtre fermée par un autre chemin (closeModal de la page) : oubliée.
    if (P.fen && !fenetreVivante() && !P.ouvrant) P.fen = null;
    if (!P.fen || !FENETRES[P.fen.type]) return '';
    const cle = FENETRES[P.fen.type];
    params[cle] = P.fen.id;
    return '/' + cle;
  }
  async function allerFenetre(u) {
    let voulue = null;
    Object.keys(FENETRES).forEach(t => { const v = u.get(FENETRES[t], null); if (v && v.length <= 400 && /^[0-9a-z_]+$/i.test(v)) voulue = { type: t, id: v }; });
    const cour = fenetreVivante() ? P.fen : null;
    if (cour && (!voulue || cour.type !== voulue.type || cour.id !== voulue.id)) fermerFenetre();
    if (voulue && !(fenetreVivante() && P.fen.type === voulue.type && P.fen.id === voulue.id)) await ouvrirFenetre(voulue.type, voulue.id);
  }

  Object.assign(PR, {
    supprimer, convertir, lancerRecherche, ouvrirFenetre, fermerFenetre, cadre, champ, zone, choix,
    etatFenetre, allerFenetre, fenetres: FENETRES,
    fermerFenetreSiOuverte: () => { if (fenetreVivante()) fermerFenetre(); },
  });
})();
