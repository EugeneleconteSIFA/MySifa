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
 *   Historique — entre deux contrôles : le prochain à réaliser et ceux des
 *      12 dernières heures sur la machine : conformes, non conformes, manqués
 *      (machine arrêtée alors que le contrôle était dû).
 *
 * Retour du 10/12/2026 : rien ne doit défiler. Dans la colonne, la carte
 * perd description, aides et tolérances (en infobulle), les tests visuels
 * deviennent des étiquettes, chaque test technique tient sur une ligne et
 * l'historique s'efface pendant le contrôle.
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
      P.blocs.forEach(laisserOuvert);
      verifierRelance();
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
      // Contrôle validé : un formulaire vierge revient, le temps que le
      // nouveau délai arrive du serveur.
      if (!occupe) setTimeout(function () { laisserOuvert(b); }, 900);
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

  // Dernier contrôle validé, conforme ou non, de l'historique affiché.
  function dateDernierTest(it) {
    var dern = null;
    (it.historique || []).forEach(function (x) {
      if (x.etat !== 'conforme' && x.etat !== 'non_conforme') return;
      var d = dateDe(x.le);
      if (d && (!dern || d > dern)) dern = d;
    });
    return dern;
  }
  // « Dernier test il y a 32 min », à la place de l'intervalle pendant le
  // contrôle (10/12/2026).
  function dernierTest(it) {
    var dern = dateDernierTest(it);
    if (!dern) return 'Aucun test depuis ' + ((P.data && P.data.historique_heures) || 12) + ' h';
    var min = Math.max(0, Math.floor((maintenant().getTime() - dern.getTime()) / 60000));
    return min < 1 ? 'Dernier test à l\u2019instant' : 'Dernier test il y a ' + duree(min);
  }
  // Minutes sans contrôle, machine en production : depuis le dernier test,
  // ou, sans test dans l'historique, depuis le début de l'intervalle en cours
  // (échéance moins intervalle : la production a démarré là). null = machine
  // hors production.
  function minutesSansTest(it) {
    if (!it.echeance) return null;
    var base = dateDernierTest(it);
    if (!base) {
      var e = dateDe(it.echeance);
      if (!e) return null;
      base = new Date(e.getTime() - (it.intervalle || 0) * 60000);
    }
    return Math.floor((maintenant().getTime() - base.getTime()) / 60000);
  }

  function dessinerEtat(b) {
    var it = b.item;
    var cls = 'fc-etat';
    var restant = minutesRestantes(it);
    var progression = 0;
    if (!it.echeance) {
      cls += ' fc-etat--pause';
      b.etatTxt.textContent = 'Machine hors production';
      b.etatSous.textContent = '';
    } else if (restant <= 0) {
      cls += ' fc-etat--afaire';
      var retard = -restant;
      b.etatTxt.textContent = retard >= 1 ? 'En retard de ' + duree(retard) : 'Contrôle à faire';
      b.etatSous.textContent = 'depuis ' + hhmm(it.echeance);
      progression = 1;
    } else {
      if (restant <= 5) cls += ' fc-etat--bientot';
      b.etatTxt.textContent = 'Prochain dans ' + duree(restant);
      b.etatSous.textContent = 'à ' + hhmm(it.echeance);
      progression = it.intervalle ? Math.max(0, Math.min(1, 1 - restant / it.intervalle)) : 0;
    }
    // Formulaire ouvert (il l'est en permanence, machine en production) :
    // l'état reste celui du compte à rebours, le dernier test à droite.
    if (b.racine.classList.contains('fc-en-cours')) {
      b.etatSous.textContent = dernierTest(it);
    }
    // Machine en production : formulaire permanent, sans bouton Fermer.
    b.racine.classList.toggle('fc-auto', !!it.echeance);
    var sans = minutesSansTest(it);
    var seuil = (P.data && P.data.relance_minutes) || 0;
    b.etatSous.classList.toggle('fc-etat-sous--alerte',
      b.racine.classList.contains('fc-en-cours') && seuil > 0 && sans !== null && sans >= seuil);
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

  // ── Relance : pas de contrôle validé depuis 1 h 30 (CONTROLE_RELANCE_MINUTES
  // de config.py), machine en production. Une fenêtre au milieu de l'écran,
  // même si la carte attend déjà dans la colonne. Fermée, elle revient après
  // CONTROLE_RELANCE_REPETER_MINUTES tant qu'aucun test n'est validé.
  function verifierRelance() {
    var seuil = (P.data && P.data.relance_minutes) || 0;
    if (!seuil || !P.el || P.el.hidden) { fermerRelance(); return; }
    var pire = null;
    P.blocs.forEach(function (b) {
      var m = minutesSansTest(b.item);
      if (m !== null && m >= seuil && (!pire || m > pire.min)) pire = { b: b, min: m };
    });
    if (!pire) { fermerRelance(); P.relanceRepos = 0; return; }
    if (P.relance) { majRelance(pire); return; }
    if (P.relanceRepos && Date.now() < P.relanceRepos) return;
    ouvrirRelance(pire);
  }

  function majRelance(p) {
    P.relance.cible = p.b;
    P.relance.titre.textContent = 'Aucun contrôle depuis ' + duree(p.min);
    var dern = dateDernierTest(p.b.item);
    P.relance.texte.textContent = (dern
      ? 'Dernier test validé à ' + String(dern.getHours()).padStart(2, '0') + ':' + String(dern.getMinutes()).padStart(2, '0') + '. '
      : 'Aucun test validé depuis le début de la production. ')
      + (p.b.item.nom || 'Contrôle produit') + ' à faire maintenant.';
  }

  function ouvrirRelance(p) {
    var voile = el('div', 'fc-relance');
    voile.setAttribute('role', 'alertdialog');
    voile.setAttribute('aria-modal', 'true');
    var boite = el('div', 'fc-relance-boite');
    var titre = el('h2', 'fc-relance-titre');
    titre.id = 'fc-relance-titre';
    voile.setAttribute('aria-labelledby', titre.id);
    var texte = el('p', 'fc-relance-texte');
    var faire = el('button', 'fc-relance-faire', 'Faire le contrôle');
    faire.type = 'button';
    var plusTard = el('button', 'fc-relance-tard', 'Rappeler dans ' + duree((P.data && P.data.relance_repeter_minutes) || 15));
    plusTard.type = 'button';
    boite.appendChild(titre); boite.appendChild(texte);
    var actions = el('div', 'fc-relance-actions');
    actions.appendChild(plusTard); actions.appendChild(faire);
    boite.appendChild(actions);
    voile.appendChild(boite);
    P.relance = { voile: voile, titre: titre, texte: texte, cible: p.b };
    majRelance(p);
    faire.addEventListener('click', function () {
      var b = P.relance && P.relance.cible;
      reporterRelance();
      if (!b) return;
      if (b.racine.classList.contains('fc-en-cours')) signaler(b);
      else faireMaintenant(b);
    });
    plusTard.addEventListener('click', reporterRelance);
    document.body.appendChild(voile);
    requestAnimationFrame(function () { faire.focus(); });
  }

  function reporterRelance() {
    var rep = (P.data && P.data.relance_repeter_minutes) || 15;
    P.relanceRepos = Date.now() + rep * 60000;
    fermerRelance();
  }

  function fermerRelance() {
    if (!P.relance) return;
    P.relance.voile.remove();
    P.relance = null;
  }

  // La carte est déjà dans la colonne : la faire remarquer.
  function signaler(b) {
    b.racine.classList.remove('fc-signal');
    void b.racine.offsetWidth;
    b.racine.classList.add('fc-signal');
    setTimeout(function () { b.racine.classList.remove('fc-signal'); }, 2400);
  }

  function tick() {
    P.blocs.forEach(laisserOuvert);
    verifierRelance();
    P.blocs.forEach(dessinerEtat);
    P.blocs.forEach(function (b) { if (!b.racine.classList.contains('fc-en-cours')) dessinerHisto(b); });
  }

  // ── Formulaire laissé ouvert (10/12/2026) ──
  // Machine en production, la colonne montre toujours le contrôle prêt à
  // remplir : l'opérateur le fait quand il veut, sans passer par un bouton.
  // L'ouvrir n'envoie rien au serveur ; seule la validation compte.
  // Machine arrêtée : la colonne garde le bouton et l'historique.
  function laisserOuvert(b) {
    if (!b || !b.item || !b.item.echeance) return;
    if (!P.el || P.el.hidden || !b.racine.isConnected) return;
    if (P.blocs.get(b.id) !== b) return;
    if (b.hote.querySelector('.ta-sim')) return;
    var A = global.MysifaAlerts;
    if (!A || !A.ouvrir || (A.affichee && A.affichee(b.id))) return;
    A.ouvrir(b.item, { machine: P.machine || '' });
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
