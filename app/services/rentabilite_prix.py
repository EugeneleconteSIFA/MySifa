"""Rentabilité — le prix du devis est-il celui que le client paie ?

POURQUOI. Stock 1153/0031 (27/12/2026) affichait 4 429 € de marge perdue sur
son devis. Le calcul était juste, le devis non : 9,92 €/mille (thermique pro)
pour des étiquettes facturées 5,29 toute l'année, prix exact d'un autre devis
(thermique éco, bonne laize). Le prix est l'indice le plus sûr d'un mauvais
rattachement, et rien ne le signalait.

Rien ici n'écrit en base : le devis se change dans la fenêtre du dossier.
"""
from __future__ import annotations

from typing import Optional

# Un prix à 1 % près est le même prix, arrondi.
MEME_PRIX = 0.01


def _eur(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


def comparer(prix_devis: list[float], prix_vendu: float) -> Optional[dict]:
    """`{devis, ecart_pct}` avec le palier du devis le plus proche du prix vendu."""
    utiles = [p for p in prix_devis if p and p > 0]
    if not utiles or not prix_vendu or prix_vendu <= 0:
        return None
    d = min(utiles, key=lambda p: abs(p - prix_vendu))
    return {"devis": round(d, 2), "ecart_pct": round((prix_vendu / d - 1.0) * 100.0, 1)}


def prix_du_devis(conn, devis) -> list[float]:
    """Tous les prix au mille du devis : ses paliers, et celui de ses calculs."""
    from app.services import devis_chiffrage
    from app.services.devis_paliers import paliers_du_devis
    out = [float(p["prix_mille"]) for p in paliers_du_devis(conn, int(devis["id"])) if p.get("prix_mille")]
    ch = devis_chiffrage.chiffrage_du_devis(conn, int(devis["id"]))
    pv = float(((ch or {}).get("valeurs") or {}).get("prix_vente") or 0)
    qte = float(devis["qte_etiquettes"] or 0)
    if pv > 0 and qte > 0:
        out.append(pv / qte * 1000.0)
    return out


def prix_vendu(entree, dossiers: list[str], fact: Optional[dict] = None, stock: Optional[dict] = None,
               vendu: Optional[dict] = None) -> Optional[dict]:
    """`{prix, source}` : le facturé d'abord, sinon la dernière facture de
    l'article (production pour le stock), sinon la commande."""
    if fact and fact.get("qte_ex"):
        au_mille = [l for l in fact["lignes"] if str(l.get("cuv") or "").strip() == "11"]
        montant = sum(float(l["htn"] or 0) for l in au_mille)
        if montant > 0:
            return {"prix": round(montant / fact["qte_ex"] * 1000.0, 2), "source": "facturé"}
    if stock:
        return {"prix": stock["prix_mille"], "source": "facturé pour le même article"}
    prix = (vendu or {}).get("prix") or []
    return {"prix": round(float(prix[0]), 2), "source": "commandé"} if len(prix) == 1 else None


def lire_prix_vendu(entree, dossiers: list[str]) -> Optional[dict]:
    """Le même, sans fiche : pour la fenêtre, avant qu'un devis soit validé."""
    from app.services import rentabilite_reel as reel
    from app.services.devis_prix_commande import marches
    racines = reel.racines_commande(entree, dossiers, plages=True)
    fact = reel.factures_rvgi(racines, entree["ref_produit"], [entree["reference"], entree["numero_of"]])
    stock = None
    if not racines and not marches(entree["reference"], entree["numero_of"]):
        stock = reel.prix_facture_article(entree["ref_produit"], str(entree["planned_end"] or entree["updated_at"] or ""))
    return prix_vendu(entree, dossiers, fact, stock, reel._commande(entree))


def autre_devis(conn, planning_entry_id: int, prix: float, actuel: Optional[int]) -> Optional[dict]:
    """Un devis au même format vendu à ce prix, None s'il n'y en a pas de crédible.

    Le classement est celui du moteur de rattachement. Un papier ou une colle
    contraires l'écartent ; le prix seul ne suffit pas : il faut aussi le client
    ou la laize."""
    from app.routers import rentabilite as rr
    from app.services import devis_prix_commande as dpc
    from app.services.devis_rapprochement import classer_pour_entree, meme_laize
    au_prix = {i for i, ps in dpc.prix_des_devis(conn).items()
               if i != actuel and any(abs(p / prix - 1.0) <= MEME_PRIX for p in ps)}
    au_prix -= rr._rejets(conn).get(int(planning_entry_id), set())
    e = conn.execute(rr._SQL_ENTREES_RAPPROCHEMENT + " WHERE e.id=?", (planning_entry_id,)).fetchone()
    if not au_prix or not e:
        return None
    rows = [dict(r) for r in conn.execute(f"SELECT {rr._COLONNES_DEVIS_RAPPROCHEMENT} FROM devis").fetchall()]
    e = dict(e)
    if not any(classer_pour_entree([d for d in rows if int(d["id"]) in au_prix], e, 1)):
        return None                                 # aucun au bon format : inutile d'aller plus loin
    rr._completer_rapprochement(conn, rows, [e])
    par_id = {int(d["id"]): d for d in rows}
    for c in classer_pour_entree([par_id[i] for i in au_prix if i in par_id], e, 20, rr._vocabulaire(conn)):
        d = par_id[c["devis_id"]]
        if c["contradiction"] or not (c["client_ok"] or meme_laize(d, e)):
            continue
        return {"id": c["devis_id"], "fichier": d.get("filename"), "client": d.get("client"),
                "date": d.get("date_devis"), "laize": d.get("laize"),
                "prix": min(d.get("prix_mille") or [prix], key=lambda p: abs(p - prix))}
    return None


def controle(conn, planning_entry_id: int, devis, vendu: Optional[dict], chercher: bool = True) -> Optional[dict]:
    """`{prix, source, devis, ecart_pct, alerte, message, autre}` ; None sans prix à comparer."""
    import config
    if devis is None or not vendu:
        return None
    c = comparer(prix_du_devis(conn, devis), vendu["prix"])
    if not c:
        return None
    res = {**vendu, **c, "alerte": abs(c["ecart_pct"]) > config.RENT_ECART_PRIX_DEVIS_PCT, "autre": None, "message": ""}
    if res["alerte"]:
        signe = "+" if c["ecart_pct"] > 0 else "−"
        res["message"] = (f"Le prix n'est pas celui du devis : {_eur(vendu['prix'])} €/mille {vendu['source']}, "
                          f"{_eur(c['devis'])} au devis ({signe}{abs(c['ecart_pct']):.0f} %). Vérifier que c'est le bon devis.")
        if chercher:
            res["autre"] = autre_devis(conn, planning_entry_id, vendu["prix"], int(devis["id"]))
    return res
