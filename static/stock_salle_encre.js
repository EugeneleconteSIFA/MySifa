/* Salle d'encre — plan des étagères et inventaire des encres en pots.
 *
 * Monté par MyStock › Plan entrepôt quand on clique une salle (élément de
 * type `salle` du plan du site). Module autonome : il garde son état, dit à
 * la page ce que l'adresse doit porter (`etatAdresse()`), sait y aller
 * (`monter(..., {init})`) et la prévient à chaque rendu (`surChange`).
 *
 *   MysSalleEncre.monter(conteneur, {
 *     salle: 'ENC', init: {inventaire, etagere, niveau, vue, etageres},
 *     peutEcrire: bool, onRetour: () => {}, ariane: [{libelle, onClick}],
 *     surChange: () => {},
 *   });
 *
 * Le stock RVGI fait foi : rien ici ne modifie le stock. On compte des pots
 * par emplacement (étagère + niveau) ; le récapitulatif compare au stock RVGI.
 */
(function () {
  'use strict';

  const NS = 'http://www.w3.org/2000/svg';
  const VUES = ['plan', 'emplacements', 'recap', 'historique'];
  const FILTRES_EMPL = ['tous', 'comptes', 'vides'];
  let E = null;   // état du module monté

  // ── Outils ─────────────────────────────────────────────────────────
  function h(tag, props, ...enfants) {
    const n = document.createElement(tag);
    if (props) for (const k in props) {
      const v = props[k];
      if (v == null || v === false) continue;
      if (k === 'className') n.className = v;
      else if (k === 'text') n.textContent = v;
      else if (k === 'style') n.style.cssText = v;
      else if (k.startsWith('on')) n.addEventListener(k.slice(2).toLowerCase(), v);
      else n.setAttribute(k, v === true ? '' : v);
    }
    enfants.flat().forEach(c => { if (c != null && c !== false) n.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return n;
  }
  function s(tag, attrs, parent) {
    const n = document.createElementNS(NS, tag);
    if (attrs) for (const k in attrs) if (attrs[k] != null) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }
  function toast(m, t) { if (window.showToast) window.showToast(m, t || 'success'); }
  function fKg(v) {
    const n = Number(v || 0);
    return n.toLocaleString('fr-FR', { maximumFractionDigits: Math.abs(n) < 10 ? 2 : 1 }) + ' kg';
  }
  function fN(v) { return Number(v || 0).toLocaleString('fr-FR', { maximumFractionDigits: 2 }); }
  function fDate(d) { return d ? d.slice(8, 10) + '/' + d.slice(5, 7) + '/' + d.slice(0, 4) : ''; }
  function norm(t) { return String(t || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, ''); }
  function aujourdhui() {
    const d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  async function api(chemin, opts) {
    const r = await fetch(chemin, Object.assign({ credentials: 'include', cache: 'no-store' }, opts || {},
      opts && opts.body ? { headers: { 'Content-Type': 'application/json' } } : {}));
    if (r.status === 401) { window.location.href = '/'; throw new Error('Session expirée.'); }
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'Erreur ' + r.status);
    return j;
  }
  const encre = id => (E.data.encres || []).find(e => e.id === id) || null;
  const etagere = id => (E.data.etageres || []).find(e => e.id === id) || null;
  const inv = () => E.data && E.data.inventaire;
  const enCours = () => !!(inv() && inv().statut === 'en_cours');
  const ecrit = () => E.peutEcrire && enCours();
  const libEmpl = (et, niv) => (et ? et.code : '?') + ' · niv. ' + niv;

  // ── Chargement ─────────────────────────────────────────────────────
  async function charger(inventaireId) {
    const q = inventaireId ? '?inventaire=' + encodeURIComponent(inventaireId) : '';
    E.data = await api('/api/stock/salles/' + encodeURIComponent(E.salle) + q);
    if (E.sel && !etagere(E.sel.etagere)) E.sel = null;
  }

  async function recharger() {
    try { await charger(inv() ? inv().id : null); }
    catch (e) { toast(e.message, 'danger'); }
    rendre();
  }

  // ── Rendu ──────────────────────────────────────────────────────────
  function rendre() {
    if (!E) return;
    const c = E.conteneur;
    const scroll = document.getElementById('scroll-area');
    const haut = scroll ? scroll.scrollTop : 0;
    c.innerHTML = '';
    c.classList.add('se-wrap');
    c.appendChild(rendreAriane());
    if (!E.data) {
      c.appendChild(h('div', { className: 'se-vide', text: E.erreur || 'Chargement…' }));
      return;
    }
    const entete = rendreEntete();
    c.appendChild(entete);
    const barre = rendreBarreActions(entete);
    if (barre) c.appendChild(barre);
    c.appendChild(rendreOnglets());
    if (E.vue === 'emplacements') c.appendChild(rendreEmplacements());
    else if (E.vue === 'recap') c.appendChild(rendreRecap());
    else if (E.vue === 'historique') c.appendChild(rendreHistorique());
    else c.appendChild(rendrePlan());
    if (scroll) scroll.scrollTop = haut;
    if (E.surChange) E.surChange();
  }

  function rendreAriane() {
    const a = h('div', { className: 'ps-ariane' });
    (E.ariane || []).forEach((x, i) => {
      if (i) a.appendChild(h('span', { className: 'ps-ariane-sep', text: '›' }));
      a.appendChild(h('button', { type: 'button', text: x.libelle, onClick: x.onClick }));
    });
    a.appendChild(h('span', { className: 'ps-ariane-sep', text: '›' }));
    a.appendChild(h('span', { className: 'ps-ariane-cur', text: (E.data && E.data.salle.libelle) || 'Salle' }));
    return a;
  }

  // Fréquence d'inventaire : « tous les 30 j », réglable sur place.
  function rendreEcheance() {
    const ech = E.data.echeance || {};
    const zone = h('span', { className: 'se-echeance' });
    const lib = 'Inventaire tous les ' + (ech.frequence_jours || '?') + ' j';
    if (E.peutEcrire && E.edFreq) {
      const inp = h('input', { type: 'number', min: 1, max: 366, className: 'se-champ se-freq', value: ech.frequence_jours || '',
        'aria-label': 'Fréquence d’inventaire en jours' });
      const valider = async () => {
        try {
          const r = await api('/api/stock/salles/' + E.salle + '/frequence', { method: 'PUT',
            body: JSON.stringify({ frequence_jours: inp.value }) });
          E.data.echeance = r.echeance; E.edFreq = false;
          toast('Fréquence enregistrée.');
          if (window.stockEncresRafraichir) window.stockEncresRafraichir();
          rendre();
        } catch (e) { toast(e.message, 'danger'); }
      };
      inp.addEventListener('keydown', ev => {
        if (ev.key === 'Enter') { ev.preventDefault(); valider(); }
        else if (ev.key === 'Escape') { E.edFreq = false; rendre(); }
      });
      zone.append('Inventaire tous les ', inp, ' j',
        h('button', { type: 'button', className: 'se-mini', text: 'OK', onClick: valider }),
        h('button', { type: 'button', className: 'se-mini', text: 'Annuler', onClick: () => { E.edFreq = false; rendre(); } }));
      requestAnimationFrame(() => { inp.focus(); inp.select(); });
      return zone;
    }
    zone.appendChild(E.peutEcrire
      ? h('button', { type: 'button', className: 'se-freq-btn', text: lib, title: 'Modifier la fréquence', onClick: () => { E.edFreq = true; rendre(); } })
      : h('span', { text: lib }));
    if (ech.dernier_clos) zone.appendChild(h('span', { text: ' · dernier le ' + fDate(ech.dernier_clos) }));
    if (ech.a_faire) zone.appendChild(h('span', { className: 'se-a-faire', text: 'À faire' }));
    else if (ech.prochain) zone.appendChild(h('span', { text: ' · prochain le ' + fDate(ech.prochain) }));
    return zone;
  }

  function rendreEntete() {
    const d = E.data, i = inv();
    const ligne1 = h('div', { className: 'se-titre-ligne' }, h('div', { className: 'se-titre', text: d.salle.libelle }));
    if (i) ligne1.appendChild(i.statut === 'en_cours'
      ? h('span', { className: 'se-badge se-badge-cours', text: 'Inventaire en cours' })
      : h('span', { className: 'se-badge', text: 'Inventaire clos' }));
    const infos = [d.etageres.length + ' étagère' + (d.etageres.length > 1 ? 's' : ''),
      'stock RVGI ' + fKg(d.encres.reduce((a, e) => a + Math.max(0, e.stock_rvgi), 0))];
    if (i) {
      const nb = new Set(i.lignes.map(l => l.matiere_id)).size;
      infos.push('comptage du ' + fDate(i.date_comptage) + ' : ' + nb + ' encre' + (nb > 1 ? 's' : '') + ', ' + fKg(i.lignes.reduce((a, l) => a + l.kg, 0)));
    }
    const titre = h('div', { className: 'se-entete-gauche' }, ligne1,
      h('div', { className: 'se-sous', text: infos.join(' · ') }), rendreEcheance());

    const actions = h('div', { className: 'se-actions' });
    // Feuille vierge à imprimer : inventaire à la main, emplacement par emplacement.
    actions.appendChild(h('a', { className: 'se-btn se-btn-pdf', href: '/api/stock/salles/' + encodeURIComponent(E.salle) + '/feuille-comptage',
      target: '_blank', rel: 'noopener', text: 'Feuille de comptage', title: 'PDF à imprimer pour compter à la main' }));
    if (i && i.statut === 'clos') actions.appendChild(lienPdf(i.id));
    if (E.peutEcrire) {
      if (!d.en_cours_id) {
        const date = h('input', { type: 'date', className: 'se-champ', value: aujourdhui(), max: aujourdhui(),
          'aria-label': 'Date du comptage' });
        actions.appendChild(date);
        actions.appendChild(h('button', { type: 'button', className: 'se-btn se-btn-inv', text: 'Démarrer un inventaire',
          onClick: async () => {
            try {
              const r = await api('/api/stock/salles/' + E.salle + '/inventaires',
                { method: 'POST', body: JSON.stringify({ date_comptage: date.value }) });
              await charger(r.id);
              // La liste à cocher (QR code) reste où elle est ; le reste revient au plan.
              if (E.vue !== 'emplacements') E.vue = 'plan';
              toast('Inventaire ouvert.');
            } catch (e) { toast(e.message, 'danger'); }
            rendre();
          } }));
      } else if (!enCours()) {
        actions.appendChild(h('button', { type: 'button', className: 'se-btn', text: "Reprendre l'inventaire en cours",
          onClick: async () => { await charger(d.en_cours_id); rendre(); } }));
      } else {
        boutonsEnCours().forEach(b => actions.appendChild(b));
      }
    }
    return h('div', { className: 'se-entete' }, titre, actions);
  }

  // Abandonner et Clore pendant l'inventaire. Construits deux fois : dans
  // l'en-tête et dans la barre qui les garde à l'écran pendant le défilement.
  function boutonsEnCours() {
    const i = inv();
    // Clore devient voyant quand tous les emplacements sont comptés.
    const empl = listeEmplacements();
    const reste = empl.filter(e => !e.fait).length;
    const abandon = boutonConfirme('Abandonner', 'Confirmer l’abandon', 'se-btn', async () => {
      await api('/api/stock/encres-inventaires/' + i.id, { method: 'DELETE' });
      E.sel = null;
      await charger(null);
      toast('Inventaire abandonné.');
    });
    const clore = boutonConfirme(reste ? "Clore l'inventaire" : "Tout est compté · Clore l'inventaire", 'Confirmer la clôture',
      reste ? 'se-btn' : 'se-btn se-btn-inv se-btn-clore-pret', async () => {
      const r = await api('/api/stock/encres-inventaires/' + i.id + '/cloturer', { method: 'POST' });
      await charger(i.id);
      E.vue = 'recap';
      const envoi = (r.envoye_a || []).length ? ' PDF envoyé à ' + r.envoye_a.join(', ') + '.' : '';
      toast('Inventaire clos — écart total ' + fKg(r.compte_kg - r.stock_rvgi_kg) + '.' + envoi);
      if (window.stockEncresRafraichir) window.stockEncresRafraichir();
    });
    if (reste) clore.title = reste + ' emplacement' + (reste > 1 ? 's' : '') + ' ni compté ni indiqué « aucun pot »';
    return [abandon, clore];
  }

  // Barre collante : visible seulement quand les actions de l'en-tête sont
  // sorties de l'écran. Hauteur nulle : elle ne décale rien en apparaissant.
  function rendreBarreActions(entete) {
    if (E._obsBarre) { E._obsBarre.disconnect(); E._obsBarre = null; }
    const actions = entete.querySelector('.se-actions');
    if (!ecrit() || !actions) return null;
    const barre = h('div', { className: 'se-barre' },
      h('div', { className: 'se-barre-titre', text: 'Inventaire en cours · ' + fDate(inv().date_comptage) }),
      ...boutonsEnCours());
    const coll = h('div', { className: 'se-barre-coll' }, barre);
    if ('IntersectionObserver' in window) {
      E._obsBarre = new IntersectionObserver(es => {
        es.forEach(e => barre.classList.toggle('se-barre-visible', !e.isIntersecting));
      }, { root: document.getElementById('scroll-area') || null });
      E._obsBarre.observe(actions);
    }
    return coll;
  }

  function boutonConfirme(lib, libConfirme, cls, action) {
    const b = h('button', { type: 'button', className: cls, text: lib });
    let arme = false, minuterie = null;
    b.addEventListener('click', async () => {
      if (!arme) {
        arme = true; b.textContent = libConfirme; b.classList.add('se-btn-danger');
        minuterie = setTimeout(() => { arme = false; b.textContent = lib; b.classList.remove('se-btn-danger'); }, 4000);
        return;
      }
      clearTimeout(minuterie);
      b.disabled = true;
      try { await action(); } catch (e) { toast(e.message, 'danger'); }
      rendre();
    });
    return b;
  }

  function rendreOnglets() {
    const o = h('div', { className: 'se-onglets', role: 'tablist' });
    const nRecap = inv() ? inv().recap.filter(r => Math.abs(r.ecart_kg) > 0.001).length : 0;
    const empl = listeEmplacements();
    const nOcc = empl.filter(e => e.fait).length;
    [['plan', 'Plan de la salle'], ['emplacements', 'Emplacements' + (inv() ? ' · ' + nOcc + '/' + empl.length : '')], ['recap', 'Écarts avec RVGI' + (inv() ? ' · ' + nRecap : '')],
     ['historique', 'Inventaires · ' + E.data.historique.length]].forEach(([v, lib]) => {
      o.appendChild(h('button', { type: 'button', role: 'tab', className: 'se-onglet' + (E.vue === v ? ' se-onglet-actif' : ''),
        'aria-selected': E.vue === v ? 'true' : 'false', text: lib,
        onClick: () => { E.vue = v; rendre(); } }));
    });
    return o;
  }

  // ── Plan de la salle ───────────────────────────────────────────────
  function estVide(etId, niv) {
    return !!(inv() && (inv().vides || []).some(v => v.etagere_id === etId && Number(v.niveau) === Number(niv)));
  }

  // « Aucun pot » : l'emplacement est vérifié, rien dessus. Il compte comme fait.
  async function marquerVide(sel, vide) {
    try {
      await api('/api/stock/encres-inventaires/' + inv().id + '/vides', { method: 'PUT',
        body: JSON.stringify({ etagere_id: sel.etagere, niveau: sel.niveau, vide }) });
      toast(vide ? 'Aucun pot à ' + libEmpl(etagere(sel.etagere), sel.niveau) + '.' : 'Marque « aucun pot » retirée.');
    } catch (e) { toast(e.message, 'danger'); return false; }
    await charger(inv().id);
    E.sel = sel;
    rendre();
    return true;
  }

  function lignesDe(etId, niv) {
    return inv() ? inv().lignes.filter(l => l.etagere_id === etId && l.niveau === niv) : [];
  }

  function rendrePlan() {
    const layout = h('div', { className: 'se-layout' });
    const col = h('div', { className: 'se-col-plan' });
    const rech = h('input', { type: 'search', className: 'se-champ se-recherche', placeholder: 'Où est une encre ? (désignation, référence)',
      value: E.recherche || '', 'aria-label': 'Chercher une encre sur le plan' });
    rech.addEventListener('input', () => { E.recherche = rech.value; dessinerSvg(); });
    rech.addEventListener('keydown', ev => { if (ev.key === 'Escape') { rech.value = ''; E.recherche = ''; dessinerSvg(); } });
    col.appendChild(rech);
    const carte = h('div', { className: 'se-carte' });
    col.appendChild(carte);
    col.appendChild(h('div', { className: 'se-legende' },
      h('span', null, h('i', { className: 'se-sw se-sw-plein' }), 'Encres comptées'),
      h('span', null, h('i', { className: 'se-sw' }), 'Vide'),
      h('span', null, h('i', { className: 'se-sw se-sw-trouve' }), 'Encre cherchée'),
      h('span', { className: 'se-legende-note', text: 'Étagère 1 = devant · niv. 1 = en bas' })));
    // Affiche A4 à coller à l'entrée : son QR code ouvre cette vue au téléphone.
    col.appendChild(h('a', { className: 'se-lien se-lien-affiche', href: '/stock/salle/' + encodeURIComponent(E.salle) + '/affiche',
      target: '_blank', rel: 'noopener', text: 'Affiche QR code' }));
    if (E.peutEcrire) {
      col.appendChild(h('button', { type: 'button', className: 'se-lien', text: E.edEtageres ? 'Fermer la modification des étagères' : 'Modifier les étagères',
        onClick: () => { E.edEtageres = !E.edEtageres; rendre(); } }));
      if (E.edEtageres) col.appendChild(rendreEditionEtageres());
    }
    const panneau = h('div', { className: 'ps-panneau se-panneau' });
    layout.appendChild(col);
    layout.appendChild(panneau);
    E._carte = carte;
    E._panneau = panneau;
    dessinerSvg();
    rendrePanneau(!!E.focusForm);
    E.focusForm = false;
    return layout;
  }

  function trouvees() {
    const q = norm(E.recherche).trim();
    if (!q || !inv()) return null;
    const ids = new Set((E.data.encres || []).filter(e => norm(e.designation + ' ' + e.reference).includes(q)).map(e => e.id));
    return new Set(inv().lignes.filter(l => ids.has(l.matiere_id)).map(l => l.etagere_id + ':' + l.niveau));
  }

  function dessinerSvg() {
    const carte = E._carte;
    if (!carte) return;
    carte.innerHTML = '';
    const ets = E.data.etageres;
    if (!ets.length) {
      carte.appendChild(h('div', { className: 'se-vide', text: 'Aucune étagère dans cette salle.' }));
      return;
    }
    const rangees = [];
    ets.forEach(e => {
      let r = rangees.find(x => x.ordre === e.rangee_ordre && x.nom === e.rangee);
      if (!r) { r = { ordre: e.rangee_ordre, nom: e.rangee, ets: [] }; rangees.push(r); }
      r.ets.push(e);
    });
    rangees.sort((a, b) => a.ordre - b.ordre);
    // Aéré : allées larges entre rangées, vrai passage entre deux étagères.
    // L'étagère 1 est devant (en bas, côté porte), la dernière au fond.
    // Au téléphone (affiche à QR code), le plan tient en largeur : allées
    // serrées et niveaux plus hauts pour viser du doigt.
    const etroit = (carte.clientWidth || window.innerWidth) < 600;
    const LARG = 170, ALLEE = etroit ? 20 : 120, HN = etroit ? 44 : 30, GAP = etroit ? 24 : 36,
      MARGE = etroit ? 10 : 30, TETE = etroit ? 58 : 40, PIED = 40;
    const hEt = e => e.niveaux * HN;
    const hRangee = r => r.ets.reduce((a, e) => a + hEt(e) + GAP, -GAP);
    const H = Math.max(...rangees.map(hRangee)) + TETE + PIED + 2 * MARGE;
    const W = rangees.length * LARG + (rangees.length - 1) * ALLEE + 2 * MARGE;
    const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, class: 'se-svg' + (etroit ? ' se-svg-etroit' : ''), role: 'img', 'aria-label': 'Plan de la salle' }, carte);
    s('rect', { x: 2, y: 2, width: W - 4, height: H - 4, rx: 6, class: 'se-mur' }, svg);
    const fond = s('text', { x: W / 2, y: etroit ? 20 : MARGE / 2 + 6, class: 'se-repere', 'text-anchor': 'middle' }, svg);
    fond.textContent = 'Fond';
    const devant = s('text', { x: W / 2, y: H - MARGE / 2 - 2, class: 'se-repere', 'text-anchor': 'middle' }, svg);
    devant.textContent = 'Devant';
    const trouve = trouvees();
    rangees.forEach((r, ri) => {
      const x = MARGE + ri * (LARG + ALLEE);
      const t = s('text', { x: x + LARG / 2, y: MARGE + (etroit ? 40 : 14), class: 'se-rangee', 'text-anchor': 'middle' }, svg);
      t.textContent = 'Rangée ' + r.nom;
      // De l'avant vers le fond : on part du bas.
      let y = H - MARGE - PIED;
      r.ets.slice().sort((a, b) => a.position - b.position).forEach(e => {
        y -= hEt(e);
        const g = s('g', { class: 'se-etagere' }, svg);
        s('rect', { x: x - 1, y: y - 1, width: LARG + 2, height: hEt(e) + 2, rx: 3, class: 'se-etagere-cadre' }, g);
        for (let n = e.niveaux; n >= 1; n--) {
          const yy = y + (e.niveaux - n) * HN, hc = HN - 2;
          const ls = lignesDe(e.id, n);
          const sel = E.sel && E.sel.etagere === e.id && E.sel.niveau === n;
          const cherche = trouve && trouve.has(e.id + ':' + n);
          const cel = s('g', {
            class: 'se-niveau' + (ls.length ? ' se-niveau-plein' : '') + (sel ? ' se-niveau-sel' : '') + (cherche ? ' se-niveau-trouve' : ''),
            tabindex: 0, role: 'button', 'aria-label': libEmpl(e, n) + ' — ' + ls.length + ' encre(s)',
          }, g);
          s('rect', { x, y: yy, width: LARG, height: hc, rx: 2, class: 'se-niveau-fond' }, cel);
          const lab = s('text', { x: x + 5, y: yy + HN / 2, class: 'se-niveau-lib', 'dominant-baseline': 'central' }, cel);
          lab.textContent = etroit ? e.code + '·niv.' + n : e.code + ' · niv. ' + n;
          // Une pastille par encre, à sa teinte.
          const encresIci = [...new Set(ls.map(l => l.matiere_id))];
          // Au téléphone, pas la place pour les pastilles : le fond et le nombre de pots suffisent.
          encresIci.slice(0, etroit ? 0 : 5).forEach((mid, k) => {
            const en = encre(mid);
            const c = s('circle', { cx: x + 96 + k * 11, cy: yy + HN / 2 - 1, r: 4.2, class: 'se-pot' }, cel);
            if (en && en.hex) c.setAttribute('style', 'fill:' + en.hex);
            const tt = s('title', null, c);
            tt.textContent = en ? en.designation : '';
          });
          if (encresIci.length) {
            const pots = ls.reduce((a, l) => a + Number(l.nb_pots), 0);
            const tx = s('text', { x: x + LARG - 5, y: yy + HN / 2, class: 'se-niveau-nb', 'text-anchor': 'end', 'dominant-baseline': 'central' }, cel);
            tx.textContent = (!etroit && encresIci.length > 5 ? '+' + (encresIci.length - 5) + ' · ' : '') + fN(pots) + ' p.';
          }
          const choisir = () => {
            E.sel = { etagere: e.id, niveau: n }; dessinerSvg(); rendrePanneau(!etroit);
            // Au téléphone le panneau est sous le plan : on y descend.
            if (etroit && E._panneau) E._panneau.scrollIntoView({ behavior: 'smooth', block: 'start' });
            if (E.surChange) E.surChange();
          };
          cel.addEventListener('click', choisir);
          cel.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); choisir(); } });
        }
        y -= GAP;
      });
    });
  }

  // Panneau : contenu de l'emplacement choisi + saisie.
  function rendrePanneau(focus) {
    const p = E._panneau;
    if (!p) return;
    p.innerHTML = '';
    const i = inv();
    if (!E.sel) {
      p.appendChild(h('div', { className: 'ps-panneau-titre', text: 'Emplacements' }));
      p.appendChild(h('div', { className: 'ps-panneau-vide', text: i
        ? (ecrit() ? 'Cliquez un niveau d’étagère sur le plan pour y saisir les pots comptés.'
                   : 'Cliquez un niveau d’étagère pour voir les encres comptées au ' + fDate(i.date_comptage) + '.')
        : (E.peutEcrire ? 'Démarrez un inventaire pour saisir les pots, étagère par étagère.' : 'Aucun inventaire enregistré.') }));
      return;
    }
    const et = etagere(E.sel.etagere);
    const ls = lignesDe(E.sel.etagere, E.sel.niveau);
    p.appendChild(h('div', { className: 'ps-panneau-titre', text: libEmpl(et, E.sel.niveau) }));
    p.appendChild(h('div', { className: 'ps-panneau-sub', text: et ? 'Rangée ' + et.rangee + (et.position === 1 ? ' · devant' : '')
      + (ls.length ? ' · ' + fKg(ls.reduce((a, l) => a + l.kg, 0)) : '') : '' }));
    const liste = h('div', { className: 'se-lignes' });
    if (!ls.length) liste.appendChild(h('div', { className: 'ps-panneau-vide',
      text: estVide(E.sel.etagere, E.sel.niveau) ? 'Aucun pot à cet emplacement (vérifié).' : 'Aucune encre comptée ici.' }));
    ls.forEach(l => liste.appendChild(rendreLigne(l)));
    p.appendChild(liste);
    if (ecrit()) {
      const b = h('button', { type: 'button', className: 'se-btn se-btn-inv se-btn-ajout', onClick: () => ouvrirSaisie(null) },
        h('span', { className: 'se-plus', text: '+' }), 'Ajouter des pots');
      p.appendChild(b);
      if (focus) requestAnimationFrame(() => b.focus());
    }
  }

  // Supprimer une ligne comptée : deux temps (Supprimer → Confirmer), comme
  // les autres gestes destructifs de l'écran. apres() est appelé une fois la
  // ligne retirée et l'inventaire rechargé.
  function boutonSupprimer(l, cls, apres) {
    const lib = 'Supprimer';
    const b = h('button', { type: 'button', className: cls, text: lib, title: 'Supprimer cette ligne' });
    let arme = false, minuterie = null;
    const desarmer = () => { arme = false; b.textContent = lib; b.classList.remove('se-suppr-arme'); };
    b.addEventListener('click', async ev => {
      ev.stopPropagation();
      if (!arme) {
        arme = true; b.textContent = 'Confirmer'; b.classList.add('se-suppr-arme');
        minuterie = setTimeout(desarmer, 4000);
        return;
      }
      clearTimeout(minuterie);
      b.disabled = true;
      try {
        await api('/api/stock/encres-inventaires/' + inv().id + '/lignes/' + l.id, { method: 'DELETE' });
        toast('Ligne supprimée.');
      } catch (e) { toast(e.message, 'danger'); b.disabled = false; desarmer(); return; }
      await charger(inv().id);
      rendre();
      if (apres) apres();
    });
    return b;
  }

  function rendreLigne(l) {
    const en = encre(l.matiere_id);
    const pot = h('i', { className: 'se-pot-sw', style: en && en.hex ? 'background:' + en.hex : null });
    const ligne = h('div', { className: 'se-ligne' },
      pot,
      h('div', { className: 'se-ligne-corps' },
        h('div', { className: 'se-ligne-nom', text: en ? en.designation : 'Encre #' + l.matiere_id }),
        h('div', { className: 'se-ligne-det', text: fN(l.nb_pots) + ' pot' + (l.nb_pots > 1 ? 's' : '') + ' × ' + fN(l.kg_par_pot)
          + ' kg = ' + fKg(l.kg) + (l.commentaire ? ' · ' + l.commentaire : '') })));
    if (ecrit()) {
      ligne.appendChild(h('div', { className: 'se-ligne-act' },
        h('button', { type: 'button', className: 'se-mini', text: 'Modifier', onClick: () => ouvrirSaisie(l) }),
        boutonSupprimer(l, 'se-mini se-suppr', null)));
    }
    return ligne;
  }

  // ── Saisie des pots : fenêtre violette (couleur de l'inventaire) ────
  // Ajout (ligne = null) ou modification d'une ligne. La fenêtre vit hors du
  // conteneur : un rendu de l'écran derrière ne la détruit pas. Formulaire de
  // saisie : il n'entre pas dans l'adresse (url-etat.md).
  function fermerSaisie() {
    const m = document.getElementById('se-saisie');
    if (m) m.remove();
    document.removeEventListener('keydown', E && E._saisieEchap);
  }

  function ouvrirSaisie(ligne) {
    if (!ecrit()) return;
    fermerSaisie();
    const sel = ligne ? { etagere: ligne.etagere_id, niveau: Number(ligne.niveau) } : E.sel;
    if (!sel) return;
    const et = etagere(sel.etagere);
    let choix = ligne ? encre(ligne.matiere_id) : null;
    let actif = 0;
    const num = v => parseFloat(String(v == null ? '' : v).replace(',', '.')) || 0;

    // Mini étagère : les niveaux, celui de la saisie en violet.
    const mini = h('div', { className: 'se-m-etagere', 'aria-hidden': 'true' });
    for (let n = (et ? et.niveaux : 1); n >= 1; n--) {
      const nb = lignesDe(sel.etagere, n).reduce((a, l) => a + Number(l.nb_pots), 0);
      mini.appendChild(h('div', { className: 'se-m-niv' + (n === sel.niveau ? ' se-m-niv-ici' : '') + (nb ? ' se-m-niv-plein' : '') },
        h('span', { text: 'niv. ' + n }), h('b', { text: nb ? fN(nb) + ' p.' : '' })));
    }

    const inpEncre = h('input', { type: 'text', className: 'se-champ se-m-recherche', placeholder: 'Encre (désignation, référence…)',
      autocomplete: 'off', 'aria-label': 'Encre' });
    const res = h('div', { className: 'se-m-resultats', role: 'listbox' });
    const carteEncre = h('div', { className: 'se-m-encre' });
    const inpPots = h('input', { type: 'text', inputmode: 'decimal', className: 'se-m-pots-val',
      value: ligne ? fN(ligne.nb_pots) : '1', 'aria-label': 'Nombre de pots' });
    // Tous les pots ont le même poids (ENCRE_KG_PAR_POT de config.py, envoyé par le
    // serveur) : on ne saisit que des pots. Une ligne ancienne garde le sien.
    const kgPot = ligne ? Number(ligne.kg_par_pot) : Number(E.data.kg_par_pot) || 0;
    const inpCom = h('input', { type: 'text', className: 'se-champ', maxlength: 200, value: (ligne && ligne.commentaire) || '',
      placeholder: 'Commentaire (pot entamé, lot…)', 'aria-label': 'Commentaire' });
    const pots = h('div', { className: 'se-m-rangee-pots', 'aria-hidden': 'true' });
    const total = h('div', { className: 'se-m-total' });

    const teinte = () => (choix && choix.hex) || null;
    const majVisuel = () => {
      const p = num(inpPots.value), k = kgPot;
      pots.innerHTML = '';
      const n = Math.min(Math.ceil(p), 12);
      for (let i = 0; i < n; i++) {
        pots.appendChild(h('i', { className: 'se-m-pot', style: teinte() ? '--pot:' + teinte() : null }));
      }
      if (p > 12) pots.appendChild(h('span', { className: 'se-m-pot-plus', text: '+' + fN(p - 12) }));
      total.innerHTML = '';
      total.appendChild(h('span', { text: fN(p) + ' pot' + (p > 1 ? 's' : '') + ' de ' + fKg(k) }));
      total.appendChild(h('b', { text: p && k ? fKg(p * k) : '—' }));
    };
    const majEncre = () => {
      carteEncre.innerHTML = '';
      if (!choix) { carteEncre.hidden = true; inpEncre.hidden = false; return; }
      carteEncre.hidden = false; inpEncre.hidden = true; res.innerHTML = '';
      carteEncre.appendChild(h('i', { className: 'se-m-encre-sw', style: teinte() ? 'background:' + teinte() : null }));
      carteEncre.appendChild(h('div', { className: 'se-m-encre-txt' },
        h('div', { className: 'se-m-encre-nom', text: choix.designation }),
        h('div', { className: 'se-m-encre-det', text: choix.reference + ' · stock RVGI ' + fKg(choix.stock_rvgi || 0) })));
      carteEncre.appendChild(h('button', { type: 'button', className: 'se-mini', text: 'Changer',
        onClick: () => { choix = null; inpEncre.value = ''; majEncre(); majVisuel(); inpEncre.focus(); } }));
    };
    const resultats = () => {
      const q = norm(inpEncre.value).trim();
      res.innerHTML = '';
      if (!q) return [];
      const mots = q.split(/\s+/);
      const t = (E.data.encres || []).filter(e => { const n = norm(e.designation + ' ' + e.reference); return mots.every(m => n.includes(m)); }).slice(0, 8);
      if (!t.length) res.appendChild(h('div', { className: 'se-res-vide', text: 'Aucun résultat pour « ' + inpEncre.value + ' »' }));
      t.forEach((e, k) => {
        res.appendChild(h('div', { className: 'se-m-res' + (k === actif ? ' se-m-res-actif' : ''), role: 'option',
          onMousedown: ev => { ev.preventDefault(); prendre(e); } },
          h('i', { className: 'se-m-res-sw', style: e.hex ? 'background:' + e.hex : null }),
          h('div', { className: 'se-m-res-txt' }, h('div', { className: 'se-m-res-nom', text: e.designation }),
            h('div', { className: 'se-m-res-det', text: e.reference + (e.stock_rvgi ? ' · RVGI ' + fKg(e.stock_rvgi) : '') }))));
      });
      return t;
    };
    const prendre = e => {
      choix = e;
      majEncre(); majVisuel();
      inpPots.focus(); inpPots.select();
    };
    inpEncre.addEventListener('input', () => { actif = 0; resultats(); });
    inpEncre.addEventListener('keydown', ev => {
      const t = resultats();
      if (ev.key === 'ArrowDown') { ev.preventDefault(); actif = Math.min(t.length - 1, actif + 1); resultats(); }
      else if (ev.key === 'ArrowUp') { ev.preventDefault(); actif = Math.max(0, actif - 1); resultats(); }
      else if (ev.key === 'Enter' && t.length) { ev.preventDefault(); prendre(t[actif] || t[0]); }
      else if (ev.key === 'Escape' && inpEncre.value) { ev.stopPropagation(); inpEncre.value = ''; res.innerHTML = ''; }
    });
    const pas = d => { inpPots.value = fN(Math.max(0, num(inpPots.value) + d)); majVisuel(); };
    inpPots.addEventListener('input', majVisuel);

    // Ce qui est déjà compté ici : on peut le modifier ou le supprimer sans
    // quitter la fenêtre (geste naturel après une erreur de saisie).
    const deja = ligne ? [] : lignesDe(sel.etagere, sel.niveau);
    const blocDeja = deja.length ? h('div', { className: 'se-m-section se-m-deja' },
      h('div', { className: 'se-m-lbl', text: 'Déjà compté ici' }),
      ...deja.map(l => {
        const en = encre(l.matiere_id);
        return h('div', { className: 'se-m-deja-ligne' },
          h('i', { className: 'se-pot-sw', style: en && en.hex ? 'background:' + en.hex : null }),
          h('div', { className: 'se-m-deja-txt' },
            h('div', { className: 'se-m-deja-nom', text: en ? en.designation : 'Encre #' + l.matiere_id }),
            h('div', { className: 'se-m-deja-det', text: fN(l.nb_pots) + ' pot' + (l.nb_pots > 1 ? 's' : '') + ' · ' + fKg(l.kg)
              + (l.commentaire ? ' · ' + l.commentaire : '') })),
          h('button', { type: 'button', className: 'se-mini', text: 'Modifier', onClick: () => ouvrirSaisie(l) }),
          boutonSupprimer(l, 'se-mini se-suppr', () => { E.sel = sel; ouvrirSaisie(null); }));
      })) : null;

    let blocAucun = null;
    if (!ligne && !deja.length) {
      if (estVide(sel.etagere, sel.niveau)) {
        blocAucun = h('div', { className: 'se-m-aucun se-m-aucun-pose' },
          h('span', { className: 'se-repere-fait se-repere-ok', 'aria-hidden': 'true' }, '✓'),
          h('div', { className: 'se-m-aucun-txt' }, h('b', { text: 'Aucun pot ici' }),
            h('span', { text: 'Emplacement vérifié. Ajouter une encre retire cette marque.' })),
          h('button', { type: 'button', className: 'se-mini', text: 'Retirer',
            onClick: async () => { if (await marquerVide(sel, false)) ouvrirSaisie(null); } }));
      } else {
        blocAucun = h('button', { type: 'button', className: 'se-m-aucun', onClick: async () => { if (await marquerVide(sel, true)) fermerSaisie(); } },
          h('span', { className: 'se-repere-fait', 'aria-hidden': 'true' }),
          h('div', { className: 'se-m-aucun-txt' }, h('b', { text: 'Aucun pot ici' }),
            h('span', { text: 'Rien sur cet emplacement : il est coché sans rien compter.' })));
      }
    }

    const btnSuppr = ligne ? boutonSupprimer(ligne, 'se-btn se-suppr se-m-suppr', () => { E.sel = sel; fermerSaisie(); }) : null;
    const btnAutre = ligne ? null : h('button', { type: 'button', className: 'se-btn', text: 'Ajouter et continuer', title: 'Enregistre et rouvre la saisie pour une autre encre au même endroit' });
    const btnOk = h('button', { type: 'submit', className: 'se-btn se-btn-inv', text: ligne ? 'Enregistrer' : 'Ajouter' });
    const form = h('form', { className: 'se-m-corps' },
      blocDeja,
      blocAucun,
      h('div', { className: 'se-m-section' }, h('div', { className: 'se-m-lbl', text: deja.length ? 'Ajouter une encre' : 'Encre' }), inpEncre, res, carteEncre),
      h('div', { className: 'se-m-section se-m-qte' },
        h('div', null, h('div', { className: 'se-m-lbl', text: 'Pots' }),
          h('div', { className: 'se-m-stepper' },
            h('button', { type: 'button', className: 'se-m-pas', text: '−', 'aria-label': 'Un pot de moins', onClick: () => pas(-1) }),
            inpPots,
            h('button', { type: 'button', className: 'se-m-pas', text: '+', 'aria-label': 'Un pot de plus', onClick: () => pas(1) }))),
        h('div', { className: 'se-m-visuel' }, pots, total)),
      inpCom,
      h('div', { className: 'se-m-boutons' },
        btnSuppr,
        h('button', { type: 'button', className: 'se-btn', text: 'Annuler', onClick: fermerSaisie }),
        btnAutre, btnOk));

    const fenetre = h('div', { className: 'se-m', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Saisie des pots' },
      h('div', { className: 'se-m-tete' },
        h('div', null,
          h('div', { className: 'se-m-sur', text: 'Inventaire des encres · ' + fDate(inv().date_comptage) }),
          h('div', { className: 'se-m-titre', text: libEmpl(et, sel.niveau) }),
          h('div', { className: 'se-m-sous', text: et ? 'Rangée ' + et.rangee + ' · étagère ' + et.position + (et.position === 1 ? ' (devant)' : '') : '' })),
        mini,
        h('button', { type: 'button', className: 'se-m-fermer', text: '×', title: 'Fermer', 'aria-label': 'Fermer', onClick: fermerSaisie })),
      form);
    const voile = h('div', { id: 'se-saisie', className: 'se-m-voile', onMousedown: ev => { if (ev.target === voile) fermerSaisie(); } }, fenetre);
    document.body.appendChild(voile);
    E._saisieEchap = ev => { if (ev.key === 'Escape') fermerSaisie(); };
    document.addEventListener('keydown', E._saisieEchap);

    let encore = false;
    if (btnAutre) btnAutre.addEventListener('click', () => { encore = true; form.requestSubmit(); });
    form.addEventListener('submit', async ev => {
      ev.preventDefault();
      const suite = encore; encore = false;
      if (!choix) { toast('Choisissez une encre dans la liste.', 'danger'); inpEncre.focus(); return; }
      const corps = {
        matiere_id: choix.id, etagere_id: sel.etagere, niveau: sel.niveau,
        nb_pots: inpPots.value, kg_par_pot: ligne ? kgPot : null, commentaire: inpCom.value,
      };
      btnOk.disabled = true;
      try {
        if (ligne) await api('/api/stock/encres-inventaires/' + inv().id + '/lignes/' + ligne.id, { method: 'PUT', body: JSON.stringify(corps) });
        else await api('/api/stock/encres-inventaires/' + inv().id + '/lignes', { method: 'POST', body: JSON.stringify(corps) });
        toast(ligne ? 'Ligne enregistrée.' : fN(corps.nb_pots) + ' pot(s) ajouté(s).');
        await charger(inv().id);
        E.sel = sel;
        rendre();
        if (suite) ouvrirSaisie(null); else fermerSaisie();
      } catch (e) { toast(e.message, 'danger'); btnOk.disabled = false; }
    });

    majEncre(); majVisuel();
    requestAnimationFrame(() => { (choix ? inpPots : inpEncre).focus(); if (choix) inpPots.select(); });
  }

  // ── Édition des étagères (référentiel de la salle) ─────────────────
  function rendreEditionEtageres() {
    const bloc = h('div', { className: 'se-ed' });
    bloc.appendChild(h('div', { className: 'se-ed-titre', text: 'Étagères de la salle' }));
    const tete = h('div', { className: 'se-ed-ligne se-ed-tete' },
      h('span', { text: 'Code' }), h('span', { text: 'Rangée' }), h('span', { text: 'Ordre rangée' }),
      h('span', { text: 'Position' }), h('span', { text: 'Niveaux' }), h('span'));
    bloc.appendChild(tete);
    const ligneEd = et => {
      const c = {
        code: h('input', { className: 'se-champ', value: et ? et.code : '', maxlength: 8, 'aria-label': 'Code' }),
        rangee: h('input', { className: 'se-champ', value: et ? et.rangee : '', maxlength: 30, 'aria-label': 'Rangée' }),
        rangee_ordre: h('input', { className: 'se-champ', type: 'number', min: 1, max: 50, value: et ? et.rangee_ordre : 1, 'aria-label': 'Ordre de la rangée' }),
        position: h('input', { className: 'se-champ', type: 'number', min: 1, max: 50, value: et ? et.position : 1, 'aria-label': 'Position' }),
        niveaux: h('input', { className: 'se-champ', type: 'number', min: 1, max: 12, value: et ? et.niveaux : 4, 'aria-label': 'Niveaux' }),
      };
      const valeurs = () => Object.fromEntries(Object.entries(c).map(([k, v]) => [k, v.value]));
      const act = h('span', { className: 'se-ed-act' });
      if (et) {
        act.appendChild(h('button', { type: 'button', className: 'se-mini', text: 'Enregistrer', onClick: async () => {
          try { await api('/api/stock/salles/' + E.salle + '/etageres/' + et.id, { method: 'PUT', body: JSON.stringify(valeurs()) }); toast('Étagère enregistrée.'); }
          catch (e) { toast(e.message, 'danger'); }
          await recharger();
        } }));
        act.appendChild(h('button', { type: 'button', className: 'se-mini', text: '×', title: 'Retirer cette étagère', 'aria-label': 'Retirer cette étagère', onClick: async () => {
          try { await api('/api/stock/salles/' + E.salle + '/etageres/' + et.id, { method: 'DELETE' }); toast('Étagère retirée.'); }
          catch (e) { toast(e.message, 'danger'); }
          await recharger();
        } }));
      } else {
        act.appendChild(h('button', { type: 'button', className: 'se-mini', text: 'Ajouter', onClick: async () => {
          try { await api('/api/stock/salles/' + E.salle + '/etageres', { method: 'POST', body: JSON.stringify(valeurs()) }); toast('Étagère ajoutée.'); }
          catch (e) { toast(e.message, 'danger'); }
          await recharger();
        } }));
      }
      return h('div', { className: 'se-ed-ligne' }, c.code, c.rangee, c.rangee_ordre, c.position, c.niveaux, act);
    };
    E.data.etageres.forEach(et => bloc.appendChild(ligneEd(et)));
    bloc.appendChild(ligneEd(null));
    return bloc;
  }

  // PDF d'un inventaire : emplacements et pots comptés, puis écarts RVGI.
  function lienPdf(id) {
    return h('a', { className: 'se-btn se-btn-pdf', href: '/api/stock/encres-inventaires/' + id + '/pdf',
      download: '', text: 'Exporter en PDF' });
  }

  // Tous les emplacements de la salle et ce qu'on y a compté. Même ordre que
  // le PDF (salle_encre_pdf.emplacements) : rangée A, B, C, étagère de
  // l'avant vers le fond, niveau du bas vers le haut.
  function listeEmplacements() {
    const ls = (inv() && inv().lignes) || [];
    const ets = (E.data.etageres || []).slice().sort((a, b) =>
      String(a.rangee).localeCompare(String(b.rangee), 'fr') || a.position - b.position || String(a.code).localeCompare(String(b.code)));
    const out = [];
    ets.forEach(et => {
      for (let n = 1; n <= et.niveaux; n++) {
        const ici = ls.filter(l => l.etagere_id === et.id && Number(l.niveau) === n);
        // Repère coché = des pots sont comptés ici, ou « aucun pot » indiqué.
        const vide = !ici.length && estVide(et.id, n);
        out.push({ et, niveau: n, lignes: ici, vide, fait: ici.length > 0 || vide,
          pots: ici.reduce((a, l) => a + Number(l.nb_pots), 0),
          kg: ici.reduce((a, l) => a + Number(l.kg), 0) });
      }
    });
    return out;
  }

  // ── Liste des emplacements (ouverte par le QR code de la salle) ──
  // Le repère devant chaque emplacement est coché dès que des pots y sont
  // comptés. Ce n'est pas une case à cocher : il ne se clique pas.
  function rendreEmplacements() {
    const bloc = h('div', { className: 'se-empls' });
    const tous = listeEmplacements();
    const faits = tous.filter(e => e.fait);
    const i = inv();
    const saisie = ecrit();
    if (!i) bloc.appendChild(h('div', { className: 'se-vide', text: 'Aucun inventaire : démarrez-en un pour compter les pots.' }));
    else {
      const pct = tous.length ? Math.round(faits.length * 100 / tous.length) : 0;
      bloc.appendChild(h('div', { className: 'se-progres' },
        h('div', { className: 'se-progres-txt' },
          h('b', { text: faits.length + ' / ' + tous.length }),
          h('span', { text: 'emplacements faits' })),
        h('div', { className: 'se-progres-barre' }, h('i', { style: 'width:' + pct + '%' }))));
    }
    const filtre = E.filtreEmpl || 'tous';
    const tete = h('div', { className: 'se-filtres' });
    [['tous', 'Tous · ' + tous.length], ['vides', 'À faire · ' + (tous.length - faits.length)], ['comptes', 'Faits · ' + faits.length]]
      .forEach(([v, lib]) => tete.appendChild(h('button', { type: 'button', className: 'se-pill' + (filtre === v ? ' se-pill-actif' : ''), text: lib,
        onClick: () => { E.filtreEmpl = v; rendre(); } })));
    bloc.appendChild(tete);
    const rows = tous.filter(e => filtre === 'tous' ? true : filtre === 'comptes' ? e.fait : !e.fait);
    if (!rows.length) bloc.appendChild(h('div', { className: 'se-vide', text: 'Aucun emplacement dans ce filtre.' }));
    let rangee = null, liste = null;
    rows.forEach(e => {
      if (e.et.rangee !== rangee) {
        rangee = e.et.rangee;
        bloc.appendChild(h('div', { className: 'se-empl-rangee', text: 'Rangée ' + rangee }));
        liste = h('div', { className: 'se-empl-liste' });
        bloc.appendChild(liste);
      }
      const nbEnc = new Set(e.lignes.map(l => l.matiere_id)).size;
      const detail = h('div', { className: 'se-empl-encres' });
      e.lignes.forEach(l => {
        const en = encre(l.matiere_id);
        detail.appendChild(h('div', { className: 'se-empl-encre' },
          h('i', { className: 'se-pot-sw', style: en && en.hex ? 'background:' + en.hex : null }),
          h('span', { className: 'se-empl-des', text: en ? en.designation : 'Encre ' + l.matiere_id }),
          h('span', { className: 'se-empl-qte', text: fN(l.nb_pots) + ' × ' + fKg(l.kg_par_pot) })));
      });
      const ouvrir = () => {
        E.sel = { etagere: e.et.id, niveau: e.niveau };
        if (saisie) { rendre(); ouvrirSaisie(null); return; }
        E.vue = 'plan'; rendre();
        if (E._panneau && window.innerWidth < 900) E._panneau.scrollIntoView({ behavior: 'smooth', block: 'start' });
      };
      const repere = h('span', { className: 'se-repere-fait' + (e.fait ? ' se-repere-ok' : ''), 'aria-hidden': 'true' },
        e.fait ? '✓' : '');
      const ligne = h('div', { className: 'se-empl-row' + (e.fait ? ' se-empl-fait' : '') + (e.lignes.length ? ' se-empl-plein' : ''),
        role: 'button', tabindex: '0', onClick: ouvrir,
        onKeydown: ev => { if (ev.key === 'Enter') { ev.preventDefault(); ouvrir(); } } },
        repere,
        h('div', { className: 'se-empl-main' },
          h('div', { className: 'se-empl-code', text: libEmpl(e.et, e.niveau) }),
          e.lignes.length ? detail : e.vide ? h('div', { className: 'se-empl-meta se-empl-aucun', text: 'Aucun pot' })
            : h('div', { className: 'se-empl-meta', text: saisie ? 'Rien compté · touchez pour saisir les pots' : 'Rien compté' })),
        h('div', { className: 'se-empl-droite' },
          h('div', { className: 'se-empl-pots', text: e.lignes.length ? fN(e.pots) + ' pot' + (e.pots > 1 ? 's' : '') : e.vide ? '0 pot' : '—' }),
          h('div', { className: 'se-empl-meta', text: e.lignes.length ? nbEnc + ' encre' + (nbEnc > 1 ? 's' : '') + ' · ' + fKg(e.kg) : '' })));
      liste.appendChild(ligne);
    });
    return bloc;
  }

  // ── Récapitulatif : compté vs RVGI ─────────────────────────────────
  function rendreRecap() {
    const i = inv();
    const bloc = h('div', { className: 'se-recap' });
    if (!i) { bloc.appendChild(h('div', { className: 'se-vide', text: 'Aucun inventaire enregistré.' })); return bloc; }
    const tot = k => i.recap.reduce((a, r) => a + r[k], 0);
    bloc.appendChild(h('div', { className: 'se-recap-tete' },
      h('div', { className: 'se-tuile' }, h('span', { text: 'Compté' }), h('b', { text: fKg(tot('compte_kg')) })),
      h('div', { className: 'se-tuile' }, h('span', { text: i.statut === 'clos' ? 'Stock RVGI à la clôture' : 'Stock RVGI actuel' }), h('b', { text: fKg(tot('stock_rvgi_kg')) })),
      h('div', { className: 'se-tuile' }, h('span', { text: 'Écart' }), h('b', { className: tot('ecart_kg') < -0.001 ? 'se-neg' : '', text: fKg(tot('ecart_kg')) })),
      h('div', { className: 'se-recap-note', text: 'RVGI fait foi : corrigez dans RVGI les écarts confirmés. MySifa reprendra le stock à la synchro suivante.' })));
    const filtre = E.filtreRecap || 'ecarts';
    const fil = h('div', { className: 'se-filtres' });
    [['ecarts', 'Avec écart'], ['absentes', 'Dans RVGI, non trouvées'], ['toutes', 'Toutes']].forEach(([v, lib]) => {
      fil.appendChild(h('button', { type: 'button', className: 'se-pill' + (filtre === v ? ' se-pill-actif' : ''), text: lib,
        onClick: () => { E.filtreRecap = v; rendre(); } }));
    });
    bloc.appendChild(fil);
    const rows = i.recap.filter(r => filtre === 'toutes' ? true
      : filtre === 'absentes' ? (r.compte_kg === 0 && r.stock_rvgi_kg > 0) : Math.abs(r.ecart_kg) > 0.001);
    const table = h('table', { className: 'se-table' },
      h('thead', null, h('tr', null,
        h('th', { text: 'Encre' }), h('th', { text: 'Emplacements' }), h('th', { className: 'se-num', text: 'Pots' }),
        h('th', { className: 'se-num', text: 'Compté' }), h('th', { className: 'se-num', text: 'RVGI' }), h('th', { className: 'se-num', text: 'Écart' }))));
    const tb = h('tbody');
    if (!rows.length) tb.appendChild(h('tr', null, h('td', { colspan: 6, className: 'se-vide', text: 'Aucune encre dans ce filtre.' })));
    rows.forEach(r => {
      tb.appendChild(h('tr', null,
        h('td', null, h('div', { className: 'se-cell-encre' }, h('i', { className: 'se-pot-sw', style: r.hex ? 'background:' + r.hex : null }),
          h('div', null, h('div', { text: r.designation }), h('div', { className: 'se-ref', text: r.reference })))),
        h('td', { className: 'se-empl', text: r.emplacements.join(', ') || '—' }),
        h('td', { className: 'se-num', text: r.pots ? fN(r.pots) : '—' }),
        h('td', { className: 'se-num', text: fKg(r.compte_kg) }),
        h('td', { className: 'se-num', text: fKg(r.stock_rvgi_kg) }),
        h('td', { className: 'se-num ' + (r.ecart_kg < -0.001 ? 'se-neg' : r.ecart_kg > 0.001 ? 'se-pos' : ''),
          text: (r.ecart_kg > 0 ? '+' : '') + fKg(r.ecart_kg) })));
    });
    table.appendChild(tb);
    bloc.appendChild(h('div', { className: 'se-table-wrap' }, table));
    return bloc;
  }

  function rendreHistorique() {
    const bloc = h('div', { className: 'se-histo' });
    const hs = E.data.historique;
    if (!hs.length) { bloc.appendChild(h('div', { className: 'se-vide', text: 'Aucun inventaire enregistré.' })); return bloc; }
    hs.forEach(x => {
      const courant = inv() && inv().id === x.id;
      const ligne = h('div', { className: 'se-histo-ligne' });
      bloc.appendChild(ligne);
      ligne.appendChild(h('button', { type: 'button', className: 'ps-bat-carte' + (courant ? ' ps-bat-carte-sel' : ''),
        onClick: async () => { try { await charger(x.id); E.vue = 'recap'; E.sel = null; } catch (e) { toast(e.message, 'danger'); } rendre(); } },
        h('div', { className: 'ps-bat-carte-nom' }, h('span', { text: 'Comptage du ' + fDate(x.date_comptage) }),
          h('span', { className: 'se-badge' + (x.statut === 'en_cours' ? ' se-badge-cours' : ''), text: x.statut === 'en_cours' ? 'En cours' : 'Clos' })),
        h('div', { className: 'ps-bat-carte-sub', text: x.nb_encres + ' encre' + (x.nb_encres > 1 ? 's' : '') + ' · ' + fKg(x.compte_kg)
          + (x.ouvert_par ? ' · ' + x.ouvert_par : '') + (x.clos_le ? ' · clos le ' + fDate(x.clos_le) : '') })));
      if (x.statut === 'clos') ligne.appendChild(lienPdf(x.id));
    });
    return bloc;
  }

  // ── API publique ───────────────────────────────────────────────────
  async function monter(conteneur, opts) {
    const init = opts.init || {};
    E = {
      conteneur, salle: opts.salle, peutEcrire: !!opts.peutEcrire, ariane: opts.ariane || [],
      surChange: opts.surChange || null, data: null, init,
      vue: VUES.includes(init.vue) ? init.vue : 'plan',
      sel: null, edLigne: null, edEtageres: init.etageres === 'edition' && !!opts.peutEcrire,
      recherche: '', filtreRecap: ['ecarts', 'absentes', 'toutes'].includes(init.filtre) ? init.filtre : 'ecarts',
      // Même clé d'adresse (filtre_encre) que le filtre des écarts : chaque vue lit les siennes.
      filtreEmpl: FILTRES_EMPL.includes(init.filtre) ? init.filtre : 'tous',
    };
    const moi = E;
    rendre();
    try { await charger(init.inventaire || null); }
    catch (e) { moi.erreur = e.message; }
    if (E !== moi) return;
    const et = parseInt(init.etagere, 10), niv = parseInt(init.niveau, 10);
    if (et && niv && etagere(et) && niv >= 1 && niv <= etagere(et).niveaux) E.sel = { etagere: et, niveau: niv };
    rendre();
  }

  // Ce que l'adresse doit porter (valeurs par défaut omises).
  function etatAdresse() {
    if (!E) return null;
    // Pendant le chargement, l'adresse garde ce qui a été demandé.
    if (!E.data) {
      const a0 = {}, i0 = E.init || {};
      if (E.vue !== 'plan') a0.vue_salle = E.vue;
      ['inventaire', 'etagere', 'niveau'].forEach(k => { if (i0[k]) a0[k === 'inventaire' ? 'inventaire_encre' : k] = String(i0[k]); });
      if (i0.filtre && i0.filtre !== 'ecarts' && i0.filtre !== 'tous') a0.filtre_encre = i0.filtre;
      if (E.edEtageres) a0.etageres = 'edition';
      return a0;
    }
    const a = {};
    if (E.vue !== 'plan') a.vue_salle = E.vue;
    const i = inv();
    if (i && E.data && i.id !== (E.data.en_cours_id || (E.data.historique[0] || {}).id)) a.inventaire_encre = String(i.id);
    if (E.vue === 'plan' && E.sel) { a.etagere = String(E.sel.etagere); a.niveau = String(E.sel.niveau); }
    if (E.vue === 'recap' && E.filtreRecap !== 'ecarts') a.filtre_encre = E.filtreRecap;
    if (E.vue === 'emplacements' && E.filtreEmpl !== 'tous') a.filtre_encre = E.filtreEmpl;
    if (E.vue === 'plan' && E.edEtageres) a.etageres = 'edition';
    return a;
  }

  function demonter() { if (E) { fermerSaisie(); if (E._obsBarre) E._obsBarre.disconnect(); } E = null; }

  window.MysSalleEncre = { monter, etatAdresse, demonter, CLES: ['salle', 'vue_salle', 'inventaire_encre', 'etagere', 'niveau', 'filtre_encre', 'etageres'] };
})();
