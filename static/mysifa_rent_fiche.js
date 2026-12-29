/* MySifa — fiche rentabilité d'un dossier (devisé contre réel).
 *
 * Montée dans la fenêtre du dossier du Pilotage de Rentabilité, sous le
 * devis rattaché. Tout le calcul est côté serveur
 * (`GET /api/rentabilite/planning/{id}/fiche`, service
 * `app/services/rentabilite_reel.py`) : ce fichier ne fait que dessiner.
 *
 * Ce qu'il faut lire d'abord, dans l'ordre : le verdict, les paramètres qui
 * ont changé par rapport au devis, puis les deux jauges (marge brute, coût
 * horaire). Les jauges montrent une FOURCHETTE et non un point : les saisies
 * sont manuelles, le verdict ne tombe que quand toute la fourchette est du
 * même côté du seuil.
 *
 * Aucune donnée n'entre par innerHTML : tout passe par textContent.
 * API : MySifaRentFiche.monter(conteneur, planningEntryId)
 */
(function () {
  'use strict';

  var SVGNS = 'http://www.w3.org/2000/svg';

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
    return Number(v).toLocaleString('fr-FR', {
      minimumFractionDigits: dec || 0, maximumFractionDigits: dec || 0
    });
  }
  function signe(v, dec) {
    var n = Number(v);
    return (n > 0 ? '+' : n < 0 ? '−' : '') + nb(Math.abs(n), dec);
  }

  var VERDICT = {
    reussi: {lib: 'Réussi', cls: 'ok'},
    limite: {lib: 'À la limite', cls: 'warn'},
    sous_seuil: {lib: 'Sous le seuil', cls: 'bad'}
  };

  // Un seul critère suffit à changer le verdict : le badge dit lequel, sinon
  // « Sous le seuil » à côté d'une marge par heure en vert ne se comprend pas.
  function libelleVerdict(v) {
    var noms = v.global === 'reussi' ? [] : [['marge', 'marge brute'], ['cout_horaire', 'marge par heure']]
      .filter(function (c) { return v[c[0]] === v.global; }).map(function (c) { return c[1]; });
    return VERDICT[v.global].lib + (noms.length ? ' : ' + noms.join(' et ') : '');
  }

  function api(path) {
    var core = window.__prodCore;
    if (core && typeof core.api === 'function') return core.api(path);
    return fetch(path, {credentials: 'same-origin'}).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  }

  // ── Infobulle instantanée, au style du survol du Pilotage ──────────
  // Le détail chiffré (fourchette, devisé, seuil) se lit au survol, pas en
  // sous-texte : le graphique le montre déjà. Même panneau que le survol des
  // blocs du Pilotage (`.rent-tip` de mysifa_prod_core.css : en-tête, lignes
  // libellé / valeur, note) — un seul style d'infobulle dans Rentabilité.
  // Contenu : une chaîne (une note), ou {titre, sous, etat, ton, lignes:[[k, v]], note}.
  var bulle = null;
  function bulleEl() {
    if (bulle && bulle.isConnected) return bulle;
    bulle = el('div', 'rent-tip');
    document.body.appendChild(bulle);
    return bulle;
  }
  function contenuBulle(c) {
    if (typeof c === 'string') c = {note: c};
    var box = el('div', 'rent-tip-in');
    if (c.titre || c.sous || c.etat) {
      var tete = el('div', 'rent-tip-tete');
      if (c.titre) tete.appendChild(el('div', 'rent-tip-cli', c.titre));
      if (c.sous) tete.appendChild(el('div', 'rent-tip-ref', c.sous));
      if (c.etat) tete.appendChild(el('div', 'rent-tip-etat rent-tip-etat-' + (c.ton || 'inconnu'), c.etat));
      box.appendChild(tete);
    }
    var lignes = (c.lignes || []).filter(function (l) { return l && l[1] !== '' && l[1] != null; });
    if (lignes.length) {
      var sec = el('div', c.titre ? 'rent-tip-sec' : '');
      lignes.forEach(function (l) {
        var r = el('div', 'rent-tip-l');
        r.appendChild(el('span', 'rent-tip-k', l[0]));
        r.appendChild(el('span', 'rent-tip-v', l[1]));
        sec.appendChild(r);
      });
      box.appendChild(sec);
    }
    if (c.note) box.appendChild(el('div', (c.titre || lignes.length) ? 'rent-tip-ecart' : 'rent-tip-l', c.note));
    return box;
  }
  function placer(e) {
    if (!bulle) return;
    var marge = 14, r = bulle.getBoundingClientRect();
    var x = e.clientX + marge, y = e.clientY + marge;
    if (x + r.width > window.innerWidth - 8) x = e.clientX - r.width - marge;
    if (y + r.height > window.innerHeight - 8) y = Math.max(8, e.clientY - r.height - marge);
    bulle.style.left = Math.max(8, x) + 'px';
    bulle.style.top = y + 'px';
  }
  function infobulle(cible, contenu) {
    if (!cible || !contenu) return cible;
    cible.addEventListener('mouseenter', function (e) {
      var b = bulleEl();
      b.textContent = '';
      b.appendChild(contenuBulle(contenu));
      b.classList.add('is-on');
      placer(e);
    });
    cible.addEventListener('mousemove', placer);
    cible.addEventListener('mouseleave', function () { if (bulle) bulle.classList.remove('is-on'); });
    return cible;
  }
  // Une fenêtre ou un onglet qui se reconstruit sous la souris ne doit pas
  // laisser le panneau ouvert sur un élément disparu.
  window.addEventListener('scroll', function () { if (bulle) bulle.classList.remove('is-on'); }, true);

  // ── Jauge : fourchette, seuil, devis ───────────────────────────────
  function bornes(vals, pas, plancher) {
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
    var marge = Math.max((hi - lo) * 0.25, pas);
    lo = Math.floor((lo - marge) / pas) * pas;
    hi = Math.ceil((hi + marge) / pas) * pas;
    if (plancher !== undefined) lo = Math.max(lo, plancher);
    return [lo, hi];
  }

  function jauge(titre, f, devis, seuil, unite, dec, pas, plancher) {
    var bloc = el('div', 'rf-jauge');
    var pos = f ? (f.bas >= seuil ? 'ok' : (f.haut < seuil ? 'bad' : 'warn')) : 'neutre';
    var tete = el('div', 'rf-jauge-tete');
    tete.appendChild(el('span', 'rf-jauge-titre', titre));
    tete.appendChild(el('span', 'rf-jauge-grand rf-' + pos, f ? nb(f.probable, dec) + ' ' + unite : '—'));
    bloc.appendChild(tete);
    if (!f) return bloc;
    infobulle(bloc, {titre: titre, etat: {ok: 'Au-dessus du seuil', warn: 'À cheval sur le seuil',
        bad: 'Sous le seuil'}[pos], ton: {ok: 'vert', warn: 'orange', bad: 'rouge'}[pos],
      lignes: [['Réel probable', nb(f.probable, dec) + ' ' + unite],
               ['Fourchette', nb(f.bas, dec) + ' – ' + nb(f.haut, dec) + ' ' + unite],
               ['Devisé', devis != null ? nb(devis, dec) + ' ' + unite : ''],
               ['Seuil', nb(seuil, dec) + ' ' + unite]]});
    var vals = [f.bas, f.haut, seuil];
    if (devis != null) vals.push(devis);
    var b = bornes(vals, pas, plancher), lo = b[0], hi = b[1];
    var W = 400, X = function (v) { return 6 + (v - lo) / (hi - lo) * (W - 12); };
    var s = svg('svg', {viewBox: '0 0 ' + W + ' 44', 'class': 'rf-jauge-svg', role: 'img',
      'aria-label': titre + ' : ' + nb(f.bas, dec) + ' à ' + nb(f.haut, dec) + ' ' + unite
        + ', seuil ' + nb(seuil, dec)});
    s.appendChild(svg('rect', {x: 6, y: 12, width: W - 12, height: 12, rx: 6, 'class': 'rf-piste'}));
    var x1 = X(f.bas), x2 = X(f.haut);
    s.appendChild(svg('rect', {x: x1, y: 13, width: Math.max(3, x2 - x1), height: 10, rx: 5,
      'class': 'rf-bande rf-bande-' + pos}));
    s.appendChild(svg('rect', {x: X(f.probable) - 1.5, y: 9, width: 3, height: 18, rx: 1.5,
      'class': 'rf-probable'}));
    s.appendChild(svg('line', {x1: X(seuil), x2: X(seuil), y1: 6, y2: 30, 'class': 'rf-seuil'}));
    if (devis != null) s.appendChild(svg('circle', {cx: X(devis), cy: 18, r: 5, 'class': 'rf-devis'}));
    var ts = svg('text', {x: X(seuil), y: 42, 'class': 'rf-axe rf-axe-seuil', 'text-anchor': 'middle'});
    ts.textContent = nb(seuil, 0);
    s.appendChild(ts);
    bloc.appendChild(s);
    // Chaque symbole avec son nom et sa valeur : la jauge se lit sans survol.
    var cles = bloc.appendChild(el('div', 'rf-cles'));
    [['reel', 'Réel', f.probable], ['devis', 'Devis', devis], ['seuil', 'Seuil', seuil]].forEach(function (c) {
      if (c[2] == null) return;
      var k = cles.appendChild(el('span', 'rf-cle'));
      k.appendChild(el('i', 'rf-cle-' + c[0]));
      k.appendChild(document.createTextNode(c[1] + ' '));
      k.appendChild(el('b', '', nb(c[2], dec) + ' ' + unite));
    });
    if (devis != null) {
      var e = Number(f.probable.toFixed(dec)) - Number(Number(devis).toFixed(dec));
      cles.appendChild(el('span', 'rf-cle-ecart rf-' + (e >= 0 ? 'ok' : 'bad'),
        e === 0 ? 'comme au devis' : signe(e, dec) + (unite === '%' ? ' pt' : ' ' + unite) + ' / devis'));
    }
    return bloc;
  }

  // ── Devis contre réel : bilan et tableau ───────────────────────────
  // Chaque ligne porte ses deux valeurs et ce qu'elle a fait gagner ou
  // perdre (service `rentabilite_comparaison.py`).
  function duree(mn) {
    var m = Math.round(Number(mn) || 0), h = Math.floor(m / 60);
    return h ? h + ' h ' + String(m % 60).padStart(2, '0') : m + ' min';
  }
  function valeur(v, l) {
    if (v == null) return l.unite === 'mn' ? 'non prévu' : '—';
    return l.unite === 'mn' ? duree(v) : nb(v, l.decimales || 0) + ' ' + l.unite;
  }

  // « 1 998 € de marge en moins que prévu », puis les deux causes.
  function bilan(f) {
    var b = (f.comparaison || {}).bilan;
    if (!b || (f.hors_norme && f.hors_norme.length)) return null;
    var p = el('p', 'rf-bilan'), loin = f.comparaison.eloigne;
    if (loin) {
      p.appendChild(el('b', '', 'Comparaison au devis indicative'));
      p.appendChild(document.createTextNode(' : il est fait pour ' + nb(loin.devis) + ' ex, '
        + nb(loin.produit) + ' ex ont été produits. Les écarts ci-dessous sont à lire avec prudence.'));
      return p;
    }
    var phrase = function (t) { p.appendChild(document.createTextNode(t)); };
    var effet = function (c) { p.appendChild(el('b', c.effet < 0 ? 'rf-perte' : 'rf-gain', signe(c.effet, 0) + ' €')); };
    if (Math.abs(b.ecart) < Math.max(1, Math.abs(b.devis) * 0.02)) {
      p.appendChild(el('b', '', 'Marge conforme au devis'));
      phrase(' : ' + nb(b.reel) + ' € pour ' + nb(b.devis) + ' € prévus.');
      return p;
    }
    p.appendChild(el('b', '', nb(Math.abs(b.ecart)) + ' € de marge en ' + (b.ecart < 0 ? 'moins' : 'plus') + ' que prévu'));
    phrase(' (' + nb(b.reel) + ' € au lieu de ' + nb(b.devis) + ' €).');
    var c = b.causes || [];
    // Le prix n'est pas toujours facturé (stock, facture à venir).
    var nom = function (x) { return x.cause === 'Prix facturé' ? 'le prix de vente' : x.cause === 'Laize' ? 'la laize'
      : x.cause === 'Emballage, transport' ? 'l\'emballage et le transport'
      : 'le ' + x.cause.toLowerCase(); };
    if (c.length) {
      phrase(' Surtout ' + nom(c[0]) + ' ');
      effet(c[0]);
      if (c[1]) {
        phrase(c[1].effet * c[0].effet > 0 ? ', puis ' + nom(c[1]) + ' '
          : (b.ecart < 0 ? ', en partie compensé par ' : ', malgré ') + nom(c[1]) + ' ');
        effet(c[1]);
      }
      phrase('.');
    }
    return p;
  }

  function comparaison(f) {
    var groupes = (f.comparaison || {}).groupes || [];
    if (!groupes.length) return null;
    var bloc = el('section', 'rf-comp'), a = f.agregat || {};
    var tete = bloc.appendChild(el('div', 'rf-comp-tete'));
    tete.appendChild(el('span', 'rf-prod-titre', 'Devis contre réel'));
    if (f.ramene && f.ramene !== 1 && a.qte_devis) {
      tete.appendChild(el('span', 'rf-comp-note', 'Devis de ' + nb(a.qte_devis) + ' ex, ramené aux ' + nb(a.qte) + ' ex du dossier'));
    }
    var t = el('table', 'rf-comp-table');
    groupes.forEach(function (g, rang) {
      var corps = t.appendChild(el('tbody'));
      var tr = corps.appendChild(el('tr', 'rf-comp-groupe'));
      [g.titre, 'Devis', 'Réel', 'Écart'].forEach(function (c, i) { tr.appendChild(el('th', i ? 'rf-num' : '', c)); });
      var effetTh = tr.appendChild(el('th', 'rf-comp-effet', 'Effet sur ' + g.effet_sur));
      effetTh.colSpan = 2;
      var maxi = Math.max.apply(null, g.lignes.map(function (l) { return Math.abs(l.effet || 0); }).concat([1]));
      g.lignes.forEach(function (l) {
        var r = corps.appendChild(el('tr')), e = Math.round(l.effet || 0);
        r.appendChild(el('td', '', l.libelle));
        r.appendChild(el('td', 'rf-num rf-comp-devis', valeur(l.devis, l)));
        r.appendChild(el('td', 'rf-num rf-reel', valeur(l.reel, l)));
        r.appendChild(el('td', 'rf-num', l.ecart_pct == null ? '' : Math.abs(l.ecart_pct) < 0.5 ? '=' : signe(l.ecart_pct, 0) + ' %'));
        var piste = r.appendChild(el('td', 'rf-comp-barre')).appendChild(el('div', 'rf-comp-piste'));
        if (e) {
          var barre = piste.appendChild(el('i', e < 0 ? 'rf-comp-perte' : 'rf-comp-gain'));
          barre.style.width = Math.max(1, Math.abs(l.effet) / maxi * 50) + '%';
        }
        r.appendChild(el('td', 'rf-num ' + (e < 0 ? 'rf-perte' : e > 0 ? 'rf-gain' : 'rf-muted'), e ? signe(e, 0) + ' ' + g.unite : '0'));
        infobulle(r, {titre: l.libelle, lignes: [['Source du réel', l.source], ['Précision', l.fourchette],
          ['Effet, fourchette', l.effet_fourchette ? signe(l.effet_fourchette[0], 0) + ' à ' + signe(l.effet_fourchette[1], 0) + ' ' + g.unite : '']],
          note: l.note});
      });
      var x = g.total, z = corps.appendChild(el('tr', 'rf-comp-total'));
      z.appendChild(el('td', '', x.libelle));
      z.appendChild(el('td', 'rf-num rf-comp-devis', nb(x.devis) + ' ' + g.unite));
      z.appendChild(el('td', 'rf-num', nb(x.reel) + ' ' + g.unite));
      z.appendChild(el('td', 'rf-num', x.devis ? signe((x.reel - x.devis) / Math.abs(x.devis) * 100, 0) + ' %' : ''));
      z.appendChild(el('td', 'rf-comp-barre'));
      z.appendChild(el('td', 'rf-num ' + (x.effet < 0 ? 'rf-perte' : 'rf-gain'), signe(x.effet, 0) + ' ' + g.unite));
    });
    bloc.appendChild(el('div', 'rf-comp-defile')).appendChild(t);
    if (f.redevise && Math.abs(f.redevise.non_refacture) >= 1) {
      bloc.appendChild(el('div', 'rf-comp-note', 'Avec la laize réelle, le devis aurait chiffré ' + nb(f.redevise.prix_vente) + ' € : '
        + nb(f.redevise.non_refacture) + ' € n\'ont pas été refacturés.'));
    }
    return bloc;
  }

  // ── Table des paramètres ───────────────────────────────────────────
  function tableParametres(lignes) {
    var wrap = el('div', 'rf-table-wrap');
    var t = el('table', 'rf-table');
    var th = el('tr');
    ['Paramètre', 'Devisé', 'Réel', 'Fourchette', 'Source'].forEach(function (c, i) {
      th.appendChild(el('th', i > 0 && i < 3 ? 'rf-num' : '', c));
    });
    t.appendChild(th);
    (lignes || []).forEach(function (l) {
      var tr = el('tr', l.modifie ? 'rf-modifie' : '');
      var dec = l.unite === '€/m²' ? 4 : 0;
      tr.appendChild(el('td', '', l.parametre));
      tr.appendChild(el('td', 'rf-num', l.devis == null ? '—' : nb(l.devis, dec) + ' ' + l.unite));
      tr.appendChild(el('td', 'rf-num rf-reel', l.reel == null ? '—' : nb(l.reel, dec) + ' ' + l.unite));
      tr.appendChild(el('td', 'rf-num rf-muted', l.fourchette || ''));
      tr.appendChild(el('td', 'rf-muted', l.source || ''));
      t.appendChild(tr);
    });
    wrap.appendChild(t);
    return wrap;
  }

  // ── Vérifier le calcul ─────────────────────────────────────────────
  // La soustraction telle que le serveur l'a faite, chaque chiffre avec
  // l'endroit où il a été lu (service `rentabilite_verification.py`). Rien
  // n'est recalculé ici. Ouvert une fois, le bloc le reste d'un dossier à
  // l'autre : on contrôle rarement un dossier seul.
  var verifOuvert = false;

  function lienExcel(devis, cls) {
    if (!devis || !devis.id) return null;
    if (devis.present === false) return el('span', 'rf-muted', 'Fichier du devis absent du serveur');
    var a = el('a', cls || 'btn-sec rf-excel', 'Ouvrir l\'Excel');
    a.href = '/api/rentabilite/devis/' + Number(devis.id) + '/fichier';
    a.setAttribute('download', '');
    a.title = devis.fichier || '';
    return a;
  }

  function euros(v, l) {
    return v == null ? '—' : nb(v, l.decimales || 0) + ' ' + (l.unite || '€');
  }

  var NATURES = {
    mesure: {lib: 'mesuré', cls: 'ok'}, estime: {lib: 'estimé', cls: 'warn'}, devis: {lib: 'du devis', cls: 'neutre'}
  };

  function tableau(entetes, lignes, cls) {
    var wrap = el('div', 'rf-table-wrap'), t = el('table', 'rf-table ' + (cls || '')), th = el('tr');
    entetes.forEach(function (c) { th.appendChild(el('th', c[1] || '', c[0])); });
    t.appendChild(th);
    lignes.forEach(function (l) {
      var tr = el('tr', l.cls || '');
      l.cases.forEach(function (c, i) {
        var td = el('td', entetes[i][1] || '');
        if (c && c.nodeType) td.appendChild(c); else td.textContent = c == null || c === '' ? '—' : String(c);
        tr.appendChild(td);
      });
      t.appendChild(tr);
    });
    wrap.appendChild(t);
    return wrap;
  }

  function calculPose(v, avecDevis) {
    var sauf = function (t) { return avecDevis ? t : t.filter(function (_, i) { return i !== 1; }); };
    return tableau(sauf([['', ''], ['Devis', 'rf-num'], ['Réel', 'rf-num rf-reel'], ['D\'où vient le réel', 'rf-muted']]),
      (v.lignes || []).map(function (l) {
        var nom = el('span', '', (l.signe ? l.signe + ' ' : '') + l.libelle);
        var devis = el('span', '', euros(l.devis, l));
        if (l.cellule) devis.appendChild(el('span', 'rf-cellule', l.cellule));
        if (l.devis_lu != null || l.devis_detail) {
          infobulle(devis, {titre: l.libelle + ' au devis', lignes: [
            ['Lu dans l\'Excel', l.devis_lu != null ? euros(l.devis_lu, l) : ''], ['Calcul', l.devis_detail]]});
        }
        var source = el('span', '');
        if (NATURES[l.nature]) source.appendChild(el('span', 'rf-nature rf-' + NATURES[l.nature].cls, NATURES[l.nature].lib));
        source.appendChild(document.createTextNode(l.source || ''));
        return {cls: l.signe === '=' ? 'rf-total' : '', cases: sauf([nom, devis, euros(l.reel, l), source])};
      }), 'rf-pose');
  }

  function jour(d) {
    var t = String(d || '').slice(0, 10).split('-');
    return t.length === 3 ? t[2] + '/' + t[1] + '/' + t[0] : '';
  }

  function detail(titre, compte, contenu) {
    var d = el('details', 'rf-detail');
    d.appendChild(el('summary', '', titre + ' (' + compte + ')'));
    d.appendChild(contenu);
    return d;
  }

  function verification(f, comparer) {
    var v = f.verification;
    if (!v) return null;
    var bloc = el('details', 'rf-verif');
    bloc.open = verifOuvert;
    bloc.addEventListener('toggle', function () { verifOuvert = bloc.open; });
    bloc.appendChild(el('summary', '', 'Vérifier le calcul'));
    var corps = el('div', 'rf-verif-corps');
    bloc.appendChild(corps);

    var entete = el('div', 'rf-verif-devis');
    entete.appendChild(el('span', 'rf-verif-fichier', f.devis_etat === 'ok' ? f.devis.fichier || 'Devis'
      : f.devis ? 'Devis écarté du calcul : ' + (f.devis.fichier || '') : 'Aucun devis'));
    var lien = lienExcel(f.devis);
    if (lien) entete.appendChild(lien);
    corps.appendChild(entete);
    corps.appendChild(calculPose(v, comparer));
    if ((v.notes || []).length) {
      var ul = el('ul', 'rf-notes');
      v.notes.forEach(function (n) { ul.appendChild(el('li', '', n)); });
      corps.appendChild(ul);
    }

    var fact = v.factures || [], conso = f.consommations || [], temps = v.temps || [];
    corps.appendChild(detail('Lignes de facture RVGI', fact.length, fact.length
      ? tableau([['Facture', ''], ['Commande', ''], ['Article', ''], ['Quantité', 'rf-num'], ['Prix', 'rf-num'], ['Montant HT', 'rf-num rf-reel']],
          fact.map(function (l) {
            var a = el('span', '', l.article);
            infobulle(a, l.designation);
            return {cases: [l.numero + (l.date ? ' · ' + jour(l.date) : ''), l.commande, a, nb(l.qte),
              nb(l.prix, 3) + ' € ' + l.unite, nb(l.montant, 2) + ' €']};
          }))
      : el('div', 'rf-vide', 'Aucune facture trouvée pour cette commande.')));
    corps.appendChild(detail('Sorties de stock MyStock', conso.length, conso.length
      ? tableau([['Matière', ''], ['Sorti, retours déduits', 'rf-num'], ['Surface', 'rf-num'], ['Prix', 'rf-num'], ['Valeur', 'rf-num rf-reel'], ['Compté en', '']],
          conso.map(function (c) {
            var m = el('span', '', c.reference || c.designation);
            infobulle(m, {titre: c.designation || c.reference, lignes: [
              ['Laize', c.laize_mm ? nb(c.laize_mm) + ' mm' : ''],
              ['Longueur d\'une bobine', c.ml_bobine ? nb(c.ml_bobine) + ' ml' : ''],
              ['Unités par palette', c.unites_par_palette ? nb(c.unites_par_palette) : '']]});
            return {cls: c.sans_prix ? 'rf-modifie' : '', cases: [m, nb(c.quantite, 2) + ' ' + c.unite,
              c.surface_m2 != null ? nb(c.surface_m2) + ' m²' : '', c.sans_prix ? 'pas de prix' : nb(c.prix, 4) + ' ' + c.unite_prix,
              nb(c.valeur, 2) + ' €', c.compte_en || 'non compté']};
          }))
      : el('div', 'rf-vide', 'Aucune sortie de stock pour ce dossier.')));
    var blocTemps = corps.appendChild(detail('Temps saisis dans MyProd', temps.length, temps.length
      ? tableau([['Dossier', ''], ['Calage', 'rf-num'], ['Production', 'rf-num'], ['Arrêts', 'rf-num'], ['Nettoyage', 'rf-num'], ['Occupation machine', 'rf-num rf-reel'], ['Métrage', 'rf-num'], ['Étiquettes', 'rf-num']],
          temps.map(function (t) {
            return {cases: [t.dossier].concat(['temps_calage_mn', 'temps_production_mn', 'temps_arret_mn', 'temps_nettoyage_mn', 'duree_totale_mn']
              .map(function (c) { return nb(t[c]) + ' mn'; }), [nb(t.metrage_ml) + ' ml', nb(t.qte_etiquettes)])};
          }))
      : el('div', 'rf-vide', 'Aucune saisie pour ce dossier.')));
    if (temps.length) {
      blocTemps.appendChild(el('div', 'rf-detail-note',
        'L\'occupation machine va du début à la fin de production : elle comprend aussi les temps hors de ces quatre catégories. C\'est elle qui divise la marge.'));
    }
    if (comparer) corps.appendChild(detail('Tous les paramètres', (f.parametres || []).length, tableParametres(f.parametres)));
    return bloc;
  }

  // ── Production en bref ─────────────────────────────────────────────
  // Qui, quand, combien de temps, quels arrêts : ce qu'il faut pour juger un
  // chiffre surprenant sans quitter la fenêtre. Les saisies complètes sont
  // dans la fenêtre Production de MyProd.
  var PASSAGES_VISIBLES = 5;

  function somme(liste, cle) {
    return liste.reduce(function (t, x) { return t + (Number(x[cle]) || 0); }, 0);
  }

  function production(f) {
    var p = f.production, ps = (p && p.passages) || [];
    if (!ps.length) return null;
    var bloc = el('section', 'rf-prod');
    var tete = bloc.appendChild(el('div', 'rf-prod-tete'));
    tete.appendChild(el('span', 'rf-prod-titre', 'Production'));
    if (typeof window.prodOuvrirProduction === 'function') {
      p.dossiers.forEach(function (no) {
        var b = el('button', 'btn-sec', p.dossiers.length > 1 ? 'Saisies ' + no : 'Voir les saisies');
        b.type = 'button';
        b.addEventListener('click', function () { window.prodOuvrirProduction(no); });
        tete.appendChild(b);
      });
    }

    // Calage, production et arrêts se comparent au devis dans le tableau du
    // dessus ; ici, ce que ce tableau ne dit pas.
    var prod = somme(ps, 'production_mn'), ml = somme(ps, 'metrage_ml');
    var chiffres = bloc.appendChild(el('dl', 'rf-prod-chiffres'));
    function chiffre(lib, val, note, faux) {
      var c = chiffres.appendChild(el('div', faux ? 'rf-prod-faux' : ''));
      c.appendChild(el('dt', '', lib));
      c.appendChild(el('dd', '', val));
      if (note) c.appendChild(el('span', '', note));
    }
    // Comme dans le calcul : toute occupation hors calage et production
    // (arrêts, nettoyage, interventions techniques, approvisionnement).
    var arret = function (x) { return Math.max(0, x.duree_mn - x.calage_mn - x.production_mn); };
    var arrets = ps.reduce(function (t, x) { return t + arret(x); }, 0);
    chiffre('Occupation machine', duree(somme(ps, 'duree_mn')), 'du début à la fin');
    chiffre('Métrage', nb(ml) + ' m', 'au compteur');
    chiffre('Vitesse', prod > 0 && ml > 0 ? nb(ml / prod) + ' m/min' : '—', 'hors calage et arrêts');
    if (f.mesuree) bloc.appendChild(el('div', 'rf-comp-note', 'Temps tels que saisis, avant répartition du calage.'));
    if (f.partage) {
      bloc.appendChild(el('div', 'rf-comp-note', 'Saisies communes à ' + f.partage.articles + ' articles. '
        + nb(f.partage.part * 100) + ' % des temps, des mètres et de la matière sont comptés pour celui-ci.'));
    }
    var estime = ps.some(function (x) { return x.estime != null; });
    // La quantité du calcul ; les saisies additionnées quand elles diffèrent.
    var saisi = somme(ps, 'qte');
    chiffre('Étiquettes', nb(p.retenue),
      [estime ? 'estimé' : Math.abs(saisi - p.retenue) > 1 ? 'saisi ' + nb(saisi) : '', p.of ? 'OF ' + nb(p.of) : ''].filter(Boolean).join(' · '), estime);

    var plusieurs = p.dossiers.length > 1;
    var t = tableau([['Passage', ''], ['Opérateur', ''], ['Calage', 'rf-num'], ['Production', 'rf-num'], ['Arrêts', 'rf-num'],
      ['Métrage', 'rf-num'], ['Étiquettes', 'rf-num']], ps.map(function (x) {
        var quand = x.debut.slice(8, 10) + '/' + x.debut.slice(5, 7) + ' ' + x.debut.slice(11, 16) + ' – ' + x.fin.slice(11, 16);
        var dit = nb(x.qte, x.qte % 1 ? 1 : 0), q = el('span', '', dit);
        if (x.estime != null) infobulle(q, {titre: 'Quantité impossible',
          note: dit + ' ex saisis pour ' + nb(x.metrage_ml) + ' m. ' + nb(x.estime) + ' ex retenus. À corriger dans MyProd.'});
        return {cls: x.estime != null ? 'rf-modifie' : '', cases: [
          (plusieurs ? x.dossier + ' · ' : '') + quand, x.operateur, duree(x.calage_mn), duree(x.production_mn),
          duree(arret(x)), nb(x.metrage_ml) + ' m', q]};
      }));
    bloc.appendChild(ps.length > PASSAGES_VISIBLES ? detail('Passages', ps.length, t) : t);
    var causes = (p.arrets || []).slice(), reste = arrets - somme(causes, 'minutes');
    if (reste >= 5) causes.push({libelle: 'Sans cause saisie', minutes: reste, fois: 1});
    if (causes.length) {
      var ul = bloc.appendChild(el('ul', 'rf-prod-causes'));
      causes.forEach(function (a) {
        var li = ul.appendChild(el('li', ''));
        li.appendChild(el('b', '', a.libelle + ' ' + duree(a.minutes)));
        var suite = (a.fois > 1 ? ' (' + a.fois + ' fois)' : '') + ((a.commentaires || []).length ? ' : ' + a.commentaires.join(' ; ') : '');
        if (suite) li.appendChild(document.createTextNode(suite));
      });
    }
    return bloc;
  }

  // ── Fiche ──────────────────────────────────────────────────────────
  /* Réel (par défaut) : le résultat du dossier, sans parler du devis.
     Comparaison : offerte seulement si le devis est fiable. */
  function choixMode(f, mode, changer) {
    var z = el('div', 'rf-mode');
    if (f.devis_etat !== 'ok') {
      z.appendChild(infobulle(el('span', '', 'Pas de comparaison au devis'), {titre: 'Résultat réel seul', note: f.devis_raison}));
      return z;
    }
    z.setAttribute('role', 'group');
    z.setAttribute('aria-label', 'Lecture du dossier');
    [['reel', 'Réel'], ['comparaison', 'Comparaison au devis']].forEach(function (x) {
      var b = z.appendChild(el('button', 'rt-chip rt-chip-petit', x[1]));
      b.type = 'button';
      b.setAttribute('aria-pressed', String(mode === x[0]));
      b.addEventListener('click', function () { if (mode !== x[0]) changer(x[0]); });
    });
    return z;
  }
  function repartition(f, comparer) {
    if (comparer && (f.comparaison || {}).eloigne) return null;
    var R = window.MySifaRentRepartition, d = R && R.dessiner(f.repartition, {seuil: (f.seuils || {}).mb_pct,
      devis: comparer ? f.repartition_devis || {} : null});
    if (!d) return null;
    var bloc = el('section', 'rf-repartition');
    bloc.appendChild(d);
    return bloc;
  }

  // `o` : {mode, surMode, calage, surCalage} — les deux vivent dans l'adresse.
  function dessiner(brute, choisirDevis, o) {
    o = o || {};
    // Calage réparti : ce qui dépend des heures est remplacé, la mesure reste
    // lisible sous `mesuree`.
    var f = brute && brute.reparti && o.calage !== 'mesure'
      ? Object.assign({}, brute, brute.reparti, {mesuree: brute}) : brute;
    var comparer = o.mode === 'comparaison' && f && f.devis_etat === 'ok';
    var racine = el('div', 'rf-fiche');
    if (!f || f.etat === 'sans_mesure') {
      racine.appendChild(el('div', 'rf-vide', (f && f.message) || 'Rentabilité non disponible.'));
      var seul = f && lienExcel(f.devis);
      if (seul) racine.appendChild(el('div', 'rf-verif-devis')).appendChild(seul);
      return racine;
    }

    var tete = el('div', 'rf-tete');
    var v = VERDICT[(f.verdict || {}).global];
    // Un résultat hors norme n'est ni réussi ni raté : il est faux.
    if (!(f.hors_norme && f.hors_norme.length)) {
      tete.appendChild(el('span', 'rf-verdict rf-' + (v ? v.cls : 'neutre'), v ? libelleVerdict(f.verdict) : 'Verdict non calculable'));
    }
    if (f.etat === 'a_verifier') {
      tete.appendChild(infobulle(el('span', 'rf-etat rf-etat-bad', 'À vérifier'),
        (f.hors_norme && f.hors_norme.length)
          ? {titre: 'Résultat hors norme', note: f.hors_norme.join(', ')
            + ' : facture ou matière probablement rattachée au mauvais dossier.'}
          : {titre: 'Résultat incertain', note: (f.raisons || []).join(' ')
            + ' Exclu du tableau de bord tant que ce n\'est pas corrigé.'}));
    } else if (f.etat === 'provisoire') {
      var raison = (f.manque && f.manque.length) ? 'il manque : ' + f.manque.join(', ')
        : 'marché partiellement facturé';
      tete.appendChild(infobulle(el('span', 'rf-etat', 'Provisoire'),
        {titre: 'Provisoire', note: raison.charAt(0).toUpperCase() + raison.slice(1)}));
    } else {
      tete.appendChild(infobulle(el('span', 'rf-etat rf-etat-ok', 'Complet'),
        {titre: 'Complet', lignes: [['Production', 'terminée'], ['Matière', 'déstockée'], ['Facture', !f.prix_estime ? 'RVGI' : f.prix_estime.surplus ? 'RVGI, stock au prix de la commande' : 'aucune (stock), prix estimé']]}));
    }
    var redessiner = function (change) {
      racine.replaceWith(dessiner(brute, choisirDevis, Object.assign({}, o, change)));
    };
    var choix = choixMode(f, comparer ? 'comparaison' : 'reel', function (m) {
      if (o.surMode) o.surMode(m);
      redessiner({mode: m});
    });
    if (brute.reparti) choix.insertBefore(interrupteurCalage(!!f.mesuree, function (c) {
      if (o.surCalage) o.surCalage(c);
      redessiner({calage: c});
    }), choix.firstChild);
    tete.appendChild(choix);
    racine.appendChild(tete);

    var b = comparer ? bilan(f) : null, alerteDevis = f.prix_devis && f.prix_devis.alerte;
    // Un autre devis que le bon fausse tout ce qui suit : cela se lit d'abord.
    if (comparer && alerteDevis) racine.appendChild(alertePrix(f.prix_devis, choisirDevis));
    if (b) racine.appendChild(b);
    // Ce qui rend le résultat douteux se lit AVANT le résultat.
    var alertes = f.alertes || [], graves = alertes.filter(function (a) { return a.niveau === 'avertissement'; });
    graves.forEach(function (a) {
      if (a.cle !== 'prix_devis') racine.appendChild(el('div', 'rf-alerte rf-alerte-avertissement', a.message));
    });

    var partage = calagePartage(f);
    if (partage) racine.appendChild(partage);

    var r = f.reel || {}, d = comparer ? f.devis_calcul || {} : {}, s = f.seuils || {};
    var jauges = el('div', 'rf-jauges');
    jauges.appendChild(jauge('Marge brute', r.mb_pct, d.mb_pct, s.mb_pct, '%', 1, 10));
    jauges.appendChild(jauge('Marge par heure machine', r.cout_horaire, d.cout_horaire, s.cout_horaire, '€/h', 0, 100, 0));
    racine.appendChild(jauges);
    [repartition(f, comparer), comparer ? comparaison(f) : null, production(f), verification(f, comparer)].forEach(function (x) { if (x) racine.appendChild(x); });

    var infos = alertes.filter(function (a) { return a.niveau !== 'avertissement'; });
    if (infos.length) {
      var ul = el('ul', 'rf-notes');
      infos.forEach(function (a) { ul.appendChild(el('li', '', a.message)); });
      var bloc = racine.appendChild(el('details', 'rf-verif'));
      bloc.appendChild(el('summary', '', 'Comment ce résultat est établi (' + infos.length + ')'));
      bloc.appendChild(el('div', 'rf-verif-corps')).appendChild(ul);
    }
    // En réel, un mauvais devis ne change rien au résultat : il se signale à la fin.
    if (!comparer && alerteDevis) racine.appendChild(alertePrix(f.prix_devis, choisirDevis));
    return racine;
  }

  /* « Répartition du calage » : un calage sert souvent à plusieurs dossiers.
     Activée (défaut), chacun en compte sa part ; coupée, on lit les temps tels
     que saisis. Le même interrupteur sert à la liste et à la fiche. */
  function interrupteurCalage(actif, changer) {
    var b = el('button', 'rf-switch');
    b.type = 'button';
    b.setAttribute('role', 'switch');
    b.setAttribute('aria-checked', String(!!actif));
    b.appendChild(el('span', 'rf-switch-piste'));
    b.appendChild(el('span', '', 'Répartition du calage'));
    b.addEventListener('click', function () { changer(actif ? 'mesure' : 'reparti'); });
    return infobulle(b, {titre: 'Répartition du calage', note: actif
      ? 'Un calage qui a servi à plusieurs dossiers est partagé entre eux, selon leur quantité. Couper pour lire les temps tels que saisis.'
      : 'Le calage reste compté en entier sur le dossier qui l\'a fait. Activer pour le partager entre les dossiers, selon leur quantité.'});
  }

  // Un calage pour plusieurs dossiers : celui qui le porte paraît mauvais, les
  // autres paraissent excellents. Dit avant la marge par heure, pas après.
  function calagePartage(f) {
    var l = f.lancement, base = f.mesuree || f, eh = ((base.reel || {}).cout_horaire || {}).probable;
    if (!l || !l.signale || l.cout_horaire == null || eh == null) return null;
    var p = el('div', 'rf-alerte');
    if (f.mesuree) {
      p.appendChild(el('b', '', 'Calage réparti'));
      p.appendChild(document.createTextNode(' : ' + duree(l.part_calage_mn) + ' comptés ici, sur ' + duree(l.calage_mn) + ' pour '
        + nb(l.qte) + ' ex en ' + l.nb + ' dossiers. '
        + (l.signale === 'profite' ? 'Il a été fait ' + (l.seul_porteur ? '' : 'surtout ') + 'sur ' + l.porteur + '. '
          : l.seul_porteur ? 'Il a été fait en entier ici. ' : '')
        + 'Avec ses temps saisis, ce dossier serait à '));
      p.appendChild(el('b', '', nb(eh) + ' €/h'));
      p.appendChild(document.createTextNode('.'));
      return p;
    }
    p.appendChild(el('b', '', l.signale === 'profite' ? 'Calage fait ' + (l.seul_porteur ? '' : 'surtout ') + 'sur ' + l.porteur
      : l.seul_porteur ? 'Ce dossier a porté le calage de ' + l.nb + ' dossiers' : 'Ce dossier a calé plus que sa part'));
    p.appendChild(document.createTextNode(' : ' + duree(l.calage_mn) + ' pour ' + nb(l.qte) + ' ex en ' + l.nb
      + ' dossiers. Avec sa part (' + duree(l.part_calage_mn) + '), celui-ci serait à '));
    p.appendChild(el('b', '', nb(l.cout_horaire) + ' €/h'));
    p.appendChild(document.createTextNode(' au lieu de ' + nb(eh) + ' €/h.'));
    return p;
  }

  // « Le prix n'est pas celui du devis » et, s'il existe, le devis au bon prix.
  // Servi aussi à la fenêtre, avant la validation.
  function alertePrix(p, choisir) {
    var bloc = el('div', 'rf-alerte rf-alerte-avertissement rf-alerte-prix');
    bloc.appendChild(el('div', '', p.message));
    var a = p.autre;
    if (!a) return bloc;
    var jour = String(a.date || '').slice(0, 10).split('-').reverse().join('/');
    var ligne = bloc.appendChild(el('div', 'rf-prix-autre'));
    var texte = ligne.appendChild(el('span'));
    texte.appendChild(el('b', '', nb(a.prix, 2) + ' €/mille'));
    texte.appendChild(document.createTextNode(' : ' + [String(a.fichier || '').replace(/\.xlsx?$/i, ''), a.client, jour].filter(Boolean).join(' · ')));
    if (choisir) {
      var b = ligne.appendChild(el('button', 'btn-sec', 'Prendre ce devis'));
      b.type = 'button';
      b.addEventListener('click', function () { b.disabled = true; choisir(a.id); });
    }
    return bloc;
  }

  // `choisirDevis(id)` : rattache un autre devis (bouton de l'alerte de prix).
  function monter(conteneur, entryId, choisirDevis, o) {
    if (!conteneur) return;
    conteneur.textContent = '';
    var corps = el('div', 'rf-attente', 'Calcul de la rentabilité…');
    conteneur.appendChild(corps);
    api('/api/rentabilite/planning/' + Number(entryId) + '/fiche').then(function (f) {
      if (!conteneur.isConnected) return;
      corps.replaceWith(dessiner(f, choisirDevis, o));
    }).catch(function () {
      if (!conteneur.isConnected) return;
      corps.className = 'rf-vide';
      corps.textContent = 'Rentabilité indisponible — réessayer en rouvrant le dossier.';
    });
  }

  window.MySifaRentFiche = {monter: monter, dessiner: dessiner, alertePrix: alertePrix, interrupteurCalage: interrupteurCalage, infobulle: infobulle, lienExcel: lienExcel};
})();
