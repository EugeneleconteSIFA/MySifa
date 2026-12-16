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
 * API : GET /api/machine/direct (app/routers/machine_direct.py).
 * Tout le texte venant de l'automate ou de Paramètres passe par textContent.
 * Étude : docs/donnees-machine-opcua.md.
 */
(function (global) {
  "use strict";

  var PERIODE_MS = 3000;
  var SVG = "http://www.w3.org/2000/svg";
  var ICONES = {
    alerte: '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><path d="M12 9v4M12 17h.01"/>',
    ok: '<path d="M20 6 9 17l-5-5"/>',
    poste: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
  };
  var STATUTS = {
    production: { lib: "En production", cls: "md-st-prod" },
    arret: { lib: "À l'arrêt", cls: "md-st-arret" },
    connecte: { lib: "Connecté", cls: "md-st-prod" },
    automate_injoignable: { lib: "Automate injoignable", cls: "md-st-panne" },
    collecteur_muet: { lib: "Collecteur muet", cls: "md-st-muet" },
    jamais: { lib: "Aucune donnée reçue", cls: "md-st-muet" },
  };

  var E = { el: null, machine: "", data: null, erreur: null, minuteur: null, chargement: false };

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

  function carte(s) {
    var st = STATUTS[s.statut] || STATUTS.jamais;
    var muet = s.statut === "collecteur_muet" || s.statut === "jamais";
    var c = el("section", "md-carte");
    c.setAttribute("aria-label", s.machine + " — " + st.lib);

    var tete = el("div", "md-tete");
    var titre = el("div", "md-titre");
    titre.appendChild(el("div", "md-machine", s.machine));
    titre.appendChild(el("div", "md-source", s.source));
    tete.appendChild(titre);
    var pastille = el("span", "md-statut " + st.cls);
    pastille.appendChild(el("span", "md-point"));
    pastille.appendChild(el("span", null, st.lib));
    tete.appendChild(pastille);
    c.appendChild(tete);

    var corps = el("div", "md-corps");
    var vit = el("div", "md-vitesse" + (muet ? " md-muet" : ""));
    if (s.vitesse) {
      var n = el("span", "md-vitesse-val", nombre(s.vitesse.valeur, 0));
      vit.appendChild(n);
      vit.appendChild(el("span", "md-vitesse-unite", s.vitesse.unite || ""));
    }
    corps.appendChild(vit);

    var grille = el("div", "md-tuiles");
    (s.tuiles || []).forEach(function (t) {
      if (s.vitesse && t.role === "vitesse") return;
      grille.appendChild(tuile(t, muet));
    });
    if (grille.childNodes.length) corps.appendChild(grille);
    c.appendChild(corps);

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
    c.appendChild(al);

    var pied = el("div", "md-pied");
    pied.appendChild(icone("poste", 13));
    var col = s.collecteur;
    var txt = col
      ? (col.poste || "Collecteur") + " · reçu " + duree(col.age_s) + (col.version ? " · v" + col.version : "")
      : "Aucun collecteur n'a encore envoyé pour cette source.";
    pied.appendChild(el("span", null, txt));
    if (col && col.dernier_envoi) pied.title = "Dernier envoi : " + col.dernier_envoi.replace("T", " ");
    c.appendChild(pied);
    return c;
  }

  function rendre() {
    if (!E.el) return;
    var racine = E.el;
    while (racine.firstChild) racine.removeChild(racine.firstChild);
    if (E.erreur && !E.data) {
      racine.appendChild(el("div", "md-vide", E.erreur));
      return;
    }
    if (!E.data) {
      racine.appendChild(el("div", "md-vide", "Chargement…"));
      return;
    }
    if (E.erreur) racine.appendChild(el("div", "md-bandeau", E.erreur));
    if (!E.data.length) {
      racine.appendChild(el("div", "md-vide",
        "Aucune machine n'envoie de données automate. Les sources se règlent dans Paramètres › Machines › Données automate."));
      return;
    }
    var tri = E.data.slice();
    if (E.machine) {
      tri.sort(function (a, b) { return (a.machine !== E.machine) - (b.machine !== E.machine); });
      if (!tri.some(function (s) { return s.machine === E.machine; })) {
        racine.appendChild(el("div", "md-bandeau-neutre",
          "Pas de données automate pour " + E.machine + " pour l'instant."));
      }
    }
    var grille = el("div", "md-cartes");
    tri.forEach(function (s) { grille.appendChild(carte(s)); });
    racine.appendChild(grille);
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
