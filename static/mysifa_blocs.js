/*
 * MySifa — Blocs capturables en widget d'accueil.
 *
 * Injecté dans TOUTES les pages HTML par main.py (même mécanisme que le
 * raccourci de création de tâche). Trois rôles, selon le contexte :
 *
 *   1. Page ouverte DANS un widget (iframe de l'accueil) : « mode embarqué ».
 *      La page ne montre plus que le bloc demandé et envoie ses valeurs clés
 *      à l'accueil par postMessage. Le bloc est celui de la vraie page : droits,
 *      filtres et calculs sont ceux de l'appli, rien n'est recalculé ici.
 *   2. Page normale qui contient des blocs capturables : bouton « Capturer »
 *      et raccourci Alt+C. Les blocs s'entourent d'un cadre ; un clic ouvre le
 *      questionnaire et crée le widget.
 *   3. Accueil (/) : charge mysifa_accueil.js, la colonne « Mes widgets ».
 *
 * Contrat côté page (voir .claude/rules/widgets-blocs.md) :
 *   data-bloc="appli.onglet.bloc"     nom stable, déclaré dans blocs_registre.py
 *   data-bloc-objet="12"              objet suivi (machine, dossier…)
 *   data-bloc-objet-libelle="Cohésio 2"  nom lisible de l'objet (facultatif)
 *   data-bloc-valeur-<cle>="…"        une valeur clé par attribut
 *
 * Toute donnée affichée passe par textContent ou esc() : jamais de HTML brut
 * venu de la page ou du serveur.
 */
(function () {
  "use strict";
  if (window.MySifaBlocs) return;

  var ORIGINE = location.origin;
  // Même version que ce script : main.py l'injecte avec ?v=APP_VERSION.
  var VERSION = (function () {
    var src = (document.currentScript && document.currentScript.src) || "";
    var m = src.match(/[?&]v=([^&]+)/);
    return m ? m[1] : "";
  })();
  var PREFIXE_VALEUR = "data-bloc-valeur-";

  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function api(chemin, opts) {
    opts = opts || {};
    var init = { method: opts.method || "GET", credentials: "include", headers: {} };
    if (opts.body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(opts.body);
    }
    return fetch(chemin, init).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) {
          var msg = (d && (d.detail || d.message)) || ("Erreur " + r.status);
          if (typeof msg !== "string") msg = "Requête refusée.";
          throw new Error(msg);
        }
        return d;
      });
    });
  }

  function selecteurBloc(nom, objet) {
    var css = window.CSS && CSS.escape ? CSS.escape : function (s) { return String(s).replace(/"/g, '\\"'); };
    var sel = '[data-bloc="' + css(nom) + '"]';
    if (objet) sel += '[data-bloc-objet="' + css(objet) + '"]';
    return sel;
  }

  /* Valeurs clés lues sur l'élément du bloc. « lignes » se déduit d'un tableau
     quand la page ne l'a pas déclarée. */
  function lireValeurs(el) {
    var out = {};
    for (var i = 0; i < el.attributes.length; i++) {
      var a = el.attributes[i];
      if (a.name.indexOf(PREFIXE_VALEUR) === 0) out[a.name.slice(PREFIXE_VALEUR.length)] = a.value;
    }
    if (!("lignes" in out)) {
      var lignes = el.querySelectorAll("[data-bloc-ligne]");
      if (!lignes.length) lignes = el.querySelectorAll("tbody tr");
      if (lignes.length) out.lignes = String(lignes.length);
    }
    return out;
  }

  /* Nombre à comparer pour une alerte, quand le texte affiché n'en est pas un
     (« 1h 57min » → data-bloc-nombre-calage="117"). */
  function lireNombres(el) {
    var out = {};
    for (var i = 0; i < el.attributes.length; i++) {
      var a = el.attributes[i];
      if (a.name.indexOf("data-bloc-nombre-") === 0) out[a.name.slice(17)] = a.value;
    }
    return out;
  }

  /* Couleur d'un état affiché en badge (data-bloc-ton-etat="ok") :
     ok, warn, danger ou neutre (TONS_ETAT de config.py). */
  function lireTons(el) {
    var out = {};
    for (var i = 0; i < el.attributes.length; i++) {
      var a = el.attributes[i];
      if (a.name.indexOf("data-bloc-ton-") === 0) out[a.name.slice(14)] = a.value;
    }
    return out;
  }

  /* Contexte embarqué : posé par l'accueil dans le nom de l'iframe (il survit
     aux rechargements et aux réécritures d'URL), ou en paramètre d'URL pour
     tester une page à la main. */
  function contexteEmbarque() {
    var n = String(window.name || "");
    if (n.indexOf("mysifa-bloc|") === 0) {
      var p = n.split("|");
      return { nom: decodeURIComponent(p[1] || ""), objet: decodeURIComponent(p[2] || "") || null };
    }
    try {
      var q = new URLSearchParams(location.search);
      if (q.get("widget")) return { nom: q.get("widget"), objet: q.get("widget_objet") || null };
    } catch (e) { /* navigateur sans URLSearchParams */ }
    return null;
  }

  var EMBARQUE = window.parent !== window ? contexteEmbarque() : null;
  var crochetRafraichir = null;

  window.MySifaBlocs = {
    embarque: !!EMBARQUE,
    /* Une page peut fournir un rafraîchissement léger (recharger ses données
       sans recharger le document). Sans crochet, le widget recharge la page.
       Équivalent posable avant le chargement : window.mysifaBlocsRafraichir. */
    surRafraichir: function (fn) { crochetRafraichir = typeof fn === "function" ? fn : null; },
    lireValeurs: lireValeurs,
    lireNombres: lireNombres,
    retirerFiltres: retirerFiltres
  };

  /* Filtres capturés (bloc_periode, bloc_machine…) : un clic sur un indicateur
     rouvre sa page avec eux. La page les relit à son démarrage, pose
     window.__mysifaFiltresLus, puis ils sont retirés de l'adresse : changer
     ensuite de filtre et recharger ne doit pas ramener celui de l'indicateur.
     Une page qui démarre avant ce script est rattrapée ici. */
  function retirerFiltres() {
    try {
      var u = new URL(location.href), retire = false;
      Array.from(u.searchParams.keys()).forEach(function (k) {
        if (k.indexOf("bloc_") === 0) { u.searchParams.delete(k); retire = true; }
      });
      if (retire) history.replaceState(history.state, "", u.pathname + u.search + u.hash);
    } catch (e) { /* adresse inchangée : sans conséquence */ }
  }
  if (window.__mysifaFiltresLus && !EMBARQUE) retirerFiltres();

  if (EMBARQUE && EMBARQUE.nom) { modeEmbarque(EMBARQUE); return; }
  if (window.top !== window) return;

  if (location.pathname === "/") {
    var s = document.createElement("script");
    s.src = "/static/mysifa_accueil.js" + (VERSION ? "?v=" + VERSION : "");
    s.defer = true;
    document.head.appendChild(s);
  }
  modeCapture();

  /* ════════════════════════════════════════════════════════════════════
     1. Mode embarqué
     ════════════════════════════════════════════════════════════════════ */
  function modeEmbarque(ctx) {
    var html = document.documentElement;
    html.classList.add("mysifa-bloc-embed");
    var style = document.createElement("style");
    style.textContent = [
      "html.mysifa-bloc-embed,html.mysifa-bloc-embed body{margin:0!important;padding:0!important;min-height:0!important;height:auto!important}",
      // Un tableau plus haut ou plus large que le cadre défile dans le widget.
      "html.mysifa-bloc-embed{overflow:auto!important;scrollbar-width:thin}",
      "html.mysifa-bloc-embed body{overflow:visible!important}",
      "html.mysifa-bloc-embed .mysifa-bloc-cible{cursor:pointer}",
      "html.mysifa-bloc-embed body *:not(.mysifa-bloc-chemin):not(.mysifa-bloc-cible):not(.mysifa-bloc-cible *){display:none!important}",
      "html.mysifa-bloc-embed .mysifa-bloc-chemin{display:block!important;margin:0!important;padding:0!important;border:0!important;max-width:none!important;width:auto!important;min-width:0!important;min-height:0!important;height:auto!important;position:static!important;transform:none!important;overflow:visible!important;box-shadow:none!important;background:transparent!important;animation:none!important}",
      "html.mysifa-bloc-embed .mysifa-bloc-cible{display:block!important;position:static!important;margin:0!important;max-width:none!important;width:auto!important;",
      "  border:0!important;border-radius:0!important;box-shadow:none!important;background:transparent!important}",
      // Une animation d'entrée figée laisse le contenu à demi transparent.
      "html.mysifa-bloc-embed *,html.mysifa-bloc-embed *::before,html.mysifa-bloc-embed *::after{animation:none!important;transition:none!important}",
      // Le cadre se fond dans la carte du widget.
      "html.mysifa-bloc-embed{background:transparent!important}",
      "html.mysifa-bloc-embed body{background:var(--card,transparent)!important}",
      // Le widget porte déjà le nom : l'en-tête du bloc (titre, « Masquer »,
      // « + Ajouter », filtres) disparaît. Un contenu replié par l'utilisateur
      // dans la page s'affiche quand même dans le widget.
      "html.mysifa-bloc-embed .mysifa-bloc-cible [data-bloc-entete]{display:none!important}",
      "html.mysifa-bloc-embed .mysifa-bloc-cible [data-bloc-contenu]{display:block!important}"
    ].join("\n");
    (document.head || html).appendChild(style);

    var dernierEnvoi = "";
    var minuteurAbsence = null;
    var minuteurMaj = null;
    var observateurTaille = null;

    function envoyer(type, extra) {
      var msg = { source: "mysifa-blocs", type: type, nom: ctx.nom, objet: ctx.objet };
      for (var k in extra || {}) msg[k] = extra[k];
      try { window.parent.postMessage(msg, ORIGINE); } catch (e) { /* accueil fermé */ }
    }

    function isoler(cible) {
      var anciens = document.querySelectorAll(".mysifa-bloc-chemin,.mysifa-bloc-cible");
      for (var i = 0; i < anciens.length; i++) anciens[i].classList.remove("mysifa-bloc-chemin", "mysifa-bloc-cible");
      cible.classList.add("mysifa-bloc-cible");
      for (var p = cible.parentElement; p && p !== html; p = p.parentElement) p.classList.add("mysifa-bloc-chemin");
    }

    /* Le CSS ne suffit pas : un widget flottant qui pose son propre
       « display:… !important » sur un id (bulle de messagerie) l'emporte. Un
       style inline !important, lui, prime toujours. */
    function masquerHorsChemin(cible) {
      for (var n = cible; n && n.parentElement && n !== document.body; n = n.parentElement) {
        for (var c = n.parentElement.firstElementChild; c; c = c.nextElementSibling) {
          if (c === n || /^(SCRIPT|STYLE|LINK|META)$/.test(c.tagName)) continue;
          if (c.style.getPropertyValue("display") !== "none" || c.style.getPropertyPriority("display") !== "important") {
            c.style.setProperty("display", "none", "important");
          }
        }
      }
    }

    function surveillerAbsence() {
      clearTimeout(minuteurAbsence);
      minuteurAbsence = setTimeout(function () {
        if (document.querySelector(selecteurBloc(ctx.nom, ctx.objet))) return;
        // Les autres objets du même bloc sont là, pas celui-ci : il a disparu
        // (dossier clôturé…). Sinon c'est le bloc entier qui manque — page qui
        // change de mise en page selon la taille, onglet replié : on ne
        // supprime rien.
        var famille = ctx.objet && document.querySelector(selecteurBloc(ctx.nom, null));
        envoyer(famille ? "introuvable" : "absent", {});
      }, 20000);
    }

    function maj() {
      var cible = document.querySelector(selecteurBloc(ctx.nom, ctx.objet));
      if (!cible) return;
      if (!cible.classList.contains("mysifa-bloc-cible")) {
        isoler(cible);
        // La hauteur change une fois le reste de la page masqué : on la suit.
        if (window.ResizeObserver) {
          if (observateurTaille) observateurTaille.disconnect();
          observateurTaille = new ResizeObserver(function () { planifier(); });
          observateurTaille.observe(cible);
        }
      }
      masquerHorsChemin(cible);
      var etat = {
        valeurs: lireValeurs(cible),
        nombres: lireNombres(cible),
        tons: lireTons(cible),
        objetLibelle: cible.getAttribute("data-bloc-objet-libelle") || null,
        hauteur: Math.ceil(cible.getBoundingClientRect().height)
      };
      var cle = JSON.stringify(etat);
      if (cle === dernierEnvoi) return;
      dernierEnvoi = cle;
      envoyer("etat", etat);
    }

    function planifier(mutations) {
      // Nos propres changements de classe ne doivent pas relancer la boucle.
      if (mutations && mutations.every(function (m) {
        return m.type === "attributes" && (m.attributeName === "class" || m.attributeName === "style");
      })) return;
      clearTimeout(minuteurMaj);
      minuteurMaj = setTimeout(maj, 150);
    }

    /* Le widget défile mais ne s'utilise pas : un clic n'agit jamais dans la
       page embarquée (bouton « Masquer », lien de fiche…). Il demande à
       l'accueil d'ouvrir la page d'origine, où l'on peut agir. */
    function verrouiller(e) {
      e.preventDefault();
      e.stopPropagation();
      if (e.stopImmediatePropagation) e.stopImmediatePropagation();
      if (e.type === "click") envoyer("ouvrir", { nouvelOnglet: !!(e.metaKey || e.ctrlKey) });
    }
    ["click", "dblclick", "auxclick", "submit"].forEach(function (t) {
      document.addEventListener(t, verrouiller, true);
    });

    new MutationObserver(planifier).observe(html, {
      childList: true, subtree: true, characterData: true, attributes: true
    });
    planifier();
    surveillerAbsence();

    window.addEventListener("message", function (e) {
      if (e.origin !== ORIGINE || e.source !== window.parent) return;
      var d = e.data || {};
      if (d.source !== "mysifa-blocs" || d.type !== "rafraichir") return;
      dernierEnvoi = "";
      // Le crochet peut aussi être posé par la page avant que ce script ne
      // charge : window.mysifaBlocsRafraichir = function () { … }.
      var crochet = crochetRafraichir || (typeof window.mysifaBlocsRafraichir === "function" ? window.mysifaBlocsRafraichir : null);
      if (crochet) {
        try { crochet(); surveillerAbsence(); return; } catch (err) { /* repli : rechargement */ }
      }
      // Prévenir l'accueil : il masque le cadre le temps que la page se recharge.
      envoyer("rechargement", {});
      location.reload();
    });
  }

  /* ════════════════════════════════════════════════════════════════════
     2. Mode capture
     ════════════════════════════════════════════════════════════════════ */
  function modeCapture() {
    var registre = null;          // { nom: bloc } capturables pour cet utilisateur
    var registreOk = false;       // faux hors connexion (écran de login, site public)
    var valeursMax = 4;
    var survole = null;
    var chargement = null;
    var actif = false;
    var bouton = null, bandeau = null, bulle = null, panneau = null, styleOk = false;
    var minuteurScan = null;

    function chargerRegistre() {
      if (chargement) return chargement;
      chargement = api("/api/accueil/blocs").then(function (d) {
        registreOk = true;
        registre = {};
        (d.blocs || []).forEach(function (b) { registre[b.nom] = b; });
        valeursMax = d.valeurs_max || 4;
        return registre;
      }).catch(function () { registre = {}; return registre; });
      return chargement;
    }

    function blocsDeLaPage() {
      if (!registre) return [];
      var els = document.querySelectorAll("[data-bloc]");
      var out = [];
      for (var i = 0; i < els.length; i++) {
        if (els[i].closest("#mysifa-accueil")) continue;
        // Un bloc masqué (vue mobile seulement, onglet replié) ne se capture pas.
        if (!els[i].getClientRects().length) continue;
        if (registre[els[i].getAttribute("data-bloc")]) out.push(els[i]);
      }
      return out;
    }

    function poserStyle() {
      if (styleOk) return;
      styleOk = true;
      var st = document.createElement("style");
      st.textContent = [
        ".mysifa-cap-btn{position:fixed;right:24px;bottom:24px;z-index:8003;width:48px;height:48px;border-radius:50%;border:none;cursor:pointer;",
        "  display:flex;align-items:center;justify-content:center;background:var(--accent,#22d3ee);color:var(--bg,#0a0e17);",
        "  box-shadow:0 4px 16px color-mix(in srgb,var(--accent,#22d3ee) 35%,transparent);transition:transform .18s,box-shadow .18s}",
        ".mysifa-cap-btn:hover{transform:scale(1.08)}",
        ".mysifa-cap-btn svg{display:block;color:var(--bg,#0a0e17)}",
        ".mysifa-cap-btn.on{box-shadow:0 0 0 3px var(--accent-bg,color-mix(in srgb,var(--accent,#22d3ee) 35%,transparent)),0 6px 24px color-mix(in srgb,var(--accent,#22d3ee) 50%,transparent)}",
        // Tout ce qui n'est pas capturable s'efface : seuls les blocs restent lisibles.
        "html.mysifa-capture .mysifa-cap-attenue{opacity:.15!important;filter:grayscale(1) blur(1px)!important;transition:opacity .2s,filter .2s}",
        "html.perf-eco.mysifa-capture .mysifa-cap-attenue{filter:none!important;transition:none!important}",
        "html.mysifa-capture .mysifa-capturable{outline:2px solid var(--accent,#22d3ee)!important;outline-offset:4px;cursor:copy!important;",
        "  box-shadow:0 0 0 8px var(--accent-bg,color-mix(in srgb,var(--accent,#22d3ee) 10%,transparent)),0 0 28px color-mix(in srgb,var(--accent,#22d3ee) 30%,transparent)!important;border-radius:8px}",
        "html.mysifa-capture .mysifa-capturable.survol{outline-width:3px!important;background-color:var(--accent-bg,color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent))!important;",
        "  box-shadow:0 0 0 8px var(--accent-bg,color-mix(in srgb,var(--accent,#22d3ee) 18%,transparent)),0 0 36px color-mix(in srgb,var(--accent,#22d3ee) 55%,transparent)!important}",
        ".mysifa-cap-bandeau{position:fixed;left:50%;top:12px;transform:translateX(-50%);z-index:2147482001;display:flex;gap:12px;align-items:center;",
        "  background:var(--card,#111827);color:var(--text,#f1f5f9);border:1px solid var(--accent,#22d3ee);border-radius:12px;padding:8px 10px 8px 14px;",
        "  font:13px 'Segoe UI',system-ui,sans-serif;box-shadow:0 6px 20px rgba(0,0,0,.2);max-width:calc(100vw - 32px)}",
        ".mysifa-cap-bandeau button,.mysifa-cap-pan button{font:600 12px 'Segoe UI',system-ui,sans-serif;border-radius:10px;padding:7px 12px;cursor:pointer;",
        "  background:var(--bg,#0a0e17);color:var(--text,#f1f5f9);border:1px solid var(--border,#1e293b)}",
        ".mysifa-cap-bandeau button{white-space:nowrap;flex-shrink:0}",
        "@media (max-width:600px){.mysifa-cap-bandeau{left:12px;right:12px;transform:none;max-width:none}}",
        // Bulle de survol = aperçu de l'indicateur : nom et valeurs qu'il pourrait afficher.
        ".mysifa-cap-bulle{position:fixed;z-index:2147482002;pointer-events:none;background:var(--card,#111827);color:var(--text,#f1f5f9);",
        "  border:1px solid var(--accent,#22d3ee);box-shadow:0 8px 24px rgba(0,0,0,.35);font:12px 'Segoe UI',system-ui,sans-serif;",
        "  padding:8px 10px;border-radius:10px;display:none;width:260px;box-sizing:border-box}",
        ".mysifa-cap-bulle .cb-t{font-weight:700;margin-bottom:6px;color:var(--accent,#22d3ee)}",
        ".mysifa-cap-bulle .cb-v{display:flex;justify-content:space-between;gap:10px;padding:2px 0;border-top:1px solid var(--border,#1e293b)}",
        ".mysifa-cap-bulle .cb-v span:first-child{color:var(--muted,#94a3b8);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
        ".mysifa-cap-bulle .cb-v b{font-variant-numeric:tabular-nums;white-space:nowrap}",
        ".mysifa-cap-bulle .cb-a{margin-top:6px;color:var(--muted,#94a3b8);font-size:11px}",
        ".mysifa-cap-pan{position:fixed;top:0;right:0;bottom:0;width:380px;max-width:100vw;z-index:2147482003;overflow:auto;",
        "  background:var(--card,#111827);color:var(--text,#f1f5f9);border-left:1px solid var(--border,#1e293b);",
        "  box-shadow:-10px 0 30px rgba(0,0,0,.25);padding:20px;font:13px 'Segoe UI',system-ui,sans-serif;box-sizing:border-box}",
        ".mysifa-cap-pan h2{font-size:15px;margin:0 0 4px}",
        ".mysifa-cap-pan .cap-sous{color:var(--muted,#94a3b8);margin:0 0 18px}",
        ".mysifa-cap-pan .cap-lbl{font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted,#94a3b8);margin:16px 0 8px}",
        ".mysifa-cap-pan .cap-val{border:1px solid var(--border,#1e293b);border-radius:10px;padding:8px 10px;margin-bottom:6px;background:var(--bg,#0a0e17)}",
        ".mysifa-cap-pan .cap-val label{display:flex;gap:8px;align-items:center;cursor:pointer}",
        ".mysifa-cap-pan .cap-val .cap-cur{margin-left:auto;color:var(--muted,#94a3b8);font-variant-numeric:tabular-nums}",
        ".mysifa-cap-pan .cap-num{display:inline-flex;width:18px;height:18px;border-radius:50%;align-items:center;justify-content:center;",
        "  font-size:11px;font-weight:700;background:var(--accent,#22d3ee);color:#fff}",
        ".mysifa-cap-pan .cap-alerte{display:flex;gap:6px;margin-top:8px}",
        ".mysifa-cap-pan .cap-filtres{display:flex;flex-direction:column;gap:8px;border:1px solid var(--border,#1e293b);border-radius:10px;padding:10px;background:var(--bg,#0a0e17)}",
        ".mysifa-cap-pan .cap-filtre{display:flex;flex-direction:column;gap:4px}",
        ".mysifa-cap-pan .cap-filtre-l{font-size:12px;font-weight:600;color:var(--text2,#cbd5e1)}",
        ".mysifa-cap-pan .cap-filtre select,.mysifa-cap-pan .cap-dates input{font:13px 'Segoe UI',system-ui,sans-serif;background:var(--card,#111827);color:var(--text,#f1f5f9);border:1px solid var(--border,#1e293b);border-radius:8px;padding:5px 6px}",
        ".mysifa-cap-pan .cap-dates{display:flex;align-items:center;gap:6px}",
        ".mysifa-cap-pan .cap-dates input{flex:1;min-width:0}",
        ".mysifa-cap-pan .cap-multi{display:flex;flex-wrap:wrap;gap:4px 12px}",
        ".mysifa-cap-pan .cap-multi label{display:inline-flex;align-items:center;gap:5px;font-size:12px;cursor:pointer}",
        ".mysifa-cap-pan .cap-filtre-n{font-size:11px;color:var(--muted,#94a3b8)}",
        ".mysifa-cap-pan .cap-sans-alerte{margin-top:6px;font-size:12px;color:var(--muted,#94a3b8)}",
        ".mysifa-cap-pan .cap-alerte select{flex:1}",
        ".mysifa-cap-pan .cap-alerte input{width:96px;flex:none}",
        ".mysifa-cap-pan select,.mysifa-cap-pan input[type=text]{font:13px 'Segoe UI',system-ui,sans-serif;background:var(--card,#111827);",
        "  color:var(--text,#f1f5f9);border:1px solid var(--border,#1e293b);border-radius:8px;padding:6px 8px;min-width:0}",
        ".mysifa-cap-pan input.cap-nom{width:100%;box-sizing:border-box}",
        ".mysifa-cap-pan input.cap-ecran{width:100%;box-sizing:border-box;font:13px 'Segoe UI',system-ui,sans-serif;background:var(--card,#111827);color:var(--text,#f1f5f9);border:1px solid var(--border,#1e293b);border-radius:8px;padding:7px 8px}",
        ".mysifa-cap-pan .cap-facult{text-transform:none;letter-spacing:0;font-weight:400}",
        ".mysifa-cap-pan select.cap-appli{width:100%;box-sizing:border-box;font:13px 'Segoe UI',system-ui,sans-serif;background:var(--card,#111827);color:var(--text,#f1f5f9);border:1px solid var(--border,#1e293b);border-radius:8px;padding:7px 8px}",
        ".mysifa-cap-pan textarea.cap-texte{width:100%;box-sizing:border-box;resize:vertical;font:13px 'Segoe UI',system-ui,sans-serif;background:var(--card,#111827);color:var(--text,#f1f5f9);border:1px solid var(--border,#1e293b);border-radius:8px;padding:8px}",
        ".mysifa-cap-pan .cap-choix{display:flex;gap:6px;flex-wrap:wrap}",
        ".mysifa-cap-pan .cap-choix button.on{background:var(--accent-bg,color-mix(in srgb,var(--accent,#22d3ee) 12%,transparent));border-color:var(--accent,#22d3ee);color:var(--accent,#22d3ee)}",
        ".mysifa-cap-pan .cap-err{color:var(--danger,#f87171);min-height:18px;margin-top:12px}",
        ".mysifa-cap-pan .cap-taille-aide{margin-top:6px;font-size:12px;color:var(--muted,#94a3b8);line-height:1.4}",
        // Aperçu de l'indicateur, en tête du questionnaire, accroché pendant le
        // défilement : on voit l'effet de chaque réglage sans quitter le panneau.
        ".mysifa-cap-pan .mysifa-cap-apercu{position:sticky;top:-20px;z-index:1;margin:0 -20px 4px;padding:12px 20px 12px;",
        "  background:var(--bg,#0a0e17);border-top:1px solid var(--border,#1e293b);border-bottom:1px solid var(--border,#1e293b);pointer-events:none}",
        ".mysifa-cap-apercu .cap-plateau{margin:0 auto}",
        ".mysifa-cap-apercu .cap-plateau-t{font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted,#94a3b8);margin:0 0 8px}",
        ".mysifa-cap-apercu .cap-plateau-n{font-size:11px;color:var(--muted,#94a3b8);margin:8px 0 0;line-height:1.4}",
        // Écran bas : l'aperçu défile avec le reste plutôt que de masquer les réglages.
        "@media (max-height:700px){.mysifa-cap-pan .mysifa-cap-apercu{position:static}}",
        ".mysifa-cap-pan .cap-pied{display:flex;gap:8px;justify-content:flex-end;margin-top:8px}",
        ".mysifa-cap-pan button.cap-ok{background:var(--accent,#22d3ee);border-color:var(--accent,#22d3ee);color:#fff}",
        ".mysifa-cap-toast{position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:2147482004;background:var(--card,#111827);",
        "  color:var(--text,#f1f5f9);border:1px solid var(--border,#1e293b);border-radius:10px;padding:10px 16px;",
        "  font:13px 'Segoe UI',system-ui,sans-serif;box-shadow:0 6px 20px rgba(0,0,0,.2);display:flex;align-items:center;gap:12px}",
        ".mysifa-cap-toast button{font:600 12px 'Segoe UI',system-ui,sans-serif;border-radius:8px;padding:5px 10px;cursor:pointer;background:var(--accent,#22d3ee);color:#fff;border:none}"
      ].join("\n");
      document.head.appendChild(st);
    }

    function toast(texte, action, faire) {
      var t = document.createElement("div");
      t.className = "mysifa-cap-toast";
      t.textContent = texte;
      if (action) {
        var b = document.createElement("button");
        b.type = "button";
        b.textContent = action;
        b.addEventListener("click", function () { t.remove(); faire(); });
        t.appendChild(b);
      }
      document.body.appendChild(t);
      setTimeout(function () { t.remove(); }, action ? 6000 : 2600);
    }

    /* Le bouton vit dans le dock commun des boutons flottants (mysifa_dock.js :
       messagerie, assistant, post-it…) comme bouton « extra » : le dock le
       range avec les autres et le masque avec eux. Les pages sans dock
       (MyQualité, Tâches, Coffre…) reçoivent le même aspect, et le bouton se
       pose seul au-dessus de ce qui flotte déjà en bas à droite. */
    function avecDock() {
      return !!(window.MySifaDock && typeof window.MySifaDock.layout === "function");
    }

    function placerSeul() {
      if (!bouton || avecDock()) return;
      var bas = 24, l = window.innerWidth, h = window.innerHeight;
      var els = document.body.querySelectorAll("body > *, body > * > *");
      for (var i = 0; i < els.length; i++) {
        var el = els[i];
        if (el === bouton || el.contains(bouton)) continue;
        var cs = getComputedStyle(el);
        if (cs.position !== "fixed" || cs.display === "none" || cs.visibility === "hidden") continue;
        var r = el.getBoundingClientRect();
        if (!r.width || !r.height || r.height > h / 2) continue;
        if (r.right < l - 90 || r.bottom < h - 260) continue;
        bas = Math.max(bas, Math.round(h - r.top + 12));
      }
      bouton.style.right = "24px";
      bouton.style.bottom = Math.min(bas, h - 60) + "px";
    }

    function ranger() {
      if (!bouton) return;
      if (avecDock()) {
        try { window.MySifaDock.layout(); } catch (e) { /* dock indisponible */ }
      } else {
        placerSeul();
      }
    }

    function creerBouton() {
      if (bouton) return;
      poserStyle();
      bouton = document.createElement("button");
      bouton.type = "button";
      bouton.id = "mysifa-cap-fab";
      bouton.className = "mysifa-dock-fab mysifa-dock-extra mysifa-cap-btn";
      bouton.title = "Ajouter un bloc à mes tableaux de bord (Alt+C)";
      bouton.setAttribute("aria-label", "Ajouter un bloc à mes tableaux de bord");
      bouton.innerHTML = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/><path d="M12 8v8"/><path d="M8 12h8"/></svg>';
      bouton.addEventListener("click", function () { actif ? quitter() : entrer(); });
      document.body.appendChild(bouton);
      ranger();
      window.addEventListener("resize", ranger);
      // Les autres boutons du dock arrivent souvent après nous.
      setTimeout(ranger, 800);
      setTimeout(ranger, 2500);
    }

    function scanner(muts) {
      // La bulle, le bandeau et le panneau changent sans cesse : ne pas
      // recalculer la page (et perdre le survol) pour eux.
      if (muts && muts.every(function (m) {
        return m.target.closest && m.target.closest(NOTRE_UI);
      })) return;
      clearTimeout(minuteurScan);
      minuteurScan = setTimeout(function () {
        if (actif) marquer();
      }, 400);
    }

    function marquer() {
      var anciens = document.querySelectorAll(".mysifa-capturable");
      for (var i = 0; i < anciens.length; i++) anciens[i].classList.remove("mysifa-capturable", "survol");
      var blocs = blocsDeLaPage();
      blocs.forEach(function (el) { el.classList.add("mysifa-capturable"); });
      attenuer(blocs);
      if (survole && survole.isConnected) survole.classList.add("survol");
    }

    /* Efface tout ce qui n'est ni un bloc capturable ni un de ses ancêtres :
       on remonte de chaque bloc jusqu'à <body>, et chaque frère hors de ce
       chemin est atténué. Les blocs gardent leur contenu intact. */
    var NOTRE_UI = ".mysifa-cap-pan,.mysifa-cap-apercu,.mysifa-cap-bandeau,.mysifa-cap-btn,.mysifa-cap-bulle,.mysifa-cap-toast";
    function desattenuer() {
      var a = document.querySelectorAll(".mysifa-cap-attenue");
      for (var i = 0; i < a.length; i++) a[i].classList.remove("mysifa-cap-attenue");
    }
    function attenuer(blocs) {
      desattenuer();
      var chemin = new Set();
      blocs.forEach(function (el) {
        for (var n = el; n && n !== document.body; n = n.parentElement) chemin.add(n);
      });
      var parents = [document.body];
      // Un bloc capturable reste lisible en entier, même s'il en contient un autre.
      chemin.forEach(function (n) { if (!n.closest(".mysifa-capturable")) parents.push(n); });
      parents.forEach(function (p) {
        for (var i = 0; i < p.children.length; i++) {
          var c = p.children[i];
          if (chemin.has(c) || /^(SCRIPT|STYLE|LINK|META|TEMPLATE)$/.test(c.tagName)) continue;
          if (c.matches(NOTRE_UI)) continue;
          c.classList.add("mysifa-cap-attenue");
        }
      });
    }

    // « Bloc · objet » ; un objet qui cite déjà le nom du bloc se suffit.
    function titreBloc(libelle, objetLib) {
      if (!objetLib) return libelle;
      return objetLib.toLowerCase().indexOf(libelle.toLowerCase()) >= 0 ? objetLib : libelle + " · " + objetLib;
    }

    function dessinerBulle(bloc) {
      var b = registre[bloc.getAttribute("data-bloc")] || {};
      var lib = bloc.getAttribute("data-bloc-objet-libelle");
      var vals = lireValeurs(bloc);
      bulle.innerHTML = "";
      var t = document.createElement("div");
      t.className = "cb-t";
      t.textContent = titreBloc(b.libelle || "Bloc", lib);
      bulle.appendChild(t);
      (b.valeurs || []).slice(0, 8).forEach(function (v) {
        var l = document.createElement("div");
        l.className = "cb-v";
        var k = document.createElement("span");
        k.textContent = v.libelle;
        var x = document.createElement("b");
        x.textContent = vals[v.cle] != null && vals[v.cle] !== "" ? vals[v.cle] : "—";
        l.appendChild(k);
        l.appendChild(x);
        bulle.appendChild(l);
      });
      var a = document.createElement("div");
      a.className = "cb-a";
      a.textContent = "Cliquez pour choisir les valeurs à afficher (" + valeursMax + " au maximum).";
      bulle.appendChild(a);
    }

    function placerBulle(bloc) {
      var r = bloc.getBoundingClientRect();
      bulle.style.display = "block";
      var h = bulle.offsetHeight, w = bulle.offsetWidth;
      var haut = r.top - h - 10;
      if (haut < 8) haut = Math.min(window.innerHeight - h - 8, r.bottom + 10);
      if (haut < 8) haut = 8;
      bulle.style.top = haut + "px";
      bulle.style.left = Math.max(8, Math.min(r.left, window.innerWidth - w - 8)) + "px";
    }

    function blocSous(cible) {
      var el = cible && cible.closest ? cible.closest(".mysifa-capturable") : null;
      return el || null;
    }

    function dansNotreUi(cible) {
      return !!(cible && cible.closest && cible.closest(".mysifa-cap-pan,.mysifa-cap-bandeau,.mysifa-cap-btn"));
    }

    function entrer() {
      chargerRegistre().then(function () {
        if (!blocsDeLaPage().length) {
          toast("Aucun bloc capturable sur cette page pour l'instant.", "Faire une demande", demander);
          return;
        }
        poserStyle();
        actif = true;
        document.documentElement.classList.add("mysifa-capture");
        if (bouton) bouton.classList.add("on");
        marquer();
        bandeau = document.createElement("div");
        bandeau.className = "mysifa-cap-bandeau";
        var txt = document.createElement("span");
        txt.textContent = "Capture : cliquez sur un bloc pour l'ajouter à vos tableaux de bord. Échap pour quitter.";
        var q = document.createElement("button");
        q.type = "button";
        q.textContent = "Quitter";
        q.addEventListener("click", quitter);
        // Le chiffre voulu n'est pas entouré : c'est ici qu'on le demande,
        // l'écran courant part avec la demande.
        var dem = document.createElement("button");
        dem.type = "button";
        dem.textContent = "Faire une demande";
        dem.title = "Demander un indicateur qui n'est pas capturable sur cet écran";
        dem.addEventListener("click", function () { quitter(); demander(); });
        bandeau.appendChild(txt);
        bandeau.appendChild(dem);
        bandeau.appendChild(q);
        document.body.appendChild(bandeau);
        bulle = document.createElement("div");
        bulle.className = "mysifa-cap-bulle";
        document.body.appendChild(bulle);
      });
    }

    function quitter() {
      actif = false;
      document.documentElement.classList.remove("mysifa-capture");
      var anciens = document.querySelectorAll(".mysifa-capturable");
      for (var i = 0; i < anciens.length; i++) anciens[i].classList.remove("mysifa-capturable", "survol");
      desattenuer();
      if (bouton) bouton.classList.remove("on");
      if (bandeau) { bandeau.remove(); bandeau = null; }
      if (bulle) { bulle.remove(); bulle = null; }
      fermerPanneau();
    }

    /* Tant que la capture est active, aucun clic ne doit atteindre la page :
       un bloc est souvent cliquable (ouvrir une fiche), et la capture ne doit
       rien déclencher d'autre que le questionnaire. */
    function intercepter(e) {
      if (!actif || panneau || dansNotreUi(e.target)) return;
      e.preventDefault();
      e.stopPropagation();
      if (e.stopImmediatePropagation) e.stopImmediatePropagation();
      if (e.type !== "click") return;
      var bloc = blocSous(e.target);
      if (bloc) ouvrirPanneau(bloc);
    }
    ["pointerdown", "mousedown", "mouseup", "click", "dblclick"].forEach(function (t) {
      document.addEventListener(t, intercepter, true);
    });

    document.addEventListener("mouseover", function (e) {
      if (!actif || panneau || !bulle) return;
      var anciens = document.querySelectorAll(".mysifa-capturable.survol");
      for (var i = 0; i < anciens.length; i++) anciens[i].classList.remove("survol");
      var bloc = blocSous(e.target);
      if (!bloc) { survole = null; bulle.style.display = "none"; return; }
      bloc.classList.add("survol");
      survole = bloc;
      dessinerBulle(bloc);
      placerBulle(bloc);
    }, true);

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && (actif || panneau)) {
        if (panneau) fermerPanneau(); else quitter();
        return;
      }
      if (!e.altKey || e.ctrlKey || e.metaKey || e.code !== "KeyC") return;
      // Capture coupée dans cette appli (Paramètres › Widgets et tableaux de bord).
      if (!actif && window.MySifaBoutons && !window.MySifaBoutons.actif("capture")) return;
      var t = e.target;
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      e.preventDefault();
      actif ? quitter() : entrer();
    });

    var apercuZone = null;      // aperçu de l'indicateur, en tête du questionnaire (création)
    var surFermeture = null;    // annulation du questionnaire ouvert (Échap, Annuler, autre panneau)
    function fermerPanneau() {
      if (panneau) { panneau.remove(); panneau = null; }
      apercuZone = null;
      var f = surFermeture;
      surFermeture = null;
      if (f) f();
    }

    /* Le rendu des cartes vit dans mysifa_accueil.js : pour l'aperçu, on le
       charge sans sa colonne hors de l'accueil. Une seule implémentation. */
    var chargementApercu = null;
    function chargerApercu() {
      if (window.MySifaAccueil && window.MySifaAccueil.apercu) return Promise.resolve(true);
      if (!chargementApercu) {
        chargementApercu = new Promise(function (ok) {
          if (location.pathname !== "/") window.__mysifaAccueilApercuSeul = true;
          var s = document.createElement("script");
          s.src = "/static/mysifa_accueil.js" + (VERSION ? "?v=" + VERSION : "");
          s.onload = s.onerror = function () { ok(!!(window.MySifaAccueil && window.MySifaAccueil.apercu)); };
          document.head.appendChild(s);
        });
      }
      return chargementApercu;
    }

    // Largeur d'une carte dans la colonne de l'accueil, selon l'écran
    // (paliers de mysifa_accueil.js : 380, 300 ou 220 px, moins ses marges).
    function largeurCarte() {
      var w = window.innerWidth;
      if (w < 900) return 10000;   // téléphone : colonne pleine largeur, bornée par le panneau
      var col = w >= 1600 ? 380 : w >= 1200 ? 300 : 220;
      return col - 24;
    }

    // Réglage d'affichage dans l'adresse capturée (bloc_vue : liste ou courbe).
    function avecParam(url, k, v) {
      try {
        var u = new URL(url, location.origin);
        if (v == null || v === "") u.searchParams.delete(k); else u.searchParams.set(k, v);
        return u.pathname + u.search + u.hash;
      } catch (e) { return url; }
    }
    function paramUrl(url, k) {
      try { return new URL(url, location.origin).searchParams.get(k); } catch (e) { return null; }
    }

    var TAILLES = [
      { k: "s", lib: "Compact", aide: "Une ligne : le nom, la valeur et sa tendance. Pour suivre beaucoup d'indicateurs d'un coup d'œil." },
      { k: "m", lib: "Standard", aide: "La carte complète : valeurs, badge d'état, mini-courbe sur 14 jours quand le chiffre a un historique." },
      { k: "l", lib: "Grand", aide: "" }
    ];

    /* Une page dont les filtres ne vivent pas dans l'URL (période de MyProd…)
       les déclare par window.mysifaBlocsContexte() : { bloc_periode: "last7",
       bloc_machine: ["C1"] }. Ils rejoignent l'adresse capturée, où la source
       du widget les relit. */
    function urlCapture() {
      var u = new URL(location.href);
      u.searchParams.delete("widget");
      u.searchParams.delete("widget_objet");
      if (typeof window.mysifaBlocsContexte === "function") {
        try {
          var ctx = window.mysifaBlocsContexte() || {};
          Object.keys(ctx).forEach(function (k) {
            if (k.indexOf("bloc_") !== 0) return;
            u.searchParams.delete(k);
            [].concat(ctx[k]).forEach(function (v) {
              if (v !== null && v !== undefined && v !== "") u.searchParams.append(k, String(v));
            });
          });
        } catch (e) { /* contexte indisponible : l'adresse seule suffit */ }
      }
      return u.pathname + u.search + u.hash;
    }

    /* Le questionnaire : valeurs à afficher (4 au maximum, dans l'ordre),
       une alerte facultative par valeur, la taille sur l'accueil, le nom. À
       la création (o.apercu), l'indicateur est montré en tête du panneau tel
       qu'il apparaîtra, et suit chaque réglage. Il sert à la création
       (capture d'un bloc) comme à la modification d'un indicateur existant
       (bouton « Valeurs » de l'accueil, via MySifaBlocs.questionnaire). */
    function questionnaire(o) {
      var bloc = o.bloc;
      var actuelles = o.actuelles || {};
      var etat = {
        coches: (o.coches && o.coches.length) ? o.coches.slice()
          : (bloc.valeurs.length ? [bloc.valeurs[0].cle] : []),
        alertes: JSON.parse(JSON.stringify(o.alertes || {})),
        // Taille sur l'accueil ; « grand » seulement si le bloc a une série ou une liste.
        taille: o.taille === "s" || (o.taille === "l" && bloc.grand) ? o.taille : "m"
      };
      // Compact = une ligne, une seule valeur lisible : on ne garde que la
      // première (serveur : COMPACT_UNE_VALEUR). Les autres sont mises de côté
      // et reviennent si l'on change de taille dans ce même questionnaire.
      function garderPremiere() {
        if (etat.coches.length <= 1) return;
        etat.avantCompact = { coches: etat.coches.slice(), alertes: JSON.parse(JSON.stringify(etat.alertes)) };
        var garde = etat.coches[0];
        etat.coches = [garde];
        Object.keys(etat.alertes).forEach(function (k) { if (k !== garde) delete etat.alertes[k]; });
        etat.noteCompact = garde;
      }
      function rendreValeurs() {
        var a = etat.avantCompact;
        etat.avantCompact = null;
        etat.noteCompact = null;
        if (!a || etat.coches.length !== 1 || etat.coches[0] !== a.coches[0]) return;
        etat.coches = a.coches;
        Object.keys(a.alertes).forEach(function (k) { if (!(k in etat.alertes)) etat.alertes[k] = a.alertes[k]; });
      }
      if (etat.taille === "s") garderPremiere();
      // Grand format d'un bloc qui a une liste ET des relevés : liste ou courbe.
      var aSerie = bloc.valeurs.some(function (v) { return v.serie; });
      var aHisto = !!(bloc.historique && Object.keys(bloc.historique).length);
      var deuxGrands = !!(bloc.liste && aHisto && !aSerie);
      etat.vue = paramUrl(o.url, "bloc_vue") === "courbe" ? "courbe" : "liste";
      function urlAvecVue(url) {
        return deuxGrands ? avecParam(url, "bloc_vue", etat.vue === "courbe" ? "courbe" : null) : url;
      }
      // Pas d'alerte sur une valeur texte (seuil = nombre) : celles posées
      // avant le 06/10/2026 tombent au prochain enregistrement.
      bloc.valeurs.forEach(function (v) { if (v.nombre === false) delete etat.alertes[v.cle]; });
      // Filtres de la page (période, machine…) : affichés et modifiables, à la
      // capture comme dans « Modifier l'indicateur » (mysifa_blocs_filtres.js).
      var F = window.MySifaBlocsFiltres;
      var filtres = (F && o.url && o.filtres && o.filtres.length) ? o.filtres : null;
      if (filtres) etat.filtres = F.lire(filtres, o.url);
      poserStyle();
      fermerPanneau();
      // La bulle de survol du dernier bloc survolé ne doit pas rester à
      // l'écran pendant le questionnaire (elle passait pour un second aperçu).
      if (bulle) bulle.style.display = "none";
      var survoles = document.querySelectorAll(".mysifa-capturable.survol");
      for (var sv = 0; sv < survoles.length; sv++) survoles[sv].classList.remove("survol");
      panneau = document.createElement("aside");
      panneau.className = "mysifa-cap-pan";
      panneau.setAttribute("role", "dialog");
      panneau.setAttribute("aria-label", o.titre);
      document.body.appendChild(panneau);
      // Fermé sans enregistrer, de quelque façon que ce soit : o.annuler.
      var enregistre = false;
      surFermeture = function () { if (!enregistre && o.annuler) o.annuler(); };

      function dessiner() {
        var h = "<h2>" + esc(o.titre) + "</h2>" +
          '<p class="cap-sous">' + esc(o.sousTitre) + "</p>" +
          (o.apercu ? '<div class="cap-apercu-ici"></div>' : "");
        if (filtres) h += dessinerFiltres();
        if (bloc.valeurs.length) {
          h += '<div class="cap-lbl">' + (etat.taille === "s" ? "Valeur à afficher (une seule en compact)"
            : "Valeurs à afficher (" + valeursMax + " au maximum)") + "</div>";
          bloc.valeurs.forEach(function (v) {
            var rang = etat.coches.indexOf(v.cle);
            var al = etat.alertes[v.cle] || { op: "", seuil: "" };
            h += '<div class="cap-val"><label>' +
              '<input type="checkbox" data-cle="' + esc(v.cle) + '"' + (rang >= 0 ? " checked" : "") + ">" +
              (rang >= 0 ? '<span class="cap-num">' + (rang + 1) + "</span>" : "") +
              "<span>" + esc(v.libelle) + "</span>" +
              '<span class="cap-cur" data-cur="' + esc(v.cle) + '">' + esc(actuelles[v.cle] != null && actuelles[v.cle] !== "" ? actuelles[v.cle] : "—") + "</span></label>";
            if (rang >= 0 && v.nombre === false) {
              h += '<div class="cap-sans-alerte">Valeur texte : pas d\'alerte possible.</div>';
            } else if (rang >= 0) {
              h += '<div class="cap-alerte"><select data-alerte-op="' + esc(v.cle) + '">' +
                '<option value=""' + (al.op === "" ? " selected" : "") + ">Pas d'alerte</option>" +
                '<option value=">"' + (al.op === ">" ? " selected" : "") + ">Rouge au-dessus de</option>" +
                '<option value="<"' + (al.op === "<" ? " selected" : "") + ">Rouge en dessous de</option>" +
                '<option value="="' + (al.op === "=" ? " selected" : "") + ">Rouge si égal à</option></select>" +
                '<input type="text" data-alerte-seuil="' + esc(v.cle) + '" value="' + esc(al.seuil) + '"' +
                (al.op ? "" : ' style="display:none"') + ' inputmode="decimal" placeholder="Nombre"></div>';
            }
            h += "</div>";
          });
        }
        var tailles = TAILLES.filter(function (t) { return t.k !== "l" || bloc.grand; });
        var choisie = TAILLES.filter(function (t) { return t.k === etat.taille; })[0];
        var AIDES_GRAND = {
          graphique: "La carte et un graphique jour par jour sur la période choisie, avec le seuil d'alerte.",
          journee: "La carte et la journée en cours, quart d'heure par quart d'heure.",
          liste: "La carte et la liste détaillée : les 5 premières lignes, les plus urgentes d'abord.",
          courbe: "La carte et la courbe jour par jour : la valeur relevée à 18 h, et en bande le minimum et le maximum de la journée."
        };
        var modeG = aSerie ? "graphique" : bloc.journee ? "journee" : deuxGrands ? etat.vue : bloc.liste ? "liste" : "courbe";
        var aideGrand = AIDES_GRAND[modeG];
        h += '<div class="cap-lbl">Taille sur l\'accueil</div><div class="cap-choix" role="group" aria-label="Taille">' +
          tailles.map(function (t) {
            return '<button type="button" data-taille="' + t.k + '" aria-pressed="' + (t.k === etat.taille) + '"' +
              (t.k === etat.taille ? ' class="on"' : "") + ">" + esc(t.lib) + "</button>";
          }).join("") + "</div>" +
          (etat.taille === "l" && deuxGrands ? '<div class="cap-choix" role="group" aria-label="Grand format" style="margin-top:8px">' +
            [["liste", "Liste"], ["courbe", "Courbe"]].map(function (x) {
              return '<button type="button" data-vue="' + x[0] + '" aria-pressed="' + (x[0] === etat.vue) + '"' +
                (x[0] === etat.vue ? ' class="on"' : "") + ">" + x[1] + "</button>";
            }).join("") + "</div>" : "") +
          '<div class="cap-taille-aide">' + esc(etat.taille === "l" ? aideGrand : choisie.aide) +
          (bloc.grand ? "" : " Pas de grand format pour ce bloc : il n'a ni historique ni liste.") +
          (etat.taille === "s" && etat.noteCompact ? " Seule « " + esc(libelleValeur(etat.noteCompact)) +
            " » est gardée ; les autres valeurs reviennent si vous changez de taille." : "") + "</div>";
        var nomActuel = panneau.querySelector("input.cap-nom");
        var nomVal = nomActuel ? nomActuel.value : (o.nom || "");
        h += '<div class="cap-lbl">Nom</div><input type="text" class="cap-nom" maxlength="80" value="' + esc(nomVal) + '">' +
          '<div class="cap-err" role="alert"></div>' +
          '<div class="cap-pied"><button type="button" data-act="annuler">Annuler</button>' +
          '<button type="button" class="cap-ok" data-act="ok">' + esc(o.bouton) + "</button></div>";
        panneau.innerHTML = h;
        majApercu();
      }

      /* Valeurs recalculées pour les filtres choisis : la colonne « en ce
         moment » du questionnaire doit dire la même chose que la carte. */
      var monPanneau = panneau;
      function majActuelles(vals) {
        actuelles = vals || {};
        Array.prototype.forEach.call(monPanneau.querySelectorAll("[data-cur]"), function (z) {
          var x = actuelles[z.getAttribute("data-cur")];
          z.textContent = x != null && x !== "" ? x : "—";
        });
      }

      /* Aperçu : l'indicateur tel qu'il apparaîtra sur l'accueil, avec les
         choix du moment (valeurs, alertes, taille, nom, filtres). */
      var apercuVue = null;
      function wApercu() {
        var vals = etat.coches.map(function (cle) {
          var al = etat.alertes[cle];
          var seuil = al ? String(al.seuil || "").trim() : "";
          var ok = al && al.op && seuil && !isNaN(parseFloat(seuil.replace(",", ".")));
          return { cle: cle, alerte: ok ? { op: al.op, seuil: seuil } : null };
        });
        var url = o.url;
        if (filtres) { try { url = F.ecrire(filtres, o.url, etat.filtres) || o.url; } catch (e) { url = o.url; } }
        url = urlAvecVue(url);
        var champNom = panneau && panneau.querySelector("input.cap-nom");
        return { id: "apercu", bloc: bloc.nom, nom: (champNom ? champNom.value : o.nom) || bloc.libelle,
                 objet: (o.apercu && o.apercu.objet) || null, url: url, url_capture: url, hauteur: etat.taille,
                 valeurs: vals, bloc_info: bloc };
      }
      /* État du moment, pour qui suit le questionnaire en direct (o.surChange :
         la carte de l'accueil, dans « Modifier l'indicateur »). */
      function etatCourant() {
        var w = wApercu();
        return { nom: w.nom, valeurs: w.valeurs, url: w.url_capture, hauteur: w.hauteur };
      }

      function majApercu() {
        if (o.surChange && panneau) { try { o.surChange(etatCourant()); } catch (e) { /* aperçu facultatif */ } }
        if (!o.apercu || !panneau) return;
        // Le questionnaire est redessiné à chaque réglage : l'aperçu, lui, est
        // un élément durable, replacé à son emplacement après chaque dessin.
        var ici = panneau.querySelector(".cap-apercu-ici");
        if (apercuZone && ici) ici.replaceWith(apercuZone);
        if (apercuVue) { apercuVue.maj(wApercu()); return; }
        if (apercuZone) return;   // chargement en cours
        apercuZone = document.createElement("div");
        apercuZone.className = "mysifa-cap-apercu";
        apercuZone.setAttribute("aria-hidden", "true");
        var plateau = document.createElement("div");
        plateau.className = "cap-plateau";
        // Largeur réelle d'une carte dans la colonne, dans la limite du panneau.
        plateau.style.width = Math.min(largeurCarte(), panneau.clientWidth - 40) + "px";
        plateau.innerHTML = '<div class="cap-plateau-t">Aperçu sur votre accueil</div><div class="cap-plateau-c"></div>' +
          '<div class="cap-plateau-n">Chiffres de cet instant, avec les filtres choisis ; sur l\'accueil, ils se mettent à jour chaque minute.</div>';
        apercuZone.appendChild(plateau);
        if (ici) ici.replaceWith(apercuZone);
        chargerApercu().then(function (ok) {
          if (!ok || !apercuZone || !panneau) return;
          apercuVue = window.MySifaAccueil.apercu({ w: wApercu(), valeurs: o.apercu.valeurs, nombres: o.apercu.nombres, tons: o.apercu.tons,
            surValeurs: majActuelles });
          plateau.querySelector(".cap-plateau-c").appendChild(apercuVue.el);
        });
      }

      function erreur(t) { var z = panneau.querySelector(".cap-err"); if (z) z.textContent = t || ""; }
      function libelleValeur(cle) {
        var v = bloc.valeurs.filter(function (x) { return x.cle === cle; })[0];
        return v ? v.libelle : cle;
      }

      function dessinerFiltres() {
        // Un choix en boutons (source des données) a sa propre section.
        var h = filtres.filter(function (f) { return f.boutons; }).map(function (f) {
          return '<div class="cap-lbl">' + esc(f.libelle) + '</div><div class="cap-choix" role="group" aria-label="' + esc(f.libelle) + '">' +
            f.choix.map(function (c) {
              var on = c.v === etat.filtres[f.cle];
              return '<button type="button" data-filtre-btn="' + esc(f.cle) + '" data-v="' + esc(c.v) + '" aria-pressed="' + on + '"' +
                (on ? ' class="on"' : "") + ">" + esc(c.l) + "</button>";
            }).join("") + "</div>";
        }).join("");
        var autres = filtres.filter(function (f) { return !f.boutons; });
        if (!autres.length) return h;
        h += '<div class="cap-lbl">Filtres</div><div class="cap-filtres">';
        autres.forEach(function (f) {
          var v = etat.filtres[f.cle];
          h += '<div class="cap-filtre"><span class="cap-filtre-l">' + esc(f.libelle) + "</span>";
          if (f.type === "jour") {
            h += '<select data-filtre-jour-mode="' + esc(f.cle) + '">' +
              '<option value=""' + (v ? "" : " selected") + ">Aujourd'hui</option>" +
              '<option value="date"' + (v ? " selected" : "") + ">Date choisie</option></select>";
            if (v) h += '<div class="cap-dates"><input type="date" data-filtre-jour="' + esc(f.cle) + '" value="' + esc(v) + '"></div>';
          } else if (f.type === "multi") {
            h += '<div class="cap-multi">';
            f.choix.forEach(function (c) {
              h += '<label><input type="checkbox" data-filtre-multi="' + esc(f.cle) + '" value="' + esc(c.v) + '"' +
                ((v || []).indexOf(c.v) >= 0 ? " checked" : "") + ">" + esc(c.l) + "</label>";
            });
            h += '</div><span class="cap-filtre-n">' + esc((v && v.length) ? "" : (f.vide || "")) + "</span>";
          } else {
            h += '<select data-filtre="' + esc(f.cle) + '">';
            f.choix.forEach(function (c) {
              h += '<option value="' + esc(c.v) + '"' + (c.v === v ? " selected" : "") + ">" + esc(c.l) + "</option>";
            });
            h += "</select>";
            if (f.type === "periode" && v === "dates") {
              h += '<div class="cap-dates"><input type="date" data-filtre-date="bloc_du" value="' + esc(etat.filtres.bloc_du) + '">' +
                '<span>au</span><input type="date" data-filtre-date="bloc_au" value="' + esc(etat.filtres.bloc_au) + '"></div>';
            }
          }
          h += "</div>";
        });
        return h + "</div>";
      }

      panneau.addEventListener("change", function (e) {
        var t = e.target;
        if (filtres && t.matches("select[data-filtre]")) {
          etat.filtres[t.getAttribute("data-filtre")] = t.value;
          dessiner();
          return;
        }
        if (filtres && t.matches("select[data-filtre-jour-mode]")) {
          var cj = t.getAttribute("data-filtre-jour-mode");
          if (!t.value) etat.filtres[cj] = "";
          else if (!etat.filtres[cj]) {
            var d = new Date();
            etat.filtres[cj] = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
          }
          dessiner();
          return;
        }
        if (filtres && t.matches("input[data-filtre-jour]")) {
          etat.filtres[t.getAttribute("data-filtre-jour")] = t.value;
          erreur("");
          return;
        }
        if (filtres && t.matches("input[data-filtre-date]")) {
          etat.filtres[t.getAttribute("data-filtre-date")] = t.value;
          erreur("");
          return;
        }
        if (filtres && t.matches("input[data-filtre-multi]")) {
          var cm = t.getAttribute("data-filtre-multi");
          var sel = (etat.filtres[cm] || []).filter(function (x) { return x !== t.value; });
          if (t.checked) sel.push(t.value);
          etat.filtres[cm] = sel;
          dessiner();
          return;
        }
        if (t.matches("input[type=checkbox][data-cle]")) {
          var cle = t.getAttribute("data-cle");
          var i = etat.coches.indexOf(cle);
          if (t.checked && i < 0) {
            if (etat.taille === "s") {
              // Compact : la valeur cochée remplace la précédente.
              etat.coches.forEach(function (k) { delete etat.alertes[k]; });
              etat.coches = [cle];
              etat.avantCompact = null;
              etat.noteCompact = null;
            } else {
              if (etat.coches.length >= valeursMax) { t.checked = false; erreur(valeursMax + " valeurs au maximum."); return; }
              etat.coches.push(cle);
            }
          } else if (!t.checked && i >= 0) {
            etat.coches.splice(i, 1);
            delete etat.alertes[cle];
          }
          dessiner();
        } else if (t.matches("select[data-alerte-op]")) {
          var c = t.getAttribute("data-alerte-op");
          etat.alertes[c] = { op: t.value, seuil: (etat.alertes[c] || {}).seuil || "" };
          dessiner();
        }
      });
      panneau.addEventListener("input", function (e) {
        var t = e.target;
        if (t.matches("input[data-alerte-seuil]")) {
          var c = t.getAttribute("data-alerte-seuil");
          etat.alertes[c] = { op: (etat.alertes[c] || {}).op || "", seuil: t.value };
        }
        erreur("");
        // Nom ou seuil tapé : l'aperçu suit, sans redessiner le questionnaire.
        if (t.matches("input.cap-nom, input[data-alerte-seuil]")) majApercu();
      });
      panneau.addEventListener("click", function (e) {
        var b = e.target.closest("button");
        if (!b) return;
        if (b.getAttribute("data-act") === "annuler") { fermerPanneau(); return; }
        if (b.hasAttribute("data-filtre-btn")) {
          etat.filtres[b.getAttribute("data-filtre-btn")] = b.getAttribute("data-v");
          dessiner();
          return;
        }
        if (b.hasAttribute("data-vue")) { etat.vue = b.getAttribute("data-vue"); dessiner(); return; }
        if (b.hasAttribute("data-taille")) {
          var nt = b.getAttribute("data-taille");
          if (nt === "s" && etat.taille !== "s") garderPremiere();
          else if (nt !== "s" && etat.taille === "s") rendreValeurs();
          etat.taille = nt;
          dessiner();
          return;
        }
        if (b.getAttribute("data-act") === "ok") valider(b);
      });

      function valider(b) {
        var nomW = (panneau.querySelector("input.cap-nom").value || "").trim();
        if (!nomW) { erreur("Nom de l'indicateur obligatoire."); return; }
        if (!etat.coches.length) { erreur("Cochez au moins une valeur."); return; }
        if (etat.taille === "s" && etat.coches.length > 1) { erreur("Compact : une seule valeur à afficher."); return; }
        var valeurs = [];
        for (var i = 0; i < etat.coches.length; i++) {
          var cle = etat.coches[i];
          var al = etat.alertes[cle];
          if (al && al.op) {
            if (!String(al.seuil || "").trim()) { erreur("Seuil d'alerte manquant."); return; }
            if (isNaN(parseFloat(String(al.seuil).trim().replace(",", ".")))) { erreur("Seuil d'alerte : un nombre est attendu."); return; }
            valeurs.push({ cle: cle, alerte: { op: al.op, seuil: String(al.seuil).trim() } });
          } else {
            valeurs.push({ cle: cle, alerte: null });
          }
        }
        var url = null;
        if (filtres) {
          var pf = filtres.filter(function (f) { return f.type === "periode"; })[0];
          if (pf && etat.filtres[pf.cle] === "dates") {
            if (!etat.filtres.bloc_du) { erreur("Période : choisissez la date de début."); return; }
            if (etat.filtres.bloc_au && etat.filtres.bloc_au < etat.filtres.bloc_du) { erreur("Période : la date de fin précède celle de début."); return; }
          }
          url = F.ecrire(filtres, o.url, etat.filtres);
        }
        if (deuxGrands) url = urlAvecVue(url || o.url);
        b.disabled = true;
        Promise.resolve(o.envoyer({ nom: nomW, valeurs: valeurs, url: url, hauteur: etat.taille })).then(function () {
          enregistre = true;
          fermerPanneau();
        }).catch(function (err) {
          b.disabled = false;
          erreur(err && err.message ? err.message : "Enregistrement impossible.");
        });
      }

      dessiner();
      var champ = panneau.querySelector("input.cap-nom");
      if (champ) champ.focus();
      return { valeurs: majActuelles };
    }

    /* Description des filtres par bloc (static/mysifa_blocs_filtres.js),
       chargée à la première capture. */
    var chargementFiltres = null;
    function chargerFiltres() {
      if (window.MySifaBlocsFiltres) return Promise.resolve();
      if (!chargementFiltres) {
        chargementFiltres = new Promise(function (ok) {
          var s = document.createElement("script");
          s.src = "/static/mysifa_blocs_filtres.js" + (VERSION ? "?v=" + VERSION : "");
          s.onload = s.onerror = function () { ok(); };
          document.head.appendChild(s);
        });
      }
      return chargementFiltres;
    }

    function ouvrirPanneau(el) {
      var nom = el.getAttribute("data-bloc");
      var bloc = registre[nom];
      if (!bloc) return;
      var objet = el.getAttribute("data-bloc-objet") || null;
      var objetLib = el.getAttribute("data-bloc-objet-libelle") || null;
      var url = urlCapture();
      chargerFiltres().then(function () {
        return window.MySifaBlocsFiltres ? window.MySifaBlocsFiltres.preparer(nom, api, objet) : [];
      }).catch(function () { return []; }).then(function (filtres) {
      questionnaire({
        bloc: bloc,
        filtres: filtres,
        url: url,
        actuelles: lireValeurs(el),
        apercu: { valeurs: lireValeurs(el), nombres: lireNombres(el), tons: lireTons(el), objet: objet },
        taille: "m",
        titre: "Ajouter à mes tableaux de bord",
        sousTitre: "Capturé : " + titreBloc(bloc.libelle, objetLib),
        // Un objet suivi se nomme par lui-même (« Cohésio 2 »), sinon le bloc.
        nom: objetLib || bloc.libelle,
        bouton: "Ajouter",
        envoyer: function (p) {
          return api("/api/accueil/widgets", {
            method: "POST",
            body: { bloc: nom, objet: objet, url_capture: p.url || url, nom: p.nom, valeurs: p.valeurs, affichage: "valeurs", hauteur: p.hauteur || "m" }
          }).then(function () {
            quitter();
            toast("Indicateur ajouté à vos tableaux de bord.");
          });
        }
      });
      });
    }

    /* Demande de tableau de bord : un chiffre qui n'est pas encore
       capturable. Le serveur en fait une tâche du Gestionnaire de tâches,
       assignée aux superadmins (POST /api/accueil/demandes). */
    /* Libellé lisible de l'écran courant (« MyStock › Matières premières ›
       Cartons »). Une page peut le préciser par window.mysifaEcran() ; sinon
       on le déduit du titre de l'onglet (« Matières premières — MyStock —
       MySifa » : le dernier segment, le nom du produit, est retiré). */
    function ecranCourant() {
      if (typeof window.mysifaEcran === "function") {
        try { var e = window.mysifaEcran(); if (e) return String(e); } catch (err) { /* titre en secours */ }
      }
      var parts = String(document.title || "").split(" — ").map(function (x) { return x.trim(); }).filter(Boolean);
      if (parts.length > 1) parts.pop();
      parts.reverse();
      // Beaucoup d'applis gardent le même titre d'un onglet à l'autre
      // (« MyExpé — MySifa ») : l'entrée active du menu latéral dit où l'on est.
      var actif = document.querySelector(".sidebar .nav-btn.active, nav .nav-btn.active, .nav-btn.active");
      var lib = "";
      if (actif) {
        // Sans les compteurs (« Pilotage 3 ») : ils ne nomment pas l'écran.
        var copie = actif.cloneNode(true);
        Array.prototype.forEach.call(copie.querySelectorAll("[class*='badge'], [class*='count']"),
          function (b) { b.remove(); });
        lib = String(copie.textContent || "").replace(/\s+/g, " ").trim();
      }
      var deja = parts.some(function (x) { return x.toLowerCase() === lib.toLowerCase(); });
      if (lib && lib.length <= 60 && !deja) parts.push(lib);
      return parts.join(" › ");
    }

    function demander() {
      poserStyle();
      fermerPanneau();
      panneau = document.createElement("aside");
      panneau.className = "mysifa-cap-pan";
      panneau.setAttribute("role", "dialog");
      panneau.setAttribute("aria-label", "Faire une demande de tableau de bord");
      panneau.innerHTML =
        "<h2>Faire une demande de tableau de bord</h2>" +
        '<p class="cap-sous">Décrivez le chiffre que vous aimeriez suivre. La demande est transmise aux administrateurs de MySifa.</p>' +
        '<div class="cap-lbl">Application concernée</div>' +
        '<select class="cap-appli"><option value="">Chargement…</option></select>' +
        '<div class="cap-lbl">Écran ou onglet concerné <span class="cap-facult">(facultatif)</span></div>' +
        '<input type="text" class="cap-ecran" maxlength="200" placeholder="Par exemple : MyStock › Matières premières › Cartons">' +
        '<div class="cap-lbl">Quel chiffre voulez-vous suivre ?</div>' +
        '<textarea class="cap-texte" maxlength="2000" rows="6" placeholder="Par exemple : le nombre de palettes parties cette semaine, par transporteur."></textarea>' +
        '<div class="cap-err" role="alert"></div>' +
        '<div class="cap-pied"><button type="button" data-act="annuler">Annuler</button>' +
        '<button type="button" class="cap-ok" data-act="ok">Envoyer la demande</button></div>';
      document.body.appendChild(panneau);
      var zone = panneau.querySelector(".cap-texte");
      var choix = panneau.querySelector(".cap-appli");
      // Depuis une appli, l'écran est connu : il est prérempli (modifiable) et
      // son adresse accompagne la demande. Depuis l'accueil, le demandeur le
      // précise lui-même s'il le souhaite.
      var depuisAppli = location.pathname !== "/";
      panneau.querySelector(".cap-ecran").value = depuisAppli ? ecranCourant() : "";
      var err = panneau.querySelector(".cap-err");
      zone.addEventListener("input", function () { err.textContent = ""; });
      choix.addEventListener("change", function () { err.textContent = ""; });
      // Depuis une appli (/stock, /planning-rh…), elle est présélectionnée ;
      // depuis l'accueil, le demandeur choisit.
      // Le module porte le premier segment de l'adresse, sauf /rh/coffre.
      var ici = /^\/rh\/coffre/.test(location.pathname) ? "rh_coffre"
        : (location.pathname.split("/")[1] || "").replace(/-/g, "_");
      api("/api/accueil/demandes/applis").then(function (d) {
        choix.innerHTML = '<option value="">Choisir une application…</option>';
        (d.applis || []).forEach(function (a) {
          var o = document.createElement("option");
          o.value = a.code;
          o.textContent = a.label;
          if (a.code === ici) o.selected = true;
          choix.appendChild(o);
        });
      }).catch(function () { err.textContent = "Liste des applications indisponible — réessayez."; });
      panneau.addEventListener("click", function (e) {
        var b = e.target.closest("button");
        if (!b) return;
        if (b.getAttribute("data-act") === "annuler") { fermerPanneau(); return; }
        if (b.getAttribute("data-act") !== "ok") return;
        var texte = zone.value.trim();
        if (!choix.value) { err.textContent = "Choisissez l'application concernée."; choix.focus(); return; }
        if (texte.length < 10) { err.textContent = "Décrivez le chiffre en quelques mots (10 caractères au moins)."; return; }
        b.disabled = true;
        var lien = depuisAppli ? location.pathname + location.search + location.hash : null;
        api("/api/accueil/demandes", { method: "POST", body: {
          texte: texte, appli: choix.value,
          ecran: panneau.querySelector(".cap-ecran").value.trim() || null, lien: lien
        } })
          .then(function () { fermerPanneau(); toast("Demande envoyée."); })
          .catch(function (e2) { b.disabled = false; err.textContent = e2.message; });
      });
      zone.focus();
    }

    window.MySifaBlocs.questionnaire = function (o) {
      return chargerRegistre().then(function () { return questionnaire(o); });
    };
    window.MySifaBlocs.demander = demander;
    window.MySifaBlocs.chargerFiltres = chargerFiltres;
    window.MySifaBlocs.capturer = function () { if (!actif) entrer(); };

    new MutationObserver(scanner).observe(document.documentElement, { childList: true, subtree: true });
    chargerRegistre().then(function () {
      if (!registreOk) return;
      creerBouton();
      captureDemandee();
    });
  }

  /* Arrivée depuis l'accueil (« Essayer sur… ») : ?capture=<nom du bloc>
     ouvre la capture dès que les blocs de la page sont affichés, et amène le
     bloc proposé à l'écran. Le paramètre est retiré de l'adresse aussitôt. */
  function captureDemandee() {
    var u;
    try { u = new URL(location.href); } catch (e) { return; }
    var nom = u.searchParams.get("capture");
    if (nom === null) return;
    u.searchParams.delete("capture");
    try { history.replaceState(history.state, "", u.pathname + u.search + u.hash); } catch (e) { /* adresse inchangée */ }
    var debut = Date.now();
    (function attendre() {
      var cible = nom ? document.querySelector('[data-bloc="' + nom.replace(/["\\]/g, "") + '"]') : null;
      var pret = nom ? (cible && cible.getClientRects().length) : MySifaBlocsPret();
      if (!pret && Date.now() - debut < 10000) { setTimeout(attendre, 400); return; }
      window.MySifaBlocs.capturer();
      if (cible) setTimeout(function () { cible.scrollIntoView({ block: "center", behavior: "smooth" }); }, 300);
    })();
  }
  function MySifaBlocsPret() { return document.querySelectorAll("[data-bloc]").length > 0; }
})();
