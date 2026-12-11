/*
 * MySifa — Saisie prod : widget « Poids de colle » (bouton du dock).
 *
 * Grammage d'adhésif à partir d'une pesée d'étiquettes décollées, comme le
 * classeur « application excel calcul de poids adhésif » de l'atelier :
 *
 *   surface (mm²)  = laize × hauteur − 4 × (r² − π r² / 4)    rectangle
 *                  = π × (Ø / 2)²                             ronde
 *   théorique (g)  = surface × n × (frontal + encre × couverture) / 10⁶
 *   adhésif (g/m²) = (pesé − théorique) / (surface × n) × 10⁶
 *
 * Le format, le rayon des coins, le papier et l'anilox viennent du dossier en
 * cours et de sa fiche technique (GET /api/fabrication/poids-colle,
 * app/services/poids_colle.py) ; tout reste modifiable. Les grammages sont le
 * référentiel des épaisseurs matière, éditable ici par les administrateurs
 * matières (PUT /api/stock/metrage-epaisseurs, perimetre « grammage »).
 *
 * La page hôte dit quel dossier est en cours :
 *   window.mysifaPoidsColleContexte = () => ({no_dossier, machine})
 * Monté par MySifaPoidsColle.monter(). Tout texte passe par textContent.
 *
 * L'alerte d'inspection (question valeur marquée `calcul_colle`) affiche le
 * grammage sous chaque pesée avec les mêmes réglages : une seule saisie du
 * poids, dans l'alerte, et les réglages se modifient dans l'alerte même (le
 * widget ne s'ouvre plus par-dessus). Elle passe par pret(), grammage(poids),
 * resume(), valeurs(), regler({cle: valeur}), reprendre() et abonner(fn) /
 * desabonner(fn), appelé à chaque changement de réglage (widget ou alerte).
 *
 * Calculette de l'inspection (13/11/2026) : à côté de chaque pesée par front,
 * l'alerte ouvre le même calcul au milieu de l'écran (calculette({titre,
 * cible, valider})), au-dessus de l'inspection et sans la recouvrir de côté.
 * « Valider » renvoie le poids pesé à l'alerte, qui le range dans le premier
 * front encore vide ; la calculette se vide pour la pesée suivante.
 */
(function (global) {
  "use strict";

  // Balance à afficheur, pastille « 5 » : même icône que la carte
  // « Inspections des produits finis » de l'onglet Qualité.
  var ICO = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11.5 20H5.5a3 3 0 0 1-3-3V5.5a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v5"/><rect x="6" y="5.5" width="9" height="4" rx="1"/><path d="M6.5 16.5H9.5"/><circle cx="17.5" cy="17.5" r="5"/><path d="M19.2 14.6h-3l-.4 2.7c.4-.3.9-.4 1.4-.4a1.65 1.65 0 0 1 0 3.3c-.6 0-1.1-.2-1.5-.6" stroke-width="1.6"/></svg>';
  var LS = "mysifa_poids_colle_v1";
  var W = { open: false, data: null, charge: false, edit: false, erreur: "", saisie: null, modal: null, info: "" };

  // ── Calcul ─────────────────────────────────────────────────────────────
  function nb(v) {
    var x = parseFloat(String(v == null ? "" : v).replace(",", "."));
    return isFinite(x) ? x : NaN;
  }
  function surface(s) {
    if (s.forme === "ronde") {
      var d = nb(s.diametre);
      return d > 0 ? Math.PI * (d / 2) * (d / 2) : NaN;
    }
    var l = nb(s.laize), h = nb(s.hauteur), r = nb(s.rayon);
    if (!(l > 0) || !(h > 0)) return NaN;
    if (!(r > 0)) r = 0;
    if (2 * r > Math.min(l, h)) return NaN;
    return l * h - 4 * (r * r - Math.PI * r * r / 4);
  }
  function calcul(s) {
    var S2 = surface(s), n = nb(s.nombre), p = nb(s.pese), f = nb(s.frontal);
    var enc = nb(s.encre), cov = nb(s.couverture);
    var encre = (enc > 0 && cov > 0) ? enc * cov / 100 : 0;
    if (!(S2 > 0)) return { champ: "format", manque: "Format incomplet ou rayon trop grand pour le format." };
    if (!(n >= 1)) return { champ: "nombre", manque: "Nombre d'étiquettes pesées." };
    if (!(f > 0)) return { champ: "frontal", manque: "Grammage du papier." };
    var theorique = S2 * n * (f + encre) / 1e6;
    if (!(p > 0)) return { champ: "pese", surface: S2, theorique: theorique, manque: "Poids pesé." };
    return { surface: S2, theorique: theorique, adhesif: (p - theorique) / (S2 * n) * 1e6 };
  }

  // ── Outils DOM ─────────────────────────────────────────────────────────
  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }
  function fmt(v, d) {
    return isFinite(v) ? Number(v).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d }) : "—";
  }
  // Partie numérotée de la calculette : 1 Format, 2 Matières, 3 Pesée.
  function partie(body, n, titre) {
    var p = el("section", "pc-partie");
    var t = el("div", "pc-partie-titre");
    t.appendChild(el("span", "n", String(n)));
    t.appendChild(document.createTextNode(titre));
    p.appendChild(t);
    body.appendChild(p);
    return p;
  }
  function champ(lib, input, unite) {
    var c = el("label", "pc-champ");
    var l = el("span", "pc-lib", lib);
    if (unite) l.appendChild(el("span", "pc-unite", " " + unite));
    c.appendChild(l);
    c.appendChild(input);
    return c;
  }
  function nombre(val, ph, onInput) {
    var i = el("input");
    i.type = "text";
    i.inputMode = "decimal";
    // Un exemple, pas une valeur : un chiffre gris passait pour déjà saisi
    // (« 70 » affiché, « Manque : grammage » en dessous).
    i.placeholder = ph ? "ex. " + ph : "";
    i.value = val == null ? "" : String(val);
    i.addEventListener("input", function () { onInput(i.value); });
    return i;
  }
  function lireLS() { try { return JSON.parse(localStorage.getItem(LS) || "null"); } catch (e) { return null; } }
  function ecrireLS() {
    try { localStorage.setItem(LS, JSON.stringify(W.saisie)); } catch (e) {}
    signalerChange();
  }
  var abonnes = [];
  function signalerChange() {
    abonnes.slice().forEach(function (fn) { try { fn(); } catch (e) {} });
  }
  function contexte() {
    try { return (global.mysifaPoidsColleContexte && global.mysifaPoidsColleContexte()) || {}; } catch (e) { return {}; }
  }
  function ref() { return (W.data && W.data.referentiel) || []; }
  function ligne(id) { return ref().filter(function (l) { return String(l.id) === String(id); })[0] || null; }
  function famille(code) { return ref().filter(function (l) { return l.famille === code; }); }

  // ── Saisie initiale : dossier en cours, sinon la dernière saisie ──────
  function depuisDossier(d) {
    var s = { dossier: d.no_dossier || "", forme: "rectangle", laize: "", hauteur: "", rayon: "", diametre: "",
              papier: "", frontal: "", anilox: "", encre: "", couverture: "0", nombre: "1", pese: "" };
    var f = d.format;
    if (f) {
      s.forme = f.forme;
      s.laize = f.laize != null ? f.laize : "";
      s.hauteur = f.hauteur != null ? f.hauteur : "";
      s.rayon = f.rayon != null ? f.rayon : "";
      s.diametre = f.diametre != null ? f.diametre : "";
    }
    var pc = d.papier && d.papier.choix ? ligne(d.papier.choix) : null;
    if (pc) { s.papier = String(pc.id); s.frontal = pc.grammage_gsm; }
    var an = (d.anilox || []).filter(function (a) { return a.choix; })[0];
    var al = an ? ligne(an.choix) : null;
    if (al) { s.anilox = String(al.id); s.encre = al.grammage_gsm; }
    return s;
  }

  async function charger(force) {
    var c = contexte();
    W.charge = true; W.erreur = "";
    rendre();
    try {
      var r = await fetch("/api/fabrication/poids-colle?no_dossier=" + encodeURIComponent(c.no_dossier || ""),
                          { credentials: "include", cache: "no-store" });
      if (!r.ok) throw new Error("Lecture impossible (" + r.status + ").");
      W.data = await r.json();
    } catch (e) {
      W.erreur = e.message || "Lecture impossible.";
      W.data = W.data || { referentiel: [], familles: [], dossier: {}, peut_modifier: false };
    }
    W.charge = false;
    var d = W.data.dossier || {};
    var mem = lireLS();
    if (force || !mem || (d.no_dossier || "") !== (mem.dossier || "")) {
      // Nouveau dossier : ses valeurs. Le nombre d'étiquettes pesées suit
      // l'habitude du poste, pas le dossier.
      W.saisie = depuisDossier(d);
      if (mem && mem.nombre) W.saisie.nombre = mem.nombre;
      ecrireLS();
    } else {
      W.saisie = mem;
    }
    rendre();
  }

  // ── Rendu ──────────────────────────────────────────────────────────────
  function selectMatiere(code, valeur, proposes, onChange) {
    var sel = el("select");
    sel.appendChild(new Option("Saisie libre", ""));
    var lignes = famille(code);
    var prop = lignes.filter(function (l) { return proposes.indexOf(l.id) >= 0; });
    var autres = lignes.filter(function (l) { return proposes.indexOf(l.id) < 0; });
    function opt(l) { return new Option(l.libelle + " — " + fmt(l.grammage_gsm, 1) + " g/m²", String(l.id)); }
    if (prop.length) {
      var g1 = document.createElement("optgroup");
      g1.label = "Proposé par la fiche";
      prop.forEach(function (l) { g1.appendChild(opt(l)); });
      sel.appendChild(g1);
      var g2 = document.createElement("optgroup");
      g2.label = "Autres";
      autres.forEach(function (l) { g2.appendChild(opt(l)); });
      sel.appendChild(g2);
    } else {
      autres.forEach(function (l) { sel.appendChild(opt(l)); });
    }
    sel.value = valeur || "";
    sel.addEventListener("change", function () { onChange(sel.value); });
    return sel;
  }

  function rendreCalcul(body) {
    var s = W.saisie, d = (W.data && W.data.dossier) || {}, ctx = contexte();
    var maj = function () { ecrireLS(); afficherResultat(); };

    var tete = el("div", "pc-dossier");
    if (d.no_dossier) {
      tete.appendChild(el("strong", null, "Dossier " + d.no_dossier));
      tete.appendChild(el("span", null, d.fiche ? " · fiche " + d.fiche.reference : " · pas de fiche technique"));
    } else {
      tete.appendChild(el("span", null, ctx.no_dossier ? "Dossier " + ctx.no_dossier + " introuvable au planning" : "Aucun dossier en cours — saisie libre"));
    }
    var recharger = el("button", "pc-lien", "Reprendre le dossier");
    recharger.type = "button";
    recharger.title = "Remettre le format et les matières du dossier en cours";
    recharger.addEventListener("click", function () { charger(true); });
    tete.appendChild(recharger);
    body.appendChild(tete);

    // 1. Format
    var pFormat = partie(body, 1, "Format de l'étiquette");
    var formes = el("div", "pc-seg");
    [["rectangle", "Rectangle"], ["ronde", "Ronde"]].forEach(function (f) {
      var b = el("button", s.forme === f[0] ? "on" : "", f[1]);
      b.type = "button";
      b.addEventListener("click", function () { s.forme = f[0]; ecrireLS(); rendre(); });
      formes.appendChild(b);
    });
    pFormat.appendChild(formes);
    var dims = el("div", "pc-ligne");
    if (s.forme === "ronde") {
      dims.appendChild(champ("Diamètre", nombre(s.diametre, "50", function (v) { s.diametre = v; maj(); }), "mm"));
    } else {
      dims.appendChild(champ("Laize", nombre(s.laize, "148", function (v) { s.laize = v; maj(); }), "mm"));
      dims.appendChild(champ("Hauteur", nombre(s.hauteur, "210", function (v) { s.hauteur = v; maj(); }), "mm"));
      dims.appendChild(champ("Rayon", nombre(s.rayon, "6", function (v) { s.rayon = v; maj(); }), "mm"));
    }
    pFormat.appendChild(dims);
    if (d.format && d.format.texte) pFormat.appendChild(el("div", "pc-aide", "Fiche : " + d.format.texte + (d.format.source === "dossier" ? " · dimensions du dossier" : "")));

    // 2. Matières
    var pMat = partie(body, 2, "Papier et encre");
    var inpF = nombre(s.frontal, "70", function (v) {
      s.frontal = v;
      var l = ligne(s.papier);
      if (l && nb(v) !== l.grammage_gsm) { s.papier = ""; selP.value = ""; }
      maj();
    });
    var selP = selectMatiere("frontal", s.papier, (d.papier && d.papier.candidats) || [], function (v) {
      s.papier = v;
      var l = ligne(v);
      if (l) { s.frontal = l.grammage_gsm; inpF.value = String(l.grammage_gsm); }
      maj();
    });
    var pap = el("div", "pc-ligne pc-matiere");
    pap.appendChild(champ("Papier", selP));
    pap.appendChild(champ("Grammage", inpF, "g/m²"));
    pMat.appendChild(pap);
    if (d.papier) {
      var txt = "Fiche : " + d.papier.texte;
      if (!d.papier.choix) txt += (d.papier.candidats || []).length > 1 ? " — plusieurs papiers possibles, à choisir" : " — absent du référentiel, saisir le grammage";
      pMat.appendChild(el("div", "pc-aide", txt));
    }
    if (d.glassine) pMat.appendChild(el("div", "pc-aide", "Glassine : " + d.glassine.texte + " — non comptée, l'étiquette se pèse décollée."));

    // Encre
    var inpE = nombre(s.encre, "2", function (v) {
      s.encre = v;
      var l = ligne(s.anilox);
      if (l && nb(v) !== l.grammage_gsm) { s.anilox = ""; selA.value = ""; }
      maj();
    });
    var selA = el("select");
    selA.appendChild(new Option("Sans encre / libre", ""));
    famille("anilox").forEach(function (l) { selA.appendChild(new Option(l.libelle + " — " + fmt(l.grammage_gsm, 1) + " g/m²", String(l.id))); });
    selA.value = s.anilox || "";
    selA.addEventListener("change", function () {
      s.anilox = selA.value;
      var l = ligne(selA.value);
      s.encre = l ? l.grammage_gsm : "";
      inpE.value = String(s.encre);
      maj();
    });
    var enc = el("div", "pc-ligne pc-matiere");
    enc.appendChild(champ("Anilox", selA));
    enc.appendChild(champ("Encre", inpE, "g/m²"));
    enc.appendChild(champ("Couverture", nombre(s.couverture, "30", function (v) { s.couverture = v; maj(); }), "%"));
    pMat.appendChild(enc);
    if ((d.anilox || []).length) {
      pMat.appendChild(el("div", "pc-aide", "Fiche : " + d.anilox.map(function (a) { return "tête " + a.tete + " " + a.texte; }).join(" · ")));
    }

    // 3. Pesée
    var pPes = partie(body, 3, "Pesée");
    var pes = el("div", "pc-ligne pc-pesee");
    var inpN = nombre(s.nombre, "1", function (v) { s.nombre = v; maj(); });
    pes.appendChild(champ("Étiquettes pesées", inpN));
    var inpP = nombre(s.pese, "3,043", function (v) { s.pese = v; maj(); });
    pes.appendChild(champ("Poids pesé", inpP, "g"));
    pPes.appendChild(pes);
    // Champ à remplir pour avoir un résultat : entouré, plutôt qu'une phrase.
    var aRemplir = { format: Array.prototype.slice.call(dims.querySelectorAll("input")), nombre: [inpN], frontal: [inpF], pese: [inpP] };

    var res = el("div", "pc-res pc-vide");
    var val = el("div", "pc-res-val", "—");
    var lib = el("div", "pc-res-lbl", "g/m² d'adhésif");
    var det = el("div", "pc-res-det");
    res.append(val, lib, det);
    body.appendChild(res);
    function afficherResultat() {
      var r = calcul(s);
      if (valider) {
        var cible = W.modal && W.modal.cible ? W.modal.cible() : "";
        valider.textContent = cible ? "Valider → " + cible : "Valider";
        valider.disabled = !(nb(s.pese) > 0) || !cible;
      }
      Object.keys(aRemplir).forEach(function (k) {
        aRemplir[k].forEach(function (i) { i.classList.toggle("pc-manque", r.champ === k); });
      });
      det.textContent = r.surface ? "Surface " + fmt(r.surface, 0) + " mm² · sans colle " + fmt(r.theorique, 3) + " g" : "";
      if (r.adhesif != null) {
        val.textContent = fmt(r.adhesif, 1);
        lib.textContent = "g/m² d'adhésif";
        res.classList.remove("pc-vide");
        res.classList.toggle("pc-neg", r.adhesif < 0);
        if (r.adhesif < 0) lib.textContent = "négatif : poids pesé ou grammage du papier à revoir";
      } else {
        val.textContent = "";
        lib.textContent = "À remplir : " + r.manque.charAt(0).toLowerCase() + r.manque.slice(1);
        res.classList.add("pc-vide");
        res.classList.remove("pc-neg");
      }
    }
    var valider = null;
    if (W.modal) {
      var bloc = el("div", "pc-valider-bloc");
      var info = el("div", "pc-info", W.info || "");
      valider = el("button", "pc-btn pc-btn-accent pc-valider");
      valider.type = "button";
      valider.addEventListener("click", function () {
        var p = nb(s.pese);
        if (!(p > 0) || !W.modal) return;
        var r = W.modal.valider ? W.modal.valider(p) : null;
        if (!r || !r.libelle) { W.info = "Aucun front libre : en ajouter un dans l'inspection."; rendre(); return; }
        W.info = r.libelle + " : " + fmt(p, 3) + " g enregistré.";
        s.pese = "";
        ecrireLS();
        if (r.fini) { fermerCalculette(); return; }
        rendre();
      });
      bloc.append(valider, info);
      body.appendChild(bloc);
    }
    afficherResultat();
    if (W.modal) setTimeout(function () { if (W.modal && inpP.isConnected) inpP.focus(); }, 30);

    body.appendChild(el("div", "pc-aide", "Valeurs de grammage indicatives : le poids du frontal se prend sur chaque bobine et s'annote dessus."));
    var liens = el("div", "pc-liens");
    if (global.MySifaPesees && !W.modal) {
      var h = el("button", "pc-lien", "Inspections des produits finis");
      h.type = "button";
      h.addEventListener("click", function () {
        // Saisie prod : l'onglet Qualité ; ailleurs, la fenêtre.
        if (typeof global.mysifaAllerInspections === "function") { ouvrir(false); global.mysifaAllerInspections(); }
        else global.MySifaPesees.ouvrir({ machine: ctx.machine || "", no_dossier: "" });
      });
      liens.appendChild(h);
    }
    if (W.data && W.data.peut_modifier) {
      var g = el("button", "pc-lien", "Gérer les grammages");
      g.type = "button";
      g.addEventListener("click", function () { W.edit = true; rendre(); });
      liens.appendChild(g);
    }
    body.appendChild(liens);
  }

  function rendreEdition(body) {
    var familles = (W.data && W.data.familles || []).filter(function (f) { return f.code !== "complexe"; });
    var lignes = ref().map(function (l) { return { id: l.id, libelle: l.libelle, famille: l.famille || "frontal", grammage_gsm: l.grammage_gsm }; });
    var liste = el("div", "pc-edit");
    var err = el("div", "pc-err");
    function dessiner() {
      liste.textContent = "";
      lignes.forEach(function (l, i) {
        var r = el("div", "pc-edit-ligne");
        var lib = el("input", "pc-edit-lib");
        lib.maxLength = 80;
        lib.placeholder = "Matière";
        lib.value = l.libelle;
        lib.addEventListener("input", function () { l.libelle = lib.value; });
        var fam = el("select", "pc-edit-fam");
        familles.forEach(function (f) { fam.appendChild(new Option(f.libelle, f.code)); });
        fam.value = l.famille;
        fam.addEventListener("change", function () { l.famille = fam.value; });
        var g = nombre(l.grammage_gsm, "g/m²", function (v) { l.grammage_gsm = v; });
        g.className = "pc-edit-g";
        var x = el("button", "pc-edit-x", "×");
        x.type = "button";
        x.title = "Retirer";
        x.addEventListener("click", function () { lignes.splice(i, 1); dessiner(); });
        r.append(lib, fam, g, x);
        liste.appendChild(r);
      });
    }
    dessiner();
    var ajout = el("button", "pc-lien", "+ Ajouter une matière");
    ajout.type = "button";
    ajout.addEventListener("click", function () { lignes.push({ libelle: "", famille: "frontal", grammage_gsm: "" }); dessiner(); });
    var annuler = el("button", "pc-btn", "Annuler");
    annuler.type = "button";
    annuler.addEventListener("click", function () { W.edit = false; rendre(); });
    var ok = el("button", "pc-btn pc-btn-accent", "Enregistrer");
    ok.type = "button";
    ok.addEventListener("click", async function () {
      err.textContent = "";
      var items = lignes.map(function (l) {
        return { id: l.id, libelle: String(l.libelle || "").trim(), famille: l.famille,
                 grammage_gsm: String(l.grammage_gsm == null ? "" : l.grammage_gsm).replace(",", ".") };
      }).filter(function (l) { return l.libelle || l.grammage_gsm; });
      ok.disabled = true;
      try {
        var r = await fetch("/api/stock/metrage-epaisseurs", {
          method: "PUT", credentials: "include", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ perimetre: "grammage", items: items }),
        });
        var d = await r.json().catch(function () { return {}; });
        if (!r.ok) throw new Error((d && d.detail) || "Enregistrement impossible.");
        W.data.referentiel = (Array.isArray(d) ? d : []).filter(function (l) { return l.grammage_gsm != null; });
        W.edit = false;
        if (typeof global.showToast === "function") global.showToast("Grammages enregistrés.", "success");
        rendre();
      } catch (e) {
        err.textContent = e.message || "Enregistrement impossible.";
        ok.disabled = false;
      }
    });
    var actions = el("div", "pc-edit-actions");
    actions.append(annuler, ok);
    body.append(el("div", "pc-aide", "Grammages types en g/m². Anilox : dépôt d'encre d'un aplat à 100 %. Les épaisseurs (Métrage bobine) ne sont pas touchées."),
                liste, ajout, err, actions);
  }

  function rendre() {
    var panel = document.getElementById(W.modal ? "pc-modal" : "pc-panel");
    if (!panel) return;
    panel.textContent = "";
    var head = el("div", "mysifa-dock-panel-head");
    head.appendChild(el("span", "mysifa-dock-panel-title",
      W.edit ? "Grammages matière" : (W.modal && W.modal.titre ? "Poids de colle · " + W.modal.titre : "Poids de colle")));
    var x = el("button", "mysifa-dock-panel-close", "×");
    x.type = "button";
    x.setAttribute("aria-label", "Fermer");
    x.addEventListener("click", function () { if (W.modal) fermerCalculette(); else ouvrir(false); });
    head.appendChild(x);
    panel.appendChild(head);
    var body = el("div", "pc-body");
    panel.appendChild(body);
    if (W.erreur) body.appendChild(el("div", "pc-err", W.erreur));
    if (!W.saisie) { body.appendChild(el("div", "pc-aide", "Chargement…")); return; }
    if (W.edit) rendreEdition(body); else rendreCalcul(body);
  }

  function ouvrir(v) {
    if (v && W.modal) fermerCalculette();
    W.open = !!v;
    var panel = document.getElementById("pc-panel");
    if (panel) panel.style.display = W.open ? "" : "none";
    if (W.open) { W.edit = false; charger(false); }
    if (global.MySifaDock && typeof global.MySifaDock.layout === "function") global.MySifaDock.layout();
  }

  function monter() {
    if (document.getElementById("pc-fab")) return;
    var fab = el("button", "mysifa-dock-fab mysifa-dock-extra");
    fab.id = "pc-fab";
    fab.type = "button";
    fab.setAttribute("data-dock-panel", "pc-panel");
    fab.title = "Poids de colle";
    fab.setAttribute("aria-label", "Poids de colle");
    fab.innerHTML = ICO;  // SVG constant, aucune donnée
    fab.addEventListener("click", function () { ouvrir(!W.open); });
    document.body.appendChild(fab);
    var panel = el("div", "mysifa-dock-panel pc-panel");
    panel.id = "pc-panel";
    panel.style.display = "none";
    document.body.appendChild(panel);
    document.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") return;
      if (W.modal) { fermerCalculette(); return; }
      if (W.open && !document.getElementById("pf-overlay")) ouvrir(false);
    });
    if (global.MySifaDock && typeof global.MySifaDock.layout === "function") global.MySifaDock.layout();
  }

  // ── Calculette de l'inspection : au milieu de l'écran ─────────────────
  // opts : { cle, titre, cible() → libellé du front à remplir ou "",
  //          valider(poids) → {libelle, fini} ou null, ferme() }
  function calculette(opts) {
    if (W.open) ouvrir(false);
    if (W.modal && W.modal.ferme && W.modal !== opts) { try { W.modal.ferme(); } catch (e) {} }
    W.modal = opts || {};
    W.info = "";
    W.edit = false;
    var fond = document.getElementById("pc-modal-fond");
    if (!fond) {
      fond = el("div", "pc-modal-fond");
      fond.id = "pc-modal-fond";
      fond.addEventListener("click", function (e) { if (e.target === fond) fermerCalculette(); });
      var panel = el("div", "pc-modal");
      panel.id = "pc-modal";
      panel.setAttribute("role", "dialog");
      panel.setAttribute("aria-label", "Poids de colle");
      fond.appendChild(panel);
      document.body.appendChild(fond);
    }
    fond.hidden = false;
    if (W.saisie) rendre();
    pret().then(rendre, rendre);
  }
  function fermerCalculette() {
    var m = W.modal;
    W.modal = null;
    W.info = "";
    var fond = document.getElementById("pc-modal-fond");
    if (fond) { fond.hidden = true; var p = document.getElementById("pc-modal"); if (p) p.textContent = ""; }
    if (m && m.ferme) { try { m.ferme(); } catch (e) {} }
  }
  // L'alerte relit le libellé du prochain front après une saisie à la main.
  function rafraichirCalculette() { if (W.modal && !W.edit) rendre(); }

  // ── Calcul pour l'alerte d'inspection ──────────────────────────────────
  var enCours = null;
  // Réglages chargés pour le dossier en cours (sans ouvrir le widget).
  function pret() {
    var c = contexte();
    if (W.saisie && (!c.no_dossier || String(c.no_dossier) === String(W.saisie.dossier || ""))) return Promise.resolve();
    if (!enCours) enCours = charger(false).then(function () { enCours = null; }, function () { enCours = null; });
    return enCours;
  }
  // Grammage d'adhésif pour un poids pesé, avec les réglages en cours.
  function grammage(poids) {
    if (!W.saisie) return { manque: "Réglages en cours de chargement." };
    var s = {};
    Object.keys(W.saisie).forEach(function (k) { s[k] = W.saisie[k]; });
    s.pese = poids;
    return calcul(s);
  }
  // « 148 × 210 mm, rayon 6 · papier 70 g/m² · encre 2 g/m² à 30 % »
  function resume() {
    var s = W.saisie;
    if (!s) return "";
    var f = s.forme === "ronde"
      ? (nb(s.diametre) > 0 ? "Ø " + fmt(nb(s.diametre), 1).replace(/,0$/, "") + " mm" : "format à saisir")
      : (nb(s.laize) > 0 && nb(s.hauteur) > 0
          ? fmt(nb(s.laize), 1).replace(/,0$/, "") + " × " + fmt(nb(s.hauteur), 1).replace(/,0$/, "") + " mm"
            + (nb(s.rayon) > 0 ? ", rayon " + fmt(nb(s.rayon), 1).replace(/,0$/, "") : "")
          : "format à saisir");
    var parts = [f, nb(s.frontal) > 0 ? "papier " + fmt(nb(s.frontal), 1).replace(/,0$/, "") + " g/m²" : "papier à saisir"];
    if (nb(s.encre) > 0 && nb(s.couverture) > 0) {
      parts.push("encre " + fmt(nb(s.encre), 1).replace(/,0$/, "") + " g/m² à " + fmt(nb(s.couverture), 0) + " %");
    }
    return parts.join(" · ");
  }
  var REGLABLES = ["nombre", "forme", "laize", "hauteur", "rayon", "diametre", "frontal", "encre", "couverture"];
  function regler(v) {
    if (!W.saisie || !v) return;
    REGLABLES.forEach(function (k) {
      if (v[k] == null) return;
      W.saisie[k] = String(v[k]);
    });
    // Un grammage retouché à la main ne correspond plus à la matière choisie.
    var lp = ligne(W.saisie.papier);
    if (v.frontal != null && lp && nb(v.frontal) !== lp.grammage_gsm) W.saisie.papier = "";
    var la = ligne(W.saisie.anilox);
    if (v.encre != null && la && nb(v.encre) !== la.grammage_gsm) W.saisie.anilox = "";
    ecrireLS();
    if ((W.open || W.modal) && !W.edit) rendre();
  }

  global.MySifaPoidsColle = {
    monter: monter, ouvrir: ouvrir, _calcul: calcul, _surface: surface,
    calculette: calculette, fermerCalculette: fermerCalculette, rafraichirCalculette: rafraichirCalculette,
    calculetteOuverte: function (cle) { return !!W.modal && (cle == null || W.modal.cle === cle); },
    pret: pret, grammage: grammage, resume: resume, regler: regler,
    nombre: function () { return W.saisie ? W.saisie.nombre : ""; },
    valeurs: function () { var c = {}; if (W.saisie) Object.keys(W.saisie).forEach(function (k) { c[k] = W.saisie[k]; }); return c; },
    dossier: function () { return (W.data && W.data.dossier) || {}; },
    reprendre: function () { return charger(true); },
    abonner: function (fn) { if (typeof fn === "function" && abonnes.indexOf(fn) < 0) abonnes.push(fn); },
    desabonner: function (fn) { var i = abonnes.indexOf(fn); if (i >= 0) abonnes.splice(i, 1); },
  };
})(window);
