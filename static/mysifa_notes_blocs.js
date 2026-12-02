/**
 * MySifa — Mes notes : blocs et insertions avancés de l'éditeur
 * (static/mysifa_notes_editeur.js, qui appelle window.MySifaNotesBlocs).
 *
 * - Bloc « fichier » : document joint (PDF, Word, Excel, PowerPoint, CSV,
 *   texte, ZIP…), aperçu en ligne d'un PDF, conversion d'un CSV / XLSX en tableau.
 * - Bloc « sommaire » : liste des titres de la note, à jour pendant la frappe.
 * - Collage d'une grille (Excel, Word, page web, texte à tabulations) → tableau.
 * - Dépôt ou collage de fichiers : images en bloc image, le reste en document.
 * - Tableaux : tri par colonne, ligne de total (miroir de notes_export.totaux_tableau).
 * - Images : alignement et redimensionnement à la poignée.
 * - Clic droit : menu des actions possibles sur ce qui est sous la souris.
 *
 * API : app/routers/notes_fichiers.py. Toucher ce fichier : incrémenter son
 * ?v= dans app/web/notes_page.py ET dans static/mysifa_postit.js (NTED_BLOCS).
 */
(function () {
  'use strict';

  function O() { return window.MySifaNotesEditeur._outils; }
  function esc(s) { return O().esc(s); }
  function escCellule(v) { return esc(v).replace(/&#39;/g, "'").replace(/&quot;/g, '"'); }

  var FICHIER_MAX = 25 * 1024 * 1024;
  var TAB_LIGNES_MAX = 60;
  var TAB_COLONNES_MAX = 12;
  var ACCEPTE = '.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.odt,.ods,.odp,.csv,.txt,.rtf,.zip,.msg,image/png,image/jpeg,image/gif,image/webp';
  var FAMILLES = {
    pdf: 'pdf', doc: 'texte', docx: 'texte', odt: 'texte', rtf: 'texte', txt: 'texte',
    xls: 'tableur', xlsx: 'tableur', ods: 'tableur', csv: 'tableur',
    ppt: 'diapo', pptx: 'diapo', odp: 'diapo', zip: 'archive', msg: 'mail',
  };
  var TABLEURS = { csv: 1, xlsx: 1 };

  /* Aperçus de PDF ouverts : préférence de chacun, comme les blocs repliés. */
  var _apercus = {};

  function signaler(ed, msg, type) { if (ed.opts.signaler) ed.opts.signaler(msg, type); }

  function tailleLisible(n) {
    n = Number(n) || 0;
    if (n >= 1048576) return (n / 1048576).toFixed(1).replace('.', ',') + ' Mo';
    if (n >= 1024) return Math.round(n / 1024) + ' Ko';
    return n + ' o';
  }

  function extension(nom) {
    var m = /\.([a-z0-9]{1,5})$/i.exec(String(nom || ''));
    return m ? m[1].toLowerCase() : '';
  }

  /* ── Rendu ───────────────────────────────────────────────────────────── */

  function sommaireInterne(blocs) {
    var titres = blocs.filter(function (b) { return /^h[123]$/.test(b.type) && String(b.texte || '').trim(); });
    if (!titres.length) {
      return '<div class="nb-sommaire-tete">Sommaire</div>' +
        '<p class="nb-sommaire-vide">Les titres de la note (Titre 1, 2 et 3) s\'afficheront ici.</p>';
    }
    return '<div class="nb-sommaire-tete">Sommaire</div><ol class="nb-sommaire-liste">' + titres.map(function (b) {
      return '<li class="nb-som-' + b.type + '"><a href="#" data-nb="aller:' + esc(b.uid) + '">' + esc(String(b.texte).trim()) + '</a></li>';
    }).join('') + '</ol>';
  }

  function fichierHtml(ed, b) {
    var ext = b.ext || extension(b.nom);
    var fam = FAMILLES[ext] || 'autre';
    var url = '/api/postits/fichiers/' + Number(b.ref || 0);
    var pdf = ext === 'pdf';
    var ouvert = pdf && !!_apercus[b.uid];
    var nom = b.nom || b.texte || 'Document';
    return '<div class="nb-fichier pb-focusable" tabindex="0" aria-label="Document ' + esc(nom) + '">' +
      '<div class="nb-fichier-ligne">' +
      '<span class="nb-fichier-ext nb-fam-' + fam + '" aria-hidden="true">' + esc((ext || '?').toUpperCase()) + '</span>' +
      '<span class="nb-fichier-nom"><b>' + esc(nom) + '</b><small>' + esc(tailleLisible(b.taille)) + '</small></span>' +
      '<span class="nb-fichier-actions">' +
      (pdf ? '<button type="button" data-nb="apercu" aria-expanded="' + ouvert + '">' + (ouvert ? 'Masquer l\'aperçu' : 'Aperçu') + '</button>' : '') +
      (TABLEURS[ext] && !ed.lecture ? '<button type="button" data-nb="en-tableau" title="Insérer le contenu sous forme de tableau">Convertir en tableau</button>' : '') +
      '<a href="' + url + '" download>Télécharger</a></span></div>' +
      (ouvert ? apercuHtml(b, url, nom) : '') + '</div>';
  }

  function apercuHtml(b, url, nom) {
    return '<iframe class="nb-fichier-apercu" src="' + url + '?apercu=1" title="Aperçu de ' + esc(nom) + '" loading="lazy"></iframe>';
  }

  function html(ed, blocs, i) {
    var b = blocs[i];
    if (b.type === 'sommaire') {
      return '<nav class="nb-sommaire pb-focusable" tabindex="0" aria-label="Sommaire">' + sommaireInterne(blocs) + '</nav>';
    }
    return fichierHtml(ed, b);
  }

  /* ── Nombres et ligne de total (miroir de notes_export.py) ──────────── */

  function texteCellule(h) {
    var d = document.createElement('div');
    d.innerHTML = h || '';
    return (d.textContent || '').trim();
  }

  function nombre(t) {
    t = String(t || '').trim();
    var euro = /€$/.test(t);
    t = t.replace(/€$/, '').trim().replace(/[\s  ]/g, '');
    if (!/^[-+]?\d+(?:[.,]\d+)?$/.test(t)) return null;
    var m = /[.,](\d+)$/.exec(t);
    return { v: parseFloat(t.replace(',', '.')), deci: m ? m[1].length : 0, euro: euro };
  }

  /* Groupes de milliers séparés par une espace fine, virgule décimale :
     identique au serveur, quel que soit le navigateur. */
  function formatNombre(v, deci, euro) {
    var p = Math.abs(v).toFixed(Math.min(deci, 3)).split('.');
    var ent = p[0].replace(/\B(?=(\d{3})+(?!\d))/g, '\u202f');
    return (v < 0 ? '-' : '') + ent + (p[1] ? ',' + p[1] : '') + (euro ? ' €' : '');
  }

  function totaux(b) {
    var L = b.lignes || [];
    if (!L.length) return [];
    var nb = L.reduce(function (m, l) { return Math.max(m, l.length); }, 0);
    var corps = b.entete ? L.slice(1) : L;
    var out = [];
    for (var c = 0; c < nb; c++) {
      var remplis = corps.map(function (l) { return texteCellule(l[c]); }).filter(Boolean);
      var lus = remplis.map(nombre);
      if (remplis.length && lus.every(Boolean)) {
        out.push(formatNombre(lus.reduce(function (s, x) { return s + x.v; }, 0),
          Math.max.apply(null, lus.map(function (x) { return x.deci; })), lus.some(function (x) { return x.euro; })));
      } else out.push('');
    }
    if (out.length && !out[0]) out[0] = 'Total';
    return out;
  }

  function ligneTotal(b) {
    return '<tr class="pb-total">' + totaux(b).map(function (v, c) {
      return '<td><div class="pb-total-cel' + (c ? ' nb-droite' : '') + '">' + esc(v) + '</div></td>';
    }).join('') + '</tr>';
  }

  /* ── Insertion de blocs ─────────────────────────────────────────────── */

  /* Place `b` à la position `at` : remplace un paragraphe vide, sinon s'insère
     dessous. Renvoie l'index du bloc. */
  function placer(ed, b, at) {
    var blocs = ed.blocs();
    var pos = at == null || at < 0 ? blocs.length - 1 : Math.min(at, blocs.length - 1);
    var cible = blocs[pos];
    if (cible && cible.type === 'p' && !cible.texte && !cible.html) blocs[pos] = b;
    else { pos += 1; blocs.splice(pos, 0, b); }
    if (pos === blocs.length - 1) blocs.push({ uid: O().uid(), type: 'p', texte: '' });
    return pos;
  }

  function insererFichiers(ed, fichiers, at) {
    var liste = Array.prototype.slice.call(fichiers || []);
    var images = liste.filter(function (f) { return /^image\/(png|jpeg|gif|webp|heic|heif)$/.test(f.type); });
    var docs = liste.filter(function (f) { return images.indexOf(f) < 0; });
    if (images.length) ed.insererImages(images, at);
    if (!docs.length || !ed.opts.noteId) return;
    var pos = at;
    docs.reduce(function (prom, f) {
      return prom.then(function () {
        if (f.size > FICHIER_MAX) { signaler(ed, '« ' + f.name + ' » trop lourd — 25 Mo au plus.'); return; }
        var fd = new FormData();
        fd.append('fichier', f, f.name || 'document');
        signaler(ed, 'Envoi de « ' + (f.name || 'document') + ' »…', 'info');
        return fetch('/api/postits/' + ed.opts.noteId + '/fichiers', { method: 'POST', credentials: 'include', body: fd })
          .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.detail || 'Document refusé.'); return j; }); })
          .then(function (d) {
            pos = placer(ed, { uid: O().uid(), type: 'fichier', texte: d.nom, nom: d.nom, ext: d.ext, taille: d.taille, ref: d.id }, pos);
            ed.redessiner();
            ed.modifie(true);
          })
          .catch(function (e) { signaler(ed, (f.name ? '« ' + f.name + ' » : ' : '') + (e.message || 'Document refusé.')); });
      });
    }, Promise.resolve());
  }

  function choisir(accept, multiple, suite) {
    var inp = document.createElement('input');
    inp.type = 'file';
    inp.accept = accept;
    inp.multiple = multiple;
    inp.onchange = function () { if (inp.files && inp.files.length) suite(inp.files); };
    inp.click();
  }

  function choisirFichiers(ed, at) {
    choisir(ACCEPTE, true, function (f) { insererFichiers(ed, f, at); });
  }

  function insererGrille(ed, lignes, at, tronque) {
    var nb = Math.min(TAB_COLONNES_MAX, lignes.reduce(function (m, l) { return Math.max(m, l.length); }, 1));
    var L = lignes.slice(0, TAB_LIGNES_MAX).map(function (l) {
      var x = l.slice(0, nb).map(escCellule);
      while (x.length < nb) x.push('');
      return x;
    });
    var b = { uid: O().uid(), type: 'tableau', entete: true, lignes: L };
    O().caleStyles(b);
    b.texte = O().texteTableau(L);
    var pos = placer(ed, b, at);
    ed.redessiner();
    ed.focusCellule(pos, 0, 0, -1);
    ed.modifie(true);
    if (tronque || lignes.length > TAB_LIGNES_MAX) {
      signaler(ed, 'Tableau limité à ' + TAB_LIGNES_MAX + ' lignes et ' + TAB_COLONNES_MAX + ' colonnes — la suite n\'a pas été reprise.', 'info');
    }
  }

  function importerTableau(ed, at) {
    choisir('.csv,.xlsx', false, function (fs) {
      var fd = new FormData();
      fd.append('fichier', fs[0], fs[0].name);
      signaler(ed, 'Lecture du fichier…', 'info');
      fetch('/api/postits/' + ed.opts.noteId + '/tableau-import', { method: 'POST', credentials: 'include', body: fd })
        .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.detail || 'Import impossible.'); return j; }); })
        .then(function (d) { insererGrille(ed, d.lignes || [], at, d.tronque); })
        .catch(function (e) { signaler(ed, e.message || 'Import impossible.'); });
    });
  }

  function insererSommaire(ed, at) {
    var blocs = ed.blocs();
    if (blocs.some(function (b) { return b.type === 'sommaire'; })) {
      signaler(ed, 'Cette note a déjà un sommaire.', 'info');
      return;
    }
    var b = { uid: O().uid(), type: 'sommaire', texte: '' };
    if (at == null) { blocs.unshift(b); at = 0; } else at = placer(ed, b, at);
    ed.redessiner();
    ed.modifie(true);
  }

  /* Grille collée → tableau. Une page web dont le tableau n'est qu'une partie
     du contenu se colle normalement (texte). */
  function grilleDepuisHtml(h) {
    if (!h || h.indexOf('<table') < 0) return null;
    var doc = new DOMParser().parseFromString(h, 'text/html');
    var table = Array.prototype.filter.call(doc.querySelectorAll('table'), function (t) { return t.rows.length >= 2; })[0];
    if (!table) return null;
    var tout = (doc.body.textContent || '').replace(/\s+/g, '').length;
    var dedans = (table.textContent || '').replace(/\s+/g, '').length;
    if (tout - dedans > 40 && dedans < tout * 0.75) return null;
    var lignes = Array.prototype.map.call(table.rows, function (tr) {
      var l = [];
      Array.prototype.forEach.call(tr.cells, function (td) {
        l.push((td.textContent || '').replace(/\s+/g, ' ').trim());
        for (var k = 1; k < Math.min(td.colSpan || 1, TAB_COLONNES_MAX); k++) l.push('');
      });
      return l;
    }).filter(function (l) { return l.some(Boolean); });
    return lignes.length >= 2 ? lignes : null;
  }

  function grilleDepuisTexte(t) {
    var lignes = String(t || '').replace(/\r\n?/g, '\n').replace(/\n+$/, '').split('\n');
    if (lignes.length < 2 || !lignes.every(function (l) { return !l.trim() || l.indexOf('\t') >= 0; })) return null;
    return lignes.filter(function (l) { return l.trim(); }).map(function (l) { return l.split('\t').map(function (x) { return x.trim(); }); });
  }

  function collerTableau(ed, c, h, txt) {
    var lignes = grilleDepuisHtml(h) || grilleDepuisTexte(txt);
    if (!lignes) return false;
    insererGrille(ed, lignes, c.i);
    return true;
  }

  /* ── Actions sur les blocs ──────────────────────────────────────────── */

  function trier(ed, c, sens) {
    var act = ed._celluleActive;
    if (!act || act.uid !== c.b.uid) { signaler(ed, 'Cliquez d\'abord dans une cellule de la colonne à trier.', 'info'); return; }
    var b = c.b;
    O().caleStyles(b);
    var S = b.styles || b.lignes.map(function (l) { return l.map(function () { return ''; }); });
    var paires = b.lignes.map(function (l, r) { return { l: l, s: S[r] }; });
    var tete = b.entete ? paires.splice(0, 1) : [];
    var col = act.c;
    paires.sort(function (x, y) {
      var a = texteCellule(x.l[col]), z = texteCellule(y.l[col]);
      if (!a || !z) return !a && !z ? 0 : (a ? -1 : 1);   /* cases vides en dernier */
      var na = nombre(a), nz = nombre(z);
      var d = na && nz ? na.v - nz.v : a.localeCompare(z, 'fr', { numeric: true, sensitivity: 'base' });
      return sens === 'desc' ? -d : d;
    });
    paires = tete.concat(paires);
    b.lignes = paires.map(function (p) { return p.l; });
    b.styles = paires.map(function (p) { return p.s; });
    O().caleStyles(b);
    b.texte = O().texteTableau(b.lignes);
    ed.redessiner();
    ed.focusCellule(c.i, b.entete ? 1 : 0, col, -1);
    ed.memoriser(true);
    ed.modifie();
  }

  function basculerApercu(ed, c, bouton) {
    var carte = bouton.closest('.nb-fichier');
    var u = c.b.uid;
    _apercus[u] = !_apercus[u];
    var ifr = carte.querySelector('.nb-fichier-apercu');
    if (_apercus[u] && !ifr) carte.insertAdjacentHTML('beforeend', apercuHtml(c.b, '/api/postits/fichiers/' + Number(c.b.ref || 0), c.b.nom || ''));
    if (!_apercus[u] && ifr) ifr.remove();
    bouton.textContent = _apercus[u] ? 'Masquer l\'aperçu' : 'Aperçu';
    bouton.setAttribute('aria-expanded', String(!!_apercus[u]));
  }

  function enTableau(ed, c) {
    signaler(ed, 'Lecture du fichier…', 'info');
    fetch('/api/postits/fichiers/' + Number(c.b.ref || 0) + '/tableau', { credentials: 'include' })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.detail || 'Conversion impossible.'); return j; }); })
      .then(function (d) { insererGrille(ed, d.lignes || [], ed.indexUid(c.b.uid), d.tronque); })
      .catch(function (e) { signaler(ed, e.message || 'Conversion impossible.'); });
  }

  function aller(ed, u) {
    var row = ed.corps.querySelector('.pb[data-uid="' + String(u).replace(/[^A-Za-z0-9_-]/g, '') + '"]');
    if (!row) return;
    row.scrollIntoView({ behavior: 'smooth', block: 'start' });
    row.classList.add('nb-repere');
    setTimeout(function () { row.classList.remove('nb-repere'); }, 1400);
  }

  function clic(ed, e) {
    var x = e.target.closest && e.target.closest('[data-nb]');
    if (!x || !ed.corps.contains(x)) return;
    var c = ed.ctx(x);
    if (!c) return;
    var cmd = x.dataset.nb;
    e.preventDefault();
    if (cmd.indexOf('aller:') === 0) return aller(ed, cmd.slice(6));
    if (cmd === 'apercu') return basculerApercu(ed, c, x);
    if (ed.lecture) return;
    if (cmd === 'en-tableau') return enTableau(ed, c);
    if (cmd.indexOf('img-al:') === 0) {
      var v = cmd.slice(7);
      if (v === 'gauche') delete c.b.aligne; else c.b.aligne = v;
      ed.redessiner();
      ed.modifie();
      return;
    }
    if (cmd === 'total') {
      if (c.b.total) delete c.b.total; else c.b.total = true;
      ed.redessiner();
      ed.modifie();
      return;
    }
    if (cmd === 'tri:asc' || cmd === 'tri:desc') trier(ed, c, cmd.slice(4));
  }

  /* Redimensionner une image à la poignée (coin bas droit). */
  function redimensionner(ed, e) {
    var poignee = e.target.closest && e.target.closest('[data-redim]');
    if (!poignee || ed.lecture) return;
    var c = ed.ctx(poignee);
    var fig = poignee.closest('.pb-figure');
    var cadre = poignee.parentNode;
    if (!c || !fig) return;
    e.preventDefault();
    var W = fig.getBoundingClientRect().width || 1;
    var x0 = e.clientX;
    var w0 = cadre.getBoundingClientRect().width;
    var k = c.b.aligne === 'centre' ? 2 : c.b.aligne === 'droite' ? -1 : 1;
    var w = w0 / W * 100;
    fig.classList.add('nb-redim');
    try { poignee.setPointerCapture(e.pointerId); } catch (err) {}
    function bouger(ev) {
      w = Math.max(20, Math.min(100, (w0 + (ev.clientX - x0) * k) / W * 100));
      cadre.style.width = w + '%';
    }
    function fin() {
      poignee.removeEventListener('pointermove', bouger);
      poignee.removeEventListener('pointerup', fin);
      poignee.removeEventListener('pointercancel', fin);
      fig.classList.remove('nb-redim');
      c.b.largeur = Math.max(20, Math.min(100, Math.round(w / 5) * 5));
      ed.redessiner();
      ed.modifie();
    }
    poignee.addEventListener('pointermove', bouger);
    poignee.addEventListener('pointerup', fin);
    poignee.addEventListener('pointercancel', fin);
  }

  function brancher(ed) {
    var corps = ed.corps;
    var minuterie = null;
    corps.addEventListener('mousedown', function (e) {
      if (e.target.closest && e.target.closest('.pb-tableau-outils [data-nb], .pb-taille [data-nb]')) e.preventDefault();
    });
    corps.addEventListener('click', function (e) { clic(ed, e); });
    corps.addEventListener('pointerdown', function (e) { redimensionner(ed, e); });
    corps.addEventListener('contextmenu', function (e) { surMenuContextuel(ed, e); });
    _editeursMenu.push(ed);
    /* Pendant la frappe : sommaire et totaux suivent sans redessiner la note. */
    corps.addEventListener('input', function (e) {
      var t = e.target;
      clearTimeout(minuterie);
      minuterie = setTimeout(function () {
        var som = corps.querySelectorAll('.nb-sommaire');
        if (som.length) {
          var h = sommaireInterne(ed.blocs());
          som.forEach(function (n) { if (n.innerHTML !== h) n.innerHTML = h; });
        }
        if (t.classList && t.classList.contains('pb-cellule')) {
          var c = ed.ctx(t);
          var tr = c && c.b.total && c.row.querySelector('tr.pb-total');
          if (tr) tr.outerHTML = ligneTotal(c.b);
        }
      }, 250);
    });
  }

  /* ── Menu du clic droit ──────────────────────────────────────────────
     Les actions proposées dépendent de ce qui est sous la souris : texte
     sélectionné, bloc, plusieurs blocs choisis, cellule de tableau, image,
     document, ou rien (zone vide de la note). Maj + clic droit garde le menu
     du navigateur (correcteur d'orthographe). Le menu ne prend jamais le
     focus à la note : la sélection reste en place pendant qu'on choisit. */

  var MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || '');
  function touche(k) { return MAC ? k.replace('Mod+', '⌘').replace('Maj+', '⇧') : k.replace('Mod+', 'Ctrl+'); }
  var _menu = null;
  var _editeursMenu = [];

  function E() { return window.MySifaNotesEditeur; }

  function fermerMenu() {
    if (!_menu) return;
    _menu.el.remove();
    _menu = null;
    document.body.classList.remove('nb-menu-ouvert');
  }

  /* Point d'insertion : un paragraphe vide sous le bloc i (ou en fin de
     note), puis la commande s'y applique comme depuis le panneau. */
  function insererApres(ed, i, cle) {
    var at = ligneApres(ed, i);
    ed.commande(cle);
    return at;
  }
  function ligneApres(ed, i) {
    var blocs = ed.blocs();
    var at = i == null ? blocs.length - 1 : i;
    var der = blocs[at];
    if (!(der && der.type === 'p' && !der.texte && !der.html)) {
      blocs.splice(at + 1, 0, { uid: O().uid(), type: 'p', texte: '' });
      at += 1;
    }
    ed.restructure(at, 0);
    ed.focus(at, 0);
    return at;
  }

  function deplacer(ed, i, d) {
    var blocs = ed.blocs();
    var j = i + d;
    if (j < 0 || j >= blocs.length) return;
    var b = blocs.splice(i, 1)[0];
    blocs.splice(j, 0, b);
    ed.restructure(j, -1);
  }

  function dupliquer(ed, i) {
    var blocs = ed.blocs();
    var cp = O().copie(blocs[i]);
    cp.uid = O().uid();
    blocs.splice(i + 1, 0, cp);
    ed.restructure(i + 1, -1);
  }

  function supprimerBloc(ed, i) {
    var blocs = ed.blocs();
    blocs.splice(i, 1);
    if (!blocs.length) blocs.push({ uid: O().uid(), type: 'p', texte: '' });
    ed.restructure(Math.max(0, i - 1), -1);
  }

  function choisirBloc(ed, i) { var u = ed.blocs()[i].uid; ed.choisir(u, u); }

  function toutChoisir(ed) {
    var blocs = ed.blocs();
    if (blocs.length) ed.choisir(blocs[0].uid, blocs[blocs.length - 1].uid);
  }

  /* Coller depuis le menu : le navigateur ne colle pas par commande, on lit
     le presse-papiers (avec autorisation) et on rejoue un collage, qui passe
     par les mêmes règles que Cmd/Ctrl + V (grille → tableau, fichiers…). */
  function coller(ed, el) {
    if (!el) {
      el = ed.elTexte(ligneApres(ed, ed.blocs().length - 1));
    }
    var cb = navigator.clipboard;
    var refus = function () { signaler(ed, 'Collage refusé par le navigateur — utilisez ' + touche('Mod+V') + '.', 'info'); };
    if (!cb || (!cb.read && !cb.readText)) return refus();
    var dt = new DataTransfer();
    var lire = cb.read ? cb.read().then(function (items) {
      return Promise.all(items.map(function (it) {
        return Promise.all(it.types.map(function (t) {
          return it.getType(t).then(function (blob) {
            if (t === 'text/plain' || t === 'text/html') return blob.text().then(function (x) { dt.setData(t, x); });
            if (/^image\//.test(t)) dt.items.add(new File([blob], 'image.' + t.split('/')[1], { type: t }));
          });
        }));
      }));
    }) : cb.readText().then(function (x) { dt.setData('text/plain', x); });
    lire.then(function () {
      if (!el.isConnected) return;
      el.focus();
      el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
    }).catch(refus);
  }

  function commande(ed, cle) { return function () { ed.commande(cle); }; }

  function sousTransformer(ed) {
    var T = E().types;
    return Object.keys(O().TYPES_TEXTE).map(function (k) {
      return { libelle: T[k].libelle, icone: T[k].icone, action: commande(ed, k) };
    });
  }
  function sousAligner(ed) {
    return [['gauche', 'À gauche'], ['centre', 'Centré'], ['droite', 'À droite'], ['justifie', 'Justifié']].map(function (x) {
      return { libelle: x[1], iconeHtml: O().ICONES_ALIGNE[x[0]], action: commande(ed, 'aligne:' + x[0]) };
    });
  }
  function sousInserer(ed, i) {
    var exclus = { dupliquer: 1, supprimer: 1, lien: 1, mysifa: 1 };
    return O().commandes(ed).filter(function (c) { return !exclus[c.cle]; }).map(function (c) {
      return { libelle: c.libelle, icone: c.icone, action: function () { insererApres(ed, i, c.cle); } };
    });
  }
  function formats(ed, actif) {
    return [
      { libelle: 'Gras', raccourci: touche('Mod+B'), action: commande(ed, 'gras'), desactive: !actif },
      { libelle: 'Italique', raccourci: touche('Mod+I'), action: commande(ed, 'italique'), desactive: !actif },
      { libelle: 'Souligné', raccourci: touche('Mod+U'), action: commande(ed, 'souligne'), desactive: !actif },
      { libelle: 'Barré', action: commande(ed, 'barre'), desactive: !actif },
      { libelle: 'Couleur', html: E().sousMenu('couleur:texte') },
      { libelle: 'Surlignage', html: E().sousMenu('couleur:fond') },
      { libelle: 'Effacer la mise en forme', action: commande(ed, 'effacer_format') },
    ];
  }
  function presse(ed, el, aSel) {
    return [
      { libelle: 'Couper', raccourci: touche('Mod+X'), action: function () { document.execCommand('cut'); }, desactive: !aSel || ed.lecture },
      { libelle: 'Copier', raccourci: touche('Mod+C'), action: function () { document.execCommand('copy'); }, desactive: !aSel },
      { libelle: 'Coller', raccourci: touche('Mod+V'), action: function () { coller(ed, el); }, desactive: ed.lecture },
    ];
  }
  function opsBloc(ed, i, nom) {
    var n = ed.blocs().length;
    return [
      { libelle: 'Dupliquer', raccourci: '', action: function () { dupliquer(ed, i); } },
      { libelle: 'Monter', action: function () { deplacer(ed, i, -1); }, desactive: i === 0 },
      { libelle: 'Descendre', action: function () { deplacer(ed, i, 1); }, desactive: i >= n - 1 },
      { libelle: 'Couper ' + nom, action: function () { choisirBloc(ed, i); O().copierBlocs(ed, true); } },
      { libelle: 'Copier ' + nom, action: function () { choisirBloc(ed, i); O().copierBlocs(ed, false); } },
      { libelle: 'Sélectionner ' + nom, action: function () { choisirBloc(ed, i); } },
      { sep: true },
      { libelle: 'Supprimer ' + nom, danger: true, action: function () { supprimerBloc(ed, i); } },
    ];
  }
  function pageNote() {
    var P = window.MySifaNotesPage;
    if (!P || !P.actions || !P.actions.convertirPdf) return [];
    return [{ sep: true }, { libelle: 'Convertir en PDF…', action: function () { P.actions.convertirPdf(); } }];
  }
  function commenter(ed) {
    return ed.opts.surCommenter ? [{ libelle: 'Commenter', action: commande(ed, 'commenter') }] : [];
  }

  function telecharger(url, nom) {
    var a = document.createElement('a');
    a.href = url;
    a.download = nom || '';
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  /* Ce qui est sous la souris → { titre, items }. */
  function actionsPour(ed, e) {
    var t = e.target;
    var row = t.closest && t.closest('.pb');
    var c = row ? ed.ctx(row) : null;
    var L = ed.lecture;
    var sel = window.getSelection();
    var aSel = !!(sel && !sel.isCollapsed && sel.rangeCount && ed.corps.contains(sel.anchorNode));

    if (ed._sel && (!row || row.classList.contains('pb-choisi'))) {
      var idx = ed.choisis();
      var nb = idx.length;
      if (L) return { titre: nb + ' blocs', items: [{ libelle: 'Copier', raccourci: touche('Mod+C'), action: function () { O().copierBlocs(ed, false); } }] };
      return { titre: nb + ' bloc' + (nb > 1 ? 's' : '') + ' sélectionné' + (nb > 1 ? 's' : ''), items: [
        { libelle: 'Couper', raccourci: touche('Mod+X'), action: function () { O().copierBlocs(ed, true); } },
        { libelle: 'Copier', raccourci: touche('Mod+C'), action: function () { O().copierBlocs(ed, false); } },
        { libelle: 'Dupliquer', action: function () {
          var blocs = ed.blocs();
          var copies = idx.map(function (i) { var x = O().copie(blocs[i]); x.uid = O().uid(); return x; });
          var der = idx[idx.length - 1];
          Array.prototype.splice.apply(blocs, [der + 1, 0].concat(copies));
          ed.deschoisir();
          ed.restructure(der + copies.length, -1);
        } },
        { sep: true },
        { libelle: 'Transformer en', sous: sousTransformer(ed) },
        { libelle: 'Aligner', sous: sousAligner(ed) },
        { libelle: 'Mise en forme', sous: formats(ed, true) },
        { libelle: 'Augmenter le retrait', raccourci: 'Tab', action: commande(ed, 'decaler') },
        { libelle: 'Diminuer le retrait', raccourci: touche('Maj+Tab'), action: commande(ed, 'recaler') },
        { sep: true },
        { libelle: 'Supprimer', raccourci: '⌫', danger: true, action: function () { O().supprimerBlocs(ed, idx); } },
      ] };
    }

    var cell = t.closest && t.closest('.pb-cellule');
    if (cell && c) {
      var r = Number(cell.dataset.r), col = Number(cell.dataset.c);
      var tab = function (action) { return function () { O().changerTableau(ed, c, action, r, col); }; };
      ed._celluleActive = { uid: c.b.uid, r: r, c: col };
      if (L) return { titre: 'Tableau', items: presse(ed, cell, aSel).slice(1, 2) };
      return { titre: 'Tableau', items: presse(ed, cell, aSel).concat([
        { sep: true },
        { libelle: 'Insérer une ligne au-dessus', action: tab('ligne-avant') },
        { libelle: 'Insérer une ligne en dessous', action: tab('ligne') },
        { libelle: 'Insérer une colonne à gauche', action: tab('colonne-avant') },
        { libelle: 'Insérer une colonne à droite', action: tab('colonne') },
        { libelle: 'Supprimer la ligne', action: tab('moins-ligne'), desactive: c.b.lignes.length <= 1 },
        { libelle: 'Supprimer la colonne', action: tab('moins-colonne'), desactive: (c.b.lignes[0] || []).length <= 1 },
        { sep: true },
        { libelle: 'Trier A → Z sur cette colonne', action: function () { trier(ed, c, 'asc'); } },
        { libelle: 'Trier Z → A sur cette colonne', action: function () { trier(ed, c, 'desc'); } },
        { libelle: 'Ligne d\'en-tête', coche: !!c.b.entete, action: tab('entete') },
        { libelle: 'Ligne de total', coche: !!c.b.total, action: function () {
          if (c.b.total) delete c.b.total; else c.b.total = true;
          ed.redessiner(); ed.modifie();
        } },
        { libelle: 'Fond de la cellule', sous: ['jaune', 'vert', 'bleu', 'rose', 'orange', 'gris', 'aucun'].map(function (v) {
          return { libelle: v === 'aucun' ? 'Aucun' : v.charAt(0).toUpperCase() + v.slice(1), pastille: v, action: commande(ed, 'cellule_fond:' + v) };
        }) },
        { libelle: 'Aligner', sous: sousAligner(ed) },
        { libelle: 'Mise en forme', sous: formats(ed, aSel) },
        { sep: true },
      ]).concat(opsBloc(ed, c.i, 'le tableau')) };
    }

    var txt = t.closest && t.closest('.pb-txt');
    if (txt && c) {
      if (L) return { titre: null, items: presse(ed, txt, aSel).slice(1, 2).concat(pageNote()) };
      if (aSel) {
        return { titre: 'Sélection', items: presse(ed, txt, true).concat([{ sep: true }], formats(ed, true), [
          { libelle: 'Lien', raccourci: touche('Mod+K'), action: commande(ed, 'lien_texte') },
          { libelle: 'Code', raccourci: touche('Mod+E'), action: commande(ed, 'code_ligne') },
        ], commenter(ed), [{ sep: true }, { libelle: 'Transformer le paragraphe en', sous: sousTransformer(ed) }]) };
      }
      return { titre: E().types[c.b.type] ? E().types[c.b.type].libelle : 'Bloc', items: presse(ed, txt, false).concat([
        { sep: true },
        { libelle: 'Transformer en', sous: sousTransformer(ed) },
        { libelle: 'Aligner', sous: sousAligner(ed) },
        { libelle: 'Insérer dessous', sous: sousInserer(ed, c.i) },
      ], commenter(ed), [{ sep: true }], opsBloc(ed, c.i, 'le bloc')) };
    }

    if (c) {
      var b = c.b;
      var items = [];
      var titre = E().types[b.type] ? E().types[b.type].libelle : 'Bloc';
      if (b.type === 'image') {
        var url = '/api/postits/images/' + Number(b.ref || 0);
        items = [
          { libelle: 'Ouvrir l\'image', action: function () { window.open(url, '_blank', 'noopener'); } },
          { libelle: 'Télécharger l\'image', action: function () { telecharger(url, b.legende || 'image'); } },
        ];
        if (!L) {
          items = items.concat([
            { libelle: 'Largeur', sous: [25, 50, 75, 100].map(function (x) {
              return { libelle: x + ' %', coche: (b.largeur || 100) === x, action: function () { b.largeur = x; ed.redessiner(); ed.modifie(); } };
            }) },
            { libelle: 'Alignement', sous: [['gauche', 'À gauche'], ['centre', 'Centrée'], ['droite', 'À droite']].map(function (x) {
              return { libelle: x[1], iconeHtml: O().ICONES_ALIGNE[x[0]], coche: (b.aligne || 'gauche') === x[0], action: function () {
                if (x[0] === 'gauche') delete b.aligne; else b.aligne = x[0];
                ed.redessiner(); ed.modifie();
              } };
            }) },
            { libelle: 'Modifier la légende', action: function () {
              var lg = ed.corps.querySelector('.pb[data-uid="' + b.uid + '"] .pb-legende');
              if (lg) { lg.focus(); placerFin(lg); }
            } },
          ]);
        }
      } else if (b.type === 'fichier') {
        var urlF = '/api/postits/fichiers/' + Number(b.ref || 0);
        items = [{ libelle: 'Télécharger', action: function () { telecharger(urlF, b.nom); } }];
        if (b.ext === 'pdf') {
          items.push({ libelle: _apercus[b.uid] ? 'Masquer l\'aperçu' : 'Afficher l\'aperçu', action: function () {
            var bt = row.querySelector('[data-nb="apercu"]');
            if (bt) basculerApercu(ed, c, bt);
          } });
          items.push({ libelle: 'Ouvrir dans un onglet', action: function () { window.open(urlF + '?apercu=1', '_blank', 'noopener'); } });
        }
        if (TABLEURS[b.ext] && !L) items.push({ libelle: 'Convertir en tableau', action: function () { enTableau(ed, c); } });
        titre = b.nom || 'Document';
      } else if (b.type === 'page') {
        var lien = row.querySelector('a[href]');
        items = lien ? [{ libelle: 'Ouvrir la sous-page', action: function () { location.href = lien.getAttribute('href'); } }] : [];
      }
      if (!L) {
        if (items.length) items.push({ sep: true });
        items = items.concat([{ libelle: 'Insérer dessous', sous: sousInserer(ed, c.i) }, { sep: true }],
          opsBloc(ed, c.i, b.type === 'image' ? 'l\'image' : b.type === 'fichier' ? 'le document' : 'le bloc'));
      }
      return { titre: titre, items: items.concat(L ? pageNote() : []) };
    }

    /* Rien sous la souris : la note entière. */
    if (L) return { titre: null, items: pageNote() };
    var blocs = ed.blocs();
    return { titre: null, items: [
      { libelle: 'Insérer', sous: sousInserer(ed, blocs.length - 1) },
      { libelle: 'Coller à la fin', raccourci: touche('Mod+V'), action: function () { coller(ed, null); } },
      { libelle: 'Tout sélectionner', raccourci: touche('Mod+A') + ' ' + touche('Mod+A'), action: function () { toutChoisir(ed); } },
      { sep: true },
      { libelle: 'Annuler', raccourci: touche('Mod+Z'), action: function () { ed.annuler(false); } },
      { libelle: 'Rétablir', raccourci: touche('Maj+Mod+Z'), action: function () { ed.annuler(true); } },
    ].concat(pageNote()) };
  }

  function placerFin(el) {
    var r = document.createRange();
    r.selectNodeContents(el);
    r.collapse(false);
    var s = window.getSelection();
    s.removeAllRanges();
    s.addRange(r);
  }

  function itemsHtml(items, chemin) {
    var h = '';
    items.forEach(function (it, k) {
      if (it.sep) { h += '<div class="nb-m-sep" role="separator"></div>'; return; }
      var id = chemin + k;
      var ic = it.iconeHtml || (it.pastille ? '<span class="nted-pastille nt-f-' + esc(it.pastille) + '"></span>' : esc(it.icone || ''));
      var corps = '<span class="nb-m-ic" aria-hidden="true">' + (it.coche ? '✓' : ic) + '</span><span class="nb-m-lib">' + esc(it.libelle) + '</span>';
      if (it.sous || it.html) {
        h += '<div class="nb-m-groupe"><button type="button" role="menuitem" aria-haspopup="menu" aria-expanded="false" data-m="' + id + '">' + corps +
          '<span class="nb-m-fl" aria-hidden="true">▸</span></button><div class="nb-sous' + (it.html ? ' nb-sous-html' : '') + '" role="menu">' +
          (it.html || itemsHtml(it.sous, id + '.')) + '</div></div>';
        return;
      }
      h += '<button type="button" role="menuitem" data-m="' + id + '"' + (it.desactive ? ' disabled aria-disabled="true"' : '') +
        (it.danger ? ' class="nb-m-danger"' : '') + '>' + corps +
        (it.raccourci ? '<kbd class="nb-m-kbd">' + esc(it.raccourci) + '</kbd>' : '') + '</button>';
    });
    return h;
  }

  function trouver(items, chemin) {
    var parts = String(chemin).split('.');
    var it = null;
    var liste = items;
    parts.forEach(function (p) { it = liste[Number(p)]; liste = it && it.sous ? it.sous : []; });
    return it;
  }

  function placerSous(groupe) {
    var s = groupe.querySelector(':scope > .nb-sous');
    if (!s) return;
    s.classList.remove('nb-gauche', 'nb-haut');
    var r = s.getBoundingClientRect();
    if (r.right > window.innerWidth - 8) s.classList.add('nb-gauche');
    if (r.bottom > window.innerHeight - 8) s.classList.add('nb-haut');
  }

  function ouvrirMenu(ed, e, forcerRien) {
    var a = actionsPour(ed, forcerRien ? { target: ed.corps } : e);
    var items = a.items.filter(function (x, k, l) { return !(x.sep && (k === 0 || k === l.length - 1 || l[k - 1].sep)); });
    if (!items.length) return false;
    fermerMenu();
    var m = document.createElement('div');
    m.className = 'nb-menu';
    m.setAttribute('role', 'menu');
    m.setAttribute('aria-label', a.titre || 'Actions');
    m.innerHTML = (a.titre ? '<div class="nb-m-titre">' + esc(a.titre) + '</div>' : '') + itemsHtml(items, '') +
      '<div class="nb-m-aide">Maj + clic droit : menu du navigateur</div>';
    /* Couleur libre (sélecteur natif) : réservée à la barre de format. */
    m.querySelectorAll('.nted-plus').forEach(function (x) {
      var parent = x.parentNode;
      x.remove();
      if (parent && !parent.querySelector('button')) {
        var titre = parent.previousElementSibling;
        if (titre && titre.classList.contains('nted-sous-titre')) titre.remove();
        parent.remove();
      }
    });
    document.body.appendChild(m);
    var r = m.getBoundingClientRect();
    m.style.left = Math.max(6, Math.min(e.clientX, window.innerWidth - r.width - 6)) + 'px';
    m.style.top = Math.max(6, Math.min(e.clientY, window.innerHeight - r.height - 6)) + 'px';
    _menu = { el: m, ed: ed };
    document.body.classList.add('nb-menu-ouvert');

    /* Le menu ne prend pas le focus : la sélection du texte reste intacte. */
    m.addEventListener('mousedown', function (ev) { ev.preventDefault(); });
    m.addEventListener('mouseover', function (ev) {
      var g = ev.target.closest('.nb-m-groupe');
      if (g) placerSous(g);
    });
    m.addEventListener('click', function (ev) {
      var cmd = ev.target.closest('.nb-sous-html [data-cmd]');
      if (cmd) { fermerMenu(); ed.commande(cmd.dataset.cmd); return; }
      var onglet = ev.target.closest('[data-pal-onglet]');
      if (onglet) return;
      var bt = ev.target.closest('button[data-m]');
      if (!bt || bt.disabled) return;
      var it = trouver(items, bt.dataset.m);
      if (!it) return;
      if (it.sous || it.html) {
        var g = bt.parentNode;
        g.classList.toggle('ouvert');
        placerSous(g);
        return;
      }
      fermerMenu();
      if (it.action) it.action();
    });
    return true;
  }

  /* Clavier : flèches, Entrée, Échap ; → ouvre un sous-menu, ← le referme. */
  function clavierMenu(e) {
    if (!_menu) return;
    var m = _menu.el;
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); fermerMenu(); return; }
    var ouverts = m.querySelectorAll('.nb-m-groupe.ouvert > .nb-sous');
    var niveau = ouverts.length ? ouverts[ouverts.length - 1] : m;
    var bts = Array.prototype.filter.call(niveau.querySelectorAll(':scope > button:not([disabled]), :scope > .nb-m-groupe > button'), function (b) { return b.offsetParent; });
    if (!bts.length) return;
    var k = bts.indexOf(m.querySelector('button.nb-m-actif'));
    var bouger = function (n) {
      m.querySelectorAll('.nb-m-actif').forEach(function (x) { x.classList.remove('nb-m-actif'); });
      bts[(n + bts.length) % bts.length].classList.add('nb-m-actif');
    };
    if (e.key === 'ArrowDown') { e.preventDefault(); bouger(k + 1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); bouger(k < 0 ? -1 : k - 1); }
    else if (e.key === 'ArrowRight' && k >= 0 && bts[k].getAttribute('aria-haspopup')) {
      e.preventDefault();
      var g = bts[k].parentNode;
      g.classList.add('ouvert');
      placerSous(g);
      var premier = g.querySelector(':scope > .nb-sous button:not([disabled])');
      bts[k].classList.remove('nb-m-actif');
      if (premier) premier.classList.add('nb-m-actif');
    } else if (e.key === 'ArrowLeft' && niveau !== m) {
      e.preventDefault();
      var gp = niveau.parentNode;
      gp.classList.remove('ouvert');
      m.querySelectorAll('.nb-m-actif').forEach(function (x) { x.classList.remove('nb-m-actif'); });
      gp.querySelector(':scope > button').classList.add('nb-m-actif');
    } else if (e.key === 'Enter' || e.key === ' ') {
      if (k < 0) return;
      e.preventDefault();
      bts[k].click();
    } else {
      return;
    }
    e.stopPropagation();
  }

  function surMenuContextuel(ed, e) {
    if (e.shiftKey) { fermerMenu(); return; }   /* menu du navigateur */
    if (ouvrirMenu(ed, e)) e.preventDefault();
  }

  document.addEventListener('keydown', clavierMenu, true);
  document.addEventListener('mousedown', function (e) { if (_menu && !_menu.el.contains(e.target)) fermerMenu(); }, true);
  window.addEventListener('blur', fermerMenu);
  window.addEventListener('resize', fermerMenu);
  document.addEventListener('scroll', function (e) { if (_menu && !_menu.el.contains(e.target)) fermerMenu(); }, true);
  /* Zone vide de la page autour de la note (marges, sous le texte) : menu « rien ». */
  document.addEventListener('contextmenu', function (e) {
    if (e.defaultPrevented || e.shiftKey) return;
    var zone = e.target.closest && e.target.closest('.nt-page, .nt-content');
    if (!zone || e.target.closest('textarea, input, a, button, .nted, [contenteditable="true"]')) return;
    _editeursMenu = _editeursMenu.filter(function (x) { return x.corps.isConnected; });
    var ed = _editeursMenu.filter(function (x) { return zone.contains(x.corps); })[0];
    if (ed && ouvrirMenu(ed, e, true)) e.preventDefault();
  });

  window.MySifaNotesBlocs = {
    html: html,
    ligneTotal: ligneTotal,
    totaux: totaux,
    insererFichiers: insererFichiers,
    choisirFichiers: choisirFichiers,
    importerTableau: importerTableau,
    insererSommaire: insererSommaire,
    collerTableau: collerTableau,
    brancher: brancher,
  };
})();
