"""
SIFA — Rentabilité v1.0
Import devis, liaison dossiers, comparaison théorique/réel.
Accès : direction + administration uniquement.

Lecture d'un devis : `app/services/devis_extraction.py`. Le parser à motifs
traite le modèle maison, l'IA prend le relais dès qu'un champ clé manque ou
que le fichier n'est pas un classeur.

DEUX CHEMINS D'ENTRÉE, ET ILS N'ONT PAS LES MÊMES GARANTIES.

- Le dépôt depuis MyProd passe par l'écran de validation : un humain voit
  chaque valeur, sa cellule d'origine et sa confiance avant d'enregistrer.
- L'agent qui ramasse le partage réseau (`scripts/devis_import_*.py`)
  enregistre sans relecture. C'est assumé : la saisie manuelle de centaines
  de devis n'aurait jamais lieu, et un devis lu automatiquement vaut mieux
  qu'un devis absent. En contrepartie il pose `source='agent'` et lève
  `a_verifier` dès que la lecture laisse un doute, pour que la liste dirige
  l'œil vers les quelques devis à reprendre au lieu de les noyer.
"""
import hashlib
import json
import os
import unicodedata
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from database import get_db
from services.auth_service import get_current_user
from app.services import ia_usage
from app.services.devis_extraction import extraire_devis
from app.services.devis_rapprochement import (
    caracteristiques_devis,
    classer_pour_entree as classer_devis_pour_entree,
    proposer as proposer_rapprochements,
    vocabulaire as vocabulaire_rapprochement,
)
from app.services.dossier_stats import build_dossier_production_stats
from config import (
    DEVIS_EXTENSIONS_ACCEPTEES,
    DEVIS_MAX_FILE_MB,
    DEVIS_UPLOAD_DIR,
    DEVIS_VITESSE_PART_CONDUCTEUR,
    ROLES_ADMIN,
)

router = APIRouter()


def require_rentabilite(request: Request) -> dict:
    """Direction et Administration uniquement."""
    user = get_current_user(request)
    if user["role"] not in ROLES_ADMIN:
        raise HTTPException(
            status_code=403,
            detail="Accès réservé à la Direction et l'Administration"
        )
    return user


def _reel_depuis_saisies(conn, no_dossiers: list[str]) -> dict:
    """Le réel d'un devis, calculé par `build_dossier_production_stats`.

    Pourquoi ne pas refaire le SQL ici. Ce module additionnait `metrage_reel`,
    qui n'est pas un métrage produit mais un RELEVÉ DE COMPTEUR machine : sur
    le dossier 9932259, la somme sortait 561 152 286 m là où le dossier en a
    produit 154 701. Le métrage se lit en écart de compteur entre le 01 et le
    89 d'un même cycle — c'est ce que fait `dossier_stats`, et c'est ce que
    lisent les opérateurs dans MyProd.

    La règle produit est qu'un dossier n'a qu'un chiffre : Rentabilité ne
    recalcule donc plus rien, elle appelle le code de l'écran de référence.
    Les temps suivent le même chemin, pour la même raison.
    """
    vide = {"metrage_ml": 0.0, "qte_etiquettes": 0.0, "temps_calage_mn": 0.0,
            "temps_production_mn": 0.0, "temps_arret_mn": 0.0,
            # Occupation machine du dossier (sessions 01 → 89, nettoyage et
            # temps hors catégorie compris) : la base du coût horaire.
            "temps_nettoyage_mn": 0.0, "duree_totale_mn": 0.0}
    if not no_dossiers:
        return dict(vide)

    placeholders = ",".join("?" * len(no_dossiers))
    lignes = [
        dict(r) for r in conn.execute(
            f"""SELECT * FROM production_data
                WHERE no_dossier IN ({placeholders})
                  AND COALESCE(est_annule, 0) = 0""",
            no_dossiers,
        ).fetchall()
    ]

    total = dict(vide)
    for dos in no_dossiers:
        st = build_dossier_production_stats(lignes, dos)
        q, t = st["quantites"], st["temps_totaux"]
        total["metrage_ml"] += float(q.get("metrage_m") or 0)
        total["qte_etiquettes"] += float(q.get("etiquettes") or 0)
        total["temps_calage_mn"] += float(t.get("calage_min") or 0)
        total["temps_production_mn"] += float(t.get("production_min") or 0)
        total["temps_arret_mn"] += float(t.get("arret_min") or 0)
        total["temps_nettoyage_mn"] += float(t.get("nettoyage_min") or 0)
        total["duree_totale_mn"] += float(t.get("duree_totale_min") or 0)
    return total


def _colonne(row, nom: str, defaut: float = 0.0) -> float:
    """Lit une colonne qui peut ne pas exister encore.

    `sqlite3.Row` n'a pas de `.get()` et lève `IndexError` sur une colonne
    absente : une base où la migration n'est pas encore passée casserait la
    comparaison au lieu de la rendre approximative.
    """
    try:
        v = row[nom]
    except (IndexError, KeyError):
        return defaut
    try:
        return float(v) if v is not None else defaut
    except (TypeError, ValueError):
        return defaut


def _texte(row, nom: str, defaut: str = "") -> str:
    """Même prudence que `_colonne`, pour une colonne texte."""
    try:
        v = row[nom]
    except (IndexError, KeyError):
        return defaut
    return defaut if v is None else str(v)


def _palier_du_lien(conn, planning_entry_id: int, devis_row, qte_of: float) -> dict:
    """Ce que l'écran doit savoir du palier, pour une liaison donnée.

    Rend le devis à utiliser pour comparer — recalé si un recalage a été
    CONFIRMÉ, intact sinon — et la proposition en attente s'il y en a une.
    Tant que personne n'a tranché, les chiffres affichés restent ceux du
    classeur : une machine qui recalerait toute seule changerait le verdict de
    rentabilité d'un dossier sans que personne l'ait décidé.
    """
    from app.services import devis_paliers

    lien = conn.execute(
        "SELECT * FROM rent_links WHERE planning_entry_id=?",
        (planning_entry_id,),
    ).fetchone()
    paliers = devis_paliers.paliers_du_devis(conn, int(devis_row["id"]))

    qte_retenue = _colonne(lien, "qte_retenue") if lien else 0.0
    valide = _texte(lien, "palier_valide_at") if lien else ""

    if qte_retenue > 0 and valide:
        return {
            "devis": devis_paliers.recaler(devis_row, qte_retenue),
            "palier": {
                "qte_retenue": qte_retenue,
                "rang": (int(_colonne(lien, "palier_rang")) or None),
                "valide_at": valide,
                "valide_par": _texte(lien, "palier_valide_par"),
                "paliers": paliers,
            },
            "proposition": None,
        }

    return {
        "devis": dict(devis_row),
        "palier": {"qte_retenue": None, "rang": None, "valide_at": None,
                   "paliers": paliers},
        "proposition": devis_paliers.proposition(devis_row, paliers, qte_of),
    }


def _qte_of(conn, planning_entry_id: int) -> float:
    """La quantité lancée en fabrication, lue sur l'OF du dossier."""
    row = conn.execute(
        """SELECT o.qte_etiquettes AS q
           FROM planning_entries e
           LEFT JOIN of_imports o ON o.id = e.of_import_id
           WHERE e.id=?""",
        (planning_entry_id,),
    ).fetchone()
    return _colonne(row, "q") if row else 0.0


def _calage_theorique(devis_row) -> float:
    """Le calage devisé, tous postes confondus — outil + impression."""
    return (_colonne(devis_row, "temps_calage_mn")
            + _colonne(devis_row, "temps_calage_impression_mn"))


def _comparaison_from_no_dossiers(conn, devis_row, no_dossiers: list[str],
                                  part_vitesse: Optional[float] = None,
                                  ramener: Optional[dict] = None) -> dict:
    """Calcule la comparaison devis vs réel pour une liste de no_dossier (production_data).

    `part_vitesse` : part de la vitesse conducteur que vaut le devis sur la
    machine du dossier (`part_vitesse_machine`) ; à défaut, celle de config.
    `ramener` : `{k, part_calage}`, le devis mis à la taille du dossier."""
    d = devis_row
    if ramener:
        d = dict(d)
        for champs, facteur in ((("temps_production_mn", "metrage_production_ml", "qte_etiquettes"), ramener["k"]),
                                (("temps_calage_mn", "temps_calage_impression_mn", "metrage_calage_ml",
                                  "metrage_calage_impression_ml"), ramener["part_calage"])):
            for c in champs:
                if d.get(c):
                    d[c] = d[c] * facteur
    no_dossiers = [str(x).strip() for x in (no_dossiers or []) if str(x or "").strip()]
    if not no_dossiers:
        return {"devis": dict(d), "reel": None, "message": "Aucun dossier lié"}

    reel_saisies = _reel_depuis_saisies(conn, no_dossiers)
    qte_reel = reel_saisies["qte_etiquettes"]
    metrage_reel = reel_saisies["metrage_ml"]
    tps_calage_reel = reel_saisies["temps_calage_mn"]
    tps_prod_reel = reel_saisies["temps_production_mn"]
    tps_arret_reel = reel_saisies["temps_arret_mn"]

    # Vitesse sur production + arret, comme MyProd : une machine arretee au
    # milieu d'un dossier a bien produit ce metrage dans ce temps-la.
    denom_vitesse = tps_prod_reel + tps_arret_reel
    vitesse_reel = (metrage_reel / denom_vitesse) if denom_vitesse > 0 else 0
    tps_total_reel = tps_calage_reel + denom_vitesse
    vitesse_avec_calage = (metrage_reel / tps_total_reel) if tps_total_reel > 0 else 0

    # LE CALAGE DEVISÉ EST LA SOMME DE DEUX POSTES.
    # Le devis sépare le calage outil (montage de l'outil de découpe) du calage
    # impression (mises en route couleurs et clichés). MyProd, lui, ne les
    # sépare pas : `dossier_stats` range dans la catégorie « calage » aussi
    # bien l'opération 02 que les 12 (changement de couleur) et 75 (changement
    # de cliché), qui SONT le calage impression. Comparer le calage relevé au
    # seul poste outil opposait donc deux périmètres différents — sur un devis
    # à 150 mn d'outil et 450 mn d'impression, l'écart affiché était faux d'un
    # facteur 4, sans qu'aucun chiffre soit inexact.
    tps_calage_theo = _calage_theorique(d)
    metrage_calage_theo = _colonne(d, "metrage_calage_ml") + _colonne(d, "metrage_calage_impression_ml")

    tps_total_theo = tps_calage_theo + (d["temps_production_mn"] or 0)
    vitesse_theo_avec_calage = ((d["metrage_production_ml"] or 0) / tps_total_theo) if tps_total_theo > 0 else 0

    def pct_diff(reel, theo):
        if theo and theo != 0:
            return round((reel - theo) / theo * 100, 1)
        return None

    def fmt_pct(v):
        if v is None:
            return None
        return f"+{v}%" if v > 0 else f"{v}%"

    # Gâche de calage relevée au compteur en fin de calage. Les dossiers sans
    # relevé n'entrent pas dans la somme ; sans aucun relevé, la case reste
    # vide plutôt que d'afficher un zéro qui se lirait comme « pas de gâche ».
    from app.services.calage_cloture import gache_calage, vitesse_conducteur
    gaches = [gache_calage(conn, dos)["metres"] for dos in no_dossiers]
    gaches = [g for g in gaches if g is not None]
    gache_reel = round(sum(gaches), 1) if gaches else None

    reel = {
        "metrage_calage_ml":    gache_reel,
        "temps_calage_mn":      round(tps_calage_reel, 1),
        "temps_production_mn":  round(tps_prod_reel, 1),
        "temps_arret_mn":       round(tps_arret_reel, 1),
        "metrage_ml":           round(metrage_reel, 1),
        "qte_etiquettes":       round(qte_reel, 0),
        "vitesse":              round(vitesse_reel, 2),
        "vitesse_avec_calage":  round(vitesse_avec_calage, 2),
    }

    theo = {
        "temps_calage_mn":      round(tps_calage_theo, 1),
        # Le détail des deux postes reste exposé : l'écran doit pouvoir dire
        # d'où vient le total, sans quoi un utilisateur qui ouvre le classeur
        # ne retrouve pas le chiffre affiché.
        "temps_calage_outil_mn":      _colonne(d, "temps_calage_mn"),
        "temps_calage_impression_mn": _colonne(d, "temps_calage_impression_mn"),
        "metrage_calage_ml":    round(metrage_calage_theo, 1),
        "temps_production_mn":  d["temps_production_mn"],
        "metrage_ml":           d["metrage_production_ml"],
        "qte_etiquettes":       d["qte_etiquettes"],
        # Vitesse conducteur, pas celle du classeur : le devis chiffre une
        # vitesse moyenne (voir `DEVIS_VITESSE_PART_CONDUCTEUR`).
        "vitesse":              vitesse_conducteur(d["vitesse_theorique"], part_vitesse),
        "vitesse_devis":        d["vitesse_theorique"],
        "vitesse_avec_calage":  round(vitesse_theo_avec_calage, 2),
    }

    ecarts = {
        "metrage_calage_ml":    (fmt_pct(pct_diff(gache_reel, theo["metrage_calage_ml"]))
                                 if gache_reel is not None else None),
        "temps_calage_mn":      fmt_pct(pct_diff(reel["temps_calage_mn"],     theo["temps_calage_mn"])),
        "temps_production_mn":  fmt_pct(pct_diff(reel["temps_production_mn"], theo["temps_production_mn"])),
        "metrage_ml":           fmt_pct(pct_diff(reel["metrage_ml"],           theo["metrage_ml"])),
        "qte_etiquettes":       fmt_pct(pct_diff(reel["qte_etiquettes"],       theo["qte_etiquettes"])),
        "vitesse":              fmt_pct(pct_diff(reel["vitesse"],              theo["vitesse"])),
        "vitesse_avec_calage":  fmt_pct(pct_diff(reel["vitesse_avec_calage"],  theo["vitesse_avec_calage"])),
    }

    score = 0
    if reel["vitesse"] > (theo["vitesse"] or 0):
        score += 1
    if reel["temps_calage_mn"] < (theo["temps_calage_mn"] or 999):
        score += 1
    if reel["qte_etiquettes"] >= (theo["qte_etiquettes"] or 0):
        score += 1

    if score == 3:
        conclusion = {"label": "Excellent", "color": "success"}
    elif score == 2:
        conclusion = {"label": "Bon",        "color": "success"}
    elif score == 1:
        conclusion = {"label": "Mitigé",     "color": "warn"}
    else:
        conclusion = {"label": "À améliorer", "color": "danger"}

    return {
        "devis":      dict(d),
        "dossiers":   no_dossiers,
        "theorique":  theo,
        "reel":       reel,
        "ecarts":     ecarts,
        "conclusion": conclusion,
        "avertissements": _avertissements_comparaison(theo, reel),
    }


# Au-delà de cet écart entre la quantité produite et la quantité devisée, les
# deux ne décrivent plus la même affaire et la comparaison perd son sens.
ECART_QUANTITE_ALERTE = 0.10


def _milliers(n) -> str:
    """14400000 → « 14 400 000 ».

    Formater d'abord PUIS remplacer sur toute la phrase supprimait aussi les
    virgules de ponctuation : « 29 000 000 étiquettes  le devis en chiffrait ».
    Le remplacement doit rester enfermé dans le nombre.
    """
    try:
        return f"{float(n):,.0f}".replace(",", " ")
    except (TypeError, ValueError):
        return str(n)


def _avertissements_comparaison(theo: dict, reel: dict) -> list[dict]:
    """Ce qui rend la comparaison trompeuse, dit avant qu'on la lise.

    Un devis chiffre plusieurs quantités mais ne calcule les temps que pour
    une seule. Si le dossier lié a produit une quantité très différente, les
    écarts affichés ne mesurent pas une performance d'atelier : ils mesurent
    l'écart entre deux commandes. Mieux vaut le dire que laisser conclure.
    """
    avertissements: list[dict] = []
    qte_theo = float(theo.get("qte_etiquettes") or 0)
    qte_reel = float(reel.get("qte_etiquettes") or 0)
    if qte_theo > 0 and qte_reel > 0:
        ecart = abs(qte_reel - qte_theo) / qte_theo
        if ecart > ECART_QUANTITE_ALERTE:
            avertissements.append({
                "niveau": "avertissement",
                "message": (
                    f"Le dossier a produit {_milliers(qte_reel)} étiquettes, le devis "
                    f"en chiffrait {_milliers(qte_theo)} — {ecart * 100:.0f} % d'écart. "
                    "Les temps devisés valent pour la quantité du devis : les "
                    "écarts ci-dessous comparent deux volumes différents."
                ),
            })

    impr = float(theo.get("temps_calage_impression_mn") or 0)
    if impr > 0:
        outil = float(theo.get("temps_calage_outil_mn") or 0)
        avertissements.append({
            "niveau": "info",
            "message": (
                f"Calage devisé = {_milliers(outil)} mn d'outil + {_milliers(impr)} mn "
                "d'impression. Le calage relevé en atelier couvre les deux "
                "(changements de couleur et de cliché compris)."
            ),
        })
    return avertissements


def _colonnes_rent_links(conn) -> bool:
    """La migration d'origine/validation est-elle passée sur cette base ?

    Le rapprochement écrit dans des colonnes récentes. Sur une base qui n'a pas
    encore migré — un poste de développement repris d'une sauvegarde, par
    exemple — mieux vaut retomber sur l'ancien comportement que servir une 500
    sur l'écran entier.
    """
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(rent_links)").fetchall()}
    except Exception:
        return False
    return {"origine", "valide_at", "score", "motif", "valide_par"} <= cols


# ── Rentabilité v2 (Planning-based) ───────────────────────────────
@router.get("/api/rentabilite/planning-entries")
def list_planning_entries(request: Request):
    """Liste toutes les entrées planning (toutes machines) pour la vue Rentabilité.

    L'OF est joint en LEFT : la quantité d'étiquettes, le conditionnement et la
    matière n'existent que là, et l'écran les affiche sur le bloc et au survol.
    LEFT et non INNER, parce qu'un dossier posé au planning avant son OF doit
    rester visible — c'est même celui-là qu'on veut voir.

    Les colonnes de l'OF sont préfixées `of_` : `planning_entries` a déjà ses
    propres `laize` et `reference`, et un `SELECT o.*` les écraserait
    silencieusement dans le dict final.
    """
    require_rentabilite(request)
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT
              e.*,
              m.nom AS machine_nom,
              m.code AS machine_code,
              COALESCE(m.rent_suivi_devis, 1) AS machine_suivi_devis,
              -- NULL = la machine suit la part par défaut de config.py.
              m.rent_part_vitesse_devis AS machine_part_vitesse_devis,
              o.qte_etiquettes   AS of_qte_etiquettes,
              o.qte_bobines      AS of_qte_bobines,
              o.metrage          AS of_metrage,
              o.nb_levees        AS of_nb_levees,
              o.format           AS of_format,
              o.laize            AS of_laize,
              o.matiere          AS of_matiere,
              o.adhesif_label    AS of_adhesif,
              o.conditionnement  AS of_conditionnement,
              o.nb_cartons       AS of_nb_cartons,
              o.of_numero        AS of_numero_of,
              pd.debut           AS debut_production
            FROM planning_entries e
            JOIN machines m ON m.id = e.machine_id
            LEFT JOIN of_imports o ON o.id = e.of_import_id
            -- Quand l'atelier a REELLEMENT commence le dossier : la premiere
            -- saisie « 01 - Debut de production ». Le planning ne porte qu'une
            -- date prevue, et `created_at` la date de saisie administrative :
            -- ni l'une ni l'autre ne dit quand la machine a demarre. En
            -- sous-requete groupee plutot qu'en correlee par ligne — un seul
            -- parcours de l'index no_dossier pour toute la liste.
            LEFT JOIN (
              SELECT TRIM(no_dossier) AS ref, MIN(date_operation) AS debut
                FROM production_data
               WHERE operation_code = '01'
                 AND COALESCE(est_annule, 0) = 0
                 AND TRIM(COALESCE(no_dossier, '')) <> ''
               GROUP BY TRIM(no_dossier)
            ) pd ON pd.ref = TRIM(e.reference)
            WHERE m.actif = 1
            ORDER BY m.nom ASC, e.position ASC
            """
        ).fetchall()
    defaut = DEVIS_VITESSE_PART_CONDUCTEUR
    return [{**dict(r), "part_vitesse_devis_defaut": defaut} for r in rows]


@router.get("/api/rentabilite/links")
def list_links(request: Request):
    """Toutes les liaisons d'un coup — devis et dossiers de production.

    L'écran chargeait les liaisons ligne à ligne, pour les douze lignes
    visibles. Conséquence : impossible de compter combien de dossiers ont un
    devis, et impossible de filtrer sur « il en manque un » — l'information
    n'était pas là. Sur un planning de quelques centaines d'entrées, ces deux
    requêtes coûtent moins qu'un aller-retour par ligne.
    """
    require_rentabilite(request)
    with get_db() as conn:
        liens = conn.execute(
            "SELECT * FROM rent_links"
        ).fetchall()
        # Les chiffres du devis rattaché, pour le survol : sans eux, comparer
        # une vitesse devisée à la réalité demandait d'ouvrir la modale dossier
        # par dossier. Une seule requête pour tout le planning.
        devis_lies = conn.execute(
            """SELECT d.* FROM devis d
               JOIN rent_links l ON l.devis_id = d.id"""
        ).fetchall()
        prods = conn.execute(
            "SELECT planning_entry_id, no_dossier FROM rent_prod_links "
            "ORDER BY planning_entry_id, no_dossier"
        ).fetchall()
        # Part de vitesse de la machine de chaque dossier : la vitesse
        # théorique d'un même devis dépend de la machine qui le produit.
        from app.services.calage_cloture import part_vitesse_machine, vitesse_conducteur
        machine_entree = {int(r["id"]): r["machine_id"] for r in conn.execute(
            "SELECT e.id, e.machine_id FROM planning_entries e "
            "JOIN rent_links l ON l.planning_entry_id = e.id").fetchall()}
        parts = {mid: part_vitesse_machine(conn, mid) for mid in set(machine_entree.values())}

    par_entree: dict[int, dict] = {}
    for r in liens:
        par_entree[int(r["planning_entry_id"])] = {
            "planning_entry_id": int(r["planning_entry_id"]),
            "devis_id": r["devis_id"],
            # `_texte` plutôt qu'un accès direct : sur une base où la migration
            # n'est pas encore passée, ces colonnes n'existent pas et l'écran
            # doit rester lisible plutôt que renvoyer une 500.
            "origine": _texte(r, "origine", "manuel"),
            "valide_at": _texte(r, "valide_at", "") or None,
            "valide_par": _texte(r, "valide_par", "") or None,
            "motif": _texte(r, "motif", ""),
            "doute": _texte(r, "doute", ""),
            "score": _colonne(r, "score", 0.0),
            "no_dossiers": [],
        }
    par_devis = {}
    for d in devis_lies:
        par_devis[int(d["id"])] = {
            "client": _texte(d, "client", ""),
            "vitesse_devis": _colonne(d, "vitesse_theorique"),
            # Même règle que partout ailleurs dans cet écran : le calage
            # devisé additionne outil et impression, parce que le calage saisi
            # en atelier couvre les deux.
            "calage_mn": _calage_theorique(d),
            "qte": _colonne(d, "qte_etiquettes"),
            "fichier": _texte(d, "filename", ""),
        }
    for r in liens:
        e = par_entree.get(int(r["planning_entry_id"]))
        if e and e["devis_id"] and int(e["devis_id"]) in par_devis:
            dv = dict(par_devis[int(e["devis_id"])])
            part = parts.get(machine_entree.get(int(r["planning_entry_id"])))
            dv["vitesse"] = vitesse_conducteur(dv["vitesse_devis"], part)
            e["devis"] = dv

    for r in prods:
        eid = int(r["planning_entry_id"])
        entree = par_entree.setdefault(
            eid, {"planning_entry_id": eid, "devis_id": None, "origine": "manuel",
                  "valide_at": None, "motif": "", "score": 0.0, "no_dossiers": []}
        )
        entree["no_dossiers"].append(r["no_dossier"])
    return list(par_entree.values())


@router.get("/api/rentabilite/links/{planning_entry_id}")
def get_links(planning_entry_id: int, request: Request):
    require_rentabilite(request)
    with get_db() as conn:
        ex = conn.execute("SELECT id FROM planning_entries WHERE id=?", (planning_entry_id,)).fetchone()
        if not ex:
            raise HTTPException(404, "Entrée planning introuvable")
        link = conn.execute(
            "SELECT * FROM rent_links WHERE planning_entry_id=?",
            (planning_entry_id,),
        ).fetchone()
        prod = conn.execute(
            "SELECT no_dossier FROM rent_prod_links WHERE planning_entry_id=? ORDER BY no_dossier",
            (planning_entry_id,),
        ).fetchall()
        dv = None
        if link and link["devis_id"]:
            dv = conn.execute(
                "SELECT id, client, date_devis, filename FROM devis WHERE id=?",
                (int(link["devis_id"]),),
            ).fetchone()
    # L'état et le devis lié servent au bouton « Devis » de la fenêtre du
    # planning : il se colore comme le Pilotage sans charger toutes les liaisons.
    return {
        "planning_entry_id": planning_entry_id,
        "devis_id": (link["devis_id"] if link else None),
        "updated_at": (link["updated_at"] if link else None),
        "origine": _texte(link, "origine", "manuel") if link else None,
        "valide_at": (_texte(link, "valide_at", "") or None) if link else None,
        "valide_par": (_texte(link, "valide_par", "") or None) if link else None,
        "motif": _texte(link, "motif", "") if link else "",
        "doute": _texte(link, "doute", "") if link else "",
        "devis": dict(dv) if dv else None,
        "no_dossiers": [r["no_dossier"] for r in prod],
    }


@router.put("/api/rentabilite/links/{planning_entry_id}")
async def put_links(planning_entry_id: int, request: Request):
    user = require_rentabilite(request)
    body = await request.json()
    devis_id = body.get("devis_id")
    no_dossiers = body.get("no_dossiers") or []
    no_dossiers = [str(x).strip() for x in no_dossiers if str(x or "").strip()]

    now = datetime.now().isoformat()
    with get_db() as conn:
        ex = conn.execute("SELECT id FROM planning_entries WHERE id=?", (planning_entry_id,)).fetchone()
        if not ex:
            raise HTTPException(404, "Entrée planning introuvable")
        if devis_id is not None:
            dv = conn.execute("SELECT id FROM devis WHERE id=?", (int(devis_id),)).fetchone()
            if not dv:
                raise HTTPException(404, "Devis introuvable")

            devis_id = int(devis_id)
        avant = conn.execute("SELECT devis_id FROM rent_links WHERE planning_entry_id=?", (planning_entry_id,)).fetchone()

        # Une liaison posée depuis l'écran est, par construction, une décision
        # humaine : elle naît validée. C'est ce qui la distingue d'une
        # proposition du moteur, qui attend d'être confirmée.
        if _colonnes_rent_links(conn):
            conn.execute(
                """INSERT INTO rent_links
                     (planning_entry_id, devis_id, updated_at, origine, valide_par, valide_at,
                      score, motif)
                   VALUES (?,?,?,'manuel',?,?,NULL,'')
                   ON CONFLICT(planning_entry_id) DO UPDATE
                     SET devis_id=excluded.devis_id, updated_at=excluded.updated_at,
                         origine='manuel', valide_par=excluded.valide_par,
                         valide_at=excluded.valide_at, score=NULL, motif=''""",
                (planning_entry_id, int(devis_id) if devis_id is not None else None,
                 now, user.get("email", ""), now),
            )
        else:
            conn.execute(
                """INSERT INTO rent_links (planning_entry_id, devis_id, updated_at)
                   VALUES (?,?,?)
                   ON CONFLICT(planning_entry_id) DO UPDATE
                     SET devis_id=excluded.devis_id, updated_at=excluded.updated_at""",
                (planning_entry_id, int(devis_id) if devis_id is not None else None, now),
            )
        # Un prix confirmé l'a été pour CE devis.
        if _colonne_prix_confirme(conn) and (not avant or avant["devis_id"] != devis_id):
            conn.execute("UPDATE rent_links SET prix_confirme=NULL, prix_confirme_par=NULL, prix_confirme_at=NULL "
                         "WHERE planning_entry_id=?", (planning_entry_id,))
        conn.execute("DELETE FROM rent_prod_links WHERE planning_entry_id=?", (planning_entry_id,))
        for dos in no_dossiers:
            conn.execute(
                "INSERT OR IGNORE INTO rent_prod_links (planning_entry_id, no_dossier) VALUES (?,?)",
                (planning_entry_id, dos),
            )
        conn.commit()
    from app.services.rentabilite_reel import oublier_fiche
    oublier_fiche(planning_entry_id)
    return {"success": True}


# Signature d'une validation faite par le moteur, distincte d'un e-mail : on
# sait que personne n'a relu, et pourquoi le moteur était sûr — « identique »
# (format, laize, client, matière) ou « prix » (format, client, prix vendu).
VALIDEUR_AUTO = "auto:"

_COLONNES_DEVIS_RAPPROCHEMENT = (
    "id, filename, client, date_devis, format_h, format_v, laize, "
    "qte_etiquettes, vitesse_theorique"
)

# Papier et colle d'une entrée de planning viennent de son OF. `debut_production`
# sert de date quand le créneau n'a pas de début prévu.
_SQL_ENTREES_RAPPROCHEMENT = """
    SELECT e.id, e.client, e.description, e.ref_produit, e.reference,
           e.numero_of, e.format_l, e.format_h, e.laize, e.planned_start, e.planned_end,
           e.updated_at, o.matiere AS matiere, o.adhesif_label AS adhesif
      FROM planning_entries e
      JOIN machines m ON m.id = e.machine_id
      LEFT JOIN of_imports o ON o.id = e.of_import_id
"""


def _table_existe(conn, nom: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)
    ).fetchone())


def _vocabulaire(conn) -> dict:
    """Familles de papier et types de colle, tirés des OF réellement importés."""
    lignes = conn.execute(
        "SELECT matiere, adhesif_label FROM of_imports"
    ).fetchall()
    return vocabulaire_rapprochement(
        [r["matiere"] for r in lignes if r["matiere"]],
        [r["adhesif_label"] for r in lignes if r["adhesif_label"]],
    )


def _rejets(conn) -> dict:
    if not _table_existe(conn, "rent_rejets"):
        return {}
    out: dict[int, set] = {}
    for r in conn.execute("SELECT planning_entry_id, devis_id FROM rent_rejets").fetchall():
        out.setdefault(int(r["planning_entry_id"]), set()).add(int(r["devis_id"]))
    return out


def _completer_rapprochement(conn, devis_rows: list, entrees: list) -> None:
    """Ajoute aux lignes du moteur le prix au mille et la mémoire de l'article.

    Le prix vendu vient de RVGI, en lecture. Un devis n'est « déjà rattaché à
    l'article » que par une liaison décidée, et jamais par celle du dossier
    lui-même : il se confirmerait tout seul."""
    from app.services import devis_prix_commande as dpc
    prix = dpc.prix_des_devis(conn)
    for d in devis_rows:
        d["prix_mille"] = prix.get(int(d["id"])) or []
    # Les clients équivalents s'apprennent sur TOUT le planning, même quand on
    # n'étudie qu'un dossier : il faut deux commandes pour en établir un.
    planning = [dict(r) for r in conn.execute(_SQL_ENTREES_RAPPROCHEMENT + " WHERE m.actif = 1").fetchall()]
    connus = {int(e["id"]) for e in planning}
    planning += [dict(e) for e in entrees if int(e["id"]) not in connus]
    vendus = dpc.charger(planning)
    for e in planning:
        e["prix_vendu"] = vendus.get(int(e["id"]))
    from app.services import devis_clients_equivalents as equiv
    humains = {int(r["planning_entry_id"]): int(r["devis_id"]) for r in conn.execute(
        """SELECT planning_entry_id, devis_id FROM rent_links
            WHERE devis_id IS NOT NULL
              AND (COALESCE(origine, 'manuel') <> 'auto'
                   OR (valide_at IS NOT NULL AND COALESCE(valide_par, '') NOT LIKE 'auto:%'))"""
    ).fetchall()}
    preuves_clients = equiv.preuves(devis_rows, planning, humains, _rejets(conn))
    memoire: dict = {}
    for r in conn.execute(
        """SELECT l.planning_entry_id AS eid, l.devis_id, e.ref_produit
             FROM rent_links l JOIN planning_entries e ON e.id = l.planning_entry_id
            WHERE l.devis_id IS NOT NULL
              AND NOT (COALESCE(l.origine, 'manuel') = 'auto' AND l.valide_at IS NULL)"""
    ).fetchall():
        art = dpc.article(r["ref_produit"])
        if art:
            memoire.setdefault(art, {}).setdefault(int(r["devis_id"]), set()).add(int(r["eid"]))
    for e in entrees:
        e["prix_vendu"] = vendus.get(int(e["id"]))
        e["clients_equivalents"] = equiv.equivalents(e, preuves_clients)
        e["devis_article"] = {did for did, eids in memoire.get(dpc.article(e["ref_produit"]), {}).items()
                              if eids - {int(e["id"])}}


def rapprocher(conn) -> dict:
    """Pose ou rafraîchit les propositions du moteur sur tout le planning.

    Ce qui est hors jeu : toute liaison décidée par quelqu'un (manuelle, ou
    proposition confirmée). Ce qui est rejoué : les propositions encore
    orange — elles sont l'avis du moteur, et cet avis change quand un devis
    arrive. Une proposition que le moteur ne referait plus est retirée, plutôt
    que de rester affichée sur des bases périmées.
    """
    devis_rows = [dict(r) for r in conn.execute(
        f"SELECT {_COLONNES_DEVIS_RAPPROCHEMENT} FROM devis"
    ).fetchall()]
    entrees = [dict(r) for r in conn.execute(
        _SQL_ENTREES_RAPPROCHEMENT + " WHERE m.actif = 1"
    ).fetchall()]
    liens = {int(r["planning_entry_id"]): dict(r) for r in conn.execute(
        "SELECT planning_entry_id, devis_id, origine, valide_at FROM rent_links"
    ).fetchall()}
    decides = [eid for eid, l in liens.items()
               if l["devis_id"] and (l["origine"] != "auto" or l["valide_at"])]

    _completer_rapprochement(conn, devis_rows, entrees)
    propositions = proposer_rapprochements(
        devis_rows, entrees, decides, _vocabulaire(conn), _rejets(conn))
    proposees = {p["planning_entry_id"] for p in propositions}
    avec_doute = "doute" in {r[1] for r in conn.execute("PRAGMA table_info(rent_links)").fetchall()}

    now = datetime.now().isoformat()
    nouvelles = validees = 0
    for p in propositions:
        avant = liens.get(p["planning_entry_id"])
        if not avant or avant["devis_id"] != p["devis_id"]:
            nouvelles += 1
        # Même format, laize, client et matière — ou même format, client et
        # prix que la commande : le rattachement naît validé. `valide_par` le
        # dit, pour qu'on sache que personne ne l'a relu — « Détacher » reste
        # possible comme sur toute liaison verte.
        valide = bool(p.get("valide"))
        validees += valide
        conn.execute(
            """INSERT INTO rent_links
                 (planning_entry_id, devis_id, updated_at, origine, score, motif,
                  valide_par, valide_at)
               VALUES (?,?,?,'auto',?,?,?,?)
               ON CONFLICT(planning_entry_id) DO UPDATE
                 SET devis_id=excluded.devis_id, updated_at=excluded.updated_at,
                     origine='auto', score=excluded.score, motif=excluded.motif,
                     valide_par=excluded.valide_par, valide_at=excluded.valide_at""",
            (p["planning_entry_id"], p["devis_id"], now, p["score"], p["motif"],
             VALIDEUR_AUTO + (p.get("valide_par") or "identique") if valide else None, now if valide else None),
        )
        if avec_doute:
            conn.execute("UPDATE rent_links SET doute=? WHERE planning_entry_id=?",
                         (p.get("doute") or "", p["planning_entry_id"]))
    retirees = 0
    for eid, l in liens.items():
        if l["origine"] == "auto" and not l["valide_at"] and eid not in proposees:
            retirees += conn.execute(
                "DELETE FROM rent_links WHERE planning_entry_id=? AND origine='auto' "
                "AND valide_at IS NULL", (eid,)
            ).rowcount
    conn.commit()
    return {
        "proposees": len(propositions),
        "nouvelles": nouvelles,
        "validees": validees,
        "retirees": retirees,
        "devis_examines": len(devis_rows),
        "entrees_libres": len(entrees) - len(decides),
        "propositions": propositions[:50],
    }


@router.post("/api/rentabilite/rapprochement")
def lancer_rapprochement(request: Request):
    """Propose des liaisons devis ↔ dossier, sans jamais écraser une décision.

    Appelé tout seul à l'ouverture de l'onglet Rentabilité : le rattachement
    se fait sans qu'on le demande, il ne reste qu'à confirmer ou corriger.
    Les propositions restent orange tant que personne ne les a confirmées.
    """
    require_rentabilite(request)
    with get_db() as conn:
        if not _colonnes_rent_links(conn):
            raise HTTPException(
                409,
                "La base n'a pas encore la migration des liaisons automatiques. "
                "Redémarre l'application pour qu'elle s'applique.",
            )
        bilan = rapprocher(conn)
        # À l'ouverture de Rentabilité, les montants jamais lus se rattrapent
        # en arrière-plan : sans eux, un devis n'a ni marge ni coût.
        from app.services import rentabilite_reel
        a_lire = rentabilite_reel.montants_a_lire(conn)
    rentabilite_reel.rattraper_montants(a_lire)
    return {**bilan, "montants_a_lire": len(a_lire)}


def _texte_devis(dv: dict) -> str:
    return " ".join(str(dv.get(k) or "") for k in ("client", "filename", "date_devis"))


@router.get("/api/rentabilite/planning/{planning_entry_id}/devis-suggeres")
def devis_suggeres(planning_entry_id: int, request: Request, limit: int = 8, q: str = ""):
    """Les devis les plus plausibles pour ce dossier, motif à l'appui.

    Sans `q` : les candidats du moteur, du plus au moins probable.
    Avec `q` : TOUS les devis dont le client, le fichier ou la date contient
    chacun des mots tapés, rangés par concordance avec le dossier. Taper
    « roquette » sort d'abord les devis Roquette au bon format.
    """
    require_rentabilite(request)
    with get_db() as conn:
        entree = conn.execute(
            _SQL_ENTREES_RAPPROCHEMENT + " WHERE e.id=?", (planning_entry_id,),
        ).fetchone()
        if not entree:
            raise HTTPException(404, "Entrée planning introuvable")
        devis_rows = [dict(r) for r in conn.execute(
            f"SELECT {_COLONNES_DEVIS_RAPPROCHEMENT}, a_verifier FROM devis"
        ).fetchall()]
        voc = _vocabulaire(conn)
        rejetes = _rejets(conn).get(planning_entry_id, set())
        entree = dict(entree)
        _completer_rapprochement(conn, devis_rows, [entree])

    limite = max(1, min(int(limit or 8), 40))
    mots = [m for m in normaliser_recherche(q).split() if m]
    if mots:
        devis_rows = [d for d in devis_rows
                      if all(m in normaliser_recherche(_texte_devis(d)) for m in mots)]
        classes = classer_devis_pour_entree(devis_rows, entree, len(devis_rows), voc)
        notes = {c["devis_id"]: c for c in classes}
        # Meilleure concordance d'abord ; à concordance égale, le plus récent.
        devis_rows.sort(key=lambda d: str(d.get("date_devis") or ""), reverse=True)
        devis_rows.sort(key=lambda d: -(notes.get(int(d["id"]), {}).get("score") or 0))
        classes = [notes.get(int(d["id"])) or {"devis_id": int(d["id"]), "score": 0.0,
                                               "fond": 0.0, "motif": ""}
                   for d in devis_rows[:limite]]
    else:
        classes = classer_devis_pour_entree(devis_rows, entree, limite, voc)

    par_id = {int(d["id"]): d for d in devis_rows}
    # Étiquettes par rouleau : lues dans le classeur, sinon le « B3500 » du nom.
    from app.services.rentabilite_caracteristiques import ex_par_rouleau_devis
    ex_classeur: dict = {}
    ids = [int(c["devis_id"]) for c in classes]
    if ids:
        with get_db() as conn:
            if _table_existe(conn, "devis_chiffrage"):
                cols = {r[1] for r in conn.execute("PRAGMA table_info(devis_chiffrage)").fetchall()}
                if "etiquettes_rouleau" in cols:
                    ex_classeur = {int(r[0]): r[1] for r in conn.execute(
                        f"SELECT devis_id, etiquettes_rouleau FROM devis_chiffrage "
                        f"WHERE devis_id IN ({','.join('?' * len(ids))})", ids).fetchall()}
    for c in classes:
        dv = par_id.get(c["devis_id"], {})
        car = caracteristiques_devis(dv, voc)
        c["ex_rouleau"] = ex_par_rouleau_devis(ex_classeur.get(int(c["devis_id"])), dv.get("filename"))
        c.update({
            "filename": dv.get("filename"),
            "client": dv.get("client"),
            "date_devis": dv.get("date_devis"),
            "format_h": dv.get("format_h"),
            "format_v": dv.get("format_v"),
            "laize": dv.get("laize"),
            "qte_etiquettes": dv.get("qte_etiquettes"),
            "vitesse_theorique": dv.get("vitesse_theorique"),
            "papier": " ".join(x for x in (car["famille"], car["qualificatif"]) if x),
            "colle": " / ".join(car["colles"]),
            "rejete": c["devis_id"] in rejetes,
        })
    return classes


def normaliser_recherche(txt) -> str:
    t = unicodedata.normalize("NFD", str(txt or "").lower())
    return "".join(ch for ch in t if unicodedata.category(ch) != "Mn")


@router.post("/api/rentabilite/links/{planning_entry_id}/valider")
def valider_lien(planning_entry_id: int, request: Request):
    """Confirme une proposition : orange → vert."""
    user = require_rentabilite(request)
    now = datetime.now().isoformat()
    with get_db() as conn:
        if not _colonnes_rent_links(conn):
            raise HTTPException(409, "Migration des liaisons automatiques non appliquée.")
        lien = conn.execute(
            "SELECT devis_id FROM rent_links WHERE planning_entry_id=?",
            (planning_entry_id,),
        ).fetchone()
        if not lien:
            raise HTTPException(404, "Aucune liaison à valider sur ce dossier")
        if not lien["devis_id"]:
            raise HTTPException(400, "Cette liaison ne porte aucun devis")
        conn.execute(
            "UPDATE rent_links SET valide_par=?, valide_at=?, updated_at=? "
            "WHERE planning_entry_id=?",
            (user.get("email", ""), now, now, planning_entry_id),
        )
        conn.commit()
    return {"success": True, "valide_at": now}


def _colonne_prix_confirme(conn) -> bool:
    return "prix_confirme" in {r[1] for r in conn.execute("PRAGMA table_info(rent_links)").fetchall()}


@router.get("/api/rentabilite/devis-a-revoir")
def devis_a_revoir(request: Request):
    """Les rattachements validés dont le prix vendu n'est pas celui du devis."""
    require_rentabilite(request)
    from app.services.rentabilite_prix import a_revoir
    with get_db() as conn:
        return a_revoir(conn)


@router.put("/api/rentabilite/links/{planning_entry_id}/prix-confirme")
async def confirmer_prix(planning_entry_id: int, request: Request):
    """« C'est le bon devis » : `{prix}` vu à l'écran, ou null pour remettre à revoir."""
    user = require_rentabilite(request)
    prix = (await request.json()).get("prix")
    if prix is not None:
        try:
            prix = float(prix)
        except (TypeError, ValueError):
            prix = 0.0
        if not 0 < prix < 1e6:
            raise HTTPException(400, "Prix invalide — un montant en euros au mille est attendu.")
    with get_db() as conn:
        if not _colonne_prix_confirme(conn):
            raise HTTPException(409, "Migration du prix confirmé non appliquée.")
        n = conn.execute(
            "UPDATE rent_links SET prix_confirme=?, prix_confirme_par=?, prix_confirme_at=? "
            "WHERE planning_entry_id=? AND devis_id IS NOT NULL",
            (prix, user.get("email", "") if prix else None, datetime.now().isoformat() if prix else None,
             planning_entry_id)).rowcount
        if not n:
            raise HTTPException(404, "Aucun devis rattaché à ce dossier")
        conn.commit()
    from app.services.rentabilite_reel import oublier_fiche
    oublier_fiche(planning_entry_id)
    return {"success": True}


def _colonnes_palier(conn) -> bool:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(rent_links)").fetchall()}
    return "qte_retenue" in cols


@router.post("/api/rentabilite/links/{planning_entry_id}/palier")
async def retenir_palier(planning_entry_id: int, request: Request):
    """Confirme la quantité sur laquelle comparer ce dossier à son devis.

    Le corps porte `qte_retenue` — la quantité visée, pas forcément un palier —
    et `palier_rang` quand elle correspond à l'un d'eux. Tant que cette route
    n'a pas été appelée, la comparaison garde les temps du classeur.
    """
    user = require_rentabilite(request)
    body = await request.json()
    try:
        qte = float(body.get("qte_retenue") or 0)
    except (TypeError, ValueError):
        raise HTTPException(400, "Quantité invalide.")
    if qte <= 0:
        raise HTTPException(400, "Quantité invalide — valeur strictement positive attendue.")

    rang = body.get("palier_rang")
    rang = int(rang) if str(rang or "").strip().isdigit() else None
    now = datetime.now().isoformat()

    with get_db() as conn:
        if not _colonnes_palier(conn):
            raise HTTPException(409, "Migration du palier retenu non appliquée.")
        lien = conn.execute(
            "SELECT devis_id FROM rent_links WHERE planning_entry_id=?",
            (planning_entry_id,),
        ).fetchone()
        if not lien or not lien["devis_id"]:
            raise HTTPException(404, "Aucun devis rattaché à ce dossier")
        conn.execute(
            "UPDATE rent_links SET qte_retenue=?, palier_rang=?, palier_valide_at=?, "
            "palier_valide_par=?, updated_at=? WHERE planning_entry_id=?",
            (qte, rang, now, user.get("email", ""), now, planning_entry_id),
        )
        conn.commit()
    return {"success": True, "qte_retenue": qte, "palier_rang": rang, "valide_at": now}


@router.delete("/api/rentabilite/links/{planning_entry_id}/palier")
def annuler_palier(planning_entry_id: int, request: Request):
    """Revient aux temps du classeur, tels que le devis les porte."""
    require_rentabilite(request)
    now = datetime.now().isoformat()
    with get_db() as conn:
        if not _colonnes_palier(conn):
            raise HTTPException(409, "Migration du palier retenu non appliquée.")
        conn.execute(
            "UPDATE rent_links SET qte_retenue=NULL, palier_rang=NULL, "
            "palier_valide_at=NULL, palier_valide_par=NULL, updated_at=? "
            "WHERE planning_entry_id=?",
            (now, planning_entry_id),
        )
        conn.commit()
    return {"success": True}


@router.delete("/api/rentabilite/links/{planning_entry_id}")
def supprimer_lien(planning_entry_id: int, request: Request):
    """Rejette une proposition, ou défait une liaison.

    Les dossiers de production liés restent : ils ont été saisis à part et ne
    dépendent pas du devis.
    """
    user = require_rentabilite(request)
    with get_db() as conn:
        lien = conn.execute(
            "SELECT devis_id FROM rent_links WHERE planning_entry_id=?", (planning_entry_id,)
        ).fetchone()
        # Le couple refusé est mémorisé : le moteur tourne tout seul, et sans
        # cette trace il reproposerait le même devis au passage suivant.
        if lien and lien["devis_id"] and _table_existe(conn, "rent_rejets"):
            conn.execute(
                "INSERT OR IGNORE INTO rent_rejets "
                "(planning_entry_id, devis_id, rejete_par, rejete_at) VALUES (?,?,?,?)",
                (planning_entry_id, int(lien["devis_id"]), user.get("email", ""),
                 datetime.now().isoformat()),
            )
        n = conn.execute(
            "DELETE FROM rent_links WHERE planning_entry_id=?", (planning_entry_id,)
        ).rowcount
        conn.commit()
    return {"success": True, "supprime": n}


def _comparaison_planning(conn, planning_entry_id: int,
                          dossiers_si_aucun_lien: Optional[list] = None,
                          au_dossier: bool = False) -> Optional[dict]:
    """Comparaison devis / réel d'un créneau, ou None s'il n'a pas de devis.

    Une seule écriture du calcul : la Rentabilité et le détail d'un dossier
    dans la synthèse de MyProd affichent le même chiffre.

    `dossiers_si_aucun_lien` : saisies à comparer quand le créneau n'a encore
    aucun dossier de production rattaché (le créneau porte alors lui-même la
    référence du dossier).

    `au_dossier` : le devis est ramené à la quantité du dossier terminé (un
    devis de 3 750 000 face à une ligne de 945 000 affichait −79 % de temps)."""
    link = conn.execute(
        "SELECT devis_id FROM rent_links WHERE planning_entry_id=?",
        (planning_entry_id,),
    ).fetchone()
    if not link or not link["devis_id"]:
        return None
    d = conn.execute("SELECT * FROM devis WHERE id=?", (int(link["devis_id"]),)).fetchone()
    if not d:
        return None
    prod = conn.execute(
        "SELECT no_dossier FROM rent_prod_links WHERE planning_entry_id=?",
        (planning_entry_id,),
    ).fetchall()
    no_dossiers = [r["no_dossier"] for r in prod] or list(dossiers_si_aucun_lien or [])
    etat = _palier_du_lien(conn, planning_entry_id, d, _qte_of(conn, planning_entry_id))
    from app.services.calage_cloture import part_vitesse_entree
    ramener = None
    if au_dossier:
        from app.services.rentabilite_reel import taille_du_dossier
        ramener = taille_du_dossier(conn, planning_entry_id, no_dossiers, etat["devis"])
    res = _comparaison_from_no_dossiers(conn, etat["devis"], no_dossiers,
                                        part_vitesse_entree(conn, planning_entry_id), ramener)
    res["ramene"] = ramener
    # Le devis d'origine reste exposé tel quel : l'écran doit pouvoir dire
    # « le classeur chiffrait 500 000, on compare sur 1 000 000 ».
    res["palier"] = etat["palier"]
    res["proposition_palier"] = etat["proposition"]
    res["devis_origine"] = dict(d)
    res["planning_entry_id"] = planning_entry_id
    return res


def comparaison_pour_dossier(conn, no_dossier: str) -> Optional[dict]:
    """Comparaison devis / réel du créneau auquel ce numéro de dossier est lié.

    Le lien de rentabilité (`rent_prod_links`) fait foi ; à défaut, le créneau
    du planning qui porte cette référence et un devis. None sinon."""
    ref = (no_dossier or "").strip()
    if not ref:
        return None
    ids = [r[0] for r in conn.execute(
        "SELECT planning_entry_id FROM rent_prod_links WHERE TRIM(no_dossier) = ?", (ref,)
    ).fetchall()]
    if not ids:
        ids = [r[0] for r in conn.execute(
            """SELECT pe.id FROM planning_entries pe
                 JOIN rent_links l ON l.planning_entry_id = pe.id AND l.devis_id IS NOT NULL
                WHERE TRIM(pe.reference) = ? OR TRIM(COALESCE(pe.numero_of, '')) = ?
                ORDER BY pe.id DESC""",
            (ref, ref),
        ).fetchall()]
    for pe_id in ids:
        # Créneau trouvé par sa référence : s'il n'a aucun dossier rattaché,
        # ses saisies sont celles de ce dossier.
        res = _comparaison_planning(conn, int(pe_id), dossiers_si_aucun_lien=[ref], au_dossier=True)
        if res and res.get("reel") is not None:
            return res
    return None


@router.get("/api/rentabilite/planning/{planning_entry_id}/comparaison")
def comparaison_for_planning(planning_entry_id: int, request: Request):
    """Comparaison basée sur le devis lié + les no_dossier liés à une entrée planning."""
    require_rentabilite(request)
    with get_db() as conn:
        ex = conn.execute("SELECT id FROM planning_entries WHERE id=?", (planning_entry_id,)).fetchone()
        if not ex:
            raise HTTPException(404, "Entrée planning introuvable")
        res = _comparaison_planning(conn, planning_entry_id)
        if res is None:
            link = conn.execute(
                "SELECT devis_id FROM rent_links WHERE planning_entry_id=?", (planning_entry_id,)
            ).fetchone()
            if link and link["devis_id"]:
                raise HTTPException(404, "Devis introuvable")
            return {"devis": None, "reel": None, "message": "Aucun devis lié"}
        res.pop("planning_entry_id", None)
        return res


@router.get("/api/rentabilite/no-dossiers")
def suggest_no_dossiers(request: Request, q: str = "", limit: int = 12):
    """Suggestions no_dossier depuis production_data (pour autocomplétion)."""
    require_rentabilite(request)
    qn = str(q or "").strip()
    try:
        lim = max(1, min(int(limit), 50))
    except Exception:
        lim = 12
    with get_db() as conn:
        if qn:
            rows = conn.execute(
                """
                SELECT DISTINCT no_dossier
                FROM production_data
                WHERE no_dossier IS NOT NULL AND TRIM(no_dossier) != ''
                  AND LOWER(no_dossier) LIKE LOWER(?)
                ORDER BY no_dossier
                LIMIT ?
                """,
                (f"%{qn}%", lim),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT DISTINCT no_dossier
                FROM production_data
                WHERE no_dossier IS NOT NULL AND TRIM(no_dossier) != ''
                ORDER BY no_dossier
                LIMIT ?
                """,
                (lim,),
            ).fetchall()
    return [r["no_dossier"] for r in rows]

# ── Import d'un devis ─────────────────────────────────────────────
def _extension(filename: str) -> str:
    return (filename or "").lower().rsplit(".", 1)[-1] if "." in (filename or "") else ""


def _conserver_fichier(contents: bytes, filename: str) -> str:
    """Range le devis d'origine et rend son chemin relatif.

    Le nom est généré ici : rien de ce que l'utilisateur envoie n'entre dans
    le chemin, sauf l'extension, déjà validée contre une liste blanche.
    """
    try:
        os.makedirs(DEVIS_UPLOAD_DIR, exist_ok=True)
        ext = _extension(filename) or "bin"
        nom = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}.{ext}"
        with open(os.path.join(DEVIS_UPLOAD_DIR, nom), "wb") as f:
            f.write(contents)
        return nom
    except Exception:
        # Conserver le fichier est un confort d'audit, pas une condition de
        # l'import : un disque plein ne doit pas bloquer une lecture de devis.
        return ""


@router.post("/api/rentabilite/devis/import")
async def import_devis(request: Request, file: UploadFile = File(...),
                       forcer_ia: int = 0):
    """Lit un devis et rend une PROPOSITION — aucun enregistrement ici.

    `forcer_ia=1` redemande une lecture au modèle alors même que le parser a
    trouvé les champs clés : c'est le bouton « Relire avec l'IA » de l'écran
    de validation, quand il manque un indicateur secondaire.
    """
    user = require_rentabilite(request)
    contents = await file.read()
    filename = file.filename or "devis.xlsx"

    ext = _extension(filename)
    if ext not in DEVIS_EXTENSIONS_ACCEPTEES:
        raise HTTPException(
            400,
            "Format non accepté — formats lus : "
            + ", ".join(DEVIS_EXTENSIONS_ACCEPTEES) + ".",
        )
    if len(contents) > DEVIS_MAX_FILE_MB * 1024 * 1024:
        raise HTTPException(
            400, f"Fichier trop volumineux — {DEVIS_MAX_FILE_MB} Mo maximum."
        )

    with ia_usage.suivi(user, "devis", "rentabilite"):
        resultat = extraire_devis(
            contents, filename,
            content_type=(file.content_type or ""),
            forcer_ia=bool(forcer_ia),
        )
    resultat["fichier_chemin"] = _conserver_fichier(contents, filename)
    resultat["fichier_mime"] = file.content_type or ""

    # Même empreinte que pour l'agent. Déposer deux fois le même classeur est
    # le geste le plus banal du monde — on l'a vu produire deux lignes
    # identiques dans la bibliothèque — et rien ne le signalait.
    resultat["empreinte"] = hashlib.sha256(contents).hexdigest()
    resultat["doublon_de"] = _devis_par_empreinte(resultat["empreinte"])
    return resultat


def _devis_par_empreinte(empreinte: str):
    """Le devis déjà en base portant ce contenu, s'il existe."""
    if not empreinte:
        return None
    with get_db() as conn:
        if "empreinte" not in _colonnes_devis(conn):
            return None
        row = conn.execute(
            "SELECT id, client, filename, date_devis FROM devis WHERE empreinte=?",
            (empreinte,),
        ).fetchone()
    return dict(row) if row else None


# ── Valider et sauvegarder un devis ──────────────────────────────
@router.post("/api/rentabilite/devis")
async def create_devis(request: Request):
    user = require_rentabilite(request)
    body = await request.json()

    now = datetime.now().isoformat()

    # Le même fichier déjà enregistré : on rend la ligne existante au lieu
    # d'en créer une seconde. L'index unique sur l'empreinte l'interdirait de
    # toute façon — autant répondre proprement plutôt que par une erreur 500.
    empreinte = str(body.get("empreinte") or "")
    if empreinte:
        deja = _devis_par_empreinte(empreinte)
        if deja:
            return {"success": True, "doublon": True, "devis_id": deja["id"],
                    "message": "Ce fichier est déjà enregistré."}

    with get_db() as conn:
        cursor = conn.execute(
            """INSERT INTO devis
               (filename, client, date_devis, format_h, format_v, laize, nb_couleurs,
                temps_calage_mn, metrage_calage_ml, temps_production_mn,
                metrage_production_ml, vitesse_theorique, qte_etiquettes, gache,
                statut, note, imported_at, imported_by)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                body.get("filename", ""),
                body.get("client", ""),
                body.get("date_devis", ""),
                body.get("format_h", 0),
                body.get("format_v", 0),
                body.get("laize", 0),
                body.get("nb_couleurs", 0),
                body.get("temps_calage_mn", 0),
                body.get("metrage_calage_ml", 0),
                body.get("temps_production_mn", 0),
                body.get("metrage_production_ml", 0),
                body.get("vitesse_theorique", 0),
                body.get("qte_etiquettes", 0),
                body.get("gache", 0),
                "en_attente",
                body.get("note", ""),
                now,
                user["email"],
            )
        )
        devis_id = cursor.lastrowid

        # Le calage impression vit dans des colonnes ajoutées par migration :
        # écriture séparée, pour qu'une base pas encore migrée enregistre
        # quand même le devis au lieu de refuser l'import.
        cols_avant = {r[1] for r in conn.execute("PRAGMA table_info(devis)").fetchall()}
        if "temps_calage_impression_mn" in cols_avant:
            conn.execute(
                """UPDATE devis SET temps_calage_impression_mn=?,
                          metrage_calage_impression_ml=? WHERE id=?""",
                (
                    body.get("temps_calage_impression_mn", 0) or 0,
                    body.get("metrage_calage_impression_ml", 0) or 0,
                    devis_id,
                ),
            )

        # Traçabilité de la lecture. `extraction_json` garde, champ par champ,
        # la source et la confiance affichées au moment de la validation :
        # c'est ce qui permet, des mois après, de rouvrir la bonne cellule
        # plutôt que de rejouer une extraction avec un modèle qui a changé.
        cols_devis = {r[1] for r in conn.execute("PRAGMA table_info(devis)").fetchall()}
        if "extraction_methode" in cols_devis:
            conn.execute(
                """UPDATE devis SET extraction_methode=?, extraction_modele=?,
                          extraction_json=?, coherence_json=?,
                          fichier_chemin=?, fichier_mime=?,
                          valide_par=?, valide_at=?
                   WHERE id=?""",
                (
                    body.get("extraction_methode") or "manuel",
                    body.get("extraction_modele") or "",
                    json.dumps(body.get("champs") or {}, ensure_ascii=False),
                    json.dumps(body.get("coherence") or [], ensure_ascii=False),
                    body.get("fichier_chemin") or "",
                    body.get("fichier_mime") or "",
                    user["email"],
                    now,
                    devis_id,
                ),
            )

        if empreinte and "empreinte" in cols_devis:
            conn.execute(
                "UPDATE devis SET empreinte=?, source=?, a_verifier=0 WHERE id=?",
                (empreinte, "manuel", devis_id),
            )

        _remplacer_indicateurs(conn, devis_id, body.get("indicateurs") or [], now)
        # Les postes en euros se relisent dans le fichier conservé à la
        # lecture : l'écran de validation n'a pas à les transporter. Jamais
        # bloquant — un devis sans chiffrage reste un devis.
        try:
            from app.services import devis_chiffrage
            devis_chiffrage.relire_depuis_fichier(conn, devis_id)
        except Exception:
            pass
        conn.commit()
        # Un devis de plus peut trancher un dossier resté sans proposition.
        # Jamais au prix de l'enregistrement : le devis est déjà en base.
        try:
            if _colonnes_rent_links(conn):
                rapprocher(conn)
        except Exception:
            pass
    return {"success": True, "devis_id": devis_id}


def _remplacer_indicateurs(conn, devis_id: int, indicateurs: list, now: str) -> int:
    """Pose les indicateurs hors socle validés pour ce devis.

    Remplacement complet plutôt qu'ajout : rejouer un import corrige les
    valeurs au lieu d'empiler deux versions du même libellé.
    """
    tables = {
        r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if "devis_indicateurs" not in tables:
        return 0

    conn.execute("DELETE FROM devis_indicateurs WHERE devis_id=?", (devis_id,))
    poses = 0
    for ind in indicateurs:
        libelle = str((ind or {}).get("libelle") or "").strip()
        if not libelle:
            continue
        valeur_nombre = ind.get("valeur_nombre")
        try:
            valeur_nombre = float(valeur_nombre) if valeur_nombre is not None else None
        except (TypeError, ValueError):
            valeur_nombre = None
        conn.execute(
            """INSERT OR REPLACE INTO devis_indicateurs
               (devis_id, libelle, valeur_nombre, valeur_texte, unite,
                source, confiance, origine, cree_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                devis_id, libelle, valeur_nombre,
                str(ind.get("valeur_texte") or ""),
                str(ind.get("unite") or ""),
                str(ind.get("source") or ""),
                str(ind.get("confiance") or ""),
                str(ind.get("origine") or "ia"),
                now,
            ),
        )
        poses += 1
    return poses


# ── Indicateurs hors socle d'un devis ─────────────────────────────
@router.get("/api/rentabilite/devis/{devis_id}/indicateurs")
def get_indicateurs(devis_id: int, request: Request):
    """Les indicateurs du devis que le socle comparable ne prévoit pas."""
    require_rentabilite(request)
    with get_db() as conn:
        tables = {
            r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "devis_indicateurs" not in tables:
            return []
        rows = conn.execute(
            "SELECT * FROM devis_indicateurs WHERE devis_id=? ORDER BY libelle",
            (devis_id,),
        ).fetchall()
    return [dict(r) for r in rows]


# ── Liste des devis ───────────────────────────────────────────────
@router.get("/api/rentabilite/devis")
def list_devis(request: Request):
    """Tous les devis. `nb_rattachements` compte les dossiers du planning qui
    portent ce devis (`rent_links`) : c'est lui qui dit « sans dossier »,
    l'ancienne table `devis_dossiers` n'étant plus alimentée."""
    require_rentabilite(request)
    with get_db() as conn:
        rows = conn.execute(
            """SELECT d.*,
                      COUNT(dd.id) as nb_dossiers_lies,
                      (SELECT COUNT(*) FROM rent_links l WHERE l.devis_id = d.id)
                        AS nb_rattachements
               FROM devis d
               LEFT JOIN devis_dossiers dd ON dd.devis_id=d.id
               GROUP BY d.id
               ORDER BY d.imported_at DESC"""
        ).fetchall()
        from app.services import devis_chiffrage
        lus = {int(r["devis_id"]): r["prix_vente"] for r in conn.execute(
            "SELECT devis_id, prix_vente FROM devis_chiffrage").fetchall()} \
            if devis_chiffrage.table_presente(conn) else {}
    out = []
    for r in rows:
        did, present = int(r["id"]), devis_chiffrage.chemin_fichier(_texte(r, "fichier_chemin")) is not None
        out.append({**dict(r), "fichier_present": present,
                    "montants": devis_chiffrage.etat_montants(did in lus, lus.get(did), present)})
    return out


@router.get("/api/rentabilite/devis/{devis_id}/fichier")
def telecharger_devis(devis_id: int, request: Request):
    """Le devis d'origine, tel qu'il a été reçu. Toujours en téléchargement."""
    require_rentabilite(request)
    from app.services import devis_chiffrage
    with get_db() as conn:
        d = conn.execute("SELECT filename, fichier_chemin FROM devis WHERE id=?", (devis_id,)).fetchone()
    if not d:
        raise HTTPException(404, "Devis introuvable.")
    chemin = devis_chiffrage.chemin_fichier(d["fichier_chemin"])
    if not chemin:
        raise HTTPException(404, "Le fichier de ce devis n'est plus sur le serveur.")
    # Le nom d'origine, sinon celui du serveur ; l'extension est celle du fichier servi.
    ext = _extension(chemin)
    nom = os.path.basename(str(d["filename"] or "").replace("\\", "/")) or os.path.basename(chemin)
    nom = "".join(c for c in nom if c.isprintable())
    if _extension(nom) != ext:
        nom += "." + ext
    return FileResponse(chemin, media_type="application/octet-stream", filename=nom,
                        headers={"X-Content-Type-Options": "nosniff"})


# ── Détail d'un devis ─────────────────────────────────────────────
@router.get("/api/rentabilite/devis/{devis_id}")
def get_devis(devis_id: int, request: Request):
    require_rentabilite(request)
    with get_db() as conn:
        d = conn.execute("SELECT * FROM devis WHERE id=?", (devis_id,)).fetchone()
        if not d:
            raise HTTPException(status_code=404, detail="Devis non trouvé")
        dossiers = conn.execute(
            "SELECT no_dossier FROM devis_dossiers WHERE devis_id=?", (devis_id,)
        ).fetchall()
    return {**dict(d), "dossiers_lies": [r["no_dossier"] for r in dossiers]}


# ── Modifier un devis ─────────────────────────────────────────────
@router.put("/api/rentabilite/devis/{devis_id}")
async def update_devis(devis_id: int, request: Request):
    user = require_rentabilite(request)
    body = await request.json()
    with get_db() as conn:
        ex = conn.execute("SELECT * FROM devis WHERE id=?", (devis_id,)).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Devis non trouvé")
        conn.execute(
            """UPDATE devis SET client=?,date_devis=?,format_h=?,format_v=?,laize=?,
               nb_couleurs=?,temps_calage_mn=?,metrage_calage_ml=?,temps_production_mn=?,
               metrage_production_ml=?,vitesse_theorique=?,qte_etiquettes=?,gache=?,note=?
               WHERE id=?""",
            (
                body.get("client", ex["client"]),
                body.get("date_devis", ex["date_devis"]),
                body.get("format_h", ex["format_h"]),
                body.get("format_v", ex["format_v"]),
                body.get("laize", ex["laize"]),
                body.get("nb_couleurs", ex["nb_couleurs"]),
                body.get("temps_calage_mn", ex["temps_calage_mn"]),
                body.get("metrage_calage_ml", ex["metrage_calage_ml"]),
                body.get("temps_production_mn", ex["temps_production_mn"]),
                body.get("metrage_production_ml", ex["metrage_production_ml"]),
                body.get("vitesse_theorique", ex["vitesse_theorique"]),
                body.get("qte_etiquettes", ex["qte_etiquettes"]),
                body.get("gache", ex["gache"]),
                body.get("note", ex["note"]),
                devis_id,
            )
        )
        # Colonnes ajoutées par migration : modifiées à part, pour ne pas faire
        # échouer l'édition sur une base qui ne les a pas encore.
        cols_devis = {r[1] for r in conn.execute("PRAGMA table_info(devis)").fetchall()}

        # Quelqu'un vient de relire ce devis à l'écran : la provenance corrigée
        # remplace l'ancienne, et le doute levé par l'agent n'a plus lieu
        # d'être — c'est précisément ce que « Modifier » signifie.
        if body.get("champs") and "extraction_json" in cols_devis:
            conn.execute(
                "UPDATE devis SET extraction_json=?, valide_par=?, valide_at=? WHERE id=?",
                (json.dumps(body.get("champs") or {}, ensure_ascii=False),
                 user.get("email", ""), datetime.now().isoformat(), devis_id),
            )
        if "a_verifier" in cols_devis:
            conn.execute("UPDATE devis SET a_verifier=0, note='' WHERE id=?", (devis_id,))

        if "temps_calage_impression_mn" in cols_devis:
            conn.execute(
                """UPDATE devis SET temps_calage_impression_mn=?,
                          metrage_calage_impression_ml=? WHERE id=?""",
                (
                    body.get("temps_calage_impression_mn",
                             _colonne(ex, "temps_calage_impression_mn")),
                    body.get("metrage_calage_impression_ml",
                             _colonne(ex, "metrage_calage_impression_ml")),
                    devis_id,
                ),
            )
        conn.commit()
    return {"success": True}


@router.get("/api/rentabilite/a-venir-sans-devis/count")
def a_venir_sans_devis_count(request: Request):
    """Compteur des pastilles « Rentabilité » (barre latérale) et « Pilotage » :
    dossiers planifiés après aujourd'hui sans devis rattaché. Même calcul que
    la notification `prod.devis_a_traiter` du portail, donc même nombre."""
    require_rentabilite(request)
    from app.services.notifications import dossiers_a_venir_sans_devis
    with get_db() as conn:
        return {"total": len(dossiers_a_venir_sans_devis(conn))}


@router.put("/api/rentabilite/machines/{machine_id}/suivi-devis")
async def basculer_suivi_devis(machine_id: int, request: Request):
    """Compter ou non les dossiers d'une machine dans les « devis à lier »
    (tuile Sans devis, filtres, pastilles, notification du portail)."""
    require_rentabilite(request)
    body = await request.json()
    suivi = 1 if body.get("suivi") else 0
    with get_db() as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(machines)").fetchall()}
        if "rent_suivi_devis" not in cols:
            raise HTTPException(409, "Migration machines_suivi_devis non appliquée.")
        cur = conn.execute("UPDATE machines SET rent_suivi_devis=? WHERE id=?", (suivi, machine_id))
        if not cur.rowcount:
            raise HTTPException(404, "Machine introuvable.")
        conn.commit()
    return {"success": True, "suivi": suivi}


@router.put("/api/rentabilite/machines/{machine_id}/part-vitesse-devis")
async def regler_part_vitesse_devis(machine_id: int, request: Request):
    """Part de la vitesse conducteur que vaut la vitesse du devis sur cette
    machine (0,8 = le devis vaut 80 %). `part` null remet la valeur par
    défaut de config.py."""
    require_rentabilite(request)
    from app.services.calage_cloture import part_valide
    body = await request.json()
    brut = body.get("part")
    part = None
    if brut not in (None, ""):
        part = part_valide(brut)
        if part is None:
            raise HTTPException(400, "Part invalide — valeur entre 30 et 100 %.")
    with get_db() as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(machines)").fetchall()}
        if "rent_part_vitesse_devis" not in cols:
            raise HTTPException(409, "Migration machines_part_vitesse_devis non appliquée.")
        cur = conn.execute("UPDATE machines SET rent_part_vitesse_devis=? WHERE id=?",
                           (part, machine_id))
        if not cur.rowcount:
            raise HTTPException(404, "Machine introuvable.")
        conn.commit()
    return {"success": True, "part": part, "defaut": DEVIS_VITESSE_PART_CONDUCTEUR}


@router.post("/api/rentabilite/devis/{devis_id}/valider")
def valider_devis(devis_id: int, request: Request):
    """Quelqu'un a relu le devis tel qu'il est lu : le doute est levé.

    Le pendant de « Modifier » quand il n'y a rien à modifier. Sans ce geste,
    un devis juste mais ramassé par l'agent restait « à vérifier » à vie, ou
    obligeait à ouvrir l'écran de correction pour l'enregistrer tel quel.
    """
    user = require_rentabilite(request)
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM devis WHERE id=?", (devis_id,)).fetchone():
            raise HTTPException(404, "Devis non trouvé")
        cols = _colonnes_devis(conn)
        now = datetime.now().isoformat()
        if "valide_par" in cols:
            conn.execute("UPDATE devis SET valide_par=?, valide_at=? WHERE id=?",
                         (user.get("email", ""), now, devis_id))
        if "a_verifier" in cols:
            conn.execute("UPDATE devis SET a_verifier=0, note='' WHERE id=?", (devis_id,))
        conn.commit()
    return {"success": True, "valide_at": now}


# ── Supprimer un devis ────────────────────────────────────────────
@router.delete("/api/rentabilite/devis/{devis_id}")
def delete_devis(devis_id: int, request: Request):
    require_rentabilite(request)
    with get_db() as conn:
        conn.execute("DELETE FROM devis_dossiers WHERE devis_id=?", (devis_id,))
        conn.execute("DELETE FROM devis WHERE id=?", (devis_id,))
        conn.commit()
    return {"success": True}


# ── Lier des dossiers à un devis ──────────────────────────────────
@router.put("/api/rentabilite/devis/{devis_id}/dossiers")
async def link_dossiers(devis_id: int, request: Request):
    require_rentabilite(request)
    body = await request.json()
    no_dossiers = body.get("dossiers", [])

    with get_db() as conn:
        ex = conn.execute("SELECT id FROM devis WHERE id=?", (devis_id,)).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Devis non trouvé")
        conn.execute("DELETE FROM devis_dossiers WHERE devis_id=?", (devis_id,))
        for dos in no_dossiers:
            if dos:
                conn.execute(
                    "INSERT INTO devis_dossiers (devis_id, no_dossier) VALUES (?,?)",
                    (devis_id, str(dos).strip()),
                )
        statut = "lie" if no_dossiers else "en_attente"
        conn.execute("UPDATE devis SET statut=? WHERE id=?", (statut, devis_id))
        conn.commit()
    return {"success": True}


# ── Calcul rentabilité devis vs réel ─────────────────────────────
@router.get("/api/rentabilite/devis/{devis_id}/comparaison")
def comparaison(devis_id: int, request: Request):
    """Comparaison devis vs réel.

    Le corps de cette route était une copie mot pour mot de
    `_comparaison_from_no_dossiers` : deux copies, c'est deux corrections à
    faire et une à oublier. C'est précisément ce qui est arrivé au métrage.
    """
    require_rentabilite(request)

    with get_db() as conn:
        d = conn.execute("SELECT * FROM devis WHERE id=?", (devis_id,)).fetchone()
        if not d:
            raise HTTPException(status_code=404, detail="Devis non trouvé")

        no_dossiers = [
            r["no_dossier"] for r in conn.execute(
                "SELECT no_dossier FROM devis_dossiers WHERE devis_id=?", (devis_id,)
            ).fetchall()
        ]
        if not no_dossiers:
            return {"devis": dict(d), "reel": None,
                    "message": "Aucun dossier lié à ce devis"}

        # La machine du devis : celle du dossier au planning qui le porte.
        from app.services.calage_cloture import part_vitesse_entree
        lien = conn.execute(
            "SELECT planning_entry_id FROM rent_links WHERE devis_id=? "
            "ORDER BY planning_entry_id DESC LIMIT 1", (devis_id,)).fetchone()
        part = part_vitesse_entree(conn, lien["planning_entry_id"] if lien else None)
        return _comparaison_from_no_dossiers(conn, d, no_dossiers, part)


# ══════════════════════════════════════════════════════════════════
# Pont — dépôt automatique des devis depuis le partage réseau
#
# Même forme que `/api/bridge/of-scan` : l'agent qui tourne sur un poste du
# réseau SIFA n'a AUCUNE connaissance métier. Il envoie le fichier, le serveur
# décide. Toute l'intelligence — lire le classeur, arbitrer entre trois
# vitesses, détecter un doublon — reste ici, en un seul endroit, où elle se
# corrige sans redéployer quoi que ce soit sur les postes.
# ══════════════════════════════════════════════════════════════════

def _devis_a_verifier(resultat: dict) -> tuple[bool, str]:
    """Ce devis mérite-t-il un coup d'œil, et pourquoi ?

    Sans ce tri, l'import automatique produirait des centaines de lignes
    indistinctes et personne n'irait vérifier la seule qui compte. On lève le
    drapeau sur ce qui est objectivement douteux — un champ clé introuvable,
    une incohérence entre vitesse, temps et métrage — jamais sur une
    impression.
    """
    raisons: list[str] = []
    manquants = resultat.get("champs_cles_manquants") or []
    if manquants:
        from app.services.devis_extraction import CHAMPS_SOCLE
        noms = [CHAMPS_SOCLE.get(c, (c,))[0] for c in manquants]
        raisons.append("non lu : " + ", ".join(noms))
    for alerte in (resultat.get("coherence") or []):
        if alerte.get("niveau") == "avertissement":
            # La forme COURTE quand elle existe. Cette note s'affiche sur une
            # ligne de liste, sous le nom du client : les trois lignes de
            # phrase du message long y noyaient les six cents autres devis.
            # L'explication entiere reste a l'import et au survol.
            raisons.append(alerte.get("court") or alerte.get("message") or "")
    if resultat.get("methode") == "echec":
        raisons.append("aucune lecture automatique n'a abouti")
    return bool(raisons), " · ".join(r for r in raisons if r)[:900]


def _colonnes_devis(conn) -> set:
    return {r[1] for r in conn.execute("PRAGMA table_info(devis)").fetchall()}


def _enregistrer_devis_agent(contents: bytes, filename: str, content_type: str,
                             chemin_origine: str, date_fichier: str) -> dict:
    """Lit un devis déposé par l'agent et l'enregistre, doublons écartés.

    La déduplication porte sur le CONTENU (sha-256), pas sur le nom ni le
    chemin : un devis recopié dans le dossier de l'année suivante, ou renommé
    par son auteur, reste le même document. C'est ce qui rend l'agent
    rejouable autant de fois qu'on veut sans jamais empiler de doublons — et
    donc ce qui permet de ne RIEN déplacer dans un dossier qui ne nous
    appartient pas.
    """
    if not contents:
        raise HTTPException(400, "Fichier vide.")
    ext = _extension(filename)
    if ext not in DEVIS_EXTENSIONS_ACCEPTEES:
        raise HTTPException(400, f"Extension non lue : {ext or '(aucune)'}.")

    empreinte = hashlib.sha256(contents).hexdigest()
    with get_db() as conn:
        cols = _colonnes_devis(conn)
        if "empreinte" in cols:
            deja = conn.execute(
                "SELECT id, client, a_verifier FROM devis WHERE empreinte=?",
                (empreinte,),
            ).fetchone()
            if deja:
                return {"success": True, "doublon": True, "devis_id": deja["id"],
                        "empreinte": empreinte,
                        "message": f"déjà importé (devis #{deja['id']})"}

    # Le chemin sur le partage sert de repli pour le client : le modèle maison
    # arrive prérempli « Mon client » et beaucoup ne le remplacent pas, alors
    # que le dossier de rangement, lui, porte le vrai nom.
    with ia_usage.suivi({"nom": "Pont API (agent devis)"}, "devis", "bridge"):
        resultat = extraire_devis(contents, filename, content_type=content_type,
                                  chemin_origine=chemin_origine)
    apercu = resultat.get("preview") or {}
    a_verifier, motif = _devis_a_verifier(resultat)

    # La date du fichier sur le partage vaut mieux que celle de l'import : une
    # reprise complète daterait sinon tous les devis du jour de la reprise.
    date_devis = apercu.get("date_devis") or (date_fichier or "")[:10]
    now = datetime.now().isoformat()
    chemin = _conserver_fichier(contents, filename)

    with get_db() as conn:
        cols = _colonnes_devis(conn)
        cur = conn.execute(
            """INSERT INTO devis
               (filename, client, date_devis, format_h, format_v, laize, nb_couleurs,
                temps_calage_mn, metrage_calage_ml, temps_production_mn,
                metrage_production_ml, vitesse_theorique, qte_etiquettes, gache,
                statut, note, imported_at, imported_by)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                filename, apercu.get("client") or "", date_devis,
                apercu.get("format_h") or 0, apercu.get("format_v") or 0,
                apercu.get("laize") or 0, apercu.get("nb_couleurs") or 0,
                apercu.get("temps_calage_mn") or 0, apercu.get("metrage_calage_ml") or 0,
                apercu.get("temps_production_mn") or 0, apercu.get("metrage_production_ml") or 0,
                apercu.get("vitesse_theorique") or 0, apercu.get("qte_etiquettes") or 0,
                apercu.get("gache") or 0,
                "en_attente", motif, now, "agent:devis",
            ),
        )
        devis_id = cur.lastrowid

        if "temps_calage_impression_mn" in cols:
            conn.execute(
                "UPDATE devis SET temps_calage_impression_mn=?, "
                "metrage_calage_impression_ml=? WHERE id=?",
                (apercu.get("temps_calage_impression_mn") or 0,
                 apercu.get("metrage_calage_impression_ml") or 0, devis_id),
            )
        if "extraction_methode" in cols:
            conn.execute(
                """UPDATE devis SET extraction_methode=?, extraction_modele=?,
                          extraction_json=?, coherence_json=?,
                          fichier_chemin=?, fichier_mime=? WHERE id=?""",
                (
                    resultat.get("methode") or "", resultat.get("modele") or "",
                    json.dumps(resultat.get("champs") or {}, ensure_ascii=False),
                    json.dumps(resultat.get("coherence") or [], ensure_ascii=False),
                    chemin, content_type or "", devis_id,
                ),
            )
        if "empreinte" in cols:
            conn.execute(
                "UPDATE devis SET empreinte=?, source=?, a_verifier=?, chemin_origine=? "
                "WHERE id=?",
                (empreinte, "agent", 1 if a_verifier else 0,
                 (chemin_origine or "")[:400], devis_id),
            )

        _remplacer_indicateurs(conn, devis_id, resultat.get("indicateurs") or [], now)
        from app.services import devis_chiffrage
        devis_chiffrage.lire_et_enregistrer(conn, devis_id, contents, filename)
        conn.commit()

    return {
        "success": True, "doublon": False, "devis_id": devis_id,
        "empreinte": empreinte, "methode": resultat.get("methode"),
        "a_verifier": a_verifier,
        "statut": "a_verifier" if a_verifier else "lu",
        "message": (motif if a_verifier else "lu sans réserve"),
    }


# ── Chiffrage d'un devis et paramètres de rentabilité ─────────────
def _chiffrage_complet(conn, devis_id: int) -> dict:
    """Postes lus, calcul du moteur et contrôle contre le classeur."""
    from app.services import devis_chiffrage, rentabilite_parametres
    from app.services.rentabilite_calcul import calcul_devis, controler_devis, sensibilite

    devis = conn.execute("SELECT * FROM devis WHERE id=?", (devis_id,)).fetchone()
    if not devis:
        raise HTTPException(404, "Devis introuvable.")
    socle = {c: _colonne(devis, c) for c in (
        "laize", "gache", "vitesse_theorique", "metrage_production_ml", "temps_production_mn",
        "metrage_calage_ml", "metrage_calage_impression_ml", "temps_calage_mn",
        "temps_calage_impression_mn", "qte_etiquettes", "format_h", "format_v", "nb_couleurs")}
    indicateurs = {}
    if _table_existe(conn, "devis_indicateurs"):
        for r in conn.execute(
            "SELECT libelle, valeur_nombre, source FROM devis_indicateurs WHERE devis_id=?",
            (devis_id,),
        ).fetchall():
            if r["valeur_nombre"] is not None:
                indicateurs[r["libelle"]] = {"valeur": r["valeur_nombre"], "source": r["source"]}

    ch = devis_chiffrage.chiffrage_du_devis(conn, devis_id)
    if ch is None:
        # Devis importé avant la lecture des postes : on tente le fichier.
        if devis_chiffrage.relire_depuis_fichier(conn, devis_id) is not None:
            conn.commit()
            ch = devis_chiffrage.chiffrage_du_devis(conn, devis_id)
    if ch is None:
        return {"devis_id": devis_id, "chiffrage": None,
                "alertes": _alertes_lecture_devis(devis, socle, indicateurs, []),
                "message": "Postes en euros non lus — fichier d'origine absent ou table non migrée."}

    params = rentabilite_parametres.lire(conn)
    valeurs = ch["valeurs"]
    calcul = calcul_devis(valeurs)
    controles = controler_devis(valeurs, _colonne(devis, "laize") or None,
                                params["tolerance_controle_pct"])
    return {
        "socle": socle,
        "indicateurs": indicateurs,
        "alertes": _alertes_lecture_devis(devis, socle, indicateurs, controles),
        "sensibilite": sensibilite(valeurs, socle, params["seuil_mb_pct"], params["seuil_cout_horaire"]),
        "devis_id": devis_id,
        "chiffrage": valeurs,
        "sources": ch["sources"],
        "libelles": {k: {"libelle": l, "unite": u}
                     for k, (l, u) in devis_chiffrage.LIBELLES.items()},
        "lu_at": ch["lu_at"],
        "calcul": calcul,
        "controles": controles,
        "controle_ok": all(c["ok"] for c in controles) if controles else None,
        "seuils": {"mb_pct": params["seuil_mb_pct"],
                   "cout_horaire": params["seuil_cout_horaire"]},
    }


def _alertes_lecture_devis(devis, socle: dict, indicateurs: dict, controles: list) -> list[dict]:
    """Ce qui doit sauter aux yeux en ouvrant un devis, avant tout chiffre.

    Trois sources : les incohérences du classeur lui-même (laize de production
    sous la laize mini), les contrôles de cohérence posés à la lecture
    (quantité du nom de fichier contre celle des calculs…), et les montants que
    le moteur ne retrouve pas (libellé mal lu ou formule modifiée).
    """
    alertes: list[dict] = []
    laize = float(socle.get("laize") or 0)
    mini = float((indicateurs.get("Laize mini") or {}).get("valeur") or 0)
    if laize and mini and laize + 0.01 < mini:
        alertes.append({"niveau": "avertissement",
                        "message": f"Laize de production {laize:g} mm inférieure à la laize mini {mini:g} mm.",
                        "detail": "Vérifier l'échenillage ou le nombre de fronts."})
    # Contrôles posés à la lecture : les AVERTISSEMENTS seulement — les
    # informations (« le devis chiffre trois quantités ») chargeaient l'écran
    # sans rien demander. Une quantité de fichier qui est un multiple exact de
    # celle des calculs n'est pas une incohérence (quantites_coherentes).
    from app.services.devis_extraction import quantites_coherentes, _RE_QTE_NOM_FICHIER
    qte_calc = float(socle.get("qte_etiquettes") or 0)
    qtes_fichier = [float(b.replace(".", "")) for b in _RE_QTE_NOM_FICHIER.findall(_texte(devis, "filename", ""))]
    quantite_coherente = any(quantites_coherentes(q, qte_calc) for q in qtes_fichier)
    courts = set()
    try:
        for c in json.loads(_texte(devis, "coherence_json", "[]") or "[]"):
            if not (isinstance(c, dict) and c.get("message")):
                continue
            if c.get("court"):
                courts.add(str(c["court"]))
            if (c.get("niveau") or "avertissement") != "avertissement":
                continue
            if quantite_coherente and "qte_etiquettes" in (c.get("champs") or []):
                continue
            alertes.append({"niveau": "avertissement", "message": str(c["message"])})
    except (TypeError, ValueError):
        pass
    # Ce que la note « à vérifier » dit en plus (champ non lu, lecture en échec),
    # sans répéter les contrôles déjà listés : la fenêtre n'affiche plus qu'une liste.
    if int(_colonne(devis, "a_verifier")) == 1:
        note = _texte(devis, "note", "")
        # Les formes courtes contiennent elles-mêmes « · » : on les retire
        # entières avant de découper la note.
        for c in courts:
            note = note.replace(c, "")
        for part in [p.strip() for p in note.split(" · ") if p.strip()]:
            alertes.append({"niveau": "avertissement", "message": part[:1].upper() + part[1:]})
    faux = [c for c in controles if not c["ok"]]
    if faux:
        alertes.append({"niveau": "avertissement",
                        "message": "Montants du classeur non retrouvés par le calcul : "
                                   + ", ".join(c["controle"].split(" =")[0].lower() for c in faux) + ".",
                        "detail": "Libellé mal lu ou formule modifiée dans ce classeur."})
    return alertes


@router.get("/api/rentabilite/devis/{devis_id}/chiffrage")
def get_devis_chiffrage(devis_id: int, request: Request):
    require_rentabilite(request)
    with get_db() as conn:
        return _chiffrage_complet(conn, devis_id)


@router.post("/api/rentabilite/devis/{devis_id}/chiffrage/relire")
def relire_devis_chiffrage(devis_id: int, request: Request):
    """Relit les postes en euros dans le classeur conservé."""
    require_rentabilite(request)
    from app.services import devis_chiffrage
    with get_db() as conn:
        if devis_chiffrage.relire_depuis_fichier(conn, devis_id) is None:
            raise HTTPException(404, "Fichier d'origine du devis introuvable — relecture impossible.")
        conn.commit()
        return _chiffrage_complet(conn, devis_id)


@router.get("/api/rentabilite/planning/{planning_entry_id}/fiche")
def fiche_rentabilite_dossier(planning_entry_id: int, request: Request):
    """Fiche rentabilité d'un dossier : devisé contre réel, en fourchettes.

    Le calcul vit dans `app/services/rentabilite_reel.py` ; cette route ne fait
    que l'exposer."""
    require_rentabilite(request)
    from app.services.rentabilite_reel import fiche_rentabilite
    with get_db() as conn:
        try:
            return fiche_rentabilite(conn, planning_entry_id)
        except LookupError as e:
            raise HTTPException(404, str(e))


# Une relecture de classeur ne se refait pas à chaque ouverture : seulement
# pour un chiffrage lu avant que l'on sache lire les étiquettes par rouleau.
_LU_AVANT_EX_ROULEAU = "2026-11-24"


def caracteristiques_dossier_devis(conn, planning_entry_id: int, devis_id: Optional[int] = None) -> dict:
    """Format, quantité, étiquettes par rouleau, matière et colle, dossier contre devis."""
    from app.services import devis_chiffrage
    from app.services.rentabilite_caracteristiques import comparer
    entree = conn.execute(
        """SELECT e.*, o.format AS of_format, o.qte_etiquettes AS of_qte_etiquettes,
                  o.qte_bobines AS of_qte_bobines, o.conditionnement AS of_conditionnement,
                  o.matiere AS matiere, o.adhesif_label AS adhesif_label, o.ref_adhesif AS ref_adhesif
             FROM planning_entries e LEFT JOIN of_imports o ON o.id = e.of_import_id
            WHERE e.id=?""", (planning_entry_id,)).fetchone()
    if not entree:
        raise LookupError("Entrée planning introuvable")
    if devis_id is None:
        lien = conn.execute("SELECT devis_id FROM rent_links WHERE planning_entry_id=?",
                            (planning_entry_id,)).fetchone()
        devis_id = lien["devis_id"] if lien else None
    devis = conn.execute("SELECT * FROM devis WHERE id=?", (devis_id,)).fetchone() if devis_id else None
    ex_classeur = None
    if devis is not None:
        ch = devis_chiffrage.chiffrage_du_devis(conn, int(devis["id"]))
        if ch and ch["valeurs"].get("etiquettes_rouleau") is None \
                and str(ch.get("lu_at") or "") < _LU_AVANT_EX_ROULEAU:
            try:
                if devis_chiffrage.relire_depuis_fichier(conn, int(devis["id"])) is not None:
                    conn.commit()
                    ch = devis_chiffrage.chiffrage_du_devis(conn, int(devis["id"]))
            except Exception:
                pass
        ex_classeur = (ch or {}).get("valeurs", {}).get("etiquettes_rouleau")
    # Tant que l'OF n'est pas lié, la commande RVGI dit déjà la quantité.
    commande = None
    if not entree["of_qte_etiquettes"] or not (entree["of_qte_bobines"] or entree["of_conditionnement"]):
        from app.services.devis_prix_commande import commande_du_dossier
        commande = commande_du_dossier(dict(entree))
    res = comparer(dict(entree), dict(devis) if devis is not None else {}, ex_classeur,
                   _vocabulaire(conn), commande)
    res["devis_id"] = int(devis["id"]) if devis is not None else None
    # Le prix, dernier contrôle avant de valider : un devis au double du prix
    # facturé est celui d'un autre produit.
    res["prix"] = None
    if devis is not None:
        try:
            from app.services import rentabilite_prix as rp
            from app.services.rentabilite_reel import dossiers_du_creneau
            c = rp.controle(conn, planning_entry_id, devis, rp.lire_prix_vendu(entree, dossiers_du_creneau(conn, entree)))
        except Exception:                           # miroir RVGI absent ou en cours de copie
            logger.warning("rentabilite : prix du devis non compare (dossier %s)", planning_entry_id, exc_info=True)
            c = None
        if c:
            res["prix"] = c
            res["lignes"].append({"cle": "prix", "libelle": "Prix au mille", "unite": "€", "dossier": c["prix"],
                                  "devis": c["devis"], "source": c["source"], "ecart": c["alerte"]})
            res["ecarts"] += 1 if c["alerte"] else 0
    if devis is None:
        for l in res["lignes"]:
            l["devis"], l["ecart"] = None, False
        res["ecarts"] = 0
    return res


def caracteristiques_devis_seul(conn, devis_id: int) -> dict:
    """Les cinq caractéristiques d'un devis, et le tableau « Dossier / Devis »
    de chaque dossier qui lui est rattaché (validé ou proposé)."""
    from app.services.rentabilite_caracteristiques import comparer
    devis = conn.execute("SELECT id FROM devis WHERE id=?", (devis_id,)).fetchone()
    if not devis:
        raise LookupError("Devis introuvable")
    liens = conn.execute(
        """SELECT l.planning_entry_id, l.origine, l.valide_at, e.reference, e.client,
                  m.nom AS machine, e.statut
             FROM rent_links l JOIN planning_entries e ON e.id = l.planning_entry_id
             LEFT JOIN machines m ON m.id = e.machine_id
            WHERE l.devis_id=?
            ORDER BY COALESCE(e.planned_end, e.updated_at) DESC""", (devis_id,)).fetchall()
    dossiers = []
    for l in liens[:12]:
        try:
            c = caracteristiques_dossier_devis(conn, int(l["planning_entry_id"]), devis_id)
        except LookupError:
            continue
        dossiers.append({**c, "planning_entry_id": int(l["planning_entry_id"]),
                         "reference": l["reference"], "client": l["client"], "machine": l["machine"],
                         "valide": bool(l["origine"] != "auto" or l["valide_at"])})
    if dossiers:
        seul = [{**ligne, "dossier": None, "ecart": False} for ligne in dossiers[0]["lignes"]]
    else:
        # Aucun dossier : la colonne devis seule, lue comme pour une comparaison.
        from app.services import devis_chiffrage
        row = conn.execute("SELECT * FROM devis WHERE id=?", (devis_id,)).fetchone()
        ch = devis_chiffrage.chiffrage_du_devis(conn, devis_id)
        if ch and ch["valeurs"].get("etiquettes_rouleau") is None \
                and str(ch.get("lu_at") or "") < _LU_AVANT_EX_ROULEAU:
            try:
                if devis_chiffrage.relire_depuis_fichier(conn, devis_id) is not None:
                    conn.commit()
                    ch = devis_chiffrage.chiffrage_du_devis(conn, devis_id)
            except Exception:
                pass
        res = comparer({}, dict(row), (ch or {}).get("valeurs", {}).get("etiquettes_rouleau"), _vocabulaire(conn))
        seul = [{**ligne, "dossier": None, "ecart": False} for ligne in res["lignes"]]
    return {"devis_id": devis_id, "lignes": seul, "dossiers": dossiers, "total_dossiers": len(liens)}


@router.get("/api/rentabilite/devis/{devis_id}/caracteristiques")
def caracteristiques_devis_route(devis_id: int, request: Request):
    """Le devis seul : ses caractéristiques, et ses dossiers rattachés en regard."""
    require_rentabilite(request)
    with get_db() as conn:
        try:
            return caracteristiques_devis_seul(conn, devis_id)
        except LookupError as e:
            raise HTTPException(404, str(e))


@router.get("/api/rentabilite/planning/{planning_entry_id}/caracteristiques")
def caracteristiques_rentabilite(planning_entry_id: int, request: Request, devis_id: Optional[int] = None):
    """Le dossier et son devis côte à côte (devis lié par défaut, ou `devis_id`)."""
    require_rentabilite(request)
    with get_db() as conn:
        try:
            return caracteristiques_dossier_devis(conn, planning_entry_id, devis_id)
        except LookupError as e:
            raise HTTPException(404, str(e))


@router.get("/api/rentabilite/tableau-de-bord")
def tableau_de_bord_rentabilite(request: Request, periode: str = "ouvres7", machine: str = "",
                                force: int = 0, calage: str = "reparti"):
    """Dossiers terminés jugés devisé contre réel, compteurs et causes d'écart.

    `force=1` (bouton « Recalculer ») ignore le cache des fiches."""
    require_rentabilite(request)
    from app.services.rentabilite_reel import tableau_de_bord
    with get_db() as conn:
        return tableau_de_bord(conn, periode, (machine or "").strip()[:80], force=bool(force),
                               reparti=calage != "mesure")


@router.get("/api/rentabilite/parametres")
def get_rent_parametres(request: Request):
    require_rentabilite(request)
    from app.services import rentabilite_parametres
    with get_db() as conn:
        return {"parametres": rentabilite_parametres.decrire(conn)}


@router.put("/api/rentabilite/parametres")
async def put_rent_parametres(request: Request):
    """Modifie un ou plusieurs paramètres : `{"seuil_cout_horaire": 340, ...}`."""
    user = require_rentabilite(request)
    from app.services import rentabilite_parametres
    body = await request.json()
    if not isinstance(body, dict) or not body:
        raise HTTPException(400, "Aucun paramètre transmis.")
    with get_db() as conn:
        try:
            for cle, valeur in body.items():
                rentabilite_parametres.ecrire(conn, cle, valeur, user.get("email") or "")
        except ValueError as e:
            conn.rollback()
            raise HTTPException(400, str(e))
        conn.commit()
        return {"success": True, "parametres": rentabilite_parametres.decrire(conn)}


@router.post("/api/bridge/devis")
async def bridge_devis(file: UploadFile = File(...),
                       fichier_origine: str = Form(""),
                       chemin_origine: str = Form(""),
                       date_fichier: str = Form(""),
                       x_api_key: Optional[str] = Header(None, alias="X-Api-Key")):
    """Dépôt d'un devis par l'agent qui surveille le dossier des commerciaux.

    Scope distinct de celui des scans d'OF : un devis porte les prix de
    revient, les marges et le prix au mille. Une clé qui ramasse des PDF
    d'atelier n'a pas à pouvoir écrire ça.
    """
    from app.routers.api_bridge import _require_scope
    _require_scope(x_api_key, "devis:write")

    contents = await file.read()
    if len(contents) > DEVIS_MAX_FILE_MB * 1024 * 1024:
        raise HTTPException(400, f"Fichier trop volumineux — {DEVIS_MAX_FILE_MB} Mo maximum.")
    nom = fichier_origine or file.filename or "devis.xlsx"
    return _enregistrer_devis_agent(contents, nom, file.content_type or "",
                                    chemin_origine, date_fichier)
