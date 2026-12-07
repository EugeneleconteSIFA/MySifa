/* MyProd › Outils — le parc d'outils de l'atelier, une nature par entrée de
 * la barre latérale (plaques, contre-parties, magnétiques, clichés…).
 *
 * Les natures viennent de `outil_types` (Paramètres) : aucune n'est écrite
 * ici. Chaque liste fusionne le référentiel MySifa et la liste RVGI de la
 * nature (`GET /api/prod/outils?type=`) ; les colonnes RVGI sont servies par
 * l'API. Le détail d'un outil montre ses poses et déposes relevées dans les
 * saisies (`GET /api/prod/outils/<id>/historique`).
 *
 * Le référentiel s'édite dans Paramètres. Seuls l'état d'un outil (neuf, en
 * service, usé, HS) et les notes se saisissent ici, sur sa fiche
 * (`POST /api/prod/outils/constat`). Les commentaires des conducteurs au
 * changement d'outil s'y affichent aussi.
 *
 * Chaque nature a deux onglets : Historique (outil en place par machine et
 * journal des poses, 50 par page) et Liste (le parc). La Vue générale
 * (`vue=derniers`) montre la même chose toutes natures confondues.
 *
 * Module autonome monté dans la page (.claude/rules/url-etat.md) :
 *   MySifaProdOutils.monterDans(contenant, etat, surChange)
 *     etat      : {vue, nature, onglet, filtre, tri, sens, outil, machine, type}
 *                 (lu dans l'adresse)
 *     surChange : appelé à chaque changement avec le même objet, pour que
 *                 la page réécrive l'adresse.
 * La recherche texte et la page du journal restent hors adresse.
 */
(function () {
  'use strict';

  var AFFICHAGE_MAX = 400;
  var FILTRES = [
    { cle: 'tous', label: 'Tous' },
    { cle: 'service', label: 'Utilisés' },
    { cle: 'usure', label: 'Usure' },
    { cle: 'commentes', label: 'Commentés' },
    { cle: 'a_valider', label: 'À valider' },
    { cle: 'retires', label: 'Retirés' },
  ];
  // Neuf, En service, À surveiller se déduisent des saisies ; Usé et HS se
  // déclarent (décision du 07/12/2026). Rang = ordre d'usure, pour le tri.
  var RANG_ETAT = { inutilise: 1, neuf: 2, en_service: 3, a_surveiller: 4, use: 5, hs: 6 };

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
    onglet: 'historique', // onglet d'une nature : 'historique' ou 'liste'
    // Vue générale et onglet Historique
    vue: null,            // 'derniers' (Vue générale) ou null (une nature)
    machine: null,        // filtre du journal
    type: null,           // filtre du journal (nature), Vue générale seulement
    jpage: 1,             // page du journal (hors adresse)
    tb: null,             // réponse de /api/prod/outils/derniers
    tbCle: null,          // requête qui a produit `tb`
    tbLe: 0,              // horodatage du chargement
    tbErreur: null,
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

  function apiEcrire(url, corps) {
    return fetch(url, {
      method: 'POST', credentials: 'include',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corps),
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error((j && j.detail) || ('Erreur ' + r.status));
        return j;
      });
    });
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

  function fMetres(v) {
    var n = Number(v) || 0;
    return Math.round(n).toLocaleString('fr-FR') + ' m';
  }

  // En-tête du métrage : sans la date de début, le chiffre n'a pas de sens.
  function phraseMetrage(m, court) {
    if (!m || !m.debut_donnees) return 'Métrage : aucun relevé de compteur exploitable.';
    var t = 'Métrage compté depuis le ' + fDate(m.debut_donnees) + ', calage compris';
    t += m.debut_saisie ? ' · plaque confirmée en saisie depuis le ' + fDate(m.debut_saisie)
      + ', avant : d\'après la fiche technique' : ' · plaque d\'après la fiche technique';
    if (court) return t + '.';
    var reste = [];
    if (m.sans_plaque && m.sans_plaque.metres) {
      reste.push(fMetres(m.sans_plaque.metres) + ' sans plaque connue');
    }
    if (m.nb_ecartes) reste.push(m.nb_ecartes + ' relevé' + (m.nb_ecartes > 1 ? 's' : '') + ' écarté' + (m.nb_ecartes > 1 ? 's' : ''));
    return t + (reste.length ? ' · ' + reste.join(' · ') : '') + '.';
  }

  function valeurRvgi(o, col) {
    var v = o.rvgi ? o.rvgi[col.cle] : null;
    if (v == null || v === '') return '—';
    if (col.famille === 'date') return fDate(v);
    if (col.famille === 'nombre') return fNombre(v);
    return String(v);
  }

  // Une colonne RVGI presque toujours vide (code : 181 outils sur 2 696,
  // client : 253, relevé du 07/12/2026) encombre la liste sans rien dire :
  // elle n'est montrée que si au moins un outil sur cinq la renseigne. La
  // recherche la lit toujours, et la fiche la montre dès qu'elle est remplie.
  var COLONNE_TAUX_MIN = 0.2;

  function colonnesUtiles(donnees) {
    var cols = (donnees.rvgi && donnees.rvgi.colonnes) || [];
    var outils = (donnees.outils || []).filter(function (o) { return o.rvgi; });
    if (!outils.length) return cols;
    return cols.filter(function (col) {
      var n = outils.filter(function (o) { var v = o.rvgi[col.cle]; return v != null && v !== ''; }).length;
      return n / outils.length >= COLONNE_TAUX_MIN;
    });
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
      '.pout-machines{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px;margin-bottom:24px}',
      '.pout-machine{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:14px 16px}',
      '.pout-machine-t{font-size:15px;font-weight:800;color:var(--text);margin-bottom:8px}',
      '.pout-place{display:grid;grid-template-columns:108px minmax(0,1fr);gap:10px;align-items:start;',
      'padding:9px 0;border-top:1px solid var(--border)}',
      '.pout-machine-t + .pout-place{border-top:none}',
      '.pout-machines.is-compact{grid-template-columns:repeat(auto-fit,minmax(260px,1fr))}',
      '.pout-place.is-seule{grid-template-columns:minmax(0,1fr);padding-top:2px}',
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
      '.pout-etat{display:inline-block;font-size:12px;font-weight:700;padding:2px 10px;border-radius:20px;',
      'border:1px solid var(--border);color:var(--text2);white-space:nowrap}',
      '.pout-etat.is-ok{border-color:var(--success);color:var(--success)}',
      '.pout-etat.is-warn{border-color:var(--warn);color:var(--warn)}',
      '.pout-etat.is-danger{border-color:var(--danger);color:var(--danger)}',
      '.pout-constat{background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:12px 14px;margin-bottom:16px}',
      '.pout-choix{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 10px}',
      '.pout-choix .pout-pill.is-actuel{border-style:dashed}',
      '.pout-zone{width:100%;box-sizing:border-box;min-height:60px;resize:vertical;background:var(--card);',
      'border:1px solid var(--border);border-radius:8px;padding:8px 10px;color:var(--text);font-size:14px;font-family:inherit;outline:none}',
      '.pout-zone:focus{border-color:var(--accent)}',
      '.pout-actions{display:flex;align-items:center;gap:10px;margin-top:8px}',
      '.pout-msg{font-size:13px;color:var(--muted)}',
      '.pout-msg.is-err{color:var(--danger)}',
      '.pout-btn.is-accent{background:var(--accent);border-color:var(--accent);color:#fff}',
      '.pout-coms{display:flex;flex-direction:column;gap:8px;margin-bottom:16px}',
      '.pout-com{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:9px 12px}',
      '.pout-com-t{font-size:14px;color:var(--text);white-space:pre-wrap;overflow-wrap:break-word}',
      '.pout-com-m{font-size:12px;color:var(--muted);margin-top:4px}',
      '.pout-vues{display:inline-flex;gap:4px;background:var(--card);border:1px solid var(--border);',
      'border-radius:12px;padding:4px;margin-bottom:16px}',
      '.pout-vue{background:transparent;border:none;border-radius:9px;padding:8px 18px;font-size:14px;font-weight:700;',
      'color:var(--muted);cursor:pointer;font-family:inherit}',
      '.pout-vue:hover{color:var(--text)}',
      '.pout-vue.is-on{background:var(--accent-bg);color:var(--accent)}',
      // Journal : les cellules passent à la ligne pour tenir dans la largeur
      // de la page, plutôt que d'élargir le tableau.
      '.pout-tbl.is-souple td{white-space:normal;overflow-wrap:break-word;vertical-align:top}',
      '.pout-tbl.is-souple td.is-court{white-space:nowrap}',
      '.pout-pages{display:flex;align-items:center;justify-content:flex-end;flex-wrap:wrap;gap:8px;margin-bottom:10px}',
      '.pout-pages-i{font-size:13px;color:var(--muted);margin-right:auto}',
      '.pout-btn{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:7px 14px;font-size:13px;',
      'font-weight:700;color:var(--text2);cursor:pointer;font-family:inherit}',
      '.pout-btn:hover:not([disabled]){border-color:var(--accent);color:var(--text)}',
      '.pout-btn[disabled]{opacity:.45;cursor:default}',
    ].join('');
    document.head.appendChild(el('style', { id: 'pout-style', text: css }));
  }

  function signaler() {
    if (typeof st.surChange !== 'function') return;
    try {
      st.surChange({ vue: st.vue, nature: st.nature, onglet: st.onglet, filtre: st.filtre, tri: st.tri, sens: st.sens,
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
    if (filtre === 'usure') return !!(o.etat && (o.etat.cle === 'use' || o.etat.cle === 'hs' || o.etat.cle === 'a_surveiller'));
    if (filtre === 'commentes') return !!o.nb_commentaires;
    return true;
  }

  function cleTri(o, tri) {
    if (tri === 'derniere_pose') return (o.usage && o.usage.derniere_pose) || '';
    if (tri === 'nb_poses') return (o.usage && o.usage.nb_poses) || 0;
    if (tri === 'etat') return o.etat ? RANG_ETAT[o.etat.cle] || null : null;
    if (tri === 'commentaires') return o.nb_commentaires || null;
    if (tri === 'metrage') return (o.metrage && o.metrage.total) || null;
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
  // Une nature : onglets Historique / Liste, puis le contenu de l'onglet.
  function rendre() {
    var c0 = st.contenant;
    if (!c0 || !c0.isConnected) return;
    c0.innerHTML = '';
    var donnees = st.cache[st.nature];
    var nb = donnees ? (donnees.outils || []).filter(function (o) { return o.actif; }).length : null;
    var onglet = function (cle, label) {
      return el('button', {
        type: 'button', className: 'pout-vue' + (st.onglet === cle ? ' is-on' : ''), text: label,
        onclick: function () {
          if (st.onglet === cle) return;
          st.onglet = cle;
          rendre();
          signaler();
        },
      });
    };
    c0.appendChild(el('div', { className: 'pout-vues' }, [
      onglet('historique', 'Historique'),
      onglet('liste', 'Liste des outils' + (nb != null ? ' (' + nb + ')' : '')),
    ]));
    var c = el('div', { id: 'pout-corps' });
    c0.appendChild(c);
    if (st.onglet === 'historique') {
      rendreTableauDeBord(c);
      rendreDetail();
      return;
    }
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
        else { st.tri = cle; st.sens = (cle === 'derniere_pose' || cle === 'nb_poses' || cle === 'etat' || cle === 'commentaires' || cle === 'metrage') ? 'desc' : 'asc'; }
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
    var cols = colonnesUtiles(donnees);
    var liste = trier((donnees.outils || []).filter(function (o) {
      return dansFiltre(o, st.filtre) && correspond(o, q);
    }));

    if (!liste.length) {
      zone.appendChild(el('div', { className: 'pout-card' }, [el('div', { className: 'pout-empty',
        text: q ? 'Aucun résultat pour « ' + st.q.trim() + ' »'
                : (st.filtre === 'tous' ? 'Aucun outil recensé pour cette nature.'
                                        : 'Aucun outil dans cette liste.') })]));
    } else {
      var avecMetrage = !!donnees.metrage;
      var entetes = [enteteTri('numero', 'N°'), enteteTri('etat', 'État'), enteteTri('commentaires', 'Comm.')]
        .concat(avecMetrage ? [enteteTri('metrage', 'Métrage')] : [])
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
          [numero, el('td', {}, [badgeEtat(o.etat)]),
           el('td', { text: o.nb_commentaires ? String(o.nb_commentaires) : '—',
                      title: o.nb_commentaires ? o.nb_commentaires + ' commentaire(s) : voir la fiche' : null })]
            .concat(avecMetrage ? [celluleMetrage(o.metrage)] : [])
            .concat(cols.map(function (col) { return el('td', { text: valeurRvgi(o, col) }); }))
            .concat([
              el('td', { text: u.nb_poses ? String(u.nb_poses) : '—' }),
              el('td', { text: fDate(u.derniere_pose) }),
              el('td', { text: [u.machine, u.dossier].filter(Boolean).join(' · ') || '—' }),
            ]));
        return tr;
      });
      if (avecMetrage) {
        zone.appendChild(el('div', { className: 'pout-note pout-metrage-note', text: phraseMetrage(donnees.metrage) }));
      }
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
    notes.push('État et commentaires se saisissent sur la fiche d\'un outil. Le référentiel s\'édite dans Paramètres › Outils.');
    zone.appendChild(el('div', { className: 'pout-note', text: notes.join(' ') }));
  }

  function celluleMetrage(m) {
    if (!m || !m.total) return el('td', { style: 'color:var(--muted)', text: '—' });
    var td = el('td', { style: 'white-space:nowrap', text: fMetres(m.total) });
    if (m.fiche) {
      td.title = fMetres(m.saisi) + ' confirmés en saisie, ' + fMetres(m.fiche) + ' d\'après la fiche technique';
      if (!m.saisi) td.appendChild(el('span', { className: 'pout-chip', text: 'fiche' }));
      else td.appendChild(el('span', { className: 'pout-chip', text: 'en partie fiche' }));
    }
    return td;
  }

  // Section « Métrage » de la fiche : total, répartition, dossier par dossier.
  function rendreMetrage(zone, m, sansDetail) {
    zone.innerHTML = '';
    if (!m) { zone.appendChild(el('div', { className: 'pout-msg', text: 'Indisponible.' })); return; }
    zone.appendChild(el('div', { className: 'pout-msg', style: 'margin-bottom:8px', text: phraseMetrage(m, true) }));
    var grille = [
      ['Total', fMetres(m.total)],
      ['Confirmé en saisie', fMetres(m.saisi)],
      ['D\'après la fiche', fMetres(m.fiche)],
    ];
    if (m.nb_dossiers != null) grille.push(['Dossiers', String(m.nb_dossiers)]);
    if (m.premiere) grille.push(['Période', fDate(m.premiere) + ' → ' + fDate(m.derniere)]);
    zone.appendChild(el('div', { className: 'pout-grid' }, grille.map(function (kv) {
      return el('div', { className: 'pout-kv' }, [el('div', { className: 'pout-k', text: kv[0] }),
                                                   el('div', { className: 'pout-v', text: kv[1] })]);
    })));
    if (sansDetail) return;
    var segs = m.segments || [];
    if (segs.length) {
      zone.appendChild(el('div', { className: 'pout-card', style: 'margin-top:10px;max-height:320px;overflow:auto' }, [
        el('table', { className: 'pout-tbl' }, [
          el('thead', {}, [el('tr', {}, ['Dossier', 'Machine', 'Période', 'Mètres', 'Plaque d\'après']
            .map(function (t) { return el('th', { text: t, style: 'cursor:default' }); }))]),
          el('tbody', {}, segs.map(function (sg) {
            var metres = el('td', { style: 'white-space:nowrap', text: fMetres(sg.metres) });
            if (sg.hors_dossier) {
              metres.title = 'dont ' + fMetres(sg.hors_dossier) + ' relevés entre deux dossiers (compteur de fin recopié, ou calage avant le démarrage suivant)';
              metres.appendChild(el('div', { style: 'font-size:11px;color:var(--muted)', text: 'dont ' + fMetres(sg.hors_dossier) + ' entre deux dossiers' }));
            }
            return el('tr', { style: 'cursor:default' }, [
              el('td', { text: sg.dossier || '—' }),
              el('td', { text: sg.machine || '—' }),
              el('td', { style: 'white-space:nowrap', text: fDate(sg.debut) === fDate(sg.fin)
                ? fDate(sg.debut) : fDate(sg.debut) + ' → ' + fDate(sg.fin) }),
              metres,
              el('td', { text: sg.origine === 'saisie' ? 'la saisie' : 'la fiche' }),
            ]);
          })),
        ]),
      ]));
    }
    var ec = m.ecartes_outil || [];
    if (ec.length) {
      zone.appendChild(el('div', { className: 'pout-msg', style: 'margin-top:10px', text:
        'Non comptés (relevé de compteur incohérent, à vérifier dans les saisies) : ' + ec.map(function (e) {
          return (e.dossier || '—') + ' · ' + e.machine + ' · ' + fDateHeure(e.fin) + ' · ' + e.raison;
        }).join(' ; ') }));
    }
  }

  function badgeEtat(e) {
    if (!e) return el('span', { style: 'color:var(--muted)', text: '—' });
    return el('span', { className: 'pout-etat is-' + e.ton, text: e.label, title: sourceEtat(e) });
  }

  function sourceEtat(e) {
    if (e.origine === 'constat') {
      return 'Déclaré' + (e.par ? ' par ' + e.par : '') + (e.le ? ' le ' + fDateHeure(e.le) : '') + '.';
    }
    return 'D\'après les saisies' + (e.detail ? ' : ' + e.detail.charAt(0).toLowerCase() + e.detail.slice(1) : '.');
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
    var nature = st.nature;
    charger(nature).then(function () { if (st.nature === nature) rendreDetail(); });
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
    var grille = [kv('Référentiel', etat)];
    if (o.label) grille.push(kv('Libellé', o.label));
    cols.forEach(function (col) {
      if (valeurRvgi(o, col) !== '—') grille.push(kv(col.label, valeurRvgi(o, col)));
    });
    grille.push(kv('Poses MySifa', u.nb_poses || 0));
    grille.push(kv('Dernière pose', fDateHeure(u.derniere_pose)));
    if (u.machine) grille.push(kv(u.en_place ? 'En place sur' : 'Dernière machine', u.machine));
    if (o.cree_par) grille.push(kv('Créé par', o.cree_par + (o.created_at ? ' · ' + fDate(o.created_at) : '')));

    var histo = el('div', {}, [el('div', { className: 'pout-empty', text: o.id ? 'Chargement…'
      : 'Jamais monté depuis MySifa : aucune pose relevée dans les saisies.' })]);
    var coms = el('div', { className: 'pout-coms' }, [el('div', { className: 'pout-msg', text: o.id ? 'Chargement…'
      : 'Aucun commentaire.' })]);
    var metrage = null;
    if (donnees && donnees.metrage) {
      metrage = el('div', {});
      if (o.id) metrage.appendChild(el('div', { className: 'pout-msg', text: 'Chargement…' }));
      else rendreMetrage(metrage, Object.assign({}, donnees.metrage, o.metrage || {}), true);
    }

    var modal = el('div', { className: 'pout-modal', role: 'dialog', 'aria-modal': 'true' }, [
      el('div', { className: 'pout-modal-hd' }, [
        el('div', {}, [
          el('div', { className: 'pout-modal-t', text: (type.label || 'Outil') + ' ' + o.numero }),
          el('div', { className: 'pout-modal-s', text: o.rvgi ? 'Connu de RVGI' + (o.local ? ' et de MySifa' : '') : 'Connu de MySifa uniquement' }),
        ]),
        el('button', { type: 'button', className: 'pout-x', title: 'Fermer', text: '×', onclick: function () { fermer(); } }),
      ]),
      el('div', { className: 'pout-grid' }, grille),
    ].concat(metrage ? [el('div', { className: 'pout-h', text: 'Métrage' }), metrage] : []).concat([
      el('div', { className: 'pout-h', text: 'État de l\'outil' }),
      formConstat(o, donnees),
      el('div', { className: 'pout-h', text: 'Commentaires' }),
      coms,
      el('div', { className: 'pout-h', text: 'Poses et déposes' }),
      histo,
    ]));
    var voile = el('div', { className: 'pout-voile', id: 'pout-detail' }, [modal]);
    voile.addEventListener('mousedown', function (e) { if (e.target === voile) fermer(); });
    document.body.appendChild(voile);
    document.addEventListener('keydown', onEchap);

    if (o.id) {
      chargerHistorique(o.id).then(function (r) {
        if (!histo.isConnected) return;
        rendreCommentaires(coms, (r && r.commentaires) || []);
        if (metrage) rendreMetrage(metrage, r && r.metrage);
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

  // État + note libre. Neuf, En service et À surveiller se déduisent des
  // saisies : seuls Usé, HS et « Remis en état » se déclarent. Un outil connu
  // de RVGI seulement entre au référentiel MySifa à son premier constat.
  function formConstat(o, donnees) {
    var choisi = null;
    var declarables = ((donnees && donnees.etats) || []).filter(function (e) { return e.origine === 'constat'; });
    var use = o.etat && o.etat.origine === 'constat';
    if (use && donnees.remise) declarables = declarables.concat([{ cle: donnees.remise.cle, label: donnees.remise.label }]);
    var etats = declarables;
    var bloc = el('div', { className: 'pout-constat' });
    var actuel = o.etat
      ? el('div', {}, [badgeEtat(o.etat), el('span', { className: 'pout-msg', style: 'margin-left:8px', text: sourceEtat(o.etat) })])
      : el('div', { className: 'pout-msg', text: 'État non renseigné.' });
    var boutons = etats.map(function (e) {
      var b = el('button', { type: 'button', className: 'pout-pill' + (o.etat && o.etat.cle === e.cle ? ' is-actuel' : ''),
        text: e.label, title: o.etat && o.etat.cle === e.cle ? 'État actuel' : null,
        onclick: function () {
          choisi = choisi === e.cle ? null : e.cle;
          boutons.forEach(function (x, i) { x.classList.toggle('is-on', etats[i].cle === choisi); });
        } });
      return b;
    });
    var zone = el('textarea', { className: 'pout-zone', maxlength: '1000',
      placeholder: 'Commentaire facultatif (usure, casse, réglage…)' });
    var msg = el('span', { className: 'pout-msg', id: 'pout-constat-msg' });
    var btn = el('button', { type: 'button', className: 'pout-btn is-accent', text: 'Enregistrer' });
    btn.addEventListener('click', function () {
      var note = zone.value.trim();
      if (!choisi && !note) {
        msg.className = 'pout-msg is-err';
        msg.textContent = 'Choisir un état ou écrire un commentaire.';
        return;
      }
      btn.disabled = true;
      msg.className = 'pout-msg'; msg.textContent = 'Enregistrement…';
      var nature = st.nature;
      apiEcrire('/api/prod/outils/constat', { type: nature, numero: o.numero, etat: choisi, commentaire: note })
        .then(function (r) {
          // Le parc et l'historique ont changé : on relit, puis on rouvre la fiche.
          delete st.cache[nature];
          if (r && r.outil) delete st.histo[r.outil.id];
          return charger(nature).then(function () {
            if (st.nature !== nature) return;
            if (st.onglet === 'liste') rendre(); else rendreDetail();
            var m = document.getElementById('pout-constat-msg');
            if (m) m.textContent = 'Enregistré.';
          });
        })
        .catch(function (e) {
          btn.disabled = false;
          msg.className = 'pout-msg is-err'; msg.textContent = e.message;
        });
    });
    bloc.appendChild(actuel);
    bloc.appendChild(el('div', { className: 'pout-msg', style: 'margin:8px 0 4px', text: use
      ? 'Déclarer un autre état, ou « Remis en état » après réparation :'
      : 'À déclarer à l\'œil, si besoin :' }));
    bloc.appendChild(el('div', { className: 'pout-choix' }, boutons));
    bloc.appendChild(zone);
    bloc.appendChild(el('div', { className: 'pout-actions' }, [btn, msg]));
    return bloc;
  }

  function rendreCommentaires(zone, liste) {
    zone.innerHTML = '';
    if (!liste.length) {
      zone.appendChild(el('div', { className: 'pout-msg', text: 'Aucun commentaire.' }));
      return;
    }
    liste.forEach(function (c) {
      var ou = c.origine === 'fiche'
        ? 'Sur la fiche' + (c.etat ? ' · état ' + c.etat : '')
        : (c.moment === 'demontage' ? 'Au démontage' : 'Au montage')
          + (c.machine ? ' · ' + c.machine : '') + (c.dossier ? ' · ' + c.dossier : '');
      zone.appendChild(el('div', { className: 'pout-com' }, [
        el('div', { className: 'pout-com-t', text: c.texte }),
        el('div', { className: 'pout-com-m', text: fDateHeure(c.date) + ' · ' + ou + (c.auteur ? ' · ' + c.auteur : '') }),
      ]));
    });
  }

  // ── Vue générale et onglet Historique ────────────────────────────────
  // Même écran : cartes « En place maintenant » et journal des poses,
  // paginé par le serveur. Dans une nature, tout se limite à elle.
  var TB_FRAIS_MS = 60000;

  function cleTb() {
    return [st.vue === 'derniers' ? 'g' : 'n:' + st.nature, st.vue === 'derniers' ? (st.type || '') : '',
            st.machine || '', st.jpage].join('|');
  }

  function chargerTb(force) {
    var cle = cleTb();
    if (!force && st.tb && st.tbCle === cle && Date.now() - st.tbLe < TB_FRAIS_MS) {
      return Promise.resolve(st.tb);
    }
    var q = ['page=' + st.jpage];
    if (st.vue === 'derniers') { if (st.type) q.push('type=' + encodeURIComponent(st.type)); }
    else q.push('nature=' + encodeURIComponent(st.nature));
    if (st.machine) q.push('machine=' + encodeURIComponent(st.machine));
    return api('/api/prod/outils/derniers?' + q.join('&'))
      .then(function (r) {
        if (cleTb() !== cle) return null;  // filtre changé entre-temps
        st.tb = r; st.tbCle = cle; st.tbLe = Date.now(); st.tbErreur = null;
        if (r.journal && r.journal.page !== st.jpage) { st.jpage = r.journal.page; st.tbCle = cleTb(); }
        return r;
      })
      .catch(function (e) { st.tbErreur = e.message; return null; });
  }

  // Redessine l'écran courant une fois les données arrivées.
  function rafraichir(force) {
    var cle = cleTb();
    rendreCourant();
    chargerTb(force).then(function () { if (cleTb() === st.tbCle || cleTb() === cle) rendreCourant(); });
  }

  function rendreCourant() {
    if (st.vue === 'derniers') rendreDerniers();
    else if (st.onglet === 'historique') {
      var c = document.getElementById('pout-corps');
      if (c && st.contenant && st.contenant.contains(c)) rendreTableauDeBord(c);
      else rendre();
    }
  }

  // Un outil cliqué ouvre sa fiche. Depuis la Vue générale, on passe dans
  // l'onglet Historique de sa nature, la fiche par-dessus.
  function allerOutil(p) {
    if (st.vue !== 'derniers' && st.nature === p.nature.cle) { ouvrir(p.numero); return; }
    st.vue = null; st.nature = p.nature.cle; st.outil = p.numero; st.onglet = 'historique';
    st.filtre = 'tous'; st.tri = null; st.sens = 'asc';
    st.machine = null; st.type = null; st.jpage = 1;
    signaler();
  }

  // Une ligne par nature : la référence en place, ou pourquoi on ne la
  // connaît pas. Le texte long passe à la ligne, jamais au-delà de la carte.
  function ligneEnPlace(l, seule) {
    var nom = seule ? null : el('div', { className: 'pout-place-n', text: l.nature.label });
    var classe = 'pout-place' + (seule ? ' is-seule' : '');
    var p = l.pose;
    if (l.etat === 'ok' && p) {
      var detail = 'Depuis le ' + fDateHeure(p.date) + (p.dossier ? ' · ' + p.dossier : '');
      var contenu = [
        el('div', {}, [el('span', { className: 'pout-num pout-place-ref', text: p.numero || '—' })]),
        el('div', { className: 'pout-place-d', text: detail }),
      ];
      if (l.seconde) {
        contenu.push(el('div', { className: 'pout-place-d',
          text: '2e ' + l.nature.label.toLowerCase() + ' de la fiche : ' + l.seconde }));
      }
      return el('div', { className: classe + ' is-ok', title: 'Ouvrir la fiche', onclick: function () { allerOutil(p); } },
        [nom, el('div', { className: 'pout-place-c' }, contenu)]);
    }
    var vide;
    if (l.etat === 'sans_saisie') {
      vide = [
        el('div', {}, [el('span', { className: 'pout-chip is-warn', style: 'margin-left:0', text: 'Indisponible' })]),
        el('div', { className: 'pout-place-d', text: 'Pas de saisie de cet outil dans SaisieProd.' }),
      ];
      if (l.derniere_connue) {
        vide.push(el('div', { className: 'pout-place-d', text: 'Dernière pose connue : '
          + (l.derniere_connue.numero || '—') + ' le ' + fDate(l.derniere_connue.date) }));
      }
    } else {
      vide = [el('div', { className: 'pout-place-vide', text: 'Aucune référence saisie sur cette machine.' })];
    }
    return el('div', { className: classe }, [nom, el('div', { className: 'pout-place-c' }, vide)]);
  }

  function rendreDerniers() {
    var c = st.contenant;
    if (!c || !c.isConnected) return;
    c.innerHTML = '';
    rendreTableauDeBord(c);
  }

  function rendreTableauDeBord(c) {
    var general = st.vue === 'derniers';
    c.innerHTML = '';
    var d = st.tb && st.tbCle === cleTb() ? st.tb : null;
    if (!d) {
      c.appendChild(el('div', { className: 'pout-empty', text: st.tbErreur || 'Chargement…' }));
      return;
    }

    // En place maintenant
    c.appendChild(el('div', { className: 'pout-section', text: 'En place maintenant' }));
    if (!d.en_place.length) {
      c.appendChild(el('div', { className: 'pout-card', style: 'margin-bottom:24px' },
        [el('div', { className: 'pout-empty', text: 'Aucun outil relevé sur les machines.' })]));
    } else {
      c.appendChild(el('div', { className: 'pout-machines' + (general ? '' : ' is-compact') }, d.en_place.map(function (m) {
        return el('div', { className: 'pout-machine' }, [
          el('div', { className: 'pout-machine-t', text: m.machine }),
        ].concat(m.lignes.map(function (l) { return ligneEnPlace(l, !general); })));
      })));
    }

    // Journal des poses
    var j = d.journal;
    var titre = el('div', { className: 'pout-section', id: 'pout-journal', text: 'Journal des poses' });
    c.appendChild(titre);
    var pill = function (label, actif, fn) {
      return el('button', { type: 'button', className: 'pout-pill' + (actif ? ' is-on' : ''), text: label,
        onclick: function () { st.jpage = 1; fn(); rafraichir(); signaler(); } });
    };
    var filtres = [];
    if (d.machines.length > 1 || st.machine) {
      filtres.push(pill('Toutes machines', !st.machine, function () { st.machine = null; }));
      d.machines.forEach(function (m) {
        filtres.push(pill(m, st.machine === m, function () { st.machine = m; }));
      });
    }
    if (general && (d.natures.length > 1 || st.type)) {
      if (filtres.length) filtres.push(el('span', { className: 'pout-sep' }));
      filtres.push(pill('Tous outils', !st.type, function () { st.type = null; }));
      d.natures.forEach(function (n) {
        filtres.push(pill(n.label, st.type === n.cle, function () { st.type = n.cle; }));
      });
    }
    if (filtres.length) c.appendChild(el('div', { className: 'pout-filtres' }, filtres));

    // Pagination, au-dessus du tableau : 50 poses par page, jamais de
    // défilement sans fin.
    if (j.total > 0) {
      var de = (j.page - 1) * j.par_page + 1;
      var a = Math.min(j.total, j.page * j.par_page);
      var aller = function (n) {
        st.jpage = n;
        rafraichir();
        var t = document.getElementById('pout-journal');
        if (t && t.scrollIntoView) t.scrollIntoView({ block: 'start' });
      };
      c.appendChild(el('div', { className: 'pout-pages' }, [
        el('span', { className: 'pout-pages-i', text: 'Poses ' + de + ' à ' + a + ' sur ' + j.total
          + (j.pages > 1 ? ' · page ' + j.page + ' / ' + j.pages : '') }),
        j.pages > 1 ? el('button', { type: 'button', className: 'pout-btn', text: '← Précédents',
          disabled: j.page <= 1 ? 'disabled' : null, onclick: function () { if (j.page > 1) aller(j.page - 1); } }) : null,
        j.pages > 1 ? el('button', { type: 'button', className: 'pout-btn', text: 'Suivants →',
          disabled: j.page >= j.pages ? 'disabled' : null, onclick: function () { if (j.page < j.pages) aller(j.page + 1); } }) : null,
      ]));
    }


    if (!j.lignes.length) {
      c.appendChild(el('div', { className: 'pout-card' }, [el('div', { className: 'pout-empty',
        text: (st.machine || st.type) ? 'Aucune pose relevée pour ces filtres.' : 'Aucune pose relevée dans les saisies.' })]));
    } else {
      var entetes = ['Date'].concat(general ? ['Outil'] : [])
        .concat(['N°', 'Remplace', 'Machine', 'Dossier', 'Conducteur', 'Saisie']);
      c.appendChild(el('div', { className: 'pout-card' }, [el('table', { className: 'pout-tbl is-souple' }, [
        el('thead', {}, [el('tr', {}, entetes.map(function (t) { return el('th', { text: t, style: 'cursor:default' }); }))]),
        el('tbody', {}, j.lignes.map(function (p) {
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
            el('td', { className: 'is-court', text: fDateHeure(p.date) }),
            general ? el('td', { text: p.nature.label }) : null,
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
      + 'L\'outil en place est la dernière pose saisie sur la machine.' }));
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
    var vue = etat.vue === 'derniers' ? 'derniers' : null;
    var machine = etat.machine || null, type = vue ? (etat.type || null) : null;
    // Changer d'écran ou de filtre ramène le journal à sa première page.
    if (vue !== st.vue || natureChange || machine !== st.machine || type !== st.type) st.jpage = 1;
    st.vue = vue; st.machine = machine; st.type = type;
    st.onglet = etat.onglet === 'liste' ? 'liste' : 'historique';
    if (st.vue === 'derniers') {
      rendreDetail();  // aucune fiche ouverte sur cette vue
      rafraichir();
      return;
    }
    if (!st.nature) {
      contenant.innerHTML = '';
      contenant.appendChild(el('div', { className: 'pout-empty', text: 'Aucune nature d\'outil active.' }));
      return;
    }
    var focus = document.activeElement && document.activeElement.id === 'pout-q';
    rendre();
    var nature = st.nature;
    if (st.onglet === 'historique') {
      chargerTb().then(function () { if (st.nature === nature && st.onglet === 'historique') rendreCourant(); });
    }
    if (!st.cache[st.nature]) {
      // Le parc sert à la liste, au compte de l'onglet et à la fiche ouverte.
      charger(nature).then(function () {
        if (st.nature !== nature) return;
        if (st.onglet === 'liste') rendre();
        else {
          var b = st.contenant && st.contenant.querySelectorAll('.pout-vue')[1];
          var d = st.cache[nature];
          if (b && d) b.textContent = 'Liste des outils (' + (d.outils || []).filter(function (o) { return o.actif; }).length + ')';
          rendreDetail();
        }
      });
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
