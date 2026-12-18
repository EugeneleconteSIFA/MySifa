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
    b.badge = el('div', 'fc-badge');
    if (P.badges) P.badges.appendChild(b.badge);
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
      // Contrôle validé, machine en production : le formulaire vierge revient
      // tout de suite, avant que l'écran ne se redessine. Attendre laissait
      // voir un instant l'ancienne vue (bouton et historique), retour du
      // 10/12/2026. La carte neuve se range d'elle-même dans la colonne.
      if (!occupe && b.racine.classList.contains('fc-auto')) {
        laisserOuvert(b);
        occupe = !!b.hote.querySelector('.ta-sim');
        if (!occupe) setTimeout(function () { laisserOuvert(b); }, 900);
      }
      if (occupe) rangerVisuel(b);
      b.racine.classList.toggle('fc-en-cours', occupe);
      dessinerEtat(b);
      dessinerHisto(b);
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
      if (b.badge) b.badge.remove();
      var carte = b.hote.querySelector('.ta-sim');
      if (carte) document.body.appendChild(carte);
      b.racine.remove();
    });
    P.el.classList.toggle('fc-plusieurs', items.length > 1);
    // Les badges portent le nom de leur partie dès qu'il y a deux contrôles.
    P.blocs.forEach(dessinerEtat);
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
  // Libellé court d'un contrôle dans l'en-tête, quand il y en a plusieurs.
  function libelleCourt(it) {
    if (it.partie === 'visuel') return 'Visuel';
    if (it.partie === 'technique') return 'Technique';
    return it.nom || 'Contrôle';
  }
  function dernierTest(it, court) {
    var dern = dateDernierTest(it);
    var h = ((P.data && P.data.historique_heures) || 12) + ' h';
    if (court) {
      var lib = libelleCourt(it);
      if (!dern) return lib + ' · aucun test depuis ' + h;
      var m = Math.max(0, Math.floor((maintenant().getTime() - dern.getTime()) / 60000));
      return lib + ' · ' + (m < 1 ? 'à l\u2019instant' : 'il y a ' + duree(m));
    }
    if (!dern) return 'Aucun test depuis ' + h;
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

  // En-tête (10/12/2026) : un seul titre, « Conformité », et un badge sur
  // le dernier test validé : vert sous CONTROLE_BADGE_VERT_MINUTES, rouge
  // au-delà de CONTROLE_BADGE_ROUGE_MINUTES, orange entre les deux
  // (config.py). Machine arrêtée : badge neutre, rien ne presse.
  function tonDernierTest(it) {
    if (!it.echeance) return 'neutre';
    var sans = minutesSansTest(it);
    if (sans === null) return 'neutre';
    var vert = (P.data && P.data.badge_vert_minutes) || 30;
    var rouge = (P.data && P.data.badge_rouge_minutes) || 45;
    if (!dateDernierTest(it) || sans > rouge) return 'retard';
    return sans < vert ? 'ok' : 'bientot';
  }

  // Barre de l'en-tête : le contrôle le plus en retard, pleine au seuil rouge.
  var RANG_TON = { neutre: 0, ok: 1, bientot: 2, retard: 3 };
  function majBarre() {
    if (!P.barre) return;
    var pire = null, pireSans = 0;
    var rouge = (P.data && P.data.badge_rouge_minutes) || 45;
    P.blocs.forEach(function (b) {
      if (!b.item || !b.ton) return;
      var s = minutesSansTest(b.item);
      if (!pire || RANG_TON[b.ton] > RANG_TON[pire.ton] || (b.ton === pire.ton && (s || 0) > pireSans)) { pire = b; pireSans = s || 0; }
    });
    P.barre.className = 'fc-barre fc-barre--' + (pire ? pire.ton : 'neutre');
    var largeur = (!pire || pire.ton === 'neutre') ? 0 : Math.min(1, Math.max(0, pireSans / rouge));
    P.barreIn.style.width = Math.round(largeur * 100) + '%';
  }

  function dessinerEtat(b) {
    var it = b.item;
    var ton = tonDernierTest(it);
    var restant = minutesRestantes(it);
    b.ton = ton;
    b.badge.textContent = dernierTest(it, P.blocs.size > 1);
    b.badge.className = 'fc-badge fc-badge--' + ton;
    b.badge.title = it.echeance ? (it.nom || 'Contrôle produit') + ' · prochain à ' + hhmm(it.echeance) : 'Machine hors production';
    majBarre();
    // Machine en production : formulaire permanent, sans bouton Fermer.
    b.racine.classList.toggle('fc-auto', !!it.echeance);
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
    // Retour du 16/12/2026 : seulement les 3 derniers tests, le reste
    // derrière « Afficher plus ». Le choix tient jusqu'au rechargement.
    var MAX = 3;
    var reste = Math.max(0, hist.length - MAX);
    (b.histoTout ? hist : hist.slice(0, MAX)).forEach(function (x) {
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
      if (reste) {
        var plus = el('button', 'fc-plus', b.histoTout ? 'Afficher moins' : 'Afficher plus (' + reste + ')');
        plus.type = 'button';
        plus.addEventListener('click', function () { b.histoTout = !b.histoTout; dessinerHisto(b); });
        h.appendChild(plus);
      }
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

  // Carte des seuls tests visuels : « Valider » sur la même ligne que
  // « Annoncer une non-conformité », pour que les deux contrôles tiennent
  // dans la colonne. Les gestionnaires de la carte cherchent leurs éléments
  // dans la carte, pas par position : les déplacer ne change rien.
  function rangerVisuel(b) {
    var carte = b.hote.querySelector('.ta-sim');
    if (!carte || carte._fcRangee) return;
    if (!carte.querySelector('.ta-section-visuels') || carte.querySelector('.ta-section-techniques')) return;
    var nc = carte.querySelector('.ta-vis-nc');
    var actions = carte.querySelector('.ta-sim-actions');
    if (!nc || !actions) return;
    var rang = el('div', 'fc-vis-rang');
    nc.parentNode.insertBefore(rang, nc);
    rang.appendChild(nc);
    rang.appendChild(actions);
    carte._fcRangee = true;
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
    // En-tête commun : « Conformité » et un badge par contrôle (tests
    // visuels, tests techniques), au-dessus des formulaires.
    var tete = el('header', 'fc-tete-globale');
    tete.appendChild(el('div', 'fc-titre', 'Conformité'));
    P.badges = el('div', 'fc-badges');
    tete.appendChild(P.badges);
    P.barre = el('div', 'fc-barre');
    P.barreIn = el('i');
    P.barre.appendChild(P.barreIn);
    tete.appendChild(P.barre);
    P.el.appendChild(tete);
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
