/*
 * MySifa — Suivi du poste dans la vue En direct (OPC UA).
 *
 * Le haut de chaque carte machine : état, TRS du poste, quatre indicateurs,
 * avancement du dossier, frise de la journée et ce qui reste à traiter. Le
 * détail (tuiles de l'automate, journal) est replié en dessous par
 * static/mysifa_machine_direct.js, qui appelle :
 *
 *   MySifaMachineSuivi.rendre(cible, suivi, live)
 *     suivi : GET /api/machine/suivi (app/services/machine_suivi.py), relu
 *             toutes les 30 s ;
 *     live  : la source de GET /api/machine/direct, relue toutes les 3 s
 *             (statut, vitesse, alarmes, collecteur).
 *
 * Une valeur et un titre par indicateur ; l'explication est dans une
 * infobulle instantanée (attribut data-md-bulle, plusieurs lignes permises).
 * Tout texte venant de la base passe par textContent.
 */
(function (global) {
  "use strict";

  var COULEURS = {
    production: "var(--success)", arret: "var(--warn)", calage: "var(--accent)",
    changement: "var(--accent)", hors_poste: "var(--border)", sans_donnees: "transparent",
  };
  var LIB_TYPE = {
    production: "Production", arret: "Arrêt", calage: "Calage", changement: "Changement de dossier",
    hors_poste: "Hors poste", sans_donnees: "Sans données",
  };
  var ETAT = {
    production: "En production", arret: "À l'arrêt", calage: "En calage", changement: "Changement de dossier",
    hors_poste: "Hors poste",
  };
  var LIVE = {
    automate_injoignable: { lib: "Automate injoignable", cls: "md-st-panne" },
    collecteur_muet: { lib: "Collecteur muet", cls: "md-st-muet" },
    jamais: { lib: "Aucune donnée reçue", cls: "md-st-muet" },
  };
  var CLS_ETAT = { production: "md-st-prod", arret: "md-st-arret", calage: "md-st-calage",
    changement: "md-st-calage", hors_poste: "md-st-muet" };

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }
  function bulle(e, texte) { if (texte) e.setAttribute("data-md-bulle", texte); return e; }
  function nb(v) { return v == null ? "—" : Math.round(Number(v)).toLocaleString("fr-FR"); }
  function pct(v) { return v == null ? "—" : Math.round(v * 100) + " %"; }
  function long(s) {
    if (s == null) return "—";
    var m = Math.round(s / 60);
    if (m < 60) return m + " min";
    return Math.floor(m / 60) + " h " + String(m % 60).padStart(2, "0");
  }
  function hm(ms) {
    return new Date(ms).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  }
  function vider(n) { while (n.firstChild) n.removeChild(n.firstChild); }

  // ── Infobulle instantanée, une seule pour la page ──
  var flottante = null;
  function installerBulles() {
    if (flottante) return;
    flottante = el("div", "md-bulle");
    flottante.setAttribute("role", "tooltip");
    document.body.appendChild(flottante);
    function montrer(e) {
      var c = e.target && e.target.closest && e.target.closest("[data-md-bulle]");
      if (!c) { flottante.classList.remove("vu"); return; }
      flottante.textContent = c.getAttribute("data-md-bulle");
      var r = c.getBoundingClientRect();
      flottante.classList.add("vu");
      var w = flottante.offsetWidth, h = flottante.offsetHeight;
      var x = Math.max(8, Math.min(window.innerWidth - w - 8, r.left + r.width / 2 - w / 2));
      var y = r.bottom + 8;
      if (y + h > window.innerHeight - 8) y = r.top - h - 8;
      flottante.style.left = x + "px";
      flottante.style.top = y + "px";
    }
    document.addEventListener("mouseover", montrer);
    document.addEventListener("focusin", montrer);
    document.addEventListener("scroll", function () { flottante.classList.remove("vu"); }, true);
  }

  function tuile(lib, valeur, unite, texte) {
    var t = bulle(el("div", "md-s-tuile"), texte);
    t.tabIndex = 0;
    t.appendChild(el("div", "md-s-lib", lib));
    var v = el("div", "md-s-val", valeur);
    if (unite) v.appendChild(el("span", "md-s-unite", " " + unite));
    t.appendChild(v);
    return t;
  }

  function facteur(lib, v, texte) {
    var f = bulle(el("div", "md-trs-f"), texte);
    f.tabIndex = 0;
    var tete = el("div", "md-trs-f-tete");
    tete.appendChild(el("span", null, lib));
    tete.appendChild(el("span", "md-trs-f-val", pct(v)));
    f.appendChild(tete);
    var b = el("div", "md-barre");
    var p = el("div", "md-barre-plein");
    p.style.width = (v == null ? 0 : Math.max(0, Math.min(100, v * 100))).toFixed(1) + "%";
    b.appendChild(p);
    f.appendChild(b);
    return f;
  }

  function carteTrs(d) {
    var t = d.trs || {}, p = d.poste || {};
    var c = el("div", "md-trs");
    var inconnus = [["disponibilité", t.disponibilite], ["performance", t.performance], ["qualité", t.qualite]]
      .filter(function (x) { return x[1] == null; }).map(function (x) { return x[0]; });
    var haut = bulle(el("div", "md-trs-haut"),
      "TRS du poste = disponibilité × performance × qualité.\n"
      + (p.connu ? "Poste depuis " + (p.debut || "—") + (p.fin ? " jusqu'à " + p.fin : "") + "."
                 : "Aucune donnée machine sur le poste.")
      + (inconnus.length ? "\nNon calculé : " + inconnus.join(", ") + " inconnue" + (inconnus.length > 1 ? "s" : "") + "." : ""));
    haut.tabIndex = 0;
    haut.appendChild(el("div", "md-s-lib", "TRS du poste"));
    haut.appendChild(el("div", "md-trs-val", pct(t.valeur)));
    c.appendChild(haut);
    c.appendChild(facteur("Disponibilité", t.disponibilite,
      "Temps de production / temps du poste.\nProduction " + long(p.production_s) + " sur " + long(p.ouverture_s)
      + " (arrêts " + long(p.arret_s) + ", calage " + long(p.calage_s) + ")."));
    var cible = t.vitesse_cible == null ? "inconnue"
      : t.vitesse_cible + " m/min (" + (t.origine_cible === "parametres" ? "Paramètres" : "vitesse habituelle, 7 derniers jours") + ")";
    c.appendChild(facteur("Performance", t.performance,
      "Vitesse en production / vitesse cible.\n" + (p.vitesse_production == null ? "—" : p.vitesse_production + " m/min")
      + " pour une cible de " + cible + "."));
    var el_q = (t.qualite_elements || []).map(function (x) {
      return x.libelle + " : " + pct(x.score) + " — " + x.detail;
    }).join("\n");
    c.appendChild(facteur("Qualité", t.qualite, el_q ? "Moyenne, à poids égal, des éléments connus :\n" + el_q
      : "Inconnue : rien à mesurer sur le poste (aucune production)."));
    return c;
  }

  function avancement(d) {
    var x = d.dossier;
    if (!x) return null;
    var z = el("div", "md-s-avance");
    var ligne = el("div", "md-s-avance-ligne");
    var gauche = el("span", "md-s-avance-dos", "Dossier " + x.no_dossier);
    ligne.appendChild(gauche);
    var droite = [];
    if (x.prevu) droite.push(long(x.duree_s) + " / " + long(x.prevu.duree_s));
    else if (x.duree_s != null) droite.push(long(x.duree_s));
    if (x.metres != null) droite.push(nb(x.metres) + " m");
    if (x.prevu && x.prevu.fin_prevue) droite.push("fin prévue " + String(x.prevu.fin_prevue).slice(11, 16));
    ligne.appendChild(el("span", "md-s-avance-chiffres", droite.join(" · ")));
    z.appendChild(ligne);
    if (x.prevu && x.prevu.duree_s) {
      var b = bulle(el("div", "md-barre md-s-avance-barre"),
        "Temps passé sur le dossier (tous ses passages) / durée prévue au planning.");
      var p = el("div", "md-barre-plein");
      p.style.width = Math.min(100, 100 * (x.duree_s || 0) / x.prevu.duree_s).toFixed(1) + "%";
      if ((x.duree_s || 0) > x.prevu.duree_s) b.classList.add("md-depasse");
      b.appendChild(p);
      z.appendChild(b);
    }
    return z;
  }

  function frise(d) {
    var segs = (d.frise || []).filter(function (s) { return s.type !== "sans_donnees"; });
    var j0 = d.debut_jour_ms, now = d.maintenant_ms, H = 3600000;
    var utiles = segs.filter(function (s) { return s.type !== "hors_poste"; });
    var a = j0 + 5 * H, b = j0 + 21 * H;
    if (utiles.length) {
      a = Math.min(a, j0 + Math.floor((utiles[0].debut_ms - j0) / H) * H);
      b = Math.max(b, j0 + Math.ceil((utiles[utiles.length - 1].fin_ms - j0) / H) * H);
    }
    b = Math.max(b, j0 + Math.ceil((now - j0) / H) * H);
    var z = el("div", "md-frise");
    var piste = el("div", "md-frise-piste");
    function pos(t) { return (100 * (Math.max(a, Math.min(b, t)) - a) / (b - a)); }
    segs.forEach(function (s) {
      var x0 = pos(s.debut_ms), x1 = pos(s.fin_ms);
      if (x1 - x0 <= 0) return;
      var r = el("div", "md-frise-seg md-frise-" + s.type + (s.a_qualifier ? " md-frise-aq" : ""));
      r.style.left = x0.toFixed(3) + "%";
      r.style.width = Math.max(0.25, x1 - x0).toFixed(3) + "%";
      r.tabIndex = -1;
      bulle(r, (LIB_TYPE[s.type] || s.type) + " " + hm(s.debut_ms) + " → " + hm(s.fin_ms) + " · " + long(s.duree_s)
        + (s.dossier ? "\n" + s.dossier : "") + (s.cause ? "\n" + s.cause : "")
        + (s.a_qualifier ? "\nÀ saisir" : ""));
      piste.appendChild(r);
    });
    var maint = el("div", "md-frise-maintenant");
    maint.style.left = pos(now).toFixed(3) + "%";
    piste.appendChild(maint);
    z.appendChild(piste);
    var axe = el("div", "md-frise-axe");
    var pas = (b - a) / H > 12 ? 4 : 2;
    for (var t = a; t <= b; t += pas * H) {
      var g = el("span", null, hm(t));
      g.style.left = pos(t).toFixed(3) + "%";
      axe.appendChild(g);
    }
    z.appendChild(axe);
    return z;
  }

  function aTraiter(d, live) {
    var z = el("div", "md-s-traiter");
    var as = d.a_saisir || [];
    if (as.length) {
      z.appendChild(bulle(el("span", "md-puce md-puce-warn",
        as.length + " arrêt" + (as.length > 1 ? "s" : "") + " à saisir"),
        as.map(function (x) { return x.debut + " · " + long(x.duree_s); }).join("\n")
        + "\nLe conducteur les voit dans sa saisie de production."));
    }
    var al = (live && live.alarmes) || [];
    if (al.length) {
      z.appendChild(bulle(el("span", "md-puce md-puce-danger", al.length + " alarme" + (al.length > 1 ? "s" : "")),
        al.map(function (x) { return x.libelle + (x.ts_ms ? " · depuis " + hm(x.ts_ms) : ""); }).join("\n")));
    }
    if (!as.length && !al.length) z.appendChild(el("span", "md-puce md-puce-muet", "Rien à traiter"));
    return z;
  }

  function rendre(cible, d, live) {
    installerBulles();
    vider(cible);
    live = live || {};
    var tete = el("div", "md-tete");
    var titre = el("div", "md-titre");
    titre.appendChild(el("div", "md-machine", live.machine || (d && d.machine) || ""));
    var qui = d && d.dossier;
    if (qui && qui.conducteur) titre.appendChild(el("div", "md-source",
      qui.conducteur + (qui.conducteur_depuis ? " depuis " + qui.conducteur_depuis : "")));
    tete.appendChild(titre);
    var pastille;
    var lv = LIVE[live.statut];
    if (lv) {
      pastille = el("span", "md-statut " + lv.cls);
      pastille.appendChild(el("span", "md-point"));
      pastille.appendChild(el("span", null, lv.lib));
    } else if (d && d.etat) {
      var e = d.etat;
      pastille = el("span", "md-statut " + (CLS_ETAT[e.type] || "md-st-muet"));
      pastille.appendChild(el("span", "md-point"));
      pastille.appendChild(el("span", null, (ETAT[e.type] || e.type) + " depuis " + long(e.duree_s)));
      bulle(pastille, "Depuis " + e.depuis + ".");
    }
    if (pastille) tete.appendChild(pastille);
    cible.appendChild(tete);
    if (!d) { cible.appendChild(el("div", "md-s-attente", "Chargement du poste…")); return; }

    var rang = el("div", "md-s-rang");
    rang.appendChild(carteTrs(d));
    var p = d.poste || {};
    var g = el("div", "md-s-tuiles");
    var muet = live.statut === "collecteur_muet" || live.statut === "jamais";
    g.appendChild(tuile("Vitesse", muet || !live.vitesse ? "—" : nb(live.vitesse.valeur),
      live.vitesse ? live.vitesse.unite : "m/min", "Vitesse lue sur l'automate, en ce moment."));
    g.appendChild(tuile("Vitesse effective", nb(p.vitesse_effective), "m/min",
      "Mètres du poste / temps de production et d'arrêts du poste. Calage non compté."));
    g.appendChild(tuile("Arrêts du poste", p.connu ? (p.arrets_nb || 0) + " · " + long(p.arret_s) : "—", "",
      "Arrêts qui ont leur ligne dans le journal ; la durée compte aussi les micro-arrêts."));
    g.appendChild(tuile("Mètres du poste", nb(p.metres), "m", "Mètres comptés par la machine en production depuis "
      + (p.debut || "le début du poste") + "."));
    rang.appendChild(g);
    cible.appendChild(rang);
    var av = avancement(d);
    if (av) cible.appendChild(av);
    cible.appendChild(frise(d));
    cible.appendChild(aTraiter(d, live));
  }

  global.MySifaMachineSuivi = { rendre: rendre };
})(window);
