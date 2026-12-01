/*
 * MySifa — MyAO › Prospects : vues autres que la carte.
 *
 * Kanban : une colonne par étape du pipeline (référentiel prospect_statuts,
 * dans son ordre), cartes glissées-déposées d'une colonne à l'autre. Déposer
 * sur l'étape « fournisseur » (rôle converti) passe par la création de
 * l'entrée du carnet, comme le bouton de la fiche.
 *
 * Tableau : colonnes triables (même tri que la page), cases à cocher pour
 * la sélection et les actions groupées.
 *
 * Chaque vue s'enregistre dans PR.vues[clé] = {libelle, icone, rendre(zone, liste)}.
 * L'adresse porte la vue (`vue=kanban`), la carte reste la vue par défaut.
 */
(function () {
  'use strict';
  const PR = window.MyAOProspects;
  if (!PR || PR.vues.kanban) return;
  const { P, esc, domaine, couleurSure, lib, initiale } = PR;

  function carteKanban(p) {
    const d = domaine(p.domaine_code);
    return '<article class="pr-kb-carte' + (String(p.id) === String(P.sel) ? ' sel' : '') + '" draggable="true" data-id="' + escAttr(p.id) + '" tabindex="0">' +
      '<div class="pr-kb-l"><span class="pr-sim-ico" style="--pr-c:' + couleurSure(d.couleur) + '">' + esc(initiale(p.nom)) + '</span>' +
      '<b class="pr-kb-nom">' + esc(p.nom) + '</b>' + PR.boutonFavori(p) + '</div>' +
      '<div class="pr-vg-lieu">' + esc([p.ville, p.code_pays || p.pays].filter(Boolean).join(' · ')) + '</div>' +
      '<div class="pr-vg-puces"><span class="pr-puce-d"><span class="pr-pt" style="background:' + couleurSure(d.couleur) + '"></span>' + esc(d.libelle) + '</span>' +
      '<span class="pr-puce-c pr-conf-' + escAttr(p.confiance) + '">' + esc(lib(P.confiances, p.confiance).replace(/^Confiance /, '')) + '</span></div>' +
      (p.relance_le ? '<div class="pr-vg-relance">' + PR.relanceBadge(p) + '</div>' : '') +
      '</article>';
  }

  function rendreKanban(zone, liste) {
    const cols = P.statuts.filter(s => s.actif || liste.some(p => p.statut === s.code));
    const orphelins = liste.filter(p => !cols.some(s => s.code === p.statut));
    zone.innerHTML = '<div class="pr-kanban">' + cols.map(s => {
      const cartes = liste.filter(p => p.statut === s.code).concat(s.role === 'initial' ? orphelins : []);
      return '<section class="pr-kb-col" data-statut="' + escAttr(s.code) + '"><header class="pr-kb-tete">' + PR.badgeStatut(s.code) +
        '<span class="pr-chip-nb">' + cartes.length + '</span></header><div class="pr-kb-cartes">' +
        (cartes.length ? cartes.map(carteKanban).join('') : '<div class="pr-kb-vide">Déposer ici</div>') + '</div></section>';
    }).join('') + '</div>';

    zone.querySelectorAll('.pr-kb-carte').forEach(c => {
      c.onclick = e => { if (PR.clicVignette(e, c.dataset.id)) return; PR.ouvrir(c.dataset.id, false); };
      c.onkeydown = e => { if (e.key === 'Enter') PR.ouvrir(c.dataset.id, false); };
      c.addEventListener('dragstart', e => {
        e.dataTransfer.setData('text/plain', c.dataset.id);
        e.dataTransfer.effectAllowed = 'move';
        c.classList.add('glisse');
      });
      c.addEventListener('dragend', () => c.classList.remove('glisse'));
    });
    zone.querySelectorAll('.pr-kb-col').forEach(col => {
      col.addEventListener('dragover', e => { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; col.classList.add('cible'); });
      col.addEventListener('dragleave', e => { if (!col.contains(e.relatedTarget)) col.classList.remove('cible'); });
      col.addEventListener('drop', e => {
        e.preventDefault(); col.classList.remove('cible');
        deplacer(e.dataTransfer.getData('text/plain'), col.dataset.statut);
      });
    });
  }

  async function deplacer(id, statut) {
    const p = PR.parId(id);
    if (!p || p.statut === statut) return;
    const st = P.statuts.find(s => s.code === statut);
    if (st && st.role === 'converti' && !p.fournisseur_id) { PR.convertir(p); return; }
    await PR.changerStatut(p.id, statut);
  }

  PR.vues.kanban = { libelle: 'Kanban', icone: 'clipboard', rendre: rendreKanban, deplacer };

  // ── Tableau triable ────────────────────────────────────────────────
  // Clic sur un en-tête : tri sur la colonne ; second clic : à rebours.
  // Le tri est celui de toute la page (adresse : tri, sens).
  const COLONNES = [
    ['nom', 'Nom', p => '<b>' + esc(p.nom) + '</b>' + (p.groupe ? '<small>' + esc(p.groupe) + '</small>' : '')],
    ['pays', 'Pays', p => esc(p.pays || '')],
    ['ville', 'Ville', p => esc(p.ville || '')],
    ['domaine', 'Domaine', p => { const d = domaine(p.domaine_code); return '<span class="pr-pt" style="background:' + couleurSure(d.couleur) + '"></span> ' + esc(d.libelle); }],
    ['confiance', 'Confiance', p => '<span class="pr-puce-c pr-conf-' + escAttr(p.confiance) + '">' + esc(lib(P.confiances, p.confiance).replace(/^Confiance /, '')) + '</span>'],
    ['etape', 'Étape', p => PR.badgeStatut(p.statut) || esc(lib(P.statuts, p.statut))],
    ['score', 'Score', p => PR.badgeScore(p)],
    ['relance', 'Relance', p => (p.relance_le ? PR.relanceBadge(p) : '')],
    ['echanges', 'Échanges', p => (p.nb_echanges ? String(p.nb_echanges) : '')],
    ['date', 'Ajouté', p => esc(PR.dateFr(p.created_at))],
  ];
  function rendreTableau(zone, liste) {
    const fleche = k => (P.tri === k ? (P.sens === 'desc' ? ' ↓' : ' ↑') : '');
    const tout = liste.length && liste.every(p => P.selection.has(p.id));
    zone.innerHTML = '<div class="pr-table-scroll pr-tableau"><table class="data-table"><thead><tr>' +
      '<th class="pr-tab-c"><input type="checkbox" id="pr-tab-tout" aria-label="Tout cocher"' + (tout ? ' checked' : '') + '></th>' +
      COLONNES.map(([k, l]) => '<th><button type="button" class="pr-tab-tri' + (P.tri === k ? ' actif' : '') + '" data-tri="' + k + '">' + esc(l) + fleche(k) + '</button></th>').join('') +
      '</tr></thead><tbody>' + (liste.length ? liste.map(p => '<tr class="pr-tab-ligne' + (String(p.id) === String(P.sel) ? ' sel' : '') +
        '" tabindex="0" data-id="' + escAttr(p.id) + '"><td class="pr-tab-c"><input type="checkbox" data-coche-l="' + escAttr(p.id) + '" aria-label="Sélectionner"' +
        (P.selection.has(p.id) ? ' checked' : '') + '></td>' + COLONNES.map(([, , f]) => '<td>' + f(p) + '</td>').join('') + '</tr>').join('')
        : '<tr><td colspan="' + (COLONNES.length + 1) + '" class="pr-vide">Aucun prospect pour ces filtres.</td></tr>') +
      '</tbody></table></div>';
    zone.querySelectorAll('[data-tri]').forEach(b => {
      b.onclick = () => {
        if (P.tri === b.dataset.tri) P.sens = P.sens === 'desc' ? 'asc' : 'desc';
        else { P.tri = b.dataset.tri; P.sens = 'asc'; }
        PR.rendreFacettes(); PR.rendreResultats();
      };
    });
    zone.querySelectorAll('.pr-tab-ligne').forEach(tr => {
      tr.onclick = e => { if (e.target.closest('input')) return; PR.ouvrir(tr.dataset.id, false); };
      tr.onkeydown = e => { if (e.key === 'Enter') PR.ouvrir(tr.dataset.id, false); };
      tr.onmouseenter = () => { if (P.carte) P.carte.survol(tr.dataset.id); };
    });
    zone.querySelectorAll('[data-coche-l]').forEach(c => { c.onchange = () => { PR.cocher(c.dataset.cocheL); PR.rendreResultats(); }; });
    const t = zone.querySelector('#pr-tab-tout');
    if (t) t.onchange = () => { liste.forEach(p => (t.checked ? P.selection.add(p.id) : P.selection.delete(p.id))); PR.rendreResultats(); };
  }
  PR.vues.tableau = { libelle: 'Tableau', icone: 'grid', rendre: rendreTableau };
})();
