/* MyProd › Outils — le parc d'outils de l'atelier, une nature par entrée de
 * la barre latérale (plaques, contre-parties, magnétiques, clichés…).
 *
 * Les natures viennent de `outil_types` (Paramètres) : aucune n'est écrite
 * ici. Chaque liste fusionne le référentiel MySifa et la liste RVGI de la
 * nature (`GET /api/prod/outils?type=`) ; les colonnes RVGI sont servies par
 * l'API. Le détail d'un outil montre ses poses et déposes relevées dans les
 * saisies (`GET /api/prod/outils/<id>/historique`).
 *
 * Le référentiel s'édite dans Paramètres. Le signalement HS (sur la fiche
 * ou dans le journal), les notes et le seuil d'usure de chaque nature
 * (bouton réglages de la section) se saisissent ici
 * (`POST /api/prod/outils/constat`). Les commentaires des conducteurs au
 * changement d'outil s'y affichent aussi.
 *
 * Chaque nature a deux onglets : Historique (outil en place par machine et
 * journal des poses, 50 par page) et Liste (le parc). La Vue générale
 * (`vue=derniers`) montre la même chose toutes natures confondues.
 *
 * Module autonome monté dans la page (.claude/rules/url-etat.md) :
 *   MySifaProdOutils.monterDans(contenant, etat, surChange)
 *     etat      : {vue, nature, onglet, filtre, tri, sens, outil, machine, type,
 *                  reglages, hs} (lu dans l'adresse ; reglages = 'seuil' quand
 *                  la fenêtre du seuil d'usure est ouverte, hs =
 *                  '<nature>:<numéro>' pour la fenêtre « Signaler HS »)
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
    { cle: 'usure', label: 'HS' },
    { cle: 'commentes', label: 'Commentés' },
    { cle: 'a_valider', label: 'À valider' },
    { cle: 'retires', label: 'Retirés' },
  ];
  // Un outil est valide sauf signalé HS (décision du 08/12/2026). La clé de
  // filtre « usure » reste : elle est dans des adresses déjà posées.
  var RANG_ETAT = { valide: 1, hs: 2 };
  // La liste s'ouvre sur les outils utilisés : les milliers de références
  // RVGI jamais posées restent sous « Tous » (retour v1 du 11/12/2026).
  var FILTRE_DEFAUT = 'service';

  var st = {
    contenant: null,
    surChange: null,
    nature: null,
    filtre: FILTRE_DEFAUT,
    tri: null,
    sens: 'asc',
    outil: null,          // numéro de l'outil ouvert
    reglages: null,       // 'seuil' : fenêtre du seuil d'usure de la nature
    hs: null,             // '<nature>:<numéro>' : fenêtre « Signaler HS » du journal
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
    if (m.reference_modele) t += ' · tous exemplaires du modèle confondus';
    if (m.par_fiche === false) t += ' · outil en place d\'après les changements saisis';
    else {
      t += m.debut_saisie ? ' · outil confirmé en saisie depuis le ' + fDate(m.debut_saisie)
        + ', avant : d\'après la fiche technique' : ' · outil d\'après la fiche technique';
    }
    if (m.seuil_usure_m) t += ' · seuil d\'usure : ' + fMetres(m.seuil_usure_m);
    if (court) return t + '.';
    var reste = [];
    if (m.sans_plaque && m.sans_plaque.metres) {
      reste.push(fMetres(m.sans_plaque.metres) + ' sans outil connu');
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
      '.pout-tbl{width:100%;border-collapse:collapse;font-size:13px}',
      '.pout-tbl th{text-align:left;font-size:11px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;',
      'color:var(--muted);padding:10px 10px;border-bottom:1px solid var(--border);vertical-align:bottom;',
      'cursor:pointer;user-select:none}',
      '.pout-tbl th:hover{color:var(--text)}',
      '.pout-tbl td{padding:10px 10px;border-bottom:1px solid var(--border);color:var(--text2);white-space:nowrap}',
      '.pout-tbl td.is-long{white-space:normal;min-width:110px}',
      '.pout-tbl td .pout-chip.is-dessous{display:table;margin:4px 0 0}',
      '.pout-tbl tbody tr{cursor:pointer}',
      '.pout-tbl tbody tr:last-child td{border-bottom:none}',
      '.pout-tbl tbody tr:hover td{background:var(--bg);color:var(--text)}',
      // Jauge d'usure (décision du 08/12/2026) : se remplit jusqu'au seuil,
      // orange à 80 %, rouge au-delà.
      '.pout-jauge{height:5px;border-radius:3px;background:var(--border);margin-top:5px;overflow:hidden;min-width:70px;max-width:160px}',
      '.pout-jauge>i{display:block;height:100%;background:var(--muted)}',
      '.pout-jauge.is-warn>i{background:var(--warn)}',
      '.pout-jauge.is-danger>i{background:var(--danger)}',
      '.pout-pct{font-size:11px;font-weight:700;margin-left:6px}',
      '.pout-pct.is-warn{color:var(--warn)}',
      '.pout-pct.is-danger{color:var(--danger)}',
      '.pout-chip.is-danger{border-color:var(--danger);color:var(--danger)}',
      '.pout-zone.is-court{min-height:80px}',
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
      'max-width:980px;padding:20px 22px;box-sizing:border-box;margin:auto 0}',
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
      '.pout-place-aucun{font-weight:800;color:var(--text2)}',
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
      '.pout-actions{display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin-top:8px}',
      '.pout-msg{font-size:13px;color:var(--muted)}',
      '.pout-msg.is-err{color:var(--danger)}',
      '.pout-btn.is-accent{background:var(--accent);border-color:var(--accent);color:#fff}',
      '.pout-btn.is-danger{background:var(--danger);border-color:var(--danger);color:#fff}',
      '.pout-btn.is-danger:hover:not([disabled]){border-color:var(--danger);color:#fff;filter:brightness(1.05)}',
      '.pout-coms{display:flex;flex-direction:column;gap:8px;margin-bottom:16px}',
      '.pout-com{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:9px 12px}',
      '.pout-com-t{font-size:14px;color:var(--text);white-space:pre-wrap;overflow-wrap:break-word}',
      '.pout-com-m{font-size:12px;color:var(--muted);margin-top:4px}',
      '.pout-vues{display:inline-flex;gap:4px;background:var(--card);border:1px solid var(--border);',
      'border-radius:12px;padding:4px}',
      '.pout-barre{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:16px}',
      '.pout-engrenage{display:inline-flex;align-items:center;justify-content:center;width:40px;height:40px;',
      'background:var(--card);border:1px solid var(--border);border-radius:10px;color:var(--text2);cursor:pointer}',
      '.pout-engrenage:hover{border-color:var(--accent);color:var(--accent)}',
      '.pout-modal.is-etroit{max-width:520px}',
      '.pout-champ{width:100%;box-sizing:border-box;background:var(--card);border:1px solid var(--border);border-radius:10px;',
      'padding:10px 14px;color:var(--text);font-size:14px;font-family:inherit;outline:none}',
      '.pout-champ:focus{border-color:var(--accent)}',
      '.pout-btn.is-petit{padding:4px 10px;font-size:12px}',
      '.pout-hs{display:flex;align-items:center;gap:6px;flex-wrap:wrap}',
      '.pout-hs .pout-champ{padding:5px 8px;font-size:12px;width:150px;border-radius:8px}',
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
                     outil: st.outil, machine: st.machine, type: st.type, reglages: st.reglages, hs: st.hs });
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
    if (filtre === 'usure') return !!(o.etat && o.etat.cle === 'hs');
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
    c0.appendChild(el('div', { className: 'pout-barre', id: 'pout-barre' }, [
      el('div', { className: 'pout-vues' }, [
        onglet('historique', 'Historique'),
        onglet('liste', 'Liste des outils' + (nb != null ? ' (' + nb + ')' : '')),
      ]),
      boutonReglages(donnees),
    ]));
    rendreReglages();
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
                  : st.filtre === 'service' ? 'Aucun outil posé pour le moment. La liste complète est sous « Tous ».'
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
          [numero, el('td', {}, [etatOutil(o)]),
           el('td', { text: o.nb_commentaires ? String(o.nb_commentaires) : '—',
                      title: o.nb_commentaires ? o.nb_commentaires + ' commentaire(s) : voir la fiche' : null })]
            .concat(avecMetrage ? [celluleMetrage(o.metrage)] : [])
            .concat(cols.map(function (col) { return el('td', { text: valeurRvgi(o, col) }); }))
            .concat([
              el('td', { text: u.nb_poses ? String(u.nb_poses) : '—' }),
              el('td', { text: fDate(u.derniere_pose) }),
              el('td', { className: 'is-long', text: [u.machine, u.dossier].filter(Boolean).join(' · ') || '—' }),
            ]));
        return tr;
      });
      if (avecMetrage) {
        zone.appendChild(el('div', { className: 'pout-note pout-metrage-note',
          text: phraseMetrage(Object.assign({ seuil_usure_m: donnees.reference_modele ? null : donnees.seuil_usure_m,
            reference_modele: donnees.reference_modele }, donnees.metrage)) }));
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

  var USURE_ALERTE = 0.8;  // part du seuil à partir de laquelle la jauge passe en orange

  function niveauUsure(u) {
    if (!u || !u.seuil) return null;
    var r = (Number(u.metres) || 0) / Number(u.seuil);
    return { ratio: r, ton: r >= 1 ? 'danger' : (r >= USURE_ALERTE ? 'warn' : '') };
  }

  // Jauge sous le métrage : remplie jusqu'au seuil de la nature. Sans seuil,
  // rien. Le pourcentage s'affiche dès 80 %.
  function jaugeUsure(u) {
    var n = niveauUsure(u);
    if (!n) return null;
    var j = el('div', { className: 'pout-jauge' + (n.ton ? ' is-' + n.ton : ''), title: phraseUsure(u) },
      [el('i', { style: 'width:' + Math.min(100, Math.round(n.ratio * 100)) + '%' })]);
    return j;
  }

  function pctUsure(u) {
    var n = niveauUsure(u);
    if (!n || !n.ton) return null;
    return el('span', { className: 'pout-pct is-' + n.ton, text: Math.round(n.ratio * 100) + ' %', title: phraseUsure(u) });
  }

  // compact : sans l'étiquette « fiche » (journal, où la place manque).
  function celluleMetrage(m, compact) {
    if (!m || !m.total) {
      var vide = el('td', { style: 'color:var(--muted)', text: '—' });
      return vide;
    }
    var td = el('td', { style: 'white-space:nowrap' }, [fMetres(m.total), pctUsure(m.usure)]);
    if (m.fiche) {
      td.title = fMetres(m.saisi) + ' confirmés en saisie, ' + fMetres(m.fiche) + ' d\'après la fiche technique';
      if (!compact) td.appendChild(el('span', { className: 'pout-chip is-dessous', text: m.saisi ? 'en partie fiche' : 'fiche' }));
    }
    var j = jaugeUsure(m.usure);
    if (j) td.appendChild(j);
    return td;
  }

  function usee(m) { return !!(m && m.usure && m.usure.depasse); }

  function phraseUsure(u) {
    return fMetres(u.metres) + (u.depuis_remise ? ' depuis la remise en service du ' + fDate(u.depuis_remise)
      : ' depuis le début des relevés') + ' · seuil ' + fMetres(u.seuil);
  }

  // Section « Métrage » de la fiche : total, répartition, dossier par dossier.
  function rendreMetrage(zone, m, sansDetail) {
    zone.innerHTML = '';
    if (!m) { zone.appendChild(el('div', { className: 'pout-msg', text: 'Indisponible.' })); return; }
    zone.appendChild(el('div', { className: 'pout-msg', style: 'margin-bottom:8px', text: phraseMetrage(m, true) }));
    var grille = [
      ['Total', fMetres(m.total)],
      ['Confirmé en saisie', fMetres(m.saisi)]
    ].concat(m.par_fiche === false ? [] : [['D\'après la fiche', fMetres(m.fiche)]]);
    if (m.nb_dossiers != null) grille.push(['Dossiers', String(m.nb_dossiers)]);
    if (m.usure && m.usure.seuil) {
      grille.push([m.usure.depuis_remise ? 'Depuis la remise du ' + fDate(m.usure.depuis_remise) : 'Compté pour l\'usure',
                   fMetres(m.usure.metres), m.usure]);
      grille.push(['Seuil d\'usure', fMetres(m.usure.seuil)]);
    }
    if (m.premiere) grille.push(['Période', fDate(m.premiere) + ' → ' + fDate(m.derniere)]);
    zone.appendChild(el('div', { className: 'pout-grid' }, grille.map(function (kv) {
      return el('div', { className: 'pout-kv' }, [el('div', { className: 'pout-k', text: kv[0] }),
        el('div', { className: 'pout-v' }, [kv[1], kv[2] ? pctUsure(kv[2]) : null]),
        kv[2] ? jaugeUsure(kv[2]) : null]);
    })));
    if (sansDetail) return;
    var segs = m.segments || [];
    if (segs.length) {
      // Sans fiche (natures posées par leurs seuls changements), la colonne
      // « d'après » vaudrait toujours « la saisie » : retirée.
      var origine = m.par_fiche !== false;
      zone.appendChild(el('div', { className: 'pout-card', style: 'margin-top:10px;max-height:360px;overflow:auto' }, [
        el('table', { className: 'pout-tbl is-souple' }, [
          el('thead', {}, [el('tr', {}, ['Dossier', 'Machine', 'Période', 'Mètres'].concat(origine ? ['Outil d\'après'] : [])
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
              origine ? el('td', { text: sg.origine === 'saisie' ? 'la saisie' : 'la fiche' }) : null,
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
    if (!e || e.cle !== 'hs') return el('span', { style: 'color:var(--muted)', text: 'Valide' });
    return el('span', { className: 'pout-etat is-' + e.ton, text: e.label, title: sourceEtat(e) });
  }

  // État MySifa, et le rappel « HS d'après RVGI » quand le commentaire RVGI
  // le dit et que personne ne l'a signalé dans MySifa.
  function etatOutil(o) {
    var b = badgeEtat(o.etat);
    if (!o.rvgi_hs || (o.etat && o.etat.cle === 'hs')) return b;
    return el('span', {}, [b, el('span', { className: 'pout-chip is-warn', text: 'HS d\'après RVGI',
      title: 'Commentaire RVGI : ' + ((o.rvgi && o.rvgi.commentaire) || '') + '. Non signalé HS dans MySifa.' })]);
  }

  function sourceEtat(e) {
    if (!e || e.cle !== 'hs') return 'Aucun signalement HS.';
    return 'Signalé HS' + (e.par ? ' par ' + e.par : '') + (e.le ? ' le ' + fDateHeure(e.le) : '')
      + (e.motif ? ' : ' + e.motif : '.');
  }

  // ── Seuil d'usure de la nature ──────────────────────────────────────
  // Bouton en haut à droite de la section, pour qui a les droits de
  // Paramètres › Fabrication. Chaque nature a son seuil (vide : aucun).
  var SVG_NS = 'http://www.w3.org/2000/svg';
  function iconeReglages() {
    var svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('width', '18'); svg.setAttribute('height', '18'); svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none'); svg.setAttribute('stroke', 'currentColor'); svg.setAttribute('stroke-width', '2');
    svg.setAttribute('stroke-linecap', 'round'); svg.setAttribute('stroke-linejoin', 'round');
    [['circle', { cx: '12', cy: '12', r: '3' }],
     ['path', { d: 'M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 '
       + '1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83'
       + 'l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82'
       + 'l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51'
       + ' 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4'
       + 'h-.09a1.65 1.65 0 0 0-1.51 1z' }]].forEach(function (f) {
      var n = document.createElementNS(SVG_NS, f[0]);
      Object.keys(f[1]).forEach(function (k) { n.setAttribute(k, f[1][k]); });
      svg.appendChild(n);
    });
    return svg;
  }

  function boutonReglages(donnees) {
    if (!donnees || !donnees.peut_regler) return null;
    var lib = ((donnees.type && donnees.type.label_pluriel) || 'outils').toLowerCase();
    return el('button', { type: 'button', className: 'pout-engrenage', id: 'pout-engrenage',
      title: 'Paramètres des ' + lib, 'aria-label': 'Paramètres',
      onclick: function () {
        st.reglages = 'seuil';
        var nature = st.nature;
        charger(nature).then(function () { if (st.nature === nature) rendreReglages(); });
        signaler();
      } }, [iconeReglages()]);
  }

  // Le parc arrive après le premier rendu : on pose le bouton à ce moment-là.
  function majBoutonReglages() {
    var barre = document.getElementById('pout-barre');
    if (!barre || document.getElementById('pout-engrenage')) return;
    var b = boutonReglages(st.cache[st.nature]);
    if (b) barre.appendChild(b);
  }

  function fermerReglages() {
    st.reglages = null;
    rendreReglages();
    signaler();
  }

  function onEchapReglages(e) { if (e.key === 'Escape') fermerReglages(); }

  function rendreReglages() {
    var ancien = document.getElementById('pout-reglages');
    if (ancien) ancien.remove();
    document.removeEventListener('keydown', onEchapReglages);
    if (st.reglages !== 'seuil' || st.vue === 'derniers' || !st.contenant || !st.contenant.isConnected) return;
    var donnees = st.cache[st.nature];
    if (!donnees || !donnees.peut_regler) return;  // parc pas encore chargé, ou pas les droits
    var type = donnees.type || {};
    var nature = st.nature;
    var champ = el('input', { className: 'pout-champ', type: 'text', inputmode: 'numeric', id: 'pout-seuil',
      placeholder: 'Aucun seuil' });
    champ.value = donnees.seuil_usure_m ? String(Math.round(donnees.seuil_usure_m)) : '';
    // Références = modèles (09/12/2026) : un modèle peut exister en plusieurs
    // exemplaires, et la saisie ne dit pas lequel est monté. Ni usure ni HS.
    var modele = el('input', { type: 'checkbox', id: 'pout-modele' });
    modele.checked = !!donnees.reference_modele;
    var blocSeuil = el('div', { style: 'margin-top:16px' });
    function majModele() {
      champ.disabled = modele.checked;
      blocSeuil.style.opacity = modele.checked ? '.45' : '';
    }
    modele.addEventListener('change', majModele);
    var msg = el('span', { className: 'pout-msg' });
    var btn = el('button', { type: 'button', className: 'pout-btn is-accent', text: 'Enregistrer' });
    function enregistrer() {
      btn.disabled = true; msg.className = 'pout-msg'; msg.textContent = 'Enregistrement…';
      fetch('/api/prod/outils/reglages', {
        method: 'PUT', credentials: 'include', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(modele.checked ? { type: nature, reference_modele: true }
          : { type: nature, reference_modele: false, seuil_usure_m: champ.value.trim() }),
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error((j && j.detail) || ('Erreur ' + r.status));
          return j;
        });
      }).then(function () {
        delete st.cache[nature];
        st.histo = {};
        st.reglages = null;
        signaler();
        // Le seuil change les jauges du journal comme de la liste : les deux
        // sont relus (le journal restait en cache 60 s, retour du 08/12/2026).
        st.tb = null; st.tbCle = null; st.tbLe = 0;
        return charger(nature).then(function () {
          if (st.nature !== nature) return;
          rendre();
          if (st.onglet === 'historique') rafraichir(true);
          if (typeof window.showToast === 'function') window.showToast('Paramètres enregistrés.', 'success');
        });
      }).catch(function (e) {
        btn.disabled = false; msg.className = 'pout-msg is-err'; msg.textContent = e.message;
      });
    }
    btn.addEventListener('click', enregistrer);
    champ.addEventListener('keydown', function (e) { if (e.key === 'Enter') enregistrer(); });
    blocSeuil.appendChild(el('div', { className: 'pout-k', style: 'margin-bottom:6px', text: 'Seuil d\'usure · mètres depuis la dernière remise en service' }));
    blocSeuil.appendChild(champ);
    blocSeuil.appendChild(el('div', { className: 'pout-msg', style: 'margin-top:8px', text:
      'La jauge du métrage se remplit jusqu\'à ce seuil. Vide : aucun seuil. Propre à cette nature d\'outil.' }));
    majModele();
    var modal = el('div', { className: 'pout-modal is-etroit', role: 'dialog', 'aria-modal': 'true' }, [
      el('div', { className: 'pout-modal-hd' }, [
        el('div', { style: 'flex:1' }, [
          el('div', { className: 'pout-modal-t', text: 'Paramètres' }),
          el('div', { className: 'pout-modal-s', text: type.label_pluriel || type.label || '' }),
        ]),
        el('button', { type: 'button', className: 'pout-x', title: 'Fermer', text: '×', onclick: function () { fermerReglages(); } }),
      ]),
      el('label', { 'for': 'pout-modele', style: 'display:flex;gap:10px;align-items:flex-start;cursor:pointer' }, [
        modele,
        el('span', {}, [
          el('div', { style: 'font-size:14px;font-weight:700;color:var(--text)',
            text: 'Les références désignent un modèle (plusieurs exemplaires possibles)' }),
          el('div', { className: 'pout-msg', style: 'margin-top:3px', text:
            'La saisie ne dit pas quel exemplaire est monté : ni jauge ni seuil d\'usure, pas de « Signaler HS ». '
            + 'Le métrage reste affiché, tous exemplaires confondus.' }),
        ]),
      ]),
      blocSeuil,
      el('div', { className: 'pout-actions', style: 'margin-top:14px' }, [btn,
        el('button', { type: 'button', className: 'pout-btn', text: 'Annuler', onclick: function () { fermerReglages(); } }), msg]),
    ]);
    var voile = el('div', { className: 'pout-voile', id: 'pout-reglages' }, [modal]);
    voile.addEventListener('mousedown', function (e) { if (e.target === voile) fermerReglages(); });
    document.body.appendChild(voile);
    document.addEventListener('keydown', onEchapReglages);
    requestAnimationFrame(function () { if (!champ.disabled) { champ.focus(); champ.select(); } });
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
      if (col.cle === 'commentaire') return;  // dans la section Commentaires
      if (valeurRvgi(o, col) !== '—') grille.push(kv(col.label, valeurRvgi(o, col)));
    });
    // Le commentaire de la liste RVGI compte parmi les commentaires (filtre
    // « Commentés ») : il s'affiche avec eux.
    var comsRvgi = (o.rvgi && o.rvgi.commentaire) ? [{ texte: String(o.rvgi.commentaire), origine: 'rvgi' }] : [];
    grille.push(kv('Poses MySifa', u.nb_poses || 0));
    grille.push(kv('Dernière pose', fDateHeure(u.derniere_pose)));
    if (u.machine) grille.push(kv(u.en_place ? 'En place sur' : 'Dernière machine', u.machine));
    if (o.cree_par) grille.push(kv('Créé par', o.cree_par + (o.created_at ? ' · ' + fDate(o.created_at) : '')));

    var histo = el('div', {}, [el('div', { className: 'pout-empty', text: o.id ? 'Chargement…'
      : 'Jamais monté depuis MySifa : aucune pose relevée dans les saisies.' })]);
    var coms = el('div', { className: 'pout-coms' });
    if (o.id) coms.appendChild(el('div', { className: 'pout-msg', text: 'Chargement…' }));
    else rendreCommentaires(coms, comsRvgi);
    var metrage = null;
    if (donnees && donnees.metrage) {
      metrage = el('div', {});
      if (o.id) metrage.appendChild(el('div', { className: 'pout-msg', text: 'Chargement…' }));
      else rendreMetrage(metrage, Object.assign({}, donnees.metrage, o.metrage || {}), true);
    }

    var modal = el('div', { className: 'pout-modal', role: 'dialog', 'aria-modal': 'true' }, [
      el('div', { className: 'pout-modal-hd' }, [
        el('div', {}, [
          el('div', { className: 'pout-modal-t' }, [(type.label || 'Outil') + ' ' + o.numero,
            usee(o.metrage) ? el('span', { className: 'pout-chip is-danger', style: 'vertical-align:middle',
              text: 'seuil d\'usure dépassé', title: phraseUsure(o.metrage.usure) }) : null]),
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
        rendreCommentaires(coms, comsRvgi.concat((r && r.commentaires) || []));
        if (metrage) rendreMetrage(metrage, r && r.metrage
          && Object.assign({ reference_modele: !!(donnees && donnees.reference_modele) }, r.metrage));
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

  // Un outil est valide sauf signalé HS (décision du 08/12/2026). Ici : le
  // signaler, lever le signalement (seulement depuis MyProd), ou laisser une
  // note. Un outil connu de RVGI seulement entre au référentiel MySifa à son
  // premier geste.
  function formConstat(o, donnees) {
    var hs = !!(o.etat && o.etat.cle === 'hs');
    var bloc = el('div', { className: 'pout-constat' });
    var actuel = el('div', {}, [etatOutil(o),
      el('span', { className: 'pout-msg', style: 'margin-left:8px', text: sourceEtat(o.etat) })]);
    var zone = el('textarea', { className: 'pout-zone', maxlength: '1000',
      placeholder: hs ? 'Commentaire facultatif (réparation, erreur de signalement…)'
                      : (donnees && donnees.reference_modele ? 'Commentaire (casse, réglage…)'
                                                             : 'Motif du HS, ou simple commentaire (casse, réglage…)') });
    var msg = el('span', { className: 'pout-msg', id: 'pout-constat-msg' });
    var remise = (donnees && donnees.remise) || { cle: 'remis', label: 'Remettre en service' };
    var btnEtat = el('button', { type: 'button', className: 'pout-btn ' + (hs ? 'is-accent' : 'is-danger'),
      text: hs ? remise.label : 'Signaler HS' });
    // Modèle : le HS ne se signale pas (on ne sait pas quel exemplaire) ; un
    // HS posé avant le réglage se lève toujours.
    var modeleSansHs = !!(donnees && donnees.reference_modele) && !hs;
    var btnNote = el('button', { type: 'button', className: 'pout-btn', text: 'Ajouter le commentaire' });

    function envoyer(etat) {
      var note = zone.value.trim();
      if (!etat && !note) {
        msg.className = 'pout-msg is-err';
        msg.textContent = 'Écrire un commentaire.';
        return;
      }
      btnEtat.disabled = true; btnNote.disabled = true;
      msg.className = 'pout-msg'; msg.textContent = 'Enregistrement…';
      var nature = st.nature;
      apiEcrire('/api/prod/outils/constat', { type: nature, numero: o.numero, etat: etat, commentaire: note })
        .then(function (r) {
          // Le parc et l'historique ont changé : on relit, puis on rouvre la fiche.
          delete st.cache[nature];
          if (r && r.outil) delete st.histo[r.outil.id];
          return charger(nature).then(function () {
            if (st.nature !== nature) return;
            if (st.onglet === 'liste') rendre(); else rendreDetail();
            var m = document.getElementById('pout-constat-msg');
            if (m) m.textContent = etat === 'hs' ? 'Signalé HS.' : (etat ? 'Remis en service.' : 'Commentaire ajouté.');
          });
        })
        .catch(function (e) {
          btnEtat.disabled = false; btnNote.disabled = false;
          msg.className = 'pout-msg is-err'; msg.textContent = e.message;
        });
    }
    btnEtat.addEventListener('click', function () { envoyer(hs ? remise.cle : 'hs'); });
    btnNote.addEventListener('click', function () { envoyer(null); });
    bloc.appendChild(actuel);
    bloc.appendChild(zone);
    bloc.appendChild(el('div', { className: 'pout-actions' }, [modeleSansHs ? null : btnEtat, btnNote, msg]));
    if (modeleSansHs) {
      bloc.appendChild(el('div', { className: 'pout-msg', style: 'margin-top:6px', text:
        'Référence = modèle (plusieurs exemplaires possibles) : HS non suivi. Décrire le problème en commentaire.' }));
    }
    return bloc;
  }

  function rendreCommentaires(zone, liste) {
    zone.innerHTML = '';
    if (!liste.length) {
      zone.appendChild(el('div', { className: 'pout-msg', text: 'Aucun commentaire.' }));
      return;
    }
    liste.forEach(function (c) {
      var ou = c.origine === 'rvgi' ? 'Dans RVGI' : ((c.origine === 'fiche'
        ? 'Sur la fiche'
        : (c.moment === 'demontage' ? 'Au démontage' : 'Au montage')
          + (c.machine ? ' · ' + c.machine : '') + (c.dossier ? ' · ' + c.dossier : ''))
        + (c.etat ? ' · ' + c.etat.charAt(0).toLowerCase() + c.etat.slice(1) : ''));
      zone.appendChild(el('div', { className: 'pout-com' }, [
        el('div', { className: 'pout-com-t', text: c.texte }),
        el('div', { className: 'pout-com-m', text: [c.date ? fDateHeure(c.date) : null, ou, c.auteur || null]
          .filter(Boolean).join(' · ') }),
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
    st.filtre = FILTRE_DEFAUT; st.tri = null; st.sens = 'asc';
    st.machine = null; st.type = null; st.jpage = 1;
    signaler();
  }

  // Une ligne par nature : la référence en place, ou pourquoi on ne la
  // connaît pas. Le texte long passe à la ligne, jamais au-delà de la carte.
  // Blocs capturables (registre app/services/blocs_registre.py) : la
  // section « En place maintenant » (prod.outils.en-place) et chaque carte
  // machine (prod.outils.machine). Des références seulement, en texte : pas
  // d'alerte. Même lecture dans static/mysifa_blocs_sources.js (refOutil).
  function refOutil(l) {
    if (l.etat === 'ok' && l.pose) return (l.pose.numero || '—') + (l.seconde ? ' + ' + l.seconde : '');
    if (l.etat === 'aucun') return 'Pas de ' + l.nature.label.toLowerCase();
    if (l.etat === 'sans_saisie') return null;
    return '—';
  }
  function refsMachine(m) {
    return m.lignes.map(refOutil).filter(function (x) { return x != null; }).join(' · ') || '—';
  }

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
    if (l.etat === 'aucun') {
      // « Pas de cliché » confirmé au démarrage : rien ne tourne, aucun mètre compté.
      vide = [
        el('div', {}, [el('span', { className: 'pout-place-ref pout-place-aucun',
          text: 'Pas de ' + l.nature.label.toLowerCase() })]),
        el('div', { className: 'pout-place-d',
          text: 'Depuis le ' + fDateHeure(l.depuis) + (l.dossier ? ' · ' + l.dossier : '') }),
      ];
      return el('div', { className: classe + ' is-aucun' }, [nom, el('div', { className: 'pout-place-c' }, vide)]);
    }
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

  // Dernière colonne du journal : « Signaler HS » ouvre une fenêtre (retour
  // du 08/12/2026). Elle est dans l'adresse : hs=<nature>:<numéro>.
  function celluleHs(p) {
    var td = el('td', { className: 'is-court', onclick: function (e) { e.stopPropagation(); } });
    if (p.etat && p.etat.cle === 'hs') { td.appendChild(badgeEtat(p.etat)); return td; }
    if (!p.numero || !p.nature || p.modele) {
      td.appendChild(el('span', { style: 'color:var(--muted)', text: '—',
        title: p.modele ? 'Référence = modèle : HS non suivi par exemplaire.' : null }));
      return td;
    }
    td.appendChild(el('button', { type: 'button', className: 'pout-btn is-petit', text: 'Signaler HS',
      title: 'Signaler ' + p.numero + ' hors service',
      onclick: function () { st.hs = p.nature.cle + ':' + p.numero; rendreHs(); signaler(); } }));
    return td;
  }

  function lireHs(v) {
    var m = /^([a-z0-9_]{1,40}):(.{1,40})$/.exec(String(v || ''));
    return m && !/[\u0000-\u001f<>]/.test(m[2]) ? { nature: m[1], numero: m[2] } : null;
  }

  function fermerHs() {
    st.hs = null;
    rendreHs();
    signaler();
  }

  function onEchapHs(e) { if (e.key === 'Escape') fermerHs(); }

  function rendreHs() {
    var ancien = document.getElementById('pout-hs');
    if (ancien) ancien.remove();
    document.removeEventListener('keydown', onEchapHs);
    var cible = lireHs(st.hs);
    if (!cible || !st.contenant || !st.contenant.isConnected) return;
    // Ce que l'on sait de l'outil : la ligne du journal, si elle est affichée.
    var ligne = ((st.tb && st.tb.journal && st.tb.journal.lignes) || []).filter(function (p) {
      return p.nature && p.nature.cle === cible.nature && String(p.numero).toLowerCase() === cible.numero.toLowerCase();
    })[0];
    var nat = (ligne && ligne.nature) || ((st.tb && st.tb.natures) || []).filter(function (n) { return n.cle === cible.nature; })[0];
    var libelle = ((nat && nat.label) || 'Outil') + ' ' + cible.numero;
    var infos = [];
    if (ligne && ligne.metrage && ligne.metrage.total) infos.push('Métrage : ' + fMetres(ligne.metrage.total));
    if (ligne && ligne.machine) infos.push('Dernière pose : ' + ligne.machine + (ligne.dossier ? ' · ' + ligne.dossier : ''));

    var motif = el('textarea', { className: 'pout-zone is-court', maxlength: '1000', id: 'pout-hs-motif',
      placeholder: 'Motif (facultatif) : casse, dent abîmée, défaut d\'impression…' });
    var msg = el('span', { className: 'pout-msg' });
    var ok = el('button', { type: 'button', className: 'pout-btn is-danger', text: 'Signaler HS' });
    function envoyer() {
      ok.disabled = true; msg.className = 'pout-msg'; msg.textContent = 'Enregistrement…';
      apiEcrire('/api/prod/outils/constat', { type: cible.nature, numero: cible.numero, etat: 'hs',
                                              commentaire: motif.value.trim() })
        .then(function () {
          delete st.cache[cible.nature];
          st.histo = {};
          st.hs = null;
          rendreHs();
          signaler();
          if (typeof window.showToast === 'function') window.showToast(cible.numero + ' signalé HS.', 'success');
          rafraichir(true);
          if (st.vue !== 'derniers' && st.nature === cible.nature) charger(cible.nature);
        })
        .catch(function (e) { ok.disabled = false; msg.className = 'pout-msg is-err'; msg.textContent = e.message; });
    }
    ok.addEventListener('click', envoyer);
    var modal = el('div', { className: 'pout-modal is-etroit', role: 'dialog', 'aria-modal': 'true' }, [
      el('div', { className: 'pout-modal-hd' }, [
        el('div', { style: 'flex:1' }, [
          el('div', { className: 'pout-modal-t', text: 'Signaler HS' }),
          el('div', { className: 'pout-modal-s', text: libelle }),
        ]),
        el('button', { type: 'button', className: 'pout-x', title: 'Fermer', text: '×', onclick: function () { fermerHs(); } }),
      ]),
      infos.length ? el('div', { className: 'pout-msg', style: 'margin-bottom:10px', text: infos.join(' · ') }) : null,
      motif,
      el('div', { className: 'pout-msg', style: 'margin-top:8px', text:
        'L\'outil reste HS jusqu\'à sa remise en service, depuis sa fiche dans MyProd.' }),
      el('div', { className: 'pout-actions', style: 'margin-top:14px' }, [ok,
        el('button', { type: 'button', className: 'pout-btn', text: 'Annuler', onclick: function () { fermerHs(); } }), msg]),
    ]);
    var voile = el('div', { className: 'pout-voile', id: 'pout-hs' }, [modal]);
    voile.addEventListener('mousedown', function (e) { if (e.target === voile) fermerHs(); });
    document.body.appendChild(voile);
    document.addEventListener('keydown', onEchapHs);
    requestAnimationFrame(function () { motif.focus(); });
  }

  var DOSSIERS_MAX = 4;  // dossiers listés par passage, le reste en « + N autres »

  function rendreTableauDeBord(c) {
    var general = st.vue === 'derniers';
    c.innerHTML = '';
    var d = st.tb && st.tbCle === cleTb() ? st.tb : null;
    if (!d) {
      c.appendChild(el('div', { className: 'pout-empty', text: st.tbErreur || 'Chargement…' }));
      return;
    }

    // En place maintenant. Titre et cartes dans un même conteneur : survoler
    // le titre capture la section entière, une carte capture sa machine.
    var section = c;
    if (general && d.en_place.length) {
      section = el('div', {
        'data-bloc': 'prod.outils.en-place',
        'data-bloc-valeur-outils': d.en_place.map(function (m) { return m.machine + ' : ' + refsMachine(m); }).join(' — '),
      });
      c.appendChild(section);
    }
    section.appendChild(el('div', { className: 'pout-section', 'data-bloc-entete': general ? '' : null, text: 'En place maintenant' }));
    if (!d.en_place.length) {
      c.appendChild(el('div', { className: 'pout-card', style: 'margin-bottom:24px' },
        [el('div', { className: 'pout-empty', text: 'Aucun outil relevé sur les machines.' })]));
    } else {
      section.appendChild(el('div', { className: 'pout-machines' + (general ? '' : ' is-compact') }, d.en_place.map(function (m) {
        var blocMachine = general ? {
          'data-bloc': 'prod.outils.machine',
          'data-bloc-objet': m.machine,
          'data-bloc-objet-libelle': m.machine,
          'data-bloc-valeur-outils': refsMachine(m),
        } : {};
        return el('div', Object.assign({ className: 'pout-machine' }, blocMachine), [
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
        el('span', { className: 'pout-pages-i', text: 'Passages ' + de + ' à ' + a + ' sur ' + j.total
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
      var entetes = ['Période'].concat(general ? ['Outil'] : [])
        .concat(['N°', 'Remplace', 'Machine', 'Dossier', 'Métrage', 'État']);
      c.appendChild(el('div', { className: 'pout-card' }, [el('table', { className: 'pout-tbl is-souple' }, [
        el('thead', {}, [el('tr', {}, entetes.map(function (t) { return el('th', { text: t, style: 'cursor:default' }); }))]),
        el('tbody', {}, j.lignes.map(function (p) {
          var num = el('td', {}, [el('span', { className: 'pout-num', text: p.numero || '—' })]);
          if (p.origine === 'demarrage' && p.conforme === false) {
            num.appendChild(el('span', { className: 'pout-chip is-warn', text: 'différent de la fiche' }));
          }
          // Un passage = l'outil sur la machine de sa pose à son
          // remplacement : ses dossiers, un par ligne.
          var dossier = el('td', {});
          var dossiers = (p.dossiers && p.dossiers.length) ? p.dossiers : (p.dossier ? [p.dossier] : []);
          if (!dossiers.length) dossier.textContent = '—';
          dossiers.slice(0, DOSSIERS_MAX).forEach(function (d) {
            dossier.appendChild(el('div', {}, [el('a', {
              className: 'pout-lien', text: d,
              href: '/prod?page=traceabilite&dossier=' + encodeURIComponent(d),
              onclick: function (e) { e.stopPropagation(); },
            })]));
          });
          if (dossiers.length > DOSSIERS_MAX) {
            dossier.appendChild(el('div', { className: 'pout-msg', style: 'font-size:12px',
              text: '+ ' + (dossiers.length - DOSSIERS_MAX) + ' autre' + (dossiers.length - DOSSIERS_MAX > 1 ? 's' : ''),
              title: dossiers.slice(DOSSIERS_MAX).join(', ') }));
          }
          var periode = el('td', { className: 'is-court' }, [fDateHeure(p.date),
            el('div', { style: 'font-size:12px;color:var(--muted)',
              text: p.fin ? '→ ' + fDateHeure(p.fin) : '→ en place' })]);
          if (p.nb_poses > 1) periode.title = p.nb_poses + ' démarrages ou changements saisis sur ce passage';
          return el('tr', { title: 'Ouvrir la fiche de l\'outil', onclick: function () { allerOutil(p); } }, [
            periode,
            general ? el('td', { text: p.nature.label }) : null,
            num,
            el('td', { text: p.remplace || '—' }),
            el('td', { text: p.machine || '—' }),
            dossier,
            p.metrage ? celluleMetrage(p.metrage, true) : el('td', { style: 'color:var(--muted)', text: '—' }),
            celluleHs(p),
          ]);
        })),
      ])]));
    }

    c.appendChild(el('div', { className: 'pout-note', text:
      'Relevé dans les saisies : outils confirmés au démarrage d\'un dossier et changements d\'outil. '
      + 'Une ligne par passage d\'un outil sur une machine, de sa pose à son remplacement : '
      + 'les redémarrages et les dossiers suivants faits avec le même outil y sont regroupés. Métrage : total de l\'outil à ce jour, '
      + 'calage compris ; la jauge se remplit jusqu\'au seuil d\'usure de la nature.' }));
  }

  // ── Montage ─────────────────────────────────────────────────────────
  function monterDans(contenant, etat, surChange) {
    ensureStyle();
    etat = etat || {};
    var natureChange = etat.nature !== st.nature;
    st.contenant = contenant;
    st.surChange = surChange || null;
    st.nature = etat.nature || null;
    st.filtre = FILTRES.some(function (f) { return f.cle === etat.filtre; }) ? etat.filtre : FILTRE_DEFAUT;
    st.tri = etat.tri || null;
    st.sens = etat.sens === 'desc' ? 'desc' : 'asc';
    st.outil = etat.outil || null;
    st.reglages = etat.reglages === 'seuil' && etat.vue !== 'derniers' ? 'seuil' : null;
    st.hs = lireHs(etat.hs) ? etat.hs : null;
    if (natureChange) st.q = '';
    var vue = etat.vue === 'derniers' ? 'derniers' : null;
    var machine = etat.machine || null, type = vue ? (etat.type || null) : null;
    // Changer d'écran ou de filtre ramène le journal à sa première page.
    if (vue !== st.vue || natureChange || machine !== st.machine || type !== st.type) st.jpage = 1;
    st.vue = vue; st.machine = machine; st.type = type;
    st.onglet = etat.onglet === 'liste' ? 'liste' : 'historique';
    if (st.vue === 'derniers') {
      rendreDetail();  // aucune fiche ouverte sur cette vue
      rendreReglages();
      rendreHs();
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
    rendreHs();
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
          majBoutonReglages();
          rendreDetail();
          rendreReglages();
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
      var r = document.getElementById('pout-reglages');
      if (r) r.remove();
      var h = document.getElementById('pout-hs');
      if (h) h.remove();
      document.removeEventListener('keydown', onEchapHs);
      document.removeEventListener('keydown', onEchap);
      document.removeEventListener('keydown', onEchapReglages);
      st.contenant = null;
    },
  };
})();
