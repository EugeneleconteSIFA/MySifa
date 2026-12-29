"""
SIFA — Ce qu'il faut vérifier AVANT de calculer une marge.

POURQUOI CE MODULE EXISTE. Le dossier Evergreen 9931996 (25/12/2026) affichait
13,4 % de marge pour 44 % réels. Le calcul était juste, ses entrées fausses :

1. LES LIGNES DE COMMANDE. « 9931996 LIGNE 2-3-4 » recevait la facture de la
   ligne 1, produite avant, et passait « complet » alors que les lignes 3 et 4
   n'étaient pas facturées. RVGI écrit la ligne de commande sur chaque facture
   (`livlg`) : on s'en sert. Même chose pour une ligne facturée en partie :
   9933024 affichait −39,7 %, 256 500 ex facturés contre les coûts de 608 000.
2. LES QUANTITÉS SAISIES EN CUMUL. La dernière fin de production portait le
   total du dossier (2 262 400 ex pour 17 775 m) ; additionnée aux précédentes,
   elle donnait 3 692 800 ex pour 2 256 000 commandés.
3. LE PALIER DE PRIX. Le devis chiffrait 200 000 ex à 18,83 €/mille et 3 000 000
   à 15,07 ; le premier servait de référence pour une commande passée au second.

Rien ici n'écrit en base : une saisie fausse se corrige dans MyProd, un palier
se confirme dans le Pilotage. Dans le doute, chaque fonction laisse le calcul
tel qu'il était.
"""
from __future__ import annotations

import math
import re
from typing import Optional

from app.services.erp_tdb import POS_PARTIELLE

# ── 1. Lignes de commande ─────────────────────────────────────────
# « - L1 », « /L1 », « ligne 2 », « LIGNE 2-3-4 », « -L3&L4- ». Un nombre de
# plus de deux chiffres n'est pas une ligne : « L2 + 9932662 » en cite une.
LIGNES_RE = re.compile(
    r"\bl(?:ignes?)?\.?\s*(\d{1,2}(?!\d)(?:\s*(?:-|,|/|\+|&|et|à|a)\s*(?:l(?:ignes?)?\.?\s*)?\d{1,2}(?!\d))*)",
    re.IGNORECASE)


def lignes_citees(*textes) -> set[int]:
    """Les numéros de ligne écrits dans une référence. « L1 à L3 » → {1, 2, 3}."""
    out: set[int] = set()
    for txt in textes:
        for m in LIGNES_RE.finditer(str(txt or "")):
            nombres = [int(n) for n in re.findall(r"\d+", m.group(1))]
            if len(nombres) == 2 and re.search(r"\d\s*(?:à|a)\s*", m.group(1), re.IGNORECASE):
                nombres = list(range(min(nombres), max(nombres) + 1))
            out.update(nombres)
    return out


def lignes_du_dossier(racines: list[str], textes: list[str], commandees: list[dict]) -> Optional[set[int]]:
    """Les lignes de commande que ce dossier produit, ou None s'il les couvre toutes.

    `commandees` : lignes RVGI de l'article du dossier, `{ligne, qte}`. Le numéro
    écrit au planning ne suit pas toujours celui de RVGI (9932170 : L1 au
    planning, ligne 2 dans l'ERP). Il ne sert donc que s'il désigne, parmi
    PLUSIEURS lignes du même article, des lignes qui existent toutes."""
    connues = {int(c["ligne"]) for c in commandees}
    citees = lignes_citees(*textes)
    if len(racines) != 1 or len(connues) < 2 or not citees or not citees < connues:
        return None
    return citees


# `cde_ligne.lpos` de RVGI : 0 = rien de livré, 1 = livrée en partie, 2 = soldée.
# Une ligne soldée à 91 % est finie ; seul RVGI sait la distinguer d'une
# première livraison (relevé du 28/12/2026 sur 1 881 lignes).


def lignes_a_facturer(commandees: list[dict], facturees: list[dict], retenues: Optional[set[int]]) -> list[dict]:
    """Les lignes de la commande qui attendent encore une facture, avec `facture`,
    la quantité déjà facturée : 0 pour une ligne jamais facturée, 256 500 pour
    9933024 (600 000 ex commandés, une seule ligne, première livraison).

    Une ligne à prix zéro n'en aura jamais : 9931353 porte deux relances
    gratuites après une non-conformité."""
    payees: dict[tuple, float] = {}
    for f in facturees:
        if f.get("livlg"):
            cle = (str(f.get("livno") or ""), int(f["livlg"]))
            payees[cle] = payees.get(cle, 0.0) + float(f.get("qte") or 0)
    if facturees and not payees:
        return []                                   # miroir sans le numéro de ligne
    out = []
    for c in lignes_vendues(commandees, retenues):
        no, qte = (str(c.get("numero") or ""), int(c["ligne"])), float(c["qte"])
        partielle = int(c.get("lpos") or 0) == POS_PARTIELLE and payees.get(no, 0.0) < qte
        if no not in payees or partielle:
            out.append({**c, "facture": payees.get(no, 0.0)})
    return out


def lignes_vendues(commandees: list[dict], retenues: Optional[set[int]]) -> list[dict]:
    """Les lignes du dossier qui ont une quantité et un prix."""
    return [c for c in commandees if (retenues is None or int(c["ligne"]) in retenues)
            and float(c.get("qte") or 0) > 0 and float(c.get("pun") or 0) > 0]


# ── 2. Quantités saisies en cumul ─────────────────────────────────
# Une session peut finir un peu au-dessus de ce que ses mètres permettent
# (oubli de la veille) ; au-delà, elle ne parle pas que d'elle.
SESSION_IMPOSSIBLE = 1.3
CUMUL_MIN, CUMUL_MAX = 0.6, 1.4
SOMME_IMPOSSIBLE = 1.3
# Le cumul doit tomber deux fois plus près du compteur que la somme. Marché 783 :
# 330 000 ou 598 000 ex pour 433 000 attendus, rien ne tranche, on ne touche pas.
CUMUL_NET = 0.5
QUANTITE_IMPOSSIBLE = 3.0
TOLERANCE_OF = 0.02


def _proche(a: float, b: float) -> bool:
    return b > 0 and abs(a - b) <= TOLERANCE_OF * b


def quantite_retenue(sessions: list[dict], ex_par_metre: float, qte_of: float = 0.0) -> dict:
    """La quantité produite, une fin de production saisie en cumul comptée une fois.

    `sessions` : `{date, qte, ml}` dans l'ordre. `ex_par_metre` vient du devis
    (quantité ÷ métrage de production). Une saisie est un cumul quand ses mètres
    ne peuvent pas la produire, que ceux de TOUT le dossier l'expliquent mieux,
    et que l'additionner donnerait un total impossible et nettement plus loin du
    compteur — ou qu'elle vaut justement la quantité de l'OF.

    Rend `{qte, somme, cumuls: [{date, qte}], impossible}`."""
    somme = sum(float(s.get("qte") or 0) for s in sessions)
    sans = {"qte": somme, "somme": somme, "cumuls": [], "impossible": False}
    if ex_par_metre <= 0 or not sessions or any(s.get("ml") is None for s in sessions if s.get("qte")):
        return sans
    total = ml = ml_depuis = 0.0
    cumuls = []
    for s in sessions:
        q, m = float(s.get("qte") or 0), max(float(s.get("ml") or 0), 0.0)
        ml += m
        ml_depuis += m
        if q <= 0:
            continue
        tout, seul = ex_par_metre * ml, ex_par_metre * ml_depuis
        cumul = False
        if total > 0 and q >= total * (1 - TOLERANCE_OF) and tout > 0 and q > SESSION_IMPOSSIBLE * seul \
                and CUMUL_MIN <= q / tout <= CUMUL_MAX and not _proche(total + q, qte_of):
            mieux = seul <= 0 or abs(math.log(q / tout)) < abs(math.log(q / seul))
            net = abs(math.log(q / tout)) <= CUMUL_NET * abs(math.log((total + q) / tout))
            cumul = mieux and (_proche(q, qte_of) or (net and total + q >= SOMME_IMPOSSIBLE * tout))
        if cumul:
            cumuls.append({"date": s.get("date"), "qte": q})
            total = q
        else:
            total += q
        ml_depuis = 0.0
    return {"qte": total, "somme": somme, "cumuls": cumuls,
            "impossible": ml > 0 and total > QUANTITE_IMPOSSIBLE * ex_par_metre * ml}


def sessions_saisies(conn, dossiers: list[str]) -> list[dict]:
    """Une ligne par fin de production : étiquettes saisies, mètres au compteur.

    Mêmes bornes que `dossier_stats` : le compteur de début est le dernier 01
    posé avant la fin, quel que soit l'opérateur."""
    out = []
    for no in dossiers:
        debut = None
        for r in conn.execute(
                """SELECT operation_code AS code, date_operation AS d, quantite_traitee AS q,
                          COALESCE(metrage_total_debut, metrage_prevu) AS deb,
                          COALESCE(metrage_total_fin, metrage_reel) AS fin
                     FROM production_data
                    WHERE no_dossier = ? AND COALESCE(est_annule, 0) = 0 AND operation_code IN ('01', '89')
                    ORDER BY date_operation, id""", (no,)).fetchall():
            if r["code"] == "01":
                debut = r["deb"] if r["deb"] is not None else debut
                continue
            ml = None if (debut is None or r["fin"] is None) else max(0.0, float(r["fin"]) - float(debut))
            out.append({"dossier": no, "date": str(r["d"] or "")[:10], "qte": float(r["q"] or 0), "ml": ml})
    return out


def arbitrer_impossible(sessions: list[dict], ex_par_metre: float, total: float, qte_of: float) -> dict:
    """Étiquettes et compteur se contredisent : lequel croire ? L'OF tranche.

    « 9 450 000 ex » pour 5 059 m sur un OF de 452 000 : la quantité est fausse,
    la fin de production fautive est estimée au compteur. « 256 000 ex » pour
    58 m sur un OF de 256 000 : c'est le compteur. Sans OF, ou si rien ne s'en
    approche, on ne tranche pas.

    Rend `{qte, estimees: [{dossier, date, qte, ml, estime}], compteur_faux}`."""
    neutre = {"qte": total, "estimees": [], "compteur_faux": False}
    if qte_of <= 0 or total <= 0 or ex_par_metre <= 0:
        return neutre
    estime, estimees = 0.0, []
    for s in sessions:
        q, au_compteur = float(s.get("qte") or 0), ex_par_metre * max(float(s.get("ml") or 0), 0.0)
        if q > QUANTITE_IMPOSSIBLE * au_compteur > 0:
            arrondi = float(round(au_compteur, -3) if au_compteur >= 10000 else round(au_compteur))
            estimees.append({"dossier": s.get("dossier"), "date": s.get("date"), "qte": q,
                             "ml": s.get("ml"), "estime": arrondi})
            q = arrondi
        estime += q
    ecart = lambda x: abs(math.log(x / qte_of)) if x > 0 else math.inf
    if estimees and ecart(estime) < ecart(total):
        return {"qte": estime, "estimees": estimees, "compteur_faux": False}
    return {**neutre, "compteur_faux": ecart(total) <= math.log(2)}


def quantite_produite(conn, dossiers: list[str], qte_stats: float, devis, qte_of: float = 0.0) -> dict:
    """`qte_stats` (le chiffre de MyProd), corrigée des saisies en cumul."""
    try:
        epm = float(devis["qte_etiquettes"] or 0) / float(devis["metrage_production_ml"] or 0)
    except (TypeError, ValueError, ZeroDivisionError, KeyError, IndexError):
        epm = 0.0
    toutes = sessions_saisies(conn, dossiers)
    sessions = toutes if epm > 0 else []
    total, cumuls, impossible = 0.0, [], False
    for no in dossiers:
        r = quantite_retenue([s for s in sessions if s["dossier"] == no], epm,
                             qte_of if len(dossiers) == 1 else 0.0)
        total += r["qte"]
        cumuls += r["cumuls"]
        impossible = impossible or r["impossible"]
    corrigee = bool(cumuls) and 0 < total < qte_stats
    out = {"qte": total if corrigee else qte_stats, "saisie": qte_stats,
           "cumuls": cumuls if corrigee else [], "impossible": impossible,
           "estimees": [], "compteur_faux": False, "trop_faible": False, "en_retrait": [],
           "exces": None}
    if impossible and not corrigee:
        out.update(arbitrer_impossible(sessions, epm, qte_stats, qte_of))
    elif session_aberrante(sessions, epm) and qte_of > 0 and out["qte"] > SOMME_IMPOSSIBLE * qte_of:
        # Une fin de production impossible noyée dans un total qui passe :
        # 2 520 002 ex pour 4 515 m, OF de 2 196 000 (SOLUROAD « Rel 9932705 - L2 »).
        r = arbitrer_impossible(sessions, epm, out["qte"], qte_of)
        if r["estimees"] and abs(math.log(r["qte"] / qte_of)) <= CUMUL_NET * abs(math.log(out["qte"] / qte_of)):
            out.update({**r, "cumuls": []})
    if not out["estimees"] and not out["cumuls"] and not out["impossible"]:
        r = quantites_trop_faibles(sessions, epm, out["qte"], qte_of)
        out.update({"qte": r["qte"], "estimees": r["estimees"], "trop_faible": r["trop_faible"]})
        if not r["estimees"] and not r["trop_faible"]:
            out["en_retrait"] = passages_en_retrait(toutes, out["qte"], qte_of, epm)
            out["exces"] = quantite_en_exces(sessions, out["qte"], epm)
    return out


# L'écran de saisie attend des étiquettes ; certains tapent des milliers ou des
# millions. En dessous de ce nombre, une fin de production ne peut pas être vraie
# dès qu'il y a du métrage.
SAISIE_EN_UNITE = 10000
METRES_MIN = 500


def quantites_trop_faibles(sessions: list[dict], ex_par_metre: float, total: float, qte_of: float) -> dict:
    """L'inverse de la quantité impossible : trop peu d'étiquettes pour les mètres.

    Marché 798 - L2 : « 1,8 » ex pour 21 100 m, soit 1 800 000 tapés en millions.
    Le dossier affichait −29 % de marge. Quand la saisie multipliée par mille ou
    un million retombe sur le compteur, c'est elle ; sinon on estime au compteur,
    seulement si l'OF le confirme. Une saisie à zéro n'est pas jugée : le poste
    suivant porte souvent la quantité des deux.

    Rend `{qte, estimees, trop_faible}` ; `trop_faible` : rien ne permet de corriger."""
    neutre = {"qte": total, "estimees": [], "trop_faible": False}
    if ex_par_metre <= 0 or total <= 0:
        return neutre
    ecart = lambda x: abs(math.log(x / qte_of)) if x > 0 and qte_of > 0 else math.inf
    sures, douteuses = [], []
    for s in sessions:
        q, ml = float(s.get("qte") or 0), max(float(s.get("ml") or 0), 0.0)
        attendu = ex_par_metre * ml
        if q <= 0 or ml < METRES_MIN or q * QUANTITE_IMPOSSIBLE >= attendu:
            continue
        ligne = {"dossier": s.get("dossier"), "date": s.get("date"), "qte": q, "ml": s.get("ml"), "trop_faible": True}
        unite = next((u for u in (1000.0, 1000000.0)
                      if q < SAISIE_EN_UNITE and CUMUL_MIN <= q * u / attendu <= CUMUL_MAX), None)
        if unite:
            sures.append({**ligne, "estime": round(q * unite), "unite": "milliers" if unite == 1000.0 else "millions"})
        else:
            douteuses.append({**ligne, "estime": float(round(attendu, -3) if attendu >= 10000 else round(attendu))})
    corrige = lambda ls: total + sum(e["estime"] - e["qte"] for e in ls)
    if douteuses and ecart(corrige(sures + douteuses)) <= CUMUL_NET * ecart(corrige(sures)) < math.inf:
        sures, douteuses = sures + douteuses, []
    elif sures and qte_of > 0 and ecart(corrige(sures)) > ecart(total):
        return neutre                               # l'OF confirme la saisie telle quelle
    # Le poste suivant a pu tout reprendre : on ne s'inquiète que du total.
    metres = sum(max(float(s.get("ml") or 0), 0.0) for s in sessions)
    qte = corrige(sures)
    return {"qte": qte, "estimees": sures,
            "trop_faible": bool(douteuses) and qte * QUANTITE_IMPOSSIBLE < ex_par_metre * metres
            and ecart(qte) > math.log(SOMME_IMPOSSIBLE)}


# Un passage « en retrait » sort environ moitié moins d'étiquettes au mètre que
# les autres du même dossier. Il faut assez de mètres ailleurs pour comparer, et
# un manque qui pèse sur le résultat.
RETRAIT_MAX = 0.62
RETRAIT_METRES = 2000.0
RETRAIT_MANQUE = 0.10


def passages_en_retrait(sessions: list[dict], total: float, qte_of: float, ex_par_metre: float = 0.0) -> list[dict]:
    """Les passages dont la quantité semble comptée dans une autre unité.

    EBLY Marché 778 : 838 350 ex pour 33 400 m, soit 25 au mètre quand les deux
    autres postes en font 50. 243 cartons de 2 bobines comptés comme 243 bobines.
    On ne corrige rien : une vraie casse donne le même chiffre, seul l'atelier
    tranche. Rien non plus si le total atteint l'OF, ou si combler le manque ne
    l'en rapproche pas nettement : le poste suivant a pu tout reprendre.

    `ex_par_metre` (devis) écarte une référence elle-même impossible : Marché 783,
    13 au mètre comme prévu, contre 50 au poste suivant qui a saisi trop.

    Rend `[{dossier, date, qte, ml, au_metre, autres_au_metre}]`."""
    if total <= 0 or qte_of <= 0 or total >= qte_of * (1 - TOLERANCE_OF):
        return []
    out, manque = [], 0.0
    for i, s in enumerate(sessions):
        q, ml = float(s.get("qte") or 0), float(s.get("ml") or 0)
        autres = [x for j, x in enumerate(sessions) if j != i and x["dossier"] == s["dossier"] and x.get("ml") is not None]
        ml_autres = sum(float(x["ml"]) for x in autres)
        if q <= 0 or ml <= 0 or ml_autres < RETRAIT_METRES:
            continue
        au_metre, reference = q / ml, sum(float(x.get("qte") or 0) for x in autres) / ml_autres
        ecart = reference * ml - q
        if ex_par_metre > 0 and reference > SESSION_IMPOSSIBLE * ex_par_metre:
            continue
        if au_metre > RETRAIT_MAX * reference or ecart < RETRAIT_MANQUE * total:
            continue
        manque += ecart
        out.append({"dossier": s["dossier"], "date": s.get("date"), "qte": q, "ml": ml,
                    "au_metre": round(au_metre, 1), "autres_au_metre": round(reference, 1)})
    comble = abs(math.log((total + manque) / qte_of)) <= CUMUL_NET * abs(math.log(total / qte_of))
    return out if comble else []


def quantite_en_exces(sessions: list[dict], total: float, ex_par_metre: float) -> Optional[dict]:
    """L'inverse : plus d'étiquettes que les mètres du dossier n'en permettent.

    Marché 783 : 598 000 ex pour 33 025 m, soit 18 au mètre quand le devis en
    prévoit 13. La marge montait à 60 %. On juge le TOTAL : un poste saisit
    souvent la quantité du précédent. Sur 201 dossiers (29/12/2026), aucun ne
    tombe entre 1,1 et 1,37 fois le devis. On ne corrige rien : le compteur peut
    être en cause autant que la quantité.

    Rend `{ml, au_metre, prevu_au_metre}`, ou None."""
    if ex_par_metre <= 0 or total <= 0 or any(s.get("ml") is None for s in sessions if s.get("qte")):
        return None
    metres = sum(max(float(s.get("ml") or 0), 0.0) for s in sessions)
    if metres < RETRAIT_METRES or total <= SOMME_IMPOSSIBLE * ex_par_metre * metres:
        return None
    return {"ml": metres, "au_metre": round(total / metres, 1), "prevu_au_metre": round(ex_par_metre, 1)}


def session_aberrante(sessions: list[dict], ex_par_metre: float) -> bool:
    return any(float(s.get("qte") or 0) > QUANTITE_IMPOSSIBLE * ex_par_metre * max(float(s.get("ml") or 0), 0.0) > 0
               for s in sessions)


# ── 2 bis. Ce qui dépasse la commande ─────────────────────────────
# L'OF en prévoyait nettement plus que la commande : c'était voulu.
OF_AU_DELA = 1.10


def surplus_prevu(qte_prod: float, vendu: float, qte_of: float) -> float:
    """Étiquettes produites en plus de la commande parce que l'OF les demandait.

    SODEBO 9932781 : 4 224 000 ex commandés, OF et production de 8 448 000. La
    moitié part en stock ; comptée en gâche, elle donnait −39 % de marge."""
    if vendu <= 0 or qte_of <= OF_AU_DELA * vendu or qte_prod <= vendu * 1.02:
        return 0.0
    return min(qte_prod, qte_of) - vendu


def part_des_saisies(poids: dict, moi, produit: float) -> float:
    """Part d'un article quand plusieurs créneaux portent les MÊMES saisies.

    PROSOL 9932957 : trois couleurs, trois créneaux, un seul numéro de dossier.
    Chacun comptait les 1 222 800 ex, les 9 heures et la matière des trois
    contre sa seule facture (−104 %). `poids` : {article: quantité de l'OF}.

    On ne partage que si les OF RÉUNIS expliquent mieux la production que le
    sien seul : 9932366, 126 000 ex saisis pour un OF de 126 000, n'est pas la
    production de deux articles."""
    mien, total = poids.get(moi, 0.0), sum(poids.values())
    if len(poids) < 2 or produit <= 0 or any(q <= 0 for q in poids.values()):
        return 1.0
    if abs(math.log(produit / total)) >= abs(math.log(produit / mien)):
        return 1.0
    return mien / total


# ── 3. Palier de prix ─────────────────────────────────────────────
TOLERANCE_PRIX = 0.01
PALIER_IDENTIQUE = 0.02


def palier_retenu(paliers: list[dict], qte_devis: float, prix_devis: float, prix_commande: list[float],
                  qte: float, rang_confirme: Optional[int] = None) -> Optional[dict]:
    """Le palier du devis qui vaut pour ce dossier, None pour garder celui des calculs.

    Dans l'ordre : celui qu'une personne a confirmé, celui dont le prix est
    exactement celui de la commande RVGI, sinon celui dont la quantité est la
    plus proche de `qte`. Rend `{rang, quantite, prix_mille, raison}`."""
    from app.services.devis_paliers import palier_le_plus_proche
    utiles = [p for p in paliers if p.get("prix_mille") and p.get("quantite")]
    if len(utiles) < 2 or qte_devis <= 0 or prix_devis <= 0:
        return None

    def rendu(p, raison):
        if abs(p["prix_mille"] - prix_devis) <= PALIER_IDENTIQUE * prix_devis:
            return None                             # le devis est déjà calculé à ce prix
        return {**p, "raison": raison}

    for p in utiles:
        if rang_confirme and p["rang"] == rang_confirme:
            return rendu(p, "palier confirmé")
    meme = lambda a: any(c > 0 and abs(a - c) <= TOLERANCE_PRIX * c for c in prix_commande)
    if meme(prix_devis):
        return None
    au_prix = [p for p in utiles if meme(p["prix_mille"])]
    if au_prix:
        return rendu(palier_le_plus_proche(au_prix, qte or qte_devis), "prix de la commande")
    p = palier_le_plus_proche(utiles, qte)
    return rendu(p, "quantité la plus proche") if p else None


def au_palier(valeurs: dict, palier: Optional[dict], qte: float) -> dict:
    """Le devis (déjà ramené à `qte`) vendu au prix du palier. Les coûts ne bougent pas."""
    if not palier or qte <= 0:
        return valeurs
    v = dict(valeurs)
    v["prix_vente"] = float(palier["prix_mille"]) * qte / 1000.0
    return v
