/**
 * MySifa — Messagerie : ce que les grandes messageries font et que le widget
 * ne faisait pas. Chargé après chat_widget.js et chat_widget_v2.js (injection
 * de main.py, _BOUTONS_JS), branché sur les points d'accroche de window._CW.
 *
 *   Historique      remonter dans la conversation charge les messages anciens
 *   Recherche       filtre des conversations + recherche dans les messages (Alt+M)
 *   Liens           URL cliquables, « #référence » vers l'objet (config.py)
 *   Mise en forme   **gras**, _italique_, ~~barré~~, `code`, listes « - »
 *   Brouillons      le texte en cours est gardé par conversation
 *   Sourdine        par conversation : 1 h, jusqu'à demain 7 h, jusqu'à réactivation
 *   Épinglage       conversations épinglées en tête de leur section
 *   Raccourcis      ↑ modifie son dernier message, Alt+↑/↓ change de conversation,
 *                   Échap ferme le fil, vide la recherche ou annule la réponse
 *   Fils            réponses rangées sous un message, hors du flux du canal
 *   Actions         message → NC (MyQualité) ; tâche ouverte à qui a l'accès
 *   Dossier         MySifaChat.ouvrirDossier(ref) : discussion rattachée au dossier
 *   Temps réel      flux /api/chat/stream ; l'interrogation régulière ne sert
 *                   plus que de secours quand le flux est coupé
 */
(function () {
  'use strict';
  const CW = window._CW;
  if (!CW || CW._plus) return;
  CW._plus = true;

  const esc = (s) => CW.escCW(s);
  const escA = (s) => CW.escCW(s).replace(/'/g, '&#39;');
  const api = (p, o) => CW.api(p, o);
  const JSONH = { 'Content-Type': 'application/json' };

  const ICO = {
    fil: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><line x1="8" y1="9" x2="16" y2="9"/><line x1="8" y1="13" x2="13" y2="13"/></svg>',
    nc: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    pin: '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="12" y1="17" x2="12" y2="22"/><path d="M5 17h14l-2-5V5a2 2 0 0 0-2-2H9a2 2 0 0 0-2 2v7z"/></svg>',
    muet: '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13.7 21a2 2 0 0 1-3.4 0"/><path d="M18.6 13A17.9 17.9 0 0 1 18 8"/><path d="M6.3 6.3A5.9 5.9 0 0 0 6 8c0 7-3 9-3 9h14"/><path d="M18 8a6 6 0 0 0-9.3-5"/><line x1="1" y1="1" x2="23" y2="23"/></svg>',
    plus: '<svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><circle cx="3" cy="8" r="1.4"/><circle cx="8" cy="8" r="1.4"/><circle cx="13" cy="8" r="1.4"/></svg>',
    envoyer: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/></svg>',
  };

  // ── Styles ────────────────────────────────────────────────────────────────
  const CSS = `
.cw-search-row{padding:10px 10px 2px;flex-shrink:0}
#cw-list-search{width:100%;box-sizing:border-box;padding:7px 10px;border-radius:8px;border:1px solid var(--border);
  background:var(--bg);color:var(--text);font:inherit;font-size:12px;outline:none}
#cw-list-search:focus{border-color:var(--accent)}
#cw-panel-left.cw-searching .cw-section-collapsed #cw-channels,
#cw-panel-left.cw-searching .cw-section-collapsed #cw-dms{display:block}
#cw-panel-left.cw-searching #cw-channels,#cw-panel-left.cw-searching #cw-dms{max-height:none}
#cw-search-results{border-top:1px solid var(--border);padding-bottom:8px}
#cw-search-results.cw-hidden{display:none}
.cw-sr-item{display:block;width:100%;text-align:left;border:none;background:transparent;cursor:pointer;
  padding:8px 12px;font:inherit;color:var(--text2)}
.cw-sr-item:hover{background:var(--accent-bg)}
.cw-sr-meta{font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cw-sr-body{font-size:12px;line-height:1.35;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.cw-sr-body mark{background:var(--accent-bg);color:var(--accent);border-radius:3px;padding:0 1px}
.cw-sr-vide{padding:8px 12px;font-size:12px;color:var(--muted);margin:0}
.cw-channel-item{position:relative}
.cw-channel-item.cw-muted .cw-chan-label{color:var(--muted)}
.cw-channel-item.cw-muted .cw-unread-badge{background:var(--muted)}
.cw-chan-flags{display:inline-flex;gap:3px;color:var(--muted);flex-shrink:0}
.cw-draft-tag{font-size:10px;color:var(--accent);font-style:italic;flex-shrink:0}
.cw-chan-more{display:none;position:absolute;right:6px;top:50%;transform:translateY(-50%);width:24px;height:24px;
  border-radius:6px;align-items:center;justify-content:center;color:var(--muted);background:var(--card);border:1px solid var(--border)}
.cw-channel-item:hover .cw-chan-more,.cw-channel-item:focus-within .cw-chan-more{display:inline-flex}
.cw-chan-more:hover{color:var(--accent);border-color:var(--accent)}
@media (hover:none){.cw-channel-item:hover .cw-chan-more{display:none}}
#cw-chan-menu{position:fixed;z-index:9600;min-width:210px;background:var(--card);border:1px solid var(--border);
  border-radius:10px;padding:4px;box-shadow:0 8px 28px rgba(0,0,0,.35)}
#cw-chan-menu button{display:block;width:100%;text-align:left;border:none;background:transparent;color:var(--text);
  font:inherit;font-size:13px;padding:8px 10px;border-radius:6px;cursor:pointer}
#cw-chan-menu button:hover{background:var(--accent-bg);color:var(--accent)}
#cw-chan-menu .cw-cm-sep{height:1px;background:var(--border);margin:4px 2px}
#cw-chan-menu .cw-cm-titre{font-size:11px;color:var(--muted);padding:6px 10px 2px}
.cw-code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;
  background:color-mix(in srgb,var(--text) 10%,transparent);padding:1px 4px;border-radius:4px}
.cw-md-list{margin:2px 0;padding-left:18px}
.cw-md-list li{margin:1px 0}
a.cw-lien,a.cw-ref{color:inherit;text-decoration:underline;text-underline-offset:2px;word-break:break-all}
a.cw-ref{font-weight:600;word-break:normal}
.cw-mention{color:var(--accent);font-weight:700}
.cw-fil-lien{display:inline-flex;align-items:center;gap:6px;margin:3px 0 0;padding:3px 8px;border-radius:8px;
  border:1px solid var(--border);background:transparent;color:var(--accent);font:inherit;font-size:12px;font-weight:600;cursor:pointer}
.cw-fil-lien:hover{background:var(--accent-bg);border-color:var(--accent)}
.cw-fil-lien span{color:var(--muted);font-weight:400}
.cw-mine .cw-fil-lien{align-self:flex-end}
.cw-load-older{text-align:center;color:var(--muted);font-size:12px;padding:4px 0}
.cw-msg-flash{animation:cwFlash 1.6s ease-out}
@keyframes cwFlash{0%,40%{background:var(--accent-bg)}100%{background:transparent}}
#cw-thread{position:absolute;inset:0;z-index:6;background:var(--card);display:flex;flex-direction:column;min-height:0}
#cw-thread.cw-hidden{display:none}
.cw-thread-head{display:flex;align-items:center;gap:8px;padding:12px 14px;border-bottom:1px solid var(--border);flex-shrink:0}
.cw-thread-head h3{margin:0;font-size:14px;font-weight:700;color:var(--text);flex:1;min-width:0;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cw-thread-head h3 span{font-weight:400;color:var(--muted)}
.cw-thread-head button{border:none;background:transparent;color:var(--muted);font-size:20px;line-height:1;cursor:pointer;padding:2px 6px}
#cw-thread-list{flex:1;overflow-y:auto;padding:12px 14px 8px;display:flex;flex-direction:column;gap:10px;min-height:0}
.cw-thread-sep{font-size:11px;color:var(--muted);display:flex;align-items:center;gap:8px}
.cw-thread-sep::after{content:"";flex:1;height:1px;background:var(--border)}
.cw-thread-input{display:flex;gap:8px;align-items:flex-end;padding:10px 12px;border-top:1px solid var(--border);flex-shrink:0}
#cw-thread-input{flex:1;resize:none;max-height:120px;min-height:38px;box-sizing:border-box;padding:9px 12px;border-radius:18px;
  border:1px solid var(--border);background:var(--bg);color:var(--text);font:inherit;font-size:13px;outline:none}
#cw-thread-input:focus{border-color:var(--accent)}
#cw-thread-send{width:38px;height:38px;border-radius:12px;border:1px solid var(--border);background:var(--accent-bg);
  color:var(--accent);cursor:pointer;display:flex;align-items:center;justify-content:center;flex-shrink:0}
#cw-dossier-lien{text-decoration:none;font-size:12px;font-weight:600;color:var(--accent);padding:4px 8px;
  border:1px solid var(--border);border-radius:8px;white-space:nowrap}
#cw-dossier-lien:hover{border-color:var(--accent);background:var(--accent-bg)}
#cw-dossier-lien.cw-hidden{display:none}
`;
  function injecterStyles() {
    if (document.getElementById('cw-plus-styles')) return;
    const st = document.createElement('style');
    st.id = 'cw-plus-styles';
    st.textContent = CSS;
    document.head.appendChild(st);
  }

  // ── Réglages serveur et droits ────────────────────────────────────────────
  let REFS = [];
  let configDemandee = false;
  let accesQualite = false;
  function chargerConfig() {
    if (configDemandee) return;
    configDemandee = true;
    api('/api/chat/config').then((c) => {
      REFS = ((c && c.references) || []).map((r) => {
        try {
          return { re: new RegExp('(^|[\\s(\\[,;:])#(?:' + r.motif + ')(?=$|[\\s).,;:!?\\]])', 'g'), url: r.url, libelle: r.libelle || '' };
        } catch (e) { return null; }
      }).filter(Boolean);
    }).catch(() => {});
    api('/api/auth/me').then((u) => {
      const m = (u && u.access_map && u.access_map.qualite) || {};
      const n = m._app || (u && u.role === 'superadmin' ? 'admin' : 'none');
      accesQualite = n === 'write' || n === 'admin';
    }).catch(() => {});
    const tache = () => {
      const T = window.MySifaTacheRapide;
      if (T && T.disponible) T.disponible().then((v) => { CW._peutTache = !!v; }).catch(() => {});
    };
    // mysifa_tache_quick.js est chargé en defer : il arrive après ce fichier.
    if (document.readyState === 'complete') tache();
    else window.addEventListener('load', tache, { once: true });
  }

  // ── Mise en forme d'un message ────────────────────────────────────────────
  function formatBody(body) {
    let t = String(body || '').replace(/\r\n/g, '\n');
    const slots = [];
    const put = (html) => '\u0000' + (slots.push(html) - 1) + '\u0000';
    t = t.replace(/`([^`\n]{1,400})`/g, (m, c) => put('<code class="cw-code">' + esc(c) + '</code>'));
    t = t.replace(/\b(?:https?:\/\/|www\.)[^\s<>"'\u0000]+/gi, (m) => {
      let url = m, fin = '';
      while (/[.,;:!?)\]]$/.test(url)) { fin = url.slice(-1) + fin; url = url.slice(0, -1); }
      const href = /^www\./i.test(url) ? 'https://' + url : url;
      return put('<a class="cw-lien" href="' + escA(href) + '" target="_blank" rel="noopener noreferrer">' + esc(url) + '</a>') + fin;
    });
    REFS.forEach((r) => {
      r.re.lastIndex = 0;
      t = t.replace(r.re, (m, avant) => {
        const ref = m.slice(avant.length + 1);
        const href = r.url.split('{ref}').join(encodeURIComponent(ref));
        return avant + put('<a class="cw-ref" href="' + escA(href) + '" title="' + escA((r.libelle ? r.libelle + ' ' : '') + ref) + '">#' + esc(ref) + '</a>');
      });
    });
    t = esc(t)
      .replace(/\*\*([^*\n]+?)\*\*/g, '<strong>$1</strong>')
      .replace(/~~([^~\n]+?)~~/g, '<s>$1</s>')
      .replace(/(^|[\s(])_([^_\n]+?)_(?=$|[\s).,;:!?])/g, '$1<em>$2</em>')
      .replace(/(^|[\s(])@([A-Za-z0-9][A-Za-z0-9_]{1,40})\b/g, (m, a, n) => a + '<span class="cw-mention">@' + n.replace(/_/g, ' ') + '</span>');
    // Listes : lignes consécutives « - », « • », « * » ou « 1. ».
    const lignes = t.split('\n');
    const out = [];
    let liste = null;
    const fermer = () => { if (liste) { out.push('<' + liste.tag + ' class="cw-md-list">' + liste.items.join('') + '</' + liste.tag + '>'); liste = null; } };
    lignes.forEach((l) => {
      const puce = l.match(/^\s*(?:[-•*])\s+(.*)$/);
      const num = !puce && l.match(/^\s*\d{1,3}[.)]\s+(.*)$/);
      const tag = puce ? 'ul' : num ? 'ol' : null;
      if (tag) {
        if (!liste || liste.tag !== tag) { fermer(); liste = { tag, items: [] }; }
        liste.items.push('<li>' + (puce || num)[1] + '</li>');
      } else {
        fermer();
        out.push(l + '\n');
      }
    });
    fermer();
    t = out.join('').replace(/\n$/, '').replace(/\n/g, '<br>').replace(/<br>(<[uo]l)/g, '$1');
    return t.replace(/\u0000(\d+)\u0000/g, (m, i) => slots[Number(i)] || '');
  }
  CW.formatBody = formatBody;

  // ── Brouillons ────────────────────────────────────────────────────────────
  const BR_KEY = () => 'cw-brouillons-' + (CW.uid || 0);
  function brouillons() {
    try { return JSON.parse(localStorage.getItem(BR_KEY()) || '{}') || {}; } catch (e) { return {}; }
  }
  function ecrireBrouillon(id, texte) {
    if (!id) return;
    const b = brouillons();
    const v = String(texte || '');
    if (v.trim()) b[id] = v; else delete b[id];
    try { localStorage.setItem(BR_KEY(), JSON.stringify(b)); } catch (e) {}
  }
  let brTimer = 0;
  function brancherBrouillon() {
    const inp = document.getElementById('cw-input');
    if (!inp || inp._cwBrouillon) return;
    inp._cwBrouillon = true;
    inp.addEventListener('input', () => {
      clearTimeout(brTimer);
      const id = CW.activeId;
      brTimer = setTimeout(() => ecrireBrouillon(id, inp.value), 300);
    });
  }

  // ── Historique : remonter charge les messages précédents ──────────────────
  let plusAncien = true;
  let chargeAncien = false;
  function plusAncienDate() {
    const w = document.querySelector('#cw-messages .cw-msg-wrap[data-at]');
    return w ? w.dataset.at : '';
  }
  async function chargerAnciens() {
    const box = document.getElementById('cw-messages');
    const id = CW.activeId;
    const avant = plusAncienDate();
    if (!box || !id || !avant || !plusAncien || chargeAncien) return;
    chargeAncien = true;
    const ind = document.createElement('div');
    ind.className = 'cw-load-older';
    ind.textContent = 'Chargement…';
    box.insertBefore(ind, box.firstChild);
    try {
      const data = await api('/api/chat/channels/' + id + '/messages?before=' + encodeURIComponent(avant));
      if (CW.activeId !== id) return;
      plusAncien = !!data.has_more;
      const msgs = data.messages || [];
      ind.remove();
      if (!msgs.length) return;
      const hAvant = box.scrollHeight;
      const frag = document.createDocumentFragment();
      let dk = '';
      msgs.forEach((m) => {
        const k = CW.dateKey(m.created_at || '');
        if (k && k !== dk) { dk = k; frag.appendChild(CW.buildDateSep(m.created_at)); }
        frag.appendChild(CW.renderMsg(m));
      });
      const premier = box.firstElementChild;
      if (premier && premier.classList.contains('cw-date-sep') && premier.dataset.dk === dk) premier.remove();
      box.insertBefore(frag, box.firstChild);
      box.scrollTop += box.scrollHeight - hAvant;
    } catch (e) {
      ind.remove();
    } finally {
      chargeAncien = false;
    }
  }
  function brancherHistorique() {
    const box = document.getElementById('cw-messages');
    if (!box || box._cwHisto) return;
    box._cwHisto = true;
    box.addEventListener('scroll', () => { if (box.scrollTop < 80) chargerAnciens(); }, { passive: true });
  }

  function remplirFlux(msgs) {
    const box = document.getElementById('cw-messages');
    if (!box) return;
    box.innerHTML = '';
    let dk = '';
    msgs.forEach((m) => {
      const k = CW.dateKey(m.created_at || '');
      if (k && k !== dk) { dk = k; box.appendChild(CW.buildDateSep(m.created_at)); }
      box.appendChild(CW.renderMsg(m));
      if (m.id > CW.lastMsgId) CW.lastMsgId = m.id;
    });
  }
  function eclairer(el) {
    if (!el) return;
    el.scrollIntoView({ block: 'center' });
    el.classList.remove('cw-msg-flash');
    void el.offsetWidth;
    el.classList.add('cw-msg-flash');
  }

  // ── Liste : recherche, épinglées, sourdine ────────────────────────────────
  let requete = '';
  const norm = (s) => String(s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');

  CW.arrangeChannels = function (liste) {
    let l = liste.slice();
    if (requete) {
      const q = norm(requete);
      l = l.filter((c) => norm(c.display_name || c.name).includes(q));
    }
    const epingles = l.filter((c) => c.pinned_at).sort((a, b) => String(a.pinned_at).localeCompare(String(b.pinned_at)));
    return epingles.concat(l.filter((c) => !c.pinned_at));
  };

  CW.decorateChannelItem = function (btn, ch) {
    const corps = btn.querySelector('.cw-chan-body');
    if (ch.muted) btn.classList.add('cw-muted');
    if (corps && (ch.pinned_at || ch.muted)) {
      const f = document.createElement('span');
      f.className = 'cw-chan-flags';
      f.innerHTML = (ch.pinned_at ? '<span title="Épinglée">' + ICO.pin + '</span>' : '') +
        (ch.muted ? '<span title="' + escA(libelleSourdine(ch.muted_until)) + '">' + ICO.muet + '</span>' : '');
      const label = corps.querySelector('.cw-chan-label');
      if (label) label.after(f); else corps.appendChild(f);
    }
    if (corps && ch.id !== CW.activeId && brouillons()[ch.id]) {
      const d = document.createElement('span');
      d.className = 'cw-draft-tag';
      d.textContent = 'brouillon';
      corps.appendChild(d);
    }
    const plus = document.createElement('span');
    plus.className = 'cw-chan-more';
    plus.setAttribute('role', 'button');
    plus.setAttribute('aria-label', 'Options de la conversation');
    plus.title = 'Options';
    plus.innerHTML = ICO.plus;
    plus.addEventListener('click', (e) => { e.stopPropagation(); e.preventDefault(); ouvrirMenuConv(ch, plus); });
    btn.appendChild(plus);
    btn.addEventListener('contextmenu', (e) => { e.preventDefault(); ouvrirMenuConv(ch, btn, e.clientX, e.clientY); });
    let lp = 0;
    btn.addEventListener('touchstart', () => { lp = setTimeout(() => { lp = 0; ouvrirMenuConv(ch, btn); }, 500); }, { passive: true });
    ['touchend', 'touchmove', 'touchcancel'].forEach((ev) => btn.addEventListener(ev, () => { if (lp) { clearTimeout(lp); lp = 0; } }, { passive: true }));
  };

  function libelleSourdine(jusqua) {
    if (!jusqua) return '';
    if (String(jusqua).startsWith('9999')) return 'Sourdine jusqu’à réactivation';
    try {
      const d = new Date(String(jusqua).replace(' ', 'T'));
      const auj = new Date();
      const memeJour = d.toDateString() === auj.toDateString();
      const h = d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
      return 'Sourdine jusqu’à ' + (memeJour ? h : d.toLocaleDateString('fr-FR', { weekday: 'long' }) + ' ' + h);
    } catch (e) { return 'Sourdine'; }
  }

  function fermerMenuConv() {
    const m = document.getElementById('cw-chan-menu');
    if (m) m.remove();
  }
  function ouvrirMenuConv(ch, ancre, x, y) {
    fermerMenuConv();
    const m = document.createElement('div');
    m.id = 'cw-chan-menu';
    m.setAttribute('role', 'menu');
    const item = (label, fn) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.setAttribute('role', 'menuitem');
      b.textContent = label;
      b.addEventListener('click', async (e) => {
        e.stopPropagation();
        fermerMenuConv();
        try {
          await fn();
          await CW.syncChatState(false);
        } catch (err) {
          CW.toast((err && err.message) || 'Action impossible.', 'danger');
        }
      });
      m.appendChild(b);
    };
    const prefs = (corps) => api('/api/chat/channels/' + ch.id + '/prefs', { method: 'PATCH', headers: JSONH, body: JSON.stringify(corps) });
    item(ch.pinned_at ? 'Retirer des épinglées' : 'Épingler en haut', () => prefs({ epingle: !ch.pinned_at }));
    const sep = document.createElement('div');
    sep.className = 'cw-cm-sep';
    m.appendChild(sep);
    if (ch.muted) {
      const t = document.createElement('div');
      t.className = 'cw-cm-titre';
      t.textContent = libelleSourdine(ch.muted_until);
      m.appendChild(t);
      item('Réactiver les notifications', () => prefs({ sourdine: null }));
    } else {
      item('Sourdine 1 h', () => prefs({ sourdine: '1h' }));
      item('Sourdine jusqu’à demain 7 h', () => prefs({ sourdine: 'demain' }));
      item('Sourdine jusqu’à réactivation', () => prefs({ sourdine: 'toujours' }));
    }
    document.body.appendChild(m);
    const r = ancre.getBoundingClientRect();
    let left = x != null ? x : r.right - m.offsetWidth;
    let top = y != null ? y : r.bottom + 4;
    left = Math.max(8, Math.min(left, window.innerWidth - m.offsetWidth - 8));
    if (top + m.offsetHeight > window.innerHeight - 8) top = Math.max(8, (y != null ? y : r.top) - m.offsetHeight - 4);
    m.style.left = left + 'px';
    m.style.top = top + 'px';
    setTimeout(() => document.addEventListener('click', fermerMenuConv, { once: true }), 0);
  }

  // Recherche : champ en tête de liste, résultats de messages sous les sections.
  let rechTimer = 0;
  let rechSeq = 0;
  function brancherRecherche() {
    const gauche = document.getElementById('cw-panel-left');
    if (!gauche || document.getElementById('cw-list-search')) return;
    const row = document.createElement('div');
    row.className = 'cw-search-row';
    row.innerHTML = '<input type="search" id="cw-list-search" placeholder="Rechercher (conversations, messages)" autocomplete="off" ' +
      'title="Conversations et messages (Alt+M)" aria-label="Rechercher dans la messagerie">';
    const avant = gauche.querySelector('.cw-list-section-channels');
    gauche.insertBefore(row, avant || gauche.firstChild);
    const res = document.createElement('div');
    res.id = 'cw-search-results';
    res.className = 'cw-hidden';
    gauche.appendChild(res);
    const inp = row.querySelector('input');
    inp.addEventListener('input', () => {
      requete = inp.value.trim();
      gauche.classList.toggle('cw-searching', !!requete);
      CW.renderChannelLists();
      clearTimeout(rechTimer);
      rechTimer = setTimeout(rechercherMessages, 250);
    });
    inp.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        const premier = gauche.querySelector('.cw-channel-item, .cw-sr-item');
        if (premier) premier.click();
      }
    });
  }
  async function rechercherMessages() {
    const res = document.getElementById('cw-search-results');
    if (!res) return;
    const q = requete;
    const seq = ++rechSeq;
    if (q.length < 2) { res.classList.add('cw-hidden'); res.innerHTML = ''; return; }
    let liste = [];
    try { liste = (await api('/api/chat/search?q=' + encodeURIComponent(q))) || []; } catch (e) { liste = []; }
    if (seq !== rechSeq) return;
    res.classList.remove('cw-hidden');
    const marquer = (txt) => {
      const brut = String(txt || '');
      const i = norm(brut).indexOf(norm(q));
      if (i < 0) return esc(brut);
      const debut = Math.max(0, i - 40);
      return (debut ? '…' : '') + esc(brut.slice(debut, i)) + '<mark>' + esc(brut.slice(i, i + q.length)) + '</mark>' + esc(brut.slice(i + q.length));
    };
    res.innerHTML = '<div class="cw-section-row"><span class="cw-section-label">Messages</span></div>' +
      (liste.length ? '' : '<p class="cw-sr-vide">Aucun résultat pour « ' + esc(q) + ' »</p>');
    liste.forEach((r) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'cw-sr-item';
      let quand = '';
      try { quand = new Date(String(r.created_at).replace(' ', 'T')).toLocaleDateString('fr-FR', { day: '2-digit', month: '2-digit' }); } catch (e) {}
      b.innerHTML = '<div class="cw-sr-meta">' + esc(r.channel_label || '') + ' · ' + esc(r.user_nom || '') + ' · ' + esc(quand) + '</div>' +
        '<div class="cw-sr-body">' + marquer(r.body) + '</div>';
      b.addEventListener('click', () => allerAuMessage(r));
      res.appendChild(b);
    });
  }
  async function allerAuMessage(r) {
    if (!CW.open) await CW.openPanel();
    if (CW.activeId !== r.channel_id) await CW.selectChannel(r.channel_id);
    if (r.thread_root_id) { ouvrirFil(r.thread_root_id, r.id); return; }
    const sel = '#cw-messages .cw-msg-wrap[data-id="' + r.id + '"]';
    let el = document.querySelector(sel);
    if (!el) {
      try {
        const data = await api('/api/chat/channels/' + r.channel_id + '/messages?around=' + r.id);
        CW.lastMsgId = 0;
        remplirFlux(data.messages || []);
        plusAncien = !!data.has_more;
        el = document.querySelector(sel);
      } catch (e) {}
    }
    eclairer(el);
  }

  // ── Fils de discussion ────────────────────────────────────────────────────
  let filId = null;
  let filCible = null;
  function heure(iso) {
    try { return new Date(String(iso).replace(' ', 'T')).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' }); } catch (e) { return ''; }
  }
  function libelleFil(n, last) {
    return n + ' réponse' + (n > 1 ? 's' : '') + (last ? '<span> · dernière à ' + esc(heure(last)) + '</span>' : '');
  }
  function majLienFil(rootId, n, last) {
    const wrap = document.querySelector('#cw-messages .cw-msg-wrap[data-id="' + rootId + '"]');
    if (!wrap) return;
    if (wrap._cwMsg) { wrap._cwMsg.thread_count = n; wrap._cwMsg.thread_last_at = last; }
    let l = wrap.querySelector('.cw-fil-lien');
    if (!n) { if (l) l.remove(); return; }
    if (!l) {
      l = document.createElement('button');
      l.type = 'button';
      l.className = 'cw-fil-lien';
      l.addEventListener('click', (e) => { e.stopPropagation(); ouvrirFil(rootId); });
      const bw = wrap.querySelector('.cw-msg-bubble-wrap');
      (bw || wrap).appendChild(l);
    }
    l.innerHTML = libelleFil(n, last);
  }

  CW.decorateMsg = function (wrap, msg) {
    if (CW._dansFil || msg.is_soft_deleted) return;
    if (msg.thread_count > 0) {
      const l = document.createElement('button');
      l.type = 'button';
      l.className = 'cw-fil-lien';
      l.innerHTML = libelleFil(msg.thread_count, msg.thread_last_at);
      l.addEventListener('click', (e) => { e.stopPropagation(); ouvrirFil(msg.id); });
      const bw = wrap.querySelector('.cw-msg-bubble-wrap');
      (bw || wrap).appendChild(l);
    }
  };

  function construireFil() {
    let p = document.getElementById('cw-thread');
    if (p) return p;
    const droite = document.getElementById('cw-panel-right');
    if (!droite) return null;
    p = document.createElement('div');
    p.id = 'cw-thread';
    p.className = 'cw-hidden';
    p.innerHTML =
      '<div class="cw-thread-head"><h3 id="cw-thread-titre">Fil</h3>' +
      '<button type="button" id="cw-thread-close" aria-label="Fermer le fil" title="Fermer (Échap)">×</button></div>' +
      '<div id="cw-thread-list"></div>' +
      '<div class="cw-thread-input"><textarea id="cw-thread-input" rows="1" placeholder="Répondre dans le fil…"></textarea>' +
      '<button type="button" id="cw-thread-send" aria-label="Envoyer dans le fil">' + ICO.envoyer + '</button></div>';
    droite.appendChild(p);
    p.querySelector('#cw-thread-close').addEventListener('click', fermerFil);
    const ta = p.querySelector('#cw-thread-input');
    ta.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { e.stopPropagation(); fermerFil(); return; }
      if (e.key === 'Enter' && !e.shiftKey && !e.ctrlKey && !e.altKey && !e.isComposing) { e.preventDefault(); envoyerFil(); }
    });
    ta.addEventListener('input', () => { ta.style.height = 'auto'; ta.style.height = Math.min(ta.scrollHeight, 120) + 'px'; });
    p.querySelector('#cw-thread-send').addEventListener('click', envoyerFil);
    return p;
  }
  async function chargerFil(defiler) {
    const id = filId;
    const list = document.getElementById('cw-thread-list');
    if (!id || !list || !CW.activeId) return;
    let data;
    try { data = await api('/api/chat/channels/' + CW.activeId + '/messages?thread=' + id); } catch (e) { return; }
    if (filId !== id) return;
    const bas = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
    const msgs = data.messages || [];
    list.innerHTML = '';
    CW._dansFil = true;
    try {
      msgs.forEach((m, i) => {
        list.appendChild(CW.renderMsg(m));
        if (i === 0) {
          const s = document.createElement('div');
          s.className = 'cw-thread-sep';
          const n = msgs.length - 1;
          s.textContent = n ? n + ' réponse' + (n > 1 ? 's' : '') : 'Aucune réponse pour l’instant';
          list.appendChild(s);
        }
      });
    } finally {
      CW._dansFil = false;
    }
    if (filCible) {
      eclairer(list.querySelector('.cw-msg-wrap[data-id="' + filCible + '"]'));
      filCible = null;
    } else if (defiler || bas) {
      list.scrollTop = list.scrollHeight;
    }
    const n = Math.max(0, msgs.length - 1);
    majLienFil(id, n, n ? msgs[msgs.length - 1].created_at : '');
  }
  function ouvrirFil(rootId, cible) {
    const p = construireFil();
    if (!p) return;
    filId = Number(rootId);
    filCible = cible || null;
    const ch = (CW.channels || []).find((c) => c.id === CW.activeId);
    const t = document.getElementById('cw-thread-titre');
    if (t) t.innerHTML = 'Fil <span>· ' + esc(ch ? ch.display_name || ch.name || '' : '') + '</span>';
    p.classList.remove('cw-hidden');
    document.getElementById('cw-thread-list').innerHTML = '';
    chargerFil(true);
    setTimeout(() => { const ta = document.getElementById('cw-thread-input'); if (ta && !CW.isMobile()) ta.focus(); }, 30);
  }
  function fermerFil() {
    filId = null;
    const p = document.getElementById('cw-thread');
    if (p) p.classList.add('cw-hidden');
  }
  let envoiFil = false;
  async function envoyerFil() {
    const ta = document.getElementById('cw-thread-input');
    const texte = ta ? ta.value.trim() : '';
    if (!texte || !filId || !CW.activeId || envoiFil) return;
    envoiFil = true;
    try {
      await api('/api/chat/channels/' + CW.activeId + '/messages', {
        method: 'POST', headers: JSONH, body: JSON.stringify({ body: texte, thread_root_id: filId }),
      });
      ta.value = '';
      ta.style.height = '';
      await chargerFil(true);
    } catch (e) {
      CW.toast((e && e.message) || 'Envoi impossible.', 'danger');
    } finally {
      envoiFil = false;
    }
  }

  // ── Actions depuis un message ─────────────────────────────────────────────
  CW.menuExtras = function (msg, ch) {
    const x = [];
    if (!CW._dansFil && !msg.thread_root_id && ch) {
      x.push({ ico: ICO.fil, label: 'Répondre dans un fil', action: () => ouvrirFil(msg.id) });
    }
    if (accesQualite && msg.body) {
      x.push({
        ico: ICO.nc, label: 'Créer une NC', action: () => {
          const canal = ch ? ch.display_name || ch.name || '' : '';
          const texte = 'Depuis la messagerie' + (canal ? ' · ' + canal : '') +
            (msg.user_nom ? ' · message de ' + msg.user_nom : '') + '\n\n' + msg.body;
          try { localStorage.setItem('mysifa-nc-depuis-message', JSON.stringify({ texte, at: Date.now() })); } catch (e) {}
          window.open('/qualite?nouvelle_nc=formulaire', '_blank', 'noopener');
        },
      });
    }
    return x;
  };

  // ── Conversation rattachée à un dossier ───────────────────────────────────
  function urlDossier(ref) {
    const r = REFS[0];
    return r ? r.url.split('{ref}').join(encodeURIComponent(ref)) : '';
  }
  CW.afterHeader = function (ch) {
    const hdr = document.getElementById('cw-panel-header');
    if (!hdr) return;
    let a = document.getElementById('cw-dossier-lien');
    const url = ch && ch.dossier_ref ? urlDossier(ch.dossier_ref) : '';
    if (!url) { if (a) a.classList.add('cw-hidden'); return; }
    if (!a) {
      a = document.createElement('a');
      a.id = 'cw-dossier-lien';
      a.textContent = 'Voir le dossier';
      const info = document.getElementById('cw-channel-info');
      hdr.insertBefore(a, info || document.getElementById('cw-close'));
    }
    a.href = url;
    a.title = 'Dossier ' + ch.dossier_ref;
    a.classList.remove('cw-hidden');
  };

  window.MySifaChat = window.MySifaChat || {};
  window.MySifaChat.ouvrirDossier = async function (ref) {
    try {
      if (!(await CW.ensureReady())) return;
      const r = await api('/api/chat/dossier/canal', { method: 'POST', headers: JSONH, body: JSON.stringify({ ref: String(ref) }) });
      await CW.syncChatState(false);
      if (!CW.open) await CW.openPanel();
      await CW.selectChannel(r.channel_id);
    } catch (e) {
      CW.toast((e && e.message) || 'Discussion du dossier indisponible.', 'danger');
    }
  };

  // ── Points d'accroche du cœur ─────────────────────────────────────────────
  CW.afterRenderLists = function () {
    injecterStyles();
    chargerConfig();
    brancherRecherche();
    brancherBrouillon();
    brancherHistorique();
    demarrerFlux();
  };

  CW.beforeSelect = function (ancien, nouveau) {
    const inp = document.getElementById('cw-input');
    if (ancien && inp) { clearTimeout(brTimer); ecrireBrouillon(ancien, inp.value); }
    if (ancien !== nouveau) fermerFil();
  };

  CW.afterSelect = function (id, data) {
    plusAncien = !!(data && data.has_more);
    brancherHistorique();
    brancherBrouillon();
    const inp = document.getElementById('cw-input');
    if (inp) {
      const b = brouillons()[id] || '';
      if (inp.value !== b) {
        inp.value = b;
        if (CW.resizeCwInput) CW.resizeCwInput(inp);
      }
    }
  };

  CW.afterSend = function (id) {
    clearTimeout(brTimer);
    ecrireBrouillon(id, '');
  };

  CW.onPollData = function (data) {
    (data.threads || []).forEach((t) => {
      majLienFil(t.root_id, t.count, t.last_at);
      if (filId === t.root_id) chargerFil(false);
    });
  };

  CW.onEscape = function () {
    if (document.getElementById('cw-chan-menu')) { fermerMenuConv(); return true; }
    if (filId) { fermerFil(); return true; }
    const s = document.getElementById('cw-list-search');
    if (s && s.value) {
      s.value = '';
      s.dispatchEvent(new Event('input'));
      return true;
    }
    if (CW._replyToId) { CW.cancelReply(); return true; }
    return false;
  };

  // ↑ dans un champ vide : modifier son dernier message (15 min, sans pièce jointe).
  CW.onInputKey = function (e, inp) {
    if (e.key !== 'ArrowUp' || e.altKey || e.shiftKey || e.ctrlKey || e.metaKey || inp.value) return false;
    const wraps = document.querySelectorAll('#cw-messages .cw-msg-wrap.cw-mine');
    for (let i = wraps.length - 1; i >= 0; i--) {
      const w = wraps[i];
      const m = w._cwMsg;
      if (!m || m.is_soft_deleted || m.attachment_url || m.poll) continue;
      const age = Date.now() - new Date(String(m.created_at || '').replace(' ', 'T')).getTime();
      if (age > 900000) return false;
      e.preventDefault();
      CW.startEdit(w, m);
      return true;
    }
    return false;
  };

  function conversationsVisibles() {
    return Array.from(document.querySelectorAll('#cw-channels .cw-channel-item, #cw-dms .cw-channel-item'))
      .map((b) => Number(b.dataset.id)).filter(Boolean);
  }
  document.addEventListener('keydown', (e) => {
    // Alt+M : ouvrir la messagerie sur la recherche (Cmd/Ctrl+K appartient à la palette).
    if (e.altKey && !e.ctrlKey && !e.metaKey && e.code === 'KeyM') {
      if (!document.getElementById('cw-panel')) return;
      e.preventDefault();
      (async () => {
        if (!CW.open) await CW.openPanel();
        if (CW.isMobile() && document.body.classList.contains('cw-chat-active')) {
          const back = document.getElementById('cw-back-list');
          if (back) back.click();
        }
        const s = document.getElementById('cw-list-search');
        if (s) { s.focus(); s.select(); }
      })();
      return;
    }
    if (CW.open && e.altKey && !e.ctrlKey && !e.metaKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) {
      const ids = conversationsVisibles();
      if (!ids.length) return;
      e.preventDefault();
      const i = ids.indexOf(CW.activeId);
      const j = e.key === 'ArrowDown' ? Math.min(ids.length - 1, i + 1) : Math.max(0, i < 0 ? 0 : i - 1);
      if (ids[j] && ids[j] !== CW.activeId) CW.selectChannel(ids[j]);
    }
  });

  // ── Temps réel ────────────────────────────────────────────────────────────
  // Le flux réveille le widget ; l'interrogation régulière (5 s) ralentit à
  // 60 s tant qu'il tient, et reprend dès qu'il tombe.
  let flux = null;
  let fluxOk = false;
  let majTimer = 0;
  let reprise = 0;
  function rythme(lent) {
    const ms = lent ? 60000 : 5000;
    if (CW.bgPollMs === ms && CW.pollMs === ms) return;
    CW.bgPollMs = ms;
    CW.pollMs = ms;
    if (CW.bgPollTimer) CW.startBgPoll();
    if (CW.pollTimer) {
      clearInterval(CW.pollTimer);
      CW.pollTimer = setInterval(CW.pollMessages, ms);
    }
  }
  function surMaj() {
    CW.syncChatState(true);
    if (CW.open && CW.activeId) {
      CW.pollMessages();
      if (CW.refreshVisibleReactions) CW.refreshVisibleReactions();
    }
    if (filId) chargerFil(false);
  }
  function demarrerFlux() {
    if (flux || !window.EventSource || !CW.uid || CW.isPortal) return;
    try { flux = new EventSource('/api/chat/stream'); } catch (e) { flux = null; return; }
    flux.addEventListener('pret', () => { fluxOk = true; rythme(true); });
    flux.addEventListener('maj', () => { clearTimeout(majTimer); majTimer = setTimeout(surMaj, 150); });
    flux.onerror = () => {
      if (fluxOk) { fluxOk = false; rythme(false); }
      // Fermé pour de bon (erreur HTTP) : nouvel essai dans 30 s, en secours.
      if (flux && flux.readyState === 2) {
        flux = null;
        clearTimeout(reprise);
        reprise = setTimeout(demarrerFlux, 30000);
      }
    };
  }
  window.addEventListener('pagehide', () => { if (flux) { flux.close(); flux = null; } });
})();
