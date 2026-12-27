/* MySifa — Rentabilité, mode Réel : où va le prix de vente, où passe le temps.
 *
 * Mêmes barres dans le tableau de bord (toute la période) et dans la fiche
 * d'un dossier. Calcul serveur : `app/services/rentabilite_repartition.py`.
 * Données : textContent partout, jamais innerHTML.
 * API : MySifaRentRepartition.dessiner({prix: [...], temps: [...]}, {seuil}) → élément, ou null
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
  function dessiner(d, o) {
    d = d || {}; o = o || {};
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
