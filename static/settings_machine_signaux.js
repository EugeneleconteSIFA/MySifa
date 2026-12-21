/* Paramètres › Machines › Données automate.
 *
 * Qualifie ce que le collecteur OPC UA remonte d'une machine :
 *   - la source (adresse de l'automate, rythme de lecture, active ou non) ;
 *   - chaque variable : libellé français, unité, rôle, tuile de la vue en
 *     direct (ordre, décimales, objectif), bande morte, enregistrée ou non.
 * Chaque champ s'enregistre dès qu'on le quitte. Le nom automate ne se
 * modifie pas : c'est la clé qui relie la variable à ce que l'automate envoie.
 *
 * API : app/routers/machine_direct.py. Étude : docs/donnees-machine-opcua.md.
 * Tout le texte venant de l'automate passe par textContent / value.
 */
(function () {
  'use strict';

  var ROLES_LIB = {
    mesure: 'Mesure', compteur: 'Compteur', vitesse: 'Vitesse', etat: 'État',
    alarme: 'Alarme', avertissement: 'Avertissement', commande: 'Bouton pupitre',
    reglage: 'Réglage', texte: 'Texte'
  };
  var E = { el: null, machineId: null, sources: null, roles: [], variables: {}, filtre: '', role: '', tuiles: false };

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }
  function notifier(msg, type) {
    if (typeof window.showToast === 'function') return window.showToast(msg, type || 'success');
    if (typeof window.toast === 'function') return window.toast(msg, type === 'danger');
  }
  async function appel(path, opt) {
    var r = await fetch(path, Object.assign({ credentials: 'include', cache: 'no-store' }, opt || {}));
    var j = {};
    try { j = await r.json(); } catch (e) { j = {}; }
    if (!r.ok) throw new Error((j && j.detail && String(j.detail)) || ('Erreur ' + r.status));
    return j;
  }
  function json(method, body) {
    return { method: method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  }
  function valeurTexte(v) {
    if (v === null || v === undefined) return '—';
    if (typeof v === 'number' && !Number.isInteger(v)) return v.toLocaleString('fr-FR', { maximumFractionDigits: 3 });
    return String(v);
  }

  async function charger() {
    var id = E.machineId;
    try {
      var d = await appel('/api/machine/sources?machine_id=' + encodeURIComponent(id));
      if (id !== E.machineId) return;
      E.sources = d.sources || [];
      E.roles = d.roles || Object.keys(ROLES_LIB);
      for (var i = 0; i < E.sources.length; i++) {
        var v = await appel('/api/machine/sources/' + E.sources[i].id + '/variables');
        if (id !== E.machineId) return;
        E.variables[E.sources[i].id] = v.variables || [];
      }
      rendre();
    } catch (e) {
      vider();
      E.el.appendChild(el('p', 'sub', e.message));
    }
  }
  function vider() { while (E.el.firstChild) E.el.removeChild(E.el.firstChild); }

  function champ(type, valeur, attrs) {
    var i = el(type === 'select' ? 'select' : 'input', 'msig-champ');
    if (type !== 'select') i.type = type;
    if (type === 'checkbox') i.checked = !!valeur; else if (type !== 'select') i.value = valeur == null ? '' : valeur;
    Object.keys(attrs || {}).forEach(function (k) { i.setAttribute(k, attrs[k]); });
    return i;
  }

  async function enregistrerSource(id, champs) {
    try {
      await appel('/api/machine/sources/' + id, json('PATCH', champs));
      notifier('Source enregistrée.');
    } catch (e) { notifier(e.message, 'danger'); }
  }

  async function enregistrerVariable(v, cle, valeur, input) {
    var corps = {}; corps[cle] = valeur;
    try {
      var apres = await appel('/api/machine/variables/' + v.id, json('PATCH', corps));
      Object.keys(apres).forEach(function (k) { if (k in v) v[k] = apres[k]; });
      if (input) input.classList.remove('msig-erreur');
      notifier('Enregistré.');
    } catch (e) {
      if (input) input.classList.add('msig-erreur');
      notifier(e.message, 'danger');
    }
  }

  function carteSource(s) {
    var c = el('div', 'msig-carte');
    c.appendChild(el('h4', 'msig-titre', 'Source · ' + s.libelle));
    var col = s.collecteur;
    c.appendChild(el('p', 'sub msig-etat', col
      ? ('Collecteur ' + (col.collecteur || '?') + ' (v' + (col.version || '?') + ') · dernier envoi ' +
         String(col.dernier_envoi || '').replace('T', ' ') +
         (col.automate_ok === 0 ? ' · automate injoignable' : '') +
         ' · ' + (col.nb_enregistres || 0).toLocaleString('fr-FR') + ' valeurs rangées')
      : 'Aucun envoi reçu pour cette source. Le collecteur se règle avec MYSIFA_MACHINE_SOURCE=' + s.id + '.'));
    var ligne = el('div', 'msig-ligne');
    var lib = champ('text', s.libelle, { maxlength: '80', 'aria-label': 'Libellé de la source' });
    var adr = champ('text', s.adresse, { maxlength: '200', 'aria-label': 'Adresse OPC UA', placeholder: 'opc.tcp://hôte:4840' });
    var esp = champ('text', s.espace || '', { maxlength: '200', 'aria-label': 'Nœud des variables' });
    var itv = champ('number', s.intervalle_ms, { min: '200', max: '60000', step: '100', 'aria-label': 'Intervalle de lecture (ms)' });
    var act = champ('checkbox', s.actif, { 'aria-label': 'Source active' });
    var vMax = champ('number', s.arret_vitesse_max, { min: '0.1', max: '1000', step: '0.1',
      'aria-label': "Vitesse en dessous de laquelle la machine est à l'arrêt" });
    var dMin = champ('number', s.arret_duree_min_s, { min: '1', max: '3600', step: '1',
      'aria-label': "Durée minimale d'un arrêt, en secondes" });
    var mSt = champ('number', s.marche_stable_s, { min: '10', max: '3600', step: '1',
      'aria-label': 'Durée de marche stable, en secondes' });
    var sSa = champ('number', Math.round((s.saisie_arret_min_s == null ? 300 : s.saisie_arret_min_s) / 60 * 10) / 10,
      { min: '0', max: '120', step: '0.5', 'aria-label': 'Durée à partir de laquelle un arrêt doit être saisi, en minutes' });
    var vCi = champ('number', s.vitesse_cible == null ? '' : s.vitesse_cible,
      { min: '1', max: '2000', step: '1', placeholder: 'habituelle', 'aria-label': 'Vitesse cible, unité de la variable vitesse' });
    vCi.title = 'Vue En direct, facteur performance : vitesse effective du poste / cette vitesse. '
      + 'Vide : la vitesse habituelle de la machine, lue sur l\'automate (7 derniers jours).';
    sSa.title = 'Journal de marche : un arrêt sans cause est « à qualifier » à partir de cette durée. '
      + 'Les plus courts restent visibles et comptés, sans être réclamés au conducteur.';
    mSt.title = 'Journal de marche : après « Démarrer un dossier » ou un calage, tout ce qui précède '
      + 'la première marche sans interruption de cette durée est compté en calage.';
    vMax.title = "En dessous de cette vitesse, la machine est à l'arrêt (unité de la variable vitesse).";
    dMin.title = 'Un arrêt plus court est un micro-arrêt : compté en bloc, sans ligne à lui.';
    [['Libellé', lib], ['Adresse', adr], ['Nœud des variables', esp], ['Lecture (ms)', itv],
     ['Arrêt sous (vitesse)', vMax], ['Arrêt dès (s)', dMin], ['Marche stable (s)', mSt],
     ['Arrêt à saisir dès (min)', sSa], ['Vitesse cible', vCi]].forEach(function (p) {
      var b = el('label', 'msig-bloc'); b.appendChild(el('span', 'msig-lib', p[0])); b.appendChild(p[1]); ligne.appendChild(b);
    });
    var ba = el('label', 'msig-coche'); ba.appendChild(act); ba.appendChild(el('span', null, 'Active')); ligne.appendChild(ba);
    var btn = el('button', 'btn', 'Enregistrer la source');
    btn.type = 'button';
    btn.addEventListener('click', function () {
      enregistrerSource(s.id, { libelle: lib.value, adresse: adr.value, espace: esp.value,
        intervalle_ms: Number(itv.value), actif: act.checked,
        arret_vitesse_max: Number(vMax.value), arret_duree_min_s: Number(dMin.value),
        marche_stable_s: Number(mSt.value), saisie_arret_min_s: Math.round(Number(sSa.value) * 60),
        vitesse_cible: vCi.value === '' ? null : Number(vCi.value) });
    });
    c.appendChild(ligne);
    c.appendChild(btn);
    c.appendChild(blocVariables(s));
    return c;
  }

  function blocVariables(s) {
    var vars = E.variables[s.id] || [];
    var b = el('div', 'msig-vars');
    var tete = el('div', 'msig-barre');
    var rech = champ('search', E.filtre, { placeholder: 'Rechercher (nom automate, libellé, unité)', 'aria-label': 'Rechercher une variable' });
    var role = champ('select', null, { 'aria-label': 'Filtrer par rôle' });
    role.appendChild(new Option('Tous les rôles', ''));
    E.roles.forEach(function (r) { role.appendChild(new Option(ROLES_LIB[r] || r, r)); });
    role.value = E.role;
    var tl = el('label', 'msig-coche');
    var tc = champ('checkbox', E.tuiles, { 'aria-label': 'Tuiles seulement' });
    tl.appendChild(tc); tl.appendChild(el('span', null, 'Tuiles de la vue en direct'));
    var compte = el('span', 'msig-compte');
    tete.appendChild(rech); tete.appendChild(role); tete.appendChild(tl); tete.appendChild(compte);
    b.appendChild(tete);

    var zone = el('div', 'msig-table-zone');
    b.appendChild(zone);

    function lignes() {
      while (zone.firstChild) zone.removeChild(zone.firstChild);
      var f = E.filtre.trim().toLowerCase();
      var vis = vars.filter(function (v) {
        if (E.role && v.role !== E.role) return false;
        if (E.tuiles && !v.afficher) return false;
        if (!f) return true;
        return [v.nom, v.libelle, v.unite, v.libelle_defaut].some(function (x) { return x && String(x).toLowerCase().indexOf(f) !== -1; });
      });
      compte.textContent = vis.length + ' / ' + vars.length + ' variable' + (vars.length > 1 ? 's' : '');
      if (!vis.length) {
        zone.appendChild(el('p', 'sub', f ? 'Aucun résultat pour « ' + E.filtre.trim() + ' »' : 'Aucune variable pour ce filtre.'));
        return;
      }
      var t = el('table', 'msig-table');
      var th = el('tr');
      ['Nom automate', 'Libellé', 'Unité', 'Rôle', 'Tuile', 'Ordre', 'Déc.', 'Objectif', 'Bande morte', 'Enregistrée', 'Valeur'].forEach(function (x) { th.appendChild(el('th', null, x)); });
      var thead = el('thead'); thead.appendChild(th); t.appendChild(thead);
      var tb = el('tbody');
      vis.forEach(function (v) { tb.appendChild(ligne(v, vars)); });
      t.appendChild(tb);
      zone.appendChild(t);
    }

    rech.addEventListener('input', function () { E.filtre = rech.value; lignes(); });
    rech.addEventListener('keydown', function (e) { if (e.key === 'Escape') { rech.value = ''; E.filtre = ''; lignes(); } });
    role.addEventListener('change', function () { E.role = role.value; lignes(); });
    tc.addEventListener('change', function () { E.tuiles = tc.checked; lignes(); });
    lignes();
    return b;
  }

  function ligne(v, vars) {
    var tr = el('tr');
    var nom = el('td', 'msig-nom', v.nom);
    nom.title = v.type_valeur || '';
    tr.appendChild(nom);

    function cellule(input, cle, lire) {
      var td = el('td');
      td.appendChild(input);
      var evt = (input.type === 'checkbox' || input.tagName === 'SELECT') ? 'change' : 'change';
      input.addEventListener(evt, function () { enregistrerVariable(v, cle, lire(input), input); });
      tr.appendChild(td);
    }
    var lib = champ('text', v.libelle || '', { maxlength: '120', placeholder: v.libelle_defaut, 'aria-label': 'Libellé' });
    cellule(lib, 'libelle', function (i) { return i.value; });
    cellule(champ('text', v.unite || '', { maxlength: '20', 'aria-label': 'Unité', class: 'msig-champ msig-court' }), 'unite', function (i) { return i.value; });
    var role = champ('select', null, { 'aria-label': 'Rôle' });
    E.roles.forEach(function (r) { role.appendChild(new Option(ROLES_LIB[r] || r, r)); });
    role.value = v.role;
    cellule(role, 'role', function (i) { return i.value; });
    cellule(champ('checkbox', v.afficher, { 'aria-label': 'Tuile de la vue en direct' }), 'afficher', function (i) { return i.checked; });
    cellule(champ('number', v.ordre, { step: '10', 'aria-label': 'Ordre', class: 'msig-champ msig-court' }), 'ordre', function (i) { return Number(i.value || 0); });
    cellule(champ('number', v.decimales == null ? '' : v.decimales, { min: '0', max: '6', 'aria-label': 'Décimales', class: 'msig-champ msig-court', placeholder: 'auto' }), 'decimales', function (i) { return i.value === '' ? null : Number(i.value); });
    var cible = champ('select', null, { 'aria-label': 'Objectif' });
    cible.appendChild(new Option('—', ''));
    vars.forEach(function (o) {
      if (o.id !== v.id && (o.role === 'reglage' || o.role === 'compteur' || o.id === v.cible_variable_id))
        cible.appendChild(new Option(o.libelle || o.libelle_defaut, String(o.id)));
    });
    cible.value = v.cible_variable_id ? String(v.cible_variable_id) : '';
    cellule(cible, 'cible_variable_id', function (i) { return i.value ? Number(i.value) : null; });
    cellule(champ('number', v.bande_morte, { min: '0', step: 'any', 'aria-label': 'Bande morte', class: 'msig-champ msig-court' }), 'bande_morte', function (i) { return Number(i.value || 0); });
    cellule(champ('checkbox', v.enregistrer, { 'aria-label': 'Enregistrer l\'historique' }), 'enregistrer', function (i) { return i.checked; });
    tr.appendChild(el('td', 'msig-val', valeurTexte(v.valeur)));
    return tr;
  }

  function formulaireAjout() {
    var c = el('div', 'msig-carte');
    c.appendChild(el('h4', 'msig-titre', 'Ajouter une source'));
    c.appendChild(el('p', 'sub', 'Automate lisible en OPC UA (adresse opc.tcp://…). Le collecteur déclare les variables au premier envoi ; elles se qualifient ensuite ici.'));
    var ligne = el('div', 'msig-ligne');
    var lib = champ('text', '', { maxlength: '80', placeholder: 'Ex. Presse, Enrouleur' });
    var adr = champ('text', '', { maxlength: '200', placeholder: 'opc.tcp://192.168.100.x:4840' });
    var esp = champ('text', '', { maxlength: '200', placeholder: 'ns=2;s=Application.…' });
    [['Libellé', lib], ['Adresse', adr], ['Nœud des variables', esp]].forEach(function (p) {
      var b = el('label', 'msig-bloc'); b.appendChild(el('span', 'msig-lib', p[0])); b.appendChild(p[1]); ligne.appendChild(b);
    });
    c.appendChild(ligne);
    var btn = el('button', 'btn', 'Ajouter la source');
    btn.type = 'button';
    btn.addEventListener('click', async function () {
      try {
        await appel('/api/machine/sources', json('POST', { machine_id: Number(E.machineId), libelle: lib.value, adresse: adr.value, espace: esp.value || null }));
        notifier('Source ajoutée.');
        charger();
      } catch (e) { notifier(e.message, 'danger'); }
    });
    c.appendChild(btn);
    return c;
  }

  function rendre() {
    vider();
    E.el.appendChild(el('p', 'sub msig-intro',
      'Données lues sur l\'automate par le collecteur OPC UA, en lecture seule. Les tuiles cochées et les alarmes actives forment la vue « En direct » de la saisie et de MyProd. Chaque champ s\'enregistre dès qu\'on le quitte.'));
    (E.sources || []).forEach(function (s) { E.el.appendChild(carteSource(s)); });
    E.el.appendChild(formulaireAjout());
  }

  window.MysMachineSignaux = {
    render: function (el0, machineId) {
      E.el = el0;
      if (String(machineId) !== String(E.machineId)) {
        E.machineId = machineId; E.sources = null; E.variables = {}; E.filtre = ''; E.role = ''; E.tuiles = false;
      }
      vider();
      E.el.appendChild(el('p', 'sub', 'Chargement…'));
      charger();
    }
  };
})();
