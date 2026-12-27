/* MySifa — Rentabilité › Devis à revoir.
 *
 * Les rattachements validés (à la main ou d'office) dont le prix vendu n'est
 * pas celui du devis. Deux gestes : prendre le devis au bon prix, ou dire que
 * le devis actuel est le bon. Calcul serveur (`rentabilite_prix.a_revoir`).
 *
 * Données : textContent partout, jamais innerHTML.
 * API : MySifaRentRevoir.monter(conteneur, {filtre, surFiltre(cle), ouvrir(id),
 *       prendre(id, devisId), confirmer(id, prix), annuler(id), surNombre(n)})
 */
(function () {
  'use strict';

  var FILTRES = [['tous', 'À revoir'], ['trouve', 'Bon devis trouvé'], ['chercher', 'À chercher'], ['confirmes', 'Confirmés']];
  // Gardé le temps de la page : MyProd reconstruit l'onglet à chaque rendu.
  var cache = null, enCours = null;

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = String(txt);
    return e;
  }
  function eur(v) {
    return Number(v).toLocaleString('fr-FR', {minimumFractionDigits: 2, maximumFractionDigits: 2}) + ' €';
  }
  function jour(d) { return String(d || '').slice(0, 10).split('-').reverse().join('/'); }
  function nom(f) { return String(f || '').replace(/\.xlsx?$/i, ''); }
  function garder(l, cle) {
    if (cle === 'confirmes') return l.confirme;
    if (l.confirme) return false;
    return cle === 'trouve' ? !!l.autre : cle === 'chercher' ? !l.autre : true;
  }
  function charger() {
    if (!enCours) {
      enCours = window.__prodCore.api('/api/rentabilite/devis-a-revoir')
        .then(function (d) { cache = d; enCours = null; return d; },
              function (e) { enCours = null; throw e; });
    }
    return enCours;
  }

  function devis(titre, d, prix, cls) {
    var b = el('div', 'rv-devis ' + (cls || ''));
    var tete = b.appendChild(el('div', 'rv-devis-tete'));
    tete.appendChild(el('span', '', titre));
    if (prix != null) tete.appendChild(el('b', '', eur(prix) + ' /mille'));
    if (d) b.appendChild(el('div', 'rv-devis-nom', [nom(d.fichier), d.client, jour(d.date)].filter(Boolean).join(' · ')));
    return b;
  }

  function carte(l, o) {
    var c = el('article', 'rv-carte');
    var tete = c.appendChild(el('div', 'rv-tete'));
    var qui = tete.appendChild(el('button', 'rv-qui'));
    qui.type = 'button';
    qui.title = 'Ouvrir le dossier';
    qui.addEventListener('click', function () { o.ouvrir(l.planning_entry_id); });
    qui.appendChild(el('b', '', l.client || '(client non renseigné)'));
    qui.appendChild(el('span', '', [l.reference, l.machine, jour(l.date)].filter(Boolean).join(' · ')));
    var prix = tete.appendChild(el('div', 'rv-prix'));
    prix.appendChild(el('b', '', eur(l.prix) + ' /mille ' + l.source));
    prix.appendChild(el('span', 'rv-ecart', (l.ecart_pct > 0 ? '+' : '−') + Math.abs(Math.round(l.ecart_pct)) + ' % par rapport au devis'));

    var choix = c.appendChild(el('div', 'rv-choix'));
    var actuel = choix.appendChild(devis(l.automatique ? 'Devis actuel, validé automatiquement' : 'Devis actuel', l.devis_actuel, l.devis));
    var geste = function (hote, cls, texte, agir) {
      var b = hote.appendChild(el('button', cls, texte));
      b.type = 'button';
      b.addEventListener('click', function () {
        b.disabled = true;
        Promise.resolve(agir()).catch(function () { b.disabled = false; });
      });
    };
    if (l.confirme) {
      geste(actuel, 'btn-sec', 'Remettre à revoir', function () { return o.annuler(l.planning_entry_id); });
      return c;
    }
    geste(actuel, 'btn-sec', 'C\'est le bon devis', function () { return o.confirmer(l.planning_entry_id, l.prix); });
    if (l.autre) {
      var a = choix.appendChild(devis('Devis au bon prix', l.autre, l.autre.prix, 'is-trouve'));
      geste(a, 'btn-sm', 'Prendre ce devis', function () { return o.prendre(l.planning_entry_id, l.autre.id); });
    } else {
      var v = choix.appendChild(devis('Aucun devis au même format et à ce prix', null, null, 'is-vide'));
      geste(v, 'btn-sec', 'Chercher un devis', function () { return o.ouvrir(l.planning_entry_id); });
    }
    return c;
  }

  function dessiner(zone, d, o) {
    zone.textContent = '';
    var filtre = FILTRES.some(function (f) { return f[0] === o.filtre; }) ? o.filtre : 'tous';
    zone.appendChild(el('p', 'rv-intro', 'Dossiers rattachés à un devis validé, mais vendus à plus de ' + d.seuil_pct
      + ' % d\'écart de son prix. Tant qu\'ils sont ici, leur résultat réel est calculé, sans comparaison au devis.'));
    var barre = zone.appendChild(el('div', 'rt-filtres rv-filtres'));
    FILTRES.forEach(function (f) {
      var n = d.lignes.filter(function (l) { return garder(l, f[0]); }).length;
      var b = barre.appendChild(el('button', 'rt-chip', f[1] + ' (' + n + ')'));
      b.type = 'button';
      b.setAttribute('aria-pressed', String(f[0] === filtre));
      b.addEventListener('click', function () { o.surFiltre(f[0]); });
    });
    var ls = d.lignes.filter(function (l) { return garder(l, filtre); });
    ls.forEach(function (l) { zone.appendChild(carte(l, o)); });
    if (!ls.length) {
      zone.appendChild(el('div', 'rv-rien', filtre === 'tous' ? 'Tous les prix comparables correspondent à leur devis.' : 'Aucun dossier dans ce filtre.'));
    }
    if (d.sans_prix) {
      zone.appendChild(el('p', 'rv-intro', d.sans_prix + ' autre' + (d.sans_prix > 1 ? 's rattachements validés n\'ont' : ' rattachement validé n\'a')
        + ' pas de prix à comparer (commande ou devis sans prix au mille lisible).'));
    }
  }

  function monter(zone, o) {
    if (cache) { dessiner(zone, cache, o); return; }
    zone.appendChild(el('div', 'rf-attente', 'Comparaison des prix…'));
    charger().then(function (d) {
      if (o.surNombre) o.surNombre(d.a_revoir);
      if (zone.isConnected) dessiner(zone, d, o);
    }).catch(function () {
      if (!zone.isConnected) return;
      zone.textContent = '';
      zone.appendChild(el('div', 'rf-vide', 'Comparaison indisponible — recharger la page pour réessayer.'));
    });
  }

  window.MySifaRentRevoir = {monter: monter, dessiner: dessiner, oublier: function () { cache = null; }};
})();
