/*
 * MySifa — MyAO › Prospects fournisseurs : cœur de la section.
 *
 * Section montée par la page /ao (ao_page.py) quand S.section === 'prospects'.
 * État propre (P), jamais mêlé à S. Utilise les utilitaires de la page :
 * api(), escHtml(), escAttr(), icon(), showToast(), goToAoSection().
 *
 * Fichiers de la section (chargés dans cet ordre) :
 *   mysifa_carte_monde.js          carte du monde maison
 *   mysifa_ao_prospects.js         ce fichier : état, filtres, liste, carte, adresse
 *   mysifa_ao_prospects_fenetres.js  recherche IA, brouillons, formulaires, email, domaines
 * Les modules se partagent l'espace window.MyAOProspects (noté PR).
 *
 * Mise en page façon site marchand : facettes à gauche, vignettes au centre,
 * carte à droite ; la fiche s'ouvre en panneau par-dessus la carte.
 *
 * Adresse (url-etat.md) : PR.adresse.etat() / aller(), appelés par
 * static/ao_url.js. Clés : domaine (multiple, seulement quand un domaine est
 * masqué), pays, confiance, statut (multiples), zone (ouest,sud,est,nord),
 * tri, prospect ; fenêtres déclarées par le module des fenêtres.
 * Hors adresse : recherche texte, survol, confirmations.
 */
(function () {
  'use strict';
  if (window.MyAOProspects) return;

  const P = {
    charge: false, pret: null,
    liste: [], domaines: [], statuts: [], confiances: [], langues: [], brouillons: [],
    f: { masques: new Set(), pays: new Set(), confiance: new Set(), statut: new Set(), q: '', zone: null, favoris: false, relance: false },
    tri: 'nom',
    sens: 'asc',         // le tableau trie aussi à rebours (clic sur l'en-tête)
    vue: 'carte',        // carte, kanban (lot 2), tableau (lot 5) — modules de vues
    typesEchange: [],
    sel: null,
    fen: null,           // fenêtre ouverte {type, id} (module fenêtres)
    carte: null,
    cadree: false,       // la carte a été cadrée sur les points au premier rendu
    zoneProposee: false, // la carte a bougé : « Rechercher dans cette zone »
    selection: new Set(),  // prospects cochés (comparateur, actions groupées) — hors adresse
  };

  // ── Utilitaires partagés ───────────────────────────────────────────
  const $ = id => document.getElementById(id);
  const esc = s => escHtml(s == null ? '' : s);
  const domaine = code => P.domaines.find(d => d.code === code) || { code, libelle: code || 'Sans domaine', couleur: '' };
  const couleurSure = c => (/^#[0-9a-fA-F]{6}$/.test(c || '') ? c : 'var(--muted)');
  const lib = (liste, code) => { const x = liste.find(e => e.code === code); return x ? x.libelle : (code || ''); };
  const urlSure = u => (/^https?:\/\//i.test(String(u || '')) ? String(u) : '');
  const parId = id => P.liste.find(p => String(p.id) === String(id)) || null;
  const initiale = nom => (String(nom || '?').replace(/^[^A-Za-z0-9À-ÿ]+/, '').charAt(0) || '?').toUpperCase();
  const dateFr = s => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || ''); return m ? m[3] + '/' + m[2] + '/' + m[1] : ''; };
  const aujourdhui = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
  const aRelancer = p => !!(p.relance_le && p.relance_le <= aujourdhui());
  const relanceEnRetard = p => !!(p.relance_le && p.relance_le < aujourdhui());

  // Logo servi par MySifa (récupéré sur le site ou envoyé à la main) ; aucune
  // requête n'est faite pour une fiche qui n'en a pas : l'initiale reste.
  const urlLogo = p => (p && p.logo_fichier ? '/api/ao/prospects/' + encodeURIComponent(p.id) + '/logo?v=' + encodeURIComponent(p.logo_le || '') : '');
  const pastilleLogo = (p, cls) => {
    const u = urlLogo(p);
    return '<div class="pr-vg-ico' + (u ? ' a-logo' : '') + (cls ? ' ' + cls : '') + '" style="--pr-c:' + couleurSure(domaine(p.domaine_code).couleur) + '">' +
      (u ? '<img alt="" loading="lazy" src="' + escAttr(u) + '">' : '<span>' + esc(initiale(p.nom)) + '</span>') + '</div>';
  };
  const PR = window.MyAOProspects = { urlLogo, pastilleLogo, P, $, esc, domaine, couleurSure, lib, urlSure, parId, dateFr, initiale, aujourdhui, aRelancer, relanceEnRetard, vues: {} };

  async function charger() {
    const d = await api('/api/ao/prospects');
    P.liste = d.prospects || [];
    P.domaines = d.domaines || [];
    P.statuts = d.statuts || [];
    P.confiances = d.confiances || [];
    P.langues = d.langues || [];
    P.typesEchange = d.types_echange || [];
    P.objectifsEmail = d.objectifs_email || [];
    P.brouillons = d.brouillons || [];
    P.lot = d.lot || null;
    P.charge = true;
    suivreLot();
  }
  function assurerCharge() {
    if (!P.pret) P.pret = charger().catch(e => { P.pret = null; throw e; });
    return P.pret;
  }
  async function recharger() { P.pret = charger(); await P.pret; rendreTout(); }

  // ── Filtres ────────────────────────────────────────────────────────
  // `sauf` : la facette dont on calcule les compteurs ne se filtre pas
  // elle-même (compteurs « si je cochais aussi celle-ci »).
  function passe(p, sauf) {
    const f = P.f;
    if (sauf !== 'domaine' && f.masques.has(p.domaine_code || '')) return false;
    if (sauf !== 'pays' && f.pays.size && !f.pays.has(p.pays || '')) return false;
    if (sauf !== 'confiance' && f.confiance.size && !f.confiance.has(p.confiance)) return false;
    if (sauf !== 'statut' && f.statut.size && !f.statut.has(p.statut)) return false;
    if (sauf !== 'favoris' && f.favoris && !p.favori) return false;
    if (sauf !== 'relance' && f.relance && !aRelancer(p)) return false;
    if (sauf !== 'zone' && f.zone) {
      const [o, s, e, n] = f.zone;
      if (p.lat == null || p.lon == null || p.lat < s || p.lat > n || p.lon < o || p.lon > e) return false;
    }
    const q = f.q.trim().toLowerCase();
    if (q) {
      const texte = [p.nom, p.groupe, p.pays, p.ville, p.activite, p.pertinence_sifa, domaine(p.domaine_code).libelle,
        (p.catalogue || []).join(' '), (p.entites_liees || []).join(' '), (p.certifications || []).join(' ')].join(' ').toLowerCase();
      if (!q.split(/\s+/).every(m => texte.includes(m))) return false;
    }
    return true;
  }
  const COMPARER = {
    nom: (a, b) => a.nom.localeCompare(b.nom, 'fr', { sensitivity: 'base' }),
    pays: (a, b) => (a.pays || '').localeCompare(b.pays || '', 'fr') || COMPARER.nom(a, b),
    date: (a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')) || COMPARER.nom(a, b),
    // Colonnes du tableau.
    ville: (a, b) => (a.ville || '').localeCompare(b.ville || '', 'fr') || COMPARER.nom(a, b),
    domaine: (a, b) => domaine(a.domaine_code).libelle.localeCompare(domaine(b.domaine_code).libelle, 'fr') || COMPARER.nom(a, b),
    confiance: (a, b) => rang(P.confiances, a.confiance) - rang(P.confiances, b.confiance) || COMPARER.nom(a, b),
    etape: (a, b) => rang(P.statuts, a.statut) - rang(P.statuts, b.statut) || COMPARER.nom(a, b),
    relance: (a, b) => String(a.relance_le || '9999').localeCompare(String(b.relance_le || '9999')) || COMPARER.nom(a, b),
    echanges: (a, b) => (b.nb_echanges || 0) - (a.nb_echanges || 0) || COMPARER.nom(a, b),
  };
  function rang(liste, code) { const i = liste.findIndex(x => x.code === code); return i < 0 ? 999 : i; }
  function visibles() {
    const l = P.liste.filter(p => passe(p)).sort(COMPARER[P.tri] || COMPARER.nom);
    return P.sens === 'desc' ? l.reverse() : l;
  }
  function compter(sauf, cle) {
    const n = {};
    P.liste.forEach(p => { if (passe(p, sauf)) { const k = cle(p); n[k] = (n[k] || 0) + 1; } });
    return n;
  }
  function filtreActif() {
    const f = P.f;
    return f.masques.size || f.pays.size || f.confiance.size || f.statut.size || f.zone || f.q.trim() || f.favoris || f.relance;
  }
  function effacerTout() {
    P.f = { masques: new Set(), pays: new Set(), confiance: new Set(), statut: new Set(), q: '', zone: null, favoris: false, relance: false };
    if ($('pr-q')) $('pr-q').value = '';
    P.zoneProposee = false;
    rendreResultats(); rendreFacettes();
  }

  // ── Montage de la section ──────────────────────────────────────────
  function monter(zone) {
    zone.innerHTML =
      '<div class="pr-page">' +
      '<div class="page-hdr pr-hdr"><div><h1>Prospects fournisseurs</h1><div class="pr-sous" id="pr-sous"></div></div>' +
      '<form class="pr-ia" id="pr-ia-form" autocomplete="off">' +
      '<input id="pr-ia-nom" type="text" maxlength="400" placeholder="Décrire ce qu\'on cherche : « complexeurs thermiques en Inde certifiés FSC »" aria-label="Recherche en langage naturel">' +
      '<button type="submit" class="btn btn-accent btn-sm">Chercher</button>' +
      '<button type="button" class="pr-btn" id="pr-ia-ajout" title="Chercher cette société sur le web et proposer une fiche">' + icon('plus', 14) + 'Société</button></form>' +
      '<div class="pr-hdr-actions" id="pr-hdr-actions">' +
      '<button type="button" class="pr-btn" id="pr-btn-import">' + icon('download', 14) + 'Importer une plaquette</button>' +
      '<button type="button" class="pr-btn" id="pr-btn-completer">' + icon('activity', 14) + 'Compléter les fiches</button>' +
      '<button type="button" class="pr-btn" id="pr-btn-scorer">' + icon('activity', 14) + 'Scorer</button>' +
      '<button type="button" class="pr-btn" id="pr-btn-logos">' + icon('download', 14) + 'Récupérer les logos</button>' +
      '<button type="button" class="pr-btn" id="pr-btn-manuel">' + icon('plus', 14) + 'Ajout manuel</button>' +
      '<button type="button" class="pr-btn" id="pr-btn-domaines">' + icon('tag', 14) + 'Domaines</button>' +
      '<button type="button" class="pr-btn" id="pr-btn-etapes">' + icon('clipboard', 14) + 'Étapes</button></div></div>' +
      '<div id="pr-reponse" class="pr-reponse" hidden></div>' +
      '<div id="pr-brouillons" class="pr-brouillons"></div>' +
      '<div class="pr-barre"><div class="pr-barre-g"><span class="pr-nb" id="pr-nb"></span><div id="pr-pastilles" class="pr-pastilles"></div></div>' +
      '<div class="pr-barre-d" id="pr-barre-d"><button type="button" class="pr-btn pr-mobile" id="pr-mob-filtres">Filtres</button>' +
      '<button type="button" class="pr-btn pr-mobile" id="pr-mob-carte">' + icon('globe', 14) + 'Carte</button>' +
      '<div class="pr-vues" id="pr-vues" role="group" aria-label="Affichage"></div>' +
      '<label class="pr-tri-lab" for="pr-tri">Trier</label><select id="pr-tri" class="pr-tri"></select></div></div>' +
      '<div class="pr-corps" id="pr-corps">' +
      '<aside class="pr-facettes" id="pr-facettes" aria-label="Filtres">' +
      '<input id="pr-q" type="search" placeholder="Rechercher (nom, ville, produit…)" aria-label="Rechercher un prospect">' +
      '<div id="pr-facettes-corps"></div></aside>' +
      '<section class="pr-resultats" aria-label="Prospects"><div id="pr-liste" class="pr-vignettes" role="list"></div></section>' +
      '<div class="pr-carte-col"><div class="pr-carte" id="pr-carte"></div>' +
      '<button type="button" class="pr-zone" id="pr-zone" hidden>' + icon('grid', 14) + 'Rechercher dans cette zone</button>' +
      '</div>' +
      '<section class="pr-autre-vue" id="pr-autre-vue" hidden></section>' +
      '</div><div class="pr-panneau" id="pr-fiche" hidden></div>' +
      '<div class="pr-selbar" id="pr-selbar" hidden></div></div>';

    if (P.carte) P.carte.detruire();
    P.cadree = false;
    P.carte = MySifaCarteMonde.creer($('pr-carte'), {
      couleur: p => couleurSure(domaine(p.domaine_code).couleur),
      titre: p => p.nom + (p.ville ? ' · ' + p.ville : ''),
      surPoint: p => ouvrir(p.id, true),
      surGroupe: l => { ouvrir(l[0].id, false); showToast(l.length + ' prospects au même endroit : voir la liste.', 'info'); },
      surSurvol: id => surligner(id),
      image: p => urlLogo(p),
      surDeplacement: () => { if (!P.zoneProposee) { P.zoneProposee = true; const b = $('pr-zone'); if (b) b.hidden = false; } },
    });

    $('pr-ia-form').addEventListener('submit', e => { e.preventDefault(); interpreter($('pr-ia-nom').value); });
    $('pr-ia-ajout').onclick = () => PR.lancerRecherche($('pr-ia-nom').value);
    $('pr-btn-manuel').onclick = () => PR.ouvrirFenetre('nouveau', 'manuel');
    $('pr-btn-import').onclick = () => PR.ouvrirFenetre('importer', 'documents');
    $('pr-btn-completer').onclick = lancerComplement;
    $('pr-btn-scorer').onclick = lancerScores;
    $('pr-btn-logos').onclick = lancerLogos;
    $('pr-btn-domaines').onclick = () => PR.ouvrirFenetre('domaines', 'reglages');
    $('pr-btn-etapes').onclick = () => PR.ouvrirFenetre('statuts', 'reglages');
    $('pr-zone').onclick = () => {
      P.f.zone = P.carte.emprise();
      P.zoneProposee = false; $('pr-zone').hidden = true;
      rendreResultats(false); rendreFacettes();
    };
    const q = $('pr-q');
    q.value = P.f.q;
    q.addEventListener('input', () => { P.f.q = q.value; rendreResultats(); rendreFacettes(); });
    q.addEventListener('keydown', e => { if (e.key === 'Escape') { q.value = ''; P.f.q = ''; rendreResultats(); rendreFacettes(); } });
    $('pr-tri').onchange = e => { P.tri = COMPARER[e.target.value] ? e.target.value : 'nom'; P.sens = 'asc'; rendreResultats(false); };
    // Téléphone : filtres et carte se replient pour laisser la liste en haut.
    $('pr-mob-filtres').onclick = () => { $('pr-corps').classList.toggle('filtres-ouverts'); $('pr-mob-filtres').classList.toggle('actif'); };
    $('pr-mob-carte').onclick = () => { $('pr-corps').classList.toggle('carte-ouverte'); $('pr-mob-carte').classList.toggle('actif'); };

    if (!P.charge) {
      $('pr-liste').innerHTML = squelettes(8);
      assurerCharge().then(rendreTout).catch(e => {
        if (e && e.status === 401) { redirectToLogin(); return; }
        $('pr-liste').innerHTML = '<div class="pr-vide">Erreur de chargement : ' + esc(e.message) + '</div>';
      });
    } else rendreTout();
    (PR.surMontage || []).forEach(fn => fn());
  }
  const monte = () => !!$('pr-liste');
  function squelettes(n) {
    let h = '';
    for (let i = 0; i < n; i++) h += '<div class="pr-vg pr-squelette" aria-hidden="true"><div class="pr-vg-ico"></div><div class="pr-vg-corps"><div class="pr-sq-l"></div><div class="pr-sq-l court"></div></div></div>';
    return h;
  }

  function rendreTout() {
    if (!monte()) return;
    rendreFacettes(); rendreBrouillons(); rendreResultats(true); rendreFiche();
  }

  // ── Facettes (compteurs recalculés selon les autres filtres) ───────
  function rendreFacettes() {
    if (!monte()) return;
    const nd = compter('domaine', p => p.domaine_code || '');
    const np = compter('pays', p => p.pays || '');
    const nc = compter('confiance', p => p.confiance);
    const ns = compter('statut', p => p.statut);
    const chip = (groupe, code, libelle, n, actif, pt) =>
      '<button type="button" class="pr-chip' + (actif ? '' : ' off') + (n ? '' : ' vide') + '" data-g="' + groupe + '" data-code="' + escAttr(code) +
      '" aria-pressed="' + actif + '">' + (pt ? '<span class="pr-pt" style="background:' + pt + '"></span>' : '') +
      esc(libelle) + ' <span class="pr-chip-nb">' + (n || 0) + '</span></button>';
    const pays = [...new Set(P.liste.map(p => p.pays).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'fr'));
    const nfav = compter('favoris', p => (p.favori ? 1 : 0))[1] || 0;
    const nrel = compter('relance', p => (aRelancer(p) ? 1 : 0))[1] || 0;
    let h = '<div class="pr-lab">Suivi</div><div class="pr-chips">' +
      '<button type="button" class="pr-chip' + (P.f.favoris ? ' on' : '') + (nfav ? '' : ' vide') + '" data-bascule="favoris" aria-pressed="' + P.f.favoris + '">' + PR.svgEtoile(!!P.f.favoris) + 'Mes favoris <span class="pr-chip-nb">' + nfav + '</span></button>' +
      '<button type="button" class="pr-chip' + (P.f.relance ? ' on' : '') + (nrel ? '' : ' vide') + '" data-bascule="relance" aria-pressed="' + P.f.relance + '">À relancer <span class="pr-chip-nb">' + nrel + '</span></button></div>' +
      '<div class="pr-lab">Domaine</div><div class="pr-chips">' +
      P.domaines.filter(d => d.actif || nd[d.code]).map(d => chip('domaine', d.code, d.libelle, nd[d.code], !P.f.masques.has(d.code), couleurSure(d.couleur))).join('') + '</div>' +
      '<div class="pr-lab">Confiance</div><div class="pr-chips">' +
      P.confiances.map(c => chip('confiance', c.code, c.libelle.replace(/^Confiance /, ''), nc[c.code], !P.f.confiance.size || P.f.confiance.has(c.code))).join('') + '</div>' +
      '<div class="pr-lab">Statut</div><div class="pr-chips">' +
      P.statuts.filter(c => c.actif || ns[c.code]).map(c => chip('statut', c.code, c.libelle, ns[c.code], !P.f.statut.size || P.f.statut.has(c.code))).join('') + '</div>' +
      '<div class="pr-lab">Pays</div><div class="pr-pays-liste">' +
      pays.map(x => '<label class="pr-pays' + (np[x] ? '' : ' vide') + '"><input type="checkbox" data-pays="' + escAttr(x) + '"' + (P.f.pays.has(x) ? ' checked' : '') + '>' +
        '<span>' + esc(x) + '</span><span class="pr-chip-nb">' + (np[x] || 0) + '</span></label>').join('') + '</div>';
    $('pr-facettes-corps').innerHTML = h;
    $('pr-facettes-corps').querySelectorAll('[data-bascule]').forEach(b => {
      b.onclick = () => { const k = b.dataset.bascule; P.f[k] = !P.f[k]; rendreResultats(); rendreFacettes(); };
    });
    $('pr-facettes-corps').querySelectorAll('.pr-chip[data-g]').forEach(b => {
      b.onclick = () => {
        const g = b.dataset.g, c = b.dataset.code;
        if (g === 'domaine') { if (P.f.masques.has(c)) P.f.masques.delete(c); else P.f.masques.add(c); }
        else basculer(P.f[g], c);
        rendreResultats(); rendreFacettes();
      };
    });
    $('pr-facettes-corps').querySelectorAll('input[data-pays]').forEach(i => {
      i.onchange = () => { basculer(P.f.pays, i.dataset.pays); rendreResultats(); rendreFacettes(); };
    });
    const tris = [['nom', 'Nom'], ['pays', 'Pays'], ['date', 'Ajout récent'], ...(PR.trisEnPlus || [])];
    if (!tris.some(t => t[0] === P.tri)) tris.push([P.tri, 'Colonne du tableau']);
    $('pr-tri').innerHTML = tris.map(([v, l]) => '<option value="' + v + '"' + (v === P.tri ? ' selected' : '') + '>' + esc(l) + '</option>').join('');
    rendreVues();
    const nbPays = pays.length;
    $('pr-sous').textContent = P.liste.length + ' fiche' + (P.liste.length > 1 ? 's' : '') + ' · ' + nbPays + ' pays';
  }
  // Une facette à valeurs multiples : vide = tout.
  function basculer(ens, v) { if (ens.has(v)) ens.delete(v); else ens.add(v); }

  // ── Pastilles des filtres actifs ───────────────────────────────────
  function rendrePastilles() {
    const z = $('pr-pastilles');
    if (!z) return;
    const pa = [];
    // Peu de domaines retenus : on les nomme (« Complexe adhésif ») plutôt que
    // d'aligner tous ceux qui sont masqués.
    const retenus = P.domaines.filter(d => !P.f.masques.has(d.code));
    if (P.f.masques.size > retenus.length) retenus.forEach(d => pa.push(['domaine+', d.code, d.libelle]));
    else P.f.masques.forEach(c => pa.push(['domaine', c, 'Sans ' + domaine(c).libelle.toLowerCase()]));
    P.f.pays.forEach(c => pa.push(['pays', c, c]));
    P.f.confiance.forEach(c => pa.push(['confiance', c, lib(P.confiances, c)]));
    P.f.statut.forEach(c => pa.push(['statut', c, lib(P.statuts, c)]));
    if (P.f.zone) pa.push(['zone', '', 'Zone de la carte']);
    if (P.f.favoris) pa.push(['favoris', '', 'Mes favoris']);
    if (P.f.relance) pa.push(['relance', '', 'À relancer']);
    if (P.f.q.trim()) pa.push(['q', '', '« ' + P.f.q.trim() + ' »']);
    (PR.pastillesEnPlus || []).forEach(fn => fn(pa));
    z.innerHTML = pa.map(([g, c, l]) => '<button type="button" class="pr-pastille" data-g="' + g + '" data-code="' + escAttr(c) +
      '" title="Retirer ce filtre">' + esc(l) + '<span aria-hidden="true">×</span></button>').join('') +
      (pa.length > 1 ? '<button type="button" class="pr-lien" id="pr-tout-effacer">Tout effacer</button>' : '');
    z.querySelectorAll('.pr-pastille').forEach(b => {
      b.onclick = () => {
        const g = b.dataset.g, c = b.dataset.code;
        if (g === 'domaine') P.f.masques.delete(c);
        else if (g === 'domaine+') { if (P.domaines.filter(d => !P.f.masques.has(d.code)).length <= 1) P.f.masques.clear(); else P.f.masques.add(c); }
        else if (g === 'zone') P.f.zone = null;
        else if (g === 'favoris' || g === 'relance') P.f[g] = false;
        else if (g === 'q') { P.f.q = ''; if ($('pr-q')) $('pr-q').value = ''; }
        else if (P.f[g] instanceof Set) P.f[g].delete(c);
        else if (PR.retirerPastille) PR.retirerPastille(g, c);
        rendreResultats(); rendreFacettes();
      };
    });
    if ($('pr-tout-effacer')) $('pr-tout-effacer').onclick = effacerTout;
  }

  // Brouillons IA en attente (recherche, import, complément) et avancement
  // d'un complément en masse.
  function rendreBrouillons() {
    const z = $('pr-brouillons');
    if (!z) return;
    const actifs = P.brouillons.filter(x => ['en_cours', 'pret', 'erreur'].includes(x.statut));
    const seuls = actifs.filter(x => !x.lot_id || x.statut === 'pret');
    const prets = actifs.filter(x => x.statut === 'pret');
    const libelle = x => (x.type === 'import' ? 'Import · ' : x.type === 'complement' ? 'Complément · ' : '') + x.requete;
    const etat = x => (x.statut === 'en_cours' ? 'en cours' : x.statut === 'pret' ? 'à valider' : 'échec');
    let h = '';
    if (P.lot) {
      const l = P.lot, pc = l.total ? Math.round(100 * l.faits / l.total) : 0;
      h += '<div class="pr-lot"><span class="pr-lot-t">' + esc(l.libelle || 'Traitement IA') + ' · ' + l.faits + ' / ' + l.total + (l.erreurs ? ' · ' + l.erreurs + ' échec' + (l.erreurs > 1 ? 's' : '') : '') +
        (l.statut === 'en_cours' ? '' : ' · ' + esc(l.statut === 'termine' ? 'terminé' : l.statut === 'annule' ? 'annulé' : 'interrompu')) + '</span>' +
        '<span class="pr-lot-barre"><span style="width:' + pc + '%"></span></span>' +
        (l.statut === 'en_cours' ? '<button type="button" class="pr-lien" id="pr-lot-annuler">Arrêter</button>' : '') + '</div>';
    }
    if (prets.length > 1) h += '<button type="button" class="pr-brouillon pr-b-pret" id="pr-valider-serie">' + prets.length + ' fiches à valider</button>';
    const pastilles = (prets.length > 1 ? seuls.filter(x => x.statut !== 'pret') : seuls).slice(0, 8);
    h += pastilles.map(x => '<button type="button" class="pr-brouillon pr-b-' + escAttr(x.statut) + '" data-id="' + escAttr(x.id) + '">' +
      esc(libelle(x)) + ' · ' + esc(etat(x)) + '</button>').join('');
    z.innerHTML = h ? '<span class="pr-lab-inline">IA</span>' + h : '';
    z.querySelectorAll('.pr-brouillon[data-id]').forEach(el => { el.onclick = () => PR.ouvrirFenetre('brouillon', el.dataset.id); });
    if ($('pr-valider-serie')) $('pr-valider-serie').onclick = () => PR.ouvrirFenetre('brouillon', prets[prets.length - 1].id);
    if ($('pr-lot-annuler')) $('pr-lot-annuler').onclick = async () => {
      try { P.lot = await api('/api/ao/prospects/lots/' + P.lot.id + '/annuler', { method: 'POST' }); rendreBrouillons(); }
      catch (e) { showToast(e.message, 'danger'); }
    };
  }
  // Prochain brouillon prêt (validation en série), ou null.
  PR.brouillonSuivant = sauf => {
    const l = P.brouillons.filter(x => x.statut === 'pret' && String(x.id) !== String(sauf));
    return l.length ? l[l.length - 1] : null;
  };

  // ── Recherche en langage naturel ───────────────────────────────────
  // La phrase devient des filtres (pastilles effaçables). Sans résultat,
  // la page propose de chercher de nouvelles sociétés sur le web.
  async function interpreter(texte) {
    texte = String(texte || '').trim();
    if (texte.length < 2) { showToast('Décrire ce qu\'on cherche, ou saisir un nom de société.', 'danger'); return; }
    const z = $('pr-reponse');
    z.hidden = false;
    z.innerHTML = '<span class="pr-roue pr-roue-p"></span>Lecture de la demande…';
    let f;
    try { f = await api('/api/ao/prospects/interpreter', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ texte }) }); }
    catch (e) { z.hidden = true; showToast(e.message, 'danger'); return; }
    const codes = P.domaines.map(d => d.code);
    P.f.masques = new Set((f.domaines || []).length ? codes.filter(c => !f.domaines.includes(c)) : []);
    P.f.pays = new Set(f.pays || []);
    P.f.confiance = new Set(f.confiance || []);
    P.f.statut = new Set(f.statut || []);
    P.f.zone = null;
    P.f.q = (f.mots || []).join(' ');
    if ($('pr-q')) $('pr-q').value = P.f.q;
    rendreResultats(true); rendreFacettes();
    const n = visibles().length;
    const connue = f.societe && P.liste.some(p => p.nom.toLowerCase().includes(f.societe.toLowerCase()));
    let h = '<span>' + (n ? n + ' prospect' + (n > 1 ? 's' : '') + ' pour « ' + esc(texte) + ' »' : 'Aucun prospect ne correspond à « ' + esc(texte) + ' ».') +
      (f.source === 'local' ? ' <small>(lecture simple, sans IA)</small>' : '') + '</span>';
    if (f.societe && !connue) h += '<button type="button" class="pr-btn" id="pr-rep-ajout">' + icon('plus', 14) + 'Ajouter « ' + esc(f.societe) + ' »</button>';
    if (!n) h += '<button type="button" class="pr-btn pr-btn-accent" id="pr-rep-web">' + icon('activity', 14) + 'Chercher de nouvelles sociétés sur le web</button>';
    h += '<button type="button" class="pr-lien" id="pr-rep-x">Fermer</button>';
    z.innerHTML = h;
    if ($('pr-rep-ajout')) $('pr-rep-ajout').onclick = () => PR.lancerRecherche(f.societe);
    if ($('pr-rep-web')) $('pr-rep-web').onclick = () => decouvrir(texte);
    $('pr-rep-x').onclick = () => { z.hidden = true; };
  }
  async function decouvrir(texte) {
    try {
      const r = await api('/api/ao/prospects/decouvrir', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ texte }) });
      P.brouillons.unshift({ id: r.id, requete: texte, statut: 'en_cours', type: 'decouverte' });
      rendreBrouillons();
      $('pr-reponse').hidden = true;
      PR.ouvrirFenetre('brouillon', r.id);
    } catch (e) { showToast(e.message, 'danger'); }
  }

  // ── Logos : rattrapage des fiches qui n'en ont pas ────────────────
  async function lancerLogos() {
    try {
      P.lot = await api('/api/ao/prospects/logos', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      rendreBrouillons(); suivreLot();
      showToast('Récupération des logos lancée (' + P.lot.total + ' fiche' + (P.lot.total > 1 ? 's' : '') + ').', 'success');
    } catch (e) { showToast(e.message, 'danger'); }
  }

  // ── Score de pertinence ────────────────────────────────────────────
  async function lancerScores() {
    if (!confirm('Calculer le score de pertinence des ' + P.liste.length + ' prospects ? Il s\'appuie sur les matières de MyStock et le carnet fournisseurs.')) return;
    try {
      P.lot = await api('/api/ao/prospects/scorer', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      rendreBrouillons(); suivreLot();
      showToast('Calcul des scores lancé.', 'success');
    } catch (e) { showToast(e.message, 'danger'); }
  }
  PR.trisEnPlus = [['score', 'Score SIFA']];
  COMPARER.score = (a, b) => (b.score == null ? -1 : b.score) - (a.score == null ? -1 : a.score) || COMPARER.nom(a, b);
  PR.badgeScore = p => (p.score == null ? '' : '<span class="pr-score pr-score-' + (p.score >= 75 ? 'haut' : p.score >= 45 ? 'moyen' : 'bas') +
    '" title="Score de pertinence">' + p.score + '</span>');

  // ── Complément en masse ────────────────────────────────────────────
  async function lancerComplement() {
    const n = P.liste.filter(p => incomplete(p)).length;
    if (!n) { showToast('Toutes les fiches ont catalogue, contacts, certifications et sources.', 'info'); return; }
    if (!confirm('Compléter ' + Math.min(n, 50) + ' fiche(s) incomplète(s) par l\'IA ? Chaque résultat arrivera en brouillon à valider.')) return;
    try {
      P.lot = await api('/api/ao/prospects/enrichir', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      rendreBrouillons(); suivreLot();
      showToast('Complément lancé.', 'success');
    } catch (e) { showToast(e.message, 'danger'); }
  }
  const incomplete = p => { const c = p.contacts || {}; return !(p.catalogue || []).length || !((c.emails || []).length || (c.telephones || []).length || (c.personnes || []).length) || !(p.certifications || []).length || !(p.sources || []).length; };
  PR.incomplete = incomplete;
  PR.rechargerBrouillons = () => { rendreBrouillons(); suivreLot(); };
  let minuteurLot = 0;
  function suivreLot() {
    clearTimeout(minuteurLot);
    if (!P.lot || P.lot.statut !== 'en_cours') return;
    minuteurLot = setTimeout(async () => {
      try {
        const avant = P.lot.faits;
        P.lot = await api('/api/ao/prospects/lots/' + P.lot.id);
        if (P.lot.faits !== avant || P.lot.statut !== 'en_cours') {
          const d = await api('/api/ao/prospects');
          P.brouillons = d.brouillons || [];
          // Un score change les fiches elles-mêmes : liste rechargée.
          if (P.lot.type === 'score' || P.lot.type === 'logos') { P.liste = d.prospects || P.liste; rafraichir(); }
        }
        rendreBrouillons();
      } catch (e) { /* réessai au prochain tour */ }
      suivreLot();
    }, 4000);
  }

  // ── Vignettes ──────────────────────────────────────────────────────
  // Badge d'étape du pipeline ; sa teinte vient du rôle de l'étape, jamais de son code.
  function badgeStatut(code, sansInitial) {
    const st = P.statuts.find(s => s.code === code);
    if (!st || (sansInitial && st.role === 'initial')) return '';
    return '<span class="pr-st pr-st-' + escAttr(st.role || 'etape') + '">' + esc(st.libelle) + '</span>';
  }
  PR.badgeStatut = badgeStatut;

  function vignette(p) {
    const d = domaine(p.domaine_code);
    const statut = badgeStatut(p.statut, true);
    const coche = P.selection.has(p.id);
    return '<article class="pr-vg' + (String(p.id) === String(P.sel) ? ' sel' : '') + (coche ? ' coche' : '') + '" role="listitem" tabindex="0" data-id="' + escAttr(p.id) + '">' +
      '<button type="button" class="pr-coche" data-coche="' + escAttr(p.id) + '" aria-pressed="' + coche + '" title="Sélectionner (comparer, actions groupées)">' +
      (coche ? icon('check', 12) : '') + '</button>' +
      pastilleLogo(p) +
      '<div class="pr-vg-corps"><div class="pr-vg-nom" title="' + escAttr(p.nom) + '">' + PR.badgeScore(p) + esc(p.nom) + '</div>' +
      '<div class="pr-vg-lieu">' + esc([p.ville, p.code_pays || p.pays].filter(Boolean).join(' · ')) + '</div>' +
      '<div class="pr-vg-puces"><span class="pr-puce-d"><span class="pr-pt" style="background:' + couleurSure(d.couleur) + '"></span>' + esc(d.libelle) + '</span>' +
      '<span class="pr-puce-c pr-conf-' + escAttr(p.confiance) + '">' + esc(lib(P.confiances, p.confiance).replace(/^Confiance /, '')) + '</span></div></div>' +
      statut + (PR.decorVignette ? PR.decorVignette(p) : '') + '</article>';
  }
  function rendreResultats(cadrer) {
    if (!monte() || !P.charge) return;
    const v = visibles();
    $('pr-nb').textContent = v.length + ' prospect' + (v.length > 1 ? 's' : '');
    rendrePastilles();
    const L = $('pr-liste');
    if (!v.length) {
      L.innerHTML = '<div class="pr-vide">' + (P.f.q.trim() ? 'Aucun résultat pour « ' + esc(P.f.q.trim()) + ' ».' : 'Aucun prospect pour ces filtres.') +
        (filtreActif() ? ' <button type="button" class="pr-lien" id="pr-vide-effacer">Tout effacer</button>' : '') + '</div>';
      if ($('pr-vide-effacer')) $('pr-vide-effacer').onclick = effacerTout;
    } else {
      L.innerHTML = v.map(vignette).join('');
      L.querySelectorAll('.pr-vg').forEach(el => {
        el.onclick = e => {
          if (e.target.closest('[data-coche]') || (P.selection.size && (e.metaKey || e.ctrlKey || e.shiftKey))) { cocher(el.dataset.id); return; }
          if (PR.clicVignette && PR.clicVignette(e, el.dataset.id)) return;
          ouvrir(el.dataset.id, true);
        };
        el.onkeydown = e => { if (e.key === 'Enter') ouvrir(el.dataset.id, true); };
        el.onmouseenter = () => { if (P.carte) P.carte.survol(el.dataset.id); };
        el.onmouseleave = () => { if (P.carte) P.carte.survol(null); };
        const img = el.querySelector('.pr-vg-ico img');
        if (img) img.onerror = () => { const z = img.parentNode; z.classList.remove('a-logo'); z.innerHTML = '<span>' + esc(initiale(parId(el.dataset.id).nom)) + '</span>'; };
      });
    }
    const autre = P.vue !== 'carte' && PR.vues[P.vue];
    $('pr-corps').classList.toggle('pr-corps-autre', !!autre);
    $('pr-autre-vue').hidden = !autre;
    if (autre) PR.vues[P.vue].rendre($('pr-autre-vue'), v);
    if (P.carte) {
      P.carte.points(v); P.carte.selection(P.sel);
      if ((cadrer || !P.cadree) && v.length && !P.sel) {
        P.cadree = true;
        P.carte.pret.then(() => P.carte.cadrer(v, 0));
      }
    }
    rendreSelection();
    (PR.apresResultats || []).forEach(fn => fn(v));
  }
  // ── Choix de la vue (carte, kanban, tableau) ───────────────────────
  function rendreVues() {
    const z = $('pr-vues');
    if (!z) return;
    const vues = [['carte', 'Carte', 'grid']].concat(Object.keys(PR.vues).map(k => [k, PR.vues[k].libelle, PR.vues[k].icone]));
    z.innerHTML = vues.length < 2 ? '' : vues.map(([k, l, ic]) => '<button type="button" class="pr-btn pr-vue' + (P.vue === k ? ' actif' : '') +
      '" data-vue="' + k + '" aria-pressed="' + (P.vue === k) + '">' + icon(ic, 14) + esc(l) + '</button>').join('');
    z.querySelectorAll('[data-vue]').forEach(b => { b.onclick = () => changerVue(b.dataset.vue); });
  }
  function changerVue(v) {
    P.vue = v === 'carte' || PR.vues[v] ? v : 'carte';
    rendreVues(); rendreResultats();
  }

  // ── Raccourcis clavier ─────────────────────────────────────────────
  //   /        : barre de recherche
  //   ↑ ↓      : vignette ou ligne précédente / suivante ; Entrée ouvre
  //   Échap    : vide la sélection (la fiche et les fenêtres se ferment d'elles-mêmes)
  document.addEventListener('keydown', e => {
    if (!monte() || $('pr-fen') || e.metaKey || e.ctrlKey || e.altKey) return;
    const t = e.target;
    const saisie = t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
    if (e.key === '/' && !saisie) { e.preventDefault(); const b = $('pr-ia-nom'); b.focus(); b.select(); return; }
    if (saisie) return;
    if (e.key === 'Escape' && P.selection.size && (P.sel == null || $('pr-fiche').hidden)) { viderSelection(); return; }
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const items = [...document.querySelectorAll(P.vue === 'tableau' ? '.pr-tab-ligne' : P.vue === 'kanban' ? '.pr-kb-carte' : '.pr-vg[data-id]')];
    if (!items.length) return;
    e.preventDefault();
    const i = items.indexOf(document.activeElement);
    const j = i < 0 ? 0 : Math.max(0, Math.min(items.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)));
    items[j].focus();
    items[j].scrollIntoView({ block: 'nearest' });
    if (P.carte) P.carte.survol(items[j].dataset.id);
  });

  // ── Sélection (comparateur, actions groupées) ──────────────────────
  function cocher(id) {
    const n = Number(id);
    if (P.selection.has(n)) P.selection.delete(n); else P.selection.add(n);
    const el = document.querySelector('.pr-vg[data-id="' + CSS.escape(String(id)) + '"]');
    if (el) {
      el.classList.toggle('coche', P.selection.has(n));
      const b = el.querySelector('[data-coche]');
      b.setAttribute('aria-pressed', String(P.selection.has(n)));
      b.innerHTML = P.selection.has(n) ? icon('check', 12) : '';
    }
    rendreSelection();
  }
  function viderSelection() {
    P.selection.clear();
    document.querySelectorAll('.pr-vg.coche').forEach(el => { el.classList.remove('coche'); el.querySelector('[data-coche]').innerHTML = ''; });
    rendreSelection();
  }
  function rendreSelection() {
    const z = $('pr-selbar');
    if (!z) return;
    // Une fiche supprimée entre-temps quitte la sélection.
    [...P.selection].forEach(id => { if (!parId(id)) P.selection.delete(id); });
    const n = P.selection.size;
    z.hidden = !n;
    document.querySelector('.pr-page')?.classList.toggle('en-selection', n > 0);
    if (!n) { z.innerHTML = ''; return; }
    const actions = [['comparer', 'Comparer', n >= 2 && n <= 3, n > 3 ? '3 prospects au plus' : n < 2 ? 'Cocher 2 ou 3 prospects' : '']]
      .concat((PR.actionsGroupees || []).map(a => [a.cle, a.libelle, true, '']));
    z.innerHTML = '<span class="pr-selbar-n">' + n + ' sélectionné' + (n > 1 ? 's' : '') + '</span>' +
      actions.map(([k, l, ok, aide]) => '<button type="button" class="pr-btn' + (k === 'comparer' ? ' pr-btn-accent' : '') + '" data-action="' + k + '"' +
        (ok ? '' : ' disabled') + (aide ? ' title="' + escAttr(aide) + '"' : '') + '>' + esc(l) + '</button>').join('') +
      (n < visibles().length ? '<button type="button" class="pr-lien" id="pr-selbar-tout">Tout cocher (' + visibles().length + ')</button>' : '') +
      '<button type="button" class="pr-lien" id="pr-selbar-x">Vider</button>';
    z.querySelectorAll('[data-action]').forEach(b => {
      b.onclick = () => {
        const ids = [...P.selection];
        if (b.dataset.action === 'comparer') PR.ouvrirFenetre('comparer', ids.join('_'));
        else (PR.actionsGroupees || []).find(a => a.cle === b.dataset.action).faire(ids);
      };
    });
    $('pr-selbar-x').onclick = viderSelection;
    if ($('pr-selbar-tout')) $('pr-selbar-tout').onclick = () => { visibles().forEach(p => P.selection.add(p.id)); rendreResultats(); };
  }

  function surligner(id) {
    document.querySelectorAll('.pr-vg.survol').forEach(e => e.classList.remove('survol'));
    if (id == null) return;
    const el = document.querySelector('.pr-vg[data-id="' + CSS.escape(String(id)) + '"]');
    if (el) el.classList.add('survol');
  }

  // ── Fiche (panneau sur la carte) ───────────────────────────────────
  function ouvrir(id, voler) {
    const p = parId(id);
    if (!p) return;
    P.sel = p.id;
    rendreFiche();
    document.querySelectorAll('.pr-vg.sel').forEach(e => e.classList.remove('sel'));
    const el = document.querySelector('.pr-vg[data-id="' + CSS.escape(String(p.id)) + '"]');
    if (el) { el.classList.add('sel'); el.scrollIntoView({ block: 'nearest' }); }
    if (P.carte) { P.carte.selection(P.sel); if (voler && p.lat != null) P.carte.centrer(p.lat, p.lon, 6); }
  }
  function fermerFiche() {
    P.sel = null; rendreFiche();
    document.querySelectorAll('.pr-vg.sel').forEach(e => e.classList.remove('sel'));
    if (P.carte) P.carte.selection(null);
  }
  function rendreFiche() {
    const z = $('pr-fiche');
    if (!z) return;
    const p = parId(P.sel);
    if (!p) { z.hidden = true; z.innerHTML = ''; return; }
    z.hidden = false;
    z.innerHTML = PR.ficheHtml(p);
    PR.brancherFiche(p, z);
  }

  function remplacer(p) {
    const i = P.liste.findIndex(x => x.id === p.id);
    if (i >= 0) P.liste[i] = p; else P.liste.push(p);
  }
  function rafraichir() { rendreFacettes(); rendreResultats(); rendreFiche(); }

  async function changerStatut(id, statut) {
    try {
      const p = await api('/api/ao/prospects/' + id + '/statut', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ statut }) });
      remplacer(p); rafraichir();
      showToast('Statut enregistré.', 'success');
      return p;
    } catch (e) { showToast(e.message, 'danger'); rendreFiche(); return null; }
  }

  // ── Adresse (lue et écrite par static/ao_url.js) ───────────────────
  const CLES_FENETRES = {};     // type → clé d'adresse (rempli par le module fenêtres)
  function etat() {
    const params = {};
    let nav = '';
    if (P.charge && P.f.masques.size) params.domaine = P.domaines.map(d => d.code).filter(c => !P.f.masques.has(c));
    if (P.f.pays.size) params.pays = [...P.f.pays];
    if (P.f.confiance.size) params.confiance = [...P.f.confiance];
    if (P.f.statut.size) params.statut = [...P.f.statut];
    if (P.f.zone) params.zone = P.f.zone.join(',');
    if (P.tri !== 'nom') params.tri = P.tri;
    if (P.sens === 'desc') params.sens = 'desc';
    if (P.f.favoris) params.favoris = '1';
    if (P.f.relance) params.relance = '1';
    if (P.vue !== 'carte') { params.vue = P.vue; nav += '/' + P.vue; }
    (PR.etatEnPlus || []).forEach(fn => { nav += fn(params) || ''; });
    if (P.sel != null) { params.prospect = String(P.sel); nav += '/prospect'; }
    if (PR.etatFenetre) nav += PR.etatFenetre(params);
    return { params, nav };
  }

  async function aller(u, complet) {
    P.ouvrant = true;
    try {
      await assurerCharge();
      const codes = P.domaines.map(d => d.code);
      const doms = u.tous('domaine').filter(c => codes.includes(c));
      if (doms.length) P.f.masques = new Set(codes.filter(c => !doms.includes(c)));
      else if (complet) P.f.masques = new Set();
      const multi = (cle, admis) => {
        const v = u.tous(cle).filter(x => x.length <= 80 && (!admis || admis.includes(x)));
        if (v.length) P.f[cle] = new Set(v); else if (complet) P.f[cle] = new Set();
      };
      multi('pays');
      multi('confiance', P.confiances.map(c => c.code));
      multi('statut', P.statuts.map(c => c.code));
      const z = (u.get('zone', '') || '').split(',').map(Number);
      if (z.length === 4 && z.every(isFinite)) P.f.zone = z; else if (complet) P.f.zone = null;
      const t = u.get('tri', null, Object.keys(COMPARER));
      if (t) P.tri = t; else if (complet) P.tri = 'nom';
      const sens = u.get('sens', null, ['asc', 'desc']);
      if (sens) P.sens = sens; else if (complet) P.sens = 'asc';
      ['favoris', 'relance'].forEach(k => { const v = u.get(k, null); if (v) P.f[k] = v === '1'; else if (complet) P.f[k] = false; });
      const vue = u.get('vue', null, ['carte'].concat(Object.keys(PR.vues)));
      if (vue) P.vue = vue; else if (complet) P.vue = 'carte';
      (PR.allerEnPlus || []).forEach(fn => fn(u, complet));
      const pid = u.get('prospect', null);
      P.sel = pid && /^[0-9]+$/.test(pid) && parId(pid) ? Number(pid) : (complet || pid ? null : P.sel);
      rendreTout();
      if (P.sel != null && P.carte) { const p = parId(P.sel); if (p && p.lat != null) P.carte.pret.then(() => P.carte.centrer(p.lat, p.lon, 6)); }
      if (PR.allerFenetre) await PR.allerFenetre(u);
    } finally { P.ouvrant = false; }
  }

  Object.assign(PR, {
    monter, recharger, assurerCharge, rendreTout, rendreFacettes, rendreResultats, rendreBrouillons, rendreFiche,
    ouvrir, fermerFiche, remplacer, rafraichir, changerStatut, visibles, CLES_FENETRES, changerVue, cocher, viderSelection, rendreSelection,
    adresse: { etat, aller, quitter: () => { if (PR.fermerFenetreSiOuverte) PR.fermerFenetreSiOuverte(); } },
  });
})();
