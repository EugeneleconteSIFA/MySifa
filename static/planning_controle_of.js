/*
 * MySifa — Planning › OF et fiches.
 *
 * Besoin du responsable industriel (décembre 2026) : vérifier d'un coup d'œil
 * que chaque dossier du planning est relié à son OF importé et à sa fiche
 * technique, et que les deux disent la même chose. Même geste que
 * « Stock matière » (static/planning_stock_matiere.js) : un bouton qui allume
 * une bande au pied de chaque dossier. Les deux bandes se partagent la même
 * place : en allumer une éteint l'autre.
 *
 * Aucune requête de plus : le créneau porte déjà ce qu'il faut
 * (`has_of`, `of_numero`, `ft_id`, `fiche_ecart`, cf. _slot_payload de
 * app/routers/planning.py).
 *
 * Chargé AVANT le script principal du Planning : il ne fait que déclarer.
 * render(), renderTL(), escHtml(), escAttr() appartiennent au script
 * principal et ne sont lus qu'à l'appel.
 */
globalThis.PCO = { actif: false, _urlDit: false, _prefLue: false };

const PCO_CLE_PREF = "mysifa.planning.of";

// Appelé à la fin de load(), avant le stock matière qui en tient compte.
function pcoApresChargement() {
  if (!PCO._prefLue) {
    PCO._prefLue = true;
    if (!PCO._urlDit) {
      try { PCO.actif = localStorage.getItem(PCO_CLE_PREF) === "1"; } catch (_) {}
    }
    if (PCO.actif && window.PSM) PSM.actif = false;
  }
  pcoAppliquerClasse();
}

function pcoAppliquerClasse() {
  document.body.classList.toggle("pco-on", !!PCO.actif);
}

function pcoBasculer() {
  PCO.actif = !PCO.actif;
  try { localStorage.setItem(PCO_CLE_PREF, PCO.actif ? "1" : "0"); } catch (_) {}
  if (PCO.actif && window.PSM && PSM.actif) {
    PSM.actif = false;
    try { localStorage.setItem("mysifa.planning.stock", "0"); } catch (_) {}
    if (typeof psmAppliquerClasse === "function") psmAppliquerClasse();
  }
  pcoAppliquerClasse();
  render();
  if (typeof planningSyncUrl === "function") planningSyncUrl();
}

// Le stock matière s'allume : la bande OF et fiches lui laisse la place.
function pcoEteindre() {
  if (!PCO.actif) return;
  PCO.actif = false;
  try { localStorage.setItem(PCO_CLE_PREF, "0"); } catch (_) {}
  pcoAppliquerClasse();
}

function pcoBoutonHtml() {
  const on = PCO.actif;
  return `<button type="button" class="psm-btn${on ? " psm-btn-on" : ""}" onclick="pcoBasculer()" aria-pressed="${on ? "true" : "false"}"
      title="Afficher sur chaque dossier s'il est relié à son OF et à sa fiche technique"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"></path><path d="M14 3v6h6"></path><path d="m9 15 2 2 4-4"></path></svg> OF et fiches</button>`;
}

// Ce que dit un dossier : état global, texte court, état de chaque document.
// Fonction pure, rejouée par tests/test_planning_controle_of.py (node).
function pcoVue(s) {
  const of = !!s.has_of;
  const fiche = s.ft_id != null;
  const ec = s.fiche_ecart || null;
  const num = s.of_numero ? "OF " + s.of_numero : "OF ✓";
  let cls, txt;
  let etatOf = of ? "ok" : "manque";
  let etatFiche = fiche ? "ok" : "manque";
  if (!of && !fiche) {
    cls = "manque"; txt = "ni OF ni fiche";
  } else if (!of) {
    cls = "manque"; txt = "OF non relié · fiche ✓";
  } else if (!fiche) {
    cls = "manque"; txt = num + " · fiche introuvable";
  } else if (ec && ec.autre_produit) {
    cls = "manque"; txt = "OF d'un autre produit que la fiche";
    etatOf = etatFiche = "manque";
  } else if (ec) {
    const champs = (ec.champs || []).filter(Boolean);
    cls = "juste"; txt = "OF ≠ fiche" + (champs.length ? " : " + champs.join(", ") : "");
    etatOf = etatFiche = "juste";
  } else {
    cls = "ok"; txt = num + " · fiche ✓";
  }
  return { cls, txt, etatOf, etatFiche };
}

function pcoSlotHtml(s) {
  if (!PCO.actif || !s || !s.entry_id || s.statut === "termine") return "";
  const v = pcoVue(s);
  return `<div class="psm-foot psm-${v.cls}"><span class="psm-txt">${escHtml(v.txt)}</span><span class="pco-bar"><span class="pco-seg pco-${v.etatOf}"></span><span class="pco-seg pco-${v.etatFiche}"></span></span></div>`;
}

// Survol d'un dossier quand « OF et fiches » est allumé (retour du
// 07/12/2026) : un aperçu de l'OF, rien d'autre. L'état OF / fiche en tête,
// puis le PDF de l'OF relié. Le PDF n'est demandé qu'après un court arrêt sur
// le dossier (pcoTipCharger), pour ne pas générer un OF à chaque dossier
// traversé par la souris.
function pcoTipHtml(s) {
  const v = pcoVue(s);
  const lib = { ok: "relié", manque: "manquant", juste: "en écart" };
  const etat = `<div class="pco-tip-etat psm-${v.cls}">
      <span class="pco-tip-txt">${escHtml(v.txt)}</span>
      <span class="pco-tip-docs">
        <span class="pco-tip-doc"><span class="pco-seg pco-${v.etatOf}"></span>OF ${lib[v.etatOf]}</span>
        <span class="pco-tip-doc"><span class="pco-seg pco-${v.etatFiche}"></span>Fiche ${lib[v.etatFiche]}</span>
      </span>
    </div>`;
  const corps = s.of_id
    ? `<div class="pco-tip-pdf" data-of="${escAttr(String(s.of_id))}"><span class="pco-tip-attente">Aperçu de l'OF…</span></div>`
    : `<div class="pco-tip-vide">Aucun OF relié à ce dossier.</div>`;
  return etat + corps;
}

function pcoTipCharger(tip) {
  const zone = tip && tip.querySelector(".pco-tip-pdf[data-of]");
  if (!zone) return;
  setTimeout(() => {
    if (!tip.isConnected) return;
    const f = document.createElement("iframe");
    f.className = "pco-tip-iframe";
    f.setAttribute("tabindex", "-1");
    f.src = "/api/of/" + encodeURIComponent(zone.dataset.of) + "/pdf-preview#toolbar=0&navpanes=0&view=FitH";
    zone.appendChild(f);
  }, 350);
}

if (typeof module !== "undefined") module.exports = { pcoVue, pcoTipHtml };
