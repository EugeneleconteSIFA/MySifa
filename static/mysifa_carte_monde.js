/*
 * MySifa — carte du monde vectorielle, sans dépendance (30/11/2026).
 *
 * Servie par le VPS : aucune tuile, aucune bibliothèque externe. Le fond est
 * le TopoJSON world-atlas `static/geo/countries-110m.json` (Natural Earth,
 * domaine public), décodé ici ; la projection est Natural Earth I.
 *
 *   const c = MySifaCarteMonde.creer(conteneur, {
 *     couleur: p => '#1D9E75',      // couleur du point (donnée du référentiel)
 *     titre:   p => 'Nom · Ville',  // infobulle
 *     surPoint: p => …,             // clic sur un point isolé
 *   });
 *   c.points(liste)                 // [{id, lat, lon, …}]
 *   c.selection(id)                 // point entouré
 *   c.centrer(lat, lon, kMin)       // zoom animé sur un point
 *   c.zoom(2) / c.zoom(0.5) / c.monde()
 *
 * Zoom molette (autour du curseur), glisser pour déplacer, pincer au doigt.
 * Les points proches à l'écran sont regroupés ; un clic sur un groupe zoome
 * dessus jusqu'à ce qu'il s'éclate.
 */
(function () {
  'use strict';
  if (window.MySifaCarteMonde) return;

  const URL_FOND = '/static/geo/countries-110m.json?v=1';
  const ANTARCTIQUE = '010';
  const K_MAX = 40;
  const RAYON_GROUPE = 18;
  const ZOOM_LOGO = 3.5;     // zoom à partir duquel un point montre le logo de l'entreprise
  const NS = 'http://www.w3.org/2000/svg';

  // ── Fond : TopoJSON → anneaux [lon, lat] ───────────────────────────
  let _fond = null;
  function chargerFond() {
    if (!_fond) {
      _fond = fetch(URL_FOND, { credentials: 'include' })
        .then(r => { if (!r.ok) throw new Error('fond ' + r.status); return r.json(); })
        .then(decoder)
        .catch(e => { _fond = null; throw e; });
    }
    return _fond;
  }
  function decoder(topo) {
    const tr = topo.transform || { scale: [1, 1], translate: [0, 0] };
    const arcs = topo.arcs.map(arc => {
      let x = 0, y = 0;
      return arc.map(p => { x += p[0]; y += p[1]; return [x * tr.scale[0] + tr.translate[0], y * tr.scale[1] + tr.translate[1]]; });
    });
    const anneau = ids => {
      const pts = [];
      ids.forEach((i, n) => {
        const a = i < 0 ? arcs[~i].slice().reverse() : arcs[i];
        a.forEach((p, j) => { if (n === 0 || j > 0) pts.push(p); });
      });
      return pts;
    };
    const pays = [];
    (topo.objects.countries.geometries || []).forEach(g => {
      if (String(g.id) === ANTARCTIQUE) return;
      let polys = [];
      if (g.type === 'Polygon') polys = [g.arcs];
      else if (g.type === 'MultiPolygon') polys = g.arcs;
      const anneaux = [];
      polys.forEach(poly => poly.forEach(r => anneaux.push(anneau(r))));
      if (anneaux.length) pays.push({ id: String(g.id), nom: (g.properties && g.properties.name) || '', anneaux });
    });
    return pays;
  }

  // ── Projection Natural Earth I (radians → plan) ────────────────────
  const RAD = Math.PI / 180;
  function naturalEarth(lon, lat) {
    const l = lon * RAD, p = lat * RAD, p2 = p * p, p4 = p2 * p2;
    return [
      l * (0.8707 - 0.131979 * p2 + p4 * (-0.013791 + p4 * (0.003971 * p2 - 0.001529 * p4))),
      p * (1.007226 + p2 * (0.015085 + p4 * (-0.044475 + 0.028874 * p2 - 0.005916 * p4))),
    ];
  }

  // Inverse (plan → degrés) : Newton sur la latitude, puis la longitude.
  function naturalEarthInverse(x, y) {
    let p = y, i = 25, d;
    do {
      const p2 = p * p, p4 = p2 * p2;
      d = (p * (1.007226 + p2 * (0.015085 + p4 * (-0.044475 + 0.028874 * p2 - 0.005916 * p4))) - y) /
        (1.007226 + p2 * (0.015085 * 3 + p4 * (-0.044475 * 7 + 0.028874 * 9 * p2 - 0.005916 * 11 * p4)));
      p -= d;
    } while (Math.abs(d) > 1e-9 && --i > 0);
    const p2 = p * p, p4 = p2 * p2;
    const l = x / (0.8707 - 0.131979 * p2 + p4 * (-0.013791 + p4 * (0.003971 * p2 - 0.001529 * p4)));
    return [l / RAD, p / RAD];
  }

  function el(nom, attrs) {
    const e = document.createElementNS(NS, nom);
    if (attrs) Object.keys(attrs).forEach(k => e.setAttribute(k, attrs[k]));
    return e;
  }

  function creer(conteneur, opts) {
    opts = opts || {};
    const couleur = opts.couleur || (() => 'currentColor');
    const titre = opts.titre || (p => String(p.id));

    conteneur.classList.add('cm-boite');
    conteneur.innerHTML = '';
    const svg = el('svg', { class: 'cm-svg', role: 'img', 'aria-label': 'Carte du monde' });
    const gTerre = el('g', { class: 'cm-terre' });
    const gPoints = el('g', { class: 'cm-points' });
    svg.appendChild(gTerre); svg.appendChild(gPoints);
    conteneur.appendChild(svg);
    const bulle = document.createElement('div');
    bulle.className = 'cm-bulle';
    conteneur.appendChild(bulle);
    const outils = document.createElement('div');
    outils.className = 'cm-outils';
    [['+', 'Zoomer', () => api.zoom(2)], ['−', 'Dézoomer', () => api.zoom(0.5)], ['Monde', 'Vue du monde', () => api.monde()]]
      .forEach(([t, aide, fn]) => {
        const b = document.createElement('button');
        b.type = 'button'; b.className = 'cm-btn'; b.textContent = t; b.title = aide;
        b.addEventListener('click', e => { e.stopPropagation(); fn(); if (t !== 'Monde') signalerGeste(); });
        outils.appendChild(b);
      });
    conteneur.appendChild(outils);

    let W = 0, H = 0, s = 1, ox = 0, oy = 0;       // ajustement de base
    const T = { k: 1, x: 0, y: 0 };                 // zoom courant
    let liste = [], sel = null, survole = null, pays = null, anim = 0;
    const plan = (sx, sy) => [((sx - T.x) / T.k - ox) / s, -(((sy - T.y) / T.k) - oy) / s];
    // Geste de l'utilisateur (pas un zoom commandé par la page) : la page peut
    // proposer « Rechercher dans cette zone ».
    const signalerGeste = () => { if (opts.surDeplacement) opts.surDeplacement(); };

    const base = (lon, lat) => { const q = naturalEarth(lon, lat); return [q[0] * s + ox, -q[1] * s + oy]; };
    const ecran = (lon, lat) => { const b = base(lon, lat); return [b[0] * T.k + T.x, b[1] * T.k + T.y]; };

    function ajuster() {
      W = conteneur.clientWidth || 600; H = conteneur.clientHeight || 380;
      svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
      // Monde habité : de -56° à 84° de latitude, -180° à 180° de longitude.
      const g = naturalEarth(-180, 0), d = naturalEarth(180, 0), h = naturalEarth(0, 84), b = naturalEarth(0, -56);
      s = Math.min(W / (d[0] - g[0]), H / (h[1] - b[1])) * 0.98;
      ox = W / 2; oy = H / 2 + ((h[1] + b[1]) / 2) * s;
    }
    function dessinerFond() {
      gTerre.innerHTML = '';
      if (!pays) return;
      const frag = document.createDocumentFragment();
      pays.forEach(c => {
        let d = '';
        c.anneaux.forEach(r => {
          r.forEach((p, i) => { const q = base(p[0], p[1]); d += (i ? 'L' : 'M') + q[0].toFixed(1) + ',' + q[1].toFixed(1); });
          d += 'Z';
        });
        const path = el('path', { d, class: 'cm-pays', 'vector-effect': 'non-scaling-stroke' });
        frag.appendChild(path);
      });
      gTerre.appendChild(frag);
    }
    function borner() {
      const marge = Math.min(W, H) * 0.3;
      T.k = Math.max(1, Math.min(K_MAX, T.k));
      T.x = Math.min(marge, Math.max(W - W * T.k - marge, T.x));
      T.y = Math.min(marge, Math.max(H - H * T.k - marge, T.y));
    }
    function appliquer() {
      borner();
      gTerre.setAttribute('transform', 'translate(' + T.x.toFixed(2) + ',' + T.y.toFixed(2) + ') scale(' + T.k.toFixed(4) + ')');
      dessinerPoints();
    }

    function groupes() {
      const out = [];
      liste.forEach(p => {
        if (p.lat == null || p.lon == null || isNaN(p.lat) || isNaN(p.lon)) return;
        const q = ecran(+p.lon, +p.lat);
        const g = out.find(o => Math.hypot(o.x0 - q[0], o.y0 - q[1]) < RAYON_GROUPE);
        if (g) { g.m.push(p); g.sx += q[0]; g.sy += q[1]; }
        else out.push({ x0: q[0], y0: q[1], sx: q[0], sy: q[1], m: [p] });
      });
      out.forEach(o => { o.x = o.sx / o.m.length; o.y = o.sy / o.m.length; });
      return out;
    }
    function dessinerPoints() {
      gPoints.innerHTML = '';
      const frag = document.createDocumentFragment();
      groupes().forEach((o, i) => {
        if (o.x < -20 || o.y < -20 || o.x > W + 20 || o.y > H + 20) return;
        const seul = o.m.length === 1, p = o.m[0];
        const g = el('g', { class: 'cm-pt' + (seul ? '' : ' cm-groupe'), transform: 'translate(' + o.x.toFixed(1) + ',' + o.y.toFixed(1) + ')', 'data-g': i });
        const choisi = o.m.some(m => String(m.id) === String(sel));
        const vise = survole != null && o.m.some(m => String(m.id) === String(survole));
        if (vise) g.setAttribute('class', g.getAttribute('class') + ' cm-vise');
        if (choisi) {
          const anneau = el('circle', { r: seul ? 11 : 16, class: 'cm-sel' });
          if (seul) anneau.setAttribute('stroke', couleur(p));
          g.appendChild(anneau);
        }
        // Au zoom, un point isolé qui a un logo devient une pastille à son image.
        const img = seul && T.k >= ZOOM_LOGO && opts.image ? opts.image(p) : '';
        const c = el('circle', { r: seul ? (img ? 13 : 6) : 11, class: 'cm-rond' + (img ? ' cm-logo' : '') });
        if (seul) c.setAttribute(img ? 'stroke' : 'fill', couleur(p));
        g.appendChild(c);
        if (img) {
          const im = el('image', { x: -9, y: -9, width: 18, height: 18, preserveAspectRatio: 'xMidYMid meet' });
          im.setAttribute('href', img);
          g.appendChild(im);
        }
        if (!seul) {
          const t = el('text', { 'text-anchor': 'middle', dy: '0.35em', class: 'cm-nb' });
          t.textContent = String(o.m.length);
          g.appendChild(t);
        }
        if (vise && seul) {
          const t = el('text', { x: img ? 17 : 10, dy: '0.35em', class: 'cm-etiquette' });
          t.textContent = titre(p);
          g.appendChild(t);
        }
        g.__groupe = o;
        frag.appendChild(g);
      });
      gPoints.appendChild(frag);
    }

    // ── Animation ────────────────────────────────────────────────────
    function aller(cible, duree) {
      cancelAnimationFrame(anim);
      const d0 = { k: T.k, x: T.x, y: T.y }, t0 = performance.now();
      duree = duree == null ? 450 : duree;
      if (!duree) { Object.assign(T, cible); appliquer(); return; }
      const pas = now => {
        let u = Math.min(1, (now - t0) / duree);
        u = u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2;
        T.k = d0.k + (cible.k - d0.k) * u; T.x = d0.x + (cible.x - d0.x) * u; T.y = d0.y + (cible.y - d0.y) * u;
        appliquer();
        if (u < 1) anim = requestAnimationFrame(pas);
      };
      anim = requestAnimationFrame(pas);
    }
    function zoomAutour(f, cx, cy, duree) {
      const k = Math.max(1, Math.min(K_MAX, T.k * f)), r = k / T.k;
      aller({ k, x: cx - (cx - T.x) * r, y: cy - (cy - T.y) * r }, duree);
    }
    function centrerBase(bx, by, k, duree) {
      k = Math.max(1, Math.min(K_MAX, k));
      aller({ k, x: W / 2 - bx * k, y: H / 2 - by * k }, duree);
    }

    // ── Interactions ─────────────────────────────────────────────────
    const doigts = new Map();
    let glisse = null, pince = null;
    const local = ev => { const r = svg.getBoundingClientRect(); return [(ev.clientX - r.left) * (W / r.width), (ev.clientY - r.top) * (H / r.height)]; };

    svg.addEventListener('wheel', ev => {
      ev.preventDefault();
      const q = local(ev);
      zoomAutour(Math.exp(-ev.deltaY * 0.0025), q[0], q[1], 0);
      signalerGeste();
    }, { passive: false });
    svg.addEventListener('pointerdown', ev => {
      doigts.set(ev.pointerId, local(ev));
      if (doigts.size === 1) glisse = { q: local(ev), x: T.x, y: T.y, bouge: false, id: ev.pointerId };
      else if (doigts.size === 2) {
        const [a, b] = [...doigts.values()];
        pince = { d: Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, k: T.k, x: T.x, y: T.y, m: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] };
        glisse = null;
      }
    });
    svg.addEventListener('pointermove', ev => {
      if (doigts.has(ev.pointerId)) doigts.set(ev.pointerId, local(ev));
      if (pince && doigts.size === 2) {
        const [a, b] = [...doigts.values()];
        const k = Math.max(1, Math.min(K_MAX, pince.k * Math.hypot(a[0] - b[0], a[1] - b[1]) / pince.d)), r = k / pince.k;
        T.k = k; T.x = pince.m[0] - (pince.m[0] - pince.x) * r; T.y = pince.m[1] - (pince.m[1] - pince.y) * r;
        appliquer(); signalerGeste();
        return;
      }
      if (glisse && glisse.id === ev.pointerId) {
        const q = local(ev), dx = q[0] - glisse.q[0], dy = q[1] - glisse.q[1];
        if (!glisse.bouge && Math.hypot(dx, dy) > 4) {
          glisse.bouge = true;
          conteneur.classList.add('cm-glisse');
          try { svg.setPointerCapture(ev.pointerId); } catch (e) {}
          masquerBulle();
        }
        if (glisse.bouge) { cancelAnimationFrame(anim); T.x = glisse.x + dx; T.y = glisse.y + dy; appliquer(); signalerGeste(); }
        return;
      }
      survol(ev);
    });
    const fin = ev => {
      const g = glisse;
      doigts.delete(ev.pointerId);
      if (doigts.size < 2) pince = null;
      conteneur.classList.remove('cm-glisse');
      glisse = null;
      if (ev.type !== 'pointerup' || !g || g.bouge || g.id !== ev.pointerId) return;
      const cible = ev.target && ev.target.closest ? ev.target.closest('.cm-pt') : null;
      if (cible && cible.__groupe) cliquerGroupe(cible.__groupe);
    };
    svg.addEventListener('pointerup', fin);
    svg.addEventListener('pointercancel', fin);
    svg.addEventListener('pointerleave', () => { if (!glisse) { masquerBulle(); annoncerSurvol(null); } });
    svg.addEventListener('dblclick', ev => { const q = local(ev); zoomAutour(2, q[0], q[1]); signalerGeste(); });

    function cliquerGroupe(o) {
      if (o.m.length === 1) { if (opts.surPoint) opts.surPoint(o.m[0]); return; }
      // Points confondus (même ville) : un zoom ne les séparera jamais.
      const memes = o.m.every(m => Math.abs(m.lat - o.m[0].lat) < 1e-4 && Math.abs(m.lon - o.m[0].lon) < 1e-4);
      if (memes || T.k >= K_MAX) { if (opts.surGroupe) opts.surGroupe(o.m); return; }
      const bx = (o.x - T.x) / T.k, by = (o.y - T.y) / T.k;
      centrerBase(bx, by, T.k * 3);
    }
    function survol(ev) {
      const cible = ev.target && ev.target.closest ? ev.target.closest('.cm-pt') : null;
      if (!cible || !cible.__groupe) { masquerBulle(); annoncerSurvol(null); return; }
      const o = cible.__groupe;
      annoncerSurvol(o.m.length === 1 ? o.m[0].id : null);
      // Un point isolé porte déjà son étiquette : pas de bulle en plus.
      if (o.m.length === 1) { masquerBulle(); return; }
      bulle.textContent = '';
      o.m.slice(0, 12).forEach((m, i) => {
        if (i) bulle.appendChild(document.createElement('br'));
        bulle.appendChild(document.createTextNode(titre(m)));
      });
      if (o.m.length > 12) { bulle.appendChild(document.createElement('br')); bulle.appendChild(document.createTextNode('+ ' + (o.m.length - 12))); }
      const r = conteneur.getBoundingClientRect();
      bulle.style.left = Math.min(ev.clientX - r.left + 12, r.width - 40) + 'px';
      bulle.style.top = (ev.clientY - r.top - 10) + 'px';
      bulle.classList.add('cm-visible');
    }
    function masquerBulle() { bulle.classList.remove('cm-visible'); }
    let dernierSurvol = null;
    function annoncerSurvol(id) {
      if (String(id) === String(dernierSurvol)) return;
      dernierSurvol = id;
      survole = id; dessinerPoints();
      if (opts.surSurvol) opts.surSurvol(id);
    }

    // ── Taille ───────────────────────────────────────────────────────
    function redimensionner() {
      const avant = { W, H };
      ajuster();
      if (avant.W && (avant.W !== W || avant.H !== H)) {
        // On garde le centre visé.
        T.x *= W / avant.W; T.y *= H / avant.H;
      }
      dessinerFond(); appliquer();
    }
    let ro = null;
    if (typeof ResizeObserver !== 'undefined') {
      let att = 0;
      ro = new ResizeObserver(() => { if (att) return; att = requestAnimationFrame(() => { att = 0; if (conteneur.isConnected) redimensionner(); }); });
      ro.observe(conteneur);
    }

    const api = {
      pret: null,
      points(l) { liste = (l || []).slice(); dessinerPoints(); },
      selection(id) { sel = id == null ? null : id; dessinerPoints(); },
      // Survol venu de la liste : le point s'allume, sans rappeler surSurvol.
      survol(id) { survole = id == null ? null : id; dernierSurvol = survole; dessinerPoints(); },
      // Cadre la vue sur un ensemble de points (zoom borné, animé).
      cadrer(l, duree) {
        const pts = (l || []).filter(p => p.lat != null && p.lon != null && !isNaN(p.lat) && !isNaN(p.lon)).map(p => base(+p.lon, +p.lat));
        if (!pts.length) { api.monde(); return; }
        const xs = pts.map(q => q[0]), ys = pts.map(q => q[1]);
        const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
        const k = Math.min(8, Math.max(1, Math.min(W / ((x1 - x0) + 80), H / ((y1 - y0) + 80))));
        centrerBase((x0 + x1) / 2, (y0 + y1) / 2, k, duree);
      },
      // Emprise visible en degrés [ouest, sud, est, nord].
      emprise() {
        const coins = [];
        for (let i = 0; i <= 4; i++) for (let j = 0; j <= 4; j++) coins.push(plan(W * i / 4, H * j / 4));
        const deg = coins.map(q => naturalEarthInverse(q[0], q[1]));
        const lat = deg.map(d => d[1]).filter(isFinite), lon = deg.map(d => d[0]).filter(isFinite);
        const b = v => Math.round(v * 100) / 100;
        return [b(Math.max(-180, Math.min(...lon))), b(Math.max(-90, Math.min(...lat))),
          b(Math.min(180, Math.max(...lon))), b(Math.min(90, Math.max(...lat)))];
      },
      centrer(lat, lon, kMin) {
        if (lat == null || lon == null) return;
        const b = base(+lon, +lat);
        centrerBase(b[0], b[1], Math.max(T.k, kMin || 4));
      },
      zoom(f) { zoomAutour(f, W / 2, H / 2); },
      monde() { aller({ k: 1, x: 0, y: 0 }); },
      vue() { return { k: T.k, x: T.x, y: T.y }; },
      detruire() { if (ro) ro.disconnect(); cancelAnimationFrame(anim); },
    };
    ajuster(); appliquer();
    api.pret = chargerFond().then(p => { pays = p; dessinerFond(); return api; })
      .catch(() => { conteneur.classList.add('cm-sans-fond'); return api; });
    return api;
  }

  window.MySifaCarteMonde = { creer, chargerFond, projeter: naturalEarth, inverser: naturalEarthInverse };
})();
