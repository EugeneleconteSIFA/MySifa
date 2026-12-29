"""
SIFA — Le réel d'un dossier, rassemblé pour le moteur de rentabilité.

Un dossier se juge quand il est COMPLET : produit (89), matière déstockée,
facturé (arbitrage d'Eugène du 20/11/2026 — pas de temps réel, la rigueur
d'abord). Avant, la fiche se calcule quand même, marquée « provisoire », et
dit ce qui manque.

Une production pour le STOCK n'a pas de commande, donc jamais de facture : elle
se juge au prix facturé du même article à la date la plus proche, et le dit
partout (« prix estimé », décision du 25/12/2026).

D'OÙ VIENT CHAQUE CHIFFRE

- Temps et métrage : `_reel_depuis_saisies` du router Rentabilité, qui appelle
  `dossier_stats` — le chiffre que lit MyProd. On ne recalcule rien ici.
- Matière et emballage : les mouvements MyStock du dossier (sorties moins
  retours ; une annulation est un mouvement inverse, elle se nette d'elle-même),
  valorisés comme la valorisation MyStock : une bobine vaut laize × mètres de la
  bobine × €/m², un adhésif se compte au kilo, mandrins et cartons à la palette.
  Prix en vigueur, pas prix historique à la date de sortie.
- Prix de vente : les lignes de facture RVGI dont `livno` porte le numéro de
  commande (99xxxxx) et l'article du créneau (`ref_produit`). Commande répartie
  sur plusieurs créneaux (L1, L2…) : la facture se partage au prorata des
  quantités produites.
- Transport : le prix retenu dans MyExpé quand le départ en a un ; sinon celui
  du devis, signalé « non mesuré ». Outil, encre, cliché : le devis.

Facturé plus que produit (le reste part du stock ou d'un autre dossier) :
le prix de vente est ramené à la quantité produite, au prix facturé. Sans ça,
9932659 (Kiabi, 476 000 ex produits, 1 200 000 facturés le 18/11/2026)
sortait à 71,5 % de marge au lieu de 28 %.

Hors marché, l'excédent produit est de la gâche : sa matière et son temps
restent à la charge du dossier. Un marché facturé en plusieurs appels se juge
au prorata facturé (arbitrage du 20/11/2026), et reste « provisoire » tant que
des appels restent à facturer.
"""
import re
import sqlite3
from dataclasses import replace
from contextvars import ContextVar
from datetime import datetime
from typing import Optional

from app.services import devis_chiffrage, rentabilite_comparaison, rentabilite_fiabilite as fiab
from app.services import rentabilite_parametres, rentabilite_prix, rentabilite_repartition, rentabilite_verification
from app.services import rentabilite_bilan, rentabilite_lancement as lancement_commun
from app.services import rentabilite_sans_devis as seul
from app.services.devis_chiffrage import prix_m2_retenu
from app.services.devis_paliers import paliers_du_devis
from app.services.devis_prix_commande import marches
from app.services.rentabilite_calcul import (
    POSTES_DIRECTS, EntreesReelles, Fourchette, calcul_devis, calcul_reel, cascade_cout_horaire,
    cascade_marge, controler_devis, croiser_surfaces, redevise_laize, verdict,
)
from app.services.rentabilite_sans_devis import FIABLE, pire

RACINE_RE = re.compile(r"\b(99\d{5})\b")

# Postes du devis qui suivent la quantité quand on le ramène à un dossier.
_MONTANTS = ("prix_vente", "prix_revient", "surmarge", "remise", "marge_brute",
             "cout_matiere", "cout_encre", "cout_cliche", "cout_outil", "cout_emballage",
             "cout_production", "cout_conditionnement", "cout_manutention", "cout_transport")


def devis_ramene(valeurs: dict, k: float, calage_mn: float, part_calage: float = 1.0) -> dict:
    """Le devis ramené à la quantité d'un dossier (facteur k).

    Un même devis couvre souvent plusieurs lignes d'une commande (L1 à L5) :
    comparer UNE ligne au devis entier mettait 8,6 millions d'étiquettes
    devisées face à 1,7 million produites. Montants et métrage suivent la
    quantité ; le calage, lui, ne se divise pas : il se partage seulement entre
    les dossiers du même lancement (`part_calage`). Approximation assumée :
    outil et transport suivent aussi, faute de savoir comment les répartir.
    """
    if k == 1.0 and part_calage >= 1.0:
        return dict(valeurs)
    v = dict(valeurs)
    for c in _MONTANTS:
        if v.get(c) is not None:
            v[c] = _f(v[c]) * k
    if v.get("metrage_total_ml") is not None:
        v["metrage_total_ml"] = _f(v["metrage_total_ml"]) * k
    if v.get("temps_total_mn") is not None:
        cal = min(_f(calage_mn), _f(v["temps_total_mn"]))
        v["temps_total_mn"] = cal * part_calage + (_f(v["temps_total_mn"]) - cal) * k
    return v
MARCHE_RE = re.compile(r"march[ée]", re.IGNORECASE)

CATEGORIES_LAIZEES = ("frontal", "glassine", "complexe")
# La surface de référence se lit sur le support imprimé : frontal ou complexe.
CATEGORIES_SURFACE = ("frontal", "complexe")
CATEGORIES_MATIERE = ("frontal", "glassine", "complexe", "adhesif", "encre")
CATEGORIES_EMBALLAGE = ("mandrin", "carton", "palette")
CATEGORIES_A_LA_PALETTE = ("mandrin", "carton")


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _table(conn, nom: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)
    ).fetchone())


# ══════════════════════════════════════════════════════════════════
# Dossier, devis, saisies
# ══════════════════════════════════════════════════════════════════

def dossiers_du_creneau(conn, entree) -> list[str]:
    """Les numéros de dossier dont les saisies appartiennent au créneau."""
    lies = [r[0] for r in conn.execute(
        "SELECT no_dossier FROM rent_prod_links WHERE planning_entry_id=? ORDER BY no_dossier",
        (entree["id"],),
    ).fetchall() if r[0]]
    if lies:
        return lies
    ref = str(entree["reference"] or "").strip()
    return [ref] if ref else []


# Une référence regroupe parfois plusieurs commandes, écrites en abrégé :
# « 9932574-75-77-78 », « 9932729/730/731 », « 9932610+611+612 », « 9932913,
# 914, 915 et 916 », « 9931685+86 +745/46 », « 9931835 à 837 ». Chaque commande
# est facturée à part ; n'en lire qu'une donnait un prix de vente au quart du
# vrai (constaté le 20/11/2026, puis le 28/12/2026 pour les « + » et les « , »).
COMMANDE_RE = re.compile(r"99\d{5}(?!\d)")
SUITE_RE = re.compile(r"\s*(-|/|\+|,|&|et\b|à)\s*(99\d{5}|\d{2,3})(?!\d)"
                      r"(?!\s*(?:/\s*(?:\d{2}\s*/\s*)?20\d\d|cartons?\b|box\b|ex\b|mm\b|x\b|%|°))", re.IGNORECASE)
PLAGE_MAX = 100


def racines_commande(entree, dossiers: list[str], plages: bool = False) -> list[str]:
    """Tous les numéros de commande 99xxxxx portés par le créneau, abrégés compris.

    Un abrégé se lit sur le dernier numéro écrit : « +745/46 » → 9931745, 9931746.
    `plages` : développe « 9932219 à 9932290 ». Ces numéros appartiennent en
    partie à d'autres clients : à l'appelant de les filtrer sur l'article."""
    vus: list[str] = []

    def ajouter(num):
        if num not in vus:
            vus.append(num)

    for txt in [entree["numero_of"], entree["reference"], *dossiers]:
        txt = str(txt or "")
        pos = 0
        while True:
            m = COMMANDE_RE.search(txt, pos)
            if not m:
                break
            dernier, pos = m.group(0), m.end()
            ajouter(dernier)
            while True:
                m = SUITE_RE.match(txt, pos)
                if not m:
                    break
                num = dernier[:len(dernier) - len(m.group(2))] + m.group(2)
                if plages and m.group(1).lower() == "à" and 0 < int(num) - int(dernier) <= PLAGE_MAX:
                    for n in range(int(dernier) + 1, int(num)):
                        ajouter(str(n))
                ajouter(num)
                dernier, pos = num, m.end()
    return vus


def racine_commande(entree, dossiers: list[str]) -> Optional[str]:
    r = racines_commande(entree, dossiers)
    return r[0] if r else None


def _article(ref_produit) -> tuple[Optional[str], Optional[str]]:
    """« 890/0112 » ou « 890-0112 » → (« 890 », « 0112 »)."""
    m = re.match(r"^\s*(\d+)\s*[/-]\s*(\d+)\s*$", str(ref_produit or ""))
    return (m.group(1), m.group(2)) if m else (None, None)


# Le temps d'un tableau de bord : les saisies d'un dossier y sont relues pour sa
# fiche, puis pour celle de chaque dossier de la même commande.
_saisies_lues: ContextVar[Optional[dict]] = ContextVar("saisies_lues", default=None)


def _saisies(conn, dossiers: list[str]) -> dict:
    from app.routers.rentabilite import _reel_depuis_saisies
    lues = _saisies_lues.get()
    if lues is None:
        return _reel_depuis_saisies(conn, dossiers)
    cle = tuple(dossiers)
    if cle not in lues:
        lues[cle] = _reel_depuis_saisies(conn, dossiers)
    return dict(lues[cle])


def _quantite_of(conn, planning_entry_id: int) -> float:
    from app.routers.rentabilite import _qte_of
    try:
        return _qte_of(conn, planning_entry_id)
    except sqlite3.Error:
        return 0.0


def _commande(entree) -> dict:
    """Prix et quantités de la commande (ou du marché) RVGI du dossier."""
    from app.services.devis_prix_commande import commande_du_dossier
    return commande_du_dossier({c: entree[c] for c in ("reference", "numero_of", "ref_produit")})


def _palier_confirme(conn, planning_entry_id: int) -> Optional[int]:
    """Le palier validé par une personne dans le Pilotage."""
    r = conn.execute("SELECT * FROM rent_links WHERE planning_entry_id=?", (planning_entry_id,)).fetchone()
    try:
        return int(r["palier_rang"]) if (r and r["palier_valide_at"] and r["palier_rang"]) else None
    except (IndexError, KeyError, TypeError, ValueError):
        return None


def _fin_saisie(conn, dossiers: list[str]) -> bool:
    if not dossiers:
        return False
    ph = ",".join("?" * len(dossiers))
    return bool(conn.execute(
        f"""SELECT 1 FROM production_data
            WHERE no_dossier IN ({ph}) AND COALESCE(est_annule,0)=0
              AND (operation_code='89' OR COALESCE(fin_dossier,0)=1) LIMIT 1""",
        dossiers,
    ).fetchone())


# ══════════════════════════════════════════════════════════════════
# MyStock
# ══════════════════════════════════════════════════════════════════

def consommations_mystock(conn, entree_id: int, dossiers: list[str]) -> list[dict]:
    """Une ligne par matière × laize : quantité nette et valeur.

    Sorties moins entrées des mouvements du créneau ou de ses dossiers. Les
    annulations sont des mouvements inverses ; on prend aussi celles qui
    annulent une sortie du dossier sans en porter le numéro.
    """
    if not _table(conn, "mp_mouvements"):
        return []
    ph = ",".join("?" * len(dossiers)) if dossiers else "''"
    cible = f"(m.planning_entry_id = ? OR TRIM(COALESCE(m.no_dossier,'')) IN ({ph}))"
    rows = conn.execute(
        f"""SELECT m.matiere_id, m.laize_id,
                   SUM(CASE WHEN m.type_mouvement='sortie' THEN m.quantite
                            WHEN m.type_mouvement='entree' THEN -m.quantite ELSE 0 END) AS net,
                   mp.categorie, mp.reference, mp.designation,
                   COALESCE(mp.metres_lineaires_par_bobine,0) AS ml_bobine,
                   COALESCE(mp.prix_eur_m2,0) AS prix_m2,
                   COALESCE(mp.prix_par_laize,0) AS prix_par_laize,
                   mp.unites_par_palette,
                   COALESCE(v.prix_unitaire,0) AS prix_unitaire,
                   ml.prix_eur_m2 AS prix_m2_laize,
                   l.valeur_mm
              FROM mp_mouvements m
              JOIN matieres_premieres mp ON mp.id = m.matiere_id
              LEFT JOIN mp_valorisation v ON v.matiere_id = m.matiere_id
              LEFT JOIN mp_matiere_laizes ml ON ml.matiere_id = m.matiere_id AND ml.laize_id = m.laize_id
              LEFT JOIN mp_laizes l ON l.id = m.laize_id
             WHERE m.type_mouvement IN ('sortie','entree')
               AND ({cible}
                    OR m.annule_mouvement_id IN (
                        SELECT m2.id FROM mp_mouvements m2
                         WHERE m2.planning_entry_id = ? OR TRIM(COALESCE(m2.no_dossier,'')) IN ({ph})))
             GROUP BY m.matiere_id, m.laize_id""",
        [entree_id, *dossiers, entree_id, *dossiers],
    ).fetchall()

    lignes = []
    for r in rows:
        net = _f(r["net"])
        if abs(net) < 1e-9:
            continue
        cat = (r["categorie"] or "").lower()
        surface = None
        if cat in CATEGORIES_LAIZEES:
            laize = _f(r["valeur_mm"])
            prix = _f(r["prix_m2_laize"]) if (r["prix_par_laize"] and r["prix_m2_laize"] is not None) else _f(r["prix_m2"])
            surface = net * laize / 1000.0 * _f(r["ml_bobine"])
            valeur = surface * prix
            unite = "bobine"
        elif cat in CATEGORIES_A_LA_PALETTE:
            valeur = net * _f(r["prix_unitaire"]) * _f(r["unites_par_palette"])
            unite = "palette"
        else:
            valeur = net * _f(r["prix_unitaire"])
            unite = "kg" if cat == "adhesif" else "unité"
        lignes.append({
            "matiere_id": r["matiere_id"], "laize_mm": _f(r["valeur_mm"]) or None,
            "categorie": cat, "reference": r["reference"], "designation": r["designation"],
            "quantite": round(net, 6), "unite": unite,
            "surface_m2": round(surface, 2) if surface is not None else None,
            "valeur": round(valeur, 2),
            "sans_prix": valeur == 0,
            # De quoi refaire la ligne à la main.
            "ml_bobine": _f(r["ml_bobine"]) or None if cat in CATEGORIES_LAIZEES else None,
            "prix": prix if cat in CATEGORIES_LAIZEES else _f(r["prix_unitaire"]),
            "unite_prix": "€/m²" if cat in CATEGORIES_LAIZEES else "€/" + ("kg" if cat == "adhesif" else "unité"),
            "unites_par_palette": _f(r["unites_par_palette"]) or None if cat in CATEGORIES_A_LA_PALETTE else None,
            "compte_en": "matière" if cat in CATEGORIES_MATIERE
                         else "emballage" if cat in CATEGORIES_EMBALLAGE else "",
        })
    return lignes


def _laize_et_surface(conso: list[dict]) -> tuple[Optional[float], Optional[float]]:
    """Laize réelle (pondérée par la surface) et surface du support."""
    supports = [c for c in conso if c["categorie"] in CATEGORIES_SURFACE and c["surface_m2"]]
    surface = sum(c["surface_m2"] for c in supports)
    if surface <= 0:
        return None, None
    laize = sum(c["laize_mm"] * c["surface_m2"] for c in supports if c["laize_mm"]) / surface
    return round(laize, 1), surface


# ══════════════════════════════════════════════════════════════════
# RVGI et MyExpé
# ══════════════════════════════════════════════════════════════════

def factures_rvgi(racines, ref_produit: Optional[str], textes: Optional[list] = None) -> Optional[dict]:
    """Les lignes facturées de la commande. None si le miroir est absent.

    Filtrées sur l'article du créneau quand il est connu (`890/0112` →
    code1 = 890, code2 = 0112) : une commande peut porter plusieurs articles.
    `qte_ex` n'est sommée que sur les lignes facturées au mille (cuv = 11),
    les seules dont la quantité est en étiquettes. `textes` : la référence du
    dossier, où se lisent les lignes de commande qu'il produit.
    """
    if isinstance(racines, str):
        racines = [racines]
    racines = [r for r in (racines or []) if r]
    if not racines:
        return {"lignes": [], "montant": 0.0, "qte_ex": None, "par_article": False}
    from app.services import erp_mirror
    if not erp_mirror.miroir_present():
        return None
    code1, code2 = _article(ref_produit)
    commandees: list[dict] = []
    with erp_mirror.get_erp_db() as erp:
        ligne_cde = "l.livlg" if any(c[1] == "livlg" for c in erp.execute("PRAGMA table_info(vte_ligne)").fetchall()) else "NULL"
        try:
            commandees = [dict(r) for r in erp.execute(
                f"""SELECT * FROM cde_ligne
                     WHERE corbeille = 0 AND numero IN ({",".join("?" * len(racines))}) ORDER BY numero, ligne""",
                [int(r) for r in racines]).fetchall()]
        except sqlite3.Error:
            pass                                    # miroir sans les commandes
        rows = erp.execute(
            f"""SELECT l.livno, {ligne_cde} AS livlg, l.numero, substr(e.amjf,1,10) AS date_facture, l.code1, l.code2,
                       l.des1, l.qte, l.pun, l.htn, l.cuv
                  FROM vte_ligne l
                  JOIN vte_entete e ON e.numero = l.numero AND e.corbeille = 0
                 WHERE l.corbeille = 0 AND l.livno IN ({",".join("?" * len(racines))})
                 ORDER BY e.amjf, l.ligne""",
            [int(r) for r in racines],
        ).fetchall()
    lignes = [dict(r) for r in rows]
    par_article = False
    meme = lambda l: str(l["code1"]).strip() == code1 and str(l["code2"]).strip().lstrip("0") == code2.lstrip("0")
    if code1:
        article = [l for l in lignes if meme(l)]
        commandees = [c for c in commandees if meme(c)]
        if article:
            lignes, par_article = article, True
        if len(racines) > 1 and commandees:
            # Plusieurs commandes citées : seules comptent celles de l'article.
            numeros = {str(c["numero"]) for c in commandees}
            racines = [x for x in racines if x in numeros]
            if not article:
                lignes = []                         # aucune n'est encore facturée
    else:
        commandees = []
    retenues = fiab.lignes_du_dossier(racines, textes or [], commandees)
    if retenues:
        lignes = [l for l in lignes if not l.get("livlg") or int(l["livlg"]) in retenues]
    au_mille = [l for l in lignes if str(l.get("cuv") or "").strip() == "11"]
    return {
        "lignes": lignes,
        "montant": round(sum(_f(l["htn"]) for l in lignes), 2),
        "qte_ex": sum(_f(l["qte"]) for l in au_mille) if au_mille else None,
        # Facture isolée sur l'article du créneau : elle est déjà la sienne,
        # elle ne se partage pas avec les autres lignes de la commande.
        "par_article": par_article,
        "lignes_retenues": sorted(retenues) if retenues else None,
        "a_facturer": fiab.lignes_a_facturer(commandees, lignes, retenues),
        "racines": racines,
        "commande_ex": sum(_f(c["qte"]) for c in fiab.lignes_vendues(commandees, retenues)
                           if str(c.get("cuv") or "").strip() == "11"),
    }


# Une production pour le stock n'a ni commande ni facture. Au-delà d'un an, un
# prix facturé ne dit plus ce que valent les étiquettes d'aujourd'hui.
PRIX_STOCK_JOURS_MAX = 365
STOCK_RE = re.compile(r"\b(?:stock|stk)\b", re.IGNORECASE)


def prix_facture_article(ref_produit, jour: Optional[str]) -> Optional[dict]:
    """Le prix au mille facturé pour l'article, à la date la plus proche de `jour`.

    Sert aux productions pour le stock. Les étiquettes se vendent souvent dans
    les jours qui suivent : la facture la plus proche, avant ou après. None
    quand l'article n'a rien au mille dans l'année, ou sans miroir RVGI."""
    from app.services import devis_prix_commande as dpc, erp_mirror
    art = dpc.article(ref_produit)
    if not art or not jour or not erp_mirror.miroir_present():
        return None
    with erp_mirror.get_erp_db() as erp:
        rows = erp.execute(
            """SELECT l.numero, l.code1, l.code2, substr(e.amjf,1,10) AS jour,
                      SUM(l.htn) AS ht, SUM(l.qte) AS qte,
                      ABS(julianday(substr(e.amjf,1,10)) - julianday(?)) AS ecart
                 FROM vte_ligne l
                 JOIN vte_entete e ON e.numero = l.numero AND e.corbeille = 0
                WHERE l.corbeille = 0 AND TRIM(l.cuv) = ? AND l.htn > 0 AND l.qte > 0
                  AND LTRIM(TRIM(l.code1), '0') = ?
                GROUP BY l.numero, l.code1, l.code2
               HAVING ecart <= ?
                ORDER BY ecart, l.numero DESC""",
            (jour[:10], dpc.UNITE_MILLE, art[0], PRIX_STOCK_JOURS_MAX),
        ).fetchall()
    for r in rows:
        if dpc.article(f"{str(r['code1']).strip()}/{str(r['code2']).strip()}") == art:
            return {"facture": str(r["numero"]), "date": r["jour"],
                    "prix_mille": round(_f(r["ht"]) / _f(r["qte"]) * 1000.0, 2)}
    return None


def pv_au_produit(montant: float, qte_facturee: Optional[float], part: float,
                  qte_produite: float) -> tuple[float, Optional[float]]:
    """Part de la facture qui revient aux étiquettes produites par ce créneau.

    `montant` : facture de la commande (ou de l'article), `part` : la part du
    créneau quand la commande en a plusieurs. Quand les étiquettes facturées
    attribuées au créneau dépassent celles qu'il a produites, le surplus vient
    du stock ou d'un autre dossier : il est retiré, au prix facturé.
    Rend (prix de vente, étiquettes facturées attribuées) — la seconde vaut
    None quand rien n'est retiré.
    """
    pv = montant * part
    if not qte_facturee or qte_produite <= 0:
        return pv, None
    facturees = qte_facturee * part
    if facturees <= qte_produite:
        return pv, None
    return pv * qte_produite / facturees, facturees


def transport_myexpe(conn, entree_id: int, dossiers: list[str]) -> Optional[float]:
    """Prix retenu des départs du dossier, partagé entre les dossiers du départ.

    None quand aucun départ n'a de prix retenu : le transport n'est alors pas
    mesuré, et c'est le devis qui fait foi.
    """
    if not _table(conn, "expe_departs") or not _table(conn, "expe_devis_reponses"):
        return None
    ph = ",".join("?" * len(dossiers)) if dossiers else "''"
    rows = conn.execute(
        f"""SELECT d.id, r.prix,
                   (SELECT COUNT(*) FROM expe_depart_dossiers x WHERE x.depart_id = d.id) AS nb
              FROM expe_departs d
              JOIN expe_devis_reponses r ON r.id = d.source_devis_reponse_id
             WHERE r.prix > 0
               AND (d.planning_entry_id = ? OR TRIM(COALESCE(d.no_dossier,'')) IN ({ph})
                    OR d.id IN (SELECT depart_id FROM expe_depart_dossiers
                                 WHERE planning_entry_id = ? OR TRIM(COALESCE(no_dossier,'')) IN ({ph})))""",
        [entree_id, *dossiers, entree_id, *dossiers],
    ).fetchall()
    if not rows:
        return None
    return round(sum(_f(r["prix"]) / max(1, int(r["nb"] or 0)) for r in rows), 2)


def _part_des_saisies(conn, entree, dossiers: list[str], produit: float) -> tuple[float, int, float]:
    """(part, nombre d'articles, OF cumulés) quand d'autres créneaux, d'autres
    articles, portent exactement les mêmes saisies. (1.0, 1, 0) sinon."""
    seul = (1.0, 1, 0.0)
    moi, cle = _article(entree["ref_produit"]), tuple(sorted(dossiers))
    if not moi[0] or not cle:
        return seul
    voisins = conn.execute(
        f"""SELECT id, reference, numero_of, ref_produit FROM planning_entries
             WHERE id != ? AND COALESCE(statut,'') != 'annule'
               AND (TRIM(COALESCE(reference,'')) IN ({",".join("?" * len(cle))})
                    OR id IN (SELECT planning_entry_id FROM rent_prod_links
                               WHERE no_dossier IN ({",".join("?" * len(cle))})))""",
        (entree["id"], *cle, *cle)).fetchall()
    poids = {moi: _quantite_of(conn, entree["id"])}
    for x in voisins:
        art = _article(x["ref_produit"])
        if art[0] and art not in poids and tuple(sorted(dossiers_du_creneau(conn, x))) == cle:
            poids[art] = _quantite_of(conn, x["id"])
    part = fiab.part_des_saisies(poids, moi, produit)
    return (part, len(poids), sum(poids.values())) if part < 1.0 else seul


def _lancement(conn, entree, dossiers: list[str], devis, qte: float, ma_part: float,
               calage: float, calage_devis: float) -> Optional[dict]:
    """La part de calage du créneau quand d'autres dossiers ont été produits sur
    le même lancement (cf. `rentabilite_lancement`). None s'il est seul."""
    if qte <= 0 or not entree["format_l"]:
        return None
    did = devis["id"] if devis else None

    def vu(x, devis_id):
        return {"reference": x["reference"], "date": x["planned_end"] or x["updated_at"],
                "format": (_f(x["format_l"]), _f(x["format_h"])), "devis_id": devis_id}
    moi, mes_racines = vu(entree, did), set(racines_commande(entree, dossiers))
    freres, vus = [], {tuple(sorted(dossiers))}
    if ma_part < 1.0:
        # D'autres articles sous les mêmes saisies : le reste de la production.
        reste = (1.0 - ma_part) / ma_part
        freres.append({"id": None, "reference": entree["reference"], "qte": qte * reste, "calage_mn": calage * reste})
    for x in conn.execute(
            """SELECT e.id, e.reference, e.numero_of, e.format_l, e.format_h, e.planned_end, e.updated_at, l.devis_id
                 FROM planning_entries e LEFT JOIN rent_links l ON l.planning_entry_id = e.id
                WHERE e.id != ? AND e.format_l = ? AND e.format_h = ? AND COALESCE(e.statut,'') != 'annule'""",
            (entree["id"], entree["format_l"], entree["format_h"])).fetchall():
        if did and x["devis_id"] and x["devis_id"] != did:
            continue
        siens = dossiers_du_creneau(conn, x)
        cle = tuple(sorted(siens))
        lui = vu(x, x["devis_id"])
        meme_commande = (bool(mes_racines) and set(racines_commande(x, siens)) == mes_racines
                         and not lancement_commun.separes({"date": entree["planned_end"]}, {"date": x["planned_end"]}))
        if not cle or cle in vus or not (meme_commande or lancement_commun.meme_marche(moi, lui)):
            continue
        vus.add(cle)
        s = _saisies(conn, siens)
        q = _f(s["qte_etiquettes"])
        if devis and q > 0:
            q = fiab.quantite_produite(conn, siens, q, devis, _quantite_of(conn, x["id"]))["qte"]
        freres.append({"id": x["id"], "reference": x["reference"], "qte": q, "calage_mn": _f(s["temps_calage_mn"])})
    return lancement_commun.partager({"qte": qte, "calage_mn": calage}, freres, calage_devis)


def taille_du_dossier(conn, planning_entry_id: int, dossiers: list[str], devis) -> Optional[dict]:
    """`{k, part_calage, qte_devis, qte, nb}` pour ramener le devis à un dossier
    terminé, comme sa fiche. None s'il est en cours (sa quantité n'est pas
    encore saisie) ou si le devis est déjà à sa taille."""
    entree = conn.execute("SELECT * FROM planning_entries WHERE id=?", (planning_entry_id,)).fetchone()
    if not entree or not dossiers or not (entree["statut"] == "termine" or _fin_saisie(conn, dossiers)):
        return None
    s, qte_devis = _saisies(conn, dossiers), _f(devis["qte_etiquettes"])
    of = _quantite_of(conn, planning_entry_id)
    qte = fiab.quantite_produite(conn, dossiers, _f(s["qte_etiquettes"]), devis, of)["qte"]
    if qte <= 0 or qte_devis <= 0:
        return None
    k = qte / qte_devis
    if 0.9 <= k <= 1.1:
        k = 1.0
    l = _lancement(conn, entree, dossiers, devis, qte, 1.0, _f(s["temps_calage_mn"]), 0.0)
    part = l["part"] if l else 1.0
    if k == 1.0 and part >= 1.0:
        return None
    return {"k": k, "part_calage": part, "qte_devis": round(qte_devis), "qte": round(qte), "nb": l["nb"] if l else 1}


def _part_de_commande(conn, entree, racines: list[str], qte_produite: float,
                      meme_article: bool = False, lignes_retenues=None, devis=None) -> float:
    """Part de la facture qui revient à ce créneau quand la commande en a plusieurs.

    `meme_article` : la facture a été isolée sur l'article du créneau ; seuls
    les créneaux du MÊME article la partagent (L1 et L2 d'une même commande
    sont souvent deux articles, chacun sa ligne de facture)."""
    if not racines or qte_produite <= 0:
        return 1.0
    commandes = {x["id"]: racines_commande(x, [], plages=True) for x in conn.execute(
        """SELECT id, reference, numero_of FROM planning_entries
            WHERE id != ? AND (reference LIKE '%99%' OR numero_of LIKE '%99%')
              AND COALESCE(statut,'') != 'annule'""", (entree["id"],)).fetchall()}
    ids = [i for i, rs in commandes.items() if set(rs) & set(racines)]
    soeurs = conn.execute(
        f"""SELECT id, reference, numero_of, ref_produit FROM planning_entries
             WHERE id IN ({",".join("?" * len(ids))})""", ids).fetchall()
    if meme_article:
        art = _article(entree["ref_produit"])
        soeurs = [x for x in soeurs if _article(x["ref_produit"]) == art]
    if lignes_retenues:
        # Un créneau qui produit d'AUTRES lignes a ses propres factures. Un
        # créneau qui regroupe plusieurs commandes sans dire lesquelles de
        # leurs lignes ne prend rien à celui qui nomme les siennes :
        # « 9931675+996 » a produit la ligne 1 de 9931996, pas les 2, 3 et 4.
        def autres(x):
            citees = fiab.lignes_citees(x["reference"], x["numero_of"])
            return not citees & set(lignes_retenues) if citees else len(commandes[x["id"]]) > 1
        soeurs = [x for x in soeurs if not autres(x)]
    if not soeurs:
        return 1.0
    # Un créneau scindé porte la même référence que son parent : mêmes
    # saisies, à ne compter qu'une fois.
    vus = {tuple(sorted(dossiers_du_creneau(conn, entree)))}
    total = qte_produite
    for s in soeurs:
        cle = tuple(sorted(dossiers_du_creneau(conn, s)))
        if not cle or cle in vus:
            continue
        vus.add(cle)
        q = _f(_saisies(conn, list(cle))["qte_etiquettes"])
        if devis and meme_article:
            q = fiab.quantite_produite(conn, list(cle), q, devis, _quantite_of(conn, s["id"]))["qte"]
        total += q
    return qte_produite / total if total > 0 else 1.0


# ══════════════════════════════════════════════════════════════════
# Fiche
# ══════════════════════════════════════════════════════════════════

def fiche_rentabilite(conn, planning_entry_id: int, relire: bool = True, mauvais_prix: Optional[dict] = None) -> dict:
    """Tout ce que la fiche d'un dossier affiche. Lève LookupError si absent.

    Le réel se calcule toujours ; la comparaison au devis (`devis_etat == "ok"`)
    seulement s'il est validé, lisible et au bon prix. `mauvais_prix` : le
    contrôle de prix d'un premier passage, qui écarte ce devis.

    `relire=False` : ne JAMAIS ouvrir le classeur d'un devis dont les montants
    n'ont pas été lus (le tableau de bord, qui juge des dizaines de dossiers
    d'un coup, les fait lire en arrière-plan à la place)."""
    entree = conn.execute(
        """SELECT e.*, m.nom AS machine_nom FROM planning_entries e
             LEFT JOIN machines m ON m.id = e.machine_id WHERE e.id=?""",
        (planning_entry_id,),
    ).fetchone()
    if not entree:
        raise LookupError("Créneau du planning introuvable.")
    lien = conn.execute(
        "SELECT * FROM rent_links WHERE planning_entry_id=?", (planning_entry_id,)
    ).fetchone()
    devis = conn.execute("SELECT * FROM devis WHERE id=?", (lien["devis_id"],)).fetchone() \
        if lien and lien["devis_id"] else None

    tete = {
        "planning_entry_id": planning_entry_id,
        "reference": entree["reference"], "client": entree["client"],
        "machine": entree["machine_nom"], "statut": entree["statut"],
        "format": f"{_f(entree['format_l']):g} × {_f(entree['format_h']):g} mm"
                  if entree["format_l"] else "",
    }
    ch, present = None, False
    if devis:
        ch = devis_chiffrage.chiffrage_du_devis(conn, devis["id"])
        if ch is None and relire and devis_chiffrage.relire_depuis_fichier(conn, devis["id"]) is not None:
            conn.commit()
            ch = devis_chiffrage.chiffrage_du_devis(conn, devis["id"])
        present = devis_chiffrage.chemin_fichier(devis["fichier_chemin"]) is not None
        tete["devis"] = {"id": devis["id"], "fichier": devis["filename"], "date": devis["date_devis"],
                         "present": present}
    lisible = bool(ch) and ch["valeurs"].get("prix_vente") is not None
    devis_etat = seul.PRIX if mauvais_prix else seul.etat_du_devis(lien, devis, lisible)
    fiable = devis_etat == seul.FIABLE
    tete.update(devis_etat=devis_etat, a_lire=bool(devis) and ch is None and present)
    if not fiable:
        tete["devis_raison"] = seul.RAISONS[devis_etat] + (
            " : " + devis_chiffrage.pourquoi_sans_montants(ch, present) if devis_etat == seul.ILLISIBLE else ".")
    # Même format, même nombre d'étiquettes au mètre : un devis écarté pour son
    # prix sert encore à repérer une quantité mal saisie, à rien d'autre.
    devis_metre = devis

    params = rentabilite_parametres.lire(conn)
    v = ch["valeurs"] if fiable else {}
    laize_d = (_f(devis["laize"]) or None) if fiable else None
    calc_d = calcul_devis(v) if fiable else {}
    alertes: list[dict] = []

    # ── Saisies ───────────────────────────────────────────────────
    dossiers = dossiers_du_creneau(conn, entree)
    s = _saisies(conn, dossiers)
    calage, prod = _f(s["temps_calage_mn"]), _f(s["temps_production_mn"])
    # La durée qui compte pour le coût horaire est l'OCCUPATION de la machine
    # (sessions 01 → 89) : un nettoyage du four à colle ou une pause dans le
    # dossier immobilisent la machine autant qu'un arrêt. Tout ce qui n'est ni
    # calage ni production est rangé avec les arrêts.
    duree = max(_f(s.get("duree_totale_mn")), calage + prod + _f(s["temps_arret_mn"])
                + _f(s.get("temps_nettoyage_mn")))
    arret = max(0.0, duree - calage - prod)
    metrage = _f(s["metrage_ml"])
    qte_of = _quantite_of(conn, planning_entry_id)
    # Les saisies se vérifient entières ; ce qui revient à l'article s'en déduit.
    ma_part, nb_articles, of_commun = _part_des_saisies(conn, entree, dossiers, _f(s["qte_etiquettes"]))
    quantite = fiab.quantite_produite(conn, dossiers, _f(s["qte_etiquettes"]), devis_metre, of_commun or qte_of)
    if ma_part < 1.0:
        alertes.append({"niveau": "info", "message":
            f"{nb_articles} articles produits sous le même numéro de dossier : {ma_part * 100:.0f} % des quantités, des temps et "
            "de la matière reviennent à celui-ci, d'après les quantités des OF."})
        quantite = {**quantite, "qte": round(quantite["qte"] * ma_part)}
        calage, prod, arret, duree, metrage = (x * ma_part for x in (calage, prod, arret, duree, metrage))
    qte_prod = quantite["qte"]
    if quantite["cumuls"]:
        jours = ", ".join("/".join(reversed(c["date"].split("-"))) for c in quantite["cumuls"])
        alertes.append({"niveau": "info", "message":
            f"Quantité saisie en cumul le {jours} : {_milliers(qte_prod)} ex retenus au lieu de "
            f"{_milliers(quantite['saisie'])}. À corriger dans MyProd."})
    for e in quantite["estimees"]:
        if e.get("trop_faible"):
            jour = "/".join(reversed(e["date"].split("-")))
            pourquoi = f"sans doute saisis en {e['unite']}" if e.get("unite") else "estimés au compteur, comme l'OF le confirme"
            alertes.append({"niveau": "avertissement", "message":
                f"Quantité trop faible le {jour} : {_saisi(e['qte'])} ex pour {_milliers(_f(e['ml']))} m au compteur. "
                f"{_milliers(e['estime'])} ex retenus, {pourquoi}. À corriger dans MyProd."})
            continue
        alertes.append({"niveau": "avertissement", "message":
            f"Quantité saisie impossible le {'/'.join(reversed(e['date'].split('-')))} : {_milliers(e['qte'])} ex pour "
            f"{_milliers(_f(e['ml']))} m au compteur. {_milliers(e['estime'])} ex retenus à la place, estimés au compteur. "
            "À corriger dans MyProd."})
    if quantite["compteur_faux"]:
        alertes.append({"niveau": "avertissement", "message":
            f"Métrage impossible : {_milliers(metrage)} m au compteur pour {_milliers(qte_prod)} ex, alors que l'OF en demande "
            f"{_milliers(qte_of)}. Compteur à corriger dans MyProd."})
    elif quantite["impossible"] and not quantite["estimees"]:
        alertes.append({"niveau": "avertissement", "message":
            f"Quantité saisie impossible : {_milliers(qte_prod)} ex pour {_milliers(metrage)} m au compteur. "
            "À corriger dans MyProd."})
    if quantite["trop_faible"]:
        alertes.append({"niveau": "avertissement", "message":
            f"Quantité trop faible : {_saisi(qte_prod)} ex pour {_milliers(metrage)} m au compteur. "
            "À vérifier dans MyProd."})
    for e in quantite["en_retrait"]:
        alertes.append({"niveau": "avertissement", "message":
            f"Quantité à vérifier le {'/'.join(reversed(e['date'].split('-')))} : {_milliers(e['qte'])} ex pour "
            f"{_milliers(e['ml'])} m, soit {_milliers(e['au_metre'])} au mètre contre {_milliers(e['autres_au_metre'])} "
            "sur les autres passages. Des cartons ont pu être comptés comme des bobines. À vérifier dans MyProd."})
    if quantite["exces"]:
        e = quantite["exces"]
        alertes.append({"niveau": "avertissement", "message":
            f"Trop d'étiquettes pour les mètres produits : {_milliers(qte_prod)} ex pour {_milliers(e['ml'])} m, soit "
            f"{_milliers(e['au_metre'])} au mètre quand le devis en prévoit {_milliers(e['prevu_au_metre'])}. "
            "Quantité ou métrage à vérifier dans MyProd."})
    produit = (entree["statut"] == "termine") or _fin_saisie(conn, dossiers)

    # ── Matière ───────────────────────────────────────────────────
    conso = consommations_mystock(conn, planning_entry_id, dossiers)
    if ma_part < 1.0:
        conso = [{**c, **{x: round(c[x] * ma_part, 6) for x in ("quantite", "surface_m2", "valeur") if c[x] is not None}}
                 for c in conso]
    laize_r, surface_stock = _laize_et_surface(conso)
    matiere_eur = sum(c["valeur"] for c in conso if c["categorie"] in CATEGORIES_MATIERE)
    emballage_eur = sum(c["valeur"] for c in conso if c["categorie"] in CATEGORIES_EMBALLAGE)
    destocke = (str(entree["destockage"] or "") == "done") or bool(conso)
    if any(c["sans_prix"] for c in conso):
        alertes.append({"niveau": "avertissement",
                        "message": "Une matière déstockée n'a pas de prix dans MyStock : son coût compte pour zéro."})

    laize_ref = laize_r or laize_d or _f(entree["laize"]) or None
    surf_compteur = Fourchette.relative(metrage * laize_ref / 1000.0, params["fourchette_metrage_pct"]) \
        if (metrage > 0 and laize_ref) else None
    if quantite["compteur_faux"] and surface_stock:
        surf_compteur = None                        # le compteur est faux : MyStock fait foi
    surf_stock = Fourchette.relative(surface_stock, params["fourchette_matiere_pct"]) if surface_stock else None
    surface, croisement, ecart = croiser_surfaces(surf_compteur, surf_stock, params["ecart_croisement_pct"])
    if croisement == "incoherent":
        alertes.append({"niveau": "avertissement", "code": "ecart_surface",
                        "message": f"Compteur et MyStock s'écartent de {_pct(ecart)} sur la surface consommée : "
                                   "erreur de saisie probable. La fourchette retenue couvre les deux."})

    if surface_stock and matiere_eur > 0:
        prix_m2_r = matiere_eur / surface_stock
        source_matiere = "MyStock"
    elif not fiable:
        return {**tete, "etat": "sans_mesure", "dossiers": dossiers, "manque": ["matière déstockée"],
                "message": tete["devis_raison"] + " Matière pas encore déstockée non plus : son coût est inconnu, "
                           "le résultat ne peut pas être calculé."}
    else:
        prix_m2_r = prix_m2_retenu(v) or 0.0
        source_matiere = "estimé : compteur × prix du devis"
        if surface is not None:
            alertes.append({"niveau": "info",
                            "message": "Matière pas encore déstockée : coût estimé au métrage compteur et au prix du devis."})
    if surface is None:
        return {**tete, "etat": "sans_mesure", "dossiers": dossiers,
                "message": "Ni métrage compteur ni déstockage MyStock : rien à mesurer pour l'instant."}

    # ── Prix de vente ─────────────────────────────────────────────
    racines = racines_commande(entree, dossiers, plages=True)
    marche = bool(MARCHE_RE.search(str(entree["reference"] or "")))
    fact = factures_rvgi(racines, entree["ref_produit"], [entree["reference"], entree["numero_of"]])
    if fact and fact.get("racines"):
        racines = fact["racines"]
    racine = racines[0] if racines else None
    part = _part_de_commande(conn, entree, racines, qte_prod,
                             meme_article=bool(fact and fact.get("par_article")),
                             lignes_retenues=(fact or {}).get("lignes_retenues"), devis=devis_metre)
    qte_devis = _f(devis["qte_etiquettes"]) if fiable else 0.0
    facture = bool(fact and fact["montant"] > 0)
    prorata = 1.0
    # Le devis chiffre souvent plusieurs quantités : celle du classeur n'est
    # pas forcément celle de la commande.
    vendu = _commande(entree)
    palier = fiab.palier_retenu(
        paliers_du_devis(conn, devis["id"]) if fiable else [], qte_devis, _f(v["prix_vente"]) / qte_devis * 1000.0 if qte_devis else 0.0,
        vendu.get("prix") or [], max(qte_prod, _f((vendu.get("quantites") or {}).get("commande"))),
        _palier_confirme(conn, planning_entry_id)) if fiable else None
    # Lignes commandées, produites ici, pas encore facturées ou en partie.
    en_attente = []
    # « 9932869 + Stock » : ce qui dépasse la commande part en stock, il se
    # vendra. Le compter en gâche donnait −401 % (405 000 ex commandés,
    # 3 800 000 produits).
    pour_stock = bool(STOCK_RE.search(f"{entree['reference'] or ''} {entree['numero_of'] or ''}"))
    surplus = 0.0
    # Ni commande ni marché : produit pour le stock, aucune facture ne viendra.
    prix_estime = stock = None
    if not facture and not racines and qte_prod > 0 and not marche \
            and not marches(entree["reference"], entree["numero_of"]):
        stock = prix_facture_article(entree["ref_produit"], str(entree["planned_end"] or entree["updated_at"] or ""))
    if facture:
        pv, facturees = pv_au_produit(fact["montant"], fact["qte_ex"], part, qte_prod)
        source_pv = "facture RVGI" + (f" · {part * 100:.0f} % de la commande" if part < 0.999 else "")
        if facturees:
            source_pv += f" · ramenée à {qte_prod:,.0f} ex produits".replace(",", " ")
            alertes.append({"niveau": "info", "message":
                f"{facturees:,.0f} ex facturés pour {qte_prod:,.0f} produits : le surplus vient du stock "
                "ou d'un autre dossier, le prix de vente est ramené aux étiquettes produites.".replace(",", " ")})
        commande_ex = _f(fact.get("commande_ex")) or _f((vendu.get("quantites") or {}).get("article"))
        prevu = 0.0
        if commande_ex and not pour_stock and not marche:
            prevu = fiab.surplus_prevu(qte_prod, max(commande_ex, _f(fact["qte_ex"])) * part, qte_of)
            if prevu and fact["qte_ex"]:
                prix_mille = fact["montant"] / fact["qte_ex"] * 1000.0
                surplus = prevu
        if pour_stock and commande_ex:
            au_client = max(commande_ex, _f(fact["qte_ex"])) * part
            prix_mille = (fact["montant"] / fact["qte_ex"] * 1000.0 if fact["qte_ex"]
                          else (vendu.get("prix") or [0.0])[0])
            if qte_prod > au_client * 1.02 and prix_mille > 0:
                surplus = qte_prod - au_client
        if fact["qte_ex"] and qte_prod - surplus > fact["qte_ex"] * part * 1.02:
            en_attente = fact.get("a_facturer") or []
        if (marche or en_attente) and fact["qte_ex"] and qte_prod > 0:
            # Ce qui sera produit au-delà de la commande ne sera jamais facturé :
            # il reste compté en gâche, il ne baisse pas la part facturée.
            vendable = (min(qte_prod, fact["commande_ex"] * part + surplus)
                        if (en_attente and fact.get("commande_ex")) else qte_prod)
            prorata = min(1.0, (fact["qte_ex"] * part + surplus) / vendable)
        if surplus:
            pv += surplus * prix_mille / 1000.0
            jour = max((str(l.get("date_facture") or "") for l in fact["lignes"]), default="")
            prix_estime = {"prix_mille": round(prix_mille, 2), "date": jour, "surplus": round(surplus)}
            prix = f"{prix_mille:.2f}".replace(".", ",")
            source_pv += f" + {_milliers(surplus)} ex en stock"
            pourquoi = f"prévus par l'OF ({_milliers(qte_of)} ex)" if prevu else "produits pour le stock"
            alertes.append({"niveau": "info", "message":
                f"{_milliers(surplus)} ex {pourquoi}, au-delà des {_milliers(qte_prod - surplus)} de la commande : "
                f"comptés au prix de la commande, {prix} €/mille. Pas encore vendus."})
    elif stock:
        prix_estime = stock
        pv = stock["prix_mille"] * qte_prod / 1000.0
        le = "/".join(reversed(stock["date"].split("-")))
        prix = f"{stock['prix_mille']:.2f}".replace(".", ",")
        source_pv = f"estimé : {prix} €/mille facturés le {le}"
        alertes.append({"niveau": "info", "message":
            f"Dossier sans commande (production pour le stock) : prix de vente estimé à {prix} €/mille, le prix de la facture "
            f"{stock['facture']} du {le} pour le même article."})
    elif not fiable:
        prix_cde = vendu.get("prix") or []
        if len(prix_cde) != 1 or qte_prod <= 0:
            return {**tete, "etat": "sans_mesure", "dossiers": dossiers, "manque": ["facture"],
                    "message": tete["devis_raison"] + " Ni facture ni prix de commande dans RVGI : le prix de vente est inconnu, "
                               "le résultat ne peut pas être calculé."}
        pv = prix_cde[0] * qte_prod / 1000.0
        source_pv = "estimé : prix de la commande × quantité produite"
    else:
        base = min(qte_prod, qte_devis) if (qte_devis and not pour_stock) else qte_prod
        pv = _f(v["prix_vente"]) / qte_devis * base if qte_devis else _f(v["prix_vente"])
        if palier and qte_prod > 0:
            pv = palier["prix_mille"] * qte_prod / 1000.0
        source_pv = "estimé : prix du devis × quantité produite"
        if fact is None:
            alertes.append({"niveau": "info", "message": "Miroir RVGI absent : prix de vente estimé depuis le devis."})

    # ── Devis ramené à la quantité du dossier ─────────────────────
    calage_plein = (_f(devis["temps_calage_mn"]) + _f(devis["temps_calage_impression_mn"])) if fiable else 0.0
    if fiable and _f(v.get("temps_total_mn")) > 0:
        calage_plein = min(calage_plein, _f(v["temps_total_mn"]))
    lancement = _lancement(conn, entree, dossiers, devis if fiable else devis_metre, qte_prod, ma_part, calage, calage_plein)
    part_calage = lancement["part"] if lancement else 1.0
    calage_d = calage_plein * part_calage
    k = (qte_prod / qte_devis) if (qte_devis > 0 and qte_prod > 0) else 1.0
    if 0.9 <= k <= 1.1:
        k = 1.0
    vr = devis_ramene(v, k, calage_plein, part_calage)
    if part_calage < 1.0 and fiable:
        calc_d = calcul_devis(vr)
    if palier:
        vr = fiab.au_palier(vr, palier, qte_prod if k != 1.0 else qte_devis)
        calc_d = calcul_devis(vr)
        prix = f"{palier['prix_mille']:.2f}".replace(".", ",")
        alertes.append({"niveau": "info", "message":
            f"Devis à plusieurs prix : {prix} €/mille retenu, celui de {_milliers(palier['quantite'])} ex "
            f"({palier['raison']})."})
    if k != 1.0:
        # Le devis se compare à CE dossier : son calage pèse sur 460 800 ex,
        # pas sur les 4 960 000 chiffrés (96 €/h attendus, et non 380).
        calc_d = calcul_devis(vr)
        alertes.append({"niveau": "info",
                        "message": f"Devis chiffré pour {_milliers(qte_devis)} ex, dossier de "
                                   f"{_milliers(qte_prod)} ex : montants du devis ramenés à cette quantité."})

    if lancement and fiable and calage_plein > 0:
        alertes.append({"niveau": "info", "message":
            f"Le devis prévoit un seul calage ({_heures(calage_plein)}) pour {_milliers(lancement['qte'])} ex produits en "
            f"{lancement['nb']} dossiers : {_heures(calage_d)} comptés pour celui-ci, selon sa quantité."})

    # ── Postes annexes ────────────────────────────────────────────
    transport = transport_myexpe(conn, planning_entry_id, dossiers)
    # Ce qui n'est pas mesuré est repris du devis RAMENÉ à la ligne : une
    # commande en huit lignes ne paie qu'une fois son outil et ses clichés.
    annexes = {
        "outil": Fourchette.exacte(_f(vr.get("cout_outil"))),
        "encre": Fourchette.exacte(_f(vr.get("cout_encre"))),
        "cliche": Fourchette.exacte(_f(vr.get("cout_cliche"))),
        "emballage": Fourchette.exacte(emballage_eur if emballage_eur > 0 else _f(vr.get("cout_emballage"))),
        "transport": Fourchette.exacte(transport if transport is not None else _f(vr.get("cout_transport"))),
    }
    poids = {}
    if not fiable:
        poids = seul.poids_habituels(conn)
        annexes = seul.postes_estimes(poids, pv / prorata if prorata else pv, {
            "emballage": emballage_eur if emballage_eur > 0 else None, "transport": transport})
        if not poids:
            alertes.append({"niveau": "info", "message": "Outil, encre, clichés et autres postes non mesurés comptés à zéro : "
                                                         "trop peu de devis lus pour les estimer."})
        import config
        if devis is None and seul.quantite_douteuse(qte_prod, of_commun or qte_of, config.RENT_ECART_QTE_OF):
            alertes.append({"niveau": "avertissement", "message":
                f"{_milliers(qte_prod)} ex saisis pour un OF de {_milliers(of_commun or qte_of)} : quantité à vérifier dans MyProd."})

    entrees = EntreesReelles(
        prix_vente=pv, surface_m2=surface, prix_m2=prix_m2_r, couts_annexes=annexes,
        duree_mn=Fourchette.relative(duree, params["fourchette_duree_pct"]),
        calage_mn=calage, production_mn=prod, arret_mn=arret,
        frontiere_mn=params["fourchette_frontiere_mn"], prorata=prorata,
    )
    reel = calcul_reel(entrees) if duree > 0 else None
    if reel is None:
        alertes.append({"niveau": "avertissement", "message": "Aucun temps saisi : marge par heure machine non calculable."})
    if lancement and reel:
        # Sa marge par heure s'il avait porté sa juste part du calage réel.
        mn = duree - calage + lancement["part_calage_mn"]
        # À perte, « meilleur sans le calage » ne veut plus rien dire.
        mb = reel["marge_brute_pleine"]["probable"]
        lancement["cout_horaire"] = round(mb / mn * 60.0) if mn > 0 and mb > 0 else None
    seuils = {"mb_pct": params["seuil_mb_pct"], "cout_horaire": params["seuil_cout_horaire"]}
    vd = verdict(reel["mb_pct"] if reel else None, reel["cout_horaire"] if reel else None,
                 seuils["mb_pct"], seuils["cout_horaire"])
    vd_devis = {} if not fiable else verdict(
        {"bas": calc_d["mb_pct"], "probable": calc_d["mb_pct"], "haut": calc_d["mb_pct"]} if calc_d["mb_pct"] is not None else None,
        {"bas": calc_d["cout_horaire"], "probable": calc_d["cout_horaire"], "haut": calc_d["cout_horaire"]} if calc_d["cout_horaire"] is not None else None,
        seuils["mb_pct"], seuils["cout_horaire"])

    manque = [m for m, ok in (("production terminée", produit), ("matière déstockée", destocke),
                              ("facture", facture or bool(prix_estime))) if not ok]
    if en_attente:
        # Une seule commande : ses lignes. Plusieurs : leurs numéros.
        quoi, cle = ("ligne", "ligne") if len(racines) == 1 else ("commande", "numero")
        sans = list(dict.fromkeys(str(l[cle]) for l in en_attente if not l["facture"]))
        detail = []
        if sans:
            manque.append((f"facture de la {quoi} " if len(sans) == 1 else f"facture des {quoi}s ") + ", ".join(sans))
            detail.append(f"{quoi}{'s' if len(sans) > 1 else ''} {', '.join(sans)} sans facture")
        if any(l["facture"] for l in en_attente):
            manque.append("solde de la facture")
            detail += [f"{_milliers(l['facture'])} ex facturés sur {_milliers(_f(l['qte']))}" for l in en_attente if l["facture"]]
        alertes.append({"niveau": "info", "message":
            f"Commande facturée à {prorata * 100:.0f} % : {', '.join(detail)}. Coûts et heures ramenés à cette part."})
    provisoire = bool(manque) or prorata < 0.999
    if marche and prorata < 0.999:
        alertes.append({"niveau": "info",
                        "message": f"Marché facturé en plusieurs appels : {prorata * 100:.0f} % facturé, verdict provisoire."})
    if not marche and not en_attente and fact and fact["qte_ex"] and qte_prod - surplus > fact["qte_ex"] * part * 1.02:
        import config
        trop = (qte_prod - surplus) / max(fact["qte_ex"] * part, _f(fact.get("commande_ex")) * part) - 1.0
        if trop * 100.0 > config.RENT_EXCEDENT_INEXPLIQUE_PCT:
            alertes.append({"niveau": "avertissement", "message":
                f"{_milliers(qte_prod - surplus)} ex produits pour {_milliers(fact['qte_ex'] * part)} facturés, sans que l'OF "
                f"({_milliers(qte_of) + ' ex' if qte_of else 'quantité inconnue'}) l'explique : l'excédent est compté en gâche. "
                "Quantité à vérifier dans MyProd, ou étiquettes parties en stock."})
        else:
            alertes.append({"niveau": "info",
                            "message": "Production supérieure à la quantité facturée : l'excédent est compté en gâche."})

    # ── Le bon devis ? ────────────────────────────────────────────
    # `relire` : fiche ouverte à l'écran. Le tableau de bord n'a pas besoin du
    # devis de remplacement, seulement de l'alerte.
    prix_devis = mauvais_prix or (rentabilite_prix.controle(
        conn, planning_entry_id, devis, rentabilite_prix.prix_vendu(entree, dossiers, fact, stock, vendu), chercher=relire)
        if fiable else None)
    if fiable and prix_devis and prix_devis["alerte"]:
        # Ce n'est pas le devis de ce dossier : le réel se refait sans lui.
        return fiche_rentabilite(conn, planning_entry_id, relire, mauvais_prix=prix_devis)
    if fiable and prix_devis and prix_devis["confirme"]:
        alertes.append({"niveau": "info", "message": prix_devis["message"]})

    cascade_mb = cascade_marge(vr, laize_d or laize_ref, entrees, laize_ref) if (reel and fiable) else []
    cascade_eh = cascade_cout_horaire(vr, calage_d, entrees) if (reel and fiable) else []
    pv_redevise = redevise_laize(vr, laize_d, laize_r) if (laize_d and laize_r and abs(laize_r - laize_d) > 0.5) else None

    # Un résultat hors norme dit un rattachement faux, pas une rentabilité.
    import config
    hors_norme = []
    if reel and reel.get("mb_pct"):
        p = reel["mb_pct"]["probable"]
        if p < config.RENT_PLAUSIBLE_MB_MIN or p > config.RENT_PLAUSIBLE_MB_MAX:
            hors_norme.append(f"marge brute de {_pct(p)}")
    if reel and reel.get("cout_horaire") and reel["cout_horaire"]["probable"] > config.RENT_PLAUSIBLE_COUT_HORAIRE_MAX:
        hors_norme.append(f"marge par heure machine de {_milliers(reel['cout_horaire']['probable'])} €/h")
    if hors_norme:
        alertes.insert(0, {"niveau": "avertissement",
                           "message": "Résultat hors norme (" + ", ".join(hors_norme) + ") : vérifier la facture "
                                      "et la matière rattachées à ce dossier."})

    # Un dossier n'est COMPLET que si l'on est sûr de son résultat : aucun
    # avertissement (compteur et MyStock qui divergent, matière sans prix,
    # temps absent, résultat hors norme). Sinon il est « à vérifier » : listé,
    # jamais compté ni placé sur le nuage. Un provisoire reste provisoire,
    # il n'est de toute façon pas encore jugé. Sauf résultat hors norme ou quantité
    # qui contredit les mètres : attendre la facture ne corrigera pas la saisie.
    raisons = [a["message"] for a in alertes if a.get("niveau") == "avertissement"]
    if hors_norme or quantite["en_retrait"] or quantite["exces"]:
        etat = "a_verifier"
    elif provisoire:
        etat = "provisoire"
    elif raisons:
        etat = "a_verifier"
    else:
        etat = "complet"

    controle = dict(
        valeurs=v, ramene=vr, sources=ch["sources"] if fiable else {}, k=k, qte_devis=qte_devis, qte_prod=qte_prod,
        laize_devis=laize_d, prix_m2_devis=prix_m2_retenu(v), prix_vente=pv, source_pv=source_pv,
        nature_pv="mesure" if facture else "estime", surface_m2=surface.probable, prix_m2=prix_m2_r,
        source_matiere=source_matiere, matiere_mesuree=source_matiere == "MyStock",
        matiere_stock=matiere_eur, surface_stock=surface_stock,
        surface_compteur=surf_compteur.probable if surf_compteur else None,
        palier=palier, quantite=quantite,
        annexes={n: f.probable for n, f in annexes.items()},
        mesures={n for n, ok in (("emballage", emballage_eur > 0), ("transport", transport is not None)) if ok},
        prorata=prorata, poids=None if fiable else poids)
    verification = rentabilite_verification.construire(**controle, duree_mn=duree)
    # Le détail à déplier. Le tableau de bord juge des dizaines de dossiers
    # d'un coup et n'en montre rien : il s'en passe.
    if relire:
        verification["factures"] = rentabilite_verification.facture_en_clair((fact or {}).get("lignes"))
        verification["temps"] = rentabilite_verification.temps_par_dossier(
            dossiers, lambda d: s if len(dossiers) == 1 else _saisies(conn, d))
        production = rentabilite_verification.recap_production(conn, dossiers, quantite["estimees"])
        production["devis"] = {"calage_mn": round(calage_d, 1),
                               "production_mn": round(max(0.0, _f(vr.get("temps_total_mn")) - calage_d), 1)} if fiable else None
        production["of"] = qte_of or None
        production["retenue"] = round(qte_prod)
    else:
        production = None

    # Sans devis fiable, les colonnes « devisé » restent vides et rien ne se compare.
    lignes = [] if not fiable else [
        _ligne("Laize", laize_d, laize_r, "mm", "exacte", "bobines sorties MyStock" if laize_r else "non mesurée"),
        _ligne("Prix matière", prix_m2_retenu(v), prix_m2_r, "€/m²", "exact", source_matiere, 4),
        _ligne("Métrage", _f(vr.get("metrage_total_ml")), metrage, "ml",
               f"± {params['fourchette_metrage_pct']:g} %", "compteur machine"),
        _ligne("Surface consommée", (_f(vr.get("metrage_total_ml")) * laize_d / 1000.0) if laize_d else None,
               surface.probable, "m²", f"{surface.bas:,.0f} – {surface.haut:,.0f}".replace(",", " "),
               {"coherent": f"compteur et MyStock à {_pct(ecart)}", "incoherent": f"écart compteur / MyStock {_pct(ecart)}",
                "compteur_seul": "compteur seul", "mystock_seul": "MyStock seul"}.get(croisement, "")),
        _ligne("Coût matière", _f(vr.get("cout_matiere")), surface.probable * prix_m2_r, "€",
               f"{surface.bas * prix_m2_r:,.0f} – {surface.haut * prix_m2_r:,.0f}".replace(",", " "), source_matiere),
        _ligne("Durée totale", _f(vr.get("temps_total_mn")), duree, "mn",
               f"± {params['fourchette_duree_pct']:g} %", "saisies MyProd"),
        _ligne("dont calage", calage_d, calage, "mn", f"± {params['fourchette_frontiere_mn']:g} mn",
               "passage calage → production incertain"),
        _ligne("dont production", _f(vr.get("temps_total_mn")) - calage_d, prod, "mn",
               f"± {params['fourchette_frontiere_mn']:g} mn", "passage calage → production incertain"),
        _ligne("dont arrêts, nettoyage, autres", None, arret, "mn", "", "saisies MyProd"),
        _ligne("Quantité", qte_devis, qte_prod, "ex", "", "saisies MyProd"),
        _ligne("Prix de vente", _f(vr.get("prix_vente")), pv, "€", "exact", source_pv),
        _ligne("Emballage", _f(vr.get("cout_emballage")), annexes["emballage"].probable, "€", "exact",
               "sorties MyStock" if emballage_eur > 0 else "repris du devis · non mesuré"),
        _ligne("Transport", _f(vr.get("cout_transport")), annexes["transport"].probable, "€", "exact",
               "prix retenu MyExpé" if transport is not None else "repris du devis · non mesuré"),
        _ligne("Outil, encre, cliché", sum(_f(vr.get(c)) for c in ("cout_outil", "cout_encre", "cout_cliche")),
               sum(annexes[k].probable for k in ("outil", "encre", "cliche")), "€", "exact",
               "repris du devis · non mesuré"),
    ]
    def comparer(parametres, cascade):
        if not fiable:
            return {}
        return {**rentabilite_comparaison.construire(
            parametres, cascade_mb, cascade, prorata=prorata, prix_vente=(_f(vr.get("prix_vente")), pv / prorata),
            annexes=(sum(_f(vr.get(c)) for c in POSTES_DIRECTS if c != "cout_matiere"),
                     sum(a.probable for a in annexes.values()))),
            "eloigne": rentabilite_comparaison.quantite_eloignee(qte_devis, lancement["qte"] if lancement else qte_prod)}
    comparaison = comparer(lignes, cascade_eh)

    fiche = {
        **tete,
        "etat": etat,
        "hors_norme": hors_norme,
        "raisons": raisons,
        # Seul doute : compteur contre MyStock. La fourchette couvre les deux.
        "imprecis": etat == "a_verifier" and all(a.get("code") == "ecart_surface" for a in alertes
                                                 if a.get("niveau") == "avertissement"),
        "ramene": round(k, 4),
        "manque": manque,
        "prix_estime": prix_estime,
        "production": production,
        "marche": marche,
        "dossiers": dossiers,
        "racine": racine,
        "racines": racines,
        "quantite": quantite,
        "palier": palier,
        "devis_ramene": {"prix_vente": round(_f(vr.get("prix_vente")), 2)} if fiable else None,
        "agregat": {"palier": palier, "prix_vente": round(pv, 2), "qte": qte_prod, "devis_id": devis["id"] if fiable else None,
                    "qte_devis": qte_devis, "calage_devis_mn": calage_plein,
                    "surface_m2": round(surface.probable, 1)},
        "seuils": seuils,
        "devis_calcul": calc_d,
        "devis_verdict": vd_devis,
        "controle_devis_ok": _controle_ok(controler_devis(v, laize_d, params["tolerance_controle_pct"])) if fiable else None,
        "reel": reel,
        "verdict": vd,
        "cascade_marge": cascade_mb,
        "cascade_cout_horaire": cascade_eh,
        "redevise": {"prix_vente": round(pv_redevise, 2),
                     "non_refacture": round(pv_redevise - _f(vr["prix_vente"]), 2)} if pv_redevise else None,
        "parametres": lignes,
        "comparaison": comparaison,
        "prix_devis": prix_devis,
        "partage": {"articles": nb_articles, "part": round(ma_part, 4)} if ma_part < 1.0 else None,
        "lancement": lancement,
        "consommations": conso,
        "verification": verification,
        "factures": (fact or {}).get("lignes", []),
        "alertes": alertes,
    }
    fiche["temps_mn"] = {"calage": _f(getattr(calage, "probable", calage)), "production": _f(getattr(prod, "probable", prod))}
    fiche["repartition"] = rentabilite_repartition.lignes(
        rentabilite_repartition.du_dossier(fiche), pv, _f(((reel or {}).get("marge_brute") or {}).get("probable")))
    if fiable:
        fiche["devis_repartition"] = rentabilite_repartition.du_devis(vr, calage_d)
        fiche["repartition_devis"] = rentabilite_repartition.lignes(
            fiche["devis_repartition"], _f((calc_d or {}).get("prix_vente")), _f((calc_d or {}).get("marge_brute")))

    # ── Le même dossier avec sa juste part du calage ──────────────
    # Tout ce qui dépend des heures, et rien d'autre : la page passe de l'une à
    # l'autre lecture sans relancer le calcul. L'état (complet, à vérifier) se
    # juge sur la mesure, il est donc le même dans les deux.
    if lancement and reel and abs(lancement["part_calage_mn"] - calage) >= 0.5:
        part = lancement["part_calage_mn"]
        mn = duree - calage + part
        entrees_r = replace(entrees, duree_mn=Fourchette.relative(mn, params["fourchette_duree_pct"]), calage_mn=part)
        reel_r = calcul_reel(entrees_r)
        eh_r = cascade_cout_horaire(vr, calage_d, entrees_r) if fiable else []
        autres = {"Durée totale": mn, "dont calage": part}
        lignes_r = [{**l, "reel": round(autres[l["parametre"]]), "source": "calage réparti entre les dossiers"}
                    if l["parametre"] in autres else l for l in lignes]
        verif_r = {**verification, **rentabilite_verification.construire(**controle, duree_mn=mn)}
        for l in verif_r["lignes"]:
            if l["cle"] == "heures":
                l["source"] = f"saisies MyProd, avec {_heures(part)} de calage au lieu de {_heures(calage)}"
        repartie = {"reel": reel_r, "verification": verif_r, "parametres": lignes_r, "cascade_cout_horaire": eh_r,
                    "verdict": verdict(reel_r["mb_pct"], reel_r["cout_horaire"], seuils["mb_pct"], seuils["cout_horaire"]),
                    "comparaison": comparer(lignes_r, eh_r), "temps_mn": {**fiche["temps_mn"], "calage": part}}
        repartie["repartition"] = rentabilite_repartition.lignes(
            rentabilite_repartition.du_dossier({**fiche, **repartie}), pv,
            _f((reel_r.get("marge_brute") or {}).get("probable")))
        fiche["reparti"] = repartie
    return fiche


def _saisi(q: float) -> str:
    """La quantité telle qu'elle a été tapée : « 1,8 », pas « 2 »."""
    return _milliers(q) if float(q).is_integer() else f"{q:g}".replace(".", ",")


def _milliers(n) -> str:
    try:
        return f"{float(n):,.0f}".replace(",", " ")
    except (TypeError, ValueError):
        return str(n)


def _heures(mn) -> str:
    m = round(_f(mn))
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d}"


def _pct(v) -> str:
    """18.74 → « 18,7 % »."""
    return f"{float(v or 0):.1f}".replace(".", ",") + " %"


def _controle_ok(controles: list[dict]) -> Optional[bool]:
    return all(c["ok"] for c in controles) if controles else None


def _ligne(nom, devis, reel, unite, fourchette, source, decimales=0) -> dict:
    modifie = (devis is not None and reel is not None and devis != 0
               and abs(float(reel) - float(devis)) / abs(float(devis)) > 0.02
               and nom in ("Laize", "Prix matière", "Transport"))
    return {
        "parametre": nom, "unite": unite,
        "devis": round(float(devis), decimales) if devis is not None else None,
        "reel": round(float(reel), decimales) if reel is not None else None,
        "fourchette": fourchette, "source": source, "modifie": modifie,
    }


# ══════════════════════════════════════════════════════════════════
# Tableau de bord
# ══════════════════════════════════════════════════════════════════

PERIODES = ("ouvres7", "last30", "last90", "thisYear", "all")
PERIODE_DEFAUT = "ouvres7"
JOURS_OUVRES_RECENTS = 7


def jour_ouvre(d, machines, off, explicite, samedis) -> bool:
    """L'usine est ouverte ce jour-là si AU MOINS UNE machine tourne.

    Mêmes règles que le planning (`list_day_work`) et que la normalisation
    des besoins matières : dimanche fermé ; samedi ouvert seulement sur
    exception explicite ou `planning_config.samedi_travaille` ; lundi à
    vendredi ouverts sauf jour off (`planning_holidays`) ou exception à 0.
    """
    cle = d.isoformat()
    ex = explicite.get(cle, {})
    if d.weekday() == 6:
        return False
    if d.weekday() == 5:
        an, sem, _ = d.isocalendar()
        cfg = samedis.get(f"{an}-W{sem:02d}", set())
        return any(ex.get(m, 1 if m in cfg else 0) == 1 and m not in off.get(cle, ()) for m in machines)
    return any(ex.get(m, 1) == 1 and m not in off.get(cle, ()) for m in machines)


def debut_jours_ouvres(conn, n: int, aujourd_hui=None):
    """Premier jour de la fenêtre des `n` derniers jours ouvrés, aujourd'hui compris.

    Calendrier lu dans le planning (jours off, exceptions, samedis travaillés).
    Sur une base sans machine ni calendrier, les jours de semaine comptent.
    """
    from datetime import date, timedelta
    j = aujourd_hui or date.today()
    plancher = j - timedelta(days=n * 3 + 21)
    machines, off, explicite, samedis = [0], {}, {}, {}
    try:
        ids = [int(r[0]) for r in conn.execute("SELECT id FROM machines").fetchall()]
        if ids:
            machines = ids
        for r in conn.execute("SELECT machine_id, date FROM planning_holidays "
                              "WHERE COALESCE(is_off,1)=1 AND date BETWEEN ? AND ?",
                              (plancher.isoformat(), j.isoformat())).fetchall():
            off.setdefault(str(r[1])[:10], set()).add(int(r[0]))
        for r in conn.execute("SELECT machine_id, date, is_worked FROM planning_day_worked "
                              "WHERE date BETWEEN ? AND ?", (plancher.isoformat(), j.isoformat())).fetchall():
            explicite.setdefault(str(r[1])[:10], {})[int(r[0])] = int(r[2] or 0)
        for r in conn.execute("SELECT machine_id, semaine, samedi_travaille FROM planning_config").fetchall():
            if int(r[2] or 0) == 1:
                samedis.setdefault(str(r[1]), set()).add(int(r[0]))
    except Exception:
        pass
    d, vus = j, 0
    while d >= plancher:
        if jour_ouvre(d, machines, off, explicite, samedis):
            vus += 1
            if vus >= n:
                return d
        d -= timedelta(days=1)
    return plancher


def bornes_periode(periode: str, aujourd_hui=None, conn=None) -> tuple[Optional[str], Optional[str]]:
    """`(du, au)` en AAAA-MM-JJ ; `(None, None)` pour « tout »."""
    from datetime import date, timedelta
    j = aujourd_hui or date.today()
    if periode == "ouvres7":
        if conn is None:
            return (j - timedelta(days=9)).isoformat(), j.isoformat()
        return debut_jours_ouvres(conn, JOURS_OUVRES_RECENTS, j).isoformat(), j.isoformat()
    if periode == "last90":
        return (j - timedelta(days=89)).isoformat(), j.isoformat()
    if periode == "thisYear":
        return date(j.year, 1, 1).isoformat(), j.isoformat()
    if periode == "all":
        return None, None
    return (j - timedelta(days=29)).isoformat(), j.isoformat()


def resume_fiche(f: dict, date_fin: Optional[str] = None) -> dict:
    """Ce qu'une ligne du tableau de bord garde d'une fiche.

    `date_fin` (AAAA-MM-JJ) range le dossier dans la vue temporelle ; `heures`
    et `marge_brute` servent aux moyennes PONDÉRÉES d'une période (Σ MB ÷ Σ PV,
    Σ MB ÷ Σ heures) : une moyenne de pourcentages donnerait au dossier de
    2 000 € le même poids qu'à celui de 80 000 €.
    """
    reel = f.get("reel") or {}
    d = f.get("devis_calcul") or {}
    r = f.get("reparti")
    reparti = {"verdict": r["verdict"], "cout_horaire": r["reel"].get("cout_horaire"),
               "heures": (r["reel"].get("heures") or {}).get("probable"), "heures_f": r["reel"].get("heures"),
               "cascade_cout_horaire": r["cascade_cout_horaire"],
               "repartition": rentabilite_repartition.du_dossier({**f, **r})} if r else None
    return {
        "reparti": reparti,
        "planning_entry_id": f.get("planning_entry_id"),
        "date": (date_fin or "")[:10] or None,
        "heures": (reel.get("heures") or {}).get("probable"),
        "reference": f.get("reference"), "client": f.get("client"),
        "machine": f.get("machine"), "format": f.get("format"),
        "etat": f.get("etat"), "manque": f.get("manque") or [],
        "devis_etat": f.get("devis_etat"), "message": f.get("message"),
        "prix_estime": f.get("prix_estime"),
        "verdict": f.get("verdict") or {},
        "mb_pct": reel.get("mb_pct"), "cout_horaire": reel.get("cout_horaire"),
        "marge_brute": (reel.get("marge_brute") or {}).get("probable"),
        "prix_vente": reel.get("prix_vente"),
        "devis_mb_pct": d.get("mb_pct"), "devis_cout_horaire": d.get("cout_horaire"),
        "devis_prix_vente": d.get("prix_vente"),
        "devis_eloigne": (f.get("comparaison") or {}).get("eloigne"),
        "cascade_pv": (f.get("devis_ramene") or {}).get("prix_vente"),
        "modifies": [l["parametre"] for l in (f.get("parametres") or []) if l.get("modifie")],
        "cascade_marge": f.get("cascade_marge") or [],
        "cascade_cout_horaire": f.get("cascade_cout_horaire") or [],
        "alertes": len(f.get("alertes") or []),
        "hors_norme": f.get("hors_norme") or [],
        "raisons": f.get("raisons") or [],
        "imprecis": bool(f.get("imprecis")),
        "commande": cle_commande(f),
        "agregat": f.get("agregat"), "qte": (f.get("agregat") or {}).get("qte"),
        "heures_f": (reel.get("heures") or None),
        "marge_brute_f": (reel.get("marge_brute") or None),
        "devis_id": (f.get("devis") or {}).get("id") or f.get("devis_id"),
        "repartition": rentabilite_repartition.du_dossier(f),
        "devis_repartition": f.get("devis_repartition"), "devis_heures": d.get("heures"),
    }


# ── Une commande, plusieurs dossiers de production ───────────────
# Une commande est souvent produite en plusieurs dossiers (une ligne par
# article, un changement de cliché entre chaque) : le gros du calage tombe sur
# le premier, qui paraît ruineux, et les suivants paraissent trop beaux. Le
# tableau de bord juge donc la COMMANDE : sommes des prix, marges et heures,
# et devis ramené UNE fois à la quantité totale.
LIGNE_RE = re.compile(r"\s*(?:[-–/]\s*)?(?:l|ligne)\s*\d+\s*$", re.IGNORECASE)


def cle_commande(f: dict) -> str:
    racines = f.get("racines") or []
    if racines:
        return "+".join(sorted(racines))
    ref = LIGNE_RE.sub("", str(f.get("reference") or "")).strip().lower()
    return ref or f"creneau-{f.get('planning_entry_id')}"


def _ff(d: Optional[dict]) -> Optional[Fourchette]:
    return Fourchette(d["bas"], d["probable"], d["haut"]) if d else None


def _devis_commande(conn, membres: list[dict]) -> Optional[dict]:
    """PV, MB et heures devisés de la commande : chaque devis ramené une fois
    à la quantité produite de ses lignes, calage compté une fois."""
    par_devis: dict[int, list[dict]] = {}
    for m in membres:
        a = m.get("agregat") or {}
        if a.get("devis_id"):
            par_devis.setdefault(int(a["devis_id"]), []).append(a)
    pv = mb = h = 0.0
    eloigne = None
    parts = []
    for did, lignes in par_devis.items():
        ch = devis_chiffrage.chiffrage_du_devis(conn, did)
        if not ch or ch["valeurs"].get("prix_vente") is None:
            return None
        qte = sum(_f(a["qte"]) for a in lignes)
        qd = _f(lignes[0]["qte_devis"])
        eloigne = eloigne or rentabilite_comparaison.quantite_eloignee(qd, qte)
        k = (qte / qd) if (qd > 0 and qte > 0) else 1.0
        if 0.9 <= k <= 1.1:
            k = 1.0
        vr = devis_ramene(ch["valeurs"], k, _f(lignes[0]["calage_devis_mn"]))
        if any(a.get("palier") for a in lignes) and qd > 0 and qte > 0:
            mille = _f(ch["valeurs"]["prix_vente"]) / qd * 1000.0
            vr["prix_vente"] = sum(_f(a["qte"]) * _f((a.get("palier") or {}).get("prix_mille") or mille)
                                   for a in lignes) / 1000.0 * (qd * k / qte)
        c = calcul_devis(vr)
        parts.append(rentabilite_repartition.du_devis(vr, lignes[0]["calage_devis_mn"]))
        pv += c["prix_vente"]; mb += c["marge_brute"]; h += c["heures"]
    if pv <= 0:
        return None
    return {"prix_vente": pv, "marge_brute": mb, "mb_pct": mb / pv * 100.0,
            "cout_horaire": (mb / h) if h > 0 else None, "eloigne": eloigne,
            "heures": h, "repartition": rentabilite_repartition.somme(parts)}


# Sans numéro de commande, le nom seul ne suffit pas : « Stock 1153/0027 » est
# relancé d'une année sur l'autre. Les dossiers d'une commande se suivent.
MEME_LANCEMENT_JOURS = 30


def lancements(cle: str, dossiers: list[dict]) -> list[list[dict]]:
    """Les dossiers d'une même clé, séparés quand le nom a resservi plus tard."""
    if COMMANDE_RE.match(str(cle or "")):
        return [dossiers]
    groupes: list[list[dict]] = []
    precedent = None
    for d in sorted(dossiers, key=lambda x: x.get("date") or ""):
        try:
            jour = datetime.strptime(str(d.get("date") or ""), "%Y-%m-%d")
        except ValueError:
            jour = None
        if groupes and (jour is None or precedent is None or (jour - precedent).days <= MEME_LANCEMENT_JOURS):
            groupes[-1].append(d)
        else:
            groupes.append([d])
        precedent = jour or precedent
    return groupes


def _hors_calcul(m: dict) -> bool:
    """Ni devis fiable, ni de quoi mesurer le réel : rien à afficher."""
    return m.get("etat") == "sans_mesure" and m.get("devis_etat") not in (None, FIABLE)


def par_commande(conn, lignes: list[dict], seuils: dict) -> list[dict]:
    """Les résumés de dossiers regroupés par commande, au même format.

    Complète si TOUS ses dossiers le sont ; à vérifier dès qu'un l'est ;
    provisoire sinon, avec la liste de ce qui manque. Un dossier impossible à
    mesurer (`hors_calcul`) la laisse provisoire : Marché 798 - L2 portait le
    calage, sans lui la commande affichait 928 €/h. Elle ne se compare au devis
    que si TOUS ses dossiers ont le leur."""
    groupes: dict[str, list[dict]] = {}
    for l in lignes:
        groupes.setdefault(l.get("commande") or f"creneau-{l['planning_entry_id']}", []).append(l)
    out = []
    par_lancement = [(c, g) for c, d in groupes.items() for g in lancements(c, d)]
    for cle, tous in lancement_commun.reunir(par_lancement):
        hors = sorted((m for m in tous if _hors_calcul(m)), key=lambda m: m.get("fin") or "", reverse=True)
        ms = sorted((m for m in tous if not _hors_calcul(m)), key=lambda x: (x.get("date") or "", x.get("reference") or ""))
        if not ms:
            continue
        hors_calcul = [{"planning_entry_id": m["planning_entry_id"], "reference": m["reference"], "machine": m.get("machine"),
                        "date": m.get("date"), "manque": m.get("manque") or []} for m in hors]
        a_mesurer = ["de quoi mesurer " + ", ".join(str(m["reference"]) for m in hors)] if hors else []
        devis_etat = pire({m.get("devis_etat") for m in tous})
        if len(ms) == 1:
            seul_dossier = {**ms[0], "nb_dossiers": 1, "membres": [], "hors_calcul": hors_calcul}
            if hors:
                seul_dossier["manque"] = [*(ms[0].get("manque") or []), *a_mesurer]
                if ms[0]["etat"] == "complet":
                    seul_dossier["etat"] = "provisoire"
            out.append(seul_dossier)
            continue
        affiches, ms = ms, [lancement_commun.mesuree(m) for m in ms]
        etats = {m["etat"] for m in ms}
        etat = "a_verifier" if "a_verifier" in etats else ("complet" if etats == {"complet"} else "provisoire")
        if hors and etat == "complet":
            etat = "provisoire"
        manque = sorted({x for m in ms for x in (m.get("manque") or [])}) + a_mesurer
        if etat == "provisoire" and not manque:
            manque = ["un dossier de la commande à juger"]
        mesurables = [m for m in ms if m.get("marge_brute_f") and m.get("heures_f") and m.get("agregat")]
        mb_pct = eh = mbf = None
        pv = None
        if mesurables:
            mbf = sum((_ff(m["marge_brute_f"]) for m in mesurables), Fourchette.exacte(0))
            hf = sum((_ff(m["heures_f"]) for m in mesurables), Fourchette.exacte(0))
            pv = sum(_f(m["agregat"]["prix_vente"]) for m in mesurables)
            mb_pct = mbf.en_pct_de(pv).dict() if pv else None
            eh = mbf.divise_par(hf).dict() if hf.bas > 0 else None
            heures = hf.probable
        else:
            heures = None
        dv = _devis_commande(conn, ms) if devis_etat is None else None
        tot_h = sum(_f(m.get("heures")) for m in ms) or 1.0
        cascade_eh: dict[str, dict] = {}
        cascade_mb: dict[str, dict] = {}
        for m in ms if dv else []:
            for e in m.get("cascade_marge") or []:
                c = cascade_mb.setdefault(e["cause"], {**e, "valeur": 0.0})
                c["valeur"] += _f(e.get("valeur"))
            for e in m.get("cascade_cout_horaire") or []:
                c = cascade_eh.setdefault(e["cause"], {**e, "valeur": 0.0})
                c["valeur"] += _f(e.get("valeur")) * _f(m.get("heures")) / tot_h
        tete = ms[0]
        machines = sorted({m["machine"] for m in ms if m.get("machine")})
        out.append({
            "planning_entry_id": tete["planning_entry_id"],
            "commande": cle,
            "date": max((m.get("date") or "") for m in ms) or None,
            "fin": max((m.get("fin") or "") for m in ms) or None,
            "heures": heures,
            "reference": cle.replace("+", " · ") if cle[:2] == "99" else tete.get("reference"),
            "client": tete.get("client"), "machine": " · ".join(machines), "format": tete.get("format"),
            "etat": etat, "manque": manque,
            "devis_etat": devis_etat or FIABLE, "hors_calcul": hors_calcul,
            "prix_estime": next((m["prix_estime"] for m in ms if m.get("prix_estime")), None),
            "verdict": verdict(mb_pct, eh, seuils["mb_pct"], seuils["cout_horaire"]) if (mb_pct and eh) else {},
            "mb_pct": mb_pct, "cout_horaire": eh,
            "marge_brute": round(mbf.probable, 2) if mbf else None,
            "prix_vente": round(pv, 2) if pv else None,
            "devis_mb_pct": round(dv["mb_pct"], 2) if dv else None,
            "devis_cout_horaire": round(dv["cout_horaire"], 1) if dv and dv["cout_horaire"] is not None else None,
            "devis_prix_vente": round(dv["prix_vente"], 2) if dv else None,
            "devis_eloigne": dv["eloigne"] if dv else None,
            "devis_repartition": dv["repartition"] if dv else None,
            "devis_heures": round(dv["heures"], 3) if dv else None,
            "modifies": sorted({x for m in ms for x in (m.get("modifies") or [])}),
            "cascade_marge": list(cascade_mb.values()),
            "cascade_pv": sum(_f(m.get("cascade_pv")) for m in ms) or None,
            "cascade_cout_horaire": list(cascade_eh.values()),
            "alertes": sum(m.get("alertes") or 0 for m in ms),
            "hors_norme": [x for m in ms for x in (m.get("hors_norme") or [])],
            "raisons": [x for m in ms for x in (m.get("raisons") or [])],
            "surface_m2": sum(_f((m.get("agregat") or {}).get("surface_m2")) for m in ms),
            "qte": sum(_f(m["agregat"].get("qte")) for m in mesurables),
            "nb_dossiers": len(ms),
            "repartition": rentabilite_repartition.somme([m.get("repartition") for m in mesurables]),
            "membres": affiches,
        })
    for c in out:
        c["prix_attendu"] = facture_seule_manquante(c)
        c["resultat_sur"] = resultat_sur(c)
    return out


def resultat_sur(c: dict) -> bool:
    """« À vérifier » pour le seul écart compteur / MyStock, mais du même côté
    des seuils avec l'une ou l'autre mesure : la fourchette couvre les deux.
    Dessinée en creux dans le graphique des commandes, jamais dans les totaux."""
    dossiers = c.get("membres") or [c]
    return bool(c.get("etat") == "a_verifier" and not c.get("hors_calcul") and not c.get("manque")
                and all(m.get("etat") == "complet" or m.get("imprecis") for m in dossiers)
                and c.get("mb_pct") and c.get("cout_horaire")
                and (c.get("verdict") or {}).get("global") in ("reussi", "sous_seuil"))


def facture_seule_manquante(c: dict) -> bool:
    """Tout est mesuré, il ne manque que la facture : le prix estimé suffit à
    situer la commande dans les graphiques.

    Rejoué le 29/12/2026 sur 23 dossiers complets privés de leur facture : 22 à
    moins de 2 points de marge, aucun ne change de côté du seuil. L'inverse d'une
    matière pas encore déstockée (6 bascules sur 19) ou d'un avertissement : ces
    commandes-là restent hors des graphiques."""
    return bool(c.get("etat") == "provisoire" and c.get("manque") == ["facture"] and not c.get("raisons")
                and not c.get("hors_calcul") and c.get("mb_pct") and c.get("cout_horaire")
                and (c.get("verdict") or {}).get("global"))


def _mediane(v: list[float]) -> Optional[float]:
    if not v:
        return None
    k = len(v) // 2
    return v[k] if len(v) % 2 else (v[k - 1] + v[k]) / 2


def _causes(lignes: list[dict], cle: str, en_points: bool) -> list[dict]:
    """Moyenne par cause des marches de cascade, sur les dossiers retenus.

    En points de marge pour la MB (marche ÷ PV devisé ramené au dossier), en €/h pour le coût
    horaire. Un dossier sans une cause compte zéro pour elle : c'est une
    moyenne PAR DOSSIER, comparable d'une période à l'autre.
    """
    if not lignes:
        return []
    cumul: dict[str, float] = {}
    nature: dict[str, str] = {}
    for l in lignes:
        # Les marches sont à la quantité du dossier : le prix qui les divise
        # aussi. Au prix du devis d'origine, un devis de 200 000 ex pour 2,2
        # millions produits affichait −93 points à lui seul (25/12/2026).
        pv = _f(l.get("cascade_pv")) or _f(l.get("devis_prix_vente"))
        for e in l.get(cle) or []:
            if e.get("nature") == "total":
                continue
            v = _f(e.get("valeur"))
            if en_points:
                if not pv:
                    continue
                v = v / pv * 100.0
            cumul[e["cause"]] = cumul.get(e["cause"], 0.0) + v
            nature[e["cause"]] = e.get("nature")
    n = len(lignes)
    return sorted(({"cause": c, "nature": nature[c], "valeur": round(v / n, 2)}
                   for c, v in cumul.items()), key=lambda x: x["valeur"])


# ── Cache et lecture en arrière-plan ─────────────────────────────
# Juger un dossier, c'est relire ses saisies, ses mouvements MyStock et sa
# facture : quelques dizaines de millisecondes, mais multipliées par cent
# dossiers à chaque ouverture de l'onglet. Le résumé d'une fiche est gardé
# CACHE_SECONDES ; « Recalculer » (force) repart de zéro.
import threading
import time

CACHE_SECONDES = 600
_cache_fiches: dict[int, tuple[float, Optional[dict]]] = {}
_verrou_lecture = threading.Lock()
_lecture = {"en_cours": False, "restants": 0}


def oublier_fiche(planning_entry_id: int) -> None:
    """Le devis d'un dossier vient de changer : sa fiche se recalcule."""
    _cache_fiches.pop(int(planning_entry_id), None)


def vider_cache() -> None:
    _cache_fiches.clear()


def _relire_en_fond(devis_ids: list[int]) -> None:
    """Lit les montants des devis qui ne l'ont jamais été, sans bloquer l'écran.

    Un seul fil à la fois : un second appel pendant la lecture ne relance
    rien. Chaque devis est commité à part, et le cache est vidé à la fin pour
    que le tableau de bord suivant voie les nouveaux montants.
    """
    if not devis_ids or not _verrou_lecture.acquire(blocking=False):
        return
    _lecture.update(en_cours=True, restants=len(devis_ids))

    def travail():
        from database import get_db
        try:
            for i, did in enumerate(devis_ids):
                try:
                    with get_db() as c:
                        devis_chiffrage.relire_depuis_fichier(c, did)
                        c.commit()
                except Exception:
                    pass
                _lecture["restants"] = len(devis_ids) - i - 1
        finally:
            vider_cache()
            _lecture.update(en_cours=False, restants=0)
            _verrou_lecture.release()

    threading.Thread(target=travail, name="rentabilite-relecture-devis", daemon=True).start()


# Un classeur se lit en un quart de seconde de calcul pur : sept cents d'affilée
# ralentiraient les saisies de l'atelier. Une pause entre deux laisse la place.
RATTRAPAGE_PAUSE_S = 1.0
_verrou_rattrapage = threading.Lock()


def montants_a_lire(conn) -> list[int]:
    """Les devis dont les montants n'ont jamais été lus et dont le fichier est là.

    Ceux qu'un dossier porte d'abord, puis les plus récents. Un classeur lu
    sans succès a sa ligne dans `devis_chiffrage` : il n'est pas repris."""
    if not devis_chiffrage.table_presente(conn):
        return []
    rows = conn.execute(
        """SELECT d.id, d.fichier_chemin FROM devis d
            WHERE COALESCE(d.fichier_chemin, '') <> ''
              AND NOT EXISTS (SELECT 1 FROM devis_chiffrage c WHERE c.devis_id = d.id)
            ORDER BY EXISTS (SELECT 1 FROM rent_links l WHERE l.devis_id = d.id) DESC,
                     d.date_devis DESC, d.id DESC""").fetchall()
    return [int(r["id"]) for r in rows if devis_chiffrage.chemin_fichier(r["fichier_chemin"])]


def rattraper_montants(devis_ids: list[int]) -> bool:
    """Lit ces devis en arrière-plan, un par un. False si un rattrapage tourne déjà."""
    if not devis_ids or not _verrou_rattrapage.acquire(blocking=False):
        return False

    def travail():
        from database import get_db
        try:
            for did in devis_ids:
                try:
                    with get_db() as c:
                        # Un écran a pu le lire entre-temps.
                        if devis_chiffrage.chiffrage_du_devis(c, did) is None:
                            devis_chiffrage.relire_depuis_fichier(c, did)
                            c.commit()
                except Exception:
                    pass
                time.sleep(RATTRAPAGE_PAUSE_S)
        finally:
            _verrou_rattrapage.release()

    threading.Thread(target=travail, name="rentabilite-rattrapage-montants", daemon=True).start()
    return True


def tableau_de_bord(conn, periode: str = PERIODE_DEFAUT, machine: str = "", force: bool = False,
                    reparti: bool = True) -> dict:
    jeton = _saisies_lues.set({})
    try:
        return _tableau_de_bord(conn, periode, machine, force, reparti)
    finally:
        _saisies_lues.reset(jeton)


def _tableau_de_bord(conn, periode: str, machine: str, force: bool, reparti: bool) -> dict:
    """Les COMMANDES terminées, jugées une par une, avec ou sans devis fiable.

    Tout l'historique est jugé (cache de dix minutes par dossier), regroupé par
    commande, puis la période retient les commandes dont le DERNIER dossier y
    finit : une commande à cheval sur deux périodes reste entière. Compteurs,
    chiffres de tête et causes ne portent que sur les commandes COMPLÈTES.
    Machines retirées du suivi des devis exclues, comme dans le Pilotage.
    `reparti` : le calage d'un lancement partagé entre ses dossiers (défaut) ou
    laissé sur celui qui l'a fait.
    """
    if periode not in PERIODES:
        periode = PERIODE_DEFAUT
    du, au = bornes_periode(periode, conn=conn)
    params = rentabilite_parametres.lire(conn)
    seuils = {"mb_pct": params["seuil_mb_pct"], "cout_horaire": params["seuil_cout_horaire"]}
    lignes_sql = conn.execute(
        """SELECT e.id, m.nom AS machine,
                  substr(COALESCE(e.planned_end, e.updated_at), 1, 10) AS date_fin,
                  COALESCE(e.planned_end, e.updated_at) AS fin
             FROM planning_entries e
             LEFT JOIN rent_links l ON l.planning_entry_id = e.id
             LEFT JOIN machines m ON m.id = e.machine_id
            WHERE e.statut = 'termine'
              AND COALESCE(m.rent_suivi_devis, 1) != 0
              AND (l.devis_id IS NOT NULL
                   OR (COALESCE(e.pour_repiquage, 0) = 0 AND e.repiquage_source_id IS NULL))
            ORDER BY COALESCE(e.planned_end, e.updated_at) DESC""").fetchall()
    machines = sorted({r["machine"] for r in lignes_sql if r["machine"]})

    if force:
        vider_cache()
    maintenant = time.time()
    lignes, erreurs, a_lire = [], 0, []
    for r in lignes_sql:
        if machine and r["machine"] != machine:
            continue
        eid = int(r["id"])
        en_cache = _cache_fiches.get(eid)
        if en_cache and maintenant - en_cache[0] < CACHE_SECONDES:
            resume = en_cache[1]
        else:
            try:
                f = fiche_rentabilite(conn, eid, relire=False)
            except Exception:
                erreurs += 1
                continue
            if f.get("a_lire"):
                a_lire.append(int(f["devis"]["id"]))
            resume = {**resume_fiche(f, r["date_fin"]), "fin": str(r["fin"] or "")[:19]}
            # Une fiche en attente de lecture ne se met pas en cache : elle
            # doit réapparaître dès que ses montants sont lus.
            if not f.get("a_lire"):
                _cache_fiches[eid] = (maintenant, resume)
        lignes.append(lancement_commun.lecture(resume, reparti))
    if a_lire:
        _relire_en_fond(sorted(set(a_lire)))

    toutes = par_commande(conn, lignes, seuils)
    commandes = [c for c in toutes if not du or (c.get("date") and du <= c["date"] <= au)]
    commandes.sort(key=lambda c: c.get("date") or "", reverse=True)
    dans_periode = [l for l in lignes if not du or (l.get("date") and du <= l["date"] <= au)]

    complets = [c for c in commandes if c["etat"] == "complet" and c["mb_pct"] and c["cout_horaire"]]
    comptes = {"reussi": 0, "limite": 0, "sous_seuil": 0}
    for c in complets:
        g = (c["verdict"] or {}).get("global")
        if g in comptes:
            comptes[g] += 1
    # Un devis fait pour une tout autre quantité est ramené trop loin pour servir
    # de repère : la commande compte dans le réel, pas dans la comparaison.
    a_comparer = [c for c in complets if c["devis_mb_pct"] is not None and not c.get("devis_eloigne")]
    ecarts = [c["mb_pct"]["probable"] - c["devis_mb_pct"] for c in a_comparer]
    # Marge de la période PONDÉRÉE (Σ MB ÷ Σ PV) : la commande de 80 000 €
    # pèse plus que celle de 2 000 €. Le devisé se pondère de la même façon.
    pv_tot = sum(_f(c.get("prix_vente")) for c in complets)
    mb_tot = sum(_f(c.get("marge_brute")) for c in complets)
    avec_devis = [c for c in a_comparer if _f(c.get("devis_prix_vente")) > 0]
    pv_dv = sum(_f(c["devis_prix_vente"]) for c in avec_devis)
    mb_dv = sum(_f(c["devis_mb_pct"]) * _f(c["devis_prix_vente"]) / 100.0 for c in avec_devis)
    # L'écart au devis se lit sur les MÊMES commandes des deux côtés : celles
    # qui n'ont pas de devis fiable comptent dans le réel, pas dans l'écart.
    pv_cmp = sum(_f(c.get("prix_vente")) for c in avec_devis)
    mb_cmp = sum(_f(c.get("marge_brute")) for c in avec_devis)
    avec_eh = [c for c in a_comparer if c.get("devis_cout_horaire") is not None]
    ehs_dv = sorted(_f(c["devis_cout_horaire"]) for c in avec_eh)
    eh_cmp = _mediane(sorted(c["cout_horaire"]["probable"] for c in avec_eh))
    mediane = _mediane(sorted(c["cout_horaire"]["probable"] for c in complets))
    # Les graphiques ajoutent les commandes à prix estimé ; pas les chiffres de tête.
    estimees = [c for c in commandes if c["prix_attendu"]]
    est_comparees = [c for c in estimees if _f(c.get("devis_prix_vente")) > 0 and c.get("devis_mb_pct") is not None
                     and not c.get("devis_eloigne")]
    ventiles = [c for c in complets + estimees if c.get("repartition")]
    chrono = [c for c in ventiles if c["repartition"]["temps"]]
    pv_v, mb_v = (sum(_f(c.get(k)) for c in ventiles) for k in ("prix_vente", "marge_brute"))
    return {
        "periode": periode, "du": du, "au": au, "machine": machine or None,
        "machines": machines, "seuils": seuils, "calage": "reparti" if reparti else "mesure",
        "comptes": {**comptes, "complets": len(complets),
                    "attente": sum(1 for c in commandes if c["etat"] == "provisoire"),
                    "a_verifier": sum(1 for c in commandes if c["etat"] == "a_verifier"),
                    "non_calculables": sum(1 for c in commandes if c["etat"] not in
                                           ("complet", "provisoire", "a_verifier")),
                    "dossiers": sum(c["nb_dossiers"] for c in commandes),
                    "compares": len(avec_devis),
                    "prix_estimes": len(estimees),
                    # Terminés, mais ni devis fiable ni de quoi mesurer : absents de la liste.
                    "non_mesures": sum(1 for l in dans_periode if _hors_calcul(l)),
                    "erreurs": erreurs},
        "ecart_mb_pts": round(sum(ecarts) / len(ecarts), 2) if ecarts else None,
        "cout_horaire_median": round(mediane, 1) if mediane is not None else None,
        "mb_pct_pondere": round(mb_tot / pv_tot * 100.0, 2) if pv_tot > 0 else None,
        "devis_mb_pct_pondere": round(mb_dv / pv_dv * 100.0, 2) if pv_dv > 0 else None,
        "devis_cout_horaire_median": round(_mediane(ehs_dv), 1) if ehs_dv else None,
        "ecart_mb_pondere": round((mb_cmp / pv_cmp - mb_dv / pv_dv) * 100.0, 2) if pv_cmp > 0 and pv_dv > 0 else None,
        "ecart_cout_horaire_median": round(eh_cmp - _mediane(ehs_dv), 1) if ehs_dv else None,
        "causes_marge": _causes(a_comparer, "cascade_marge", True),
        "causes_cout_horaire": _causes(avec_eh, "cascade_cout_horaire", False),
        "totaux": {"prix_vente": round(pv_tot, 2), "marge_brute": round(mb_tot, 2),
                   "heures": round(sum(_f(c.get("heures")) for c in complets), 2)},
        "repartition": {
            "commandes": len(ventiles), "estimees": sum(1 for c in ventiles if c["prix_attendu"]),
            "prix": rentabilite_repartition.lignes(rentabilite_repartition.somme([c["repartition"] for c in ventiles]), pv_v, mb_v)["prix"],
            "temps": rentabilite_repartition.lignes(rentabilite_repartition.somme([c["repartition"] for c in chrono]), pv_v, mb_v)["temps"]},
        "comparaison": {**rentabilite_repartition.comparee(avec_devis + est_comparees),
                        "estimees": len(est_comparees),
                        "prix_vente": round(pv_cmp, 2), "marge_brute": round(mb_cmp, 2),
                        "heures": round(sum(_f(c.get("heures")) for c in avec_devis), 2),
                        "devis_prix_vente": round(pv_dv, 2), "devis_marge_brute": round(mb_dv, 2),
                        "devis_heures": round(sum(_f(c.get("devis_heures")) for c in avec_devis), 2)},
        "bilan": rentabilite_bilan.construire(commandes, toutes, seuils),
        "dossiers": commandes,
        "lecture_devis": {"en_cours": _lecture["en_cours"] or bool(a_lire),
                          "restants": _lecture["restants"] or len(set(a_lire))},
    }
