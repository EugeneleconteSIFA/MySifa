/* MySifa — export PDF du Traceur (MyProd › Traçabilité › Traceur)
 *
 * Document de traçabilité à remettre : à un auditeur FSC, à un client qui
 * réclame, à un responsable qualité. Il reprend la chaîne affichée à l'écran,
 * dans le même ordre de lecture (amont → aval), mais en tableaux compacts :
 * une ligne par bobine, par lot, par expédition.
 *
 * Ce module ne calcule rien et ne va rien chercher : il reçoit la réponse de
 * /api/traca/chaine telle que l'écran l'a reçue. Le PDF ne peut donc pas dire
 * autre chose que l'écran — ni plus, ni moins. Les ruptures (« ce que cette
 * chaîne ne démontre pas ») et les liens reconstitués y figurent aussi.
 *
 * Impression en noir et blanc : aucune information ne passe par la couleur
 * seule. Les états se lisent dans le texte (« Oui », « Écart », « R »).
 *
 * Le document s'écrit dans une fenêtre ouverte par l'appelant, puis passe par
 * la boîte d'impression du navigateur (« Enregistrer au format PDF »).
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

  // Marqueur « lien reconstitué ». Le sens est rappelé en légende en fin de
  // document dès qu'il apparaît une fois.
  function marqueR(flag, ctx){
    if(!flag) return '';
    ctx.reconstitue = true;
    return ' <span class="tag" title="Lien reconstitué">R</span>';
  }

  // ── Briques de mise en page ─────────────────────────────────────────
  function table(colonnes, lignes, classe){
    if(!lignes.length) return '';
    var th = colonnes.map(function(c){
      return '<th' + (c.cls ? ' class="' + c.cls + '"' : '') + (c.w ? ' style="width:' + c.w + '"' : '') + '>' + esc(c.t) + '</th>';
    }).join('');
    var tr = lignes.map(function(cells){
      return '<tr>' + cells.map(function(v, i){
        var c = colonnes[i] || {};
        return '<td' + (c.cls ? ' class="' + c.cls + '"' : '') + '>' + (v == null ? '' : v) + '</td>';
      }).join('') + '</tr>';
    }).join('');
    return '<table class="t' + (classe ? ' ' + classe : '') + '"><thead><tr>' + th + '</tr></thead><tbody>' + tr + '</tbody></table>';
  }

  function section(titre, compte, contenu, vide){
    var tete = '<h3>' + esc(titre) + (compte != null ? ' <span class="compte">' + esc(compte) + '</span>' : '') + '</h3>';
    if(!contenu) return '<section class="bloc">' + tete + '<p class="vide">' + esc(vide || 'Aucun élément enregistré.') + '</p></section>';
    return '<section class="bloc">' + tete + contenu + '</section>';
  }

  // Couple libellé / valeur sur deux lignes dans une même cellule.
  function deuxLignes(a, b){
    return (a ? esc(a) : '<span class="muted">—</span>') + (b ? '<div class="sub">' + esc(b) + '</div>' : '');
  }

  function encartRuptures(ruptures){
    if(!ruptures || !ruptures.length) return '';
    return '<div class="ruptures"><div class="ruptures-t">Ce que cette chaîne ne démontre pas</div><ul>'
      + ruptures.map(function(r){ return '<li>' + esc(r) + '</li>'; }).join('')
      + '</ul></div>';
  }

  function grilleInfos(paires){
    var cells = paires.filter(function(p){ return p && p[1] != null && String(p[1]).trim() !== ''; });
    if(!cells.length) return '';
    return '<dl class="infos">' + cells.map(function(p){
      return '<div><dt>' + esc(p[0]) + '</dt><dd>' + (p[2] ? p[1] : esc(p[1])) + '</dd></div>';
    }).join('') + '</dl>';
  }

  // ── Sections d'une branche (un dossier et tout ce qui en découle) ──
  // Même ordre que traceurBranche() dans mysifa_prod_core.js.
  function sectionMatieres(ch, ctx){
    var lignes = (ch.matieres || []).map(function(m, i){
      var notes = [];
      if(m.herite_de_dossier) notes.push('Héritée du dossier ' + m.herite_de_dossier + ', reprise sans rescan');
      if(m.reception_ambigue) notes.push('Code présent dans plusieurs réceptions : origine non démontrable');
      if(m.fsc_warning) notes.push('Écart FSC' + (m.fsc_warning_note ? ' : ' + m.fsc_warning_note : ''));
      return [
        String(i + 1),
        '<span class="mono">' + esc(code(m.code_barre) || '—') + '</span>'
          + notes.map(function(n){ return '<div class="note">' + esc(n) + '</div>'; }).join(''),
        esc(m.fournisseur || '—'),
        esc(m.fsc_claim_label || (estFsc(m.fsc_type_claim) ? m.fsc_type_claim : 'Non FSC')),
        deuxLignes(m.certificat_fsc, m.fournisseur_licence),
        '<span class="mono wrap">' + esc(m.lot_numero || '—') + '</span>',
        deuxLignes(date(m.scanned_at), m.operateur),
      ];
    });
    var t = table([
      { t: 'N°', cls: 'n', w: '4%' },
      { t: 'Code-barre bobine', w: '20%' },
      { t: 'Fournisseur', w: '15%' },
      { t: 'Allégation', w: '11%' },
      { t: 'Certificat / licence', w: '15%' },
      { t: 'Lot de réception', w: '19%' },
      { t: 'Scan / opérateur', w: '16%' },
    ], lignes);

    // Aucune bobine scannée : la réponse de l'opérateur est l'étape amont.
    var motifs = (ch.motifs_absence || []).filter(function(m){ return String(m && m.motif || '').trim(); });
    var tm = motifs.length ? '<div class="sous-t">Aucun code matière scanné — réponse de l\'opérateur à la clôture</div>' + table([
      { t: 'Réponse', w: '52%' }, { t: 'Opérateur', w: '18%' }, { t: 'Machine', w: '14%' }, { t: 'Saisie le', w: '16%' },
    ], motifs.map(function(m){
      return ['« ' + esc(String(m.motif).trim()) + ' »<div class="note">Déclaratif : non vérifiable par la chaîne.</div>',
              esc(m.operateur || ''), esc(m.machine || ''), esc(date(m.date_operation))];
    })) : '';

    var nr = (ch.non_rattachees || []);
    var tn = nr.length ? '<div class="sous-t">Bobines présentes sur la machine, volontairement non rattachées</div>' + table([
      { t: 'Code-barre', w: '34%' }, { t: 'Machine', w: '18%' }, { t: 'Motif', w: '48%' },
    ], nr.map(function(b){
      return ['<span class="mono">' + esc(code(b.code_barre) || '—') + '</span>', esc(b.machine_nom || ''), esc(b.motif_label || b.motif || '')];
    })) : '';

    return section('Matières consommées', (ch.matieres || []).length + ' bobine(s)', t + tm + tn,
      'Aucune bobine scannée sur ce dossier.');
  }

  // Production : résumée, pas listée. Le détail des arrêts et reprises ne
  // démontre rien de la chaîne ; il reste consultable dans MyProd › Saisies.
  function sectionProduction(ch){
    var s = (ch.saisies || []).filter(function(x){ return x && x.date_operation; });
    if(!s.length) return section('Production', null, '', 'Aucune saisie de production enregistrée.');
    var uniq = function(cle){
      var vus = {}, out = [];
      s.forEach(function(x){ var v = String(x[cle] || '').trim(); if(v && !vus[v]){ vus[v] = 1; out.push(v); } });
      return out;
    };
    var qte = s.reduce(function(n, x){ var v = parseFloat(x.quantite_traitee); return n + (isFinite(v) ? v : 0); }, 0);
    return section('Production', s.length + ' saisie(s)', grilleInfos([
      ['Début', date(s[0].date_operation)],
      ['Dernière saisie', date(s[s.length - 1].date_operation)],
      ['Machine', uniq('machine').join(', ')],
      ['Quantité traitée', qte ? nombre(qte) : ''],
      ['Opérateurs', uniq('operateur').join(', ')],
    ]));
  }

  function sectionLots(ch, ctx){
    var lots = ch.lots || [];
    return section('Lots produits', lots.length + ' lot(s)', table([
      { t: 'Lot', w: '9%' }, { t: 'Produit', w: '24%' }, { t: 'FSC', w: '8%' },
      { t: 'Produit (qté)', cls: 'r', w: '12%' }, { t: 'Reste', cls: 'r', w: '10%' },
      { t: 'Emplacement', w: '11%' }, { t: 'Entré le', w: '12%' }, { t: 'Expédié sur', w: '14%' },
    ], lots.map(function(l){
      var u = l.unite ? ' ' + l.unite : '';
      var departs = (l.departs || []).map(function(d){ return 'BL ' + (d.no_bl || ('#' + d.id)); });
      return [
        '#' + esc(l.id) + marqueR(l.reconstitue, ctx),
        deuxLignes(l.produit_ref, l.designation),
        l.fsc ? (l.fsc_ecart ? 'Écart' : 'Oui') : 'Non',
        esc(nombre(l.quantite_initiale) + u),
        esc(nombre(l.quantite_restante) + u),
        esc(l.emplacement || '—'),
        esc(date(l.created_at || l.date_entree)),
        departs.length ? esc(departs.join(', ')) : '<span class="muted">—</span>',
      ];
    })), 'Aucun lot de produit fini rattaché.');
  }

  function sectionMouvements(ch, ctx){
    var mv = ch.mouvements || [];
    if(!mv.length) return '';
    return section('Mouvements de stock', mv.length + ' mouvement(s)', table([
      { t: 'Date', w: '16%' }, { t: 'Type', w: '12%' }, { t: 'Emplacement', w: '14%' },
      { t: 'Quantité', cls: 'r', w: '12%' }, { t: 'Par', w: '16%' }, { t: 'Note', w: '30%' },
    ], mv.map(function(m){
      var lbl = m.type_mouvement === 'entree' ? 'Entrée' : m.type_mouvement === 'sortie' ? 'Sortie' : (m.type_mouvement || '');
      return [esc(date(m.created_at)), esc(lbl) + marqueR(m.reconstitue, ctx), esc(m.emplacement || ''),
              esc(nombre(m.quantite)), esc(m.created_by_name || ''),
              (m.fsc_ecart ? '<strong>Écart FSC</strong> ' : '') + esc(m.fsc_ecart_note || m.note || '')];
    })));
  }

  function tableExpeditions(exps, ctx){
    return table([
      { t: 'BL', w: '13%' }, { t: 'Client', w: '27%' }, { t: 'Transporteur', w: '18%' },
      { t: 'Enlèvement', w: '13%' }, { t: 'Destination', w: '13%' }, { t: 'Palettes', cls: 'r', w: '16%' },
    ], exps.map(function(e){
      return ['<strong>' + esc(e.no_bl || ('#' + e.id)) + '</strong>' + marqueR(e.reconstitue, ctx),
              esc(e.client || ''), esc(e.transporteur || ''), esc(date(e.date_enlevement)),
              esc(e.code_postal_destination || ''), esc(e.nb_palette != null ? nombre(e.nb_palette) : '')];
    }));
  }

  function sectionExpeditions(ch, ctx){
    var e = ch.expeditions || [];
    return section('Expéditions', e.length + ' expédition(s)', tableExpeditions(e, ctx),
      'Aucune expédition rattachée.');
  }

  function corpsBranche(ch, ctx){
    return sectionMatieres(ch, ctx) + sectionProduction(ch) + sectionLots(ch, ctx)
      + sectionMouvements(ch, ctx) + sectionExpeditions(ch, ctx);
  }

  // ── Synthèse chiffrée ───────────────────────────────────────────────
  function synthese(s){
    var stats = [];
    if(s.nb_bobines != null) stats.push(['Bobines', s.nb_bobines]);
    if(s.nb_bobines_conformes != null) stats.push(['Dont conformes', s.nb_bobines_conformes]);
    if(s.nb_lots != null) stats.push(['Lots produits', s.nb_lots]);
    if(s.nb_lots_fsc != null) stats.push(['Dont FSC', s.nb_lots_fsc]);
    if(s.nb_dossiers != null) stats.push(['Dossiers', s.nb_dossiers]);
    if(s.nb_lots_expedies != null) stats.push(['Lots expédiés', s.nb_lots_expedies]);
    if(s.nb_expeditions != null) stats.push(['Expéditions', s.nb_expeditions]);
    if(!stats.length) return '';
    return '<div class="kpis">' + stats.map(function(k){
      return '<div class="kpi"><div class="kpi-l">' + esc(k[0]) + '</div><div class="kpi-v">' + esc(k[1]) + '</div></div>';
    }).join('') + '</div>';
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
      out += section('Lots sortis sur ce BL', le.length + ' lot(s)', table([
        { t: 'Lot', w: '10%' }, { t: 'Produit', w: '30%' }, { t: 'Dossier', w: '16%' }, { t: 'FSC', w: '8%' },
        { t: 'Quantité', cls: 'r', w: '12%' }, { t: 'Sortie le', w: '12%' }, { t: 'Par', w: '12%' },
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
        out += section('Réceptions de négoce', ng.length + ' réception(s)', table([
          { t: 'Lot', w: '18%' }, { t: 'Fournisseur', w: '22%' }, { t: 'BL', w: '14%' }, { t: 'Allégation', w: '14%' },
          { t: 'Licence', w: '12%' }, { t: 'Quantité', cls: 'r', w: '10%' }, { t: 'Reçue le', w: '10%' },
        ], ng.map(function(n){
          return ['<span class="mono wrap">' + esc(n.lot_numero || '') + '</span>', esc(n.fournisseur_nom || ''), esc(n.bon_livraison || ''),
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
      ':root{--ink:#111;--text2:#333;--muted:#666;--line:#bbb;--soft:#f2f2f2;--strong:#000}', // hex-ok sortie PDF
      '*{box-sizing:border-box}',
      'html,body{margin:0;background:#fff;color:var(--ink);font:9.5px/1.4 "Segoe UI",Roboto,Helvetica,Arial,sans-serif}', // hex-ok sortie PDF
      '@page{size:A4 portrait;margin:14mm 12mm 16mm 12mm;',
      '  @bottom-left{content:' + cssStr(piedGauche) + ';font:8px "Segoe UI",Roboto,Helvetica,Arial,sans-serif;color:var(--muted)}',
      '  @bottom-right{content:"Page " counter(page) " / " counter(pages);font:8px "Segoe UI",Roboto,Helvetica,Arial,sans-serif;color:var(--muted)}}',
      '.page{max-width:186mm;margin:0 auto;padding:16px 0 24px}',
      '.barre{position:sticky;top:0;z-index:2;display:flex;gap:12px;align-items:center;padding:10px 18px;background:var(--soft);border-bottom:1px solid var(--line);font-size:12px}',
      '.barre button{font:inherit;font-weight:600;padding:6px 14px;border-radius:5px;border:1px solid var(--strong);background:var(--strong);color:#fff;cursor:pointer}', // hex-ok sortie PDF
      '.muted{color:var(--muted)}',
      '.entete{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;border-bottom:2px solid var(--strong);padding-bottom:8px;margin-bottom:10px}',
      '.doc-t{font-size:9px;font-weight:700;text-transform:uppercase;letter-spacing:.8px;color:var(--muted)}',
      'h1{font-size:20px;line-height:1.15;margin:2px 0 0;font-weight:800;letter-spacing:.2px}',
      'h1 .type{font-size:11px;font-weight:600;color:var(--text2);margin-left:8px;letter-spacing:0}',
      '.edition{text-align:right;font-size:8.5px;color:var(--text2);line-height:1.5;white-space:nowrap}',
      '.infos{display:grid;grid-template-columns:repeat(4,1fr);gap:6px 14px;margin:0 0 10px}',
      '.infos div{min-width:0}',
      '.infos dt{font-size:7.5px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--muted)}',
      '.infos dd{margin:1px 0 0;font-size:10px;font-weight:600;overflow-wrap:anywhere}',
      '.kpis{display:flex;border:1px solid var(--line);margin:0 0 10px}',
      '.kpi{flex:1;padding:5px 9px;border-left:1px solid var(--line)}',
      '.kpi:first-child{border-left:0}',
      '.kpi-l{font-size:7.5px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--muted)}',
      '.kpi-v{font-size:15px;font-weight:800;font-variant-numeric:tabular-nums}',
      '.ruptures{border:1.5px solid var(--strong);border-left-width:5px;padding:6px 10px;margin:0 0 12px;break-inside:avoid}',
      '.ruptures-t{font-size:8.5px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;margin-bottom:3px}',
      '.ruptures ul{margin:0;padding-left:14px}.ruptures li{margin:1px 0;font-size:9.5px}',
      '.ras{font-size:9px;color:var(--text2);border:1px solid var(--line);padding:5px 10px;margin:0 0 12px}',
      '.branche{margin-top:6px}',
      '.branche+.branche{break-before:page}',
      'h2{font-size:13px;margin:4px 0 6px;padding-bottom:3px;border-bottom:1px solid var(--strong)}',
      'h2 .meta{font-size:9.5px;font-weight:500;color:var(--text2);margin-left:8px}',
      '.bloc{margin:0 0 12px}',
      'h3{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;margin:0 0 4px;break-after:avoid}',
      'h3 .compte{font-weight:500;text-transform:none;letter-spacing:0;color:var(--muted);margin-left:6px}',
      '.sous-t{font-size:8.5px;font-weight:700;color:var(--text2);margin:7px 0 3px}',
      '.vide{margin:0;color:var(--muted);font-style:italic}',
      'table.t{border-collapse:collapse;width:100%;table-layout:fixed}',
      'thead{display:table-header-group}',
      'tr{break-inside:avoid}',
      '.t th{text-align:left;font-size:7.5px;font-weight:700;text-transform:uppercase;letter-spacing:.3px;color:var(--text2);background:var(--soft);border-top:1px solid var(--strong);border-bottom:1px solid var(--strong);padding:3px 4px}',
      '.t td{padding:3px 4px;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}',
      '.t tbody tr:last-child td{border-bottom:1px solid var(--strong)}',
      '.r{text-align:right}.n{text-align:right;color:var(--muted)}',
      '.mono{font-family:Consolas,"SF Mono",Menlo,"Courier New",monospace;font-size:8.5px;white-space:nowrap}',
      '.mono.wrap{white-space:normal;overflow-wrap:anywhere}',
      '.sub{font-size:8px;color:var(--muted)}',
      '.note{font-size:8px;font-style:italic;color:var(--text2);margin-top:1px}',
      '.tag{display:inline-block;border:1px solid var(--strong);border-radius:2px;padding:0 3px;font-size:7px;font-weight:800;line-height:1.3;vertical-align:1px}',
      '.legende{margin-top:12px;padding-top:5px;border-top:1px solid var(--line);font-size:8px;color:var(--text2)}',
      '.legende p{margin:2px 0}',
      '@media screen{body{background:var(--soft)}.page{background:#fff;padding:14mm 12mm;margin:16px auto;box-shadow:0 1px 4px rgba(0,0,0,.15);max-width:210mm}}', // hex-ok sortie PDF
      '@media print{.barre{display:none}.page{padding:0;max-width:none}}',
    ].join('\n');
  }

  // ── Document complet ────────────────────────────────────────────────
  function html(ch, meta){
    meta = meta || {};
    var ctx = { reconstitue: false };
    var racine = ch.racine || {};
    var labels = meta.typeLabels || {};
    var typeLbl = labels[racine.type] || racine.type || '';
    var syn = ch.synthese || {};
    var estDossier = racine.type === 'dossier';
    var dos = ch.dossier || {};
    var ident = racine.id || dos.reference || '';

    var infos = estDossier ? grilleInfos([
      ['Client', dos.client],
      ['Machine', dos.machine_nom],
      ['Exigence FSC', syn.fsc_requis ? (syn.fsc_type_requis_label || syn.fsc_type_requis || 'FSC') : 'Aucune'],
      ['Livraison prévue', date(dos.date_livraison)],
      dos.numero_of && dos.numero_of !== ident ? ['N° d\'OF', dos.numero_of] : null,
      dos.description ? ['Désignation', dos.description] : null,
    ]) : '';

    var ruptures = syn.ruptures || [];
    var blocRuptures = ruptures.length ? encartRuptures(ruptures)
      : '<div class="ras">Aucune rupture relevée dans la chaîne enregistrée.</div>';
    var tronque = syn.tronque
      ? '<div class="ruptures"><ul><li>Résultat tronqué : seules les premières branches figurent dans ce document.</li></ul></div>' : '';

    var corps;
    if(estDossier){
      corps = corpsBranche(ch, ctx);
    }else{
      var branches = ch.dossiers || [];
      corps = contexteRacine(ch, ctx) + branches.map(function(b){
        var d = b.dossier || {};
        var ref = (b.racine && b.racine.id) || d.reference || '—';
        var bs = b.synthese || {};
        var meta2 = [d.client, d.machine_nom,
          bs.fsc_requis ? ('FSC exigé : ' + (bs.fsc_type_requis_label || bs.fsc_type_requis || 'oui')) : null]
          .filter(Boolean).join(' · ');
        return '<div class="branche"><h2>Dossier ' + esc(ref) + (meta2 ? '<span class="meta">' + esc(meta2) + '</span>' : '') + '</h2>'
          + synthese(bs) + encartRuptures(bs.ruptures) + corpsBranche(b, ctx) + '</div>';
      }).join('');
    }

    var legende = '<div class="legende">'
      + (ctx.reconstitue ? '<p><span class="tag">R</span> Lien reconstitué : déduit automatiquement (rapprochement par date ou par référence), et non saisi. À confirmer avant de l\'opposer à un tiers.</p>' : '')
      + '<p>Ce document reproduit la chaîne enregistrée dans MySifa à la date d\'édition. Il ne contient aucune donnée qui ne figure pas à l\'écran du traceur.</p>'
      + '</div>';

    var titreDoc = 'Traçabilité ' + ident;
    var pied = titreDoc + ' · édité le ' + (meta.editeLe || '');

    return '<!doctype html><html lang="fr"><head><meta charset="utf-8">'
      + '<title>' + esc(titreDoc) + '</title><style>' + feuille(pied) + '</style></head><body>'
      + '<div class="barre"><button type="button" onclick="window.print()">Imprimer / Enregistrer en PDF</button>'
      + '<span class="muted">Dans la fenêtre d\'impression, choisir « Enregistrer au format PDF » comme imprimante.</span></div>'
      + '<div class="page">'
      + '<header class="entete"><div><div class="doc-t">Fiche de traçabilité</div>'
      + '<h1>' + esc(ident) + '<span class="type">' + esc(typeLbl) + '</span></h1></div>'
      + '<div class="edition">Édité le ' + esc(meta.editeLe || '') + (meta.editePar ? '<br>par ' + esc(meta.editePar) : '') + '</div></header>'
      + infos
      + synthese(syn)
      + blocRuptures
      + tronque
      + corps
      + legende
      + '</div></body></html>';
  }

  function ecrire(win, chaine, meta){
    win.document.open();
    win.document.write(html(chaine, meta));
    win.document.close();
    win.focus();
    setTimeout(function(){ try { win.print(); } catch(e){} }, 400);
  }

  window.MySifaTraceurPdf = { ecrire: ecrire, html: html };
})();
