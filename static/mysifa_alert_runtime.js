/* MySifa — Runtime des alertes maintenance côté opérateur.
 *
 * Polleur 15 s qui interroge /api/maintenance/alerts/active et affiche les
 * alertes retournées avec le même style que le mode test (.ta-sim, .ta-chip).
 * À la validation, POST sur /api/maintenance/alerts/{id}/ack puis fermeture.
 *
 * Usage : <script src="/static/mysifa_alert_runtime.js"></script>
 *         <script>MysifaAlerts.start();</script>
 */
(function() {
  'use strict';

  // ── Injection CSS (les mêmes règles que /settings, pour que /prod soit autonome) ──
  (function injectAlertCSS() {
    if (document.getElementById('mysifa-alert-runtime-css')) return;
    const style = document.createElement('style');
    style.id = 'mysifa-alert-runtime-css';
    style.textContent = [
      /* v2.3.20 — CSS de positionnement réécrit depuis zéro. Approche simple :
         .ta-sim-alert est en position:fixed (dans le viewport), pas dans un
         parent flex/absolute. Toutes les propriétés critiques ont !important
         pour bloquer tout override futur. */

      /* CONTAINER : plein viewport transparent, capture les clics uniquement en mode bloquant */
      '.ta-sim{position:fixed;inset:0;z-index:2000;pointer-events:none;box-sizing:border-box}',
      '.ta-sim.ta-blocking{background:rgba(0,0,0,.45);pointer-events:auto;animation:taSimFade .15s ease-out}',
      /* v2.3.26 : les alertes bloquantes ne peuvent pas être réduites — bouton "-" masqué */
      '.ta-sim.ta-blocking .ta-sim-min{display:none !important}',

      /* ALERTE : positionnée dans le viewport (fixed), indépendante du container */
      '.ta-sim-alert{position:fixed !important;background:var(--card);border:2px solid var(--accent);border-radius:12px;box-shadow:0 16px 48px rgba(0,0,0,.5);padding:16px 18px;max-height:calc(100vh - 40px);overflow-y:auto;animation:taSimSlide .2s ease-out;pointer-events:auto;box-sizing:border-box;transition:width .18s ease,height .18s ease,padding .18s ease,border-radius .18s ease}',

      /* TAILLES : largeur fixe avec fallback viewport */
      '.ta-sz-small .ta-sim-alert{width:260px !important;max-width:calc(100vw - 40px) !important}',
      '.ta-sz-medium .ta-sim-alert{width:340px !important;max-width:calc(100vw - 40px) !important}',
      '.ta-sz-large .ta-sim-alert{width:440px !important;max-width:calc(100vw - 40px) !important}',

      /* PLACEMENTS : ancrage direct dans le viewport avec reset explicite des autres axes */
      '.ta-sim.ta-pl-top-right .ta-sim-alert{top:20px !important;right:20px !important;left:auto !important;bottom:auto !important;transform:none !important}',
      '.ta-sim.ta-pl-center .ta-sim-alert{top:50% !important;left:50% !important;right:auto !important;bottom:auto !important;transform:translate(-50%,-50%) !important}',

      /* Titre et boutons */
      '.ta-sim-title{font-size:18px;font-weight:700;color:var(--text);margin-bottom:16px;padding-bottom:12px;border-bottom:2px solid var(--accent);line-height:1.3;letter-spacing:-0.01em;cursor:grab;user-select:none}',
      '.ta-sim-title.ta-dragging{cursor:grabbing}',
      '.ta-sim-actions{display:flex;gap:6px;margin-top:10px}',
      '.ta-sim-btn{flex:1;padding:9px;border-radius:8px;font-size:13px;font-weight:600;border:none;cursor:pointer;font-family:inherit;background:var(--accent);color:#fff}',
      '.ta-sim-btn:hover{filter:brightness(1.05)}',

      /* Bouton minimize (en haut-droite de l'alerte) */
      '.ta-sim-min{position:absolute;top:10px;right:12px;background:transparent;border:none;padding:6px;cursor:pointer;color:var(--muted);border-radius:6px;line-height:0;transition:background .12s,color .12s;z-index:1}',
      '.ta-sim-min:hover{background:var(--bg);color:var(--text)}',
      '.ta-sim-restore-icon{display:none;align-items:center;justify-content:center;width:100%;height:100%;color:#fff}',

      /* État minimize : bulle 56x56 (override le placement/taille via ta-minimized qui est plus spécifique) */
      '.ta-sim-alert.ta-minimized{width:56px !important;height:56px !important;min-width:0;max-width:56px !important;padding:0 !important;border-radius:50% !important;cursor:pointer;background:var(--accent);border-color:var(--accent);overflow:hidden;display:flex;align-items:center;justify-content:center;box-shadow:0 6px 20px rgba(0,0,0,.4);animation:taMinPulse 1.8s ease-in-out infinite}',
      '.ta-sim-alert.ta-minimized>*:not(.ta-sim-restore-icon){display:none !important}',
      '.ta-sim-alert.ta-minimized .ta-sim-restore-icon{display:flex}',
      '.ta-sim-alert.ta-minimized:hover{filter:brightness(1.08);animation:none}',

      /* Chips (réponses) */
      '.ta-chip{display:inline-flex;align-items:center;padding:5px 11px;border-radius:999px;border:1.5px solid var(--border);background:var(--bg);color:var(--text);font-size:12px;font-weight:500;cursor:pointer;user-select:none;transition:background .12s ease,color .12s ease,border-color .12s ease;font-family:inherit;line-height:1.2}',
      '.ta-chip input{position:absolute;opacity:0;width:0;height:0;pointer-events:none}',
      '.ta-chip:hover{border-color:var(--accent)}',
      '.ta-chip:has(input:checked){background:var(--accent);color:#fff;border-color:var(--accent)}',
      '.ta-chip span{white-space:nowrap}',
      '.ta-chip-other{border-style:dashed}',

      /* Animations */
      '@keyframes taSimFade{from{opacity:0}to{opacity:1}}',
      '@keyframes taSimSlide{from{opacity:0;transform:translateY(-6px)}to{opacity:1;transform:translateY(0)}}',
      '@keyframes taMinPulse{0%,100%{box-shadow:0 6px 20px rgba(0,0,0,.4)}50%{box-shadow:0 6px 20px rgba(0,0,0,.4),0 0 0 10px color-mix(in srgb,var(--accent,#22d3ee) 28%,transparent)}}',

      /* Mobile : marges réduites, largeur presque pleine */
      '@media(max-width:600px){.ta-sim-alert{padding:14px}.ta-sz-small .ta-sim-alert,.ta-sz-medium .ta-sim-alert,.ta-sz-large .ta-sim-alert{width:calc(100vw - 24px) !important;max-width:calc(100vw - 24px) !important}.ta-sim.ta-pl-top-right .ta-sim-alert{top:12px !important;right:12px !important}}',

      /* Aperçu dans le formulaire d'alerte : même carte, posée dans le flux */
      '.ta-apercu .ta-sim-alert{position:static !important;transform:none !important;max-height:none;animation:none;box-shadow:0 6px 20px rgba(0,0,0,.12);max-width:100% !important}',
      '.ta-apercu .ta-sim-min,.ta-apercu .ta-sim-restore-icon{display:none !important}',
      '.ta-apercu .ta-sim-title{cursor:default}',
      '.ta-cl-ecart{font-size:11px;font-weight:600;color:var(--muted);min-width:52px;text-align:right;font-variant-numeric:tabular-nums}',
      /* Bouton "Quitter le test" du simulateur — fixed indépendant */
      '.ta-sim-exit{position:fixed;top:12px;left:12px;z-index:2100;background:rgba(0,0,0,.7);color:#fff;border:none;padding:6px 12px;border-radius:6px;font-size:12px;font-family:inherit;cursor:pointer;pointer-events:auto}',
      '.ta-sim-exit:hover{background:rgba(0,0,0,.9)}',
      /* Test lancé à la demande : « Fermer » sans rien enregistrer */
      '.ta-sim-btn.ta-fermer-demande{flex:0 0 auto;padding:9px 14px;background:var(--bg);color:var(--text);border:1px solid var(--border)}',
      '.ta-sim-btn.ta-fermer-demande.ta-confirmer{background:var(--danger);color:white;border-color:var(--danger)}',
      /* Pesée d'étiquettes : grammage de colle calculé sous chaque valeur */
      '.ta-cl-colle{flex:0 0 auto;min-width:62px;text-align:right;font-size:12px;font-weight:700;color:var(--accent);font-variant-numeric:tabular-nums;white-space:nowrap}',
      '.ta-cl-colle.ta-neg{color:var(--danger)}',
      '.ta-cl-calc{flex:0 0 auto;width:30px;height:30px;display:inline-flex;align-items:center;justify-content:center;border-radius:7px;border:1px solid var(--border);background:var(--bg);color:var(--accent);cursor:pointer;padding:0}',
      '.ta-cl-calc:hover{border-color:var(--accent)}',
      '.ta-cl-calc.on{background:var(--accent);border-color:var(--accent);color:var(--card)}',
      '.ta-cl-fronts-note{font-size:11px;color:var(--muted);margin:-2px 0 6px 0}',
      '.ta-cl-colle-calc{margin-top:8px;padding:8px 10px;border-radius:8px;background:var(--accent-bg);font-size:12px;color:var(--text2);display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;line-height:1.4}',
      '.ta-cl-colle-calc label{display:inline-flex;align-items:center;gap:6px;font-weight:600;white-space:nowrap;margin:0}',
      '.ta-cl-colle-calc .ta-cl-colle-nb{width:52px !important;flex:0 0 52px;min-width:0;padding:4px 6px;border-radius:6px;border:1px solid var(--border);background:var(--card);color:var(--text);font:inherit;font-size:12px;text-align:center}',
      '.ta-cl-colle-res{flex:1 1 160px;min-width:0}',
      '.ta-cl-colle-res.ta-manque{color:var(--danger);font-weight:600}',
      '.ta-cl-colle-zone{flex:1 1 100%;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px 8px;padding-top:6px;border-top:1px solid var(--border)}',
      '.ta-cl-colle-zone[hidden]{display:none}',
      '.ta-cl-colle-zone .ta-cz-seg{grid-column:1/-1;display:flex;gap:6px;align-items:center;flex-wrap:wrap}',
      '.ta-cl-colle-zone .ta-cz-seg button{padding:4px 10px;border-radius:6px;border:1px solid var(--border);background:var(--card);color:var(--text2);font:inherit;font-size:12px;font-weight:600;cursor:pointer}',
      '.ta-cl-colle-zone .ta-cz-seg button.on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}',
      '.ta-cl-colle-zone .ta-cz-seg .ta-cz-dossier{margin-left:auto;border:none;background:none;color:var(--accent);padding:4px 0}',
      '.ta-cl-colle-zone label{display:flex;flex-direction:column;gap:2px;font-size:10px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.4px;white-space:nowrap}',
      '.ta-cl-colle-zone input{width:100% !important;min-width:0;box-sizing:border-box;padding:5px 7px;border-radius:6px;border:1px solid var(--border);background:var(--card);color:var(--text);font:inherit;font-size:13px;text-transform:none;letter-spacing:0}',
      '.ta-cl-colle-zone .ta-cz-aide{grid-column:1/-1;font-size:11px;color:var(--muted);text-transform:none;letter-spacing:0;font-weight:400;white-space:normal}',
      '.ta-cl-colle-regl{flex:0 0 auto;padding:4px 10px;border-radius:6px;border:1px solid var(--accent);background:var(--card);color:var(--accent);font:inherit;font-size:12px;font-weight:600;cursor:pointer}',

      /* Sections du contrôle produit (10/12/2026) : tests visuels validés
         d'un geste, tests techniques (mesures). */
      '.ta-section{margin-bottom:14px}',
      '.ta-section-titre{display:flex;align-items:center;gap:8px;font-size:11px;font-weight:700;color:var(--text2);text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px}',
      '.ta-section-titre span.n{display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;border-radius:50%;background:var(--accent-bg);color:var(--accent);font-size:10px;letter-spacing:0}',
      '.ta-visuels{display:flex;flex-direction:column;border:1px solid var(--border);border-radius:10px;overflow:hidden;background:var(--card)}',
      '.ta-vis + .ta-vis{border-top:1px solid var(--border)}',
      '.ta-vis-ligne{display:flex;align-items:center;gap:10px;width:100%;padding:10px 12px;border:none;background:transparent;color:var(--text);font:inherit;font-size:13px;font-weight:600;text-align:left;cursor:pointer}',
      '.ta-vis-lbl{flex:1;min-width:0;line-height:1.3}',
      '.ta-vis-court{display:none}',
      '.ta-cl-q-unite{display:none;font-weight:500;color:var(--muted)}',
      '.ta-vis-etat:empty{display:none}',
      '.ta-visuels[hidden]{display:none !important}',
      '.ta-cl-item[hidden]{display:none !important}',
      '.ta-section-visuels .ta-visuels{margin-top:8px}',
      '.ta-vis-ok.ta-off{opacity:.45;cursor:default}',
      '.ta-vis-nc{display:flex;align-items:center;gap:10px;width:100%;margin-top:6px;padding:10px 14px;border-radius:10px;border:1px solid var(--border);background:var(--card);color:var(--danger);font:inherit;font-size:13px;font-weight:700;text-align:left;cursor:pointer}',
      '.ta-vis-nc-txt{flex:1}',
      '.ta-vis-nc-chev{transition:transform .12s}',
      '.ta-vis-nc.ta-actif{border-color:var(--danger)}',
      '.ta-vis-nc.ta-actif .ta-vis-nc-chev{transform:rotate(90deg)}',
      '.ta-vis-nc.ta-nc{background:color-mix(in srgb,var(--danger) 10%,var(--card))}',
      '.ta-vis-etat{flex:0 0 auto;font-size:11px;font-weight:700;padding:3px 9px;border-radius:999px;background:var(--bg);color:var(--muted);white-space:nowrap}',
      '.ta-vis.ok .ta-vis-etat{background:color-mix(in srgb,var(--success) 16%,transparent);color:var(--success)}',
      '.ta-vis.defaut .ta-vis-etat{background:var(--danger);color:white}',
      '.ta-vis.defaut .ta-vis-ligne{color:var(--danger)}',
      '.ta-vis-detail{padding:0 12px 12px 12px}',
      '.ta-vis-detail[hidden]{display:none}',
      '.ta-vis-signaler{font-size:11px;color:var(--muted);margin-bottom:6px}',
      '.ta-vis-ok{display:flex;align-items:center;gap:12px;margin-top:0;padding:12px 14px;border-radius:10px;border:2px solid var(--border);background:var(--card);cursor:pointer;user-select:none;transition:border-color .12s,background .12s}',
      '.ta-vis-ok input{width:22px;height:22px;flex:0 0 22px;margin:0;accent-color:var(--success);cursor:pointer}',
      '.ta-vis-ok b{display:block;font-size:14px;color:var(--text)}',
      '.ta-vis-ok small{display:block;font-size:11px;color:var(--muted);margin-top:2px}',
      '.ta-vis-ok:has(input:checked){border-color:var(--success);background:color-mix(in srgb,var(--success) 10%,var(--card))}',

      /* Rangée dans le panneau fixe de la saisie prod : la carte perd son
         habit de fenêtre (position, ombre, bouton réduire, glisser). */
      '.ta-sim.ta-dans-panneau{position:static !important;inset:auto;z-index:auto;pointer-events:auto;background:none !important}',
      '.ta-dans-panneau .ta-sim-alert{position:static !important;width:auto !important;max-width:none !important;max-height:none;overflow:visible;transform:none !important;box-shadow:none;border:none;border-radius:0;padding:0;background:transparent;animation:none}',
      '.ta-dans-panneau .ta-sim-min,.ta-dans-panneau .ta-sim-restore-icon{display:none !important}',
      '.ta-dans-panneau .ta-sim-title{display:none}',
      '.ta-dans-panneau .ta-sim-desc{margin:0 0 12px 0 !important}',
      '.ta-dans-panneau .ta-sim-actions{position:sticky;bottom:0;padding:10px 0 2px;background:var(--card);margin-top:6px}',
      '.ta-dans-panneau .ta-sim-btn{padding:12px;font-size:14px}'
    ].join('\n');
    document.head.appendChild(style);
  })();


  const POLL_INTERVAL_MS = 15000;
  const FETCH_OPTS = { credentials: 'same-origin' };

  let _settings = { placement: 'top-right', size: 'medium', block_production: false, stack_mode: 'queue', min_gap_minutes: 5 };
  let _displayed = new Map();  // v2.2.66 : id → wrap DOM element (pour pouvoir fermer côté client si backend a ack en silence)
  // v2.3.6 : file d'attente de resolvers pour waitForBlockingAck()
  let _blockingAckResolvers = [];  // [{resolve, reject}]
  // v2.3.9 : Set des IDs d'alertes affichées via showBlockingAlerts. Ces alertes
  // ne sont PAS dans /alerts/active (retirées en v2.2.89 pour after_calage),
  // donc le poll cleanup les supprimerait à chaque itération sans ce flag.
  let _displayedBlocking = new Set();
  let _pollTimer = null;
  let _started = false;

  function _esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function _attr(s) { return _esc(s); }

  function _toast(msg, isErr) {
    // v2.3.32 : préfère le showToast de la page (fabrication_page.py) qui
    // utilise le style vert "Saisie enregistrée" en bas au centre. Fallback
    // vers le toast global html.py (bottom-right) si le page-level manque.
    if (typeof window.showToast === 'function') {
      try { return window.showToast(msg, isErr ? 'danger' : 'success'); } catch(_) {}
    }
    if (typeof window.toast === 'function') return window.toast(msg, !!isErr);
    if (window.console) window.console.log('[alerts]', msg);
  }

  function _stripAutoPrefix(nom) {
    // Retire le préfixe "Contrôle : XX – " des alertes auto-générées pour
    // l'affichage opérateur — on garde le nom canonique en base mais on
    // n'expose que le libellé du code à l'opérateur.
    if (!nom) return '';
    return String(nom).replace(/^Contr[oôö]le\s*:\s*\d+\s*[–\-]\s*/i, '');
  }

  function _triggerLabel(t) {
    if (!t || !t.type) return 'Déclencheur non défini';
    // v2.5.6 : 'manual' est un type obsolète, retiré du formulaire. Il ne
    // remonte plus jamais dans /alerts/active — libellé conservé pour les
    // fiches historiques encore stockées avec.
    if (t.type === 'manual')   return 'Manuel — obsolète, ne déclenche rien';
    if (t.type === 'periodic') {
      const m = (t.interval_minutes != null) ? t.interval_minutes
                : (t.interval_hours != null ? Math.round(t.interval_hours * 60) : '?');
      return 'Périodique — toutes les ' + m + ' min, en production';
    }
    if (t.type === 'calendar') return 'Calendaire — ' + (t.time || '??:??');
    if (t.type === 'event')    return 'Événementiel';
    return String(t.type);
  }

  async function _loadSettings() {
    try {
      const r = await fetch('/api/maintenance/alert-settings', FETCH_OPTS);
      if (!r.ok) return;
      const s = await r.json();
      let placement = s.placement || 'center';
      if (placement !== 'center' && placement !== 'top-right' && placement !== 'bottom-right') placement = 'center';
      let minGap = 5;
      if(s.min_gap_minutes != null){
        const parsed = parseInt(s.min_gap_minutes, 10);
        if(!isNaN(parsed) && parsed >= 0) minGap = parsed;
      }
      _settings = {
        placement: placement,
        size: s.size || 'medium',
        block_production: !!s.block_production,
        stack_mode: 'queue',
        min_gap_minutes: minGap,
      };
    } catch (e) { /* défaut conservé */ }
  }

  async function _fetchActive() {
    try {
      const r = await fetch('/api/maintenance/alerts/active', FETCH_OPTS);
      if (!r.ok) return { items: [] };
      return await r.json();
    } catch (e) { return { items: [] }; }
  }

  function _normalizeAlert(a) {
    const p = a.params || {};
    const trig = Object.assign({}, p.trigger || {});
    if (trig.interval_minutes == null && trig.interval_hours != null) {
      trig.interval_minutes = Math.round(Number(trig.interval_hours) * 60);
    }
    const tgt = p.target || {};
    let machines = Array.isArray(tgt.machines) ? tgt.machines : ['*'];
    const val = Object.assign({ button_label: 'Valider' }, p.validation || {});
    const dismiss = Object.assign({ enabled: false, label: 'Fermer l\'alerte' }, p.dismiss_button || {});
    const cl = Object.assign({ enabled: false, items: [] }, p.checklist || {});
    if (!Array.isArray(cl.items)) cl.items = [];
    cl.items = cl.items.map(it => {
      if (typeof it === 'string') return { type: 'choice', label: it, responses: ['Conforme'], multi: true };
      const t = (it && it.type) || 'choice';
      if (t === 'value') {
        return {
          type: 'value', label: (it && it.label) || '',
          unit: (it && it.unit) || '',
          min: (it && it.min != null && it.min !== '') ? Number(it.min) : null,
          max: (it && it.max != null && it.max !== '') ? Number(it.max) : null,
          required: !!(it && it.required),
          // Plusieurs mesures (début / milieu / fin de prod…) : un champ par
          // libellé, réponse rendue en liste. Vide = une seule valeur.
          points: (Array.isArray(it && it.points) ? it.points : []).map(x => String(x || '').trim()).filter(Boolean),
          // Nombre libre : l'opérateur ajoute ses mesures (« Front 1 », « Front 2 »…).
          points_libres: !!(it && it.points_libres),
          libelle_point: (it && typeof it.libelle_point === 'string' && it.libelle_point.trim()) ? it.libelle_point.trim() : 'Mesure',
          min_points: Math.max(1, parseInt(it && it.min_points, 10) || 1),
          max_points: Math.max(1, parseInt(it && it.max_points, 10) || 50),
          placeholder: (it && typeof it.placeholder === 'string') ? it.placeholder : '',
          help: (it && typeof it.help === 'string') ? it.help : '',
          target_value: (it && it.target_value != null && it.target_value !== '' && isFinite(Number(it.target_value))) ? Number(it.target_value) : null,
          out_of_range_is_nc: !!(it && it.out_of_range_is_nc),
          calcul_colle: !!(it && it.calcul_colle),
          si_imprime: !!(it && it.si_imprime),
          une_fois_par_dossier: !!(it && it.une_fois_par_dossier),
          id: (it && it.id) ? String(it.id) : '',
        };
      }
      const responses = Array.isArray(it && it.responses) ? it.responses.filter(r => typeof r === 'string' && r.trim()) : [];
      // v2.5.21 : comment_responses — réponses marquées COM par l'admin. Les
      // choisir ouvre une zone de commentaire obligatoire sous la question et
      // bloque Valider tant qu'elle est vide.
      const comResponses = Array.isArray(it && it.comment_responses)
        ? it.comment_responses.filter(r => typeof r === 'string' && r.trim())
        : [];
      return {
        type: 'choice', label: (it && it.label) || '',
        responses: responses.length ? responses : ['Conforme'],
        multi: (it && it.multi === false) ? false : true,
        allow_other: !!(it && it.allow_other),
        required: !!(it && it.required),
        comment_responses: comResponses,
        other_needs_comment: !!(it && it.other_needs_comment),
        help: (it && typeof it.help === 'string') ? it.help : '',
        visuel: !!(it && it.visuel),
        si_imprime: !!(it && it.si_imprime),
        une_fois_par_dossier: !!(it && it.une_fois_par_dossier),
        id: (it && it.id) ? String(it.id) : '',
      };
    });
    const description = (typeof p.description === 'string') ? p.description : '';
    // v2.3.12 : placement + size par alerte (fallback sur les défauts si absent)
    const _pl = ['top-right','center','panneau'].indexOf(p && p.placement) >= 0 ? p.placement : null;  // v2.3.17
    const _sz = ['small','medium','large'].indexOf(p && p.size) >= 0 ? p.size : null;
    return { id: a.id, nom: a.nom, linked_maint_code: a.linked_maint_code || '',
             description: description,
             trigger: trig, target: { machines }, validation: val, checklist: cl,
             dismiss_button: dismiss,
             block_production: !!(p && p.block_production),
             placement: _pl, size: _sz };  // v2.3.12
  }

  function _onValueInput(inp) {
    const item = inp.closest('.ta-cl-item');
    if (!item) return;
    const minAttr = item.getAttribute('data-min');
    const maxAttr = item.getAttribute('data-max');
    const v = parseFloat(inp.value);
    let oor = false;
    if (!isNaN(v)) {
      if (minAttr !== null && minAttr !== '' && v < parseFloat(minAttr)) oor = true;
      if (maxAttr !== null && maxAttr !== '' && v > parseFloat(maxAttr)) oor = true;
    }
    inp.style.borderColor = oor ? 'var(--danger)' : 'var(--border)';
    inp.style.color = oor ? 'var(--danger)' : 'var(--text)';
    // Écart à la cible, affiché à droite de la mesure.
    const ecartEl = inp.parentElement && inp.parentElement.querySelector('.ta-cl-ecart');
    const cibleAttr = item.getAttribute('data-cible');
    if (ecartEl && cibleAttr !== null && cibleAttr !== '') {
      if (isNaN(v)) { ecartEl.textContent = ''; }
      else {
        const e = Math.round((v - parseFloat(cibleAttr)) * 1000) / 1000;
        ecartEl.textContent = 'écart ' + (e > 0 ? '+' : (e < 0 ? '−' : '')) + String(Math.abs(e)).replace('.', ',');
        ecartEl.style.color = oor ? 'var(--danger)' : 'var(--muted)';
      }
    }
    if (item.getAttribute('data-colle') === '1') _majColleValeur(inp);
    if (_calcItem === item) { const P = _colleApi(); if (P && P.rafraichirCalculette) P.rafraichirCalculette(); }
  }
  window._mysifaAlertOnValueInput = _onValueInput;

  // ── Pesée d'étiquettes : grammage de colle (question `calcul_colle`) ──
  // Le calcul et ses réglages (format, papier, encre, nombre d'étiquettes
  // pesées) sont ceux du widget Poids de colle (static/mysifa_poids_colle.js)
  // pour le dossier en cours. Sans le widget (pages hors saisie prod), rien
  // ne s'affiche.
  function _colleApi() {
    const P = window.MySifaPoidsColle;
    return (P && typeof P.grammage === 'function' && typeof P.pret === 'function') ? P : null;
  }
  function _fmt1(v) {
    return Number(v).toLocaleString('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  }
  function _majColleValeur(inp) {
    const P = _colleApi();
    const out = inp.parentElement && inp.parentElement.querySelector('.ta-cl-colle');
    if (!P || !out) return;
    const v = parseFloat(String(inp.value).replace(',', '.'));
    out.classList.remove('ta-neg');
    out.title = '';
    if (!(v > 0)) { out.textContent = ''; return; }
    const r = P.grammage(v);
    if (r.adhesif == null) { out.textContent = '—'; out.title = r.manque || ''; return; }
    out.textContent = _fmt1(r.adhesif) + ' g/m²';
    out.title = 'Grammage de colle';
    if (r.adhesif < 0) { out.classList.add('ta-neg'); out.title = 'Négatif : poids pesé ou grammage du papier à revoir'; }
  }
  function _majColleItem(item) {
    const P = _colleApi();
    const calc = item.querySelector('.ta-cl-colle-calc');
    if (!P || !calc) return;
    const nb = calc.querySelector('.ta-cl-colle-nb');
    if (nb && document.activeElement !== nb) nb.value = P.nombre ? String(P.nombre() || '') : '';
    const res = calc.querySelector('.ta-cl-colle-res');
    const test = P.grammage(1);
    const zone = calc.querySelector('.ta-cl-colle-zone');
    const regl = calc.querySelector('.ta-cl-colle-regl');
    if (test.adhesif == null) {
      res.textContent = 'Calcul impossible : ' + String(test.manque || '').replace(/\.$/, '').toLowerCase() + '.';
      res.classList.add('ta-manque');
      // Un réglage manque : les champs s'ouvrent d'eux-mêmes, une fois.
      if (zone && !item._colleOuvertAuto) { item._colleOuvertAuto = true; zone.hidden = false; }
    } else {
      res.textContent = P.resume ? P.resume() : '';
      res.classList.remove('ta-manque');
    }
    if (zone && P.valeurs) {
      const v = P.valeurs();
      const ronde = v.forme === 'ronde';
      zone.querySelectorAll('[data-forme]').forEach(b => b.classList.toggle('on', b.getAttribute('data-forme') === (ronde ? 'ronde' : 'rectangle')));
      zone.querySelectorAll('[data-pour]').forEach(l => { l.style.display = (l.getAttribute('data-pour') === (ronde ? 'ronde' : 'rectangle')) ? '' : 'none'; });
      zone.querySelectorAll('input[data-cle]').forEach(i => {
        if (document.activeElement === i) return;
        const x = v[i.getAttribute('data-cle')];
        i.value = x == null ? '' : String(x).replace('.', ',');
      });
      const dos = P.dossier ? P.dossier() : {};
      const aide = zone.querySelector('.ta-cz-aide');
      if (aide) {
        const parts = [];
        if (dos.no_dossier) parts.push('Dossier ' + dos.no_dossier + (dos.fiche ? ' · fiche ' + dos.fiche.reference : ' · pas de fiche technique'));
        else parts.push('Aucun dossier en cours : format et papier à saisir.');
        if (dos.papier && dos.papier.texte) parts.push('Papier de la fiche : ' + dos.papier.texte);
        aide.textContent = parts.join(' — ');
      }
    }
    if (regl && zone) regl.textContent = zone.hidden ? 'Modifier le calcul' : 'Masquer le calcul';
    item.querySelectorAll('.ta-cl-val').forEach(_majColleValeur);
  }
  // Réglages du calcul dans l'alerte même : forme, dimensions, papier, encre.
  // Partagés avec le widget Poids de colle (mêmes valeurs, même dossier).
  function _zoneColle(P) {
    const zone = document.createElement('div');
    zone.className = 'ta-cl-colle-zone';
    zone.hidden = true;
    const seg = document.createElement('div');
    seg.className = 'ta-cz-seg';
    [['rectangle', 'Rectangle'], ['ronde', 'Ronde']].forEach(f => {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = f[1]; b.setAttribute('data-forme', f[0]);
      b.addEventListener('click', () => P.regler({ forme: f[0] }));
      seg.appendChild(b);
    });
    if (P.reprendre) {
      const rep = document.createElement('button');
      rep.type = 'button'; rep.className = 'ta-cz-dossier'; rep.textContent = 'Reprendre le dossier';
      rep.title = 'Remettre le format et le papier du dossier en cours';
      rep.addEventListener('click', () => { P.reprendre(); });
      seg.appendChild(rep);
    }
    zone.appendChild(seg);
    [['laize', 'Laize mm', 'rectangle'], ['hauteur', 'Hauteur mm', 'rectangle'], ['rayon', 'Rayon mm', 'rectangle'],
     ['diametre', 'Diamètre mm', 'ronde'],
     ['frontal', 'Papier g/m²', ''], ['encre', 'Encre g/m²', ''], ['couverture', 'Couverture %', '']].forEach(c => {
      const l = document.createElement('label');
      if (c[2]) l.setAttribute('data-pour', c[2]);
      l.appendChild(document.createTextNode(c[1]));
      const i = document.createElement('input');
      i.type = 'text'; i.inputMode = 'decimal'; i.setAttribute('data-cle', c[0]);
      i.addEventListener('input', (e) => {
        e.stopPropagation();
        const o = {}; o[c[0]] = String(i.value).replace(',', '.').trim();
        P.regler(o);
      });
      l.appendChild(i);
      zone.appendChild(l);
    });
    const aide = document.createElement('div');
    aide.className = 'ta-cz-aide';
    zone.appendChild(aide);
    return zone;
  }
  // ── Pesée par front (13/11/2026) ──
  // Libellé d'une mesure en nombre libre : le premier front est le « Front
  // opérateur », le dernier le « Front pignon ». Même règle que
  // libelle_libre() de app/services/mesures_libres.py et que les écrans de
  // MyMaintenance (mysifa_ack_viewer.js, maintenance_analyse.js) : la
  // réponse reste une liste dans l'ordre des fronts, seul l'affichage change.
  function _libellePoint(lib, k, n) {
    lib = lib || 'Mesure';
    if (String(lib).trim().toLowerCase() === 'front') {
      if (k === 0) return lib + ' opérateur';
      if (n >= 2 && k === n - 1) return lib + ' pignon';
    }
    return lib + ' ' + (k + 1);
  }
  // Libellé court d'une ligne, pour la colonne du contrôle produit (deux
  // fronts par rang) : « Op. », « 2 », « 3 »… « Pign. ».
  function _libellePointCourt(lib, k, n) {
    if (String(lib || '').trim().toLowerCase() === 'front') {
      if (k === 0) return 'Op.';
      if (n >= 2 && k === n - 1) return 'Pign.';
    }
    return String(k + 1);
  }
  function _estFront(item) {
    return String(item.getAttribute('data-libelle') || '').trim().toLowerCase() === 'front';
  }
  // Nombre de lignes = nombre de fronts du dossier en cours (fiche technique,
  // app/services/poids_colle.py), borné par le minimum et le maximum de la
  // question. Le conducteur ajuste ensuite avec « + Ajouter » et « × » ; dès
  // qu'il y touche, le dossier ne réécrit plus rien.
  function _initFronts(wrap) {
    const P = _colleApi();
    // Sans le widget Poids de colle (pages hors saisie prod) : pas de calculette.
    if (!P || !P.calculette) wrap.querySelectorAll('.ta-cl-calc').forEach(b => b.remove());
    const items = Array.from(wrap.querySelectorAll('.ta-cl-item[data-libres="1"]')).filter(_estFront);
    if (!items.length || !P) return;
    P.pret().then(() => {
      if (!wrap.isConnected) return;
      const dos = P.dossier ? P.dossier() : {};
      const nbf = parseInt(dos && dos.fiche && dos.fiche.nb_fronts, 10);
      if (!(nbf >= 1)) return;
      items.forEach(item => {
        if (item._frontsManuels) return;
        const mini = parseInt(item.getAttribute('data-min-pts'), 10) || 1;
        const maxi = parseInt(item.getAttribute('data-max-pts'), 10) || 50;
        const cible = Math.max(mini, Math.min(maxi, nbf));
        const liste = item.querySelector('.ta-cl-libres');
        if (!liste) return;
        let lignes = Array.from(liste.querySelectorAll('.ta-cl-libre'));
        // Jamais retirer une ligne déjà remplie.
        while (lignes.length > cible) {
          const der = lignes[lignes.length - 1];
          const v = der.querySelector('.ta-cl-val');
          if (v && String(v.value || '').trim() !== '') break;
          der.remove(); lignes.pop();
        }
        while (lignes.length < cible) { lignes.push(_nouvelleLigne(liste)); }
        let note = item.querySelector('.ta-cl-fronts-note');
        if (!note) {
          note = document.createElement('div');
          note.className = 'ta-cl-fronts-note';
          liste.parentNode.insertBefore(note, liste);
        }
        note.textContent = _noteFronts(nbf, dos);
        _renumeroterMesures(item);
      });
    }, () => {});
  }
  // Deux comptes (app/services/poids_colle.py, fronts_dossier) : la fiche, et
  // la bobine du dossier ÷ la laize du module. La bobine prime ; la note dit
  // d'où vient le nombre et signale un désaccord avec la fiche.
  function _noteFronts(nbf, dos) {
    const f = (dos && dos.fiche && dos.fiche.fronts) || {};
    const n = nbf + ' front' + (nbf > 1 ? 's' : '');
    const mm = v => String(Math.round(Number(v) * 10) / 10).replace('.', ',') + ' mm';
    if (f.source === 'bobine') {
      const calc = 'laize ' + mm(f.laize) + ' ÷ module ' + mm(f.mod_laize);
      if (f.fiche && f.fiche !== f.bobine) return n + ' : ' + calc + ' (la fiche en indique ' + f.fiche + ') — ajustable.';
      return n + ' : ' + calc + ', comme la fiche — ajustable.';
    }
    return n + ' d\'après la fiche' + (dos && dos.no_dossier ? ' du dossier ' + dos.no_dossier : '') + ' — ajustable.';
  }
  function _nouvelleLigne(liste) {
    const modele = liste.querySelector('.ta-cl-libre');
    const neuve = modele.cloneNode(true);
    const inp = neuve.querySelector('.ta-cl-val');
    inp.value = ''; inp.style.borderColor = ''; inp.style.color = '';
    const ec = neuve.querySelector('.ta-cl-ecart'); if (ec) ec.textContent = '';
    const gc = neuve.querySelector('.ta-cl-colle'); if (gc) { gc.textContent = ''; gc.title = ''; gc.classList.remove('ta-neg'); }
    const cb = neuve.querySelector('.ta-cl-calc'); if (cb) cb.classList.remove('on');
    liste.appendChild(neuve);
    return neuve;
  }
  // Calculette de poids de colle, ouverte au milieu de l'écran depuis une
  // ligne de pesée. « Valider » range le poids pesé dans le premier front
  // encore vide de la question (en ajoutant une ligne si toutes sont prises
  // et que le maximum le permet).
  let _calcItem = null;
  function _premierVide(item) {
    return Array.from(item.querySelectorAll('.ta-cl-libre')).find(l => {
      const v = l.querySelector('.ta-cl-val');
      return v && String(v.value || '').trim() === '';
    }) || null;
  }
  function _libelleLigne(l) {
    const lbl = l && l.querySelector('.ta-cl-libre-lbl');
    return lbl ? lbl.textContent : '';
  }
  function _marquerCalc(item, on) {
    item.querySelectorAll('.ta-cl-calc').forEach(b => b.classList.toggle('on', !!on));
  }
  window._mysifaAlertCalculette = function (btn) {
    const P = _colleApi();
    const item = btn.closest('.ta-cl-item');
    if (!P || !P.calculette || !item) return;
    if (_calcItem === item && P.calculetteOuverte && P.calculetteOuverte()) { P.fermerCalculette(); return; }
    const maxi = parseInt(item.getAttribute('data-max-pts'), 10) || 50;
    const cibleLigne = () => {
      if (!item.isConnected) return null;
      return _premierVide(item);
    };
    _calcItem = item;
    _marquerCalc(item, true);
    P.calculette({
      cle: item,
      titre: (item.querySelector('.ta-cl-titre') || {}).textContent || '',
      cible: () => {
        const l = cibleLigne();
        if (l) return _libelleLigne(l);
        if (item.isConnected && item.querySelectorAll('.ta-cl-libre').length < maxi) return 'nouveau front';
        return '';
      },
      valider: (poids) => {
        if (!item.isConnected) return null;
        let l = cibleLigne();
        if (!l) {
          const liste = item.querySelector('.ta-cl-libres');
          if (!liste || liste.children.length >= maxi) return null;
          item._frontsManuels = true;
          l = _nouvelleLigne(liste);
          _renumeroterMesures(item);
        }
        const inp = l.querySelector('.ta-cl-val');
        inp.value = String(Math.round(poids * 1000) / 1000);
        _onValueInput(inp);
        inp.dispatchEvent(new Event('input', { bubbles: true }));
        return { libelle: _libelleLigne(l), fini: !_premierVide(item) };
      },
      ferme: () => { if (_calcItem === item) _calcItem = null; _marquerCalc(item, false); },
    });
  };

  // Question « seulement si le dossier est imprimé » (tenue d'encre…) :
  // écartée quand la fiche technique du dossier dit sans impression
  // (fiche.imprime === false, app/services/poids_colle.py). Fiche absente
  // ou muette : la question reste, mieux vaut un test de trop qu'un oubli.
  function _initImpression(wrap) {
    const items = Array.from(wrap.querySelectorAll('.ta-cl-item[data-si-imprime="1"]'));
    const P = _colleApi();
    if (!items.length || !P || !P.pret) return;
    P.pret().then(() => {
      if (!wrap.isConnected) return;
      const dos = P.dossier ? P.dossier() : {};
      const sans = !!(dos && dos.fiche && dos.fiche.imprime === false);
      items.forEach(item => { item.hidden = sans; });
      _majVisuels(wrap);
      const a = wrap._alertRef;
      if (a) _updateValidateState(wrap, a);
    }).catch(() => {});
  }

  // Question « une seule fois par dossier » (échantillon rangé dans le
  // dossier, 18/12/2026) : écartée dès qu'une validation de ce contrôle, sur
  // ce dossier, l'a reçue avec sa première réponse (« Fait »). Le serveur
  // dit lesquelles (GET /api/maintenance/controles/{id}/deja-faits).
  function _uneFoisAttr(it) {
    if (!it.une_fois_par_dossier) return '';
    return ' data-une-fois="1" data-qid="' + _esc(it.id || '') + '" data-qlib="' + _esc(_normLib(it.label)) + '"';
  }
  function _normLib(s) { return String(s || '').trim().toLowerCase().split(/\s+/).join(' '); }
  function _initUneFois(wrap) {
    const items = Array.from(wrap.querySelectorAll('.ta-cl-item[data-une-fois="1"]'));
    const a = wrap._alertRef || wrap._alert;
    const P = _colleApi();
    if (!items.length || !a || !a.id || !P || !P.pret) return;
    P.pret().then(() => {
      const dos = P.dossier ? P.dossier() : {};
      const ref = dos && dos.no_dossier;
      if (!ref || !wrap.isConnected) return null;
      return fetch('/api/maintenance/controles/' + encodeURIComponent(a.id) + '/deja-faits?no_dossier=' + encodeURIComponent(ref),
        { credentials: 'same-origin' }).then(r => r.ok ? r.json() : null);
    }).then(res => {
      if (!res || !wrap.isConnected) return;
      const ids = new Set(res.ids || []), libs = new Set(res.libelles || []);
      items.forEach(item => {
        const qid = item.getAttribute('data-qid') || '';
        const fait = (qid && ids.has(qid)) || libs.has(item.getAttribute('data-qlib') || '');
        // Une question déjà touchée sur cette carte reste : on n'efface pas une saisie.
        if (fait && !item.querySelector('input:checked')) item.hidden = true;
      });
      _majVisuels(wrap);
      const al = wrap._alertRef;
      if (al) _updateValidateState(wrap, al);
    }).catch(() => {});
  }

  // Carte ouverte au chargement de la page (contrôle dû) : la saisie prod ne
  // connaît pas encore le dossier en cours. Fronts, impression et questions
  // « une fois par dossier » attendent qu'il soit là (18/12/2026 : la carte
  // ouverte d'office gardait 2 fronts et l'échantillon déjà fait).
  function _dossierConnu() {
    const f = window.mysifaPoidsColleContexte;
    if (typeof f !== 'function') return true;
    try { return !!(f() || {}).no_dossier; } catch (e) { return true; }
  }
  function _initDossier(wrap) {
    if (!_dossierConnu()) {
      wrap._essaisDossier = (wrap._essaisDossier || 0) + 1;
      if (wrap._essaisDossier <= 40) setTimeout(() => { if (wrap.isConnected) _initDossier(wrap); }, 1500);
      return;
    }
    _initFronts(wrap);
    _initImpression(wrap);
    _initUneFois(wrap);
    _initEnduite(wrap);
  }

  // Matière déjà enduite (complexe) : la Cohésio ne pose pas de colle, le
  // calculateur de grammage de colle s'efface (21/12/2026). La pesée reste.
  // Le serveur tranche d'après les bobines scannées en Traça
  // (app/services/poids_colle.py, matiere_enduite).
  function _initEnduite(wrap) {
    const P = _colleApi();
    if (!P || !P.pret || !wrap.querySelector('.ta-cl-calc, .ta-cl-colle, .ta-cl-colle-calc')) return;
    P.pret().then(() => {
      if (!wrap.isConnected) return;
      const dos = P.dossier ? P.dossier() : {};
      if (!(dos && dos.enduite === true)) return;
      if (_calcItem && wrap.contains(_calcItem) && P.fermerCalculette) P.fermerCalculette();
      wrap.querySelectorAll('.ta-cl-calc, .ta-cl-colle, .ta-cl-colle-calc').forEach(e => e.remove());
      wrap.classList.add('ta-enduite');
    }).catch(() => {});
  }

  function _initColle(wrap) {
    _initDossier(wrap);
    const items = Array.from(wrap.querySelectorAll('.ta-cl-item[data-colle="1"]'));
    if (!items.length) return;
    const P = _colleApi();
    if (!P) {
      items.forEach(item => item.querySelectorAll('.ta-cl-colle, .ta-cl-colle-calc').forEach(e => e.remove()));
      return;
    }
    items.forEach(item => {
      const calc = item.querySelector('.ta-cl-colle-calc');
      if (!calc) return;
      const lab = document.createElement('label');
      lab.appendChild(document.createTextNode('Étiquettes par pesée'));
      const nb = document.createElement('input');
      nb.type = 'number'; nb.min = '1'; nb.step = '1'; nb.inputMode = 'numeric';
      nb.className = 'ta-cl-colle-nb';
      nb.addEventListener('input', (e) => {
        e.stopPropagation();
        const n = parseInt(nb.value, 10);
        if (n >= 1) P.regler({ nombre: n });
      });
      lab.appendChild(nb);
      const res = document.createElement('span');
      res.className = 'ta-cl-colle-res';
      res.textContent = 'Chargement du dossier…';
      const zone = P.regler && P.valeurs ? _zoneColle(P) : null;
      const regl = document.createElement('button');
      regl.type = 'button';
      regl.className = 'ta-cl-colle-regl';
      regl.textContent = 'Modifier le calcul';
      regl.title = 'Format, papier et encre utilisés pour le grammage';
      regl.addEventListener('click', () => {
        if (zone) { zone.hidden = !zone.hidden; _majColleItem(item); }
        else if (typeof P.ouvrir === 'function') P.ouvrir(true);
      });
      calc.append(lab, res, regl);
      if (zone) calc.appendChild(zone);
    });
    const maj = () => {
      if (!wrap.isConnected) { if (P.desabonner) P.desabonner(maj); return; }
      items.forEach(_majColleItem);
    };
    if (P.abonner) P.abonner(maj);
    P.pret().then(maj, maj);
  }

  // Nombre libre : l'opérateur ajoute ou retire une mesure. Les lignes sont
  // renumérotées ; les premières (minimum demandé) ne se retirent pas.
  function _renumeroterMesures(item) {
    const lib = item.getAttribute('data-libelle') || 'Mesure';
    const mini = parseInt(item.getAttribute('data-min-pts'), 10) || 1;
    const maxi = parseInt(item.getAttribute('data-max-pts'), 10) || 50;
    const lignes = item.querySelectorAll('.ta-cl-libre');
    lignes.forEach((l, k) => {
      const lbl = l.querySelector('.ta-cl-libre-lbl');
      if (lbl) {
        lbl.textContent = _libellePoint(lib, k, lignes.length);
        lbl.setAttribute('data-court', _libellePointCourt(lib, k, lignes.length));
        lbl.title = lbl.textContent;
      }
      const inp = l.querySelector('.ta-cl-val'); if (inp) inp.setAttribute('data-sub', String(k));
      const x = l.querySelector('.ta-cl-retirer'); if (x) x.style.visibility = k < mini ? 'hidden' : '';
    });
    const aj = item.querySelector('.ta-cl-ajouter');
    if (aj) aj.style.display = lignes.length >= maxi ? 'none' : '';
    const wrap = item.closest('.ta-sim, .ta-apercu');
    if (wrap && wrap._alertRef) _updateValidateState(wrap, wrap._alertRef);
    const P = _colleApi();
    if (P && P.rafraichirCalculette && _calcItem === item) P.rafraichirCalculette();
  }
  window._mysifaAlertAjouterMesure = function (btn) {
    const item = btn.closest('.ta-cl-item');
    const liste = item && item.querySelector('.ta-cl-libres');
    const modele = liste && liste.querySelector('.ta-cl-libre');
    if (!modele) return;
    const maxi = parseInt(item.getAttribute('data-max-pts'), 10) || 50;
    if (liste.children.length >= maxi) return;
    item._frontsManuels = true;
    const neuve = _nouvelleLigne(liste);
    _renumeroterMesures(item);
    neuve.querySelector('.ta-cl-val').focus();
  };
  window._mysifaAlertRetirerMesure = function (btn) {
    const item = btn.closest('.ta-cl-item');
    const ligne = btn.closest('.ta-cl-libre');
    if (!item || !ligne) return;
    const mini = parseInt(item.getAttribute('data-min-pts'), 10) || 1;
    if (item.querySelectorAll('.ta-cl-libre').length <= mini) return;
    item._frontsManuels = true;
    ligne.remove();
    _renumeroterMesures(item);
  };

  // v2.5.21 : handler unique pour TOUTE réponse de type "choice". Il recalcule
  // l'état de la question à partir du DOM au lieu de se fier au seul input qui
  // vient de changer — indispensable en mode radio, où décocher la réponse
  // précédente n'émet aucun événement (l'ancienne version laissait la zone
  // « Autre » ouverte après un changement de réponse).
  function _onChoiceChange(inp) {
    const item = inp.closest('.ta-cl-item');
    if (!item) return;
    _syncChoiceItem(item);
    const wrap = item.closest('.ta-sim');
    if (item.classList.contains('ta-vis')) {
      item.removeAttribute('data-auto');
      _syncVisuel(item);
      _majVisuels(item.closest('.ta-sim, .ta-apercu'));
    }
    // Recalcule l'état du bouton Valider : la zone de commentaire vient
    // peut-être d'apparaître, auquel cas Valider doit se bloquer immédiatement.
    if (wrap && wrap._alertRef) _updateValidateState(wrap, wrap._alertRef);
  }
  window._mysifaAlertOnChoiceChange = _onChoiceChange;
  // Alias rétro-compat : d'anciennes alertes rendues avant v2.5.21 peuvent
  // encore référencer ce nom dans leur HTML déjà en DOM.
  window._mysifaAlertOnOtherChange = _onChoiceChange;

  // Aligne les zones dépendantes d'une question "choice" sur les réponses
  // réellement cochées : zone « Autre » et zone de commentaire obligatoire.
  function _syncChoiceItem(item) {
    // 1. Zone d'explication libre attachée à « Autre »
    const otherTxt = item.querySelector('.ta-cl-other-text');
    if (otherTxt) {
      const otherOn = !!item.querySelector('.ta-cl-resp-other:checked');
      const wasHidden = otherTxt.style.display === 'none';
      otherTxt.style.display = otherOn ? '' : 'none';
      if (otherOn && wasHidden) { setTimeout(() => otherTxt.focus(), 30); }
      if (!otherOn) otherTxt.value = '';
    }
    // 2. Zone de commentaire obligatoire — visible dès qu'au moins une réponse
    // cochée porte data-needs-comment. Une seule zone par question, même si
    // plusieurs réponses COM sont cochées en mode multi.
    const comWrap = item.querySelector('.ta-cl-com-wrap');
    if (comWrap) {
      const comOn = !!item.querySelector('.ta-cl-resp[data-needs-comment="1"]:checked');
      const wasHidden = comWrap.style.display === 'none';
      comWrap.style.display = comOn ? '' : 'none';
      const comTxt = item.querySelector('.ta-cl-com-text');
      if (comOn && wasHidden && comTxt) { setTimeout(() => comTxt.focus(), 30); }
      // Vidé quand la zone disparaît : sinon un commentaire fantôme, saisi puis
      // rendu sans objet par un changement de réponse, partirait dans l'ack.
      if (!comOn && comTxt) comTxt.value = '';
    }
  }

  // Méthode opératoire saisie par l'admin, affichée sous la question.
  function _helpHtml(it) {
    if (!it || !it.help) return '';
    return '<div class="ta-cl-aide" style="font-size:12px;color:var(--muted);margin:-2px 0 6px 12px;white-space:pre-wrap;line-height:1.4">' + _esc(it.help) + '</div>';
  }

  // Aide de la question en infobulle : dans la colonne du contrôle produit,
  // le texte d'aide est masqué pour que tout tienne sans défiler.
  function _titreAide(it) {
    const t = [it && it.label, it && it.help].filter(Boolean).join('\n');
    return t ? ' title="' + _esc(t) + '"' : '';
  }
  // « Impression : centrage, sens et couleur Pantone » → « Impression ».
  function _libelleCourt(label) {
    const s = String(label || '');
    const i = s.indexOf(' : ');
    return i > 0 ? s.slice(0, i) : s;
  }

  // Une question rendue (mesure ou choix), sous son numéro d'origine : la
  // réponse reste rangée sous ce numéro, quelle que soit sa section.
  function _itemHtml(it, idx) {
            if (it.type === 'value') {
              const unit = it.unit ? '<span class="ta-cl-unite" style="font-size:12px;color:var(--text2);font-weight:500;min-width:24px">' + _esc(it.unit) + '</span>' : '';
              let hint = '';
              const _u = it.unit ? ' ' + _esc(it.unit) : '';
              const _hintParts = [];
              if (it.min != null || it.max != null) {
                const minStr = (it.min != null) ? String(it.min) : '−∞';
                const maxStr = (it.max != null) ? String(it.max) : '+∞';
                _hintParts.push('Tolérance : ' + _esc(minStr) + ' à ' + _esc(maxStr) + _u);
              }
              if (it.target_value != null) _hintParts.push('Cible : ' + _esc(String(it.target_value)) + _u);
              if (_hintParts.length) hint = '<div class="ta-cl-hint" style="font-size:10px;color:var(--muted);margin-top:3px">' + _hintParts.join(' · ') + '</div>';
              const _ecart = (it.target_value != null) ? '<span class="ta-cl-ecart"></span>' : '';
              const _reqStarV = it.required ? '<span class="ta-cl-req" style="color:var(--danger);font-weight:700;margin-left:2px" title="Question obligatoire">*</span>' : '';
              const _ph = _esc(it.placeholder || 'Valeur');
              const _colle = it.calcul_colle ? '<span class="ta-cl-colle"></span>' : '';
              const _inp = (sub) => '<input type="number" step="any" inputmode="decimal" class="ta-cl-val" data-point="' + idx + '"' + (sub != null ? ' data-sub="' + sub + '"' : '') + ' placeholder="' + _ph + '" style="flex:1;min-width:0;padding:6px 10px;border-radius:7px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-size:13px;font-family:inherit;box-sizing:border-box" oninput="window._mysifaAlertOnValueInput(this)">';
              // Pesée par front : calculette de poids de colle sur chaque ligne
              // (question marquée calcul_colle, ou mesure libre en grammes).
              const _calc = it.points_libres && (it.calcul_colle || String(it.unit || '').trim().toLowerCase() === 'g');
              const _lblW = it.calcul_colle ? '64px' : (it.points_libres && String(it.libelle_point).trim().toLowerCase() === 'front' ? '118px' : '110px');
              const _calcBtn = _calc ? '<button type="button" class="ta-cl-calc" title="Calculette de poids de colle" aria-label="Calculette de poids de colle" onclick="window._mysifaAlertCalculette(this)"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="2.5" width="14" height="19" rx="2"/><rect x="8" y="5.5" width="8" height="4" rx="1"/><path d="M8.5 13h.01M12 13h.01M15.5 13h.01M8.5 16.5h.01M12 16.5h.01M15.5 16.5h.01"/></svg></button>' : '';
              const _multi = Array.isArray(it.points) && it.points.length > 1;
              const _ligneLibre = (k) => '<div class="ta-cl-libre" style="display:flex;align-items:center;gap:8px">'
                + '<span class="ta-cl-libre-lbl" data-court="' + _esc(_libellePointCourt(it.libelle_point, k, it.min_points)) + '" title="' + _esc(_libellePoint(it.libelle_point, k, it.min_points)) + '" style="flex:0 0 ' + _lblW + ';font-size:12px;color:var(--text2);font-weight:600">' + _esc(_libellePoint(it.libelle_point, k, it.min_points)) + '</span>'
                + _inp(k) + unit + _ecart + _colle + _calcBtn
                + '<button type="button" class="ta-cl-retirer" title="Retirer cette mesure" aria-label="Retirer cette mesure" onclick="window._mysifaAlertRetirerMesure(this)" style="flex:0 0 auto;width:26px;height:26px;border-radius:6px;border:1px solid var(--border);background:var(--bg);color:var(--text2);cursor:pointer;font-size:14px;line-height:1;' + (k < it.min_points ? 'visibility:hidden' : '') + '">×</button>'
                + '</div>';
              const _champs = it.points_libres
                ? '<div class="ta-cl-libres" style="display:flex;flex-direction:column;gap:6px">'
                    + Array.from({length: it.min_points}, (_, k) => _ligneLibre(k)).join('') + '</div>'
                  + '<button type="button" class="ta-cl-ajouter" onclick="window._mysifaAlertAjouterMesure(this)" style="align-self:flex-start;margin-top:6px;padding:5px 10px;border-radius:7px;border:1px dashed var(--accent);background:var(--bg);color:var(--accent);font:inherit;font-size:12px;font-weight:600;cursor:pointer">+ Ajouter : ' + _esc(it.libelle_point) + '</button>'
                : _multi
                ? '<div style="display:flex;flex-direction:column;gap:6px">' + it.points.map((pl, k) =>
                    '<div style="display:flex;align-items:center;gap:8px">'
                    + '<span style="flex:0 0 ' + _lblW + ';font-size:12px;color:var(--text2);font-weight:600">' + _esc(pl) + '</span>'
                    + _inp(k) + unit + _ecart + _colle
                    + '</div>').join('') + '</div>'
                : '<div class="ta-cl-champ" style="display:flex;align-items:center;gap:8px">' + _inp(null) + unit + _ecart + _colle + '</div>';
              return '<div class="ta-cl-item" data-point-idx="' + idx + '" data-type="value"'
                + (it.si_imprime ? ' data-si-imprime="1"' : '') + _uneFoisAttr(it)
                + (it.required ? ' data-required="1"' : '')
                + (it.points_libres ? ' data-libres="1" data-libelle="' + _esc(it.libelle_point) + '" data-min-pts="' + it.min_points + '" data-max-pts="' + it.max_points + '"' : '')
                + (it.min != null ? ' data-min="' + _esc(String(it.min)) + '"' : '')
                + (it.max != null ? ' data-max="' + _esc(String(it.max)) + '"' : '')
                + (it.target_value != null ? ' data-cible="' + _esc(String(it.target_value)) + '"' : '')
                + (it.calcul_colle ? ' data-colle="1"' : '') + '>'
                + '<div class="ta-cl-q"' + _titreAide(it) + ' style="font-size:14px;font-weight:700;color:var(--text);margin-bottom:6px;display:flex;align-items:center;gap:6px"><span class="ta-cl-puce" style="display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--accent);flex-shrink:0"></span><span class="ta-cl-titre">' + _esc(it.label) + '</span>' + (it.unit ? '<span class="ta-cl-q-unite">(' + _esc(it.unit) + ')</span>' : '') + _reqStarV + '</div>'
                + _helpHtml(it)
                + _champs
                + hint
                + (it.calcul_colle ? '<div class="ta-cl-colle-calc"></div>' : '')
                + '</div>';
            }
            const isMulti = it.multi !== false;
            const inputType = isMulti ? 'checkbox' : 'radio';
            const inputName = isMulti ? '' : ' name="ta-cl-resp-' + idx + '"';
            // v2.5.21 : réponses marquées COM par l'admin. Le flag voyage sur
            // l'input via data-needs-comment, ce qui évite de sérialiser une
            // liste dans un attribut et rend la lecture triviale au runtime.
            const comSet = Array.isArray(it.comment_responses) ? it.comment_responses.map(String) : [];
            const respHtml = it.responses.map(r => {
              const needsCom = comSet.indexOf(String(r)) !== -1;
              return '<label class="ta-chip">'
              + '<input type="' + inputType + '" class="ta-cl-resp" data-point="' + idx + '"' + inputName
              +   (needsCom ? ' data-needs-comment="1"' : '')
              +   ' onchange="window._mysifaAlertOnChoiceChange(this)">'
              + '<span>' + _esc(r) + '</span>'
              + '</label>';
            }).join('');
            let otherHtml = '';
            if (it.allow_other) {
              otherHtml = '<label class="ta-chip ta-chip-other">'
                + '<input type="' + inputType + '" class="ta-cl-resp ta-cl-resp-other" data-point="' + idx + '"' + inputName
                +   (it.other_needs_comment ? ' data-needs-comment="1"' : '')
                +   ' onchange="window._mysifaAlertOnChoiceChange(this)">'
                + '<span>Autre</span>'
                + '</label>';
            }
            const otherArea = it.allow_other
              ? '<textarea class="ta-cl-other-text" data-point="' + idx + '" rows="2" placeholder="Précise (optionnel)" style="display:none;width:100%;margin-top:6px;padding:7px 10px;border-radius:7px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-size:12px;box-sizing:border-box;resize:vertical;font-family:inherit"></textarea>'
              : '';
            // Zone de commentaire obligatoire — rendue une seule fois par
            // question, masquée par défaut, révélée par _syncChoiceItem dès
            // qu'une réponse COM est cochée.
            const _hasCom = comSet.length > 0 || !!it.other_needs_comment;
            const comArea = _hasCom
              ? '<div class="ta-cl-com-wrap" data-point="' + idx + '" style="display:none;margin-top:6px">'
                + '<div class="ta-cl-com-lbl" style="font-size:11px;font-weight:700;color:var(--danger);text-transform:uppercase;letter-spacing:.4px;margin-bottom:4px">Commentaire obligatoire</div>'
                + '<textarea class="ta-cl-com-text" data-point="' + idx + '" rows="2" placeholder="Commentaire obligatoire pour valider" style="width:100%;padding:7px 10px;border-radius:7px;border:1px solid var(--danger);background:var(--bg);color:var(--text);font-size:12px;box-sizing:border-box;resize:vertical;font-family:inherit"></textarea>'
                + '</div>'
              : '';
            const _reqStarC = it.required ? '<span class="ta-cl-req" style="color:var(--danger);font-weight:700;margin-left:2px" title="Question obligatoire">*</span>' : '';
            if (it.visuel) {
              const _deux = it.responses.length === 2 && !it.allow_other;
              return '<div class="ta-cl-item ta-vis" data-point-idx="' + idx + '" data-type="choice" data-visuel="1"' + (it.si_imprime ? ' data-si-imprime="1"' : '') + _uneFoisAttr(it) + (_deux ? ' data-deux="1"' : '') + (it.allow_other ? ' data-allow-other="1"' : '') + (it.required ? ' data-required="1"' : '') + '>'
                + '<button type="button" class="ta-vis-ligne"' + _titreAide(it) + ' onclick="window._mysifaAlertVisuel(this)">'
                +   '<span class="ta-vis-lbl">' + _esc(it.label) + '</span><span class="ta-vis-court">' + _esc(_libelleCourt(it.label)) + '</span><span class="ta-vis-etat">À voir</span>'
                + '</button>'
                + '<div class="ta-vis-detail" hidden>'
                +   _helpHtml(it)
                +   '<div class="ta-vis-reps" style="display:flex;flex-wrap:wrap;gap:5px">' + respHtml + otherHtml + '</div>'
                +   otherArea
                +   comArea
                + '</div>'
                + '</div>';
            }
            return '<div class="ta-cl-item" data-point-idx="' + idx + '" data-type="choice"' + (it.si_imprime ? ' data-si-imprime="1"' : '') + _uneFoisAttr(it) + (it.allow_other ? ' data-allow-other="1"' : '') + (it.required ? ' data-required="1"' : '') + '>'
              + '<div class="ta-cl-q"' + _titreAide(it) + ' style="font-size:14px;font-weight:700;color:var(--text);margin-bottom:6px;display:flex;align-items:center;gap:6px"><span class="ta-cl-puce" style="display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--accent);flex-shrink:0"></span><span class="ta-cl-titre">' + _esc(it.label) + '</span>' + _reqStarC + '</div>'
              + _helpHtml(it)
              + '<div class="ta-cl-chips" style="display:flex;flex-wrap:wrap;gap:5px">' + respHtml + otherHtml + '</div>'
              + otherArea
              + comArea
              + '</div>';
  }

  // Deux sections quand le questionnaire a des tests visuels (contrôle
  // produit, 10/12/2026). Tests visuels en deux lignes (retour du même jour) :
  // « J'atteste que les étiquettes sont conformes visuellement », ou
  // « Annoncer une non-conformité », qui déplie les tests pour désigner le
  // ou les défauts. Annoncer une non-conformité vaut tests faits : les
  // tests non désignés partent conformes. Les tests techniques gardent leurs
  // champs. Sans test visuel, la liste unique d'avant.
  // `sections` : contrôle de la colonne de la saisie prod. Coupé en deux
  // (tests visuels, tests techniques, 10/12/2026), sa moitié technique garde
  // sa section titrée, même sans test visuel.
  function _renderChecklist(cl, sections) {
    if (!cl.enabled || !cl.items.length) return '';
    const visuels = [], techniques = [];
    cl.items.forEach((it, idx) => {
      (it.type !== 'value' && it.visuel ? visuels : techniques).push(_itemHtml(it, idx));
    });
    if (!visuels.length && sections) {
      return '<div class="ta-section ta-section-techniques"><div class="ta-section-titre"><span class="n">1</span>Tests techniques</div>'
        + '<div style="display:flex;flex-direction:column;gap:10px" class="ta-checklist">' + techniques.join('') + '</div></div>';
    }
    if (!visuels.length) {
      return '<label style="display:block;font-size:10px;font-weight:600;color:var(--text2);text-transform:uppercase;letter-spacing:.5px;margin-bottom:6px">Points de contrôle</label>'
        + '<div style="display:flex;flex-direction:column;gap:10px;margin-bottom:10px" class="ta-checklist">'
        + techniques.join('') + '</div>';
    }
    let n = 0;
    const titre = (t) => '<div class="ta-section-titre"><span class="n">' + (++n) + '</span>' + t + '</div>';
    return '<div class="ta-section ta-section-visuels">' + titre('Tests visuels')
      +   '<label class="ta-vis-ok"><input type="checkbox" class="ta-visuels-ok" onchange="window._mysifaAlertVisuelsOk(this)">'
      +     '<span><b>J\'atteste que les étiquettes sont conformes visuellement</b></span></label>'
      +   '<button type="button" class="ta-vis-nc" aria-expanded="false" onclick="window._mysifaAlertVisuelsNc(this)">'
      +     '<span class="ta-vis-nc-txt">Annoncer une non-conformité</span><span class="ta-vis-nc-chev" aria-hidden="true">▸</span></button>'
      +   '<div class="ta-visuels" hidden>' + visuels.join('') + '</div>'
      + '</div>'
      + (techniques.length
        ? '<div class="ta-section ta-section-techniques">' + titre('Tests techniques')
          + '<div style="display:flex;flex-direction:column;gap:10px" class="ta-checklist">' + techniques.join('') + '</div></div>'
        : '');
  }

  // ── Tests visuels ──
  // Une ligne = une question « choix » dont la PREMIÈRE réponse est la
  // conforme. Toucher la ligne signale le défaut (deux réponses) ou déplie
  // ses réponses ; la retoucher l'annule.
  function _syncVisuel(item) {
    const coches = Array.from(item.querySelectorAll('.ta-cl-resp:checked'));
    const premiere = item.querySelector('.ta-cl-resp');
    const etat = item.querySelector('.ta-vis-etat');
    item.classList.remove('ok', 'defaut');
    if (!coches.length) { if (etat) etat.textContent = ''; return; }
    const defauts = coches.filter(c => c !== premiere);
    if (defauts.length) {
      item.classList.add('defaut');
      if (etat) etat.textContent = defauts.map(c => (c.parentElement.querySelector('span') || {}).textContent || '').join(', ');
      const det = item.querySelector('.ta-vis-detail');
      if (det) det.hidden = false;
    } else {
      item.classList.add('ok');
      if (etat) etat.textContent = 'OK';
    }
  }
  // État de la section : attestation, non-conformités annoncées, réponses
  // posées d'office (data-auto) sur les tests non désignés.
  function _majVisuels(wrap, fermerSiRien) {
    if (!wrap) return;
    const visOk = wrap.querySelector('.ta-visuels-ok');
    const liste = wrap.querySelector('.ta-visuels');
    if (!visOk || !liste) return;
    const items = Array.from(wrap.querySelectorAll('.ta-vis')).filter(i => !i.hidden);
    const nbNc = items.filter(i => i.classList.contains('defaut')).length;
    // Une non-conformité annoncée rend l'attestation caduque.
    if (nbNc) visOk.checked = false;
    const tousFaits = nbNc > 0 || visOk.checked;
    items.forEach(item => {
      const auto = item.getAttribute('data-auto') === '1';
      const repondu = !!item.querySelector('.ta-cl-resp:checked');
      if (tousFaits && !repondu) {
        const p = item.querySelector('.ta-cl-resp');
        if (p) { p.checked = true; item.setAttribute('data-auto', '1'); }
      } else if (!tousFaits && auto) {
        item.querySelectorAll('.ta-cl-resp:checked').forEach(c => { c.checked = false; });
        item.removeAttribute('data-auto');
      }
      _syncChoiceItem(item);
      _syncVisuel(item);
    });
    if (nbNc) liste.hidden = false;
    else if (fermerSiRien) liste.hidden = true;
    visOk.disabled = nbNc > 0;
    const lbl = visOk.closest('.ta-vis-ok');
    if (lbl) lbl.classList.toggle('ta-off', nbNc > 0);
    const btn = wrap.querySelector('.ta-vis-nc');
    if (btn) {
      btn.setAttribute('aria-expanded', liste.hidden ? 'false' : 'true');
      btn.classList.toggle('ta-actif', !liste.hidden);
      btn.classList.toggle('ta-nc', nbNc > 0);
      const t = btn.querySelector('.ta-vis-nc-txt');
      if (t) t.textContent = nbNc
        ? (nbNc > 1 ? nbNc + ' non-conformités annoncées' : '1 non-conformité annoncée')
        : (liste.hidden ? 'Annoncer une non-conformité' : 'Toucher le test non conforme');
    }
    if (wrap._alertRef) _updateValidateState(wrap, wrap._alertRef);
  }
  window._mysifaAlertVisuel = function (btn) {
    const item = btn.closest('.ta-vis');
    const det = item && item.querySelector('.ta-vis-detail');
    if (!det) return;
    const wrap = item.closest('.ta-sim, .ta-apercu');
    const reps = item.querySelectorAll('.ta-cl-resp:not(.ta-cl-resp-other)');
    // Retoucher une ligne en défaut (deux réponses) annule le défaut.
    if (!det.hidden && item.classList.contains('defaut') && reps.length === 2) {
      reps[0].checked = false;
      reps[1].checked = false;
      item.removeAttribute('data-auto');
      det.hidden = true;
      _syncChoiceItem(item);
      _syncVisuel(item);
      _majVisuels(wrap, true);
      return;
    }
    // Une ligne en défaut reste ouverte : le commentaire y est attendu.
    if (!det.hidden && item.classList.contains('defaut')) return;
    // Toucher une ligne, c'est signaler un défaut : avec deux réponses
    // (conforme / non conforme), la seconde se coche d'elle-même.
    if (det.hidden && !item.classList.contains('defaut') && reps.length === 2) {
      reps[0].checked = false;
      reps[1].checked = true;
      det.hidden = false;
      _onChoiceChange(reps[1]);
      return;
    }
    det.hidden = !det.hidden;
  };
  window._mysifaAlertVisuelsOk = function (cb) {
    const wrap = cb.closest('.ta-sim, .ta-apercu');
    _majVisuels(wrap, cb.checked);
  };
  window._mysifaAlertVisuelsNc = function (btn) {
    const wrap = btn.closest('.ta-sim, .ta-apercu');
    const liste = wrap && wrap.querySelector('.ta-visuels');
    if (!liste) return;
    // Une non-conformité annoncée garde la liste ouverte.
    if (!liste.hidden && wrap.querySelector('.ta-vis.defaut')) return;
    liste.hidden = !liste.hidden;
    _majVisuels(wrap);
  };

  function _readResponses(wrap) {
    const responses = {};
    wrap.querySelectorAll('.ta-cl-item').forEach(item => {
      if (item.hidden) return;  // question écartée (dossier sans impression)
      const idx = item.getAttribute('data-point-idx');
      const t = item.getAttribute('data-type') || 'choice';
      if (t === 'value') {
        const inputs = Array.from(item.querySelectorAll('.ta-cl-val'));
        if (item.getAttribute('data-libres') === '1') {
          // Nombre libre : les lignes laissées vides ne comptent pas.
          const vals = inputs.map(i => (i.value || '').trim()).filter(v => v !== '').map(parseFloat).filter(v => !isNaN(v));
          if (vals.length) responses[idx] = vals;
        } else if (inputs.length > 1) {
          // Plusieurs mesures : liste dans l'ordre des libellés, null pour
          // une mesure laissée vide.
          const vals = inputs.map(i => { const v = (i.value || '').trim(); return v === '' ? null : parseFloat(v); });
          if (vals.some(v => v !== null)) responses[idx] = vals;
        } else {
          const v = (item.querySelector('.ta-cl-val')?.value || '').trim();
          if (v !== '') responses[idx] = parseFloat(v);
        }
      } else {
        const checks = Array.from(item.querySelectorAll('.ta-cl-resp:checked'));
        if (checks.length) {
          responses[idx] = checks.map(c => {
            const txt = c.parentElement?.querySelector('span')?.textContent || '';
            return txt.trim();
          });
        }
        // Si Autre est activé et coché, on remonte l'explication libre (optionnelle)
        const otherChecked = item.querySelector('.ta-cl-resp-other:checked');
        if (otherChecked) {
          const txt = (item.querySelector('.ta-cl-other-text')?.value || '').trim();
          if (txt) responses[idx + '_other'] = txt.slice(0, 500);
        }
        // v2.5.21 : commentaire obligatoire. Remonté seulement si la zone est
        // visible — une zone masquée signifie qu'aucune réponse COM n'est
        // cochée, donc rien à joindre à l'ack.
        const comWrap = item.querySelector('.ta-cl-com-wrap');
        if (comWrap && comWrap.style.display !== 'none') {
          const txt = (item.querySelector('.ta-cl-com-text')?.value || '').trim();
          if (txt) responses[idx + '_comment'] = txt.slice(0, 500);
        }
      }
    });
    return responses;
  }

  function _isComplete(wrap, alert) {
    // v2.2.85 : ne bloque que sur les questions REQUIRED. Les autres restent
    // optionnelles (l'opérateur peut valider sans y répondre).
    if (!alert.checklist.enabled) return true;
    // Tests visuels : le conducteur affirme les avoir faits.
    const visOk = wrap.querySelector('.ta-visuels-ok');
    if (visOk && !visOk.checked && !wrap.querySelector('.ta-vis.defaut')) return false;
    const items = wrap.querySelectorAll('.ta-cl-item');
    for (const it of items) {
      if (it.hidden) continue;  // question écartée (dossier sans impression)
      // v2.5.21 : le commentaire obligatoire se vérifie AVANT le filtre
      // data-required. C'est la réponse choisie qui l'impose, pas la question :
      // une question optionnelle dont l'opérateur coche une réponse COM doit
      // bloquer Valider tant que la zone est vide.
      const comWrap = it.querySelector('.ta-cl-com-wrap');
      if (comWrap && comWrap.style.display !== 'none') {
        const comTxt = (it.querySelector('.ta-cl-com-text')?.value || '').trim();
        if (comTxt === '') return false;
      }
      if (it.getAttribute('data-required') !== '1') continue;
      const t = it.getAttribute('data-type') || 'choice';
      if (t === 'value' && it.getAttribute('data-libres') === '1') {
        const champs = Array.from(it.querySelectorAll('.ta-cl-val'));
        const remplies = champs.filter(i => (i.value || '').trim() !== '').length;
        if (remplies < Math.max(1, parseInt(it.getAttribute('data-min-pts'), 10) || 1)) return false;
        // Pesée par front : chaque front affiché se pèse (sinon le retirer
        // avec ×). La liste envoyée garde ainsi l'ordre des fronts, et le
        // dernier est bien le front pignon dans MyMaintenance.
        if (_estFront(it) && remplies < champs.length) return false;
      } else if (t === 'value') {
        for (const inp of it.querySelectorAll('.ta-cl-val')) {
          if ((inp.value || '').trim() === '') return false;
        }
      } else {
        if (!it.querySelectorAll('.ta-cl-resp:checked').length) return false;
      }
    }
    return true;
  }
  // v2.2.85 : recalcule l'état disabled du bouton Valider selon les required
  function _updateValidateState(wrap, alert) {
    const btn = wrap.querySelector('.ta-validate');
    if (!btn) return;
    const ok = _isComplete(wrap, alert);
    btn.disabled = !ok;
    btn.style.opacity = ok ? '' : '.5';
    btn.style.cursor = ok ? '' : 'not-allowed';
  }

  // Retrouve le no_dossier sur lequel l'operateur travaille au moment de
  // l'ack. Ordre de priorite :
  //   1. window.S.dossier (si on est sur la page /prod, deja hydrate)
  //   2. /api/fabrication/dossier-en-cours -> dossier (01 sans 89 aujourd'hui)
  //   3. /api/fabrication/dossier-en-cours -> last_touched_today (01/89 du jour)
  // Jamais bloquant : en cas d'erreur, renvoie '' et l'ack passe quand meme.
  async function _currentNoDossier() {
    try {
      const sDos = window.S && window.S.dossier;
      if (sDos && (sDos.reference || sDos.no_dossier)) {
        return String(sDos.reference || sDos.no_dossier).trim();
      }
    } catch (e) {}
    try {
      const r = await fetch('/api/fabrication/dossier-en-cours', { credentials: 'same-origin' });
      if (!r.ok) return '';
      const d = await r.json();
      const dos = d && d.dossier;
      if (dos && (dos.no_dossier || dos.reference)) {
        return String(dos.no_dossier || dos.reference).trim();
      }
      const lt = d && d.last_touched_today;
      if (lt && (lt.no_dossier || lt.reference)) {
        return String(lt.no_dossier || lt.reference).trim();
      }
      return '';
    } catch (e) {
      return '';
    }
  }

  async function _submitAck(alertId, wrap, alert) {
    // v2.3.13 : mode simulation — ne fait rien côté serveur, retourne true.
    if (alert && alert.__simulate) {
      return true;
    }
    const responses = _readResponses(wrap);
    const comment = wrap.querySelector('.ta-comment')?.value || '';
    // v163+ : priorité au no_dossier fourni par le backend dans /alerts/active
    // (c'est le dossier qui a déclenché l'alerte, ex. le 89 pour dossier_end).
    // Fallback sur la détection locale si le backend n'a rien fourni
    // (alertes non-événementielles).
    let no_dossier = (alert && typeof alert.no_dossier === 'string')
      ? alert.no_dossier.trim() : '';
    if (!no_dossier) {
      no_dossier = await _currentNoDossier();
    }
    try {
      const r = await fetch('/api/maintenance/alerts/' + alertId + '/ack', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        // Test lancé à la demande : la machine affichée par la saisie prod
        // (celle choisie par l'admin) — le serveur la vérifie.
        body: JSON.stringify({ responses, comment, no_dossier,
                               machine: (alert && alert.machine) || undefined }),
      });
      if (!r.ok) {
        let msg = 'Erreur lors de la validation';
        try { const j = await r.json(); msg = j.detail || msg; } catch (e) {}
        _toast(msg, true);
        return false;
      }
      return true;
    } catch (e) {
      _toast('Erreur réseau — réessaie', true);
      return false;
    }
  }

  // v2.3.25 : position par ID d'alerte — chaque alerte garde sa propre
  // position sauvegardée. Deux alertes différentes ne s'influencent plus
  // (avant : une clé unique 'mysifa_alert_position' partagée pour toutes).
  function _posKey(alertId) {
    return 'mysifa_alert_position_' + String(alertId || '_default');
  }

  // v2.4.17 : loadAlertPos invalide la position stockée si le placement
  // configuré a changé depuis. Sans ça, une position custom "top-right"
  // sauvée lors d'un drag écrase le nouveau placement "center" configuré
  // par l'admin — l'alerte semble ignorer le paramètre.
  function _loadAlertPos(alertId, currentPlacement) {
    try {
      const raw = localStorage.getItem(_posKey(alertId));
      if (!raw) return null;
      const p = JSON.parse(raw);
      if (!p || typeof p.left !== 'number' || typeof p.top !== 'number') return null;
      // Si la position ne stocke PAS son placement d'origine (vieille version
      // v2.3.25) ou si le placement configuré a changé → on jette la position
      // sauvée et on repart de zéro sur le nouveau placement.
      if (currentPlacement != null && p.placement !== currentPlacement) {
        try { localStorage.removeItem(_posKey(alertId)); } catch(_) {}
        return null;
      }
      return p;
    } catch (e) {}
    return null;
  }

  function _saveAlertPos(alertId, left, top, placement) {
    try {
      // v2.4.17 : on mémorise aussi le placement au moment du drag, pour que
      // _loadAlertPos puisse détecter un changement de placement admin.
      localStorage.setItem(_posKey(alertId), JSON.stringify({ left: left, top: top, placement: placement || null }));
    } catch (e) {}
  }

  function _applyAlertPos(alertEl, alertId, currentPlacement) {
    const pos = _loadAlertPos(alertId, currentPlacement);
    if (!pos) return;
    const w = window.innerWidth || document.documentElement.clientWidth;
    const h = window.innerHeight || document.documentElement.clientHeight;
    const rect = alertEl.getBoundingClientRect();
    const maxLeft = Math.max(0, w - Math.min(rect.width, 200));
    const maxTop = Math.max(0, h - Math.min(rect.height, 100));
    const left = Math.max(0, Math.min(pos.left, maxLeft));
    const top = Math.max(0, Math.min(pos.top, maxTop));
    // v2.3.23 : setProperty(..., 'important') pour restaurer la position
    // sauvegardée malgré les !important du placement (v2.3.20).
    alertEl.style.setProperty('position', 'fixed', 'important');
    alertEl.style.setProperty('left', left + 'px', 'important');
    alertEl.style.setProperty('top', top + 'px', 'important');
    alertEl.style.setProperty('right', 'auto', 'important');
    alertEl.style.setProperty('bottom', 'auto', 'important');
    alertEl.style.setProperty('transform', 'none', 'important');
    alertEl.style.setProperty('margin', '0', 'important');
  }

  // Carte rangée dans la colonne de la saisie prod (14/12/2026) : la position
  // gardée d'une carte déplacée quand elle flottait (onglet Traça) est écrite
  // en style « !important » sur l'élément, qu'aucune feuille ne peut battre.
  // Elle sortait la carte de la colonne, transparente par-dessus les saisies.
  // On l'efface en entrant dans la colonne ; elle revient quand la carte
  // flotte de nouveau.
  function _effacerPos(alertEl) {
    if (!alertEl) return;
    if (alertEl.classList.contains('ta-minimized')) _restoreAlert(alertEl);
    alertEl._expandedPos = null;
    ['position', 'left', 'top', 'right', 'bottom', 'transform', 'margin'].forEach(p => alertEl.style.removeProperty(p));
  }

  let _dragState = null;

  // v2.3.25 : récupère l'ID d'alerte depuis le wrapper parent (data-attr posé
  // dans _renderAlert). Utilisé pour sauvegarder la position par alerte.
  // v2.4.17 : lit le placement mémorisé sur le wrap parent (data-placement),
  // utile pour que _saveAlertPos puisse stocker le placement d'origine de
  // la position drag afin d'invalider si placement admin change plus tard.
  function _placementFromEl(alertEl) {
    if (!alertEl) return null;
    const wrap = alertEl.closest('.ta-sim');
    if (!wrap) return null;
    return wrap.getAttribute('data-placement') || null;
  }

  function _alertIdFromEl(alertEl) {
    if (!alertEl) return null;
    const wrap = alertEl.closest('.ta-sim');
    if (!wrap) return null;
    return wrap.getAttribute('data-alert-runtime-id') || null;
  }

  function _startDrag(ev, alertEl) {
    if (ev.target.closest('button, input, textarea, label, select')) return;
    const isTouch = !!(ev.touches && ev.touches.length);
    const clientX = isTouch ? ev.touches[0].clientX : ev.clientX;
    const clientY = isTouch ? ev.touches[0].clientY : ev.clientY;
    const rect = alertEl.getBoundingClientRect();
    _dragState = {
      offsetX: clientX - rect.left,
      offsetY: clientY - rect.top,
      alertEl: alertEl,
      alertId: _alertIdFromEl(alertEl),
    };
    const title = alertEl.querySelector('.ta-sim-title');
    if (title) title.classList.add('ta-dragging');
    document.addEventListener('mousemove', _doDrag);
    document.addEventListener('mouseup', _endDrag);
    document.addEventListener('touchmove', _doDrag, { passive: false });
    document.addEventListener('touchend', _endDrag);
    ev.preventDefault();
  }

  function _doDrag(ev) {
    if (!_dragState) return;
    if (ev.touches) ev.preventDefault();
    const isTouch = !!(ev.touches && ev.touches.length);
    const clientX = isTouch ? ev.touches[0].clientX : ev.clientX;
    const clientY = isTouch ? ev.touches[0].clientY : ev.clientY;
    const newLeft = clientX - _dragState.offsetX;
    const newTop = clientY - _dragState.offsetY;
    const el = _dragState.alertEl;
    // v2.3.23 : setProperty(..., 'important') pour override le CSS !important
    // du placement (v2.3.20). Sans ça le drag n'a aucun effet visuel.
    el.style.setProperty('position', 'fixed', 'important');
    el.style.setProperty('left', newLeft + 'px', 'important');
    el.style.setProperty('top', newTop + 'px', 'important');
    el.style.setProperty('right', 'auto', 'important');
    el.style.setProperty('bottom', 'auto', 'important');
    el.style.setProperty('transform', 'none', 'important');
    el.style.setProperty('margin', '0', 'important');
  }

  function _endDrag() {
    if (!_dragState) return;
    const el = _dragState.alertEl;
    const rect = el.getBoundingClientRect();
    _saveAlertPos(_dragState.alertId, rect.left, rect.top, _placementFromEl(el));
    const title = el.querySelector('.ta-sim-title');
    if (title) title.classList.remove('ta-dragging');
    document.removeEventListener('mousemove', _doDrag);
    document.removeEventListener('mouseup', _endDrag);
    document.removeEventListener('touchmove', _doDrag);
    document.removeEventListener('touchend', _endDrag);
    _dragState = null;
  }

  function _minimizeAlert(alertEl, targetX, targetY) {
    // Mémorise la position déployée pour la restaurer au clic sur le cercle.
    const rect = alertEl.getBoundingClientRect();
    alertEl._expandedPos = { left: rect.left, top: rect.top };

    // Positionne le cercle réduit centré sur (targetX, targetY) si fournis
    // (typiquement, le centre du bouton "-"). Sinon retombe sur le coin haut-gauche.
    const size = 56;
    let left, top;
    if (typeof targetX === 'number' && typeof targetY === 'number') {
      left = targetX - size / 2;
      top = targetY - size / 2;
    } else {
      left = rect.left;
      top = rect.top;
    }
    const w = window.innerWidth || document.documentElement.clientWidth;
    const h = window.innerHeight || document.documentElement.clientHeight;
    left = Math.max(0, Math.min(left, w - size));
    top = Math.max(0, Math.min(top, h - size));

    alertEl.style.position = 'fixed';
    alertEl.style.left = left + 'px';
    alertEl.style.top = top + 'px';
    alertEl.style.right = 'auto';
    alertEl.style.bottom = 'auto';
    alertEl.style.margin = '0';
    alertEl.classList.add('ta-minimized');
    alertEl.setAttribute('title', 'Cliquer pour rouvrir l\'alerte');
    if (!alertEl._minHandlerAttached) {
      alertEl._minHandlerAttached = true;
      alertEl.addEventListener('mousedown', (ev) => _startMinInteract(ev, alertEl));
      alertEl.addEventListener('touchstart', (ev) => _startMinInteract(ev, alertEl), { passive: false });
    }
  }

  function _restoreAlert(alertEl) {
    alertEl.classList.remove('ta-minimized');
    alertEl.removeAttribute('title');
    // Restaure la position exacte qu'occupait l'alerte avant réduction.
    if (alertEl._expandedPos) {
      alertEl.style.left = alertEl._expandedPos.left + 'px';
      alertEl.style.top = alertEl._expandedPos.top + 'px';
    }
  }

  function _startMinInteract(ev, alertEl) {
    if (!alertEl.classList.contains('ta-minimized')) return;
    if (ev.target.closest('button, input, textarea, select')) return;
    const isTouch = !!(ev.touches && ev.touches.length);
    const startX = isTouch ? ev.touches[0].clientX : ev.clientX;
    const startY = isTouch ? ev.touches[0].clientY : ev.clientY;
    const rect = alertEl.getBoundingClientRect();
    const offsetX = startX - rect.left;
    const offsetY = startY - rect.top;
    const threshold = 5;
    let hasMoved = false;

    function onMove(mv) {
      if (mv.touches) mv.preventDefault();
      const cx = mv.touches ? mv.touches[0].clientX : mv.clientX;
      const cy = mv.touches ? mv.touches[0].clientY : mv.clientY;
      const dx = Math.abs(cx - startX);
      const dy = Math.abs(cy - startY);
      if (!hasMoved && (dx > threshold || dy > threshold)) hasMoved = true;
      if (hasMoved) {
        alertEl.style.left = (cx - offsetX) + 'px';
        alertEl.style.top = (cy - offsetY) + 'px';
      }
    }

    function onEnd() {
      document.removeEventListener('mousemove', onMove);
      document.removeEventListener('mouseup', onEnd);
      document.removeEventListener('touchmove', onMove);
      document.removeEventListener('touchend', onEnd);
      if (!hasMoved) {
        _restoreAlert(alertEl);
      } else {
        const r = alertEl.getBoundingClientRect();
        _saveAlertPos(_alertIdFromEl(alertEl), r.left, r.top, _placementFromEl(alertEl));
      }
    }

    document.addEventListener('mousemove', onMove);
    document.addEventListener('mouseup', onEnd);
    document.addEventListener('touchmove', onMove, { passive: false });
    document.addEventListener('touchend', onEnd);
    ev.preventDefault();
  }

  // HTML de la carte d'alerte, partagé par l'affichage réel et l'aperçu
  // du formulaire d'administration (MysifaAlerts.apercu).
  function _alertHtml(alert) {
    const machines = alert.target.machines || ['*'];
    const machinesLbl = machines.includes('*') ? 'Toutes les machines' : machines.map(_esc).join(', ');

    const _desc = (alert && typeof alert.description === 'string') ? alert.description.trim() : '';
    const _descHtml = _desc
      ? '<div class="ta-sim-desc" style="font-size:13px;color:var(--text2);line-height:1.5;margin:-8px 0 14px 0;padding:10px 12px;border-left:3px solid var(--accent);background:var(--accent-bg);border-radius:0 6px 6px 0;white-space:pre-wrap">' + _esc(_desc) + '</div>'
      : '';
    return '<div class="ta-sim-alert">'
      + '<button type="button" class="ta-sim-min" title="Réduire l\'alerte" aria-label="Réduire l\'alerte">'
      +   '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"/></svg>'
      + '</button>'
      + '<span class="ta-sim-restore-icon" aria-hidden="true">'
      +   '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>'
      + '</span>'
      + '<div class="ta-sim-title">' + _esc(_stripAutoPrefix(alert.nom)) + '</div>'
      + _descHtml
      + _renderChecklist(alert.checklist, alert.placement === 'panneau')
      + '<label class="ta-comment-lbl" style="display:block;font-size:10px;font-weight:600;color:var(--text2);text-transform:uppercase;letter-spacing:.5px;margin:8px 0 4px 0">Commentaire (optionnel)</label>'
      + '<textarea class="ta-comment" rows="2" placeholder="Ajoute un commentaire libre" style="width:100%;padding:7px 10px;border-radius:7px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-size:12px;box-sizing:border-box;resize:vertical;font-family:inherit"></textarea>'
      + '<div class="ta-sim-actions">'
      +   '<button type="button" class="ta-sim-btn ta-validate">' + _esc(alert.validation.button_label) + '</button>'
      +   (alert.dismiss_button && alert.dismiss_button.enabled
          ? '<button type="button" class="ta-sim-btn ta-dismiss" style="background:#f97316;color:#fff;border-color:#f97316">' + _esc(alert.dismiss_button.label || 'Fermer l\'alerte') + '</button>'
          : '')
      + '</div>'
      + '</div>';
  }

  // Colonne fixe du contrôle produit (static/mysifa_controle_panneau.js),
  // pour une carte placée « panneau » et non bloquante. null = flottante.
  function _hotePanneau(wrap) {
    const a = wrap && wrap._alert;
    if (!a || a.placement !== 'panneau' || a.block_production || wrap.classList.contains('ta-blocking')) return null;
    const C = window.MySifaControle;
    return (C && typeof C.hote === 'function') ? (C.hote(a) || null) : null;
  }
  // Range chaque carte « panneau » là où elle doit être maintenant : dans la
  // colonne si elle est affichée, flottante sinon. Les saisies en cours
  // suivent (déplacement du même élément).
  function _replacer() {
    document.querySelectorAll('.ta-sim[data-placement="panneau"]').forEach(wrap => {
      const hote = _hotePanneau(wrap);
      const el = wrap.querySelector('.ta-sim-alert');
      if (hote) {
        if (wrap.parentNode !== hote) hote.appendChild(wrap);
        wrap.classList.add('ta-dans-panneau');
        _effacerPos(el);
      } else if (wrap.classList.contains('ta-dans-panneau') || wrap.parentNode !== document.body) {
        wrap.classList.remove('ta-dans-panneau');
        document.body.appendChild(wrap);
        const a = wrap._alert;
        if (el && a && !a.block_production) _applyAlertPos(el, a.id, wrap.getAttribute('data-placement'));
      }
    });
  }

  function _renderAlert(alert) {
    const wrap = document.createElement('div');
    // v2.3.12 : priorité aux valeurs par alerte, fallback aux réglages globaux
    const _p = alert.placement || _settings.placement || 'top-right';
    const _s = alert.size || _settings.size || 'medium';
    // « panneau » : rangée dans la colonne fixe de la saisie prod quand elle
    // est affichée (_hotePanneau), sinon carte flottante du coin haut droit.
    wrap.className = 'ta-sim ta-pl-' + (_p === 'panneau' ? 'top-right' : _p) + ' ta-sz-' + _s;
    wrap.setAttribute('data-alert-runtime-id', String(alert.id));
    // v2.4.17 : mémorise le placement sur le wrap pour que les fonctions
    // drag puissent le passer à _saveAlertPos (invalidation par mismatch).
    wrap.setAttribute('data-placement', _p);
    // v2.2.88 : bloquant par alerte (défaut) ; fallback sur le réglage global si présent (rétrocompat).
    if (alert.block_production || _settings.block_production) wrap.classList.add('ta-blocking');
    const html = _alertHtml(alert);
    wrap.innerHTML = html;
    wrap._alert = alert;
    const _hote = _hotePanneau(wrap);
    if (_hote) { wrap.classList.add('ta-dans-panneau'); _hote.appendChild(wrap); }
    else document.body.appendChild(wrap);
    // v2.3.29 : garde une référence à l'objet alerte sur le wrap pour que
    // flushOpenAcks() puisse resoumettre les données saisies sans dépendre
    // du closure du bouton Valider.
    wrap._alert = alert;
    _initColle(wrap);

    const alertEl = wrap.querySelector('.ta-sim-alert');
    // v2.3.24 : les alertes bloquantes NE sont PAS déplaçables — elles
    // restent à leur placement configuré (centre ou coin haut droit).
    // v2.3.25 : position sauvegardée par ID d'alerte (pas de position
    // globale partagée entre toutes les alertes).
    const _isBlocking = !!alert.block_production;
    if (alertEl && !_isBlocking && !_hote) _applyAlertPos(alertEl, alert.id, _p);

    const titleEl = wrap.querySelector('.ta-sim-title');
    if (titleEl && alertEl && !_isBlocking) {
      const _glisser = (ev) => { if (!wrap.classList.contains('ta-dans-panneau')) _startDrag(ev, alertEl); };
      titleEl.addEventListener('mousedown', _glisser);
      titleEl.addEventListener('touchstart', _glisser, { passive: false });
    } else if (titleEl && _isBlocking) {
      // Curseur par défaut (pas de grab) pour indiquer que le titre n'est pas cliquable-glissable
      titleEl.style.cursor = 'default';
    }

    const minBtn = wrap.querySelector('.ta-sim-min');
    // v2.3.26 : pas de bouton "réduire" pour les alertes bloquantes (masqué par
    // CSS + handler non attaché — l'utilisateur doit valider ou fermer).
    if (minBtn && alertEl && !_isBlocking) {
      minBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const btnRect = minBtn.getBoundingClientRect();
        const cx = btnRect.left + btnRect.width / 2;
        const cy = btnRect.top + btnRect.height / 2;
        _minimizeAlert(alertEl, cx, cy);
      });
    }

    const closeWithSuccess = (viaDismiss) => {
      wrap.remove();
      _displayed.delete(alert.id);
      _displayedBlocking.delete(alert.id);  // v2.3.9
      console.log('[MysifaAlerts] closeWithSuccess id=', alert.id, 'viaDismiss=', viaDismiss, 'waiters=', _blockingAckResolvers.length);
      const cbs = _blockingAckResolvers.slice();
      _blockingAckResolvers = [];
      cbs.forEach(cb => {
        try {
          if (viaDismiss) cb.reject(new Error('dismissed'));
          else cb.resolve();
        } catch (e) {}
      });
    };

    const onValidate = async () => {
      // v2.2.85 : bouton disabled tant que required pas OK, donc si on arrive
      // ici, tout est valide. Plus de warning "valider quand même" — les
      // questions non-required peuvent rester vides sans souci.
      if (!_isComplete(wrap, alert)) return;  // sécurité (bouton disabled)
      // v2.4.3 : garde-fou anti double-submit — si l'op clique en rafale, on
      // ne lance qu'UN seul POST /ack. Sans ça chaque clic crée une ligne
      // d'historique (bug observé : 20 acks identiques à la même seconde).
      if (wrap._ackSubmitting) return;
      wrap._ackSubmitting = true;
      const btnEl = wrap.querySelector('.ta-validate');
      if (btnEl) { btnEl.disabled = true; btnEl.style.opacity = '.5'; btnEl.style.cursor = 'wait'; }
      let ok = false;
      try {
        ok = await _submitAck(alert.id, wrap, alert);
      } finally {
        if (!ok && btnEl) { btnEl.disabled = false; btnEl.style.opacity = ''; btnEl.style.cursor = ''; }
        if (!ok) wrap._ackSubmitting = false;
      }
      if (ok) {
        // v2.3.32 : remerciement à l'opérateur (style toast vert
        // "Saisie enregistrée" de fabrication_page.py via showToast).
        _toast('Merci pour votre réponse au questionnaire.');
        closeWithSuccess();
        // La page peut relire ses mesures (onglet Qualité de la saisie prod).
        try { window.dispatchEvent(new CustomEvent('mysifa-alerte-validee', { detail: { id: alert.id } })); } catch (e) {}
      }
    };
    wrap.querySelector('.ta-validate').addEventListener('click', onValidate);
    // v2.2.85 : brancher les listeners d'inputs pour mettre à jour l'état disabled
    // du bouton Valider en temps réel selon les questions obligatoires.
    // v2.5.21 : référence de l'alerte portée par le wrap, pour que le handler
    // inline des réponses (_onChoiceChange) puisse recalculer l'état du bouton
    // Valider sans dépendre de l'ordre d'exécution des listeners.
    wrap._alertRef = alert;
    const _syncValidate = () => _updateValidateState(wrap, alert);
    // .ta-cl-com-text ajouté : taper dans la zone de commentaire obligatoire
    // doit débloquer Valider en temps réel, sans attendre un autre événement.
    // Écoute sur la carte entière : les mesures ajoutées par l'opérateur
    // (nombre libre) débloquent Valider comme les autres champs.
    wrap.addEventListener('change', _syncValidate);
    wrap.addEventListener('input', _syncValidate);
    _syncValidate();

    // v164 : bouton dismiss (fermeture silencieuse, aucune trace)
    const dismissBtn = wrap.querySelector('.ta-dismiss');
    if (dismissBtn) {
      dismissBtn.addEventListener('click', async () => {
        try {
          const r = await fetch('/api/maintenance/alerts/' + alert.id + '/dismiss', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: '{}',
          });
          if (!r.ok) {
            _toast('Fermeture refusée.', true);
            return;
          }
          closeWithSuccess(true);  // v2.3.6 : dismiss → reject les waiters
        } catch (e) {
          _toast('Erreur réseau — réessaie', true);
        }
      });
    }
    return wrap;
  }

  function _nbAffichees() {
    let n = 0;
    _displayed.forEach(w => { if (!(w && w.getAttribute && w.getAttribute('data-demande') === '1')) n++; });
    return n;
  }

  async function _poll() {
    const r = await _fetchActive();
    const items = (r && Array.isArray(r.items)) ? r.items : [];
    // v2.2.66 + v2.3.8 : ferme visuellement les alertes qui ne sont plus
    // renvoyées par le serveur, MAIS bypasse les alertes bloquantes affichées
    // via 423 (elles ne sont pas dans /alerts/active — c'est normal).
    const activeIds = new Set(items.map(it => it.id));
    for (const [dispId, wrap] of Array.from(_displayed.entries())) {
      if (!activeIds.has(dispId)) {
        // v2.3.9 : bypass si alerte bloquante (source: 423). Set JS + attribut
        // DOM en double sécurité.
        if (_displayedBlocking.has(dispId)) continue;
        if (wrap && wrap.getAttribute && wrap.getAttribute('data-blocking-alert') === '1') continue;
        try { if (wrap && wrap.remove) wrap.remove(); } catch (e) {}
        _displayed.delete(dispId);
      }
    }
    // Ajout des nouvelles alertes.
    for (const raw of items) {
      if (_displayed.has(raw.id)) continue;
      // Queue mode : au plus UNE alerte visible à la fois sur l'écran de
      // l'opérateur. Tant qu'une alerte est en cours (non validée), on ne
      // pousse rien de nouveau, quelle que soit la file d'attente.
      // Une carte ouverte à la demande (contrôle laissé ouvert dans la colonne
      // de la saisie prod, 10/12/2026) ne retient pas les autres alertes.
      if (_settings.stack_mode !== 'stack' && _nbAffichees() > 0) {
        break;
      }
      const alert = _normalizeAlert(raw);
      const wrap = _renderAlert(alert);
      _displayed.set(raw.id, wrap);
      if (_settings.stack_mode !== 'stack') {
        break;
      }
    }
  }

  // v2.2.89 : afficher des alertes bloquantes récupérées par le front (via 423)
  async function _showBlockingAlerts(items) {
    if (!Array.isArray(items) || !items.length) return;
    if (!_started) {
      try { await _loadSettings(); } catch(e){}
    }
    for (const raw of items) {
      if (_displayed.has(raw.id)) continue;
      const alert = _normalizeAlert(raw);
      const wrap = _renderAlert(alert);
      // v2.3.9 : marqueur DOM + Set JS pour double sécurité contre le cleanup.
      wrap.setAttribute('data-blocking-alert', '1');
      _displayed.set(raw.id, wrap);
      _displayedBlocking.add(raw.id);
      console.log('[MysifaAlerts] showBlockingAlerts add id=', raw.id, 'blocking Set size=', _displayedBlocking.size);
    }
  }

  // v2.3.29 : détecte si l'opérateur a déjà commencé à remplir une alerte
  // (au moins une case cochée, une valeur saisie ou un commentaire écrit).
  // Sert de garde-fou avant flushOpenAcks : on ne soumet pas un ack vide.
  function _hasUserInput(wrap) {
    if (!wrap) return false;
    const cmt = (wrap.querySelector('.ta-comment')?.value || '').trim();
    if (cmt) return true;
    const responses = _readResponses(wrap);
    return responses && Object.keys(responses).length > 0;
  }

  // v2.3.29 : soumet toutes les alertes non-bloquantes qui ont déjà des
  // données saisies par l'opérateur, puis retire leur DOM. Appelé avant
  // toute saisie non-productive (code != 01 et != 03) pour éviter que
  // _auto_ack_periodic_alerts_on_arret côté serveur écrase la saisie
  // avec un ack vide "Fermée auto : XX – <label>".
  async function _flushOpenAcks() {
    const wraps = Array.from(document.querySelectorAll('.ta-sim'));
    const results = [];
    for (const wrap of wraps) {
      // Ignore : mode simulation (bouton "Tester sur moi") + alertes bloquantes
      // (elles exigent une interaction explicite, pas de flush silencieux)
      if (wrap.getAttribute('data-simulate') === '1') continue;
      if (wrap.classList.contains('ta-blocking')) continue;
      const alert = wrap._alert;
      if (!alert || alert.__simulate) continue;
      if (!_hasUserInput(wrap)) continue;
      // Soumission — reprend la même logique que le bouton Valider.
      const ok = await _submitAck(alert.id, wrap, alert);
      results.push({ id: alert.id, ok });
      if (ok) {
        try { wrap.remove(); } catch(_) {}
        _displayed.delete(alert.id);
        _displayedBlocking.delete(alert.id);
      }
    }
    return results;
  }

  async function _ouvrirDemande(rawAlert, opts) {
    if (!rawAlert || rawAlert.id == null) return null;
    if (!_started) {
      try { await _loadSettings(); } catch (e) {}
    }
    const deja = _displayed.get(rawAlert.id);
    if (deja && deja.isConnected) {
      const el = deja.querySelector('.ta-sim-alert');
      if (el && el.classList.contains('ta-minimized')) _restoreAlert(el);
      return deja;
    }
    const alert = _normalizeAlert(rawAlert);
    alert.block_production = false;
    alert.dismiss_button = Object.assign({}, alert.dismiss_button, { enabled: false });
    alert.no_dossier = typeof rawAlert.no_dossier === 'string' ? rawAlert.no_dossier : '';
    alert.machine = typeof opts.machine === 'string' ? opts.machine : '';
    const wrap = _renderAlert(alert);
    wrap.classList.remove('ta-blocking');
    wrap.setAttribute('data-demande', '1');
    _displayed.set(alert.id, wrap);
    _displayedBlocking.add(alert.id);  // le poll ne la retire pas
    const actions = wrap.querySelector('.ta-sim-actions');
    if (actions) {
      const fermer = document.createElement('button');
      fermer.type = 'button';
      fermer.className = 'ta-sim-btn ta-fermer-demande';
      fermer.textContent = 'Fermer';
      let armeJusqua = 0;
      fermer.addEventListener('click', () => {
        if (_hasUserInput(wrap) && Date.now() > armeJusqua) {
          armeJusqua = Date.now() + 4000;
          fermer.textContent = 'Fermer sans enregistrer';
          fermer.classList.add('ta-confirmer');
          setTimeout(() => {
            if (!fermer.isConnected || Date.now() < armeJusqua) return;
            fermer.textContent = 'Fermer';
            fermer.classList.remove('ta-confirmer');
          }, 4100);
          return;
        }
        try { wrap.remove(); } catch (e) {}
        _displayed.delete(alert.id);
        _displayedBlocking.delete(alert.id);
      });
      actions.appendChild(fermer);
    }
    return wrap;
  }

  // Aperçu dans le formulaire d'administration : la carte réelle, posée dans
  // `container`, interactive (Valider se débloque comme chez l'opérateur)
  // mais sans aucun envoi.
  function apercu(rawAlert, container) {
    if (!container) return;
    const alert = _normalizeAlert(rawAlert);
    const _s = alert.size || 'medium';
    container.innerHTML = '<div class="ta-apercu ta-sz-' + _s + '">' + _alertHtml(alert) + '</div>';
    const wrap = container.firstElementChild;
    wrap._alertRef = alert;
    const _sync = () => _updateValidateState(wrap, alert);
    wrap.addEventListener('change', _sync);
    wrap.addEventListener('input', _sync);
    wrap.querySelectorAll('.ta-validate, .ta-dismiss').forEach(b => b.addEventListener('click', (e) => e.preventDefault()));
    _initColle(wrap);
    _sync();
  }

  window.MysifaAlerts = {
    apercu: apercu,
    start: async function() {
      if (_started) return;
      _started = true;
      await _loadSettings();
      await _poll();
      if (_pollTimer) clearInterval(_pollTimer);
      _pollTimer = setInterval(_poll, POLL_INTERVAL_MS);
    },
    stop: function() {
      _started = false;
      if (_pollTimer) clearInterval(_pollTimer);
      _pollTimer = null;
    },
    refresh: function() { return _poll(); },
    // Contrôle produit : à rappeler quand la colonne de la saisie prod
    // apparaît ou disparaît (changement d'onglet, largeur d'écran).
    replacer: function() { _replacer(); },
    // Carte affichée pour cette alerte (dans la colonne ou flottante), ou null.
    affichee: function(id) { const w = _displayed.get(id); return (w && w.isConnected) ? w : null; },
    showBlockingAlerts: function(items) { return _showBlockingAlerts(items); },
    // Test qualité lancé à la demande (saisie prod, onglet Qualité) : la
    // vraie carte, validée par /ack comme une alerte poussée. Jamais
    // bloquante, le poll ne la retire pas, et « Fermer » la referme sans
    // rien enregistrer (deuxième clic demandé si une réponse est saisie).
    // opts.machine : machine affichée par la page, transmise à l'ack.
    ouvrir: function(rawAlert, opts) { return _ouvrirDemande(rawAlert, opts || {}); },
    // v2.3.29 : à appeler côté client avant toute saisie non-productive
    // pour préserver les données que l'op a déjà saisies dans une alerte
    // (sinon l'auto-close backend écrit un ack vide "Fermée auto : XX").
    flushOpenAcks: function() { return _flushOpenAcks(); },
    // v2.3.6 : retourne une Promise résolue quand toutes les alertes bloquantes
    // à l'écran sont ACK (rejetée si dismiss). Permet à fabrication_page de
    // retenter automatiquement la saisie 03/88 après validation.
    waitForBlockingAck: function() {
      return new Promise((resolve, reject) => {
        _blockingAckResolvers.push({ resolve, reject });
      });
    },
    // v2.3.13 : mode simulation. Prend un objet alerte au format DB
    // ({id, nom, params, ...}) et l'affiche en réutilisant la vraie fonction
    // _renderAlert. Aucune trace en base : le submit d'ack est court-circuité.
    // Utilisé par le bouton "Tester sur moi" de l'admin, garantit que tout
    // changement du runtime bénéficie automatiquement au simulateur.
    simulate: async function(rawAlert, opts) {
      opts = opts || {};
      if (!_started) {
        try { await _loadSettings(); } catch(e){}
      }
      const alert = _normalizeAlert(rawAlert);
      alert.__simulate = true;  // flag inspecté par _submitAck
      const wrap = _renderAlert(alert);
      wrap.setAttribute('data-simulate', '1');
      _displayed.set(alert.id, wrap);
      _displayedBlocking.add(alert.id);  // ne pas cleanup par le poll
      // Ajouter un bouton "Quitter le test" si demandé
      if (opts.exitButton !== false) {
        const exitBtn = document.createElement('button');
        exitBtn.className = 'ta-sim-exit';
        exitBtn.textContent = '× Quitter le test';
        exitBtn.addEventListener('click', () => {
          try { wrap.remove(); } catch(e) {}
          _displayed.delete(alert.id);
          _displayedBlocking.delete(alert.id);
        });
        wrap.appendChild(exitBtn);
      }
      return wrap;
    },
  };
})();
