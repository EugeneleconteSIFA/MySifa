/* Paramètres › Atelier › Produits spéciaux (table planning_typologies).
   Référentiel du planning (table planning_typologies) : la liste proposée dans
   la fiche d'un dossier, « Non » par défaut. Rien ne dépend d'un libellé.
   Données : GET    /api/planning/typologies/admin
             POST   /api/planning/typologies/admin          (création)
             PUT    /api/planning/typologies/admin/{id}     (modification)
             DELETE /api/planning/typologies/admin/{id}     (supprimée si inutilisée, désactivée sinon)
   Accès : section « fabrication », revérifié par l'API. */
(function () {
  'use strict';

  var API = '/api/planning/typologies/admin';
  var S = { data: null, edition: null };   // edition : id en cours de modification, ou 'nouveau'

  function req(path, opt) {
    return fetch(API + path, Object.assign({ credentials: 'include', headers: { 'Content-Type': 'application/json' } }, opt || {}))
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error((j && j.detail) || ('Erreur ' + r.status));
          return j;
        });
      });
  }
  function toastMsg(msg, err) {
    if (typeof window.toast === 'function') window.toast(msg, err);
  }
  function el(tag, attrs) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'text') e.textContent = v;
      else if (k === 'style') e.style.cssText = v;
      else if (k.slice(0, 2) === 'on') e.addEventListener(k.slice(2).toLowerCase(), v);
      else if (k === 'value') e.value = v;
      else if (k === 'checked') e.checked = !!v;
      else e.setAttribute(k, v === true ? '' : v);
    });
    for (var i = 2; i < arguments.length; i++) {
      var c = arguments[i];
      if (c === null || c === undefined || c === false) continue;
      e.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
    }
    return e;
  }

  var BTN = 'border-radius:10px;padding:7px 14px;font-size:13px;font-weight:600;cursor:pointer;font-family:inherit;';
  var BTN_CARD = BTN + 'background:var(--bg);border:1px solid var(--border);color:var(--text)';
  var BTN_ACCENT = BTN + 'background:var(--accent);border:1px solid var(--accent);color:white';
  var BTN_DANGER = BTN + 'background:var(--danger);border:1px solid var(--danger);color:white';
  var CHAMP = 'background:var(--card);border:1px solid var(--border);border-radius:10px;padding:8px 12px;color:var(--text);font-size:13px;font-family:inherit';
  var CARTE = 'background:var(--card);border:1px solid var(--border);border-radius:12px;padding:12px 16px;margin-bottom:8px';

  function formulaire(t, racine) {
    var d = {
      libelle: t ? t.libelle : '',
      ordre: t ? t.ordre : ((S.data.typologies || []).length + 1),
      actif: t ? t.actif : true
    };
    var lab = function (x) { return el('div', { style: 'font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);margin:0 0 6px', text: x }); };
    var enregistrer = function () {
      if (!d.libelle.trim()) { toastMsg('Libellé obligatoire.', true); return; }
      var p = t ? req('/' + t.id, { method: 'PUT', body: JSON.stringify(d) }) : req('', { method: 'POST', body: JSON.stringify(d) });
      p.then(function () { toastMsg(t ? 'Produit spécial enregistré.' : 'Produit spécial créé.'); S.edition = null; charger(); })
        .catch(function (e) { toastMsg(e.message, true); });
    };
    var champ = el('input', { type: 'text', value: d.libelle, maxlength: '60', style: CHAMP + ';width:100%',
      onInput: function (ev) { d.libelle = ev.target.value; },
      onKeydown: function (ev) { if (ev.key === 'Enter') enregistrer(); if (ev.key === 'Escape') { S.edition = null; rendre(racine); } } });
    requestAnimationFrame(function () { champ.focus(); });
    var actif = el('input', { type: 'checkbox', checked: d.actif, onChange: function () { d.actif = actif.checked; } });
    return el('div', { style: CARTE + ';border-color:var(--accent)' },
      el('div', { style: 'display:grid;grid-template-columns:minmax(0,1fr) 110px;gap:10px' },
        el('div', null, lab('Libellé'), champ),
        el('div', null, lab('Ordre'), el('input', { type: 'number', value: d.ordre, style: CHAMP + ';width:100%', onInput: function (ev) { d.ordre = ev.target.value; } }))),
      el('label', { style: 'display:flex;gap:8px;align-items:center;font-size:13px;margin-top:12px;color:var(--text)' },
        actif, 'Proposée dans la fiche d’un dossier'),
      el('div', { style: 'display:flex;gap:8px;justify-content:flex-end;margin-top:12px;flex-wrap:wrap' },
        el('button', { type: 'button', style: BTN_CARD, text: 'Annuler', onClick: function () { S.edition = null; rendre(racine); } }),
        el('button', { type: 'button', style: BTN_ACCENT, text: 'Enregistrer', onClick: enregistrer })));
  }

  function rendre(racine) {
    racine.innerHTML = '';
    if (!S.data) { racine.appendChild(el('div', { style: 'color:var(--muted);font-size:13px', text: 'Chargement…' })); return; }
    (S.data.typologies || []).forEach(function (t) {
      if (S.edition === t.id) { racine.appendChild(formulaire(t, racine)); return; }
      racine.appendChild(el('div', { style: CARTE + ';display:flex;gap:12px;align-items:center;flex-wrap:wrap' + (t.actif ? '' : ';opacity:.6') },
        el('div', { style: 'flex:1;min-width:200px' },
          el('div', { style: 'font-size:14px;font-weight:700;color:var(--text)', text: t.libelle + (t.actif ? '' : ' (inactif)') }),
          el('div', { style: 'font-size:12px;color:var(--muted);margin-top:3px', text: t.nb_dossiers + ' dossier(s)' })),
        el('button', { type: 'button', style: BTN_CARD, text: 'Modifier', onClick: function () { S.edition = t.id; rendre(racine); } }),
        (t.actif || !t.nb_dossiers) ? el('button', { type: 'button', style: BTN_DANGER, text: t.nb_dossiers ? 'Désactiver' : 'Supprimer', onClick: function () {
          var msg = t.nb_dossiers ? 'Désactiver « ' + t.libelle + ' » ? Ses ' + t.nb_dossiers + ' dossier(s) le gardent.' : 'Supprimer « ' + t.libelle + ' » ?';
          if (!window.confirm(msg)) return;
          req('/' + t.id, { method: 'DELETE' })
            .then(function (r) { toastMsg(r.resultat === 'supprime' ? 'Produit spécial supprimé.' : 'Produit spécial désactivé.'); charger(); })
            .catch(function (e) { toastMsg(e.message, true); });
        } }) : null));
    });
    if (S.edition === 'nouveau') racine.appendChild(formulaire(null, racine));
    else racine.appendChild(el('button', { type: 'button', style: BTN_CARD, text: '+ Ajouter un produit spécial', onClick: function () { S.edition = 'nouveau'; rendre(racine); } }));
  }

  function charger() {
    var racine = document.getElementById('typologies-root');
    if (!racine) return;
    req('').then(function (d) { S.data = d; rendre(racine); })
      .catch(function (e) { racine.textContent = 'Chargement impossible — ' + e.message + '.'; });
  }

  window.initTypologiesPanel = function () {
    var racine = document.getElementById('typologies-root');
    if (!racine) return;
    rendre(racine);
    charger();
  };
})();
