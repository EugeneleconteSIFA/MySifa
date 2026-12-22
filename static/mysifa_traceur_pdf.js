/* MySifa — fiche de traçabilité en PDF
 *
 * Un seul document pour tous les écrans : le Traceur (MyProd) et le rapport de
 * traçabilité d'un dossier (MyProd, Planning, Saisie Prod). Il se remet à un
 * auditeur FSC, à un client qui réclame, à un responsable qualité.
 *
 * Ordre de lecture : ce qu'on a tracé, le verdict FSC s'il y en a un, la chaîne
 * en une ligne (matière → production → stock → expédition), ce qu'elle ne
 * démontre pas, puis le détail. Ce qui se répète (fournisseur, certificat,
 * désignation) est écrit une fois en tête de groupe, pas à chaque ligne : c'est
 * ce qui permet des caractères de 9 à 10 points sur une A4.
 *
 * Ce module ne va rien chercher : il reçoit une chaîne au format de
 * /api/traca/chaine (champ `chaine` de /api/fabrication/tracabilite).
 *
 * Charte des documents imprimés MySifa (affiches, livrets) : cyan, cartes
 * arrondies, pictos au trait, fond blanc. La couleur accompagne le texte sans
 * jamais le remplacer : la fiche se lit aussi sur une imprimante noir et blanc.
 *
 *   MySifaTraceurPdf.ouvrir(chaine, {editePar, typeLabels}, surErreur)
 */
(function(){
  'use strict';

  function esc(s){
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  // Chaîne insérée dans une valeur `content:` de CSS (pied de page imprimé).
  function cssStr(s){
    return '"' + String(s == null ? '' : s).replace(/[\\"]/g, '\\$&').replace(/[\r\n<>]+/g, ' ') + '"';
  }

  // Les codes-barres bobine contiennent une tabulation entre les deux
  // segments lus par la douchette : on l'affiche comme une espace.
  function code(s){ return String(s == null ? '' : s).replace(/\s+/g, ' ').trim(); }

  // "YYYY-MM-DDTHH:MM:SS" (heure Paris) → "JJ/MM/AAAA HH:MM" ; "YYYY-MM-DD" → "JJ/MM/AAAA".
  function date(s){
    if(!s) return '';
    var t = String(s).replace('T', ' ');
    var m = t.match(/^(\d{4})-(\d{2})-(\d{2})(?:\s+(\d{2}):(\d{2}))?/);
    if(!m) return t.slice(0, 16);
    return m[3] + '/' + m[2] + '/' + m[1] + (m[4] ? ' ' + m[4] + ':' + m[5] : '');
  }

  function nombre(v){
    if(v == null || v === '') return '';
    var n = parseFloat(v);
    return isFinite(n) ? n.toLocaleString('fr-FR', { maximumFractionDigits: 2 }) : String(v);
  }

  function estFsc(claim){ return !!claim && claim !== 'non_fsc'; }

  function pluriel(n, mot, pl){ return nombre(n) + ' ' + (n > 1 ? (pl || mot + 's') : mot); }

  // « 907 - DENIS Alan » → « DENIS Alan » : le matricule n'apprend rien au lecteur.
  function personne(s){ return String(s == null ? '' : s).replace(/^\s*\d+\s*-\s*/, '').trim(); }

  // Plage de jours : « 16/11/2026 » ou « 16/11 → 17/11/2026 ».
  function plage(a, b){
    var d = date(String(a || '').slice(0, 10)), f = date(String(b || '').slice(0, 10));
    if(!d || !f || f === d) return d || f;
    return (d.slice(6) === f.slice(6) ? d.slice(0, 5) : d) + ' → ' + f;
  }

  function uniques(liste){
    return liste.filter(function(v, i){ return v && liste.indexOf(v) === i; });
  }

  // Regroupe en gardant l'ordre d'apparition.
  function grouper(liste, cle){
    var index = {}, out = [];
    liste.forEach(function(x){
      var k = 'k' + cle(x);
      if(!index[k]){ index[k] = []; out.push(index[k]); }
      index[k].push(x);
    });
    return out;
  }

  // Marqueur « lien reconstitué », expliqué en fin de document.
  function marqueR(flag, ctx){
    if(!flag) return '';
    ctx.reconstitue = true;
    return ' <span class="tag">reconstitué</span>';
  }

  // Pictos au trait, grille 24, ceux de l'application.
  var PICTOS = {
    matieres: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/>',
    production: '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    stock: '<path d="M21 8v8a2 2 0 0 1-1 1.73l-7 4a2 2 0 0 1-2 0l-7-4A2 2 0 0 1 3 16V8a2 2 0 0 1 1-1.73l7-4a2 2 0 0 1 2 0l7 4A2 2 0 0 1 21 8z"/><path d="M3.3 7 12 12l8.7-5M12 22V12"/>',
    mouvements: '<path d="M17 3l4 4-4 4M21 7H7M7 21l-4-4 4-4M3 17h14"/>',
    expedition: '<path d="M1 4h14v12H1zM15 9h4l4 4v3h-8z"/><circle cx="5.5" cy="18.5" r="2.5"/><circle cx="18.5" cy="18.5" r="2.5"/>',
    dossiers: '<path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-8l-2-3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2z"/>',
    ok: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="M9 12l2 2 4-4"/>',
    alerte: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  };
  function picto(nom){
    return '<svg class="picto" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
      + PICTOS[nom] + '</svg>';
  }
  var PICTO_SECTION = {
    'Matières consommées': 'matieres', 'Production': 'production', 'Lots de produit fini': 'stock',
    'Mouvements de stock': 'mouvements', 'Expéditions': 'expedition', 'Expédition': 'expedition',
    'Lots sortis sur ce BL': 'stock', 'Réception matière': 'matieres', 'Référence produit': 'stock',
    'Dossiers concernés': 'dossiers', 'Réceptions de négoce': 'stock',
    'Livraison directe (négoce)': 'expedition', 'Expédition hors production': 'expedition',
  };

  // ── Briques de mise en page ─────────────────────────────────────────
  // Une colonne { t, cls, si } dont `si` vaut false n'est pas imprimée : pas de
  // colonne vide ni de colonne qui répète la même valeur.
  function table(colonnes, lignes){
    if(!lignes.length) return '';
    var garde = colonnes.map(function(c){ return c.si !== false; });
    var visible = function(v, i){ return garde[i]; };
    var th = colonnes.filter(visible).map(function(c){
      return '<th' + (c.cls ? ' class="' + c.cls + '"' : '') + '>' + esc(c.t) + '</th>';
    }).join('');
    var cols = colonnes.filter(visible);
    var tr = lignes.map(function(cells){
      return '<tr>' + cells.filter(visible).map(function(v, i){
        return '<td' + (cols[i].cls ? ' class="' + cols[i].cls + '"' : '') + '>' + (v == null || v === '' ? '—' : v) + '</td>';
      }).join('') + '</tr>';
    }).join('');
    return '<div class="carte"><table class="t"><thead><tr>' + th + '</tr></thead><tbody>' + tr + '</tbody></table></div>';
  }

  // Tête de groupe : ce qui vaut pour toutes les lignes du tableau qui suit.
  function groupe(titre, compte, details, contenu){
    return '<div class="groupe"><div class="groupe-t"><strong>' + esc(titre) + '</strong>'
      + (compte ? '<span>' + esc(compte) + '</span>' : '') + '</div>'
      + (details.length ? '<div class="groupe-d">' + details.map(function(d){
        var c = /^NON CONFORME/.test(d) ? 'non' : /^Conforme/.test(d) ? 'oui' : '';
        return c ? '<span class="' + c + '">' + esc(d) + '</span>' : esc(d);
      }).join(' · ') + '</div>' : '')
      + contenu + '</div>';
  }

  function section(titre, compte, contenu, vide){
    var tete = '<h3>' + (PICTO_SECTION[titre] ? picto(PICTO_SECTION[titre]) : '') + esc(titre) + (compte != null ? ' <span class="compte">' + esc(compte) + '</span>' : '') + '</h3>';
    if(!contenu) return '<section class="bloc">' + tete + '<p class="vide">' + esc(vide || 'Aucun élément enregistré.') + '</p></section>';
    return '<section class="bloc">' + tete + contenu + '</section>';
  }

  // Couple libellé / valeur sur deux lignes dans une même cellule.
  function deuxLignes(a, b){
    return (a ? esc(a) : '<span class="muted">—</span>') + (b ? '<div class="sub">' + esc(b) + '</div>' : '');
  }

  function encartRuptures(ruptures){
    if(!ruptures || !ruptures.length) return '';
    return '<div class="ruptures">' + picto('alerte') + '<div><div class="ruptures-t">Ce que cette chaîne ne démontre pas</div><ul>'
      + ruptures.map(function(r){ return '<li>' + esc(r) + '</li>'; }).join('')
      + '</ul></div></div>';
  }

  function grilleInfos(paires){
    var cells = paires.filter(function(p){ return p && p[1] != null && String(p[1]).trim() !== ''; });
    if(!cells.length) return '';
    return '<dl class="infos">' + cells.map(function(p){
      return '<div><dt>' + esc(p[0]) + '</dt><dd>' + (p[2] ? p[1] : esc(p[1])) + '</dd></div>';
    }).join('') + '</dl>';
  }

  // ── Sections d'une branche (un dossier et tout ce qui en découle) ──
  function sectionMatieres(ch){
    var mat = ch.matieres || [];
    var rang = 0;
    var t = grouper(mat, function(m){
      return [m.fournisseur, m.certificat_fsc, m.fournisseur_licence, m.fsc_type_claim, m.fsc_conforme, !!m.reception_id].join('|');
    }).map(function(g){
      var m0 = g[0];
      var details = [
        m0.certificat_fsc ? 'Certificat ' + m0.certificat_fsc : '',
        m0.fournisseur_licence ? 'Licence ' + m0.fournisseur_licence : '',
        'Allégation : ' + (m0.fsc_claim_label || (estFsc(m0.fsc_type_claim) ? m0.fsc_type_claim : 'Non FSC')),
        m0.reception_id ? '' : 'Réception non enregistrée',
        m0.fsc_conforme === true ? 'Conforme à l\'exigence' : m0.fsc_conforme === false ? 'NON CONFORME à l\'exigence' : '',
      ].filter(Boolean);
      return groupe(m0.fournisseur || 'Fournisseur non renseigné', pluriel(g.length, 'bobine'), details, table([
        { t: 'N°', cls: 'n' }, { t: 'Code-barre' },
        { t: 'Lot de réception', si: g.some(function(m){ return m.lot_numero; }) },
        { t: 'Scannée le', cls: 'd' }, { t: 'Opérateur' },
      ], g.map(function(m){
        var notes = [], neutre = '';
        if(m.herite_de_dossier) neutre = '<div class="note neutre">' + esc('Reprise du dossier ' + m.herite_de_dossier + ', sans nouveau scan') + '</div>';
        if(m.reception_ambigue) notes.push('Code présent dans plusieurs réceptions : origine non démontrable');
        if(m.fsc_warning) notes.push('Écart FSC' + (m.fsc_warning_note ? ' : ' + m.fsc_warning_note : ''));
        rang++;
        return [
          String(rang),
          '<span class="code">' + esc(code(m.code_barre) || '—') + '</span>'
            + neutre + notes.map(function(n){ return '<div class="note">' + esc(n) + '</div>'; }).join(''),
          esc(m.lot_numero), esc(date(m.scanned_at)), esc(personne(m.operateur)),
        ];
      })));
    }).join('');

    // Aucune bobine scannée : la réponse de l'opérateur est l'étape amont.
    var tm = (ch.motifs_absence || []).filter(function(m){ return String(m && m.motif || '').trim(); }).map(function(m){
      return '<div class="citation"><p>« ' + esc(String(m.motif).trim()) + ' »</p><div>'
        + esc(['Réponse de l\'opérateur à la clôture, déclarative', personne(m.operateur), m.machine, date(m.date_operation)].filter(Boolean).join(' · '))
        + '</div></div>';
    }).join('');

    var nr = (ch.non_rattachees || []);
    var tn = nr.length ? groupe('Sur la machine, volontairement non rattachées', pluriel(nr.length, 'bobine'), [], table([
      { t: 'Code-barre' }, { t: 'Machine' }, { t: 'Motif' },
    ], nr.map(function(b){
      return ['<span class="code">' + esc(code(b.code_barre) || '—') + '</span>', esc(b.machine_nom), esc(b.motif_label || b.motif)];
    }))) : '';

    return section('Matières consommées', mat.length ? pluriel(mat.length, 'bobine') : null, t + tm + tn,
      'Aucune bobine scannée sur ce dossier.');
  }

  // Production : résumée, pas listée. Le détail des arrêts et reprises ne
  // démontre rien de la chaîne ; il reste consultable dans MyProd › Saisies.
  function sectionProduction(ch){
    var p = ch.production;
    if(!p) return section('Production', null, '', 'Aucune saisie de production enregistrée.');
    return section('Production', null, grilleInfos([
      ['Début', date(p.debut)],
      ['Dernière saisie', date(p.fin)],
      ['Machine', (p.machines || []).join(', ')],
      ['Quantité saisie', p.quantite ? nombre(p.quantite) : ''],
      ['Opérateurs', uniques((p.operateurs || []).map(personne)).join(', ')],
    ]));
  }

  // Emplacement d'origine des lots créés par un déplacement (et non par la
  // production) : sans lui, une palette déplacée se lit comme une seconde.
  function originesDeplacement(ch){
    var out = {};
    (ch.mouvements || []).forEach(function(m){
      var d = m.type_mouvement === 'entree' && m.lot_id && String(m.note || '').match(/^Déplacement depuis (.+)$/);
      if(d) out[m.lot_id] = d[1];
    });
    return out;
  }

  function sectionLots(ch, ctx){
    var lots = ch.lots || [];
    var origines = originesDeplacement(ch);
    var voirFsc = !!(ch.synthese || {}).fsc_requis || lots.some(function(l){ return l.fsc; });
    var t = grouper(lots, function(l){ return [l.produit_ref, l.designation, l.unite].join('|'); }).map(function(g){
      var l0 = g[0];
      return groupe(l0.produit_ref || 'Produit', pluriel(g.length, 'lot'), [l0.designation, l0.unite ? 'Unité : ' + l0.unite : ''].filter(Boolean), table([
        { t: 'Lot' }, { t: 'Entré le', cls: 'd' }, { t: 'Origine' }, { t: 'Emplacement' },
        { t: 'FSC', si: voirFsc },
        { t: 'Quantité', cls: 'r' }, { t: 'Reste', cls: 'r' },
        { t: 'Expédié sur', cls: 'd', si: g.some(function(l){ return (l.departs || []).length; }) },
      ], g.map(function(l){
        return [
          '<strong>#' + esc(l.id) + '</strong>' + marqueR(l.reconstitue, ctx),
          esc(date(l.created_at || l.date_entree)),
          origines[l.id] ? 'Déplacé de ' + esc(origines[l.id]) : 'Entrée',
          esc(l.emplacement),
          l.fsc ? (l.fsc_ecart ? '<strong>Écart</strong>' : 'Oui') : 'Non',
          esc(nombre(l.quantite_initiale)), esc(nombre(l.quantite_restante)),
          (l.departs || []).map(function(d){ return 'BL ' + esc(d.no_bl || ('#' + d.id)); }).join('<br>'),
        ];
      })));
    }).join('');
    return section('Lots de produit fini', lots.length ? pluriel(lots.length, 'lot') : null, t, 'Aucun lot de produit fini rattaché.');
  }

  // Un déplacement s'enregistre en deux mouvements simultanés (sortie de A,
  // entrée en B) : il se lit en une ligne « A → B ».
  function fusionnerDeplacements(mv){
    var pris = {}, out = [];
    mv.forEach(function(m, i){
      if(pris[i]) return;
      var vers = m.type_mouvement === 'sortie' && String(m.note || '').match(/^Déplacement vers (.+)$/);
      var depuis = m.type_mouvement === 'entree' && String(m.note || '').match(/^Déplacement depuis (.+)$/);
      if((vers || depuis) && !m.fsc_ecart){
        for(var j = i + 1; j < mv.length && mv[j].created_at === m.created_at; j++){
          var x = mv[j];
          var pair = !pris[j] && !x.fsc_ecart && x.quantite === m.quantite && x.type_mouvement !== m.type_mouvement
            && x.emplacement === (vers || depuis)[1]
            && x.note === (vers ? 'Déplacement depuis ' : 'Déplacement vers ') + m.emplacement;
          if(!pair) continue;
          pris[j] = true;
          out.push({ created_at: m.created_at, type: 'Déplacement', quantite: m.quantite, created_by_name: m.created_by_name,
            emplacement: vers ? m.emplacement + ' → ' + x.emplacement : x.emplacement + ' → ' + m.emplacement,
            reconstitue: m.reconstitue || x.reconstitue });
          return;
        }
      }
      out.push(m);
    });
    return out;
  }

  function sectionMouvements(ch, ctx){
    var mv = fusionnerDeplacements(ch.mouvements || []);
    if(!mv.length) return '';
    // La note automatique d'une entrée de production répète le dossier et la date.
    var note = function(m){ return m.fsc_ecart_note || (/^Production dossier /.test(m.note || '') ? '' : (m.note || '')); };
    return section('Mouvements de stock', pluriel(mv.length, 'mouvement'), table([
      { t: 'Date', cls: 'd' }, { t: 'Mouvement' }, { t: 'Emplacement' }, { t: 'Quantité', cls: 'r' }, { t: 'Par' },
      { t: 'Note', si: mv.some(function(m){ return m.fsc_ecart || note(m); }) },
    ], mv.map(function(m){
      var lbl = m.type || (m.type_mouvement === 'entree' ? 'Entrée' : m.type_mouvement === 'sortie' ? 'Sortie' : (m.type_mouvement || ''));
      return [esc(date(m.created_at)), esc(lbl) + marqueR(m.reconstitue, ctx), esc(m.emplacement),
              esc(nombre(m.quantite)), esc(m.created_by_name),
              (m.fsc_ecart ? '<strong>Écart FSC</strong> ' : '') + esc(note(m))];
    })));
  }

  function sectionExpeditions(ch, ctx){
    var exps = ch.expeditions || [];
    return section('Expéditions', exps.length ? pluriel(exps.length, 'expédition') : null, table([
      { t: 'Bon de livraison' }, { t: 'Client' }, { t: 'Enlèvement', cls: 'd' }, { t: 'Transporteur' },
      { t: 'Destination' }, { t: 'Palettes', cls: 'r' },
    ], exps.map(function(e){
      return ['<strong>' + esc(e.no_bl || ('#' + e.id)) + '</strong>' + marqueR(e.reconstitue, ctx),
              esc(e.client), esc(date(e.date_enlevement)), esc(e.transporteur),
              esc(e.code_postal_destination), esc(nombre(e.nb_palette))];
    })), 'Aucune expédition rattachée.');
  }

  // Exigence FSC et résultat, en toutes lettres. Rien si le dossier n'exige rien.
  function verdict(s){
    if(!s.fsc_requis) return '';
    var n = s.nb_bobines || 0, ok = s.nb_bobines_conformes || 0;
    var etat = !n ? 'Non démontré' : ok === n ? 'Conforme' : 'Non conforme';
    var detail = !n ? 'aucune bobine scannée'
      : ok === n ? pluriel(n, 'bobine') + ' sur ' + n + ' à l\'exigence'
      : pluriel(n - ok, 'bobine') + ' sur ' + n + ' en écart';
    return '<div class="verdict' + (etat === 'Conforme' ? '' : ' ecart') + '">' + picto(etat === 'Conforme' ? 'ok' : 'alerte') + '<strong>' + etat + '</strong>'
      + '<span>' + esc((s.fsc_type_requis_label || 'FSC') + ' exigé — ' + detail) + '</span></div>';
  }

  // La chaîne en une ligne : quatre étapes, une étape manquante se voit.
  function frise(ch){
    var mat = ch.matieres || [], p = ch.production, lots = ch.lots || [], exps = ch.expeditions || [];
    var origines = originesDeplacement(ch);
    var deplaces = lots.filter(function(l){ return origines[l.id]; }).length;
    var jours = exps.map(function(e){ return String(e.date_enlevement || '').slice(0, 10); }).filter(Boolean).sort();
    var etapes = [
      ['Matières', 'matieres', mat.length && pluriel(mat.length, 'bobine'), uniques(mat.map(function(m){ return m.fournisseur; })).join(', ')],
      ['Production', 'production', p && ((p.machines || []).join(', ') || 'Enregistrée'), p && plage(p.debut, p.fin)],
      ['Stock', 'stock', lots.length && pluriel(lots.length, 'lot'), deplaces ? 'dont ' + deplaces + ' par déplacement' : ''],
      ['Expédition', 'expedition', exps.length && pluriel(exps.length, 'BL', 'BL'), plage(jours[0], jours[jours.length - 1])],
    ];
    return '<div class="frise">' + etapes.map(function(e){
      return '<div class="etape' + (e[2] ? '' : ' manque') + '">' + picto(e[1]) + '<div class="etape-l">' + e[0] + '</div><div class="etape-v">'
        + esc(e[2] || 'Aucune trace') + '</div>' + (e[2] && e[3] ? '<div class="etape-d">' + esc(e[3]) + '</div>' : '') + '</div>';
    }).join('') + '</div>';
  }

  function infosDossier(ch, ident){
    var d = ch.dossier || {};
    return grilleInfos([
      ['Client', d.client],
      ['Réf. produit', d.ref_produit || uniques((ch.lots || []).map(function(l){ return l.produit_ref; })).join(', ')],
      d.numero_of && d.numero_of !== ident ? ['N° d\'OF', d.numero_of] : null,
      ['Machine prévue', d.machine_nom],
      ['Livraison prévue', date(d.date_livraison)],
      ['Exigence FSC', (ch.synthese || {}).fsc_requis ? '' : 'Aucune'],
      ['Désignation', d.description],
    ]);
  }

  // Un dossier : l'essentiel d'abord, le détail ensuite.
  function corpsBranche(ch, ctx, ident){
    var s = ch.synthese || {};
    return infosDossier(ch, ident) + verdict(s) + frise(ch) + encartRuptures(s.ruptures)
      + sectionMatieres(ch) + sectionProduction(ch) + sectionLots(ch, ctx)
      + sectionMouvements(ch, ctx) + sectionExpeditions(ch, ctx);
  }

  function refBranche(b){ return (b.racine && b.racine.id) || (b.dossier || {}).reference || '—'; }

  // Plusieurs dossiers : la liste avant le détail, pour savoir ce qui suit.
  function sommaire(branches){
    if(branches.length < 2) return '';
    return section('Dossiers concernés', pluriel(branches.length, 'dossier'), table([
      { t: 'Dossier' }, { t: 'Client' }, { t: 'Production', cls: 'd' }, { t: 'Bobines', cls: 'r' }, { t: 'Lots', cls: 'r' }, { t: 'Expédié sur' },
    ], branches.map(function(b){
      var p = b.production || {};
      return ['<strong>' + esc(refBranche(b)) + '</strong>', esc((b.dossier || {}).client), esc(plage(p.debut, p.fin)),
              String((b.matieres || []).length), String((b.lots || []).length),
              esc((b.expeditions || []).map(function(e){ return 'BL ' + (e.no_bl || ('#' + e.id)); }).join(', '))];
    })));
  }

  // ── Point d'entrée autre qu'un dossier : ce qu'on a tracé ──────────
  function contexteRacine(ch, ctx){
    var out = '';
    var r = ch.reception;
    if(r){
      out += section('Réception matière', null, grilleInfos([
        ['Lot de réception', r.lot_numero || ('#' + r.id)],
        ['Fournisseur', r.fournisseur],
        ['Allégation', r.fsc_claim_label],
        ['Certificat', r.certificat_fsc || r.fournisseur_certificat],
        ['Licence', r.fournisseur_licence],
        ['Origine', r.pays_origine],
        ['Reçue le', date(r.created_at)],
        ['Bobines reçues', (ch.bobines || []).length ? String((ch.bobines || []).length) : (r.nb_bobines != null ? String(r.nb_bobines) : '')],
      ]) + (r.reception_ambigue ? '<p class="note">Ce code-barre figure dans plusieurs réceptions : la plus récente est retenue.</p>' : ''));
    }
    var e = ch.expedition;
    if(e){
      out += section('Expédition', null, grilleInfos([
        ['Bon de livraison', esc(e.no_bl || ('#' + e.id)) + marqueR(ch.reconstitue, ctx), true],
        ['Client', e.client],
        ['Transporteur', e.transporteur],
        ['Enlèvement', date(e.date_enlevement)],
        ['Destination', e.code_postal_destination],
        ['Palettes', e.nb_palette != null ? nombre(e.nb_palette) : ''],
      ]));
      var nd = ch.negoce_direct;
      if(nd){
        out += section('Livraison directe (négoce)', null, grilleInfos([
          ['Fournisseur', nd.fournisseur && nd.fournisseur.nom],
          ['Licence', nd.fournisseur && nd.fournisseur.licence],
          ['Certificat', nd.fournisseur && nd.fournisseur.certificat],
          ['BL partenaire', nd.bl_fournisseur || '—'],
          ['Allégation facturée', nd.claim_label],
        ]));
      }
      var hp = ch.hors_production;
      if(hp){
        out += section('Expédition hors production', null, grilleInfos([
          ['Motif', hp.motif_label || hp.motif],
          ['Note', hp.note],
          ['Déclaré par', hp.declare_par],
          ['Déclaré le', date(hp.declare_le)],
        ]));
      }
      var le = ch.lots_expedies || [];
      out += section('Lots sortis sur ce BL', le.length ? pluriel(le.length, 'lot') : null, table([
        { t: 'Lot' }, { t: 'Produit' }, { t: 'Dossier' }, { t: 'FSC' },
        { t: 'Quantité', cls: 'r' }, { t: 'Sortie le', cls: 'd' }, { t: 'Par' },
      ], le.map(function(l){
        return ['#' + esc(l.lot_id) + marqueR(l.lot_reconstitue, ctx), deuxLignes(l.produit_ref, l.designation),
                esc(l.no_dossier || ''), l.fsc ? 'Oui' : 'Non', esc(nombre(l.quantite) + (l.unite ? ' ' + l.unite : '')),
                esc(date(l.created_at)), esc(l.created_by_name || '')];
      })), 'Aucun lot enregistré à la sortie : le lien avec le dossier est déduit.');
    }
    var p = ch.produit;
    if(p){
      out += section('Référence produit', null, grilleInfos([
        ['Référence', p.reference], ['Désignation', p.designation], ['Unité', p.unite],
      ]));
      var ng = ch.negoce || [];
      if(ng.length){
        out += section('Réceptions de négoce', pluriel(ng.length, 'réception'), table([
          { t: 'Lot' }, { t: 'Fournisseur' }, { t: 'BL' }, { t: 'Allégation' },
          { t: 'Licence' }, { t: 'Quantité', cls: 'r' }, { t: 'Reçue le', cls: 'd' },
        ], ng.map(function(n){
          return ['<span class="code">' + esc(n.lot_numero || '') + '</span>', esc(n.fournisseur_nom || ''), esc(n.bon_livraison || ''),
                  esc(n.fsc_claim_label || ''), esc(n.licence_fournisseur || ''),
                  esc(nombre(n.quantite) + (n.unite ? ' ' + n.unite : '')), esc(date(n.date_reception))];
        })));
      }
    }
    return out;
  }

  // ── Feuille de style ────────────────────────────────────────────────
  // Sortie imprimée : niveaux de gris uniquement, lisibles en noir et blanc.
  function feuille(piedGauche){
    return [
      ':root{--ink:#0f172a;--text2:#334155;--muted:#64748b;--line:#cbd5e1;--soft:#f1f5f9;--accent:#0891b2;--accent-bg:#e6f6fa;', // hex-ok sortie PDF
      '  --ok:#047857;--ok-bg:#ecfdf5;--danger:#dc2626;--danger-bg:#fef2f2;--warn:#c2410c;--warn-bg:#fff7ed}', // hex-ok sortie PDF
      '*{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}',
      'html,body{margin:0;background:white;color:var(--ink);font:10pt/1.5 "Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif}',
      '@page{size:A4 portrait;margin:7mm 0 10mm 0;',
      '  @bottom-left{padding-left:16mm;content:' + cssStr(piedGauche) + ';font:8pt "Segoe UI",system-ui,Arial,sans-serif;color:#64748b}', // hex-ok sortie PDF
      '  @bottom-right{padding-right:16mm;content:"Page " counter(page) " / " counter(pages);font:8pt "Segoe UI",system-ui,Arial,sans-serif;color:#64748b}}', // hex-ok sortie PDF
      // Marges portées par la fiche : « Marges : aucune » dans la fenêtre
      // d'impression annule celles de @page. L'en-tête et le pied vides de ce
      // tableau se répètent à chaque page et gardent un blanc en haut et en bas.
      '.page{margin:0 auto;padding:0 16mm}',
      '.marges{width:100%;border-collapse:collapse;table-layout:fixed}.marges>*>tr>td{padding:0}',
      '.marges>thead>tr>td{height:9mm}.marges>tfoot>tr>td{height:6mm}.marges>tfoot{display:table-footer-group}',
      '.marges>tbody>tr{break-inside:auto}',
      '.barre{position:sticky;top:0;z-index:2;display:flex;gap:12px;align-items:center;padding:10px 18px;background:white;border-bottom:1px solid var(--line)}',
      '.barre button{font:inherit;font-weight:700;padding:8px 16px;border-radius:8px;border:0;background:var(--accent);color:white;cursor:pointer}',
      '.muted{color:var(--muted)}',
      '.picto{width:13pt;height:13pt;flex:none;color:var(--accent)}',
      '.haut{display:flex;justify-content:space-between;align-items:center;margin-bottom:16pt}',
      '.logo{font-size:13pt;font-weight:800;letter-spacing:-.3px}.logo span{color:var(--accent)}',
      '.puce{border:1.2pt solid var(--accent);color:var(--accent);background:var(--accent-bg);border-radius:99pt;padding:2pt 10pt;font-size:8.5pt;font-weight:700}',
      '.entete{display:flex;justify-content:space-between;align-items:flex-end;gap:20px;border-bottom:2.2pt solid var(--accent);padding-bottom:12pt;margin-bottom:18pt}',
      '.doc-t{font-size:8.5pt;font-weight:800;letter-spacing:1.6px;text-transform:uppercase;color:var(--accent)}',
      'h1{font-size:21pt;line-height:1.1;margin:4pt 0 0;font-weight:800;letter-spacing:-.6px;overflow-wrap:anywhere}',
      '.edition{text-align:right;font-size:8.5pt;color:var(--text2);white-space:nowrap}',
      '.infos{display:grid;grid-template-columns:repeat(3,1fr);gap:13pt 18pt;margin:0 0 20pt;break-inside:avoid}',
      '.infos div{min-width:0}',
      '.infos dt{font-size:8.5pt;color:var(--muted);margin-bottom:1pt}',
      '.infos dd{margin:0;font-size:10.5pt;font-weight:700;overflow-wrap:anywhere}',
      '.verdict{display:flex;align-items:center;gap:9pt;border:1.2pt solid var(--ok);background:var(--ok-bg);border-radius:8pt;padding:11pt 14pt;margin:0 0 18pt;break-inside:avoid}',
      '.verdict strong{font-size:14pt;font-weight:800;color:var(--ok)}.verdict .picto{width:17pt;height:17pt;color:var(--ok)}',
      '.verdict.ecart{border-color:var(--danger);background:var(--danger-bg)}.verdict.ecart strong,.verdict.ecart .picto{color:var(--danger)}',
      '.frise{display:grid;grid-template-columns:repeat(4,1fr);gap:19pt;margin:0 0 20pt;break-inside:avoid}',
      '.etape{position:relative;min-width:0;border:1pt solid var(--line);border-radius:8pt;padding:11pt 11pt 12pt}',
      '.etape .picto{position:absolute;right:9pt;top:9pt;width:19pt;height:19pt;padding:3.5pt;border-radius:5pt;background:var(--accent-bg)}',
      '.etape+.etape::before{content:"→";position:absolute;left:-15.5pt;top:50%;transform:translateY(-50%);font-size:12pt;font-weight:700;color:var(--accent)}',
      '.etape-l{font-size:8.5pt;font-weight:600;color:var(--muted);line-height:17pt;margin-bottom:4pt}',
      '.etape-v{font-size:12.5pt;font-weight:800;line-height:1.25;overflow-wrap:anywhere}',
      '.etape-d{font-size:8.5pt;color:var(--text2);line-height:1.35;margin-top:3pt}',
      '.etape.manque{border:1.2pt dashed var(--warn)}',
      '.etape.manque .picto{color:var(--warn);background:var(--warn-bg)}',
      '.etape.manque .etape-v{font-size:11pt;font-weight:700;color:var(--warn)}',
      '.ruptures{display:flex;gap:9pt;border:1pt solid var(--warn);background:var(--warn-bg);border-radius:8pt;padding:12pt 14pt;margin:0 0 22pt;break-inside:avoid}',
      '.ruptures .picto{width:16pt;height:16pt;color:var(--warn)}',
      '.ruptures-t{font-size:10.5pt;font-weight:800;color:var(--warn);margin-bottom:1pt}',
      '.ruptures ul{margin:0;padding-left:12pt}.ruptures li{margin:4pt 0 0}',
      '.branche{margin-top:30pt}',
      'h2.dossier{font-size:16pt;font-weight:800;letter-spacing:-.3px;margin:0 0 15pt;padding:15pt 0 0;border-top:2.2pt solid var(--accent);break-after:avoid}',
      '.branche>.infos,.branche>.verdict{break-after:avoid}',
      '.bloc{margin:0 0 24pt}',
      'h3{display:flex;align-items:center;gap:6pt;font-size:12.5pt;font-weight:800;letter-spacing:-.2px;margin:0 0 9pt;break-after:avoid}',
      'h3 .compte{font-size:10pt;font-weight:500;letter-spacing:0;color:var(--muted)}',
      '.carte,.groupe,.bloc>.infos,.bloc>.vide{border:1pt solid var(--line);border-radius:8pt;-webkit-box-decoration-break:clone;box-decoration-break:clone}',
      '.bloc>.infos{padding:13pt 14pt;margin:0}.bloc>.vide{padding:11pt 14pt;border-style:dashed}',
      '.groupe{margin:0 0 13pt}.groupe:last-child{margin-bottom:0}.groupe .carte{border:0;border-radius:0}',
      '.groupe-t{display:flex;gap:8pt;align-items:baseline;padding:11pt 13pt 0;break-after:avoid}.groupe-t strong{font-size:11pt;font-weight:800}.groupe-t span{color:var(--muted)}',
      '.groupe-t:has(+.carte){padding-bottom:10pt}',
      '.groupe-d{font-size:9pt;color:var(--text2);padding:2pt 13pt 10pt;break-after:avoid}',
      '.non,.oui{font-weight:700;white-space:nowrap}.non{color:var(--danger)}.oui{color:var(--ok)}',
      '.citation{border-left:3pt solid var(--accent);padding:1pt 0 1pt 9pt;margin:0 0 8pt;break-inside:avoid}.citation p{margin:0;font-weight:600}.citation div{font-size:9pt;color:var(--text2)}',
      '.vide{margin:0;color:var(--text2)}',
      'table.t{border-collapse:collapse;width:100%}',
      'thead{display:table-header-group}',
      'tr{break-inside:avoid}',
      // Jamais une ligne seule en bas ou en haut de page.
      '.t tbody tr:first-child:not(:last-child),.t tbody tr:nth-last-child(2){break-after:avoid}',
      // Coins arrondis portés par l'en-tête : masquer le débordement couperait une valeur trop large.
      '.carte th:first-child{border-top-left-radius:7pt}.carte th:last-child{border-top-right-radius:7pt}.groupe .carte th{border-radius:0}',
      '.t th{text-align:left;vertical-align:bottom;font-size:8.5pt;font-weight:700;color:var(--accent);background:var(--accent-bg);padding:6.5pt 13pt}',
      '.t td{font-size:9.5pt;padding:7pt 13pt;border-top:.75pt solid var(--line);vertical-align:top;overflow-wrap:break-word}',
      '.t tbody tr:first-child td{border-top:0}',
      '.t th+th,.t td+td{padding-left:2pt}.t th:not(:last-child),.t td:not(:last-child){padding-right:8pt}',
      '.t .r{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}',
      '.t .r+th:not(.r),.t .r+td:not(.r){padding-left:14pt}',
      '.t .n{width:32pt;text-align:right;color:var(--muted);padding-right:5pt}',
      '.t .d{white-space:nowrap}',
      '.code{font-family:ui-monospace,Consolas,Menlo,"Courier New",monospace;font-size:10pt;font-weight:600}',
      '.sub,.note{font-size:8.5pt;color:var(--text2)}.note{margin-top:2pt;color:var(--warn)}.note.neutre{color:var(--muted)}',
      '.tag{display:inline-block;border:1pt solid var(--warn);color:var(--warn);border-radius:99pt;padding:0 5pt;font-size:8pt;font-weight:600;white-space:nowrap}',
      '.legende{margin-top:20pt;font-size:8.5pt;color:var(--muted);break-inside:avoid}',
      '.legende p{margin:2pt 0}',
      '@media screen{body{background:var(--soft)}.page{background:white;padding:4mm 16mm;margin:16px auto;box-shadow:0 1px 4px rgba(0,0,0,.15);max-width:210mm}}',
      '@media print{.barre{display:none}}',
    ].join('\n');
  }

  // ── Document complet ────────────────────────────────────────────────
  var TYPES = { dossier: 'Dossier', bobine: 'Bobine', reception: 'Réception', expedition: 'Bon de livraison', produit: 'Produit' };

  // Le titre porte la référence que le lecteur connaît, jamais un id de base.
  function identifiant(ch){
    var r = ch.racine || {};
    if(r.type === 'reception' && ch.reception) return ch.reception.lot_numero || ('#' + r.id);
    if(r.type === 'expedition' && ch.expedition) return ch.expedition.no_bl || ('#' + r.id);
    if(r.type === 'produit' && ch.produit) return ch.produit.reference || ('#' + r.id);
    return code(r.id || (ch.dossier || {}).reference);
  }

  function html(ch, meta){
    meta = meta || {};
    var ctx = { reconstitue: false };
    var type = (ch.racine || {}).type;
    var syn = ch.synthese || {};
    var ident = identifiant(ch);
    var branches = type === 'dossier' ? [ch] : (ch.dossiers || []);

    var corps = type === 'dossier'
      ? corpsBranche(ch, ctx, ident)
      : encartRuptures(syn.ruptures) + contexteRacine(ch, ctx) + sommaire(branches) + branches.map(function(b){
          var ref = refBranche(b);
          return '<div class="branche"><h2 class="dossier">Dossier ' + esc(ref) + '</h2>' + corpsBranche(b, ctx, ref) + '</div>';
        }).join('');

    var tronque = syn.tronque || branches.some(function(b){ return (b.synthese || {}).tronque; });
    var legende = '<div class="legende">'
      + (ctx.reconstitue ? '<p><span class="tag">reconstitué</span> Lien déduit automatiquement (date ou référence proche), et non saisi. À confirmer avant de l\'opposer à un tiers.</p>' : '')
      + '<p>État des enregistrements MySifa à la date d\'édition.</p></div>';

    var titreDoc = 'Traçabilité ' + ident;
    return '<!doctype html><html lang="fr"><head><meta charset="utf-8">'
      + '<title>' + esc(titreDoc) + '</title><style>' + feuille(titreDoc + ' · édité le ' + (meta.editeLe || '')) + '</style></head><body>'
      + '<div class="barre"><button type="button" onclick="window.print()">Imprimer / Enregistrer en PDF</button>'
      + '<span class="muted">Dans la fenêtre d\'impression, choisir « Enregistrer au format PDF » comme imprimante.</span></div>'
      + '<div class="page"><table class="marges"><thead><tr><td></td></tr></thead><tfoot><tr><td></td></tr></tfoot><tbody><tr><td>'
      + '<div class="haut"><div class="logo">My<span>Sifa</span></div><div class="puce">' + esc(TYPES[type] || (meta.typeLabels || {})[type] || type || '') + '</div></div>'
      + '<header class="entete"><div><div class="doc-t">Fiche de traçabilité</div>'
      + '<h1>' + esc(ident) + '</h1></div>'
      + '<div class="edition">Édité le ' + esc(meta.editeLe || '') + (meta.editePar ? '<br>par ' + esc(meta.editePar) : '') + '</div></header>'
      + (tronque ? '<div class="ruptures">' + picto('alerte') + '<div><div class="ruptures-t">Document incomplet</div>La chaîne est trop large : seuls les premiers éléments figurent ici.</div></div>' : '')
      + corps + legende
      + '</td></tr></tbody></table></div></body></html>';
  }

  function ecrire(win, chaine, meta){
    win.document.open();
    win.document.write(html(chaine, meta));
    win.document.close();
    win.focus();
    setTimeout(function(){ try { win.print(); } catch(e){} }, 400);
  }

  // Point d'entrée des écrans. À appeler dans le clic même : un navigateur
  // bloque une fenêtre ouverte après une attente.
  function ouvrir(chaine, meta, surErreur){
    var dire = surErreur || function(){};
    if(!chaine){ dire('Traçabilité indisponible pour ce dossier.'); return; }
    var win = window.open('', '_blank');
    if(!win){ dire('Fenêtre bloquée par le navigateur — autoriser les fenêtres surgissantes pour MySifa.'); return; }
    var now = new Date();
    ecrire(win, chaine, Object.assign({
      editeLe: now.toLocaleDateString('fr-FR') + ' à ' + now.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' }),
    }, meta));
  }

  window.MySifaTraceurPdf = { ouvrir: ouvrir, html: html };
})();
