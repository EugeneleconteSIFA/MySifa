/**
 * MySifa — Contrôle produit : panneau fixe à droite de la saisie prod.
 *
 * Demande du 10/12/2026 : l'inspection des produits finis ne flotte plus
 * par-dessus la saisie ; elle a sa colonne, à droite, entre l'en-tête et le
 * pied de page, qui dit en permanence :
 *
 *   1. Tests visuels, 2. Tests techniques — la carte du contrôle quand il est
 *      dû (ou lancé à la main), rendue par le moteur des alertes
 *      (mysifa_alert_runtime.js) puis rangée ici. Validation et archive sont
 *      celles des alertes : POST /api/maintenance/alerts/{id}/ack.
 *   3. Historique — le prochain contrôle à réaliser et ceux des 12 dernières
 *      heures sur la machine : conformes, non conformes, manqués (machine
 *      arrêtée alors que le contrôle était dû).
 *
 * Entre deux contrôles, l'en-tête compte les minutes jusqu'au prochain. Les
 * admins des alertes règlent l'intervalle d'un clic dessus.
 *
 * Seules les alertes placées « panneau » (MyMaintenance › Affichage) y
 * entrent : GET /api/maintenance/controles/panneau. Hors de l'onglet Saisie
 * ou sous 900 px, la colonne disparaît et la carte redevient flottante.
 *
 * La colonne vit hors de #root : la page reconstruit #root à chaque rendu,
 * et un contrôle à moitié rempli ne doit pas être effacé.
 *
 * Usage (fabrication_page.py) :
 *   MySifaControle.monter({ machine: () => nom, visible: () => bool });
 *   MySifaControle.layout();   // après chaque rendu de la page
 */
(function (global) {
  'use strict';
  if (global.MySifaControle) return;

  var POLL_MS = 30000;
  var TICK_MS = 15000;
  var LARGEUR_MIN = 901;

  var P = {
    el: null, opts: null, data: null, decalage: 0, machine: null,
    visible: false, blocs: new Map(), charge: false, enCours: false,
  };

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }
  function toast(msg, err) {
    if (typeof global.showToast === 'function') { try { return global.showToast(msg, err ? 'danger' : 'success'); } catch (e) {} }
    if (typeof global.toast === 'function') global.toast(msg, !!err);
  }
  // Dates du serveur : heure de Paris, sans fuseau (« 2026-12-10T09:55:00 »).
  function dateDe(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?/.exec(iso || '');
    return m ? new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] || 0)) : null;
  }
  function hhmm(iso) {
    var d = dateDe(iso);
    if (!d) return '';
    return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  }
  function maintenant() { return new Date(Date.now() + P.decalage); }
  function duree(min) {
    if (min < 60) return min + ' min';
    var h = Math.floor(min / 60), m = min % 60;
    return h + ' h' + (m ? ' ' + String(m).padStart(2, '0') : '');
  }

  // ── Visibilité et place à l'écran ──
  function doitEtreVisible() {
    if (!P.el || !P.data || !P.data.items || !P.data.items.length) return false;
    if (global.innerWidth < LARGEUR_MIN) return false;
    try { return !P.opts.visible || !!P.opts.visible(); } catch (e) { return false; }
  }

  function layout() {
    if (!P.el) return;
    var m = '';
    try { m = (P.opts.machine && P.opts.machine()) || ''; } catch (e) {}
    if (m !== P.machine) { P.machine = m; charger(); }
    var vis = doitEtreVisible();
    if (vis) {
      // Entre le haut de la zone de saisie et le haut du pied de page : la
      // colonne ne descend jamais sur le pied de page.
      var main = document.querySelector('.fab-main');
      var pied = document.querySelector('.fab-footer');
      var haut = main ? Math.max(0, Math.round(main.getBoundingClientRect().top)) : 0;
      var bas = pied ? Math.max(0, Math.round(global.innerHeight - pied.getBoundingClientRect().top)) : 0;
      P.el.style.top = haut + 'px';
      P.el.style.bottom = bas + 'px';
    }
    if (vis !== P.visible) {
      P.visible = vis;
      P.el.hidden = !vis;
      document.body.classList.toggle('fab-controle-on', vis);
      replacer();
      // La grille de la page change de largeur : le dock se recale.
      try { if (global.MySifaDock && global.MySifaDock.layout) global.MySifaDock.layout(); } catch (e) {}
    }
  }

  function replacer() {
    try { if (global.MysifaAlerts && global.MysifaAlerts.replacer) global.MysifaAlerts.replacer(); } catch (e) {}
  }

  // ── Données ──
  async function charger() {
    if (!P.el || P.enCours) return;
    P.enCours = true;
    try {
      var url = '/api/maintenance/controles/panneau' + (P.machine ? '?machine=' + encodeURIComponent(P.machine) : '');
      var r = await fetch(url, { credentials: 'same-origin' });
      if (!r.ok) { P.data = null; return; }
      var d = await r.json();
      var srv = dateDe(d.maintenant);
      P.decalage = srv ? srv.getTime() - Date.now() : 0;
      P.data = d;
      dessiner();
    } catch (e) {
      // Réseau coupé : on garde l'affichage précédent, le compte à rebours continue.
    } finally {
      P.enCours = false;
      P.charge = true;
      layout();
      replacer();
    }
  }

  // ── Rendu ──
  function bloc(item) {
    var b = P.blocs.get(item.id);
    if (b) return b;
    b = { id: item.id, item: item };
    b.racine = el('section', 'fc-bloc');
    b.racine.setAttribute('data-controle', String(item.id));

    var tete = el('header', 'fc-tete');
    var ligne = el('div', 'fc-ligne-titre');
    b.nom = el('div', 'fc-nom');
    b.intervalle = el('button', 'fc-intervalle');
    b.intervalle.type = 'button';
    b.intervalle.addEventListener('click', function () { ouvrirReglage(b); });
    ligne.appendChild(b.nom);
    ligne.appendChild(b.intervalle);
    tete.appendChild(ligne);
    b.reglage = el('div', 'fc-reglage');
    b.reglage.hidden = true;
    tete.appendChild(b.reglage);

    b.etat = el('div', 'fc-etat');
    b.etatTxt = el('div', 'fc-etat-txt');
    b.etatSous = el('div', 'fc-etat-sous');
    b.etat.appendChild(b.etatTxt);
    b.etat.appendChild(b.etatSous);
    tete.appendChild(b.etat);
    b.barre = el('div', 'fc-barre');
    b.barreIn = el('i');
    b.barre.appendChild(b.barreIn);
    tete.appendChild(b.barre);
    b.racine.appendChild(tete);

    var corps = el('div', 'fc-corps');
    // La carte du contrôle (tests visuels, tests techniques) se range ici.
    b.hote = el('div', 'fc-hote');
    corps.appendChild(b.hote);
    b.attente = el('div', 'fc-attente');
    b.faire = el('button', 'fc-faire', 'Faire le contrôle maintenant');
    b.faire.type = 'button';
    b.faire.addEventListener('click', function () { faireMaintenant(b); });
    b.attente.appendChild(b.faire);
    corps.appendChild(b.attente);

    b.histo = el('div', 'fc-histo');
    corps.appendChild(b.histo);
    b.racine.appendChild(corps);

    // La carte arrive et repart (validation, fermeture, arrêt machine) :
    // la colonne bascule entre « en cours » et « en attente ».
    new MutationObserver(function () {
      var occupe = !!b.hote.querySelector('.ta-sim');
      b.racine.classList.toggle('fc-en-cours', occupe);
      dessinerEtat(b);
      dessinerHisto(b);
      if (occupe) b.hote.scrollIntoView({ block: 'nearest' });
    }).observe(b.hote, { childList: true });

    P.blocs.set(item.id, b);
    P.el.appendChild(b.racine);
    return b;
  }

  function dessiner() {
    if (!P.el) return;
    var items = (P.data && P.data.items) || [];
    var vus = new Set();
    items.forEach(function (it) {
      vus.add(it.id);
      var b = bloc(it);
      b.item = it;
      b.nom.textContent = it.nom || 'Contrôle produit';
      b.intervalle.textContent = it.intervalle ? 'toutes les ' + duree(it.intervalle) : '';
      b.intervalle.disabled = !(P.data && P.data.peut_regler);
      b.intervalle.title = b.intervalle.disabled ? 'Intervalle réglé dans MyMaintenance' : 'Changer l\'intervalle entre deux contrôles';
      dessinerEtat(b);
      dessinerHisto(b);
    });
    // Contrôle retiré du panneau : sa carte éventuelle repart flotter.
    P.blocs.forEach(function (b, id) {
      if (vus.has(id)) return;
      P.blocs.delete(id);
      var carte = b.hote.querySelector('.ta-sim');
      if (carte) document.body.appendChild(carte);
      b.racine.remove();
    });
    P.el.classList.toggle('fc-plusieurs', items.length > 1);
  }

  function minutesRestantes(item) {
    var e = dateDe(item.echeance);
    if (!e) return null;
    return Math.ceil((e.getTime() - maintenant().getTime()) / 60000);
  }

  function dessinerEtat(b) {
    var it = b.item;
    var cls = 'fc-etat';
    var restant = minutesRestantes(it);
    var progression = 0;
    if (!it.echeance) {
      cls += ' fc-etat--pause';
      b.etatTxt.textContent = P.data && P.data.en_production === false ? 'Machine hors production' : 'En attente de production';
      b.etatSous.textContent = 'Le compte repart à la reprise de la production.';
    } else if (restant <= 0) {
      cls += ' fc-etat--afaire';
      var retard = -restant;
      b.etatTxt.textContent = retard >= 1 ? 'En retard de ' + duree(retard) : 'Contrôle à faire';
      b.etatSous.textContent = 'Dû depuis ' + hhmm(it.echeance) + '.';
      progression = 1;
    } else {
      if (restant <= 5) cls += ' fc-etat--bientot';
      b.etatTxt.textContent = 'Prochain dans ' + duree(restant);
      b.etatSous.textContent = 'À réaliser à ' + hhmm(it.echeance) + '.';
      progression = it.intervalle ? Math.max(0, Math.min(1, 1 - restant / it.intervalle)) : 0;
    }
    if (b.racine.classList.contains('fc-en-cours')) {
      cls += ' fc-etat--encours';
      b.etatTxt.textContent = 'Contrôle en cours';
      b.etatSous.textContent = 'Valider en bas de la colonne.';
      progression = 1;
    }
    b.etat.className = cls;
    b.barreIn.style.width = Math.round(progression * 100) + '%';
    b.faire.textContent = (it.echeance && restant <= 0) ? 'Faire le contrôle' : 'Faire le contrôle maintenant';
    b.faire.classList.toggle('fc-faire--du', !!(it.echeance && restant <= 0));
  }

  var ETATS = {
    conforme: ['Conforme', 'ok'],
    non_conforme: ['Non conforme', 'nc'],
    manque: ['Non fait', 'manque'],
    esquive: ['Fermé', 'neutre'],
  };

  function dessinerHisto(b) {
    var it = b.item;
    var h = b.histo;
    h.textContent = '';
    var titre = el('div', 'fc-section-titre');
    if (b.racine.classList.contains('fc-en-cours')) titre.appendChild(el('span', 'n', '3'));
    titre.appendChild(document.createTextNode('Historique'));
    var hist = it.historique || [];
    var faits = hist.filter(function (x) { return x.etat === 'conforme' || x.etat === 'non_conforme'; }).length;
    var manques = hist.filter(function (x) { return x.etat === 'manque'; }).length;
    var resume = el('span', 'fc-resume', faits + ' fait' + (faits > 1 ? 's' : '') + (manques ? ' · ' + manques + ' non fait' + (manques > 1 ? 's' : '') : '')
      + ' · ' + ((P.data && P.data.historique_heures) || 12) + ' h');
    titre.appendChild(resume);
    h.appendChild(titre);

    var liste = el('ol', 'fc-liste');
    if (it.echeance && !b.racine.classList.contains('fc-en-cours')) {
      var a = el('li', 'fc-l fc-l--avenir');
      a.appendChild(el('span', 'fc-l-h', hhmm(it.echeance)));
      a.appendChild(el('span', 'fc-l-e', minutesRestantes(it) <= 0 ? 'À faire' : 'À réaliser'));
      a.appendChild(el('span', 'fc-l-q', it.no_dossier || ''));
      liste.appendChild(a);
    }
    hist.forEach(function (x) {
      var e = ETATS[x.etat] || ETATS.conforme;
      var li = el('li', 'fc-l fc-l--' + e[1]);
      li.appendChild(el('span', 'fc-l-h', hhmm(x.le)));
      li.appendChild(el('span', 'fc-l-e', e[0]));
      var qui = [x.par, x.dossier].filter(Boolean).join(' · ');
      li.appendChild(el('span', 'fc-l-q', qui));
      var bulle = [e[0] + ' à ' + hhmm(x.le), qui, x.detail].filter(Boolean).join('\n');
      li.title = bulle;
      liste.appendChild(li);
    });
    if (!liste.children.length) {
      h.appendChild(el('div', 'fc-vide', 'Aucun contrôle sur cette période.'));
    } else {
      h.appendChild(liste);
    }
  }

  function tick() {
    P.blocs.forEach(dessinerEtat);
    P.blocs.forEach(function (b) { if (!b.racine.classList.contains('fc-en-cours')) dessinerHisto(b); });
  }

  // ── Actions ──
  function faireMaintenant(b) {
    var A = global.MysifaAlerts;
    if (!A || !A.ouvrir) return;
    var deja = A.affichee && A.affichee(b.id);
    if (deja) { replacer(); return; }
    A.ouvrir(b.item, { machine: P.machine || '' });
  }

  function ouvrirReglage(b) {
    if (!(P.data && P.data.peut_regler)) return;
    var z = b.reglage;
    if (!z.hidden) { z.hidden = true; return; }
    z.textContent = '';
    var lbl = el('label', 'fc-reglage-lbl', 'Un contrôle toutes les');
    var inp = el('input', 'fc-reglage-inp');
    inp.type = 'number'; inp.min = '1'; inp.max = '10080'; inp.step = '1';
    inp.inputMode = 'numeric';
    inp.value = String(b.item.intervalle || '');
    var unite = el('span', 'fc-reglage-u', 'min');
    var ok = el('button', 'fc-reglage-ok', 'Enregistrer');
    ok.type = 'button';
    var annuler = el('button', 'fc-reglage-x', 'Annuler');
    annuler.type = 'button';
    annuler.addEventListener('click', function () { z.hidden = true; });
    async function enregistrer() {
      var v = parseInt(inp.value, 10);
      if (!(v >= 1 && v <= 10080)) { toast('Intervalle invalide — entre 1 et 10 080 minutes.', true); return; }
      ok.disabled = true;
      try {
        var r = await fetch('/api/maintenance/controles/' + b.id + '/intervalle', {
          method: 'PUT', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ minutes: v }),
        });
        if (!r.ok) {
          var msg = 'Intervalle non enregistré.';
          try { var j = await r.json(); if (j && j.detail) msg = String(j.detail); } catch (e) {}
          toast(msg, true);
          return;
        }
        z.hidden = true;
        toast('Intervalle enregistré : ' + duree(v) + '.');
        charger();
      } catch (e) {
        toast('Réseau indisponible — réessayer.', true);
      } finally { ok.disabled = false; }
    }
    ok.addEventListener('click', enregistrer);
    inp.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); enregistrer(); }
      if (e.key === 'Escape') { z.hidden = true; }
    });
    z.appendChild(lbl);
    var rang = el('div', 'fc-reglage-rang');
    rang.appendChild(inp); rang.appendChild(unite); rang.appendChild(ok); rang.appendChild(annuler);
    z.appendChild(rang);
    z.appendChild(el('div', 'fc-reglage-aide', 'Vaut pour toutes les machines de ce contrôle. Aussi réglable dans MyMaintenance.'));
    z.hidden = false;
    requestAnimationFrame(function () { inp.focus(); inp.select(); });
  }

  // ── API ──
  function monter(opts) {
    if (P.el) { P.opts = opts || P.opts; layout(); return; }
    P.opts = opts || {};
    P.el = el('aside', 'fc');
    P.el.id = 'fab-controle';
    P.el.setAttribute('aria-label', 'Contrôle produit');
    P.el.hidden = true;
    document.body.appendChild(P.el);
    setInterval(charger, POLL_MS);
    setInterval(tick, TICK_MS);
    global.addEventListener('mysifa-alerte-validee', function () { setTimeout(charger, 300); });
    global.addEventListener('resize', layout);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) charger(); });
    layout();
  }

  global.MySifaControle = {
    monter: monter,
    layout: layout,
    recharger: charger,
    // Où le moteur des alertes range la carte d'une alerte « panneau ».
    hote: function (alert) {
      if (!P.visible || !alert) return null;
      var b = P.blocs.get(alert.id);
      return b ? b.hote : null;
    },
  };
})(window);
