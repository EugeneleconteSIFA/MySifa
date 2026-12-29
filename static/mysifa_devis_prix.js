/* MySifa — choisir un devis dont le prix n'est pas le prix vendu.
 *
 * Le 23/11/2026, quatre dossiers SNV ont reçu à la main un devis à 9,92 €/mille
 * pour des étiquettes facturées 5,29 ou 6,29 : rien ne le disait au moment du
 * choix. Partagé par MyProd › Rentabilité et le Planning.
 *
 * MySifaDevisPrix.verifier({entryId, devisId, api}) → Promise
 *   {devisId, prix}  le devis à enregistrer ; `prix` : écart vu et accepté,
 *                    à confirmer avec le rattachement (sinon null)
 *   null             annulé, rien à enregistrer
 *
 * Calcul serveur (`rentabilite_prix.controle`). Une lecture impossible laisse
 * passer : l'alerte aide, elle ne bloque pas. Étape d'un geste en cours, donc
 * hors adresse (url-etat.md). textContent partout, jamais innerHTML.
 */
(function () {
  'use strict';

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = String(txt);
    return e;
  }
  function eur(v) {
    return Number(v).toLocaleString('fr-FR', {minimumFractionDigits: 2, maximumFractionDigits: 2}) + ' €';
  }
  function nom(f) { return String(f || '').replace(/\.xlsx?$/i, ''); }
  function jour(d) { return String(d || '').slice(0, 10).split('-').reverse().join('/'); }

  function carte(titre, prix, texte, cls) {
    var c = el('div', 'dpx-carte ' + (cls || ''));
    var t = c.appendChild(el('div', 'dpx-tete'));
    t.appendChild(el('span', '', titre));
    t.appendChild(el('b', '', eur(prix) + ' /mille'));
    if (texte) c.appendChild(el('div', 'dpx-nom', texte));
    return c;
  }

  function demander(devisId, p, fichier) {
    return new Promise(function (fin) {
      var avant = document.activeElement;
      var voile = el('div', 'dpx-voile'), b = voile.appendChild(el('div', 'dpx-boite'));
      b.setAttribute('role', 'alertdialog');
      b.setAttribute('aria-modal', 'true');
      b.setAttribute('aria-labelledby', 'dpx-titre');
      var titre = b.appendChild(el('div', 'dpx-titre', 'Ce devis n\'est pas au prix vendu'));
      titre.id = 'dpx-titre';
      var e = Math.round(Math.abs(p.ecart_pct));
      b.appendChild(el('div', 'dpx-texte', eur(p.prix) + ' /mille ' + p.source + ', soit ' + e + '\u00a0% '
        + (p.ecart_pct > 0 ? 'de plus' : 'de moins') + ' que le devis choisi.'));
      b.appendChild(carte('Devis choisi', p.devis, nom(fichier), 'is-choisi'));
      var a = p.autre;
      if (a) b.appendChild(carte('Devis au bon prix', a.prix, [nom(a.fichier), a.client, jour(a.date)].filter(Boolean).join(' · '), 'is-bon'));

      function clore(r) {
        window.removeEventListener('keydown', touche, true);
        voile.remove();
        if (avant && avant.isConnected && avant.focus) avant.focus();
        fin(r);
      }
      var pied = b.appendChild(el('div', 'dpx-pied'));
      function bouton(txt, cls, r) {
        var x = pied.appendChild(el('button', 'dpx-btn ' + cls, txt));
        x.type = 'button';
        x.addEventListener('click', function () { clore(r); });
        return x;
      }
      var annuler = bouton('Annuler', '', null);
      bouton('Garder ce devis', '', {devisId: devisId, prix: p.prix});
      var bon = a ? bouton('Prendre le devis au bon prix', 'is-plein', {devisId: Number(a.id), prix: null}) : null;

      // Sur window et en capture : passe avant l'Échap et les flèches de la
      // fenêtre du dessous, déjà posés sur document.
      function touche(ev) {
        if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); clore(null); return; }
        if (ev.key === 'Tab') {
          var bs = [].slice.call(pied.children), i = bs.indexOf(document.activeElement);
          ev.preventDefault();
          bs[(i + (ev.shiftKey ? -1 : 1) + bs.length) % bs.length].focus();
        }
        if (ev.key !== 'Enter' && ev.key !== ' ') ev.stopPropagation();
      }
      window.addEventListener('keydown', touche, true);
      voile.addEventListener('click', function (ev) { ev.stopPropagation(); if (ev.target === voile) clore(null); });
      document.body.appendChild(voile);
      (bon || annuler).focus();
    });
  }

  function verifier(o) {
    var id = Number(o.devisId) || null;
    if (!id) return Promise.resolve({devisId: null, prix: null});
    return o.api('/api/rentabilite/planning/' + Number(o.entryId) + '/caracteristiques?devis_id=' + id)
      .catch(function () { return null; })
      .then(function (r) {
        var p = r && r.prix;
        return p && p.alerte ? demander(id, p, r.devis_fichier) : {devisId: id, prix: null};
      });
  }

  window.MySifaDevisPrix = {verifier: verifier};
})();
