"""Produits finis dont la valorisation a l'air fausse.

Le cas d'origine (1027/0001, décembre 2026) : un produit vendu à la PALETTE
dans RVGI, tenu dans MyStock à l'ÉTIQUETTE. Une unité « étiquette » se
valorise au mille, et le prix d'une palette (1 240 €) appliqué à 135 000
étiquettes au mille compte la palette 167 000 €. Rien ne le signalait.

Le contrôle repart de la valorisation telle que l'écran la calcule
(`_pf_valo_query` de `app/routers/stock.py` : même prix, même stock) et ne
regarde que les produits EN STOCK. Trois motifs :

- **unité** : l'unité MySifa ne correspond pas à l'unité de vente de la
  dernière commande (à défaut facture) client RVGI, et le prix RVGI ne s'y
  convertit pas ;
- **écart de prix** : le prix retenu et le prix RVGI ramené à l'unité MySifa
  (`pf_prix_achat.prix_achat`, la conversion de l'écran) diffèrent de plus de
  `PF_VALO_ALERTE_RAPPORT` fois, dans un sens ou dans l'autre ;
- **sans prix** : du stock, aucun prix.

Lecture seule : rien n'est corrigé, le rapport dit où regarder. Le rapport
part par email toutes les deux semaines (`stock_taches`).
"""

from __future__ import annotations

import re
from html import escape
from typing import Any, Dict, List, Optional

from app.services import pf_prix_achat as ppa

MOTIFS = {
    "unite": "Unité différente de RVGI",
    "ecart": "Prix sans rapport avec RVGI",
    "unite_invalide": "Unité MySifa invalide",
    "sans_prix": "En stock sans prix",
}


def _vente_rvgi(reference: str) -> Optional[dict]:
    k = ppa.cle_reference(reference)
    return ppa.ventes_brutes().get(k) or ppa.factures_brutes().get(k)


def _unite_compatible(vente: dict, unite: str, par_mille: bool) -> bool:
    lib, cua, nombre = vente["ua_libelle"], vente["cua"], vente["ua_nombre"]
    if par_mille:
        # Étiquettes : RVGI au mille, au cent ou à l'unité.
        return nombre >= 100 or bool(ppa._UA_UNITE.search(lib)) or cua in ("U", "15")
    return ppa.meme_unite(lib, unite)


def _fmt(n: float, dec: int = 2) -> str:
    s = format(round(float(n or 0), dec), ",.%df" % dec).replace(",", " ").replace(".", ",")
    return s.replace(" ", " ")


def detecter(conn, rapport: Optional[float] = None) -> Dict[str, Any]:
    """{alertes: [...], sans_prix: [...], nb_en_stock}. Les alertes sont triées
    par écart de valorisation décroissant (à défaut, valorisation)."""
    from app.routers.stock import _get_taux_eur_usd, _pf_valo_query
    from config import PF_VALO_ALERTE_RAPPORT

    seuil = float(rapport or PF_VALO_ALERTE_RAPPORT)
    taux = _get_taux_eur_usd(conn)
    alertes: List[Dict[str, Any]] = []
    sans_prix: List[Dict[str, Any]] = []
    nb = 0
    for it in _pf_valo_query(conn):
        qte = float(it.get("quantite") or 0)
        if qte <= 0:
            continue
        nb += 1
        unite = str(it.get("unite") or "").strip()
        base = {
            "id": it["id"], "reference": it["reference"], "designation": it.get("designation") or "",
            "type": it.get("type_label"), "quantite": qte, "unite": unite,
            "prix": float(it.get("prix_unitaire_ht") or 0), "par_mille": bool(it.get("par_mille")),
            "valorisation": float(it.get("valorisation") or 0), "source_prix": it.get("source_prix") or "",
        }
        if not re.search(r"[A-Za-zÀ-ÿ]", unite):
            alertes.append(dict(base, motif="unite_invalide", unite_rvgi="", prix_rvgi=None,
                                valorisation_rvgi=None, detail="Unité « %s »" % unite))
            continue
        if not it.get("has_price"):
            sans_prix.append(base)
            continue
        vente = _vente_rvgi(it["reference"])
        if not vente:
            continue
        conv = ppa.prix_achat(vente, base["par_mille"], taux, unite, qte)
        prix_rvgi = conv["prix"] if conv else None
        divisor = 1000.0 if base["par_mille"] else 1.0
        valo_rvgi = round(qte * prix_rvgi / divisor, 2) if prix_rvgi else None
        info = dict(base, unite_rvgi=vente["ua_libelle"], prix_rvgi=prix_rvgi, valorisation_rvgi=valo_rvgi,
                    pun_rvgi=vente["pun"], piece_rvgi="%s n°%s du %s" % (vente.get("nature") or "Commande",
                                                                     vente.get("numero"), vente.get("date")))
        if not _unite_compatible(vente, unite, base["par_mille"]) and prix_rvgi is None:
            info.update(motif="unite", detail="RVGI vend en « %s », MyStock compte en « %s »" % (
                vente["ua_libelle"], unite))
            alertes.append(info)
        elif prix_rvgi and base["prix"] > 0:
            r = base["prix"] / prix_rvgi
            if r > seuil or r < 1.0 / seuil:
                info.update(motif="ecart", rapport=r,
                            detail="Prix retenu ×%s le prix RVGI" % _fmt(r, 1 if r >= 1 else 3))
                alertes.append(info)

    def poids(a):
        if a.get("valorisation_rvgi") is not None:
            return abs(a["valorisation"] - a["valorisation_rvgi"])
        return abs(a["valorisation"])

    alertes.sort(key=poids, reverse=True)
    sans_prix.sort(key=lambda a: a["quantite"], reverse=True)
    return {"alertes": alertes, "sans_prix": sans_prix, "nb_en_stock": nb, "rapport": seuil}


# ─── Email ───────────────────────────────────────────────────────────────────

_TD = "padding:6px 8px;border-bottom:1px solid #e2e8f0;vertical-align:top;font-size:13px"  # hex-ok (email)
_TH = "padding:6px 8px;border-bottom:2px solid #cbd5e1;text-align:left;font-size:12px;color:#475569"  # hex-ok (email)


def _qte(a: dict) -> str:
    u = a["unite"]
    base = u[:-1] if len(u) > 2 and u.lower().endswith("s") else u
    return "%s %s" % (_fmt(a["quantite"], 0), base + ("s" if a["quantite"] > 1 else ""))


def _prix(a: dict, prix: Optional[float]) -> str:
    if not prix:
        return "—"
    return "%s € / %s" % (_fmt(prix), "mille" if a["par_mille"] else (a["unite"] or "unité"))


def _prix_rvgi(a: dict) -> str:
    """Prix RVGI ramené à l'unité MyStock, à défaut tel que RVGI le donne."""
    if a.get("prix_rvgi"):
        return escape(_prix(a, a["prix_rvgi"]))
    if a.get("pun_rvgi"):
        return escape("%s € / %s" % (_fmt(a["pun_rvgi"]), a.get("unite_rvgi") or "?"))
    return "—"


def construire_email(res: Dict[str, Any], base_url: str) -> Dict[str, str]:
    alertes, sans_prix = res["alertes"], res["sans_prix"]
    nb = len(alertes)
    sujet = "MyStock — %d valorisation%s de produits finis à vérifier" % (nb, "s" if nb > 1 else "")
    lien = lambda a: '<a href="%s/stock?produit=%d">%s</a>' % (base_url, a["id"], escape(a["reference"]))  # noqa: E731
    h = ['<div style="font-family:Segoe UI,Arial,sans-serif;color:#0f172a">']  # hex-ok (email)
    h.append("<p>%d produit%s fini%s en stock sur %d dont la valorisation ne colle pas avec RVGI. "
             "Cause la plus fréquente : l'unité de vente a changé (étiquette au mille / palette, carton, "
             "bobine) sans que l'unité MyStock suive.</p>"
             % (nb, "s" if nb > 1 else "", "s" if nb > 1 else "", res["nb_en_stock"]))
    if alertes:
        h.append('<table style="border-collapse:collapse;width:100%"><tr>')
        for t in ("Référence", "Désignation", "Stock", "Motif", "Prix retenu", "Prix RVGI", "Valorisation",
                  "Selon RVGI"):
            h.append('<th style="%s">%s</th>' % (_TH, t))
        h.append("</tr>")
        for a in alertes:
            h.append("<tr>")
            cells = [
                lien(a),
                escape(a["designation"][:90]),
                escape(_qte(a)),
                "<b>%s</b><br><span style='color:#64748b'>%s</span>" % (  # hex-ok (email)
                    escape(MOTIFS[a["motif"]]), escape(a.get("detail") or "")),
                escape(_prix(a, a["prix"])) + "<br><span style='color:#64748b'>%s</span>" % escape(  # hex-ok (email)
                    a["source_prix"]),
                _prix_rvgi(a),
                "%s €" % _fmt(a["valorisation"]),
                ("%s €" % _fmt(a["valorisation_rvgi"])) if a.get("valorisation_rvgi") is not None else "—",
            ]
            for c in cells:
                h.append('<td style="%s">%s</td>' % (_TD, c))
            h.append("</tr>")
        h.append("</table>")
    if sans_prix:
        h.append("<p style='margin-top:18px'><b>%d produit%s en stock sans prix</b> (comptés à 0 €) :</p><p>%s%s</p>"
                 % (len(sans_prix), "s" if len(sans_prix) > 1 else "",
                    ", ".join("%s (%s)" % (lien(a), escape(_qte(a))) for a in sans_prix[:40]),
                    " …" if len(sans_prix) > 40 else ""))
    if not alertes and not sans_prix:
        h.append("<p>Aucune anomalie détectée.</p>")
    h.append("<p style='color:#64748b;font-size:12px;margin-top:18px'>Prix RVGI : dernière commande client, à défaut "  # hex-ok (email)
             "dernière facture, ramené à l'unité MyStock. Seuil d'écart : ×%s. Correction : fiche produit › "
             "unité de vente, ou MyStock › Valorisation › Produits finis.</p></div>" % _fmt(res["rapport"], 0))
    return {"sujet": sujet, "html": "".join(h)}
