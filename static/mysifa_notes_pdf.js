/**
 * MySifa — Mes notes : « Convertir en PDF ».
 *
 * Fenêtre de mise en page avec aperçu à jour : page de garde, sommaire,
 * titres numérotés, en-tête et pied (page x / n), orientation, marges,
 * taille du texte, sous-pages à la suite, PDF joints en annexe. Le PDF est
 * produit par le serveur (GET /api/postits/{id}/export.pdf, options en
 * paramètres — app/services/notes_export.py, OPTIONS_PDF).
 *
 * Les derniers choix sont gardés dans ce navigateur. Se branche sur la page
 * par window.MySifaNotesPage (static/mysifa_notes.js).
 */
(function () {
  'use strict';
  var PAGE = window.MySifaNotesPage;
  if (!PAGE) return;
  var S = PAGE.S;
  var esc = PAGE.esc;

  var CLE = 'mysifa_notes_pdf';
  var DEFAUTS = {
    garde: false, sommaire: false, numeros: false, entete: true, orientation: 'portrait',
    taille: 'normal', marges: 'normales', sous_pages: false, annexes: false,
  };
  /* Préréglages : un clic règle tout, chaque case reste modifiable ensuite. */
  var PRESETS = {
    simple: { libelle: 'Simple', aide: 'La note telle quelle', o: { garde: false, sommaire: false, numeros: false, entete: true } },
    compte_rendu: { libelle: 'Compte rendu', aide: 'Sommaire, titres numérotés', o: { garde: false, sommaire: true, numeros: true, entete: true } },
    rapport: { libelle: 'Rapport', aide: 'Page de garde, sommaire, annexes', o: { garde: true, sommaire: true, numeros: true, entete: true, annexes: true } },
  };

  function lire() {
    var o = Object.assign({}, DEFAUTS);
    try { Object.assign(o, JSON.parse(localStorage.getItem(CLE) || '{}')); } catch (e) {}
    o.sous_titre = '';
    return o;
  }
  function garder(o) {
    var x = Object.assign({}, o);
    delete x.sous_titre;
    try { localStorage.setItem(CLE, JSON.stringify(x)); } catch (e) {}
  }

  function adresse(n, o, apercu) {
    var q = [];
    Object.keys(DEFAUTS).forEach(function (k) {
      var v = o[k];
      q.push(k + '=' + encodeURIComponent(typeof v === 'boolean' ? (v ? '1' : '0') : v));
    });
    if (o.sous_titre) q.push('sous_titre=' + encodeURIComponent(o.sous_titre));
    if (apercu) q.push('apercu=1');
    return '/api/postits/' + n.id + '/export.pdf?' + q.join('&');
  }

  function aDesSousPages(n) {
    var ed = S.ed;
    var blocs = ed && ed.blocs ? ed.blocs() : [];
    return blocs.some(function (b) { return b.type === 'page'; });
  }
  function aDesPdf() {
    var blocs = S.ed && S.ed.blocs ? S.ed.blocs() : [];
    return blocs.some(function (b) { return b.type === 'fichier' && b.ext === 'pdf'; });
  }

  function caseHtml(k, libelle, aide, o, desactive) {
    return '<label class="nt-pdf-case' + (desactive ? ' inactif' : '') + '"><input type="checkbox" data-o="' + k + '"' +
      (o[k] ? ' checked' : '') + (desactive ? ' disabled' : '') + '><span><b>' + esc(libelle) + '</b><small>' + esc(aide) + '</small></span></label>';
  }
  function choixHtml(k, libelle, valeurs, o) {
    return '<div class="nt-pdf-choix"><span>' + esc(libelle) + '</span><div class="nt-pdf-seg" role="group" aria-label="' + esc(libelle) + '">' +
      valeurs.map(function (v) {
        return '<button type="button" data-o="' + k + '" data-v="' + v[0] + '"' + (o[k] === v[0] ? ' class="sel" aria-pressed="true"' : ' aria-pressed="false"') + '>' + esc(v[1]) + '</button>';
      }).join('') + '</div></div>';
  }

  function ouvrir() {
    var n = S.vue === 'note' ? S.courante : null;
    if (!n) return;
    if (S.ed && S.ed.vider) { try { S.ed.vider(); } catch (e) {} }   /* dernière frappe enregistrée */
    var o = lire();
    var sousPages = aDesSousPages(n);
    var pdfJoints = aDesPdf();
    var root = document.getElementById('mroot');
    root.innerHTML =
      '<div class="nt-modal-fond" id="nt-pdf-fond"><div class="nt-modal nt-modal-pdf" role="dialog" aria-modal="true" aria-label="Convertir en PDF">' +
      '<div class="nt-modal-tete"><h3>Convertir en PDF</h3><button type="button" class="nt-fermer" data-p="fermer" aria-label="Fermer">×</button></div>' +
      '<div class="nt-pdf-corps"><form class="nt-pdf-options" id="nt-pdf-form" onsubmit="return false">' +
      '<div class="nt-pdf-presets" role="group" aria-label="Préréglages">' + Object.keys(PRESETS).map(function (k) {
        return '<button type="button" data-preset="' + k + '"><b>' + esc(PRESETS[k].libelle) + '</b><small>' + esc(PRESETS[k].aide) + '</small></button>';
      }).join('') + '</div>' +
      '<div class="nt-pdf-groupe"><div class="nt-pdf-titre">Contenu</div>' +
      caseHtml('garde', 'Page de garde', 'Logo, titre, auteur et date', o) +
      '<label class="nt-pdf-champ"><span>Sous-titre</span><input type="text" data-o="sous_titre" maxlength="160" placeholder="Ex. Compte rendu de réunion" value=""></label>' +
      caseHtml('sommaire', 'Sommaire', 'Titres et numéros de page', o) +
      caseHtml('numeros', 'Titres numérotés', '1. · 1.1 · 1.1.1', o) +
      caseHtml('entete', 'En-tête et pied de page', 'Organisation, titre, page x / n', o) +
      caseHtml('sous_pages', 'Inclure les sous-pages', sousPages ? 'Chacune en section, à la suite' : 'Cette note n\'a pas de sous-page', o, !sousPages) +
      caseHtml('annexes', 'PDF joints en annexe', pdfJoints ? 'Leurs pages à la fin du document' : 'Aucun PDF joint à cette note', o, !pdfJoints) +
      '</div><div class="nt-pdf-groupe"><div class="nt-pdf-titre">Mise en page</div>' +
      choixHtml('orientation', 'Orientation', [['portrait', 'Portrait'], ['paysage', 'Paysage']], o) +
      choixHtml('taille', 'Texte', [['compact', 'Compact'], ['normal', 'Normal'], ['grand', 'Grand']], o) +
      choixHtml('marges', 'Marges', [['etroites', 'Étroites'], ['normales', 'Normales'], ['larges', 'Larges']], o) +
      '</div></form>' +
      '<div class="nt-pdf-apercu"><div class="nt-pdf-attente" id="nt-pdf-attente">Préparation de l\'aperçu…</div>' +
      '<iframe id="nt-pdf-iframe" title="Aperçu du PDF"></iframe></div></div>' +
      '<div class="nt-modal-actions"><button type="button" class="btn" data-p="fermer">Fermer</button>' +
      '<button type="button" class="btn" data-p="imprimer">Ouvrir pour imprimer</button>' +
      '<a class="btn btn-accent" id="nt-pdf-dl" href="#" download>Télécharger le PDF</a></div></div></div>';

    var fond = document.getElementById('nt-pdf-fond');
    var form = document.getElementById('nt-pdf-form');
    var ifr = document.getElementById('nt-pdf-iframe');
    var attente = document.getElementById('nt-pdf-attente');
    var dl = document.getElementById('nt-pdf-dl');
    var minuterie = null;

    function rafraichir(tout_de_suite) {
      if (!sousPages) o.sous_pages = false;
      if (!pdfJoints) o.annexes = false;
      dl.href = adresse(n, o, false);
      clearTimeout(minuterie);
      minuterie = setTimeout(function () {
        attente.hidden = false;
        ifr.src = adresse(n, o, true) + '#navpanes=0&view=FitH';
      }, tout_de_suite ? 0 : 450);
    }
    function peindre() {
      form.querySelectorAll('input[type=checkbox][data-o]').forEach(function (c) { c.checked = !!o[c.dataset.o]; });
      form.querySelectorAll('.nt-pdf-seg button').forEach(function (b) {
        var sel = o[b.dataset.o] === b.dataset.v;
        b.classList.toggle('sel', sel);
        b.setAttribute('aria-pressed', String(sel));
      });
      form.querySelector('.nt-pdf-champ').classList.toggle('inactif', !o.garde && !o.sous_titre);
    }
    function fermer() {
      clearTimeout(minuterie);
      root.innerHTML = '';
      document.removeEventListener('keydown', clavier, true);
    }
    function clavier(e) { if (e.key === 'Escape') { e.stopPropagation(); fermer(); } }

    ifr.addEventListener('load', function () { attente.hidden = true; });
    form.addEventListener('change', function (e) {
      var c = e.target;
      if (c.type === 'checkbox' && c.dataset.o) { o[c.dataset.o] = c.checked; garder(o); peindre(); rafraichir(); }
    });
    form.addEventListener('input', function (e) {
      if (e.target.dataset.o === 'sous_titre') { o.sous_titre = e.target.value.trim(); rafraichir(); }
    });
    form.addEventListener('click', function (e) {
      var seg = e.target.closest('.nt-pdf-seg button');
      if (seg) { o[seg.dataset.o] = seg.dataset.v; garder(o); peindre(); rafraichir(); return; }
      var pr = e.target.closest('[data-preset]');
      if (pr) { Object.assign(o, PRESETS[pr.dataset.preset].o); garder(o); peindre(); rafraichir(); }
    });
    fond.addEventListener('click', function (e) {
      if (e.target === fond) return fermer();
      var p = e.target.closest('[data-p]');
      if (!p) return;
      if (p.dataset.p === 'fermer') fermer();
      if (p.dataset.p === 'imprimer') window.open(adresse(n, o, true), '_blank', 'noopener');
    });
    dl.addEventListener('click', function () { PAGE.toast('Export en cours…', 'info'); });
    document.addEventListener('keydown', clavier, true);
    peindre();
    rafraichir();
  }

  PAGE.actions.convertirPdf = ouvrir;
  window.MySifaNotesPdf = { ouvrir: ouvrir };
})();
