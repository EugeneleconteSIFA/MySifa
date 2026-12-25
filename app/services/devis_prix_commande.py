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
- à défaut (production pour le stock), le dernier prix vendu de l'article avant
  la production (« faible ») : il départage deux devis, il n'en valide aucun.

Seules les lignes vendues AU MILLE comptent. Un prix au carton ou à la bobine
demanderait le nombre d'étiquettes par unité, que RVGI ne donne pas ici.

Lecture seule, et jamais bloquant : sans miroir RVGI, tout rend « rien ».
"""

from __future__ import annotations

import re

# Unité de vente « au mille » dans RVGI (table fic_uv).
UNITE_MILLE = "11"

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
def _tarifs(erp) -> list[dict]:
    """Chaque prix au mille des commandes et des marchés, avec sa date."""
    lignes = []
    for origine, lig, ent in (("commande", "cde_ligne", "cde_entete"),
                              ("marché", "cdm_ligne", "cdm_entete")):
        try:
            rows = erp.execute(
                f"""SELECT l.numero, l.code1, l.code2, l.pun, substr(e.amjc,1,10) AS jour
                      FROM {lig} l JOIN {ent} e ON e.numero = l.numero AND e.corbeille = 0
                     WHERE l.corbeille = 0 AND TRIM(l.cuv) = ? AND l.pun > 0""",
                (UNITE_MILLE,)).fetchall()
        except Exception:
            continue
        for r in rows:
            art = _article_rvgi(r["code1"], r["code2"])
            if art:
                lignes.append({"origine": origine, "numero": str(r["numero"]), "article": art,
                               "prix": round(float(r["pun"]), 2), "jour": str(r["jour"] or "")})
    return lignes


def prix_des_dossiers(entrees: list[dict], tarifs: list[dict]) -> dict[int, dict]:
    """Le prix au mille vendu pour chaque dossier du planning.

    Rend `{id: {"prix": [...], "fort": bool, "source": str, "jour": "AAAA-MM-JJ"}}`,
    sans entrée quand on ne sait pas."""
    from app.services.rentabilite_reel import racines_commande

    par_piece: dict[tuple, list[dict]] = {}
    par_article: dict[tuple, list[dict]] = {}
    for t in tarifs:
        par_piece.setdefault((t["origine"], t["numero"], t["article"]), []).append(t)
        par_article.setdefault(t["article"], []).append(t)
    for v in par_article.values():
        v.sort(key=lambda t: t["jour"])

    out: dict[int, dict] = {}
    for e in entrees:
        art = article(e.get("ref_produit"))
        if not art:
            continue
        ref, num = e.get("reference"), e.get("numero_of")
        pieces = [("commande", n) for n in racines_commande({"numero_of": num, "reference": ref}, [])]
        pieces += [("marché", n) for n in marches(num, ref)]
        trouves = [t for o, n in pieces for t in par_piece.get((o, n, art), [])]
        if trouves:
            out[int(e["id"])] = {
                "prix": sorted({t["prix"] for t in trouves}), "fort": True,
                "source": "%s %s" % (trouves[0]["origine"], trouves[0]["numero"]),
                "jour": max(t["jour"] for t in trouves)}
            continue
        jour = str(e.get("planned_start") or e.get("planned_end") or "")[:10]
        avant = [t for t in par_article.get(art, []) if not jour or t["jour"] <= jour]
        if avant:
            d = avant[-1]
            out[int(e["id"])] = {"prix": [d["prix"]], "fort": False,
                                 "source": "%s %s" % (d["origine"], d["numero"]), "jour": d["jour"]}
    return out


def charger(entrees: list[dict]) -> dict[int, dict]:
    """`prix_des_dossiers` sur le miroir RVGI ; vide s'il est absent."""
    try:
        from app.services import erp_mirror
        if not erp_mirror.miroir_present():
            return {}
        with erp_mirror.get_erp_db() as erp:
            return prix_des_dossiers(entrees, _tarifs(erp))
    except Exception:
        return {}
