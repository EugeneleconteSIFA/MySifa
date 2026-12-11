/*
 * MySifa — Planning › Stock matière.
 *
 * Besoin du responsable industriel (décembre 2026) : en construisant le
 * planning, voir si la bobine d'un dossier sera encore en stock QUAND il
 * passera, une fois servis les dossiers placés avant lui, toutes machines
 * confondues ; chercher une matière (stock libre, emplacements, prix) sans
 * ouvrir MyStock ; voir les bobines commandées aux fournisseurs et pas encore
 * reçues (miroir RVGI), par matière et en liste.
 *
 * Les chiffres viennent de /api/planning/stock-matiere
 * (app/services/planning_stock_matiere.py), qui reprend le calcul de Besoins
 * matières. Ce fichier n'en refait qu'une chose : la projection pendant un
 * glisser-déposer, pour annoncer l'effet d'un déplacement AVANT de lâcher.
 * Les règles sont les mêmes que côté serveur (psmEtat ↔ _etat).
 *
 * Chargé AVANT le script principal du Planning : il ne fait que déclarer.
 * S, MID, CAN_EDIT, apiAbs, escHtml, escAttr, render(), renderTL(),
 * ordreAvecBloc(), showToast() appartiennent au script principal et ne sont
 * lus qu'à l'appel.
 */
window.PSM = {
  acces: false,
  actif: false,
  data: null,
  achats: null,
  chargement: null,
  apercuCle: "",
  rech: { tri: {}, grp: {}, q: "", res: null, charge: false, timer: null, seq: 0, onglet: "dossiers", filtreD: "", filtre: "", cat: "", cats: null },
};

const PSM_CLE_PREF = "mysifa.planning.stock";
const PSM_PAS_DE_CALCUL = { non_associee: "matière non associée", incalculable: "métrage non calculable", sans_laize: "laize inconnue", stock_inconnu: "stock non convertible" };

function psmM(v) {
  if (v == null || isNaN(v)) return "—";
  return Math.round(Number(v)).toLocaleString("fr-FR") + " m";
}
function psmPrix(v) {
  if (v == null || isNaN(v)) return "—";
  return Number(v).toLocaleString("fr-FR", { minimumFractionDigits: 3, maximumFractionDigits: 3 }) + " €/m²";
}
function psmLaize(mm) {
  return mm ? Math.round(Number(mm)) + " mm" : "laize ?";
}

/* ── Chargement ────────────────────────────────────────────────────── */

// Appelé à la fin de load() : le planning vient de changer (réordonnancement,
// ajout, saisie), la projection doit suivre.
async function psmApresChargement() {
  if (!PSM.acces) {
    try {
      const r = await apiAbs("/api/planning/stock-matiere/acces");
      PSM.acces = !!(r && r.acces);
    } catch (_) {
      PSM.acces = false;
    }
    if (!PSM.acces) return;
    if (!PSM._prefLue) {
      PSM._prefLue = true;
      if (!PSM._urlDit) {
        try { PSM.actif = localStorage.getItem(PSM_CLE_PREF) === "1"; } catch (_) {}
      }
      // « OF et fiches » occupe déjà le pied des dossiers.
      if (window.PCO && PCO.actif) PSM.actif = false;
    }
    render();
  }
  if (PSM.actif) await psmCharger();
}

async function psmCharger() {
  if (PSM.chargement) return PSM.chargement;
  PSM.chargement = (async () => {
    try {
      const [data, achats] = await Promise.all([
        apiAbs("/api/planning/stock-matiere"),
        apiAbs("/api/planning/stock-matiere/achats").catch(() => null),
      ]);
      PSM.data = data;
      PSM.achats = achats;
      // Onglet Besoins ouvert : le planning vient de changer, ses totaux aussi.
      if (document.getElementById("psm-rech") && PSM.rech.onglet === "besoins") psmChargerBesoins();
      psmCompteDossiers();
      if (document.getElementById("psm-rech") && PSM.rech.onglet === "dossiers") psmDossiersRendu();
      if (document.getElementById("psm-rech") && PSM.rech.onglet === "recherche") psmRechercheRendu();
    } catch (e) {
      PSM.data = null;
      showToast("Stock matière indisponible.", "danger");
    } finally {
      PSM.chargement = null;
    }
    psmAppliquerClasse();
    renderTL();
  })();
  return PSM.chargement;
}

function psmAppliquerClasse() {
  document.body.classList.toggle("psm-on", !!(PSM.actif && PSM.data));
}

async function psmBasculer() {
  PSM.actif = !PSM.actif;
  try { localStorage.setItem(PSM_CLE_PREF, PSM.actif ? "1" : "0"); } catch (_) {}
  if (PSM.actif && typeof pcoEteindre === "function") pcoEteindre();
  psmAppliquerClasse();
  render();
  psmBoutonsEtat();
  if (typeof planningSyncUrl === "function") planningSyncUrl();
  if (PSM.actif) await psmCharger();
}

// Retour du navigateur : l'adresse a pu allumer ou éteindre le stock matière.
function psmApresRetour() {
  psmAppliquerClasse();
  render();
  if (PSM.actif && PSM.acces && !PSM.data) psmCharger();
}

/* ── Barre d'outils ────────────────────────────────────────────────── */

// Un seul bouton « Matière » (retour du 07/12/2026 : Stock matière, Matières
// et Besoins faisaient trois boutons pour un même sujet). Il ouvre et masque
// le panneau de droite ; le stock affiché sur les dossiers s'allume DANS le
// panneau (« Sur le planning »).
function psmBoutonsHtml() {
  if (!PSM.acces) return "";
  const on = !!document.getElementById("psm-rech");
  return `<button type="button" class="psm-btn${on ? " psm-btn-on" : ""}" id="psm-rech-btn" onclick="psmRechercheOuvrir(this)" aria-pressed="${on ? "true" : "false"}"
      title="Matières du planning : dossiers, besoins, recherche, commandes">${psmIcone("layers")} Matière</button>`;
}

function psmIcone(nom) {
  const d = nom === "search"
    ? '<circle cx="11" cy="11" r="7"></circle><path d="m20 20-4-4"></path>'
    : nom === "link"
    ? '<path d="M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1"></path><path d="M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1"></path>'
    : nom === "flag"
    ? '<path d="M4 22V4"></path><path d="M4 4h12l-2 4 2 4H4"></path>'
    : nom === "list"
    ? '<path d="M8 6h13M8 12h13M8 18h13"></path><path d="M3 6h.01M3 12h.01M3 18h.01"></path>'
    : '<path d="m12 3 9 5-9 5-9-5 9-5Z"></path><path d="m3 13 9 5 9-5"></path>';
  return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
}

/* ── Jauge sur le dossier ──────────────────────────────────────────── */

function psmLignePrincipale(d) {
  if (!d || !d.lignes || !d.lignes.length) return null;
  return d.lignes.find(l => l.kind === "support") || d.lignes[0];
}

// Ce que dit une ligne : classe de couleur, texte court, remplissage, titre.
function psmVue(li) {
  if (!li) return null;
  const etat = li.etat || "stock_inconnu";
  if (PSM_PAS_DE_CALCUL[etat]) {
    return { cls: "na", txt: PSM_PAS_DE_CALCUL[etat], pct: 0 };
  }
  const st = (PSM.data && PSM.data.stocks && PSM.data.stocks[li.cle]) || {};
  const initial = Number(st.stock_ml) || 0;
  const apres = Number(li.apres);
  let txt, pct;
  if (etat === "manque") {
    txt = "manque " + psmM(-apres);
    pct = 100;
  } else {
    txt = "reste " + psmM(apres);
    pct = initial > 0 ? Math.max(4, Math.min(100, (apres / initial) * 100)) : 0;
  }
  return { cls: etat, txt: psmLaize(li.laize_mm) + " · " + txt, pct };
}

// Commandes fournisseurs ouvertes sur une bobine (matière + laize).
function psmAchatsPour(cle) {
  if (!cle || !PSM.achats || !PSM.achats.lignes) return [];
  return PSM.achats.lignes.filter(a => a.cle === cle);
}

// La première commande attendue au plus tard le jour où le dossier passe.
// Une commande en retard compte : elle est attendue, pas annulée.
function psmAchatAvant(li, d) {
  const jour = String((d && d.planned_start) || "9999").slice(0, 10);
  return psmAchatsPour(li && li.cle).find(a => !a.livraison || a.livraison <= jour) || null;
}

function psmJourCourt(iso) {
  const p = String(iso || "").slice(0, 10).split("-");
  return p.length === 3 ? p[2] + "/" + p[1] : "date ?";
}

function psmSlotHtml(s) {
  if (!PSM.actif || !PSM.data || !s) return "";
  const d = PSM.data.dossiers[String(s.entry_id)];
  const li = psmLignePrincipale(d);
  const v = psmVue(li);
  if (!v) return "";
  if (v.cls === "manque" || v.cls === "juste") {
    const a = psmAchatAvant(li, d);
    if (a) v.txt += " · cde " + psmJourCourt(a.livraison);
  }
  return `<div class="psm-foot psm-${v.cls}"><span class="psm-txt">${escHtml(v.txt)}</span><span class="psm-bar"><span class="psm-fill" style="width:${v.pct.toFixed(0)}%"></span></span></div>`;
}

/* ── Infobulle ─────────────────────────────────────────────────────── */

function psmTipHtml(eid) {
  if (!PSM.actif || !PSM.data || eid == null) return "";
  const d = PSM.data.dossiers[String(eid)];
  if (!d || !(d.lignes || []).length) return "";
  const lignes = d.lignes.map(li => {
    const v = psmVue(li);
    const st = (PSM.data.stocks || {})[li.cle] || {};
    const calc = !PSM_PAS_DE_CALCUL[li.etat];
    return `<div class="psm-tip-l">
      <div class="psm-tip-t"><span>${escHtml(li.libelle)} · ${escHtml(li.matiere || "—")} · ${escHtml(psmLaize(li.laize_mm))}</span></div>
      ${calc ? `<div class="psm-tip-g">
        <span>Besoin</span><b>${psmM(li.besoin)}</b>
        <span>Stock libre avant</span><b>${psmM(li.avant)}</b>
        <span>Après ce dossier</span><b class="psm-c-${escAttr(li.etat)}">${li.etat === "manque" ? "manque " + psmM(-li.apres) : psmM(li.apres)}</b>
        ${psmTipAchats(li)}
      </div>` : `<div class="psm-tip-na">${escHtml(v.txt)}</div>`}
    </div>`;
  }).join("");
  return `<div class="psm-tip"><span class="k">Stock matière au passage</span>${lignes}
    <div class="psm-tip-note">Stock MyStock moins ce que consomment les dossiers placés avant celui-ci, toutes machines. Les commandes fournisseurs ne sont pas comptées dans ce reste.</div></div>`;
}

function psmTipAchats(li) {
  const cdes = psmAchatsPour(li.cle);
  if (!cdes.length) return "";
  const total = cdes.reduce((t, a) => t + (Number(a.reste_ml) || 0), 0);
  const a = cdes[0];
  const quand = a.livraison ? psmJour(a.livraison) + (a.retard_j ? " (retard " + a.retard_j + " j)" : "") : "date non fixée";
  return `<span>Commandé</span><b>${psmM(total)}${cdes.length > 1 ? " · " + cdes.length + " lignes" : ""}</b>
    <span>Prochaine livraison</span><b class="${a.retard_j ? "psm-c-juste" : ""}">${escHtml(quand)} · ${psmM(a.reste_ml)}</b>`;
}

/* ── Projection pendant un glisser-déposer ─────────────────────────── */

function psmEtat(apres, ml) {
  if (apres < -0.5) return "manque";
  if (ml && apres < ml) return "juste";
  return "ok";
}

// Rejoue la projection avec un nouvel ordre pour la machine affichée. Les
// dossiers de cette machine reprennent, dans le nouvel ordre, les débuts
// prévus qu'ils occupent déjà : l'ordre relatif aux autres machines est donc
// approché, sans recalculer tout le calendrier.
function psmProjeter(idsMachine) {
  const D = PSM.data.dossiers;
  const ici = idsMachine.filter(id => D[String(id)]).map(String);
  const debuts = ici.map(id => D[id].planned_start || "9999").sort();
  const debut = {};
  ici.forEach((id, i) => { debut[id] = debuts[i]; });
  const ordre = PSM.data.ordre.map((id, i) => {
    const k = String(id);
    return { k, i, t: debut[k] || D[k].planned_start || "9999" };
  }).sort((a, b) => (a.t < b.t ? -1 : a.t > b.t ? 1 : a.i - b.i));
  const restant = {};
  const out = {};
  ordre.forEach(({ k }) => {
    out[k] = D[k].lignes.map(li => {
      if (!li.cle || PSM_PAS_DE_CALCUL[li.etat]) return li;
      if (!(li.cle in restant)) {
        const st = PSM.data.stocks[li.cle];
        restant[li.cle] = st ? st.stock_ml : 0;
      }
      const avant = restant[li.cle];
      if (avant == null) return li;
      const apres = avant - Number(li.besoin || 0);
      restant[li.cle] = apres;
      return { ...li, avant, apres, etat: psmEtat(apres, li.ml_bobine) };
    });
  });
  return out;
}

function psmApercuDrag(ev, target) {
  if (!PSM.actif || !PSM.data || !target || !_tlDragEid) {
    psmApercuMasquer();
    return;
  }
  const bloc = _tlBloc || [_tlDragEid];
  const eid = +target.dataset.eid;
  if (bloc.includes(eid)) { psmApercuMasquer(); return; }
  const idsBefore = (S.entries || []).map(e => e.id);
  const fromIdx = idsBefore.indexOf(bloc[0]);
  const toIdx = idsBefore.indexOf(eid);
  if (fromIdx < 0 || toIdx < 0) { psmApercuMasquer(); return; }
  const st = target.dataset.statut || "";
  const after = (st && st !== "attente") || fromIdx < toIdx;
  const ids = ordreAvecBloc(idsBefore, bloc, eid, after);
  if (!ids) { psmApercuMasquer(); return; }
  const cle = ids.join(",");
  if (cle !== PSM.apercuCle) {
    PSM.apercuCle = cle;
    PSM.apercuHtml = psmApercuContenu(psmProjeter(ids));
  }
  let el = document.getElementById("psm-apercu");
  if (!el) {
    el = document.createElement("div");
    el.id = "psm-apercu";
    el.setAttribute("role", "status");
    document.body.appendChild(el);
  }
  if (el._cle !== cle) { el.innerHTML = PSM.apercuHtml; el._cle = cle; }
  const w = el.offsetWidth || 300, h = el.offsetHeight || 80;
  let x = ev.clientX + 18, y = ev.clientY + 18;
  if (x + w > window.innerWidth - 8) x = ev.clientX - 18 - w;
  if (y + h > window.innerHeight - 8) y = ev.clientY - 18 - h;
  el.style.left = Math.max(8, x) + "px";
  el.style.top = Math.max(8, y) + "px";
}

function psmApercuContenu(proj) {
  const D = PSM.data.dossiers;
  const changes = [];
  Object.keys(proj).forEach(k => {
    proj[k].forEach((li, i) => {
      const av = D[k].lignes[i];
      if (!li.cle || PSM_PAS_DE_CALCUL[li.etat]) return;
      if (li.etat === av.etat && Math.abs((li.apres || 0) - (av.apres || 0)) < 1) return;
      if (li.etat === av.etat && li.etat === "ok") return;
      changes.push({ d: D[k], li, av });
    });
  });
  const poids = { manque: 0, juste: 1, ok: 2 };
  changes.sort((a, b) => (poids[a.li.etat] ?? 3) - (poids[b.li.etat] ?? 3));
  const txt = li => li.etat === "manque" ? "manque " + psmM(-li.apres) : "reste " + psmM(li.apres);
  const lignes = changes.slice(0, 5).map(c => `<div class="psm-ap-l">
      <b>${escHtml(c.d.reference || "—")}</b><span class="psm-ap-m">${escHtml((c.li.matiere || "") + " · " + psmLaize(c.li.laize_mm))}</span>
      <span class="psm-ap-v"><span class="psm-c-${escAttr(c.av.etat)}">${escHtml(txt(c.av))}</span> → <span class="psm-c-${escAttr(c.li.etat)}">${escHtml(txt(c.li))}</span></span>
    </div>`).join("");
  const plus = changes.length > 5 ? `<div class="psm-ap-plus">+ ${changes.length - 5} autre${changes.length - 5 > 1 ? "s" : ""}</div>` : "";
  return `<div class="psm-ap-t">Stock matière si le dossier est lâché ici</div>`
    + (lignes ? lignes + plus : `<div class="psm-ap-vide">Aucun dossier ne change d'état.</div>`);
}

function psmApercuMasquer() {
  PSM.apercuCle = "";
  const el = document.getElementById("psm-apercu");
  if (el) el.remove();
}
document.addEventListener("dragend", psmApercuMasquer, true);
document.addEventListener("drop", psmApercuMasquer, true);

/* ── Recherche d'une matière ───────────────────────────────────────── */

// La fenêtre Matières est une fenêtre du Planning comme les autres :
// `matieres=recherche`, `commandes` ou `besoins` dans l'adresse (planning_url.js),
// selon l'onglet. Le texte saisi n'y va pas : c'est une saisie en cours.
const PSM_ONGLETS = { dossiers: "Dossiers", besoins: "Besoins", recherche: "Chercher", commandes: "Commandes à venir" };

function psmRechercheOuvrir(btn, onglet) {
  let root = document.getElementById("psm-rech");
  if (root) {
    if (btn) psmRechercheFermer();
    else if (onglet && PSM_ONGLETS[onglet]) psmOnglet(onglet);
    return;
  }
  if (onglet && PSM_ONGLETS[onglet]) PSM.rech.onglet = onglet;
  btn = btn || document.getElementById("psm-rech-btn");
  root = document.createElement("div");
  root.id = "psm-rech";
  root.setAttribute("role", "dialog");
  root.setAttribute("aria-label", "Matières");
  root.innerHTML = `<div class="psm-rech-tabs" role="tablist">${Object.keys(PSM_ONGLETS).map(k =>
      `<button type="button" role="tab" class="psm-tab" data-onglet="${k}" onclick="psmOnglet('${k}')">${escHtml(PSM_ONGLETS[k])}<span class="psm-tab-n" data-n="${k}"></span></button>`).join("")}
      <button type="button" class="psm-switch" id="psm-stock-switch" onclick="psmBasculer()" role="switch"
        data-bulle="Afficher sur chaque dossier le stock de sa bobine après son passage"><i></i>Sur le planning</button></div>
    <div class="psm-rech-hdr">
      <label class="psm-rech-champ">${psmIcone("search")}
        <input type="text" id="psm-rech-q" autocomplete="off">
      </label>
      <button type="button" class="psm-rech-x" onclick="psmRechercheFermer()" aria-label="Fermer">×</button>
    </div>
    <div id="psm-rech-cats" class="psm-rech-cats" role="group" aria-label="Type de matière"></div>
    <div id="psm-rech-res" class="psm-rech-res"></div>`;
  // Panneau latéral droit, toute la hauteur (retour du 07/12/2026) : il reste
  // ouvert pendant qu'on déplace les dossiers, ses totaux suivent le planning.
  // Il se masque par ×, Échap ou un nouveau clic sur Matières / Besoins.
  root.className = "psm-side";
  document.body.appendChild(root);
  requestAnimationFrame(() => root.classList.add("psm-side-vu"));
  // La molette au-dessus du panneau ne fait jamais défiler le planning
  // derrière : elle défile la liste, et s'arrête en butée.
  root.addEventListener("wheel", e => {
    let el = e.target instanceof Element ? e.target : null;
    for (; el && el !== root; el = el.parentElement) {
      const st = getComputedStyle(el);
      if (!/(auto|scroll)/.test(st.overflowY) || el.scrollHeight <= el.clientHeight) continue;
      if (e.deltaY < 0 ? el.scrollTop > 0 : el.scrollTop + el.clientHeight < el.scrollHeight - 1) return;
    }
    e.preventDefault();
  }, { passive: false });
  const inp = root.querySelector("#psm-rech-q");
  inp.addEventListener("input", () => {
    if (PSM.rech.onglet === "dossiers") {
      PSM.rech.filtreD = inp.value;
      psmDossiersRendu();
      return;
    }
    if (PSM.rech.onglet === "besoins") {
      PSM.rech.filtreB = inp.value;
      psmBesoinsRendu();
      return;
    }
    if (PSM.rech.onglet === "commandes") {
      PSM.rech.filtre = inp.value;
      psmCommandesRendu();
      return;
    }
    PSM.rech.q = inp.value;
    clearTimeout(PSM.rech.timer);
    PSM.rech.timer = setTimeout(psmRechercheLancer, 200);
  });
  inp.addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    e.stopPropagation();
    if (!inp.value) { psmRechercheFermer(); return; }
    inp.value = "";
    if (PSM.rech.onglet === "dossiers") {
      PSM.rech.filtreD = "";
      psmDossiersRendu();
    } else if (PSM.rech.onglet === "besoins") {
      PSM.rech.filtreB = "";
      psmBesoinsRendu();
    } else if (PSM.rech.onglet === "commandes") {
      PSM.rech.filtre = "";
      psmCommandesRendu();
    } else {
      PSM.rech.q = "";
      PSM.rech.res = null;
      psmRechercheRendu();
    }
  });
  psmOnglet(PSM.rech.onglet, true);
}

// Passe d'un onglet à l'autre ; `ouverture` : premier dessin de la fenêtre.
function psmOnglet(onglet, ouverture) {
  const root = document.getElementById("psm-rech");
  if (!root || !PSM_ONGLETS[onglet]) return;
  PSM.rech.onglet = onglet;
  root.querySelectorAll(".psm-tab").forEach(b => {
    const on = b.dataset.onglet === onglet;
    b.classList.toggle("psm-tab-on", on);
    b.setAttribute("aria-selected", on ? "true" : "false");
  });
  const inp = root.querySelector("#psm-rech-q");
  const cmd = onglet === "commandes";
  const bes = onglet === "besoins";
  const dos = onglet === "dossiers";
  inp.placeholder = cmd ? "Filtrer (matière, fournisseur, n° de commande, laize…)"
    : bes ? "Filtrer (matière, référence, laize, n° de dossier…)"
    : dos ? "Filtrer (n° de dossier, client, machine, matière, laize…)" : "Matière, référence, laize… ex. thermique 333";
  const cats = root.querySelector("#psm-rech-cats");
  if (cats) cats.hidden = cmd || bes || dos;
  inp.setAttribute("aria-label", cmd ? "Filtrer les commandes à venir" : bes ? "Filtrer les besoins matière" : dos ? "Filtrer les dossiers" : "Chercher une matière");
  inp.value = cmd ? (PSM.rech.filtre || "") : bes ? (PSM.rech.filtreB || "") : dos ? (PSM.rech.filtreD || "") : (PSM.rech.q || "");
  requestAnimationFrame(() => inp.focus());
  if (typeof planningModaleOuverte === "function") planningModaleOuverte("matieres", onglet);
  psmBoutonsEtat();
  psmCompteCommandes();
  psmCompteDossiers();
  if (dos) {
    psmDossiersRendu();
    if (!PSM.data) psmCharger();
  } else if (bes) {
    // Rechargé à chaque ouverture de l'onglet : le planning a pu bouger.
    psmBesoinsRendu();
    psmChargerBesoins();
  } else if (cmd) {
    psmCommandesRendu();
    if (!PSM.achats) psmChargerAchats();
  } else {
    psmCategoriesRendu();
    psmRechercheRendu();
    if ((ouverture && ((PSM.rech.q || "").trim() || PSM.rech.cat)) || !PSM.rech.cats) psmRechercheLancer();
  }
}

// Pastilles de type de matière (frontal, glassine, complexe…), lues dans
// MyStock par le serveur. « Toutes » par défaut ; un second clic relâche.
function psmCategoriesRendu() {
  const el = document.getElementById("psm-rech-cats");
  if (!el) return;
  const cats = PSM.rech.cats || [];
  if (!cats.length) { el.innerHTML = ""; return; }
  const pas = (code, lib) => `<button type="button" class="psm-cat${PSM.rech.cat === code ? " psm-cat-on" : ""}" aria-pressed="${PSM.rech.cat === code ? "true" : "false"}" onclick="psmCategorie('${escAttr(code)}')">${escHtml(lib)}</button>`;
  el.innerHTML = pas("", "Toutes") + cats.map(c => pas(c.code, c.libelle)).join("");
}

function psmCategorie(code) {
  PSM.rech.cat = (code && PSM.rech.cat !== code) ? code : "";
  psmCategoriesRendu();
  psmRechercheLancer();
  if (typeof planningSyncUrl === "function") planningSyncUrl();
  const inp = document.getElementById("psm-rech-q");
  if (inp) inp.focus();
}

async function psmChargerAchats() {
  try {
    PSM.achats = await apiAbs("/api/planning/stock-matiere/achats");
  } catch (_) {
    PSM.achats = { present: false, lignes: [], erreur: true };
  }
  psmCompteCommandes();
  if (PSM.rech.onglet === "commandes") psmCommandesRendu();
}

function psmCompteCommandes() {
  const n = document.querySelector('#psm-rech .psm-tab-n[data-n="commandes"]');
  if (n) n.textContent = PSM.achats && PSM.achats.lignes && PSM.achats.lignes.length ? String(PSM.achats.lignes.length) : "";
}

// Liste des bobines commandées et pas encore reçues, filtrée à la frappe.
function psmCommandesRendu() {
  const el = document.getElementById("psm-rech-res");
  if (!el || PSM.rech.onglet !== "commandes") return;
  const A = PSM.achats;
  if (!A) { el.innerHTML = `<div class="psm-rech-vide">Chargement des commandes…</div>`; return; }
  if (A.erreur) { el.innerHTML = `<div class="psm-rech-vide">Commandes indisponibles.</div>`; return; }
  if (!A.present) { el.innerHTML = `<div class="psm-rech-vide">Miroir RVGI absent : les commandes fournisseurs ne sont pas lisibles ici.</div>`; return; }
  const mots = psmSansAccents(PSM.rech.filtre).split(/\s+/).filter(Boolean);
  const lignes = (A.lignes || []).filter(a => {
    if (!mots.length) return true;
    const t = psmSansAccents([a.matiere, a.reference, a.designation, a.fournisseur, a.numero, a.article,
      a.laize_mm ? Math.round(a.laize_mm) + " mm" : ""].join(" "));
    return mots.every(m => t.includes(m));
  });
  const q = (PSM.rech.filtre || "").trim();
  if (!lignes.length) {
    el.innerHTML = `<div class="psm-rech-vide">${q ? "Aucun résultat pour « " + escHtml(q) + " »." : "Aucune bobine commandée en attente de livraison."}</div>`;
    return;
  }
  PSM.rech.cmdVisibles = lignes;
  // À venir d'abord, de la plus proche à la plus lointaine ; puis les dates
  // dépassées, de la plus récente à la plus ancienne (retour du 07/12/2026).
  const retard = lignes.filter(a => a.retard_j > 0)
    .sort((x, y) => String(y.livraison || "").localeCompare(String(x.livraison || "")));
  const avenir = lignes.filter(a => !(a.retard_j > 0));
  const ligne = a => `<div class="psm-cg${a.matiere_id ? " psm-cg-lien" : ""}"${a.matiere_id ? ` onclick="psmVoirMatiere(${lignes.indexOf(a)})" title="Voir le stock de cette matière"` : ""}>
      <b class="${a.retard_j ? "psm-c-juste" : ""}">${a.livraison ? escHtml(psmJour(a.livraison)) : "date ?"}${a.retard_j ? `<small> +${a.retard_j} j</small>` : ""}</b>
      <span class="psm-cg-m"><b>${escHtml(a.matiere || a.designation || "—")}</b>${a.matiere ? "" : `<small> · non associée à MyStock</small>`}</span>
      <span>${escHtml(psmLaize(a.laize_mm))}</span>
      <span><b>${psmM(a.reste_ml)}</b>${a.bobines ? " · " + escHtml(String(a.bobines).replace(".", ",")) + " bob." : ""}${a.recu_ml ? `<small> (reçu ${psmM(a.recu_ml)})</small>` : ""}</span>
      <span class="psm-cg-f">${escHtml(a.fournisseur || "—")}<small> · cde ${escHtml(String(a.numero))}-${escHtml(String(a.ligne))}</small></span>
    </div>`;
  const entete = `<div class="psm-cg psm-rg-h"><span>Livraison</span><span>Matière</span><span>Laize</span><span>Reste à recevoir</span><span>Fournisseur</span></div>`;
  el.innerHTML = (avenir.length ? `<div class="psm-cg-t">À venir · ${avenir.length}</div>${entete}${avenir.map(ligne).join("")}` : "")
    + (retard.length ? `<div class="psm-cg-t">Date dépassée · ${retard.length}</div>${entete}${retard.map(ligne).join("")}` : "")
    + `<div class="psm-rech-note">Commandes fournisseurs RVGI ouvertes, bobines seulement : commandé moins reçu. Non comptées dans le stock libre.${A.dormantes ? " " + A.dormantes + " ligne" + (A.dormantes > 1 ? "s" : "") + " en retard de plus de 90 jours, écartée" + (A.dormantes > 1 ? "s" : "") + " : à solder dans RVGI." : ""}</div>`;
}

/* ── Besoins : tout le planning, une ligne par matière et par laize ──── */

async function psmChargerBesoins() {
  const seq = (PSM.rech.seqB = (PSM.rech.seqB || 0) + 1);
  try {
    const r = await apiAbs("/api/planning/stock-matiere/besoins");
    if (seq !== PSM.rech.seqB) return;
    PSM.besoins = r;
  } catch (_) {
    if (seq !== PSM.rech.seqB) return;
    PSM.besoins = { erreur: true };
  }
  psmCompteBesoins();
  if (PSM.rech.onglet === "besoins") psmBesoinsRendu();
}

// Pastille de l'onglet : le nombre de bobines en manque, pas le nombre de lignes.
function psmCompteBesoins() {
  const n = document.querySelector('#psm-rech .psm-tab-n[data-n="besoins"]');
  const B = PSM.besoins;
  const nb = B && B.lignes ? B.lignes.filter(l => l.etat === "manque").length : 0;
  if (n) {
    n.textContent = nb ? String(nb) : "";
    n.title = nb ? nb + " bobine" + (nb > 1 ? "s" : "") + " en manque" : "";
  }
}

function psmBesoinsRendu() {
  const el = document.getElementById("psm-rech-res");
  if (!el || PSM.rech.onglet !== "besoins") return;
  const B = PSM.besoins;
  if (!B) { el.innerHTML = `<div class="psm-rech-vide">Calcul des besoins…</div>`; return; }
  if (B.erreur) { el.innerHTML = `<div class="psm-rech-vide">Besoins indisponibles.</div>`; return; }
  const machines = B.machines || [];
  const nomMachine = id => (machines.find(m => String(m.id) === String(id)) || {}).nom || "";
  const mots = psmMots(PSM.rech.filtreB);
  const texte = l => psmSansAccents([l.matiere, l.reference, l.libelle, l.categorie,
    l.laize_mm ? Math.round(l.laize_mm) + " mm" : "",
    ...(l.dossiers || []).map(d => [d.reference, d.client].join(" "))].join(" "));
  const garde = l => !mots.length || mots.every(m => texte(l).includes(m));
  const lignes = (B.lignes || []).filter(garde);
  const hors = (B.non_calculables || []).filter(garde);
  const q = (PSM.rech.filtreB || "").trim();
  if (!lignes.length && !hors.length) {
    el.innerHTML = `<div class="psm-rech-vide">${q ? "Aucun résultat pour « " + escHtml(q) + " »." : "Aucun besoin en bobine au planning."}</div>`;
    return;
  }
  // Colonnes : matière, laize, besoin total, en rayon, solde, à recevoir. La
  // répartition par machine passe dans la ligne dépliée (retour du 07/12/2026).
  // Retour du 07/12/2026 (« trop d'info ») : quatre colonnes ; stock en
  // rayon, commandes et nombre d'OF passent au survol et dans la ligne dépliée.
  const grille = "grid-template-columns:minmax(0,3fr) 70px minmax(0,1fr) minmax(0,1fr)";
  const dossiersHtml = l => `<div class="psm-rd-dos">${(l.dossiers || []).map(d => `<a class="psm-rd-d" target="_blank" rel="noopener" href="${escAttr(psmLienDossier(d))}" title="Ouvrir le dossier dans un nouvel onglet">
      <b>${psmHl(d.reference || "—", mots)}</b><span class="psm-rd-cli">${psmHl(d.client || "", mots)}</span>
      <span class="psm-rd-pill">${escHtml(d.machine || "")}</span><span class="psm-rd-j">${d.planned_start ? escHtml(psmJour(d.planned_start)) : ""}</span>
      <b class="psm-rd-m">${psmM(d.besoin)}</b></a>`).join("")}</div>`;
  const machinesHtml = l => {
    const pm = Object.entries(l.par_machine || {}).filter(([, v]) => v);
    return pm.length ? `<div class="psm-rd-mach">${pm.map(([id, v]) => `<span class="psm-rd-chip"><span>${escHtml(nomMachine(id))}</span><b>${psmM(v)}</b></span>`).join("")}</div>` : "";
  };
  // Couverture : part du besoin couverte par le stock en rayon, puis par les commandes.
  const jauge = l => {
    const b = Number(l.besoin || 0);
    if (!b || l.stock_ml == null) return "";
    const r = Math.min(1, Number(l.stock_ml || 0) / b), c = Math.min(1 - r, Number(l.a_recevoir_ml || 0) / b);
    return `<div class="psm-rd-jauge" data-bulle="${escAttr("En rayon : " + Math.round(r * 100) + " % du besoin" + (c ? " · avec les commandes : " + Math.round((r + c) * 100) + " %" : ""))}"><i class="psm-j-r" style="width:${(r * 100).toFixed(1)}%"></i><i class="psm-j-c" style="width:${(c * 100).toFixed(1)}%"></i></div>`;
  };
  const bob = v => v ? " · " + escHtml(String(Math.round(v * 10) / 10).replace(".", ",")) + " bob." : "";
  const survol = (l, nb) => [psmIntitule(l),
    "en rayon " + (l.stock_ml == null ? "—" : psmM(l.stock_ml)),
    l.a_recevoir_ml ? "à recevoir " + psmM(l.a_recevoir_ml) + (l.achats && l.achats[0] && l.achats[0].livraison ? " le " + psmJourCourt(l.achats[0].livraison) : "") : "",
    nb + " OF"].filter(Boolean).join(" · ");
  // Ouvrir la matière dans MyStock, la relier, signaler une erreur (rôle,
  // catégorie, laize fausse…) : retour du 07/12/2026.
  const actions = l => `<span class="psm-rd-act">${psmActionsMatiere(l)}</span>`;
  const ligne = l => {
    const cls = l.solde_ml == null ? "na" : (l.etat === "manque" || l.etat === "juste" || l.etat === "ok") ? l.etat : "na";
    const solde = l.solde_ml == null ? "non convertible" : l.solde_ml < -0.5 ? "manque " + psmM(-l.solde_ml) : psmM(l.solde_ml);
    const nb = (l.dossiers || []).length;
    return `<details class="psm-rl psm-rl-${cls}">
      <summary class="psm-bg" style="${grille}" data-bulle="${escAttr(survol(l, nb))}">
        <span class="psm-cg-m">${psmHl(l.matiere || "—", mots)}</span>
        <span class="psm-bg-l">${psmHl(psmLaize(l.laize_mm), mots)}</span>
        <span class="psm-bg-n">${psmM(l.besoin)}</span>
        <span class="psm-bg-n"><b class="psm-solde psm-solde-${cls}">${escHtml(l.solde_ml != null && l.solde_ml < -0.5 ? "− " + psmM(-l.solde_ml) : solde)}</b></span>
      </summary>
      <div class="psm-rd">
        <div class="psm-rd-tete">${l.reference ? `<span class="psm-rd-ref">${escHtml(l.reference)}</span>` : ""}${machinesHtml(l)}${actions(l)}</div>
        <div class="psm-rd-stock"><span>En rayon <b>${l.stock_ml == null ? "—" : psmM(l.stock_ml)}</b>${bob(l.bobines)}</span>${l.a_recevoir_ml ? `<span>À recevoir <b>${psmM(l.a_recevoir_ml)}</b></span>` : ""}</div>
        ${jauge(l)}
        <div class="psm-rd-sec"><div class="psm-rd-t">Dossiers au planning · ${nb}</div>${dossiersHtml(l)}</div>
        ${(l.achats || []).length ? `<div class="psm-rd-sec"><div class="psm-rd-t">Commandes fournisseurs · ${l.achats.length}</div><div class="psm-rd-dos">${l.achats.map(a => `<a class="psm-rd-d" target="_blank" rel="noopener" href="${escAttr(psmLienCommande(a))}" title="Ouvrir la commande dans l'ERP, nouvel onglet">
            <b>${a.livraison ? escHtml(psmJour(a.livraison)) : "date ?"}</b><span class="psm-rd-cli">${escHtml(a.fournisseur || "")} · cde ${escHtml(String(a.numero))}</span>
            ${a.retard_j ? `<span class="psm-rd-pill psm-rd-retard">retard ${a.retard_j} j</span>` : `<span></span>`}<span class="psm-rd-j">${bob(a.bobines).replace(/^ · /, "")}</span>
            <b class="psm-rd-m">${psmM(a.reste_ml)}</b></a>`).join("")}</div></div>` : ""}
      </div>
    </details>`;
  };
  const entete = psmEnteteHtml("besoins", grille, [
    { cle: "matiere", lib: "Matière" }, { cle: "laize", lib: "Laize" }, { cle: "besoin", lib: "Besoin", num: true },
    { cle: "solde", lib: "Solde", num: true, bulle: "En rayon − besoin, sans les commandes à recevoir" }]);
  const triB = { matiere: l => l.matiere, laize: l => l.laize_mm == null ? null : Number(l.laize_mm),
    besoin: l => l.besoin == null ? null : Number(l.besoin), solde: l => l.solde_ml == null ? null : Number(l.solde_ml) };
  const horsLigne = h => `<details class="psm-rl psm-rl-${h.etat === "non_associee" ? "na" : "doc"}">
      <summary class="psm-bg" style="${grille}" data-bulle="${escAttr(psmIntitule(h) + " · " + (h.dossiers || []).length + " OF")}">
        <span class="psm-cg-m">${psmHl(h.matiere || "—", mots)}</span>
        <span class="psm-bg-l">${h.laize_mm ? psmHl(psmLaize(h.laize_mm), mots) : ""}</span>
        <span class="psm-bg-n">${h.besoin ? psmM(h.besoin) : "—"}</span>
        <span class="psm-bg-n">${psmEtatHtml(h)}</span></summary>
      <div class="psm-rd"><div class="psm-rd-tete"><span class="psm-rd-act">${psmActionsMatiere(h)}</span></div>
        <div class="psm-rd-sec"><div class="psm-rd-t">Dossiers au planning · ${(h.dossiers || []).length}</div>${dossiersHtml(h)}</div></div>
    </details>`;
  // Seules les matières à traiter (manque, juste) restent sous les yeux ; les
  // couvertes et les non calculées se replient (ouvertes pendant un filtre).
  const urgentes = psmTrier(lignes.filter(l => l.etat === "manque" || l.etat === "juste"), "besoins", triB);
  const couvertes = psmTrier(lignes.filter(l => !(l.etat === "manque" || l.etat === "juste")), "besoins", triB);
  const groupe = (cle, titre, items, rendu) => items.length ? `<details class="psm-grp psm-grp-${cle}"${q || PSM.rech.grp[cle] || (cle === "na" && PSM.rech.grp[cle] !== false) ? " open" : ""} ontoggle="PSM.rech.grp['${cle}']=this.open">
      <summary>${titre} <span>${items.length}</span></summary>${items.map(rendu).join("")}</details>` : "";
  el.innerHTML = entete
    + (urgentes.length ? urgentes.map(ligne).join("") : `<div class="psm-rech-vide">${q ? "Aucune matière à traiter pour « " + escHtml(q) + " »." : "Aucune matière en manque au planning."}</div>`)
    + groupe("ok", "Couvertes", couvertes, ligne)
    + groupe("na", "Matières non associées", hors.filter(h => h.etat === "non_associee"), horsLigne)
    + groupe("hors", "Non calculées", hors.filter(h => h.etat !== "non_associee"), horsLigne);
}

// Signaler une erreur : sur une matière (même file que la fiche MyStock,
// Cohérence) ou sur un dossier (MyProd › Erreurs & Qualité, comme la fenêtre
// du dossier). Étape d'un geste en cours : pas d'adresse.
function psmSignaler(id) {
  const c0 = (PSM.cibles || {})[id];
  if (!c0) return;
  const surDossier = c0.type === "dossier";
  if (!surDossier && !c0.matiere_id) return;
  psmSignalerFermer();
  const ov = document.createElement("div");
  ov.id = "psm-signaler";
  ov.className = "psm-sig-voile";
  ov.onclick = e => { if (e.target === ov) psmSignalerFermer(); };
  const contexte = c0.contexte || "";
  ov.innerHTML = `<div class="psm-sig" role="dialog" aria-modal="true" aria-label="Signaler une erreur">
      <div class="psm-sig-t">${psmIcone("flag")} Signaler une erreur${surDossier ? " sur le dossier" : ""}</div>
      <div class="psm-sig-ctx">${escHtml(contexte)}</div>
      <textarea id="psm-sig-txt" rows="4" maxlength="700" placeholder="${surDossier ? "Ce qui est faux : matière, laize, OF, fiche technique…" : "Ce qui est faux : catégorie (frontal, complexe…), laize, référence…"}"></textarea>
      <div class="psm-sig-pied"><button type="button" class="psm-sig-annul" onclick="psmSignalerFermer()">Annuler</button>
        <button type="button" class="psm-sig-ok" id="psm-sig-ok">Signaler</button></div>
    </div>`;
  document.body.appendChild(ov);
  const txt = document.getElementById("psm-sig-txt");
  const ok = document.getElementById("psm-sig-ok");
  ok.onclick = async () => {
    const c = (txt.value || "").trim();
    if (c.length < 5) { showToast("Décrire l'erreur — 5 caractères minimum.", "danger"); txt.focus(); return; }
    ok.disabled = true;
    try {
      if (surDossier) {
        await apiAbs("/api/prod/ecarts/signaler", { method: "POST",
          body: JSON.stringify({ no_dossier: c0.ref, commentaire: "Planning › Matière (" + contexte + ") : " + c }) });
      } else {
        await apiAbs(`/api/stock/matieres/${encodeURIComponent(c0.matiere_id)}/signaler`, { method: "POST",
          body: JSON.stringify({ commentaire: "Planning › Matière (" + contexte + ") : " + c }) });
      }
    } catch (err) {
      ok.disabled = false;
      showToast(typeof apiErrorMessage === "function" ? apiErrorMessage(err, "Signalement impossible.") : "Signalement impossible.", "danger");
      return;
    }
    psmSignalerFermer();
    showToast("Erreur signalée.", "success");
  };
  ov._clavier = e => { if (e.key === "Escape") { e.stopPropagation(); psmSignalerFermer(); } };
  document.addEventListener("keydown", ov._clavier, true);
  requestAnimationFrame(() => txt.focus());
}

function psmSignalerFermer() {
  const ov = document.getElementById("psm-signaler");
  if (!ov) return;
  if (ov._clavier) document.removeEventListener("keydown", ov._clavier, true);
  ov.remove();
}

// Intitulé exact d'une ligne de besoin, coupé dans la colonne Matière :
// affiché en entier au survol (mysifa_bulles.js, retour du 07/12/2026).
function psmIntitule(l) {
  return [l.matiere, l.libelle].filter(Boolean).join(" · ") || "—";
}

function psmSansAccents(v) {
  return String(v || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}

// Depuis la liste des commandes : ouvrir la matière dans l'onglet recherche.
function psmVoirMatiere(i) {
  const a = (PSM.rech.cmdVisibles || [])[i];
  const ref = a && (a.reference || a.matiere);
  if (!ref) return;
  PSM.rech.q = ref;
  psmOnglet("recherche");
  psmRechercheLancer();
}

/* ── Dossiers : ce que chaque dossier consomme ─────────────────────── */

// Lu dans la projection du stock (PSM.data), dans l'ordre du planning : le
// reste après passage tient compte des dossiers qui passent avant.
function psmDossiersListe() {
  const D = PSM.data;
  if (!D || !D.dossiers) return [];
  return (D.ordre || Object.keys(D.dossiers)).map(id => D.dossiers[String(id)]).filter(Boolean);
}

function psmPireEtat(d) {
  const e = (d.lignes || []).map(li => li.etat);
  if (!e.length) return "doc";
  return e.includes("manque") ? "manque" : e.includes("non_associee") ? "na" : e.includes("juste") ? "juste"
    : e.some(x => PSM_PAS_DE_CALCUL[x]) ? "doc" : "ok";
}

function psmCompteDossiers() {
  const n = document.querySelector('#psm-rech .psm-tab-n[data-n="dossiers"]');
  if (!n) return;
  const nb = psmDossiersListe().filter(d => psmPireEtat(d) === "manque").length;
  n.textContent = nb ? String(nb) : "";
  n.title = nb ? nb + " dossier" + (nb > 1 ? "s" : "") + " en manque" : "";
}

function psmDossiersRendu() {
  const el = document.getElementById("psm-rech-res");
  if (!el || PSM.rech.onglet !== "dossiers") return;
  if (!PSM.data) { el.innerHTML = `<div class="psm-rech-vide">${PSM.chargement ? "Calcul du stock matière…" : "Stock matière indisponible."}</div>`; return; }
  const mots = psmMots(PSM.rech.filtreD);
  const q = (PSM.rech.filtreD || "").trim();
  const liste = psmTrier(psmDossiersListe().filter(d => psmDossierTrouve(d, mots)), "dossiers", PSM_TRI_DOS);
  if (!liste.length) {
    el.innerHTML = `<div class="psm-rech-vide">${q ? "Aucun résultat pour « " + escHtml(q) + " »." : "Aucun dossier à venir au planning."}</div>`;
    return;
  }
  el.innerHTML = psmDossiersEntete() + liste.map(d => psmDossierHtml(d, mots)).join("");
}

const PSM_GRILLE_DOS = "grid-template-columns:minmax(0,1.5fr) minmax(0,0.9fr) minmax(0,2fr) minmax(0,1.4fr)";

function psmDossiersEntete() {
  return psmEnteteHtml("dossiers", PSM_GRILLE_DOS, [
    { cle: "dossier", lib: "Dossier" }, { cle: "passage", lib: "Passage" }, { cle: "matiere", lib: "Matière" },
    { cle: "reste", lib: "Reste", num: true, bulle: "Stock libre de la bobine après le passage du dossier" }]);
}

const PSM_TRI_DOS = {
  dossier: d => d.reference, passage: d => d.planned_start,
  matiere: d => (psmLignePrincipale(d) || {}).matiere,
  reste: d => { const p = psmLignePrincipale(d); return p && p.apres != null && !PSM_PAS_DE_CALCUL[p.etat] ? Number(p.apres) : null; },
};

/* ── Tri des colonnes ──────────────────────────────────────────────── */

// Un clic : croissant, puis décroissant, puis l'ordre naturel (planning pour
// Dossiers, urgence pour Besoins). Les valeurs absentes restent en bas.
function psmTri(onglet, cle) {
  const t = PSM.rech.tri[onglet];
  PSM.rech.tri[onglet] = !t || t.col !== cle ? { col: cle, sens: 1 } : t.sens === 1 ? { col: cle, sens: -1 } : null;
  if (onglet === "dossiers") psmDossiersRendu();
  else if (onglet === "besoins") psmBesoinsRendu();
  if (PSM.rech.onglet === "recherche") psmRechercheRendu();
}

function psmTrier(liste, onglet, cles) {
  const t = PSM.rech.tri[onglet];
  const f = t && cles[t.col];
  if (!f) return liste;
  return liste.slice().sort((a, b) => {
    const va = f(a), vb = f(b);
    const na = va == null || va === "", nb = vb == null || vb === "";
    if (na || nb) return na === nb ? 0 : na ? 1 : -1;
    const c = typeof va === "number" && typeof vb === "number" ? va - vb
      : String(va).localeCompare(String(vb), "fr", { numeric: true, sensitivity: "base" });
    return c * t.sens;
  });
}

function psmEnteteHtml(onglet, grille, cols) {
  const t = PSM.rech.tri[onglet];
  return `<div class="psm-bg psm-rg-h psm-tri-h" style="${grille}">${cols.map(c => {
    const on = t && t.col === c.cle;
    const fl = on ? (t.sens === 1 ? "↑" : "↓") : "↕";
    return `<button type="button" class="psm-tri${c.num ? " psm-bg-n" : ""}${on ? " psm-tri-on" : ""}" onclick="psmTri('${onglet}','${c.cle}')"
      aria-sort="${on ? (t.sens === 1 ? "ascending" : "descending") : "none"}"${c.bulle ? ` data-bulle="${escAttr(c.bulle)}"` : ""}>${escHtml(c.lib)}<span class="psm-tri-fl">${fl}</span></button>`;
  }).join("")}</div>`;
}

function psmDossierTrouve(d, mots) {
  if (!mots.length) return true;
  const t = psmSansAccents([d.reference, d.client, d.machine, d.sans_matiere,
    ...(d.lignes || []).map(li => [li.matiere, li.source_value, li.reference, li.libelle, li.raison,
      li.laize_mm ? Math.round(li.laize_mm) + " mm" : ""].join(" "))].join(" "));
  return mots.every(m => t.includes(m));
}

// Une ligne de dossier : n° et client, passage, matière principale, reste.
// Dépliée : machine, ouvrir, signaler, et chaque matière consommée.
function psmDossierHtml(d, mots) {
  const p = psmLignePrincipale(d);
  const cls = psmPireEtat(d);
  const autres = (d.lignes || []).length - 1;
  const idSig = psmCible({ type: "dossier", ref: d.reference,
    contexte: [d.reference, d.client, d.machine].filter(Boolean).join(" · ") });
  const matiere = p
    ? `${psmHl(p.matiere || "—", mots)}<span class="psm-bg-l"> · ${psmHl(psmLaize(p.laize_mm), mots)}</span>${autres > 0 ? `<span class="psm-dos-plus">+${autres}</span>` : ""}`
    : `<span class="psm-bg-l">—</span>`;
  // Un poste sans matière ou un dossier déjà déstocké n'a rien à corriger :
  // gris. Un OF ou une fiche qui manque, si : orange.
  const aFaire = /^manque/.test(d.sans_matiere || "");
  const reste = p ? psmEtatHtml(p) : `<span class="${aFaire ? "psm-pill-doc" : "psm-c-na"}">${escHtml(d.sans_matiere || "aucune matière")}</span>`;
  return `<details class="psm-rl psm-rl-${cls}">
      <summary class="psm-bg" style="${PSM_GRILLE_DOS}" data-bulle="${escAttr([d.reference, d.client, d.machine].filter(Boolean).join(" · "))}">
        <span class="psm-cg-m">${psmHl(d.reference || "—", mots)}<small class="psm-dos-cli"> · ${psmHl(d.client || "", mots)}</small></span>
        <span class="psm-bg-l">${d.planned_start ? escHtml(psmJour(d.planned_start)) : "—"}</span>
        <span class="psm-dos-mat">${matiere}</span>
        <span class="psm-bg-n">${reste}</span>
      </summary>
      <div class="psm-rd">
        <div class="psm-rd-tete"><span class="psm-rd-pill">${escHtml(d.machine || "")}</span>
          <span class="psm-rd-act"><a class="psm-rd-btn" href="${escAttr(psmLienDossier(d))}" target="_blank" rel="noopener" data-bulle="Ouvrir le dossier dans un nouvel onglet">${psmIcone("list")} Dossier</a>
          <button type="button" class="psm-rd-btn" onclick="psmSignaler(${idSig})" data-bulle="Signaler une erreur sur ce dossier">${psmIcone("flag")} Signaler</button></span></div>
        ${(d.lignes || []).length ? `<div class="psm-rd-dos">${d.lignes.map(li => `<div class="psm-rd-d psm-dos-l">
          <span class="psm-rd-pill">${escHtml(li.libelle || "")}</span>
          <b>${psmMatiereHtml(li, mots)}</b>
          <span class="psm-rd-j">${escHtml(psmLaize(li.laize_mm))}</span>
          <span class="psm-rd-m">${psmM(li.besoin)}</span>
          <span class="psm-rd-m">${psmEtatHtml(li)}</span>
          <span class="psm-dos-act">${psmActionsMatiere(li, true)}</span></div>`).join("")}</div>`
          : `<div class="psm-rech-vide">${escHtml(d.sans_matiere || "Aucune matière lue.")}</div>`}
      </div>
    </details>`;
}

/* ── Outils communs du panneau ─────────────────────────────────────── */

// Objets visés par un bouton (signaler, relier) : un numéro dans le HTML.
function psmCible(o) {
  PSM._nCible = (PSM._nCible || 0) + 1;
  (PSM.cibles || (PSM.cibles = {}))[PSM._nCible] = o;
  return PSM._nCible;
}

function psmMots(q) {
  return psmSansAccents(q).split(/\s+/).filter(Boolean);
}

// Texte échappé, mots cherchés surlignés (sans tenir compte des accents ni de
// la casse) : on voit ce qui a fait sortir la ligne (retour du 07/12/2026).
function psmHl(texte, mots) {
  const t = String(texte == null ? "" : texte);
  if (!mots || !mots.length || !t) return escHtml(t);
  const chars = Array.from(t);
  const norm = chars.map(c => { const n = psmSansAccents(c); return n.length === 1 ? n : c.toLowerCase(); }).join("");
  if (norm.length !== chars.length) return escHtml(t);
  const on = new Array(chars.length).fill(false);
  mots.forEach(m => {
    let k = norm.indexOf(m);
    while (m && k >= 0) { for (let x = k; x < k + m.length; x++) on[x] = true; k = norm.indexOf(m, k + 1); }
  });
  let out = "", dans = false;
  chars.forEach((c, x) => {
    if (on[x] && !dans) { out += '<mark class="psm-hl">'; dans = true; }
    if (!on[x] && dans) { out += "</mark>"; dans = false; }
    out += escHtml(c);
  });
  return out + (dans ? "</mark>" : "");
}

function psmLienStock(id) {
  return "/stock?tab=matieres&matiere=" + encodeURIComponent(id);
}

// Nom de matière : lien vers sa fiche MyStock quand elle est associée.
function psmMatiereHtml(li, mots) {
  const txt = psmHl(li.matiere || li.source_value || "—", mots);
  return li.matiere_id
    ? `<a class="psm-mat-lien" href="${escAttr(psmLienStock(li.matiere_id))}" target="_blank" rel="noopener" data-bulle="Ouvrir la fiche dans MyStock">${txt}</a>`
    : txt;
}

// État d'une ligne : reste coloré, ou ce qui empêche le calcul. « Non
// associée » et « manque OF / fiche » se voient : ce sont des choses à faire.
function psmEtatHtml(li) {
  if (li.etat === "non_associee") return `<span class="psm-pill-na">non associée</span>`;
  if (PSM_PAS_DE_CALCUL[li.etat]) return `<span class="psm-pill-doc">${escHtml(li.raison || PSM_PAS_DE_CALCUL[li.etat])}</span>`;
  if (li.apres == null) return "—";
  if (li.etat === "manque") return `<b class="psm-solde psm-solde-manque">− ${psmM(-li.apres)}</b>`;
  return `<b class="psm-solde psm-solde-${escAttr(li.etat || "na")}">${psmM(li.apres)}</b>`;
}

// Boutons d'une matière : relier (non associée), MyStock, signaler.
function psmActionsMatiere(li, compact) {
  const ctx = [li.libelle, li.matiere || li.source_value, li.laize_mm ? psmLaize(li.laize_mm) : ""].filter(Boolean).join(" · ");
  let h = "";
  if (li.etat === "non_associee" && li.source_value && li.kind) {
    const id = psmCible({ kind: li.kind, source_value: li.source_value, laize_mm: li.laize_mm });
    h += `<button type="button" class="psm-rd-btn psm-btn-relier" onclick="psmRelier(${id})" data-bulle="Relier ce texte à une matière MyStock, ou la créer">${psmIcone("link")} Relier</button>`;
  }
  if (li.matiere_id) {
    if (!compact) h += `<a class="psm-rd-btn" href="${escAttr(psmLienStock(li.matiere_id))}" target="_blank" rel="noopener" data-bulle="Ouvrir la fiche dans MyStock">${psmIcone("layers")} MyStock</a>`;
    const id = psmCible({ type: "matiere", matiere_id: li.matiere_id, contexte: ctx });
    h += `<button type="button" class="psm-rd-btn${compact ? " psm-rd-btn-ico" : ""}" onclick="psmSignaler(${id})" data-bulle="Signaler une erreur sur cette matière">${psmIcone("flag")}${compact ? "" : " Signaler"}</button>`;
  }
  return h;
}

/* ── Relier un texte d'OF / de fiche à une matière MyStock ─────────── */

// Une matière « non associée » est un texte lu sur l'OF ou la fiche que
// MyStock ne connaît pas. La relier crée la correspondance (même route que
// MyStock › Besoins › Correspondances) : tous les documents qui portent ce
// texte en profitent. Étape d'un geste en cours : pas d'adresse.
function psmRelier(id) {
  const c0 = (PSM.cibles || {})[id];
  if (!c0) return;
  psmSignalerFermer();
  const ov = document.createElement("div");
  ov.id = "psm-signaler";
  ov.className = "psm-sig-voile";
  ov.onclick = e => { if (e.target === ov) psmSignalerFermer(); };
  const cats = (PSM.rech.cats || []).length ? PSM.rech.cats
    : [{ code: "complexe", libelle: "Complexe" }, { code: "frontal", libelle: "Frontal" }, { code: "glassine", libelle: "Glassine" }];
  const catDefaut = c0.kind === "glassine" ? "glassine" : "frontal";
  ov.innerHTML = `<div class="psm-sig psm-rel" role="dialog" aria-modal="true" aria-label="Relier à une matière">
      <div class="psm-sig-t">${psmIcone("link")} Relier à une matière MyStock</div>
      <div class="psm-sig-ctx">Texte de l'OF ou de la fiche : <b>${escHtml(c0.source_value)}</b>${c0.laize_mm ? " · " + escHtml(psmLaize(c0.laize_mm)) : ""}</div>
      <label class="psm-rech-champ">${psmIcone("search")}<input type="text" id="psm-rel-q" autocomplete="off" placeholder="Chercher la matière existante (désignation, référence…)"></label>
      <div id="psm-rel-res" class="psm-rel-res"></div>
      <details class="psm-rel-creer"><summary>Elle n'existe pas : la créer dans MyStock</summary>
        <div class="psm-rel-form">
          <label>Catégorie<select id="psm-rel-cat">${cats.map(c => `<option value="${escAttr(c.code)}"${c.code === catDefaut ? " selected" : ""}>${escHtml(c.libelle)}</option>`).join("")}</select></label>
          <label>Référence<input type="text" id="psm-rel-ref" maxlength="80"></label>
          <label class="psm-rel-large">Désignation<input type="text" id="psm-rel-des" maxlength="160" value="${escAttr(c0.source_value)}"></label>
          <button type="button" class="psm-sig-ok" id="psm-rel-creer">Créer et relier</button>
        </div>
      </details>
      <div class="psm-sig-pied"><button type="button" class="psm-sig-annul" onclick="psmSignalerFermer()">Fermer</button></div>
    </div>`;
  document.body.appendChild(ov);
  const inp = document.getElementById("psm-rel-q");
  const res = document.getElementById("psm-rel-res");
  let seq = 0, minuteur = 0, trouvees = [];
  const chercher = async () => {
    const q = inp.value.trim();
    const n = ++seq;
    if (q.length < 2) { res.innerHTML = `<div class="psm-rech-vide">Tapez au moins deux caractères.</div>`; return; }
    res.innerHTML = `<div class="psm-rech-vide">Recherche…</div>`;
    try {
      const r = await apiAbs("/api/planning/stock-matiere/recherche?q=" + encodeURIComponent(q));
      if (n !== seq) return;
      trouvees = (r && r.matieres) || [];
      const mots = psmMots(q);
      res.innerHTML = trouvees.length ? trouvees.map((m, i) => `<button type="button" class="psm-rel-l" onclick="psmRelierChoisir(${id}, ${i})">
          <b>${psmHl(m.designation || m.reference || "—", mots)}</b><span>${psmHl([m.reference, m.categorie].filter(Boolean).join(" · "), mots)}</span></button>`).join("")
        : `<div class="psm-rech-vide">Aucune matière pour « ${escHtml(q)} ». Créez-la ci-dessous.</div>`;
      c0.trouvees = trouvees;
    } catch (_) {
      if (n === seq) res.innerHTML = `<div class="psm-rech-vide">Recherche impossible.</div>`;
    }
  };
  inp.addEventListener("input", () => { clearTimeout(minuteur); minuteur = setTimeout(chercher, 200); });
  // Point de départ : les mots du texte, sans les nombres (laize, grammage
  // écrits autrement dans MyStock).
  inp.value = String(c0.source_value || "").split(/\s+/).filter(w => !/^\d/.test(w)).slice(0, 3).join(" ");
  chercher();
  document.getElementById("psm-rel-creer").onclick = async e => {
    const btn = e.currentTarget;
    const corps = { categorie: document.getElementById("psm-rel-cat").value,
      reference: document.getElementById("psm-rel-ref").value.trim(),
      designation: document.getElementById("psm-rel-des").value.trim() };
    if (!corps.reference) { showToast("Référence obligatoire.", "danger"); document.getElementById("psm-rel-ref").focus(); return; }
    if (!corps.designation) { showToast("Désignation obligatoire.", "danger"); return; }
    btn.disabled = true;
    try {
      const r = await apiAbs("/api/stock/matieres", { method: "POST", body: JSON.stringify(corps) });
      await psmRelierEcrire(c0, r && r.id);
    } catch (err) {
      btn.disabled = false;
      showToast(typeof apiErrorMessage === "function" ? apiErrorMessage(err, "Création impossible.") : "Création impossible.", "danger");
    }
  };
  ov._clavier = e => { if (e.key === "Escape") { e.stopPropagation(); psmSignalerFermer(); } };
  document.addEventListener("keydown", ov._clavier, true);
  requestAnimationFrame(() => { inp.focus(); inp.select(); });
}

async function psmRelierChoisir(id, i) {
  const c0 = (PSM.cibles || {})[id];
  const m = c0 && (c0.trouvees || [])[i];
  if (!m) return;
  try { await psmRelierEcrire(c0, m.matiere_id); }
  catch (err) { showToast(typeof apiErrorMessage === "function" ? apiErrorMessage(err, "Correspondance impossible.") : "Correspondance impossible.", "danger"); }
}

async function psmRelierEcrire(c0, matiereId) {
  if (!matiereId) throw new Error("Matière introuvable.");
  await apiAbs("/api/stock/besoins-matieres/mapping", { method: "POST", body: JSON.stringify({
    kind: c0.kind, source_value: c0.source_value, matiere_id: matiereId,
    notes: "Planning › Matière" }) });
  psmSignalerFermer();
  showToast("Matière reliée.", "success");
  // Tout ce qui lisait ce texte change : projection, besoins.
  PSM.data = null;
  PSM.besoins = null;
  await psmCharger();
  if (PSM.rech.onglet === "besoins") psmChargerBesoins();
}

// Matières / Besoins allumé tant que le panneau est ouvert sur son onglet.
function psmBoutonsEtat() {
  const root = document.getElementById("psm-rech");
  const o = root ? PSM.rech.onglet : "";
  const b = document.getElementById("psm-rech-btn");
  if (b) {
    b.classList.toggle("psm-btn-on", !!o);
    b.setAttribute("aria-pressed", o ? "true" : "false");
  }
  const sw = document.getElementById("psm-stock-switch");
  if (sw) {
    sw.classList.toggle("psm-switch-on", !!PSM.actif);
    sw.setAttribute("aria-checked", PSM.actif ? "true" : "false");
  }
}

// Un clic hors du panneau (sur le planning, à gauche) le referme. Un
// glisser-déposer ne produit pas de clic : on peut toujours déplacer les
// dossiers panneau ouvert. Les fenêtres posées par-dessus ne comptent pas.
document.addEventListener("click", e => {
  const root = document.getElementById("psm-rech");
  if (!root || document.getElementById("psm-signaler")) return;
  const t = e.target;
  if (!(t instanceof Element) || !t.isConnected) return;
  if (t.closest("#psm-rech, #psm-rech-btn, #psm-signaler, #mroot > *, .mysifa-bulle")) return;
  psmRechercheFermer();
}, true);

function psmRechercheFermer(sansAdresse) {
  const root = document.getElementById("psm-rech");
  if (root) root.remove();
  psmBoutonsEtat();
  if (sansAdresse === true) return;
  if (S.urlModale && S.urlModale.cle === "matieres") {
    S.urlModale = null;
    if (typeof planningSyncUrl === "function") planningSyncUrl();
  }
}

async function psmRechercheLancer() {
  const q = (PSM.rech.q || "").trim();
  const cat = PSM.rech.cat || "";
  const seq = ++PSM.rech.seq;
  // Sans texte ni type : un appel quand même la première fois, pour les pastilles.
  if (!q && !cat && PSM.rech.cats) { PSM.rech.res = null; psmRechercheRendu(); return; }
  PSM.rech.charge = true;
  PSM.rech.erreur = null;
  psmRechercheRendu();
  try {
    const r = await apiAbs("/api/planning/stock-matiere/recherche?q=" + encodeURIComponent(q)
      + (cat ? "&categorie=" + encodeURIComponent(cat) : ""));
    if (seq !== PSM.rech.seq) return;
    if (r && Array.isArray(r.categories)) {
      PSM.rech.cats = r.categories;
      if (PSM.rech.cat && !r.categories.some(c => c.code === PSM.rech.cat)) PSM.rech.cat = "";
      psmCategoriesRendu();
    }
    PSM.rech.res = (q || cat) ? ((r && r.matieres) || []) : null;
  } catch (e) {
    if (seq !== PSM.rech.seq) return;
    PSM.rech.res = null;
    PSM.rech.erreur = "Recherche indisponible.";
  }
  PSM.rech.charge = false;
  psmRechercheRendu();
}

function psmRechercheRendu() {
  const el = document.getElementById("psm-rech-res");
  if (!el || PSM.rech.onglet !== "recherche") return;
  const q = (PSM.rech.q || "").trim();
  const catLib = ((PSM.rech.cats || []).find(c => c.code === PSM.rech.cat) || {}).libelle || "";
  if (!q && !PSM.rech.cat) {
    el.innerHTML = `<div class="psm-rech-vide">Plusieurs mots se combinent : « vélin 80 », « pp blanc ». Un nombre est une laize : « thermique 333 » ; à défaut, les laizes juste au-dessus sont proposées. Le stock libre tient compte de tous les dossiers au planning.</div>`;
    return;
  }
  if (PSM.rech.charge && !PSM.rech.res) { el.innerHTML = `<div class="psm-rech-vide">Recherche…</div>`; return; }
  const motsR = psmMots(q);
  // Dossiers à venir dont l'OF ou la fiche cite ces mots, matière associée ou
  // non (retour du 07/12/2026 : « Velin Manter P1000 » non associée restait
  // invisible en cherchant p1000).
  if (q && !PSM.data && !PSM.chargement) psmCharger();
  const dosTrouves = q && PSM.data ? psmTrier(psmDossiersListe().filter(d => psmDossierTrouve(d, motsR)), "dossiers", PSM_TRI_DOS) : [];
  const dosHtml = dosTrouves.length ? `<div class="psm-cg-t psm-rech-dos-t">Dossiers à venir · ${dosTrouves.length}</div>${psmDossiersEntete()}${dosTrouves.map(d => psmDossierHtml(d, motsR)).join("")}` : "";
  if (PSM.rech.erreur && !PSM.rech.res) { el.innerHTML = `<div class="psm-rech-vide">${escHtml(PSM.rech.erreur)}</div>`; return; }
  const res = PSM.rech.res || [];
  if (!res.length) {
    const ou = catLib ? "parmi les matières « " + escHtml(catLib.toLowerCase()) + " »" : "parmi les matières en bobine";
    el.innerHTML = `<div class="psm-rech-vide">${q ? "Aucune matière MyStock pour « " + escHtml(q) + " » " + ou : "Aucune matière " + ou.replace("parmi les matières ", "")}.</div>` + dosHtml;
    return;
  }
  el.innerHTML = res.map((m, mi) => {
    const lignes = (m.laizes || []).map((l, li) => {
      const libre = l.libre_ml;
      const cls = libre == null ? "na" : libre < -0.5 ? "manque" : (l.ml_bobine && libre < l.ml_bobine ? "juste" : "ok");
      const libreTxt = libre == null ? "stock non convertible" : libre < -0.5 ? "manque " + psmM(-libre) : psmM(libre);
      const nbOf = (l.dossiers || []).length;
      // Cliquables (07/12/2026) : chaque dossier s'ouvre dans le planning de sa
      // machine, fenêtre du dossier ouverte ; chaque commande dans l'ERP,
      // filtrée sur son numéro. Toujours dans un nouvel onglet.
      const dossiers = (l.dossiers || []).map(d => `<li><a class="psm-lien" target="_blank" rel="noopener" href="${escAttr(psmLienDossier(d))}" title="Ouvrir le dossier dans un nouvel onglet">${escHtml(d.reference || "—")} · ${escHtml(d.client || "")} · ${escHtml(d.machine || "")}${d.planned_start ? " · " + escHtml(psmJour(d.planned_start)) : ""} · ${psmM(d.besoin)}</a></li>`).join("");
      return `<details class="psm-rl">
        <summary class="psm-rg">
          <b${l.proche ? ' title="Laize demandée absente : laize au-dessus, à refendre"' : ""}>${escHtml(psmLaize(l.laize_mm))}${l.proche ? '<small class="psm-proche"> au-dessus</small>' : ""}</b>
          <b class="psm-c-${cls}">${escHtml(libreTxt)}</b>
          <span>${psmM(l.stock_ml)}${l.bobines ? " · " + escHtml(String(Math.round(l.bobines * 10) / 10).replace(".", ",")) + " bob." : ""}</span>
          <span>${nbOf ? psmM(l.reserve_ml) + " · " + nbOf + " OF" : "—"}</span>
          <span>${(l.achats || []).length ? psmM(l.a_recevoir_ml) + `<small> · ${escHtml(psmJourCourt(l.achats[0].livraison))}</small>` : "—"}</span>
          <span>${psmPrix(l.prix_m2)}</span>
          <button type="button" class="psm-copier" onclick="event.preventDefault();event.stopPropagation();psmCopier(${mi},${li})" title="Copier le texte pour un commercial">Copier</button>
        </summary>
        <div class="psm-rd">
          ${l.fournisseur ? `<div><span>Fournisseur principal</span> ${escHtml(l.fournisseur)}</div>` : ""}
          ${dossiers ? `<div><span>Dossiers au planning</span><ul>${dossiers}</ul></div>` : `<div><span>Aucun dossier du planning n'utilise cette laize.</span></div>`}
          ${(l.achats || []).length ? `<div><span>Commandes fournisseurs</span><ul>${l.achats.map(a => `<li><a class="psm-lien" target="_blank" rel="noopener" href="${escAttr(psmLienCommande(a))}" title="Ouvrir la commande dans l'ERP, nouvel onglet">${a.livraison ? escHtml(psmJour(a.livraison)) : "date ?"}${a.retard_j ? " (retard " + a.retard_j + " j)" : ""} · ${psmM(a.reste_ml)}${a.bobines ? " · " + escHtml(String(a.bobines).replace(".", ",")) + " bob." : ""} · ${escHtml(a.fournisseur || "")} · cde ${escHtml(String(a.numero))}</a></li>`).join("")}</ul></div>` : ""}
        </div>
      </details>`;
    }).join("");
    return `<div class="psm-rm">
      <div class="psm-rm-t"><a class="psm-mat-lien" href="${escAttr(psmLienStock(m.matiere_id))}" target="_blank" rel="noopener" data-bulle="Ouvrir la fiche dans MyStock"><b>${psmHl(m.designation || m.reference || "—", motsR)}</b></a><span>${psmHl([m.reference, m.categorie].filter(Boolean).join(" · "), motsR)}</span></div>
      ${lignes ? `<div class="psm-rg psm-rg-h"><span>Laize</span><span>Stock libre</span><span>En rayon</span><span>Réservé planning</span><span>À recevoir</span><span>Prix rendu</span><span></span></div>${lignes}`
        : `<div class="psm-rech-vide">Ni stock, ni besoin au planning, ni commande en cours pour cette matière.</div>`}
    </div>`;
  }).join("") + `<div class="psm-rech-note">Stock libre = en rayon − ce que consomment les dossiers au planning ; les commandes à recevoir n'y sont pas comptées. Prix : achat + transport, fournisseur principal${res[0] && res[0].prix_maj_le ? ", revu le " + escHtml(psmJour(res[0].prix_maj_le)) : ""}.</div>` + dosHtml;
}

function psmLienDossier(d) {
  const p = new URLSearchParams();
  if (d.machine_id) p.set("machine", String(d.machine_id));
  p.set("dossier", String(d.id));
  return "/planning?" + p.toString();
}

// Écran Commandes fournisseurs de l'ERP, toutes positions, filtré sur le numéro.
function psmLienCommande(a) {
  return "/erp#/commandes_fournisseur?position=&fc.numero=" + encodeURIComponent("egal:" + a.numero);
}

function psmJour(iso) {
  const d = new Date(String(iso).slice(0, 10) + "T12:00:00");
  return isNaN(d) ? String(iso).slice(0, 10) : d.toLocaleDateString("fr-FR", { weekday: "short", day: "2-digit", month: "2-digit" });
}

function psmCopier(mi, li) {
  const m = (PSM.rech.res || [])[mi];
  const l = m && (m.laizes || [])[li];
  if (!l) return;
  const libre = l.libre_ml == null ? "stock libre non calculable" : l.libre_ml < -0.5 ? "plus de stock libre" : psmM(l.libre_ml) + " libres";
  const txt = `${m.designation || m.reference} — laize ${psmLaize(l.laize_mm)} : ${libre}`
    + ((l.achats || []).length ? `, ${psmM(l.a_recevoir_ml)} en commande (livraison prévue ${psmJourCourt(l.achats[0].livraison)})` : "")
    + (l.prix_m2 != null ? `. Prix rendu ${psmPrix(l.prix_m2)}.` : ".");
  const ok = () => showToast("Texte copié.", "success");
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(txt).then(ok, () => showToast("Copie impossible.", "danger"));
  } else {
    showToast("Copie impossible.", "danger");
  }
}
