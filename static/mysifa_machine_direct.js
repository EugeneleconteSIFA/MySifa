/*
 * MySifa — Données machine en direct (OPC UA).
 *
 * Une carte par source qui envoie : état (en production, à l'arrêt, automate
 * injoignable, collecteur muet), vitesse, tuiles choisies dans Paramètres ›
 * Machines › Données automate, alarmes actives. Relu toutes les 3 s tant que
 * la vue est affichée et l'onglet visible ; s'arrête seul quand elle quitte
 * la page.
 *
 *   MySifaMachineDirect.vue({machine})  élément durable (un seul, réutilisé
 *       d'un rendu à l'autre) ; `machine` : nom de la machine à mettre en tête.
 *
 * Sous chaque carte : les arrêts du jour détectés sur la vitesse (au moins
 * `arret_duree_min_s`, réglé par source dans Paramètres), la cause lue sur
 * l'automate, la saisie opérateur qui l'explique, et au clic la minute qui
 * précède l'arrêt. Les plus courts sont comptés en bloc (micro-arrêts). Ce
 * bloc garde son DOM d'un rafraîchissement à l'autre (jour choisi, ligne
 * ouverte) et se relit toutes les 30 s quand il montre aujourd'hui.
 *
 * API : GET /api/machine/direct, GET /api/machine/arrets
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

  function haut(s, cible) {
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

  function blocArrets(sid) {
    var b = { sid: sid, jour: aujourdhui(), data: null, erreur: null, ouverts: {}, charge: 0, chargement: false,
              choix: {}, message: null, envoi: false, confirmer: false, differe: false };
    b.el = el("div", "md-arrets");
    b.saisie = el("div", "md-saisie");
    b.el.appendChild(b.saisie);
    var tete = el("div", "md-arrets-tete");
    tete.appendChild(el("div", "md-arrets-titre", "Arrêts"));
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
    // Un rechargement pendant qu'une liste de codes est ouverte la refermerait :
    // le rendu attend qu'elle perde le focus.
    b.el.addEventListener("focusout", function () {
      setTimeout(function () { if (b.differe && !selectActif(b)) { b.differe = false; rendreArrets(b); } }, 0);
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
      var r = await fetch("/api/machine/arrets?source_id=" + encodeURIComponent(b.sid) + "&jour=" + encodeURIComponent(jour),
        { credentials: "include", cache: "no-store" });
      var j = null;
      try { j = await r.json(); } catch (e) { j = null; }
      if (jour !== b.jour) return;          // jour changé pendant la lecture
      if (!r.ok) b.erreur = (j && j.detail) || ("Lecture des arrêts impossible (" + r.status + ").");
      else { b.data = j; b.erreur = null; }
    } catch (e) {
      if (jour === b.jour) b.erreur = "Arrêts illisibles pour le moment — nouvel essai dans 30 s.";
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

  function selectActif(b) {
    var a = document.activeElement;
    return !!(a && a.tagName === "SELECT" && b.el.contains(a));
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

  async function valider(b, url, corps, succes) {
    if (b.envoi) return;
    b.envoi = true; b.message = null;
    rendreArrets(b);
    try {
      var j = await poster(url, corps);
      b.message = { ok: true, texte: succes(j) };
    } catch (e) {
      b.message = { ok: false, texte: e.message };
    } finally {
      b.envoi = false; b.confirmer = false;
    }
    rendreArrets(b);
    chargerArrets(b);
  }

  function hm(dateOp) { return String(dateOp || "").slice(11, 16); }

  function rendreSaisie(b, d) {
    var z = b.saisie;
    vider(z);
    z.hidden = true;
    if (!d || b.jour !== aujourdhui() || !("saisie" in d)) return;
    z.hidden = false;
    var tete = el("div", "md-saisie-tete");
    tete.appendChild(el("div", "md-arrets-titre", "Saisie en cours"));
    z.appendChild(tete);
    var s = d.saisie;
    if (!s) {
      z.appendChild(el("div", "md-arrets-vide",
        "Aucune saisie sur la machine depuis 8 h : pas de conducteur connu, rien à proposer."));
      return;
    }
    var l1 = el("div", "md-saisie-ligne");
    l1.appendChild(el("span", "md-saisie-op", s.operation));
    l1.appendChild(el("span", "md-saisie-meta", "depuis " + s.heure + " (" + longueur(s.depuis_s) + ")"
      + " · " + s.operateur + (s.no_dossier ? " · dossier " + s.no_dossier : "")));
    z.appendChild(l1);
    var l2 = el("div", "md-arrets-resume");
    if (s.metres != null) l2.appendChild(puce(nombre(s.metres, 0) + " m", "",
      "Mètres comptés par la machine depuis " + s.heure + "."));
    if (s.vitesse_moyenne != null) l2.appendChild(puce(nombre(s.vitesse_moyenne, 0) + " m/min de moyenne", "",
      "Mètres depuis " + s.heure + " divisés par le temps écoulé, arrêts compris."
      + (s.vitesse_en_marche != null ? "\nEn marche seulement : " + nombre(s.vitesse_en_marche, 0) + " m/min." : "")));
    l2.appendChild(puce(s.arrets_nb + " arrêt" + (s.arrets_nb > 1 ? "s" : "") + (s.arrets_nb ? " · " + longueur(s.arrets_s) : ""),
      s.arrets_nb ? "md-puce-warn" : "md-puce-muet", "Arrêts d'au moins " + longueur(d.seuil_s) + " depuis " + s.heure + "."));
    if (s.sans_donnees_s) l2.appendChild(puce("Sans données · " + longueur(s.sans_donnees_s), "md-puce-muet",
      "Le collecteur ne lisait pas l'automate pendant ce temps."));
    z.appendChild(l2);

    var p = d.proposition;
    if (p) {
      var bx = el("div", "md-proposition");
      bx.appendChild(el("div", "md-proposition-texte",
        "La machine tourne sans interruption depuis " + p.heure.slice(0, 5) + " alors que « " + s.operation + " » est en cours."));
      var act = el("button", "md-bouton" + (b.confirmer ? " md-bouton-confirmer" : ""));
      act.type = "button";
      act.disabled = b.envoi;
      act.textContent = b.envoi ? "Enregistrement…"
        : (b.confirmer ? "Confirmer : « " + p.operation + " » à " + p.heure.slice(0, 5) + ", au nom de " + s.operateur
          : "Saisir « " + p.operation + " » à " + p.heure.slice(0, 5));
      act.addEventListener("click", function () {
        if (!b.confirmer) { b.confirmer = true; rendreArrets(b); return; }
        valider(b, "/api/machine/saisie-assistee/reprise", { source_id: b.sid, debut_ms: p.debut_ms }, function (j) {
          return "Saisie enregistrée : « " + j.ligne.operation + " » à " + hm(j.ligne.date_operation) + ".";
        });
      });
      bx.appendChild(act);
      if (b.confirmer && !b.envoi) {
        var ann = el("button", "md-bouton md-bouton-discret", "Annuler");
        ann.type = "button";
        ann.addEventListener("click", function () { b.confirmer = false; rendreArrets(b); });
        bx.appendChild(ann);
      }
      z.appendChild(bx);
    }
  }

  function rendreArrets(b) {
    if (selectActif(b)) { b.differe = true; return; }
    var auj = aujourdhui();
    b.date.value = b.jour;
    b.date.max = auj;
    b.suiv.disabled = b.jour >= auj;
    vider(b.resume);
    vider(b.liste);
    if (b.erreur && !b.data) { b.liste.appendChild(el("div", "md-arrets-vide", b.erreur)); return; }
    if (!b.data) { b.liste.appendChild(el("div", "md-arrets-vide", "Chargement…")); return; }
    var d = b.data;
    rendreSaisie(b, d);
    var t = d.total || {}, m = d.micro || {};
    var seuil = longueur(d.seuil_s);
    b.resume.appendChild(puce(t.nb + " arrêt" + (t.nb > 1 ? "s" : "") + (t.nb ? " · " + longueur(t.duree_s) : ""), "",
      "Arrêts d'au moins " + seuil + " (réglable dans Paramètres › Machines › Données automate)."));
    if (t.non_saisis) b.resume.appendChild(puce(t.non_saisis + " non saisi" + (t.non_saisis > 1 ? "s" : ""), "md-puce-warn",
      "Aucune opération d'arrêt saisie pendant l'arrêt ou dans les " + "minutes qui suivent."));
    if (m.nb) b.resume.appendChild(puce(m.nb + " micro-arrêt" + (m.nb > 1 ? "s" : "") + " · " + longueur(m.duree_s), "md-puce-muet",
      "Arrêts de moins de " + seuil + ", comptés en bloc."));
    var trous = d.trous || [];
    if (trous.length) {
      var tt = trous.reduce(function (x, y) { return x + y.duree_s; }, 0);
      b.resume.appendChild(puce("Sans données · " + longueur(tt), "md-puce-muet",
        "Périodes où le collecteur ne lisait pas l'automate (poste éteint, réseau coupé). Non comptées dans les arrêts."));
    }
    if (b.erreur) b.resume.appendChild(puce("Mise à jour en échec", "md-puce-warn", b.erreur));
    if (b.message) {
      var msg = el("div", "md-message" + (b.message.ok ? " md-message-ok" : " md-message-err"), b.message.texte);
      msg.setAttribute("role", "status");
      b.resume.appendChild(msg);
    }

    if (!d.arrets.length && !trous.length) {
      b.liste.appendChild(el("div", "md-arrets-vide",
        b.jour === auj ? "Aucun arrêt d'au moins " + seuil + " aujourd'hui." : "Aucun arrêt d'au moins " + seuil + " ce jour-là."));
      return;
    }
    var lignes = d.arrets.map(function (a) { return { ms: a.debut_ms, a: a }; })
      .concat(trous.map(function (t) { return { ms: t.debut_ms, t: t }; }));
    lignes.sort(function (x, y) { return y.ms - x.ms; });
    lignes.forEach(function (l) { b.liste.appendChild(l.a ? ligneArret(b, l.a, d) : ligneTrou(l.t)); });
  }

  function ligneTrou(t) {
    var boite = el("div", "md-arret md-arret-trou");
    var ligne = el("div", "md-arret-ligne");
    ligne.appendChild(el("span", "md-arret-heure", t.debut.slice(0, 5) + (t.veille ? " (veille)" : "")
      + " → " + (t.en_cours ? "maintenant" : t.fin.slice(0, 5))));
    ligne.appendChild(el("span", "md-arret-duree", longueur(t.duree_s)));
    ligne.appendChild(el("span", "md-arret-cause", "Pas de données du collecteur"));
    ligne.title = "Le collecteur ne lisait pas l'automate de " + t.debut + (t.en_cours ? " à maintenant" : " à " + t.fin)
      + ". On ne sait pas si la machine tournait : cette période n'est pas comptée.";
    boite.appendChild(ligne);
    return boite;
  }

  function ligneArret(b, a, d) {
    var ouvert = !!b.ouverts[a.id];
    var boite = el("div", "md-arret" + (a.en_cours ? " md-arret-encours" : ""));
    var btn = el("button", "md-arret-ligne");
    btn.type = "button";
    btn.setAttribute("aria-expanded", ouvert ? "true" : "false");
    var fin = a.fin_connue === false
      ? (a.en_cours ? "sans données" : a.fin.slice(0, 5))
      : (a.en_cours ? "en cours" : a.fin.slice(0, 5));
    var quand = (a.debut_connu ? "" : "≤ ") + a.debut.slice(0, 5) + (a.veille ? " (veille)" : "") + " → " + fin;
    btn.appendChild(el("span", "md-arret-heure", quand));
    btn.appendChild(el("span", "md-arret-duree", (a.fin_connue === false ? "≥ " : "") + longueur(a.duree_s)));
    var cause = el("span", "md-arret-cause");
    if (a.causes.length) {
      cause.appendChild(icone("alerte", 13));
      cause.appendChild(el("span", null, a.causes[0].libelle + (a.causes.length > 1 ? " +" + (a.causes.length - 1) : "")));
      cause.classList.add(a.causes[0].deja_active ? "md-cause-terne"
        : (a.causes[0].role === "alarme" ? "md-cause-rouge" : "md-cause-orange"));
    } else {
      cause.appendChild(el("span", null, "—"));
    }
    btn.appendChild(cause);
    var saisie = a.saisie
      ? el("span", "md-arret-saisie md-saisie-ok", a.saisie.operation)
      : el("span", "md-arret-saisie md-saisie-non", "Non saisi");
    btn.appendChild(saisie);
    var ch = icone("chevron", 14);
    ch.setAttribute("class", "md-arret-chevron");
    btn.appendChild(ch);

    var infos = [];
    infos.push((a.debut_connu ? "Début " : "Début inconnu, au plus tard ") + a.debut
      + (a.fin_connue === false
        ? " · plus de données du collecteur après " + a.fin_vue + " : fin réelle inconnue"
        : (a.en_cours ? " · en cours" : " · fin " + a.fin)));
    a.causes.forEach(function (c) {
      infos.push((c.role === "alarme" ? "Alarme" : "Avertissement") + " " + c.heure + " : " + c.libelle
        + (c.deja_active ? " (déjà active avant l'arrêt)" : ""));
    });
    if (a.saisie) infos.push("Saisi " + a.saisie.heure + " : " + a.saisie.operation + (a.saisie.operateur ? " (" + a.saisie.operateur + ")" : ""));
    else if (a.en_vigueur) infos.push("Saisie en cours : " + a.en_vigueur.operation + " depuis " + a.en_vigueur.heure);
    else infos.push("Aucune saisie sur la machine à ce moment.");
    btn.title = infos.join("\n");

    btn.addEventListener("click", function () {
      if (b.ouverts[a.id]) delete b.ouverts[a.id]; else b.ouverts[a.id] = true;
      rendreArrets(b);
    });
    boite.appendChild(btn);
    if (ouvert) boite.appendChild(detailArret(b, a, d));
    return boite;
  }

  function qualifier(b, a, d) {
    var q = el("div", "md-qualifier");
    q.appendChild(el("div", "md-detail-titre", "Qualifier l'arrêt"));
    var v = a.en_vigueur;
    if (!v) {
      q.appendChild(el("div", "md-arrets-vide",
        "Aucune saisie sur la machine au début de l'arrêt : conducteur inconnu, rien à écrire."));
      return q;
    }
    var codes = d.codes_arret || [];
    var ligne = el("div", "md-qualifier-ligne");
    var sel = el("select", "md-qualifier-code");
    sel.setAttribute("aria-label", "Cause de l'arrêt");
    var vide = el("option", null, "Choisir la cause…");
    vide.value = "";
    sel.appendChild(vide);
    codes.forEach(function (c) {
      var o = el("option", null, c.code + " - " + c.libelle);
      o.value = c.code;
      sel.appendChild(o);
    });
    sel.value = b.choix[a.id] || "";
    sel.disabled = b.envoi;
    var ok = el("button", "md-bouton", b.envoi ? "Enregistrement…" : "Valider");
    ok.type = "button";
    ok.disabled = b.envoi || !sel.value;
    sel.addEventListener("change", function () {
      b.choix[a.id] = sel.value;
      ok.disabled = b.envoi || !sel.value;
      majApercu();
    });
    ok.addEventListener("click", function () {
      if (!sel.value) return;
      valider(b, "/api/machine/saisie-assistee/arret", { source_id: b.sid, evenement_id: a.id, code: sel.value }, function (j) {
        delete b.choix[a.id];
        return "Saisie enregistrée : " + j.lignes.map(function (l) {
          return "« " + l.operation + " » à " + hm(l.date_operation);
        }).join(", ") + ".";
      });
    });
    ligne.appendChild(sel);
    ligne.appendChild(ok);
    q.appendChild(ligne);
    var apercu = el("div", "md-qualifier-apercu");
    function majApercu() {
      var c = codes.filter(function (x) { return x.code === sel.value; })[0];
      var quoi = c ? "« " + c.code + " - " + c.libelle + " »" : "la cause choisie";
      apercu.textContent = "Écrit au nom de " + v.operateur + (v.no_dossier ? ", dossier " + v.no_dossier : "")
        + " : " + quoi + " à " + a.debut
        + (a.en_cours || a.fin_connue === false ? "." : ", puis la reprise à " + a.fin + ".");
    }
    majApercu();
    q.appendChild(apercu);
    return q;
  }

  function detailArret(b, a, d) {
    var z = el("div", "md-arret-detail");
    if (!a.saisie) z.appendChild(qualifier(b, a, d));
    if (!a.avant || !a.avant.length) {
      z.appendChild(el("div", "md-arrets-vide", a.en_cours
        ? "La minute avant l'arrêt sera visible quand il sera terminé."
        : "Pas de valeurs enregistrées dans la minute avant cet arrêt."));
      return z;
    }
    z.appendChild(el("div", "md-detail-titre", "Minute avant l'arrêt"));
    var g = el("div", "md-sparks");
    a.avant.forEach(function (serie) {
      var v = (d.variables || {})[String(serie.id)];
      if (!v) return;
      var c = el("div", "md-spark");
      var lib = el("div", "md-spark-lib", v.libelle);
      c.appendChild(lib);
      var pts = serie.p;
      var debut = pts[0][1], fin = pts[pts.length - 1][1];
      var dec = v.decimales;
      var val = el("div", "md-spark-val");
      val.appendChild(el("span", null, nombre(debut, dec) + " → " + nombre(fin, dec)));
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

  function carte(s) {
    var c = E.cartes[s.source_id];
    if (!c) {
      c = { el: el("section", "md-carte"), haut: el("div", "md-haut"), pied: el("div", "md-pied"), statut: null };
      c.arrets = blocArrets(s.source_id);
      c.el.appendChild(c.haut);
      c.el.appendChild(c.arrets.el);
      c.el.appendChild(c.pied);
      E.cartes[s.source_id] = c;
    }
    var st = haut(s, c.haut);
    pied(s, c.pied);
    c.el.setAttribute("aria-label", s.machine + " — " + st.lib);
    var b = c.arrets;
    var change = c.statut !== null && c.statut !== s.statut;
    c.statut = s.statut;
    // Aujourd'hui : relu toutes les 30 s, et tout de suite quand la machine
    // s'arrête ou repart.
    if (b.jour === aujourdhui() && (change || Date.now() - b.charge > ARRETS_PERIODE_MS)) chargerArrets(b);
    return c.el;
  }

  function rendre() {
    if (!E.el) return;
    var racine = E.el;
    if (!E.msg) { E.msg = el("div", "md-messages"); racine.appendChild(E.msg); }
    if (!E.grille) { E.grille = el("div", "md-cartes"); racine.appendChild(E.grille); }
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
