/* MySifa — Rentabilité, mode Réel : où va le prix de vente, où passe le temps.
 *
 * Mêmes barres dans le tableau de bord (toute la période) et dans la fiche
 * d'un dossier. Calcul serveur : `app/services/rentabilite_repartition.py`.
 * Données : textContent partout, jamais innerHTML.
 * API : MySifaRentRepartition.dessiner({prix: [...], temps: [...]}, {seuil, devis}) → élément, ou null
 * `devis` : les mêmes lignes au devis ; chaque poste montre alors prévu et réel.
 */
(function () {
  'use strict';
  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = String(txt);
    return e;
  }
  function nb(v, dec) {
    return Number(v || 0).toLocaleString('fr-FR', {minimumFractionDigits: dec || 0, maximumFractionDigits: dec || 0});
  }
  function heures(h) {
    var m = Math.round(Number(h || 0) * 60), j = Math.floor(m / 60);
    return j ? nb(j) + ' h ' + String(m % 60).padStart(2, '0') : m + ' min';
  }
  function groupe(titre, lignes, dire, ton) {
    var g = el('div', 'rr-groupe');
    g.appendChild(el('div', 'rr-titre', titre));
    lignes.forEach(function (l) {
      var r = g.appendChild(el('div', 'rr-ligne rr-' + ton(l)));
      var nom = r.appendChild(el('span', 'rr-nom', l.libelle));
      if (l.estime) nom.appendChild(el('small', '', 'estimé'));
      // Chaque barre se lit sur 100 % : la longueur EST la part.
      var piste = r.appendChild(el('span', 'rr-piste'));
      piste.appendChild(el('i')).style.width = Math.max(l.pct > 0 ? 0.6 : 0, Math.min(100, l.pct)) + '%';
      r.appendChild(el('b', 'rr-pct', nb(l.pct, 1) + ' %'));
      r.appendChild(el('span', 'rr-val', dire(l.valeur)));
    });
    return g;
  }
  /* Prévu (gris) au-dessus du réel (couleur). Un coût ou un temps au-dessus
     du prévu est rouge ; pour la marge, c'est l'inverse. */
  function groupeCompare(titre, reel, devis, maxi, lire, dire, ecart) {
    var g = el('div', 'rr-groupe'), parCle = {};
    devis.forEach(function (l) { parCle[l.cle] = l; });
    var t = g.appendChild(el('div', 'rr-ligne rr-ligne-cmp rr-tete'));
    [titre, '', 'Prévu', 'Réel', 'Écart'].forEach(function (x, i) { t.appendChild(el('span', i > 1 ? 'rr-val' : 'rr-titre', x)); });
    reel.forEach(function (l) {
      var p = parCle[l.cle] || {valeur: 0, pct: 0}, a = lire(p), b = lire(l), e = ecart(a, b);
      if (!a && !b && l.cle !== 'marge') return;
      var bien = l.cle === 'marge' ? e.v >= 0 : e.v <= 0, ton = e.nul ? 'neutre' : bien ? 'ok' : 'bad';
      var r = g.appendChild(el('div', 'rr-ligne rr-ligne-cmp rr-' + ton));
      r.appendChild(el('span', 'rr-nom', l.libelle));
      var duo = r.appendChild(el('span', 'rr-duo'));
      [['rr-prevu', a], ['rr-piste', b]].forEach(function (x) {
        duo.appendChild(el('span', x[0])).appendChild(el('i')).style.width = Math.max(x[1] > 0 ? 0.6 : 0, Math.min(1, x[1] / maxi) * 100) + '%';
      });
      r.appendChild(el('span', 'rr-val', dire(a)));
      r.appendChild(el('b', 'rr-pct', dire(b)));
      r.appendChild(el('span', 'rr-ecart', e.dit));
    });
    return g;
  }
  function signe(v) { return v > 0 ? '+' : v < 0 ? '−' : ''; }
  function comparer(d, dv) {
    var w = el('div', 'rr');
    if ((d.prix || []).length && (dv.prix || []).length) {
      w.appendChild(groupeCompare('Part du prix de vente', d.prix, dv.prix, 100, function (l) { return l.pct; },
        function (v) { return nb(v, 1) + ' %'; }, function (a, b) {
          var e = Math.round((b - a) * 10) / 10;
          return {v: e, nul: !e, dit: e ? signe(e) + nb(Math.abs(e), 1) + ' pt' : '='};
        }));
    }
    if ((d.temps || []).length && (dv.temps || []).length) {
      var maxi = Math.max.apply(null, d.temps.concat(dv.temps).map(function (l) { return l.valeur; }).concat([0.01]));
      w.appendChild(groupeCompare('Temps machine', d.temps, dv.temps, maxi, function (l) { return l.valeur; }, heures, function (a, b) {
        var m = Math.round((b - a) * 60);
        return {v: m, nul: !m, dit: m ? signe(m) + heures(Math.abs(m) / 60) : '='};
      }));
    }
    return w.childNodes.length ? w : null;
  }
  function dessiner(d, o) {
    d = d || {}; o = o || {};
    if (o.devis) return comparer(d, o.devis);
    var prix = (d.prix || []).filter(function (l) { return l.valeur || l.cle === 'marge'; });
    var temps = d.temps || [];
    if (!prix.length && !temps.length) return null;
    var w = el('div', 'rr');
    if (prix.length) w.appendChild(groupe('Où va le prix de vente', prix, function (v) { return nb(v) + ' €'; }, function (l) {
      return l.cle !== 'marge' ? 'cout' : o.seuil != null && l.pct < o.seuil ? 'bad' : 'ok';
    }));
    if (temps.length) w.appendChild(groupe('Où passe le temps machine', temps, heures, function (l) {
      return l.cle === 'production' ? 'ok' : l.cle === 'arrets' ? 'arret' : 'cout';
    }));
    return w;
  }
  window.MySifaRentRepartition = {dessiner: dessiner, heures: heures};
})();
