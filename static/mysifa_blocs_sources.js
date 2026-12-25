/*
 * MySifa — Sources des widgets d'accueil.
 *
 * Un widget n'affiche que des valeurs. Plutôt que de charger toute la page du
 * bloc pour les lire (≈ 400 Ko et 50 requêtes par widget), l'accueil interroge
 * directement l'API que la page appelle déjà, et en extrait les mêmes chiffres.
 * Un bloc sans source ici retombe sur le chargement de page (mysifa_accueil.js).
 *
 * Règle d'or : une source REPREND le calcul de la page, elle n'en invente pas
 * un autre. Même API, mêmes champs, même mise en forme — sinon le widget et la
 * page donnent deux chiffres pour la même chose. Toute modification du calcul
 * dans une page doit être reportée ici (voir .claude/rules/widgets-blocs.md).
 *
 * Une source reçoit `ctx` :
 *   ctx.json(url)   GET mis en cache le temps d'un rafraîchissement (plusieurs
 *                   widgets sur la même API = un seul appel)
 *   ctx.objet       l'objet suivi (id de machine…), ou null
 *   ctx.params      URLSearchParams de l'URL capturée (période, filtres)
 * et rend { valeurs: {cle: texte}, nombres: {cle: nombre}, tons: {cle: ton} }, ou
 * { introuvable: true } quand l'objet suivi n'existe plus.
 */
(function () {
  "use strict";

  /* ── Mises en forme, identiques à celles des pages ─────────────────── */
  // MyProd (mysifa_prod_core.js) : fN, fMin
  function fN(n) { return n ? Number(n).toLocaleString("fr-FR") : "0"; }
  function fMin(m) {
    if (!m && m !== 0) return "-";
    var hh = Math.floor(m / 60), mm = Math.round(m % 60);
    return hh > 0 ? hh + "h " + String(mm).padStart(2, "0") + "min" : mm + "min";
  }
  function iso(d) {
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }
  // tons : couleur d'un état en badge (ok, warn, danger, neutre), fournie par
  // l'API — jamais déduite du libellé.
  // MyProd › Outils (mysifa_prod_outils.js) : refOutil, refsMachine.
  function outilsEnPlace(ctx) {
    return ctx.json("/api/prod/outils/derniers").then(function (d) { return (d && d.en_place) || []; });
  }
  function outilsRef(l) {
    if (l.etat === "ok" && l.pose) return (l.pose.numero || "—") + (l.seconde ? " + " + l.seconde : "");
    if (l.etat === "aucun") return "Pas de " + String((l.nature && l.nature.label) || "").toLowerCase();
    if (l.etat === "sans_saisie") return null;
    return "—";
  }
  function outilsRefsMachine(m) {
    return (m.lignes || []).map(outilsRef).filter(function (x) { return x != null; }).join(" · ") || "—";
  }
  // Comme ligneEnPlace (fDateHeure) : nature, référence, « Depuis le … · dossier ».
  function outilsDate(s) {
    var t = String(s || "");
    if (!/^\d{4}-\d{2}-\d{2}/.test(t)) return "—";
    return t.slice(8, 10) + "/" + t.slice(5, 7) + "/" + t.slice(0, 4) + (t.slice(11, 16) ? " " + t.slice(11, 16) : "");
  }
  function outilsLignes(ms) {
    var l = [];
    ms.forEach(function (m) {
      (m.lignes || []).forEach(function (x) {
        var nature = (x.nature && x.nature.label) || "";
        var ligne = { libelle: nature, valeur: outilsRef(x), detail: "", ratio: null };
        if (x.etat === "ok" && x.pose) {
          ligne.detail = "Depuis le " + outilsDate(x.pose.date) + (x.pose.dossier ? " · " + x.pose.dossier : "");
        } else if (x.etat === "aucun") {
          ligne.detail = "Depuis le " + outilsDate(x.depuis) + (x.dossier ? " · " + x.dossier : "");
        } else if (x.etat === "sans_saisie") {
          ligne.valeur = "Indisponible"; ligne.attenue = true;
        } else {
          ligne.valeur = "Aucune référence saisie"; ligne.attenue = true;
        }
        l.push(ligne);
      });
    });
    return { lignes: l, total: l.length };
  }
  // `notes` : précisions toujours affichées sous les valeurs, sans rien choisir
  // dans le questionnaire : [{texte, cle}]. Une note qui porte la `cle` d'une
  // valeur déjà affichée est omise.
  function r(valeurs, nombres, tons, notes) {
    return { valeurs: valeurs, nombres: nombres || {}, tons: tons || {}, notes: notes || [] };
  }
  // Des nombres seuls : affichés tels quels, comparés tels quels.
  function rN(v, fmt) {
    var t = {};
    Object.keys(v).forEach(function (k) { t[k] = fmt ? fmt(v[k]) : String(v[k]); });
    return r(t, v);
  }
  // MyStock › Valorisation (stock_page.py) : valFormatEuro
  function fEuro(n) {
    return Number(n || 0).toLocaleString("fr-FR", { minimumFractionDigits: 0, maximumFractionDigits: 2 }) + " €";
  }
  // ERP (erp_page.py) : fmtNb(n, 0) et tdbEurTxt — au-delà du millier on abrège.
  function fNb0(n) { return Number(n || 0).toLocaleString("fr-FR", { maximumFractionDigits: 0 }); }
  function fNbDec(n, d) {
    return Number(n).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function fEurAbrege(v) {
    if (v == null || v === "") return null;
    var n = Number(v);
    if (!isFinite(n)) return null;
    var a = Math.abs(n);
    if (a >= 1e6) return fNbDec(n / 1e6, 2) + " M€";
    if (a >= 1000) return fNbDec(n / 1000, a < 1e5 ? 1 : 0) + " k€";
    return fNbDec(n, 0) + " €";
  }
  // Palettes Europe (expe_assets.py) : _expePalFmt
  function fPal(v) {
    var n = Number(v);
    n = isFinite(n) ? n : 0;
    return (Math.round(n * 100) / 100).toLocaleString("fr-FR");
  }

  /* ── Période de MyProd ─────────────────────────────────────────────────
     La capture enregistre le raccourci de période (bloc_periode=last7…), pas
     des dates : « 7 derniers jours » reste glissant. Mêmes bornes que
     _datePresets() de mysifa_prod_core.js ; sans raccourci, le défaut de la
     page : la dernière journée travaillée avant aujourd'hui. */
  function periodeProd(ctx) {
    var now = new Date();
    var hier = new Date(now); hier.setDate(now.getDate() - 1);
    var cle = ctx.params.get("bloc_periode") || "yesterday";
    function plage(a, b) { return Promise.resolve({ from: iso(a), to: iso(b) }); }
    if (cle === "today") return plage(now, now);
    if (cle === "last7") { var a7 = new Date(now); a7.setDate(now.getDate() - 6); return plage(a7, now); }
    if (cle === "last30") { var a30 = new Date(now); a30.setDate(now.getDate() - 29); return plage(a30, now); }
    if (cle === "thisMonth") return plage(new Date(now.getFullYear(), now.getMonth(), 1), now);
    if (cle === "prevMonth") return plage(new Date(now.getFullYear(), now.getMonth() - 1, 1), new Date(now.getFullYear(), now.getMonth(), 0));
    if (cle === "dates" && ctx.params.get("bloc_du")) {
      return Promise.resolve({ from: ctx.params.get("bloc_du"), to: ctx.params.get("bloc_au") || ctx.params.get("bloc_du") });
    }
    // « deux_jours » : la dernière journée travaillée jusqu'à aujourd'hui.
    var fin = cle === "deux_jours" ? iso(now) : null;
    return ctx.json("/api/production/dernier-jour-saisi?avant=" + encodeURIComponent(iso(hier)))
      .then(function (d) { var j = (d && d.jour) || iso(hier); return { from: j, to: fin || j }; })
      .catch(function () { return { from: iso(hier), to: fin || iso(hier) }; });
  }

  function paramsProd(ctx) {
    return periodeProd(ctx).then(function (p) {
      var q = new URLSearchParams();
      ctx.params.getAll("bloc_machine").forEach(function (m) { q.append("machine", m); });
      q.set("date_from", p.from);
      q.set("date_to", p.to);
      return q.toString();
    });
  }

  function prodDashboard(ctx) {
    return paramsProd(ctx).then(function (qs) { return ctx.json("/api/dashboard/production?" + qs); });
  }

  /* ── MyExpé › Taxe carburant : _expeCarbPct, _expeCarbAge ──────────── */
  var CARB_JOURS_ANCIEN = 45;   // EXPE_CARB_JOURS_ANCIEN
  function carbPct(v) {
    if (v == null || !isFinite(Number(v))) return "—";
    return String(Number(Number(v).toFixed(2))).replace(".", ",") + " %";
  }
  function carbAge(isoDate) {
    if (!isoDate) return null;
    var d = new Date(String(isoDate).slice(0, 10) + "T00:00:00");
    if (isNaN(d)) return null;
    return Math.floor((Date.now() - d.getTime()) / 86400000);
  }
  function carbAncien(t) { var a = carbAge(t.maj_le); return a != null && a > CARB_JOURS_ANCIEN; }

  /* ── ERP : une valeur absente reste absente ────────────────────────── */
  function erpCompte(v) {
    var res = r({}, {});
    Object.keys(v).forEach(function (k) {
      if (v[k] == null) return;
      res.valeurs[k] = fNb0(v[k]);
      res.nombres[k] = Number(v[k]);
    });
    return res;
  }
  function erpEuros(v) {
    var res = r({}, {});
    Object.keys(v).forEach(function (k) {
      var t = fEurAbrege(v[k]);
      if (t == null) return;
      res.valeurs[k] = t;
      res.nombres[k] = Math.round(Number(v[k]));
    });
    return res;
  }

  /* MyStock › Matières premières : même rapprochement que
     buildMatieresAccueil / mpPillMatch (app/web/stock_page.py). L'objet est
     l'id de la tuile : « carton », « tout », ou « frontal:<slug> ». Rend les
     matières de la tuile, ou null si la sous-section n'existe plus. */
  function matieresDeCategorie(list, objet) {
    list = Array.isArray(list) ? list : [];
    var id = String(objet || "");
    var PREFIXE = "frontal:";
    function slug(x) {
      return String(x || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "");
    }
    var garde;
    if (id === "tout") {
      garde = function () { return true; };
    } else if (id.indexOf(PREFIXE) === 0) {
      var sl = id.slice(PREFIXE.length), libelle = null;
      if (sl) {
        // Libellé de la sous-section : celui de sa première matière, comme mpFrontalSousSections.
        list.some(function (m) {
          var ss = (m.sous_section || "").trim();
          if (String(m.categorie || "").toLowerCase() === "frontal" && ss && slug(ss) === sl) { libelle = ss; return true; }
          return false;
        });
        if (!libelle) return null;
      }
      garde = function (m) {
        if (m.categorie !== "frontal") return false;
        var ss = (m.sous_section || "").trim();
        return libelle ? ss.toLowerCase() === libelle.toLowerCase() : !ss;
      };
    } else {
      garde = function (m) { return m.categorie === id; };
    }
    return list.filter(garde);
  }

  // MyExpé › Pilotage : même tri que _expePilFiltre() de la page, recherche texte exclue.
  function envoisFiltres(d, ctx) {
    var f = ctx.params.get("bloc_filtre") || "a_faire";
    return ((d && d.envois) || []).filter(function (e) {
      if (f === "tout") return true;
      if (f === "retard") return e.alerte === "retard";
      if (f === "commande") return e.jalons && e.jalons.transport && e.jalons.transport.fait && e.alerte !== "parti";
      if (f === "parti") return e.alerte === "parti";
      return e.alerte === "retard" || e.alerte === "urgent" || e.alerte === "a_commander";
    });
  }

  // Outil RH : rhOutilEtatContrat() — fin de contrat proche ou dépassée. Même
  // règle que la source « compta.rh.contrats » ci-dessous, à modifier ensemble.
  function contratProche(sv) {
    var sansFin = (sv && sv.contrats_sans_fin) || [];
    var alerte = Number(sv && sv.alerte_fin_contrat_jours) || 15;
    var auj = new Date(); auj.setHours(0, 0, 0, 0);
    return function (m) {
      if (!m.contrat_type || sansFin.indexOf(m.contrat_type) !== -1 || !m.contrat_fin) return false;
      var r_ = String(m.contrat_fin).match(/^(\d{4})-(\d{2})-(\d{2})$/);
      if (!r_) return false;
      var j = Math.round((new Date(+r_[1], +r_[2] - 1, +r_[3]) - auj) / 86400000);
      return j <= alerte;
    };
  }

  var SOURCES = {
    /* ── MyStock › Tableau de bord ─────────────────────────────────────── */
    "stock.dashboard.reappro": function (ctx) {
      return ctx.json("/api/stock/dashboard").then(function (d) {
        var n = (d.alertes_mp || []).length;
        return r({ lignes: String(n) }, { lignes: n });
      });
    },
    "stock.dashboard.kpis": function (ctx) {
      return ctx.json("/api/stock/dashboard").then(function (d) {
        var s = d.stats || {};
        var v = {
          mp: d.nb_mp_a_approvisionner || 0,
          "a-expedier": d.nb_refs_a_expedier || 0,
          departs: d.nb_departs_aujourd_hui || 0,
          refs: s.nb_refs || 0
        };
        var t = {};
        Object.keys(v).forEach(function (k) { t[k] = fN(v[k]); });
        return r(t, v);
      });
    },

    "stock.besoins.kpis": function (ctx) {
      return Promise.all([
        ctx.json("/api/stock/besoins-matieres/par-echeance"),
        ctx.json("/api/stock/besoins-matieres/par-dossier")
      ]).then(function (x) {
        var lignes = (x[0] && x[0].lignes) || [];
        var nonMappes = lignes.filter(function (l) { return !l.mapped; }).length;
        var v = {
          dossiers: ((x[1] && x[1].dossiers) || []).length,
          mappees: lignes.length - nonMappes,
          "a-associer": nonMappes
        };
        var t = {};
        Object.keys(v).forEach(function (k) { t[k] = String(v[k]); });
        return r(t, v);
      });
    },

    /* ── MyExpé › Départs programmés ───────────────────────────────────── */
    "expe.departs.programmes": function (ctx) {
      return ctx.json("/api/expe/departs/jour").then(function (rows) {
        var n = Array.isArray(rows) ? rows.length : 0;
        return r({ lignes: String(n) }, { lignes: n });
      });
    },

    /* ── MyExpé › Pilotage (app/web/expe_pilotage_assets.py) ─────────── */
    "expe.pilotage.resume": function (ctx) {
      return ctx.json("/api/expe/pilotage").then(function (d) {
        var x = (d && d.resume) || {};
        var v = {
          retard: x.retard || 0, "a-programmer": x.a_commander || 0,
          palettes: x.palettes_a_reserver || 0, programme: x.transport_commande || 0,
          "sans-bl": x.bl_manquant || 0
        };
        var t = {};
        Object.keys(v).forEach(function (k) { t[k] = String(v[k]); });
        return r(t, v);
      });
    },
    "expe.pilotage.envois": function (ctx) {
      return ctx.json("/api/expe/pilotage").then(function (d) {
        var n = envoisFiltres(d, ctx).length;
        return r({ lignes: String(n) }, { lignes: n });
      });
    },

    /* ── Planning machine (app/web/planning_page.py) ─────────────────────
       Même calcul que majBlocDossiers() de la page. */
    "planning.dossiers": function (ctx) {
      return ctx.json("/api/planning/machines/" + encodeURIComponent(ctx.objet) + "/entries").then(function (all) {
        all = Array.isArray(all) ? all : [];
        var cours = all.filter(function (e) { return e.statut === "en_cours"; })[0];
        var att = all.filter(function (e) { return e.statut === "attente"; });
        var h = att.reduce(function (t, e) { return t + (parseFloat(e.duree_heures) || 0); }, 0);
        return r({
          "en-cours": cours ? String(cours.reference || "") : "",
          attente: String(att.length),
          charge: h.toFixed(1).replace(".", ",") + " h"
        }, { attente: att.length, charge: Math.round(h * 10) / 10 });
      });
    },

    /* ── MyStock › Matières premières : tuile d'une catégorie ────────────
       Même API et même rapprochement que buildMatieresAccueil / mpPillMatch
       (app/web/stock_page.py). L'objet est l'id de la tuile : « carton »,
       « tout », ou « frontal:<slug> » pour une sous-section des frontaux. */
    "stock.matieres.categorie": function (ctx) {
      return ctx.json("/api/stock/matieres").then(function (list) {
        var items = matieresDeCategorie(list, ctx.objet);
        if (!items) return { introuvable: true };
        var sous = items.filter(function (m) { return m.en_alerte; }).length;
        return r({ references: String(items.length), "sous-seuil": String(sous) },
                 { references: items.length, "sous-seuil": sous });
      });
    },

    /* ── MyStock › Produits finis ──────────────────────────────────────
       Les trois cartes de buildProduitsFinisTab, calculées par le serveur. */
    "stock.pf.kpis": function (ctx) {
      return ctx.json("/api/stock/produits-finis").then(function (d) {
        var k = (d && d.kpis) || {};
        return rN({
          references: Number(k.references || 0),
          mouvements: Number(k.mouvements_aujourdhui || 0),
          emplacements: Number(k.emplacements_occupes || 0)
        });
      });
    },

    /* ── MyStock › Contrôle › Valorisation ─────────────────────────────
       Même calcul que buildValorisationKpis : le montant mis en avant par
       chaque carte — « réel » (taux USD, taxe, transport, charges de
       production) pour la direction quand il diffère de la base, la base
       sinon. Toujours la valorisation du jour. */
    "stock.valorisation.kpis": function (ctx) {
      // Date figée capturée (bloc_date) : mêmes appels que la page, avec ?date=.
      var jour = ctx.params.get("bloc_date");
      var qs = jour ? "?date=" + encodeURIComponent(jour) : "";
      return Promise.all([
        ctx.json("/api/stock/valorisation" + qs),
        ctx.json("/api/stock/valorisation/pf" + qs)
      ]).then(function (x) {
        var s = (x[0] && x[0].summary) || {}, pf = (x[1] && x[1].summary) || {};
        var voitReel = !!s.can_see_usd;
        var nbFlags = Number(s.nb_refs_usd_only || 0) + Number(s.nb_refs_tax_only || 0)
          + Number(s.nb_refs_usd_and_tax || 0) + Number(s.nb_refs_transport || 0);
        var reelMP = voitReel && nbFlags > 0 && (Number(s.taux_eur_usd || 0) > 0
          || Number(s.import_tax_pct || 0) > 0 || Number(s.transport_cost_fixed_eur || 0) > 0);
        var chargesPF = voitReel && (Number(pf.charge_production_pct || 0) > 0 || Number(pf.storage_fees_pct || 0) > 0);
        var mpBase = Number(s.total_mp || 0), mpReel = Number(s.total_mp_reel || s.total_mp || 0);
        var pfBase = Number(pf.total_pf || 0), pfReel = chargesPF ? Number(pf.total_pf_avec_charges || 0) : pfBase;
        var total = (reelMP || chargesPF) ? mpReel + pfReel : mpBase + pfBase;
        var mp = reelMP ? mpReel : mpBase, pfAff = chargesPF ? pfReel : pfBase;
        var sansPrix = Number(pf.nb_refs_sans_prix || 0);
        return r(
          { total: fEuro(total), mp: fEuro(mp), pf: fEuro(pfAff), "pf-sans-prix": String(sansPrix) },
          { total: Math.round(total), mp: Math.round(mp), pf: Math.round(pfAff), "pf-sans-prix": sansPrix }
        );
      });
    },

    /* ── MyStock › Outils › Traçabilité (bobines) ──────────────────────
       Mêmes appels que loadBobines, pour l'état capturé (bloc_etat). Le
       total et le métrage portent sur tout le filtre, pas sur la page : une
       seule ligne demandée suffit. */
    "stock.bobines.kpis": function (ctx) {
      var etat = ctx.params.get("bloc_etat") || "stock";
      return Promise.all([
        ctx.json("/api/stock/bobines?etat=" + encodeURIComponent(etat) + "&limit=1"),
        ctx.json("/api/stock/bobines/coherence").catch(function () { return null; })
      ]).then(function (x) {
        var b = x[0] || {}, c = x[1];
        var m = Number(b.metrage_total || 0);
        var t = {
          bobines: String(Number(b.total || 0)),
          metrage: m.toLocaleString("fr-FR", { maximumFractionDigits: 0 }) + " m"
        };
        var n = { bobines: Number(b.total || 0), metrage: Math.round(m) };
        if (c) {
          n.ecarts = (c.ecarts || []).length;
          n["sans-matiere"] = Number(c.bobines_sans_matiere || 0);
          t.ecarts = String(n.ecarts);
          t["sans-matiere"] = String(n["sans-matiere"]);
        }
        return r(t, n);
      });
    },

    /* ── MyStock › Produits › Inventaire ───────────────────────────────
       Même décompte que buildInventaireLegende : la couleur de chaque
       emplacement vient du serveur. */
    "stock.inventaire.anciennete": function (ctx) {
      return ctx.json("/api/stock/inventaire-v2/emplacements").then(function (list) {
        list = Array.isArray(list) ? list : [];
        function n(c) { return list.filter(function (e) { return e.couleur === c; }).length; }
        return rN({
          rouge: n("rouge"), orange: n("orange"), "a-jour": n("vert") + n("jaune"),
          emplacements: list.length
        });
      });
    },

    /* ── MyExpé › Palettes Europe ──────────────────────────────────────
       Totaux et comptes transporteurs ne dépendent d'aucun filtre de
       l'écran. Le filtre « perdue » ne sert qu'à alléger la liste des
       départs, que le widget ne lit pas. */
    "expe.palettes.totaux": function (ctx) {
      return ctx.json("/api/expe/palettes-europe?statut=perdue").then(function (d) {
        var t = (d && d.totaux) || {};
        var solde = Number(t.solde_transporteurs || 0), lit = Number(t.nb_pal_contestees || 0);
        return r({
          solde: fPal(solde), envoyees: String(t.nb_pal_envoyees || 0),
          retournees: String(t.nb_pal_retournees || 0), litiges: fPal(lit)
        }, {
          solde: solde, envoyees: Number(t.nb_pal_envoyees || 0),
          retournees: Number(t.nb_pal_retournees || 0), litiges: lit
        });
      });
    },
    "expe.palettes.transporteur": function (ctx) {
      return ctx.json("/api/expe/palettes-europe?statut=perdue").then(function (d) {
        var t = ((d && d.recap_transporteurs) || []).filter(function (x) {
          return String(x.key) === String(ctx.objet);
        })[0];
        if (!t) return { introuvable: true };
        var v = {
          solde: Number(t.solde || 0), donnees: Number(t.donnees || 0),
          rendues: Number(t.rendues || 0), litiges: Number(t.nb_pal_contestees || 0)
        };
        return rN(v, fPal);
      });
    },

    /* ── MyExpé › Taxe carburant (app/web/expe_carburant_assets.py) ─────
       Mêmes règles que _expeCarbTuiles. */
    "expe.carburant.resume": function (ctx) {
      return ctx.json("/api/expe/carburant").then(function (d) {
        var list = (d && d.transporteurs) || [];
        function n(k) { return list.filter(function (t) { return t.statut === k; }).length; }
        var rens = list.filter(function (t) { return t.maj_le || t.pct; });
        var moy = rens.length ? rens.reduce(function (s, t) { return s + Number(t.pct || 0); }, 0) / rens.length : null;
        var v = {
          actifs: list.length, "a-jour": n("a_jour"), "en-attente": n("en_attente"),
          jamais: n("jamais"), anciens: list.filter(carbAncien).length
        };
        var res = rN(v);
        res.valeurs.moyen = moy == null ? "—" : carbPct(moy);
        if (moy != null) res.nombres.moyen = Number(moy.toFixed(2));
        return res;
      });
    },
    /* ── ERP RVGI › Tableaux de bord (app/web/erp_page.py) ──────────────
       Mêmes champs que htmlTdbAdv, htmlTdbDirection et htmlTdbAchats. Le
       serveur garde le calcul deux minutes (app/routers/erp.py) : le miroir
       ne change qu'à la synchro. Un bloc muet (table absente du miroir)
       laisse sa valeur vide plutôt qu'un zéro. */
    "erp.adv.kpis": function (ctx) {
      return ctx.json("/api/erp/tdb/adv").then(function (d) {
        var c = d.carnet || null;
        return erpCompte({
          commandes: c && c.commandes, semaine: c && c.semaine && c.semaine.commandes,
          retard: c && c.retard && c.retard.commandes, "a-facturer": d.a_facturer && d.a_facturer.bl,
          "sans-dossier": d.sans_dossier && d.sans_dossier.commandes
        });
      });
    },
    // ADV (/adv) : mêmes compteurs que les tuiles de static/mysifa_adv.js.
    "adv.commandes.kpis": function (ctx) {
      return ctx.json("/api/adv/commandes").then(function (d) {
        var k = d.compteurs || null;
        return erpCompte({
          lignes: k && k.carnet.lignes, commandes: k && k.carnet.commandes,
          retard: k && k.retard.lignes, semaine: k && k.semaine.lignes, pretes: k && k.pretes.lignes
        });
      });
    },
    "adv.prepa.kpis": function (ctx) {
      return ctx.json("/api/adv/prepa").then(function (d) {
        var g = {};
        (d.groupes || []).forEach(function (x) { g[x.cle] = x.lignes; });
        if (!d.groupes) return erpCompte({});
        return erpCompte({
          preparable: g.preparable || 0, "en-cours": g.en_cours || 0, partiel: g.partiel || 0,
          attente: g.attente || 0, pretes: g.pretes || 0
        });
      });
    },
    "erp.direction.kpis": function (ctx) {
      return ctx.json("/api/erp/tdb/direction").then(function (d) {
        return erpEuros({
          "rentre-mois": d.rentre && d.rentre.mois, facturable: d.facturable && d.facturable.montant,
          "facture-mois": d.facture && d.facture.mois, carnet: d.carnet && d.carnet.montant
        });
      });
    },
    "erp.direction.hier": function (ctx) {
      return ctx.json("/api/erp/tdb/direction").then(function (d) {
        var h = d.hier || {};
        var res = erpEuros({ montant: h.date ? h.montant : null });
        if (h.date && h.commandes != null) {
          res.valeurs.commandes = fNb0(h.commandes);
          res.nombres.commandes = Number(h.commandes);
        }
        if (h.date && h.moyenne_30j && h.montant != null) {
          var e = Math.round((h.montant / h.moyenne_30j - 1) * 100);
          res.valeurs.ecart = (e >= 0 ? "+" : "") + e + " %";
          res.nombres.ecart = e;
        }
        return res;
      });
    },
    "erp.achats.kpis": function (ctx) {
      return ctx.json("/api/erp/tdb/achats").then(function (d) {
        var o = d.ouvertes || null;
        return erpCompte({
          ouvertes: o && o.commandes, semaine: o && o.semaine && o.semaine.commandes,
          retard: o && o.retard && o.retard.commandes, receptions: d.receptions && d.receptions.lignes
        });
      });
    },

    /* ── Maintenance (app/web/maintenance_page.py) ─────────────────────
       Le calcul des statuts vit côté serveur (app/services/maintenance_statuts.py),
       traduction exacte de celui de la page. Sans machine ni catégorie
       capturées (widget antérieur), le serveur prend ses défauts. */
    "maintenance.statuts": function (ctx) {
      var q = new URLSearchParams();
      if (ctx.params.get("bloc_machine")) q.set("machine", ctx.params.get("bloc_machine"));
      if (ctx.params.get("bloc_categorie")) q.set("categorie", ctx.params.get("bloc_categorie"));
      return ctx.json("/api/maintenance/statuts?" + q.toString()).then(function (d) {
        var v = d.valeurs || {};
        var t = {};
        Object.keys(v).forEach(function (k) { t[k] = String(v[k]); });
        return r(t, v);
      }, function (e) {
        // Machine supprimée ou désactivée : l'indicateur suit son objet.
        if (e && e.status === 404) return { introuvable: true };
        throw e;
      });
    },

    /* Analyse des alertes (static/maintenance_analyse.js) : le bandeau d'une
       alerte, calculé par le serveur sur la période capturée. */
    "maintenance.alertes.synthese": function (ctx) {
      var q = new URLSearchParams();
      q.set("alerte", ctx.objet);
      var per = ctx.params.get("bloc_periode") || "last30";
      if (per === "dates" && ctx.params.get("bloc_du")) {
        q.set("du", ctx.params.get("bloc_du"));
        q.set("au", ctx.params.get("bloc_au") || ctx.params.get("bloc_du"));
      } else {
        q.set("periode", per);
      }
      if (ctx.params.get("bloc_ctrl_machine")) q.set("machine", ctx.params.get("bloc_ctrl_machine"));
      return ctx.json("/api/maintenance/alertes/stats?" + q.toString()).then(function (d) {
        var a = ((d && d.alertes) || [])[0];
        if (!a) return { introuvable: true };
        var s = a.synthese || {};
        function p(v) { return v == null ? "—" : Number(v).toLocaleString("fr-FR", { maximumFractionDigits: 1 }) + " %"; }
        return r({ "validations": fNb0(s.validations), "taux-nc": p(s.taux_nc), "remplissage": p(s.remplissage) },
                 { "validations": s.validations || 0, "taux-nc": s.taux_nc || 0, "remplissage": s.remplissage || 0 });
      });
    },

    /* ── Gestionnaire de tâches (app/web/taches_page.py) ─────────────── */
    "taches.compteurs": function (ctx) {
      return Promise.all([
        ctx.json("/api/taches/badge").catch(function () { return {}; }),
        ctx.json("/api/taches/stats").catch(function () { return {}; })
      ]).then(function (x) {
        var b = x[0] || {}, st = x[1] || {};
        var v = {
          "mes-taches": Number(b.count || 0), "mes-retards": Number(b.en_retard || 0),
          "en-retard": Number(st.en_retard || 0), "non-assignees": Number(st.non_assignees || 0)
        };
        var t = {};
        Object.keys(v).forEach(function (k) { t[k] = String(v[k]); });
        return r(t, v);
      });
    },

    /* ── MyQualité › Non-conformités (app/web/qualite_page.py) ────────── */
    "qualite.nc.statuts": function (ctx) {
      return Promise.all([
        ctx.json("/api/qualite/nc"),
        ctx.json("/api/qualite/badges").catch(function () { return {}; })
      ]).then(function (x) {
        var ncs = Array.isArray(x[0]) ? x[0] : [];
        function n(st) { return ncs.filter(function (c) { return c.statut === st; }).length; }
        var v = {
          ouvertes: ncs.length - n("cloturee"),
          "a-relancer": ncs.filter(function (c) { return c.a_relancer; }).length,
          "en-analyse": n("en_analyse"),
          "action-corrective": n("action_corrective"), "en-verification": n("en_verification"),
          "non-lues": Number((x[1] || {}).nc_unread || 0)
        };
        var t = {};
        Object.keys(v).forEach(function (k) { t[k] = String(v[k]); });
        return r(t, v);
      });
    },

    /* ── Coffre RH › Notes de frais (app/web/rh_coffre_page.py) ──────── */
    "rh-coffre.ndf": function (ctx) {
      return ctx.json("/api/rh-coffre/ndf?statut=soumise").then(function (d) {
        var notes = (d && d.notes) || [];
        var tot = notes.reduce(function (t, n) { return t + (Number(n.montant_ttc) || 0); }, 0);
        return r({
          "a-valider": String(notes.length),
          montant: tot.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €"
        }, { "a-valider": notes.length, montant: Math.round(tot * 100) / 100 });
      });
    },

    /* ── Messagerie (app/web/messages_page.py) ─────────────────────────── */
    "messages.non-lus": function (ctx) {
      return ctx.json("/api/chat/channels").then(function (ch) {
        ch = Array.isArray(ch) ? ch : [];
        function nl(l) { return l.reduce(function (t, c) { return t + (Number(c.unread_count) || 0); }, 0); }
        var v = {
          "non-lus": nl(ch),
          directs: nl(ch.filter(function (c) { return c.type === "direct"; })),
          mentions: ch.filter(function (c) { return Number(c.mention_count) > 0; }).length
        };
        var t = {};
        Object.keys(v).forEach(function (k) { t[k] = String(v[k]); });
        return r(t, v);
      });
    },

    /* ── MyBAT (app/web/bat_page.py) ───────────────────────────────────── */
    "bat.statuts": function (ctx) {
      return ctx.json("/api/bat").then(function (rows) {
        rows = Array.isArray(rows) ? rows : [];
        function n(st) { return rows.filter(function (e) { return e.statut === st; }).length; }
        var v = { "a-faire": n("a_faire"), "en-attente": n("en_attente"), valides: n("valide") };
        var t = {};
        Object.keys(v).forEach(function (k) { t[k] = String(v[k]); });
        return r(t, v);
      });
    },

    /* ── MyAO (app/web/ao_page.py) ─────────────────────────────────────── */
    "ao.appels": function (ctx) {
      return ctx.json("/api/ao").then(function (all) {
        all = Array.isArray(all) ? all : [];
        var env = all.filter(function (a) { return a.statut === "envoyee"; });
        var v = {
          envoyees: env.length,
          brouillons: all.filter(function (a) { return a.statut === "brouillon"; }).length,
          reponses: env.reduce(function (t, a) { return t + (Number(a.nb_reponses) || 0); }, 0)
        };
        var t = {};
        Object.keys(v).forEach(function (k) { t[k] = String(v[k]); });
        return r(t, v);
      });
    },

    /* ── Calendrier (app/web/calendrier_page.py) ─────────────────────────
       Même comptage que majBlocAgenda() : un événement compte pour chaque
       jour qu'il couvre. Le filtre « par collègue » de la page n'est pas
       repris : tous les événements des calendriers capturés comptent. */
    "calendrier.agenda": function (ctx) {
      var cals = ctx.params.getAll("bloc_calendriers");
      var auj = new Date(), dem = new Date(); dem.setDate(auj.getDate() + 1);
      var j0 = iso(auj), j1 = iso(dem);
      if (!cals.length) return r({ aujourdhui: "0", demain: "0" }, { aujourdhui: 0, demain: 0 });
      var q = new URLSearchParams({ date_debut: j0, date_fin: j1, calendriers: cals.join(",") });
      return ctx.json("/api/calendrier/events?" + q.toString()).then(function (res) {
        var evs = Array.isArray(res) ? res : ((res && res.events) || []);
        function compte(j) {
          return evs.filter(function (ev) {
            var a = String(ev.debut || "").slice(0, 10), b = String(ev.fin || ev.debut || "").slice(0, 10);
            return a <= j && b >= j;
          }).length;
        }
        var v = { aujourdhui: compte(j0), demain: compte(j1) };
        return r({ aujourdhui: String(v.aujourdhui), demain: String(v.demain) }, v);
      });
    },

    /* ── Planning RH › Congés (app/web/planning_rh_page.py) ──────────── */
    "planning-rh.conges": function (ctx) {
      var scope = ctx.params.get("bloc_scope") === "rh" ? "rh" : "atelier";
      return ctx.json("/api/rh/conges" + (scope === "rh" ? "?scope=rh" : "")).then(function (d) {
        var cs = (d && d.conges) || [];
        var auj = iso(new Date());
        var v = {
          absents: cs.filter(function (c) { return c.statut !== "refuse" && c.date_debut <= auj && c.date_fin >= auj; }).length,
          "a-valider": cs.filter(function (c) { return c.statut === "pose"; }).length
        };
        return r({ absents: String(v.absents), "a-valider": String(v["a-valider"]) }, v);
      });
    },

    /* ── MyRH › Outil RH (app/web/compta_rh_outil_assets.py) ──────────────
       Mêmes règles que rhOutilEtatContrat() et rhOutilComplet() ; les listes
       suivies sont celles de RH_OUTIL_LISTES (formations, documents). */
    "compta.rh.contrats": function (ctx) {
      return Promise.all([ctx.json("/api/rh-outil/membres"), ctx.json("/api/rh-outil/services")]).then(function (x) {
        var list = (x[0] && x[0].membres) || [];
        var sv = x[1] || {};
        var sansFin = sv.contrats_sans_fin || [];
        var alerte = Number(sv.alerte_fin_contrat_jours) || 15;
        var auj = new Date(); auj.setHours(0, 0, 0, 0);
        function proche(m) {
          if (!m.contrat_type || sansFin.indexOf(m.contrat_type) !== -1 || !m.contrat_fin) return false;
          var r_ = String(m.contrat_fin).match(/^(\d{4})-(\d{2})-(\d{2})$/);
          if (!r_) return false;
          var j = Math.round((new Date(+r_[1], +r_[2] - 1, +r_[3]) - auj) / 86400000);
          return j <= alerte;
        }
        // Coché et, si le catalogue exige une pièce jointe, avec un fichier :
        // même règle que rhOutilRecu() dans la page.
        function recu(e) { return !!e.fait && (!e.piece_exigee || (e.pieces || []).length > 0); }
        function complet(m) {
          return ["formations", "documents"].every(function (cle) {
            var it = m[cle] || [];
            return it.length > 0 && it.every(function (e) {
              return recu(e) && (e.justificatifs || []).every(recu);
            });
          });
        }
        var v = {
          "fin-proche": list.filter(proche).length,
          "a-renseigner": list.filter(function (m) { return !m.contrat_type; }).length,
          incomplets: list.filter(function (m) { return !complet(m); }).length
        };
        var t = {};
        Object.keys(v).forEach(function (k) { t[k] = String(v[k]); });
        return r(t, v);
      });
    },

    /* ── Accueil › Atelier maintenant ──────────────────────────────────── */
    "portail.atelier.machine": function (ctx) {
      return ctx.json("/api/portail/atelier").then(function (d) {
        var ms = (d && d.machines) || [];
        var m = ms.filter(function (x) { return String(x.id) === String(ctx.objet); })[0];
        if (!m) return ms.length ? { introuvable: true } : r({});
        var lib = { prod: "En production", planifie: "Planifié, sans saisie", libre: "Libre" };
        var pct = m.avancement_pct;
        return r(
          { etat: lib[m.etat] || String(m.etat || ""), avancement: pct == null ? "" : String(pct) },
          { avancement: pct },
          { etat: m.ton || "neutre" }
        );
      });
    },

    /* ── MyProd › Production › Vue d'ensemble ──────────────────────────── */
    "prod.ensemble.machines": function (ctx) {
      return ctx.json("/api/production/machine-status").then(function (ms) {
        var n = ["C1", "C2"].filter(function (k) {
          return ms && ms[k] && (ms[k].statut_key || "eteinte") !== "eteinte";
        }).length;
        return r({ "en-marche": String(n) }, { "en-marche": n });
      });
    },
    "prod.ensemble.machine": function (ctx) {
      return ctx.json("/api/production/machine-status").then(function (ms) {
        var m = ms && ms[ctx.objet];
        if (!m) return r({ etat: "Éteinte" }, {}, { etat: "neutre" });
        // Une seule source à la fois (carte_etat, machine_suivi.py) : l'automate
        // par défaut, la saisie si le filtre « Source des données » le demande.
        var ct = m.carte || { etat: m.statut_label, ton: m.statut_ton, duree_min: m.duree_min };
        if (ct.saisie && ctx.params && ctx.params.get("bloc_source") === "saisie") ct = ct.saisie;
        var duree = ct.duree_min;
        var dossier = m.dossier && m.dossier.no_dossier ? String(m.dossier.no_dossier) : "";
        var notes = ct.note ? [{ texte: ct.note }] : [];
        var dureeTxt = duree == null || duree < 0 ? "" : duree < 1 ? "à l'instant"
          : (Math.floor(duree / 60) === 0 ? (duree % 60) + " min"
            : (duree % 60 === 0 ? Math.floor(duree / 60) + "h" : Math.floor(duree / 60) + "h " + (duree % 60) + "min"));
        return r({
          etat: ct.etat || "Éteinte",
          operateur: m.operateur || "",
          dossier: dossier,
          depuis: dureeTxt
        }, { depuis: duree }, { etat: ct.ton || "neutre" }, notes);
      });
    },
    "prod.ensemble.sanity": function (ctx) {
      return paramsProd(ctx).then(function (qs) {
        return ctx.json("/api/dashboard/historique?" + qs);
      }).then(function (d) {
        var sc = (d && d.sanity && d.sanity.score) || 0;
        return r({ score: String(sc) }, { score: sc });
      });
    },
    /* ── MyProd › Erreurs & Qualité (renderHist) : même API et mêmes
       filtres que la Vue d'ensemble ; les compteurs sont ceux des cartes. */
    "prod.erreurs.score": function (ctx) {
      return paramsProd(ctx).then(function (qs) {
        return ctx.json("/api/dashboard/historique?" + qs);
      }).then(function (d) {
        var s = (d && d.sanity) || {};
        var sc = Number(s.score || 0), j = Number(s.journees || 0);
        return r({ score: String(sc), mention: String(s.mention || ""), journees: String(j) },
                 { score: sc, journees: j }, { mention: s.ton || "neutre" });
      });
    },
    "prod.erreurs.kpis": function (ctx) {
      return paramsProd(ctx).then(function (qs) {
        return ctx.json("/api/dashboard/historique?" + qs);
      }).then(function (d) {
        d = d || {};
        var c = d.severity_counts || {};
        var v = {
          operations: Number(d.total_operations || 0), critique: Number(c.critique || 0),
          attention: Number(c.attention || 0), normal: Number(c.info || 0),
          erreurs: Number(d.saisie_errors_count || 0)
        };
        var t = {};
        Object.keys(v).forEach(function (k) { t[k] = fN(v[k]); });
        return r(t, v);
      });
    },
    "prod.ensemble.quantites": function (ctx) {
      return prodDashboard(ctx).then(function (d) {
        var p = d.produit || {};
        // Comme la page : « erreur saisie » au-dela du plafond, « — » sans valeur.
        var vit = d.vitesse_aberrante ? 0 : Number(d.vitesse_m_min || 0);
        return r({
          dossiers: fN(p.dossiers || 0),
          metrage: fN(p.metrage_m || 0) + " m",
          vitesse: d.vitesse_aberrante ? "erreur saisie" : (vit > 0 ? vit.toFixed(2) + " m/min" : "—")
        }, { dossiers: p.dossiers || 0, metrage: p.metrage_m || 0, vitesse: vit });
      });
    },
    "prod.ensemble.temps": function (ctx) {
      return prodDashboard(ctx).then(function (d) {
        var tt = d.temps_totaux || {};
        // Comme la page : la production affichée inclut les arrêts.
        var prod = Number(tt.production_min || 0) + Number(tt.arret_min || 0);
        return r({
          calage: fMin(tt.calage_min), production: fMin(prod), arrets: fMin(tt.arret_min)
        }, {
          calage: Math.round(Number(tt.calage_min || 0)), production: Math.round(prod),
          arrets: Math.round(Number(tt.arret_min || 0))
        });
      });
    },
    // Ligne « Saisie » du tableau par machine : mêmes sommes que _prodAggBy et
    // _pcLignes (mysifa_prod_core.js), sur les dossiers de la machine.
    "prod.ensemble.saisies-machine": function (ctx) {
      var nom = String(ctx.objet || "").trim(), fin = "";
      return periodeProd(ctx).then(function (p) {
        fin = p.to;
        var q = new URLSearchParams({ date_from: p.from, date_to: p.to });
        q.append("machine", nom);
        var t = new Date();
        var auj = t.getFullYear() + "-" + String(t.getMonth() + 1).padStart(2, "0") + "-" + String(t.getDate()).padStart(2, "0");
        return Promise.all([
          ctx.json("/api/dashboard/production?" + q.toString()),
          // Dossier qui tourne : son métrage n'est saisi qu'à la fin.
          !fin || fin >= auj ? ctx.json("/api/production/machine-status").catch(function () { return null; }) : null
        ]);
      }).then(function (x) {
        var d = x[0] || {}, s = { metrage: 0, marche: 0, arrets: 0, calage: 0 };
        (d.by_dossier || d.dossier_times || []).forEach(function (l) {
          if (String(l.machine == null ? "" : l.machine).trim() !== nom) return;
          s.metrage += Number(l.metrage_m || 0);
          s.marche += Number(l.temps_prod_min || 0);
          s.arrets += Number(l.temps_arret_min || 0);
          s.calage += Number(l.temps_calage_min || 0);
        });
        s.metrage = Math.round(s.metrage * 10) / 10;
        ["marche", "arrets", "calage"].forEach(function (k) { s[k] = Math.round(s[k]); });
        var enCours = Object.keys(x[1] || {}).some(function (k) {
          var m = x[1][k];
          return m && String(m.nom || "").trim() === nom && m.dossier && m.statut_key &&
            m.statut_key !== "eteinte" && m.statut_key !== "changement";
        });
        return r({ metrage: fN(s.metrage) + " m", marche: fMin(s.marche), arrets: fMin(s.arrets), calage: fMin(s.calage) },
          s, null, enCours ? [{ texte: "Dossier en cours compté à la fin" }] : []);
      });
    },
    // Tuiles de l'automate dans la carte machine : mêmes champs que _mstDirect
    // (mysifa_prod_core.js).
    "prod.ensemble.vitesse-machine": function (ctx) {
      return directMachine(ctx).then(function (d) {
        if (!d) return { introuvable: true };
        var v = d.vitesse ? d.vitesse.valeur : null, u = (d.vitesse && d.vitesse.unite) || "m/min";
        return r({
          vitesse: v == null ? "—" : fN(Math.round(v)) + " " + u, etat: d.etat_libelle || "",
          moyenne: d.vitesse_jour == null ? "—" : fN(d.vitesse_jour) + " m/min"
        }, { vitesse: v, moyenne: d.vitesse_jour }, { etat: d.etat_ton || "neutre" });
      });
    },
    "prod.ensemble.arrets-machine": function (ctx) {
      return directMachine(ctx).then(function (d) {
        if (!d) return { introuvable: true };
        var mn = function (s) { return Math.floor(Number(s || 0) / 60); };
        var connu = d.arrets_nb != null;
        return r({
          duree: connu ? fMin(mn(d.arrets_s)) : "—", nombre: connu ? String(d.arrets_nb) : "—",
          "sans-cause": connu ? String(d.arrets_sans_cause || 0) : "—"
        }, {
          duree: connu ? mn(d.arrets_s) : null, nombre: d.arrets_nb, "sans-cause": d.arrets_sans_cause
        }, null, !connu ? (d.etat_libelle ? [{ texte: d.etat_libelle }] : [])
          : mn(d.micro_s) ? [{ texte: "Dont " + fMin(mn(d.micro_s)) + " de micro-arrêts" }] : []);
      });
    },
    // Données de l'automate : mêmes valeurs que _pmBloc (mysifa_prod_core.js).
    "prod.ensemble.donnees-machine": function (ctx) {
      return periodeProd(ctx).then(function (p) {
        var q = new URLSearchParams({ date_from: p.from, date_to: p.to });
        q.append("machine", String(ctx.objet || ""));
        return ctx.json("/api/machine/periode?" + q.toString());
      }).then(function (d) {
        var m = ((d && d.machines) || [])[0];
        if (!m) return r({ metrage: "—", vitesse: "—", marche: "—", arrets: "—", calage: "—" });
        var t = m.totaux, mn = function (s) { return Math.round(Number(s || 0) / 60); };
        return r({
          metrage: t.metres == null ? "—" : fN(t.metres) + " m",
          vitesse: t.vitesse == null ? "—" : fN(t.vitesse) + " m/min",
          marche: fMin(mn(t.marche_s)), arrets: fMin(mn(t.arret_s)), calage: fMin(mn(t.calage_s))
        }, {
          metrage: t.metres || 0, vitesse: t.vitesse || 0,
          marche: mn(t.marche_s), arrets: mn(t.arret_s), calage: mn(t.calage_s)
        });
      });
    },
    // MyProd › Outils › Vue générale (mysifa_prod_outils.js, refsMachine).
    "prod.outils.machine": function (ctx) {
      return outilsEnPlace(ctx).then(function (ms) {
        var m = ms.filter(function (x) { return x.machine === String(ctx.objet || ""); })[0];
        return m ? r({ outils: outilsRefsMachine(m) }) : { introuvable: true };
      });
    },
    "prod.of.a-traiter": function (ctx) {
      return ctx.json("/api/admin/of-link-pending/count").then(function (d) {
        var v = { total: Number(d && d.count || 0), mappings: Number(d && d.ambigus || 0), "sans-of": Number(d && d.sans_of || 0) };
        var t = {};
        Object.keys(v).forEach(function (k) { t[k] = String(v[k]); });
        return r(t, v);
      });
    },
    // prod.ensemble.par-* : regroupements calculés dans la page
    // (_prodAggBy, hors repiquage) — chargement de page en attendant.
  };

  /* ── Séries par jour (tendance, mini-courbe, grand format) ─────────────
     Une série rend { jours: {"AAAA-MM-JJ": {cle: nombre}}, quotidien,
     tendances: {cle: {actuel, precedent, libelle}}, du, au } (du / au : la
     période capturée). Elle s'additionne jour
     par jour (registre : series=). La tendance compare la période capturée à
     la précédente de même durée, calculée sur la même série des deux côtés. */
  function jourIso(d) { return iso(d); }
  function decaler(isoJ, n) {
    var d = new Date(isoJ + "T12:00:00"); d.setDate(d.getDate() + n); return jourIso(d);
  }
  function ecartJours(a, b) {
    return Math.round((new Date(b + "T12:00:00") - new Date(a + "T12:00:00")) / 86400000);
  }
  // Période précédente, mêmes raccourcis que periodeProd().
  function periodePrecedente(cle, p) {
    var n = ecartJours(p.from, p.to) + 1;
    if (cle === "thisMonth") {
      var f = new Date(p.from + "T12:00:00"), t = new Date(p.to + "T12:00:00");
      var d0 = new Date(f.getFullYear(), f.getMonth() - 1, 1, 12);
      var fin = new Date(f.getFullYear(), f.getMonth(), 0, 12);
      var d1 = new Date(f.getFullYear(), f.getMonth() - 1, Math.min(t.getDate(), fin.getDate()), 12);
      return { from: jourIso(d0), to: jourIso(d1), libelle: "vs même période du mois dernier" };
    }
    if (cle === "prevMonth") {
      var g = new Date(p.from + "T12:00:00");
      return { from: jourIso(new Date(g.getFullYear(), g.getMonth() - 1, 1, 12)),
               to: jourIso(new Date(g.getFullYear(), g.getMonth(), 0, 12)), libelle: "vs mois précédent" };
    }
    if (cle === "last7" || cle === "last30") {
      return { from: decaler(p.from, -n), to: decaler(p.from, -1), libelle: "vs " + n + " jours précédents" };
    }
    if (cle === "dates") return { from: decaler(p.from, -n), to: decaler(p.from, -1), libelle: "vs période précédente" };
    // Hier, aujourd'hui : le jour travaillé précédent, trouvé dans la série.
    return { jourTravaille: true, from: decaler(p.from, -45), to: decaler(p.from, -1), libelle: "vs jour travaillé précédent" };
  }

  function somme(jours, du, au, cle) {
    var t = 0, vu = false;
    Object.keys(jours).forEach(function (j) {
      if (j >= du && j <= au && jours[j][cle] != null) { t += jours[j][cle]; vu = true; }
    });
    return vu ? t : null;
  }

  function serieProd(ctx, lire) {
    var cleP = ctx.params.get("bloc_periode") || "yesterday";
    return periodeProd(ctx).then(function (p) {
      var prec = periodePrecedente(cleP, p);
      var auj = iso(new Date());
      var du = [prec.from, decaler(auj, -29)].sort()[0];
      var q = new URLSearchParams();
      ctx.params.getAll("bloc_machine").forEach(function (m) { q.append("machine", m); });
      q.set("date_from", du);
      q.set("date_to", auj);
      return ctx.json("/api/dashboard/production?" + q.toString()).then(function (d) {
        var jours = {};
        ((d && d.by_day) || []).forEach(function (row) {
          if (row && /^\d{4}-\d{2}-\d{2}$/.test(String(row.key))) jours[row.key] = lire(row);
        });
        var cles = Object.keys(lire({}));
        var tendances = {};
        var pDu = prec.from, pAu = prec.to;
        if (prec.jourTravaille) {
          var avant = Object.keys(jours).filter(function (j) { return j < p.from; }).sort();
          if (!avant.length) return { jours: jours, quotidien: true, tendances: {}, du: p.from, au: p.to };
          pDu = pAu = avant[avant.length - 1];
        }
        cles.forEach(function (k) {
          var a = somme(jours, p.from, p.to, k), b = somme(jours, pDu, pAu, k);
          if (a != null && b) tendances[k] = { actuel: a, precedent: b, libelle: prec.libelle };
        });
        // du / au : la période capturée, que le grand format suit dès 7 jours.
        return { jours: jours, quotidien: p.from === p.to, tendances: tendances, du: p.from, au: p.to };
      });
    });
  }

  // Mesures en direct d'une machine reliée à un automate, suivie par son nom ;
  // null si elle n'en a plus.
  function directMachine(ctx) {
    return ctx.json("/api/production/machine-status").then(function (ms) {
      var m = Object.keys(ms || {}).map(function (k) { return ms[k]; }).filter(function (x) {
        return x && x.direct && String(x.nom || "").trim() === String(ctx.objet || "").trim();
      })[0];
      return m ? m.direct : null;
    });
  }
  function journeeMachine(ctx) {
    return ctx.json("/api/machine/journee?" + new URLSearchParams({ machine: String(ctx.objet || "") }).toString());
  }

  var SERIES = {
    // Même agrégat by_day que le tableau « Par jour » de la Vue d'ensemble.
    "prod.ensemble.quantites": function (ctx) {
      return serieProd(ctx, function (row) { return { metrage: Number(row.metrage_m || 0) }; });
    },
    // Comme la page : la production affichée inclut les arrêts.
    "prod.ensemble.temps": function (ctx) {
      return serieProd(ctx, function (row) {
        return {
          calage: Math.round(Number(row.calage_min || 0)),
          production: Math.round(Number(row.prod_min || 0) + Number(row.arret_min || 0)),
          arrets: Math.round(Number(row.arret_min || 0))
        };
      });
    }
  };

  /* ── Listes (grand format) ─────────────────────────────────────────────
     Une liste rend { lignes: [{libelle, detail, ratio}], total }. ratio
     (0 à 1) dessine une barre de remplissage. Lignes et mises en forme sont
     celles de la page ; seul l'ordre peut différer (le plus urgent d'abord). */
  // MyStock (mysifa_stock_modals.js) : mpUniteNom / mpUniteShort / mpStockLine.
  function mpUniteCourte(cat) {
    var c = String(cat || "").toLowerCase();
    if (c === "frontal" || c === "glassine" || c === "complexe") return "bob.";
    if (c === "adhesif") return "kg";
    if (c === "autre") return "u.";
    return "pal.";
  }
  function fN0(n) { return Number(n || 0).toLocaleString("fr-FR"); }
  // MyExpé (expe_assets.py) : date d'enlèvement en jj/mm.
  function jjmm(v) {
    var m = String(v || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
    return m ? m[3] + "/" + m[2] : "";
  }

  /* ── Journée en cours (grand format) ───────────────────────────────────
     Rend { points: [{h, v}], fin } : une valeur par quart d'heure, 0 à
     l'arrêt, null sans donnée. */
  var JOURNEES = {
    "prod.ensemble.vitesse-machine": function (ctx) {
      return journeeMachine(ctx).then(function (d) {
        return { points: ((d && d.quarts) || []).map(function (q) { return { h: q.heure, v: q.vitesse }; }), fin: d && d.fin };
      });
    }
  };

  var LISTES = {
    // Arrêts du poste, le plus long d'abord ; la barre compare au plus long.
    "prod.ensemble.arrets-machine": function (ctx) {
      return journeeMachine(ctx).then(function (d) {
        var a = (d && d.arrets) || [], max = a.length ? a[0].duree_s : 0;
        return {
          lignes: a.map(function (x) {
            var mn = Math.floor(x.duree_s / 60);
            return { libelle: x.debut + " · " + (x.cause || (x.en_cours ? "En cours" : x.a_qualifier ? "Sans cause" : "Arrêt court")),
                     detail: mn < 1 ? "< 1 min" : fMin(mn), ratio: max ? x.duree_s / max : null };
          }),
          total: a.length
        };
      });
    },
    // MyProd › Outils › Vue générale : la carte machine, un outil par ligne.
    "prod.outils.machine": function (ctx) {
      return outilsEnPlace(ctx).then(function (ms) {
        return outilsLignes(ms.filter(function (x) { return x.machine === String(ctx.objet || ""); }));
      });
    },
    // Comme buildDashboardAlertes : « stock / min. seuil », la plus basse d'abord.
    "stock.dashboard.reappro": function (ctx) {
      return ctx.json("/api/stock/dashboard").then(function (d) {
        var l = (d.alertes_mp || []).map(function (a) {
          var u = mpUniteCourte(a.categorie), q = Number(a.quantite || 0), sl = Number(a.seuil_alerte || 0);
          return {
            libelle: (a.reference || "") + " — " + (a.designation || ""),
            detail: fN0(q) + " " + u + " / min. " + fN0(sl) + " " + u,
            ratio: sl > 0 ? Math.max(0, Math.min(1, q / sl)) : null
          };
        });
        l.sort(function (x, y) { return (x.ratio == null ? 2 : x.ratio) - (y.ratio == null ? 2 : y.ratio); });
        return { lignes: l, total: l.length };
      });
    },
    // Comme la liste des NC (qualite_nc_assets.py) : les NC à faire avancer d'abord,
    // la plus en retard en tête, puis la plus grave.
    "qualite.nc.statuts": function (ctx) {
      return ctx.json("/api/qualite/nc").then(function (ncs) {
        var ST = { ouverte: "Ouverte", en_analyse: "En analyse", action_corrective: "Action corrective", en_verification: "En vérification" };
        var GR = { mineure: "Mineure", majeure: "Majeure", critique: "Critique" };
        var RANG = { critique: 0, majeure: 1, mineure: 2 };
        var l = (Array.isArray(ncs) ? ncs : []).filter(function (c) { return c.statut !== "cloturee"; });
        l.sort(function (a, b) {
          return ((b.a_relancer ? 1 : 0) - (a.a_relancer ? 1 : 0)) ||
            ((b.jours_sans_action || 0) - (a.jours_sans_action || 0)) * (a.a_relancer && b.a_relancer ? 1 : 0) ||
            ((RANG[a.gravite] == null ? 3 : RANG[a.gravite]) - (RANG[b.gravite] == null ? 3 : RANG[b.gravite])) ||
            String(a.date_nc || a.created_at || "").localeCompare(String(b.date_nc || b.created_at || ""));
        });
        return {
          lignes: l.map(function (c) {
            return { libelle: (c.client_fournisseur || c.titre || c.numero || "") + (c.ref_client ? " · " + c.ref_client : ""),
                     detail: [c.a_relancer ? "À faire avancer · " + c.jours_sans_action + " j" : "",
                              c.derniere_etape ? c.derniere_etape.texte : "", GR[c.gravite] || c.gravite].filter(Boolean).join(" · ") };
          }),
          total: l.length
        };
      });
    },
    // Comme bat_page.py (statutLabel, STATUT_RANK) : à faire d'abord.
    "bat.statuts": function (ctx) {
      return ctx.json("/api/bat").then(function (rows) {
        var LIB = { a_faire: "À faire", en_attente: "En attente" }, RANG = { a_faire: 0, en_attente: 1 };
        var l = (Array.isArray(rows) ? rows : []).filter(function (e) { return e.statut in LIB; });
        l.sort(function (a, b) { return RANG[a.statut] - RANG[b.statut] || String(a.updated_at || "").localeCompare(String(b.updated_at || "")); });
        return {
          lignes: l.map(function (e) {
            return { libelle: (e.numero_client || "") + "/" + (e.numero_article || ""), detail: LIB[e.statut] + (e.updated_at ? " · " + jjmm(e.updated_at) : "") };
          }),
          total: l.length
        };
      });
    },
    // Comme rh_coffre_page.py : employé, date et montant TTC, la plus ancienne d'abord.
    "rh-coffre.ndf": function (ctx) {
      return ctx.json("/api/rh-coffre/ndf?statut=soumise").then(function (d) {
        var l = ((d && d.notes) || []).slice().sort(function (a, b) { return String(a.date_frais || "").localeCompare(String(b.date_frais || "")); });
        return {
          lignes: l.map(function (n) {
            var m = (Number(n.montant_ttc) || 0).toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";
            return { libelle: n.employe_nom || "—", detail: [n.categorie || "", jjmm(n.date_frais), m].filter(Boolean).join(" · ") };
          }),
          total: l.length
        };
      });
    },
    // Absents aujourd'hui, même règle que la source (congé non refusé couvrant le jour).
    "planning-rh.conges": function (ctx) {
      var scope = ctx.params.get("bloc_scope") === "rh" ? "rh" : "atelier";
      return ctx.json("/api/rh/conges" + (scope === "rh" ? "?scope=rh" : "")).then(function (d) {
        var auj = iso(new Date());
        var l = ((d && d.conges) || []).filter(function (c) { return c.statut !== "refuse" && c.date_debut <= auj && c.date_fin >= auj; });
        l.sort(function (a, b) { return String(a.date_fin).localeCompare(String(b.date_fin)); });
        return {
          lignes: l.map(function (c) {
            return { libelle: c.user_nom || "—", detail: "Jusqu'au " + jjmm(c.date_fin) + (c.statut === "pose" ? " · à valider" : "") };
          }),
          total: l.length
        };
      });
    },
    // Fins de contrat proches ou dépassées, la plus proche d'abord.
    "compta.rh.contrats": function (ctx) {
      return Promise.all([ctx.json("/api/rh-outil/membres"), ctx.json("/api/rh-outil/services")]).then(function (x) {
        var proche = contratProche(x[1] || {});
        var l = ((x[0] && x[0].membres) || []).filter(proche);
        l.sort(function (a, b) { return String(a.contrat_fin).localeCompare(String(b.contrat_fin)); });
        return {
          lignes: l.map(function (m) {
            return { libelle: m.nom || "—", detail: (m.contrat_type || "") + " · fin " + jjmm(m.contrat_fin) + "/" + String(m.contrat_fin).slice(0, 4) };
          }),
          total: l.length
        };
      });
    },
    // Envois du filtre capturé, le plus pressé d'abord (date visée).
    "expe.pilotage.envois": function (ctx) {
      return ctx.json("/api/expe/pilotage").then(function (d) {
        var LIB = { retard: "En retard", urgent: "Urgent", a_commander: "À programmer", parti: "Parti" };
        var l = envoisFiltres(d, ctx).slice();
        l.sort(function (a, b) { return String(a.date_cible || "9").localeCompare(String(b.date_cible || "9")); });
        return {
          lignes: l.map(function (e) {
            return { libelle: e.client || "—", detail: [LIB[e.alerte] || "", e.date_cible ? "visé " + jjmm(e.date_cible) : ""].filter(Boolean).join(" · ") };
          }),
          total: l.length
        };
      });
    },
    // Appels envoyés, avec leurs réponses ; l'échéance la plus proche d'abord.
    "ao.appels": function (ctx) {
      return ctx.json("/api/ao").then(function (all) {
        var l = (Array.isArray(all) ? all : []).filter(function (a) { return a.statut === "envoyee"; });
        l.sort(function (a, b) { return String(a.date_limite || "9").localeCompare(String(b.date_limite || "9")); });
        return {
          lignes: l.map(function (a) {
            var n = Number(a.nb_reponses) || 0, t = Number(a.nb_fournisseurs) || 0;
            return { libelle: [a.reference, a.titre].filter(Boolean).join(" — ") || "—",
                     detail: n + "/" + t + " réponse" + (n > 1 ? "s" : "") + (a.date_limite ? " · limite " + jjmm(a.date_limite) : ""),
                     ratio: t ? n / t : null };
          }),
          total: l.length
        };
      });
    },
    // Matières de la tuile, celles sous le seuil d'abord (même rapprochement que la source).
    "stock.matieres.categorie": function (ctx) {
      return ctx.json("/api/stock/matieres").then(function (list) {
        var items = matieresDeCategorie(list, ctx.objet) || [];
        var l = items.slice().sort(function (a, b) { return (b.en_alerte ? 1 : 0) - (a.en_alerte ? 1 : 0); });
        return {
          lignes: l.map(function (m) {
            var u = mpUniteCourte(m.categorie);
            return { libelle: (m.reference || "") + " — " + (m.designation || ""),
                     detail: fN0(m.quantite != null ? m.quantite : m.stock_total) + " " + u + (m.seuil_alerte ? " / min. " + fN0(m.seuil_alerte) + " " + u : ""),
                     ratio: m.en_alerte && Number(m.seuil_alerte) > 0 ? Math.max(0, Math.min(1, Number(m.quantite || 0) / Number(m.seuil_alerte))) : null };
          }),
          total: l.length
        };
      });
    },
    // Comme renderExpeSuiviDeparts : client, transporteur, date, palettes.
    "expe.departs.programmes": function (ctx) {
      return ctx.json("/api/expe/departs/jour").then(function (rows) {
        rows = Array.isArray(rows) ? rows : [];
        var l = rows.map(function (r_) {
          var det = [r_.transporteur || "", jjmm(r_.date_enlevement),
                     r_.nb_palette != null ? r_.nb_palette + " pal." : ""].filter(Boolean).join(" · ");
          return { libelle: r_.client || "—", detail: det, ratio: null };
        });
        return { lignes: l, total: l.length };
      });
    }
  };

  window.MySifaBlocsSources = SOURCES;
  window.MySifaBlocsSeries = SERIES;
  window.MySifaBlocsListes = LISTES;
  window.MySifaBlocsJournees = JOURNEES;
})();
