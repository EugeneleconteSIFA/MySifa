/*
 * MySifa — Saisie prod, onglet « Aide machine » (réservé au super admin le
 * temps de la mise au point ; l'accès se règle dans config.py,
 * ROLES_AIDE_MACHINE).
 *
 * Trois vues :
 *   probleme   le conducteur décrit un problème, joint au besoin une photo de
 *              l'écran d'alarme ; l'assistant répond à partir de la
 *              documentation de la machine (POST /api/aide-machine/demander),
 *              cite ses sources, dit quand la documentation ne couvre pas le
 *              cas. Les questions suivantes prolongent le même échange.
 *   fiches     routines, réglages, dépannage, formation : recherche, thème,
 *              lecture, et pour l'édition création / modification / retrait.
 *   documents  notices et documents rangés dans l'explorateur de documents
 *              (GED, dossier « Documentation machines ») ; envoi de fichiers.
 *
 *   MySifaAideMachine.vue({machine, machines, noDossier})  élément durable ;
 *       les appels suivants rendent le même élément (saisie conservée).
 *   MySifaAideMachine.etat() / aller(e) / surAdresse(cb)  adresse de la page
 *       (static/fabrication_url.js) : sous=fiches|documents, aide_fiche=<id>,
 *       aide_theme=<clé>.
 *
 * Le texte des fiches est un markdown léger rendu en DOM, tout en
 * textContent : aucune chaîne n'est injectée en HTML.
 */
(function (global) {
  "use strict";

  var SVG = "http://www.w3.org/2000/svg";
  var ICONES = {
    alerte: '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><path d="M12 9v4M12 17h.01"/>',
    livre: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
    dossier: '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
    photo: '<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/>',
    envoyer: '<path d="M22 2 11 13M22 2l-7 20-4-9-9-4 20-7z"/>',
    croix: '<path d="M18 6 6 18M6 6l12 12"/>',
    retour: '<path d="M19 12H5M12 19l-7-7 7-7"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    lien: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6M15 3h6v6M10 14 21 3"/>',
    pouce: '<path d="M7 10v12M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z"/>',
    pouceBas: '<path d="M17 14V2M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z"/>',
    crayon: '<path d="M12 20h9M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    chercher: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/>',
  };

  // ─── Outils DOM ─────────────────────────────────────────────────
  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }
  function icone(nom, taille) {
    var s = document.createElementNS(SVG, "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("width", taille || 16);
    s.setAttribute("height", taille || 16);
    s.setAttribute("fill", "none");
    s.setAttribute("stroke", "currentColor");
    s.setAttribute("stroke-width", "2");
    s.setAttribute("stroke-linecap", "round");
    s.setAttribute("stroke-linejoin", "round");
    s.setAttribute("aria-hidden", "true");
    s.innerHTML = ICONES[nom] || "";   // tracés constants ci-dessus
    return s;
  }
  function bouton(cls, nom, libelle, action) {
    var b = el("button", cls);
    b.type = "button";
    if (nom) b.appendChild(icone(nom, 16));
    if (libelle) b.appendChild(el("span", null, libelle));
    if (action) b.addEventListener("click", action);
    return b;
  }
  function toast(msg, type) {
    if (typeof global.showToast === "function") global.showToast(msg, type || "success");
  }
  async function appel(url, opt) {
    opt = opt || {};
    var init = { method: opt.method || "GET", credentials: "include", cache: "no-store" };
    if (opt.form) init.body = opt.form;
    else if (opt.body) { init.body = JSON.stringify(opt.body); init.headers = { "Content-Type": "application/json" }; }
    var r = await fetch(url, init);
    var d = await r.json().catch(function () { return {}; });
    if (!r.ok) throw new Error((d && d.detail) || ("Erreur " + r.status + "."));
    return d;
  }
  function q(params) {
    var u = new URLSearchParams();
    Object.keys(params).forEach(function (k) { if (params[k]) u.set(k, params[k]); });
    var s = u.toString();
    return s ? "?" + s : "";
  }

  // ─── Markdown léger des fiches ───────────────────────────────────
  // ## titre · ### sous-titre · 1. / - listes · | tableau | · > encadré ·
  // ![légende](/static/affiches/…) · **gras** · `chemin d'écran` · « [!] » impératif.
  function enLigne(parent, texte) {
    var morceaux = String(texte || "").split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
    morceaux.forEach(function (m) {
      if (!m) return;
      if (m.slice(0, 2) === "**" && m.slice(-2) === "**") parent.appendChild(el("strong", null, m.slice(2, -2)));
      else if (m[0] === "`" && m.slice(-1) === "`") parent.appendChild(el("span", "am-chemin", m.slice(1, -1)));
      else parent.appendChild(document.createTextNode(m));
    });
    return parent;
  }
  function imperatif(texte) {
    var t = String(texte || "");
    if (t.indexOf("[!] ") === 0) return { imp: true, t: t.slice(4) };
    return { imp: false, t: t };
  }
  function imageSure(url) {
    return /^\/static\/affiches\/[A-Za-z0-9_\-\/.]+\.(jpg|jpeg|png|webp|gif)$/i.test(url) && url.indexOf("..") === -1;
  }
  function rendreFiche(texte) {
    var racine = el("div", "am-fiche-texte");
    String(texte || "").split(/\n{2,}/).forEach(function (bloc) {
      bloc = bloc.trim();
      if (!bloc) return;
      var lignes = bloc.split("\n");
      var img = /^!\[([^\]]*)\]\(([^)]+)\)$/.exec(bloc);
      if (img) {
        if (!imageSure(img[2])) return;
        var fig = el("figure", "am-figure");
        var im = el("img");
        im.src = img[2]; im.alt = img[1].replace(/\*\*/g, ""); im.loading = "lazy";
        fig.appendChild(im);
        if (img[1]) fig.appendChild(enLigne(el("figcaption"), img[1]));
        racine.appendChild(fig);
        return;
      }
      if (bloc.indexOf("### ") === 0) {
        var i3 = imperatif(bloc.slice(4));
        racine.appendChild(enLigne(el("h5", "am-h3" + (i3.imp ? " am-imp" : "")), i3.t));
        return;
      }
      if (bloc.indexOf("## ") === 0) { racine.appendChild(enLigne(el("h4", "am-h2"), bloc.slice(3))); return; }
      if (lignes.every(function (l) { return l.charAt(0) === "|"; })) {
        var table = el("table", "am-table");
        var lignesT = lignes.filter(function (l) { return !/^\|(\s*-+\s*\|)+\s*$/.test(l); });
        lignesT.forEach(function (l, i) {
          var tr = el("tr");
          var cells = l.replace(/^\|/, "").replace(/\|\s*$/, "").split("|");
          var vides = cells.slice(1).every(function (c) { return !c.trim(); });
          cells.forEach(function (c, j) {
            if (vides && j > 0) return;
            var td = el(i === 0 ? "th" : "td");
            if (vides && cells.length > 1) { td.colSpan = cells.length; td.className = "am-table-groupe"; }
            enLigne(td, c.trim());
            tr.appendChild(td);
          });
          table.appendChild(tr);
        });
        var defil = el("div", "am-table-defil");
        defil.appendChild(table);
        racine.appendChild(defil);
        return;
      }
      if (lignes.every(function (l) { return /^(\d+\.|-) /.test(l); })) {
        var ordonnee = /^\d+\./.test(lignes[0]);
        var liste = el(ordonnee ? "ol" : "ul", "am-liste");
        lignes.forEach(function (l) {
          var x = imperatif(l.replace(/^(\d+\.|-) /, ""));
          liste.appendChild(enLigne(el("li", x.imp ? "am-imp" : null), x.t));
        });
        racine.appendChild(liste);
        return;
      }
      if (bloc.charAt(0) === ">") {
        racine.appendChild(enLigne(el("div", "am-encadre"), lignes.map(function (l) { return l.replace(/^>\s?/, ""); }).join(" ")));
        return;
      }
      var p = el("p", /^_.*_$/.test(bloc) ? "am-pourquoi" : null);
      enLigne(p, bloc.replace(/^_(.*)_$/, "$1").replace(/\n/g, " "));
      racine.appendChild(p);
    });
    return racine;
  }

  // ─── État ───────────────────────────────────────────────────────
  var R = null;                 // élément racine
  var ecouteurs = [];
  var E = {
    vue: "probleme", machine: "", machineChoisie: false, machines: [], noDossier: "",
    ref: null,                  // référentiel
    question: "", photo: null, photoUrl: "", envoi: false, erreur: "",
    echange: [],                // [{question, reponse}] de l'échange en cours
    recentes: null,
    fiches: null, ficheQ: "", ficheTheme: "", fiche: null, ficheId: null, edition: null,
    docs: null, envoiDocs: false,
  };
  function signaler() { ecouteurs.forEach(function (cb) { try { cb(); } catch (e) {} }); }
  function libTheme(cle) {
    var t = ((E.ref && E.ref.themes) || []).find(function (x) { return x.cle === cle; });
    return t ? t.libelle : cle;
  }

  async function chargerRef() {
    if (E.ref) return;
    try { E.ref = await appel("/api/aide-machine/referentiel"); }
    catch (e) { E.erreur = e.message; }
  }
  async function chargerRecentes() {
    try { E.recentes = (await appel("/api/aide-machine/historique" + q({ machine: E.machine, limite: 10 }))).questions || []; }
    catch (e) { E.recentes = []; }
    rendre();
  }
  async function chargerFiches() {
    E.fiches = null; rendre();
    try {
      E.fiches = (await appel("/api/aide-machine/fiches" + q({ machine: E.machine, theme: E.ficheTheme, q: E.ficheQ }))).fiches || [];
    } catch (e) { E.fiches = []; toast(e.message, "danger"); }
    rendre();
  }
  async function ouvrirFiche(id) {
    E.vue = "fiches"; E.ficheId = id; E.fiche = null; E.edition = null; rendre(); signaler();
    try { E.fiche = await appel("/api/aide-machine/fiches/" + encodeURIComponent(id)); }
    catch (e) { toast(e.message, "danger"); E.ficheId = null; }
    rendre(); signaler();
    if (R) R.scrollIntoView({ block: "start" });
  }
  async function chargerDocs() {
    E.docs = null; rendre();
    try { E.docs = (await appel("/api/aide-machine/documents" + q({ machine: E.machine }))).documents || []; }
    catch (e) { E.docs = []; toast(e.message, "danger"); }
    rendre();
  }
  function ouvrirDocument(id) {
    global.open("/api/aide-machine/documents/" + encodeURIComponent(id) + "/fichier", "_blank", "noopener");
  }
  function ouvrirSource(s) {
    if (s.type === "fiche") ouvrirFiche(s.id);
    else ouvrirDocument(s.id);
  }

  function changerVue(v) {
    E.vue = v; E.ficheId = null; E.fiche = null; E.edition = null;
    if (v === "fiches") chargerFiches();
    if (v === "documents") chargerDocs();
    if (v === "probleme" && E.recentes === null) chargerRecentes();
    rendre(); signaler();
  }
  function changerMachine(m) {
    if (m === E.machine) return;
    E.machine = m; E.machineChoisie = true; E.echange = []; E.recentes = null;
    if (E.vue === "fiches" && !E.ficheId) chargerFiches();
    if (E.vue === "documents") chargerDocs();
    if (E.vue === "probleme") chargerRecentes();
    rendre();
  }

  // ─── Diagnostic ─────────────────────────────────────────────────
  async function demander() {
    var texte = E.question.trim();
    if (!texte && !E.photo) { E.erreur = "Décrire le problème ou joindre une photo."; rendre(); return; }
    if (!E.machine) { E.erreur = "Choisir la machine."; rendre(); return; }
    E.envoi = true; E.erreur = ""; rendre();
    var f = new FormData();
    f.append("question", texte);
    f.append("machine", E.machine);
    if (E.noDossier) f.append("no_dossier", E.noDossier);
    f.append("historique", JSON.stringify(E.echange.map(function (x) {
      return { question: x.question, resume: (x.reponse && x.reponse.resume) || "" };
    })));
    if (E.photo) f.append("photo", E.photo, E.photo.name || "photo.jpg");
    try {
      var rep = await appel("/api/aide-machine/demander", { method: "POST", form: f });
      E.echange.push({ question: rep.question, reponse: rep, photo: E.photoUrl });
      E.question = ""; E.photo = null; E.photoUrl = "";
      E.recentes = null; chargerRecentes();
    } catch (e) {
      E.erreur = e.message;
    }
    E.envoi = false; rendre();
    var der = R && R.querySelector(".am-reponse:last-of-type");
    if (der) der.scrollIntoView({ block: "start", behavior: "smooth" });
  }
  async function avis(rep, utile, zone) {
    try {
      await appel("/api/aide-machine/questions/" + rep.id + "/avis", { method: "POST", body: { utile: utile } });
      rep.avis = utile ? 1 : 0;
      zone.textContent = utile ? "Merci, réponse notée utile." : "Noté. La documentation sera complétée.";
    } catch (e) { toast(e.message, "danger"); }
  }

  function vueReponse(x) {
    var r = x.reponse || {};
    var carte = el("div", "am-carte am-reponse");
    var tete = el("div", "am-rep-tete");
    tete.appendChild(el("div", "am-rep-question", x.question));
    var couv = { oui: ["Documenté", "ok"], partiel: ["Documenté en partie", "partiel"], non: ["Hors documentation", "non"] }[r.couvert || "partiel"];
    tete.appendChild(el("span", "am-badge am-badge-" + couv[1], couv[0]));
    carte.appendChild(tete);
    if (x.photo) { var im = el("img", "am-rep-photo"); im.src = x.photo; im.alt = "Photo jointe"; carte.appendChild(im); }
    if (r.securite) {
      var sec = el("div", "am-securite");
      sec.appendChild(icone("alerte", 18));
      sec.appendChild(el("div", null, r.securite));
      carte.appendChild(sec);
    }
    if (r.resume) carte.appendChild(el("p", "am-rep-resume", r.resume));
    if ((r.etapes || []).length) {
      var ol = el("ol", "am-etapes");
      r.etapes.forEach(function (e) {
        var li = el("li");
        li.appendChild(el("div", "am-etape-texte", e.texte));
        if ((e.sources || []).length) {
          var srcs = el("div", "am-sources");
          e.sources.forEach(function (s) {
            srcs.appendChild(bouton("am-source", s.type === "fiche" ? "livre" : "dossier", s.titre, function () { ouvrirSource(s); }));
          });
          li.appendChild(srcs);
        }
        ol.appendChild(li);
      });
      carte.appendChild(ol);
    }
    if (r.si_ca_ne_suffit_pas) {
      var suite = el("div", "am-suite");
      suite.appendChild(el("span", "am-lib", "Si ça ne suffit pas"));
      suite.appendChild(el("div", null, r.si_ca_ne_suffit_pas));
      carte.appendChild(suite);
    }
    if ((r.questions || []).length) {
      var qs = el("div", "am-precisions");
      qs.appendChild(el("span", "am-lib", "Pour préciser"));
      r.questions.forEach(function (t) {
        qs.appendChild(bouton("am-pastille", null, t, function () {
          E.question = t + " "; rendre();
          var ta = R.querySelector(".am-question"); if (ta) { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }
        }));
      });
      carte.appendChild(qs);
    }
    if ((r.a_lire || []).length) {
      var lire = el("div", "am-sources am-a-lire");
      lire.appendChild(el("span", "am-lib", "À lire"));
      r.a_lire.forEach(function (s) {
        lire.appendChild(bouton("am-source", s.type === "fiche" ? "livre" : "dossier", s.titre, function () { ouvrirSource(s); }));
      });
      carte.appendChild(lire);
    }
    if (r.id) {
      var pied = el("div", "am-rep-pied");
      if (r.avis === 1 || r.avis === 0) pied.textContent = r.avis ? "Réponse notée utile." : "Réponse notée pas utile.";
      else {
        pied.appendChild(el("span", null, "Cette réponse a-t-elle aidé ?"));
        pied.appendChild(bouton("am-btn-sec", "pouce", "Oui", function () { avis(r, true, pied); }));
        pied.appendChild(bouton("am-btn-sec", "pouceBas", "Non", function () { avis(r, false, pied); }));
      }
      carte.appendChild(pied);
    }
    return carte;
  }

  function vueProbleme() {
    var z = el("div", "am-col");
    E.echange.forEach(function (x) { z.appendChild(vueReponse(x)); });

    var form = el("div", "am-carte am-form");
    form.appendChild(el("label", "am-lib", E.echange.length ? "Suite de l'échange" : "Décrire le problème"));
    var ta = el("textarea", "am-input am-question");
    ta.rows = 3;
    ta.placeholder = E.echange.length
      ? "Ce qui a été fait, ce qui se passe maintenant…"
      : "Message ou numéro d'alarme, ce qu'on voit, depuis quand, sur quel poste…";
    ta.value = E.question;
    ta.addEventListener("input", function () { E.question = ta.value; });
    ta.addEventListener("keydown", function (ev) { if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) demander(); });
    form.appendChild(ta);

    var ligne = el("div", "am-form-ligne");
    var fichier = el("input");
    fichier.type = "file"; fichier.accept = "image/*"; fichier.setAttribute("capture", "environment"); fichier.hidden = true;
    fichier.addEventListener("change", function () {
      var f = fichier.files && fichier.files[0];
      if (!f) return;
      if (E.photoUrl) URL.revokeObjectURL(E.photoUrl);
      E.photo = f; E.photoUrl = URL.createObjectURL(f); rendre();
    });
    ligne.appendChild(fichier);
    if (E.photo) {
      var vign = el("div", "am-vignette");
      var im = el("img"); im.src = E.photoUrl; im.alt = "Photo jointe";
      vign.appendChild(im);
      vign.appendChild(bouton("am-vignette-x", "croix", null, function () {
        URL.revokeObjectURL(E.photoUrl); E.photo = null; E.photoUrl = ""; rendre();
      }));
      vign.lastChild.setAttribute("aria-label", "Retirer la photo");
      ligne.appendChild(vign);
    } else {
      ligne.appendChild(bouton("am-btn-sec", "photo", "Photo de l'écran ou du défaut", function () { fichier.click(); }));
    }
    ligne.appendChild(el("span", "am-espace"));
    if (E.echange.length) ligne.appendChild(bouton("am-btn-sec", null, "Nouvelle question", function () { E.echange = []; E.question = ""; rendre(); }));
    var go = bouton("am-btn", "envoyer", E.envoi ? "Recherche dans la documentation…" : "Demander", demander);
    go.disabled = E.envoi;
    ligne.appendChild(go);
    form.appendChild(ligne);
    if (E.erreur) form.appendChild(el("div", "am-erreur", E.erreur));
    if (!E.echange.length) form.appendChild(el("div", "am-note",
      "L'assistant lit les fiches et documents de " + (E.machine || "la machine") +
      " ainsi que les dernières saisies. En cas de doute sur la sécurité : arrêter la machine et appeler le chef d'atelier."));
    z.appendChild(form);

    if (!E.echange.length) {
      var raccourcis = el("div", "am-carte");
      raccourcis.appendChild(el("div", "am-lib", "Routines"));
      var p = el("div", "am-pastilles");
      ["routine_matin", "preparation", "fin_journee", "depannage"].forEach(function (t) {
        p.appendChild(bouton("am-pastille", "livre", libTheme(t), function () {
          E.ficheTheme = t; E.ficheQ = ""; changerVue("fiches");
        }));
      });
      raccourcis.appendChild(p);
      z.appendChild(raccourcis);
    }

    if (E.recentes && E.recentes.length && !E.echange.length) {
      var rec = el("div", "am-carte");
      rec.appendChild(el("div", "am-lib", "Questions récentes · " + E.machine));
      var ul = el("div", "am-recentes");
      E.recentes.forEach(function (x) {
        var b = el("button", "am-recente"); b.type = "button";
        b.appendChild(el("span", "am-recente-q", x.question));
        b.appendChild(el("span", "am-recente-m", (x.user_nom || "") + " · " + String(x.cree_le || "").replace("T", " ").slice(0, 16)));
        b.addEventListener("click", function () {
          var rep = Object.assign({ id: x.id, avis: x.avis }, x.reponse || {});
          E.echange = [{ question: x.question, reponse: rep }]; rendre();
        });
        ul.appendChild(b);
      });
      rec.appendChild(ul);
      z.appendChild(rec);
    }
    return z;
  }

  // ─── Fiches ─────────────────────────────────────────────────────
  function peutEditer() { return !!(E.ref && E.ref.edition); }

  function vueFiches() {
    if (E.edition) return vueEditeur();
    if (E.ficheId) return vueLecture();
    var z = el("div", "am-col");
    var barre = el("div", "am-carte am-filtres");
    var rech = el("div", "am-recherche");
    rech.appendChild(icone("chercher", 16));
    var inp = el("input", "am-input am-rech-input");
    inp.type = "search"; inp.placeholder = "Chercher : fondoir, tension, alarme 28, mandrin…"; inp.value = E.ficheQ;
    var minuterie = 0;
    inp.addEventListener("input", function () {
      E.ficheQ = inp.value; clearTimeout(minuterie);
      minuterie = setTimeout(function () { chargerFiches(); signaler(); }, 300);
    });
    inp.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && E.ficheQ) { E.ficheQ = ""; clearTimeout(minuterie); chargerFiches(); }
    });
    rech.appendChild(inp);
    barre.appendChild(rech);
    var p = el("div", "am-pastilles");
    var tous = bouton("am-pastille" + (E.ficheTheme ? "" : " actif"), null, "Tous les thèmes", function () { E.ficheTheme = ""; chargerFiches(); signaler(); });
    p.appendChild(tous);
    ((E.ref && E.ref.themes) || []).forEach(function (t) {
      p.appendChild(bouton("am-pastille" + (E.ficheTheme === t.cle ? " actif" : ""), null, t.libelle, function () {
        E.ficheTheme = E.ficheTheme === t.cle ? "" : t.cle; chargerFiches(); signaler();
      }));
    });
    barre.appendChild(p);
    if (peutEditer()) {
      var act = el("div", "am-form-ligne");
      act.appendChild(el("span", "am-espace"));
      act.appendChild(bouton("am-btn-sec", "plus", "Nouvelle fiche", function () {
        E.edition = { titre: "", theme: E.ficheTheme || "formation", machines: E.machine ? [E.machine] : [], equipement: "", contenu: "" };
        rendre();
      }));
      barre.appendChild(act);
    }
    z.appendChild(barre);

    if (E.fiches === null) { z.appendChild(el("div", "am-vide", "Chargement…")); return z; }
    if (!E.fiches.length) { z.appendChild(el("div", "am-vide", E.ficheQ ? "Aucun résultat pour « " + E.ficheQ + " »." : "Aucune fiche pour ce thème.")); return z; }
    var grille = el("div", "am-grille");
    E.fiches.forEach(function (f) {
      var c = el("button", "am-fiche-carte"); c.type = "button";
      var meta = el("div", "am-fiche-meta");
      meta.appendChild(el("span", "am-tag", libTheme(f.theme)));
      if (f.equipement) meta.appendChild(el("span", "am-tag am-tag-neutre", f.equipement));
      c.appendChild(meta);
      c.appendChild(el("div", "am-fiche-titre", f.titre));
      if (f.extrait) c.appendChild(el("div", "am-fiche-extrait", f.extrait));
      c.appendChild(el("div", "am-fiche-portee", (f.machines && f.machines.length ? f.machines.join(", ") : "Toutes machines") + (f.source ? " · " + f.source : "")));
      c.addEventListener("click", function () { ouvrirFiche(f.id); });
      grille.appendChild(c);
    });
    z.appendChild(grille);
    return z;
  }

  function vueLecture() {
    var z = el("div", "am-col");
    var carte = el("div", "am-carte am-lecture");
    var barre = el("div", "am-form-ligne");
    barre.appendChild(bouton("am-btn-sec", "retour", "Fiches", function () { E.ficheId = null; E.fiche = null; if (E.fiches === null) chargerFiches(); rendre(); signaler(); }));
    barre.appendChild(el("span", "am-espace"));
    var f = E.fiche;
    if (f && f.source_url) {
      var a = el("a", "am-btn-sec");
      a.href = f.source_url; a.target = "_blank"; a.rel = "noopener";
      a.appendChild(icone("lien", 16)); a.appendChild(el("span", null, "Version illustrée"));
      barre.appendChild(a);
    }
    if (f && peutEditer()) barre.appendChild(bouton("am-btn-sec", "crayon", "Modifier", function () {
      E.edition = { id: f.id, titre: f.titre, theme: f.theme, machines: (f.machines || []).slice(), equipement: f.equipement || "", contenu: f.contenu || "" };
      rendre();
    }));
    carte.appendChild(barre);
    if (!f) { carte.appendChild(el("div", "am-vide", "Chargement…")); z.appendChild(carte); return z; }
    var meta = el("div", "am-fiche-meta");
    meta.appendChild(el("span", "am-tag", libTheme(f.theme)));
    if (f.equipement) meta.appendChild(el("span", "am-tag am-tag-neutre", f.equipement));
    meta.appendChild(el("span", "am-fiche-portee", (f.machines && f.machines.length ? f.machines.join(", ") : "Toutes machines")));
    carte.appendChild(meta);
    carte.appendChild(el("h3", "am-lecture-titre", f.titre));
    carte.appendChild(rendreFiche(f.contenu));
    var src = [f.source, f.maj_par ? "modifiée par " + f.maj_par + " le " + String(f.maj_le || "").slice(0, 10) : ""].filter(Boolean).join(" · ");
    if (src) carte.appendChild(el("div", "am-note", src));
    z.appendChild(carte);
    return z;
  }

  function vueEditeur() {
    var d = E.edition;
    var carte = el("div", "am-carte am-form");
    carte.appendChild(el("h3", "am-lecture-titre", d.id ? "Modifier la fiche" : "Nouvelle fiche"));
    function champ(lib, input) {
      var c = el("label", "am-champ");
      c.appendChild(el("span", "am-lib", lib));
      c.appendChild(input);
      return c;
    }
    var titre = el("input", "am-input am-ed-titre"); titre.value = d.titre; titre.maxLength = 160;
    titre.addEventListener("input", function () { d.titre = titre.value; });
    carte.appendChild(champ("Titre", titre));
    var ligne = el("div", "am-form-ligne am-form-haut");
    var theme = el("select", "am-input");
    ((E.ref && E.ref.themes) || []).forEach(function (t) {
      var o = el("option", null, t.libelle); o.value = t.cle; if (t.cle === d.theme) o.selected = true; theme.appendChild(o);
    });
    theme.addEventListener("change", function () { d.theme = theme.value; });
    ligne.appendChild(champ("Thème", theme));
    var equip = el("input", "am-input am-ed-equip"); equip.value = d.equipement; equip.maxLength = 80; equip.placeholder = "Turret, fondoir, Errepi…";
    equip.addEventListener("input", function () { d.equipement = equip.value; });
    ligne.appendChild(champ("Équipement", equip));
    carte.appendChild(ligne);
    var mach = el("div", "am-pastilles");
    E.machines.forEach(function (m) {
      mach.appendChild(bouton("am-pastille" + (d.machines.indexOf(m) !== -1 ? " actif" : ""), null, m, function () {
        var i = d.machines.indexOf(m);
        if (i === -1) d.machines.push(m); else d.machines.splice(i, 1);
        rendre();
      }));
    });
    var mc = el("div", "am-champ");
    mc.appendChild(el("span", "am-lib", "Machines (aucune = toutes)"));
    mc.appendChild(mach);
    carte.appendChild(mc);
    var contenu = el("textarea", "am-input am-editeur"); contenu.value = d.contenu; contenu.rows = 18;
    contenu.addEventListener("input", function () { d.contenu = contenu.value; });
    carte.appendChild(champ("Contenu", contenu));
    carte.appendChild(el("div", "am-note",
      "## titre · ### étape · 1. liste numérotée · - liste · **gras** · `Menu → écran` · > encadré · [!] en début de ligne = point impératif · | tableau | ligne par ligne."));
    var pied = el("div", "am-form-ligne");
    if (d.id) pied.appendChild(bouton("am-btn-danger", null, "Retirer la fiche", async function () {
      var ok = global.MySifaConfirm && global.MySifaConfirm.demander
        ? await global.MySifaConfirm.demander({ titre: "Retirer la fiche", message: "La fiche ne sera plus proposée ni lue par l'assistant.", ok: "Retirer", danger: true })
        : global.confirm("Retirer la fiche ? Elle ne sera plus proposée ni lue par l'assistant.");
      if (!ok) return;
      try {
        await appel("/api/aide-machine/fiches/" + d.id, { method: "DELETE" });
        toast("Fiche retirée."); E.edition = null; E.ficheId = null; E.fiche = null; chargerFiches(); signaler();
      } catch (e) { toast(e.message, "danger"); }
    }));
    pied.appendChild(el("span", "am-espace"));
    pied.appendChild(bouton("am-btn-sec", null, "Annuler", function () { E.edition = null; rendre(); }));
    pied.appendChild(bouton("am-btn", null, "Enregistrer", async function () {
      try {
        var corps = { titre: d.titre, theme: d.theme, machines: d.machines, equipement: d.equipement, contenu: d.contenu };
        var f = d.id
          ? await appel("/api/aide-machine/fiches/" + d.id, { method: "PUT", body: corps })
          : await appel("/api/aide-machine/fiches", { method: "POST", body: corps });
        toast("Fiche enregistrée."); E.edition = null; E.fiches = null; E.ficheId = f.id; E.fiche = f; rendre(); signaler();
      } catch (e) { toast(e.message, "danger"); }
    }));
    carte.appendChild(pied);
    return carte;
  }

  // ─── Documents ──────────────────────────────────────────────────
  function taille(o) {
    if (!o) return "";
    if (o < 1024 * 1024) return Math.max(1, Math.round(o / 1024)) + " Ko";
    return (o / 1048576).toFixed(1).replace(".", ",") + " Mo";
  }
  function vueDocuments() {
    var z = el("div", "am-col");
    var tete = el("div", "am-carte am-form");
    var l1 = el("div", "am-form-ligne");
    l1.appendChild(el("div", "am-note", "Notices constructeur, schémas, photos : rangés dans l'explorateur de documents, dossier « Documentation machines ». L'assistant lit le texte des PDF, Word, Excel et PowerPoint ; un PDF scanné reste consultable mais n'est pas lu."));
    l1.appendChild(el("span", "am-espace"));
    if (E.ref && E.ref.ged_racine_id) {
      var dossier = (E.ref.ged_dossiers || {})[E.machine] || E.ref.ged_racine_id;
      var a = el("a", "am-btn-sec");
      a.href = "/qualite?vue=certifications&section=explorateur&dossier=" + encodeURIComponent(dossier);
      a.target = "_blank"; a.rel = "noopener";
      a.appendChild(icone("dossier", 16)); a.appendChild(el("span", null, "Ouvrir dans l'explorateur"));
      l1.appendChild(a);
    }
    tete.appendChild(l1);
    if (peutEditer()) {
      var l2 = el("div", "am-form-ligne");
      var cible = el("select", "am-input am-cible");
      [["", "Toutes machines"]].concat(E.machines.map(function (m) { return [m, m]; })).forEach(function (o) {
        var opt = el("option", null, o[1]); opt.value = o[0]; if (o[0] === E.machine) opt.selected = true; cible.appendChild(opt);
      });
      var fichiers = el("input"); fichiers.type = "file"; fichiers.multiple = true; fichiers.hidden = true;
      fichiers.addEventListener("change", async function () {
        if (!fichiers.files || !fichiers.files.length) return;
        var f = new FormData();
        f.append("machine", cible.value);
        Array.prototype.forEach.call(fichiers.files, function (x) { f.append("fichiers", x, x.name); });
        E.envoiDocs = true; rendre();
        try {
          var r = await appel("/api/aide-machine/documents", { method: "POST", form: f });
          (r.erreurs || []).forEach(function (x) { toast(x.nom + " : " + x.detail, "danger"); });
          if ((r.crees || []).length) toast((r.crees.length > 1 ? r.crees.length + " documents ajoutés." : "Document ajouté."));
        } catch (e) { toast(e.message, "danger"); }
        E.envoiDocs = false; chargerDocs();
      });
      l2.appendChild(el("span", "am-lib", "Ranger pour"));
      l2.appendChild(cible);
      l2.appendChild(fichiers);
      var env = bouton("am-btn", "plus", E.envoiDocs ? "Envoi et lecture du texte…" : "Ajouter des documents", function () { fichiers.click(); });
      env.disabled = E.envoiDocs;
      l2.appendChild(env);
      tete.appendChild(l2);
    }
    z.appendChild(tete);
    if (E.docs === null) { z.appendChild(el("div", "am-vide", "Chargement…")); return z; }
    if (!E.docs.length) { z.appendChild(el("div", "am-vide", "Aucun document pour " + (E.machine || "cette machine") + ". Les fiches restent lues par l'assistant.")); return z; }
    var liste = el("div", "am-carte am-docs");
    E.docs.forEach(function (d) {
      var b = el("button", "am-doc"); b.type = "button";
      b.appendChild(el("span", "am-doc-ext", (d.ext || "?").toUpperCase()));
      var t = el("span", "am-doc-txt");
      t.appendChild(el("span", "am-doc-nom", d.nom));
      t.appendChild(el("span", "am-doc-meta", [d.machine || "Toutes machines", taille(d.taille), String(d.updated_at || "").slice(0, 10)].filter(Boolean).join(" · ")));
      b.appendChild(t);
      var lu = d.lisible_ia ? ["Lu par l'assistant", "am-badge-ok"]
        : (d.index_status === "pending" ? ["Lecture en cours", "am-badge-partiel"] : ["Non lu (pas de texte)", "am-badge-non"]);
      b.appendChild(el("span", "am-badge " + lu[1], lu[0]));
      b.addEventListener("click", function () { ouvrirDocument(d.id); });
      liste.appendChild(b);
    });
    z.appendChild(liste);
    return z;
  }

  // ─── Rendu ──────────────────────────────────────────────────────
  function rendre() {
    if (!R) return;
    var haut = R.scrollTop;
    var focus = document.activeElement && R.contains(document.activeElement) ? document.activeElement.className : null;
    var curseur = focus && document.activeElement.selectionStart != null ? document.activeElement.selectionStart : null;
    R.textContent = "";

    var nav = el("div", "am-nav");
    nav.setAttribute("role", "group"); nav.setAttribute("aria-label", "Aide machine");
    [["probleme", "alerte", "Un problème", "Diagnostic à partir de la documentation"],
     ["fiches", "livre", "Fiches et routines", "Matin, calage, réglages, fin de journée"],
     ["documents", "dossier", "Documents", "Notices constructeur et schémas"]].forEach(function (c) {
      var b = el("button", "am-nav-carte"); b.type = "button";
      b.setAttribute("aria-pressed", E.vue === c[0] ? "true" : "false");
      var ic = el("span", "am-nav-ico"); ic.appendChild(icone(c[1], 22)); b.appendChild(ic);
      var tx = el("span", "am-nav-txt");
      tx.appendChild(el("span", "am-nav-titre", c[2]));
      tx.appendChild(el("span", "am-nav-sous", c[3]));
      b.appendChild(tx);
      b.addEventListener("click", function () { changerVue(c[0]); });
      nav.appendChild(b);
    });
    R.appendChild(nav);

    if (E.machines.length > 1) {
      var mach = el("div", "am-pastilles am-machines");
      mach.appendChild(el("span", "am-lib", "Machine"));
      E.machines.forEach(function (m) {
        mach.appendChild(bouton("am-pastille am-pastille-machine" + (m === E.machine ? " actif" : ""), null, m, function () { changerMachine(m); }));
      });
      R.appendChild(mach);
    }
    if (E.erreur && !E.ref) { R.appendChild(el("div", "am-erreur", E.erreur)); return; }

    if (E.vue === "fiches") R.appendChild(vueFiches());
    else if (E.vue === "documents") R.appendChild(vueDocuments());
    else R.appendChild(vueProbleme());

    R.scrollTop = haut;
    if (focus) {
      var cible = R.getElementsByClassName(focus.split(" ").pop())[0];
      if (cible && cible.focus) { cible.focus(); if (curseur != null && cible.setSelectionRange) try { cible.setSelectionRange(curseur, curseur); } catch (e) {} }
    }
  }

  function vue(opts) {
    opts = opts || {};
    E.machines = (opts.machines || []).filter(Boolean);
    E.noDossier = opts.noDossier || "";
    if (!E.machineChoisie && opts.machine) E.machine = opts.machine;
    if (!E.machine) E.machine = E.machines[0] || "";
    if (!R) {
      R = el("div", "fab-main am-racine");
      chargerRef().then(function () {
        if (E.vue === "probleme") chargerRecentes();
        else if (E.vue === "fiches" && E.ficheId) ouvrirFiche(E.ficheId);
        else if (E.vue === "fiches") chargerFiches();
        else if (E.vue === "documents") chargerDocs();
        rendre();
      });
    }
    rendre();
    return R;
  }

  // ─── Adresse ────────────────────────────────────────────────────
  function etat() {
    return { vue: E.vue, fiche: E.vue === "fiches" ? E.ficheId : null, theme: E.vue === "fiches" ? E.ficheTheme : "" };
  }
  function adresse() {
    var p = {};
    if (E.vue !== "probleme") p.sous = E.vue;
    if (E.vue === "fiches" && E.ficheId) p.aide_fiche = String(E.ficheId);
    if (E.vue === "fiches" && E.ficheTheme) p.aide_theme = E.ficheTheme;
    return p;
  }
  function aller(e) {
    e = e || {};
    var v = ["probleme", "fiches", "documents"].indexOf(e.vue) !== -1 ? e.vue : "probleme";
    var themeChange = (e.theme || "") !== E.ficheTheme;
    E.ficheTheme = e.theme || "";
    if (v === "fiches" && e.fiche) {
      if (String(e.fiche) !== String(E.ficheId)) { if (R) ouvrirFiche(e.fiche); else { E.vue = "fiches"; E.ficheId = e.fiche; } }
      return;
    }
    if (v !== E.vue || E.ficheId || themeChange) {
      if (R) changerVue(v); else E.vue = v;
    }
  }

  global.MySifaAideMachine = {
    vue: vue, etat: etat, adresse: adresse, aller: aller,
    surAdresse: function (cb) { ecouteurs.push(cb); },
    _rendreFiche: rendreFiche,
  };
})(window);
