/* MyProd › Outils — le parc d'outils de l'atelier, une nature par entrée de
 * la barre latérale (plaques, contre-parties, magnétiques, clichés…).
 *
 * Les natures viennent de `outil_types` (Paramètres) : aucune n'est écrite
 * ici. Chaque liste fusionne le référentiel MySifa et la liste RVGI de la
 * nature (`GET /api/prod/outils?type=`) ; les colonnes RVGI sont servies par
 * l'API. Le détail d'un outil montre ses poses et déposes relevées dans les
 * saisies (`GET /api/prod/outils/<id>/historique`).
 *
 * Lecture seule : le référentiel s'édite dans Paramètres.
 *
 * Module autonome monté dans la page (.claude/rules/url-etat.md) :
 *   MySifaProdOutils.monterDans(contenant, etat, surChange)
 *     etat      : {nature, filtre, tri, sens, outil}  (lu dans l'adresse)
 *     surChange : appelé à chaque changement avec le même objet, pour que
 *                 la page réécrive l'adresse.
 * La recherche texte reste hors adresse : c'est une saisie, pas un endroit.
 */
(function () {
  'use strict';

  var AFFICHAGE_MAX = 400;
  var FILTRES = [
    { cle: 'tous', label: 'Tous' },
    { cle: 'service', label: 'Utilisés' },
    { cle: 'a_valider', label: 'À valider' },
    { cle: 'retires', label: 'Retirés' },
  ];

  var st = {
    contenant: null,
    surChange: null,
    nature: null,
    filtre: 'tous',
    tri: null,
    sens: 'asc',
    outil: null,          // numéro de l'outil ouvert
    q: '',
    cache: {},            // nature -> réponse de l'API
    chargement: {},       // nature -> promesse
    erreur: {},
    histo: {},            // id -> réponse historique
    // Vue « Derniers utilisés »
    vue: null,            // 'derniers' ou null (parc d'une nature)
    machine: null,        // filtre du journal
    type: null,           // filtre du journal (nature)
    derniers: null,       // réponse de /api/prod/outils/derniers
    derniersLe: 0,        // horodatage du chargement
    derniersErreur: null,
  };

  // ── Utilitaires ─────────────────────────────────────────────────────
  function el(tag, props, enfants) {
    var n = document.createElement(tag);
    if (props) {
      Object.keys(props).forEach(function (k) {
        var v = props[k];
        if (v == null) return;
        if (k === 'text') n.textContent = v;
        else if (k === 'className') n.className = v;
        else if (k === 'style') n.setAttribute('style', v);
        else if (k.indexOf('on') === 0) n.addEventListener(k.slice(2), v);
        else n.setAttribute(k, v);
      });
    }
    (enfants || []).forEach(function (c) {
      if (c == null || c === false) return;
      n.appendChild(typeof c === 'string' || typeof c === 'number'
        ? document.createTextNode(String(c)) : c);
    });
    return n;
  }

  function api(url) {
    return fetch(url, { credentials: 'include' }).then(function (r) {
      if (!r.ok) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          throw new Error((j && j.detail) || ('Erreur ' + r.status));
        });
      }
      return r.json();
    });
  }

  function fDate(s) {
    var t = String(s || '').slice(0, 10);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(t)) return '—';
    return t.slice(8, 10) + '/' + t.slice(5, 7) + '/' + t.slice(0, 4);
  }

  function fDateHeure(s) {
    var d = fDate(s);
    var h = String(s || '').slice(11, 16);
    return d === '—' ? d : (h ? d + ' ' + h : d);
  }

  function fNombre(v) {
    if (v == null || v === '') return '—';
    var n = Number(v);
    if (!isFinite(n)) return String(v);
    return n.toLocaleString('fr-FR', { maximumFractionDigits: 2 });
  }

  function valeurRvgi(o, col) {
    var v = o.rvgi ? o.rvgi[col.cle] : null;
    if (v == null || v === '') return '—';
    if (col.famille === 'date') return fDate(v);
    if (col.famille === 'nombre') return fNombre(v);
    return String(v);
  }

  function ensureStyle() {
    if (document.getElementById('pout-style')) return;
    var css = [
      '.pout-tabs{display:flex;flex-wrap:wrap;background:var(--card);border:1px solid var(--border);',
      'border-radius:12px;padding:3px 16px 0;margin-bottom:14px}',
      '.pout-tab{background:transparent;border:none;border-bottom:2px solid transparent;color:var(--muted);',
      'padding:10px 2px;margin-right:24px;font-size:14px;font-weight:700;cursor:pointer;font-family:inherit}',
      '.pout-tab:hover{color:var(--text);border-bottom-color:var(--border)}',
      '.pout-tab.is-on{color:var(--text);border-bottom-color:var(--accent)}',
      '.pout-input{width:100%;box-sizing:border-box;background:var(--card);border:1px solid var(--border);',
      'border-radius:10px;padding:11px 14px;color:var(--text);font-size:14px;font-family:inherit;outline:none}',
      '.pout-input:focus{border-color:var(--accent)}',
      '.pout-card{background:var(--card);border:1px solid var(--border);border-radius:12px;overflow:auto}',
      '.pout-tbl{width:100%;border-collapse:collapse;font-size:14px}',
      '.pout-tbl th{text-align:left;font-size:11px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;',
      'color:var(--muted);padding:11px 14px;border-bottom:1px solid var(--border);white-space:nowrap;',
      'cursor:pointer;user-select:none}',
      '.pout-tbl th:hover{color:var(--text)}',
      '.pout-tbl td{padding:11px 14px;border-bottom:1px solid var(--border);color:var(--text2);white-space:nowrap}',
      '.pout-tbl tbody tr{cursor:pointer}',
      '.pout-tbl tbody tr:last-child td{border-bottom:none}',
      '.pout-tbl tbody tr:hover td{background:var(--bg);color:var(--text)}',
      '.pout-num{font-weight:800;color:var(--text)}',
      '.pout-chip{display:inline-block;font-size:11px;font-weight:700;padding:2px 9px;border-radius:20px;',
      'border:1px solid var(--border);color:var(--muted);margin-left:6px;white-space:nowrap}',
      '.pout-chip.is-warn{border-color:var(--warn);color:var(--warn)}',
      '.pout-chip.is-ok{border-color:var(--success);color:var(--success)}',
      '.pout-empty{text-align:center;color:var(--muted);font-size:14px;padding:40px 12px}',
      '.pout-note{font-size:12px;color:var(--muted);margin:10px 2px 0}',
      // Centrée dans la fenêtre : margin:auto plutôt qu'align-items:center, pour
      // qu'une fiche plus haute que l'écran défile depuis son haut au lieu
      // d'être coupée.
      '.pout-voile{position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:900;display:flex;',
      'justify-content:center;padding:32px 16px;overflow:auto;box-sizing:border-box}',
      '.pout-modal{background:var(--card);border:1px solid var(--border);border-radius:14px;width:100%;',
      'max-width:760px;padding:20px 22px;box-sizing:border-box;margin:auto 0}',
      '.pout-modal-hd{display:flex;align-items:flex-start;gap:12px;margin-bottom:14px}',
      '.pout-modal-t{font-size:20px;font-weight:800;color:var(--text)}',
      '.pout-modal-s{font-size:13px;color:var(--muted);margin-top:2px}',
      '.pout-x{margin-left:auto;background:transparent;border:1px solid var(--border);border-radius:8px;',
      'color:var(--text2);cursor:pointer;font-size:16px;line-height:1;padding:6px 10px;font-family:inherit}',
      '.pout-x:hover{color:var(--text);border-color:var(--accent)}',
      '.pout-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px;margin-bottom:16px}',
      '.pout-kv{background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:9px 12px}',
      '.pout-k{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.4px;color:var(--muted)}',
      '.pout-v{font-size:14px;font-weight:700;color:var(--text);margin-top:3px;word-break:break-word}',
      '.pout-h{font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);margin:6px 0 8px}',
      '.pout-lien{color:var(--accent);text-decoration:none;font-weight:700}',
      '.pout-lien:hover{text-decoration:underline}',
      '.pout-section{font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);margin:4px 2px 10px}',
      '.pout-machines{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px;margin-bottom:24px}',
      '.pout-machine{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:14px 16px}',
      '.pout-machine-t{font-size:15px;font-weight:800;color:var(--text);margin-bottom:8px}',
      '.pout-place{display:grid;grid-template-columns:108px minmax(0,1fr);gap:10px;align-items:start;',
      'padding:9px 0;border-top:1px solid var(--border)}',
      '.pout-machine-t + .pout-place{border-top:none}',
      '.pout-place.is-ok{cursor:pointer}',
      '.pout-place.is-ok:hover .pout-num{color:var(--accent)}',
      '.pout-place-n{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.4px;color:var(--muted);',
      'padding-top:3px;line-height:1.3}',
      '.pout-place-c{min-width:0}',
      '.pout-place-ref{font-size:16px}',
      '.pout-place-d{font-size:12px;color:var(--muted);margin-top:2px;line-height:1.35;overflow-wrap:anywhere}',
      '.pout-place-vide{font-size:13px;color:var(--muted);padding-top:2px}',
      '.pout-filtres{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px;align-items:center}',
      '.pout-pill{background:var(--card);border:1px solid var(--border);border-radius:20px;padding:5px 12px;font-size:13px;',
      'font-weight:700;color:var(--text2);cursor:pointer;font-family:inherit}',
      '.pout-pill:hover{border-color:var(--accent);color:var(--text)}',
      '.pout-pill.is-on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}',
      '.pout-sep{width:1px;height:20px;background:var(--border);margin:0 6px}',
    ].join('');
    document.head.appendChild(el('style', { id: 'pout-style', text: css }));
  }

  function signaler() {
    if (typeof st.surChange !== 'function') return;
    try {
      st.surChange({ vue: st.vue, nature: st.nature, filtre: st.filtre, tri: st.tri, sens: st.sens,
                     outil: st.outil, machine: st.machine, type: st.type });
    } catch (e) {}
  }

  // ── Données ─────────────────────────────────────────────────────────
  function charger(nature) {
    if (st.cache[nature]) return Promise.resolve(st.cache[nature]);
    if (st.chargement[nature]) return st.chargement[nature];
    st.chargement[nature] = api('/api/prod/outils?type=' + encodeURIComponent(nature))
      .then(function (r) { st.cache[nature] = r; delete st.erreur[nature]; return r; })
      .catch(function (e) { st.erreur[nature] = e.message; return null; })
      .then(function (r) { delete st.chargement[nature]; return r; });
    return st.chargement[nature];
  }

  function chargerHistorique(id) {
    if (st.histo[id]) return Promise.resolve(st.histo[id]);
    return api('/api/prod/outils/' + encodeURIComponent(id) + '/historique')
      .then(function (r) { st.histo[id] = r; return r; })
      .catch(function (e) { return { erreur: e.message, evenements: [] }; });
  }

  function correspond(o, q) {
    if (!q) return true;
    var morceaux = [o.numero, o.label];
    if (o.rvgi) Object.keys(o.rvgi).forEach(function (k) { morceaux.push(o.rvgi[k]); });
    if (o.usage) morceaux.push(o.usage.machine, o.usage.dossier);
    return morceaux.join(' ').toLowerCase().indexOf(q) !== -1;
  }

  function dansFiltre(o, filtre) {
    if (filtre === 'retires') return !o.actif;
    if (!o.actif) return false;
    if (filtre === 'service') return !!(o.usage && o.usage.nb_poses);
    if (filtre === 'a_valider') return !!o.a_valider;
    return true;
  }

  function cleTri(o, tri) {
    if (tri === 'derniere_pose') return (o.usage && o.usage.derniere_pose) || '';
    if (tri === 'nb_poses') return (o.usage && o.usage.nb_poses) || 0;
    if (tri === 'numero' || !tri) return o.numero;
    return o.rvgi ? o.rvgi[tri] : null;
  }

  function comparer(a, b) {
    if (a == null || a === '') return (b == null || b === '') ? 0 : 1;
    if (b == null || b === '') return -1;
    if (typeof a === 'number' && typeof b === 'number') return a - b;
    return String(a).localeCompare(String(b), 'fr', { numeric: true, sensitivity: 'base' });
  }

  function trier(liste) {
    var tri = st.tri, sens = st.sens === 'desc' ? -1 : 1;
    return liste.slice().sort(function (a, b) {
      var ka = cleTri(a, tri), kb = cleTri(b, tri);
      var vides = (ka == null || ka === '') - (kb == null || kb === '');
      if (vides) return vides;           // les vides toujours en bas
      var c = comparer(ka, kb) * sens;
      return c || comparer(a.numero, b.numero);
    });
  }

  // ── Rendu ───────────────────────────────────────────────────────────
  function rendre() {
    var c = st.contenant;
    if (!c || !c.isConnected) return;
    var donnees = st.cache[st.nature];
    c.innerHTML = '';
    if (!donnees) {
      c.appendChild(el('div', { className: 'pout-empty',
        text: st.erreur[st.nature] || 'Chargement…' }));
      return;
    }
    var tous = donnees.outils || [];
    var compte = {};
    FILTRES.forEach(function (f) {
      compte[f.cle] = tous.filter(function (o) { return dansFiltre(o, f.cle); }).length;
    });

    c.appendChild(el('div', { className: 'pout-tabs' }, FILTRES.map(function (f) {
      return el('button', {
        type: 'button', className: 'pout-tab' + (st.filtre === f.cle ? ' is-on' : ''),
        text: f.label + ' (' + compte[f.cle] + ')',
        onclick: function () { st.filtre = f.cle; rendreListe(); rendreOnglets(); signaler(); },
      });
    })));

    var input = el('input', {
      className: 'pout-input', type: 'text', id: 'pout-q',
      placeholder: 'Rechercher (numéro, code, client, désignation, machine, dossier)…',
    });
    input.value = st.q;
    input.addEventListener('input', function (e) { st.q = e.target.value; rendreListe(); });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { input.value = ''; st.q = ''; rendreListe(); }
    });
    c.appendChild(el('div', { style: 'margin-bottom:14px' }, [input]));
    c.appendChild(el('div', { id: 'pout-liste' }));
    rendreListe();
    rendreDetail();
  }

  function rendreOnglets() {
    var c = st.contenant;
    if (!c) return;
    var labels = FILTRES.map(function (f) { return f.cle; });
    c.querySelectorAll('.pout-tab').forEach(function (b, i) {
      b.classList.toggle('is-on', labels[i] === st.filtre);
    });
  }

  function enteteTri(cle, label) {
    var actif = (st.tri || 'numero') === cle;
    var fleche = actif ? (st.sens === 'desc' ? ' ↓' : ' ↑') : '';
    return el('th', {
      text: label + fleche,
      onclick: function () {
        if ((st.tri || 'numero') === cle) st.sens = st.sens === 'desc' ? 'asc' : 'desc';
        else { st.tri = cle; st.sens = (cle === 'derniere_pose' || cle === 'nb_poses') ? 'desc' : 'asc'; }
        if (st.tri === 'numero' && st.sens === 'asc') st.tri = null;
        rendreListe(); signaler();
      },
    });
  }

  function rendreListe() {
    var zone = document.getElementById('pout-liste');
    var donnees = st.cache[st.nature];
    if (!zone || !donnees) return;
    zone.innerHTML = '';
    var q = st.q.trim().toLowerCase();
    var cols = (donnees.rvgi && donnees.rvgi.colonnes) || [];
    var liste = trier((donnees.outils || []).filter(function (o) {
      return dansFiltre(o, st.filtre) && correspond(o, q);
    }));

    if (!liste.length) {
      zone.appendChild(el('div', { className: 'pout-card' }, [el('div', { className: 'pout-empty',
        text: q ? 'Aucun résultat pour « ' + st.q.trim() + ' »'
                : (st.filtre === 'tous' ? 'Aucun outil recensé pour cette nature.'
                                        : 'Aucun outil dans cette liste.') })]));
    } else {
      var entetes = [enteteTri('numero', 'N°')]
        .concat(cols.map(function (col) { return enteteTri(col.cle, col.label); }))
        .concat([enteteTri('nb_poses', 'Poses MySifa'), enteteTri('derniere_pose', 'Dernière pose'),
                 el('th', { text: 'Machine · dossier', style: 'cursor:default' })]);
      var lignes = liste.slice(0, AFFICHAGE_MAX).map(function (o) {
        var numero = el('td', {}, [el('span', { className: 'pout-num', text: o.numero })]);
        if (o.a_valider) numero.appendChild(el('span', { className: 'pout-chip is-warn', text: 'à valider' }));
        if (!o.actif) numero.appendChild(el('span', { className: 'pout-chip', text: 'retiré' }));
        if (o.usage && o.usage.en_place) numero.appendChild(el('span', { className: 'pout-chip is-ok', text: 'en place' }));
        if (o.label && !o.rvgi) numero.appendChild(el('div', { style: 'font-size:12px;color:var(--muted)', text: o.label }));
        var u = o.usage || {};
        var tr = el('tr', { onclick: function () { ouvrir(o.numero); } },
          [numero]
            .concat(cols.map(function (col) { return el('td', { text: valeurRvgi(o, col) }); }))
            .concat([
              el('td', { text: u.nb_poses ? String(u.nb_poses) : '—' }),
              el('td', { text: fDate(u.derniere_pose) }),
              el('td', { text: [u.machine, u.dossier].filter(Boolean).join(' · ') || '—' }),
            ]));
        return tr;
      });
      zone.appendChild(el('div', { className: 'pout-card' }, [
        el('table', { className: 'pout-tbl' }, [
          el('thead', {}, [el('tr', {}, entetes)]),
          el('tbody', {}, lignes),
        ]),
      ]));
      if (liste.length > AFFICHAGE_MAX) {
        zone.appendChild(el('div', { className: 'pout-note',
          text: AFFICHAGE_MAX + ' outils affichés sur ' + liste.length + '. Affinez la recherche.' }));
      }
    }
    var notes = [];
    if (donnees.rvgi && donnees.rvgi.source && !donnees.rvgi.disponible) {
      notes.push('Miroir RVGI indisponible : seuls les outils connus de MySifa sont listés.');
    }
    if (donnees.rvgi && !donnees.rvgi.source) {
      notes.push('Aucune liste RVGI pour cette nature : seuls les outils connus de MySifa sont listés.');
    }
    notes.push('Lecture seule. Le référentiel s\'édite dans Paramètres › Outils.');
    zone.appendChild(el('div', { className: 'pout-note', text: notes.join(' ') }));
  }

  // ── Détail d'un outil ───────────────────────────────────────────────
  function trouver(numero) {
    var d = st.cache[st.nature];
    if (!d || !numero) return null;
    var n = String(numero).toLowerCase();
    return (d.outils || []).filter(function (o) { return o.numero.toLowerCase() === n; })[0] || null;
  }

  function ouvrir(numero) {
    st.outil = numero;
    rendreDetail();
    signaler();
  }

  function fermer() {
    st.outil = null;
    rendreDetail();
    signaler();
  }

  function onEchap(e) { if (e.key === 'Escape') fermer(); }

  function rendreDetail() {
    var ancien = document.getElementById('pout-detail');
    if (ancien) ancien.remove();
    document.removeEventListener('keydown', onEchap);
    if (!st.outil || !st.contenant || !st.contenant.isConnected) return;
    var o = trouver(st.outil);
    var donnees = st.cache[st.nature];
    if (!o) return;  // numéro inconnu (adresse tapée à la main) : rien à ouvrir

    var type = (donnees && donnees.type) || {};
    var etat = !o.actif ? 'Retiré' : (o.a_valider ? 'À valider' : (o.local ? 'Au référentiel' : 'RVGI uniquement'));
    var kv = function (k, v) {
      return el('div', { className: 'pout-kv' }, [
        el('div', { className: 'pout-k', text: k }),
        el('div', { className: 'pout-v', text: v == null || v === '' ? '—' : String(v) }),
      ]);
    };
    var cols = (donnees.rvgi && donnees.rvgi.colonnes) || [];
    var u = o.usage || {};
    var grille = [kv('État MySifa', etat)];
    if (o.label) grille.push(kv('Libellé', o.label));
    cols.forEach(function (col) { grille.push(kv(col.label, valeurRvgi(o, col))); });
    grille.push(kv('Poses MySifa', u.nb_poses || 0));
    grille.push(kv('Dernière pose', fDateHeure(u.derniere_pose)));
    if (u.machine) grille.push(kv(u.en_place ? 'En place sur' : 'Dernière machine', u.machine));
    if (o.cree_par) grille.push(kv('Créé par', o.cree_par + (o.created_at ? ' · ' + fDate(o.created_at) : '')));

    var histo = el('div', {}, [el('div', { className: 'pout-empty', text: o.id ? 'Chargement…'
      : 'Jamais monté depuis MySifa : aucune pose relevée dans les saisies.' })]);

    var modal = el('div', { className: 'pout-modal', role: 'dialog', 'aria-modal': 'true' }, [
      el('div', { className: 'pout-modal-hd' }, [
        el('div', {}, [
          el('div', { className: 'pout-modal-t', text: (type.label || 'Outil') + ' ' + o.numero }),
          el('div', { className: 'pout-modal-s', text: o.rvgi ? 'Connu de RVGI' + (o.local ? ' et de MySifa' : '') : 'Connu de MySifa uniquement' }),
        ]),
        el('button', { type: 'button', className: 'pout-x', title: 'Fermer', text: '×', onclick: function () { fermer(); } }),
      ]),
      el('div', { className: 'pout-grid' }, grille),
      el('div', { className: 'pout-h', text: 'Poses et déposes' }),
      histo,
    ]);
    var voile = el('div', { className: 'pout-voile', id: 'pout-detail' }, [modal]);
    voile.addEventListener('mousedown', function (e) { if (e.target === voile) fermer(); });
    document.body.appendChild(voile);
    document.addEventListener('keydown', onEchap);

    if (o.id) {
      chargerHistorique(o.id).then(function (r) {
        if (!histo.isConnected) return;
        histo.innerHTML = '';
        var ev = (r && r.evenements) || [];
        if (r && r.erreur) { histo.appendChild(el('div', { className: 'pout-empty', text: r.erreur })); return; }
        if (!ev.length) {
          histo.appendChild(el('div', { className: 'pout-empty', text: 'Aucune pose relevée dans les saisies.' }));
          return;
        }
        histo.appendChild(el('div', { className: 'pout-card' }, [el('table', { className: 'pout-tbl' }, [
          el('thead', {}, [el('tr', {}, ['Date', 'Mouvement', 'Machine', 'Dossier', 'Conducteur']
            .map(function (t) { return el('th', { text: t, style: 'cursor:default' }); }))]),
          el('tbody', {}, ev.map(function (e) {
            var mvt = e.sens === 'monte'
              ? (e.origine === 'demarrage' ? 'Monté au démarrage' : 'Monté')
              : 'Démonté';
            if (e.origine === 'demarrage' && e.conforme === false) mvt += ' · différent de la fiche';
            var dossier = el('td', {});
            if (e.dossier) {
              dossier.appendChild(el('a', {
                className: 'pout-lien', text: e.dossier,
                href: '/prod?page=traceabilite&dossier=' + encodeURIComponent(e.dossier),
              }));
            } else dossier.textContent = '—';
            return el('tr', { style: 'cursor:default' }, [
              el('td', { text: fDateHeure(e.date) }),
              el('td', { text: mvt }),
              el('td', { text: e.machine || '—' }),
              dossier,
              el('td', { text: e.operateur || '—' }),
            ]);
          })),
        ])]));
      });
    }
  }

  // ── Vue « Derniers utilisés » ────────────────────────────────────────
  var DERNIERS_FRAIS_MS = 60000;

  function chargerDerniers(force) {
    if (!force && st.derniers && Date.now() - st.derniersLe < DERNIERS_FRAIS_MS) {
      return Promise.resolve(st.derniers);
    }
    return api('/api/prod/outils/derniers')
      .then(function (r) { st.derniers = r; st.derniersLe = Date.now(); st.derniersErreur = null; return r; })
      .catch(function (e) { st.derniersErreur = e.message; return null; });
  }

  // Un outil cliqué ouvre sa fiche dans la liste de sa nature.
  function allerOutil(p) {
    st.vue = null; st.nature = p.nature.cle; st.outil = p.numero;
    st.filtre = 'tous'; st.tri = null; st.sens = 'asc';
    st.machine = null; st.type = null;
    signaler();
  }

  function detailPose(p) {
    var bouts = [fDate(p.date)];
    if (p.dossier) bouts.push(p.dossier);
    return bouts.join(' · ');
  }

  // Une ligne par nature : la référence en place, ou pourquoi on ne la
  // connaît pas. Le texte long passe à la ligne, jamais au-delà de la carte.
  function ligneEnPlace(l) {
    var nom = el('div', { className: 'pout-place-n', text: l.nature.label });
    var p = l.pose;
    if (l.etat === 'ok' && p) {
      var detail = 'Depuis le ' + fDateHeure(p.date) + (p.dossier ? ' · ' + p.dossier : '');
      var contenu = [
        el('div', {}, [el('span', { className: 'pout-num pout-place-ref', text: p.numero || '—' })]),
        el('div', { className: 'pout-place-d', title: detail, text: detail }),
      ];
      if (l.seconde) {
        var sec = '2e ' + l.nature.label.toLowerCase() + ' de la fiche : ' + l.seconde;
        contenu.push(el('div', { className: 'pout-place-d', title: sec, text: sec }));
      }
      return el('div', { className: 'pout-place is-ok', title: 'Ouvrir la fiche', onclick: function () { allerOutil(p); } },
        [nom, el('div', { className: 'pout-place-c' }, contenu)]);
    }
    var vide;
    if (l.etat === 'sans_saisie') {
      vide = [
        el('div', {}, [el('span', { className: 'pout-chip is-warn', style: 'margin-left:0', text: 'Indisponible' })]),
        el('div', { className: 'pout-place-d', text: 'Pas de saisie de cet outil dans SaisieProd.' }),
      ];
      if (l.derniere_connue) {
        var dc = 'Dernière pose connue : ' + (l.derniere_connue.numero || '—') + ' le ' + fDate(l.derniere_connue.date);
        vide.push(el('div', { className: 'pout-place-d', title: dc, text: dc }));
      }
    } else {
      vide = [el('div', { className: 'pout-place-vide', text: 'Aucune référence saisie sur cette machine.' })];
    }
    return el('div', { className: 'pout-place' }, [nom, el('div', { className: 'pout-place-c' }, vide)]);
  }

  function rendreDerniers() {
    var c = st.contenant;
    if (!c || !c.isConnected) return;
    c.innerHTML = '';
    var d = st.derniers;
    if (!d) {
      c.appendChild(el('div', { className: 'pout-empty', text: st.derniersErreur || 'Chargement…' }));
      return;
    }

    // En place maintenant
    c.appendChild(el('div', { className: 'pout-section', text: 'En place maintenant' }));
    if (!d.en_place.length) {
      c.appendChild(el('div', { className: 'pout-card', style: 'margin-bottom:24px' },
        [el('div', { className: 'pout-empty', text: 'Aucun outil relevé sur les machines.' })]));
    } else {
      c.appendChild(el('div', { className: 'pout-machines' }, d.en_place.map(function (m) {
        return el('div', { className: 'pout-machine' }, [
          el('div', { className: 'pout-machine-t', text: m.machine }),
        ].concat(m.lignes.map(ligneEnPlace)));
      })));
    }

    // Journal des poses
    c.appendChild(el('div', { className: 'pout-section', text: 'Journal des poses' }));
    var naturesPresentes = d.natures.filter(function (n) {
      return d.journal.some(function (p) { return p.nature.cle === n.cle; });
    });
    var pill = function (label, actif, fn) {
      return el('button', { type: 'button', className: 'pout-pill' + (actif ? ' is-on' : ''), text: label, onclick: fn });
    };
    var filtres = [pill('Toutes machines', !st.machine, function () { st.machine = null; rendreDerniers(); signaler(); })]
      .concat(d.machines.map(function (m) {
        return pill(m, st.machine === m, function () { st.machine = m; rendreDerniers(); signaler(); });
      }));
    if (naturesPresentes.length > 1) {
      filtres.push(el('span', { className: 'pout-sep' }));
      filtres.push(pill('Tous outils', !st.type, function () { st.type = null; rendreDerniers(); signaler(); }));
      naturesPresentes.forEach(function (n) {
        filtres.push(pill(n.label, st.type === n.cle, function () { st.type = n.cle; rendreDerniers(); signaler(); }));
      });
    }
    c.appendChild(el('div', { className: 'pout-filtres' }, filtres));

    var lignes = d.journal.filter(function (p) {
      return (!st.machine || p.machine === st.machine) && (!st.type || p.nature.cle === st.type);
    });
    if (!lignes.length) {
      c.appendChild(el('div', { className: 'pout-card' }, [el('div', { className: 'pout-empty',
        text: 'Aucune pose relevée pour ces filtres.' })]));
    } else {
      c.appendChild(el('div', { className: 'pout-card' }, [el('table', { className: 'pout-tbl' }, [
        el('thead', {}, [el('tr', {}, ['Date', 'Outil', 'N°', 'Remplace', 'Machine', 'Dossier', 'Conducteur', 'Saisie']
          .map(function (t) { return el('th', { text: t, style: 'cursor:default' }); }))]),
        el('tbody', {}, lignes.map(function (p) {
          var num = el('td', {}, [el('span', { className: 'pout-num', text: p.numero || '—' })]);
          if (p.origine === 'demarrage' && p.conforme === false) {
            num.appendChild(el('span', { className: 'pout-chip is-warn', text: 'différent de la fiche' }));
          }
          var dossier = el('td', {});
          if (p.dossier) {
            dossier.appendChild(el('a', {
              className: 'pout-lien', text: p.dossier,
              href: '/prod?page=traceabilite&dossier=' + encodeURIComponent(p.dossier),
              onclick: function (e) { e.stopPropagation(); },
            }));
          } else dossier.textContent = '—';
          return el('tr', { title: 'Ouvrir la fiche de l\'outil', onclick: function () { allerOutil(p); } }, [
            el('td', { text: fDateHeure(p.date) }),
            el('td', { text: p.nature.label }),
            num,
            el('td', { text: p.remplace || '—' }),
            el('td', { text: p.machine || '—' }),
            dossier,
            el('td', { text: p.operateur || '—' }),
            el('td', { text: p.origine === 'demarrage' ? 'Démarrage dossier' : 'Changement d\'outil' }),
          ]);
        })),
      ])]));
    }
    c.appendChild(el('div', { className: 'pout-note', text:
      'Relevé dans les saisies : outils confirmés au démarrage d\'un dossier et changements d\'outil. '
      + 'Un démarrage remplace les outils confirmés au démarrage précédent sur la machine. '
      + d.journal.length + ' dernières poses.' }));
  }

  // ── Montage ─────────────────────────────────────────────────────────
  function monterDans(contenant, etat, surChange) {
    ensureStyle();
    etat = etat || {};
    var natureChange = etat.nature !== st.nature;
    st.contenant = contenant;
    st.surChange = surChange || null;
    st.nature = etat.nature || null;
    st.filtre = FILTRES.some(function (f) { return f.cle === etat.filtre; }) ? etat.filtre : 'tous';
    st.tri = etat.tri || null;
    st.sens = etat.sens === 'desc' ? 'desc' : 'asc';
    st.outil = etat.outil || null;
    if (natureChange) st.q = '';
    var vueChange = (etat.vue || null) !== st.vue;
    st.vue = etat.vue === 'derniers' ? 'derniers' : null;
    st.machine = etat.machine || null;
    st.type = etat.type || null;
    if (st.vue === 'derniers') {
      rendreDetail();  // aucune fiche ouverte sur cette vue
      rendreDerniers();
      chargerDerniers(vueChange).then(function () { if (st.vue === 'derniers') rendreDerniers(); });
      return;
    }
    if (!st.nature) {
      contenant.innerHTML = '';
      contenant.appendChild(el('div', { className: 'pout-empty', text: 'Aucune nature d\'outil active.' }));
      return;
    }
    var focus = document.activeElement && document.activeElement.id === 'pout-q';
    rendre();
    if (!st.cache[st.nature]) {
      var nature = st.nature;
      charger(nature).then(function () { if (st.nature === nature) rendre(); });
    } else if (focus) {
      var n = document.getElementById('pout-q');
      if (n) { n.focus(); try { n.setSelectionRange(n.value.length, n.value.length); } catch (e) {} }
    }
  }

  window.MySifaProdOutils = {
    monterDans: monterDans,
    natures: function () { return api('/api/prod/outils/natures'); },
    // La page démonte le module quand elle change de page : la fenêtre de
    // détail vit sur body, hors du contenant reconstruit.
    demonter: function () {
      var d = document.getElementById('pout-detail');
      if (d) d.remove();
      document.removeEventListener('keydown', onEchap);
      st.contenant = null;
    },
  };
})();
