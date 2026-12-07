/* Changement de laize en cours de dossier — formulaire du poste MyProd.
 *
 * Ouvert sur une saisie déjà partie (l'heure du clic est la bonne) dont le
 * code porte operation_codes.formulaire = « changement_laize ». Le conducteur
 * relève le compteur machine et, pour chaque matière en bobine qu'il change,
 * choisit la laize montée parmi les laizes de la matière. Rien ne sort du
 * stock ici : le déstockage de clôture répartit la matière entre ses laizes.
 *
 * API : MySifaChangementLaize.ouvrir({saisieId, titre, sousTitre, api, toast, apres})
 *   api(path, opts)  → la fonction apiFetch de la page (lève une erreur lisible)
 *   toast(msg, type) → showToast de la page
 *   apres()          → rappel après enregistrement ou annulation
 */
(function () {
  'use strict';

  function el(tag, attrs, ...enfants) {
    const n = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (v == null || v === false) return;
      if (k === 'className') n.className = v;
      else if (k === 'style') Object.assign(n.style, v);
      else if (k.startsWith('on')) n.addEventListener(k.slice(2).toLowerCase(), v);
      else n.setAttribute(k, v === true ? '' : v);
    });
    enfants.flat().forEach(c => {
      if (c == null || c === false) return;
      n.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
    });
    return n;
  }

  const fr = v => Math.round(Number(v)).toLocaleString('fr-FR');
  const mm = v => (v == null ? '?' : (Number(v).toLocaleString('fr-FR') + ' mm'));
  const nombre = raw => {
    const s = String(raw == null ? '' : raw).replace(/\s/g, '').replace(',', '.');
    return s === '' ? NaN : Number(s);
  };

  async function ouvrir(opts) {
    const o = opts || {};
    const api = o.api;
    const toast = o.toast || function () {};
    let ctx;
    try {
      ctx = await api('/api/fabrication/saisie/' + o.saisieId + '/changement-laize');
    } catch (e) {
      toast('Erreur : ' + e.message, 'danger');
      return;
    }
    if (!ctx) return;

    const etat = {
      compteur: ctx.metrage_compteur != null ? String(ctx.metrage_compteur) : '',
      choix: {},   // matiere_id → laize_id (cochée si présente)
      busy: false,
    };
    (ctx.matieres || []).forEach(m => {
      if (m.laize_choisie_id != null) etat.choix[m.matiere_id] = m.laize_choisie_id;
    });
    // Une seule matière : elle est forcément concernée, on la coche d'office.
    if ((ctx.matieres || []).length === 1 && !Object.keys(etat.choix).length) {
      etat.choix[ctx.matieres[0].matiere_id] = null;
    }

    const overlay = el('div', {className: 'fab-modal-overlay'});
    const boite = el('div', {className: 'fab-modal', style: {maxWidth: '520px'}});
    overlay.appendChild(boite);

    function fermer() {
      overlay.remove();
      document.removeEventListener('keydown', surTouche);
    }
    function surTouche(e) { if (e.key === 'Escape' && !etat.busy) annuler(); }

    async function annuler() {
      if (ctx.deja_complete) { fermer(); if (o.apres) o.apres(); return; }
      etat.busy = true; dessiner();
      try {
        await api('/api/fabrication/saisie/' + o.saisieId + '/changement-laize', {method: 'DELETE'});
        toast('Saisie annulée.');
      } catch (e) {
        toast('Erreur : ' + e.message, 'danger');
      }
      fermer();
      if (o.apres) o.apres();
    }

    async function enregistrer() {
      const m = nombre(etat.compteur);
      if (isNaN(m) || m < 0) { toast('Relevez le compteur machine au moment du changement.', 'danger'); return; }
      if (ctx.dernier_metrage != null && m < ctx.dernier_metrage) {
        toast('Compteur invalide : le dernier relevé était à ' + fr(ctx.dernier_metrage) + ' m.', 'danger');
        return;
      }
      if (ctx.plafond && m > ctx.plafond.plafond) {
        toast('Compteur invraisemblable : +' + fr(m - ctx.plafond.precedent)
          + ' m depuis le relevé précédent. Vérifiez le nombre de chiffres.', 'danger');
        return;
      }
      const ids = Object.keys(etat.choix);
      if (!ids.length) { toast('Cochez au moins une matière.', 'danger'); return; }
      const lignes = [];
      for (const id of ids) {
        const lid = etat.choix[id];
        const mat = (ctx.matieres || []).find(x => String(x.matiere_id) === String(id));
        if (lid == null) { toast('Choisissez la nouvelle laize de ' + ((mat && mat.reference) || 'la matière') + '.', 'danger'); return; }
        lignes.push({matiere_id: Number(id), laize_id: Number(lid)});
      }
      etat.busy = true; dessiner();
      try {
        await api('/api/fabrication/saisie/' + o.saisieId + '/changement-laize', {
          method: 'PUT', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({metrage_compteur: m, matieres: lignes}),
        });
        toast('Changement de laize enregistré.');
      } catch (e) {
        toast('Erreur : ' + e.message, 'danger');
        etat.busy = false; dessiner();
        return;
      }
      fermer();
      if (o.apres) o.apres();
    }

    function ligneMatiere(mat) {
      const coche = Object.prototype.hasOwnProperty.call(etat.choix, mat.matiere_id);
      const actuelle = (mat.laizes || []).find(l => l.laize_id === mat.laize_actuelle_id);
      const caseM = el('input', {type: 'checkbox', style: {width: 'auto', margin: '0'}});
      caseM.checked = coche;
      caseM.addEventListener('change', () => {
        if (caseM.checked) etat.choix[mat.matiere_id] = null;
        else delete etat.choix[mat.matiere_id];
        dessiner();
      });
      const titre = el('label', {style: {display: 'flex', gap: '10px', alignItems: 'flex-start',
        cursor: 'pointer', textTransform: 'none', letterSpacing: '0', fontSize: '13px', color: 'var(--text)'}},
        caseM,
        el('span', null,
          el('strong', null, mat.reference || ('Matière ' + mat.matiere_id)),
          mat.designation ? el('span', {style: {color: 'var(--muted)', fontWeight: '400'}}, ' · ' + mat.designation) : null,
          el('div', {style: {fontSize: '11px', color: 'var(--muted)', marginTop: '2px'}},
            'En place : ' + (actuelle ? mm(actuelle.valeur_mm) : 'laize du dossier inconnue'))));

      let choixLaize = null;
      if (coche) {
        const autres = (mat.laizes || []).filter(l => l.laize_id !== mat.laize_actuelle_id);
        choixLaize = el('div', {style: {display: 'flex', flexWrap: 'wrap', gap: '6px', margin: '8px 0 0 28px'}},
          autres.length ? autres.map(l => {
            const actif = etat.choix[mat.matiere_id] === l.laize_id;
            const b = el('button', {type: 'button', className: 'fab-btn fab-btn-sm',
              style: actif
                ? {background: 'var(--accent-bg)', border: '1px solid var(--accent)', color: 'var(--accent)'}
                // La ligne cochée est en var(--bg) : le bouton prend la card.
                : {background: 'var(--card)', border: '1px solid var(--border)', color: 'var(--text)'},
              onClick: () => { etat.choix[mat.matiere_id] = l.laize_id; dessiner(); }},
              mm(l.valeur_mm),
              el('span', {style: {fontSize: '10px', color: actif ? 'var(--accent)' : 'var(--muted)', marginLeft: '6px'}},
                'stock ' + (Number(l.stock || 0).toLocaleString('fr-FR', {maximumFractionDigits: 1}))));
            return b;
          }) : el('span', {style: {fontSize: '12px', color: 'var(--warn)'}},
            'Aucune autre laize pour cette matière — à créer dans MyStock.'));
      }
      return el('div', {style: {padding: '10px 12px', border: '1px solid var(--border)', borderRadius: '10px',
        marginBottom: '8px', background: coche ? 'var(--bg)' : 'transparent'}}, titre, choixLaize);
    }

    function dessiner() {
      const champ = el('input', {type: 'text', inputmode: 'numeric', placeholder: 'Ex : 14200',
        style: {textAlign: 'right', fontSize: '18px'}});
      champ.value = etat.compteur;
      champ.addEventListener('input', e => { etat.compteur = e.target.value; });

      const mats = ctx.matieres || [];
      boite.replaceChildren(
        el('div', {className: 'fab-modal-title'}, o.titre || 'Changement de laize'),
        el('div', {className: 'fab-modal-sub'},
          (o.sousTitre ? o.sousTitre + ' · ' : '') + 'Dossier ' + (ctx.no_dossier || '')
          + '. Le stock est réparti entre les laizes à la clôture du dossier.'),
        el('div', {className: 'fab-field'},
          el('label', null, 'Compteur machine au changement, en mètres'),
          ctx.dernier_metrage != null
            ? el('div', {className: 'fab-field-hint'}, 'Dernier relevé : ' + fr(ctx.dernier_metrage) + ' m')
            : null,
          champ),
        el('div', {className: 'fab-field'},
          el('label', null, 'Matières changées'),
          mats.length
            ? mats.map(ligneMatiere)
            : el('div', {className: 'fab-field-hint', style: {color: 'var(--warn)', margin: '0'}},
                'Aucune matière en bobine identifiée sur la fiche du dossier : le changement ne peut pas être réparti. Annulez et signalez-le au bureau.')),
        el('div', {className: 'fab-modal-btns'},
          el('button', {type: 'button', className: 'fab-btn fab-btn-muted fab-btn-sm',
            style: {background: 'var(--bg)'}, disabled: etat.busy, onClick: annuler},
            ctx.deja_complete ? 'Fermer' : 'Annuler la saisie'),
          el('button', {type: 'button', className: 'fab-btn fab-btn-primary',
            disabled: etat.busy || !mats.length, onClick: enregistrer}, 'Enregistrer'))
      );
      if (!etat._focus) { etat._focus = true; requestAnimationFrame(() => { try { champ.focus(); } catch (_) {} }); }
    }

    dessiner();
    document.body.appendChild(overlay);
    document.addEventListener('keydown', surTouche);
  }

  window.MySifaChangementLaize = {ouvrir: ouvrir};
})();
