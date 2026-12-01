/* ────────────────────────────────────────────────────────────────────
 * MySifa — Page /prod (standalone) — socle JS
 *
 * Contenu de l'étape 2e :
 *   1. Constantes & helpers globaux (API, isAuthMePath, apiDetailMsg)
 *   2. escHtml / escAttr / api / getYesterday
 *   3. Le state S filtré aux champs MyProd uniquement
 *   4. set / toast / showToast (set sans persistance Expé)
 *   5. Favicon badge + alerts polling + sidebar toggles
 *   6. DOM helper h
 *   7. Icônes SVG (icon, iconEl) + sidebarUserChip
 *   8. Helpers utilitaires (fN, fD, fDSecs, opName, fMin)
 *   9. Rôles (isAdmin, isFabrication, isComptaPlanning, isCommercial,
 *      isSuperAdmin, canViewAllProd, canPlanningNav, canAccessOfTab)
 *  10. ROLE_LABELS, ROLE_BADGE
 *  11. Stub render() — n'affecte pas le placeholder visuel à cette étape
 *
 * Le code est copié littéralement depuis app/web/html.py (lignes 1999-2443
 * principalement) — pas de retraduction manuelle = pas de bug d'inattention.
 *
 * Activation : via le flag PROD_STANDALONE dans .env (par défaut OFF).
 * ──────────────────────────────────────────────────────────────────── */

(function(){
  'use strict';

  // ── 1. Constantes globales ─────────────────────────────────────────
  const API = window.location.origin;

  // À ce stade (étape 2e), on est toujours sur la coquille standalone.
  // INITIAL_APP est fixé à 'prod' — pas de bascule possible via le markup.
  const INITIAL_APP = 'prod';
  const HAS_INITIAL_APP = true;

  function isAuthMePath(p){
    return p === '/api/auth/me' || p.startsWith('/api/auth/me?');
  }

  let authEpoch = 0;

  function apiDetailMsg(detail){
    if(!detail) return '';
    if(typeof detail === 'string') return detail;
    if(Array.isArray(detail)){
      return detail.map(x => {
        if(typeof x === 'string') return x;
        if(x && typeof x === 'object'){
          const loc = Array.isArray(x.loc) ? x.loc.filter(p => p !== 'body').join('.') : '';
          return (loc ? loc + ': ' : '') + (x.msg || x.message || JSON.stringify(x));
        }
        return String(x);
      }).join(' · ');
    }
    if(typeof detail === 'object') return detail.msg || detail.message || JSON.stringify(detail);
    return String(detail);
  }

  // ── 2. Échappement HTML ────────────────────────────────────────────
  function escHtml(s){
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }
  function escAttr(s){
    return escHtml(s).replace(/'/g, '&#39;');
  }

  // ── api : appel fetch wrappé avec gestion 401 + auto-refresh badge ─
  async function api(p, o){
    try{
      const r = await fetch(API + p, {credentials: 'include', ...o});
      if(r.status === 401){
        // Ne pas forcer la déconnexion sur /me : une réponse 401 tardive
        // (requête lancée avant la connexion) écrasait l'état après un
        // login réussi. checkAuth() gère l'absence de session via authEpoch.
        if(!isAuthMePath(p)){
          S.user = null;
          S.app = 'login';
          render();
        }
        return null;
      }
      if(!r.ok){
        const e = await r.json().catch(() => ({}));
        throw new Error(apiDetailMsg(e.detail) || ('Erreur ' + r.status));
      }
      const ct = r.headers.get('content-type') || '';
      let out;
      if(ct.includes('spreadsheet') || ct.includes('octet-stream')) out = await r.blob();
      else out = await r.json();
      if(shouldRefreshAlertsFromApi(p, o)) refreshAlertsBadge().catch(() => {});
      return out;
    }catch(e){
      if(e.message.includes('Failed to fetch')) throw new Error('API non disponible');
      throw e;
    }
  }

  // ── getYesterday : date au format YYYY-MM-DD ────────────────────────
  function getYesterday(){
    const d = new Date();
    d.setDate(d.getDate() - 1);
    const yyyy = d.getFullYear();
    const mm = String(d.getMonth() + 1).padStart(2, '0');
    const dd = String(d.getDate()).padStart(2, '0');
    return yyyy + '-' + mm + '-' + dd;
  }

  // ── 3. State S — filtré aux champs MyProd uniquement ───────────────
  // Pas de champs expe*/compta*/stock*/paie*/msg* (autres pages standalone).
  let S = {
    // Routing / session
    app: HAS_INITIAL_APP ? INITIAL_APP : 'login',
    page: 'production',
    subPage: 'kpis',          // 'kpis' | 'saisies' | 'erreurs'
    user: null,
    sidebarOpen: false,

    // Authentification
    loginSubmitting: false,
    loginError: null,
    portalLoading: null,

    // Filtres (saisies, production, historique)
    filters: {},
    OPS_CONFIG: {},
    fv: {
      operateurs: [],
      dossiers: [],
      dossierSearchQ: '',
      machines: [],
      date_from: getYesterday(),
      date_to: getYesterday(),
    },
    dossierFilterHi: -1,

    // Pagination saisies
    saisiesOffset: 0,
    saisiesLimit: 200,

    // Données chargées depuis les APIs
    historique: null,
    production: null,
    traceabilite: null,
    // ── Traceur (Traçabilité → sous-onglet Traceur) ──────────────
    // `traceurCandidats` non nul et vide = recherche effectuée sans
    // résultat ; null = aucune recherche lancée. La distinction évite
    // d'afficher « aucune correspondance » avant toute recherche.
    tracaSubTab: 'dossiers',
    traceurQ: '',
    traceurLoading: false,
    traceurCandidats: null,
    traceurChaine: null,
    machineStatus: null,
    saisies: null,
    imports: [],
    selImp: null,
    impData: null,
    dossiers: [],

    // Traçabilité
    tracFilters: {ref: '', client: '', machine: '', statut: ''},
    tracSort: {col: null, dir: 'asc'},
    tracShowAttente: false,

    // OF (Ordres de Fabrication)
    ofImports: [],
    ofImportsLoading: false,
    ofImportModal: null,
    ofSearch: '',
    ofPage: 0,
    ofTotal: 0,
    ofSubTab: 'of',
    ofSelected: new Set(),
    ofEditModal: null,

    // Fiches techniques
    fiches: [],
    fichesLoading: false,
    ficheSearch: '',
    fichePage: 0,
    fichesSubTab: 'liste',   // liste | orphelines
    fichesOrphelines: [],
    fichesOrphQ: '',
    ficheTotal: 0,
    ficheSelected: new Set(),
    ficheEditModal: null,

    // Mappings OF en attente / dossiers sans OF (étape 2l)
    pendingOfCount: 0,
    prodEcartsCount: 0,   // écarts de saisie à traiter (pastilles Production / Erreurs)
    prodEcarts: null,
    pendingOfMappings: [],
    pendingOfAmbigus: [],
    pendingOfSansOf: [],
    pendingOfLoading: false,
    dossiersSansOf: [],
    dossiersSansOfRapprochables: 0,
    dossiersSansOfLoading: false,
    relinkRunning: false,

    // Devis / Rentabilité
    devisList: [],
    selDevis: null,
    comparaison: null,
    devisPreview: null,
    // Le fichier déposé reste en mémoire tant que la validation n'est pas
    // faite : c'est lui que « Relire avec l'IA » renvoie au serveur.
    devisFichier: null,
    // Ce à quoi le devis sera lié une fois validé (dossier, ligne planning).
    devisRattachement: null,
    devisLecture: false,
    rentList: null,
    rentSelEntryId: null,
    rentLinksById: {},
    // Sous-onglet actif de Rentabilite. Defaut « dossiers » : le travail
    // principal de la page est de relier les devis, pas de lire des chiffres.
    rentSubTab: 'tableau',
    rentTdbPeriode: 'ouvres7',
    rentTdbMachine: '',
    rentTdbGrain: 'jour',
    rentTdbCourbe: 'marge',
    rentTdbProg: 'combine',
    // Filtre de la file de travail : a_lier | comparables | tous.
    rentFiltre: 'a_lier',
    // Tri de la liste des dossiers : colonne + sens, poses par l'en-tete.
    // Par defaut le debut de production le plus recent — l'ordre dans lequel
    // on rattache les devis.
    rentTri: {champ:'debut', sens:'desc'},
    // Les liaisons sont-elles toutes chargees ? Tant que non, un dossier sans
    // devis est « inconnu », jamais « il en manque un ».
    rentLinksCharges: false,
    // Onglet Devis : « tous » ou « verifier » (ceux que l'agent a marques).
    // Le detail d'un devis n'a plus d'etat : il vit dans une modale posee
    // dans document.body, que render() ne detruit pas.
    rentDevisFiltre: 'tous',
    // Recherche dans les devis importes : client, nom de fichier, date.
    rentDevisQuery: '',
    // Tri du tableau des devis. `defaut` = les douteux en tete, puis les plus
    // recents ; un clic sur un en-tete range sur cette colonne-la, et rien
    // d'autre. Un tri par quantite qui remonterait quand meme les douteux ne
    // serait pas un tri par quantite.
    rentDevisTri: {champ:'defaut', sens:'desc'},
    rentCompById: {},
    rentQuery: '',
    rentTags: [],
    rentOffset: 0,
    rentLimit: 12,

    // UI commune
    importOpen: false,
    selDossier: null,
    toast: null,
    alertsCount: 0,
    msgUnread: 0,
    selectedRows: new Set(),
    sortState: {col: null, asc: true},
    addRowTemplate: null,

    // Contact / support (modal réutilisé sur toutes les pages)
    contactOpen: false,
    contactSubject: '',
    contactMessage: '',
    contactSending: false,
  };
  window.S = S;

  // ── 4. set / toast / showToast ─────────────────────────────────────
  // set() est volontairement simplifié par rapport au monolithe : pas
  // d'appel à expeScheduleSaveLocal (Expé est sur une autre page). Le
  // render() final est un stub à ce stade (étape 2e) — il sera étoffé
  // à l'étape 2f.
  function set(u){
    Object.assign(S, u);
    render();
  }

  // ── Adresse de la page (static/mysifa_url.js, .claude/rules/url-etat.md) ──
  // L'adresse porte tout ce qu'on regarde : page, sous-onglet, filtres, tri,
  // compte-rendu ou dossier ouvert. Elle se recalcule à chaque render() :
  // aucun gestionnaire de clic n'a à y penser. Changer de page, de
  // sous-onglet ou ouvrir un objet empile une entrée d'historique ; un
  // filtre ou un tri la remplace.
  var _PROD_SUB_TABS=['kpis','saisies','erreurs','retour','reunions'];
  var _PROD_PAGES=['menu','production','suivi','historique','saisies','import','rentabilite','dossiers','traceabilite','of','scans','fiches'];
  // Sous-onglets par page, le premier est le défaut (jamais écrit).
  var _SOUS_PAR_PAGE={
    production:_PROD_SUB_TABS,
    of:['of','pending','sansof'],
    fiches:['liste','orphelines'],
    traceabilite:['dossiers','traceur'],
    rentabilite:['tableau','dossiers','pilotage','devis'],
    scans:['scannes','attendus','rattacher']
  };
  var _SOUS_CHAMP={production:'subPage',of:'ofSubTab',fiches:'fichesSubTab',traceabilite:'tracaSubTab',rentabilite:'rentSubTab',scans:'scansSous'};
  // Anciennes adresses « #saisies », « #pending » : relues, puis réécrites.
  var _HASH_HERITE={kpis:['production','kpis'],saisies:['production','saisies'],erreurs:['production','erreurs'],
    retour:['production','retour'],reunions:['production','reunions'],
    of:['of','of'],fiche:['of','of'],pending:['of','pending'],sansof:['of','sansof']};
  var _PAGES_FILTRES=['production','historique','saisies'];
  var _RE_CLE=/^[A-Za-z0-9_]{1,40}$/;

  function _sousCourant(){
    var champ=_SOUS_CHAMP[S.page];
    var liste=_SOUS_PAR_PAGE[S.page];
    if(!champ) return null;
    var v=S[champ]||liste[0];
    return v===liste[0]?null:v;
  }

  function _prodParams(){
    var p={};
    if(S.page&&S.page!=='production') p.page=S.page;
    var sous=_sousCourant();
    if(sous) p.sous=sous;
    var nav=(S.page||'production')+'/'+(sous||'');

    if(_PAGES_FILTRES.indexOf(S.page)!==-1){
      var fv=S.fv||{};
      var pr=_datePresets().filter(function(x){return x.from===fv.date_from&&x.to===fv.date_to;})[0];
      if(pr){ if(pr.key!==_periodeDefaut()) p.periode=pr.key; }
      else if(fv.date_from||fv.date_to){ p.du=fv.date_from||''; p.au=fv.date_to||''; }
      p.machine=(fv.machines||[]).slice();
      p.operateur=(fv.operateurs||[]).slice();
      p.dossier=(fv.dossiers||[]).slice();
    }
    var sousEff=S.page==='production'?(S.subPage||'kpis'):null;
    if(S.page==='saisies'||sousEff==='saisies'){
      var so=S.sortState||{};
      if(so.col){ p.tri=so.col; if(so.asc===false) p.sens='desc'; }
      // Bascules d'affichage (Saisies prod, Sorties matière, Entrées Z1,
      // Alertes) : toutes actives par défaut, l'adresse nomme celles coupées.
      try{
        var aff=saisiesAffichage(), off=SAISIES_AFFICHAGE_CLES.filter(function(k){return aff[k]===false;});
        if(off.length) p.masquer=off.join(',');
      }catch(e){}
    }
    if(sousEff==='erreurs'&&S.ecartsFiltre) p.ecart=String(S.ecartsFiltre).replace(/^prod\./,'');
    if(sousEff==='kpis'&&S.psLigne){ p.ligne=S.psLigne.type+':'+S.psLigne.key; nav+='/ligne'; }
    else if(sousEff==='kpis'&&S.psSel){ p.ouvert=S.psSel; nav+='/ouvert'; }
    if(sousEff==='retour'){
      var rp=S.retourProd||{};
      if(rp.vue==='liste') p.vue='liste';
      if(rp.machine) p.retour_machine=rp.machine;
      if(rp.dossier){ p.cr=rp.dossier; nav+='/cr:'+rp.dossier; }
      nav+='/'+(rp.vue||'feuille');
    }
    if(sousEff==='reunions'){
      // Module autonome (mysifa_reunions.js) : il dit ce qu'il montre. Tant
      // qu'une demande de l'adresse attend son chargement, c'est elle qui vaut.
      var re=S._reunionsUrl||(window.MySifaReunions&&MySifaReunions.etatAdresse?MySifaReunions.etatAdresse():{});
      if(re.reunion){ p.reunion=re.reunion; nav+='/reunion'; }
      if(re.resp) p.resp=re.resp;
    }
    if(S.page==='scans'&&S.scansSous==='rattacher'&&S.scansScan) p.scan=S.scansScan;
    // Groupe affiché de « Dossiers sans OF » (29/11/2026), quand on l'a choisi.
    if(S.page==='of'&&S.ofSubTab==='sansof'&&S.sansOfGroupe) p.groupe=S.sansOfGroupe;
    if(S.page==='traceabilite'&&(S.tracaSubTab||'dossiers')==='dossiers'){
      var tf=S.tracFilters||{};
      p.ref=tf.ref; p.client=tf.client; p.machine=tf.machine; p.statut=tf.statut;
      var ts=S.tracSort||{};
      if(ts.col){ p.tri=ts.col; if(ts.dir==='desc') p.sens='desc'; }
      if(S.traceabiliteDossier!==undefined&&S.tracDossierRef){
        p.dossier=S.tracDossierRef; nav+='/dossier:'+S.tracDossierRef;
      }
    }
    if(S.page==='rentabilite'){
      var rs=S.rentSubTab||'tableau';
      if(rs==='tableau'){
        if(S.rentTdbPeriode&&S.rentTdbPeriode!=='ouvres7') p.periode=S.rentTdbPeriode;
        if(S.rentTdbMachine) p.machine=S.rentTdbMachine;
        if(S.rentTdbGrain&&S.rentTdbGrain!=='jour') p.grain=S.rentTdbGrain;
        if(S.rentTdbCourbe&&S.rentTdbCourbe!=='marge') p.courbe=S.rentTdbCourbe;
        if(S.rentTdbProg&&S.rentTdbProg!=='combine') p.progression=S.rentTdbProg;
      }else if(rs==='dossiers'){
        if(S.rentFiltre&&S.rentFiltre!=='a_lier') p.filtre=S.rentFiltre;
        var rt=S.rentTri||{};
        if(rt.champ&&!(rt.champ==='debut'&&rt.sens==='desc')){ p.tri=rt.champ; p.sens=rt.sens||'asc'; }
        if(S.rentSelEntryId){ p.entree=S.rentSelEntryId; nav+='/entree:'+S.rentSelEntryId; }
      }else if(rs==='pilotage'){
        // Machine : seulement si choisie (le défaut est calculé, la machine
        // qui a le plus à lier). Semaine : seulement si ce n'est pas l'actuelle.
        if(S.rentPilotMachine) p.machine=S.rentPilotMachine;
        if(S.rentPilotSemaines&&Number(S.rentPilotSemaines)!==2) p.semaines=S.rentPilotSemaines;
        if(S.rentPilotLundi&&S.rentPilotLundi!==rentISOJour(rentLundiDe(new Date()))) p.semaine=S.rentPilotLundi;
      }else if(rs==='devis'){
        if(S.rentDevisFiltre&&S.rentDevisFiltre!=='tous') p.filtre=S.rentDevisFiltre;
        var dt=S.rentDevisTri||{};
        if(dt.champ&&!(dt.champ==='defaut'&&dt.sens==='desc')){ p.tri=dt.champ; p.sens=dt.sens||'asc'; }
      }
    }
    // Fenêtres de détail posées par-dessus la page : un objet ouvert comme
    // un autre, donc une entrée d'historique. La clé de navigation ne porte
    // pas l'id : passer d'un devis au suivant (« Valider » enchaîne), ou
    // d'une ligne de synthèse à l'autre avec les flèches, remplace l'entrée —
    // cent devis relus ne font pas cent retours.
    var mo=_prodModaleCourante();
    if(mo){ p[mo.cle]=mo.id; nav+='/'+mo.cle; if(mo.extra) Object.assign(p,mo.extra); }
    return {params:p, nav:nav};
  }

  // Fenêtres de détail que l'adresse sait rouvrir. `ouvrir` est appelé une
  // fois les données de la page chargées. OF et fiche technique vivent dans
  // S ; devis et synthèse sont des fenêtres DOM qui se déclarent dans
  // S.urlModale à l'ouverture et s'en retirent à la fermeture.
  var _MODALES_URL={
    rattachement:{page:'rentabilite',
      ouvrir:async function(id){
        if(!/^[0-9]+$/.test(id)) return;
        if(!S.rentLinksCharges) await loadRentLinks();
        ouvrirRattachementModal(Number(id));
      },
      fermer:function(){ fermerRattachementModal(true); }},
    devis:{page:'rentabilite',
      ouvrir:function(id){ if((S.devisList||[]).some(function(d){return String(d.id)===String(id);})) ouvrirDevisModal(Number(id)); },
      fermer:function(){ fermerDevisModal(true); }},
    alertes:{page:'production',
      ouvrir:function(no){ if(no&&String(no).length<=80) openAlertesDossier(String(no)); },
      fermer:function(){ fermerAlertesDossier(true); }},
    synthese:{page:'production',
      ouvrir:function(v){ var i=String(v).indexOf(':'); if(i>0) openProdSynthDetail(v.slice(0,i),[v.slice(i+1)],0); },
      fermer:function(){ closeProdSynthModal(true); }},
    // Mémoire produit (mysifa_produit_memoire.js) : surcouche ouverte depuis
    // Scans d'OF, la liste des produits ou une saisie — donc sur toute page
    // (page:null). L'onglet voyage dans produit_onglet.
    produit:{page:null, extra:['produit_onglet'],
      ouvrir:function(ref,u){ var M=window.MySifaProduitMemoire; if(M) M.openFiche(ref,{onglet:u.get('produit_onglet',null)}); },
      fermer:function(){ _pmemFermer(); }},
    historique:{page:null, extra:['produit_onglet'],
      ouvrir:function(no,u){ var M=window.MySifaProduitMemoire; if(M) M.openHistorique(no,{onglet:u.get('produit_onglet',null)}); },
      fermer:function(){ _pmemFermer(); }},
    produits:{page:null,
      ouvrir:function(){ var M=window.MySifaProduitMemoire; if(M) M.openListe(); },
      fermer:function(){ _pmemFermer(); }},
    // Historique des pesées par front (mysifa_pesees.js) : ouvert depuis le
    // Retour de prod, mais un calque sur toute page (page:null).
    pesees:{page:null, extra:['pesees_dossier','pesees_periode','pesees_champs'],
      ouvrir:function(v,u){ var P=window.MySifaPesees, e=P&&P.lireAdresse(u); if(e) P.ouvrir(e); },
      fermer:function(){ if(window.MySifaPesees) MySifaPesees.fermer(true); }},
    reglages:{page:'production',
      ouvrir:function(v){ if(v==='ecarts') openReglagesEcarts(); },
      fermer:function(){ fermerReglagesEcarts(true); }},
    of:{page:'of',
      ouvrir:function(id){
        if(/^[0-9]+$/.test(id)) openOfEditModal({id:Number(id)});
        // « Créer l'OF » depuis un dossier du planning (22/11/2026).
        else if(/^dossier-[0-9]+$/.test(id)) openOfDepuisDossier(Number(id.slice(8)));
      },
      fermer:function(){ if(S.ofEditModal) closeOfEditModal(); }},
    fiche:{page:'fiches',
      ouvrir:function(id){ var f=(S.fiches||[]).filter(function(x){return String(x.id)===String(id);})[0]; if(f) openFicheEditModal(f); },
      fermer:function(){ if(S.ficheEditModal) closeFicheEditModal(); }}
  };
  // Fermeture technique de la surcouche mémoire produit (Retour du
  // navigateur) : son signal de fermeture ne doit pas toucher l'adresse.
  var _pmemSilence=false;
  function _pmemFermer(){
    var M=window.MySifaProduitMemoire; if(!M) return;
    _pmemSilence=true; try{ M.fermer(); }finally{ _pmemSilence=false; }
  }
  // Branché au premier prodSyncUrl : mysifa_produit_memoire.js est chargé
  // APRÈS ce fichier, il n'existe pas encore quand celui-ci s'exécute.
  var _pmemBranche=false;
  function _pmemBrancher(){
    if(_pmemBranche||!window.MySifaProduitMemoire||!MySifaProduitMemoire.surAdresse) return;
    _pmemBranche=true;
    MySifaProduitMemoire.surAdresse(function(e){
      if(_pmemSilence) return;
      var cles=['produit','historique','produits'];
      if(e){
        S.urlModale={cle:e.cle, id:e.id,
          extra:(e.onglet&&e.onglet!=='series')?{produit_onglet:e.onglet}:null};
      }else if(S.urlModale&&cles.indexOf(S.urlModale.cle)!==-1){
        S.urlModale=null;
      }else return;
      prodSyncUrl();
    });
  }
  // Le calque des pesées signale ses filtres à chaque changement : il se
  // déclare dans S.urlModale, comme la mémoire produit.
  var _peseesBranche=false;
  function _peseesBrancher(){
    if(_peseesBranche||!window.MySifaPesees||!MySifaPesees.surAdresse) return;
    _peseesBranche=true;
    MySifaPesees.surAdresse(function(e){
      if(e){
        var p=MySifaPesees.adresse(e), id=p.pesees; delete p.pesees;
        S.urlModale={cle:'pesees', id:id, extra:Object.keys(p).length?p:null};
      }else if(S.urlModale&&S.urlModale.cle==='pesees'){
        S.urlModale=null;
      }else return;
      prodSyncUrl();
    });
  }
  function _prodModaleCourante(){
    if(S.ofEditModal&&S.ofEditModal.id) return {cle:'of',id:S.ofEditModal.id};
    if(S.ficheEditModal&&S.ficheEditModal.id) return {cle:'fiche',id:S.ficheEditModal.id};
    var m=S.urlModale;
    if(m&&m.cle&&m.id!=null&&m.id!=='') return m;
    return null;
  }
  // Après chargement (démarrage, Retour/Suivant) : ferme ce que l'adresse ne
  // demande plus, ouvre ce qu'elle demande.
  function prodAppliquerModaleUrl(){
    var voulue=S._modaleUrl||null; S._modaleUrl=null;
    var cour=_prodModaleCourante();
    if(cour&&(!voulue||voulue.cle!==cour.cle||String(voulue.id)!==String(cour.id))){
      try{ _MODALES_URL[cour.cle].fermer(); }catch(e){}
      S.urlModale=null;
    }
    cour=_prodModaleCourante();
    if(voulue&&!cour){
      try{ _MODALES_URL[voulue.cle].ouvrir(String(voulue.id), voulue.u||MySifaUrl.lire()); }catch(e){}
    }
  }

  function prodSyncUrl(){
    _pmemBrancher();
    _peseesBrancher();
    if(!window.MySifaUrl||!S.user||S.app==='login') return;
    try{ var r=_prodParams(); MySifaUrl.ecrire(r.params,{navigation:r.nav}); }catch(e){}
  }
  // Ancien nom, encore appelé par le clic sur un sous-onglet.
  var _syncProdHash=prodSyncUrl;

  // Applique l'adresse à l'état. Rend vrai si la période ou les filtres ont
  // changé (il faut alors recharger les chiffres, pas seulement la page).
  // `complet` (retour arrière) : une clé absente remet le défaut. Au
  // démarrage, elle laisse l'état tel quel — les filtres d'un indicateur
  // d'accueil (bloc_…) y ont déjà été posés et retirés de l'adresse.
  function prodLireUrl(complet){
    if(!window.MySifaUrl) return false;
    var u=MySifaUrl.lire();
    var page=u.get('page','production',_PROD_PAGES);
    var sous=u.get('sous',null);
    var h=MySifaUrl.hashHerite();
    if(!u.a('sous')&&h&&_HASH_HERITE[h]&&(!u.a('page')||u.get('page')===_HASH_HERITE[h][0])){
      page=_HASH_HERITE[h][0]; sous=_HASH_HERITE[h][1];
    }
    S.page=page;
    S.sansOfGroupe=u.get('groupe',null,['trouves','aucun','reservations']);
    Object.keys(_SOUS_CHAMP).forEach(function(pg){
      var liste=_SOUS_PAR_PAGE[pg];
      S[_SOUS_CHAMP[pg]]=(pg===page&&sous&&liste.indexOf(sous)!==-1)?sous:liste[0];
    });

    var avant=JSON.stringify([S.fv.date_from,S.fv.date_to,S.fv.machines,S.fv.operateurs,S.fv.dossiers]);
    // Ouverture depuis un indicateur : ses bloc_… font foi. L'adresse
    // capturée porte aussi machine= / periode= du jour de la capture, que
    // « Modifier l'indicateur » ne réécrit pas — les relire ici rendrait
    // les anciens filtres.
    var filtresBloc=!complet&&window.__mysifaFiltresLus;
    if(_PAGES_FILTRES.indexOf(page)!==-1&&!filtresBloc){
      var k=u.get('periode',null);
      var pr=k?_datePresets().filter(function(x){return x.key===k;})[0]:null;
      if(pr){ S.fv.date_from=pr.from; S.fv.date_to=pr.to; }
      else if(u.get('du')){ S.fv.date_from=u.get('du'); S.fv.date_to=u.get('au')||u.get('du'); }
      else{
        // Pas de période dans l'adresse : celle par défaut de l'écran.
        _appliquerPeriodeDefaut();
      }
      if(complet||u.a('machine')) S.fv.machines=u.tous('machine');
      if(complet||u.a('operateur')) S.fv.operateurs=u.tous('operateur');
      if(complet||u.a('dossier')) S.fv.dossiers=u.tous('dossier');
    }
    var tri=u.get('tri',null), desc=u.get('sens',null)==='desc';
    if(tri&&!_RE_CLE.test(tri)) tri=null;
    if(page==='saisies'||(page==='production'&&S.subPage==='saisies')){
      S.sortState=tri?{col:tri,asc:!desc}:{col:null,asc:true};
      // masquer=sorties,alertes : bascules coupées. Absent : au démarrage, la
      // préférence du navigateur reste ; au Retour, tout redevient visible.
      if(u.a('masquer')||complet){
        try{
          var off=(u.get('masquer','')||'').split(',');
          var aff={};
          SAISIES_AFFICHAGE_CLES.forEach(function(k){ aff[k]=off.indexOf(k)===-1; });
          if(JSON.stringify(aff)!==JSON.stringify(saisiesAffichage())){ S.saisiesAffichage=aff; S.selectedRows=new Set(); }
        }catch(e){}
      }
    }
    if(page==='production'&&S.subPage==='retour'){
      S.retourProd=Object.assign({},S.retourProd||{},{
        vue:u.get('vue','feuille',['feuille','liste']),
        machine:u.get('retour_machine',''),
        dossier:u.get('cr',null), cr:null
      });
    }
    if(page==='production'&&S.subPage==='kpis'){
      // Fiche dossier de la vue d'ensemble : référence libre (« 9932548 + stock »),
      // bornée en longueur et sans caractère de contrôle.
      var ov=u.get('ouvert',null);
      S.psSel=(ov&&ov.length<=80&&!/[\u0000-\u001f<>]/.test(ov))?ov:null;
      var li=u.get('ligne',null), ip=li?li.indexOf(':'):-1;
      S.psLigne=(ip>0&&li.length<=100&&['operator','machine','day'].indexOf(li.slice(0,ip))!==-1&&!/[\u0000-\u001f<>]/.test(li))
        ?{type:li.slice(0,ip),key:li.slice(ip+1)}:null;
    }
    if(page==='production'&&S.subPage==='erreurs'){
      var ec=u.get('ecart',null);
      S.ecartsFiltre=(ec&&/^[a-z_]{1,40}$/.test(ec))?'prod.'+ec:'';
    }
    S._reunionsUrl=null;
    if(page==='production'&&S.subPage==='reunions'){
      var reu=u.get('reunion',null);
      S._reunionsUrl={reunion:(reu&&/^[0-9]+$/.test(reu))?Number(reu):null, resp:u.get('resp','')};
    }
    if(page==='scans'){
      var sc=u.get('scan',null);
      S.scansScan=(sc&&/^[0-9]+$/.test(sc))?Number(sc):null;
    }
    if(page==='traceabilite'){
      S.tracFilters={ref:u.get('ref',''),client:u.get('client',''),machine:u.get('machine',''),statut:u.get('statut','')};
      S.tracSort=tri?{col:tri,dir:desc?'desc':'asc'}:{col:null,dir:'asc'};
      // Fiche à ouvrir : chargée par nav() ou au démarrage (_tracDossierUrl).
      S._tracDossierUrl=(S.tracaSubTab==='dossiers'&&u.get('dossier',null))||null;
      if(!S._tracDossierUrl){ S.traceabiliteDossier=undefined; S.tracDossierRef=null; }
    }
    if(page==='rentabilite'){
      // Le Tableau de bord est devenu l'onglet par défaut le 20/11/2026. Une
      // adresse ancienne sans `sous` mais avec un filtre ou une entrée de la
      // liste Dossiers (notification « à venir sans devis ») y mène encore.
      if(!u.a('sous')&&(u.a('filtre')||u.a('entree'))) S.rentSubTab='dossiers';
      if(S.rentSubTab==='tableau'){
        S.rentTdbPeriode=u.get('periode','ouvres7',['ouvres7','last30','last90','thisYear','all']);
        var tm=u.get('machine','');
        S.rentTdbMachine=(tm.length<=80&&!/[\u0000-\u001f<>]/.test(tm))?tm:'';
        S.rentTdbGrain=u.get('grain','jour',['jour','semaine','mois']);
        S.rentTdbCourbe=u.get('courbe','marge',['marge','horaire']);
        S.rentTdbProg=u.get('progression','combine',['combine','marge','horaire']);
      }else if(S.rentSubTab==='pilotage'){
        S.rentPilotMachine=u.get('machine',null);
        S.rentPilotSemaines=Number(u.get('semaines','2',['1','2','4']));
        var sem=u.get('semaine',null);
        S.rentPilotLundi=(sem&&/^\d{4}-\d{2}-\d{2}$/.test(sem))?sem:null;
      }else if(S.rentSubTab==='devis'){
        S.rentDevisFiltre=u.get('filtre','tous');
        S.rentDevisTri=tri?{champ:tri,sens:desc?'desc':'asc'}:{champ:'defaut',sens:'desc'};
      }else{
        S.rentFiltre=u.get('filtre','a_lier');
        S.rentTri=tri?{champ:tri,sens:desc?'desc':'asc'}:{champ:'debut',sens:'desc'};
        var ent=u.get('entree',null);
        S.rentSelEntryId=ent?(isNaN(Number(ent))?ent:Number(ent)):null;
      }
    }
    S._modaleUrl=null;
    Object.keys(_MODALES_URL).forEach(function(cle){
      var v=u.get(cle,null), pg=_MODALES_URL[cle].page;
      if(v&&(pg===null||pg===page)&&v.length<=120) S._modaleUrl={cle:cle,id:v,u:u};
    });
    return avant!==JSON.stringify([S.fv.date_from,S.fv.date_to,S.fv.machines,S.fv.operateurs,S.fv.dossiers]);
  }

  // Retour / Suivant du navigateur : on réapplique l'adresse, on recharge
  // ce que la page affiche, et les chiffres si les filtres diffèrent.
  if(window.MySifaUrl){
    // Fermer ou rouvrir une fenêtre de détail ne recharge pas la page : seul
    // un changement d'endroit (page, sous-onglet, fiche, filtres) le fait.
    var _sansModale=function(){
      var p=Object.assign({},_prodParams().params);
      Object.keys(_MODALES_URL).forEach(function(k){
        var m=_MODALES_URL[k];
        if(m.page===null||S.page===m.page){ delete p[k]; (m.extra||[]).forEach(function(x){ delete p[x]; }); }
      });
      return JSON.stringify(p);
    };
    MySifaUrl.surRetour(async function(){
      if(!S.user||S.app==='login') return;
      var avant=_sansModale();
      var filtres=prodLireUrl(true);
      if(_sansModale()!==avant||filtres){
        if(S.page==='production'&&S.subPage==='kpis') startMachineStatusPolling();
        else stopMachineStatusPolling();
        await nav();
        if(filtres) await applyF();
      }else render();
      prodAppliquerModaleUrl();
    });
  }
  function toast(m, t = 'success'){
    set({toast: {message: m, type: t}});
    setTimeout(() => set({toast: null}), 3500);
  }
  function showToast(message, type){
    const t = type === 'danger' ? 'error' : (type === 'success' ? 'success' : 'success');
    toast(message, t);
  }

  // ── 5. Favicon badge + alerts polling + sidebar toggles ────────────
  // Base = vrai PNG "MyS" (dark ou light selon window.__MYSIFA_ENV__) en résolution
  // 192, downscalé sur un canvas 64×64 pour un rendu net, pastille superposée.
  // Détection env : window.__MYSIFA_ENV__ (portail) sinon fallback hostname.
  const __IS_STAGING_FAV = (window.__MYSIFA_ENV__ === 'v1')
    || /^v1\./i.test((window.location && window.location.hostname) || '');
  const __FAV_SFX = __IS_STAGING_FAV ? '-light' : '';
  const __FAV_BASE_SRC = '/static/mys_icon' + __FAV_SFX + '_192.png';
  const __favBaseImg = new Image();
  let __favBaseReady = false;
  __favBaseImg.onload = function(){ __favBaseReady = true; try { refreshAlertsBadge(); } catch(e){} };
  __favBaseImg.src = __FAV_BASE_SRC;

  function __drawFavFallback(ctx){
    const bg = __IS_STAGING_FAV ? '#f1f5f9' : '#0a0e17';
    const fg = __IS_STAGING_FAV ? '#0f172a' : '#f1f5f9';
    ctx.fillStyle = bg;
    ctx.beginPath();
    if(typeof ctx.roundRect === 'function') ctx.roundRect(0, 0, 64, 64, 12);
    else ctx.rect(0, 0, 64, 64);
    ctx.fill();
    ctx.fillStyle = fg;
    ctx.font = 'bold 40px system-ui';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('M', 32, 34);
  }

  function updateFaviconBadge(count){
    // Pastille de comptage désactivée (juillet 2026). Le favicon reste celui servi
    // par le <link rel="icon"> du HTML — pas de canvas overlay, pas d'écrasement.
    return;
  }

  async function refreshAlertsBadge(){
    try{
      const r = await api('/api/alerts/count');
      if(r && typeof r.total === 'number'){
        S.alertsCount = r.total;
        updateFaviconBadge(r.total);
      }
    }catch(e){}
  }

  let _alertsBadgeInterval = null;
  function startAlertsBadgePolling(){
    refreshAlertsBadge().catch(() => {});
    if(_alertsBadgeInterval) return;
    _alertsBadgeInterval = setInterval(() => {
      refreshAlertsBadge().catch(() => {});
    }, 60000);
  }

  function shouldRefreshAlertsFromApi(path, opts){
    const m = String((opts && opts.method) || 'GET').toUpperCase();
    if(m === 'GET') return false;
    const p = String(path || '');
    if(p.includes('/api/alerts/count')) return false;
    return /\/api\/(messages|expe\/departs|dossiers|planning)/.test(p);
  }

  // Polling temps réel statut machines (15 s) — admin uniquement.
  // Repris de app/web/html.py (lignes 2519, 2532-2540).
  let _mstInterval = null;
  function startMachineStatusPolling(){
    if(_mstInterval) return;
    if(!isAdmin(S.user)) return;
    loadMachineStatus().catch(() => {});
    _mstInterval = setInterval(() => { loadMachineStatus().catch(() => {}); }, 15000);
  }
  function stopMachineStatusPolling(){
    if(_mstInterval){ clearInterval(_mstInterval); _mstInterval = null; }
  }

  function closeSidebar(){
    if(S.sidebarOpen){ S.sidebarOpen = false; render(); }
  }
  function toggleSidebar(){
    S.sidebarOpen = !S.sidebarOpen;
    render();
  }

  // ── 6. DOM helper h ────────────────────────────────────────────────
  function h(t, a, ...c){
    const el = document.createElement(t);
    if(a) Object.entries(a).forEach(([k, v]) => {
      if(k === 'className') el.className = v;
      else if(k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if(k.startsWith('on')) el.addEventListener(k.slice(2).toLowerCase(), v);
      else if(k === 'disabled' || k === 'checked' || k === 'readonly' || k === 'selected'){
        if(v) el.setAttribute(k, '');
        else el.removeAttribute(k);
      }
      else el.setAttribute(k, v);
    });
    c.flat().forEach(c => {
      if(c == null) return;
      const prim = typeof c === 'string' || typeof c === 'number' || typeof c === 'boolean';
      el.appendChild(prim ? document.createTextNode(String(c)) : c);
    });
    return el;
  }

  // ── 7. Icônes SVG (Feather style) ──────────────────────────────────
  function icon(name, size = 16){
    const a = `width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"`;
    const p = {
      'bar-chart-2': '<line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/>',
      'calendar': '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>',
      'calendar-check': '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/><polyline points="9 16 11 18 15 14"/>',
      'trending-up': '<polyline points="23 6 13.5 15.5 8.5 10.5 1 18"/><polyline points="17 6 23 6 23 12"/>',
      'users': '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
      'user': '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
      'pencil': '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
      'alert-triangle': '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
      'alert-circle': '<circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>',
      'settings': '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
      'activity': '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
      'flag': '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" y1="22" x2="4" y2="15"/>',
      'wrench': '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
      'package': '<line x1="16.5" y1="9.4" x2="7.5" y2="4.21"/><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/>',
      'search': '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
      'sun': '<circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>',
      'moon': '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
      'log-out': '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>',
      'trash': '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>',
      'cloud-upload': '<polyline points="16 16 12 12 8 16"/><line x1="12" y1="12" x2="12" y2="21"/><path d="M20.39 18.39A5 5 0 0 0 18 9h-1.26A8 8 0 1 0 3 16.3"/>',
      'upload': '<polyline points="16 16 12 12 8 16"/><line x1="12" y1="12" x2="12" y2="21"/><path d="M20.39 18.39A5 5 0 0 0 18 9h-1.26A8 8 0 1 0 3 16.3"/>',
      'download': '<polyline points="8 17 12 21 16 17"/><line x1="12" y1="21" x2="12" y2="12"/><path d="M20.88 18.09A5 5 0 0 0 18 9h-1.26A8 8 0 1 0 3 16.29"/>',
      'copy': '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
      'save': '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/>',
      'eye': '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>',
      'clock': '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
      'folder': '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
      'file': '<path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><polyline points="13 2 13 9 20 9"/>',
      'play': '<polygon points="5 3 19 12 5 21 5 3"/>',
      'check-circle': '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
      'check': '<polyline points="20 6 9 17 4 12"/>',
      'bell': '<path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/>',
      'x': '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
      'chevron-down': '<polyline points="6 9 12 15 18 9"/>',
      'chevron-right': '<polyline points="9 18 15 12 9 6"/>',
      'arrow-right': '<line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/>',
      'menu': '<line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="18" x2="21" y2="18"/>',
      'home': '<path d="M3 10.5L12 3l9 7.5"/><path d="M5 10v11h14V10"/><path d="M10 21v-6h4v6"/>',
      'mail': '<path d="M4 6h16v12H4z"/><path d="M4 7l8 6 8-6"/><path d="M4 17l6-5"/><path d="M20 17l-6-5"/>',
      'send': '<line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/>',
      'plus': '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
      'edit': '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
      'rotate-ccw': '<polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 .49-4.5"/>',
      'rotate-cw': '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-.49-4.5"/>',
      'lock': '<rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
      'box': '<path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/>',
      'calculator': '<rect x="6" y="2.5" width="12" height="19" rx="2"/><line x1="8" y1="7" x2="16" y2="7"/><line x1="9" y1="11" x2="10" y2="11"/><line x1="12" y1="11" x2="13" y2="11"/><line x1="15" y1="11" x2="16" y2="11"/><line x1="9" y1="14" x2="10" y2="14"/><line x1="12" y1="14" x2="13" y2="14"/><line x1="15" y1="14" x2="16" y2="14"/><line x1="9" y1="17" x2="10" y2="17"/><line x1="12" y1="17" x2="13" y2="17"/><line x1="15" y1="17" x2="16" y2="17"/>',
      'truck': '<path d="M3 7h11v10H3z"/><path d="M14 10h4l3 3v4h-7z"/><circle cx="7.5" cy="17" r="2"/><circle cx="17.5" cy="17" r="2"/>',
      'sliders': '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>',
      'layers': '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
      'arrow-left': '<line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/>',
      'printer': '<polyline points="6 9 6 2 18 2 18 9"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
      'clipboard': '<path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><rect x="8" y="2" width="8" height="4" rx="1" ry="1"/>',
      'activity': '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
      'tool': '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
      'credit-card': '<rect x="1" y="4" width="22" height="16" rx="2" ry="2"/><line x1="1" y1="10" x2="23" y2="10"/>',
      // Scanner : plateau + capot + ligne de lecture. Distinct de 'printer',
      // qui sort du papier la ou celui-ci en avale.
      'scanner': '<rect x="3" y="13" width="18" height="7" rx="2"/><line x1="7" y1="16.5" x2="17" y2="16.5"/><path d="M6 10V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v5"/>',
      'file-text': '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/><polyline points="10 9 9 9 8 9"/>',
      'grid': '<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/>',
      'tag': '<path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/>',
      'map-pin': '<path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/>',
      'database': '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5"/><path d="M3 12a9 3 0 0 0 18 0"/>',
      'palette': '<circle cx="13.5" cy="6.5" r=".5" fill="currentColor"/><circle cx="17.5" cy="10.5" r=".5" fill="currentColor"/><circle cx="8.5" cy="7.5" r=".5" fill="currentColor"/><circle cx="6.5" cy="12.5" r=".5" fill="currentColor"/><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z"/>',
      'shield-check': '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><polyline points="9 12 11 14 15 10"/>',
    };
    return `<svg ${a} aria-hidden="true" style="display:inline-block;vertical-align:middle;flex-shrink:0">${p[name] || p['alert-circle']}</svg>`;
  }

  function iconEl(name, size = 16){
    const s = document.createElement('span');
    s.style.cssText = 'display:inline-flex;align-items:center;flex-shrink:0';
    s.innerHTML = icon(name, size);
    return s;
  }

  function sidebarUserChip(user, opts){
    if(!user) return null;
    opts = opts || {};
    if(window.MySifaUserChip){
      return MySifaUserChip.element(user, h, iconEl, Object.assign({
        title: 'Mon profil',
        onClick: () => { window.location.href = '/profil'; }
      }, opts));
    }
    return h('div', {
      className: opts.chipClass || 'user-chip',
      style: {cursor: 'pointer'},
      title: 'Mon profil',
      onClick: () => { window.location.href = '/profil'; }
    },
      h('div', {className: 'uc-name'}, user.nom || ''),
      h('div', {className: 'uc-role'}, ROLE_LABELS[user.role] || user.role || ''),
      h('div', {className: 'uc-profil'}, iconEl('edit', 10), ' Mon profil')
    );
  }

  // ── 8. Helpers utilitaires de format ───────────────────────────────
  const fN = n => n ? Number(n).toLocaleString('fr-FR') : '0';
  const fD = d => d ? d.replace(/C$/, '').replace('T', ' ').slice(0, 16) : '-';
  const fDSecs = d => {
    if(!d) return '-';
    const s = String(d).replace(/C$/, '').trim().replace('T', ' ');
    const fr = s.match(/^(\d{2}\/\d{2}\/\d{4})\s+(\d{2}):(\d{2})(?::(\d{2}))?/);
    if(fr) return fr[1] + ' ' + fr[2] + ':' + fr[3] + ':' + (fr[4] != null ? fr[4] : '00');
    const iso = s.match(/^(\d{4})-(\d{2})-(\d{2})\s+(\d{2}):(\d{2})(?::(\d{2}))?/);
    if(iso) return iso[3] + '/' + iso[2] + '/' + iso[1] + ' ' + iso[4] + ':' + iso[5] + ':' + (iso[6] != null ? iso[6] : '00');
    return s.slice(0, 19);
  };
  const opName = s => {
    if(!s) return '';
    const p = s.split(' - ');
    return p.length > 1 ? p.slice(1).join(' - ') : s;
  };
  const fMin = m => {
    if(!m && m !== 0) return '-';
    const hh = Math.floor(m / 60);
    const mm = Math.round(m % 60);
    return hh > 0 ? hh + 'h ' + String(mm).padStart(2, '0') + 'min' : mm + 'min';
  };

  // ── 9. Rôles ───────────────────────────────────────────────────────
  const isAdmin = u => u && (u.role === 'direction' || u.role === 'administration' || u.role === 'administration_ventes' || u.role === 'administration_technique' || u.role === 'superadmin');
  const canViewAllProd = u => u && (isAdmin(u) || u.role === 'commercial' || u.role === 'expedition');
  const isComptaPlanning = u => u && (u.role === 'comptabilite' || u.role === 'logistique');
  const canPlanningNav = u => !!(u && u.app_access && u.app_access.planning);
  const isFab = u => u && u.role === 'fabrication';
  const isFabrication = isFab;       // alias plus explicite
  const isCommercial = u => u && u.role === 'commercial';
  const isSuperAdmin = u => !!(u && u.role === 'superadmin');

  // ── 10. Référentiels rôles ─────────────────────────────────────────
  const ROLE_LABELS = {
    direction: 'Direction',
    administration: 'Administration',
    fabrication: 'Fabrication',
    logistique: 'Logistique',
    comptabilite: 'Comptabilité',
    expedition: 'Expédition',
    commercial: 'Commercial',
    superadmin: 'Super admin',
  };
  const ROLE_BADGE = {
    direction: 'badge-direction',
    administration: 'badge-administration',
    fabrication: 'badge-fabrication',
    logistique: 'badge-fabrication',
    comptabilite: 'badge-administration',
    expedition: 'badge-administration',
    superadmin: 'badge-direction',
  };

  function canAccessOfTab(){
    return isAdmin(S.user);
  }







  // ────────────────────────────────────────────────────────────────────
  // ÉTAPE 2l — Section Fiches et OF (le dernier !)
  //
  // Code extrait littéralement de app/web/html.py (lignes 10425-11790) :
  //   - Helpers OF : prodOfFmtDate, prodOfStatutLabel, prodOfStatutClass
  //   - Loaders : loadOfImports, loadFiches, loadPendingOfCount,
  //     loadPendingOfMappings, loadDossiersSansOf
  //   - Mapping OF : submitOfMapping, submitOfMappingMulti
  //   - Liaison OF -> dossiers : searchOfsForAttach, attachOfsToDossier,
  //     toggleAttachOfPicker
  //   - Sous-onglets : renderDossiersSansOfTab, renderPendingOfMappingsTab
  //   - Export CSV : _csvEscape, _downloadCsv, exportFichesCsv, exportOfCsv
  //   - Modals OF : openOfEditModal, closeOfEditModal, saveOfEdit,
  //     renderOfEditModal
  //   - Modals fiches : openFicheEditModal, closeFicheEditModal,
  //     saveFicheEdit, renderFicheEditModal
  //   - Modal import PDF : openOfImportModal, closeOfImportModal,
  //     ofHandlePdfFile, ofValidateImport, ofDeleteImport, renderOfImportModal
  //   - Renders : renderPaginationBar, renderOfTab, renderFichesTab,
  //     renderOfPage
  //
  // Note : canAccessOfTab est déjà défini dans le socle 2e — ici on
  // s'appuie dessus.
  // ────────────────────────────────────────────────────────────────────

function prodOfFmtDate(iso){
  if(!iso) return '—';
  const d=String(iso).slice(0,10);
  const m=d.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  return m ? m[3]+'/'+m[2]+'/'+m[1] : d;
}
const OF_FIELD_LABELS={
  of_numero:'OF n°',date_creation:'Date création',delai_client:'Délai client',
  reference:'Référence',machine:'Machine',laize:'Laize',format:'Format',
  matiere:'Matière',ref_matiere:'Réf. matière',glassine:'Glassine',
  ref_adhesif:'Réf. adhésif',qte_adhesif_g:'Qté adhésif (g)',qte_adhesif_kg:'Qté adhésif (kg)',
  adhesif_label:'Adhésif',qte_au_mille:'Quantité au mille',nb_levees:'Nb levées',
  qte_etiquettes:'Qté étiquettes',qte_bobines:'Qté bobines',metrage:'Métrage',
  conditionnement:'Conditionnement',tolerance:'Tolérance',cartons_type:'Type cartons',
  nb_cartons:'Nb cartons',mandrins_dia:'Mandrins dia.',mandrin_longueur:'Mandrin long.',
  nb_mandrins:'Nb mandrins',nb_tubes:'Nb tubes',bobinettes_completes:'Bobinettes complètes',
  outil_1_forme:'Outil 1 — forme',outil_1_numero:'Outil 1 — n°',outil_1_angle:'Outil 1 — angle',
  outil_1_mag:'Outil 1 — mag.',outil_1_cp:'Outil 1 — CP',outil_1_hauteur:'Outil 1 — hauteur',
  outil_1_fournisseur:'Outil 1 — fournisseur',outil_2_forme:'Outil 2 — forme',
  outil_2_numero:'Outil 2 — n°',outil_2_angle:'Outil 2 — angle',outil_2_cp:'Outil 2 — CP',
  outil_alt_forme:'Outil alt. — forme',outil_alt_numero:'Outil alt. — n°',
  outil_alt_angle:'Outil alt. — angle',outil_alt_fournisseur:'Outil alt. — fournisseur',
};
function prodOfStatutLabel(st){
  const m={en_attente:'En attente',valide:'Validé',rejete:'Rejeté'};
  return m[st]||st||'—';
}
function prodOfStatutClass(st){
  if(st==='valide') return 'prod-of-statut prod-of-statut--valide';
  if(st==='rejete') return 'prod-of-statut prod-of-statut--rejete';
  return 'prod-of-statut prod-of-statut--attente';
}
async function loadOfImports(){
  set({ofImportsLoading:true});
  try{
    const q=encodeURIComponent(S.ofSearch||'');
    const offset=(S.ofPage||0)*50;
    const url='/api/of/list?limit=50&offset='+offset+(q?'&q='+q:'');
    const data=await api(url);
    set({
      ofImports: Array.isArray(data.rows)?data.rows:[],
      ofTotal:   data.total||0,
      ofImportsLoading:false,
    });
  }catch(e){
    set({ofImportsLoading:false});
    toast(e.message||'Erreur chargement des OF','error');
  }
}

/* Dépôt du scan d'un OF depuis sa ligne : le PDF est rattaché à cet OF quel
   que soit son nom (`of_import_id`, /api/produits/documents). */
function ofDeposerScan(row, remplace){
  const num=String(row.of_numero||'').trim()||('#'+row.id);
  const input=document.createElement('input');
  input.type='file'; input.accept='application/pdf,.pdf'; input.style.display='none';
  document.body.appendChild(input);
  input.addEventListener('change',async function(){
    const f=input.files&&input.files[0];
    input.remove();
    if(!f) return;
    if(!/\.pdf$/i.test(f.name)){ toast('Fichier PDF requis.','error'); return; }
    const fd=new FormData();
    fd.append('file',f,f.name);
    fd.append('of_import_id',String(row.id));
    toast('Dépôt du scan de l\'OF '+num+'…','info');
    try{
      const r=await fetch('/api/produits/documents',{method:'POST',credentials:'include',body:fd});
      const j=await r.json().catch(()=>({}));
      if(!r.ok) throw new Error(j.detail||'Dépôt refusé.');
      const pose=!j.doublon||!!j.rattache_a_of;
      if(remplace&&j.id===remplace) toast('C\'est déjà le scan de l\'OF '+num+'.','info');
      else if(remplace&&!pose) toast('Ce fichier est déjà enregistré pour un autre OF. Ancien scan gardé.','error');
      else if(remplace){
        await api('/api/produits/documents/'+remplace,{method:'DELETE'});
        toast('Scan de l\'OF '+num+' remplacé.','success');
      }
      else if(!pose) toast('Ce scan était déjà enregistré (contenu identique).','info');
      else toast('Scan rattaché à l\'OF '+num+'.','success');
      loadOfImports();
    }catch(e){ toast(e.message||'Dépôt impossible.','error'); }
  });
  input.click();
}
window.ofDeposerScan = ofDeposerScan;

/* Supprimer un scan déposé par erreur (29/11/2026). Le PDF est effacé, le
   geste tracé au journal ; la ligne repasse en « Scan attendu · Déposer ». */
async function ofSupprimerScan(row){
  const num=String(row.of_numero||'').trim()||('#'+row.id);
  const ok=await prodConfirmer({title:'Supprimer le scan',
    message:'Supprimer le scan de l\'OF '+num+' ?',
    detail:'Le fichier sera effacé. À faire pour un fichier déposé par erreur.',
    confirmLabel:'Supprimer',danger:true});
  if(!ok) return;
  try{
    await api('/api/produits/documents/'+row.scan_id,{method:'DELETE'});
    toast('Scan supprimé.','success');
    loadOfImports();
  }catch(e){ toast(e.message||'Suppression impossible.','error'); }
}

async function loadFiches(){
  set({fichesLoading:true});
  try{
    const q=encodeURIComponent(S.ficheSearch||'');
    const offset=(S.fichePage||0)*50;
    const url='/api/fiches-techniques/list?limit=50&offset='+offset+(q?'&q='+q:'');
    // Fraîcheur des fiches d'Access : à part, une erreur ne bloque pas la liste.
    api('/api/fiches-techniques/actualisation').then(function(a){
      const avant=JSON.stringify(S.fichesActualisation||null);
      S.fichesActualisation=a||null;
      if(JSON.stringify(a||null)!==avant&&S.page==='fiches') render();
    }).catch(function(){});
    const data=await api(url);
    set({fiches:Array.isArray(data.rows)?data.rows:[],ficheTotal:data.total||0,fichesLoading:false});
  }catch(e){
    set({fichesLoading:false});
    toast(e.message||'Erreur chargement fiches techniques','error');
  }
}
/* Pastilles « Rentabilité » et « Pilotage » (superadmin) : les dossiers
   planifiés après aujourd'hui sans devis — le compteur de la notification du
   portail, lu par sa propre route pour être juste sur toutes les pages. */
async function loadDevisATraiterCount(){
  if(!isSuperAdmin(S.user)) return;
  try{
    const d=await api('/api/rentabilite/a-venir-sans-devis/count');
    const n=Number(d&&d.total||0);
    if(n!==Number(S.devisATraiterCount||0)) set({devisATraiterCount:n});
  }catch(_){ /* pastille absente plutôt qu'une erreur */ }
}
function rentPastilleNav(n, titre){
  return h('span',{className:'rent-nav-pastille',title:titre}, n>999?'999+':String(n));
}

async function loadPendingOfCount(){
  try{
    const data=await api('/api/admin/of-link-pending/count');
    set({
      pendingOfCount:Number(data&&data.count||0),
      pendingOfAmbigus:Number(data&&data.ambigus||0),
      pendingOfSansOf:Number(data&&data.sans_of||0),
    });
  }catch(e){
    set({pendingOfCount:0,pendingOfAmbigus:0,pendingOfSansOf:0});
  }
}

async function loadPendingOfMappings(){
  set({pendingOfLoading:true});
  try{
    const data=await api('/api/admin/of-link-pending');
    set({
      pendingOfMappings:Array.isArray(data&&data.items)?data.items:[],
      pendingOfCount:Number(data&&data.total||0),
      pendingOfLoading:false,
    });
  }catch(e){
    set({pendingOfLoading:false});
    toast(e.message||'Erreur chargement mappings à valider','error');
  }
}

async function submitOfMapping(planningId, ofId){
  try{
    await api('/api/admin/link-planning-of',{
      method:'POST',
      body:JSON.stringify({planning_id:planningId, of_id:ofId}),
    });
    toast(ofId==null?'Planning délié.':'OF lié.');
    await loadPendingOfMappings();
    render();
  }catch(e){
    toast(e.message||'Erreur enregistrement','error');
  }
}
async function submitOfMappingMulti(planningId, ofIds){
  if(!ofIds || !ofIds.length){ toast('Aucun OF sélectionné.','error'); return; }
  try{
    const data=await api('/api/admin/planning-of-links',{
      method:'POST',
      body:JSON.stringify({planning_id:planningId, of_ids:ofIds}),
    });
    const added=Number(data&&data.added||0);
    const skip=Number(data&&data.skipped_existing||0);
    let msg='';
    if(added) msg=added+' OF lié'+(added>1?'s':'')+'.';
    if(skip)  msg+=(msg?' ':'')+skip+' déjà liés ignorés.';
    toast(msg||'Aucun changement.');
    await loadPendingOfMappings();
    await loadDossiersSansOf();
    loadPendingOfCount();
    render();
  }catch(e){
    toast(e.message||'Erreur enregistrement','error');
  }
}

async function loadDossiersSansOf(){
  set({dossiersSansOfLoading:true});
  try{
    const data=await api('/api/admin/dossiers-sans-of');
    set({
      dossiersSansOf:Array.isArray(data&&data.items)?data.items:[],
      reservationUrgenceJours:Number(data&&data.urgence_jours)||7,
      dossiersSansOfRapprochables:Number(data&&data.rapprochables||0),
      dossiersSansOfLoading:false,
    });
  }catch(e){
    set({dossiersSansOfLoading:false});
    toast(e.message||'Erreur chargement dossiers sans OF','error');
  }
}

// Relance le rapprochement automatique dossier <-> OF sur tout le planning.
// Simulation d'abord (dry_run), application ensuite apres confirmation : la
// cascade elargie peut creer beaucoup de liens d'un coup, on montre donc le
// resultat avant d'ecrire quoi que ce soit.
async function relancerMappingAuto(){
  if(S.relinkRunning) return;
  set({relinkRunning:true});
  try{
    const sim=await api('/api/admin/relink-of?dry_run=1',{method:'POST'});
    const aLier  =Number(sim&&sim.relinked||0);
    const aRepar =Number(sim&&sim.repaired_links||0);
    const ambigus=Number(sim&&sim.pending_for_review||0);
    const lignes=[];
    if(aLier)  lignes.push('\u00b7 '+aLier+' dossier'+(aLier>1?'s':'')+' rattaché'+(aLier>1?'s':'')+' automatiquement');
    if(aRepar) lignes.push('\u00b7 '+aRepar+' lien'+(aRepar>1?'s':'')+' Access réparé'+(aRepar>1?'s':''));
    if(!lignes.length){
      toast(ambigus
        ? ambigus+' dossier'+(ambigus>1?'s':'')+' ambigu'+(ambigus>1?'s':'')+' — à arbitrer dans « Mappings à valider »'
        : 'Rien de plus à rapprocher automatiquement.');
      return;
    }
    let msg='Simulation du rapprochement automatique :\n\n'+lignes.join('\n');
    if(ambigus) msg+='\n\n'+ambigus+' cas ambigu'+(ambigus>1?'s':'')+' resteront à arbitrer manuellement.';
    msg+='\n\nAppliquer ces changements ?';
    if(!(await prodConfirmerTexte(msg,{title:'Rapprochement automatique',confirmLabel:'Appliquer'}))) return;
    const res=await api('/api/admin/relink-of',{method:'POST'});
    const n=Number(res&&res.relinked||0), r=Number(res&&res.repaired_links||0);
    toast(n+' dossier'+(n>1?'s':'')+' rattaché'+(n>1?'s':'')
          +(r?' \u00b7 '+r+' lien'+(r>1?'s':'')+' réparé'+(r>1?'s':''):'')+'.');
    await loadDossiersSansOf();
    await loadPendingOfMappings();
    loadPendingOfCount();
  }catch(e){
    toast(e.message||'Erreur pendant le rapprochement','error');
  }finally{
    set({relinkRunning:false});
    render();
  }
}

async function searchOfsForAttach(planningId, term){
  const key='attach-'+planningId;
  const inputId='attach-search-'+planningId;
  // Helpers focus : capture la position du caret avant chaque render,
  // restaure après. Évite l'inversion des caractères en saisie rapide.
  function captureFocus(){
    const ae=document.activeElement;
    if(ae && ae.id===inputId){
      return {focused:true, start:ae.selectionStart, end:ae.selectionEnd, value:ae.value};
    }
    return null;
  }
  function restoreFocus(snap){
    if(!snap||!snap.focused) return;
    requestAnimationFrame(()=>{
      const el=document.getElementById(inputId);
      if(!el) return;
      try{
        el.focus();
        if(snap.start!=null){
          const end=snap.end!=null?snap.end:snap.start;
          el.setSelectionRange(snap.start, end);
        }
      }catch(e){}
    });
  }
  let snap=captureFocus();
  S[key+'-loading']=true; render();
  restoreFocus(snap);
  try{
    const q=encodeURIComponent(term||'');
    const data=await api('/api/of/search?limit=20'+(q?'&q='+q:''));
    // Recapture juste avant le 2e render (l'utilisateur a pu taper pendant le fetch)
    snap=captureFocus()||snap;
    S[key+'-results']=Array.isArray(data&&data.items)?data.items:[];
    S[key+'-loading']=false;
    render();
    restoreFocus(snap);
  }catch(e){
    snap=captureFocus()||snap;
    S[key+'-loading']=false; render();
    restoreFocus(snap);
    toast(e.message||'Erreur de recherche','error');
  }
}

async function attachOfsToDossier(planningId, ofIds){
  if(!ofIds || !ofIds.length){ toast('Coche au moins un OF.','error'); return; }
  try{
    const data=await api('/api/admin/planning-of-links',{
      method:'POST',
      body:JSON.stringify({planning_id:planningId, of_ids:ofIds}),
    });
    const added=Number(data&&data.added||0);
    toast(added+' OF attaché'+(added>1?'s':'')+' au dossier.');
    // Reset l'état du picker pour ce dossier
    delete S['attach-'+planningId];
    delete S['attach-'+planningId+'-results'];
    delete S['attach-'+planningId+'-search'];
    delete S['attach-'+planningId+'-loading'];
    await loadDossiersSansOf();
    loadPendingOfCount();
    render();
  }catch(e){
    toast(e.message||'Erreur enregistrement','error');
  }
}

function toggleAttachOfPicker(planningId){
  const key='attach-'+planningId;
  if(S[key]){
    delete S[key];
    delete S[key+'-results'];
    delete S[key+'-search'];
    delete S[key+'-loading'];
    render();
    return;
  }
  S[key]=true;
  S[key+'-search']='';
  // search initiale (vide → 20 plus récents)
  searchOfsForAttach(planningId, '');
}

function renderDossiersSansOfTab(){
  if(S.dossiersSansOfLoading){
    return h('div',{className:'card',style:{padding:'24px',textAlign:'center',color:'var(--muted)'}},'Chargement…');
  }
  const items=S.dossiersSansOf||[];
  if(items.length===0){
    return h('div',{className:'card',style:{padding:'24px',textAlign:'center',color:'var(--muted)'}},
      h('div',{style:{fontSize:'15px',fontWeight:600,color:'var(--text2)',marginBottom:'6px'}},'Aucun dossier sans OF'),
      h('div',null,'Tous les dossiers actifs ont au moins un OF lié.')
    );
  }
  // Un seul onglet, trois groupes (29/11/2026) : les OF trouvés à confirmer
  // (ex-« Mappings à valider »), les dossiers sans OF trouvé, les réservations.
  const idsAmbigus=new Set((S.pendingOfMappings||[]).map(x=>Number(x.planning_id)));
  const reservations=items.filter(it=>it.reservation&&!idsAmbigus.has(Number(it.planning_id)));
  const sansOf=items.filter(it=>!it.reservation&&!idsAmbigus.has(Number(it.planning_id)));
  const busy=!!S.relinkRunning;
  const intro=h('div',{style:{marginBottom:'16px',padding:'12px 16px',background:'var(--accent-bg)',border:'1px solid var(--border)',borderRadius:'10px',fontSize:'13px',color:'var(--text2)',lineHeight:1.6}},
    h('div',{style:'display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap'},
      h('div',{style:'min-width:0;flex:1 1 240px'},
        h('div',{style:{fontWeight:600,color:'var(--text)',marginBottom:'4px'}},
          items.length+' dossier'+(items.length>1?'s':'')+' à produire sans OF relié'),
        h('div',null,'Confirmez les OF trouvés, créez ou cherchez l\'OF des autres. Les réservations attendent leur commande.')),
      h('button',{
        style:'padding:9px 16px;border-radius:8px;border:1px solid var(--border);background:var(--card);color:var(--text2);font-size:12px;font-weight:700;white-space:nowrap;'
             +'cursor:'+(busy?'wait':'pointer')+';opacity:'+(busy?'0.55':'1'),
        disabled:busy,
        onClick:relancerMappingAuto,
        title:'Relie chaque dossier pour lequel un seul OF est certain (simulation, puis application)'
      }, busy?'Rapprochement…':'↻ Relancer le rapprochement automatique')
    )
  );

  const carteDossier=it=>{
    const etatD=it.statut==='en_cours'?'en cours':(it.a_placer?'en fin de file · à positionner':'en attente');
    const head=h('div',{style:'display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap'},
      h('div',{style:'min-width:0'},
        h('div',{style:'display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:14px;font-weight:700;color:var(--text)'},
          it.reservation?h('span',null,'Réservation · numéro à venir ',h('span',{style:'font-weight:500;color:var(--muted)'},escHtml(it.reference||''))):escHtml(it.reference||it.numero_of||('#'+it.planning_id)),
          it.ref_produit?h('span',{style:'padding:1px 8px;border-radius:999px;font-size:11px;font-weight:700;color:var(--muted);border:1px solid var(--border)'},escHtml(it.ref_produit)):null),
        h('div',{style:'font-size:12px;color:var(--muted);margin-top:2px'},
          escHtml([it.client,it.machine,etatD,it.livraison?'livraison '+it.livraison:''].filter(Boolean).join(' · ')))
      ),
      h('div',{style:'display:flex;gap:8px;align-items:center;flex-wrap:wrap'},
        h('a',{href:'/planning?'+(it.machine_id?'machine='+encodeURIComponent(it.machine_id)+'&':'')+'dossier='+encodeURIComponent(it.planning_id),target:'_blank',rel:'noopener',
          style:'font-size:12px;color:var(--accent);font-weight:600;white-space:nowrap;text-decoration:none;margin-right:4px'},'Voir le dossier ↗'),
        h('button',{
          style:'padding:8px 14px;border-radius:8px;border:1px solid var(--border);background:var(--card);color:var(--text);cursor:pointer;font-size:12px;font-weight:600;white-space:nowrap',
          onClick:()=>ofChercherOfPourDossier(it)
        },'Chercher un OF'),
        h('button',{
          style:'padding:8px 14px;border-radius:8px;border:none;background:var(--accent);color:#fff;cursor:pointer;font-size:12px;font-weight:700;white-space:nowrap',
          title:'Nouvel OF prérempli depuis ce dossier (délai, commande, fiche)',
          onClick:()=>openOfDepuisDossier(Number(it.planning_id))
        },'Créer l\'OF')
      )
    );

    return h('div',{className:'card',style:{padding:'14px 18px',marginBottom:'12px'}}, head);
  };

  // Réservation (29/11/2026) : sans référence produit ni numéro, on la
  // reconnaît au client, au format et à la date de passage en machine. Tant
  // que la commande n'est pas là, rien ne pousse à créer l'OF : le geste
  // attendu est de relier l'OF quand la commande arrive.
  const jourCourt=iso=>{
    const d=new Date(String(iso)+'T12:00:00');
    return isNaN(d)?String(iso):d.toLocaleDateString('fr-FR',{weekday:'short',day:'numeric',month:'short'});
  };
  const delai=j=>j==null?'':(j<0?'date passée':(j===0?'aujourd\'hui':(j===1?'demain':'dans '+j+' j')));
  const nomCourt=n=>{ const m=String(n||'').trim().split(/\s+/); return m.length>1?m[0].charAt(0)+'. '+m.slice(1).join(' '):m[0]||''; };
  const fNum=n=>String(Number(Number(n).toFixed(1))).replace('.',',');
  const carteReservation=it=>{
    const urgent=!!it.urgent;
    const fmt=(it.format_l&&it.format_h)?'format '+fNum(it.format_l)+' × '+fNum(it.format_h):'';
    const passage=it.passage?'passe le '+jourCourt(it.passage)+' ('+delai(it.jours_avant_passage)+')'
      :(it.a_placer?'en fin de file · à positionner':'');
    const ligne1=[fmt,it.laize?'laize '+fNum(it.laize):'',it.machine,passage].filter(Boolean).join(' · ');
    const ligne2=[it.livraison?'livraison '+it.livraison:'',
      it.cree_par?'réservé par '+nomCourt(it.cree_par)+(it.created_at?' le '+String(it.created_at).slice(8,10)+'/'+String(it.created_at).slice(5,7):''):'']
      .filter(Boolean).join(' · ');
    const btn='padding:8px 14px;border-radius:8px;cursor:pointer;font-size:12px;font-weight:600;white-space:nowrap;';
    return h('div',{className:'card',style:{padding:'14px 18px',marginBottom:'12px',borderLeft:'3px solid '+(urgent?'var(--danger)':'var(--border)')}},
      h('div',{style:'display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap'},
        h('div',{style:'min-width:0;flex:1 1 320px'},
          h('div',{style:'display:flex;align-items:center;gap:8px;flex-wrap:wrap'},
            h('span',{style:'font-size:14px;font-weight:700;color:var(--text)'},it.client||'Client non renseigné'),
            h('span',{style:'padding:1px 8px;border-radius:999px;font-size:10px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--muted);border:1px solid var(--border)'},'Réservation'),
            urgent?h('span',{style:'font-size:12px;font-weight:700;color:var(--danger)'},
              it.jours_avant_passage<0?'Passée sans commande':'Commande attendue avant le '+jourCourt(it.passage)):null),
          ligne1?h('div',{style:'font-size:12px;color:var(--text2);margin-top:4px'},ligne1):null,
          ligne2?h('div',{style:'font-size:12px;color:var(--muted);margin-top:2px'},ligne2):null,
          it.exigences?h('div',{style:'font-size:12px;font-weight:600;color:var(--text2);margin-top:4px'},'Exigence : '+it.exigences):null),
        h('div',{style:'display:flex;gap:8px;align-items:center;flex-wrap:wrap'},
          h('a',{href:'/planning?'+(it.machine_id?'machine='+encodeURIComponent(it.machine_id)+'&':'')+'dossier='+encodeURIComponent(it.planning_id),target:'_blank',rel:'noopener',
            style:'font-size:12px;color:var(--accent);font-weight:600;white-space:nowrap;text-decoration:none;margin-right:4px'},'Voir le dossier ↗'),
          h('button',{type:'button',style:btn+'border:1px solid var(--border);background:var(--card);color:var(--text)',
            title:'La commande est arrivée et son OF existe : le relier à cette réservation',
            onClick:()=>ofChercherOfPourDossier(it)},'Relier son OF'),
          h('button',{type:'button',style:btn+'border:none;background:none;color:var(--muted);text-decoration:underline',
            title:'Créer l\'OF depuis cette réservation (une fois la commande reçue)',
            onClick:()=>openOfDepuisDossier(Number(it.planning_id))},'Créer l\'OF'))));
  };
  const resTriees=reservations.slice().sort((a,b)=>{
    const x=a.passage||'9999', y=b.passage||'9999';
    return x<y?-1:(x>y?1:0);
  });
  const nUrgentes=reservations.filter(r=>r.urgent).length;
  const jU=S.reservationUrgenceJours||7;

  // Un groupe à la fois, choisi par une bascule (29/11/2026). Sans choix :
  // le premier qui a des dossiers.
  const ambigus=S.pendingOfMappings||[];
  const groupes=[
    {cle:'trouves',      lib:'OF trouvés, à confirmer', n:ambigus.length,      aide:'Plusieurs OF ressemblent au dossier : le produit les départage.'},
    {cle:'aucun',        lib:'Aucun OF trouvé',         n:sansOf.length,       aide:'Créez l\'OF depuis le dossier, ou cherchez-le s\'il existe sous un autre numéro.'},
    {cle:'reservations', lib:'Réservations',            n:reservations.length, urgent:nUrgentes>0,
      aide:'Réservées au planning avant la commande. Quand la commande arrive, créez son OF depuis la commande ou reliez-le.'
        +(nUrgentes?' '+nUrgentes+(nUrgentes>1?' passent':' passe')+' en machine dans '+jU+' jours ou moins sans commande.':'')},
  ];
  const choisi=groupes.find(g=>g.cle===S.sansOfGroupe);
  const g=choisi||groupes.find(x=>x.n>0)||groupes[0];
  const bascule=h('div',{role:'tablist','aria-label':'Groupes de dossiers sans OF',
      style:'display:flex;gap:4px;padding:4px;margin-bottom:10px;width:fit-content;max-width:100%;box-sizing:border-box;flex-wrap:wrap;background:var(--bg);border:1px solid var(--border);border-radius:11px'},
    ...groupes.map(x=>h('button',{type:'button',role:'tab','aria-selected':x.cle===g.cle?'true':'false',
      onClick:()=>{ S.sansOfGroupe=x.cle; render(); },
      style:'display:inline-flex;align-items:center;gap:8px;border:none;padding:8px 14px;border-radius:8px;font:inherit;font-size:13px;font-weight:700;cursor:pointer;'+
        (x.cle===g.cle?'background:var(--card);color:var(--accent);box-shadow:0 1px 3px rgba(0,0,0,.12)':'background:none;color:var(--muted)')},
      x.lib,
      h('span',{style:'min-width:18px;padding:0 7px;border-radius:999px;font-size:11px;line-height:18px;text-align:center;'+
        (x.urgent?'background:var(--danger);color:var(--card)':(x.n?'background:var(--accent-bg);color:var(--accent)':'background:var(--border);color:var(--muted)'))},String(x.n)))));
  const vide=t=>h('div',{className:'card',style:{padding:'22px',textAlign:'center',color:'var(--muted)',fontSize:'13px'}},t);
  let corps;
  if(g.cle==='trouves') corps=ambigus.length?[renderPendingOfMappingsTab(true)]:[vide('Aucun dossier à confirmer : aucun OF ambigu.')];
  else if(g.cle==='aucun') corps=sansOf.length?sansOf.map(carteDossier):[vide('Tous les dossiers à produire ont un OF trouvé ou relié.')];
  else corps=resTriees.length?resTriees.map(carteReservation):[vide('Aucune réservation en attente de commande.')];
  return h('div',null, intro, bascule,
    h('div',{style:'font-size:12px;color:var(--muted);margin:0 2px 10px'},g.aide),
    ...corps);
}

function renderPendingOfMappingsTab(integre){
  if(S.pendingOfLoading){
    return h('div',{className:'card',style:{padding:'24px',textAlign:'center',color:'var(--muted)'}},'Chargement…');
  }
  const items=S.pendingOfMappings||[];
  if(items.length===0){
    return h('div',{className:'card',style:{padding:'24px',textAlign:'center',color:'var(--muted)'}},
      h('div',{style:{fontSize:'15px',fontWeight:600,color:'var(--text2)',marginBottom:'6px'}},'Aucun mapping à valider'),
      h('div',null,'Tous les plannings avec un numero_of sont liés automatiquement à un OF, ou n\'ont aucun OF candidat.')
    );
  }
  // Un seul candidat du même produit, choisissable : le produit a tranché
  // (28/11/2026, trois dossiers « 9932957 » à relier un par un). Il est
  // précoché, et « Relier tous les ✓ » les relie d'un clic.
  const surDe=it=>{ const l=(it.candidates||[]).filter(c=>c.meme_produit===true&&c.selectionnable!==false); return l.length===1?l[0]:null; };
  const surs=items.map(it=>[it,surDe(it)]).filter(x=>x[1]);
  const intro=h('div',{style:{marginBottom:'16px',padding:'12px 16px',background:'var(--accent-bg)',border:'1px solid var(--border)',borderRadius:'10px',fontSize:'13px',color:'var(--text2)',lineHeight:1.6}},
    h('div',{style:'display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap'},
      h('div',{style:'min-width:0;flex:1 1 320px'},
        integre?null:h('div',{style:{fontWeight:600,color:'var(--text)',marginBottom:'4px'}},
          items.length+' dossier'+(items.length>1?'s':'')+' à produire à associer'),
        '✓ même produit, × autre produit ; un OF déjà produit ne se choisit pas. Le lien suit les mêmes règles qu\'ailleurs, et les écarts éventuels se signalent ensuite au planning.'),
      surs.length?h('button',{
        style:'padding:9px 16px;border-radius:8px;border:none;background:var(--accent);color:#fff;font-size:12px;font-weight:700;white-space:nowrap;cursor:pointer',
        title:'Relie chaque dossier à son seul OF du même produit',
        onClick:function(e){ e.target.disabled=true; relierTousSurs(surs.map(x=>[x[0].planning_id,x[1].id])); }
      },'Relier tous les ✓ ('+surs.length+')'):null)
  );
  const pastille=(ok,txt)=>h('span',{style:'white-space:nowrap;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:700;'+
    (ok===true?'color:var(--success);border:1px solid var(--success)':ok===false?'color:var(--danger);border:1px solid var(--danger)':'color:var(--muted);border:1px solid var(--border)')},
    (ok===true?'✓ ':ok===false?'× ':'')+txt);

  const cards=items.map(it=>{
    const sur=surDe(it);
    const candRows=(it.candidates||[]).map(c=>{
      const dateImp=(c.date_import||'').slice(0,10)||'—';
      const choix=c.selectionnable!==false;
      return h('label',{
        style:'display:flex;align-items:center;gap:10px;padding:8px 10px;border:1px solid var(--border);border-radius:8px;margin-bottom:6px;background:var(--bg);'+(choix?'cursor:pointer':'cursor:not-allowed;opacity:.6'),
        title:choix?'':(c.note||'Non choisissable'),
      },
        h('input',{type:'checkbox','data-pending-plan':String(it.planning_id),value:String(c.id),disabled:!choix,checked:!!(sur&&sur.id===c.id),style:'margin:0;flex-shrink:0;cursor:pointer'}),
        h('div',{style:'flex:1;min-width:0'},
          h('div',{style:'display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-weight:600;color:var(--text);font-size:13px'},
            escHtml(c.of_numero||'—'), c.produit?pastille(c.meme_produit,c.produit):null),
          h('div',{style:'font-size:12px;color:var(--muted);margin-top:2px'},
            c.machine?escHtml(c.machine)+' · ':'',
            'importé ',dateImp,
            c.imported_by?' par '+escHtml(c.imported_by):''
          ),
          c.note?h('div',{style:'font-size:12px;margin-top:2px;font-weight:600;color:'+(choix?'var(--text2)':'var(--danger)')},escHtml(c.note)):null
        ),
        h('a',{href:'/prod?page=of&of='+encodeURIComponent(c.id),target:'_blank',rel:'noopener',
          onClick:e=>e.stopPropagation(),style:'font-size:12px;color:var(--accent);font-weight:600;white-space:nowrap;text-decoration:none'},'Voir l\'OF ↗')
      );
    });
    const a=it.apercu||{};
    const cellules=[['Client',a.client],['Prévu',a.debut?(a.debut+(a.fin?' → '+a.fin:'')):(it.a_placer?'en fin de file, à positionner':null)],
      ['Durée',a.duree],['Livraison',it.livraison],['Laize',a.laize],['Format',a.format],['Créé',a.cree],['Commentaire',a.commentaire]].filter(x=>x[1]);
    const apercu=h('div',{'data-apercu-dossier':String(it.planning_id),style:'display:none;margin:0 0 12px;padding:10px 12px;border-radius:8px;border:1px solid var(--border);background:var(--bg)'},
      h('div',{style:'display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:4px 14px'},
        ...cellules.map(x=>h('div',{style:'min-width:0'},
          h('div',{style:'font-size:10.5px;font-weight:700;text-transform:uppercase;letter-spacing:.4px;color:var(--muted)'},x[0]),
          h('div',{style:'font-size:12.5px;color:var(--text);overflow-wrap:anywhere'},escHtml(x[1]))))),
      h('a',{href:'/planning?'+(it.machine_id?'machine='+encodeURIComponent(it.machine_id)+'&':'')+'dossier='+encodeURIComponent(it.planning_id),target:'_blank',rel:'noopener',
        style:'display:inline-block;margin-top:6px;font-size:12px;color:var(--accent);font-weight:600'},'Ouvrir au planning ↗'));
    const etatD=it.statut==='en_cours'?'en cours':(it.a_placer?'en fin de file · à positionner':'en attente');

    return h('div',{className:'card',style:{padding:'16px 18px',marginBottom:'14px'}},
      h('div',{style:'display:flex;justify-content:space-between;align-items:flex-start;gap:16px;margin-bottom:12px;flex-wrap:wrap'},
        h('div',null,
          h('div',{style:'display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:14px;font-weight:700;color:var(--text)'},
            escHtml(it.reference||it.numero_of||'—'), it.ref_produit?pastille(null,it.ref_produit):null),
          h('div',{style:'font-size:12px;color:var(--muted);margin-top:2px'},
            [it.machine,etatD,it.livraison?'livraison '+it.livraison:''].filter(Boolean).join(' · '))
        ),
        h('div',{style:'display:flex;gap:8px;align-items:center;flex-wrap:wrap'},
          h('button',{
            style:'padding:8px 14px;border-radius:8px;border:1px solid var(--border);background:var(--card);color:var(--text2);cursor:pointer;font-size:12px;font-weight:600',
            onClick:function(e){
              const z=e.target.closest('.card').querySelector('[data-apercu-dossier]');
              if(!z) return;
              const ouvrir=z.style.display==='none';
              z.style.display=ouvrir?'':'none';
              e.target.textContent=ouvrir?'Masquer le dossier':'Voir le dossier';
            }
          },'Voir le dossier'),
          h('button',{
            style:'padding:8px 14px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--muted);cursor:pointer;font-size:12px;font-weight:600',
            title:'Ne pas relier : le dossier quitte cette liste et ne sera plus relié automatiquement',
            onClick:()=>submitOfMapping(it.planning_id, null)
          },'Ignorer'),
          h('button',{
            style:'padding:8px 14px;border-radius:8px;border:none;background:var(--accent);color:#fff;cursor:pointer;font-size:12px;font-weight:700',
            onClick:()=>{
              const boxes=document.querySelectorAll('[data-pending-plan="'+it.planning_id+'"]:checked');
              const ofIds=Array.from(boxes).map(b=>parseInt(b.value,10)).filter(x=>!isNaN(x));
              if(!ofIds.length){ toast('Cochez au moins un OF.','error'); return; }
              // Un OF d'un autre produit reste reliable (production groupée de
              // plusieurs modèles), mais jamais sans le dire (29/11/2026).
              const autres=(it.candidates||[]).filter(c=>ofIds.indexOf(Number(c.id))>=0&&c.meme_produit===false);
              (autres.length?prodConfirmer({title:'Autre produit',
                message:autres.map(c=>c.of_numero+' ('+c.produit+')').join(', ')+(autres.length>1?' ne sont pas':' n\'est pas')+' le produit du dossier ('+(it.ref_produit||'')+').',
                detail:'À ne faire que pour une production groupée de plusieurs modèles. Sinon, décochez '+(autres.length>1?'ces OF':'cet OF')+'.',
                confirmLabel:'Relier quand même'}):Promise.resolve(true))
                .then(ok=>{ if(ok) submitOfMappingRelier(it.planning_id, ofIds); });
            }
          },'Relier les OF cochés')
        )
      ),
      apercu,
      h('div',{style:'font-size:11px;color:var(--muted);font-weight:600;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:6px'},
        (it.candidates||[]).length+' OF candidat'+((it.candidates||[]).length>1?'s':'')),
      ...candRows
    );
  });

  return h('div',null, intro, ...cards);
}
/* Relier depuis « Mappings à valider » (28/11/2026) : la même route que la
   fenêtre OF et la liste des OF (règle des anciens OF, historique de la
   machine) ; les écarts se signalent ensuite par la concordance. */
/* « Chercher un OF » d'un dossier sans OF (29/11/2026) : une fenêtre de
   recherche plutôt qu'une longue liste dépliée dans la page. Elle ouvre sur
   les OF qui ressemblent au dossier, puis cherche à la frappe. Chaque OF
   porte son produit (✓ / ×) et son état ; « Relier » passe par la route
   commune, avec confirmation pour un autre produit. */
function ofChercherOfPourDossier(it){
  const fond=document.createElement('div');
  fond.style.cssText='position:fixed;inset:0;z-index:10050;background:rgba(15,23,42,.45);display:flex;align-items:flex-start;justify-content:center;padding:6vh 16px;box-sizing:border-box';
  fond.innerHTML='<div role="dialog" aria-label="Chercher un OF" style="width:min(680px,100%);height:min(640px,86vh);display:flex;flex-direction:column;background:var(--card);border:1px solid var(--border);border-radius:14px;overflow:hidden">'+
    '<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;padding:16px 18px;border-bottom:1px solid var(--border)"><div style="min-width:0">'+
      '<div style="font-size:15px;font-weight:700;color:var(--text)">Chercher l\'OF du dossier '+escHtml(it.reference||it.numero_of||('#'+it.planning_id))+'</div>'+
      '<div style="font-size:12px;color:var(--muted);margin-top:2px">'+escHtml([it.ref_produit,it.client,it.machine,it.livraison?'livraison '+it.livraison:''].filter(Boolean).join(' · '))+'</div></div>'+
      '<button type="button" data-fermer aria-label="Fermer" style="border:none;background:none;color:var(--muted);font-size:20px;cursor:pointer">×</button></div>'+
    '<div style="padding:12px 18px 0"><input type="search" data-q autocomplete="off" placeholder="N° d\'OF, référence produit, machine…" style="width:100%;height:38px;box-sizing:border-box;background:var(--bg);border:1px solid var(--border);border-radius:9px;padding:0 12px;color:var(--text);font:inherit;font-size:13px;outline:none"></div>'+
    '<div data-titre style="font-size:11px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;color:var(--muted);padding:12px 18px 6px"></div>'+
    '<div data-liste style="flex:1;min-height:0;overflow-y:auto;padding:0 18px 16px"></div></div>';
  document.body.appendChild(fond);
  const q=fond.querySelector('[data-q]'), liste=fond.querySelector('[data-liste]'), titre=fond.querySelector('[data-titre]');
  const msg=t=>'<div style="padding:24px;text-align:center;color:var(--muted);font-size:13px">'+t+'</div>';
  let lignes=[], jeton=0, deb=null;
  const pastille=o=>!o.produit?'':'<span style="white-space:nowrap;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:700;'+
    (o.meme_produit===true?'color:var(--success);border:1px solid var(--success)">✓ ':o.meme_produit===false?'color:var(--danger);border:1px solid var(--danger)">× ':'color:var(--muted);border:1px solid var(--border)">')+escHtml(o.produit)+'</span>';
  const peindre=function(){
    liste.innerHTML=lignes.length?lignes.map(function(o,i){
      const choix=o.selectionnable!==false;
      const infos=[o.machine,o.delai?'délai '+o.delai:'',o.cree_le?'créé le '+o.cree_le+(o.par?' par '+o.par:''):''].filter(Boolean).join(' · ');
      return '<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:10px 12px;margin-bottom:6px;border:1px solid var(--border);border-radius:10px;background:var(--bg);opacity:'+(choix?'1':'.6')+'">'+
        '<div style="min-width:0"><div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:13px;font-weight:700;color:var(--text)">'+escHtml(o.of_numero||('#'+o.id))+pastille(o)+
          (o.raison?'<span style="padding:1px 7px;border-radius:999px;font-size:11px;font-weight:600;color:var(--text2);border:1px solid var(--border)">'+escHtml(o.raison)+'</span>':'')+'</div>'+
        '<div style="font-size:12px;color:var(--muted);margin-top:2px">'+escHtml(infos||'—')+'</div>'+
        (o.note?'<div style="font-size:12px;margin-top:2px;font-weight:600;color:'+(choix?'var(--text2)':'var(--danger)')+'">'+escHtml(o.note)+'</div>':'')+'</div>'+
        '<span style="display:flex;gap:6px;flex-shrink:0"><a href="/prod?page=of&of='+encodeURIComponent(o.id)+'" target="_blank" rel="noopener" style="padding:7px 10px;border-radius:8px;border:1px solid var(--border);background:var(--card);color:var(--text2);font-size:12px;font-weight:600;text-decoration:none">Voir ↗</a>'+
        '<button type="button" data-relier="'+i+'" '+(choix?'':'disabled')+' style="padding:7px 14px;border-radius:8px;border:none;background:var(--accent);color:#fff;font:inherit;font-size:12px;font-weight:700;cursor:'+(choix?'pointer':'not-allowed')+';opacity:'+(choix?'1':'.5')+'">Relier</button></span></div>';
    }).join(''):msg(q.value.trim()?'Aucun OF pour « '+escHtml(q.value.trim())+' »':'Aucun OF ne ressemble à ce dossier : cherchez par numéro.');
  };
  const charger=async function(){
    const t=q.value.trim(), j=++jeton;
    liste.innerHTML=msg('Recherche…');
    try{
      if(t){
        const r=await api('/api/of/planning/dossier/'+encodeURIComponent(it.planning_id)+'/recherche?q='+encodeURIComponent(t));
        if(j!==jeton) return;
        lignes=(r&&r.items)||[]; titre.textContent='Résultats';
      }else{
        const r=await api('/api/of/planning/dossier/'+encodeURIComponent(it.planning_id));
        if(j!==jeton) return;
        lignes=(r&&r.suggestions)||[]; titre.textContent='OF qui ressemblent au dossier';
      }
      peindre();
    }catch(e){ if(j===jeton) liste.innerHTML=msg(escHtml(e.message||'Recherche impossible.')); }
  };
  const fermer=function(){ fond.remove(); document.removeEventListener('keydown',clavier,true); };
  const clavier=function(e){ if(e.key==='Escape'){ e.stopPropagation(); if(q.value){ q.value=''; charger(); } else fermer(); } };
  document.addEventListener('keydown',clavier,true);
  q.addEventListener('input',function(){ clearTimeout(deb); deb=setTimeout(charger,220); });
  fond.addEventListener('click',async function(e){
    if(e.target===fond||(e.target.closest&&e.target.closest('[data-fermer]'))){ fermer(); return; }
    const b=e.target.closest&&e.target.closest('[data-relier]');
    if(!b) return;
    const o=lignes[Number(b.getAttribute('data-relier'))];
    if(!o) return;
    if(o.meme_produit===false){
      fond.style.display='none';
      const ok=await prodConfirmer({title:'Autre produit',
        message:(o.of_numero||'')+' ('+o.produit+') n\'est pas le produit du dossier ('+(it.ref_produit||'')+').',
        detail:'À ne faire que pour une production groupée de plusieurs modèles.',confirmLabel:'Relier quand même'});
      fond.style.display='';
      if(!ok) return;
    }
    b.disabled=true; b.textContent='…';
    try{
      const r=await api('/api/of/'+encodeURIComponent(o.id)+'/planning',{method:'POST',
        body:JSON.stringify({action:'relier',entry_id:Number(it.planning_id),champs:[]})});
      toast((r&&r.message)||'OF relié au dossier.','success');
      fermer();
      await Promise.all([loadDossiersSansOf(),loadPendingOfMappings()]);
      loadPendingOfCount();
      render();
    }catch(err){ b.disabled=false; b.textContent='Relier'; toast(err.message||'Rattachement impossible.','error'); }
  });
  charger();
  requestAnimationFrame(()=>q.focus());
}
async function relierTousSurs(paires){
  let ok=0; const erreurs=[];
  for(const [pid,oid] of paires){
    try{
      await api('/api/of/'+encodeURIComponent(oid)+'/planning',{method:'POST',
        body:JSON.stringify({action:'relier',entry_id:pid,champs:[]})});
      ok++;
    }catch(e){ erreurs.push(e.message||('Dossier #'+pid)); }
  }
  if(ok) toast(ok>1?ok+' dossiers reliés à leur OF.':'Dossier relié à son OF.','success');
  if(erreurs.length) toast(erreurs.length+' échec'+(erreurs.length>1?'s':'')+' : '+erreurs[0],'error');
  await loadPendingOfMappings();
  try{ await loadDossiersSansOf(); }catch(e){}
  loadPendingOfCount();
  render();
}
async function submitOfMappingRelier(planningId, ofIds){
  let ok=0; const erreurs=[];
  for(const id of ofIds){
    try{
      await api('/api/of/'+encodeURIComponent(id)+'/planning',{method:'POST',
        body:JSON.stringify({action:'relier',entry_id:planningId,champs:[]})});
      ok++;
    }catch(e){ erreurs.push(e.message||('OF #'+id)); }
  }
  if(ok) toast(ok>1?ok+' OF reliés au dossier.':'OF relié au dossier.','success');
  if(erreurs.length) toast(erreurs[0],'error');
  await loadPendingOfMappings();
  try{ await loadDossiersSansOf(); }catch(e){}
  loadPendingOfCount();
  render();
}
function _csvEscape(v){
  if(v==null) return '';
  const s=String(v);
  if(s.includes(';')||s.includes('"')||s.includes('\n')||s.includes('\r'))
    return '"'+s.replace(/"/g,'""')+'"';
  return s;
}
function _downloadCsv(filename, headers, cols, rows){
  const lines=[headers.join(';')];
  for(const r of rows){
    lines.push(cols.map(c=>_csvEscape(r[c])).join(';'));
  }
  const csv='\ufeff'+lines.join('\r\n');
  const blob=new Blob([csv],{type:'text/csv;charset=utf-8'});
  const a=document.createElement('a');
  a.href=URL.createObjectURL(blob);
  a.download=filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove();},800);
}
async function exportFichesCsv(){
  try{
    const q=encodeURIComponent(S.ficheSearch||'');
    const all=[];
    let offset=0;
    const limit=200;
    while(true){
      const url='/api/fiches-techniques/list?limit='+limit+'&offset='+offset+(q?'&q='+q:'');
      const data=await api(url);
      const rows=Array.isArray(data.rows)?data.rows:[];
      all.push(...rows);
      if(rows.length<limit||all.length>=(data.total||0)) break;
      offset+=limit;
    }
    if(!all.length){toast('Aucune fiche à exporter.','info');return;}
    const cols=['id','reference','designation','client','format','eti_laize','eti_longueur','support','matiere','machine','nb_couleurs','source','date_import'];
    const headers=['ID','Référence','Désignation','Client','Format','Laize eti. (mm)','Longueur eti.','Support','Matière','Machine','Nb couleurs','Source','Date import'];
    const ymd=new Date().toISOString().slice(0,10);
    _downloadCsv('fiches_techniques_'+ymd+'.csv',headers,cols,all);
    toast(all.length+' fiche'+(all.length>1?'s':'')+' exportée'+(all.length>1?'s':'')+'.');
  }catch(e){
    toast(e.message||'Erreur export.','error');
  }
}
async function exportOfCsv(){
  try{
    const q=encodeURIComponent(S.ofSearch||'');
    const all=[];
    let offset=0;
    const limit=200;
    while(true){
      const url='/api/of/list?limit='+limit+'&offset='+offset+(q?'&q='+q:'');
      const data=await api(url);
      const rows=Array.isArray(data.rows)?data.rows:[];
      all.push(...rows);
      if(rows.length<limit||all.length>=(data.total||0)) break;
      offset+=limit;
    }
    if(!all.length){toast('Aucun OF à exporter.','info');return;}
    const cols=['id','of_numero','reference','machine','delai_client','format','date_creation','qte_etiquettes','qte_bobines','metrage','matiere','conditionnement','outil_1_numero','nb_mandrins','nb_cartons','nb_tubes','statut','date_import','imported_by'];
    const headers=['ID','OF n°','Référence','Machine','Délai client','Format','Date création','Qté étiquettes','Qté bobines','Métrage','Matière','Conditionnement','Outil 1','Nb mandrins','Nb cartons','Nb tubes','Statut','Date import','Importé par'];
    const ymd=new Date().toISOString().slice(0,10);
    _downloadCsv('of_imports_'+ymd+'.csv',headers,cols,all);
    toast(all.length+' OF exporté'+(all.length>1?'s':'')+'.');
  }catch(e){
    toast(e.message||'Erreur export.','error');
  }
}
/* Rouvrir une modale la reconstruit entièrement : sans cela, tout ce qui a
   été tapé et pas encore enregistré disparaît dès qu'on ouvre le sélecteur de
   commandes ou qu'on cherche un article. On relève donc les champs du DOM
   avant chaque re-render, et les fabriques de champs repartent de ce relevé. */
function captureSaisie(prefixe,m){
  if(!m) return;
  m._dom=m._dom||{};
  document.querySelectorAll('[id^="'+prefixe+'"]').forEach(el=>{
    if(el.tagName==='INPUT'||el.tagName==='TEXTAREA'||el.tagName==='SELECT'){
      m._dom[el.id]=el.value;
    }
  });
}

async function openOfEditModal(row){
  // Une ligne sans id, c'est une création. La modale est la même : ce sont
  // les mêmes champs, et l'ADV qui crée un OF corrige les mêmes cases que
  // celle qui en relit un. Seuls le titre, le bouton et la route changent.
  //
  // Sur un OF existant on RECHARGE la ligne complète. Celle du tableau ne
  // porte qu'une vingtaine de colonnes sur soixante : ouvrir la modale
  // dessus affichait vides la laize, la glassine, la réf. adhésif et tout
  // l'outillage — et « Enregistrer » les écrivait à NULL.
  let plein=row;
  if(row&&row.id){
    try{
      plein=await api('/api/of/'+row.id);
    }catch(e){
      toast(e.message||'Chargement de l\'OF impossible.','error');
      return;
    }
  }
  const ouvert={...plein};
  ofeLireCorriges(ouvert);
  set({ofEditModal:ouvert});
  renderOfEditModal();
  // Un OF existant ne stocke pas sa fiche : on la retrouve comme l'aperçu,
  // pour que l'étape 2 la montre et que le nombre d'étiquettes recalcule.
  if(plein&&plein.id){
    api('/api/of/'+plein.id+'/scans').then(function(r){
      const m=S.ofEditModal;
      if(!m||m.id!==plein.id||!r||!(r.scans||[]).length) return;
      captureSaisie('ofe-',m);
      m._scans=r.scans;
      set({ofEditModal:m});
      renderOfEditModal();
    }).catch(function(){});
    api('/api/of/'+plein.id+'/fiche').then(function(r){
      const m=S.ofEditModal;
      if(!m||m.id!==plein.id||!r||!r.fiche) return;
      captureSaisie('ofe-',m);
      m._fiche=r.fiche;
      // OF antérieur au nombre de fronts : celui de sa fiche.
      if(m.nb_fronts==null&&r.fiche.nb_fronts){
        m.nb_fronts=Math.round(r.fiche.nb_fronts);
        m._dom['ofe-nb-fronts']=String(m.nb_fronts);
      }
      set({ofEditModal:m});
      renderOfEditModal();
      // Une saisie faite avant l'arrivée de la fiche n'a rien pu recalculer.
      if(m._modifie) ofeRecalculer();
    }).catch(function(){});
    // Les dates de ses commandes, pour les proposer aussi en modification.
    api('/api/rvgi/rattachements/of/'+plein.id+'?piece=commande').then(function(ra){
      const l=((ra&&ra.rattachements)||[]).map(x=>({numero:x.numero,ligne:x.ligne,qte:x.qte}));
      if(!l.length) return null;
      return api('/api/of/depuis-commandes?c='+encodeURIComponent(JSON.stringify(l))+'&of_id='+encodeURIComponent(plein.id));
    }).then(function(r){
      const m=S.ofEditModal;
      if(!r||!m||m.id!==plein.id) return;
      captureSaisie('ofe-',m);
      m._cmdInfo=r;
      set({ofEditModal:m});
      renderOfEditModal();
    }).catch(function(){});
  }
}
function openOfCreateModal(){
  // La date de création est celle du jour, comme dans Access.
  const d=new Date();
  const iso=d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
  const m={_commandes:[],date_creation:iso};
  // Tout découle de la commande : « Créer un OF » ouvre d'abord le choix des
  // commandes, et la fenêtre OF n'apparaît qu'ensuite, déjà remplie. Un
  // formulaire vide donnait l'impression d'avoir dix cases à saisir quand il
  // n'y a qu'un choix à faire (15/11/2026). « OF sans commande » ouvre la
  // fenêtre pour un OF de stock ou de marché.
  if(!window.MysRvgiPicker){ openOfEditModal(m); return; }
  ofeChoisirCommandes(m,true);
}
window.openOfCreateModal = openOfCreateModal;

/* Nouvel OF prérempli depuis un dossier du planning (22/11/2026). Le panneau
   OF d'un dossier sans OF y envoie par l'adresse `?page=of&of=dossier-<id>`.
   Le numéro et le délai du dossier sont posés comme tapés : les commandes ne
   les réécrivent pas. Les commandes du dossier remplissent la quantité ; la
   fiche est celle du produit pour sa machine. L'étape 4 retrouve ensuite le
   dossier et propose de le relier. */
async function openOfDepuisDossier(entryId){
  let r=null;
  try{ r=await api('/api/of/planning/dossier/'+encodeURIComponent(entryId)); }
  catch(e){ toast(e.message||'Dossier introuvable.','error'); return; }
  const d=new Date();
  const iso=d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
  const dos=r.dossier||{};
  if(r.commande_retrouvee) toast('Commande '+r.commande_retrouvee+' retrouvée d\'après le numéro du dossier.','info');
  // `_dossierDepart` : l'étape 4 propose ce dossier même sans numéro ni
  // commande en commun (réservation « ???? »).
  const m={_commandes:(r.commandes||[]).map(l=>({numero:l.numero,ligne:l.ligne,qte:l.qte})),date_creation:iso,_dom:{},_dossierDepart:Number(entryId)||null};
  if(dos.reservation) toast('Réservation sans numéro : saisissez le numéro de l\'OF, il remplacera « '+(dos.reference||'')+' » au planning.','info');
  if(dos.numero_of){ m.of_numero=dos.numero_of; m._dom['ofe-numero']=dos.numero_of; }
  if(dos.date_livraison){ m.delai_client=dos.date_livraison; m._dom['ofe-delai']=dos.date_livraison; }
  await openOfEditModal(m);
  const ouvert=S.ofEditModal;
  if(!ouvert) return;
  if(ouvert._commandes.length) await ofeDepuisCommandes(ouvert);
  if(S.ofEditModal===ouvert&&!ouvert._fiche&&r.fiche&&r.fiche.id) await ofeChoisirFiche(r.fiche.id);
  if(S.ofEditModal===ouvert&&!ouvert._fiche) toast('Choisissez la fiche technique de l\'OF.','info');
}
window.openOfDepuisDossier = openOfDepuisDossier;

/* Colonne de `of_imports` -> champ de la modale OF. Même rôle que
   FCE_CHAMPS pour la fiche technique. Les `*_ref_id` n'y sont pas : ils ne
   vivent pas dans le DOM, ils se posent sur la modale. */
const OFE_CHAMPS = {
  reference:'ofe-reference', format:'ofe-format', machine:'ofe-machine',
  laize:'ofe-laize', matiere:'ofe-matiere', glassine:'ofe-glassine',
  adhesif_label:'ofe-adhesif-label', ref_adhesif:'ofe-ref-adhesif',
  qte_adhesif_g:'ofe-qte-adhesif-g', qte_adhesif_kg:'ofe-qte-adhesif-kg',
  qte_au_mille:'ofe-qte-mille', nb_levees:'ofe-nb-levees', nb_fronts:'ofe-nb-fronts',
  conditionnement:'ofe-cond', tolerance:'ofe-tolerance',
  cartons_type:'ofe-cartons-type', mandrins_dia:'ofe-mandrins-dia',
  mandrin_longueur:'ofe-mandrin-longueur', cales_sachets:'ofe-cales',
  palette_type:'ofe-palette-type',
  outil_1_numero:'ofe-outil1-numero', outil_1_forme:'ofe-outil1-forme',
  outil_1_hauteur:'ofe-outil1-hauteur', outil_1_angle:'ofe-outil1-angle',
  outil_1_mag:'ofe-outil1-mag', outil_1_cp:'ofe-outil1-cp',
  outil_2_numero:'ofe-outil2-numero', outil_2_hauteur:'ofe-outil2-hauteur',
  outil_2_forme:'ofe-outil2-forme', outil_2_cp:'ofe-outil2-cp',
  particularites:'ofe-particularites', observations:'ofe-observations',
};

const OFE_REFS = ['matiere_ref_id','glassine_ref_id','adhesif_ref_id',
                  'carton_ref_id','mandrin_ref_id','palette_ref_id'];

/* Reprend l'article de la commande rattachée.

   Une ligne de commande RVGI porte un article, et l'article porte la moitié
   de l'OF : machine, laize, matière, adhésif, outillage, conditionnement.
   Les retaper à la main revient à recopier ce que l'ERP sait déjà — avec le
   risque d'écart que ça suppose.

   On ne remplit que les cases VIDES, et seulement si les lignes cochées
   portent UN SEUL article : deux articles dans un même OF, c'est un choix de
   regroupement que l'ADV a fait en connaissance de cause, et prendre l'un
   des deux au hasard serait pire que ne rien faire. */
async function ofeReprendreArticle(lignes){
  const m=S.ofEditModal;
  if(!m) return;
  // Une ligne « FR/FRAIS_DE_CLICHE » n'est pas un produit : même règle que
  // le serveur (of_proposition._article_produit).
  const articles=[...new Set((lignes||[])
    .map(l=>(l.vu_article||'').trim()).filter(a=>/^\d+\/\d+$/.test(a)))];
  if(!articles.length) return;
  if(articles.length>1){
    toast(articles.length+' articles différents sur les lignes cochées — '+
          'rien n\'a été pré-rempli.','info');
    return;
  }
  const bouts=articles[0].split('/');
  if(bouts.length!==2) return;
  let p=null;
  try{
    p=await api('/api/rvgi/article/'+encodeURIComponent(bouts[0].trim())+
                '/'+encodeURIComponent(bouts[1].trim())+'/of');
  }catch(e){
    toast("Article "+articles[0]+" inconnu du miroir RVGI — rien n'a été pré-rempli.",'info');
    return;
  }
  m._dom=m._dom||{};
  let posés=0;
  Object.keys(p.champs||{}).forEach(function(col){
    if(OFE_REFS.indexOf(col)>=0){
      if(!m[col]){ m[col]=p.champs[col]; posés++; }
      return;
    }
    const id=OFE_CHAMPS[col];
    if(!id) return;
    const val=p.champs[col];
    if(val==null||val==='') return;
    const actuel=m._dom[id]!==undefined?m._dom[id]:m[col];
    if(actuel===undefined||actuel===null||String(actuel).trim()===''){
      m._dom[id]=String(val);
      m[col]=val;
      posés++;
    }
  });
  m._rvgiOf=p;
  toast('Article '+p.article.reference+' — '+posés+' champ'+(posés>1?'s':'')+
        ' repris de MyERP.');
}

/* Sélecteur de commandes RVGI depuis la modale OF.

   En modification, l'OF a un id : le sélecteur enregistre lui-même côté
   serveur. En création il n'y en a pas encore, donc on garde la sélection
   dans la modale et elle part avec le POST — c'est le même mécanisme que le
   planning utilise pour un dossier qui n'existe pas encore. */
async function ofeChoisirCommandes(mDepart,premier){
  const m=mDepart||S.ofEditModal;
  if(!m) return;
  // OF existant : le sélecteur REMPLACE la sélection enregistrée. Sans la
  // reprise de ce qui est déjà rattaché, cocher une commande en plus
  // détachait toutes les autres.
  let deja;
  if(m.id){
    try{
      const ra=await api('/api/rvgi/rattachements/of/'+encodeURIComponent(m.id)+'?piece=commande');
      deja=((ra&&ra.rattachements)||[]).map(x=>({numero:x.numero,ligne:x.ligne,qte:x.qte}));
    }catch(e){ deja=undefined; }
  }
  if(!window.MysRvgiPicker){toast('Sélecteur RVGI indisponible.','error');return;}
  if(!premier) captureSaisie('ofe-',m);
  m.of_numero=(m._dom&&m._dom['ofe-numero']!==undefined)?m._dom['ofe-numero']:m.of_numero;
  // Le produit de l'OF : celui de la fiche choisie, sinon celui des
  // commandes déjà cochées. Le sélecteur s'ouvre sur lui (toutes les
  // commandes ouvertes du même produit) et marque les lignes d'un autre.
  const produit=(m._fiche&&m._fiche.reference?String(m._fiche.reference).split(' - ')[0].trim():'')
    ||(m._cmdInfo&&m._cmdInfo.article)||'';
  MysRvgiPicker.ouvrir({
    mode:'commande',
    objet:'of',
    objetId:m.id||null,
    // En création rien n'est encore enregistré : la sélection en cours
    // revient cochée, sinon « Modifier les commandes » repartait de zéro.
    initial:m.id?deja:(m._commandes||[]),
    produit:/^\d+\/\d+$/.test(produit)?produit:null,
    unProduit:true,
    recherche:(produit&&!m.id?produit:(m.of_numero||'')).trim(),
    titre:premier?'Nouvel OF':undefined,
    libelleRien:m.id?undefined:'OF de stock ou de marché (sans commande)',
    // Partir d'un dossier déjà au planning (26/11/2026) : sa commande, son
    // délai et sa fiche remplissent l'OF.
    // Ou partir d'un dossier déjà au planning (bascule « Depuis le
    // planning », 26/11/2026) : son délai, sa commande et sa fiche
    // remplissent l'OF.
    libelleVue:'Depuis une commande',
    vues:(premier&&!m.id)?(function(){
      let charge=null;
      const lire=()=>charge||(charge=api('/api/of-planning/dossiers-sans-of'));
      return [{libelle:'Depuis le planning',
        compter:()=>lire().then(r=>((r&&r.items)||[]).length),
        monter:(el,ctx)=>ofeDossiersMonter(el,ctx,lire())}];
    })():undefined,
    onValider:function(res){
      if(!m.id && res && res.etat==='a_rattacher'){
        // OF sans commande (stock, marché, reliquat) : la fenêtre s'ouvre
        // sur le numéro à saisir et la fiche à choisir.
        m._commandes=[];
        m._cmdInfo=null;
        set({ofEditModal:m});
        renderOfEditModal();
        requestAnimationFrame(function(){ const el=document.getElementById('ofe-numero'); if(el) el.focus(); });
        return;
      }
      const cleCmd=l=>(l||[]).map(x=>x.numero+':'+(x.ligne==null?'':x.ligne)+':'+(x.qte==null?'':x.qte)).sort().join(',');
      if(!m.id&&m._fiche&&cleCmd(m._commandes)!==cleCmd((res&&res.lignes)||[])){
        // D'autres commandes, c'est un autre OF : il repart de zéro.
        const nouvelles=(res&&res.lignes)||[];
        ofeConfirmerRemiseAZero(m,'Changer les commandes').then(function(ok){
          if(!ok) return;
          const ref=res&&res.reference;
          ofeRemettreSurCommandes(m,nouvelles);
          if(ref&&!(m.of_numero||'').trim()){ m.of_numero=ref; m._numeroPropose=ref; m._dom['ofe-numero']=ref; }
        });
        return;
      }
      m._commandes=(res&&res.lignes)||[];
      // Le numéro d'OF suit la même règle que la référence d'un dossier : il
      // se propose depuis les commandes. On ne l'impose jamais — un numéro
      // déjà saisi reste celui de l'ADV.
      // Un numéro proposé suit les commandes ; un numéro tapé à la main ne
      // bouge plus. Sans ça, ajouter 9932860 et 861 laissait « 9932858 ».
      const actuel=(m.of_numero||'').trim();
      if(res && res.reference && (!actuel || actuel===m._numeroPropose)){
        m.of_numero=res.reference;
        m._numeroPropose=res.reference;
        if(m._dom) m._dom['ofe-numero']=res.reference;
      }
      set({ofEditModal:m});
      renderOfEditModal();
      // Le sélecteur calcule son numéro 220 ms après la dernière case cochée :
      // un « Valider » plus rapide partait sans. On le redemande au serveur,
      // qui porte la même règle de nommage.
      if(!m.id && m._commandes.length && !(res&&res.reference) &&
         (!(m.of_numero||'').trim() || (m.of_numero||'').trim()===m._numeroPropose)) ofeProposerNumero(m);
      // La reprise se fait APRÈS le rendu : elle est asynchrone, et l'écran
      // ne doit pas attendre le miroir pour montrer les commandes cochées.
      // En création, la commande désigne d'abord la FICHE technique (son
      // article est la clé produit) ; la fiche de fabrication RVGI n'est
      // qu'un repli quand aucune fiche n'existe.
      // En création, la fiche technique est obligatoire : la fiche de
      // fabrication RVGI n'a plus de rôle à jouer, et son message « 2 articles
      // différents » contredisait celui de la fiche (15/11/2026).
      // En modification aussi : numéro proposé, liens « Voir la commande »,
      // dates, conversions. Une valeur déjà saisie n'est jamais remplacée ;
      // la fiche de fabrication RVGI reste le repli quand aucune fiche
      // technique ne correspond.
      if(m.id) ofeDepuisCommandes(m).then(function(fait){
        if(!fait) ofeReprendreArticle(m._commandes).then(()=>renderOfEditModal());
      });
      else ofeDepuisCommandes(m);
    },
  });
}
window.ofeChoisirCommandes = ofeChoisirCommandes;
/* « Prendre à la place » : remplace la ligne de frais cochée par la ligne
   produit de la même commande (26/11/2026). Le reste suit comme après le
   sélecteur : numéro proposé, fiche, quantité, délai. */
async function ofePrendreLigne(numero,ligne){
  const m=S.ofEditModal;
  if(!m) return;
  const cle=x=>String(x.numero)+':'+(x.ligne==null?'':x.ligne);
  const hors=new Set(((m._cmdInfo||{}).hors_produit||[]).map(cle));
  const garde=(m._commandes||[]).filter(c=>!hors.has(cle(c)));
  const neuve={numero:String(numero),ligne:ligne==null?null:Number(ligne),qte:null};
  if(!garde.some(c=>cle(c)===cle(neuve))) garde.push(neuve);
  captureSaisie('ofe-',m);
  m._commandes=garde;
  set({ofEditModal:m});
  renderOfEditModal();
  ofeProposerNumero(m);
  await ofeDepuisCommandes(m);
}
window.ofePrendreLigne = ofePrendreLigne;

async function ofeProposerNumero(m){
  const lignes=(m._commandes||[]).map(c=>c.numero+':'+(c.ligne==null?'':c.ligne)).join(',');
  let r=null;
  try{ r=await api('/api/rvgi/reference?lignes='+encodeURIComponent(lignes)); }catch(e){ return; }
  if(S.ofEditModal!==m||!r||!r.reference) return;
  const el=document.getElementById('ofe-numero');
  if(el&&el.value.trim()&&el.value.trim()!==m._numeroPropose) return;
  if(el) el.value=r.reference;
  m.of_numero=r.reference;
  m._numeroPropose=r.reference;
  m._dom=m._dom||{};
  m._dom['ofe-numero']=r.reference;
  ofeApercuPlusTard(m);
}

/* Référence matière d'un OF.

   Le texte imprimé sur l'OF est la désignation de la référence choisie : le
   serveur le réécrit lui-même à l'enregistrement (voir _appliquer_references).
   On le garde ici dans un champ caché pour que l'OF importé d'Access, qui n'a
   qu'un libellé et aucune référence, ne le perde pas en passant par la modale. */
function ofeChoisirRef(famille, colId, domId, colTxt){
  const m=S.ofEditModal;
  if(!m) return;
  if(!window.MysRefMatiere){toast('Sélecteur de référence indisponible.','error');return;}
  captureSaisie('ofe-',m);
  MysRefMatiere.ouvrir({
    famille: famille,
    valeur: m[colTxt]||'',
    refId: m[colId]||null,
    onChoisir: function(r){
      ofeMemoriser(m);
      ofeNoterModif(m,domId,(m._dom&&m._dom[domId]!==undefined)?m._dom[domId]:(m[colTxt]||''),r.designation,m[colId]||null);
      m[colId]=r.id;
      m[colTxt]=r.designation;
      m._dom=m._dom||{};
      m._dom[domId]=r.designation;
      if(colId==='mandrin_ref_id'){ m._manuels=m._manuels||{}; m._manuels[domId]=true; }
      m._modifie=true;
      set({ofEditModal:m});
      renderOfEditModal();
      // Le mandrin change les tubes, l'adhésif son grammage.
      if(colId==='mandrin_ref_id'||colId==='adhesif_ref_id') ofeRecalculer();
      if(r.brouillon) toast('Référence créée en brouillon — à compléter dans MyStock.','info');
    },
    // Glassine ponctuelle : texte libre sur l'OF, rien n'est créé ni relié.
    // Le serveur garde le texte quand l'id est vide (_appliquer_references).
    onLibre: famille==='glassine' ? function(texte){
      ofeMemoriser(m);
      ofeNoterModif(m,domId,(m._dom&&m._dom[domId]!==undefined)?m._dom[domId]:(m[colTxt]||''),texte,m[colId]||null);
      m[colId]=null;
      m[colTxt]=texte;
      m._dom=m._dom||{};
      m._dom[domId]=texte;
      m._modifie=true;
      set({ofEditModal:m});
      renderOfEditModal();
    } : null,
  });
}
window.ofeChoisirRef = ofeChoisirRef;

/* Même geste pour une fiche technique. */
function fceChoisirRef(famille, colId, domId, colTxt){
  const m=S.ficheEditModal;
  if(!m) return;
  if(!window.MysRefMatiere){toast('Sélecteur de référence indisponible.','error');return;}
  captureSaisie('fce-',m);
  MysRefMatiere.ouvrir({
    famille: famille,
    valeur: m[colTxt]||'',
    refId: m[colId]||null,
    onChoisir: function(r){
      m[colId]=r.id;
      m[colTxt]=r.designation;
      m._dom=m._dom||{};
      m._dom[domId]=r.designation;
      set({ficheEditModal:m});
      renderFicheEditModal();
      if(r.brouillon) toast('Référence créée en brouillon — à compléter dans MyStock.','info');
    },
  });
}
window.fceChoisirRef = fceChoisirRef;

/* Fabrique du champ « référence matière », partagée par les deux modales.

   Le champ n'est pas saisissable : c'est le point de la manœuvre. Un texte
   libre ne se rattache au stock que par devinette, et la devinette sort à
   l'inventaire. Le libellé reste visible, et un OF venu d'Access garde le
   sien tant que personne n'a choisi de référence — d'où la mention
   « non rattaché au stock », qui dit ce qui manque au lieu de le taire. */
function champRefMatiere(prefixe, m, colId, domId, colTxt, famille, lbl){
  const txt=(m._dom&&m._dom[domId]!==undefined)?m._dom[domId]:(m[colTxt]||'');
  const lie=!!m[colId];
  const fn=(prefixe==='ofe-')?'ofeChoisirRef':'fceChoisirRef';
  return `<div style="grid-column:1/-1">
    <label style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);display:block;margin-bottom:4px">${lbl}</label>
    <div style="display:flex;gap:8px;align-items:center">
      <div style="flex:1;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:8px 11px;font-size:13px;min-height:19px;color:${txt?'var(--text)':'var(--muted)'}">
        ${txt?escHtml(String(txt)):'—'}
        ${(txt&&!lie)?'<span style="font-size:11px;color:var(--danger);margin-left:8px">non rattaché au stock</span>':''}
      </div>
      <button type="button" onclick="${fn}('${famille}','${colId}','${domId}','${colTxt}')"
        style="padding:8px 13px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-family:inherit;font-size:13px;font-weight:600;white-space:nowrap">
        ${lie?'Changer':'Choisir'}
      </button>
    </div>
    <input type="hidden" id="${domId}" value="${String(txt).replace(/"/g,'&quot;')}">
  </div>`;
}

/* « Créer directement un dossier de prod ».

   On récupère d'abord le pré-remplissage, uniquement pour connaître la
   machine : le planning est par machine, et y arriver sur la mauvaise ferait
   poser le dossier au mauvais endroit. La modale, elle, est ouverte par le
   planning lui-même — c'est lui qui sait placer un dossier. */
async function ofCreerDossierProd(row){
  if(!row||!row.id) return;
  let p=null;
  try{
    p=await api('/api/of/'+row.id+'/dossier-prefill');
  }catch(e){
    toast(e.message||'Pré-remplissage impossible.','error');
    return;
  }
  const num=String(row.of_numero||'').trim()||('#'+row.id);
  // 1. L'OF a déjà son dossier à produire : on l'ouvre, on n'en crée pas un
  //    second (que le serveur refuserait ensuite de relier).
  const ex=p&&p.dossier_existant;
  if(ex){
    toast('L\'OF '+num+' a déjà son dossier '+(ex.reference||'')+(ex.machine?' ('+ex.machine+')':'')+' : il s\'ouvre au planning.','info');
    location.href='/planning?'+(ex.machine_id?'machine='+encodeURIComponent(ex.machine_id)+'&':'')+'dossier='+encodeURIComponent(ex.id);
    return;
  }
  // 2. OF déjà produit : pas de nouveau dossier (règle des anciens OF).
  if(p&&p.bloque){ toast('OF '+num+' '+p.bloque+' : pas de nouveau dossier.','error'); return; }
  // 3. Des dossiers à produire lui correspondent (même numéro, même
  //    commande) : relier passe avant créer.
  // 3. Relier passe avant créer : la fenêtre s'ouvre toujours, avec les
  //    dossiers qui correspondent puis tous les dossiers à produire sans OF.
  const corr=(p&&p.correspondants)||[];
  if(!(await ofChoisirAvantCreer(num,corr,row,p&&p.produit_of))) return;
  const sp=new URLSearchParams();
  if(p&&p.machine_id) sp.set('machine',String(p.machine_id));
  sp.set('depuis-of',String(row.id));
  if(!p||!p.machine_id){
    toast("Machine de l'OF inconnue — le planning s'ouvrira sur la dernière machine utilisée.",'info');
  }
  location.href='/planning?'+sp.toString();
}
window.ofCreerDossierProd = ofCreerDossierProd;
/* Avant de créer : relier l'OF à un dossier existant passe d'abord
   (28/11/2026 : le bouton invitait à créer un dossier en double alors que
   « 9932957 » attendait déjà au planning). La fenêtre montre les dossiers qui
   correspondent, puis tous les dossiers à produire sans OF, chacun reliable
   d'un clic ; « Créer un nouveau dossier » reste au pied. Rend true pour
   créer, false sinon (relié ou annulé). Les écarts éventuels entre l'OF et le
   dossier relié se signalent ensuite au planning (concordance). */
function ofChoisirAvantCreer(num,corr,row,produitOf){
  return new Promise(function(fin){
    const fond=document.createElement('div');
    fond.style.cssText='position:fixed;inset:0;z-index:10050;background:rgba(15,23,42,.45);display:flex;align-items:center;justify-content:center;padding:16px;box-sizing:border-box';
    const etat=d=>d.statut==='en_cours'?'en cours':(d.a_placer?'à placer':'en attente');
    const idsCorr=new Set(corr.map(d=>Number(d.id)));
    // « Voir » déplie l'aperçu du dossier et ce que l'OF y changerait
    // (28/11/2026 : trois dossiers « 9932957 » identiques, impossible de
    // choisir sans les regarder).
    const carte=(d,detail)=>'<div style="margin-bottom:6px;border:1px solid var(--border);border-radius:10px;background:var(--bg)">'+
      '<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:9px 12px">'+
      // Produit en pastille sur la ligne du titre : verte s'il est celui de
      // l'OF, rouge sinon, neutre si l'OF n'en dit rien.
      '<div style="min-width:0"><div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:13px;font-weight:700;color:var(--text)">'+
        '<span>'+(d.reservation?'Réservation · numéro à venir <span style="font-weight:500;color:var(--muted)">'+escHtml(d.reference||'')+'</span>':escHtml(d.reference||('#'+d.id)))+'</span>'+
        (d.ref_produit&&d.meme_produit!==undefined&&d.meme_produit!==null
          ?'<span title="'+(d.meme_produit?'Même produit que l\'OF':'Pas le produit de l\'OF')+'" style="white-space:nowrap;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:700;font-variant-numeric:tabular-nums;'+
            (d.meme_produit?'color:var(--success);border:1px solid var(--success)">✓ ':'color:var(--danger);border:1px solid var(--danger)">× ')+escHtml(d.ref_produit)+'</span>':'')+
      '</div>'+
      '<div style="font-size:12px;color:var(--muted)">'+escHtml(detail)+'</div></div>'+
      '<span style="display:flex;gap:6px;flex-shrink:0">'+
      '<button type="button" data-voir="'+Number(d.id)+'" aria-expanded="false" style="padding:7px 12px;border-radius:8px;border:1px solid var(--border);background:var(--card);color:var(--text2);font:inherit;font-size:12px;font-weight:600;cursor:pointer;white-space:nowrap">Voir</button>'+
      '<button type="button" data-relier="'+Number(d.id)+'" style="padding:7px 14px;border-radius:8px;border:none;background:var(--accent);color:#fff;font:inherit;font-size:12px;font-weight:700;cursor:pointer;white-space:nowrap">Relier</button></span></div>'+
      '<div data-apercu="'+Number(d.id)+'" style="display:none;padding:0 12px 10px"></div></div>';
    const vus={};
    const peindreApercu=function(r){
      const a=r.apercu||{};
      const cellules=[['Client',a.client],['Produit',a.produit],['Désignation',a.description],
        ['Prévu',a.debut?(a.debut+(a.fin?' → '+a.fin:'')):null],['Durée',a.duree],['Livraison',r.livraison],
        ['Laize',a.laize],['Format',a.format],['Commandes',a.commandes],['Créé',a.cree],['Commentaire',a.commentaire]].filter(x=>x[1]);
      let h='<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:4px 14px;padding:8px 10px;border-radius:8px;background:var(--card);border:1px solid var(--border)">'+
        cellules.map(x=>'<div style="min-width:0"><div style="font-size:10.5px;font-weight:700;text-transform:uppercase;letter-spacing:.4px;color:var(--muted)">'+escHtml(x[0])+'</div><div style="font-size:12.5px;color:var(--text);overflow-wrap:anywhere">'+escHtml(x[1])+'</div></div>').join('')+'</div>';
      const cmp=r.comparaison||[];
      h+=cmp.length
        ?'<div style="margin-top:6px;font-size:12px">'+cmp.map(c=>'<div style="color:'+(c.contradiction?'var(--danger)':'var(--muted)')+'">'+
            escHtml(c.libelle)+' : dossier '+escHtml(c.dossier)+' · OF '+escHtml(c.of)+(c.contradiction?' (écart)':' (à compléter)')+'</div>').join('')+'</div>'
        :'<div style="margin-top:6px;font-size:12px;color:var(--success)">Produit, délai, laize et format concordent avec l\'OF.</div>';
      h+='<div style="margin-top:6px"><a href="/planning?'+(r.machine_id?'machine='+encodeURIComponent(r.machine_id)+'&':'')+'dossier='+encodeURIComponent(r.id)+'" target="_blank" rel="noopener" style="font-size:12px;color:var(--accent);font-weight:600">Ouvrir au planning ↗</a></div>';
      return h;
    };
    fond.innerHTML='<div role="dialog" aria-label="Relier ou créer" style="width:min(620px,100%);max-height:86vh;display:flex;flex-direction:column;background:var(--card);border:1px solid var(--border);border-radius:14px;box-sizing:border-box;overflow:hidden">'+
      '<div style="padding:16px 20px 10px"><div style="font-size:15px;font-weight:700;color:var(--text)">L\'OF '+escHtml(num)+' n\'a pas de dossier</div>'+
      '<div style="font-size:12px;color:var(--muted);margin-top:4px">'+(produitOf?'Produit de l\'OF : <strong style="color:var(--text)">'+escHtml(produitOf)+'</strong> · ':'')+'Reliez-le au dossier qui l\'attend au planning. N\'en créez un que s\'il n\'existe pas.</div></div>'+
      '<div style="padding:0 20px;overflow-y:auto;flex:1;min-height:0">'+
        (corr.length?'<div style="font-size:11px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;color:var(--accent);margin:4px 0 6px">'+(corr.length>1?corr.length+' dossiers correspondent':'Un dossier correspond')+'</div>'+
          corr.map(d=>carte(d,[(d.meme_produit===true||d.meme_produit===false)?null:d.ref_produit,d.machine,etat(d),d.raison].filter(Boolean).join(' · '))).join(''):'')+
        '<div style="font-size:11px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;color:var(--muted);margin:12px 0 6px">Autres dossiers à produire sans OF</div>'+
        '<input type="search" data-q placeholder="Chercher (dossier, produit, client, machine)" style="width:100%;height:36px;box-sizing:border-box;background:var(--card);border:1px solid var(--border);border-radius:8px;padding:0 10px;color:var(--text);font:inherit;font-size:13px;outline:none;margin-bottom:8px">'+
        '<div data-autres><div style="padding:12px;text-align:center;color:var(--muted);font-size:12px">Chargement…</div></div>'+
      '</div>'+
      '<div style="display:flex;justify-content:flex-end;gap:8px;padding:12px 20px;border-top:1px solid var(--border);flex-wrap:wrap">'+
        '<button type="button" data-annuler style="padding:8px 14px;border-radius:8px;border:1px solid var(--border);background:var(--card);color:var(--text);font:inherit;font-size:13px;font-weight:600;cursor:pointer">Annuler</button>'+
        '<button type="button" data-creer style="padding:8px 14px;border-radius:8px;font:inherit;font-size:13px;font-weight:'+(corr.length?'600':'700')+';cursor:pointer;'+
          (corr.length?'border:1px solid var(--border);background:var(--bg);color:var(--text2)':'border:none;background:var(--accent);color:#fff')+'">Créer un nouveau dossier</button>'+
      '</div></div>';
    const fermer=function(r){ fond.remove(); document.removeEventListener('keydown',clavier,true); fin(r); };
    const clavier=function(e){ if(e.key==='Escape'){ e.stopPropagation(); fermer(false); } };
    document.addEventListener('keydown',clavier,true);
    const zone=fond.querySelector('[data-autres]'), q=fond.querySelector('[data-q]');
    let autres=[];
    const peindre=function(){
      const mots=q.value.toLowerCase().split(/\s+/).filter(Boolean);
      const vus=autres.filter(d=>!idsCorr.has(Number(d.id))&&mots.every(w=>[d.reference,d.ref_produit,d.client,d.machine,d.commande].join(' ').toLowerCase().indexOf(w)>=0));
      zone.innerHTML=vus.length?vus.map(d=>carte(d,[d.ref_produit,d.client,d.machine,etat(d),d.livraison?'livraison '+d.livraison:''].filter(Boolean).join(' · '))).join('')
        :'<div style="padding:12px;text-align:center;color:var(--muted);font-size:12px">'+(q.value?'Aucun résultat pour « '+escHtml(q.value)+' »':'Aucun autre dossier à produire sans OF.')+'</div>';
    };
    api('/api/of-planning/dossiers-sans-of').then(function(r){ autres=(r&&r.items)||[]; peindre(); },
      function(){ zone.innerHTML='<div style="padding:12px;text-align:center;color:var(--muted);font-size:12px">Liste indisponible.</div>'; });
    q.addEventListener('input',peindre);
    fond.addEventListener('click',async function(e){
      if(e.target===fond||(e.target.closest&&e.target.closest('[data-annuler]'))){ fermer(false); return; }
      if(e.target.closest&&e.target.closest('[data-creer]')){ fermer(true); return; }
      const v=e.target.closest&&e.target.closest('[data-voir]');
      if(v){
        const id=v.getAttribute('data-voir'), z=fond.querySelector('[data-apercu="'+id+'"]');
        if(!z) return;
        const ouvrir=z.style.display==='none';
        z.style.display=ouvrir?'':'none';
        v.setAttribute('aria-expanded',ouvrir?'true':'false');
        v.textContent=ouvrir?'Masquer':'Voir';
        if(ouvrir&&!vus[id]){
          z.innerHTML='<div style="font-size:12px;color:var(--muted)">Chargement…</div>';
          try{
            vus[id]=await api('/api/of-planning/dossier/'+encodeURIComponent(id)+'/apercu?of_id='+encodeURIComponent(row.id));
            z.innerHTML=peindreApercu(vus[id]);
          }catch(err){ z.innerHTML='<div style="font-size:12px;color:var(--danger)">'+escHtml(err.message||'Aperçu indisponible.')+'</div>'; }
        }
        return;
      }
      const b=e.target.closest&&e.target.closest('[data-relier]');
      if(!b) return;
      const dRel=corr.find(d=>Number(d.id)===Number(b.getAttribute('data-relier')));
      if(dRel&&dRel.meme_produit===false){
        // La confirmation s'affiche sous ce voile : on le masque le temps de répondre.
        fond.style.display='none';
        const ok=await prodConfirmer({title:'Autre produit',
          message:'Le dossier '+(dRel.reference||'')+' porte le produit '+(dRel.ref_produit||'?')+', pas celui de l\'OF'+(produitOf?' ('+produitOf+')':'')+'.',
          detail:'À ne faire que pour une production groupée de plusieurs modèles.',confirmLabel:'Relier quand même'});
        fond.style.display='';
        if(!ok) return;
      }
      b.disabled=true; b.textContent='…';
      try{
        const r=await api('/api/of/'+encodeURIComponent(row.id)+'/planning',{method:'POST',
          body:JSON.stringify({action:'relier',entry_id:Number(b.getAttribute('data-relier')),champs:[]})});
        toast((r&&r.message)||'OF relié au dossier.','success');
        fermer(false);
        loadOfImports();
      }catch(err){
        b.disabled=false; b.textContent='Relier';
        toast(err.message||'Rattachement impossible.','error');
      }
    });
    document.body.appendChild(fond);
    requestAnimationFrame(()=>q.focus());
  });
}

/* Nouvel OF depuis une fiche technique (12/11/2026).

   C'est le formulaire « Nouvel OF » d'Access : un numéro, la fiche choisie
   dans la liste « Format », puis le délai client et le nombre d'étiquettes.
   Le reste de l'OF se RECOPIE de la fiche (produit) ou se CALCULE à partir
   du nombre d'étiquettes (métrage, bobines, mandrins, cartons, tubes,
   adhésif). Les formules vivent côté serveur (`of_proposition.py`), vérifiées
   sur les OF Access : l'écran ne fait que demander et poser.

   Choisir une fiche est un geste délibéré : ses valeurs remplacent celles de
   la fiche précédente. Le recalcul, lui, ne touche jamais une case calculée
   que l'ADV a corrigée à la main (`m._manuels`). */
const OFE_CALCULES = {
  metrage:'ofe-metrage', qte_bobines:'ofe-bobines', nb_mandrins:'ofe-mandrins',
  nb_levees:'ofe-nb-levees', nb_tubes:'ofe-tubes', nb_cartons:'ofe-cartons',
  nb_palettes:'ofe-nb-palettes', qte_adhesif_g:'ofe-qte-adhesif-g', qte_adhesif_kg:'ofe-qte-adhesif-kg',
};
const OFE_CALCULES_LIBELLES = {
  metrage:'métrage', qte_bobines:'bobines', nb_mandrins:'mandrins',
  nb_levees:'levées', nb_tubes:'tubes', nb_cartons:'cartons', nb_palettes:'palettes',
  qte_adhesif_g:'grammage adhésif', qte_adhesif_kg:'adhésif (kg)',
};
/* Cases de l'OF qui nourrissent le calcul : corrigées, elles priment sur la
   fiche. Étiquettes, bobines et levées forment une chaîne : la dernière
   corrigée mène les deux autres. */
const OFE_SOURCES = {
  nb_fronts:'ofe-nb-fronts', laize:'ofe-laize', qte_au_mille:'ofe-qte-mille',
  conditionnement:'ofe-cond', mandrins_dia:'ofe-mandrins-dia', mandrin_longueur:'ofe-mandrin-longueur',
};
const OFE_SOURCES_LIBELLES = {
  nb_fronts:'nb de fronts', laize:'laize', qte_au_mille:'qté au mille',
  conditionnement:'conditionnement', mandrins_dia:'mandrin', mandrin_longueur:'longueur du mandrin',
};
const OFE_CORRIGEABLES = Object.assign({},OFE_CALCULES,OFE_SOURCES);
let _ofeFicheTimer=null, _ofeCalcTimer=null, _ofeCalcJeton=0;
// La case où l'ADV est en train de taper : le recalcul ne la réécrit pas. Une
// case seulement traversée (Tab) reste, elle, mise à jour.
let _ofeEnFrappe=null;
function ofeEnFrappe(el){ return !!el&&el===document.activeElement&&el.id===_ofeEnFrappe; }

/* Correction directe sur l'OF (18/11/2026). Sous 900 px, le formulaire reste :
   une feuille A4 n'y est pas lisible. Les positions viennent du générateur
   d'impression (/api/of/modele) ; ici, chaque case dit quel champ elle porte. */
const OFE_FEUILLE = {
  of_numero:'ofe-numero', reference:'ofe-reference', date_creation:'ofe-date:date', delai_client:'ofe-delai:date',
  format:'ofe-format', matiere:'ref:matiere_ref_id:ofe-matiere:support', ref_matiere:'ofe-ref-matiere',
  ref_matiere_fournisseur:'ofe-ref-matiere-f', laize:'ofe-laize:number', glassine:'ref:glassine_ref_id:ofe-glassine:glassine',
  ref_adhesif:'ofe-ref-adhesif', qte_adhesif_g:'ofe-qte-adhesif-g:number', qte_adhesif_kg:'ofe-qte-adhesif-kg:number',
  adhesif_label:'ref:adhesif_ref_id:ofe-adhesif-label:adhesif', qte_au_mille:'ofe-qte-mille:number', nb_levees:'ofe-nb-levees:number',
  qte_etiquettes:'ofe-qte:number', qte_bobines:'ofe-bobines:number', metrage:'ofe-metrage:number', machine:'ofe-machine',
  bobinettes_completes:'ofe-bobinettes', conditionnement:'ofe-cond', tolerance:'ofe-tolerance',
  cartons_type:'ref:carton_ref_id:ofe-cartons-type:carton', cales_sachets:'ofe-cales',
  mandrins_dia:'ref:mandrin_ref_id:ofe-mandrins-dia:mandrin', mandrin_longueur:'ofe-mandrin-longueur:number',
  nb_cartons:'ofe-cartons:number', nb_mandrins:'ofe-mandrins:number', nb_tubes:'ofe-tubes:number', nb_palettes:'ofe-nb-palettes:number',
  palette_type:'ref:palette_ref_id:ofe-palette-type:palette',
  outil_1_forme:'ofe-outil1-forme', outil_1_numero:'ofe-outil1-numero', outil_1_angle:'ofe-outil1-angle', outil_1_mag:'ofe-outil1-mag',
  outil_1_cp:'ofe-outil1-cp', outil_1_hauteur:'ofe-outil1-hauteur:number', outil_1_fournisseur:'ofe-outil1-fournisseur',
  outil_2_forme:'ofe-outil2-forme', outil_2_numero:'ofe-outil2-numero', outil_2_angle:'ofe-outil2-angle', outil_2_mag:'ofe-outil2-mag',
  outil_2_cp:'ofe-outil2-cp', outil_2_hauteur:'ofe-outil2-hauteur:number', outil_2_fournisseur:'ofe-outil2-fournisseur',
  plieuse_pignon:'ofe-plieuse', nb_pouces:'ofe-pouces', particularites:'ofe-particularites', observations:'ofe-observations',
};
let _ofeModele=null, _ofeModeleEnCours=false;
function ofeSurFeuille(){ return window.innerWidth>=900; }
function ofeChargerModele(){
  if(_ofeModele||_ofeModeleEnCours) return;
  _ofeModeleEnCours=true;
  api('/api/of/modele').then(function(r){
    _ofeModele=r;
    const m=S.ofEditModal;
    if(m){ captureSaisie('ofe-',m); renderOfEditModal(); }
  }).catch(function(e){
    toast(e.message||'Modèle d\'OF indisponible.','error');
  }).finally(function(){ _ofeModeleEnCours=false; });
}
/* La feuille : le modèle en fond, une vraie case sur chaque valeur. */
function ofeFeuilleHtml(m){
  if(!_ofeModele){
    ofeChargerModele();
    return '<div style="padding:28px 16px;text-align:center;font-size:13px;color:var(--muted)">Chargement de l\'OF…</div>';
  }
  const P=_ofeModele.page;
  const pos=c=>'left:'+(c.x/P.l*100)+'%;top:'+(c.y/P.h*100)+'%;width:'+(c.l/P.l*100)+'%;height:'+(c.h/P.h*100)+'%;font-size:'+(c.taille/P.l*100)+'cqw';
  const val=(id,col)=>{
    const v=(m._dom&&m._dom[id]!==undefined)?m._dom[id]:m[col];
    return v==null?'':String(v);
  };
  const cases=_ofeModele.cases.concat(_ofeModele.zones).map(function(c){
    const d=OFE_FEUILLE[c.cle];
    if(!d) return '';
    if(d.indexOf('ref:')===0){
      const r=d.split(':'), txt=val(r[2],c.cle);
      return '<button type="button" class="ofe-case" style="'+pos(c)+'" title="Choisir dans MyStock" '+
        'onclick="ofeChoisirRef(\''+r[3]+'\',\''+r[1]+'\',\''+r[2]+'\',\''+c.cle+'\')">'+escHtml(txt)+'</button>'+
        '<input type="hidden" id="'+r[2]+'" value="'+escAttr(txt)+'">';
    }
    const b=d.split(':'), id=b[0], type=b[1]||'text';
    if(c.cle==='particularites'||c.cle==='observations'){
      return '<textarea id="'+id+'" class="ofe-case" style="'+pos(c)+'">'+escHtml(val(id,c.cle))+'</textarea>';
    }
    const v=type==='date'?ofeIso(val(id,c.cle)):val(id,c.cle);
    const cadenas=OFE_VERROUILLES.indexOf(id)<0?'':
      '<button type="button" class="ofe-cadenas" data-cadenas="'+id+'" tabindex="-1" style="left:'+((c.x+c.l)/P.l*100)+'%;top:'+((c.y+c.h/2)/P.h*100)+'%"></button>';
    return '<input id="'+id+'" class="ofe-case" type="'+type+'"'+(type==='number'?' step="any"':'')+
      ' autocomplete="off" value="'+escAttr(v)+'" style="'+pos(c)+(c.align==='d'?';text-align:right':'')+'">'+cadenas;
  }).join('');
  const libres=(_ofeModele.libres||[]).map(function(c){
    const id='ofe-libre-'+c.cle;
    const v=(m._dom&&m._dom[id]!==undefined)?m._dom[id]:((m._libres||{})[c.cle]||'');
    return '<input id="'+escAttr(id)+'" data-libre="'+escAttr(c.cle)+'" class="ofe-case" type="text" maxlength="60" autocomplete="off" value="'+escAttr(v)+'" style="'+pos(c)+'">';
  }).join('');
  const b=_ofeModele.bobinettes;
  const bob=b.y.map((y,i)=>'<div class="ofe-bobinette" id="ofe-bob-'+i+'" style="left:'+(b.x/P.l*100)+'%;top:'+((y-b.taille)/P.h*100)+'%;font-size:'+(b.taille/P.l*100)+'cqw"></div>').join('');
  return '<div class="ofe-feuille" style="background-image:url(/api/of/modele.png)">'+cases+libres+bob+'</div>';
}
/* Cases qui découlent du calcul (19/11/2026) : verrouillées sur la feuille.
   Le cadenas les ouvre pour forcer une valeur, qui reste alors signalée dans
   « À relire » ; le refermer les rend au calcul. Étiquettes, bobines et
   levées restent libres : ce sont trois façons de dire la quantité. */
const OFE_VERROUILLES=['ofe-metrage','ofe-mandrins','ofe-tubes','ofe-cartons','ofe-nb-palettes','ofe-qte-adhesif-kg'];
const OFE_SVG_CADENAS='<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="7" width="10" height="7" rx="1.5"/><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2"/></svg>';
const OFE_SVG_OUVERT='<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="7" width="10" height="7" rx="1.5"/><path d="M5.5 7V5a2.5 2.5 0 0 1 4.9-.7"/></svg>';
function ofeLibre(m,id){ return !!((m._manuels||{})[id]||(m._deverrouilles||{})[id]); }
/* Les cases corrigées se voient d'un coup d'œil. */
function ofePeindreCases(m){
  Object.values(OFE_CORRIGEABLES).forEach(function(id){
    const el=document.getElementById(id);
    // Une matière de MyStock : c'est le bouton posé devant son champ caché.
    const cible=el&&el.type==='hidden'?el.previousElementSibling:el;
    if(cible) cible.classList.toggle('ofe-case-cor',!!(m._manuels||{})[id]);
  });
  // « Tout recalculer » n'apparaît que si une quantité a été forcée.
  const forcees=Object.values(OFE_CALCULES).filter(id=>(m._manuels||{})[id]).length;
  const bRecalc=document.getElementById('ofe-recalc-btn');
  if(bRecalc){
    bRecalc.style.display=forcees?'':'none';
    bRecalc.textContent='Tout recalculer ('+forcees+')';
    bRecalc.title='Rendre au calcul '+(forcees>1?'les '+forcees+' cases forcées':'la case forcée');
  }
  OFE_VERROUILLES.forEach(function(id){
    const el=document.getElementById(id);
    if(!el||!el.classList.contains('ofe-case')) return;
    const libre=ofeLibre(m,id);
    el.readOnly=!libre;
    el.classList.toggle('ofe-verrou',!libre);
    el.title=libre?'':'Calculé. Le cadenas permet de forcer la valeur.';
    const b=el.nextElementSibling;
    if(b&&b.classList.contains('ofe-cadenas')){
      b.classList.toggle('ouvert',libre);
      b.innerHTML=libre?OFE_SVG_OUVERT:OFE_SVG_CADENAS;
      b.title=libre?'Revenir au calcul':'Forcer la valeur';
      b.setAttribute('aria-label',b.title);
    }
  });
}
function ofeBasculerCadenas(m,id){
  const el=document.getElementById(id);
  if(!m||!el) return;
  m._deverrouilles=m._deverrouilles||{}; m._manuels=m._manuels||{};
  if(!ofeLibre(m,id)){
    m._deverrouilles[id]=true;
    ofePeindreCases(m);
    el.focus();
    try{ el.select(); }catch(e){}
    return;
  }
  delete m._deverrouilles[id];
  if(!m._manuels[id]){ ofePeindreCases(m); return; }
  // Valeur forcée : refermer, c'est revenir au calcul (une étape d'historique).
  if((m._journal||{})[id]){ ofeAnnulerModif(m,id); return; }
  ofeMemoriser(m);
  delete m._manuels[id];
  ofePeindreCases(m); ofeRecalculer(); ofePeindreEcarts(m);
}
function ofeMarquerSuivi(el){
  if(!el) return;
  el.classList.add('ofe-case-suit');
  setTimeout(function(){ el.classList.remove('ofe-case-suit'); },2500);
}
/* Écarts avec la fiche (18/11/2026). L'OF peut s'en écarter, mais ça se voit
   avant de créer, et chaque case revient à la fiche d'un clic. */
const OFE_REF_DE = {
  matiere:'matiere_ref_id', glassine:'glassine_ref_id', adhesif_label:'adhesif_ref_id',
  cartons_type:'carton_ref_id', mandrins_dia:'mandrin_ref_id', palette_type:'palette_ref_id',
};
const OFE_ECART_LIBELLES = {
  format:'Format', machine:'Machine', laize:'Laize', matiere:'Matière', glassine:'Glassine', adhesif_label:'Adhésif',
  qte_au_mille:'Qté au mille', nb_fronts:'Nb fronts', outil_1_forme:'Outil 1 — forme', outil_1_numero:'Outil 1 — n°',
  outil_2_forme:'Outil 2 — forme', outil_2_numero:'Outil 2 — n°', mandrins_dia:'Mandrin', mandrin_longueur:'Longueur du mandrin',
  conditionnement:'Conditionnement', cartons_type:'Carton', cales_sachets:'Cales et sachets', palette_type:'Palette',
  particularites:'Particularités',
};
function ofeMemeValeur(col,a,b,corrige){
  const x=String(a==null?'':a).trim(), y=String(b==null?'':b).trim();
  const nx=Number(x.replace(',','.')), ny=Number(y.replace(',','.'));
  if(x!==''&&y!==''&&isFinite(nx)&&isFinite(ny)){
    // Un OF Access porte la qté au mille arrondie à une décimale.
    return Math.abs(nx-ny)<=((col==='qte_au_mille'&&!corrige)?0.06:0.0001);
  }
  return x.toLowerCase()===y.toLowerCase();
}
function ofeEcartsListe(m){
  const r=m._ficheRef||{}, out=[];
  Object.keys(r).forEach(function(col){
    if(col==='reference'||OFE_REFS.indexOf(col)>=0) return;
    const id=OFE_CHAMPS[col], el=id?document.getElementById(id):null;
    if(!el||ofeMemeValeur(col,el.value,r[col],!!(m._manuels||{})[id])) return;
    out.push({col:col,id:id,lib:OFE_ECART_LIBELLES[col]||col,fiche:String(r[col]),of:String(el.value||'').trim(),refId:m[OFE_REF_DE[col]]||null});
  });
  return out;
}
function ofeTexteValeur(v){
  const t=String(v==null?'':v).trim();
  if(t==='') return 'vide';
  return /^-?\d+([.,]\d+)?$/.test(t)?Number(t.replace(',','.')).toLocaleString('fr-FR'):t;
}
/* Journal des modifications de l'OF (19/11/2026). Chaque case changée à la
   main garde sa valeur d'avant ; la liste se relit avant d'enregistrer et
   chaque ligne s'annule d'un clic : retour à la fiche, au calcul ou à la
   commande selon la case. Il vit avec la fenêtre : l'OF enregistré garde, lui,
   ses corrections (champs_corriges) et l'historique de la base. */
const OFE_JOURNAL_HORS=['ofe-delai','ofe-delai-etape2','ofe-fiche-q','ofe-motif-ecart','ofe-date'];
const OFE_CHAINE_QTE=['ofe-qte','ofe-nb-levees','ofe-bobines'];
const OFE_LIBELLES_JOURNAL={
  of_numero:'N° d\'OF', reference:'Référence', format:'Format', machine:'Machine', laize:'Laize', matiere:'Matière',
  ref_matiere:'Substitution matière', ref_matiere_fournisseur:'Substitution fournisseur', glassine:'Glassine',
  adhesif_label:'Adhésif', ref_adhesif:'Réf. adhésif', qte_adhesif_g:'Grammage adhésif', qte_adhesif_kg:'Adhésif (kg)',
  qte_au_mille:'Qté au mille', nb_levees:'Nb levées', nb_fronts:'Nb fronts', qte_etiquettes:'Nb étiquettes',
  qte_bobines:'Qté bobines', metrage:'Métrage', bobinettes_completes:'Bobinettes complètes', conditionnement:'Conditionnement',
  tolerance:'Tolérance', cartons_type:'Carton', cales_sachets:'Cales et sachets', mandrins_dia:'Mandrin',
  mandrin_longueur:'Longueur du mandrin', nb_cartons:'Nb cartons', nb_mandrins:'Nb mandrins', nb_tubes:'Nb tubes',
  nb_palettes:'Nb palettes', palette_type:'Palette', plieuse_pignon:'Plieuse — pignon', nb_pouces:'Nb pouces',
  particularites:'Particularités', observations:'Observations',
};
function ofeColDeId(id){
  if(id.indexOf('ofe-libre-')===0) return 'libre:'+id.slice(10);
  for(const col in OFE_FEUILLE){
    const d=OFE_FEUILLE[col];
    if((d.indexOf('ref:')===0?d.split(':')[2]:d.split(':')[0])===id) return col;
  }
  for(const col in OFE_CORRIGEABLES){ if(OFE_CORRIGEABLES[col]===id) return col; }
  for(const col in OFE_CHAMPS){ if(OFE_CHAMPS[col]===id) return col; }
  return null;
}
function ofeLibelleJournal(col,id){
  if(col&&col.indexOf('libre:')===0) return 'Case libre';
  if(OFE_LIBELLES_JOURNAL[col]) return OFE_LIBELLES_JOURNAL[col];
  const t=(col||id||'').replace(/^ofe-/,'').replace(/_/g,' ').replace(/-/g,' ');
  return t.charAt(0).toUpperCase()+t.slice(1);
}
/* Une case vient de changer à la main : on la note, ou on l'efface du journal
   si elle est revenue à sa valeur d'avant. */
function ofeNoterModif(m,id,origine,actuel,refAvant){
  if(!id||OFE_JOURNAL_HORS.indexOf(id)>=0) return;
  const col=ofeColDeId(id);
  if(!col) return;
  m._journal=m._journal||{};
  // Étiquettes, bobines et levées : seule la dernière corrigée mène, les
  // autres en découlent et quittent le journal.
  if(OFE_CHAINE_QTE.indexOf(id)>=0) OFE_CHAINE_QTE.forEach(function(k){ if(k!==id) delete m._journal[k]; });
  const deja=m._journal[id];
  const avant=deja?deja.origine:origine;
  if(String(avant==null?'':avant).trim()===String(actuel==null?'':actuel).trim()){ delete m._journal[id]; return; }
  const d=new Date();
  m._journal[id]={id:id,col:col,lib:ofeLibelleJournal(col,id),origine:avant,actuel:actuel,
    refAvant:deja?deja.refAvant:(refAvant===undefined?null:refAvant),
    t:String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0'),ordre:Date.now()};
}
/* Annuler / Rétablir (19/11/2026) : avant chaque modification, l'état
   complet de l'OF est mémorisé — cases, corrections, matières MyStock,
   journal. Les flèches le restaurent tel quel, valeurs calculées comprises :
   aucun recalcul n'est relancé, l'état restauré était déjà cohérent. Changer
   de fiche ou de commande remet l'OF à zéro et vide cet historique. */
const OFE_HISTO_MAX=60;
function ofeEtat(m){
  const dom={};
  document.querySelectorAll('#of-edit-overlay [id^="ofe-"]').forEach(function(el){
    if(/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) dom[el.id]=el.value;
  });
  const refs={};
  OFE_REFS.forEach(function(c){ refs[c]=m[c]||null; });
  Object.keys(OFE_REF_DE).forEach(function(c){ refs[c]=m[c]==null?null:m[c]; });
  return {dom:dom, refs:refs, manuels:Object.assign({},m._manuels||{}),
    journal:JSON.parse(JSON.stringify(m._journal||{})), qtePropose:m._qtePropose,
    delaiPropose:m._delaiPropose, arrondi:m._arrondi||null};
}
function ofeMemoriser(m,session){
  if(!m) return;
  if(session&&m._sessionHisto===session) return;
  m._sessionHisto=session||null;
  m._annuler=m._annuler||[];
  m._annuler.push(ofeEtat(m));
  if(m._annuler.length>OFE_HISTO_MAX) m._annuler.shift();
  m._refaire=[];
  ofeMajBoutonsHisto(m);
}
function ofeRestaurer(m,e){
  clearTimeout(_ofeCalcTimer); _ofeCalcJeton++;
  m._dom=m._dom||{};
  Object.keys(m._dom).forEach(function(k){ if(!(k in e.dom)) delete m._dom[k]; });
  Object.assign(m._dom,e.dom);
  Object.keys(e.refs).forEach(function(c){ m[c]=e.refs[c]; });
  m._manuels=Object.assign({},e.manuels);
  m._journal=JSON.parse(JSON.stringify(e.journal));
  m._qtePropose=e.qtePropose; m._delaiPropose=e.delaiPropose; m._arrondi=e.arrondi;
  m._qteArrondir=false; m._sessionHisto=null; m._modifie=true; m._deverrouilles={};
  const overlay=document.getElementById('of-edit-overlay');
  if(!overlay||!overlay.querySelector('.ofe-feuille')){
    set({ofEditModal:m});
    renderOfEditModal();
    return;
  }
  // Sur la feuille, les valeurs se reposent dans les cases existantes :
  // reconstruire la fenêtre décalait la page à chaque clic (19/11/2026).
  Object.keys(e.dom).forEach(function(id){
    const el=document.getElementById(id);
    if(el&&el.value!==e.dom[id]) el.value=e.dom[id];
  });
  // Les matières MyStock s'affichent dans le bouton posé devant leur champ caché.
  overlay.querySelectorAll('.ofe-feuille input[type=hidden]').forEach(function(h){
    const b=h.previousElementSibling;
    if(b&&b.tagName==='BUTTON') b.textContent=h.value;
  });
  ofePeindreCases(m);
  ofeRepeindreDates(overlay,m);
  const info=document.getElementById('ofe-fiche-info');
  if(info) info.innerHTML=ofeInfoFiche(m);
  ofePeindreEcarts(m);
  ofeMajBoutonsHisto(m);
  ofeApercuPlusTard(m);
}
function ofeAnnulerDernier(){
  const m=S.ofEditModal;
  if(!m||!(m._annuler||[]).length) return;
  captureSaisie('ofe-',m);
  m._refaire=m._refaire||[];
  m._refaire.push(ofeEtat(m));
  ofeRestaurer(m,m._annuler.pop());
}
function ofeRetablir(){
  const m=S.ofEditModal;
  if(!m||!(m._refaire||[]).length) return;
  captureSaisie('ofe-',m);
  m._annuler=m._annuler||[];
  m._annuler.push(ofeEtat(m));
  ofeRestaurer(m,m._refaire.pop());
}
window.ofeAnnulerDernier=ofeAnnulerDernier;
window.ofeRetablir=ofeRetablir;
function ofeMajBoutonsHisto(m){
  [['ofe-histo-annuler',(m._annuler||[]).length],['ofe-histo-retablir',(m._refaire||[]).length]].forEach(function(x){
    const b=document.getElementById(x[0]);
    if(!b) return;
    b.style.opacity=x[1]?'1':'.35';
    b.style.cursor=x[1]?'pointer':'default';
    b.setAttribute('aria-disabled',x[1]?'false':'true');
  });
}

function ofeActionAnnuler(m,x){
  if(OFE_CHAINE_QTE.indexOf(x.id)>=0) return m._qteCommandee?'Revenir à la commande':'Annuler';
  if(Object.values(OFE_CALCULES).indexOf(x.id)>=0) return 'Revenir au calcul';
  if((m._ficheRef||{})[x.col]!==undefined) return 'Revenir à la fiche';
  return 'Annuler';
}
/* Annule une modification du journal : chaque case revient à ce dont elle
   découle, et tout ce qui en dépend se recalcule. */
function ofeAnnulerModif(m,id){
  const x=(m._journal||{})[id];
  if(!x) return;
  ofeMemoriser(m);
  m._manuels=m._manuels||{}; m._dom=m._dom||{};
  const el=document.getElementById(id);
  if(OFE_CHAINE_QTE.indexOf(id)>=0){
    // Étiquettes, bobines et levées forment une chaîne : on la reprend entière
    // depuis la commande (ou la quantité d'avant, sans commande).
    OFE_CHAINE_QTE.forEach(function(k){ delete m._manuels[k]; });
    const avantQte=(m._journal['ofe-qte']||{}).origine;
    OFE_CHAINE_QTE.forEach(function(k){ delete m._journal[k]; });
    const q=document.getElementById('ofe-qte');
    if(m._qteCommandee){
      if(q) q.value=String(m._qteCommandee);
      m._dom['ofe-qte']=String(m._qteCommandee); m._qtePropose=''; m._qteArrondir=true;
    }else if(avantQte!==undefined){
      if(q) q.value=avantQte;
      m._dom['ofe-qte']=avantQte;
    }
    ofePeindreCases(m); ofeRecalculer(); ofePeindreEcarts(m);
    return;
  }
  delete m._journal[id];
  if(Object.values(OFE_CALCULES).indexOf(id)>=0){
    delete m._manuels[id];
    ofePeindreCases(m); ofeRecalculer(); ofePeindreEcarts(m);
    return;
  }
  if((m._ficheRef||{})[x.col]!==undefined){ ofeRevenirFiche(m,x.col,true); return; }
  if(el) el.value=x.origine==null?'':x.origine;
  m._dom[id]=x.origine==null?'':x.origine;
  if(OFE_CORRIGEABLES[x.col]) delete m._manuels[id];
  if(OFE_REF_DE[x.col]){
    // Une matière MyStock : le lien d'avant revient avec son texte.
    m[OFE_REF_DE[x.col]]=x.refAvant||null;
    m[x.col]=x.origine==null?'':x.origine;
    captureSaisie('ofe-',m);
    set({ofEditModal:m});
    renderOfEditModal();
  }
  ofePeindreCases(m); ofeRecalculer(); ofePeindreEcarts(m); ofeApercuPlusTard(m);
}

function ofePeindreEcarts(m){
  const z=document.getElementById('ofe-ecarts'), pied=document.getElementById('ofe-ecarts-pied');
  if(!z) return;
  const journal=Object.values(m._journal||{}).sort((a,b)=>b.ordre-a.ordre);
  const dansJournal=new Set(journal.map(x=>x.col));
  const tous=ofeEcartsListe(m).filter(x=>!dansJournal.has(x.col)), inc=m._incoherences||[];
  // Une case VIDE de l'OF ne contredit pas la fiche : l'import ne la remplit
  // jamais (outil, palette, particularités vides sur tous les OF au
  // 28/11/2026) et l'aperçu la complète depuis la fiche. Elle se range à part,
  // repliée, hors du compte des points à relire.
  const e=tous.filter(x=>String(x.of||'').trim()!==''), absents=tous.filter(x=>String(x.of||'').trim()==='');
  const bouton='padding:4px 9px;border-radius:7px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-family:inherit;font-size:12px;white-space:nowrap';
  const ligne='display:flex;justify-content:space-between;align-items:center;gap:12px;padding:7px 0;border-top:1px solid var(--border);font-size:13px;color:var(--text)';
  let h='';
  inc.forEach(function(x,i){
    h+='<div style="'+ligne+'"><span style="color:var(--warn)">'+escHtml(x.message)+'</span><button type="button" data-incoh="'+i+'" style="'+bouton+'">'+(x.action==='completer'?'Compléter la levée':'Reprendre le calcul')+'</button></div>';
  });
  if(journal.length){
    journal.forEach(function(x){
      h+='<div style="'+ligne+'"><span><span style="color:var(--muted);font-variant-numeric:tabular-nums;margin-right:8px">'+escHtml(x.t)+'</span>'+escHtml(x.lib)+' : <span style="color:var(--muted)">'+escHtml(ofeTexteValeur(x.origine))+'</span> → <strong>'+escHtml(ofeTexteValeur(x.actuel))+'</strong></span>'+
        '<button type="button" data-annuler-modif="'+escAttr(x.id)+'" style="'+bouton+'">'+escHtml(ofeActionAnnuler(m,x))+'</button></div>';
    });
  }
  if(e.length) h+='<div style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);margin:10px 0 2px">Écarts avec la fiche</div>';
  e.forEach(function(x){
    h+='<div style="'+ligne+'"><span>'+escHtml(x.lib)+' : <span style="color:var(--muted)">'+escHtml(ofeTexteValeur(x.fiche))+'</span> → <strong>'+escHtml(ofeTexteValeur(x.of))+'</strong></span><button type="button" data-ecart="'+escAttr(x.col)+'" style="'+bouton+'">Revenir à la fiche</button></div>';
  });
  // Le délai reste libre, mais un écart avec la commande se voit.
  const cmd=m._cmdInfo||{}, champDelai=document.getElementById('ofe-delai');
  const dateCmd=cmd.date_livraison||cmd.date_expedition;
  const ecartDelai=!!(dateCmd&&champDelai&&champDelai.value!==cmd.date_livraison&&champDelai.value!==cmd.date_expedition);
  if(ecartDelai){
    const fr=d=>d?String(d).split('-').reverse().join('/'):'vide';
    h+='<div style="'+ligne+'"><span>Délai client : <span style="color:var(--muted)">commande '+escHtml(fr(dateCmd))+'</span> → <strong>'+escHtml(fr(champDelai.value))+'</strong></span><button type="button" data-reprendre-delai="'+escAttr(dateCmd)+'" style="'+bouton+'">Reprendre la date de la commande</button></div>';
  }
  const total=journal.length+e.length+inc.length+(ecartDelai?1:0);
  let hAbs='';
  if(absents.length){
    const ouvert=!!m._absentsOuverts;
    hAbs='<div style="'+ligne+(total?'':';border-top:none')+'"><span style="color:var(--muted)">'+
      '<button type="button" data-absents-voir style="border:none;background:none;padding:0;margin-right:6px;color:var(--muted);cursor:pointer;font:inherit" aria-expanded="'+(ouvert?'true':'false')+'">'+(ouvert?'▾':'▸')+'</button>'+
      '<strong style="color:var(--text2)">Absents de l\'OF</strong> · '+absents.length+' case'+(absents.length>1?'s':'')+' vide'+(absents.length>1?'s':'')+', reprise'+(absents.length>1?'s':'')+' de la fiche à l\'impression</span>'+
      '<button type="button" data-absents-reprendre style="'+bouton+'">Tout reprendre de la fiche</button></div>';
    if(ouvert) hAbs+='<div style="padding:2px 0 6px 18px;font-size:12px;color:var(--muted);line-height:1.7">'+
      absents.map(x=>escHtml(x.lib)+' : <span style="color:var(--text2)">'+escHtml(ofeTexteValeur(x.fiche))+'</span>').join('<br>')+'</div>';
  }
  const titre=total?'<div style="font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.8px;color:var(--accent);margin-bottom:6px">À relire</div>':'';
  z.style.display=(total||absents.length)?'block':'none';
  z.innerHTML=(total||absents.length)?titre+h+hAbs:'';
  if(pied){
    pied.style.display=total?'inline-flex':'none';
    pied.textContent=total+(total>1?' points à relire':' point à relire');
  }
}
let _ofeEcartsJeton=0;
async function ofeActualiserEcarts(m){
  if(!m||!m._fiche) return;
  const jeton=++_ofeEcartsJeton;
  let p=null;
  try{
    p=await api('/api/of/proposition?fiche_id='+encodeURIComponent(m._fiche.id)+'&qte='+encodeURIComponent(_ofeQte())+
      '&valeurs='+encodeURIComponent(JSON.stringify(ofeValeursCalcul()))+'&corriges='+encodeURIComponent(JSON.stringify(ofeCorriges(m))));
  }catch(e){ return; }
  if(S.ofEditModal!==m||jeton!==_ofeEcartsJeton) return;
  m._ficheRef=p.fiche_valeurs||{};
  m._incoherences=p.incoherences||[];
  ofePeindreEcarts(m);
}
/* « Tout reprendre de la fiche » : les cases vides de l'OF reçoivent la
   valeur de la fiche, en une seule étape d'historique. */
function ofeReprendreAbsents(m){
  const r=m._ficheRef||{};
  const cols=ofeEcartsListe(m).filter(x=>String(x.of||'').trim()==='').map(x=>x.col);
  if(!cols.length) return;
  ofeMemoriser(m);
  captureSaisie('ofe-',m);
  m._dom=m._dom||{};
  cols.forEach(function(col){
    const id=OFE_CHAMPS[col];
    if(!id||r[col]===undefined) return;
    if(m._journal) delete m._journal[id];
    m._dom[id]=String(r[col]);
    m[col]=r[col];
    if(OFE_REF_DE[col]) m[OFE_REF_DE[col]]=r[OFE_REF_DE[col]]||null;
    if(m._manuels) delete m._manuels[id];
  });
  m._modifie=true;
  set({ofEditModal:m});
  renderOfEditModal();
  ofeRecalculer();
  toast(cols.length+(cols.length>1?' cases reprises':' case reprise')+' de la fiche.','success');
}
function ofeRevenirFiche(m,col,dejaMemorise){
  const r=m._ficheRef||{}, id=OFE_CHAMPS[col];
  if(!id||r[col]===undefined) return;
  if(!dejaMemorise) ofeMemoriser(m);
  if(m._journal) delete m._journal[id];
  captureSaisie('ofe-',m);
  m._dom=m._dom||{};
  m._dom[id]=String(r[col]);
  m[col]=r[col];
  if(OFE_REF_DE[col]) m[OFE_REF_DE[col]]=r[OFE_REF_DE[col]]||null;
  if(m._manuels) delete m._manuels[id];
  m._modifie=true;
  set({ofEditModal:m});
  renderOfEditModal();
  ofeRecalculer();
}
function ofeAligner(m,i){
  const x=(m._incoherences||[])[i];
  if(!x) return;
  ofeMemoriser(m);
  m._manuels=m._manuels||{};
  if(m._journal) delete m._journal[OFE_CALCULES[x.champ]];
  if(x.action==='completer'){
    const el=document.getElementById('ofe-bobines');
    if(el) el.value=String(x.attendu);
    m._manuels['ofe-bobines']=true;
    delete m._manuels['ofe-nb-levees'];
    m._qtePropose=''; m._arrondi=null; m._qteArrondir=false;
  }else{
    delete m._manuels[OFE_CALCULES[x.champ]];
  }
  m._modifie=true;
  ofePeindreCases(m);
  ofeRecalculer();
}
/* Aucune fiche pour l'article de la commande : l'ADV le signale d'un clic,
   une tâche part dans le gestionnaire avec de quoi analyser (19/11/2026).
   Effacée par erreur le même jour, remise le 22/11/2026 : le bouton
   « Signaler » appelait une fonction absente et ne faisait plus rien. */
async function ofeSignalerFicheManquante(m){
  const r=m._cmdInfo||{};
  if(!r.article) return;
  let commentaire='';
  if(typeof window.mysifaConfirm==='function'){
    const v=await window.mysifaConfirm({
      title:'Signaler la fiche manquante',
      message:'Une tâche sera créée pour l\'article '+r.article+', avec la commande, la quantité et le délai.',
      detail:'Elle part dans le gestionnaire de tâches, assignée aux administrateurs.',
      confirmLabel:'Signaler',
      saisie:{label:'Commentaire (facultatif)',placeholder:'Ex. : fiche à dupliquer d\'un produit voisin, nouveau code article du client…'},
    });
    if(v===false) return;
    commentaire=typeof v==='string'?v:'';
  }
  const lignes=((m._commandes&&m._commandes.length)?m._commandes:(r.lignes||[]))
    .map(x=>({numero:x.numero,ligne:x.ligne,qte:x.qte}));
  try{
    const res=await api('/api/of/signaler-fiche-manquante',{method:'POST',
      body:JSON.stringify({article:r.article,commandes:lignes,commentaire:commentaire})});
    m._ficheSignalee=true;
    toast(res.deja?'Déjà signalé : une tâche est ouverte pour cet article.':'Signalement envoyé au gestionnaire de tâches.');
    const info=document.getElementById('ofe-fiche-info');
    if(info) info.innerHTML=ofeInfoFiche(m);
  }catch(e){
    toast(e.message||'Signalement impossible.','error');
  }
}

/* La fiche technique d'où l'OF tire ses valeurs, consultée sans quitter la
   création (01/12/2026). Même PDF que « Prévisualiser » de la liste des
   fiches, dans une fenêtre posée au-dessus de l'OF : la fermer y ramène,
   rien n'est perdu. Étape interne de la création : hors de l'adresse. */
function ofeVoirFiche(){
  const m=S.ofEditModal;
  const f=m&&m._fiche;
  if(!f||!f.id) return;
  const ancien=document.getElementById('ofe-fiche-apercu');
  if(ancien) ancien.remove();
  const url='/api/fiches-techniques/'+encodeURIComponent(f.id)+'/pdf-preview'+(m.id?'?of_id='+encodeURIComponent(m.id):'');
  const fond=document.createElement('div');
  fond.id='ofe-fiche-apercu';
  fond.style.cssText='position:fixed;inset:0;z-index:1100;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;padding:24px;box-sizing:border-box';
  fond.innerHTML='<div role="dialog" aria-modal="true" aria-label="Fiche technique" style="width:min(1000px,100%);height:100%;display:flex;flex-direction:column;background:var(--card);border:1px solid var(--border);border-radius:14px;overflow:hidden">'+
    '<div style="display:flex;align-items:center;gap:12px;padding:12px 16px;border-bottom:1px solid var(--border)">'+
      '<div style="min-width:0;flex:1"><div style="font-size:15px;font-weight:700;color:var(--text)">Fiche technique '+escHtml(f.reference||'')+'</div>'+
      '<div style="font-size:12px;color:var(--muted)">'+escHtml([f.machine,f.format].filter(Boolean).join(' · '))+'</div></div>'+
      '<a href="'+escAttr(url)+'" target="_blank" rel="noopener" style="padding:7px 12px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-size:13px;font-weight:600;text-decoration:none;white-space:nowrap">Ouvrir dans un onglet ↗</a>'+
      '<button type="button" data-fermer aria-label="Fermer" style="width:32px;height:32px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);cursor:pointer;font-size:17px;line-height:1">×</button>'+
    '</div>'+
    '<iframe src="'+escAttr(url)+'" title="Fiche technique '+escAttr(f.reference||'')+'" style="flex:1;width:100%;border:none;background:var(--bg)"></iframe>'+
  '</div>';
  const fermer=function(){ document.removeEventListener('keydown',clavier,true); fond.remove(); };
  // Échap ferme l'aperçu seul, pas la fenêtre de l'OF en dessous.
  const clavier=function(e){ if(e.key==='Escape'){ e.preventDefault(); e.stopPropagation(); fermer(); } };
  fond.addEventListener('click',function(e){ if(e.target===fond) fermer(); });
  fond.querySelector('[data-fermer]').addEventListener('click',fermer);
  document.addEventListener('keydown',clavier,true);
  document.body.appendChild(fond);
}
window.ofeVoirFiche = ofeVoirFiche;

async function ofeVoirPdf(){
  const m=S.ofEditModal;
  if(!m) return;
  const fen=window.open('','_blank');
  try{
    const r=await fetch(API+'/api/of/apercu',{method:'POST',credentials:'include',
      headers:{'Content-Type':'application/json'},body:JSON.stringify(ofeLirePayload(m))});
    if(!r.ok) throw new Error('PDF indisponible ('+r.status+').');
    const url=URL.createObjectURL(await r.blob());
    if(fen) fen.location.href=url;
    setTimeout(function(){ URL.revokeObjectURL(url); },60000);
  }catch(e){
    if(fen) fen.close();
    toast(e.message||'PDF indisponible.','error');
  }
}
window.ofeVoirPdf = ofeVoirPdf;

/* Les corrections enregistrées redeviennent des corrections à l'ouverture. */
function ofeLireCorriges(m){
  // Les cadres libres du papier (nombre de tours, autres outils…).
  try{ m._libres=JSON.parse(m.cases_libres||'{}')||{}; }catch(e){ m._libres={}; }
  m._manuels={};
  let l=[];
  try{ l=JSON.parse(m.champs_corriges||'[]'); }catch(e){ l=[]; }
  (Array.isArray(l)?l:[]).forEach(function(c){ if(OFE_CORRIGEABLES[c]) m._manuels[OFE_CORRIGEABLES[c]]=true; });
}
function ofeCorriges(m){
  return Object.keys(OFE_CORRIGEABLES).filter(c=>(m._manuels||{})[OFE_CORRIGEABLES[c]]);
}
/* Ce que le serveur doit relire sur l'OF pour recalculer. */
function ofeValeursCalcul(){
  const v={}, m=S.ofEditModal||{};
  Object.keys(OFE_CORRIGEABLES).forEach(function(c){
    const el=document.getElementById(OFE_CORRIGEABLES[c]);
    if(!el||String(el.value).trim()==='') return;
    // Qté au mille posée par le calcul : le serveur la refait (elle suit les
    // fronts). L'envoyer la figerait à l'ancien nombre de fronts.
    if(c==='qte_au_mille'&&!(m._manuels||{})['ofe-qte-mille']&&m._qamCalcule!=null&&el.value===String(m._qamCalcule)) return;
    v[c]=el.value;
  });
  const a=document.getElementById('ofe-adhesif-label');
  if(a&&a.value) v.adhesif_label=a.value;
  return v;
}
function ofeQteSuitCommande(m){
  const v=_ofeQte();
  return !!m._qteCommandee&&(!v||v===String(m._qtePropose==null?'':m._qtePropose));
}

function _ofeQte(){
  const el=document.getElementById('ofe-qte');
  const v=el?el.value:'';
  return v===''?'':String(parseInt(v,10)||'');
}

/* Quantité portée à la levée complète par le serveur (18/11/2026). */
function ofePoserQte(m,p){
  m._arrondi=p.arrondi||null;
  if(!p.qte_proposee) return;
  const s=String(p.qte_proposee);
  const el=document.getElementById('ofe-qte');
  if(el) el.value=s;
  m._dom=m._dom||{};
  m._dom['ofe-qte']=s;
  m.qte_etiquettes=p.qte_proposee;
  m._qtePropose=s;
}

/* Revenir à la quantité commandée : elle ne sera plus arrondie ensuite. */
function ofeGarderQteCommandee(){
  const m=S.ofEditModal;
  if(!m||!m._arrondi) return;
  ofeMemoriser(m);
  const s=String(m._arrondi.commandee);
  const el=document.getElementById('ofe-qte');
  if(el) el.value=s;
  m._dom=m._dom||{};
  m._dom['ofe-qte']=s;
  m.qte_etiquettes=m._arrondi.commandee;
  m._qtePropose='';
  m._qteCommandee=null;
  m._qteArrondir=false;
  m._arrondi=null;
  m._modifie=true;
  ofeRecalculer();
}
window.ofeGarderQteCommandee = ofeGarderQteCommandee;

async function ofeChercherFiche(q){
  const zone=document.getElementById('ofe-fiche-res');
  const m=S.ofEditModal;
  if(!zone||!m) return;
  q=(q||'').trim();
  if(!q){ zone.innerHTML=''; m._fichesTrouvees=[]; return; }
  let r=null;
  try{
    r=await api('/api/fiches-techniques/list?limit=8&q='+encodeURIComponent(q));
  }catch(e){
    zone.innerHTML='<div style="font-size:12px;color:var(--danger)">'+escHtml(e.message||'Recherche impossible.')+'</div>';
    return;
  }
  // Une réponse arrivée après une frappe plus récente ne doit pas l'écraser.
  const champ=document.getElementById('ofe-fiche-q');
  if(!champ||champ.value.trim()!==q) return;
  m._fichesTrouvees=(r&&r.rows)||[];
  m._ficheIdx=m._fichesTrouvees.length?0:-1;
  ofePeindreFiches(q);
}

function ofePeindreFiches(q){
  const zone=document.getElementById('ofe-fiche-res');
  const m=S.ofEditModal;
  if(!zone||!m) return;
  const l=m._fichesTrouvees||[];
  if(!l.length){
    zone.innerHTML='<div style="font-size:12px;color:var(--muted);padding:6px 2px">Aucun résultat pour « '+escHtml(q||'')+' »</div>';
    return;
  }
  // Des cartes avec un vrai bouton : une simple ligne surlignée ne se
  // lisait pas comme un choix à faire, et l'OF restait sans calcul ni
  // aperçu sans qu'on comprenne pourquoi (retour du 17/11/2026).
  const depuisCommande=!q;
  zone.innerHTML=(depuisCommande?'<div style="font-size:12px;font-weight:700;color:var(--danger);margin:2px 0 6px">'+
      'Choisissez la fiche technique : les quantités et l\'aperçu en dépendent.</div>':'')+
    l.map(function(f,i){
    const actif=i===m._ficheIdx;
    return '<button type="button" data-fiche-id="'+escAttr(String(f.id))+'" '+
      'style="display:flex;width:100%;gap:10px;align-items:center;text-align:left;padding:9px 12px;margin-bottom:4px;border-radius:8px;cursor:pointer;font-family:inherit;font-size:13px;color:var(--text);'+
      'border:1px solid '+(actif?'var(--accent)':'var(--border)')+';background:'+(actif?'var(--accent-bg)':'var(--bg)')+'">'+
      '<strong>'+escHtml(f.reference||'')+'</strong>'+
      '<span style="color:var(--muted);font-size:12px;flex:1">'+escHtml([f.machine,f.format].filter(Boolean).join(' · '))+'</span>'+
      '<span style="font-size:12px;font-weight:700;color:var(--accent)">Choisir →</span>'+
      '</button>';
  }).join('');
  zone.querySelectorAll('[data-fiche-id]').forEach(function(b){
    b.onclick=function(){ ofeChoisirFiche(Number(b.getAttribute('data-fiche-id'))); };
  });
}

async function ofeChoisirFiche(ficheId){
  const m=S.ofEditModal;
  if(!m||!ficheId) return;
  // Choisie à la main (le cas d'office repose le drapeau après l'appel).
  m._ficheAuto=false;
  captureSaisie('ofe-',m);
  // Une autre fiche, c'est un autre OF : tout repart de zéro (retour du
  // 19/11/2026). Ce qui serait perdu est d'abord annoncé.
  if(m._ficheRef||m.id){
    if(!(await ofeConfirmerRemiseAZero(m,'Changer de fiche technique'))) return;
    ofeViderOF(m);
  }
  // Tant que l'ADV n'a pas tapé la quantité, elle repart de la commande : le
  // nombre de fronts, donc la levée, change avec la fiche.
  const saisie=String((m._dom&&m._dom['ofe-qte'])==null?'':m._dom['ofe-qte']).trim();
  const arrondir=!!m._qteCommandee&&(!saisie||saisie===String(m._qtePropose==null?'':m._qtePropose));
  const qteDemandee=arrondir?String(m._qteCommandee):_ofeQte();
  let p=null;
  try{
    p=await api('/api/of/proposition?fiche_id='+encodeURIComponent(ficheId)+'&qte='+encodeURIComponent(qteDemandee)+(arrondir?'&arrondir=1':''));
  }catch(e){
    toast(e.message||'Fiche technique illisible.','error');
    return;
  }
  m._dom=m._dom||{};
  m._qteArrondir=false;
  if(arrondir) ofePoserQte(m,p); else m._arrondi=null;
  m._manuels=m._manuels||{};
  const poses=[];
  Object.keys(p.champs||{}).forEach(function(col){
    const val=p.champs[col];
    if(OFE_REFS.indexOf(col)>=0){ m[col]=val; poses.push(col); return; }
    const id=OFE_CHAMPS[col]||OFE_CALCULES[col];
    if(!id||m._manuels[id]) return;
    m._dom[id]=String(val);
    m[col]=val;
    poses.push(col);
  });
  m._ficheCols=poses;
  m._qamCalcule=m._dom['ofe-qte-mille'];
  m._ficheRef=p.fiche_valeurs||{};
  m._incoherences=p.incoherences||[];
  m._fiche=p.fiche;
  m._auMetre=!!p.au_metre;
  m._modifie=true;
  m._ficheManques=p.manques||[];
  m._ficheCalcules=p.calcules||[];
  m._fichesTrouvees=[];
  set({ofEditModal:m});
  renderOfEditModal();
  const q=document.getElementById('ofe-qte');
  if(q&&!q.value) q.focus({preventScroll:true});
  ofeControler(m);
}
window.ofeChoisirFiche = ofeChoisirFiche;

/* Ce qu'une remise à zéro ferait perdre : corrections, cases libres remplies,
   écarts avec la fiche. */
function ofeTravailEnCours(m){
  // Une case corrigée qui s'écarte aussi de la fiche ne compte qu'une fois.
  const cols=new Set(ofeCorriges(m).concat(ofeEcartsListe(m).map(x=>x.col)));
  let n=cols.size;
  document.querySelectorAll('.ofe-feuille [data-libre]').forEach(function(el){ if(el.value.trim()) n++; });
  const obs=document.getElementById('ofe-observations');
  if(obs&&obs.value.trim()) n++;
  return n;
}
async function ofeConfirmerRemiseAZero(m,geste){
  captureSaisie('ofe-',m);
  const n=ofeTravailEnCours(m);
  if(!n&&!m.id) return true;
  return await prodConfirmer({
    title:'Repartir de zéro',
    message:geste+' remet l\'OF à zéro : toutes ses cases repartent de la commande et de la fiche.',
    detail:n?(n+(n>1?' valeurs corrigées ou saisies à la main seront perdues.':' valeur corrigée ou saisie à la main sera perdue.'))
            :'Les valeurs enregistrées de cet OF seront remplacées.',
    confirmLabel:'Repartir de zéro', cancelLabel:'Annuler', danger:true,
  });
}
/* Vide l'OF : tout ce qui découle de la fiche ou a été corrigé. Restent le
   numéro, la date de création et le délai ; la quantité repart de la commande
   quand il y en a une. */
function ofeViderOF(m){
  m._dom=m._dom||{};
  const avecCommande=!!(m._commandes&&m._commandes.length);
  const garder=['ofe-numero','ofe-date','ofe-delai','ofe-delai-etape2'].concat(avecCommande?[]:['ofe-qte']);
  Object.keys(m._dom).forEach(function(id){ if(garder.indexOf(id)<0) delete m._dom[id]; });
  const cols=new Set(Object.keys(OFE_FEUILLE).concat(Object.keys(OFE_CHAMPS),Object.keys(OFE_CORRIGEABLES),OFE_REFS,
    ['outil_alt_forme','outil_alt_numero','outil_alt_angle','outil_alt_fournisseur','texte_bobinettes']));
  ['of_numero','date_creation','delai_client'].concat(avecCommande?[]:['qte_etiquettes']).forEach(c=>cols.delete(c));
  cols.forEach(function(c){ m[c]=null; });
  if(avecCommande){ m.qte_etiquettes=null; m._qtePropose=null; }
  m._manuels={}; m._libres={}; m.cases_libres=null; m.champs_corriges=null; m._journal={}; m._origines={}; m._annuler=[]; m._refaire=[]; m._sessionHisto=null;
  m._ficheRef=null; m._incoherences=[]; m._ficheCols=[]; m._arrondi=null; m._qteArrondir=false;
  m._ficheManques=[]; m._ficheCalcules=[];
}

function ofeChangerFiche(){
  const m=S.ofEditModal;
  if(!m) return;
  captureSaisie('ofe-',m);
  ofeOuvrirChoixFiche(m);
}
window.ofeChangerFiche = ofeChangerFiche;

/* Choisir la fiche technique dans une fenêtre à part, comme les commandes
   (retour du 19/11/2026 : la recherche dans l'étape 2 était à l'étroit). Les
   fiches du produit de la commande s'affichent d'emblée, la recherche couvre
   toutes les fiches. La fiche en place ne change qu'au choix d'une autre. */
async function ofeOuvrirChoixFiche(mDepart){
  const m=mDepart||S.ofEditModal;
  if(!m||document.getElementById('ofe-cf-fond')) return;
  const article=(m._cmdInfo&&m._cmdInfo.article)||(m._fiche&&String(m._fiche.reference||'').split(' - ')[0].trim())||'';
  const actuelle=m._fiche?m._fiche.id:null;
  let fiches=[], vise=-1, minuteur=null, jeton=0;
  const fond=document.createElement('div');
  fond.id='ofe-cf-fond';
  fond.style.cssText='position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:1200;display:flex;align-items:center;justify-content:center;padding:16px;box-sizing:border-box';
  fond.innerHTML='<div role="dialog" aria-modal="true" aria-label="Choisir la fiche technique" style="background:var(--card);border:1px solid var(--border);border-radius:14px;width:100%;max-width:880px;max-height:82vh;display:flex;flex-direction:column;overflow:hidden">'+
    '<div style="display:flex;align-items:flex-start;gap:12px;padding:16px 20px;border-bottom:1px solid var(--border)">'+
      '<div style="flex:1"><div style="font-size:16px;font-weight:800;color:var(--text)">Choisir la fiche technique</div>'+
      '<div style="font-size:12px;color:var(--muted);margin-top:2px">'+(article?'Article de la commande : <strong style="color:var(--text)">'+escHtml(article)+'</strong> · ':'')+
      'les quantités et l\'OF en découlent.</div></div>'+
      '<button type="button" data-cf-fermer aria-label="Fermer" style="width:30px;height:30px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);cursor:pointer;font-size:16px;line-height:1">×</button></div>'+
    '<div style="padding:12px 20px;border-bottom:1px solid var(--border)"><input data-cf-q type="search" autocomplete="off" placeholder="Rechercher une fiche : référence, format, machine, support…" '+
      'style="width:100%;box-sizing:border-box;padding:10px 12px;border-radius:9px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-family:inherit;font-size:14px;outline:none"></div>'+
    '<div data-cf-liste style="overflow-y:auto;flex:1;min-height:120px"></div>'+
    '<div style="display:flex;align-items:center;gap:10px;padding:12px 20px;border-top:1px solid var(--border);background:var(--bg)">'+
      '<span data-cf-pied style="flex:1;font-size:12px;color:var(--muted)"></span>'+
      '<button type="button" data-cf-fermer style="padding:9px 16px;border-radius:9px;border:1px solid var(--border);background:var(--card);color:var(--text2);cursor:pointer;font-family:inherit;font-size:13px;font-weight:600">Annuler</button></div>'+
    '</div>';
  document.body.appendChild(fond);
  const q=fond.querySelector('[data-cf-q]'), liste=fond.querySelector('[data-cf-liste]'), pied=fond.querySelector('[data-cf-pied]');
  const fermer=function(){ document.removeEventListener('keydown',clavier,true); fond.remove(); };
  const choisir=function(f){ if(!f) return; fermer(); if(f.id!==actuelle) ofeChoisirFiche(f.id); };
  const peindre=function(titre){
    if(!fiches.length){
      liste.innerHTML='<div style="padding:28px 20px;text-align:center;font-size:13px;color:var(--muted)">'+
        (q.value.trim()?'Aucune fiche pour « '+escHtml(q.value.trim())+' ».'
          :(article?'Aucune fiche technique pour l\'article '+escHtml(article)+'. Cherchez une autre fiche (un motif sera demandé), ou signalez la fiche manquante depuis l\'étape 2.'
                   :'Tapez une référence, un format ou une machine.'))+'</div>';
      pied.textContent='';
      return;
    }
    liste.innerHTML=(titre?'<div style="padding:10px 20px 4px;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--muted)">'+escHtml(titre)+'</div>':'')+
      fiches.map(function(f,i){
        const duProduit=article&&(f.ref_produit_norm===article||String(f.reference||'').split(' - ')[0].trim()===article);
        return '<div data-cf-i="'+i+'" style="display:grid;grid-template-columns:minmax(150px,1.3fr) 110px minmax(90px,1fr) minmax(120px,1.2fr);gap:12px;align-items:center;padding:10px 20px;cursor:pointer;border-bottom:1px solid var(--border);font-size:13px;color:var(--text)">'+
          '<span style="display:flex;align-items:center;gap:6px;min-width:0"><strong style="font-family:ui-monospace,Menlo,Consolas,monospace;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escHtml(f.reference||'')+'</strong>'+
            (f.id===actuelle?'<span style="font-size:10px;font-weight:700;padding:2px 6px;border-radius:6px;background:var(--accent-bg);color:var(--accent)">actuelle</span>':'')+
            (duProduit&&f.id!==actuelle?'<span style="font-size:10px;font-weight:700;padding:2px 6px;border-radius:6px;background:var(--accent-bg);color:var(--accent)">commande</span>':'')+'</span>'+
          '<span style="color:var(--text2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escHtml(f.machine||'—')+'</span>'+
          '<span style="color:var(--text2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escHtml(f.format||'')+'</span>'+
          '<span style="color:var(--muted);font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="'+escAttr([f.support,f.conditionnement].filter(Boolean).join(' · '))+'">'+escHtml([f.support,f.conditionnement].filter(Boolean).join(' · '))+'</span>'+
          '</div>';
      }).join('');
    // Le survol ne fait que déplacer la surbrillance : redessiner la liste
    // sous la souris faisait perdre le clic.
    liste.querySelectorAll('[data-cf-i]').forEach(function(el){
      el.addEventListener('click',function(){ choisir(fiches[Number(el.getAttribute('data-cf-i'))]); });
      el.addEventListener('mouseenter',function(){ marquer(Number(el.getAttribute('data-cf-i'))); });
    });
    marquer(vise);
    pied.textContent=fiches.length+(fiches.length>1?' fiches':' fiche')+' · Entrée pour choisir, Échap pour fermer';
  };
  const marquer=function(i){
    vise=i;
    liste.querySelectorAll('[data-cf-i]').forEach(function(el){
      const oui=Number(el.getAttribute('data-cf-i'))===i;
      el.style.background=oui?'color-mix(in srgb,var(--accent) 18%,transparent)':'';
      el.style.boxShadow=oui?'inset 4px 0 0 var(--accent)':'';
    });
  };
  const charger=async function(){
    const t=q.value.trim(), monJeton=++jeton;
    const cherche=t||article;
    if(!cherche){ fiches=[]; vise=-1; peindre(''); return; }
    liste.innerHTML='<div style="padding:22px 20px;font-size:13px;color:var(--muted)">Recherche…</div>';
    let r=null;
    try{ r=await api('/api/fiches-techniques/list?limit=40&q='+encodeURIComponent(cherche)); }catch(e){
      if(monJeton===jeton) liste.innerHTML='<div style="padding:22px 20px;font-size:13px;color:var(--danger)">'+escHtml(e.message||'Recherche impossible.')+'</div>';
      return;
    }
    if(monJeton!==jeton) return;
    fiches=(r&&r.rows)||[];
    // Sans recherche : seulement les fiches du produit de la commande, la
    // fiche actuelle en tête.
    if(!t&&article) fiches=fiches.filter(f=>f.ref_produit_norm===article||String(f.reference||'').split(' - ')[0].trim()===article);
    fiches.sort((a,b)=>(b.id===actuelle)-(a.id===actuelle));
    vise=fiches.length?0:-1;
    peindre(t?'':(article?'Fiches du produit '+article:''));
  };
  const clavier=function(e){
    if(e.key==='Escape'){ e.stopPropagation(); e.preventDefault(); fermer(); return; }
    if(!fiches.length) return;
    if(e.key==='ArrowDown'||e.key==='ArrowUp'){
      e.preventDefault();
      marquer((vise+(e.key==='ArrowDown'?1:-1)+fiches.length)%fiches.length);
      const el=liste.querySelector('[data-cf-i="'+vise+'"]'); if(el) el.scrollIntoView({block:'nearest'});
    }else if(e.key==='Enter'){ e.preventDefault(); choisir(fiches[vise]); }
  };
  document.addEventListener('keydown',clavier,true);
  fond.addEventListener('mousedown',function(e){ if(e.target===fond) fermer(); });
  fond.querySelectorAll('[data-cf-fermer]').forEach(b=>b.addEventListener('click',fermer));
  q.addEventListener('input',function(){ clearTimeout(minuteur); minuteur=setTimeout(charger,220); });
  requestAnimationFrame(function(){ q.focus(); });
  charger();
}
window.ofeOuvrirChoixFiche = ofeOuvrirChoixFiche;

/* Retirer une ligne de commande de l'OF en création, d'un clic sur sa croix.
   L'OF repart de zéro sur les commandes qui restent (retour du 19/11/2026). */
async function ofeRetirerCommande(i){
  const m=S.ofEditModal;
  if(!m||m.id) return;
  if(!(await ofeConfirmerRemiseAZero(m,'Retirer cette ligne de commande'))) return;
  ofeRemettreSurCommandes(m,(m._commandes||[]).filter((x,k)=>k!==i));
}
/* L'OF repart des commandes données : fiche, quantités et cases à zéro. */
function ofeRemettreSurCommandes(m,commandes){
  const val=id=>String((m._dom||{})[id]==null?'':m._dom[id]).trim();
  const numeroPropose=val('ofe-numero')===String(m._numeroPropose||'');
  const delaiPropose=val('ofe-delai')===String(m._delaiPropose||'');
  m._commandes=commandes;
  ofeViderOF(m);
  m._fiche=null; m._ficheAuto=false; m._ficheAvant=null;
  m._cmdInfo=null; m._qteCommandee=null; m._modifie=true;
  if(numeroPropose){ m._dom['ofe-numero']=''; m.of_numero=null; m._numeroPropose=null; }
  if(delaiPropose){ m._dom['ofe-delai']=''; m.delai_client=null; m._delaiPropose=null; }
  set({ofEditModal:m});
  renderOfEditModal();
  ofeControler(m);
  if(m._commandes.length) ofeDepuisCommandes(m);
}
window.ofeRetirerCommande = ofeRetirerCommande;

/* Recalcul au fil de la frappe du nombre d'étiquettes. Pas de re-render :
   les cases sont posées une à une, le champ garde son focus. */
async function ofeRecalculer(){
  const m=S.ofEditModal;
  if(!m||!m._fiche) return;
  const arrondir=!!m._qteArrondir&&!!m._qteCommandee;
  const qte=arrondir?String(m._qteCommandee):_ofeQte();
  const jeton=++_ofeCalcJeton;
  let p=null;
  try{
    p=await api('/api/of/proposition?fiche_id='+encodeURIComponent(m._fiche.id)+'&qte='+encodeURIComponent(qte)+(arrondir?'&arrondir=1':'')+
      '&valeurs='+encodeURIComponent(JSON.stringify(ofeValeursCalcul()))+'&corriges='+encodeURIComponent(JSON.stringify(ofeCorriges(m))));
  }catch(e){ return; }
  // Une frappe arrivée pendant la demande l'emporte sur sa réponse.
  if(S.ofEditModal!==m||jeton!==_ofeCalcJeton) return;
  m._dom=m._dom||{};
  if(arrondir){ m._qteArrondir=false; ofePoserQte(m,p); }
  else if(((m._manuels||{})['ofe-nb-levees']||(m._manuels||{})['ofe-bobines'])&&p.qte_proposee){
    // Levées ou bobines corrigées : la quantité les suit.
    const s=String(p.qte_proposee), champ=document.getElementById('ofe-qte');
    if(champ&&!ofeEnFrappe(champ)){
      if(champ.value!==s) ofeMarquerSuivi(champ);
      champ.value=s;
      m._dom['ofe-qte']=s; m.qte_etiquettes=p.qte_proposee;
    }
  }
  m._manuels=m._manuels||{};
  Object.keys(OFE_CALCULES).forEach(function(col){
    const id=OFE_CALCULES[col];
    if(m._manuels[id]) return;
    const val=(p.champs||{})[col];
    const txt=(val===undefined||val===null)?'':String(val);
    const el=document.getElementById(id);
    // La case où l'ADV tape ne se réécrit jamais sous ses doigts (retour du
    // 19/11/2026 : vider « 33 » pour taper 40 donnait 340).
    if(ofeEnFrappe(el)) return;
    if(el){
      if(el.value!==''&&el.value!==txt) ofeMarquerSuivi(el);
      el.value=txt;
    }
    m._dom[id]=txt;
    m[col]=(val===undefined)?null:val;
  });
  // La qté au mille suit le nombre de fronts tant qu'elle n'est pas corrigée.
  const qamEl=document.getElementById('ofe-qte-mille'), qam=(p.champs||{}).qte_au_mille;
  if(qamEl&&!m._manuels['ofe-qte-mille']&&!ofeEnFrappe(qamEl)&&qam!=null){
    const t=String(qam);
    if(qamEl.value!==''&&qamEl.value!==t) ofeMarquerSuivi(qamEl);
    qamEl.value=t; m._dom['ofe-qte-mille']=t; m.qte_au_mille=qam; m._qamCalcule=t;
  }
  ofePeindreCases(m);
  m._ficheManques=p.manques||[];
  m._ficheCalcules=p.calcules||[];
  m._auMetre=!!p.au_metre;
  const info=document.getElementById('ofe-fiche-info');
  if(info) info.innerHTML=ofeInfoFiche(m);
  ofeApercuPlusTard(m);
}

/* Aperçu en direct de l'OF (15/11/2026). Le serveur imprime la saisie en
   cours sur le modèle atelier, sans rien enregistrer. Une demande partie
   avant une frappe plus récente est ignorée à son retour. */
let _ofeApercuTimer=null, _ofeApercuJeton=0;
function ofeApercuPlusTard(m,delai){
  clearTimeout(_ofeApercuTimer);
  _ofeApercuTimer=setTimeout(function(){ ofeApercu(m); }, delai==null?450:delai);
}
async function ofeApercu(m){
  if(!m||S.ofEditModal!==m||(!m._fiche&&!m.id)) return;
  ofeActualiserEcarts(m);
  if(document.querySelector('.ofe-feuille')){
    // La feuille montre déjà les cases : seules les bobinettes en découlent.
    const jetonB=++_ofeApercuJeton;
    try{
      const r=await api('/api/of/apercu-derives',{method:'POST',body:JSON.stringify(ofeLirePayload(m))});
      if(jetonB!==_ofeApercuJeton) return;
      (r.bobinettes||[]).forEach(function(t,i){ const el=document.getElementById('ofe-bob-'+i); if(el) el.textContent=t; });
    }catch(e){}
    return;
  }
  const cadre=document.getElementById('ofe-apercu');
  const etat=document.getElementById('ofe-apercu-etat');
  if(!cadre) return;
  const jeton=++_ofeApercuJeton;
  if(etat) etat.textContent='Mise à jour…';
  let blob=null;
  try{
    const r=await fetch(API+'/api/of/apercu',{method:'POST',credentials:'include',
      headers:{'Content-Type':'application/json'},body:JSON.stringify(ofeLirePayload(m))});
    if(!r.ok) throw new Error('Aperçu indisponible ('+r.status+').');
    blob=await r.blob();
  }catch(e){
    if(jeton===_ofeApercuJeton&&etat) etat.textContent=e.message||'Aperçu indisponible.';
    return;
  }
  if(jeton!==_ofeApercuJeton||S.ofEditModal!==m) return;
  const ancien=m._apercuUrl;
  m._apercuUrl=URL.createObjectURL(blob);
  const vivant=document.getElementById('ofe-apercu');
  if(vivant){
    vivant.style.display='block';
    // location.replace et pas src : chaque changement de src ajoutait une
    // entrée à l'historique du navigateur. En fermant un OF existant, le
    // « Retour » de l'adresse retombait alors sur un ancien aperçu déjà
    // libéré — page « blob:… » introuvable dans Safari (17/11/2026).
    const url=m._apercuUrl+'#view=FitH&toolbar=0';
    try{ vivant.contentWindow.location.replace(url); }catch(e){ vivant.src=url; }
    const vide=document.getElementById('ofe-apercu-vide');
    if(vide) vide.style.display='none';
  }
  if(ancien) setTimeout(function(){ URL.revokeObjectURL(ancien); },2000);
  if(etat) etat.textContent='À jour';
}

/* Concordance fiche / commandes (15/11/2026). Le serveur refuse un OF
   dont la fiche n'est l'article d'aucune commande cochée, sauf motif. On le
   dit ici dès que la fiche ou les commandes changent, sans attendre
   « Créer ». */
async function ofeControler(m){
  if(!m||m.id) return;
  const refEl=document.getElementById('ofe-reference');
  const ref=refEl?refEl.value:(m.reference||'');
  const l=(m._commandes||[]).map(x=>({numero:x.numero,ligne:x.ligne,qte:x.qte}));
  if(!m._fiche||!l.length){
    const avant=ofePlanContestee(m);
    m._controle=null; ofePeindreEcart(m);
    if(avant&&m._planChoix&&!m._planChoix.manuel&&m._planChoix.action==='relier'){ ofePlanDefauts(m); ofePlanPeindre(m); }
    return;
  }
  let r=null;
  try{
    r=await api('/api/of/controle?fiche_id='+encodeURIComponent(m._fiche.id)+
      '&reference='+encodeURIComponent(ref||'')+'&c='+encodeURIComponent(JSON.stringify(l)));
  }catch(e){ return; }
  if(S.ofEditModal!==m) return;
  const avant=ofePlanContestee(m);
  m._controle=r;
  ofePeindreEcart(m);
  // Le verdict change ce que l'étape 4 coche d'office, tant que l'ADV n'y a
  // pas touché.
  if(ofePlanContestee(m)!==avant&&m._planChoix&&!m._planChoix.manuel&&m._planChoix.action==='relier'){
    ofePlanDefauts(m); ofePlanPeindre(m);
  }
}

function ofeEcartHtml(m){
  const c=m._controle;
  if(!c||c.ok) return '';
  const v=(m._dom&&m._dom['ofe-motif-ecart'])||'';
  return '<div style="border:1px solid var(--danger);border-radius:8px;padding:10px 12px;font-size:12px;line-height:1.6">'+
    '<div style="color:var(--danger);font-weight:600">'+escHtml(c.message)+'</div>'+
    '<label style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);display:block;margin:8px 0 4px">Motif de l\'écart — obligatoire pour créer quand même</label>'+
    '<textarea id="ofe-motif-ecart" rows="2" placeholder="Ex. : nouveau code article du client, fiche pas encore dupliquée" '+
    'style="width:100%;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:8px 11px;color:var(--text);font-size:13px;font-family:inherit;outline:none;box-sizing:border-box;resize:vertical">'+
    escHtml(v)+'</textarea></div>';
}

function ofePeindreEcart(m){
  const z=document.getElementById('ofe-ecart');
  if(!z) return;
  const t=document.getElementById('ofe-motif-ecart');
  if(t){ m._dom=m._dom||{}; m._dom['ofe-motif-ecart']=t.value; }
  z.innerHTML=ofeEcartHtml(m);
}

/* Les commandes cochées proposent la fiche, la quantité et le délai.
   Rend true quand une fiche a été prise ou proposée : la reprise de la fiche
   de fabrication RVGI n'a alors plus lieu d'être. Une quantité ou un délai
   déjà saisis ne sont jamais remplacés. */
async function ofeDepuisCommandes(m){
  const l=m._commandes||[];
  if(!l.length) return false;
  let r=null;
  try{
    const c=JSON.stringify(l.map(x=>({numero:x.numero,ligne:x.ligne,qte:x.qte})));
    r=await api('/api/of/depuis-commandes?c='+encodeURIComponent(c)+(m.id?'&of_id='+encodeURIComponent(m.id):''));
  }catch(e){ return false; }
  if(S.ofEditModal!==m) return true;
  captureSaisie('ofe-',m);
  m._dom=m._dom||{};
  // Quantité et délai SUIVENT les commandes tant que l'ADV ne les a pas
  // tapés : décocher L1 et garder L2 doit donner la quantité de L2 seule
  // (retour du 17/11/2026). Une valeur saisie à la main ne bouge plus.
  const val=id=>String(m._dom[id]==null?'':m._dom[id]).trim();
  const suit=(id,propose)=>!val(id)||val(id)===String(propose==null?'':propose);
  let qteChangee=false;
  if(suit('ofe-qte',m._qtePropose)){
    const q=r.qte_etiquettes?String(r.qte_etiquettes):'';
    qteChangee=q!==val('ofe-qte');
    m._dom['ofe-qte']=q; m.qte_etiquettes=r.qte_etiquettes||null; m._qtePropose=q;
    // La levée dépend de la fiche : l'arrondi vient avec sa proposition.
    m._qteCommandee=r.qte_etiquettes||null; m._qteArrondir=!!r.qte_etiquettes; m._arrondi=null;
  }
  if(suit('ofe-delai',m._delaiPropose)){
    const d=r.delai_client||'';
    m._dom['ofe-delai']=d; m.delai_client=d||null; m._delaiPropose=d;
  }
  // Le numéro exact de la création, suffixe « (2) » compris s'il est déjà
  // pris. Un numéro tapé par l'ADV n'est jamais remplacé.
  const numActuel=String(m._dom['ofe-numero']==null?(m.of_numero||''):m._dom['ofe-numero']).trim();
  if(m.id){
    // OF existant : son numéro peut déjà être sur un dossier, une étiquette,
    // un papier atelier. On ne le change jamais d'office : on PROPOSE celui
    // des nouvelles commandes, à accepter d'un clic (17/11/2026).
    m._numeroSuggere=(r.numero&&r.numero!==numActuel)?r.numero:null;
  }else if(r.numero&&(!numActuel||numActuel===m._numeroPropose)){
    m._dom['ofe-numero']=r.numero; m.of_numero=r.numero; m._numeroPropose=r.numero;
  }
  m._cmdInfo=r;
  if(r.au_metre!==undefined&&(r.fiches||[]).length) m._auMetre=!!r.au_metre;
  const f=r.fiches||[];
  // Une fiche prise d'office pour l'ancienne commande suit le produit des
  // nouvelles ; une fiche choisie à la main reste.
  if(m._fiche&&m._ficheAuto&&r.article&&String(m._fiche.reference||'').split(' - ')[0].trim()!==r.article){
    m._fiche=null;
  }
  set({ofEditModal:m});
  renderOfEditModal();
  ofeControler(m);
  if(m._fiche){
    if(qteChangee) ofeRecalculer();
    return f.length>0;
  }
  // Un OF existant sans fiche retrouvée : la fiche n'est que proposée,
  // jamais posée d'office (elle réécrirait tout le produit de l'OF).
  if(f.length===1&&!m.id){
    await ofeChoisirFiche(f[0].id);
    m._ficheAuto=true;
    return true;
  }
  if(f.length>=1){
    ofeOuvrirChoixFiche(m);
    return true;
  }
  // Plusieurs articles ou aucun : c'est dit sous la fiche (ofeInfoFiche),
  // en clair et sans toast qui disparaît.
  return false;
}

/* Les deux dates de la commande sous le délai client. Le délai des OF
   Access est la date de livraison 3 fois sur 4, la date d'expédition
   parfois : la livraison est proposée, l'autre se prend d'un clic. */
function ofeDatesHtml(m){
  const r=m._cmdInfo;
  if(!r||(!r.date_livraison&&!r.date_expedition)) return '';
  const actuel=(m._dom&&m._dom['ofe-delai']!==undefined)?m._dom['ofe-delai']:(m.delai_client||'');
  const fr=d=>String(d).split('-').reverse().join('/');
  const puce=function(lib,d){
    if(!d) return '';
    const choisi=actuel===d;
    return '<button type="button" data-delai="'+escAttr(d)+'" title="Prendre cette date comme délai client" '+
      'style="padding:5px 10px;border-radius:8px;cursor:pointer;font-family:inherit;font-size:12px;'+
      (choisi?'border:1px solid var(--accent);background:var(--accent-bg);color:var(--accent);font-weight:700'
             :'border:1px solid var(--border);background:var(--bg);color:var(--text)')+'">'+
      escHtml(lib)+' '+escHtml(fr(d))+'</button>';
  };
  return '<div style="grid-column:1/-1;display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:12px;color:var(--muted)">'+
    'Dates de la commande :'+ofeDatesPuces(m)+'</div>';
}
/* Les dates de la commande, en boutons. Seule cette partie se redessine : le
   champ de date libre voisin garde son focus pendant la saisie. */
function ofeDatesPuces(m){
  const r=m._cmdInfo||{};
  const actuel=(m._dom&&m._dom['ofe-delai']!==undefined)?m._dom['ofe-delai']:(m.delai_client||'');
  const fr=d=>String(d).split('-').reverse().join('/');
  const puce=function(lib,d){
    if(!d) return '';
    const choisi=actuel===d;
    return '<button type="button" data-delai="'+escAttr(d)+'" title="Prendre cette date comme délai client" '+
      'style="padding:5px 10px;border-radius:8px;cursor:pointer;font-family:inherit;font-size:12px;'+
      (choisi?'border:1px solid var(--accent);background:var(--accent-bg);color:var(--accent);font-weight:700'
             :'border:1px solid var(--border);background:var(--bg);color:var(--text)')+'">'+
      escHtml(lib)+' '+escHtml(fr(d))+'</button>';
  };
  return '<span id="ofe-dates" style="display:inline-flex;align-items:center;gap:8px;flex-wrap:wrap">'+
    puce('Livraison',r.date_livraison)+puce('Expédition',r.date_expedition)+'</span>';
}
/* Ordinateur : un seul endroit pour le délai, les dates de la commande en
   boutons et une date libre au calendrier, à égalité (retour du 19/11/2026). */
function ofeDelaiHtml(m){
  const actuel=ofeIso((m._dom&&m._dom['ofe-delai']!==undefined)?m._dom['ofe-delai']:(m.delai_client||''))||'';
  const r=m._cmdInfo||{};
  const libre=!!actuel&&actuel!==r.date_livraison&&actuel!==r.date_expedition;
  return '<div style="grid-column:1/-1;display:flex;align-items:center;gap:10px;flex-wrap:wrap;font-size:12px;color:var(--muted)">'+
    '<span style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px">Délai</span>'+
    ((r.date_livraison||r.date_expedition)?ofeDatesPuces(m):'<span id="ofe-dates"></span>')+
    '<input id="ofe-delai-etape2" type="date" value="'+escAttr(actuel)+'"'+(actuel?'':' data-vide')+' title="Choisir librement le délai client" '+
    'style="background:var(--card);border:1px solid '+(libre?'var(--accent)':'var(--border)')+';border-radius:8px;padding:5px 9px;color:var(--text);font-size:13px;font-family:inherit;outline:none;cursor:pointer">'+
    '<span class="ofe-a-choisir">à choisir</span>'+
    '</div>';
}

// Un clic sur une date de la commande la prend comme délai client.
function ofeBrancherDates(overlay,m){
  overlay.querySelectorAll('[data-delai]').forEach(function(b){
    b.addEventListener('click',function(){
      ofeMemoriser(m);
      const d=b.getAttribute('data-delai');
      const champ=document.getElementById('ofe-delai');
      if(champ) champ.value=d;
      m._dom=m._dom||{}; m._dom['ofe-delai']=d; m.delai_client=d;
      // Une date de la commande continue de suivre la commande.
      m._delaiPropose=d;
      m._modifie=true;
      ofeRepeindreDates(overlay,m);
      ofePeindreEcarts(m);
      ofeApercuPlusTard(m);
    });
  });
}
function ofeRepeindreDates(overlay,m){
  // Le délai de l'étape 2 et celui de la feuille ne font qu'un.
  const a=document.getElementById('ofe-delai'), b=document.getElementById('ofe-delai-etape2');
  if(a&&b&&document.activeElement!==b) b.value=a.value;
  if(a&&b){
    const r=m._cmdInfo||{};
    const libre=!!a.value&&a.value!==r.date_livraison&&a.value!==r.date_expedition;
    b.style.borderColor=libre?'var(--accent)':'var(--border)';
  }
  const z=document.getElementById('ofe-dates');
  if(!z) return;
  z.outerHTML=ofeDatesPuces(m);
  ofeBrancherDates(overlay,m);
}

function ofeInfoFiche(m){
  const calc=(m._ficheCalcules||[]).map(c=>OFE_CALCULES_LIBELLES[c]||c);
  const libelles=Object.assign({},OFE_CALCULES_LIBELLES,OFE_SOURCES_LIBELLES);
  const mene=(m._manuels||{})['ofe-nb-levees']?'levées':((m._manuels||{})['ofe-bobines']?'bobines':'');
  const manuels=ofeCorriges(m).filter(c=>c!=='nb_levees'&&c!=='qte_bobines').map(c=>libelles[c]||c);
  let h='';
  const r=m._cmdInfo;
  if(r&&!r.article&&(m._commandes||[]).length){
    // Jamais de silence : sans article, la fenêtre resterait vide sans dire
    // pourquoi (constat du 15/11/2026 sur 9921842, commande supprimée).
    // Et dire QUELLE ligne et laquelle prendre : « aucune ligne de produit »
    // seul ne se comprenait pas (26/11/2026, 9912584 L2 « Frais d'outils »).
    const lib=x=>x.numero+(x.ligne!=null?' L'+x.ligne:'');
    const hors=r.hors_produit||[], autres=r.autres_produits||[];
    if((r.articles||[]).length>1){
      h+='<div style="color:var(--danger)">· '+r.articles.length+' articles ('+escHtml(r.articles.join(', '))+') : un OF = un produit.</div>';
    }else if(hors.length){
      h+='<div style="color:var(--danger)">· '+hors.map(x=>'<strong>'+escHtml(lib(x))+'</strong> ('+escHtml(x.designation||x.code||'')+')').join(', ')+
        (hors.length>1?' ne sont pas des produits':' n\'est pas un produit')+' : un OF part d\'une ligne d\'étiquettes.</div>';
      h+=autres.length
        ?'<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:6px;color:var(--text2)">Prendre à la place : '+
          autres.map(x=>'<button type="button" class="btn-sm" onclick="ofePrendreLigne('+escAttr(JSON.stringify(String(x.numero)))+','+(x.ligne==null?'null':Number(x.ligne))+')" '+
            'style="padding:4px 10px;border:1px solid var(--accent);border-radius:999px;background:var(--card);color:var(--accent);font:inherit;font-size:12px;font-weight:700;cursor:pointer">'+
            escHtml(lib(x))+' · '+escHtml(x.article)+(x.qte?' · '+escHtml(Number(x.qte).toLocaleString('fr-FR')):'')+'</button>').join('')+'</div>'
        :'<div style="margin-top:4px;color:var(--text2)">Cette commande n\'a aucune ligne de produit : changez de commande, ou faites un OF sans commande.</div>';
    }else{
      h+='<div style="color:var(--danger)">· Commande introuvable dans le miroir RVGI : supprimée, ou saisie depuis le dernier relevé.</div>';
    }
  }
  if(r&&r.article){
    const n=(r.fiches||[]).length;
    // Une commande en bobines ou en cartons est convertie en étiquettes :
    // l'ADV voit comment, et ce qui n'a pas pu l'être (15/11/2026).
    (r.conversions||[]).forEach(function(x){
      h+='<div'+(/inconnu/.test(x)?' style="color:var(--danger)"':'')+'>· '+escHtml(x)+'</div>';
    });
    if(!m._fiche&&n>=1) h+='<div style="color:var(--danger)">· Choisissez la fiche.</div>';
    if(!n) h+='<div style="color:var(--danger)">· Aucune fiche pour '+escHtml(r.article)+'. '+
      (m._ficheSignalee
        ? '<span style="color:var(--success);font-weight:600">Signalé ✓</span>'
        : '<button type="button" data-signaler-fiche style="margin-left:4px;padding:3px 9px;border-radius:7px;border:1px solid var(--accent);background:var(--accent-bg);color:var(--accent);cursor:pointer;font-family:inherit;font-size:12px;font-weight:700">Signaler</button>')+
      '</div>';
  }
  if(m._arrondi){
    const a=m._arrondi, n=x=>Number(x).toLocaleString('fr-FR');
    h+='<div style="color:var(--text)">Arrondi à la levée : <strong>'+n(a.proposee)+'</strong> (commande '+n(a.commandee)+') · '+
      '<button type="button" onclick="ofeGarderQteCommandee()" style="background:none;border:none;padding:0;color:var(--accent);cursor:pointer;font-family:inherit;font-size:12px;font-weight:700;text-decoration:underline">Garder '+n(a.commandee)+'</button></div>';
  }
  // Seuls les manques bloquants restent : une valeur lue ailleurs n'en est pas un.
  (m._ficheManques||[]).filter(x=>!/lu dans le conditionnement/.test(x)).forEach(function(x){ h+='<div style="color:var(--danger)">· '+escHtml(x)+'</div>'; });
  return h;
}

/* Branchements de la section, après chaque rendu de la modale. */
function ofeBrancherFiche(overlay,m){
  const q=overlay.querySelector('#ofe-fiche-q');
  if(q){
    q.addEventListener('input',function(){
      clearTimeout(_ofeFicheTimer);
      const v=q.value;
      _ofeFicheTimer=setTimeout(function(){ ofeChercherFiche(v); },220);
    });
    q.addEventListener('keydown',function(e){
      const l=m._fichesTrouvees||[];
      if(e.key==='Escape'){
        e.stopPropagation();
        q.value=''; m._fichesTrouvees=[];
        const z=document.getElementById('ofe-fiche-res'); if(z) z.innerHTML='';
        return;
      }
      if(!l.length) return;
      if(e.key==='ArrowDown'||e.key==='ArrowUp'){
        e.preventDefault();
        const n=l.length;
        m._ficheIdx=((m._ficheIdx||0)+(e.key==='ArrowDown'?1:-1)+n)%n;
        ofePeindreFiches(q.value.trim());
      }else if(e.key==='Enter'){
        e.preventDefault();
        const f=l[m._ficheIdx>=0?m._ficheIdx:0];
        if(f) ofeChoisirFiche(f.id);
      }
    });
    // La commande vient d'abord : on n'amène le curseur sur la recherche de
    // fiche qu'une fois les commandes choisies (ou quand il y a plusieurs
    // fiches à départager).
    if(!m._fiche&&(m._commandes||[]).length) requestAnimationFrame(function(){ q.focus(); });
  }
  const qte=overlay.querySelector('#ofe-qte');
  if(qte){
    qte.addEventListener('input',function(){
      m._qteArrondir=false; m._arrondi=null;
      // La quantité reprend la main sur les bobines et les levées.
      if(m._manuels){ delete m._manuels['ofe-nb-levees']; delete m._manuels['ofe-bobines']; }
      _ofeCalcJeton++;
      clearTimeout(_ofeCalcTimer);
      _ofeCalcTimer=setTimeout(ofeRecalculer,250);
    });
  }
  overlay.addEventListener('click',function(e){
    // Le calendrier s'ouvre au clic sur toute la case.
    if(e.target.matches&&e.target.matches('.ofe-case[type=date],#ofe-delai-etape2')){
      try{ e.target.showPicker(); }catch(err){}
    }
    const b=e.target.closest&&e.target.closest('[data-ecart],[data-incoh],[data-reprendre-delai],[data-signaler-fiche],[data-annuler-modif],[data-absents-voir],[data-absents-reprendre],#ofe-ecarts-pied');
    if(!b) return;
    if(b.hasAttribute('data-absents-voir')){ m._absentsOuverts=!m._absentsOuverts; ofePeindreEcarts(m); return; }
    if(b.hasAttribute('data-absents-reprendre')){ ofeReprendreAbsents(m); return; }
    if(b.hasAttribute('data-annuler-modif')){ ofeAnnulerModif(m,b.getAttribute('data-annuler-modif')); return; }
    if(b.hasAttribute('data-signaler-fiche')){ ofeSignalerFicheManquante(m); return; }
    if(b.hasAttribute('data-reprendre-delai')){
      ofeMemoriser(m);
      const d=b.getAttribute('data-reprendre-delai'), champ=document.getElementById('ofe-delai');
      if(champ) champ.value=d;
      m._dom=m._dom||{}; m._dom['ofe-delai']=d; m.delai_client=d; m._delaiPropose=d; m._modifie=true;
      ofeRepeindreDates(overlay,m);
      ofePeindreEcarts(m);
      ofeApercuPlusTard(m);
      return;
    }
    if(b.id==='ofe-ecarts-pied'){ const z=document.getElementById('ofe-ecarts'); if(z) z.scrollIntoView({block:'center'}); return; }
    if(b.hasAttribute('data-ecart')) ofeRevenirFiche(m,b.getAttribute('data-ecart'));
    else ofeAligner(m,Number(b.getAttribute('data-incoh')));
  });
  // Journal : la valeur d'avant se prend à l'entrée dans la case, la
  // modification se note quand on la quitte.
  overlay.addEventListener('focusin',function(e){
    const t=e.target;
    if(!t||!t.id||t.id.indexOf('ofe-')!==0||!/^(INPUT|TEXTAREA)$/.test(t.tagName)) return;
    m._origines=m._origines||{};
    if(!(m._journal||{})[t.id]) m._origines[t.id]=t.value;
  });
  overlay.addEventListener('change',function(e){
    const t=e.target;
    // Calendrier, liste, collage : un changement sans frappe se mémorise aussi.
    if(t&&t.id&&t.id.indexOf('ofe-')===0&&t.id!=='ofe-fiche-q'&&m._sessionHisto!==t.id&&m._etatEntree){
      m._annuler=m._annuler||[]; m._annuler.push(m._etatEntree);
      if(m._annuler.length>OFE_HISTO_MAX) m._annuler.shift();
      m._refaire=[]; m._sessionHisto=t.id; ofeMajBoutonsHisto(m);
    }
    // Une case de calcul quittée vide reprend la valeur calculée.
    if(t&&t.id&&Object.values(OFE_CORRIGEABLES).indexOf(t.id)>=0&&String(t.value).trim()===''){
      setTimeout(ofeRecalculer,0);
    }
    if(!t||!t.id||!(m._origines||{}).hasOwnProperty(t.id)) return;
    ofeNoterModif(m,t.id,m._origines[t.id],t.value);
    ofePeindreEcarts(m);
  });
  ofePeindreEcarts(m);
  const ref=overlay.querySelector('#ofe-reference');
  if(ref&&!m.id) ref.addEventListener('change',function(){ ofeControler(m); });
  ofeBrancherDates(overlay,m);
  const delai2=overlay.querySelector('#ofe-delai-etape2');
  if(delai2) ['input','change'].forEach(function(evt){
    delai2.addEventListener(evt,function(){
      const c=document.getElementById('ofe-delai');
      if(!c||c.value===delai2.value) return;
      c.value=delai2.value;
      c.dispatchEvent(new Event(evt,{bubbles:true}));
    });
  });
  const champDelai=overlay.querySelector('#ofe-delai');
  if(champDelai) ['input','change'].forEach(function(evt){
    champDelai.addEventListener(evt,function(){
      m._dom=m._dom||{}; m._dom['ofe-delai']=champDelai.value;
      m.delai_client=champDelai.value||null;
      ofeRepeindreDates(overlay,m);
      ofePeindreEcarts(m);
    });
  });
  overlay.querySelectorAll('[data-cadenas]').forEach(function(b){
    // Le focus reste dans la case : sinon la quitter la refermerait avant le clic.
    b.onmousedown=function(e){ e.preventDefault(); };
    b.onclick=function(){ ofeBasculerCadenas(m,b.getAttribute('data-cadenas')); };
  });
  overlay.addEventListener('focusout',function(e){
    const id=e.target&&e.target.id;
    if(!id||OFE_VERROUILLES.indexOf(id)<0||!(m._deverrouilles||{})[id]||(m._manuels||{})[id]) return;
    delete m._deverrouilles[id];
    ofePeindreCases(m);
  });
  // Une case corrigée à la main le reste, et ce qui en dépend suit. La vider
  // la rend au calcul.
  const ids=Object.values(OFE_CORRIGEABLES);
  overlay.addEventListener('input',function(e){
    const id=e.target&&e.target.id;
    if(!id||ids.indexOf(id)<0) return;
    m._manuels=m._manuels||{};
    // Case vidée pour être retapée : on attend la suite de la frappe. Le
    // calcul ne la remplit qu'une fois quittée vide.
    if(String(e.target.value).trim()===''){
      delete m._manuels[id];
      ofePeindreCases(m);
      clearTimeout(_ofeCalcTimer);
      return;
    }
    m._manuels[id]=true;
    ofePeindreCases(m);
    if(id==='ofe-nb-levees'||id==='ofe-bobines'){
      delete m._manuels[id==='ofe-nb-levees'?'ofe-bobines':'ofe-nb-levees'];
      m._arrondi=null; m._qteArrondir=false; m._qtePropose='';
    }else if((id==='ofe-nb-fronts'||id==='ofe-cond')&&ofeQteSuitCommande(m)){
      // Une levée d'une autre taille : l'arrondi de la commande est à refaire.
      m._qteArrondir=true;
    }
    _ofeCalcJeton++;
    clearTimeout(_ofeCalcTimer);
    _ofeCalcTimer=setTimeout(ofeRecalculer,300);
  });
}

function closeOfEditModal(){
  const existing=document.getElementById('of-edit-overlay');
  if(existing) existing.remove();
  set({ofEditModal:null});
  render();
}
window.closeOfEditModal = closeOfEditModal;

/* Les valeurs de la fenêtre OF, telles qu'elles seront enregistrées. Sert
   aussi l'aperçu en direct : ce que l'ADV relit est exactement ce qui part. */
function ofeLirePayload(m){
  // Une case absente de l'écran n'est pas envoyée : vide, elle effacerait la
  // valeur enregistrée.
  const tv=id=>{const el=document.getElementById(id);return el?el.value.trim()||null:undefined;};
  const nv=id=>{const el=document.getElementById(id);return el?(el.value!==''?parseFloat(el.value)||null:null):undefined;};
  const iv=id=>{const el=document.getElementById(id);return el?(el.value!==''?parseInt(el.value)||null:null):undefined;};
  return {
    of_numero:            tv('ofe-numero'),
    reference:            tv('ofe-reference'),
    date_creation:        tv('ofe-date'),
    delai_client:         tv('ofe-delai'),
    machine:              tv('ofe-machine'),
    laize:                nv('ofe-laize'),
    format:               tv('ofe-format'),
    matiere:              tv('ofe-matiere'),
    ref_matiere:          tv('ofe-ref-matiere'),
    glassine:             tv('ofe-glassine'),
    ref_adhesif:          tv('ofe-ref-adhesif'),
    qte_adhesif_g:        nv('ofe-qte-adhesif-g'),
    qte_adhesif_kg:       nv('ofe-qte-adhesif-kg'),
    adhesif_label:        tv('ofe-adhesif-label'),
    qte_au_mille:         nv('ofe-qte-mille'),
    nb_levees:            iv('ofe-nb-levees'),
    nb_fronts:            iv('ofe-nb-fronts'),
    champs_corriges:      ofeCorriges(m),
    qte_etiquettes:       iv('ofe-qte'),
    qte_bobines:          nv('ofe-bobines'),
    metrage:              iv('ofe-metrage'),
    tolerance:            tv('ofe-tolerance'),
    bobinettes_completes: tv('ofe-bobinettes'),
    conditionnement:      tv('ofe-cond'),
    cartons_type:         tv('ofe-cartons-type'),
    nb_cartons:           iv('ofe-cartons'),
    mandrins_dia:         tv('ofe-mandrins-dia'),
    mandrin_longueur:     nv('ofe-mandrin-longueur'),
    nb_mandrins:          iv('ofe-mandrins'),
    nb_tubes:             iv('ofe-tubes'),
    outil_1_forme:        tv('ofe-outil1-forme'),
    outil_1_numero:       tv('ofe-outil1-numero'),
    outil_1_angle:        tv('ofe-outil1-angle'),
    outil_1_mag:          tv('ofe-outil1-mag'),
    outil_1_cp:           tv('ofe-outil1-cp'),
    outil_1_hauteur:      nv('ofe-outil1-hauteur'),
    outil_1_fournisseur:  tv('ofe-outil1-fournisseur'),
    outil_2_forme:        tv('ofe-outil2-forme'),
    outil_2_numero:       tv('ofe-outil2-numero'),
    outil_2_angle:        tv('ofe-outil2-angle'),
    outil_2_cp:           tv('ofe-outil2-cp'),
    outil_alt_forme:      tv('ofe-outa-forme'),
    outil_alt_numero:     tv('ofe-outa-numero'),
    outil_alt_angle:      tv('ofe-outa-angle'),
    outil_alt_fournisseur:tv('ofe-outa-fournisseur'),
    // Le reste du papier atelier. Absent tant que l'OF ne pouvait qu'être
    // importé : le parseur PDF ne sait pas lire ces cases, mais un OF saisi
    // ici doit pouvoir les porter, sinon il sort plus pauvre que le papier
    // qu'il remplace.
    ref_matiere_fournisseur: tv('ofe-ref-matiere-f'),
    outil_2_mag:          tv('ofe-outil2-mag'),
    outil_2_hauteur:      nv('ofe-outil2-hauteur'),
    outil_2_fournisseur:  tv('ofe-outil2-fournisseur'),
    cales_sachets:        tv('ofe-cales'),
    palette_type:         tv('ofe-palette-type'),
    nb_palettes:          iv('ofe-nb-palettes'),
    // Les ids de référence ne sont pas dans le DOM : ils vivent dans la
    // modale, posés par le sélecteur. Le serveur en déduit le texte imprimé.
    matiere_ref_id:       m.matiere_ref_id||null,
    glassine_ref_id:      m.glassine_ref_id||null,
    adhesif_ref_id:       m.adhesif_ref_id||null,
    carton_ref_id:        m.carton_ref_id||null,
    mandrin_ref_id:       m.mandrin_ref_id||null,
    palette_ref_id:       m.palette_ref_id||null,
    // Le serveur en tire les libellés matière imprimés, comme Access.
    fiche_id:             m._fiche?m._fiche.id:null,
    // Les cadres libres n'existent que sur la feuille : absents, rien n'est envoyé.
    cases_libres:         document.querySelector('.ofe-feuille')?(function(){
      const o={};
      document.querySelectorAll('.ofe-feuille [data-libre]').forEach(function(el){ if(el.value.trim()) o[el.getAttribute('data-libre')]=el.value.trim(); });
      return o;
    })():undefined,
    plieuse_pignon:       tv('ofe-plieuse'),
    nb_pouces:            tv('ofe-pouces'),
    particularites:       tv('ofe-particularites'),
    observations:         tv('ofe-observations'),
  };
}

/* Étape « 4 · Planning » de la fenêtre OF (22/11/2026, demande d'Eugène).
   Le serveur cherche le dossier qui correspond à l'OF (déjà relié, même
   numéro, mêmes lignes de commande) et dit ce que l'OF y changerait. L'écran
   propose : relier et reporter les valeurs cochées, créer un dossier « à
   placer », ou ne rien faire. Le geste part APRÈS l'enregistrement de l'OF :
   une erreur de planning ne bloque jamais l'OF. */
let _ofePlanTimer=null, _ofePlanJeton=0;
function ofePlanCle(m){
  const p=ofeLirePayload(m);
  return JSON.stringify([m.id||null,p.of_numero,p.reference,p.delai_client,p.laize,p.format,p.machine,
    (m._fiche&&m._fiche.id)||null,(m._commandes||[]).map(l=>l.numero+'/'+(l.ligne||''))]);
}
function ofePlanChargerPlusTard(m,delai){
  clearTimeout(_ofePlanTimer);
  _ofePlanTimer=setTimeout(function(){ ofePlanCharger(m); }, delai==null?500:delai);
}
async function ofePlanCharger(m){
  if(!m||S.ofEditModal!==m||!document.getElementById('ofp-planning')) return;
  if(!m.id&&!m._fiche){ m._plan=null; ofePlanPeindre(m); return; }
  const cle=ofePlanCle(m);
  if(cle===m._planCle&&m._plan) return;
  m._planCle=cle;
  const jeton=++_ofePlanJeton;
  const p=ofeLirePayload(m);
  let r=null;
  try{
    r=await api('/api/of/planning/candidats',{method:'POST',body:JSON.stringify({
      of_id:m.id||null, of_numero:p.of_numero, reference:p.reference, delai_client:p.delai_client,
      laize:p.laize, format:p.format, machine:p.machine,
      machine_fiche:(m._fiche&&m._fiche.machine)||null, commandes:m._commandes||[],
      dossier_depart:m._dossierDepart||null})});
  }catch(e){ if(jeton===_ofePlanJeton){ m._plan={erreur:e.message||'Recherche impossible.'}; ofePlanPeindre(m); } return; }
  if(jeton!==_ofePlanJeton||S.ofEditModal!==m) return;
  const ancien=m._planChoix||null;
  m._plan=r;
  const ds=r.dossiers||[];
  // Le choix fait par l'ADV reste tant que son dossier est encore proposé.
  if(ancien&&ancien.manuel&&(ancien.action!=='relier'||ds.some(d=>d.id===ancien.entry_id))){
    if(ancien.action==='relier'){
      const d=ds.find(x=>x.id===ancien.entry_id);
      const possibles=(d.ecarts||[]).filter(e=>e.modifiable).map(e=>e.champ);
      ancien.champs=(ancien.champs||[]).filter(c=>possibles.indexOf(c)>=0);
    }
    m._planChoix=ancien;
  }else if(ds.length){
    ofePlanDefauts(m);
    ofePlanReprendre(m);
  }else{
    m._planChoix={action:'creer',machine_id:r.machine_proposee||((r.machines||[])[0]||{}).id||null,place:'a_placer'};
  }
  ofePlanPeindre(m);
}
/* Le dossier choisi complète l'OF (retour du 26/11/2026) : un OF sans délai
   prend la date de livraison du dossier. Une étape d'historique : la flèche
   Annuler la défait. Une valeur déjà saisie n'est jamais remplacée. */
function ofePlanReprendre(m){
  const c=m._planChoix;
  if(!c||c.action!=='relier') return;
  const d=((m._plan||{}).dossiers||[]).find(x=>x.id===c.entry_id);
  const el=document.getElementById('ofe-delai');
  if(!d||!d.delai_iso||!el||String(el.value||'').trim()) return;
  // Une seule fois par dossier : annulée par la flèche, elle ne revient pas.
  m._planReprisesFaites=m._planReprisesFaites||{};
  if(m._planReprisesFaites[d.id]) return;
  m._planReprisesFaites[d.id]=true;
  ofeMemoriser(m);
  el.value=d.delai_iso;
  el.dispatchEvent(new Event('input',{bubbles:true}));
  el.dispatchEvent(new Event('change',{bubbles:true}));
  m._planReprise={entry_id:d.id,delai:d.delai_iso};
  ofeMarquerDatesVides();
}
/* Une case de date vide ne montre pas la date du jour en gris (Safari) :
   elle reste vide, et l'étape 2 dit « à choisir ». */
function ofeMarquerDatesVides(){
  document.querySelectorAll('#of-edit-overlay input[type=date]').forEach(function(el){
    if(String(el.value||'').trim()) el.removeAttribute('data-vide'); else el.setAttribute('data-vide','');
  });
}
/* « Depuis le planning » : les dossiers à produire sans OF, peints dans le
   sélecteur de commandes (bascule en tête, 26/11/2026 — c'était une seconde
   fenêtre par-dessus la première). `charge` : la promesse de la liste,
   partagée avec le compteur de la bascule. */
function ofeDossiersMonter(el,ctx,charge){
  el.innerHTML='<div style="padding:12px 16px 0"><input type="search" data-q autocomplete="off" placeholder="Chercher (dossier, produit, client, machine)" style="width:100%;height:38px;box-sizing:border-box;background:var(--card);border:1px solid var(--border);border-radius:9px;padding:0 12px;color:var(--text);font-size:13px;font-family:inherit;outline:none"></div>'+
    '<div data-liste role="listbox" style="padding:10px 16px 14px"><div style="padding:30px;text-align:center;color:var(--muted);font-size:13px">Chargement des dossiers…</div></div>';
  const liste=el.querySelector('[data-liste]'), q=el.querySelector('[data-q]');
  const etat=d=>d.statut==='en_cours'?'en cours':(d.a_placer?'à placer':'en attente');
  const pastille='margin-left:6px;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:600;';
  // Réservation (« ???? » tapé au planning) : le numéro est à venir.
  const titre=d=>d.reservation
    ?'Réservation · numéro à venir <span style="margin-left:4px;font-weight:500;color:var(--muted)">'+escHtml(d.reference||'')+'</span>'
    :escHtml(d.reference||'#'+d.id);
  const ligne=d=>{
    const ofs=d.of_existants||[];
    return '<div role="option" tabindex="0" data-dossier="'+d.id+'" class="ofe-dos-l" style="display:flex;justify-content:space-between;gap:12px;padding:10px 12px;margin-bottom:6px;border:1px solid '+(ofs.length?'var(--warn)':'var(--border)')+';border-radius:10px;background:var(--card);cursor:pointer">'+
    '<div style="min-width:0"><div style="font-size:13px;font-weight:700;color:var(--text)">'+titre(d)+
      (d.commande?' <span style="'+pastille+'background:var(--bg);border:1px solid var(--border);color:var(--text2)">commande '+escHtml(d.commande)+'</span>':'')+'</div>'+
    '<div style="font-size:12px;color:var(--muted);margin-top:2px">'+escHtml([d.ref_produit,d.client].filter(Boolean).join(' · ')||'—')+'</div>'+
    (ofs.length?'<div style="font-size:12px;color:var(--warn);margin-top:4px">Un OF porte déjà ce numéro sans être relié : '+
      ofs.map(o=>'<a href="/prod?page=of&of='+encodeURIComponent(o.id)+'" target="_blank" rel="noopener" style="color:var(--warn);font-weight:700">'+escHtml(o.numero||'#'+o.id)+' ↗</a>').join(', ')+
      ' — reliez-le plutôt que d\'en créer un second.</div>':'')+
    '</div>'+
    '<div style="font-size:12px;color:var(--text2);text-align:right;white-space:nowrap">'+escHtml([d.machine,etat(d)].filter(Boolean).join(' · '))+
      (d.livraison?'<div style="color:var(--muted)">livraison '+escHtml(d.livraison)+'</div>':'')+'</div></div>';
  };
  let items=[];
  const peindre=function(){
    const mots=q.value.toLowerCase().split(/\s+/).filter(Boolean);
    const vus=items.filter(d=>{ const t=[d.reference,d.ref_produit,d.client,d.machine,d.commande,d.reservation?'réservation reservation':''].join(' ').toLowerCase(); return mots.every(w=>t.indexOf(w)>=0); });
    liste.innerHTML=vus.length?vus.map(ligne).join(''):'<div style="padding:30px;text-align:center;color:var(--muted);font-size:13px">'+(items.length?'Aucun résultat pour « '+escHtml(q.value)+' »':'Aucun dossier à produire sans OF.')+'</div>';
  };
  const choisir=function(id){ ctx.fermer(); openOfDepuisDossier(Number(id)); };
  liste.addEventListener('click',function(e){
    if(e.target.closest&&e.target.closest('a')) return;
    const l=e.target.closest&&e.target.closest('[data-dossier]');
    if(l) choisir(l.getAttribute('data-dossier'));
  });
  liste.addEventListener('keydown',function(e){
    const l=e.target&&e.target.getAttribute&&e.target.getAttribute('data-dossier');
    if(l&&(e.key==='Enter'||e.key===' ')){ e.preventDefault(); choisir(l); }
  });
  q.addEventListener('input',peindre);
  q.addEventListener('keydown',function(e){ if(e.key==='Escape'&&q.value){ e.stopPropagation(); q.value=''; peindre(); } });
  requestAnimationFrame(()=>q.focus());
  charge.then(function(r){
    items=(r&&r.items)||[];
    ctx.sousTitre('Dossiers à produire sans OF relié · '+items.length);
    peindre();
  },function(e){
    liste.innerHTML='<div style="padding:30px;text-align:center;color:var(--warn);font-size:13px">'+escHtml(e.message||'Liste des dossiers indisponible.')+'</div>';
  });
}
/* Fiche contestée : elle ne correspond pas aux commandes cochées (cadre rouge
   de l'étape 2). Ses valeurs ne partent alors vers le dossier que cochées à
   la main (retour du 22/11/2026, dossier 9932911 : laize et format d'une
   autre fiche cochés d'office). */
function ofePlanContestee(m){ return !!(m&&m._controle&&m._controle.ok===false); }
/* Choix par défaut sur le premier dossier proposé. Nouvel OF dont la fiche
   concorde : ses valeurs vont au dossier. OF déjà relié ou fiche contestée :
   rien n'est reporté sans case cochée. */
function ofePlanDefauts(m){
  const d=((m._plan||{}).dossiers||[])[0];
  if(!d) return;
  m._planChoix={action:'relier',entry_id:d.id,
    champs:(d.deja_relie||ofePlanContestee(m))?[]:(d.ecarts||[]).filter(e=>e.modifiable).map(e=>e.champ)};
}
function ofePlanHtml(m){
  const r=m._plan;
  const muted='font-size:12px;color:var(--muted)';
  if(!m.id&&!m._fiche) return '<div style="'+muted+'">Choisissez la fiche : le dossier se propose ensuite.</div>';
  if(!r) return '<div style="'+muted+'">Recherche du dossier…</div>';
  if(r.erreur) return '<div style="font-size:12px;color:var(--warn)">'+escHtml(r.erreur)+'</div>';
  const c=m._planChoix||{};
  const ds=r.dossiers||[];
  const etatDossier=function(d){
    if(d.statut==='en_cours') return 'en cours';
    if(d.statut==='termine') return 'terminé';
    if(d.a_placer) return 'à placer';
    return d.rang?(d.rang===1?'1er dans la file':d.rang+'e dans la file'):'en attente';
  };
  const ligne='display:flex;align-items:flex-start;gap:8px;padding:7px 0;cursor:pointer;font-size:13px;color:var(--text)';
  const radio=function(val,coche,dis){ return '<input type="radio" name="ofe-plan-choix" value="'+escAttr(val)+'"'+(coche?' checked':'')+(dis?' disabled':'')+' style="margin-top:2px;accent-color:var(--accent)">'; };
  const lecture=!r.peut_planifier;
  let h='';
  // Numéro tapé déjà porté par un autre OF : la création sera refusée.
  const dbl=r.of_meme_numero, p0=ofeLirePayload(m);
  if(dbl&&!m.id&&!(m._numeroPropose&&(p0.of_numero||'')===m._numeroPropose)){
    h+='<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:8px;padding:9px 12px;border:1px solid var(--warn);border-radius:8px;font-size:13px;color:var(--warn)">'+
      '<span>Un OF porte déjà le numéro <strong>'+escHtml(dbl.numero)+'</strong>'+(dbl.le?' (créé le '+escHtml(dbl.le)+(dbl.par?' par '+escHtml(dbl.par):'')+')':'')+'. Créer sera refusé : changez le numéro ou ouvrez cet OF.</span>'+
      '<a href="/prod?page=of&of='+encodeURIComponent(dbl.id)+'" target="_blank" rel="noopener" style="color:var(--warn);font-weight:700;white-space:nowrap">Ouvrir l\'OF ↗</a></div>';
  }
  if(lecture) h+='<div style="'+muted+';margin-bottom:6px">Le planning est réservé à la direction et à l\'administration : cette étape est en lecture seule.</div>';
  ds.forEach(function(d){
    const coche=c.action==='relier'&&c.entry_id===d.id;
    h+='<label style="'+ligne+'">'+radio('relier:'+d.id,coche,lecture)+'<span><strong>'+(d.reservation
        ?(d.deja_relie?'Réservation reliée':'Relier à la réservation')+(d.client?' '+escHtml(d.client):'')+' <span style="font-weight:500;color:var(--muted)">('+escHtml(d.reference||'')+')</span>'
        :(d.deja_relie?'Dossier relié ':'Relier au dossier ')+escHtml(d.reference||''))+'</strong>'+
      ' <span style="color:var(--text2)">· '+escHtml(d.machine||'')+' · '+escHtml(etatDossier(d))+(d.date_livraison?' · livraison '+escHtml(d.date_livraison):'')+'</span>'+
      '<br><span style="'+muted+'">'+escHtml(d.raison)+(d.of_relie?' · actuellement relié à l\'OF '+escHtml(d.of_relie):'')+'</span></span></label>';
    if(coche&&d.apercu){
      const a=d.apercu, cellules=[
        ['Client',a.client],['Produit',a.produit],['Désignation',a.description],
        ['Prévu',a.debut?(a.debut+(a.fin?' → '+a.fin:'')):(d.a_placer?'à placer, pas encore daté':null)],
        ['Durée',a.duree],['Laize',a.laize],['Format',a.format],['Commandes',a.commandes],
        ['OF relié',d.of_relie||(d.deja_relie?'cet OF':'aucun')],['Créé',a.cree],['Commentaire',a.commentaire],
      ].filter(x=>x[1]);
      h+='<div style="margin:2px 0 8px 26px;padding:10px 12px;border:1px solid var(--border);border-radius:8px;background:var(--bg)">'+
        '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:6px 18px">'+
        cellules.map(x=>'<div style="font-size:12px;min-width:0"><div style="color:var(--muted)">'+escHtml(x[0])+'</div><div style="color:var(--text);overflow-wrap:anywhere">'+escHtml(String(x[1]))+'</div></div>').join('')+
        '</div>'+(m._planReprise&&m._planReprise.entry_id===d.id&&(document.getElementById('ofe-delai')||{}).value===m._planReprise.delai?'<div style="margin-top:8px;font-size:12px;color:var(--success);font-weight:600">Délai repris du dossier dans l\'OF : '+escHtml(d.date_livraison||'')+'</div>':'')+
        '<a href="/planning?machine='+encodeURIComponent(d.machine_id)+'&dossier='+encodeURIComponent(d.id)+'" target="_blank" rel="noopener" style="display:inline-block;margin-top:8px;font-size:12px;font-weight:700;color:var(--accent)">Ouvrir le dossier au planning ↗</a></div>';
    }
    if(coche&&(d.ecarts||[]).length){
      h+='<div style="margin:0 0 6px 26px;display:flex;flex-direction:column;gap:4px">';
      if(ofePlanContestee(m)&&!d.deja_relie) h+='<div style="font-size:12px;color:var(--warn);font-weight:600">La fiche ne correspond pas à la commande : rien n\'est reporté par défaut. Vérifiez chaque valeur avant de la cocher.</div>';
      h+='<div style="'+muted+'">'+(d.deja_relie?'Mettre aussi à jour le dossier :':'Reporter sur le dossier :')+'</div>';
      d.ecarts.forEach(function(e){
        const on=(c.champs||[]).indexOf(e.champ)>=0;
        h+='<label style="display:flex;align-items:center;gap:8px;font-size:13px;color:'+(e.modifiable?'var(--text)':'var(--muted)')+';cursor:'+(e.modifiable&&!lecture?'pointer':'default')+'">'+
          '<input type="checkbox" data-plan-champ="'+escAttr(e.champ)+'"'+(on?' checked':'')+(e.modifiable&&!lecture?'':' disabled')+' style="accent-color:var(--accent)">'+
          '<span style="min-width:120px">'+escHtml(e.libelle)+'</span><span style="color:var(--muted)">'+escHtml(e.avant)+'</span> → <strong>'+escHtml(e.apres)+'</strong>'+
          (e.motif?'<span style="'+muted+'">· '+escHtml(e.motif)+'</span>':'')+'</label>';
      });
      h+='</div>';
    }
  });
  const creer=c.action==='creer';
  h+='<label style="'+ligne+'">'+radio('creer',creer,lecture)+'<span><strong>'+(ds.length?'Ajouter un autre dossier':'Ajouter au planning')+'</strong></span></label>';
  if(creer){
    const sel='padding:6px 9px;border-radius:7px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-family:inherit;font-size:13px';
    h+='<div style="margin:0 0 6px 26px;display:flex;gap:10px;flex-wrap:wrap;align-items:center">'+
      '<select id="ofp-machine" style="'+sel+'"'+(lecture?' disabled':'')+'>'+(r.machines||[]).map(function(x){
        return '<option value="'+escAttr(x.id)+'"'+(String(x.id)===String(c.machine_id)?' selected':'')+'>'+escHtml(x.nom)+'</option>'; }).join('')+'</select>'+
      '<select id="ofp-place" style="'+sel+'"'+(lecture?' disabled':'')+'>'+
        '<option value="a_placer"'+(c.place!=='fin'?' selected':'')+'>À placer</option>'+
        '<option value="fin"'+(c.place==='fin'?' selected':'')+'>En fin de file</option></select>'+
      '<span style="'+muted+'">Durée de 8 h par défaut, à ajuster au planning.</span></div>';
  }
  h+='<label style="'+ligne+'">'+radio('aucune',c.action==='aucune',lecture)+'<span>Ne pas planifier maintenant</span></label>';
  return h;
}
function ofePlanPeindre(m){
  const z=document.getElementById('ofp-planning');
  if(z) z.innerHTML=ofePlanHtml(m);
}
function ofePlanBrancher(overlay,m){
  const z=overlay.querySelector('#ofp-planning');
  if(!z) return;
  z.addEventListener('change',function(e){
    const t=e.target, c=m._planChoix||{};
    if(t.name==='ofe-plan-choix'){
      const v=t.value;
      if(v.indexOf('relier:')===0){
        const id=Number(v.slice(7)), d=((m._plan||{}).dossiers||[]).find(x=>x.id===id)||{};
        m._planChoix={action:'relier',entry_id:id,manuel:true,
          champs:d.deja_relie?[]:(d.ecarts||[]).filter(x=>x.modifiable).map(x=>x.champ)};
        ofePlanReprendre(m);
      }else if(v==='creer'){
        m._planChoix={action:'creer',manuel:true,machine_id:(m._plan||{}).machine_proposee||(((m._plan||{}).machines||[])[0]||{}).id||null,place:'a_placer'};
      }else m._planChoix={action:'aucune',manuel:true};
      ofePlanPeindre(m);
    }else if(t.hasAttribute&&t.hasAttribute('data-plan-champ')){
      const ch=t.getAttribute('data-plan-champ');
      c.champs=(c.champs||[]).filter(x=>x!==ch);
      if(t.checked) c.champs.push(ch);
      c.manuel=true;
    }else if(t.id==='ofp-machine'){ c.machine_id=Number(t.value); c.manuel=true; }
    else if(t.id==='ofp-place'){ c.place=t.value; c.manuel=true; }
    e.stopPropagation();
  });
  // Numéro, délai, laize, format, machine : le dossier proposé et ses écarts en dépendent.
  overlay.addEventListener('change',function(e){
    const id=e.target&&e.target.id;
    if(['ofe-numero','ofe-delai','ofe-delai-etape2','ofe-laize','ofe-format','ofe-machine','ofe-reference'].indexOf(id)>=0) ofePlanChargerPlusTard(m);
  });
  ofePlanChargerPlusTard(m,m._plan?600:150);
}
/* Après l'enregistrement de l'OF : le geste choisi, jamais bloquant. */
async function ofePlanAppliquer(m,ofId){
  const c=m._planChoix;
  if(!c||!ofId||!(m._plan&&m._plan.peut_planifier)) return;
  let corps=null;
  if(c.action==='creer'){
    corps={action:'creer',machine_id:c.machine_id,place:c.place||'a_placer'};
  }else if(c.action==='relier'){
    const d=((m._plan||{}).dossiers||[]).find(x=>x.id===c.entry_id);
    if(d&&d.deja_relie&&!(c.champs||[]).length) return;
    corps={action:'relier',entry_id:c.entry_id,champs:c.champs||[]};
  }else return;
  try{
    return {r:await api('/api/of/'+ofId+'/planning',{method:'POST',body:JSON.stringify(corps)})};
  }catch(e){
    return {erreur:e.message||'erreur inconnue'};
  }
}
/* Récapitulatif après l'enregistrement (retour du 22/11/2026 : un toast de
   quelques secondes ne disait ni quel dossier, ni quelles valeurs). La
   fenêtre reste ouverte sur ce qui a été fait, avec de quoi aller voir. */
function ofeRecapHtml(m,info){
  const muted='font-size:12px;color:var(--muted)';
  const bouton=(lib,attrs,plein)=>'<button type="button" '+attrs+' style="padding:9px 16px;border-radius:8px;border:'+(plein?'none':'1px solid var(--border)')+';background:'+(plein?'var(--accent)':'var(--bg)')+';color:'+(plein?'white':'var(--text)')+';cursor:pointer;font-family:inherit;font-size:13px;font-weight:'+(plein?'700':'600')+'">'+lib+'</button>';
  const etat=function(d){
    if(!d) return '';
    if(d.statut==='en_cours') return 'en cours';
    if(d.statut==='termine') return 'terminé';
    if(d.a_placer) return 'à placer';
    return d.rang?(d.rang===1?'1er dans la file':d.rang+'e dans la file'):'en attente';
  };
  let plan='', dossier=null;
  const p=info.plan;
  if(p&&p.erreur){
    plan='<div style="font-size:13px;color:var(--warn)">Planning non mis à jour : '+escHtml(p.erreur)+'</div>'+
      '<div style="'+muted+';margin-top:4px">L\'OF est enregistré. Le bouton calendrier de la liste des OF permet de reprendre.</div>';
  }else if(p&&p.r){
    const r=p.r; dossier=r.dossier||null;
    const titre=r.action==='creer'?'Dossier ajouté au planning':'Relié au dossier';
    plan='<div style="font-size:14px;font-weight:700;color:var(--text)">'+titre+' '+escHtml((dossier&&dossier.reference)||'')+'</div>'+
      (dossier?'<div style="'+muted+';margin-top:3px">'+escHtml([dossier.machine,etat(dossier),dossier.debut?'prévu le '+dossier.debut:'',dossier.date_livraison?'livraison '+dossier.date_livraison:''].filter(Boolean).join(' · '))+'</div>':'');
    const ligne=(lib,val,note,ton)=>'<div style="display:grid;grid-template-columns:140px 1fr auto;gap:10px;align-items:baseline;padding:6px 0;border-top:1px solid var(--border);font-size:13px">'+
      '<span style="color:var(--text2)">'+escHtml(lib)+'</span><span style="color:var(--text)">'+val+'</span><span style="font-size:12px;color:'+ton+'">'+escHtml(note)+'</span></div>';
    const lignes=(r.ecrits||[]).map(e=>ligne(e.libelle,'<span style="color:var(--muted)">'+escHtml(e.avant)+'</span> → <strong>'+escHtml(e.apres)+'</strong>','mis à jour','var(--success)'))
      .concat((r.gardes||[]).map(g=>ligne(g.libelle,'<strong>'+escHtml(g.valeur)+'</strong> <span style="color:var(--muted)">(l\'OF dit '+escHtml(g.propose)+')</span>','gardé · '+g.motif,'var(--muted)')));
    if(r.action==='creer') lignes.push(ligne('Durée','8 h','à ajuster au planning','var(--muted)'));
    if(lignes.length) plan+='<div style="margin-top:10px">'+lignes.join('')+'</div>';
    else if(r.action==='relier') plan+='<div style="'+muted+';margin-top:8px">Aucune valeur du dossier modifiée.</div>';
  }else{
    const d=((m._plan||{}).dossiers||[]).find(x=>x.deja_relie);
    if(d){
      dossier={id:d.id,machine_id:d.machine_id,reference:d.reference};
      plan='<div style="font-size:14px;font-weight:700;color:var(--text)">Dossier '+escHtml(d.reference||'')+' inchangé</div>'+
        '<div style="'+muted+';margin-top:3px">'+escHtml([d.machine,etat(d)].filter(Boolean).join(' · '))+'</div>';
    }else{
      plan='<div style="font-size:14px;font-weight:700;color:var(--warn)">Pas encore au planning</div>'+
        '<div style="'+muted+';margin-top:3px">Aucun dossier n\'est relié à cet OF. Le bouton calendrier de la liste permet de le planifier.</div>';
    }
  }
  const lienPlanning=dossier&&dossier.id?'<a href="/planning?machine='+encodeURIComponent(dossier.machine_id)+'&dossier='+encodeURIComponent(dossier.id)+'" target="_blank" rel="noopener" style="padding:9px 16px;border-radius:8px;border:1px solid var(--accent);background:var(--accent-bg);color:var(--accent);font-size:13px;font-weight:700;text-decoration:none">Ouvrir au planning ↗</a>':'';
  return '<div style="max-width:660px;margin:6px auto 4px;padding:4px">'+
    '<div style="display:flex;align-items:center;gap:10px;margin-bottom:16px"><span style="display:inline-flex;width:28px;height:28px;border-radius:50%;align-items:center;justify-content:center;background:var(--success);color:white">'+
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg></span>'+
      '<span style="font-size:16px;font-weight:700;color:var(--text)">OF '+escHtml(info.numero||'')+' '+(info.creation?'créé':'mis à jour')+'</span></div>'+
    '<div style="font-size:11px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;color:var(--muted);margin-bottom:6px">Planning</div>'+
    '<div style="padding:14px 16px;border:1px solid var(--border);border-radius:10px;background:var(--bg)">'+plan+'</div>'+
    '<div style="display:flex;justify-content:flex-end;gap:10px;flex-wrap:wrap;margin-top:18px">'+lienPlanning+
      bouton('Voir l\'OF','onclick="window.open(\'/api/of/'+encodeURIComponent(info.ofId)+'/pdf-preview\',\'_blank\')"',false)+
      (info.ofId?bouton('Imprimer','id="ofe-recap-imprimer"',false):'')+
      bouton('Fermer','id="ofe-recap-fermer"',true)+'</div></div>';
}
/* Impression d'un OF : popup partagé (mysifa_print_modal.js), le même depuis
   la liste et depuis le récapitulatif de fin de création (01/12/2026). Le
   popup s'affiche au-dessus de la fenêtre de l'OF ; la fermer y ramène. */
function ofImprimer(id,numero,reference,machine){
  if(!id) return;
  if(typeof openPrintModal!=='function'){toast('Modal impression indisponible.','error');return;}
  openPrintModal({
    entityType:'of',
    entityId:id,
    title:'Imprimer OF '+(numero||('#'+id)),
    subtitle:(reference?('Ref '+reference+' — '):'')+(machine||''),
  });
}
window.ofImprimer = ofImprimer;
function ofeAfficherRecap(m,info){
  const overlay=document.getElementById('of-edit-overlay');
  const carte=overlay&&overlay.firstElementChild;
  if(!carte){ closeOfEditModal(); render(); return; }
  m._recap=true;
  // La carte garde la largeur de l'éditeur (1 400 px) : le récapitulatif
  // flottait au milieu d'une bande vide. Elle se resserre sur son contenu.
  carte.style.maxWidth='720px';
  carte.innerHTML=ofeRecapHtml(m,info);
  carte.scrollTop=0;
  const f=document.getElementById('ofe-recap-fermer');
  if(f){ f.onclick=function(){ closeOfEditModal(); render(); }; requestAnimationFrame(()=>f.focus()); }
  const imp=document.getElementById('ofe-recap-imprimer');
  if(imp) imp.onclick=function(){
    const val=id=>{ const v=(m._dom&&m._dom[id]!==undefined)?m._dom[id]:''; return String(v||'').trim(); };
    ofImprimer(info.ofId,info.numero,val('ofe-reference')||m.reference||((m._fiche&&m._fiche.reference)||''),val('ofe-machine')||m.machine||'');
  };
}
async function saveOfEdit(){
  const m=S.ofEditModal;
  if(!m) return;
  const payload=ofeLirePayload(m);
  try{
    if(m.id){
      await api('/api/of/'+m.id,{method:'PATCH',body:JSON.stringify(payload)});
      const plan=await ofePlanAppliquer(m,m.id);
      if(!plan){ toast('OF mis à jour.'); closeOfEditModal(); await loadOfImports(); render(); return; }
      await loadOfImports();
      ofeAfficherRecap(m,{creation:false,ofId:m.id,numero:payload.of_numero||m.of_numero,plan:plan});
      return;
    }else{
      if(!m._fiche){ toast('Choisissez la fiche technique de l\'OF.','error'); return; }
      await ofeControler(m);
      const motifEl=document.getElementById('ofe-motif-ecart');
      const motif=motifEl?motifEl.value.trim():'';
      if(m._controle&&!m._controle.ok&&motif.length<10){
        toast('La fiche ne correspond pas aux commandes — indiquez le motif de l\'écart (10 caractères au moins).','error');
        if(motifEl) motifEl.focus();
        return;
      }
      payload.commandes=m._commandes||[];
      payload.fiche_id=m._fiche.id;
      // Numéro proposé (pas tapé) : on le laisse au serveur, qui applique la
      // même règle et pose le suffixe « (2) » au moment exact de la création.
      // Envoyé tel quel, il passerait pour un numéro tapé et un doublon
      // serait refusé (règle num_of_auto d'Eugène, 16/11/2026).
      if(payload.commandes.length&&m._numeroPropose&&(payload.of_numero||'')===m._numeroPropose) payload.of_numero=null;
      if(motif) payload.forcer_motif=motif;
      const res=await api('/api/of',{method:'POST',body:JSON.stringify(payload)});
      const plan=await ofePlanAppliquer(m,res&&res.id);
      await loadOfImports();
      ofeAfficherRecap(m,{creation:true,ofId:res&&res.id,numero:res&&res.of_numero,plan:plan});
      return;
    }
    closeOfEditModal();
    await loadOfImports();
    render();
  }catch(e){
    toast(e.message||'Erreur enregistrement.','error');
  }
}
window.saveOfEdit = saveOfEdit;
/* La molette dans une fenêtre ne doit jamais faire défiler la page derrière.
   Le fond défilait dès que la fenêtre n'avait rien à faire défiler (contenu
   plus court que l'écran) ou qu'elle était arrivée en butée : le navigateur
   passe alors le geste au parent. On laisse défiler l'élément sous la souris
   s'il le peut dans ce sens (fenêtre, zone de texte, liste) et on bloque le
   reste. L'aperçu PDF est un iframe : il garde ses propres événements. */
function retenirDefilement(overlay){
  overlay.style.overscrollBehavior='contain';
  const bloque=function(e,dy){
    let el=e.target;
    while(el&&el!==overlay){
      const st=getComputedStyle(el);
      const defilable=/(auto|scroll)/.test(st.overflowY)&&el.scrollHeight>el.clientHeight+1;
      if(defilable){
        const enHaut=el.scrollTop<=0, enBas=el.scrollTop+el.clientHeight>=el.scrollHeight-1;
        if((dy<0&&!enHaut)||(dy>0&&!enBas)) return;
      }
      el=el.parentElement;
    }
    e.preventDefault();
  };
  overlay.addEventListener('wheel',function(e){ bloque(e,e.deltaY); },{passive:false});
  let y0=null;
  overlay.addEventListener('touchstart',function(e){ y0=e.touches[0].clientY; },{passive:true});
  overlay.addEventListener('touchmove',function(e){
    if(y0==null) return;
    bloque(e,y0-e.touches[0].clientY);
  },{passive:false});
}

/* Une date pour un champ <input type="date"> : il n'accepte que l'ISO. Les
   OF venus d'Access portent « 18/11/2026 » : affichée telle quelle, la case
   restait vide, et « Enregistrer » effaçait alors le délai (champ vidé =
   décision humaine pour documents_verite). */
function ofeIso(v){
  const t=String(v==null?'':v).trim();
  const fr=t.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})/);
  if(fr) return fr[3]+'-'+fr[2].padStart(2,'0')+'-'+fr[1].padStart(2,'0');
  return t.slice(0,10);
}

function ofeDateFr(d){
  const t=String(d||'');
  return /^\d{4}-\d{2}-\d{2}/.test(t)?t.slice(0,10).split('-').reverse().join('/'):t;
}

/* Les derniers OF terminés scannés du produit, à l'étape 2 : l'ADV relit
   les annotations de la dernière production (réglages, problèmes, gâche)
   avant de lancer la suivante (17/11/2026). */
function ofeScansProduitHtml(m){
  const l=m._scansProduit||[];
  if(!m._fiche||!l.length) return '';
  return '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:12px;color:var(--muted)">'+
    'Scans :'+
    l.map(x=>'<a href="/api/produits/documents/'+encodeURIComponent(x.id)+'/pdf" target="_blank" rel="noopener" '+
      'title="Papier atelier annoté de l\'OF '+escAttr(x.of_numero||'')+'" '+
      'style="padding:5px 10px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);text-decoration:none">'+
      '<strong>'+escHtml(x.of_numero||'OF')+'</strong> · '+escHtml(ofeDateFr(x.date))+' <span style="color:var(--accent)">↗</span></a>').join('')+
    '</div>';
}

// Charge les scans du produit de la fiche choisie, puis repeint leur zone.
async function ofeChargerScansProduit(m){
  const cle=m&&m._fiche&&m._fiche.reference?String(m._fiche.reference).split(' - ')[0].trim():'';
  if(!cle){ m._scansProduit=[]; return; }
  if(m._scansProduitCle===cle) return;
  m._scansProduitCle=cle;
  try{
    const r=await api('/api/of/scans-produit?ref='+encodeURIComponent(cle)+'&limit=3'+(m.id?'&sauf='+encodeURIComponent(m.id):''));
    if(S.ofEditModal!==m) return;
    m._scansProduit=(r&&r.scans)||[];
  }catch(e){ m._scansProduit=[]; }
  const z=document.getElementById('ofe-scans-produit');
  if(z) z.innerHTML=ofeScansProduitHtml(m);
}

function renderOfEditModal(){
  const existing=document.getElementById('of-edit-overlay');
  // Corriger une case en bas de l'OF ne doit pas ramener en haut de la fenêtre.
  const defilement=existing&&existing.firstElementChild?existing.firstElementChild.scrollTop:0;
  if(existing) existing.remove();
  const m=S.ofEditModal;
  if(!m) return;
  const surOF=ofeSurFeuille();
  const _v=(id,val)=>(m._dom&&m._dom[id]!==undefined)?m._dom[id]:val;
  const _f=(id,lbl,val,type='text')=>`<div>
    <label style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);display:block;margin-bottom:4px">${lbl}</label>
    <input id="${id}" type="${type}" value="${String(_v(id,val)==null?'':_v(id,val)).replace(/"/g,'&quot;')}"
      style="width:100%;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:8px 11px;color:var(--text);font-size:13px;font-family:inherit;outline:none;box-sizing:border-box">
  </div>`;
  const _ta=(id,lbl,val,rows=3)=>`<div style="grid-column:1/-1">
    <label style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);display:block;margin-bottom:4px">${lbl}</label>
    <textarea id="${id}" rows="${rows}"
      style="width:100%;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:8px 11px;color:var(--text);font-size:13px;font-family:inherit;outline:none;box-sizing:border-box;resize:vertical">${escHtml(_v(id,val)==null?'':String(_v(id,val)))}</textarea>
  </div>`;
  const creation=!m.id;
  const _ref=(colId,domId,colTxt,famille,lbl)=>
    champRefMatiere('ofe-',m,colId,domId,colTxt,famille,lbl);
  const _sec=(title,fields,open=true)=>`
    <div class="ofe-sec" style="border:1px solid var(--border);border-radius:10px;margin-bottom:8px;overflow:hidden">
      <div class="ofe-sec-hd" style="display:flex;justify-content:space-between;align-items:center;padding:11px 16px;cursor:pointer;background:var(--accent-bg);border-bottom:1px solid var(--border);user-select:none">
        <span style="font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.8px;color:var(--accent)">${title}</span>
        <svg class="sec-chev" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.5" style="color:var(--accent);transition:transform .18s;flex-shrink:0;${open?'transform:rotate(180deg)':''}"><polyline points="6 9 12 15 18 9"/></svg>
      </div>
      <div class="ofe-sec-body" style="display:${open?'grid':'none'};grid-template-columns:1fr 1fr 1fr;gap:10px 14px;padding:14px;background:var(--card)">
        ${fields}
      </div>
    </div>`;
  // Création : la fiche technique d'abord, puis les deux seules valeurs à
  // saisir. Le reste du formulaire en découle (ofeChoisirFiche).
  const _secFiche=()=>{
    const f=m._fiche;
    const bouton='padding:8px 13px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-family:inherit;font-size:13px;font-weight:600;white-space:nowrap';
    // Les autres fiches du même produit restent à portée d'un clic.
    const autres=f?((m._cmdInfo&&m._cmdInfo.fiches)||[]).filter(x=>x.id!==f.id):[];
    const choix=f?`<div style="grid-column:1/-1;display:flex;align-items:center;gap:12px;flex-wrap:wrap">
        <div style="flex:1;font-size:13px;color:var(--text)"><strong>${escHtml(f.reference||'')}</strong>
          <span style="color:var(--muted);margin-left:8px">${escHtml([f.machine,f.format].filter(Boolean).join(' · '))}</span></div>
        <button type="button" onclick="ofeVoirFiche()" style="${bouton}">Voir la fiche</button>
        <button type="button" onclick="ofeChangerFiche()" style="${bouton}">Changer de fiche</button>
      </div>
      ${autres.length?`<div style="grid-column:1/-1;display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:12px;color:var(--muted)">
        Autre${autres.length>1?'s':''} :
        ${autres.map(x=>`<button type="button" data-autre-fiche="${escAttr(String(x.id))}" style="padding:5px 10px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);cursor:pointer;font-family:inherit;font-size:12px"><strong>${escHtml(x.reference||'')}</strong>${x.machine?' · '+escHtml(x.machine):''}</button>`).join('')}
      </div>`:''}`
      :`<div style="grid-column:1/-1;display:flex;align-items:center;gap:12px;flex-wrap:wrap">
        <span style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted)">Fiche technique</span>
        <button type="button" onclick="ofeOuvrirChoixFiche()" style="padding:8px 14px;border-radius:8px;border:1px solid var(--accent);background:var(--accent);color:var(--accent-fg,#fff);cursor:pointer;font-family:inherit;font-size:13px;font-weight:700">Choisir la fiche technique</button>
        <span style="font-size:12px;color:var(--muted)">${((m._cmdInfo&&m._cmdInfo.fiches)||[]).length
          ? escHtml(String(m._cmdInfo.fiches.length))+(m._cmdInfo.fiches.length>1?' fiches':' fiche')
          : ''}</span>
      </div>`;
    return choix
      // Produit vendu au mètre (« Bobine de 45 ml ») : on compte des rouleaux,
      // comme dans Access (17/11/2026).
      +(surOF?'':_f('ofe-qte',m._auMetre?'Nb rouleaux':'Nb étiquettes',m.qte_etiquettes,'number'))
      +(surOF?ofeDelaiHtml(m):_f('ofe-delai','Délai client',ofeIso(m.delai_client),'date')+ofeDatesHtml(m))
      +`<div id="ofe-fiche-info" style="grid-column:1/-1;font-size:12px;color:var(--muted);line-height:1.6">${ofeInfoFiche(m)}</div>`
      +`<div id="ofe-ecart" style="grid-column:1/-1">${ofeEcartHtml(m)}</div>`
      +`<div id="ofe-scans-produit" style="grid-column:1/-1">${ofeScansProduitHtml(m)}</div>`;
  };
  const overlay=document.createElement('div');
  overlay.id='of-edit-overlay';
  // La barre d'outils flottante (dock, en bas à droite, au-dessus de tout)
  // recouvrait « Créer » / « Enregistrer ». On laisse sa hauteur libre sous
  // la fenêtre, et le pied de fenêtre reste collé en bas pendant le
  // défilement : le bouton est toujours visible, sans replier le dock.
  // Sous 900 px il n'y a pas de dock (mysifa_outils_mobile.js).
  const _sousDock=window.innerWidth>900?'96px':'16px';
  // Le bandeau d'environnement (v1 pour tous, prod pour un superadmin) est
  // fixé en haut au-dessus de tout : la fenêtre commence sous lui, sinon son
  // titre et le haut de l'étape 1 passaient dessous (17/11/2026).
  const _bandeau=document.querySelector('.staging-bandeau:not([hidden])');
  const _hautBandeau=_bandeau&&_bandeau.offsetHeight?_bandeau.offsetHeight:0;
  const _sousBandeau=(16+_hautBandeau)+'px';
  overlay.style.cssText='position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:1000;display:flex;align-items:center;justify-content:center;padding:'+_sousBandeau+' 16px '+_sousDock+';box-sizing:border-box';
  // Un clic à côté ne jette plus une saisie en cours : il demande d'abord.
  overlay.onclick=async e=>{
    if(e.target!==overlay) return;
    const enCours=m._modifie||(!m.id&&((m._commandes||[]).length||m._fiche));
    if(enCours&&!(await prodConfirmer({
      title:'Fermer sans enregistrer',
      message:m.id?'Les modifications de cet OF seront perdues.':'Cet OF n\'est pas encore créé : la saisie sera perdue.',
      confirmLabel:'Fermer sans enregistrer', cancelLabel:'Continuer la saisie', danger:true,
    }))) return;
    closeOfEditModal();
  };
  overlay.innerHTML=`
    <div style="background:var(--card);border:1px solid var(--border);border-radius:14px;padding:22px 24px 18px;max-width:1400px;width:100%;max-height:calc(100vh - ${_sousBandeau} - ${_sousDock});overflow-y:auto;box-sizing:border-box">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px">
        <div style="font-size:15px;font-weight:700;color:var(--text);display:flex;align-items:center;gap:8px">${creation?"Nouvel OF":"Modifier l'OF"}${window.MySifaGuides?MySifaGuides.bookBtn('myprod-of'):''}</div>
        <button onclick="closeOfEditModal()" style="background:none;border:none;color:var(--muted);cursor:pointer;padding:4px;font-size:20px;line-height:1;font-family:inherit">×</button>
      </div>
      ${_sec("1 · Commandes",`
        <div style="grid-column:1/-1;display:flex;align-items:center;gap:12px;flex-wrap:wrap">
          <button type="button" onclick="ofeChoisirCommandes()"
            style="padding:8px 13px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-family:inherit;font-size:13px;font-weight:600">
            ${(m._commandes&&m._commandes.length)||!creation?'Modifier les commandes':'Choisir des commandes'}
          </button>
        </div>
        <div id="ofe-cmd-resume" style="grid-column:1/-1"></div>
        ${surOF?'':_f('ofe-numero','OF n°',m.of_numero)}
        ${m.id&&(m._scans||[]).length?`<div style="grid-column:1/-1;display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:12px;color:var(--text2)">
          OF terminé scanné :
          ${m._scans.map(x=>`<a href="/api/produits/documents/${encodeURIComponent(x.id)}/pdf" target="_blank" rel="noopener" style="padding:5px 10px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);text-decoration:none;font-weight:600">${escHtml(ofeDateFr(x.date)||'scan')} <span style="color:var(--accent)">Voir le scan ↗</span></a>`).join('')}
        </div>`:''}
        ${m.id&&m._numeroSuggere?`<div style="grid-column:1/-1;display:flex;align-items:center;gap:10px;flex-wrap:wrap;font-size:12px;color:var(--text2)">
          Numéro proposé pour ces commandes : <strong>${escHtml(m._numeroSuggere)}</strong>
          <button type="button" id="ofe-num-sugg" style="padding:5px 10px;border-radius:8px;border:1px solid var(--accent);background:var(--accent-bg);color:var(--accent);cursor:pointer;font-family:inherit;font-size:12px;font-weight:700">Utiliser ce numéro</button>
        </div>`:''}
        ${m._rvgiOf?`
        <div style="grid-column:1/-1;font-size:12px;color:var(--muted);line-height:1.6">
          ${(function(r){
            const s=r.sources||{};
            const bouts=[];
            if(s.gpr_ff) bouts.push('fiche de fabrication RVGI');
            if((s.out_dec||[]).length) bouts.push('outil'+(s.out_dec.length>1?'s':'')+' '+s.out_dec.join(', '));
            if(s.mat_mat) bouts.push('matière '+escHtml(String(s.mat_mat)));
            return 'Article <strong>'+escHtml(r.article.reference)+'</strong>'+
                   (r.article.libelle?(' — '+escHtml(r.article.libelle)):'')+
                   (bouts.length?('<br>Repris de MyERP : '+bouts.join(' · ')+'. À relire avant d\'enregistrer.'):'');
          })(m._rvgiOf)}
          ${(m._rvgiOf.manques||[]).map(x=>'<div style="color:var(--danger)">• '+escHtml(x)+'</div>').join('')}
        </div>`:''}`,true)}
      ${_sec('2 · Fiche et délai',_secFiche(),true)}
      <div id="ofe-ecarts" style="display:none;border:1px solid var(--border);border-radius:10px;margin-bottom:8px;padding:12px 16px 6px;background:var(--card)"></div>
      ${surOF?`<div style="border:1px solid var(--border);border-radius:10px;margin-bottom:8px;overflow:hidden">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;padding:9px 16px;background:var(--accent-bg);border-bottom:1px solid var(--border)">
          <span style="font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.8px;color:var(--accent)">3 · OF</span>
          <span style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
            <span class="ofe-legende"><i style="background:rgba(8,145,178,.45)"></i>Corrigé</span>
            <span class="ofe-legende"><i style="background:rgba(22,163,74,.45)"></i>Recalculé à la suite</span>
            <label for="ofe-nb-fronts" style="font-size:12px;font-weight:600;color:var(--text2)">Fronts</label>
            <input id="ofe-nb-fronts" type="number" min="1" value="${escAttr(String(_v('ofe-nb-fronts',m.nb_fronts)==null?'':_v('ofe-nb-fronts',m.nb_fronts)))}" style="width:64px;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:5px 8px;color:var(--text);font-size:13px;font-family:inherit;outline:none;box-sizing:border-box">
            <button type="button" id="ofe-histo-annuler" onclick="ofeAnnulerDernier()" title="Annuler la dernière modification (Cmd/Ctrl + Z)" aria-label="Annuler la dernière modification" style="width:32px;height:28px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;padding:0"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 14L4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/></svg></button><button type="button" id="ofe-histo-retablir" onclick="ofeRetablir()" title="Rétablir (Cmd/Ctrl + Maj + Z)" aria-label="Rétablir la modification annulée" style="width:32px;height:28px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;padding:0"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 14l5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/></svg></button>
            <button type="button" id="ofe-recalc-btn" style="display:none;padding:5px 10px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-family:inherit;font-size:12px">Tout recalculer</button>
            <button type="button" onclick="ofeVoirPdf()" style="padding:5px 10px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-family:inherit;font-size:12px">Voir le PDF</button>
          </span>
        </div>
        ${ofeFeuilleHtml(m)}
      </div>
      ${_sec('Outil de remplacement',[
        _f('ofe-outa-forme','Outil alt. — forme',m.outil_alt_forme),
        _f('ofe-outa-numero','Outil alt. — n°',m.outil_alt_numero),
        _f('ofe-outa-angle','Outil alt. — angle',m.outil_alt_angle),
        _f('ofe-outa-fournisseur','Outil alt. — fournisseur',m.outil_alt_fournisseur),
      ].join(''),false)}`:`
      ${_sec('3 · Quantités à vérifier',[
        _f('ofe-nb-fronts','Nb fronts',m.nb_fronts,'number'),
        _f('ofe-nb-levees','Nb levées',m.nb_levees,'number'),
        _f('ofe-bobines','Qté bobines',m.qte_bobines,'number'),
        _f('ofe-metrage','Métrage',m.metrage,'number'),
        `<div style="grid-column:1/-1;display:flex;align-items:center;gap:10px;flex-wrap:wrap;font-size:12px;color:var(--muted)">
          Corriger les levées ou les bobines met à jour la quantité. Les autres valeurs corrigées à la main restent telles quelles.
          <button type="button" id="ofe-recalc-btn" style="display:none;padding:5px 10px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-family:inherit;font-size:12px">Tout recalculer</button>
        </div>`,
      ].join(''),true)}
      ${`<div style="border:1px solid var(--border);border-radius:10px;margin-bottom:8px;overflow:hidden">
        <div style="display:flex;justify-content:space-between;align-items:center;padding:11px 16px;background:var(--accent-bg);border-bottom:1px solid var(--border)">
          <span style="font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.8px;color:var(--accent)">4 · L'OF tel qu'il sera imprimé</span>
          <span id="ofe-apercu-etat" style="font-size:12px;color:var(--muted)"></span>
        </div>
        <div id="ofe-apercu-vide" style="display:${(m._fiche||m.id)?'none':'block'};padding:28px 16px;text-align:center;font-size:13px;color:var(--muted)">Choisissez une fiche technique pour voir l'OF.</div>
        <iframe id="ofe-apercu" title="Aperçu de l'OF" src="${m._apercuUrl?escAttr(m._apercuUrl+'#view=FitH&toolbar=0'):'about:blank'}"
          style="display:${(m._fiche||m.id)?'block':'none'};width:100%;aspect-ratio:1/1.414;border:none;background:#fff"></iframe>
      </div>`}
      ${`<div style="margin:4px 0 8px">
        <button type="button" id="ofe-detail-btn" style="padding:7px 12px;border-radius:8px;border:1px dashed var(--border);background:transparent;color:var(--text2);cursor:pointer;font-family:inherit;font-size:12px">
          ${m._voirDetail?'Masquer le détail de l\'OF':'Ajuster le détail de l\'OF (repris de la fiche et calculé)'}
        </button>
      </div>
      <div id="ofe-detail" style="display:${m._voirDetail?'block':'none'}">`}
      ${_sec('Identification — reprise de la fiche',[
        // En création, le numéro vit avec les commandes qui le proposent, et
        // le reste est déjà rempli par la fiche : le bloc part replié.
        // Le numéro vit avec les commandes, le délai avec la fiche (étapes 1
        // et 2) : en création comme en modification depuis le 17/11/2026.
        '',
        _f('ofe-reference','Référence',m.reference),
        _f('ofe-date','Date création',ofeIso(m.date_creation),'date'),
        '',
        _f('ofe-machine','Machine',m.machine),
      ].join(''),false)}
      ${_sec('Matière / Support',[
        _f('ofe-laize','Laize',m.laize,'number'),
        _f('ofe-format','Format',m.format),
        _ref('matiere_ref_id','ofe-matiere','matiere','support','Matière / support'),
        _ref('glassine_ref_id','ofe-glassine','glassine','glassine','Glassine'),
        _f('ofe-ref-matiere','Substitution — matière',m.ref_matiere),
        _f('ofe-ref-matiere-f','Substitution — fournisseur',m.ref_matiere_fournisseur),
      ].join(''))}
      ${_sec('Adhésif',[
        _ref('adhesif_ref_id','ofe-adhesif-label','adhesif_label','adhesif','Adhésif'),
        _f('ofe-ref-adhesif','Réf. adhésif',m.ref_adhesif),
        _f('ofe-qte-adhesif-g','Qté adhésif (g)',m.qte_adhesif_g,'number'),
        _f('ofe-qte-adhesif-kg','Qté adhésif (kg)',m.qte_adhesif_kg,'number'),
      ].join(''))}
      ${_sec('Quantités',[
        _f('ofe-qte-mille','Qté au mille',m.qte_au_mille,'number'),
        // En création, levées, bobines et métrage sont dans « Quantités à
        // vérifier », au-dessus de l'aperçu.
        // Levées, bobines, métrage et quantité vivent au-dessus de l'aperçu.
        _f('ofe-tolerance','Tolérance',m.tolerance),
        _f('ofe-bobinettes','Bobinettes complètes',m.bobinettes_completes),
      ].join(''))}
      ${_sec('Conditionnement',[
        _f('ofe-cond','Conditionnement',m.conditionnement),
        _ref('carton_ref_id','ofe-cartons-type','cartons_type','carton','Type de carton'),
        _f('ofe-cartons','Nb cartons',m.nb_cartons,'number'),
        _ref('mandrin_ref_id','ofe-mandrins-dia','mandrins_dia','mandrin','Mandrin'),
        _f('ofe-mandrin-longueur','Mandrin long.',m.mandrin_longueur,'number'),
        _f('ofe-mandrins','Nb mandrins',m.nb_mandrins,'number'),
        _f('ofe-tubes','Nb tubes',m.nb_tubes,'number'),
        _f('ofe-cales','Cales et sachets',m.cales_sachets),
        _ref('palette_ref_id','ofe-palette-type','palette_type','palette','Type de palette'),
        _f('ofe-nb-palettes','Nb palettes',m.nb_palettes,'number'),
      ].join(''))}
      ${_sec('Outillage',[
        _f('ofe-outil1-forme','Outil 1 — forme',m.outil_1_forme),
        _f('ofe-outil1-numero','Outil 1 — n°',m.outil_1_numero),
        _f('ofe-outil1-angle','Outil 1 — angle',m.outil_1_angle),
        _f('ofe-outil1-mag','Outil 1 — mag.',m.outil_1_mag),
        _f('ofe-outil1-cp','Outil 1 — CP',m.outil_1_cp),
        _f('ofe-outil1-hauteur','Outil 1 — hauteur',m.outil_1_hauteur,'number'),
        _f('ofe-outil1-fournisseur','Outil 1 — fournisseur',m.outil_1_fournisseur),
        _f('ofe-outil2-forme','Outil 2 — forme',m.outil_2_forme),
        _f('ofe-outil2-numero','Outil 2 — n°',m.outil_2_numero),
        _f('ofe-outil2-angle','Outil 2 — angle',m.outil_2_angle),
        _f('ofe-outil2-cp','Outil 2 — CP',m.outil_2_cp),
        _f('ofe-outil2-mag','Outil 2 — mag.',m.outil_2_mag),
        _f('ofe-outil2-hauteur','Outil 2 — hauteur',m.outil_2_hauteur,'number'),
        _f('ofe-outil2-fournisseur','Outil 2 — fournisseur',m.outil_2_fournisseur),
        _f('ofe-outa-forme','Outil alt. — forme',m.outil_alt_forme),
        _f('ofe-outa-numero','Outil alt. — n°',m.outil_alt_numero),
        _f('ofe-outa-angle','Outil alt. — angle',m.outil_alt_angle),
        _f('ofe-outa-fournisseur','Outil alt. — fournisseur',m.outil_alt_fournisseur),
      ].join(''))}
      ${_sec('Plieuse',[
        _f('ofe-plieuse','Pignon (nb dents)',m.plieuse_pignon),
        _f('ofe-pouces','Nb pouces',m.nb_pouces),
      ].join(''),false)}
      ${_sec('Particularités et observations',
        _ta('ofe-particularites','Particularités',m.particularites,3)
        +_ta('ofe-observations','Observations',m.observations,4),false)}
      </div>`}
      ${_sec('4 · Planning','<div id="ofp-planning" style="grid-column:1/-1">'+ofePlanHtml(m)+'</div>',true)}
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-top:12px;padding:12px 0 18px;border-top:1px solid var(--border);flex-wrap:wrap;position:sticky;bottom:-18px;background:var(--card);z-index:2">
        <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">${m.id?`<button id="ofe-dossier-btn" style="padding:9px 16px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-family:inherit;font-size:13px;font-weight:600">Créer directement un dossier de prod</button>`:''}<button type="button" id="ofe-ecarts-pied" style="display:none;padding:7px 11px;border-radius:8px;border:1px solid var(--warn);background:transparent;color:var(--warn);cursor:pointer;font-family:inherit;font-size:12px;font-weight:700"></button></div>
        <div style="display:flex;gap:10px">
          <button id="ofe-cancel-btn" style="padding:9px 16px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text2);cursor:pointer;font-family:inherit;font-size:13px">Annuler</button>
          <button id="ofe-save-btn" style="padding:9px 16px;border-radius:8px;border:none;background:var(--accent);color:#fff;cursor:pointer;font-family:inherit;font-size:13px;font-weight:700">${creation?'Créer':'Enregistrer'}</button>
        </div>
      </div>
    </div>`;
  document.body.appendChild(overlay);
  if(defilement&&overlay.firstElementChild) overlay.firstElementChild.scrollTop=defilement;
  retenirDefilement(overlay);
  ofePeindreCases(m);
  overlay.querySelectorAll('.ofe-sec-hd').forEach(hd=>{
    hd.addEventListener('click',()=>{
      const body=hd.nextElementSibling;
      const chev=hd.querySelector('.sec-chev');
      const open=body.style.display!=='none';
      body.style.display=open?'none':'grid';
      chev.style.transform=open?'':'rotate(180deg)';
    });
  });
  overlay.querySelector('#ofe-cancel-btn').onclick=closeOfEditModal;
  overlay.querySelector('#ofe-save-btn').onclick=saveOfEdit;
  const bDossier=overlay.querySelector('#ofe-dossier-btn');
  if(bDossier) bDossier.onclick=()=>ofCreerDossierProd(m);
  {
    ofeBrancherFiche(overlay,m);
    ofePlanBrancher(overlay,m);
    ofeMarquerDatesVides();
    overlay.addEventListener('input',function(e){ if(e.target&&e.target.type==='date') ofeMarquerDatesVides(); });
    overlay.addEventListener('change',function(e){ if(e.target&&e.target.type==='date') ofeMarquerDatesVides(); });
    // Toute modification redessine l'OF : frappe, choix d'une liste, case
    // recopiée de la fiche ou recalculée (ces dernières appellent aussi
    // ofeApercuPlusTard, car un .value posé par le code ne déclenche rien).
    overlay.addEventListener('input',function(e){ if(e.target&&e.target.id!=='ofe-fiche-q'){ _ofeEnFrappe=e.target.id; m._modifie=true; ofePeindreEcarts(m); ofeApercuPlusTard(m); } });
    overlay.addEventListener('focusout',function(e){
      if(e.target&&e.target.id===_ofeEnFrappe) _ofeEnFrappe=null;
      if(e.target&&e.target.id===m._sessionHisto) m._sessionHisto=null;
    });
    // L'état d'avant se mémorise à la première frappe dans une case : on
    // l'a pris au moment où l'on y est entré, quand tout était à jour.
    overlay.addEventListener('focusin',function(e){
      const t=e.target;
      if(t&&t.id&&t.id.indexOf('ofe-')===0&&/^(INPUT|TEXTAREA)$/.test(t.tagName)&&t.id!=='ofe-fiche-q') m._etatEntree=ofeEtat(m);
    });
    overlay.addEventListener('beforeinput',function(e){
      const t=e.target;
      if(!t||!t.id||t.id.indexOf('ofe-')!==0||t.id==='ofe-fiche-q'||m._sessionHisto===t.id) return;
      m._annuler=m._annuler||[];
      m._annuler.push(m._etatEntree||ofeEtat(m));
      if(m._annuler.length>OFE_HISTO_MAX) m._annuler.shift();
      m._refaire=[]; m._sessionHisto=t.id;
      ofeMajBoutonsHisto(m);
    });
    // Cmd/Ctrl+Z hors d'une case : l'annulation de l'OF. Dans une case, le
    // navigateur garde son annulation de frappe.
    overlay.addEventListener('keydown',function(e){
      if(!(e.metaKey||e.ctrlKey)||String(e.key).toLowerCase()!=='z') return;
      if(e.target&&/^(INPUT|TEXTAREA)$/.test(e.target.tagName)) return;
      e.preventDefault();
      if(e.shiftKey) ofeRetablir(); else ofeAnnulerDernier();
    });
    ofeMajBoutonsHisto(m);
    overlay.addEventListener('change',function(e){ if(e.target&&e.target.id!=='ofe-fiche-q') m._modifie=true; ofeApercuPlusTard(m); });
    const bRecalc=overlay.querySelector('#ofe-recalc-btn');
    if(bRecalc) bRecalc.onclick=function(){
      ofeMemoriser(m);
      // Les quantités repartent du calcul ; fronts, laize et mandrin corrigés restent.
      Object.values(OFE_CALCULES).forEach(function(id){ if(m._manuels) delete m._manuels[id]; if(m._journal) delete m._journal[id]; });
      m._deverrouilles={};
      if(m._journal) delete m._journal['ofe-qte'];
      ofeRecalculer();
    };
    ofeApercuPlusTard(m,0);
  }
  // En création, le questionnaire ne montre que ce que l'ADV remplit : fiche,
  // nombre d'étiquettes, délai, commandes et numéro. Le reste de l'OF vit
  // dans un bloc masqué (toujours dans le DOM : c'est lui que « Créer »
  // envoie), qu'on déplie seulement pour une correction.
  overlay.querySelectorAll('[data-autre-fiche]').forEach(function(b){
    b.onclick=function(){ ofeChoisirFiche(Number(b.getAttribute('data-autre-fiche'))); };
  });
  if(m._fiche) ofeChargerScansProduit(m);
  const bSugg=overlay.querySelector('#ofe-num-sugg');
  if(bSugg) bSugg.onclick=function(){
    const champ=document.getElementById('ofe-numero');
    if(champ) champ.value=m._numeroSuggere;
    m.of_numero=m._numeroSuggere;
    m._modifie=true;
    m._dom=m._dom||{}; m._dom['ofe-numero']=m._numeroSuggere;
    m._numeroSuggere=null;
    bSugg.parentElement.remove();
    ofeApercuPlusTard(m);
  };
  const bDetail=overlay.querySelector('#ofe-detail-btn');
  if(bDetail) bDetail.onclick=function(){
    m._voirDetail=!m._voirDetail;
    overlay.querySelector('#ofe-detail').style.display=m._voirDetail?'block':'none';
    bDetail.textContent=m._voirDetail?'Masquer le détail de l\'OF':'Ajuster le détail de l\'OF (repris de la fiche et calculé)';
  };

  // Résumé du rattachement : servi par le serveur quand l'OF existe, peint
  // localement quand il n'existe pas encore.
  const zone=overlay.querySelector('#ofe-cmd-resume');
  if(zone){
    if(m.id&&window.MysRvgiPicker){
      // Une croix par ligne : détacher une commande se fait sans rouvrir le
      // sélecteur, et le numéro proposé suit (retour du 19/11/2026).
      MysRvgiPicker.resume(zone,'of',m.id,'commande',{detacher:true,onChange:function(res){
        const mm=S.ofEditModal;
        if(!mm||mm.id!==m.id) return;
        captureSaisie('ofe-',mm);
        mm._commandes=(res.lignes||[]).map(x=>({numero:x.numero,ligne:x.ligne,qte:x.qte}));
        if(mm._commandes.length) ofeDepuisCommandes(mm);
        else { mm._cmdInfo=null; mm._numeroSuggere=null; set({ofEditModal:mm}); renderOfEditModal(); }
      }});
    }else{
      // Chaque commande cochée s'ouvre dans l'écran Commandes de l'ERP, dans
      // un nouvel onglet : l'ADV vérifie la commande sans quitter l'OF. Une
      // ligne précise ouvre directement sa fiche quand on connaît son id.
      const l=m._commandes||[];
      const ids={};
      ((m._cmdInfo&&m._cmdInfo.lignes)||[]).forEach(function(x){ ids[x.numero+':'+x.ligne]=x.id; });
      const lien=function(x){
        const id=x.ligne!=null?ids[x.numero+':'+x.ligne]:null;
        const url='/erp#/commandes?q='+encodeURIComponent(x.numero)+(id?'&fiche='+encodeURIComponent('commandes:'+id):'');
        const lib=String(x.numero)+(x.ligne!=null?(' L'+x.ligne):' (entière)');
        return '<span style="display:inline-flex;align-items:center;border-radius:8px;border:1px solid var(--border);background:var(--bg);overflow:hidden">'+
          '<a href="'+escAttr(url)+'" target="_blank" rel="noopener" title="Voir la commande dans MyERP (nouvel onglet)" '+
          'style="display:inline-flex;align-items:center;gap:6px;padding:5px 8px 5px 10px;color:var(--text);text-decoration:none;font-size:12px;font-weight:600">'+
          escHtml(lib)+' <span style="color:var(--accent)">Voir la commande ↗</span></a>'+
          '<button type="button" data-retirer-cmd="'+l.indexOf(x)+'" title="Retirer '+escAttr(lib)+' de l\'OF" aria-label="Retirer '+escAttr(lib)+'" '+
          'style="align-self:stretch;padding:0 9px;border:none;border-left:1px solid var(--border);background:transparent;color:var(--muted);cursor:pointer;font-size:15px;line-height:1">×</button></span>';
      };
      zone.innerHTML=l.length
        ? '<div style="display:flex;gap:6px;flex-wrap:wrap">'+l.map(lien).join('')+'</div>'
        : '<div style="font-size:12px;color:var(--muted)">OF de stock ou de marché — aucune commande client'+
          // Le rappel du numéro ne sert que tant qu'il manque : une fois saisi,
          // il laissait croire que l'OF attendait encore quelque chose.
          (String((m._dom&&m._dom['ofe-numero']!==undefined)?m._dom['ofe-numero']:(m.of_numero||'')).trim()?'':' : numéro à saisir')+
          '.</div>';
      zone.querySelectorAll('[data-retirer-cmd]').forEach(function(b){
        b.addEventListener('click',function(){ ofeRetirerCommande(Number(b.getAttribute('data-retirer-cmd'))); });
      });
    }
  }
}

function openFicheEditModal(row){
  set({ficheEditModal:{...row}});
  renderFicheEditModal();
}
function openFicheCreateModal(){
  openFicheEditModal({});
}
window.openFicheCreateModal = openFicheCreateModal;

/* Article RVGI d'une fiche technique.

   La référence d'une fiche (« 1026/0020 ») EST le couple code1/code2 d'un
   article de l'ERP. On pourrait donc la relire à chaque affichage — mais une
   référence corrigée ferait alors glisser la fiche d'un article à l'autre
   sans que personne l'ait décidé. Le lien est donc choisi une fois, et STOCKÉ.

   Ce que RVGI sait de la fabrication (laize matière, nombre de couleurs,
   cliché) est PROPOSÉ, pas imposé : SIFA a cessé d'alimenter ce module en
   avril 2026, et c'est précisément ce qui a donné naissance à MySifa. */
async function fceChercherArticle(){
  const m=S.ficheEditModal;
  if(!m) return;
  captureSaisie('fce-',m);
  const q=((m._dom&&m._dom['fce-ref'])||m.reference||'').trim();
  if(q.length<2){toast('Saisissez au moins deux caractères de référence.','error');return;}
  try{
    const r=await api('/api/rvgi/articles?q='+encodeURIComponent(q));
    m._articles=(r&&r.articles)||[];
    if(!m._articles.length) toast('Aucun article RVGI pour « '+q+' ».','info');
  }catch(e){
    toast(e.message||'Recherche article impossible.','error');
    return;
  }
  set({ficheEditModal:m});
  renderFicheEditModal();
}
window.fceChercherArticle = fceChercherArticle;

/* Colonne de `fiches_techniques` -> champ de la modale.

   Sans cette table, le pré-remplissage devrait connaître les identifiants du
   DOM, qui ne ressemblent pas aux noms de colonnes (`fce-o1-front` pour
   `outil1_nb_front`). Une colonne absente d'ici n'est simplement pas remplie. */
const FCE_CHAMPS = {
  reference:'fce-ref', designation:'fce-desig', client:'fce-client',
  machine:'fce-machine', format:'fce-format',
  eti_laize:'fce-eti-laize', eti_longueur:'fce-eti-longueur',
  eti_rayons:'fce-eti-rayons', eti_perforations:'fce-eti-perforations',
  mod_laize:'fce-mod-laize', mod_longueur:'fce-mod-longueur',
  mod_nb_front:'fce-mod-front',
  lateral_ext:'fce-lat-ext', horizontal:'fce-horizontal', lateral_int:'fce-lat-int',
  support:'fce-support', matiere:'fce-matiere', adhesif:'fce-adhesif',
  glassine:'fce-glassine', laize_optimale:'fce-laize-opt',
  laize_optionnelle:'fce-laize-optn', epaisseur:'fce-epaisseur',
  grammage:'fce-grammage', qte_au_mille:'fce-qte-mille',
  outil1_forme:'fce-o1-forme', outil1_numero_sifa:'fce-o1-numero',
  outil1_laize:'fce-o1-laize', outil1_epaisseur:'fce-o1-epaisseur',
  outil1_nb_dents:'fce-o1-dents', outil1_nb_front:'fce-o1-front',
  outil1_nb_avance:'fce-o1-avance',
  outil2_forme:'fce-o2-forme', outil2_numero_sifa:'fce-o2-numero',
  outil2_epaisseur:'fce-o2-epaisseur', outil2_nb_dents:'fce-o2-dents',
  outil2_nb_front:'fce-o2-front', outil2_nb_avance:'fce-o2-avance',
  outil3_forme:'fce-o3-forme', outil3_numero_sifa:'fce-o3-numero',
  outil3_epaisseur:'fce-o3-epaisseur', outil3_nb_dents:'fce-o3-dents',
  outil3_nb_front:'fce-o3-front', outil3_nb_avance:'fce-o3-avance',
  nb_couleurs:'fce-nb-couleurs', recto:'fce-recto', verso:'fce-verso',
  tete1_pantone:'fce-t1-pantone', tete1_couleur:'fce-t1-couleur',
  tete1_anilox:'fce-t1-anilox', tete1_composition:'fce-t1-compo',
  tete2_pantone:'fce-t2-pantone', tete2_couleur:'fce-t2-couleur',
  tete2_anilox:'fce-t2-anilox', tete2_composition:'fce-t2-compo',
  tete3_pantone:'fce-t3-pantone', tete3_couleur:'fce-t3-couleur',
  tete3_anilox:'fce-t3-anilox', tete3_composition:'fce-t3-compo',
  remarque:'fce-remarque', conditionnement:'fce-cond',
};

async function fceChoisirArticle(code1,code2){
  const m=S.ficheEditModal;
  if(!m) return;
  captureSaisie('fce-',m);
  let a=null;
  try{
    a=await api('/api/rvgi/article/'+encodeURIComponent(code1)+'/'+encodeURIComponent(code2)+'/fiche');
  }catch(e){
    toast(e.message||'Article introuvable.','error');
    return;
  }
  m.article_code1=a.article.code1;
  m.article_code2=a.article.code2;
  m.article_libelle=a.article.libelle||null;
  m._rvgi=a;
  m._articles=null;
  m._dom=m._dom||{};
  // On ne remplit que les cases VIDES. Une fiche déjà renseignée par l'atelier
  // ne doit pas être réécrite par l'ERP au moment où on la relie : c'est
  // l'atelier qui a raison sur ce qu'il a corrigé, pas RVGI.
  let posés=0;
  Object.keys(a.champs||{}).forEach(function(col){
    const id=FCE_CHAMPS[col];
    if(!id) return;
    const val=a.champs[col];
    if(val==null||val==='') return;
    const actuel=m._dom[id]!==undefined?m._dom[id]:m[col];
    if(actuel===undefined||actuel===null||String(actuel).trim()===''){
      m._dom[id]=String(val);
      posés++;
    }
  });
  set({ficheEditModal:m});
  renderFicheEditModal();
  toast('Article '+a.article.reference+' rattaché — '+posés+' champ'+(posés>1?'s':'')+' pré-rempli'+(posés>1?'s':'')+'.');
}
window.fceChoisirArticle = fceChoisirArticle;
function closeFicheEditModal(){
  const existing=document.getElementById('fiche-edit-overlay');
  if(existing) existing.remove();
  set({ficheEditModal:null});
  render();
}
// La croix l'appelle par un onclick en ligne : sans cette ligne, elle ne faisait rien.
window.closeFicheEditModal = closeFicheEditModal;
async function saveFicheEdit(){
  const m=S.ficheEditModal;
  if(!m) return;
  const tv=id=>{const el=document.getElementById(id);return el?el.value.trim()||null:null;};
  const nv=id=>{const el=document.getElementById(id);return el&&el.value!==''?parseFloat(el.value)||null:null;};
  const iv=id=>{const el=document.getElementById(id);return el&&el.value!==''?parseInt(el.value)||null:null;};
  const bv=id=>{const el=document.getElementById(id);return el?parseInt(el.value)||0:0;};
  const payload={
    reference:                  tv('fce-ref'),
    designation:                tv('fce-desig'),
    client:                     tv('fce-client'),
    machine:                    tv('fce-machine'),
    date_modif:                 tv('fce-date-modif'),
    format:                     tv('fce-format'),
    eti_laize:                  nv('fce-eti-laize'),
    eti_longueur:               nv('fce-eti-longueur'),
    eti_rayons:                 nv('fce-eti-rayons'),
    eti_perforations:           tv('fce-eti-perforations'),
    mod_laize:                  nv('fce-mod-laize'),
    mod_longueur:               nv('fce-mod-longueur'),
    mod_nb_front:               iv('fce-mod-front'),
    lateral_ext:                nv('fce-lat-ext'),
    horizontal:                 nv('fce-horizontal'),
    lateral_int:                nv('fce-lat-int'),
    support:                    tv('fce-support'),
    matiere:                    tv('fce-matiere'),
    adhesif:                    tv('fce-adhesif'),
    glassine:                   tv('fce-glassine'),
    laize_optimale:             nv('fce-laize-opt'),
    laize_optionnelle:          nv('fce-laize-optn'),
    epaisseur:                  nv('fce-epaisseur'),
    qte_au_mille:               nv('fce-qte-mille'),
    outil1_forme:               tv('fce-o1-forme'),
    outil1_numero_sifa:         tv('fce-o1-numero'),
    outil1_laize:               nv('fce-o1-laize'),
    outil1_epaisseur:           nv('fce-o1-epaisseur'),
    outil1_nb_dents:            iv('fce-o1-dents'),
    outil1_nb_front:            iv('fce-o1-front'),
    outil1_nb_avance:           iv('fce-o1-avance'),
    outil2_forme:               tv('fce-o2-forme'),
    outil2_numero_sifa:         tv('fce-o2-numero'),
    outil2_epaisseur:           nv('fce-o2-epaisseur'),
    outil2_nb_dents:            iv('fce-o2-dents'),
    outil2_nb_front:            iv('fce-o2-front'),
    outil2_nb_avance:           iv('fce-o2-avance'),
    outil3_forme:               tv('fce-o3-forme'),
    outil3_numero_sifa:         tv('fce-o3-numero'),
    outil3_epaisseur:           nv('fce-o3-epaisseur'),
    outil3_nb_dents:            iv('fce-o3-dents'),
    outil3_nb_front:            iv('fce-o3-front'),
    outil3_nb_avance:           iv('fce-o3-avance'),
    nb_couleurs:                iv('fce-nb-couleurs'),
    recto:                      bv('fce-recto'),
    verso:                      bv('fce-verso'),
    tete1_pantone:              tv('fce-t1-pantone'),
    tete1_couleur:              tv('fce-t1-couleur'),
    tete1_anilox:               tv('fce-t1-anilox'),
    tete1_composition:          tv('fce-t1-compo'),
    tete2_pantone:              tv('fce-t2-pantone'),
    tete2_couleur:              tv('fce-t2-couleur'),
    tete2_anilox:               tv('fce-t2-anilox'),
    tete2_composition:          tv('fce-t2-compo'),
    tete3_pantone:              tv('fce-t3-pantone'),
    tete3_couleur:              tv('fce-t3-couleur'),
    tete3_anilox:               tv('fce-t3-anilox'),
    tete3_composition:          tv('fce-t3-compo'),
    remarque:                   tv('fce-remarque'),
    conditionnement:            tv('fce-cond'),
    mandrin_dia:                tv('fce-mandrin-dia'),
    mandrin_longueur:           nv('fce-mandrin-longueur'),
    enroulement:                tv('fce-enroulement'),
    nb_etiq_bobin:              iv('fce-nb-etiq-bobin'),
    dia_ext:                    nv('fce-dia-ext'),
    poids:                      nv('fce-poids'),
    cales_sachets:              tv('fce-cales-sachets'),
    cartons:                    tv('fce-cartons'),
    nb_au_sol:                  iv('fce-nb-sol'),
    nb_etage:                   iv('fce-nb-etage'),
    nb_bobines_carton:          iv('fce-nb-bob-carton'),
    palette_type:               tv('fce-palette-type'),
    palette_nb_cartons_sol:     iv('fce-palette-sol'),
    palette_nb_cartons_hauteur: iv('fce-palette-hauteur'),
    palette_hauteur_max:        nv('fce-palette-hmax'),
    particularite:              tv('fce-particularite'),
    notes:                      tv('fce-notes'),
    grammage:                   nv('fce-grammage'),
    support_ref_id:             m.support_ref_id||null,
    glassine_ref_id:            m.glassine_ref_id||null,
    adhesif_ref_id:             m.adhesif_ref_id||null,
    carton_ref_id:              m.carton_ref_id||null,
    mandrin_ref_id:             m.mandrin_ref_id||null,
    palette_ref_id:             m.palette_ref_id||null,
    article_code1:              m.article_code1||null,
    article_code2:              m.article_code2||null,
    article_libelle:            m.article_libelle||null,
  };
  try{
    if(m.id){
      await api('/api/fiches-techniques/'+m.id,{method:'PATCH',body:JSON.stringify(payload)});
      toast('Fiche mise à jour.');
    }else{
      const res=await api('/api/fiches-techniques',{method:'POST',body:JSON.stringify(payload)});
      toast('Fiche '+((res&&res.reference)||'')+' créée.');
    }
    closeFicheEditModal();
    await loadFiches();
    render();
  }catch(e){
    toast(e.message||'Erreur enregistrement.','error');
  }
}
function renderFicheEditModal(){
  const existing=document.getElementById('fiche-edit-overlay');
  if(existing) existing.remove();
  const m=S.ficheEditModal;
  if(!m) return;
  const creation=!m.id;
  const _v=(id,val)=>(m._dom&&m._dom[id]!==undefined)?m._dom[id]:val;
  const _ref=(colId,domId,colTxt,famille,lbl)=>
    champRefMatiere('fce-',m,colId,domId,colTxt,famille,lbl);
  const _f=(id,lbl,val,type='text')=>`<div>
    <label style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);display:block;margin-bottom:4px">${lbl}</label>
    <input id="${id}" type="${type}" value="${String(_v(id,val)==null?'':_v(id,val)).replace(/"/g,'&quot;')}"
      style="width:100%;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:8px 11px;color:var(--text);font-size:13px;font-family:inherit;outline:none;box-sizing:border-box">
  </div>`;
  const _cb=(id,lbl,val)=>`<div>
    <label style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);display:block;margin-bottom:4px">${lbl}</label>
    <select id="${id}" style="width:100%;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:8px 11px;color:var(--text);font-size:13px;font-family:inherit;outline:none;box-sizing:border-box">
      <option value="0" ${!_v(id,val)||_v(id,val)==0?'selected':''}>Non</option>
      <option value="1" ${_v(id,val)==1?'selected':''}>Oui</option>
    </select>
  </div>`;
  const _sec=(title,fields,open=true)=>`
    <div class="fce-sec" style="border:1px solid var(--border);border-radius:10px;margin-bottom:8px;overflow:hidden">
      <div class="fce-sec-hd" style="display:flex;justify-content:space-between;align-items:center;padding:11px 16px;cursor:pointer;background:var(--accent-bg);border-bottom:1px solid var(--border);user-select:none">
        <span style="font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.8px;color:var(--accent)">${title}</span>
        <svg class="sec-chev" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.5" style="color:var(--accent);transition:transform .18s;flex-shrink:0;${open?'transform:rotate(180deg)':''}"><polyline points="6 9 12 15 18 9"/></svg>
      </div>
      <div class="fce-sec-body" style="display:${open?'grid':'none'};grid-template-columns:1fr 1fr 1fr;gap:10px 14px;padding:14px;background:var(--card)">
        ${fields}
      </div>
    </div>`;
  const overlay=document.createElement('div');
  overlay.id='fiche-edit-overlay';
  overlay.style.cssText='position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:1000;display:flex;align-items:center;justify-content:center;padding:16px;box-sizing:border-box';
  overlay.onclick=e=>{if(e.target===overlay)closeFicheEditModal();};
  overlay.innerHTML=`
    <div style="background:var(--card);border:1px solid var(--border);border-radius:14px;padding:22px 24px 18px;max-width:900px;width:100%;max-height:92vh;overflow-y:auto;box-sizing:border-box">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px">
        <div style="font-size:15px;font-weight:700;color:var(--text)">${creation?'Nouvelle fiche technique':'Modifier la fiche technique'}</div>
        <button onclick="closeFicheEditModal()" style="background:none;border:none;color:var(--muted);cursor:pointer;padding:4px;font-size:20px;line-height:1;font-family:inherit">×</button>
      </div>
      ${_sec('Article RVGI',`
        <div style="grid-column:1/-1;display:flex;align-items:center;gap:12px;flex-wrap:wrap">
          <button type="button" onclick="fceChercherArticle()"
            style="padding:8px 13px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-family:inherit;font-size:13px;font-weight:600">
            ${m.article_code1?"Changer d'article":'Chercher l\'article'}
          </button>
          <div style="font-size:12px;color:${m.article_code1?'var(--text2)':'var(--muted)'}">
            ${m.article_code1
              ? ('Article '+escHtml(String(m.article_code1)+'/'+String(m.article_code2||''))+
                 (m.article_libelle?(' — '+escHtml(String(m.article_libelle))):''))
              : "Aucun article rattaché. La recherche part de la référence saisie ci-dessous."}
          </div>
        </div>
        ${(m._articles&&m._articles.length)?`
        <div style="grid-column:1/-1;border:1px solid var(--border);border-radius:8px;max-height:220px;overflow:auto">
          ${m._articles.map(a=>`
            <div onclick="fceChoisirArticle('${escAttr(a.code1)}','${escAttr(a.code2)}')"
              style="padding:8px 11px;border-bottom:1px solid var(--border);cursor:pointer;font-size:13px;display:flex;gap:10px;align-items:baseline">
              <strong style="min-width:92px">${escHtml(a.reference||'')}</strong>
              <span style="color:var(--text2);flex:1">${escHtml(a.libelle||'')}</span>
              <span style="color:var(--muted);font-size:12px">${escHtml(a.format||'')}</span>
            </div>`).join('')}
        </div>`:''}
        ${m._rvgi?`
        <div style="grid-column:1/-1;font-size:12px;color:var(--muted);line-height:1.6">
          ${(function(r){
            const s=r.sources||{};
            const bouts=[];
            if(s.gpr_ff) bouts.push('fiche de fabrication RVGI'+(s.gpr_ff_maj_le?(' du '+escHtml(String(s.gpr_ff_maj_le).slice(0,10))):''));
            if((s.out_dec||[]).length) bouts.push('outil'+(s.out_dec.length>1?'s':'')+' '+s.out_dec.join(', '));
            if(s.mat_mat) bouts.push('matière '+escHtml(String(s.mat_mat)));
            if(s.gpr_ff1) bouts.push('impression');
            return bouts.length
              ? ('Repris de RVGI : '+bouts.join(' · ')+'. Vérifiez avant d\'enregistrer — une fiche fausse ne se voit pas à l\'écran, elle sort à l\'inventaire.')
              : 'RVGI ne connaît que le libellé et le format de cet article.';
          })(m._rvgi)}
          ${(m._rvgi.manques||[]).map(x=>'<div style="color:var(--danger)">• '+escHtml(x)+'</div>').join('')}
        </div>`:''}`,true)}
      ${_sec('Identification',[
        _f('fce-ref','Référence',m.reference),
        _f('fce-desig','Désignation',m.designation),
        _f('fce-client','Client',m.client),
        _f('fce-machine','Machine',m.machine),
        _f('fce-date-modif','Date modif.',m.date_modif),
      ].join(''),true)}
      ${_sec('Étiquette',[
        _f('fce-format','Format',m.format),
        _f('fce-eti-laize','Laize eti. (mm)',m.eti_laize,'number'),
        _f('fce-eti-longueur','Longueur eti. (mm)',m.eti_longueur,'number'),
        _f('fce-eti-rayons','Rayons (mm)',m.eti_rayons,'number'),
        _f('fce-eti-perforations','Perforations',m.eti_perforations),
      ].join(''))}
      ${_sec('Module',[
        _f('fce-mod-laize','Laize module',m.mod_laize,'number'),
        _f('fce-mod-longueur','Longueur module',m.mod_longueur,'number'),
        _f('fce-mod-front','Nb front',m.mod_nb_front,'number'),
      ].join(''))}
      ${_sec('Échenillage',[
        _f('fce-lat-ext','Latéral ext.',m.lateral_ext,'number'),
        _f('fce-horizontal','Horizontal',m.horizontal,'number'),
        _f('fce-lat-int','Latéral int.',m.lateral_int,'number'),
      ].join(''))}
      ${_sec('Matière',[
        _ref('support_ref_id','fce-support','support','support','Support / frontal'),
        _ref('adhesif_ref_id','fce-adhesif','adhesif','adhesif','Adhésif'),
        _ref('glassine_ref_id','fce-glassine','glassine','glassine','Glassine'),
        _f('fce-matiere','Matière (libellé libre)',m.matiere),
        _f('fce-laize-opt','Laize optimale',m.laize_optimale,'number'),
        _f('fce-laize-optn','Laize optionnelle',m.laize_optionnelle,'number'),
        _f('fce-epaisseur','Épaisseur',m.epaisseur,'number'),
        _f('fce-grammage','Grammage (g)',m.grammage,'number'),
        _f('fce-qte-mille','Qté au mille',m.qte_au_mille,'number'),
      ].join(''))}
      ${_sec('Outil 1',[
        _f('fce-o1-forme','Forme',m.outil1_forme),
        _f('fce-o1-numero','N° SIFA',m.outil1_numero_sifa),
        _f('fce-o1-laize','Laize',m.outil1_laize,'number'),
        _f('fce-o1-epaisseur','Épaisseur',m.outil1_epaisseur,'number'),
        _f('fce-o1-dents','Nb dents',m.outil1_nb_dents,'number'),
        _f('fce-o1-front','Nb front',m.outil1_nb_front,'number'),
        _f('fce-o1-avance','Nb avance',m.outil1_nb_avance,'number'),
      ].join(''))}
      ${_sec('Outil 2',[
        _f('fce-o2-forme','Forme',m.outil2_forme),
        _f('fce-o2-numero','N° SIFA',m.outil2_numero_sifa),
        _f('fce-o2-epaisseur','Épaisseur',m.outil2_epaisseur,'number'),
        _f('fce-o2-dents','Nb dents',m.outil2_nb_dents,'number'),
        _f('fce-o2-front','Nb front',m.outil2_nb_front,'number'),
        _f('fce-o2-avance','Nb avance',m.outil2_nb_avance,'number'),
      ].join(''))}
      ${_sec('Outil 3',[
        _f('fce-o3-forme','Forme',m.outil3_forme),
        _f('fce-o3-numero','N° SIFA',m.outil3_numero_sifa),
        _f('fce-o3-epaisseur','Épaisseur',m.outil3_epaisseur,'number'),
        _f('fce-o3-dents','Nb dents',m.outil3_nb_dents,'number'),
        _f('fce-o3-front','Nb front',m.outil3_nb_front,'number'),
        _f('fce-o3-avance','Nb avance',m.outil3_nb_avance,'number'),
      ].join(''))}
      ${_sec('Impression',[
        _f('fce-nb-couleurs','Nb couleurs',m.nb_couleurs,'number'),
        _cb('fce-recto','Recto',m.recto),
        _cb('fce-verso','Verso',m.verso),
        _f('fce-t1-pantone','Tête 1 — Pantone',m.tete1_pantone),
        _f('fce-t1-couleur','Tête 1 — Couleur',m.tete1_couleur),
        _f('fce-t1-anilox','Tête 1 — Anilox',m.tete1_anilox),
        _f('fce-t1-compo','Tête 1 — Composition',m.tete1_composition),
        _f('fce-t2-pantone','Tête 2 — Pantone',m.tete2_pantone),
        _f('fce-t2-couleur','Tête 2 — Couleur',m.tete2_couleur),
        _f('fce-t2-anilox','Tête 2 — Anilox',m.tete2_anilox),
        _f('fce-t2-compo','Tête 2 — Composition',m.tete2_composition),
        _f('fce-t3-pantone','Tête 3 — Pantone',m.tete3_pantone),
        _f('fce-t3-couleur','Tête 3 — Couleur',m.tete3_couleur),
        _f('fce-t3-anilox','Tête 3 — Anilox',m.tete3_anilox),
        _f('fce-t3-compo','Tête 3 — Composition',m.tete3_composition),
        _f('fce-remarque','Remarque',m.remarque),
      ].join(''))}
      ${_sec('Conditionnement',[
        _f('fce-cond','Conditionnement',m.conditionnement),
        _ref('mandrin_ref_id','fce-mandrin-dia','mandrin_dia','mandrin','Mandrin'),
        _f('fce-mandrin-longueur','Mandrin long.',m.mandrin_longueur,'number'),
        _f('fce-enroulement','Enroulement',m.enroulement),
        _f('fce-nb-etiq-bobin','Nb étiq./bobine',m.nb_etiq_bobin,'number'),
        _f('fce-dia-ext','Dia. ext.',m.dia_ext,'number'),
        _f('fce-poids','Poids',m.poids,'number'),
        _f('fce-cales-sachets','Cales / sachets',m.cales_sachets),
        _ref('carton_ref_id','fce-cartons','cartons','carton','Type de carton'),
        _f('fce-nb-sol','Nb au sol',m.nb_au_sol,'number'),
        _f('fce-nb-etage','Nb étages',m.nb_etage,'number'),
        _f('fce-nb-bob-carton','Nb bob./carton',m.nb_bobines_carton,'number'),
      ].join(''))}
      ${_sec('Palettisation',[
        _ref('palette_ref_id','fce-palette-type','palette_type','palette','Type de palette'),
        _f('fce-palette-sol','Nb cartons/sol',m.palette_nb_cartons_sol,'number'),
        _f('fce-palette-hauteur','Nb cartons/hauteur',m.palette_nb_cartons_hauteur,'number'),
        _f('fce-palette-hmax','Hauteur max. (cm)',m.palette_hauteur_max,'number'),
        _f('fce-particularite','Particularité',m.particularite),
      ].join(''))}
      ${_sec('Notes',[
        `<div style="grid-column:1/-1"><label style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);display:block;margin-bottom:4px">Notes</label>
        <textarea id="fce-notes" rows="3" style="width:100%;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:8px 11px;color:var(--text);font-size:13px;font-family:inherit;outline:none;box-sizing:border-box;resize:vertical">${String(m.notes||'').replace(/</g,'&lt;')}</textarea></div>`,
      ].join(''))}
      <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:12px;padding-top:12px;border-top:1px solid var(--border)">
        <button id="fce-cancel-btn" style="padding:9px 16px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text2);cursor:pointer;font-family:inherit;font-size:13px">Annuler</button>
        <button id="fce-save-btn" style="padding:9px 16px;border-radius:8px;border:none;background:var(--accent);color:#fff;cursor:pointer;font-family:inherit;font-size:13px;font-weight:700">${creation?'Créer':'Enregistrer'}</button>
      </div>
    </div>`;
  document.body.appendChild(overlay);
  retenirDefilement(overlay);
  overlay.querySelectorAll('.fce-sec-hd').forEach(hd=>{
    hd.addEventListener('click',()=>{
      const body=hd.nextElementSibling;
      const chev=hd.querySelector('.sec-chev');
      const open=body.style.display!=='none';
      body.style.display=open?'none':'grid';
      chev.style.transform=open?'':'rotate(180deg)';
    });
  });
  overlay.querySelector('#fce-cancel-btn').onclick=closeFicheEditModal;
  overlay.querySelector('#fce-save-btn').onclick=saveFicheEdit;
}
function openOfImportModal(){
  set({ofImportModal:{step:1,file:null,parsed:null,parsing:false}});
  render();
}
function closeOfImportModal(){
  set({ofImportModal:null});
  render();
}
async function ofHandlePdfFile(file){
  if(!file||!/\.pdf$/i.test(file.name||'')){toast('Fichier PDF requis.','error');return;}
  set({ofImportModal:{step:1,file,parsed:null,parsing:true}});
  render();
  const fd=new FormData();
  fd.append('file',file);
  try{
    const parsed=await fetch('/api/of/parse',{method:'POST',credentials:'include',body:fd})
      .then(async r=>{
        if(r.status===401){window.location.href='/';return null;}
        if(!r.ok){
          const err=await r.json().catch(()=>({}));
          throw new Error(err.detail||('Erreur '+r.status));
        }
        return r.json();
      });
    if(!parsed) return;
    set({ofImportModal:{step:2,file,parsed,parsing:false}});
    render();
  }catch(e){
    set({ofImportModal:{step:1,file:null,parsed:null,parsing:false}});
    toast(e.message||'Analyse PDF impossible.','error');
    render();
  }
}
async function ofValidateImport(){
  const m=S.ofImportModal;
  if(!m||!m.file) return;
  const data={};
  Object.keys(OF_FIELD_LABELS).forEach(k=>{
    const el=document.getElementById('of-f-'+k);
    if(el) data[k]=el.value;
  });
  const fd=new FormData();
  fd.append('file',m.file);
  fd.append('data',JSON.stringify(data));
  try{
    const r=await fetch('/api/of/validate',{method:'POST',credentials:'include',body:fd});
    if(!r.ok){
      const err=await r.json().catch(()=>({}));
      throw new Error(err.detail||('Erreur '+r.status));
    }
    toast('OF importé.');
    set({ofImportModal:null});
    await loadOfImports();
    render();
  }catch(e){
    toast(e.message||'Import impossible.','error');
  }
}
/* Confirmation au style de MySifa (mysifa_confirm.js) plutôt que la boîte
   du navigateur, qui ignore le thème et ne distingue pas une suppression.
   Repli sur confirm() si le module n'est pas chargé. */
async function prodConfirmer(opts){
  if(typeof window.mysifaConfirm==='function') return !!(await window.mysifaConfirm(opts));
  return confirm([opts.title,opts.message].filter(Boolean).join('\n\n'));
}

/* Même fenêtre pour un texte de confirmation déjà rédigé : la première
   ligne devient le message, la suite le détail (retours à la ligne gardés). */
async function prodConfirmerTexte(texte, opts){
  const t=String(texte||'');
  const i=t.indexOf('\n');
  const o=Object.assign({}, opts||{});
  o.message=(i<0?t:t.slice(0,i)).trim();
  const reste=(i<0?'':t.slice(i+1)).trim();
  if(reste) o.detail=reste;
  return prodConfirmer(o);
}

/* Supprimer un OF relié à un dossier (22/11/2026) : la confirmation nomme
   les dossiers touchés et dit ce qu'ils deviennent. Le serveur retire les
   liens avant l'OF et trace le geste dans l'historique du planning. */
async function ofImpactSuppression(ids){
  let r=null;
  try{ r=await api('/api/of/suppression/apercu',{method:'POST',body:JSON.stringify({ids:ids})}); }
  catch(e){ return ''; }
  const lignes=[];
  ((r&&r.ofs)||[]).forEach(function(o){
    (o.dossiers||[]).forEach(function(d){
      const etat=d.statut==='en_cours'?'en cours':d.statut==='termine'?'terminé':d.a_placer?'à placer':'en attente';
      lignes.push('OF '+(o.of_numero||'#'+o.id)+' → dossier '+(d.reference||'#'+d.id)+' ('+[d.machine,etat].filter(Boolean).join(', ')+') : '+
        (d.relais?'l\'OF '+d.relais+' prend le relais.':'il repassera sans OF et perdra sa quantité au planning.'));
    });
  });
  return lignes.length?lignes.join('\n'):'';
}
function ofBilanSuppression(res){
  const ds=(res&&res.dossiers)||[];
  if(!ds.length) return '';
  const sans=ds.filter(d=>!d.relais).length;
  return ' '+ds.length+' dossier'+(ds.length>1?'s':'')+' détaché'+(ds.length>1?'s':'')+(sans?', dont '+sans+' désormais sans OF':'')+'.';
}
async function ofDeleteImport(id){
  const row=(S.ofImports||[]).find(r=>r.id===id)||{};
  const impact=await ofImpactSuppression([id]);
  if(!(await prodConfirmer({
    title:'Supprimer l\'OF',
    message:'Supprimer l\'OF '+(row.of_numero||('#'+id))+' ?',
    detail:(impact?impact+'\n\n':'Aucun dossier de planning n\'est relié à cet OF.\n\n')+'Cette action est définitive.',
    confirmLabel:'Supprimer', danger:true,
  }))) return;
  try{
    const res=await api('/api/of/'+id,{method:'DELETE'});
    toast('OF '+(row.of_numero||('#'+id))+' supprimé.'+ofBilanSuppression(res));
    await loadOfImports();
    render();
  }catch(e){
    toast(e.message||'Suppression impossible.','error');
  }
}
function renderPaginationBar(page, total, pageSize, onPrev, onNext){
  const totalPages=Math.max(1,Math.ceil(total/pageSize));
  const start=total===0?0:page*pageSize+1;
  const end=Math.min((page+1)*pageSize,total);
  return h('div',{style:{display:'flex',alignItems:'center',gap:'10px',padding:'12px 0',fontSize:'12px',color:'var(--muted)'}},
    h('button',{
      style:'padding:6px 12px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text2);cursor:pointer;font-size:12px',
      disabled:page===0, onClick:onPrev
    },'← Préc.'),
    h('span',null,total===0?'Aucun résultat':`${start}–${end} sur ${total}`),
    h('button',{
      style:'padding:6px 12px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text2);cursor:pointer;font-size:12px',
      disabled:page>=totalPages-1, onClick:onNext
    },'Suiv. →'),
  );
}

/* Colonne « Dossier » de la liste des OF (22/11/2026) : où en est l'OF au
   planning. Un clic ouvre le dossier dans un nouvel onglet. */
/* Le scan de l'OF terminé, sous l'état du dossier (28/11/2026 : une colonne
   d'icônes vide sur la plupart des lignes). Reçu : il s'ouvre. Attendu (OF
   terminé sans scan) : on le dépose sur l'OF. Sinon rien. */
function ofLigneScan(row){
  const st={fontSize:'11px',fontWeight:'700',whiteSpace:'nowrap',display:'block',marginTop:'2px'};
  // Reçu : on l'ouvre, et on corrige une erreur de fichier (29/11/2026).
  const lienDiscret=function(txt,titre,fn){
    return h('button',{type:'button',title:titre,
      onClick:function(e){ e.preventDefault(); e.stopPropagation(); fn(); },
      style:{background:'none',border:'none',padding:'0',cursor:'pointer',font:'inherit',fontSize:'11px',fontWeight:'600',color:'var(--muted)',textDecoration:'underline'}},txt);
  };
  if(row.scan_id) return h('span',{style:Object.assign({},st,{color:'var(--muted)'})},
    h('a',{href:'/api/produits/documents/'+row.scan_id+'/pdf',target:'_blank',rel:'noopener',
      title:'Voir le scan de l\'OF terminé',style:{color:'var(--accent)',textDecoration:'none'}},'Scan reçu ↗'),
    ' · ',lienDiscret('Remplacer','Déposer le bon PDF à la place de celui-ci',function(){ ofDeposerScan(row,row.scan_id); }),
    ' · ',lienDiscret('Supprimer','Supprimer ce scan (fichier déposé par erreur)',function(){ ofSupprimerScan(row); }));
  if(row.termine) return h('button',{type:'button',title:'OF terminé, scan pas encore reçu. Cliquer pour déposer le PDF scanné de cet OF',
    onClick:function(e){ e.preventDefault(); e.stopPropagation(); ofDeposerScan(row); },
    style:Object.assign({},st,{color:'var(--muted)',background:'none',border:'none',padding:'0',cursor:'pointer',font:'inherit',fontSize:'11px',fontWeight:'700'})},
    'Scan attendu · ',h('span',{style:{color:'var(--accent)',textDecoration:'underline'}},'Déposer'));
  return null;
}
function ofCelluleDossier(row){
  const d=row.dossier;
  // Non planifié : le geste qui suit, dans la cellule même (28/11/2026 :
  // le bouton calendrier des actions est retiré). Il ouvre « Relier ou créer ».
  if(!d) return h('td',null,
    h('button',{type:'button',title:'Relier cet OF à un dossier du planning, ou en créer un',
      onClick:function(e){ e.stopPropagation(); ofCreerDossierProd(row); },
      style:'display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:7px;border:1px dashed var(--warn);background:transparent;color:var(--warn);font:inherit;font-size:12px;font-weight:700;cursor:pointer;white-space:nowrap'},
      iconEl('calendar',12),'Planifier…'),
    ofLigneScan(row));
  // « À placer » se lisait comme une action et ne menait qu'à la fiche
  // (28/11/2026) : c'est un état, « en fin de file, à positionner », et le
  // lien montre alors le dossier dans la file (?voir=) pour le glisser.
  const aPositionner=d.statut==='attente'&&d.a_placer;
  const etat=d.statut==='en_cours'?['En cours','var(--accent)']:d.statut==='termine'?['Terminé','var(--success)']
    :aPositionner?['En fin de file · à positionner','var(--warn)']:['En attente','var(--text2)'];
  return h('td',null,
    h('a',{href:'/planning?machine='+encodeURIComponent(d.machine_id)+(aPositionner?'&voir=':'&dossier=')+encodeURIComponent(d.id),target:'_blank',rel:'noopener',
      title:aPositionner?'Montrer le dossier dans la file de sa machine, pour le glisser à sa place':'Ouvrir le dossier au planning',
      style:{textDecoration:'none',color:'var(--text)',display:'block',minWidth:'0'}},
      h('div',{style:{fontSize:'13px',fontWeight:'600',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}},d.reference||'#'+d.id),
      h('div',{style:{fontSize:'11px',color:'var(--muted)',whiteSpace:'nowrap'}},
        (d.machine?d.machine+' · ':''),h('span',{style:{color:etat[1],fontWeight:'600'}},etat[0])),
      // L'OF et son dossier à produire se contredisent (26/11/2026).
      (d.ecarts&&d.ecarts.length)?h('div',{
        title:d.ecarts.map(e=>e.libelle+' : dossier '+e.avant+' · OF '+e.apres).join('\n'),
        style:{fontSize:'11px',color:'var(--danger)',fontWeight:'700',whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'}},
        'Écart : '+d.ecarts.map(e=>e.libelle).join(', ')):null),
    ofLigneScan(row));
}
/* Référence : la fiche produit s'ouvre d'un clic quand c'en est une (le
   bouton « Produit », grisé une ligne sur deux, est retiré), et la machine de
   l'OF se lit dessous (la colonne Machine coupait tout en « COHE… »). */
function ofCelluleReference(row){
  const ref=String(row.reference||'').trim();
  const pm=window.MySifaProduitMemoire;
  const lien=ref&&pm&&pm.boutonFiche?pm.boutonFiche(ref,{label:ref,className:'of-ref-lien'}):null;
  return h('td',null,
    lien||h('div',{style:{overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'},title:ref},escHtml(ref||'—')),
    row.machine?h('div',{style:{fontSize:'11px',color:'var(--muted)',whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'},title:row.machine},escHtml(row.machine)):null);
}
/* Dates : « 16/12/26 », quel que soit le format reçu (ISO du pont Access ou
   JJ/MM/AAAA), la date complète au survol. Coupées, ni l'une ni l'autre ne
   se lisait. */
function ofDateCourte(v){
  const t=String(v||'').trim();
  let m=t.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if(m) return [m[3]+'/'+m[2]+'/'+m[1].slice(2), m[3]+'/'+m[2]+'/'+m[1]];
  m=t.match(/^(\d{2})\/(\d{2})\/(\d{4})/);
  if(m) return [m[1]+'/'+m[2]+'/'+m[3].slice(2), m[1]+'/'+m[2]+'/'+m[3]];
  return [t||'—', t];
}
function ofCelluleDate(v){
  const d=ofDateCourte(v);
  return h('td',{title:d[1]||'',style:{whiteSpace:'nowrap',fontVariantNumeric:'tabular-nums'}},escHtml(d[0]));
}
function renderOfTab(){
  const PAGE_SIZE=50;
  const total=S.ofTotal||0;
  const page=S.ofPage||0;

  const toolbar=h('div',{style:{display:'flex',alignItems:'center',gap:'10px',marginBottom:'16px',flexWrap:'wrap'}},
    h('input',{
      id:'of-search-html',
      type:'text',
      placeholder:'Rechercher (OF n°, référence, machine…)',
      value:S.ofSearch||'',
      style:'flex:1;min-width:200px;max-width:320px;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:9px 12px;color:var(--text);font-size:13px;font-family:inherit;outline:none',
      oninput:async function(e){
        const v=e.target.value;
        const ss=e.target.selectionStart, se=e.target.selectionEnd;
        set({ofSearch:v,ofPage:0});
        await loadOfImports();
        render();
        requestAnimationFrame(()=>{
          const el=document.getElementById('of-search-html');
          if(el){el.focus();try{el.setSelectionRange(ss,se);}catch(x){}}
        });
      },
      onkeydown:function(e){
        if(e.key==='Escape'){set({ofSearch:'',ofPage:0});loadOfImports().then(()=>render());e.target.value='';}
      },
    }),
    h('button',{
      style:'padding:9px 14px;border-radius:8px;border:none;background:var(--accent);color:#fff;cursor:pointer;font-size:13px;font-weight:700;white-space:nowrap',
      title:"Saisir un OF dans MySifa, sans passer par Access",
      onClick:openOfCreateModal
    },iconEl('plus',13),' Créer un OF'),
    h('button',{
      style:'padding:9px 14px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-size:13px;font-weight:600;white-space:nowrap',
      onClick:openOfImportModal
    },iconEl('upload',13),' Importer un OF'),
    h('button',{
      style:'padding:9px 14px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-size:13px;font-weight:600;white-space:nowrap',
      title:'Exporter tous les OF (filtre appliqué) en CSV',
      onClick:exportOfCsv
    },iconEl('download',13),' Exporter CSV'),
    // Les scans d'OF vivent au meme endroit que les OF : chercher ailleurs
    // n'aurait aucune raison d'etre. La tuile du menu MyProd reste, mais
    // c'est ici qu'on tombe dessus naturellement.
    h('button',{
      style:'padding:9px 14px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-size:13px;font-weight:600;white-space:nowrap',
      title:'Deposer des OF termines scannes et traiter ceux a rattacher',
      onClick:()=>{ set({page:'scans'}); nav(); }
    },iconEl('file',13),' Scans d\'OF'),
    S.user&&S.user.role==='superadmin'&&S.ofSelected.size>0
      ? h('button',{
          style:'padding:9px 14px;border-radius:8px;border:none;background:var(--danger);color:#fff;cursor:pointer;font-size:13px;font-weight:700;white-space:nowrap',
          onClick:async()=>{
            const n=S.ofSelected.size;
            const impact=await ofImpactSuppression([...S.ofSelected]);
            if(!(await prodConfirmer({
              title:'Supprimer des OF',
              message:`Supprimer ${n} OF sélectionné${n>1?'s':''} ?`,
              detail:(impact?impact+'\n\n':'Aucun de ces OF n\'est relié à un dossier de planning.\n\n')+'Cette action est définitive.',
              confirmLabel:'Supprimer', danger:true,
            }))) return;
            try{
              const res=await api('/api/of/bulk',{method:'DELETE',body:JSON.stringify({ids:[...S.ofSelected]})});
              toast(`${n} OF supprimé${n>1?'s':''}.`+ofBilanSuppression(res));
              set({ofSelected:new Set()});
              await loadOfImports();
              render();
            }catch(e){toast(e.message||'Erreur.','error');}
          }
        },iconEl('trash',13),` Supprimer (${S.ofSelected.size})`)
      : null
  );

  const rows=(S.ofImports||[]).map(row=>{
    // Mêmes boutons, même ordre, sur chaque ligne (15/11/2026). Ils
    // dépendaient de l'origine de l'OF : Imprimer et Télécharger n'existaient
    // que pour un OF déposé en PDF, si bien qu'un OF créé dans MySifa ne
    // pouvait pas partir à l'atelier. Le serveur génère désormais l'OF sur le
    // modèle atelier quand il n'y a pas de fichier. Un bouton qui ne
    // s'applique pas est grisé et dit pourquoi, au lieu de disparaître.
    // Fond var(--bg) dans la carte : un bouton transparent ne se voit pas
    // au repos (design-system.md).
    const bStyle='padding:4px 8px;border-radius:6px;border:1px solid var(--border);background:var(--bg);cursor:pointer';
    const bouton=(titre,icone,action)=>h('button',{style:bStyle,title:titre,onClick:action},iconEl(icone,13));
    const acts=[
      bouton('Modifier','edit',()=>openOfEditModal(row)),
      // ?v=date_import : sans cache-buster, le navigateur resservait le PDF
      // mis en cache lors du premier aperçu même après un ré-import.
      bouton('Aperçu OF','eye',()=>{window.open('/api/of/'+row.id+'/pdf-preview?v='+encodeURIComponent(row.date_import||Date.now()),'_blank');}),
      // Popup partagé (mysifa_print_modal.js) : imprimante, paramètres, envoi.
      bouton('Imprimer','printer',()=>ofImprimer(row.id,row.of_numero,row.reference,row.machine)),
      bouton('Télécharger PDF','download',()=>{window.open('/api/of/'+row.id+'/pdf','_blank');}),
      // Le scan de l'OF terminé vit dans la colonne Dossier (ofLigneScan,
      // 28/11/2026) : ici, une case d'icône restait vide sur presque toutes
      // les lignes.
      // Planifier / ouvrir le dossier : dans la colonne Dossier (28/11/2026).
    ];
    // La fiche produit s'ouvre depuis la référence elle-même (28/11/2026).
    if(S.user&&S.user.role==='superadmin'){
      acts.push(h('button',{
        style:'padding:4px 8px;border-radius:6px;border:1px solid rgba(248,113,113,.3);background:transparent;cursor:pointer;color:var(--danger)',
        title:'Supprimer', onClick:()=>ofDeleteImport(row.id)
      },iconEl('trash',13)));
    }
    return h('tr',null,
      h('td',{style:{width:'36px'}},
        h('input',{type:'checkbox',checked:S.ofSelected.has(row.id),style:'cursor:pointer',
          onChange:function(e){
            const sel=new Set(S.ofSelected);
            if(e.target.checked)sel.add(row.id);else sel.delete(row.id);
            set({ofSelected:sel});render();
          }
        })
      ),
      h('td',null,
        h('div',null,escHtml(row.of_numero||'—')),
        row.imported_by?h('div',{style:{fontSize:'11px',color:'var(--muted)'}},escHtml(row.imported_by)):null,
      ),
      ofCelluleReference(row),
      ofCelluleDossier(row),
      ofCelluleDate(row.delai_client),
      h('td',null,row.qte_etiquettes!=null?escHtml(Number(row.qte_etiquettes).toLocaleString('fr-FR')):'—'),
      ofCelluleDate(row.date_creation),
      // v1.7 — className 'td-actions' pour override du clip global (cf. CSS)
      h('td',{className:'td-actions'},h('div',{style:{display:'flex',gap:'4px'}},...acts)),
    );
  });

  const empty=h('tr',null,
    h('td',{colSpan:'8',style:{textAlign:'center',color:'var(--muted)',padding:'24px'}},
      S.ofImportsLoading?'Chargement…':(S.ofSearch?`Aucun résultat pour « ${escHtml(S.ofSearch)} »`:'Aucun OF importé')
    )
  );

  return h('div',{className:'card',style:{padding:'18px 20px'}},
    toolbar,
    renderPaginationBar(page,total,50,
      async()=>{if(page>0){set({ofPage:page-1});await loadOfImports();render();}},
      async()=>{if(page<Math.ceil(total/50)-1){set({ofPage:page+1});await loadOfImports();render();}}
    ),
    h('div',{style:{overflowX:'auto'}},
      // v1.7.3 — classe 'table-actions-wide' active le table-layout:fixed
      // + width 260px sur la colonne Actions (cf. CSS th.th-actions).
      h('table',{className:'table-std table-actions-wide prod-liste-of'},
        h('thead',null,h('tr',null,
          h('th',{style:{width:'36px'}},
            h('input',{type:'checkbox',style:'cursor:pointer',
              checked:(S.ofImports||[]).length>0&&(S.ofImports||[]).every(r=>S.ofSelected.has(r.id)),
              onChange:function(e){
                const ids=(S.ofImports||[]).map(r=>r.id);
                set({ofSelected:e.target.checked?new Set(ids):new Set()});render();
              }
            })
          ),
          h('th',null,'OF n°'),h('th',null,'Référence'),h('th',null,'Dossier'),
          h('th',null,'Délai client'),h('th',null,'Qté étiquettes'),h('th',null,'Date création'),
          h('th',{className:'th-actions'},'Actions')
        )),
        h('tbody',null,...(rows.length?rows:[empty]))
      )
    ),
  );
}

/* Dernier import des scans d'OF (19/11/2026), en sous-titre de la page.
   Chargé au plus une fois par minute. Un import qui ne tourne plus se lit
   dans le texte : « il y a N jours ». */
function scansActualisationTexte(){
  if(!S._scansActuLe||Date.now()-S._scansActuLe>60000){
    S._scansActuLe=Date.now();
    api('/api/of/scans/actualisation').then(function(a){
      const avant=JSON.stringify(S.scansActualisation||null);
      S.scansActualisation=a||null;
      if(JSON.stringify(a||null)!==avant&&S.page==='scans') render();
    }).catch(function(){});
  }
  const a=S.scansActualisation;
  if(!a) return '';
  const quand=function(iso){
    const m=String(iso||'').match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/);
    return m?m[3]+'/'+m[2]+'/'+m[1]+' à '+m[4]+':'+m[5]:'';
  };
  const age=function(iso){
    const d=new Date(String(iso||'').replace(' ','T'));
    const j=Math.floor((Date.now()-d.getTime())/86400000);
    return isFinite(j)&&j>=3?' (il y a '+j+' jours)':'';
  };
  const p=a.passage;
  if(p){
    const n=Number(p.creees)||0;
    return 'Dernier import le '+quand(p.recu_le)+age(p.recu_le)+' · '+(n?n+(n>1?' scans reçus':' scan reçu'):'aucun nouveau scan')+
      (p.erreurs?' · '+p.erreurs+(p.erreurs>1?' erreurs':' erreur')+' sur le poste d\'import':'');
  }
  return a.derniere_reception?'Dernier scan reçu le '+quand(a.derniere_reception)+age(a.derniere_reception):'Aucun scan reçu';
}
/* Dernière actualisation des fiches depuis Access (19/11/2026). Le passage
   vient du compte rendu que le script envoie à chaque exécution ; avant sa
   mise à jour sur le poste, seule la dernière fiche reçue est connue. */
function fichesActualisationEl(){
  const a=S.fichesActualisation;
  if(!a) return null;
  const quand=function(iso){
    const m=String(iso||'').match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/);
    return m?m[3]+'/'+m[2]+'/'+m[1]+' à '+m[4]+':'+m[5]:'';
  };
  let txt='', titre='';
  const p=a.passage;
  if(p){
    const recues=(Number(p.creees)||0)+(Number(p.maj)||0);
    txt='Access · actualisé le '+quand(p.recu_le)+' · '+(recues?recues+(recues>1?' fiches reçues':' fiche reçue'):'aucune modification');
    titre='Dernier passage du pont Access : '+(p.lues!=null?p.lues+' fiches lues, ':'')+(p.creees||0)+' créée(s), '+(p.maj||0)+' mise(s) à jour'+(p.erreurs?', '+p.erreurs+' erreur(s)':'')+'.';
    if(a.derniere_reception) titre+=' Dernière fiche reçue le '+quand(a.derniere_reception)+'.';
  }else if(a.derniere_reception){
    txt='Access · dernière fiche reçue le '+quand(a.derniere_reception);
    titre="Les passages sans fiche modifiée ne sont pas encore tracés : le script du poste Access doit être mis à jour.";
  }else return null;
  return h('span',{title:titre,style:{marginLeft:'auto',fontSize:'12px',color:(p&&p.erreurs)?'var(--warn)':'var(--muted)',whiteSpace:'nowrap',fontVariantNumeric:'tabular-nums'}},iconEl('rotate-cw',12),' '+txt);
}
function renderFichesTab(){
  const PAGE_SIZE=50;
  const total=S.ficheTotal||0;
  const page=S.fichePage||0;

  const toolbar=h('div',{style:{display:'flex',alignItems:'center',gap:'10px',marginBottom:'16px',flexWrap:'wrap'}},
    h('input',{
      id:'fiche-search-html',
      type:'text',
      placeholder:'Rechercher (référence, désignation, client…)',
      value:S.ficheSearch||'',
      style:'flex:1;min-width:200px;max-width:320px;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:9px 12px;color:var(--text);font-size:13px;font-family:inherit;outline:none',
      oninput:async function(e){
        const v=e.target.value;
        const ss=e.target.selectionStart,se=e.target.selectionEnd;
        set({ficheSearch:v,fichePage:0});
        await loadFiches();render();
        requestAnimationFrame(()=>{
          const el=document.getElementById('fiche-search-html');
          if(el){el.focus();try{el.setSelectionRange(ss,se);}catch(x){}}
        });
      },
      onkeydown:function(e){
        if(e.key==='Escape'){set({ficheSearch:'',fichePage:0});loadFiches().then(()=>render());e.target.value='';}
      },
    }),
    h('button',{
      style:'padding:9px 14px;border-radius:8px;border:none;background:var(--accent);color:#fff;cursor:pointer;font-size:13px;font-weight:700;white-space:nowrap',
      title:"Saisir une fiche technique dans MySifa",
      onClick:openFicheCreateModal
    },iconEl('plus',13),' Créer une fiche'),
    h('button',{
      style:'padding:9px 14px;border-radius:8px;border:1px solid var(--border);background:transparent;color:var(--text);cursor:pointer;font-size:13px;font-weight:600;white-space:nowrap',
      title:'Exporter toutes les fiches (filtre appliqué) en CSV',
      onClick:exportFichesCsv
    },iconEl('download',13),' Exporter CSV'),
    S.user&&S.user.role==='superadmin'&&S.ficheSelected.size>0
      ? h('button',{
          style:'padding:9px 14px;border-radius:8px;border:none;background:var(--danger);color:#fff;cursor:pointer;font-size:13px;font-weight:700;white-space:nowrap',
          onClick:async()=>{
            const n=S.ficheSelected.size;
            if(!(await prodConfirmer({
              title:'Supprimer des fiches techniques',
              message:`Supprimer ${n} fiche${n>1?'s':''} technique${n>1?'s':''} ?`,
              detail:'Cette action est définitive.',
              confirmLabel:'Supprimer', danger:true,
            }))) return;
            try{
              await api('/api/fiches-techniques/bulk',{method:'DELETE',body:JSON.stringify({ids:[...S.ficheSelected]})});
              toast(`${n} fiche${n>1?'s':''} supprimée${n>1?'s':''}.`);
              set({ficheSelected:new Set()});
              await loadFiches();render();
            }catch(e){toast(e.message||'Erreur.','error');}
          }
        },iconEl('trash',13),` Supprimer (${S.ficheSelected.size})`)
      : null,
    fichesActualisationEl()
  );

  const rows=(S.fiches||[]).map(row=>{
    const acts=[
      h('button',{
        style:'padding:4px 8px;border-radius:6px;border:1px solid var(--border);background:transparent;cursor:pointer',
        title:'Prévisualiser PDF',onClick:()=>window.open('/api/fiches-techniques/'+row.id+'/pdf-preview','_blank')
      },iconEl('file',13)),
      // Fiche technique CLIENT bilingue FR/EN (infos essentielles uniquement,
      // logo + coordonnées SIFA en-tête, mentions confidentialité en pied).
      h('button',{
        style:'padding:4px 8px;border-radius:6px;border:1px solid var(--border);background:transparent;cursor:pointer',
        title:'Fiche client (FR / EN)',
        onClick:()=>window.open('/api/fiches-techniques/'+row.id+'/pdf-client','_blank')
      },iconEl('user',13)),
      // v1.7 — bouton Imprimer (entre Prévisualiser et Modifier) : ouvre le popup
      // partagé pour choisir imprimante + params + envoyer le PDF.
      h('button',{
        style:'padding:4px 8px;border-radius:6px;border:1px solid var(--border);background:transparent;cursor:pointer',
        title:'Imprimer',onClick:()=>{
          if(typeof openPrintModal!=='function'){toast('Modal impression indisponible.','error');return;}
          openPrintModal({
            entityType:'fiche',
            entityId:row.id,
            title:'Imprimer fiche '+(row.reference||('#'+row.id)),
            subtitle:[row.format,row.machine].filter(Boolean).join(' — '),
          });
        }
      },iconEl('printer',13)),
      h('button',{
        style:'padding:4px 8px;border-radius:6px;border:1px solid var(--border);background:transparent;cursor:pointer',
        title:'Modifier',onClick:()=>openFicheEditModal(row)
      },iconEl('edit',13)),
    ];
    // Le libelle d'une fiche porte la variante (machine, laize) : on normalise
    // cote client avec exactement la regle de fiche_ref_parser.py.
    if(window.MySifaProduitMemoire){
      const bpf=window.MySifaProduitMemoire.boutonFiche(row.reference,{label:'Produit'});
      if(bpf) acts.push(bpf);
    }
    if(S.user&&S.user.role==='superadmin'){
      acts.push(h('button',{
        style:'padding:4px 8px;border-radius:6px;border:1px solid rgba(248,113,113,.3);background:transparent;cursor:pointer;color:var(--danger)',
        title:'Supprimer',
        onClick:async()=>{
          if(!(await prodConfirmer({
            title:'Supprimer la fiche technique',
            message:'Supprimer la fiche '+(row.reference||('#'+row.id))+' ?',
            detail:'Les OF qui en découlent la perdent pour leurs calculs. Cette action est définitive.',
            confirmLabel:'Supprimer', danger:true,
          }))) return;
          try{await api('/api/fiches-techniques/'+row.id,{method:'DELETE'});toast('Fiche supprimée.');await loadFiches();render();}
          catch(e){toast(e.message||'Erreur.','error');}
        }
      },iconEl('trash',13)));
    }
    return h('tr',null,
      h('td',{style:{width:'36px'}},
        h('input',{type:'checkbox',checked:S.ficheSelected.has(row.id),style:'cursor:pointer',
          onChange:function(e){
            const sel=new Set(S.ficheSelected);
            if(e.target.checked)sel.add(row.id);else sel.delete(row.id);
            set({ficheSelected:sel});render();
          }
        })
      ),
      h('td',null,escHtml(row.reference||'—')),
      h('td',null,escHtml(row.format||'—')),
      h('td',null,row.eti_laize!=null?escHtml(String(row.eti_laize)+' mm'):'—'),
      h('td',null,escHtml(row.support||row.matiere||'—')),
      h('td',null,escHtml(row.machine||'—')),
      h('td',null,row.nb_couleurs!=null?escHtml(String(row.nb_couleurs)):'—'),
      h('td',null,escHtml(row.source||'—')),
      // v1.7 — className 'td-actions' pour override du clip global (cf. CSS)
      h('td',{className:'td-actions'},h('div',{style:{display:'flex',gap:'4px'}},...acts)),
    );
  });

  const empty=h('tr',null,
    h('td',{colSpan:'9',style:{textAlign:'center',color:'var(--muted)',padding:'24px'}},
      S.fichesLoading?'Chargement…':(S.ficheSearch?`Aucun résultat pour « ${escHtml(S.ficheSearch)} »`:'Aucune fiche technique importée')
    )
  );

  return h('div',{className:'card',style:{padding:'18px 20px'}},
    toolbar,
    renderPaginationBar(page,total,50,
      async()=>{if(page>0){set({fichePage:page-1});await loadFiches();render();}},
      async()=>{if(page<Math.ceil(total/50)-1){set({fichePage:page+1});await loadFiches();render();}}
    ),
    h('div',{style:{overflowX:'auto'}},
      // v1.7.3 — classe 'table-actions-wide' active le table-layout:fixed
      // + width 260px sur la colonne Actions (cf. CSS th.th-actions).
      h('table',{className:'table-std table-actions-wide prod-liste-fiche'},
        h('thead',null,h('tr',null,
          h('th',{style:{width:'36px'}},
            h('input',{type:'checkbox',style:'cursor:pointer',
              checked:(S.fiches||[]).length>0&&(S.fiches||[]).every(r=>S.ficheSelected.has(r.id)),
              onChange:function(e){
                const ids=(S.fiches||[]).map(r=>r.id);
                set({ficheSelected:e.target.checked?new Set(ids):new Set()});render();
              }
            })
          ),
          h('th',null,'Référence'),h('th',null,'Format'),h('th',null,'Laize eti.'),
          h('th',null,'Support'),h('th',null,'Machine'),h('th',null,'Nb coul.'),
          h('th',null,'Source'),h('th',{className:'th-actions'},'Actions')
        )),
        h('tbody',null,...(rows.length?rows:[empty]))
      )
    ),
  );
}

// ── Fiches techniques : page dediee ─────────────────────────────────────────
// Les quatre onglets de la page OF parlaient tous d'ordres de fabrication sauf
// un. Sorti ici, il retrouve un contexte coherent, et gagne une vue qui
// n'existait pas : les fiches que rien ne rejoint.
async function loadFichesOrphelines(){
  const q = S.fichesOrphQ || '';
  const d = await api('/api/produits/fiches-non-reliees?q=' + encodeURIComponent(q));
  if(d) S.fichesOrphelines = d.fiches || [];
}

function renderFichesOrphelinesTab(){
  const rows = (S.fichesOrphelines || []).map(f => {
    const acts = [];
    if(f.ref_produit_norm && window.MySifaProduitMemoire){
      const b = window.MySifaProduitMemoire.boutonFiche(f.ref_produit_norm, {label:'Produit'});
      if(b) acts.push(b);
    }
    acts.push(h('button',{
      style:'padding:4px 8px;border-radius:6px;border:1px solid var(--border);background:transparent;cursor:pointer',
      title:'Prévisualiser PDF', onClick:()=>window.open('/api/fiches-techniques/'+f.id+'/pdf-preview','_blank')
    },iconEl('file',13)));
    acts.push(h('button',{
      style:'padding:4px 8px;border-radius:6px;border:1px solid var(--border);background:transparent;cursor:pointer',
      title:'Modifier', onClick:()=>openFicheEditModal(f)
    },iconEl('edit',13)));

    const illisible = f.motif === 'ref_illisible';
    return h('tr',null,
      h('td',null,escHtml(f.reference||'—')),
      h('td',null,escHtml(f.designation||'—')),
      h('td',null,
        h('span',{
          style:'display:inline-block;padding:2px 9px;border-radius:20px;font-size:11px;font-weight:700;'
            + (illisible
                ? 'background:rgba(251,191,36,.14);color:var(--warn,#fbbf24);border:1px solid var(--warn,#fbbf24)'
                : 'background:var(--bg);color:var(--muted);border:1px solid var(--border)'),
          title: illisible
            ? 'Le libellé ne contient pas de référence XXX/NNNN : aucun rapprochement possible tant qu\'il n\'est pas corrigé.'
            : 'Référence lisible, mais aucun OF ni aucune production ne la rejoint. Produit dormant, ou fiche à archiver.',
        }, illisible ? 'Référence illisible' : 'Jamais produite')
      ),
      h('td',null,escHtml(f.machine||'—')),
      h('td',null,escHtml(f.format||'—')),
      h('td',null,escHtml(f.source||'—')),
      h('td',{className:'td-actions'},h('div',{style:{display:'flex',gap:'4px'}},...acts)),
    );
  });

  const empty = h('tr',null,
    h('td',{colSpan:'7',style:{textAlign:'center',color:'var(--muted)',padding:'24px'}},
      S.fichesOrphQ ? 'Aucun résultat.' : 'Toutes les fiches techniques sont reliées à un OF ou à une production.')
  );

  const search = h('input',{
    id:'fiche-orph-search', type:'text', value:S.fichesOrphQ||'',
    placeholder:'Rechercher (référence, désignation)…',
    style:'flex:1;min-width:200px;max-width:320px;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:9px 12px;color:var(--text);font-size:13px;font-family:inherit;outline:none',
    oninput:async function(e){
      const v=e.target.value; const ss=e.target.selectionStart, se=e.target.selectionEnd;
      set({fichesOrphQ:v});
      await loadFichesOrphelines(); render();
      requestAnimationFrame(()=>{
        const el=document.getElementById('fiche-orph-search');
        if(el){el.focus();try{el.setSelectionRange(ss,se);}catch(x){}}
      });
    },
  });

  return h('div',{className:'card',style:{padding:'18px 20px'}},
    h('div',{style:{display:'flex',alignItems:'center',gap:'10px',marginBottom:'14px',flexWrap:'wrap'}},
      search,
      h('span',{style:'font-size:12px;color:var(--muted)'},
        (S.fichesOrphelines||[]).length + ' fiche(s) non reliée(s)')
    ),
    h('div',{style:{fontSize:'12px',color:'var(--muted)',lineHeight:'1.55',marginBottom:'14px'}},
      'Une fiche « référence illisible » ne pourra jamais être rapprochée : son libellé ne porte pas de référence XXX/NNNN. '
      + 'Une fiche « jamais produite » est lisible mais n\'a rencontré ni OF ni production — ce n\'est pas forcément une anomalie.'),
    h('div',{style:{overflowX:'auto'}},
      h('table',{className:'table-std table-actions-wide prod-liste-orph'},
        h('thead',null,h('tr',null,
          h('th',null,'Référence'),h('th',null,'Désignation'),h('th',null,'Motif'),
          h('th',null,'Machine'),h('th',null,'Format'),h('th',null,'Source'),
          h('th',{className:'th-actions'},'Actions')
        )),
        h('tbody',null,...(rows.length?rows:[empty]))
      )
    )
  );
}

function renderFichesPage(){
  const cur = S.fichesSubTab || 'liste';
  const tabs = [
    {key:'liste',      label:'Fiches techniques', icon:'file-text', load:async()=>{await loadFiches();}},
    {key:'orphelines', label:'Non reliées',       icon:'alert-triangle', load:async()=>{await loadFichesOrphelines();}},
  ];
  const subNav = h('div',{className:'nav-tabs',role:'tablist','aria-label':'Sous-onglets Fiches techniques'},
    ...tabs.map(t=>h('button',{
      type:'button', role:'tab',
      'aria-selected': cur===t.key ? 'true' : 'false',
      className:'nav-tab'+(cur===t.key?' active':''),
      onClick:async()=>{ set({fichesSubTab:t.key}); if(t.load) await t.load(); render(); }
    }, iconEl(t.icon,14), ' '+t.label))
  );
  return h('div',{style:{paddingLeft:'12px',paddingRight:'4px'}},
    subNav,
    cur==='orphelines' ? renderFichesOrphelinesTab() : renderFichesTab()
  );
}

function renderOfPage(){
  // Sous-navigation OF harmonisée avec la barre d'onglets de /prod
  // (classe .nav-tabs partagée, badges centrés, icônes cohérentes).
  // Ancienne adresse ?sous=pending : même écran, réécrite en sansof.
  if(S.ofSubTab === 'pending') S.ofSubTab = 'sansof';
  const cur = (S.ofSubTab === 'fiche' ? 'of' : (S.ofSubTab || 'of'));
  const ambigusN = Number(S.pendingOfAmbigus || 0);
  const sansOfN  = Number(S.pendingOfSansOf  || 0);
  const mkBadge = (n)=> n>0 ? h('span',{className:'nav-tab-badge'}, String(n)) : null;
  // Les fiches techniques ont leur propre entree de barre laterale : les
  // laisser aussi ici donnerait deux chemins vers le meme ecran, et l'un des
  // deux finirait par diverger.
  const tabs = [
    {key:'of',      label:'Ordres de fabrication', icon:'clipboard',      load:null},
    // « Mappings à valider » est devenu le premier groupe de « Dossiers sans
    // OF » (29/11/2026) : les mêmes dossiers vus deux fois.
    {key:'sansof',  label:'Dossiers sans OF',      icon:'folder',         badge:mkBadge(sansOfN),  load:async()=>{await Promise.all([loadDossiersSansOf(),loadPendingOfMappings()]);}},
  ];
  // Widget d'accueil (app/services/blocs_registre.py) : même lecture dans
  // static/mysifa_blocs_sources.js (prod.of.a-traiter).
  const subNav = h('div',{className:'nav-tabs',role:'tablist','aria-label':'Sous-onglets Ordres de fabrication',
      'data-bloc':'prod.of.a-traiter',
      'data-bloc-valeur-total':String(Number(S.pendingOfCount||0)),
      'data-bloc-valeur-mappings':String(ambigusN),
      'data-bloc-valeur-sans-of':String(sansOfN)},
    ...tabs.map(t=>h('button',{
      type:'button',
      role:'tab',
      'aria-selected': cur===t.key ? 'true' : 'false',
      className:'nav-tab'+(cur===t.key?' active':''),
      onClick:async()=>{
        set({ofSubTab:t.key});
        if(t.load) await t.load();
        render();
      }
    }, iconEl(t.icon,14), ' '+t.label, t.badge))
  );
  return h('div',{style:{paddingLeft:'12px',paddingRight:'4px'}},
    subNav,
    cur==='sansof'  ? renderDossiersSansOfTab()
      : renderOfTab()
  );
}
function renderOfImportModal(){
  const m=S.ofImportModal;
  if(!m) return null;
  let body;
  if(m.parsing){
    body=h('div',{style:{display:'flex',alignItems:'center',justifyContent:'center',gap:10,padding:'40px',color:'var(--muted)'}},
      'Analyse du PDF…');
  }else if(m.step===1){
    const fileInput=h('input',{type:'file',accept:'.pdf,application/pdf',style:{display:'none'},id:'of-file-input'});
    const pickFile=()=>fileInput.click();
    fileInput.onchange=()=>{
      const f=fileInput.files&&fileInput.files[0];
      if(f) ofHandlePdfFile(f);
    };
    const dropzone=h('div',{className:'prod-of-dropzone',onClick:pickFile,
      onDragover:e=>{e.preventDefault();e.currentTarget.classList.add('prod-of-dropzone--active');},
      onDragleave:e=>{e.currentTarget.classList.remove('prod-of-dropzone--active');},
      onDrop:e=>{
        e.preventDefault();
        e.currentTarget.classList.remove('prod-of-dropzone--active');
        const f=e.dataTransfer&&e.dataTransfer.files&&e.dataTransfer.files[0];
        if(f) ofHandlePdfFile(f);
      }},
      iconEl('file',28),
      h('div',{className:'prod-of-dropzone-title'},'Déposer un PDF ici'),
      h('div',{className:'prod-of-dropzone-sub'},'ou cliquer pour sélectionner — .pdf uniquement')
    );
    body=h('div',null,fileInput,dropzone,
      h('div',{style:{marginTop:'14px',textAlign:'center'}},
        h('button',{className:'btn-ghost',onClick:pickFile},'Sélectionner un fichier')
      )
    );
  }else{
    const parsed=m.parsed||{};
    const previewRows=Object.keys(OF_FIELD_LABELS).map(k=>{
      const val=parsed[k];
      const missing=val==null||val==='';
      const display=val==null?'':String(val);
      return h('tr',{className:missing?'prod-of-missing':''},
        h('th',null,OF_FIELD_LABELS[k]),
        h('td',null,h('input',{type:'text',id:'of-f-'+k,value:display}))
      );
    });
    body=h('div',null,
      h('p',{className:'subtitle',style:{marginBottom:'8px'}},
        'Vérifiez les champs extraits. Les lignes surlignées indiquent une extraction manquante.'),
      h('table',{className:'prod-of-preview-table'},
        h('tbody',null,...previewRows)
      ),
      h('div',{className:'contact-modal-actions',style:{marginTop:'12px'}},
        h('button',{className:'btn-ghost',onClick:closeOfImportModal},'Annuler'),
        h('button',{className:'btn-sm',onClick:()=>ofValidateImport()},'Valider l\'import')
      )
    );
  }
  const overlay=h('div',{className:'contact-modal-overlay',onClick:e=>{
    if(e.target===e.currentTarget) closeOfImportModal();
  }});
  const box=h('div',{className:'contact-modal',style:{maxWidth:'720px',maxHeight:'88vh',overflowY:'auto'}},
    h('div',{className:'contact-modal-head'},
      h('h3',null,m.step===2?'Prévisualisation OF':'Importer un OF PDF'),
      h('button',{className:'contact-close-btn',onClick:closeOfImportModal},'×')
    ),
    h('div',{className:'contact-modal-body'},body)
  );
  overlay.appendChild(box);
  return overlay;
}


  // ────────────────────────────────────────────────────────────────────
  // ÉTAPE 2k — Onglet Traçabilité (matières + FSC)
  //
  // Code extrait littéralement de app/web/html.py (lignes 7989-8785) :
  //   - loadTracabilite / loadTracabiliteDossier
  //   - openFscRapportModal (rapport FSC dossier)
  //   - renderTracabilite (liste par machine)
  //   - closeTracMatieresEditModal / tracResolveMachineId
  //   - openTracMatieresEditModal (édition bobines matières)
  //   - renderTracabiliteDossierDetail (détail dossier)
  // ────────────────────────────────────────────────────────────────────

async function loadTracabilite(machineId){
  S.traceabilite = null; S.tracShowAttente = false; render();
  try{
    let url = '/api/fabrication/traceability';
    const params = [];
    if(machineId) params.push('machine_id='+machineId);
    if(params.length) url += '?'+params.join('&');
    const d = await api(url);
    S.traceabilite = d;
  }catch(e){ S.traceabilite = {error:e.message}; }
  render();
}

async function loadTracabiliteDossier(ref){
  // La référence est gardée à part : pendant le chargement la fiche vaut
  // null, et l'adresse (?dossier=) doit déjà la porter.
  S.tracDossierRef = ref;
  S.traceabiliteDossier = null; render();
  try{
    // Charger les deux en parallèle : vue production + vue FSC
    const [d, fsc] = await Promise.all([
      api('/api/fabrication/traceability?no_dossier='+encodeURIComponent(ref)),
      api('/api/fabrication/tracabilite/'+encodeURIComponent(ref)),
    ]);
    const fscMap = {};
    (fsc && fsc.bobines ? fsc.bobines : []).forEach(b => {
      const key = String(b.code_barre||'').trim();
      if(key) fscMap[key] = b;
    });
    (d && d.matieres ? d.matieres : []).forEach(m => {
      const key = String(m.code_barre||'').trim();
      const b = fscMap[key];
      if(!b) return;
      if(b.fsc_conforme !== undefined) m.fsc_conforme = b.fsc_conforme;
      if(b.fsc_type_claim != null) m.fsc_type_claim = b.fsc_type_claim;
      if(b.fournisseur != null) m.fournisseur = b.fournisseur;
      if(b.certificat_fsc != null) m.certificat_fsc = b.certificat_fsc;
      if(b.fournisseur_licence != null) m.fournisseur_licence = b.fournisseur_licence;
      if(b.fournisseur_certificat != null) m.fournisseur_certificat = b.fournisseur_certificat;
    });
    d.fsc_synthese = (fsc && fsc.synthese) ? fsc.synthese : null;
    S.traceabiliteDossier = d;
  }catch(e){ S.traceabiliteDossier = {error:e.message}; }
  render();
}

// Parcours aval du rapport FSC : produit fini, stock, expédition.
//
// Le rapport ne montrait que les bobines consommées, c'est-à-dire la moitié
// amont de la chaîne de contrôle. Un auditeur demande aussi l'aval : ce
// dossier a produit quoi, et ce produit est parti où. Les données viennent
// du même calcul que le traceur (app/routers/traca.py), exposées par
// /api/fabrication/tracabilite/{ref} sous la clé `parcours`.
//
// Les lignes issues du backfill sont affichées en dégradé et étiquetées
// « reconstitué » — une déduction ne doit jamais passer pour une saisie.
// Clôture sans aucun code matière scanné : ce que l'opérateur a répondu.
//
// Un dossier sans bobine ne dit rien de la matière qui l'a produit, et le
// silence a exactement la même allure qu'un oubli dans la base. La réponse
// saisie à la fin de production est donc affichée partout où la traçabilité
// du dossier se lit — sinon elle dort en base et la vue laisse croire à un
// trou. Elle est déclarative : on le dit, on ne la présente pas comme une
// donnée tracée.
function motifAbsenceMatiereBloc(motifs){
  const list = Array.isArray(motifs) ? motifs.filter(m => m && String(m.motif||'').trim()) : [];
  if(!list.length) return null;
  return h('div',{style:{border:'1px solid rgba(251,146,60,.45)',
    background:'rgba(251,146,60,.09)',borderRadius:'10px',padding:'11px 14px',
    margin:'12px 0',fontSize:'12.5px',color:'var(--text)'}},
    h('div',{style:{fontWeight:'800',fontSize:'11px',textTransform:'uppercase',
      letterSpacing:'.4px',color:'#c2410c',marginBottom:'6px',
      display:'flex',alignItems:'center',gap:'6px'}},
      iconEl('alert-triangle',12),
      ' Aucun code matière scanné — réponse de l\'opérateur'),
    ...list.map(m => h('div',{style:{marginTop:'4px',lineHeight:'1.5'}},
      h('div',{style:{whiteSpace:'pre-wrap'}}, '« ' + String(m.motif).trim() + ' »'),
      h('div',{style:{fontSize:'11px',color:'var(--muted)',marginTop:'2px'}},
        [m.operateur || null,
         m.date_operation ? String(m.date_operation).replace('T',' ').slice(0,16) : null
        ].filter(Boolean).join(' · '))
    )),
    h('div',{style:{fontSize:'11px',color:'var(--muted)',marginTop:'7px',
      fontStyle:'italic'}},
      'Déclaratif : saisi à la clôture, non vérifiable par la chaîne.')
  );
}

// Bobines présentes sur la machine pendant le dossier mais volontairement non
// rattachées (glassine restée en place sous un frontal complexe). Sans ce
// bloc, une décision d'atelier aurait l'allure d'un oubli dans le rapport.
function bobinesNonRattacheesBloc(list){
  const l = Array.isArray(list) ? list.filter(Boolean) : [];
  if(!l.length) return null;
  return h('div',{style:{border:'1px solid var(--border)',background:'var(--bg)',
    borderRadius:'10px',padding:'10px 14px',margin:'12px 0',fontSize:'12.5px',color:'var(--text)'}},
    h('div',{style:{fontWeight:'800',fontSize:'11px',textTransform:'uppercase',
      letterSpacing:'.4px',color:'var(--muted)',marginBottom:'6px'}},
      'Sur la machine, non rattachées au dossier'),
    ...l.map(b => h('div',{style:{marginTop:'4px',lineHeight:'1.5'}},
      h('span',{style:{fontFamily:'ui-monospace,monospace',fontWeight:'700'}}, b.code_barre||''),
      h('span',{style:{color:'var(--muted)'}}, ' · ' + (b.motif_label || b.motif || ''))
    ))
  );
}

// « Héritée · D2 » plutôt qu'une heure de scan : la bobine n'a pas été vue
// sur ce dossier, elle y a été reprise parce qu'elle était restée montée.
function libelleScanBobine(m, dateTxt){
  if(m && m.herite_de_dossier) return 'Héritée · ' + m.herite_de_dossier;
  return dateTxt;
}

function fscRapportSection(titre){
  return h('div',{style:{fontSize:'11px',fontWeight:'800',textTransform:'uppercase',
    letterSpacing:'.5px',color:'var(--muted)',margin:'16px 0 7px'}}, titre);
}

function fscRapportTable(entetes, lignes, vide){
  if(!lignes || !lignes.length){
    return h('div',{style:{fontSize:'12px',color:'var(--muted)',padding:'5px 0'}}, vide);
  }
  return h('div',{className:'table-wrap',style:{border:'1px solid var(--border)',borderRadius:'10px'}},
    h('table',{className:'table-std',style:{fontSize:'12.5px'}},
      h('thead',null,h('tr',null,...entetes.map(t=>h('th',null,t)))),
      h('tbody',null,...lignes)
    )
  );
}

function fscRapportParcours(data){
  const parc = (data && data.parcours) || {};
  const ruptures = parc.ruptures || [];
  const grise = (r) => r.reconstitue ? {style:{opacity:'.62'}} : null;
  const src = (r) => h('td',{style:{fontSize:'11px',color:'var(--muted)'}},
    r.reconstitue ? 'reconstitué' : 'saisi');

  return h('div',null,
    ruptures.length ? h('div',{style:{border:'1px solid rgba(251,146,60,.45)',
      background:'rgba(251,146,60,.09)',borderRadius:'8px',padding:'10px 13px',
      margin:'14px 0 4px',fontSize:'12px',color:'#c2410c'}},
      h('div',{style:{fontWeight:'800',marginBottom:'4px'}},'Ce que ce rapport ne démontre pas'),
      ...ruptures.map(r=>h('div',{style:{lineHeight:'1.55'}},'• '+r))
    ) : null,

    fscRapportSection('Produit fini issu de ce dossier'),
    fscRapportTable(
      ['Référence','Lot','Emplacement','Produit','Reste','Claim'],
      (parc.lots||[]).map(l=>h('tr',grise(l),
        h('td',{style:{fontWeight:'700'}}, l.produit_ref || '—'),
        h('td',{style:{fontFamily:'ui-monospace,monospace'}}, '#'+l.id),
        h('td',null, l.emplacement || '—'),
        h('td',null, (l.quantite_initiale != null ? l.quantite_initiale : '—')+' '+(l.unite||'')),
        h('td',null, (l.quantite_restante != null ? l.quantite_restante : '—')+' '+(l.unite||'')),
        h('td',null, l.fsc
          ? h('span',{className:'trc-fsc'+(l.fsc_ecart?' is-ecart':'')},'FSC', l.fsc_ecart?' ⚠':'')
          : h('span',{style:{color:'var(--muted)'}},'—'))
      )),
      'Aucun lot de produit fini rattaché à ce dossier.'
    ),

    fscRapportSection('Parcours en stock'),
    fscRapportTable(
      ['Date','Mouvement','Emplacement','Quantité','Par','Source'],
      (parc.mouvements||[]).slice(0,20).map(m=>h('tr',grise(m),
        h('td',null, String(m.created_at||'').replace('T',' ').slice(0,16)),
        h('td',null, m.type_mouvement === 'entree' ? 'Entrée'
                   : m.type_mouvement === 'sortie' ? 'Sortie' : (m.type_mouvement||'—')),
        h('td',null, m.emplacement || '—'),
        h('td',null, m.quantite != null ? String(m.quantite) : '—'),
        h('td',null, m.created_by_name || m.created_by || '—'),
        src(m)
      )),
      'Aucun mouvement de stock enregistré pour ce dossier.'
    ),

    fscRapportSection('Expédition'),
    fscRapportTable(
      ['BL','Client','Transporteur','Enlèvement','Destination','Source'],
      (parc.expeditions||[]).map(x=>h('tr',grise(x),
        h('td',{style:{fontWeight:'700'}}, x.no_bl || ('#'+x.id)),
        h('td',null, x.client || '—'),
        h('td',null, x.transporteur || '—'),
        h('td',null, x.date_enlevement || '—'),
        h('td',null, x.code_postal_destination || '—'),
        src(x)
      )),
      'Aucune expédition rattachée à ce dossier.'
    )
  );
}

function openFscRapportModal(data, ref){
  try{
    const syn = (data && data.synthese) ? data.synthese : {};
    const bobines = (data && data.bobines) ? data.bobines : [];
    const dos = (data && data.dossier) ? data.dossier : {};

    const sg = syn.statut_global || 'non_applicable';
    const statutColor = sg === 'conforme' ? 'var(--success)'
      : sg === 'non_conforme' ? 'var(--danger)' : 'var(--muted)';
    const statutBg = sg === 'conforme' ? 'rgba(52,211,153,.12)'
      : sg === 'non_conforme' ? 'rgba(248,113,113,.12)' : 'rgba(148,163,184,.12)';
    let statutText = 'Non applicable';
    if(sg === 'conforme'){
      statutText = 'Conforme FSC — ' + (syn.nb_bobines_fsc_conformes ?? 0) + '/' + (syn.nb_bobines_total ?? 0) + ' bobine(s)';
    }else if(sg === 'non_conforme'){
      statutText = 'Non conforme — ' + (syn.nb_bobines_non_conformes ?? 0) + ' bobine(s) en écart';
    }else if(sg === 'en_attente'){
      statutText = 'En attente — aucune bobine scannée';
    }else if((syn.nb_bobines_total ?? 0) === 0){
      statutText = 'Aucune bobine scannée';
    }

    const typeReq = dos.fsc_type_requis ? String(dos.fsc_type_requis) : '';
    const genAt = syn.genere_a ? String(syn.genere_a).replace('T',' ').slice(0,16) : '';

    const overlay = h('div',{className:'contact-modal-overlay',onClick:(e)=>{ if(e.target===e.currentTarget) overlay.remove(); }},
      h('div',{className:'contact-modal',onClick:(e)=>e.stopPropagation(),style:{maxWidth:'760px'}},
        h('div',{className:'contact-modal-head'},
          h('h3',null,'Rapport traçabilité FSC'),
          h('div',{style:{display:'flex',gap:'8px',flexShrink:0,flexWrap:'wrap'}},
            h('button',{className:'btn btn-sm btn-ghost',style:{fontSize:'12px'},onClick:()=>window.print()},'Exporter PDF'),
            h('button',{className:'btn btn-sm btn-ghost',style:{fontSize:'12px'},onClick:()=>overlay.remove()},'Fermer')
          )
        ),
        h('div',{style:{fontSize:'12px',color:'var(--muted)',marginTop:'-6px',marginBottom:'12px'}},
          (ref||'') + (dos.client ? (' — ' + dos.client) : '') + (typeReq ? (' · Requis : ' + typeReq) : '')
        ),
        h('div',{style:{padding:'10px 14px',borderRadius:'8px',marginBottom:'14px',fontWeight:'800',fontSize:'13px',
          background:statutBg,border:'1px solid '+statutColor,color:statutColor}}, statutText),
        motifAbsenceMatiereBloc(data && data.motifs_absence_matiere),
        bobinesNonRattacheesBloc(data && data.bobines_non_rattachees),
        h('div',{className:'table-wrap',style:{border:'1px solid var(--border)',borderRadius:'12px'}},
          h('table',{className:'table-std',style:{fontSize:'13px'}},
            h('thead',null,h('tr',null,
              h('th',null,'Code barre'),
              h('th',null,'Fournisseur'),
              h('th',null,'Claim FSC'),
              h('th',null,'Statut FSC'),
              h('th',null,'Scanné le')
            )),
            h('tbody',null,
              ...(bobines.length ? bobines.map(b=>{
                const claim = b.fsc_claim_label || b.fsc_type_claim || 'Non FSC';
                const conf = b.fsc_conforme;
                const confCell = conf === true
                  ? h('span',{style:{color:'var(--success)',fontWeight:'800'}},'\u2713')
                  : conf === false
                    ? h('span',{style:{color:'var(--danger)',fontWeight:'800'}},'\u2717'+(b.fsc_warning?' (confirmé)':''))
                    : h('span',{style:{color:'var(--muted)'}},'\u2014');
                const scan = libelleScanBobine(b, (b.scanned_at||'').slice(0,16).replace('T',' '));
                return h('tr',null,
                  h('td',null,h('span',{style:{fontFamily:'ui-monospace,monospace',fontWeight:'800'}},b.code_barre||'')),
                  h('td',null,b.fournisseur||'—'),
                  h('td',null,claim),
                  h('td',null,confCell),
                  h('td',{style:{fontSize:'11px',color:'var(--muted)'}},scan||'—'),
                );
              }) : [
                h('tr',null,h('td',{colSpan:'5',style:{padding:'20px',textAlign:'center',color:'var(--muted)',fontSize:'12px'}},
                  'Aucune bobine scannée sur ce dossier.'
                ))
              ])
            )
          )
        ),
        fscRapportParcours(data),
        h('div',{style:{marginTop:'14px',paddingTop:'10px',borderTop:'1px solid var(--border)',fontSize:'11px',color:'var(--muted)'}},
          'Généré le ', genAt, ' · MySifa · SIFA'
        )
      )
    );
    document.body.appendChild(overlay);
  }catch(e){
    showToast('Rapport FSC indisponible.','danger');
  }
}

// ══════════════════════════════════════════════════════════════════
// TRACEUR — chaîne complète d'un produit, dans les deux sens
// ══════════════════════════════════════════════════════════════════
//
// Un champ, n'importe quelle clé : n° d'OF, code-barre de bobine, n° de lot
// LOT-…, référence produit, n° de BL. Demander à l'utilisateur de choisir
// d'abord le TYPE de recherche reviendrait à lui demander de connaître le
// modèle de données ; l'API résout la nature de la clé et ne propose un choix
// que si la saisie est réellement ambiguë.
//
// Les liens issus du backfill (rapprochements par horodatage, ref_sifa
// reconnue) sont affichés en dégradé et étiquetés « reconstitué ». Un
// auditeur ne doit jamais prendre une déduction pour une donnée saisie.

const TRACEUR_TYPE_LABELS = {
  dossier:    'Dossier de fabrication',
  bobine:     'Bobine matière',
  reception:  'Réception fournisseur',
  expedition: 'Expédition',
  produit:    'Référence produit',
};

function traceurSetQuery(v){ S.traceurQ = v; }

async function traceurRechercher(){
  const q = (S.traceurQ || '').trim();
  if(q.length < 2){ showToast('Saisir au moins 2 caractères.', 'danger'); return; }
  set({traceurLoading:true, traceurChaine:null, traceurCandidats:null});
  try{
    const r = await api('/api/traca/resolve?q=' + encodeURIComponent(q));
    const cands = (r && r.candidats) || [];
    if(cands.length === 0){
      set({traceurLoading:false, traceurCandidats:[], traceurChaine:null});
      return;
    }
    if(cands.length === 1){
      // Cas courant : une seule interprétation possible, on enchaîne sans
      // faire cliquer l'utilisateur sur un choix qui n'en est pas un.
      await traceurOuvrir(cands[0].type, cands[0].id);
      return;
    }
    set({traceurLoading:false, traceurCandidats:cands});
  }catch(e){
    set({traceurLoading:false});
    showToast(e.message || 'Recherche impossible.', 'danger');
  }
}

async function traceurOuvrir(type, id){
  set({traceurLoading:true, traceurCandidats:null});
  try{
    const d = await api('/api/traca/chaine?type=' + encodeURIComponent(type) + '&id=' + encodeURIComponent(id));
    set({traceurLoading:false, traceurChaine:d});
  }catch(e){
    set({traceurLoading:false});
    showToast(e.message || 'Chaîne indisponible.', 'danger');
  }
}

// Export PDF : document de traçabilité à remettre (auditeur FSC, client),
// mis en page par static/mysifa_traceur_pdf.js à partir de la chaîne déjà
// affichée. Aucune requête : le PDF ne peut pas différer de l'écran.
function traceurExportPdf(){
  if(!S.traceurChaine) return;
  if(!window.MySifaTraceurPdf){ showToast('Module PDF non chargé — recharger la page.', 'danger'); return; }
  const win = window.open('', '_blank');
  if(!win){ showToast('Fenêtre bloquée par le navigateur — autoriser les fenêtres surgissantes pour MySifa.', 'danger'); return; }
  const now = new Date();
  MySifaTraceurPdf.ecrire(win, S.traceurChaine, {
    typeLabels: TRACEUR_TYPE_LABELS,
    editeLe: now.toLocaleDateString('fr-FR') + ' à ' + now.toLocaleTimeString('fr-FR', {hour:'2-digit', minute:'2-digit'}),
    editePar: (S.user && S.user.nom) || '',
  });
}

function traceurReset(){
  set({traceurChaine:null, traceurCandidats:null, traceurQ:''});
}

// Petit marqueur réutilisé partout : distingue une donnée saisie d'un lien
// déduit par le backfill. Discret mais systématique.
function traceurReconstitueTag(flag){
  if(!flag) return null;
  return h('span',{className:'trc-reconst', title:
    'Lien déduit automatiquement (rapprochement par date ou par référence), '
    + 'et non saisi. À confirmer avant de l\'opposer à un auditeur.'},
    'reconstitué');
}

function traceurNoeud(opts){
  const {icone, titre, sousTitre, lignes, ton, reconstitue, onClick, badge} = opts;
  return h('div',{
    className:'trc-node'+(ton?' trc-node--'+ton:'')+(reconstitue?' is-reconstitue':'')+(onClick?' is-clickable':''),
    onClick: onClick || null,
  },
    h('div',{className:'trc-node-ico'}, iconEl(icone||'circle', 15)),
    h('div',{className:'trc-node-body'},
      h('div',{className:'trc-node-head'},
        h('span',{className:'trc-node-title'}, titre),
        badge || null,
        traceurReconstitueTag(reconstitue)
      ),
      sousTitre ? h('div',{className:'trc-node-sub'}, sousTitre) : null,
      ...(lignes||[]).filter(Boolean).map(l => h('div',{className:'trc-node-line'}, l))
    )
  );
}

function traceurBadgeFsc(ok, ecart){
  if(!ok) return null;
  return h('span',{className:'trc-fsc'+(ecart?' is-ecart':''),
    title: ecart ? 'Traçabilité matière incomplète ou en écart' : 'Certifié FSC'},
    'FSC', ecart ? ' ⚠' : '');
}

function traceurFmtDate(s){
  if(!s) return '';
  return String(s).replace('T',' ').slice(0,16);
}

// Une branche = un dossier et tout ce qui en découle. Le même composant sert
// pour une recherche par dossier (une branche) et pour une recherche par
// bobine ou par BL (plusieurs branches) : la lecture reste identique quel que
// soit le point d'entrée.
function traceurBranche(ch, idx){
  const dos = ch.dossier || {};
  const syn = ch.synthese || {};
  const ref = (ch.racine && ch.racine.id) || dos.reference || '';

  const etapes = [];

  // 1. Matières consommées (amont)
  (ch.matieres || []).forEach(m => {
    etapes.push(traceurNoeud({
      icone:'package', ton:'matiere',
      titre: m.code_barre || '—',
      badge: traceurBadgeFsc((m.fsc_type_claim || 'non_fsc') !== 'non_fsc', !!m.fsc_warning),
      sousTitre: [m.fournisseur, m.fsc_claim_label].filter(Boolean).join(' · '),
      lignes: [
        m.certificat_fsc ? ('Certificat ' + m.certificat_fsc) : null,
        m.fournisseur_licence ? ('Licence ' + m.fournisseur_licence) : null,
        m.lot_numero ? ('Lot réception ' + m.lot_numero) : null,
        m.herite_de_dossier
          ? ('Héritée du dossier ' + m.herite_de_dossier + ' — restée montée, reprise sans rescan'
             + (m.scanned_at ? ' le ' + traceurFmtDate(m.scanned_at) : ''))
          : (m.scanned_at ? ('Scannée le ' + traceurFmtDate(m.scanned_at)
                        + (m.operateur ? ' par ' + m.operateur : '')) : null),
      ],
      onClick: () => traceurOuvrir('bobine', m.code_barre),
    }));
  });

  // 1 bis. Aucune bobine scannee : la reponse de l'operateur EST l'etape
  // amont de cette chaine. Sans elle, le traceur affiche un dossier qui
  // commence a la production, comme si la matiere n'avait jamais existe.
  (ch.motifs_absence || []).forEach(m => {
    if(!String(m && m.motif || '').trim()) return;
    etapes.push(traceurNoeud({
      icone:'alert-triangle', ton:'matiere',
      titre: 'Aucun code matière scanné',
      sousTitre: [m.operateur, m.machine].filter(Boolean).join(' · '),
      lignes: [
        '« ' + String(m.motif).trim() + ' »',
        m.date_operation ? ('Saisi à la clôture le ' + traceurFmtDate(m.date_operation)) : null,
        'Déclaratif : non vérifiable par la chaîne.',
      ],
    }));
  });

  // 1 ter. Bobines sur la machine, volontairement non rattachées.
  (ch.non_rattachees || []).forEach(b => {
    etapes.push(traceurNoeud({
      icone:'package', ton:'matiere',
      titre: b.code_barre || '—',
      sousTitre: 'Non rattachée' + (b.machine_nom ? ' · ' + b.machine_nom : ''),
      lignes: [b.motif_label || b.motif || null],
    }));
  });

  // 2. Production
  (ch.saisies || []).slice(0, 6).forEach(s => {
    etapes.push(traceurNoeud({
      icone:'wrench', ton:'prod',
      titre: s.operation || 'Production',
      sousTitre: [s.machine, s.operateur].filter(Boolean).join(' · '),
      lignes: [
        traceurFmtDate(s.date_operation),
        s.quantite_traitee != null ? ('Quantité traitée : ' + s.quantite_traitee) : null,
      ],
    }));
  });
  if((ch.saisies || []).length > 6){
    etapes.push(h('div',{className:'trc-more'},
      '+ ' + ((ch.saisies || []).length - 6) + ' autre(s) saisie(s) de production'));
  }

  // 3. Lots de produit fini
  (ch.lots || []).forEach(l => {
    etapes.push(traceurNoeud({
      icone:'layers', ton:'stock',
      titre: (l.produit_ref || '') + ' — lot #' + l.id,
      badge: traceurBadgeFsc(!!l.fsc, !!l.fsc_ecart),
      reconstitue: !!l.reconstitue,
      sousTitre: 'Emplacement ' + (l.emplacement || '—'),
      lignes: [
        'Produit : ' + (l.quantite_initiale != null ? l.quantite_initiale : '?')
          + ' ' + (l.unite || '') + ' · reste ' + (l.quantite_restante != null ? l.quantite_restante : '?'),
        l.created_at ? ('Entré en stock le ' + traceurFmtDate(l.created_at)) : null,
      ],
      onClick: l.produit_id ? (() => traceurOuvrir('produit', String(l.produit_id))) : null,
    }));
  });

  // 4. Mouvements de stock
  (ch.mouvements || []).slice(0, 10).forEach(m => {
    const lbl = m.type_mouvement === 'entree' ? 'Entrée'
              : m.type_mouvement === 'sortie' ? 'Sortie' : (m.type_mouvement || '');
    etapes.push(traceurNoeud({
      icone:'move', ton:'stock',
      titre: lbl + ' · ' + (m.emplacement || ''),
      badge: m.fsc_ecart ? h('span',{className:'trc-fsc is-ecart'}, 'écart FSC') : null,
      reconstitue: !!m.reconstitue,
      sousTitre: traceurFmtDate(m.created_at) + (m.created_by_name ? ' · ' + m.created_by_name : ''),
      lignes: [
        (m.quantite != null ? ('Quantité : ' + m.quantite) : null),
        m.fsc_ecart_note || m.note || null,
      ],
    }));
  });

  // 5. Expéditions (aval)
  (ch.expeditions || []).forEach(e => {
    etapes.push(traceurNoeud({
      icone:'truck', ton:'expe',
      titre: 'BL ' + (e.no_bl || ('#' + e.id)),
      reconstitue: !!e.reconstitue,
      sousTitre: [e.client, e.transporteur].filter(Boolean).join(' · '),
      lignes: [
        e.date_enlevement ? ('Enlèvement ' + e.date_enlevement) : null,
        e.code_postal_destination ? ('Destination ' + e.code_postal_destination) : null,
        (e.nb_palette ? (e.nb_palette + ' palette(s)') : null),
      ],
      onClick: () => traceurOuvrir('expedition', String(e.id)),
    }));
  });

  const ruptures = (syn.ruptures || []);

  return h('div',{className:'trc-branche', key:'br'+(idx||0)},
    h('div',{className:'trc-branche-head'},
      h('span',{className:'trc-branche-ref'}, ref || '—'),
      traceurBadgeFsc(!!syn.fsc_requis, false),
      dos.client ? h('span',{className:'trc-branche-client'}, dos.client) : null,
      dos.machine_nom ? h('span',{className:'trc-branche-meta'}, dos.machine_nom) : null
    ),
    // Les ruptures sont annoncées AVANT la chaîne, pas en note de bas de page :
    // une chaîne incomplète présentée comme complète vaut moins que rien.
    ruptures.length ? h('div',{className:'trc-ruptures'},
      h('div',{className:'trc-ruptures-t'}, 'Ce que cette chaîne ne démontre pas'),
      ...ruptures.map(r => h('div',{className:'trc-rupture'}, '• ' + r))
    ) : null,
    etapes.length
      ? h('div',{className:'trc-timeline'}, ...etapes)
      : h('div',{className:'card-empty'}, 'Aucune étape enregistrée pour ce dossier.')
  );
}

function traceurSynthese(ch){
  const s = ch.synthese || {};
  const stats = [];
  if(s.nb_bobines != null) stats.push(['Bobines', s.nb_bobines]);
  if(s.nb_bobines_conformes != null) stats.push(['Dont conformes', s.nb_bobines_conformes]);
  if(s.nb_lots != null) stats.push(['Lots produits', s.nb_lots]);
  if(s.nb_lots_fsc != null) stats.push(['Dont FSC', s.nb_lots_fsc]);
  if(s.nb_dossiers != null) stats.push(['Dossiers', s.nb_dossiers]);
  if(s.nb_expeditions != null) stats.push(['Expéditions', s.nb_expeditions]);
  if(!stats.length) return null;
  return h('div',{className:'trc-stats'},
    ...stats.map(([k,v]) => h('div',{className:'trc-stat'},
      h('div',{className:'trc-stat-k'}, k),
      h('div',{className:'trc-stat-v'}, String(v))
    ))
  );
}

function renderTraceur(){
  const inp = h('input',{
    className:'trc-input',
    type:'text',
    placeholder:'N° d\'OF, code-barre bobine, LOT-…, réf produit, n° de BL…',
    value: S.traceurQ || '',
    onInput: (e) => { traceurSetQuery(e.target.value); },
    onKeyDown: (e) => { if(e.key === 'Enter') traceurRechercher(); },
  });

  const barre = h('div',{className:'trc-search'},
    inp,
    h('button',{className:'btn btn-sm', onClick: traceurRechercher, disabled: !!S.traceurLoading},
      iconEl('search',14), ' Tracer'),
    S.traceurChaine ? h('button',{className:'btn btn-sm btn-ghost', onClick: traceurReset},
      'Nouvelle recherche') : null,
    S.traceurChaine ? h('button',{className:'btn btn-sm btn-ghost trc-no-print',
      onClick: traceurExportPdf}, iconEl('printer',14), ' Export PDF') : null
  );

  const aide = h('div',{className:'trc-hint'},
    'Collez n\'importe quel identifiant : le traceur reconstitue la chaîne dans les deux sens — '
    + 'du fournisseur jusqu\'au bon de livraison, ou l\'inverse.');

  let corps = null;
  if(S.traceurLoading){
    corps = h('div',{className:'card-empty'}, 'Reconstitution de la chaîne…');
  }else if(S.traceurCandidats && S.traceurCandidats.length === 0){
    corps = h('div',{className:'card-empty'},
      'Aucune correspondance pour « ' + (S.traceurQ || '') + ' ».');
  }else if(S.traceurCandidats && S.traceurCandidats.length > 1){
    // Saisie réellement ambiguë : on montre ce qu'on a trouvé plutôt que de
    // choisir à la place de l'utilisateur.
    corps = h('div',{className:'card'},
      h('div',{className:'card-header'},
        h('div',{className:'card-title'}, 'Plusieurs correspondances — préciser')),
      ...S.traceurCandidats.map(c => h('div',{
        className:'trc-cand',
        onClick: () => traceurOuvrir(c.type, c.id),
      },
        h('div',null,
          h('div',{className:'trc-cand-lbl'}, c.libelle || c.id),
          h('div',{className:'trc-cand-sub'}, c.detail || '')
        ),
        h('span',{className:'trc-cand-type'}, TRACEUR_TYPE_LABELS[c.type] || c.type)
      ))
    );
  }else if(S.traceurChaine){
    const ch = S.traceurChaine;
    const racine = ch.racine || {};
    const entete = [];

    if(ch.reception){
      entete.push(traceurNoeud({
        icone:'package', ton:'matiere',
        titre: ch.reception.lot_numero || ('Réception #' + ch.reception.id),
        badge: traceurBadgeFsc((ch.reception.fsc_type_claim || 'non_fsc') !== 'non_fsc', false),
        sousTitre: [ch.reception.fournisseur, ch.reception.fsc_claim_label].filter(Boolean).join(' · '),
        lignes: [
          ch.reception.fournisseur_licence ? ('Licence ' + ch.reception.fournisseur_licence) : null,
          ch.reception.certificat_fsc ? ('Certificat ' + ch.reception.certificat_fsc) : null,
          ch.reception.pays_origine ? ('Origine ' + ch.reception.pays_origine) : null,
          ch.reception.created_at ? ('Reçue le ' + traceurFmtDate(ch.reception.created_at)) : null,
        ],
      }));
    }
    if(ch.expedition){
      entete.push(traceurNoeud({
        icone:'truck', ton:'expe',
        titre: 'BL ' + (ch.expedition.no_bl || ('#' + ch.expedition.id)),
        reconstitue: !!ch.reconstitue,
        sousTitre: [ch.expedition.client, ch.expedition.transporteur].filter(Boolean).join(' · '),
        lignes: [ch.expedition.date_enlevement ? ('Enlèvement ' + ch.expedition.date_enlevement) : null],
      }));
    }
    if(ch.produit){
      entete.push(traceurNoeud({
        icone:'layers', ton:'stock',
        titre: ch.produit.reference || '',
        sousTitre: ch.produit.designation || '',
      }));
    }

    // Une chaîne « dossier » est sa propre branche ; les autres points
    // d'entrée en agrègent plusieurs.
    const branches = (racine.type === 'dossier') ? [ch] : (ch.dossiers || []);
    const ruptRacine = (ch.synthese && ch.synthese.ruptures) || [];

    corps = h('div',{className:'trc-result'},
      h('div',{className:'trc-racine'},
        h('span',{className:'trc-racine-type'}, TRACEUR_TYPE_LABELS[racine.type] || racine.type),
        h('span',{className:'trc-racine-id'}, racine.id || '')
      ),
      traceurSynthese(ch),
      (racine.type !== 'dossier' && ruptRacine.length)
        ? h('div',{className:'trc-ruptures'},
            h('div',{className:'trc-ruptures-t'}, 'Ce que cette chaîne ne démontre pas'),
            ...ruptRacine.map(r => h('div',{className:'trc-rupture'}, '• ' + r)))
        : null,
      entete.length ? h('div',{className:'trc-timeline'}, ...entete) : null,
      (ch.synthese && ch.synthese.tronque)
        ? h('div',{className:'trc-ruptures'},
            h('div',{className:'trc-rupture'},
              '• Résultat tronqué : seules les premières branches sont affichées.'))
        : null,
      ...branches.map((b,i) => traceurBranche(b, i))
    );
  }else{
    corps = h('div',{className:'card-empty'},
      'Saisissez un identifiant pour reconstituer une chaîne de traçabilité.');
  }

  return h('div',{className:'trc-wrap'}, barre, aide, corps);
}

// Aiguillage de la page Traçabilité.
//
// La sous-navigation est posée ICI, autour du contenu, et pas à l'intérieur
// de chaque vue : la vue historique comporte plusieurs points de sortie
// (chargement, erreur, détail dossier, liste). Une première version plaçait
// la barre d'onglets dans la seule branche « traceur » — résultat, sur
// l'onglet par défaut la barre n'était jamais rendue et le Traceur était
// littéralement inatteignable.
function renderTracabilite(){
  const sub = S.tracaSubTab || 'dossiers';
  const subNav = h('div',{className:'nav-tabs',role:'tablist','aria-label':'Sous-onglets Traçabilité'},
    ...[
      {key:'dossiers', label:'Par dossier', icon:'layers'},
      {key:'traceur',  label:'Traceur',     icon:'search'},
    ].map(t => h('button',{
      type:'button', role:'tab',
      'aria-selected': sub===t.key ? 'true' : 'false',
      className:'nav-tab'+(sub===t.key?' active':''),
      onClick: () => { set({tracaSubTab:t.key}); render(); },
    }, iconEl(t.icon,14), ' '+t.label))
  );
  return h('div',null,
    subNav,
    sub === 'traceur' ? renderTraceur() : renderTracabiliteDossiersVue()
  );
}

// Vue historique « par dossier » — le contenu d'origine de renderTracabilite,
// inchangé, simplement extrait pour que l'aiguillage ci-dessus puisse
// l'encadrer sans toucher à ses multiples returns.
function renderTracabiliteDossiersVue(){
  // Si on a un dossier sélectionné, afficher son détail
  if(S.traceabiliteDossier !== undefined && S.traceabiliteDossier !== null){
    return renderTracabiliteDossierDetail();
  }

  const d = S.traceabilite;
  if(!d) return h('div',{className:'card-empty'},'Chargement de la traçabilité…');
  if(d.error) return h('div',{className:'card'},h('div',{style:{padding:'20px',color:'var(--danger)'}},d.error));

  const allDossiers = d.dossiers||[];

  // ── Valeurs uniques pour les selects ───────────────────────────
  const machinesUniq = [...new Set(allDossiers.map(x=>x.machine_nom).filter(Boolean))].sort();
  const statuts = [
    {val:'',label:'Tous statuts'},
    {val:'attente',label:'En attente'},
    {val:'en_cours',label:'En cours'},
    {val:'termine',label:'Terminé'},
  ];

  // ── État filtres ────────────────────────────────────────────────
  if(!S.tracFilters) S.tracFilters={ref:'',client:'',machine:'',statut:''};
  if(!S.tracSort)    S.tracSort={col:null,dir:'asc'};
  const F = S.tracFilters;
  const Srt = S.tracSort;

  // ── Filtre ──────────────────────────────────────────────────────
  let dossiers = allDossiers.filter(dos=>{
    if(F.ref    && !(dos.reference||'').toLowerCase().includes(F.ref.toLowerCase()))    return false;
    if(F.client && !(dos.client||'').toLowerCase().includes(F.client.toLowerCase()))    return false;
    if(F.machine && dos.machine_nom !== F.machine) return false;
    if(F.statut  && dos.statut !== F.statut)       return false;
    return true;
  });

  // ── Tri / visibilité en attente ─────────────────────────────────
  const _tracPos = d=>{
    const p = Number(d && d.position);
    if(!isNaN(p)) return p;
    return Number(d && d.id) || 0;
  };
  const attenteDossiers = dossiers.filter(dos=>dos.statut==='attente');
  const mainDossiers = dossiers.filter(dos=>dos.statut!=='attente');
  const forceShowAttente = F.statut==='attente';
  const showAttente = forceShowAttente || !!S.tracShowAttente;
  const hiddenAttenteCount = (!showAttente && !F.statut) ? attenteDossiers.length : 0;

  const COL_KEY = {ref:'reference',client:'client',machine:'machine_nom',metrage:'metrage',statut:'statut',matieres:'nb_matieres',info:'info_prod'};
  if(Srt.col){
    const key = COL_KEY[Srt.col]||Srt.col;
    dossiers = [...dossiers].sort((a,b)=>{
      let av=a[key]||'', bv=b[key]||'';
      if(typeof av==='number'||typeof bv==='number'){av=Number(av)||0;bv=Number(bv)||0;}
      else{av=String(av).toLowerCase();bv=String(bv).toLowerCase();}
      return Srt.dir==='asc'?(av>bv?1:av<bv?-1:0):(av<bv?1:av>bv?-1:0);
    });
    if(!showAttente && !F.statut){
      dossiers = dossiers.filter(dos=>dos.statut!=='attente');
    }
  } else {
    const sortDescPos = (a,b)=>_tracPos(b)-_tracPos(a);
    const sortedAttente = [...attenteDossiers].sort(sortDescPos);
    const sortedMain = [...mainDossiers].sort(sortDescPos);
    dossiers = showAttente ? [...sortedAttente, ...sortedMain] : sortedMain;
  }

  // ── Pagination (sur la liste filtrée/triée) ─────────────────────
  const PAGE_SIZE = 50;
  if(S.tracPage == null) S.tracPage = 0;
  const totalFiltered = dossiers.length;
  const maxPage = Math.max(0, Math.ceil(totalFiltered / PAGE_SIZE) - 1);
  if(S.tracPage > maxPage) S.tracPage = maxPage;
  if(S.tracPage < 0) S.tracPage = 0;
  const pageStart = S.tracPage * PAGE_SIZE;
  const pageEnd = Math.min(pageStart + PAGE_SIZE, totalFiltered);
  const dossiersPage = dossiers.slice(pageStart, pageEnd);

  // ── Helper : badge statut ───────────────────────────────────────
  function statutBadge(st){
    if(st==='en_cours')  return h('span',{className:'badge',style:{color:'var(--success)',background:'rgba(52,211,153,.12)',display:'inline-flex',alignItems:'center',gap:'5px'}},
      h('span',{style:{width:'6px',height:'6px',borderRadius:'50%',background:'var(--success)',display:'inline-block',animation:'pulse 2s infinite'}}),
      'En cours');
    if(st==='termine')   return h('span',{className:'badge badge-ok'},'Terminé');
    return h('span',{className:'badge badge-warn'},'En attente');
  }

  // ── Header cliquable (tri) ──────────────────────────────────────
  function thSort(colKey, label, align){
    const active = Srt.col===colKey;
    const arrow  = active ? (Srt.dir==='asc'?'↑':'↓') : '';
    return h('th',{
      style:{cursor:'pointer',userSelect:'none',whiteSpace:'nowrap',color:active?'var(--accent)':'',
             textAlign:align||''},
      onClick:()=>{
        S.tracPage = 0;
        if(Srt.col===colKey) S.tracSort={col:colKey,dir:Srt.dir==='asc'?'desc':'asc'};
        else S.tracSort={col:colKey,dir:'asc'};
        render();
      }
    }, label+(arrow?' '+arrow:''));
  }

  // ── Barre de filtres ────────────────────────────────────────────
  // Helper : input texte avec conservation du focus et position du curseur
  const filterInput = (inputId, label, val, onChange)=>{
    const inp = h('input',{
      type:'text', id:inputId, value:val, placeholder:'Rechercher…', className:'filter-input',
      autocomplete:'off', spellcheck:'false'
    });
    inp.addEventListener('input', e=>{
      const selStart = e.target.selectionStart;
      S.tracPage = 0;
      onChange(e.target.value);
      render();
      // Restaurer le focus et la position du curseur après le re-render
      const restored = document.getElementById(inputId);
      if(restored){ restored.focus(); try{restored.setSelectionRange(selStart,selStart);}catch(ex){} }
    });
    return h('div',{className:'filter-group'},
      h('label',null,label),
      inp
    );
  };
  const filterSelect = (inputId, label, options, val, onChange)=>{
    const sel = h('select',{id:inputId, className:'filter-input'},
      ...options.map(o=>h('option',{value:o.val,selected:val===o.val},o.label)));
    sel.addEventListener('change', e=>{ S.tracPage = 0; onChange(e.target.value); render(); });
    return h('div',{className:'filter-group'},
      h('label',null,label),
      sel
    );
  };
  const hasActiveFilter = !!(F.ref||F.client||F.machine||F.statut);

  const filterBar = h('div',{className:'filters-panel',style:{padding:'14px 20px',borderBottom:'1px solid var(--border)'}},
    h('div',{className:'filters'},
      filterInput('trac-f-ref',    'Référence',  F.ref,    v=>{S.tracFilters.ref=v;}),
      filterInput('trac-f-client', 'Client',     F.client, v=>{S.tracFilters.client=v;}),
      filterSelect('trac-f-machine','Machine',
        [{val:'',label:'Toutes machines'},...machinesUniq.map(m=>({val:m,label:m}))],
        F.machine, v=>{S.tracFilters.machine=v;}
      ),
      filterSelect('trac-f-statut','Statut', statuts, F.statut, v=>{S.tracFilters.statut=v;}),
      hasActiveFilter ? h('button',{
        className:'btn btn-sm btn-ghost',
        style:{alignSelf:'flex-end',marginTop:'0'},
        onClick:()=>{ S.tracFilters={ref:'',client:'',machine:'',statut:''}; S.tracShowAttente=false; S.tracPage=0; render(); }
      }, iconEl('x',14),' Effacer') : null
    )
  );

  // ── Lignes tableau ──────────────────────────────────────────────
  const rows = dossiersPage.map(dos=>{
    const hasMatieres = (dos.nb_matieres||0)>0;
    return h('tr',{style:{cursor:'pointer'},
      onClick:async()=>{
        S.traceabiliteDossier = null;
        render();
        await loadTracabiliteDossier(dos.reference);
      }
    },
      h('td',null, h('span',{style:{fontWeight:'800',color:'var(--accent)'}}, dos.reference||'—')),
      h('td',null, dos.client||'—'),
      h('td',null, dos.machine_nom||'—'),
      // Metrage du dossier : ce qu'il y a a produire, pas ce qui l'a ete.
      // La provenance voyage avec le chiffre — un metrage reconstitue depuis
      // la fiche technique ne s'oppose pas a un fournisseur comme un metrage
      // porte par l'OF.
      h('td',{style:{textAlign:'right',whiteSpace:'nowrap',fontVariantNumeric:'tabular-nums'},
              title: dos.metrage!=null
                ? (dos.metrage_source==='of' ? 'Métrage de l\'OF' : 'Métrage calculé depuis la fiche technique')
                : 'Métrage indisponible (ni OF, ni fiche technique exploitable)'},
        dos.metrage!=null
          ? h('span',{style:{fontWeight:'700',
                             color: dos.metrage_source==='of' ? 'var(--text)' : 'var(--text2)'}},
              fN(Math.round(dos.metrage))+' m')
          : h('span',{style:{color:'var(--muted)'}},'—')
      ),
      h('td', null,
        h('div', { style: { display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' } },
          statutBadge(dos.statut || 'attente'),
          (dos.fsc_requis === 1 || dos.fsc_requis === true)
            ? h('span', {
                title: 'Certification FSC requise — ' + (dos.fsc_type_requis || ''),
                style: {
                  background: 'var(--accent-bg)', color: 'var(--accent)',
                  fontSize: '10px', fontWeight: '700',
                  padding: '1px 6px', borderRadius: '4px',
                }
              }, 'FSC')
            : null
        )
      ),
      // « Aucune » sans autre mention laissait croire a un oubli meme quand
      // l'operateur avait repondu a la cloture. Le motif remonte donc ici,
      // en survol, et distingue l'absence expliquee de l'absence muette.
      h('td',null,
        hasMatieres
          ? h('span',{className:'badge badge-ok'}, (dos.nb_matieres||0)+' bobine'+(dos.nb_matieres>1?'s':''))
          : (String(dos.motif_absence_matiere||'').trim()
              ? h('span',{className:'badge badge-warn',
                  title:'Réponse de l\'opérateur : '+String(dos.motif_absence_matiere).trim()},
                  'Aucune — expliqué')
              : h('span',{className:'badge',style:{opacity:.5}},'Aucune'))
      ),
      // Info prod — le commentaire libre du dossier. Il s'écrit ici et se
      // relit en saisie de production, sur la carte de la série. La cellule
      // arrête la propagation : ouvrir le détail du dossier et ouvrir
      // l'éditeur sont deux gestes distincts.
      h('td',{
        style:{maxWidth:'280px',cursor:'text'},
        title: dos.info_prod || 'Ajouter une info prod',
        onClick:(e)=>{ e.stopPropagation(); openTracInfoProdModal(dos); }
      },
        dos.info_prod
          ? h('div',{style:{
              fontSize:'12.5px',lineHeight:'1.45',color:'var(--text2)',
              display:'-webkit-box',WebkitLineClamp:'2',WebkitBoxOrient:'vertical',
              overflow:'hidden',
            }}, dos.info_prod)
          : h('span',{style:{fontSize:'12px',color:'var(--muted)',fontStyle:'italic'}},'+ Ajouter')
      )
    );
  });

  const attenteToggleBar = hiddenAttenteCount > 0
    ? h('div',{
        className:'show-trac-attente-btn',
        onClick:()=>{ S.tracPage=0; S.tracShowAttente=true; render(); }
      }, '▲ '+hiddenAttenteCount+' dossier'+(hiddenAttenteCount>1?'s':'')+' en attente masqué'+(hiddenAttenteCount>1?'s':'')+' — cliquer pour afficher')
    : (showAttente && !forceShowAttente && attenteDossiers.length > 0
      ? h('div',{
          className:'show-trac-attente-btn',
          onClick:()=>{ S.tracPage=0; S.tracShowAttente=false; render(); }
        }, '▼ Masquer les dossiers en attente')
      : null);

  const table = rows.length
    ? h('table',{className:'table-std'},
        h('thead',null,h('tr',null,
          thSort('ref','Référence'),
          thSort('client','Client'),
          thSort('machine','Machine'),
          thSort('metrage','Métrage','right'),
          thSort('statut','Statut'),
          thSort('matieres','Matières'),
          thSort('info','Info prod')
        )),
        h('tbody',null,...rows)
      )
    : h('div',{className:'card-empty'},allDossiers.length?'Aucun résultat pour ces filtres':'Aucun dossier dans le planning');

  const matchingCount = attenteDossiers.length + mainDossiers.length;
  let badgeSuffix = '';
  if(hiddenAttenteCount > 0 && matchingCount !== totalFiltered){
    badgeSuffix = '/'+matchingCount;
  } else if(matchingCount !== allDossiers.length){
    badgeSuffix = '/'+allDossiers.length;
  }

  return h('div',{className:'card'},
    h('div',{className:'card-header'},
      h('h3',null,'Traçabilité par dossier'),
      h('div',{style:{display:'flex',alignItems:'center',gap:'10px',flexWrap:'wrap'}},
        h('span',{className:'badge'},
          totalFiltered + badgeSuffix + ' dossier' + (totalFiltered!==1?'s':'')
        ),
        totalFiltered > PAGE_SIZE
          ? h('div',{style:{display:'flex',alignItems:'center',gap:'8px'}},
              h('span',{style:{fontSize:'11px',color:'var(--muted)',fontFamily:'monospace'}},
                (pageStart+1)+'–'+pageEnd+' / '+totalFiltered
              ),
              h('button',{
                className:'btn btn-sm btn-ghost',
                disabled:S.tracPage<=0,
                style:{marginTop:'0',padding:'6px 10px'},
                onClick:()=>{ if(S.tracPage>0){ S.tracPage--; render(); } },
                title:'Précédent'
              }, '<'),
              h('button',{
                className:'btn btn-sm btn-ghost',
                disabled:S.tracPage>=maxPage,
                style:{marginTop:'0',padding:'6px 10px'},
                onClick:()=>{ if(S.tracPage<maxPage){ S.tracPage++; render(); } },
                title:'Suivant'
              }, '>')
            )
          : null
      )
    ),
    filterBar,
    attenteToggleBar,
    h('div',{style:{overflowX:'auto',padding:'0 0 8px'}}, table)
  );
}

// ── Info prod : l'éditeur du commentaire d'un dossier ────────────────────────
//
// Deux endroits écrivent cette info : la clôture du dossier en saisie de
// production (où elle est obligatoire) et cette fenêtre. Une seule ligne par
// dossier — on complète un texte existant, on n'empile pas des versions.
function closeTracInfoProdModal(){
  document.getElementById('trac-info-prod-modal')?.remove();
}

function openTracInfoProdModal(dos){
  closeTracInfoProdModal();
  const ref = String((dos && dos.reference) || '').trim();
  if(!ref){ showToast('Référence dossier manquante.','danger'); return; }

  const overlay = document.createElement('div');
  overlay.id = 'trac-info-prod-modal';
  overlay.className = 'contact-modal-overlay';
  overlay.style.zIndex = '9200';
  overlay.onclick = (e)=>{ if(e.target===overlay) closeTracInfoProdModal(); };

  const box = document.createElement('div');
  box.className = 'contact-modal';
  box.style.maxWidth = '560px';
  box.onclick = (e)=> e.stopPropagation();

  const head = document.createElement('div');
  head.className = 'contact-modal-head';
  const title = document.createElement('h3');
  title.textContent = 'Info prod — '+ref;
  const closeBtn = document.createElement('button');
  closeBtn.className = 'contact-close-btn';
  closeBtn.textContent = '\u2715';
  closeBtn.onclick = closeTracInfoProdModal;
  head.append(title, closeBtn);

  const body = document.createElement('div');
  body.className = 'contact-modal-body';
  body.style.display = 'grid';
  body.style.gap = '10px';

  const hint = document.createElement('p');
  hint.style.cssText = 'margin:0;font-size:12px;color:var(--muted);line-height:1.5';
  hint.textContent = 'Ce que la prochaine production de ce dossier doit savoir : '
    + 'particularités du produit, difficultés rencontrées, consignes client. '
    + 'Visible en saisie de production, sur la carte de cette série.';
  body.appendChild(hint);

  const ta = document.createElement('textarea');
  ta.rows = 6;
  ta.value = dos.info_prod || '';
  ta.placeholder = 'Ex : découpe sensible, ralentir à 90 m/mn sur la fin de bobine…';
  ta.style.cssText = 'width:100%;font-family:inherit;font-size:14px;padding:10px 12px;'
    + 'border-radius:8px;border:1px solid var(--border2);background:var(--bg);'
    + 'color:var(--text);resize:vertical';
  body.appendChild(ta);

  if(dos.info_prod && (dos.info_prod_par || dos.info_prod_le)){
    const sign = document.createElement('p');
    sign.style.cssText = 'margin:0;font-size:11px;color:var(--muted)';
    let quand = '';
    if(dos.info_prod_le){
      const d = new Date(dos.info_prod_le);
      if(!isNaN(d)) quand = ' le '+d.toLocaleDateString('fr-FR');
    }
    sign.textContent = 'Dernière modification'+(dos.info_prod_par ? ' par '+dos.info_prod_par : '')+quand+'.';
    body.appendChild(sign);
  }

  const btns = document.createElement('div');
  btns.style.cssText = 'display:flex;gap:8px;justify-content:flex-end;margin-top:4px';
  const cancel = document.createElement('button');
  cancel.className = 'btn btn-sm btn-ghost';
  cancel.textContent = 'Annuler';
  cancel.onclick = closeTracInfoProdModal;
  const save = document.createElement('button');
  save.className = 'btn btn-sm';
  save.textContent = 'Enregistrer';
  save.onclick = async ()=>{
    const txt = String(ta.value||'').trim();
    save.disabled = true;
    try{
      const r = await api('/api/fabrication/dossiers/'+encodeURIComponent(ref)+'/info-prod', {
        method:'PUT',
        headers:{'Content-Type':'application/json'},
        body: JSON.stringify({texte: txt}),
      });
      const info = (r && r.info_prod) || null;
      dos.info_prod = info ? info.texte : null;
      dos.info_prod_par = info ? (info.updated_par || info.auteur) : null;
      dos.info_prod_le = info ? (info.updated_at || info.created_at) : null;
      // Les deux vues montrent la même info : la liste (colonne) et le détail
      // du dossier. Mettre à jour la seule qu'on tient sous la main laisserait
      // l'autre afficher le texte d'avant jusqu'au prochain chargement.
      try{
        const ligne = (S.traceabilite && S.traceabilite.dossiers || [])
          .find(x => String(x.reference||'').trim() === ref);
        if(ligne && ligne !== dos){
          ligne.info_prod = dos.info_prod;
          ligne.info_prod_par = dos.info_prod_par;
          ligne.info_prod_le = dos.info_prod_le;
        }
        const det = S.traceabiliteDossier;
        if(det && det.dossier && String(det.dossier.reference||'').trim() === ref){
          det.info_prod = info;
        }
      }catch(e){ /* affichage seulement */ }
      closeTracInfoProdModal();
      showToast(txt ? 'Info prod enregistrée.' : 'Info prod effacée.');
      render();
    }catch(e){
      save.disabled = false;
      showToast('Erreur : '+(e.message||e),'danger');
    }
  };
  btns.append(cancel, save);
  body.appendChild(btns);

  box.append(head, body);
  overlay.appendChild(box);
  document.body.appendChild(overlay);
  ta.focus();
}

function closeTracMatieresEditModal(){
  document.getElementById('trac-mat-edit-modal')?.remove();
}

/* Correction d'une bobine depuis le tableau de tracabilite.
   La fenetre elle-meme vit dans mysifa_bobine_edit.js : elle est partagee avec
   la vue Traca de la saisie de production, pour que le meme geste donne le
   meme ecran des deux cotes. */
function tracOuvrirEditBobine(m, ref){
  if(!window.MysBobineEdit){
    showToast('Module de correction non charge — rechargez la page.','danger');
    return;
  }
  window.MysBobineEdit.ouvrir({
    matiere: m,
    tracabilite: true,
    toast: (msg,type)=>showToast(msg,type),
    onSaved: async ()=>{ if(ref) await loadTracabiliteDossier(ref); },
  });
}

function tracResolveMachineId(dos, matieres){
  const dmid = dos && dos.machine_id;
  if(dmid!=null && dmid!==''){
    const n = Number(dmid);
    return Number.isFinite(n) && n>0 ? n : null;
  }
  const m0 = (matieres||[]).find(x=>x.machine_id!=null && x.machine_id!=='');
  if(m0){
    const n = Number(m0.machine_id);
    return Number.isFinite(n) && n>0 ? n : null;
  }
  return null;
}

async function openTracMatieresEditModal(dos, matieres){
  closeTracMatieresEditModal();
  const ref = (dos.reference||'').trim();
  if(!ref){ showToast('Référence dossier manquante.','danger'); return; }

  let fournisseurs = [];
  try{
    const fd = await api('/api/fabrication/fournisseurs-fsc');
    fournisseurs = Array.isArray(fd) ? fd : (fd.fournisseurs||[]);
  }catch(e){ /* liste optionnelle */ }

  const rows = (matieres||[]).map(m=>{
    const mid = Number(m.id);
    const code = String(m.code_barre||'').trim();
    return {id: (Number.isFinite(mid) && mid > 0) ? mid : null, code, origCode: code, deleted:false};
  });
  const newRows = [];

  const overlay = document.createElement('div');
  overlay.id = 'trac-mat-edit-modal';
  overlay.className = 'contact-modal-overlay';
  overlay.style.zIndex = '9200';

  const box = document.createElement('div');
  box.className = 'contact-modal';
  box.style.maxWidth = '520px';
  box.onclick = (e)=> e.stopPropagation();

  const head = document.createElement('div');
  head.className = 'contact-modal-head';
  const title = document.createElement('h3');
  title.textContent = 'Bobines — '+ref;
  const closeBtn = document.createElement('button');
  closeBtn.className = 'contact-close-btn';
  closeBtn.textContent = '\u2715';
  closeBtn.onclick = closeTracMatieresEditModal;
  head.append(title, closeBtn);

  const body = document.createElement('div');
  body.className = 'contact-modal-body';
  body.style.display = 'grid';
  body.style.gap = '10px';

  const hint = document.createElement('p');
  hint.style.cssText = 'margin:0;font-size:12px;color:var(--muted);line-height:1.5';
  hint.textContent = 'Modifiez les codes barres ou ajoutez une bobine. Les lignes supprimées seront retirées du dossier.';
  body.appendChild(hint);

  const listWrap = document.createElement('div');
  listWrap.style.display = 'grid';
  listWrap.style.gap = '8px';

  const fournWrap = document.createElement('div');
  fournWrap.style.display = 'none';
  const fournLbl = document.createElement('label');
  fournLbl.style.cssText = 'font-size:10px;color:var(--muted);font-weight:700;letter-spacing:.4px;text-transform:uppercase;display:block;margin-bottom:6px';
  fournLbl.textContent = 'Fournisseur (liaison manuelle)';
  // Ce bloc n'apparaît que quand l'API répond « fournisseur requis » : la
  // bobine n'est liée à aucune réception, il faut désigner son fournisseur à
  // la main. Une liste déroulante de tout l'annuaire pour une saisie ponctuelle
  // et sous pression (dossier en cours de fabrication) est le pire cas d'usage.
  const fournPickerTrac = window.MysFournisseurPicker
    ? window.MysFournisseurPicker.create({
        valueMode: 'id',
        placeholder: 'Rechercher le fournisseur de cette bobine\u2026',
        allowEmpty: false,
        // La bobine est une matière première : ces catégories d'abord, le
        // reste de l'annuaire ensuite.
        categories: ['frontal', 'glassine', 'complexe'],
      })
    : null;
  // `fournSel` garde son nom et son interface : plus bas, le code lit
  // `fournSel.value` pour construire le payload. Le champ caché du picker le
  // porte, donc cette lecture est inchangée.
  const fournSel = fournPickerTrac ? fournPickerTrac.hidden : document.createElement('select');
  const fournNode = fournPickerTrac ? fournPickerTrac.el : fournSel;
  if (!fournPickerTrac) {
    fournSel.className = 'form-sel';
    fournSel.style.width = '100%';
    fournSel.innerHTML = '<option value="">— Choisir —</option>' +
      fournisseurs.map(f=>'<option value="'+Number(f.id)+'">'+escapeHtml(f.nom||'')+'</option>').join('');
  }
  fournWrap.append(fournLbl, fournNode);

  function mkCodeInput(val, placeholder){
    const inp = document.createElement('input');
    inp.type = 'text';
    inp.value = val||'';
    inp.placeholder = placeholder||'Code barre';
    inp.style.cssText = 'flex:1;min-width:0;padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-family:monospace;font-size:13px';
    return inp;
  }

  function renderRows(){
    listWrap.innerHTML = '';
    rows.forEach((row, idx)=>{
      if(row.deleted) return;
      const line = document.createElement('div');
      line.style.cssText = 'display:flex;gap:8px;align-items:center';
      const inp = mkCodeInput(row.code, 'Code barre bobine');
      inp.addEventListener('input', ()=>{ row.code = inp.value; });
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'btn btn-sm btn-ghost';
      del.title = 'Supprimer';
      del.style.padding = '8px 10px';
      del.innerHTML = '';
      del.appendChild(iconEl('trash',14));
      del.onclick = async ()=>{
        if(!(await prodConfirmer({title:'Supprimer la bobine',message:'Supprimer cette bobine du dossier ?',confirmLabel:'Supprimer',danger:true}))) return;
        row.deleted = true;
        renderRows();
      };
      line.append(inp, del);
      listWrap.appendChild(line);
    });
    newRows.forEach((row)=>{
      const line = document.createElement('div');
      line.style.cssText = 'display:flex;gap:8px;align-items:center';
      const inp = mkCodeInput(row.code, 'Nouveau code barre');
      inp.addEventListener('input', ()=>{ row.code = inp.value; });
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'btn btn-sm btn-ghost';
      del.title = 'Retirer';
      del.style.padding = '8px 10px';
      del.appendChild(iconEl('trash',14));
      del.onclick = ()=>{
        const i = newRows.indexOf(row);
        if(i>=0) newRows.splice(i,1);
        renderRows();
      };
      line.append(inp, del);
      listWrap.appendChild(line);
    });
    if(!rows.some(r=>!r.deleted) && !newRows.length){
      const empty = document.createElement('div');
      empty.style.cssText = 'font-size:12px;color:var(--muted);font-style:italic;padding:4px 0';
      empty.textContent = 'Aucune bobine — ajoutez-en une ci-dessous.';
      listWrap.appendChild(empty);
    }
  }
  renderRows();
  body.appendChild(listWrap);

  const addBtn = document.createElement('button');
  addBtn.type = 'button';
  addBtn.className = 'btn btn-sm btn-ghost';
  addBtn.style.justifySelf = 'start';
  addBtn.appendChild(iconEl('plus',14));
  addBtn.appendChild(document.createTextNode(' Ajouter une bobine'));
  addBtn.onclick = ()=>{ newRows.push({code:''}); renderRows(); };
  body.appendChild(addBtn);
  body.appendChild(fournWrap);

  const actions = document.createElement('div');
  actions.className = 'contact-modal-actions';
  const cancelBtn = document.createElement('button');
  cancelBtn.className = 'btn-ghost';
  cancelBtn.textContent = 'Annuler';
  cancelBtn.onclick = closeTracMatieresEditModal;
  const saveBtn = document.createElement('button');
  saveBtn.className = 'btn-sm';
  saveBtn.textContent = 'Enregistrer';
  saveBtn.onclick = async ()=>{
    const machineId = tracResolveMachineId(dos, matieres);

    const toDelete = rows.filter(r=>r.deleted && r.id).map(r=>r.id);
    const toPatch = rows.filter(r=>{
      if(r.deleted || !r.id) return false;
      const code = String(r.code||'').trim();
      if(!code) return false;
      return code !== String(r.origCode||'').trim();
    });
    const toAdd = [
      ...rows.filter(r=>!r.deleted && !r.id && (r.code||'').trim()).map(r=>(r.code||'').trim()),
      ...newRows.map(r=>(r.code||'').trim()).filter(Boolean),
    ];

    if(!toDelete.length && !toPatch.length && !toAdd.length){
      showToast('Aucune modification.','info');
      closeTracMatieresEditModal();
      return;
    }
    if(toAdd.length && !machineId){
      showToast('Machine du dossier introuvable — impossible d\'ajouter une bobine. Utilisez la saisie sur la machine ou renseignez la machine au planning.','danger');
      return;
    }

    const fid = fournSel.value ? Number(fournSel.value) : null;
    saveBtn.disabled = true;
    saveBtn.textContent = 'Enregistrement…';
    fournWrap.style.display = 'none';

    const postMatiere = async (code)=>{
      const body = {code_barre: code, no_dossier: ref, machine_id: machineId, tracabilite: true};
      if(fid) body.fournisseur_fsc_id = fid;
      try{
        await api('/api/fabrication/matieres', {
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body: JSON.stringify(body),
        });
      }catch(e){
        const msg = String((e && e.message) || '');
        if(msg.toLowerCase().includes('fournisseur requis')){
          fournWrap.style.display = 'block';
          showToast('Sélectionnez un fournisseur pour les codes non liés à une réception.','danger');
        }
        throw e;
      }
    };

    const patchMatiere = async (row)=>{
      const body = {code_barre: String(row.code||'').trim(), tracabilite: true};
      if(fid) body.fournisseur_fsc_id = fid;
      try{
        await api('/api/fabrication/matieres/'+row.id, {
          method:'PATCH',
          headers:{'Content-Type':'application/json'},
          body: JSON.stringify(body),
        });
      }catch(e){
        const msg = String((e && e.message) || '');
        if(msg.toLowerCase().includes('fournisseur requis')){
          fournWrap.style.display = 'block';
          showToast('Sélectionnez un fournisseur pour les codes non liés à une réception.','danger');
        }
        throw e;
      }
    };

    try{
      for(const id of toDelete){
        await api('/api/fabrication/matieres/'+id+'?tracabilite=1', {method:'DELETE'});
      }
      for(const row of toPatch){
        await patchMatiere(row);
      }
      for(const code of toAdd){
        await postMatiere(code);
      }
      closeTracMatieresEditModal();
      showToast('Bobines enregistrées.','success');
      await loadTracabiliteDossier(ref);
    }catch(e){
      if(!String((e&&e.message)||'').toLowerCase().includes('fournisseur requis')){
        showToast((e&&e.message)||'Enregistrement impossible.','danger');
      }
    }finally{
      saveBtn.disabled = false;
      saveBtn.textContent = 'Enregistrer';
    }
  };
  actions.append(cancelBtn, saveBtn);

  box.append(head, body, actions);
  overlay.appendChild(box);
  overlay.addEventListener('click', (e)=>{ if(e.target===overlay) closeTracMatieresEditModal(); });
  document.body.appendChild(overlay);
  requestAnimationFrame(()=>{
    const first = listWrap.querySelector('input');
    if(first) first.focus();
  });
}

function renderTracabiliteDossierDetail(){
  const d = S.traceabiliteDossier;

  const backBtn = h('button',{
    className:'btn btn-sm btn-ghost',
    style:{marginBottom:'12px'},
    onClick:()=>{ S.traceabiliteDossier=undefined; render(); }
  }, iconEl('arrow-left',14),' Retour');

  if(!d) return h('div',null, backBtn, h('div',{className:'card-empty'},'Chargement…'));
  if(d.error) return h('div',null, backBtn, h('div',{style:{color:'var(--danger)',padding:'20px'}},d.error));

  const dos = d.dossier||{};
  const matieres = d.matieres||[];
  const prod = d.production||[];
  const fscSyn = d.fsc_synthese || null;

  // Production summary
  const debutRow = prod.find(r=>r.operation_code==='01');
  const finRow   = prod.filter(r=>r.operation_code==='89').pop();
  const operateurs = [...new Set(prod.map(r=>r.operateur).filter(Boolean))];

  const metrageDebut = debutRow ? debutRow.metrage_prevu : null;
  const metrageFin   = finRow   ? finRow.metrage_reel : null;
  const metrageCalc  = (metrageDebut!=null&&metrageFin!=null) ? Math.max(0,metrageFin-metrageDebut) : null;
  const etiquettes   = finRow   ? finRow.quantite_traitee : null;

  // Le dossier vu du produit : ce qu'il fallait faire, et avec quoi. Le
  // detail ne montrait que le consomme ; sans le prevu, une bobine manquante
  // ne se distingue pas d'un poste qui n'en consomme pas.
  const ctx = d.contexte_produit || {};
  const metragePrevu = ctx.metrage;
  const metragePrevuTitre = metragePrevu!=null
    ? (ctx.metrage_source==='of' ? 'Métrage porté par l\'OF'
                                 : 'Métrage calculé depuis la fiche technique')
    : ((ctx.metrage_manque||[]).join(' · ') || 'Métrage indisponible');

  const infoGrid = h('div',{style:{display:'grid',gridTemplateColumns:'repeat(auto-fill,minmax(160px,1fr))',gap:'8px',margin:'12px 0'}},
    ...[
      {label:'Référence',  val:dos.reference||'—'},
      {label:'Client',     val:dos.client||'—'},
      {label:'Machine',    val:dos.machine_nom||dos.machine||'—'},
      {label:'Opérateur(s)', val:operateurs.join(', ')||'—'},
      {label:'Métrage dossier',
       val:metragePrevu!=null ? fN(Math.round(metragePrevu))+' m' : '—',
       title:metragePrevuTitre},
      {label:'Produit',
       val:ctx.produit_ref || ctx.produit_designation || dos.ref_produit || '—',
       sub:(ctx.produit_ref && ctx.produit_designation) ? ctx.produit_designation : ''},
      {label:'Format',     val:ctx.format||'—',
       sub:ctx.laize!=null ? 'laize '+fN(ctx.laize)+' mm' : ''},
      {label:'Métrage produit', val:metrageCalc!=null ? fN(metrageCalc)+' m' : '—',
       title:'Compteur fin − compteur début'},
      {label:'Étiquettes', val:etiquettes!=null ? fN(etiquettes) : '—'},
    ].map(item=>h('div',{style:{background:'var(--bg2)',borderRadius:'8px',padding:'10px 12px'},
                         title:item.title||''},
      h('div',{style:{fontSize:'10px',color:'var(--muted)',fontWeight:'700',textTransform:'uppercase',letterSpacing:'.4px',marginBottom:'3px'}},item.label),
      h('div',{style:{fontSize:'13px',fontWeight:'800',color:'var(--text)'}},item.val),
      item.sub ? h('div',{style:{fontSize:'11px',color:'var(--muted)',marginTop:'2px',
                                 whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'}},item.sub) : null
    ))
  );

  // Matieres necessaires — le prevu, lu sur la fiche technique du produit.
  // Chaque ligne dit d'ou vient son chiffre : une quantite non calculable
  // s'affiche comme telle plutot que de disparaitre, sinon la liste laisse
  // croire que le produit ne demande que ce qui a pu etre chiffre.
  const besoins = ctx.matieres || [];
  const besoinsBloc = besoins.length
    ? h('div',{style:{padding:'0 20px 16px'}},
        h('div',{style:{display:'flex',alignItems:'center',justifyContent:'space-between',
                        gap:'10px',marginBottom:'10px'}},
          h('div',{style:{fontWeight:'800',fontSize:'12px',color:'var(--text2)',
            textTransform:'uppercase',letterSpacing:'.4px',display:'flex',alignItems:'center',gap:'6px'}},
            iconEl('layers',12),' Matières nécessaires ('+besoins.length+')'
          ),
          h('span',{className:'badge',
                    title:'Calculé sur la fiche technique du produit et l\'OF'},
            'fiche technique')
        ),
        h('div',{style:{overflowX:'auto'}},
          h('table',{className:'table-std'},
            h('thead',null,h('tr',null,
              h('th',null,'Poste'),
              h('th',null,'Matière'),
              h('th',{style:{textAlign:'right'}},'Besoin')
            )),
            h('tbody',null,...besoins.map(b=>h('tr',null,
              h('td',null,h('span',{className:'badge'},b.kind_label||b.kind)),
              h('td',null,
                h('div',{style:{fontWeight:'700'}},b.libelle||'—'),
                b.matiere_ref
                  ? h('div',{style:{fontSize:'11px',color:'var(--muted)'}},
                      b.matiere_ref+(b.matiere_designation?' — '+b.matiere_designation:''))
                  : h('div',{style:{fontSize:'11px',color:'var(--warn)'},
                             title:'Cette matière de la fiche n\'est reliée à aucune référence du stock'},
                      'non reliée au stock'),
                b.laize_mm!=null
                  ? h('div',{style:{fontSize:'11px',color:'var(--muted)'}},'laize '+fN(b.laize_mm)+' mm')
                  : null
              ),
              h('td',{style:{textAlign:'right',whiteSpace:'nowrap',fontVariantNumeric:'tabular-nums'}},
                b.calculable
                  ? h('span',{style:{fontWeight:'800'}},
                      fN(Math.round(b.quantite*10)/10)+' '+(b.unite||''))
                  : h('span',{style:{color:'var(--muted)'},
                              title:(b.manque||[]).join(' · ')||'Calcul impossible'},
                      'non chiffré')
              )
            )))
          )
        )
      )
    : (d.contexte_produit
        ? h('div',{style:{padding:'0 20px 16px'}},
            h('div',{style:{fontWeight:'800',fontSize:'12px',color:'var(--text2)',
              textTransform:'uppercase',letterSpacing:'.4px',display:'flex',alignItems:'center',
              gap:'6px',marginBottom:'10px'}},
              iconEl('layers',12),' Matières nécessaires'
            ),
            h('div',{className:'card-empty',style:{padding:'14px'}},
              'Aucune fiche technique rapprochée de ce dossier — le besoin prévu ne peut pas être établi.')
          )
        : null);

  // Info prod du dossier — même objet que la colonne de la liste et que la
  // note exigée à la clôture. Éditable ici aussi : c'est souvent en regardant
  // le détail qu'on se souvient de ce qu'il fallait noter.
  const infoProdSrc = d.info_prod || null;
  const infoProdRef = {
    reference: dos.reference,
    info_prod: infoProdSrc ? infoProdSrc.texte : null,
    info_prod_par: infoProdSrc ? (infoProdSrc.updated_par || infoProdSrc.auteur) : null,
    info_prod_le: infoProdSrc ? (infoProdSrc.updated_at || infoProdSrc.created_at) : null,
  };
  const infoProdCard = h('div',{
    style:{background:'var(--bg2)',borderRadius:'8px',padding:'12px 14px',margin:'0 0 12px',
           border:'1px solid var(--border)',cursor:'text'},
    onClick:()=>openTracInfoProdModal(infoProdRef),
  },
    h('div',{style:{display:'flex',alignItems:'center',gap:'8px',marginBottom:'5px'}},
      h('span',{style:{fontSize:'10px',color:'var(--muted)',fontWeight:'700',
                       textTransform:'uppercase',letterSpacing:'.4px'}},'Info prod'),
      h('span',{style:{fontSize:'11px',color:'var(--accent)',fontWeight:'700'}},
        infoProdRef.info_prod ? 'Modifier' : 'Ajouter')
    ),
    infoProdRef.info_prod
      ? h('div',{style:{fontSize:'13px',lineHeight:'1.55',color:'var(--text)',whiteSpace:'pre-wrap'}},
          infoProdRef.info_prod)
      : h('div',{style:{fontSize:'12.5px',color:'var(--muted)',fontStyle:'italic'}},
          'Rien de noté sur ce dossier.'),
    (infoProdRef.info_prod && infoProdRef.info_prod_par)
      ? h('div',{style:{fontSize:'11px',color:'var(--muted)',marginTop:'6px'}},
          'par '+infoProdRef.info_prod_par)
      : null
  );

  // Matières table
  const dosRef = (dos.reference||'').trim();
  const matiereRows = matieres.map(m=>{
    const dt = m.scanned_at ? new Date(m.scanned_at) : null;
    const dateStr = libelleScanBobine(m, dt&&!isNaN(dt) ? dt.toLocaleDateString('fr-FR',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}) : '—');
    const claim = m.fsc_claim_label || m.fsc_type_claim || 'Non FSC';
    const conf = m.fsc_conforme;
    const confCell = conf === true
      ? h('span',{style:{color:'var(--success)',fontWeight:'800'}},'\u2713')
      : conf === false
        ? h('span',{style:{color:'var(--danger)',fontWeight:'800'}},'\u2717'+(m.fsc_warning?' (confirmé)':''))
        : h('span',{style:{color:'var(--muted)'}},'\u2014');
    // Deux portes vers la meme fenetre : la cellule fournisseur, parce que
    // c'est elle qu'on regarde quand on veut la corriger, et le crayon en bout
    // de ligne, parce qu'une cellule cliquable ne se devine pas.
    const ouvrir = ()=>tracOuvrirEditBobine(m, dosRef);
    const fournCell = h('button',{
      type:'button',
      className:'trac-four-btn',
      title:'Corriger cette bobine — fournisseur, code barre, commentaire',
      onClick:ouvrir,
    }, m.fournisseur||'—');
    return h('tr',null,
      h('td',null,h('span',{style:{fontFamily:'monospace',fontWeight:'700',color:'var(--accent)'}},m.code_barre)),
      h('td',null,m.machine_nom||'—'),
      h('td',null,m.operateur||'—'),
      h('td',null,fournCell),
      h('td',null,claim),
      h('td',null,confCell),
      h('td',null,dateStr),
      h('td',{style:{textAlign:'right',whiteSpace:'nowrap'}},
        h('button',{
          type:'button',
          className:'btn btn-sm btn-ghost',
          title:'Corriger cette bobine',
          'aria-label':'Corriger la bobine '+(m.code_barre||''),
          style:{padding:'6px 8px'},
          onClick:ouvrir,
        }, iconEl('pencil',13))
      )
    );
  });

  const motifsAbsence = (d.motifs_absence_matiere
    || (d.fsc_synthese && d.fsc_synthese.motif_absence_matiere
        ? [{motif: d.fsc_synthese.motif_absence_matiere}] : []) || []);
  const motifBloc = motifAbsenceMatiereBloc(motifsAbsence);

  const matiereTable = matieres.length
    ? h('table',{className:'table-std'},
        h('thead',null,h('tr',null,
          h('th',null,'Code barre'),
          h('th',null,'Machine'),
          h('th',null,'Opérateur'),
          h('th',null,'Fournisseur'),
          h('th',null,'Claim FSC'),
          h('th',null,'Statut FSC'),
          h('th',null,'Heure scan'),
          h('th',{style:{textAlign:'right'}},'')
        )),
        h('tbody',null,...matiereRows)
      )
    : h('div',{className:'card-empty',style:{padding:'16px'}},
        motifBloc ? 'Aucune bobine matière scannée — voir l\'explication ci-dessus.'
                  : 'Aucune bobine matière scannée pour ce dossier');

  const fscBanner = fscSyn ? (()=>{
    const sg = fscSyn.statut_global || 'non_applicable';
    const statutColor = sg === 'conforme' ? 'var(--success)'
      : sg === 'non_conforme' ? 'var(--danger)' : 'var(--muted)';
    const statutBg = sg === 'conforme' ? 'rgba(52,211,153,.12)'
      : sg === 'non_conforme' ? 'rgba(248,113,113,.12)' : 'rgba(148,163,184,.12)';
    let txt = 'Non applicable';
    if(sg === 'conforme'){
      txt = 'Conforme FSC — ' + (fscSyn.nb_bobines_fsc_conformes ?? 0) + '/' + (fscSyn.nb_bobines_total ?? 0) + ' bobine(s)';
    }else if(sg === 'non_conforme'){
      txt = 'Non conforme — ' + (fscSyn.nb_bobines_non_conformes ?? 0) + ' bobine(s) en écart';
    }else if(sg === 'en_attente'){
      txt = 'En attente — aucune bobine scannée';
    }else if((fscSyn.nb_bobines_total ?? 0) === 0){
      txt = 'Aucune bobine scannée';
    }
    return h('div',{style:{margin:'10px 0 0',padding:'10px 14px',borderRadius:'10px',
      background:statutBg,border:'1px solid '+statutColor,color:statutColor,fontWeight:'800',fontSize:'13px'}}, txt);
  })() : null;

  return h('div',null,
    backBtn,
    h('div',{className:'card'},
      h('div',{className:'card-header'},
        h('h3',null,dos.reference||'Dossier'),
        h('div',{style:{display:'flex',alignItems:'center',gap:'8px'}},
          h('span',{className:'badge badge-ok'},finRow?'Terminé':'En cours'),
          (dos.fsc_requis === 1 || dos.fsc_requis === true)
            ? h('button', {
                className: 'btn btn-sm',
                style: {
                  background: 'var(--accent-bg)', color: 'var(--accent)',
                  border: '1px solid var(--accent)', borderRadius: '6px',
                  fontSize: '12px', fontWeight: '700', padding: '4px 10px',
                  cursor: 'pointer',
                },
                onClick: async () => {
                  try {
                    const ref = dos.reference || '';
                    const data = await api('/api/fabrication/tracabilite/' + encodeURIComponent(ref));
                    if (!data) return;
                    openFscRapportModal(data, ref);
                  } catch(e) { showToast('Rapport FSC indisponible.', 'danger'); }
                }
              }, iconEl('file-text', 13), ' Rapport FSC')
            : null
        )
      ),
      infoGrid,
      infoProdCard,
      besoinsBloc,
      h('div',{style:{padding:'0 20px 16px'}},
        h('div',{style:{display:'flex',alignItems:'center',justifyContent:'space-between',gap:'10px',marginBottom:'10px'}},
          h('div',{style:{fontWeight:'800',fontSize:'12px',color:'var(--text2)',
            textTransform:'uppercase',letterSpacing:'.4px',display:'flex',alignItems:'center',gap:'6px'}},
            iconEl('box',12),' Bobines matières utilisées ('+matieres.length+')'
          ),
          h('button',{
            type:'button',
            className:'btn btn-sm btn-ghost',
            title:'Modifier les bobines',
            'aria-label':'Modifier les bobines',
            style:{display:'inline-flex',alignItems:'center',gap:'6px',flexShrink:0},
            onClick:()=>openTracMatieresEditModal(dos, matieres)
          }, iconEl('sliders',14), ' Modifier')
        ),
        fscBanner,
        motifBloc,
        bobinesNonRattacheesBloc(d.bobines_non_rattachees),
        h('div',{style:{overflowX:'auto'}}, matiereTable)
      )
    )
  );
}

  // ────────────────────────────────────────────────────────────────────
  // ÉTAPE 2j — Onglets Dossiers + Suivi + Rentabilité
  //
  // Code extrait littéralement de app/web/html.py :
  //   - createDos / updStatut : l. 7154-7155
  //   - renderDos : l. 10403-10419
  //   - loadComparaison / uploadDevis / saveDevis / linkDossiers / deleteDevis : l. 11792-11838
  //   - renderDevisForm / renderComparaison / renderLiaisonDossiers : l. 11840-11982
  //   - renderRentabilite : l. 11986-12404
  //   - renderSuivi : l. 12407-12555
  // ────────────────────────────────────────────────────────────────────

async function createDos(d){try{await api('/api/dossiers',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});toast('Dossier créé');loadDos();}catch(e){toast(e.message,'error');}}
async function updStatut(id,s){try{await api('/api/dossiers/'+id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({statut:s})});loadDos();}catch{}}

function renderDos(){
  const inputs={};
  const form=h('div',{className:'card',style:{padding:'20px'}},h('h3',{style:{fontSize:'14px',fontWeight:'600',marginBottom:'16px'}},'Nouveau dossier'),
    h('div',{className:'form-grid'},...Object.entries({reference:'Référence *',client:'Client',description:'Description',devis_montant:'Montant devis (€)'}).map(([k,l])=>{const i=h('input',{placeholder:l,type:k==='devis_montant'?'number':'text'});inputs[k]=i;return i;})),
    h('button',{className:'btn',onClick:()=>{if(!inputs.reference.value)return;createDos({reference:inputs.reference.value,client:inputs.client.value,description:inputs.description.value,devis_montant:parseFloat(inputs.devis_montant.value)||0});Object.values(inputs).forEach(i=>i.value='');}},'Créer')
  );
  const sC={devis:'var(--c4)',en_cours:'var(--c1)',termine:'var(--c3)',annule:'var(--c5)'};const sL={devis:'Devis',en_cours:'En cours',termine:'Terminé',annule:'Annulé'};
  const list=h('div',{className:'card'},h('div',{className:'card-header'},h('h3',null,'Dossiers ('+S.dossiers.length+')')),
    S.dossiers.length===0?h('div',{className:'card-empty'},'Aucun dossier'):
    h('div',null,...S.dossiers.map(d=>{
      const sel=h('select',null,...Object.entries(sL).map(([k,v])=>{const o=h('option',{value:k},v);if(k===d.statut)o.selected=true;return o;}));
      sel.addEventListener('change',e=>updStatut(d.id,e.target.value));
      return h('div',{className:'dossier-row'},h('div',null,h('div',{style:{display:'flex',gap:'8px',alignItems:'center',marginBottom:'4px'}},h('span',{style:{fontFamily:'monospace',fontWeight:'600',fontSize:'14px'}},d.reference),h('span',{style:{fontSize:'11px',padding:'2px 10px',borderRadius:'20px',fontWeight:'600',background:(sC[d.statut]||'var(--muted)')+'22',color:sC[d.statut]||'var(--muted)'}},sL[d.statut]||d.statut)),h('div',{style:{fontSize:'13px',color:'var(--text2)'}},[d.client,d.description].filter(Boolean).join(' — '))),h('div',{style:{display:'flex',gap:'12px',alignItems:'center'}},d.devis_montant>0?h('span',{style:{fontFamily:'monospace',fontSize:'14px',color:'var(--success)',fontWeight:'600'}},d.devis_montant.toLocaleString()+' €'):null,sel));
    }))
  );
  return h('div',null,form,list);
}

async function loadComparaison(devisId){
  const d=await api('/api/rentabilite/devis/'+devisId+'/comparaison');
  if(d)set({comparaison:d});
}

/* Formats acceptés au dépôt. Les commerciaux n'envoient pas tous un classeur :
   certains devis arrivent en PDF sorti de l'ERP, d'autres en photo d'un
   tirage papier. Le serveur les lit tous — refuser le format ici obligerait
   à ressaisir à la main ce qu'une machine sait lire. */
var DEVIS_ACCEPT='.xlsx,.xlsm,.xls,.pdf,.png,.jpg,.jpeg,.webp';

/* Lecture d'un devis — l'import ne fait que PROPOSER.
   Le serveur lit le fichier (parser à motifs, puis IA si un champ clé manque)
   et rend valeur + source + confiance pour chacun. Rien n'entre en base :
   l'écran de validation s'ouvre, et c'est l'utilisateur qui enregistre.
   `opts.rattachement` mémorise ce à quoi le devis devra être lié une fois
   validé — la ligne de planning ou le dossier depuis lequel on a déposé le
   fichier — pour que l'écran de validation ne fasse pas perdre ce contexte.
   `opts.forcerIa` redemande une lecture au modèle : le bouton « Relire avec
   l'IA », quand il manque un indicateur que le parser n'a pas su trouver. */
async function uploadDevis(file, opts){
  const o = opts || {};
  if(!file) return;
  try{
    set({devisLecture:true});
    const fd=new FormData();fd.append('file',file);
    const url='/api/rentabilite/devis/import'+(o.forcerIa?'?forcer_ia=1':'');
    const r=await api(url,{method:'POST',body:fd});
    if(!r||!r.preview){ set({devisLecture:false}); return toast('Devis illisible.','error'); }
    set({
      devisPreview:r,
      devisFichier:file,
      devisRattachement:(o.rattachement||S.devisRattachement||null),
      devisLecture:false,
      selDevis:null,
      comparaison:null
    });
    const manquants=(r.champs_cles_manquants||[]).length;
    if(manquants) toast(manquants+' indicateur(s) clé(s) non trouvé(s) — à compléter.','warn');
  }catch(e){ set({devisLecture:false}); toast(e.message,'error'); }
}

/* Enregistrement après validation humaine.
   `rattachement` est appliqué ici : lier le devis au dossier ou à la ligne de
   planning d'où il vient, plutôt que d'obliger à refaire le geste ensuite. */
async function saveDevis(body){
  try{
    // Le même écran sert à valider un devis qui arrive et à corriger un devis
    // déjà en base. La seule différence est le verbe : sans ça, chaque
    // correction créerait un doublon au lieu de rectifier.
    const edition = body.devis_id ? Number(body.devis_id) : null;
    let r;
    if(edition){
      await api('/api/rentabilite/devis/'+edition,{method:'PUT',
        headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      r={devis_id:edition};
    }else{
      r=await api('/api/rentabilite/devis',{method:'POST',
        headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    }
    if(!r||!r.devis_id)return;
    if(edition){
      toast('Devis corrigé.');
      set({devisPreview:null,devisFichier:null,devisRattachement:null,
           rentSubTab:'devis'});
      await loadDevis();
      ouvrirDevisModal(edition);
      return;
    }
    const rat=S.devisRattachement||null;
    if(rat&&rat.type==='dossier'&&rat.reference){
      await api('/api/rentabilite/devis/'+r.devis_id+'/dossiers',{method:'PUT',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({dossiers:[rat.reference]})}).catch(()=>{});
    }else if(rat&&rat.type==='planning'&&rat.entryId){
      // `saveLinks` vit dans le rendu de Rentabilité : on appelle la route
      // directement plutôt que de dépendre de sa portée.
      await api('/api/rentabilite/links/'+rat.entryId,{method:'PUT',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({devis_id:Number(r.devis_id),no_dossiers:(rat.dossiers||[])})}).catch(()=>{});
    }
    if(r.doublon){
      toast('Ce fichier était déjà enregistré — le devis existant a été conservé.','warn');
      set({devisPreview:null,devisFichier:null,devisRattachement:null,
           rentSubTab:'devis'});
      await loadDevis();
      ouvrirDevisModal(r.devis_id);
      return;
    }
    toast('Devis enregistré'+(rat&&rat.libelle?' et lié à '+rat.libelle:'')+'.');
    set({devisPreview:null,devisFichier:null,devisRattachement:null});
    await loadDevis();
    if(rat&&rat.type==='dossier'){ set({selDevis:r.devis_id}); await loadComparaison(r.devis_id); }
  }catch(e){toast(e.message,'error');}
}

async function linkDossiers(devisId, dossiers){
  try{
    await api('/api/rentabilite/devis/'+devisId+'/dossiers',{method:'PUT',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({dossiers})});
    toast('Dossiers liés');
    await loadDevis();
    await loadComparaison(devisId);
  }catch(e){toast(e.message,'error');}
}

async function deleteDevis(id){
  if(!(await prodConfirmer({title:'Supprimer le devis',message:'Supprimer ce devis ?',detail:'Cette action est définitive.',confirmLabel:'Supprimer',danger:true})))return;
  try{
    await api('/api/rentabilite/devis/'+id,{method:'DELETE'});
    toast('Devis supprimé');
    set({selDevis:null,comparaison:null});
    await loadDevis();
  }catch(e){toast(e.message,'error');}
}

/* ── Écran de validation d'un devis lu ────────────────────────────
   Le principe : une valeur lue par une machine ne vaut que si on peut la
   vérifier. Chaque champ affiche donc D'OÙ il vient — « Calculs!I2 », ou la
   page du PDF — et à quel point la lecture est sûre. L'utilisateur voit la
   cellule à ouvrir dans Excel s'il doute, corrige à la main, et c'est SA
   validation qui écrit en base.

   `resultat` est la réponse complète de /api/rentabilite/devis/import :
   { preview, champs, indicateurs, coherence, methode, modele, remarques }.
   L'ancien appel ne recevait que `preview` : ce paramètre reste toléré. */
function renderDevisForm(resultat){
  const R = (resultat && resultat.preview) ? resultat : {preview:resultat||{},champs:{},indicateurs:[],coherence:[]};
  const preview = R.preview || {};
  const champs = R.champs || {};
  const coherence = R.coherence || [];
  const indicateurs = Array.isArray(R.indicateurs) ? R.indicateurs : [];
  const inputs={};

  const LIB_METHODE={
    regex:'Lecture directe du classeur',
    ia:'Lecture par IA',
    mixte:'Classeur lu directement, complété par l\'IA',
    echec:'Aucune lecture automatique n\'a abouti',
    manuel:'Saisie manuelle'
  };
  const LIB_CONF={haute:'sûr',moyenne:'à vérifier',basse:'incertain'};
  // `fN2` vit dans le rendu de la comparaison : formateur local, même règle.
  const fmtNb=v=>v!=null?Number(v).toLocaleString('fr-FR',{maximumFractionDigits:2}):'—';

  /* Un champ = sa valeur éditable, sa provenance, sa confiance. La provenance
     est en monospace : c'est une référence de cellule, pas une phrase. */
  const mkField=(label,key,type,unite)=>{
    const meta=champs[key]||null;
    const val=preview[key];
    const i=h('input',{type,value:(val!=null&&val!=='')?String(val):''});
    inputs[key]=i;

    const bas=[];
    if(meta&&meta.source){
      bas.push(h('span',{className:'devis-source',title:'Emplacement lu dans le fichier'},meta.source));
    }
    if(meta&&meta.confiance){
      bas.push(h('span',{className:'devis-conf devis-conf-'+meta.confiance,
        title:'Confiance de lecture'},LIB_CONF[meta.confiance]||meta.confiance));
    }
    if(meta&&meta.origine==='ia'){
      bas.push(h('span',{className:'devis-conf devis-conf-ia',title:'Valeur proposée par le modèle'},'IA'));
    }
    if(meta&&meta.confirme_ia){
      bas.push(h('span',{className:'devis-conf devis-conf-ok',title:'Le modèle lit la même valeur au même endroit'},'confirmé'));
    }
    if(!meta){
      bas.push(h('span',{className:'devis-conf devis-conf-absent',title:'Aucune valeur trouvée dans le fichier'},'non trouvé'));
    }
    if(meta&&meta.commentaire){
      bas.push(h('span',{className:'devis-commentaire'},meta.commentaire));
    }

    return h('div',{className:'field-item'},
      h('label',null,label+(unite?' ('+unite+')':'')),
      i,
      bas.length?h('div',{className:'devis-meta'},...bas):null
    );
  };

  // Bandeau : ce qui a lu le fichier, et ce que ça a coûté d'arbitrages.
  const edition = R.devis_id ? Number(R.devis_id) : null;
  const entete=h('div',{className:'devis-entete'},
    h('div',null,
      h('h3',{style:{fontSize:'16px',fontWeight:'700',margin:'0 0 4px'}},
        edition ? 'Corriger le devis' : 'Valider le devis lu'),
      h('div',{style:{fontSize:'12px',color:'var(--text2)'}},
        preview.filename||'devis',
        ' — ',
        (LIB_METHODE[R.methode]||'Lecture automatique'),
        (R.modele?' · '+R.modele:'')
      )
    ),
    h('div',{style:{display:'flex',gap:'8px',alignItems:'center',flexWrap:'wrap'}},
      S.devisFichier?h('button',{className:'btn-sec',title:'Redemander une lecture au modèle pour compléter les champs manquants',
        onClick:()=>uploadDevis(S.devisFichier,{forcerIa:true})},'Relire avec l\'IA'):null
    )
  );

  /* Le même fichier est déjà en base. Déposer deux fois le même classeur est
     un geste banal — on l'a vu produire deux lignes identiques dans la
     bibliothèque. On prévient AVANT d'enregistrer, et on propose d'ouvrir
     celui qui existe plutôt que d'en créer un jumeau. */
  const dejaLa = R.doublon_de || null;
  const bandeauDoublon = dejaLa ? h('div',{className:'devis-alertes'},
    h('div',{className:'devis-alerte devis-alerte-avertissement'},
      iconEl('alert-triangle',13),
      h('span',null,' Ce fichier est déjà enregistré'
        + (dejaLa.client?(' pour « '+dejaLa.client+' »'):'')
        + (dejaLa.date_devis?(' du '+dejaLa.date_devis):'') + '. '),
      h('button',{type:'button',className:'btn-sec',style:{marginLeft:'8px'},
        onClick:()=>{
          set({devisPreview:null,devisFichier:null,devisRattachement:null,
               rentSubTab:'devis'});
          ouvrirDevisModal(dejaLa.id);
        }},
        'Ouvrir le devis existant')
    )
  ) : null;

  const remarques=(R.remarques||'').trim()
    ? h('div',{className:'devis-remarques'},h('strong',null,'Arbitrages : '),R.remarques)
    : null;

  /* Les alertes ne corrigent rien : elles montrent ce qui ne tient pas
     debout, pour que la valeur soit revue avant d'entrer en base. */
  const alertes=coherence.length
    ? h('div',{className:'devis-alertes'},
        ...coherence.map(a=>h('div',{className:'devis-alerte devis-alerte-'+(a.niveau||'info')},
          iconEl(a.niveau==='avertissement'?'alert-triangle':'alert-circle',13),
          h('span',null,' '+a.message)))
      )
    : null;

  const avertissements=(preview.parse_errors&&preview.parse_errors.length)
    ? h('div',{className:'devis-alertes'},
        ...preview.parse_errors.map(m=>h('div',{className:'devis-alerte devis-alerte-info'},
          iconEl('alert-circle',13),h('span',null,' '+m))))
    : null;

  // Les indicateurs hors socle : ce que le devis dit en plus, conservé tel
  // que le fichier l'écrit. Décochés, ils ne sont pas enregistrés.
  const indicCases=[];
  const blocIndicateurs=indicateurs.length
    ? h('div',{className:'form-section'},
        h('div',{className:'form-section-title'},'Autres indicateurs du devis ('+indicateurs.length+')'),
        h('div',{className:'devis-indicateurs'},
          ...indicateurs.map((ind,idx)=>{
            const cb=h('input',{type:'checkbox'});
            cb.checked=true;
            indicCases.push({cb,ind});
            const valeur=(ind.valeur_nombre!=null)?fmtNb(ind.valeur_nombre):(ind.valeur_texte||'—');
            return h('label',{className:'devis-indic'},
              cb,
              h('span',{className:'devis-indic-lib'},ind.libelle),
              h('span',{className:'devis-indic-val'},valeur+(ind.unite?' '+ind.unite:'')),
              ind.source?h('span',{className:'devis-source'},ind.source):null
            );
          })
        )
      )
    : null;

  return h('div',{className:'card',style:{padding:'24px'}},
    entete,
    bandeauDoublon,
    alertes,
    avertissements,
    remarques,

    h('div',{className:'form-section'},
      h('div',{className:'form-section-title'},'Informations générales'),
      h('div',{className:'field-row'},
        mkField('Client','client','text',''),
        mkField('Date du devis','date_devis','text','')),
      h('div',{className:'field-row three'},
        mkField('Format hauteur','format_h','number','mm'),
        mkField('Format laize','format_v','number','mm'),
        mkField('Laize production','laize','number','mm')
      ),
      h('div',{className:'field-row'},
        mkField('Nombre de couleurs','nb_couleurs','number',''),
        mkField('Gâche','gache','number','0,05 = 5 %')
      )
    ),

    h('div',{className:'form-section'},
      h('div',{className:'form-section-title'},'Ce qui a été devisé'),
      /* Le calage est devisé en deux postes. L'atelier, lui, n'en saisit
         qu'un : les changements de couleur et de cliché tombent dans la même
         catégorie « calage » que le montage de l'outil. La comparaison
         additionne donc les deux lignes ci-dessous. */
      h('div',{className:'field-row'},
        mkField('Temps de calage outil','temps_calage_mn','number','mn'),
        mkField('Métrage de calage outil','metrage_calage_ml','number','ml')
      ),
      h('div',{className:'field-row'},
        mkField('Temps de calage impression','temps_calage_impression_mn','number','mn'),
        mkField('Métrage de calage impression','metrage_calage_impression_ml','number','ml')
      ),
      h('div',{className:'field-row'},
        mkField('Temps de production','temps_production_mn','number','mn'),
        mkField('Métrage de production','metrage_production_ml','number','ml')
      ),
      h('div',{className:'field-row'},
        mkField('Vitesse devisée','vitesse_theorique','number','m/mn'),
        mkField('Quantité d\'étiquettes','qte_etiquettes','number','ex')
      )
    ),

    blocIndicateurs,

    h('div',{style:{display:'flex',gap:'10px',justifyContent:'flex-end',marginTop:'8px'}},
      h('button',{className:'btn-ghost',onClick:()=>set({devisPreview:null,devisFichier:null,devisRattachement:null})},'Annuler'),
      h('button',{className:'btn-sm',onClick:()=>{
        const body={};
        Object.entries(inputs).forEach(([k,el])=>{
          body[k]=el.type==='number'?(parseFloat(el.value)||0):el.value;
        });
        body.filename=preview.filename;
        if(edition) body.devis_id=edition;
        // La provenance suit la valeur : un champ corrigé à la main est
        // marqué comme tel, sinon la source affichée mentirait.
        const champsValides={};
        Object.keys(inputs).forEach(k=>{
          const meta=champs[k];
          const brut=inputs[k].type==='number'?(parseFloat(inputs[k].value)||0):inputs[k].value;
          const inchange=meta&&String(meta.valeur)===String(brut);
          champsValides[k]=inchange
            ? Object.assign({},meta,{valeur:brut})
            : {valeur:brut,source:'',confiance:'haute',origine:'manuel',
               libelle:(meta&&meta.libelle)||k,unite:(meta&&meta.unite)||''};
        });
        body.champs=champsValides;
        body.indicateurs=indicCases.filter(x=>x.cb.checked)
          .map(x=>Object.assign({origine:(R.methode==='regex'?'regex':'ia')},x.ind));
        body.coherence=coherence;
        body.extraction_methode=R.methode||'manuel';
        body.extraction_modele=R.modele||'';
        body.fichier_chemin=R.fichier_chemin||'';
        body.fichier_mime=R.fichier_mime||'';
        // L'empreinte du contenu : c'est elle qui empêche le doublon côté
        // serveur, même si l'avertissement a été ignoré.
        body.empreinte=R.empreinte||'';
        saveDevis(body);
      }}, edition ? 'Enregistrer les corrections' : 'Enregistrer le devis')
    )
  );
}

function renderComparaison(comp){
  if(!comp) return null;
  if(comp.message) return h('div',{className:'card-empty'},comp.message);

  const {theorique:th,reel:re,ecarts:ec,conclusion:co,devis:dv,dossiers}=comp;

  // Le calage devisé est la somme outil + impression : le libellé le dit,
  // sinon on cherche 600 mn dans une cellule qui en affiche 150.
  const calageDetail = (th && th.temps_calage_impression_mn)
    ? ' (outil + impression)' : '';
  const ROWS=[
    {label:'Temps calage'+calageDetail, unit:'mn',  key:'temps_calage_mn', invert:true},
    // Réel = compteur relevé en fin de calage ; « - » tant qu'il ne l'a pas été.
    {label:'Gâche de calage'+calageDetail, unit:'ml', key:'metrage_calage_ml', invert:true},
    {label:'Temps production', unit:'mn',  key:'temps_production_mn', invert:true},
    {label:'Métrage',          unit:'ml',  key:'metrage_ml'},
    {label:'Qté étiquettes',   unit:'ex',  key:'qte_etiquettes'},
    {label:'Vitesse',          unit:'m/mn',key:'vitesse'},
    {label:'Vitesse + calage', unit:'m/mn',key:'vitesse_avec_calage'},
  ];

  /* Ce qui rend la comparaison trompeuse, dit AVANT de la lire : une quantité
     produite très différente de celle devisée ne mesure plus une performance
     d'atelier mais l'écart entre deux commandes. */
  const avertissements=(comp.avertissements||[]).length
    ? h('div',{className:'devis-alertes',style:{marginBottom:'12px'}},
        ...comp.avertissements.map(a=>h('div',
          {className:'devis-alerte devis-alerte-'+(a.niveau||'info')},
          iconEl(a.niveau==='avertissement'?'alert-triangle':'alert-circle',13),
          h('span',null,' '+a.message))))
    : null;

  const fN2=v=>v!=null?Number(v).toLocaleString('fr-FR',{maximumFractionDigits:1}):'-';
  const ecartEl=(key,invert)=>{
    const v=ec[key];
    if(!v)return h('span',{className:'ecart-neu'},'—');
    const num=parseFloat(v);
    const good = invert ? num<0 : num>0;
    return h('span',{className:good?'ecart-pos':'ecart-neg'},v);
  };

  const colMap={success:'var(--success)',warn:'var(--warn)',danger:'var(--danger)'};
  const concl=h('div',{className:'conclusion-card',
    style:{borderColor:colMap[co.color]+'66',background:colMap[co.color]+'0D'}},
    h('div',null,
      h('div',{className:'conclusion-label',style:{color:colMap[co.color]}},co.label),
      h('div',{className:'conclusion-sub'},'Dossier'+(dossiers.length>1?'s':'')+' : '+dossiers.join(', '))
    )
  );

  const table=h('div',{style:{overflowX:'auto'}},
    h('table',{className:'compa-table'},
      h('thead',null,h('tr',null,
        h('th',null,'Indicateur'),
        h('th',null,'Unité'),
        h('th',null,'📋 Devis (théorique)'),
        h('th',null,'🏭 Réel'),
        h('th',null,'Écart'),
      )),
      h('tbody',null,...ROWS.map(row=>h('tr',null,
        h('td',{className:'compa-row-label'},row.label),
        h('td',{style:{color:'var(--muted)',fontSize:'11px'}},row.unit),
        h('td',{className:'compa-val-theo'},fN2(th[row.key])),
        h('td',{className:'compa-val-reel'},fN2(re[row.key])),
        h('td',null,ecartEl(row.key,row.invert||false)),
      )))
    )
  );

  return h('div',null,concl,
    avertissements,
    h('div',{className:'card'},
      h('div',{className:'card-header'},
        h('h3',null,'Comparaison Devis / Réel'),
        h('span',{style:{fontSize:'11px',color:'var(--muted)'}},(dv.client||'')+' — '+(dv.filename||''))
      ),
      table
    )
  );
}

function renderLiaisonDossiers(devisId, dossiersLies, allDossiers){
  let current=[...dossiersLies];
  const wrap=h('div',null);
  const refresh=()=>{
    wrap.innerHTML='';
    const chips=h('div',{style:{marginBottom:'8px'}},
      ...current.map(d=>h('span',{className:'dos-chip'},
        'Dos. '+d,
        h('button',{onClick:()=>{current=current.filter(x=>x!==d);refresh();}},'×')
      ))
    );
    const sel=h('select',null,
      h('option',{value:''},'+ Ajouter un dossier'),
      ...allDossiers.filter(d=>!current.includes(d)).map(d=>h('option',{value:d},'Dos. '+d))
    );
    sel.addEventListener('change',()=>{
      if(sel.value&&!current.includes(sel.value)){
        current.push(sel.value);sel.value='';refresh();
      }
    });
    const saveBtn=h('button',{className:'btn-sm',onClick:()=>linkDossiers(devisId,current)},'💾 Enregistrer les liaisons');
    wrap.appendChild(h('div',null,chips,h('div',{className:'dos-add-row'},sel,saveBtn)));
  };
  refresh();
  return wrap;
}

/* ══════════════════════════════════════════════════════════════════
   RENTABILITÉ — trois sous-onglets

   Le travail principal ici n'est pas de lire des chiffres, c'est de RELIER :
   un planning de plusieurs centaines de dossiers, dont presque aucun n'a
   encore son devis. L'écran est donc construit pour ce geste-là — file des
   dossiers à traiter, liaison, dossier suivant — et non comme un catalogue.

   Pilotage : la couverture (combien de dossiers ont leur devis) et les écarts
             des dossiers déjà comparables.
   Dossiers : la file de travail. Par défaut, ceux à qui il manque un devis.
   Devis    : la bibliothèque des devis importés, jusqu'ici invisible alors
             qu'elle existait en base.
   ══════════════════════════════════════════════════════════════════ */

/* Les liaisons, toutes d'un coup. Sans ce chargement groupé, on ne connaît
   l'état que des douze lignes affichées : ni compteur, ni filtre « il manque
   un devis » ne sont possibles sur une information qu'on n'a pas. */
async function loadRentLinks(){
  try{
    const d = await api('/api/rentabilite/links');
    if(!Array.isArray(d)) return;
    const map = {};
    /* `origine` et `valide_at` sont ce qui sépare l'orange du vert. Les
       laisser tomber ici ferait passer toute proposition du moteur pour une
       décision humaine — précisément l'erreur que la couleur existe pour
       éviter. Défaut « manuel » : une base d'avant la migration ne contient
       que des liaisons posées à la main. */
    d.forEach(l=>{ map[Number(l.planning_entry_id)] = {
      devis_id: l.devis_id||null, no_dossiers: l.no_dossiers||[],
      origine: l.origine||'manuel', valide_at: l.valide_at||null,
      motif: l.motif||'', score: l.score||null, valide_par: l.valide_par||null,
      // Les chiffres du devis rattaché, pour le survol d'un bloc. Repris tels
      // quels : ce sont ceux de la fiche devis, et les recalculer ici
      // produirait un troisième chiffre pour le même dossier.
      devis: l.devis||null }; });
    // Les entrées sans aucune liaison ne remontent pas de la base : on les
    // pose vides, sinon elles resteraient éternellement « en cours de
    // chargement » et le filtre les ignorerait.
    (S.rentList||[]).forEach(e=>{
      const id=Number(e.id);
      if(id && !map[id]) map[id]={devis_id:null,no_dossiers:[],
        origine:'manuel',valide_at:null,motif:'',score:null};
    });
    set({rentLinksById:map, rentLinksCharges:true});
    loadDevisATraiterCount();
  }catch(e){ toast(e.message,'error'); }
}

async function rentEnsureLinks(entryId){
  const mp = S.rentLinksById || {};
  if(mp[entryId]) return mp[entryId];
  const d = await api('/api/rentabilite/links/'+entryId);
  const entry = {devis_id:d.devis_id||null, no_dossiers:d.no_dossiers||[],
    origine:d.origine||'manuel', valide_at:d.valide_at||null,
    motif:d.motif||'', score:d.score||null};
  S.rentLinksById = {...(S.rentLinksById||{}), [entryId]:entry};
  return entry;
}

async function rentSaveLinks(entryId, devis_id, no_dossiers){
  await api('/api/rentabilite/links/'+entryId,{method:'PUT',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({devis_id,no_dossiers})});
  const mp = S.rentLinksById || {};
  // Enregistrer depuis l'écran, c'est décider : la liaison devient manuelle et
  // validée d'office, comme le fait le serveur. Garder l'ancienne origine
  // laisserait le bloc en orange alors que quelqu'un vient de trancher.
  set({rentLinksById:{...mp,[entryId]:{devis_id:devis_id||null,
    no_dossiers:no_dossiers||[], origine:'manuel',
    valide_at:new Date().toISOString(), motif:'', score:null}}});
  toast('Liaisons enregistrées');
}

/* Le palier de quantite retenu pour comparer.

   Un devis chiffre souvent deux series — 500 000 et 1 000 000 — et le
   classeur ne calcule les temps que pour l'une d'elles. Si le dossier porte
   l'autre, l'ecart affiche est faux d'un facteur deux sans qu'aucun chiffre
   soit inexact. On propose, on ne tranche pas : recaler tout seul changerait
   le verdict de rentabilite d'un dossier sans decision humaine. */
async function rentRetenirPalier(entryId, qte, rang){
  await api('/api/rentabilite/links/' + entryId + '/palier', {method:'POST',
    body: JSON.stringify({qte_retenue:qte, palier_rang:rang||null})});
  await rentLoadComparaison(entryId);
  toast('Comparaison recalée sur ' + Number(qte).toLocaleString('fr-FR') + ' ex.');
}

async function rentAnnulerPalier(entryId){
  await api('/api/rentabilite/links/' + entryId + '/palier', {method:'DELETE'});
  await rentLoadComparaison(entryId);
  toast('Retour aux temps du classeur.');
}

function rentBlocPalier(entryId, comp){
  if(!comp) return null;
  const nb = v => Number(v||0).toLocaleString('fr-FR');
  const retenu = comp.palier && comp.palier.valide_at ? comp.palier : null;

  if(retenu){
    const origine = (comp.devis_origine || {}).qte_etiquettes;
    return h('div',{className:'rent-palier is-retenu'},
      h('div',{className:'rent-palier-txt'},
        h('strong',null,'Comparé sur ' + nb(retenu.qte_retenue) + ' ex'),
        h('span',null, retenu.rang ? (' — palier ' + retenu.rang + ' du devis') : ' — quantité du dossier'),
        origine ? h('div',{className:'rent-palier-sous'},
          'Le classeur calculait ses temps pour ' + nb(origine) + ' ex. '
          + 'Production et métrage ont été ramenés à la série du dossier ; '
          + 'le calage, lui, ne dépend pas de la quantité.') : null),
      h('button',{type:'button',className:'btn-sec btn-sm',
        onClick:()=>rentAnnulerPalier(entryId)},'Revenir au classeur'));
  }

  const p = comp.proposition_palier;
  if(!p) return null;
  const signe = p.ecart_pct > 0 ? '+' : '';
  const autres = (p.paliers || []).filter(x => Math.abs(x.quantite - p.qte_of) > 0.5);

  return h('div',{className:'rent-palier'},
    h('div',{className:'rent-palier-txt'},
      h('strong',null,'La série du dossier ne correspond pas au devis'),
      h('div',{className:'rent-palier-sous'},
        'Le classeur calcule ses temps pour ' + nb(p.qte_devisee) + ' ex, '
        + "l'OF en lance " + nb(p.qte_of) + ' ex (' + signe + p.ecart_pct + ' %). '
        + (p.palier_exact
            ? ('Le devis chiffre justement ce palier' + (p.palier_rang ? ' (n° ' + p.palier_rang + ')' : '') + '.')
            : (p.palier_quantite
                ? ('Palier le plus proche : ' + nb(p.palier_quantite) + ' ex.')
                : 'Le devis ne propose pas d\'autre palier.'))
        + ' Tant que rien n\'est confirmé, la comparaison garde les temps du classeur.')),
    h('div',{className:'rent-palier-actions'},
      h('button',{type:'button',className:'btn-sm',
        onClick:()=>rentRetenirPalier(entryId, p.qte_of, p.palier_exact ? p.palier_rang : null)},
        'Comparer sur ' + nb(p.qte_of) + ' ex'),
      ...autres.slice(0, 3).map(x => h('button',{type:'button',className:'btn-sec btn-sm',
        onClick:()=>rentRetenirPalier(entryId, x.quantite, x.rang)},
        'Palier ' + x.rang + ' · ' + nb(x.quantite)))));
}

async function rentLoadComparaison(entryId){
  const d = await api('/api/rentabilite/planning/'+entryId+'/comparaison');
  const mp = S.rentCompById || {};
  set({rentCompById:{...mp,[entryId]:d}});
  return d;
}

async function rentSuggestNoDossiers(q){
  try{
    const qq=String(q||'').trim();
    if(!qq) return [];
    const d = await api('/api/rentabilite/no-dossiers?q='+encodeURIComponent(qq)+'&limit=12');
    return Array.isArray(d)?d:[];
  }catch(e){return [];}
}

/* Une searchbar qui déclenche un `render()` global perd le focus à chaque
   caractère : `render()` vide `#root` et le champ disparaît avec lui. Le
   scroll était restauré, pas le focus — d'où la saisie impossible signalée
   dans `frontend-comportement.md`. On rend la main au champ juste après le
   rendu, curseur compris. */
function rentSetGardeFocus(patch, inputId){
  const ae = document.activeElement;
  const snap = (ae && ae.id===inputId)
    ? {start:ae.selectionStart, end:ae.selectionEnd} : null;
  set(patch);
  if(!snap) return;
  requestAnimationFrame(()=>{
    const el=document.getElementById(inputId);
    if(!el) return;
    el.focus();
    try{ el.setSelectionRange(snap.start, snap.end); }catch(_){}
  });
}

function rentFmtFormat(e){
  const l=e.format_l!=null?String(e.format_l):'';
  const ht=e.format_h!=null?String(e.format_h):'';
  if(!l&&!ht) return '';
  return l+'×'+ht;
}

/* L'état d'un dossier au regard de la rentabilité. `null` = on ne sait pas
   encore (liaisons non chargées) — à ne jamais afficher comme « il manque ». */
function rentEtat(head, link){
  const statut = String(head.statut||'attente');
  const aDevis = link ? !!link.devis_id : null;
  const aProd  = link ? ((link.no_dossiers||[]).length>0) : null;
  // Machine retirée du suivi des devis (bascule du Pilotage) : ses dossiers
  // ne sont jamais « à lier » ni « à venir sans devis ».
  const suivi  = rentMachineSuivie(head);
  return {
    statut, termine: statut==='termine', aDevis, aProd,
    comparable: aDevis===true && aProd===true,
    aLier: suivi && statut==='termine' && aDevis===false,
    aConfirmer: rentEtatLien(link)==='orange',
    // Planifié après aujourd'hui, sans devis : à rattacher avant la machine.
    aVenir: suivi && aDevis===false && String(head.planned_start||'').slice(0,10) > rentISOJour(new Date()),
  };
}

function rentMachineSuivie(head){
  return Number(head && head.machine_suivi_devis != null ? head.machine_suivi_devis : 1) !== 0;
}

/* Regroupe les entrées de planning fractionnées : un dossier coupé en deux
   créneaux reste UN dossier à lier, pas deux. */
function rentGroupes(list){
  const groups = {};
  (list||[]).forEach(e=>{
    const gid = String(e.group_id||e.id);
    (groups[gid] = groups[gid] || []).push(e);
  });
  return Object.entries(groups).map(([group_id, entries])=>{
    entries.sort((a,b)=>Number(a.position||0)-Number(b.position||0));
    return {group_id, entries, head:entries[0]};
  });
}

function rentPastille(txt, etat, titre){
  // etat : 'ok' | 'manque' | 'attente'
  return h('span',{className:'rent-pastille rent-pastille-'+etat, title:titre||''}, txt);
}

// ── Aiguillage ───────────────────────────────────────────────────
function renderRentabilite(){
  // Un devis lu attend d'être validé : l'écran prend toute la place. Laisser
  // la liste derrière inviterait à cliquer ailleurs et à perdre la lecture.
  if(S.devisPreview) return renderDevisForm(S.devisPreview);

  const sub = S.rentSubTab || 'tableau';
  const subNav = h('div',{className:'nav-tabs',role:'tablist','aria-label':'Sous-onglets Rentabilité'},
    ...[
      {key:'tableau',  label:'Tableau de bord', icon:'bar-chart-2'},
      {key:'pilotage', label:'Pilotage', icon:'trending-up'},
      {key:'devis',    label:'Devis',    icon:'file'},
      {key:'dossiers', label:'Dossiers', icon:'layers'},
    ].map(t=>h('button',{
      type:'button', role:'tab',
      'aria-selected': sub===t.key ? 'true' : 'false',
      className:'nav-tab'+(sub===t.key?' active':''),
      onClick:()=>set({rentSubTab:t.key}),
    }, iconEl(t.icon,14), ' '+t.label,
      // Même compteur que la barre latérale : le bandeau qu'il annonce est
      // dans le Pilotage.
      (t.key==='pilotage' && isSuperAdmin(S.user) && Number(S.devisATraiterCount||0)>0)
        ? rentPastilleNav(Number(S.devisATraiterCount), Number(S.devisATraiterCount)+' dossiers à venir sans devis')
        : null))
  );

  const contenu = sub==='tableau'  ? renderRentTableau()
                : sub==='pilotage' ? renderRentPilotage()
                : sub==='devis'    ? renderRentDevis()
                :                    renderRentDossiers();
  return h('div',null, subNav, contenu);
}

// ── Sous-onglet Tableau de bord ──────────────────────────────────
/* Dessin et calcul hors de ce fichier (mysifa_rent_tableau.js, service
   rentabilite_reel.py). Le module garde ses données entre deux render() :
   reconstruire l'onglet ne relance pas le calcul. Les filtres vivent dans S
   (et donc dans l'adresse) ; un clic sur un dossier ouvre sa fenêtre du
   Pilotage, où se lit la fiche détaillée. */
function renderRentTableau(){
  const zone = h('div',{className:'rent-tableau'});
  if(!window.MySifaRentTableau){
    zone.appendChild(h('div',{className:'card-empty',style:{padding:'18px'}},'Tableau de bord indisponible — recharger la page.'));
    return zone;
  }
  window.MySifaRentTableau.monter(zone, {
    periode: S.rentTdbPeriode || 'ouvres7',
    machine: S.rentTdbMachine || '',
    grain: S.rentTdbGrain || 'jour',
    courbe: S.rentTdbCourbe || 'marge',
    progression: S.rentTdbProg || 'combine',
    surFiltre: patch => {
      const p = {};
      if(patch.periode !== undefined) p.rentTdbPeriode = patch.periode;
      if(patch.machine !== undefined) p.rentTdbMachine = patch.machine;
      if(patch.grain !== undefined) p.rentTdbGrain = patch.grain;
      if(patch.courbe !== undefined) p.rentTdbCourbe = patch.courbe;
      if(patch.progression !== undefined) p.rentTdbProg = patch.progression;
      set(p);
    },
    ouvrir: async entryId => {
      if(!S.rentLinksCharges) await loadRentLinks();
      ouvrirRattachementModal(Number(entryId));
    },
  });
  return zone;
}

// ── Sous-onglet Pilotage ─────────────────────────────────────────
/* UNE TIMELINE, PAS UN TABLEAU DE BORD.

   Le travail réel de cet écran n'est pas de lire des indicateurs, c'est de
   relier chaque dossier fabriqué à son devis. Un tableau de chiffres dit
   combien il en reste ; il ne dit pas LESQUELS, ni ne donne le geste pour les
   traiter. La timeline reprend la grammaire du planning de production — que
   tout le monde ici lit déjà — et remplace la couleur par dossier (un hachage
   d'identifiant, décoratif) par la seule couleur qui compte ici :

     rouge  = aucun devis rattaché
     orange = rattachement proposé par le moteur, personne ne l'a encore relu
     vert   = rattachement décidé ou confirmé par quelqu'un

   L'échelle horizontale n'est PAS celle du planning. Le planning positionne
   les blocs sur les heures ouvrées cumulées, en tenant compte des horaires de
   chaque journée, des samedis travaillés et des jours fériés — un calcul qui
   vit dans `planning_page.py`. Le réimplémenter ici donnerait deux écrans qui
   se contredisent d'une minute au premier jour férié oublié. On garde donc la
   lecture (semaines → jours → blocs) sans copier l'arithmétique : chaque jour
   ouvré occupe une colonne de largeur égale, et un bloc se place à l'heure
   qu'il occupe dans la journée. Cet écran n'est pas une source de vérité sur
   les durées, c'est un plan de pointage. */

// Amplitude affichée d'une journée. Bornes larges : au-delà, on écrête, ce qui
// pousse un bloc contre le bord de sa colonne plutôt que dans la suivante.
var RENT_H_DEB = 5;
var RENT_H_FIN = 21;
// Hauteur d'une ligne de blocs : 52 px de bloc + 10 px d'air entre deux
// lignes empilees. Les blocs se touchaient quand la piste en portait deux.
// 52 et non 36 depuis que le bloc porte une troisieme ligne (quantite et
// format) : le planning tient moins de semaines a l'ecran, mais l'essentiel
// se lit sans survol.
var RENT_LIGNE_H = 62;

function rentLundiDe(d){
  const x = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  // getDay() : 0 = dimanche. Le lundi de la semaine d'un dimanche est six
  // jours en arrière, pas le lendemain.
  const delta = (x.getDay() + 6) % 7;
  x.setDate(x.getDate() - delta);
  return x;
}

function rentAjouterJours(d, n){
  const x = new Date(d.getTime());
  x.setDate(x.getDate() + n);
  return x;
}

function rentISOJour(d){
  const p = n => String(n).padStart(2, '0');
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
}

function rentDateFR(d){
  const p = n => String(n).padStart(2, '0');
  return p(d.getDate()) + '/' + p(d.getMonth() + 1);
}

/* Trois écritures de date cohabitaient sur la liste des dossiers : le début
   de prod en 02/09/2026, la livraison tantôt en 2026-09-03 tantôt en texte
   libre (« A livrer le 03/04 »), saisi tel quel dans l'OF. Trois formats sur
   une même ligne, l'œil ne compare plus rien. Tout ce qui EST une date sort
   en JJ/MM/AA ; le reste est rendu tel quel, parce qu'inventer une date à
   partir d'une phrase serait pire que de la recopier. */
function rentJourCourt(v){
  const s = String(v == null ? '' : v).trim();
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if(m) return m[3] + '/' + m[2] + '/' + m[1].slice(2);
  const f = s.match(/^(\d{2})\/(\d{2})\/(\d{4})/);
  if(f) return f[1] + '/' + f[2] + '/' + f[3].slice(2);
  return s.replace(/^[AÀ]\s*livrer\s+le\s+/i, '');
}
/* La clé de tri d'une date : l'ISO quand c'en est une, vide sinon. Un texte
   libre ne se range pas dans un ordre chronologique — il part en fin de
   liste comme une date absente, au lieu de se glisser entre deux vraies. */
function rentCleJour(v){
  const s = String(v == null ? '' : v).trim();
  let m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if(m) return m[1] + m[2] + m[3];
  m = s.match(/^(\d{2})\/(\d{2})\/(\d{4})/);
  if(m) return m[3] + m[2] + m[1];
  return '';
}
/* 6.75 h n'est pas une durée d'atelier : personne ne dit « six virgule
   soixante-quinze heures ». */
function rentDureeTxt(v){
  const n = Number(v);
  if(!isFinite(n) || n <= 0) return '';
  const heures = Math.floor(n);
  const mn = Math.round((n - heures) * 60);
  if(mn === 0) return heures + ' h';
  if(heures === 0) return mn + ' mn';
  return heures + ' h ' + String(mn).padStart(2, '0');
}

/* Numéro de semaine ISO. La règle « jeudi » n'est pas un détail : sans elle,
   la semaine du 1er janvier porte un numéro faux une année sur deux, et
   l'entête ne correspond plus à ce que dit le planning. */
function rentNumSemaine(d){
  const x = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  x.setUTCDate(x.getUTCDate() + 4 - (x.getUTCDay() || 7));
  const jan1 = new Date(Date.UTC(x.getUTCFullYear(), 0, 1));
  return Math.ceil(((x - jan1) / 86400000 + 1) / 7);
}

function rentParseDate(v){
  if(!v) return null;
  // Les dates arrivent en ISO ('2026-09-07T05:00:00'). Safari refuse la
  // variante avec espace, d'où la normalisation avant `new Date`.
  const d = new Date(String(v).replace(' ', 'T'));
  return isNaN(d.getTime()) ? null : d;
}

/* Position continue d'un instant dans la semaine affichée, en « colonnes ».
   Un dimanche, ou une heure hors amplitude, se rabat sur la borne la plus
   proche : mieux vaut un bloc collé au bord du vendredi qu'un bloc invisible. */
function rentPosition(dt, jours){
  for(let i = 0; i < jours.length; i++){
    const debut = jours[i];
    const fin = rentAjouterJours(debut, 1);
    if(dt < debut) return i;
    if(dt < fin){
      const h = dt.getHours() + dt.getMinutes() / 60;
      const frac = (h - RENT_H_DEB) / (RENT_H_FIN - RENT_H_DEB);
      return i + Math.min(1, Math.max(0, frac));
    }
  }
  return jours.length;
}

/* Quantité, format, durée : mises en forme une fois pour toutes, parce que
   le bloc et le survol affichent les mêmes valeurs et ne doivent pas les
   écrire différemment. Une valeur absente rend '' et non « 0 » : sur un
   dossier sans OF, « 0 ex » serait un chiffre faux, pas une case vide. */
function rentQte(v){
  const n = Number(v);
  return (!v || !isFinite(n) || n <= 0) ? '' : n.toLocaleString('fr-FR') + ' ex';
}
function rentFormat(head){
  // Le format de l'OF est déjà écrit pour être lu (« 104 x 159.5 mm ») ;
  // celui du planning est numérique et sert de repli.
  const ofFmt = String(head.of_format || '').trim();
  if(ofFmt) return ofFmt;
  const l = Number(head.format_l), ht = Number(head.format_h);
  if(l > 0 && ht > 0){
    const net = x => String(Math.round(x * 100) / 100).replace('.', ',');
    return net(l) + ' x ' + net(ht) + ' mm';
  }
  return '';
}
function rentDuree(head){
  const d = Number(head.duree_heures);
  if(!isFinite(d) || d <= 0) return '';
  const heures = Math.floor(d);
  const min = Math.round((d - heures) * 60);
  return heures + ' h' + (min ? String(min).padStart(2, '0') : '');
}
function rentDateCourte(iso){
  const d = rentParseDate(iso);
  return d ? rentDateFR(d) : '';
}

/* ── Le survol d'un bloc ──────────────────────────────────────────────
   Un panneau, et non le `title` natif : celui-ci n'accepte que du texte
   brut, met une seconde à sortir et se fait couper par le navigateur au-delà
   de quelques lignes. Ici on veut quatre sections lisibles d'un coup d'œil.

   Un seul élément pour toute la page, réutilisé : un panneau par bloc, sur un
   planning de quelques centaines d'entrées, ferait autant de nœuds morts
   attachés au body. Il est construit avec `h()`, donc en nœuds texte — aucune
   donnée utilisateur n'est interpolée dans du HTML. */
var RENT_TIP = null;

function rentTipEl(){
  if(RENT_TIP && RENT_TIP.isConnected) return RENT_TIP;
  RENT_TIP = h('div',{className:'rent-tip'});
  document.body.appendChild(RENT_TIP);
  return RENT_TIP;
}

function rentTipSection(titre, paires){
  const lignes = paires.filter(p => p && p[1] !== '' && p[1] != null);
  if(!lignes.length) return null;
  return h('div',{className:'rent-tip-sec'},
    h('div',{className:'rent-tip-sec-t'}, titre),
    ...lignes.map(([k, v]) => h('div',{className:'rent-tip-l'},
      h('span',{className:'rent-tip-k'}, k),
      h('span',{className:'rent-tip-v'}, String(v)))));
}

/* L'écart de quantité entre le devis et ce qui est planifié. Le garde-fou
   retenu pour la rentabilité : au-delà de 10 %, les temps devisés ne valent
   plus comme référence, et le dire ici évite de conclure à une dérive
   d'atelier qui n'existe pas. */
function rentEcartQte(qteOf, qteDevis){
  const a = Number(qteOf), b = Number(qteDevis);
  if(!(a > 0) || !(b > 0)) return null;
  const pc = (a - b) / b * 100;
  if(Math.abs(pc) < 0.5) return {texte:'identique au devis', alerte:false};
  return {texte:(pc > 0 ? '+' : '') + pc.toFixed(0) + ' % vs devis',
          alerte:Math.abs(pc) > 10};
}

function rentTipContenu(head, lien, etat){
  const devis = (lien && lien.devis) || null;
  const ecart = devis ? rentEcartQte(head.of_qte_etiquettes, devis.qte) : null;
  // Libelles repris de la terminologie metier. Ecrits ici plutot que pris a
  // DOS_STATUTS, declare plus bas dans le fichier : `typeof` sur un `const`
  // pas encore evalue leve une ReferenceError au lieu de rendre 'undefined'.
  const STATUTS = {attente:'En attente', en_cours:'En cours', termine:'Terminé'};
  const statut = STATUTS[head.statut] || head.statut || '';
  const saisie = head.statut_reel === 'reellement_termine' ? 'saisie terminé'
    : (head.statut_reel === 'reellement_en_saisie' ? 'en saisie' : '');

  return h('div',{className:'rent-tip-in'},
    h('div',{className:'rent-tip-tete'},
      h('div',{className:'rent-tip-cli'}, head.client || '(client non renseigné)'),
      h('div',{className:'rent-tip-ref'}, head.reference || ''),
      h('div',{className:'rent-tip-etat rent-tip-etat-' + etat}, RENT_ETAT_LIB[etat])),
    rentTipSection('Produit', [
      ['Référence produit', head.ref_produit || ''],
      ['Format', rentFormat(head)],
      ['Laize', (Number(head.laize || head.of_laize) > 0
        ? Number(head.laize || head.of_laize) + ' mm' : '')],
      ['Matière', head.of_matiere || ''],
      ['Adhésif', head.of_adhesif || ''],
    ]),
    rentTipSection('Quantités', [
      ['Étiquettes', rentQte(head.of_qte_etiquettes)],
      ['Bobines', head.of_qte_bobines || ''],
      ['Métrage', (Number(head.of_metrage) > 0
        ? Number(head.of_metrage).toLocaleString('fr-FR') + ' m' : '')],
      ['Levées', head.of_nb_levees || ''],
      ['Conditionnement', head.of_conditionnement || ''],
      ['Cartons', head.of_nb_cartons || ''],
    ]),
    rentTipSection('Planning', [
      ['Début', rentDateCourte(head.planned_start)],
      ['Fin', rentDateCourte(head.planned_end)],
      ['Durée', rentDuree(head)],
      ['Statut', [statut, saisie].filter(Boolean).join(' · ')],
      ['Livraison', rentDateCourte(head.date_livraison)],
      ['Département', head.departement_livraison || ''],
      ['OF', head.numero_of || head.of_numero_of || ''],
    ]),
    devis ? rentTipSection('Devis', [
      ['Fichier', devis.fichier || ''],
      ['Vitesse théorique', (Number(devis.vitesse) > 0 ? devis.vitesse + ' m/min' : '')],
      ['Vitesse devisée', (Number(devis.vitesse_devis) > 0 ? devis.vitesse_devis + ' m/min' : '')],
      ['Calage devisé', (Number(devis.calage_mn) > 0
        ? Math.round(devis.calage_mn) + ' mn (outil + impression)' : '')],
      ['Quantité devisée', rentQte(devis.qte)],
    ]) : null,
    ecart ? h('div',{className:'rent-tip-ecart' + (ecart.alerte ? ' is-alerte' : '')},
      'Quantité planifiée : ' + ecart.texte
      + (ecart.alerte ? ' — au-delà de 10 %, les temps devisés ne sont plus une référence.' : ''))
      : null,
    h('div',{className:'rent-tip-pied'}, 'Cliquer pour ouvrir le rattachement'));
}

/* Placement : près du curseur, mais jamais hors de l'écran. Un panneau qui
   déborde à droite du dernier jour de la semaine serait illisible là même où
   il sert le plus. */
function rentTipPlacer(ev){
  const el = rentTipEl();
  const marge = 14;
  const r = el.getBoundingClientRect();
  let x = ev.clientX + marge;
  let y = ev.clientY + marge;
  if(x + r.width > window.innerWidth - 8) x = ev.clientX - r.width - marge;
  if(y + r.height > window.innerHeight - 8) y = Math.max(8, ev.clientY - r.height - marge);
  el.style.left = Math.max(8, x) + 'px';
  el.style.top = y + 'px';
}

function rentTipMontrer(ev, head, lien, etat){
  const el = rentTipEl();
  el.textContent = '';
  el.appendChild(rentTipContenu(head, lien, etat));
  el.classList.add('is-on');
  rentTipPlacer(ev);
}

function rentTipCacher(){
  if(RENT_TIP) RENT_TIP.classList.remove('is-on');
}

// Un re-render de la page laisserait sinon le panneau ouvert sur un bloc qui
// n'existe plus, et un scroll le ferait flotter loin de son bloc.
window.addEventListener('scroll', rentTipCacher, true);

/* L'état d'un rattachement, tel qu'il se voit. `link` absent (liaisons pas
   encore chargées) n'est pas « rouge » : afficher « rien n'est lié » pendant
   le chargement ferait croire à une régression. */
function rentEtatLien(link){
  if(!link) return 'inconnu';
  if(!link.devis_id) return 'rouge';
  if(String(link.origine || 'manuel') === 'auto' && !link.valide_at) return 'orange';
  return 'vert';
}

/* Le libellé d'un état, avec le cas du vert posé par le moteur : il doit se
   distinguer d'un vert relu par quelqu'un. */
function rentLibelleEtat(lien, etat){
  if(etat === 'vert' && lien && lien.valide_par === 'auto:identique')
    return 'Validé automatiquement — format, laize, client et matière identiques';
  return RENT_ETAT_LIB[etat];
}

var RENT_ETAT_LIB = {
  rouge:   'Aucun devis rattaché',
  orange:  'Rattachement proposé — à confirmer',
  vert:    'Rattaché et validé',
  inconnu: 'Chargement…',
};

/* Empile les blocs qui se chevauchent. Sur une machine les créneaux se
   suivent, mais un créneau retouché à la main peut mordre sur le suivant :
   sans empilement, le second passerait SOUS le premier et un dossier non lié
   deviendrait invisible — exactement ce que cet écran doit empêcher. */
function rentEmpiler(blocs){
  const lignes = [];
  /* Tolérance de recouvrement. Sans elle, deux créneaux qui se suivent à la
     minute près partent sur deux lignes : la largeur minimale imposée aux
     blocs très courts les fait mordre de quelques dixièmes de pour cent sur
     le suivant. La piste doublait de hauteur pour une collision qui n'existe
     pas. 0,35 % d'une semaine ≈ vingt minutes. */
  const TOL = 0.35;
  blocs.slice().sort((a, b) => a.gauche - b.gauche).forEach(b => {
    let i = 0;
    while(i < lignes.length && lignes[i] > b.gauche + TOL) i++;
    if(i === lignes.length) lignes.push(0);
    lignes[i] = b.gauche + b.largeur;
    b.ligne = i;
  });
  return Math.max(1, lignes.length);
}

async function rentLancerRapprochement(){
  try{
    const r = await api('/api/rentabilite/rapprochement', {method:'POST'});
    await loadRentLinks();
    if(!r.proposees){
      toast('Aucun rattachement assez sûr pour être proposé.', 'warn');
    }else{
      toast(r.proposees + ' rattachement' + (r.proposees > 1 ? 's proposés' : ' proposé')
            + ' — à confirmer (en orange).');
    }
  }catch(e){ toast(e.message, 'error'); }
}

/* Le rattachement se fait sans qu'on le demande : à l'ouverture de l'onglet,
   le moteur propose ce qu'il peut, et il ne reste qu'à confirmer ou corriger.
   Silencieux s'il n'a rien de neuf ; jamais bloquant — l'écran est déjà
   affiché quand il répond. */
async function rentRapprochementAuto(){
  if(S.rentAutoEnCours) return;
  S.rentAutoEnCours = true;
  try{
    const r = await api('/api/rentabilite/rapprochement', {method:'POST'});
    if(r && (r.nouvelles || r.retirees || r.validees)) await loadRentLinks();
    const aConfirmer = r ? Math.max(0, (r.nouvelles || 0) - (r.validees || 0)) : 0;
    const morceaux = [];
    if(r && r.validees) morceaux.push(r.validees + ' validé' + (r.validees > 1 ? 's' : ''));
    if(aConfirmer) morceaux.push(aConfirmer + ' à confirmer');
    if(morceaux.length) toast('Devis rattachés automatiquement : ' + morceaux.join(', ') + '.');
  }catch(_){ /* le bouton reste là pour relancer à la main */ }
  finally{ S.rentAutoEnCours = false; }
}

async function rentValiderLien(entryId){
  await api('/api/rentabilite/links/' + entryId + '/valider', {method:'POST'});
  await loadRentLinks();
  toast('Rattachement confirmé.');
}

async function rentRejeterLien(entryId){
  await api('/api/rentabilite/links/' + entryId, {method:'DELETE'});
  await loadRentLinks();
  toast('Rattachement retiré.');
}

/* Menu déroulant aux couleurs MySifa, à la place d'un <select> dont la liste
   ouverte est dessinée par le système (gris, sans arrondi). Clavier : flèches,
   Entrée, Échap. La liste est en position:fixed pour ne pas être rognée par
   une carte en overflow:hidden.

   `o` : {valeur, options:[{valeur, libelle}], onChange(valeur)} */
function rentMenuDeroulant(o){
  const options = o.options || [];
  const courante = options.find(x => x.valeur === o.valeur) || options[0] || {libelle:''};
  let actif = -1;
  const liste = h('div',{className:'rent-dd-liste', role:'listbox'});
  liste.hidden = true;
  const btn = h('button',{type:'button', className:'rent-dd-btn',
      'aria-haspopup':'listbox', 'aria-expanded':'false'},
    h('span',{className:'rent-dd-lib'}, courante.libelle), iconEl('chevron-down',14));
  const items = options.map((x, i) => h('button',{type:'button', role:'option',
      className:'rent-dd-item' + (x.valeur === courante.valeur ? ' is-sel' : ''),
      'aria-selected': String(x.valeur === courante.valeur),
      onMouseenter:() => marquer(i),
      onClick:e => { e.stopPropagation(); choisir(x); }}, x.libelle));
  liste.append(...items);
  const marquer = i => { actif = i; items.forEach((el, k) => el.classList.toggle('is-actif', k === i)); };
  const fermer = () => {
    if(liste.hidden) return;
    liste.hidden = true; btn.setAttribute('aria-expanded','false');
    document.removeEventListener('click', horsMenu, true);
    window.removeEventListener('scroll', fermer, true);
  };
  function horsMenu(e){ if(!racine.contains(e.target)) fermer(); }
  const ouvrir = () => {
    const r = btn.getBoundingClientRect();
    liste.style.top = (r.bottom + 4) + 'px';
    liste.style.left = r.left + 'px';
    liste.style.minWidth = r.width + 'px';
    liste.hidden = false; btn.setAttribute('aria-expanded','true');
    marquer(Math.max(0, options.indexOf(courante)));
    document.addEventListener('click', horsMenu, true);
    window.addEventListener('scroll', fermer, true);
  };
  const choisir = x => { fermer(); if(x.valeur !== courante.valeur) o.onChange(x.valeur); };
  btn.addEventListener('click', () => liste.hidden ? ouvrir() : fermer());
  btn.addEventListener('keydown', e => {
    if(liste.hidden){
      if(e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' '){ e.preventDefault(); ouvrir(); }
      return;
    }
    if(e.key === 'Escape'){ e.preventDefault(); fermer(); }
    else if(e.key === 'ArrowDown'){ e.preventDefault(); marquer(Math.min(options.length - 1, actif + 1)); }
    else if(e.key === 'ArrowUp'){ e.preventDefault(); marquer(Math.max(0, actif - 1)); }
    else if(e.key === 'Enter' || e.key === ' '){ e.preventDefault(); if(options[actif]) choisir(options[actif]); }
  });
  const racine = h('div',{className:'rent-dd'}, btn, liste);
  return racine;
}

/* Choisir le devis d'un dossier. Remplace le menu déroulant de sept cents
   devis, qu'on ne pouvait que faire défiler.

   Le champ vide montre ce que le moteur juge le plus plausible — format,
   laize, client, papier, colle, date — avec son motif. Taper filtre TOUS les
   devis (client, nom du fichier, date), toujours rangés par concordance avec
   le dossier : « roquette » sort d'abord les devis Roquette au bon format.
   Flèches, Entrée et Échap au clavier ; la liste est la seule chose
   reconstruite, jamais le champ (il garderait sinon le focus perdu).

   `o` : {entryId, devisId, onChange(devisId|null), placeholder} */
function rentSelecteurDevis(o){
  const devisList = S.devisList || [];
  let courant = o.devisId ? Number(o.devisId) : null;
  let items = [], actif = -1, jeton = 0, minuteur = null;

  const resume = h('div',{className:'rent-choix-courant'});
  const champ = h('input',{type:'text', className:'rent-input rent-choix-champ',
    autocomplete:'off', role:'combobox', 'aria-expanded':'false',
    placeholder: o.placeholder || 'Rechercher un devis (client, format, papier, date…)'});
  const liste = h('div',{className:'rent-choix-liste', role:'listbox'});
  liste.hidden = true;
  const racine = h('div',{className:'rent-choix'}, resume,
    h('div',{className:'rent-choix-saisie'}, iconEl('search',14), champ), liste);

  /* Une ligne, quatre repères : ce qui permet de reconnaître un devis d'un
     coup d'œil. Le nom de fichier et le détail du score restent au survol —
     affichés, ils noyaient la liste (retour du 15/10/2026). */
  const fmtQte = n => Number(n).toLocaleString('fr-FR');
  const fmtJour = d => { const t = String(d || '').slice(0,10).split('-');
    return t.length === 3 ? t[2] + '/' + t[1] + '/' + t[0] : ''; };
  const details = s => [
    (s.format_h && s.format_v) ? (s.format_v + '×' + s.format_h + ' mm') : null,
    s.qte_etiquettes ? fmtQte(s.qte_etiquettes) + ' ex' : null,
    s.ex_rouleau ? fmtQte(s.ex_rouleau) + ' ex/rlx' : null,
    s.papier || null,
    s.colle || null,
    s.date_devis ? fmtJour(s.date_devis) : null,
  ].filter(Boolean).join(' · ');

  const peindreResume = () => {
    resume.innerHTML = '';
    if(!courant){
      resume.append(h('span',{className:'rent-choix-vide'},'Aucun devis lié'));
      return;
    }
    const dv = devisList.find(d => Number(d.id) === courant) || {id:courant};
    resume.append(
      h('div',{className:'rent-choix-resume', title:dv.filename || ''},
        h('div',{className:'rent-choix-client'}, dv.client || ('Devis #' + courant)),
        h('div',{className:'rent-choix-details'}, details(dv))),
      h('button',{type:'button', className:'btn-sec rent-choix-voir', title:'Ouvrir la fiche du devis',
        onClick:()=>ouvrirDevisModal(courant)}, 'Voir'),
      h('button',{type:'button', className:'btn-sec', title:'Ne lier aucun devis',
        onClick:()=>choisir(null)}, 'Retirer'));
  };

  const fermer = () => {
    liste.hidden = true; actif = -1;
    champ.setAttribute('aria-expanded','false');
  };

  const peindreListe = (titre) => {
    liste.innerHTML = '';
    if(!items.length){
      const q = champ.value.trim();
      liste.append(h('div',{className:'rent-choix-rien'},
        q ? 'Aucun résultat pour « ' + q + ' »' : 'Aucun devis au format de ce dossier. Tape un client ou un nom de fichier.'));
    }else{
      if(titre) liste.append(h('div',{className:'rent-choix-titre'}, titre));
      items.forEach((s, i) => {
        const score = Math.round(Number(s.score) || 0);
        const ton = s.contradiction ? 'is-contraire' : (score >= 58 ? 'is-fort' : (score > 0 ? 'is-moyen' : 'is-nul'));
        liste.append(h('div',{
            className:'rent-choix-item' + (i === actif ? ' is-actif' : '')
              + (Number(s.devis_id) === courant ? ' is-lie' : '') + (s.rejete ? ' is-rejete' : ''),
            role:'option',
            // mousedown, pas click : le champ perdrait le focus avant le clic
            // et refermerait la liste sous le pointeur.
            onMousedown:e => { e.preventDefault(); choisir(Number(s.devis_id)); },
            onMouseenter:() => { actif = i; marquerActif(); }},
          h('div',{className:'rent-choix-tete'},
            h('span',{className:'rent-choix-client'}, s.client || '(client non lu)'),
            Number(s.devis_id) === courant ? h('span',{className:'rent-sug-lie'},'lié') : null,
            s.rejete ? h('span',{className:'rent-choix-rejete'},'rejeté') : null,
            h('span',{className:'rent-choix-score ' + ton,
              title: s.motif ? 'Concordance : ' + s.motif : 'Aucun critère en commun avec le dossier'},
              score ? score + ' %' : '—')),
          h('div',{className:'rent-choix-details', title:s.filename || ''}, details(s))));
      });
    }
    liste.hidden = false;
    champ.setAttribute('aria-expanded','true');
  };

  const marquerActif = () => {
    [...liste.querySelectorAll('.rent-choix-item')].forEach((el, i) => {
      el.classList.toggle('is-actif', i === actif);
      if(i === actif) el.scrollIntoView({block:'nearest'});
    });
  };

  const charger = async () => {
    const q = champ.value.trim();
    const t = ++jeton;
    let r = [];
    try{
      r = await api('/api/rentabilite/planning/' + o.entryId + '/devis-suggeres?limit='
        + (q ? 30 : 5) + (q ? '&q=' + encodeURIComponent(q) : ''));
    }catch(_){ r = []; }
    if(t !== jeton || document.activeElement !== champ) return;
    items = Array.isArray(r) ? r : [];
    actif = items.length ? 0 : -1;
    peindreListe(q ? null : 'Les plus plausibles pour ce dossier');
  };

  const choisir = (id) => {
    courant = id ? Number(id) : null;
    champ.value = '';
    fermer(); champ.blur();
    peindreResume();
    if(o.onChange) o.onChange(courant);
  };

  champ.addEventListener('focus', charger);
  champ.addEventListener('input', () => {
    clearTimeout(minuteur);
    minuteur = setTimeout(charger, 180);
  });
  champ.addEventListener('blur', () => setTimeout(fermer, 120));
  champ.addEventListener('keydown', e => {
    if(e.key === 'ArrowDown' || e.key === 'ArrowUp'){
      e.preventDefault();
      if(liste.hidden){ charger(); return; }
      if(!items.length) return;
      actif = (actif + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
      marquerActif();
    }else if(e.key === 'Enter'){
      e.preventDefault();
      if(!liste.hidden && items[actif]) choisir(Number(items[actif].devis_id));
    }else if(e.key === 'Escape'){
      e.stopPropagation();
      if(champ.value){ champ.value = ''; charger(); }
      else { fermer(); champ.blur(); }
    }
  });

  peindreResume();
  racine.valeur = () => courant;
  return racine;
}

/* Le dossier et son devis côte à côte : format, quantité, étiquettes par
   rouleau, matière, colle (demande du 24/11/2026). Une ligne qui diffère est
   marquée ; un côté inconnu n'est jamais un écart. Calcul serveur
   (`/caracteristiques`, service `rentabilite_caracteristiques.py`), dessin
   ici, réutilisé partout où un dossier et un devis se côtoient.
   `devisId` : un devis choisi mais pas encore enregistré (panneau Dossiers). */
function rentCaracTableau(r, avecDossier){
  const fmt = (l, v) => {
    if(v == null || v === '') return '—';
    if(typeof v === 'number') return v.toLocaleString('fr-FR') + (l.unite ? ' ' + l.unite : '');
    return String(v);
  };
  const zone = h('div',{className:'rent-carac' + (avecDossier ? '' : ' rent-carac-seul')});
  zone.append(h('div',{className:'rent-carac-ligne rent-carac-tete'},
    h('span',null,''), avecDossier ? h('span',null,'Dossier') : null, h('span',null,'Devis')));
  (r.lignes || []).forEach(l => {
    const devis = h('span',{className:'rent-carac-val'}, fmt(l, l.devis));
    if(l.note) devis.title = 'Quantité du devis : ' + l.note + ' de celle du dossier';
    if((l.cle === 'matiere' || l.cle === 'colle') && r.devis_fichier && l.devis)
      devis.title = 'Lu dans le nom du fichier : ' + r.devis_fichier;
    zone.append(h('div',{className:'rent-carac-ligne' + (l.ecart ? ' is-ecart' : ''),
        title: l.ecart ? l.libelle + ' : le dossier diffère du devis' : ''},
      h('span',{className:'rent-carac-lib'}, l.ecart ? h('span',{className:'rent-carac-diff'},'≠') : null, l.libelle),
      avecDossier ? h('span',{className:'rent-carac-val'}, fmt(l, l.dossier)) : null,
      devis));
  });
  return zone;
}

function rentCaracteristiques(entryId, devisId){
  const zone = h('div',null, h('div',{className:'rent-carac-attente'},'Lecture du dossier et du devis…'));
  api('/api/rentabilite/planning/' + entryId + '/caracteristiques'
      + (devisId ? '?devis_id=' + encodeURIComponent(devisId) : ''))
    .then(r => { zone.textContent = ''; zone.append(rentCaracTableau(r, true)); })
    .catch(() => {
      zone.textContent = '';
      zone.append(h('div',{className:'rent-carac-attente'},'Caractéristiques indisponibles.'));
    });
  return zone;
}

/* Fenêtre d'un devis seul : ses caractéristiques, puis le même tableau
   « Dossier / Devis » pour chaque dossier qui lui est rattaché. */
function rentCaracteristiquesDevis(devisId){
  const zone = h('div',{className:'rent-carac-devis'},
    h('div',{className:'rent-carac-attente'},'Lecture du devis…'));
  api('/api/rentabilite/devis/' + devisId + '/caracteristiques')
    .then(r => {
      zone.textContent = '';
      const dossiers = r.dossiers || [];
      if(!dossiers.length){
        zone.append(h('div',{className:'form-section-title'},'Caractéristiques'),
          rentCaracTableau(r, false));
        return;
      }
      zone.append(h('div',{className:'form-section-title'},
        dossiers.length > 1 ? 'Dossiers rattachés' : 'Dossier rattaché'));
      dossiers.forEach(d => {
        zone.append(h('div',{className:'rent-carac-dossier'},
          h('b',null, d.reference || ('Dossier ' + d.planning_entry_id)),
          h('span',null, [d.machine, d.valide ? null : 'proposé, à confirmer'].filter(Boolean).join(' · '))),
          rentCaracTableau(d, true));
      });
      if(r.total_dossiers > dossiers.length)
        zone.append(h('div',{className:'rent-carac-attente'},
          '+ ' + (r.total_dossiers - dossiers.length) + ' autre(s) dossier(s) rattaché(s).'));
    })
    .catch(() => {
      zone.textContent = '';
      zone.append(h('div',{className:'rent-carac-attente'},'Caractéristiques indisponibles.'));
    });
  return zone;
}

// ── Fenêtre de rattachement ──────────────────────────────────────
// `sansAdresse` : fermeture technique (relance, réouverture, Retour du
// navigateur, passage à la fiche complète) — voir url-etat.md.
function fermerRattachementModal(sansAdresse){
  const el=document.getElementById('rent-lier-modal');
  if(el) el.remove();
  if(!sansAdresse && el && S.urlModale && S.urlModale.cle==='rattachement'){
    S.urlModale=null; prodSyncUrl();
  }
}

/* Cliquer un bloc ouvre CE dossier, pas la liste filtrée sur lui. Le geste
   qu'on répète trois cents fois doit tenir en un aller-retour : voir, choisir,
   fermer. La fenêtre se reconstruit après chaque action plutôt que de tenter
   une mise à jour partielle — `render()` ne la connaît pas, elle vit dans
   `document.body` pour survivre au rafraîchissement de `#root`. */
/* `file` : les dossiers de la vue d'où l'on vient (la frise du Pilotage, la
   page de la liste), dans leur ordre d'affichage. Elle sert au bouton
   « Suivant », qui saute ce qui est déjà validé : on enchaîne les dossiers à
   traiter sans refermer la fenêtre (retour du 16/10/2026). */
async function ouvrirRattachementModal(entryId, file){
  fermerRattachementModal(true);
  if(Array.isArray(file)) S.rentFileLier = file.map(Number);
  const entree = (S.rentList || []).find(e => Number(e.id) === Number(entryId));
  if(!entree){ toast('Dossier introuvable.', 'error'); return; }
  S.urlModale={cle:'rattachement', id:entree.id}; prodSyncUrl();
  const lien = (S.rentLinksById || {})[Number(entryId)] || {devis_id:null, no_dossiers:[]};
  const etat = rentEtatLien(lien);

  const overlay = h('div',{id:'rent-lier-modal',className:'contact-modal-overlay','data-entree':String(entree.id)});
  overlay.addEventListener('click', e => { if(e.target === overlay) fermerRattachementModal(); });
  const surTouche = e => {
    if(e.key === 'Escape'){ fermerRattachementModal(); document.removeEventListener('keydown', surTouche); }
  };
  document.addEventListener('keydown', surTouche);

  const corps = h('div',{className:'contact-modal-body'},
    h('div',{className:'rent-lier-attente'}, 'Recherche des devis plausibles…'));

  const relancer = async () => { fermerRattachementModal(true); await ouvrirRattachementModal(entryId); };

  // Le suivant à traiter : après celui-ci dans la file, pas encore vert.
  const fileLier = S.rentFileLier || [];
  const rang = fileLier.indexOf(Number(entryId));
  const aTraiter = id => rentEtatLien((S.rentLinksById || {})[id] || {devis_id:null}) !== 'vert';
  const suivantId = rang >= 0 ? fileLier.slice(rang + 1).find(aTraiter) : undefined;
  const precedentId = rang > 0 ? fileLier[rang - 1] : undefined;
  const resteATraiter = rang >= 0 ? fileLier.slice(rang + 1).filter(aTraiter).length : 0;

  /* L'état et ce qu'on peut en faire tiennent sur UNE bande : Confirmer et
     Rejeter à droite du libellé. Posés dessous, ils collaient au bandeau et
     se lisaient comme une seconde rangée sans rapport (retour du 15/10/2026). */
  const actionsHaut = [];
  if(etat === 'orange'){
    actionsHaut.push(h('button',{type:'button',className:'btn-sm',onClick:async()=>{
      await rentValiderLien(entryId); await relancer();
    }}, iconEl('check-circle',13), ' Confirmer'));
    actionsHaut.push(h('button',{type:'button',className:'btn-danger',onClick:async()=>{
      await rentRejeterLien(entryId); await relancer();
    }}, 'Rejeter'));
  }else if(etat === 'vert'){
    actionsHaut.push(h('button',{type:'button',className:'btn-danger',onClick:async()=>{
      await rentRejeterLien(entryId); await relancer();
    }}, 'Détacher'));
  }
  const bandeau = h('div',{className:'rent-lier-etat rent-lier-etat-' + etat, title:lien.motif || ''},
    h('span',{className:'rent-point rent-point-' + etat}),
    h('span',{className:'rent-lier-etat-lib'}, rentLibelleEtat(lien, etat)),
    actionsHaut.length ? h('div',{className:'rent-lier-actions'}, ...actionsHaut) : null);

  const boite = h('div',{className:'contact-modal rent-lier-modal'},
    h('div',{className:'contact-modal-head'},
      h('div',null,
        h('h3',{style:{margin:'0 0 3px'}}, entree.client || '(client non renseigné)'),
        h('div',{className:'rent-lier-sous'},
          [entree.reference, entree.machine_nom, rentFmtFormat(entree) + ' mm']
            .filter(Boolean).join(' · '))
      ),
      h('button',{className:'contact-close-btn',title:'Fermer',onClick:()=>fermerRattachementModal()},'✕')
    ),
    bandeau,
    corps
  );
  boite.addEventListener('click', e => e.stopPropagation());
  overlay.appendChild(boite);
  document.body.appendChild(overlay);

  if(!document.getElementById('rent-lier-modal')) return; // fermée entre-temps

  const choisir = async (devisId) => {
    await rentSaveLinks(entryId, devisId, (lien.no_dossiers || []));
    await relancer();
  };

  /* Un seul champ : vide, il montre les candidats du moteur avec leur motif ;
     tapé, il cherche dans tous les devis, toujours rangés par concordance. */
  const selecteur = rentSelecteurDevis({entryId, devisId:lien.devis_id, onChange:choisir});

  corps.innerHTML = '';
  corps.appendChild(h('div',{className:'form-section-title'},'Devis'));
  corps.appendChild(selecteur);
  if(lien.devis_id) corps.appendChild(rentCaracteristiques(entryId));
  if(etat !== 'vert') requestAnimationFrame(() => selecteur.querySelector('input')?.focus());
  // Rattachement validé : la fiche rentabilité (devisé contre réel, en
  // fourchettes) se lit sous le devis. Calcul serveur, dessin dans
  // mysifa_rent_fiche.js — la fenêtre garde son adresse `rattachement`.
  if(etat === 'vert' && window.MySifaRentFiche){
    const zoneFiche = h('div',{className:'rent-fiche-zone'});
    corps.appendChild(zoneFiche);
    window.MySifaRentFiche.monter(zoneFiche, entryId);
  }
  corps.appendChild(h('div',{className:'rent-lier-pied'},
    precedentId !== undefined
      ? h('button',{type:'button',className:'btn-sec',title:'Dossier précédent',
          onClick:()=>ouvrirRattachementModal(precedentId)}, iconEl('arrow-left',13), ' Précédent')
      : null,
    h('span',{className:'rent-lier-pied-espace'}),
    h('button',{type:'button',className:'btn-sec',onClick:()=>{
      // On quitte la fenêtre POUR un autre endroit : pas de recul, sinon le
      // retour arrière ramènerait au Pilotage par-dessus ce set().
      fermerRattachementModal(true);
      S.urlModale=null;
      set({rentSubTab:'dossiers', rentSelEntryId:entree.id, rentFiltre:'tous'});
    }},'Fiche complète'),
    h('button',{type:'button',className:'btn-sec',onClick:()=>fermerRattachementModal()},'Fermer'),
    suivantId !== undefined
      ? h('button',{type:'button',className:'btn-sm',
          title: resteATraiter + ' dossier' + (resteATraiter > 1 ? 's' : '') + ' à traiter dans cette vue',
          onClick:()=>ouvrirRattachementModal(suivantId)},
          'Suivant (' + resteATraiter + ')', iconEl('arrow-right',13))
      : (fileLier.length ? h('span',{className:'rent-lier-fin'},'Plus rien à traiter dans cette vue') : null)
  ));
  // Flèche droite = suivant, flèche gauche = précédent, hors champ de saisie.
  // Un seul écouteur à la fois : la fenêtre se rouvre à chaque action, et
  // chaque ouverture remplace le précédent au lieu de s'y ajouter.
  if(S.rentSurFleche) document.removeEventListener('keydown', S.rentSurFleche);
  S.rentSurFleche = e => {
    if(!document.getElementById('rent-lier-modal')) return;
    if(e.target && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
    if(e.key === 'ArrowRight' && suivantId !== undefined){ e.preventDefault(); ouvrirRattachementModal(suivantId); }
    if(e.key === 'ArrowLeft' && precedentId !== undefined){ e.preventDefault(); ouvrirRattachementModal(precedentId); }
  };
  document.addEventListener('keydown', S.rentSurFleche);
}

// ── La timeline ──────────────────────────────────────────────────

function renderRentPilotage(){
  const groupes = rentGroupes(S.rentList || []);
  const liens = S.rentLinksById || {};
  const charges = !!S.rentLinksCharges;

  let termines = 0, avecDevis = 0, aConfirmer = 0, aLier = 0;
  const parMachine = {};
  groupes.forEach(g => {
    const head = g.head;
    const m = head.machine_nom || head.machine_code || '—';
    const suivi = rentMachineSuivie(head);
    parMachine[m] = parMachine[m] || {nom:m, id:head.machine_id, suivi, total:0, rouge:0, orange:0, vert:0,
      part:head.machine_part_vitesse_devis, partDefaut:Number(head.part_vitesse_devis_defaut) || 0.8};
    parMachine[m].total++;
    const etat = rentEtatLien(charges ? (liens[Number(head.id)] || {devis_id:null}) : null);
    if(etat !== 'inconnu') parMachine[m][etat]++;
    if(String(head.statut || '') === 'termine') termines++;
    if(etat === 'vert') avecDevis++;
    if(etat === 'orange') aConfirmer++;
    if(etat === 'rouge' && suivi) aLier++;
  });

  const machines = Object.values(parMachine).sort((a, b) => b.total - a.total);
  // Par défaut, la machine qui a le plus à lier : c'est par là qu'on commence.
  const machineDefaut = (machines.slice()
    .sort((a, b) => (b.suivi - a.suivi) || (b.rouge - a.rouge))[0] || {}).nom || '';
  const machineSel = S.rentPilotMachine || machineDefaut;
  const nbSemaines = Number(S.rentPilotSemaines || 2);
  const lundi = S.rentPilotLundi ? new Date(S.rentPilotLundi + 'T00:00:00')
                                 : rentLundiDe(new Date());

  const kpi = (val, lbl, cls) => h('div',{className:'rent-kpi' + (cls ? ' ' + cls : '')},
    h('div',{className:'rent-kpi-val'}, String(val)),
    h('div',{className:'rent-kpi-lbl'}, lbl));

  const tuiles = h('div',{className:'rent-kpis'},
    kpi(groupes.length, 'Dossiers au planning'),
    kpi(charges ? avecDevis : '…', 'Rattachés et validés', 'is-vert'),
    kpi(charges ? aConfirmer : '…', 'À confirmer', 'is-orange'),
    kpi(charges ? aLier : '…', 'Sans devis', 'is-rouge'),
    kpi(termines, 'Terminés')
  );

  /* Plus de bandeaux « devis à vérifier » / « dossiers à venir sans devis »
     sous les tuiles (retiré le 19/10/2026) : les filtres de l'onglet Devis et
     Dossiers, et la pastille du menu, portent déjà ces nombres. */

  // ── Barre de commande ──
  const selMachine = rentMenuDeroulant({
    valeur: machineSel,
    options: machines.map(m => ({valeur:m.nom, libelle:m.nom})),
    onChange: v => set({rentPilotMachine:v}),
  });

  /* Compter ou non la machine dans les devis à lier : sur une machine de
     finition, le nombre de dossiers sans devis n'intéresse personne. */
  const machineCourante = machines.find(m => m.nom === machineSel);
  const basculeSuivi = (machineCourante && machineCourante.id != null) ? (() => {
    const on = !!machineCourante.suivi;
    return h('button',{type:'button', className:'saisies-bascule' + (on ? ' on' : ''),
        'aria-pressed': on ? 'true' : 'false',
        title: on ? 'Les dossiers sans devis de ' + machineSel + ' sont comptés dans les devis à lier. Cliquer pour les retirer.'
                  : 'Les dossiers de ' + machineSel + ' ne sont pas comptés dans les devis à lier. Cliquer pour les compter.',
        onClick: async () => {
          try{
            await api('/api/rentabilite/machines/' + machineCourante.id + '/suivi-devis',
              {method:'PUT', body:JSON.stringify({suivi:!on})});
            (S.rentList || []).forEach(e => {
              if(Number(e.machine_id) === Number(machineCourante.id)) e.machine_suivi_devis = on ? 0 : 1;
            });
            toast(on ? machineSel + ' retirée des devis à lier.' : machineSel + ' comptée dans les devis à lier.');
            render();
            loadDevisATraiterCount();
          }catch(e){ toast(e.message || 'Réglage non enregistré.', 'error'); }
        }},
      h('span',{className:'saisies-bascule-piste'}, h('span',{className:'saisies-bascule-pastille'})),
      'Compter dans les devis à lier');
  })() : null;

  /* Part de la vitesse conducteur que vaut la vitesse du devis sur cette
     machine : la vitesse théorique comparée au réel est devis / part. Vide =
     la valeur par défaut. */
  const champPart = (machineCourante && machineCourante.id != null) ? (() => {
    const regle = machineCourante.part != null && machineCourante.part !== '';
    const pct = p => Math.round(Number(p) * 100);
    const enregistrer = async (input) => {
      const brut = String(input.value || '').trim().replace(',', '.');
      const part = brut === '' ? null : Number(brut) / 100;
      if(part !== null && !(part >= 0.3 && part <= 1)){
        toast('Part invalide — valeur entre 30 et 100 %.', 'error');
        input.value = regle ? String(pct(machineCourante.part)) : '';
        return;
      }
      try{
        await api('/api/rentabilite/machines/' + machineCourante.id + '/part-vitesse-devis',
          {method:'PUT', body:JSON.stringify({part})});
        (S.rentList || []).forEach(e => {
          if(Number(e.machine_id) === Number(machineCourante.id)) e.machine_part_vitesse_devis = part;
        });
        toast(part === null ? machineSel + ' : part par défaut (' + pct(machineCourante.partDefaut) + ' %).'
                            : machineSel + ' : devis à ' + pct(part) + ' % de la vitesse conducteur.');
        await loadRentLinks();
        render();
      }catch(e){ toast(e.message || 'Réglage non enregistré.', 'error'); }
    };
    return h('label',{className:'saisies-bascule' + (regle ? ' on' : ''),
        title:'Le devis vaut ce pourcentage de la vitesse réglée par le conducteur. '
             + 'Vitesse théorique = vitesse devis / part. Vide = ' + pct(machineCourante.partDefaut) + ' % par défaut.'},
      'Part du devis',
      h('input',{type:'number', min:'30', max:'100', step:'1', inputMode:'numeric',
        value: regle ? String(pct(machineCourante.part)) : '',
        placeholder: String(pct(machineCourante.partDefaut)),
        style:{width:'52px', padding:'2px 4px', border:'1px solid var(--border)', borderRadius:'6px',
               background:'var(--card)', color:'var(--text)', font:'inherit', textAlign:'right'},
        onClick: e => e.stopPropagation(),
        onKeyDown: e => { if(e.key === 'Enter') e.target.blur(); },
        onChange: e => enregistrer(e.target)}),
      '%');
  })() : null;

  const horizons = h('div',{className:'rent-filtres'},
    ...[{n:1,l:'Semaine'},{n:2,l:'2 semaines'},{n:4,l:'4 semaines'}].map(o =>
      h('button',{type:'button',
        className:'rent-filtre' + (nbSemaines === o.n ? ' is-active' : ''),
        onClick:()=>set({rentPilotSemaines:o.n})}, o.l)));

  const allerA = d => set({rentPilotLundi: rentISOJour(rentLundiDe(d))});
  const nav = h('div',{className:'rent-nav-sem'},
    h('button',{type:'button',className:'btn-sec',title:'Semaines précédentes',
      onClick:()=>allerA(rentAjouterJours(lundi, -7 * nbSemaines))}, iconEl('arrow-left',13)),
    h('button',{type:'button',className:'btn-sec',
      onClick:()=>allerA(new Date())},'actuelle'),
    h('button',{type:'button',className:'btn-sec',title:'Semaines suivantes',
      onClick:()=>allerA(rentAjouterJours(lundi, 7 * nbSemaines))}, iconEl('arrow-right',13))
  );

  const btnMoteur = h('button',{type:'button',className:'btn-sm',
    disabled:!charges || !(S.devisList || []).length,
    title:'Le rattachement tourne tout seul à l\'ouverture de l\'onglet. Relancer '
        + 'après un import : format, laize, client, papier, colle et date doivent '
        + 'concorder, seuls les cas nets sont proposés.',
    onClick:rentLancerRapprochement},
    iconEl('shield-check',13), ' Relancer le rattachement');

  /* Recherche, comme dans le planning : on n'enlève rien de la timeline, on
     éteint ce qui ne correspond pas. Masquer les autres blocs ferait perdre le
     contexte — c'est précisément la place d'un dossier dans la semaine qui
     aide à le reconnaître.

     Une différence avec le planning : la recherche porte sur TOUTES les
     machines, pas seulement celle affichée. Chercher « ROQUETTE » depuis
     Cohésio 1 alors que le dossier tourne sur DSI répondrait « rien », ce qui
     est faux ; ici on le dit et on propose d'y aller. */
  const q = String(S.rentPilotQuery || '').trim().toLowerCase();
  const correspond = g => {
    if(!q) return true;
    const t = [g.head.client, g.head.reference, g.head.numero_of, g.head.ref_produit,
               g.head.description, g.head.dos_rvgi]
      .map(x => String(x || '').toLowerCase()).join(' ');
    return t.indexOf(q) >= 0;
  };

  const recherche = h('input',{type:'text', id:'rent-pilot-q', className:'rent-input',
    placeholder:'Rechercher un dossier (client, OF, référence)…',
    value:S.rentPilotQuery || '', style:{flex:'1',minWidth:'200px'}});
  // `render()` vide #root : sans cette garde, le champ perdrait le focus à
  // chaque caractère (règle de frontend-comportement.md).
  recherche.addEventListener('input', () =>
    rentSetGardeFocus({rentPilotQuery:recherche.value}, 'rent-pilot-q'));

  const legende = h('div',{className:'rent-legende'},
    ...[['vert','Rattaché et validé'],['orange','Proposé, à confirmer'],['rouge','Sans devis']]
      .map(([k, l]) => h('span',{className:'rent-legende-i'},
        h('span',{className:'rent-point rent-point-' + k}), l)));

  // ── Les blocs, semaine par semaine ──
  const dansMachine = groupes.filter(g =>
    (g.head.machine_nom || g.head.machine_code || '—') === machineSel);

  const semaines = [];
  let placesTotal = 0;
  const fileVue = [];
  let trouvesVisibles = 0;
  for(let s = 0; s < nbSemaines; s++){
    const debutSem = rentAjouterJours(lundi, 7 * s);
    const finSem = rentAjouterJours(debutSem, 7);

    // Le samedi n'apparaît que s'il porte quelque chose : une colonne vide
    // chaque semaine rétrécirait les cinq autres pour rien.
    const candidats = dansMachine.map(g => {
      const deb = rentParseDate(g.head.planned_start);
      const fin = rentParseDate(g.head.planned_end) || (deb ? rentAjouterJours(deb, 0) : null);
      return {g, deb, fin: (fin && deb && fin > deb) ? fin : (deb ? new Date(deb.getTime() + 3600000) : null)};
    }).filter(x => x.deb && x.fin && x.fin > debutSem && x.deb < finSem);

    let nbJours = 5;
    candidats.forEach(x => {
      [x.deb, x.fin].forEach(d => {
        if(d >= debutSem && d < finSem){
          const idx = Math.floor((d - debutSem) / 86400000);
          if(idx >= 5) nbJours = Math.max(nbJours, Math.min(7, idx + 1));
        }
      });
    });
    const jours = Array.from({length:nbJours}, (_, i) => rentAjouterJours(debutSem, i));

    const blocs = candidats.map(x => {
      const deb = x.deb < debutSem ? debutSem : x.deb;
      const fin = x.fin > finSem ? finSem : x.fin;
      const g0 = rentPosition(deb, jours);
      const g1 = rentPosition(fin, jours);
      const gauche = (g0 / jours.length) * 100;
      const largeur = Math.max(0.6, ((g1 - g0) / jours.length) * 100);
      return {g:x.g, gauche, largeur, ligne:0};
    }).filter(b => b.gauche < 100);
    placesTotal += blocs.length;
    blocs.slice().sort((a, b) => a.gauche - b.gauche || a.ligne - b.ligne)
      .forEach(b => { const id = Number(b.g.head.id); if(fileVue.indexOf(id) < 0) fileVue.push(id); });

    const nbLignes = rentEmpiler(blocs);
    const aujourdhui = new Date();

    const entetes = h('div',{className:'rent-tl-jours'},
      ...jours.map(j => {
        const estAuj = rentISOJour(j) === rentISOJour(aujourdhui);
        return h('div',{className:'rent-tl-jour' + (estAuj ? ' is-auj' : '')},
          h('span',{className:'rent-tl-jour-nom'},
            ['Lun','Mar','Mer','Jeu','Ven','Sam','Dim'][(j.getDay() + 6) % 7]),
          h('span',{className:'rent-tl-jour-date'}, rentDateFR(j)));
      }));

    const fonds = jours.map((j, i) => h('div',{
      className:'rent-tl-fond' + (i % 2 ? ' is-pair' : '')
        + (rentISOJour(j) === rentISOJour(aujourdhui) ? ' is-auj' : ''),
      style:{left:(i / jours.length * 100) + '%', width:(100 / jours.length) + '%'}}));

    const piste = h('div',{className:'rent-tl-piste',
      style:{height:(nbLignes * RENT_LIGNE_H + 12) + 'px'}},
      ...fonds,
      ...blocs.map(b => {
        const head = b.g.head;
        const etat = rentEtatLien(charges ? (liens[Number(head.id)] || {devis_id:null}) : null);
        const etroit = b.largeur < 7;
        const vu = correspond(b.g);
        if(q && vu) trouvesVisibles++;
        return h('div',{
          className:'rent-tl-bloc rent-tl-bloc-' + etat + (etroit ? ' is-etroit' : '')
            + (q ? (vu ? ' is-match' : ' is-hors') : ''),
          style:{left:b.gauche + '%', width:b.largeur + '%',
                 top:(b.ligne * RENT_LIGNE_H + 6) + 'px'},
          onMouseEnter:(ev)=>rentTipMontrer(ev, head, (charges ? liens[Number(head.id)] : null), etat),
          onMouseMove:rentTipPlacer,
          onMouseLeave:rentTipCacher,
          onClick:()=>{ rentTipCacher(); ouvrirRattachementModal(head.id, fileVue); }},
          h('span',{className:'rent-tl-bloc-cli'}, head.client || '(client ?)'),
          etroit ? null : h('span',{className:'rent-tl-bloc-ref'}, head.reference || ''),
          etroit ? null : h('span',{className:'rent-tl-bloc-meta'},
            [rentQte(head.of_qte_etiquettes), rentFormat(head)].filter(Boolean).join(' · '))
        );
      })
    );

    semaines.push(h('div',{className:'rent-tl-semaine'},
      h('div',{className:'rent-tl-entete'},
        'S' + rentNumSemaine(debutSem) + ' — ' + rentDateFR(debutSem)
        + ' au ' + rentDateFR(rentAjouterJours(debutSem, jours.length - 1))),
      entetes,
      blocs.length ? piste
        : h('div',{className:'rent-tl-piste rent-tl-vide'}, ...fonds,
            h('span',{className:'rent-tl-vide-txt'},'Rien de planifié cette semaine'))
    ));
  }

  /* Ce que la recherche a trouvé AILLEURS. Une recherche qui n'éclaire rien à
     l'écran doit dire pourquoi : mauvaise semaine, ou mauvaise machine. Sans
     ça, l'utilisateur conclut que le dossier n'existe pas. */
  let bandeau = null;
  if(q){
    const tous = groupes.filter(correspond);
    const parMach = {};
    tous.forEach(g => {
      const m = g.head.machine_nom || g.head.machine_code || '—';
      parMach[m] = (parMach[m] || 0) + 1;
    });
    const premier = tous
      .map(g => ({g, d:rentParseDate(g.head.planned_start)}))
      .filter(x => x.d).sort((a, b) => a.d - b.d)[0];
    const ailleurs = Object.entries(parMach)
      .filter(([m]) => m !== machineSel).sort((a, b) => b[1] - a[1]);

    bandeau = h('div',{className:'rent-tl-recherche'},
      h('span',null, !tous.length
        ? 'Aucun dossier ne correspond à « ' + q +' ».'
        : (tous.length + ' dossier' + (tous.length > 1 ? 's' : '')
           + ' trouvé' + (tous.length > 1 ? 's' : '') + ' — '
           + trouvesVisibles + ' à l\'écran')),
      ...ailleurs.slice(0, 3).map(([m, n]) =>
        h('button',{type:'button',className:'btn-sec',
          title:'Afficher ' + m,
          onClick:()=>set({rentPilotMachine:m})}, m + ' (' + n + ')')),
      (premier && !trouvesVisibles)
        ? h('button',{type:'button',className:'btn-sm',onClick:()=>set({
            rentPilotMachine:(premier.g.head.machine_nom || premier.g.head.machine_code || machineSel),
            rentPilotLundi:rentISOJour(rentLundiDe(premier.d))})},
            'Aller au premier (' + rentDateFR(premier.d) + ')')
        : null,
      h('button',{type:'button',className:'btn-sec',
        onClick:()=>set({rentPilotQuery:''})}, 'Effacer')
    );
  }

  /* Deux rangees voulues plutot qu'un repli subi. Mise dans la meme rangee que
     le reste, la recherche poussait la navigation a la ligne et la barre se
     cassait en trois etages selon la largeur de la fenetre. */
  const timeline = h('div',{className:'card'},
    h('div',{className:'card-header rent-tl-barre'},
      h('div',{style:{display:'flex',gap:'10px',alignItems:'center',flexWrap:'wrap'}},
        selMachine, basculeSuivi, champPart, horizons),
      h('div',{style:{display:'flex',gap:'10px',alignItems:'center',flexWrap:'wrap'}},
        nav, btnMoteur)
    ),
    h('div',{className:'rent-tl-champ'}, iconEl('search',14), recherche),
    bandeau,
    legende,
    h('div',{className:'rent-tl'}, ...semaines),
    (charges && !placesTotal)
      ? h('div',{className:'card-empty'},
          'Aucun dossier sur ' + (machineSel || 'cette machine') + ' pendant cette période. '
          + 'Change de semaine ou de machine.')
      : null
  );

  // Répartition du reste à faire : là on décide par quoi commencer.
  const resteAFaire = (charges && machines.length) ? h('div',{className:'card'},
    h('div',{className:'card-header'}, h('h3',null,'Reste à lier, par machine')),
    h('div',{style:{padding:'4px 18px 14px'}},
      ...machines.filter(m => m.rouge && m.suivi).sort((a, b) => b.rouge - a.rouge).map(m => {
        const pct = aLier ? Math.round(m.rouge / aLier * 100) : 0;
        return h('button',{type:'button',className:'rent-machine-ligne'
            + (m.nom === machineSel ? ' is-active' : ''),
          title:'Voir ' + m.nom + ' sur la timeline',
          onClick:()=>set({rentPilotMachine:m.nom})},
          h('span',{className:'rent-machine-nom'}, m.nom),
          h('span',{className:'rent-machine-jauge'}, h('span',{style:{width:pct + '%'}})),
          h('span',{className:'rent-machine-nb'}, String(m.rouge))
        );
      })
    )
  ) : null;

  /* Les écarts restent sous la timeline. La vue de rattachement répond à
     « lesquels manquent » ; celle-ci à « qu'est-ce que ça donne quand c'est
     lié ». Les deux sont du pilotage, et supprimer la seconde en installant la
     première ferait disparaître sans le dire la seule sortie de tout ce
     travail. */
  const comps = S.rentCompById || {};
  const comparables = groupes.filter(g => {
    const l = liens[Number(g.head.id)];
    return l && l.devis_id && (l.no_dossiers || []).length > 0;
  });
  const lignesEcart = groupes
    .map(g => ({g, comp:comps[Number(g.head.id)]}))
    .filter(x => x.comp && x.comp.reel)
    .sort((a, b) => {
      const ea = Math.abs(parseFloat(String((a.comp.ecarts || {}).vitesse || '0')) || 0);
      const eb = Math.abs(parseFloat(String((b.comp.ecarts || {}).vitesse || '0')) || 0);
      return eb - ea;
    });

  const btnCalcul = h('button',{type:'button',className:'btn-sec',
    disabled:!charges || !comparables.length,
    onClick:async()=>{
      const cibles = comparables.map(g => Number(g.head.id)).slice(0, 40);
      if(!cibles.length) return toast('Aucun dossier comparable.', 'warn');
      toast('Calcul sur ' + cibles.length + ' dossier' + (cibles.length > 1 ? 's' : '') + '…');
      let i = 0;
      const suivant = async () => {
        if(i >= cibles.length) return;
        await rentLoadComparaison(cibles[i++]).catch(()=>{});
        await suivant();
      };
      await Promise.allSettled(Array.from({length:Math.min(3, cibles.length)}, () => suivant()));
      toast('Écarts à jour.');
    }}, 'Calculer les écarts' + (comparables.length ? (' (' + comparables.length + ')') : ''));

  const tableauEcarts = h('div',{className:'card'},
    h('div',{className:'card-header'},
      h('h3',null,'Écarts devis / réel' + (lignesEcart.length ? (' (' + lignesEcart.length + ')') : '')),
      btnCalcul
    ),
    lignesEcart.length
      ? h('div',{style:{overflowX:'auto'}},
          h('table',{className:'rent-table'},
            h('thead',null,h('tr',null,
              h('th',null,'Dossier'), h('th',null,'Machine'),
              h('th',{className:'num'},'Vitesse'), h('th',{className:'num'},'Calage'),
              h('th',{className:'num'},'Métrage'), h('th',null,'Verdict')
            )),
            h('tbody',null,...lignesEcart.map(({g, comp}) => {
              const ec = comp.ecarts || {}; const co = comp.conclusion || {};
              const cell = (v, invert) => {
                if(!v) return h('td',{className:'num'},'—');
                const num = parseFloat(v);
                const bon = invert ? num < 0 : num > 0;
                return h('td',{className:'num ' + (bon ? 'rent-bon' : 'rent-mauvais')}, v);
              };
              return h('tr',{style:{cursor:'pointer'},
                onClick:()=>set({rentSubTab:'dossiers', rentSelEntryId:g.head.id, rentFiltre:'tous'})},
                h('td',null,
                  h('div',{style:{fontWeight:'600'}}, g.head.reference || '—'),
                  h('div',{style:{fontSize:'11px',color:'var(--muted)'}}, g.head.client || '')),
                h('td',null, g.head.machine_nom || '—'),
                cell(ec.vitesse, false),
                cell(ec.temps_calage_mn, true),
                cell(ec.metrage_ml, false),
                h('td',null,h('span',{className:'rent-verdict rent-verdict-' + (co.color || 'muted')},
                  co.label || '—'))
              );
            }))
          )
        )
      : h('div',{className:'card-empty'},
          charges
            ? (comparables.length
                ? 'Aucun écart calculé. Clique sur « Calculer les écarts ».'
                : 'Aucun dossier n\'a à la fois un devis et une production liés.')
            : 'Chargement des liaisons…')
  );

  return h('div',null, tuiles, timeline, resteAFaire, tableauEcarts);
}

// ── Sous-onglet Dossiers ─────────────────────────────────────────
function renderRentDossiers(){
  const liens = S.rentLinksById||{};
  const charges = !!S.rentLinksCharges;
  const tags = Array.isArray(S.rentTags) ? S.rentTags : [];
  const q = String(S.rentQuery||'').trim().toLowerCase();
  const norm = x => String(x||'').toLowerCase().trim();

  const groupes = rentGroupes(S.rentList||[]);

  // ── Filtres rapides. Le défaut est « À lier » : sur 321 lignes, la file
  //    d'attente sert le travail, le catalogue ne sert personne.
  const FILTRES = [
    {key:'a_lier',      label:'À lier',      test:e=>e.aLier,
     aide:'Dossiers terminés sans devis lié'},
    {key:'a_confirmer', label:'À confirmer', test:e=>e.aConfirmer,
     aide:'Devis rattaché automatiquement — à confirmer ou corriger'},
    {key:'a_venir',     label:'À venir sans devis', test:e=>e.aVenir,
     aide:'Planifiés après aujourd\'hui, sans devis — à rattacher avant leur passage en machine'},
    {key:'comparables', label:'Comparables', test:e=>e.comparable,
     aide:'Devis et production liés — l\'écart est calculable'},
    {key:'tous',        label:'Tous',        test:()=>true, aide:'Tout le planning'},
  ];
  const filtreActif = S.rentFiltre || 'a_lier';
  const compte = {};
  FILTRES.forEach(f=>{ compte[f.key] = groupes.filter(g=>f.test(rentEtat(g.head, liens[Number(g.head.id)]))).length; });

  const barreFiltres = h('div',{className:'rent-filtres'},
    ...FILTRES.map(f=>h('button',{type:'button',
      className:'rent-filtre'+(filtreActif===f.key?' is-active':''),
      title:f.aide,
      onClick:()=>set({rentFiltre:f.key,rentOffset:0,rentSelEntryId:null})},
      f.label,
      h('span',{className:'rent-filtre-nb'}, charges?String(compte[f.key]):'…')
    ))
  );

  // ── Recherche par mots-clés cumulables (machine, client, dossier…)
  const pool=[];
  const pushSug=(kind,value,label)=>{
    if(!value) return;
    const k=kind+'|'+String(value);
    if(pool.some(x=>x._k===k)) return;
    pool.push({_k:k,kind,value,label});
  };
  groupes.forEach(({head:e})=>{
    pushSug('machine', e.machine_nom||e.machine_code, e.machine_nom||e.machine_code);
    if(e.reference) pushSug('ref', e.reference, e.reference);
    if(e.client) pushSug('client', e.client, e.client);
    const ff=rentFmtFormat(e); if(ff) pushSug('format', ff, 'Format '+ff);
    if(e.laize!=null && String(e.laize)!=='') pushSug('laize', String(e.laize), 'Laize '+String(e.laize));
    if(e.date_livraison) pushSug('date', e.date_livraison, 'Livraison '+e.date_livraison);
  });
  const kindLabel = {machine:'Machine',client:'Client',ref:'Dossier',format:'Format',laize:'Laize',date:'Date'};
  const kindOrder = {machine:0,client:1,ref:2,format:3,laize:4,date:5};
  const suggestions = q
    ? pool.filter(s=>norm(s.label).includes(q)||norm(s.value).includes(q))
          .sort((a,b)=>{
            const ka=kindOrder[a.kind]!=null?kindOrder[a.kind]:99;
            const kb=kindOrder[b.kind]!=null?kindOrder[b.kind]:99;
            if(ka!==kb) return ka-kb;
            return String(a.label||'').localeCompare(String(b.label||''),'fr',{sensitivity:'base'});
          }).slice(0,12)
    : [];

  const RENT_SEARCH_ID='rent-search';
  const addTag=s=>{
    if(tags.some(t=>t.kind===s.kind && String(t.value)===String(s.value))) return;
    set({rentTags:[...tags,{kind:s.kind,value:s.value,label:s.label}],rentQuery:'',rentOffset:0});
  };
  const removeTag=i=>{ const nt=tags.slice(); nt.splice(i,1); set({rentTags:nt,rentOffset:0}); };

  const inp=h('input',{type:'text',id:RENT_SEARCH_ID,className:'rent-input',
    placeholder:'Rechercher (machine, dossier, format, client, date, laize)…',
    value:S.rentQuery||'', style:{flex:'1',minWidth:'240px'}});
  inp.addEventListener('input',()=>rentSetGardeFocus({rentQuery:inp.value},RENT_SEARCH_ID));
  inp.addEventListener('keydown',e=>{
    if(e.key==='Escape'){ e.preventDefault(); rentSetGardeFocus({rentQuery:''},RENT_SEARCH_ID); }
    if(e.key==='Enter' && suggestions.length){ e.preventDefault(); addTag(suggestions[0]); }
  });

  const barreRecherche = h('div',{className:'card',style:{padding:'12px 14px',marginBottom:'14px'}},
    h('div',{style:{display:'flex',gap:'10px',alignItems:'center',flexWrap:'wrap'}}, inp, barreFiltres),
    tags.length ? h('div',{style:{display:'flex',gap:'8px',flexWrap:'wrap',marginTop:'10px'}},
      ...tags.map((t,i)=>h('span',{className:'dos-chip',style:{display:'inline-flex',alignItems:'center',gap:'6px'}},
        t.label, h('button',{onClick:()=>removeTag(i)},'×')))
    ) : null,
    suggestions.length ? h('div',{style:{display:'flex',gap:'8px',flexWrap:'wrap',marginTop:'10px'}},
      ...suggestions.map(s=>h('button',{type:'button',className:'btn-sec',onClick:()=>addTag(s)},
        (kindLabel[s.kind]?(kindLabel[s.kind]+' · '):'')+s.label))
    ) : null
  );

  function matchesTags(g){
    const head=g.head;
    for(const t of tags){
      if(t.kind==='machine'  && !norm(head.machine_nom||head.machine_code).includes(norm(t.value))) return false;
      if(t.kind==='ref'      && !norm(head.reference).includes(norm(t.value))) return false;
      if(t.kind==='client'   && !norm(head.client).includes(norm(t.value))) return false;
      if(t.kind==='format'   && norm(rentFmtFormat(head))!==norm(t.value)) return false;
      if(t.kind==='laize'    && norm(String(head.laize||''))!==norm(String(t.value))) return false;
      if(t.kind==='date'     && norm(head.date_livraison)!==norm(t.value)) return false;
    }
    return true;
  }

  const testFiltre = (FILTRES.find(f=>f.key===filtreActif)||FILTRES[2]).test;
  const selId = S.rentSelEntryId!=null ? String(S.rentSelEntryId) : null;

  /* Le dossier ouvert reste dans la liste même s'il ne correspond plus au
     filtre. Sans ça, lier un devis depuis « À lier » fait disparaître la
     ligne sous le curseur au moment même où on l'enregistre : le panneau se
     referme tout seul et on ne voit pas le résultat de son geste. */
  let shown = groupes.filter(g=>{
    if(!matchesTags(g)) return false;
    if(selId && String(g.head.id)===selId) return true;
    return testFiltre(rentEtat(g.head, liens[Number(g.head.id)]));
  });
  /* ── Le tri. Une liste de 278 dossiers sans tri, c'est un tas : on ne
     cherche pas une ligne, on tombe dessus. Les en-têtes de colonne sont les
     boutons — pas un menu à part, qui obligerait à quitter le tableau pour
     dire ce qu'on veut en lire. Le défaut est le début de production le plus
     récent : c'est l'ordre dans lequel on rattache les devis. */
  const TRIS = {
    planning:  {sens:'asc',  cle:null},
    dossier:   {sens:'asc',  cle:g=>norm((g.head.client||'')+' '+(g.head.reference||''))},
    machine:   {sens:'asc',  cle:g=>norm(g.head.machine_nom||g.head.machine_code)},
    debut:     {sens:'desc', cle:g=>rentCleJour(g.head.debut_production)},
    duree:     {sens:'desc', cle:g=>Number(g.head.duree_heures)||0},
    livraison: {sens:'asc',  cle:g=>rentCleJour(g.head.date_livraison)},
  };
  const tri = (S.rentTri && TRIS[S.rentTri.champ]) ? S.rentTri : {champ:'debut', sens:'desc'};
  const regleTri = TRIS[tri.champ];
  if(regleTri && regleTri.cle){
    const sens = tri.sens === 'asc' ? 1 : -1;
    const vide = v => v === '' || v == null || v === 0;
    // Tri stable, et les valeurs absentes TOUJOURS en fin — dans les deux
    // sens. Un dossier sans date de début n'est pas « le plus ancien ».
    shown = shown.map((g, i) => ({g, i})).sort((a, b) => {
      const va = regleTri.cle(a.g), vb = regleTri.cle(b.g);
      if(vide(va) !== vide(vb)) return vide(va) ? 1 : -1;
      if(va < vb) return -sens;
      if(va > vb) return sens;
      return a.i - b.i;
    }).map(x => x.g);
  }

  const total = shown.length;
  const lim = Number(S.rentLimit||12)||12;
  const offBrut = Math.max(0, Number(S.rentOffset||0)||0);
  let off = offBrut < total ? offBrut : Math.max(0, Math.floor(Math.max(0,total-1)/lim)*lim);

  /* Garder le dossier sélectionné à l'écran. Après « Enregistrer et suivant »,
     la liste s'est recomposée — le suivant a pris la place du précédent, ou a
     glissé sur une autre page. Recaler ici plutôt que de calculer une
     pagination au moment du clic évite de raisonner sur une liste périmée. */
  if(selId){
    const iSel = shown.findIndex(g=>String(g.head.id)===selId);
    if(iSel>=0 && (iSel<off || iSel>=off+lim)) off = Math.floor(iSel/lim)*lim;
  }
  const page = shown.slice(off, off+lim);

  const rows = page.map(g=>{
    const head=g.head;
    const entryId=Number(head.id);
    const ouvert = String(S.rentSelEntryId||'')===String(head.id);
    const etat = rentEtat(head, liens[entryId]);
    const lienLigne = liens[entryId];
    const couleur = rentEtatLien(charges ? (lienLigne || {devis_id:null}) : null);

    /* Le devis se voit et se rattache depuis la ligne (retour du 15/10/2026) :
       la pastille porte la couleur de l'état et ouvre la fenêtre de
       rattachement sans déplier le panneau. Une proposition se confirme d'un
       clic sur la coche, sans ouvrir quoi que ce soit. */
    const nomDevis = (lienLigne && lienLigne.devis && lienLigne.devis.client) || 'Devis lié';
    const pastilleDevis = couleur === 'inconnu' ? null : h('div',{className:'rent-devis-cell'},
      h('button',{type:'button', className:'rent-devis-chip is-' + couleur,
          title: couleur === 'rouge' ? 'Rattacher un devis'
               : (couleur === 'orange' ? 'Proposé — à confirmer' + (lienLigne.motif ? ' · ' + lienLigne.motif : '')
                                       : rentLibelleEtat(lienLigne, 'vert')),
          onClick:e => { e.stopPropagation(); ouvrirRattachementModal(entryId, shown.map(x => Number(x.head.id))); }},
        couleur === 'rouge' ? iconEl('plus',12) : h('span',{className:'rent-point rent-point-' + couleur}),
        h('span',{className:'rent-devis-chip-nom'}, couleur === 'rouge' ? 'Lier un devis' : nomDevis)),
      couleur === 'orange'
        ? h('button',{type:'button', className:'rent-devis-ok', title:'Confirmer ce rattachement',
            'aria-label':'Confirmer ce rattachement',
            onClick:async e => { e.stopPropagation(); await rentValiderLien(entryId); }},
            iconEl('check',14))
        : null);

    /* Le client et le format d'abord : c'est par là qu'on reconnaît un
       dossier. La référence dessous, sur sa propre ligne — c'est ce qu'on
       recopie, elle doit pouvoir se lire sans être noyée dans une phrase. */
    const titre = [ (head.client||'').trim(),
                    (rentFmtFormat(head)?rentFmtFormat(head)+' mm':'') ]
                  .filter(Boolean).join(' · ');
    const reference = (head.reference||'').trim() || '(sans référence)';
    /* La date de DEBUT de production, pas celle du planning : c'est le jour
       ou la machine a demarre, et c'est elle qui situe le dossier face a son
       devis. Vide tant que rien n'a tourne — un dossier au planning n'a pas
       encore de debut, et afficher sa date de creation le ferait croire. */
    const debutTxt = rentJourCourt(head.debut_production);
    const dureeTxt = rentDureeTxt(head.duree_heures);
    const livTxt = rentJourCourt(head.date_livraison);

    /* N'afficher que ce qui apprend quelque chose.
       Sur un dossier pas encore produit, « pas de devis » n'est pas un manque
       — c'est l'état normal : on ne montre que son statut. Et dans la file
       « À lier », le statut terminé et le devis absent SONT la définition du
       filtre : les répéter sur 104 lignes redonne le mur de rouge qu'on
       cherchait à supprimer. Ne reste alors que l'information non déductible
       — la production déjà rattachée, qui dit que la moitié du travail est
       faite. */
    const dansFileALier = filtreActif==='a_lier';
    const etats = [];
    if(!dansFileALier){
      etats.push(rentPastille(
        etat.termine?'Terminé':(etat.statut==='en_cours'?'En cours':'En attente'),
        etat.termine?'ok':'attente'));
    }
    // Le devis a sa propre pastille, cliquable (`pastilleDevis`).
    if(etat.termine || etat.aProd===true){
      if(etat.aProd===null) etats.push(rentPastille('Prod …','attente'));
      else if(etat.aProd) etats.push(rentPastille('Prod','ok','Des dossiers de production sont liés'));
      else if(!dansFileALier) etats.push(rentPastille('Prod','manque','Aucun dossier de production lié'));
    }
    const pastilles = h('div',{className:'rent-etats'}, pastilleDevis, ...etats);

    const cellule = (cls, txt, titreAttr) => h('div',
      {className:'rd-cell'+(cls?' '+cls:''), title: titreAttr || ''},
      txt || '—');

    const ligne = h('div',{className:'rent-ligne rent-ligne-'+couleur+(ouvert?' is-open':''),
      onClick:async()=>{
        const suivant = ouvert ? null : head.id;
        set({rentSelEntryId:suivant});
        if(suivant) await rentEnsureLinks(Number(suivant)).catch(()=>{});
      }},
      h('div',{className:'rd-dossier'},
        h('div',{className:'rent-ligne-titre'}, titre || reference),
        h('div',{className:'rd-ref'}, titre ? reference : '')
      ),
      cellule('rd-machine', (head.machine_nom||'').trim()),
      cellule('rd-date', debutTxt, head.debut_production ? 'Première saisie 01 le '+String(head.debut_production).slice(0,10) : 'Aucune saisie de début de production'),
      cellule('rd-duree', dureeTxt),
      cellule('rd-date', livTxt, String(head.date_livraison||'')),
      pastilles,
      h('span',{className:'rent-chevron'+(ouvert?' is-open':'')}, iconEl('chevron-down',16))
    );
    return ouvert ? h('div',null, ligne, renderRentPanneau(g, shown)) : ligne;
  });

  const pager = total>lim ? h('div',{style:{display:'inline-flex',alignItems:'center',gap:'6px'}},
    h('button',{className:'btn-sec',title:'Page précédente',disabled:off<=0,
      onClick:()=>set({rentOffset:Math.max(0,off-lim),rentSelEntryId:null})},'‹'),
    h('span',{style:{fontSize:'11px',color:'var(--muted)',fontFamily:'monospace'}},
      (off+1)+'-'+Math.min(total,off+lim)+' / '+total),
    h('button',{className:'btn-sec',title:'Page suivante',disabled:(off+lim)>=total,
      onClick:()=>set({rentOffset:off+lim,rentSelEntryId:null})},'›')
  ) : null;

  // Avant le chargement des liaisons, « a lier » ne peut rien trouver : le
  // dire, plutot que d'annoncer a tort qu'il n'y a plus rien a faire.
  const vide = !charges
    ? 'Chargement des liaisons…'
    : (q||tags.length
        ? 'Aucun résultat pour ces filtres.'
        : (filtreActif==='a_lier'
            ? 'Aucun dossier terminé n\'attend son devis. Bascule sur « Tous » pour voir le planning.'
            : 'Aucun dossier.'));

  /* L'en-tête EST le tri. Un clic range sur la colonne, un second inverse le
     sens ; la flèche dit lequel des deux est actif. « Planning » ramène
     l'ordre des machines, celui du planning mural — c'est un ordre comme un
     autre, pas une absence de tri. */
  const enTete = (champ, label, cls) => {
    const actif = tri.champ === champ;
    return h('button',{type:'button',
      className:'rd-th'+(cls?' '+cls:'')+(actif?' is-tri':''),
      title:'Trier par '+label.toLowerCase(),
      onClick:()=>set({
        rentTri:{champ:champ,
                 sens: actif ? (tri.sens==='asc'?'desc':'asc') : TRIS[champ].sens},
        rentOffset:0, rentSelEntryId:null})},
      label,
      actif ? h('span',{className:'rd-fleche'}, tri.sens==='asc'?'▲':'▼') : null);
  };
  const entetes = h('div',{className:'rent-tete'},
    enTete('dossier','Dossier','rd-dossier'),
    enTete('machine','Machine','rd-machine'),
    enTete('debut','Début','rd-date'),
    enTete('duree','Durée','rd-duree'),
    enTete('livraison','Livraison','rd-date'),
    h('span',{className:'rd-th rd-th-etat rd-th-fixe'},'État'),
    h('span',{className:'rd-th-vide'})
  );

  return h('div',null,
    barreRecherche,
    h('div',{className:'card rent-dossiers'},
      h('div',{className:'card-header'},
        h('h3',null, (FILTRES.find(f=>f.key===filtreActif)||{}).label+' — '+total+' dossier'+(total>1?'s':'')),
        h('div',{style:{display:'flex',gap:'10px',alignItems:'center',flexWrap:'wrap'}},
          // L'ordre des machines est un tri comme un autre, mais il n'a pas
          // de colonne a lui : son bouton vit donc ici, a cote de la
          // pagination, et s'allume quand c'est lui qui range la liste.
          h('button',{type:'button',
            className:'btn-sec'+(tri.champ==='planning'?' is-active':''),
            title:'Ranger la liste comme le planning : par machine, puis par position',
            onClick:()=>set({rentTri:{champ:'planning',sens:'asc'},
                             rentOffset:0, rentSelEntryId:null})},
            'Ordre du planning'),
          pager,
          h('button',{type:'button',className:'btn-sec',onClick:async()=>{
            await loadRentPlanning(); await loadRentLinks(); toast('Planning rechargé');
          }},'Rafraîchir')
        )
      ),
      rows.length ? h('div',null, entetes, ...rows)
                  : h('div',{className:'card-empty'}, vide)
    )
  );
}

/* Le panneau de liaison. C'est LE geste de la page : on choisit un devis (ou
   on en dépose un), on confirme les dossiers de production, on enregistre, on
   passe au suivant sans repasser par la liste. */
function renderRentPanneau(g, listeVisible){
  const head=g.head;
  const entryId=Number(head.id);
  const lien=(S.rentLinksById||{})[entryId]||{devis_id:null,no_dossiers:[]};
  let curDossiers=(lien.no_dossiers||[]).slice();

  // Le choix n'est enregistré qu'au clic sur « Enregistrer », avec les
  // dossiers de production : on peut corriger les deux avant de valider.
  const caracZone=h('div');
  const peindreCarac=id=>{ caracZone.textContent=''; if(id) caracZone.appendChild(rentCaracteristiques(entryId, id)); };
  const devisSel=rentSelecteurDevis({entryId, devisId:lien.devis_id, onChange:peindreCarac});
  peindreCarac(lien.devis_id);

  const dosInput=h('input',{type:'text',className:'rent-input',
    placeholder:'N° dossier production (ex : 1003/0002)…',
    style:{minWidth:'220px',flex:'1'}});
  const dosSugWrap=h('div',{style:{display:'none',gap:'8px',flexWrap:'wrap',marginTop:'8px'}});
  const chipsWrap=h('div',{style:{display:'flex',gap:'8px',flexWrap:'wrap',marginTop:'10px'}});
  const refreshChips=()=>{
    chipsWrap.innerHTML='';
    if(!curDossiers.length){
      chipsWrap.appendChild(h('span',{style:{fontSize:'11px',color:'var(--muted)'}},'Aucun dossier de production lié.'));
      return;
    }
    curDossiers.forEach((d,i)=>{
      chipsWrap.appendChild(h('span',{className:'dos-chip'},'Dos. '+d,
        h('button',{onClick:()=>{curDossiers.splice(i,1);refreshChips();}},'×')));
    });
  };
  refreshChips();

  let sugToken=0;
  const refreshSug=async()=>{
    const v=String(dosInput.value||'').trim();
    const tok=++sugToken;
    if(v.length<2){ dosSugWrap.style.display='none'; dosSugWrap.innerHTML=''; return; }
    const sugs=await rentSuggestNoDossiers(v);
    if(tok!==sugToken) return;
    dosSugWrap.innerHTML='';
    if(!sugs.length){ dosSugWrap.style.display='none'; return; }
    dosSugWrap.style.display='flex';
    sugs.slice(0,8).forEach(s=>dosSugWrap.appendChild(
      h('button',{type:'button',className:'btn-sec',onClick:()=>{
        const vv=String(s||'').trim();
        if(vv && !curDossiers.includes(vv)){curDossiers.push(vv);refreshChips();}
        dosInput.value=''; dosSugWrap.style.display='none'; dosSugWrap.innerHTML='';
      }},s)));
  };
  dosInput.addEventListener('input',refreshSug);
  const ajouterDos=()=>{
    const v=String(dosInput.value||'').trim();
    if(!v) return;
    if(!curDossiers.includes(v)){curDossiers.push(v);refreshChips();}
    dosInput.value=''; dosSugWrap.style.display='none'; dosSugWrap.innerHTML='';
  };
  dosInput.addEventListener('keydown',e=>{ if(e.key==='Enter'){e.preventDefault();ajouterDos();} });

  // Auto-détection : la référence du planning correspond souvent au dossier
  // de production. Proposer d'emblée évite une recherche manuelle par ligne.
  if(!curDossiers.length && (head.reference||'').trim()){
    queueMicrotask(async()=>{
      try{
        const sugs=await rentSuggestNoDossiers((head.reference||'').trim());
        if(sugs.length && !curDossiers.length){
          sugs.forEach(s=>{ if(!curDossiers.includes(s)) curDossiers.push(s); });
          refreshChips();
        }
      }catch(_){}
    });
  }

  // Enchaînement : après avoir lié, on passe au dossier suivant de la file
  // sans revenir à la liste. C'est ce qui rend 300 liaisons tenables.
  const indexCourant = listeVisible.findIndex(x=>String(x.head.id)===String(head.id));
  const suivant = indexCourant>=0 ? listeVisible[indexCourant+1] : null;

  const enregistrer=async(puisSuivant)=>{
    const did = devisSel.valeur();
    await rentSaveLinks(entryId, did, curDossiers);
    if(puisSuivant && suivant){
      // La pagination se recale au rendu, sur la liste à jour.
      set({rentSelEntryId:suivant.head.id});
      await rentEnsureLinks(Number(suivant.head.id)).catch(()=>{});
      render();
    }else{
      await rentLoadComparaison(entryId).catch(()=>{});
    }
  };

  const dz=h('div',{className:'drop-zone rent-dz'},
    h('div',{className:'dz-title'},'Déposer un devis'),
    h('div',{className:'dz-sub'},'Excel, PDF ou photo — lecture puis validation avant enregistrement')
  );
  const dzInp=h('input',{type:'file',accept:DEVIS_ACCEPT,style:{display:'none'}});
  dzInp.addEventListener('change',async e=>{
    const f=(e&&e.target&&e.target.files&&e.target.files[0])?e.target.files[0]:null;
    if(!f) return;
    await uploadDevis(f,{rattachement:{type:'planning',entryId:entryId,dossiers:curDossiers,
      libelle:(head.reference||'cette ligne de planning')}});
  });
  dz.addEventListener('click',()=>dzInp.click());
  dz.addEventListener('dragover',e=>{e.preventDefault();dz.classList.add('drag');});
  dz.addEventListener('dragleave',()=>dz.classList.remove('drag'));
  dz.addEventListener('drop',e=>{
    e.preventDefault();dz.classList.remove('drag');
    const f=(e&&e.dataTransfer&&e.dataTransfer.files&&e.dataTransfer.files[0])?e.dataTransfer.files[0]:null;
    if(!f) return;
    dzInp.files=e.dataTransfer.files;
    dzInp.dispatchEvent(new Event('change'));
  });

  const comp=(S.rentCompById||{})[entryId];
  const blocComparaison = comp
    ? (comp.reel ? renderComparaison(comp)
                 : h('div',{className:'card-empty',style:{padding:'18px'}}, comp.message||'Aucune donnée.'))
    : h('div',{className:'card-empty',style:{padding:'18px'}},
        'Lie un devis et des dossiers de production, puis clique sur « Comparer ».');

  /* Proposition du moteur : on la lit, on la confirme ou on la rejette sans
     quitter la ligne. Rejeter la retire ET l'interdit pour ce dossier — le
     moteur tourne tout seul, il la reproposerait sinon. */
  const bandeauProposition = rentEtatLien(lien)==='orange'
    ? h('div',{className:'rent-lier-etat rent-lier-etat-orange rent-panneau-prop'},
        h('span',{className:'rent-point rent-point-orange'}),
        h('span',{title:lien.motif||''},'Rattachement proposé — à confirmer'),
        h('span',{style:{flex:'1'}}),
        h('button',{type:'button',className:'btn-sm',onClick:async e=>{
          e.stopPropagation(); await rentValiderLien(entryId);
        }}, iconEl('check-circle',13),' Confirmer'),
        h('button',{type:'button',className:'btn-danger',onClick:async e=>{
          e.stopPropagation(); await rentRejeterLien(entryId);
        }},'Rejeter'))
    : null;

  return h('div',{className:'rent-panneau'},
    bandeauProposition,
    h('div',{className:'rent-panneau-grille'},
      h('div',null,
        h('div',{className:'form-section-title'},'Devis'),
        devisSel,
        caracZone,
        dz, dzInp
      ),
      h('div',null,
        h('div',{className:'form-section-title'},'Dossiers de production'),
        h('div',{style:{display:'flex',gap:'10px',flexWrap:'wrap'}},
          dosInput,
          h('button',{type:'button',className:'btn-sec',onClick:ajouterDos},'Ajouter')
        ),
        dosSugWrap,
        chipsWrap
      )
    ),
    h('div',{className:'rent-panneau-actions'},
      h('button',{type:'button',className:'btn-sm',onClick:()=>enregistrer(false)},'Enregistrer'),
      suivant
        ? h('button',{type:'button',className:'btn-sec',onClick:()=>enregistrer(true)},
            'Enregistrer et suivant', iconEl('chevron-right',14))
        : null,
      h('button',{type:'button',className:'btn-sec',onClick:async()=>{
        await rentEnsureLinks(entryId).catch(()=>{});
        await rentLoadComparaison(entryId);
      }},'Comparer')
    ),
    rentBlocPalier(entryId, comp),
    blocComparaison
  );
}

/* Quinze cartes d'affilée ne se lisent pas : l'œil n'a aucun point d'appui
   pour savoir où commence l'identification et où commence la production. Les
   mêmes quinze valeurs, groupées en trois blocs titrés, se parcourent. */
var SECTIONS_DEVIS = [
  {titre:'Identification', cles:['client','date_devis']},
  {titre:'Produit', cles:['format_v','format_h','laize','nb_couleurs','gache']},
  {titre:'Production devisée', cles:[
    'temps_calage_mn','metrage_calage_ml',
    'temps_calage_impression_mn','metrage_calage_impression_ml',
    'temps_production_mn','metrage_production_ml',
    'vitesse_theorique','qte_etiquettes']},
];

/* Une carte de valeur, avec sa provenance.

   La confiance « haute » ne s'affiche PAS. C'est le cas normal : quinze
   pastilles « sûr » alignées ne signalent plus rien et noient la seule qui
   dit « à vérifier ». Même principe que les pastilles de la liste des
   dossiers — on ne marque que ce qui sort de l'ordinaire. */
function renderChampDevis(cle, m){
  const brut = m && m.valeur;
  const estNombre = typeof brut==='number'
    || (typeof brut==='string' && brut!=='' && !isNaN(Number(brut)));
  const valeur = (brut!=null && brut!=='')
    ? (estNombre ? Number(brut).toLocaleString('fr-FR',{maximumFractionDigits:2}) : String(brut))
    : '—';
  const meta = [];
  if(m && m.source) meta.push(h('span',{className:'devis-source'}, m.source));
  if(m && m.confiance && m.confiance!=='haute'){
    meta.push(h('span',{className:'devis-conf devis-conf-'+m.confiance},
      m.confiance==='moyenne'?'à vérifier':'incertain'));
  }
  if(m && m.origine==='ia') meta.push(h('span',{className:'devis-conf devis-conf-ia'},'IA'));
  if(m && m.origine==='manuel') meta.push(h('span',{className:'devis-conf devis-conf-absent'},'saisi'));
  if(m && m.origine==='repli') meta.push(h('span',{className:'devis-conf devis-conf-moyenne'},'déduit'));

  return h('div',{className:'rent-champ'+(m&&m.confiance&&m.confiance!=='haute'?' is-doute':'')},
    h('div',{className:'rent-champ-lbl',title:(m&&m.libelle)||cle}, (m&&m.libelle)||cle),
    h('div',{className:'rent-champ-val'}, valeur,
      (m&&m.unite)?h('span',{className:'rent-champ-unite'},' '+m.unite):null),
    meta.length?h('div',{className:'devis-meta'},...meta):null,
    (m&&m.commentaire)?h('div',{className:'rent-champ-note',title:m.commentaire}, m.commentaire):null
  );
}

/* Rouvre l'écran de validation sur un devis déjà enregistré.

   On reconstitue la forme que rend l'import — socle, provenance par champ,
   alertes — depuis ce que la base a conservé. Un devis ramassé par l'agent
   n'a jamais été relu : « Modifier » est le geste qui le fait passer de
   « lu par une machine » à « vu par quelqu'un ». */
function ouvrirCorrectionDevis(dv){
  if(!dv) return;
  let champs={}, coherence=[];
  try{ champs = dv.extraction_json ? JSON.parse(dv.extraction_json) : {}; }catch(_){ champs={}; }
  try{ coherence = dv.coherence_json ? JSON.parse(dv.coherence_json) : []; }catch(_){ coherence=[]; }
  const socle={};
  ['client','date_devis','format_h','format_v','laize','nb_couleurs',
   'temps_calage_mn','metrage_calage_ml','temps_calage_impression_mn',
   'metrage_calage_impression_ml','temps_production_mn','metrage_production_ml',
   'vitesse_theorique','qte_etiquettes','gache'].forEach(k=>{ socle[k]=dv[k]; });
  socle.filename = dv.filename||'';
  socle.parse_errors = [];
  set({
    devisPreview:{
      preview:socle, champs:champs, indicateurs:[], coherence:coherence,
      methode:dv.extraction_methode||'manuel', modele:dv.extraction_modele||'',
      remarques:'', devis_id:dv.id,
      fichier_chemin:dv.fichier_chemin||'', fichier_mime:dv.fichier_mime||'',
    },
    // Pas de fichier en mémoire : « Relire avec l'IA » n'a rien à renvoyer.
    devisFichier:null, devisRattachement:null,
  });
}

// ── Sous-onglet Devis ────────────────────────────────────────────
/* Le détail d'un devis s'ouvre en fenêtre, pas sous le tableau. Ouvert
   au-dessous, il poussait la liste hors de l'écran : on perdait de vue la
   ligne qu'on venait de cliquer, et refermer demandait de remonter. La
   fenêtre reprend le motif de modale déjà en place dans MyProd
   (`.contact-modal-*`), donc le même geste de fermeture partout.

   Elle est posée dans `document.body`, pas dans `#root` : `render()` vide
   `#root` à chaque changement d'état, et une modale rendue dedans
   disparaîtrait au premier rafraîchissement. */
// `sansAdresse` : fermeture technique (réouverture, Retour du navigateur) —
// l'adresse est déjà ou sera tenue par l'appelant.
function fermerDevisModal(sansAdresse){
  const el=document.getElementById('devis-detail-modal');
  if(el) el.remove();
  if(!sansAdresse && el && S.urlModale && S.urlModale.cle==='devis'){
    // Ouvert par « Voir » depuis la fenêtre de rattachement : celle-ci est
    // toujours là-dessous, l'adresse revient à elle.
    const lier=document.getElementById('rent-lier-modal');
    S.urlModale = (lier && lier.dataset.entree) ? {cle:'rattachement', id:Number(lier.dataset.entree)} : null;
    prodSyncUrl();
  }
}

function ouvrirDevisModal(devisId){
  fermerDevisModal(true);
  const dv = (S.devisList||[]).find(d=>Number(d.id)===Number(devisId));
  if(!dv){ toast('Devis introuvable.','error'); return; }
  S.urlModale={cle:'devis',id:dv.id}; prodSyncUrl();

  let champs={};
  try{ champs = dv.extraction_json ? JSON.parse(dv.extraction_json) : {}; }catch(_){ champs={}; }
  const lignes=Object.entries(champs);

  const overlay=h('div',{id:'devis-detail-modal',className:'contact-modal-overlay'});
  overlay.addEventListener('click',e=>{ if(e.target===overlay) fermerDevisModal(); });
  // Échap ferme, comme partout ailleurs.
  const surTouche=e=>{ if(e.key==='Escape'){ fermerDevisModal(); document.removeEventListener('keydown',surTouche); } };
  document.addEventListener('keydown',surTouche);

  const corps = lignes.length
    ? h('div',{className:'rent-champs-sections',style:{padding:'0'}},
        ...SECTIONS_DEVIS.map(sec=>{
          const dedans = sec.cles.filter(c=>champs[c]);
          if(!dedans.length) return null;
          return h('div',{className:'rent-section'},
            h('div',{className:'rent-section-titre'}, sec.titre),
            h('div',{className:'rent-champs'},
              ...dedans.map(cle=>renderChampDevis(cle, champs[cle])))
          );
        }),
        (()=>{
          const connus = new Set(SECTIONS_DEVIS.reduce((a,x)=>a.concat(x.cles),[]));
          const autres = lignes.filter(([c])=>!connus.has(c));
          return autres.length
            ? h('div',{className:'rent-section'},
                h('div',{className:'rent-section-titre'},'Autres'),
                h('div',{className:'rent-champs'},
                  ...autres.map(([c,m])=>renderChampDevis(c,m))))
            : null;
        })()
      )
    : h('div',{className:'card-empty'},
        'Ce devis a été importé avant le suivi de provenance : aucune source enregistrée.');

  /* Le résultat d'abord (mysifa_rent_devis.js) : prix de vente, marge,
     coût horaire, chaîne du classeur, sensibilité. Les valeurs lues case par
     case restent dessous, repliées — dépliées d'office quand les montants du
     devis n'ont pas pu être lus, puisqu'elles sont alors tout ce qu'on a. */
  const lecture = h('div',{className:'rd-zone'});
  const valeursLues = h('details',{className:'rd-valeurs'},
    h('summary',null,'Valeurs lues dans le classeur'), corps);
  if(window.MySifaRentDevis){
    window.MySifaRentDevis.monter(lecture, dv.id, {surSansChiffrage:()=>{ valeursLues.open = true; }});
  }else{
    valeursLues.open = true;
  }

  /* Valider = « je l'ai relu, c'est juste ». Un devis ramassé par l'agent
     n'est jamais validé tant que personne ne l'a ouvert ; un devis saisi ou
     corrigé à l'écran l'est d'office. */
  const dejaValide = Number(dv.a_verifier)!==1 && !!dv.valide_at;

  const boite=h('div',{className:'contact-modal devis-modal'},
    h('div',{className:'contact-modal-head'},
      h('div',null,
        h('h3',{style:{margin:'0 0 3px'}}, dv.client||'(client non lu)'),
        h('div',{style:{fontSize:'11px',color:'var(--muted)'}}, dv.filename||'')
      ),
      h('button',{className:'contact-close-btn',title:'Fermer',
        onClick:()=>fermerDevisModal()},'✕')
    ),
    // La nouvelle lecture (mysifa_rent_devis.js) reprend cette note dans SA
    // liste d'alertes, dédoublonnée : ne l'afficher ici que sans elle.
    (Number(dv.a_verifier)===1 && dv.note && !window.MySifaRentDevis)
      ? h('div',{className:'devis-alertes'},
          h('div',{className:'devis-alerte devis-alerte-avertissement'},
            iconEl('alert-triangle',13), h('span',null,' '+dv.note)))
      : null,
    h('div',{className:'contact-modal-body'}, rentCaracteristiquesDevis(dv.id), lecture, valeursLues),
    h('div',{className:'devis-modal-actions'},
      dejaValide
        ? h('span',{className:'devis-modal-valide'},
            iconEl('check-circle',13),' Validé'+(dv.valide_at?' le '+String(dv.valide_at).slice(0,10):''))
        : h('button',{type:'button',className:'btn-sm',onClick:()=>validerDevis(dv.id)},
            iconEl('check-circle',13),' Valider'),
      h('button',{type:'button',className:'btn-sec',onClick:()=>{
        fermerDevisModal(); ouvrirCorrectionDevis(dv);
      }},'Modifier'),
      h('button',{type:'button',className:'btn-danger',onClick:async()=>{
        // `deleteDevis` pose déjà sa confirmation — une seconde apprendrait
        // à cliquer sans lire.
        await deleteDevis(dv.id); fermerDevisModal();
      }},'Supprimer'),
      h('button',{type:'button',className:'btn-sec',onClick:()=>fermerDevisModal()},'Fermer')
    )
  );
  boite.addEventListener('click',e=>e.stopPropagation());
  overlay.appendChild(boite);
  document.body.appendChild(overlay);
}

/* Valide le devis ouvert, puis enchaîne sur le suivant à vérifier : cent
   trente devis se relisent à la suite, pas en rouvrant la liste à chaque fois. */
async function validerDevis(devisId, o){
  try{
    await api('/api/rentabilite/devis/'+devisId+'/valider',{method:'POST'});
  }catch(e){ toast(e.message,'error'); return; }
  await loadDevis();
  const suivant = (S.devisList||[]).find(d=>Number(d.a_verifier)===1 && Number(d.id)!==Number(devisId));
  const enchaine = !!(suivant && S.rentDevisFiltre==='verifier' && !(o && o.enchainer===false));
  fermerDevisModal(enchaine);
  if(enchaine){
    toast('Devis validé — suivant à vérifier.');
    ouvrirDevisModal(suivant.id);
  }else{
    toast('Devis validé.');
  }
}

function renderRentDevis(){
  const devisList = S.devisList||[];

  const LIB_METHODE={regex:'Lecture directe',ia:'Lecture IA',mixte:'Directe + IA',
                     manuel:'Saisie manuelle',historique:'Import historique',echec:'Lecture en échec'};

  /* Les devis ramassés par l'agent sur le partage réseau entrent sans que
     personne les ait relus. C'est assumé — la saisie manuelle de centaines de
     devis n'aurait jamais lieu — mais alors il faut que l'œil aille droit sur
     ceux qui posent question. Le serveur lève `a_verifier` quand un champ clé
     manque ou qu'un contrôle de cohérence est en défaut ; ici on les compte,
     on les remonte en tête, et on affiche le motif. Sans ça, le drapeau
     n'existerait que dans la base. */
  const aVerifier = devisList.filter(d=>Number(d.a_verifier)===1);
  const FILTRES_DEVIS = {
    tous:      devisList,
    verifier:  aVerifier,
  };
  const filtreDevis = FILTRES_DEVIS[S.rentDevisFiltre] ? S.rentDevisFiltre : 'tous';
  /* Six cents devis importés : retrouver celui de Bridor en faisant défiler
     n'est pas une recherche, c'est une fouille. On cherche sur ce qui est
     affiché — client, nom de fichier, date — plus le motif du doute, qui est
     souvent la seule chose dont on se souvienne. */
  const qDevis = String(S.rentDevisQuery || '').trim().toLowerCase();
  const correspond = dv => !qDevis || [dv.client, dv.filename, dv.date_devis, dv.note]
    .map(x => String(x == null ? '' : x).toLowerCase()).join(' ').indexOf(qDevis) >= 0;
  /* Le tri du tableau. Les en-tetes sont les boutons : c'est la ou on regarde
     quand on cherche « le plus gros » ou « le plus lent ». Le mode `defaut`
     garde la regle d'origine — les devis douteux en tete, puis les plus
     recents — et reste celui qui s'applique tant qu'aucune colonne n'a ete
     demandee. */
  const calageDe = dv => (Number(dv.temps_calage_mn)||0)
                       + (Number(dv.temps_calage_impression_mn)||0);
  const TRIS_DEVIS = {
    defaut:    {sens:'desc', cle:null},
    client:    {sens:'asc',  cle:dv=>String(dv.client||dv.filename||'').toLowerCase()},
    date:      {sens:'desc', cle:dv=>String(dv.date_devis||'')},
    quantite:  {sens:'desc', cle:dv=>Number(dv.qte_etiquettes)||0},
    vitesse:   {sens:'desc', cle:dv=>Number(dv.vitesse_theorique)||0},
    calage:    {sens:'desc', cle:dv=>calageDe(dv)},
    lecture:   {sens:'asc',  cle:dv=>String(LIB_METHODE[dv.extraction_methode]||'').toLowerCase()},
    dossiers:  {sens:'desc', cle:dv=>Number(dv.nb_dossiers_lies)||0},
  };
  const triD = (S.rentDevisTri && TRIS_DEVIS[S.rentDevisTri.champ])
    ? S.rentDevisTri : {champ:'defaut', sens:'desc'};
  const regleD = TRIS_DEVIS[triD.champ];
  const listeAffichee = FILTRES_DEVIS[filtreDevis]
    .filter(correspond)
    .slice()
    .map((dv, i) => ({dv, i}))
    .sort((a, b) => {
      if(!regleD.cle){
        const va=Number(a.dv.a_verifier)===1?0:1, vb=Number(b.dv.a_verifier)===1?0:1;
        if(va!==vb) return va-vb;
        const d = String(b.dv.date_devis||'').localeCompare(String(a.dv.date_devis||''));
        return d || (a.i - b.i);
      }
      const sens = triD.sens === 'asc' ? 1 : -1;
      const va = regleD.cle(a.dv), vb = regleD.cle(b.dv);
      const vide = v => v === '' || v == null || v === 0;
      // Valeurs absentes toujours en fin, dans les deux sens : un devis sans
      // vitesse lue n'est pas « le plus lent ».
      if(vide(va) !== vide(vb)) return vide(va) ? 1 : -1;
      if(va < vb) return -sens;
      if(va > vb) return sens;
      return a.i - b.i;
    })
    .map(x => x.dv);

  // Import libre : un devis peut arriver avant qu'on sache à quel dossier il
  // se rattachera. Le lier reste possible depuis l'onglet Dossiers.
  const dz=h('div',{className:'drop-zone rent-dz rent-dz-import'},
    h('div',{className:'dz-title'},'Importer un devis'),
    h('div',{className:'dz-sub'},'Excel, PDF ou photo — il pourra être lié à un dossier ensuite')
  );
  const dzInp=h('input',{type:'file',accept:DEVIS_ACCEPT,style:{display:'none'}});
  dzInp.addEventListener('change',async e=>{
    const f=(e&&e.target&&e.target.files&&e.target.files[0])?e.target.files[0]:null;
    if(f) await uploadDevis(f);
  });
  dz.addEventListener('click',()=>dzInp.click());
  dz.addEventListener('dragover',e=>{e.preventDefault();dz.classList.add('drag');});
  dz.addEventListener('dragleave',()=>dz.classList.remove('drag'));
  dz.addEventListener('drop',e=>{
    e.preventDefault();dz.classList.remove('drag');
    const f=(e&&e.dataTransfer&&e.dataTransfer.files&&e.dataTransfer.files[0])?e.dataTransfer.files[0]:null;
    if(!f) return;
    dzInp.files=e.dataTransfer.files; dzInp.dispatchEvent(new Event('change'));
  });

  const fmt=(v,u)=>v!=null&&v!==''&&Number(v)!==0
    ? Number(v).toLocaleString('fr-FR',{maximumFractionDigits:2})+(u?' '+u:'') : '—';

  /* Un en-tete = un tri. C'est la qu'on regarde quand on cherche « le plus
     gros » ou « le devis le plus ancien » ; un menu separe obligerait a
     quitter le tableau pour lui dire ce qu'on veut y lire. Un second clic
     inverse le sens, la fleche dit lequel est actif. */
  const thTri = (champ, label, cls) => {
    const actif = triD.champ === champ;
    return h('th',{className:(cls?cls+' ':'')+'rent-th-tri'+(actif?' is-tri':''),
      title:'Trier par '+label.toLowerCase(),
      onClick:()=>set({rentDevisTri:{champ:champ,
        sens: actif ? (triD.sens==='asc'?'desc':'asc') : TRIS_DEVIS[champ].sens}})},
      label,
      actif ? h('span',{className:'rd-fleche'}, triD.sens==='asc'?'▲':'▼') : null);
  };

  const chercheDevis = h('input',{type:'text', id:'rent-devis-q', className:'rent-input',
    placeholder:'Rechercher un devis (client, fichier, date)…',
    value:S.rentDevisQuery || '', style:{flex:'1',minWidth:'220px'}});
  // `render()` vide #root : sans cette garde, le champ perdrait le focus a
  // chaque caractere (regle de frontend-comportement.md).
  chercheDevis.addEventListener('input', () =>
    rentSetGardeFocus({rentDevisQuery:chercheDevis.value}, 'rent-devis-q'));

  const barre = aVerifier.length ? h('div',{className:'rent-filtres',style:{marginBottom:'0'}},
    ...[{key:'tous',label:'Tous',n:devisList.length},
        {key:'verifier',label:'À vérifier',n:aVerifier.length}].map(f=>
      h('button',{type:'button',
        className:'rent-filtre'+(filtreDevis===f.key?' is-active':''),
        onClick:()=>set({rentDevisFiltre:f.key})},
        f.label, h('span',{className:'rent-filtre-nb'}, String(f.n))))
  ) : null;

  const table = listeAffichee.length
    ? h('div',{style:{overflowX:'auto'}},
        h('table',{className:'rent-table'},
          /* Cinq colonnes utiles (retour du 15/10/2026). « Lecture » et
             « Dossiers » sont partis : le mode de lecture se voit dans la
             fiche, et le compteur de dossiers ne lisait que l'ancienne
             table de liaison — il affichait 0 partout. */
          h('thead',null,h('tr',null,
            thTri('client','Client'), thTri('date','Date'),
            thTri('quantite','Quantité','num'), thTri('vitesse','Vitesse','num'),
            thTri('calage','Calage','num'),
            h('th',{className:'num'},'')
          )),
          h('tbody',null,...listeAffichee.map(dv=>{
            const calage=(Number(dv.temps_calage_mn)||0)+(Number(dv.temps_calage_impression_mn)||0);
            const doute = Number(dv.a_verifier)===1;
            return h('tr',{style:{cursor:'pointer'},
              onClick:()=>ouvrirDevisModal(dv.id)},
              /* Le client, sa pastille de doute, le fichier dessous. Le motif
                 du doute est au survol de la pastille et dans la fiche : écrit
                 sur la ligne, il doublait la hauteur de cent trente devis. */
              h('td',null,
                h('div',{className:'rent-devis-client'},
                  h('span',{className:'rent-devis-nom'}, dv.client||'(client non lu)'),
                  doute?rentPastille('à vérifier','manque',dv.note||''):null),
                h('div',{className:'rent-fichier',title:dv.filename||''}, dv.filename||'')),
              h('td',null, dv.date_devis ? String(dv.date_devis).slice(0,10) : '—'),
              h('td',{className:'num'}, fmt(dv.qte_etiquettes)),
              h('td',{className:'num'}, fmt(dv.vitesse_theorique,'m/mn')),
              h('td',{className:'num'}, calage?fmt(calage,'mn'):'—'),
              /* Les actions vivent sur la ligne. `stopPropagation` est
                 indispensable : sans lui, cliquer « Supprimer » ouvrirait
                 aussi la fenêtre de détail du devis qu'on vient d'effacer. */
              /* Deux actions, pas trois : cliquer la ligne ouvre déjà le
                 détail, un bouton « Détail » n'aurait fait que le répéter —
                 et les trois ensemble (257 px) dépassaient la colonne
                 (200 px), ce qui poussait le premier HORS de sa cellule,
                 peint sous la colonne voisine donc invisible. */
              h('td',{className:'num rent-actions-td'},
                h('div',{className:'rent-actions'},
                  // Valider sur la ligne : un devis juste se relit dans la
                  // liste et se valide sans ouvrir la fiche.
                  doute ? h('button',{type:'button',className:'btn-sm',title:'Le devis est juste tel qu\'il est lu',
                    onClick:async e=>{e.stopPropagation();await validerDevis(dv.id,{enchainer:false});}},
                    iconEl('check',13),' Valider') : null,
                  h('button',{type:'button',className:'btn-sec',title:'Corriger les valeurs lues',
                    onClick:e=>{e.stopPropagation();ouvrirCorrectionDevis(dv);}},'Modifier'),
                  h('button',{type:'button',className:'btn-danger',title:'Supprimer ce devis',
                    onClick:async e=>{e.stopPropagation();await deleteDevis(dv.id);}},'Supprimer')
                ))
            );
          }))
        )
      )
    : h('div',{className:'card-empty'},
        qDevis
          ? 'Aucun devis ne correspond à « ' + qDevis + ' ».'
          : (filtreDevis==='verifier'
              ? 'Aucun devis en attente de vérification.'
              : 'Aucun devis importé. Dépose un fichier ci-dessus.'));

  return h('div',null, dz, dzInp,
    h('div',{className:'card'},
      h('div',{className:'card-header rent-devis-hdr'},
        h('h3',null,'Devis importés ('+listeAffichee.length
          + (qDevis ? ' sur ' + FILTRES_DEVIS[filtreDevis].length : '')
          + ')'),
        h('div',{className:'rent-devis-outils'},
          chercheDevis,
          qDevis ? h('button',{type:'button',className:'btn-sec',
            onClick:()=>set({rentDevisQuery:''})},'Effacer') : null,
          // Le retour au tri d'origine. Il n'apparait que lorsqu'une colonne
          // range la liste : sans tri de colonne, il ne ferait rien.
          triD.champ!=='defaut' ? h('button',{type:'button',className:'btn-sec',
            title:'Les devis à vérifier en tête, puis les plus récents',
            onClick:()=>set({rentDevisTri:{champ:'defaut',sens:'desc'}})},
            'Tri par défaut') : null,
          barre,
          h('button',{type:'button',className:'btn-sec',onClick:async()=>{await loadDevis();toast('Devis rechargés');}},'Rafraîchir')
        )
      ),
      table
    )
  );
}

function renderSuivi(){
  if(S.devisPreview) return renderDevisForm(S.devisPreview);
  const admin = isAdmin(S.user);
  const dos = S.dossiers || [];
  const devisList = S.devisList || [];
  const parts = [];

  if(admin){
    const refI=h('input',{type:'text',placeholder:'Référence *',style:{width:'160px'}});
    const cliI=h('input',{type:'text',placeholder:'Client',style:{flex:'1'}});
    const desI=h('input',{type:'text',placeholder:'Description',style:{flex:'2'}});
    const btnC=h('button',{className:'btn-sm',onClick:()=>{
      if(!refI.value)return toast('Référence requise','error');
      createDos({reference:refI.value,client:cliI.value,description:desI.value});
      refI.value='';cliI.value='';desI.value='';
    }},'+ Nouveau dossier');
    parts.push(h('div',{className:'card',style:{padding:'16px',marginBottom:'16px'}},
      h('div',{className:'form-section-title'},'Nouveau dossier'),
      h('div',{style:{display:'flex',gap:'8px',flexWrap:'wrap',alignItems:'center'}},
        refI,cliI,desI,btnC)
    ));
  }

  if(!dos.length){
    parts.push(h('div',{className:'card-empty'},'Aucun dossier.'));
    return h('div',null,...parts);
  }

  const statMap={devis:'📋 Devis',en_cours:'▶ En cours',termine:'✅ Terminé',annule:'⛔ Annulé',archive:'🗄 Archivé'};
  const statChoices=['devis','en_cours','termine','archive','annule'];

  const rows = dos.map(d=>{
    const isExp = S.selDossier===d.id;
    const row = h('div',{
      className:'dossier-row',
      style:{cursor:'pointer',background:isExp?'var(--accent-bg)':'',
             borderLeft:isExp?'3px solid var(--accent)':'3px solid transparent',
             transition:'all .15s'},
      onClick:async()=>{
        if(isExp){set({selDossier:null,selDevis:null,comparaison:null});}
        else{set({selDossier:d.id,selDevis:null,comparaison:null});}
      }
    },
      h('div',{style:{flex:'1',minWidth:0}},
        h('div',{style:{fontWeight:'600',color:'var(--text)',fontSize:'13px'}},d.reference),
        h('div',{style:{fontSize:'11px',color:'var(--muted)',marginTop:'2px'}},
          [d.client,d.description].filter(Boolean).join(' — ')||'—')
      ),
      h('div',{style:{display:'flex',alignItems:'center',gap:'10px',flexShrink:0}},
        admin?h('select',{
          className:'form-sel',
          style:{fontSize:'11px',padding:'4px 8px'},
          onClick:e=>e.stopPropagation(),
          onChange:e=>{e.stopPropagation();updStatut(d.id,e.target.value);}
        },
          ...statChoices.map(s=>{
            const opt=h('option',{value:s},statMap[s]||s);
            if(d.statut===s)opt.selected=true;
            return opt;
          })
        ):h('span',{style:{fontSize:'11px',color:'var(--text2)'}},statMap[d.statut]||d.statut||''),
        h('span',{style:{fontSize:'14px',color:'var(--muted)',transition:'transform .15s',
          transform:isExp?'rotate(180deg)':'rotate(0deg)'}},'▾')
      )
    );

    if(!isExp) return row;

    const panel = h('div',{style:{
      borderLeft:'3px solid var(--accent)',background:'color-mix(in srgb,var(--accent,#22d3ee) 4%,transparent)',
      padding:'16px 20px',marginBottom:'2px'
    }});

    // Import devis (admin)
    if(admin){
      const dz=h('div',{className:'drop-zone',style:{padding:'20px',marginBottom:'12px'}},
        h('div',{className:'dz-title',style:{fontSize:'13px'}},'Déposer un devis'),
        h('div',{className:'dz-sub'},'Excel, PDF ou photo — lecture puis validation, avant liaison au dossier '+d.reference)
      );
      const dzInp=h('input',{type:'file',accept:DEVIS_ACCEPT,style:{display:'none'}});
      dzInp.addEventListener('change',async e=>{
        const f=(e && e.target && e.target.files && e.target.files[0]) ? e.target.files[0] : null;
        if(!f)return;
        await uploadDevis(f,{rattachement:{
          type:'dossier', reference:d.reference, libelle:d.reference
        }});
      });
      dz.addEventListener('click',()=>dzInp.click());
      dz.addEventListener('dragover',e=>{e.preventDefault();dz.classList.add('drag');});
      dz.addEventListener('dragleave',()=>dz.classList.remove('drag'));
      dz.addEventListener('drop',e=>{
        e.preventDefault();dz.classList.remove('drag');
        const f=(e && e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) ? e.dataTransfer.files[0] : null;
        if(!f)return;
        dzInp.files=e.dataTransfer.files;
        dzInp.dispatchEvent(new Event('change'));
      });
      panel.appendChild(dz);
      panel.appendChild(dzInp);
    }

    // Liaison manuelle à un devis existant
    const sel=h('select',{className:'form-sel',style:{minWidth:'280px'}},
      h('option',{value:''},'Lier un devis existant…'),
      ...devisList.map(dv=>h('option',{value:String(dv.id)},(dv.client||dv.filename||('Devis #'+dv.id))+' (#'+dv.id+')'))
    );
    const linkBtn=h('button',{className:'btn-sm',onClick:async()=>{
      const id=Number(sel.value||0);
      if(!id)return toast('Choisis un devis','warn');
      try{
        await api('/api/rentabilite/devis/'+id+'/dossiers',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({dossiers:[d.reference]})});
        toast('Devis lié à '+d.reference);
        await loadDevis();
        set({selDevis:id});
        await loadComparaison(id);
      }catch(e){toast(e.message,'error');}
    }},'🔗 Lier');
    panel.appendChild(h('div',{style:{display:'flex',gap:'10px',flexWrap:'wrap',alignItems:'center',marginBottom:'12px'}},sel,linkBtn));

    // Comparaison
    if(S.selDevis && S.comparaison){
      if(S.comparaison.reel) panel.appendChild(renderComparaison(S.comparaison));
      else panel.appendChild(h('div',{className:'card-empty',style:{padding:'18px'}},'📂 Aucune donnée de production correspondante pour ce dossier'));
      panel.appendChild(h('button',{className:'btn-danger',style:{marginTop:'10px'},onClick:()=>deleteDevis(S.selDevis)},'🗑 Supprimer ce devis'));
    } else {
      panel.appendChild(h('div',{className:'card-empty',style:{padding:'18px'}},'Liez/importez un devis pour afficher la comparaison.'));
    }

    return h('div',null,row,panel);
  });

  parts.push(h('div',{className:'card'},
    h('div',{className:'card-header'},
      h('h3',null,'Dossiers ('+dos.length+')')
    ),
    ...rows
  ));

  return h('div',null,...parts);
}

  // ────────────────────────────────────────────────────────────────────
  // ÉTAPE 2i — Onglets Historique + Saisies + Import
  //
  // Code extrait littéralement de app/web/html.py :
  //   - Actions API saisies : l. 7121-7153 (saveSaisie, addSaisie, upload,
  //     deleteImport, exportBlob)
  //   - renderHist : l. 8819-8902 (historique des erreurs + sanity)
  //   - Helpers saisies : l. 9296-10044 (undoStack, pushUndo, doUndo,
  //     doRedo, applyUndo, helpers date, buildSaisieForm, openAddModal,
  //     openEditModal, makeEditable*, applyOpRules, sortRows, bulkDelete,
  //     fictif*, openFictifReassignModal)
  //   - renderSaisies : l. 10046-10338 (tableau saisies + actions inline)
  //   - renderSaisiesWithImport : l. 10341-10382 (saisies + dropzone)
  //   - renderImport : l. 10385-10400 (page Import XLSX)
  // ────────────────────────────────────────────────────────────────────

async function deleteImport(id,fn){
  if(!(await prodConfirmer({title:'Supprimer l\'import',message:'Supprimer « '+fn+' » et toutes ses lignes ?',detail:'Cette action est définitive.',confirmLabel:'Supprimer',danger:true})))return;
  try{const r=await api('/api/imports/'+id,{method:'DELETE'});if(!r)return;toast(r.lignes_supprimees+' lignes supprimées');loadImports();}
  catch(e){toast(e.message,'error');}
}
async function exportBlob(url,filename){
  try{const blob=await api(url);if(!blob)return;const a=Object.assign(document.createElement('a'),{href:URL.createObjectURL(blob),download:filename});document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove();},1000);toast('Export téléchargé');}
  catch(e){toast(e.message,'error');}
}
async function saveSaisie(id,field,value){
  try{
    await api('/api/saisies/'+id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({[field]:value})});
    toast('Sauvegardé');
  }catch(e){toast(e.message,'error');}
}
async function addSaisie(body) {
  try {
    const r = await api('/api/saisies', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    });
    if (!r) return;
    // Pousser dans undo avec l'id retourné par l'API
    pushUndo('add', { ...body, id: r.id });
    toast('Ligne ajoutée');
    await loadSaisies();
  } catch(e) { toast(e.message, 'error'); }
}
async function upload(f){
  try{const fd=new FormData();fd.append('file',f);const r=await api('/api/import',{method:'POST',body:fd});if(!r)return;let msg=r.rows_imported+' lignes importées';if(r.doublons_ignores>0)msg+=' ('+r.doublons_ignores+' doublons ignorés)';toast(msg);loadImports();loadFilters();}
  catch(e){toast(e.message,'error');}
}

function renderHist(){
  const d=S.historique;
  if(!d)return h('div',{className:'card-empty'},'Importez un fichier XLSX pour voir les données');
  if(d.blocked)return h('div',{className:'card'},h('div',{className:'card-blocked'},h('div',{className:'cb-icon'},iconEl('lock',32)),h('div',{className:'cb-msg'},d.message)));
  const sc=d.severity_counts||{};const seCount=d.saisie_errors_count||0;const parts=[];
  // Ce qu'il faut traiter d'abord : les écarts à valider ou corriger.
  const blocEcarts=renderProdEcarts(); if(blocEcarts) parts.push(blocEcarts);
  if(d.sanity_by_operateur){
    const ops=Object.keys(d.sanity_by_operateur||{});
    ops.forEach(op=>parts.push(renderSanity(d.sanity_by_operateur[op], opName(op))));
  }else if(d.sanity){
    // Widget d'accueil (app/services/blocs_registre.py) : le score de la
    // période filtrée, comme sur la Vue d'ensemble, avec son appréciation.
    const bandeau=renderSanity(d.sanity);
    if(bandeau){
      bandeau.setAttribute('data-bloc','prod.erreurs.score');
      bandeau.setAttribute('data-bloc-valeur-score',String(d.sanity.score||0));
      bandeau.setAttribute('data-bloc-valeur-mention',String(d.sanity.mention||''));
      bandeau.setAttribute('data-bloc-ton-mention',String(d.sanity.ton||'neutre'));
      bandeau.setAttribute('data-bloc-valeur-journees',String(d.sanity.journees||0));
    }
    parts.push(bandeau);
  }
  // Widget d'accueil : les cinq compteurs ci-dessous (même source que la page).
  parts.push(h('div',{className:'stats','data-bloc':'prod.erreurs.kpis',
      'data-bloc-valeur-operations':fN(d.total_operations),
      'data-bloc-nombre-operations':String(d.total_operations||0),
      'data-bloc-valeur-critique':fN(sc.critique),
      'data-bloc-valeur-attention':fN(sc.attention),
      'data-bloc-valeur-normal':fN(sc.info),
      'data-bloc-valeur-erreurs':fN(seCount)},
    h('div',{className:'stat'},h('div',{className:'stat-label'},'Total opérations'),h('div',{className:'stat-value',style:{color:'var(--c1)'}},fN(d.total_operations))),
    h('div',{className:'stat',style:{borderColor:'var(--danger)33'}},h('div',{className:'stat-label'},h('span',{className:'sev-dot',style:{background:'var(--danger)'}}),'Critique'),h('div',{className:'stat-value',style:{color:'var(--danger)'}},fN(sc.critique))),
    h('div',{className:'stat',style:{borderColor:'var(--warn)33'}},h('div',{className:'stat-label'},h('span',{className:'sev-dot',style:{background:'var(--warn)'}}),'Attention'),h('div',{className:'stat-value',style:{color:'var(--warn)'}},fN(sc.attention))),
    h('div',{className:'stat'},h('div',{className:'stat-label'},h('span',{className:'sev-dot',style:{background:'var(--success)'}}),'Normal'),h('div',{className:'stat-value',style:{color:'var(--success)'}},fN(sc.info))),
    h('div',{className:'stat',style:{borderColor:'var(--danger)55'}},h('div',{className:'stat-label'},h('span',{className:'sev-dot',style:{background:'var(--danger)'}}),'Erreurs saisie'),h('div',{className:'stat-value',style:{color:seCount>0?'var(--danger)':'var(--success)'}},fN(seCount))),
  ));
  parts.push(h('div',{className:'section-title'},'Erreurs de saisie'));
  const sanityForList = (d.sanity_by_operateur && d.sanity_by_operateur[Object.keys(d.sanity_by_operateur||{})[0]]) ? null : d.sanity;
  parts.push(h('div',{className:'card'},
    h('div',{className:'card-header'},
      h('h3',null,'Contrôles de saisie'),
      seCount>0?h('span',{className:'badge-danger'},seCount+' erreur'+(seCount>1?'s':'')):h('span',{className:'badge'},'OK')
    ),
    d.sanity_by_operateur
      ? h('div',null,
          ...Object.keys(d.sanity_by_operateur||{}).map(op=>
            h('div',{style:{borderTop:'1px solid var(--border)'}},
              h('div',{style:{padding:'12px 20px',fontWeight:'800',color:'var(--text)'}},opName(op)),
              renderSanityEventsBlock(d.sanity_by_operateur[op])
            )
          )
        )
      : renderSanityEventsBlock(sanityForList||d.sanity)
  ));
  if(d.operator_arrets&&d.operator_arrets.length){
    const byOp={};
    (d.operator_arrets||[]).forEach(r=>{
      const op=String(r.operateur||'?');
      if(!byOp[op]) byOp[op]=[];
      byOp[op].push(r);
    });
    const ops=Object.keys(byOp).sort((a,b)=>opName(a).localeCompare(opName(b)));
    parts.push(h('div',{className:'card'},
      h('div',{className:'card-header'},h('h3',null,'Arrêts machine')),
      h('div',{style:{padding:'10px 16px'}},
        ...ops.map(op=>{
          const rows=byOp[op]||[];
          const total=rows.reduce((s,x)=>s+(+x.c||0),0);
          return h('div',{style:{padding:'12px 4px',borderBottom:'1px solid var(--border)'}},
            h('div',{style:{display:'flex',justifyContent:'space-between',alignItems:'center',gap:'12px',flexWrap:'wrap'}},
              h('div',{style:{fontWeight:'800',color:'var(--text)'}},opName(op)),
              h('span',{className:'badge-danger',style:{background:'rgba(251,191,36,.12)',border:'1px solid rgba(251,191,36,.25)',color:'var(--warn)'}},total+' arrêt'+(total>1?'s':''))
            ),
            h('div',{style:{marginTop:'8px',overflowX:'auto'}},
              h('table',null,
                h('thead',null,h('tr',null,h('th',null,'Type'),h('th',null,'Nb'),h('th',null,'Durée'))),
                h('tbody',null,...rows.map(x=>{
                  const code=String(x.operation_code||'');
                  const lbl=(x.operation||'') || (S.OPS_CONFIG && S.OPS_CONFIG[code] && S.OPS_CONFIG[code].label) || ('Code '+code);
                  return h('tr',null,
                    h('td',null,lbl),
                    h('td',{style:{fontFamily:'monospace',fontWeight:'800',color:'var(--warn)'}},String(x.c||0)),
                    h('td',{style:{fontFamily:'monospace',fontWeight:'800',color:'var(--warn)'}},fMin(x.duree_min))
                  );
                }))
              )
            )
          );
        })
      )
    ));
  }
  if(d.issues&&d.issues.length){
    parts.push(h('div',{className:'card'},h('div',{className:'card-header'},h('h3',null,'Détail incidents ('+d.issues.length+')')),
      h('div',{style:{overflowX:'auto'}},h('table',null,
        h('thead',null,h('tr',null,h('th',null,'Sévérité'),h('th',null,'Date'),h('th',null,'Opérateur'),h('th',null,'Opération'),h('th',null,'Machine'),h('th',null,'Dossier'),h('th',null,'Durée'))),
        h('tbody',null,...d.issues.map(r=>h('tr',null,h('td',null,h('span',{className:'sev-dot '+r.operation_severity}),h('span',{className:'sev-'+r.operation_severity},r.operation_severity.toUpperCase())),h('td',null,fD(r.date_operation)),h('td',null,opName(r.operateur)),h('td',null,r.operation||''),h('td',null,r.machine||''),h('td',null,r.no_dossier||''),h('td',null,fMin(r.duree_min)))))
      ))
    ));
  }
  return h('div',null,...parts);
}

// ── Modal ajout ligne ───────────────────────────────────────────

// ── Undo / Redo (session uniquement, tout en mémoire) ──────────
let undoStack = [];  // [{id, snapshot}, ...]
let redoStack = [];
 
function pushUndo(action, data) {
  // action : 'edit' | 'add' | 'delete'
  // data   : pour edit/delete = snapshot de la ligne
  //          pour add = { id } (on supprimera)
  undoStack.push({ action, data: JSON.parse(JSON.stringify(data)) });
  redoStack = [];
  updateUndoRedoBtns();
}
 
function updateUndoRedoBtns() {
  const btnU = document.getElementById('btn-undo');
  const btnR = document.getElementById('btn-redo');
  if (btnU) btnU.disabled = undoStack.length === 0;
  if (btnR) btnR.disabled = redoStack.length === 0;
}
 
async function doUndo() {
  if (!undoStack.length) return;
  const entry = undoStack.pop();
  if (entry.action === 'edit_groupe') { await basculerGroupe(entry, true); return; }
  const curRows = (S.saisies && S.saisies.rows) ? S.saisies.rows : [];
  const current = curRows.find(r => r.id === entry.data.id && !estLigneAnnexe(r));

  // Pour edit : sauvegarder l'état actuel avant restauration
  if (entry.action === 'edit' && current) {
    redoStack.push({ action: 'edit', data: JSON.parse(JSON.stringify(current)) });
  } else if (entry.action === 'add') {
    redoStack.push({ action: 'delete_then_recreate', data: entry.data });
  } else if (entry.action === 'delete') {
    // On pousse un placeholder — applyUndo va corriger l'id après le POST
    redoStack.push({ action: 'delete', data: { ...entry.data } });
  }

  await applyUndo(entry);
}

async function doRedo() {
  if (!redoStack.length) return;
  const entry = redoStack.pop();
  if (entry.action === 'edit_groupe') { await basculerGroupe(entry, false); return; }
  const curRows2 = (S.saisies && S.saisies.rows) ? S.saisies.rows : [];
  const current = curRows2.find(r => r.id === entry.data.id && !estLigneAnnexe(r));
  if (entry.action === 'edit' && current) {
    undoStack.push({ action: 'edit', data: JSON.parse(JSON.stringify(current)) });
    await api('/api/saisies/' + entry.data.id, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...entry.data, note: 'Restauration redo' })
    });
  } else if (entry.action === 'delete') {
    // Redo d'une suppression = supprimer à nouveau
    await api('/api/saisies/' + entry.data.id, { method: 'DELETE' });
  } else if (entry.action === 'delete_then_recreate') {
    // Redo d'un ajout = recréer
    await api('/api/saisies', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...entry.data, note: 'Restauration redo (ajout)' })
    });
  }
  toast('Action rétablie');
  await loadSaisies();
}

 async function applyUndo(entry) {
  try {
    if (entry.action === 'edit') {
      // Restaurer l'ancien état
      await api('/api/saisies/' + entry.data.id, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          operation:          entry.data.operation,
          date_operation:     entry.data.date_operation,
          operateur:          entry.data.operateur,
          machine:            entry.data.machine,
          no_dossier:         entry.data.no_dossier,
          quantite_a_traiter: entry.data.quantite_a_traiter,
          quantite_traitee:   entry.data.quantite_traitee,
          metrage_prevu:     entry.data.metrage_prevu ?? null,
          metrage_reel:      entry.data.metrage_reel ?? null,
          commentaire:       entry.data.commentaire || '',
          note:               'Restauration undo',
        })
      });
    } else if (entry.action === 'add') {
      // Annuler un ajout = supprimer la ligne créée
      await api('/api/saisies/' + entry.data.id, { method: 'DELETE' });
    } else if (entry.action === 'delete') {
      // Annuler une suppression = recréer la ligne
      const r = await api('/api/saisies', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          operation:          entry.data.operation,
          date_operation:     entry.data.date_operation,
          operateur:          entry.data.operateur,
          machine:            entry.data.machine,
          no_dossier:         entry.data.no_dossier,
          quantite_a_traiter: entry.data.quantite_a_traiter,
          quantite_traitee:   entry.data.quantite_traitee,
          metrage_prevu:     entry.data.metrage_prevu ?? null,
          metrage_reel:      entry.data.metrage_reel ?? null,
          commentaire:       entry.data.commentaire || '',
          note:               'Restauration undo (suppression annulée)',
        })
      });
      // Mettre à jour le redo avec le NOUVEL id retourné par l'API
      // car l'ancien id n'existe plus en base
      if (r && r.id) {
        // Corriger l'entrée redo qui vient d'être poussée dans doUndo
        const lastRedo = redoStack[redoStack.length - 1];
        if (lastRedo && lastRedo.action === 'delete') {
          lastRedo.data = { ...entry.data, id: r.id };
        }
      }
    }
    toast('Action annulée');
    await loadSaisies();
  } catch(e) { toast(e.message, 'error'); }
}
 
// ── Helpers date 24h ───────────────────────────────────────────
function dateToInputVal(dateStr) {
  // Convertit '01/04/2026 12:53:45' → {date:'2026-04-01', time:'12:53:45'}
  if (!dateStr) return { date: '', time: '' };
  const s = dateStr.replace(/C$/, '').trim();
  const m = s.match(/^(\d{2})\/(\d{2})\/(\d{4})\s+(\d{2}):(\d{2})(?::(\d{2}))?/);
  if (m) return { date: m[3]+'-'+m[2]+'-'+m[1], time: m[4]+':'+m[5]+':'+(m[6]!=null?m[6]:'00') };
  const m2 = s.match(/^(\d{4}-\d{2}-\d{2})(?:T(\d{2}):(\d{2})(?::(\d{2}))?)?/);
  if (m2) return { date: m2[1], time: (m2[2]&&m2[3]) ? m2[2]+':'+m2[3]+':'+(m2[4]!=null?m2[4]:'00') : '00:00:00' };
  return { date: '', time: '' };
}
 
function inputValToFrDate(dateVal, timeVal) {
  // Convertit '2026-04-01' + '12:53:45' → '01/04/2026 12:53:45'
  if (!dateVal) return datetime_now_fr();
  const [y, mo, d] = dateVal.split('-');
  const parts = String(timeVal || '00:00:00').split(':');
  const hh = (parts[0] || '00').padStart(2, '0');
  const mm = (parts[1] || '00').padStart(2, '0');
  const ss = (parts[2] != null ? parts[2] : '00').padStart(2, '0');
  return d+'/'+mo+'/'+y+' '+hh+':'+mm+':'+ss;
}
 
function datetime_now_fr() {
  const now = new Date();
  return String(now.getDate()).padStart(2,'0')+'/'+
         String(now.getMonth()+1).padStart(2,'0')+'/'+
         now.getFullYear()+' '+
         String(now.getHours()).padStart(2,'0')+':'+
         String(now.getMinutes()).padStart(2,'0')+':00';
}
 
function makeDateTimeFields(existingDateStr) {
  // Retourne {wrapper, getVal()} avec deux inputs date + time en 24h
  const { date: dv, time: tv } = dateToInputVal(existingDateStr);
  const dateI = h('input', { type: 'date', value: dv, lang: 'fr', style: { flex: '1' } });
  // IMPORTANT: input[type=time] peut afficher AM/PM selon OS/locale (iOS/Safari).
  // On force donc une saisie manuelle HH:MM (24h) via un input texte.
  const timeI = h('input', {
    type: 'text',
    inputmode: 'numeric',
    autocomplete: 'off',
    placeholder: 'HH:MM:SS',
    value: (String(tv || '00:00:00').slice(0,8) || ''),
    style: { width: '96px', fontFamily: 'monospace' }
  });
  timeI.setAttribute('maxlength', '8');

  function normalizeTime(raw){
    const s = String(raw||'').trim().replace(/[^\d:]/g,'');
    const digits = s.replace(/:/g,'');
    if(/^\d+$/.test(digits)){
      if(digits.length <= 4){
        const z = digits.padStart(4,'0');
        return z.slice(0,2)+':'+z.slice(2,4)+':00';
      }
      if(digits.length <= 6){
        const z = digits.padStart(6,'0');
        return z.slice(0,2)+':'+z.slice(2,4)+':'+z.slice(4,6);
      }
    }
    const m = s.match(/^(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?$/);
    if(m){
      const hh = String(m[1]).padStart(2,'0');
      const mm = String(m[2]).padStart(2,'0');
      const ss = m[3]!=null ? String(m[3]).padStart(2,'0') : '00';
      return hh+':'+mm+':'+ss;
    }
    if(/^\d{2}:\d{2}:\d{2}$/.test(s)) return s;
    return '';
  }
  function isValidHHMMSS(s){
    const m = String(s||'').match(/^(\d{2}):(\d{2}):(\d{2})$/);
    if(!m) return false;
    const hh = parseInt(m[1],10), mm = parseInt(m[2],10), ss = parseInt(m[3],10);
    return hh>=0 && hh<=23 && mm>=0 && mm<=59 && ss>=0 && ss<=59;
  }
  function getTimeVal(){
    const norm = normalizeTime(timeI.value);
    if(norm) timeI.value = norm;
    return isValidHHMMSS(timeI.value) ? timeI.value : null;
  }
  timeI.addEventListener('input', ()=>{
    let v = String(timeI.value||'').replace(/[^\d]/g,'').slice(0,6);
    if(v.length >= 5) v = v.slice(0,2)+':'+v.slice(2,4)+':'+v.slice(4);
    else if(v.length >= 3) v = v.slice(0,2)+':'+v.slice(2);
    timeI.value = v;
  });
  timeI.addEventListener('blur', ()=>{ getTimeVal(); });

  const wrapper = h('div', { style: { display:'flex', gap:'8px' } }, dateI, timeI);
  return { wrapper, getVal: () => {
    const t = getTimeVal();
    if(!t) return null;
    return inputValToFrDate(dateI.value, t);
  }};
}
 
// ── Modal générique (add + edit) ───────────────────────────────
// ── Recherche de dossier (modale de saisie) ─────────────────────
// Le numéro de dossier ne se tape plus librement : on cherche un dossier
// existant (planning, puis saisies de production). Une valeur tapée sans
// choisir dans la liste bloque l'enregistrement — une faute de frappe créait
// un dossier fantôme que plus rien ne rattachait.
const DOS_STATUTS = {attente:'En attente', en_cours:'En cours', termine:'Terminé'};
function creerRechercheDossier(prefill){
  const initial = String((prefill && prefill.no_dossier) || '').trim();
  const choix = {
    valeur: initial,
    client: String((prefill && prefill.client) || ''),
    designation: String((prefill && prefill.designation) || ''),
  };
  const input = h('input', {type:'text', autocomplete:'off', spellcheck:'false',
    placeholder:'Rechercher un dossier (n°, client…)', value: initial});
  const liste = h('div', {className:'dos-recherche-liste', role:'listbox', style:{display:'none'}});
  const aide = h('div', {className:'dos-recherche-aide'});
  const el = h('div', {className:'dos-recherche'}, input, liste, aide);
  let resultats = [], actif = -1, minuteur = null, jeton = 0, dernierTerme = '';

  const tape = () => input.value.trim();
  const estValide = () => tape() === '' || tape() === choix.valeur;
  function fermer(){ liste.style.display = 'none'; actif = -1; }
  function majAide(){
    if(!estValide()){
      aide.textContent = 'Choisissez un dossier dans la liste.';
      aide.classList.add('alerte');
      return;
    }
    aide.classList.remove('alerte');
    aide.textContent = tape() ? [choix.client, choix.designation].filter(Boolean).join(' · ') : '';
  }
  function peindre(){
    liste.innerHTML = '';
    if(!resultats.length){
      liste.appendChild(h('div', {className:'dos-recherche-vide'}, 'Dossier introuvable : « ' + dernierTerme + ' »'));
    }else{
      resultats.forEach((r, i) => {
        const item = h('div', {className:'dos-recherche-item' + (i === actif ? ' actif' : ''), role:'option'},
          h('span', {className:'dos-recherche-ref'}, r.no_dossier),
          h('span', {className:'dos-recherche-meta'}, [r.client, r.description].filter(Boolean).join(' · ')),
          r.statut ? h('span', {className:'dos-recherche-statut'}, DOS_STATUTS[r.statut] || r.statut) : null);
        // mousedown plutôt que click : le blur du champ ferme la liste avant le click.
        item.addEventListener('mousedown', e => { e.preventDefault(); choisir(r); });
        liste.appendChild(item);
      });
    }
    liste.style.display = '';
    const a = liste.querySelector('.actif');
    if(a && a.scrollIntoView) a.scrollIntoView({block:'nearest'});
  }
  function choisir(r){
    input.value = r.no_dossier;
    choix.valeur = r.no_dossier;
    choix.client = r.client || '';
    choix.designation = r.description || '';
    fermer();
    majAide();
  }
  function chercher(){
    clearTimeout(minuteur);
    majAide();
    const terme = tape();
    if(!terme || terme === choix.valeur){ fermer(); return; }
    minuteur = setTimeout(async () => {
      const j = ++jeton;
      try{
        const res = await api('/api/saisies/reassign/target-dossiers?q=' + encodeURIComponent(terme) + '&limit=12');
        if(j !== jeton) return;
        resultats = Array.isArray(res) ? res : [];
        dernierTerme = terme;
        actif = resultats.findIndex(r => r.no_dossier === terme);
        if(actif < 0 && resultats.length) actif = 0;
        peindre();
      }catch(err){
        if(j !== jeton) return;
        resultats = []; liste.innerHTML = '';
        liste.appendChild(h('div', {className:'dos-recherche-vide'}, err.message || 'Recherche impossible.'));
        liste.style.display = '';
      }
    }, 200);
  }
  input.addEventListener('input', chercher);
  input.addEventListener('focus', () => { if(!estValide()) chercher(); });
  input.addEventListener('keydown', e => {
    const ouverte = liste.style.display !== 'none';
    if(e.key === 'ArrowDown' || e.key === 'ArrowUp'){
      if(!ouverte || !resultats.length) return;
      e.preventDefault();
      actif = (e.key === 'ArrowDown')
        ? Math.min(resultats.length - 1, actif + 1)
        : Math.max(0, actif - 1);
      peindre();
    }else if(e.key === 'Enter'){
      if(ouverte && actif >= 0 && resultats[actif]){ e.preventDefault(); choisir(resultats[actif]); }
    }else if(e.key === 'Escape'){
      e.preventDefault(); e.stopPropagation();
      if(ouverte){ fermer(); return; }
      input.value = choix.valeur;
      majAide();
    }
  });
  input.addEventListener('blur', () => {
    setTimeout(() => {
      // Un numéro tapé en entier qui figure dans la liste vaut un choix.
      const exact = resultats.find(r => r.no_dossier === tape());
      if(tape() && tape() !== choix.valeur && exact) choisir(exact);
      fermer();
      majAide();
    }, 120);
  });
  majAide();
  return {
    el, input,
    // Message sous le champ plutôt qu'un toast : le toast redessine la page et
    // emporte la fenêtre ouverte, avec tout ce qui y a été saisi.
    signaler: msg => { aide.textContent = msg; aide.classList.add('alerte'); },
    etat: () => ({
      valide: estValide(),
      no_dossier: tape(),
      change: tape() !== initial,
      client: tape() ? choix.client : '',
      designation: tape() ? choix.designation : '',
    }),
  };
}

// ── Liste des opérations au style MySifa ─────────────────────────────
// Remplace l'affichage de la liste native (illisible, grise, sans repère)
// par une liste groupée par catégorie, filtrable au clavier : l'opérateur
// tape « 53 » ou « casse » puis Entrée. Le <select> d'origine reste dans le
// DOM, caché : c'est lui qui porte la valeur et déclenche « change », donc
// rien de ce qui le lit ne change.
const OP_PICKER_CATS = {
  production:'Production', calage:'Calage et changements', appro:'Approvisionnement',
  arret:'Arrêts', nettoyage:'Nettoyage et maintenance', technique:'Technique',
  pause:'Pauses', personnel:'Personnel et dossier', annulation:'Annulation',
  autre:'Autre', stock:'Mouvements stock',
};
const OP_PICKER_ORDRE = ['production','calage','appro','arret','nettoyage','technique',
  'pause','personnel','annulation','autre','stock'];
function _opNorm(s){
  return String(s||'').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g,'');
}
function buildOpPicker(sel, ops, stockCodes){
  const items = [];
  Object.entries(ops || {}).forEach(([code, cfg]) => {
    items.push({ code, label: cfg.label || '', cat: cfg.category || 'autre',
      sev: cfg.severity || 'info', value: code+'           '+(cfg.label || '') });
  });
  (stockCodes || []).forEach(o => items.push({ code:o.code, label:o.label, cat:'stock',
    sev:'info', value:o.code+'           '+o.label }));

  const wrap = h('div', { className:'op-picker' });
  const trigger = h('button', { type:'button', className:'op-picker-trigger',
    'aria-haspopup':'listbox', 'aria-expanded':'false' });
  wrap.appendChild(trigger);
  sel.style.display = 'none';
  wrap.appendChild(sel);

  let pop = null, champ = null, liste = null, visibles = [], actif = -1;

  function courant(){ return items.find(it => it.value === sel.value) || null; }
  function peindreTrigger(){
    trigger.textContent = '';
    const it = courant();
    if(!it){
      trigger.appendChild(h('span', { className:'op-picker-vide' }, 'Choisir une opération'));
    }else{
      trigger.appendChild(h('span', { className:'op-picker-code' }, it.code));
      trigger.appendChild(h('span', { className:'op-picker-lib' }, it.label));
    }
    const caret = h('span', { className:'op-picker-caret', 'aria-hidden':'true' });
    caret.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>';
    trigger.appendChild(caret);
  }
  function choisir(it){
    sel.value = it.value;
    sel.dispatchEvent(new Event('change', { bubbles:true }));
    peindreTrigger();
    fermer();
    trigger.focus();
  }
  function placer(){
    if(!pop) return;
    // La modal fermée emporte le bouton : la liste ouverte ne lui survit pas.
    if(!wrap.isConnected){ fermer(); return; }
    const r = trigger.getBoundingClientRect();
    const largeur = Math.max(r.width, 320);
    const bas = window.innerHeight - r.bottom - 12;
    const haut = r.top - 12;
    const vers_haut = bas < 260 && haut > bas;
    const maxH = Math.min(420, vers_haut ? haut : bas);
    pop.style.width = largeur + 'px';
    pop.style.left = Math.max(8, Math.min(r.left, window.innerWidth - largeur - 8)) + 'px';
    pop.style.maxHeight = maxH + 'px';
    if(vers_haut){ pop.style.top = ''; pop.style.bottom = (window.innerHeight - r.top + 6) + 'px'; }
    else { pop.style.bottom = ''; pop.style.top = (r.bottom + 6) + 'px'; }
  }
  function peindreListe(){
    const q = _opNorm(champ.value.trim());
    visibles = items.filter(it => !q || it.code.toLowerCase().startsWith(q) || _opNorm(it.label).includes(q));
    liste.textContent = '';
    if(!visibles.length){
      liste.appendChild(h('div', { className:'op-picker-rien' }, 'Aucune opération ne correspond.'));
      actif = -1; return;
    }
    // Un code tapé en entier passe devant : « 5 » ne doit pas choisir 50 à la place de 05.
    const exact = visibles.findIndex(it => it.code.toLowerCase() === q);
    const val = sel.value;
    if(actif < 0 || actif >= visibles.length) actif = 0;
    if(exact >= 0) actif = exact;
    else if(!q){ const i = visibles.findIndex(it => it.value === val); if(i >= 0) actif = i; }
    const ordre = OP_PICKER_ORDRE.concat([...new Set(visibles.map(v => v.cat))].filter(c => !OP_PICKER_ORDRE.includes(c)));
    ordre.forEach(cat => {
      const groupe = visibles.filter(v => v.cat === cat);
      if(!groupe.length) return;
      liste.appendChild(h('div', { className:'op-picker-groupe' }, OP_PICKER_CATS[cat] || cat));
      groupe.forEach(it => {
        const idx = visibles.indexOf(it);
        const ligne = h('div', {
          className:'op-picker-opt' + (idx === actif ? ' actif' : '') + (it.value === val ? ' choisi' : ''),
          role:'option', 'data-idx':String(idx),
        },
          h('span', { className:'op-picker-code' }, it.code),
          h('span', { className:'op-picker-lib' }, it.label),
          it.value === val ? h('span', { className:'op-picker-check' }, '✓') : null
        );
        ligne.addEventListener('mousedown', e => { e.preventDefault(); choisir(it); });
        ligne.addEventListener('mousemove', () => {
          if(actif === idx) return;
          actif = idx;
          liste.querySelectorAll('.op-picker-opt.actif').forEach(x => x.classList.remove('actif'));
          ligne.classList.add('actif');
        });
        liste.appendChild(ligne);
      });
    });
    const a = liste.querySelector('.op-picker-opt.actif');
    if(a) a.scrollIntoView({ block:'nearest' });
  }
  function surDehors(e){ if(pop && !pop.contains(e.target) && !wrap.contains(e.target)) fermer(); }
  function surScroll(e){ if(pop && !pop.contains(e.target)) placer(); }
  function ouvrir(){
    if(pop) return;
    champ = h('input', { type:'text', className:'op-picker-champ', placeholder:'Code ou libellé…',
      autocomplete:'off', spellcheck:'false' });
    liste = h('div', { className:'op-picker-liste', role:'listbox' });
    pop = h('div', { className:'op-picker-pop' }, champ, liste);
    document.body.appendChild(pop);
    actif = -1;
    placer();
    peindreListe();
    trigger.setAttribute('aria-expanded', 'true');
    wrap.classList.add('ouvert');
    champ.addEventListener('input', () => { actif = 0; peindreListe(); });
    champ.addEventListener('keydown', e => {
      if(e.key === 'ArrowDown' || e.key === 'ArrowUp'){
        e.preventDefault();
        if(!visibles.length) return;
        actif = e.key === 'ArrowDown' ? Math.min(visibles.length - 1, actif + 1) : Math.max(0, actif - 1);
        peindreListe();
      }else if(e.key === 'Enter'){
        e.preventDefault();
        if(visibles[actif]) choisir(visibles[actif]);
      }else if(e.key === 'Escape'){
        e.preventDefault(); e.stopPropagation();
        fermer(); trigger.focus();
      }else if(e.key === 'Tab'){
        fermer();
      }
    });
    document.addEventListener('mousedown', surDehors, true);
    window.addEventListener('scroll', surScroll, true);
    window.addEventListener('resize', placer);
    setTimeout(() => champ && champ.focus(), 0);
  }
  function fermer(){
    if(!pop) return;
    pop.remove(); pop = null; champ = null; liste = null;
    trigger.setAttribute('aria-expanded', 'false');
    wrap.classList.remove('ouvert');
    document.removeEventListener('mousedown', surDehors, true);
    window.removeEventListener('scroll', surScroll, true);
    window.removeEventListener('resize', placer);
  }
  trigger.addEventListener('click', e => { e.preventDefault(); pop ? fermer() : ouvrir(); });
  trigger.addEventListener('keydown', e => {
    if(e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' '){ e.preventDefault(); ouvrir(); }
    else if(/^[0-9a-zA-Z]$/.test(e.key)){
      // Taper directement le code sur le bouton ouvre la liste déjà filtrée.
      e.preventDefault(); ouvrir();
      setTimeout(() => { if(champ){ champ.value = e.key; actif = 0; peindreListe(); } }, 0);
    }
  });
  // Une valeur posée par le code (pré-remplissage, navigation entre saisies).
  sel.addEventListener('change', peindreTrigger);
  peindreTrigger();
  return wrap;
}

function buildSaisieForm(prefill, title, submitLabel, onSubmit, extraBtn) {
  const ops = S.OPS_CONFIG;
  const ops_list = S.filters.operators || [];
  const inputs = {};
 
  // Sélect opération -- prod codes + stock codes EP/SP/EM/SM
  const STOCK_CODES_UI = [
    { code:'EP', label:'Entrée Z1 (produit fini)' },
    { code:'SP', label:'Sortie produit fini' },
    { code:'EM', label:'Entrée matière première' },
    { code:'SM', label:'Sortie matière première' },
  ];
  const opSel = h('select', null,
    h('option', { value: '' }, '— Choisir une opération —'),
    ...Object.entries(ops).map(([code, cfg]) => {
      const opt = h('option', { value: code+'           '+cfg.label }, code+' — '+cfg.label);
      if (prefill && prefill.operation && prefill.operation.startsWith(code)) opt.selected = true;
      return opt;
    }),
    h('option', { disabled: true, style:'font-weight:600;color:var(--muted);background:var(--bg)' }, '── Mouvements stock ──'),
    ...STOCK_CODES_UI.map(o => {
      const opt = h('option', { value: o.code+'           '+o.label }, o.code+' — '+o.label);
      if (prefill && prefill.operation_code === o.code) opt.selected = true;
      return opt;
    })
  );
  const opPreview = h('div', { className: 'op-preview' });
  let stockRefCache = { code:null, items:[] };
  async function refreshStockRefDatalist(code){
    if(!['EP','SP','EM','SM'].includes(code)) return;
    if(stockRefCache.code === code && stockRefCache.items.length) return;
    try{
      const endpoint = (code==='EP'||code==='SP') ? '/api/stock/produits?limit=300' : '/api/stock/matieres';
      const data = await api(endpoint);
      const items = Array.isArray(data) ? data : (data.rows||[]);
      stockDatalist.innerHTML = '';
      items.forEach(it => {
        const ref = it.reference || '';
        if(!ref) return;
        const opt = h('option', { value: ref }, ref + (it.designation ? ' — '+it.designation : ''));
        stockDatalist.appendChild(opt);
      });
      stockRefCache = { code, items };
    }catch(_){}
    syncStockUniteSaisie();
  }

  // ── Unite de saisie des adhesifs (stock tenu au kilo) ────────────────────
  // L'operateur sort des palettes completes et remet en stock des cartons : un
  // « 1 » saisi sans unite vaudrait 1 kg au lieu de 1 200. Le selecteur
  // n'apparait que sur une reference adhesif dont le conditionnement est connu ;
  // la conversion qui fait foi est faite par /api/fabrication/saisie-stock.
  function _currentStockMatiere(){
    const code = (opSel.value || '').split(/\s+/)[0] || '';
    if(code !== 'EM' && code !== 'SM') return null;
    const ref = (stockRefInput.value || '').trim().toLowerCase();
    if(!ref) return null;
    const items = (stockRefCache.code === code) ? (stockRefCache.items || []) : [];
    return items.find(it => String(it.reference || '').trim().toLowerCase() === ref) || null;
  }
  function _uniteSaisieOptions(mat){
    if(!mat || String(mat.categorie || '').toLowerCase() !== 'adhesif') return [];
    if(Array.isArray(mat.unites_saisie) && mat.unites_saisie.length) return mat.unites_saisie;
    const out = ['kg'];
    if(Number(mat.kg_par_carton) > 0) out.push('carton');
    if(Number(mat.kg_par_palette || mat.unites_par_palette || 0) > 0) out.push('palette');
    return out;
  }
  function syncStockUniteSaisie(){
    const code = (opSel.value || '').split(/\s+/)[0] || '';
    const mat = _currentStockMatiere();
    const opts = _uniteSaisieOptions(mat);
    const show = opts.length > 1;
    stockUniteWrap.style.display = show ? '' : 'none';
    if(!show){ stockUniteSelect.innerHTML = ''; stockUniteHint.textContent = ''; return; }
    const labels = { kg:'Kilos', carton:'Cartons', palette:'Palettes' };
    // Meme regle de defaut que MyStock : sortie a la palette, entree au carton
    // (l'operateur remet en stock une palette entamee, il ne receptionne pas).
    const pref = (code === 'EM') ? ['carton','palette','kg'] : ['palette','carton','kg'];
    const defaut = pref.find(u => opts.includes(u)) || opts[0];
    const prev = stockUniteSelect.value;
    stockUniteSelect.innerHTML = '';
    opts.forEach(u => {
      const o = h('option', { value:u }, labels[u] || u);
      stockUniteSelect.appendChild(o);
    });
    stockUniteSelect.value = opts.includes(prev) ? prev : defaut;
    refreshStockUniteHint();
  }
  function refreshStockUniteHint(){
    const mat = _currentStockMatiere();
    const u = stockUniteSelect.value;
    if(!mat || u === 'kg'){ stockUniteHint.textContent = ''; return; }
    const f = (u === 'carton')
      ? Number(mat.kg_par_carton || 0)
      : Number(mat.kg_par_palette || mat.unites_par_palette || 0);
    if(!f){ stockUniteHint.textContent = ''; return; }
    const q = parseFloat(qteTI.value);
    const base = '1 ' + (u === 'palette' ? 'palette' : 'carton') + ' = ' + f.toLocaleString('fr-FR') + ' kg';
    stockUniteHint.textContent = (!q || q <= 0)
      ? base
      : (base + ' · soit ' + (q * f).toLocaleString('fr-FR') + ' kg');
  }
  function updateFormForOp(){
    const raw = opSel.value || '';
    const code = raw.split(/\s+/)[0] || '';
    const isStock = ['EP','SP','EM','SM'].includes(code);
    const cfg = ops[code];
    // Preview label
    if(isStock){
      opPreview.textContent = 'Mouvement stock';
    } else {
      opPreview.textContent = cfg
        ? (cfg.severity==='critique'?'Critique':cfg.severity==='attention'?'Attention':(OP_PICKER_CATS[cfg.category]||cfg.category||''))
        : '';
    }
    // Toggle prod-only / stock-only rows
    const formEl = opSel.closest('.add-row-form');
    if(formEl){
      formEl.querySelectorAll('[data-role="prod-only"]').forEach(el=>{ el.style.display = isStock ? 'none' : ''; });
      formEl.querySelectorAll('[data-role="stock-only"]').forEach(el=>{ el.style.display = isStock ? '' : 'none'; });
    }
    // Defaults for stock
    if(isStock){
      // EM/SM = matiere premiere : plus de notion d'emplacement.
      const isMPCode = (code === 'EM' || code === 'SM');
      if(formEl){
        formEl.querySelectorAll('[data-role="stock-empl"]').forEach(el=>{ el.style.display = isMPCode ? 'none' : ''; });
      }
      if(isMPCode) stockEmplacementInput.value = '';
      if(code === 'EP' && !stockEmplacementInput.value) stockEmplacementInput.value = 'Z1';
      if(code !== 'EP' && stockEmplacementInput.value === 'Z1') stockEmplacementInput.value = '';
      refreshStockRefDatalist(code);
      syncStockUniteSaisie();
    } else {
      stockUniteWrap.style.display = 'none';
    }
    appliquerChampsSelonOperation(formEl, code, isStock);
  }
  // Champs qui n'ont de sens que pour certaines opérations. Le métrage ne se
  // relève qu'au début (01) et à la fin (89) d'un dossier ; l'annulation (90)
  // porte les deux compteurs du cycle. Arrivée et départ (86/87) n'ont pas de
  // dossier.
  function appliquerChampsSelonOperation(formEl, code, isStock){
    if(!formEl) return;
    const montrer = (role, oui) => formEl.querySelectorAll('[data-role="'+role+'"]')
      .forEach(el => { el.style.display = oui ? '' : 'none'; });
    const debut = !isStock && CODES_CPT_DEBUT.has(code);
    const fin   = !isStock && CODES_CPT_FIN.has(code);
    montrer('cpt-debut', debut);
    montrer('cpt-fin', fin);
    montrer('metrage-compteurs', debut || fin);
    // Le compteur relevé : sur toute opération de calage (changements
    // d'outil) et sur la reprise de production qui ferme un calage — ou dès
    // que la saisie en porte déjà un.
    const cat = ((ops && ops[code]) || {}).category || '';
    montrer('cpt-releve', !isStock && !debut && !fin
      && (cat === 'calage' || code === '03' || code === '88' || compteurAvant != null));
    montrer('dossier', !CODES_PERSONNEL.has(code));
    montrer('fin-dossier', !isStock && code === CODE_FIN_DOS);
  }
  opSel.addEventListener('change', updateFormForOp);
  // Init si prefill == stock code
  setTimeout(updateFormForOp, 0);
  // Déclencher preview si pré-rempli
  if (prefill && prefill.operation) {
    const m = prefill.operation.match(/^(\d+)/);
    const code = (m && m[1]) ? m[1] : null;
    const cfg = code && ops[code];
    if (cfg) opPreview.textContent = cfg.severity==='critique'?'🔴 Critique':cfg.severity==='attention'?'🟡 Attention':'🟢 '+cfg.category;
  }
 
  // Opérateur
  let opField;
  if (isAdmin(S.user)) {
    opField = h('select', null,
      h('option', { value: '' }, '— Choisir —'),
      ...ops_list.map(o => {
        const opt = h('option', { value: o }, opName(o));
        if (o === ((prefill && prefill.operateur) ? prefill.operateur : '')) opt.selected = true;
        return opt;
      })
    );
  } else {
    // Pour fabrication: utiliser nom si operateur_lie n'est pas défini
    const userOp = (S.user && (S.user.operateur_lie || S.user.nom)) || '';
    opField = h('input', { type: 'text', value: userOp });
    opField.disabled = true;
  }
 
  // Date 24h
  const { wrapper: dateWrapper, getVal: getDateVal } = makeDateTimeFields((prefill && prefill.date_operation) ? prefill.date_operation : '');
 
  const machI  = h('input', { type: 'text', placeholder: 'ex: 1 - COHESIO 1', value: (prefill && prefill.machine) ? prefill.machine : '' });
  const dosPicker = creerRechercheDossier(prefill);
  const dosI   = dosPicker.input;
  const qteTI  = h('input', { type: 'number', placeholder: '0',                value: (prefill && prefill.quantite_traitee!=null)   ? prefill.quantite_traitee   : 0 });
  const noteI  = h('input', { type: 'text', placeholder: 'Raison (optionnel)',  value: '' });
  const commentaireI = h('input', { type: 'text', placeholder: 'Observation, remarque...', value: (prefill && prefill.commentaire) ? prefill.commentaire : '' });
  const metrageReelI      = h('input', { type: 'number', placeholder: '0', value: (prefill && prefill.metrage_reel!=null)        ? prefill.metrage_reel        : '' });
  const metrageDebutI     = h('input', { type: 'number', placeholder: '0', value: (prefill && prefill.metrage_total_debut!=null) ? prefill.metrage_total_debut : '' });
  const metrageFinI       = h('input', { type: 'number', placeholder: '0', value: (prefill && prefill.metrage_total_fin!=null)   ? prefill.metrage_total_fin   : '' });
  // Compteur relevé en cours de dossier : changement d'outil (plaque,
  // contre-partie, magnétique…) et « Production » qui ferme un calage.
  // Sur une ligne de calage (hors changement d'outil), le relevé est celui
  // du « Production » qui ferme le calage : c'est lui que le serveur corrige
  // (_ligne_du_compteur) et lui qui fait le métrage de calage.
  const releveFinCalage = !!(prefill && (prefill.operation_category||'') === 'calage'
    && !prefill.changement_outil && prefill._fin_calage && prefill._fin_calage.ctr != null);
  const compteurAvant = releveFinCalage ? Number(prefill._fin_calage.ctr)
    : (prefill && prefill.metrage_compteur!=null && prefill.metrage_compteur!=='') ? Number(prefill.metrage_compteur) : null;
  const metrageCompteurI  = h('input', { type: 'number', placeholder: '0', min: '0', step: '1', value: compteurAvant!=null ? compteurAvant : '' });
  // Changement d'outil qui ferme un calage : son propre compteur, plus celui
  // du « Production » qui suit, d'où sort le métrage de calage.
  const finCalageOutil = !!(prefill && (prefill.operation_category||'') === 'calage'
    && prefill.changement_outil && prefill._fin_calage && prefill._fin_calage.ctr != null);
  const finCalageAvant = finCalageOutil ? Number(prefill._fin_calage.ctr) : null;
  const compteurFinCalageI = h('input', { type: 'number', placeholder: '0', min: '0', step: '1', value: finCalageAvant!=null ? finCalageAvant : '' });
  // Fin de production : le choix de l'opérateur (« Dossier terminé » / « À
  // reprendre plus tard ») se corrige ici ; le serveur rejoue planning et série.
  const finDossierAvant = (prefill && prefill.fin_dossier!=null && prefill.fin_dossier!=='') ? String(Number(prefill.fin_dossier)) : '';
  const finDossierSel = h('select', null,
    h('option', { value: '' }, '— Non renseigné —'),
    h('option', { value: '1' }, 'Dossier terminé (clôturé)'),
    h('option', { value: '0' }, 'À reprendre plus tard')
  );
  finDossierSel.value = finDossierAvant;

  // -- Stock EP/SP/EM/SM : inputs specifiques --
  const stockRefInput = h('input', { type:'text', placeholder:'Ref produit ou matiere', list:'stock-ref-datalist-'+Math.random().toString(36).slice(2,7) });
  const stockDatalistId = stockRefInput.getAttribute('list');
  const stockDatalist = h('datalist', { id: stockDatalistId });
  const stockEmplacementInput = h('input', { type:'text', placeholder:'ex: Z1', value:'' });
  // Selecteur d'unite de saisie (adhesifs uniquement, masque par defaut).
  const stockUniteSelect = h('select', null);
  const stockUniteHint = h('div', { style:'font-size:11px;color:var(--muted);margin-top:4px' });
  const stockUniteWrap = h('div', { 'data-role':'stock-unite', style:{display:'none'} },
    h('label', null, 'Unite de saisie'),
    stockUniteSelect,
    stockUniteHint
  );
  stockUniteSelect.addEventListener('change', refreshStockUniteHint);
  stockRefInput.addEventListener('input', syncStockUniteSaisie);
  stockRefInput.addEventListener('change', syncStockUniteSaisie);
  qteTI.addEventListener('input', refreshStockUniteHint);
  inputs.metrage_reel         = metrageReelI;
  inputs.metrage_total_debut  = metrageDebutI;
  inputs.metrage_total_fin    = metrageFinI;
 
  const form = h('div', { className: 'add-row-form' },
      h('button',{type:'button',className:'add-row-close',title:'Fermer',onClick:(e)=>{e.stopPropagation();closeModal();}},'×'),
      // Header (sert aussi de zone "grab" pour déplacer la fenêtre)
      (title && typeof title === 'object' && title.nodeType)
        ? h('div',{className:'add-row-header'}, title)
        : (title && title.tagName)
          ? h('div',{className:'add-row-header'}, title)
          : h('div',{className:'add-row-header'}, h('h3', null, title)),
      h('div', { className: 'form-row' },
        h('div', null, h('label', null, 'Opération *'), buildOpPicker(opSel, ops, STOCK_CODES_UI), opPreview),
        h('div', null, h('label', null, 'Opérateur *'), opField)
      ),
      h('div', { className: 'form-row' },
        h('div', null, h('label', null, 'Date & heure (JJ/MM/AAAA HH:MM:SS)'), dateWrapper),
        h('div', null, h('label', null, 'Machine'), machI)
      ),
      h('div', { className: 'form-row', 'data-role':'dossier' },
        h('div', null, h('label', null, 'No Dossier'), dosPicker.el)
      ),
      h('div', { className: 'form-row', 'data-role':'stock-only', style:{display:'none'} },
        h('div', null,
          h('label', null, 'Référence produit / matière *'),
          stockRefInput,
          stockDatalist
        ),
        // Emplacement : produits finis uniquement. Les matieres premieres (EM/SM)
        // ne se gerent plus par emplacement, le champ est masque pour ces codes.
        h('div', { 'data-role':'stock-empl' },
          h('label', null, 'Emplacement'),
          stockEmplacementInput
        ),
        stockUniteWrap
      ),
      h('div', { className: 'form-row' },
        h('div', null, h('label', null, 'Qté traitée'), qteTI),
        h('div', null, h('label', null, 'Note'), noteI)
      ),
      // « Métrage réel » n'est plus affiché : c'est le compteur de fin, que la
      // saisie opérateur recopie déjà dans cette colonne (compatibilité).
      h('div', { className: 'form-row', 'data-role':'metrage-compteurs', style:{display:'none'} },
        h('div', { 'data-role':'cpt-debut' },
          h('label', null, 'Compteur début (m)'),
          metrageDebutI
        ),
        h('div', { 'data-role':'cpt-fin' },
          h('label', null, 'Compteur fin (m)'),
          metrageFinI
        )
      ),
      h('div', { className: 'form-row', 'data-role':'cpt-releve', style:{display:'none'} },
        h('div', null,
          h('label', null, releveFinCalage ? 'Compteur à la fin du calage (m)' : 'Compteur relevé (m)'),
          metrageCompteurI
        ),
        finCalageOutil
          ? h('div', null,
              h('label', null, 'Compteur à la fin du calage (m)'),
              compteurFinCalageI)
          : h('div', { style:{fontSize:'12px',color:'var(--muted)',alignSelf:'end',paddingBottom:'10px'} },
              'Compteur machine noté au changement ou à la fin du calage. Le commentaire suit la correction.')
      ),
      h('div', { className: 'form-row', 'data-role':'fin-dossier', style:{display:'none'} },
        h('div', { style:{ gridColumn:'span 2' } },
          h('label', null, 'Fin de dossier'),
          finDossierSel
        )
      ),
      h('div', { className: 'form-row', 'data-role':'prod-only' },
        h('div', { style:{ gridColumn:'span 2' } },
          h('label', null, 'Commentaire'),
          commentaireI
        )
      ),
      h('div', { className: 'form-actions' },
        extraBtn || h('div', null), // bouton gauche (ex: Supprimer)
        h('div', { style: { display:'flex', gap:'8px' } },
          h('button', { className: 'btn-ghost', onClick: closeModal }, 'Annuler'),
          h('button', { className: 'btn-sm', onClick: () => {
            const opVal = opSel.value;
            if (!opVal) { toast('Sélectionnez une opération', 'error'); return; }
            const opText = opVal.replace('           ', ' ');
            const code = opVal.split(/\s+/)[0] || '';
            const dtVal = getDateVal();
            if(!dtVal){ toast('Heure invalide (format HH:MM:SS, 24h)', 'error'); return; }
            const estPers = CODES_PERSONNEL.has(code);
            const dosEtat = dosPicker.etat();
            if(!estPers && !dosEtat.valide){
              dosPicker.signaler('Dossier introuvable — choisissez un dossier dans la liste.');
              dosI.focus();
              return;
            }
            // ── Route stock EP/SP/EM/SM vers /api/fabrication/saisie-stock ──
            if(['EP','SP','EM','SM'].includes(code)){
              const stockRef = (stockRefInput.value||'').trim();
              const noDossier = (dosI.value||'').trim();
              const qte = parseFloat(qteTI.value) || 0;
              const empl = (stockEmplacementInput.value||'').trim();
              if(!stockRef){ toast('Reference produit / matiere requise','error'); return; }
              if(!noDossier){ toast('No dossier obligatoire pour un mouvement stock','error'); return; }
              if(qte <= 0){ toast('Quantite doit etre positive','error'); return; }
              const stockBody = {
                code, no_dossier: noDossier, quantite: qte,
                note: (noteI.value||'').trim() || null,
                date_operation: dtVal,
                machine: (machI.value||'').trim() || null,
              };
              if(code === 'EP' || code === 'SP'){
                stockBody.produit_reference = stockRef;
                stockBody.emplacement = empl || (code==='EP' ? 'Z1' : '');
              } else {
                // Matiere premiere : aucun emplacement transmis (notion supprimee).
                // L'unite de saisie n'est envoyee que si le selecteur est visible
                // (adhesif au conditionnement connu) ; le serveur convertit.
                stockBody.matiere_reference = stockRef;
                if(stockUniteWrap.style.display !== 'none' && stockUniteSelect.value){
                  stockBody.unite_saisie = stockUniteSelect.value;
                }
              }
              (async ()=>{
                try{
                  await api('/api/fabrication/saisie-stock', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(stockBody) });
                  toast('Saisie stock ajoutee');
                  closeModal();
                  await loadSaisies();
                }catch(e){ toast(e.message||'Erreur','error'); }
              })();
              return;
            }
            const corps = {
              operation:          opText,
              operateur:          opField.value || '',
              date_operation:     dtVal,
              machine:            machI.value  || '',
              no_dossier:         estPers ? '' : dosEtat.no_dossier,
              quantite_traitee:   parseFloat(qteTI.value) || 0,
              note:               noteI.value  || '',
              commentaire:       commentaireI.value || '',
            };
            // Le client suit le dossier choisi ; sans dossier, plus de client.
            if(estPers){ corps.client = ''; corps.designation = ''; }
            else if(dosEtat.change){ corps.client = dosEtat.client; corps.designation = dosEtat.designation; }
            // Un champ masqué n'est pas envoyé : la valeur en base reste intacte.
            const nombre = el => { const v = parseFloat(el && el.value ? el.value : ''); return (isFinite(v) && v !== 0) ? v : null; };
            if(CODES_CPT_DEBUT.has(code)) corps.metrage_total_debut = nombre(metrageDebutI);
            if(CODES_CPT_FIN.has(code)){
              corps.metrage_total_fin = nombre(metrageFinI);
              if(corps.metrage_total_fin != null) corps.metrage_reel = corps.metrage_total_fin;
            }
            // Compteur relevé : envoyé seulement s'il est visible et a changé.
            const blocReleve = form.querySelector('[data-role="cpt-releve"]');
            if(blocReleve && blocReleve.style.display !== 'none'){
              const brut = String(metrageCompteurI.value||'').trim();
              const v = brut === '' ? null : parseFloat(brut);
              if(brut !== '' && (!isFinite(v) || v < 0)){ toast('Compteur invalide — un nombre de mètres.', 'error'); return; }
              if(v !== compteurAvant) corps.metrage_compteur = v;
              if(finCalageOutil){
                const b2 = String(compteurFinCalageI.value||'').trim();
                const v2 = b2 === '' ? null : parseFloat(b2);
                if(b2 !== '' && (!isFinite(v2) || v2 < 0)){ toast('Compteur invalide — un nombre de mètres.', 'error'); return; }
                if(v2 != null && v2 !== finCalageAvant) corps.compteur_fin_calage = v2;
              }
            }
            // Envoyé seulement s'il change : le serveur rejoue alors planning et série.
            if(code === CODE_FIN_DOS && finDossierSel.value !== '' && finDossierSel.value !== finDossierAvant){
              if(estPers || !dosEtat.no_dossier){ toast('Fin de dossier : un dossier est requis.', 'error'); return; }
              corps.fin_dossier = finDossierSel.value === '1';
            }
            onSubmit(corps);
          }}, submitLabel)
        )
      )
    )
  ;
  const modal = h('div', { className: 'add-row-modal', onClick: e => { if (e.target === modal) closeModal(); } }, form);
  modal._formEl = form;
  return modal;
}
 
function getVisibleSaisiesRowsForNav(){
  // Base : déjà filtré côté API (/api/saisies + filtres). Ici on applique
  // tri, enrichissements UI et bascules d'affichage : on ne navigue que sur
  // les lignes que l'on voit.
  const d = S.saisies;
  if(!d) return [];
  let rows = (d.rows || []).slice();
  // Même calcul de durées que le tableau.
  try{ rows = saisiesAvecDurees(rows); }catch(e){}
  const aff = saisiesAffichage();
  rows = rows.filter(r=>saisieVisible(r, aff));
  if(S.sortState && S.sortState.col) rows = sortRows(rows, S.sortState.col, S.sortState.asc);
  return rows;
}

// ── Navigation entre saisies ────────────────────────────────────
// Saisie de production, mouvement de stock ou alerte validée : chaque ligne
// a sa fenêtre, mais ‹ / › et Ctrl+← / Ctrl+→ parcourent la liste affichée
// d'une fenêtre à l'autre. L'identité passe par saisieSelKey : un mouvement
// de stock peut porter le même id numérique qu'une saisie de production.
function ouvrirLigneSaisie(row){
  if(!row) return;
  fermerFenetresSaisie();
  if(row.kind==='alert_ack') _openAlertAckViewer(row);
  else if(row.kind==='stock_pf'||row.kind==='stock_mp') openEditStockModal(row);
  else openEditModal(row);
}
function fermerFenetresSaisie(){
  try{ closeModal(); }catch(_){}
  try{ document.querySelectorAll('.add-row-modal').forEach(m=>m.remove()); }catch(_){}
  try{ if(window.MysifaAckViewer) window.MysifaAckViewer.close(); }catch(_){}
  S._saisieNavCourante = null;
}
function navSaisie(row){
  const list = getVisibleSaisiesRowsForNav();
  const total = list.length;
  const cle = saisieSelKey(row);
  const i = total ? list.findIndex(r=>String(saisieSelKey(r))===String(cle)) : -1;
  return {
    libelle: (i>=0 ? String(i+1) : '—') + '/' + String(total),
    prec: (total && i>=0) ? list[(i - 1 + total) % total] : null,
    suiv: (total && i>=0) ? list[(i + 1) % total] : null,
  };
}
function compteurNavSaisie(row){
  const nav = navSaisie(row);
  return h('span',{className:'add-row-counter',title:'Ctrl+← / Ctrl+→'},
    h('button',{type:'button',className:'add-row-nav-btn',title:'Précédente (Ctrl+←)',onClick:(e)=>{e.stopPropagation(); ouvrirLigneSaisie(nav.prec);}},'‹'),
    h('span',null,nav.libelle),
    h('button',{type:'button',className:'add-row-nav-btn',title:'Suivante (Ctrl+→)',onClick:(e)=>{e.stopPropagation(); ouvrirLigneSaisie(nav.suiv);}},'›')
  );
}
// Un seul écouteur clavier pour toutes les fenêtres : il lit la ligne
// ouverte dans S, et ne fait rien quand aucune fenêtre de saisie n'est là.
function attachSaisieNav(row){
  S._saisieNavCourante = row;
  if(window.__saisieNavClavier) return;
  window.__saisieNavClavier = true;
  document.addEventListener('keydown', (e)=>{
    if(!e || !e.ctrlKey || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return;
    const row = S._saisieNavCourante;
    if(!row) return;
    const ouverte = document.querySelector('.add-row-modal') || document.getElementById('mysifa-ack-viewer-overlay');
    if(!ouverte){ S._saisieNavCourante = null; return; }
    const nav = navSaisie(row);
    const cible = e.key === 'ArrowRight' ? nav.suiv : nav.prec;
    if(!cible) return;
    e.preventDefault();
    e.stopPropagation();
    ouvrirLigneSaisie(cible);
  }, true);
}

function attachModalDrag(modal){
  const form = modal && modal._formEl ? modal._formEl : (modal ? modal.querySelector('.add-row-form') : null);
  if(!form) return;
  // Appliquer la dernière position (si l'utilisateur a déjà déplacé la fenêtre)
  try{
    if(S && S._saisieModalPos && isFinite(S._saisieModalPos.left) && isFinite(S._saisieModalPos.top)){
      form.style.position = 'fixed';
      form.style.margin = '0';
      form.style.left = S._saisieModalPos.left + 'px';
      form.style.top  = S._saisieModalPos.top + 'px';
      form.style.transform = 'none';
    }
  }catch(e){}
  let dragging = false;
  let sx = 0, sy = 0, startLeft = 0, startTop = 0;
  const onMove = (e)=>{
    if(!dragging) return;
    const dx = e.clientX - sx;
    const dy = e.clientY - sy;
    const left = (startLeft + dx);
    const top  = (startTop  + dy);
    form.style.left = left + 'px';
    form.style.top  = top  + 'px';
    try{ S._saisieModalPos = { left, top }; }catch(_){}
  };
  const onUp = ()=>{
    if(!dragging) return;
    dragging = false;
    document.removeEventListener('mousemove', onMove, true);
    document.removeEventListener('mouseup', onUp, true);
  };
  const onDown = (e)=>{
    // Drag uniquement si on clique sur une zone qui n'est pas un champ/bouton.
    const t = e.target;
    if(t && (t.closest && t.closest('input,select,textarea,button'))) return;
    // Laisser la sélection de texte dans un champ intacte.
    if(e.button !== 0) return;
    const r = form.getBoundingClientRect();
    // Passer en position fixe pour pouvoir bouger, sans dépendre du flex-center.
    form.style.position = 'fixed';
    form.style.margin = '0';
    form.style.left = r.left + 'px';
    form.style.top  = r.top  + 'px';
    form.style.transform = 'none';
    dragging = true;
    sx = e.clientX; sy = e.clientY;
    startLeft = r.left; startTop = r.top;
    try{ S._saisieModalPos = { left: startLeft, top: startTop }; }catch(_){}
    document.addEventListener('mousemove', onMove, true);
    document.addEventListener('mouseup', onUp, true);
    e.preventDefault();
  };
  form.addEventListener('mousedown', onDown, true);
  modal._dragDownHandler = onDown;
  modal._dragMoveHandler = onMove;
  modal._dragUpHandler = onUp;
}
 
function closeModal() {
  try{
    const m = document.querySelector('.add-row-modal');
    if(m && m._navKeyHandler){
      try{ document.removeEventListener('keydown', m._navKeyHandler, true); }catch(e){}
    }
    if(m && m._dragDownHandler){
      try{
        const form = m._formEl || m.querySelector('.add-row-form');
        if(form) form.removeEventListener('mousedown', m._dragDownHandler, true);
      }catch(e){}
      try{ document.removeEventListener('mousemove', m._dragMoveHandler, true); }catch(e){}
      try{ document.removeEventListener('mouseup', m._dragUpHandler, true); }catch(e){}
    }
    if(m) m.remove();
  }catch(e){}
}
 
function openAddModal(templateRow) {
  try{
    const m = document.querySelector('.add-row-modal');
    if(m) m.remove();
  }catch(e){}
  const modal = buildSaisieForm(
    templateRow,
    '➕ Ajouter une saisie',
    '✓ Ajouter',
    async (body) => { await addSaisie(body); }
  );
  document.getElementById('root').appendChild(modal);
}
 
// ── openEditStockModal : modal dedie EP/SP/EM/SM ────────────────
// Edite les champs surs (note, no_dossier, ref_bl) via PATCH
// /api/fabrication/saisie-stock/{kind}/{id}, ou supprime via DELETE.
// Les champs verrouilles (quantite, produit/matiere, emplacement, laize)
// necessitent supprimer + recreer.
// v2.3.43 : ouvre le viewer partagé pour une ligne kind='alert_ack'
// (module externe static/mysifa_ack_viewer.js déjà chargé par prod_page.py).
function _openAlertAckViewer(row){
  if(!row || row.kind !== 'alert_ack') return;
  if(!window.MysifaAckViewer || typeof window.MysifaAckViewer.open !== 'function'){
    if(window.console) window.console.warn('[alert-ack] MysifaAckViewer non chargé — vérifier prod_page.py.');
    return;
  }
  let params = {}, responses = {};
  try { params    = JSON.parse(row._alert_params    || '{}'); } catch(_) {}
  try { responses = JSON.parse(row._alert_responses || '{}'); } catch(_) {}
  const items = (params && params.checklist && Array.isArray(params.checklist.items))
    ? params.checklist.items : [];
  window.MysifaAckViewer.open({
    alert_nom      : row._alert_nom || row.operation || 'Alerte',
    responses      : responses,
    checklist_items: items,
    comment        : row._alert_comment || '',
    machine        : row.machine || '',
    date           : row.date_operation || '',
    operateur      : row.operateur || row.operateur_nom || '',
    no_dossier     : row.no_dossier || '',
    nav            : (()=>{ const n = navSaisie(row); return {
      libelle: n.libelle,
      prec: ()=>ouvrirLigneSaisie(n.prec),
      suiv: ()=>ouvrirLigneSaisie(n.suiv),
    }; })(),
  });
  attachSaisieNav(row);
}

function openEditStockModal(row){
  try{ const m=document.querySelector('.add-row-modal'); if(m) m.remove(); }catch(e){}
  const kind = row.kind; // stock_pf | stock_mp
  const code = row.operation_code || '';
  const codeLabel = ({EP:'Entree Z1',SP:'Sortie produit fini',EM:'Entree matiere',SP:'Sortie produit fini',SM:'Sortie matiere'})[code] || code;
  const isMP = (kind === 'stock_mp');

  const overlay = h('div',{className:'add-row-modal',style:{position:'fixed',inset:'0',background:'rgba(0,0,0,.5)',display:'flex',alignItems:'center',justifyContent:'center',zIndex:9999}});
  const box = h('div',{style:{background:'var(--card)',border:'1px solid var(--border)',borderRadius:'12px',padding:'22px',width:'min(560px,92vw)',maxHeight:'86vh',overflow:'auto',boxShadow:'0 12px 40px rgba(0,0,0,.35)'}});

  // Titre + badge lettres (meme teinte violet pastel pour tous les codes stock)
  const badgeColor = '#c4b5fd';
  const badgeBg = 'rgba(196,181,253,.22)';
  box.appendChild(h('div',{style:{display:'flex',alignItems:'center',gap:'10px',marginBottom:'6px'}},
    h('span',{style:{padding:'3px 10px',borderRadius:'8px',background:badgeBg,color:badgeColor,fontWeight:'700',fontFamily:'monospace',fontSize:'13px'}},code),
    h('h3',{style:{margin:0,flex:'1'}},codeLabel),
    compteurNavSaisie(row)
  ));
  box.appendChild(h('div',{style:{color:'var(--muted)',fontSize:'12px',marginBottom:'16px'}},
    (row.produit_reference||row.matiere_reference||'') + ' · ' +
    (row.produit_designation||row.matiere_designation||'') + ' · qte ' + (row.quantite_traitee||0)
  ));

  // Champs editables
  const fields = [];
  function addField(label, key, placeholder=''){
    const wrap = h('div',{style:{marginBottom:'12px'}});
    wrap.appendChild(h('label',{style:{display:'block',fontSize:'11px',fontWeight:'600',color:'var(--muted)',textTransform:'uppercase',letterSpacing:'.5px',marginBottom:'4px'}}, label));
    const inp = h('input',{type:'text',value:row[key]||'',placeholder:placeholder,style:{width:'100%',padding:'10px 12px',border:'1px solid var(--border)',borderRadius:'8px',background:'var(--bg)',color:'var(--text)',fontSize:'13px'}});
    wrap.appendChild(inp);
    box.appendChild(wrap);
    fields.push({key, inp});
  }
  addField('Dossier (no_dossier)','no_dossier','ex: 26000123');
  if(isMP){
    addField('Ref BL','ref_bl','Bordereau de livraison');
  }
  addField('Note','note','');

  // Operateur (admin uniquement) - reassigner la saisie a un autre operateur
  let operateurSel = null;
  if(isAdmin(S.user)){
    const wrap = h('div',{style:{marginBottom:'12px'}});
    wrap.appendChild(h('label',{style:{display:'block',fontSize:'11px',fontWeight:'600',color:'var(--muted)',textTransform:'uppercase',letterSpacing:'.5px',marginBottom:'4px'}}, 'Opérateur'));
    const opsList = (S.filters && S.filters.operators) || [];
    const currentOp = String(row.operateur || row.operateur_nom || '');
    operateurSel = h('select',{style:{width:'100%',padding:'10px 12px',border:'1px solid var(--border)',borderRadius:'8px',background:'var(--bg)',color:'var(--text)',fontSize:'13px'}},
      h('option',{value:''}, '— Choisir —'),
      ...opsList.map(o => {
        const opt = h('option',{value:o}, opName(o));
        if(o === currentOp) opt.selected = true;
        return opt;
      })
    );
    // Si l'operateur actuel n'est pas dans la liste, l'ajouter pour ne pas le perdre
    if(currentOp && !opsList.includes(currentOp)){
      const opt = h('option',{value:currentOp}, opName(currentOp) + ' (actuel)');
      opt.selected = true;
      operateurSel.appendChild(opt);
    }
    wrap.appendChild(operateurSel);
    box.appendChild(wrap);
  }

  // Info fields non editables
  const lockedInfo = h('div',{style:{marginTop:'8px',padding:'10px 12px',background:'rgba(148,163,184,.06)',border:'1px solid var(--border)',borderRadius:'8px',fontSize:'12px',color:'var(--muted)',lineHeight:'1.6'}},
    'Quantite, ' + (isMP?'matiere, laize':'produit fini, emplacement') + ' non modifiables ici. Pour les changer : supprimer puis recreer.'
  );
  box.appendChild(lockedInfo);

  // Actions
  const actions = h('div',{style:{display:'flex',justifyContent:'space-between',alignItems:'center',marginTop:'20px',gap:'12px'}});
  const delBtn = h('button',{className:'btn-danger',style:{padding:'10px 16px',borderRadius:'8px',fontWeight:'600'}},'Supprimer');
  delBtn.addEventListener('click', async ()=>{
    // Une entree FSC n'est pas effacee : le serveur la compense par une sortie
    // tracee, parce que l'enregistrement doit survivre 5 ans. Annoncer
    // « supprimee » serait faux, et l'operateur chercherait ensuite une ligne
    // disparue qui est toujours la.
    const estFsc = !!(row.fsc || row.fsc_requis);
    const question = estFsc
      ? 'Annuler cette entree FSC ? Une sortie de meme quantite sera enregistree.\n'
        + 'L entree restera visible dans l historique : les enregistrements FSC '
        + 'doivent etre conserves 5 ans.'
      : 'Supprimer cette saisie stock ? Le stock sera restaure a la valeur precedente.';
    if(!(await prodConfirmerTexte(question,{title:estFsc?'Annuler l\'entrée FSC':'Supprimer la saisie stock',confirmLabel:estFsc?'Annuler l\'entrée':'Supprimer',danger:true}))) return;
    try{
      const res = await api('/api/fabrication/saisie-stock/'+kind+'/'+row.id,{method:'DELETE'});
      toast((res && res.message) ? res.message : 'Saisie supprimee');
      overlay.remove();
      await loadSaisies();
    }catch(e){ toast(e.message||'Erreur suppression','danger'); }
  });
  const rightWrap = h('div',{style:{display:'flex',gap:'8px'}});
  const cancelBtn = h('button',{style:{padding:'10px 16px',borderRadius:'8px',background:'transparent',border:'1px solid var(--border)',color:'var(--text2)',cursor:'pointer'}},'Annuler');
  cancelBtn.addEventListener('click',()=>overlay.remove());
  const saveBtn = h('button',{className:'btn-sm',style:{padding:'10px 18px',borderRadius:'8px',fontWeight:'700'}},'Enregistrer');
  saveBtn.addEventListener('click', async ()=>{
    const body = {};
    fields.forEach(f=>{ const v=(f.inp.value||'').trim(); if(v!==String(row[f.key]||'')) body[f.key]=v||null; });
    if(operateurSel){
      const cur = String(row.operateur || row.operateur_nom || '');
      const v = (operateurSel.value||'').trim();
      if(v !== cur) body.operateur = v || null;
    }
    if(Object.keys(body).length===0){ overlay.remove(); return; }
    try{
      await api('/api/fabrication/saisie-stock/'+kind+'/'+row.id,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      toast('Saisie modifiee');
      overlay.remove();
      await loadSaisies();
    }catch(e){ toast(e.message||'Erreur','danger'); }
  });
  rightWrap.appendChild(cancelBtn);
  rightWrap.appendChild(saveBtn);
  actions.appendChild(delBtn);
  actions.appendChild(rightWrap);
  box.appendChild(actions);

  overlay.appendChild(box);
  overlay.addEventListener('click', e=>{ if(e.target===overlay) overlay.remove(); });
  document.getElementById('root').appendChild(overlay);
  attachSaisieNav(row);
}

function openEditModal(row) {
  // v2.3.43 : redirige vers le viewer d'ack quand on tombe sur une alerte
  // validée (via clic direct, navigation ‹/› ou Ctrl+←/→). L'édition
  // classique n'a aucun sens sur un ack — id non numérique, opération
  // non éditable, pas de compteur/métrage. Lecture seule.
  if(row && row.kind === 'alert_ack'){
    try{ const m = document.querySelector('.add-row-modal'); if(m) m.remove(); }catch(_){}
    _openAlertAckViewer(row);
    return;
  }
  try{
    const m = document.querySelector('.add-row-modal');
    if(m) m.remove();
  }catch(e){}

  // Une ligne de stock a sa propre fenêtre (navigation depuis une saisie).
  if(row && (row.kind==='stock_pf' || row.kind==='stock_mp')){ ouvrirLigneSaisie(row); return; }

  const counter = compteurNavSaisie(row);
  const titleNode = h('div',{style:{display:'flex',alignItems:'center',justifyContent:'space-between',gap:'12px',width:'100%'}},
    h('h3',null,'Modifier la saisie'),
    counter
  );
 
  const deleteBtn = h('button', {
    className: 'btn-danger',
    onClick: async e => {
      e.stopPropagation();
      if (!(await prodConfirmer({title:'Supprimer la saisie',message:'Supprimer cette saisie ?',confirmLabel:'Supprimer',danger:true}))) return;
      pushUndo('delete', row);  // ← ajouter cette ligne
      try {
        await api('/api/saisies/' + row.id, { method: 'DELETE' });
        toast('Saisie supprimée');
        await loadSaisies();
      } catch(err) { 
        undoStack.pop(); // annuler le pushUndo si l'API échoue
        toast(err.message, 'error'); 
      }
    }
  }, iconEl('trash',13),' Supprimer');
 
  // Fin de production d'un dossier en réalité annulé : on rejoue l'annulation.
  const peutConvertir = isAdmin(S.user) && (!row.kind || row.kind==='prod') && String(row.operation_code||'').trim()==='89'
    && String(row.no_dossier||'').trim() && !Number(row.est_annule||0);
  // Annulation posée par erreur : on la retire, la fin de production revient.
  // Sur la trace 90, ou sur toute saisie encore marquée par une annulation
  // (cycle annulé, trace déjà remise à la main en fin de production).
  const peutRetablir = isAdmin(S.user) && (!row.kind || row.kind==='prod') && String(row.no_dossier||'').trim()
    && (String(row.operation_code||'').trim()==='90' || !!String(row.annule_le||'').trim());
  // Plusieurs dossiers de la commande tournés sous ce seul dossier (L8 puis
  // L5 et L7) : le cycle se découpe, un cycle par dossier (mysifa_repartition.js).
  // Depuis n'importe quelle ligne du cycle (démarrage, production, arrêt,
  // reprise, fin) : le serveur retrouve la fin de production qui le ferme.
  const peutRepartir = isAdmin(S.user) && (!row.kind || row.kind==='prod')
    && String(row.no_dossier||'').trim() && !Number(row.est_annule||0)
    && ['86','87','90'].indexOf(String(row.operation_code||'').trim())===-1;
  const repartirBtn = (peutRepartir && window.MySifaRepartition)
    ? h('button',{className:'btn-sm',title:'Ce cycle a couvert plusieurs dossiers de la commande',
        onClick:e=>{ e.stopPropagation();
          try{ closeModal(); }catch(_){}
          try{ const m=document.querySelector('.add-row-modal'); if(m) m.remove(); }catch(_){}
          MySifaRepartition.ouvrir(row,{toast:toast, recharger:loadSaisies}); }},'Plusieurs dossiers')
    : null;
  const leftBtns = peutConvertir
    ? h('div',{style:{display:'flex',gap:'8px',flexWrap:'wrap'}},
        deleteBtn,
        h('button',{className:'btn-danger',title:'Le dossier a été annulé, pas terminé',
          onClick:e=>{ e.stopPropagation(); openConvertirAnnulation(row); }},'Convertir en annulation'),
        repartirBtn)
    : (repartirBtn && !peutRetablir)
      ? h('div',{style:{display:'flex',gap:'8px',flexWrap:'wrap'}}, deleteBtn, repartirBtn)
    : peutRetablir
      ? h('div',{style:{display:'flex',gap:'8px',flexWrap:'wrap'}},
          deleteBtn,
          h('button',{className:'btn-ghost',title:'Le dossier n\'a pas été annulé',
            onClick:e=>{ e.stopPropagation(); openRetablirFin(row); }},'Annuler l\'annulation'))
      : deleteBtn;

  const modal = buildSaisieForm(
    row,
    titleNode,
    'Enregistrer',
    async (body) => {
      pushUndo('edit', row);  //
      try {
        const r = await api('/api/saisies/' + row.id, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body)
        });
        const cl = r && r.cloture;
        toast(!cl ? 'Saisie modifiée'
          : cl.fin_dossier ? ('Dossier clôturé.' + (cl.planning==='termine' ? ' Planning : Terminé.' : ''))
          : ('Dossier à reprendre.' + (cl.planning==='attente' ? ' Planning : En attente.' : '')));
        await loadSaisies();
      } catch(e) { toast(e.message, 'error'); }
    },
    leftBtns
  );
  attachSaisieNav(row);
  attachModalDrag(modal);
  document.getElementById('root').appendChild(modal);
}

// ── Fin de production → annulation de dossier ───────────────────
// L'opérateur a clos par « Fin de production » un dossier qui a été annulé.
// L'aperçu vient du serveur (cycle, compteurs, planning, doublon éventuel) ;
// la conversion rejoue l'annulation opérateur : cycle marqué, 89 → trace 90,
// dossier remis en attente au planning avec le motif.
// ── Annuler une annulation de dossier ───────────────────────────
// Issue d'une conversion : tout revient à l'identique (saisie 89, planning,
// série). Faite au poste : la trace devient une fin de production, et on
// demande si le dossier était terminé ou à reprendre.
async function openRetablirFin(row){
  let ap;
  try{ ap = await api('/api/saisies/'+row.id+'/retablir-apercu'); }
  catch(err){ toast(err.message,'error'); return; }
  if(!ap) return;
  if(!ap.retablissable){ toast(ap.raison||'Rétablissement impossible.','error'); return; }
  try{ closeModal(); }catch(_){}
  const old=document.getElementById('retab-fin-overlay'); if(old) old.remove();
  const close=()=>{ const o=document.getElementById('retab-fin-overlay'); if(o) o.remove(); };
  const ligne = (k,v)=>h('div',{style:{display:'flex',justifyContent:'space-between',gap:'12px',padding:'4px 0',borderBottom:'1px solid var(--border)'}},
    h('span',{style:{color:'var(--muted)'}},k), h('span',{style:{fontWeight:'600',textAlign:'right'}},v));

  const radTerm=h('input',{type:'radio',name:'retab-fin',style:{width:'auto',margin:'0'}});
  const radRep=h('input',{type:'radio',name:'retab-fin',style:{width:'auto',margin:'0'}});
  const sansChoix = ap.conversion || (ap.trace_deja_fin && ap.fin_dossier!=null);
  const choix = sansChoix ? null : h('div',{style:{marginTop:'12px'}},
    h('div',{style:{fontWeight:'600',marginBottom:'6px'}},'À la fin de production, le dossier était :'),
    h('label',{style:{display:'flex',gap:'8px',alignItems:'center',cursor:'pointer',marginBottom:'4px'}},radTerm,'Terminé'),
    h('label',{style:{display:'flex',gap:'8px',alignItems:'center',cursor:'pointer'}},radRep,'À reprendre plus tard'));

  const valider=h('button',{className:'btn-sm',onClick:async()=>{
    let fin=null;
    if(!sansChoix){
      if(!radTerm.checked && !radRep.checked){ toast('Préciser si le dossier était terminé ou à reprendre.','error'); return; }
      fin = radTerm.checked;
    }
    valider.disabled=true;
    try{
      const r = await api('/api/saisies/'+row.id+'/retablir-fin',{method:'POST',
        headers:{'Content-Type':'application/json'}, body:JSON.stringify({fin_dossier:fin})});
      if(!r) return;
      close();
      toast(r.planning==='en_cours' ? 'Annulation retirée — dossier de nouveau en cours au planning.' : 'Annulation retirée.');
      await loadSaisies();
    }catch(err){ valider.disabled=false; toast(err.message,'error'); }
  }},'Annuler l\'annulation');

  const suite = ap.conversion
    ? 'La fin de production d\'origine est rétablie à l\'identique'
      + (ap.quantite_traitee ? ' (quantité '+fN(ap.quantite_traitee)+')' : '')
      + ', avec l\'état du planning.'
      + (ap.nouveau_creneau && ap.nouveau_creneau.statut==='attente' ? ' Le créneau créé en attente est supprimé.' : '')
    : 'La trace devient une « Fin de production ».';

  const overlay=h('div',{id:'retab-fin-overlay',className:'contact-modal-overlay',onClick:e=>{ if(e.target===e.currentTarget) close(); }},
    h('div',{className:'contact-modal',style:{maxWidth:'520px'}},
      h('div',{className:'contact-modal-head'},
        h('h3',null,'Annuler l\'annulation du dossier'),
        h('button',{className:'contact-close-btn',onClick:close},'×')),
      h('div',{className:'contact-modal-body'},
        h('div',{style:{marginBottom:'12px'}},
          ligne('Dossier', ap.no_dossier||'-'),
          ligne('Machine', ap.machine||'-'),
          ligne('Annulation', fDSecs(ap.date)),
          ligne('Motif', ap.motif||'-'),
          ligne('Saisies du cycle', String(ap.nb_saisies))),
        h('p',{style:{fontSize:'12px',color:'var(--muted)',margin:'0'}},
          suite+' Les saisies du cycle perdent la mention « cycle annulé ». Si la machine tourne encore sur ce dossier, il repasse en cours au planning.'),
        choix,
        h('div',{className:'contact-modal-actions'},
          h('button',{className:'btn-ghost',onClick:close},'Fermer'),
          valider))));
  document.body.appendChild(overlay);
}

async function openConvertirAnnulation(row){
  let ap;
  try{
    ap = await api('/api/saisies/'+row.id+'/annulation-apercu');
  }catch(err){ toast(err.message,'error'); return; }
  if(!ap) return;
  if(!ap.convertible){ toast(ap.raison||'Conversion impossible.','error'); return; }
  try{ closeModal(); }catch(_){}
  const old=document.getElementById('conv-annul-overlay'); if(old) old.remove();

  const consomme = (ap.metrage_fin!=null && ap.metrage_debut!=null)
    ? Math.max(0, ap.metrage_fin - ap.metrage_debut) : null;
  const doublons = ap.doublons||[];
  const motifI = h('textarea',{rows:3,placeholder:'Ex. : manque de matière, dossier reporté par le client…',
    style:{width:'100%',boxSizing:'border-box',background:'var(--bg)',border:'1px solid var(--border)',
      borderRadius:'10px',padding:'10px 12px',color:'var(--text)',fontSize:'13px',fontFamily:'inherit',resize:'vertical'}});
  const remettreI = h('input',{type:'checkbox',style:{width:'auto',margin:'0'}});
  remettreI.checked = doublons.length===0;
  const ligne = (k,v)=>h('div',{style:{display:'flex',justifyContent:'space-between',gap:'12px',padding:'4px 0',borderBottom:'1px solid var(--border)'}},
    h('span',{style:{color:'var(--muted)'}},k), h('span',{style:{fontWeight:'600',textAlign:'right'}},v));

  const close=()=>{ const o=document.getElementById('conv-annul-overlay'); if(o) o.remove(); };
  const valider=h('button',{className:'btn-sm',onClick:async()=>{
    const motif=(motifI.value||'').trim();
    if(motif.length<5){ toast('Motif d\'annulation requis — 5 caractères minimum.','error'); motifI.focus(); return; }
    valider.disabled=true;
    try{
      const r = await api('/api/saisies/'+row.id+'/convertir-annulation',{method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({motif, remettre_planning: !!remettreI.checked})});
      if(!r) return;
      close();
      toast(r.planning==='second_creneau'
        ? 'Dossier annulé — nouveau créneau en attente au planning.'
        : r.planning==='remis_en_attente'
          ? 'Dossier annulé — remis en attente au planning.'
          : 'Dossier annulé.');
      await loadSaisies();
    }catch(err){ valider.disabled=false; toast(err.message,'error'); }
  }},'Convertir en annulation');

  const creneauTermine = ap.planning && ap.planning.statut==='termine';
  const planningTxt = !ap.planning ? 'Aucun dossier au planning pour cette référence.'
    : doublons.length
      ? 'Déjà en attente au planning : « '+doublons.map(d=>d.reference).join(' », « ')+' ». Laisser décoché pour ne pas créer de doublon — le passage annulé sera seulement marqué « Annulé ».'
      : creneauTermine
        ? 'Le créneau du passage annulé reste au planning, marqué « Annulé ». Un second créneau est créé en attente, juste après le dossier en cours.'
        : 'Le dossier repart en attente, juste après le dossier en cours, avec le motif.';

  const overlay=h('div',{id:'conv-annul-overlay',className:'contact-modal-overlay',onClick:e=>{ if(e.target===e.currentTarget) close(); }},
    h('div',{className:'contact-modal',style:{maxWidth:'560px'}},
      h('div',{className:'contact-modal-head'},
        h('h3',null,'Convertir la fin de production en annulation'),
        h('button',{className:'contact-close-btn',onClick:close},'×')),
      h('div',{className:'contact-modal-body'},
        h('div',{style:{marginBottom:'12px'}},
          ligne('Dossier', ap.no_dossier||'-'),
          ligne('Machine', ap.machine||'-'),
          ligne('Cycle', fDSecs(ap.debut)+' → '+fDSecs(ap.date_fin)),
          ligne('Saisies du cycle', String(ap.nb_saisies)+(ap.nb_production?' dont '+ap.nb_production+' de production':'')),
          ligne('Métrage consommé', consomme!=null ? fN(consomme)+' m' : '-'),
          ap.quantite_traitee ? ligne('Quantité déclarée', fN(ap.quantite_traitee)+' (remise à 0, conservée dans l\'historique)') : null
        ),
        h('p',{style:{fontSize:'12px',color:'var(--muted)',margin:'0 0 12px'}},
          'Les temps et le métrage du cycle restent comptés. La fin de production devient la trace « 90 - Annulation dossier », à la même heure et au même compteur.'),
        h('label',{style:{display:'block',fontWeight:'600',marginBottom:'6px'}},'Motif d\'annulation'),
        motifI,
        ap.planning ? h('label',{style:{display:'flex',gap:'8px',alignItems:'flex-start',marginTop:'12px',cursor:'pointer'}},
          remettreI,
          h('span',null, h('span',{style:{fontWeight:'600'}},creneauTermine?'Créer un nouveau créneau en attente':'Remettre le dossier en attente au planning'),
            h('br'), h('span',{style:{fontSize:'12px',color:'var(--muted)'}},planningTxt))
        ) : h('p',{style:{fontSize:'12px',color:'var(--muted)',marginTop:'12px'}},planningTxt),
        h('div',{className:'contact-modal-actions'},
          h('button',{className:'btn-ghost',onClick:close},'Annuler'),
          valider)
      )
    )
  );
  document.body.appendChild(overlay);
  setTimeout(()=>{ try{ motifI.focus(); }catch(_){} },30);
}

// ── Saisies ─────────────────────────────────────────────────────
function makeEditable(row,field,displayVal){
  const td=h('td',{className:'editable'});
  td.appendChild(h('span',null,displayVal||'-'));
  td.addEventListener('click',()=>{
    if(td.classList.contains('editing'))return;
    td.classList.add('editing');td.innerHTML='';
    const inp=h('input',{type:'text',value:row[field]||''});
    td.appendChild(inp);inp.focus();inp.select();
    const save=()=>{const val=inp.value;td.classList.remove('editing');td.innerHTML='';td.appendChild(h('span',null,val||'-'));if(val!==String(row[field]||''))saveSaisie(row.id,field,val);};
    inp.addEventListener('blur',save);
    inp.addEventListener('keydown',e=>{if(e.key==='Enter')inp.blur();if(e.key==='Escape'){td.classList.remove('editing');td.innerHTML='';td.appendChild(h('span',null,displayVal||'-'));}});
  });
  return td;
}

// ── Défilement à la souris du tableau des saisies ────────────────────────────
// Même geste que la grille MyERP : on attrape le tableau et on le tire, dans
// les deux axes. La barre horizontale est sous une liste haute, donc presque
// toujours hors de vue. Un seul jeu d'écouteurs pour toute la page : le
// tableau est reconstruit à chaque render(), les attacher dessus les
// empilerait render après render.
let __glisserSaisiesPret = false;
function activerGlisserSaisies(){
  if(__glisserSaisiesPret) return;
  __glisserSaisiesPret = true;
  let zone=null,botX=null,actif=false,bouge=false,avale=false,x0=0,y0=0,g0=0,h0=0;

  document.addEventListener('mousedown',e=>{
    if(e.button!==0) return;
    const z = e.target.closest && e.target.closest('.saisies-bot');
    if(!z) return;
    // Un champ, une case à cocher ou un bouton garde son comportement propre
    // (sélection du texte, clic) : on ne lui vole pas la souris.
    if(e.target.closest('input, button, select, textarea, a, .fill-handle')) return;
    zone=z; botX=z.firstElementChild;   // l'enfant porte le défilement horizontal
    actif=true; bouge=false;
    x0=e.pageX; y0=e.pageY;
    // Les deux défilements sont portés par l'enfant (voir la CSS : c'est ce
    // qui garde les en-têtes du tableau visibles).
    g0=botX?botX.scrollLeft:0; h0=botX?botX.scrollTop:0;
  });

  document.addEventListener('mousemove',e=>{
    if(!actif||!zone) return;
    const dx=e.pageX-x0, dy=e.pageY-y0;
    if(!bouge){
      if(Math.abs(dx)<5&&Math.abs(dy)<5) return;   // seuil : un clic reste un clic
      bouge=true; zone.classList.add('attrape');
      // Une selection de texte a pu demarrer avant le seuil : on la vide,
      // sinon le tableau se surligne en bleu pendant tout le glisser.
      const sel=window.getSelection&&window.getSelection();
      if(sel&&sel.removeAllRanges) sel.removeAllRanges();
    }
    e.preventDefault();
    if(botX) botX.scrollLeft = g0-dx;
    if(botX) botX.scrollTop = h0-dy;
  });

  // Un glisser se termine par un clic sur la ligne survolée. On l'avale en
  // phase de capture, sinon chaque défilement ouvrirait le modal d'édition.
  document.addEventListener('click',e=>{
    if(!avale) return;
    avale=false;
    e.stopPropagation(); e.preventDefault();
  },true);

  window.addEventListener('mouseup',()=>{
    if(bouge) avale=true;
    if(zone) zone.classList.remove('attrape');
    actif=false; bouge=false; zone=null; botX=null;
  });
}

// Commentaire — éditable inline (spécifique pour éviter les modifs autres champs)
function makeEditableComment(row){
  const td=h('td',{className:'editable td-commentaire',title:row.commentaire||'',style:{maxWidth:'460px',minWidth:'260px'}});
  const span=h('span',{style:{color:'var(--muted)',fontStyle:'italic'}},row.commentaire||'—');
  td.appendChild(span);
  td.addEventListener('click',e=>{
    e.stopPropagation(); // ne pas ouvrir le modal modification
    if(td.classList.contains('editing'))return;
    td.classList.add('editing');td.innerHTML='';
    const inp=h('input',{type:'text',value:row.commentaire||'',placeholder:'Ajouter un commentaire...'});
    td.appendChild(inp);inp.focus();inp.select();
    const save=()=>{
      const val=inp.value;
      td.classList.remove('editing');td.innerHTML='';
      td.appendChild(h('span',{style:{color:'var(--muted)',fontStyle:'italic'}},val||'—'));
      const old=(row.commentaire||'');
      if(val!==old) saveSaisie(row.id,'commentaire',val);
      // Mettre à jour l'objet local pour que la prochaine édition reflète la valeur
      row.commentaire = val;
      td.title = val;   // le texte tronqué reste lisible au survol
    };
    inp.addEventListener('blur',save);
    inp.addEventListener('keydown',e=>{
      if(e.key==='Enter')inp.blur();
      if(e.key==='Escape'){
        td.classList.remove('editing');
        td.innerHTML='';
        td.appendChild(h('span',{style:{color:'var(--muted)',fontStyle:'italic'}},row.commentaire||'—'));
      }
    });
  });
  return td;
}


// Codes sans dossier ni quantité
const CODES_PERSONNEL = new Set(['86','87']);
// Compteurs métrage : relevés au début (01) et à la fin (89) ; l'annulation (90) porte les deux.
const CODES_CPT_DEBUT = new Set(['01','90']);
const CODES_CPT_FIN   = new Set(['89','90']);
// Seul code avec quantité
const CODE_FIN_DOS = '89';
 
// ── Masquage champs selon opération dans le modal ───────────────
function applyOpRules(opCode, form){
  const isPers  = CODES_PERSONNEL.has(opCode);
  const isFin   = opCode === CODE_FIN_DOS;
  const fields  = ['no_dossier','quantite_a_traiter','quantite_traitee'];
  fields.forEach(f=>{
    const row = form.querySelector('[data-field="'+f+'"]');
    if(!row) return;
    if(isPers){
      row.style.display='none';
    } else if(!isFin && (f==='quantite_a_traiter'||f==='quantite_traitee')){
      row.style.opacity='.4';
      row.querySelector('input').disabled=true;
      row.querySelector('input').value='0';
    } else {
      row.style.display='';row.style.opacity='';
      if(row.querySelector('input')) row.querySelector('input').disabled=false;
    }
  });
}
 
// ── Tri tableau ─────────────────────────────────────────────────
function sortRows(rows, col, asc){
  return [...rows].sort((a,b)=>{
    let va=a[col]||'', vb=b[col]||'';
    if(typeof va==='number'||!isNaN(va)) {va=parseFloat(va)||0; vb=parseFloat(vb)||0;}
    if(va<vb)return asc?-1:1;
    if(va>vb)return asc?1:-1;
    return 0;
  });
}
 
// ── Suppression groupée ─────────────────────────────────────────
// La liste des Saisies mélange trois sources qui ont chacune leur propre
// suite d'identifiants : production_data, mouvements de stock (Z1, matière)
// et validations d'alertes. Un id seul ne désigne donc pas une ligne — la
// saisie 812 et l'entrée Z1 812 sont deux choses. La clé de sélection porte
// la source ; les saisies de production gardent leur id numérique nu.
function saisieSelKey(row){
  if(!row) return '';
  if(row.kind==='alert_ack') return String(row.id);
  if(row.kind==='stock_pf'||row.kind==='stock_mp') return row.kind+':'+row.id;
  return row.id;
}
function estLigneAnnexe(row){
  return !!row && (row.kind==='alert_ack'||row.kind==='stock_pf'||row.kind==='stock_mp');
}
// Suppression d'une ligne qui n'est pas une saisie de production : chaque
// source a sa route. Appeler DELETE /api/saisies/{id} avec l'id d'un
// mouvement de stock effacerait la saisie de production qui porte le même id.
async function supprimerLigneAnnexe(row){
  if(row.kind==='alert_ack'){
    const ackId = row.ack_id!=null ? row.ack_id : String(row.id).replace(/^ack-/,'');
    return api('/api/maintenance/alert-acks/'+encodeURIComponent(ackId),{method:'DELETE'});
  }
  if(row.kind==='stock_pf'||row.kind==='stock_mp'){
    return api('/api/fabrication/saisie-stock/'+row.kind+'/'+encodeURIComponent(row.id),{method:'DELETE'});
  }
  throw new Error('Ligne non supprimable.');
}

// Afficher ou masquer les entrées Z1, les sorties matière, les saisies de
// production et les alertes validées. Préférence propre au poste : elle ne
// concerne que la lecture de la liste.
const SAISIES_AFFICHAGE_CLE = 'mysifa_saisies_affichage';
const SAISIES_AFFICHAGE_CLES = ['prod','sorties','z1','alertes'];
function saisiesAffichage(){
  if(!S.saisiesAffichage){
    let p = {prod:true, sorties:true, z1:true, alertes:true};
    try{
      const brut = JSON.parse(localStorage.getItem(SAISIES_AFFICHAGE_CLE)||'null');
      if(brut && typeof brut==='object'){
        SAISIES_AFFICHAGE_CLES.forEach(k=>{ if(typeof brut[k]==='boolean') p[k] = brut[k]; });
      }
    }catch(e){}
    S.saisiesAffichage = p;
  }
  return S.saisiesAffichage;
}
// Une ligne est-elle visible avec les bascules courantes ? Même règle pour le
// tableau, le fil de cartes et l'export PDF.
function saisieVisible(r, aff){
  aff = aff || saisiesAffichage();
  if(!aff.alertes && r.kind==='alert_ack') return false;
  if(!aff.z1 && (r.kind==='stock_pf' || r.operation_category==='stock_pf')) return false;
  if(!aff.sorties && r.kind==='stock_mp' && String(r.operation_code||'').trim()==='SM') return false;
  if(!aff.prod && (!r.kind || r.kind==='prod')) return false;
  return true;
}
function basculesSaisies(court){
  return [
    basculeSaisies('prod', court?'Prod':'Saisies prod','Afficher ou masquer les saisies de production'),
    basculeSaisies('sorties', court?'Sorties':'Sorties matière','Afficher ou masquer les sorties matière'),
    basculeSaisies('z1', court?'Z1':'Entrées Z1','Afficher ou masquer les entrées en stock Z1'),
    basculeSaisies('alertes','Alertes','Afficher ou masquer les alertes validées'),
  ];
}
function basculeSaisies(cle, libelle, titre){
  const on = !!saisiesAffichage()[cle];
  return h('button',{type:'button',className:'saisies-bascule'+(on?' on':''),
      title:titre,'aria-pressed':on?'true':'false',
      onClick:()=>{
        const p = Object.assign({}, saisiesAffichage());
        p[cle] = !p[cle];
        S.saisiesAffichage = p;
        // Une ligne masquée ne doit pas rester sélectionnée : « Supprimer (3) »
        // effacerait des lignes que l'on ne voit plus.
        S.selectedRows = new Set();
        try{ localStorage.setItem(SAISIES_AFFICHAGE_CLE, JSON.stringify(p)); }catch(e){}
        render();
      }},
    h('span',{className:'saisies-bascule-piste'},h('span',{className:'saisies-bascule-pastille'})),
    libelle);
}

// ── Export des saisies : Excel ou PDF ───────────────────────────
// Un seul bouton « Export » dans la barre, qui déplie les deux formats.
// Excel reprend la vue telle quelle ; le PDF est un document de contrôle
// par opérateur et par session (static/mysifa_saisies_pdf.js).
function boutonExportSaisies(className){
  const menu = h('div',{className:'saisies-export-menu',role:'menu',
    // position:fixed : la carte des saisies est en overflow:hidden et
    // rognerait un menu absolu quand la liste est courte.
    style:{display:'none',position:'fixed',zIndex:'1000',
           minWidth:'240px',background:'var(--card)',border:'1px solid var(--border)',
           borderRadius:'8px',padding:'4px',boxShadow:'0 8px 24px rgba(0,0,0,.18)'}});
  const fermer = ()=>{ menu.style.display='none'; document.removeEventListener('click', horsMenu, true); };
  function horsMenu(e){ if(!wrap.contains(e.target)) fermer(); }
  const item = (icone, titre, detail, action)=>h('button',{type:'button',role:'menuitem',
      style:{display:'flex',gap:'10px',alignItems:'flex-start',width:'100%',textAlign:'left',
             background:'none',border:'none',borderRadius:'6px',padding:'8px 10px',cursor:'pointer',color:'var(--text)'},
      onMouseenter:e=>{e.currentTarget.style.background='var(--accent-bg)';},
      onMouseleave:e=>{e.currentTarget.style.background='none';},
      onClick:e=>{e.stopPropagation(); fermer(); action();}},
    iconEl(icone,14),
    h('span',null,
      h('div',{style:{fontWeight:'600',fontSize:'12px'}},titre),
      h('div',{style:{fontSize:'11px',color:'var(--muted)'}},detail)));
  menu.appendChild(item('download','Excel (.xlsx)','La liste des saisies filtrées',
    ()=>exportBlob('/api/saisies/export?'+buildParams(),'saisies.xlsx')));
  menu.appendChild(item('printer','PDF — sessions opérateurs','Métrage par session et points à vérifier',
    exportSaisiesPdf));
  const wrap = h('span',{style:{position:'relative',display:'inline-flex'}},
    h('button',{type:'button',className:className||'btn-ghost','aria-haspopup':'menu',
      title:'Exporter les saisies filtrées',
      onClick:e=>{
        e.stopPropagation();
        if(menu.style.display==='none'){
          const r = e.currentTarget.getBoundingClientRect();
          menu.style.top = (r.bottom+4)+'px';
          menu.style.right = Math.max(8, window.innerWidth - r.right)+'px';
          menu.style.display='block';
          document.addEventListener('click', horsMenu, true);
          window.addEventListener('scroll', fermer, {capture:true, once:true});
        }
        else fermer();
      }},iconEl('download',13),' Export'),
    menu);
  return wrap;
}

// Plafond de lignes chargées pour le PDF : au-delà, le document devient
// illisible et le navigateur peine à l'imprimer. On le dit dans le PDF.
const SAISIES_PDF_MAX = 10000;

async function exportSaisiesPdf(){
  if(!window.MySifaSaisiesPdf){ toast('Module PDF non chargé — recharger la page.','error'); return; }
  // La fenêtre s'ouvre dans le geste du clic : ouverte après un await, le
  // bloqueur de fenêtres surgissantes du navigateur la refuserait.
  const win = window.open('', '_blank');
  if(!win){ toast('Fenêtre bloquée par le navigateur — autoriser les fenêtres surgissantes pour MySifa.','error'); return; }
  win.document.write('<!doctype html><meta charset="utf-8"><title>Export PDF</title>'
    +'<p style="font:14px sans-serif;padding:24px">Préparation du document…</p>');
  try{
    const d = await api('/api/saisies?'+buildParams()+'&limit='+SAISIES_PDF_MAX+'&offset=0');
    if(!d){ win.close(); return; }
    // Mêmes calculs et mêmes bascules d'affichage que le tableau.
    let rows = saisiesAvecDurees(d.rows||[]);
    saisiesCalculerMetrages(rows);
    const aff = saisiesAffichage();
    rows = rows.filter(r=>saisieVisible(r, aff));
    const nbProd = (d.rows||[]).filter(r=>!r.kind || r.kind==='prod').length;
    const nbProdTotal = Number(d.total||0) - ((d.rows||[]).length - nbProd);
    const fv = S.fv||{};
    const jj = s => s ? s.split('-').reverse().join('/') : '';
    const filtres = [
      (fv.date_from||fv.date_to) ? ('Période : '+(fv.date_from?'du '+jj(fv.date_from):'')+(fv.date_to?' au '+jj(fv.date_to):'')) : 'Toutes dates',
      (fv.machines||[]).length ? 'Machines : '+fv.machines.join(', ') : 'Toutes machines',
      (fv.operateurs||[]).length ? 'Opérateurs : '+fv.operateurs.map(opName).join(', ') : null,
      (fv.dossiers||[]).length ? 'Dossiers : '+fv.dossiers.join(', ') : null,
    ].filter(Boolean).join(' · ');
    const now = new Date();
    MySifaSaisiesPdf.ecrire(win, rows, {
      filtres,
      editeLe: now.toLocaleDateString('fr-FR')+' à '+now.toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit'}),
      editePar: (S.user && S.user.nom) || '',
      nomFichier: 'Saisies '+(fv.date_from?jj(fv.date_from):'')+(fv.date_to?' - '+jj(fv.date_to):''),
      tronque: nbProdTotal > nbProd
        ? 'Document partiel : '+fN(nbProd)+' saisies sur '+fN(nbProdTotal)+'. Réduire la période ou filtrer par machine ou opérateur.'
        : '',
      fmt: { fN, opName, fmtDurMin },
    });
  }catch(e){
    try{ win.close(); }catch(_){}
    toast(e.message,'error');
  }
}

// ── Recopie par glisser (poignée de cellule) ────────────────────
// On attrape le coin d'une cellule et on glisse sur les lignes voisines : la
// valeur est recopiée sur toutes, après confirmation. Une seule entrée dans
// la pile Annuler pour l'ensemble.
const RECOPIE_CHAMPS = ['operation','operateur','machine','no_dossier','commentaire'];
const RECOPIE_LIBELLES = {operation:'Opération', operateur:'Opérateur', machine:'Machine', no_dossier:'Dossier', commentaire:'Commentaire'};
let __recopie = null;
function valeurRecopie(row, champ){ return String(row[champ] == null ? '' : row[champ]); }
function recopieEligible(row, champ){
  // Une alerte validée ne change que de dossier (saisie en fictif, puis rattachée).
  if(row && row.kind==='alert_ack') return champ==='no_dossier' && isAdmin(S.user);
  if(!row || estLigneAnnexe(row) || Number(row.est_annule||0)) return false;
  // Arrivée / départ personnel : jamais de dossier.
  if(champ==='no_dossier' && CODES_PERSONNEL.has(String(row.operation_code||''))) return false;
  return true;
}
function demarrerRecopie(e, champ, row, idx, rows, tbody, cols){
  if(e.button!==0) return;
  e.preventDefault(); e.stopPropagation();
  __recopie = {champ, source:row, idx, fin:idx, rows, tbody,
    colIdx: cols.findIndex(c=>c.key===champ)+1,
    scroller: tbody.closest('.saisies-bot > div'),
    x: e.clientX, y: e.clientY, timer: null};
  document.body.classList.add('recopie-en-cours');
  majSurlignageRecopie();
  document.addEventListener('mousemove', bougerRecopie);
  document.addEventListener('mouseup', finirRecopie, {once:true});
  __recopie.timer = setInterval(defilerRecopie, 40);
}
function bougerRecopie(e){
  if(!__recopie) return;
  __recopie.x = e.clientX; __recopie.y = e.clientY;
  cibleRecopieSous(e.clientX, e.clientY);
}
function cibleRecopieSous(x, y){
  const r = __recopie; if(!r) return;
  const el = document.elementFromPoint(x, y);
  const tr = el && el.closest ? el.closest('tr') : null;
  if(!tr || tr.parentNode !== r.tbody) return;
  const i = Array.prototype.indexOf.call(r.tbody.children, tr);
  if(i >= 0 && i !== r.fin){ r.fin = i; majSurlignageRecopie(); }
}
// Au bord de la zone qui défile, on fait défiler pour atteindre les lignes cachées.
function defilerRecopie(){
  const r = __recopie; if(!r || !r.scroller) return;
  const b = r.scroller.getBoundingClientRect();
  let d = 0;
  if(r.y > b.bottom - 30) d = Math.min(24, (r.y - (b.bottom - 30)) / 2 + 4);
  else if(r.y < b.top + 50) d = -Math.min(24, ((b.top + 50) - r.y) / 2 + 4);
  if(!d) return;
  const avant = r.scroller.scrollTop;
  r.scroller.scrollTop += d;
  if(r.scroller.scrollTop === avant) return;
  cibleRecopieSous(Math.min(Math.max(r.x, b.left + 5), b.right - 5),
                   Math.min(Math.max(r.y, b.top + 45), b.bottom - 5));
}
function majSurlignageRecopie(){
  const r = __recopie; if(!r) return;
  const a = Math.min(r.idx, r.fin), b = Math.max(r.idx, r.fin);
  Array.prototype.forEach.call(r.tbody.children, (tr, i)=>{
    const td = tr.children[r.colIdx]; if(!td) return;
    td.classList.toggle('recopie-source', i === r.idx);
    td.classList.toggle('recopie-cible', i !== r.idx && i >= a && i <= b);
  });
}
async function finirRecopie(){
  const r = __recopie; __recopie = null;
  document.removeEventListener('mousemove', bougerRecopie);
  document.body.classList.remove('recopie-en-cours');
  if(!r) return;
  clearInterval(r.timer);
  // Le relâchement produit un click sur la ligne survolée : on l'avale, sinon
  // la fenêtre de modification s'ouvrirait.
  const avaler = ev => { ev.stopPropagation(); ev.preventDefault(); };
  document.addEventListener('click', avaler, {capture:true, once:true});
  setTimeout(() => document.removeEventListener('click', avaler, {capture:true}), 300);
  Array.prototype.forEach.call(r.tbody.children, tr=>{
    const td = tr.children[r.colIdx];
    if(td) td.classList.remove('recopie-source', 'recopie-cible');
  });
  if(r.fin === r.idx) return;
  const a = Math.min(r.idx, r.fin), b = Math.max(r.idx, r.fin);
  const valeur = valeurRecopie(r.source, r.champ);
  const cibles = r.rows.slice(a, b + 1).filter((row, k) =>
    (a + k) !== r.idx && recopieEligible(row, r.champ) && valeurRecopie(row, r.champ) !== valeur);
  if(!cibles.length){ toast('Aucune ligne à modifier : elles ont déjà cette valeur ou ne se modifient pas ici.', 'error'); return; }
  const affiche = r.champ === 'operateur' ? opName(valeur) : valeur;
  if(!(await prodConfirmer({title:'Recopier la valeur',message:'Recopier « ' + (affiche || '(vide)') + ' » dans la colonne ' + RECOPIE_LIBELLES[r.champ]
      + ' sur ' + cibles.length + ' ligne(s) ?',confirmLabel:'Recopier'}))) return;
  await appliquerRecopie(r.champ, r.source, cibles);
}
async function appliquerRecopie(champ, source, cibles){
  const corps = {[champ]: source[champ] == null ? '' : source[champ], note: 'Recopie depuis la saisie ' + source.id};
  // Le client suit le dossier.
  if(champ === 'no_dossier'){ corps.client = source.client || ''; corps.designation = source.designation || ''; }
  const avant = []; const erreurs = [];
  for(const row of cibles){
    try{
      if(row.kind==='alert_ack') await majDossierAlerte(row, corps.no_dossier);
      else await api('/api/saisies/' + row.id, {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify(corps)});
      avant.push(JSON.parse(JSON.stringify(row)));
    }catch(e){ erreurs.push(e.message); }
  }
  if(avant.length){
    undoStack.push({action:'edit_groupe', data:{items:avant}});
    redoStack = [];
    updateUndoRedoBtns();
  }
  if(erreurs.length) toast(avant.length + ' saisie(s) modifiée(s) — ' + erreurs[0], 'error');
  else toast(avant.length + ' saisie(s) modifiée(s).');
  await loadSaisies();
}
function majDossierAlerte(row, noDossier){
  const ackId = row.ack_id!=null ? row.ack_id : String(row.id).replace(/^ack-/,'');
  return api('/api/saisies/alert-acks/'+encodeURIComponent(ackId), {method:'PATCH',
    headers:{'Content-Type':'application/json'}, body: JSON.stringify({no_dossier: noDossier || ''})});
}
function corpsRestauration(d, note){
  return {operation:d.operation, date_operation:d.date_operation, operateur:d.operateur,
    machine:d.machine, no_dossier:d.no_dossier, client:d.client || '', designation:d.designation || '',
    commentaire:d.commentaire || '', note};
}
// Annuler / Rétablir une recopie : toutes les lignes d'un coup.
async function basculerGroupe(entry, depuisUndo){
  const cur = (S.saisies && S.saisies.rows) ? S.saisies.rows : [];
  const actuels = entry.data.items
    .map(it => cur.find(r => saisieSelKey(r) === saisieSelKey(it)))
    .filter(Boolean);
  (depuisUndo ? redoStack : undoStack).push({action:'edit_groupe', data:{items: JSON.parse(JSON.stringify(actuels))}});
  const note = depuisUndo ? 'Restauration undo' : 'Restauration redo';
  for(const it of entry.data.items){
    try{
      if(it.kind==='alert_ack') await majDossierAlerte(it, it.no_dossier);
      else await api('/api/saisies/' + it.id, {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify(corpsRestauration(it, note))});
    }catch(e){ toast(e.message, 'error'); }
  }
  updateUndoRedoBtns();
  toast(depuisUndo ? 'Recopie annulée.' : 'Recopie rétablie.');
  await loadSaisies();
}

async function bulkDelete(){
  const keys=[...S.selectedRows];
  if(!keys.length) return;
  const toutes=(S.saisies && S.saisies.rows) ? S.saisies.rows : [];
  const parCle=new Map(toutes.map(r=>[saisieSelKey(r),r]));
  const choisies=keys.map(k=>parCle.get(k)).filter(Boolean);
  const prod=choisies.filter(r=>!estLigneAnnexe(r));
  // Stock : du plus récent au plus ancien — la route refuse de supprimer un
  // mouvement quand un mouvement postérieur existe sur le même emplacement.
  const annexes=choisies.filter(estLigneAnnexe)
    .sort((a,b)=>String(b.date_operation||'').localeCompare(String(a.date_operation||'')));
  if(!choisies.length){ S.selectedRows=new Set(); render(); return; }
  let msg='Supprimer '+choisies.length+' ligne(s) ?';
  if(annexes.length) msg+='\n'+annexes.length+' alerte(s) ou mouvement(s) de stock : suppression définitive, sans retour arrière.';
  if(!(await prodConfirmerTexte(msg,{title:'Supprimer les lignes',confirmLabel:'Supprimer',danger:true}))) return;

  let supprimees=0;
  const erreurs=[];
  if(prod.length){
    prod.forEach(row=>pushUndo('delete',row));
    try{
      const r=await api('/api/saisies/bulk',{method:'DELETE',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids:prod.map(r=>r.id)})});
      if(r) supprimees+=Number(r.deleted||0);
    }catch(e){
      // Annuler les pushUndo si erreur
      prod.forEach(()=>undoStack.pop());
      erreurs.push(e.message);
    }
  }
  for(const row of annexes){
    try{ await supprimerLigneAnnexe(row); supprimees++; }
    catch(e){ erreurs.push(e.message); }
  }
  S.selectedRows=new Set();
  if(erreurs.length) toast(supprimees+' ligne(s) supprimée(s) — '+erreurs[0],'error');
  else toast(supprimees+' ligne(s) supprimée(s).');
  await loadSaisies();
}

const SAISIE_FICTIF_PREFIX = 'FICTIF:';
function isFictifDossierRef(ref){
  if(!ref) return false;
  return String(ref).trim().toUpperCase().startsWith(SAISIE_FICTIF_PREFIX);
}
function isFictifSaisieRow(row){
  if(!row) return false;
  return isFictifDossierRef(row.no_dossier) || isFictifDossierRef(row.reference);
}

function fictifOfDisplay(ref){
  const s=String(ref||'').trim();
  if(isFictifDossierRef(s)) return s.slice(SAISIE_FICTIF_PREFIX.length);
  return s;
}

async function openFictifReassignModal(){
  if(isFab(S.user)) return;
  try{
    const m=document.querySelector('.add-row-modal');
    if(m) m.remove();
  }catch(e){}
  const sources=await api('/api/saisies/reassign/fictif-sources')||[];
  const fromSel=h('select',{className:'form-sel',style:{width:'100%'}},
    h('option',{value:''},'— Choisir un dossier fictif —'),
    ...sources.map(s=>{
      const opt=h('option',{value:s.no_dossier},
        'OF fictif '+fictifOfDisplay(s.no_dossier)+' ('+s.nb_saisies+' saisie'+(s.nb_saisies>1?'s':'')+')');
      return opt;
    })
  );
  const toInp=h('input',{type:'text',className:'form-sel',style:{width:'100%'},
    placeholder:'Rechercher (dossier, OF, réf. produit, client)…'});
  const sugWrap=h('div',{className:'fictif-reassign-suggest'});
  let sugTok=0;
  const refreshSug=async()=>{
    const q=String(toInp.value||'').trim();
    const tok=++sugTok;
    if(q.length<1){ sugWrap.innerHTML=''; return; }
    const sugs=await api('/api/saisies/reassign/target-dossiers?q='+encodeURIComponent(q)+'&limit=12')||[];
    if(tok!==sugTok) return;
    sugWrap.innerHTML='';
    (sugs||[]).slice(0,10).forEach(d=>{
      const lbl=[d.no_dossier,d.ref_produit,d.client].filter(Boolean).join(' — ');
      const statut=({attente:'En attente',en_cours:'En cours',termine:'Terminé'})[d.statut]||d.statut;
      const btn=h('button',{type:'button',onClick:()=>{ toInp.value=d.no_dossier; sugWrap.innerHTML=''; }},
        lbl+(statut?(' · '+statut):''));
      sugWrap.appendChild(btn);
    });
  };
  toInp.addEventListener('input',()=>{ refreshSug(); });
  const msg=h('p',{style:{fontSize:'12px',color:'var(--muted)',margin:'0 0 12px',lineHeight:1.5}},
    'Toutes les saisies du dossier fictif seront rattachées au dossier réel choisi (production, matières traça, liens rentabilité).');
  const form=h('div',{className:'add-row-form',style:{minWidth:'min(480px,92vw)'}},
    h('button',{type:'button',className:'add-row-close',title:'Fermer',onClick:(e)=>{e.stopPropagation();closeModal();}},'×'),
    h('h3',{style:{marginBottom:'12px',color:'#a78bfa'}},iconEl('file-text',16),' Rattacher un dossier fictif'),
    msg,
    h('div',{className:'fd'},h('label',null,'Dossier fictif'),fromSel),
    h('div',{className:'fd',style:{marginTop:'14px'}},h('label',null,'Dossier réel existant'),toInp,sugWrap),
    h('div',{style:{display:'flex',gap:'8px',justifyContent:'flex-end',marginTop:'18px'}},
      h('button',{type:'button',className:'btn-ghost',onClick:()=>closeModal()},'Annuler'),
      h('button',{type:'button',className:'btn-fictif-sm',onClick:async()=>{
        const from=String(fromSel.value||'').trim();
        const to=String(toInp.value||'').trim();
        if(!from){ toast('Choisissez un dossier fictif','error'); return; }
        if(!to){ toast('Indiquez le dossier cible','error'); return; }
        if(!(await prodConfirmerTexte('Rattacher « '+fictifOfDisplay(from)+' » → « '+to+' » ?\nToutes les saisies concernées seront modifiées.',{title:'Rattacher le dossier fictif',confirmLabel:'Rattacher'}))) return;
        try{
          const r=await api('/api/saisies/reassign/fictif',{
            method:'POST',
            headers:{'Content-Type':'application/json'},
            body:JSON.stringify({from_no_dossier:from,to_no_dossier:to})
          });
          closeModal();
          toast((r.updated_saisies||0)+' saisie(s)'+(r.updated_alertes?' et '+r.updated_alertes+' alerte(s)':'')+' rattachée(s) → '+r.to_no_dossier,'success');
          await loadFilters();
          await loadSaisies();
        }catch(err){ toast(err.message||'Rattachement impossible','error'); }
      }},'Rattacher')
    )
  );
  const modal=h('div',{className:'add-row-modal',onClick:e=>{if(e.target===modal)closeModal();}},form);
  document.getElementById('root').appendChild(modal);
  if(sources.length===1) fromSel.value=sources[0].no_dossier;
}

// ── Écarts de saisie à traiter (Erreurs & Qualité) ──────────────
// La file vient de Cohérence, famille prod (/api/prod/ecarts). Chaque écart
// se valide (il est normal) ou se corrige : rattacher un fictif, reporter des
// heures de calage, ou ouvrir la saisie concernée. Le même nombre allume la
// pastille de l'onglet Production, du sous-onglet et de la tuile du portail.
async function loadProdEcartsCount(){
  if(!isAdmin(S.user)) return;
  try{
    const d = await api('/api/prod/ecarts/count');
    set({prodEcartsCount: Number(d && d.n || 0)});
  }catch(e){}
}

async function loadProdEcarts(){
  if(!isAdmin(S.user)) return;
  try{
    const d = await api('/api/prod/ecarts');
    S.prodEcarts = (d && d.ecarts) || [];
    S.prodEcartsHors = (d && d.hors_compteur) || [];
    S.prodEcartsCount = _ecartsComptes(S.prodEcarts).length;
  }catch(e){ S.prodEcarts = []; }
}

// Catégories réglées « ne compte pas » : toujours listées, jamais comptées
// dans la pastille (onglet, tuile MyProd, notification).
function _ecartsComptes(liste){
  const hors = new Set(S.prodEcartsHors || []);
  return (liste || []).filter(e => !hors.has(e.regle));
}

// ── Réglage : quelles catégories comptent dans « À traiter » ────
function fermerReglagesEcarts(sansAdresse){
  const el = document.getElementById('ecarts-reglages-modal');
  if(el) el.remove();
  if(!sansAdresse && el && S.urlModale && S.urlModale.cle==='reglages'){
    S.urlModale = null; prodSyncUrl();
  }
}
async function openReglagesEcarts(){
  fermerReglagesEcarts(true);
  let d;
  try{ d = await api('/api/prod/ecarts/reglages'); }
  catch(err){ toast(err.message, 'error'); return; }
  const regles = (d && d.regles) || [];
  const ligne = r => {
    const bascule = h('button',{type:'button',className:'saisies-bascule'+(r.compte?' on':''),
        'aria-pressed':r.compte?'true':'false',
        title:r.compte?'Compté dans « À traiter »':'Non compté dans « À traiter »',
        onClick:async ()=>{
          const voulu = !r.compte;
          try{
            await api('/api/prod/ecarts/reglages',{method:'PUT',headers:{'Content-Type':'application/json'},
              body:JSON.stringify({regle:r.regle, compte:voulu})});
          }catch(err){ toast(err.message,'error'); return; }
          r.compte = voulu;
          bascule.classList.toggle('on', voulu);
          bascule.setAttribute('aria-pressed', voulu?'true':'false');
          bascule.title = voulu ? 'Compté dans « À traiter »' : 'Non compté dans « À traiter »';
          const hors = new Set(S.prodEcartsHors || []);
          if(voulu) hors.delete(r.regle); else hors.add(r.regle);
          S.prodEcartsHors = [...hors];
          S.prodEcartsCount = _ecartsComptes(S.prodEcarts).length;
          render();
        }},
      h('span',{className:'saisies-bascule-piste'},h('span',{className:'saisies-bascule-pastille'})),
      'Compte');
    return h('div',{style:{display:'grid',gridTemplateColumns:'1fr auto',gap:'12px',alignItems:'center',
        padding:'10px 0',borderBottom:'1px solid var(--border)'}},
      h('div',{style:{minWidth:'0'}},
        h('div',{style:{fontSize:'13px',fontWeight:'700'}}, r.titre,
          h('span',{style:{fontWeight:'500',color:'var(--muted)'}},' · '+r.ouverts+' ouvert'+(r.ouverts>1?'s':''))),
        r.description ? h('div',{style:{fontSize:'12px',color:'var(--muted)',marginTop:'2px'}}, r.description) : null),
      bascule);
  };
  const form = h('div',{className:'add-row-form',style:{minWidth:'min(560px,92vw)',maxWidth:'680px'}},
    h('button',{type:'button',className:'add-row-close',title:'Fermer',onClick:(e)=>{e.stopPropagation();fermerReglagesEcarts();}},'×'),
    h('h3',{style:{marginBottom:'6px'}},iconEl('settings',15),' Compteur « À traiter »'),
    h('p',{style:{fontSize:'12px',color:'var(--muted)',margin:'0 0 8px',lineHeight:1.5}},
      'Une catégorie non comptée reste dans la liste, mais n\'allume plus la pastille de MyProd ni la notification.'),
    ...(regles.length ? regles.map(ligne) : [h('div',{className:'card-empty'},'Aucune catégorie d\'écart.')]),
    h('div',{style:{display:'flex',justifyContent:'flex-end',marginTop:'16px'}},
      h('button',{type:'button',className:'btn-ghost',style:{background:'var(--bg)'},onClick:()=>fermerReglagesEcarts()},'Fermer')));
  const modal = h('div',{className:'add-row-modal',id:'ecarts-reglages-modal',
    onClick:e=>{ if(e.target===modal) fermerReglagesEcarts(); }}, form);
  document.getElementById('root').appendChild(modal);
  S.urlModale = {cle:'reglages', id:'ecarts'}; prodSyncUrl();
}

async function _ecartsApresAction(msg){
  closeModal();
  toast(msg, 'success');
  await loadProdEcarts();
  if(S.subPage === 'saisies') { try{ await loadSaisies(); }catch(_){} }
  render();
}

function _ecartModal(titre, ...corps){
  try{ const m=document.querySelector('.add-row-modal'); if(m) m.remove(); }catch(e){}
  const form=h('div',{className:'add-row-form',style:{minWidth:'min(560px,92vw)',maxWidth:'680px'}},
    h('button',{type:'button',className:'add-row-close',title:'Fermer',onClick:(e)=>{e.stopPropagation();closeModal();}},'×'),
    h('h3',{style:{marginBottom:'12px'}},titre),
    ...corps);
  const modal=h('div',{className:'add-row-modal',onClick:e=>{if(e.target===modal)closeModal();}},form);
  document.getElementById('root').appendChild(modal);
  return form;
}

function _ecartBoutons(onOk, libelle){
  return h('div',{style:{display:'flex',gap:'8px',justifyContent:'flex-end',marginTop:'18px'}},
    h('button',{type:'button',className:'btn-ghost',style:{background:'var(--bg)'},onClick:()=>closeModal()},'Annuler'),
    h('button',{type:'button',className:'btn-sm',
      style:{background:'var(--accent)',color:'white',border:'none',padding:'8px 16px',borderRadius:'8px',fontWeight:'700'},
      onClick:onOk}, libelle));
}

function openValiderEcart(e){
  const txt=h('textarea',{rows:'2',placeholder:'Pourquoi c\'est normal (facultatif)',
    style:{width:'100%',padding:'10px 12px',borderRadius:'8px',border:'1px solid var(--border)',
           background:'var(--bg)',color:'var(--text)',fontFamily:'inherit',fontSize:'13px'}});
  _ecartModal('Valider l\'écart',
    h('p',{style:{fontSize:'13px',color:'var(--text2)',margin:'0 0 10px'}},e.titre+' — '+(e.detail||'')),
    txt,
    _ecartBoutons(async()=>{
      try{
        await api('/api/prod/ecarts/'+e.id+'/valider',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({commentaire:txt.value||''})});
        await _ecartsApresAction('Écart validé.');
      }catch(err){ toast(err.message||'Validation impossible','error'); }
    }, 'Valider'));
}

function openValiderEcartsGroupe(ids){
  const txt=h('textarea',{rows:'2',placeholder:'Pourquoi c\'est normal (facultatif, commun à tous)',
    style:{width:'100%',padding:'10px 12px',borderRadius:'8px',border:'1px solid var(--border)',
           background:'var(--card)',color:'var(--text)',fontFamily:'inherit',fontSize:'13px'}});
  const parType = {};
  (S.prodEcarts||[]).filter(e=>ids.indexOf(e.id) !== -1)
    .forEach(e=>{ parType[e.regle_titre] = (parType[e.regle_titre]||0) + 1; });
  _ecartModal('Valider '+ids.length+' écart'+(ids.length>1?'s':''),
    h('ul',{style:{fontSize:'13px',color:'var(--text2)',margin:'0 0 10px',paddingLeft:'18px'}},
      ...Object.keys(parType).map(t=>h('li',null,t+' · '+parType[t]))),
    txt,
    _ecartBoutons(async()=>{
      try{
        const r = await api('/api/prod/ecarts/valider-groupe',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({ids:ids, commentaire:txt.value||''})});
        S.ecartsSel = new Set();
        const n = (r && r.valides) || 0;
        await _ecartsApresAction(n+' écart'+(n>1?'s':'')+' validé'+(n>1?'s':'')+'.');
      }catch(err){ toast(err.message||'Validation impossible','error'); }
    }, 'Valider '+ids.length));
  requestAnimationFrame(()=>{ try{ txt.focus(); }catch(_){} });
}

function _heureFr(iso){
  if(!iso) return '—';
  const s=String(iso); return s.slice(8,10)+'/'+s.slice(5,7)+' '+s.slice(11,16);
}

async function openCorrigerEcart(e){
  let ap;
  try{ ap = await api('/api/prod/ecarts/'+e.id+'/correction'); }
  catch(err){ toast(err.message||'Correction indisponible','error'); return; }
  const corriger = async(corps, msg)=>{
    try{
      await api('/api/prod/ecarts/'+e.id+'/corriger',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(corps||{})});
      await _ecartsApresAction(msg);
    }catch(err){ toast(err.message||'Correction impossible','error'); }
  };

  if(ap.action === 'rattacher'){
    // Recherche du vrai dossier : référence, OF, réf produit, client ou
    // désignation. Elle part du numéro noté par l'opérateur — souvent la réf
    // produit — et les dossiers de la même machine passent devant.
    let choix = (ap.candidats||[]).length === 1 ? ap.candidats[0].no_dossier : '';
    const res = h('div',{style:{maxHeight:'300px',overflowY:'auto',margin:'8px 0'}});
    const choisi = h('div',{style:{fontSize:'13px',fontWeight:'700',minHeight:'18px'}});
    const majChoisi = ()=>{ choisi.textContent = choix ? 'Rattacher à : '+choix : ''; };
    const dessiner = (cands)=>{
      res.replaceChildren();
      if(!cands.length){
        res.appendChild(h('div',{style:{fontSize:'13px',color:'var(--muted)',padding:'8px 0'}},
          'Aucun dossier pour « '+(inp.value||'')+' ».'));
        return;
      }
      cands.forEach(c=>{
        const b = h('button',{type:'button',style:{display:'grid',gridTemplateColumns:'1fr auto',gap:'4px 12px',
            width:'100%',textAlign:'left',marginBottom:'6px',padding:'8px 12px',borderRadius:'8px',cursor:'pointer',
            fontFamily:'inherit',fontSize:'13px',color:'var(--text)',
            background: c.no_dossier===choix ? 'var(--accent-bg)' : 'var(--card)',
            border:'1px solid '+(c.no_dossier===choix ? 'var(--accent)' : 'var(--border)')},
          onClick:()=>{ choix=c.no_dossier; majChoisi(); dessiner(cands); }},
          h('b',null,c.no_dossier),
          h('span',{style:{color:'var(--muted)'}},[c.machine, {attente:'En attente',en_cours:'En cours',termine:'Terminé'}[c.statut]||c.statut].filter(Boolean).join(' · ')),
          h('span',{style:{color:'var(--text2)'}},[c.client, c.ref_produit ? 'réf '+c.ref_produit : '', c.designation].filter(Boolean).join(' · ')),
          h('span',{style:{color:'var(--muted)'}},c.planned_start ? 'prévu '+_heureFr(c.planned_start)
            : (c.derniere ? 'saisi '+_heureFr(c.derniere) : '')));
        res.appendChild(b);
      });
    };
    const inp = h('input',{type:'text',className:'form-sel',value:ap.recherche||'',
      placeholder:'Rechercher (dossier, OF, réf produit, client…)',
      style:{width:'100%',background:'var(--card)'}});
    let jeton = 0, minuteur = null;
    inp.addEventListener('input',()=>{
      clearTimeout(minuteur);
      minuteur = setTimeout(async()=>{
        const t = ++jeton;
        try{
          const d = await api('/api/prod/ecarts/'+e.id+'/candidats?q='+encodeURIComponent(inp.value.trim()));
          if(t === jeton) dessiner((d && d.candidats) || []);
        }catch(err){}
      }, 220);
    });
    inp.addEventListener('keydown',ev=>{ if(ev.key==='Escape'){ inp.value=''; inp.dispatchEvent(new Event('input')); } });
    const f = ap.fictif || {};
    _ecartModal('Rattacher le dossier hors planning',
      h('p',{style:{fontSize:'13px',color:'var(--text2)',margin:'0 0 10px'}},
        'Noté par l\'opérateur : ', h('b',null,f.of||''), ' · '+(f.machine||'')+' · '+(e.detail||'')),
      inp, res, choisi,
      _ecartBoutons(()=>{
        if(!choix){ toast('Choisissez le dossier de rattachement.','error'); return; }
        corriger({to_no_dossier:choix}, 'Saisies rattachées à '+choix+'.');
      }, 'Rattacher'));
    dessiner(ap.candidats||[]);
    majChoisi();
    requestAnimationFrame(()=>{ try{ inp.focus(); inp.select(); }catch(_){} });
    return;
  }

  if(ap.action === 'machine_saisies'){
    // Dossier « en cours » au planning sans saisie : sa fiche, et les saisies
    // de sa machine depuis son démarrage prévu. Une saisie faite sous un autre
    // numéro se corrige d'un clic (fenêtre de modification de la saisie) ; un
    // dossier fini sans fin de production se règle au planning.
    const d = ap.dossier || {};
    const ref = String(d.reference||'').trim();
    const lignes = (ap.saisies||[]).map(r=>{
      const sien = String(r.no_dossier||'').trim() === ref;
      const tr = h('tr',{style:{cursor:'pointer',background: sien ? 'var(--accent-bg)' : ''},
          title:'Modifier cette saisie',
          onClick:()=>{ closeModal(); openEditModal(r); }},
        h('td',{style:{whiteSpace:'nowrap'}},_heureFr(r.date_operation)),
        h('td',null,r.operation||''),
        h('td',{style:{fontWeight: sien ? '700' : '400'}},r.no_dossier||'—'),
        h('td',null,r.operateur||''));
      return tr;
    });
    _ecartModal('Dossier '+(ref||'')+' en cours sans saisie',
      h('div',{style:{display:'flex',flexWrap:'wrap',gap:'6px 16px',fontSize:'13px',marginBottom:'10px'}},
        h('span',null,h('b',null,ref)),
        h('span',null,[d.client, d.ref_produit ? 'réf '+d.ref_produit : ''].filter(Boolean).join(' · ')),
        h('span',{style:{color:'var(--muted)'}},(d.machine||'')+' · prévu '+_heureFr(d.planned_start)
          +(d.planned_end ? ' → '+_heureFr(d.planned_end) : ''))),
      h('p',{style:{fontSize:'12px',color:'var(--muted)',margin:'0 0 8px'}},
        'Saisies de la machine depuis le démarrage prévu. Cliquez une saisie pour la rattacher au bon dossier ; '
        +'si le dossier est fini ou pas commencé, corrigez-le au planning.'),
      lignes.length
        ? h('div',{style:{maxHeight:'320px',overflowY:'auto',border:'1px solid var(--border)',borderRadius:'8px'}},
            h('table',{className:'saisies-table',style:{width:'100%',fontSize:'13px'}},
              h('thead',null,h('tr',null,h('th',null,'Date'),h('th',null,'Opération'),h('th',null,'Dossier'),h('th',null,'Opérateur'))),
              h('tbody',null,...lignes)))
        : h('p',{style:{fontSize:'13px',fontWeight:'700'}},'Aucune saisie sur la machine depuis le démarrage prévu.'),
      h('div',{style:{display:'flex',gap:'8px',justifyContent:'flex-end',marginTop:'14px'}},
        h('button',{type:'button',className:'btn-ghost',style:{background:'var(--bg)'},onClick:()=>closeModal()},'Fermer'),
        ap.lien ? h('a',{href:ap.lien,className:'btn-sm',
          style:{background:'var(--accent)',color:'white',padding:'8px 16px',borderRadius:'8px',
                 fontWeight:'700',textDecoration:'none'}},'Ouvrir au planning') : null));
    return;
  }

  if(ap.action === 'info_prod'){
    const txt = h('textarea',{rows:'3',placeholder:'À savoir pour la prochaine fois…',
      style:{width:'100%',padding:'10px 12px',borderRadius:'8px',border:'1px solid var(--border)',
             background:'var(--card)',color:'var(--text)',fontFamily:'inherit',fontSize:'13px'}});
    _ecartModal('Info prod du dossier '+(ap.no_dossier||''),
      h('div',{style:{display:'flex',justifyContent:'flex-end',marginBottom:'6px'}},
        h('button',{type:'button',className:'btn-ghost',style:{background:'var(--bg)',border:'1px solid var(--border)',
          padding:'4px 10px',borderRadius:'8px'},onClick:()=>{ txt.value='R.A.S.'; txt.focus(); }},'R.A.S.')),
      txt,
      _ecartBoutons(()=>{
        if(!txt.value.trim()){ toast('Info prod vide — « R.A.S. » si rien à signaler.','error'); return; }
        corriger({texte:txt.value.trim()}, 'Info prod enregistrée.');
      }, 'Enregistrer'));
    requestAnimationFrame(()=>{ try{ txt.focus(); }catch(_){} });
    return;
  }

  if(ap.action === 'reappliquer'){
    if(ap.erreur){ toast(ap.erreur,'error'); return; }
    const ch = (ap.apercu && ap.apercu.changements) || [];
    _ecartModal('Reporter les heures du dossier de prod',
      h('p',{style:{fontSize:'13px',color:'var(--text2)',margin:'0 0 10px'}},e.detail||''),
      !ch.length ? h('p',{style:{fontSize:'13px',fontWeight:'700',margin:'0'}},
        'Les saisies sont déjà à ces heures : il n\'y a rien à déplacer. « Reporter » clôt l\'écart.') :
      h('table',{className:'saisies-table',style:{width:'100%',fontSize:'13px'}},
        h('thead',null,h('tr',null,h('th',null,'Saisie'),h('th',null,'Avant'),h('th',null,'Après'))),
        h('tbody',null,...ch.map(c=>h('tr',null,
          h('td',null,c.operation||''),
          h('td',{style:{color:'var(--muted)'}},_heureFr(c.avant)),
          h('td',{style:{fontWeight:'700'}},_heureFr(c.apres)))))),
      h('p',{style:{fontSize:'12px',color:'var(--muted)',margin:'10px 0 0'}},
        'Les saisies enjambées changent de côté du calage ; aucune n\'est supprimée. Chaque modification est tracée.'),
      _ecartBoutons(()=>corriger({}, 'Heures reportées sur les saisies.'), 'Reporter ces heures'));
    return;
  }

  if(ap.action === 'heures'){
    const d = ap.declaration || {};
    // Date + heure en 24 h tapée au clavier : le champ date-heure du
    // navigateur passe en AM/PM selon la langue du poste.
    const champ = (libelle, iso, mesure)=>{
      const st={padding:'8px 10px',borderRadius:'8px',border:'1px solid var(--border)',
                background:'var(--bg)',color:'var(--text)',fontFamily:'inherit',fontSize:'14px'};
      const jour=h('input',{type:'date',value:iso?String(iso).slice(0,10):'',style:st});
      const heure=h('input',{type:'text',inputmode:'numeric',maxlength:'5',placeholder:'HH:MM',
        value:iso?String(iso).slice(11,16):'',style:Object.assign({},st,{width:'84px',textAlign:'center',
          fontWeight:'700',fontVariantNumeric:'tabular-nums'})});
      heure.addEventListener('input',()=>{
        const d=heure.value.replace(/\D/g,'').slice(0,4);
        heure.value = d.length>2 ? d.slice(0,2)+':'+d.slice(2) : d;
      });
      return {jour, heure, el:h('div',{style:{display:'grid',gridTemplateColumns:'120px 1fr 84px 120px',gap:'10px',
          alignItems:'center',marginBottom:'8px'}},
        h('div',{style:{fontSize:'11px',fontWeight:'700',textTransform:'uppercase',letterSpacing:'.5px',
          color:'var(--text2)'}},libelle), jour, heure,
        h('div',{style:{fontSize:'12px',color:'var(--muted)'}},'saisies : '+_heureFr(mesure)))};
    };
    const a=champ('Début calage', d.debut_calage_declare, d.debut_calage_mesure);
    const b=champ('Fin calage', d.fin_calage_declare, d.fin_calage_mesure);
    const c=champ('Fin de prod', d.fin_prod_declare, d.fin_prod_mesure);
    _ecartModal('Corriger les heures du dossier '+(d.no_dossier||''),
      d.signalement ? h('div',{style:{padding:'10px 12px',borderRadius:'8px',marginBottom:'12px',
          border:'1px solid var(--warn)',background:'rgba(251,191,36,.10)',fontSize:'13px'}},
        h('b',null,(d.declare_par||'Le conducteur')+' : '),'« '+d.signalement+' »') : null,
      a.el, b.el, c.el,
      _ecartBoutons(()=>{
        const v=x=>(x.jour.value && /^([01]\d|2[0-3]):[0-5]\d$/.test(x.heure.value))
          ? x.jour.value+'T'+x.heure.value+':00' : '';
        if(!v(a) || !v(b) || !v(c)){ toast('Heure invalide — format HH:MM, de 00:00 à 23:59.','error'); return; }
        corriger({debut_calage:v(a), fin_calage:v(b), fin_prod:v(c)}, 'Heures corrigées et reportées.');
      }, 'Corriger et reporter'));
    return;
  }

  if(ap.action === 'saisie'){
    if(!ap.saisie){ toast('Saisie concernée introuvable — ouvrez le dossier dans Saisies.','error'); return; }
    closeModal();
    await allerASaisie(ap.saisie);
    toast('Saisie concernée surlignée : corrigez-la, puis validez l\'écart.','info');
    return;
  }

  if(ap.lien) window.location.href = ap.lien;
}

// Ouvrir Saisies centré sur une saisie : le jour et la machine de la saisie,
// sans autre filtre, dans l'ordre chronologique — la saisie est vue avec ce
// qui l'entoure sur la machine ce jour-là. La ligne est centrée et surlignée.
// Les filtres passent par S.fv : l'adresse les reprend au rendu.
async function allerASaisie(saisie){
  const jour = String(saisie.date_operation || '').slice(0, 10);
  if(/^\d{4}-\d{2}-\d{2}$/.test(jour)){ S.fv.date_from = jour; S.fv.date_to = jour; }
  S.fv.machines = saisie.machine ? [String(saisie.machine)] : [];
  S.fv.operateurs = [];
  S.fv.dossiers = [];
  S.sortState = {col:null, asc:true};
  // Une saisie de production masquée par la bascule ne pourrait pas être montrée.
  const aff = saisiesAffichage();
  if(!aff.prod){
    S.saisiesAffichage = Object.assign({}, aff, {prod:true});
    try{ localStorage.setItem(SAISIES_AFFICHAGE_CLE, JSON.stringify(S.saisiesAffichage)); }catch(_){}
  }
  S.page = 'production';
  S.subPage = 'saisies';
  await applyF();
  render();
  centrerSaisie(saisie);
}
function centrerSaisie(saisie, essai){
  const cle = String(saisieSelKey(Object.assign({kind:'prod'}, saisie)));
  const tr = document.querySelector('tr.data-row[data-cle="'+(window.CSS && CSS.escape ? CSS.escape(cle) : cle)+'"]');
  if(!tr){
    if(_mpmPortrait()) return;  // fil de cartes sur téléphone : pas de ligne à centrer
    // Le tableau peut se dessiner une image plus tard (chargement, défilement miroir).
    if((essai||0) < 10) setTimeout(()=>centrerSaisie(saisie, (essai||0)+1), 80);
    else toast('Saisie hors de la page affichée — elle est peut-être sur la page suivante.','error');
    return;
  }
  tr.scrollIntoView({block:'center', behavior:'smooth'});
  tr.style.outline = '2px solid var(--accent)';
  tr.style.outlineOffset = '-2px';
  setTimeout(()=>{ tr.style.outline = ''; tr.style.outlineOffset = ''; }, 4000);
}

// Filtre par type d'écart : dans l'adresse (clé `ecart`), comme tout filtre.
// La recherche texte n'y va pas : c'est une saisie en cours (url-etat.md).
function _ecartsFiltres(liste){
  const f = S.ecartsFiltre || '';
  const q = String(S.ecartsRecherche||'').trim().toLowerCase();
  return liste.filter(e=>(!f || e.regle===f)
    && (!q || [e.titre, e.detail, e.objet_ref, e.regle_titre].join(' ').toLowerCase().indexOf(q) !== -1));
}

// Sélection pour la validation groupée : ids cochés, hors adresse (étape
// d'un geste en cours, comme une confirmation — url-etat.md).
function _ecartsSel(){ return S.ecartsSel || (S.ecartsSel = new Set()); }

function _ecartLigne(e, surCoche){
  const couleur = g => g==='haute' ? 'var(--danger)' : g==='moyenne' ? 'var(--warn)' : 'var(--muted)';
  const coche = h('input',{type:'checkbox','aria-label':'Sélectionner cet écart',
    style:{width:'16px',height:'16px',cursor:'pointer',accentColor:'var(--accent)',margin:'0'}});
  coche.checked = _ecartsSel().has(e.id);
  coche.addEventListener('change',()=>{
    if(coche.checked) _ecartsSel().add(e.id); else _ecartsSel().delete(e.id);
    if(surCoche) surCoche();
  });
  const libAction = {rattacher:'Rattacher', reappliquer:'Reporter les heures', heures:'Corriger les heures',
                     saisie:'Ouvrir la saisie', machine_saisies:'Voir les saisies', planning:'Ouvrir au planning',
                     info_prod:'Saisir l\'info prod', lien:'Ouvrir'};
  return h('div',{style:{display:'grid',gridTemplateColumns:'16px 10px 1fr auto',gap:'12px',
      alignItems:'center',padding:'10px 4px',borderBottom:'1px solid var(--border)',
      background:_ecartsSel().has(e.id)?'var(--accent-bg)':''}},
    coche,
    h('span',{style:{width:'10px',height:'10px',borderRadius:'50%',background:couleur(e.gravite)},
      title:'Gravité '+(e.gravite||'')}),
    h('div',{style:{minWidth:'0'}},
      h('div',{style:{fontSize:'13px',fontWeight:'700'}},
        e.regle_titre, h('span',{style:{fontWeight:'500',color:'var(--text2)'}},' · '+e.titre)),
      h('div',{style:{fontSize:'12px',color:'var(--muted)',marginTop:'2px'}},e.detail||'')),
    h('div',{style:{display:'flex',gap:'6px',flexShrink:'0'}},
      h('button',{type:'button',className:'btn-ghost',
        style:{background:'var(--bg)',border:'1px solid var(--border)',padding:'6px 12px',borderRadius:'8px',fontWeight:'700'},
        onClick:()=>openValiderEcart(e)},iconEl('check',13),' Valider'),
      h('button',{type:'button',className:'btn-sm',
        style:{background:'var(--accent)',color:'white',border:'none',padding:'6px 12px',borderRadius:'8px',fontWeight:'700'},
        onClick:()=>openCorrigerEcart(e)},iconEl('pencil',13),' '+(libAction[e.action]||'Corriger'))));
}

function renderProdEcarts(){
  if(!isAdmin(S.user)) return null;
  const liste = S.prodEcarts;
  if(liste == null){
    // Arrivée directe sur l'onglet : aucun chemin de démarrage n'a encore
    // chargé la liste, le bloc la demande lui-même (une seule fois).
    if(!S._prodEcartsEnCours){
      S._prodEcartsEnCours = true;
      loadProdEcarts().then(()=>{ S._prodEcartsEnCours = false; render(); });
    }
    return h('div',{className:'card',style:{marginBottom:'16px'}},
      h('div',{className:'card-empty'},'Chargement des écarts à traiter…'));
  }
  // Pastilles par type, avec leur nombre ; un type disparu de la liste
  // (tout validé) libère le filtre.
  const types = {};
  liste.forEach(e=>{ (types[e.regle] = types[e.regle] || {titre:e.regle_titre, n:0}).n++; });
  if(S.ecartsFiltre && !types[S.ecartsFiltre]) S.ecartsFiltre = '';
  const horsCompteur = new Set(S.prodEcartsHors || []);
  const pastille = (code, libelle, n)=>{
    const actif = (S.ecartsFiltre||'') === code;
    return h('button',{type:'button',onClick:()=>set({ecartsFiltre:code}),
      title: horsCompteur.has(code) ? 'Hors compteur « À traiter »' : '',
      style:{padding:'5px 10px',borderRadius:'999px',fontSize:'12px',fontWeight:'700',cursor:'pointer',
        fontFamily:'inherit',border:'1px solid '+(actif?'var(--accent)':'var(--border)'),
        background:actif?'var(--accent-bg)':'var(--card)',color:actif?'var(--accent)':'var(--text2)',
        opacity:horsCompteur.has(code)?'.6':'1'}},
      libelle+' '+n);
  };
  // La liste se redessine seule pendant la frappe : la barre de recherche
  // n'est jamais reconstruite, elle garde le focus.
  const zone = h('div',{style:{padding:'0 14px 6px'}});
  // Une sélection ne garde que les écarts encore dans la liste.
  const presents = new Set(liste.map(e=>e.id));
  _ecartsSel().forEach(id=>{ if(!presents.has(id)) _ecartsSel().delete(id); });
  const redessiner = ()=>{
    const vues = _ecartsFiltres(liste);
    const sel = _ecartsSel();
    const nSel = sel.size;
    const tousVus = vues.length > 0 && vues.every(e=>sel.has(e.id));
    const tout = h('input',{type:'checkbox','aria-label':'Sélectionner les écarts affichés',
      style:{width:'16px',height:'16px',cursor:'pointer',accentColor:'var(--accent)',margin:'0'}});
    tout.checked = tousVus;
    tout.indeterminate = !tousVus && vues.some(e=>sel.has(e.id));
    tout.addEventListener('change',()=>{
      vues.forEach(e=>{ if(tout.checked) sel.add(e.id); else sel.delete(e.id); });
      redessiner();
    });
    // Barre de sélection : la case « tout » porte sur les écarts AFFICHÉS
    // (filtre et recherche compris) ; l'action, sur tout ce qui est coché.
    const barre = vues.length ? h('div',{style:{display:'flex',alignItems:'center',gap:'12px',
        padding:'8px 4px',borderBottom:'1px solid var(--border)',fontSize:'13px',minHeight:'36px'}},
      tout,
      nSel
        ? h('span',{style:{fontWeight:'700'}},nSel+' sélectionné'+(nSel>1?'s':''))
        : h('span',{style:{color:'var(--muted)'}},'Tout sélectionner'),
      nSel ? h('div',{style:{display:'flex',gap:'6px',marginLeft:'auto'}},
        h('button',{type:'button',className:'btn-ghost',
          style:{background:'var(--bg)',border:'1px solid var(--border)',padding:'6px 12px',borderRadius:'8px'},
          onClick:()=>{ sel.clear(); redessiner(); }},'Désélectionner'),
        h('button',{type:'button',className:'btn-sm',
          style:{background:'var(--accent)',color:'white',border:'none',padding:'6px 12px',borderRadius:'8px',fontWeight:'700'},
          onClick:()=>openValiderEcartsGroupe(Array.from(sel))},iconEl('check',13),' Valider la sélection')) : null) : null;
    zone.replaceChildren(...(vues.length ? [barre, ...vues.map(e=>_ecartLigne(e, redessiner))]
      : [h('div',{className:'card-empty'}, liste.length
          ? 'Aucun écart pour « '+(S.ecartsRecherche||'')+' ».'
          : 'Rien à traiter : aucune saisie à valider ou corriger.')]));
  };
  const recherche = h('input',{type:'text',value:S.ecartsRecherche||'',
    placeholder:'Rechercher (dossier, client, machine…)',
    style:{flex:'1 1 220px',minWidth:'180px',padding:'7px 10px',borderRadius:'8px',border:'1px solid var(--border)',
           background:'var(--card)',color:'var(--text)',fontFamily:'inherit',fontSize:'13px'}});
  recherche.addEventListener('input',()=>{ S.ecartsRecherche = recherche.value; redessiner(); });
  recherche.addEventListener('keydown',ev=>{ if(ev.key==='Escape'){ recherche.value=''; S.ecartsRecherche=''; redessiner(); } });
  redessiner();
  // Liste de travail : volontairement pas capturable en widget (pas de
  // data-bloc), la pastille du portail porte déjà le nombre.
  const nCompte = _ecartsComptes(liste).length;
  return h('div',{className:'card',style:{marginBottom:'16px'}},
    h('div',{className:'card-header'},
      h('h3',null,iconEl('alert-triangle',15),' À traiter'),
      h('div',{style:{display:'flex',alignItems:'center',gap:'8px',marginLeft:'auto'}},
        nCompte ? h('span',{className:'nav-tab-badge',
          title:nCompte===liste.length ? '' : (liste.length-nCompte)+' écart(s) hors compteur'},String(nCompte)) : null,
        h('button',{type:'button',className:'btn-ghost',title:'Catégories comptées dans « À traiter »',
          'aria-label':'Réglages du compteur',
          style:{background:'var(--bg)',border:'1px solid var(--border)',padding:'5px 8px',borderRadius:'8px'},
          onClick:()=>openReglagesEcarts()}, iconEl('settings',14)))),
    liste.length ? h('div',{style:{display:'flex',flexWrap:'wrap',gap:'6px',alignItems:'center',padding:'4px 14px 10px'}},
      pastille('', 'Tous', liste.length),
      ...Object.keys(types).map(c=>pastille(c, types[c].titre, types[c].n)),
      recherche) : null,
    zone);
}

// ── Saisies : durées et métrages ─────────────────────────────────
// Partagés par le tableau, le fil mobile et l'export PDF : deux rendus de la
// même page ne doivent jamais donner deux chiffres pour le même dossier.
function fmtDurMin(m){
  if(m==null||!isFinite(m)||m<=0) return '-';
  const mm = Math.round(Number(m));
  if(mm < 60) return mm+' min';
  const hh = Math.floor(mm/60);
  const rm = mm%60;
  return hh+' h '+String(rm).padStart(2,'0')+' min';
}

function saisiesAvecDurees(baseRows){
  const rows = (baseRows||[]).slice();
  // Durée = écart avec la saisie suivante du même opérateur (en minutes)
  // v2.3.43 : les acks d'alertes n'ont pas de durée et ne rentrent pas
  // dans le calcul de la saisie précédente/suivante.
  // 01/09/2026 : les mouvements de stock non plus. Une entrée Z1, une sortie
  // matière, c'est un événement instantané — l'opérateur déclare ce qui sort
  // de la machine, il ne s'arrête pas de produire pour le faire. Les compter
  // coupait la production en deux : « 03 Production 1 h 08 » là où la machine
  // avait tourné 1 h 18, les 10 minutes manquantes étant attribuées à
  // l'entrée Z1. L'écran donnait donc un temps de production différent de
  // celui du point de production, qui lit `production_data` seul.
  // `kind` ou `operation_category` : la timeline unifiee remplit tantot l'un,
  // tantot l'autre selon la route qui l'a servie. Le rendu teste deja les
  // deux, le calcul de duree doit faire pareil.
  const SANS_DUREE = new Set(['alert_ack', 'stock_pf', 'stock_mp']);
  const sansDuree = r => SANS_DUREE.has(r.kind) || SANS_DUREE.has(r.operation_category);
  const byOp = new Map();
  rows.forEach(r=>{
    if(sansDuree(r)) return;
    const k = String(r.operateur||'').trim();
    if(!byOp.has(k)) byOp.set(k, []);
    byOp.get(k).push(r);
  });
  byOp.forEach(list=>{
    list.sort((a,b)=>{
      const da = Date.parse(String(a.date_operation||'')) || 0;
      const db = Date.parse(String(b.date_operation||'')) || 0;
      if(da !== db) return da - db;
      return (Number(a.id)||0) - (Number(b.id)||0);
    });
    for(let i=0;i<list.length;i++){
      const cur = list[i];
      const nxt = list[i+1];
      let dur = null;
      if(nxt){
        const t1 = Date.parse(String(cur.date_operation||'')) || NaN;
        const t2 = Date.parse(String(nxt.date_operation||'')) || NaN;
        if(isFinite(t1) && isFinite(t2) && t2 >= t1){
          const m = Math.round((t2 - t1)/60000);
          // Filtre anti-absurde (ex: oubli badgeage) : > 12h => on masque
          dur = (m > 0 && m <= 12*60) ? m : null;
        }
      }
      cur.duree_min = dur;
    }
  });
  return rows;
}

// Métrage dossier (Fin dossier = compteur fin - compteur début), posé en
// r._metrage_dossier sur les lignes 89 et 90. Modifie les lignes en place.
// Fin de calage : la DERNIÈRE saisie d'une suite de calage (celle que le
// « Production » suivant ferme) reçoit r._fin_calage = {minutes, metres}.
// C'est la ligne de calage qui porte la fin de calage, pas la reprise. Durée depuis la première saisie de
// la suite ; mètres = compteur relevé à ce « Production » − dernier compteur
// relevé avant le début du calage. Même règle que gache_calage() côté serveur
// (app/services/calage_cloture.py) : une saisie d'une autre catégorie coupe
// la suite, un relevé manquant laisse les mètres vides.
function saisiesMarquerFinsCalage(rows){
  const HORS = new Set(['alert_ack', 'stock_pf', 'stock_mp']);
  const chrono = rows.filter(r => !HORS.has(r.kind) && !HORS.has(r.operation_category)
                               && !Number(r.est_annule||0))
    .sort((a,b)=>(a.date_operation||'').localeCompare(b.date_operation||'')
                 || (Number(a.id)||0) - (Number(b.id)||0));
  const parMachine = {};
  const compteur = r => {
    const c = r.operation_code || '';
    const v = c === '01' ? (r.metrage_total_debut ?? r.metrage_prevu)
            : (c === '89' || c === '90') ? (r.metrage_total_fin ?? r.metrage_reel)
            : r.metrage_compteur;
    return v != null && v !== '' ? parseFloat(v) : null;
  };
  chrono.forEach(r=>{
    const st = parMachine[r.machine||''] || (parMachine[r.machine||''] = {debut:null, ctrAvant:null, dernierCtr:null, derniere:null});
    const cat = r.operation_category || '';
    if(cat === 'calage'){
      if(st.debut == null){ st.debut = r.date_operation; st.ctrAvant = st.dernierCtr; }
      st.derniere = r;
    } else if(cat === 'production' && st.debut != null){
      const t0 = Date.parse(st.debut), t1 = Date.parse(r.date_operation||'');
      const ctr = r.metrage_compteur != null ? parseFloat(r.metrage_compteur) : null;
      const metres = (ctr != null && st.ctrAvant != null && ctr >= st.ctrAvant) ? ctr - st.ctrAvant : null;
      (st.derniere || r)._fin_calage = {minutes: (isFinite(t0) && isFinite(t1) && t1 >= t0) ? Math.round((t1-t0)/60000) : null,
                       metres: metres, ctr: ctr};
      st.debut = null;
    } else {
      st.debut = null;
    }
    const c = compteur(r);
    if(c != null) st.dernierCtr = c;
  });
}

function saisiesCalculerMetrages(rows){
  saisiesMarquerFinsCalage(rows);
  const debutByDossier = {}; // no_dossier → compteur début (metrage_total_debut ?? metrage_prevu)
  const chrono = [...rows].sort((a,b)=>(a.date_operation||'').localeCompare(b.date_operation||''));
  chrono.forEach(r=>{
    if(r.operation_code==='01' && r.no_dossier){
      const ctr = r.metrage_total_debut ?? r.metrage_prevu;
      if(ctr!=null) debutByDossier[r.no_dossier] = parseFloat(ctr);
    }
    if(r.operation_code==='89' && r.no_dossier){
      const finCtr  = r.metrage_total_fin ?? null;   // compteur fin uniquement
      const debutCtr = debutByDossier[r.no_dossier] ?? null;
      if(finCtr!=null && debutCtr!=null){
        r._metrage_dossier = parseFloat(finCtr) - debutCtr;  // fin_counter − debut_counter
      } else if(r.metrage_reel!=null && debutCtr!=null && !r.metrage_total_fin){
        // Ancien format : metrage_reel était le compteur fin (avant introduction des nouvelles colonnes)
        r._metrage_dossier = parseFloat(r.metrage_reel) - debutCtr;
      }
      // Si metrage_total_fin absent et metrage_reel = valeur directe produite : pas de calcul
    }
    if(r.operation_code==='90' && r.no_dossier){
      // Annulation de dossier : la trace porte elle-meme le compteur de
      // debut du cycle annule et celui releve a l'annulation. Le metrage
      // consomme avant l'annulation reste donc mesurable.
      const finCtr   = r.metrage_total_fin ?? r.metrage_reel ?? null;
      const debutCtr = r.metrage_total_debut ?? r.metrage_prevu ?? debutByDossier[r.no_dossier] ?? null;
      if(finCtr!=null && debutCtr!=null){
        r._metrage_dossier = parseFloat(finCtr) - parseFloat(debutCtr);
      }
    }
  });
}

function renderSaisies(){
  const d=S.saisies;
  if(!d) return h('div',{className:'card-empty'},'Chargement...');
  // Pour fabrication: utiliser nom si operateur_lie n'est pas défini
  const userOperateur = (S.user && (S.user.operateur_lie || S.user.nom)) || '';
  if(!canViewAllProd(S.user) && !userOperateur)
    return h('div',{className:'card'},h('div',{className:'card-blocked'},h('div',{className:'cb-icon'},iconEl('lock',32)),h('div',{className:'cb-msg'},'Compte non lié à un opérateur.')));
 
  const readOnly=isFab(S.user);
 
 
  // ── Tri ──────────────────────────────────────────────────────
  let rows=saisiesAvecDurees(d.rows||[]);
  if(S.sortState.col) rows=sortRows(rows,S.sortState.col,S.sortState.asc);

  // ── Calcul métrage dossier (Fin dossier = compteur fin - compteur début) ──
  // Priorité aux colonnes dédiées metrage_total_debut / metrage_total_fin.
  // Fallback sur metrage_prevu / metrage_reel pour les anciennes lignes sans compteurs.
  saisiesCalculerMetrages(rows);

  // Bascules Z1 / alertes : on filtre APRÈS les durées et les métrages,
  // qui se calculent sur la page complète. Remonté au-dessus de COLS pour
  // servir les deux rendus, le tableau et le fil de cartes.
  const affichage = saisiesAffichage();
  const rowsVisibles = rows.filter(r=>saisieVisible(r, affichage));

  // Portrait telephone : onze colonnes ne rentrent pas sur 390 px et la
  // scrollbar miroir ne se manipule pas au doigt. Meme donnee, meme
  // fenetre d'edition au tap — seule la presentation change.
  if(_mpmPortrait()) return renderMpmSaisies(d, rowsVisibles, readOnly);

  const COLS=[
    {key:'date_operation',  label:'Date'},
    {key:'operation',       label:'Opération'},
    {key:'duree_min',       label:'Durée'},
    {key:'operateur',       label:'Opérateur'},
    {key:'machine',         label:'Machine'},
    {key:'no_dossier',      label:'Dossier'},
    {key:'client',          label:'Client'},
    {key:'quantite_traitee',   label:'Qté traitée'},
    {key:'metrage_reel',    label:'Métrage (m)'},
    {key:'commentaire',     label:'Commentaire'},
    {key:'_badge',          label:''},
  ];
 
  // ── Header avec tri ──────────────────────────────────────────
  const ths=COLS.map(col=>{
    if(col.key==='_badge') return h('th',null,'');
    const isSorted=S.sortState.col===col.key;
    const arrow=isSorted?(S.sortState.asc?' ↑':' ↓'):'';
    const th=h('th',{style:{cursor:'pointer',userSelect:'none',whiteSpace:'nowrap'}},col.label+arrow);
    th.addEventListener('click',()=>{
      if(S.sortState.col===col.key){S.sortState.asc=!S.sortState.asc;}
      else{S.sortState={col:col.key,asc:true};}
      render();
    });
    return th;
  });
 
  // ── Checkbox "tout sélectionner" ─────────────────────────────

  // Toutes les lignes se sélectionnent, sauf les saisies neutralisées par une
  // annulation de dossier. Les alertes et mouvements de stock ne passent pas
  // par Annuler / Rétablir : leur suppression est définitive (voir bulkDelete).
  const allIds=rowsVisibles.filter(r=>!Number(r.est_annule||0)).map(saisieSelKey);
  const allChecked=allIds.length>0&&allIds.every(id=>S.selectedRows.has(id));
  const chkAll=h('input',{type:'checkbox'});
  chkAll.checked=allChecked;
  chkAll.addEventListener('change',()=>{
    if(chkAll.checked) allIds.forEach(id=>S.selectedRows.add(id));
    else S.selectedRows.clear();
    render();
  });
  const thChk=h('th',null,chkAll);
  ths.unshift(thChk);
 
  const tbody=h('tbody',null);
 
  rowsVisibles.forEach((row, rowIdx)=>{
    const fictifRow = isFictifSaisieRow(row);
    // Saisie neutralisee par une annulation de dossier (MyProd fabrication) :
    // conservee pour l'audit, exclue de toutes les statistiques, non modifiable.
    // 07/09/2026 : l'annulation ne pose plus est_annule (le temps passe et la
    // matiere engagee sont reels et restent dans les chiffres). Ce cas ne
    // concerne donc plus que les bases pas encore migrees.
    const annuleRow = !!Number(row.est_annule||0);
    // Saisie d'un cycle annule mais qui COMPTE : elle porte le motif sans
    // porter est_annule. On la marque, on ne la barre pas — la barrer
    // laisserait croire qu'elle est sortie des totaux.
    const cycleAnnule = !annuleRow && !!(row.annule_motif||'').trim()
                        && (row.operation_code||'') !== '90';
    const annuleTip = annuleRow
      ? ('Saisie annulée avec le dossier'
          + (row.annule_motif ? ' — '+row.annule_motif : '')
          + (row.annule_par ? ' (par '+row.annule_par+')' : '')
          + (row.annule_le ? ' le '+fD(row.annule_le) : ''))
      : '';
    const cycleTip = cycleAnnule
      ? ('Cycle annulé — '+row.annule_motif
          + (row.annule_par ? ' (par '+row.annule_par+')' : '')
          + (row.annule_le ? ' le '+fD(row.annule_le) : '')
          + '\nLa saisie reste comptée : le temps passé et la matière engagée sont réels.')
      : '';
    // Fin de production où l'opérateur a choisi « Dossier terminé » : un trait
    // sous la ligne ferme visuellement le dossier.
    const finDossierRow = (row.operation_code||'')==='89' && Number(row.fin_dossier)===1;
    // Dernière saisie d'un calage : même mise en avant, en orange.
    const finCalage = !annuleRow ? row._fin_calage : null;
    const tr=h('tr',{className:'data-row'+(fictifRow?' saisie-row-fictif':'')+(annuleRow?' saisie-row-annule':'')+(finDossierRow?' saisie-row-fin-dossier':'')+(finCalage?' saisie-row-fin-calage':''),
      'data-cle':String(saisieSelKey(row)),
      style:{cursor:(readOnly||annuleRow)?'default':'pointer'}});
    if(annuleRow) tr.title = annuleTip;
    else if(cycleAnnule) tr.title = cycleTip;
    // PAR — contrastes plus forts + catégorie production en vert
    const opCode = row.operation_code || '';
    const cat    = row.operation_category || '';

    // v2.3.43 : nouveau kind 'alert_ack' — alertes maintenance validées
    const isAlertAck = row.kind === 'alert_ack';
    const isStockRow = row.kind === 'stock_pf' || row.kind === 'stock_mp';
    const selKey = saisieSelKey(row);

    let rowBg = '';
    if (isAlertAck) {
      rowBg = 'color-mix(in srgb,var(--accent,#22d3ee) 10%,transparent)';           // v2.3.43 : cyan discret alertes validées
    } else if (fictifRow) {
      rowBg = 'rgba(167,139,250,.10)';          // dossier fictif (FICTIF:)
    } else if (row.operation_severity === 'critique') {
      rowBg = 'rgba(248,113,113,.18)';          // rouge soutenu
    } else if (row.operation_severity === 'attention') {
      rowBg = 'rgba(251,191,36,.18)';           // jaune soutenu
    } else if (row.kind === 'stock_pf' || row.kind === 'stock_mp' || cat === 'stock_pf' || cat === 'stock_mp') {
      rowBg = 'rgba(196,181,253,.22)';          // violet pastel mouvements stock (EP/SP/EM/SM)
    } else if (cat === 'production' || opCode === '03' || opCode === '88') {
      rowBg = 'rgba(52,211,153,.12)';           // vert production
    } else if (cat === 'personnel' || opCode === '86' || opCode === '87') {
      rowBg = 'rgba(167,139,250,.10)';          // violet discret arrivée/départ
    } else if (cat === 'calage' || opCode === '02') {
      rowBg = 'rgba(251,191,36,.08)';           // jaune doux calage
    }
    if (annuleRow) { rowBg = 'rgba(248,113,113,.08)'; tr.style.opacity = '.6'; }
    // Cycle annule : teinte ambre, pleine opacite. La ligne compte toujours,
    // elle n'est ni barree ni grisee. Un box-shadow inset ne rend pas sur un
    // <tr> en border-collapse : c'est le fond qui fait le bloc visuel.
    if (cycleAnnule) rowBg = 'rgba(251,191,36,.13)';
    if (rowBg) tr.style.background = rowBg;
    if (S.selectedRows.has(selKey)) tr.style.background = 'color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)';

    // v2.3.43 : les acks d'alertes sont TOUJOURS cliquables (même en readOnly)
    // et ouvrent le viewer partagé MysifaAckViewer.open.
    if(isAlertAck){
      tr.style.cursor = 'pointer';
      tr.addEventListener('click',()=>_openAlertAckViewer(row));
    } else if(!readOnly && !annuleRow){
      tr.addEventListener('click',()=>{ if(row.kind==='stock_pf'||row.kind==='stock_mp') openEditStockModal(row); else openEditModal(row); });
    }
 
    // Checkbox ligne — absente seulement pour les saisies annulées
    if(annuleRow){
      tr.appendChild(h('td',null));
    } else {
      const chk=h('input',{type:'checkbox'});
      chk.checked=S.selectedRows.has(selKey);
      chk.addEventListener('click',e=>e.stopPropagation());
      chk.addEventListener('change',()=>{
        if(chk.checked) S.selectedRows.add(selKey);
        else S.selectedRows.delete(selKey);
        render();
      });
      const tdChk=h('td',null,chk);
      tdChk.addEventListener('click',e=>e.stopPropagation());
      tr.appendChild(tdChk);
    }

    let badge=null;
    if(!annuleRow && opCode==='90') badge=h('span',{className:'badge-annulation-trace',
      title:(row.annule_motif?('Motif : '+row.annule_motif):'Annulation de dossier'),
      style:{background:'rgba(251,191,36,.16)',color:'#fbbf24',border:'1px solid rgba(251,191,36,.45)',padding:'2px 8px',borderRadius:'6px',fontSize:'10px',fontWeight:'700',letterSpacing:'.3px',whiteSpace:'nowrap'}
    },'ANNULATION');
    else if(annuleRow) badge=h('span',{className:'badge-annule-saisie',title:annuleTip,
      style:{background:'rgba(248,113,113,.16)',color:'#f87171',border:'1px solid rgba(248,113,113,.45)',padding:'2px 8px',borderRadius:'6px',fontSize:'10px',fontWeight:'700',letterSpacing:'.3px',whiteSpace:'nowrap'}
    },'ANNULÉ');
    else if(row.est_manuel) badge=h('span',{className:'badge-manuel'},'+ Manuel');
    else if(row.modifie_par) badge=h('span',{className:'badge-modif',title:'Modifié par '+row.modifie_par+' le '+fD(row.modifie_le)},'✏ Corrigé');
    // Pas de badge « cycle annulé » ici : le marqueur est dans la colonne
    // Opération, où rien ne le dispute. La colonne badge sert la qualité de
    // saisie (« + Manuel », « Corrigé ») et ne doit pas être prise.
 
    tr.appendChild(h('td',{style:{fontSize:'11px',color:'var(--muted)',whiteSpace:'nowrap',fontFamily:'monospace'}},fDSecs(row.date_operation)));
    tr.appendChild(h('td',(finDossierRow||finCalage)?{className:'td-op-cloture'}:null,row.operation||'-',
      finCalage
        ? h('span',{className:'saisie-pill-fin-calage',
            title:'Calage de '+fmtDurMin(finCalage.minutes)
              +(finCalage.metres!=null ? ' · '+fN(finCalage.metres)+' m passés au calage' : ' · compteur non relevé')},
            'Fin de calage · '+fmtDurMin(finCalage.minutes))
        : null,
      cycleAnnule
        ? h('span',{title:cycleTip,
            style:{marginLeft:'6px',padding:'1px 6px',borderRadius:'4px',fontSize:'10px',
                   fontWeight:'700',letterSpacing:'.2px',whiteSpace:'nowrap',
                   background:'rgba(251,191,36,.18)',color:'#fbbf24',
                   border:'1px solid rgba(251,191,36,.45)'}},'cycle annulé')
        : null,
      finDossierRow
        ? h('span',{className:'saisie-pill-cloture',title:'Dossier terminé à cette fin de production'},'Dossier clôturé')
        : null));
    tr.appendChild(h('td',{style:{whiteSpace:'nowrap',color:'var(--muted)'}},fmtDurMin(row.duree_min)));
    tr.appendChild(h('td',null,opName(row.operateur)));
    tr.appendChild(h('td',null,row.machine||'-'));
    tr.appendChild(h('td',null,row.no_dossier||'-'));
    tr.appendChild(h('td',{className:'td-client',title:row.client||''},row.client||'-'));
    // Sur un mouvement matiere saisi dans une autre unite que l'unite de stock,
    // on rappelle le geste : « 1 200 (1 palette) » plutot qu'un 1 200 nu.
    tr.appendChild(h('td',null,
      fN(row.quantite_traitee)
      + (function(){
          const u = String(row.unite_saisie||'').toLowerCase();
          const q = row.quantite_saisie;
          if(!u || u === 'kg' || q == null) return '';
          const n = Number(q);
          const nom = (u === 'palette' ? 'palette' : u === 'carton' ? 'carton' : '');
          if(!nom) return '';
          return ' (' + fN(n) + ' ' + nom + (Math.abs(n) > 1 ? 's' : '') + ')';
        })()
    ));
    tr.appendChild(h('td',{style:{color:'var(--c3)'}},
      (finCalage && finCalage.metres!=null)
        ? h('span',{style:{color:'var(--warn)',fontWeight:'700'},
            title:'Gâche de calage = compteur à la fin du calage − compteur avant le calage'},
            '⇒ '+fN(finCalage.metres)+' m calage')
        : row._metrage_dossier!=null
        ? (()=>{
            const finCtr   = row.metrage_total_fin   ?? row.metrage_reel;
            const debutCtr = row.metrage_total_debut != null
              ? row.metrage_total_debut
              : (finCtr!=null ? finCtr - row._metrage_dossier : null);
            const tip = 'Métrage produit = compteur fin − compteur début'
              + (finCtr!=null   ? '\nFin : '+fN(finCtr)+' m'   : '')
              + (debutCtr!=null ? '\nDébut : '+fN(debutCtr)+' m' : '');
            return h('span',{title:tip},'⇒ '+fN(row._metrage_dossier)+' m');
          })()
        : row.metrage_total_fin!=null   ? fN(row.metrage_total_fin)+' m (cpt fin)'
        : row.metrage_reel!=null        ? fN(row.metrage_reel)+' m'
        : row.metrage_total_debut!=null ? h('span',{style:{color:'var(--muted)',fontSize:'11px'}},fN(row.metrage_total_debut)+' m (déb.)')
        : row.metrage_prevu!=null       ? h('span',{style:{color:'var(--muted)',fontSize:'11px'}},fN(row.metrage_prevu)+' m (déb.)')
        : '-'));
    // v2.3.43 : commentaire toujours lecture seule pour un ack (id string non éditable)
    if(annuleRow){
      const txt = (row.commentaire||'').trim();
      const motif = (row.annule_motif||'').trim();
      tr.appendChild(h('td',{className:'td-commentaire',
        style:{maxWidth:'460px',minWidth:'260px',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'},title:annuleTip},
        txt ? txt+(motif?' · ':'') : '',
        motif ? h('span',{style:{color:'#f87171',fontStyle:'italic'}},'Motif : '+motif) : null
      ));
    }else if(readOnly || isAlertAck || isStockRow){
      // Stock : la note se modifie dans la fenêtre du mouvement. L'édition en
      // ligne passe par /api/saisies/{id}, qui viserait la saisie de
      // production portant le même id.
      tr.appendChild(h('td',{className:'td-commentaire',title:row.commentaire||'',
        style:{maxWidth:'460px',minWidth:'260px',overflow:'hidden',textOverflow:'ellipsis'}},row.commentaire||''));
    }else{
      tr.appendChild(makeEditableComment(row));
    }
    tr.appendChild(h('td',null,badge));

    // Mêmes boutons +/− sur toutes les lignes. Les alertes et mouvements de
    // stock se suppriment par leur propre route (supprimerLigneAnnexe).
    if(!readOnly && !annuleRow){
      const addBtn=h('button',{className:'add-row-btn',title:'Insérer une ligne après',onClick:e=>{e.stopPropagation();openAddModal(row);}},'+');
      const delBtn=h('button',{className:'add-row-btn',title:'Supprimer cette ligne',
        style:{left:'calc(50% + 18px)',background:'var(--danger)',borderColor:'var(--bg)'},
        onClick:async e=>{
          e.stopPropagation();
          if(isAlertAck || isStockRow){
            if(!(await prodConfirmerTexte(isAlertAck
              ? 'Supprimer cette validation d\'alerte ? La suppression est définitive.'
              : 'Supprimer ce mouvement de stock ? La suppression est définitive.',
              {title:isAlertAck?'Supprimer la validation d\'alerte':'Supprimer le mouvement de stock',confirmLabel:'Supprimer',danger:true}))) return;
            try{
              await supprimerLigneAnnexe(row);
              S.selectedRows.delete(selKey);
              toast(isAlertAck ? 'Validation d\'alerte supprimée.' : 'Mouvement de stock supprimé.');
              await loadSaisies();
            }catch(err){ toast(err.message,'error'); }
            return;
          }
          if(!(await prodConfirmer({title:'Supprimer la saisie',message:'Supprimer cette saisie ?',confirmLabel:'Supprimer',danger:true})))return;
          pushUndo('delete',row);
          try{
            await api('/api/saisies/'+row.id,{method:'DELETE'});
            toast('Saisie supprimée');await loadSaisies();
          }catch(err){undoStack.pop();toast(err.message,'error');}
        }
      },'−');
      const firstTd=tr.querySelector('td:nth-child(2)');
      if(firstTd){firstTd.style.position='relative';firstTd.appendChild(addBtn);firstTd.appendChild(delBtn);}
    }
    // Poignée de recopie : coin bas-droit des cellules modifiables, comme dans
    // un tableur. Saisies de production uniquement.
    if(!readOnly && !annuleRow && !isAlertAck && !isStockRow){
      RECOPIE_CHAMPS.forEach(champ=>{
        const td = tr.children[COLS.findIndex(c=>c.key===champ)+1];
        if(!td) return;
        td.classList.add('td-recopiable');
        const poignee = h('span',{className:'fill-handle',title:'Glisser vers le haut ou le bas pour recopier cette valeur'});
        poignee.addEventListener('mousedown', e=>demarrerRecopie(e, champ, row, rowIdx, rowsVisibles, tbody, COLS));
        poignee.addEventListener('click', e=>{ e.stopPropagation(); e.preventDefault(); });
        td.appendChild(poignee);
      });
    }
    tbody.appendChild(tr);
  });
 
  // ── Barre d'actions ──────────────────────────────────────────
  const selCount=S.selectedRows.size;
  const headerRight=h('div',{style:{display:'flex',gap:'8px',alignItems:'center',flexWrap:'wrap'}});

  // Pagination (offset/limit) : évite de scroller toute la page
  const total = Number(d.total||0);
  const off = Number(S.saisiesOffset||0);
  const lim = Number(S.saisiesLimit||200);
  const from = total ? Math.min(total, off+1) : 0;
  const to = total ? Math.min(total, off + (rows||[]).length) : 0;
  const pager = h('div',{style:{display:'inline-flex',alignItems:'center',gap:'6px'}},
    h('button',{className:'btn-ghost',title:'Page précédente',disabled:off<=0,onClick:async()=>{
      const n = Math.max(0, off - lim);
      await loadSaisies({offset:n,limit:lim});
      __skipScrollRestore = true;   // changement de page : on remonte en haut
      render();
    }},'‹'),
    h('span',{style:{fontSize:'11px',color:'var(--muted)',fontFamily:'monospace'}}, total?(`${from}-${to}/${total}`):'0'),
    h('button',{className:'btn-ghost',title:'Page suivante',disabled:(off+lim)>=total,onClick:async()=>{
      const n = Math.min(Math.max(0,total-lim), off + lim);
      await loadSaisies({offset:n,limit:lim});
      __skipScrollRestore = true;   // changement de page : on remonte en haut
      render();
    }},'›'),
  );
  basculesSaisies(false).forEach(b=>headerRight.appendChild(b));
  headerRight.appendChild(pager);
 
  if(readOnly){
    headerRight.appendChild(h('span',{className:'readonly-notice'},iconEl('eye',13),' Lecture seule'));
  }else{
    const btnUndo=h('button',{id:'btn-undo',className:'btn-ghost',title:'Annuler ('+undoStack.length+')',onClick:doUndo},iconEl('rotate-ccw',13),' Annuler ('+undoStack.length+')');
    if(undoStack.length===0) btnUndo.setAttribute('disabled','true');
    const btnRedo=h('button',{id:'btn-redo',className:'btn-ghost',title:'Rétablir ('+redoStack.length+')',onClick:doRedo},iconEl('rotate-cw',13),' Rétablir ('+redoStack.length+')');
    if(redoStack.length===0) btnRedo.setAttribute('disabled','true');
 
    headerRight.appendChild(btnUndo);
    headerRight.appendChild(btnRedo);
 
    if(selCount>0){
      headerRight.appendChild(h('button',{className:'btn-danger',onClick:bulkDelete},iconEl('trash',13),' Supprimer ('+selCount+')'));
    }
    headerRight.appendChild(h('button',{className:'btn-sm',onClick:()=>openAddModal(rows[rows.length-1]||null)},iconEl('plus',13),' Ajouter'));
    headerRight.appendChild(h('button',{className:'btn-fictif-sm',onClick:()=>openFictifReassignModal()},iconEl('file-text',13),' Dossier fictif'));
    headerRight.appendChild(boutonExportSaisies('btn-ghost'));
  }
 
  return h('div',null,
    h('div',{className:'card card-saisies'},
      h('div',{className:'card-header'},
        h('h3',null,'Saisies'),
        h('div',{style:{display:'flex',gap:'12px',alignItems:'center'}},
          headerRight
        )
      ),
      // Wrapper synchronisé : scrollbar miroir en haut ↔ bas
      (() => {
        const tableEl = h('table',null,
          h('thead',null,h('tr',null,...ths)),
          tbody
        );
        const bot = h('div',{className:'saisies-bot'},h('div',{style:{overflowX:'auto',paddingBottom:'4px'}},tableEl));
        const topInner = h('div',{style:{height:'1px',width:tableEl.scrollWidth+'px'}});
        const top = h('div',{style:{overflowX:'auto',height:'10px',marginBottom:'0'}},topInner);
        // Synchronisation scroll
        const botX = bot.firstChild;
        top.addEventListener('scroll',()=>{ botX.scrollLeft = top.scrollLeft; });
        botX.addEventListener('scroll',()=>{ top.scrollLeft = botX.scrollLeft; });
        // Mettre à jour la largeur fantôme après rendu
        requestAnimationFrame(()=>{
          topInner.style.width = tableEl.offsetWidth+'px';
        });
        activerGlisserSaisies();
        return h('div',{className:'saisies-table-wrap'},top,bot);
      })()
    )
  );
}

function renderSaisiesWithImport(){
  // Portrait telephone : l'import est un bouton de la barre d'outils du fil
  // de cartes (voir renderMpmSaisies). La carte de glisser-deposer, elle,
  // ne sert a rien au doigt et repoussait la liste d'un tiers d'ecran.
  const admin = isAdmin(S.user) && !_mpmPortrait();
  const parts = [];

  if(admin){
    const isOpen = !!S.importOpen;
    const header = h('div',{
      className:'card-header',
      style:{cursor:'pointer'},
      onClick:()=>{S.importOpen=!S.importOpen;render();}
    },
      h('h3',null,'⬆ Importer des saisies (CSV / Excel)'),
      h('span',{style:{fontSize:'12px',color:'var(--muted)'}},isOpen?'▲ Masquer':'▼ Afficher')
    );

    if(isOpen){
      const zone=h('div',{className:'drop-zone'},
        h('div',{className:'dz-icon'},iconEl('cloud-upload',36)),
        h('div',{className:'dz-title'},'Glisser un fichier ici'),
        h('div',{className:'dz-sub'},'CSV, Excel (.xlsx, .xls, .xlsm) — ou cliquer pour parcourir')
      );
      const inp=h('input',{type:'file',accept:'.csv,.xlsx,.xls,.xlsm',style:{display:'none'}});
      inp.addEventListener('change',e=>{if(e.target.files[0])upload(e.target.files[0]);});
      zone.addEventListener('click',()=>inp.click());
      zone.addEventListener('dragover',e=>{e.preventDefault();zone.classList.add('drag');});
      zone.addEventListener('dragleave',()=>zone.classList.remove('drag'));
      zone.addEventListener('drop',e=>{
        e.preventDefault();zone.classList.remove('drag');
        const f=e.dataTransfer.files[0];if(f)upload(f);
      });
      // Meme largeur que la card Saisies (card-saisies) : les deux blocs de
      // l'onglet restent alignes une fois le tableau elargi.
      parts.push(h('div',{className:'card card-saisies',style:{marginBottom:'16px'}},
        header,
        h('div',{style:{padding:'0 20px 20px'}}, zone, inp)
      ));
    } else {
      parts.push(h('div',{className:'card card-saisies',style:{marginBottom:'16px'}}, header));
    }
  }

  parts.push(renderSaisies());
  return h('div',null,...parts);
}

function renderImport(){
  const zone=h('div',{className:'drop-zone'},h('div',{className:'dz-icon'},iconEl('cloud-upload',36)),h('div',{className:'dz-title'},'Glisser un fichier ici'),h('div',{className:'dz-sub'},'CSV, Excel (.xlsx, .xls, .xlsm) — ou cliquer pour parcourir'));
  const inp=h('input',{type:'file',accept:'.csv,.xlsx,.xls,.xlsm',style:{display:'none'}});
  inp.addEventListener('change',e=>{if(e.target.files[0])upload(e.target.files[0]);});
  zone.addEventListener('click',()=>inp.click());zone.addEventListener('dragover',e=>{e.preventDefault();zone.classList.add('drag');});zone.addEventListener('dragleave',()=>zone.classList.remove('drag'));
  zone.addEventListener('drop',e=>{e.preventDefault();zone.classList.remove('drag');if(e.dataTransfer.files[0])upload(e.dataTransfer.files[0]);});
  zone.appendChild(inp);
  const list=h('div',{className:'card'},h('div',{className:'card-header'},h('h3',null,'Historique des imports ('+S.imports.length+')')),
    S.imports.length===0?h('div',{className:'card-empty'},'Aucun import encore'):
    h('div',null,...S.imports.map(i=>h('div',{className:'import-row'},
      h('div',{style:{flex:1}},h('div',{style:{fontSize:'14px',fontWeight:'500',color:'var(--text)'}},i.filename),h('div',{style:{fontSize:'11px',color:'var(--muted)',fontFamily:'monospace',marginTop:'2px'}},(i.imported_at||'').slice(0,16).replace('T',' ')+'  —  '+i.row_count+' lignes')),
      h('div',{style:{display:'flex',gap:'8px'}},h('button',{className:'btn-ghost',onClick:()=>exportBlob('/api/imports/'+i.id+'/export',i.filename.replace(/\.[^.]+$/,'')+'_export.xlsx')},iconEl('download',13),' Export'),h('button',{className:'btn-danger',onClick:()=>deleteImport(i.id,i.filename)},iconEl('trash',13),' Supprimer'))
    )))
  );
  return h('div',null,zone,list);
}

  // ────────────────────────────────────────────────────────────────────
  // ÉTAPE 2h — Filtres + Sanity + Statut machines (page Production complète)
  //
  // Code extrait littéralement de app/web/html.py :
  //   - applyF : lignes 7156-7166
  //   - makeDateSelect / makeDateInput : 7596-7660
  //   - renderFilters : 7662-7701
  //   - renderDossierFilterChipsRow : 7703-7713
  //   - makeMultiSelect : 7716-7804
  //   - syncDossierFilterSuggest : 7805-7840
  //   - pickDossierFilter / removeDossierFilter : 7842-7857
  //   - makeDossierFilterSearch : 7858-7932
  //   - renderSanity : 7933-7950
  //   - renderSanityEventsBlock : 7962-7985
  //   - renderMachineStatusCards : 8905-8986
  // ────────────────────────────────────────────────────────────────────

async function applyF(){
  const needSais=S.page==='saisies' || (S.page==='production' && (S.subPage||'kpis')==='saisies');
  // Quand on change les filtres, repartir en haut (offset 0)
  S.saisiesOffset = 0;
  const needRetour = S.page==='production' && (S.subPage||'kpis')==='retour';
  await Promise.all([
    loadHist(),
    loadProd(),
    needSais?loadSaisies({noRender:true}):Promise.resolve(),
    // L'onglet Retour de prod lit la periode et les machines dans S.fv :
    // changer les filtres doit le recharger comme les autres.
    needRetour?loadRetourProd({}):Promise.resolve()
  ]);
  render();
}

function makeDateSelect(value, onChange){
  const parts=(value||'').split('-');
  const yyyy=parts[0]||'', mm=parts[1]||'', dd=parts[2]||'';

  const jSel=h('select',{style:{background:'var(--bg)',border:'1px solid var(--border)',borderRadius:'6px',padding:'7px 6px',color:'var(--text)',fontSize:'12px',fontFamily:'inherit'}});
  const mSel=h('select',{style:{background:'var(--bg)',border:'1px solid var(--border)',borderRadius:'6px',padding:'7px 6px',color:'var(--text)',fontSize:'12px',fontFamily:'inherit'}});
  const aSel=h('select',{style:{background:'var(--bg)',border:'1px solid var(--border)',borderRadius:'6px',padding:'7px 6px',color:'var(--text)',fontSize:'12px',fontFamily:'inherit'}});

  jSel.appendChild(h('option',{value:''},'JJ'));
  for(let i=1;i<=31;i++){
    const v=String(i).padStart(2,'0');
    const opt=h('option',{value:v},v);
    if(v===dd)opt.selected=true;
    jSel.appendChild(opt);
  }

  const mois=['Jan','Fév','Mar','Avr','Mai','Jun','Jul','Aoû','Sep','Oct','Nov','Déc'];
  mSel.appendChild(h('option',{value:''},'MM'));
  mois.forEach((m,i)=>{
    const v=String(i+1).padStart(2,'0');
    const opt=h('option',{value:v},m);
    if(v===mm)opt.selected=true;
    mSel.appendChild(opt);
  });

  const y=new Date().getFullYear();
  aSel.appendChild(h('option',{value:''},'AAAA'));
  for(let i=y-1;i<=y+1;i++){
    const opt=h('option',{value:String(i)},String(i));
    if(String(i)===yyyy)opt.selected=true;
    aSel.appendChild(opt);
  }

  const update=()=>{
    const v=(aSel.value&&mSel.value&&jSel.value)
      ? aSel.value+'-'+mSel.value+'-'+jSel.value : '';
    onChange(v);
  };
  jSel.addEventListener('change',update);
  mSel.addEventListener('change',update);
  aSel.addEventListener('change',update);

  return h('div',{style:{display:'flex',gap:'4px',alignItems:'center'}},jSel,mSel,aSel);
}

function makeDateInput(value, onChange, ariaLabel){
  const inp = h('input',{
    type:'date',
    className:'filter-input',
    value: value || '',
    ...(ariaLabel ? {'aria-label': ariaLabel, title: ariaLabel} : {}),
  });
  inp.addEventListener('change',()=>onChange(inp.value||''));
  // Ouvrir le calendrier au clic (Chrome/Safari supportent showPicker).
  const openPicker = ()=>{
    try{
      if(typeof inp.showPicker === 'function') inp.showPicker();
      else inp.focus();
    }catch(e){ try{inp.focus();}catch(_){} }
  };
  inp.addEventListener('click',openPicker);
  // Sur certains navigateurs, click ouvre déjà; mousedown améliore la réactivité.
  inp.addEventListener('mousedown',()=>{ /* user gesture */ });
  return inp;
}

function _datePresets(){
  const now = new Date();
  const fmt = (d) => {
    const y = d.getFullYear();
    const m = String(d.getMonth()+1).padStart(2,'0');
    const dd = String(d.getDate()).padStart(2,'0');
    return y + '-' + m + '-' + dd;
  };
  const today = new Date(now);
  const yesterday = new Date(now); yesterday.setDate(now.getDate()-1);
  // « Hier » ne veut rien dire dans un atelier qui ne tourne pas sept jours sur
  // sept : un lundi matin, il designe un dimanche vide. Le raccourci pointe la
  // derniere journee REELLEMENT travaillee, resolue par le serveur (le
  // navigateur sait quel jour on est, pas ou se trouve la derniere saisie).
  const veille = fmt(yesterday);
  const dernierJour = S.dernierJourSaisi || veille;
  const last7Start = new Date(now); last7Start.setDate(now.getDate()-6);
  const last30Start = new Date(now); last30Start.setDate(now.getDate()-29);
  const monthStart = new Date(now.getFullYear(), now.getMonth(), 1);
  const prevMonthEnd = new Date(now.getFullYear(), now.getMonth(), 0);
  const prevMonthStart = new Date(now.getFullYear(), now.getMonth()-1, 1);
  return [
    {key:'today',     label:"Aujourd'hui",       from:fmt(today),         to:fmt(today)},
    {key:'yesterday',
     label: dernierJour === veille ? 'Hier' : 'Dernier jour',
     from: dernierJour, to: dernierJour},
    {key:'deux_jours',
     label: dernierJour === veille ? "Hier et aujourd'hui" : "Dernier jour et aujourd'hui",
     from: dernierJour, to: fmt(today)},
    {key:'last7',     label:'7 derniers jours',  from:fmt(last7Start),    to:fmt(today)},
    {key:'last30',    label:'30 derniers jours', from:fmt(last30Start),   to:fmt(today)},
    {key:'thisMonth', label:'Mois en cours',     from:fmt(monthStart),    to:fmt(today)},
    {key:'prevMonth', label:'Mois dernier',      from:fmt(prevMonthStart),to:fmt(prevMonthEnd)},
  ];
}


// Période par défaut selon l'écran : la vue d'ensemble regarde la semaine,
// la liste des saisies la veille travaillée et le jour même (ce qu'un
// opérateur vient relire), le reste la dernière journée travaillée.
function _periodeDefaut(){
  const sous = S.page==='production' ? (S.subPage||'kpis') : null;
  if(sous==='kpis') return 'last7';
  if(S.page==='saisies' || sous==='saisies') return 'deux_jours';
  return 'yesterday';
}
function _periodeCourante(){
  const p = _datePresets().filter(x => x.from === S.fv.date_from && x.to === S.fv.date_to)[0];
  return p ? p.key : null;
}
function _appliquerPeriodeDefaut(){
  const p = _datePresets().filter(x => x.key === _periodeDefaut())[0];
  if(p){ S.fv.date_from = p.from; S.fv.date_to = p.to; }
}

// Widget d'accueil (mysifa_blocs.js) : la période et les machines filtrées ne
// sont pas dans l'URL. On les déclare à la capture, sous forme de raccourci
// (« 7 derniers jours ») pour que le widget reste glissant ; des dates
// choisies à la main restent fixes. Relu par static/mysifa_blocs_sources.js.
window.mysifaBlocsContexte = function(){
  const ctx = {bloc_machine: (S.fv.machines||[]).slice()};
  const p = _datePresets().filter(x => x.from === S.fv.date_from && x.to === S.fv.date_to)[0];
  if(p){ ctx.bloc_periode = p.key; }
  else { ctx.bloc_periode = 'dates'; ctx.bloc_du = S.fv.date_from; ctx.bloc_au = S.fv.date_to; }
  return ctx;
};

// Ouverture depuis un indicateur d'accueil : on remet la période et les
// machines capturées (paramètres posés par mysifaBlocsContexte ci-dessus).
// « Hier » posé sur la veille calendaire : chargerDernierJourSaisi le
// remplace par la dernière journée travaillée.
(function(){
  try{
    const sp = new URLSearchParams(location.search || '');
    if(!sp.has('bloc_periode') && !sp.has('bloc_machine')) return;
    const ms = sp.getAll('bloc_machine').filter(Boolean);
    if(ms.length) S.fv.machines = ms;
    const k = sp.get('bloc_periode');
    if(k === 'dates' && sp.get('bloc_du')){
      S.fv.date_from = sp.get('bloc_du');
      S.fv.date_to = sp.get('bloc_au') || sp.get('bloc_du');
    } else if(k){
      const p = _datePresets().filter(x => x.key === k)[0];
      if(p){ S.fv.date_from = p.from; S.fv.date_to = p.to; }
    }
    window.__mysifaFiltresLus = true;
  if (window.MySifaBlocs && window.MySifaBlocs.retirerFiltres && !window.MySifaBlocs.embarque) window.MySifaBlocs.retirerFiltres();
  }catch(e){}
})();

// Derniere journee travaillee : resolue une fois, puis gardee en etat. Sans
// elle, le raccourci « Hier » retombe sur la veille calendaire.
async function chargerDernierJourSaisi(){
  if(S._dernierJourEnCours) return;
  S._dernierJourEnCours = true;
  // La veille est calculee ICI et envoyee au serveur. Ne pas la laisser au
  // serveur : il tourne en UTC, le poste est a Paris, et un lundi matin les
  // deux ne designent pas le meme jour — la comparaison ne tombait jamais
  // juste, et le filtre restait sur son dimanche vide.
  const veille = getYesterday();
  try{
    const d = await api('/api/production/dernier-jour-saisi?avant='
                        + encodeURIComponent(veille));
    if(!d || !d.jour) return;
    S.dernierJourSaisi = d.jour;
    // L'etat initial pose la veille en dur. Tant que l'utilisateur n'y a pas
    // touche, on la remplace par la derniere journee travaillee : ouvrir la
    // page un lundi sur un dimanche vide n'apprend rien. Un filtre deja
    // modifie n'est jamais ecrase.
    if(S.fv.date_from === veille && S.fv.date_to === _datePresets().filter(x => x.key === 'deux_jours')[0].to && d.jour !== veille){
      S.fv.date_from = d.jour;
      await applyF();
      return;
    }
    if(S.fv.date_from === veille && S.fv.date_to === veille && d.jour !== veille){
      S.fv.date_from = d.jour;
      S.fv.date_to = d.jour;
      await applyF();
      return;
    }
    render();
  }catch(e){ /* on reste sur la veille calendaire, c'est un repli acceptable */ }
}

function renderDatePresets(){
  if(S.dernierJourSaisi === undefined) chargerDernierJourSaisi();
  const presets = _datePresets();
  const curFrom = S.fv.date_from || '';
  const curTo = S.fv.date_to || '';
  const presetChip = (p) => {
    const isActive = curFrom === p.from && curTo === p.to;
    return h('button',{
      type:'button',
      title:'Du '+p.from+' au '+p.to,
      style:{
        padding:'4px 10px',
        fontSize:'11px',
        fontWeight: isActive ? '700' : '600',
        borderRadius:'14px',
        border:'1px solid '+(isActive ? 'var(--accent)' : 'var(--border)'),
        background: isActive ? 'var(--accent-bg)' : 'transparent',
        color: isActive ? 'var(--accent)' : 'var(--text2)',
        cursor:'pointer',
        fontFamily:'inherit',
        whiteSpace:'nowrap',
        transition:'all 120ms',
      },
      onClick:()=>{
        S.fv.date_from = p.from;
        S.fv.date_to = p.to;
        applyF();
      },
    }, p.label);
  };
  return h('div',{
    className:'filters-date-presets',
    style:{display:'flex',gap:'6px',flexWrap:'wrap',alignItems:'center',padding:'8px 20px 4px',borderTop:'1px dashed var(--border)',marginTop:'4px'},
  },
    h('span',{style:{color:'var(--muted)',fontSize:'10px',textTransform:'uppercase',letterSpacing:'.6px',fontWeight:'700',marginRight:'4px'}},'Période :'),
    ...presets.map(presetChip),
  );
}

function renderFilters(){
  const viewAll=canViewAllProd(S.user);
  const ops=S.filters.operators||[];
  const dos=S.filters.dossiers||[];
  const MACHINE_FILTER_ORDER=['Cohésio 1','Cohésio 2','DSI','Repiquage'];
  const machList=(S.filters.machines&&S.filters.machines.length)?S.filters.machines:MACHINE_FILTER_ORDER;
  const machs=machList.map(m=>({value:m,label:m}));
  const parts=[];
 
  if(viewAll){
    // ── Multi-select opérateurs ──────────────────────────────────
    parts.push(makeMultiSelect(
      'Opérateurs',
      ops.map(o=>({value:o,label:opName(o)})),
      ()=>S.fv.operateurs,
      (sel)=>{ S.fv.operateurs=sel; }
    ));

    parts.push(makeDossierFilterSearch(dos));
  }

  if(machs.length){
    parts.push(makeMultiSelect(
      'Machines',
      machs,
      ()=>S.fv.machines,
      (sel)=>{ S.fv.machines=sel; }
    ));
  }
 
  const df=makeDateInput(S.fv.date_from, v=>{S.fv.date_from=v;}, 'Du');
  const dt=makeDateInput(S.fv.date_to,   v=>{S.fv.date_to=v;}, 'Au');
  parts.push(h('div',{className:'filter-group'},h('label',null,'Du'),df));
  parts.push(h('div',{className:'filter-group'},h('label',null,'Au'),dt));
  parts.push(h('button',{className:'filters-apply-btn',onClick:applyF},'Filtrer'));

  const row = h('div',{className:'filters'},...parts);
  const presetsRow = renderDatePresets();
  const chipsRow = viewAll ? renderDossierFilterChipsRow() : null;
  return h('div',{className:'filters-panel'},row,presetsRow,chipsRow||null);
}

function renderDossierFilterChipsRow(){
  const sel = S.fv.dossiers || [];
  if(!sel.length) return null;
  const chips = h('div',{className:'prod-dossier-chips',id:'prod-filter-dossier-chips'});
  sel.forEach(ref=>{
    const rm = h('button',{type:'button',className:'prod-dossier-chip-remove',title:'Retirer','aria-label':'Retirer '+ref,
      onClick:()=>removeDossierFilter(ref)},'×');
    chips.appendChild(h('span',{className:'prod-dossier-chip'},ref,rm));
  });
  return h('div',{className:'filters-chips-row',id:'prod-filter-dossier-chips-row'},chips);
}

function makeMultiSelect(label, options, selected, onChange){
  // NOTE: `selected` peut être un getter () => array ou un array direct.
  // On utilise toujours le getter pour lire la valeur courante après chaque onChange,
  // sinon la closure capturait l'ancienne référence de tableau.
  const getSelected = typeof selected === 'function'
    ? ()=>{ const v=selected(); return Array.isArray(v)?v:[]; }
    : ()=> Array.isArray(selected) ? selected : [];
  const isSelected = v => getSelected().includes(v);
  const count = getSelected().length;
 
  const triggerLabel = h('span',null, count>0 ? label+' ('+count+')' : label);
  const trigger = h('button',{
    type:'button',
    className:'filter-input multisel-trigger',
  },
    triggerLabel,
    h('span',{className:'multisel-trigger-caret'},'▾')
  );
 
  // Dropdown
  const dropdown = h('div',{
    className:'multisel-dropdown',
    style:{
      position:'absolute',top:'100%',left:'0',zIndex:'50',
      background:'var(--card)',border:'1px solid var(--border)',borderRadius:'10px',
      padding:'8px 0',minWidth:'200px',maxHeight:'220px',overflowY:'auto',
      boxShadow:'0 8px 24px rgba(0,0,0,.3)',display:'none'
    }
  });
 
  // Option "Tout sélectionner / Désélectionner"
  const allChk = h('label',{style:{display:'flex',alignItems:'center',gap:'8px',padding:'6px 14px',cursor:'pointer',fontSize:'12px',color:'var(--muted)',fontWeight:'600'}},
    h('input',{type:'checkbox'}),
    'Tout sélectionner'
  );
  allChk.querySelector('input').checked = count === options.length;
  allChk.querySelector('input').addEventListener('change',e=>{
    const newSel = e.target.checked ? options.map(o=>o.value) : [];
    onChange(newSel);
    // Mettre à jour les checkboxes enfants
    dropdown.querySelectorAll('input[type=checkbox]').forEach((cb,i)=>{if(i>0)cb.checked=e.target.checked;});
    triggerLabel.textContent = newSel.length>0?label+' ('+newSel.length+')':label;
  });
  dropdown.appendChild(allChk);
 
  options.forEach(opt=>{
    const lbl = h('label',{style:{display:'flex',alignItems:'center',gap:'8px',padding:'6px 14px',cursor:'pointer',fontSize:'12px',color:'var(--text2)'}},
      h('input',{type:'checkbox'}),
      h('span',null,opt.label)
    );
    const chk = lbl.querySelector('input');
    chk.checked = isSelected(opt.value);
    chk.addEventListener('change',()=>{
      const curSel = getSelected();
      let newSel = curSel.filter(v=>v!==opt.value);
      if(chk.checked) newSel.push(opt.value);
      onChange(newSel);
      triggerLabel.textContent = newSel.length>0?label+' ('+newSel.length+')':label;
      allChk.querySelector('input').checked = newSel.length===options.length;
    });
    dropdown.appendChild(lbl);
  });
 
  // Toggle dropdown au clic
  let open=false;
  trigger.addEventListener('click',e=>{
    e.stopPropagation();
    open=!open;
    dropdown.style.display=open?'block':'none';
  });
  // Fermer uniquement si le clic est en dehors du composant (trigger + dropdown).
  // Important: on garde `capture:true` car l'app a d'autres listeners globaux,
  // donc on doit filtrer correctement plutôt que compter sur stopPropagation().
  const onDocClick = (e)=>{
    try{
      if(!open) return;
      if(rel && rel.contains && rel.contains(e.target)) return;
      open=false;
      dropdown.style.display='none';
    }catch(_){}
  };
  document.addEventListener('click', onDocClick, {once:false,capture:true,passive:true});
 
  const wrapper=h('div',{className:'filter-group'},h('label',null,label));
  const rel=h('div',{style:{position:'relative'}},trigger,dropdown);
  wrapper.appendChild(rel);
  return wrapper;
}


function syncDossierFilterSuggest(){
  const dd = document.getElementById('prod-filter-dossier-suggest');
  const inp = document.getElementById('prod-filter-dossier-search');
  if(!dd || !inp) return;
  const all = (S.filters && S.filters.dossiers) ? S.filters.dossiers : [];
  // Référence produit du dossier (planning) : cherchée comme le numéro.
  const refsProduit = (S.filters && S.filters.dossiers_ref_produit) || {};
  const q = (inp.value || '').trim().toLowerCase();
  const selected = new Set((S.fv.dossiers || []).map(d=>String(d)));
  let matches = all;
  if(q) matches = all.filter(d=>String(d).toLowerCase().includes(q)
    || String(refsProduit[d] || '').toLowerCase().includes(q));
  matches = matches.filter(d=>!selected.has(String(d))).slice(0, 24);
  dd.innerHTML = '';
  if(!q){
    dd.classList.remove('open');
    return;
  }
  if(!matches.length){
    const empty = document.createElement('div');
    empty.className = 'prod-dossier-suggest-empty';
    empty.textContent = 'Aucun résultat pour « ' + (inp.value || '').trim() + ' »';
    dd.appendChild(empty);
    dd.classList.add('open');
    return;
  }
  const hi = Number(S.dossierFilterHi);
  matches.forEach((ref, i)=>{
    const row = document.createElement('div');
    row.className = 'prod-dossier-suggest-item' + (i === hi ? ' prod-dossier-suggest-item--hi' : '');
    row.textContent = ref;
    if(refsProduit[ref]){
      const rp = document.createElement('span');
      rp.style.cssText = 'margin-left:8px;color:var(--muted);font-size:12px';
      rp.textContent = refsProduit[ref];
      row.appendChild(rp);
    }
    row.addEventListener('mousedown', e=>{
      e.preventDefault();
      pickDossierFilter(ref);
    });
    dd.appendChild(row);
  });
  dd.classList.add('open');
}

function pickDossierFilter(ref){
  const v = String(ref || '').trim();
  if(!v) return;
  const cur = (S.fv.dossiers || []).slice();
  if(!cur.includes(v)) cur.push(v);
  S.fv.dossiers = cur;
  S.fv.dossierSearchQ = '';
  S.dossierFilterHi = -1;
  applyF();
}


function removeDossierFilter(ref){
  S.fv.dossiers = (S.fv.dossiers || []).filter(d=>d !== ref);
  applyF();
}


function makeDossierFilterSearch(allDossiers){
  const wrap = h('div', { className: 'filter-group filter-group--dossier', id: 'prod-filter-dossier-wrap' });
  wrap.appendChild(h('label', null, 'Dossier'));

  const rel = h('div', { className: 'prod-dossier-filter' });

  const inp = h('input', {
    type: 'text',
    id: 'prod-filter-dossier-search',
    className: 'search-bar',
    placeholder: 'Rechercher (n° dossier, réf. produit…)',
    autocomplete: 'off',
    value: S.fv.dossierSearchQ || '',
  });
  const dd = h('div', { id: 'prod-filter-dossier-suggest', className: 'prod-dossier-suggest' });

  inp.addEventListener('input', ()=>{
    S.fv.dossierSearchQ = inp.value;
    S.dossierFilterHi = -1;
    syncDossierFilterSuggest();
  });
  inp.addEventListener('focus', ()=>{
    if((inp.value || '').trim()) syncDossierFilterSuggest();
  });
  inp.addEventListener('keydown', e=>{
    const ddEl = document.getElementById('prod-filter-dossier-suggest');
    const items = ddEl ? [...ddEl.querySelectorAll('.prod-dossier-suggest-item')] : [];
    if(e.key === 'Escape'){
      e.preventDefault();
      inp.value = '';
      S.fv.dossierSearchQ = '';
      S.dossierFilterHi = -1;
      if(ddEl){ ddEl.classList.remove('open'); ddEl.innerHTML = ''; }
      return;
    }
    if(!items.length) return;
    if(e.key === 'ArrowDown'){
      e.preventDefault();
      S.dossierFilterHi = Math.min(items.length - 1, (S.dossierFilterHi < 0 ? 0 : S.dossierFilterHi + 1));
      syncDossierFilterSuggest();
    } else if(e.key === 'ArrowUp'){
      e.preventDefault();
      S.dossierFilterHi = Math.max(0, (S.dossierFilterHi < 0 ? 0 : S.dossierFilterHi - 1));
      syncDossierFilterSuggest();
    } else if(e.key === 'Enter'){
      e.preventDefault();
      const i = S.dossierFilterHi >= 0 ? S.dossierFilterHi : 0;
      const ref = items[i] ? items[i].textContent : '';
      if(ref) pickDossierFilter(ref);
    }
  });

  rel.appendChild(inp);
  rel.appendChild(dd);
  wrap.appendChild(rel);

  if(!window._mysifaDossierFilterDocClick){
    window._mysifaDossierFilterDocClick = true;
    document.addEventListener('click', e=>{
      const w = document.getElementById('prod-filter-dossier-wrap');
      if(w && !w.contains(e.target)){
        const dds = document.getElementById('prod-filter-dossier-suggest');
        if(dds) dds.classList.remove('open');
      }
    }, { capture: true, passive: true });
  }

  requestAnimationFrame(()=>{
    if((S.fv.dossierSearchQ || '').trim()) syncDossierFilterSuggest();
  });

  return wrap;
}

// ── Sanity ──────────────────────────────────────────────────────

function renderSanity(sanity, title){
  if(!sanity)return null;
  const score=sanity.score||0;
  const colorMap={success:'var(--success)',warn:'var(--warn)',danger:'var(--danger)'};
  const col=colorMap[sanity.color]||'var(--muted)';
  const r=34,circ=2*Math.PI*r,offset=circ-(score/100)*circ;
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('width','80');svg.setAttribute('height','80');svg.setAttribute('viewBox','0 0 80 80');svg.style.transform='rotate(-90deg)';
  const bg=document.createElementNS('http://www.w3.org/2000/svg','circle');bg.setAttribute('cx','40');bg.setAttribute('cy','40');bg.setAttribute('r',String(r));bg.setAttribute('fill','none');bg.setAttribute('stroke','var(--border)');bg.setAttribute('stroke-width','8');svg.appendChild(bg);
  const fill=document.createElementNS('http://www.w3.org/2000/svg','circle');fill.setAttribute('cx','40');fill.setAttribute('cy','40');fill.setAttribute('r',String(r));fill.setAttribute('fill','none');fill.setAttribute('stroke',col);fill.setAttribute('stroke-width','8');fill.setAttribute('stroke-linecap','round');fill.setAttribute('stroke-dasharray',String(circ));fill.setAttribute('stroke-dashoffset',String(offset));svg.appendChild(fill);
  return h('div',{className:'sanity-banner'},
    h('div',{className:'sanity-circle'},svg,h('div',{className:'sanity-num',style:{color:col}},String(score))),
    h('div',null,
      h('div',{className:'si-mention',style:{color:col}},(title?title+' — ':'')+(sanity.mention||'')),
      h('div',{className:'si-label'},'Qualité de saisie — Sanity Score'
        +(sanity.journees?(' · '+sanity.journees+' journée'+(sanity.journees>1?'s':'')):'')),
      h('a',{href:'#',className:'sanity-howto',onClick:e=>{
        e.preventDefault(); e.stopPropagation();
        openSanityExplication(sanity, title);
      }},'Comment c\'est calculé ?')
    )
  );
}

// Version compacte pour le bandeau de la vue d'ensemble : anneau de 44 px,
// score, mention. Clic → Erreurs & qualité.
function renderSanityCompact(sanity){
  const score=sanity.score||0;
  const colorMap={success:'var(--success)',warn:'var(--warn)',danger:'var(--danger)'};
  const col=colorMap[sanity.color]||'var(--muted)';
  const r=18,circ=2*Math.PI*r,offset=circ-(score/100)*circ;
  const NS='http://www.w3.org/2000/svg';
  const svg=document.createElementNS(NS,'svg');
  svg.setAttribute('width','44');svg.setAttribute('height','44');svg.setAttribute('viewBox','0 0 44 44');svg.style.transform='rotate(-90deg)';
  [['var(--border)',0],[col,offset]].forEach(([stroke,off],i)=>{
    const c=document.createElementNS(NS,'circle');
    c.setAttribute('cx','22');c.setAttribute('cy','22');c.setAttribute('r',String(r));
    c.setAttribute('fill','none');c.setAttribute('stroke',stroke);c.setAttribute('stroke-width','5');
    if(i){c.setAttribute('stroke-linecap','round');c.setAttribute('stroke-dasharray',String(circ));c.setAttribute('stroke-dashoffset',String(off));}
    svg.appendChild(c);
  });
  return h('div',{className:'pv-groupe pv-sanity',
      'data-bloc':'prod.ensemble.sanity','data-bloc-valeur-score':String(score),
      title:'Voir le détail des erreurs → Historique & Erreurs',
      onClick:async()=>{ S.subPage='erreurs'; if(!S.historique) await loadHist(); render(); }},
    h('div',{className:'pv-anneau'},svg,h('span',{style:{color:col}},String(score))),
    h('div',null,
      h('div',{className:'pv-mention',style:{color:col}},sanity.mention||''),
      h('div',{className:'pv-lib'},'Qualité de saisie'
        +(sanity.journees?(' · '+sanity.journees+' j.'):'')),
      h('a',{href:'#',className:'pv-lien',onClick:e=>{
        e.preventDefault(); e.stopPropagation(); openSanityExplication(sanity);
      }},'Comment c\'est calculé ?'))
  );
}

// Styles de la vue d'ensemble, injectes une fois : le CSS de MyProd ne se
// rafraichit qu'au changement de version, ces regles suivent le JS.
function _prodVueCss(){
  if(document.getElementById('prod-vue-css')) return;
  const st=document.createElement('style'); st.id='prod-vue-css';
  st.textContent=''
    +'.mst-choix{display:inline-flex;gap:4px;flex-wrap:wrap}'
    +'.mst-chip{font:inherit;font-size:10px;font-weight:600;padding:2px 8px;border-radius:999px;cursor:pointer;'
    +'background:var(--card);border:1px solid var(--border);color:var(--muted);text-transform:none;letter-spacing:0}'
    +'.mst-chip:hover{background:var(--bg)}'
    +'.mst-chip.on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}'
    +'.pv-bandeau{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:18px}'
    +'.pv-groupe{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:8px 12px;flex:1 1 300px;min-width:0}'
    +'.pv-sanity{flex:0 1 250px;display:flex;align-items:center;gap:10px;cursor:pointer}'
    +'.pv-sanity:hover{border-color:var(--accent)}'
    +'.pv-anneau{position:relative;width:44px;height:44px;flex-shrink:0}'
    +'.pv-anneau span{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:13px;font-weight:800}'
    +'.pv-mention{font-size:13px;font-weight:700}'
    +'.pv-lien{font-size:10px;color:var(--accent)}'
    +'.pv-titre{display:flex;align-items:center;gap:4px;font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);margin-bottom:4px}'
    +'.pv-hors{margin-left:6px;font-style:italic;font-weight:400;text-transform:none;letter-spacing:0}'
    +'.pv-tuiles{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}'
    +'.pv-tuile{padding:4px 8px;border-left:3px solid var(--c,var(--border));border-radius:4px;'
    +'background:color-mix(in srgb,var(--c,var(--bg)) 7%,transparent)}'
    +'.pv-lib{display:flex;align-items:center;gap:5px;font-size:10px;color:var(--muted);font-weight:600}'
    +'.pv-pt{width:6px;height:6px;border-radius:50%;background:var(--c);display:inline-block}'
    +'.pv-val{font-size:16px;font-weight:800;color:var(--text);font-variant-numeric:tabular-nums;white-space:nowrap}'
    +'.ps-c-cal{color:var(--c4)}.ps-c-prod{color:var(--success)}.ps-c-arr{color:var(--danger)}.ps-c-nul{color:var(--muted)}'
    +'.ps-met{position:relative;min-width:110px}'
    +'.ps-met-barre{position:absolute;left:8px;right:8px;bottom:5px;height:3px;border-radius:2px;background:var(--border)}'
    +'.ps-met-barre i{display:block;height:100%;border-radius:2px;background:var(--accent)}'
    // Vue d'ensemble : synthèses en colonne, fiche du dossier choisi à côté.
    // Écran étroit : la fiche passe sous la colonne (flex-wrap).
    +'.prod-section-wrap.ferme .section-outils{display:none!important}'
    +'.ps-vue{display:flex;flex-wrap:wrap;gap:14px;align-items:flex-start}'
    +'.ps-col{flex:1 1 360px;max-width:480px;min-width:0;display:flex;flex-direction:column;gap:12px}'
    +'.ps-col>.card{margin:0}'
    +'.ps-l{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr) max-content;gap:12px;align-items:center;'
    +'width:100%;box-sizing:border-box;padding:9px 14px;border:0;border-top:1px solid var(--border);background:var(--card);'
    +'color:var(--text);text-align:left;font:inherit;cursor:pointer}'
    +'.ps-l:hover{background:var(--bg)}'
    +'.ps-l.actif{background:var(--accent-bg);box-shadow:inset 3px 0 0 var(--accent)}'
    +'.ps-l-nom{display:block;font-size:13px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}'
    // Dossier en cours sur une machine : puce verte qui clignote.
    +'.ps-l-live{display:none;width:8px;height:8px;border-radius:50%;background:var(--success);margin-right:6px;vertical-align:1px;'
    +'animation:ps-clignote 1.4s ease-in-out infinite}'
    +'.ps-l.en-cours .ps-l-live{display:inline-block}'
    +'@keyframes ps-clignote{0%,100%{opacity:1}50%{opacity:.25}}'
    +'@media (prefers-reduced-motion:reduce){.ps-l-live{animation:none}}'
    +'.perf-eco .ps-l-live,.reduce-anim .ps-l-live{animation:none}'
    +'.ps-l.actif .ps-l-nom{color:var(--accent)}'
    +'.ps-l-sous{display:block;font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:1px}'
    +'.ps-barre{display:flex;height:7px;border-radius:4px;overflow:hidden;background:var(--bg)}'
    +'.ps-barre i{display:block;height:100%;background:var(--c)}'
    +'.ps-l-tps{display:block;font-size:11px;color:var(--muted);margin-top:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}'
    +'.ps-l-chif{text-align:right;white-space:nowrap}'
    +'.ps-l-vit{display:block;font-size:13px;font-weight:700;color:var(--warn);font-variant-numeric:tabular-nums}'
    +'.ps-l-met{display:block;font-size:11px;color:var(--muted);margin-top:1px;font-variant-numeric:tabular-nums}'
    +'.ps-legende{display:flex;flex-wrap:wrap;gap:12px;padding:0 4px;font-size:11px;color:var(--muted)}'
    +'.ps-fiche{flex:999 1 560px;min-width:0;margin:0!important;padding:16px 18px}'
    +'.ps-fiche-tete{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-start;gap:10px;'
    +'padding-bottom:12px;margin-bottom:12px;border-bottom:1px solid var(--border)}'
    +'.ps-fiche-no{font-size:20px;font-weight:800;color:var(--text);font-variant-numeric:tabular-nums}'
    +'.ps-fiche-client{font-size:14px;font-weight:600;color:var(--text);margin-top:2px}'
    +'.ps-fiche-meta{font-size:12px;color:var(--muted);margin-top:2px}'
    +'.ps-fiche-meta-ident{display:flex;align-items:center;flex-wrap:wrap;gap:6px 10px;margin-top:4px}'
    +'.ps-fiche-defaut{display:inline-block;margin-left:8px;padding:2px 9px;border-radius:999px;font-size:11px;font-weight:700;'
    +'vertical-align:3px;color:var(--accent);background:var(--accent-bg)}'
    +'.ps-fiche-actions{display:flex;flex-wrap:wrap;gap:6px;align-items:center}'
    +'.ps-fiche .dp{border:none;padding:0;background:transparent}'
    +'.ps-fiche tr.ps-sess{cursor:pointer}'
    +'.ps-fiche-lien{display:inline-flex;align-items:center;gap:6px;padding:5px 10px;border-radius:8px;font-size:12px;font-weight:600;'
    +'text-decoration:none;background:var(--bg);border:1px solid var(--border);color:var(--accent)}'
    +'.ps-fiche-lien:hover{border-color:var(--accent)}'
    +'.ps-dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--c);margin-right:5px;vertical-align:1px}'
    // Bulle des boutons d'outils du détail : immédiate au survol comme au
    // focus clavier (le title natif met une seconde à venir, et pas toujours).
    // Ancrée à droite : les boutons sont collés au bord droit du panneau.
    +'.ps-bulle{position:relative}'
    +'.ps-bulle::after{content:attr(data-bulle);position:absolute;top:calc(100% + 6px);right:0;z-index:5;'
    +'width:max-content;max-width:240px;padding:6px 9px;border-radius:7px;background:var(--text);color:var(--card);'
    +'font-size:11px;font-weight:500;line-height:1.4;text-align:left;white-space:normal;'
    +'box-shadow:0 4px 14px rgba(0,0,0,.18);opacity:0;pointer-events:none;transition:opacity .12s}'
    +'.ps-bulle:hover::after,.ps-bulle:focus-visible::after{opacity:1}';
  document.head.appendChild(st);
}

// Detail d'un dossier sous sa ligne : le panneau « Donnees de prod » du
// destockage (static/mysifa_donnees_prod.js), charge au premier depliage.
function _psDetailCharger(no, cible, hote){
  S.psDetailCache = S.psDetailCache || {};
  const cache = S.psDetailCache[no];
  if(cache && cache.html){ cible.innerHTML = cache.html; _psBoutonSignaler(no, cible, hote); return; }
  cible.innerHTML = '<div style="padding:8px;color:var(--muted);font-size:12px">Chargement des saisies…</div>';
  api('/api/production/dossier-detail?no_dossier='+encodeURIComponent(no)).then(d=>{
    const html = (window.MySifaDonneesProd && d) ? window.MySifaDonneesProd.html(d, {fiche:true, no})
      : '<div style="color:var(--danger)">Affichage indisponible — rechargez la page.</div>';
    S.psDetailCache[no] = {html};
    if(cible.isConnected){ cible.innerHTML = html; _psBoutonSignaler(no, cible, hote); }
  }).catch(e=>{
    cible.textContent = (e && e.message) || 'Saisies indisponibles.';
    cible.style.color = 'var(--danger)';
  });
}
// Outils du détail d'un dossier, dans `hote` (en-tête de la fiche) :
// - alertes validées (courbes des valeurs relevées), dans une fenêtre ;
// - signaler une incohérence : l'écart rejoint « À traiter » (Erreurs & Qualité).
function _psBoutonSignaler(no, cible, hote){
  const panneau = cible.querySelector('.dp');
  if(!panneau || !hote) return;
  // Mesures des contrôles (pesée par front, grammage…) : la vue des pesées du
  // dossier, boutons de champs et courbe (static/mysifa_pesees.js).
  const pesees = panneau.querySelector('.dp-q-pesees');
  if(pesees && window.MySifaPesees && MySifaPesees.dossier) MySifaPesees.dossier(pesees, no);
  // Format et laize à côté de la machine : une ligne de moins dans la fiche.
  const ident = panneau.querySelector('.dp-ident-tete');
  const tete = hote.closest('.ps-fiche-tete');
  if(ident && tete){
    const bloc = tete.firstElementChild;
    let meta = bloc && bloc.querySelector('.ps-fiche-meta');
    if(!meta && bloc){ meta = h('div',{className:'ps-fiche-meta'}); bloc.appendChild(meta); }
    if(meta){
      const ancienne = meta.querySelector('.dp-ident-tete'); if(ancienne) ancienne.remove();
      meta.classList.add('ps-fiche-meta-ident');
      meta.appendChild(ident);
    }
  }
  const ancien = hote.querySelector('.ps-outils'); if(ancien) ancien.remove();
  const styleBtn = {display:'inline-flex',alignItems:'center',gap:'6px',background:'var(--bg)',
    border:'1px solid var(--border)',padding:'5px 9px',borderRadius:'8px',fontSize:'12px',fontWeight:'600',color:'var(--text2)'};
  const outils = h('div',{className:'ps-outils',style:{display:'flex',gap:'6px'}});
  const zone = panneau.querySelector('.dp-alertes');
  if(zone){
    const n = zone.querySelector('.dp-n') ? zone.querySelector('.dp-n').textContent : '';
    outils.appendChild(h('button',{type:'button',className:'btn-ghost ps-bulle',
        'data-bulle':'Alertes validées sur ce dossier : '+n+' validation'+(Number(n)>1?'s':'')
          +'. Ouvre les valeurs relevées en courbes et les réponses aux contrôles.',
        'aria-label':'Alertes validées sur ce dossier',
        style:Object.assign({}, styleBtn, Number(n)>0 ? {color:'var(--accent)',borderColor:'var(--accent)'} : {}),
        onClick:e=>{ e.stopPropagation(); openAlertesDossier(no); }},
      iconEl('activity',14), n));
  }
  outils.appendChild(h('button',{type:'button',className:'btn-ghost ps-bulle',
      'data-bulle':'Signaler une incohérence : un chiffre ou une saisie qui ne colle pas. '
        +'Le signalement part dans Erreurs & Qualité › À traiter.',
      'aria-label':'Signaler une incohérence',
      style:styleBtn,
      onClick:e=>{ e.stopPropagation(); openSignalerIncoherence(no); }},
    iconEl('flag',14)));
  hote.prepend(outils);
}
// Alertes validées d'un dossier, en fenêtre. Le contenu est celui que le
// panneau du dossier a déjà rendu (même chargement, même cache) ; arrivée par
// l'adresse (?alertes=) : chargé ici.
function fermerAlertesDossier(sansAdresse){
  const m = document.querySelector('.ps-alertes-modal');
  if(!m) return;
  if(m._clavier) document.removeEventListener('keydown', m._clavier, true);
  m.remove();
  if(!sansAdresse && S.urlModale && S.urlModale.cle==='alertes'){ S.urlModale=null; prodSyncUrl(); }
}
async function openAlertesDossier(no){
  fermerAlertesDossier(true);
  S.psDetailCache = S.psDetailCache || {};
  if(!(S.psDetailCache[no] && S.psDetailCache[no].html)){
    try{
      const d = await api('/api/production/dossier-detail?no_dossier='+encodeURIComponent(no));
      if(!d || !window.MySifaDonneesProd) return;
      S.psDetailCache[no] = {html: window.MySifaDonneesProd.html(d, {fiche:true, no})};
    }catch(e){ toast((e && e.message) || 'Alertes indisponibles.','error'); return; }
  }
  // HTML produit par mysifa_donnees_prod.js (donnees echappees a la source).
  const tmp = document.createElement('div');
  tmp.innerHTML = S.psDetailCache[no].html;
  const zone = tmp.querySelector('.dp-alertes');
  if(!zone) return;
  zone.hidden = false;
  const titre = zone.querySelector('.dp-titre'); if(titre) titre.remove();
  const n = (zone.querySelectorAll('.dp-al-bloc')||[]).length;
  const corps = h('div',{style:{overflowY:'auto',maxHeight:'calc(90vh - 90px)',paddingRight:'4px'}});
  if(window.MySifaDonneesProd && window.MySifaDonneesProd.css) corps.appendChild(h('style',null,window.MySifaDonneesProd.css));
  corps.appendChild(zone);
  const form = h('div',{className:'add-row-form',role:'dialog','aria-modal':'true','aria-label':'Alertes validées · dossier '+no,
      style:{width:'min(980px,94vw)',maxHeight:'90vh',boxSizing:'border-box'}},
    h('button',{type:'button',className:'add-row-close',title:'Fermer',onClick:e=>{ e.stopPropagation(); fermerAlertesDossier(); }},'×'),
    h('h3',{style:{marginBottom:'4px',display:'flex',alignItems:'center',gap:'8px'}},
      h('span',{style:{color:'var(--accent)',display:'inline-flex'}},iconEl('activity',16)),' Alertes validées'),
    h('p',{style:{fontSize:'12px',color:'var(--muted)',margin:'0 0 12px'}},
      'Dossier '+no+(n ? ' · '+n+' alerte'+(n>1?'s':'') : '')),
    corps);
  const modal = h('div',{className:'add-row-modal ps-alertes-modal',onClick:e=>{ if(e.target===modal) fermerAlertesDossier(); }}, form);
  modal._clavier = e=>{ if(e.key==='Escape'){ e.stopPropagation(); fermerAlertesDossier(); } };
  document.addEventListener('keydown', modal._clavier, true);
  document.getElementById('root').appendChild(modal);
  S.urlModale = {cle:'alertes', id:no};
  prodSyncUrl();
}
function openSignalerIncoherence(no){
  try{ const m=document.querySelector('.add-row-modal'); if(m) m.remove(); }catch(_){}
  const txt = h('textarea',{rows:4,placeholder:'Ce qui ne colle pas : chiffre, saisie, écart avec le dossier papier…',
    style:{width:'100%',boxSizing:'border-box',padding:'9px 12px',borderRadius:'8px',border:'1px solid var(--border)',
           background:'var(--bg)',color:'var(--text)',fontFamily:'inherit',fontSize:'13px',resize:'vertical'}});
  const envoyer = async ()=>{
    const c = txt.value.trim();
    if(c.length < 5){ toast('Décrire l\'incohérence — 5 caractères minimum.','error'); txt.focus(); return; }
    try{
      await api('/api/prod/ecarts/signaler',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({no_dossier:no, commentaire:c})});
    }catch(err){ toast(err.message,'error'); return; }
    closeModal();
    toast('Incohérence signalée.','success');
    if(isAdmin(S.user)){ try{ await loadProdEcarts(); render(); }catch(_){} }
  };
  const form = h('div',{className:'add-row-form',style:{minWidth:'min(480px,92vw)'}},
    h('button',{type:'button',className:'add-row-close',title:'Fermer',onClick:(e)=>{e.stopPropagation();closeModal();}},'×'),
    h('h3',{style:{marginBottom:'6px'}},iconEl('flag',15),' Signaler une incohérence'),
    h('p',{style:{fontSize:'12px',color:'var(--muted)',margin:'0 0 10px',lineHeight:1.5}},
      'Dossier '+no+'. Le signalement rejoint « À traiter » dans Erreurs & Qualité.'),
    txt,
    h('div',{style:{display:'flex',gap:'8px',justifyContent:'flex-end',marginTop:'14px'}},
      h('button',{type:'button',className:'btn-ghost',style:{background:'var(--bg)'},onClick:()=>closeModal()},'Annuler'),
      h('button',{type:'button',className:'btn-sm',
        style:{background:'var(--accent)',color:'white',border:'none',padding:'8px 16px',borderRadius:'8px',fontWeight:'700'},
        onClick:envoyer},'Signaler')));
  const modal = h('div',{className:'add-row-modal',onClick:e=>{ if(e.target===modal) closeModal(); }}, form);
  document.getElementById('root').appendChild(modal);
  requestAnimationFrame(()=>txt.focus());
}
// Modale « Comment c'est calculé » : les règles viennent du serveur
// (sanity_regles), la même source que le calcul.
function openSanityExplication(sanity, title){
  const old=document.getElementById('sanity-howto-overlay'); if(old) old.remove();
  const def=(S.historique&&S.historique.sanity_regles)||{regles:[],calcul:[]};
  const close=()=>{ const o=document.getElementById('sanity-howto-overlay'); if(o) o.remove(); };
  const fmt=v=>(v>0?'+':v<0?'\u2212':'')+Math.abs(v);
  const pill=v=>h('span',{className:'sanity-howto-pts'+(v>0?' is-bonus':'')},fmt(v));
  const groupes=[
    ['journee','Par journée'],
    ['dossier','Par dossier terminé'],
    ['traca','Traçabilité matière'],
    ['bonus','Bonus'],
  ];
  const blocs=groupes.map(([g,lbl])=>{
    const rs=(def.regles||[]).filter(r=>r.groupe===g);
    if(!rs.length) return null;
    return h('div',{className:'sanity-howto-groupe'},
      h('div',{className:'sanity-howto-titre'},lbl),
      ...rs.map(r=> r.pts===null||r.pts===undefined
        ? h('div',{className:'sanity-howto-note'},r.label)
        : h('div',{className:'sanity-howto-ligne'},pill(r.pts),h('span',null,r.label))));
  }).filter(Boolean);
  const pens=(sanity&&sanity.penalites)||[];
  const periode=pens.length
    ? h('div',{className:'sanity-howto-groupe sanity-howto-releve'},
        h('div',{className:'sanity-howto-titre'},'Sur la période'+(title?(' · '+title):'')),
        ...pens.map(p=>h('div',{className:'sanity-howto-ligne'},
          pill(p.total),
          h('span',null,p.label+(p.count>1?' \u00d7 '+p.count:'')))))
    : null;
  const overlay=h('div',{id:'sanity-howto-overlay',className:'contact-modal-overlay',onClick:e=>{ if(e.target===e.currentTarget) close(); }},
    h('div',{className:'contact-modal',style:{maxWidth:'480px'}},
      h('div',{className:'contact-modal-head'},
        h('h3',null,'Calcul du Sanity Score'),
        h('button',{className:'contact-close-btn',onClick:close},'\u00d7')),
      h('div',{className:'contact-modal-body'},
        ...(def.calcul||[]).map(t=>h('p',{className:'sanity-howto-p'},t)),
        periode,
        ...blocs)));
  document.body.appendChild(overlay);
}

// ── Détails sanity (liste par type) ──────────────────────────────
const SANITY_LABELS={
  jour_first_last:{label:"Arrivée personnel / Départ personnel"},
  jour_second_penult:{label:"Début de dossier / Fin de dossier"},
  jour_need_prod_cal_tech:{label:"Saisie vide"},
  jour_short_shift:{label:"Journée courte sans motif"},
  jour_short_shift_justifie:{label:"Journée courte, motif donné (sans pénalité)",info:true},
  jour_arret_50:{label:"Arrêt machine (code 50) sans explication"},
  dossier_fin_sans_z1:{label:"Fin de production sans entrée Z1"},
  dossier_fin_z1_en_attente:{label:"Entrée Z1 en attente (délai non écoulé, sans pénalité)",info:true},
  z1_sans_palettes:{label:"Entrée Z1 sans palettes déclarées"},
  traca_partielle:{label:"Traçabilité : au moins la moitié des bobines scannées"},
  traca_insuffisante:{label:"Traçabilité : moins de la moitié des bobines scannées"},
  traca_absente:{label:"Traçabilité : aucune bobine scannée, aucun motif"},
  traca_motif_fsc:{label:"Traçabilité : aucune bobine sur un dossier FSC (motif donné)"},
  traca_motif:{label:"Aucune bobine scannée, motif donné (sans pénalité)",info:true},
  jour_missing_metrage:{label:"Métrage manquant (fin dossier)"},
  jour_missing_etiquettes:{label:"Nombre d’étiquettes manquant (fin dossier)"},
  jour_empty_dossier:{label:"Dossier vide (début → fin sans saisie)"},
};
function renderSanityEventsBlock(sanity){
  const events=sanity&&sanity.events?sanity.events:{};
  const keys=Object.keys(events||{}).filter(k=>(events[k]||[]).length>0)
    .sort((a,b)=>((SANITY_LABELS[a]||{}).info?1:0)-((SANITY_LABELS[b]||{}).info?1:0));
  if(!keys.length){
    return h('div',{className:'card-empty',style:{display:'flex',alignItems:'center',gap:'8px',justifyContent:'center'}},iconEl('check-circle',18),'Aucune anomalie détectée');
  }
  const blocks=keys.map(k=>{
    const lbl=(SANITY_LABELS[k]&&SANITY_LABELS[k].label)?SANITY_LABELS[k].label:k;
    const rows=(events[k]||[]).slice(0,120);
    const items=rows.map(e=>{
      const dos=(e.no_dossier||"").trim();
      return h('div',{style:{display:'flex',gap:'10px',flexWrap:'wrap',alignItems:'center',padding:'6px 0',borderBottom:'1px solid var(--border)'}},
        h('span',{style:{fontFamily:'monospace',fontSize:'11px',color:'var(--muted)'}},e.jour||''),
        h('span',{style:{fontWeight:'700'}},opName(e.operateur||'')),
        dos?h('span',{style:{fontFamily:'monospace',color:'var(--text2)'}},'Dos. '+dos):null
      );
    });
    return h('div',{style:{padding:'14px 20px',borderBottom:'1px solid var(--border)'}},
      h('div',{style:{fontSize:'12px',fontWeight:'800',color:(SANITY_LABELS[k]&&SANITY_LABELS[k].info)?'var(--muted)':'var(--danger)',marginBottom:'8px'}},lbl+' ('+rows.length+')'),
      h('div',null,...items)
    );
  });
  return h('div',null,...blocks);
}


// ── Vitesse : « — » si rien a diviser, « erreur saisie » si impossible ──
// Le plafond vient du serveur (`vitesse_max_m_min`) : au-dela, le compteur a
// ete mal releve ou le 03 et le 89 sont tombes a la meme minute.
function vitMax(){ return Number(S.production && S.production.vitesse_max_m_min) || 0; }
function vitCalc(metrage, minutes){
  const mn = Number(minutes||0);
  if(!(mn > 0)) return {v:null, err:false};
  const v = Number(metrage||0) / mn, max = vitMax();
  return (max && v > max) ? {v:null, err:true} : {v:v, err:false};
}
// Vitesse d'un ensemble de sessions : les sessions impossibles sont sorties du
// calcul. Il ne reste rien de sain alors qu'il y en avait : erreur.
function vitSessions(rows){
  let m = 0, mn = 0, err = false, sain = false;
  (rows||[]).forEach(r=>{
    const den = Number(r.temps_prod_min||0) + Number(r.temps_arret_min||0);
    if(r.vitesse_aberrante || vitCalc(r.metrage_m, den).err){ err = true; return; }
    // Sans temps de production ni d'arrêt, la session ne pèse pas.
    if(!(den > 0)) return;
    sain = true; m += Number(r.metrage_m||0); mn += den;
  });
  return (!sain && err) ? {v:null, err:true} : vitCalc(m, mn);
}
function vitSrv(v, aberrante){
  if(aberrante) return {v:null, err:true};
  return {v:(v != null && Number(v) > 0) ? Number(v) : null, err:false};
}
function vitTxt(c){ return c.err ? 'erreur saisie' : (c.v == null ? '—' : c.v.toFixed(2)+' m/min'); }
function vitEl(c){
  return c.err ? h('span',{style:{color:'var(--danger)',fontWeight:'400'}},'erreur saisie') : vitTxt(c);
}

// ── Helpers Repiquage / agregations Vue d'ensemble Production ────────
function _isRepMachine(m){
  if(!m) return false;
  let n = String(m).toLowerCase()
    .replace(/é/g,'e').replace(/è/g,'e').replace(/ê/g,'e').trim();
  return n === 'repiquage' || n === 'rep' || n.startsWith('rep ') || n.startsWith('repiquage');
}
function _prodAggBy(rows, keyName){
  const m = {};
  rows.forEach(r => {
    const k = String(r[keyName]==null?'':r[keyName]).trim();
    if(!k || k==='?') return;
    const x = m[k] = m[k] || {
      key: k, _dosSet: new Set(), _rows: [],
      etiquettes: 0, metrage_m: 0, cartons: 0,
      calage_min: 0, prod_min: 0, arret_min: 0,
    };
    const dos = String(r.no_dossier||'').trim();
    if(dos) x._dosSet.add(dos);
    x._rows.push(r);
    x.etiquettes += Number(r.etiquettes||0);
    x.metrage_m += Number(r.metrage_m||0);
    x.cartons += Number(r.cartons||0);
    x.calage_min += Number(r.temps_calage_min||0);
    x.prod_min += Number(r.temps_prod_min||0);
    x.arret_min += Number(r.temps_arret_min||0);
  });
  return Object.values(m).map(v => {
    v.dossiers = v._dosSet.size; delete v._dosSet;
    const vit = vitSessions(v._rows); delete v._rows;
    v.vitesse_m_min = vit.v != null ? Number(vit.v.toFixed(2)) : 0;
    v.vitesse_aberrante = vit.err;
    v.etiquettes = Math.round(v.etiquettes*10)/10;
    v.metrage_m = Math.round(v.metrage_m*10)/10;
    return v;
  });
}
function _prodAggDossier(rows){
  const m = {};
  rows.forEach(r => {
    const k = String(r.no_dossier||'').trim();
    if(!k) return;
    const x = m[k] = m[k] || {
      no_dossier: k,
      client: '',
      etiquettes: 0, metrage_m: 0, cartons: 0,
      temps_calage_min: 0, temps_prod_min: 0, temps_arret_min: 0,
    };
    if(!x.client && r.client) x.client = r.client;
    x.etiquettes += Number(r.etiquettes||0);
    x.metrage_m += Number(r.metrage_m||0);
    x.cartons += Number(r.cartons||0);
    x.temps_calage_min += Number(r.temps_calage_min||0);
    x.temps_prod_min += Number(r.temps_prod_min||0);
    x.temps_arret_min += Number(r.temps_arret_min||0);
  });
  return Object.values(m).sort((a,b)=>String(a.no_dossier).localeCompare(
    String(b.no_dossier),'fr',{numeric:true,sensitivity:'base'}));
}
function _repHighlightDay(key, on){
  if(!key) return;
  document.querySelectorAll('tr.rep-hier-day').forEach(el => {
    if(el.getAttribute('data-team-jour') === key){
      el.style.background = on ? 'var(--accent-bg)' : '';
      el.querySelectorAll('td').forEach(td => {
        td.style.color = on ? 'var(--accent)' : '';
      });
    }
  });
  document.querySelectorAll('circle.rep-chart-point').forEach(el => {
    if(el.getAttribute('data-team-jour') === key){
      if(on){
        el.setAttribute('r', '6');
        el.setAttribute('stroke-width', '2.5');
      }else{
        el.setAttribute('r', '3.5');
        el.setAttribute('stroke-width', '1.5');
      }
    }
  });
}
function _repHighlightTeam(team, on){
  if(!team) return;
  document.querySelectorAll('tr.rep-hier-team').forEach(el => {
    if(el.getAttribute('data-team') === team){
      el.style.background = on ? 'var(--accent-bg)' : '';
    }
  });
  document.querySelectorAll('polyline.rep-chart-line').forEach(el => {
    if(el.getAttribute('data-team') === team){
      el.setAttribute('stroke-width', on ? '3.5' : '2');
      el.setAttribute('opacity', on ? '1' : '0.95');
    }
  });
  document.querySelectorAll('circle.rep-chart-point').forEach(el => {
    if(el.getAttribute('data-team') === team){
      el.setAttribute('r', on ? '5' : '3.5');
    }
  });
}

function _prodSynthTabGet(hasRep, onlyRep){
  if(onlyRep) return 'repiquage';
  if(!hasRep) return 'machines';
  try{
    const v = localStorage.getItem('mysifa.prod.synthtab');
    if(v === 'repiquage' || v === 'machines') return v;
  }catch(e){}
  return 'machines';
}
function _prodSynthTabSet(v){
  try{ localStorage.setItem('mysifa.prod.synthtab', v); }catch(e){}
}

// Cartes de statut affichees dans la vue d'ensemble : choix de chacun,
// garde dans le navigateur. DSI et Repiquage masques par defaut.
const MST_MACHINES = [['C1','Cohésio 1'],['C2','Cohésio 2'],['DSI','DSI'],['REP','Repiquage']];
function _mstMasques(){
  try{
    const v = localStorage.getItem('mysifa.prod.mst.masques');
    if(v != null){ const a = JSON.parse(v); if(Array.isArray(a)) return a; }
  }catch(e){}
  return ['DSI','REP'];
}
function _mstBasculer(k){
  const a = _mstMasques();
  const i = a.indexOf(k);
  if(i >= 0) a.splice(i,1); else a.push(k);
  try{ localStorage.setItem('mysifa.prod.mst.masques', JSON.stringify(a)); }catch(e){}
}

function renderMachineStatusCards(){
  const ms = S.machineStatus;
  const ICONS = {
    production:  '▶',
    calage:      '⚙',
    arret:       '⛔',
    changement:  '↻',
    nettoyage:   '🧹',
    eteinte:     '○',
    autre:       '·',
  };
  function fmtDuree(min){
    if(min==null||min<0) return null;
    if(min<1) return 'à l\'instant';
    const h=Math.floor(min/60), m=min%60;
    if(h===0) return `${m} min`;
    return m===0?`${h}h`:`${h}h ${m}min`;
  }
  const DUREE_LABEL = {
    production:  'En production depuis',
    calage:      'En calage depuis',
    arret:       'En arrêt depuis',
    changement:  'En changement depuis',
    nettoyage:   'En nettoyage depuis',
    eteinte:     'Éteinte depuis',
    autre:       'Depuis',
  };
  function mkCard(mkey){
    const m = ms && ms[mkey];
    const sk = m ? (m.statut_key||'eteinte') : 'eteinte';
    const label = m ? (m.statut_label||'Éteinte') : 'Éteinte';
    const nom   = m ? m.nom : (mkey==='C1'?'Cohésio 1':'Cohésio 2');
    const op    = m ? (m.operateur||'') : '';
    const dos   = m ? m.dossier : null;
    const icon  = ICONS[sk]||'·';
    const isOn  = sk!=='eteinte';
    const dureeStr = m ? fmtDuree(m.duree_min) : null;
    const dureeLabel = DUREE_LABEL[sk]||'Depuis';
    return h('div',{className:`mst-card mst-${sk}`,'data-mkey':mkey,
        'data-bloc':'prod.ensemble.machine','data-bloc-objet':String(mkey),
        'data-bloc-objet-libelle':String(nom||''),
        'data-bloc-valeur-etat':String(label||''),
        'data-bloc-ton-etat':m?(m.statut_ton||'neutre'):'neutre',
        'data-bloc-valeur-operateur':String(op||''),
        'data-bloc-valeur-dossier':dos&&dos.no_dossier?String(dos.no_dossier):'',
        'data-bloc-valeur-depuis':dureeStr||'',
        'data-bloc-nombre-depuis':(m&&m.duree_min!=null)?String(m.duree_min):''},
      h('div',{className:'mst-head'},
        h('span',{className:'mst-nom'},nom),
        h('div',{style:{display:'flex',alignItems:'center',gap:'6px'}},
          isOn?h('span',{style:{fontSize:'8px',color:'#22c55e',animation:'pulse 2s infinite',display:'inline-block',borderRadius:'50%',width:'8px',height:'8px',background:'#22c55e'}}):null,
          h('span',{className:'mst-dot'})
        )
      ),
      h('div',{className:'mst-body'},
        h('div',{className:'mst-statut'},icon,' ',label),
        dureeStr?h('div',{className:'mst-duree'},dureeLabel,' ',h('span',{className:'mst-duree-val'},dureeStr)):null,
        op?h('div',{className:'mst-op'},'👤 ',op):null,
        dos?h('div',{className:'mst-dos',style:sk==='changement'?{opacity:'.6',filter:'grayscale(.4)'}:null},
          h('div',{className:'mst-dos-ref'},sk==='changement'?'dossier précédent : #':(h('span',null,'Dossier #')),dos.no_dossier),
          dos.client?h('div',{className:'mst-dos-cli'},dos.client):null,
          dos.designation?h('div',{className:'mst-dos-des'},dos.designation):null
        ):null,
        !ms?h('div',{style:{fontSize:'11px',color:'var(--muted)'}},'Chargement…'):null
      )
    );
  }
  function mkCardDsi(){
    const m = ms && ms.DSI;
    const label = (m && m.statut_label) || 'En cours de développement';
    return h('div',{className:'mst-card mst-en_dev',style:{opacity:.7}},
      h('div',{className:'mst-head'},
        h('span',{className:'mst-nom'},'DSI'),
      ),
      h('div',{className:'mst-body'},
        h('div',{className:'mst-statut',style:{color:'var(--muted)',fontStyle:'italic'}},
          '\u2699 ', label)
      )
    );
  }
  function mkCardRepiquage(){
    const m = ms && ms.REP;
    const dossiers = (m && m.dossiers_du_jour) || [];
    const total = m ? Number(m.total_cartons||0) : 0;
    const isOn = dossiers.length > 0;
    const sk = isOn ? 'production' : 'eteinte';
    const fmtNumR = n => Number(n||0).toLocaleString('fr-FR');
    // Repliage mobile : >6 dossiers → on en cache une partie derriere
    // un bouton "+ N autres" (etat memorise par carte le temps de la session).
    const isMobileRep = window.innerWidth <= 700;
    const FOLD_LIMIT = 6;
    if(typeof window._repCardExpanded === 'undefined') window._repCardExpanded = false;
    const expanded = !isMobileRep || !!window._repCardExpanded;
    const visible = (!isMobileRep || expanded) ? dossiers.slice(0,10) : dossiers.slice(0, FOLD_LIMIT);
    const hidden = (!isMobileRep || expanded) ? 0 : Math.max(0, dossiers.slice(0,10).length - FOLD_LIMIT);
    // Reutilise les classes CSS mst-dos / mst-dos-ref / mst-dos-cli / mst-dos-des
    // pour rester coherent avec Cohesio 1 et 2.
    const dossierBlocks = dossiers.length
      ? visible.map(d => h('div',{className:'mst-dos',style:{position:'relative',paddingRight:'90px'}},
          h('div',{className:'mst-dos-ref'},
            h('span',null,'Dossier #'), d.no_dossier||'—'),
          d.client ? h('div',{className:'mst-dos-cli'}, d.client) : null,
          d.designation ? h('div',{className:'mst-dos-des'}, d.designation) : null,
          h('div',{
            style:{
              position:'absolute', top:'10px', right:'12px',
              fontFamily:'monospace', fontWeight:'800',
              color:'var(--accent)', fontSize:'13px', whiteSpace:'nowrap',
            }
          }, fmtNumR(d.cartons)+' carton'+(Math.abs(d.cartons)>1?'s':'')),
        ))
      : [h('div',{style:{padding:'8px 0',fontSize:'11px',color:'var(--muted)',fontStyle:'italic'}}, 'Aucune saisie aujourd’hui')];
    if(hidden > 0){
      dossierBlocks.push(h('button',{
        type:'button',
        className:'btn-ghost',
        style:{marginTop:'4px',fontSize:'11px',padding:'4px 10px',alignSelf:'flex-start'},
        onClick:(e)=>{e.stopPropagation(); window._repCardExpanded=true; render();},
      }, '+ '+hidden+' autre'+(hidden>1?'s':'')));
    }
    // Masquer la ligne 'Aujourd’hui' si un seul dossier (redondant)
    const showTotalRow = dossiers.length > 1;
    return h('div',{className:`mst-card mst-${sk}`},
      h('div',{className:'mst-head'},
        h('span',{className:'mst-nom'},'Atelier Repiquage — aujourd’hui'),
        h('div',{style:{display:'flex',alignItems:'center',gap:'6px'}},
          isOn?h('span',{style:{fontSize:'8px',color:'#22c55e',animation:'pulse 2s infinite',display:'inline-block',borderRadius:'50%',width:'8px',height:'8px',background:'#22c55e'}}):null,
          h('span',{className:'mst-dot'})
        )
      ),
      h('div',{className:'mst-body',style:{display:'flex',flexDirection:'column',gap:'8px'}},
        showTotalRow ? h('div',{style:{display:'flex',justifyContent:'space-between',alignItems:'baseline'}},
          h('span',{style:{fontSize:'11px',color:'var(--muted)',textTransform:'uppercase',letterSpacing:'.5px',fontWeight:'700'}}, 'Aujourd’hui'),
          h('span',{style:{fontFamily:'monospace',fontWeight:'800',color:'var(--accent)'}}, fmtNumR(total)+' cartons')
        ) : null,
        ...dossierBlocks,
        !ms?h('div',{style:{fontSize:'11px',color:'var(--muted)'}},'Chargement…'):null
      )
    );
  }
  const titleNode = h('span',{className:'section-title',style:{display:'inline-flex',alignItems:'center',gap:'4px',margin:0,padding:0,border:'none',flex:'1'}},
    iconEl('cpu',13),' Statut machines',
    h('span',{
      className:'section-outils',
      style:{marginLeft:'auto',display:'inline-flex',gap:'8px',alignItems:'center'},
    },
      h('span',{className:'mst-choix',title:'Machines affichées'},
        ...MST_MACHINES.map(([k,lib])=>{
          const on = !_mstMasques().includes(k);
          const nom = (k==='C1'||k==='C2') && ms && ms[k] && ms[k].nom ? ms[k].nom : lib;
          return h('button',{type:'button',className:'mst-chip'+(on?' on':''),
            title:(on?'Masquer ':'Afficher ')+nom,
            onClick:e=>{ e.stopPropagation(); _mstBasculer(k); render(); }}, nom);
        })
      ),
      h('button',{
        type:'button',
        id:'mst-refresh-btn',
        style:{fontSize:'10px',color:'var(--accent)',background:'none',border:'none',cursor:'pointer',padding:'2px 6px',fontFamily:'inherit'},
        onClick:async(e)=>{
          e.stopPropagation();
          const btn=document.getElementById('mst-refresh-btn');
          if(btn){btn.textContent='↺ Actualisation…';btn.disabled=true;}
          await loadMachineStatus();
          if(btn){btn.textContent='↺ Actualiser';btn.disabled=false;}
        }
      },'↺ Actualiser')
    )
  );
  const masques = _mstMasques();
  const cartes = MST_MACHINES.filter(([k])=>!masques.includes(k)).map(([k])=>
    k==='DSI' ? mkCardDsi() : k==='REP' ? mkCardRepiquage() : mkCard(k));
  const contentNode = cartes.length
    ? h('div',{className:'mst-grid'}, ...cartes)
    : h('div',{style:{fontSize:'12px',color:'var(--muted)',padding:'4px 2px 14px'}},
        'Aucune machine affichée — choisissez-les en haut à droite.');
  const _enMarche=['C1','C2'].filter(k=>ms&&ms[k]&&(ms[k].statut_key||'eteinte')!=='eteinte').length;
  return makeCollapsibleSection(titleNode, contentNode, 'machines', true,
    {'data-bloc':'prod.ensemble.machines','data-bloc-valeur-en-marche':String(_enMarche)});
}

  // ────────────────────────────────────────────────────────────────────
  // ÉTAPE 2g — Loads + Page Production (KPIs)
  //
  // Code extrait littéralement de app/web/html.py :
  //   - Loads + buildParams : lignes 6871-6985
  //   - renderProdPage : lignes 8787-8816
  //   - Helpers prodSynth : lignes 8988-9170
  //   - renderProdKpis : lignes 9172-9294
  //
  // Stubs temporaires (remplacés en 2h/2i) :
  //   - renderMachineStatusCards (2h)
  //   - renderSanity (2h)
  //   - renderHist (2i)
  //   - renderSaisiesWithImport (2i)
  // ────────────────────────────────────────────────────────────────────

  // ── Stubs renvoyant un placeholder visuel ──────────────────────────

async function loadFilters(){
  try{
    S.filters=await api('/api/filters')||{};
    S.OPS_CONFIG=await api('/api/config/operations')||{};
    // Pour utilisateur fabrication: auto-sélectionner son nom comme filtre opérateur
    // pour qu'il voie immédiatement ses données de saisie
    if(isFab(S.user) && S.user && S.user.nom){
      const userOp = S.user.nom;
      const ops = S.filters.operators || [];
      // Si l'utilisateur n'est pas déjà dans la sélection et qu'il existe dans la liste
      if(!S.fv.operateurs.length && ops.includes(userOp)){
        S.fv.operateurs = [userOp];
      }
    }
  }catch{}
}
function buildParams(){
  const p=new URLSearchParams();
  if(canViewAllProd(S.user)){
    (S.fv.operateurs||[]).forEach(o=>p.append('operateur',o));
    (S.fv.dossiers||[]).forEach(d=>p.append('no_dossier',d));
  }
  (S.fv.machines||[]).forEach(m=>p.append('machine',m));
  if(S.fv.date_from)p.set('date_from',S.fv.date_from);
  if(S.fv.date_to)p.set('date_to',S.fv.date_to);
  return p;
}

async function loadHist(){const d=await api('/api/dashboard/historique?'+buildParams());if(d)S.historique=d;}
async function loadProd(){const d=await api('/api/dashboard/production?'+buildParams());if(d)S.production=d;}
async function loadRetourProd(patch){
  // Retour de production — meme API que le reste du module, meme rendu partage
  // (static/mysifa_retour_prod.js). Ne jamais reimplementer le rendu ici :
  // deux vues du meme dossier ne doivent pas donner deux chiffres.
  //
  // La PERIODE et les MACHINES viennent de la barre de filtres de la page
  // Production (S.fv), pas de selecteurs propres a l'onglet : un ecran qui
  // redemande ce que la page sait deja n'est pas emboite, il est pose a cote.
  const st = Object.assign({
    machine:'', machines:[], periode:null, vue:'feuille',
    feuille:null, frise:null, lignes:null, q:'', dossier:null, cr:null, erreur:null
  }, S.retourProd||{}, patch||{});
  // machine vide = toutes les machines. C'est un choix, pas une absence de
  // choix : on ne bascule donc jamais d'office sur la premiere de la liste.

  const qs = rpQs();
  st.erreur = null;
  try {
    const p = await api('/api/rapports-prod/periode?'+qs);
    if(p){
      st.periode = p;
      st.machines = rpMachinesVisibles(p.machines||[]);
      if(st.machine && st.machines.indexOf(st.machine) < 0) st.machine = '';
    }

    if(st.dossier){
      st.cr = await api('/api/rapports-prod/dossier/'+encodeURIComponent(st.dossier));
    } else if(st.vue==='feuille'){
      // Deux appels : la feuille (chiffres et remontees) et la frise
      // (chronologie). Elles ne servent pas la meme lecture.
      const [feuille, frise] = await Promise.all([
        api('/api/rapports-prod/retour-atelier?machine='
            + encodeURIComponent(st.machine||'') + '&' + qs),
        api('/api/rapports-prod/frise?machine='
            + encodeURIComponent(st.machine||'') + '&' + qs)
      ]);
      st.feuille = feuille;
      st.frise = frise;
    } else {
      const d = await api('/api/rapports-prod/comptes-rendus?'+qs
                          +'&machine='+encodeURIComponent(st.machine||''));
      st.lignes = (d&&d.lignes)||[];
    }
  } catch(e){
    // `api()` leve sur toute reponse non-OK : un dossier sans saisie (404)
    // casserait l'onglet entier. On garde le message pour l'afficher a sa place.
    st.erreur = (e && e.message) || 'Erreur de chargement';
    if(st.dossier) st.cr = null;
  }
  S.retourProd = st;
}

function rpHier(){
  const d=new Date(); d.setDate(d.getDate()-1);
  return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
}

// Periode = celle de la barre de filtres. A defaut (aucune date posee), la
// veille : c'est la vue du point de production du matin.
function rpQs(){
  const f = S.fv || {};
  const du = f.date_from || '', au = f.date_to || '';
  if(du || au){
    return 'mode=plage&du='+encodeURIComponent(du||au)+'&au='+encodeURIComponent(au||du);
  }
  return 'mode=jour&jour='+encodeURIComponent(rpHier());
}

// Machines = celles du filtre, quand il en pose. Si l'intersection est vide
// (nom canonique different de celui des saisies), on rend toutes celles de la
// periode plutot qu'un ecran vide sans explication.
function rpMachinesVisibles(dePeriode){
  const choisies = (S.fv && S.fv.machines) || [];
  if(!choisies.length) return dePeriode;
  const bas = choisies.map(m=>String(m).trim().toLowerCase());
  const garde = dePeriode.filter(m=>bas.indexOf(String(m).trim().toLowerCase())>=0);
  return garde.length ? garde : dePeriode;
}

async function rpMaj(patch){
  S.retourProd = Object.assign({}, S.retourProd||{}, patch);
  render();
  try { await loadRetourProd(patch); }
  catch(e){ S.retourProd = Object.assign({}, S.retourProd||{}, {erreur:(e&&e.message)||'Erreur'}); }
  render();
}

// Impression de la feuille depuis MyProd : on masque tout sauf `.rp-feuille`
// (voir static/mysifa_retour_prod.css), on imprime, on remet en etat.
function rpImprimer(){
  document.body.classList.add('rp-impression');
  const fin = ()=>{ document.body.classList.remove('rp-impression');
                    window.removeEventListener('afterprint', fin); };
  window.addEventListener('afterprint', fin);
  setTimeout(()=>{ window.print(); setTimeout(fin, 1500); }, 60);
}
async function loadMachineStatus(){
  try{
    const d=await api('/api/production/machine-status');
    if(d){
      S.machineStatus=d;
      // Mise à jour DOM ciblée sans re-render global
      updateMachineStatusDOM();
    }
  }catch(e){}
}
// Dossiers en cours : ceux qu'une machine allumée affiche dans « Statut
// machines ». Les lignes « Par dossier » portent leur référence et prennent
// la classe `en-cours` (puce verte) — rejoué à chaque relevé, sans render().
function _psEnCoursMaj(racine){
  const enCours = new Set(Object.values(S.machineStatus || {})
    .filter(m => m && m.dossier && m.statut_key && m.statut_key !== 'eteinte')
    .map(m => String(m.dossier.no_dossier || '').trim()).filter(Boolean));
  (racine || document).querySelectorAll('[data-ps-dossier]').forEach(b =>
    b.classList.toggle('en-cours', enCours.has(b.getAttribute('data-ps-dossier'))));
}
function updateMachineStatusDOM(){
  _psEnCoursMaj();
  const ms=S.machineStatus;
  // Portrait telephone : les tuiles ne sont pas des .mst-card, et sans cette
  // branche le rafraichissement toutes les 15 s mettrait S.machineStatus a
  // jour sans que rien ne bouge a l'ecran. On rejoue leur construction dans
  // le meme conteneur — ciblage DOM et pas render() global, donc le repli de
  // section et la position de defilement tiennent.
  const hoteMpm = document.querySelector('.mpm-machs');
  if(hoteMpm){
    hoteMpm.innerHTML = '';
    hoteMpm.appendChild(_mpmTuileMachine('C1','Cohésio 1'));
    hoteMpm.appendChild(_mpmTuileMachine('C2','Cohésio 2'));
    hoteMpm.appendChild(_mpmTuileDsi());
    hoteMpm.appendChild(_mpmTuileRepiquage());
    const bMpm = document.getElementById('mpm-mst-maj');
    if(bMpm){ bMpm.textContent = '↺ Actualiser'; bMpm.disabled = false; }
    return;
  }
  const ICONS={production:'▶',calage:'⚙',arret:'⛔',changement:'↻',nettoyage:'🧹',eteinte:'○',autre:'·'};
  const DUREE_LABEL={production:'En production depuis',calage:'En calage depuis',arret:'En arrêt depuis',changement:'En changement depuis',nettoyage:'En nettoyage depuis',eteinte:'Éteinte depuis',autre:'Depuis'};
  function fmtDuree(min){
    if(min==null||min<0)return null;
    if(min<1)return 'à l\'instant';
    const h=Math.floor(min/60),m=min%60;
    if(h===0)return m+' min';
    return m===0?(h+'h'):(h+'h '+m+'min');
  }
  const grid=document.querySelector('.mst-grid');
  if(!grid)return;
  grid.querySelectorAll('.mst-card[data-mkey]').forEach(card=>{
    const mkey=card.getAttribute('data-mkey');
    const m=ms&&ms[mkey];
    const sk=m?(m.statut_key||'eteinte'):'eteinte';
    const label=m?(m.statut_label||'Éteinte'):'Éteinte';
    const nom=m?m.nom:(mkey==='C1'?'Cohésio 1':'Cohésio 2');
    const op=m?(m.operateur||''):'';
    const dos=m?m.dossier:null;
    const icon=ICONS[sk]||'·';
    const isOn=sk!=='eteinte';
    const dureeStr=m?fmtDuree(m.duree_min):null;
    const dureeLabel=DUREE_LABEL[sk]||'Depuis';
    // Mise à jour classes et contenu
    card.className='mst-card mst-'+sk;
    const headNom=card.querySelector('.mst-nom');
    if(headNom)headNom.textContent=nom;
    const dotWrap=card.querySelector('.mst-head div');
    if(dotWrap){
      dotWrap.innerHTML=isOn?'<span style="font-size:8px;color:#22c55e;animation:pulse 2s infinite;display:inline-block;border-radius:50%;width:8px;height:8px;background:#22c55e"></span><span class="mst-dot"></span>':'<span class="mst-dot"></span>';
    }
    const body=card.querySelector('.mst-body');
    if(body){
      let html='<div class="mst-statut">'+icon+' '+label+'</div>';
      if(dureeStr)html+='<div class="mst-duree">'+dureeLabel+' <span class="mst-duree-val">'+dureeStr+'</span></div>';
      if(op)html+='<div class="mst-op">👤 '+escapeHtml(op)+'</div>';
      if(dos&&dos.no_dossier){
        const isChangement=sk==='changement';
        const dosStyle=isChangement?' style="opacity:.6;filter:grayscale(.4)"':'';
        const dosPrefix=isChangement?'dossier précédent : #':'Dossier #';
        html+='<div class="mst-dos"'+dosStyle+'><div class="mst-dos-ref">'+dosPrefix+escapeHtml(dos.no_dossier)+'</div>';
        if(dos.client)html+='<div class="mst-dos-cli">'+escapeHtml(dos.client)+'</div>';
        if(dos.designation)html+='<div class="mst-dos-des">'+escapeHtml(dos.designation)+'</div>';
        html+='</div>';
      }
      body.innerHTML=html;
    }
  });
}
function escapeHtml(t){return(t||'').replace(/[&<>"']/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
async function loadImports(){const d=await api('/api/imports');if(d)set({imports:d});}
async function loadDos(){const d=await api('/api/dossiers');if(d)set({dossiers:d});}
async function loadMachines(){try{const d=await api('/api/planning/machines');if(d)set({machines:d});}catch(e){}}
async function loadRentPlanning(){
  try{
    const d=await api('/api/rentabilite/planning-entries');
    if(d)set({rentList:d});
  }catch(e){
    toast(e.message,'error');
  }
}
async function loadSaisies(opts){
  const off = (opts && typeof opts.offset==='number') ? opts.offset : (S.saisiesOffset||0);
  const lim = (opts && typeof opts.limit==='number') ? opts.limit : (S.saisiesLimit||200);
  const d=await api('/api/saisies?'+buildParams()+'&limit='+encodeURIComponent(String(lim))+'&offset='+encodeURIComponent(String(off)));
  if(!d)return;
  S.saisiesOffset = off;
  S.saisiesLimit = lim;
  if(opts&&opts.noRender)S.saisies=d;
  else set({saisies:d});
}
async function loadDevis(){const d=await api('/api/rentabilite/devis');if(d)set({devisList:d});}

// ══════════════════════════════════════════════════════════════════════
// MyProd > Production — portrait telephone
//
// Source d'inspiration : l'accueil de l'application mobile du tableau de
// bord Stripe. Une barre de periode collante, un fil vertical de cartes
// autonomes, et le detail qui se prend en plein ecran au tap. Rien d'autre.
//
// Ce bloc ne REMPLACE rien en paysage ni au bureau : chaque point de
// branchement teste _mpmPortrait() et repart sur le rendu d'origine sinon.
// Styles : static/mysifa_prod_mobile.css (prefixe .mpm-), pose sur le
// socle mobile partage static/mysifa_mobile.css (prefixe .msf-).
// ══════════════════════════════════════════════════════════════════════

// Meme seuil que Couts matieres : 700 px. Au-dela, un telephone est en
// paysage ou c'est une tablette, et la vue dense reste la bonne.
const MPM_MQ = '(max-width:700px) and (orientation:portrait)';
function _mpmPortrait(){
  try{ return window.matchMedia(MPM_MQ).matches; }catch(e){ return false; }
}

// ── Periode ───────────────────────────────────────────────────────────

function _mpmJourCourt(iso){
  try{
    const d = new Date(String(iso)+'T12:00:00');
    if(isNaN(d.getTime())) return formatJourLabel(iso);
    return d.toLocaleDateString('fr-FR',{weekday:'short',day:'numeric',month:'short'});
  }catch(e){ return formatJourLabel(iso); }
}
function _mpmPeriodeLabel(){
  // Declenche la resolution de la derniere journee travaillee, comme le
  // fait la barre de presets du bureau : sans elle, « Hier » retombe sur
  // la veille calendaire et le raccourci ne se reconnait plus.
  if(S.dernierJourSaisi === undefined) chargerDernierJourSaisi();
  const f = S.fv.date_from || '', t = S.fv.date_to || '';
  if(!f && !t) return 'Toute la période';
  const p = _datePresets().find(x => x.from === f && x.to === t);
  if(p) return p.label;
  if(f && f === t) return _mpmJourCourt(f);
  return 'Période personnalisée';
}
function _mpmPeriodeDates(){
  const f = S.fv.date_from || '', t = S.fv.date_to || '';
  if(!f && !t) return 'sans borne de date';
  if(f && f === t) return formatJourLabel(f);
  return (f ? formatJourLabel(f) : '…') + '  →  ' + (t ? formatJourLabel(t) : '…');
}
function _mpmNbFiltres(){
  const fv = S.fv || {};
  return (fv.operateurs||[]).length + (fv.machines||[]).length + (fv.dossiers||[]).length;
}

// Barre collante — remplace .filters-panel en portrait.
function mpmCalerEntete(){
  requestAnimationFrame(function(){
    try{
      const r  = document.documentElement;
      const tb = document.querySelector('.mobile-topbar');
      const ba = document.querySelector('.mpm-bar');
      const on = document.querySelector('.nav-tabs');
      const hTb = (tb && tb.offsetHeight) || 0;
      const hBa = (ba && ba.offsetHeight) || 0;
      const hOn = (on && on.offsetHeight) || 0;
      // Decalage colle de la topbar elle-meme : 0 en prod, 24 px sur v1 ou
      // le bandeau rouge la pousse (body.has-staging-bandeau). On le LIT au
      // lieu de le supposer — sinon tout l'en-tete se cale 24 px trop haut
      // et glisse sous la topbar au defilement.
      let decTb = 0;
      try{ decTb = parseFloat(window.getComputedStyle(tb).top) || 0; }catch(e){}
      if(hTb) r.style.setProperty('--mpm-top', (decTb + hTb)+'px');
      // 0 sur une page sans barre de période (Traçabilité…) : les onglets se collent
      // alors sous la topbar, sans laisser un espace où le contenu défile.
      r.style.setProperty('--mpm-bar-h', hBa+'px');
      // Hauteur totale de l'en-tete colle : les en-tetes de jour de la liste
      // des saisies s'y calent, sinon ils glissent dessous et disparaissent.
      if(hTb) r.style.setProperty('--mpm-sticky', (decTb+hTb+hBa+hOn)+'px');
    }catch(e){}
  });
}
function renderMpmBar(){
  const n = _mpmNbFiltres();
  // La topbar mobile est collante (z-index 50) : sans ce relevé, la barre
  // de periode se cale a top:0 et passe DERRIERE elle au defilement. On
  // mesure au lieu de coder une hauteur en dur — elle change avec le
  // bandeau staging et avec la longueur du sous-titre.
  mpmCalerEntete();
  return h('div',{className:'mpm-bar'},
    h('button',{type:'button',className:'mpm-per','aria-label':'Changer la période',
      onClick:()=>openMpmFiltres()},
      iconEl('calendar',17),
      h('span',{className:'mpm-per-txt'},
        h('b',null,_mpmPeriodeLabel()),
        h('span',null,_mpmPeriodeDates())
      ),
      iconEl('chevron-down',14)
    ),
    h('button',{type:'button',
      className:'msf-icon-btn'+(n?' msf-icon-btn--on':''),
      'aria-label': n ? ('Filtres ('+n+' actif'+(n>1?'s':'')+')') : 'Filtres',
      onClick:()=>openMpmFiltres()},
      iconEl('sliders',18),
      // Le nombre, pas un simple point : un filtre actif mais illisible est
      // la premiere cause de « la liste est vide ». Il tient dans la pastille
      // sans rien coûter en hauteur d'en-tete.
      n ? h('span',{className:'mpm-n'}, String(n)) : null
    )
  );
}

// ── Feuille de filtres ────────────────────────────────────────────────
// Rien ne part au serveur avant « Appliquer », et AUCUN geste a
// l'interieur ne declenche render() : on ne reconstruit pas une feuille
// ouverte sous les doigts (regle des searchbars, frontend-comportement.md).

function closeMpmFiltres(){
  ['mpm-f-bd','mpm-f-bs'].forEach(function(id){
    const e = document.getElementById(id);
    if(e) e.remove();
  });
}

function openMpmFiltres(){
  closeMpmFiltres();
  const root = document.getElementById('root');
  if(!root) return;
  const viewAll = canViewAllProd(S.user);

  // Brouillon : fermer sans appliquer ne doit rien laisser derriere soi.
  const br = {
    date_from: S.fv.date_from || '',
    date_to:   S.fv.date_to   || '',
    operateurs:(S.fv.operateurs||[]).slice(),
    machines:  (S.fv.machines  ||[]).slice(),
    dossiers:  (S.fv.dossiers  ||[]).slice(),
  };

  const body = h('div',{className:'msf-bs-body'});

  // Presets + dates ----------------------------------------------------
  const inFrom = h('input',{type:'date',value:br.date_from,'aria-label':'Du'});
  const inTo   = h('input',{type:'date',value:br.date_to,  'aria-label':'Au'});
  const chips  = [];
  const majDates = function(){
    inFrom.value = br.date_from;
    inTo.value   = br.date_to;
    chips.forEach(function(c){
      c.el.classList.toggle('msf-chip--on',
        c.p.from === br.date_from && c.p.to === br.date_to);
    });
  };
  inFrom.addEventListener('change',function(){ br.date_from = inFrom.value; majDates(); });
  inTo.addEventListener('change',  function(){ br.date_to   = inTo.value;   majDates(); });

  const rangPresets = h('div',{className:'mpm-f-chips'});
  _datePresets().forEach(function(p){
    const el = h('button',{type:'button',className:'msf-chip',onClick:function(){
      br.date_from = p.from; br.date_to = p.to; majDates();
    }}, p.label);
    chips.push({el:el,p:p});
    rangPresets.appendChild(el);
  });

  body.appendChild(h('div',{className:'mpm-f-sect'},'Période'));
  body.appendChild(rangPresets);
  body.appendChild(h('div',{className:'mpm-f-dates',style:{marginTop:'12px'}},
    h('div',{className:'msf-field'}, h('label',null,'Du'), inFrom),
    h('div',{className:'msf-field'}, h('label',null,'Au'),  inTo)
  ));
  majDates();

  // Machines -----------------------------------------------------------
  const MACHINE_ORDRE = ['Cohésio 1','Cohésio 2','DSI','Repiquage'];
  const machs = (S.filters.machines && S.filters.machines.length)
    ? S.filters.machines : MACHINE_ORDRE;
  if(machs.length){
    const rang = h('div',{className:'mpm-f-chips'});
    machs.forEach(function(m){
      const on = br.machines.indexOf(m) !== -1;
      const el = h('button',{type:'button',className:'msf-chip'+(on?' msf-chip--on':'')}, m);
      el.addEventListener('click',function(){
        const i = br.machines.indexOf(m);
        if(i >= 0) br.machines.splice(i,1); else br.machines.push(m);
        el.classList.toggle('msf-chip--on', br.machines.indexOf(m) !== -1);
      });
      rang.appendChild(el);
    });
    body.appendChild(h('div',{className:'mpm-f-sect'},'Machines'));
    body.appendChild(rang);
  }

  // Operateurs ---------------------------------------------------------
  if(viewAll && (S.filters.operators||[]).length){
    const rang = h('div',{className:'mpm-f-chips'});
    (S.filters.operators||[]).forEach(function(o){
      const on = br.operateurs.indexOf(o) !== -1;
      const el = h('button',{type:'button',className:'msf-chip'+(on?' msf-chip--on':'')}, opName(o));
      el.addEventListener('click',function(){
        const i = br.operateurs.indexOf(o);
        if(i >= 0) br.operateurs.splice(i,1); else br.operateurs.push(o);
        el.classList.toggle('msf-chip--on', br.operateurs.indexOf(o) !== -1);
      });
      rang.appendChild(el);
    });
    body.appendChild(h('div',{className:'mpm-f-sect'},'Opérateurs'));
    body.appendChild(rang);
  }

  // Dossiers -----------------------------------------------------------
  if(viewAll){
    const tousDos = (S.filters.dossiers||[]).map(String);
    const sel = h('div',{className:'mpm-f-dos-sel'});
    const sug = h('div',{className:'mpm-f-dos-sug',style:{display:'none'}});
    const inDos = h('input',{type:'search',placeholder:'Rechercher (n° dossier…)',
      autocomplete:'off','aria-label':'Dossier'});

    const majSel = function(){
      sel.innerHTML = '';
      br.dossiers.forEach(function(ref){
        const b = h('button',{type:'button',title:'Retirer '+ref}, ref, h('i',null,'×'));
        b.addEventListener('click',function(){
          br.dossiers = br.dossiers.filter(function(d){ return d !== ref; });
          majSel();
        });
        sel.appendChild(b);
      });
    };
    const majSug = function(){
      const q = String(inDos.value||'').trim().toLowerCase();
      sug.innerHTML = '';
      if(!q){ sug.style.display = 'none'; return; }
      const res = tousDos.filter(function(d){
        return d.toLowerCase().indexOf(q) !== -1 && br.dossiers.indexOf(d) === -1;
      }).slice(0,8);
      sug.style.display = '';
      if(!res.length){
        sug.appendChild(h('button',{type:'button',disabled:true,
          style:{color:'var(--muted)',fontStyle:'italic'}},
          'Aucun résultat pour « '+inDos.value+' »'));
        return;
      }
      res.forEach(function(d){
        const b = h('button',{type:'button'}, d);
        b.addEventListener('click',function(){
          if(br.dossiers.indexOf(d) === -1) br.dossiers.push(d);
          inDos.value = '';
          majSel(); majSug();
        });
        sug.appendChild(b);
      });
    };
    inDos.addEventListener('input', majSug);
    inDos.addEventListener('keydown', function(e){
      if(e.key === 'Escape'){ e.preventDefault(); inDos.value = ''; majSug(); }
    });

    body.appendChild(h('div',{className:'mpm-f-sect'},'Dossiers'));
    body.appendChild(h('div',{className:'mpm-f-dos'},
      h('div',{className:'msf-field',style:{marginBottom:'0'}}, inDos),
      sug, sel));
    majSel();
  }

  // Feuille ------------------------------------------------------------
  const bd = h('div',{className:'msf-bs-backdrop',id:'mpm-f-bd',onClick:closeMpmFiltres});
  const bs = h('div',{className:'msf-bs',id:'mpm-f-bs',role:'dialog','aria-label':'Filtres'},
    h('div',{className:'msf-bs-grab'}),
    h('div',{className:'msf-bs-head'},
      h('div',{className:'msf-titre-lg'},'Période et filtres')),
    body,
    h('div',{className:'msf-bs-foot'},
      h('button',{type:'button',className:'msf-btn msf-btn--ghost msf-btn--sm',
        onClick:function(){
          closeMpmFiltres();
          S.fv.machines = []; S.fv.operateurs = []; S.fv.dossiers = [];
          applyF();
        }},'Réinitialiser'),
      h('button',{type:'button',className:'msf-btn msf-btn--sm',style:{flex:'1'},
        onClick:function(){
          S.fv.date_from  = br.date_from;
          S.fv.date_to    = br.date_to;
          S.fv.machines   = br.machines;
          S.fv.operateurs = br.operateurs;
          S.fv.dossiers   = br.dossiers;
          closeMpmFiltres();
          applyF();
        }},'Appliquer')
    )
  );
  root.appendChild(bd);
  root.appendChild(bs);
}

// ── Vue d'ensemble ────────────────────────────────────────────────────

function _mpmTitre(ico, texte, extra){
  return h('span',{className:'section-title',
    style:{display:'inline-flex',alignItems:'center',gap:'5px',margin:0,padding:0,
           border:'none',flex:'1',minWidth:'0'}},
    iconEl(ico,13), ' '+texte, extra||null);
}
function _mpmDuree(min){
  if(min == null || min < 0) return null;
  const m = Math.round(Number(min));
  if(m < 1) return "à l'instant";
  const hh = Math.floor(m/60), mm = m%60;
  if(hh === 0) return mm+' min';
  return mm === 0 ? hh+' h' : hh+' h '+String(mm).padStart(2,'0');
}

// Tuile d'une machine Cohesio. Le bord gauche porte l'etat : debout dans
// l'atelier, c'est la couleur qui se lit, pas le libelle.
function _mpmTuileMachine(mkey, defautNom){
  const ms = S.machineStatus;
  const m  = ms && ms[mkey];
  const sk = m ? (m.statut_key||'eteinte') : 'eteinte';
  const dos = m ? m.dossier : null;
  const duree = m ? _mpmDuree(m.duree_min) : null;
  const cli = dos ? prodSynthCleanClient(dos.client) : '';
  const des = dos ? String(dos.designation||'').replace(/^,\s*/,'').trim() : '';
  return h('div',{className:'mpm-mach mpm-mach--'+sk},
    h('div',{className:'mpm-mach-h'},
      h('b',null, m ? m.nom : defautNom),
      sk !== 'eteinte' ? h('span',{className:'mpm-live'}) : null
    ),
    h('div',{className:'mpm-mach-etat'},
      h('b',null, m ? (m.statut_label||'Éteinte') : 'Éteinte'),
      duree ? h('span',{className:'mpm-mach-depuis'}, duree) : null
    ),
    (m && m.operateur) ? h('div',{className:'mpm-mach-op'}, m.operateur) : null,
    dos ? h('div',{className:'mpm-mach-dos'},
      h('span',{className:'mpm-mach-dos-ref'},
        (sk === 'changement' ? 'préc. #' : '#') + (dos.no_dossier||'—')),
      h('span',{className:'mpm-mach-dos-txt'},
        [cli, des].filter(Boolean).join(' — ') || '—')
    ) : (ms ? h('div',{className:'mpm-mach-vide'},'Aucun dossier en cours') : null),
    !ms ? h('div',{className:'mpm-mach-vide'},'Chargement…') : null
  );
}

function _mpmTuileDsi(){
  const m = S.machineStatus && S.machineStatus.DSI;
  return h('div',{className:'mpm-mach mpm-mach--en_dev'},
    h('div',{className:'mpm-mach-h'}, h('b',null,'DSI')),
    h('div',{className:'mpm-mach-etat'},
      h('b',{style:{fontStyle:'italic',color:'var(--muted)'}},
        (m && m.statut_label) || 'En cours de développement'))
  );
}

function _mpmTuileRepiquage(){
  const m = S.machineStatus && S.machineStatus.REP;
  const dossiers = (m && m.dossiers_du_jour) || [];
  const total = m ? Number(m.total_cartons||0) : 0;
  const isOn = dossiers.length > 0;
  const lignes = dossiers.slice(0,8).map(function(d){
    return h('div',{className:'mpm-rep-l'},
      h('span',{className:'mpm-rep-l-id'},
        h('b',null,'#'+(d.no_dossier||'—')),
        h('span',null, [prodSynthCleanClient(d.client), d.designation]
          .filter(Boolean).join(' — ') || '—')
      ),
      h('span',{className:'mpm-rep-l-n'}, fN(d.cartons)+' ct')
    );
  });
  const reste = Math.max(0, dossiers.length - 8);
  return h('div',{className:'mpm-mach mpm-mach--'+(isOn?'production':'eteinte')},
    h('div',{className:'mpm-mach-h'},
      h('b',null,'Repiquage — aujourd’hui'),
      isOn ? h('span',{className:'mpm-live'}) : null
    ),
    h('div',{className:'mpm-mach-etat'},
      h('b',null, isOn ? (dossiers.length+' dossier'+(dossiers.length>1?'s':'')) : 'Aucune saisie'),
      isOn ? h('span',{className:'mpm-mach-depuis'}, fN(total)+' ct') : null
    ),
    ...lignes,
    reste ? h('div',{className:'mpm-mach-vide'}, '+ '+reste+' autre'+(reste>1?'s':'')) : null
  );
}

// Axe de regroupement de la synthese. Un seul a la fois : quatre tableaux
// empiles, c'est douze ecrans de defilement pour retrouver une ligne.
const MPM_AXES = [
  {key:'dossier',  label:'Dossier',   type:'dossier'},
  {key:'operateur',label:'Opérateur', type:'operator'},
  {key:'machine',  label:'Machine',   type:'machine'},
  {key:'jour',     label:'Jour',      type:'day'},
];
function _mpmAxeGet(){
  try{
    const v = localStorage.getItem('mysifa.prod.mpm.axe');
    if(MPM_AXES.some(function(a){ return a.key === v; })) return v;
  }catch(e){}
  return 'dossier';
}
function _mpmAxeSet(v){
  try{ localStorage.setItem('mysifa.prod.mpm.axe', v); }catch(e){}
}

function _mpmListeSynthese(byDosNoRep){
  const axe = _mpmAxeGet();
  const def = MPM_AXES.filter(function(a){ return a.key === axe; })[0] || MPM_AXES[0];
  let items;
  if(axe === 'dossier'){
    items = _prodAggDossier(byDosNoRep).map(function(r){
      const no = String(r.no_dossier);
      return {
        key: no,
        titre: '#'+r.no_dossier,
        sous: prodSynthCleanClient(r.client) || '—',
        n: fN(r.metrage_m||0)+' m',
        vit: vitEl(vitSessions(byDosNoRep.filter(function(x){ return String(x.no_dossier||'').trim() === no; }))),
      };
    });
  }else{
    const champ = axe === 'operateur' ? 'operateur' : (axe === 'machine' ? 'machine' : 'jour');
    let rows = _prodAggBy(byDosNoRep, champ);
    rows = (axe === 'jour')
      ? rows.sort(function(a,b){ return String(b.key).localeCompare(String(a.key)); })
      : rows.sort(function(a,b){ return (b.metrage_m||0)-(a.metrage_m||0); });
    items = rows.map(function(r){
      return {
        key: String(r.key),
        titre: axe === 'operateur' ? opName(r.key)
             : (axe === 'jour' ? formatJourLabel(r.key) : String(r.key)),
        sous: fN(r.dossiers||0)+' dossier'+((r.dossiers||0)>1?'s':'')
              + ' · ' + fMin(r.prod_min) + ' de prod',
        n: fN(r.metrage_m||0)+' m',
        vit: vitEl(vitSrv(r.vitesse_m_min, r.vitesse_aberrante)),
      };
    });
  }

  const barre = h('div',{className:'mpm-axes'},
    ...MPM_AXES.map(function(a){
      return h('button',{type:'button',
        className:'msf-chip'+(a.key === axe?' msf-chip--on':''),
        onClick:function(){ _mpmAxeSet(a.key); render(); }}, a.label);
    })
  );

  if(!items.length){
    return h('div',null, barre, h('div',{className:'mpm-vide'},
      'Aucune production sur la période filtrée.'));
  }

  const cles = items.map(function(i){ return i.key; });
  const liste = h('div',{className:'msf-rows'},
    ...items.map(function(it,i){
      return h('button',{type:'button',className:'mpm-lig',
        onClick:function(){ openProdSynthDetail(def.type, cles, i); }},
        h('span',{className:'mpm-lig-id'},
          h('b',null,it.titre),
          h('span',null,it.sous)
        ),
        h('span',{className:'mpm-lig-n'},
          h('b',null,it.n),
          h('span',null,it.vit)
        ),
        h('span',{className:'mpm-lig-chev'}, iconEl('chevron-right',16))
      );
    })
  );
  return h('div',null, barre, liste);
}

function _mpmListeRepiquage(byDosRep){
  if(!byDosRep.length){
    return h('div',{className:'mpm-vide'},'Pas de repiquage sur la période filtrée.');
  }
  const par = {};
  byDosRep.forEach(function(r){
    const k = String(r.no_dossier||'').trim();
    if(!k) return;
    const x = par[k] = par[k] || {key:k, client:'', cartons:0, etiquettes:0};
    if(!x.client && r.client) x.client = r.client;
    x.cartons    += Number(r.cartons||0);
    x.etiquettes += Number(r.etiquettes||0);
  });
  const items = Object.values(par).sort(function(a,b){
    return String(a.key).localeCompare(String(b.key),'fr',{numeric:true,sensitivity:'base'});
  });
  const cles = items.map(function(i){ return i.key; });
  const filtre = function(k){
    return byDosRep
      .filter(function(s){ return String(s.no_dossier||'').trim() === String(k||'').trim(); })
      .sort(function(a,b){ return String(b.jour||'').localeCompare(String(a.jour||'')); });
  };
  return h('div',{className:'msf-rows'},
    ...items.map(function(it,i){
      return h('button',{type:'button',className:'mpm-lig',
        onClick:function(){
          openProdSynthDetail('dossier', cles, i, {isRep:true, customSessionsFn:filtre});
        }},
        h('span',{className:'mpm-lig-id'},
          h('b',null,'#'+it.key),
          h('span',null, prodSynthCleanClient(it.client) || '—')
        ),
        h('span',{className:'mpm-lig-n'},
          h('b',null, fN(it.cartons)+' ct'),
          h('span',{style:{color:'var(--muted)'}}, fN(it.etiquettes)+' étiq.')
        ),
        h('span',{className:'mpm-lig-chev'}, iconEl('chevron-right',16))
      );
    })
  );
}

function renderMpmKpis(){
  const d = S.production;
  if(!d) return h('div',{className:'mpm-vide'},'Chargement des données de production…');
  if(d.blocked) return h('div',{className:'mpm-vide'}, d.message);

  const prod = d.produit || {};
  const tt   = d.temps_totaux || {};
  const byDosAll   = d.by_dossier || d.dossier_times || [];
  const byDosRep   = byDosAll.filter(function(r){ return _isRepMachine(r.machine); });
  const byDosNoRep = byDosAll.filter(function(r){ return !_isRepMachine(r.machine); });
  const hasRep  = byDosRep.length > 0;
  const onlyRep = hasRep && byDosNoRep.length === 0;
  const parts = [];

  // 1. Statut machines -------------------------------------------------
  if(canViewAllProd(S.user)){
    const btnMaj = h('button',{type:'button',id:'mpm-mst-maj',
      style:{marginLeft:'auto',flex:'0 0 auto',fontSize:'11px',color:'var(--accent)',
             background:'none',border:'none',padding:'4px 2px',fontFamily:'inherit',
             cursor:'pointer'},
      onClick:async function(e){
        e.stopPropagation();
        const b = document.getElementById('mpm-mst-maj');
        if(b){ b.textContent = '↺ …'; b.disabled = true; }
        // loadMachineStatus() avale ses erreurs : sans ce rattrapage, un
        // reseau coupe laisserait le bouton sur « … » et desactive.
        try{ await loadMachineStatus(); }finally{
          const b2 = document.getElementById('mpm-mst-maj');
          if(b2){ b2.textContent = '↺ Actualiser'; b2.disabled = false; }
        }
      }},'↺ Actualiser');
    parts.push(makeCollapsibleSection(
      _mpmTitre('cpu','Statut machines', btnMaj),
      h('div',{className:'mpm-machs'},
        _mpmTuileMachine('C1','Cohésio 1'),
        _mpmTuileMachine('C2','Cohésio 2'),
        _mpmTuileDsi(),
        _mpmTuileRepiquage()
      ),
      'machines', true));
  }

  // 2. Les chiffres de la periode --------------------------------------
  if(!onlyRep){
    const prodInclArrets = Number(tt.production_min||0) + Number(tt.arret_min||0);
    const vitC = vitSrv(d.vitesse_m_min, d.vitesse_aberrante);
    const vitesse = vitC.v != null ? vitC.v.toFixed(2) : vitEl(vitC);
    const kv = function(lbl, val){
      return h('div',{className:'msf-kv'}, h('dt',null,lbl), h('dd',null,val));
    };
    parts.push(makeCollapsibleSection(
      _mpmTitre('bar-chart-2','La période',
        (hasRep && !onlyRep)
          ? h('span',{style:{fontStyle:'italic',color:'var(--muted)',fontSize:'10px',
                             fontWeight:'400',marginLeft:'6px'}},'(hors repiquage)')
          : null),
      h('div',null,
        h('div',{className:'mpm-hero'},
          h('dl',{className:'mpm-hero-t'},
            h('dt',null,'Métrage'),
            h('dd',null, fN(prod.metrage_m||0), h('small',null,'m'))),
          h('dl',{className:'mpm-hero-t mpm-hero-t--accent'},
            h('dt',null,'Vitesse'),
            h('dd',null, vitesse, vitC.v != null ? h('small',null,'m/min') : null))
        ),
        h('div',{className:'msf-card'},
          kv('Dossiers produits', fN(prod.dossiers||0)),
          kv('Calage',     fMin(tt.calage_min)),
          kv('Production', fMin(prodInclArrets)),
          kv('Arrêts',     fMin(tt.arret_min))
        )
      ),
      'quantites'));
  }

  // 3. Qualite de saisie -----------------------------------------------
  if(S.historique && S.historique.sanity && !isCommercial(S.user)){
    const sc = renderSanity(S.historique.sanity);
    if(sc){
      sc.style.cursor = 'pointer';
      sc.addEventListener('click', async function(){
        S.subPage = 'erreurs';
        try{ _syncProdHash(); }catch(e){}
        if(!S.historique) await loadHist();
        render();
      });
      parts.push(h('div',{style:{marginBottom:'14px'}}, sc));
    }
  }

  // 4. Synthese ---------------------------------------------------------
  const ongletSynth = _prodSynthTabGet(hasRep, onlyRep);
  const corpsSynth = [];
  if(hasRep && !onlyRep){
    corpsSynth.push(h('div',{className:'msf-seg',style:{marginBottom:'11px'}},
      h('button',{type:'button',
        className: ongletSynth === 'machines' ? 'msf-seg-on' : '',
        onClick:function(){ _prodSynthTabSet('machines'); render(); }},'Machines'),
      h('button',{type:'button',
        className: ongletSynth === 'repiquage' ? 'msf-seg-on' : '',
        onClick:function(){ _prodSynthTabSet('repiquage'); render(); }},'Repiquage')
    ));
  }
  corpsSynth.push(ongletSynth === 'repiquage'
    ? _mpmListeRepiquage(byDosRep)
    : _mpmListeSynthese(byDosNoRep));
  parts.push(makeCollapsibleSection(
    _mpmTitre('layers','Synthèse'),
    h('div',null, ...corpsSynth),
    'synthese'));

  return h('div',null, ...parts);
}

// ── Saisies ───────────────────────────────────────────────────────────

function _mpmSaiClasse(row){
  const cat = row.operation_category || '';
  const code = row.operation_code || '';
  let c = '';
  if(row.kind === 'alert_ack') c = 'mpm-sai--alerte';
  else if(isFictifSaisieRow(row)) c = 'mpm-sai--personnel';
  else if(row.operation_severity === 'critique') c = 'mpm-sai--critique';
  else if(row.operation_severity === 'attention') c = 'mpm-sai--attention';
  else if(row.kind === 'stock_pf' || row.kind === 'stock_mp'
          || cat === 'stock_pf' || cat === 'stock_mp') c = 'mpm-sai--stock';
  else if(cat === 'production' || code === '03' || code === '88') c = 'mpm-sai--production';
  else if(cat === 'personnel' || code === '86' || code === '87') c = 'mpm-sai--personnel';
  else if(cat === 'calage' || code === '02') c = 'mpm-sai--calage';
  if(Number(row.est_annule||0)) c += ' mpm-sai--annule';
  if(code === '89' && Number(row.fin_dossier) === 1) c += ' mpm-sai--fin';
  return c;
}
function _mpmSaiDuree(m){
  if(m == null || !isFinite(m) || m <= 0) return null;
  const mm = Math.round(Number(m));
  if(mm < 60) return mm+' min';
  return Math.floor(mm/60)+' h '+String(mm%60).padStart(2,'0');
}
function _mpmSaiMetrage(row){
  if(row._fin_calage && row._fin_calage.metres != null) return '⇒ '+fN(row._fin_calage.metres)+' m calage';
  if(row._metrage_dossier != null)    return '⇒ '+fN(row._metrage_dossier)+' m';
  if(row.metrage_total_fin != null)   return fN(row.metrage_total_fin)+' m (cpt fin)';
  if(row.metrage_reel != null)        return fN(row.metrage_reel)+' m';
  if(row.metrage_total_debut != null) return fN(row.metrage_total_debut)+' m (déb.)';
  if(row.metrage_prevu != null)       return fN(row.metrage_prevu)+' m (déb.)';
  return '';
}

// Remplace le tableau de onze colonnes. Les gestes de tableur (selection
// multiple, annuler/retablir, poignee de recopie, insertion de ligne) ne
// sont pas portes : ils n'existent pas au doigt. Le tap ouvre la MEME
// fenetre d'edition que le bureau, et c'est elle qui corrige.
function renderMpmSaisies(d, rows, readOnly){
  const total = Number(d.total||0);
  const off   = Number(S.saisiesOffset||0);
  const lim   = Number(S.saisiesLimit||200);
  const de    = total ? Math.min(total, off+1) : 0;
  const a     = total ? Math.min(total, off + (rows||[]).length) : 0;

  const groupeG = h('div',{className:'mpm-outils-g'},
    ...basculesSaisies(true)
  );
  if(!readOnly){
    groupeG.appendChild(boutonExportSaisies('msf-chip'));
  }
  if(isAdmin(S.user)){
    // La carte « Importer des saisies » du bureau est une zone de
    // glisser-deposer : ce geste n'existe pas au doigt, et elle coutait
    // 64 px en haut de liste. Ici, un bouton et le selecteur de fichier du
    // telephone (voir renderSaisiesWithImport, qui retire la carte).
    const champ = h('input',{type:'file',accept:'.csv,.xlsx,.xls,.xlsm',
      style:{display:'none'}});
    champ.addEventListener('change',function(e){
      const f = e.target.files && e.target.files[0];
      if(f) upload(f);
    });
    groupeG.appendChild(h('button',{type:'button',className:'msf-chip',
      title:'Importer des saisies (CSV / Excel)',
      onClick:function(){ champ.click(); }},
      iconEl('upload',14),' Importer'));
    groupeG.appendChild(champ);
  }
  const outils = h('div',{className:'mpm-outils'}, groupeG,
    h('span',{className:'mpm-compte'}, total ? (de+'-'+a+' sur '+total) : '0'));

  // La pagination va SOUS la liste : c'est la qu'on en a besoin, une fois la
  // page lue. En haut, coincee entre les bascules et le compteur, elle
  // rognait le bouton Export et offrait deux cibles de 36 px.
  const pager = (total > lim) ? h('div',{className:'mpm-pager'},
    h('button',{type:'button',className:'msf-btn msf-btn--ghost msf-btn--sm',
      disabled:off<=0,
      onClick:async function(){
        await loadSaisies({offset:Math.max(0,off-lim),limit:lim});
        __skipScrollRestore = true; render();
      }},'‹ Précédent'),
    h('button',{type:'button',className:'msf-btn msf-btn--ghost msf-btn--sm',
      disabled:(off+lim)>=total,
      onClick:async function(){
        await loadSaisies({offset:Math.min(Math.max(0,total-lim),off+lim),limit:lim});
        __skipScrollRestore = true; render();
      }},'Suivant ›')
  ) : null;

  // Ordre du fil : la plus recente en tete. Le tri par colonne du bureau
  // n'a pas d'equivalent ici — et sans ordre chronologique strict, le
  // groupement par jour se casserait en paquets repetes.
  const triees = (rows||[]).slice().sort(function(x,y){
    return String(y.date_operation||'').localeCompare(String(x.date_operation||''));
  });
  const parJour = {};
  triees.forEach(function(r){
    const j = String(r.date_operation||'').slice(0,10);
    parJour[j] = (parJour[j]||0) + 1;
  });

  const corps = [];
  let jourCourant = null;
  triees.forEach(function(row){
    const jour = String(row.date_operation||'').slice(0,10);
    if(jour !== jourCourant){
      jourCourant = jour;
      corps.push(h('div',{className:'msf-daybar'},
        h('b',null, jour ? _mpmJourCourt(jour) : '—'),
        h('span',null, parJour[jour]+' saisie'+(parJour[jour]>1?'s':''))
      ));
    }

    const isAlertAck = row.kind === 'alert_ack';
    const isStock    = row.kind === 'stock_pf' || row.kind === 'stock_mp';
    const annule     = !!Number(row.est_annule||0);
    const cycleAnnule = !annule && !!String(row.annule_motif||'').trim()
                        && (row.operation_code||'') !== '90';

    const tags = [];
    if(!annule && (row.operation_code||'') === '90')
      tags.push(h('span',{className:'msf-badge msf-badge--warn'},'Annulation'));
    else if(annule) tags.push(h('span',{className:'msf-badge msf-badge--danger'},'Annulé'));
    // Pas de badge « Alerte » : le libelle de l'operation commence deja par
    // « Alerte : » et le bord gauche accent le dit. Le badge coutait une
    // ligne de plus a une ligne qui n'est pas une saisie de production.
    if(cycleAnnule) tags.push(h('span',{className:'msf-badge msf-badge--warn'},'Cycle annulé'));
    if(row.est_manuel) tags.push(h('span',{className:'msf-badge'},'Manuel'));
    if(row.modifie_par) tags.push(h('span',{className:'msf-badge'},'Corrigé'));
    if((row.operation_code||'') === '89' && Number(row.fin_dossier) === 1)
      tags.push(h('span',{className:'msf-badge msf-badge--ok'},'Dossier clôturé'));
    if(row._fin_calage && !annule)
      tags.push(h('span',{className:'msf-badge msf-badge--warn'},
        'Fin de calage · '+(_mpmSaiDuree(row._fin_calage.minutes) || '0 min')));

    const dur = _mpmSaiDuree(row.duree_min);
    const met = _mpmSaiMetrage(row);
    let qte = (row.quantite_traitee != null && Number(row.quantite_traitee) !== 0)
      ? fN(row.quantite_traitee) : '';
    if(qte){
      const u = String(row.unite_saisie||'').toLowerCase();
      const qs = row.quantite_saisie;
      const nom = (u === 'palette' ? 'palette' : (u === 'carton' ? 'carton' : ''));
      if(nom && qs != null){
        qte += ' (' + fN(Number(qs)) + ' ' + nom + (Math.abs(Number(qs)) > 1 ? 's' : '') + ')';
      }
    }
    const com = String(row.commentaire||'').trim();
    const motif = String(row.annule_motif||'').trim();
    const cli = prodSynthCleanClient(row.client);

    corps.push(h('button',{type:'button',
      className:'mpm-sai '+_mpmSaiClasse(row),
      onClick:function(){
        if(isAlertAck){ _openAlertAckViewer(row); return; }
        if(readOnly || annule) return;
        if(isStock) openEditStockModal(row); else openEditModal(row);
      }},
      h('span',{className:'mpm-sai-h'},
        h('span',{className:'mpm-sai-heure'},
          String(row.date_operation||'').slice(11,16) || '--:--'),
        h('span',{className:'mpm-sai-op'}, row.operation || '—'),
        dur ? h('span',{className:'mpm-sai-dur'}, dur) : null
      ),
      (row.no_dossier || cli) ? h('span',{className:'mpm-sai-l'},
        row.no_dossier ? h('span',{className:'mpm-sai-dos'},'#'+row.no_dossier) : null,
        cli ? h('span',{className:'mpm-sai-cli'}, cli) : null
      ) : null,
      h('span',{className:'mpm-sai-l'},
        h('span',null, opName(row.operateur) || '—'),
        row.machine ? h('span',null, row.machine) : null,
        qte ? h('span',{className:'mpm-sai-num'}, qte) : null,
        met ? h('span',{className:'mpm-sai-num'}, met) : null
      ),
      (com || motif) ? h('span',{className:'mpm-sai-com'},
        com + (com && motif ? ' · ' : '') + (motif ? 'Motif : '+motif : '')) : null,
      tags.length ? h('span',{className:'mpm-sai-tags'}, ...tags) : null
    ));
  });

  const kids = [outils, corps.length
    ? h('div',{className:'mpm-sais'}, ...corps)
    : h('div',{className:'mpm-vide'},'Aucune saisie sur la période et les filtres actifs.')];
  if(pager) kids.push(pager);

  if(readOnly){
    kids.push(h('div',{className:'msf-sect',style:{paddingTop:'10px'}},
      h('b',null,'Lecture seule')));
  }else{
    // Ajouter : action principale, donc bouton flottant — en bas a droite,
    // la ou le pouce arrive sans changer la prise du telephone.
    kids.push(h('button',{type:'button',className:'msf-fab mpm-fab',
      'aria-label':'Ajouter une saisie',
      onClick:function(){ openAddModal(triees[0] || null); }}, iconEl('plus',24)));
  }
  return h('div',null, ...kids);
}

function renderProdPage(){
  let subPage = S.subPage || 'kpis';
  // Rôle « commercial » : pas d'accès à la vue Erreurs & Qualité
  const hideErreurs = isCommercial(S.user);
  if(hideErreurs && subPage==='erreurs'){ subPage = 'kpis'; S.subPage = 'kpis'; }
  // Gestion du polling temps réel machines
  if(subPage==='kpis'){startMachineStatusPolling();}
  else{stopMachineStatusPolling();}
  const allTabs = [
    {key:'kpis',    label:"Vue d'ensemble", icon:'wrench'},
    {key:'saisies', label:'Saisies', icon:'pencil'},
    {key:'erreurs', label:'Erreurs & Qualité', icon:'alert-triangle'},
  ];
  // Retour de prod : ouvert aux services de production — l'API filtre (ROLES_PROD).
  allTabs.push({key:'retour', label:'Retour de prod', icon:'clipboard'});
  // Points de production : un sous-onglet comme les autres. Le module se monte
  // dans le contenant que lui donne renderReunionsTab() — la coquille MyProd
  // (barre laterale, titre, sous-onglets) n'est pas dupliquee.
  allTabs.push({key:'reunions', label:'Actions', icon:'check-circle'});
  const tabs = hideErreurs ? allTabs.filter(t=>t.key!=='erreurs') : allTabs;
  const subNav = h('div',{className:'nav-tabs',role:'tablist','aria-label':'Sous-onglets Production'},
    ...tabs.map(t=>h('button',{
      type:'button',
      role:'tab',
      'aria-selected': subPage===t.key ? 'true' : 'false',
      className:'nav-tab'+(subPage===t.key?' active':''),
      onClick:async()=>{
        const auDefaut = _periodeCourante() === _periodeDefaut();
        S.subPage=t.key;
        if(auDefaut && _periodeCourante() !== _periodeDefaut()){
          _appliquerPeriodeDefaut();
          await applyF();
        }
        _syncProdHash();
        if(t.key==='kpis'){if(!S.production)await loadProd(); await loadMachineStatus(); startMachineStatusPolling();}
        else{stopMachineStatusPolling();}
        if(t.key==='saisies'&&!S.saisies)  await loadSaisies();
        if(t.key==='erreurs'&&!S.historique) await loadHist();
        if(t.key==='erreurs') await loadProdEcarts();
        if(t.key==='retour'&&!S.retourProd) await loadRetourProd();
        render();
      }
    }, iconEl(t.icon,14),' '+t.label,
       (t.key==='erreurs' && Number(S.prodEcartsCount||0) > 0)
         ? h('span',{className:'nav-tab-badge',title:'Écarts de saisie à traiter'},String(S.prodEcartsCount))
         : null))
  );
  let content;
  if(subPage==='saisies')  content = renderSaisiesWithImport();
  else if(subPage==='erreurs' && !hideErreurs) content = renderHist();
  else if(subPage==='retour') content = renderRetourProd();
  else if(subPage==='reunions') content = renderReunionsTab();
  else content = renderProdKpis();
  return h('div',null, subNav, content);
}

// ── Points de production ──────────────────────────────
// Le module s'installe lui-meme dans un contenant vide (mysifa_reunions.js) et
// garde son propre etat. MyProd reconstruit son DOM a chaque rendu : on lui
// passe le contenant du rendu courant, jamais une reference gardee d'une passe
// a l'autre — elle pointerait sur un noeud detache.
function renderReunionsTab(){
  const hote = h('div',{className:'myprod-page-reunions'});
  if(!window.MySifaReunions){
    hote.appendChild(h('div',{className:'card-empty'},
      'Module reunions non charge (mysifa_reunions.js).'));
    return hote;
  }
  requestAnimationFrame(function(){
    window.MySifaReunions.monter(hote, {
      toast: (m,t)=>{ try{ showToast(m,t); }catch(e){} },
      // Réunion ouverte, filtre du suivi : dans l'adresse (prodSyncUrl).
      surChange: ()=>{ if(!S._reunionsUrl) prodSyncUrl(); }
    });
    if(S._reunionsUrl && window.MySifaReunions.aller){
      const a=S._reunionsUrl;
      window.MySifaReunions.aller(a).then(()=>{
        if(S._reunionsUrl===a){ S._reunionsUrl=null; prodSyncUrl(); }
      });
    }
  });
  return hote;
}

// ── Rapport hebdomadaire ────────────────────────────────────────
function renderRetourProd(){
  const RP = window.MySifaRetourProd;
  const st = S.retourProd;
  if(!RP) return h('div',{className:'card-empty'},"Module de rendu non charge (mysifa_retour_prod.js).");
  if(!st)  return h('div',{className:'card-empty'},'Chargement du retour de production...');

  const lbl = {fontSize:'11px',fontWeight:'700',color:'var(--muted)',
               textTransform:'uppercase',letterSpacing:'.5px'};
  const seg = (actif)=>'rp-seg'+(actif?' actif':'');

  const messageErreur = st.erreur
    ? h('div',{className:'card',style:{padding:'14px 16px',marginBottom:'14px',
        borderColor:'var(--warn)',color:'var(--text2)',fontSize:'13px'}}, st.erreur)
    : null;

  // Detail d'un dossier : la liste laisse la place au compte-rendu, editable.
  if(st.dossier){
    const frag = h('div',{className:'card',style:{padding:'18px 20px'}});
    frag.innerHTML = st.cr && st.cr.existe
      ? RP.renderCR(st.cr,{fermer:false})
      : '<div class="rp-vide">Aucune saisie pour ce dossier.</div>';
    // Branchement AVANT insertion : h() rend un vrai noeud DOM, et le render()
    // de MyProd remplace l'arbre a chaque passe — un binding pose sur document
    // ne survivrait pas.
    if(st.cr && st.cr.existe){
      RP.brancher(st.dossier, {
        racine: frag,
        toast: (m,t)=>{ try{ showToast(m,t); }catch(e){} },
        onSaved: ()=>rpMaj({})
      });
    }
    return h('div',null,
      h('div',{style:{margin:'0 0 14px'}},
        h('button',{type:'button',className:'rp-seg',
          onClick:()=>rpMaj({dossier:null,cr:null})},'← Retour a la liste')),
      messageErreur, frag);
  }

  // Barre de l'onglet : uniquement ce qui lui est propre. La periode et les
  // machines restent celles de la barre de filtres au-dessus.
  const per = st.periode || {};
  const barre = h('div',{style:{display:'flex',gap:'10px',flexWrap:'wrap',
                                alignItems:'center',margin:'0 0 14px'}},
    h('span',{style:Object.assign({},lbl)}, per.label || 'Periode'),
    h('span',{style:{fontSize:'12px',color:'var(--muted)'}},
      'suit les filtres ci-dessus'),
    h('label',{style:Object.assign({marginLeft:'8px'},lbl)},'Feuille de'),
    h('select',{value:st.machine,className:'rp-select',
      onChange:async(e)=>{ await rpMaj({machine:e.target.value}); }},
      h('option',{value:'',selected:!st.machine},'Toutes les machines'),
      ...(st.machines||[]).map(m=>h('option',{value:m,selected:m===st.machine},m))),
    h('div',{style:{flex:'1'}}),
    h('button',{type:'button',className:seg(st.vue==='feuille'),
      onClick:()=>rpMaj({vue:'feuille'})},'Feuille atelier'),
    h('button',{type:'button',className:seg(st.vue==='liste'),
      onClick:()=>rpMaj({vue:'liste'})},'Comptes-rendus'),
    ...(st.vue==='feuille' && st.feuille
        ? [h('button',{type:'button',className:'rp-seg',onClick:rpImprimer},'Imprimer')]
        : [])
  );

  if(st.vue==='feuille'){
    const frag = h('div',{className:'card',style:{padding:'18px 20px'}});
    frag.innerHTML = st.feuille
      ? RP.renderFeuille(st.feuille, st.frise)
      : '<div class="rp-vide">Aucun dossier cloture sur cette periode.</div>';
    // Infobulle au survol et ouverture au clic : la frise sert a reperer, pas
    // seulement a regarder. Branche avant insertion — le render() de MyProd
    // remplace l'arbre a chaque passe.
    RP.brancherFrise(frag, { onClic: (d)=>rpMaj({dossier:d}) });
    // Les remontees de la feuille se valident, se corrigent et se commentent.
    // Chaque bouton porte son dossier : la feuille en melange plusieurs.
    RP.brancher(null, {
      racine: frag,
      toast: (m,t)=>{ try{ showToast(m,t); }catch(e){} },
      onSaved: ()=>rpMaj({})
    });
    return h('div',null, barre, messageErreur, frag);
  }

  // Vue liste : recherche libre (tout dossier) + dossiers clotures sur la periode.
  const rech = h('div',{className:'rp-recherche'});
  rech.innerHTML =
      "<label for=\"rp-q\">Ouvrir le compte-rendu de n'importe quel dossier</label>"
    + '<input type="search" id="rp-q" autocomplete="off" placeholder="N&deg; de dossier, client '
    + 'ou designation &mdash; meme hors periode">'
    + '<div class="rp-note" style="margin-top:7px">La liste ci-dessous ne montre que les dossiers '
    + 'clotures sur la periode filtree. La recherche atteint tous les dossiers ayant des saisies.</div>'
    + '<div id="rp-qres"></div>';
  const champQ = rech.querySelector('#rp-q');
  const boiteQ = rech.querySelector('#rp-qres');
  champQ.value = st.q || '';
  let minuteur = null;
  champQ.addEventListener('input', ()=>{
    clearTimeout(minuteur);
    const terme = champQ.value.trim();
    S.retourProd.q = terme;
    minuteur = setTimeout(async ()=>{
      if(terme.length < 2){ boiteQ.innerHTML=''; return; }
      try {
        const d = await api('/api/rapports-prod/recherche?q='+encodeURIComponent(terme));
        boiteQ.innerHTML = RP.renderRecherche((d&&d.dossiers)||[], terme);
        boiteQ.querySelectorAll('.rp-rech-item').forEach(el=>{
          el.onclick = ()=>rpMaj({dossier:el.getAttribute('data-dossier')});
        });
      } catch(e){
        boiteQ.innerHTML = '<div class="rp-note" style="margin-top:10px">'
                         + RP.escHtml((e&&e.message)||'Erreur') + '</div>';
      }
    }, 250);
  });

  const tab = h('div',{className:'card',style:{padding:'0',overflow:'hidden'}});
  tab.innerHTML = RP.renderListe(st.lignes||[]);
  tab.querySelectorAll('tr[data-dossier]').forEach(tr=>{
    tr.onclick = ()=>rpMaj({dossier:tr.getAttribute('data-dossier')});
  });
  return h('div',null, barre, messageErreur, rech, tab);
}

function formatJourLabel(j){
  if(!j)return '—';
  const m=String(j).match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if(m)return m[3]+'/'+m[2]+'/'+m[1];
  return String(j);
}
function prodSynthPeriodLabel(){
  const f=S.fv||{};
  if(f.date_from&&f.date_to)return formatJourLabel(f.date_from)+' → '+formatJourLabel(f.date_to);
  if(f.date_from)return 'Depuis le '+formatJourLabel(f.date_from);
  if(f.date_to)return 'Jusqu\'au '+formatJourLabel(f.date_to);
  return 'Période des filtres actifs';
}
function prodSynthDisplayKey(type,key){
  if(type==='operator')return opName(key)||'—';
  if(type==='day')return formatJourLabel(key);
  return String(key||'—');
}
function prodSynthFilterSessions(type,key,opts){
  opts = opts || {};
  const wantRep = !!opts.isRep;
  const rows=(S.production&&S.production.by_dossier)||[];
  const k=String(key||'').trim();
  return rows.filter(r=>{
    const rIsRep = _isRepMachine(r.machine);
    if(wantRep && !rIsRep) return false;
    if(!wantRep && rIsRep) return false;
    if(type==='dossier')return String(r.no_dossier||'').trim()===k;
    if(type==='operator')return String(r.operateur||'?').trim()===k;
    if(type==='machine')return String(r.machine||'?').trim()===k;
    if(type==='day')return String(r.jour||'').trim()===k;
    return false;
  }).sort((a,b)=>{
    const dj=String(b.jour||'').localeCompare(String(a.jour||''));
    if(dj!==0)return dj;
    return opName(a.operateur).localeCompare(opName(b.operateur),'fr');
  });
}
function prodSynthTotals(sessions){
  const t={sessions:sessions.length,etiquettes:0,metrage_m:0,calage_min:0,prod_min:0,arret_min:0};
  sessions.forEach(s=>{
    t.etiquettes+=Number(s.etiquettes||0);
    t.metrage_m+=Number(s.metrage_m||0);
    t.calage_min+=Number(s.temps_calage_min||0);
    t.prod_min+=Number(s.temps_prod_min||0);
    t.arret_min+=Number(s.temps_arret_min||0);
  });
  t.metrage_m=Math.round(t.metrage_m*10)/10;
  t.vit=vitSessions(sessions);
  return t;
}
function prodSynthCleanClient(c){
  if(!c)return '';
  const p=String(c).split(' - ');
  if(p.length===2&&/^\d+$/.test(p[0].trim()))return p[1].trim();
  return String(c).trim();
}
function closeProdSynthModal(sansAdresse){
  if(!sansAdresse && S.urlModale && S.urlModale.cle==='synthese'
     && document.querySelector('.prod-synth-modal')){
    S.urlModale=null; prodSyncUrl();
  }
  try{
    const m=document.querySelector('.prod-synth-modal');
    if(m&&m._navKeyHandler){
      document.removeEventListener('keydown',m._navKeyHandler,true);
    }
    if(m)m.remove();
  }catch(e){}
}
function openProdSynthDetail(type,keys,index,opts){
  opts = opts || {};
  const isRep = !!opts.isRep;
  const list=(keys||[]).map(k=>String(k));
  if(!list.length)return;
  let idx=Number(index);
  if(!Number.isFinite(idx)||idx<0)idx=0;
  if(idx>=list.length)idx=list.length-1;
  const key=list[idx];
  closeProdSynthModal(true);
  // Une synthèse calculée à part (équipes de repiquage, filtre propre) ne se
  // rouvre pas depuis l'adresse : elle n'y figure pas.
  S.urlModale = opts.customSessionsFn ? null : {cle:'synthese', id:type+':'+key};
  prodSyncUrl();
  const TYPE_TITLES={dossier:'Dossier',operator:'Opérateur',machine:'Machine',day:'Jour',team:'Équipe'};
  // Sessions : custom (par equipe repiquage) OU filtre standard
  let sessions;
  if(typeof opts.customSessionsFn === 'function'){
    sessions = opts.customSessionsFn(key) || [];
  }else{
    sessions = prodSynthFilterSessions(type,key,{isRep:isRep});
  }
  const tot=prodSynthTotals(sessions);
  const totCartons = sessions.reduce((s,r)=>s+Number(r.cartons||0),0);
  const total=list.length;
  const goPrev=()=>{if(total>1)openProdSynthDetail(type,list,(idx-1+total)%total,opts);};
  const goNext=()=>{if(total>1)openProdSynthDetail(type,list,(idx+1)%total,opts);};
  const overlay=h('div',{className:'add-row-modal prod-synth-modal'});
  overlay.addEventListener('click',e=>{if(e.target===overlay)closeProdSynthModal();});
  const counter=h('span',{className:'add-row-counter',title:'← → pour naviguer'},
    h('button',{type:'button',className:'add-row-nav-btn',title:'Précédent (←)',disabled:total<=1,onClick:e=>{e.stopPropagation();goPrev();}},'<'),
    h('span',null,String(idx+1)+'/'+String(total)),
    h('button',{type:'button',className:'add-row-nav-btn',title:'Suivant (→)',disabled:total<=1,onClick:e=>{e.stopPropagation();goNext();}},'>')
  );
  const displayKey = (type==='team' || isRep && type==='operator') ? String(key||'—') : prodSynthDisplayKey(type,key);
  const titleRow=h('div',{className:'prod-synth-detail-head'},
    h('div',{className:'prod-synth-detail-title-main'},
      h('span',{className:'prod-synth-detail-eyebrow'}, (isRep?'Repiquage · ':'') + (TYPE_TITLES[type]||'Synthèse')),
      h('h3',{className:'prod-synth-detail-h3'}, displayKey)
    ),
    counter
  );
  const kpi=(lbl,val)=>h('div',{className:'prod-synth-kpi'},
    h('div',{className:'lbl'},lbl),
    h('div',{className:'val'},val)
  );
  // En mode repiquage on masque toujours la colonne Dossier (demande utilisateur).
  const showDossierCol = isRep ? false : (type!=='dossier');

  let sessionRows, headerCells, colSpan;
  if(isRep){
    // Cols : Jour, Opérateur, [Dossier], Client, Désignation, Cartons, Étiquettes
    headerCells = [
      h('th',null,'Jour'),
      h('th',null,'Opérateur'),
      showDossierCol?h('th',null,'Dossier'):null,
      h('th',null,'Client'),
      h('th',null,'Désignation'),
      h('th',{style:{textAlign:'right'}},'Cartons'),
      h('th',{style:{textAlign:'right'}},'Étiquettes'),
    ];
    colSpan = showDossierCol?7:6;
    sessionRows = sessions.length ? sessions.map(s=>{
      const cli=prodSynthCleanClient(s.client);
      const des=(s.designation||'').replace(/^,\s*/,'').trim();
      return h('tr',null,
        h('td',{className:'prod-synth-detail-td-text'},formatJourLabel(s.jour)),
        h('td',{className:'prod-synth-detail-td-text'},opName(s.operateur)),
        showDossierCol?h('td',{className:'prod-synth-detail-td-mono'},s.no_dossier||'—'):null,
        h('td',{className:'prod-synth-detail-td-text'},cli||'—'),
        h('td',{className:'prod-synth-detail-td-wrap'},des||'—'),
        h('td',{className:'prod-synth-detail-td-num'},fN(s.cartons||0)),
        h('td',{className:'prod-synth-detail-td-num'},fN(s.etiquettes||0)),
      );
    }) : [h('tr',null,h('td',{colSpan:colSpan,className:'prod-synth-detail-empty'},'Aucune saisie repiquage sur la période filtrée.'))];
  } else {
    // Cols : Jour, Opérateur, Machine, [Dossier], Client, Désignation, Métrage, Calage, Prod, Arrêts, Vitesse
    // (Étiquettes retirées)
    headerCells = [
      h('th',null,'Jour'),h('th',null,'Opérateur'),h('th',null,'Machine'),
      showDossierCol?h('th',null,'Dossier'):null,
      h('th',null,'Client'),h('th',null,'Désignation'),
      h('th',{style:{textAlign:'right'}},'Métrage'),
      h('th',{style:{textAlign:'right'}},'Calage'),
      h('th',{style:{textAlign:'right'}},'Prod'),
      h('th',{style:{textAlign:'right'}},'Arrêts'),
      h('th',{style:{textAlign:'right'}},'Vitesse'),
    ];
    colSpan = showDossierCol?11:10;
    sessionRows = sessions.length ? sessions.map(s=>{
      const vit=vitEl(vitSessions([s]));
      const cli=prodSynthCleanClient(s.client);
      const des=(s.designation||'').replace(/^,\s*/,'').trim();
      return h('tr',null,
        h('td',{className:'prod-synth-detail-td-text'},formatJourLabel(s.jour)),
        h('td',{className:'prod-synth-detail-td-text'},opName(s.operateur)),
        h('td',{className:'prod-synth-detail-td-text'},s.machine||'—'),
        showDossierCol?h('td',{className:'prod-synth-detail-td-mono'},s.no_dossier||'—'):null,
        h('td',{className:'prod-synth-detail-td-text'},cli||'—'),
        h('td',{className:'prod-synth-detail-td-wrap'},des||'—'),
        h('td',{className:'prod-synth-detail-td-num'},fN(s.metrage_m||0)+' m'),
        h('td',{className:'prod-synth-detail-td-num'},fMin(s.temps_calage_min)),
        h('td',{className:'prod-synth-detail-td-num'},fMin(s.temps_prod_min)),
        h('td',{className:'prod-synth-detail-td-num'},fMin(s.temps_arret_min)),
        h('td',{className:'prod-synth-detail-td-vit'},vit)
      );
    }) : [h('tr',null,h('td',{colSpan:colSpan,className:'prod-synth-detail-empty'},'Aucune session sur la période filtrée.'))];
  }

  const isMobileSynth=window.innerWidth<=900;
  if(isMobileSynth) overlay.classList.add('prod-synth-modal--compact');
  const sessionsBlock=h('div',{className:'prod-synth-detail-sessions'},
    h('div',{className:'prod-synth-detail-section-h'},'Détail par session'),
    h('div',{className:'prod-synth-detail-table-wrap'},
      h('table',{className:'table-std prod-synth-detail-table'},
        h('thead',null,h('tr',null,...headerCells)),
        h('tbody',null,...sessionRows)
      )
    )
  );
  const kpisBlock=isRep
    ? h('div',{className:'prod-synth-kpis'},
        kpi('Sessions',String(tot.sessions)),
        kpi('Cartons',fN(totCartons)),
        kpi('Étiquettes',fN(tot.etiquettes)),
      )
    : h('div',{className:'prod-synth-kpis'},
        kpi('Sessions',String(tot.sessions)),
        kpi('Métrage',fN(tot.metrage_m)+' m'),
        kpi('Calage',fMin(tot.calage_min)),
        kpi('Production',fMin(tot.prod_min)),
        kpi('Arrêts',fMin(tot.arret_min)),
        kpi('Vitesse',vitEl(tot.vit))
      );
  const formKids=[
    h('button',{type:'button',className:'add-row-close',title:'Fermer (Échap)',onClick:e=>{e.stopPropagation();closeProdSynthModal();}},'×'),
    titleRow,
    h('div',{className:'prod-synth-sub'},prodSynthPeriodLabel(),' · ',sessions.length,' session'+(sessions.length>1?'s':'')),
    kpisBlock,
  ];
  if(isMobileSynth&&sessions.length){
    const sessLbl=sessions.length===1?'1 session':'Détail par session ('+sessions.length+')';
    formKids.push(h('button',{
      type:'button',
      className:'btn-ghost prod-synth-sessions-toggle',
      onClick:e=>{
        e.stopPropagation();
        const open=overlay.classList.toggle('prod-synth-modal--sessions-open');
        const btn=e.currentTarget;
        if(btn) btn.textContent=open?'Masquer le détail par session':sessLbl;
      },
    },sessLbl));
  }
  formKids.push(sessionsBlock);
  if(!isMobileSynth){
    formKids.push(h('div',{className:'prod-synth-detail-footer'},
      'Navigation : flèches gauche et droite — Fermer : Échap'));
  }
  const form=h('div',{className:'add-row-form prod-synth-detail-form'},...formKids);
  overlay.appendChild(form);
  const handler=(e)=>{
    if(e.key==='Escape'){e.preventDefault();closeProdSynthModal();return;}
    if(e.key==='ArrowLeft'){e.preventDefault();goPrev();return;}
    if(e.key==='ArrowRight'){e.preventDefault();goNext();}
  };
  document.addEventListener('keydown',handler,true);
  overlay._navKeyHandler=handler;
  document.getElementById('root').appendChild(overlay);
}
function makeProdSynthKeyCell(label,type,keys,index,opts){
  return h('td',{
    className:'prod-synth-key',
    title:'Voir le détail — flèches pour naviguer',
    onClick:e=>{e.stopPropagation();openProdSynthDetail(type,keys,index,opts);}
  },label);
}

// Helper : section repliable avec chevron + persistance localStorage
function _prodSectionState(key, defOpen){
  try{
    const v = localStorage.getItem('mysifa.prod.section.'+key);
    if(v === '0') return false;
    if(v === '1') return true;
  }catch(e){}
  return defOpen!==false;
}
function _prodSetSectionState(key, open){
  try{ localStorage.setItem('mysifa.prod.section.'+key, open?'1':'0'); }catch(e){}
}
// `bloc` : attributs data-bloc du widget d'accueil (voir blocs_registre.py).
function makeCollapsibleSection(titleNode, contentNode, storageKey, defaultOpen, bloc){
  const isOpen = _prodSectionState(storageKey, defaultOpen!==false);
  // `ferme` sur la section repliée : les outils de son en-tête
  // (.section-outils : filtres, Actualiser) n'ont rien à piloter, ils se masquent.
  return h('div',Object.assign({className:'prod-section-wrap'+(isOpen?'':' ferme'),style:{marginBottom:'14px'}},bloc||{}),
    h('div',{
      className:'prod-section-header',
      'data-bloc-entete':'',
      style:{display:'flex',alignItems:'center',gap:'8px',cursor:'pointer',userSelect:'none',padding:'2px 0'},
      onClick:(ev)=>{
        const root = ev.currentTarget.parentNode;
        const ct = root.querySelector('.prod-section-content');
        const cv = root.querySelector('.prod-section-chev');
        const isVisible = ct.style.display !== 'none';
        const next = !isVisible;
        ct.style.display = next ? '' : 'none';
        root.classList.toggle('ferme', !next);
        if(cv) cv.style.transform = next ? 'rotate(90deg)' : 'rotate(0deg)';
        _prodSetSectionState(storageKey, next);
      },
    },
      h('span',{
        className:'prod-section-chev',
        style:{display:'inline-block',width:'14px',textAlign:'center',color:'var(--muted)',fontSize:'11px',transition:'transform .15s',transform: isOpen?'rotate(90deg)':'rotate(0deg)'}
      },'\u25B6'),
      titleNode,
    ),
    h('div',{className:'prod-section-content','data-bloc-contenu':'',style:{display: isOpen ? '' : 'none', marginTop:'6px'}}, contentNode),
  );
}

function renderProdKpis(){
  // Portrait telephone : fil vertical de cartes, un seul axe de synthese
  // a la fois. Voir le bloc « MyProd > Production — portrait telephone ».
  if(_mpmPortrait()) return renderMpmKpis();
  const d=S.production;
  if(!d)return h('div',{className:'card-empty'},'Chargement des données de production…');
  if(d.blocked)return h('div',{className:'card'},h('div',{className:'card-blocked'},h('div',{className:'cb-icon'},iconEl('lock',32)),h('div',{className:'cb-msg'},d.message)));
  const prod = d.produit||{};
  const tt = d.temps_totaux||{};
  const parts = [];

  // ── Split rep / non-rep depuis by_dossier ────────────────────────
  const byDosAll   = d.by_dossier || d.dossier_times || [];
  const byDosRep   = byDosAll.filter(r => _isRepMachine(r.machine));
  const byDosNoRep = byDosAll.filter(r => !_isRepMachine(r.machine));
  const hasRep     = byDosRep.length > 0;
  const onlyRep    = hasRep && byDosNoRep.length === 0;

  // ── STATUT MACHINES (collapsible avec chevron) ───────────────────
  if(canViewAllProd(S.user)){
    parts.push(renderMachineStatusCards());
  }

  // ── Bandeau de la periode : qualite de saisie, quantites, temps ──
  // Trois blocs sur une ligne au lieu de trois sections pleine largeur.
  // Chaque groupe garde son nom de bloc (widgets d'accueil).
  _prodVueCss();
  const bandeau = [];
  // Le rôle « commercial » n'a pas accès à la vue Erreurs & Qualité : pas de clic vers ce détail.
  if(S.historique&&S.historique.sanity && !isCommercial(S.user)){
    bandeau.push(renderSanityCompact(S.historique.sanity));
  }
  const horsRep = hasRep && !onlyRep
    ? h('span',{className:'pv-hors'},'hors repiquage') : null;
  const tuile = (lib, val, c) => h('div',{className:'pv-tuile',style:c?('--c:'+c):null},
    h('div',{className:'pv-lib'}, c?h('i',{className:'pv-pt'}):null, lib),
    h('div',{className:'pv-val'}, val));
  if(!onlyRep){
    const prodInclArrets = (Number(tt.production_min||0) + Number(tt.arret_min||0));
    bandeau.push(h('div',{className:'pv-groupe',
        'data-bloc':'prod.ensemble.quantites',
        'data-bloc-valeur-dossiers':fN(prod.dossiers||0),
        'data-bloc-nombre-dossiers':String(prod.dossiers||0),
        'data-bloc-valeur-metrage':fN(prod.metrage_m||0)+' m',
        'data-bloc-nombre-metrage':String(prod.metrage_m||0),
        'data-bloc-valeur-vitesse':vitTxt(vitSrv(d.vitesse_m_min,d.vitesse_aberrante)),
        'data-bloc-nombre-vitesse':String(d.vitesse_aberrante?0:(d.vitesse_m_min||0))},
      h('div',{className:'pv-titre','data-bloc-entete':''},iconEl('box',11),' Quantités',horsRep),
      h('div',{className:'pv-tuiles'},
        tuile('Dossiers', fN(prod.dossiers||0)),
        tuile('Métrage', fN(prod.metrage_m||0)+' m', 'var(--accent)'),
        tuile('Vitesse', vitEl(vitSrv(d.vitesse_m_min,d.vitesse_aberrante)), 'var(--warn)'))
    ));
    bandeau.push(h('div',{className:'pv-groupe',
        'data-bloc':'prod.ensemble.temps',
        'data-bloc-valeur-calage':fMin(tt.calage_min),'data-bloc-nombre-calage':String(Math.round(Number(tt.calage_min||0))),
        'data-bloc-valeur-production':fMin(prodInclArrets),'data-bloc-nombre-production':String(Math.round(prodInclArrets)),
        'data-bloc-valeur-arrets':fMin(tt.arret_min),'data-bloc-nombre-arrets':String(Math.round(Number(tt.arret_min||0)))},
      h('div',{className:'pv-titre','data-bloc-entete':''},iconEl('clock',11),' Temps',horsRep ? horsRep.cloneNode(true) : null),
      h('div',{className:'pv-tuiles'},
        tuile('Calage', fMin(tt.calage_min), 'var(--c4)'),
        tuile('Production', fMin(prodInclArrets), 'var(--success)'),
        tuile('Arrêts', fMin(tt.arret_min), 'var(--danger)'))
    ));
  }
  if(bandeau.length) parts.push(h('div',{className:'pv-bandeau'}, ...bandeau));

  // ── SYNTHÈSE DÉTAILLÉE — sous-onglets Machines / Repiquage ───────
  const activeSubTab = _prodSynthTabGet(hasRep, onlyRep);
  // Builders pour chaque sous-onglet
  // Couleur par nature de temps, la meme que les pastilles des saisies.
  const _psTh = (lib,c) => h('th',null,h('i',{className:'ps-dot',style:'--c:'+c}),lib);
  const _psMin = (v,cls) => h('td',{style:{fontFamily:'monospace'},
    className:Math.round(Number(v||0))>0?cls:'ps-c-nul'}, fMin(v));
  const _psMetrage = (v,max) => h('td',{className:'ps-met',style:{fontFamily:'monospace'}},
    fN(v||0)+' m',
    h('span',{className:'ps-met-barre'},h('i',{style:{width:(max>0?Math.round(Number(v||0)/max*100):0)+'%'}})));
  // Ligne compacte d'une synthèse : nom, répartition du temps, vitesse et
  // métrage. Couleurs des temps = celles des saisies (calage, prod, arrêts).
  const _psLigne = (o) => {
    const cal = Number(o.cal||0), prd = Number(o.prd||0), arr = Number(o.arr||0);
    const tot = cal + prd + arr;
    const pc = v => tot > 0 ? (v / tot * 100).toFixed(1) + '%' : '0%';
    return h('button',Object.assign({type:'button',className:'ps-l'+(o.actif?' actif':''),
        title:o.title||'', onClick:o.onClick}, o.actif?{'aria-current':'true'}:{},
        o.dossier?{'data-ps-dossier':o.dossier}:{}),
      h('span',{style:{minWidth:0}},
        h('span',{className:'ps-l-nom'}, o.dossier ? h('i',{className:'ps-l-live',title:'En cours sur une machine'}) : null, o.nom),
        o.sous ? h('span',{className:'ps-l-sous'}, o.sous) : null),
      h('span',{style:{minWidth:0}},
        h('span',{className:'ps-barre'},
          h('i',{style:'--c:var(--c4);width:'+pc(cal)}),
          h('i',{style:'--c:var(--success);width:'+pc(prd)}),
          h('i',{style:'--c:var(--danger);width:'+pc(arr)})),
        h('span',{className:'ps-l-tps'}, fMin(tot) + ' · ' + (Math.round(arr) > 0 ? 'arrêts ' + fMin(arr) : 'aucun arrêt'))),
      h('span',{className:'ps-l-chif'},
        h('span',{className:'ps-l-vit'}, vitEl(o.vit)),
        h('span',{className:'ps-l-met'}, fN(o.met||0) + ' m')));
  };
  const _psCarte = (titre, compte, bloc, lignes) => {
    const c = h('div',{className:'card',
        'data-bloc':bloc, 'data-bloc-valeur-lignes':String(lignes.length)},
      h('div',{className:'card-header','data-bloc-entete':''},h('h3',null,titre),
        h('span',{style:{fontSize:'11px',color:'var(--muted)'}},compte)),
      h('div',null,...lignes));
    _psEnCoursMaj(c);
    return c;
  };

  // Fiche du dossier choisi. Par défaut : le dernier dossier terminé (il a
  // son 89) — celui en cours n'a pas encore ses chiffres définitifs.
  function buildFicheDossier(rowsAgg, defaut){
    const sel = (S.psSel && rowsAgg.some(r=>String(r.no_dossier)===S.psSel)) ? S.psSel : defaut;
    if(!sel) return null;
    const r = rowsAgg.filter(x=>String(x.no_dossier)===sel)[0] || {};
    const machines = [...new Set(byDosNoRep.filter(x=>String(x.no_dossier||'').trim()===sel)
      .map(x=>x.machine).filter(Boolean))];
    const outils = h('div',{className:'ps-fiche-actions'},
      h('a',{className:'ps-fiche-lien',href:'/prod?sous=retour&cr='+encodeURIComponent(sel),
          title:'Compte-rendu du dossier dans Retour de prod'},
        'Retour de prod', iconEl('chevron-right',12)));
    const zone = h('div');
    _psDetailCharger(sel, zone, outils);
    return h('article',{className:'card ps-fiche','aria-label':'Dossier '+sel},
      h('div',{className:'ps-fiche-tete'},
        h('div',{style:{minWidth:0}},
          h('div',null,
            h('span',{className:'ps-fiche-no'}, sel),
            sel === defaut && !S.psSel ? h('span',{className:'ps-fiche-defaut'},'Dernier dossier terminé') : null),
          h('div',{className:'ps-fiche-client'}, prodSynthCleanClient(r.client) || '—'),
          machines.length ? h('div',{className:'ps-fiche-meta'}, machines.join(' · ')) : null),
        outils),
      zone);
  }

  // Fiche d'une ligne de synthèse (opérateur, machine, jour) : mêmes cartes
  // que la fiche dossier, puis ses sessions. Un clic sur une session ouvre
  // le dossier.
  function buildFicheLigne(type, key){
    const sessions = prodSynthFilterSessions(type, key, {isRep:false});
    const tot = prodSynthTotals(sessions);
    const nbDos = new Set(sessions.map(x=>String(x.no_dossier||'').trim()).filter(Boolean)).size;
    const TITRES = {operator:'Opérateur', machine:'Machine', day:'Jour'};
    const carte = (lib, val, c) => h('div',{className:'dp-carte',style:'--c:'+c},
      h('div',{className:'dp-carte-lib'},lib), h('div',{className:'dp-carte-val'},val));
    const th = (lib, n) => h('th',{className:n?'n':null},lib);
    const lignes = sessions.slice().sort((a,b)=>String(b.jour||'').localeCompare(String(a.jour||''))).map(x=>{
      const no = String(x.no_dossier||'').trim();
      return h('tr',{className:'ps-sess',title:no?'Afficher la fiche du dossier '+no:'',
          onClick:()=>{ if(!no) return; S.psSel = no; S.psLigne = null; render(); }},
        h('td',null,formatJourLabel(x.jour)),
        type!=='operator' ? h('td',null,opName(x.operateur)) : null,
        type!=='machine' ? h('td',null,x.machine||'—') : null,
        h('td',{style:{fontWeight:'700',color:'var(--text)'}},no||'—'),
        h('td',null,prodSynthCleanClient(x.client)||'—'),
        h('td',{className:'n'},fN(x.metrage_m||0)+' m'),
        h('td',{className:'n ps-c-cal'},fMin(x.temps_calage_min)),
        h('td',{className:'n ps-c-prod'},fMin(x.temps_prod_min)),
        h('td',{className:'n ps-c-arr'},fMin(x.temps_arret_min)),
        h('td',{className:'n',style:{fontWeight:'700',color:'var(--warn)'}},vitEl(vitSessions([x]))));
    });
    return h('article',{className:'card ps-fiche','aria-label':(TITRES[type]||'')+' '+key},
      (window.MySifaDonneesProd && window.MySifaDonneesProd.css) ? h('style',null,window.MySifaDonneesProd.css) : null,
      h('div',{className:'ps-fiche-tete'},
        h('div',{style:{minWidth:0}},
          h('div',{className:'ps-fiche-meta',style:{textTransform:'uppercase',letterSpacing:'.5px',fontWeight:'700',marginTop:0}},TITRES[type]||''),
          h('div',{className:'ps-fiche-no'}, prodSynthDisplayKey(type, key)),
          h('div',{className:'ps-fiche-meta'}, nbDos+' dossier'+(nbDos>1?'s':'')+' · '+tot.sessions+' session'+(tot.sessions>1?'s':'')))),
      h('div',{className:'dp-cartes dp-3'},
        carte('Durée totale', fMin(tot.calage_min+tot.prod_min+tot.arret_min), 'var(--text2)'),
        carte('Métrage', fN(tot.metrage_m)+' m', 'var(--accent)'),
        carte('Vitesse', vitEl(tot.vit), 'var(--accent)')),
      h('div',{className:'dp-cartes dp-3'},
        carte('Calage', fMin(tot.calage_min), 'var(--c4)'),
        carte('Production', fMin(tot.prod_min), 'var(--success)'),
        carte('Arrêts', fMin(tot.arret_min), 'var(--danger)')),
      h('div',{className:'dp-titre'},'Sessions ',h('span',{className:'dp-n'},String(lignes.length))),
      h('div',{className:'dp-wrap dp-haut'},h('table',{className:'dp-t'},
        h('thead',null,h('tr',null,th('Jour'),type!=='operator'?th('Opérateur'):null,type!=='machine'?th('Machine'):null,
          th('Dossier'),th('Client'),th('Métrage',1),th('Calage',1),th('Prod',1),th('Arrêts',1),th('Vitesse',1))),
        h('tbody',null,...lignes))));
  }

  function buildMachinesPart(){
    const colonne = [];
    // Par dossier : trié par heure de fin, le plus récent en haut.
    const fin = {};
    byDosNoRep.forEach(x=>{
      const k = String(x.no_dossier||'').trim(), f = String(x.fin_ts||'');
      if(k && f > (fin[k]||'')) fin[k] = f;
    });
    const rowsAgg = _prodAggDossier(byDosNoRep)
      .sort((a,b)=>String(fin[b.no_dossier]||'').localeCompare(String(fin[a.no_dossier]||'')));
    const cles = new Set(rowsAgg.map(r=>String(r.no_dossier)));
    const termine = (d.completed_dossiers||[])
      .filter(c=>!_isRepMachine(c.machine) && cles.has(String(c.no_dossier||'').trim()))
      .sort((a,b)=>String(b.date_operation||'').localeCompare(String(a.date_operation||'')))[0];
    const defaut = termine ? String(termine.no_dossier).trim() : (rowsAgg[0] ? String(rowsAgg[0].no_dossier) : null);
    const actif = S.psLigne ? null : ((S.psSel && cles.has(S.psSel)) ? S.psSel : defaut);
    if(rowsAgg.length){
      colonne.push(_psCarte('Par dossier', rowsAgg.length+' · par heure de fin', 'prod.ensemble.par-dossier',
        rowsAgg.map(r=>{
          const no = String(r.no_dossier||'');
          return _psLigne({nom:no, dossier:no, sous:prodSynthCleanClient(r.client) || '—',
            cal:r.temps_calage_min, prd:r.temps_prod_min, arr:r.temps_arret_min, met:r.metrage_m,
            // Session par session : une saisie aberrante (compteur recopié,
            // 89 juste après le 03) donne « erreur saisie », pas 0.00 m/min.
            vit:vitSessions(byDosNoRep.filter(x=>String(x.no_dossier||'').trim()===no)),
            actif:no===actif, title:'Afficher la fiche du dossier',
            onClick:()=>{
              S.psSel = no; S.psLigne = null; render();
              // Fiche sous la colonne (écran étroit) : on l'amène à l'écran.
              const f = document.querySelector('.ps-fiche');
              if(f && f.getBoundingClientRect().top > window.innerHeight * 0.6) f.scrollIntoView({behavior:'smooth',block:'start'});
            }});
        })));
    }
    // Par opérateur / machine / jour : un clic ouvre le détail de la ligne.
    function carteAgg(titre, rows, keyLabel, st, bloc, unite){
      if(!rows||!rows.length) return null;
      if(S.psLigne && S.psLigne.type===st && !rows.some(r=>String(r.key)===S.psLigne.key)) S.psLigne = null;
      return _psCarte(titre, rows.length+' '+unite+(rows.length>1?'s':''), bloc,
        rows.map(r=>_psLigne({
          nom: keyLabel==='Opérateur' ? opName(r.key) : (keyLabel==='Jour' ? formatJourLabel(r.key) : r.key),
          sous: fN(r.dossiers||0)+' dossier'+(Number(r.dossiers)>1?'s':''),
          cal:r.calage_min, prd:r.prod_min, arr:r.arret_min, met:r.metrage_m,
          vit:vitSrv(r.vitesse_m_min, r.vitesse_aberrante),
          actif:!!(S.psLigne && S.psLigne.type===st && S.psLigne.key===String(r.key)),
          title:'Afficher le détail à côté',
          onClick:()=>{
            S.psLigne = {type:st, key:String(r.key)}; render();
            const f = document.querySelector('.ps-fiche');
            if(f && f.getBoundingClientRect().top > window.innerHeight * 0.6) f.scrollIntoView({behavior:'smooth',block:'start'});
          }})));
    }
    const byOp   = _prodAggBy(byDosNoRep, 'operateur').sort((a,b)=>(b.metrage_m||0)-(a.metrage_m||0));
    const byMach = _prodAggBy(byDosNoRep, 'machine').sort((a,b)=>(b.metrage_m||0)-(a.metrage_m||0));
    const byDay  = _prodAggBy(byDosNoRep, 'jour').sort((a,b)=>String(b.key).localeCompare(String(a.key)));
    // Poste fabrication : on ne montre pas qui a produit.
    if(canViewAllProd(S.user)) colonne.push(carteAgg('Par opérateur', byOp, 'Opérateur', 'operator', 'prod.ensemble.par-operateur', 'opérateur'));
    colonne.push(carteAgg('Par machine', byMach, 'Machine', 'machine', 'prod.ensemble.par-machine', 'machine'));
    colonne.push(carteAgg('Par jour', byDay, 'Jour', 'day', 'prod.ensemble.par-jour', 'jour'));
    const legende = h('div',{className:'ps-legende'},
      h('span',null,h('i',{className:'ps-dot',style:'--c:var(--c4)'}),'Calage'),
      h('span',null,h('i',{className:'ps-dot',style:'--c:var(--success)'}),'Production'),
      h('span',null,h('i',{className:'ps-dot',style:'--c:var(--danger)'}),'Arrêts'),
      h('span',null,'Vitesse en m/min, métrage dessous'));
    return h('div',{className:'ps-vue'},
      h('div',{className:'ps-col'}, ...colonne.filter(Boolean), legende),
      S.psLigne ? buildFicheLigne(S.psLigne.type, S.psLigne.key) : buildFicheDossier(rowsAgg, defaut));
  }

  function buildRepiquagePart(){
    if(!hasRep){
      return h('div',{style:{padding:'18px 6px',fontSize:'13px',color:'var(--muted)',fontStyle:'italic'}},
        'Pas de repiquage avec les filtres actuels.');
    }
    if(!byDosRep.length){
      return h('div',{style:{padding:'18px 6px',fontSize:'13px',color:'var(--muted)',fontStyle:'italic'}},
        'Aucune donnée repiquage pour cette période.');
    }

    // ── Hiérarchie : Dossier → Équipe → Jour ────────────────────────
    const hier = {};  // dosKey -> { no_dossier, client, total, teams:{} }
    byDosRep.forEach(r => {
      const dos = String(r.no_dossier||'').trim();
      if(!dos) return;
      const team = String(r.team_label || 'Repiquage').trim() || 'Repiquage';
      const jour = String(r.jour||'').trim();
      if(!hier[dos]){
        hier[dos] = {
          no_dossier: dos,
          client: '',
          total: {cartons:0, etiquettes:0},
          teams: {},
        };
      }
      if(!hier[dos].client && r.client) hier[dos].client = r.client;
      hier[dos].total.cartons += Number(r.cartons||0);
      hier[dos].total.etiquettes += Number(r.etiquettes||0);
      if(!hier[dos].teams[team]){
        hier[dos].teams[team] = { total:{cartons:0,etiquettes:0}, days:{} };
      }
      hier[dos].teams[team].total.cartons += Number(r.cartons||0);
      hier[dos].teams[team].total.etiquettes += Number(r.etiquettes||0);
      if(!hier[dos].teams[team].days[jour]){
        hier[dos].teams[team].days[jour] = { cartons:0, etiquettes:0 };
      }
      hier[dos].teams[team].days[jour].cartons += Number(r.cartons||0);
      hier[dos].teams[team].days[jour].etiquettes += Number(r.etiquettes||0);
    });

    // ── Ordres de tri ─────────────────────────────────────────────────
    const dossierEntries = Object.values(hier).sort((a,b)=>String(a.no_dossier).localeCompare(
      String(b.no_dossier),'fr',{numeric:true,sensitivity:'base'}));

    // ── Helpers de filtrage pour les modales (lookup par ligne cliquee) ─
    const filterByDossier = (key) => byDosRep
      .filter(s => String(s.no_dossier||'').trim() === String(key||'').trim())
      .sort((a,b)=>String(b.jour||'').localeCompare(String(a.jour||'')));
    const filterByDossierTeam = (dos, team) => byDosRep
      .filter(s => String(s.no_dossier||'').trim() === dos
        && String(s.team_label||'Repiquage').trim() === team)
      .sort((a,b)=>String(b.jour||'').localeCompare(String(a.jour||'')));
    const filterByDossierTeamDay = (dos, team, jour) => byDosRep
      .filter(s => String(s.no_dossier||'').trim() === dos
        && String(s.team_label||'Repiquage').trim() === team
        && String(s.jour||'').trim() === jour);

    // ── Cellules de ligne (indented + clickable) ──────────────────────
    function detailCell(label, level, onClick, secondary){
      // level 0 = dossier (bold, accent), 1 = team, 2 = jour (mono, muted)
      const pad = 12 + level * 22;
      const style = {paddingLeft: pad+'px', cursor: onClick ? 'pointer' : 'default'};
      if(level === 0){
        style.fontWeight = '700';
        style.color = 'var(--text)';
        style.fontSize = '13px';
      }else if(level === 1){
        style.fontWeight = '600';
        style.color = 'var(--text2)';
        style.fontSize = '12.5px';
      }else{
        style.fontFamily = 'monospace';
        style.color = 'var(--muted)';
        style.fontSize = '12px';
      }
      const props = {style};
      if(onClick){
        props.className = 'prod-synth-key';
        props.title = 'Voir le détail';
        props.onClick = (e)=>{e.stopPropagation(); onClick();};
      }
      return h('td', props,
        h('span', null, label),
        secondary ? h('span',{style:{fontWeight:'400',color:'var(--text2)',marginLeft:'8px',fontSize:'12px'}}, '— ' + secondary) : null
      );
    }
    function numCell(val, level){
      const style = {textAlign:'right', fontFamily:'monospace'};
      if(level === 0){ style.fontWeight='800'; style.color='var(--accent)'; style.fontSize='13px'; }
      else if(level === 1){ style.fontWeight='700'; style.color='var(--text2)'; style.fontSize='12.5px'; }
      else { style.color='var(--muted)'; style.fontSize='12px'; }
      return h('td',{style}, fN(val||0));
    }

    const tbodyKids = [];
    const repOpenDos = (dos) => {
      const keys = dossierEntries.map(e => e.no_dossier);
      const idx = keys.indexOf(dos);
      openProdSynthDetail('dossier', keys, Math.max(0,idx), {isRep:true, customSessionsFn:filterByDossier});
    };
    const repOpenTeam = (dos, team) => {
      // Modal centree sur ce dossier+team
      openProdSynthDetail('team', [team], 0, {
        isRep:true,
        customSessionsFn: (k) => filterByDossierTeam(dos, k),
      });
    };
    const repOpenDay = (dos, team, jour) => {
      openProdSynthDetail('day', [jour], 0, {
        isRep:true,
        customSessionsFn: (k) => filterByDossierTeamDay(dos, team, k),
      });
    };

    dossierEntries.forEach((dosEntry, dosIdx) => {
      const dosLabel = dosEntry.no_dossier;
      const cli = prodSynthCleanClient(dosEntry.client) || '';
      // Ligne dossier — separateur fort en haut
      tbodyKids.push(h('tr',{className:'rep-hier-dossier', style:{borderTop:(dosIdx>0?'2px solid var(--border)':'none'), background:'var(--accent-bg)'}},
        detailCell(dosLabel, 0, () => repOpenDos(dosLabel), cli),
        numCell(dosEntry.total.cartons, 0),
        numCell(dosEntry.total.etiquettes, 0),
      ));
      // Equipes ordonnees (border-top entre 2 equipes d'un meme dossier)
      const teamEntries = Object.entries(dosEntry.teams).sort((a,b)=>a[0].localeCompare(b[0],'fr'));
      teamEntries.forEach(([teamLabel, teamData], teamIdx) => {
        const teamSep = teamIdx > 0 ? '1px solid var(--border)' : 'none';
        const teamCell = detailCell(teamLabel, 1, () => repOpenTeam(dosLabel, teamLabel));
        teamCell.style.borderTop = teamSep;
        const teamCartonsCell = numCell(teamData.total.cartons, 1);
        teamCartonsCell.style.borderTop = teamSep;
        const teamEtiqCell = numCell(teamData.total.etiquettes, 1);
        teamEtiqCell.style.borderTop = teamSep;
        tbodyKids.push(h('tr',{
          className:'rep-hier-team',
          'data-team': teamLabel,
          onmouseenter: () => _repHighlightTeam(teamLabel, true),
          onmouseleave: () => _repHighlightTeam(teamLabel, false),
          style:{transition:'background 120ms'},
        },
          teamCell, teamCartonsCell, teamEtiqCell,
        ));
        // Jours ordonnes desc
        const dayEntries = Object.entries(teamData.days).sort((a,b)=>String(b[0]).localeCompare(String(a[0])));
        dayEntries.forEach(([jour, dayData]) => {
          const dayKey = teamLabel + '|' + jour;
          tbodyKids.push(h('tr',{
            className:'rep-hier-day',
            'data-team-jour': dayKey,
            onmouseenter: () => _repHighlightDay(dayKey, true),
            onmouseleave: () => _repHighlightDay(dayKey, false),
            style:{transition:'background 120ms,color 120ms'},
          },
            detailCell(formatJourLabel(jour), 2, () => repOpenDay(dosLabel, teamLabel, jour)),
            numCell(dayData.cartons, 2),
            numCell(dayData.etiquettes, 2),
          ));
        });
      });
    });

    // Total general
    const grandTot = dossierEntries.reduce((acc,d) => ({
      cartons: acc.cartons + Number(d.total.cartons||0),
      etiquettes: acc.etiquettes + Number(d.total.etiquettes||0),
    }), {cartons:0, etiquettes:0});

    // ── Cartons par jour x dossier (pour le graphe) ──────────────────
    const byDayDosMap = {};
    byDosRep.forEach(r => {
      const j = String(r.jour||'').trim(); if(!j) return;
      const d = String(r.no_dossier||'').trim(); if(!d) return;
      if(!byDayDosMap[j]) byDayDosMap[j] = {};
      byDayDosMap[j][d] = (byDayDosMap[j][d]||0) + Number(r.cartons||0);
    });
    const allDossierKeys = dossierEntries.map(e => e.no_dossier);
    const allJours = Object.keys(byDayDosMap).sort();

    // Set de chips actives — reset auto si le scope (liste des dossiers) change
    const activeKey = allDossierKeys.join('|');
    if(!(window._repChartActive instanceof Set) || window._repChartActiveScope !== activeKey){
      window._repChartActive = new Set(allDossierKeys);
      window._repChartActiveScope = activeKey;
    }
    const activeSet = window._repChartActive;

    function buildChartSide(){
      // Palette : couleurs cohérentes avec le thème
      const palette = ['#22d3ee','#fbbf24','#a78bfa','#f472b6','#34d399','#f87171','#60a5fa','#fb923c','#ec4899','#14b8a6'];
      const dosColors = {};
      allDossierKeys.forEach((k,i) => { dosColors[k] = palette[i % palette.length]; });

      // ── Chips toggleables ──
      const chipsContainer = h('div',{style:{display:'flex',flexWrap:'wrap',gap:'6px',marginBottom:'14px',alignItems:'center'}});
      allDossierKeys.forEach(dosKey => {
        const isActive = activeSet.has(dosKey);
        const dosEntry = hier[dosKey];
        const cli = prodSynthCleanClient(dosEntry.client || '');
        const lbl = dosKey + (cli ? ' — ' + cli : '');
        const chip = h('button',{
          type:'button',
          title: 'Cliquer pour ' + (isActive?'masquer':'afficher'),
          style:{
            padding:'4px 10px',fontSize:'11px',fontWeight:'600',borderRadius:'14px',
            border:'1px solid ' + (isActive ? dosColors[dosKey] : 'var(--border)'),
            background: isActive ? (dosColors[dosKey] + '22') : 'transparent',
            color: isActive ? dosColors[dosKey] : 'var(--muted)',
            cursor:'pointer',fontFamily:'inherit',whiteSpace:'nowrap',
            opacity: isActive ? 1 : 0.7,
          },
          onClick:(e)=>{
            e.stopPropagation();
            if(activeSet.has(dosKey)) activeSet.delete(dosKey); else activeSet.add(dosKey);
            render();
          },
        });
        chip.innerHTML = '<span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:' + (isActive?dosColors[dosKey]:'var(--muted)') + ';margin-right:6px;vertical-align:middle"></span>' + escHtml(lbl);
        chipsContainer.appendChild(chip);
      });
      chipsContainer.appendChild(h('span',{style:{flex:'1'}}));
      chipsContainer.appendChild(h('button',{
        type:'button',
        style:{padding:'4px 8px',fontSize:'10px',border:'1px solid var(--border)',background:'transparent',color:'var(--text2)',cursor:'pointer',borderRadius:'6px',fontFamily:'inherit'},
        onClick:(e)=>{e.stopPropagation(); window._repChartActive = new Set(allDossierKeys); render();},
      },'Tout'));
      chipsContainer.appendChild(h('button',{
        type:'button',
        style:{padding:'4px 8px',fontSize:'10px',border:'1px solid var(--border)',background:'transparent',color:'var(--text2)',cursor:'pointer',borderRadius:'6px',fontFamily:'inherit',marginLeft:'4px'},
        onClick:(e)=>{e.stopPropagation(); window._repChartActive = new Set(); render();},
      },'Aucun'));

      // ── États vides ──
      const wrap = h('div',null);
      wrap.appendChild(chipsContainer);
      if(!allJours.length){
        const empty = h('div',{style:{padding:'40px 20px',textAlign:'center',color:'var(--muted)',fontSize:'12px',fontStyle:'italic',background:'var(--bg)',borderRadius:'8px',border:'1px dashed var(--border)'}});
        empty.textContent = 'Aucune donnée pour le graphique.';
        wrap.appendChild(empty);
        return wrap;
      }
      if(activeSet.size === 0){
        const empty = h('div',{style:{padding:'40px 20px',textAlign:'center',color:'var(--muted)',fontSize:'12px',fontStyle:'italic',background:'var(--bg)',borderRadius:'8px',border:'1px dashed var(--border)'}});
        empty.textContent = 'Sélectionne au moins un dossier pour voir le graphique.';
        wrap.appendChild(empty);
        return wrap;
      }

      // ── Line chart : 1 ligne par équipe, X = jours, Y = cartons ──
      // Filtre par chips dossier : ne compte que les dossiers actifs.
      const teamSet = new Set();
      const byTeamDayMap = {};  // team -> { jour -> cartons }
      byDosRep.forEach(r => {
        const dos = String(r.no_dossier||'').trim();
        if(!activeSet.has(dos)) return;
        const team = (String(r.team_label || 'Repiquage').trim()) || 'Repiquage';
        const jour = String(r.jour||'').trim();
        if(!jour) return;
        teamSet.add(team);
        if(!byTeamDayMap[team]) byTeamDayMap[team] = {};
        byTeamDayMap[team][jour] = (byTeamDayMap[team][jour]||0) + Number(r.cartons||0);
      });
      const teamArr = Array.from(teamSet).sort((a,b)=>a.localeCompare(b,'fr'));
      // Jours actifs : ceux ou au moins une equipe a une saisie
      const activeJours = allJours.filter(j => teamArr.some(t => byTeamDayMap[t] && byTeamDayMap[t][j] != null));
      if(!teamArr.length || !activeJours.length){
        const empty = h('div',{style:{padding:'40px 20px',textAlign:'center',color:'var(--muted)',fontSize:'12px',fontStyle:'italic',background:'var(--bg)',borderRadius:'8px',border:'1px dashed var(--border)'}});
        empty.textContent = 'Aucune équipe à afficher pour les dossiers sélectionnés.';
        wrap.appendChild(empty);
        return wrap;
      }

      // Couleurs par equipe (palette stable)
      const teamPalette = ['#22d3ee','#fbbf24','#a78bfa','#f472b6','#34d399','#f87171','#60a5fa','#fb923c','#ec4899','#14b8a6'];
      const teamColors = {};
      teamArr.forEach((t,i) => { teamColors[t] = teamPalette[i % teamPalette.length]; });

      // Max Y
      let maxVal = 0;
      teamArr.forEach(t => activeJours.forEach(j => {
        const v = (byTeamDayMap[t] && byTeamDayMap[t][j]) || 0;
        if(v > maxVal) maxVal = v;
      }));
      function niceRound(v){
        if(v <= 0) return 10;
        const pow = Math.pow(10, Math.floor(Math.log10(v)));
        const norm = v / pow;
        let nice;
        if(norm <= 1) nice = 1;
        else if(norm <= 2) nice = 2;
        else if(norm <= 5) nice = 5;
        else nice = 10;
        return nice * pow;
      }
      const niceMax = niceRound(Math.max(1, maxVal));

      // SVG
      const W = 600, H = 240;
      const mL = 44, mR = 12, mT = 18, mB = 46;
      const innerW = W - mL - mR;
      const innerH = H - mT - mB;
      const n = activeJours.length;
      // Position X : centre des "slots"
      const xAt = (idx) => n === 1 ? mL + innerW/2 : mL + idx * (innerW / (n-1));
      const yAt = (v) => mT + innerH - (v/niceMax)*innerH;
      const yTicks = [0, niceMax/4, niceMax/2, niceMax*3/4, niceMax];

      let svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:240px;display:block;font-family:inherit" preserveAspectRatio="xMidYMid meet">';
      // Grille Y
      yTicks.forEach(t => {
        const y = yAt(t);
        svg += '<line x1="' + mL + '" x2="' + (W-mR) + '" y1="' + y + '" y2="' + y + '" stroke="var(--border)" stroke-width="1" stroke-dasharray="2,3" opacity="0.6"/>';
        svg += '<text x="' + (mL-6) + '" y="' + (y+3) + '" text-anchor="end" font-size="9" fill="var(--muted)">' + escHtml(fN(Math.round(t))) + '</text>';
      });
      svg += '<line x1="' + mL + '" x2="' + (W-mR) + '" y1="' + (mT+innerH) + '" y2="' + (mT+innerH) + '" stroke="var(--border)" stroke-width="1.5"/>';

      // X labels
      activeJours.forEach((j, i) => {
        const x = xAt(i);
        const lbl = formatJourLabel(j);
        const lblShort = lbl.length > 5 ? lbl.slice(0,5) : lbl;
        svg += '<text x="' + x + '" y="' + (H-mB+16) + '" text-anchor="middle" font-size="10" fill="var(--text2)">' + escHtml(lblShort) + '</text>';
      });

      // Une polyline par equipe (avec classes + data-attrs pour l'interactivite)
      teamArr.forEach(team => {
        const pts = [];
        activeJours.forEach((j, i) => {
          const raw = (byTeamDayMap[team] && byTeamDayMap[team][j]);
          if(raw == null) return;
          pts.push({x:xAt(i), y:yAt(raw), v:raw, j});
        });
        if(!pts.length) return;
        const teamAttr = escHtml(team);
        if(pts.length > 1){
          const polyD = pts.map(p => p.x.toFixed(2)+','+p.y.toFixed(2)).join(' ');
          svg += '<polyline class="rep-chart-line" data-team="' + teamAttr + '" points="' + polyD + '" fill="none" stroke="' + teamColors[team] + '" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" opacity="0.95" style="pointer-events:none"/>';
        }
        pts.forEach(p => {
          const tt = formatJourLabel(p.j) + ' — ' + team + ' : ' + fN(p.v) + ' cartons';
          const dayKey = team + '|' + p.j;
          svg += '<circle class="rep-chart-point" data-team="' + teamAttr + '" data-team-jour="' + escHtml(dayKey) + '" cx="' + p.x.toFixed(2) + '" cy="' + p.y.toFixed(2) + '" r="3.5" fill="' + teamColors[team] + '" stroke="var(--card)" stroke-width="1.5" style="cursor:pointer;transition:r 120ms,stroke-width 120ms"><title>' + escHtml(tt) + '</title></circle>';
        });
      });
      svg += '</svg>';

      // Fond transparent : le card parent fournit deja le conteneur.
      const chartBox = h('div',{style:{padding:'8px 4px 4px',borderRadius:'8px'}});
      chartBox.innerHTML = svg;
      // Delegation : hover d'un point chart -> highlight ligne table correspondante
      chartBox.addEventListener('mouseover', (e) => {
        const t = e.target;
        if(t && t.classList && t.classList.contains('rep-chart-point')){
          const key = t.getAttribute('data-team-jour');
          if(key) _repHighlightDay(key, true);
        }
      });
      chartBox.addEventListener('mouseout', (e) => {
        const t = e.target;
        if(t && t.classList && t.classList.contains('rep-chart-point')){
          const key = t.getAttribute('data-team-jour');
          if(key) _repHighlightDay(key, false);
        }
      });
      wrap.appendChild(chartBox);

      // Légende équipes (sous le graphe)
      const legend = h('div',{style:{display:'flex',flexWrap:'wrap',gap:'10px',justifyContent:'center',marginTop:'8px',fontSize:'11px'}});
      teamArr.forEach(team => {
        const item = h('span',{style:{display:'inline-flex',alignItems:'center',gap:'5px',color:'var(--text2)'}});
        item.innerHTML = '<span style="display:inline-block;width:10px;height:2px;background:' + teamColors[team] + ';border-radius:1px"></span> <span>' + escHtml(team) + '</span>';
        legend.appendChild(item);
      });
      wrap.appendChild(legend);

      return wrap;
    }

    // ── Layout : 2 cards séparées côte à côte (table | chart) ──
    const tableCard = h('div',{className:'card',style:{flex:'1 1 calc(50% - 8px)',minWidth:'320px'}},
      h('div',{className:'card-header'},
        h('h3',null,'Repiquage — synthèse détaillée'),
        h('span',{style:{fontSize:'11px',color:'var(--muted)'}},
          'Total : ', h('strong',{style:{color:'var(--accent)',fontFamily:'monospace'}}, fN(grandTot.cartons)+' cartons'),
          ' · ',
          h('strong',{style:{color:'var(--accent)',fontFamily:'monospace'}}, fN(grandTot.etiquettes)+' étiquettes'),
          ' · ',
          dossierEntries.length+' dossier'+(dossierEntries.length>1?'s':'')
        )
      ),
      h('div',{style:{overflowX:'auto'}},
        h('table',{className:'rep-synth-table',style:{width:'100%',borderCollapse:'collapse',fontSize:'12px'}},
          h('thead',null,h('tr',null,
            h('th',{style:{textAlign:'left',paddingLeft:'12px'}},'Détail'),
            h('th',{style:{textAlign:'right',paddingRight:'10px'}},'Cartons'),
            h('th',{style:{textAlign:'right',paddingRight:'10px'}},'Étiquettes')
          )),
          h('tbody',null,...tbodyKids)
        )
      )
    );
    const chartCard = h('div',{className:'card',style:{flex:'1 1 calc(50% - 8px)',minWidth:'320px'}},
      h('div',{className:'card-header'},
        h('h3',null,'Cartons par jour et par équipe'),
        h('span',{style:{fontSize:'11px',color:'var(--muted)'}},
          activeSet.size + ' / ' + allDossierKeys.length + ' dossier' + (allDossierKeys.length>1?'s':'') + ' actif' + (activeSet.size>1?'s':'')
        )
      ),
      h('div',{style:{padding:'4px 4px 8px'}}, buildChartSide())
    );
    return h('div',{style:{display:'flex',gap:'16px',flexWrap:'wrap',alignItems:'flex-start'}},
      tableCard,
      chartCard
    );
  }

  // Barre de sous-onglets [Machines] [Repiquage]
  const tabBtn = (key, label, disabled) => h('button',{
    type:'button',
    className: 'synth-subtab' + (activeSubTab===key?' active':'') + (disabled?' disabled':''),
    disabled: !!disabled,
    title: disabled ? 'Pas de repiquage avec les filtres actuels' : '',
    style: {
      padding:'6px 14px', background:'transparent',
      border:'1px solid var(--border)', borderRadius:'8px',
      color: disabled ? 'var(--muted)' : (activeSubTab===key ? 'var(--accent)' : 'var(--text2)'),
      fontWeight: activeSubTab===key ? 700 : 500,
      cursor: disabled ? 'not-allowed' : 'pointer',
      opacity: disabled ? 0.55 : 1,
      fontSize:'12px',
      background: activeSubTab===key && !disabled ? 'var(--accent-bg)' : 'transparent',
      borderColor: activeSubTab===key && !disabled ? 'var(--accent)' : 'var(--border)',
    },
    onClick: disabled ? null : (e)=>{
      e.stopPropagation();
      _prodSynthTabSet(key);
      render();
    },
  }, label);

  const subTabsBar = h('div',{style:{display:'flex',gap:'8px',marginBottom:'10px',alignItems:'center'}},
    tabBtn('machines','Machines',false),
    tabBtn('repiquage','Repiquage', !hasRep),
  );

  const synthContent = activeSubTab === 'repiquage' ? buildRepiquagePart() : buildMachinesPart();

  parts.push(makeCollapsibleSection(
    h('span',{className:'section-title',style:{margin:0,padding:0,border:'none'}},iconEl('layers',13),' Synthèse détaillée'),
    h('div',null, subTabsBar, synthContent),
    'synthese'
  ));

  return h('div',null,...parts);
}

  // ── 11. Auth (checkAuth / doLogin / doLogout) ──────────────────────
  async function checkAuth(){
    const epoch = authEpoch;
    const user = await api('/api/auth/me');
    if(epoch !== authEpoch) return;
    if(user){
      S.user = user;
      try{ if(window.MySifaTheme) MySifaTheme.mergeFromUser(user); }catch(e){}
      S.app = 'prod';
      // Compta/logistique : redirection /prod -> /planning (cohérent monolithe).
      if(isComptaPlanning(S.user)){ window.location.href = '/planning'; return; }
      // Support : redirection post-login (?next=/xxx)
      try{
        const sp = new URLSearchParams(window.location.search || '');
        const nxt = (sp.get('next') || '').trim();
        if(nxt && nxt.startsWith('/') && nxt !== '/prod'){
          window.location.href = nxt;
          return;
        }
      }catch(e){}
      // ?page=xxx : redirige hors-MyProd vers les routes dédiées, ou applique
      // la sous-page MyProd si autorisée.
      try{
        const sp = new URLSearchParams(window.location.search || '');
        const p = (sp.get('page') || '').trim();
        if(p === 'users'){ window.location.href = '/settings'; return; }
        if(p === 'matiere_prix'){ window.location.href = '/pricing'; return; }
        if(p === 'profil'){ window.location.href = '/profil'; return; }
      }catch(e){}
      try{ prodLireUrl(false); }catch(e){}
      // Charger les données initiales pour la sous-page courante (étape 2g).
      try{ startAlertsBadgePolling(); }catch(e){}
      try{
        await loadFilters();
        if(S.page === 'production'){
          // Arrivée directe sur #saisies (rafraîchissement, lien) : sans ce
          // chargement l'onglet restait bloqué sur « Chargement... ».
          if(S.subPage === 'saisies') await loadSaisies();
          else{
            await loadProd();
            await loadHist();
            await loadMachineStatus();
          }
          // Arrivée par l'adresse sur Retour de prod (?sous=retour&cr=…).
          if(S.subPage === 'retour') await loadRetourProd();
        }else if(S.page === 'dossiers'){
          await loadDos();
        }else if(S.page === 'suivi'){
          await loadDos();
          await loadDevis();
        }else if(S.page === 'rentabilite'){
          await loadDevis();
          await loadRentPlanning();
          // Arrivée directe (rafraîchissement, lien, notification) : sans les
          // liaisons, compteurs en « … » et frise toute blanche — comme si
          // tout était détaché. Même séquence que la navigation (nav()).
          await loadRentLinks();
          rentRapprochementAuto();
        }else if(S.page === 'historique'){
          await loadHist();
        }else if(S.page === 'saisies'){
          await loadSaisies();
        }else if(S.page === 'import'){
          await loadImports();
        }else if(S.page === 'traceabilite'){
          await loadTracabilite();
          if(S._tracDossierUrl){ const r=S._tracDossierUrl; S._tracDossierUrl=null; await loadTracabiliteDossier(r); }
        }else if(S.page === 'of' && canAccessOfTab()){
          await loadOfImports();
          if(S.ofSubTab === 'pending' || S.ofSubTab === 'sansof') await Promise.all([loadDossiersSansOf(),loadPendingOfMappings()]);
        }else if(S.page === 'fiches' && canAccessOfTab()){
          // Arrivee directe par /prod?page=fiches (lien de la barre laterale
          // du Planning) : sans ce chargement la page s'ouvre vide.
          if(S.fichesSubTab === 'orphelines') await loadFichesOrphelines();
          else await loadFiches();
        }
        // Badge "Mappings OF à valider" dans la sidebar
        try{ if(canAccessOfTab()) loadPendingOfCount(); }catch(e){}
        try{ loadDevisATraiterCount(); }catch(e){}
        // Fenêtre de détail demandée par l'adresse (?devis=, ?of=…).
        try{ render(); prodAppliquerModaleUrl(); }catch(e){}
        try{ loadProdEcartsCount(); }catch(e){}
      }catch(e){
        console.warn('[mysifa_prod_core] checkAuth load erreur:', e && e.message);
      }
      try{ initProdGuides(S.user && S.user.role).then(function(){ try{ MySifaGuides.autoOpenChain(['myprod-overview','myprod-production']); }catch(e){} }); }catch(e){}
    }else{
      S.user = null;
      S.app = 'login';
    }
    render();
  }

// Studio Kernse : compte les connexions réussies (événement seul : ni page vue, ni donnée personnelle).
function kernseConnexion(){try{if(window.kernse)return window.kernse.track('connexion');var s=document.createElement('script');s.src='https://www.kernse.fr/k.js';s.defer=true;s.dataset.app='mysifa';s.dataset.badge='off';s.dataset.view='off';s.onload=function(){window.kernse&&window.kernse.track('connexion')};document.head.appendChild(s);}catch(e){}}
  async function doLogin(email, password){
    if(S.loginSubmitting) return;
    S.loginError = null;
    S.loginSubmitting = true;
    render();
    try{
      const r = await api('/api/auth/login', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({email, password}),
      });
      if(!r || !r.user){
        S.loginSubmitting = false;
        if(r && !r.user) S.loginError = 'Réponse serveur invalide';
        render();
        return;
      }
      authEpoch++;
      kernseConnexion();
      // Profil complet via /me (login partial reply)
      try{
        const me = await api('/api/auth/me');
        S.user = me || r.user;
      }catch(e){
        S.user = r.user;
      }
      S.app = 'prod';
      // Compta/logistique : redirection vers /planning
      if(isComptaPlanning(S.user)){ window.location.href = '/planning'; return; }
      // Support ?next=/xxx
      try{
        const sp = new URLSearchParams(window.location.search || '');
        const nxt = (sp.get('next') || '').trim();
        if(nxt && nxt.startsWith('/') && nxt !== '/prod'){
          window.location.href = nxt;
          return;
        }
      }catch(e){}
      // ?page=xxx
      try{
        const sp = new URLSearchParams(window.location.search || '');
        const p = (sp.get('page') || '').trim();
        if(p === 'users'){ window.location.href = '/settings'; return; }
        if(p === 'matiere_prix'){ window.location.href = '/pricing'; return; }
        if(p === 'profil'){ window.location.href = '/profil'; return; }
      }catch(e){}
      try{ prodLireUrl(false); }catch(e){}
      S.loginError = null;
      S.loginSubmitting = false;
      render();
      try{ startAlertsBadgePolling(); }catch(e){}
      try{
        await loadFilters();
        if(S.page === 'production'){
          // Arrivée directe sur #saisies (rafraîchissement, lien) : sans ce
          // chargement l'onglet restait bloqué sur « Chargement... ».
          if(S.subPage === 'saisies') await loadSaisies();
          else{
            await loadProd();
            await loadHist();
            await loadMachineStatus();
          }
          // Arrivée par l'adresse sur Retour de prod (?sous=retour&cr=…).
          if(S.subPage === 'retour') await loadRetourProd();
        }else if(S.page === 'dossiers'){
          await loadDos();
        }else if(S.page === 'suivi'){
          await loadDos();
          await loadDevis();
        }else if(S.page === 'rentabilite'){
          await loadDevis();
          await loadRentPlanning();
          // Arrivée directe (rafraîchissement, lien, notification) : sans les
          // liaisons, compteurs en « … » et frise toute blanche — comme si
          // tout était détaché. Même séquence que la navigation (nav()).
          await loadRentLinks();
          rentRapprochementAuto();
        }else if(S.page === 'historique'){
          await loadHist();
        }else if(S.page === 'saisies'){
          await loadSaisies();
        }else if(S.page === 'import'){
          await loadImports();
        }else if(S.page === 'traceabilite'){
          await loadTracabilite();
          if(S._tracDossierUrl){ const r=S._tracDossierUrl; S._tracDossierUrl=null; await loadTracabiliteDossier(r); }
        }else if(S.page === 'of' && canAccessOfTab()){
          await loadOfImports();
          if(S.ofSubTab === 'pending' || S.ofSubTab === 'sansof') await Promise.all([loadDossiersSansOf(),loadPendingOfMappings()]);
        }else if(S.page === 'fiches' && canAccessOfTab()){
          // Arrivee directe par /prod?page=fiches (lien de la barre laterale
          // du Planning) : sans ce chargement la page s'ouvre vide.
          if(S.fichesSubTab === 'orphelines') await loadFichesOrphelines();
          else await loadFiches();
        }
        // Badge "Mappings OF à valider" dans la sidebar
        try{ if(canAccessOfTab()) loadPendingOfCount(); }catch(e){}
        try{ loadDevisATraiterCount(); }catch(e){}
        // Fenêtre de détail demandée par l'adresse (?devis=, ?of=…).
        try{ render(); prodAppliquerModaleUrl(); }catch(e){}
        try{ loadProdEcartsCount(); }catch(e){}
        render();
      }catch(e){
        console.warn('[mysifa_prod_core] doLogin load erreur:', e && e.message);
      }
    }catch(e){
      S.loginError = e.message || 'Erreur de connexion';
      S.loginSubmitting = false;
      render();
    }
  }

  async function doLogout(){
    authEpoch++;
    await api('/api/auth/logout', {method: 'POST'});
    S.user = null;
    S.app = 'login';
    S.historique = null;
    S.production = null;
    S.traceabilite = null;
    S.machineStatus = null;
    S.loginSubmitting = false;
    S.loginError = null;
    render();
  }

  // ── 12. nav() — déclencheur de chargement par sous-page ────────────
  // Appelé par renderSidebar quand l'utilisateur change d'onglet. Charge
  // les données nécessaires à la nouvelle page puis re-render.
  async function nav(){
    try{
      if(S.page === 'production'){
        if(S.subPage === 'kpis' || !S.subPage){
          await loadProd();
          if(!S.historique) await loadHist();
          await loadMachineStatus();
        }else if(S.subPage === 'saisies'){
          await loadSaisies();
        }else if(S.subPage === 'erreurs'){
          await loadHist();
          await loadProdEcarts();
        }else if(S.subPage === 'retour'){
          await loadRetourProd();
        }
      }
      // Sous-pages "héritées" (compat ?page=xxx)
      else if(S.page === 'historique'){
        await loadHist();
      }else if(S.page === 'saisies'){
        await loadSaisies();
      }else if(S.page === 'import'){
        await loadImports();
      }else if(S.page === 'dossiers'){
        await loadDos();
      }else if(S.page === 'suivi'){
        await loadDos();
        await loadDevis();
      }else if(S.page === 'rentabilite'){
        await loadDevis();
        await loadRentPlanning();
        // Les liaisons de TOUTES les entrees, pas seulement des douze
        // affichees : sans elles, ni compteur ni filtre « a lier ».
        await loadRentLinks();
        rentRapprochementAuto();
      }else if(S.page === 'traceabilite'){
        S.traceabilite = null;
        S.traceabiliteDossier = undefined;
        S.tracShowAttente = false;
        await loadTracabilite();
        if(S._tracDossierUrl){ const r=S._tracDossierUrl; S._tracDossierUrl=null; await loadTracabiliteDossier(r); }
      }else if(S.page === 'fiches' && canAccessOfTab()){
        if(S.fichesSubTab === 'orphelines') await loadFichesOrphelines();
        else await loadFiches();
      }else if(S.page === 'of' && canAccessOfTab()){
        await loadOfImports();
        if(S.ofSubTab === 'fiche') await loadFiches();
        else if(['sansof','sans_of','pending','mappings'].indexOf(S.ofSubTab)>=0) await Promise.all([loadDossiersSansOf(),loadPendingOfMappings()]);
      }
    }catch(e){
      console.warn('[mysifa_prod_core] nav() erreur:', e && e.message);
    }
    render();
    try{ prodMaybeAutoOpenGuide(); }catch(e){}
  }

  // ── 13. renderLogin / renderSidebar ────────────────────────────────
  // Repris littéralement de app/web/html.py (lignes 7169-7263).
  function renderLogin(){
    const errEl = h('div', {
      className: 'login-error' + (S.loginError ? ' show' : ''),
      id: 'login-error',
    }, S.loginError || '');
    const emailI = h('input', {
      type: 'text', id: 'login-email', name: 'email',
      autocomplete: 'username', placeholder: 'identifiant ou email',
    });
    const pwdI = h('input', {
      type: 'password', id: 'login-password', name: 'password',
      autocomplete: 'current-password', placeholder: '\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022',
    });
    const submit = e => {
      e.preventDefault();
      if(S.loginSubmitting) return;
      doLogin(emailI.value, pwdI.value);
    };
    return h('div', {className: 'login-page'},
      h('div', {className: 'login-box'},
        h('div', {className: 'login-logo'},
          h('div', {className: 'brand'}, 'My', h('span', null, 'Sifa')),
          h('div', {className: 'tagline'}, 'Portail interne \u2014 Production, stocks et outils m\u00e9tier')
        ),
        h('div', {className: 'login-card'},
          h('h2', null, 'Connexion'),
          h('p', null, 'Acc\u00e8s r\u00e9serv\u00e9 au personnel SIFA'),
          errEl,
          h('form', {onSubmit: submit},
            h('div', {className: 'field'}, h('label', {'for': 'login-email'}, 'Identifiant ou email'), emailI),
            h('div', {className: 'field'}, h('label', {'for': 'login-password'}, 'Mot de passe'), pwdI),
            h('button', {
              type: 'submit', className: 'login-btn',
              disabled: !!S.loginSubmitting,
            }, S.loginSubmitting ? 'Connexion\u2026' : 'Se connecter')
          )
        ),
        h('div', {className: 'login-footer'}, '\u00a9 SIFA \u2014 MySifa ' + (window.__APP_VERSION__ || ''))
      )
    );
  }

  // Intitule de section de la barre laterale. Reprise fidele de MyStock :
  // meme classe CSS, meme chevron, meme repli au clic. L'etat de repli vit
  // dans S.navCollapsed et survit aux rendus, pas aux rechargements — c'est
  // le comportement de MyStock, et deux applications qui se replient
  // differemment se remarquent tout de suite.
  function renderSidebarSection(label){
    if(!S.navCollapsed) S.navCollapsed = new Set();
    const replie = S.navCollapsed.has(label);
    const el = document.createElement('div');
    // msb-section : format de titre commun a toutes les applis (v3.3.0).
    el.className = 'nav-section-label msb-section msb-toggle' + (replie ? ' ngl-collapsed' : '');
    el.innerHTML = '<span>' + escHtml(label) + '</span>'
      + '<span class="ngl-chevron"><svg width="12" height="12" viewBox="0 0 24 24" fill="none"'
      + ' stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"'
      + ' aria-hidden="true"><polyline points="6 9 12 15 18 9"/></svg></span>';
    el.addEventListener('click', () => {
      const etaitReplie = S.navCollapsed.has(label);
      if(etaitReplie) S.navCollapsed.delete(label); else S.navCollapsed.add(label);
      el.classList.toggle('ngl-collapsed', !etaitReplie);
      // On ne replie QUE des entrees de navigation. La boucle de MyStock
      // s'arrete au prochain intitule de section ; ici il n'y en a pas apres
      // la derniere, et elle emportait le pied de page (Retour MySifa, profil,
      // theme, deconnexion) avec elle.
      let sib = el.nextElementSibling;
      while(sib
            && !sib.classList.contains('nav-section-label')
            && !sib.classList.contains('sidebar-bottom')){
        if(sib.classList.contains('nav-btn')) sib.style.display = etaitReplie ? '' : 'none';
        sib = sib.nextElementSibling;
      }
    });
    return el;
  }

  function renderSidebar(){
    // La feuille de style porte aussi l'intitule de section : sans cet appel
    // il n'etait injecte que sur la page d'accueil, et « Fiches et OF »
    // apparaissait nu partout ailleurs.
    ensureProdMenuStyle();
    // Le style du logo (cliquable + hover + espacement 32px) vit dans
    // mysifa_myprod_shell.css depuis la PR 1 « unifier MyProd ».
    const admin = isAdmin(S.user);
    const comptaPlan = isComptaPlanning(S.user);
    const items = comptaPlan
      ? (canPlanningNav(S.user) ? [{key: '_planning', label: 'Planning', icon: 'calendar'}] : [])
      : [
          ...(canPlanningNav(S.user) ? [{key: '_planning', label: 'Planning', icon: 'calendar'}] : []),
          {key: 'production', label: 'Production', icon: 'wrench', withEcartsBadge: true},
          {key: 'traceabilite', label: 'Tra\u00e7abilit\u00e9', icon: 'layers'},
          ...(admin ? [{key: 'rentabilite', label: 'Rentabilit\u00e9', icon: 'trending-up', withDevisBadge: true}] : []),
          // Section : les OF, leurs fiches et leurs scans vivent ensemble.
          // Chercher les scans ailleurs que la ou vivent les OF n'aurait
          // aucune raison d'etre.
          ...(canAccessOfTab() ? [
            {section: 'Fiches et OF'},
            // Trois entrees, deux pages : « OF » et « Fiches techniques » sont
            // deux onglets du meme ecran, on y mene directement plutot que de
            // faire chercher le sous-onglet une fois arrive.
            {key: 'of', label: 'OF', icon: 'file', withPendingOfBadge: true},
            {key: 'fiches', label: 'Fiches techniques', icon: 'file-text'},
            {key: 'scans', label: 'Scans d\'OF', icon: 'scanner'},
          ] : []),
        ];
    let sectionCourante = null;
    return h('nav', {className: 'sidebar msb-nav'},
      h('div', {className: 'logo', title: 'Accueil MyProd', onClick: () => { S.sidebarOpen = false; set({page: 'menu'}); nav(); }},
        h('div', {className: 'logo-brand'}, 'My', h('span', null, 'Prod')),
        h('div', {className: 'logo-sub'}, 'by SIFA')
      ),
      ...items.map(i => {
        // Intitule de section, repliable — meme classe et meme comportement
        // que la sidebar de MyStock (.nav-section-label), pour que les deux
        // applications ne divergent pas sur un detail qu'on voit tous les jours.
        if(i.section){ sectionCourante = i.section; return renderSidebarSection(i.section); }
        const btn = h('button', {
          className: 'nav-btn' + (S.page === i.key ? ' active' : ''),
          onClick: () => {
            if(i.key === '_planning'){ window.location.href = '/planning'; return; }
            S.sidebarOpen = false;
            set({page: i.key});
            nav();
          }
        });
        btn.appendChild(iconEl(i.icon, 15));
        btn.appendChild(document.createTextNode('  ' + i.label));
        if(i.withEcartsBadge){
          const n = Number(S.prodEcartsCount || 0);
          if(n > 0){
            btn.appendChild(h('span', {
              style: 'margin-left:auto;padding:1px 7px;border-radius:9px;background:var(--danger);color:white;font-size:10px;font-weight:700;line-height:1.5;flex-shrink:0',
              title: n + ' \u00e9cart' + (n > 1 ? 's' : '') + ' de saisie \u00e0 traiter',
            }, String(n)));
          }
        }
        if(i.withDevisBadge){
          const nd = Number(S.devisATraiterCount || 0);
          if(nd > 0) btn.appendChild(rentPastilleNav(nd,
            nd + ' dossier' + (nd > 1 ? 's' : '') + ' \u00e0 venir sans devis'));
        }
        if(i.withPendingOfBadge){
          const cnt = Number(S.pendingOfCount || 0);
          if(cnt > 0){
            btn.appendChild(h('span', {
              style: 'margin-left:auto;padding:1px 7px;border-radius:9px;background:var(--danger);color:#fff;font-size:10px;font-weight:700;line-height:1.5;flex-shrink:0',
              title: cnt + ' OF \u00e0 associer manuellement',
            }, String(cnt)));
          }
        }
        // Section repliee : l'item ne doit pas reapparaitre au rendu suivant.
        if(sectionCourante && S.navCollapsed && S.navCollapsed.has(sectionCourante)){
          btn.style.display = 'none';
        }
        return btn;
      }),
      // Pied commun a toutes les applis (static/mysifa_sidebar.js, v3.3.0).
      // La deconnexion garde celle de MyProd (etat vide, ecran de connexion)
      // et le theme re-rend la page, comme l'ancien bouton. La version est
      // lue sur window : ce fichier est statique, __V_LABEL__ n'y est pas
      // remplace.
      window.MySifaSidebar
        ? MySifaSidebar.footer({
            app: 'MyProd', version: window.__APP_VERSION__ || '', user: S.user,
            onTheme: () => render(),
            onLogout: doLogout,
          })
        : h('div', {className: 'sidebar-bottom'})
    );
  }

  // ── 14. render() — squelette ─────────────────────────────────────────
  // \u00c9tape 2f : pas connect\u00e9 -> renderLogin ; connect\u00e9 -> sidebar + main vide.
  // Les sous-pages MyProd (Production, Historique, etc.) seront ajout\u00e9es aux
  // \u00e9tapes 2g \u00e0 2l.
  // ── Page d'accueil MyProd (menu général) ───────────────────────────
  function ensureProdMenuStyle(){
    if(document.getElementById('myprod-menu-css')) return;
    var s = document.createElement('style');
    s.id = 'myprod-menu-css';
    s.textContent =
      // Reprise a l'identique de app/web/html.py : la sidebar doit etre la
      // meme dans toutes les applications, y compris ses intitules de section.
      // .nav-section-label vit dans mysifa_myprod_shell.css, charge par /prod
      // ET par /planning : les deux barres laterales doivent se lire pareil.
      '.myprod-page-scans{max-width:1100px}'
      + '.myprod-menu{max-width:960px}'
      + '.myprod-tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:16px;margin-top:8px}'
      + '.myprod-tile{display:flex;align-items:center;gap:14px;text-align:left;width:100%;padding:18px 18px;background:var(--card);border:1px solid var(--border);border-radius:14px;cursor:pointer;color:var(--text);font-family:inherit;transition:border-color .15s,transform .15s,box-shadow .15s}'
      + '.myprod-tile:hover{border-color:var(--accent);transform:translateY(-2px);box-shadow:0 8px 22px color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent)}'
      + '.myprod-tile-ic{width:44px;height:44px;border-radius:12px;background:var(--accent-bg);color:var(--accent);display:flex;align-items:center;justify-content:center;flex-shrink:0}'
      + '.myprod-tile-body{flex:1;min-width:0;display:flex;flex-direction:column;gap:3px}'
      + '.myprod-tile-lbl{font-size:15px;font-weight:800;color:var(--text)}'
      + '.myprod-tile-desc{font-size:12px;color:var(--muted);line-height:1.45}'
      + '.myprod-tile-chev{color:var(--muted);flex-shrink:0;transition:transform .15s,color .15s}'
      + '.myprod-tile:hover .myprod-tile-chev{transform:translateX(3px);color:var(--accent)}';
    document.head.appendChild(s);
  }

  function renderProdMenu(){
    ensureProdMenuStyle();
    var u = S.user;
    var tiles = [];
    tiles.push({icon:'wrench', label:'Production', desc:'KPIs, saisies et qualité de saisie', go:function(){ set({page:'production', subPage:'kpis'}); nav(); }});
    tiles.push({icon:'layers', label:'Traçabilité', desc:'Matières utilisées par dossier', go:function(){ set({page:'traceabilite'}); nav(); }});
    if(isAdmin(u)) tiles.push({icon:'trending-up', label:'Rentabilité', desc:'Comparaison devis / réel par dossier', go:function(){ set({page:'rentabilite'}); nav(); }});
    if(canAccessOfTab()) tiles.push({icon:'file', label:'OF', desc:'Import PDF, consultation et rapprochement des ordres de fabrication', go:function(){ set({page:'of'}); nav(); }});
    if(canAccessOfTab()) tiles.push({icon:'file-text', label:'Fiches techniques', desc:'Consultation des fiches, et celles que rien ne rejoint', go:function(){ set({page:'fiches'}); nav(); }});
    // Memoire produit : la fiche d'une reference (productions passees, notes
    // d'atelier, OF scannes). Vue de detail ouverte en surcouche — pas un
    // onglet de plus dans la barre : l'objet est le meme que celui des OF.
    tiles.push({icon:'layers', label:'Produits', desc:'Historique de production par reference produit', go:function(){
      if(!window.MySifaProduitMemoire){ toast('Module memoire produit indisponible.','error'); return; }
      // La fiche produit est une surcouche, pas une page : PROD_VIEW_GUIDE ne
      // peut pas la declencher sur S.page. On ouvre le guide ici, une seule
      // fois par utilisateur — le moteur gere le « deja vu ».
      try{ if(window.MySifaGuides) MySifaGuides.autoOpen('myprod-produits'); }catch(e){}
      window.MySifaProduitMemoire.openListe();
    }});
    if(canAccessOfTab()) tiles.push({icon:'scanner', label:'Scans d OF', desc:'Deposer les OF termines scannes et traiter ceux a rattacher', go:function(){ set({page:'scans'}); nav(); }});
    if(canPlanningNav(u)) tiles.push({icon:'calendar', label:'Planning machine', desc:'Ordonnancement des dossiers par machine', go:function(){ window.location.href='/planning'; }});

    var grid = h('div', {className:'myprod-tiles'},
      tiles.map(function(t){
        var card = h('button', {type:'button', className:'myprod-tile', title:t.label, onClick:t.go});
        card.appendChild(h('div', {className:'myprod-tile-ic'}, iconEl(t.icon, 20)));
        card.appendChild(h('div', {className:'myprod-tile-body'},
          h('div', {className:'myprod-tile-lbl'}, t.label),
          h('div', {className:'myprod-tile-desc'}, t.desc)
        ));
        card.appendChild(h('div', {className:'myprod-tile-chev'}, iconEl('arrow-right', 16)));
        return card;
      })
    );
    return h('div', {className:'myprod-menu'}, grid);
  }

  // ── Preservation de la vue au re-render ───────────────────────
  // render() reconstruit tout le DOM de #root : sans precaution, cocher une
  // ligne (ou trier, annuler, editer…) renvoie la liste des saisies tout en
  // haut. On memorise la position des conteneurs scrollables + de la fenetre
  // avant la reconstruction, et on la restaure juste apres — uniquement si on
  // est reste sur la meme page/sous-onglet (une vraie navigation doit bien
  // repartir du haut).
  const SCROLL_KEEP_SEL = [
    '.saisies-table-wrap .saisies-bot',            // scroll vertical de la liste
    '.saisies-table-wrap .saisies-bot > div',      // scroll horizontal (bas)
    '.saisies-table-wrap > div:first-child'        // scrollbar miroir (haut)
  ];
  let __skipScrollRestore = false;   // mis a true par la pagination : nouvelle page = vue en haut
  function __viewKey(){ return (S.page||'')+'/'+(S.subPage||'')+'/'+(S.ofSubTab||''); }
  function __captureScroll(){
    const pos = {key:__viewKey(), win:(window.scrollY||window.pageYOffset||0), els:[]};
    SCROLL_KEEP_SEL.forEach(sel=>{
      const el = document.querySelector(sel);
      if(el && (el.scrollTop || el.scrollLeft))
        pos.els.push({sel, top:el.scrollTop, left:el.scrollLeft});
    });
    return pos;
  }
  function __restoreScroll(pos){
    if(!pos) return;
    if(__skipScrollRestore){ __skipScrollRestore = false; return; }
    if(pos.key !== __viewKey()) return;          // navigation : on repart en haut
    if(!pos.els.length && !pos.win) return;
    const apply = ()=>{
      pos.els.forEach(p=>{
        const el = document.querySelector(p.sel);
        if(!el) return;
        if(p.top)  el.scrollTop  = p.top;
        if(p.left) el.scrollLeft = p.left;
      });
      if(pos.win) window.scrollTo(0, pos.win);
    };
    apply();                                     // avant peinture : pas de saut visible
    requestAnimationFrame(apply);                // apres calcul des largeurs de table
  }

  function render(){
    const root = document.getElementById('root');
    if(!root) return;
    const __keepScroll = __captureScroll();
    root.innerHTML = '';
    document.body.classList.toggle('sb-open', !!S.sidebarOpen);

    if(!S.user || S.app === 'login'){
      root.appendChild(renderLogin());
      return;
    }
    // Layout app + sidebar + main (container vide pour l'instant)
    // Page Production = sous-onglets KPIs/Saisies/Erreurs via renderProdPage()
    let pageContent;
    let pageTitle = 'MyProd';
    let pageSubtitle = 'Page standalone';
    if(S.page === 'menu'){
      pageTitle = 'MyProd';
      pageSubtitle = 'Saisie de production, traçabilité et rentabilité';
      pageContent = renderProdMenu();
    }else if(S.page === 'production'){
      pageTitle = (S.subPage === 'saisies' ? 'Saisies' :
                   S.subPage === 'erreurs' ? 'Historique & Erreurs' :
                   S.subPage === 'reunions' ? 'Actions' :
                   'Production');
      pageSubtitle = (S.subPage === 'saisies' ? 'Consulter, corriger et importer des saisies' :
                      S.subPage === 'erreurs' ? 'Sanity Score, incidents et erreurs de saisie' :
                      S.subPage === 'reunions' ? 'Suivre les actions \u00e0 mener' :
                      'KPIs, temps, quantit\u00e9s et qualit\u00e9 de saisie');
      pageContent = renderProdPage();
    }else if(S.page === 'scans'){
      pageTitle = 'Scans d\'OF';
      pageSubtitle = 'Deposer les OF termines scannes, et rattacher ceux qui n\'ont pas pu l\'etre';
      const _actu = scansActualisationTexte();
      if(_actu) pageSubtitle += ' · ' + _actu;
      // Le contenu est construit par mysifa_produit_memoire.js — le meme ecran
      // que la surcouche, rendu ici dans la page. On passe le contenant a
      // chaque rendu : MyProd reconstruit son DOM, une reference gardee d'un
      // rendu a l'autre pointerait sur un element detache.
      pageContent = h('div', {className: 'myprod-page-scans'});
      const _cible = pageContent;
      if(window.MySifaProduitMemoire){
        requestAnimationFrame(function(){
          // Onglet et scan choisi : repris de l'adresse, et remontés à chaque
          // rendu du module pour la tenir à jour.
          // `scansRecherche` : posé par le bouton « scan attendu » d'un OF,
          // consommé une fois (une saisie, pas un endroit : hors adresse).
          // Un rendu remplacé entre-temps (contenant détaché) ne la consomme pas.
          if(!_cible.isConnected) return;
          const q=S.scansRecherche||''; S.scansRecherche=null;
          window.MySifaProduitMemoire.monterScansDans(_cible,
            {onglet:S.scansSous, scan:S.scansScan, q:q},
            function(e){ S.scansSous=e.onglet; S.scansScan=e.scan||null; prodSyncUrl(); });
        });
      }else{
        pageContent.appendChild(h('div', {style: 'color:var(--muted);font-size:13px;padding:24px'},
          'Module memoire produit indisponible.'));
      }
    }else if(S.page === 'fiches'){
      pageTitle = 'Fiches techniques';
      pageSubtitle = (S.fichesSubTab === 'orphelines')
        ? 'Fiches qu\'aucun OF ni aucune production ne rejoint'
        : 'Consultation, correction et export des fiches techniques';
      pageContent = renderFichesPage();
    }else if(S.page === 'of'){
      pageTitle = 'Ordres de fabrication';
      pageSubtitle = 'Import PDF et consultation des OF';
      pageContent = canAccessOfTab()
        ? renderOfPage()
        : h('div', {className: 'card-empty'}, 'Accès réservé à l\u0027administration.');
    }else if(S.page === 'traceabilite'){
      pageTitle = 'Traçabilité';
      pageSubtitle = 'Matières utilisées par dossier';
      pageContent = renderTracabilite();
    }else if(S.page === 'suivi'){
      pageTitle = 'Rentabilité & Dossiers';
      pageSubtitle = 'Dossiers de production et comparaison devis / réel';
      pageContent = renderSuivi();
    }else if(S.page === 'rentabilite'){
      pageTitle = 'Rentabilité';
      pageSubtitle = 'Suivi rentabilité par dossier (devis / réel)';
      pageContent = renderRentabilite();
    }else if(S.page === 'dossiers'){
      pageTitle = 'Dossiers';
      pageSubtitle = 'Liste et statuts des dossiers';
      pageContent = renderDos();
    }else{
      pageContent = h('div', {className: 'card', style: {padding: '32px', textAlign: 'center'}},
        h('h2', {style: {marginBottom: '8px'}}, 'Sous-page : ' + (S.page || '')),
        h('p', {style: {color: 'var(--text2)', fontSize: '13px'}},
          'Le contenu de cette sous-page sera ajout\u00e9 aux \u00e9tapes ult\u00e9rieures (2k - 2l). ' +
          'Bascule sur l\u0027onglet Production pour voir les KPIs r\u00e9els.'
        )
      );
    }
    // La page Traçabilité manquait à cette table : son bouton d'aide ne
    // s'affichait jamais, alors même que PROD_VIEW_GUIDE la référençait.
    const _gk = ({menu:'myprod-overview', production:'myprod-production',
                  traceabilite:'myprod-tracabilite', of:'myprod-of'})[S.page] || '';
    const _mkGuide = function(){
      try{
        if(!window.MySifaGuides || !_gk) return null;
        const _b = MySifaGuides.bookBtn(_gk);
        if(!_b) return null;
        const _sp = document.createElement('span');
        _sp.style.marginLeft = '10px';
        _sp.innerHTML = _b;
        return _sp;
      }catch(e){ return null; }
    };
    const _mob = _mpmPortrait();
    // La topbar porte le titre de la page, pas le nom du module : c'est ce
    // qui permet de retirer le h1 en portrait sans rien perdre.
    const _tbTitre = h('div', {className: 'mobile-topbar-title'}, pageTitle);
    if(_mob){ const g = _mkGuide(); if(g) _tbTitre.appendChild(g); }
    const topbar = h('div', {className: 'mobile-topbar'},
      h('button', {
        type: 'button', className: 'mobile-menu-btn',
        onClick: toggleSidebar, 'aria-label': 'Menu',
      }, iconEl('menu', 20)),
      h('div', {style: {minWidth: '0'}},
        _tbTitre,
        h('div', {className: 'mobile-topbar-sub'}, 'MyProd')
      ),
      h('button', {
        type: 'button', className: 'mobile-home-btn',
        onClick: () => { window.location.href = '/'; },
        'aria-label': 'Accueil',
      }, iconEl('home', 20))
    );
    const containerKids = [topbar];
    if(!_mob){
      const _t = h('h1', null, pageTitle);
      const g = _mkGuide(); if(g) _t.appendChild(g);
      containerKids.push(_t);
      containerKids.push(h('div', {className: 'subtitle'}, pageSubtitle));
    }
    // Filtres haut de page pour les sous-onglets Production qui consomment fv.*
    // Reunions exceptee : une reunion porte sa propre periode analysee, celle
    // qu'elle a enregistree. Une barre de filtres au-dessus la contredirait.
    if(S.page === 'production' && S.subPage !== 'reunions'){
      // Portrait telephone : la barre de filtres du bureau (deux
      // multi-selects, deux champs date, six chips de periode et les chips
      // de dossier) occupe trois ecrans avant le premier chiffre. Elle
      // devient une barre de periode collante qui ouvre une feuille.
      containerKids.push(_mpmPortrait() ? renderMpmBar() : renderFilters());
    }else if(_mpmPortrait()){
      mpmCalerEntete();
    }
    containerKids.push(pageContent);
    // Le conteneur est a 1200px pour toute l'application. Les Points de
    // production posent une frise et une colonne de notes cote a cote : c'est
    // le seul ecran ou 1200px laissent la moitie de l'ecran vide.
    // Rentabilité : huit colonnes plus deux boutons par ligne. À 1200 px, la
    // colonne Actions sortait du cadre et le motif du doute s'empilait sur
    // trois lignes sous chaque client — le tableau se lisait au scroll
    // horizontal, ce qui revient à ne pas le lire.
    const classeConteneur = (S.page === 'production' && S.subPage === 'reunions')
      ? 'container reu-large'
      : (S.page === 'rentabilite' ? 'container rent-large' : 'container');
    root.appendChild(h('div', null,
      S.sidebarOpen ? h('div', {className: 'sidebar-overlay', onClick: closeSidebar}) : null,
      h('div', {className: 'app'},
        renderSidebar(),
        h('main', {className: 'main'}, h('div', {className: classeConteneur}, ...containerKids))
      )
    ));

    // Toast
    if(S.toast){
      const c = {success: 'var(--success)', error: 'var(--danger)'};
      root.appendChild(h('div', {
        className: 'toast',
        style: {borderLeft: '3px solid ' + (c[S.toast.type] || 'var(--accent)')},
      }, h('span', {style: {fontSize: '14px', color: c[S.toast.type] || 'var(--accent)'}}, S.toast.message)));
    }

    // Modal d'import OF (mounted hors du flow, à la racine de #root)
    if(S.ofImportModal){
      const m = renderOfImportModal();
      if(m) root.appendChild(m);
    }

    // ── Couche d'animation (motion.css / motion.js) ──────────────────
    // Détecte les changements d'onglet et applique :
    //   pattern 1 (data-page-enter) sur le container,
    //   pattern 2 (.mo-reveal) sur les cards / stats,
    //   pattern 3 (count-up) sur les valeurs chiffrées.
    // Sur les re-renders intra-onglet (filtres, pagination), aucun
    // élément n'est animé : on évite les replays parasites.
    try { __moApplyPostRender(root); } catch(e){}
    try { __restoreScroll(__keepScroll); } catch(e){}
    // L'adresse suit ce qui vient d'être affiché (prodSyncUrl).
    prodSyncUrl();
  }

  // État de nav pour détecter les transitions d'onglet
  let __moNavKey = null;
  function __moApplyPostRender(root){
    if(!root) return;
    if(typeof window === 'undefined' || !window.Motion) return;
    const container = root.querySelector('.app .container');
    if(!container) return;
    const navKey = (S.page || '') + '|' + (S.subPage || '') + '|' + (S.ofSubTab || '');
    const navChanged = navKey !== __moNavKey;
    __moNavKey = navKey;

    if(navChanged){
      // Pattern 1 : cascade d'entrée sur les enfants directs du container
      container.setAttribute('data-page-enter', '');
      // Pattern 2 : reveal au scroll sur cards et stats hors cascade directe
      const reveals = container.querySelectorAll('.card, .stat, .machine-card');
      for(let i=0; i<reveals.length; i++){
        const el = reveals[i];
        // Évite double-anim : si l'élément est déjà un enfant direct du container
        // il sera animé par data-page-enter.
        if(el.parentElement === container) continue;
        el.classList.add('mo-reveal');
      }
      // Pattern 3 : count-up sur les valeurs chiffrées (stat-value)
      const stats = container.querySelectorAll('.stat-value');
      for(let j=0; j<stats.length; j++){
        const el = stats[j];
        if(el.dataset.countTo) continue;
        // Skip si contenu HTML non purement texte (icônes, badges…)
        if(el.children && el.children.length > 0) continue;
        const txt = (el.textContent || '').trim();
        if(!txt || txt === '—' || txt === '-' || txt === '…') continue;
        // Match « 1 234,56 » ou « 1234.56 » ou « 92 » avec un suffixe non chiffre optionnel
        const m = txt.match(/^(-?[\d   ]+(?:[\.,]\d+)?)([^\d]*)$/);
        if(!m) continue;
        const raw = m[1].replace(/[   ]/g, '').replace(',', '.');
        const num = parseFloat(raw);
        if(!isFinite(num)) continue;
        const decimals = (raw.split('.')[1] || '').length;
        const suffix = m[2] || '';
        el.dataset.countTo = String(num);
        if(decimals) el.dataset.decimals = String(decimals);
        if(suffix) el.dataset.suffix = suffix;
        el.textContent = decimals ? '0,' + '0'.repeat(decimals) : '0';
      }
    } else {
      // Pas de changement d'onglet : on retire data-page-enter pour qu'aucune
      // cascade ne se rejoue sur ce re-render (filtres, pagination, etc.).
      container.removeAttribute('data-page-enter');
    }
    try { window.Motion.scan(root); } catch(e){}
  }

  // ── Exposition globale pour debugging et étapes suivantes ──────────
  // Les fonctions sont mises en `window` pour que les étapes 2f+ puissent
  // les compléter / les utiliser. À la fin du refactor (étape 2n), ces
  // exports pourront être retirés si plus nécessaire.
  // ── Guides in-app MyProd (moteur partagé mysifa_guides.js) ─────
  var PROD_VIEW_GUIDE = {
    production: 'myprod-production',
    traceabilite: 'myprod-tracabilite',
    rentabilite: 'myprod-rentabilite',
    of: 'myprod-of',
    scans: 'myprod-produits'
  };

  var PROD_GUIDES = {
    'myprod-produits': { steps: [
      {
        icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>`,
        title: 'La memoire d\'un produit',
        body: `Jusqu'ici, tout ce que l'atelier remontait etait range par <strong>numero de dossier</strong>. Le dossier se cloturait, et la reference repassait huit mois plus tard sans que rien de ce qu'on avait appris ne soit disponible. La <strong>fiche produit</strong> range la meme information par <span class="mguide-hl">reference produit</span> — la ligne de vie d'un produit, pas d'une commande.`,
        extra: `<div class="mguide-tasks"><div class="mguide-svc"><div class="mguide-svc-hd"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>Ce qu'une fiche produit rassemble</div><ul class="mguide-svc-list"><li>Les <strong>productions passees</strong> : calage, vitesse, arrets, metrage — calcules, rien a saisir.</li><li>Les <strong>notes d'atelier</strong>, ecrites par ceux qui ont fait tourner le produit.</li><li>Les <strong>OF termines scannes</strong>, avec les annotations manuscrites du dossier papier.</li></ul></div></div>`
      },
      {
        title: 'Trois portes, un seul objet',
        body: `On ouvre la meme fiche depuis trois endroits. Depuis <strong>Saisieprod</strong>, un bouton <span class="mguide-tag">Historique</span> apparait sur le dossier en cours — <strong>et seulement si la reference a deja ete produite</strong>. Depuis <strong>OF</strong> ou <strong>Fiches techniques</strong>, le bouton <span class="mguide-tag">Produit</span> de chaque ligne. Depuis la tuile <span class="mguide-tag">Produits</span> du menu, la liste complete.`,
        extra: `<div class="mguide-tasks"><div class="mguide-svc"><div class="mguide-svc-hd"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/></svg>A retenir</div><ul class="mguide-svc-list"><li>Pas de bouton en Saisieprod = ce produit n'a jamais tourne.</li><li>Une note est publiee immediatement, avec son auteur et sa date.</li><li>Une note qui ne vaut plus se marque <span class="mguide-tag">perimee</span> — elle ne s'efface pas, pour que personne ne la redecouvre.</li></ul></div></div>`
      },
      {
        title: 'Les OF scannes et leur file',
        body: `Les OF termines scannes sur le copieur remontent automatiquement et se rattachent a leur reference quand leur numero est lisible. Quand il ne l'est pas — un scan sans OCR ne porte aucun texte — le document part dans <span class="mguide-tag">Scans a rattacher</span> : on l'ouvre en apercu, on tape le numero de dossier, c'est regle. Rien n'est jamais supprime : un document hors sujet se marque <span class="mguide-hl">ecarte</span>.`
      },
      {
        title: 'Le chiffre a surveiller',
        body: `Une fiche produit ne vaut que ce que vaut son <strong>rattachement</strong>. Si des dossiers ne sont relies a aucune reference — faute d'OF rattache — la memoire produit est incomplete <em>sans le dire</em>. Le <span class="mguide-hl">taux de rattachement</span> mesure cette part. Quand il baisse, ce sont les onglets <span class="mguide-tag">Mappings a valider</span> et <span class="mguide-tag">Dossiers sans OF</span> qu'il faut traiter, pas la fiche produit.`
      }
    ]},

    // Guide « Créer un OF » (19/11/2026) : destiné aux ADV, donc ouvert à
    // tous les rôles qui accèdent à l'onglet OF (`tous: true`).
    'myprod-of': { tous: true, steps: [
      {
        icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="12" y1="12" x2="12" y2="18"/><line x1="9" y1="15" x2="15" y2="15"/></svg>`,
        title: 'Créer un OF',
        body: `Un OF part d'une <strong>commande</strong> et d'une <strong>fiche technique</strong>. MySifa remplit l'OF à partir des deux, calcule les quantités, et vous laisse corriger ce qui doit l'être avant de créer. Le bouton <span class="mguide-tag">Créer un OF</span> ouvre la fenêtre en quatre blocs.`,
        illu: `<svg viewBox="0 0 340 150" xmlns="http://www.w3.org/2000/svg" font-family="-apple-system, system-ui, 'Segoe UI', sans-serif">
          <text x="8" y="20" font-size="11" fill="var(--text)" font-weight="800">Ordres de fabrication</text>
          <rect x="236" y="7" width="96" height="22" rx="6" fill="var(--accent)"/><text x="284" y="22" font-size="9.5" fill="#fff" font-weight="700" text-anchor="middle">Créer un OF</text>
          <g font-size="8.5">
            <rect x="8" y="36" width="324" height="24" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="18" y="51" fill="var(--muted)" font-weight="700">1 · COMMANDES</text><text x="120" y="51" fill="var(--text2)">Les lignes de commande à produire</text>
            <rect x="8" y="64" width="324" height="24" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="18" y="79" fill="var(--muted)" font-weight="700">2 · FICHE ET DÉLAI</text><text x="120" y="79" fill="var(--text2)">La fiche technique et la livraison</text>
            <rect x="8" y="92" width="324" height="24" rx="6" fill="var(--accent-bg)" stroke="var(--accent)"/><text x="18" y="107" fill="var(--accent)" font-weight="700">3 · OF</text><text x="120" y="107" fill="var(--text2)">L'OF tel qu'il sera imprimé</text>
            <rect x="8" y="120" width="324" height="24" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="18" y="135" fill="var(--muted)" font-weight="700">4 · PLANNING</text><text x="120" y="135" fill="var(--text2)">Relier ou créer le dossier de prod</text>
          </g>
        </svg>`,
        extra: `<div class="mguide-tasks"><div class="mguide-svc"><div class="mguide-svc-hd"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>Ce que vous avez à faire</div><ul class="mguide-svc-list"><li>Choisir la ou les lignes de commande du produit.</li><li>Vérifier la fiche technique proposée et le délai.</li><li>Relire l'OF, corriger les paramètres si besoin.</li><li>Relier l'OF à son dossier de prod, ou en ajouter un au planning, puis cliquer <strong>Créer</strong>.</li></ul></div></div>`
      },
      {
        title: 'Choisir les commandes',
        body: `Cliquez sur une ligne pour la choisir, recliquez pour la retirer. Plusieurs lignes du <strong>même produit</strong> peuvent aller sur un seul OF : leurs quantités s'additionnent. Sur l'OF, la croix d'une ligne la retire. <span class="mguide-tag">OF sans commande</span> part d'une fiche seule. La bascule <span class="mguide-tag">Depuis le planning</span>, en tête de la fenêtre, part d'un dossier déjà au planning : son délai, sa commande et sa fiche remplissent l'OF.`,
        illu: `<svg viewBox="0 0 340 150" xmlns="http://www.w3.org/2000/svg" font-family="-apple-system, system-ui, 'Segoe UI', sans-serif">
          <rect x="8" y="8" width="324" height="22" rx="6" fill="var(--bg)" stroke="var(--border)"/><text x="16" y="23" font-size="9" fill="var(--muted)">N° de commande, client, article…</text>
          <g font-size="8.5">
            <rect x="8" y="38" width="324" height="24" rx="5" fill="var(--accent-bg)" stroke="var(--accent)"/><rect x="8" y="38" width="3" height="24" fill="var(--accent)"/><text x="18" y="53" fill="var(--text)" font-weight="700">9932501 L1</text><text x="96" y="53" fill="var(--text2)">890/0017</text><text x="170" y="53" fill="var(--text2)">1 495 000 étiq.</text><text x="324" y="53" fill="var(--text2)" text-anchor="end">05/10/2026</text>
            <rect x="8" y="66" width="324" height="24" rx="5" fill="var(--card)" stroke="var(--border)"/><text x="18" y="81" fill="var(--text)">9932501 L2</text><text x="96" y="81" fill="var(--text2)">890/0017</text><text x="170" y="81" fill="var(--text2)">500 000 étiq.</text><text x="324" y="81" fill="var(--text2)" text-anchor="end">19/10/2026</text>
            <rect x="8" y="94" width="324" height="24" rx="5" fill="var(--card)" stroke="var(--border)"/><text x="18" y="109" fill="var(--text)">9932507 L1</text><text x="96" y="109" fill="var(--text2)">1315/0004</text><text x="170" y="109" fill="var(--text2)">80 000 étiq.</text><text x="324" y="109" fill="var(--text2)" text-anchor="end">12/10/2026</text>
          </g>
          <rect x="8" y="124" width="180" height="20" rx="6" fill="var(--bg)" stroke="var(--border)"/><text x="16" y="138" font-size="8.5" fill="var(--text)">9932501 L1</text><text x="70" y="138" font-size="8.5" fill="var(--accent)">Voir la commande</text><text x="176" y="138" font-size="10" fill="var(--muted)" text-anchor="middle">×</text>
          <rect x="262" y="124" width="70" height="20" rx="6" fill="var(--accent)"/><text x="297" y="138" font-size="9" fill="#fff" font-weight="700" text-anchor="middle">Valider</text>
        </svg>`
      },
      {
        title: 'Fiche technique et délai',
        body: `La fiche du produit est trouvée seule. Si le produit en a plusieurs (autre machine, autre laize, autre outil), <span class="mguide-tag">Choisir la fiche technique</span> les compare : le choix change les quantités. Aucune fiche ? <span class="mguide-tag">Signaler</span> crée une tâche pour la faire ajouter. Le délai reprend la date de la commande, ou une date libre.`,
        illu: `<svg viewBox="0 0 340 150" xmlns="http://www.w3.org/2000/svg" font-family="-apple-system, system-ui, 'Segoe UI', sans-serif">
          <rect x="8" y="8" width="324" height="134" rx="8" fill="var(--card)" stroke="var(--border)"/>
          <text x="18" y="26" font-size="9" fill="var(--muted)" font-weight="700">2 · FICHE ET DÉLAI</text>
          <text x="18" y="50" font-size="8.5" fill="var(--muted)" font-weight="700">FICHE</text>
          <rect x="62" y="38" width="150" height="20" rx="6" fill="var(--accent)"/><text x="137" y="52" font-size="8" fill="#fff" font-weight="700" text-anchor="middle">890/0017 – COHESIO2 – L440</text>
          <text x="218" y="52" font-size="8" fill="var(--muted)">Autre :</text><rect x="246" y="40" width="78" height="16" rx="5" fill="var(--bg)" stroke="var(--border)"/><text x="285" y="51" font-size="7.5" fill="var(--text2)" text-anchor="middle">COHESIO2 – L530</text>
          <text x="18" y="82" font-size="8.5" fill="var(--muted)" font-weight="700">DÉLAI</text>
          <rect x="62" y="70" width="108" height="20" rx="6" fill="var(--accent-bg)" stroke="var(--accent)"/><text x="116" y="84" font-size="8.5" fill="var(--accent)" font-weight="700" text-anchor="middle">Livraison 05/10/2026</text>
          <rect x="176" y="70" width="80" height="20" rx="6" fill="var(--bg)" stroke="var(--border)"/><text x="216" y="84" font-size="8.5" fill="var(--text2)" text-anchor="middle">jj/mm/aaaa</text>
          <text x="18" y="114" font-size="8.5" fill="var(--text)">Arrondi à la levée : <tspan font-weight="700">1 500 000</tspan> (commande 1 495 000)</text>
          <rect x="262" y="102" width="56" height="18" rx="5" fill="var(--bg)" stroke="var(--border)"/><text x="290" y="115" font-size="8.5" fill="var(--text)" text-anchor="middle">Garder</text>
          <text x="18" y="134" font-size="8" fill="var(--muted)">La quantité est portée à la levée complète. « Garder » revient à la commande.</text>
        </svg>`
      },
      {
        title: 'Ce que vous modifiez, ce qui se calcule',
        body: `Vous changez les <strong>paramètres</strong> (quantité, fronts, conditionnement, qté au mille, laize, mandrin, adhésif) ; le reste se recalcule et reste <strong>verrouillé</strong>. Pour une exception, le <span class="mguide-hl">cadenas</span> d'une case permet de forcer sa valeur, et le recliquer la rend au calcul.`,
        illu: `<svg viewBox="0 0 340 150" xmlns="http://www.w3.org/2000/svg" font-family="-apple-system, system-ui, 'Segoe UI', sans-serif">
          <rect x="8" y="8" width="324" height="134" rx="4" fill="var(--card)" stroke="var(--text)" stroke-width="1.5"/>
          <g font-size="9" fill="var(--text)">
            <text x="20" y="32">Quantité étiq.</text><rect x="104" y="20" width="70" height="17" rx="2" fill="none" stroke="var(--accent)" stroke-dasharray="3 2"/><text x="168" y="32" text-anchor="end" font-weight="700">1 500 000</text>
            <text x="20" y="56">Nb de fronts</text><rect x="104" y="44" width="70" height="17" rx="2" fill="none" stroke="var(--accent)" stroke-dasharray="3 2"/><text x="168" y="56" text-anchor="end" font-weight="700">4</text>
            <text x="20" y="80">Levées</text><rect x="104" y="68" width="70" height="17" rx="2" fill="none" stroke="var(--accent)" stroke-dasharray="3 2"/><text x="168" y="80" text-anchor="end" font-weight="700">250</text>
            <text x="190" y="32">Métrage</text><text x="300" y="32" text-anchor="end" font-weight="700">47 865</text>
            <text x="190" y="56">Cartons</text><text x="300" y="56" text-anchor="end" font-weight="700">250</text>
            <text x="190" y="80">Palettes</text><rect x="252" y="68" width="54" height="17" rx="2" fill="var(--accent-bg)" stroke="var(--accent)"/><text x="300" y="80" text-anchor="end" font-weight="700" fill="var(--accent)">10</text>
          </g>
          <g stroke="var(--muted)" stroke-width="1.3" fill="none"><rect x="306" y="23" width="9" height="7" rx="1.5"/><path d="M308 23v-2a2.5 2.5 0 0 1 5 0v2"/></g>
          <g stroke="var(--accent)" stroke-width="1.3" fill="none"><rect x="310" y="71" width="9" height="7" rx="1.5"/><path d="M312 71v-2a2.5 2.5 0 0 1 4.8-.7"/></g>
          <line x1="20" y1="98" x2="320" y2="98" stroke="var(--border)"/>
          <rect x="20" y="108" width="12" height="9" rx="2" fill="none" stroke="var(--accent)" stroke-dasharray="3 2"/><text x="38" y="116" font-size="8.5" fill="var(--text2)">Paramètre : modifiable, tout le reste suit</text>
          <g stroke="var(--muted)" stroke-width="1.3" fill="none"><rect x="21" y="126" width="9" height="7" rx="1.5"/><path d="M23 126v-2a2.5 2.5 0 0 1 5 0v2"/></g><text x="38" y="133" font-size="8.5" fill="var(--text2)">Calculé : verrouillé, le cadenas permet de forcer</text>
        </svg>`
      },
      {
        title: 'À relire et retour en arrière',
        body: `<span class="mguide-tag">À relire</span> liste ce qui s'écarte de la fiche, les valeurs forcées et les incohérences, chacune avec son bouton de retour. Rien ne bloque : c'est à vous de juger. Les <strong>flèches</strong> annulent et rétablissent chaque modification, comme dans un traitement de texte (Cmd/Ctrl + Z hors d'une case).`,
        illu: `<svg viewBox="0 0 340 150" xmlns="http://www.w3.org/2000/svg" font-family="-apple-system, system-ui, 'Segoe UI', sans-serif">
          <rect x="8" y="8" width="324" height="104" rx="8" fill="var(--card)" stroke="var(--border)"/>
          <text x="18" y="26" font-size="9" fill="var(--muted)" font-weight="700">À RELIRE</text>
          <g font-size="8.5">
            <line x1="18" y1="34" x2="322" y2="34" stroke="var(--border)"/><text x="18" y="50" fill="var(--warn)">Cartons : le calcul donne 250, l'OF indique 260.</text><rect x="246" y="39" width="76" height="17" rx="5" fill="none" stroke="var(--border)"/><text x="284" y="51" fill="var(--text)" text-anchor="middle">Revenir au calcul</text>
            <line x1="18" y1="62" x2="322" y2="62" stroke="var(--border)"/><text x="18" y="78" fill="var(--text)">Laize : <tspan fill="var(--muted)">440</tspan> → <tspan font-weight="700">450</tspan></text><rect x="246" y="67" width="76" height="17" rx="5" fill="none" stroke="var(--border)"/><text x="284" y="79" fill="var(--text)" text-anchor="middle">Revenir à la fiche</text>
            <line x1="18" y1="90" x2="322" y2="90" stroke="var(--border)"/><text x="18" y="104" fill="var(--text)">Délai : <tspan fill="var(--muted)">05/10/2026</tspan> → <tspan font-weight="700">02/10/2026</tspan></text>
          </g>
          <rect x="8" y="122" width="34" height="22" rx="6" fill="var(--card)" stroke="var(--border)"/><path d="M20 137l-4-4 4-4M16 133h9a4 4 0 0 1 0 8h-2" fill="none" stroke="var(--text)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" transform="translate(0,-3)"/>
          <rect x="46" y="122" width="34" height="22" rx="6" fill="var(--card)" stroke="var(--border)"/><path d="M66 137l4-4-4-4M70 133h-9a4 4 0 0 0 0 8h2" fill="none" stroke="var(--text)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" transform="translate(0,-3)"/>
          <text x="90" y="137" font-size="8.5" fill="var(--muted)">Annuler · Rétablir</text>
        </svg>`
      },
      {
        title: 'Vérifier et créer',
        body: `<span class="mguide-tag">Voir le PDF</span> montre l'OF exactement tel que l'atelier le recevra. <span class="mguide-tag">Créer</span> l'enregistre, puis relie ou ajoute son dossier au planning selon le choix du bloc 4 (« à placer » par défaut). Changer de commande ou de fiche remet l'OF à zéro, après confirmation.`,
        illu: `<svg viewBox="0 0 340 150" xmlns="http://www.w3.org/2000/svg" font-family="-apple-system, system-ui, 'Segoe UI', sans-serif">
          <rect x="8" y="8" width="324" height="96" rx="8" fill="var(--card)" stroke="var(--border)"/>
          <text x="18" y="26" font-size="9" fill="var(--muted)" font-weight="700">3 · OF</text>
          <rect x="246" y="15" width="76" height="18" rx="6" fill="none" stroke="var(--border)"/><text x="284" y="28" font-size="8.5" fill="var(--text)" text-anchor="middle">Voir le PDF</text>
          <rect x="18" y="40" width="304" height="56" rx="2" fill="var(--bg)" stroke="var(--text)"/>
          <g stroke="var(--border)"><line x1="28" y1="54" x2="140" y2="54"/><line x1="28" y1="66" x2="120" y2="66"/><line x1="28" y1="78" x2="150" y2="78"/><line x1="190" y1="54" x2="310" y2="54"/><line x1="190" y1="66" x2="290" y2="66"/><line x1="190" y1="78" x2="300" y2="78"/></g>
          <rect x="8" y="114" width="96" height="26" rx="7" fill="none" stroke="var(--warn)"/><text x="56" y="131" font-size="8.5" fill="var(--warn)" text-anchor="middle">2 points à relire</text>
          <rect x="204" y="114" width="60" height="26" rx="7" fill="var(--card)" stroke="var(--border)"/><text x="234" y="131" font-size="9" fill="var(--text)" text-anchor="middle">Annuler</text>
          <rect x="272" y="114" width="60" height="26" rx="7" fill="var(--accent)"/><text x="302" y="131" font-size="9.5" fill="#fff" font-weight="700" text-anchor="middle">Créer</text>
        </svg>`
      }
    ]},

    'myprod-overview': { steps: [
      {
        icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg>`,
        title: 'Bienvenue dans MyProd',
        body: `MyProd centralise le <strong>suivi de production</strong> : ce que les opérateurs saisissent, les matières consommées par dossier et la rentabilité réelle face au devis. Vous arrivez sur la <strong>Production</strong> ; la barre latérale et le logo mènent aux autres espaces.`,
        extra: `<div class="mguide-tasks"><div class="mguide-svc"><div class="mguide-svc-hd"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>Ce que vous pouvez faire ici</div><ul class="mguide-svc-list"><li>Corriger et importer des saisies de production.</li><li>Rattacher les ordres de fabrication (OF) aux dossiers.</li><li>Réordonner les dossiers au planning machine.</li></ul></div></div>`
      },
      {
        title: 'Planning de production',
        body: `Le <strong>Planning machine</strong> ordonne les dossiers par machine et par semaine : ce qui est <span class="mguide-hl">en cours</span>, en attente ou terminé, réordonnable par glisser-déposer. On y accède depuis la tuile <span class="mguide-tag">Planning</span> du menu ou le lien latéral.`,
        illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
          <text x="8" y="22" font-size="11" fill="var(--text)" font-weight="800">Planning · Cohésio 1</text>
          <rect x="232" y="8" width="100" height="18" rx="9" fill="var(--accent-bg)"/><text x="282" y="21" font-size="9" fill="var(--accent)" text-anchor="middle" font-weight="700">48h · 6 dossiers</text>
          <g font-size="8" fill="var(--muted)"><text x="34" y="44">Lun</text><text x="90" y="44">Mar</text><text x="146" y="44">Mer</text><text x="202" y="44">Jeu</text><text x="258" y="44">Ven</text></g>
          <rect x="14" y="50" width="312" height="108" rx="8" fill="var(--bg)" stroke="var(--border)"/>
          <g stroke="var(--border)"><line x1="70" y1="50" x2="70" y2="158"/><line x1="126" y1="50" x2="126" y2="158"/><line x1="182" y1="50" x2="182" y2="158"/><line x1="238" y1="50" x2="238" y2="158"/><line x1="294" y1="50" x2="294" y2="158"/></g>
          <rect x="20" y="60" width="98" height="30" rx="6" fill="#334155" stroke="var(--accent)" stroke-width="2"/><text x="69" y="77" font-size="9" fill="#ffffff" text-anchor="middle" font-weight="700">DOS-4821</text><text x="69" y="87" font-size="7" fill="#cbd5e1" text-anchor="middle">en cours</text>
          <rect x="124" y="98" width="150" height="28" rx="6" fill="#1e293b" stroke="var(--border)"/><text x="199" y="116" font-size="9" fill="#e2e8f0" text-anchor="middle" font-weight="700">DOS-4822 · en attente</text>
          <rect x="46" y="132" width="92" height="20" rx="6" fill="#0f172a" stroke="var(--border)" opacity="0.75"/><text x="92" y="146" font-size="8" fill="#94a3b8" text-anchor="middle">DOS-4790 · terminé</text>
        </svg>`
      },
      {
        title: 'Production — KPIs, saisies et erreurs',
        body: `La <strong>Production</strong> est l'écran d'accueil, avec trois sous-onglets : <span class="mguide-tag">KPIs</span> (temps de calage et de production, métrage, vitesse, dossiers, qualité de saisie), <span class="mguide-tag">Saisies</span> (corriger et importer les saisies opérateur) et <span class="mguide-tag">Erreurs</span> (Sanity Score, incidents et erreurs de saisie).`,
        illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
          <rect x="8" y="8" width="74" height="22" rx="6" fill="var(--accent)"/><text x="45" y="23" font-size="10" fill="#fff" font-weight="700" text-anchor="middle">KPIs</text>
          <rect x="86" y="8" width="74" height="22" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="123" y="23" font-size="10" fill="var(--text2)" text-anchor="middle">Saisies</text>
          <rect x="164" y="8" width="74" height="22" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="201" y="23" font-size="10" fill="var(--text2)" text-anchor="middle">Erreurs</text>
          <rect x="8" y="40" width="102" height="46" rx="9" fill="var(--card)" stroke="var(--border)"/><text x="18" y="57" font-size="9" fill="var(--muted)">Dossiers produits</text><text x="18" y="78" font-size="16" fill="var(--accent)" font-weight="800">42</text>
          <rect x="118" y="40" width="102" height="46" rx="9" fill="var(--card)" stroke="var(--border)"/><text x="128" y="57" font-size="9" fill="var(--muted)">Métrage</text><text x="128" y="78" font-size="15" fill="var(--text)" font-weight="800">128 500 m</text>
          <rect x="228" y="40" width="104" height="46" rx="9" fill="var(--card)" stroke="var(--border)"/><text x="238" y="57" font-size="9" fill="var(--muted)">Vitesse</text><text x="238" y="78" font-size="15" fill="var(--text)" font-weight="800">210 m/min</text>
          <rect x="8" y="94" width="324" height="66" rx="9" fill="var(--bg)" stroke="var(--border)"/>
          <text x="18" y="112" font-size="9" fill="var(--muted)">Qualité de saisie — Sanity Score</text>
          <rect x="18" y="120" width="96" height="30" rx="7" fill="rgba(248,113,113,.12)" stroke="var(--danger,#f87171)"/><text x="66" y="132" font-size="8" fill="var(--danger,#f87171)" text-anchor="middle">Critique</text><text x="66" y="146" font-size="13" fill="var(--danger,#f87171)" text-anchor="middle" font-weight="800">1</text>
          <rect x="122" y="120" width="96" height="30" rx="7" fill="rgba(251,191,36,.14)" stroke="var(--warn,#fbbf24)"/><text x="170" y="132" font-size="8" fill="var(--warn,#fbbf24)" text-anchor="middle">Attention</text><text x="170" y="146" font-size="13" fill="var(--warn,#fbbf24)" text-anchor="middle" font-weight="800">6</text>
          <rect x="226" y="120" width="98" height="30" rx="7" fill="rgba(52,211,153,.14)" stroke="var(--ok,#34d399)"/><text x="275" y="132" font-size="8" fill="var(--ok,#34d399)" text-anchor="middle">Normal</text><text x="275" y="146" font-size="13" fill="var(--ok,#34d399)" text-anchor="middle" font-weight="800">318</text>
        </svg>`
      },
      {
        title: 'Traçabilité — matières par dossier',
        body: `La <strong>Traçabilité</strong> relie chaque dossier aux <span class="mguide-hl">matières consommées</span> et à leur <span class="mguide-hl">lot</span>. En partant d'un dossier livré, on retrouve exactement quelles matières premières y sont entrées — indispensable pour une demande client ou un audit.`,
        illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
          <rect x="8" y="10" width="324" height="34" rx="8" fill="var(--accent-bg)" stroke="var(--accent)"/>
          <text x="20" y="27" font-size="11" fill="var(--accent)" font-weight="800">DOS-4821 · Client A</text>
          <text x="20" y="40" font-size="8" fill="var(--muted)">Traçabilité matières</text>
          <g font-size="10">
            <rect x="8" y="52" width="324" height="30" rx="7" fill="var(--card)" stroke="var(--border)"/><text x="20" y="71" fill="var(--text)">Papier 90g</text><rect x="236" y="58" width="88" height="18" rx="9" fill="var(--bg)" stroke="var(--border)"/><text x="280" y="71" fill="var(--text2)" text-anchor="middle" font-size="9">lot P-2231</text>
            <rect x="8" y="88" width="324" height="30" rx="7" fill="var(--card)" stroke="var(--border)"/><text x="20" y="107" fill="var(--text)">Encre bleue</text><rect x="236" y="94" width="88" height="18" rx="9" fill="var(--bg)" stroke="var(--border)"/><text x="280" y="107" fill="var(--text2)" text-anchor="middle" font-size="9">lot E-118</text>
            <rect x="8" y="124" width="324" height="30" rx="7" fill="var(--card)" stroke="var(--border)"/><text x="20" y="143" fill="var(--text)">Colle</text><rect x="236" y="130" width="88" height="18" rx="9" fill="var(--bg)" stroke="var(--border)"/><text x="280" y="143" fill="var(--text2)" text-anchor="middle" font-size="9">lot C-07</text>
          </g>
        </svg>`
      },
      {
        title: 'Rentabilité, OF et fiches techniques',
        body: `<strong>Rentabilité</strong> compare le <span class="mguide-hl">réel</span> (temps et quantités saisis) au <span class="mguide-hl">devis</span>, dossier par dossier. La section <span class="mguide-tag">Fiches et OF</span> de la barre latérale regroupe trois écrans : <strong>OF</strong> (import des PDF et rapprochement aux dossiers), <strong>Fiches techniques</strong>, et <strong>Scans d'OF</strong> (les OF terminés annotés par l'atelier).`,
        illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI"><text x="8" y="20" font-size="10" fill="var(--text)" font-weight="800">Rentabilité — DOS-4821</text><text x="18" y="44" font-size="9" fill="var(--muted)">Devis</text><rect x="60" y="34" width="140" height="14" rx="4" fill="var(--bg)" stroke="var(--border)"/><rect x="60" y="34" width="120" height="14" rx="4" fill="var(--accent)"/><text x="210" y="45" font-size="9" fill="var(--text2)">1 250 €</text><text x="18" y="66" font-size="9" fill="var(--muted)">Réel</text><rect x="60" y="56" width="140" height="14" rx="4" fill="var(--bg)" stroke="var(--border)"/><rect x="60" y="56" width="134" height="14" rx="4" fill="var(--ok,#34d399)"/><text x="210" y="67" font-size="9" fill="var(--text2)">1 390 €</text><line x1="8" y1="86" x2="332" y2="86" stroke="var(--border)"/><text x="8" y="106" font-size="10" fill="var(--text)" font-weight="800">OF</text><rect x="8" y="116" width="150" height="44" rx="8" fill="var(--card)" stroke="var(--border)"/><rect x="18" y="126" width="24" height="30" rx="4" fill="var(--accent-bg)"/><text x="34" y="145" font-size="11" fill="var(--accent)" text-anchor="middle" font-weight="800">PDF</text><text x="52" y="136" font-size="9" fill="var(--text)" font-weight="700">OF-2231.pdf</text><text x="52" y="150" font-size="8" fill="var(--muted)">rattaché à DOS-4821</text><rect x="170" y="116" width="162" height="44" rx="8" fill="var(--bg)" stroke="var(--border)" stroke-dasharray="4 3"/><text x="251" y="142" font-size="9" fill="var(--muted)" text-anchor="middle">Glissez un PDF pour l'importer</text></svg>`
      }
    ]},

    // PROD_VIEW_GUIDE pointait déjà vers 'myprod-tracabilite' alors que la
    // clé n'existait pas : le bouton d'aide de l'onglet Traçabilité ne
    // s'affichait donc jamais. Le guide est ajouté ici, et couvre les deux
    // sous-onglets — la vue par dossier et le traceur transversal.
    'myprod-tracabilite': { steps: [
      {
        icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><polyline points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>`,
        title: 'Traçabilité — deux façons de chercher',
        body: `Cet onglet répond à <strong>deux questions différentes</strong>. <span class="mguide-tag">Par dossier</span> répond à « qu'a consommé ce dossier ? ». <span class="mguide-tag">Traceur</span> répond à « où est passée cette matière ? » — et remonte aussi bien de la bobine vers le client que du bon de livraison vers le fournisseur.`,
        extra: `<div class="mguide-tasks"><div class="mguide-svc"><div class="mguide-svc-hd"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>Ce que vous pouvez faire ici</div><ul class="mguide-svc-list"><li>Vérifier qu'un dossier certifié a bien consommé de la matière FSC.</li><li>Retrouver toutes les expéditions issues d'un lot de bobines.</li><li>Sortir un PDF de chaîne complète pour un auditeur ou un client.</li></ul></div></div>`
      },
      {
        title: 'Le traceur : un seul champ, n\'importe quelle clé',
        body: `Collez ce que vous avez sous la main — un <span class="mguide-hl">n° d'OF</span>, un <span class="mguide-hl">code-barre de bobine</span>, un n° de lot <span class="mguide-tag">LOT-…</span>, une référence produit ou un <span class="mguide-hl">n° de BL</span>. Le traceur reconnaît la nature de la clé tout seul. Si la saisie est réellement ambiguë, il propose les correspondances au lieu de choisir à votre place.`,
        illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
          <rect x="8" y="10" width="240" height="28" rx="9" fill="var(--bg)" stroke="var(--accent)"/><text x="20" y="28" font-size="10" fill="var(--text2)">CB-001</text>
          <rect x="256" y="10" width="76" height="28" rx="9" fill="var(--accent)"/><text x="294" y="28" font-size="10" fill="#fff" text-anchor="middle" font-weight="700">Tracer</text>
          <g font-size="9">
            <circle cx="20" cy="60" r="5" fill="var(--accent)"/><rect x="34" y="48" width="298" height="24" rx="7" fill="var(--card)" stroke="var(--border)"/><text x="44" y="63" fill="var(--text)">Réception PAPETERIE X · FSC Mix</text>
            <circle cx="20" cy="92" r="5" fill="var(--warn,#fbbf24)"/><rect x="34" y="80" width="298" height="24" rx="7" fill="var(--card)" stroke="var(--border)"/><text x="44" y="95" fill="var(--text)">Dossier 9932314 · Cohesio 1</text>
            <circle cx="20" cy="124" r="5" fill="#a78bfa"/><rect x="34" y="112" width="298" height="24" rx="7" fill="var(--card)" stroke="var(--border)"/><text x="44" y="127" fill="var(--text)">Lot en stock A111 · 12 000 étiq.</text>
            <circle cx="20" cy="156" r="5" fill="var(--ok,#34d399)"/><rect x="34" y="144" width="298" height="22" rx="7" fill="var(--card)" stroke="var(--border)"/><text x="44" y="159" fill="var(--text)">BL-4471 · ALCYON · CEVA</text>
          </g>
          <line x1="20" y1="60" x2="20" y2="156" stroke="var(--border)" stroke-width="2"/>
        </svg>`
      },
      {
        title: 'Lire un résultat honnêtement',
        body: `Deux repères comptent plus que le reste. L'encadré <span class="mguide-hl">« Ce que cette chaîne ne démontre pas »</span> liste les ruptures : bobine non tracée, lot sans dossier, expédition non rattachée. Et l'étiquette <span class="mguide-tag">reconstitué</span> marque les liens <strong>déduits</strong> par rapprochement automatique sur l'historique ancien — ils sont affichés en pointillés et délavés. Ne les opposez pas à un auditeur sans les avoir vérifiés.`,
        extra: `<div class="mguide-tasks"><div class="mguide-svc"><div class="mguide-svc-hd"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/></svg>À retenir</div><ul class="mguide-svc-list"><li>Une chaîne sans rupture affichée est une chaîne démontrable.</li><li>Un lien « reconstitué » vient du rattrapage de l'historique, pas d'une saisie.</li><li>Les chaînes très larges sont tronquées — le traceur le signale.</li></ul></div></div>`
      },
      {
        title: 'Sortir le PDF d\'audit',
        body: `Le bouton <span class="mguide-tag">Export PDF</span> imprime la chaîne telle qu'elle est affichée, sans les commandes de recherche. C'est le document à joindre à une réponse d'audit FSC ou à une réclamation client. Les ruptures et les mentions « reconstitué » y figurent aussi : <strong>le PDF ne dit rien de plus que l'écran</strong>.`
      }
    ]},

    'myprod-production': { steps: [
      {
        icon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>`,
        title: 'Production',
        body: `L'onglet <strong>Production</strong> suit la production saisie par les opérateurs, sur trois sous-onglets : <span class="mguide-tag">KPIs</span>, <span class="mguide-tag">Saisies</span>, <span class="mguide-tag">Erreurs</span>. C'est le cœur du suivi quotidien.`,
        extra: `<div class="mguide-tasks"><div class="mguide-svc"><div class="mguide-svc-hd"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>Ce que vous pouvez faire ici</div><ul class="mguide-svc-list"><li>Corriger ou compléter une saisie de production.</li><li>Importer un lot de saisies.</li><li>Filtrer par période, opérateur ou dossier.</li></ul></div></div>`
      },
      {
        title: 'Saisies — corriger et importer',
        body: `Le sous-onglet <strong>Saisies</strong> liste les saisies opérateur. On y <span class="mguide-hl">corrige</span> une saisie erronée (crayon), on complète une valeur manquante, et on <span class="mguide-hl">importe</span> un lot via CSV. Chaque correction met à jour les KPIs.`,
        illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
          <text x="14" y="22" font-size="12" fill="var(--text)" font-weight="800">Saisies</text>
          <rect x="238" y="10" width="94" height="22" rx="7" fill="var(--accent)"/><text x="285" y="25" font-size="8" fill="#fff" text-anchor="middle" font-weight="700">Importer CSV</text>
          <rect x="14" y="40" width="318" height="20" rx="5" fill="var(--bg)" stroke="var(--border)"/><text x="22" y="54" font-size="8" fill="var(--muted)">Date</text><text x="96" y="54" font-size="8" fill="var(--muted)">Opérateur</text><text x="184" y="54" font-size="8" fill="var(--muted)">Dossier</text><text x="262" y="54" font-size="8" fill="var(--muted)">Durée</text>
          <g font-size="8"><rect x="14" y="64" width="318" height="24" rx="5" fill="var(--card)" stroke="var(--border)"/><text x="22" y="79" fill="var(--text2)">14/07</text><text x="96" y="79" fill="var(--text2)">M. Dupont</text><text x="184" y="79" fill="var(--text2)">DOS-4821</text><text x="262" y="79" fill="var(--text)">2.50 h</text><rect x="304" y="68" width="22" height="16" rx="4" fill="var(--accent-bg)"/><path d="M310 78 l4 -4 2 2 -4 4 -2 0 0 -2z" fill="var(--accent)"/></g>
          <g font-size="8"><rect x="14" y="92" width="318" height="24" rx="5" fill="var(--card)" stroke="var(--border)"/><text x="22" y="107" fill="var(--text2)">14/07</text><text x="96" y="107" fill="var(--text2)">A. Martin</text><text x="184" y="107" fill="var(--text2)">DOS-4822</text><text x="262" y="107" fill="var(--text)">1.20 h</text><rect x="304" y="96" width="22" height="16" rx="4" fill="var(--accent-bg)"/><path d="M310 106 l4 -4 2 2 -4 4 -2 0 0 -2z" fill="var(--accent)"/></g>
          <g font-size="8"><rect x="14" y="120" width="318" height="24" rx="5" fill="rgba(248,113,113,.08)" stroke="var(--danger,#f87171)"/><text x="22" y="135" fill="var(--text2)">13/07</text><text x="96" y="135" fill="var(--text2)">M. Dupont</text><text x="184" y="135" fill="var(--text2)">DOS-4790</text><text x="262" y="135" fill="var(--danger,#f87171)" font-weight="700">— à corriger</text></g>
          <text x="14" y="162" font-size="9" fill="var(--muted)">Cliquez le crayon pour corriger une saisie · Importer CSV pour un lot.</text>
        </svg>`
      },
      {
        title: 'KPIs et erreurs de saisie',
        body: `Le sous-onglet <strong>KPIs</strong> agrège temps, métrage, vitesse et <span class="mguide-hl">qualité de saisie</span> (Sanity Score). Le sous-onglet <strong>Erreurs</strong> liste les incidents à corriger. C'est ici que la direction et la fabrication suivent la performance de production.`,
        illu: `<svg viewBox="0 0 340 172" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI">
          <rect x="8" y="8" width="74" height="22" rx="6" fill="var(--accent)"/><text x="45" y="23" font-size="10" fill="#fff" font-weight="700" text-anchor="middle">KPIs</text>
          <rect x="86" y="8" width="74" height="22" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="123" y="23" font-size="10" fill="var(--text2)" text-anchor="middle">Saisies</text>
          <rect x="164" y="8" width="74" height="22" rx="6" fill="var(--card)" stroke="var(--border)"/><text x="201" y="23" font-size="10" fill="var(--text2)" text-anchor="middle">Erreurs</text>
          <rect x="8" y="40" width="102" height="46" rx="9" fill="var(--card)" stroke="var(--border)"/><text x="18" y="57" font-size="9" fill="var(--muted)">Dossiers produits</text><text x="18" y="78" font-size="16" fill="var(--accent)" font-weight="800">42</text>
          <rect x="118" y="40" width="102" height="46" rx="9" fill="var(--card)" stroke="var(--border)"/><text x="128" y="57" font-size="9" fill="var(--muted)">Métrage</text><text x="128" y="78" font-size="15" fill="var(--text)" font-weight="800">128 500 m</text>
          <rect x="228" y="40" width="104" height="46" rx="9" fill="var(--card)" stroke="var(--border)"/><text x="238" y="57" font-size="9" fill="var(--muted)">Vitesse</text><text x="238" y="78" font-size="15" fill="var(--text)" font-weight="800">210 m/min</text>
          <rect x="8" y="94" width="324" height="66" rx="9" fill="var(--bg)" stroke="var(--border)"/>
          <text x="18" y="112" font-size="9" fill="var(--muted)">Qualité de saisie — Sanity Score</text>
          <rect x="18" y="120" width="96" height="30" rx="7" fill="rgba(248,113,113,.12)" stroke="var(--danger,#f87171)"/><text x="66" y="132" font-size="8" fill="var(--danger,#f87171)" text-anchor="middle">Critique</text><text x="66" y="146" font-size="13" fill="var(--danger,#f87171)" text-anchor="middle" font-weight="800">1</text>
          <rect x="122" y="120" width="96" height="30" rx="7" fill="rgba(251,191,36,.14)" stroke="var(--warn,#fbbf24)"/><text x="170" y="132" font-size="8" fill="var(--warn,#fbbf24)" text-anchor="middle">Attention</text><text x="170" y="146" font-size="13" fill="var(--warn,#fbbf24)" text-anchor="middle" font-weight="800">6</text>
          <rect x="226" y="120" width="98" height="30" rx="7" fill="rgba(52,211,153,.14)" stroke="var(--ok,#34d399)"/><text x="275" y="132" font-size="8" fill="var(--ok,#34d399)" text-anchor="middle">Normal</text><text x="275" y="146" font-size="13" fill="var(--ok,#34d399)" text-anchor="middle" font-weight="800">318</text>
        </svg>`
      }
    ]}
  };

  function initProdGuides(role){
    try{
      if(!window.MySifaGuides) return Promise.resolve();
      MySifaGuides.configure({role: role || ''});
      MySifaGuides.registerMany(PROD_GUIDES);
      return MySifaGuides.boot();
    }catch(e){ return Promise.resolve(); }
  }

  function prodMaybeAutoOpenGuide(){
    try{
      if(!window.MySifaGuides) return;
      var k = PROD_VIEW_GUIDE[S.page];
      if(k) MySifaGuides.autoOpen(k);
    }catch(e){}
  }

  window.__MYSIFA_PROD_STANDALONE__ = {
    stage: '2l',
    description: 'Section Fiches et OF (OF, fiches techniques, scans)',
    loadedAt: new Date().toISOString(),
  };
  window.__prodCore = {
    API, authEpoch, isAuthMePath, apiDetailMsg,
    escHtml, escAttr, api, getYesterday,
    S, set, toast, showToast,
    updateFaviconBadge, refreshAlertsBadge, startAlertsBadgePolling, shouldRefreshAlertsFromApi,
    closeSidebar, toggleSidebar,
    h, icon, iconEl, sidebarUserChip,
    fN, fD, fDSecs, opName, fMin,
    isAdmin, canViewAllProd, isComptaPlanning, canPlanningNav, isFab, isFabrication, isCommercial, isSuperAdmin,
    ROLE_LABELS, ROLE_BADGE,
    canAccessOfTab,
    checkAuth, doLogin, doLogout, nav,
    renderLogin, renderSidebar, render,
    buildParams, loadFilters, loadHist, loadProd, loadMachineStatus,
    loadImports, loadDos, loadMachines, loadRentPlanning, loadSaisies, loadDevis,
    renderProdPage, renderProdKpis,
    startMachineStatusPolling, stopMachineStatusPolling, updateMachineStatusDOM,
    formatJourLabel, prodSynthPeriodLabel, prodSynthDisplayKey,
    prodSynthFilterSessions, prodSynthTotals, prodSynthCleanClient,
    closeProdSynthModal, openProdSynthDetail, makeProdSynthKeyCell,
    applyF, makeDateSelect, makeDateInput, renderFilters,
    renderDossierFilterChipsRow, makeMultiSelect, syncDossierFilterSuggest,
    pickDossierFilter, removeDossierFilter, makeDossierFilterSearch,
    renderSanity, renderSanityEventsBlock, openSanityExplication,
    saveSaisie, addSaisie, upload, deleteImport, exportBlob,
    renderHist, renderSaisies, renderSaisiesWithImport, renderImport,
    pushUndo, doUndo, doRedo, applyUndo,
    buildSaisieForm, openAddModal, openEditModal,
    bulkDelete, openFictifReassignModal,
    createDos, updStatut,
    loadComparaison, uploadDevis, saveDevis, linkDossiers, deleteDevis,
    renderDos, renderDevisForm, renderComparaison, renderLiaisonDossiers,
    renderRentabilite, renderRentPilotage, renderRentDossiers, renderRentDevis,
    renderRentPanneau, ouvrirDevisModal, fermerDevisModal, loadRentLinks,
    rentEnsureLinks, rentSaveLinks,
    rentLoadComparaison, rentSuggestNoDossiers, rentSetGardeFocus,
    rentFmtFormat, rentEtat, rentGroupes, rentPastille,
    renderSuivi,
    loadTracabilite, loadTracabiliteDossier,
    renderTracabilite, renderTracabiliteDossiersVue, renderTracabiliteDossierDetail,
    renderTraceur, traceurOuvrir, traceurRechercher,
    openFscRapportModal, openTracMatieresEditModal, closeTracMatieresEditModal,
    tracResolveMachineId,
    prodOfFmtDate, prodOfStatutLabel, prodOfStatutClass,
    loadOfImports, loadFiches, loadPendingOfCount, loadPendingOfMappings,
    submitOfMapping, submitOfMappingMulti, loadDossiersSansOf,
    searchOfsForAttach, attachOfsToDossier, toggleAttachOfPicker,
    renderDossiersSansOfTab, renderPendingOfMappingsTab,
    exportFichesCsv, exportOfCsv,
    openOfEditModal, closeOfEditModal, saveOfEdit, renderOfEditModal,
    openFicheEditModal, closeFicheEditModal, saveFicheEdit, renderFicheEditModal,
    openOfImportModal, closeOfImportModal, ofHandlePdfFile,
    ofValidateImport, ofDeleteImport, renderOfImportModal,
    renderPaginationBar, renderOfTab, renderFichesTab, renderOfPage,
    loadFichesOrphelines, renderFichesOrphelinesTab, renderFichesPage,
  };

  console.info('[mysifa_prod_core] fiches + OF charges - etape 2l (final)', {
    helpers: Object.keys(window.__prodCore).length,
    stateFields: Object.keys(S).length,
  });

  // ── Bascule portrait <-> bureau ────────────────────────────────────
  // Le portrait n'est pas une largeur, c'est une autre mise en page : la
  // barre de filtres, les tableaux et le statut machines changent de
  // nature. On redessine une fois, au franchissement du seuil.
  (function(){
    try{
      const mq = window.matchMedia(MPM_MQ);
      const onChange = function(){
        try{ closeMpmFiltres(); }catch(e){}
        if(S.user) render();
      };
      if(mq.addEventListener) mq.addEventListener('change', onChange);
      else if(mq.addListener) mq.addListener(onChange);
    }catch(e){}
  })();

  // ── Bootstrap : declenche checkAuth au chargement ──────────────────
  if(document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', () => { checkAuth().catch(() => {}); });
  }else{
    checkAuth().catch(() => {});
  }
})();

