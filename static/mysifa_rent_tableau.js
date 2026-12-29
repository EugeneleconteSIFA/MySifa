/* MySifa — Rentabilité › Tableau de bord.
 *
 * Chaque COMMANDE terminée est placée selon son résultat réel, avec ou sans
 * devis. Deux lectures : « Réel » (par défaut), toutes les commandes et
 * jamais un mot du devis ; « Comparaison au devis », les seules commandes
 * dont le devis est fiable. Elle porte ses deux indicateurs : marge brute (MB %) et coût horaire (MB par heure
 * machine). Une commande produite en plusieurs dossiers (une ligne par
 * article, un changement de cliché entre chaque) est jugée d'un bloc : sinon
 * le calage, porté par le premier dossier, le fausse et flatte les autres. Les barres d'erreur montrent la FOURCHETTE réelle, le rond creux
 * relié par un pointillé montre où le devis plaçait le dossier. Le quart en
 * haut à droite, au-dessus des deux seuils, est celui des dossiers réussis.
 *
 * Calcul serveur : `GET /api/rentabilite/tableau-de-bord` (service
 * `app/services/rentabilite_reel.py`, une fiche par dossier). Ce fichier ne
 * fait que dessiner. Le clic sur un dossier ouvre sa fenêtre du Pilotage,
 * où se lit la fiche détaillée.
 *
 * Données : textContent partout, jamais innerHTML.
 * API : MySifaRentTableau.monter(conteneur, {mode, calage, periode, machine, courbe, bilan, tri, verdict, client, ecart, surFiltre, ouvrir})
 */
(function () {
  'use strict';

  var SVGNS = 'http://www.w3.org/2000/svg';
  var PERIODES = [['ouvres7', '7 jours ouvrés'], ['last30', '30 jours'], ['last90', '90 jours'], ['thisYear', 'Cette année'], ['all', 'Tout']];
  var VERDICT = {
    reussi: {lib: 'Réussi', cls: 'ok'},
    limite: {lib: 'À la limite', cls: 'warn'},
    sous_seuil: {lib: 'Sous un seuil', cls: 'bad'}
  };
  // Une réponse par couple période × machine, gardée le temps de la page :
  // le rendu global de MyProd reconstruit l'onglet à chaque `set()`, il ne
  // doit pas relancer un calcul de plusieurs secondes à chaque fois.
  var cache = {};
  var enCours = {};
  var forcer = {};
  var relance = null;

  // Pas d'axe « rond » pour au plus `n` graduations, quelle que soit l'étendue.
  function pasNet(etendue, n) {
    var brut = Math.max(etendue, 1e-9) / (n || 6), mag = Math.pow(10, Math.floor(Math.log10(brut)));
    var r = brut / mag;
    return (r < 1.5 ? 1 : r < 3 ? 2 : r < 7 ? 5 : 10) * mag;
  }
  // Quantile simple : borne les axes sur le gros des dossiers, un seul
  // dossier aberrant ne doit pas écraser tous les autres.
  function quantile(vals, q) {
    if (!vals.length) return null;
    var v = vals.slice().sort(function (a, b) { return a - b; });
    return v[Math.min(v.length - 1, Math.max(0, Math.round(q * (v.length - 1))))];
  }

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = String(txt);
    return e;
  }
  function svg(tag, attrs) {
    var e = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    return e;
  }
  function nb(v, dec) {
    if (v === null || v === undefined || v === '' || !isFinite(Number(v))) return '—';
    return Number(v).toLocaleString('fr-FR', {minimumFractionDigits: dec || 0, maximumFractionDigits: dec || 0});
  }
  function signe(v, dec) {
    var n = Number(v);
    return (n > 0 ? '+' : n < 0 ? '−' : '') + nb(Math.abs(n), dec);
  }
  function api(path) {
    var core = window.__prodCore;
    if (core && typeof core.api === 'function') return core.api(path);
    return fetch(path, {credentials: 'same-origin'}).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  }
  // Infobulle instantanée partagée avec la fiche (mysifa_rent_fiche.js).
  function bulle(cible, texte) {
    var F = window.MySifaRentFiche;
    if (F && F.infobulle) F.infobulle(cible, texte); else if (cible) cible.title = typeof texte === 'string' ? texte : (texte.titre || '');
    return cible;
  }
  function nbDossiers(l) {
    var hors = (l.hors_calcul || []).length;
    if (hors) return l.nb_dossiers + ' dossier' + (l.nb_dossiers > 1 ? 's' : '') + ' sur ' + (l.nb_dossiers + hors);
    return l.nb_dossiers > 1 ? l.nb_dossiers + ' dossiers' : '';
  }
  // Un écran vide dit pourquoi : rien de produit, ou rien encore de jugeable.
  function vide(d) {
    var c = d.comptes || {};
    var n = (d.dossiers || []).length;
    if (!n) return 'Aucune commande terminée à mesurer sur cette période.' + nonMesures(d);
    var morceaux = [];
    if (c.attente) morceaux.push(nb(c.attente) + ' en attente de facture, de déstockage ou de fin de production');
    if (c.a_verifier) morceaux.push(nb(c.a_verifier) + ' à vérifier');
    return nb(n) + ' commande' + (n > 1 ? 's' : '') + ' sur la période, aucune complète'
      + (morceaux.length ? ' : ' + morceaux.join(', ') + '.' : '.');
  }
  // Terminés, mais sans devis fiable ni de quoi calculer le réel : dits, pas listés.
  function nonMesures(d) {
    var n = (d.comptes || {}).non_mesures || 0;
    return n ? ' ' + nb(n) + ' dossier' + (n > 1 ? 's terminés ne sont pas affichés' : ' terminé n\'est pas affiché')
      + ' : il manque la matière déstockée ou le prix de vente pour calculer leur résultat réel.' : '';
  }
  // Une commande à qui il ne manque que la facture se dessine en plus clair, au
  // prix du devis ou de la commande. Les chiffres de tête l'ignorent.
  var ESTIME = 'Prix estimé, facture à venir';
  function dessinee(l) { return l.etat === 'complet' || l.prix_attendu; }
  function nbEstimees(d) { return (d.dossiers || []).filter(function (l) { return l.prix_attendu; }).length; }
  function plusEstimees(n) { return '+ ' + nb(n) + ' à prix estimé'; }

  // ── Réel ou comparaison au devis ───────────────────────────────────
  function compare(o) { return o.mode === 'comparaison'; }
  // Mode comparaison : les seules commandes au devis fiable, comptes compris.
  // Un devis d'une tout autre quantité n'est pas un repère : Réel seulement.
  function comparables(d) {
    var ls = (d.dossiers || []).filter(function (l) { return l.devis_etat === 'ok' && !l.devis_eloigne; });
    function n(e) { return ls.filter(function (l) { return l.etat === e; }).length; }
    return Object.assign({}, d, {dossiers: ls, comptes: Object.assign({}, d.comptes, {
      attente: n('provisoire'), a_verifier: n('a_verifier'), non_mesures: 0})});
  }
  function choixMode(d, o) {
    var z = el('div', 'rt-modes'), g = z.appendChild(el('div', 'rt-chips'));
    g.setAttribute('role', 'group');
    g.setAttribute('aria-label', 'Lecture');
    [['reel', 'Réel'], ['comparaison', 'Comparaison au devis']].forEach(function (x) {
      var c = g.appendChild(el('button', 'rt-chip', x[1]));
      c.type = 'button';
      c.setAttribute('aria-pressed', String((compare(o) ? 'comparaison' : 'reel') === x[0]));
      // Tri et filtre d'écart n'existent que dans un mode : ils ne suivent pas.
      c.addEventListener('click', function () { o.surFiltre({mode: x[0], tri: 'date', ecart: ''}); });
    });
    if (d) {
      var t = (d.dossiers || []).length, k = comparables(d).dossiers.length;
      z.appendChild(el('span', 'rt-mode-note', compare(o)
        ? nb(k) + ' commande' + (k > 1 ? 's' : '') + ' sur ' + nb(t) + ' : celles dont le devis est validé, au bon prix et d\'une quantité proche.'
        : nb(t) + ' commande' + (t > 1 ? 's' : '') + ', avec ou sans devis : prix, coûts et temps réels.'));
    }
    var F = window.MySifaRentFiche;
    if (F && F.interrupteurCalage) z.appendChild(F.interrupteurCalage(o.calage !== 'mesure', function (c) { o.surFiltre({calage: c}); }));
    return z;
  }
  function cle(o) { return (o.periode || 'ouvres7') + '|' + (o.machine || '') + '|' + (o.calage || 'reparti'); }
  function position(f, seuil) {
    if (!f) return 'neutre';
    return f.bas >= seuil ? 'ok' : (f.haut < seuil ? 'bad' : 'warn');
  }

  // ── Barre d'outils ─────────────────────────────────────────────────
  function barre(d, o) {
    var b = el('div', 'rt-outils');
    var gp = el('div', 'rt-chips');
    gp.setAttribute('role', 'group');
    gp.setAttribute('aria-label', 'Période');
    PERIODES.forEach(function (p) {
      var c = el('button', 'rt-chip', p[1]);
      c.type = 'button';
      c.setAttribute('aria-pressed', String((o.periode || 'ouvres7') === p[0]));
      c.addEventListener('click', function () { o.surFiltre({periode: p[0]}); });
      gp.appendChild(c);
    });
    b.appendChild(gp);
    var machines = (d && d.machines) || [];
    if (machines.length > 1) {
      var gm = el('div', 'rt-chips');
      gm.setAttribute('role', 'group');
      gm.setAttribute('aria-label', 'Machine');
      [''].concat(machines).forEach(function (m) {
        var c = el('button', 'rt-chip', m || 'Toutes machines');
        c.type = 'button';
        c.setAttribute('aria-pressed', String((o.machine || '') === m));
        c.addEventListener('click', function () { o.surFiltre({machine: m}); });
        gm.appendChild(c);
      });
      b.appendChild(gm);
    }
    var maj = el('button', 'rt-chip rt-rafraichir', 'Recalculer');
    maj.type = 'button';
    bulle(maj, {titre: 'Recalculer', note: 'Relit saisies, déstockages et factures.'});
    maj.addEventListener('click', function () { delete cache[cle(o)]; forcer[cle(o)] = true; o.surFiltre({}); });
    b.appendChild(maj);
    return b;
  }

  // ── Les deux chiffres de la période (bloc capturable) ──────────────
  /* Marge brute PONDÉRÉE et coût horaire MÉDIAN des dossiers complets, chacun
     coloré selon son seuil, avec l'écart au devisé. Le détail (seuil, devisé,
     nombre de dossiers) est en infobulle. Les comptes de verdicts restent
     portés par le bloc pour les widgets d'accueil déjà posés. */
  function compteurs(d, o) {
    var c = d.comptes || {};
    var S = d.seuils || {};
    var row = el('div', 'rt-kpis rt-kpis-forts');
    row.setAttribute('data-bloc', 'prod.rentabilite.verdicts');
    row.setAttribute('data-bloc-valeur-marge', d.mb_pct_pondere == null ? '' : String(Math.round(d.mb_pct_pondere * 10) / 10));
    row.setAttribute('data-bloc-valeur-cout-horaire', d.cout_horaire_median == null ? '' : String(Math.round(d.cout_horaire_median)));
    row.setAttribute('data-bloc-valeur-reussis', String(c.reussi || 0));
    row.setAttribute('data-bloc-valeur-limite', String(c.limite || 0));
    row.setAttribute('data-bloc-valeur-sous-seuil', String(c.sous_seuil || 0));
    row.setAttribute('data-bloc-valeur-attente', String(c.attente || 0));
    function tuile(k, v, unite, seuil, devis, e, dec, uniteEcart, note) {
      // En comparaison, le réel des mêmes commandes que le devisé.
      if (compare(o)) v = devis != null && e != null ? devis + e : null;
      var etat = v == null ? '' : (v >= seuil ? 'rt-ok' : 'rt-bad');
      var t = el('div', 'rt-kpi rt-kpi-fort ' + etat);
      t.appendChild(el('span', 'rt-kpi-k', k));
      var ligne = el('div', 'rt-kpi-ligne');
      var val = el('span', 'rt-kpi-v', v == null ? '—' : nb(v, dec));
      if (v != null) val.appendChild(el('small', 'rt-kpi-u', unite));
      ligne.appendChild(val);
      // L'écart porte sur les seules commandes qui ont un devis fiable.
      if (compare(o) && v != null && e != null) {
        ligne.appendChild(el('span', 'rt-kpi-ecart ' + (e >= 0 ? 'rt-ecart-ok' : 'rt-ecart-bad'),
          signe(e, dec) + ' ' + uniteEcart + ' vs devis'));
      }
      t.appendChild(ligne);
      bulle(t, {titre: k, note: note,
        lignes: [['Seuil', nb(seuil) + ' ' + unite], ['Devisé', compare(o) && devis != null ? nb(devis, dec) + ' ' + unite : ''],
                 compare(o) ? ['Comparées à leur devis', nb(c.compares)] : ['Commandes complètes', nb(c.complets)]]});
      row.appendChild(t);
    }
    tuile('Marge brute', d.mb_pct_pondere, '%', S.mb_pct, d.devis_mb_pct_pondere, d.ecart_mb_pondere, 1, 'pt',
      'Somme des marges ÷ somme des prix de vente des commandes complètes : une grosse commande pèse plus.');
    tuile('Marge par heure machine (médiane)', d.cout_horaire_median, '€/h', S.cout_horaire, d.devis_cout_horaire_median, d.ecart_cout_horaire_median, 0, '€/h',
      'Marge brute par heure machine de la commande complète du milieu.');
    return row;
  }

  // Les montants derrière les deux pourcentages, sur les mêmes commandes.
  function totaux(d, o) {
    var t = d.totaux || {}, c = d.comptes || {}, z = el('div', 'rt-totaux'), ne = nbEstimees(d);
    function mention(s) {
      if (ne) bulle(s.appendChild(el('span', 'rt-plus-est', ' ' + plusEstimees(ne))), {titre: ESTIME,
        note: 'Visibles en plus clair dans les graphiques, au prix du devis ou de la commande. Elles n\'entrent pas dans les chiffres ci-dessus.'});
      return z;
    }
    if (compare(o)) {
      var k = d.comparaison || {};
      if (!c.compares) return ne ? mention(z.appendChild(el('span', '', 'Aucune commande complète'))) : null;
      [['Vendu', 'prix_vente', ' €'], ['Marge', 'marge_brute', ' €'], ['Heures machine', 'heures', ' h']].forEach(function (x) {
        var s = z.appendChild(el('span', '', x[0] + ' '));
        s.appendChild(el('b', '', nb(k[x[1]]) + x[2]));
        s.appendChild(document.createTextNode(' pour ' + nb(k['devis_' + x[1]]) + x[2] + ' prévus'));
      });
      var cc = z.appendChild(el('span', '', 'Commandes comparées '));
      cc.appendChild(el('b', '', nb(c.compares)));
      return mention(cc);
    }
    if (!c.complets) return ne ? mention(z.appendChild(el('span', '', 'Aucune commande complète'))) : null;
    [['Vendu', nb(t.prix_vente) + ' €'], ['Marge dégagée', nb(t.marge_brute) + ' €'], ['Heures machine', nb(t.heures) + ' h'],
     ['Commandes complètes', nb(c.complets)]].forEach(function (x) {
      var s = z.appendChild(el('span', '', x[0] + ' '));
      s.appendChild(el('b', '', x[1]));
    });
    return mention(z.lastChild);
  }

  // ── Nuage MB % × coût horaire ──────────────────────────────────────
  function nuage(d, o) {
    var carte = el('div', 'rt-carte');
    var tete = el('div', 'rt-carte-tete');
    tete.appendChild(el('b', '', 'Marge brute et marge par heure machine, par commande'));
    var leg = el('div', 'rt-legende');
    [['ok', 'Réussi'], ['warn', 'À la limite'], ['bad', 'Sous un seuil']].concat(compare(o) ? [['devis', 'Devis']] : [], nbEstimees(d) ? [['est', ESTIME]] : [])
      .forEach(function (x) {
        var s = el('span', 'rt-leg');
        s.appendChild(el('i', 'rt-pt rt-pt-' + x[0]));
        s.appendChild(document.createTextNode(x[1]));
        leg.appendChild(s);
      });
    tete.appendChild(leg);
    carte.appendChild(tete);

    // Les commandes COMPLÈTES, et en plus clair celles à qui il ne manque que
    // la facture. Les autres provisoires et les résultats douteux brouilleraient
    // le nuage ; ils restent dans la liste, avec ce qui leur manque.
    var pts = (d.dossiers || []).filter(function (l) { return l.mb_pct && l.cout_horaire && dessinee(l); })
      .sort(function (a, b) { return (b.prix_attendu ? 1 : 0) - (a.prix_attendu ? 1 : 0); });
    var S = d.seuils || {mb_pct: 40, cout_horaire: 325};
    if (!pts.length) {
      carte.appendChild(el('div', 'rt-vide', vide(d)));
      return carte;
    }
    // Axes calés sur le gros des dossiers (5e – 95e centile, seuils compris) ;
    // un point au-delà est épinglé au bord, sa vraie valeur au survol.
    var px = pts.map(function (l) { return l.cout_horaire.probable; });
    var py = pts.map(function (l) { return l.mb_pct.probable; });
    var xa = [S.cout_horaire, quantile(px, 0.05), quantile(px, 0.95)];
    var ya = [S.mb_pct, quantile(py, 0.05), quantile(py, 0.95)];
    var x0 = Math.max(0, Math.min.apply(null, xa) * 0.8), x1 = Math.max.apply(null, xa) * 1.2;
    var y0 = Math.min.apply(null, ya) - 5, y1 = Math.max.apply(null, ya) + 5;
    var pasX = pasNet(x1 - x0, 6), pasY = pasNet(y1 - y0, 6);
    x0 = Math.floor(x0 / pasX) * pasX; x1 = Math.ceil(x1 / pasX) * pasX;
    y0 = Math.floor(y0 / pasY) * pasY; y1 = Math.ceil(y1 / pasY) * pasY;
    var L = 72, R = 624, T = 16, B = 352;
    var X = function (v) { return L + (Math.max(x0, Math.min(x1, v)) - x0) / (x1 - x0) * (R - L); };
    var Y = function (v) { return B - (Math.max(y0, Math.min(y1, v)) - y0) / (y1 - y0) * (B - T); };
    var s = svg('svg', {viewBox: '0 0 640 396', 'class': 'rt-nuage', role: 'img',
      'aria-label': pts.length + ' commandes placées selon leur marge brute et leur marge par heure machine'});
    s.appendChild(svg('rect', {x: X(S.cout_horaire), y: T, width: R - X(S.cout_horaire),
      height: Math.max(0, Y(S.mb_pct) - T), 'class': 'rt-zone-ok'}));
    var tz = svg('text', {x: R - 6, y: T + 16, 'text-anchor': 'end', 'class': 'rt-zone-lib'});
    tz.textContent = 'Réussi';
    s.appendChild(tz);
    for (var vx = x0; vx <= x1 + 1e-9; vx += pasX) {
      s.appendChild(svg('line', {x1: X(vx), x2: X(vx), y1: T, y2: B, 'class': 'rt-grille'}));
      var tx = svg('text', {x: X(vx), y: B + 16, 'text-anchor': 'middle', 'class': 'rt-axe'});
      tx.textContent = nb(vx);
      s.appendChild(tx);
    }
    for (var vy = y0; vy <= y1 + 1e-9; vy += pasY) {
      s.appendChild(svg('line', {x1: L, x2: R, y1: Y(vy), y2: Y(vy), 'class': 'rt-grille'}));
      var ty = svg('text', {x: L - 8, y: Y(vy) + 4, 'text-anchor': 'end', 'class': 'rt-axe'});
      ty.textContent = nb(vy) + ' %';
      s.appendChild(ty);
    }
    s.appendChild(svg('line', {x1: X(S.cout_horaire), x2: X(S.cout_horaire), y1: T, y2: B, 'class': 'rt-seuil'}));
    s.appendChild(svg('line', {x1: L, x2: R, y1: Y(S.mb_pct), y2: Y(S.mb_pct), 'class': 'rt-seuil'}));
    var ls = svg('text', {x: X(S.cout_horaire) + 5, y: B - 6, 'class': 'rt-seuil-lib'});
    ls.textContent = nb(S.cout_horaire) + ' €/h';
    s.appendChild(ls);
    var lm = svg('text', {x: R - 4, y: Y(S.mb_pct) - 5, 'text-anchor': 'end', 'class': 'rt-seuil-lib'});
    lm.textContent = nb(S.mb_pct) + ' %';
    s.appendChild(lm);
    var ax = svg('text', {x: (L + R) / 2, y: B + 38, 'text-anchor': 'middle', 'class': 'rt-axe-titre'});
    ax.textContent = 'Marge par heure machine, réelle (€/h)';
    s.appendChild(ax);
    var ay = svg('text', {x: 13, y: (T + B) / 2, 'text-anchor': 'middle', 'class': 'rt-axe-titre',
      transform: 'rotate(-90 13 ' + ((T + B) / 2) + ')'});
    ay.textContent = 'Marge brute réelle';
    s.appendChild(ay);

    pts.forEach(function (l) {
      var v = (l.verdict || {}).global, cls = (VERDICT[v] || {cls: 'neutre'}).cls;
      var cx = X(l.cout_horaire.probable), cy = Y(l.mb_pct.probable);
      var g = svg('g', {'class': 'rt-point', tabindex: '0',
        role: 'button', 'aria-label': (l.client || '') + ' ' + (l.reference || '')});
      var vd = VERDICT[v];
      bulle(g, {titre: l.client || '(client non renseigné)',
        sous: [l.reference, nbDossiers(l), l.machine].filter(Boolean).join(' · '),
        etat: (vd ? vd.lib : '') + (l.prix_attendu ? ' · prix estimé' : ''),
        ton: {ok: 'vert', warn: 'orange', bad: 'rouge'}[cls] || 'inconnu',
        lignes: [['Marge brute', nb(l.mb_pct.bas, 1) + ' – ' + nb(l.mb_pct.haut, 1) + ' %'],
                 ['Marge devisée', compare(o) && l.devis_mb_pct != null ? nb(l.devis_mb_pct, 1) + ' %' : ''],
                 ['Marge par heure', nb(l.cout_horaire.bas) + ' – ' + nb(l.cout_horaire.haut) + ' €/h'],
                 ['Marge par heure devisée', compare(o) && l.devis_cout_horaire != null ? nb(l.devis_cout_horaire) + ' €/h' : '']]});
      if (compare(o) && !l.devis_eloigne && l.devis_cout_horaire != null && l.devis_mb_pct != null) {
        var dx = X(l.devis_cout_horaire), dy = Y(l.devis_mb_pct);
        g.appendChild(svg('line', {x1: dx, y1: dy, x2: cx, y2: cy, 'class': 'rt-lien-devis'}));
        g.appendChild(svg('circle', {cx: dx, cy: dy, r: 4.5, 'class': 'rt-devis'}));
      }
      g.appendChild(svg('line', {x1: X(l.cout_horaire.bas), x2: X(l.cout_horaire.haut), y1: cy, y2: cy,
        'class': 'rt-err rt-c-' + cls}));
      g.appendChild(svg('line', {x1: cx, x2: cx, y1: Y(l.mb_pct.bas), y2: Y(l.mb_pct.haut),
        'class': 'rt-err rt-c-' + cls}));
      var dehors = l.cout_horaire.probable > x1 || l.cout_horaire.probable < x0
        || l.mb_pct.probable > y1 || l.mb_pct.probable < y0;
      g.appendChild(svg('circle', {cx: cx, cy: cy, r: 7,
        'class': 'rt-pt-svg rt-f-' + cls + (l.prix_attendu ? ' rt-est' : '') + (dehors ? ' rt-hors-axe' : '')}));
      var go = function () { o.ouvrir(l.planning_entry_id); };
      g.addEventListener('click', go);
      g.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
      s.appendChild(g);
    });
    carte.appendChild(s);
    return carte;
  }

  // ── Où vont le prix et le temps, sur la période (mode Réel) ────────
  function repartitionCarte(d, o) {
    var carte = el('div', 'rt-carte'), R = window.MySifaRentRepartition;
    // Une barre additionne tout : la carte dit combien de prix sont estimés.
    function base(x) {
      if (!x || !x.estimees) return;
      var n = x.commandes - x.estimees;
      carte.appendChild(el('div', 'rt-base', nb(n) + ' commande' + (n > 1 ? 's' : '') + ' complète' + (n > 1 ? 's' : '') + ' ' + plusEstimees(x.estimees)));
    }
    if (compare(o)) {
      var k = d.comparaison || {}, duo = R && k.commandes && R.dessiner(k.reel, {devis: k.devis});
      if (!duo) { carte.appendChild(el('div', 'rt-vide', 'Aucune commande complète à comparer à son devis.')); return carte; }
      carte.appendChild(duo);
      base(k);
      return bulle(carte, {titre: 'Prévu contre réel', note: 'Barre grise : le devis, ramené à la quantité produite. '
        + 'Barre de couleur : le réel, en rouge quand il est moins bon que prévu. Un devis ne prévoit pas d\'arrêts.'});
    }
    var w = R && R.dessiner(d.repartition, {seuil: (d.seuils || {}).mb_pct});
    if (!w) { carte.appendChild(el('div', 'rt-vide', vide(d))); return carte; }
    carte.appendChild(w);
    base(d.repartition);
    return bulle(carte, {titre: 'Commandes de la période', note: 'Coûts et marge en part du prix de vente ; '
      + 'temps en part des heures machine. « Estimé » : au moins une commande n\'a pas ce poste mesuré, il est pris à sa part habituelle du prix.'});
  }

  // ── Une barre par commande, depuis le seuil ────────────────────────
  /* Remplace le regroupement par jour, semaine ou mois (29/12/2026) : on n'y
     retrouvait pas les dossiers. Ici une commande = une barre, à intervalle
     régulier, de la plus ancienne à la plus récente. Un seul critère à la fois,
     et la couleur ne parle que de lui : vers le haut l'objectif est atteint.
     Couleur pleine : résultat définitif. Couleur claire : à confirmer (facture
     à venir, provisoire, à vérifier), la raison se lit au survol. */
  var CRITERES = [['marge', 'Marge brute'], ['horaire', 'Marge par heure']];
  function fiabilite(l) {
    if (l.prix_attendu) return 'est';
    if (l.etat === 'complet') return 'plein';
    return l.resultat_sur ? 'imprecis' : 'doute';
  }
  // Ce qui empêche de juger une commande, en clair.
  function motif(l) {
    if (l.etat === 'a_verifier') return (l.raisons || []).join(' ') || 'Résultat incertain.';
    if (l.etat === 'provisoire' && !l.prix_attendu) return l.manque && l.manque.length ? 'Il manque : ' + l.manque.join(', ') + '.' : 'Marché partiellement facturé.';
    return '';
  }
  function parCommande(d, o) {
    var horaire = o.courbe === 'horaire', cleV = horaire ? 'cout_horaire' : 'mb_pct', cleD = 'devis_' + cleV;
    var S = d.seuils || {mb_pct: 40, cout_horaire: 325}, seuil = S[cleV], unite = horaire ? '€/h' : '%';
    var carte = el('div', 'rt-carte rt-temps'), tete = carte.appendChild(el('div', 'rt-carte-tete'));
    tete.appendChild(el('b', '', (horaire ? 'Marge par heure' : 'Marge brute') + ' de chaque commande, par rapport au seuil de ' + nb(seuil) + ' ' + unite));
    var grp = tete.appendChild(el('div', 'rt-chips'));
    grp.setAttribute('role', 'group');
    grp.setAttribute('aria-label', 'Critère');
    CRITERES.forEach(function (x) {
      var c = grp.appendChild(el('button', 'rt-chip rt-chip-petit', x[1]));
      c.type = 'button';
      c.setAttribute('aria-pressed', String((horaire ? 'horaire' : 'marge') === x[0]));
      c.addEventListener('click', function () { o.surFiltre({courbe: x[0]}); });
    });
    var ls = (d.dossiers || []).filter(function (l) { return l.date; }).sort(plusRecent).reverse();
    if (!ls.length) {
      carte.appendChild(el('div', 'rt-vide', 'Aucune commande datée sur cette période.'));
      return carte;
    }
    var devis = function (l) { return compare(o) && !l.devis_eloigne && l[cleD] != null ? Number(l[cleD]) : null; };
    var leg = carte.appendChild(el('div', 'rt-legende'));
    [['plein', 'Résultat définitif'], ['est', 'À confirmer']]
      .concat(ls.some(function (l) { return devis(l) != null; }) ? [['devis', 'Prévu au devis']] : []).forEach(function (x) {
        var sp = leg.appendChild(el('span', 'rt-leg'));
        sp.appendChild(el('i', 'rt-pt ' + (x[0] === 'devis' ? '' : 'rt-pt-carre ') + 'rt-pt-' + x[0]));
        sp.appendChild(document.createTextNode(x[1]));
      });

    // Axe calé sur les commandes fiables : un résultat aberrant (−123 %) est
    // coupé au bord avec une flèche au lieu d'écraser toutes les autres.
    var vals = [];
    ls.forEach(function (l) {
      if (l[cleV] && fiabilite(l) !== 'doute') vals.push(l[cleV].probable);
      if (devis(l) != null) vals.push(devis(l));
    });
    var marge = horaire ? 100 : 10;
    var lo = Math.min(seuil - marge, vals.length ? quantile(vals, 0.03) : seuil), hi = Math.max(seuil + marge, vals.length ? quantile(vals, 0.97) : seuil);
    var pasY = pasNet(hi - lo, 5);
    lo = Math.floor(lo / pasY) * pasY; hi = Math.ceil(hi / pasY) * pasY;
    // Chaque commande garde la place de son nom : au-delà, le dessin s'élargit
    // et défile au lieu de se serrer.
    var n = ls.length, L = 90, W = Math.max(1200, L + 82 + n * 44), R = W - 82, T = 38, B = 358;
    var pas = (R - L) / n, bw = Math.min(34, pas * 0.6), aPlat = pas >= 125, H = B + (aPlat ? 66 : 150);
    var X = function (i) { return L + pas * i + pas / 2; };
    var Y = function (v) { return B - (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo) * (B - T); };
    var s = svg('svg', {viewBox: '0 0 ' + W + ' ' + H, 'class': 'rt-temps-svg', role: 'group',
      'aria-label': nb(n) + ' commandes de la plus ancienne à la plus récente, ' + (horaire ? 'marge par heure' : 'marge brute') + ' par rapport au seuil de ' + nb(seuil) + ' ' + unite});
    for (var g = lo; g <= hi + pasY / 100; g += pasY) {
      s.appendChild(svg('line', {x1: L, x2: R, y1: Y(g), y2: Y(g), 'class': 'rt-grille'}));
      var tg = s.appendChild(svg('text', {x: L - 8, y: Y(g) + 4, 'text-anchor': 'end', 'class': 'rt-axe'}));
      tg.textContent = nb(g) + (horaire ? '' : ' %');
    }

    var court = function (v, max) { v = String(v || ''); return v.length > max ? v.slice(0, max - 1).trim() + '…' : v; };
    ls.forEach(function (l, i) {
      var x = X(i), f = l[cleV], fi = fiabilite(l), y0 = Y(seuil), dv = devis(l);
      // Toute la colonne et le nom répondent à la souris.
      var g = s.appendChild(svg('g', {'class': 'rt-temps-cmd'}));
      g.appendChild(svg('rect', {x: L + pas * i, y: T - 32, width: pas, height: B - T + 58, rx: 6, 'class': 'rt-temps-zone'}));
      var texte = function (cls, tx, ty, dit, ancre, tourne) {
        var e = g.appendChild(svg('text', {x: tx, y: ty, 'text-anchor': ancre || 'middle', 'class': cls}));
        if (tourne) e.setAttribute('transform', 'rotate(-42 ' + tx + ' ' + ty + ')');
        e.textContent = dit;
      };
      var etat = l.etat === 'a_verifier' ? 'À vérifier' + (fi === 'imprecis' ? ' · même résultat avec le compteur ou MyStock' : '')
        : fi === 'doute' ? 'Provisoire' : ((VERDICT[(l.verdict || {}).global] || {}).lib || '') + (fi === 'est' ? ' · prix estimé' : '');
      function val(k, dec, u) {
        var m = l[k];
        return !m ? '' : nb(m.probable, dec) + ' ' + u + (Math.round(m.haut - m.bas) > 0 ? ' (' + nb(m.bas, dec) + ' à ' + nb(m.haut, dec) + ')' : '');
      }
      bulle(g, {titre: l.client || '(client non renseigné)', sous: [l.reference, nbDossiers(l), l.machine, jour(l.date)].filter(Boolean).join(' · '),
        etat: etat, ton: {ok: 'vert', warn: 'orange', bad: 'rouge'}[(VERDICT[fi === 'doute' ? '' : (l.verdict || {}).global] || {}).cls] || 'inconnu',
        lignes: [['Marge brute', val('mb_pct', 1, '%')],
          ['Marge brute prévue', compare(o) && !l.devis_eloigne && l.devis_mb_pct != null ? nb(l.devis_mb_pct, 1) + ' %' : ''],
          ['Marge par heure', val('cout_horaire', 0, '€/h')],
          ['Marge par heure prévue', compare(o) && !l.devis_eloigne && l.devis_cout_horaire != null ? nb(l.devis_cout_horaire) + ' €/h' : ''],
          ['Marge dégagée', l.marge_brute != null ? nb(l.marge_brute) + ' €' : '']],
        note: motif(l) ? motif(l) + ' Hors totaux.' : 'Cliquer pour ouvrir la commande.'});
      activer(g, 'Ouvrir ' + (l.client || '') + ' ' + (l.reference || '') + ' : ' + etat + (f ? ', ' + nb(f.probable, horaire ? 0 : 1) + ' ' + unite : ''),
        function () { o.ouvrir(l.planning_entry_id); });
      if (f) {
        var v = f.probable, y = Y(v), haut = v >= seuil, clair = fi === 'est' || fi === 'doute';
        g.appendChild(svg('rect', {x: x - bw / 2, y: Math.min(y, y0), width: bw, height: Math.max(2, Math.abs(y - y0)), rx: 2,
          'class': 'rt-f-' + (haut ? 'ok' : 'bad') + (clair ? ' rt-est' : '')}));
        var coupee = v < lo || v > hi;
        if (coupee) {
          var yb = haut ? T - 1 : B + 1, k = haut ? -9 : 9;
          g.appendChild(svg('path', {d: 'M' + (x - 7) + ' ' + yb + 'L' + (x + 7) + ' ' + yb + 'L' + x + ' ' + (yb + k) + 'Z', 'class': 'rt-coupe'}));
        }
        // La valeur au bout de la barre, à l'écart du rond du devis ; sous un
        // bas de graphique, elle passe de l'autre côté du seuil.
        var yv = haut ? y - (coupee ? 14 : 6) : y + 16, yd = dv != null ? Y(dv) : null;
        if (yd != null && Math.abs(yd - (yv - 5)) < 13) yv = haut ? yd - 9 : yd + 19;
        if (!haut && yv > B - 2) yv = yd != null && yd < y0 && y0 - yd < 28 ? yd - 9 : y0 - 7;
        texte('rt-temps-val', x, yv, nb(v, horaire ? 0 : 1));
      } else {
        g.appendChild(svg('circle', {cx: x, cy: y0, r: 5, 'class': 'rt-f-verif'}));
      }
      if (dv != null) g.appendChild(svg('circle', {cx: x, cy: Y(dv), r: 5, 'class': 'rt-devis'}));
      // Une date par jour, sous la première commande de ce jour.
      if (!i || ls[i - 1].date !== l.date) {
        g.appendChild(svg('line', {x1: L + pas * i, x2: L + pas * i, y1: B, y2: B + 24, 'class': 'rt-grille'}));
        texte('rt-axe', x, B + 23, l.date.slice(8, 10) + '/' + l.date.slice(5, 7));
      }
      var client = l.client || '(client non renseigné)', max = aPlat ? Math.floor(pas / 8) : 18;
      if (aPlat) {
        texte('rt-temps-nom', x, B + 42, court(client, max));
        texte('rt-temps-ref', x, B + 58, court(l.reference, max));
      } else {
        texte('rt-temps-nom', x + 2, B + 42, court(client, max), 'end', true);
        texte('rt-temps-ref', x + 12, B + 52, court(l.reference, max), 'end', true);
      }
    });
    s.appendChild(svg('line', {x1: L, x2: R, y1: Y(seuil), y2: Y(seuil), 'class': 'rt-seuil'}));
    var ts = s.appendChild(svg('text', {x: R + 8, y: Y(seuil) + 5, 'class': 'rt-seuil-lib'}));
    ts.textContent = nb(seuil) + ' ' + unite;
    // Sur téléphone, le dessin défile : il s'ouvre sur les plus récentes.
    var cadre = carte.appendChild(el('div', 'rt-defile'));
    cadre.appendChild(s);
    if (W > 1200) s.style.minWidth = W + 'px';
    requestAnimationFrame(function () { cadre.scrollLeft = cadre.scrollWidth; });
    return carte;
  }
  // Un élément du dessin qui se clique, à la souris comme au clavier.
  function activer(e, nom, geste) {
    e.setAttribute('role', 'button');
    e.setAttribute('tabindex', '0');
    e.setAttribute('aria-label', nom);
    var go = function () { e.dispatchEvent(new Event('mouseleave')); geste(); };
    e.addEventListener('click', go);
    e.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); go(); } });
  }

  // ── Liste des dossiers ─────────────────────────────────────────────
  /* Comparaison : le prévu (gris) juste au-dessus du réel (couleur), depuis
     zéro et sur la même échelle, avec le même trait de seuil qu'en Réel.
     L'écart divergent d'avant ne montrait ni l'un ni l'autre (27/12/2026). */
  function mesure(nom, f, devis, seuil, maxi, unite, dec) {
    if (!f || devis == null) {
      var seule = mesureReelle(nom, f, seuil, maxi, unite, dec);
      seule.classList.add('rt-mes-seule');
      seule.appendChild(el('span', 'rt-mes-ecart', ''));
      return seule;
    }
    var w = el('div', 'rt-mes rt-mes-duo'), pos = position(f, seuil);
    w.appendChild(el('span', 'rt-mes-nom', nom));
    var v = w.appendChild(el('span', 'rt-duo-val'));
    v.appendChild(el('span', '', nb(devis, dec) + ' ' + unite));
    v.appendChild(el('span', 'rt-v-' + pos)).appendChild(el('b', '', nb(f.probable, dec) + ' ' + unite));
    var piste = w.appendChild(el('span', 'rt-duo'));
    piste.style.setProperty('--rt-seuil', seuil / maxi * 100 + '%');
    [['rt-n-prevu', Number(devis)], ['rt-n-' + pos, f.probable]].forEach(function (x) {
      piste.appendChild(el('span', 'rt-duo-piste')).appendChild(el('i', x[0])).style.width = Math.max(0, Math.min(1, x[1] / maxi)) * 100 + '%';
    });
    var e = Number(f.probable.toFixed(dec)) - Number(Number(devis).toFixed(dec)), dit = signe(e, dec) + ' ' + (unite === '%' ? 'pt' : unite);
    w.appendChild(el('span', 'rt-mes-ecart' + (e ? ' rt-e-' + (e < 0 ? 'bad' : 'ok') : ''), dit));
    bulle(w, {titre: nom, lignes: [['Prévu au devis', nb(devis, dec) + ' ' + unite],
                       ['Réel', nb(f.probable, dec) + ' ' + unite],
                       ['Fourchette', nb(f.bas, dec) + ' à ' + nb(f.haut, dec) + ' ' + unite],
                       ['Écart au devis', dit],
                       ['Seuil', nb(seuil, dec) + ' ' + unite]]});
    return w;
  }
  /* Mode Réel : la valeur, sa barre depuis zéro et le trait noir du seuil.
     La barre qui dépasse le trait est au-dessus du seuil, sans légende. */
  function mesureReelle(nom, f, seuil, maxi, unite, dec) {
    var w = el('div', 'rt-mes');
    w.appendChild(el('span', 'rt-mes-nom', nom));
    if (!f) { w.appendChild(el('span', 'rt-mes-reel rt-v-neutre', '—')); return w; }
    var pos = position(f, seuil);
    var v = w.appendChild(el('span', 'rt-mes-reel rt-v-' + pos));
    v.appendChild(el('b', '', nb(f.probable, dec) + ' ' + unite));
    if (f.haut - f.bas > 0.25 * Math.max(Math.abs(f.probable), seuil / 2)) v.appendChild(el('small', '', nb(f.bas) + ' à ' + nb(f.haut)));
    var piste = w.appendChild(el('span', 'rt-mes-piste rt-seuil-piste'));
    piste.style.setProperty('--rt-seuil', seuil / maxi * 100 + '%');
    piste.appendChild(el('i', 'rt-n-' + pos)).style.width = Math.max(0, Math.min(1, f.probable / maxi)) * 100 + '%';
    bulle(w, {titre: nom, lignes: [['Réel', nb(f.probable, dec) + ' ' + unite],
      ['Fourchette', nb(f.bas, dec) + ' à ' + nb(f.haut, dec) + ' ' + unite], ['Seuil', nb(seuil, dec) + ' ' + unite]]});
    return w;
  }
  function chiffres(l, tete) {
    var z = el('span', 'rt-chiffres'), R = window.MySifaRentRepartition;
    [['Vendu', l && l.prix_vente != null ? nb(l.prix_vente) + ' €' : '—'], ['Marge', l && l.marge_brute != null ? nb(l.marge_brute) + ' €' : '—'],
     ['Machine', l && l.heures && R ? R.heures(l.heures).replace(' min', ' mn') : '—']].forEach(function (x) {
      var c = z.appendChild(el('span', '', tete ? x[0] : null));
      if (!tete) { c.appendChild(el('small', '', x[0])); c.appendChild(document.createTextNode(x[1])); }
    });
    return z;
  }
  function enteteReelle(nom, seuil) {
    var w = el('div', 'rt-mes-tete'), t = w.appendChild(el('div', 'rt-mes-titre'));
    t.appendChild(el('b', '', nom));
    t.appendChild(el('span', '', 'seuil ' + seuil));
    return w;
  }
  function enteteMesure(nom, seuil) {
    var w = enteteReelle(nom, seuil), t = w.firstChild;
    [['prevu', 'Prévu'], ['reel', 'Réel']].forEach(function (x) {
      var k = t.appendChild(el('span', 'rt-cle-duo'));
      k.appendChild(el('i', 'rt-cle-' + x[0]));
      k.appendChild(document.createTextNode(x[1]));
    });
    return w;
  }

  // Tri de la liste. Par écart : les pires dérapages d'abord ; un résultat à
  // vérifier passe après, son écart ne veut encore rien dire.
  var TRIS = [['date', 'Plus récentes'], ['statut', 'À traiter'], ['ecart_marge', 'Écart de marge'], ['ecart_heure', 'Écart par heure']];
  var TRIS_REEL = [['date', 'Plus récentes'], ['statut', 'À traiter'], ['marge', 'Marge la plus basse'], ['heure', 'Marge par heure la plus basse']];
  // La fin au planning la plus récente d'abord ; à la même heure, le dernier
  // créneau créé.
  function plusRecent(a, b) {
    return String(b.fin || b.date || '').localeCompare(String(a.fin || a.date || '')) || b.planning_entry_id - a.planning_entry_id;
  }
  function jour(d) { return d ? d.slice(8, 10) + '/' + d.slice(5, 7) + '/' + d.slice(2, 4) : ''; }
  function ecartDevis(l, cle, cleDevis) {
    // Devis fait pour une tout autre quantité : son écart ne se classe pas.
    return !l.devis_eloigne && l[cle] && l[cleDevis] != null ? l[cle].probable - l[cleDevis] : null;
  }
  function trier(lignes, tri) {
    if (tri === 'date') return lignes.sort(plusRecent);
    if (tri === 'marge' || tri === 'heure') {
      var k = tri === 'marge' ? 'mb_pct' : 'cout_horaire', val = function (l) { return l[k] ? l[k].probable : 1e12; };
      return lignes.sort(function (a, b) { return (a.etat === 'a_verifier') - (b.etat === 'a_verifier') || val(a) - val(b); });
    }
    var c = tri === 'ecart_marge' ? ['mb_pct', 'devis_mb_pct'] : ['cout_horaire', 'devis_cout_horaire'];
    return lignes.sort(function (a, b) {
      var va = a.etat === 'a_verifier' ? 1 : 0, vb = b.etat === 'a_verifier' ? 1 : 0;
      if (va !== vb) return va - vb;
      var ea = ecartDevis(a, c[0], c[1]), eb = ecartDevis(b, c[0], c[1]);
      return (ea == null ? Infinity : ea) === (eb == null ? Infinity : eb) ? 0
        : (ea == null ? Infinity : ea) - (eb == null ? Infinity : eb);
    });
  }

  // ── Filtres de la liste ────────────────────────────────────────────
  // Texte cherché : gardé entre deux rendus, jamais dans l'adresse.
  var recherche = '';
  var ETATS = [['', 'Toutes'], ['reussi', 'Réussi'], ['limite', 'À la limite'], ['sous_seuil', 'Sous un seuil'],
               ['a_verifier', 'À vérifier'], ['provisoire', 'Provisoire']];
  function etatDe(l) { return l.etat === 'complet' ? (l.verdict || {}).global || '' : l.etat; }
  function garde(l, F, sauf) {
    if (sauf !== 'verdict' && F.verdict && etatDe(l) !== F.verdict) return false;
    if (F.client && (l.client || '') !== F.client) return false;
    if (F.ecart) {
      var e = ecartDevis(l, 'mb_pct', 'devis_mb_pct');
      if (e == null || (F.ecart === 'moins' ? e >= 0 : e < 0)) return false;
    }
    return true;
  }
  function plat(t) { return String(t || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, ''); }
  function correspond(l, q) {
    q = plat(q).trim();
    if (!q) return true;
    var texte = plat([l.client, l.reference, l.machine, l.format].concat((l.membres || []).concat(l.hors_calcul || []).map(function (m) { return m.reference; })).join(' '));
    return q.split(/\s+/).every(function (mot) { return texte.indexOf(mot) >= 0; });
  }
  function filtresListe(toutes, F, o, surRecherche) {
    var z = el('div', 'rt-filtres');
    var q = z.appendChild(el('input', 'rt-champ rt-recherche'));
    q.type = 'search'; q.id = 'rt-recherche'; q.value = recherche;
    q.placeholder = 'Rechercher (client, dossier, machine…)';
    q.setAttribute('aria-label', 'Rechercher une commande');
    q.addEventListener('input', function () { recherche = q.value; surRecherche(); });
    q.addEventListener('keydown', function (e) { if (e.key === 'Escape') { q.value = recherche = ''; surRecherche(); } });
    function menu(nom, options, valeur, cleF) {
      var m = z.appendChild(el('select', 'rt-champ' + (valeur ? ' rt-champ-actif' : '')));
      m.setAttribute('aria-label', nom);
      options.forEach(function (x) { var op = m.appendChild(el('option', '', x[1])); op.value = x[0]; });
      m.value = valeur;
      m.addEventListener('change', function () { var p = {}; p[cleF] = m.value; o.surFiltre(p); });
    }
    var noms = {};
    toutes.forEach(function (l) { if (l.client) noms[l.client] = (noms[l.client] || 0) + 1; });
    if (F.client && !noms[F.client]) noms[F.client] = 0;
    menu('Client', [['', 'Tous les clients']].concat(Object.keys(noms).sort(function (a, b) { return a.localeCompare(b, 'fr'); })
      .map(function (n) { return [n, n + ' (' + noms[n] + ')']; })), F.client, 'client');
    if (compare(o)) menu('Écart au devis', [['', 'Tous les écarts'], ['moins', 'Moins de marge que prévu'], ['plus', 'Marge prévue ou mieux']], F.ecart, 'ecart');
    var g = z.appendChild(el('div', 'rt-chips'));
    g.setAttribute('role', 'group');
    g.setAttribute('aria-label', 'Verdict');
    ETATS.forEach(function (x) {
      var n = toutes.filter(function (l) { return garde(l, F, 'verdict') && (!x[0] || etatDe(l) === x[0]); }).length;
      if (!n && x[0] && F.verdict !== x[0]) return;
      var c = g.appendChild(el('button', 'rt-chip rt-chip-petit', x[1] + ' (' + n + ')'));
      c.type = 'button';
      c.setAttribute('aria-pressed', String(F.verdict === x[0]));
      c.addEventListener('click', function () { o.surFiltre({verdict: x[0]}); });
    });
    if (F.verdict || F.client || F.ecart) {
      var rz = z.appendChild(el('button', 'rt-chip rt-chip-petit rt-effacer', 'Effacer les filtres'));
      rz.type = 'button';
      rz.addEventListener('click', function () { recherche = ''; o.surFiltre({verdict: '', client: '', ecart: ''}); });
    }
    return z;
  }

  function liste(d, o) {
    var carte = el('div', 'rt-carte');
    var enReel = !compare(o), tris = enReel ? TRIS_REEL : TRIS;
    var tri = tris.some(function (x) { return x[0] === o.tri; }) ? o.tri : 'date';
    var barre = carte.appendChild(el('div', 'rt-carte-tete'));
    bulle(barre.appendChild(el('b', '', 'Commandes')), {titre: 'Lire une ligne',
      note: enReel ? 'Prix vendu, marge et temps machine réels. La barre part de zéro ; le trait noir est le seuil. Elle le dépasse, en vert : l\'objectif est atteint ; elle s\'arrête avant, en rouge : non.'
        : 'Barre grise : le devis, ramené à la quantité produite. Barre de couleur : le réel. Le trait noir est le seuil. À droite, l\'écart entre les deux. Les dossiers d\'une même commande se comparent ensemble, sur la ligne de la commande.'});
    var choix = barre.appendChild(el('div', 'rt-chips'));
    choix.setAttribute('role', 'group');
    choix.setAttribute('aria-label', 'Trier les commandes');
    choix.appendChild(el('span', 'rt-tri-lib', 'Trier par'));
    tris.forEach(function (x) {
      var c = el('button', 'rt-chip rt-chip-petit', x[1]);
      c.type = 'button';
      c.setAttribute('aria-pressed', String(tri === x[0]));
      c.addEventListener('click', function () { o.surFiltre({tri: x[0]}); });
      choix.appendChild(c);
    });
    var toutes = d.dossiers || [];
    var F = {verdict: o.verdict || '', client: o.client || '', ecart: enReel ? '' : o.ecart || ''};
    var zoneFiltres = carte.appendChild(filtresListe(toutes, F, o, function () { peindre(); }));
    var lignes = toutes.filter(function (l) { return garde(l, F); });
    var rang = {sous_seuil: 0, limite: 1, reussi: 2};
    if (tri !== 'statut') trier(lignes, tri);
    else lignes.sort(function (a, b) {
      var ordre = {a_verifier: 0, complet: 1, provisoire: 2};
      var ca = ordre[a.etat] == null ? 3 : ordre[a.etat], cb = ordre[b.etat] == null ? 3 : ordre[b.etat];
      if (ca !== cb) return ca - cb;
      var ra = rang[(a.verdict || {}).global], rb = rang[(b.verdict || {}).global];
      ra = ra == null ? 3 : ra; rb = rb == null ? 3 : rb;
      if (ra !== rb) return ra - rb;
      return ((a.mb_pct || {}).bas || 0) - ((b.mb_pct || {}).bas || 0);
    });
    var S = d.seuils || {mb_pct: 40, cout_horaire: 325};
    var tete = el('div', 'rt-ligne rt-ligne-tete' + (enReel ? ' rt-ligne-reel' : ' rt-ligne-cmp'));
    var entete = enReel ? enteteReelle : enteteMesure;
    tete.appendChild(el('span', '', 'Commande'));
    if (enReel) tete.appendChild(chiffres(null, true));
    tete.appendChild(entete('Marge brute', nb(S.mb_pct) + ' %'));
    tete.appendChild(entete('Marge par heure', nb(S.cout_horaire) + ' €/h'));
    tete.appendChild(el('span', '', 'Verdict'));
    carte.appendChild(tete);
    if (!lignes.length) {
      carte.appendChild(el('div', 'rt-vide', toutes.length ? 'Aucune commande ne correspond à ces filtres.'
        : enReel ? 'Aucune commande terminée à mesurer sur cette période.' + nonMesures(d)
        : 'Aucune commande avec un devis validé et au bon prix sur cette période.'));
      if (!toutes.length) zoneFiltres.remove();
      return carte;
    }
    // L'échelle va jusqu'au gros des valeurs, prévues comprises, seuil toujours visible.
    function echelle(cle, seuil) {
      var v = lignes.filter(function (l) { return l[cle]; }).map(function (l) { return l[cle].probable; });
      if (!enReel) v = v.concat(lignes.map(function (l) { return l['devis_' + cle]; }).filter(function (x) { return x != null; }));
      return Math.max(quantile(v, 0.9) || 0, seuil * 1.6);
    }
    var maxR = {mb: echelle('mb_pct', S.mb_pct), eh: echelle('cout_horaire', S.cout_horaire)};
    function tag(l) {
      if (l.etat === 'complet') {
        var v = VERDICT[(l.verdict || {}).global];
        return el('span', 'rt-tag rt-tag-' + (v ? v.cls : 'neutre'), v ? v.lib : 'Non calculable');
      }
      if (l.etat === 'a_verifier') {
        return bulle(el('span', 'rt-tag rt-tag-bad', 'À vérifier'),
          (l.hors_norme && l.hors_norme.length)
            ? {titre: 'Résultat hors norme', note: l.hors_norme.join(', ')
              + ' : facture ou matière probablement rattachée au mauvais dossier.'}
            : {titre: 'Résultat incertain', note: (l.raisons || []).join(' ')});
      }
      if (l.etat === 'provisoire') {
        return bulle(el('span', 'rt-tag rt-tag-neutre', 'Provisoire'), {titre: 'Provisoire', note: l.prix_attendu
          ? 'Il ne manque que la facture. Affichée en plus clair dans les graphiques, au prix estimé : ' + VERDICT[l.verdict.global].lib.toLowerCase() + '.'
          : l.manque && l.manque.length ? 'Il manque : ' + l.manque.join(', ') : 'Marché partiellement facturé'});
      }
      return el('span', 'rt-tag rt-tag-neutre', 'Non mesurable');
    }
    function ligne(l, enfant) {
      var r = el('button', 'rt-ligne' + (enReel ? ' rt-ligne-reel' : ' rt-ligne-cmp') + (enfant ? ' rt-ligne-enfant' : ''));
      r.type = 'button';
      r.addEventListener('click', function () { o.ouvrir(l.planning_entry_id); });
      var qui = el('span', 'rt-qui');
      qui.appendChild(el('b', '', enfant ? (l.reference || '') : (l.client || '(client non renseigné)')));
      qui.appendChild(el('span', '', (enfant ? [l.machine, jour(l.date)] : [l.reference, nbDossiers(l), l.machine, jour(l.date)])
        .filter(Boolean).join(' · ')));
      if (!enReel && !enfant && l.modifies && l.modifies.length) {
        bulle(qui.appendChild(el('span', 'rt-modifie', 'modifié')),
          {titre: 'Changé par rapport au devis', note: l.modifies.join(', ')});
      }
      if ((l.hors_calcul || []).length) {
        var ns = l.hors_calcul.length;
        bulle(qui.appendChild(el('span', 'rt-modifie', 'commande incomplète')),
          {titre: 'Commande incomplète', note: ns + ' dossier' + (ns > 1 ? 's' : '') + ' impossible' + (ns > 1 ? 's' : '') + ' à mesurer : '
            + l.hors_calcul.map(function (m) { return m.reference; }).join(', ') + '. Leurs coûts, calage compris, ne sont pas comptés.'});
      }
      if (l.prix_estime) {
        bulle(qui.appendChild(el('span', 'rt-modifie', 'prix estimé')),
          {titre: 'Prix de vente estimé', note: l.prix_estime.surplus
            ? nb(l.prix_estime.surplus) + ' ex produits pour le stock, pas encore vendus, comptés au prix de la commande : '
              + String(l.prix_estime.prix_mille).replace('.', ',') + ' €/mille.'
            : 'Production pour le stock, sans facture à elle. '
              + String(l.prix_estime.prix_mille).replace('.', ',') + ' €/mille, prix facturé le '
              + l.prix_estime.date.split('-').reverse().join('/') + ' pour le même article.'});
      }
      r.appendChild(qui);
      if (enReel) {
        r.appendChild(chiffres(l));
        r.appendChild(mesureReelle('Marge brute', l.mb_pct, S.mb_pct, maxR.mb, '%', 1));
        r.appendChild(mesureReelle('Marge par heure', l.cout_horaire, S.cout_horaire, maxR.eh, '€/h', 0));
        r.appendChild(enfant ? el('span', 'rt-enfant-note', '') : tag(l));
        return r;
      }
      r.appendChild(mesure('Marge brute', l.mb_pct, enfant ? null : l.devis_mb_pct, S.mb_pct, maxR.mb, '%', 1));
      r.appendChild(mesure('Marge par heure', l.cout_horaire, enfant ? null : l.devis_cout_horaire, S.cout_horaire, maxR.eh, '€/h', 0));
      r.appendChild(enfant ? el('span', 'rt-enfant-note', '') : tag(l));
      return r;
    }
    // Un dossier de la commande qui n'entre pas dans le calcul : un clic ouvre
    // la fenêtre où son devis se valide.
    function ligneHorsCalcul(m) {
      var r = el('button', 'rt-ligne rt-ligne-enfant rt-ligne-hors' + (enReel ? ' rt-ligne-reel' : ''));
      r.type = 'button';
      r.addEventListener('click', function () { o.ouvrir(m.planning_entry_id); });
      var qui = r.appendChild(el('span', 'rt-qui'));
      qui.appendChild(el('b', '', m.reference || ''));
      qui.appendChild(el('span', '', [m.machine, jour(m.date)].filter(Boolean).join(' · ')));
      r.appendChild(el('span', 'rt-hors-note', 'Non compté : il manque ' + ((m.manque || []).indexOf('facture') >= 0 ? 'le prix de vente.' : 'la matière déstockée.')));
      r.appendChild(el('span', 'rt-tag rt-tag-neutre', 'Non mesurable'));
      return r;
    }
    // Seules les lignes se redessinent pendant la frappe : le champ garde le curseur.
    var corps = carte.appendChild(el('div', ''));
    function peindre() {
      if (!corps) return;
      corps.textContent = '';
      var vues = lignes.filter(function (l) { return correspond(l, recherche); });
      if (!vues.length) corps.appendChild(el('div', 'rt-vide', 'Aucun résultat pour « ' + recherche.trim() + ' ».'));
      vues.forEach(function (l) {
        corps.appendChild(ligne(l, false));
        // Les dossiers d'une commande, dessous : on y voit lequel a porté le calage.
        (l.membres || []).slice().sort(plusRecent).forEach(function (m) { corps.appendChild(ligne(m, true)); });
        (l.hors_calcul || []).forEach(function (m) { corps.appendChild(ligneHorsCalcul(m)); });
      });
    }
    peindre();
    if (nonMesures(d)) carte.appendChild(el('div', 'rt-note-liste', nonMesures(d).trim()));
    return carte;
  }

  // ── Bilan : ce qui marche, ce qui ne marche pas, et pourquoi ────────
  /* Remplace « Marge gagnée ou manquante » (29/12/2026). Écarts, causes,
     clients et prix à viser viennent du serveur (rentabilite_bilan.py) :
     ici on ne fait que les dire. Un critère à la fois, celui du bloc. */
  var BILAN_MAX = 6;
  function duree(h) {
    var m = Math.round(Math.abs(h) * 60), r = m % 60;
    return m < 60 ? m + ' min' : Math.floor(m / 60) + ' h' + (r ? ' ' + (r < 10 ? '0' : '') + r : '');
  }
  function valeurCause(v, unite) { return nb(v) + (unite === '€' ? ' €' : ' ' + unite); }
  // « Matière : 98 % du prix », ou « Arrêts : 1 h 20 de plus que prévu ».
  function direCause(c) {
    if (c.ecart != null) {
      return c.libelle + ' : ' + (c.unite === 'h' ? duree(c.ecart) : nb(Math.abs(c.ecart)) + ' €') + ' de ' + (c.ecart > 0 ? 'plus' : 'moins') + ' que prévu';
    }
    return c.libelle + (c.valeur == null ? '' : ' : ' + valeurCause(c.valeur, c.unite));
  }
  function bilanCarte(d, o) {
    var reel = !compare(o), horaire = o.bilan === 'horaire', S = d.seuils || {mb_pct: 40, cout_horaire: 325};
    var b = ((d.bilan || {})[reel ? 'reel' : 'comparaison'] || {})[horaire ? 'cout_horaire' : 'mb_pct'];
    var seuil = horaire ? nb(S.cout_horaire) + ' €/h' : nb(S.mb_pct) + ' %';
    var carte = el('div', 'rt-carte rt-temps'), tete = carte.appendChild(el('div', 'rt-carte-tete'));
    tete.appendChild(bulle(el('b', '', 'Bilan'), {titre: 'Écart de marge en euros', note: (reel
      ? 'Marge réelle moins celle qu\'il fallait pour atteindre ' + seuil + '. '
      : horaire ? 'Marge réelle moins la marge par heure du devis, appliquée aux heures passées. '
        : 'Marge réelle moins marge prévue par le devis, ramené à la quantité produite. ')
      + 'Commandes complètes, et à prix estimé quand il ne manque que la facture.'
      + (reel ? ' « D\'habitude » : la médiane des commandes au-dessus du seuil, sur tout l\'historique.' : '')}));
    var grp = tete.appendChild(el('div', 'rt-chips'));
    grp.setAttribute('role', 'group');
    grp.setAttribute('aria-label', 'Critère du bilan');
    CRITERES.forEach(function (x) {
      var c = grp.appendChild(el('button', 'rt-chip rt-chip-petit', x[1]));
      c.type = 'button';
      c.setAttribute('aria-pressed', String((horaire ? 'horaire' : 'marge') === x[0]));
      c.addEventListener('click', function () { o.surFiltre({bilan: x[0]}); });
    });
    if (!b || !b.nb) {
      carte.appendChild(el('div', 'rt-vide', reel ? vide(d) : 'Aucune commande complète à comparer à son devis sur cette période.'));
      return carte;
    }
    var resume = carte.appendChild(el('div', 'rt-gain-resume'));
    resume.appendChild(el('b', b.total >= 0 ? 'rt-e-ok' : 'rt-e-bad', signe(b.total) + ' €'));
    resume.appendChild(el('span', '', (reel ? ' de marge par rapport au seuil de ' + seuil : ' de marge par rapport aux devis') + ', sur ' + nb(b.nb) + ' commande' + (b.nb > 1 ? 's' : '')
      + ' : ' + nb(b.plus.nb) + (reel ? ' au seuil ou au-dessus, ' : ' au niveau du devis ou mieux, ') + nb(b.moins.nb) + ' en dessous.'
      + (b.estimes ? ' Dont ' + nb(b.estimes) + ' à prix estimé, facture à venir.' : '')));
    var cote = carte.appendChild(el('div', 'rt-gains'));
    function ressort(col, c, bien) {
      var r = c.ressort;
      if (!r && !c.clients.length) return;
      var z = col.appendChild(el('div', 'rt-bilan-ressort'));
      if (r) {
        var p = z.appendChild(el('div', '', bien ? 'Point fort le plus fréquent : ' : 'Cause la plus fréquente : '));
        p.appendChild(el('b', '', r.libelle.charAt(0).toLowerCase() + r.libelle.slice(1)));
        p.appendChild(document.createTextNode(' (' + nb(r.nb) + ' commande' + (r.nb > 1 ? 's' : '') + ' sur ' + nb(r.sur) + ')'
          + (r.valeur != null ? ', ' + valeurCause(r.valeur, r.unite) + (r.repere != null ? ' contre ' + nb(r.repere) + ' d\'habitude' : '') : '')
          + (r.total != null ? ', ' + (r.unite === 'h' ? duree(r.total) : nb(Math.abs(r.total)) + ' €') + ' de ' + (r.total > 0 ? 'plus' : 'moins') + ' que prévu au total' : '') + '.'));
      }
      if (c.clients.length) {
        var q = z.appendChild(el('div', '', c.clients.length > 1 ? 'Clients qui reviennent : ' : 'Client qui revient : '));
        c.clients.forEach(function (x, i) {
          if (i) q.appendChild(document.createTextNode(', '));
          var a = q.appendChild(el('button', 'rt-bilan-client', x.client));
          a.type = 'button';
          a.setAttribute('aria-label', 'Filtrer les commandes sur ' + x.client);
          a.addEventListener('click', function () { o.surFiltre({client: x.client}); });
          q.appendChild(document.createTextNode(' (' + nb(x.nb) + ' sur ' + nb(x.sur) + ')'));
        });
      }
    }
    function colonne(titre, cls, c) {
      var col = cote.appendChild(el('div', ''));
      col.appendChild(el('div', 'rt-gain-titre rt-e-' + cls, titre));
      if (!c.nb) { col.appendChild(el('div', 'rt-vide', 'Aucune commande.')); return; }
      ressort(col, c, cls === 'ok');
      c.lignes.slice(0, BILAN_MAX).forEach(function (l) {
        var ligne = col.appendChild(el('button', 'rt-gain rt-bilan-ligne')), nom = l.client || '(client non renseigné)';
        ligne.type = 'button';
        var qui = ligne.appendChild(el('span', 'rt-gain-qui'));
        qui.appendChild(el('b', '', nom));
        qui.appendChild(el('span', '', [l.reference, jour(l.date), l.estime ? 'prix estimé' : ''].filter(Boolean).join(' · ')));
        var pq = ligne.appendChild(el('span', 'rt-bilan-pourquoi'));
        var dit = l.cause ? direCause(l.cause) : 'Aucun poste ne ressort';
        pq.appendChild(el('span', 'rt-bilan-cause' + (l.cause ? ' rt-bilan-' + cls : ''), dit));
        if (l.cause && l.cause.repere != null) pq.appendChild(el('span', 'rt-bilan-note', nb(l.cause.repere) + (l.cause.unite === '€' ? ' €' : ' %') + ' d\'habitude'));
        var v = l.viser, vise = '';
        if (v) {
          vise = 'Prix à viser : ' + (v.mille ? nb(v.mille, 2) + ' €/mille au lieu de ' + nb(v.mille_actuel, 2) + ' (+' + nb(v.hausse_pct, 1) + ' %)' : '+' + nb(v.hausse_pct, 1) + ' %');
          pq.appendChild(bulle(el('span', 'rt-bilan-note', vise), {titre: 'Prix à viser',
            note: 'Le prix qui atteignait ' + seuil + ', à coûts et temps identiques, rapporté aux étiquettes produites.'}));
        }
        ligne.appendChild(el('span', 'rt-gain-val rt-e-' + cls, signe(l.ecart) + ' €'));
        ligne.setAttribute('aria-label', [nom, l.reference, signe(l.ecart) + ' €', dit, vise, 'Ouvrir la commande'].filter(Boolean).join('. '));
        ligne.addEventListener('click', function () { o.ouvrir(l.planning_entry_id); });
      });
      if (c.nb > BILAN_MAX) {
        var reste = c.lignes.slice(BILAN_MAX);
        col.appendChild(el('div', 'rt-gain-reste', 'et ' + nb(reste.length) + ' autre' + (reste.length > 1 ? 's' : '') + ' : '
          + signe(reste.reduce(function (t, x) { return t + x.ecart; }, 0)) + ' €'));
      }
    }
    colonne('Ce qui ne marche pas', 'bad', b.moins);
    colonne('Ce qui marche', 'ok', b.plus);
    return carte;
  }

  // ── Montage ────────────────────────────────────────────────────────
  function dessiner(conteneur, d, o) {
    conteneur.textContent = '';
    conteneur.appendChild(barre(d, o));
    conteneur.appendChild(choixMode(d, o));
    var lec = d.lecture_devis || {};
    if (lec.en_cours) {
      conteneur.appendChild(bulle(el('div', 'rt-lecture',
        'Lecture des montants de ' + nb(lec.restants) + ' devis en cours — le tableau se complète tout seul.'),
        {note: 'Ces devis ont été importés avant la lecture des montants. Leurs dossiers apparaissent dès leur lecture.'}));
      // Une seule relance à la fois, et seulement si l'onglet est encore là.
      clearTimeout(relance);
      relance = setTimeout(function () {
        if (!conteneur.isConnected) return;
        delete cache[cle(o)];
        monter(conteneur, o);
      }, 20000);
    }
    if (compare(o)) d = comparables(d);
    conteneur.appendChild(compteurs(d, o));
    var tot = totaux(d, o);
    if (tot) conteneur.appendChild(tot);
    var grille = el('div', 'rt-grille-haut');
    grille.appendChild(nuage(d, o));
    grille.appendChild(repartitionCarte(d, o));
    conteneur.appendChild(grille);
    conteneur.appendChild(parCommande(d, o));
    conteneur.appendChild(bilanCarte(d, o));
    conteneur.appendChild(liste(d, o));
  }

  function monter(conteneur, o) {
    if (!conteneur) return;
    o = o || {};
    var k = cle(o);
    if (cache[k]) { dessiner(conteneur, cache[k], o); return; }
    conteneur.textContent = '';
    conteneur.appendChild(barre(null, o));
    conteneur.appendChild(el('div', 'rt-attente', 'Calcul en cours…'));
    if (!enCours[k]) {
      var url = '/api/rentabilite/tableau-de-bord?periode=' + encodeURIComponent(o.periode || 'ouvres7')
        + (o.machine ? '&machine=' + encodeURIComponent(o.machine) : '')
        + (o.calage === 'mesure' ? '&calage=mesure' : '') + (forcer[k] ? '&force=1' : '');
      delete forcer[k];
      enCours[k] = api(url).then(function (d) { cache[k] = d; return d; })
        .finally(function () { delete enCours[k]; });
    }
    enCours[k].then(function (d) {
      if (conteneur.isConnected) dessiner(conteneur, d, o);
    }).catch(function () {
      if (!conteneur.isConnected) return;
      conteneur.textContent = '';
      conteneur.appendChild(barre(null, o));
      conteneur.appendChild(el('div', 'rt-vide', 'Tableau de bord indisponible — cliquer sur Recalculer.'));
    });
  }

  window.MySifaRentTableau = {monter: monter, dessiner: dessiner, vider: function () { cache = {}; }};
})();
