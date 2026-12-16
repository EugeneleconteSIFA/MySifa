"""SIFA — MyStock v2.0
FIFO lots, inventaire, recherche instantanée, mobile-first.
Accès : direction, administration, logistique.
"""
import csv
import io
import json
import logging
import os
import re
import sqlite3
import unicodedata
from datetime import datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

import pandas as pd
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from fastapi.responses import FileResponse, StreamingResponse

from app.services import mystock_prix as _mystock_prix
from app.services import encres_rvgi as _encres_rvgi
from app.services import pf_prix_achat as _pf_prix_achat
from app.services import valo_cloture as _valo_cloture
from app.services import packing_list as _pl
from app.services import stock_bobines as _sb
from app.services.reference_produit import canoniser_reference_produit
from app.services.stock_a_l_unite import passer_a_l_unite, repasser_a_la_palette
from app.services.audit_service import log_action
from app.services.conditionnement_pf import conditionnement_produit
from app.services import fsc_registre as _registre
from app.services.fsc_certificat import evaluer_certificat
from config import (
    FSC_CLAIM_LABELS,
    FSC_DECLARATION_MANUELLE_ROLES,
    RECEPTION_DOCUMENT_EXTENSIONS,
    RECEPTION_DOCUMENT_TAILLE_MAX,
    RECEPTION_DOCUMENTS_DIR,
    RECEPTION_TYPES_DOCUMENT,
    STOCK_UNITE_VENTE_DEFAUT,
    STOCK_EMPLACEMENT_AU_SOL,
    STOCK_EMPLACEMENT_AU_SOL_LABEL,
    STOCK_EMPLACEMENT_SORTIE_PROD,
    STOCK_EMPLACEMENT_SORTIE_PROD_LABEL,
    ROLES_SETTINGS_LOGISTIQUE,
    ROLES_TRACA_VIEWER,
    PF_TRANSPORT_IMPORT_DIVISEUR,
    categorie_prix_direct,
    unites_comptage,
)
from database import get_db, parse_file
from services.auth_service import get_current_user, effective_role, user_has_app_access

logger = logging.getLogger(__name__)

router = APIRouter()

INVENTAIRE_ALERTE_JOURS = 180  # 6 mois

_PARIS = ZoneInfo("Europe/Paris")


def _now_paris() -> datetime:
    """Heure de Paris en datetime naif.

    Convention MySifa (cf. CLAUDE.md) : tous les horodatages sont stockes en
    heure de Paris naive, pas en UTC. Le serveur tourne en UTC, donc un
    appel nu a datetime.now() decalait les mouvements de stock de 1 a 2 heures.
    """
    return datetime.now(_PARIS).replace(tzinfo=None)


def _normalize_emplacement(code: str) -> str:
    return (code or "").strip().upper()


def _is_valid_emplacement(code: str) -> bool:
    """Code grille (A121…) ou zones spéciales Z0 / Z1."""
    empl = _normalize_emplacement(code)
    if not empl:
        return False
    if empl in (STOCK_EMPLACEMENT_AU_SOL, STOCK_EMPLACEMENT_SORTIE_PROD):
        return True
    return empl[0].isalpha() and empl[1:].isdigit()

# Colonnes mouvements (évite m.* + collision avec join users)
_MVT_FIELDS = (
    "m.id, m.produit_id, m.emplacement, m.type_mouvement, m.quantite, "
    "m.quantite_avant, m.quantite_apres, m.note, m.created_at, m.created_by, m.created_by_name, "
    # Colonnes FSC exposées sur TOUS les historiques d'un coup : elles sont
    # lues par l'historique MyStock, le détail produit, le détail emplacement
    # et le traceur. Les ajouter ici évite quatre SELECT divergents.
    "m.no_dossier, m.fsc, m.lot_id, m.fsc_ecart, m.fsc_ecart_note"
)

_STOCK_USER_JOIN = (
    "LEFT JOIN users u ON LOWER(TRIM(COALESCE(u.email,''))) = "
    "LOWER(TRIM(COALESCE(m.created_by,'')))"
)

# Références type XXXX-XXXX / XXXX/XXXX : même résultat si l’utilisateur omet ou change -, /, espaces.
_NORM_REF_SQL = (
    "REPLACE(REPLACE(REPLACE(UPPER(TRIM(p.reference)), '-', ''), '/', ''), ' ', '')"
)
_NORM_DES_SQL = (
    "REPLACE(REPLACE(REPLACE(UPPER(IFNULL(p.designation,'')), '-', ''), '/', ''), ' ', '')"
)


_CLIENT_REF_SQL = (
    "CASE WHEN INSTR(p.reference, '/') > 0 "
    "THEN UPPER(SUBSTR(p.reference, 1, INSTR(p.reference, '/') - 1)) "
    "ELSE UPPER(TRIM(p.reference)) END"
)


def _produit_client_search_where_args(client: str) -> tuple[str, list]:
    """Filtre par numéro client (segment avant le / dans la référence produit)."""
    client = (client or "").strip().upper()
    if not client:
        return "(1=0)", []
    return f"({_CLIENT_REF_SQL} LIKE ?)", [f"{client}%"]


def _produit_search_where_args(q: str) -> tuple[str, list]:
    """Clause WHERE + paramètres : concordance sur la chaîne tapée et sur la forme sans séparateurs."""
    q = (q or "").strip()
    pattern = f"%{q}%"
    if not q:
        return "(p.reference LIKE ? OR IFNULL(p.designation,'') LIKE ?)", [pattern, pattern]
    core = "".join(c for c in q.upper() if c not in "-/ ")
    if core:
        norm_pat = f"%{core}%"
        where = (
            f"({_NORM_REF_SQL} LIKE ? OR p.reference LIKE ? OR "
            f"{_NORM_DES_SQL} LIKE ? OR IFNULL(p.designation,'') LIKE ?)"
        )
        return where, [norm_pat, pattern, norm_pat, pattern]
    return "(p.reference LIKE ? OR IFNULL(p.designation,'') LIKE ?)", [pattern, pattern]


# Rang de pertinence d'un produit trouvé : la référence qui COMMENCE par le
# texte tapé passe avant celle qui le contient. Taper « 83 » doit sortir les
# 83/xxxx avant les 1183/xxxx, que l'ordre alphabétique mettait devant.
_PRODUIT_RANG_SQL = (
    f"CASE WHEN UPPER(p.reference) = ? THEN 0 "
    f"WHEN UPPER(p.reference) LIKE ? THEN 1 "
    f"WHEN {_NORM_REF_SQL} LIKE ? THEN 2 "
    f"ELSE 3 END"
)


def _rang_args(q: str) -> list:
    q = (q or "").strip().upper()
    core = "".join(c for c in q if c not in "-/ ")
    return [q, q + "%", (core or q) + "%"]


def require_stock(request: Request) -> dict:
    user = get_current_user(request)
    if not user_has_app_access(user, "stock"):
        raise HTTPException(403, "Accès réservé à la Direction, Administration et Logistique")
    return user


def require_stock_write(request: Request) -> dict:
    user = require_stock(request)
    if user.get("role") == "commercial":
        raise HTTPException(403, "Accès en lecture seule pour le rôle commercial")
    return user


_MP_CATEGORIES = frozenset({"mandrin", "palette", "adhesif", "carton", "frontal", "glassine", "complexe", "encre", "autre"})
_MP_CATEGORIES_LAIZEES = frozenset({"frontal", "glassine", "complexe"})


def _mp_is_laizee(categorie: str) -> bool:
    return (categorie or "").strip().lower() in _MP_CATEGORIES_LAIZEES


def _mp_est_consommable_atelier(mp) -> bool:
    """Consommable que l'atelier sort lui-même, hors dossier.

    Les têtes d'impression du repiquage sont sorties du stock par le
    conducteur depuis MyProd. Ce n'est pas une correction de stock décidée à
    la main, c'est une consommation constatée au poste — elle reste ouverte
    quand les entrées et sorties manuelles se ferment.

    Même règle que `_repTeteIsImpression` côté MyProd, et comme elle, lue sur
    des attributs du référentiel (catégorie, sous-section) : aucune référence
    matière n'est écrite en dur.
    """
    try:
        categorie = mp["categorie"]
    except (IndexError, KeyError, TypeError):
        return False
    if (categorie or "").strip().lower() != "autre":
        return False
    try:
        brut = mp["sous_section"]
    except (IndexError, KeyError, TypeError):
        return False
    sans_accent = "".join(
        c for c in unicodedata.normalize("NFKD", str(brut or "").lower())
        if not unicodedata.combining(c)
    )
    return any(mot in sans_accent for mot in ("tete", "impression", "head"))


_MP_TYPES_MVT = frozenset({"entree", "sortie", "ajustement", "transfert"})
_STOCK_MATIERES_ADMIN_ROLES = frozenset({"superadmin", "direction", "administration", "administration_ventes", "administration_technique"})

# Entrées et sorties de matières premières : depuis la mise en service du
# déstockage automatique, le stock MP ne se remplit ni ne se vide à la main.
# Les entrées viennent des réceptions (intégration ERP ou scan magasin), les
# sorties du déstockage des dossiers. Ce qui reste ouvert à tous, c'est la
# CORRECTION — ajustement et inventaire : elle constate un réel mesuré au
# lieu de décider un mouvement, et c'est précisément ce dont on a besoin
# quand un automatisme se trompe.
_STOCK_MP_MOUVEMENT_ROLES = frozenset({"superadmin", "direction", "administration_technique"})
_STOCK_VALORISATION_USD_ROLES = frozenset({"superadmin", "direction"})


def _mp_is_adhesif(categorie: str) -> bool:
    return (categorie or "").strip().lower() == "adhesif"


def _mp_unite_gestion(categorie: str) -> str:
    """Unité de gestion du stock selon la catégorie matière première."""
    cat = (categorie or "").strip().lower()
    if cat in ("frontal", "glassine", "complexe"):
        return "bobine"
    if cat == "adhesif":
        # Depuis la migration mp_adhesif_kg : le stock adhésif se tient au kilo.
        # La palette et le carton restent des unités de SAISIE (cf. _mp_conv_*).
        return "kg"
    if cat == "encre":
        # Stock recopié de RVGI, qui le tient au kilo (cf. encres_rvgi).
        return "kg"
    if cat == "palette":
        return "palette"
    if cat == "carton":
        return "palette"
    if cat == "autre":
        return "unite"
    return "palette"


# Catégories qui ont une notion d'« unité d'achat » distincte de l'unité de gestion (palette).
# Le prix saisi est à l'unité d'achat ; le conditionnement (unites_par_palette) permet
# de calculer la valorisation = stock_palettes × unites_par_palette × prix_unitaire.
# L'adhésif n'en fait plus partie : son stock EST en kg et son prix EST en €/kg,
# la valorisation est donc le simple produit des deux, sans conditionnement.
_MP_CATEGORIES_AVEC_CONDITIONNEMENT = frozenset({"carton", "mandrin"})

# Unités de saisie acceptées pour un mouvement / un inventaire d'adhésif.
_MP_UNITES_SAISIE_ADHESIF = frozenset({"kg", "carton", "palette"})


def _mp_conditionnement_adhesif(r) -> dict:
    """Conditionnement à l'achat d'un adhésif, normalisé.

    - cartons_par_palette / kg_par_carton : les deux champs saisis en paramètres.
    - kg_par_palette : leur produit quand les deux sont renseignés, sinon la
      valeur historique de `unites_par_palette` (les références antérieures à la
      bascule ne connaissent que leur kg/palette). C'est cette valeur qui sert à
      convertir une saisie « à la palette ».
    """
    keys = set(r.keys()) if hasattr(r, "keys") else set()

    def _num(col):
        if col not in keys or r[col] is None:
            return None
        try:
            v = float(r[col])
        except (TypeError, ValueError):
            return None
        return v if v > 0 else None

    cartons = _num("cartons_par_palette")
    kg_carton = _num("kg_par_carton")
    kg_palette = cartons * kg_carton if (cartons and kg_carton) else _num("unites_par_palette")
    return {
        "cartons_par_palette": cartons,
        "kg_par_carton": kg_carton,
        "kg_par_palette": kg_palette,
    }


def _mp_unites_saisie_disponibles(categorie: str, cond: dict) -> list[str]:
    """Unités de saisie proposables pour un mouvement, dans l'ordre d'affichage.

    Le kilo est toujours disponible (c'est l'unité de stock). La palette et le
    carton n'apparaissent que si le conditionnement correspondant est renseigné —
    proposer « 1 palette » sans savoir combien elle pèse produirait un stock faux.
    """
    if not _mp_is_adhesif(categorie):
        return []
    dispo = ["kg"]
    if cond.get("kg_par_carton"):
        dispo.append("carton")
    if cond.get("kg_par_palette"):
        dispo.append("palette")
    return dispo


def _mp_facteur_saisie(unite_saisie: Optional[str], categorie: str, cond: dict) -> float:
    """Facteur de conversion « unité de saisie → unité de gestion ».

    Lève une 400 explicite plutôt que de convertir au petit bonheur : une saisie
    à la palette sur une référence sans conditionnement doit être refusée, pas
    silencieusement interprétée comme des kilos.
    """
    u = (unite_saisie or "").strip().lower()
    if not u:
        return 1.0
    if not _mp_is_adhesif(categorie):
        if u in ("", _mp_unite_gestion(categorie)):
            return 1.0
        raise HTTPException(400, "Unité de saisie non gérée pour cette catégorie.")
    if u not in _MP_UNITES_SAISIE_ADHESIF:
        raise HTTPException(400, f"Unité de saisie invalide : {unite_saisie}")
    if u == "kg":
        return 1.0
    if u == "carton":
        f = cond.get("kg_par_carton")
        if not f:
            raise HTTPException(
                400, "Saisie au carton impossible : kg par carton non renseigné sur la référence."
            )
        return float(f)
    f = cond.get("kg_par_palette")
    if not f:
        raise HTTPException(
            400, "Saisie à la palette impossible : conditionnement non renseigné sur la référence."
        )
    return float(f)


def _mp_unite_achat(categorie: str) -> str:
    """Unité d'achat (élément acheté à l'unité dans une palette).

    Renvoie la chaîne singulier — pluraliser au besoin côté UI.
    """
    cat = (categorie or "").strip().lower()
    if cat == "carton":
        return "carton"
    if cat == "adhesif":
        return "kg"
    if cat == "mandrin":
        return "tube"
    if cat == "palette":
        return "palette"
    if cat == "autre":
        return "unite"
    return ""


def _mp_a_conditionnement(categorie: str) -> bool:
    return (categorie or "").strip().lower() in _MP_CATEGORIES_AVEC_CONDITIONNEMENT


def _mp_est_mandrin(categorie: str) -> bool:
    """Un mandrin s'achete en tube, qu'on redecoupe a la laize du module.

    C'est la seule categorie qui porte `longueur_tube_mm` : la longueur du tube
    achete, indispensable pour convertir un besoin en mandrins en un nombre de
    tubes, donc de palettes, a commander.
    """
    return (categorie or "").strip().lower() == "mandrin"


def _mp_parse_conditionnement_adhesif(
    categorie: str, body: dict
) -> tuple[Optional[float], Optional[float]]:
    """Lit cartons_par_palette / kg_par_carton d'un payload adhésif.

    Renvoie (None, None) hors catégorie adhésif : ces champs n'ont pas de sens
    ailleurs et sont ignorés silencieusement plutôt que de faire échouer un
    formulaire générique qui les enverrait à vide.
    """
    if not _mp_is_adhesif(categorie):
        return None, None

    def _read(key: str, label: str) -> Optional[float]:
        if key not in body or body.get(key) in (None, ""):
            return None
        try:
            v = float(body.get(key))
        except (TypeError, ValueError):
            raise HTTPException(400, f"{label} invalide.") from None
        if v <= 0:
            raise HTTPException(400, f"{label} doit être > 0.")
        return v

    return _read("cartons_par_palette", "Cartons par palette"), _read("kg_par_carton", "Kg par carton")


def _lire_poids_palette(body: dict) -> Optional[float]:
    """Poids à vide d'une palette (kg). Vide = non renseigné (NULL)."""
    v = body.get("poids_palette_kg")
    if v in (None, ""):
        return None
    try:
        f = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        raise HTTPException(400, "Poids de la palette invalide.") from None
    if f <= 0 or f > 2000:
        raise HTTPException(400, "Poids de la palette hors bornes (0–2000 kg).")
    return f


def _mp_row_dict(r, stock_par_laize: Optional[list[dict]] = None) -> dict:
    """Normalise une ligne matieres_premieres + stock pour l'API."""
    seuil = float(r["seuil_alerte"] or 0)
    qte = float(r["quantite"] or 0)
    cat = r["categorie"]
    ppp = r["palettes_par_pile"] if "palettes_par_pile" in r.keys() else None
    palettes_par_pile = float(ppp) if ppp is not None and float(ppp) > 0 else None
    keys = set(r.keys())
    ppk = r["poids_palette_kg"] if "poids_palette_kg" in keys else None
    poids_palette_kg = float(ppk) if ppk is not None and float(ppk) > 0 else None
    metres = None
    prix_m2 = None
    if "metres_lineaires_par_bobine" in keys and r["metres_lineaires_par_bobine"] is not None:
        try:
            metres = float(r["metres_lineaires_par_bobine"])
        except (TypeError, ValueError):
            metres = None
    if "prix_eur_m2" in keys and r["prix_eur_m2"] is not None:
        try:
            prix_m2 = float(r["prix_eur_m2"])
        except (TypeError, ValueError):
            prix_m2 = None
    unites_par_palette = None
    if "unites_par_palette" in keys and r["unites_par_palette"] is not None:
        try:
            v = float(r["unites_par_palette"])
            unites_par_palette = v if v > 0 else None
        except (TypeError, ValueError):
            unites_par_palette = None
    # Longueur du tube acheté (mm) — mandrins uniquement. Sert à convertir un
    # besoin en mandrins en nombre de tubes, donc de palettes (besoins_matieres.py).
    longueur_tube_mm = None
    if "longueur_tube_mm" in keys and r["longueur_tube_mm"] is not None:
        try:
            v = float(r["longueur_tube_mm"])
            longueur_tube_mm = v if v > 0 else None
        except (TypeError, ValueError):
            longueur_tube_mm = None
    # Grammage (g/m²) — caractéristique physique de la référence, saisie sur les
    # adhésifs. Sert au calcul du besoin adhésif en kilos (besoins_matieres.py).
    weight_gsm = None
    if "weight_gsm" in keys and r["weight_gsm"] is not None:
        try:
            v = int(r["weight_gsm"])
            weight_gsm = v if v > 0 else None
        except (TypeError, ValueError):
            weight_gsm = None
    epaisseur_um = None
    if "epaisseur_um" in keys and r["epaisseur_um"] is not None:
        try:
            v = float(r["epaisseur_um"])
            epaisseur_um = v if v > 0 else None
        except (TypeError, ValueError):
            epaisseur_um = None
    laizee = _mp_is_laizee(cat)
    prix_par_laize = False
    if "prix_par_laize" in keys and r["prix_par_laize"] is not None:
        try:
            prix_par_laize = bool(int(r["prix_par_laize"]))
        except (TypeError, ValueError):
            prix_par_laize = False
    # Pour les matières laizées, la quantité totale = somme des stocks par laize
    if laizee and stock_par_laize is not None:
        qte = sum(float(x.get("quantite") or 0) for x in stock_par_laize)
    complete = True
    if laizee:
        has_laizes = bool(stock_par_laize) and len(stock_par_laize) > 0
        metres_ok = (metres or 0) > 0
        if prix_par_laize and stock_par_laize:
            # Mode prix par laize : chaque laize doit avoir un prix > 0
            prix_ok = all((float(spl.get("prix_eur_m2") or 0) > 0) for spl in stock_par_laize)
        else:
            prix_ok = (prix_m2 or 0) > 0
        complete = has_laizes and prix_ok and metres_ok
    adhesif = _mp_is_adhesif(cat)
    cond = _mp_conditionnement_adhesif(r) if adhesif else {
        "cartons_par_palette": None, "kg_par_carton": None, "kg_par_palette": None,
    }
    if adhesif:
        # Un adhésif sans kg/palette ne peut ni se saisir à la palette ni être
        # converti : on le signale « à compléter » comme une matière laizée sans laize.
        complete = bool(cond["kg_par_palette"])
    sous_section = None
    if "sous_section" in r.keys() and r["sous_section"]:
        sous_section = str(r["sous_section"]).strip() or None

    # ── Les deux stocks : celui qu'on compte, celui qu'on consomme ──────────
    #
    # Le magasin compte des OBJETS — des bobines, des palettes. La production
    # consomme de la MATIÈRE — des mètres, des kilos. Les deux chiffres sont
    # justes en même temps et ne se remplacent pas : « 15 bobines » ne dit pas
    # s'il y a de quoi tenir la semaine, « 270 000 m » ne dit pas s'il faut de
    # la place dans l'allée.
    #
    # `quantite` ne change pas de sens pour autant : elle reste ce qu'elle a
    # toujours été, l'unité de gestion de la catégorie. Ces champs s'ajoutent
    # à côté, et un chiffre qu'on ne sait pas calculer reste None — jamais 0,
    # qui se lirait « il n'y en a plus ».
    stock_reel = None
    unite_reelle = None
    stock_reel_source = None
    stock_simplifie = qte
    unite_simplifiee = _mp_unite_gestion(cat)
    if laizee:
        unite_reelle = "m"
        if metres:
            stock_reel = round(qte * metres, 1)
            # « standard » et non « bobines » : c'est le métrage THÉORIQUE d'une
            # bobine de cette référence, pas la somme de ce qui reste sur
            # celles qui sont en stock. L'enrichissement à la bobine, quand il
            # a lieu, remplace ce chiffre et écrit une autre source.
            stock_reel_source = "standard"
    elif adhesif:
        # Le stock adhésif EST déjà en kilos : c'est le simplifié qui se calcule.
        unite_reelle = "kg"
        stock_reel = qte
        stock_reel_source = "stock"
        if cond["kg_par_palette"]:
            stock_simplifie = round(qte / cond["kg_par_palette"], 2)
            unite_simplifiee = "palette"
    elif unites_par_palette:
        unite_reelle = _mp_unite_achat(cat) if _mp_a_conditionnement(cat) else "unité"
        stock_reel = round(qte * unites_par_palette, 1)
        stock_reel_source = "conditionnement"
    # Matière tenue à l'unité (bagues, cartons au lot) : sa « palette » vaut une
    # unité, le stock se lit donc directement en cartons ou en tubes.
    a_l_unite = bool(int(r["stock_a_l_unite"] or 0)) if "stock_a_l_unite" in keys else False
    # Ce qu'on compte : une bague n'est pas un tube, la catégorie ne le dit pas.
    choix_cpt = unites_comptage(cat)
    unite_cpt = (r["unite_comptage"] or "").strip() if "unite_comptage" in keys and r["unite_comptage"] else ""
    if unite_cpt not in choix_cpt:
        unite_cpt = choix_cpt[0] if choix_cpt else _mp_unite_achat(cat)
    if a_l_unite and _mp_a_conditionnement(cat):
        unite_simplifiee = unite_cpt
        unite_reelle = unite_cpt

    return {
        "id": r["id"],
        "categorie": cat,
        "reference": r["reference"],
        "designation": r["designation"],
        "seuil_alerte": seuil,
        "actif": r["actif"],
        "quantite": qte,
        "en_alerte": seuil > 0 and qte <= seuil,
        "unite": unite_cpt if a_l_unite and _mp_a_conditionnement(cat)
                 else _mp_unite_gestion(cat),
        "stock_a_l_unite": a_l_unite,
        "unite_comptage": unite_cpt if _mp_a_conditionnement(cat) else None,
        "unites_comptage": list(choix_cpt),
        "palettes_par_pile": palettes_par_pile,
        "poids_palette_kg": poids_palette_kg,
        "couleur": (r["couleur"] or "").strip() if "couleur" in r.keys() and r["couleur"] else None,
        "laizee": laizee,
        "metres_lineaires_par_bobine": metres,
        "prix_eur_m2": prix_m2,
        "prix_par_laize": prix_par_laize,
        "stock_par_laize": stock_par_laize if laizee else None,
        "sous_section": sous_section,
        # Regroupement thematique (FR affiche / EN pour les references produit
        # MyAO) + abreviation d'exception. La reponse de cette API est une liste
        # blanche explicite : un champ absent ici n'atteint jamais le front, meme
        # s'il est bien selectionne en SQL.
        "sous_categorie": (r["sous_categorie"] or "").strip() or None
            if "sous_categorie" in keys and r["sous_categorie"] else None,
        "sous_categorie_en": (r["sous_categorie_en"] or "").strip() or None
            if "sous_categorie_en" in keys and r["sous_categorie_en"] else None,
        "abbreviation": (r["abbreviation"] or "").strip() or None
            if "abbreviation" in keys and r["abbreviation"] else None,
        "avec_conditionnement": _mp_a_conditionnement(cat),
        "prix_direct": categorie_prix_direct(cat),
        "unites_par_palette": unites_par_palette,
        "longueur_tube_mm": longueur_tube_mm,
        "est_mandrin": _mp_est_mandrin(cat),
        "unite_achat": _mp_unite_achat(cat) if _mp_a_conditionnement(cat) else None,
        "adhesif": adhesif,
        "cartons_par_palette": cond["cartons_par_palette"],
        "kg_par_carton": cond["kg_par_carton"],
        "kg_par_palette": cond["kg_par_palette"],
        # Prix de valorisation à l'unité de gestion (non laizées). Sert à saisir
        # le coût d'un consommable à son unité de conditionnement.
        "prix_unitaire": (float(r["prix_unitaire"])
                          if "prix_unitaire" in keys and r["prix_unitaire"] is not None
                          else None),
        "weight_gsm": weight_gsm,
        "epaisseur_um": epaisseur_um,
        "unites_saisie": _mp_unites_saisie_disponibles(cat, cond),
        "complete": complete,
        # Les deux stocks — voir le bloc de calcul plus haut.
        "stock_simplifie": stock_simplifie,
        "unite_simplifiee": unite_simplifiee,
        "stock_reel": stock_reel,
        "unite_reelle": unite_reelle,
        "stock_reel_source": stock_reel_source,
        "stock_reel_complet": stock_reel is not None,
        "bobines_en_stock": None,
        "bobines_sans_metrage": None,
    }


def require_stock_matieres_admin(request: Request) -> dict:
    user = require_stock(request)
    if user.get("role") not in _STOCK_MATIERES_ADMIN_ROLES:
        raise HTTPException(403, "Accès réservé à la Direction et Administration")
    return user


def _user_can_see_valorisation_usd(user: dict | None) -> bool:
    """Direction + superadmin uniquement voient la colonne « Prix unit. réel »
    et le KPI dédoublé en €/USD sur la page Valorisation."""
    return bool(user) and (user.get("role") in _STOCK_VALORISATION_USD_ROLES)


def require_valorisation_usd_admin(request: Request) -> dict:
    user = require_stock(request)
    if not _user_can_see_valorisation_usd(user):
        raise HTTPException(403, "Conversion EUR/USD réservée à la Direction.")
    return user


def _get_taux_eur_usd(conn) -> float:
    """Lit le paramètre Taux EUR / USD configuré dans MyCouts (mc_setting.eur_usd_rate).
    Retourne 0.0 si le paramètre n'est pas configuré — l'UI affichera alors « — »."""
    try:
        row = conn.execute(
            "SELECT value_decimal FROM mc_setting WHERE key='eur_usd_rate' LIMIT 1"
        ).fetchone()
        if not row:
            return 0.0
        return float(row["value_decimal"] or 0)
    except Exception:
        return 0.0


def _get_import_tax_pct(conn) -> float:
    """Lit le paramètre Taxe d'importation (mc_setting.import_tax_pct), en %.
    Retourne 0.0 si non configuré."""
    try:
        row = conn.execute(
            "SELECT value_decimal FROM mc_setting WHERE key='import_tax_pct' LIMIT 1"
        ).fetchone()
        if not row:
            return 0.0
        return float(row["value_decimal"] or 0)
    except Exception:
        return 0.0


def _get_transport_cost_fixed_eur(conn) -> float:
    """Lit le paramètre Coût transport forfaitaire (mc_setting.transport_cost_fixed_eur), en €.
    Retourne 0.0 si non configuré."""
    try:
        row = conn.execute(
            "SELECT value_decimal FROM mc_setting WHERE key='transport_cost_fixed_eur' LIMIT 1"
        ).fetchone()
        if not row:
            return 0.0
        return float(row["value_decimal"] or 0)
    except Exception:
        return 0.0


def _get_charge_production_pct(conn) -> float:
    """Lit le paramètre Charge de production (mc_setting.charge_production_pct), en %.
    Retourne 0.0 si non configuré. Bornée à [0, 99.9999[ (100 % impossible car diviseur).
    """
    try:
        row = conn.execute(
            "SELECT value_decimal FROM mc_setting WHERE key='charge_production_pct' LIMIT 1"
        ).fetchone()
        if not row:
            return 0.0
        val = float(row["value_decimal"] or 0)
        if val < 0:
            return 0.0
        if val >= 100:
            return 99.9999
        return val
    except Exception:
        return 0.0


def _get_container_params(conn) -> tuple[float, float, float, float]:
    """Retourne (container_cost_full_eur, container_cost_half_eur, qte_m2_full, qte_m2_half)
    pour le calcul du supplément transport container.

    Le libellé de default_container_cost_usd reste "usd" en base pour compat schéma,
    mais côté UI et calcul il est désormais interprété comme EUR (rename cosmétique
    demandé par Eugène le 2026-07-03).
    """
    def _read(key: str) -> float:
        try:
            row = conn.execute(
                "SELECT value_decimal FROM mc_setting WHERE key=? LIMIT 1", (key,)
            ).fetchone()
            if not row:
                return 0.0
            v = float(row["value_decimal"] or 0)
            return v if v >= 0 else 0.0
        except Exception:
            return 0.0
    return (
        _read("default_container_cost_usd"),           # coût container complet (EUR)
        _read("default_half_container_cost_eur"),      # coût demi-container (EUR)
        _read("logistique_qte_m2_container_complet"),  # qté m² container complet
        _read("logistique_qte_m2_demi_container"),     # qté m² demi-container
    )


# ─── Snapshot valorisation à une date passée ─────────────────────────────────
# Reconstitue les quantités en stock et les prix unitaires tels qu'ils étaient au
# soir de la date `date_iso` (YYYY-MM-DD). Les paramètres globaux (taux USD, taxe,
# containers, charges de prod) restent ceux d'aujourd'hui — c'est un choix produit :
# on veut « combien valait ce stock à l'époque, aux tarifs actuels ».
#
# Algo stock : pour chaque référence, on prend la `quantite_avant` du premier
# mouvement postérieur à la date. C'est par définition l'état exact du stock juste
# avant ce mouvement, donc l'état à la date. Aucune référence n'a de mouvement
# postérieur → stock actuel (pas de changement depuis).
#
# Algo prix : pour chaque référence, on prend le `prix_apres` du dernier changement
# historisé avant ou à la date. Aucun changement historisé avant la date → prix
# actuel (le prix courant s'appliquait déjà à l'époque, faute d'historique).

# ─── Cache des snapshots (perf) ──────────────────────────────────────────────
# Les snapshots (stock + prix à une date passée) sont couteux : on doit scanner
# toute la table mouvements/historique et retrouver le premier evt post-date par
# reference. Sur une base volumineuse, ca prend plusieurs secondes.
#
# Ces snapshots sont deterministes en fonction de (date_iso, contenu de la table).
# On les met en cache in-process, avec pour cle (date_iso, max_id) : des qu'un
# nouveau mouvement est insere, max_id change et le cache est invalide
# automatiquement. Verifier max_id coute une simple lecture indexee (PRIMARY KEY).
#
# Effet : 2eme click sur la meme date -> quasi-instantane (sans I/O disque
# significatif). Le cache est purement en memoire, borne a 32 entrees par table
# (~50 dates differentes suffit largement pour une session utilisateur), et est
# perdu au restart -- pas de risque de corruption.
_SNAPSHOT_CACHE_MAX_ENTRIES = 32
_MP_STOCK_SNAPSHOT_CACHE: dict[tuple[str, int], tuple[dict[int, float], dict[tuple[int, int], float]]] = {}
_MP_PRICE_SNAPSHOT_CACHE: dict[tuple[str, int], dict[int, float]] = {}
_PF_STOCK_SNAPSHOT_CACHE: dict[tuple[str, int], dict[int, float]] = {}
# Préfixe de la note posée par /convertir-unite : la reconstitution à date s'en
# sert pour ramener les quantités antérieures à la conversion dans l'unité actuelle.
_NOTE_CONVERSION_UNITE = _valo_cloture.NOTE_CONVERSION_UNITE
_PF_PRICE_SNAPSHOT_CACHE: dict[tuple[str, int], dict[int, float]] = {}


def _table_max_id(conn, table: str) -> int:
    """Retourne MAX(id) de la table (0 si vide). Utilise la PK -> O(log n)."""
    try:
        row = conn.execute(f"SELECT COALESCE(MAX(id), 0) AS m FROM {table}").fetchone()
        return int(row["m"] or 0) if row else 0
    except sqlite3.Error:
        return 0


def _cache_get_or_set(cache: dict, key: tuple, factory):
    """Renvoie cache[key] si present, sinon calcule via factory() et stocke.
    Purge FIFO si le cache depasse _SNAPSHOT_CACHE_MAX_ENTRIES."""
    if key in cache:
        return cache[key]
    value = factory()
    if len(cache) >= _SNAPSHOT_CACHE_MAX_ENTRIES:
        # Purge la plus vieille entree (FIFO -- dict Python 3.7+ garde l'ordre d'insertion)
        try:
            first_key = next(iter(cache))
            cache.pop(first_key, None)
        except StopIteration:
            pass
    cache[key] = value
    return value


def _date_iso_end_of_day(date_iso: str) -> str:
    """YYYY-MM-DD → YYYY-MM-DDT23:59:59 (fin de journée locale, cohérent avec le
    format de created_at écrit par le code : strftime('%Y-%m-%dT%H:%M:%S','now','localtime'))."""
    return f"{date_iso}T23:59:59"


def _mp_stock_snapshot_at_date(conn, date_iso: str) -> tuple[dict[int, float], dict[tuple[int, int], float]]:
    """Retourne (stock_non_laize, stock_laize) au soir de date_iso.

    - stock_non_laize : dict {matiere_id → quantite}
    - stock_laize     : dict {(matiere_id, laize_id) → quantite}
    """
    # Cache in-process : cle = (date, MAX(mp_mouvements.id)). Auto-invalide des
    # qu'un mouvement est ajoute (nouveau MAX id).
    cache_key = (date_iso, _table_max_id(conn, "mp_mouvements"))
    return _cache_get_or_set(
        _MP_STOCK_SNAPSHOT_CACHE, cache_key,
        lambda: _mp_stock_snapshot_at_date_uncached(conn, date_iso),
    )


def _mp_stock_snapshot_at_date_uncached(
    conn, date_iso: str,
) -> tuple[dict[int, float], dict[tuple[int, int], float]]:
    end = _date_iso_end_of_day(date_iso)
    # Non-laizées : premier mouvement > end avec laize_id NULL
    rows = conn.execute(
        """
        WITH ranked AS (
          SELECT matiere_id, quantite_avant,
                 ROW_NUMBER() OVER (
                   PARTITION BY matiere_id
                   ORDER BY created_at ASC, id ASC
                 ) AS rn
          FROM mp_mouvements
          WHERE created_at > ? AND laize_id IS NULL
        )
        SELECT matiere_id, quantite_avant FROM ranked WHERE rn = 1
        """,
        (end,),
    ).fetchall()
    non_laize: dict[int, float] = {}
    for r in rows:
        try:
            non_laize[int(r["matiere_id"])] = float(r["quantite_avant"] or 0)
        except (TypeError, ValueError):
            pass
    # Fallback stock actuel pour matières sans mouvement postérieur
    all_stock = conn.execute("SELECT matiere_id, quantite FROM mp_stock").fetchall()
    for r in all_stock:
        try:
            mid = int(r["matiere_id"])
        except (TypeError, ValueError):
            continue
        if mid not in non_laize:
            non_laize[mid] = float(r["quantite"] or 0)

    # Laizées : premier mouvement > end par (matiere_id, laize_id)
    rows = conn.execute(
        """
        WITH ranked AS (
          SELECT matiere_id, laize_id, quantite_avant,
                 ROW_NUMBER() OVER (
                   PARTITION BY matiere_id, laize_id
                   ORDER BY created_at ASC, id ASC
                 ) AS rn
          FROM mp_mouvements
          WHERE created_at > ? AND laize_id IS NOT NULL
        )
        SELECT matiere_id, laize_id, quantite_avant FROM ranked WHERE rn = 1
        """,
        (end,),
    ).fetchall()
    laize: dict[tuple[int, int], float] = {}
    for r in rows:
        try:
            k = (int(r["matiere_id"]), int(r["laize_id"]))
            laize[k] = float(r["quantite_avant"] or 0)
        except (TypeError, ValueError):
            pass
    # Fallback stock actuel par (matiere, laize)
    try:
        all_laize = conn.execute(
            "SELECT matiere_id, laize_id, quantite FROM mp_stock_laize"
        ).fetchall()
    except Exception:
        all_laize = []
    for r in all_laize:
        try:
            k = (int(r["matiere_id"]), int(r["laize_id"]))
        except (TypeError, ValueError):
            continue
        if k not in laize:
            laize[k] = float(r["quantite"] or 0)
    return non_laize, laize


def _pf_stock_snapshot_at_date(conn, date_iso: str) -> dict[int, float]:
    """Retourne dict {produit_id → quantite totale (tous emplacements)} au soir de date_iso.
    Reconstitution : premier mouvement > end par (produit_id, emplacement) — on somme
    ensuite les quantite_avant pour retrouver le stock global.
    Fallback = stock actuel agrégé toutes emplacements pour les produits sans mouvement postérieur."""
    # Cache : cle = (date, MAX(mouvements_stock.id))
    cache_key = (date_iso, _table_max_id(conn, "mouvements_stock"))
    return _cache_get_or_set(
        _PF_STOCK_SNAPSHOT_CACHE, cache_key,
        lambda: _pf_stock_snapshot_at_date_uncached(conn, date_iso),
    )


def _pf_stock_snapshot_at_date_uncached(conn, date_iso: str) -> dict[int, float]:
    end = _date_iso_end_of_day(date_iso)
    rows = conn.execute(
        """
        WITH ranked AS (
          SELECT produit_id, emplacement, quantite_avant,
                 ROW_NUMBER() OVER (
                   PARTITION BY produit_id, emplacement
                   ORDER BY created_at ASC, id ASC
                 ) AS rn
          FROM mouvements_stock
          WHERE created_at > ?
        )
        SELECT produit_id, emplacement, quantite_avant FROM ranked WHERE rn = 1
        """,
        (end,),
    ).fetchall()
    # Reconstitue par (produit, emplacement) → somme par produit
    by_prod_empl: dict[tuple[int, str], float] = {}
    seen_prods: set[int] = set()
    for r in rows:
        try:
            pid = int(r["produit_id"])
        except (TypeError, ValueError):
            continue
        empl = r["emplacement"] or ""
        by_prod_empl[(pid, empl)] = float(r["quantite_avant"] or 0)
        seen_prods.add(pid)
    # Une conversion d'unité postérieure à la date multiplie le stock actuel mais
    # pas les mouvements d'avant : leurs quantite_avant sont dans l'ancienne unité.
    # On applique le facteur (quantite_apres / quantite_avant de la trace posée
    # par la conversion) pour tout exprimer dans l'unité actuelle du produit.
    conv_rows = conn.execute(
        """
        SELECT produit_id, created_at,
               MAX(quantite_apres / quantite_avant) AS facteur
        FROM mouvements_stock
        WHERE created_at > ? AND note LIKE ? AND quantite_avant > 0
        GROUP BY produit_id, created_at
        """,
        (end, _NOTE_CONVERSION_UNITE + "%"),
    ).fetchall()
    facteurs: dict[int, float] = {}
    for r in conv_rows:
        try:
            pid = int(r["produit_id"])
            f = float(r["facteur"] or 0)
        except (TypeError, ValueError):
            continue
        if f > 0:
            facteurs[pid] = facteurs.get(pid, 1.0) * f
    if facteurs:
        for (pid, empl), q in by_prod_empl.items():
            if pid in facteurs:
                by_prod_empl[(pid, empl)] = q * facteurs[pid]
    # Complète avec stock actuel pour tous les couples (produit, emplacement)
    # NON couverts par un mouvement postérieur.
    try:
        current = conn.execute(
            "SELECT produit_id, emplacement, quantite FROM stock_emplacements"
        ).fetchall()
    except Exception:
        current = []
    for r in current:
        try:
            pid = int(r["produit_id"])
        except (TypeError, ValueError):
            continue
        empl = r["emplacement"] or ""
        k = (pid, empl)
        if k not in by_prod_empl:
            by_prod_empl[k] = float(r["quantite"] or 0)
    # Agrège par produit_id
    out: dict[int, float] = {}
    for (pid, _empl), q in by_prod_empl.items():
        out[pid] = out.get(pid, 0.0) + q
    return out


def _mp_price_snapshot_at_date(conn, date_iso: str) -> dict[int, float]:
    """Retourne dict {matiere_id → prix} au soir de date_iso.

    - Matières non-laizées : prix = prix_unitaire courant à la date
    - Matières laizées     : prix = prix_eur_m2 courant à la date
    L'historique mp_valorisation_historique stocke les deux dans la même colonne
    prix_apres (le sens dépend du type de matière — géré par le caller)."""
    cache_key = (date_iso, _table_max_id(conn, "mp_valorisation_historique"))
    return _cache_get_or_set(
        _MP_PRICE_SNAPSHOT_CACHE, cache_key,
        lambda: _mp_price_snapshot_at_date_uncached(conn, date_iso),
    )


def _mp_price_snapshot_at_date_uncached(conn, date_iso: str) -> dict[int, float]:
    end = _date_iso_end_of_day(date_iso)
    rows = conn.execute(
        """
        WITH ranked AS (
          SELECT matiere_id, prix_apres,
                 ROW_NUMBER() OVER (
                   PARTITION BY matiere_id
                   ORDER BY created_at DESC, id DESC
                 ) AS rn
          FROM mp_valorisation_historique
          WHERE created_at <= ?
        )
        SELECT matiere_id, prix_apres FROM ranked WHERE rn = 1
        """,
        (end,),
    ).fetchall()
    out: dict[int, float] = {}
    for r in rows:
        try:
            out[int(r["matiere_id"])] = float(r["prix_apres"] or 0)
        except (TypeError, ValueError):
            pass
    return out


def _pf_price_snapshot_at_date(conn, date_iso: str) -> dict[int, float]:
    """Retourne dict {produit_id → prix_unitaire_ht} au soir de date_iso."""
    cache_key = (date_iso, _table_max_id(conn, "pf_valorisation_historique"))
    return _cache_get_or_set(
        _PF_PRICE_SNAPSHOT_CACHE, cache_key,
        lambda: _pf_price_snapshot_at_date_uncached(conn, date_iso),
    )


def _pf_price_snapshot_at_date_uncached(conn, date_iso: str) -> dict[int, float]:
    end = _date_iso_end_of_day(date_iso)
    rows = conn.execute(
        """
        WITH ranked AS (
          SELECT produit_id, prix_apres,
                 ROW_NUMBER() OVER (
                   PARTITION BY produit_id
                   ORDER BY created_at DESC, id DESC
                 ) AS rn
          FROM pf_valorisation_historique
          WHERE created_at <= ?
        )
        SELECT produit_id, prix_apres FROM ranked WHERE rn = 1
        """,
        (end,),
    ).fetchall()
    out: dict[int, float] = {}
    for r in rows:
        try:
            out[int(r["produit_id"])] = float(r["prix_apres"] or 0)
        except (TypeError, ValueError):
            pass
    return out


def _parse_snapshot_date(raw: str | None) -> str | None:
    """Valide un YYYY-MM-DD provenant d'un query param. Retourne la string validée
    ou None si absent/invalid. Bornes : 2020-01-01 <= date <= aujourd'hui."""
    if not raw:
        return None
    raw = raw.strip()
    if not raw:
        return None
    import re
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", raw):
        return None
    try:
        y, m, d = int(raw[:4]), int(raw[5:7]), int(raw[8:10])
        # Validation légère
        if y < 2020 or y > 2100 or m < 1 or m > 12 or d < 1 or d > 31:
            return None
        today = _now_paris().strftime("%Y-%m-%d")
        if raw > today:
            return None  # pas d'avenir
    except (TypeError, ValueError):
        return None
    return raw


def _get_storage_fees_pct(conn) -> float:
    """Lit le paramètre Frais de stockage (mc_setting.storage_fees_pct), en %.
    Retourne 0.0 si non configuré."""
    try:
        row = conn.execute(
            "SELECT value_decimal FROM mc_setting WHERE key='storage_fees_pct' LIMIT 1"
        ).fetchone()
        if not row:
            return 0.0
        val = float(row["value_decimal"] or 0)
        return val if val >= 0 else 0.0
    except Exception:
        return 0.0


_HISTORIQUE_TYPES_MVT = frozenset({"entree", "sortie", "ajustement", "inventaire", "transfert"})
_HISTORIQUE_TYPE_STOCK = frozenset({"tout", "mp", "produits"})

_HISTORIQUE_SQL_MP = """
    SELECT
        'mp-' || m.id AS id,
        'mp' AS type_stock,
        m.matiere_id,
        mp.categorie,
        mp.reference,
        mp.designation,
        -- Doit rester aligné sur _mp_unite_gestion() : 'complexe' et 'adhesif'
        -- manquaient et retombaient sur 'palette'.
        CASE
            WHEN mp.categorie IN ('frontal', 'glassine', 'complexe') THEN 'bobine'
            WHEN mp.categorie = 'adhesif' THEN 'kg'
            WHEN mp.categorie = 'autre' THEN 'unite'
            ELSE 'palette'
        END AS unite,
        -- Les matières premières ne se gèrent plus par emplacement : la colonne
        -- reste dans le SELECT (schéma commun avec les produits finis) mais n'est
        -- plus alimentée, y compris pour les mouvements antérieurs.
        NULL AS emplacement,
        l.label AS laize_label,
        m.type_mouvement,
        m.quantite,
        m.quantite_avant,
        m.quantite_apres,
        m.ref_bl,
        m.note,
        m.created_at,
        m.created_by_name,
        -- Colonnes FSC : NULL côté matière première. La certification d'une
        -- bobine se lit sur sa RÉCEPTION (stock_receptions.fsc_type_claim),
        -- pas sur ses mouvements internes. Les deux requêtes ne sont pas
        -- UNIONnées en SQL (elles sont exécutées séparément puis fusionnées
        -- en Python), mais on garde les mêmes alias des deux côtés pour que
        -- _historique_row_dict lise un dictionnaire de forme constante.
        NULL AS fsc,
        NULL AS fsc_ecart,
        NULL AS fsc_ecart_note,
        NULL AS no_dossier
    FROM mp_mouvements m
    JOIN matieres_premieres mp ON mp.id = m.matiere_id
    LEFT JOIN mp_laizes l ON l.id = m.laize_id
    WHERE {where}
"""

_HISTORIQUE_SQL_PF = """
    SELECT
        'pf-' || m.id AS id,
        'produit' AS type_stock,
        m.produit_id,
        NULL AS categorie,
        p.reference,
        p.designation,
        p.unite,
        m.emplacement,
        m.type_mouvement,
        m.quantite,
        m.quantite_avant,
        m.quantite_apres,
        NULL AS ref_bl,
        m.note,
        m.created_at,
        m.created_by_name,
        m.fsc,
        COALESCE(m.fsc_ecart, 0) AS fsc_ecart,
        m.fsc_ecart_note,
        m.no_dossier
    FROM mouvements_stock m
    JOIN produits p ON p.id = m.produit_id
    WHERE {where}
"""


def _historique_where_clause(
    is_mp: bool,
    categorie: Optional[str],
    reference: Optional[str],
    type_mouvement: Optional[str],
    date_debut: Optional[str],
    date_fin: Optional[str],
) -> tuple[str, list]:
    parts = ["1=1"]
    params: list[Any] = []
    if is_mp and categorie:
        parts.append("mp.categorie=?")
        params.append(categorie)
    if reference:
        ref = reference.strip()
        if ref:
            pat = f"%{ref}%"
            if is_mp:
                parts.append(
                    "(LOWER(mp.reference) LIKE LOWER(?) "
                    "OR LOWER(IFNULL(mp.designation,'')) LIKE LOWER(?))"
                )
            else:
                parts.append(
                    "(LOWER(p.reference) LIKE LOWER(?) "
                    "OR LOWER(IFNULL(p.designation,'')) LIKE LOWER(?))"
                )
            params.extend([pat, pat])
    if type_mouvement:
        parts.append("m.type_mouvement=?")
        params.append(type_mouvement)
    if date_debut:
        d = date_debut.strip()
        parts.append("m.created_at >= ?")
        params.append(d if "T" in d else f"{d}T00:00:00")
    if date_fin:
        d = date_fin.strip()
        parts.append("m.created_at <= ?")
        params.append(d if "T" in d else f"{d}T23:59:59")
    return " AND ".join(parts), params


def _historique_row_dict(r) -> dict:
    def _f(v):
        return float(v) if v is not None else None

    return {
        "id": r["id"],
        "type_stock": r["type_stock"],
        "produit_id": r["produit_id"] if "produit_id" in r.keys() else None,
        "matiere_id": r["matiere_id"] if "matiere_id" in r.keys() else None,
        "categorie": r["categorie"],
        "reference": r["reference"],
        "designation": r["designation"],
        "unite": r["unite"],
        "emplacement": r["emplacement"],
        # Présent uniquement sur les lignes matière première (mp_mouvements) :
        # remplace l'emplacement comme discriminant entre deux mouvements.
        "laize_label": r["laize_label"] if "laize_label" in r.keys() else None,
        "type_mouvement": r["type_mouvement"],
        "quantite": _f(r["quantite"]),
        "quantite_avant": _f(r["quantite_avant"]),
        "quantite_apres": _f(r["quantite_apres"]),
        "ref_bl": r["ref_bl"],
        "note": r["note"],
        "created_at": r["created_at"],
        "created_by_name": r["created_by_name"],
        # `fsc` reste None sur les mouvements antérieurs à la migration 221 et
        # sur les mouvements neutres : le front distingue « pas certifié » de
        # « on ne sait pas » et n'affiche rien dans le second cas.
        "fsc": r["fsc"] if "fsc" in r.keys() else None,
        "fsc_ecart": int(r["fsc_ecart"] or 0) if "fsc_ecart" in r.keys() else 0,
        "fsc_ecart_note": r["fsc_ecart_note"] if "fsc_ecart_note" in r.keys() else None,
        "no_dossier": r["no_dossier"] if "no_dossier" in r.keys() else None,
    }


def _historique_type_stock_label(type_stock: str) -> str:
    return "Matières premières" if type_stock == "mp" else "Produits finis"


# ══════════════════════════════════════════════════════════════════
# FSC — claim de sortie porté par le lot de produit fini
# ══════════════════════════════════════════════════════════════════
#
# Modèle : `lots_stock.fsc` est un BOOLÉEN hérité du dossier de fabrication
# (planning_entries.fsc_requis), pas un claim typé. La finesse (fsc_100 /
# fsc_mix / …) reste en amont, sur la bobine reçue. Ne pas confondre les deux :
# `stock_receptions.fsc_type_claim` décrit ce qu'on a ACHETÉ, `lots_stock.fsc`
# décrit ce qu'on peut REVENDIQUER à la vente.


def _dossier_est_fsc(conn, no_dossier: Optional[str]) -> bool:
    """True si le dossier de fabrication exige la certification FSC.

    Rapprochement sur `reference` OU `numero_of` : selon le point de saisie,
    MySifa envoie tantôt l'un tantôt l'autre dans `no_dossier`.
    """
    ref = (no_dossier or "").strip()
    if not ref:
        return False
    row = conn.execute(
        """SELECT 1 FROM planning_entries
            WHERE COALESCE(fsc_requis,0) = 1
              AND (TRIM(COALESCE(reference,'')) = ? OR TRIM(COALESCE(numero_of,'')) = ?)
            LIMIT 1""",
        (ref, ref),
    ).fetchone()
    return row is not None


def _dossier_fsc_ecart(conn, no_dossier: Optional[str]) -> bool:
    """True si le dossier est FSC mais que sa traçabilité matière ne suit pas.

    Deux cas d'écart, traités à l'identique : aucune bobine scannée, ou au
    moins une bobine dont le claim ne satisfait pas l'exigence du dossier.
    Dans les deux cas le produit fini reste marqué FSC (le dossier l'exige,
    c'est la décision produit) — mais l'écart voyage avec le lot jusqu'à
    l'audit plutôt que de disparaître à l'entrée en stock.

    On réutilise FSC_CLAIM_HIERARCHY de fabrication.py : une seule définition
    de « bobine conforme » dans toute l'application. Import local pour ne pas
    créer de dépendance circulaire entre routers au chargement.
    """
    ref = (no_dossier or "").strip()
    if not ref:
        return False
    try:
        from app.routers.fabrication import FSC_CLAIM_HIERARCHY
    except Exception:
        return False

    entry = conn.execute(
        """SELECT COALESCE(fsc_type_requis,'') AS t, TRIM(COALESCE(reference,'')) AS ref
             FROM planning_entries
            WHERE COALESCE(fsc_requis,0) = 1
              AND (TRIM(COALESCE(reference,'')) = ? OR TRIM(COALESCE(numero_of,'')) = ?)
            LIMIT 1""",
        (ref, ref),
    ).fetchone()
    if not entry:
        return False

    claims = conn.execute(
        """SELECT COALESCE(sr.fsc_type_claim, 'non_fsc') AS claim
             FROM fab_matieres_utilisees fmu
             LEFT JOIN stock_receptions sr ON sr.id = (
                   SELECT i.reception_id FROM stock_reception_items i
                    WHERE TRIM(i.code_barre) = TRIM(fmu.code_barre)
                    ORDER BY i.scanned_at DESC, i.id DESC LIMIT 1)
            WHERE TRIM(COALESCE(fmu.no_dossier,'')) = ?""",
        (entry["ref"] or ref,),
    ).fetchall()

    if not claims:
        return True  # dossier FSC sans aucune traça matière
    autorises = FSC_CLAIM_HIERARCHY.get((entry["t"] or "").strip(), set())
    return any((r["claim"] or "non_fsc") not in autorises for r in claims)


def _fsc_segment_dispo(conn, produit_id: int, emplacement: str) -> dict:
    """Quantités disponibles à un emplacement, ventilées FSC / non-FSC."""
    rows = conn.execute(
        """SELECT COALESCE(fsc,0) AS fsc, SUM(quantite_restante) AS q
             FROM lots_stock
            WHERE produit_id=? AND emplacement=? AND quantite_restante > 0
            GROUP BY COALESCE(fsc,0)""",
        (produit_id, emplacement),
    ).fetchall()
    out = {"fsc": 0.0, "non_fsc": 0.0}
    for r in rows:
        out["fsc" if int(r["fsc"] or 0) else "non_fsc"] += float(r["q"] or 0)
    out["total"] = out["fsc"] + out["non_fsc"]
    return out


# ── Helpers FIFO ──────────────────────────────────────────────────
def get_stock_produit_total(conn, produit_id: int) -> dict:
    """Quantité totale + date FIFO (lot le plus ancien avec restant > 0)."""
    rows = conn.execute(
        """SELECT quantite_restante, date_entree, emplacement
           FROM lots_stock
           WHERE produit_id=? AND quantite_restante > 0
           ORDER BY date_entree ASC""",
        (produit_id,),
    ).fetchall()
    total = sum(r["quantite_restante"] for r in rows)
    date_fifo = rows[0]["date_entree"] if rows else None
    return {"total": total, "date_fifo": date_fifo, "nb_lots": len(rows)}


def _validate_expe_depart_id(conn, value) -> Optional[int]:
    """Vérifie que le départ existe avant de lui rattacher une sortie.

    Un identifiant de départ invalide passé en silence produirait une sortie
    rattachée à rien — pire qu'une sortie non rattachée, parce que la chaîne
    aurait l'air complète.
    """
    if value in (None, ""):
        return None
    try:
        did = int(value)
    except (TypeError, ValueError):
        raise HTTPException(400, "expe_depart_id invalide.") from None
    row = conn.execute("SELECT id FROM expe_departs WHERE id=?", (did,)).fetchone()
    if not row:
        raise HTTPException(400, "Départ d'expédition introuvable.")
    return did


def apply_fifo_sortie(
    conn,
    produit_id: int,
    emplacement: str,
    quantite: float,
    user_email: str,
    user_name: Optional[str] = None,
    note: str = "",
    no_dossier: Optional[str] = None,
    fsc: Optional[int] = None,
    fsc_ecart_confirme: bool = False,
    fsc_ecart_note: Optional[str] = None,
    expe_depart_id: Optional[int] = None,
) -> dict:
    """
    Consomme les lots FIFO pour un emplacement donné.
    Retourne quantite_avant, quantite_apres.

    `expe_depart_id` rattache la sortie au départ qui l'a provoquée. Il reste
    facultatif : toutes les sorties ne sont pas des expéditions (rebut,
    correction, transfert). Mais sans lui sur une vente, la chaîne de contrôle
    s'arrête au stock et reprend au bon de livraison sans rien pour les relier.

    FIFO PAR SEGMENT (paramètre `fsc`) — c'est ce qui protège le claim :

      fsc=1  Sortie certifiée. On ne pioche QUE dans les lots FSC. Si le
             stock FSC ne suffit pas, on refuse par un 409 structuré tant
             que l'opérateur n'a pas confirmé explicitement (voir plus bas).
             Sans cette barrière, une commande FSC servie avec du stock
             ordinaire sortirait certifiée sans que rien ne le signale : le
             claim serait faux et l'audit le trouverait.

      fsc=0  Sortie non certifiée. On consomme le non-FSC d'abord, puis on
             complète avec du FSC si nécessaire. Ce sens-là n'est JAMAIS
             bloqué : vendre du certifié sans revendiquer la certification
             est autorisé (déclassement), et l'interdire immobiliserait du
             stock pour rien. C'est noté au mouvement, pas signalé en écart.

      fsc=None  Comportement historique : FIFO global toutes catégories.
             Conservé pour les appels qui n'ont pas de notion de claim
             (inventaires, corrections, scripts) — ne pas l'utiliser pour
             une sortie commerciale.

    Écart confirmé (fsc=1, stock FSC insuffisant) : `fsc_ecart_confirme=True`
    + une note obligatoire. Le mouvement part alors avec fsc_ecart=1 et la
    justification, et ressort tel quel dans le traceur. L'idée n'est pas
    d'empêcher l'atelier de travailler, c'est qu'aucun complément non
    certifié ne puisse passer silencieusement.
    """
    lots = conn.execute(
        """SELECT id, quantite_restante, date_entree, COALESCE(fsc,0) AS fsc
           FROM lots_stock
           WHERE produit_id=? AND emplacement=? AND quantite_restante > 0
           ORDER BY date_entree ASC, id ASC""",
        (produit_id, emplacement),
    ).fetchall()

    total_dispo = sum(l["quantite_restante"] for l in lots)
    if quantite > total_dispo:
        raise HTTPException(400, f"Stock insuffisant sur {emplacement} : {total_dispo} disponibles")

    lots_fsc = [l for l in lots if int(l["fsc"] or 0) == 1]
    lots_std = [l for l in lots if int(l["fsc"] or 0) != 1]
    dispo_fsc = sum(float(l["quantite_restante"]) for l in lots_fsc)
    dispo_std = sum(float(l["quantite_restante"]) for l in lots_std)

    ecart = 0
    ecart_note = None
    if fsc is None:
        ordre = lots                       # legacy : un seul flux, ordre FIFO pur
    elif int(fsc) == 1:
        if quantite > dispo_fsc + 1e-9:
            complement = round(quantite - dispo_fsc, 4)
            if not fsc_ecart_confirme:
                # 409 et non 400 : ce n'est pas une requête malformée, c'est
                # un conflit d'état que l'opérateur peut lever en connaissance
                # de cause. Le corps est structuré pour que l'interface
                # propose la confirmation sans re-parser un message texte.
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "fsc_stock_insuffisant",
                        "emplacement": emplacement,
                        "demande": quantite,
                        "dispo_fsc": dispo_fsc,
                        "dispo_non_fsc": dispo_std,
                        "complement_non_fsc": complement,
                        "message": (
                            f"Stock FSC insuffisant sur {emplacement} : "
                            f"{dispo_fsc:g} certifié(s) disponible(s) pour {quantite:g} demandé(s). "
                            f"Compléter avec {complement:g} non certifié(s) rendrait le claim FSC "
                            f"de cette sortie inexact."
                        ),
                    },
                )
            justification = (fsc_ecart_note or "").strip()
            if not justification:
                raise HTTPException(
                    400,
                    "Écart FSC : une justification est obligatoire pour compléter "
                    "une sortie certifiée avec du stock non certifié.",
                )
            ecart = 1
            ecart_note = (
                f"Complément non FSC de {complement:g} sur {quantite:g} — {justification}"
            )
        ordre = lots_fsc + lots_std        # certifié d'abord
    else:
        ordre = lots_std + lots_fsc        # déclassement autorisé, non signalé

    quantite_avant = total_dispo
    restant = quantite
    now = _now_paris().isoformat()

    conso_fsc = 0.0
    conso_std = 0.0
    # Détail de consommation : quels lots, dans quelle proportion. C'est ce
    # que la ligne agrégée de `mouvements_stock` perdait — et c'est exactement
    # ce qu'un auditeur demande quand un dossier a produit plusieurs lots.
    lots_consommes: list[dict] = []
    for lot in ordre:
        if restant <= 0:
            break
        consomme = min(float(lot["quantite_restante"]), restant)
        conn.execute(
            "UPDATE lots_stock SET quantite_restante=? WHERE id=?",
            (float(lot["quantite_restante"]) - consomme, lot["id"]),
        )
        if int(lot["fsc"] or 0) == 1:
            conso_fsc += consomme
        else:
            conso_std += consomme
        lots_consommes.append({
            "lot_id": lot["id"],
            "quantite": consomme,
            "fsc": int(lot["fsc"] or 0),
        })
        restant -= consomme

    quantite_apres = total_dispo - quantite

    # Mettre à jour stock_emplacements (vue agrégée)
    conn.execute(
        """UPDATE stock_emplacements
           SET quantite=?, updated_at=?, updated_by=?, commentaire=?
           WHERE produit_id=? AND emplacement=?""",
        (quantite_apres, now, user_email, note or None, produit_id, emplacement),
    )

    # Historique
    cur = conn.execute(
        """INSERT INTO mouvements_stock
           (produit_id,emplacement,type_mouvement,quantite,quantite_avant,quantite_apres,note,created_at,created_by,created_by_name,no_dossier,fsc,fsc_ecart,fsc_ecart_note,expe_depart_id)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (produit_id, emplacement, "sortie", quantite, quantite_avant, quantite_apres,
         note, now, user_email, user_name, no_dossier,
         (int(fsc) if fsc is not None else None), ecart, ecart_note,
         (int(expe_depart_id) if expe_depart_id else None)),
    )
    mouvement_id = cur.lastrowid

    # `fsc` et `no_dossier` sont recopiés depuis le lot au moment de la
    # consommation, pas lus plus tard par jointure : une correction ultérieure
    # sur le lot ne doit pas réécrire ce qui est physiquement parti.
    for c in lots_consommes:
        dos = conn.execute(
            "SELECT no_dossier FROM lots_stock WHERE id=?", (c["lot_id"],)
        ).fetchone()
        conn.execute(
            """INSERT INTO mouvements_stock_lots
               (mouvement_id, lot_id, quantite, fsc, no_dossier, created_at)
               VALUES (?,?,?,?,?,?)""",
            (mouvement_id, c["lot_id"], c["quantite"], c["fsc"],
             (dos["no_dossier"] if dos else None), now),
        )

    return {
        "quantite_avant": quantite_avant,
        "quantite_apres": quantite_apres,
        "mouvement_id": mouvement_id,
        "consomme_fsc": conso_fsc,
        "consomme_non_fsc": conso_std,
        "lots_consommes": lots_consommes,
        "fsc_ecart": ecart,
        "fsc_ecart_note": ecart_note,
    }


def sortir_lot_fifo(
    conn,
    produit_id: int,
    emplacement: str,
    user_email: str,
    user_name: Optional[str] = None,
    note: str = "",
    fsc: Optional[int] = None,
    expe_depart_id: Optional[int] = None,
) -> dict:
    """Sortie du lot FIFO le plus ancien à un emplacement (quantité = lot entier).

    `fsc` restreint au segment demandé — même logique que deplacer_lot_fifo :
    sortir « la plus vieille palette » sans distinction viderait le FSC en
    premier sur un emplacement mixte, alors que c'est le stock le plus
    précieux et le seul qui ne se remplace pas par un achat ordinaire.
    """
    sql = """SELECT id, quantite_restante, COALESCE(fsc,0) AS fsc
               FROM lots_stock
              WHERE produit_id=? AND emplacement=? AND quantite_restante > 0"""
    params: list = [produit_id, emplacement]
    if fsc is not None:
        sql += " AND COALESCE(fsc,0)=?"
        params.append(int(fsc))
    sql += " ORDER BY date_entree ASC, id ASC LIMIT 1"
    lot = conn.execute(sql, params).fetchone()
    if not lot:
        if fsc is not None:
            seg = "certifié FSC" if int(fsc) == 1 else "non certifié"
            raise HTTPException(404, f"Aucun lot {seg} à cet emplacement")
        raise HTTPException(404, "Aucun lot actif à cet emplacement")
    qte_lot = float(lot["quantite_restante"])
    final_note = (note or "").strip() or "Sortie lot FIFO"
    # On sort exactement ce lot : le segment est déjà celui du lot trouvé,
    # donc aucun risque de complément non certifié à confirmer ici.
    result = apply_fifo_sortie(
        conn, produit_id, emplacement, qte_lot, user_email, user_name, final_note,
        fsc=int(lot["fsc"] or 0),
        fsc_ecart_confirme=True,
        fsc_ecart_note="Sortie du lot entier",
        expe_depart_id=expe_depart_id,
    )
    return {**result, "quantite_sortie": qte_lot, "fsc": int(lot["fsc"] or 0)}


def deplacer_lot_fifo(
    conn,
    produit_id: int,
    emplacement_source: str,
    emplacement_destination: str,
    user_email: str,
    user_name: Optional[str] = None,
    fsc: Optional[int] = None,
) -> dict:
    """Déplace le lot FIFO le plus ancien d'un emplacement vers un autre.

    `fsc` sélectionne le SEGMENT à déplacer quand du certifié et du non
    certifié cohabitent à l'emplacement source (1 = FSC, 0 = non FSC,
    None = le plus ancien tous segments confondus). Sans ce paramètre,
    l'opérateur qui voulait ranger sa palette FSC déplaçait en réalité la
    plus ancienne palette de l'emplacement, sans moyen de le savoir ni de
    le corriger autrement qu'en refaisant deux mouvements.
    """
    # Récupérer le lot FIFO source, éventuellement restreint à un segment.
    sql = """SELECT id, quantite_restante, date_entree, COALESCE(fsc,0) AS fsc,
                    no_dossier, fsc_ecart, fsc_link_reconstitue
               FROM lots_stock
              WHERE produit_id=? AND emplacement=? AND quantite_restante > 0"""
    params: list = [produit_id, emplacement_source]
    if fsc is not None:
        sql += " AND COALESCE(fsc,0)=?"
        params.append(int(fsc))
    sql += " ORDER BY date_entree ASC, id ASC LIMIT 1"
    lot = conn.execute(sql, params).fetchone()
    if not lot:
        if fsc is not None:
            seg = "certifié FSC" if int(fsc) == 1 else "non certifié"
            raise HTTPException(
                404, f"Aucun lot {seg} à l'emplacement source {emplacement_source}"
            )
        raise HTTPException(404, "Aucun lot actif à l'emplacement source")

    qte_lot = float(lot["quantite_restante"])
    lot_id = lot["id"]
    date_entree = lot["date_entree"]
    # Le claim et son dossier voyagent AVEC la palette : un déplacement est un
    # rangement, pas une transformation. Sans cette recopie, ranger une palette
    # certifiée en zone A la faisait sortir non certifiée — la perte de claim
    # la plus coûteuse possible, et la plus silencieuse.
    lot_fsc = int(lot["fsc"] or 0)
    lot_dossier = lot["no_dossier"]
    lot_ecart = int(lot["fsc_ecart"] or 0)
    lot_reconstitue = int(lot["fsc_link_reconstitue"] or 0)
    now = _now_paris().isoformat()
    
    # Quantité réellement présente à la source AVANT le déplacement.
    #
    # ATTENTION — correction d'un bug antérieur : le code posait
    # `quantite_avant_source = qte_lot` puis écrivait `quantite = 0` dans
    # stock_emplacements. Cela ne tenait que si le lot déplacé était le SEUL
    # de l'emplacement. Dès qu'il y en avait deux, déplacer le plus ancien
    # remettait à zéro l'agrégat de l'emplacement source alors que le second
    # lot y était toujours physiquement : le stock disparaissait de la vue
    # agrégée tout en restant dans lots_stock. La segmentation FSC rend ce cas
    # ordinaire (une pile certifiée + une pile non certifiée au même endroit),
    # donc on calcule les deux bornes depuis les lots.
    row_avant = conn.execute(
        """SELECT COALESCE(SUM(quantite_restante),0) AS q FROM lots_stock
            WHERE produit_id=? AND emplacement=? AND quantite_restante > 0""",
        (produit_id, emplacement_source),
    ).fetchone()
    quantite_avant_source = float(row_avant["q"] or 0)
    quantite_apres_source = quantite_avant_source - qte_lot

    # Mettre à jour le lot source (quantite_restante = 0)
    conn.execute(
        "UPDATE lots_stock SET quantite_restante=? WHERE id=?",
        (0, lot_id),
    )

    # Créer un nouveau lot à la destination, claim et dossier compris.
    cursor = conn.execute(
        """INSERT INTO lots_stock
             (produit_id, emplacement, quantite_initiale, quantite_restante, date_entree,
              created_at, created_by, fsc, no_dossier, fsc_ecart, fsc_link_reconstitue)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (produit_id, emplacement_destination, qte_lot, qte_lot, date_entree, now,
         user_email, lot_fsc, lot_dossier, lot_ecart, lot_reconstitue),
    )
    lot_dest_id = cursor.lastrowid

    # Mettre à jour stock_emplacements pour la source
    conn.execute(
        """UPDATE stock_emplacements
           SET quantite=?, updated_at=?, updated_by=?, commentaire='Déplacement vers ' || ?
           WHERE produit_id=? AND emplacement=?""",
        (quantite_apres_source, now, user_email, emplacement_destination, produit_id, emplacement_source),
    )

    # Mettre à jour ou créer stock_emplacements pour la destination
    existing_dest = conn.execute(
        "SELECT quantite FROM stock_emplacements WHERE produit_id=? AND emplacement=?",
        (produit_id, emplacement_destination),
    ).fetchone()
    
    if existing_dest:
        quantite_apres_dest = float(existing_dest["quantite"]) + qte_lot
        conn.execute(
            """UPDATE stock_emplacements
               SET quantite=?, updated_at=?, updated_by=?, commentaire='Déplacement depuis ' || ?
               WHERE produit_id=? AND emplacement=?""",
            (quantite_apres_dest, now, user_email, emplacement_source, produit_id, emplacement_destination),
        )
    else:
        quantite_apres_dest = qte_lot
        conn.execute(
            """INSERT INTO stock_emplacements (produit_id, emplacement, quantite, updated_at, updated_by, commentaire)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (produit_id, emplacement_destination, quantite_apres_dest, now, user_email, f'Déplacement depuis {emplacement_source}'),
        )
    
    # Historique : sortie de la source. `lot_id` pointe le lot vidé, `fsc`
    # porte son claim — c'est ce couple qui permet au traceur de suivre une
    # palette d'emplacement en emplacement au lieu de perdre sa trace à
    # chaque rangement.
    conn.execute(
        """INSERT INTO mouvements_stock
           (produit_id,emplacement,type_mouvement,quantite,quantite_avant,quantite_apres,note,created_at,created_by,created_by_name,no_dossier,fsc,lot_id)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (produit_id, emplacement_source, "sortie", qte_lot, quantite_avant_source,
         quantite_apres_source, f"Déplacement vers {emplacement_destination}", now,
         user_email, user_name, lot_dossier, lot_fsc, lot_id),
    )

    # Historique : entrée à la destination
    quantite_avant_dest = quantite_apres_dest - qte_lot
    conn.execute(
        """INSERT INTO mouvements_stock
           (produit_id,emplacement,type_mouvement,quantite,quantite_avant,quantite_apres,note,created_at,created_by,created_by_name,no_dossier,fsc,lot_id)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (produit_id, emplacement_destination, "entree", qte_lot, quantite_avant_dest,
         quantite_apres_dest, f"Déplacement depuis {emplacement_source}", now,
         user_email, user_name, lot_dossier, lot_fsc, lot_dest_id),
    )

    return {
        "quantite_avant": quantite_avant_source,
        "quantite_apres": quantite_apres_source,
        "quantite_deplacee": qte_lot,
        "fsc": lot_fsc,
        "no_dossier": lot_dossier,
        "lot_id_source": lot_id,
        "lot_id_destination": lot_dest_id,
    }


# ── Recherche instantanée ─────────────────────────────────────────
@router.get("/api/stock/search")
def search(request: Request, q: str = "", limit: int = 12, tout: int = 0):
    """Recherche unifiée : produits + emplacements. 'text contains'.

    `tout=1` (barre de recherche globale de MyStock) ajoute les matières
    premières — trouvées par référence, désignation, abréviation, référence
    fournisseur ou article RVGI d'une variante, ou par l'emplacement où elles
    sont rangées — et les bobines, par code-barres ou lot fournisseur. Les
    autres appelants (suggestions de référence produit) n'en ont pas besoin et
    ne paient pas ces requêtes.
    """
    require_stock(request)
    q = q.strip()
    if not q:
        return {"produits": [], "emplacements": []}

    pattern = f"%{q}%"
    prod_where, prod_params = _produit_search_where_args(q)
    with get_db() as conn:
        produits = conn.execute(
            f"""SELECT p.id, p.reference, p.designation, p.unite,
                      COALESCE(p.type, 'fabrique') AS type,
                      COALESCE(SUM(l.quantite_restante),0) as stock_total,
                      MIN(CASE WHEN l.quantite_restante>0 THEN l.date_entree END) as date_fifo
               FROM produits p
               LEFT JOIN lots_stock l ON l.produit_id=p.id
               WHERE {prod_where}
               GROUP BY p.id
               ORDER BY {_PRODUIT_RANG_SQL}, p.reference
               LIMIT ?""",
            (*prod_params, *_rang_args(q), limit),
        ).fetchall()

        # Emplacements : stock réel + référentiel plan (grille A/B/… + numéro)
        empls = conn.execute(
            """SELECT DISTINCT s.emplacement,
                      COUNT(DISTINCT s.produit_id) as nb_refs,
                      COALESCE(SUM(s.quantite),0) as total_unites,
                      s.derniere_inventaire
               FROM stock_emplacements s
               WHERE s.emplacement LIKE ? AND s.quantite > 0
               GROUP BY s.emplacement
               ORDER BY s.emplacement
               LIMIT ?""",
            (pattern, limit),
        ).fetchall()

        plan_empl = conn.execute(
            """SELECT code as emplacement,
                      0 as nb_refs,
                      0 as total_unites,
                      NULL as derniere_inventaire
               FROM emplacements_plan
               WHERE code LIKE ?
               ORDER BY code
               LIMIT ?""",
            (pattern, limit * 2),
        ).fetchall()

    by_code = {r["emplacement"]: dict(r) for r in empls}
    for r in plan_empl:
        d = dict(r)
        code = d["emplacement"]
        if code not in by_code:
            by_code[code] = d
    merged_empl = sorted(by_code.values(), key=lambda x: x["emplacement"])[:limit]

    res = {
        "produits": [dict(r) for r in produits],
        "emplacements": merged_empl,
    }
    if tout:
        with get_db() as conn:
            res["matieres"] = _search_matieres(conn, q, limit)
            res["bobines"] = _search_bobines(conn, q, limit)
    return res


def _search_matieres(conn: sqlite3.Connection, q: str, limit: int) -> list[dict]:
    """Matières actives dont un identifiant contient `q`.

    `emplacement` est renseigné quand c'est l'emplacement qui a répondu : la
    barre de recherche dit alors où la matière est rangée plutôt que de laisser
    deviner pourquoi elle est sortie.
    """
    motif = f"%{q.upper()}%"
    try:
        rows = conn.execute(
            """SELECT mp.id, mp.reference, mp.designation, mp.categorie,
                      mp.abbreviation,
                      (SELECT e.emplacement FROM mp_emplacements e
                        WHERE e.matiere_id = mp.id AND e.quantite > 0
                          AND UPPER(e.emplacement) LIKE ?
                        ORDER BY e.emplacement LIMIT 1) AS emplacement
                 FROM matieres_premieres mp
                WHERE mp.actif = 1
                  AND (UPPER(IFNULL(mp.reference,'')) LIKE ?
                       OR UPPER(IFNULL(mp.designation,'')) LIKE ?
                       OR UPPER(IFNULL(mp.abbreviation,'')) LIKE ?
                       OR mp.id IN (SELECT v.matiere_id FROM mp_variantes v
                                     WHERE v.actif = 1
                                       AND (UPPER(IFNULL(v.ref_fournisseur,'')) LIKE ?
                                            OR UPPER(IFNULL(v.libelle_technique,'')) LIKE ?
                                            OR UPPER(IFNULL(v.rvgi_code1,'') || '/' || IFNULL(v.rvgi_code2,'')) LIKE ?))
                       OR mp.id IN (SELECT e.matiere_id FROM mp_emplacements e
                                     WHERE e.quantite > 0 AND UPPER(e.emplacement) LIKE ?))
                ORDER BY CASE WHEN UPPER(IFNULL(mp.reference,'')) = ? THEN 0
                              WHEN UPPER(IFNULL(mp.reference,'')) LIKE ? THEN 1
                              ELSE 2 END,
                         mp.reference
                LIMIT ?""",
            (motif, motif, motif, motif, motif, motif, motif, motif,
             q.upper(), q.upper() + "%", limit),
        ).fetchall()
    except sqlite3.OperationalError:
        # Base sans mp_variantes / mp_emplacements : on retombe sur la fiche seule.
        rows = conn.execute(
            """SELECT mp.id, mp.reference, mp.designation, mp.categorie,
                      mp.abbreviation, NULL AS emplacement
                 FROM matieres_premieres mp
                WHERE mp.actif = 1
                  AND (UPPER(IFNULL(mp.reference,'')) LIKE ?
                       OR UPPER(IFNULL(mp.designation,'')) LIKE ?
                       OR UPPER(IFNULL(mp.abbreviation,'')) LIKE ?)
                ORDER BY mp.reference
                LIMIT ?""",
            (motif, motif, motif, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def _search_bobines(conn: sqlite3.Connection, q: str, limit: int) -> list[dict]:
    """Bobines (unités de stock matière) par code-barres ou lot fournisseur.

    La matière n'entre pas dans le filtre : chercher « 2028Y » rendrait toutes
    ses bobines, que la ligne de la matière couvre déjà.
    """
    motif = f"%{q.upper()}%"
    try:
        rows = conn.execute(
            """SELECT b.id, b.code_barre, b.lot_fournisseur, b.etat,
                      b.metrage_restant, b.matiere_id,
                      mp.reference AS matiere_reference,
                      mp.designation AS matiere_designation
                 FROM stock_bobines b
                 LEFT JOIN matieres_premieres mp ON mp.id = b.matiere_id
                WHERE b.etat <> ?
                  AND (UPPER(b.code_barre) LIKE ?
                       OR UPPER(IFNULL(b.lot_fournisseur,'')) LIKE ?)
                ORDER BY b.etat = 'stock' DESC, b.created_at DESC
                LIMIT ?""",
            (_sb.ETAT_ANNULEE, motif, motif, limit),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    return [dict(r) for r in rows]


# ── Vue tableau de bord (grille) ──────────────────────────────────
@router.get("/api/stock/vue-globale")
def vue_globale(request: Request):
    """Données du tableau de bord MyStock : une ligne par (emplacement × produit) avec lots actifs."""
    require_stock(request)
    with get_db() as conn:
        grille_rows = conn.execute(
            """SELECT l.emplacement, p.id AS id, p.reference, p.designation, p.unite,
                      SUM(l.quantite_restante) AS quantite
               FROM lots_stock l
               JOIN produits p ON p.id = l.produit_id
               WHERE l.quantite_restante > 0
               GROUP BY l.emplacement, p.id, p.reference, p.designation, p.unite
               ORDER BY l.emplacement, p.reference"""
        ).fetchall()
        stats_row = conn.execute(
            """SELECT
               COUNT(DISTINCT p.id) AS nb_refs,
               COUNT(DISTINCT CASE WHEN s.quantite > 0 THEN s.emplacement END) AS nb_empl,
               COALESCE(SUM(s.quantite), 0) AS total_unites
               FROM produits p
               LEFT JOIN stock_emplacements s ON s.produit_id = p.id"""
        ).fetchone()
        mvts = conn.execute(
            f"""SELECT {_MVT_FIELDS}, p.reference, p.designation, p.unite,
                      COALESCE(NULLIF(TRIM(m.created_by_name),''), u.nom) AS created_by_nom
               FROM mouvements_stock m
               JOIN produits p ON p.id = m.produit_id
               {_STOCK_USER_JOIN}
               ORDER BY m.created_at DESC LIMIT 15"""
        ).fetchall()
    return {
        "grille": [dict(r) for r in grille_rows],
        "stats": dict(stats_row) if stats_row else {},
        "derniers_mouvements": [dict(r) for r in mvts],
    }


# ── Produits CRUD ─────────────────────────────────────────────────
@router.get("/api/stock/produits")
def list_produits(
    request: Request,
    q: Optional[str] = None,
    client: Optional[str] = None,
    limit: int = 50,
):
    require_stock(request)
    client_qs = (client or "").strip()
    qs = (q or "").strip()
    if client_qs:
        prod_where, prod_params = _produit_client_search_where_args(client_qs)
        limit = min(max(limit, 1), 500)
    elif qs:
        prod_where, prod_params = _produit_search_where_args(qs)
    else:
        prod_where = "(p.reference LIKE ? OR IFNULL(p.designation,'') LIKE ?)"
        prod_params = ["%", "%"]
    with get_db() as conn:
        rows = conn.execute(
            f"""SELECT p.id, p.reference, p.designation, p.unite, p.description,
                      COALESCE(SUM(l.quantite_restante),0) as stock_total,
                      MIN(CASE WHEN l.quantite_restante>0 THEN l.date_entree END) as date_fifo,
                      COUNT(DISTINCT CASE WHEN l.quantite_restante>0 THEN l.emplacement END) as nb_emplacements
               FROM produits p
               LEFT JOIN lots_stock l ON l.produit_id=p.id
               WHERE {prod_where}
               GROUP BY p.id ORDER BY p.reference LIMIT ?""",
            (*prod_params, limit),
        ).fetchall()
    return [dict(r) for r in rows]


@router.get("/api/stock/produits/export")
def export_produits_referentiel(request: Request, format: str = "csv"):
    """Export CSV ou page d'impression du référentiel — avant /{produit_id} (sinon 'export' est parsé en id)."""
    require_stock(request)
    fmt = (format or "csv").strip().lower()
    with get_db() as conn:
        rows = conn.execute(
            "SELECT reference, unite, designation FROM produits ORDER BY reference"
        ).fetchall()
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=";")
        writer.writerow(["reference", "unite", "designation"])
        for r in rows:
            writer.writerow([r["reference"] or "", r["unite"] or "", r["designation"] or ""])
        data = buf.getvalue().encode("utf-8-sig")
        return StreamingResponse(
            io.BytesIO(data),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="references_unites_vente.csv"'},
        )
    if fmt == "print":
        html_rows = "".join(
            f"<tr><td>{r['reference'] or ''}</td><td>{r['unite'] or ''}</td>"
            f"<td>{r['designation'] or ''}</td></tr>"
            for r in rows
        )
        html = f"""<!DOCTYPE html><html lang="fr"><head><meta charset="UTF-8">
<title>Références et unités de vente</title>
<style>
body{{font-family:system-ui,sans-serif;margin:24px;color:#111}}
h1{{font-size:18px;margin:0 0 4px}}
p{{color:#555;font-size:12px;margin:0 0 16px}}
table{{width:100%;border-collapse:collapse;font-size:12px}}
th,td{{border:1px solid #ccc;padding:8px 10px;text-align:left}}
th{{background:#f1f5f9;font-weight:700}}
tr:nth-child(even){{background:#f8fafc}}
@media print{{body{{margin:12px}}}}
</style></head><body>
<h1>Références et unités de vente</h1>
<p>Export MyStock — {_now_paris().strftime("%d/%m/%Y %H:%M")} — {len(rows)} référence(s)</p>
<table><thead><tr><th>Référence</th><th>Unité de vente</th><th>Désignation</th></tr></thead>
<tbody>{html_rows}</tbody></table>
<script>window.onload=function(){{window.print();}}</script>
</body></html>"""
        return StreamingResponse(
            io.BytesIO(html.encode("utf-8")),
            media_type="text/html; charset=utf-8",
        )
    raise HTTPException(400, "Format non supporté (csv ou print).")


@router.get("/api/stock/produits/{produit_id}")
def get_produit(produit_id: int, request: Request):
    require_stock(request)
    with get_db() as conn:
        p = conn.execute("SELECT * FROM produits WHERE id=?", (produit_id,)).fetchone()
        if not p:
            raise HTTPException(404, "Produit non trouvé")

        # Stock par emplacement avec date FIFO par emplacement
        # Une ligne par (emplacement, segment FSC) : voir get_emplacement().
        empls = conn.execute(
            """SELECT l.emplacement,
                      COALESCE(l.fsc,0) as fsc,
                      MAX(COALESCE(l.fsc_ecart,0)) as fsc_ecart,
                      SUM(l.quantite_restante) as quantite,
                      COUNT(*) as nb_lots,
                      MIN(CASE WHEN l.quantite_restante>0 THEN l.date_entree END) as date_fifo_empl,
                      (SELECT l2.quantite_restante FROM lots_stock l2
                       WHERE l2.produit_id=? AND l2.emplacement=l.emplacement
                         AND l2.quantite_restante > 0
                         AND COALESCE(l2.fsc,0) = COALESCE(l.fsc,0)
                       ORDER BY l2.date_entree ASC, l2.id ASC LIMIT 1) as quantite_lot_fifo,
                      MAX(s.derniere_inventaire) as derniere_inventaire,
                      MAX(s.updated_at) as updated_at,
                      MAX(s.updated_by) as updated_by,
                      MAX(s.commentaire) as commentaire
               FROM lots_stock l
               LEFT JOIN stock_emplacements s ON s.produit_id=l.produit_id AND s.emplacement=l.emplacement
               WHERE l.produit_id=? AND l.quantite_restante>0
               GROUP BY l.emplacement, COALESCE(l.fsc,0)
               ORDER BY l.emplacement, COALESCE(l.fsc,0) DESC""",
            (produit_id, produit_id),
        ).fetchall()

        # FIFO global
        fifo = get_stock_produit_total(conn, produit_id)

        # Historique mouvements
        mvts = conn.execute(
            f"""SELECT {_MVT_FIELDS}, p.reference, p.designation, p.unite,
                      COALESCE(NULLIF(TRIM(m.created_by_name),''), u.nom) AS created_by_nom
               FROM mouvements_stock m
               JOIN produits p ON p.id=m.produit_id
               {_STOCK_USER_JOIN}
               WHERE m.produit_id=?
               ORDER BY m.created_at DESC LIMIT 80""",
            (produit_id,),
        ).fetchall()

        # Alerte inventaire
        now = _now_paris()
        empl_data = []
        for e in empls:
            d = dict(e)
            if e["derniere_inventaire"]:
                try:
                    inv = str(e["derniere_inventaire"]).replace("Z", "")[:19]
                    delta = (now - datetime.fromisoformat(inv)).days
                    d["jours_depuis_inventaire"] = delta
                    d["alerte_inventaire"] = delta > INVENTAIRE_ALERTE_JOURS
                except Exception:
                    d["jours_depuis_inventaire"] = None
                    d["alerte_inventaire"] = True
            else:
                d["jours_depuis_inventaire"] = None
                d["alerte_inventaire"] = True
            empl_data.append(d)

    # Durée de stock en jours
    jours_stock = None
    if fifo["date_fifo"]:
        try:
            jours_stock = (_now_paris() - datetime.fromisoformat(fifo["date_fifo"][:19])).days
        except Exception:
            pass

    return {
        "produit": dict(p),
        "stock_total": fifo["total"],
        "date_fifo": fifo["date_fifo"],
        "jours_stock": jours_stock,
        "nb_lots": fifo["nb_lots"],
        "emplacements": empl_data,
        "stock_fsc": sum(float(e["quantite"] or 0) for e in empl_data if int(e["fsc"] or 0) == 1),
        "stock_non_fsc": sum(float(e["quantite"] or 0) for e in empl_data if int(e["fsc"] or 0) != 1),
        "mouvements": [dict(r) for r in mvts],
    }


@router.get("/api/stock/produits/{produit_id}/emplacements")
def get_produit_emplacements_compat(produit_id: int, request: Request):
    """Alias historique : l’app chargeait cette URL par erreur."""
    return get_produit(produit_id, request)


@router.post("/api/stock/produits")
async def create_produit(request: Request):
    user = require_stock_write(request)
    body = await request.json()
    ref = canoniser_reference_produit(body.get("reference"))
    if not ref:
        raise HTTPException(400, "Référence obligatoire")
    # Sans désignation, la référence : la synchro RVGI la remplace par le
    # libellé de l'article. Le commentaire est celui du mouvement d'entrée
    # (« Production | 2026-05-29 | Palette de 211 Cartons »), pas un libellé.
    des = (body.get("designation") or "").strip() or ref
    q = body.get("quantite")
    description = ""
    if q is not None and str(q).strip() != "":
        description = f"Quantité: {str(q).strip()}"
    # Par défaut, l'unité de vente est "étiquette" (singulier ; le pluriel est géré côté frontend).
    unite = (body.get("unite") or "étiquette").strip() or "étiquette"
    now = _now_paris().isoformat()
    with get_db() as conn:
        try:
            cursor = conn.execute(
                "INSERT INTO produits (reference,designation,description,unite,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                (ref, des, description, unite, now, now),
            )
            conn.commit()
            log_action(
                user=user,
                action="CREATE",
                module="stock",
                objet=f"Produit {ref} — {des}",
                detail={"reference": ref},
                ip=request.client.host if request.client else None,
            )
            return {"success": True, "id": cursor.lastrowid, "existing": False, "reference": ref}
        except sqlite3.IntegrityError:
            conn.rollback()
            row = conn.execute("SELECT id FROM produits WHERE reference=?", (ref,)).fetchone()
            if row:
                return {"success": True, "id": row["id"], "existing": True, "reference": ref}
            raise HTTPException(409, "Conflit en base pour cette référence")


@router.put("/api/stock/produits/{produit_id}")
async def update_produit(produit_id: int, request: Request):
    user = require_stock_write(request)
    body = await request.json()
    now = _now_paris().isoformat()
    ref_audit = ""
    with get_db() as conn:
        prow = conn.execute(
            "SELECT reference FROM produits WHERE id=?", (produit_id,)
        ).fetchone()
        if not prow:
            raise HTTPException(404, "Produit non trouvé")
        ref_audit = prow["reference"] or ""
        conn.execute(
            "UPDATE produits SET designation=?,description=?,unite=?,updated_at=? WHERE id=?",
            (body.get("designation"), body.get("description"), body.get("unite"), now, produit_id),
        )
        conn.commit()
    log_action(
        user=user,
        action="UPDATE",
        module="stock",
        objet=f"Produit {ref_audit}",
        ip=request.client.host if request.client else None,
    )
    return {"success": True}


@router.post("/api/stock/produits/{produit_id}/convertir-unite")
async def convertir_unite_produit(produit_id: int, request: Request):
    """Change l'unité de vente d'un produit et applique un facteur de conversion
    à toutes les quantités en stock (lots_stock + stock_emplacements).
    Les mouvements historiques (mouvements_stock) ne sont pas modifiés."""
    user = require_stock_write(request)
    body = await request.json()
    nouvelle_unite = (body.get("nouvelle_unite") or "").strip()
    if not nouvelle_unite:
        raise HTTPException(400, "Nouvelle unité obligatoire.")
    try:
        facteur = float(body.get("facteur", 0))
    except (TypeError, ValueError):
        raise HTTPException(400, "Facteur invalide.") from None
    if facteur <= 0:
        raise HTTPException(400, "Facteur doit être strictement positif.")
    now = _now_paris().isoformat()

    with get_db() as conn:
        prow = conn.execute(
            "SELECT id, reference, designation, unite FROM produits WHERE id=?",
            (produit_id,),
        ).fetchone()
        if not prow:
            raise HTTPException(404, "Produit non trouvé.")
        ancienne_unite = prow["unite"] or "—"

        old_total_row = conn.execute(
            "SELECT COALESCE(SUM(quantite_restante), 0) AS s FROM lots_stock WHERE produit_id=?",
            (produit_id,),
        ).fetchone()
        old_total = float(old_total_row["s"]) if old_total_row else 0.0

        # 1. Unité du produit
        conn.execute(
            "UPDATE produits SET unite=?, updated_at=? WHERE id=?",
            (nouvelle_unite, now, produit_id),
        )
        # 2. Lots actifs et historiques (quantite_initiale + quantite_restante)
        conn.execute(
            "UPDATE lots_stock SET quantite_restante=quantite_restante*?, "
            "quantite_initiale=quantite_initiale*? WHERE produit_id=?",
            (facteur, facteur, produit_id),
        )
        # 3. Résumé dénormalisé par emplacement
        conn.execute(
            "UPDATE stock_emplacements SET quantite=quantite*?, updated_at=? WHERE produit_id=?",
            (facteur, now, produit_id),
        )
        # 4. Trace dans mouvements_stock (type 'inventaire') par emplacement actif
        empls_actifs = conn.execute(
            "SELECT emplacement, SUM(quantite_restante) AS qte FROM lots_stock "
            "WHERE produit_id=? AND quantite_restante>0 GROUP BY emplacement",
            (produit_id,),
        ).fetchall()
        created_by_name = (user.get("nom") or "").strip() or None
        note_ajust = (
            f"{_NOTE_CONVERSION_UNITE} : {ancienne_unite} → {nouvelle_unite} "
            f"(facteur ×{facteur:g})"
        )
        for r in empls_actifs:
            qte_apres = float(r["qte"] or 0)
            qte_avant = qte_apres / facteur if facteur else qte_apres
            conn.execute(
                """INSERT INTO mouvements_stock
                   (produit_id, emplacement, type_mouvement, quantite,
                    quantite_avant, quantite_apres, note, created_at,
                    created_by, created_by_name)
                   VALUES (?, ?, 'inventaire', ?, ?, ?, ?, ?, ?, ?)""",
                (
                    produit_id, r["emplacement"], qte_apres - qte_avant,
                    qte_avant, qte_apres, note_ajust, now,
                    user.get("email"), created_by_name,
                ),
            )

        new_total_row = conn.execute(
            "SELECT COALESCE(SUM(quantite_restante), 0) AS s FROM lots_stock WHERE produit_id=?",
            (produit_id,),
        ).fetchone()
        new_total = float(new_total_row["s"]) if new_total_row else 0.0
        conn.commit()

    log_action(
        user=user,
        action="UPDATE",
        module="stock",
        objet=f"Conversion unité {prow['reference']} : {ancienne_unite} → {nouvelle_unite} (x{facteur:g})",
        detail={
            "ancienne_unite": ancienne_unite,
            "nouvelle_unite": nouvelle_unite,
            "facteur": facteur,
            "stock_total_avant": old_total,
            "stock_total_apres": new_total,
        },
        ip=request.client.host if request.client else None,
    )
    return {
        "success": True,
        "reference": prow["reference"],
        "ancienne_unite": ancienne_unite,
        "nouvelle_unite": nouvelle_unite,
        "facteur": facteur,
        "stock_total_avant": old_total,
        "stock_total_apres": new_total,
    }


@router.delete("/api/stock/produits/{produit_id}")
def delete_produit(produit_id: int, request: Request):
    user = require_stock_write(request)
    ref_audit = ""
    with get_db() as conn:
        prow = conn.execute(
            "SELECT reference FROM produits WHERE id=?", (produit_id,)
        ).fetchone()
        if not prow:
            raise HTTPException(404, "Produit non trouvé")
        ref_audit = prow["reference"] or ""

        # -- Conservation des enregistrements FSC (5 ans) -------------------
        #
        # Cet endpoint effacait physiquement lots_stock, stock_emplacements ET
        # mouvements_stock pour la reference. Sur un produit ayant porte un
        # claim FSC, cela detruit definitivement la chaine de controle : plus
        # de lot, plus de mouvement, plus rien a opposer a un auditeur -- et
        # l'action etait accessible en un clic a tout utilisateur ayant le
        # droit d'ecriture stock.
        #
        # La CoC impose de conserver ces enregistrements 5 ans. On refuse donc
        # la suppression des qu'un enregistrement FSC existe, plutot que de
        # supprimer « au mieux ». Un produit qu'on ne peut plus supprimer se
        # contourne (renommer, desactiver) ; un historique detruit, non.
        fsc_lots = conn.execute(
            "SELECT COUNT(*) AS n FROM lots_stock WHERE produit_id=? AND COALESCE(fsc,0)=1",
            (produit_id,),
        ).fetchone()["n"]
        fsc_mvts = conn.execute(
            "SELECT COUNT(*) AS n FROM mouvements_stock WHERE produit_id=? AND COALESCE(fsc,0)=1",
            (produit_id,),
        ).fetchone()["n"]
        if fsc_lots or fsc_mvts:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Suppression impossible : {ref_audit} porte des enregistrements FSC "
                    f"({fsc_lots} lot(s), {fsc_mvts} mouvement(s)). La chaine de controle "
                    f"doit etre conservee 5 ans. Mettez la reference hors service plutot "
                    f"que de la supprimer."
                ),
            )

        # Meme sans FSC, un historique de mouvements reste une trace comptable
        # et operationnelle. On avertit explicitement plutot que de l'effacer
        # en silence : le front peut confirmer via ?force=1 sur ce 409.
        nb_mvts = conn.execute(
            "SELECT COUNT(*) AS n FROM mouvements_stock WHERE produit_id=?", (produit_id,)
        ).fetchone()["n"]
        force = str(request.query_params.get("force", "")).strip().lower() in {"1", "true", "yes"}
        if nb_mvts and not force:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"{ref_audit} porte {nb_mvts} mouvement(s) de stock historiques. "
                    f"Confirmer la suppression effacera cet historique definitivement."
                ),
            )

        conn.execute("DELETE FROM lots_stock WHERE produit_id=?", (produit_id,))
        conn.execute("DELETE FROM stock_emplacements WHERE produit_id=?", (produit_id,))
        conn.execute("DELETE FROM mouvements_stock WHERE produit_id=?", (produit_id,))
        conn.execute("DELETE FROM produits WHERE id=?", (produit_id,))
        conn.commit()
    log_action(
        user=user,
        action="DELETE",
        module="stock",
        objet=f"Produit {ref_audit} supprime",
        detail={"mouvements_effaces": nb_mvts, "force": force},
        ip=request.client.host if request.client else None,
    )
    return {"success": True}


# ── Plan entrepôt (référentiel emplacements_plan) ─────────────────
@router.get("/api/stock/emplacements-plan")
def get_emplacements_plan(request: Request):
    """Liste des emplacements du plan (emplacements_plan). Lecture pour tous les rôles stock."""
    require_stock(request)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT code FROM emplacements_plan ORDER BY code"
        ).fetchall()
    return [r["code"] for r in rows]


class _EmplacementPlanAdd(BaseModel):
    code: str

@router.post("/api/stock/emplacements-plan")
def add_emplacement_plan(payload: _EmplacementPlanAdd, request: Request):
    """Ajoute un emplacement au plan. Réservé direction / administration / superadmin."""
    user = require_stock(request)
    if user.get("role") not in {"superadmin", "direction", "administration", "administration_ventes", "administration_technique"}:
        raise HTTPException(403, "Ajout d'emplacement réservé aux administrateurs.")
    code = payload.code.strip().upper()
    if not code:
        raise HTTPException(400, "Code emplacement vide.")
    if len(code) > 20:
        raise HTTPException(400, "Code trop long (20 caractères max).")
    now = _now_paris().isoformat()
    with get_db() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS emplacements_plan (
                code TEXT PRIMARY KEY NOT NULL,
                imported_at TEXT NOT NULL
            )"""
        )
        if conn.execute("SELECT 1 FROM emplacements_plan WHERE code=?", (code,)).fetchone():
            raise HTTPException(409, f"L'emplacement {code} existe déjà.")
        conn.execute(
            "INSERT INTO emplacements_plan (code, imported_at) VALUES (?, ?)", (code, now)
        )
        conn.commit()
    return {"code": code}


# ── Plan du site (référentiel plan_site_elements) ─────────────────
@router.get("/api/stock/plan-site")
def get_plan_site(request: Request):
    """Éléments dessinés du plan du site. Lecture pour tous les rôles stock."""
    require_stock(request)
    from app.services import plan_site as _plan_site
    with get_db() as conn:
        return {"elements": _plan_site.lister(conn)}


# ── Emplacements ──────────────────────────────────────────────────
@router.get("/api/stock/emplacements-list")
def list_emplacements(request: Request):
    """Retourne tous les emplacements connus : plan (référentiel) + stock réel."""
    require_stock(request)
    with get_db() as conn:
        plan = conn.execute(
            "SELECT code FROM emplacements_plan ORDER BY code"
        ).fetchall()
        reels = conn.execute(
            "SELECT DISTINCT emplacement FROM stock_emplacements ORDER BY emplacement"
        ).fetchall()
        # Emplacements des matières premières : comme pour les produits finis,
        # un code saisi une fois devient connu et se propose ensuite.
        try:
            reels_mp = conn.execute(
                "SELECT DISTINCT emplacement FROM mp_emplacements WHERE quantite > 0"
            ).fetchall()
        except sqlite3.Error:
            reels_mp = []
    codes_plan = {r["code"] for r in plan}
    # Seuls les codes de grille des matières se proposent partout : les noms du
    # terrain (« DROITE 3 », « NC KL ») ne sont pas des emplacements de produit
    # fini, et les y proposer menait droit à « Format invalide ».
    codes_reels = ({r["emplacement"] for r in reels}
                   | {r["emplacement"] for r in reels_mp
                      if re.match(r"^[A-Z][0-9]+$", r["emplacement"] or "")})
    zones_speciales = {STOCK_EMPLACEMENT_AU_SOL, STOCK_EMPLACEMENT_SORTIE_PROD}
    tous = sorted(codes_plan | codes_reels | zones_speciales)
    ordered = (
        [STOCK_EMPLACEMENT_AU_SOL, STOCK_EMPLACEMENT_SORTIE_PROD]
        + [c for c in tous if c not in zones_speciales]
    )
    return {
        "emplacements": ordered,
        "emplacement_au_sol": STOCK_EMPLACEMENT_AU_SOL,
        "emplacement_au_sol_label": STOCK_EMPLACEMENT_AU_SOL_LABEL,
        "emplacement_sortie_prod": STOCK_EMPLACEMENT_SORTIE_PROD,
        "emplacement_sortie_prod_label": STOCK_EMPLACEMENT_SORTIE_PROD_LABEL,
    }


@router.get("/api/stock/emplacements/{emplacement}")
def get_emplacement(emplacement: str, request: Request):
    require_stock(request)
    emplacement = emplacement.upper()
    now = _now_paris()
    with get_db() as conn:
        # GROUP BY (produit, segment FSC) et non plus (produit) seul : un même
        # produit peut être présent au même emplacement en certifié ET en non
        # certifié, et ces deux piles ne doivent jamais être additionnées en
        # une ligne — c'est précisément la fusion qui ferait perdre le claim.
        # Deux lignes en sortent, l'une marquée FSC, l'autre non.
        refs = conn.execute(
            """SELECT p.id, p.reference, p.designation, p.unite,
                      COALESCE(l.fsc,0) as fsc,
                      MAX(COALESCE(l.fsc_ecart,0)) as fsc_ecart,
                      SUM(l.quantite_restante) as quantite,
                      COUNT(*) as nb_lots,
                      MIN(CASE WHEN l.quantite_restante>0 THEN l.date_entree END) as date_fifo,
                      (SELECT l2.quantite_restante FROM lots_stock l2
                       WHERE l2.produit_id=l.produit_id AND l2.emplacement=?
                         AND l2.quantite_restante > 0
                         AND COALESCE(l2.fsc,0) = COALESCE(l.fsc,0)
                       ORDER BY l2.date_entree ASC, l2.id ASC LIMIT 1) as quantite_lot_fifo,
                      MAX(s.derniere_inventaire) as derniere_inventaire,
                      MAX(s.updated_at) as updated_at,
                      MAX(s.updated_by) as updated_by
               FROM lots_stock l
               JOIN produits p ON p.id=l.produit_id
               LEFT JOIN stock_emplacements s ON s.produit_id=l.produit_id AND s.emplacement=l.emplacement
               WHERE l.emplacement=? AND l.quantite_restante>0
               GROUP BY l.produit_id, COALESCE(l.fsc,0)
               ORDER BY p.reference, COALESCE(l.fsc,0) DESC""",
            (emplacement, emplacement),
        ).fetchall()

        mvts = conn.execute(
            f"""SELECT {_MVT_FIELDS}, p.reference, p.designation, p.unite,
                      COALESCE(NULLIF(TRIM(m.created_by_name),''), u.nom) AS created_by_nom
               FROM mouvements_stock m
               JOIN produits p ON p.id=m.produit_id
               {_STOCK_USER_JOIN}
               WHERE m.emplacement=? ORDER BY m.created_at DESC LIMIT 80""",
            (emplacement,),
        ).fetchall()

        # Dernière session d'inventaire complète (table inventaires_sessions)
        last_inv_row = conn.execute(
            """SELECT date_validation, operateur_nom, operateur_email,
                      nb_produits, nb_modifications
               FROM inventaires_sessions
               WHERE emplacement = ?
               ORDER BY date_validation DESC LIMIT 1""",
            (emplacement,),
        ).fetchone()

    last_inventaire = None
    inv_jours_depuis = None
    inv_couleur = "rouge"
    if last_inv_row and last_inv_row["date_validation"]:
        last_inventaire = dict(last_inv_row)
        try:
            d_iso = str(last_inv_row["date_validation"])[:19]
            inv_jours_depuis = (now - datetime.fromisoformat(d_iso)).days
            inv_couleur = _inv_v2_couleur(inv_jours_depuis)
        except Exception:
            inv_jours_depuis = None
            inv_couleur = "rouge"

    refs_data = []
    for r in refs:
        d = dict(r)
        try:
            delta = (now - datetime.fromisoformat(d["date_fifo"][:19])).days if d["date_fifo"] else None
            d["jours_stock"] = delta
        except Exception:
            d["jours_stock"] = None
        if d["derniere_inventaire"]:
            try:
                inv = str(d["derniere_inventaire"]).replace("Z", "")[:19]
                d["alerte_inventaire"] = (
                    now - datetime.fromisoformat(inv)
                ).days > INVENTAIRE_ALERTE_JOURS
            except Exception:
                d["alerte_inventaire"] = True
        else:
            d["alerte_inventaire"] = True
        refs_data.append(d)

    if emplacement == STOCK_EMPLACEMENT_AU_SOL:
        label = STOCK_EMPLACEMENT_AU_SOL_LABEL
    elif emplacement == STOCK_EMPLACEMENT_SORTIE_PROD:
        label = STOCK_EMPLACEMENT_SORTIE_PROD_LABEL
    else:
        label = emplacement
    return {
        "emplacement": emplacement,
        "label": label,
        "est_au_sol": emplacement == STOCK_EMPLACEMENT_AU_SOL,
        "est_sortie_prod": emplacement == STOCK_EMPLACEMENT_SORTIE_PROD,
        "refs": refs_data,
        "total_unites": sum(r["quantite"] for r in refs),
        # nb_refs compte les LIGNES, pas les produits distincts : un produit
        # présent en FSC et en non-FSC en génère deux. C'est ce que l'écran
        # affiche, donc c'est ce qu'on annonce.
        "nb_refs": len(refs),
        "nb_produits": len({r["id"] for r in refs}),
        "total_fsc": sum(r["quantite"] for r in refs if int(r["fsc"] or 0) == 1),
        "total_non_fsc": sum(r["quantite"] for r in refs if int(r["fsc"] or 0) != 1),
        "mouvements": [dict(r) for r in mvts],
        "last_inventaire": last_inventaire,
        "inv_jours_depuis": inv_jours_depuis,
        "inv_couleur": inv_couleur,
    }


@router.get("/api/stock/a-expedier")
def stock_a_expedier(request: Request):
    """Produits finis en zone Au sol - à expédier — stock à expédier prochainement."""
    require_stock(request)
    empl = STOCK_EMPLACEMENT_AU_SOL
    with get_db() as conn:
        refs = conn.execute(
            """SELECT p.id, p.reference, p.designation, p.unite,
                      COALESCE(l.fsc,0) as fsc,
                      MAX(COALESCE(l.fsc_ecart,0)) as fsc_ecart,
                      SUM(l.quantite_restante) as quantite,
                      COUNT(*) as nb_lots,
                      MIN(CASE WHEN l.quantite_restante>0 THEN l.date_entree END) as date_fifo
               FROM lots_stock l
               JOIN produits p ON p.id=l.produit_id
               WHERE l.emplacement=? AND l.quantite_restante>0
               GROUP BY p.id, COALESCE(l.fsc,0)
               ORDER BY p.reference, COALESCE(l.fsc,0) DESC""",
            (empl,),
        ).fetchall()
    refs_data = [dict(r) for r in refs]
    total = sum(float(r["quantite"] or 0) for r in refs_data)
    return {
        "emplacement": empl,
        "label": STOCK_EMPLACEMENT_AU_SOL_LABEL,
        "refs": refs_data,
        "total_unites": total,
        "nb_refs": len(refs_data),
        "total_fsc": sum(float(r["quantite"] or 0) for r in refs_data if int(r["fsc"] or 0) == 1),
        "total_non_fsc": sum(float(r["quantite"] or 0) for r in refs_data if int(r["fsc"] or 0) != 1),
    }


@router.get("/api/stock/sortie-prod")
def stock_sortie_prod(request: Request):
    """Produits en zone En attente - sortie de prod (Z1) — stock fraîchement sorti de production.
    Inclut la date de dernière entrée et le nom de l'opérateur qui l'a posée (pour la vue Production)."""
    require_stock(request)
    empl = STOCK_EMPLACEMENT_SORTIE_PROD
    with get_db() as conn:
        refs = conn.execute(
            """SELECT p.id, p.reference, p.designation, p.unite,
                      COALESCE(l.fsc,0) as fsc,
                      MAX(COALESCE(l.fsc_ecart,0)) as fsc_ecart,
                      SUM(l.quantite_restante) as quantite,
                      COUNT(*) as nb_lots,
                      MIN(CASE WHEN l.quantite_restante>0 THEN l.date_entree END) as date_fifo,
                      MAX(CASE WHEN l.quantite_restante>0 THEN l.date_entree END) as derniere_entree,
                      (SELECT COALESCE(NULLIF(TRIM(u.nom),''), l2.created_by)
                         FROM lots_stock l2
                         LEFT JOIN users u ON LOWER(TRIM(COALESCE(u.email,''))) =
                                              LOWER(TRIM(COALESCE(l2.created_by,'')))
                         WHERE l2.produit_id = p.id AND l2.emplacement = ?
                           AND l2.quantite_restante > 0
                           AND COALESCE(l2.fsc,0) = COALESCE(l.fsc,0)
                         ORDER BY l2.date_entree DESC LIMIT 1) as dernier_operateur,
                      (SELECT l3.no_dossier FROM lots_stock l3
                         WHERE l3.produit_id = p.id AND l3.emplacement = ?
                           AND l3.quantite_restante > 0
                           AND COALESCE(l3.fsc,0) = COALESCE(l.fsc,0)
                           AND TRIM(COALESCE(l3.no_dossier,'')) <> ''
                         ORDER BY l3.date_entree DESC LIMIT 1) as no_dossier
               FROM lots_stock l
               JOIN produits p ON p.id=l.produit_id
               WHERE l.emplacement=? AND l.quantite_restante>0
               GROUP BY p.id, COALESCE(l.fsc,0)
               ORDER BY MAX(l.date_entree) DESC, p.reference, COALESCE(l.fsc,0) DESC""",
            (empl, empl, empl),
        ).fetchall()
    refs_data = [dict(r) for r in refs]
    total = sum(float(r["quantite"] or 0) for r in refs_data)
    return {
        "emplacement": empl,
        "label": STOCK_EMPLACEMENT_SORTIE_PROD_LABEL,
        "refs": refs_data,
        "total_unites": total,
        "nb_refs": len(refs_data),
        "total_fsc": sum(float(r["quantite"] or 0) for r in refs_data if int(r["fsc"] or 0) == 1),
        "total_non_fsc": sum(float(r["quantite"] or 0) for r in refs_data if int(r["fsc"] or 0) != 1),
    }


def _resolve_created_by_name(conn: sqlite3.Connection, user: dict) -> Optional[str]:
    created_by_name = (user.get("nom") or "").strip() or None
    if created_by_name:
        return created_by_name
    try:
        if user.get("id") is not None:
            r = conn.execute(
                "SELECT nom FROM users WHERE id=? LIMIT 1", (int(user["id"]),)
            ).fetchone()
        else:
            r = conn.execute(
                "SELECT nom FROM users WHERE LOWER(TRIM(COALESCE(email,'')))=? LIMIT 1",
                (str(user.get("email") or "").strip().lower(),),
            ).fetchone()
        return (str(r["nom"] or "").strip() if r else "") or None
    except Exception:
        return None


def _apply_stock_mouvement(
    conn: sqlite3.Connection,
    user: dict,
    produit_id: int,
    emplacement: str,
    type_mvt: str,
    quantite: float,
    note: str,
    date_entree: Optional[str] = None,
    no_dossier: Optional[str] = None,
    quantite_fsc: Optional[float] = None,
    quantite_non_fsc: Optional[float] = None,
    fsc: Optional[int] = None,
    fsc_ecart_confirme: bool = False,
    fsc_ecart_note: Optional[str] = None,
    expe_depart_id: Optional[int] = None,
) -> tuple[dict, str, str]:
    """Applique un mouvement PF (entree / sortie / inventaire) sur la base existante.

    `quantite_fsc` / `quantite_non_fsc` ne concernent que l'inventaire d'un
    emplacement mixte : l'opérateur compte les deux piles séparément. Voir la
    branche `inventaire` pour les trois cas gérés.
    """
    now = _now_paris().isoformat()
    date_entree = date_entree or _now_paris().strftime("%Y-%m-%d")
    created_by_name = _resolve_created_by_name(conn, user)

    p = conn.execute(
        "SELECT id, reference FROM produits WHERE id=?", (produit_id,)
    ).fetchone()
    if not p:
        raise HTTPException(404, "Produit non trouvé")
    ref_audit = p["reference"] or ""
    if type_mvt == "entree":
        audit_action = "CREATE"
    elif type_mvt == "sortie":
        audit_action = "DELETE"
    else:
        audit_action = "UPDATE"

    ex = conn.execute(
        "SELECT quantite FROM stock_emplacements WHERE produit_id=? AND emplacement=?",
        (produit_id, emplacement),
    ).fetchone()
    qte_avant = float(ex["quantite"]) if ex else 0.0

    # Claim FSC du lot : hérité du dossier de fabrication, jamais saisi par
    # l'opérateur. L'entrée Z1 se fait déjà avec le dossier en main (le
    # sélecteur de dossier de la modale d'entrée), donc l'information est là
    # sans effort supplémentaire en atelier — et une donnée qu'on ne saisit
    # pas est une donnée qu'on n'oublie pas de saisir.
    lot_fsc = 1 if _dossier_est_fsc(conn, no_dossier) else 0
    lot_ecart = 1 if (lot_fsc and _dossier_fsc_ecart(conn, no_dossier)) else 0

    if type_mvt == "entree":
        cur_lot = conn.execute(
            """INSERT INTO lots_stock
               (produit_id,emplacement,quantite_initiale,quantite_restante,date_entree,note,created_by,created_at,fsc,no_dossier,fsc_ecart)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (produit_id, emplacement, quantite, quantite, date_entree, note, user["email"], now,
             lot_fsc, (no_dossier or "").strip() or None, lot_ecart),
        )
        lot_id_cree = cur_lot.lastrowid
        qte_apres = qte_avant + quantite
        if ex:
            conn.execute(
                """UPDATE stock_emplacements
                   SET quantite=?,updated_at=?,updated_by=?,derniere_inventaire=?,commentaire=?
                   WHERE produit_id=? AND emplacement=?""",
                (qte_apres, now, user["email"], now, note or None, produit_id, emplacement),
            )
        else:
            conn.execute(
                """INSERT INTO stock_emplacements
                   (produit_id,emplacement,quantite,updated_at,updated_by,derniere_inventaire,commentaire)
                   VALUES (?,?,?,?,?,?,?)""",
                (produit_id, emplacement, qte_apres, now, user["email"], now, note or None),
            )
        cur = conn.execute(
            """INSERT INTO mouvements_stock
               (produit_id,emplacement,type_mouvement,quantite,quantite_avant,quantite_apres,note,created_at,created_by,created_by_name,no_dossier,fsc,lot_id)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                produit_id,
                emplacement,
                "entree",
                quantite,
                qte_avant,
                qte_apres,
                note,
                now,
                user["email"],
                created_by_name,
                no_dossier,
                lot_fsc,
                lot_id_cree,
            ),
        )
        result = {
            "quantite_avant": qte_avant,
            "quantite_apres": qte_apres,
            "mouvement_id": cur.lastrowid,
            "lot_id": lot_id_cree,
            "fsc": lot_fsc,
            "fsc_ecart": lot_ecart,
        }

    elif type_mvt == "sortie":
        # `fsc=None` par défaut : une sortie de correction ou d'ajustement n'a
        # pas de claim commercial à protéger, on garde le FIFO global. Dès que
        # l'appelant précise le segment (sortie liée à une commande certifiée),
        # apply_fifo_sortie bascule en FIFO segmenté et applique la barrière.
        result = apply_fifo_sortie(
            conn, produit_id, emplacement, quantite, user["email"], created_by_name, note,
            no_dossier=no_dossier,
            fsc=fsc,
            fsc_ecart_confirme=fsc_ecart_confirme,
            fsc_ecart_note=fsc_ecart_note,
            expe_depart_id=expe_depart_id,
        )

    elif type_mvt == "inventaire":
        # ── Inventaire et segmentation FSC ───────────────────────────────
        # Le code d'origine remettait TOUS les lots de l'emplacement à zéro
        # puis en recréait UN seul. Appliqué tel quel après cette version, un
        # inventaire aurait effacé la séparation FSC / non-FSC à chaque
        # comptage — et, pire, aurait fait retomber à 0 le flag d'un
        # emplacement 100 % certifié. Trois cas désormais :
        #
        #   1. L'appelant fournit les deux quantités (emplacement mixte,
        #      l'opérateur compte séparément) → on recrée deux lots.
        #   2. Emplacement homogène → un lot, qui CONSERVE le flag existant.
        #   3. Emplacement mixte sans détail (inventaire de masse, script) →
        #      répartition au prorata de l'état connu, explicitement notée.
        #      Approximatif, assumé, et infiniment préférable à verser
        #      l'intégralité du comptage dans l'un des deux segments.
        seg_avant = _fsc_segment_dispo(conn, produit_id, emplacement)
        mixte = seg_avant["fsc"] > 0 and seg_avant["non_fsc"] > 0

        if quantite_fsc is not None or quantite_non_fsc is not None:
            q_fsc = float(quantite_fsc or 0)
            q_std = float(quantite_non_fsc or 0)
            note_split = ""
        elif mixte:
            ratio = seg_avant["fsc"] / seg_avant["total"] if seg_avant["total"] else 0.0
            q_fsc = round(quantite * ratio, 4)
            q_std = round(quantite - q_fsc, 4)
            note_split = " — répartition FSC/non-FSC au prorata de l'état précédent"
        else:
            # Homogène : tout le comptage garde le claim en place.
            tout_fsc = seg_avant["fsc"] > 0
            q_fsc = quantite if tout_fsc else 0.0
            q_std = 0.0 if tout_fsc else quantite
            note_split = ""

        quantite = q_fsc + q_std  # le total fait foi pour la vue agrégée

        # Dossier d'origine du lot le plus récent de chaque segment : sans ça,
        # un inventaire couperait le lien vers le dossier de fabrication et
        # romprait la chaîne du traceur sur tout le stock inventorié.
        def _dossier_segment(flag: int) -> Optional[str]:
            r = conn.execute(
                """SELECT no_dossier FROM lots_stock
                    WHERE produit_id=? AND emplacement=? AND COALESCE(fsc,0)=?
                      AND TRIM(COALESCE(no_dossier,'')) <> ''
                    ORDER BY date_entree DESC, id DESC LIMIT 1""",
                (produit_id, emplacement, flag),
            ).fetchone()
            return r["no_dossier"] if r else None

        dos_fsc = _dossier_segment(1)
        dos_std = _dossier_segment(0)

        conn.execute(
            "UPDATE lots_stock SET quantite_restante=0 WHERE produit_id=? AND emplacement=?",
            (produit_id, emplacement),
        )
        for qte_seg, flag_seg, dos_seg in ((q_fsc, 1, dos_fsc), (q_std, 0, dos_std)):
            if qte_seg <= 0:
                continue
            conn.execute(
                """INSERT INTO lots_stock
                   (produit_id,emplacement,quantite_initiale,quantite_restante,date_entree,note,created_by,created_at,fsc,no_dossier)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    produit_id,
                    emplacement,
                    qte_seg,
                    qte_seg,
                    date_entree,
                    f"Inventaire — {note}{note_split}",
                    user["email"],
                    now,
                    flag_seg,
                    dos_seg,
                ),
            )
        if ex:
            conn.execute(
                """UPDATE stock_emplacements
                   SET quantite=?,updated_at=?,updated_by=?,derniere_inventaire=?,commentaire=?
                   WHERE produit_id=? AND emplacement=?""",
                (quantite, now, user["email"], now, note or None, produit_id, emplacement),
            )
        else:
            conn.execute(
                """INSERT INTO stock_emplacements
                   (produit_id,emplacement,quantite,updated_at,updated_by,derniere_inventaire,commentaire)
                   VALUES (?,?,?,?,?,?,?)""",
                (produit_id, emplacement, quantite, now, user["email"], now, note or None),
            )
        cur = conn.execute(
            """INSERT INTO mouvements_stock
               (produit_id,emplacement,type_mouvement,quantite,quantite_avant,quantite_apres,note,created_at,created_by,created_by_name,no_dossier)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                produit_id,
                emplacement,
                "inventaire",
                quantite,
                qte_avant,
                quantite,
                note,
                now,
                user["email"],
                created_by_name,
                no_dossier,
            ),
        )
        result = {
            "quantite_avant": qte_avant,
            "quantite_apres": quantite,
            "mouvement_id": cur.lastrowid,
            "quantite_fsc": q_fsc,
            "quantite_non_fsc": q_std,
            "repartition_prorata": bool(note_split),
        }
    else:
        raise HTTPException(400, "Type de mouvement invalide.")

    return result, ref_audit, audit_action


# ── Mouvement de stock ────────────────────────────────────────────
def _parse_palettes_body(palettes_in) -> list[tuple[int, int]]:
    """Normalise la liste `palettes` d'un corps de requête : [{matiere_id, nombre}]."""
    out: list[tuple[int, int]] = []
    if not palettes_in:
        return out
    if not isinstance(palettes_in, list):
        raise HTTPException(400, "palettes doit etre une liste")
    for it in palettes_in:
        if not isinstance(it, dict):
            continue
        try:
            mid = int(it.get("matiere_id"))
            nb = int(it.get("nombre"))
        except (TypeError, ValueError):
            raise HTTPException(400, "palette : matiere_id et nombre numeriques requis") from None
        if nb <= 0:
            continue
        out.append((mid, nb))
    return out


def _check_palettes(conn, palettes_clean: list[tuple[int, int]]) -> None:
    """Refuse une référence inexistante ou qui n'est pas de catégorie palette."""
    if not palettes_clean:
        return
    ids = list({mid for mid, _ in palettes_clean})
    placeholders = ",".join("?" * len(ids))
    rows = conn.execute(
        f"SELECT id, categorie FROM matieres_premieres WHERE id IN ({placeholders})",
        ids,
    ).fetchall()
    found = {r["id"]: (r["categorie"] or "") for r in rows}
    for mid, _ in palettes_clean:
        if mid not in found:
            raise HTTPException(400, f"Reference palette inconnue (matiere_id={mid})")
        if (found[mid] or "").strip().lower() != "palette":
            raise HTTPException(
                400,
                f"Reference {mid} n'est pas une palette (categorie={found[mid]!r})",
            )


def _insert_palettes(conn, mouvement_id, palettes_clean: list[tuple[int, int]]) -> None:
    if not palettes_clean or not mouvement_id:
        return
    now = _now_paris().isoformat()
    conn.executemany(
        """INSERT INTO mouvement_palettes (mouvement_id, matiere_id, nombre, created_at)
           VALUES (?,?,?,?)""",
        [(mouvement_id, mid, nb, now) for mid, nb in palettes_clean],
    )


@router.post("/api/stock/mouvement")
async def mouvement_stock(request: Request):
    user = require_stock_write(request)
    body = await request.json()

    produit_id = body.get("produit_id")
    emplacement = (body.get("emplacement") or "").strip().upper()
    type_mvt = body.get("type_mouvement", "entree")
    quantite = float(body.get("quantite", 0))
    note = (body.get("note") or "").strip()
    date_entree = (body.get("date_entree") or _now_paris().strftime("%Y-%m-%d"))
    no_dossier = (body.get("no_dossier") or "").strip() or None
    palettes_in = body.get("palettes") or []

    # Inventaire d'un emplacement mixte : l'opérateur compte les deux piles.
    # Absents ⇒ comportement décrit dans _apply_stock_mouvement (conservation
    # du claim si l'emplacement est homogène, prorata sinon).
    def _opt_qte(key: str) -> Optional[float]:
        if key not in body or body.get(key) is None or body.get(key) == "":
            return None
        try:
            v = float(body.get(key))
        except (TypeError, ValueError):
            raise HTTPException(400, f"{key} doit être un nombre")
        if v < 0:
            raise HTTPException(400, f"{key} ne peut pas être négatif")
        return v

    quantite_fsc = _opt_qte("quantite_fsc")
    quantite_non_fsc = _opt_qte("quantite_non_fsc")

    # Sortie : segment demandé + confirmation éventuelle d'un écart FSC.
    # `fsc` absent = sortie sans claim à protéger (FIFO global historique).
    fsc_sortie = body.get("fsc")
    if fsc_sortie is not None and str(fsc_sortie).strip() != "":
        try:
            fsc_sortie = 1 if int(fsc_sortie) else 0
        except (TypeError, ValueError):
            raise HTTPException(400, "fsc doit valoir 0 ou 1")
    else:
        fsc_sortie = None
    fsc_ecart_confirme = bool(body.get("fsc_ecart_confirme"))
    fsc_ecart_note = (body.get("fsc_ecart_note") or "").strip() or None

    if not produit_id or not emplacement:
        raise HTTPException(400, "produit_id et emplacement obligatoires")
    if not _is_valid_emplacement(emplacement):
        raise HTTPException(400, f"Format emplacement invalide : {emplacement}")
    if (quantite_fsc is not None or quantite_non_fsc is not None):
        if type_mvt != "inventaire":
            raise HTTPException(
                400,
                "quantite_fsc / quantite_non_fsc ne s'appliquent qu'à un inventaire.",
            )
        # Le total prime : on le recalcule plutôt que de faire confiance à un
        # champ `quantite` que le front pourrait ne pas avoir resynchronisé.
        quantite = (quantite_fsc or 0) + (quantite_non_fsc or 0)
    if quantite <= 0:
        raise HTTPException(400, "Quantité doit être positive")

    # Validation palettes : liste d'objets {matiere_id:int, nombre:int>0}.
    palettes_clean = _parse_palettes_body(palettes_in)

    with get_db() as conn:
        _check_palettes(conn, palettes_clean)

        result, ref_audit, audit_action = _apply_stock_mouvement(
            conn,
            user,
            int(produit_id),
            emplacement,
            type_mvt,
            quantite,
            note,
            date_entree,
            no_dossier=no_dossier,
            quantite_fsc=quantite_fsc,
            quantite_non_fsc=quantite_non_fsc,
            fsc=fsc_sortie,
            fsc_ecart_confirme=fsc_ecart_confirme,
            fsc_ecart_note=fsc_ecart_note,
            expe_depart_id=_validate_expe_depart_id(conn, body.get("expe_depart_id")),
        )

        # Insertion des palettes (meme transaction)
        _insert_palettes(conn, result.get("mouvement_id"), palettes_clean)
        conn.commit()

    log_action(
        user=user,
        action=audit_action,
        module="stock",
        objet=f"{type_mvt} · {ref_audit} · {emplacement} · {quantite}"
              + (f" · dossier {no_dossier}" if no_dossier else "")
              + (f" · {sum(n for _, n in palettes_clean)} palette(s)" if palettes_clean else ""),
        detail={
            "type_mouvement": type_mvt,
            "quantite": quantite,
            "no_dossier": no_dossier,
            "palettes": [{"matiere_id": m, "nombre": n} for m, n in palettes_clean],
        },
        ip=request.client.host if request.client else None,
    )
    return {"success": True, **result}


@router.post("/api/stock/sortir-lot")
async def api_sortir_lot(request: Request):
    """Sortie du lot FIFO le plus ancien (produit + emplacement)."""
    user = require_stock_write(request)
    body = await request.json()
    produit_id = body.get("produit_id")
    emplacement = (body.get("emplacement") or "").strip().upper()
    note = (body.get("note") or "").strip()
    fsc_seg = body.get("fsc")
    if fsc_seg is not None and str(fsc_seg).strip() != "":
        try:
            fsc_seg = 1 if int(fsc_seg) else 0
        except (TypeError, ValueError):
            raise HTTPException(400, "fsc doit valoir 0 ou 1")
    else:
        fsc_seg = None

    if not produit_id or not emplacement:
        raise HTTPException(400, "produit_id et emplacement obligatoires")
    if not _is_valid_emplacement(emplacement):
        raise HTTPException(400, f"Format emplacement invalide : {emplacement}")

    with get_db() as conn:
        created_by_name = _resolve_created_by_name(conn, user)
        p = conn.execute(
            "SELECT id, reference FROM produits WHERE id=?", (produit_id,)
        ).fetchone()
        if not p:
            raise HTTPException(404, "Produit non trouvé")
        ref_audit = p["reference"] or ""

        result = sortir_lot_fifo(
            conn, int(produit_id), emplacement, user["email"], created_by_name, note,
            fsc=fsc_seg,
            expe_depart_id=_validate_expe_depart_id(conn, body.get("expe_depart_id")),
        )
        conn.commit()

    log_action(
        user=user,
        action="UPDATE",
        module="stock",
        objet=f"Sortie lot FIFO · {ref_audit} · {emplacement} · {result['quantite_sortie']}"
              + (" · FSC" if result.get("fsc") else ""),
        detail={"emplacement": emplacement, "quantite": result["quantite_sortie"],
                "fsc": result.get("fsc")},
        ip=request.client.host if request.client else None,
    )
    return {"success": True, **result}


@router.post("/api/stock/deplacer-lot")
async def api_deplacer_lot(request: Request):
    """Déplace le lot FIFO le plus ancien d'un emplacement vers un autre."""
    user = require_stock_write(request)
    body = await request.json()
    produit_id = body.get("produit_id")
    emplacement_source = (body.get("emplacement_source") or "").strip().upper()
    emplacement_destination = (body.get("emplacement_destination") or "").strip().upper()
    # Segment à déplacer : 1 = FSC, 0 = non FSC, absent = le plus ancien tous
    # segments confondus (comportement historique, conservé pour les
    # emplacements homogènes où la question ne se pose pas).
    fsc_seg = body.get("fsc")
    if fsc_seg is not None and str(fsc_seg).strip() != "":
        try:
            fsc_seg = 1 if int(fsc_seg) else 0
        except (TypeError, ValueError):
            raise HTTPException(400, "fsc doit valoir 0 ou 1")
    else:
        fsc_seg = None

    if not produit_id or not emplacement_source or not emplacement_destination:
        raise HTTPException(400, "produit_id, emplacement_source et emplacement_destination obligatoires")
    if not _is_valid_emplacement(emplacement_source):
        raise HTTPException(400, f"Format emplacement source invalide : {emplacement_source}")
    if not _is_valid_emplacement(emplacement_destination):
        raise HTTPException(400, f"Format emplacement destination invalide : {emplacement_destination}")
    if emplacement_source == emplacement_destination:
        raise HTTPException(400, "Les emplacements source et destination doivent être différents")

    with get_db() as conn:
        created_by_name = _resolve_created_by_name(conn, user)
        p = conn.execute(
            "SELECT id, reference FROM produits WHERE id=?", (produit_id,)
        ).fetchone()
        if not p:
            raise HTTPException(404, "Produit non trouvé")
        ref_audit = p["reference"] or ""

        result = deplacer_lot_fifo(
            conn, int(produit_id), emplacement_source, emplacement_destination,
            user["email"], created_by_name, fsc=fsc_seg,
        )
        conn.commit()

    log_action(
        user=user,
        action="UPDATE",
        module="stock",
        objet=f"Déplacement lot · {ref_audit} · {emplacement_source} → {emplacement_destination} · {result['quantite_deplacee']}"
              + (" · FSC" if result.get("fsc") else ""),
        detail={
            "emplacement_source": emplacement_source,
            "emplacement_destination": emplacement_destination,
            "quantite": result["quantite_deplacee"],
            "fsc": result.get("fsc"),
            "no_dossier": result.get("no_dossier"),
        },
        ip=request.client.host if request.client else None,
    )
    return {"success": True, **result}


# ── Inventaire en chaîne ──────────────────────────────────────────
@router.get("/api/stock/inventaire/priorites")
def inventaire_priorites(request: Request):
    """Toutes les lignes en stock (quantite > 0), tri : jamais / le plus ancien inventaire d'abord."""
    require_stock(request)
    with get_db() as conn:
        rows = conn.execute(
            """SELECT p.id AS produit_id, p.reference, p.designation, p.unite,
                      s.emplacement, s.quantite, s.derniere_inventaire,
                      CASE
                        WHEN s.derniere_inventaire IS NULL
                          OR TRIM(COALESCE(s.derniere_inventaire, '')) = ''
                          THEN 999999
                        ELSE CAST(
                          julianday('now') - julianday(SUBSTR(s.derniere_inventaire, 1, 10))
                          AS INTEGER
                        )
                      END AS jours_depuis_inv
               FROM stock_emplacements s
               JOIN produits p ON p.id = s.produit_id
               WHERE s.quantite > 0
               ORDER BY jours_depuis_inv DESC, s.quantite DESC, p.reference, s.emplacement"""
        ).fetchall()
    return [dict(r) for r in rows]


@router.get("/api/stock/inventaire/produits-a-inventorier")
def produits_a_inventorier(request: Request, jours: int = 180):
    """Produits avec emplacements non inventoriés depuis > jours."""
    require_stock(request)
    limite = (_now_paris() - timedelta(days=jours)).isoformat()
    with get_db() as conn:
        rows = conn.execute(
            """SELECT p.id, p.reference, p.designation, p.unite,
                      s.emplacement, s.quantite, s.derniere_inventaire,
                      COALESCE(CAST(julianday('now') - julianday(s.derniere_inventaire) AS INTEGER), 9999) as jours_depuis
               FROM stock_emplacements s
               JOIN produits p ON p.id=s.produit_id
               WHERE s.quantite > 0
                 AND (s.derniere_inventaire IS NULL OR s.derniere_inventaire < ?)
               ORDER BY jours_depuis DESC, p.reference""",
            (limite,),
        ).fetchall()
    return [dict(r) for r in rows]


# ── Inventaire v2 (par emplacement) ──────────────────────────────
# Seuils en jours depuis le dernier inventaire complet d'un emplacement.
INV_V2_SEUIL_VERT = 15   # < 15 jours = vert
INV_V2_SEUIL_JAUNE = 30  # 15-30 jours = jaune
INV_V2_SEUIL_ORANGE = 60 # 30-60 jours = orange, > 60 ou jamais = rouge


def _inv_v2_couleur(jours: Optional[int]) -> str:
    if jours is None:
        return "rouge"
    if jours < INV_V2_SEUIL_VERT:
        return "vert"
    if jours < INV_V2_SEUIL_JAUNE:
        return "jaune"
    if jours < INV_V2_SEUIL_ORANGE:
        return "orange"
    return "rouge"


def _inv_v2_empl_label(empl: str) -> str:
    if empl == STOCK_EMPLACEMENT_AU_SOL:
        return STOCK_EMPLACEMENT_AU_SOL_LABEL
    if empl == STOCK_EMPLACEMENT_SORTIE_PROD:
        return STOCK_EMPLACEMENT_SORTIE_PROD_LABEL
    return empl


# ── Export d'inventaire (PF et MP) ─────────────────────────────────────
#
# Une feuille de comptage autant qu'un état : chaque ligne porte le stock
# théorique, une colonne « Quantité comptée » laissée vide et l'écart, calculé
# par Excel dès qu'on saisit le compté. Rien n'est réimporté : la saisie de
# l'inventaire reste celle de MyStock, qui trace l'opérateur et le motif.

def _inv_date(v):
    """Date ISO de la base -> datetime Excel, ou None."""
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).split(".")[0][:19])
    except (TypeError, ValueError):
        return None


def _inv_export_xlsx(titre: str, headers: list, lignes: list, largeurs: list,
                     col_theorique: int, nom_fichier: str,
                     formats: Optional[dict] = None):
    """Classeur d'une feuille. `lignes` n'inclut pas les deux dernières colonnes
    (compté, écart) : elles sont ajoutées ici, l'écart par formule."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError as e:
        raise HTTPException(500, f"openpyxl indisponible : {e}") from None
    formats = formats or {}
    wb = Workbook()
    ws = wb.active
    ws.title = titre[:31]
    entetes = list(headers) + ["Quantité comptée", "Écart"]
    ws.append(entetes)
    head_fill = PatternFill("solid", fgColor="1E293B")
    head_font = Font(bold=True, color="FFFFFF")
    for i in range(1, len(entetes) + 1):
        c = ws.cell(row=1, column=i)
        c.fill = head_fill
        c.font = head_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    n = len(headers)
    lt = get_column_letter(col_theorique)
    lc = get_column_letter(n + 1)
    saisie_fill = PatternFill("solid", fgColor="FEF9C3")
    for ligne in lignes:
        ws.append(list(ligne) + [None, None])
        r = ws.max_row
        ws.cell(row=r, column=n + 1).fill = saisie_fill
        ws.cell(row=r, column=n + 2).value = f'=IF({lc}{r}="","",{lc}{r}-{lt}{r})'
        for col, fmt in formats.items():
            ws.cell(row=r, column=col).number_format = fmt
    for i, w in enumerate(list(largeurs) + [16, 12], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nom_fichier}"'},
    )


@router.get("/api/stock/inventaire-v2/export")
def inventaire_v2_export(request: Request, par: str = "emplacement"):
    """Export de l'inventaire produits finis.

    `par=emplacement` : une ligne par (emplacement, référence).
    `par=reference`   : une ligne par référence, emplacements détaillés.
    Le stock est celui des lots FIFO, comme l'écran d'inventaire.
    """
    require_stock(request)
    par = (par or "").strip().lower()
    if par not in ("emplacement", "reference"):
        raise HTTPException(400, "Paramètre par : emplacement ou reference.")
    with get_db() as conn:
        rows = conn.execute(
            """SELECT l.emplacement, p.id AS produit_id, p.reference, p.designation, p.unite,
                      SUM(l.quantite_restante) AS quantite,
                      COUNT(*) AS nb_lots,
                      MIN(l.date_entree) AS date_fifo
                 FROM lots_stock l
                 JOIN produits p ON p.id = l.produit_id
                WHERE l.quantite_restante > 0
                GROUP BY l.emplacement, p.id
                ORDER BY l.emplacement, p.reference COLLATE NOCASE"""
        ).fetchall()
        try:
            derniers = {
                r["emplacement"]: r
                for r in conn.execute(
                    """SELECT s.emplacement, s.date_validation, s.operateur_nom
                         FROM inventaires_sessions s
                         JOIN (SELECT emplacement, MAX(date_validation) AS d
                                 FROM inventaires_sessions GROUP BY emplacement) m
                           ON m.emplacement = s.emplacement AND m.d = s.date_validation"""
                ).fetchall()
            }
        except sqlite3.Error:
            derniers = {}
    date_str = _now_paris().strftime("%Y-%m-%d")
    fmt_date = "dd/mm/yyyy"
    fmt_dt = "dd/mm/yyyy hh:mm"

    if par == "emplacement":
        lignes = []
        for r in rows:
            inv = derniers.get(r["emplacement"])
            zone = _inv_v2_empl_label(r["emplacement"])
            lignes.append([
                r["emplacement"],
                zone if zone != r["emplacement"] else "",
                r["reference"] or "",
                r["designation"] or "",
                round(float(r["quantite"] or 0), 3),
                r["unite"] or "",
                int(r["nb_lots"] or 0),
                _inv_date(r["date_fifo"]),
                _inv_date(inv["date_validation"]) if inv else "Jamais",
                (inv["operateur_nom"] or "") if inv else "",
            ])
        return _inv_export_xlsx(
            "Inventaire PF par emplacement",
            ["Emplacement", "Zone", "Référence", "Désignation", "Quantité", "Unité",
             "Nb lots", "Plus ancienne entrée", "Dernier inventaire", "Inventorié par"],
            lignes, [13, 22, 20, 40, 12, 12, 9, 16, 18, 20], 5,
            f"inventaire-pf-par-emplacement-{date_str}.xlsx",
            {8: fmt_date, 9: fmt_dt},
        )

    par_ref: dict[int, dict] = {}
    for r in rows:
        d = par_ref.setdefault(int(r["produit_id"]), {
            "reference": r["reference"] or "", "designation": r["designation"] or "",
            "unite": r["unite"] or "", "quantite": 0.0, "empl": [], "fifo": None,
            "invs": [],
        })
        q = float(r["quantite"] or 0)
        d["quantite"] += q
        d["empl"].append(f"{r['emplacement']} : {q:g}")
        fifo = _inv_date(r["date_fifo"])
        if fifo and (d["fifo"] is None or fifo < d["fifo"]):
            d["fifo"] = fifo
        inv = derniers.get(r["emplacement"])
        d["invs"].append(_inv_date(inv["date_validation"]) if inv else None)
    lignes = []
    for d in sorted(par_ref.values(), key=lambda x: x["reference"].lower()):
        # Le plus ANCIEN inventaire parmi les emplacements de la référence :
        # c'est lui qui dit depuis quand une partie du stock n'a pas été comptée.
        plus_ancien = "Jamais" if None in d["invs"] else min(d["invs"])
        lignes.append([
            d["reference"], d["designation"],
            round(d["quantite"], 3), d["unite"],
            len(d["empl"]), " · ".join(d["empl"]),
            d["fifo"],
            plus_ancien,
        ])
    return _inv_export_xlsx(
        "Inventaire PF par référence",
        ["Référence", "Désignation", "Quantité totale", "Unité", "Nb emplacements",
         "Emplacements", "Plus ancienne entrée", "Inventaire le plus ancien"],
        lignes, [20, 40, 14, 12, 14, 40, 16, 18], 3,
        f"inventaire-pf-par-reference-{date_str}.xlsx",
        {7: fmt_date, 8: fmt_dt},
    )


@router.get("/api/stock/inventaire-v2/emplacements")
def inventaire_v2_emplacements(request: Request):
    """Liste des emplacements avec stock + jours depuis dernier inventaire complet.

    Triés du plus ancien (rouge / jamais) au plus récent (vert).
    """
    require_stock(request)
    now = _now_paris()
    with get_db() as conn:
        rows = conn.execute(
            """SELECT ep.code AS emplacement,
                      COUNT(DISTINCT l.produit_id) AS nb_refs,
                      COALESCE(SUM(l.quantite_restante), 0) AS total_qte
               FROM emplacements_plan ep
               LEFT JOIN lots_stock l
                 ON l.emplacement = ep.code AND l.quantite_restante > 0
               GROUP BY ep.code
               ORDER BY ep.code"""
        ).fetchall()
        # Dernier inventaire par emplacement
        last_invs = {
            r["emplacement"]: r
            for r in conn.execute(
                """SELECT s.emplacement, s.date_validation, s.operateur_nom, s.operateur_email
                   FROM inventaires_sessions s
                   JOIN (
                       SELECT emplacement, MAX(date_validation) AS d
                       FROM inventaires_sessions
                       GROUP BY emplacement
                   ) m ON m.emplacement=s.emplacement AND m.d=s.date_validation"""
            ).fetchall()
        }
    out = []
    for r in rows:
        empl = r["emplacement"]
        inv = last_invs.get(empl)
        jours = None
        d_iso = None
        op_nom = None
        if inv and inv["date_validation"]:
            d_iso = inv["date_validation"]
            try:
                jours = (now - datetime.fromisoformat(str(d_iso)[:19])).days
            except Exception:
                jours = None
            op_nom = inv["operateur_nom"]
        out.append({
            "emplacement": empl,
            "label": _inv_v2_empl_label(empl),
            "nb_refs": int(r["nb_refs"] or 0),
            "total_qte": float(r["total_qte"] or 0),
            "derniere_date": d_iso,
            "dernier_operateur": op_nom,
            "jours_depuis": jours,
            "couleur": _inv_v2_couleur(jours),
        })
    # Tri : jamais inventorié d'abord, puis plus anciens d'abord
    out.sort(key=lambda x: (
        0 if x["jours_depuis"] is None else 1,
        -(x["jours_depuis"] or 0),
        x["emplacement"],
    ))
    return out


@router.get("/api/stock/inventaire-v2/emplacement/{emplacement}")
def inventaire_v2_emplacement(emplacement: str, request: Request):
    """Détail d'un emplacement pour l'inventaire : produits + historique."""
    require_stock(request)
    emplacement = _normalize_emplacement(emplacement)
    if not emplacement:
        raise HTTPException(400, "Code emplacement vide.")
    with get_db() as conn:
        # Valider : soit dans le plan, soit dans le stock réel, soit zone spéciale
        in_plan = conn.execute(
            "SELECT 1 FROM emplacements_plan WHERE code=? LIMIT 1", (emplacement,)
        ).fetchone()
        in_stock = conn.execute(
            "SELECT 1 FROM lots_stock WHERE emplacement=? AND quantite_restante>0 LIMIT 1", (emplacement,)
        ).fetchone()
        if not in_plan and not in_stock and not _is_valid_emplacement(emplacement):
            raise HTTPException(404, f"Emplacement inconnu : {emplacement}")
    with get_db() as conn:
        refs = conn.execute(
            """SELECT p.id AS produit_id, p.reference, p.designation, p.unite,
                      SUM(l.quantite_restante) AS quantite,
                      COUNT(*) AS nb_lots,
                      GROUP_CONCAT(l.id) AS lot_ids,
                      MIN(CASE WHEN l.quantite_restante>0 THEN l.date_entree END) AS date_fifo
               FROM lots_stock l
               JOIN produits p ON p.id = l.produit_id
               WHERE l.emplacement = ? AND l.quantite_restante > 0
               GROUP BY p.id
               ORDER BY p.reference""",
            (emplacement,),
        ).fetchall()

        # Lots détaillés par produit (pour affichage référence / lots)
        refs_data = []
        for r in refs:
            d = dict(r)
            lots = conn.execute(
                """SELECT id, quantite_restante, date_entree
                   FROM lots_stock
                   WHERE produit_id=? AND emplacement=? AND quantite_restante > 0
                   ORDER BY date_entree ASC""",
                (d["produit_id"], emplacement),
            ).fetchall()
            d["lots"] = [dict(l) for l in lots]
            refs_data.append(d)

        history = conn.execute(
            """SELECT id, operateur_nom, operateur_email, date_validation,
                      nb_produits, nb_modifications, commentaires_json
               FROM inventaires_sessions
               WHERE emplacement = ?
               ORDER BY date_validation DESC
               LIMIT 100""",
            (emplacement,),
        ).fetchall()

    history_list = []
    for h in history:
        d = dict(h)
        try:
            d["commentaires"] = json.loads(d.pop("commentaires_json") or "[]")
            if not isinstance(d["commentaires"], list):
                d["commentaires"] = []
        except Exception:
            d["commentaires"] = []
        history_list.append(d)
    return {
        "emplacement": emplacement,
        "label": _inv_v2_empl_label(emplacement),
        "refs": refs_data,
        "nb_refs": len(refs_data),
        "total_qte": sum(float(r["quantite"] or 0) for r in refs_data),
        "history": history_list,
        "last_inventaire": history_list[0] if history_list else None,
    }


@router.post("/api/stock/inventaire-v2/valider")
async def inventaire_v2_valider(request: Request):
    """Valide un inventaire complet d'un emplacement.

    Body :
      {
        emplacement: "A121",
        nb_produits: 4,
        modifications: [{produit_id: 12, qte_apres: 250}, ...]
      }

    - Applique chaque modification via un mouvement de stock 'inventaire'
    - Crée une ligne dans inventaires_sessions (avec snapshot des modifs)
    """
    user = require_stock_write(request)
    body = await request.json()
    emplacement = _normalize_emplacement(body.get("emplacement") or "")
    if not _is_valid_emplacement(emplacement):
        raise HTTPException(400, f"Format emplacement invalide : {emplacement}")

    try:
        nb_produits = int(body.get("nb_produits") or 0)
    except Exception:
        nb_produits = 0
    modifications = body.get("modifications") or []
    if not isinstance(modifications, list):
        raise HTTPException(400, "modifications doit être une liste")
    commentaires_in = body.get("commentaires") or []
    if not isinstance(commentaires_in, list):
        commentaires_in = []

    now = _now_paris().isoformat()
    modifs_applied: list[dict] = []
    with get_db() as conn:
        for mod in modifications:
            try:
                pid = int(mod.get("produit_id"))
                qte_apres = float(mod.get("qte_apres"))
            except Exception:
                continue
            if qte_apres < 0:
                qte_apres = 0.0

            pref_row = conn.execute(
                "SELECT reference FROM produits WHERE id=?", (pid,)
            ).fetchone()
            if not pref_row:
                continue
            ref_str = pref_row["reference"] or f"#{pid}"

            ex = conn.execute(
                "SELECT quantite FROM stock_emplacements WHERE produit_id=? AND emplacement=?",
                (pid, emplacement),
            ).fetchone()
            qte_avant = float(ex["quantite"]) if ex else 0.0
            if abs(qte_apres - qte_avant) < 1e-9:
                # Aucun écart : on ne crée pas de mouvement, mais on marque la ligne
                # comme inventoriée plus bas (update derniere_inventaire).
                continue
            try:
                _apply_stock_mouvement(
                    conn,
                    user,
                    pid,
                    emplacement,
                    "inventaire",
                    qte_apres,
                    "Inventaire emplacement",
                )
                modifs_applied.append({
                    "produit_id": pid,
                    "reference": ref_str,
                    "qte_avant": qte_avant,
                    "qte_apres": qte_apres,
                })
            except Exception:
                pass

        # Tag derniere_inventaire pour TOUS les produits actuellement
        # présents à cet emplacement (y compris ceux non modifiés mais validés).
        conn.execute(
            """UPDATE stock_emplacements
               SET derniere_inventaire=?, updated_at=?, updated_by=?
               WHERE emplacement=?""",
            (now, now, user.get("email"), emplacement),
        )

        # Normalise les commentaires (un seul par produit_id, vides ignorés)
        commentaires_clean: list[dict] = []
        seen_pids: set[int] = set()
        for c in commentaires_in:
            try:
                pid = int(c.get("produit_id"))
            except Exception:
                continue
            if pid in seen_pids:
                continue
            txt = (c.get("commentaire") or "").strip()
            if not txt:
                continue
            # Charge réf / désignation si non fournie
            ref_str = (c.get("reference") or "").strip()
            des_str = (c.get("designation") or "").strip()
            if not ref_str or not des_str:
                row = conn.execute(
                    "SELECT reference, designation FROM produits WHERE id=?", (pid,)
                ).fetchone()
                if row:
                    ref_str = ref_str or (row["reference"] or "")
                    des_str = des_str or (row["designation"] or "")
            commentaires_clean.append({
                "produit_id": pid,
                "reference": ref_str,
                "designation": des_str,
                "commentaire": txt[:1000],
            })
            seen_pids.add(pid)

        operateur_nom = _resolve_created_by_name(conn, user) or (user.get("email") or "")
        conn.execute(
            """INSERT INTO inventaires_sessions
               (emplacement, operateur_email, operateur_nom, date_validation,
                nb_produits, nb_modifications, modifications_json, commentaires_json)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                emplacement,
                user.get("email"),
                operateur_nom,
                now,
                nb_produits,
                len(modifs_applied),
                json.dumps(modifs_applied, ensure_ascii=False),
                json.dumps(commentaires_clean, ensure_ascii=False),
            ),
        )
        conn.commit()

    log_action(
        user=user,
        action="UPDATE",
        module="stock",
        objet=f"Inventaire emplacement {emplacement}",
        detail={"nb_produits": nb_produits, "nb_modifs": len(modifs_applied)},
        ip=request.client.host if request.client else None,
    )
    return {
        "success": True,
        "nb_modifications": len(modifs_applied),
        "date_validation": now,
    }


# ── Historique unifié ─────────────────────────────────────────────
@router.get("/api/stock/historique-mouvements")
def historique_mouvements(
    request: Request,
    type_stock: str = "tout",
    categorie: Optional[str] = None,
    reference: Optional[str] = None,
    type_mouvement: Optional[str] = None,
    date_debut: Optional[str] = None,
    date_fin: Optional[str] = None,
    limit: int = 200,
    offset: int = 0,
    format: str = "json",
):
    require_stock(request)
    ts = (type_stock or "tout").strip().lower()
    if ts not in _HISTORIQUE_TYPE_STOCK:
        raise HTTPException(400, "type_stock invalide — valeurs : tout, mp, produits.")
    cat = (categorie or "").strip().lower() or None
    if cat and cat not in _MP_CATEGORIES:
        raise HTTPException(400, "Catégorie invalide.")
    tm = (type_mouvement or "").strip().lower() or None
    if tm and tm not in _HISTORIQUE_TYPES_MVT:
        raise HTTPException(400, "Type de mouvement invalide.")
    lim = max(1, min(int(limit), 500))
    off = max(0, int(offset))
    fmt = (format or "json").strip().lower()

    rows_out: list[dict] = []
    with get_db() as conn:
        if ts in ("tout", "mp"):
            where, params = _historique_where_clause(
                True, cat, reference, tm, date_debut, date_fin
            )
            mp_rows = conn.execute(
                _HISTORIQUE_SQL_MP.format(where=where), params
            ).fetchall()
            rows_out.extend(_historique_row_dict(r) for r in mp_rows)

        if ts in ("tout", "produits"):
            where, params = _historique_where_clause(
                False, None, reference, tm, date_debut, date_fin
            )
            pf_rows = conn.execute(
                _HISTORIQUE_SQL_PF.format(where=where), params
            ).fetchall()
            rows_out.extend(_historique_row_dict(r) for r in pf_rows)

    rows_out.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    rows_out = rows_out[off : off + lim]

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=";")
        writer.writerow([
            "Date",
            "Type stock",
            "Catégorie",
            "Référence",
            "Désignation",
            "Unité",
            "Mouvement",
            "Quantité",
            "Avant",
            "Après",
            "Ref BL",
            "Note",
            "Opérateur",
        ])
        for r in rows_out:
            writer.writerow([
                r.get("created_at") or "",
                _historique_type_stock_label(r.get("type_stock") or ""),
                r.get("categorie") or "",
                r.get("reference") or "",
                r.get("designation") or "",
                r.get("unite") or "",
                r.get("type_mouvement") or "",
                r.get("quantite") if r.get("quantite") is not None else "",
                r.get("quantite_avant") if r.get("quantite_avant") is not None else "",
                r.get("quantite_apres") if r.get("quantite_apres") is not None else "",
                r.get("ref_bl") or "",
                r.get("note") or "",
                r.get("created_by_name") or "",
            ])
        data = buf.getvalue().encode("utf-8-sig")
        fname = f"historique_stock_{_now_paris().strftime('%Y%m%d')}.csv"
        return StreamingResponse(
            io.BytesIO(data),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    if fmt != "json":
        raise HTTPException(400, "Format non supporté (json ou csv).")
    return rows_out


# ── Stats dashboard ───────────────────────────────────────────────
@router.get("/api/stock/dashboard")
def dashboard(request: Request):
    require_stock(request)
    now = _now_paris()
    limite_alerte = (now - timedelta(days=INVENTAIRE_ALERTE_JOURS)).isoformat()
    with get_db() as conn:
        stats = conn.execute(
            """SELECT
               COUNT(DISTINCT p.id) as nb_refs,
               COUNT(DISTINCT CASE WHEN s.quantite>0 THEN s.emplacement END) as nb_empl_occupes,
               COALESCE(SUM(s.quantite),0) as total_unites,
               COUNT(DISTINCT CASE WHEN (s.derniere_inventaire IS NULL OR s.derniere_inventaire < ?) AND s.quantite>0 THEN s.produit_id END) as nb_a_inventorier
               FROM produits p
               LEFT JOIN stock_emplacements s ON s.produit_id=p.id""",
            (limite_alerte,),
        ).fetchone()

        derniers_mvts = conn.execute(
            f"""SELECT {_MVT_FIELDS}, p.reference, p.designation, p.unite,
                      COALESCE(NULLIF(TRIM(m.created_by_name),''), u.nom) AS created_by_nom
               FROM mouvements_stock m
               JOIN produits p ON p.id=m.produit_id
               {_STOCK_USER_JOIN}
               ORDER BY m.created_at DESC LIMIT 15""",
        ).fetchall()

        top_refs = conn.execute(
            """SELECT p.id, p.reference, p.designation, p.unite,
                      COALESCE(SUM(l.quantite_restante),0) as stock_total
               FROM produits p
               LEFT JOIN lots_stock l ON l.produit_id=p.id AND l.quantite_restante>0
               GROUP BY p.id ORDER BY stock_total DESC LIMIT 8""",
        ).fetchall()

        alertes_mp = conn.execute(
            """
            SELECT mp.id, mp.categorie, mp.reference, mp.designation, mp.seuil_alerte,
                   mp.palettes_par_pile,
                   COALESCE(s.quantite, 0) AS quantite
            FROM matieres_premieres mp
            LEFT JOIN mp_stock s ON s.matiere_id = mp.id
            WHERE mp.actif = 1 AND mp.seuil_alerte > 0
              AND COALESCE(s.quantite, 0) <= mp.seuil_alerte
            ORDER BY mp.categorie, mp.reference
            """
        ).fetchall()

        derniers_mouvements_mp = conn.execute(
            """
            SELECT m.type_mouvement, m.quantite, m.quantite_apres, m.created_at,
                   m.created_by_name, mp.reference, mp.designation, mp.categorie
            FROM mp_mouvements m
            JOIN matieres_premieres mp ON mp.id = m.matiere_id
            ORDER BY m.created_at DESC
            LIMIT 5
            """
        ).fetchall()

        refs_a_expedier = conn.execute(
            """
            SELECT COUNT(DISTINCT l.produit_id) AS nb
            FROM lots_stock l
            WHERE l.emplacement = ? AND l.quantite_restante > 0
            """,
            (STOCK_EMPLACEMENT_AU_SOL,),
        ).fetchone()

        today_prefix = _now_paris().strftime("%Y-%m-%d")
        departs_jour = conn.execute(
            """
            SELECT COUNT(*) AS nb
            FROM expe_departs
            WHERE date_enlevement LIKE ?
            """,
            (today_prefix + "%",),
        ).fetchone()

    return {
        "stats": dict(stats),
        "derniers_mouvements": [dict(r) for r in derniers_mvts],
        "top_refs": [dict(r) for r in top_refs],
        "alertes_mp": [dict(r) for r in alertes_mp],
        "derniers_mouvements_mp": [dict(r) for r in derniers_mouvements_mp],
        "nb_mp_a_approvisionner": len(alertes_mp),
        "nb_refs_a_expedier": refs_a_expedier["nb"] if refs_a_expedier else 0,
        "nb_departs_aujourd_hui": departs_jour["nb"] if departs_jour else 0,
    }


# ─── Réception matière ─────────────────────────────────────────────────────────

_FSC_TYPE_CLAIM_VALUES = frozenset({
    "fsc_100",
    "fsc_mix_credit",
    "fsc_mix",
    "fsc_recycled",
    "non_fsc",
})


def _parse_fsc_type_claim(raw: Any, default: str = "non_fsc") -> str:
    t = (raw or default).strip() if raw is not None else default
    if t not in _FSC_TYPE_CLAIM_VALUES:
        raise HTTPException(
            status_code=400,
            detail="Type FSC invalide — valeurs : fsc_100, fsc_mix_credit, fsc_mix, fsc_recycled, non_fsc.",
        )
    return t


_FSC_CLAIM_SHORT = {
    "fsc_100":        "100",
    "fsc_mix_credit": "MIXC",
    "fsc_mix":        "MIX",
    "fsc_recycled":   "REC",
    "non_fsc":        "NFSC",
}


def _slug_fournisseur(nom: Optional[str]) -> str:
    """Slug court MAJUSCULE alphanum pour numéro de lot (5 chars max)."""
    if not nom:
        return "SANS"
    cleaned = re.sub(r"[^A-Za-z0-9]", "", nom).upper()
    return cleaned[:5] if cleaned else "SANS"


def _build_lot_numero(fournisseur: Optional[str], dt: datetime, fsc_type_claim: str) -> str:
    """Format : LOT-YYYYMMDD-HH-FOURN-FSC."""
    return "LOT-{d}-{h}-{f}-{c}".format(
        d=dt.strftime("%Y%m%d"),
        h=dt.strftime("%H"),
        f=_slug_fournisseur(fournisseur),
        c=_FSC_CLAIM_SHORT.get(fsc_type_claim, "NFSC"),
    )


@router.get("/api/stock/fournisseurs")
def list_fournisseurs_stock(request: Request):
    """Liste des fournisseurs FSC — réception matière, guide traça et sélecteurs stock.

    NOTE : cette route était déclarée DEUX fois (ici et plus bas
    `stock_list_fournisseurs`) ; FastAPI ne servait que la première, donc
    `has_fsc` n'arrivait jamais au front (badge FSC muet). Fusion des deux :
    on renvoie l'union des colonnes attendues par tous les appelants."""
    get_current_user(request)
    with get_db() as conn:
        rows = conn.execute(
            """SELECT id, nom, COALESCE(has_fsc, 1) AS has_fsc, licence, certificat,
                      traca_photo_url, traca_explication, traca_exemple_code
               FROM fournisseurs_fsc ORDER BY nom COLLATE NOCASE ASC"""
        ).fetchall()
    return [dict(r) for r in rows]



@router.get("/api/stock/matieres/laizees")
def list_matieres_laizees(request: Request, categorie: Optional[str] = None):
    """Liste des matieres laizees (frontal/glassine/complexe) avec leurs laizes.

    Utilisee par le formulaire de reception matiere pour peupler les selecteurs
    categorie/matiere/laize. Filtrable par categorie.
    """
    require_stock(request)
    cat = (categorie or "").strip().lower() or None
    if cat and cat not in _MP_CATEGORIES_LAIZEES:
        raise HTTPException(400, "Categorie non laizee.")
    with get_db() as conn:
        if cat:
            rows = conn.execute(
                """SELECT id, categorie, reference, designation, couleur
                   FROM matieres_premieres
                   WHERE actif = 1 AND categorie = ?
                   ORDER BY reference COLLATE NOCASE ASC""",
                (cat,),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT id, categorie, reference, designation, couleur
                   FROM matieres_premieres
                   WHERE actif = 1 AND categorie IN ('frontal','glassine','complexe')
                   ORDER BY categorie ASC, reference COLLATE NOCASE ASC"""
            ).fetchall()
        result = []
        for r in rows:
            laizes = conn.execute(
                """SELECT l.id, l.valeur_mm, l.label
                   FROM mp_matiere_laizes ml
                   JOIN mp_laizes l ON l.id = ml.laize_id
                   WHERE ml.matiere_id = ?
                   ORDER BY l.valeur_mm ASC""",
                (r["id"],),
            ).fetchall()
            result.append({
                "id": r["id"],
                "categorie": r["categorie"],
                "reference": r["reference"],
                "designation": r["designation"],
                "couleur": r["couleur"] if "couleur" in r.keys() and r["couleur"] else None,
                "laizes": [
                    {"id": l["id"], "valeur_mm": float(l["valeur_mm"]), "label": l["label"]}
                    for l in laizes
                ],
            })
    return {"matieres": result}


def _upsert_laize_valeur_mm(conn, valeur_mm: float) -> int:
    """Upsert dans mp_laizes global par valeur_mm. Retourne l'id de la laize."""
    if valeur_mm <= 0 or valeur_mm > 5000:
        raise HTTPException(400, "Valeur de laize invalide (0 < valeur_mm <= 5000).")
    # Arrondi au dixieme pour eviter les doublons 333.0 vs 333.00001
    v = round(float(valeur_mm), 2)
    existing = conn.execute(
        "SELECT id FROM mp_laizes WHERE ABS(valeur_mm - ?) < 0.05 LIMIT 1", (v,)
    ).fetchone()
    if existing:
        return int(existing["id"])
    # Format lisible : "333 mm" ou "333.5 mm"
    label = ("{:g} mm").format(v)
    cur = conn.execute(
        "INSERT INTO mp_laizes (valeur_mm, label, ordre, actif) VALUES (?, ?, 999, 1)",
        (v, label),
    )
    return int(cur.lastrowid)


def _ensure_matiere_laize_link(conn, matiere_id: int, laize_id: int) -> None:
    """Attache une laize a une matiere (idempotent)."""
    conn.execute(
        "INSERT OR IGNORE INTO mp_matiere_laizes (matiere_id, laize_id) VALUES (?, ?)",
        (matiere_id, laize_id),
    )


@router.get("/api/stock/receptions/registre")
def receptions_registre(request: Request, fournisseur_id: int = 0, limite: int = 60):
    """Les lignes du registre FSC qui attendent leur réception physique.

    Sous chaîne de contrôle, le magasin ne tape plus une allégation : il
    désigne la LIVRAISON qu'il est en train de réceptionner, et l'allégation
    vient avec. Le rattachement se fait alors par `lif_id`, qui est exact — un
    numéro de BL retapé se trompe, une ligne choisie dans une liste non.

    Les lignes déjà rattachées à une réception ne sont pas proposées : elles
    sont entrées. `verrou` à False dit à l'écran de garder son sélecteur
    d'avant, tant que la date d'entrée n'est pas renseignée.

    `declaration_manuelle` dit si l'utilisateur peut déclarer l'allégation
    d'après les documents quand aucune ligne ne la porte (voir
    `_declaration_manuelle_fsc`). Le serveur refait le contrôle à l'envoi.
    """
    user = require_stock(request)
    with get_db() as conn:
        depuis = _registre.date_entree(conn)
        verrou = bool(depuis) and _now_paris().date().isoformat() >= depuis
        if not verrou:
            return {"verrou": False, "depuis": depuis, "lignes": []}
        where = ["r.reception_id IS NULL"]
        params: list = []
        if fournisseur_id:
            where.append("r.fournisseur_id = ?")
            params.append(int(fournisseur_id))
        try:
            rows = conn.execute(
                """SELECT r.id, r.lif_id, r.num_bl, r.date_reception, r.designation,
                          r.libelle_matiere, r.code_matiere, r.laize_mm, r.quantite_ml,
                          r.allegation_facture, r.eligible, r.fournisseur_id,
                          COALESCE(f.nom, r.fournisseur_rvgi) AS fournisseur_nom
                     FROM fsc_reception r
                LEFT JOIN fournisseurs_fsc f ON f.id = r.fournisseur_id
                    WHERE %s
                 ORDER BY r.date_reception DESC, r.num_bl, r.cde_ligne
                    LIMIT ?""" % " AND ".join(where),
                [*params, max(1, min(int(limite or 60), 300))],
            ).fetchall()
        except sqlite3.Error:
            rows = []
    lignes = []
    for r in rows:
        d = dict(r)
        claim = _registre.claim_production(d)
        d["claim"] = claim
        d["claim_label"] = FSC_CLAIM_LABELS.get(claim, claim)
        # Ce qui manque encore sur cette ligne, en trois mots : l'écran le met
        # à côté du choix, pour qu'on voie avant de scanner ce qui bloquera.
        d["motif_court"] = (None if claim != "non_fsc"
                            else _registre.MOTIFS_ELIGIBLE.get(d.get("eligible") or "", None))
        lignes.append(d)
    return {"verrou": True, "depuis": depuis, "lignes": lignes,
            "declaration_manuelle": (user or {}).get("role") in FSC_DECLARATION_MANUELLE_ROLES}


@router.get("/api/stock/receptions")
def list_receptions(request: Request, limit: int = 50):
    """Historique des réceptions de bobines.

    Renvoie deux représentations des bobines d'un lot :
      - `items`   : liste plate de codes-barres (format historique, conservé
                    pour ne pas casser les appelants existants — impression
                    d'étiquettes notamment) ;
      - `bobines` : une entrée détaillée par bobine (référence matière,
                    désignation, catégorie, laize, heure de scan), obtenue par
                    jointure sur `matieres_premieres` et `mp_laizes`.

    Les bobines réceptionnées avant la migration 203 n'ont pas de `matiere_id` :
    leurs champs matière/laize valent None et sont rendus « — » côté UI. On les
    conserve pour que le nombre de lignes corresponde toujours au nombre réel
    de bobines du lot.
    """
    user = require_stock(request)
    with get_db() as conn:
        lots = conn.execute(
            """SELECT r.* FROM stock_receptions r
               ORDER BY r.created_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
        lot_ids = [row["id"] for row in lots]
        bobines_par_lot: dict[int, list] = {lid: [] for lid in lot_ids}
        if lot_ids:
            placeholders = ",".join("?" for _ in lot_ids)
            rows = conn.execute(
                f"""SELECT i.id, i.reception_id, i.code_barre, i.scanned_at,
                           i.matiere_id, i.laize_id,
                           COALESCE(i.impacte_stock, 1) AS impacte_stock,
                           m.reference   AS matiere_reference,
                           m.designation AS matiere_designation,
                           m.categorie   AS matiere_categorie,
                           l.valeur_mm   AS laize_valeur_mm,
                           l.label       AS laize_label,
                           sb.lot_fournisseur AS lot_fournisseur,
                           sb.metrage_restant AS metrage_restant
                      FROM stock_reception_items i
                      LEFT JOIN matieres_premieres m ON m.id = i.matiere_id
                      LEFT JOIN mp_laizes l          ON l.id = i.laize_id
                      LEFT JOIN stock_bobines sb     ON sb.code_barre = i.code_barre
                     WHERE i.reception_id IN ({placeholders})
                     ORDER BY i.id""",
                lot_ids,
            ).fetchall()
            for b in rows:
                bobines_par_lot.setdefault(b["reception_id"], []).append({
                    "id": b["id"],
                    "code_barre": b["code_barre"],
                    "scanned_at": b["scanned_at"],
                    "matiere_id": b["matiere_id"],
                    "matiere_reference": b["matiere_reference"],
                    "matiere_designation": b["matiere_designation"],
                    "matiere_categorie": b["matiere_categorie"],
                    "laize_id": b["laize_id"],
                    "laize_valeur_mm": b["laize_valeur_mm"],
                    "laize_label": b["laize_label"],
                    # Le lot fournisseur vit sur la bobine, pas sur la ligne de
                    # reception : c'est la coulee du fabricant, et c'est elle
                    # qu'on cite dans un litige matiere.
                    "lot_fournisseur": b["lot_fournisseur"],
                    "metrage_restant": b["metrage_restant"],
                    "impacte_stock": int(b["impacte_stock"] or 0),
                })
        # Commande d'achat RVGI : portée par la réception quand elle vient de
        # l'ERP, sinon par la ligne du registre FSC qui lui est rattachée.
        cde_par_lot: dict[int, str] = {}
        fsc_par_lot: dict[int, bool] = {}
        docs_par_lot: dict[int, list] = {lid: [] for lid in lot_ids}
        if lot_ids:
            placeholders = ",".join("?" for _ in lot_ids)
            try:
                for r in conn.execute(
                    f"""SELECT reception_id, MIN(cde_numero) AS cde
                          FROM fsc_reception
                         WHERE reception_id IN ({placeholders}) AND cde_numero IS NOT NULL
                         GROUP BY reception_id""", lot_ids):
                    cde_par_lot[r["reception_id"]] = str(r["cde"])
            except sqlite3.OperationalError:
                pass
            # Matières du lot : celles des bobines scannées, et celle attendue
            # de la ligne RVGI tant que rien n'est scanné. Le drapeau se règle
            # sur la fiche matière (un complexe peut être papier ou synthétique).
            for r in conn.execute(
                f"""SELECT DISTINCT x.reception_id
                      FROM (SELECT reception_id, matiere_id FROM stock_reception_items
                             WHERE reception_id IN ({placeholders})
                            UNION
                            SELECT id, rvgi_matiere_id FROM stock_receptions
                             WHERE id IN ({placeholders})) x
                      JOIN matieres_premieres m ON m.id = x.matiere_id
                     WHERE COALESCE(m.matiere_fsc, 0) = 1""",
                lot_ids + lot_ids):
                fsc_par_lot[r["reception_id"]] = True
            docs_par_lot.update(_documents_par(conn, "reception_id", lot_ids))
    result = []
    for lot in lots:
        d = dict(lot)
        bobines = bobines_par_lot.get(d["id"], [])
        d["bobines"] = bobines
        d["items"] = [b["code_barre"] for b in bobines]
        d["commande_achat"] = (str(d.get("rvgi_cde") or "").strip()
                               or cde_par_lot.get(d["id"]) or None)
        d["matiere_fsc"] = bool(fsc_par_lot.get(d["id"]))
        d["documents"] = docs_par_lot.get(d["id"], [])
        result.append(d)
    return {"receptions": result}


# ── Pièces fournisseur d'une réception (BL, facture) ─────────────────────────

def _chemin_document(nom_stockage: str) -> str:
    # Le nom de stockage est généré par le serveur ; basename par sûreté.
    return os.path.join(RECEPTION_DOCUMENTS_DIR, os.path.basename(nom_stockage))


def _documents_par(conn, colonne: str, ids: list) -> dict:
    """Pièces actives par `reception_id` ou par `lif_id`."""
    out: dict = {}
    if not ids:
        return out
    try:
        rows = conn.execute(
            f"""SELECT id, reception_id, lif_id, type_doc, nom_origine, taille, depose_le, depose_par
                  FROM stock_reception_documents
                 WHERE {colonne} IN ({",".join("?" for _ in ids)}) AND supprime_le IS NULL
                 ORDER BY id""", list(ids)).fetchall()
    except sqlite3.OperationalError:
        return out
    for r in rows:
        out.setdefault(r[colonne], []).append(dict(r))
    return out


async def _deposer_document(request: Request, colonne: str, cle: int, libelle: str,
                            type_doc: str, fichier: UploadFile) -> dict:
    user = require_stock_write(request)
    if type_doc not in RECEPTION_TYPES_DOCUMENT:
        raise HTTPException(400, "Type de pièce invalide — BL ou facture.")
    nom = os.path.basename(fichier.filename or "").strip()
    ext = os.path.splitext(nom)[1].lower()
    if ext not in RECEPTION_DOCUMENT_EXTENSIONS:
        raise HTTPException(400, "Format refusé — PDF, JPG ou PNG.")
    contenu = await fichier.read()
    if not contenu:
        raise HTTPException(400, "Fichier vide.")
    if len(contenu) > RECEPTION_DOCUMENT_TAILLE_MAX:
        raise HTTPException(400, "Fichier trop lourd — %d Mo maximum."
                            % (RECEPTION_DOCUMENT_TAILLE_MAX // (1024 * 1024)))
    maintenant = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    nom_stockage = "rec_%s_%d_%s_%s%s" % ("lif" if colonne == "lif_id" else "r", cle, type_doc,
                                          datetime.now().strftime("%Y%m%d%H%M%S%f"), ext)
    with get_db() as conn:
        with open(_chemin_document(nom_stockage), "wb") as f:
            f.write(contenu)
        cur = conn.execute(
            f"""INSERT INTO stock_reception_documents
               ({colonne}, type_doc, nom_stockage, nom_origine, taille, depose_le, depose_par)
               VALUES (?,?,?,?,?,?,?)""",
            (cle, type_doc, nom_stockage, nom[:200], len(contenu), maintenant,
             user.get("nom") or user.get("email")))
        conn.commit()
        doc_id = cur.lastrowid
    log_action(
        user=user, action="CREATE", module="stock",
        objet=f"{libelle} — {RECEPTION_TYPES_DOCUMENT[type_doc]}",
        detail={colonne: cle, "document_id": doc_id, "fichier": nom[:200]},
        ip=request.client.host if request.client else None,
    )
    return {"success": True, "id": doc_id}


def _telecharger_document(colonne: str, cle: int, doc_id: int):
    with get_db() as conn:
        doc = conn.execute(
            f"""SELECT nom_stockage, nom_origine FROM stock_reception_documents
                WHERE id=? AND {colonne}=? AND supprime_le IS NULL""",
            (doc_id, cle)).fetchone()
    if not doc:
        raise HTTPException(404, "Pièce introuvable.")
    chemin = _chemin_document(doc["nom_stockage"])
    if not os.path.isfile(chemin):
        raise HTTPException(404, "Fichier absent du serveur.")
    return FileResponse(path=chemin, filename=doc["nom_origine"] or doc["nom_stockage"],
                        content_disposition_type="attachment")


def _retirer_document(request: Request, colonne: str, cle: int, doc_id: int, libelle: str):
    user = require_stock_write(request)
    maintenant = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    with get_db() as conn:
        cur = conn.execute(
            f"""UPDATE stock_reception_documents SET supprime_le=?, supprime_par=?
                WHERE id=? AND {colonne}=? AND supprime_le IS NULL""",
            (maintenant, user.get("nom") or user.get("email"), doc_id, cle))
        conn.commit()
        if not cur.rowcount:
            raise HTTPException(404, "Pièce introuvable.")
    log_action(
        user=user, action="DELETE", module="stock",
        objet=f"{libelle} — pièce {doc_id} retirée",
        ip=request.client.host if request.client else None,
    )
    return {"success": True}


@router.post("/api/stock/receptions/{reception_id}/documents")
async def deposer_document_reception(reception_id: int, request: Request,
                                     type_doc: str = Form(...),
                                     fichier: UploadFile = File(...)):
    with get_db() as conn:
        lot = conn.execute("SELECT lot_numero FROM stock_receptions WHERE id=?",
                           (reception_id,)).fetchone()
    if not lot:
        raise HTTPException(404, "Réception introuvable.")
    return await _deposer_document(request, "reception_id", reception_id,
                                   f"Réception {lot['lot_numero'] or reception_id}", type_doc, fichier)


@router.get("/api/stock/receptions/{reception_id}/documents/{doc_id}")
def telecharger_document_reception(reception_id: int, doc_id: int, request: Request):
    require_stock(request)
    return _telecharger_document("reception_id", reception_id, doc_id)


@router.delete("/api/stock/receptions/{reception_id}/documents/{doc_id}")
def retirer_document_reception(reception_id: int, doc_id: int, request: Request):
    return _retirer_document(request, "reception_id", reception_id, doc_id,
                             f"Réception {reception_id}")


@router.post("/api/stock/reception-rvgi/{lif_id}/documents")
async def deposer_document_ligne_rvgi(lif_id: int, request: Request,
                                      type_doc: str = Form(...),
                                      fichier: UploadFile = File(...)):
    # La ligne peut être encore dans la file « Depuis l'ERP » : on l'accepte
    # si l'historique ou le miroir la connaît.
    from app.services import erp_mirror as _miroir
    with get_db() as conn:
        lig = conn.execute("SELECT numero, ligne FROM erp_reception_integree WHERE lif_id=?",
                           (lif_id,)).fetchone()
    if not lig and _miroir.miroir_present():
        try:
            with _miroir.get_erp_db() as erp:
                lig = erp.execute("SELECT numero, ligne FROM lif_ligne WHERE id=?",
                                  (lif_id,)).fetchone()
        except Exception:
            lig = None
    if not lig:
        raise HTTPException(404, "Ligne de réception RVGI introuvable.")
    return await _deposer_document(request, "lif_id", lif_id,
                                   f"Réception RVGI cde {lig['numero']}/{lig['ligne']}", type_doc, fichier)


@router.get("/api/stock/reception-rvgi/{lif_id}/documents/{doc_id}")
def telecharger_document_ligne_rvgi(lif_id: int, doc_id: int, request: Request):
    require_stock(request)
    return _telecharger_document("lif_id", lif_id, doc_id)


@router.delete("/api/stock/reception-rvgi/{lif_id}/documents/{doc_id}")
def retirer_document_ligne_rvgi(lif_id: int, doc_id: int, request: Request):
    return _retirer_document(request, "lif_id", lif_id, doc_id, f"Réception RVGI {lif_id}")


@router.get("/api/stock/traca/bobines-recentes")
def traca_bobines_recentes(request: Request, limit: int = 40):
    """Lots de reception recents, reduits aux seuls champs qui figurent sur
    l'etiquette d'identification bobine de MyTools > Etiquettes.

    Volontairement ouvert a tout utilisateur connecte, la ou le reste de
    /api/stock passe par `require_stock` : les etiquettes sont accessibles au
    role `fabrication` via /tools?outil=etiquettes, et c'est justement au poste que l'on
    reimprime l'etiquette d'une bobine entamee ou abimee. Rien n'est expose
    de plus que ce qui est deja colle sur la bobine physique — ni prix, ni
    quantite en stock, ni emplacement.
    """
    get_current_user(request)
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 40
    limit = max(1, min(limit, 200))

    with get_db() as conn:
        lots = conn.execute(
            """SELECT id, lot_numero, fournisseur, fsc_type_claim, certificat_fsc,
                      created_at, nb_bobines
                 FROM stock_receptions
                ORDER BY created_at DESC, id DESC
                LIMIT ?""",
            (limit,),
        ).fetchall()
        lot_ids = [r["id"] for r in lots]
        par_lot: dict[int, list] = {lid: [] for lid in lot_ids}
        if lot_ids:
            placeholders = ",".join("?" for _ in lot_ids)
            rows = conn.execute(
                f"""SELECT i.id, i.reception_id, i.code_barre,
                           m.reference   AS matiere_reference,
                           m.designation AS matiere_designation,
                           l.valeur_mm   AS laize_valeur_mm,
                           l.label       AS laize_label
                      FROM stock_reception_items i
                      LEFT JOIN matieres_premieres m ON m.id = i.matiere_id
                      LEFT JOIN mp_laizes l          ON l.id = i.laize_id
                     WHERE i.reception_id IN ({placeholders})
                     ORDER BY i.id""",
                lot_ids,
            ).fetchall()
            for b in rows:
                par_lot.setdefault(b["reception_id"], []).append({
                    "id": b["id"],
                    "code_barre": b["code_barre"],
                    "matiere_reference": b["matiere_reference"] or "",
                    "matiere_designation": b["matiere_designation"] or "",
                    "laize": _traca_laize_texte(b),
                })

    out = []
    for lot in lots:
        d = dict(lot)
        out.append({
            "id": d["id"],
            "lot_numero": d.get("lot_numero") or "",
            "fournisseur": d.get("fournisseur") or "",
            "fsc_type_claim": d.get("fsc_type_claim") or "non_fsc",
            "certificat_fsc": d.get("certificat_fsc") or "",
            "date_reception": _traca_date_fr(d.get("created_at")),
            "bobines": par_lot.get(d["id"], []),
        })
    return {"lots": out}


def _traca_laize_texte(row) -> str:
    """Laize d'une bobine en texte pret a imprimer. Meme regle que le front
    (`recepFormatLaize`) : le label saisi prime, sinon la valeur en mm."""
    label = row["laize_label"] if "laize_label" in row.keys() else None
    if label:
        return str(label)
    valeur = row["laize_valeur_mm"] if "laize_valeur_mm" in row.keys() else None
    if valeur is None or valeur == "":
        return ""
    try:
        v = float(valeur)
    except (TypeError, ValueError):
        return str(valeur)
    return (f"{int(v)}" if v.is_integer() else f"{v:.1f}") + " mm"


def _traca_date_fr(iso: Optional[str]) -> str:
    """created_at ISO -> JJ/MM/AAAA. Une date illisible vaut mieux vide que
    fausse sur une etiquette de tracabilite."""
    if not iso:
        return ""
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return str(iso)[:10]


def _check_codes_barres_uniques(conn, codes: list[str]) -> None:
    """Refuse un code-barre déjà enregistré sur une autre réception.

    Le code-barre est ce qui identifie physiquement une bobine, et c'est par
    lui que la production remonte au fournisseur et à son certificat. Deux
    réceptions portant le même code rendent cette remontée indécidable : le
    rapport de traçabilité retiendrait la plus récente, donc peut-être le
    mauvais fournisseur, sans qu'aucune alerte ne le dise.

    409 et non 400 : la situation existe (un fournisseur peut recycler sa
    numérotation d'une année sur l'autre). L'opérateur peut passer outre avec
    `codes_doublons_confirmes` et une justification, qui sera enregistrée sur
    chaque bobine concernée.
    """
    if not codes:
        return
    trouves = []
    for code in codes:
        c = (code or "").strip()
        if not c:
            continue
        rows = conn.execute(
            """SELECT i.reception_id, i.scanned_at, r.lot_numero, r.fournisseur,
                      r.fsc_type_claim
                 FROM stock_reception_items i
                 JOIN stock_receptions r ON r.id = i.reception_id
                WHERE TRIM(i.code_barre) = ?
                LIMIT 3""",
            (c,),
        ).fetchall()
        if rows:
            trouves.append({"code": c, "receptions": [dict(r) for r in rows]})
    if not trouves:
        return
    raise HTTPException(
        status_code=409,
        detail={
            "code": "code_barre_doublon",
            "bobines": trouves[:20],
            "nb": len(trouves),
            "message": (
                f"{len(trouves)} code(s)-barre déjà enregistré(s) sur une autre "
                f"réception. Une bobine portant un code déjà utilisé ne peut plus "
                f"être rattachée à un fournisseur avec certitude : son certificat "
                f"FSC deviendrait indémontrable."
            ),
        },
    )


def _resoudre_fournisseur_reception(conn, nom: Optional[str],
                                    fournisseur_id_saisi: Optional[int] = None
                                    ) -> tuple[Optional[int], Optional[dict]]:
    """Retrouve le fournisseur de l'annuaire FSC pour cette réception.

    L'ID prime sur le nom. Depuis que la saisie passe par la recherche
    fournisseur, l'interface envoie l'id de la fiche RÉELLEMENT choisie ;
    le redéduire du nom rouvrirait deux trous :

      - deux fiches homonymes (« Frimpeks UK » et « Frimpeks Italy » abrégées
        pareil dans un export) : le nom en désigne une au hasard, l'id la
        bonne ;
      - un fournisseur renommé entre la saisie et l'enregistrement : le nom
        ne retrouve plus rien, l'id oui.

    Le nom reste enregistré tel quel — c'est ce qui figure sur le bon de
    livraison — et sert de repli quand aucun id n'est fourni (appels d'API
    directs, et les scripts d'import de l'historique).

    Correspondance exacte sur le nom, insensible à la casse. Pas de
    rapprochement approchant : attribuer à une réception le certificat d'un
    fournisseur voisin est la seule erreur qu'un audit ne pardonne pas.
    """
    if fournisseur_id_saisi:
        row = conn.execute(
            "SELECT * FROM fournisseurs_fsc WHERE id=?", (int(fournisseur_id_saisi),)
        ).fetchone()
        if row:
            return row["id"], dict(row)
        # Id inconnu : on ne l'écrit pas, et on retombe sur le nom. Poser une
        # clé étrangère vers une fiche absente donnerait une réception dont la
        # licence FSC est invérifiable en se croyant rattachée.
    n = (nom or "").strip()
    if not n:
        return None, None
    row = conn.execute(
        "SELECT * FROM fournisseurs_fsc WHERE UPPER(TRIM(nom))=UPPER(?) LIMIT 1",
        (n,),
    ).fetchone()
    return (row["id"], dict(row)) if row else (None, None)


def _verdict_certificat_reception(fournisseur: Optional[dict], date_reception) -> dict:
    """Verdict de validité du certificat, figé à la date de la réception.

    La date qui fait foi est celle du bon de livraison, pas celle du jour : un
    fournisseur dont le certificat expire entre la commande et la livraison
    casse le claim de cette livraison précise, et un renouvellement ultérieur
    ne doit pas réécrire l'histoire d'une réception passée. Sans fournisseur
    connu, on renvoie « inconnu » — jamais « valide » par défaut.
    """
    if not fournisseur:
        return {
            "statut": "inconnu",
            "libelle": "Fournisseur absent de l'annuaire FSC — validité invérifiable",
            "expiration": None,
        }
    return evaluer_certificat(fournisseur, date_reception)


def _date_reception_corrigee(valeur, reception: dict, aujourdhui) -> Optional[str]:
    """Nouvelle valeur de `created_at` quand la date de réception change.

    `valeur` est la date saisie (AAAA-MM-JJ). Rend None si elle est absente ou
    identique au jour actuel de la réception. L'heure d'origine est conservée.

    Refus :
    - date mal formée, future, ou avant 2020 (faute de frappe sur l'année) ;
    - réception rattachée au registre FSC : sa date est celle de la ligne de
      livraison RVGI, elle se corrige là-bas.
    """
    v = str(valeur or "").strip()[:10]
    if not v:
        return None
    try:
        jour = datetime.strptime(v, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400,
                            detail="Date de réception invalide — format AAAA-MM-JJ.") from None
    if jour > aujourdhui:
        raise HTTPException(status_code=400,
                            detail="Date de réception dans le futur.")
    if jour.year < 2020:
        raise HTTPException(status_code=400,
                            detail="Date de réception invalide — antérieure à 2020.")
    actuel = str(reception.get("created_at") or "")
    if actuel[:10] == v:
        return None
    if (reception.get("fsc_source") or "") == "registre":
        raise HTTPException(
            status_code=409,
            detail="Réception rattachée au registre FSC — sa date est celle du "
                   "bon de livraison RVGI et ne se modifie pas ici.",
        )
    heure = actuel[10:] if len(actuel) > 10 else "T00:00:00"
    return v + heure


def _declaration_manuelle_fsc(fsc: dict, body: dict, user: dict, *,
                              claim_demande: str, certificat_demande) -> dict:
    """Allégation DÉCLARÉE à la main quand le registre ne la porte pas.

    Cas d'usage : une livraison antérieure à la chaîne de contrôle (le registre
    n'importe RVGI qu'à partir de sa date d'entrée), saisie après coup. Les
    documents du fournisseur (BL, facture) établissent l'allégation ; le
    registre ne peut pas la constater.

    Conditions, toutes vérifiées ici et non à l'écran :
    - la demande est explicite (`fsc_declaration_manuelle`) ;
    - le rôle est dans `FSC_DECLARATION_MANUELLE_ROLES` ;
    - un justificatif écrit est fourni (références du BL, de la facture) ;
    - une allégation FSC et un certificat sont donnés.

    La réception garde `fsc_source = 'declaration_manuelle'` et le justificatif
    dans `fsc_motif`, avec l'auteur : elle reste distinguable d'une allégation
    constatée. Si le registre établit déjà l'allégation demandée, il fait foi
    et la déclaration est ignorée.
    """
    if not body.get("fsc_declaration_manuelle"):
        return fsc
    if fsc.get("source") == "registre" and fsc.get("claim") == claim_demande:
        return fsc
    role = (user or {}).get("role")
    if role not in FSC_DECLARATION_MANUELLE_ROLES:
        raise HTTPException(
            status_code=403,
            detail="Déclaration manuelle de l'allégation FSC réservée à la "
                   "direction et à l'administration.",
        )
    if (claim_demande or "non_fsc") == "non_fsc":
        raise HTTPException(
            status_code=400,
            detail="Déclaration manuelle : choisir l'allégation FSC du document.",
        )
    if not certificat_demande:
        raise HTTPException(
            status_code=400,
            detail="Déclaration manuelle : certificat FSC du fournisseur requis.",
        )
    justificatif = str(body.get("fsc_justificatif") or "").strip()
    if len(justificatif) < 5:
        raise HTTPException(
            status_code=400,
            detail="Déclaration manuelle : indiquer les documents qui la "
                   "justifient (n° de BL, n° de facture).",
        )
    auteur = ((user or {}).get("nom") or (user or {}).get("email") or "").strip()
    motif = "Déclaration manuelle — %s" % justificatif[:300]
    if auteur:
        motif += " (%s)" % auteur
    return {"claim": claim_demande, "certificat": certificat_demande,
            "source": "declaration_manuelle", "motif": motif, "lignes": []}


def _claim_reception(conn, *, date_reception, fournisseur_id, num_bl, lif_id,
                     claim_demande: str, certificat_demande):
    """Ce que la réception porte réellement comme allégation FSC.

    Avant l'entrée dans la chaîne de contrôle, rien ne change : ce que le
    magasin a saisi fait foi. Après, l'allégation n'est plus une saisie mais une
    LECTURE du registre des approvisionnements — le magasinier constate ce que
    le bon de livraison et la facture ont établi, il ne le déclare pas. C'est la
    même règle qu'au pied de la machine, un cran plus tôt.

    Rend toujours de quoi écrire la réception : le verrou ne refuse jamais
    l'enregistrement de bobines physiquement présentes au magasin. Il refuse
    l'ALLÉGATION, et `motif` dit ce qu'il faut corriger pour l'obtenir.
    """
    try:
        verdict = _registre.claim_pour_reception(
            conn, date_reception=date_reception, lif_id=lif_id,
            fournisseur_id=fournisseur_id, num_bl=num_bl)
    except Exception:
        # Le registre indisponible ne doit pas bloquer une réception. On garde
        # le comportement d'avant, en le disant.
        return {"claim": claim_demande, "certificat": certificat_demande,
                "source": "saisie_historique", "motif": None, "lignes": []}
    if not verdict["verrou"]:
        return {"claim": claim_demande, "certificat": certificat_demande,
                "source": "saisie_historique", "motif": None, "lignes": []}
    motif = verdict["motif"]
    if (claim_demande or "non_fsc") != "non_fsc" and verdict["claim"] == "non_fsc" and not motif:
        motif = ("L'allégation demandée n'est pas démontrée par le registre : "
                 "réception enregistrée sans allégation FSC.")
    return {"claim": verdict["claim"], "certificat": verdict.get("certificat"),
            "source": "registre", "motif": motif, "lignes": verdict["lignes"]}


def _scan_alimente_stock(conn) -> bool:
    """Un scan de réception ajoute-t-il encore une bobine au stock ?

    Non dès que l'intégration des réceptions RVGI est en service (10/09/2026) :
    c'est alors la réception de l'ERP qui fait entrer les bobines, et le scan
    ne fait que rattacher le code-barres — sinon la même bobine compterait
    deux fois. Avant la mise en service, rien ne change.
    """
    try:
        r = conn.execute(
            "SELECT valeur FROM stock_config WHERE cle = 'reception_rvgi_depuis'"
        ).fetchone()
    except sqlite3.Error:
        return True
    depuis = ((r["valeur"] if r else "") or "").strip()[:10]
    if not depuis:
        return True
    return _now_paris().date().isoformat() < depuis


@router.post("/api/stock/receptions")
async def create_reception(request: Request):
    """Enregistre une reception de bobines (lot de codes-barres).

    Deux formats acceptes dans le body :
    - Ancien (retro-compatible) : { codes: [str, ...], note, fournisseur, ... }
    - Nouveau : { items: [{code, matiere_id?, laize_id?, laize_valeur_mm?}, ...],
                  note, fournisseur, ... }

    Pour chaque item avec matiere_id : cree un mp_mouvements type='entree' qty=1
    sur (matiere, laize) et met a jour mp_stock_laize + mp_stock global. La
    laize peut etre creee a la volee si laize_valeur_mm est fourni sans
    laize_id (upsert dans mp_laizes + rattachement a mp_matiere_laizes).

    Regle de fusion : si un lot existe deja avec exactement les memes
    (fournisseur, jour, heure, type FSC), les bobines sont ajoutees a ce
    lot au lieu d'en creer un nouveau. Le numero de lot est deterministe :
    LOT-YYYYMMDD-HH-FOURN-FSC.
    """
    user = require_stock(request)
    body = await request.json()

    # ── Reception RVGI reprise, si elle l'a ete ──
    # Le n° de BL du fournisseur n'avait pas de colonne : on le notait dans
    # `note`, dont le texte d'aide disait « ex: BL fournisseur ». Il en a une
    # maintenant, avec le n° de commande fournisseur et la quantite annoncee
    # par l'ERP -- gardee telle quelle a cote du comptage reel, parce que les
    # deux ne sont pas dans la meme unite.
    def _txt_ou_rien(v, maxi=60):
        s2 = str(v or "").strip()
        return s2[:maxi] or None

    rvgi_cde = _txt_ou_rien(body.get("rvgi_cde"), 30)
    rvgi_bl = _txt_ou_rien(body.get("rvgi_bl"), 60)
    # La ligne de livraison RVGI, quand la réception vient de l'ERP. C'est la
    # clé exacte vers le registre FSC : avec elle il n'y a rien à deviner.
    try:
        rvgi_lif_id = int(body.get("rvgi_lif_id") or 0) or None
    except (TypeError, ValueError):
        rvgi_lif_id = None
    try:
        rvgi_qte_attendue = (float(body["rvgi_qte_attendue"])
                             if body.get("rvgi_qte_attendue") not in (None, "") else None)
    except (TypeError, ValueError):
        rvgi_qte_attendue = None

    # ── Parsing du format items[] (nouveau) ou codes[] (retro-compat) ──
    items_raw = body.get("items")
    normalized_items: list[dict] = []
    if isinstance(items_raw, list) and items_raw:
        for it in items_raw:
            if not isinstance(it, dict):
                continue
            code = str(it.get("code") or "").strip()
            if not code:
                continue
            entry: dict = {"code": code}
            mid = it.get("matiere_id")
            if mid not in (None, ""):
                try:
                    entry["matiere_id"] = int(mid)
                except (TypeError, ValueError):
                    raise HTTPException(400, "matiere_id invalide.") from None
            lid = it.get("laize_id")
            if lid not in (None, ""):
                try:
                    entry["laize_id"] = int(lid)
                except (TypeError, ValueError):
                    raise HTTPException(400, "laize_id invalide.") from None
            lval = it.get("laize_valeur_mm")
            if lval not in (None, ""):
                try:
                    entry["laize_valeur_mm"] = float(lval)
                except (TypeError, ValueError):
                    raise HTTPException(400, "laize_valeur_mm invalide.") from None
            normalized_items.append(entry)
    else:
        # Retro-compat : liste plate de codes-barres sans matiere/laize
        codes = [str(c).strip() for c in (body.get("codes") or []) if str(c).strip()]
        normalized_items = [{"code": c} for c in codes]

    if not normalized_items:
        raise HTTPException(status_code=400, detail="Aucune bobine fournie")

    note = (body.get("note") or "").strip() or None
    fournisseur = (body.get("fournisseur") or "").strip() or None
    # Envoyé par la recherche fournisseur. Absent des appels plus anciens :
    # le repli sur le nom reste donc en place, pas de rupture de contrat.
    try:
        fournisseur_id_saisi = int(body.get("fournisseur_id") or 0) or None
    except (TypeError, ValueError):
        fournisseur_id_saisi = None
    certificat_fsc = (body.get("certificat_fsc") or "").strip() or None
    fsc_type_claim = _parse_fsc_type_claim(body.get("fsc_type_claim"), "non_fsc")
    if fsc_type_claim != "non_fsc" and not certificat_fsc:
        raise HTTPException(
            status_code=400,
            detail="Certificat FSC requis pour une reception certifiee FSC.",
        )
    now_dt = _now_paris()
    now = now_dt.isoformat()
    # `lot_numero` encode l'allégation : il ne peut donc pas se construire avant
    # que le registre ait dit laquelle. Il se calcule plus bas, une fois le
    # fournisseur résolu.

    created_by = user.get("email")
    created_by_name = (user.get("nom") or "").strip() or None
    nb_bobines_ajoutees = len(normalized_items)

    with get_db() as conn:
        alimente_stock = _scan_alimente_stock(conn)
        # ── Unicité des codes-barres ─────────────────────────────────────
        doublons_confirmes = bool(body.get("codes_doublons_confirmes"))
        doublon_note = (body.get("codes_doublons_note") or "").strip() or None
        if not doublons_confirmes:
            _check_codes_barres_uniques(conn, [it["code"] for it in normalized_items])
        elif not doublon_note:
            raise HTTPException(
                400,
                "Réutilisation d'un code-barre : une justification est obligatoire.",
            )

        # ── Fournisseur : clé étrangère + verdict de certificat figé ──────
        # Le nom saisi reste enregistré tel quel (c'est ce qui figure sur le
        # bon de livraison), mais la chaîne FSC s'appuie désormais sur la clé :
        # renommer un fournisseur dans l'annuaire ne détache plus ses
        # réceptions passées de leur licence.
        fournisseur_id, fournisseur_row = _resoudre_fournisseur_reception(
            conn, fournisseur, fournisseur_id_saisi)
        verdict = _verdict_certificat_reception(fournisseur_row, now_dt.date())

        # ── Allégation FSC : constatée sur le registre, plus saisie ────────
        fsc = _claim_reception(
            conn, date_reception=now_dt.date().isoformat(),
            fournisseur_id=fournisseur_id, num_bl=rvgi_bl, lif_id=rvgi_lif_id,
            claim_demande=fsc_type_claim, certificat_demande=certificat_fsc)
        fsc = _declaration_manuelle_fsc(
            fsc, body, user, claim_demande=fsc_type_claim,
            certificat_demande=certificat_fsc)
        fsc_type_claim = fsc["claim"]
        certificat_fsc = fsc["certificat"] or (
            certificat_fsc if fsc["source"] != "registre" else None)
        lot_numero = _build_lot_numero(fournisseur, now_dt, fsc_type_claim)

        # ── Precharge des matieres impliquees (verifier existence + laizee) ──
        matiere_ids = {int(it["matiere_id"]) for it in normalized_items if "matiere_id" in it}
        matieres_cache: dict[int, dict] = {}
        for mid in matiere_ids:
            row = conn.execute(
                """SELECT id, categorie FROM matieres_premieres
                   WHERE id = ? AND actif = 1""",
                (mid,),
            ).fetchone()
            if not row:
                raise HTTPException(404, f"Matiere {mid} introuvable ou inactive.")
            if not _mp_is_laizee(row["categorie"]):
                raise HTTPException(
                    400,
                    f"Matiere {mid} non laizee — reception structuree reservee "
                    "aux categories frontal / glassine / complexe.",
                )
            matieres_cache[mid] = {"id": row["id"], "categorie": row["categorie"]}

        # ── Resolution des laizes par item (upsert si valeur_mm sans laize_id) ──
        for it in normalized_items:
            mid = it.get("matiere_id")
            if mid is None:
                continue
            if "laize_id" not in it and "laize_valeur_mm" in it:
                lid = _upsert_laize_valeur_mm(conn, it["laize_valeur_mm"])
                _ensure_matiere_laize_link(conn, mid, lid)
                it["laize_id"] = lid
            elif "laize_id" in it:
                # S'assurer que la laize est bien associee a la matiere (auto-lien)
                _ensure_matiere_laize_link(conn, mid, it["laize_id"])
            else:
                raise HTTPException(
                    400,
                    f"Bobine '{it['code']}' : laize obligatoire pour une matiere laizee.",
                )

        # ── Fusion ou creation du lot ──
        existing = conn.execute(
            """SELECT id, nb_bobines FROM stock_receptions
               WHERE lot_numero = ?
               ORDER BY id DESC LIMIT 1""",
            (lot_numero,),
        ).fetchone()

        if existing:
            reception_id = existing["id"]
            merged_note = _merge_note(note, conn, reception_id)
            # Le lot fusionné est du même fournisseur et de la même heure
            # (c'est ce que `lot_numero` encode) : compléter ce qui manque est
            # exact, pas rétroactif. On ne touche jamais à un verdict déjà posé.
            conn.execute(
                """UPDATE stock_receptions
                      SET fournisseur_id = COALESCE(fournisseur_id, ?),
                          certificat_valide = COALESCE(certificat_valide, ?),
                          certificat_expiration = COALESCE(certificat_expiration, ?),
                          certificat_note = COALESCE(certificat_note, ?)
                    WHERE id = ?""",
                (fournisseur_id, verdict.get("statut"), verdict.get("expiration"),
                 verdict.get("libelle"), reception_id),
            )
            for it in normalized_items:
                conn.execute(
                    """INSERT INTO stock_reception_items
                       (reception_id, code_barre, scanned_at, matiere_id, laize_id,
                        doublon_note, impacte_stock)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (reception_id, it["code"], now,
                     it.get("matiere_id"), it.get("laize_id"), doublon_note,
                     1 if alimente_stock else 0),
                )
            conn.execute(
                """UPDATE stock_receptions
                   SET nb_bobines = COALESCE(nb_bobines, 0) + ?,
                       note = COALESCE(?, note),
                       -- Le lien RVGI se pose s'il manquait, il ne s'efface
                       -- jamais : une deuxieme salve de scans sans reception
                       -- reprise ne doit pas faire perdre celle de la
                       -- premiere.
                       rvgi_cde = COALESCE(rvgi_cde, ?),
                       rvgi_bl = COALESCE(rvgi_bl, ?),
                       rvgi_lif_id = COALESCE(rvgi_lif_id, ?),
                       rvgi_qte_attendue = COALESCE(rvgi_qte_attendue, ?),
                       -- Le lot fusionné porte le même `lot_numero`, donc la
                       -- même allégation par construction : il ne reste qu'à
                       -- compléter d'où elle vient si on ne le savait pas.
                       fsc_source = COALESCE(fsc_source, ?),
                       fsc_motif = COALESCE(fsc_motif, ?),
                       fsc_reception_id = COALESCE(fsc_reception_id, ?)
                   WHERE id = ?""",
                (nb_bobines_ajoutees, merged_note,
                 rvgi_cde, rvgi_bl, rvgi_lif_id, rvgi_qte_attendue,
                 fsc["source"], fsc["motif"],
                 fsc["lignes"][0] if len(fsc["lignes"]) == 1 else None,
                 reception_id),
            )
            merged = True
            new_total = (existing["nb_bobines"] or 0) + nb_bobines_ajoutees
        else:
            cur = conn.execute(
                """INSERT INTO stock_receptions
                   (created_at, created_by, created_by_name, note, nb_bobines,
                    fournisseur, fournisseur_id, certificat_fsc, fsc_type_claim,
                    lot_numero, certificat_valide, certificat_expiration,
                    certificat_note, rvgi_cde, rvgi_bl, rvgi_qte_attendue,
                    rvgi_lif_id, fsc_source, fsc_motif, fsc_reception_id)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    now,
                    created_by,
                    created_by_name,
                    note,
                    nb_bobines_ajoutees,
                    fournisseur,
                    fournisseur_id,
                    certificat_fsc,
                    fsc_type_claim,
                    lot_numero,
                    verdict.get("statut"),
                    verdict.get("expiration"),
                    verdict.get("libelle"),
                    rvgi_cde,
                    rvgi_bl,
                    rvgi_qte_attendue,
                    rvgi_lif_id,
                    fsc["source"],
                    fsc["motif"],
                    fsc["lignes"][0] if len(fsc["lignes"]) == 1 else None,
                ),
            )
            reception_id = cur.lastrowid
            for it in normalized_items:
                conn.execute(
                    """INSERT INTO stock_reception_items
                       (reception_id, code_barre, scanned_at, matiere_id, laize_id,
                        doublon_note, impacte_stock)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (reception_id, it["code"], now,
                     it.get("matiere_id"), it.get("laize_id"), doublon_note,
                     1 if alimente_stock else 0),
                )
            merged = False
            new_total = nb_bobines_ajoutees

        # Le registre apprend quelle réception physique porte ses lignes. Sans
        # ce retour, une réception saisie après l'import restait orpheline et la
        # chaîne s'arrêtait au bon de livraison.
        if fsc["lignes"]:
            try:
                _registre.lier_reception(conn, reception_id, fsc["lignes"],
                                         created_by_name or created_by)
            except Exception:
                logger.warning("Lien registre FSC / réception non posé", exc_info=True)

        # ── Chaque code scanne devient une bobine dans l'inventaire d'objets ──
        # Strictement additif : le compteur de stock ci-dessous n'est pas touche,
        # et une erreur ici n'empeche jamais la reception d'etre enregistree.
        #
        # Un code deja connu est RATTACHE, jamais recree : `stock_bobines.code_barre`
        # est unique. Ce cas ne se produit qu'apres une confirmation explicite de
        # doublon (`_check_codes_barres_uniques` bloque les autres). Le compteur
        # prend quand meme +1 -- l'operateur a bien recu une bobine de plus -- et
        # c'est le controle de coherence qui montrera qu'une meme reference
        # physique porte deux bobines. C'est la verite du terrain, pas un bug a
        # masquer en creant un code invente.
        bobines_creees, bobines_rattachees = 0, 0
        for it in normalized_items:
            try:
                res_b = _sb.creer(
                    conn,
                    code_barre=it["code"],
                    matiere_id=it.get("matiere_id"),
                    laize_id=it.get("laize_id"),
                    reception_id=reception_id,
                    source=_sb.SOURCE_SCAN,
                    auteur=created_by_name,
                    note=doublon_note,
                )
            except (ValueError, sqlite3.Error):
                continue
            if res_b["cree"]:
                bobines_creees += 1
            else:
                bobines_rattachees += 1

        # ── Pour chaque bobine liee a une matiere : +1 sur mp_stock_laize + mvt ──
        # Regroupement par (matiere_id, laize_id) pour un seul mvt par groupe.
        from collections import defaultdict
        grouped: dict[tuple[int, int], int] = defaultdict(int)
        for it in normalized_items:
            if "matiere_id" in it and "laize_id" in it:
                grouped[(it["matiere_id"], it["laize_id"])] += 1

        # Intégration RVGI en service : le stock est déjà entré par la
        # réception de l'ERP, le scan ne rattache que les codes-barres.
        if not alimente_stock:
            grouped = {}

        for (mid, lid), nb in grouped.items():
            # Etat avant
            stock_row = conn.execute(
                "SELECT quantite FROM mp_stock_laize WHERE matiere_id=? AND laize_id=?",
                (mid, lid),
            ).fetchone()
            qte_avant = float(stock_row["quantite"]) if stock_row else 0.0
            qte_apres = qte_avant + nb
            # Update mp_stock_laize
            conn.execute(
                """INSERT INTO mp_stock_laize (matiere_id, laize_id, quantite, updated_at, updated_by_name)
                   VALUES (?, ?, ?, strftime('%Y-%m-%dT%H:%M:%S','now','localtime'), ?)
                   ON CONFLICT(matiere_id, laize_id) DO UPDATE SET
                       quantite=excluded.quantite,
                       updated_at=excluded.updated_at,
                       updated_by_name=excluded.updated_by_name""",
                (mid, lid, qte_apres, created_by_name),
            )
            # Recalcul mp_stock global (somme des mp_stock_laize)
            total_row = conn.execute(
                "SELECT COALESCE(SUM(quantite), 0) AS s FROM mp_stock_laize WHERE matiere_id=?",
                (mid,),
            ).fetchone()
            total_q = float(total_row["s"] or 0)
            conn.execute(
                """INSERT OR REPLACE INTO mp_stock (matiere_id, quantite, updated_at, updated_by_name)
                   VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%S','now','localtime'), ?)""",
                (mid, total_q, created_by_name),
            )
            # Mouvement d'entree trace + reference au lot
            mvt_note = f"Reception lot {lot_numero}"
            if fournisseur:
                mvt_note += f" - {fournisseur}"
            conn.execute(
                """INSERT INTO mp_mouvements (
                       matiere_id, type_mouvement, quantite,
                       quantite_avant, quantite_apres,
                       ref_bl, note,
                       emplacement_source, emplacement_dest,
                       created_by, created_by_name, laize_id, prix_eur_m2
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    mid, "entree", nb,
                    qte_avant, qte_apres,
                    lot_numero, mvt_note,
                    None, None,
                    created_by, created_by_name,
                    lid, None,
                ),
            )

        conn.commit()

    return {
        "success": True,
        "id": reception_id,
        "nb_bobines": new_total,
        "nb_bobines_ajoutees": nb_bobines_ajoutees,
        "lot_numero": lot_numero,
        "merged": merged,
        "bobines_creees": bobines_creees,
        "bobines_rattachees": bobines_rattachees,
        "stock_impacte": alimente_stock,
        # Ce que le magasin doit savoir de l'allégation retenue. `fsc_motif` est
        # rempli quand elle n'est pas celle qu'on attendait : l'écran l'affiche
        # tel quel, parce qu'un « Non FSC » sans raison n'appelle aucun geste.
        "fsc_type_claim": fsc_type_claim,
        "fsc_source": fsc["source"],
        # Une déclaration manuelle n'est pas un écart : son motif est le
        # justificatif, gardé en base, pas un avertissement à afficher.
        "fsc_motif": None if fsc["source"] == "declaration_manuelle" else fsc["motif"],
        "fsc_lignes_registre": fsc["lignes"],
    }


def _merge_note(new_note: Optional[str], conn, reception_id: int) -> Optional[str]:
    """Concatène la nouvelle note à la note existante si distinctes."""
    if not new_note:
        return None
    row = conn.execute(
        "SELECT note FROM stock_receptions WHERE id=?", (reception_id,)
    ).fetchone()
    prev = (row["note"] or "").strip() if row else ""
    if not prev:
        return new_note
    if new_note in prev:
        return prev
    return f"{prev} | {new_note}"


@router.patch("/api/stock/receptions/{reception_id}")
async def patch_reception(reception_id: int, request: Request):
    """Corrige a posteriori fournisseur, certificat FSC, type de claim ou note."""
    user = require_stock_write(request)
    body = await request.json()

    with get_db() as conn:
        ex = conn.execute(
            "SELECT * FROM stock_receptions WHERE id=?", (reception_id,)
        ).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Réception introuvable")

        exd = dict(ex)
        fournisseur = (
            (body.get("fournisseur") or "").strip() or None
            if "fournisseur" in body
            else exd.get("fournisseur")
        )
        note = (
            (body.get("note") or "").strip() or None
            if "note" in body
            else exd.get("note")
        )
        certificat_fsc = (
            (body.get("certificat_fsc") or "").strip() or None
            if "certificat_fsc" in body
            else exd.get("certificat_fsc")
        )
        fsc_type_claim = (
            _parse_fsc_type_claim(body.get("fsc_type_claim"))
            if "fsc_type_claim" in body
            else _parse_fsc_type_claim(exd.get("fsc_type_claim"), "non_fsc")
        )
        if fsc_type_claim != "non_fsc" and not certificat_fsc:
            raise HTTPException(
                status_code=400,
                detail="Certificat FSC requis pour une réception certifiée FSC.",
            )

        # Une réception entrée sous chaîne de contrôle tient son allégation du
        # registre. La rouvrir ici rendrait tout le verrou décoratif : il
        # suffirait de créer la réception puis de la modifier. La correction
        # existe, elle est simplement au bon endroit — sur la pièce d'origine,
        # avec son journal.
        if (exd.get("fsc_source") or "") == "registre" and (
            fsc_type_claim != (exd.get("fsc_type_claim") or "non_fsc")
            or certificat_fsc != exd.get("certificat_fsc")
        ):
            raise HTTPException(
                status_code=409,
                detail="Allégation FSC issue du registre des approvisionnements — "
                       "elle se corrige dans MyQualité › FSC › Approvisionnements, "
                       "sur la ligne du bon de livraison.",
            )

        # ── Date de réception : celle du bon de livraison ──────────────────
        # `created_at` est lue partout comme LA date de réception. Une
        # livraison saisie après coup doit pouvoir porter sa vraie date ;
        # l'horodatage réel de la saisie est gardé dans `saisie_le`.
        nouvelle_date = _date_reception_corrigee(body.get("date_reception"),
                                                 exd, _now_paris().date())

        audit_detail: dict = {}
        if nouvelle_date:
            audit_detail["date_reception"] = {
                "avant": str(exd.get("created_at") or "")[:10],
                "apres": nouvelle_date[:10],
            }
        if fournisseur != exd.get("fournisseur"):
            audit_detail["fournisseur"] = fournisseur
        if note != exd.get("note"):
            audit_detail["note"] = note
        if certificat_fsc != exd.get("certificat_fsc"):
            audit_detail["certificat_fsc"] = certificat_fsc
        if fsc_type_claim != (exd.get("fsc_type_claim") or "non_fsc"):
            audit_detail["fsc_type_claim"] = fsc_type_claim

        conn.execute(
            """UPDATE stock_receptions
               SET fournisseur=?, certificat_fsc=?, fsc_type_claim=?, note=?
               WHERE id=?""",
            (fournisseur, certificat_fsc, fsc_type_claim, note, reception_id),
        )
        if nouvelle_date:
            # Le verdict du certificat est figé à la date de réception : il
            # suit la date corrigée.
            _fid, frow = _resoudre_fournisseur_reception(
                conn, fournisseur, exd.get("fournisseur_id"))
            verdict = _verdict_certificat_reception(
                frow, datetime.strptime(nouvelle_date[:10], "%Y-%m-%d").date())
            conn.execute(
                """UPDATE stock_receptions
                   SET created_at = ?,
                       saisie_le = COALESCE(saisie_le, ?),
                       date_corrigee_par = ?,
                       certificat_valide = ?, certificat_expiration = ?,
                       certificat_note = ?
                   WHERE id = ?""",
                (nouvelle_date, exd.get("created_at"),
                 (user.get("nom") or user.get("email") or "").strip() or None,
                 verdict.get("statut"), verdict.get("expiration"),
                 verdict.get("libelle"), reception_id),
            )
        conn.commit()

    if audit_detail:
        log_action(
            user=user,
            action="UPDATE",
            module="stock",
            objet=f"Réception bobines #{reception_id}",
            detail=audit_detail,
            ip=request.client.host if request.client else None,
        )

    return {"success": True, "id": reception_id}


def _defalquer_bobines(conn, bobines, lot_numero, user, motif: str) -> dict:
    """Retire du stock les bobines passées en paramètre (miroir de la réception).

    `bobines` : lignes de stock_reception_items (sqlite3.Row ou dict) — seules
    celles portant à la fois `matiere_id` et `laize_id` impactent le stock. Les
    bobines historiques non rattachées à une matière sont ignorées : aucune
    entrée n'avait été créée pour elles, il n'y a donc rien à reprendre.

    Miroir exact de la logique de `create_reception` : décrément de
    mp_stock_laize, recalcul de mp_stock (somme des laizes), et un mouvement
    'sortie' par couple (matière, laize).

    Plancher à zéro : si la bobine a déjà été consommée en fabrication, le
    stock est descendu à 0 plutôt que dans le négatif — un stock négatif casse
    les écrans qui somment les quantités. L'écart est alors inscrit dans la
    note du mouvement pour rester traçable.

    Renvoie un récapitulatif : nb de bobines ayant impacté le stock et écarts.
    """
    from collections import defaultdict

    def _champ(b, nom, defaut=None):
        try:
            return b[nom] if nom in b.keys() else defaut
        except AttributeError:
            return b.get(nom, defaut)

    grouped: dict[tuple[int, int], int] = defaultdict(int)
    ignorees_traca = 0
    for b in bobines:
        mid = _champ(b, "matiere_id")
        lid = _champ(b, "laize_id")
        # Une bobine entree par une liste de tracabilite n'a jamais ete
        # comptee : la defalquer creuserait un trou dans le compteur pour du
        # stock qui n'y est jamais entre. `impacte_stock` est le miroir exact
        # de ce que la reception a ecrit, et c'est lui qui commande ici.
        impacte = _champ(b, "impacte_stock", 1)
        if impacte is not None and int(impacte) == 0:
            ignorees_traca += 1
            continue
        if mid is not None and lid is not None:
            grouped[(int(mid), int(lid))] += 1

    created_by = user.get("email")
    created_by_name = (user.get("nom") or "").strip() or None
    nb_impact = 0
    ecarts: list[dict] = []

    for (mid, lid), nb in grouped.items():
        row = conn.execute(
            "SELECT quantite FROM mp_stock_laize WHERE matiere_id=? AND laize_id=?",
            (mid, lid),
        ).fetchone()
        qte_avant = float(row["quantite"]) if row else 0.0
        qte_theorique = qte_avant - nb
        qte_apres = max(0.0, qte_theorique)
        manquant = round(qte_apres - qte_theorique, 6)  # > 0 si on a planché

        conn.execute(
            """INSERT INTO mp_stock_laize (matiere_id, laize_id, quantite, updated_at, updated_by_name)
               VALUES (?, ?, ?, strftime('%Y-%m-%dT%H:%M:%S','now','localtime'), ?)
               ON CONFLICT(matiere_id, laize_id) DO UPDATE SET
                   quantite=excluded.quantite,
                   updated_at=excluded.updated_at,
                   updated_by_name=excluded.updated_by_name""",
            (mid, lid, qte_apres, created_by_name),
        )
        total_row = conn.execute(
            "SELECT COALESCE(SUM(quantite), 0) AS s FROM mp_stock_laize WHERE matiere_id=?",
            (mid,),
        ).fetchone()
        conn.execute(
            """INSERT OR REPLACE INTO mp_stock (matiere_id, quantite, updated_at, updated_by_name)
               VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%S','now','localtime'), ?)""",
            (mid, float(total_row["s"] or 0), created_by_name),
        )

        note = f"{motif} lot {lot_numero or '?'}"
        if manquant > 0:
            note += (f" - stock insuffisant : {manquant:g} bobine(s) deja consommee(s), "
                     f"quantite plafonnee a 0")
            ecarts.append({"matiere_id": mid, "laize_id": lid, "manquant": manquant})
        conn.execute(
            """INSERT INTO mp_mouvements (
                   matiere_id, type_mouvement, quantite,
                   quantite_avant, quantite_apres,
                   ref_bl, note,
                   emplacement_source, emplacement_dest,
                   created_by, created_by_name, laize_id, prix_eur_m2
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                mid, "sortie", nb,
                qte_avant, qte_apres,
                lot_numero, note,
                None, None,
                created_by, created_by_name,
                lid, None,
            ),
        )
        nb_impact += nb

    return {"nb_bobines_stock": nb_impact, "ecarts": ecarts,
            "bobines_tracabilite": ignorees_traca}


def _archiver_items_reception(conn, reception_id: int, quand: str,
                              qui: Optional[str], motif: Optional[str],
                              item_id: Optional[int] = None) -> int:
    """Déplace les items d'une réception annulée vers leur archive.

    Pourquoi changer de table plutôt que poser un drapeau sur place : une
    vingtaine de requêtes, dans six fichiers, résolvent un code-barres en
    remontant `stock_reception_items`. Un drapeau supposerait qu'elles le lisent
    toutes — en oublier une, c'est laisser un code-barres annulé revendiquer
    l'origine d'une réception qui ne vaut plus. La ligne quitte donc réellement
    le journal des événements, et reste intégralement lisible à côté.

    Rend le nombre de lignes archivées.
    """
    where, params = "reception_id=?", [int(reception_id)]
    if item_id is not None:
        where += " AND id=?"
        params.append(int(item_id))
    conn.execute(
        """INSERT OR REPLACE INTO stock_reception_items_annules
             (id, reception_id, code_barre, scanned_at, matiere_id, laize_id,
              doublon_note, impacte_stock, annule_le, annule_par, motif)
           SELECT id, reception_id, code_barre, scanned_at, matiere_id, laize_id,
                  doublon_note, impacte_stock, ?, ?, ?
             FROM stock_reception_items WHERE """ + where,
        [quand, qui, motif, *params],
    )
    cur = conn.execute("DELETE FROM stock_reception_items WHERE " + where, params)
    return cur.rowcount or 0


@router.delete("/api/stock/receptions/{reception_id}")
def delete_reception(reception_id: int, request: Request, motif: str = ""):
    """Annule une réception : le stock est défalqué, la ligne reste.

    Deux corrections successives sur cette route. La première : elle supprimait
    les lignes sans reprendre les entrées de stock créées à la réception, et
    laissait du stock fantôme — c'est `_defalquer_bobines` qui règle ça, comme
    la suppression bobine par bobine.

    La seconde, celle-ci : elle EFFAÇAIT. Or `stock_reception_items` est le
    journal qui fait preuve d'origine pour la chaîne FSC, et les bobines d'une
    réception supprimée peuvent être déjà montées en production — leur origine
    partait avec. La réception reste donc en base, marquée annulée, et son
    allégation est neutralisée : une vingtaine de requêtes, dans six fichiers,
    remontent d'un code-barres à sa réception pour en lire le claim, et les
    neutraliser à la source vaut mieux que d'espérer les avoir toutes filtrées.
    Les items partent dans leur archive, où ils restent relisibles.
    """
    user = require_stock_write(request)
    qui = (user.get("nom") or user.get("email") or "").strip() or None
    motif = (motif or "").strip()[:200]
    # Une annulation sans raison ne vaut rien en audit : six mois plus tard,
    # personne ne sait si le lot a été refusé, ressaisi ailleurs, ou effacé par
    # erreur. Obligatoire ici, et seulement ici — retirer UNE bobine mal scannée
    # est un geste courant qui a son motif par défaut.
    if not motif:
        raise HTTPException(
            status_code=400,
            detail="Motif d'annulation obligatoire — indiquer pourquoi le lot est annulé.",
        )
    quand = _now_paris().isoformat()
    with get_db() as conn:
        ex = conn.execute(
            "SELECT id, lot_numero, nb_bobines, fournisseur, fsc_type_claim, annulee_le "
            "  FROM stock_receptions WHERE id=?",
            (reception_id,),
        ).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Réception introuvable")
        exd = dict(ex)
        if exd.get("annulee_le"):
            raise HTTPException(
                status_code=409,
                detail="Réception déjà annulée le %s." % str(exd["annulee_le"])[:10],
            )
        bobines = conn.execute(
            "SELECT id, code_barre, matiere_id, laize_id, "
            "       COALESCE(impacte_stock, 1) AS impacte_stock "
            "  FROM stock_reception_items WHERE reception_id=?",
            (reception_id,),
        ).fetchall()
        recap = _defalquer_bobines(
            conn, bobines, exd.get("lot_numero"), user, "Suppression reception"
        )
        # Miroir de la defalque : les bobines encore en stock passent en etat
        # `annulee`, celles deja consommees GARDENT leur reception — c'est elle
        # qui porte l'annulation, et une bobine partie en production ne doit
        # jamais perdre son origine.
        bobines_retirees = _sb.annuler_de_la_reception(
            conn, reception_id, par=qui, motif=motif)
        _archiver_items_reception(conn, reception_id, quand, qui, motif)
        conn.execute(
            """UPDATE stock_receptions
                  SET annulee_le=?, annulee_par=?, motif_annulation=?,
                      fsc_claim_avant_annulation =
                          COALESCE(fsc_claim_avant_annulation, fsc_type_claim),
                      fsc_type_claim='non_fsc',
                      fsc_motif=?
                WHERE id=?""",
            (quand, qui, motif,
             "Réception annulée le %s — l'allégation qu'elle portait ne vaut plus."
             % quand[:10],
             reception_id),
        )
        conn.commit()
    log_action(
        user=user,
        action="DELETE",
        module="stock",
        objet=f"Réception bobines #{reception_id}",
        detail={
            "lot_numero": exd.get("lot_numero"),
            "nb_bobines": exd.get("nb_bobines"),
            "fournisseur": exd.get("fournisseur"),
            "fsc_type_claim": exd.get("fsc_type_claim"),
            "stock_defalque": recap["nb_bobines_stock"],
            "ecarts_stock": recap["ecarts"] or None,
            "bobines_retirees": bobines_retirees,
        },
        ip=request.client.host if request.client else None,
    )
    return {"success": True, "id": reception_id,
            "bobines_retirees": bobines_retirees, **recap}


@router.delete("/api/stock/receptions/{reception_id}/items/{item_id}")
def delete_reception_item(reception_id: int, item_id: int, request: Request,
                          motif: str = ""):
    """Retire UNE bobine d'une réception et défalque le stock correspondant.

    Sert à corriger une bobine scannée par erreur sans avoir à reprendre — puis
    ressaisir — tout le lot. Si c'était la dernière, le lot est annulé : un lot
    à zéro bobine n'a plus d'objet, mais il a existé et sa trace reste.

    Retirer n'efface pas. L'item part dans `stock_reception_items_annules` avec
    qui l'a retiré et pourquoi, et la bobine passe en état `annulee`. Un
    code-barres a pu circuler dans l'atelier avant qu'on s'aperçoive de
    l'erreur ; effacer sa ligne, c'est se priver de l'expliquer.
    """
    user = require_stock_write(request)
    qui = (user.get("nom") or user.get("email") or "").strip() or None
    motif = (motif or "").strip()[:200] or "Bobine scannée par erreur"
    quand = _now_paris().isoformat()
    with get_db() as conn:
        lot = conn.execute(
            "SELECT id, lot_numero, nb_bobines, fournisseur FROM stock_receptions WHERE id=?",
            (reception_id,),
        ).fetchone()
        if not lot:
            raise HTTPException(status_code=404, detail="Réception introuvable")
        bob = conn.execute(
            """SELECT id, code_barre, matiere_id, laize_id,
                      COALESCE(impacte_stock, 1) AS impacte_stock
                 FROM stock_reception_items WHERE id=? AND reception_id=?""",
            (item_id, reception_id),
        ).fetchone()
        if not bob:
            raise HTTPException(status_code=404, detail="Bobine introuvable dans cette réception.")

        recap = _defalquer_bobines(
            conn, [bob], lot["lot_numero"], user, "Suppression bobine"
        )
        _sb.annuler_de_la_reception(conn, reception_id, codes=[bob["code_barre"]],
                                    par=qui, motif=motif)
        _archiver_items_reception(conn, reception_id, quand, qui, motif, item_id=item_id)

        # `nb_bobines` est un compteur dénormalisé : on le recale sur le compte
        # réel plutôt que de faire -1, pour qu'un éventuel décalage se corrige.
        restant = conn.execute(
            "SELECT COUNT(*) AS c FROM stock_reception_items WHERE reception_id=?",
            (reception_id,),
        ).fetchone()["c"]
        lot_supprime = restant == 0
        if lot_supprime:
            # Plus aucune bobine : le lot n'a plus d'objet, mais il a existé.
            # Il est annulé, pas effacé — et son allégation avec.
            conn.execute(
                """UPDATE stock_receptions
                      SET nb_bobines=0, annulee_le=?, annulee_par=?, motif_annulation=?,
                          fsc_claim_avant_annulation =
                              COALESCE(fsc_claim_avant_annulation, fsc_type_claim),
                          fsc_type_claim='non_fsc',
                          fsc_motif=?
                    WHERE id=?""",
                (quand, qui, motif or "Dernière bobine retirée",
                 "Réception vidée de ses bobines le %s — l'allégation ne vaut plus."
                 % quand[:10],
                 reception_id),
            )
        else:
            conn.execute(
                "UPDATE stock_receptions SET nb_bobines=? WHERE id=?",
                (restant, reception_id),
            )
        conn.commit()

    log_action(
        user=user,
        action="DELETE",
        module="stock",
        objet=f"Bobine {bob['code_barre']} (réception #{reception_id})",
        detail={
            "lot_numero": lot["lot_numero"],
            "code_barre": bob["code_barre"],
            "matiere_id": bob["matiere_id"],
            "laize_id": bob["laize_id"],
            "stock_defalque": recap["nb_bobines_stock"],
            "ecarts_stock": recap["ecarts"] or None,
            "lot_supprime": lot_supprime,
            "bobines_restantes": restant,
        },
        ip=request.client.host if request.client else None,
    )
    return {
        "success": True,
        "id": item_id,
        "reception_id": reception_id,
        "bobines_restantes": restant,
        "lot_supprime": lot_supprime,
        **recap,
    }


# ── Bobines : l'inventaire d'objets ───────────────────────────────
#
# `mp_stock_laize` reste LE compteur de stock ; ces routes ne l'écrivent jamais.
# Elles lisent et corrigent l'inventaire d'objets qui vit à côté, et
# `/coherence` dit quand les deux ne se racontent plus la même histoire.


@router.get("/api/stock/bobines")
def bobines_lister(request: Request, matiere_id: int = 0, laize_id: int = 0,
                   etat: str = "stock", q: str = "", reception_id: int = 0,
                   no_dossier: str = "", limit: int = 200, offset: int = 0):
    """Bobines en stock, filtrées.

    `etat` vide ou `tous` rend les trois états. Le total et le métrage portent
    sur le filtre entier, pas sur la page : un magasinier qui lit « 200 bobines »
    en ayant 340 sous les yeux ne s'en aperçoit jamais.
    """
    require_stock(request)
    etat = (etat or "").strip().lower()
    if etat in ("", "tous", "all"):
        etat = None
    try:
        limit = max(1, min(int(limit), 1000))
        offset = max(0, int(offset))
    except (TypeError, ValueError):
        limit, offset = 200, 0
    with get_db() as conn:
        try:
            return _sb.lister(
                conn,
                matiere_id=int(matiere_id) or None,
                laize_id=int(laize_id) or None,
                etat=etat,
                q=(q or "").strip() or None,
                reception_id=int(reception_id) or None,
                no_dossier=(no_dossier or "").strip() or None,
                limit=limit, offset=offset,
            )
        except ValueError as e:
            raise HTTPException(400, str(e)) from None


@router.get("/api/stock/bobines/coherence")
def bobines_coherence(request: Request, matiere_id: int = 0):
    """Écart entre le compteur `mp_stock_laize` et le nombre de bobines.

    Constat, jamais correction : un écart peut vouloir dire une bobine sortie
    sans être désignée, une entrée comptée deux fois, ou un stock ajusté à la
    main — et seul le magasin sait laquelle des trois.
    """
    require_stock(request)
    with get_db() as conn:
        return _sb.coherence(conn, matiere_id=int(matiere_id) or None)


@router.get("/api/stock/bobines/code/{code_barre}")
def bobine_par_code(code_barre: str, request: Request):
    """Ce que MySifa sait d'une bobine tenue en main, par son code-barres.

    Ouvert aux rôles du traceur en plus de MyStock : c'est au poste qu'on a la
    bobine dans les mains, et refuser la réponse là où la question se pose
    reviendrait à faire retaper le fournisseur de mémoire — précisément ce que
    `origine_bobine.py` a été écrit pour arrêter.
    """
    user = get_current_user(request)
    if not user_has_app_access(user, "stock") and \
            (user.get("role") or "") not in ROLES_TRACA_VIEWER:
        raise HTTPException(403, "Accès non autorisé.")

    code = _sb.normaliser_code(code_barre)
    with get_db() as conn:
        res = _sb.lister(conn, q=code, etat=None, limit=5)
        bobine = next((b for b in res["items"] if b["code_barre"] == code), None)
        if not bobine:
            # Pas une erreur : un code inconnu de l'inventaire d'objets peut
            # très bien figurer dans le journal de réception (bobines d'avant
            # la mise en service) ou n'avoir jamais été reçu ici.
            origine = _origine_bobine_reception(conn, code)
            return {"trouvee": False, "code_barre": code, "reception": origine}
        dossiers = [r["no_dossier"] for r in conn.execute(
            """SELECT DISTINCT no_dossier FROM fab_matieres_utilisees
                WHERE UPPER(code_barre)=? AND no_dossier IS NOT NULL
                ORDER BY no_dossier""", (code,)).fetchall()]
        bobine["dossiers_scannes"] = dossiers
        return {"trouvee": True, **bobine}


def _origine_bobine_reception(conn, code: str) -> Optional[dict]:
    """Réception d'un code présent dans le journal mais pas dans l'inventaire."""
    row = conn.execute(
        """SELECT sr.id, sr.lot_numero, sr.fournisseur, sr.created_at,
                  sr.fsc_type_claim
             FROM stock_reception_items i
             JOIN stock_receptions sr ON sr.id = i.reception_id
            WHERE UPPER(i.code_barre) = ?
            ORDER BY i.id DESC LIMIT 1""",
        (code,),
    ).fetchone()
    return dict(row) if row else None


@router.patch("/api/stock/bobines/{bobine_id}")
async def bobine_corriger(bobine_id: int, request: Request):
    """Corrige une bobine : métrage, état, matière, laize, lot, note.

    Le métrage corrigé à la main devient `metrage_origine = 'saisie'` — un
    chiffre mesuré au magasin n'est ni celui de la packing list ni le standard,
    et l'écran doit pouvoir le dire.
    """
    user = require_stock_write(request)
    body = await request.json()
    with get_db() as conn:
        b = conn.execute("SELECT * FROM stock_bobines WHERE id=?", (bobine_id,)).fetchone()
        if not b:
            raise HTTPException(404, "Bobine introuvable.")

        # L'allegation FSC n'est pas une propriete de la bobine : elle vient de
        # sa RECEPTION, et se corrige la. La liste des champs acceptes plus bas
        # l'excluait deja, mais en silence — un appel ignore fait croire qu'il a
        # marche, et c'est comme ca qu'on decouvre six mois plus tard qu'un
        # script "corrigeait" des claims sans rien ecrire. On refuse, en disant
        # ou aller.
        interdits = [c for c in ("reception_id", "fsc_type_claim", "certificat_fsc",
                                 "fsc_source", "fsc_reception_id", "code_barre",
                                 "annulee_le", "annulee_par")
                     if c in body]
        if interdits:
            raise HTTPException(
                409,
                "Champ non modifiable sur une bobine : %s. L'allégation FSC et la "
                "réception d'origine se corrigent sur la réception, jamais bobine "
                "par bobine." % ", ".join(interdits),
            )

        maj, args, detail = [], [], {}

        if "etat" in body:
            etat = (body.get("etat") or "").strip()
            if etat not in _sb.ETATS:
                raise HTTPException(400, "État invalide — stock, consommee ou rebut.")
            maj.append("etat=?")
            args.append(etat)
            detail["etat"] = [b["etat"], etat]
            if etat == _sb.ETAT_CONSOMMEE:
                maj.append("consomme_at=COALESCE(consomme_at, ?)")
                args.append(datetime.now().isoformat(timespec="seconds"))
            else:
                maj.append("consomme_at=NULL")

        if "metrage_restant" in body:
            v = body.get("metrage_restant")
            if v in (None, ""):
                maj.append("metrage_restant=NULL")
                detail["metrage_restant"] = [b["metrage_restant"], None]
            else:
                try:
                    m = float(str(v).replace(",", "."))
                except (TypeError, ValueError):
                    raise HTTPException(400, "Métrage invalide.") from None
                if m < 0:
                    raise HTTPException(400, "Métrage invalide — valeur positive attendue.")
                maj += ["metrage_restant=?", "metrage_origine=?"]
                args += [m, _sb.ORIGINE_SAISIE]
                detail["metrage_restant"] = [b["metrage_restant"], m]

        for champ in ("matiere_id", "laize_id"):
            if champ in body:
                v = body.get(champ)
                if v in (None, ""):
                    maj.append("%s=NULL" % champ)
                    detail[champ] = [b[champ], None]
                else:
                    try:
                        iv = int(v)
                    except (TypeError, ValueError):
                        raise HTTPException(400, "%s invalide." % champ) from None
                    maj.append("%s=?" % champ)
                    args.append(iv)
                    detail[champ] = [b[champ], iv]

        for champ in ("lot_fournisseur", "note"):
            if champ in body:
                v = (str(body.get(champ) or "")).strip() or None
                maj.append("%s=?" % champ)
                args.append(v)
                detail[champ] = [b[champ], v]

        if not maj:
            raise HTTPException(400, "Rien à corriger.")

        maj.append("updated_at=?")
        args.append(datetime.now().isoformat(timespec="seconds"))
        args.append(bobine_id)
        conn.execute("UPDATE stock_bobines SET %s WHERE id=?" % ", ".join(maj), args)
        conn.commit()
        apres = dict(conn.execute(
            "SELECT * FROM stock_bobines WHERE id=?", (bobine_id,)).fetchone())

    log_action(
        user=user, action="UPDATE", module="stock",
        objet=f"Bobine {b['code_barre']}", detail=detail,
        ip=request.client.host if request.client else None,
    )
    return {"success": True, "bobine": apres}


# ── Packing list : entrer un lot de bobines sans le scanner ───────
#
# Le magasin ne scannera pas 48 bobines une par une quand le fournisseur en
# livre la liste. Cet import EST donc l'entrée de stock, au même titre qu'un
# scan — et il apporte en plus ce que le scan ne peut pas donner : le métrage
# réel bobine par bobine (17 700 à 18 200 m sur une même référence, relevé sur
# PZH260486) et la laize de chacune.
#
# Un scan ultérieur d'une de ces bobines RATTACHE et n'ajoute rien : c'est la
# règle du 04/09, et c'est `stock_bobines.creer()` qui la tient. Seules les
# bobines réellement CRÉÉES comptent dans le mouvement d'entrée.


def _packing_fournisseur_de_la_reception(conn, reception_id):
    if not reception_id:
        return None, None
    r = conn.execute(
        "SELECT fournisseur_id, fournisseur FROM stock_receptions WHERE id=?",
        (int(reception_id),),
    ).fetchone()
    if not r:
        raise HTTPException(404, "Réception introuvable.")
    return r["fournisseur_id"], r["fournisseur"]


@router.post("/api/stock/packing-list/analyser")
async def packing_list_analyser(
    request: Request,
    file: UploadFile = File(...),
    fournisseur_id: Optional[int] = Form(None),
    fournisseur: Optional[str] = Form(None),
    reception_id: Optional[int] = Form(None),
    mapping: Optional[str] = Form(None),
):
    """Lit le fichier et PROPOSE une correspondance de colonnes.

    Rien n'est écrit ici. La réponse porte les en-têtes trouvés, un aperçu, la
    correspondance proposée et le résultat de l'extraction avec cette
    correspondance — pour que l'écran montre les bobines telles qu'elles
    entreraient avant que quiconque ait validé.

    `mapping` (JSON) permet de rejouer l'extraction avec une correspondance
    corrigée à la main, sans rien enregistrer.
    """
    require_stock_write(request)
    contenu = await file.read()
    nom_fichier = file.filename or "packing-list.xlsx"
    try:
        grille = _pl.lire_fichier(contenu, nom_fichier)
        analyse = _pl.analyser(grille)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None

    with get_db() as conn:
        f_id, f_nom = fournisseur_id, (fournisseur or "").strip() or None
        if reception_id and not (f_id or f_nom):
            f_id, f_nom = _packing_fournisseur_de_la_reception(conn, reception_id)
        memorise = _pl.profil(conn, f_id, f_nom)

    choisi = None
    origine_mapping = "proposition"
    if mapping:
        try:
            choisi = json.loads(mapping)
            origine_mapping = "saisi"
        except (TypeError, ValueError):
            raise HTTPException(400, "Correspondance de colonnes illisible.") from None
    elif memorise and memorise.get("code") in analyse["entetes"]:
        # Le profil ne s'applique que si ses colonnes existent encore dans le
        # fichier. Un fournisseur qui change son format doit rouvrir la
        # question, pas voir son ancien profil appliqué en silence.
        choisi = memorise
        origine_mapping = "profil"
    if not choisi:
        choisi = analyse["proposition"]

    try:
        extraction = _pl.extraire(grille, choisi)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None

    return {
        "fichier": nom_fichier,
        "entetes": analyse["entetes"],
        "entete_ligne": analyse["entete_ligne"],
        "nb_lignes_fichier": analyse["nb_lignes"],
        "apercu": analyse["apercu"],
        "proposition": analyse["proposition"],
        "mapping": choisi,
        "mapping_origine": origine_mapping,
        "profil_memorise": memorise,
        "fournisseur_id": f_id,
        "fournisseur": f_nom,
        **extraction,
    }


@router.post("/api/stock/packing-list/importer")
async def packing_list_importer(request: Request):
    """Enregistre les bobines de la liste — tracabilite, PAS de mouvement de stock.

    Arbitrage d'Eugene du 09/09/2026, et il corrige une erreur de conception
    de la premiere version. Une packing list arrive AVANT ou AVEC la
    marchandise, et le stock, lui, est deja alimente par les receptions RVGI :
    compter les deux, c'est compter deux fois. L'import de PZH260443 l'a
    montre le jour meme — le compteur de la glassine 60 g est passe de 394 a
    442 bobines sans qu'un gramme de matiere de plus soit arrive dans l'allee.

    Ce que fait donc cet import : il cree les OBJETS (une bobine = un
    code-barres, sa laize, son metrage, son lot fournisseur) et les rattache a
    un lot de reception. C'est ce qui sert au litige fournisseur, a l'audit FSC
    et a la designation des bobines consommees. Le COMPTEUR, lui, ne bouge pas.

    Les lignes ecrites portent `impacte_stock = 0` : c'est ce drapeau que lit
    la suppression, pour ne pas defalquer un stock qui n'a jamais ete ajoute.

    Body : { matiere_id, lignes[], reception_id? | fournisseur?, fichier?,
             mapping?, memoriser? }

    Les lignes sont celles que l'écran a montrées et que l'utilisateur a
    validées — pas celles qu'on recalculerait. Même principe que le déstockage
    de production : ce qu'un humain a vu et confirmé fait foi.
    """
    user = require_stock_write(request)
    body = await request.json()

    try:
        matiere_id = int(body.get("matiere_id"))
    except (TypeError, ValueError):
        raise HTTPException(400, "Matière obligatoire pour un import de liste.") from None
    lignes = body.get("lignes")
    if not isinstance(lignes, list) or not lignes:
        raise HTTPException(400, "Aucune bobine à importer.")

    nom_fichier = (body.get("fichier") or "").strip()[:120] or None
    reception_id = body.get("reception_id")
    reception_id = int(reception_id) if reception_id not in (None, "", 0) else None
    fournisseur_saisi = (body.get("fournisseur") or "").strip() or None
    try:
        fournisseur_id_saisi = int(body.get("fournisseur_id") or 0) or None
    except (TypeError, ValueError):
        fournisseur_id_saisi = None

    # La certification n'a pas de valeur par défaut raisonnable. La première
    # version de cet import créait le lot en `non_fsc` sans jamais poser la
    # question : 48 bobines certifiées sont entrées en « Non FSC », et comme le
    # scan de production lit le claim de LA RÉCEPTION, elles ressortaient
    # « Non certifié » au pied de la machine. Une bobine certifiée déclarée
    # non certifiée, c'est une perte sèche de matière FSC — la corriger après
    # coup suppose que quelqu'un s'en aperçoive.
    fsc_type_claim = _parse_fsc_type_claim(body.get("fsc_type_claim"), "non_fsc")
    certificat_fsc = (body.get("certificat_fsc") or "").strip() or None
    if fsc_type_claim != "non_fsc" and not certificat_fsc:
        raise HTTPException(
            400, "Certificat FSC requis pour une réception certifiée FSC.")

    # Le numéro de lot se SAISIT quand on veut. MySifa sait en fabriquer un
    # (LOT-date-heure-FOURN-FSC) et c'est le défaut, mais un magasin qui suit
    # déjà ses livraisons sous le numéro du fournisseur — « PZH260486 » sur la
    # première liste reçue — n'a aucune raison d'en apprendre un second.
    lot_saisi = (body.get("lot_numero") or "").strip()[:60] or None

    now_dt = _now_paris()
    now = now_dt.isoformat()

    with get_db() as conn:
        mp = conn.execute(
            "SELECT id, categorie, reference FROM matieres_premieres WHERE id=? AND actif=1",
            (matiere_id,),
        ).fetchone()
        if not mp:
            raise HTTPException(404, "Matière introuvable ou inactive.")
        if not _mp_is_laizee(mp["categorie"]):
            raise HTTPException(
                400,
                "Import de liste réservé aux matières laizées "
                "(frontal, glassine, complexe).",
            )

        created_by = user.get("email")
        created_by_name = _resolve_created_by_name(conn, user)

        # ── Destination : une réception existante, ou un lot créé ici ──
        # Une réception existante garde l'allégation qu'elle porte déjà : elle a
        # été jugée à sa création, ce n'est pas un import de liste qui la rejuge.
        fsc_motif = None
        if reception_id:
            rec = conn.execute(
                "SELECT id, lot_numero, fournisseur, fournisseur_id, "
                "       nb_bobines, rvgi_qte_attendue "
                "  FROM stock_receptions WHERE id=?", (reception_id,),
            ).fetchone()
            if not rec:
                raise HTTPException(404, "Réception introuvable.")
            lot_numero = rec["lot_numero"]
            fournisseur = rec["fournisseur"] or fournisseur_saisi
            fournisseur_id = rec["fournisseur_id"] or fournisseur_id_saisi
            qte_attendue = rec["rvgi_qte_attendue"]
        else:
            fournisseur = fournisseur_saisi
            fournisseur_id, f_row = _resoudre_fournisseur_reception(
                conn, fournisseur, fournisseur_id_saisi)
            verdict = _verdict_certificat_reception(f_row, now_dt.date())
            # Même verrou qu'à la réception scannée : sous chaîne de contrôle,
            # l'allégation vient du registre. Une liste de colisage sans bon de
            # livraison rattaché n'en porte donc aucune — ce qui est exact : il
            # n'y a rien, dans un packing list seul, qui démontre une allégation.
            fsc = _claim_reception(
                conn, date_reception=now_dt.date().isoformat(),
                fournisseur_id=fournisseur_id, num_bl=None, lif_id=None,
                claim_demande=fsc_type_claim, certificat_demande=certificat_fsc)
            fsc_type_claim = fsc["claim"]
            certificat_fsc = fsc["certificat"] or (
                certificat_fsc if fsc["source"] != "registre" else None)
            fsc_motif = fsc["motif"]
            lot_numero = lot_saisi or _build_lot_numero(fournisseur, now_dt, fsc_type_claim)
            if lot_saisi:
                # Un numéro déjà pris désignerait deux livraisons différentes
                # sous la même étiquette : refusé plutôt que fusionné en
                # silence. Pour ajouter à une réception existante, le
                # sélecteur de réception est là pour ça.
                deja = conn.execute(
                    "SELECT id FROM stock_receptions WHERE lot_numero = ?",
                    (lot_numero,)).fetchone()
                if deja:
                    raise HTTPException(
                        400,
                        "Le lot « %s » existe déjà (réception #%s). Choisir un "
                        "autre numéro, ou sélectionner cette réception comme "
                        "destination." % (lot_numero, deja["id"]))
            cur = conn.execute(
                """INSERT INTO stock_receptions
                   (created_at, created_by, created_by_name, note, nb_bobines,
                    fournisseur, fournisseur_id, fsc_type_claim, certificat_fsc,
                    lot_numero, certificat_valide, certificat_expiration,
                    certificat_note, fsc_source, fsc_motif)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (now, created_by, created_by_name,
                 ("Packing list %s" % nom_fichier) if nom_fichier else "Packing list",
                 0, fournisseur, fournisseur_id, fsc_type_claim, certificat_fsc,
                 lot_numero,
                 verdict.get("statut"), verdict.get("expiration"), verdict.get("libelle"),
                 fsc["source"], fsc["motif"]),
            )
            reception_id = cur.lastrowid
            qte_attendue = None

        creees, rattachees, refusees = [], [], []
        par_laize: dict = {}

        for li in lignes:
            code = _sb.normaliser_code((li or {}).get("code_barre"))
            if not code:
                refusees.append({"motif": "code-barres vide"})
                continue
            try:
                laize_mm = float(str(li.get("laize_mm")).replace(",", "."))
            except (TypeError, ValueError):
                refusees.append({"code_barre": code,
                                 "motif": "laize absente — obligatoire pour une matière laizée"})
                continue
            try:
                metrage = float(str(li.get("metrage_m")).replace(",", "."))
                metrage = metrage if metrage > 0 else None
            except (TypeError, ValueError):
                metrage = None

            laize_id = _upsert_laize_valeur_mm(conn, laize_mm)
            _ensure_matiere_laize_link(conn, matiere_id, laize_id)

            res_b = _sb.creer(
                conn,
                code_barre=code,
                matiere_id=matiere_id,
                laize_id=laize_id,
                reception_id=reception_id,
                lot_fournisseur=(li.get("lot_fournisseur") or None),
                metrage=metrage,
                metrage_origine=_pl_origine_metrage(metrage),
                source=_sb.SOURCE_LISTE,
                auteur=created_by_name,
            )
            if res_b["cree"]:
                creees.append(code)
                par_laize[laize_id] = par_laize.get(laize_id, 0) + 1
                # Le journal de réception reçoit la bobine comme un scan en
                # reçoit une : c'est lui que lisent le traceur et la chaîne
                # FSC, et une bobine déclarée par le fournisseur est une
                # origine au moins aussi démontrée qu'un code douchette.
                conn.execute(
                    """INSERT INTO stock_reception_items
                       (reception_id, code_barre, scanned_at, matiere_id, laize_id,
                        doublon_note, impacte_stock)
                       VALUES (?, ?, ?, ?, ?, ?, 0)""",
                    (reception_id, code, now, matiere_id, laize_id,
                     ("Packing list %s" % nom_fichier) if nom_fichier else "Packing list"),
                )
            else:
                rattachees.append(code)

        if not creees and not rattachees:
            raise HTTPException(400, "Aucune bobine exploitable dans cette liste.")

        # AUCUN mouvement de stock ici : voir la docstring. On rend quand
        # meme la repartition par laize, parce qu'un magasinier qui vient de
        # deposer 48 bobines veut voir ou elles sont tombees — et parce que
        # c'est exactement ce qu'il faudra retrouver le jour ou le Br RVGI
        # arrivera, pour verifier que les deux racontent la meme livraison.
        repartition = []
        for laize_id, nb in par_laize.items():
            lz = conn.execute(
                "SELECT label, valeur_mm FROM mp_laizes WHERE id=?", (laize_id,)
            ).fetchone()
            repartition.append({
                "laize_id": laize_id,
                "laize_label": (lz["label"] if lz else None),
                "laize_mm": (lz["valeur_mm"] if lz else None),
                "nb_bobines": nb,
            })
        repartition.sort(key=lambda x: (x["laize_mm"] is None, x["laize_mm"] or 0))

        conn.execute(
            "UPDATE stock_receptions SET nb_bobines = "
            "  (SELECT COUNT(*) FROM stock_reception_items WHERE reception_id=?) "
            "WHERE id=?",
            (reception_id, reception_id),
        )

        if body.get("memoriser") and body.get("mapping"):
            try:
                _pl.enregistrer_profil(
                    conn,
                    fournisseur_id=fournisseur_id,
                    fournisseur_nom=fournisseur,
                    mapping=body["mapping"],
                    fichier=nom_fichier,
                    auteur=created_by_name,
                )
            except sqlite3.Error:
                # Mémoriser le format est un confort ; rater cette écriture ne
                # doit pas annuler une entrée de stock qui, elle, est juste.
                pass

        conn.commit()

    log_action(
        user=user, action="CREATE", module="stock",
        objet="Packing list — réception #%s" % reception_id,
        detail={
            "fichier": nom_fichier,
            "matiere_id": matiere_id,
            "matiere_ref": mp["reference"],
            "lot_numero": lot_numero,
            "bobines_creees": len(creees),
            "bobines_rattachees": len(rattachees),
            "refusees": len(refusees),
            "fsc_type_claim": fsc_type_claim,
            "fsc_motif": fsc_motif,
            "stock": "inchange (tracabilite)",
        },
        ip=request.client.host if request.client else None,
    )

    return {
        "success": True,
        "reception_id": reception_id,
        "lot_numero": lot_numero,
        "bobines_creees": len(creees),
        "bobines_rattachees": len(rattachees),
        "refusees": refusees,
        # Dit explicitement ce qui n'a PAS eu lieu : l'ecran doit pouvoir
        # ecrire « stock inchange » plutot que laisser croire a une entree.
        "stock_modifie": False,
        "fsc_type_claim": fsc_type_claim,
        "fsc_motif": fsc_motif,
        "repartition": repartition,
        "mouvements": [],
        # Comparaison affichée, jamais bloquante : l'ERP annonce une quantité
        # dans son unité, la liste compte des bobines. Les deux peuvent
        # légitimement différer — c'est l'écart qui mérite un coup d'œil.
        "qte_attendue_erp": qte_attendue,
    }


def _pl_origine_metrage(metrage) -> Optional[str]:
    """Le métrage d'une liste vient de la liste ; son absence n'invente rien."""
    return _sb.ORIGINE_LISTE if metrage else None


@router.get("/api/stock/packing-list/profils")
def packing_list_profils(request: Request):
    """Formats de packing list déjà validés, un par fournisseur."""
    require_stock(request)
    with get_db() as conn:
        rows = conn.execute(
            """SELECT p.*, f.nom AS fournisseur_annuaire
                 FROM stock_packing_profils p
                 LEFT JOIN fournisseurs_fsc f ON f.id = p.fournisseur_id
                ORDER BY COALESCE(f.nom, p.fournisseur_nom) COLLATE NOCASE"""
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


# ── Référentiel produits (référence + unité de vente) ─────────────

_REF_HEADER_KEYS = frozenset({
    "reference", "référence", "ref", "ref produit", "référence produit",
    "reference produit", "code", "code produit",
})
_UNITE_HEADER_KEYS = frozenset({
    "unite", "unité", "unite de vente", "unité de vente", "uv", "unité vente",
    "unite vente", "unit",
})
_DES_HEADER_KEYS = frozenset({
    "designation", "désignation", "description", "libelle", "libellé",
})


def _norm_header(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def _map_produits_import_columns(df: pd.DataFrame) -> tuple[Optional[str], Optional[str], Optional[str]]:
    ref_col = unite_col = des_col = None
    for col in df.columns:
        key = _norm_header(col)
        if key in _REF_HEADER_KEYS:
            ref_col = col
        elif key in _UNITE_HEADER_KEYS:
            unite_col = col
        elif key in _DES_HEADER_KEYS:
            des_col = col
    if ref_col is None and len(df.columns) >= 1:
        ref_col = df.columns[0]
    if unite_col is None and len(df.columns) >= 2:
        for col in df.columns:
            if col != ref_col:
                unite_col = col
                break
    return ref_col, unite_col, des_col


def _parse_produits_import_df(df: pd.DataFrame) -> list[dict]:
    ref_col, unite_col, des_col = _map_produits_import_columns(df)
    if not ref_col or not unite_col:
        raise HTTPException(
            400,
            "Colonnes introuvables : le fichier doit contenir au minimum « référence » et « unité de vente ».",
        )
    rows: list[dict] = []
    seen_refs: set[str] = set()
    for idx, row in df.iterrows():
        line = int(idx) + 2
        ref_raw = row.get(ref_col)
        unite_raw = row.get(unite_col)
        des_raw = row.get(des_col) if des_col else None
        ref = "" if pd.isna(ref_raw) else canoniser_reference_produit(ref_raw)
        unite = "" if pd.isna(unite_raw) else str(unite_raw).strip()
        designation = ""
        if des_raw is not None and not pd.isna(des_raw):
            designation = str(des_raw).strip()
        if not ref and not unite:
            continue
        if not ref:
            rows.append({
                "line": line, "reference": "", "unite": unite, "designation": designation,
                "action": "error", "message": "Référence manquante",
            })
            continue
        if not unite:
            rows.append({
                "line": line, "reference": ref, "unite": "", "designation": designation,
                "action": "error", "message": "Unité de vente manquante",
            })
            continue
        if ref in seen_refs:
            rows.append({
                "line": line, "reference": ref, "unite": unite, "designation": designation,
                "action": "error", "message": "Référence en double dans le fichier",
            })
            continue
        seen_refs.add(ref)
        rows.append({
            "line": line, "reference": ref, "unite": unite, "designation": designation,
            "action": "pending", "message": "",
        })
    return rows


def _enrich_produits_import_preview(conn, rows: list[dict]) -> dict:
    stats = {"create": 0, "update": 0, "unchanged": 0, "error": 0}
    for r in rows:
        if r["action"] == "error":
            stats["error"] += 1
            continue
        existing = conn.execute(
            "SELECT id, unite, designation FROM produits WHERE reference=?",
            (r["reference"],),
        ).fetchone()
        if not existing:
            r["action"] = "create"
            r["message"] = "Nouvelle référence"
            stats["create"] += 1
        else:
            old_u = (existing["unite"] or "").strip()
            old_d = (existing["designation"] or "").strip()
            new_d = (r["designation"] or "").strip() or old_d or r["reference"]
            if old_u == r["unite"] and (not r["designation"] or old_d == new_d):
                r["action"] = "unchanged"
                r["message"] = "Déjà à jour"
                stats["unchanged"] += 1
            else:
                r["action"] = "update"
                r["message"] = "Mise à jour unité / désignation"
                stats["update"] += 1
    return stats


def _apply_produits_import_row(conn, r: dict, now: str) -> str:
    ref = r["reference"]
    unite = r["unite"]
    des = (r.get("designation") or "").strip() or ref
    existing = conn.execute("SELECT id FROM produits WHERE reference=?", (ref,)).fetchone()
    if existing:
        conn.execute(
            "UPDATE produits SET unite=?, designation=?, updated_at=? WHERE id=?",
            (unite, des, now, existing["id"]),
        )
        return "update"
    conn.execute(
        "INSERT INTO produits (reference, designation, description, unite, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?)",
        (ref, des, "", unite, now, now),
    )
    return "create"


# ── Matières premières ────────────────────────────────────────────
# ── Réglages d'atelier MyStock (table clé/valeur `stock_config`) ──────────
# Aucune valeur métier n'est écrite en dur : le code lit un réglage, il ne le
# contient pas. Un nouveau réglage = une entrée dans _STOCK_CONFIG_DEFAUTS + un
# champ dans Paramètres, rien d'autre.

_STOCK_CONFIG_DEFAUTS: dict[str, float] = {
    # Perte de coupe sur un tube de mandrin (%) : chutes de début et de fin de
    # tube. Retirée de la longueur du tube avant de compter les mandrins.
    "mandrin_perte_coupe_pct": 10.0,
}


def stock_config_float(conn, cle: str) -> float:
    """Réglage numérique de `stock_config`, avec repli sur la valeur par défaut.

    Tolère l'absence de la table : une base qui n'a pas encore joué la migration
    doit continuer à répondre, avec les valeurs par défaut.
    """
    defaut = _STOCK_CONFIG_DEFAUTS.get(cle, 0.0)
    try:
        row = conn.execute(
            "SELECT valeur FROM stock_config WHERE cle=? LIMIT 1", (cle,)
        ).fetchone()
    except Exception:
        return defaut
    if not row or row["valeur"] in (None, ""):
        return defaut
    try:
        return float(str(row["valeur"]).replace(",", "."))
    except (TypeError, ValueError):
        return defaut


# ─────────────────────────────────────────────────────────────────────────
# Mouvement de matière première réutilisable
#
# `mouvement_matiere_premiere` (l'endpoint) fait beaucoup : conversion d'unité
# de saisie, prix moyen pondéré, audit. Le déstockage de production n'a besoin
# que du cœur — bouger le stock et écrire au journal — mais il en a besoin
# depuis un autre module, dans une transaction qu'il contrôle (une production
# déstocke cinq matières : soit les cinq passent, soit aucune).
# ─────────────────────────────────────────────────────────────────────────


def appliquer_mouvement_mp(
    conn: sqlite3.Connection,
    user: dict,
    matiere_id: int,
    type_mvt: str,
    quantite: float,
    *,
    laize_id: Optional[int] = None,
    note: Optional[str] = None,
    planning_entry_id: Optional[int] = None,
    no_dossier: Optional[str] = None,
    annule_mouvement_id: Optional[int] = None,
    of_import_id: Optional[int] = None,
    fiche_id: Optional[int] = None,
    autoriser_negatif: bool = False,
    rendre_au_plus: Optional[float] = None,
) -> dict:
    """Applique une entrée ou une sortie sur une matière et journalise.

    Ne committe pas : l'appelant maîtrise sa transaction.

    `autoriser_negatif` existe pour le déstockage de production : la matière a
    réellement été consommée. Refuser de l'enregistrer parce que le stock
    théorique est déjà à zéro rendrait le stock plus faux, pas moins — on
    enregistre, et c'est l'écart négatif qui alerte.

    `of_import_id` et `fiche_id` disent sur QUELS documents la quantité a été
    calculée. Le mouvement portait déjà son dossier, mais un dossier change
    d'OF et une fiche est modifiable : sans ces deux clés, un stock faux ne
    remonte à rien. Avec elles, le journal des valeurs
    (`documents_valeurs_historique`) raconte le reste.

    `rendre_au_plus` borne ce qu'une ENTRÉE de retour remet en stock. Une
    sortie de production écrite au-delà du stock s'arrête à zéro : elle n'a
    retiré du rayon que ce qui s'y trouvait. La corriger ou l'annuler ne doit
    rendre que cette part-là — rendre la quantité déclarée faisait apparaître
    du stock qui n'a jamais existé (fiche 262, +2,92 bobines, 30/11/2026). Le
    mouvement garde la quantité déclarée, pour que le net du dossier tombe
    juste ; `quantite_avant` / `quantite_apres` disent ce que le stock a
    réellement fait.
    """
    if type_mvt not in ("entree", "sortie"):
        raise HTTPException(400, "Type de mouvement non géré ici.")
    if quantite <= 0:
        raise HTTPException(400, "Quantité doit être positive.")

    mp = conn.execute(
        "SELECT id, categorie FROM matieres_premieres WHERE id=?", (matiere_id,)
    ).fetchone()
    if not mp:
        raise HTTPException(404, "Matière non trouvée.")

    unite = _mp_unite_gestion(mp["categorie"])
    laizee = _mp_is_laizee(mp["categorie"])
    nom = _resolve_created_by_name(conn, user)

    if laizee:
        if laize_id is None:
            raise HTTPException(400, "Laize obligatoire pour cette catégorie.")
        ligne = conn.execute(
            "SELECT quantite FROM mp_stock_laize WHERE matiere_id=? AND laize_id=?",
            (matiere_id, laize_id),
        ).fetchone()
    else:
        ligne = conn.execute(
            "SELECT quantite FROM mp_stock WHERE matiere_id=?", (matiere_id,)
        ).fetchone()
    avant = float(ligne["quantite"]) if ligne else 0.0
    effet = quantite
    if type_mvt == "entree" and rendre_au_plus is not None:
        effet = min(quantite, max(0.0, float(rendre_au_plus)))
    # Arrondi à 6 décimales : sans lui, sortir puis rendre 0,672 laisse un
    # reliquat de 1e-16 qui fait passer un stock nul pour négatif.
    apres = round(avant + effet if type_mvt == "entree" else avant - quantite, 6)
    # Seule une SORTIE peut être refusée pour stock insuffisant. Une entrée
    # rapproche toujours le stock de zéro : la refuser parce que le stock reste
    # négatif après elle bloquait l'annulation d'un déstockage de production
    # (écrit avec autoriser_negatif) — on ne pouvait plus rendre la matière.
    if type_mvt == "sortie" and apres < 0 and not autoriser_negatif:
        raise HTTPException(400, f"Stock insuffisant — stock actuel : {avant:g} {unite}.")
    # Un stock ne peut pas être négatif (arbitrage du 13/10/2026). Une sortie
    # autorisée au-delà du stock (déstockage de production) est enregistrée
    # pour sa quantité réelle dans le mouvement, mais le stock s'arrête à zéro :
    # la matière manquante n'était pas en rayon, elle ne se doit à personne.
    if apres < 0:
        apres = 0.0

    if laizee:
        conn.execute(
            """INSERT INTO mp_stock_laize (matiere_id, laize_id, quantite, updated_at, updated_by_name)
               VALUES (?,?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)
               ON CONFLICT(matiere_id, laize_id) DO UPDATE SET
                 quantite=excluded.quantite, updated_at=excluded.updated_at,
                 updated_by_name=excluded.updated_by_name""",
            (matiere_id, laize_id, apres, nom),
        )
        total = conn.execute(
            "SELECT COALESCE(SUM(quantite), 0) AS s FROM mp_stock_laize WHERE matiere_id=?",
            (matiere_id,),
        ).fetchone()
        conn.execute(
            """INSERT OR REPLACE INTO mp_stock(matiere_id, quantite, updated_at, updated_by_name)
               VALUES (?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)""",
            (matiere_id, float(total["s"] or 0), nom),
        )
    else:
        conn.execute(
            """INSERT OR REPLACE INTO mp_stock(matiere_id, quantite, updated_at, updated_by_name)
               VALUES (?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)""",
            (matiere_id, apres, nom),
        )

    cur = conn.execute(
        """INSERT INTO mp_mouvements (
               matiere_id, type_mouvement, quantite, quantite_avant, quantite_apres,
               note, created_by, created_by_name, laize_id,
               planning_entry_id, no_dossier, annule_mouvement_id,
               of_import_id, fiche_id
           ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (matiere_id, type_mvt, quantite, avant, apres, note,
         user.get("id"), nom, laize_id,
         planning_entry_id, (no_dossier or "").strip() or None, annule_mouvement_id,
         of_import_id, fiche_id),
    )
    return {
        "mouvement_id": cur.lastrowid,
        "quantite_avant": round(avant, 4),
        "quantite_apres": round(apres, 4),
        "unite": unite,
        "negatif": apres < 0,
    }


@router.get("/api/stock/config")
def get_stock_config(request: Request):
    """Réglages d'atelier MyStock. Une clé absente en base sort à sa valeur par
    défaut, jamais à zéro."""
    require_stock(request)
    with get_db() as conn:
        return {cle: stock_config_float(conn, cle) for cle in _STOCK_CONFIG_DEFAUTS}


@router.patch("/api/stock/config")
async def patch_stock_config(request: Request):
    """Met à jour un ou plusieurs réglages. Toute clé hors liste est refusée."""
    require_stock_matieres_admin(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "Corps de requête invalide.")
    a_ecrire: dict[str, float] = {}
    for cle, brut in body.items():
        if cle not in _STOCK_CONFIG_DEFAUTS:
            raise HTTPException(400, f"Réglage inconnu : {cle}.")
        try:
            v = float(str(brut).replace(",", "."))
        except (TypeError, ValueError):
            raise HTTPException(400, f"Valeur invalide pour {cle}.") from None
        if cle.endswith("_pct") and not (0 <= v < 100):
            raise HTTPException(400, "La perte de coupe doit être comprise entre 0 et 99 %.")
        a_ecrire[cle] = v
    if not a_ecrire:
        raise HTTPException(400, "Aucun réglage à mettre à jour.")
    with get_db() as conn:
        for cle, v in a_ecrire.items():
            conn.execute(
                """INSERT INTO stock_config (cle, valeur, updated_at)
                   VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%S','now','localtime'))
                   ON CONFLICT(cle) DO UPDATE SET
                     valeur=excluded.valeur, updated_at=excluded.updated_at""",
                (cle, str(v)),
            )
        conn.commit()
        return {cle: stock_config_float(conn, cle) for cle in _STOCK_CONFIG_DEFAUTS}


@router.get("/api/stock/matieres")
def list_matieres_premieres(request: Request, all: int = 0):
    user = require_stock(request)
    include_inactive = bool(all) and user.get("role") in _STOCK_MATIERES_ADMIN_ROLES
    with get_db() as conn:
        # Les encres naissent de RVGI : sans cette synchro, elles n'existent
        # qu'après une visite de la valorisation (cf. encres_rvgi).
        _encres_rvgi.synchroniser(conn)
        where_actif = "" if include_inactive else "WHERE mp.actif = 1"
        rows = conn.execute(
            f"""
            SELECT mp.id, mp.categorie, mp.reference, mp.designation,
                   mp.sous_categorie, mp.sous_categorie_en, mp.abbreviation,
                   mp.seuil_alerte, mp.actif, mp.palettes_par_pile, mp.poids_palette_kg, mp.couleur,
                   mp.metres_lineaires_par_bobine, mp.prix_eur_m2,
                   COALESCE(mp.prix_par_laize, 0) AS prix_par_laize,
                   mp.unites_par_palette, mp.longueur_tube_mm,
                   COALESCE(mp.stock_a_l_unite, 0) AS stock_a_l_unite, mp.unite_comptage,
                   mp.cartons_par_palette, mp.kg_par_carton, mp.weight_gsm,
                   mp.epaisseur_um,
                   mp.sous_section, COALESCE(mp.matiere_fsc, 0) AS matiere_fsc,
                   COALESCE(mp.intervalle_inventaire_jours, 180) AS intervalle_inventaire_jours,
                   MAX(COALESCE(s.quantite, 0), 0) AS quantite,
                   v.prix_unitaire AS prix_unitaire
            FROM matieres_premieres mp
            LEFT JOIN mp_stock s ON s.matiere_id = mp.id
            LEFT JOIN mp_valorisation v ON v.matiere_id = mp.id
            {where_actif}
            ORDER BY mp.categorie ASC, mp.reference ASC
            """
        ).fetchall()
        # Récupère stocks par laize pour toutes les matières laizées en un coup
        laize_rows = conn.execute(
            """
            SELECT ml.matiere_id, l.id AS laize_id, l.valeur_mm, l.label, l.ordre, l.actif,
                   MAX(COALESCE(sl.quantite, 0), 0) AS quantite,
                   ml.prix_eur_m2 AS laize_prix_eur_m2
            FROM mp_matiere_laizes ml
            JOIN mp_laizes l ON l.id = ml.laize_id
            LEFT JOIN mp_stock_laize sl ON sl.matiere_id = ml.matiere_id AND sl.laize_id = ml.laize_id
            ORDER BY l.ordre ASC, l.valeur_mm ASC
            """
        ).fetchall()
        # Longueur de bobine que livre le fournisseur principal, laize par
        # laize (conditionnement saisi sur la fiche Fournisseurs). Le stock
        # reste tenu en bobines au metrage standard -- reception, destockage
        # et inventaire convertissent avec lui -- mais une 333 livree en
        # 14 000 m ne fait pas 3,6 bobines quand il en reste 35 977 m : l'ecran
        # recompte les bobines physiques avec cette longueur. Plusieurs
        # longueurs differentes chez le principal : aucune, on ne choisit pas.
        cond_laize: dict[tuple[int, int], Optional[float]] = {}
        try:
            for cr in conn.execute(
                """SELECT c.matiere_id, c.laize_id, c.ml_bobine
                     FROM mp_conditionnements_fournisseur c
                     JOIN mp_variantes v ON v.matiere_id = c.matiere_id
                                        AND v.fournisseur_id = c.fournisseur_id
                                        AND v.actif = 1 AND v.principal = 1
                    WHERE c.ml_bobine > 0"""
            ).fetchall():
                k = (int(cr["matiere_id"]), int(cr["laize_id"]))
                v = round(float(cr["ml_bobine"]), 1)
                if k not in cond_laize:
                    cond_laize[k] = v
                elif cond_laize[k] != v:
                    cond_laize[k] = None
        except sqlite3.OperationalError:
            cond_laize = {}
        fourn_by_mat: dict[int, dict[int, list[dict]]] = {}
        fourn_rows = conn.execute("""
            SELECT mlf.matiere_id, mlf.laize_id, f.id, f.nom, COALESCE(f.has_fsc, 1) AS has_fsc,
                   f.licence, f.certificat
              FROM matiere_laize_fournisseurs mlf
              JOIN fournisseurs_fsc f ON f.id = mlf.fournisseur_id
             ORDER BY f.nom COLLATE NOCASE ASC
        """).fetchall()
        for fr in fourn_rows:
            fourn_by_mat.setdefault(int(fr["matiere_id"]), {}).setdefault(int(fr["laize_id"]), []).append({
                "id": int(fr["id"]),
                "nom": fr["nom"],
                "has_fsc": int(fr["has_fsc"] or 0),
                "licence": fr["licence"],
                "certificat": fr["certificat"],
            })
        # Stock réel tenu à la bobine — exact là où il existe.
        #
        # Il remplace le calcul « nb de bobines × métrage standard » : sur la
        # packing list PZH260486, 48 bobines d'une même référence vont de
        # 17 700 à 18 200 m, et une bobine entamée n'a plus son métrage de
        # départ. Le standard répondrait un chiffre rond et faux.
        bobines_par_mat: dict[int, dict] = {}
        try:
            for br in conn.execute(
                """SELECT matiere_id,
                          COUNT(*) AS nb,
                          COALESCE(SUM(metrage_restant), 0) AS metrage,
                          SUM(CASE WHEN metrage_restant IS NULL THEN 1 ELSE 0 END) AS sans
                     FROM stock_bobines
                    WHERE etat = 'stock' AND matiere_id IS NOT NULL
                    GROUP BY matiere_id"""
            ).fetchall():
                bobines_par_mat[int(br["matiere_id"])] = {
                    "nb": int(br["nb"] or 0),
                    "metrage": round(float(br["metrage"] or 0), 1),
                    "sans": int(br["sans"] or 0),
                }
        except sqlite3.Error:
            # La table peut ne pas exister sur une base qui n'a pas encore joué
            # la migration : le stock réel retombe alors sur le standard, ce
            # qu'il faisait de toute façon avant ce chantier.
            bobines_par_mat = {}
        empl_par_mat = _mp_emplacements_par_matiere(conn)
        # Ce que la recherche des matières doit aussi trouver : fournisseurs,
        # libellés techniques, références fournisseur et articles RVGI des
        # variantes. Une chaîne par matière, assemblée ici une fois.
        try:
            recherche_par_mat = {
                int(r[0]): r[1] or ""
                for r in conn.execute(
                    """SELECT v.matiere_id,
                              GROUP_CONCAT(COALESCE(f.nom,'') || ' ' || v.libelle_technique || ' '
                                           || COALESCE(v.ref_fournisseur,'') || ' '
                                           || COALESCE(v.rvgi_code1 || '/' || v.rvgi_code2, ''), ' | ')
                         FROM mp_variantes v LEFT JOIN fournisseurs_fsc f ON f.id = v.fournisseur_id
                        WHERE v.actif = 1 GROUP BY v.matiere_id"""
                ).fetchall()
            }
        except sqlite3.OperationalError:
            recherche_par_mat = {}
        # Fournisseur principal de chaque matière (variante principale active) :
        # le catalogue l'affiche et le filtre sans ouvrir la fiche.
        try:
            principal_par_mat = {
                int(r[0]): {"id": r[1], "nom": r[2]}
                for r in conn.execute(
                    """SELECT v.matiere_id, f.id, f.nom
                         FROM mp_variantes v JOIN fournisseurs_fsc f ON f.id = v.fournisseur_id
                        WHERE v.actif = 1 AND v.principal = 1"""
                ).fetchall()
            }
        except sqlite3.OperationalError:
            principal_par_mat = {}
    by_mat: dict[int, list[dict]] = {}
    for r in laize_rows:
        try:
            l_prix = float(r["laize_prix_eur_m2"]) if r["laize_prix_eur_m2"] is not None else None
        except (TypeError, ValueError):
            l_prix = None
        mat_id = r["matiere_id"]
        laize_id = r["laize_id"]
        by_mat.setdefault(mat_id, []).append({
            "laize_id": laize_id,
            "valeur_mm": float(r["valeur_mm"] or 0),
            "label": r["label"],
            "actif": int(r["actif"] or 0),
            "quantite": float(r["quantite"] or 0),
            "prix_eur_m2": l_prix,
            "fournisseurs": fourn_by_mat.get(int(mat_id), {}).get(int(laize_id), []),
            "ml_bobine": cond_laize.get((int(mat_id), int(laize_id))),
        })
    out = []
    for r in rows:
        spl = by_mat.get(r["id"]) if _mp_is_laizee(r["categorie"]) else None
        d = _mp_row_dict(r, spl)
        b = bobines_par_mat.get(int(r["id"]))
        if b and d.get("laizee"):
            # Le suivi a la bobine ne couvre presque jamais tout le stock, et
            # il ne le couvrira pas avant des mois : au 09/09, la glassine
            # 60 g jaune portait 442 bobines au compteur pour 96 suivies.
            # Remplacer le total par la seule somme des bobines suivies
            # affichait 1 735 140 m la ou le magasin en a huit millions — un
            # chiffre faux d'un facteur 4,6, presente comme « le stock reel ».
            #
            # On additionne donc les deux moities : le releve exact la ou il
            # existe, le metrage standard pour le reste du compteur. La source
            # dit laquelle domine, pour que personne ne prenne un melange pour
            # un inventaire.
            suivi = b["nb"]
            try:
                compteur = int(round(float(d.get("stock_simplifie") or 0)))
            except (TypeError, ValueError):
                compteur = 0
            reste = max(0, compteur - suivi)
            try:
                std = float(d.get("metres_lineaires_par_bobine") or 0)
            except (TypeError, ValueError):
                std = 0.0
            d["bobines_en_stock"] = suivi
            d["bobines_sans_metrage"] = b["sans"]
            d["bobines_hors_suivi"] = reste
            # Une somme qui ignore des bobines sans métrage n'est pas complète,
            # et l'écran doit pouvoir écrire « + 3 de métrage inconnu » plutôt
            # qu'un total qui se donne pour exhaustif.
            complet = b["sans"] == 0
            if reste and std > 0:
                d["stock_reel"] = round(b["metrage"] + reste * std, 1)
                d["stock_reel_source"] = "mixte"
            else:
                # Sans metrage standard on ne complete pas au hasard : le
                # total ne porte alors que sur les bobines suivies, et il le
                # dit en se declarant incomplet.
                d["stock_reel"] = b["metrage"]
                d["stock_reel_source"] = "bobines"
                if reste:
                    complet = False
            d["stock_reel_complet"] = complet
        d["emplacements"] = empl_par_mat.get(int(r["id"]), [])
        d["recherche"] = recherche_par_mat.get(int(r["id"]), "")
        d["fournisseur_principal"] = principal_par_mat.get(int(r["id"]))
        out.append(d)
    return out


_MP_CATEGORIES_WITH_SOUS_SECTION = frozenset({"autre", "frontal"})


@router.get("/api/stock/matieres/sous-sections")
def list_sous_sections(request: Request, categorie: Optional[str] = None):
    """Liste des sous-sections distinctes utilisees pour 'autre' (par defaut) ou 'frontal'.

    Param query `categorie` accepte: 'autre', 'frontal', ou 'all' pour les deux.
    """
    require_stock(request)
    cat = (categorie or "autre").strip().lower()
    if cat == "all":
        cats = tuple(_MP_CATEGORIES_WITH_SOUS_SECTION)
        placeholders = ",".join("?" * len(cats))
        sql = (
            f"SELECT DISTINCT TRIM(sous_section) AS sous_section "
            f"FROM matieres_premieres "
            f"WHERE categorie IN ({placeholders}) "
            f"  AND sous_section IS NOT NULL "
            f"  AND TRIM(sous_section) != '' "
            f"ORDER BY sous_section COLLATE NOCASE ASC"
        )
        params: tuple = cats
    else:
        if cat not in _MP_CATEGORIES_WITH_SOUS_SECTION:
            cat = "autre"
        sql = (
            "SELECT DISTINCT TRIM(sous_section) AS sous_section "
            "FROM matieres_premieres "
            "WHERE categorie = ? "
            "  AND sous_section IS NOT NULL "
            "  AND TRIM(sous_section) != '' "
            "ORDER BY sous_section COLLATE NOCASE ASC"
        )
        params = (cat,)
    with get_db() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [r["sous_section"] for r in rows]


# ── Référentiel épaisseurs matière : épaisseurs et grammages ───────────
#
# Deux widgets lisent cette table. « Métrage bobine » prend les épaisseurs
# (π × (R² − r²) / épaisseur), « Poids de colle » de la saisie prod les
# grammages (frontal, glassine, dépôt d'encre par anilox). Une ligne porte
# l'une, l'autre ou les deux. Les calculs se font dans le navigateur : il n'y
# a rien à stocker, seulement les valeurs proposées.

_PERIMETRES = {"epaisseur": ("microns", 1, 5000, "µm"), "grammage": ("grammage_gsm", 0.1, 1000, "g/m²")}


def _metrage_epaisseurs(conn) -> list[dict]:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(mp_metrage_epaisseurs)").fetchall()}
    if not cols:
        return []
    gsm = "grammage_gsm" if "grammage_gsm" in cols else "NULL AS grammage_gsm"
    fam = "famille" if "famille" in cols else "NULL AS famille"
    rows = conn.execute(
        f"SELECT id, libelle, microns, {gsm}, {fam}, ordre FROM mp_metrage_epaisseurs "
        "ORDER BY ordre, libelle COLLATE NOCASE"
    ).fetchall()
    return [{"id": int(r["id"]), "libelle": r["libelle"],
             "microns": float(r["microns"]) if r["microns"] is not None else None,
             "grammage_gsm": float(r["grammage_gsm"]) if r["grammage_gsm"] is not None else None,
             "famille": r["famille"] or None, "ordre": int(r["ordre"] or 0)} for r in rows]


@router.get("/api/stock/metrage-epaisseurs")
def list_metrage_epaisseurs(request: Request):
    # Lecture ouverte à tout utilisateur connecté : MyTools › Calculs bobine
    # et la saisie prod s'en servent, et ce ne sont que des valeurs types de
    # matière. La modification (PUT) reste aux administrateurs matières.
    get_current_user(request)
    with get_db() as conn:
        return _metrage_epaisseurs(conn)


def _nombre_borne(v, mini, maxi, libelle, unite):
    try:
        x = float(str(v if v is not None else "").replace(",", "."))
    except (TypeError, ValueError):
        raise HTTPException(400, f"Valeur invalide pour {libelle}.") from None
    if not (mini <= x <= maxi):
        raise HTTPException(400, f"Valeur invalide pour {libelle} — entre {mini:g} et {maxi:g} {unite}.")
    return x


@router.put("/api/stock/metrage-epaisseurs")
async def save_metrage_epaisseurs(request: Request):
    """Remplace la liste d'un périmètre, sans toucher à l'autre.

    Body : { perimetre: "epaisseur" | "grammage", items: [{ id?, libelle,
    microns | grammage_gsm, famille? }] }, dans l'ordre voulu. Une ligne
    retirée de la liste perd la valeur du périmètre ; elle n'est supprimée que
    si elle n'a plus ni épaisseur ni grammage. Sans `perimetre` : épaisseurs
    (le widget Métrage bobine d'avant le grammage).
    """
    from config import MATIERE_FAMILLES

    user = require_stock_matieres_admin(request)
    body = await request.json() or {}
    perimetre = body.get("perimetre") or "epaisseur"
    if perimetre not in _PERIMETRES:
        raise HTTPException(400, "Périmètre inconnu.")
    champ, mini, maxi, unite = _PERIMETRES[perimetre]
    familles = {c for c, _ in MATIERE_FAMILLES}
    items = body.get("items")
    if not isinstance(items, list):
        raise HTTPException(400, "Liste attendue.")
    propres, vus = [], set()
    for it in items:
        it = it or {}
        libelle = str(it.get("libelle") or "").strip()
        if not libelle:
            raise HTTPException(400, "Libellé manquant sur une ligne.")
        if len(libelle) > 80:
            raise HTTPException(400, f"Libellé trop long : {libelle[:30]}…")
        if libelle.lower() in vus:
            raise HTTPException(400, f"Libellé en double : {libelle}.")
        vus.add(libelle.lower())
        valeur = _nombre_borne(it.get(champ), mini, maxi, libelle, unite)
        famille = it.get("famille") or None
        if famille is not None and famille not in familles:
            raise HTTPException(400, f"Famille inconnue pour {libelle}.")
        try:
            rid = int(it["id"]) if it.get("id") not in (None, "") else None
        except (TypeError, ValueError):
            rid = None
        propres.append((rid, libelle, valeur, famille, "famille" in it))

    now = _now_paris().strftime("%Y-%m-%dT%H:%M:%S")
    with get_db() as conn:
        existants = {r["id"]: r for r in _metrage_epaisseurs(conn)}
        par_libelle = {r["libelle"].lower(): r["id"] for r in existants.values()}
        gardes = set()
        for i, (rid, libelle, valeur, famille, avec_famille) in enumerate(propres):
            if rid not in existants:
                rid = par_libelle.get(libelle.lower())
            autre = par_libelle.get(libelle.lower())
            if autre is not None and autre != rid:
                raise HTTPException(400, f"Libellé déjà utilisé : {libelle}.")
            ordre = (i + 1) * 10
            if rid is None:
                cur = conn.execute(
                    f"INSERT INTO mp_metrage_epaisseurs (libelle, {champ}, famille, ordre, updated_at) "
                    "VALUES (?,?,?,?,?)",
                    (libelle, valeur, famille, ordre, now),
                )
                rid = cur.lastrowid
            else:
                fam = famille if avec_famille else existants[rid]["famille"]
                conn.execute(
                    f"UPDATE mp_metrage_epaisseurs SET libelle = ?, {champ} = ?, famille = ?, "
                    "ordre = ?, updated_at = ? WHERE id = ?",
                    (libelle, valeur, fam, ordre, now, rid),
                )
            par_libelle[libelle.lower()] = rid
            gardes.add(rid)
        for rid, r in existants.items():
            if rid in gardes or r[champ] is None:
                continue
            conn.execute(f"UPDATE mp_metrage_epaisseurs SET {champ} = NULL, updated_at = ? WHERE id = ?",
                         (now, rid))
        conn.execute("DELETE FROM mp_metrage_epaisseurs WHERE microns IS NULL AND grammage_gsm IS NULL")
        conn.commit()
        out = _metrage_epaisseurs(conn)
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet="metrage_epaisseurs" if perimetre == "epaisseur" else "grammages_matiere",
               detail=" · ".join(f"{l} {v:g} {unite}" for _, l, v, _, _ in propres))
    return out


@router.get("/api/stock/matieres/rvgi-recherche")
def recherche_articles_rvgi(request: Request, q: str = "", limite: int = 20):
    """Articles RVGI correspondant à une recherche, pour créer la référence.

    Sert la ligne « Créer la référence » quand la recherche de matières ne
    trouve rien dans MyStock. Sans miroir ERP, la liste est vide : la création
    manuelle reste possible.
    """
    require_stock(request)
    q = (q or "").strip()
    if len(q) < 2:
        return {"articles": []}
    from app.services import erp_mirror as _miroir
    from app.services import reception_rvgi as _rr

    if not _miroir.miroir_present():
        return {"articles": []}
    limite = max(1, min(int(limite or 20), 50))
    try:
        with get_db() as conn, _miroir.get_erp_db() as erp:
            articles = _rr.rechercher_articles(conn, erp, q, limite=limite)
    except (FileNotFoundError, sqlite3.Error):
        return {"articles": []}
    return {"articles": articles}


# ── Emplacements des matières premières ─────────────────────────────────
#
# Facultatifs. Ils disent où se trouve une partie du stock, ils ne le tiennent
# pas : le total reste dans mp_stock / mp_stock_laize, alimenté par les
# réceptions et le déstockage. Ajouter un emplacement ne fait donc bouger le
# stock que si l'écran le demande explicitement (création de la référence).

# Code de grille (A121, Z0), ou nom du terrain repris à l'inventaire du
# 01/10/2026 (« DROITE 3 », « NC KL », « BÂTIMENT 3 ») : un premier mot fait de
# lettres, puis des mots séparés par une espace. 20 caractères au plus (contrôlé
# à part). « 121 », « AB12 » ou « A-12 » restent refusés.
_MP_EMPL_RE = re.compile(
    r"^(?:[A-Z][0-9]+|[A-ZÀÂÄÇÉÈÊËÎÏÔÖÙÛÜ](?:[A-ZÀÂÄÇÉÈÊËÎÏÔÖÙÛÜ·]*[A-ZÀÂÄÇÉÈÊËÎÏÔÖÙÛÜ])?"
    r"(?: [A-ZÀÂÄÇÉÈÊËÎÏÔÖÙÛÜ0-9·]+)*)$"
)


def _mp_emplacements_par_matiere(conn) -> dict[int, list[dict]]:
    try:
        rows = conn.execute(
            """SELECT e.id, e.matiere_id, e.laize_id, e.emplacement, e.quantite,
                      e.updated_at, e.updated_by_name, l.label AS laize_label
                 FROM mp_emplacements e
                 LEFT JOIN mp_laizes l ON l.id = e.laize_id
                WHERE e.quantite > 0
                ORDER BY e.emplacement, l.valeur_mm"""
        ).fetchall()
    except sqlite3.Error:
        # Base qui n'a pas encore joué la migration mp_emplacements.
        return {}
    out: dict[int, list[dict]] = {}
    for r in rows:
        out.setdefault(int(r["matiere_id"]), []).append({
            "id": int(r["id"]),
            "emplacement": r["emplacement"],
            "laize_id": int(r["laize_id"] or 0) or None,
            "laize_label": r["laize_label"],
            "quantite": float(r["quantite"] or 0),
            "updated_at": r["updated_at"],
            "updated_by_name": r["updated_by_name"],
        })
    return out


@router.get("/api/stock/matieres/{matiere_id}/emplacements")
def list_matiere_emplacements(matiere_id: int, request: Request):
    require_stock(request)
    with get_db() as conn:
        return _mp_emplacements_par_matiere(conn).get(int(matiere_id), [])


@router.post("/api/stock/matieres/{matiere_id}/emplacements")
async def set_matiere_emplacement(matiere_id: int, request: Request):
    """Pose (ou remplace) la quantité d'une matière à un emplacement.

    Body : { emplacement, quantite, laize_id? }. Une quantité à 0 retire
    l'emplacement. Le stock total n'est pas modifié.
    """
    user = require_stock_write(request)
    body = await request.json() or {}
    code = str(body.get("emplacement") or "").strip().upper()
    if not code:
        raise HTTPException(400, "Emplacement obligatoire.")
    if len(code) > 20 or not _MP_EMPL_RE.match(code):
        raise HTTPException(400, "Emplacement invalide — code de grille (ex. A121) ou nom du terrain, 20 caractères au plus.")
    try:
        quantite = float(str(body.get("quantite", "")).replace(",", "."))
    except (TypeError, ValueError):
        raise HTTPException(400, "Quantité invalide.") from None
    if quantite < 0:
        raise HTTPException(400, "Quantité invalide — valeur positive attendue.")
    laize_raw = body.get("laize_id")
    try:
        laize_id = int(laize_raw) if laize_raw not in (None, "") else 0
    except (TypeError, ValueError):
        raise HTTPException(400, "laize_id invalide.") from None
    auteur = (user.get("nom") or "").strip() or None

    with get_db() as conn:
        mp = conn.execute(
            "SELECT id, categorie, reference FROM matieres_premieres WHERE id=? AND actif=1",
            (matiere_id,),
        ).fetchone()
        if not mp:
            raise HTTPException(404, "Matière non trouvée.")
        if _mp_is_laizee(mp["categorie"]):
            if not laize_id:
                raise HTTPException(400, "Laize obligatoire pour cette catégorie.")
            if not conn.execute(
                "SELECT 1 FROM mp_matiere_laizes WHERE matiere_id=? AND laize_id=?",
                (matiere_id, laize_id),
            ).fetchone():
                raise HTTPException(400, "Cette laize n'est pas associée à cette matière.")
        else:
            laize_id = 0
        if quantite == 0:
            conn.execute(
                "DELETE FROM mp_emplacements WHERE matiere_id=? AND laize_id=? AND emplacement=?",
                (matiere_id, laize_id, code),
            )
        else:
            conn.execute(
                """INSERT INTO mp_emplacements
                       (matiere_id, laize_id, emplacement, quantite, updated_at, updated_by_name)
                   VALUES (?,?,?,?,?,?)
                   ON CONFLICT(matiere_id, laize_id, emplacement) DO UPDATE SET
                       quantite=excluded.quantite,
                       updated_at=excluded.updated_at,
                       updated_by_name=excluded.updated_by_name""",
                (matiere_id, laize_id, code, quantite,
                 _now_paris().strftime("%Y-%m-%dT%H:%M:%S"), auteur),
            )
        conn.commit()
        emplacements = _mp_emplacements_par_matiere(conn).get(int(matiere_id), [])
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet=f"matiere:{matiere_id}:emplacement:{code}",
               detail=f"{mp['reference']} · {code} = {quantite:g}"
                      + (f" (laize {laize_id})" if laize_id else ""))
    return {"ok": True, "emplacements": emplacements}


@router.get("/api/stock/mp-emplacements-connus")
def mp_emplacements_connus(request: Request):
    """Emplacements déjà utilisés par les matières (noms du terrain compris), et le plan.

    Sert au champ emplacement de la fiche matière : on choisit dans la liste,
    ou on tape un nom nouveau.
    """
    require_stock(request)
    with get_db() as conn:
        try:
            rows = conn.execute(
                """SELECT emplacement, COUNT(DISTINCT matiere_id) AS n
                     FROM mp_emplacements WHERE quantite > 0
                    GROUP BY emplacement ORDER BY emplacement"""
            ).fetchall()
        except sqlite3.Error:
            rows = []
        plan = conn.execute("SELECT code FROM emplacements_plan ORDER BY code").fetchall()
    utilises = [{"code": r["emplacement"], "matieres": int(r["n"] or 0)} for r in rows]
    vus = {u["code"] for u in utilises}
    return {"utilises": utilises, "plan": [r["code"] for r in plan if r["code"] not in vus]}


@router.put("/api/stock/matieres/{matiere_id}/emplacements/{empl_id}")
async def update_matiere_emplacement(matiere_id: int, empl_id: int, request: Request):
    """Modifie une ligne d'emplacement : code, laize, quantité.

    Si la cible (même code, même laize) existe déjà, les quantités s'additionnent
    et la ligne d'origine disparaît : on a déplacé des bobines vers un endroit
    qui en contenait déjà. Le stock total n'est pas modifié.
    """
    user = require_stock_write(request)
    body = await request.json() or {}
    code = str(body.get("emplacement") or "").strip().upper()
    if not code:
        raise HTTPException(400, "Emplacement obligatoire.")
    if len(code) > 20 or not _MP_EMPL_RE.match(code):
        raise HTTPException(400, "Emplacement invalide — code de grille (ex. A121) ou nom du terrain, 20 caractères au plus.")
    try:
        quantite = float(str(body.get("quantite", "")).replace(",", "."))
    except (TypeError, ValueError):
        raise HTTPException(400, "Quantité invalide.") from None
    if quantite <= 0:
        raise HTTPException(400, "Quantité invalide — valeur positive attendue.")
    auteur = (user.get("nom") or "").strip() or None
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM mp_emplacements WHERE id=? AND matiere_id=?", (empl_id, matiere_id)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Emplacement non trouvé.")
        mp = conn.execute(
            "SELECT id, categorie, reference FROM matieres_premieres WHERE id=?", (matiere_id,)
        ).fetchone()
        laize_id = int(row["laize_id"] or 0)
        if _mp_is_laizee(mp["categorie"]) and body.get("laize_id") not in (None, ""):
            try:
                laize_id = int(body.get("laize_id"))
            except (TypeError, ValueError):
                raise HTTPException(400, "laize_id invalide.") from None
            if not conn.execute(
                "SELECT 1 FROM mp_matiere_laizes WHERE matiere_id=? AND laize_id=?",
                (matiere_id, laize_id),
            ).fetchone():
                raise HTTPException(400, "Cette laize n'est pas associée à cette matière.")
        now = _now_paris().strftime("%Y-%m-%dT%H:%M:%S")
        cible = conn.execute(
            "SELECT id, quantite FROM mp_emplacements WHERE matiere_id=? AND laize_id=? AND emplacement=? AND id<>?",
            (matiere_id, laize_id, code, empl_id),
        ).fetchone()
        fusion = bool(cible)
        if cible:
            conn.execute(
                "UPDATE mp_emplacements SET quantite=?, updated_at=?, updated_by_name=? WHERE id=?",
                (float(cible["quantite"] or 0) + quantite, now, auteur, cible["id"]),
            )
            conn.execute("DELETE FROM mp_emplacements WHERE id=?", (empl_id,))
        else:
            conn.execute(
                """UPDATE mp_emplacements SET emplacement=?, laize_id=?, quantite=?,
                          updated_at=?, updated_by_name=? WHERE id=?""",
                (code, laize_id, quantite, now, auteur, empl_id),
            )
        conn.commit()
        emplacements = _mp_emplacements_par_matiere(conn).get(int(matiere_id), [])
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet=f"matiere:{matiere_id}:emplacement:{code}",
               detail=f"{mp['reference']} · {row['emplacement']} → {code} = {quantite:g}"
                      + (" (regroupé)" if fusion else ""))
    return {"ok": True, "fusion": fusion, "emplacements": emplacements}


@router.delete("/api/stock/matieres/{matiere_id}/emplacements/{empl_id}")
def delete_matiere_emplacement(matiere_id: int, empl_id: int, request: Request):
    user = require_stock_write(request)
    with get_db() as conn:
        row = conn.execute(
            "SELECT emplacement FROM mp_emplacements WHERE id=? AND matiere_id=?",
            (empl_id, matiere_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Emplacement non trouvé.")
        conn.execute("DELETE FROM mp_emplacements WHERE id=?", (empl_id,))
        conn.commit()
        emplacements = _mp_emplacements_par_matiere(conn).get(int(matiere_id), [])
    log_action(user=user, request=request, module="stock", action="DELETE",
               objet=f"matiere:{matiere_id}:emplacement:{row['emplacement']}",
               detail="Emplacement retiré")
    return {"ok": True, "emplacements": emplacements}


@router.post("/api/stock/matieres")
async def create_matiere_premiere(request: Request):
    require_stock_matieres_admin(request)
    body = await request.json()
    categorie = (body.get("categorie") or "").strip().lower()
    reference = (body.get("reference") or "").strip()
    designation = (body.get("designation") or "").strip()
    seuil_alerte = float(body.get("seuil_alerte") or 0)
    palettes_par_pile = None
    if categorie == "palette":
        try:
            palettes_par_pile = float(body.get("palettes_par_pile") or 0)
        except (TypeError, ValueError):
            palettes_par_pile = 0.0
        if palettes_par_pile <= 0:
            raise HTTPException(
                400,
                "Palettes par pile obligatoire (valeur positive).",
            )
    poids_palette_kg = _lire_poids_palette(body) if categorie == "palette" else None

    if categorie not in _MP_CATEGORIES:
        raise HTTPException(400, "Catégorie invalide.")
    if not reference:
        raise HTTPException(400, "Référence obligatoire.")
    if not designation:
        raise HTTPException(400, "Désignation obligatoire.")
    couleur = (body.get("couleur") or "").strip() or None
    if categorie == "glassine" and not couleur:
        couleur = designation

    # Forme courte de la matiere, utilisee pour composer les references produit
    # MyAO (« 105 x 148 mm Th Top-Coated Perm, 1 Color, M40 mm »). Facultative :
    # a defaut, app/services/ao_ref_produit.py deduit une abreviation de la
    # designation. Cf. _with_abbrev dans app/routers/ao.py.
    abbreviation = (body.get("abbreviation") or "").strip() or None

    # Sous-categorie thematique : niveau de regroupement entre categorie et
    # reference (« Vellum », « Removable »), source normale du libelle matiere
    # dans les references produit MyAO. Distincte de sous_section, qui pilote la
    # navigation MyStock. Disponible sur toutes les categories.
    sous_categorie = (body.get("sous_categorie") or "").strip() or None
    # Libelle anglais : c'est lui qui part dans la reference produit fournisseur.
    sous_categorie_en = (body.get("sous_categorie_en") or "").strip() or None

    sous_section = (body.get("sous_section") or "").strip() or None
    if categorie not in _MP_CATEGORIES_WITH_SOUS_SECTION:
        sous_section = None

    unites_par_palette = None
    if _mp_a_conditionnement(categorie) and body.get("unites_par_palette") not in (None, ""):
        try:
            unites_par_palette = float(body.get("unites_par_palette"))
        except (TypeError, ValueError):
            raise HTTPException(400, "Unités par palette invalide.") from None
        if unites_par_palette <= 0:
            raise HTTPException(400, "Unités par palette doit être > 0.")

    # Conditionnement à l'achat des adhésifs : cartons/palette + kg/carton.
    # `unites_par_palette` reste renseigné (= leur produit) car c'est lui qui sert
    # de kg/palette effectif pour convertir une saisie à la palette.
    cartons_par_palette, kg_par_carton = _mp_parse_conditionnement_adhesif(categorie, body)
    if cartons_par_palette and kg_par_carton:
        unites_par_palette = cartons_par_palette * kg_par_carton

    # Longueur du tube acheté (mm) — mandrins uniquement, optionnel à la création.
    longueur_tube_mm = None
    if _mp_est_mandrin(categorie) and body.get("longueur_tube_mm") not in (None, ""):
        try:
            longueur_tube_mm = float(body.get("longueur_tube_mm"))
        except (TypeError, ValueError):
            raise HTTPException(400, "Longueur tube invalide.") from None
        if longueur_tube_mm <= 0:
            raise HTTPException(400, "Longueur tube doit être > 0.")

    # Grammage (g/m²) — adhésifs uniquement, optionnel à la création.
    weight_gsm = None
    if _mp_is_adhesif(categorie) and body.get("weight_gsm") not in (None, ""):
        try:
            weight_gsm = int(float(body.get("weight_gsm")))
        except (TypeError, ValueError):
            raise HTTPException(400, "Grammage invalide.") from None
        if weight_gsm <= 0 or weight_gsm > 99999:
            raise HTTPException(400, "Grammage hors bornes (1–99999 g/m²).")

    with get_db() as conn:
        try:
            cur = conn.execute(
                """
                INSERT INTO matieres_premieres (
                    categorie, reference, designation, seuil_alerte, palettes_par_pile, couleur, sous_section,
                    unites_par_palette, cartons_par_palette, kg_par_carton, abbreviation,
                    sous_categorie, sous_categorie_en, weight_gsm, longueur_tube_mm,
                    poids_palette_kg
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (categorie, reference, designation, seuil_alerte, palettes_par_pile, couleur, sous_section,
                 unites_par_palette, cartons_par_palette, kg_par_carton, abbreviation,
                 sous_categorie, sous_categorie_en, weight_gsm, longueur_tube_mm,
                 poids_palette_kg),
            )
            matiere_id = cur.lastrowid
            conn.execute(
                "INSERT INTO mp_stock (matiere_id, quantite) VALUES (?, 0)",
                (matiere_id,),
            )
            conn.commit()
            return {"ok": True, "id": matiere_id}
        except sqlite3.IntegrityError:
            conn.rollback()
            raise HTTPException(
                400,
                "Cette référence existe déjà dans cette catégorie.",
            ) from None


@router.post("/api/stock/matieres/{matiere_id}/signaler")
async def signaler_erreur_matiere(matiere_id: int, request: Request):
    """Signaler une erreur sur une matière, depuis sa fiche.

    Ouvert à tout compte qui voit MyStock : celui qui remarque l'erreur n'est
    pas forcément celui qui la corrige. Le signalement rejoint la file
    Cohérence (famille « Livraison, départ et stock »)."""
    user = require_stock(request)
    body = await request.json()
    commentaire = str((body or {}).get("commentaire") or "").strip()
    if len(commentaire) < 5:
        raise HTTPException(400, "Décrire l'erreur — 5 caractères minimum.")
    from app.services import coherence
    with get_db() as conn:
        mp = conn.execute(
            "SELECT id, reference, designation FROM matieres_premieres WHERE id = ?", (matiere_id,)
        ).fetchone()
        if not mp:
            raise HTTPException(404, "Matière introuvable.")
        if "coherence_ecarts" not in coherence._tables(conn):
            raise HTTPException(503, "File des écarts indisponible.")
        libelle = " · ".join(x for x in ((mp["reference"] or "").strip(), (mp["designation"] or "").strip()) if x)
        qui = user.get("nom") or user.get("email") or ""
        ecart_id = coherence.signaler_matiere(conn, matiere_id, libelle, commentaire[:800], qui)
    log_action(
        user=user, action="CREATE", module="stock",
        objet=f"Erreur signalée · matière {libelle or matiere_id}",
        detail={"ecart_id": ecart_id, "commentaire": commentaire[:800]},
        ip=request.client.host if request.client else None,
    )
    return {"success": True, "ecart_id": ecart_id}


@router.put("/api/stock/matieres/{matiere_id}")
async def update_matiere_premiere(matiere_id: int, request: Request):
    user = require_stock_matieres_admin(request)
    body = await request.json()
    sets = []
    params: list[Any] = []
    # Prix unitaire d'un consommable (bague, carton, palette…), saisi par
    # l'administration sur la fiche ou depuis la valorisation.
    prix_unitaire = _lire_prix_unitaire(body.get("prix_unitaire")) if "prix_unitaire" in body else None

    if "reference" in body:
        reference = (body.get("reference") or "").strip()
        if not reference:
            raise HTTPException(400, "Référence obligatoire.")
        sets.append("reference=?")
        params.append(reference)
    if "designation" in body:
        des = (body.get("designation") or "").strip()
        if not des:
            raise HTTPException(400, "Désignation obligatoire.")
        sets.append("designation=?")
        params.append(des)
    if "seuil_alerte" in body:
        sets.append("seuil_alerte=?")
        params.append(float(body.get("seuil_alerte") or 0))
    if "palettes_par_pile" in body:
        sets.append("palettes_par_pile=?")
        params.append(float(body.get("palettes_par_pile") or 0))
    if "poids_palette_kg" in body:
        sets.append("poids_palette_kg=?")
        params.append(_lire_poids_palette(body))
    if "actif" in body:
        sets.append("actif=?")
        params.append(1 if body.get("actif") else 0)
    if "couleur" in body:
        sets.append("couleur=?")
        params.append((body.get("couleur") or "").strip() or None)
    if "sous_categorie" in body:
        # Vidage autorise : sans sous-categorie, la reference produit MyAO
        # retombe sur l'abreviation deduite de la designation.
        sets.append("sous_categorie=?")
        params.append((body.get("sous_categorie") or "").strip() or None)
    if "sous_categorie_en" in body:
        sets.append("sous_categorie_en=?")
        params.append((body.get("sous_categorie_en") or "").strip() or None)
    if "abbreviation" in body:
        # Vidage autorise : une abreviation effacee fait retomber la composition
        # de reference produit sur le glossaire de ao_ref_produit.py.
        sets.append("abbreviation=?")
        params.append((body.get("abbreviation") or "").strip() or None)
    if "metres_lineaires_par_bobine" in body:
        v = body.get("metres_lineaires_par_bobine")
        try:
            v = float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            raise HTTPException(400, "Métrage invalide.") from None
        if v is not None and v < 0:
            raise HTTPException(400, "Métrage négatif.")
        sets.append("metres_lineaires_par_bobine=?")
        params.append(v)
    if "prix_eur_m2" in body:
        v = body.get("prix_eur_m2")
        try:
            v = float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            raise HTTPException(400, "Prix m² invalide.") from None
        if v is not None and v < 0:
            raise HTTPException(400, "Prix m² négatif.")
        sets.append("prix_eur_m2=?")
        params.append(v)
    if "unites_par_palette" in body:
        v = body.get("unites_par_palette")
        try:
            v = float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            raise HTTPException(400, "Unités par palette invalide.") from None
        if v is not None and v < 0:
            raise HTTPException(400, "Unités par palette négatif.")
        sets.append("unites_par_palette=?")
        params.append(v)
    if "matiere_fsc" in body:
        sets.append("matiere_fsc=?")
        params.append(1 if body.get("matiere_fsc") else 0)
    if "sous_section" in body:
        sv = (body.get("sous_section") or "").strip() or None
        sets.append("sous_section=?")
        params.append(sv)
    if "intervalle_inventaire_jours" in body:
        v = body.get("intervalle_inventaire_jours")
        try:
            v_int = int(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            raise HTTPException(400, "Intervalle inventaire invalide.") from None
        if v_int is not None and (v_int < 1 or v_int > 3650):
            raise HTTPException(400, "Intervalle inventaire hors bornes (1–3650 jours).")
        sets.append("intervalle_inventaire_jours=?")
        params.append(v_int)

    with get_db() as conn:
        row = conn.execute(
            "SELECT id, categorie, COALESCE(stock_a_l_unite, 0) AS stock_a_l_unite "
            "FROM matieres_premieres WHERE id=?", (matiere_id,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Matière non trouvée.")

        # Stock tenu à l'unité (bagues, cartons achetés au lot) : la bascule
        # convertit le stock et son historique, voir services/stock_a_l_unite.
        # Tant qu'elle est active, le conditionnement reste 1 : un autre
        # nombre réinterpréterait le stock en palettes.
        bascule = None
        if "stock_a_l_unite" in body:
            if not _mp_a_conditionnement(row["categorie"]):
                raise HTTPException(400, "Stock à l'unité réservé aux cartons et mandrins.")
            voulu = 1 if body.get("stock_a_l_unite") else 0
            if voulu != int(row["stock_a_l_unite"] or 0):
                bascule = voulu
        a_l_unite = (bascule if bascule is not None else int(row["stock_a_l_unite"] or 0)) == 1
        if "unite_comptage" in body:
            u = (body.get("unite_comptage") or "").strip().lower() or None
            if u is not None and u not in unites_comptage(row["categorie"]):
                raise HTTPException(400, "Unité de comptage invalide pour cette catégorie.")
            sets.append("unite_comptage=?")
            params.append(u)
        if "unites_par_palette" in body:
            i = sets.index("unites_par_palette=?")
            upp_body = params[i]
            del sets[i]
            del params[i]
            if bascule == 0 and not (upp_body and upp_body > 0):
                raise HTTPException(
                    400, "Indiquer les unités par palette pour repasser le stock à la palette.")
            if not a_l_unite and bascule is None:
                sets.append("unites_par_palette=?")
                params.append(upp_body)
            elif a_l_unite and bascule is None and upp_body not in (None, 1, 1.0):
                raise HTTPException(
                    400, "Stock tenu à l'unité : pas de conditionnement par palette. "
                         "Décocher « Stock tenu à l'unité » dans la fiche pour en saisir un.")
        elif bascule == 0:
            raise HTTPException(
                400, "Indiquer les unités par palette pour repasser le stock à la palette.")

        # Conditionnement à l'achat (adhésifs) — traité ici et non plus haut car il
        # dépend de la catégorie, qu'on ne connaît qu'après lecture de la ligne.
        if "cartons_par_palette" in body or "kg_par_carton" in body:
            if not _mp_is_adhesif(row["categorie"]):
                raise HTTPException(
                    400, "Conditionnement cartons/palette et kg/carton réservé aux adhésifs."
                )
            cpp, kgc = _mp_parse_conditionnement_adhesif(row["categorie"], body)
            sets.append("cartons_par_palette=?")
            params.append(cpp)
            sets.append("kg_par_carton=?")
            params.append(kgc)
            # kg/palette effectif = produit des deux. On ne l'écrase que si les deux
            # sont connus : sinon on conserve la valeur historique, qui reste la
            # seule base de conversion disponible pour cette référence.
            if cpp and kgc:
                sets.append("unites_par_palette=?")
                params.append(cpp * kgc)

        # Longueur du tube acheté — dépend de la catégorie, donc traitée ici.
        # Une valeur vide efface la longueur (NULL) : le besoin en tubes redevient
        # « non chiffré » plutôt que faux.
        if "longueur_tube_mm" in body:
            if not _mp_est_mandrin(row["categorie"]):
                raise HTTPException(400, "Longueur tube réservée aux mandrins.")
            v = body.get("longueur_tube_mm")
            try:
                v_f = float(v) if v not in (None, "") else None
            except (TypeError, ValueError):
                raise HTTPException(400, "Longueur tube invalide.") from None
            if v_f is not None and (v_f <= 0 or v_f > 100000):
                raise HTTPException(400, "Longueur tube hors bornes (1–100000 mm).")
            sets.append("longueur_tube_mm=?")
            params.append(v_f)

        # Grammage (g/m²) — sur toute matière : il sert au besoin adhésif en
        # kilos et à la fiche technique des autres. Une valeur vide l'efface.
        if "weight_gsm" in body:
            v = body.get("weight_gsm")
            try:
                v_int = int(float(v)) if v not in (None, "") else None
            except (TypeError, ValueError):
                raise HTTPException(400, "Grammage invalide.") from None
            if v_int is not None and (v_int <= 0 or v_int > 99999):
                raise HTTPException(400, "Grammage hors bornes (1–99999 g/m²).")
            sets.append("weight_gsm=?")
            params.append(v_int)

        # Épaisseur (µm) — fiche technique. Une valeur vide l'efface.
        if "epaisseur_um" in body:
            v = body.get("epaisseur_um")
            try:
                v_f = float(str(v).replace(",", ".")) if v not in (None, "") else None
            except (TypeError, ValueError):
                raise HTTPException(400, "Épaisseur invalide.") from None
            if v_f is not None and (v_f <= 0 or v_f > 10000):
                raise HTTPException(400, "Épaisseur hors bornes (1–10000 µm).")
            sets.append("epaisseur_um=?")
            params.append(v_f)

        if not sets and bascule is None and prix_unitaire is None:
            raise HTTPException(400, "Aucun champ à mettre à jour.")
        if prix_unitaire is not None and not categorie_prix_direct(row["categorie"]):
            raise HTTPException(
                400, "Prix de cette catégorie : à saisir dans Coûts matières.")

        sets.append("updated_at=strftime('%Y-%m-%dT%H:%M:%S','now','localtime')")
        params.append(matiere_id)

        if "palettes_par_pile" in body:
            if row["categorie"] != "palette":
                raise HTTPException(
                    400,
                    "Palettes par pile uniquement pour les références palette.",
                )
            try:
                ppp = float(body.get("palettes_par_pile") or 0)
            except (TypeError, ValueError):
                raise HTTPException(400, "Palettes par pile invalide.") from None
            if ppp <= 0:
                raise HTTPException(
                    400,
                    "Palettes par pile doit être une valeur positive.",
                )
        if "poids_palette_kg" in body and row["categorie"] != "palette":
            raise HTTPException(
                400,
                "Poids de la palette uniquement pour les références palette.",
            )
        if ("unites_par_palette" in body
                and not _mp_a_conditionnement(row["categorie"])
                and not _mp_is_adhesif(row["categorie"])):
            raise HTTPException(
                400,
                "Unités par palette uniquement pour cartons, adhésifs et mandrins.",
            )
        try:
            conn.execute(
                f"UPDATE matieres_premieres SET {', '.join(sets)} WHERE id=?",
                params,
            )
            if bascule == 1:
                passer_a_l_unite(conn, matiere_id)
            elif bascule == 0:
                repasser_a_la_palette(conn, matiere_id, upp_body)
            prix_change = False
            if prix_unitaire is not None:
                prix_change = _ecrire_prix_unitaire(
                    conn, matiere_id, prix_unitaire, "Saisi sur la fiche matière",
                    _now_paris().strftime("%Y-%m-%dT%H:%M:%S"), user.get("id"),
                    (user.get("nom") or user.get("email") or "").strip() or None,
                )
            conn.commit()
        except sqlite3.IntegrityError:
            conn.rollback()
            raise HTTPException(
                400,
                "Cette référence existe déjà dans cette catégorie.",
            ) from None
        if prix_change:
            # Même sens retour que la valorisation : Coûts matières suit.
            _mystock_prix.resync_depuis_mystock(
                conn, matiere_id, user_id=user.get("id"),
                user_name=(user.get("nom") or user.get("email") or "").strip() or None,
                origine="MyStock — fiche matière",
            )
            conn.commit()
    return {"ok": True}


@router.delete("/api/stock/matieres/{matiere_id}")
def delete_matiere_premiere(matiere_id: int, request: Request):
    require_stock_matieres_admin(request)
    with get_db() as conn:
        row = conn.execute(
            "SELECT id FROM matieres_premieres WHERE id=?", (matiere_id,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Matière non trouvée.")

        has_mvt = conn.execute(
            "SELECT 1 FROM mp_mouvements WHERE matiere_id=? LIMIT 1",
            (matiere_id,),
        ).fetchone()
        if has_mvt:
            stock = conn.execute(
                "SELECT quantite FROM mp_stock WHERE matiere_id=?",
                (matiere_id,),
            ).fetchone()
            qte = float(stock["quantite"]) if stock else 0.0
            if qte > 0:
                raise HTTPException(
                    400,
                    "Impossible de désactiver une matière avec du stock en cours.",
                )

        conn.execute(
            """
            UPDATE matieres_premieres
            SET actif=0,
                updated_at=strftime('%Y-%m-%dT%H:%M:%S','now','localtime')
            WHERE id=?
            """,
            (matiere_id,),
        )
        # Ses variantes fournisseur se ferment avec elle : les articles RVGI
        # qu'elles portaient redeviennent disponibles pour une autre matière.
        appariements = 0
        try:
            from app.services import mp_variantes as _mv
            appariements = _mv.fermer_matiere(conn, matiere_id)
        except sqlite3.OperationalError:
            pass
        conn.commit()
    return {"ok": True, "appariements_rvgi_restants": appariements}


@router.post("/api/stock/matieres/mouvement")
async def mouvement_matiere_premiere(request: Request):
    user = require_stock_write(request)
    body = await request.json()

    matiere_id = body.get("matiere_id")
    type_mvt = (body.get("type_mouvement") or "").strip().lower()
    if matiere_id is None:
        raise HTTPException(400, "matiere_id obligatoire")
    matiere_id = int(matiere_id)
    if type_mvt not in _MP_TYPES_MVT:
        raise HTTPException(400, "Type de mouvement invalide.")

    try:
        quantite = float(body.get("quantite", 0))
    except (TypeError, ValueError):
        raise HTTPException(400, "Quantité invalide.") from None

    ref_bl = (body.get("ref_bl") or "").strip() or None
    note = (body.get("note") or "").strip() or None
    # Les matières premières ne se gèrent plus par emplacement (décision produit) :
    # tout emplacement encore envoyé par un ancien client est ignoré, et les colonnes
    # emplacement_source / emplacement_dest sont désormais toujours écrites à NULL.
    emplacement_source = None
    emplacement_dest = None

    # Unité de saisie (adhésifs : kg | carton | palette). Absente ou vide = unité
    # de gestion de la catégorie, c'est-à-dire le comportement historique.
    unite_saisie = (body.get("unite_saisie") or "").strip().lower() or None

    if type_mvt in ("entree", "sortie") and quantite <= 0:
        raise HTTPException(400, "Quantité doit être positive.")
    if type_mvt == "ajustement" and quantite < 0:
        raise HTTPException(400, "Quantité invalide pour un ajustement.")

    created_by = user.get("id")
    created_by_name = (user.get("nom") or "").strip() or None

    # Laize (obligatoire pour les matières laizées)
    laize_id_raw = body.get("laize_id")
    laize_id: Optional[int] = None
    if laize_id_raw not in (None, ""):
        try:
            laize_id = int(laize_id_raw)
        except (TypeError, ValueError):
            raise HTTPException(400, "laize_id invalide.") from None

    # Prix €/m² de la réception (optionnel, uniquement pour bobines laizées)
    prix_eur_m2_mvt_raw = body.get("prix_eur_m2")
    prix_eur_m2_mvt: Optional[float] = None
    if prix_eur_m2_mvt_raw not in (None, ""):
        try:
            prix_eur_m2_mvt = float(prix_eur_m2_mvt_raw)
        except (TypeError, ValueError):
            raise HTTPException(400, "prix_eur_m2 invalide.") from None
        if prix_eur_m2_mvt < 0:
            raise HTTPException(400, "prix_eur_m2 négatif.")
        if prix_eur_m2_mvt > 1_000_000:
            raise HTTPException(400, "prix_eur_m2 hors limites.")

    with get_db() as conn:
        mp = conn.execute(
            """SELECT id, categorie, sous_section,
                      COALESCE(prix_par_laize, 0) AS prix_par_laize,
                      COALESCE(prix_eur_m2, 0) AS prix_matiere_eur_m2,
                      unites_par_palette, cartons_par_palette, kg_par_carton
               FROM matieres_premieres WHERE id=? AND actif=1""",
            (matiere_id,),
        ).fetchone()
        if not mp:
            raise HTTPException(404, "Matière non trouvée.")

        # Le stock MP s'alimente et se défalque tout seul : une entrée ou une
        # sortie saisie ici entrerait en concurrence avec les automatismes et
        # personne ne saurait plus lequel des deux a raison. Reste ouverte la
        # correction (ajustement, inventaire), et la consommation d'atelier.
        if type_mvt in ("entree", "sortie") and not _mp_est_consommable_atelier(mp):
            if user.get("role") not in _STOCK_MP_MOUVEMENT_ROLES:
                raise HTTPException(
                    403,
                    "Entrée et sortie de matière première réservées à "
                    "l'administration technique et à la direction. Les entrées "
                    "viennent des réceptions, les sorties du déstockage des "
                    "dossiers — pour corriger un écart, utiliser « Corriger le "
                    "stock » ou l'inventaire.",
                )

        unite_mp = _mp_unite_gestion(mp["categorie"])
        laizee = _mp_is_laizee(mp["categorie"])
        prix_par_laize_mode = bool(int(mp["prix_par_laize"] or 0))

        # Conversion de l'unité de saisie vers l'unité de gestion. On mémorise le
        # geste d'origine (quantite_saisie / unite_saisie) pour pouvoir réafficher
        # « −1 palette (1 200 kg) » dans l'historique.
        cond = _mp_conditionnement_adhesif(mp)
        facteur = _mp_facteur_saisie(unite_saisie, mp["categorie"], cond)
        quantite_saisie = quantite if unite_saisie else None
        if facteur != 1.0:
            quantite = quantite * facteur

        if laizee:
            if laize_id is None:
                raise HTTPException(400, "Laize obligatoire pour cette catégorie.")
            # Vérifier que la laize est bien associée à la matière
            assoc = conn.execute(
                "SELECT 1 FROM mp_matiere_laizes WHERE matiere_id=? AND laize_id=?",
                (matiere_id, laize_id),
            ).fetchone()
            if not assoc:
                raise HTTPException(400, "Cette laize n'est pas associée à cette matière.")
            stock = conn.execute(
                "SELECT quantite FROM mp_stock_laize WHERE matiere_id=? AND laize_id=?",
                (matiere_id, laize_id),
            ).fetchone()
        else:
            stock = conn.execute(
                "SELECT quantite FROM mp_stock WHERE matiere_id=?",
                (matiere_id,),
            ).fetchone()
        quantite_avant = float(stock["quantite"]) if stock else 0.0
        mvt_quantite = quantite

        if type_mvt == "entree":
            quantite_apres = quantite_avant + quantite
        elif type_mvt == "sortie":
            quantite_apres = quantite_avant - quantite
            if quantite_apres < 0:
                raise HTTPException(
                    400,
                    f"Stock insuffisant — stock actuel : {quantite_avant:g} {unite_mp}.",
                )
        elif type_mvt == "ajustement":
            quantite_apres = quantite
            mvt_quantite = abs(quantite_apres - quantite_avant)
        else:  # transfert
            quantite_apres = quantite_avant

        if laizee:
            # Met à jour mp_stock_laize
            conn.execute(
                """
                INSERT INTO mp_stock_laize (matiere_id, laize_id, quantite, updated_at, updated_by_name)
                VALUES (?,?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)
                ON CONFLICT(matiere_id, laize_id) DO UPDATE SET
                    quantite=excluded.quantite,
                    updated_at=excluded.updated_at,
                    updated_by_name=excluded.updated_by_name
                """,
                (matiere_id, laize_id, quantite_apres, created_by_name),
            )
            # Met à jour mp_stock global comme somme des stocks par laize
            total = conn.execute(
                "SELECT COALESCE(SUM(quantite), 0) AS s FROM mp_stock_laize WHERE matiere_id=?",
                (matiere_id,),
            ).fetchone()
            total_q = float(total["s"] or 0)
            conn.execute(
                """
                INSERT OR REPLACE INTO mp_stock(matiere_id, quantite, updated_at, updated_by_name)
                VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%S','now','localtime'), ?)
                """,
                (matiere_id, total_q, created_by_name),
            )
        else:
            conn.execute(
                """
                INSERT OR REPLACE INTO mp_stock(matiere_id, quantite, updated_at, updated_by_name)
                VALUES (
                    ?,
                    ?,
                    strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),
                    ?
                )
                """,
                (matiere_id, quantite_apres, created_by_name),
            )

        # Prix moyen pondéré (PMP) — uniquement sur entrée d'une matière laizée avec un prix fourni
        if laizee and type_mvt == "entree" and prix_eur_m2_mvt is not None and prix_eur_m2_mvt > 0:
            if prix_par_laize_mode:
                # PMP au niveau de la laize
                ancien_prix_row = conn.execute(
                    "SELECT prix_eur_m2 FROM mp_matiere_laizes WHERE matiere_id=? AND laize_id=?",
                    (matiere_id, laize_id),
                ).fetchone()
                ancien_prix = 0.0
                if ancien_prix_row and ancien_prix_row["prix_eur_m2"] is not None:
                    try:
                        ancien_prix = float(ancien_prix_row["prix_eur_m2"])
                    except (TypeError, ValueError):
                        ancien_prix = 0.0
                if quantite_avant > 0 and ancien_prix > 0:
                    nouveau_prix = (
                        (quantite_avant * ancien_prix) + (quantite * prix_eur_m2_mvt)
                    ) / (quantite_avant + quantite)
                else:
                    # Stock vide ou prix inconnu → on adopte le prix de cette entrée
                    nouveau_prix = prix_eur_m2_mvt
                conn.execute(
                    "UPDATE mp_matiere_laizes SET prix_eur_m2=? WHERE matiere_id=? AND laize_id=?",
                    (round(nouveau_prix, 6), matiere_id, laize_id),
                )
            else:
                # PMP au niveau matière (agrège toutes les laizes)
                ancien_prix = float(mp["prix_matiere_eur_m2"] or 0)
                stock_mat_row = conn.execute(
                    "SELECT COALESCE(quantite, 0) AS q FROM mp_stock WHERE matiere_id=?",
                    (matiere_id,),
                ).fetchone()
                # On utilise le stock matière AVANT l'entrée : le mp_stock vient d'être mis à jour,
                # donc on soustrait la quantité entrée pour retrouver l'état ancien
                stock_mat_apres = float(stock_mat_row["q"]) if stock_mat_row else 0.0
                stock_mat_avant = max(0.0, stock_mat_apres - quantite)
                if stock_mat_avant > 0 and ancien_prix > 0:
                    nouveau_prix = (
                        (stock_mat_avant * ancien_prix) + (quantite * prix_eur_m2_mvt)
                    ) / (stock_mat_avant + quantite)
                else:
                    nouveau_prix = prix_eur_m2_mvt
                conn.execute(
                    "UPDATE matieres_premieres SET prix_eur_m2=? WHERE id=?",
                    (round(nouveau_prix, 6), matiere_id),
                )
            # Le PMP devient le prix MyStock de la matière : il fait foi, donc il
            # descend aussi dans les déclinaisons lues par Coûts matières.
            _mystock_prix.resync_depuis_mystock(
                conn, matiere_id, user_name=created_by_name,
                origine="MyStock — PMP entrée en stock",
            )
        conn.execute(
            """
            INSERT INTO mp_mouvements (
                matiere_id, type_mouvement, quantite,
                quantite_avant, quantite_apres,
                ref_bl, note, emplacement_source, emplacement_dest,
                created_by, created_by_name, laize_id, prix_eur_m2,
                unite_saisie, quantite_saisie
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                matiere_id,
                type_mvt,
                mvt_quantite,
                quantite_avant,
                quantite_apres,
                ref_bl,
                note,
                emplacement_source,
                emplacement_dest,
                created_by,
                created_by_name,
                laize_id,
                prix_eur_m2_mvt,
                unite_saisie,
                quantite_saisie,
            ),
        )
        conn.commit()

    return {
        "ok": True,
        "quantite_apres": quantite_apres,
        "laize_id": laize_id,
        "unite": unite_mp,
    }


@router.get("/api/stock/matieres/{matiere_id}/mouvements")
def list_matiere_mouvements(matiere_id: int, request: Request):
    require_stock(request)
    with get_db() as conn:
        mp = conn.execute(
            "SELECT id FROM matieres_premieres WHERE id=?",
            (matiere_id,),
        ).fetchone()
        if not mp:
            raise HTTPException(404, "Matière non trouvée.")
        # La laize est jointe ici : sur une matière laizée, un mouvement sans sa
        # laize est illisible (« +1 bob. » sur laquelle des 4 laizes ?).
        # Tout l'historique est rendu : la fiche le pagine par 20.
        rows = conn.execute(
            """
            SELECT m.*, mp.reference, mp.designation,
                   l.label AS laize_label, l.valeur_mm AS laize_valeur_mm
            FROM mp_mouvements m
            JOIN matieres_premieres mp ON mp.id = m.matiere_id
            LEFT JOIN mp_laizes l ON l.id = m.laize_id
            WHERE m.matiere_id=?
            ORDER BY m.created_at DESC, m.id DESC
            """,
            (matiere_id,),
        ).fetchall()
    return [dict(r) for r in rows]


# ── Inventaire matière (par référence, aligné sur invV2 emplacement) ─────
_INVMAT_DEFAULT_INTERVAL_DAYS = 180


def _invmat_status(jours_depuis: Optional[float], intervalle: int) -> str:
    """Retourne 'vert' | 'orange' | 'rouge' selon le seuil configuré."""
    if jours_depuis is None:
        return "rouge"  # jamais inventoriée
    seuil = max(1, int(intervalle or _INVMAT_DEFAULT_INTERVAL_DAYS))
    ratio = jours_depuis / seuil
    if ratio < 0.5:
        return "vert"
    if ratio < 1.0:
        return "orange"
    return "rouge"


_INVMAT_STATUT_LABELS = {"rouge": "À faire", "orange": "Bientôt", "vert": "À jour"}


def matieres_inventaire_donnees(conn, categorie: str = "", statut: str = "", q: str = "") -> list[dict]:
    """Les lignes de l'export de l'inventaire matières, communes à l'Excel et au PDF.

    Une entrée par référence active, avec son stock par laize (laizes en stock
    ou portant un emplacement) et ses emplacements. Le métrage d'une bobine est
    le nombre de bobines × le métrage standard de la fiche. Les emplacements
    « NC … » (non-conformités) sont hors stock disponible.
    Les filtres sont ceux de l'écran : catégorie, statut, recherche.
    """
    from app.services.inventaire_matieres_export import est_nc

    rows = conn.execute(
        """
        SELECT mp.id, mp.reference, mp.designation, mp.categorie, mp.sous_section,
               mp.metres_lineaires_par_bobine AS ml,
               COALESCE(mp.intervalle_inventaire_jours, ?) AS intervalle_jours,
               COALESCE(s.quantite, 0) AS stock_actuel,
               (SELECT MAX(date_validation) FROM inventaires_matieres
                 WHERE matiere_id = mp.id) AS derniere_date,
               (SELECT operateur_nom FROM inventaires_matieres
                 WHERE matiere_id = mp.id
                 ORDER BY date_validation DESC, id DESC LIMIT 1) AS dernier_operateur
          FROM matieres_premieres mp
          LEFT JOIN mp_stock s ON s.matiere_id = mp.id
         WHERE mp.actif = 1
         ORDER BY mp.categorie, mp.sous_section, COALESCE(NULLIF(mp.designation, ''), mp.reference) COLLATE NOCASE
        """,
        (_INVMAT_DEFAULT_INTERVAL_DAYS,),
    ).fetchall()
    laizes: dict[int, list[dict]] = {}
    for r in conn.execute(
        """SELECT ml.matiere_id, ml.laize_id, l.valeur_mm, COALESCE(sl.quantite, 0) AS quantite
             FROM mp_matiere_laizes ml
             JOIN mp_laizes l ON l.id = ml.laize_id
             LEFT JOIN mp_stock_laize sl
               ON sl.matiere_id = ml.matiere_id AND sl.laize_id = ml.laize_id
            ORDER BY l.valeur_mm"""
    ).fetchall():
        laizes.setdefault(int(r["matiere_id"]), []).append(
            {"laize_id": int(r["laize_id"]), "laize_mm": float(r["valeur_mm"] or 0),
             "stock": float(r["quantite"] or 0)})
    empl_par_mat = _mp_emplacements_par_matiere(conn)
    valeur_laize = {int(r["id"]): float(r["valeur_mm"] or 0)
                    for r in conn.execute("SELECT id, valeur_mm FROM mp_laizes")}

    now = _now_paris().replace(tzinfo=None)
    cat_f, statut_f = (categorie or "").strip().lower(), (statut or "").strip().lower()
    q_f = (q or "").strip().lower()
    out = []
    for r in rows:
        cat = (r["categorie"] or "").lower()
        if cat_f and cat != cat_f:
            continue
        if q_f and q_f not in ((r["reference"] or "") + " " + (r["designation"] or "")).lower():
            continue
        derniere = _inv_date(r["derniere_date"])
        jours = (now - derniere).total_seconds() / 86400.0 if derniere else None
        st = _invmat_status(jours, r["intervalle_jours"])
        if statut_f and st != statut_f:
            continue
        laizee = _mp_is_laizee(cat)
        try:
            ml = float(r["ml"] or 0)
        except (TypeError, ValueError):
            ml = 0.0
        empls = []
        for e in empl_par_mat.get(int(r["id"]), []):
            empls.append({"emplacement": e["emplacement"], "laize_id": e["laize_id"],
                          "laize_mm": valeur_laize.get(e["laize_id"]) if e["laize_id"] else None,
                          "quantite": e["quantite"], "nc": est_nc(e["emplacement"]),
                          "maj_le": _inv_date(e["updated_at"]), "maj_par": e["updated_by_name"]})
        lz = []
        if laizee:
            for l in laizes.get(int(r["id"]), []):
                le = [e for e in empls if e["laize_id"] == l["laize_id"]]
                if not l["stock"] and not le:
                    continue
                lz.append({**l, "metres": round(l["stock"] * ml) if ml > 0 else None, "emplacements": le})
        stock = float(r["stock_actuel"] or 0)
        designation = (r["designation"] or "").strip() or (r["reference"] or "")
        ref = (r["reference"] or "").strip()
        out.append({
            "id": int(r["id"]),
            "categorie": cat,
            "categorie_label": _MP_CATEGORIE_LABELS.get(cat, (r["categorie"] or "").capitalize()),
            "sous_section": (r["sous_section"] or "").strip(),
            "designation": designation,
            "reference_si_diff": ref if ref and ref != designation else "",
            "stock": stock,
            "unite": _mp_unite_gestion(cat),
            "laizee": laizee,
            "metres": round(stock * ml) if laizee and ml > 0 else None,
            "laizes": lz,
            "emplacements": empls,
            "nc": sum(e["quantite"] for e in empls if e["nc"]),
            "derniere": derniere,
            "operateur": r["dernier_operateur"],
            "statut": st,
        })
    return out


@router.get("/api/stock/matieres/inventaire/export")
def matieres_inventaire_export(request: Request, format: str = "xlsx", categorie: str = "",
                               statut: str = "", q: str = ""):
    """Export de l'inventaire matières, en Excel (4 feuilles) ou en PDF (feuille de comptage).

    Les filtres de l'écran (catégorie, statut, recherche) s'appliquent.
    Mise en forme : `app/services/inventaire_matieres_export.py`.
    """
    user = require_stock(request)
    fmt = (format or "xlsx").strip().lower()
    if fmt not in ("xlsx", "pdf"):
        raise HTTPException(400, "Format : xlsx ou pdf.")
    from app.services import inventaire_matieres_export as ime
    with get_db() as conn:
        matieres = matieres_inventaire_donnees(conn, categorie, statut, q)
    etiquettes = []
    if categorie:
        etiquettes.append(_MP_CATEGORIE_LABELS.get(categorie.strip().lower(), categorie))
    if statut:
        etiquettes.append(ime.STATUTS.get(statut.strip().lower(), statut))
    if q:
        etiquettes.append(f"« {q.strip()} »")
    titre_filtre = " · ".join(etiquettes)
    now = _now_paris().replace(tzinfo=None)
    nom = f"inventaire-matieres-{now.strftime('%Y-%m-%d')}"
    if fmt == "pdf":
        par = (user.get("nom") or user.get("email") or "") if isinstance(user, dict) else ""
        contenu = ime.pdf(matieres, titre_filtre, now, par)
        return StreamingResponse(io.BytesIO(contenu), media_type="application/pdf",
                                 headers={"Content-Disposition": f'attachment; filename="{nom}.pdf"'})
    try:
        contenu = ime.classeur(matieres, titre_filtre, now)
    except ImportError as e:
        raise HTTPException(500, f"openpyxl indisponible : {e}") from None
    return StreamingResponse(
        io.BytesIO(contenu),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nom}.xlsx"'},
    )


@router.post("/api/stock/matieres/export-liste")
async def matieres_export_liste(request: Request):
    """Export Excel ou PDF de la liste Matières premières telle qu'affichée.

    Body : {"format": "xlsx"|"pdf", "titre", "sous_titre", "colonnes": [...],
    "lignes": [{"cellules": [...], "groupe": bool}]}. L'écran envoie ses
    lignes déjà filtrées et triées (cf. `app/services/export_tableau.py`).
    """
    user = require_stock(request)
    body = await request.json()
    fmt = str(body.get("format") or "xlsx").strip().lower()
    if fmt not in ("xlsx", "pdf"):
        raise HTTPException(400, "Format : xlsx ou pdf.")
    colonnes = [str(c) for c in (body.get("colonnes") or [])][:30]
    lignes = body.get("lignes") or []
    if not colonnes or not isinstance(lignes, list):
        raise HTTPException(400, "Colonnes et lignes requises.")
    if len(lignes) > 20000:
        raise HTTPException(400, "Liste trop longue pour un export (20 000 lignes max).")
    lignes = [l for l in lignes if isinstance(l, dict)]
    titre = str(body.get("titre") or "Matières premières")[:120]
    sous_titre = str(body.get("sous_titre") or "")[:300]
    from app.services import export_tableau as et
    now = _now_paris().replace(tzinfo=None)
    nom = f"matieres-premieres-{now.strftime('%Y-%m-%d')}"
    if fmt == "pdf":
        par = (user.get("nom") or user.get("email") or "") if isinstance(user, dict) else ""
        contenu = et.pdf(titre, sous_titre, colonnes, lignes, now, par)
        return StreamingResponse(io.BytesIO(contenu), media_type="application/pdf",
                                 headers={"Content-Disposition": f'attachment; filename="{nom}.pdf"'})
    try:
        contenu = et.classeur(titre, sous_titre, colonnes, lignes, now)
    except ImportError as e:
        raise HTTPException(500, f"openpyxl indisponible : {e}") from None
    return StreamingResponse(
        io.BytesIO(contenu),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nom}.xlsx"'},
    )


@router.get("/api/stock/matieres/inventaire")
def matieres_inventaire_liste(request: Request):
    """Liste des matières avec dernier inventaire, jours écoulés et statut couleur."""
    require_stock(request)
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT mp.id, mp.reference, mp.designation, mp.categorie, mp.couleur,
                   mp.unites_par_palette, mp.cartons_par_palette, mp.kg_par_carton,
                   COALESCE(mp.intervalle_inventaire_jours, ?) AS intervalle_jours,
                   COALESCE(s.quantite, 0) AS stock_actuel,
                   (SELECT MAX(date_validation) FROM inventaires_matieres
                    WHERE matiere_id = mp.id) AS derniere_date,
                   (SELECT COUNT(*) FROM inventaires_matieres
                    WHERE matiere_id = mp.id) AS nb_inventaires
            FROM matieres_premieres mp
            LEFT JOIN mp_stock s ON s.matiere_id = mp.id
            WHERE mp.actif = 1
            ORDER BY mp.categorie, mp.reference COLLATE NOCASE
            """,
            (_INVMAT_DEFAULT_INTERVAL_DAYS,),
        ).fetchall()

    now = _now_paris()
    result = []
    for r in rows:
        d = dict(r)
        derniere = d.get("derniere_date")
        jours = None
        if derniere:
            try:
                dt = datetime.fromisoformat(derniere.split(".")[0])
                jours = (now - dt).total_seconds() / 86400.0
            except (ValueError, TypeError):
                jours = None
        d["jours_depuis"] = round(jours, 1) if jours is not None else None
        d["statut"] = _invmat_status(jours, d["intervalle_jours"])
        d["unite"] = _mp_unite_gestion(d["categorie"])
        d["laizee"] = _mp_is_laizee(d["categorie"])
        _cond_l = _mp_conditionnement_adhesif(r)
        d["adhesif"] = _mp_is_adhesif(d["categorie"])
        d["kg_par_palette"] = _cond_l["kg_par_palette"]
        d["kg_par_carton"] = _cond_l["kg_par_carton"]
        d["unites_saisie"] = _mp_unites_saisie_disponibles(d["categorie"], _cond_l)
        result.append(d)
    return {"items": result}


@router.get("/api/stock/matieres/{matiere_id}/inventaire")
def matiere_inventaire_detail(matiere_id: int, request: Request):
    """Détail pour saisir l'inventaire d'une matière (une ligne par laize si laizée).

    Retourne : matiere, intervalle_jours, dernier_inventaire, lignes (stock actuel par laize).
    """
    require_stock(request)
    with get_db() as conn:
        mp = conn.execute(
            """SELECT id, reference, designation, categorie, couleur,
                      unites_par_palette, cartons_par_palette, kg_par_carton,
                      COALESCE(intervalle_inventaire_jours, ?) AS intervalle_jours
               FROM matieres_premieres WHERE id=? AND actif=1""",
            (_INVMAT_DEFAULT_INTERVAL_DAYS, matiere_id),
        ).fetchone()
        if not mp:
            raise HTTPException(404, "Matière non trouvée.")
        mp_d = dict(mp)
        laizee = _mp_is_laizee(mp_d["categorie"])
        mp_d["laizee"] = laizee
        mp_d["unite"] = _mp_unite_gestion(mp_d["categorie"])
        # Conditionnement : permet à l'UI de proposer un comptage en palettes ou
        # en cartons plutôt qu'en kilos pour les adhésifs.
        _cond_inv = _mp_conditionnement_adhesif(mp)
        mp_d["adhesif"] = _mp_is_adhesif(mp_d["categorie"])
        mp_d["cartons_par_palette"] = _cond_inv["cartons_par_palette"]
        mp_d["kg_par_carton"] = _cond_inv["kg_par_carton"]
        mp_d["kg_par_palette"] = _cond_inv["kg_par_palette"]
        mp_d["unites_saisie"] = _mp_unites_saisie_disponibles(mp_d["categorie"], _cond_inv)

        lignes: list[dict] = []
        if laizee:
            rows = conn.execute(
                """SELECT ml.laize_id, l.valeur_mm, l.label,
                          COALESCE(sl.quantite, 0) AS quantite
                   FROM mp_matiere_laizes ml
                   JOIN mp_laizes l ON l.id = ml.laize_id
                   LEFT JOIN mp_stock_laize sl
                     ON sl.matiere_id = ml.matiere_id AND sl.laize_id = ml.laize_id
                   WHERE ml.matiere_id = ? AND COALESCE(l.actif, 1) = 1
                   ORDER BY COALESCE(l.ordre, 999), l.valeur_mm""",
                (matiere_id,),
            ).fetchall()
            for r in rows:
                lignes.append({
                    "laize_id": r["laize_id"],
                    "valeur_mm": r["valeur_mm"],
                    "label": r["label"] or (str(r["valeur_mm"]) + " mm" if r["valeur_mm"] else "—"),
                    "stock_actuel": float(r["quantite"] or 0),
                })
        else:
            stock = conn.execute(
                "SELECT COALESCE(quantite, 0) AS quantite FROM mp_stock WHERE matiere_id=?",
                (matiere_id,),
            ).fetchone()
            lignes.append({
                "laize_id": None,
                "valeur_mm": None,
                "label": mp_d["reference"],
                "stock_actuel": float(stock["quantite"]) if stock else 0.0,
            })

        derniere = conn.execute(
            """SELECT MAX(date_validation) AS d FROM inventaires_matieres WHERE matiere_id=?""",
            (matiere_id,),
        ).fetchone()
        mp_d["derniere_date"] = derniere["d"] if derniere else None

    return {"matiere": mp_d, "lignes": lignes}


def _inv_zone(valeur, idx: int, nom: str) -> Optional[float]:
    """Quantité comptée dans une zone — None quand elle n'a pas été comptée.

    La distinction compte : une zone laissée vide veut dire « pas regardé »,
    et zéro veut dire « regardé, il n'y a rien ». Écraser l'un par l'autre
    ferait disparaître du stock à chaque inventaire partiel.
    """
    if valeur in (None, ""):
        return None
    try:
        v = float(str(valeur).replace(",", "."))
    except (TypeError, ValueError):
        raise HTTPException(400, f"Ligne {idx + 1} : quantité {nom} invalide.") from None
    if v < 0:
        raise HTTPException(400, f"Ligne {idx + 1} : quantité {nom} négative.")
    return v


def _inv_ecrire_zones(conn, matiere_id: int, laize_id: Optional[int],
                      q_magasin: Optional[float], q_production: Optional[float]) -> None:
    """Reporte le détail par zone sur la ligne de stock. Best-effort.

    `quantite` n'est jamais touchée ici : elle reste la quantité qui fait foi,
    écrite par le chemin habituel. Ces deux colonnes ne sont qu'un souvenir du
    dernier comptage — leur échec ne doit pas faire perdre un inventaire.
    """
    if q_magasin is None and q_production is None:
        return
    try:
        if laize_id is not None:
            conn.execute(
                "UPDATE mp_stock_laize SET quantite_magasin=?, quantite_production=? "
                " WHERE matiere_id=? AND laize_id=?",
                (q_magasin, q_production, matiere_id, laize_id))
        else:
            conn.execute(
                "UPDATE mp_stock SET quantite_magasin=?, quantite_production=? "
                " WHERE matiere_id=?",
                (q_magasin, q_production, matiere_id))
    except sqlite3.Error:
        pass


@router.post("/api/stock/matieres/{matiere_id}/inventaire")
async def matiere_inventaire_valider(matiere_id: int, request: Request):
    """Valide l'inventaire d'une matière.

    Body : { lignes: [{ laize_id, quantite_comptee, unite_saisie, commentaire }] }.
    Pour chaque ligne : calcule l'écart, crée un mp_mouvements type='ajustement'
    si écart != 0 (avec note auto), met à jour mp_stock/mp_stock_laize,
    et insère un enregistrement dans inventaires_matieres.

    `unite_saisie` permet de compter un adhésif en palettes ou en cartons plutôt
    qu'en kilos ; la conversion vers l'unité de gestion est faite ici, et le geste
    d'origine est conservé pour l'historique.
    """
    user = require_stock_write(request)
    body = await request.json()
    lignes_in = body.get("lignes") or []
    if not isinstance(lignes_in, list) or not lignes_in:
        raise HTTPException(400, "Aucune ligne d'inventaire fournie.")

    created_by = user.get("id")
    operateur_email = user.get("email")
    operateur_nom = (user.get("nom") or "").strip() or None
    now_dt = _now_paris()
    now = now_dt.isoformat()
    note_date = now_dt.strftime("%d/%m/%Y")

    with get_db() as conn:
        mp = conn.execute(
            """SELECT id, reference, categorie,
                      unites_par_palette, cartons_par_palette, kg_par_carton
               FROM matieres_premieres WHERE id=? AND actif=1""",
            (matiere_id,),
        ).fetchone()
        if not mp:
            raise HTTPException(404, "Matière non trouvée.")
        laizee = _mp_is_laizee(mp["categorie"])
        unite = _mp_unite_gestion(mp["categorie"])
        cond_inv = _mp_conditionnement_adhesif(mp)

        results = []
        for idx, li in enumerate(lignes_in):
            laize_id_raw = li.get("laize_id")
            laize_id: Optional[int] = None
            if laize_id_raw not in (None, ""):
                try:
                    laize_id = int(laize_id_raw)
                except (TypeError, ValueError):
                    raise HTTPException(400, f"Ligne {idx + 1} : laize_id invalide.") from None

            if laizee and laize_id is None:
                raise HTTPException(400, f"Ligne {idx + 1} : laize obligatoire (matière laizée).")
            if not laizee and laize_id is not None:
                # Ignorer silencieusement le laize_id sur matière non laizée
                laize_id = None

            # Deux zones comptées séparément, ou un seul total : les deux
            # formes sont acceptées. `quantite_comptee` reste ce qui fait foi ;
            # quand les zones sont renseignées, c'est leur somme, et l'ancien
            # écran continue de fonctionner sans rien envoyer de plus.
            q_magasin = _inv_zone(li.get("quantite_magasin"), idx, "magasin")
            q_production = _inv_zone(li.get("quantite_production"), idx, "production")
            if q_magasin is not None or q_production is not None:
                q_comptee = (q_magasin or 0.0) + (q_production or 0.0)
            else:
                try:
                    q_comptee = float(li.get("quantite_comptee"))
                except (TypeError, ValueError):
                    raise HTTPException(400, f"Ligne {idx + 1} : quantite_comptee invalide.") from None
            if q_comptee < 0:
                raise HTTPException(400, f"Ligne {idx + 1} : quantité négative.")

            # Unité de comptage → unité de gestion
            unite_saisie_li = (li.get("unite_saisie") or "").strip().lower() or None
            facteur_li = _mp_facteur_saisie(unite_saisie_li, mp["categorie"], cond_inv)
            q_saisie_li = q_comptee if unite_saisie_li else None
            if facteur_li != 1.0:
                q_comptee = q_comptee * facteur_li
                # Les zones se convertissent avec le même facteur : compter
                # « 2 palettes en magasin » et « 1 en production » doit donner
                # les mêmes kilos que compter « 3 palettes » tout court.
                if q_magasin is not None:
                    q_magasin = q_magasin * facteur_li
                if q_production is not None:
                    q_production = q_production * facteur_li

            commentaire = (li.get("commentaire") or "").strip() or None

            # Stock actuel avant
            if laizee:
                assoc = conn.execute(
                    "SELECT 1 FROM mp_matiere_laizes WHERE matiere_id=? AND laize_id=?",
                    (matiere_id, laize_id),
                ).fetchone()
                if not assoc:
                    raise HTTPException(400, f"Ligne {idx + 1} : laize non associée à la matière.")
                stk_row = conn.execute(
                    "SELECT quantite FROM mp_stock_laize WHERE matiere_id=? AND laize_id=?",
                    (matiere_id, laize_id),
                ).fetchone()
            else:
                stk_row = conn.execute(
                    "SELECT quantite FROM mp_stock WHERE matiere_id=?",
                    (matiere_id,),
                ).fetchone()
            q_avant = float(stk_row["quantite"]) if stk_row and stk_row["quantite"] is not None else 0.0
            ecart = q_comptee - q_avant

            # Note auto : "Inventaire du 09/07/2026 — écart : +2 bob." (ou "écart : 0 …" si RAS)
            sign = "+" if ecart > 0 else ""
            if abs(ecart - round(ecart)) < 1e-6:
                ecart_txt = f"{sign}{int(round(ecart))}"
            else:
                ecart_txt = f"{sign}{ecart:.3f}"
            note_auto = f"Inventaire du {note_date} — écart : {ecart_txt} {unite}"
            if commentaire:
                note_auto += f" | {commentaire}"

            # Update stock uniquement si écart réel (évite une écriture inutile pour un inventaire à zéro)
            if abs(ecart) > 1e-9:
                if laizee:
                    conn.execute(
                        """INSERT INTO mp_stock_laize (matiere_id, laize_id, quantite, updated_at, updated_by_name)
                           VALUES (?,?,?,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),?)
                           ON CONFLICT(matiere_id, laize_id) DO UPDATE SET
                               quantite=excluded.quantite,
                               updated_at=excluded.updated_at,
                               updated_by_name=excluded.updated_by_name""",
                        (matiere_id, laize_id, q_comptee, operateur_nom),
                    )
                    total = conn.execute(
                        "SELECT COALESCE(SUM(quantite), 0) AS s FROM mp_stock_laize WHERE matiere_id=?",
                        (matiere_id,),
                    ).fetchone()
                    conn.execute(
                        """INSERT OR REPLACE INTO mp_stock(matiere_id, quantite, updated_at, updated_by_name)
                           VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%S','now','localtime'), ?)""",
                        (matiere_id, float(total["s"] or 0), operateur_nom),
                    )
                else:
                    conn.execute(
                        """INSERT OR REPLACE INTO mp_stock(matiere_id, quantite, updated_at, updated_by_name)
                           VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%S','now','localtime'), ?)""",
                        (matiere_id, q_comptee, operateur_nom),
                    )

            # Trace mp_mouvements TOUJOURS (écart nul inclus) — un inventaire est un acte administratif
            cur = conn.execute(
                """INSERT INTO mp_mouvements (
                       matiere_id, type_mouvement, quantite,
                       quantite_avant, quantite_apres,
                       ref_bl, note, emplacement_source, emplacement_dest,
                       created_by, created_by_name, laize_id, prix_eur_m2,
                       unite_saisie, quantite_saisie
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    matiere_id,
                    "ajustement",
                    abs(ecart),
                    q_avant,
                    q_comptee,
                    None,
                    note_auto,
                    None,
                    None,
                    created_by,
                    operateur_nom,
                    laize_id,
                    None,
                    unite_saisie_li,
                    q_saisie_li,
                ),
            )
            mouvement_id = cur.lastrowid

            # Trace inventaire (toujours, écart nul inclus)
            conn.execute(
                """INSERT INTO inventaires_matieres (
                       matiere_id, laize_id, quantite_avant, quantite_comptee,
                       ecart, commentaire, operateur_email, operateur_nom,
                       date_validation, mouvement_id, unite_saisie, quantite_saisie,
                       quantite_magasin, quantite_production
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    matiere_id,
                    laize_id,
                    q_avant,
                    q_comptee,
                    ecart,
                    commentaire,
                    operateur_email,
                    operateur_nom,
                    now,
                    mouvement_id,
                    unite_saisie_li,
                    q_saisie_li,
                    q_magasin,
                    q_production,
                ),
            )
            # Le détail par zone se reporte que l'inventaire ait bougé le
            # stock ou non : un comptage sans écart est un comptage quand même,
            # et c'est lui qui dit où se trouve la matière.
            _inv_ecrire_zones(conn, matiere_id, laize_id if laizee else None,
                              q_magasin, q_production)
            results.append({
                "laize_id": laize_id,
                "quantite_avant": q_avant,
                "quantite_comptee": q_comptee,
                "quantite_magasin": q_magasin,
                "quantite_production": q_production,
                "ecart": ecart,
                "mouvement_id": mouvement_id,
            })
        conn.commit()

    log_action(
        user=user,
        action="INVENTAIRE",
        module="stock",
        objet=f"Matière #{matiere_id} ({mp['reference']})",
        detail={"lignes": len(results), "total_ecart": sum(r["ecart"] for r in results)},
        ip=request.client.host if request.client else None,
    )
    return {"success": True, "matiere_id": matiere_id, "lignes": results}


@router.get("/api/stock/matieres/{matiere_id}/inventaires")
def matiere_inventaires_historique(matiere_id: int, request: Request, limit: int = 100):
    """Historique des inventaires d'une matière."""
    require_stock(request)
    with get_db() as conn:
        rows = conn.execute(
            """SELECT im.*, l.valeur_mm, l.label AS laize_label
               FROM inventaires_matieres im
               LEFT JOIN mp_laizes l ON l.id = im.laize_id
               WHERE im.matiere_id = ?
               ORDER BY im.date_validation DESC
               LIMIT ?""",
            (matiere_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


@router.patch("/api/stock/matieres/{matiere_id}/intervalle-inventaire")
async def matiere_set_intervalle(matiere_id: int, request: Request):
    """Ajuste l'intervalle d'inventaire (jours) d'une matière — admin matière."""
    user = require_stock_write(request)
    if user.get("role") not in _STOCK_MATIERES_ADMIN_ROLES:
        raise HTTPException(403, "Réservé aux administrateurs matières.")
    body = await request.json()
    try:
        jours = int(body.get("intervalle_inventaire_jours"))
    except (TypeError, ValueError):
        raise HTTPException(400, "intervalle_inventaire_jours invalide.") from None
    if jours < 1 or jours > 3650:
        raise HTTPException(400, "Intervalle hors bornes (1–3650 jours).")
    with get_db() as conn:
        ex = conn.execute("SELECT id FROM matieres_premieres WHERE id=?", (matiere_id,)).fetchone()
        if not ex:
            raise HTTPException(404, "Matière non trouvée.")
        conn.execute(
            "UPDATE matieres_premieres SET intervalle_inventaire_jours=? WHERE id=?",
            (jours, matiere_id),
        )
        conn.commit()
    return {"success": True, "matiere_id": matiere_id, "intervalle_inventaire_jours": jours}


# ── Produits finis (onglet dédié — source : produits / mouvements_stock) ──
_PF_MVT_SQL = f"""
    SELECT m.id, p.id AS produit_id, p.reference, p.designation, m.type_mouvement AS type,
           m.quantite, m.quantite_avant, m.quantite_apres,
           p.unite, m.emplacement, m.note AS commentaire,
           COALESCE(NULLIF(TRIM(m.created_by_name),''), u.nom, m.created_by) AS user_login,
           m.created_at AS date_mouvement
    FROM mouvements_stock m
    JOIN produits p ON p.id = m.produit_id
    {_STOCK_USER_JOIN}
"""


def _pf_compose_note(body: dict) -> str:
    parts: list[str] = []
    no_of = (body.get("no_of") or "").strip()
    if no_of:
        parts.append("OF " + no_of)
    motif = (body.get("motif_destinataire") or "").strip()
    if motif:
        parts.append("Motif : " + motif)
    com = (body.get("commentaire") or "").strip()
    if com:
        parts.append(com)
    return " | ".join(parts)


def _pf_ensure_produit_id(
    conn: sqlite3.Connection,
    reference: str,
    designation: str,
    unite: str,
    now: str,
    produit_type: str = "fabrique",
) -> int:
    ref = canoniser_reference_produit(reference)
    row = conn.execute(
        "SELECT id, designation, unite, type FROM produits WHERE reference=?", (ref,)
    ).fetchone()
    des = designation.strip() or ref
    u = (unite or "").strip() or "étiquette"
    if row:
        existing_type = row["type"] or "fabrique"
        if existing_type != produit_type:
            label_existing = "produit fabriqué" if existing_type == "fabrique" else "produit de négoce"
            label_wanted = "produit de négoce" if produit_type == "negoce" else "produit fabriqué"
            raise HTTPException(
                409,
                f"La référence {ref} est déjà enregistrée comme {label_existing}. "
                f"Impossible de l'utiliser comme {label_wanted}.",
            )
        conn.execute(
            "UPDATE produits SET designation=?, unite=?, updated_at=? WHERE id=?",
            (des, u, now, row["id"]),
        )
        return int(row["id"])
    cur = conn.execute(
        "INSERT INTO produits (reference, designation, description, unite, type, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (ref, des, "", u, produit_type, now, now),
    )
    return int(cur.lastrowid)


def _pf_list_stock_rows(conn: sqlite3.Connection, produit_type: str = "fabrique") -> list:
    """Stock PF/négoce : lots FIFO, repli sur stock_emplacements. Filtré par type."""
    rows = conn.execute(
        """
        SELECT
            p.id AS produit_id,
            p.reference,
            p.designation,
            p.unite,
            l.emplacement,
            SUM(l.quantite_restante) AS quantite,
            MAX(l.date_entree) AS derniere_entree
        FROM lots_stock l
        JOIN produits p ON p.id = l.produit_id
        WHERE l.quantite_restante > 0.0001
          AND COALESCE(p.type, 'fabrique') = ?
        GROUP BY l.emplacement, p.id, p.reference, p.designation, p.unite
        ORDER BY p.reference ASC, l.emplacement ASC
        """,
        (produit_type,),
    ).fetchall()
    if rows:
        return rows
    return conn.execute(
        """
        SELECT
            p.id AS produit_id,
            p.reference,
            p.designation,
            p.unite,
            s.emplacement,
            s.quantite,
            (
                SELECT MAX(m.created_at)
                FROM mouvements_stock m
                WHERE m.produit_id = s.produit_id
                  AND m.emplacement = s.emplacement
                  AND m.type_mouvement = 'entree'
            ) AS derniere_entree
        FROM stock_emplacements s
        JOIN produits p ON p.id = s.produit_id
        WHERE s.quantite > 0.0001
          AND COALESCE(p.type, 'fabrique') = ?
        ORDER BY p.reference ASC, s.emplacement ASC
        """,
        (produit_type,),
    ).fetchall()


def _pf_kpis(conn: sqlite3.Connection, produit_type: str = "fabrique") -> dict:
    today = _now_paris().strftime("%Y-%m-%d")
    refs = conn.execute(
        """
        SELECT COUNT(DISTINCT l.produit_id) AS n
        FROM (
            SELECT produit_id FROM lots_stock WHERE quantite_restante > 0.0001
            UNION
            SELECT produit_id FROM stock_emplacements WHERE quantite > 0.0001
        ) l
        JOIN produits p ON p.id = l.produit_id
        WHERE COALESCE(p.type, 'fabrique') = ?
        """,
        (produit_type,),
    ).fetchone()
    empl = conn.execute(
        """
        SELECT COUNT(DISTINCT l.emplacement) AS n
        FROM (
            SELECT ls.emplacement, ls.produit_id FROM lots_stock ls WHERE ls.quantite_restante > 0.0001
            UNION
            SELECT s.emplacement, s.produit_id FROM stock_emplacements s WHERE s.quantite > 0.0001
        ) l
        JOIN produits p ON p.id = l.produit_id
        WHERE COALESCE(p.type, 'fabrique') = ?
        """,
        (produit_type,),
    ).fetchone()
    mvt_today = conn.execute(
        """
        SELECT COUNT(*) AS n
        FROM mouvements_stock m
        JOIN produits p ON p.id = m.produit_id
        WHERE m.created_at >= ?
          AND m.type_mouvement IN ('entree', 'sortie')
          AND COALESCE(p.type, 'fabrique') = ?
        """,
        (today + "T00:00:00", produit_type),
    ).fetchone()
    total_mvt = conn.execute(
        """
        SELECT COUNT(*) AS n
        FROM mouvements_stock m
        JOIN produits p ON p.id = m.produit_id
        WHERE COALESCE(p.type, 'fabrique') = ?
        """,
        (produit_type,),
    ).fetchone()
    return {
        "references": int(refs["n"] or 0) if refs else 0,
        "mouvements_aujourdhui": int(mvt_today["n"] or 0) if mvt_today else 0,
        "emplacements_occupes": int(empl["n"] or 0) if empl else 0,
        "total_mouvements": int(total_mvt["n"] or 0) if total_mvt else 0,
    }


def _pf_normalize_mvt_row(r) -> dict:
    d = dict(r)
    t = (d.get("type") or d.get("type_mouvement") or "").strip().lower()
    if t in ("entree", "sortie"):
        d["type"] = t
    d["date_mouvement"] = d.get("date_mouvement") or d.get("created_at")
    d["user_login"] = d.get("user_login") or d.get("created_by_name") or d.get("created_by")
    return d


@router.get("/api/stock/produits-finis")
def list_produits_finis(request: Request):
    require_stock(request)
    with get_db() as conn:
        stock_rows = _pf_list_stock_rows(conn, produit_type="fabrique")
        catalogue = conn.execute(
            "SELECT reference, designation, unite FROM produits "
            "WHERE COALESCE(type,'fabrique')='fabrique' ORDER BY reference ASC"
        ).fetchall()
        kpis = _pf_kpis(conn, produit_type="fabrique")
    return {
        "stock": [
            {
                "produit_id": r["produit_id"],
                "reference": r["reference"],
                "designation": r["designation"],
                "unite": r["unite"],
                "emplacement": r["emplacement"],
                "quantite": float(r["quantite"] or 0),
                "derniere_entree": r["derniere_entree"],
            }
            for r in stock_rows
        ],
        "catalogue": [dict(r) for r in catalogue],
        "kpis": kpis,
    }


@router.get("/api/stock/produits-finis/mouvements")
def list_produits_finis_mouvements(request: Request, limit: int = 20):
    require_stock(request)
    limit = max(1, min(int(limit or 20), 100))
    with get_db() as conn:
        rows = conn.execute(
            _PF_MVT_SQL
            + """
            WHERE m.type_mouvement IN ('entree', 'sortie')
            ORDER BY m.created_at DESC, m.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [_pf_normalize_mvt_row(r) for r in rows]


@router.get("/api/stock/produits-finis/{reference}")
def get_produit_fini_detail(reference: str, request: Request):
    require_stock(request)
    ref = (reference or "").strip().upper()
    if not ref:
        raise HTTPException(400, "Référence obligatoire.")
    with get_db() as conn:
        cat = conn.execute(
            "SELECT id, reference, designation, unite FROM produits WHERE reference=?",
            (ref,),
        ).fetchone()
        if not cat:
            raise HTTPException(404, "Référence non trouvée.")
        produit_id = cat["id"]
        stock_rows = conn.execute(
            """
            SELECT emplacement, SUM(quantite_restante) AS quantite
            FROM lots_stock
            WHERE produit_id=? AND quantite_restante > 0.0001
            GROUP BY emplacement
            ORDER BY emplacement ASC
            """,
            (produit_id,),
        ).fetchall()
        if not stock_rows:
            stock_rows = conn.execute(
                """
                SELECT emplacement, quantite
                FROM stock_emplacements
                WHERE produit_id=? AND quantite > 0.0001
                ORDER BY emplacement ASC
                """,
                (produit_id,),
            ).fetchall()
        historique = conn.execute(
            _PF_MVT_SQL
            + """
            WHERE p.id=?
            ORDER BY m.created_at DESC, m.id DESC
            """,
            (produit_id,),
        ).fetchall()
    stock_total = sum(float(r["quantite"] or 0) for r in stock_rows)
    return {
        "reference": ref,
        "designation": cat["designation"],
        "unite": cat["unite"],
        "stock_total": stock_total,
        "emplacements": [
            {
                "emplacement": r["emplacement"],
                "quantite": float(r["quantite"] or 0),
                "unite": cat["unite"],
            }
            for r in stock_rows
        ],
        "historique": [_pf_normalize_mvt_row(r) for r in historique],
    }


def _pf_validate_mouvement_body(body: dict) -> tuple[str, str, str, float, str]:
    reference = canoniser_reference_produit(body.get("reference"))
    designation = (body.get("designation") or "").strip()
    emplacement = (body.get("emplacement") or "").strip().upper()
    unite = (body.get("unite") or "étiquette").strip() or "étiquette"
    if not reference:
        raise HTTPException(400, "Référence obligatoire.")
    if not emplacement:
        raise HTTPException(400, "Emplacement obligatoire.")
    if not _is_valid_emplacement(emplacement):
        raise HTTPException(400, f"Format emplacement invalide : {emplacement}")
    try:
        quantite = float(body.get("quantite", 0))
    except (TypeError, ValueError):
        raise HTTPException(400, "Quantité invalide.") from None
    if quantite < 0.01:
        raise HTTPException(400, "Quantité invalide — minimum 0,01.")
    if not designation:
        designation = reference
    return reference, designation, _normalize_emplacement(emplacement), quantite, unite


@router.get("/api/stock/pf/conditionnement")
def pf_conditionnement(request: Request,
                       ref_produit: Optional[str] = None,
                       no_dossier: Optional[str] = None,
                       unite: Optional[str] = None,
                       machine: Optional[str] = None):
    """Conditionnement d'une référence : palette par défaut + unités par palette.

    Sert la modale « Entrée Z1 » : le type de palette et le nombre de palettes
    sont deux informations que la fiche technique porte déjà, et que l'opérateur
    ne devrait pas ressaisir sous chaque bobine qui sort de machine.

    `no_dossier` suffit : la référence produit et la machine en sont déduites
    (le tie-breaker machine change la fiche retenue quand une référence est
    déclinée par machine). `unite` n'est à passer que pour forcer une unité de
    vente différente de celle du produit MyStock.
    """
    require_stock(request)
    ref = (ref_produit or "").strip()
    dossier = (no_dossier or "").strip()
    machine_nom = (machine or "").strip()

    with get_db() as conn:
        if dossier and (not ref or not machine_nom):
            row = conn.execute(
                """SELECT pe.ref_produit, m.nom AS machine_nom
                   FROM planning_entries pe
                   LEFT JOIN machines m ON m.id = pe.machine_id
                   WHERE pe.reference = ? OR pe.numero_of = ?
                   ORDER BY pe.id DESC LIMIT 1""",
                (dossier, dossier),
            ).fetchone()
            if row:
                ref = ref or (row["ref_produit"] or "").strip()
                machine_nom = machine_nom or (row["machine_nom"] or "").strip()

        if not ref:
            raise HTTPException(400, "ref_produit ou no_dossier requis")

        unite_vente = (unite or "").strip()
        if not unite_vente:
            prow = conn.execute(
                "SELECT unite FROM produits WHERE UPPER(TRIM(reference)) = ? LIMIT 1",
                (ref.upper(),),
            ).fetchone()
            if prow:
                unite_vente = (prow["unite"] or "").strip()
        # Reference pas encore creee dans MyStock : l'entree Z1 la creera avec
        # l'unite par defaut, autant calculer le conditionnement avec celle-la.
        if not unite_vente:
            unite_vente = STOCK_UNITE_VENTE_DEFAUT

        data = conditionnement_produit(conn, ref, machine_nom, unite_vente)

    data["no_dossier"] = dossier or None
    data["machine"] = machine_nom or None
    return data


@router.post("/api/stock/produits-finis/entree")
async def produit_fini_entree(request: Request):
    """Entrée PF avec auto-création de la référence si elle n'existe pas encore.

    `no_dossier` et `palettes` sont acceptés comme sur /api/stock/mouvement :
    une entrée Z1 sur une référence toute neuve doit être rattachée à son
    dossier de production comme les autres, sinon la production du dossier
    disparaît des statistiques au seul motif que le produit était nouveau.
    """
    user = require_stock_write(request)
    body = await request.json()
    reference, designation, emplacement, quantite, unite = _pf_validate_mouvement_body(body)
    note = _pf_compose_note(body)
    no_dossier = (body.get("no_dossier") or "").strip() or None
    palettes_clean = _parse_palettes_body(body.get("palettes"))
    now = _now_paris().isoformat()

    with get_db() as conn:
        _check_palettes(conn, palettes_clean)
        produit_id = _pf_ensure_produit_id(conn, reference, designation, unite, now)
        result, ref_audit, audit_action = _apply_stock_mouvement(
            conn, user, produit_id, emplacement, "entree", quantite, note,
            no_dossier=no_dossier,
        )
        _insert_palettes(conn, result.get("mouvement_id"), palettes_clean)
        conn.commit()

    log_action(
        user=user,
        action=audit_action,
        module="stock",
        objet=f"PF entrée {ref_audit} +{quantite:g} @ {emplacement}"
              + (f" · dossier {no_dossier}" if no_dossier else "")
              + (f" · {sum(n for _, n in palettes_clean)} palette(s)" if palettes_clean else ""),
        detail={"type_mouvement": "entree", "quantite": quantite,
                "no_dossier": no_dossier,
                "palettes": [{"matiere_id": m, "nombre": n} for m, n in palettes_clean]},
        ip=request.client.host if request.client else None,
    )
    return {"ok": True, **result}


@router.post("/api/stock/produits-finis/sortie")
async def produit_fini_sortie(request: Request):
    user = require_stock_write(request)
    body = await request.json()
    reference, designation, emplacement, quantite, unite = _pf_validate_mouvement_body(body)
    note = _pf_compose_note(body)
    now = _now_paris().isoformat()

    with get_db() as conn:
        produit_id = _pf_ensure_produit_id(conn, reference, designation, unite, now)
        ex = conn.execute(
            "SELECT quantite FROM stock_emplacements WHERE produit_id=? AND emplacement=?",
            (produit_id, emplacement),
        ).fetchone()
        stock = float(ex["quantite"]) if ex else 0.0
        if quantite > stock + 0.0001:
            raise HTTPException(
                400,
                f"Stock insuffisant — disponible : {stock:g} {unite}.",
            )
        result, ref_audit, audit_action = _apply_stock_mouvement(
            conn, user, produit_id, emplacement, "sortie", quantite, note,
            expe_depart_id=_validate_expe_depart_id(conn, body.get("expe_depart_id")),
        )
        conn.commit()

    log_action(
        user=user,
        action=audit_action,
        module="stock",
        objet=f"PF sortie {ref_audit} -{quantite:g} @ {emplacement}",
        detail={"type_mouvement": "sortie", "quantite": quantite},
        ip=request.client.host if request.client else None,
    )
    return {"ok": True, **result}


# ── Produits de négoce ─────────────────────────────────────────────
# Même mécanique que produits-finis, filtrée sur type='negoce'.

@router.get("/api/stock/negoce")
def list_negoce(request: Request):
    require_stock(request)
    with get_db() as conn:
        stock_rows = _pf_list_stock_rows(conn, produit_type="negoce")
        catalogue = conn.execute(
            "SELECT reference, designation, unite FROM produits "
            "WHERE COALESCE(type,'fabrique')='negoce' ORDER BY reference ASC"
        ).fetchall()
        kpis = _pf_kpis(conn, produit_type="negoce")
    return {
        "stock": [
            {
                "produit_id": r["produit_id"],
                "reference": r["reference"],
                "designation": r["designation"],
                "unite": r["unite"],
                "emplacement": r["emplacement"],
                "quantite": float(r["quantite"] or 0),
                "derniere_entree": r["derniere_entree"],
            }
            for r in stock_rows
        ],
        "catalogue": [dict(r) for r in catalogue],
        "kpis": kpis,
    }


@router.get("/api/stock/negoce/mouvements")
def list_negoce_mouvements(request: Request, limit: int = 20):
    require_stock(request)
    limit = max(1, min(int(limit or 20), 100))
    with get_db() as conn:
        rows = conn.execute(
            _PF_MVT_SQL
            + """
            WHERE m.type_mouvement IN ('entree', 'sortie')
              AND COALESCE(p.type, 'fabrique') = 'negoce'
            ORDER BY m.created_at DESC, m.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [_pf_normalize_mvt_row(r) for r in rows]


@router.get("/api/stock/negoce/{reference}")
def get_negoce_detail(reference: str, request: Request):
    require_stock(request)
    ref = (reference or "").strip().upper()
    if not ref:
        raise HTTPException(400, "Référence obligatoire.")
    with get_db() as conn:
        cat = conn.execute(
            "SELECT id, reference, designation, unite FROM produits "
            "WHERE reference=? AND COALESCE(type,'fabrique')='negoce'",
            (ref,),
        ).fetchone()
        if not cat:
            raise HTTPException(404, "Référence non trouvée.")
        produit_id = cat["id"]
        stock_rows = conn.execute(
            """
            SELECT emplacement, SUM(quantite_restante) AS quantite
            FROM lots_stock
            WHERE produit_id=? AND quantite_restante > 0.0001
            GROUP BY emplacement
            ORDER BY emplacement ASC
            """,
            (produit_id,),
        ).fetchall()
        if not stock_rows:
            stock_rows = conn.execute(
                """
                SELECT emplacement, quantite
                FROM stock_emplacements
                WHERE produit_id=? AND quantite > 0.0001
                ORDER BY emplacement ASC
                """,
                (produit_id,),
            ).fetchall()
        historique = conn.execute(
            _PF_MVT_SQL
            + """
            WHERE p.id=?
            ORDER BY m.created_at DESC, m.id DESC
            """,
            (produit_id,),
        ).fetchall()
    stock_total = sum(float(r["quantite"] or 0) for r in stock_rows)
    return {
        "reference": ref,
        "designation": cat["designation"],
        "unite": cat["unite"],
        "stock_total": stock_total,
        "emplacements": [
            {
                "emplacement": r["emplacement"],
                "quantite": float(r["quantite"] or 0),
                "unite": cat["unite"],
            }
            for r in stock_rows
        ],
        "historique": [_pf_normalize_mvt_row(r) for r in historique],
    }


@router.post("/api/stock/negoce/entree")
async def negoce_entree(request: Request):
    user = require_stock_write(request)
    body = await request.json()
    reference, designation, emplacement, quantite, unite = _pf_validate_mouvement_body(body)
    # Unité par défaut rouleau pour le négoce
    if not (body.get("unite") or "").strip():
        unite = "rouleau"
    note = _pf_compose_note(body)
    now = _now_paris().isoformat()

    with get_db() as conn:
        produit_id = _pf_ensure_produit_id(conn, reference, designation, unite, now, produit_type="negoce")
        result, ref_audit, audit_action = _apply_stock_mouvement(
            conn, user, produit_id, emplacement, "entree", quantite, note
        )
        conn.commit()

    log_action(
        user=user,
        action=audit_action,
        module="stock",
        objet=f"Négoce entrée {ref_audit} +{quantite:g} @ {emplacement}",
        detail={"type_mouvement": "entree", "quantite": quantite, "produit_type": "negoce"},
        ip=request.client.host if request.client else None,
    )
    return {"ok": True, **result}


@router.post("/api/stock/negoce/sortie")
async def negoce_sortie(request: Request):
    user = require_stock_write(request)
    body = await request.json()
    reference, designation, emplacement, quantite, unite = _pf_validate_mouvement_body(body)
    note = _pf_compose_note(body)
    now = _now_paris().isoformat()

    with get_db() as conn:
        produit_id = _pf_ensure_produit_id(conn, reference, designation, unite, now, produit_type="negoce")
        ex = conn.execute(
            "SELECT quantite FROM stock_emplacements WHERE produit_id=? AND emplacement=?",
            (produit_id, emplacement),
        ).fetchone()
        stock = float(ex["quantite"]) if ex else 0.0
        if quantite > stock + 0.0001:
            raise HTTPException(
                400,
                f"Stock insuffisant — disponible : {stock:g} {unite}.",
            )
        result, ref_audit, audit_action = _apply_stock_mouvement(
            conn, user, produit_id, emplacement, "sortie", quantite, note,
            expe_depart_id=_validate_expe_depart_id(conn, body.get("expe_depart_id")),
        )
        conn.commit()

    log_action(
        user=user,
        action=audit_action,
        module="stock",
        objet=f"Négoce sortie {ref_audit} -{quantite:g} @ {emplacement}",
        detail={"type_mouvement": "sortie", "quantite": quantite, "produit_type": "negoce"},
        ip=request.client.host if request.client else None,
    )
    return {"ok": True, **result}


@router.post("/api/stock/negoce/produit")
async def upsert_negoce_produit(request: Request):
    """Créer ou mettre à jour un produit de négoce dans le catalogue."""
    require_stock_write(request)
    body = await request.json()
    reference = canoniser_reference_produit(body.get("reference"))
    designation = (body.get("designation") or "").strip()
    unite = (body.get("unite") or "rouleau").strip() or "rouleau"
    if not reference:
        raise HTTPException(400, "Référence obligatoire.")
    now = _now_paris().isoformat()
    with get_db() as conn:
        existing = conn.execute(
            "SELECT id, type FROM produits WHERE reference=?", (reference,)
        ).fetchone()
        if existing:
            if (existing["type"] or "fabrique") != "negoce":
                raise HTTPException(
                    409,
                    f"La référence {reference} existe déjà comme produit fabriqué.",
                )
            conn.execute(
                "UPDATE produits SET designation=?, unite=?, updated_at=? WHERE id=?",
                (designation or reference, unite, now, existing["id"]),
            )
            produit_id = existing["id"]
        else:
            cur = conn.execute(
                "INSERT INTO produits (reference, designation, description, unite, type, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (reference, designation or reference, "", unite, "negoce", now, now),
            )
            produit_id = cur.lastrowid
        conn.commit()
    return {"ok": True, "produit_id": produit_id}


@router.delete("/api/stock/negoce/produit/{reference}")
def delete_negoce_produit(reference: str, request: Request):
    """Supprimer un produit de négoce (seulement si stock = 0)."""
    require_stock_write(request)
    ref = (reference or "").strip().upper()
    with get_db() as conn:
        cat = conn.execute(
            "SELECT id, type FROM produits WHERE reference=?", (ref,)
        ).fetchone()
        if not cat:
            raise HTTPException(404, "Référence non trouvée.")
        if (cat["type"] or "fabrique") != "negoce":
            raise HTTPException(403, "Ce produit n'est pas un produit de négoce.")
        has_stock = conn.execute(
            "SELECT 1 FROM lots_stock WHERE produit_id=? AND quantite_restante > 0.0001 LIMIT 1",
            (cat["id"],),
        ).fetchone()
        if has_stock:
            raise HTTPException(
                409, "Impossible de supprimer : stock non nul. Soldez le stock d'abord."
            )

        # Retention FSC : un stock solde n'efface pas l'historique. Si ce
        # produit a porte des lots ou des mouvements certifies, les supprimer
        # romprait la chaine reception -> lot -> expedition sur des ventes
        # deja facturees avec un claim.
        fsc_hist = conn.execute(
            """SELECT (SELECT COUNT(*) FROM lots_stock
                        WHERE produit_id=? AND COALESCE(fsc,0)=1)
                     + (SELECT COUNT(*) FROM mouvements_stock
                        WHERE produit_id=? AND COALESCE(fsc,0)=1) AS n""",
            (cat["id"], cat["id"]),
        ).fetchone()["n"]
        if fsc_hist:
            raise HTTPException(
                409,
                f"Suppression impossible : {ref} porte {fsc_hist} "
                "enregistrement(s) FSC. Ces traces doivent etre conservees 5 ans. "
                "Desactiver la reference plutot que la supprimer."
            )

        conn.execute("DELETE FROM stock_emplacements WHERE produit_id=?", (cat["id"],))
        conn.execute("DELETE FROM lots_stock WHERE produit_id=?", (cat["id"],))
        conn.execute("DELETE FROM produits WHERE id=?", (cat["id"],))
        conn.commit()
    return {"ok": True}


@router.post("/api/stock/produits/import/preview")
async def preview_produits_import(request: Request, file: UploadFile = File(...)):
    require_stock_write(request)
    contents = await file.read()
    filename = file.filename or "import.csv"
    try:
        df = parse_file(contents, filename)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    df.columns = [str(c).strip() for c in df.columns]
    parsed = _parse_produits_import_df(df)
    if not parsed:
        raise HTTPException(400, "Aucune ligne valide dans le fichier.")
    with get_db() as conn:
        stats = _enrich_produits_import_preview(conn, parsed)
    return {"filename": filename, "rows": parsed, "stats": stats}


@router.post("/api/stock/produits/import/confirm")
async def confirm_produits_import(request: Request):
    require_stock_write(request)
    body = await request.json()
    rows = body.get("rows") or []
    if not isinstance(rows, list) or not rows:
        raise HTTPException(400, "Aucune ligne à importer.")
    now = _now_paris().isoformat()
    applied = {"create": 0, "update": 0, "skipped": 0, "error": 0}
    with get_db() as conn:
        for item in rows:
            ref = (item.get("reference") or "").strip().upper()
            unite = (item.get("unite") or "").strip()
            action = (item.get("action") or "").strip()
            if action in ("error", "unchanged", "skip"):
                applied["skipped"] += 1
                continue
            if not ref or not unite:
                applied["error"] += 1
                continue
            row = {
                "reference": ref,
                "unite": unite,
                "designation": (item.get("designation") or "").strip(),
            }
            try:
                result = _apply_produits_import_row(conn, row, now)
                applied[result] += 1
            except sqlite3.IntegrityError:
                applied["error"] += 1
        conn.commit()
    return {"success": True, "applied": applied}


# ─────────────────────────────────────────────────────────────────────────
# Valorisation matières premières (Contrôle → Valorisation)
# ─────────────────────────────────────────────────────────────────────────

_MP_CATEGORIE_LABELS = {
    "frontal": "Frontal",
    "glassine": "Glassine",
    "adhesif": "Adhésif",
    "mandrin": "Mandrin",
    "carton": "Carton",
    "palette": "Palette",
    "encre": "Encre",
    "autre": "Autre",
}


def _mp_categorie_order(cat: str) -> int:
    order = ["frontal", "glassine", "adhesif", "encre", "mandrin", "carton", "palette", "autre"]
    try:
        return order.index((cat or "").lower())
    except ValueError:
        return len(order)


def _valorisation_query(conn, couts_matieres: bool = True) -> list[dict]:
    """Retourne la liste des lignes de valorisation.

    - Catégories non laizées : 1 ligne par matière, valorisation = qté × prix_unitaire.
    - Catégories laizées (frontal/glassine/complexe) : 1 ligne par (matière × laize),
      valorisation_bobine = (laize_mm/1000) × metres_lineaires × prix_eur_m2,
      valorisation = qté_bobines × valorisation_bobine.
    """
    # Lignes "classiques" (non laizées)
    rows_simple = conn.execute(
        """
        SELECT mp.id, mp.categorie, mp.reference, mp.designation, mp.actif,
               mp.unites_par_palette, mp.sous_section,
               COALESCE(mp.stock_a_l_unite, 0) AS stock_a_l_unite, mp.unite_comptage,
               MAX(COALESCE(s.quantite, 0), 0) AS quantite,
               COALESCE(v.prix_unitaire, 0) AS prix_unitaire,
               COALESCE(v.prix_en_usd, 0) AS prix_en_usd,
               COALESCE(v.taxe_importation, 0) AS taxe_importation,
               COALESCE(v.cout_transport_inclus, 0) AS cout_transport_inclus,
               v.updated_at AS prix_updated_at,
               v.updated_by_name AS prix_updated_by_name
        FROM matieres_premieres mp
        LEFT JOIN mp_stock s ON s.matiere_id = mp.id
        LEFT JOIN mp_valorisation v ON v.matiere_id = mp.id
        WHERE mp.actif = 1 AND mp.categorie NOT IN ('frontal','glassine','complexe')
        ORDER BY mp.categorie ASC, mp.reference ASC
        """
    ).fetchall()
    # Lignes laizées (une par couple matière × laize associée)
    rows_laizees = conn.execute(
        """
        SELECT mp.id AS matiere_id, mp.categorie, mp.reference, mp.designation,
               mp.sous_section,
               COALESCE(mp.metres_lineaires_par_bobine, 0) AS metres,
               COALESCE(mp.prix_eur_m2, 0) AS prix_eur_m2,
               COALESCE(mp.prix_par_laize, 0) AS prix_par_laize,
               ml.prix_eur_m2 AS laize_prix_eur_m2,
               COALESCE(v.prix_en_usd, 0) AS prix_en_usd,
               COALESCE(v.taxe_importation, 0) AS taxe_importation,
               COALESCE(v.cout_transport_inclus, 0) AS cout_transport_inclus,
               l.id AS laize_id, l.valeur_mm, l.label AS laize_label, l.ordre AS laize_ordre,
               MAX(COALESCE(sl.quantite, 0), 0) AS quantite
        FROM matieres_premieres mp
        JOIN mp_matiere_laizes ml ON ml.matiere_id = mp.id
        JOIN mp_laizes l ON l.id = ml.laize_id
        LEFT JOIN mp_stock_laize sl ON sl.matiere_id = mp.id AND sl.laize_id = l.id
        LEFT JOIN mp_valorisation v ON v.matiere_id = mp.id
        WHERE mp.actif = 1 AND mp.categorie IN ('frontal','glassine','complexe')
        ORDER BY mp.categorie ASC, mp.reference ASC, l.ordre ASC, l.valeur_mm ASC
        """
    ).fetchall()
    # Matières laizées SANS aucune laize associée (à configurer)
    rows_laizees_vides = conn.execute(
        """
        SELECT mp.id AS matiere_id, mp.categorie, mp.reference, mp.designation,
               mp.sous_section,
               COALESCE(mp.metres_lineaires_par_bobine, 0) AS metres,
               COALESCE(mp.prix_eur_m2, 0) AS prix_eur_m2,
               COALESCE(v.prix_en_usd, 0) AS prix_en_usd,
               COALESCE(v.taxe_importation, 0) AS taxe_importation,
               COALESCE(v.cout_transport_inclus, 0) AS cout_transport_inclus
        FROM matieres_premieres mp
        LEFT JOIN mp_valorisation v ON v.matiere_id = mp.id
        WHERE mp.actif = 1 AND mp.categorie IN ('frontal','glassine','complexe')
          AND NOT EXISTS (
            SELECT 1 FROM mp_matiere_laizes ml WHERE ml.matiere_id = mp.id
          )
        ORDER BY mp.categorie ASC, mp.reference ASC
        """
    ).fetchall()
    out: list[dict] = []
    for r in rows_simple:
        cat = r["categorie"]
        qte = float(r["quantite"] or 0)
        prix = float(r["prix_unitaire"] or 0)
        avec_cond = _mp_a_conditionnement(cat)
        upp_raw = r["unites_par_palette"] if "unites_par_palette" in r.keys() else None
        try:
            unites_par_palette = float(upp_raw) if upp_raw is not None else None
        except (TypeError, ValueError):
            unites_par_palette = None
        if avec_cond and unites_par_palette and unites_par_palette > 0:
            # Prix saisi = prix à l'unité d'achat (€/carton, €/tube, €/kg)
            # Prix palette calculé pour l'affichage
            prix_palette = prix * unites_par_palette
            valorisation = round(qte * prix_palette, 2)
            incomplete = False
        elif avec_cond:
            # Cat avec conditionnement mais unites_par_palette pas encore saisi : valorisation neutralisée
            prix_palette = 0.0
            valorisation = 0.0
            incomplete = True
        else:
            # Cat sans conditionnement (palette, autre) : prix_unitaire = prix par unité de gestion
            prix_palette = prix
            valorisation = round(qte * prix, 2)
            incomplete = False
        try:
            transport_state = int(r["cout_transport_inclus"] or 0)
        except (TypeError, ValueError):
            transport_state = 0
        # Matière tenue à l'unité (bagues, cartons au lot) : la quantité se
        # compte en bagues ou en cartons, pas en palettes.
        a_l_unite = avec_cond and bool(int(r["stock_a_l_unite"] or 0))
        unite = _mp_unite_gestion(cat)
        if a_l_unite:
            choix_cpt = unites_comptage(cat)
            unite = (r["unite_comptage"] or "").strip()
            if unite not in choix_cpt:
                unite = choix_cpt[0] if choix_cpt else _mp_unite_achat(cat)
        out.append({
            "id": r["id"],
            "row_key": f"m{r['id']}",
            "matiere_id": r["id"],
            "laize_id": None,
            "laize_label": None,
            "categorie": cat,
            "categorie_label": _MP_CATEGORIE_LABELS.get(cat, cat or ""),
            "sous_section": (r["sous_section"] if "sous_section" in r.keys() else None),
            "reference": r["reference"],
            "designation": r["designation"],
            "libelle_commercial": r["designation"],
            "quantite": qte,
            "unite": unite,
            "stock_a_l_unite": a_l_unite,
            "prix_direct": categorie_prix_direct(cat),
            "prix_unitaire": prix,
            "valorisation": valorisation,
            "laizee": False,
            "incomplete": incomplete,
            "metres_lineaires_par_bobine": None,
            "laize_mm": None,
            "surface_bobine_m2": None,
            "prix_eur_m2": None,
            "valorisation_bobine": None,
            "avec_conditionnement": avec_cond,
            "unites_par_palette": unites_par_palette,
            "unite_achat": _mp_unite_achat(cat) if avec_cond else None,
            "prix_palette": round(prix_palette, 4),
            "prix_updated_at": r["prix_updated_at"],
            "prix_updated_by_name": r["prix_updated_by_name"],
            "prix_en_usd": bool(r["prix_en_usd"] or 0),
            "taxe_importation": bool(r["taxe_importation"] or 0),
            "cout_transport_inclus": transport_state,  # 0/1/2 (int)
        })
    for r in rows_laizees:
        cat = r["categorie"]
        qte = float(r["quantite"] or 0)
        metres = float(r["metres"] or 0)
        prix_matiere = float(r["prix_eur_m2"] or 0)
        prix_par_laize = int(r["prix_par_laize"] or 0) == 1
        laize_prix_raw = r["laize_prix_eur_m2"] if "laize_prix_eur_m2" in r.keys() else None
        try:
            prix_laize_val = float(laize_prix_raw) if laize_prix_raw is not None else None
        except (TypeError, ValueError):
            prix_laize_val = None
        prix_m2 = prix_laize_val if (prix_par_laize and prix_laize_val is not None) else prix_matiere
        laize_mm = float(r["valeur_mm"] or 0)
        surface_bobine = (laize_mm / 1000.0) * metres
        valo_bobine = surface_bobine * prix_m2
        try:
            transport_state = int(r["cout_transport_inclus"] or 0)
        except (TypeError, ValueError):
            transport_state = 0
        out.append({
            "id": r["matiere_id"],
            "row_key": f"m{r['matiere_id']}_l{r['laize_id']}",
            "matiere_id": r["matiere_id"],
            "laize_id": r["laize_id"],
            "laize_label": r["laize_label"],
            "categorie": cat,
            "categorie_label": _MP_CATEGORIE_LABELS.get(cat, cat or ""),
            "sous_section": (r["sous_section"] if "sous_section" in r.keys() else None),
            "reference": r["reference"],
            "designation": r["designation"] + (f" — {r['laize_label']}" if r["laize_label"] else ""),
            "libelle_commercial": r["designation"],
            "quantite": qte,
            "unite": _mp_unite_gestion(cat),
            "prix_unitaire": round(valo_bobine, 4),  # prix unitaire calculé par bobine (lecture seule)
            "valorisation": round(qte * valo_bobine, 2),
            "laizee": True,
            "incomplete": False,
            "metres_lineaires_par_bobine": metres,
            "laize_mm": laize_mm,
            "surface_bobine_m2": round(surface_bobine, 4),
            "prix_eur_m2": prix_m2,
            "valorisation_bobine": round(valo_bobine, 4),
            "avec_conditionnement": False,
            "unites_par_palette": None,
            "unite_achat": None,
            "prix_palette": None,
            "prix_updated_at": None,
            "prix_updated_by_name": None,
            "prix_en_usd": bool(r["prix_en_usd"] or 0),
            "taxe_importation": bool(r["taxe_importation"] or 0),
            "cout_transport_inclus": transport_state,  # 0/1/2 (int, 3 états)
        })
    # Matières laizées sans laizes : affichées avec un placeholder "À configurer"
    for r in rows_laizees_vides:
        cat = r["categorie"]
        try:
            transport_state = int(r["cout_transport_inclus"] or 0)
        except (TypeError, ValueError):
            transport_state = 0
        out.append({
            "id": r["matiere_id"],
            "row_key": f"m{r['matiere_id']}_empty",
            "matiere_id": r["matiere_id"],
            "laize_id": None,
            "laize_label": None,
            "categorie": cat,
            "categorie_label": _MP_CATEGORIE_LABELS.get(cat, cat or ""),
            "sous_section": (r["sous_section"] if "sous_section" in r.keys() else None),
            "reference": r["reference"],
            "designation": r["designation"],
            "libelle_commercial": r["designation"],
            "quantite": 0.0,
            "unite": _mp_unite_gestion(cat),
            "prix_unitaire": 0.0,
            "valorisation": 0.0,
            "laizee": True,
            "incomplete": True,
            "metres_lineaires_par_bobine": float(r["metres"] or 0),
            "laize_mm": None,
            "surface_bobine_m2": None,
            "prix_eur_m2": float(r["prix_eur_m2"] or 0),
            "valorisation_bobine": 0.0,
            "avec_conditionnement": False,
            "unites_par_palette": None,
            "unite_achat": None,
            "prix_palette": None,
            "prix_updated_at": None,
            "prix_updated_by_name": None,
            "prix_en_usd": bool(r["prix_en_usd"] or 0),
            "taxe_importation": bool(r["taxe_importation"] or 0),
            "cout_transport_inclus": transport_state,  # 0/1/2 (int)
        })
    # Libellé technique : celui de la variante fournisseur principale, sinon
    # de la première variante active. La matière porte le libellé commercial.
    try:
        tech_par_mat: dict[int, str] = {}
        for r in conn.execute(
            """SELECT matiere_id, libelle_technique FROM mp_variantes
                WHERE actif = 1 AND COALESCE(libelle_technique, '') <> ''
                ORDER BY matiere_id, principal DESC, id ASC"""
        ).fetchall():
            tech_par_mat.setdefault(int(r[0]), r[1])
    except sqlite3.OperationalError:
        tech_par_mat = {}
    for it in out:
        it["libelle_technique"] = tech_par_mat.get(int(it["matiere_id"]), "")
    if couts_matieres:
        _enrich_items_couts_matieres(conn, out)
    return out


# Catégories bobines éligibles au supplément transport container (Q3 : frontal + glassine + complexe).
_TRANSPORT_BOBINE_CATEGORIES = frozenset({"frontal", "glassine", "complexe"})


def _valorisation_query_at_date(conn, snapshot_date: str | None) -> list[dict]:
    """Idem _valorisation_query mais avec quantités et prix reconstitués à la date.

    Si snapshot_date est None → délègue tel quel à _valorisation_query.
    Sinon override quantite + prix_unitaire (non-laizées) OU quantite + prix_eur_m2
    (laizées), puis recalcule les champs dérivés (valorisation, prix_palette,
    valorisation_bobine)."""
    # Une date passée se valorise aux prix historisés : le chiffre de Coûts
    # matières, lui, est celui du jour.
    items = _valorisation_query(conn, couts_matieres=not snapshot_date)
    if not snapshot_date:
        return _appliquer_devalorisation(conn, items)
    stock_nl, stock_l = _mp_stock_snapshot_at_date(conn, snapshot_date)
    # Clôture d'inventaire : corrections saisies après la date mais rattachées
    # à elle, et prix lus jusqu'à la date limite. Copies : le snapshot est en cache.
    ecart_nl, ecart_l = _valo_cloture.ecarts_mp(conn, snapshot_date)
    if ecart_nl or ecart_l:
        stock_nl, stock_l = dict(stock_nl), dict(stock_l)
        for k, d in ecart_nl.items():
            stock_nl[k] = stock_nl.get(k, 0.0) + d
        for k, d in ecart_l.items():
            stock_l[k] = stock_l.get(k, 0.0) + d
    prix_map = _mp_price_snapshot_at_date(conn, _valo_cloture.date_prix(conn, snapshot_date))
    for it in items:
        mid = it.get("matiere_id")
        try:
            mid_int = int(mid) if mid is not None else None
        except (TypeError, ValueError):
            mid_int = None
        # Override quantité (snapshot) — laizée vs non-laizée
        if it.get("laizee") and it.get("laize_id") is not None:
            try:
                lid_int = int(it["laize_id"])
            except (TypeError, ValueError):
                lid_int = None
            k = (mid_int, lid_int) if (mid_int is not None and lid_int is not None) else None
            new_qte = float(stock_l.get(k, it.get("quantite") or 0)) if k else float(it.get("quantite") or 0)
        elif mid_int is not None:
            new_qte = float(stock_nl.get(mid_int, it.get("quantite") or 0))
        else:
            new_qte = float(it.get("quantite") or 0)
        # Un stock ne peut pas être négatif (13/10/2026) : une reconstitution
        # qui passe sous zéro vaut zéro, et ne retranche rien de la valeur.
        new_qte = max(0.0, new_qte)
        it["quantite"] = round(new_qte, 4)
        # Override prix (snapshot)
        if mid_int is not None and mid_int in prix_map:
            historique_prix = float(prix_map[mid_int])
        else:
            historique_prix = None
        if it.get("laizee"):
            # Laizées : le prix historisé est prix_eur_m2. Recalcule valorisation_bobine et valorisation.
            if historique_prix is not None:
                it["prix_eur_m2"] = round(historique_prix, 4)
            surface = float(it.get("surface_bobine_m2") or 0)
            prix_m2 = float(it.get("prix_eur_m2") or 0)
            valo_bobine = surface * prix_m2
            it["valorisation_bobine"] = round(valo_bobine, 4)
            it["prix_unitaire"] = round(valo_bobine, 4)
            it["valorisation"] = round(new_qte * valo_bobine, 2)
        else:
            # Non-laizées : le prix historisé est prix_unitaire.
            if historique_prix is not None:
                it["prix_unitaire"] = round(historique_prix, 4)
            prix = float(it.get("prix_unitaire") or 0)
            avec_cond = bool(it.get("avec_conditionnement"))
            upp = it.get("unites_par_palette")
            if avec_cond and upp and float(upp) > 0:
                prix_palette = prix * float(upp)
                it["prix_palette"] = round(prix_palette, 4)
                it["valorisation"] = round(new_qte * prix_palette, 2)
                it["incomplete"] = False
            elif avec_cond:
                it["prix_palette"] = 0.0
                it["valorisation"] = 0.0
                it["incomplete"] = True
            else:
                it["prix_palette"] = round(prix, 4)
                it["valorisation"] = round(new_qte * prix, 2)
                it["incomplete"] = False
    return _appliquer_devalorisation(conn, items)


def _pf_transport_empreinte(conn) -> tuple:
    """Change dès qu'un transport import est posé ou retiré (clé de cache)."""
    try:
        r = conn.execute(
            "SELECT COALESCE(SUM(transport_import), 0), COALESCE(MAX(transport_maj_le), '') FROM pf_valorisation"
        ).fetchone()
        return (int(r[0]), r[1])
    except sqlite3.OperationalError:
        return (0, "")


def _devalorisations(conn) -> set[tuple[int, int]]:
    """Lignes marquées « à jeter » : {(matiere_id, laize_id ou 0)}."""
    try:
        rows = conn.execute(
            "SELECT matiere_id, laize_id FROM mp_devalorisation WHERE actif = 1"
        ).fetchall()
    except sqlite3.OperationalError:
        return set()
    return {(int(r[0]), int(r[1] or 0)) for r in rows}


def _appliquer_devalorisation(conn, items: list[dict]) -> list[dict]:
    """Stock à jeter : la ligne compte pour (-1) × sa valorisation.

    Posé en dernier, sur les valorisations déjà calculées : les totaux,
    l'export, le PDF et la tendance additionnent alors le négatif sans
    rien savoir du marquage. La valorisation réelle des lignes hors Coûts
    matières est recalculée ensuite depuis `valorisation`, qui est déjà
    négative."""
    marques = _devalorisations(conn)
    for it in items:
        try:
            cle = (int(it.get("matiere_id")), int(it.get("laize_id") or 0))
        except (TypeError, ValueError):
            cle = None
        it["devalorise"] = cle in marques
        if not it["devalorise"]:
            continue
        for champ in ("valorisation", "valorisation_reelle", "valorisation_vente"):
            if it.get(champ) is not None:
                it[champ] = -abs(float(it[champ]))
    return items


def _row_tax_multiplier(item: dict, import_tax_pct: float) -> float:
    """Multiplicateur Taxe d'importation seul (1 + taxe%/100).

    Restreint aux adhésifs (Q2) : ignoré pour toute autre catégorie même si le flag
    taxe_importation est actif en base (rétrocompat sans breakage des données)."""
    cat = str(item.get("categorie") or "").lower()
    if cat != "adhesif":
        return 1.0
    if item.get("taxe_importation") and import_tax_pct > 0:
        return 1.0 + (import_tax_pct / 100.0)
    return 1.0


def _row_usd_multiplier(item: dict, taux_eur_usd: float) -> float:
    """Multiplicateur USD seul (taux EUR/USD). Neutre si le flag est off."""
    if item.get("prix_en_usd") and taux_eur_usd > 0:
        return float(taux_eur_usd)
    return 1.0


def _row_multiplier(item: dict, taux_eur_usd: float, import_tax_pct: float) -> float:
    """Multiplicateur composé hors transport : taxe puis USD.
    Formule : ((prix × (1+taxe%)) × taux_USD). Le supplément transport est additif
    en €/m², appliqué séparément — voir _row_transport_supplement_eur_per_m2."""
    return _row_tax_multiplier(item, import_tax_pct) * _row_usd_multiplier(item, taux_eur_usd)


def _row_transport_supplement_eur_per_m2(
    item: dict,
    container_cost_full_eur: float,
    container_cost_half_eur: float,
    qte_m2_full: float,
    qte_m2_half: float,
) -> float:
    """Supplément transport en €/m² selon l'état du flag cout_transport_inclus.

    - État 0 : off → 0
    - État 1 : container complet → container_cost_full_eur / qte_m2_full
    - État 2 : demi-container    → container_cost_half_eur / qte_m2_half

    Restreint aux catégories bobines (frontal, glassine, complexe). Retourne 0
    pour toute autre catégorie même si le flag est actif en base."""
    cat = str(item.get("categorie") or "").lower()
    if cat not in _TRANSPORT_BOBINE_CATEGORIES:
        return 0.0
    try:
        state = int(item.get("cout_transport_inclus") or 0)
    except (TypeError, ValueError):
        state = 0
    if state == 1 and qte_m2_full > 0 and container_cost_full_eur > 0:
        return float(container_cost_full_eur) / float(qte_m2_full)
    if state == 2 and qte_m2_half > 0 and container_cost_half_eur > 0:
        return float(container_cost_half_eur) / float(qte_m2_half)
    return 0.0


def _row_surface_bobine_m2(item: dict) -> float:
    """Surface m² d'une bobine — dérivée de laize_mm × metres_lineaires_par_bobine.
    Retourne 0 si la matière n'est pas laizée ou si laize/métrage non renseigné."""
    if not item.get("laizee"):
        return 0.0
    metres = float(item.get("metres_lineaires_par_bobine") or 0)
    laize_mm = float(item.get("laize_mm") or 0)
    if metres <= 0 or laize_mm <= 0:
        return 0.0
    return (laize_mm / 1000.0) * metres


def _valorisation_summary(
    items: list[dict],
    taux_eur_usd: float = 0.0,
    import_tax_pct: float = 0.0,
    container_cost_full_eur: float = 0.0,
    container_cost_half_eur: float = 0.0,
    qte_m2_full: float = 0.0,
    qte_m2_half: float = 0.0,
) -> dict:
    """Calcule les totaux. Formule par ligne bobine :
        prix_m2_reel = prix_m2 × (1 + taxe%/100) × taux_USD + supplement_transport_m²
        val_reel     = quantite × prix_m2_reel × surface_bobine_m²

    - Taxe : uniquement adhésifs (Q2).
    - Transport container/demi-container : uniquement bobines (Q3).
    - Le forfait transport historique n'existe plus (Q1).
    """
    totals_by_cat: dict[str, dict] = {}
    total = 0.0
    total_reel = 0.0
    seen_usd: set[int] = set()
    seen_tax: set[int] = set()
    seen_both: set[int] = set()
    seen_transport: set[int] = set()
    for it in items:
        cat = it["categorie"]
        if cat not in totals_by_cat:
            totals_by_cat[cat] = {
                "categorie": cat,
                "categorie_label": it["categorie_label"],
                "total": 0.0,
                "nb_refs": 0,
                "nb_refs_valorisees": 0,
            }
        bucket = totals_by_cat[cat]
        bucket["total"] += it["valorisation"]
        bucket["nb_refs"] += 1
        is_valued = (it.get("prix_unitaire") or 0) > 0
        if it.get("avec_conditionnement"):
            is_valued = is_valued and (it.get("unites_par_palette") or 0) > 0
        if is_valued:
            bucket["nb_refs_valorisees"] += 1
        total += it["valorisation"]

        if it.get("ca_sous_total_eur") is not None:
            # Ligne chiffrée par Coûts matières : sa valorisation réelle est
            # déjà en euros, transport et taxes compris.
            total_reel += float(it.get("valorisation_reelle") or 0)
            continue
        tax_mult = _row_tax_multiplier(it, import_tax_pct)
        usd_mult = _row_usd_multiplier(it, taux_eur_usd)
        supp_per_m2 = _row_transport_supplement_eur_per_m2(
            it, container_cost_full_eur, container_cost_half_eur, qte_m2_full, qte_m2_half
        )
        mid = it.get("matiere_id")
        is_usd = bool(it.get("prix_en_usd")) and taux_eur_usd > 0
        is_tax = bool(it.get("taxe_importation")) and import_tax_pct > 0 and str(it.get("categorie") or "").lower() == "adhesif"
        is_transport = supp_per_m2 > 0

        # val_reel : (val × tax × usd) + supp_per_m² × surface_bobine × qte
        val_reel_base = it["valorisation"] * tax_mult * usd_mult
        qte = float(it.get("quantite") or 0)
        surface = _row_surface_bobine_m2(it)
        val_reel = val_reel_base + supp_per_m2 * surface * qte
        total_reel += val_reel

        if isinstance(mid, int):
            if is_transport and mid not in seen_transport:
                seen_transport.add(mid)
            if is_usd and is_tax and mid not in seen_both:
                seen_both.add(mid)
            elif is_usd and not is_tax and mid not in seen_usd:
                seen_usd.add(mid)
            elif is_tax and not is_usd and mid not in seen_tax:
                seen_tax.add(mid)
    cats = sorted(totals_by_cat.values(), key=lambda c: _mp_categorie_order(c["categorie"]))
    for c in cats:
        c["total"] = round(c["total"], 2)
    nb_usd_only = len(seen_usd)
    nb_tax_only = len(seen_tax)
    nb_both = len(seen_both)
    nb_transport = len(seen_transport)
    # €/m² supp pour indication UI (fonction du paramétrage)
    supp_per_m2_full = (container_cost_full_eur / qte_m2_full) if (qte_m2_full > 0 and container_cost_full_eur > 0) else 0.0
    supp_per_m2_half = (container_cost_half_eur / qte_m2_half) if (qte_m2_half > 0 and container_cost_half_eur > 0) else 0.0
    return {
        "total_mp": round(total, 2),
        "total_mp_reel": round(total_reel, 2),
        "total_pf": 0.0,
        "total_global": round(total, 2),
        "categories": cats,
        "nb_refs": sum(c["nb_refs"] for c in cats),
        "nb_refs_valorisees": sum(c["nb_refs_valorisees"] for c in cats),
        "nb_refs_usd": nb_usd_only + nb_both,
        "nb_refs_tax": nb_tax_only + nb_both,
        "nb_refs_usd_only": nb_usd_only,
        "nb_refs_tax_only": nb_tax_only,
        "nb_refs_usd_and_tax": nb_both,
        "nb_refs_transport": nb_transport,
        "taux_eur_usd": round(taux_eur_usd, 6) if taux_eur_usd > 0 else 0,
        "import_tax_pct": round(import_tax_pct, 4) if import_tax_pct > 0 else 0,
        # Nouveau : supplément container en €/m² (plein et demi) pour affichage
        "container_supplement_eur_per_m2_full": round(supp_per_m2_full, 4) if supp_per_m2_full > 0 else 0,
        "container_supplement_eur_per_m2_half": round(supp_per_m2_half, 4) if supp_per_m2_half > 0 else 0,
        "container_cost_full_eur": round(container_cost_full_eur, 2) if container_cost_full_eur > 0 else 0,
        "container_cost_half_eur": round(container_cost_half_eur, 2) if container_cost_half_eur > 0 else 0,
        "qte_m2_container_complet": round(qte_m2_full, 2) if qte_m2_full > 0 else 0,
        "qte_m2_demi_container": round(qte_m2_half, 2) if qte_m2_half > 0 else 0,
    }


def _enrich_items_with_usd(
    items: list[dict],
    taux_eur_usd: float,
    import_tax_pct: float = 0.0,
    container_cost_full_eur: float = 0.0,
    container_cost_half_eur: float = 0.0,
    qte_m2_full: float = 0.0,
    qte_m2_half: float = 0.0,
) -> None:
    """Ajoute prix_unitaire_reel / valorisation_reelle / prix_eur_m2_reel /
    transport_addon_eur in-place pour chaque item.

    Formule par ligne bobine (frontal/glassine/complexe) :
        prix_m2_reel = prix_m2 × (1 + taxe%/100) × taux_USD + supp_transport_m²
        prix_bobine_reel = prix_m2_reel × surface_bobine_m²
        val_reel        = quantite × prix_bobine_reel

    Formule pour les autres catégories :
        prix_reel = prix × (1 + taxe%/100) × taux_USD  (taxe uniquement si adhesif)
        val_reel  = val × (1 + taxe%/100) × taux_USD
    """
    for it in items:
        if it.get("ca_sous_total_eur") is not None:
            # Chiffrée par Coûts matières : devise, transport et taxes y sont
            # déjà. Ré-appliquer les coefficients historiques les compterait
            # deux fois. Voir _enrich_items_couts_matieres.
            continue
        tax_mult = _row_tax_multiplier(it, import_tax_pct)
        usd_mult = _row_usd_multiplier(it, taux_eur_usd)
        mult = tax_mult * usd_mult
        supp_per_m2 = _row_transport_supplement_eur_per_m2(
            it, container_cost_full_eur, container_cost_half_eur, qte_m2_full, qte_m2_half
        )
        surface = _row_surface_bobine_m2(it)
        supp_per_bobine = supp_per_m2 * surface

        # Prix €/m² réel (bobines uniquement — sinon prix_eur_m2 est None)
        base_prix_m2 = float(it.get("prix_eur_m2") or 0)
        if it.get("prix_eur_m2") is not None:
            prix_m2_reel = base_prix_m2 * mult + supp_per_m2
            it["prix_eur_m2_reel"] = round(prix_m2_reel, 4)
        else:
            it["prix_eur_m2_reel"] = None

        # Prix unitaire (par bobine ou par unité de gestion) réel
        base_prix_unit = float(it.get("prix_unitaire") or 0)
        prix_unitaire_reel = base_prix_unit * mult + supp_per_bobine
        # Si aucun multiplicateur ni supplément → recopie tel quel (pour cohérence historique)
        if mult == 1.0 and supp_per_bobine == 0.0:
            it["prix_unitaire_reel"] = base_prix_unit
        else:
            it["prix_unitaire_reel"] = round(prix_unitaire_reel, 4)

        # Valorisation réelle : val_base × mult + supplement_bobine × qté
        qte = float(it.get("quantite") or 0)
        val_reel = float(it.get("valorisation") or 0) * mult + supp_per_bobine * qte
        it["valorisation_reelle"] = round(val_reel, 2)
        it["reel_multiplier"] = round(mult, 6)
        # Total supplément transport pour cette ligne (= supp × surface × quantité, en €)
        it["transport_addon_eur"] = round(supp_per_bobine * qte, 2)
        it["transport_addon_raw"] = round(supp_per_bobine, 4)
        it["transport_supplement_eur_per_m2"] = round(supp_per_m2, 4)


def _enrich_items_couts_matieres(conn, items: list[dict]) -> None:
    """Pose sur chaque ligne le sous-total d'achat EN EUROS et le prix de vente
    calculés par Coûts matières, puis la valorisation qui en découle.

    Le prix stocké côté MyStock (`prix_unitaire`, `prix_eur_m2`) est un miroir
    dans la devise et la base d'achat : pour un frontal acheté en USD, ce sont
    des dollars. La valorisation réelle part donc d'ici, pas du miroir.

    Champs posés (unité de base : €/m² pour une bobine, unité d'achat sinon) :
    ca_sous_total_eur, ca_prix_vente_eur, ca_devise, ca_taux, ca_marge_pct,
    ca_plusieurs ; et, à l'échelle de la ligne, ca_sous_total_ligne /
    ca_prix_vente_ligne (par bobine, palette ou unité), prix_unitaire_reel,
    prix_eur_m2_reel, valorisation_reelle, valorisation_vente.
    """
    try:
        prix = _mystock_prix.prix_pour_valorisation(conn)
    except Exception:
        logger.exception("valorisation : lecture Coûts matières impossible")
        return
    for it in items:
        mid = it.get("matiere_id")
        entrees = prix.get((mid, it.get("laize_id"))) or prix.get((mid, None))
        if not entrees:
            continue
        # Une matière au grammage porte un prix par grammage ; la ligne de
        # valorisation n'en a qu'un. On retient celui que le miroir y a écrit.
        reference = float(it.get("prix_eur_m2") if it.get("laizee") else it.get("prix_unitaire") or 0)
        e = next((x for x in entrees if abs(x["sous_total_src"] - reference) < 1e-6), entrees[0])
        st, pv = e["sous_total_eur"], e["prix_vente_eur"]
        qte = float(it.get("quantite") or 0)
        # Coût conteneur : celui du tarif, et la surcharge propre à la
        # valorisation quand elle existe (cf. prix_pour_valorisation).
        it.update({
            "ca_declinaison_id": e["declinaison_id"],
            "ca_transport_mode": e.get("transport_mode"),
            "ca_transport_cout_tarif": e.get("transport_cout_tarif"),
            "ca_transport_cout_valo": e.get("transport_cout_valo"),
            "ca_transport_quantite": e.get("transport_quantite"),
        })
        if it.get("laizee"):
            facteur = float(it.get("surface_bobine_m2") or 0)
            it["prix_eur_m2_reel"] = round(st, 4)
        elif it.get("avec_conditionnement"):
            facteur = float(it.get("unites_par_palette") or 0)
        else:
            facteur = 1.0
        st_ligne, pv_ligne = st * facteur, pv * facteur
        it.update({
            "ca_sous_total_eur": round(st, 6),
            "ca_prix_vente_eur": round(pv, 6),
            "ca_devise": e["devise"],
            "ca_taux": e["taux"],
            "ca_marge_pct": e["marge_pct"],
            "ca_plusieurs": len({round(x["sous_total_eur"], 6) for x in entrees}) > 1,
            "ca_sous_total_ligne": round(st_ligne, 4),
            "ca_prix_vente_ligne": round(pv_ligne, 4),
            # Le front multiplie lui-même par les unités/palette.
            "prix_unitaire_reel": round(st * facteur if it.get("laizee") else st, 4),
            "valorisation_reelle": round(qte * st_ligne, 2),
            "valorisation_vente": round(qte * pv_ligne, 2),
            "reel_multiplier": 1.0,
            "transport_addon_eur": 0.0,
            "transport_addon_raw": 0.0,
            "transport_supplement_eur_per_m2": 0.0,
        })


# ─── Trend valorisation (30 derniers jours) ──────────────────────────────────
# Cache endpoint keye par la version des 4 tables sources + les params qui
# influencent le total (taux USD, taxe, containers, charges PF). Des qu'un
# nouveau mouvement / prix / parametre change, la cle change et le trend
# est recalcule. Sinon renvoi instantane. Purement en memoire.
_VALO_TREND_CACHE: dict[tuple, list[dict]] = {}
_VALO_TREND_CACHE_MAX_ENTRIES = 8


def _compute_valorisation_trend(conn, days: int) -> list[dict]:
    """Retourne [{"date": "YYYY-MM-DD", "total": float}, ...] pour les `days`
    derniers jours (aujourd'hui inclus, tri croissant).

    Le total = MP reel (avec taxe/USD/transport) + PF (avec charges si applicable).
    C'est ce qui s'affiche en gros vert dans la card "Stock valorise -- Total".

    Perf : appelle _valorisation_query_at_date + _pf_valo_query_at_date en boucle
    (30 iterations). Chaque iteration reuse le cache des snapshots (defini plus
    haut). Le resultat final est ensuite cache au niveau endpoint : 2e appel = 0.
    """
    from datetime import date as _date  # local import, evite pollution top-level
    today = _date.today()
    taux = _get_taux_eur_usd(conn)
    tax_pct = _get_import_tax_pct(conn)
    c_full, c_half, q_full, q_half = _get_container_params(conn)
    charge = _get_charge_production_pct(conn)
    storage = _get_storage_fees_pct(conn)

    points: list[dict] = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        d_iso = d.strftime("%Y-%m-%d")
        # snapshot_date=None pour aujourd'hui (evite un calcul inutile)
        snap = None if i == 0 else d_iso
        items_mp = _valorisation_query_at_date(conn, snap)
        items_pf = _pf_valo_query_at_date(conn, snap)
        _enrich_items_with_usd(items_mp, taux, tax_pct, c_full, c_half, q_full, q_half)
        summary_mp = _valorisation_summary(items_mp, taux, tax_pct, c_full, c_half, q_full, q_half)
        _pf_enrich_charges(items_pf, charge_prod_pct=charge, storage_fees_pct=storage)
        summary_pf = _pf_valo_summary(items_pf, charge_prod_pct=charge, storage_fees_pct=storage)
        # Meme regle que buildValorisationKpis cote frontend : reel MP + (charges PF si actives)
        total_mp = float(summary_mp.get("total_mp_reel") or summary_mp.get("total_mp") or 0)
        if charge > 0 or storage > 0:
            total_pf = float(summary_pf.get("total_pf_avec_charges") or 0)
        else:
            total_pf = float(summary_pf.get("total_pf") or 0)
        points.append({"date": d_iso, "total": round(total_mp + total_pf, 2)})
    return points


@router.get("/api/stock/valorisation/trend")
def get_valorisation_trend(request: Request, days: int = 30):
    """Renvoie la valo totale (MP reel + PF avec charges) pour chaque jour des
    `days` derniers jours. Utilise pour le sparkline dans la scorecard totale.

    Reserve Direction / superadmin (comme le KPI reel MP+PF)."""
    user = require_stock_matieres_admin(request)
    # Bornes de securite : 7 <= days <= 90 (pas d'usage au-dela)
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 30
    if days < 7:
        days = 7
    if days > 90:
        days = 90
    with get_db() as conn:
        # Cle cache : versions + params (les params modifient le total meme sans
        # nouveau mouvement -- ex. changement de taux USD via les settings).
        cache_key = (
            days,
            _table_max_id(conn, "mp_mouvements"),
            _table_max_id(conn, "mouvements_stock"),
            _table_max_id(conn, "mp_valorisation_historique"),
            _table_max_id(conn, "pf_valorisation_historique"),
            tuple(sorted(_devalorisations(conn))),
            _pf_transport_empreinte(conn),
            round(_get_taux_eur_usd(conn), 6),
            round(_get_import_tax_pct(conn), 4),
            round(_get_charge_production_pct(conn), 4),
            round(_get_storage_fees_pct(conn), 4),
        )
        if cache_key in _VALO_TREND_CACHE:
            points = _VALO_TREND_CACHE[cache_key]
        else:
            points = _compute_valorisation_trend(conn, days)
            if len(_VALO_TREND_CACHE) >= _VALO_TREND_CACHE_MAX_ENTRIES:
                try:
                    first = next(iter(_VALO_TREND_CACHE))
                    _VALO_TREND_CACHE.pop(first, None)
                except StopIteration:
                    pass
            _VALO_TREND_CACHE[cache_key] = points
    return {"points": points, "days": days}


def _valorisation_marges_vente(conn) -> dict:
    """Marge de vente par catégorie, lue dans Coûts matières.

    Le total de vente affiché en valorisation = sous-total d'achat × (1 + marge%).
    Les supports logistiques (mandrin, palette, carton) ne sont pas vendus en
    tant que matière : absents de la table, ils ressortent à 0 % côté écran."""
    from app.services.pricing.repository import load_marges_categorie
    try:
        row = conn.execute(
            "SELECT value_decimal FROM mc_setting WHERE key = 'default_margin_pct'"
        ).fetchone()
        defaut = float(row["value_decimal"]) if row and row["value_decimal"] is not None else 0.0
    except sqlite3.OperationalError:
        defaut = 0.0
    par_cat = {k: float(v) for k, v in load_marges_categorie(conn).items()}
    return {
        "par_categorie": {
            c: par_cat.get(c, defaut) for c in _mystock_prix.CATEGORIES_VISIBLES
        },
    }


@router.get("/api/stock/valorisation")
def get_valorisation(request: Request, date: str | None = None):
    """Valorisation MP. Query optionnel `date=YYYY-MM-DD` → figée à cette date
    (quantités reconstituées via l'historique des mouvements + prix historiques).
    Paramètres globaux (taux USD, taxe, containers) restent actuels."""
    user = require_stock_matieres_admin(request)
    can_see_usd = _user_can_see_valorisation_usd(user)
    snapshot_date = _parse_snapshot_date(date)
    with get_db() as conn:
        if not snapshot_date:
            # Le stock encre vient de RVGI : on le relit avant de valoriser.
            _encres_rvgi.synchroniser(conn)
        items = _valorisation_query_at_date(conn, snapshot_date)
        taux = _get_taux_eur_usd(conn) if can_see_usd else 0.0
        tax_pct = _get_import_tax_pct(conn) if can_see_usd else 0.0
        c_full, c_half, q_full, q_half = _get_container_params(conn) if can_see_usd else (0.0, 0.0, 0.0, 0.0)
        marges = _valorisation_marges_vente(conn)
        storage_pct = _get_storage_fees_pct(conn)
    _enrich_items_with_usd(items, taux, tax_pct, c_full, c_half, q_full, q_half)
    summary = _valorisation_summary(items, taux, tax_pct, c_full, c_half, q_full, q_half)
    summary["can_see_usd"] = can_see_usd
    summary["snapshot_date"] = snapshot_date  # None si aujourd'hui
    summary["marges_vente"] = marges
    if snapshot_date:
        with get_db() as conn:
            summary["cloture"] = _valo_cloture.lire(conn, snapshot_date)
    # Frais de stockage appliqués au sous-total d'achat dans la carte MP.
    summary["storage_fees_pct"] = round(storage_pct, 4)
    return {
        "items": items,
        "summary": summary,
    }


@router.get("/api/stock/valorisation/cloture")
def get_valorisation_cloture(request: Request, date: str | None = None):
    """Clôture d'inventaire à une date passée et mouvements rattachables
    (saisis après cette date). Cf. app/services/valo_cloture.py."""
    require_stock_matieres_admin(request)
    snapshot_date = _parse_snapshot_date(date)
    if not snapshot_date:
        raise HTTPException(400, "Date de clôture obligatoire (AAAA-MM-JJ, passée).")
    with get_db() as conn:
        mouvements = _valo_cloture.candidats(conn, snapshot_date)
        # Stock reconstitué au soir de la clôture, SANS les rattachements : une
        # correction dont l'écart le dépasse porte sur du stock entré après la
        # date, et l'écran le signale avant qu'on la rattache.
        stock_pf = _pf_stock_snapshot_at_date(conn, snapshot_date)
        stock_nl, stock_l = _mp_stock_snapshot_at_date(conn, snapshot_date)
        # Un mouvement MP ne porte pas d'emplacement : on montre le dernier
        # emplacement connu de la matière × laize, NC signalés, pour qu'on voie
        # si une correction porte sur du stock en non-conformité.
        from app.services.inventaire_matieres_export import est_nc
        empl_mp: dict[tuple[int, int], list[dict]] = {}
        for mid, lignes in _mp_emplacements_par_matiere(conn).items():
            for e in lignes:
                empl_mp.setdefault((mid, e["laize_id"] or 0), []).append({
                    "emplacement": e["emplacement"],
                    "quantite": round(e["quantite"], 4),
                    "nc": est_nc(e["emplacement"]),
                })
        for m in mouvements:
            parts = (m.get("cle_stock") or "").split(":")
            try:
                if parts[0] == "pf":
                    q = stock_pf.get(int(parts[1]), 0.0)
                elif parts[0] == "mp" and parts[2]:
                    q = stock_l.get((int(parts[1]), int(parts[2])), 0.0)
                else:
                    q = stock_nl.get(int(parts[1]), 0.0)
                if parts[0] == "mp":
                    m["emplacements"] = empl_mp.get((int(parts[1]), int(parts[2] or 0)), [])
            except (IndexError, ValueError):
                q = None
            m["stock_soir"] = round(float(q), 4) if q is not None else None
        return {
            "cloture": _valo_cloture.lire(conn, snapshot_date),
            "mouvements": mouvements,
        }


@router.put("/api/stock/valorisation/cloture")
async def put_valorisation_cloture(request: Request):
    """Enregistre la clôture d'une date : date limite des prix et mouvements
    rattachés. Body : {date, date_limite_prix, mp_ids: [], pf_ids: []}."""
    user = require_stock_matieres_admin(request)
    body = await request.json()
    snapshot_date = _parse_snapshot_date(body.get("date"))
    if not snapshot_date:
        raise HTTPException(400, "Date de clôture obligatoire (AAAA-MM-JJ, passée).")
    limite = (body.get("date_limite_prix") or "").strip() or None
    if limite:
        try:
            datetime.strptime(limite, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(400, "Date limite des prix invalide (AAAA-MM-JJ).") from None
        if limite < snapshot_date:
            raise HTTPException(400, "La date limite des prix doit suivre la date de clôture.")

    def _ids(cle):
        try:
            return sorted({int(x) for x in (body.get(cle) or [])})
        except (TypeError, ValueError):
            raise HTTPException(400, "Identifiants de mouvements invalides.") from None

    mp_ids, pf_ids = _ids("mp_ids"), _ids("pf_ids")
    par = (user.get("nom") or "").strip() or user.get("email")
    with get_db() as conn:
        res = _valo_cloture.enregistrer(
            conn, snapshot_date, limite, mp_ids, pf_ids,
            now=_now_paris().strftime("%Y-%m-%dT%H:%M:%S"), par=par,
        )
    log_action(
        user=user,
        action="UPDATE",
        module="stock",
        objet=f"Clôture valorisation {snapshot_date}",
        detail={"date_limite_prix": limite, "nb_mp": len(mp_ids), "nb_pf": len(pf_ids),
                "nb_rattaches": res["nb_rattaches"]},
        ip=request.client.host if request.client else None,
    )
    return {"success": True, **res}


@router.put("/api/stock/valorisation/conteneur/{declinaison_id}")
async def update_valorisation_conteneur(declinaison_id: int, request: Request):
    """Coût conteneur retenu par la valorisation seule.

    Body : {"transport_cout": 8000} pour le surcharger, {"transport_cout": null}
    pour revenir au coût du tarif. Coûts matières n'est jamais modifié.
    """
    user = require_stock_matieres_admin(request)
    if not _user_can_see_valorisation_usd(user):
        raise HTTPException(403, "Accès refusé.")
    body = await request.json()
    raw = body.get("transport_cout")
    cout = None
    if raw not in (None, ""):
        try:
            cout = float(raw)
        except (TypeError, ValueError):
            raise HTTPException(400, "Coût conteneur invalide.") from None
        if cout < 0:
            raise HTTPException(400, "Coût conteneur négatif.")
    user_name = (user.get("nom") or user.get("email") or "").strip() or None
    with get_db() as conn:
        if not conn.execute(
            "SELECT 1 FROM mp_matiere_declinaison WHERE id=?", (declinaison_id,)
        ).fetchone():
            raise HTTPException(404, "Déclinaison introuvable.")
        # Une surcharge sur un transport au montant ou au pourcentage serait
        # sans effet : prix_pour_valorisation ne la lit qu'en conteneur / forfait.
        _mystock_prix.set_surcharge_conteneur(conn, declinaison_id, cout, user_name=user_name)
    return {"ok": True, "transport_cout": cout}


def _lire_prix_unitaire(brut) -> float:
    """Prix unitaire saisi (virgule acceptée), borné. Vide = 0, « non renseigné »."""
    try:
        prix = float(str(brut).replace(",", ".")) if brut not in (None, "") else 0.0
    except (TypeError, ValueError):
        raise HTTPException(400, "Prix unitaire invalide.") from None
    if prix < 0:
        raise HTTPException(400, "Prix unitaire négatif interdit.")
    if prix > 1_000_000:
        raise HTTPException(400, "Prix unitaire hors limites (max 1 000 000).")
    return prix


def _ecrire_prix_unitaire(conn, matiere_id: int, prix: float, note, now: str,
                          user_id, user_name) -> bool:
    """Prix unitaire d'une matière non laizée, avec sa ligne d'historique.

    Seul point d'écriture de `mp_valorisation.prix_unitaire` : la valorisation
    et la fiche matière passent toutes deux par ici. Ne commite pas ; à
    l'appelant de faire suivre Coûts matières (`resync_depuis_mystock`).
    Renvoie True si le prix a changé.
    """
    prev = conn.execute(
        "SELECT prix_unitaire FROM mp_valorisation WHERE matiere_id=?", (matiere_id,)
    ).fetchone()
    prix_avant = float(prev["prix_unitaire"]) if prev and prev["prix_unitaire"] is not None else None
    if prev:
        conn.execute(
            """UPDATE mp_valorisation
               SET prix_unitaire=?, updated_at=?, updated_by_name=?
               WHERE matiere_id=?""",
            (prix, now, user_name, matiere_id),
        )
    else:
        conn.execute(
            """INSERT INTO mp_valorisation (matiere_id, prix_unitaire, updated_at, updated_by_name)
               VALUES (?,?,?,?)""",
            (matiere_id, prix, now, user_name),
        )
    if prix_avant == prix:
        return False
    conn.execute(
        """INSERT INTO mp_valorisation_historique
           (matiere_id, prix_avant, prix_apres, note, created_at, created_by, created_by_name)
           VALUES (?,?,?,?,?,?,?)""",
        (matiere_id, prix_avant, prix, note, now, user_id, user_name),
    )
    return True


@router.put("/api/stock/valorisation/devalorisation/{matiere_id}")
async def update_valorisation_devalorisation(matiere_id: int, request: Request):
    """Marque une ligne de valorisation comme stock à jeter (ou retire la marque).

    Body : {"laize_id": 12 | null, "devalorise": true | false}. La ligne
    compte alors pour (-1) × sa valorisation (cf. _appliquer_devalorisation).
    """
    user = require_stock_matieres_admin(request)
    body = await request.json()
    try:
        laize_id = int(body.get("laize_id") or 0)
    except (TypeError, ValueError):
        raise HTTPException(400, "Laize invalide.") from None
    actif = 1 if body.get("devalorise") else 0
    now = _now_paris().strftime("%Y-%m-%dT%H:%M:%S")
    user_name = (user.get("nom") or user.get("email") or "").strip() or None
    with get_db() as conn:
        mat = conn.execute(
            "SELECT reference, designation FROM matieres_premieres WHERE id=?", (matiere_id,)
        ).fetchone()
        if not mat:
            raise HTTPException(404, "Matière introuvable.")
        conn.execute(
            """INSERT INTO mp_devalorisation (matiere_id, laize_id, actif, updated_at, updated_by_name)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(matiere_id, laize_id) DO UPDATE SET
                 actif = excluded.actif, updated_at = excluded.updated_at,
                 updated_by_name = excluded.updated_by_name""",
            (matiere_id, laize_id, actif, now, user_name),
        )
        conn.commit()
    log_action(
        user=user,
        action="UPDATE",
        module="stock",
        objet=f"Dévalorisation {mat['reference'] or mat['designation'] or matiere_id}",
        detail={"matiere_id": matiere_id, "laize_id": laize_id or None, "devalorise": bool(actif)},
        ip=request.client.host if request.client else None,
    )
    return {"ok": True, "devalorise": bool(actif)}


@router.put("/api/stock/valorisation/{matiere_id}")
async def update_valorisation(matiere_id: int, request: Request):
    user = require_stock_matieres_admin(request)
    body = await request.json()
    now = _now_paris().strftime("%Y-%m-%dT%H:%M:%S")
    user_name = (user.get("nom") or user.get("email") or "").strip() or None
    user_id = user.get("id")
    with get_db() as conn:
        mat = conn.execute(
            "SELECT id, categorie, prix_eur_m2, metres_lineaires_par_bobine FROM matieres_premieres WHERE id=?",
            (matiere_id,),
        ).fetchone()
        if not mat:
            raise HTTPException(404, "Matière introuvable.")
        cat = (mat["categorie"] or "").lower()
        if _mp_is_laizee(cat):
            # Matière laizée → on met à jour prix_eur_m2 et/ou metres_lineaires_par_bobine
            sets: list[str] = []
            args: list[Any] = []
            note_parts: list[str] = []
            prev_prix_m2 = float(mat["prix_eur_m2"] or 0) if mat["prix_eur_m2"] is not None else None
            prev_metres = float(mat["metres_lineaires_par_bobine"] or 0) if mat["metres_lineaires_par_bobine"] is not None else None
            new_prix_m2 = prev_prix_m2
            new_metres = prev_metres
            if "prix_eur_m2" in body:
                v = body.get("prix_eur_m2")
                try:
                    v = float(v) if v not in (None, "") else 0.0
                except (TypeError, ValueError):
                    raise HTTPException(400, "Prix m² invalide.") from None
                if v < 0:
                    raise HTTPException(400, "Prix m² négatif.")
                if v > 1_000_000:
                    raise HTTPException(400, "Prix m² hors limites.")
                sets.append("prix_eur_m2=?"); args.append(v)
                new_prix_m2 = v
                if (prev_prix_m2 or 0) != v:
                    note_parts.append(
                        f"Prix m²: {prev_prix_m2 if prev_prix_m2 is not None else '—'} → {v}"
                    )
            if "metres_lineaires_par_bobine" in body:
                v = body.get("metres_lineaires_par_bobine")
                try:
                    v = float(v) if v not in (None, "") else 0.0
                except (TypeError, ValueError):
                    raise HTTPException(400, "Métrage invalide.") from None
                if v < 0:
                    raise HTTPException(400, "Métrage négatif.")
                sets.append("metres_lineaires_par_bobine=?"); args.append(v)
                new_metres = v
                if (prev_metres or 0) != v:
                    note_parts.append(
                        f"Métrage: {prev_metres if prev_metres is not None else '—'} → {v}"
                    )
            if not sets:
                raise HTTPException(400, "Aucun champ à mettre à jour.")
            args.append(matiere_id)
            conn.execute(
                f"UPDATE matieres_premieres SET {', '.join(sets)} WHERE id=?", args
            )
            # Historique : log si le prix_eur_m2 a changé
            if (prev_prix_m2 or 0) != (new_prix_m2 or 0) or (prev_metres or 0) != (new_metres or 0):
                user_note = (body.get("note") or "").strip()
                note_full = " · ".join(note_parts) + (f" — {user_note}" if user_note else "")
                conn.execute(
                    """INSERT INTO mp_valorisation_historique
                       (matiere_id, prix_avant, prix_apres, note, created_at, created_by, created_by_name)
                       VALUES (?,?,?,?,?,?,?)""",
                    (matiere_id, prev_prix_m2, new_prix_m2, note_full, now, user_id, user_name),
                )
            conn.commit()
        else:
            # Matière non laizée → comportement classique avec prix_unitaire
            prix = _lire_prix_unitaire(body.get("prix_unitaire"))
            note = (body.get("note") or "").strip() or None
            _ecrire_prix_unitaire(conn, matiere_id, prix, note, now, user_id, user_name)
            conn.commit()
        # Coûts matières lit le prix dans la ligne principale de mp_matiere_prix :
        # un prix corrigé ici doit y redescendre, sinon le devis continue de
        # tourner sur l'ancienne valeur. Sens retour du miroir Coûts matières -> MyStock.
        _mystock_prix.resync_depuis_mystock(
            conn, matiere_id, user_id=user_id, user_name=user_name,
            origine="MyStock — valorisation",
        )
        conn.commit()
        items = _valorisation_query(conn)
        can_see_usd = _user_can_see_valorisation_usd(user)
        taux = _get_taux_eur_usd(conn) if can_see_usd else 0.0
        tax_pct = _get_import_tax_pct(conn) if can_see_usd else 0.0
        c_full, c_half, q_full, q_half = _get_container_params(conn) if can_see_usd else (0.0, 0.0, 0.0, 0.0)
    _enrich_items_with_usd(items, taux, tax_pct, c_full, c_half, q_full, q_half)
    summary = _valorisation_summary(items, taux, tax_pct, c_full, c_half, q_full, q_half)
    summary["can_see_usd"] = can_see_usd
    # Pour les matières laizées, plusieurs lignes ont le même matiere_id → on renvoie toutes
    matching = [x for x in items if x["matiere_id"] == matiere_id]
    return {
        "ok": True,
        "item": matching[0] if matching else None,
        "items_matiere": matching,
        "summary": summary,
    }


@router.put("/api/stock/valorisation/{matiere_id}/cout-transport")
async def toggle_valorisation_cout_transport(matiere_id: int, request: Request):
    """Cycle le flag cout_transport_inclus pour une matière (3 états).

    - 0 : off
    - 1 : container complet (supplément = coût container / m² × surface_bobine)
    - 2 : demi-container    (supplément = coût demi-container / m² × surface_bobine)

    Réservé Direction / superadmin. Sans body → cycle 0→1→2→0. Avec body
    `{"cout_transport_inclus": N}` (N ∈ {0,1,2}) → fixe la valeur explicitement.
    Une valeur booléenne True est mappée à 1 (rétrocompat clients v1)."""
    user = require_valorisation_usd_admin(request)
    body = await request.json() if request.headers.get("content-length") else {}
    requested = body.get("cout_transport_inclus") if isinstance(body, dict) else None
    user_name = (user.get("nom") or user.get("email") or "").strip() or None
    now = _now_paris().strftime("%Y-%m-%dT%H:%M:%S")
    with get_db() as conn:
        mat = conn.execute(
            "SELECT id FROM matieres_premieres WHERE id=?", (matiere_id,)
        ).fetchone()
        if not mat:
            raise HTTPException(404, "Matière introuvable.")
        prev = conn.execute(
            "SELECT cout_transport_inclus FROM mp_valorisation WHERE matiere_id=?",
            (matiere_id,),
        ).fetchone()
        # Détermine la nouvelle valeur (0/1/2)
        if requested is None:
            try:
                cur = int(prev["cout_transport_inclus"] or 0) if prev else 0
            except (TypeError, ValueError):
                cur = 0
            new_val = (cur + 1) % 3
        elif isinstance(requested, bool):
            new_val = 1 if requested else 0
        else:
            try:
                new_val = int(requested)
            except (TypeError, ValueError):
                new_val = 0
            if new_val not in (0, 1, 2):
                raise HTTPException(400, "cout_transport_inclus doit être 0, 1 ou 2.")
        if prev:
            conn.execute(
                "UPDATE mp_valorisation SET cout_transport_inclus=?, updated_at=?, updated_by_name=? WHERE matiere_id=?",
                (new_val, now, user_name, matiere_id),
            )
        else:
            conn.execute(
                """INSERT INTO mp_valorisation (matiere_id, prix_unitaire, cout_transport_inclus, updated_at, updated_by_name)
                   VALUES (?,0,?,?,?)""",
                (matiere_id, new_val, now, user_name),
            )
        conn.commit()
        items = _valorisation_query(conn)
        taux = _get_taux_eur_usd(conn)
        tax_pct = _get_import_tax_pct(conn)
        c_full, c_half, q_full, q_half = _get_container_params(conn)
    _enrich_items_with_usd(items, taux, tax_pct, c_full, c_half, q_full, q_half)
    summary = _valorisation_summary(items, taux, tax_pct, c_full, c_half, q_full, q_half)
    summary["can_see_usd"] = True
    matching = [x for x in items if x["matiere_id"] == matiere_id]
    return {
        "ok": True,
        "cout_transport_inclus": new_val,
        "item": matching[0] if matching else None,
        "items_matiere": matching,
        "summary": summary,
    }


@router.put("/api/stock/valorisation/{matiere_id}/taxe-importation")
async def toggle_valorisation_taxe_importation(matiere_id: int, request: Request):
    """Bascule le flag taxe_importation pour une matière. Réservé Direction / superadmin.
    Crée la ligne mp_valorisation si nécessaire."""
    user = require_valorisation_usd_admin(request)
    body = await request.json() if request.headers.get("content-length") else {}
    requested = body.get("taxe_importation") if isinstance(body, dict) else None
    user_name = (user.get("nom") or user.get("email") or "").strip() or None
    now = _now_paris().strftime("%Y-%m-%dT%H:%M:%S")
    with get_db() as conn:
        mat = conn.execute(
            "SELECT id FROM matieres_premieres WHERE id=?", (matiere_id,)
        ).fetchone()
        if not mat:
            raise HTTPException(404, "Matière introuvable.")
        prev = conn.execute(
            "SELECT taxe_importation FROM mp_valorisation WHERE matiere_id=?",
            (matiere_id,),
        ).fetchone()
        if requested is None:
            current = bool(prev["taxe_importation"]) if prev else False
            new_val = not current
        else:
            new_val = bool(requested)
        if prev:
            conn.execute(
                "UPDATE mp_valorisation SET taxe_importation=?, updated_at=?, updated_by_name=? WHERE matiere_id=?",
                (1 if new_val else 0, now, user_name, matiere_id),
            )
        else:
            conn.execute(
                """INSERT INTO mp_valorisation (matiere_id, prix_unitaire, taxe_importation, updated_at, updated_by_name)
                   VALUES (?,0,?,?,?)""",
                (matiere_id, 1 if new_val else 0, now, user_name),
            )
        conn.commit()
        items = _valorisation_query(conn)
        taux = _get_taux_eur_usd(conn)
        tax_pct = _get_import_tax_pct(conn)
        c_full, c_half, q_full, q_half = _get_container_params(conn)
    _enrich_items_with_usd(items, taux, tax_pct, c_full, c_half, q_full, q_half)
    summary = _valorisation_summary(items, taux, tax_pct, c_full, c_half, q_full, q_half)
    summary["can_see_usd"] = True
    matching = [x for x in items if x["matiere_id"] == matiere_id]
    return {
        "ok": True,
        "taxe_importation": new_val,
        "item": matching[0] if matching else None,
        "items_matiere": matching,
        "summary": summary,
    }


@router.put("/api/stock/valorisation/{matiere_id}/prix-en-usd")
async def toggle_valorisation_prix_en_usd(matiere_id: int, request: Request):
    """Bascule le flag prix_en_usd pour une matière. Réservé Direction / superadmin.
    Crée la ligne mp_valorisation si elle n'existe pas (utile pour les matières laizées
    qui n'ont pas forcément de prix_unitaire stocké)."""
    user = require_valorisation_usd_admin(request)
    body = await request.json() if request.headers.get("content-length") else {}
    requested = body.get("prix_en_usd") if isinstance(body, dict) else None
    user_name = (user.get("nom") or user.get("email") or "").strip() or None
    now = _now_paris().strftime("%Y-%m-%dT%H:%M:%S")
    with get_db() as conn:
        mat = conn.execute(
            "SELECT id FROM matieres_premieres WHERE id=?", (matiere_id,)
        ).fetchone()
        if not mat:
            raise HTTPException(404, "Matière introuvable.")
        prev = conn.execute(
            "SELECT prix_unitaire, prix_en_usd FROM mp_valorisation WHERE matiere_id=?",
            (matiere_id,),
        ).fetchone()
        if requested is None:
            # Toggle si pas de valeur explicite
            current = bool(prev["prix_en_usd"]) if prev else False
            new_val = not current
        else:
            new_val = bool(requested)
        if prev:
            conn.execute(
                "UPDATE mp_valorisation SET prix_en_usd=?, updated_at=?, updated_by_name=? WHERE matiere_id=?",
                (1 if new_val else 0, now, user_name, matiere_id),
            )
        else:
            conn.execute(
                """INSERT INTO mp_valorisation (matiere_id, prix_unitaire, prix_en_usd, updated_at, updated_by_name)
                   VALUES (?,0,?,?,?)""",
                (matiere_id, 1 if new_val else 0, now, user_name),
            )
        conn.commit()
        items = _valorisation_query(conn)
        taux = _get_taux_eur_usd(conn)
        tax_pct = _get_import_tax_pct(conn)
        c_full, c_half, q_full, q_half = _get_container_params(conn)
    _enrich_items_with_usd(items, taux, tax_pct, c_full, c_half, q_full, q_half)
    summary = _valorisation_summary(items, taux, tax_pct, c_full, c_half, q_full, q_half)
    summary["can_see_usd"] = True
    matching = [x for x in items if x["matiere_id"] == matiere_id]
    return {
        "ok": True,
        "prix_en_usd": new_val,
        "item": matching[0] if matching else None,
        "items_matiere": matching,
        "summary": summary,
    }


@router.get("/api/stock/valorisation/{matiere_id}/historique")
def get_valorisation_historique(matiere_id: int, request: Request):
    require_stock_matieres_admin(request)
    with get_db() as conn:
        mat = conn.execute(
            """SELECT mp.id, mp.categorie, mp.reference, mp.designation
               FROM matieres_premieres mp WHERE mp.id=?""",
            (matiere_id,),
        ).fetchone()
        if not mat:
            raise HTTPException(404, "Matière introuvable.")
        rows = conn.execute(
            """SELECT id, prix_avant, prix_apres, note, created_at, created_by_name
               FROM mp_valorisation_historique
               WHERE matiere_id=?
               ORDER BY datetime(created_at) DESC, id DESC""",
            (matiere_id,),
        ).fetchall()
    return {
        "matiere": {
            "id": mat["id"],
            "categorie": mat["categorie"],
            "categorie_label": _MP_CATEGORIE_LABELS.get(mat["categorie"], mat["categorie"] or ""),
            "reference": mat["reference"],
            "designation": mat["designation"],
        },
        "historique": [
            {
                "id": r["id"],
                "prix_avant": float(r["prix_avant"]) if r["prix_avant"] is not None else None,
                "prix_apres": float(r["prix_apres"]) if r["prix_apres"] is not None else 0.0,
                "note": r["note"],
                "created_at": r["created_at"],
                "created_by_name": r["created_by_name"],
            }
            for r in rows
        ],
    }


@router.get("/api/stock/valorisation/export")
def export_valorisation(request: Request):
    require_stock_matieres_admin(request)
    with get_db() as conn:
        items = _valorisation_query(conn)
    summary = _valorisation_summary(items)
    # Construction d'un classeur Excel avec une feuille de détail + une feuille récap
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError as e:
        raise HTTPException(500, f"openpyxl indisponible : {e}") from None
    wb = Workbook()
    ws = wb.active
    ws.title = "Matières premières"
    head_fill = PatternFill("solid", fgColor="1E293B")
    head_font = Font(bold=True, color="FFFFFF")
    total_font = Font(bold=True)
    headers = [
        "Catégorie", "Référence", "Désignation", "Laize",
        "Quantité", "Unité",
        "Prix m² (€)", "Métrage (m)",
        "Prix unitaire (€)", "Valorisation (€)",
    ]
    ws.append(headers)
    for col_idx, _ in enumerate(headers, start=1):
        c = ws.cell(row=1, column=col_idx)
        c.fill = head_fill
        c.font = head_font
        c.alignment = Alignment(horizontal="center", vertical="center")
    grand_total = 0.0
    cur_cat: Optional[str] = None
    cat_total = 0.0
    cat_count = 0
    n_cols = len(headers)

    def _write_cat_total(label: str, tot: float) -> None:
        row = [f"Sous-total {label}"] + [""] * (n_cols - 2) + [round(tot, 2)]
        ws.append(row)
        r = ws.max_row
        for col_idx in range(1, n_cols + 1):
            ws.cell(row=r, column=col_idx).font = total_font
        ws.cell(row=r, column=n_cols).number_format = "#,##0.00 €"

    for it in items:
        if cur_cat is not None and it["categorie"] != cur_cat and cat_count > 0:
            _write_cat_total(_MP_CATEGORIE_LABELS.get(cur_cat, cur_cat), cat_total)
            cat_total = 0.0
            cat_count = 0
        cur_cat = it["categorie"]
        ws.append([
            it["categorie_label"],
            it["reference"],
            it["designation"],
            it.get("laize_label") or "",
            it["quantite"],
            it["unite"],
            it.get("prix_eur_m2") if it.get("laizee") else "",
            it.get("metres_lineaires_par_bobine") if it.get("laizee") else "",
            it["prix_unitaire"],
            it["valorisation"],
        ])
        r = ws.max_row
        if it.get("laizee"):
            ws.cell(row=r, column=7).number_format = "#,##0.0000 €"
            ws.cell(row=r, column=8).number_format = "#,##0.0 m"
        ws.cell(row=r, column=9).number_format = "#,##0.0000 €"
        ws.cell(row=r, column=10).number_format = "#,##0.00 €"
        cat_total += it["valorisation"]
        cat_count += 1
        grand_total += it["valorisation"]
    if cur_cat is not None and cat_count > 0:
        _write_cat_total(_MP_CATEGORIE_LABELS.get(cur_cat, cur_cat), cat_total)
    # Ligne grand total
    ws.append([])
    ws.append(["TOTAL MATIÈRES PREMIÈRES"] + [""] * (n_cols - 2) + [round(grand_total, 2)])
    r = ws.max_row
    for col_idx in range(1, n_cols + 1):
        cell = ws.cell(row=r, column=col_idx)
        cell.font = Font(bold=True, size=12)
        cell.fill = PatternFill("solid", fgColor="DBEAFE")
    ws.cell(row=r, column=n_cols).number_format = "#,##0.00 €"
    # Largeurs colonnes
    widths = [14, 22, 40, 10, 12, 10, 14, 14, 18, 18]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = "A2"

    # Feuille récap par catégorie
    ws2 = wb.create_sheet("Récapitulatif")
    ws2.append(["Catégorie", "Nb références", "Nb références valorisées", "Total (€)"])
    for col_idx in range(1, 5):
        c = ws2.cell(row=1, column=col_idx)
        c.fill = head_fill
        c.font = head_font
        c.alignment = Alignment(horizontal="center", vertical="center")
    for c in summary["categories"]:
        ws2.append([c["categorie_label"], c["nb_refs"], c["nb_refs_valorisees"], c["total"]])
        ws2.cell(row=ws2.max_row, column=4).number_format = "#,##0.00 €"
    ws2.append([])
    ws2.append(["TOTAL", summary["nb_refs"], summary["nb_refs_valorisees"], summary["total_mp"]])
    r = ws2.max_row
    for col_idx in range(1, 5):
        cell = ws2.cell(row=r, column=col_idx)
        cell.font = Font(bold=True, size=12)
        cell.fill = PatternFill("solid", fgColor="DBEAFE")
    ws2.cell(row=r, column=4).number_format = "#,##0.00 €"
    for i, w in enumerate([20, 16, 24, 18], start=1):
        ws2.column_dimensions[chr(64 + i)].width = w
    ws2.freeze_panes = "A2"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    date_str = _now_paris().strftime("%Y-%m-%d")
    filename = f"valorisation-stock-{date_str}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ═════════════════════════════════════════════════════════════════════════
# Valorisation Produits Finis (PF + Négoce) — Contrôle → Valorisation
# Source d'import : feuille "Valorisation" de Lignes_de_facturation.xlsx
# ═════════════════════════════════════════════════════════════════════════


def _pf_valo_normalize_ref(ref: str) -> str:
    return canoniser_reference_produit(ref)


def _pf_valo_pick_stock(conn: sqlite3.Connection, produit_type: str) -> dict[int, float]:
    """Quantité totale par produit_id (somme lots_stock + fallback stock_emplacements)."""
    out: dict[int, float] = {}
    rows = conn.execute(
        """
        SELECT p.id AS produit_id, COALESCE(SUM(l.quantite_restante),0) AS q
        FROM produits p
        LEFT JOIN lots_stock l ON l.produit_id = p.id AND l.quantite_restante > 0.0001
        WHERE COALESCE(p.type, 'fabrique') = ?
        GROUP BY p.id
        """,
        (produit_type,),
    ).fetchall()
    for r in rows:
        out[int(r["produit_id"])] = float(r["q"] or 0)
    # Compléter avec stock_emplacements pour les refs sans lots (legacy)
    rows2 = conn.execute(
        """
        SELECT p.id AS produit_id, COALESCE(SUM(s.quantite),0) AS q
        FROM produits p
        JOIN stock_emplacements s ON s.produit_id = p.id AND s.quantite > 0.0001
        WHERE COALESCE(p.type, 'fabrique') = ?
        GROUP BY p.id
        """,
        (produit_type,),
    ).fetchall()
    for r in rows2:
        pid = int(r["produit_id"])
        if out.get(pid, 0) <= 0:
            out[pid] = float(r["q"] or 0)
    return out


_PF_UNITE_PER_MILLE = frozenset({"etiquette", "etiquettes"})


def _pf_is_unite_par_mille(unite: str) -> bool:
    """Vrai si l'unité est facturée au mille (le prix HT stocké est /1000 unités)."""
    u = (unite or "").strip().lower()
    # Normalise les accents pour matcher "étiquette" / "étiquettes"
    u = u.replace("é", "e").replace("è", "e").replace("ê", "e")
    return u in _PF_UNITE_PER_MILLE


def _pf_dernieres_conversions(conn: sqlite3.Connection) -> dict[int, str]:
    """{produit_id: date de la dernière conversion d'unité}.

    Une conversion (« étiquette → cartons ») multiplie le stock par son facteur
    mais ne touche pas au prix : celui-ci reste exprimé dans l'ancienne unité.
    938/0038 passé de bobine à carton (×1/12) gardait 1,33 €/bobine, appliqué
    à des cartons que RVGI facture 15,36 € — la ligne valait douze fois moins.
    Un prix posé avant la dernière conversion est donc périmé."""
    try:
        rows = conn.execute(
            "SELECT produit_id, MAX(created_at) AS d FROM mouvements_stock "
            "WHERE note LIKE ? GROUP BY produit_id",
            (_NOTE_CONVERSION_UNITE + "%",),
        ).fetchall()
    except Exception:
        return {}
    out: dict[int, str] = {}
    for r in rows:
        try:
            out[int(r["produit_id"])] = str(r["d"] or "")
        except (TypeError, ValueError):
            continue
    return out


def _pf_prix_avant_conversion(date_prix, pid: int, conversions: dict[int, str]) -> bool:
    """Vrai si le prix daté `date_prix` précède une conversion d'unité du produit."""
    conv = conversions.get(pid)
    if not conv:
        return False
    return str(date_prix or "")[:19] < conv[:19]


def _pf_valo_query(conn: sqlite3.Connection) -> list[dict]:
    """Liste de toutes les références (fabrique + négoce) avec leur prix HT courant + stock.

    Pour les produits facturés au mille (unité = étiquette[s]), le prix HT stocké
    correspond au prix pour 1000 unités. La valorisation = qte * prix / 1000.
    """
    cols_v = {r[1] for r in conn.execute("PRAGMA table_info(pf_valorisation)").fetchall()}
    transport_sql = "COALESCE(v.transport_import, 0)" if "transport_import" in cols_v else "0"
    rows = conn.execute(
        """
        SELECT p.id, p.reference, p.designation, p.unite,
               COALESCE(p.type, 'fabrique') AS type,
               v.prix_unitaire_ht, v.source_prix, v.statut, v.date_derniere_cmd,
               v.updated_at, v.updated_by_name, %s AS transport_import
        FROM produits p
        LEFT JOIN pf_valorisation v ON v.produit_id = p.id
        ORDER BY p.reference ASC
        """ % transport_sql
    ).fetchall()
    stock_fab = _pf_valo_pick_stock(conn, "fabrique")
    stock_neg = _pf_valo_pick_stock(conn, "negoce")
    # Sans prix importé : dernière commande d'achat RVGI (sous-traitance), à
    # défaut dernière commande client (cf. app/services/pf_prix_achat.py).
    taux_usd = _get_taux_eur_usd(conn)
    conversions = _pf_dernieres_conversions(conn)
    out: list[dict] = []
    for r in rows:
        ptype = r["type"]
        pid = int(r["id"])
        stock = stock_fab.get(pid, 0.0) if ptype == "fabrique" else stock_neg.get(pid, 0.0)
        prix = float(r["prix_unitaire_ht"] or 0) if r["prix_unitaire_ht"] is not None else 0.0
        unite = r["unite"] or ""
        par_mille = _pf_is_unite_par_mille(unite)
        divisor = 1000.0 if par_mille else 1.0
        source_prix = r["source_prix"]
        achat = None
        # Prix importé avant une conversion d'unité : il est dans l'ancienne
        # unité. RVGI le donne dans la nouvelle ; à défaut on garde l'ancien.
        perime = prix > 0 and _pf_prix_avant_conversion(r["updated_at"], pid, conversions)
        if prix <= 0 or perime:
            achat = _pf_prix_achat.prix_rvgi(r["reference"], par_mille, taux_usd, unite, stock)
            if achat:
                prix = achat["prix"]
                source_prix = achat["source"]
        transport = bool(r["transport_import"]) and prix > 0
        prix_effectif = _pf_prix_avec_transport(prix, transport)
        valorisation = round(stock * prix_effectif / divisor, 2)
        out.append({
            "id": pid,
            "reference": r["reference"],
            "designation": r["designation"],
            "unite": unite,
            "par_mille": par_mille,
            "type": ptype,  # 'fabrique' ou 'negoce'
            "type_label": "Négoce" if ptype == "negoce" else "Fabriqué",
            "quantite": round(stock, 4),
            "prix_unitaire_ht": prix,
            "valorisation": valorisation,
            "source_prix": source_prix,
            "prix_origine": achat["origine"] if achat else ("valorisation" if prix > 0 else None),
            "achat_fournisseur": achat["fournisseur"] if achat else None,
            "achat_detail": achat["detail"] if achat else None,
            "transport_import": transport,
            "transport_part": "1/%g" % PF_TRANSPORT_IMPORT_DIVISEUR,
            "transport_ht": round(prix_effectif - prix, 6),
            "prix_avec_transport": round(prix_effectif, 6),
            "statut": r["statut"],
            "date_derniere_cmd": r["date_derniere_cmd"],
            "updated_at": r["updated_at"],
            "updated_by_name": r["updated_by_name"],
            "has_price": prix > 0,
        })
    return out


def _pf_prix_avec_transport(prix: float, transport: bool) -> float:
    """Prix HT augmenté du transport d'un produit importé (prix / diviseur)."""
    if not transport or prix <= 0 or PF_TRANSPORT_IMPORT_DIVISEUR <= 0:
        return prix
    return prix + prix / PF_TRANSPORT_IMPORT_DIVISEUR


def _pf_valo_query_at_date(conn: sqlite3.Connection, snapshot_date: str | None) -> list[dict]:
    """Idem _pf_valo_query mais reconstitue quantité et prix HT à la date."""
    items = _pf_valo_query(conn)
    if not snapshot_date:
        return items
    stock_pf = _pf_stock_snapshot_at_date(conn, snapshot_date)
    # Clôture d'inventaire (cf. _valorisation_query_at_date).
    ecart_pf = _valo_cloture.ecarts_pf(conn, snapshot_date)
    if ecart_pf:
        stock_pf = dict(stock_pf)
        for k, d in ecart_pf.items():
            stock_pf[k] = stock_pf.get(k, 0.0) + d
    date_prix = _valo_cloture.date_prix(conn, snapshot_date)
    prix_map = _pf_price_snapshot_at_date(conn, date_prix)
    # Un prix historisé avant une conversion d'unité est dans l'ancienne unité
    # alors que la quantité reconstituée est ramenée à la nouvelle : on lui
    # préfère le prix courant, que _pf_valo_query a déjà remis dans la bonne.
    conversions = _pf_dernieres_conversions(conn)
    dates_prix: dict[int, str] = {}
    if conversions:
        ids = list(conversions)
        rows_h = conn.execute(
            "SELECT produit_id, MAX(created_at) AS d FROM pf_valorisation_historique "
            "WHERE created_at <= ? AND produit_id IN (%s) GROUP BY produit_id"
            % ",".join("?" * len(ids)),
            (_date_iso_end_of_day(date_prix), *ids),
        ).fetchall()
        dates_prix = {int(r["produit_id"]): str(r["d"] or "") for r in rows_h}
    for it in items:
        try:
            pid = int(it["id"])
        except (TypeError, ValueError, KeyError):
            continue
        new_qte = float(stock_pf.get(pid, it.get("quantite") or 0))
        # Même plancher que les matières : une correction rattachée à la
        # clôture qui dépasse le stock du soir (stock entré après la date)
        # amène la ligne à zéro, elle ne retranche rien de la valeur.
        new_qte = max(0.0, new_qte)
        # Un prix historisé à 0 veut dire « pas renseigné » (un import a remis
        # 1077/0035 à zéro le 19/06) : il ne masque pas le prix courant, qui
        # vient alors de RVGI ou d'une saisie à la main.
        hist = float(prix_map.get(pid) or 0)
        if hist > 0 and _pf_prix_avant_conversion(dates_prix.get(pid), pid, conversions):
            hist = 0.0
        new_prix = hist if hist > 0 else float(it.get("prix_unitaire_ht") or 0)
        divisor = 1000.0 if it.get("par_mille") else 1.0
        transport = bool(it.get("transport_import")) and new_prix > 0
        prix_effectif = _pf_prix_avec_transport(new_prix, transport)
        it["quantite"] = round(new_qte, 4)
        it["prix_unitaire_ht"] = new_prix
        it["transport_ht"] = round(prix_effectif - new_prix, 6)
        it["prix_avec_transport"] = round(prix_effectif, 6)
        it["valorisation"] = round(new_qte * prix_effectif / divisor, 2)
        it["has_price"] = new_prix > 0
    return items


def _pf_valo_summary(
    items: list[dict],
    *,
    charge_prod_pct: float = 0.0,
    storage_fees_pct: float = 0.0,
) -> dict:
    total_fab = 0.0
    total_neg = 0.0
    nb_fab = 0
    nb_fab_valued = 0
    nb_neg = 0
    nb_neg_valued = 0
    nb_sans_prix = 0
    for it in items:
        if it["type"] == "negoce":
            nb_neg += 1
            total_neg += it["valorisation"]
            if it["has_price"]:
                nb_neg_valued += 1
            else:
                nb_sans_prix += 1
        else:
            nb_fab += 1
            total_fab += it["valorisation"]
            if it["has_price"]:
                nb_fab_valued += 1
            else:
                nb_sans_prix += 1
    total_pf = total_fab + total_neg
    # Valo PF avec charges = valo_pf * (1 + storage/100) * (1 - charge/100)
    # (charge_production_pct est un multiplicateur (1 - x/100), pas un diviseur)
    charge_mult = 1.0 - (charge_prod_pct / 100.0)
    if charge_mult < 0:
        charge_mult = 0.0  # garde-fou : borné à 100 % max côté validator
    total_pf_avec_charges = total_pf * (1.0 + storage_fees_pct / 100.0) * charge_mult
    return {
        "total_pf": round(total_pf, 2),
        "total_fabrique": round(total_fab, 2),
        "total_negoce": round(total_neg, 2),
        "nb_refs": nb_fab + nb_neg,
        "nb_refs_fabrique": nb_fab,
        "nb_refs_negoce": nb_neg,
        "nb_refs_valorisees": nb_fab_valued + nb_neg_valued,
        "nb_refs_sans_prix": nb_sans_prix,
        "charge_production_pct": round(charge_prod_pct, 4),
        "storage_fees_pct": round(storage_fees_pct, 4),
        "total_pf_avec_charges": round(total_pf_avec_charges, 2),
        "total_charges_prod": round(total_pf_avec_charges - total_pf, 2),
    }


def _pf_enrich_charges(
    items: list[dict],
    *,
    charge_prod_pct: float,
    storage_fees_pct: float,
) -> None:
    """Ajoute sur chaque item :
    - valorisation_avec_charges : valo * (1 + storage/100) * (1 - charge/100)
    - charges_prod : valorisation_avec_charges - valorisation
    """
    charge_mult = 1.0 - (charge_prod_pct / 100.0)
    if charge_mult < 0:
        charge_mult = 0.0
    mult = (1.0 + storage_fees_pct / 100.0) * charge_mult
    for it in items:
        v = float(it.get("valorisation") or 0)
        v_charged = v * mult
        it["valorisation_avec_charges"] = round(v_charged, 2)
        it["charges_prod"] = round(v_charged - v, 2)


@router.get("/api/stock/valorisation/pf")
def list_valorisation_pf(request: Request, date: str | None = None):
    """Liste tous les produits finis (fabrique + négoce) avec prix HT courant et stock.
    Query optionnel `date=YYYY-MM-DD` → snapshot à la date (stock + prix historisés)."""
    require_stock_matieres_admin(request)
    snapshot_date = _parse_snapshot_date(date)
    with get_db() as conn:
        items = _pf_valo_query_at_date(conn, snapshot_date)
        charge = _get_charge_production_pct(conn)
        storage = _get_storage_fees_pct(conn)
    _pf_enrich_charges(items, charge_prod_pct=charge, storage_fees_pct=storage)
    summary = _pf_valo_summary(items, charge_prod_pct=charge, storage_fees_pct=storage)
    summary["snapshot_date"] = snapshot_date
    return {"items": items, "summary": summary}


@router.put("/api/stock/valorisation/pf/{produit_id}")
async def update_valorisation_pf(produit_id: int, request: Request):
    """Met à jour le prix unitaire HT d'un produit fini (ou négoce). Trace l'historique."""
    user = require_stock_matieres_admin(request)
    body = await request.json()
    raw = body.get("prix_unitaire_ht", body.get("prix_unitaire"))
    try:
        new_price = float(raw) if raw not in (None, "") else 0.0
    except (TypeError, ValueError):
        raise HTTPException(400, "Prix invalide.") from None
    if new_price < 0:
        raise HTTPException(400, "Prix négatif.")
    if new_price > 1_000_000:
        raise HTTPException(400, "Prix hors limites.")
    now = _now_paris().strftime("%Y-%m-%dT%H:%M:%S")
    user_name = (user.get("nom") or user.get("email") or "").strip() or None
    user_id = user.get("id")
    with get_db() as conn:
        prod = conn.execute(
            "SELECT id, reference, designation, unite, type FROM produits WHERE id=?",
            (produit_id,),
        ).fetchone()
        if not prod:
            raise HTTPException(404, "Produit introuvable.")
        prev = conn.execute(
            "SELECT prix_unitaire_ht FROM pf_valorisation WHERE produit_id=?",
            (produit_id,),
        ).fetchone()
        prev_price = float(prev["prix_unitaire_ht"]) if prev and prev["prix_unitaire_ht"] is not None else None
        if (prev_price or 0) == new_price:
            # Pas de changement réel : on rafraîchit juste l'item sans logger
            pass
        else:
            conn.execute(
                """
                INSERT INTO pf_valorisation (produit_id, prix_unitaire_ht, source_prix, updated_at, updated_by, updated_by_name)
                VALUES (?, ?, 'Saisi à la main', ?, ?, ?)
                ON CONFLICT(produit_id) DO UPDATE SET
                    prix_unitaire_ht = excluded.prix_unitaire_ht,
                    source_prix = excluded.source_prix,
                    updated_at = excluded.updated_at,
                    updated_by = excluded.updated_by,
                    updated_by_name = excluded.updated_by_name
                """,
                (produit_id, new_price, now, user_id, user_name),
            )
            conn.execute(
                """
                INSERT INTO pf_valorisation_historique
                  (produit_id, prix_avant, prix_apres, source, note, created_at, created_by, created_by_name)
                VALUES (?, ?, ?, 'edition', ?, ?, ?, ?)
                """,
                (produit_id, prev_price, new_price, None, now, user_id, user_name),
            )
            conn.commit()
        items = _pf_valo_query(conn)
        charge = _get_charge_production_pct(conn)
        storage = _get_storage_fees_pct(conn)
    _pf_enrich_charges(items, charge_prod_pct=charge, storage_fees_pct=storage)
    item = next((x for x in items if x["id"] == produit_id), None)
    return {
        "item": item,
        "summary": _pf_valo_summary(
            items, charge_prod_pct=charge, storage_fees_pct=storage
        ),
    }


@router.put("/api/stock/valorisation/pf/{produit_id}/transport")
async def update_valorisation_pf_transport(produit_id: int, request: Request):
    """Ajoute (ou retire) le transport d'un produit importé à son prix de
    valorisation. Body : {"transport": true | false}."""
    user = require_stock_matieres_admin(request)
    body = await request.json()
    actif = 1 if body.get("transport") else 0
    now = _now_paris().strftime("%Y-%m-%dT%H:%M:%S")
    user_name = (user.get("nom") or user.get("email") or "").strip() or None
    with get_db() as conn:
        prod = conn.execute("SELECT reference FROM produits WHERE id=?", (produit_id,)).fetchone()
        if not prod:
            raise HTTPException(404, "Produit introuvable.")
        conn.execute(
            """INSERT INTO pf_valorisation (produit_id, prix_unitaire_ht, transport_import,
                                            transport_maj_le, transport_maj_par)
               VALUES (?, 0, ?, ?, ?)
               ON CONFLICT(produit_id) DO UPDATE SET
                 transport_import = excluded.transport_import,
                 transport_maj_le = excluded.transport_maj_le,
                 transport_maj_par = excluded.transport_maj_par""",
            (produit_id, actif, now, user_name),
        )
        conn.commit()
        items = _pf_valo_query(conn)
        charge = _get_charge_production_pct(conn)
        storage = _get_storage_fees_pct(conn)
    log_action(
        user=user, action="UPDATE", module="stock",
        objet=f"Transport import {prod['reference']}",
        detail={"produit_id": produit_id, "transport": bool(actif),
                "part": f"1/{PF_TRANSPORT_IMPORT_DIVISEUR:g}"},
        ip=request.client.host if request.client else None,
    )
    _pf_enrich_charges(items, charge_prod_pct=charge, storage_fees_pct=storage)
    item = next((x for x in items if x["id"] == produit_id), None)
    return {"ok": True, "item": item}


@router.get("/api/stock/valorisation/pf/{produit_id}/historique")
def get_valorisation_pf_historique(produit_id: int, request: Request):
    require_stock_matieres_admin(request)
    with get_db() as conn:
        prod = conn.execute(
            "SELECT id, reference, designation FROM produits WHERE id=?",
            (produit_id,),
        ).fetchone()
        if not prod:
            raise HTTPException(404, "Produit introuvable.")
        rows = conn.execute(
            """SELECT id, prix_avant, prix_apres, source, note, created_at, created_by_name
               FROM pf_valorisation_historique WHERE produit_id=?
               ORDER BY datetime(created_at) DESC, id DESC""",
            (produit_id,),
        ).fetchall()
    return {
        "produit": {
            "id": prod["id"],
            "reference": prod["reference"],
            "designation": prod["designation"],
        },
        "historique": [
            {
                "id": r["id"],
                "prix_avant": float(r["prix_avant"]) if r["prix_avant"] is not None else None,
                "prix_apres": float(r["prix_apres"]) if r["prix_apres"] is not None else 0.0,
                "source": r["source"],
                "note": r["note"],
                "created_at": r["created_at"],
                "created_by_name": r["created_by_name"],
            }
            for r in rows
        ],
    }


# ─────────── Import Excel (feuille "Valorisation") ───────────

def _pf_valo_parse_excel(file_bytes: bytes) -> tuple[list[dict], list[str]]:
    """Parse la feuille Valorisation. Retourne (rows, warnings).
    Format attendu : Référence, Désignation, Unité (MySIFA), …, Prix unitaire HT, …, Statut, Source prix.
    Recherche la feuille 'Valorisation' (insensible à la casse) ou prend la 1re feuille en fallback.
    """
    try:
        from openpyxl import load_workbook
    except ImportError as e:
        raise HTTPException(500, f"openpyxl indisponible : {e}") from None
    try:
        wb = load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
    except Exception as e:
        raise HTTPException(400, f"Fichier Excel illisible : {e}") from None
    sheet_name = None
    for sn in wb.sheetnames:
        if sn.strip().lower() == "valorisation":
            sheet_name = sn
            break
    if not sheet_name:
        sheet_name = wb.sheetnames[0]
    ws = wb[sheet_name]
    # En-têtes (ligne 1)
    headers_raw = []
    for cell in next(ws.iter_rows(min_row=1, max_row=1, values_only=True)):
        headers_raw.append(str(cell).strip() if cell is not None else "")
    def find_col(*candidates: str) -> int | None:
        norm = lambda s: re.sub(r"\s+", " ", (s or "").strip().lower())
        targets = {norm(c) for c in candidates}
        for i, h in enumerate(headers_raw):
            if norm(h) in targets:
                return i
        return None
    idx_ref = find_col("Référence", "Reference", "Ref", "Référence produit")
    idx_des = find_col("Désignation", "Designation")
    idx_unite = find_col("Unité (MySIFA)", "Unité MySIFA", "Unite (MySIFA)", "Unité")
    idx_qte = find_col("Quantité stock", "Quantite stock", "Quantité")
    idx_date = find_col("Date dernière cmd", "Date derniere cmd", "Date dernière commande")
    idx_ht = find_col("Prix unitaire HT", "Prix HT", "PU HT")
    idx_statut = find_col("Statut")
    idx_source = find_col("Source prix", "Source")
    warnings: list[str] = []
    if idx_ref is None:
        raise HTTPException(400, "Colonne 'Référence' introuvable dans la feuille Valorisation.")
    if idx_ht is None:
        raise HTTPException(400, "Colonne 'Prix unitaire HT' introuvable dans la feuille Valorisation.")
    rows_out: list[dict] = []
    for r_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if not row:
            continue
        ref = row[idx_ref] if idx_ref < len(row) else None
        if ref is None:
            continue
        ref_s = _pf_valo_normalize_ref(str(ref))
        if not ref_s:
            continue
        prix_raw = row[idx_ht] if (idx_ht is not None and idx_ht < len(row)) else None
        try:
            prix = float(prix_raw) if prix_raw not in (None, "") else 0.0
        except (TypeError, ValueError):
            warnings.append(f"Ligne {r_idx}: prix HT illisible « {prix_raw} » — ignoré (mis à 0)")
            prix = 0.0
        des = row[idx_des] if (idx_des is not None and idx_des < len(row)) else None
        unite = row[idx_unite] if (idx_unite is not None and idx_unite < len(row)) else None
        date_cmd = row[idx_date] if (idx_date is not None and idx_date < len(row)) else None
        statut = row[idx_statut] if (idx_statut is not None and idx_statut < len(row)) else None
        source = row[idx_source] if (idx_source is not None and idx_source < len(row)) else None
        # Normaliser la date
        date_s = None
        if date_cmd is not None and date_cmd != "":
            if isinstance(date_cmd, datetime):
                date_s = date_cmd.strftime("%Y-%m-%d")
            else:
                date_s = str(date_cmd).strip() or None
        rows_out.append({
            "reference": ref_s,
            "designation": (str(des).strip() if des is not None else ""),
            "unite": (str(unite).strip() if unite is not None else ""),
            "prix_unitaire_ht": prix,
            "date_derniere_cmd": date_s,
            "statut": (str(statut).strip() if statut is not None else None),
            "source_prix": (str(source).strip() if source is not None else None),
        })
    return rows_out, warnings


@router.post("/api/stock/valorisation/pf/import")
async def import_valorisation_pf(request: Request, file: UploadFile = File(...)):
    """Import du fichier Excel — onglet 'Valorisation'.
    - Crée les références fabrique manquantes (produits.type='fabrique').
    - Met à jour le prix HT pour toutes les refs trouvées.
    - Log un historique avec source='import'.
    """
    user = require_stock_matieres_admin(request)
    if not file or not file.filename:
        raise HTTPException(400, "Aucun fichier reçu.")
    fname = (file.filename or "").lower()
    if not (fname.endswith(".xlsx") or fname.endswith(".xlsm")):
        raise HTTPException(400, "Format attendu : .xlsx ou .xlsm")
    content = await file.read()
    rows, warnings = _pf_valo_parse_excel(content)
    if not rows:
        raise HTTPException(400, "Aucune ligne exploitable dans la feuille Valorisation.")
    now = _now_paris().strftime("%Y-%m-%dT%H:%M:%S")
    user_name = (user.get("nom") or user.get("email") or "").strip() or None
    user_id = user.get("id")
    created = 0
    updated = 0
    unchanged = 0
    skipped: list[dict] = []
    with get_db() as conn:
        for row in rows:
            ref = row["reference"]
            des = row["designation"] or ref
            unite = row["unite"] or "étiquette"
            prix = float(row["prix_unitaire_ht"] or 0)
            statut = row["statut"]
            source_prix = row["source_prix"] or "Import Excel"
            date_cmd = row["date_derniere_cmd"]
            existing = conn.execute(
                "SELECT id, designation, unite, type FROM produits WHERE reference=?",
                (ref,),
            ).fetchone()
            if not existing:
                # Création comme produit fabriqué
                cur = conn.execute(
                    "INSERT INTO produits (reference, designation, description, unite, type, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (ref, des, "", unite, "fabrique", now, now),
                )
                pid = int(cur.lastrowid)
                created += 1
            else:
                pid = int(existing["id"])
                # Si le type est negoce, on ne touche pas — l'utilisateur l'a marqué exprès
                # Sinon, on met à jour designation / unité si vides
                if (not existing["designation"]) and des:
                    conn.execute("UPDATE produits SET designation=?, updated_at=? WHERE id=?", (des, now, pid))
                if (not existing["unite"]) and unite:
                    conn.execute("UPDATE produits SET unite=?, updated_at=? WHERE id=?", (unite, now, pid))
            prev = conn.execute(
                "SELECT prix_unitaire_ht FROM pf_valorisation WHERE produit_id=?",
                (pid,),
            ).fetchone()
            prev_price = float(prev["prix_unitaire_ht"]) if prev and prev["prix_unitaire_ht"] is not None else None
            conn.execute(
                """
                INSERT INTO pf_valorisation
                  (produit_id, prix_unitaire_ht, source_prix, statut, date_derniere_cmd, updated_at, updated_by, updated_by_name)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(produit_id) DO UPDATE SET
                  prix_unitaire_ht = excluded.prix_unitaire_ht,
                  source_prix = excluded.source_prix,
                  statut = excluded.statut,
                  date_derniere_cmd = excluded.date_derniere_cmd,
                  updated_at = excluded.updated_at,
                  updated_by = excluded.updated_by,
                  updated_by_name = excluded.updated_by_name
                """,
                (pid, prix, source_prix, statut, date_cmd, now, user_id, user_name),
            )
            if (prev_price or 0) == prix:
                unchanged += 1
            else:
                updated += 1
                conn.execute(
                    """
                    INSERT INTO pf_valorisation_historique
                      (produit_id, prix_avant, prix_apres, source, note, created_at, created_by, created_by_name)
                    VALUES (?, ?, ?, 'import', ?, ?, ?, ?)
                    """,
                    (pid, prev_price, prix, source_prix, now, user_id, user_name),
                )
        conn.commit()
        items = _pf_valo_query(conn)
        charge = _get_charge_production_pct(conn)
        storage = _get_storage_fees_pct(conn)
    _pf_enrich_charges(items, charge_prod_pct=charge, storage_fees_pct=storage)
    return {
        "success": True,
        "stats": {
            "lignes_lues": len(rows),
            "refs_creees": created,
            "refs_mises_a_jour": updated,
            "refs_inchangees": unchanged,
            "avertissements": warnings[:50],
        },
        "summary": _pf_valo_summary(
            items, charge_prod_pct=charge, storage_fees_pct=storage
        ),
    }


@router.get("/api/stock/valorisation/export-pdf")
def export_valorisation_pdf(
    request: Request,
    date: str | None = None,
    type: str = "sommaire",
):
    """Export PDF de la valorisation (MP + PF).

    Query params :
      - date : YYYY-MM-DD optionnel → snapshot à cette date
      - type : lignes | sommaire | insights (par défaut sommaire)

    Réservé Direction + superadmin (contient des chiffres réels/avec charges)."""
    user = require_valorisation_usd_admin(request)
    snapshot_date = _parse_snapshot_date(date)
    type_vue = str(type or "sommaire").strip().lower()
    if type_vue not in ("lignes", "sommaire", "insights"):
        raise HTTPException(400, "Type de vue PDF invalide (attendu : lignes | sommaire | insights).")
    with get_db() as conn:
        items_mp = _valorisation_query_at_date(conn, snapshot_date)
        items_pf = _pf_valo_query_at_date(conn, snapshot_date)
        taux = _get_taux_eur_usd(conn)
        tax_pct = _get_import_tax_pct(conn)
        c_full, c_half, q_full, q_half = _get_container_params(conn)
        charge = _get_charge_production_pct(conn)
        storage = _get_storage_fees_pct(conn)
    _enrich_items_with_usd(items_mp, taux, tax_pct, c_full, c_half, q_full, q_half)
    summary_mp = _valorisation_summary(items_mp, taux, tax_pct, c_full, c_half, q_full, q_half)
    _pf_enrich_charges(items_pf, charge_prod_pct=charge, storage_fees_pct=storage)
    summary_pf = _pf_valo_summary(items_pf, charge_prod_pct=charge, storage_fees_pct=storage)
    try:
        from app.services.valorisation_pdf import build_valorisation_pdf
    except ImportError as e:
        raise HTTPException(500, f"Générateur PDF indisponible : {e}") from None
    try:
        pdf_bytes = build_valorisation_pdf(
            type_vue=type_vue,
            items_mp=items_mp, items_pf=items_pf,
            summary_mp=summary_mp, summary_pf=summary_pf,
            snapshot_date=snapshot_date,
            generated_by=(user.get("nom") or user.get("email") or "").strip() or None,
        )
    except Exception as e:
        raise HTTPException(500, f"Erreur génération PDF : {e}") from None
    date_slug = snapshot_date or _now_paris().strftime("%Y-%m-%d")
    filename = f"valorisation_{type_vue}_{date_slug}.pdf"
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/api/stock/valorisation/pf/export")
def export_valorisation_pf(request: Request):
    """Export Excel des prix unitaires PF actuels (format ré-importable)."""
    require_stock_matieres_admin(request)
    with get_db() as conn:
        items = _pf_valo_query(conn)
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError as e:
        raise HTTPException(500, f"openpyxl indisponible : {e}") from None
    wb = Workbook()
    ws = wb.active
    ws.title = "Valorisation"
    headers = [
        "Référence", "Désignation", "Unité (MySIFA)", "Type",
        "Quantité stock", "Prix unitaire HT", "Valorisation",
        "Date dernière cmd", "Statut", "Source prix",
        "Dernière maj", "Modifié par",
    ]
    head_fill = PatternFill("solid", fgColor="1E293B")
    head_font = Font(color="FFFFFF", bold=True, size=11)
    for c_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=c_idx, value=h)
        cell.fill = head_fill
        cell.font = head_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.freeze_panes = "A2"
    for i, it in enumerate(items, start=2):
        ws.cell(row=i, column=1, value=it["reference"])
        ws.cell(row=i, column=2, value=it["designation"])
        ws.cell(row=i, column=3, value=it["unite"])
        ws.cell(row=i, column=4, value=it["type_label"])
        ws.cell(row=i, column=5, value=it["quantite"])
        ws.cell(row=i, column=6, value=it["prix_unitaire_ht"])
        ws.cell(row=i, column=7, value=it["valorisation"])
        ws.cell(row=i, column=8, value=it.get("date_derniere_cmd") or "")
        ws.cell(row=i, column=9, value=it.get("statut") or "")
        ws.cell(row=i, column=10, value=it.get("source_prix") or "")
        ws.cell(row=i, column=11, value=it.get("updated_at") or "")
        ws.cell(row=i, column=12, value=it.get("updated_by_name") or "")
    widths = [16, 60, 14, 12, 14, 16, 16, 16, 22, 22, 22, 22]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i) if i <= 26 else f"A{chr(64 + i - 26)}"].width = w
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    date_str = _now_paris().strftime("%Y-%m-%d")
    filename = f"valorisation-pf-{date_str}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )




# ─────────────────────────────────────────────────────────────────────────
# Référentiel mp_laizes (admin /settings)
# ─────────────────────────────────────────────────────────────────────────


def _require_laizes_admin(request: Request) -> dict:
    """Référentiel des laizes matières — onglet « Laizes matières » de /settings.

    Le garde suit la section Logistique de Paramètres (config.ROLES_SETTINGS_
    LOGISTIQUE) qui porte cet onglet : direction, super admin, administration
    technique. Réserver l'écriture au seul super admin affichait l'écran à
    l'administration technique tout en lui refusant chaque enregistrement.
    """
    user = get_current_user(request)
    if effective_role(user) not in ROLES_SETTINGS_LOGISTIQUE:
        raise HTTPException(403, "Accès réservé à la Direction, à l'administration technique et au super admin.")
    return user


@router.get("/api/admin/mp_laizes")
def list_mp_laizes(request: Request, all: int = 0):
    # Lecture autorisée pour tous les utilisateurs ayant accès au stock
    require_stock(request)
    include_inactive = bool(all)
    with get_db() as conn:
        where = "" if include_inactive else "WHERE actif = 1"
        rows = conn.execute(
            f"SELECT id, valeur_mm, label, ordre, actif FROM mp_laizes {where} "
            "ORDER BY ordre ASC, valeur_mm ASC"
        ).fetchall()
    return [dict(r) for r in rows]


@router.post("/api/admin/mp_laizes")
async def create_mp_laize(request: Request):
    _require_laizes_admin(request)
    body = await request.json()
    try:
        valeur = float(body.get("valeur_mm") or 0)
    except (TypeError, ValueError):
        raise HTTPException(400, "Valeur (mm) invalide.") from None
    if valeur <= 0 or valeur > 5000:
        raise HTTPException(400, "Valeur (mm) hors limites (1 à 5000).")
    label = (body.get("label") or "").strip()
    if not label:
        # Auto : "333 mm"
        if abs(valeur - int(valeur)) < 1e-9:
            label = f"{int(valeur)} mm"
        else:
            label = f"{valeur:g} mm"
    try:
        ordre = int(body.get("ordre") or 0)
    except (TypeError, ValueError):
        ordre = 0
    with get_db() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO mp_laizes (valeur_mm, label, ordre, actif) VALUES (?,?,?,1)",
                (valeur, label, ordre),
            )
            conn.commit()
            row = conn.execute(
                "SELECT id, valeur_mm, label, ordre, actif FROM mp_laizes WHERE id=?",
                (cur.lastrowid,),
            ).fetchone()
        except sqlite3.IntegrityError:
            raise HTTPException(400, "Cette laize existe déjà.") from None
    return dict(row)


@router.put("/api/admin/mp_laizes/{laize_id}")
async def update_mp_laize(laize_id: int, request: Request):
    _require_laizes_admin(request)
    body = await request.json()
    sets: list[str] = []
    args: list[Any] = []
    if "valeur_mm" in body:
        try:
            v = float(body["valeur_mm"])
        except (TypeError, ValueError):
            raise HTTPException(400, "Valeur (mm) invalide.") from None
        if v <= 0 or v > 5000:
            raise HTTPException(400, "Valeur (mm) hors limites.")
        sets.append("valeur_mm=?"); args.append(v)
    if "label" in body:
        lab = (body.get("label") or "").strip()
        if not lab:
            raise HTTPException(400, "Label obligatoire.")
        sets.append("label=?"); args.append(lab)
    if "ordre" in body:
        try:
            sets.append("ordre=?"); args.append(int(body["ordre"]))
        except (TypeError, ValueError):
            pass
    if "actif" in body:
        sets.append("actif=?"); args.append(1 if body["actif"] else 0)
    if not sets:
        raise HTTPException(400, "Aucun champ à mettre à jour.")
    args.append(laize_id)
    with get_db() as conn:
        try:
            conn.execute(f"UPDATE mp_laizes SET {', '.join(sets)} WHERE id=?", args)
            conn.commit()
            row = conn.execute(
                "SELECT id, valeur_mm, label, ordre, actif FROM mp_laizes WHERE id=?",
                (laize_id,),
            ).fetchone()
        except sqlite3.IntegrityError:
            raise HTTPException(400, "Cette laize existe déjà.") from None
    if not row:
        raise HTTPException(404, "Laize introuvable.")
    return dict(row)


@router.delete("/api/admin/mp_laizes/{laize_id}")
def delete_mp_laize(laize_id: int, request: Request):
    _require_laizes_admin(request)
    with get_db() as conn:
        # Si cette laize est référencée, on refuse la suppression (on permet la désactivation)
        used_mat = conn.execute(
            "SELECT COUNT(*) AS n FROM mp_matiere_laizes WHERE laize_id=?", (laize_id,)
        ).fetchone()
        used_mvt = conn.execute(
            "SELECT COUNT(*) AS n FROM mp_mouvements WHERE laize_id=?", (laize_id,)
        ).fetchone()
        if (used_mat["n"] or 0) > 0 or (used_mvt["n"] or 0) > 0:
            raise HTTPException(
                400,
                "Laize utilisée par des matières ou mouvements — désactivez-la plutôt que de la supprimer.",
            )
        conn.execute("DELETE FROM mp_laizes WHERE id=?", (laize_id,))
        conn.commit()
    return {"ok": True}


# ─────────────────────────────────────────────────────────────────────────
# Helpers matières laizées
# ─────────────────────────────────────────────────────────────────────────


def _mp_laizes_for_matiere(conn, matiere_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT l.id, l.valeur_mm, l.label, l.ordre, l.actif,
               COALESCE(s.quantite, 0) AS quantite,
               ml.prix_eur_m2 AS laize_prix_eur_m2
        FROM mp_matiere_laizes ml
        JOIN mp_laizes l ON l.id = ml.laize_id
        LEFT JOIN mp_stock_laize s ON s.matiere_id = ml.matiere_id AND s.laize_id = ml.laize_id
        WHERE ml.matiere_id = ?
        ORDER BY l.ordre ASC, l.valeur_mm ASC
        """,
        (matiere_id,),
    ).fetchall()
    out = []
    for r in rows:
        try:
            lprix = float(r["laize_prix_eur_m2"]) if r["laize_prix_eur_m2"] is not None else None
        except (TypeError, ValueError):
            lprix = None
        out.append({
            "laize_id": r["id"],
            "valeur_mm": float(r["valeur_mm"] or 0),
            "label": r["label"],
            "actif": int(r["actif"] or 0),
            "quantite": float(r["quantite"] or 0),
            "prix_eur_m2": lprix,
        })
    return out


def _mp_is_complete(mp_row, has_laizes: bool, all_laizes_priced: bool = False) -> bool:
    """Une matière laizée est 'complète' si elle a >=1 laize + metres_lineaires_par_bobine > 0
    et soit prix_eur_m2 (matière) > 0 (mode unique), soit toutes les laizes ont un prix > 0
    (mode prix par laize)."""
    cat = (mp_row["categorie"] or "").lower()
    if cat not in _MP_CATEGORIES_LAIZEES:
        return True
    if not has_laizes:
        return False
    try:
        prix = float(mp_row["prix_eur_m2"] or 0)
        metres = float(mp_row["metres_lineaires_par_bobine"] or 0)
    except (TypeError, ValueError):
        return False
    if metres <= 0:
        return False
    keys = mp_row.keys() if hasattr(mp_row, "keys") else []
    prix_par_laize = False
    if "prix_par_laize" in keys:
        try:
            prix_par_laize = bool(int(mp_row["prix_par_laize"] or 0))
        except (TypeError, ValueError):
            prix_par_laize = False
    if prix_par_laize:
        return all_laizes_priced
    return prix > 0


@router.get("/api/stock/matieres/incompletes")
def count_matieres_incompletes(request: Request):
    require_stock(request)
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT mp.id, mp.categorie, mp.reference, mp.designation,
                   mp.prix_eur_m2, mp.metres_lineaires_par_bobine,
                   COALESCE(mp.prix_par_laize, 0) AS prix_par_laize,
                   (SELECT COUNT(*) FROM mp_matiere_laizes ml WHERE ml.matiere_id = mp.id) AS nb_laizes,
                   (SELECT COUNT(*) FROM mp_matiere_laizes ml WHERE ml.matiere_id = mp.id AND ml.prix_eur_m2 IS NOT NULL AND ml.prix_eur_m2 > 0) AS nb_laizes_priced
            FROM matieres_premieres mp
            WHERE mp.actif = 1 AND mp.categorie IN ('frontal','glassine','complexe')
            """
        ).fetchall()
        # Adhésifs : « incomplet » = kg/palette inconnu, donc impossible à saisir
        # à la palette et impossible à convertir depuis l'ancien stock en palettes.
        rows_adh = conn.execute(
            """
            SELECT mp.id, mp.categorie, mp.reference, mp.designation,
                   mp.unites_par_palette, mp.cartons_par_palette, mp.kg_par_carton
            FROM matieres_premieres mp
            WHERE mp.actif = 1 AND LOWER(TRIM(mp.categorie)) = 'adhesif'
            """
        ).fetchall()
    incomplete = []
    for r in rows:
        nb_laizes = int(r["nb_laizes"] or 0)
        nb_priced = int(r["nb_laizes_priced"] or 0)
        has_laizes = nb_laizes > 0
        all_priced = has_laizes and nb_priced == nb_laizes
        if not _mp_is_complete(r, has_laizes, all_laizes_priced=all_priced):
            incomplete.append({
                "id": r["id"],
                "categorie": r["categorie"],
                "reference": r["reference"],
                "designation": r["designation"],
            })
    for r in rows_adh:
        if not _mp_conditionnement_adhesif(r)["kg_par_palette"]:
            incomplete.append({
                "id": r["id"],
                "categorie": r["categorie"],
                "reference": r["reference"],
                "designation": r["designation"],
            })
    return {"count": len(incomplete), "items": incomplete}


@router.post("/api/stock/matieres/{matiere_id}/laizes")
async def set_matiere_laizes(matiere_id: int, request: Request):
    """Définit la liste des laizes valables pour une matière laizée + métrage + prix m²."""
    require_stock_matieres_admin(request)
    body = await request.json()
    laize_ids_raw = body.get("laize_ids") or []
    if not isinstance(laize_ids_raw, list):
        raise HTTPException(400, "laize_ids doit être une liste.")
    try:
        laize_ids = [int(x) for x in laize_ids_raw]
    except (TypeError, ValueError):
        raise HTTPException(400, "laize_ids invalides.") from None
    metres = body.get("metres_lineaires_par_bobine")
    prix = body.get("prix_eur_m2")
    try:
        metres = float(metres) if metres not in (None, "") else None
        prix = float(prix) if prix not in (None, "") else None
    except (TypeError, ValueError):
        raise HTTPException(400, "métrage ou prix invalide.") from None
    if metres is not None and metres < 0:
        raise HTTPException(400, "métrage négatif.")
    if prix is not None and prix < 0:
        raise HTTPException(400, "prix négatif.")
    # Mode prix par laize (radio) : 0 = prix unique matière, 1 = prix distinct par laize
    prix_par_laize_raw = body.get("prix_par_laize")
    prix_par_laize: Optional[int] = None
    if prix_par_laize_raw is not None:
        try:
            prix_par_laize = 1 if int(prix_par_laize_raw) else 0
        except (TypeError, ValueError):
            raise HTTPException(400, "prix_par_laize invalide.") from None
    # Prix par laize : dict {laize_id: prix_eur_m2}
    laize_prices_raw = body.get("laize_prices") or {}
    if not isinstance(laize_prices_raw, dict):
        raise HTTPException(400, "laize_prices doit être un objet.")
    laize_prices: dict[int, Optional[float]] = {}
    for k, v in laize_prices_raw.items():
        try:
            lid = int(k)
        except (TypeError, ValueError):
            raise HTTPException(400, "laize_prices: clé invalide.") from None
        if v in (None, ""):
            laize_prices[lid] = None
        else:
            try:
                fv = float(v)
            except (TypeError, ValueError):
                raise HTTPException(400, f"laize_prices[{lid}] invalide.") from None
            if fv < 0:
                raise HTTPException(400, f"laize_prices[{lid}] négatif.")
            laize_prices[lid] = fv
    with get_db() as conn:
        mat = conn.execute(
            "SELECT id, categorie FROM matieres_premieres WHERE id=?", (matiere_id,)
        ).fetchone()
        if not mat:
            raise HTTPException(404, "Matière introuvable.")
        if not _mp_is_laizee(mat["categorie"]):
            raise HTTPException(400, "Cette catégorie n'est pas laizée.")
        if laize_ids:
            placeholders = ",".join("?" * len(laize_ids))
            valid_rows = conn.execute(
                f"SELECT id FROM mp_laizes WHERE id IN ({placeholders})", laize_ids
            ).fetchall()
            valid_ids = {r["id"] for r in valid_rows}
            invalid = [lid for lid in laize_ids if lid not in valid_ids]
            if invalid:
                raise HTTPException(400, f"Laizes inconnues : {invalid}")
        # Suppression des laizes retirées (et de leur stock — protégé si quantité > 0)
        current = conn.execute(
            "SELECT laize_id FROM mp_matiere_laizes WHERE matiere_id=?", (matiere_id,)
        ).fetchall()
        current_ids = {r["laize_id"] for r in current}
        new_ids = set(laize_ids)
        removed = current_ids - new_ids
        for rid in removed:
            stock = conn.execute(
                "SELECT quantite FROM mp_stock_laize WHERE matiere_id=? AND laize_id=?",
                (matiere_id, rid),
            ).fetchone()
            if stock and float(stock["quantite"] or 0) > 0:
                raise HTTPException(
                    400,
                    "Impossible de retirer une laize avec du stock > 0.",
                )
            conn.execute(
                "DELETE FROM mp_matiere_laizes WHERE matiere_id=? AND laize_id=?",
                (matiere_id, rid),
            )
            conn.execute(
                "DELETE FROM mp_stock_laize WHERE matiere_id=? AND laize_id=?",
                (matiere_id, rid),
            )
        # Ajout des nouvelles
        added = new_ids - current_ids
        for aid in added:
            conn.execute(
                "INSERT OR IGNORE INTO mp_matiere_laizes (matiere_id, laize_id) VALUES (?, ?)",
                (matiere_id, aid),
            )
            conn.execute(
                "INSERT OR IGNORE INTO mp_stock_laize (matiere_id, laize_id, quantite) VALUES (?, ?, 0)",
                (matiere_id, aid),
            )
        # Mise à jour métrage / prix / mode prix_par_laize
        sets: list[str] = []
        args: list[Any] = []
        if metres is not None:
            sets.append("metres_lineaires_par_bobine=?"); args.append(metres)
        if prix is not None:
            sets.append("prix_eur_m2=?"); args.append(prix)
        if prix_par_laize is not None:
            sets.append("prix_par_laize=?"); args.append(prix_par_laize)
        if sets:
            args.append(matiere_id)
            conn.execute(
                f"UPDATE matieres_premieres SET {', '.join(sets)} WHERE id=?", args
            )
        # Prix par laize (n'est appliqué que sur les laizes associées à la matière)
        if laize_prices:
            active_ids = {r["laize_id"] for r in conn.execute(
                "SELECT laize_id FROM mp_matiere_laizes WHERE matiere_id=?", (matiere_id,)
            ).fetchall()}
            for lid, fv in laize_prices.items():
                if lid not in active_ids:
                    continue
                conn.execute(
                    "UPDATE mp_matiere_laizes SET prix_eur_m2=? WHERE matiere_id=? AND laize_id=?",
                    (fv, matiere_id, lid),
                )
        # Même règle : le prix saisi ici fait foi, il redescend dans les
        # déclinaisons que Coûts matières interroge.
        _mystock_prix.resync_depuis_mystock(
            conn, matiere_id, origine="MyStock — fiche matière",
        )
        conn.commit()
        laizes = _mp_laizes_for_matiere(conn, matiere_id)
    return {"ok": True, "laizes": laizes}


def _mp_fournisseurs_by_laize(conn, matiere_id: int) -> dict[int, list[dict]]:
    rows = conn.execute("""
        SELECT mlf.laize_id, f.id, f.nom, COALESCE(f.has_fsc, 1) AS has_fsc,
               f.licence, f.certificat
          FROM matiere_laize_fournisseurs mlf
          JOIN fournisseurs_fsc f ON f.id = mlf.fournisseur_id
         WHERE mlf.matiere_id = ?
         ORDER BY f.nom COLLATE NOCASE ASC
    """, (matiere_id,)).fetchall()
    out: dict[int, list[dict]] = {}
    for r in rows:
        out.setdefault(int(r["laize_id"]), []).append({
            "id": int(r["id"]),
            "nom": r["nom"],
            "has_fsc": int(r["has_fsc"] or 0),
            "licence": r["licence"],
            "certificat": r["certificat"],
        })
    return out


# (route GET /api/stock/fournisseurs fusionnée dans list_fournisseurs_stock
#  plus haut — doublon supprimé, la première déclaration masquait celle-ci.)


@router.put("/api/stock/matieres/{matiere_id}/laizes/{laize_id}/fournisseurs")
async def set_matiere_laize_fournisseurs(matiere_id: int, laize_id: int, request: Request):
    """Sync des fournisseurs lies a une (matiere, laize)."""
    require_stock_matieres_admin(request)
    body = await request.json()
    ids_raw = body.get("fournisseur_ids") or []
    if not isinstance(ids_raw, list):
        raise HTTPException(400, "fournisseur_ids doit etre une liste")
    try:
        ids = sorted({int(x) for x in ids_raw})
    except (TypeError, ValueError):
        raise HTTPException(400, "fournisseur_ids invalide") from None
    with get_db() as conn:
        link = conn.execute(
            "SELECT 1 FROM mp_matiere_laizes WHERE matiere_id=? AND laize_id=?",
            (matiere_id, laize_id),
        ).fetchone()
        if not link:
            raise HTTPException(404, "Cette laize n'est pas associee a la matiere.")
        if ids:
            placeholders = ",".join("?" * len(ids))
            valid = {r["id"] for r in conn.execute(
                f"SELECT id FROM fournisseurs_fsc WHERE id IN ({placeholders})", ids
            ).fetchall()}
            invalid = [i for i in ids if i not in valid]
            if invalid:
                raise HTTPException(400, f"Fournisseurs inconnus : {invalid}")
        conn.execute(
            "DELETE FROM matiere_laize_fournisseurs WHERE matiere_id=? AND laize_id=?",
            (matiere_id, laize_id),
        )
        for fid in ids:
            conn.execute(
                "INSERT INTO matiere_laize_fournisseurs (matiere_id, laize_id, fournisseur_id) VALUES (?, ?, ?)",
                (matiere_id, laize_id, fid),
            )
        conn.commit()
        fournisseurs_by_laize = _mp_fournisseurs_by_laize(conn, matiere_id)
    return {"ok": True, "fournisseurs": fournisseurs_by_laize.get(laize_id, [])}


@router.get("/api/stock/matieres/{matiere_id}/laizes")
def get_matiere_laizes(matiere_id: int, request: Request):
    require_stock(request)
    with get_db() as conn:
        mat = conn.execute(
            """SELECT id, categorie, reference, designation,
                      COALESCE(prix_eur_m2, 0) AS prix_eur_m2,
                      COALESCE(prix_par_laize, 0) AS prix_par_laize,
                      COALESCE(metres_lineaires_par_bobine, 0) AS metres_lineaires_par_bobine
               FROM matieres_premieres WHERE id=?""",
            (matiere_id,),
        ).fetchone()
        if not mat:
            raise HTTPException(404, "Matière introuvable.")
        laizes = _mp_laizes_for_matiere(conn, matiere_id)
        fourn = _mp_fournisseurs_by_laize(conn, matiere_id)
    for l in laizes:
        lid = l.get("laize_id")
        if lid is not None:
            l["fournisseurs"] = fourn.get(int(lid), [])
    return {
        "matiere_id": mat["id"],
        "categorie": mat["categorie"],
        "reference": mat["reference"],
        "designation": mat["designation"],
        "prix_eur_m2": float(mat["prix_eur_m2"] or 0),
        "prix_par_laize": bool(int(mat["prix_par_laize"] or 0)) if "prix_par_laize" in mat.keys() else False,
        "metres_lineaires_par_bobine": float(mat["metres_lineaires_par_bobine"] or 0),
        "laizes": laizes,
    }


# ═══════════════════════════════════════════════════════════════════════════
# Référentiel matière pour les documents de production (OF, fiche technique)
# ═══════════════════════════════════════════════════════════════════════════
#
# Un OF ne se saisit pas dans MyStock, mais il désigne des matières : un
# carton, un mandrin, une palette, un adhésif, un support. Jusqu'ici ces
# valeurs étaient tapées en texte libre et rapprochées après coup par
# `mp_fiche_mapping` — une frappe près, et le besoin matière sort faux sans
# que rien ne le signale.
#
# Ces deux routes permettent de choisir la référence AU MOMENT de la saisie,
# et d'en créer une quand elle manque. Sans la seconde, la première ne servirait
# à rien : une ADV bloquée devant une liste sans son carton retape du texte
# libre, et on revient au point de départ.

# Les familles de `mp_fiche_mapping` et les catégories MyStock qu'elles
# recouvrent. « support » en couvre deux : un complexe est un frontal collé.
_FAMILLES_DOCUMENT = {
    "support":  ("frontal", "complexe"),
    "glassine": ("glassine",),
    "adhesif":  ("adhesif",),
    "carton":   ("carton",),
    "mandrin":  ("mandrin",),
    "palette":  ("palette",),
}


def require_document_matieres(request: Request) -> dict:
    """Choisir et créer une référence depuis un OF ou une fiche technique.

    Le périmètre est celui de `_STOCK_MATIERES_ADMIN_ROLES`, identique à celui
    qui autorise la saisie d'un OF — mais SANS exiger l'accès à l'application
    MyStock : on désigne une matière depuis un document de production, on ne
    consulte pas le stock.
    """
    user = get_current_user(request)
    if (user.get("role") or "") not in _STOCK_MATIERES_ADMIN_ROLES:
        raise HTTPException(403, "Accès réservé à la Direction et Administration")
    return user


@router.get("/api/stock/matieres/referentiel")
def referentiel_matieres(request: Request):
    """Les références d'une famille, pour le sélecteur d'un OF ou d'une fiche.

    `famille` : support | glassine | adhesif | carton | mandrin | palette.
    `q` filtre sur la référence, la désignation et la sous-catégorie.
    """
    require_document_matieres(request)
    famille = (request.query_params.get("famille") or "").strip().lower()
    q = (request.query_params.get("q") or "").strip()
    if famille not in _FAMILLES_DOCUMENT:
        raise HTTPException(
            400, "Famille inconnue (attendu : %s)" % "|".join(sorted(_FAMILLES_DOCUMENT))
        )
    categories = _FAMILLES_DOCUMENT[famille]
    params: list = list(categories)
    sql = (
        "SELECT id, categorie, reference, designation, sous_categorie, "
        "       COALESCE(brouillon, 0) AS brouillon "
        "  FROM matieres_premieres "
        " WHERE COALESCE(actif, 1) = 1 AND categorie IN (%s)"
        % ",".join("?" * len(categories))
    )
    # Chaque mot doit se trouver quelque part : « 2028Y permanent » retrouve
    # « 2028Y · Adhésif thermofusible permanent ».
    for mot in [m for m in q.replace("%", "").split() if any(c.isalnum() for c in m)][:6]:
        like = "%" + mot + "%"
        sql += (" AND (reference LIKE ? OR designation LIKE ?"
                "      OR COALESCE(sous_categorie,'') LIKE ?)")
        params += [like, like, like]
    # Les brouillons en dernier : ce sont des références incomplètes, elles ne
    # doivent pas se présenter avant celles que MyStock a validées.
    sql += " ORDER BY COALESCE(brouillon,0), COALESCE(sous_categorie,''), designation LIMIT 300"
    with get_db() as conn:
        rows = [dict(r) for r in conn.execute(sql, params)]
    return {"famille": famille, "categories": list(categories),
            "total": len(rows), "references": rows}


@router.post("/api/stock/matieres/brouillon")
async def creer_matiere_brouillon(request: Request):
    """Crée une référence matière manquante, en brouillon, depuis un document.

    Body : { famille, reference, designation, sous_categorie? }

    Volontairement pauvre : ni prix, ni laize, ni seuil. L'ADV qui saisit un OF
    n'a pas ces informations et ne doit pas être tentée de les inventer — un
    prix faux est pire qu'un prix absent, il se propage dans la valorisation
    sans jamais lever d'alerte. `brouillon = 1` fait remonter la référence dans
    « matières à compléter » de MyStock jusqu'à ce qu'elle soit renseignée.
    """
    user = require_document_matieres(request)
    body = await request.json()
    famille = (body.get("famille") or "").strip().lower()
    reference = (body.get("reference") or "").strip()
    designation = (body.get("designation") or "").strip()
    sous_categorie = (body.get("sous_categorie") or "").strip() or None

    if famille not in _FAMILLES_DOCUMENT:
        raise HTTPException(400, "Famille inconnue.")
    if not designation:
        raise HTTPException(400, "Désignation obligatoire.")
    # La référence sert de clé dans MyStock. À défaut, la désignation en tient
    # lieu : mieux vaut une référence lisible qu'un code inventé au hasard.
    reference = reference or designation
    # Une famille en couvre parfois deux catégories ; la première est celle du
    # cas courant (« frontal » plutôt que « complexe »).
    categorie = _FAMILLES_DOCUMENT[famille][0]

    maintenant = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    qui = (user.get("nom") or user.get("email") or "").strip() or None
    with get_db() as conn:
        double = conn.execute(
            "SELECT id, designation FROM matieres_premieres "
            " WHERE categorie = ? AND LOWER(TRIM(reference)) = LOWER(TRIM(?))",
            (categorie, reference),
        ).fetchone()
        if double:
            # On ne crée pas un homonyme : on rend celle qui existe, l'écran la
            # sélectionne, et l'ADV voit tout de suite que sa matière était là.
            return {"ok": True, "id": double["id"], "existait": True,
                    "designation": double["designation"]}
        cur = conn.execute(
            "INSERT INTO matieres_premieres "
            "  (categorie, reference, designation, sous_categorie, actif, "
            "   seuil_alerte, brouillon, brouillon_par, brouillon_le) "
            "VALUES (?, ?, ?, ?, 1, 0, 1, ?, ?)",
            (categorie, reference, designation, sous_categorie, qui, maintenant),
        )
        matiere_id = cur.lastrowid
        conn.execute("INSERT INTO mp_stock (matiere_id, quantite) VALUES (?, 0)",
                     (matiere_id,))
        conn.commit()

    log_action(
        user=user, action="CREATE", module="stock",
        objet="Matière (brouillon) %s · %s" % (categorie, designation),
        detail={"famille": famille, "reference": reference,
                "origine": "document de production"},
        request=request,
    )
    return {"ok": True, "id": matiere_id, "existait": False,
            "designation": designation, "brouillon": True}


# ═════════════════════════════════════════════════════════════════════════
# Réceptions RVGI — la file d'intégration
#
# Les entrées de matière ne se saisissent plus : elles viennent des réceptions
# enregistrées dans l'ERP. Ce qui reste à faire côté MySifa, c'est dire à quelle
# référence correspond l'article RVGI, une fois par article — le reste est
# calculé.
#
# Toute la logique vit dans `app/services/reception_rvgi.py` : le périmètre, le
# rapprochement, les conversions, les deux régimes. Ces endpoints ne font que
# tenir la transaction et l'audit.
#
# L'écriture du stock passe par `appliquer_mouvement_mp`, le chemin canonique de
# MyStock. Le service ne l'importe pas — il la reçoit — pour que ce module reste
# lisible sans FastAPI et que le stock n'ait jamais deux façons de bouger.
# ═════════════════════════════════════════════════════════════════════════


@router.get("/api/stock/reception-rvgi")
def reception_rvgi_file(request: Request, limite: int = 300):
    """Ce que l'ERP a reçu et que MyStock n'a pas encore intégré."""
    require_stock(request)
    from app.services import erp_mirror as _miroir
    from app.services import reception_rvgi as _rr

    if not _miroir.miroir_present():
        return {"depuis": None, "lignes": [], "total": 0,
                "message": "Le miroir de l'ERP n'a pas encore été construit."}
    limite = max(1, min(int(limite or 300), 1000))
    try:
        with get_db() as conn, _miroir.get_erp_db() as erp:
            res = _rr.lignes_a_integrer(conn, erp, limite=limite)
            # BL et facture se joignent dès la validation de la réception ; ils
            # suivent la ligne (lif_id) dans l'historique une fois intégrée.
            lignes = res.get("lignes") or []
            par_lif = _documents_par(conn, "lif_id", [l["lif_id"] for l in lignes if l.get("lif_id")])
            for l in lignes:
                l["documents"] = par_lif.get(l.get("lif_id"), [])
            # Entrées en stock que personne n'a encore relues : elles restent
            # dans la file tant qu'elles ne sont pas validées.
            a_valider = _rr.historique(conn, erp, limite=1000, validees=False)
            _joindre_documents(conn, a_valider)
            res["a_valider"] = a_valider
    except FileNotFoundError as e:
        raise HTTPException(503, str(e)) from None
    res["familles"] = {str(t): v[0] for t, v in _rr.PERIMETRE.items()}
    return res


@router.get("/api/stock/reception-rvgi/historique")
def reception_rvgi_historique(request: Request, limite: int = 300):
    """Les réceptions RVGI entrées en stock ET validées : saisie ERP, entrée
    MySifa, validation. Celles qui attendent une validation sont dans la file."""
    require_stock(request)
    from app.services import erp_mirror as _miroir
    from app.services import reception_rvgi as _rr

    limite = max(1, min(int(limite or 300), 2000))
    with get_db() as conn:
        if _miroir.miroir_present():
            try:
                with _miroir.get_erp_db() as erp:
                    lignes = _rr.historique(conn, erp, limite=limite, validees=True)
            except FileNotFoundError:
                lignes = _rr.historique(conn, None, limite=limite, validees=True)
        else:
            lignes = _rr.historique(conn, None, limite=limite, validees=True)
        _joindre_documents(conn, lignes)
    return {"lignes": lignes, "total": len(lignes)}


def _joindre_documents(conn, lignes):
    """Pièces fournisseur d'une réception entrée : celles de la ligne ERP, et
    celles déposées sur la réception scannée qui en est issue."""
    par_lif = _documents_par(conn, "lif_id", [l["lif_id"] for l in lignes])
    par_rec = _documents_par(conn, "reception_id",
                             [l["reception_id"] for l in lignes if l.get("reception_id")])
    for l in lignes:
        l["documents"] = par_lif.get(l["lif_id"], []) + par_rec.get(l.get("reception_id"), [])


@router.put("/api/stock/reception-rvgi/mise-en-service")
async def reception_rvgi_mise_en_service(request: Request):
    """La date à partir de laquelle les réceptions entrent en stock.

    Body : { date: 'AAAA-MM-JJ' } — une date vide arrête l'intégration.
    Aucune reprise rétroactive n'est prévue : reculer cette date ferait entrer
    d'un coup un historique que le stock actuel contient déjà.
    """
    user = require_stock_matieres_admin(request)
    from app.services import reception_rvgi as _rr

    body = await request.json()
    valeur = str((body or {}).get("date") or "").strip()[:10]
    if valeur and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", valeur):
        raise HTTPException(400, "Date attendue au format AAAA-MM-JJ.")
    with get_db() as conn:
        avant = _rr.date_de_mise_en_service(conn)
        conn.execute(
            "INSERT INTO stock_config (cle, valeur, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur, "
            "updated_at=excluded.updated_at",
            (_rr.CLE_DEPUIS, valeur, datetime.now().isoformat(timespec="seconds")))
        conn.commit()
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet="reception_rvgi:mise_en_service",
               detail=f"{avant or 'aucune'} → {valeur or 'aucune'}")
    return {"date": valeur or None}


@router.post("/api/stock/reception-rvgi/apparier")
async def reception_rvgi_apparier(request: Request):
    """Lie un article RVGI à une référence MySifa.

    Body : { code1, code2, type_code, matiere_id, libelle_technique? }.
    `matiere_id` vide délie. `libelle_technique` nomme la variante fournisseur
    créée pour l'article quand la matière n'en a pas encore.
    """
    user = require_stock_matieres_admin(request)
    from app.services import reception_rvgi as _rr

    body = await request.json() or {}
    with get_db() as conn:
        try:
            res = _rr.apparier(
                conn, body.get("code1"), body.get("code2"), body.get("type_code"),
                body.get("matiere_id"),
                auteur=(user.get("nom") or user.get("email")),
                origine="manuel",
                libelle_technique=(body.get("libelle_technique") or None))
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet="reception_rvgi:appariement:%s/%s/%s" % (
                   res["code1"], res["code2"], res["type_code"]),
               detail="matière %s" % (res["matiere_id"] or "déliée"))
    return res


@router.post("/api/stock/reception-rvgi/integrer")
async def reception_rvgi_integrer(request: Request):
    """Fait entrer une ou plusieurs lignes de réception dans le stock.

    Body : { lif_ids: [...] }. Les lignes sont relues côté serveur : le client
    envoie des identifiants, jamais des quantités — sinon une page restée
    ouverte pendant une synchro écrirait des chiffres périmés.

    Une ligne qui échoue n'annule pas les autres : elle est rendue avec son
    motif. Refuser le lot entier pour une référence non appariée obligerait à
    tout rejouer.
    """
    user = require_stock(request)
    from app.services import erp_mirror as _miroir
    from app.services import reception_rvgi as _rr

    body = await request.json() or {}
    voulus = body.get("lif_ids") or []
    if not isinstance(voulus, list) or not voulus:
        raise HTTPException(400, "Aucune ligne à intégrer.")
    try:
        voulus = {int(x) for x in voulus}
    except (TypeError, ValueError):
        raise HTTPException(400, "Identifiants de ligne invalides.") from None

    faits, refuses = [], []
    try:
        with get_db() as conn, _miroir.get_erp_db() as erp:
            file = _rr.lignes_a_integrer(conn, erp, limite=2000)
            par_id = {l["lif_id"]: l for l in file["lignes"]}
            for lif_id in sorted(voulus):
                ligne = par_id.get(lif_id)
                if ligne is None:
                    refuses.append({"lif_id": lif_id,
                                    "motif": "Ligne absente de la file — déjà intégrée ?"})
                    continue
                try:
                    faits.append(_rr.integrer(conn, ligne, user, appliquer_mouvement_mp))
                except (ValueError, HTTPException) as e:
                    refuses.append({"lif_id": lif_id,
                                    "motif": getattr(e, "detail", None) or str(e)})
            conn.commit()
    except FileNotFoundError as e:
        raise HTTPException(503, str(e)) from None

    if faits:
        log_action(user=user, request=request, module="stock", action="CREATE",
                   objet="reception_rvgi:integration",
                   detail="%d ligne(s) intégrée(s), %d refusée(s)" % (len(faits), len(refuses)))
    return {"integrees": faits, "refusees": refuses}


@router.post("/api/stock/reception-rvgi/{lif_id}/valider")
async def reception_rvgi_valider(lif_id: int, request: Request):
    """Valide (ou dévalide) une réception RVGI entrée en stock.

    Body : { valide: true|false }. Le stock ne bouge pas : la validation dit
    qui a relu la ligne. La synchro fait entrer seule ; personne ne valide à
    sa place.
    """
    user = require_stock_write(request)
    from app.services import reception_rvgi as _rr

    body = await request.json() or {}
    valide = bool(body.get("valide", True))
    with get_db() as conn:
        try:
            res = _rr.valider(conn, lif_id, user, valide=valide)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    log_action(user=user, request=request, module="stock", action="UPDATE",
               objet="reception_rvgi:%s" % lif_id,
               detail="réception validée" if valide else "validation retirée")
    return res


@router.post("/api/stock/reception-rvgi/{lif_id}/annuler")
def reception_rvgi_annuler(lif_id: int, request: Request):
    """Défait l'entrée en stock d'une réception RVGI validée par erreur.

    Le stock est repris par une sortie liée à l'entrée, la ligne revient dans
    la file « Depuis l'ERP » et n'en ressort plus qu'à la main.
    """
    user = require_stock(request)
    from app.services import reception_rvgi as _rr

    with get_db() as conn:
        try:
            res = _rr.annuler(conn, lif_id, user, appliquer_mouvement_mp)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    log_action(user=user, request=request, module="stock", action="DELETE",
               objet="reception_rvgi:%s" % lif_id,
               detail="entrée annulée : %g %s sur matière %s" % (
                   res["quantite"], res.get("unite") or "", res.get("matiere_id")))
    return res
