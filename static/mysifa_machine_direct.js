/*
 * MySifa — Données machine en direct (OPC UA).
 *
 * Une carte par source qui envoie. En tête, le suivi du poste (état, TRS,
 * indicateurs, frise : static/mysifa_machine_suivi.js) ; replié dessous, le
 * détail de l'automate puis le journal. Détail : état (en production, à l'arrêt, automate
 * injoignable, collecteur muet), vitesse, tuiles choisies dans Paramètres ›
 * Machines › Données automate, alarmes actives. Relu toutes les 3 s tant que
 * la vue est affichée et l'onglet visible ; s'arrête seul quand elle quitte
 * la page.
 *
 *   MySifaMachineDirect.vue({machine})  élément durable (un seul, réutilisé
 *       d'un rendu à l'autre) ; `machine` : nom de la machine à mettre en tête.
 *
 * Sous chaque carte : le poste en cours — conducteur et dossier, que le
 * conducteur déclare ici (arrivée, départ, changement de dossier) ou que la
 * saisie de production donne, la plus récente information l'emportant — avec
 * le bilan du dossier (temps de production, d'arrêt, de
 * calage, mètres, vitesse en marche et vitesse effective) puis le journal de
 * marche du jour, découpé par la machine elle-même : production, arrêt,
 * calage, sans données. Un arrêt se qualifie (cause + contexte) au clic ; la
 * qualification reste dans la base machine, rien n'est écrit dans la saisie.
 * Ce bloc garde son DOM d'un rafraîchissement à l'autre (jour choisi, ligne
 * ouverte, brouillon) et se relit toutes les 30 s quand il montre aujourd'hui.
 *
 * API : GET /api/machine/direct, GET /api/machine/journal,
 * POST /api/machine/journal/qualifier, /declarer, /declaration/retirer
 * (app/routers/machine_direct.py).
 * Tout le texte venant de l'automate ou de Paramètres passe par textContent.
 * Étude : docs/donnees-machine-opcua.md.
 */
(function (global) {
  "use strict";

  var PERIODE_MS = 3000;
  var ARRETS_PERIODE_MS = 30000;
  var SVG = "http://www.w3.org/2000/svg";
  var ICONES = {
    alerte: '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><path d="M12 9v4M12 17h.01"/>',
    ok: '<path d="M20 6 9 17l-5-5"/>',
    poste: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
    gauche: '<path d="m15 18-6-6 6-6"/>',
    droite: '<path d="m9 18 6-6-6-6"/>',
    chevron: '<path d="m6 9 6 6 6-6"/>',
  };
  var STATUTS = {
    production: { lib: "En production", cls: "md-st-prod" },
    arret: { lib: "À l'arrêt", cls: "md-st-arret" },
    connecte: { lib: "Connecté", cls: "md-st-prod" },
    automate_injoignable: { lib: "Automate injoignable", cls: "md-st-panne" },
    collecteur_muet: { lib: "Collecteur muet", cls: "md-st-muet" },
    jamais: { lib: "Aucune donnée reçue", cls: "md-st-muet" },
  };

  var E = {
    el: null, machine: "", data: null, erreur: null, minuteur: null, chargement: false,
    msg: null, grille: null, cartes: {},   // cartes[source_id] = {el, haut, arrets, pied, statut}
  };

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }
  function icone(nom, taille) {
    var s = document.createElementNS(SVG, "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("width", taille || 14);
    s.setAttribute("height", taille || 14);
    s.setAttribute("fill", "none");
    s.setAttribute("stroke", "currentColor");
    s.setAttribute("stroke-width", "2");
    s.setAttribute("stroke-linecap", "round");
    s.setAttribute("stroke-linejoin", "round");
    s.setAttribute("aria-hidden", "true");
    s.innerHTML = ICONES[nom] || "";   // tracés constants ci-dessus
    return s;
  }

  function nombre(v, dec) {
    if (v === null || v === undefined || v === "") return "—";
    if (typeof v === "boolean") return v ? "Oui" : "Non";
    var n = Number(v);
    if (!isFinite(n)) return String(v);
    if (dec === null || dec === undefined) dec = Number.isInteger(n) ? 0 : 1;
    return n.toLocaleString("fr-FR", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }
  function heure(ms) {
    if (!ms) return "";
    return new Date(ms).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  }
  function duree(s) {
    if (s === null || s === undefined) return "";
    if (s < 60) return "il y a " + s + " s";
    if (s < 3600) return "il y a " + Math.round(s / 60) + " min";
    if (s < 86400) return "il y a " + Math.round(s / 3600) + " h";
    return "il y a " + Math.round(s / 86400) + " j";
  }

  async function charger() {
    if (E.chargement) return;
    E.chargement = true;
    try {
      var r = await fetch("/api/machine/direct", { credentials: "include", cache: "no-store" });
      var j = null;
      try { j = await r.json(); } catch (e) { j = null; }
      if (!r.ok) {
        E.erreur = (j && j.detail) || ("Lecture impossible (" + r.status + ").");
      } else {
        E.data = j.sources || [];
        E.erreur = null;
      }
    } catch (e) {
      E.erreur = "MySifa injoignable — nouvel essai dans quelques secondes.";
    } finally {
      E.chargement = false;
    }
    rendre();
  }

  function attache() {
    return E.el && document.body.contains(E.el);
  }
  function tic() {
    if (!attache()) { arreter(); return; }
    if (!document.hidden) charger();
  }
  function demarrer() {
    if (E.minuteur) return;
    E.minuteur = setInterval(tic, PERIODE_MS);
  }
  function arreter() {
    if (E.minuteur) clearInterval(E.minuteur);
    E.minuteur = null;
  }

  function tuile(t, muet) {
    var c = el("div", "md-tuile" + (muet ? " md-muet" : ""));
    c.appendChild(el("div", "md-tuile-lib", t.libelle));
    var v = el("div", "md-tuile-val");
    if (t.cible !== null && t.cible !== undefined && Number(t.cible) > 0) {
      v.appendChild(el("span", null, nombre(t.valeur, t.decimales)));
      v.appendChild(el("span", "md-tuile-cible", " / " + nombre(t.cible, t.decimales)));
      if (t.unite) v.appendChild(el("span", "md-tuile-unite", " " + t.unite));
      c.appendChild(v);
      var barre = el("div", "md-barre");
      var p = el("div", "md-barre-plein");
      var pct = Math.max(0, Math.min(100, 100 * Number(t.valeur || 0) / Number(t.cible)));
      p.style.width = pct.toFixed(1) + "%";
      barre.appendChild(p);
      c.appendChild(barre);
    } else {
      v.appendChild(el("span", null, nombre(t.valeur, t.decimales)));
      if (t.unite) v.appendChild(el("span", "md-tuile-unite", " " + t.unite));
      c.appendChild(v);
    }
    return c;
  }

  // Compteurs du dossier en cours dans la carte : le bilan du journal (relu
  // toutes les 30 s), plus ce que les compteurs de l'automate ont avancé
  // depuis (carte relue toutes les 3 s).
  function compteursCarte(s, cible, d, muet) {
    var x = d && d.dossier;
    var bl = x && x.bilan;
    var c = bl && bl.compteurs;
    if (!x || !x.no_dossier || !c || (c.metres == null && c.levees == null)) return;
    function vivant(valeur, releve, unite) {
      if (valeur == null || !bl.en_cours || muet || releve == null) return valeur;
      var t = (s.tuiles || []).filter(function (u) { return u.role === "compteur" && u.unite === unite; })[0];
      if (!t || t.valeur == null || Number(t.valeur) < releve) return valeur;
      return valeur + Number(t.valeur) - releve;
    }
    var metres = vivant(c.metres, c.releve_metres, "m");
    var levees = vivant(c.levees, c.releve_levees, "levées");
    var bloc = el("div", "md-carte-dossier");
    bloc.appendChild(el("div", "md-carte-dossier-titre", "Dossier " + x.no_dossier + " · depuis le " + bl.debut
      + (bl.en_cours ? "" : x.clos ? " · terminé" : " · interrompu")));
    var g = el("div", "md-tuiles");
    if (metres != null) {
      var tm = tuile({ libelle: "Mètres du dossier", valeur: Math.round(metres), unite: "m", decimales: 0 }, muet);
      if (c.compteur_debut != null) tm.title = "Compteur au début : " + nombre(c.compteur_debut, 0) + " m. Calage compris, tous les passages du dossier.";
      g.appendChild(tm);
    }
    if (levees != null) g.appendChild(tuile({ libelle: "Levées", valeur: Math.round(levees), unite: "", decimales: 0 }, muet));
    if (levees != null && c.fronts) {
      var tb = tuile({ libelle: "Bobines", valeur: Math.round(levees) * c.fronts, unite: "", decimales: 0 }, muet);
      tb.title = "Levées × " + c.fronts + " fronts (fiche technique).";
      g.appendChild(tb);
    }
    bloc.appendChild(g);
    cible.appendChild(bloc);
  }

  function haut(s, cible, d) {
    var st = STATUTS[s.statut] || STATUTS.jamais;
    var muet = s.statut === "collecteur_muet" || s.statut === "jamais";
    vider(cible);

    var tete = el("div", "md-tete");
    var titre = el("div", "md-titre");
    titre.appendChild(el("div", "md-machine", s.machine));
    titre.appendChild(el("div", "md-source", s.source));
    tete.appendChild(titre);
    var pastille = el("span", "md-statut " + st.cls);
    pastille.appendChild(el("span", "md-point"));
    pastille.appendChild(el("span", null, st.lib));
    tete.appendChild(pastille);
    cible.appendChild(tete);

    var corps = el("div", "md-corps");
    var vit = el("div", "md-vitesse" + (muet ? " md-muet" : ""));
    if (s.vitesse) {
      vit.appendChild(el("span", "md-vitesse-val", nombre(s.vitesse.valeur, 0)));
      vit.appendChild(el("span", "md-vitesse-unite", s.vitesse.unite || ""));
    }
    corps.appendChild(vit);
    var grille = el("div", "md-tuiles");
    (s.tuiles || []).forEach(function (t) {
      if (s.vitesse && t.role === "vitesse") return;
      grille.appendChild(tuile(t, muet));
    });
    if (grille.childNodes.length) corps.appendChild(grille);
    compteursCarte(s, corps, d, muet);
    cible.appendChild(corps);

    var al = el("div", "md-alarmes");
    var liste = s.alarmes || [];
    if (!liste.length) {
      var rien = el("div", "md-alarme-aucune");
      rien.appendChild(icone("ok", 14));
      rien.appendChild(el("span", null, muet ? "Alarmes inconnues tant que le collecteur est muet" : "Aucune alarme"));
      al.appendChild(rien);
    } else {
      liste.forEach(function (a) {
        var l = el("div", "md-alarme " + (a.role === "alarme" ? "md-alarme-rouge" : "md-alarme-orange"));
        l.appendChild(icone("alerte", 14));
        l.appendChild(el("span", "md-alarme-lib", a.libelle));
        if (a.ts_ms) l.appendChild(el("span", "md-alarme-depuis", "depuis " + heure(a.ts_ms)));
        al.appendChild(l);
      });
    }
    cible.appendChild(al);
    return st;
  }

  function pied(s, cible) {
    vider(cible);
    cible.appendChild(icone("poste", 13));
    var col = s.collecteur;
    var txt = col
      ? (col.poste || "Collecteur") + " · reçu " + duree(col.age_s) + (col.version ? " · v" + col.version : "")
      : "Aucun collecteur n'a encore envoyé pour cette source.";
    cible.appendChild(el("span", null, txt));
    cible.title = col && col.dernier_envoi ? "Dernier envoi : " + col.dernier_envoi.replace("T", " ") : "";
  }

  function vider(n) { while (n.firstChild) n.removeChild(n.firstChild); }

  // ─── Arrêts du jour ─────────────────────────────────────────────
  function aujourdhui() {
    var d = new Date();
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }
  function decaler(jour, n) {
    var p = jour.split("-");
    var d = new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]) + n);
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }
  function longueur(s) {
    s = Math.max(0, Math.round(s || 0));
    if (s < 60) return s + " s";
    var m = Math.round(s / 60);
    if (m < 60) return m + " min";
    return Math.floor(m / 60) + " h " + String(m % 60).padStart(2, "0");
  }

  var TYPES_SEG = {
    production: { lib: "Production", cls: "md-seg-prod" },
    arret: { lib: "Arrêt", cls: "md-seg-arret" },
    calage: { lib: "Calage", cls: "md-seg-calage" },
    changement: { lib: "Changement de dossier", cls: "md-seg-changement" },
    hors_poste: { lib: "Hors poste", cls: "md-seg-hors" },
    trou: { lib: "Sans données", cls: "md-seg-trou" },
  };
  var DEF_MARCHE = "Mètres produits ÷ temps où la machine tourne (micro-arrêts retirés).";
  var DEF_EFFECTIVE = "Mètres produits ÷ temps de production et d'arrêts de chaque passage du dossier, additionnés. Calage, changement de dossier, nuit entre deux passages et périodes sans données non comptés.";

  function blocArrets(sid) {
    var b = { sid: sid, jour: aujourdhui(), data: null, erreur: null, ouverts: {}, charge: 0, chargement: false,
              brouillons: {}, message: null, envoi: false, differe: false };
    b.el = el("div", "md-arrets");
    b.dossier = el("div", "md-saisie");
    b.el.appendChild(b.dossier);
    var tete = el("div", "md-arrets-tete");
    tete.appendChild(el("div", "md-arrets-titre", "Journal de marche"));
    var nav = el("div", "md-arrets-nav");
    var prec = el("button", "md-nav-btn");
    prec.type = "button";
    prec.setAttribute("aria-label", "Jour précédent");
    prec.title = "Jour précédent";
    prec.appendChild(icone("gauche", 14));
    var date = el("input", "md-arrets-date");
    date.type = "date";
    date.setAttribute("aria-label", "Jour affiché");
    var suiv = el("button", "md-nav-btn");
    suiv.type = "button";
    suiv.setAttribute("aria-label", "Jour suivant");
    suiv.title = "Jour suivant";
    suiv.appendChild(icone("droite", 14));
    nav.appendChild(prec); nav.appendChild(date); nav.appendChild(suiv);
    tete.appendChild(nav);
    b.el.appendChild(tete);
    b.resume = el("div", "md-arrets-resume");
    b.liste = el("div", "md-arrets-liste");
    b.el.appendChild(b.resume);
    b.el.appendChild(b.liste);
    b.date = date; b.suiv = suiv;

    function aller(jour) {
      if (!jour || jour > aujourdhui()) return;
      b.jour = jour; b.data = null; b.ouverts = {};
      rendreArrets(b);
      chargerArrets(b);
    }
    prec.addEventListener("click", function () { aller(decaler(b.jour, -1)); });
    suiv.addEventListener("click", function () { aller(decaler(b.jour, 1)); });
    date.addEventListener("change", function () { aller(date.value); });
    // Un rechargement pendant une saisie (liste de codes ouverte, commentaire
    // en cours) la perdrait : le rendu attend que le focus quitte le champ.
    b.el.addEventListener("focusout", function () {
      setTimeout(function () { if (b.differe && !champActif(b)) { b.differe = false; rendreArrets(b); } }, 0);
    });
    rendreArrets(b);
    chargerArrets(b);
    return b;
  }

  async function chargerArrets(b) {
    if (b.chargement) return;
    b.chargement = true;
    var jour = b.jour;
    try {
      var r = await fetch("/api/machine/journal?source_id=" + encodeURIComponent(b.sid) + "&jour=" + encodeURIComponent(jour),
        { credentials: "include", cache: "no-store" });
      var j = null;
      try { j = await r.json(); } catch (e) { j = null; }
      if (jour !== b.jour) return;          // jour changé pendant la lecture
      if (!r.ok) b.erreur = (j && j.detail) || ("Lecture du journal impossible (" + r.status + ").");
      else { b.data = j; b.erreur = null; }
    } catch (e) {
      if (jour === b.jour) b.erreur = "Journal illisible pour le moment — nouvel essai dans 30 s.";
    } finally {
      b.chargement = false;
      b.charge = Date.now();
    }
    rendreArrets(b);
  }

  function puce(txt, cls, titre) {
    var p = el("span", "md-puce" + (cls ? " " + cls : ""), txt);
    if (titre) p.title = titre;
    return p;
  }

  function champActif(b) {
    var a = document.activeElement;
    return !!(a && (a.tagName === "SELECT" || a.tagName === "INPUT" || a.tagName === "TEXTAREA")
      && a.type !== "date" && b.el.contains(a));
  }

  async function poster(url, corps) {
    var r = await fetch(url, { method: "POST", credentials: "include", cache: "no-store",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps) });
    var j = null;
    try { j = await r.json(); } catch (e) { j = null; }
    if (!r.ok) {
      var d = j && j.detail;
      throw new Error(typeof d === "string" ? d : ("Enregistrement impossible (" + r.status + ")."));
    }
    return j;
  }

  async function enregistrer(b, seg, code, commentaire) {
    if (b.envoi) return;
    b.envoi = true; b.message = null;
    rendreArrets(b);
    try {
      await poster("/api/machine/journal/qualifier",
        { source_id: b.sid, evenement_id: seg.evenement_id, evenement_ids: seg.evenements || [],
          code: code, commentaire: commentaire });
      delete b.brouillons[seg.evenement_id];
      b.message = { ok: true, texte: code ? "Arrêt de " + seg.debut.slice(0, 5) + " qualifié." : "Qualification retirée." };
    } catch (e) {
      b.message = { ok: false, texte: e.message };
    } finally {
      b.envoi = false;
    }
    rendreArrets(b, true);
    chargerArrets(b);
  }

  // Pastilles d'un bilan (jour ou dossier).
  // `dossier` : bilan d'un dossier (la vitesse effective n'a de sens que là).
  function bilan(cible, t, seuil, dossier) {
    if (!t) return;
    cible.appendChild(puce("Production " + longueur(t.production_s), "md-puce-prod",
      "Temps où la machine tourne, micro-arrêts compris (" + longueur(t.micro_s) + ")."));
    cible.appendChild(puce("Arrêts " + longueur(t.arret_s) + (t.arrets_nb ? " (" + t.arrets_nb + ")" : ""),
      t.arret_s ? "md-puce-warn" : "md-puce-muet",
      "Arrêts d'au moins " + seuil + " et micro-arrêts. Entre parenthèses : arrêts qui ont leur ligne."));
    if (t.calage_s) cible.appendChild(puce("Calage " + longueur(t.calage_s), "md-puce-calage",
      "Du début d'un nouveau dossier à la première marche stable (sans interruption, compteur qui avance) : essais de marche compris."));
    if (t.changement_s) cible.appendChild(puce("Changement de dossier " + longueur(t.changement_s), "md-puce-calage",
      "Entre la clôture d'un dossier et le début du suivant, conducteur en poste."));
    if (t.hors_poste_s) cible.appendChild(puce("Hors poste " + longueur(t.hors_poste_s), "md-puce-muet",
      "Machine à l'arrêt, personne en poste et aucun dossier en cours (nuit, week-end) : ni un arrêt, ni compté."));
    if (t.sans_donnees_s) cible.appendChild(puce("Sans données " + longueur(t.sans_donnees_s), "md-puce-muet",
      "Le collecteur ne lisait pas l'automate : ni production, ni arrêt."));
    if (t.metres != null) cible.appendChild(puce(nombre(t.metres, 0) + " m", "", "Mètres comptés par la machine en production."));
    if (t.vitesse_en_marche != null) cible.appendChild(puce("En marche " + nombre(t.vitesse_en_marche, 0) + " m/min", "", "Vitesse en marche : " + DEF_MARCHE));
    if (dossier && t.vitesse_effective != null) cible.appendChild(puce("Effective " + nombre(t.vitesse_effective, 0) + " m/min", "md-puce-fort",
      "Vitesse effective : " + DEF_EFFECTIVE + (dossier.passages ? "\n" + dossier.passages.map(function (x) {
        return x.debut + " → " + (x.fin ? x.fin.slice(-5) : "en cours") + " (" + longueur(x.duree_s) + ")";
      }).join("\n") : "")));
    if (t.a_qualifier) cible.appendChild(puce(t.a_qualifier + " à qualifier", "md-puce-warn",
      "Arrêts sans cause"
      + (seuilSaisie != null ? " d'au moins " + longueur(seuilSaisie) : "")
      + " : ni saisie du conducteur, ni qualification ici. Les plus courts restent dans le journal sans être réclamés."));
  }

  // Durée à partir de laquelle un arrêt est à saisir (dernier journal lu).
  var seuilSaisie = null;

  // Compteurs de la machine sur les passages du dossier (calage compris).
  function puceCompteurs(cible, c) {
    if (!c) return;
    if (c.metres != null) cible.appendChild(puce(nombre(c.metres, 0) + " m au compteur", "",
      "Compteur de la machine depuis le début du dossier, calage compris" + (c.compteur_debut != null
        ? " : " + nombre(c.compteur_debut, 0) + " m au début." : ".")));
    if (c.levees != null) cible.appendChild(puce(nombre(c.levees, 0) + " levée" + (c.levees > 1 ? "s" : ""), "",
      "Coupes automatiques de la tourelle depuis le début du dossier."));
    if (c.bobines != null) cible.appendChild(puce(nombre(c.bobines, 0) + " bobines", "",
      nombre(c.levees, 0) + " levées × " + c.fronts + " fronts (fiche technique)."));
  }

  var LIB_DECL = { arrivee: "Arrivée", depart: "Départ", dossier: "Dossier", fin: "Dossier terminé" };
  var FEM_DECL = { arrivee: true };

  // État d'un dossier en quelques mots.
  function etatDossier(x) {
    if (x.en_cours) return "en cours";
    return x.clos ? "terminé" : "interrompu";
  }

  function texteBilan(x) {
    var n = x.passages.length;
    return n + " passage" + (n > 1 ? "s" : "") + " depuis le " + x.debut + " · " + longueur(x.duree_s);
  }

  function rendreDossier(b, d) {
    var z = b.dossier;
    vider(z);
    z.hidden = true;
    if (!d || b.jour !== aujourdhui()) return;
    z.hidden = false;
    var s = d.dossier || {};
    var tete = el("div", "md-poste-tete");
    tete.appendChild(el("div", "md-arrets-titre", "Poste en cours"));
    var actions = el("div", "md-poste-actions");
    [["arrivee", "Arrivée"], ["depart", "Départ"], ["dossier", "Changer de dossier"], ["fin", "Dossier terminé"]].forEach(function (x) {
      var bt = el("button", "md-bouton md-bouton-discret" + (b.poste === x[0] ? " md-bouton-actif" : ""), x[1]);
      bt.type = "button";
      var bloque = (x[0] === "depart" && !s.conducteur) ? "Aucun conducteur en poste."
        : (x[0] === "fin" && (!s.no_dossier || s.clos)) ? "Aucun dossier à terminer." : "";
      bt.disabled = b.envoi || !!bloque;
      bt.title = bloque || (x[0] === "fin" ? "Le dossier est clôturé : un prochain passage du même numéro repartira de zéro."
        : x[0] === "depart" ? "Interrompt le dossier en cours ; l'arrivée suivante le reprend." : "");
      bt.addEventListener("click", function () {
        b.poste = b.poste === x[0] ? null : x[0];
        b.posteBrouillon = { texte: "", heure: "" };
        rendreArrets(b);
        var champ = b.dossier.querySelector(".md-poste-form input[type=text]");
        if (champ) champ.focus();
      });
      actions.appendChild(bt);
    });
    tete.appendChild(actions);
    z.appendChild(tete);

    var l1 = el("div", "md-saisie-ligne");
    l1.appendChild(el("span", "md-saisie-op", s.no_dossier ? "Dossier " + s.no_dossier : "Aucun dossier"));
    var meta = [];
    var bl = s.bilan;
    if (s.no_dossier) meta.push(s.actif ? "en cours" : s.clos ? "terminé" : "interrompu");
    if (bl) meta.push(texteBilan(bl));
    meta.push(s.conducteur ? s.conducteur + (s.conducteur_depuis ? " depuis " + s.conducteur_depuis : "") : "aucun conducteur en poste");
    var m = el("span", "md-saisie-meta", meta.join(" · "));
    m.title = "Dossier " + (s.dossier_origine === "declaration" ? "déclaré ici" : s.dossier_origine === "saisie" ? "lu dans la saisie de production" : "inconnu")
      + ", conducteur " + (s.conducteur_origine === "declaration" ? "déclaré ici" : s.conducteur_origine === "saisie" ? "lu dans la saisie de production" : "inconnu")
      + ". La plus récente des deux l'emporte." + (s.operation ? "\nDernière saisie : " + s.operation : "");
    l1.appendChild(m);
    z.appendChild(l1);
    if (b.poste) z.appendChild(formulairePoste(b, d));
    if (bl && bl.donnees_depuis) z.appendChild(el("div", "md-qualifier-apercu",
      "Données machine depuis le " + bl.donnees_depuis + " seulement : le début du dossier n'est pas compté."));
    if (bl && bl.totaux) {
      var p = el("div", "md-arrets-resume");
      bilan(p, bl.totaux, longueur(d.seuil_s), bl);
      puceCompteurs(p, bl.compteurs);
      z.appendChild(p);
    }
  }

  function formulairePoste(b, d) {
    var genre = b.poste;
    var s = d.dossier || {};
    var br = b.posteBrouillon || (b.posteBrouillon = { texte: "", heure: "" });
    var f = el("div", "md-qualifier-ligne md-poste-form");
    var champ = null;
    if (genre === "depart" || genre === "fin") {
      f.appendChild(el("span", "md-saisie-meta", genre === "depart" ? "Départ de " + s.conducteur : "Terminer le dossier " + s.no_dossier));
    } else {
      champ = el("input", "md-qualifier-com");
      champ.type = "text";
      champ.maxLength = 120;
      var liste = el("datalist");
      liste.id = "md-poste-" + b.sid + "-" + genre;
      var sug = d.suggestions || {};
      if (genre === "arrivee") {
        champ.placeholder = "Conducteur qui arrive";
        (sug.conducteurs || []).forEach(function (n) { var o = el("option"); o.value = n; liste.appendChild(o); });
      } else {
        champ.placeholder = "Numéro de dossier";
        (sug.dossiers || []).forEach(function (x) {
          var o = el("option"); o.value = x.no_dossier;
          o.label = (x.statut === "en_cours" ? "En cours · " : "") + (x.libelle || "");
          liste.appendChild(o);
        });
      }
      champ.setAttribute("list", liste.id);
      champ.setAttribute("aria-label", champ.placeholder);
      champ.value = br.texte;
      champ.addEventListener("input", function () { br.texte = champ.value; maj(); });
      f.appendChild(champ);
      f.appendChild(liste);
    }
    var h = el("input", "md-poste-heure");
    h.type = "time";
    h.value = br.heure;
    h.setAttribute("aria-label", "Heure (vide : maintenant)");
    h.title = "Vide : maintenant. Sinon une heure d'aujourd'hui, 12 h en arrière au plus.";
    h.addEventListener("input", function () { br.heure = h.value; });
    f.appendChild(h);
    var ok = el("button", "md-bouton", b.envoi ? "Enregistrement…" : "Enregistrer");
    ok.type = "button";
    function maj() { ok.disabled = b.envoi || (champ && !champ.value.trim()); }
    maj();
    ok.addEventListener("click", function () {
      var corps = { source_id: b.sid, type: genre, heure: h.value || "" };
      if (genre === "arrivee") corps.conducteur = champ.value;
      if (genre === "dossier") corps.no_dossier = champ.value;
      declarer(b, corps);
    });
    if (champ) champ.addEventListener("keydown", function (e) { if (e.key === "Enter" && !ok.disabled) { e.preventDefault(); ok.click(); } });
    var non = el("button", "md-bouton md-bouton-discret", "Annuler");
    non.type = "button";
    non.addEventListener("click", function () { b.poste = null; rendreArrets(b); });
    f.appendChild(ok);
    f.appendChild(non);
    var z = el("div", "md-poste-bloc");
    z.appendChild(f);
    z.appendChild(el("div", "md-qualifier-apercu",
      "Gardé dans le journal de la machine : rien n'est écrit dans la saisie de production."));
    return z;
  }

  async function declarer(b, corps) {
    if (b.envoi) return;
    b.envoi = true; b.message = null;
    if (document.activeElement && b.el.contains(document.activeElement)) document.activeElement.blur();
    rendreArrets(b);
    try {
      var j = await poster("/api/machine/journal/declarer", corps);
      var x = j.declaration;
      b.poste = null;
      b.message = { ok: true, texte: LIB_DECL[x.type] + " enregistré" + (FEM_DECL[x.type] ? "e" : "") + " à " + x.heure.slice(0, 5) + "." };
    } catch (e) {
      b.message = { ok: false, texte: e.message };
    } finally {
      b.envoi = false;
    }
    rendreArrets(b, true);
    chargerArrets(b);
  }

  async function retirer(b, x) {
    if (b.envoi) return;
    b.envoi = true; b.message = null;
    try {
      await poster("/api/machine/journal/declaration/retirer", { source_id: b.sid, id: x.id });
      b.message = { ok: true, texte: LIB_DECL[x.type] + " de " + x.heure.slice(0, 5) + " retiré" + (FEM_DECL[x.type] ? "e" : "") + "." };
    } catch (e) {
      b.message = { ok: false, texte: e.message };
    } finally {
      b.envoi = false;
      b.retrait = null;
    }
    rendreArrets(b, true);
    chargerArrets(b);
  }

  function ligneEvenement(b, e) {
    return e.decl ? ligneDeclaration(b, e.decl) : ligneSaisiePersonnel(e.saisie);
  }

  // Arrivée, départ, début ou fin de dossier saisis dans MyProd : un repère
  // dans le journal, pas une période.
  function ligneSaisiePersonnel(x) {
    var tr = el("tr", "md-jt-ligne md-jt-personnel");
    cellule(tr, "md-jt-heure", x.heure.slice(0, 5));
    var op = el("span");
    op.appendChild(el("span", "md-jt-type", "Saisie"));
    op.appendChild(el("span", "md-jt-cause", x.operation));
    cellule(tr, "md-jt-op", op);
    cellule(tr, "md-jt-duree", "");
    cellule(tr, null, x.conducteur || "—");
    cellule(tr, "md-jt-dos", x.dossier || "—");
    cellule(tr, "md-jt-n", "");
    cellule(tr, "md-jt-n", "");
    cellule(tr, "md-jt-com", "Saisie de production");
    cellule(tr, "md-jt-chev", null);
    tr.title = x.operation + " saisi par " + (x.conducteur || "?") + " à " + x.heure;
    return tr;
  }

  function ligneDeclaration(b, x) {
    var tr = el("tr", "md-jt-ligne md-jt-decl");
    cellule(tr, "md-jt-heure", x.heure.slice(0, 5));
    var op = el("span");
    op.appendChild(el("span", "md-jt-type", "Déclaration"));
    op.appendChild(el("span", "md-jt-cause", LIB_DECL[x.type]));
    cellule(tr, "md-jt-op", op);
    cellule(tr, "md-jt-duree", "");
    cellule(tr, null, x.type === "arrivee" || x.type === "depart" ? (x.conducteur || "—") : "—");
    cellule(tr, "md-jt-dos", x.type === "dossier" || x.type === "fin" ? x.no_dossier : "—");
    cellule(tr, "md-jt-n", "");
    cellule(tr, "md-jt-n", "");
    var com = cellule(tr, "md-jt-com", "Déclaré" + (FEM_DECL[x.type] ? "e" : "") + " ici par " + (x.par || "?"));
    cellule(tr, "md-jt-chev", null);
    tr.title = LIB_DECL[x.type] + " déclaré" + (FEM_DECL[x.type] ? "e" : "") + " par " + (x.par || "?")
      + " le " + String(x.le || "").replace("T", " à ").slice(0, 19);
    if (b.jour === aujourdhui()) {
      var conf = b.retrait === x.id;
      var bt = el("button", "md-bouton md-bouton-discret md-decl-retirer", conf ? "Confirmer le retrait" : "Retirer");
      bt.type = "button";
      bt.disabled = b.envoi;
      bt.addEventListener("click", function () {
        if (conf) retirer(b, x);
        else { b.retrait = x.id; rendreArrets(b); }
      });
      com.appendChild(document.createTextNode(" "));
      com.appendChild(bt);
    }
    return tr;
  }

  // `force` : après un enregistrement, le formulaire doit se refermer même si
  // un champ garde le focus.
  function rendreArrets(b, force) {
    if (!force && champActif(b)) { b.differe = true; return; }
    var auj = aujourdhui();
    b.date.value = b.jour;
    b.date.max = auj;
    b.suiv.disabled = b.jour >= auj;
    vider(b.resume);
    vider(b.liste);
    if (b.erreur && !b.data) { rendreDossier(b, null); b.liste.appendChild(el("div", "md-arrets-vide", b.erreur)); return; }
    if (!b.data) { rendreDossier(b, null); b.liste.appendChild(el("div", "md-arrets-vide", "Chargement…")); return; }
    var d = b.data;
    rendreDossier(b, d);
    seuilSaisie = d.saisie_arret_min_s;
    bilan(b.resume, d.totaux, longueur(d.seuil_s));
    if ((d.dossiers || []).length) {
      var dz = el("div", "md-dossiers");
      d.dossiers.forEach(function (x) {
        var l = el("div", "md-dossier-ligne");
        l.appendChild(el("span", "md-dossier-no", "Dossier " + x.no_dossier));
        l.appendChild(el("span", "md-dossier-meta", etatDossier(x) + " · " + texteBilan(x)));
        var pz = el("span", "md-dossier-puces");
        var t = x.totaux;
        if (t.metres != null) pz.appendChild(puce(nombre(t.metres, 0) + " m", "", "Mètres comptés en production sur tous les passages du dossier."));
        if (t.vitesse_en_marche != null) pz.appendChild(puce("En marche " + nombre(t.vitesse_en_marche, 0), "", "Vitesse en marche (m/min) : " + DEF_MARCHE));
        if (t.vitesse_effective != null) pz.appendChild(puce("Effective " + nombre(t.vitesse_effective, 0) + " m/min", "md-puce-fort",
          "Vitesse effective : " + DEF_EFFECTIVE + "\n" + x.passages.map(function (p) {
            return p.debut + " → " + (p.fin ? p.fin.slice(-5) : "en cours") + " (" + longueur(p.duree_s) + ")";
          }).join("\n")));
        var c = x.compteurs;
        if (c && c.levees != null) pz.appendChild(puce(nombre(c.levees, 0) + " levées", "", "Coupes automatiques de la tourelle sur le dossier."));
        if (c && c.bobines != null) pz.appendChild(puce(nombre(c.bobines, 0) + " bobines", "", nombre(c.levees, 0) + " levées × " + c.fronts + " fronts (fiche technique)."));
        l.appendChild(pz);
        dz.appendChild(l);
      });
      b.resume.appendChild(dz);
    }
    if (b.erreur) b.resume.appendChild(puce("Mise à jour en échec", "md-puce-warn", b.erreur));
    if (b.message) {
      var msg = el("div", "md-message" + (b.message.ok ? " md-message-ok" : " md-message-err"), b.message.texte);
      msg.setAttribute("role", "status");
      b.resume.appendChild(msg);
    }
    if (!d.segments.length && !(d.declarations || []).length) {
      b.liste.appendChild(el("div", "md-arrets-vide", "Aucune donnée machine ce jour-là."));
      return;
    }
    // Comme la liste des saisies de MyProd : une ligne par période, la plus
    // récente en haut ; une déclaration se place au-dessus de la période
    // qu'elle ouvre.
    var decls = (d.declarations || []).map(function (x) { return { ts_ms: x.ts_ms, id: x.id, decl: x }; })
      .concat((d.personnel || []).map(function (x) { return { ts_ms: x.ts_ms, id: 0, saisie: x }; }))
      .sort(function (x, y) { return y.ts_ms - x.ts_ms || y.id - x.id; });
    var k = 0;
    var wrap = el("div", "md-jt-wrap");
    var table = el("table", "md-jt");
    var thead = el("thead");
    var trh = el("tr");
    COLONNES_JOURNAL.forEach(function (c) { trh.appendChild(el("th", c[1] || null, c[0])); });
    thead.appendChild(trh);
    table.appendChild(thead);
    var tbody = el("tbody");
    d.segments.slice().reverse().forEach(function (s) {
      while (k < decls.length && decls[k].ts_ms >= s.fin_ms) tbody.appendChild(ligneEvenement(b, decls[k++]));
      ligneSegment(b, s, d).forEach(function (tr) { tbody.appendChild(tr); });
    });
    while (k < decls.length) tbody.appendChild(ligneEvenement(b, decls[k++]));
    table.appendChild(tbody);
    wrap.appendChild(table);
    b.liste.appendChild(wrap);
  }

  var COLONNES_JOURNAL = [["Heure"], ["Opération"], ["Durée"], ["Conducteur"], ["Dossier"],
    ["Métrage", "md-jt-n"], ["Vitesse", "md-jt-n"], ["Contexte"], [""]];

  function cellule(tr, cls, contenu, titre) {
    var td = el("td", cls || null);
    if (contenu && contenu.nodeType) td.appendChild(contenu);
    else if (contenu != null) td.textContent = contenu;
    if (titre) td.title = titre;
    tr.appendChild(td);
    return td;
  }

  // Une période du journal = une ligne de tableau (et sa ligne de détail
  // quand l'arrêt est ouvert pour qualification).
  function ligneSegment(b, s, d) {
    var t = TYPES_SEG[s.type] || TYPES_SEG.trou;
    var qualifiable = !!s.evenement_id && (s.type === "arret" || s.type === "calage");
    var ouvert = qualifiable && !!b.ouverts[s.evenement_id];
    var aQualifier = !!s.a_qualifier;
    var nettoyage = s.type === "arret" && s.cause && s.cause.categorie === "nettoyage";
    var tr = el("tr", "md-jt-ligne md-jt-" + s.type + (aQualifier ? " md-jt-aqualifier" : "")
      + (nettoyage ? " md-jt-nettoyage" : "")
      + (s.en_cours ? " md-jt-encours" : "") + (qualifiable ? " md-jt-clic" : ""));
    var fin = s.en_cours ? (s.fin_connue === false ? "sans données" : "en cours") : s.fin.slice(0, 5);
    cellule(tr, "md-jt-heure", (s.debut_connu === false ? "≤ " : "") + s.debut.slice(0, 5) + " → " + fin);

    var op = el("span");
    op.appendChild(el("span", "md-jt-type", nettoyage ? "Nettoyage" : t.lib));
    var infos = [t.lib + " de " + s.debut + (s.en_cours ? " à maintenant" : " à " + s.fin)];
    if (s.cause) {
      op.appendChild(el("span", "md-jt-cause", s.cause.libelle));
      infos.push(s.cause.origine === "saisie" ? "Saisi par " + s.cause.par + " à " + s.cause.le
        : "Qualifié par " + s.cause.par + " le " + String(s.cause.le || "").replace("T", " à ").slice(0, 19));
    }
    if (aQualifier) op.appendChild(el("span", "md-jt-pill md-jt-pill-alerte", "À qualifier"));
    if (s.en_cours) op.appendChild(el("span", "md-jt-pill", "En cours"));
    cellule(tr, "md-jt-op", op);
    cellule(tr, "md-jt-duree", (s.fin_connue === false ? "≥ " : "") + longueur(s.duree_s));
    cellule(tr, null, s.conducteur || "—");
    cellule(tr, "md-jt-dos", s.dossier || "—");
    cellule(tr, "md-jt-n", s.metres != null && s.type !== "hors_poste" && s.type !== "trou" ? nombre(s.metres, 0) + " m" : "—");
    cellule(tr, "md-jt-n", s.vitesse != null ? nombre(s.vitesse, 0) + " m/min" : "—", s.vitesse != null ? "Vitesse en marche : " + DEF_MARCHE : "");

    var ctx = [];
    if (s.cause && s.cause.commentaire) ctx.push(s.cause.commentaire);
    if (s.essais && s.essais.nb) ctx.push(s.essais.nb + " essai" + (s.essais.nb > 1 ? "s" : "") + " de marche · " + longueur(s.essais.marche_s));
    if (s.micro && s.micro.nb) ctx.push(s.micro.nb + " micro-arrêt" + (s.micro.nb > 1 ? "s" : "") + " · " + longueur(s.micro.duree_s));
    if (s.type === "trou") ctx.push("Le collecteur ne lisait pas l'automate");
    if (s.type === "hors_poste") ctx.push("Personne en poste, aucun dossier en cours");
    if (s.type === "calage") infos.push("Calage : du début du dossier à la marche stable qui suit la saisie de production, essais compris.");
    if (s.type === "arret" && s.essais) infos.push("Un arrêt expliqué dure jusqu'à la reprise saisie par le conducteur : essais de marche et arrêts compris.");
    var detail = (d.arrets || {})[String(s.evenement_id)];
    if (detail && detail.causes && detail.causes.length) {
      detail.causes.forEach(function (c) {
        infos.push((c.role === "alarme" ? "Alarme" : "Avertissement") + " " + c.heure + " : " + c.libelle
          + (c.deja_active ? " (déjà active avant l'arrêt)" : ""));
      });
      ctx.push(detail.causes.length + " alarme" + (detail.causes.length > 1 ? "s" : ""));
    }
    cellule(tr, "md-jt-com", ctx.join(" · ") || "");
    var chev = cellule(tr, "md-jt-chev", null);
    if (qualifiable) {
      var ch = icone("chevron", 14);
      ch.setAttribute("class", "md-arret-chevron" + (ouvert ? " md-ouvert" : ""));
      chev.appendChild(ch);
      tr.tabIndex = 0;
      tr.setAttribute("role", "button");
      tr.setAttribute("aria-expanded", ouvert ? "true" : "false");
      var basculer = function () {
        if (b.ouverts[s.evenement_id]) delete b.ouverts[s.evenement_id]; else b.ouverts[s.evenement_id] = true;
        rendreArrets(b);
      };
      tr.addEventListener("click", basculer);
      tr.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); basculer(); } });
    }
    tr.title = infos.join("\n");
    var lignes = [tr];
    if (ouvert) {
      var trd = el("tr", "md-jt-detail");
      var td = el("td");
      td.colSpan = COLONNES_JOURNAL.length;
      td.appendChild(detailArret(b, s, d, detail));
      trd.appendChild(td);
      lignes.push(trd);
    }
    return lignes;
  }

  function formulaire(b, s, d) {
    var q = el("div", "md-qualifier");
    q.appendChild(el("div", "md-detail-titre", "Cause et contexte"));
    if (s.cause && s.cause.origine === "saisie") {
      q.appendChild(el("div", "md-qualifier-apercu", "Saisi par " + s.cause.par + " à " + s.cause.le + " : « " + s.cause.libelle
        + " ». Une qualification ici la remplace dans le journal, pas dans la saisie."));
    }
    var br = b.brouillons[s.evenement_id] || {
      code: s.cause && s.cause.origine === "qualifie" ? s.cause.code : "",
      commentaire: s.cause && s.cause.origine === "qualifie" ? s.cause.commentaire : "",
    };
    // Le brouillon n'est retenu qu'une fois touché : sinon le formulaire suit
    // la qualification enregistrée.
    function retenir() { b.brouillons[s.evenement_id] = br; }
    var ligne = el("div", "md-qualifier-ligne");
    var sel = el("select", "md-qualifier-code");
    sel.setAttribute("aria-label", "Cause de l'arrêt");
    var vide = el("option", null, "Choisir la cause…");
    vide.value = "";
    sel.appendChild(vide);
    (d.codes_arret || []).forEach(function (c) {
      var o = el("option", null, c.code + " - " + c.libelle);
      o.value = c.code;
      sel.appendChild(o);
    });
    sel.value = br.code;
    var com = el("input", "md-qualifier-com");
    com.type = "text";
    com.maxLength = 500;
    com.placeholder = "Contexte (facultatif) : ce qui s'est passé, ce qui a été fait";
    com.setAttribute("aria-label", "Contexte de l'arrêt");
    com.value = br.commentaire || "";
    var ok = el("button", "md-bouton", b.envoi ? "Enregistrement…" : "Enregistrer");
    ok.type = "button";
    function maj() { ok.disabled = b.envoi || !sel.value; }
    sel.addEventListener("change", function () { br.code = sel.value; retenir(); maj(); });
    com.addEventListener("input", function () { br.commentaire = com.value; retenir(); });
    com.addEventListener("keydown", function (e) { if (e.key === "Enter" && sel.value) { e.preventDefault(); ok.click(); } });
    ok.addEventListener("click", function () { if (sel.value) enregistrer(b, s, sel.value, com.value); });
    maj();
    sel.disabled = com.disabled = b.envoi;
    ligne.appendChild(sel);
    ligne.appendChild(com);
    ligne.appendChild(ok);
    if (s.cause && s.cause.origine === "qualifie") {
      var ret = el("button", "md-bouton md-bouton-discret", "Retirer");
      ret.type = "button";
      ret.disabled = b.envoi;
      ret.title = "Retirer cette qualification" + (s.type === "arret" ? " : la saisie du conducteur, s'il y en a une, reprend la main." : ".");
      ret.addEventListener("click", function () { enregistrer(b, s, "", ""); });
      ligne.appendChild(ret);
    }
    q.appendChild(ligne);
    q.appendChild(el("div", "md-qualifier-apercu",
      "Gardé dans le journal de la machine : rien n'est écrit dans la saisie de production."));
    return q;
  }

  function detailArret(b, s, d, detail) {
    var z = el("div", "md-arret-detail");
    z.appendChild(formulaire(b, s, d));
    var avant = detail && detail.avant;
    if (!avant || !avant.length) {
      z.appendChild(el("div", "md-arrets-vide", s.en_cours
        ? "La minute avant l'arrêt sera visible quand il sera terminé."
        : "Pas de valeurs enregistrées dans la minute avant cet arrêt."));
      return z;
    }
    z.appendChild(el("div", "md-detail-titre", "Minute avant l'arrêt"));
    var g = el("div", "md-sparks");
    avant.forEach(function (serie) {
      var v = (d.variables || {})[String(serie.id)];
      if (!v) return;
      var c = el("div", "md-spark");
      c.appendChild(el("div", "md-spark-lib", v.libelle));
      var pts = serie.p;
      var dec = v.decimales;
      var val = el("div", "md-spark-val");
      val.appendChild(el("span", null, nombre(pts[0][1], dec) + " → " + nombre(pts[pts.length - 1][1], dec)));
      if (v.unite) val.appendChild(el("span", "md-tuile-unite", " " + v.unite));
      c.appendChild(val);
      c.appendChild(courbe(pts, d.avant_s || 60));
      c.title = v.libelle + " de −" + (d.avant_s || 60) + " s à l'arrêt : min " + nombre(Math.min.apply(null, pts.map(function (p) { return p[1]; })), dec)
        + ", max " + nombre(Math.max.apply(null, pts.map(function (p) { return p[1]; })), dec);
      g.appendChild(c);
    });
    z.appendChild(g);
    return z;
  }

  function courbe(pts, fenetre) {
    var L = 120, H = 28;
    var vals = pts.map(function (p) { return p[1]; });
    var mi = Math.min.apply(null, vals), ma = Math.max.apply(null, vals);
    function x(t) { return ((t + fenetre) / fenetre) * L; }
    function y(v) { return ma === mi ? H / 2 : H - 2 - ((v - mi) / (ma - mi)) * (H - 4); }
    var segs = [];
    for (var i = 0; i < pts.length; i++) {
      var px = x(pts[i][0]), py = y(pts[i][1]);
      if (i > 0) segs.push(px.toFixed(1) + "," + y(pts[i - 1][1]).toFixed(1));   // valeur tenue jusqu'au changement
      segs.push(px.toFixed(1) + "," + py.toFixed(1));
    }
    segs.push(L + "," + y(vals[vals.length - 1]).toFixed(1));
    var s = document.createElementNS(SVG, "svg");
    s.setAttribute("viewBox", "0 0 " + L + " " + H);
    s.setAttribute("preserveAspectRatio", "none");
    s.setAttribute("class", "md-spark-svg");
    s.setAttribute("aria-hidden", "true");
    var pl = document.createElementNS(SVG, "polyline");
    pl.setAttribute("points", segs.join(" "));
    pl.setAttribute("fill", "none");
    pl.setAttribute("stroke", "currentColor");
    pl.setAttribute("stroke-width", "1.5");
    pl.setAttribute("vector-effect", "non-scaling-stroke");
    s.appendChild(pl);
    return s;
  }

  // Section repliée (détail machine, journal) : élément durable, l'état
  // ouvert / fermé survit aux rafraîchissements.
  function replie(titre, contenu) {
    var d = el("details", "md-replie");
    d.appendChild(el("summary", "md-replie-titre", titre));
    contenu.forEach(function (n) { d.appendChild(n); });
    return d;
  }

  // Suivi du poste (static/mysifa_machine_suivi.js) : relu toutes les 30 s.
  async function chargerSuivi(c, sid) {
    if (c.suiviChargement) return;
    c.suiviChargement = true;
    try {
      var r = await fetch("/api/machine/suivi?source_id=" + encodeURIComponent(sid), { credentials: "include", cache: "no-store" });
      if (r.ok) c.suiviData = await r.json();
    } catch (e) { /* on garde le dernier suivi lu */ }
    finally {
      c.suiviChargement = false;
      c.suiviCharge = Date.now();
    }
    rendreSuivi(c);
  }
  function rendreSuivi(c) {
    if (global.MySifaMachineSuivi) global.MySifaMachineSuivi.rendre(c.suivi, c.suiviData, c.live);
  }

  function carte(s) {
    var c = E.cartes[s.source_id];
    if (!c) {
      c = { el: el("section", "md-carte"), haut: el("div", "md-haut"), pied: el("div", "md-pied"), statut: null,
            suivi: el("div", "md-suivi"), suiviData: null, suiviCharge: 0 };
      c.arrets = blocArrets(s.source_id);
      c.arrets.el.classList.add("md-journal");
      c.el.appendChild(c.suivi);
      c.el.appendChild(replie("Détail machine", [c.haut, c.pied]));
      c.journal = replie("Journal de marche et poste en cours", [c.arrets.el]);
      c.journal.classList.add("md-journal-replie");
      E.cartes[s.source_id] = c;
    }
    c.live = s;
    rendreSuivi(c);
    var st = haut(s, c.haut, c.arrets.data);
    pied(s, c.pied);
    c.el.setAttribute("aria-label", s.machine + " — " + st.lib);
    var b = c.arrets;
    var change = c.statut !== null && c.statut !== s.statut;
    c.statut = s.statut;
    // Aujourd'hui : relu toutes les 30 s, et tout de suite quand la machine
    // s'arrête ou repart.
    if (b.jour === aujourdhui() && (change || Date.now() - b.charge > ARRETS_PERIODE_MS)) chargerArrets(b);
    if (change || Date.now() - c.suiviCharge > ARRETS_PERIODE_MS) chargerSuivi(c, s.source_id);
    return c.el;
  }

  function rendre() {
    if (!E.el) return;
    var racine = E.el;
    if (!E.msg) { E.msg = el("div", "md-messages"); racine.appendChild(E.msg); }
    if (!E.grille) { E.grille = el("div", "md-cartes"); racine.appendChild(E.grille); }
    // Poste en cours et journal de chaque machine : sous les cartes, sur
    // toute la largeur, comme la liste des saisies de MyProd.
    if (!E.journaux) { E.journaux = el("div", "md-journaux"); racine.appendChild(E.journaux); }
    vider(E.msg);
    if (E.erreur && !E.data) { E.msg.appendChild(el("div", "md-vide", E.erreur)); return; }
    if (!E.data) { E.msg.appendChild(el("div", "md-vide", "Chargement…")); return; }
    if (E.erreur) E.msg.appendChild(el("div", "md-bandeau", E.erreur));
    if (!E.data.length) {
      E.msg.appendChild(el("div", "md-vide",
        "Aucune machine n'envoie de données automate. Les sources se règlent dans Paramètres › Machines › Données automate."));
    }
    var tri = E.data.slice();
    if (E.machine) {
      tri.sort(function (a, b) { return (a.machine !== E.machine) - (b.machine !== E.machine); });
      if (tri.length && !tri.some(function (s) { return s.machine === E.machine; })) {
        E.msg.appendChild(el("div", "md-bandeau-neutre",
          "Pas de données automate pour " + E.machine + " pour l'instant."));
      }
    }
    // Les cartes restent en place : on ne les déplace que si l'ordre change,
    // pour ne pas fermer un sélecteur de date ouvert.
    var voulues = tri.map(carte);
    var actuelles = Array.prototype.slice.call(E.grille.children);
    var memeOrdre = voulues.length === actuelles.length && voulues.every(function (n, i) { return n === actuelles[i]; });
    if (!memeOrdre) {
      actuelles.forEach(function (n) { if (voulues.indexOf(n) < 0) E.grille.removeChild(n); });
      voulues.forEach(function (n) { E.grille.appendChild(n); });
    }
    var jv = tri.map(function (s) { return E.cartes[s.source_id].journal; });
    var ja = Array.prototype.slice.call(E.journaux.children);
    if (!(jv.length === ja.length && jv.every(function (n, i) { return n === ja[i]; }))) {
      ja.forEach(function (n) { if (jv.indexOf(n) < 0) E.journaux.removeChild(n); });
      jv.forEach(function (n) { E.journaux.appendChild(n); });
    }
    var vivants = {};
    tri.forEach(function (s) { vivants[s.source_id] = true; });
    Object.keys(E.cartes).forEach(function (k) { if (!vivants[k]) delete E.cartes[k]; });
  }

  function vue(opt) {
    opt = opt || {};
    var machine = opt.machine || "";
    if (!E.el) E.el = el("div", "md-racine");
    var change = machine !== E.machine;
    E.machine = machine;
    if (change || !E.data) rendre();
    if (!E.minuteur) { charger(); demarrer(); }
    return E.el;
  }

  global.MySifaMachineDirect = { vue: vue, rafraichir: charger };
})(window);
