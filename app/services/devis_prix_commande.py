"""
Prix de vente au mille : celui du devis, celui de la commande RVGI.

POURQUOI CE MODULE EXISTE. Quand un client accepte un devis, le prix au mille
du devis devient celui de la commande. C'est l'indice le plus net pour savoir
QUEL devis une commande a suivi : quatre versions d'un même devis ont le même
format, le même client et le même papier, mais rarement le même prix. Le
rapprochement (`devis_rapprochement`) s'en sert depuis le 25/12/2026.

LE PRIX SEUL NE PROUVE RIEN : des devis de clients différents affichent parfois
le même. Il ne compte qu'ajouté au format et au client.

DEUX SOURCES, DANS CET ORDRE :
- la commande ou le marché que porte la référence du dossier, sur l'article du
  dossier (« fort ») ;
- à défaut, un prix « faible », qui départage deux devis sans en valider aucun à
  lui seul : le prix FACTURÉ, celui-là même que lit « Devis à revoir »
  (`rentabilite_prix.lire_prix_vendu`), sinon la dernière commande de l'article.
  Sans lui, Stock 1153/0027 et 0030 recevaient un devis à 5,29 € quand
  l'article est facturé 6,29 (29/12/2026).

Une ligne vendue À LA BOBINE se ramène au mille quand sa désignation donne le
nombre d'étiquettes (« B250/Etiquette … », 0,899 € → 3,596 € le mille). Sur 17
dossiers vendus ainsi et déjà rattachés, 14 retombent sur un prix de leur devis
(25/12/2026). Sans ce nombre, ou au carton, la ligne est ignorée.

LA QUANTITÉ vient des mêmes lignes, en étiquettes : celle de l'article du
dossier, et celle de toute la commande, car un devis chiffre souvent plusieurs
références d'un coup (sept couleurs Okaidi, un seul devis). Sur 86 dossiers
rattachés à la main, 46 ont la quantité du devis à 2 % près, contre 34 devis
d'autres clients sur 1 324 au même format (25/12/2026).

Lecture seule, et jamais bloquant : sans miroir RVGI, tout rend « rien ».
"""

from __future__ import annotations

import re
from datetime import date

# Unité de vente « au mille » dans RVGI (table fic_uv).
UNITE_MILLE = "11"

# Bobine et rouleau (« fic_uv »). « B250/ », « B/2000 », « B20.000/ » ; « C/12 000 »
# est un carton, et une désignation sans nombre ne se convertit pas.
UNITES_BOBINE = ("5", "14")
RE_BOBINE = re.compile(r"^\s*B\s*/?\s*(\d{1,3}(?:\.\d{3})+|\d{2,6})(?!\d)", re.IGNORECASE)

# Deux prix au mille se valent à l'arrondi du centime près.
TOLERANCE_PRIX = 0.0051

RE_ARTICLE = re.compile(r"^\s*(\d+)\s*[/-]\s*(\d+)")
# « Marché 798 - L1 », « M760 + Stock », « M. 784 + M. 795 », « M.718/3 box ».
RE_MARCHE = re.compile(r"\bm(?:arch[ée]s?)?\s*\.?\s*(?:n°\s*)?(\d{3,4})(?!\d)", re.IGNORECASE)


def article(ref_produit) -> tuple[str, str] | None:
    """« 1153/0005 - box de 510 000 » → (« 1153 », « 5 »).

    Le conditionnement écrit derrière la référence ne change pas l'article.
    Les zéros de tête sont retirés : RVGI et le planning ne les écrivent pas
    toujours pareil."""
    m = RE_ARTICLE.match(str(ref_produit or ""))
    return (m.group(1).lstrip("0") or "0", m.group(2).lstrip("0") or "0") if m else None


def _article_rvgi(code1, code2) -> tuple[str, str] | None:
    return article(f"{str(code1 or '').strip()}/{str(code2 or '').strip()}")


def etiquettes_par_bobine(designation) -> int | None:
    m = RE_BOBINE.match(str(designation or ""))
    return int(m.group(1).replace(".", "")) or None if m else None


def marches(*textes) -> list[str]:
    vus: list[str] = []
    for t in textes:
        for m in RE_MARCHE.finditer(str(t or "")):
            if m.group(1) not in vus:
                vus.append(m.group(1))
    return vus


def prix_egaux(a, b) -> bool:
    return abs(float(a) - float(b)) <= TOLERANCE_PRIX


# ── Côté devis ────────────────────────────────────────────────────
def prix_des_devis(conn) -> dict[int, list[float]]:
    """Tous les prix au mille lus dans chaque devis, paliers compris."""
    out: dict[int, list[float]] = {}
    try:
        rows = conn.execute(
            "SELECT devis_id, valeur_nombre FROM devis_indicateurs "
            "WHERE libelle LIKE 'Prix au mille%' AND valeur_nombre > 0").fetchall()
    except Exception:
        return out
    for r in rows:
        out.setdefault(int(r[0]), []).append(round(float(r[1]), 2))
    return {k: sorted(set(v)) for k, v in out.items()}


# ── Côté RVGI ─────────────────────────────────────────────────────
def prix_au_mille(pun, cuv, designation) -> dict | None:
    """{"prix": …} et, quand il vient d'une bobine, {"bobine": « 0,899 € les 250 »}."""
    pun = float(pun or 0)
    if str(cuv or "").strip() == UNITE_MILLE:
        return {"prix": round(pun, 2)}
    n = etiquettes_par_bobine(designation)
    if not n or str(cuv or "").strip() not in UNITES_BOBINE:
        return None
    return {"prix": round(pun / n * 1000.0, 4),
            "bobine": "%s € les %d" % (("%g" % pun).replace(".", ","), n)}


def quantite_etiquettes(qte, cuv, designation) -> float | None:
    """La quantité d'une ligne RVGI, en étiquettes. None si l'unité ne le permet pas."""
    q, uv = float(qte or 0), str(cuv or "").strip()
    if q <= 0:
        return None
    if uv == UNITE_MILLE:
        return q
    n = etiquettes_par_bobine(designation) if uv in UNITES_BOBINE else None
    return q * n if n else None


def _tarifs(erp, numeros: list[str] | None = None) -> list[dict]:
    """Chaque ligne d'article des commandes et des marchés : prix au mille, quantité.

    Une ligne vendue autrement (carton, planche) sort sans « prix » : elle ne
    sert qu'à savoir que la quantité totale de sa commande est inconnue."""
    lignes = []
    numeros = [int(n) for n in numeros] if numeros is not None else None
    if numeros == []:
        return lignes
    filtre = " AND l.numero IN (%s)" % ",".join("?" * len(numeros)) if numeros else ""
    for origine, lig, ent in (("commande", "cde_ligne", "cde_entete"),
                              ("marché", "cdm_ligne", "cdm_entete")):
        try:
            rows = erp.execute(
                f"""SELECT l.numero, l.code1, l.code2, l.pun, l.des1, TRIM(l.cuv) AS cuv,
                           l.qte, substr(e.amjc,1,10) AS jour
                      FROM {lig} l JOIN {ent} e ON e.numero = l.numero AND e.corbeille = 0
                     WHERE l.corbeille = 0{filtre}""", numeros or []).fetchall()
        except Exception:
            continue
        for r in rows:
            art = _article_rvgi(r["code1"], r["code2"])
            if not art:
                continue                    # frais, transport, texte libre
            tarif = prix_au_mille(r["pun"], r["cuv"], r["des1"]) if float(r["pun"] or 0) > 0 else None
            lignes.append({"origine": origine, "numero": str(r["numero"]), "article": art,
                           "jour": str(r["jour"] or ""),
                           "qte": quantite_etiquettes(r["qte"], r["cuv"], r["des1"]),
                           "ex_rouleau": etiquettes_par_bobine(r["des1"]), **(tarif or {})})
    return lignes


def _pieces(entree: dict) -> list[tuple[str, str]]:
    """Les commandes et les marchés que cite un dossier."""
    from app.services.rentabilite_reel import racines_commande
    ref, num = entree.get("reference"), entree.get("numero_of")
    return ([("commande", n) for n in racines_commande({"numero_of": num, "reference": ref}, [])]
            + [("marché", n) for n in marches(num, ref)])


def _quantites(trouves: list[dict], pieces: list[dict]) -> dict:
    """{"article", "commande", "articles"} en étiquettes ; None = inconnu.

    Une seule ligne sans quantité lisible, et le total est inconnu plutôt que
    trop petit."""
    somme = lambda ls: sum(t["qte"] for t in ls) if ls and all(t.get("qte") for t in ls) else None
    return {"article": somme(trouves), "commande": somme(pieces),
            "articles": len({t["article"] for t in pieces})}


def prix_des_dossiers(entrees: list[dict], tarifs: list[dict]) -> dict[int, dict]:
    """Le prix au mille vendu pour chaque dossier du planning.

    Rend `{id: {"prix": [...], "fort": bool, "source": str, "jour": "AAAA-MM-JJ"}}`,
    sans entrée quand on ne sait pas."""
    par_piece: dict[tuple, list[dict]] = {}
    par_article: dict[tuple, list[dict]] = {}
    par_numero: dict[tuple, list[dict]] = {}
    for t in tarifs:
        par_numero.setdefault((t["origine"], t["numero"]), []).append(t)
        if t.get("prix") is None:
            continue
        par_piece.setdefault((t["origine"], t["numero"], t["article"]), []).append(t)
        par_article.setdefault(t["article"], []).append(t)
    for v in par_article.values():
        v.sort(key=lambda t: t["jour"])

    out: dict[int, dict] = {}
    for e in entrees:
        art = article(e.get("ref_produit"))
        if not art:
            continue
        pieces = _pieces(e)
        trouves = [t for o, n in pieces for t in par_piece.get((o, n, art), [])]
        if trouves:
            out[int(e["id"])] = {
                "prix": sorted({t["prix"] for t in trouves}), "fort": True,
                "source": "%s %s" % (trouves[0]["origine"], trouves[0]["numero"]),
                "bobine": {t["prix"]: t["bobine"] for t in trouves if t.get("bobine")},
                "jour": max(t["jour"] for t in trouves),
                "quantites": _quantites([t for p in pieces for t in par_numero.get(p, []) if t["article"] == art],
                                        [t for p in pieces for t in par_numero.get(p, [])])}
            continue
        jour = str(e.get("planned_start") or e.get("planned_end") or "")[:10]
        avant = [t for t in par_article.get(art, []) if not jour or t["jour"] <= jour]
        if avant:
            d = avant[-1]
            out[int(e["id"])] = {"prix": [d["prix"]], "fort": False,
                                 "bobine": {d["prix"]: d["bobine"]} if d.get("bobine") else {},
                                 "source": "%s %s" % (d["origine"], d["numero"]), "jour": d["jour"]}
    return out


def _factures(erp) -> list[dict]:
    """Le prix au mille de chaque article, facture par facture et commande par commande."""
    try:
        rows = erp.execute(
            """SELECT l.numero, l.livno, l.code1, l.code2, substr(e.amjf,1,10) AS jour,
                      SUM(l.htn) AS ht, SUM(l.qte) AS qte
                 FROM vte_ligne l JOIN vte_entete e ON e.numero = l.numero AND e.corbeille = 0
                WHERE l.corbeille = 0 AND TRIM(l.cuv) = ? AND l.htn > 0 AND l.qte > 0
                GROUP BY l.numero, l.livno, l.code1, l.code2""", (UNITE_MILLE,)).fetchall()
    except Exception:
        return []
    return [{"facture": int(r["numero"]), "commande": str(r["livno"] or "").strip(), "article": art,
             "jour": str(r["jour"] or ""), "ht": float(r["ht"]), "qte": float(r["qte"])}
            for r in rows if (art := _article_rvgi(r["code1"], r["code2"]))]


def prix_factures(entrees: list[dict], factures: list[dict]) -> dict[int, dict]:
    """Le prix facturé de chaque dossier : sa commande d'abord ; pour une production
    de stock, la facture de l'article la plus proche, avant ou après."""
    from app.services.rentabilite_reel import PRIX_STOCK_JOURS_MAX, racines_commande
    par_article: dict[tuple, list[dict]] = {}
    par_commande: dict[str, list[dict]] = {}
    for f in factures:
        par_article.setdefault(f["article"], []).append(f)
        par_commande.setdefault(f["commande"], []).append(f)
    out: dict[int, dict] = {}
    for e in entrees:
        art = article(e.get("ref_produit"))
        connues = par_article.get(art) or []
        ref, num = e.get("reference"), e.get("numero_of")
        racines = racines_commande({"numero_of": num, "reference": ref}, [], plages=True)
        if racines:
            retenues, dit = [f for r in racines for f in par_commande.get(r, [])
                             if not art or f["article"] == art], "facturé sur la commande"
            if len({f["article"] for f in retenues}) > 1:
                continue                    # dossier sans article : on ne sait pas lequel
        elif not connues or marches(num, ref):
            continue
        else:
            try:
                jour = date.fromisoformat(str(e.get("planned_end") or e.get("updated_at") or "")[:10])
                ecarts = [(abs((date.fromisoformat(f["jour"]) - jour).days), -f["facture"]) for f in connues]
            except ValueError:
                continue
            proche = min(ecarts)
            if proche[0] > PRIX_STOCK_JOURS_MAX:
                continue
            retenues, dit = [f for f in connues if f["facture"] == -proche[1]], "facturé pour le même article"
        qte = sum(f["qte"] for f in retenues)
        if qte > 0:
            out[int(e["id"])] = {
                "prix": [round(sum(f["ht"] for f in retenues) / qte * 1000.0, 2)], "fort": False, "facture": True, "bobine": {},
                "source": "facture %s" % retenues[-1]["facture"], "dit": dit,
                "jour": max(f["jour"] for f in retenues)}
    return out


def commande_du_dossier(entree: dict) -> dict:
    """Ce que RVGI sait d'un dossier dont l'OF n'est pas encore lié.

    {"source": « commande 9933168 », "quantites": {...}, "prix": [15.07], "ex_rouleau": 250} ;
    vide si rien n'est trouvé. Ne lit que les pièces citées par le dossier."""
    art, pieces = article(entree.get("ref_produit")), _pieces(entree)
    if not art or not pieces:
        return {}
    try:
        from app.services import erp_mirror
        if not erp_mirror.miroir_present():
            return {}
        with erp_mirror.get_erp_db() as erp:
            lignes = [t for t in _tarifs(erp, [n for _, n in pieces])
                      if (t["origine"], t["numero"]) in pieces]
    except Exception:
        return {}
    trouves = [t for t in lignes if t["article"] == art]
    if not trouves:
        return {}
    rouleaux = {t["ex_rouleau"] for t in trouves}
    return {"source": "%s %s" % (trouves[0]["origine"], trouves[0]["numero"]),
            "quantites": _quantites(trouves, lignes),
            "prix": sorted({t["prix"] for t in trouves if t.get("prix")}),
            "ex_rouleau": rouleaux.pop() if len(rouleaux) == 1 else None}


def charger(entrees: list[dict]) -> dict[int, dict]:
    """Le prix vendu de chaque dossier, lu dans le miroir RVGI ; vide s'il est absent."""
    try:
        from app.services import erp_mirror
        if not erp_mirror.miroir_present():
            return {}
        with erp_mirror.get_erp_db() as erp:
            vendus = prix_des_dossiers(entrees, _tarifs(erp))
            sans = [e for e in entrees if not (vendus.get(int(e["id"])) or {}).get("fort")]
            return {**vendus, **prix_factures(sans, _factures(erp))}
    except Exception:
        return {}
