"""
MyStock — Besoins matières
==========================

Calcule les besoins en matières premières à partir des dossiers de production
au planning (statut 'attente' ou 'en_cours'). S'appuie sur :

- `planning_entries` : les dossiers, avec dates prévues (planned_start/end,
  date_livraison) et lien vers `of_imports` (qte_etiquettes à produire).
- `fiches_techniques` : jointes via `ref_produit_norm` avec tie-breaker
  machine — même logique que `app/routers/planning.py` (l. 3238+).
- `mp_fiche_mapping` (v215) : table de correspondance éditable entre les
  champs texte des fiches (support, glassine, adhesif, mandrin_dia, cartons,
  palette_type) et les références de `matieres_premieres`.

Unités de besoin (révision « unités métier ») :
- matières en bobine (frontal / complexe via `support`, et `glassine`) → mètres
  linéaires (ml) : c'est le métrage de l'OF qui traverse la machine, identique
  pour toutes les bobines d'un même dossier.
- adhésif → kilos : surface enduite × grammage.
- mandrins / cartons / palettes → unités (inchangé).

Formules :
- métrage (ml)  : of_imports.metrage — la quantité d'étiquettes à produire est
                  portée par l'OF, donc le métrage aussi. Repli géométrique
                  quand l'OF n'est pas importé :
                  qte_etiquettes / mod_nb_front * mod_longueur / 1000
- support  (ml) : métrage
- glassine (ml) : métrage
- adhésif  (kg) : grammage(g/m²) * métrage(m) * laize(mm)/1000 / 1000
                  grammage = matieres_premieres.weight_gsm (saisi sur la fiche
                  matière), repli fiches_techniques.qte_au_mille
                  laize    = of_imports.laize, repli fiche technique
Postes sans matière première (repiquage) : frontal, glassine et adhésif ne
sont pas comptés — la matière a été consommée en amont. Mandrins, cartons et
palettes restent calculés : le conditionnement, lui, est bien consommé.

- mandrins (u)  : of_imports.nb_mandrins, sinon of_imports.qte_bobines,
                  sinon qte_etiquettes / nb_etiq_bobin (champ de la fiche, ou
                  nombre relu dans la phrase de conditionnement)
- cartons  (u)  : mandrins / nb_bobines_carton
- palettes (u)  : cartons / (palette_nb_cartons_sol * palette_nb_cartons_hauteur)

Chaque besoin transporte sa trace de calcul (`variables`) : la liste ordonnée
des entrées utilisées, avec leur origine (OF, fiche technique, matière) — c'est
ce que consomme le modal d'explication côté MyStock.

Fenêtre 7j / 15j : today + N comme borne. Pour un dossier à cheval sur la
borne (planned_start < borne < planned_end), on applique une règle de trois
sur la durée qui tombe dans la fenêtre.

Accès : rôles _STOCK_MATIERES_ADMIN_ROLES (voir stock.py).
"""
import logging
import math
import re
import sqlite3
import statistics
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

from app.core.database import get_db
from config import PROD_VITESSE_MAX_M_MIN
from app.services.carnet_snapshot import (
    agreger as agreger_carnet, capturer as capturer_carnet, capturer_si_besoin,
    couverture as couverture_carnet, laize_mm as _laize_mm,
)
from app.services.coherence_fiche import (
    alerte_courte, controler as controler_fiche, nb_fronts,
)
from app.services.date_livraison import parse_date_livraison
from app.services.documents_verite import historique_document
from app.routers.stock import (
    require_stock_matieres_admin,
    require_stock_write,
    stock_config_float,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["besoins-matieres"])

_KINDS = ("support", "glassine", "adhesif", "mandrin", "carton", "palette")

# Unité de besoin par kind. Les bobines se comptent en mètres linéaires,
# l'adhésif au kilo, le reste à l'unité.
_KIND_UNITE = {
    "support": "ml",
    "glassine": "ml",
    "adhesif": "kg",
    "mandrin": "u",
    "carton": "u",
    "palette": "u",
}

# Kinds dont le stock est tenu en bobines et doit être converti en ml pour être
# comparable au besoin (via matieres_premieres.metres_lineaires_par_bobine).
_KINDS_BOBINE = frozenset({"support", "glassine"})

# ── Utilitaires ─────────────────────────────────────────────────────────

def _f(v) -> Optional[float]:
    """Cast robuste en float positif (None si vide/invalide/≤0)."""
    if v is None or v == "":
        return None
    try:
        f = float(v)
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


def _parse_iso(s) -> Optional[date]:
    """Date d'un champ du planning, ISO ou saisie à la main.

    `date_livraison` est un champ TEXTE et le reste : c'est l'atelier qui
    l'écrit. « 07/04/2026 » et « A livrer le 03/04 » tombaient ici en None, et
    `_ratio_dans_fenetre` les comptait alors à 100 % dans TOUTES les fenêtres,
    « à 7 jours » comprise — soit 11 % des dossiers surévaluant le besoin
    court terme, sans que rien ne le signale.
    """
    return parse_date_livraison(s)


def _ratio_dans_fenetre(pe: dict, today: date, borne: date) -> float:
    """Ratio du dossier tombant dans la fenêtre [today, borne].

    Règles :
    - Dossier sans dates → ratio 1 (n'est pas encore parvenu, on compte tout).
    - Dossier en retard (fin < today) → ratio 1 (besoin immédiat).
    - Dossier entièrement avant la borne → ratio 1.
    - Dossier entièrement après la borne (start > borne) → ratio 0.
    - Dossier à cheval → proportion des jours dans la fenêtre / durée totale.
    """
    ps = _parse_iso(pe.get("planned_start"))
    pe_end = _parse_iso(pe.get("planned_end"))
    dl = _parse_iso(pe.get("date_livraison"))
    # Fallback : sans planned_end, on prend date_livraison
    if not pe_end:
        pe_end = dl
    if not ps and not pe_end:
        return 1.0  # aucune info temporelle → dossier ouvert, tout compte
    if not ps:
        # Fin connue mais pas de début : on suppose durée d'un jour
        ps = pe_end
    if not pe_end:
        pe_end = ps
    if pe_end < ps:
        pe_end = ps
    # Dossier en retard : besoin immédiat
    if pe_end < today:
        return 1.0
    # Entièrement dans la fenêtre
    if pe_end <= borne:
        return 1.0
    # Entièrement après la borne
    if ps > borne:
        return 0.0
    # À cheval : proportion
    total = (pe_end - ps).days + 1
    debut_effectif = max(ps, today)
    fin_effective = min(pe_end, borne)
    dans = (fin_effective - debut_effectif).days + 1
    return max(0.0, min(1.0, dans / total)) if total > 0 else 1.0


# ── Requête source : dossiers du planning + fiches techniques ──────────

# NOTE : l'ancienne version faisait le tie-breaker machine dans une sous-requête
# corrélée du ON (LEFT JOIN fiches_techniques ft ON ft.id = (SELECT ...)).
# SQLite refuse la référence à une colonne d'un CTE ou d'une autre table du
# FROM externe depuis cette sous-requête ("no such column: pe_ext.machine_nom"
# / "no such column: m.nom") → 500 systématique sur les 3 endpoints GET.
# On fait désormais le match fiche technique en Python : même logique que
# planning.py (l. 3261+), mais multi-machines en un seul passage.

_SQL_PE = """
    SELECT pe.id, pe.machine_id, pe.reference, pe.client, pe.description,
           pe.ref_produit, pe.ref_produit_norm, pe.numero_of, pe.statut,
           pe.planned_start, pe.planned_end, pe.date_livraison, pe.duree_heures,
           pe.position, pe.of_import_id,
           -- L'état du déstockage manquait à cette requête : `pe.get(...)`
           -- rendait donc toujours None, et l'aperçu annonçait « todo » sur
           -- un dossier déjà sorti du stock.
           pe.destockage, pe.destockage_at, pe.destockage_reserve,
           pe.destockage_par, pe.destockage_relu_par, pe.destockage_relu_at,
           m.nom AS machine_nom,
           COALESCE(m.sans_matiere_premiere, 0) AS poste_sans_matiere,
           oi.qte_etiquettes AS qte_etiquettes,
           oi.qte_bobines    AS qte_bobines,
           oi.metrage        AS of_metrage,
           oi.laize          AS of_laize,
           -- L'OF chiffre souvent lui-meme le conditionnement : ces valeurs
           -- priment sur toute reconstitution a partir de la fiche technique.
           oi.nb_mandrins    AS of_nb_mandrins,
           oi.mandrin_longueur AS of_mandrin_longueur,
           oi.nb_cartons     AS of_nb_cartons,
           oi.conditionnement AS of_conditionnement,
           COALESCE(oi.valide, 0) AS of_valide,
           oi.valide_par          AS of_valide_par,
           oi.valide_at           AS of_valide_at,
           -- Pourquoi la validation est tombée. Une pastille qui repasse au
           -- rouge sans dire pourquoi sera recochée sans être relue.
           oi.invalide_at         AS of_invalide_at,
           oi.matiere_ref_id  AS of_support_ref_id,
           oi.glassine_ref_id AS of_glassine_ref_id,
           oi.adhesif_ref_id  AS of_adhesif_ref_id,
           oi.mandrin_ref_id  AS of_mandrin_ref_id,
           oi.carton_ref_id   AS of_carton_ref_id,
           oi.palette_ref_id  AS of_palette_ref_id,
           oi.invalide_motif      AS of_invalide_motif
    FROM planning_entries pe
    LEFT JOIN machines m ON m.id = pe.machine_id
    LEFT JOIN of_imports oi ON oi.id = pe.of_import_id
    WHERE pe.statut IN ('attente', 'en_cours')
    ORDER BY COALESCE(pe.planned_start, pe.date_livraison, '9999'), pe.position
"""

_SQL_FT = """
    SELECT id, reference, ref_produit_norm, machine,
           -- À rang égal, la fiche la plus récente l'emporte (fiche_choix).
           date_modif, date_import,
           COALESCE(valide, 0) AS valide, valide_par, valide_at,
           invalide_at, invalide_motif,
           support, glassine, adhesif, qte_au_mille, eti_laize, eti_longueur,
           mod_laize, mod_longueur, mod_nb_front, laize, laize_optimale,
           -- Le vrai nombre de fronts vit dans l'outil de découpe :
           -- `mod_nb_front` vaut 1 sur 878 fiches sur 909 (constat du
           -- 7 août 2026), `outil1_nb_front` est confirmé par la géométrie
           -- sur 868. Cf. app/services/coherence_fiche.py.
           outil1_nb_front,
           mandrin_dia, nb_etiq_bobin, nb_bobines_carton, cartons,
           conditionnement,
           palette_type, palette_nb_cartons_sol, palette_nb_cartons_hauteur,
           -- Les références MyStock choisies sur la fiche : c'est l'id qui fait
           -- foi, le texte n'en est que la copie (of_import._appliquer_references).
           support_ref_id, glassine_ref_id, adhesif_ref_id,
           mandrin_ref_id, carton_ref_id, palette_ref_id
    FROM fiches_techniques
"""

_FT_FIELDS = (
    "support", "glassine", "adhesif", "qte_au_mille", "eti_laize", "eti_longueur",
    "valide", "valide_par", "valide_at", "invalide_at", "invalide_motif",
    "mod_laize", "mod_longueur", "mod_nb_front", "outil1_nb_front",
    "laize", "laize_optimale",
    "mandrin_dia", "nb_etiq_bobin", "nb_bobines_carton", "cartons",
    "conditionnement",
    "palette_type", "palette_nb_cartons_sol", "palette_nb_cartons_hauteur",
    "support_ref_id", "glassine_ref_id", "adhesif_ref_id",
    "mandrin_ref_id", "carton_ref_id", "palette_ref_id",
)


def _ft_key(norm, ref) -> str:
    """Clé de rapprochement fiche↔dossier : ref_produit_norm si présent,
    sinon la référence textuelle en minuscules — même COALESCE que le SQL
    d'origine et que planning.py."""
    n = (norm or "").strip()
    if n:
        return n
    return (ref or "").strip().lower()


# Même requête que _SQL_PE, mais sur un dossier précis quel que soit son statut :
# on déstocke une production terminée, donc hors du périmètre de la vue Besoins.
_SQL_PE_UN = _SQL_PE.replace(
    "WHERE pe.statut IN ('attente', 'en_cours')", "WHERE pe.id = ?"
).replace("ORDER BY COALESCE(pe.planned_start, pe.date_livraison, '9999'), pe.position", "")


def _load_dossiers(conn, sql: Optional[str] = None, params: tuple = (),
                   filtre=None) -> list:
    """Dossiers du planning (attente/en_cours) + fiche technique associée.

    Tie-breaker machine identique à planning.py : fiche dont `machine`
    correspond à la machine du dossier > fiche sans machine > autre, puis
    id croissant. Chaque dossier reçoit les champs ft_* (None si aucune fiche).

    `filtre` est appliqué aux lignes brutes, AVANT le rapprochement de fiche.
    Il ne sert que là où l'appelant sait déjà écarter la majorité des lignes
    sur un critère que SQL ne sait pas exprimer — le format des dates d'Access,
    typiquement. Le rapprochement est le poste coûteux : le faire pour des
    lignes qu'on jette ensuite double le coût de l'écran pour rien.
    """
    pes = [dict(r) for r in conn.execute(sql or _SQL_PE, params).fetchall()]
    if filtre is not None:
        pes = [pe for pe in pes if filtre(pe)]
    if not pes:
        return []
    return attacher_fiches(conn, pes)


from app.services.fiche_choix import meilleure_fiche  # noqa: E402


def attacher_fiches(conn, pes: list) -> list:
    """Rapproche une fiche technique de chaque dossier et pose les champs ft_*.

    Extrait de `_load_dossiers` pour que d'autres ecrans que Besoins matieres
    (la Tracabilite, qui affiche le metrage du dossier) puissent calculer sur
    la meme fiche que lui. Deux rapprochements ecrits deux fois divergent le
    jour ou l'un des deux est corrige.

    Les dossiers sont modifies sur place et retournes.
    """
    if not pes:
        return pes
    fts = [dict(r) for r in conn.execute(_SQL_FT).fetchall()]

    by_key: dict = {}
    by_id: dict = {}
    for ft in fts:
        by_key.setdefault(_ft_key(ft.get("ref_produit_norm"), ft.get("reference")), []).append(ft)
        by_id[ft["id"]] = ft

    # Fiche choisie à la main dans le Planning (planning_fiche_choisie) : lue
    # ici plutôt que dans _SQL_PE, pour que tout appelant (Traçabilité, bases
    # de test au schéma réduit) calcule sur la même fiche sans changer sa
    # requête.
    manquants = [pe["id"] for pe in pes if "fiche_technique_id" not in pe and pe.get("id")]
    if manquants:
        forcees: dict = {}
        try:
            for i in range(0, len(manquants), 500):
                lot = manquants[i:i + 500]
                for r in conn.execute(
                        "SELECT id, fiche_technique_id FROM planning_entries WHERE id IN (%s)"
                        % ",".join("?" * len(lot)), lot):
                    forcees[r["id"]] = r["fiche_technique_id"]
        except Exception:
            forcees = {}
        for pe in pes:
            if "fiche_technique_id" not in pe:
                pe["fiche_technique_id"] = forcees.get(pe.get("id"))

    for pe in pes:
        forcee = by_id.get(pe.get("fiche_technique_id"))
        if forcee:
            pe["ft_id"] = forcee["id"]
            for f in _FT_FIELDS:
                pe[f"ft_{f}"] = forcee.get(f)
            continue
        cands = by_key.get(_ft_key(pe.get("ref_produit_norm"), pe.get("ref_produit"))) or []
        # Départage par machine SANS accent (« Cohésio 2 » = « COHESIO 2 »),
        # puis par laize de l'OF : cf. app/services/fiche_choix.py. L'ancien
        # `.lower()` ne reconnaissait jamais la machine du planning et
        # retombait sur la fiche de plus petite id — souvent celle de l'autre
        # Cohésio, avec un autre nombre de fronts.
        best = meilleure_fiche(cands, pe.get("machine_nom"), pe.get("of_laize"))
        pe["ft_id"] = best["id"] if best else None
        for f in _FT_FIELDS:
            pe[f"ft_{f}"] = best.get(f) if best else None
    return pes


def _load_mapping(conn) -> dict:
    """Retourne dict {(kind, source_value_lower): {matiere_id, reference, designation, unite_stock}}."""
    rows = conn.execute("""
        SELECT m.kind, m.source_value, m.matiere_id,
               mp.reference, mp.designation, mp.categorie,
               mp.metres_lineaires_par_bobine, mp.weight_gsm, mp.weight_per_m2,
               mp.longueur_tube_mm, mp.unites_par_palette
        FROM mp_fiche_mapping m
        JOIN matieres_premieres mp ON mp.id = m.matiere_id
        -- Une matière désactivée (doublon fusionné) ne se déstocke plus : le
        -- document sort « non associé », visible, au lieu de faire tomber en
        -- négatif une fiche à zéro pendant que la vraie ne bouge pas.
        WHERE COALESCE(mp.actif, 1) = 1
    """).fetchall()
    out = {}
    for r in rows:
        keys = r.keys()
        out[(r["kind"], (r["source_value"] or "").strip().lower())] = {
            "matiere_id": r["matiere_id"],
            "reference": r["reference"],
            "designation": r["designation"],
            "categorie": r["categorie"],
            "metres_lineaires_par_bobine": (
                r["metres_lineaires_par_bobine"]
                if "metres_lineaires_par_bobine" in keys else None
            ),
            "weight_gsm": r["weight_gsm"] if "weight_gsm" in keys else None,
            "weight_per_m2": r["weight_per_m2"] if "weight_per_m2" in keys else None,
            # Mandrins : longueur du tube acheté et nombre de tubes par palette.
            # Ce sont les deux seules données qui traduisent un besoin en mandrins
            # en une commande de tubes, puis de palettes.
            "longueur_tube_mm": r["longueur_tube_mm"] if "longueur_tube_mm" in keys else None,
            "unites_par_palette": r["unites_par_palette"] if "unites_par_palette" in keys else None,
        }
    # Repli : la DÉSIGNATION actuelle d'une matière active vaut correspondance.
    # `_appliquer_references` réécrit le texte d'un OF / d'une fiche saisi dans
    # MySifa depuis `matieres_premieres.designation` ; sans ce repli, renommer
    # une matière (reprise d'inventaire du 01/10/2026 : « thermique pro » ->
    # « Thermique Pro 70 g/m² ») ou en créer une rendait ses documents
    # « non associés » et perdait besoins et déstockage. Les correspondances
    # écrites gardent la main ; une désignation portée par deux matières
    # actives de la même famille n'est pas devinée.
    vues: dict = {}
    for r in conn.execute("""
        SELECT id, reference, designation, categorie, metres_lineaires_par_bobine, weight_gsm,
               weight_per_m2, longueur_tube_mm, unites_par_palette
          FROM matieres_premieres
         WHERE COALESCE(actif, 1) = 1
    """).fetchall():
        # Clé ("id", matiere_id) : la référence MyStock portée par la fiche ou
        # l'OF (`*_ref_id`) se résout sans passer par le texte. Matières actives
        # seulement : une référence vers une fiche désactivée retombe sur le
        # texte, comme une correspondance.
        out[("id", r["id"])] = {
            "matiere_id": r["id"], "reference": r["reference"], "designation": r["designation"],
            "categorie": r["categorie"], "metres_lineaires_par_bobine": r["metres_lineaires_par_bobine"],
            "weight_gsm": r["weight_gsm"], "weight_per_m2": r["weight_per_m2"],
            "longueur_tube_mm": r["longueur_tube_mm"], "unites_par_palette": r["unites_par_palette"],
        }
        if not (r["designation"] or "").strip():
            continue
        cat = (r["categorie"] or "").strip().lower()
        for kind, cats in _KIND_CATEGORIES.items():
            if cat in cats:
                cle = (kind, r["designation"].strip().lower())
                vues.setdefault(cle, []).append(r)
    for cle, lignes in vues.items():
        if cle in out or len(lignes) != 1:
            continue
        r = lignes[0]
        out[cle] = {
            "matiere_id": r["id"], "reference": r["reference"], "designation": r["designation"],
            "categorie": r["categorie"], "metres_lineaires_par_bobine": r["metres_lineaires_par_bobine"],
            "weight_gsm": r["weight_gsm"], "weight_per_m2": r["weight_per_m2"],
            "longueur_tube_mm": r["longueur_tube_mm"], "unites_par_palette": r["unites_par_palette"],
        }
    return out


# Le champ texte de la fiche qui porte chaque nature de matière.
_TEXTE_KIND = {
    "support": "ft_support", "glassine": "ft_glassine", "adhesif": "ft_adhesif",
    "mandrin": "ft_mandrin_dia", "carton": "ft_cartons", "palette": "ft_palette_type",
}


def _matiere_du_dossier(pe: dict, mapping: dict, kind: str, source_value=None) -> Optional[dict]:
    """La matière d'une ligne du dossier : la référence MyStock d'abord, le texte ensuite.

    La fiche et l'OF portent l'id choisi dans MyStock (`support_ref_id`…, recopié
    ici en `ft_<kind>_ref_id`) : c'est lui qui fait foi. Le texte ne sert qu'aux
    documents qui n'ont pas encore de référence — OF venus d'Access, fiches
    anciennes —, par `mp_fiche_mapping` puis par la désignation. Résoudre par
    l'id rend le déstockage insensible à un renommage ou à une faute de frappe.
    """
    rid = pe.get(f"ft_{kind}_ref_id")
    if rid:
        try:
            m = mapping.get(("id", int(rid)))
        except (TypeError, ValueError):
            m = None
        if m:
            return m
    if source_value is None:
        source_value = pe.get(_TEXTE_KIND.get(kind, ""))
    return mapping.get((kind, str(source_value or "").strip().lower()))


def _matiere_de_ligne(mapping: dict, b: dict) -> dict:
    """La matière d'une ligne de besoin déjà résolue (par id), sinon par son texte."""
    mid = b.get("matiere_id")
    if mid:
        m = mapping.get(("id", int(mid)))
        if m:
            return m
    return mapping.get((b.get("kind"), (b.get("source_value") or "").strip().lower())) or {}


def _n(v, unite: str = "") -> str:
    """Formatage court d'un nombre pour les libellés de formule."""
    if v is None:
        return "?"
    f = float(v)
    s = f"{f:,.0f}".replace(",", " ") if abs(f) >= 1000 else f"{f:g}"
    return s + (f" {unite}" if unite else "")


def _metrage_dossier(pe: dict) -> dict:
    """Métrage linéaire (m) du dossier + sa provenance.

    L'OF porte la quantité d'étiquettes à produire, donc le métrage : c'est la
    source de référence (`of_imports.metrage`). Quand le dossier n'a pas d'OF
    importé, on retombe sur la géométrie de la fiche technique :
    nb de tours = qte_etiquettes / mod_nb_front, longueur = mod_longueur (mm).

    Retourne { metrage, source ('of'|'fiche'|None), variables[], manque[] }.
    """
    of_metrage = _f(pe.get("of_metrage"))
    if of_metrage:
        return {
            "metrage": of_metrage,
            "source": "of",
            "variables": [
                {"label": "Métrage OF", "champ": "of_imports.metrage",
                 "origine": "OF", "valeur": of_metrage, "unite": "m"},
            ],
            "manque": [],
        }

    qte = _f(pe.get("qte_etiquettes"))
    mod_long = _f(pe.get("ft_mod_longueur"))

    # Le nombre de fronts est au DÉNOMINATEUR : s'y tromper d'un facteur 18
    # multiplie le besoin en frontal par 18. `mod_nb_front` valait 1 sur 878
    # fiches sur 909 — un champ que personne ne remplit, pas une valeur. Le
    # nombre de poses de l'outil de découpe est le bon, et la géométrie le
    # confirme sur 868 fiches. Cf. app/services/coherence_fiche.py.
    ft = {
        "mod_nb_front": pe.get("ft_mod_nb_front"),
        "outil1_nb_front": pe.get("ft_outil1_nb_front"),
        "mod_laize": pe.get("ft_mod_laize"),
        "laize_optimale": pe.get("ft_laize_optimale"),
        "laize": pe.get("ft_laize"),
    }
    res_front = nb_fronts(ft, pe.get("of_laize"))
    nb_front = res_front["valeur"]
    coherence = controler_fiche(ft, pe.get("of_laize"))

    if qte and nb_front and mod_long:
        return {
            "metrage": qte / nb_front * mod_long / 1000.0,
            "source": "fiche",
            "variables": [
                {"label": "Quantité étiquettes", "champ": "of_imports.qte_etiquettes",
                 "origine": "OF", "valeur": qte, "unite": "étiq"},
                {"label": "Nb de front", "champ": res_front["champ"],
                 "origine": {"outil": "Fiche technique — outil de découpe",
                             "module": "Fiche technique — module",
                             "geometrie": "Déduit de la laize"}.get(
                                 res_front["source"], "Fiche technique"),
                 "valeur": nb_front, "unite": ""},
                {"label": "Longueur module", "champ": "fiches_techniques.mod_longueur",
                 "origine": "Fiche technique", "valeur": mod_long, "unite": "mm"},
            ],
            "manque": [],
            "coherence": coherence,
            "alerte": alerte_courte(coherence),
        }

    manque = []
    if not of_metrage:
        manque.append("Métrage de l'OF (of_imports.metrage)")
    if not qte:
        manque.append("Quantité d'étiquettes de l'OF")
    if not nb_front:
        manque.append("Nb de front de la fiche technique "
                      "(outil1_nb_front, ou mod_nb_front, ou laize + mod_laize)")
    if not mod_long:
        manque.append("Longueur module de la fiche technique (mod_longueur)")
    return {"metrage": None, "source": None, "variables": [], "manque": manque,
            "coherence": coherence, "alerte": alerte_courte(coherence)}


def _laize_dossier(pe: dict) -> dict:
    """Laize retenue (mm) + provenance : l'OF d'abord, la fiche technique en repli."""
    of_laize = _f(pe.get("of_laize"))
    if of_laize:
        return {"laize": of_laize, "source": "of",
                "champ": "of_imports.laize", "origine": "OF"}
    ft_laize = _f(pe.get("ft_laize_optimale")) or _f(pe.get("ft_laize"))
    if ft_laize:
        champ = ("fiches_techniques.laize_optimale"
                 if _f(pe.get("ft_laize_optimale")) else "fiches_techniques.laize")
        return {"laize": ft_laize, "source": "fiche",
                "champ": champ, "origine": "Fiche technique"}
    return {"laize": None, "source": None, "champ": None, "origine": None}


# « Bobine de 1.000 étiquettes », « Bobines de 1 000 etiq. » : la phrase de
# conditionnement porte le nombre d'étiquettes par bobine bien plus souvent que
# le champ dédié de la fiche technique, laissé vide dans la plupart des fiches.
_RE_ETIQ_BOBINE = re.compile(
    r"bobines?\s*(?:de|:)?\s*(\d[\d\s\u202f\u00a0.,]*)\s*(?:é|e)tiq",
    re.IGNORECASE,
)


def _entier_fr(txt) -> Optional[int]:
    """« 1.000 », « 1 000 », « 1 000 » → 1000.

    Les séparateurs de milliers français (point, espace, espace fine) sont
    retirés sans distinction : un nombre d'étiquettes par bobine est toujours
    entier, aucun risque de confondre avec une décimale.
    """
    chiffres = re.sub(r"\D", "", str(txt or ""))
    if not chiffres:
        return None
    try:
        v = int(chiffres)
    except ValueError:
        return None
    return v if v > 0 else None


def _etiq_par_bobine(pe: dict) -> dict:
    """Étiquettes par bobine, avec sa provenance.

    Le champ dédié `nb_etiq_bobin` est vide sur beaucoup de fiches alors que la
    phrase de conditionnement porte l'information. On lit dans l'ordre : le
    champ, la phrase de la fiche, puis celle de l'OF.
    """
    v = _f(pe.get("ft_nb_etiq_bobin"))
    if v:
        return {"valeur": v, "champ": "fiches_techniques.nb_etiq_bobin",
                "origine": "Fiche technique"}
    for cle, champ, origine in (
        ("ft_conditionnement", "fiches_techniques.conditionnement",
         "Fiche technique (conditionnement)"),
        ("of_conditionnement", "of_imports.conditionnement", "OF (conditionnement)"),
    ):
        m = _RE_ETIQ_BOBINE.search(str(pe.get(cle) or ""))
        if m:
            n = _entier_fr(m.group(1))
            if n:
                return {"valeur": float(n), "champ": champ, "origine": origine}
    return {"valeur": None, "champ": None, "origine": None}


def _nb_bobines_dossier(pe: dict, qte: Optional[float]) -> dict:
    """Nombre de bobines produites — c'est aussi le nombre de mandrins consommés.

    Trois sources, de la plus directe à la plus reconstituée :
    l'OF quand il chiffre lui-même les mandrins, la quantité de bobines de l'OF,
    puis la quantité d'étiquettes divisée par les étiquettes par bobine.
    """
    n = _f(pe.get("of_nb_mandrins"))
    pr = pe.get("prorata_reel")
    if n and pr:
        return {"nb": n,
                "formule": f"{_n(round(pr['mandrins'], 1))} mandrins prévus × "
                           f"{pr['ratio'] * 100:.1f} % du métrage (réel / théorique)".replace(".", ","),
                "variables": [
                    {"label": "Mandrins prévus", "champ": "calculé (OF)",
                     "origine": "OF", "valeur": round(pr["mandrins"], 1), "unite": "u"},
                    {"label": "Métrage réel / théorique", "champ": "production_data",
                     "origine": "Saisies", "valeur": round(pr["ratio"], 4), "unite": ""}],
                "manque": []}
    if n:
        return {"nb": n, "formule": f"{_n(n)} mandrins (chiffrés sur l'OF)",
                "variables": [
                    {"label": "Mandrins", "champ": "of_imports.nb_mandrins",
                     "origine": "OF", "valeur": n, "unite": "u"}],
                "manque": []}

    nb_bob = _f(pe.get("qte_bobines"))
    if nb_bob:
        return {"nb": nb_bob,
                "formule": f"{_n(nb_bob)} bobines (OF) × 1 mandrin/bobine",
                "variables": [
                    {"label": "Quantité bobines", "champ": "of_imports.qte_bobines",
                     "origine": "OF", "valeur": nb_bob, "unite": "bobines"}],
                "manque": []}

    eb = _etiq_par_bobine(pe)
    if qte and eb["valeur"]:
        return {"nb": qte / eb["valeur"],
                "formule": f"{_n(qte)} étiq ÷ {_n(eb['valeur'])} étiq/bobine",
                "variables": [
                    {"label": "Quantité étiquettes", "champ": "of_imports.qte_etiquettes",
                     "origine": "OF", "valeur": qte, "unite": "étiq"},
                    {"label": "Étiquettes par bobine", "champ": eb["champ"],
                     "origine": eb["origine"], "valeur": eb["valeur"], "unite": ""}],
                "manque": []}

    manque = []
    if not qte and not nb_bob:
        manque.append("Quantité d'étiquettes ou de bobines de l'OF")
    if not eb["valeur"]:
        manque.append("Étiquettes par bobine — champ « Nb étiq./bobine » vide sur la "
                      "fiche et phrase de conditionnement non exploitable")
    return {"nb": None, "formule": "Calcul impossible", "variables": [], "manque": manque}


def _longueur_mandrin(pe: dict):
    """Hauteur d'un mandrin coupé (mm) : laize du module de la fiche, sinon
    la longueur de mandrin que l'OF porte lui-même.

    Un dossier sans fiche technique rapprochée garde un OF complet (« 650
    mandrins de 103,7 mm, 47 tubes ») : refuser de convertir ses mandrins en
    tubes faute de fiche bloquait une ligne dont toutes les données étaient
    là (dossier 9932542, 13/10/2026).
    """
    return _f(pe.get("ft_mod_laize")) or _f(pe.get("of_mandrin_longueur"))


def _mandrin_tubes(pe: dict, mapping: dict, nb_mandrins: float,
                   perte_pct: float) -> dict:
    """Traduit un besoin en mandrins en nombre de tubes, puis de palettes.

    Les mandrins s'achètent en tubes qu'on redécoupe à la laize du module : un
    tube de L mm rend, une fois la perte de coupe retirée, L × (1 − perte) de
    longueur utile, dont on tire des mandrins de `mod_laize` mm de haut.

    Le besoin reste exprimé en mandrins — c'est l'unité de l'atelier. Les tubes
    et les palettes sont la traduction à l'achat, affichée à côté.
    """
    vide = {"tubes": None, "palettes": None, "mandrins_par_tube": None,
            "detail_tubes": None, "manque_tubes": []}
    m = _matiere_du_dossier(pe, mapping, "mandrin")
    laize_mod = _longueur_mandrin(pe)
    lg_tube = _f(m.get("longueur_tube_mm")) if m else None
    upp = _f(m.get("unites_par_palette")) if m else None

    manque = []
    if not laize_mod:
        manque.append("Longueur de mandrin — laize module de la fiche technique ou longueur de l'OF")
    if not lg_tube:
        manque.append("Longueur tube — à saisir sur la fiche matière mandrin")
    if not laize_mod or not lg_tube or not nb_mandrins:
        return {**vide, "manque_tubes": manque}

    utile = lg_tube * (1.0 - perte_pct / 100.0)
    if utile <= 0:
        return {**vide, "manque_tubes": ["Perte de coupe ≥ 100 % — réglage à corriger"]}

    tubes = nb_mandrins * laize_mod / utile
    palettes = tubes / upp if upp else None
    detail = (f"{_n(round(nb_mandrins, 1))} mandrins × {_n(laize_mod)} mm "
              f"÷ ({_n(lg_tube)} mm − {_n(perte_pct)} %) = "
              f"{_n(round(tubes, 1))} tubes")
    if palettes is not None:
        detail += f" ÷ {_n(upp)} tubes/palette = {_n(round(palettes, 2))} palettes"
    else:
        manque.append("Tubes par palette — à saisir sur la fiche matière mandrin")
    return {
        "tubes": round(tubes, 3),
        "palettes": round(palettes, 3) if palettes is not None else None,
        "mandrins_par_tube": round(utile / laize_mod, 2),
        "detail_tubes": detail,
        "manque_tubes": manque,
    }


def _compute_besoins_dossier(pe: dict, mapping: dict,
                             perte_pct: float = 10.0) -> list:
    """Calcule la liste des besoins MP pour un dossier de prod.

    Retourne une liste de dicts :
      { kind, source_value, matiere_id?, matiere_ref?, matiere_designation?,
        quantite, unite, mapped, formule, variables[], source_metrage? }

    `variables` est la trace de calcul : chaque entrée utilisée, son champ
    d'origine et sa valeur. C'est ce qu'affiche le modal « ? » de MyStock.
    """
    besoins = []
    qte = _f(pe.get("qte_etiquettes")) or 0

    met = _metrage_dossier(pe)
    metrage = met["metrage"]
    lz = _laize_dossier(pe)

    def _add(kind: str, source_value, quantite, formule: str,
             variables=None, manque=None, extra=None):
        # L'unité n'est pas passée par l'appelant : elle est déduite du kind,
        # pour qu'elle ne puisse pas diverger de _KIND_UNITE.
        unite = _KIND_UNITE.get(kind, "u")
        sv = (source_value or "").strip() if source_value else ""
        if not sv:
            return
        m = _matiere_du_dossier(pe, mapping, kind, sv)
        calculable = quantite is not None and quantite > 0
        besoins.append({
            "kind": kind,
            "source_value": sv,
            "matiere_id": m["matiere_id"] if m else None,
            "matiere_ref": m["reference"] if m else None,
            "matiere_designation": m["designation"] if m else None,
            "matiere_categorie": m["categorie"] if m else None,
            "quantite": round(quantite, 3) if calculable else None,
            "unite": unite,
            "mapped": m is not None,
            "calculable": calculable,
            "formule": formule,
            "variables": variables or [],
            "manque": manque or [],
            "source_metrage": met["source"] if kind in ("support", "glassine", "adhesif") else None,
            **(extra or {}),
        })

    # Postes sans matière première : le repiquage est un atelier, on y
    # surimprime des étiquettes déjà fabriquées. Le frontal, la glassine et
    # l'adhésif ont été consommés en amont — les recompter ici serait un
    # doublon. Le conditionnement, lui, est bien consommé : les étiquettes
    # repiquées sont rembobinées sur mandrin, mises en carton et palettisées.
    sans_mp = bool(pe.get("poste_sans_matiere"))

    # ── Bobines (frontal / complexe / glassine) : besoin en mètres linéaires ──
    # Toutes les bobines d'un dossier voient passer le même métrage.
    for kind, col in (("support", "ft_support"), ("glassine", "ft_glassine")):
        if sans_mp:
            break
        if not pe.get(col):
            continue
        # La laize voyage avec le besoin : une bobine ne se commande pas, ne se
        # stocke pas et ne se déstocke pas hors de sa laize. L'agréger sans elle
        # donnait un total juste en mètres, mais inutilisable pour commander.
        extra_lz = {"laize_mm": lz.get("laize")}
        if metrage:
            src = "métrage OF" if met["source"] == "of" else "métrage calculé fiche"
            _add(kind, pe[col], metrage,
                 f"{_n(metrage, 'm')} ({src})", met["variables"], extra=extra_lz)
        else:
            _add(kind, pe[col], None, "Métrage indisponible",
                 met["variables"], met["manque"], extra=extra_lz)

    # ── Adhésif : kilos = grammage (g/m²) × surface enduite (m²) ──
    # surface = métrage (m) × laize (mm) / 1000
    if pe.get("ft_adhesif") and not sans_mp:
        # Grammage : porté par la référence adhésif (weight_gsm, g/m²). Le champ
        # « Grammage » de la fiche technique sert de repli tant que la matière
        # n'est pas renseignée.
        mp_adh = _matiere_du_dossier(pe, mapping, "adhesif")
        grammage = _f(mp_adh.get("weight_gsm")) if mp_adh else None
        gram_champ = "matieres_premieres.weight_gsm"
        gram_origine = "Matière première"
        if not grammage and mp_adh:
            # weight_per_m2 est en kg/m² (base de calcul du pricing) : ×1000 → g/m².
            kg_m2 = _f(mp_adh.get("weight_per_m2"))
            if kg_m2:
                grammage = kg_m2 * 1000.0
                gram_champ = "matieres_premieres.weight_per_m2 (kg/m² × 1000)"
        if not grammage:
            grammage = _f(pe.get("ft_qte_au_mille"))
            if grammage:
                gram_champ = "fiches_techniques.qte_au_mille"
                gram_origine = "Fiche technique"
        laize = lz["laize"]
        variables = list(met["variables"])
        if laize:
            variables.append({
                "label": "Laize", "champ": lz["champ"],
                "origine": lz["origine"], "valeur": laize, "unite": "mm",
            })
        if grammage:
            variables.append({
                "label": "Grammage", "champ": gram_champ,
                "origine": gram_origine, "valeur": grammage, "unite": "g/m²",
            })
        if metrage and laize and grammage:
            surface = metrage * (laize / 1000.0)
            _add("adhesif", pe["ft_adhesif"], surface * grammage / 1000.0,
                 f"{_n(metrage, 'm')} × {_n(laize)} mm ÷ 1000 = "
                 f"{_n(round(surface, 1), 'm²')} × {_n(grammage)} g/m² ÷ 1000",
                 variables)
        else:
            manque = list(met["manque"])
            if not laize:
                manque.append("Laize de l'OF (of_imports.laize) ou de la fiche technique")
            if not grammage:
                manque.append("Grammage — à saisir sur la fiche matière adhésif "
                              "(ni weight_gsm, ni qte_au_mille renseignés)")
            _add("adhesif", pe["ft_adhesif"], None,
                 "Calcul impossible", variables, manque)

    # ── Mandrins : 1 par bobine ──
    bob = _nb_bobines_dossier(pe, qte)
    nb_mandrins = bob["nb"] or 0.0
    if pe.get("ft_mandrin_dia"):
        if bob["nb"]:
            tub = _mandrin_tubes(pe, mapping, nb_mandrins, perte_pct)
            variables = list(bob["variables"])
            formule = bob["formule"]
            if tub["tubes"] is not None:
                # La conversion en tubes n'est pas le besoin : c'est ce qu'il faut
                # commander pour le couvrir. On l'expose à côté, jamais à la place.
                mp_man = _matiere_du_dossier(pe, mapping, "mandrin") or {}
                variables += [
                    {"label": "Laize module", "champ": "fiches_techniques.mod_laize",
                     "origine": "Fiche technique", "valeur": _f(pe.get("ft_mod_laize")),
                     "unite": "mm"},
                    {"label": "Longueur tube", "champ": "matieres_premieres.longueur_tube_mm",
                     "origine": "Matière première",
                     "valeur": _f(mp_man.get("longueur_tube_mm")), "unite": "mm"},
                    {"label": "Perte de coupe", "champ": "stock_config.mandrin_perte_coupe_pct",
                     "origine": "Paramètres", "valeur": perte_pct, "unite": "%"},
                    {"label": "Mandrins par tube", "champ": "calculé",
                     "origine": "Calcul", "valeur": tub["mandrins_par_tube"], "unite": ""},
                ]
                formule += " · " + tub["detail_tubes"]
            _add("mandrin", pe["ft_mandrin_dia"], nb_mandrins, formule, variables,
                 tub["manque_tubes"] or None, extra={
                     "besoin_tubes": tub["tubes"],
                     "besoin_palettes": tub["palettes"],
                     "mandrins_par_tube": tub["mandrins_par_tube"],
                 })
        else:
            _add("mandrin", pe["ft_mandrin_dia"], None,
                 bob["formule"], bob["variables"], bob["manque"])

    # ── Cartons : chiffrés sur l'OF, sinon nb bobines / bobines par carton ──
    nb_bc = _f(pe.get("ft_nb_bobines_carton"))
    of_cart = _f(pe.get("of_nb_cartons"))
    nb_cartons = 0.0
    if pe.get("ft_cartons"):
        if of_cart:
            nb_cartons = of_cart
            pr = pe.get("prorata_reel")
            _add("carton", pe["ft_cartons"], nb_cartons,
                 (f"{_n(round(pr['cartons'], 1))} cartons prévus × "
                  f"{pr['ratio'] * 100:.1f} % du métrage (réel / théorique)".replace(".", ","))
                 if pr and pr.get("cartons") else f"{_n(of_cart)} cartons (chiffrés sur l'OF)", [
                     {"label": "Cartons", "champ": "of_imports.nb_cartons",
                      "origine": "OF", "valeur": of_cart, "unite": "u"},
                 ])
        elif nb_bc and nb_mandrins > 0:
            nb_cartons = nb_mandrins / nb_bc
            _add("carton", pe["ft_cartons"], nb_cartons,
                 f"{nb_mandrins:.1f} bobines ÷ {_n(nb_bc)} bobines/carton", [
                     {"label": "Nb de bobines", "champ": "calculé (mandrins)",
                      "origine": "Calcul", "valeur": round(nb_mandrins, 1), "unite": "bobines"},
                     {"label": "Bobines par carton", "champ": "fiches_techniques.nb_bobines_carton",
                      "origine": "Fiche technique", "valeur": nb_bc, "unite": ""},
                 ])
        else:
            manque = []
            if nb_mandrins <= 0:
                manque.append("Nombre de bobines (dépend du calcul mandrins)")
            if not nb_bc:
                manque.append("Bobines par carton (nb_bobines_carton)")
            _add("carton", pe["ft_cartons"], None, "Calcul impossible", [], manque)


    # ── Palettes : cartons / (cartons_sol × cartons_hauteur) ──
    ncs = _f(pe.get("ft_palette_nb_cartons_sol"))
    nch = _f(pe.get("ft_palette_nb_cartons_hauteur"))
    if pe.get("ft_palette_type"):
        if ncs and nch and nb_cartons > 0:
            _add("palette", pe["ft_palette_type"], nb_cartons / (ncs * nch),
                 f"{nb_cartons:.1f} cartons ÷ ({_n(ncs)}×{_n(nch)})", [
                     {"label": "Nb de cartons", "champ": "calculé (cartons)",
                      "origine": "Calcul", "valeur": round(nb_cartons, 1), "unite": "cartons"},
                     {"label": "Cartons au sol", "champ": "fiches_techniques.palette_nb_cartons_sol",
                      "origine": "Fiche technique", "valeur": ncs, "unite": ""},
                     {"label": "Cartons en hauteur", "champ": "fiches_techniques.palette_nb_cartons_hauteur",
                      "origine": "Fiche technique", "valeur": nch, "unite": ""},
                 ])
        else:
            manque = []
            if nb_cartons <= 0:
                manque.append("Nombre de cartons (dépend du calcul cartons)")
            if not ncs or not nch:
                manque.append("Plan de palettisation (cartons au sol × en hauteur)")
            _add("palette", pe["ft_palette_type"], None,
                 "Calcul impossible", [], manque)

    return besoins


# ── Endpoints ─────────────────────────────────────────────────────────

@router.get("/api/stock/besoins-matieres/par-dossier")
def besoins_par_dossier(request: Request):
    """Retourne une ligne par dossier de production (statut attente/en_cours),
    avec le détail des besoins MP calculés."""
    require_stock_matieres_admin(request)
    with get_db() as conn:
        # Photo du carnet, une fois par jour. Cet écran est ouvert tous les
        # jours ouvrés par l'administration : ça suffit à alimenter la série
        # sans dépendre d'un cron à installer sur le VPS. Best-effort et muet
        # — rien de ce qui sert à une prévision d'automne ne justifie de faire
        # échouer l'affichage des besoins d'aujourd'hui.
        capturer_si_besoin(conn)
        mapping = _load_mapping(conn)
        rows = _load_dossiers(conn)
        perte_pct = stock_config_float(conn, "mandrin_perte_coupe_pct")
    dossiers = []
    for pe in rows:
        besoins = _compute_besoins_dossier(pe, mapping, perte_pct)
        dossiers.append({
            "id": pe["id"],
            "reference": pe.get("reference"),
            "client": pe.get("client"),
            "description": pe.get("description"),
            "ref_produit": pe.get("ref_produit"),
            "numero_of": pe.get("numero_of"),
            "machine_nom": pe.get("machine_nom"),
            "statut": pe.get("statut"),
            "planned_start": pe.get("planned_start"),
            "planned_end": pe.get("planned_end"),
            "date_livraison": pe.get("date_livraison"),
            "qte_etiquettes": pe.get("qte_etiquettes"),
            "ft_id": pe.get("ft_id"),
            # La laize du dossier : c'est elle qui décide quelle bobine sortira
            # du stock, donc elle a sa place à côté des besoins.
            "laize": _laize_dossier(pe).get("laize"),
            # Les deux documents consultables depuis la vue par dossier : l'OF
            # importé et la fiche technique rapprochée.
            "of_import_id": pe.get("of_import_id"),
            # Validation humaine des deux documents : c'est elle qui autorise
            # le défalquage automatique du stock en fin de production.
            "of_valide": int(pe.get("of_valide") or 0),
            "of_valide_par": pe.get("of_valide_par"),
            "of_invalide_motif": pe.get("of_invalide_motif"),
            "ft_valide": int(pe.get("ft_valide") or 0),
            "ft_valide_par": pe.get("ft_valide_par"),
            "ft_invalide_motif": pe.get("ft_invalide_motif"),
            "destockage": pe.get("destockage") or "todo",
            "of_metrage": pe.get("of_metrage"),
            "of_laize": pe.get("of_laize"),
            # Cohérence géométrique de la fiche. Un besoin calculé sur une
            # fiche qui ne boucle pas est faux d'un facteur connu : autant le
            # dire sur la ligne plutôt que de laisser partir la commande.
            "fiche_alerte": _metrage_dossier(pe).get("alerte"),
            "besoins": besoins,
            "besoins_mapped_count": sum(1 for b in besoins if b["mapped"]),
            "besoins_total_count": len(besoins),
            "besoins_incalculables_count": sum(1 for b in besoins if not b["calculable"]),
        })
    return {"dossiers": dossiers, "count": len(dossiers)}


_SQL_PE_PASSES = _SQL_PE.replace(
    "WHERE pe.statut IN ('attente', 'en_cours')",
    "WHERE COALESCE(pe.statut, '') NOT IN ('attente', 'en_cours')"
).replace(
    "ORDER BY COALESCE(pe.planned_start, pe.date_livraison, '9999'), pe.position",
    "ORDER BY COALESCE(pe.planned_end, pe.date_livraison, '0000') DESC, pe.id DESC"
)


# ── Les mois passés : les OF scannés que le planning ne porte plus ────────
#
# `planning_entries` est un miroir du planning vivant : un dossier livré il y a
# huit mois n'y est plus. Une fenêtre de douze mois passés lue sur cette seule
# table afficherait donc des mois vides, et un mois vide se lit « on n'a rien
# produit » — exactement le contresens qu'on veut éviter.
#
# Les OF, eux, restent : `of_imports` garde chaque OF scanné, avec son délai
# client et sa référence produit — donc de quoi retrouver la fiche technique et
# recalculer le besoin exactement comme pour un dossier du planning.
#
# On ne prend QUE les OF qu'aucun dossier du planning ne porte
# (`pe.of_import_id IS NULL`) : sinon le même OF compterait deux fois, une fois
# par le planning et une fois par lui-même. La complémentarité est stricte, pas
# une préférence de source.
_SQL_OF_ORPHELINS = """
    SELECT ('of-' || oi.id)  AS id,
           NULL              AS machine_id,
           oi.reference      AS reference,
           NULL              AS client,
           NULL              AS description,
           -- `format` AVANT `reference`, et l'ordre n'est pas indifférent.
           -- Sur les OF rapatriés d'Access, `reference` porte le numéro d'OF
           -- (« 9930667 - L1 ») tandis que `format` porte la vraie référence
           -- produit (« 601/0192 - COHESIO 1 »). Mesuré le 25/08/2026 : lire
           -- `reference` laissait 434 OF sur 592 avec une clé non
           -- normalisable, donc aucune fiche technique rapprochée.
           --
           -- La normalisation est indispensable des deux côtés : les fiches
           -- sont indexées sur la clé « XXX/NNNN » par le trigger
           -- `trg_ft_ref_produit_norm_*`. Sans elle, les deux clés ne se
           -- rencontrent jamais et rien n'échoue pour le signaler.
           COALESCE(NULLIF(TRIM(oi.format), ''), oi.reference) AS ref_produit,
           norm_ref_produit(
               COALESCE(NULLIF(TRIM(oi.format), ''), oi.reference)
           ) AS ref_produit_norm,
           oi.of_numero      AS numero_of,
           'termine'         AS statut,
           oi.date_creation  AS planned_start,
           oi.delai_client   AS planned_end,
           oi.delai_client   AS date_livraison,
           NULL              AS duree_heures,
           0                 AS position,
           oi.id             AS of_import_id,
           oi.machine        AS machine_nom,
           COALESCE(m.sans_matiere_premiere, 0) AS poste_sans_matiere,
           oi.qte_etiquettes AS qte_etiquettes,
           oi.qte_bobines    AS qte_bobines,
           oi.metrage        AS of_metrage,
           oi.laize          AS of_laize,
           oi.nb_mandrins    AS of_nb_mandrins,
           oi.mandrin_longueur AS of_mandrin_longueur,
           oi.nb_cartons     AS of_nb_cartons,
           oi.conditionnement AS of_conditionnement,
           COALESCE(oi.valide, 0) AS of_valide,
           oi.valide_par          AS of_valide_par,
           oi.valide_at           AS of_valide_at,
           oi.invalide_at         AS of_invalide_at,
           oi.invalide_motif      AS of_invalide_motif,
           -- Les matières PORTÉES PAR L'OF LUI-MÊME. `access_sync_of.py` les
           -- recopie depuis la fiche Access au moment où l'OF est créé
           -- (`f.matsupport`, `f.matglassine`, `f.matadhesif`). C'est ce qui
           -- rend l'archive exploitable sans fiche technique — et c'est même
           -- la meilleure source pour un mois révolu : la fiche d'aujourd'hui
           -- a pu changer depuis, l'OF dit ce qui a réellement été engagé.
           oi.matiere        AS of_matiere,
           oi.glassine       AS of_glassine,
           oi.adhesif_label  AS of_adhesif_label,
           oi.mandrins_dia   AS of_mandrins_dia,
           oi.cartons_type   AS of_cartons_type,
           oi.qte_au_mille   AS of_qte_au_mille,
           oi.matiere_ref_id  AS of_support_ref_id,
           oi.glassine_ref_id AS of_glassine_ref_id,
           oi.adhesif_ref_id  AS of_adhesif_ref_id,
           oi.mandrin_ref_id  AS of_mandrin_ref_id,
           oi.carton_ref_id   AS of_carton_ref_id,
           oi.palette_ref_id  AS of_palette_ref_id
    FROM of_imports oi
    LEFT JOIN machines m ON LOWER(TRIM(m.nom)) = LOWER(TRIM(oi.machine))
    LEFT JOIN planning_entries pe ON pe.of_import_id = oi.id
    WHERE pe.id IS NULL
      -- Le rattachement se lit sur `of_import_id`, mais `of_imports` contient
      -- des doublons : le même OF y figure parfois deux fois, une ligne
      -- rattachée à un dossier et une autre non. La seconde passait alors pour
      -- orpheline et venait S'AJOUTER au dossier du planning — le besoin
      -- compté deux fois, sur les mois récents surtout, là où les deux sources
      -- se recouvrent.
      --
      -- On écarte donc tout OF dont le NUMÉRO est déjà porté par un dossier du
      -- planning, pas seulement la ligne qui l'est. La complémentarité des
      -- deux sources se joue sur l'OF réel, pas sur la ligne de table.
      AND NOT EXISTS (
          SELECT 1 FROM of_imports o2
          JOIN planning_entries p2 ON p2.of_import_id = o2.id
          WHERE TRIM(COALESCE(oi.of_numero, '')) <> ''
            AND LOWER(TRIM(COALESCE(o2.of_numero, '')))
                = LOWER(TRIM(COALESCE(oi.of_numero, '')))
      )
      -- Et entre orphelins eux-mêmes : deux lignes sans dossier pour un même
      -- OF comptaient aussi double. On garde la plus ancienne.
      --
      -- Le garde-fou sur le numéro vide n'est pas théorique : neuf OF n'en
      -- portent aucun. Sans lui, ils se dédupliqueraient les uns les autres —
      -- ils partagent tous la même clé « rien » — et huit disparaîtraient de
      -- l'écran alors que ce sont des OF distincts.
      AND (
          TRIM(COALESCE(oi.of_numero, '')) = ''
          OR oi.id = (
              SELECT MIN(o3.id)
              FROM of_imports o3
              LEFT JOIN planning_entries p3 ON p3.of_import_id = o3.id
              WHERE p3.id IS NULL
                AND LOWER(TRIM(COALESCE(o3.of_numero, '')))
                    = LOWER(TRIM(COALESCE(oi.of_numero, '')))
          )
      )
"""


# Ce que l'OF sait dire de lui-même, et le champ de fiche technique que ça
# remplace. `_compute_besoins_dossier` ne lit QUE les champs ft_* : c'est par
# eux qu'il faut passer, sans quoi il faudrait dupliquer les six formules.
_OF_VERS_FT = (
    ("ft_support",     "of_matiere"),
    ("ft_glassine",    "of_glassine"),
    ("ft_adhesif",     "of_adhesif_label"),
    ("ft_mandrin_dia", "of_mandrins_dia"),
    ("ft_cartons",     "of_cartons_type"),
    ("ft_qte_au_mille", "of_qte_au_mille"),
)

# Champ texte de fiche -> nature : la référence MyStock voyage avec le texte.
# Remplacer le texte de la fiche par celui de l'OF sans remplacer la
# référence ferait résoudre la ligne sur la matière de la fiche.
_KIND_DU_CHAMP = {v: k for k, v in _TEXTE_KIND.items()}


def _matieres_depuis_of(pe: dict) -> None:
    """Fait dire à l'OF quelles matières il engage, en place.

    Mesuré le 24/08/2026 : sur 592 OF que le planning ne porte plus, 81
    seulement (13,7 %) se rapprochent d'une fiche technique — `fiches_techniques`
    ne garde que les produits actifs, pas ceux d'il y a un an. Faire dépendre
    l'archive de ce rapprochement revenait à la jeter à 86 %, et à afficher
    douze mois de courbes à plat qu'on lit comme une activité nulle.

    Or l'OF n'a besoin de personne : `access_sync_of.py` y recopie
    `f.matsupport`, `f.matglassine` et `f.matadhesif` au moment de sa création.
    La quantité, elle, continue de passer par les formules communes
    (métrage × laize × grammage) — une seconde formule pour le passé rendrait
    les deux moitiés du graphe incomparables, ce qui est précisément ce que
    l'écran sert à faire.

    L'OF PRIME sur la fiche, il ne la complète pas : sur un mois révolu, la
    fiche d'aujourd'hui a pu être corrigée depuis, alors que l'OF est le
    document qui a été produit. La fiche ne sert que là où l'OF se tait.
    """
    for champ_ft, champ_of in _OF_VERS_FT:
        v = pe.get(champ_of)
        if v is None:
            continue
        if isinstance(v, str) and not v.strip():
            continue
        pe[champ_ft] = v
        kind = _KIND_DU_CHAMP.get(champ_ft)
        if kind:
            pe[f"ft_{kind}_ref_id"] = pe.get(f"of_{kind}_ref_id")


def _mois_of(pe: dict, axe: str = "livraison") -> Optional[str]:
    """Mois 'AAAA-MM' visé par un OF, selon l'axe demandé.

    Sur l'axe production, on retient `date_creation` — la date à laquelle l'OF
    a été créé dans Access. Ce n'est pas le lancement en machine, mais c'est le
    seul repère amont dont dispose un OF archivé, et il tombe du bon côté :
    avant la livraison, comme la sortie de matière. L'approximation est
    assumée, elle vaut mieux qu'un OF daté trois mois trop tard.
    """
    champs = (("planned_start", "date_livraison") if axe == "production"
              else ("date_livraison", "planned_start"))
    for c in champs:
        d = parse_date_livraison(pe.get(c))
        if d:
            return f"{d.year:04d}-{d.month:02d}"
    return None


def _load_of_orphelins(conn, depuis: Optional[str] = None,
                       axe: str = "livraison") -> list:
    """OF scannés qu'aucun dossier du planning ne porte, prêts pour le calcul.

    `depuis` ('AAAA-MM') borne la fenêtre. Le tri se fait en Python plutôt que
    dans le WHERE parce que `delai_client` arrive d'Access dans plusieurs
    formats de date — une comparaison lexicale SQL y serait fausse une fois
    sur deux. Il reste appliqué avant le rapprochement de fiche technique,
    qui est le vrai poste de coût sur une table d'archive.

    Best-effort : la colonne `valide` de `of_imports` est arrivée par migration,
    et un déploiement en retard ne doit pas faire tomber la vue Tendance à 500 —
    elle rendrait alors les seuls mois que le planning couvre, ce qui est une
    dégradation lisible, pas une panne.
    """
    def _dans_fenetre(pe):
        m = _mois_of(pe, axe)
        return bool(m) and (not depuis or m >= depuis)

    try:
        return _load_dossiers(conn, _SQL_OF_ORPHELINS, filtre=_dans_fenetre)
    except Exception:
        logger.exception("[besoins] OF orphelins illisibles — la fenêtre passée "
                         "de la vue Tendance se limitera au planning.")
        return []


@router.get("/api/stock/besoins-matieres/par-dossier-passes")
def besoins_dossiers_passes(request: Request):
    """Dossiers sortis de production : ce qui reste à déstocker, et ce qui l'est.

    La vue par dossier ne montre que la production en cours — c'est ce qu'on
    veut pour approvisionner. Mais le déstockage se fait *après*, donc sur des
    dossiers qui ont justement quitté ce périmètre : sans cette vue, ils
    devenaient introuvables.
    """
    require_stock_matieres_admin(request)
    try:
        limite = int(request.query_params.get("limit") or 300)
    except (TypeError, ValueError):
        limite = 300
    limite = max(1, min(limite, 1000))

    with get_db() as conn:
        mapping = _load_mapping(conn)
        rows = _load_dossiers(conn, _SQL_PE_PASSES)
        perte_pct = stock_config_float(conn, "mandrin_perte_coupe_pct")
        rows = rows[:limite]
        # Un seul aller-retour pour savoir qui a déstocké quoi : la modale n'a
        # pas à être ouverte pour que la liste sache ce qui est déjà sorti.
        mvts = {}
        for r in conn.execute(
            """SELECT m.planning_entry_id AS pid, COUNT(*) AS n,
                      MIN(m.created_by_name) AS qui, MIN(m.created_at) AS quand
               FROM mp_mouvements m
               WHERE m.planning_entry_id IS NOT NULL
                 AND m.type_mouvement = 'sortie'
                 -- Une sortie ne porte jamais annule_mouvement_id : c'est la
                 -- contre-passation qui la désigne. On exclut donc les sorties
                 -- *visées* par une annulation, pas celles qui en portent une —
                 -- sinon un dossier annulé continuait d'apparaître déstocké.
                 AND NOT EXISTS (SELECT 1 FROM mp_mouvements c
                                 WHERE c.annule_mouvement_id = m.id)
               GROUP BY m.planning_entry_id"""
        ).fetchall():
            mvts[int(r["pid"])] = dict(r)

    dossiers = []
    for pe in rows:
        besoins = _compute_besoins_dossier(pe, mapping, perte_pct)
        docs = _etat_documents(pe)
        m = mvts.get(int(pe["id"])) or {}
        dossiers.append({
            "id": pe["id"],
            "reference": pe.get("reference"),
            "client": pe.get("client"),
            "ref_produit": pe.get("ref_produit"),
            "numero_of": pe.get("numero_of"),
            "machine_nom": pe.get("machine_nom"),
            "statut": pe.get("statut"),
            "planned_end": pe.get("planned_end"),
            "date_livraison": pe.get("date_livraison"),
            "qte_etiquettes": pe.get("qte_etiquettes"),
            "of_import_id": pe.get("of_import_id"),
            "ft_id": pe.get("ft_id"),
            "of_valide": int(pe.get("of_valide") or 0),
            "of_valide_par": pe.get("of_valide_par"),
            "of_invalide_motif": pe.get("of_invalide_motif"),
            "ft_valide": int(pe.get("ft_valide") or 0),
            "ft_valide_par": pe.get("ft_valide_par"),
            "ft_invalide_motif": pe.get("ft_invalide_motif"),
            "destockage": pe.get("destockage") or "todo",
            "destockable": docs["complet"],
            "blocage": docs["blocage"],
            "nb_mouvements": int(m.get("n") or 0),
            "destocke_par": m.get("qui"),
            "destocke_at": m.get("quand"),
            "besoins": besoins,
            "besoins_total_count": len(besoins),
            "besoins_incalculables_count": sum(1 for b in besoins if not b["calculable"]),
        })
    return {"dossiers": dossiers, "count": len(dossiers)}


@router.get("/api/stock/besoins-matieres/par-echeance")
def besoins_par_echeance(request: Request):
    """Agrège les besoins MP par référence, avec split sous 7j / 15j / total.

    Règle de proportionnalité pour les dossiers à cheval sur la borne
    (durée dans la fenêtre / durée totale du dossier)."""
    require_stock_matieres_admin(request)
    today = date.today()
    borne_7 = today + timedelta(days=7)
    borne_15 = today + timedelta(days=15)

    with get_db() as conn:
        mapping = _load_mapping(conn)
        rows = _load_dossiers(conn)
        # Stock actuel pour comparaison.
        # mp_stock : catégories non laizées, dans leur unité de gestion
        #            (kg pour l'adhésif, palette/unité pour le reste).
        # mp_stock_laize : catégories bobine, en BOBINES — converti plus bas en
        #            mètres linéaires pour être comparable au besoin.
        perte_pct = stock_config_float(conn, "mandrin_perte_coupe_pct")
        stock_map: dict = {}
        stock_bobines: dict = {}
        for r in conn.execute("SELECT matiere_id, SUM(quantite) AS q FROM mp_stock GROUP BY matiere_id").fetchall():
            stock_map[int(r["matiere_id"])] = float(r["q"] or 0)
        for r in conn.execute("SELECT matiere_id, SUM(quantite) AS q FROM mp_stock_laize GROUP BY matiere_id").fetchall():
            stock_bobines[int(r["matiere_id"])] = float(r["q"] or 0)
        # Détail par laize : c'est le stock réellement mobilisable pour un
        # dossier, celui qu'on compare au besoin d'une laize précise.
        stock_par_laize: dict = {}
        for r in conn.execute(
            """SELECT s.matiere_id, l.valeur_mm, l.label, s.quantite
               FROM mp_stock_laize s JOIN mp_laizes l ON l.id = s.laize_id"""
        ).fetchall():
            stock_par_laize[(int(r["matiere_id"]), float(r["valeur_mm"] or 0))] = {
                "quantite": float(r["quantite"] or 0), "label": r["label"],
            }

    # Agrégation par (kind, source_value)
    agg: dict = {}
    for pe in rows:
        r7 = _ratio_dans_fenetre(pe, today, borne_7)
        r15 = _ratio_dans_fenetre(pe, today, borne_15)
        besoins = _compute_besoins_dossier(pe, mapping, perte_pct)
        for b in besoins:
            key = (b["kind"], (b["source_value"] or "").strip().lower())
            if key not in agg:
                agg[key] = {
                    "kind": b["kind"],
                    "source_value": b["source_value"],
                    "matiere_id": b["matiere_id"],
                    "matiere_ref": b["matiere_ref"],
                    "matiere_designation": b["matiere_designation"],
                    "matiere_categorie": b.get("matiere_categorie"),
                    "unite": b["unite"],
                    "besoin_7j": 0.0,
                    "besoin_15j": 0.0,
                    "besoin_total": 0.0,
                    "mapped": b["mapped"],
                    "nb_dossiers": 0,
                    "nb_dossiers_incalculables": 0,
                    "formule_exemple": None,
                    # Mandrins : traduction du besoin à l'achat. Chaque dossier a
                    # sa propre laize de module, donc ses propres tubes — on somme
                    # les tubes dossier par dossier, jamais après coup.
                    "besoin_7j_tubes": 0.0,
                    "besoin_15j_tubes": 0.0,
                    "besoin_total_tubes": 0.0,
                    "besoin_total_palettes": 0.0,
                    "nb_dossiers_sans_tubes": 0,
                    # Ventilation par laize (bobines uniquement) : le total en
                    # mètres ne dit pas quelle bobine commander.
                    "par_laize": {},
                }
            a = agg[key]
            a["nb_dossiers"] += 1
            if not b["calculable"]:
                a["nb_dossiers_incalculables"] += 1
                continue
            a["besoin_7j"] += b["quantite"] * r7
            a["besoin_15j"] += b["quantite"] * r15
            a["besoin_total"] += b["quantite"]
            if b["kind"] in _KINDS_BOBINE:
                cle_lz = b.get("laize_mm")
                cle_lz = float(cle_lz) if cle_lz else None
                pl = a["par_laize"].setdefault(cle_lz, {
                    "laize_mm": cle_lz, "besoin_7j": 0.0, "besoin_15j": 0.0,
                    "besoin_total": 0.0, "nb_dossiers": 0,
                })
                pl["besoin_7j"] += b["quantite"] * r7
                pl["besoin_15j"] += b["quantite"] * r15
                pl["besoin_total"] += b["quantite"]
                pl["nb_dossiers"] += 1
            bt = b.get("besoin_tubes")
            if bt is None:
                if b["kind"] == "mandrin":
                    a["nb_dossiers_sans_tubes"] += 1
            else:
                a["besoin_7j_tubes"] += bt * r7
                a["besoin_15j_tubes"] += bt * r15
                a["besoin_total_tubes"] += bt
                a["besoin_total_palettes"] += b.get("besoin_palettes") or 0.0
            if not a["formule_exemple"]:
                a["formule_exemple"] = b["formule"]

    lignes = []
    for a in agg.values():
        for k in ("besoin_7j", "besoin_15j", "besoin_total",
                  "besoin_7j_tubes", "besoin_15j_tubes",
                  "besoin_total_tubes", "besoin_total_palettes"):
            a[k] = round(a[k], 3)
        if a["kind"] != "mandrin":
            # Hors mandrins, la notion de tube n'existe pas : on ne laisse pas
            # traîner des zéros que le front pourrait afficher.
            for k in ("besoin_7j_tubes", "besoin_15j_tubes",
                      "besoin_total_tubes", "besoin_total_palettes",
                      "nb_dossiers_sans_tubes"):
                a[k] = None
        # Stock ramené dans l'unité du besoin.
        stock = None
        stock_note = None
        mid = a["matiere_id"]
        if mid:
            if a["kind"] in _KINDS_BOBINE:
                bobines = stock_bobines.get(mid, 0.0) + stock_map.get(mid, 0.0)
                ml_bobine = _f(_matiere_de_ligne(mapping, a).get("metres_lineaires_par_bobine"))
                a["ml_par_bobine"] = ml_bobine
                if ml_bobine:
                    stock = round(bobines * ml_bobine, 3)
                    stock_note = (f"{_n(bobines)} bobines × {_n(ml_bobine, 'm')}/bobine")
                else:
                    stock_note = ("Métrage par bobine non renseigné sur la matière — "
                                  "stock non convertible en ml")
            elif a["kind"] == "mandrin":
                # Le stock d'un mandrin se tient en palettes de tubes, le besoin en
                # mandrins. Sans la longueur de tube ni le nombre de tubes par
                # palette, les deux ne sont pas comparables : on le dit plutôt que
                # d'afficher des palettes en face de mandrins.
                palettes_stock = stock_map.get(mid, 0.0) + stock_bobines.get(mid, 0.0)
                mp_man = _matiere_de_ligne(mapping, a)
                upp = _f(mp_man.get("unites_par_palette"))
                tubes_besoin = a["besoin_total_tubes"] or 0
                ratio = (a["besoin_total"] / tubes_besoin) if tubes_besoin > 0 else None
                a["stock_palettes"] = round(palettes_stock, 3)
                if upp and ratio:
                    tubes_stock = palettes_stock * upp
                    stock = round(tubes_stock * ratio, 3)
                    a["stock_tubes"] = round(tubes_stock, 3)
                    stock_note = (
                        f"{_n(palettes_stock)} palettes × {_n(upp)} tubes/palette = "
                        f"{_n(round(tubes_stock, 1))} tubes ≈ {_n(round(stock, 0))} mandrins "
                        f"(à {_n(round(ratio, 2))} mandrins/tube sur les dossiers en cours)"
                    )
                elif not upp:
                    stock_note = ("Tubes par palette non renseigné sur la matière — "
                                  "stock non convertible en mandrins")
                else:
                    stock_note = ("Longueur tube ou laize module manquante — "
                                  "stock non convertible en mandrins")
            elif a["kind"] == "carton":
                # Un carton se stocke à la palette mais se consomme à l'unité :
                # sans la conversion, une palette de 672 cartons s'affichait
                # « 1 u » en face d'un besoin de 672, et tout ressortait en manque.
                palettes_stock = stock_map.get(mid, 0.0) + stock_bobines.get(mid, 0.0)
                mp_cart = _matiere_de_ligne(mapping, a)
                cpp = _f(mp_cart.get("unites_par_palette"))
                a["stock_palettes"] = round(palettes_stock, 3)
                if cpp:
                    stock = round(palettes_stock * cpp, 3)
                    stock_note = (f"{_n(palettes_stock)} palettes × {_n(cpp)} cartons/palette "
                                  f"= {_n(stock)} cartons")
                else:
                    stock_note = ("Cartons par palette non renseigné sur la matière — "
                                  "stock non convertible en cartons")
            else:
                stock = round(stock_map.get(mid, 0.0) + stock_bobines.get(mid, 0.0), 3)
        a["stock_actuel"] = stock
        a["stock_note"] = stock_note
        a["manque_7j"] = None
        if mid and stock is not None:
            a["manque_7j"] = round(max(0, a["besoin_7j"] - stock), 3)
        lignes.append(a)
    # Tri : d'abord les non mappés (à corriger), puis manque décroissant, puis besoin 7j
    lignes.sort(key=lambda x: (
        x["mapped"],
        -(x.get("manque_7j") or 0),
        -x["besoin_7j"],
    ))
    groupe = _regrouper_par_matiere(lignes, stock_par_laize)
    return {
        "lignes": lignes,
        "count": len(lignes),
        # Vue « par matière » : même calcul, regroupé sur la référence MySifa.
        # Servi par le même endpoint pour que les trois vues montrent toujours
        # les mêmes chiffres, à la même seconde.
        "matieres": groupe["matieres"],
        "non_associees": groupe["non_associees"],
        "today": today.isoformat(),
        "borne_7j": borne_7.isoformat(),
        "borne_15j": borne_15.isoformat(),
    }


def _ml_par_bobine_ligne(a: dict) -> Optional[float]:
    """Mètres linéaires par bobine de la matière d'une ligne agrégée.

    Posé par l'agrégation par échéance, qui l'a déjà lu sur la matière. On ne
    le redemande pas à la base : la ligne le porte, c'est la même valeur.
    """
    return _f(a.get("ml_par_bobine"))


def _regrouper_par_matiere(lignes: list, stock_par_laize: Optional[dict] = None) -> dict:
    """Regroupe les lignes de besoin par référence matière MySifa.

    Plusieurs valeurs de fiche technique peuvent pointer vers la même référence
    (« Couché », « Couché 80 »). C'est au niveau de la référence qu'on commande,
    donc c'est ce total-là qui compte pour l'appro — la vue par échéance, elle,
    reste au niveau de la valeur de fiche pour pouvoir corriger un mapping.

    Les bobines font exception : une référence frontal, glassine ou complexe
    sort en **une ligne par laize**. Une bobine de 306 ne remplace pas une
    bobine de 500, et le stock lui-même est tenu laize par laize — agréger les
    deux donnait un total juste en mètres mais impossible à commander.

    Retourne { matieres: [...], non_associees: [...] }. Les besoins sans matière
    associée ne sont pas noyés dans le tableau : ils sortent à part, en fin de
    vue, car ils appellent une action différente (associer, pas commander).
    """
    stock_par_laize = stock_par_laize or {}
    par_mat: dict = {}
    non_associees: list = []

    def _entree(cle, a, laize_mm):
        """Crée (ou retrouve) la ligne agrégée d'une référence, laize comprise."""
        m = par_mat.get(cle)
        if m is not None:
            return m
        # Le stock est porté par la référence, pas par la valeur de fiche : on le
        # prend une fois et on ne l'additionne jamais, sinon deux valeurs mappées
        # sur la même référence le compteraient deux fois.
        stock = a.get("stock_actuel")
        note = a.get("stock_note")
        if laize_mm is not None:
            # Stock de CETTE laize, converti en mètres pour rester comparable au
            # besoin. Sans conversion on afficherait des bobines face à des ml.
            info = stock_par_laize.get((a["matiere_id"], laize_mm))
            ml = _ml_par_bobine_ligne(a)
            if info is None:
                stock, note = None, ("Laize absente de cette matière — "
                                     "stock non comparable")
            elif ml:
                stock = round(info["quantite"] * ml, 3)
                note = (f"{_n(info['quantite'])} bobines de {_n(laize_mm)} mm "
                        f"× {_n(ml, 'm')}/bobine")
            else:
                stock, note = None, ("Métrage par bobine non renseigné — "
                                     "stock non convertible en ml")
        m = par_mat[cle] = {
            "matiere_id": a["matiere_id"],
            "matiere_ref": a["matiere_ref"],
            "matiere_designation": a["matiere_designation"],
            "matiere_categorie": a.get("matiere_categorie"),
            "kind": a["kind"],
            "unite": a["unite"],
            "laize_mm": laize_mm,
            "besoin_7j": 0.0,
            "besoin_15j": 0.0,
            "besoin_total": 0.0,
            "stock_actuel": stock,
            "stock_note": note,
            "stock_palettes": a.get("stock_palettes"),
            "besoin_total_tubes": None,
            "besoin_total_palettes": None,
            "nb_dossiers": 0,
            "nb_dossiers_incalculables": 0,
            "sources": [],
        }
        return m

    for a in lignes:
        if not a.get("mapped") or not a.get("matiere_id"):
            non_associees.append({
                "kind": a["kind"],
                "source_value": a["source_value"],
                "unite": a["unite"],
                "besoin_7j": a["besoin_7j"],
                "besoin_15j": a["besoin_15j"],
                "besoin_total": a["besoin_total"],
                "nb_dossiers": a["nb_dossiers"],
                "nb_dossiers_incalculables": a["nb_dossiers_incalculables"],
            })
            continue

        mid = a["matiere_id"]
        bobine = a["kind"] in _KINDS_BOBINE
        ventil = (a.get("par_laize") or {}) if bobine else {}

        if bobine and ventil:
            for laize_mm, part in ventil.items():
                m = _entree((mid, laize_mm), a, laize_mm)
                m["besoin_7j"] += part["besoin_7j"]
                m["besoin_15j"] += part["besoin_15j"]
                m["besoin_total"] += part["besoin_total"]
                m["nb_dossiers"] += part["nb_dossiers"]
                m["sources"].append({
                    "source_value": a["source_value"],
                    "besoin_total": round(part["besoin_total"], 3),
                    "nb_dossiers": part["nb_dossiers"],
                })
            # Les dossiers non chiffrés n'ont pas de laize à eux : ils restent
            # rattachés à la première ligne de la référence, signalés hors total.
            if a["nb_dossiers_incalculables"]:
                prem = next((par_mat[(mid, lz)] for lz in ventil), None)
                if prem is not None:
                    prem["nb_dossiers_incalculables"] += a["nb_dossiers_incalculables"]
            continue

        m = _entree(mid, a, None)
        m["besoin_7j"] += a["besoin_7j"]
        m["besoin_15j"] += a["besoin_15j"]
        m["besoin_total"] += a["besoin_total"]
        m["nb_dossiers"] += a["nb_dossiers"]
        m["nb_dossiers_incalculables"] += a["nb_dossiers_incalculables"]
        for cle in ("besoin_total_tubes", "besoin_total_palettes"):
            v = a.get(cle)
            if v:
                m[cle] = (m[cle] or 0.0) + v
        m["sources"].append({
            "source_value": a["source_value"],
            "besoin_total": a["besoin_total"],
            "nb_dossiers": a["nb_dossiers"],
        })

    matieres = []
    for m in par_mat.values():
        for k in ("besoin_7j", "besoin_15j", "besoin_total",
                  "besoin_total_tubes", "besoin_total_palettes"):
            if m[k] is not None:
                m[k] = round(m[k], 3)
        m["manque_7j"] = (round(max(0.0, m["besoin_7j"] - m["stock_actuel"]), 3)
                          if m["stock_actuel"] is not None else None)
        m["sources"].sort(key=lambda s: -(s["besoin_total"] or 0))
        matieres.append(m)

    # Ce qui manque d'abord, puis le besoin le plus proche : l'ordre de l'appro.
    matieres.sort(key=lambda x: (-(x.get("manque_7j") or 0), -x["besoin_7j"]))
    non_associees.sort(key=lambda x: (-(x["besoin_total"] or 0), -x["nb_dossiers"]))
    return {"matieres": matieres, "non_associees": non_associees}


# ─────────────────────────────────────────────────────────────────────────
# Rattachement des documents d'un dossier non chiffré
#
# Un dossier sort « n.c. » pour deux raisons seulement : aucun OF rattaché, ou
# aucune fiche technique rapprochée. Les deux se corrigent depuis la ligne, sans
# quitter Besoins matières — et surtout, la correction s'écrit dans les tables
# de référence, donc elle vaut pour MyProd, le planning et l'expédition, pas
# seulement pour cet écran.
#
# - OF : `_promote_of_link` (of_import.py) aligne `planning_of_links` ET
#   `planning_entries.of_import_id`. Les deux sont nécessaires : le slot du
#   planning lit la colonne, le panneau OF lit la table de liens.
# - Fiche technique : le rapprochement se fait sur `ref_produit_norm`. On aligne
#   cette clé sans toucher à `ref_produit`, qui reste ce que l'atelier lit.
# ─────────────────────────────────────────────────────────────────────────


def _dossier_ou_404(conn, planning_id: int):
    row = conn.execute(
        """SELECT pe.id, pe.reference, pe.numero_of, pe.ref_produit,
                  pe.ref_produit_norm, pe.of_import_id, pe.statut,
                  m.nom AS machine_nom
           FROM planning_entries pe
           LEFT JOIN machines m ON m.id = pe.machine_id
           WHERE pe.id = ?""",
        (planning_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Dossier introuvable.")
    return row


def _like(v) -> str:
    return "%" + str(v or "").strip() + "%"


@router.get("/api/stock/besoins-matieres/dossier/{planning_id}/documents")
def dossier_documents(planning_id: int, request: Request):
    """OF et fiches techniques rattachables à un dossier.

    Sans `q`, on propose ce que le dossier laisse deviner : son numéro d'OF et
    sa référence produit. Avec `q`, c'est une recherche libre — le cas où le
    document existe sous un libellé qui ne ressemble à rien de ce qu'on attend.
    """
    require_stock_matieres_admin(request)
    q = (request.query_params.get("q") or "").strip()

    with get_db() as conn:
        pe = _dossier_ou_404(conn, planning_id)

        if q:
            ofs = conn.execute(
                """SELECT id, of_numero, reference, machine, qte_etiquettes,
                          qte_bobines, date_creation, date_import
                   FROM of_imports
                   WHERE LOWER(COALESCE(of_numero,'')) LIKE LOWER(?)
                      OR LOWER(COALESCE(reference,''))  LIKE LOWER(?)
                      OR LOWER(COALESCE(machine,''))    LIKE LOWER(?)
                   ORDER BY date_import DESC, id DESC LIMIT 25""",
                (_like(q), _like(q), _like(q)),
            ).fetchall()
            fiches = conn.execute(
                """SELECT id, reference, designation, client, machine, ref_produit_norm
                   FROM fiches_techniques
                   WHERE LOWER(COALESCE(reference,''))   LIKE LOWER(?)
                      OR LOWER(COALESCE(designation,'')) LIKE LOWER(?)
                      OR LOWER(COALESCE(client,''))      LIKE LOWER(?)
                   ORDER BY reference COLLATE NOCASE LIMIT 25""",
                (_like(q), _like(q), _like(q)),
            ).fetchall()
        else:
            num = (pe["numero_of"] or "").strip()
            ref = (pe["ref_produit"] or "").strip()
            ofs = conn.execute(
                """SELECT id, of_numero, reference, machine, qte_etiquettes,
                          qte_bobines, date_creation, date_import
                   FROM of_imports
                   WHERE (? != '' AND LOWER(COALESCE(of_numero,'')) LIKE LOWER(?))
                      OR (? != '' AND LOWER(COALESCE(reference,'')) LIKE LOWER(?))
                   ORDER BY date_import DESC, id DESC LIMIT 25""",
                (num, _like(num), ref, _like(ref)),
            ).fetchall()
            norm = (pe["ref_produit_norm"] or "").strip()
            fiches = conn.execute(
                """SELECT id, reference, designation, client, machine, ref_produit_norm
                   FROM fiches_techniques
                   WHERE (? != '' AND ref_produit_norm = ?)
                      OR (? != '' AND LOWER(COALESCE(reference,'')) LIKE LOWER(?))
                   ORDER BY reference COLLATE NOCASE LIMIT 25""",
                (norm, norm, ref, _like(ref)),
            ).fetchall()

    return {
        "dossier": {
            "planning_id": pe["id"],
            "reference": pe["reference"],
            "numero_of": pe["numero_of"],
            "ref_produit": pe["ref_produit"],
            "machine": pe["machine_nom"],
            "of_import_id": pe["of_import_id"],
            "a_un_of": pe["of_import_id"] is not None,
        },
        "recherche": q,
        "ofs": [dict(r) for r in ofs],
        "fiches": [dict(r) for r in fiches],
    }


@router.post("/api/stock/besoins-matieres/dossier/{planning_id}/rattacher-of")
async def rattacher_of(planning_id: int, request: Request):
    """Fait d'un OF existant l'OF actif du dossier. Body : { of_id }."""
    user = require_stock_matieres_admin(request)
    body = await request.json()
    of_id = body.get("of_id")
    if not isinstance(of_id, int):
        raise HTTPException(400, "of_id (entier) requis.")

    # Import local : of_import.py n'a pas à connaître Besoins matières, et un
    # import au niveau module créerait un cycle le jour où l'inverse arrivera.
    from app.routers.of_import import (
        _promote_of_link, _invalidate_pending_count_cache,
    )

    qui = (user.get("nom") or user.get("email") or "besoins_matieres")
    with get_db() as conn:
        _dossier_ou_404(conn, planning_id)
        oi = conn.execute(
            "SELECT id, of_numero FROM of_imports WHERE id=?", (of_id,)
        ).fetchone()
        if not oi:
            raise HTTPException(404, "OF introuvable.")
        # Un OF déjà produit ne se réutilise pas (22/11/2026).
        from app.routers.of_planning import verifier_reutilisable
        verifier_reutilisable(conn, [of_id], planning_id)
        _promote_of_link(conn, planning_id, of_id, qui)
        # Rattachement décidé par un humain : l'auto-link ne doit plus le défaire.
        try:
            conn.execute(
                "UPDATE planning_entries SET of_link_user_managed=1 WHERE id=?",
                (planning_id,),
            )
        except Exception:
            pass  # colonne absente sur une base ancienne : le lien reste valide
        conn.commit()
    # Le dossier sort de la liste « sans OF » : le badge de MyProd doit suivre.
    _invalidate_pending_count_cache()
    return {"ok": True, "planning_id": planning_id, "of_id": of_id,
            "of_numero": oi["of_numero"]}


_VALIDATION_ROLES = frozenset({
    "superadmin", "direction",
    # La famille administration : c'est l'administration technique qui relit les
    # fiches et déstocke, elle doit pouvoir lever son propre blocage.
    "administration", "administration_technique", "administration_ventes",
})


def _require_validation_docs(request: Request) -> dict:
    user = require_stock_write(request)
    if user.get("role") not in _VALIDATION_ROLES:
        raise HTTPException(403, "Validation réservée à la Direction et à l'Administration.")
    return user


async def _basculer_validation(request: Request, table: str, doc_id: int, libelle: str):
    """Valide ou dévalide un document. Body : { valide: true|false }.

    La validation porte un nom et une date : une case cochée sans auteur ne
    veut rien dire le jour où le stock est faux et qu'on cherche pourquoi.
    """
    user = _require_validation_docs(request)
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    valide = 1 if bool((body or {}).get("valide", True)) else 0
    qui = (user.get("nom") or user.get("email") or "").strip() or None
    with get_db() as conn:
        row = conn.execute(f"SELECT id FROM {table} WHERE id=?", (doc_id,)).fetchone()
        if not row:
            raise HTTPException(404, f"{libelle} introuvable.")
        conn.execute(
            f"UPDATE {table} SET valide=?, valide_par=?, "
            f"valide_at=strftime('%Y-%m-%dT%H:%M:%S','now','localtime') WHERE id=?",
            (valide, qui if valide else None, doc_id),
        )
        conn.commit()
    return {"ok": True, "valide": valide, "valide_par": qui if valide else None}


@router.post("/api/stock/besoins-matieres/of/{of_id}/validation")
async def valider_of(of_id: int, request: Request):
    """Valide (ou dévalide) un ordre de fabrication."""
    return await _basculer_validation(request, "of_imports", of_id, "OF")


@router.post("/api/stock/besoins-matieres/fiche/{fiche_id}/validation")
async def valider_fiche(fiche_id: int, request: Request):
    """Valide (ou dévalide) une fiche technique."""
    return await _basculer_validation(request, "fiches_techniques", fiche_id, "Fiche technique")


def _historique(request: Request, table: str, doc_id: int, libelle: str) -> dict:
    """Ce qui a changé sur un document, et depuis quelle source.

    C'est la contrepartie du verrou : demander une relecture n'a de sens que si
    le relecteur peut voir CE QUI a bougé depuis la dernière. Sinon il revalide
    au jugé, et la case redevient une formalité.

    Lecture seule, et ouverte à tous ceux qui voient déjà le tableau Besoins
    matières : comprendre pourquoi un déstockage est bloqué ne demande pas le
    droit de le débloquer.
    """
    require_stock_matieres_admin(request)
    with get_db() as conn:
        row = conn.execute(
            f"SELECT id, COALESCE(valide,0) AS valide, valide_par, valide_at, "
            f"invalide_at, invalide_motif FROM {table} WHERE id=?", (doc_id,)
        ).fetchone()
        if not row:
            raise HTTPException(404, f"{libelle} introuvable.")
        lignes = historique_document(conn, table, doc_id)
    # Les changements postérieurs à la dernière validation sont ceux qui
    # restent à relire. Les autres sont déjà couverts par la case cochée.
    depuis = (row["valide_at"] or "") if row["valide"] else ""
    for li in lignes:
        li["depuis_validation"] = bool(depuis) and str(li["at"] or "") > depuis
    return {
        "document": dict(row),
        "historique": lignes,
        "a_relire": [li for li in lignes if li["depuis_validation"]],
    }


# Nombre minimal de mois mesurés pour qu'une droite de tendance soit tracée.
# En dessous, deux ou trois points suffisent à dessiner n'importe quelle pente,
# et l'écran afficherait une prévision qui ne décrit que le bruit.
_TEND_MIN_POINTS = 5


def _regression(points: list) -> Optional[tuple]:
    """Moindres carrés ordinaires sur une liste de (x, y).

    Retourne (pente, ordonnée, r2) ou None si l'ajustement n'a pas de sens.

    Le r² est renvoyé sans être filtré ici : un r² bas ne disqualifie pas la
    droite, il dit que la PENTE n'est pas significative. La régression dégénère
    alors en horizontale à la moyenne — « pas de tendance, attends-toi au
    niveau habituel » — ce qui reste une information juste. C'est à l'écran de
    dire l'incertitude, pas au calcul de la cacher en refusant de répondre.
    """
    n = len(points)
    if n < 2:
        return None
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    sxx = sum((p[0] - mx) ** 2 for p in points)
    if sxx <= 0:
        return None  # tous les x confondus : aucune pente définissable
    pente = sum((p[0] - mx) * (p[1] - my) for p in points) / sxx
    ordonnee = my - pente * mx
    sst = sum((p[1] - my) ** 2 for p in points)
    ssr = sum((p[1] - (pente * p[0] + ordonnee)) ** 2 for p in points)
    r2 = (1 - ssr / sst) if sst > 0 else 1.0
    return pente, ordonnee, r2


# Nombre de mois révolus qui définissent le « niveau récent » — la base que la
# saisonnalité vient ensuite moduler. Six : assez pour qu'un mois creux ou un
# gros marché isolé ne fasse pas la projection à lui seul, assez court pour
# qu'un changement de régime d'activité s'y voie en un semestre.
_TEND_RECENTS_MOIS = 6

# Fourchette plausible de jours ouvrés dans un mois complet. Sert de garde-fou :
# en dessous, on considère que le mois a bien été amputé (fermeture d'usine) ;
# au-dessus de 26 la donnée est douteuse et on préfère ne pas normaliser.
_JOURS_MOIS_MAX = 26


def _jours_ouvres(conn, mois_liste: list) -> dict:
    """Nombre de jours réellement travaillés par mois, d'après le planning.

    Pourquoi c'est indispensable ici : l'usine ferme en août. Sans correction,
    un août à 9 jours ouvrés se compare à un juillet à 22 comme si les deux
    mesuraient la même chose. La moyenne mobile étale alors le creux sur juillet
    et septembre, et la tendance annonce un ralentissement là où il n'y a qu'un
    calendrier.

    Un jour compte comme ouvré dès qu'AU MOINS UNE machine tourne — c'est la
    définition d'une usine ouverte. Les règles suivent celles du planning
    (`list_day_work`) : dimanche fermé ; samedi ouvert seulement sur exception
    explicite ou `planning_config.samedi_travaille` ; lundi à vendredi ouverts
    sauf jour off (`planning_holidays`) ou exception à 0.

    Best-effort : sur une base où ces tables sont vides, tous les jours de
    semaine ressortent ouvrés et la normalisation devient neutre. C'est une
    dégradation silencieuse mais sans dommage — le comportement d'avant.
    """
    if not mois_liste:
        return {}
    debut, fin = f"{min(mois_liste)}-01", f"{max(mois_liste)}-31"
    try:
        machines = [int(r["id"]) for r in
                    conn.execute("SELECT id FROM machines").fetchall()]
        if not machines:
            return {}
        off: dict = {}
        for r in conn.execute(
            "SELECT machine_id, date FROM planning_holidays "
            "WHERE COALESCE(is_off,1)=1 AND date>=? AND date<=?", (debut, fin)
        ).fetchall():
            off.setdefault(str(r["date"]), set()).add(int(r["machine_id"]))
        explicite: dict = {}
        for r in conn.execute(
            "SELECT machine_id, date, is_worked FROM planning_day_worked "
            "WHERE date>=? AND date<=?", (debut, fin)
        ).fetchall():
            explicite.setdefault(str(r["date"]), {})[int(r["machine_id"])] = \
                int(r["is_worked"] or 0)
        sam_cfg: dict = {}
        for r in conn.execute(
            "SELECT machine_id, semaine, samedi_travaille FROM planning_config"
        ).fetchall():
            if int(r["samedi_travaille"] or 0) == 1:
                sam_cfg.setdefault(str(r["semaine"]), set()).add(int(r["machine_id"]))
    except Exception:
        logger.exception("[besoins] jours ouvrés illisibles — la tendance ne "
                         "sera pas corrigée des fermetures d'usine.")
        return {}

    out: dict = {}
    for mois in mois_liste:
        an, mo = int(mois[:4]), int(mois[5:7])
        d = date(an, mo, 1)
        n = 0
        while d.month == mo:
            cle = d.isoformat()
            ex = explicite.get(cle, {})
            if d.weekday() == 6:
                ouvertes = 0
            elif d.weekday() == 5:
                sem = f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}"
                par_cfg = sam_cfg.get(sem, set())
                ouvertes = sum(
                    1 for m in machines
                    if ex.get(m, 1 if m in par_cfg else 0) == 1
                    and m not in off.get(cle, ())
                )
            else:
                ouvertes = sum(
                    1 for m in machines
                    if ex.get(m, 1) == 1 and m not in off.get(cle, ())
                )
            if ouvertes > 0:
                n += 1
            d += timedelta(days=1)
        out[mois] = n
    return out


def _tendance(par_mois: dict, tous_mois: list, mois_courant: str,
              documentes: set, jours: Optional[dict] = None) -> Optional[dict]:
    """Prévision des mois À VENIR. Rien n'est tracé sur les mois révolus.

    Une prévision ne se dessine que là où l'on ne sait pas encore. Sur un mois
    passé, le chiffre est connu : la courbe pleine EST la réponse, et poser une
    seconde courbe à côté ne fait qu'inviter à comparer une mesure à un lissage
    de cette même mesure. C'est la question qu'on s'est posée le 31/08/2026
    devant un écart sur un mois échu — écart qui n'était que la moyenne mobile
    faisant son travail. On a retiré la moitié qui n'apprenait rien.

    Ce qui reste : le **niveau récent** (médiane des six derniers mois mesurés)
    multiplié par le **coefficient saisonnier** du mois visé. Le coefficient
    vient de N-1 — ce que ce mois-là pesait, rapporté à la moyenne de son
    année. Un mois qui valait 1,3 fois la moyenne l'an dernier est projeté à
    1,3 fois le niveau d'aujourd'hui. La courbe ondule donc avec les saisons au
    lieu de monter en ligne droite.

    Une DROITE de régression a été essayée avant tout ça, et écartée : sur
    douze points sa pente était portée par le seul pic de juillet, elle
    imposait une progression constante à une activité qui va par à-coups de
    marchés, et elle jetait au passage la saisonnalité.

    Les mois à venir ne servent JAMAIS à construire la prévision : ils sont
    incomplets par construction — le carnet ne s'est pas encore rempli — et les
    inclure la ferait plonger pour une raison purement comptable. L'écart entre
    la courbe pleine (engagé) et la prévision (attendu) reste donc lisible pour
    ce qu'il est : ce qui reste à commander.

    Limite à connaître : un seul cycle annuel ne permet pas de distinguer un
    coefficient saisonnier d'un accident de l'an dernier. Un mois exceptionnel
    en N-1 se rejoue en N. `saison_n` dit sur combien de mois le coefficient
    s'appuie, pour que l'écran puisse en tenir compte.
    """
    mesures = {m: par_mois[m]["q"] for m in tous_mois
               if m < mois_courant and m in documentes and m in par_mois}
    if len(mesures) < _TEND_MIN_POINTS:
        return None

    # ── Correction du calendrier ──
    # Tout le calcul se fait PAR JOUR OUVRÉ, puis se reconvertit en mois. Un
    # août à 9 jours et un juillet à 22 deviennent alors comparables, le niveau
    # récent cesse d'être tiré vers le bas par une fermeture d'usine, et la
    # projection d'un août à venir tient compte de SES jours à lui — pas de
    # ceux d'août dernier, si la fermeture a changé de durée.
    jours = jours or {}
    def _jn(m):
        n = jours.get(m)
        return n if isinstance(n, int) and 0 < n <= _JOURS_MOIS_MAX else None
    corrige = any(_jn(m) for m in mesures)
    def _vers_jour(m, v):
        n = _jn(m)
        return (v / n) if (corrige and n) else v
    def _vers_mois(m, v):
        n = _jn(m)
        return (v * n) if (corrige and n) else v

    # ── Niveau récent : la base de la projection ──
    # Une MÉDIANE des derniers mois mesurés, pas leur moyenne : un mois
    # exceptionnel ne doit pas relever à lui seul toute la projection.
    recents = [_vers_jour(m, mesures[m]) for m in sorted(mesures)[-_TEND_RECENTS_MOIS:]]
    niveau_jour = statistics.median(recents) if recents else 0.0

    # Base du coefficient saisonnier, elle aussi par jour ouvré : sinon le
    # coefficient d'août mélangerait la saison et la fermeture, et la
    # multiplication par les jours d'août la compterait une seconde fois.
    par_jour = [_vers_jour(m, v) for m, v in mesures.items()]
    base_n1 = (sum(par_jour) / len(par_jour)) if par_jour else 0.0

    valeurs, saison_n = [], 0
    for m in tous_mois:
        # Un mois révolu ne reçoit rien. Son chiffre est connu et déjà tracé :
        # une prévision par-dessus une mesure ne prévoit rien.
        if m < mois_courant:
            valeurs.append(None)
            continue
        an, mo = int(m[:4]), int(m[5:7])
        m12 = f"{an - 1:04d}-{mo:02d}"
        if base_n1 > 0 and m12 in mesures:
            coef = _vers_jour(m12, mesures[m12]) / base_n1
            saison_n += 1
            valeurs.append(round(max(0.0, _vers_mois(m, niveau_jour * coef)), 2))
        else:
            # Aucun repère saisonnier pour ce mois : le niveau récent, à plat.
            # Dire « comme d'habitude » est plus honnête qu'inventer une saison.
            valeurs.append(round(max(0.0, _vers_mois(m, niveau_jour)), 2))

    return {"niveau": round(_vers_mois(mois_courant, niveau_jour), 2),
            "n": len(mesures), "saison_n": saison_n,
            "recents": _TEND_RECENTS_MOIS, "calendrier": bool(corrige),
            "valeurs": valeurs}


def _mois_glissants(depuis: date, avant: int, apres: int) -> list:
    """Liste 'AAAA-MM' de M-avant à M+apres, mois courant compris."""
    an, mo = depuis.year, depuis.month - avant
    an += (mo - 1) // 12
    mo = (mo - 1) % 12 + 1
    out = []
    for _ in range(avant + 1 + apres):
        out.append(f"{an:04d}-{mo:02d}")
        mo += 1
        if mo > 12:
            mo, an = 1, an + 1
    return out


def _agreger_of_orphelins(conn, debut: Optional[str] = None,
                          axe: str = "livraison") -> tuple:
    """Même agrégat que `agreger_carnet`, mais sur les OF sans dossier planning.

    Retourne (cumul, vus) au format de `agreger_carnet` : (mois, matiere_id,
    kind) → { q, unite, inc, ref, designation, source_value } et l'ensemble des
    identifiants d'OF vus par clé, pour ne pas compter deux fois un même OF qui
    porterait deux besoins de la même matière.
    """
    # Le tri par date est fait par `_load_of_orphelins`, avant le
    # rapprochement de fiche technique : c'est lui le poste de coût sur le
    # fond d'archive, pas le calcul du besoin.
    dossiers = _load_of_orphelins(conn, debut, axe)
    if not dossiers:
        return {}, {}
    mapping = _load_mapping(conn)
    perte = stock_config_float(conn, "mandrin_perte_coupe_pct")

    cumul: dict = {}
    vus: dict = {}
    for pe in dossiers:
        mois = _mois_of(pe, axe)
        if not mois:
            continue  # un OF sans date exploitable ne pèse sur aucun mois
        _matieres_depuis_of(pe)
        for b in _compute_besoins_dossier(pe, mapping, perte):
            cle = (mois, b.get("matiere_id"), b.get("kind"))
            agg = cumul.setdefault(cle, {
                "q": 0.0, "q_actif": 0.0, "unite": b.get("unite"), "inc": 0,
                "ref": b.get("matiere_ref"), "designation": b.get("matiere_designation"),
                "source_value": b.get("source_value"), "laizes": {},
            })
            vus.setdefault(cle, set()).add(pe["id"])
            sub = agg.setdefault("laizes", {}).setdefault(
                _laize_mm(b), {"q": 0.0, "q_actif": 0.0, "inc": 0, "ids": set()})
            sub["ids"].add(pe["id"])
            q = b.get("quantite")
            if q is None:
                agg["inc"] += 1
                sub["inc"] += 1
            else:
                agg["q"] += float(q)
                sub["q"] += float(q)
            if not agg["unite"]:
                agg["unite"] = b.get("unite")
    return cumul, vus


@router.get("/api/stock/besoins-matieres/tendance")
def besoins_tendance(request: Request):
    """Besoin par matière et par mois de livraison, sur une fenêtre glissante.

    Les trois autres vues répondent à « de quoi ai-je besoin » ; celle-ci
    répond à « quand ». C'est la question de l'acheteur : un besoin de frontal
    étalé sur quatre mois ne se commande pas comme le même volume concentré
    sur trois semaines.

    La fenêtre par défaut est 12 mois passés + le mois courant + 6 mois à
    venir. Le passé n'est pas décoratif : c'est la seule référence disponible
    pour juger si un mois à venir est plein ou creux. Sans lui, un carnet qui
    ne s'est pas encore rempli et une baisse d'activité ont exactement la même
    allure.

    Deux sources, strictement complémentaires :

    - le planning (`planning_entries`, tous statuts) pour ce qu'il porte
      encore — l'essentiel du futur et les derniers mois écoulés ;
    - les OF scannés qu'aucun dossier du planning ne porte plus
      (`of_imports`), datés par leur délai client, pour les mois plus anciens.

    Le mois d'une ligne est celui de la LIVRAISON, pas de la production : c'est
    l'engagement client qui fixe la date à laquelle la matière doit être là.
    """
    require_stock_matieres_admin(request)

    def _q(nom, defaut, mini, maxi):
        try:
            return max(mini, min(maxi, int(request.query_params.get(nom) or defaut)))
        except (TypeError, ValueError):
            return defaut

    # `mois` reste accepté pour ne pas casser un lien ou un signet existant :
    # il ne pilotait que l'horizon futur, il continue de ne piloter que lui.
    # 12 mois révolus + le mois courant + 5 à venir = 18 colonnes.
    futur = _q("futur", _q("mois", 6, 2, 18) - 1, 1, 24)
    passe = _q("passe", 12, 0, 36)
    # L'axe de temps. Défaut PRODUCTION : cet écran sert à acheter, et la
    # matière doit être en stock avant que le dossier passe en machine — pas
    # le jour où le client est livré. L'axe livraison reste accessible : c'est
    # lui qui répond à « quand ai-je promis », et c'est aussi ce qui permet de
    # confronter l'écran à un relevé de consommations, qui date les sorties.
    axe = (request.query_params.get("axe") or "production").strip().lower()
    if axe not in ("production", "livraison"):
        axe = "production"
    horizon = futur + 1
    kind_filtre = (request.query_params.get("kind") or "").strip() or None

    # ── Sélection : quelles références, quelles laizes ────────────────────────
    # Vingt matières sur dix-huit mois font vingt courbes et six cartes. C'est
    # lisible pour surveiller l'ensemble, inutilisable pour préparer UNE
    # commande. La sélection ne change aucun calcul : elle restreint ce qui est
    # rendu, et le catalogue renvoyé à côté reste, lui, complet — sinon
    # l'écran ne saurait plus proposer ce qui a été désélectionné.
    def _liste(nom):
        brut = (request.query_params.get(nom) or "").strip()
        return [x.strip() for x in brut.split(",") if x.strip()] if brut else []

    refs_filtre = set()
    for x in _liste("refs"):
        if x.lower() in ("na", "none", "null", "0"):
            refs_filtre.add(None)
        else:
            try:
                refs_filtre.add(int(x))
            except ValueError:
                continue
    laizes_filtre = set()
    for x in _liste("laizes"):
        try:
            laizes_filtre.add(int(round(float(x.replace(",", ".")))))
        except ValueError:
            continue
    # Une laize par courbe plutôt qu'une matière par courbe. Sans ce mode, deux
    # laizes d'un même frontal restent additionnées : le total est juste, mais
    # on ne commande pas un total, on commande une laize.
    detail_laize = (request.query_params.get("detail") or "").strip().lower() == "laize"

    # Fenêtre glissante. Ce qui tombe avant est ignoré (trop vieux pour
    # éclairer une décision d'achat) ; ce qui tombe après est regroupé dans un
    # « au-delà » plutôt que tronqué en silence — un besoin oublié parce qu'il
    # sortait de la fenêtre serait pire qu'un besoin affiché en vrac.
    auj = date.today()
    mois_courant = f"{auj.year:04d}-{auj.month:02d}"
    tous_mois = _mois_glissants(auj, passe, futur)
    mois_passes = [m for m in tous_mois if m < mois_courant]
    mois_futurs = [m for m in tous_mois if m >= mois_courant]
    debut, borne = tous_mois[0], tous_mois[-1]
    AU_DELA = "au-dela"

    # Douze mois de plus EN AMONT de la fenêtre affichée. Ils ne sont pas
    # dessinés : ils servent uniquement à ce que chaque colonne dispose de son
    # même-mois-un-an-plus-tôt. Sans eux, les premières colonnes n'auraient
    # aucune comparaison — et le repère disparaîtrait précisément là où l'on
    # regarde le plus, quand la fenêtre est courte.
    debut_calcul = _mois_glissants(auj, passe + 12, futur)[0]
    def _un_an_avant(m):
        if m == AU_DELA:
            return None
        an, mo = int(m[:4]), int(m[5:7])
        return f"{an - 1:04d}-{mo:02d}"

    with get_db() as conn:
        cumul, vus, vus_actifs, dossiers = agreger_carnet(conn, axe)
        cumul_of, vus_of = _agreger_of_orphelins(conn, debut_calcul, axe)
        couv = couverture_carnet(conn)
        # Une seule lecture du calendrier pour toutes les matières : c'est la
        # même usine qui ferme, quelle que soit la ligne du tableau.
        jours_ouvres = _jours_ouvres(conn, tous_mois)

    # Une seule fusion des deux sources : le reste du calcul ne sait plus d'où
    # vient une ligne, et ne peut donc pas les traiter différemment par erreur.
    # `origines` garde la trace par mois, pour que l'écran puisse dire « ce
    # mois-là vient des OF scannés » sans que ça change un seul chiffre.
    origines: dict = {}
    for src, (c, v) in (("planning", (cumul, vus)), ("of", (cumul_of, vus_of))):
        for (mois, _mid, _kind) in c:
            origines.setdefault(mois, set()).add(src)

    # Le catalogue de ce qu'on PEUT sélectionner, construit sur l'agrégat
    # complet : il ne rétrécit pas quand l'utilisateur filtre, sinon
    # désélectionner deviendrait impossible.
    catalogue: dict = {}

    lignes: dict = {}
    passe_total = 0.0
    hors_fenetre = 0.0
    for src_cumul, src_vus in ((cumul, vus), (cumul_of, vus_of)):
        for (mois, mid, kind), agg in src_cumul.items():
            if kind_filtre and kind != kind_filtre:
                continue
            libelle = (agg.get("ref") or agg.get("designation")
                       or agg.get("source_value") or "Non associée")
            # Un besoin sans laize connue tombe dans la clé `None` : c'est le
            # cas normal des mandrins, cartons et palettes, et le cas anormal
            # d'une bobine dont ni l'OF ni la fiche ne donnent la laize.
            parts = agg.get("laizes") or {
                None: {"q": agg["q"], "q_actif": agg.get("q_actif", 0.0),
                       "inc": agg["inc"], "ids": set()}
            }
            cat = catalogue.setdefault((mid, kind), {
                "cle": ("na" if mid is None else str(mid)) + "|" + kind,
                "matiere_id": mid, "kind": kind, "libelle": libelle,
                "designation": agg.get("designation"), "unite": agg.get("unite"),
                "laizes": set(), "total": 0.0,
            })
            for lz in parts:
                if lz is not None:
                    cat["laizes"].add(lz)
            if debut <= mois <= borne:
                cat["total"] += agg["q"]

            if refs_filtre and mid not in refs_filtre:
                continue

            for lz, sub in parts.items():
                # Le filtre de laize ne concerne QUE les bobines. Un mandrin
                # ou un carton retenu explicitement doit rester à l'écran : il
                # n'a pas de laize, et le faire disparaître parce qu'on a
                # choisi une laize pour le frontal serait incompréhensible.
                if laizes_filtre and kind in _KINDS_BOBINE and lz not in laizes_filtre:
                    continue
                q_lz = float(sub.get("q") or 0.0)
                if mois < debut_calcul:
                    # Trop vieux même pour servir de comparaison, mais un
                    # dossier encore actif sur un mois échu est un retard : il
                    # reste compté.
                    hors_fenetre += q_lz
                    passe_total += float(sub.get("q_actif") or 0.0)
                    continue
                # Le retard : ce qui reste à produire sur un mois déjà échu.
                # Compté sur le planning seul — un OF sorti du planning n'a
                # plus de reste.
                if mois < mois_courant:
                    passe_total += float(sub.get("q_actif") or 0.0)
                # Les douze mois d'amorce ne sont ni une colonne ni un total :
                # ils n'existent que pour être lus comme « l'an dernier ».
                amorce = mois < debut
                col = mois if mois <= borne else AU_DELA
                cle = (mid, kind, lz if detail_laize else None)
                li = lignes.setdefault(cle, {
                    "matiere_id": mid,
                    "libelle": libelle + (
                        f" · {lz} mm" if (detail_laize and lz is not None)
                        else (" · laize inconnue" if detail_laize and kind in _KINDS_BOBINE
                              else "")),
                    "designation": agg.get("designation"),
                    "kind": kind,
                    "laize_mm": lz if detail_laize else None,
                    "unite": agg.get("unite"),
                    "par_mois": {},
                    "total": 0.0,
                    "total_futur": 0.0,
                    "total_au_dela": 0.0,
                    "dossiers": set(),
                    "incalculables": 0,
                })
                ids = sub.get("ids") or src_vus.get((mois, mid, kind), set())
                cell = li["par_mois"].setdefault(
                    col, {"q": 0.0, "dossiers": 0, "inc": 0, "_ids": set()})
                cell["q"] += q_lz
                # Les identifiants, pas leur nombre : sans détail par laize, un
                # dossier qui demande deux laizes du même frontal le même mois
                # compterait deux fois. Le décompte se fait à la sortie, sur
                # l'ensemble — c'est le même dossier.
                cell.setdefault("_ids", set()).update(ids)
                cell["dossiers"] = len(cell["_ids"])
                cell["inc"] += int(sub.get("inc") or 0)
                if amorce:
                    # Lisible comme comparaison, invisible dans les totaux :
                    # ces mois sont hors de la période que l'écran couvre.
                    continue
                li["total"] += q_lz
                # `total_futur` s'arrête à la borne de la fenêtre, et le reste
                # est compté à part. L'écran affiche les deux côte à côte : si
                # le premier contenait le second, le lecteur additionnerait
                # deux fois la même matière.
                if col == AU_DELA:
                    li["total_au_dela"] += q_lz
                elif mois >= mois_courant:
                    li["total_futur"] += q_lz
                li["dossiers"] |= set(ids)
                li["incalculables"] += int(sub.get("inc") or 0)

    colonnes = tous_mois + [AU_DELA]
    # Un mois est « documenté » dès qu'une source en parle. Un mois muet n'est
    # pas un mois à zéro, et sa valeur ne doit servir de comparaison à rien.
    documentes = set(origines)
    out = []
    for li in lignes.values():
        serie = []
        for c in colonnes:
            # `_ids` reste dans l'agrégat, jamais dans la réponse : c'est un
            # ensemble d'identifiants, ni sérialisable en JSON ni utile à
            # l'écran, qui n'a besoin que de leur nombre.
            p = {"mois": c, "passe": c < mois_courant and c != AU_DELA,
                 **{k: v for k, v in
                    li["par_mois"].get(c, {"q": 0.0, "dossiers": 0, "inc": 0}).items()
                    if k != "_ids"}}
            # Le même mois un an plus tôt. `None` — et non zéro — quand ce
            # mois-là n'est documenté par aucune source : l'écran doit pouvoir
            # taire la comparaison plutôt que d'afficher une chute de 100 %
            # qui ne dirait rien d'autre que « on ne sait pas ».
            m12 = _un_an_avant(c)
            p["ref_an"] = (li["par_mois"].get(m12, {}).get("q", 0.0)
                           if m12 and m12 in documentes else None)
            serie.append(p)
        # Le niveau habituel : la MÉDIANE des mois révolus et documentés de la
        # fenêtre. Médiane et non moyenne — un seul gros marché suffirait à
        # tirer une moyenne vers le haut et à faire passer tous les autres mois
        # pour creux.
        revolus = sorted(
            li["par_mois"][m]["q"] for m in tous_mois
            if m < mois_courant and m in documentes and m in li["par_mois"]
        )
        niveau = (statistics.median(revolus) if revolus else None)
        # La tendance, ajustée sur les mois révolus et prolongée sur toute la
        # fenêtre. Attachée point par point à la série pour que l'écran n'ait
        # aucun calcul à refaire — et donc aucune occasion de diverger.
        tend = _tendance(li["par_mois"], tous_mois, mois_courant, documentes,
                         jours_ouvres)
        if tend:
            for i, c in enumerate(colonnes):
                serie[i]["tend"] = (tend["valeurs"][i]
                                    if i < len(tend["valeurs"]) else None)
        else:
            for p in serie:
                p["tend"] = None
        out.append({
            **{k: v for k, v in li.items() if k not in ("par_mois", "dossiers")},
            "niveau": round(niveau, 2) if niveau is not None else None,
            "niveau_n": len(revolus),
            "tend_n": tend["n"] if tend else None,
            "tend_saison_n": tend["saison_n"] if tend else None,
            "tend_calendrier": tend["calendrier"] if tend else None,
            "serie": serie,
            "max": max((p["q"] for p in serie), default=0.0),
            "nb_dossiers": len(li["dossiers"]),
            "non_associee": li["matiere_id"] is None,
        })
    # Le poids à venir d'abord : c'est ce qui reste à commander qui classe la
    # liste, pas le volume déjà livré. À égalité, le total sur la fenêtre.
    out.sort(key=lambda l: (l["kind"], -l["total_futur"], -l["total"]))

    # Regroupement par catégorie de matière, fait ici plutôt que dans l'écran :
    # l'ordre des catégories et le libellé de chacune sont les mêmes partout
    # dans MyStock, et les dupliquer côté navigateur garantirait qu'ils
    # finissent par diverger.
    cat_libelles = {"support": "Frontal", "glassine": "Glassine",
                    "adhesif": "Adhésif", "mandrin": "Mandrins",
                    "carton": "Cartons", "palette": "Palettes"}

    # « Frontal » recouvre des matières qui ne se comparent pas et ne
    # s'achètent pas ensemble : un thermique et un synthétique n'ont ni le même
    # fournisseur, ni le même délai, ni le même prix. Douze courbes dans une
    # seule carte demandaient au lecteur de faire ce tri de tête.
    #
    # La sous-section vient de `matieres_premieres.sous_section`, le champ que
    # MyStock utilise déjà pour classer les frontaux — pas d'une liste inventée
    # ici, qui divergerait du jour où quelqu'un ajoute une famille.
    #
    # Repli assumé : si AUCUNE matière n'est classée, on ne scinde rien. Une
    # carte unique « Frontal — non classé » serait un écran cassé là où l'ancien
    # marchait ; le découpage n'apparaît que s'il a de quoi être utile.
    KINDS_A_SCINDER = ("support",)
    sous_sections: dict = {}
    try:
        with get_db() as conn:
            sous_sections = {
                r["id"]: (r["sous_section"] or "").strip()
                for r in conn.execute(
                    "SELECT id, sous_section FROM matieres_premieres"
                ).fetchall()
            }
    except Exception:
        logger.exception("[besoins] sous-sections illisibles — la vue Tendance "
                         "gardera une carte Frontal unique.")

    def _classe(l):
        """(clé de carte, libellé) pour une ligne de besoin."""
        base = cat_libelles.get(l["kind"], l["kind"])
        if l["kind"] not in KINDS_A_SCINDER:
            return l["kind"], base
        ss = (sous_sections.get(l.get("matiere_id")) or "").strip()
        if not ss:
            return f"{l['kind']}:", f"{base} — non classé"
        return f"{l['kind']}:{ss.lower()}", ss

    scindables = {l["kind"] for l in out} & set(KINDS_A_SCINDER)
    for k in list(scindables):
        classes = {(sous_sections.get(l.get("matiere_id")) or "").strip()
                   for l in out if l["kind"] == k}
        if not any(classes):
            KINDS_A_SCINDER = tuple(x for x in KINDS_A_SCINDER if x != k)

    cats: dict = {}
    for l in out:
        cle_cat, libelle_cat = _classe(l)
        l["sous_section"] = (sous_sections.get(l.get("matiere_id")) or "").strip() or None
        c = cats.setdefault(cle_cat, {
            "kind": cle_cat,
            "kind_base": l["kind"],
            "libelle": libelle_cat,
            "unite": l.get("unite"),
            "total": 0.0, "total_futur": 0.0, "total_au_dela": 0.0,
            "nb_matieres": 0, "incalculables": 0,
            "lignes": [],
        })
        c["total"] += l["total"]
        c["total_futur"] += l["total_futur"]
        c["total_au_dela"] += l["total_au_dela"]
        c["incalculables"] += l["incalculables"]
        # Le rang dans la catégorie, figé ici. C'est lui qui choisira la teinte
        # de la courbe : une couleur assignée sur la position dans une liste
        # filtrée changerait à chaque caractère tapé dans la recherche, et une
        # matière ne serait plus reconnaissable d'un écran à l'autre.
        l["rang"] = c["nb_matieres"]
        c["nb_matieres"] += 1
        c["lignes"].append(l)
        if not c["unite"]:
            c["unite"] = l.get("unite")
    # L'ordre des natures d'abord (frontal, glassine, adhésif…), puis le poids
    # à venir entre sous-sections d'une même nature : dans « Frontal », le
    # thermique passe devant le synthétique s'il pèse plus, sans quoi l'ordre
    # serait alphabétique et n'apprendrait rien.
    ordre = list(_KINDS)
    categories = sorted(
        cats.values(),
        key=lambda c: (ordre.index(c["kind_base"]) if c["kind_base"] in ordre else 99,
                       -c["total_futur"], c["libelle"].lower()))
    for c in categories:
        c["total"] = round(c["total"], 2)
        c["total_futur"] = round(c["total_futur"], 2)
        c["total_au_dela"] = round(c["total_au_dela"], 2)
        # Le niveau habituel de la catégorie se calcule sur SES totaux
        # mensuels, pas en additionnant les médianes de ses matières : la
        # somme des médianes n'est pas la médiane de la somme, et l'écart
        # grandit avec le nombre de matières.
        par_mois_cat: dict = {}
        for l in c["lignes"]:
            for p in l["serie"]:
                if p["mois"] in documentes and p["mois"] < mois_courant \
                        and p["mois"] != AU_DELA:
                    par_mois_cat[p["mois"]] = par_mois_cat.get(p["mois"], 0.0) + p["q"]
        vals = sorted(v for m, v in par_mois_cat.items() if m in tous_mois)
        c["niveau"] = round(statistics.median(vals), 2) if vals else None
        c["niveau_n"] = len(vals)

        # La tendance de la catégorie, ajustée sur SES totaux mensuels. Elle
        # sert l'en-tête, qui raisonne au niveau où l'on décide d'acheter.
        # `_tendance` attend la même forme que `par_mois` d'une ligne.
        tend_cat = _tendance({m: {"q": v} for m, v in par_mois_cat.items()},
                             tous_mois, mois_courant, documentes, jours_ouvres)
        c["tend_n"] = tend_cat["n"] if tend_cat else None
        c["tend_saison_n"] = tend_cat["saison_n"] if tend_cat else None
        c["tend_calendrier"] = tend_cat["calendrier"] if tend_cat else None
        # L'écart entre le niveau récent et le niveau habituel de la fenêtre,
        # en pourcentage. Remplace la pente de l'ancienne droite : il n'y a
        # plus de pente unique à afficher, la courbe ondule. Ce que l'acheteur
        # veut savoir tient dans « on tourne 12 % au-dessus de l'habitude ».
        c["tend_pct"] = (round(100.0 * (tend_cat["niveau"] - c["niveau"])
                               / c["niveau"], 1)
                         if tend_cat and c.get("niveau") else None)

    return {
        "colonnes": colonnes,
        "mois": mois_futurs,
        "mois_passes": mois_passes,
        "mois_courant": mois_courant,
        "horizon": horizon,
        "passe": passe,
        "futur": futur,
        "lignes": out,
        "categories": categories,
        # D'où vient chaque mois. Sert uniquement à l'affichage : un mois que
        # seuls les OF documentent se lit autrement qu'un mois planifié.
        "origines": {m: sorted(s) for m, s in origines.items() if m in tous_mois},
        # Les jours réellement ouvrés par mois. Exposés pour que l'écran
        # puisse expliquer un creux d'août par le calendrier plutôt que de
        # laisser croire à un effondrement d'activité.
        "axe": axe,
        # Le catalogue des références sélectionnables et, pour chacune, les
        # laizes réellement demandées sur la fenêtre. C'est ce que le
        # sélecteur affiche — il n'invente aucune laize et n'en oublie aucune.
        "references": sorted(
            [
                {**{k: v for k, v in c.items() if k != "laizes"},
                 "laizes": sorted(c["laizes"]),
                 "total": round(c["total"], 2)}
                for c in catalogue.values()
            ],
            key=lambda c: (c["kind"], -c["total"], (c["libelle"] or "").lower()),
        ),
        "selection": {
            "refs": sorted(("na" if r is None else str(r)) for r in refs_filtre),
            "laizes": sorted(laizes_filtre),
            "detail": "laize" if detail_laize else "",
        },
        "jours_ouvres": jours_ouvres,
        "hors_fenetre": round(hors_fenetre, 2),
        "reste_sur_mois_echus": round(passe_total, 2),
        # Tant que la série de photos est trop courte, l'écran ne doit pas
        # laisser croire qu'il montre une tendance mesurée dans le temps : il
        # montre l'état du carnet aujourd'hui, réparti par mois.
        "historique": couv,
    }


@router.get("/api/stock/besoins-matieres/fiches-incoherentes")
def fiches_incoherentes(request: Request):
    """Fiches techniques dont la géométrie ne boucle pas.

    Le nombre de fronts multiplié par la laize du module doit tenir dans la
    laize de la bobine. Quand ce n'est pas le cas, le besoin en frontal calculé
    depuis cette fiche est faux d'un facteur qu'on sait nommer — et c'est ce
    facteur qui classe la liste : une fiche qui surestime d'un facteur 18 se
    corrige avant une qui se trompe d'un front.

    Aucune correction automatique. Une fiche fausse se répare dans Access, à la
    source ; compenser en silence à chaque lecture cacherait le problème
    pendant que les commandes continuent de partir de travers.
    """
    require_stock_matieres_admin(request)
    with get_db() as conn:
        fiches = [dict(r) for r in conn.execute(_SQL_FT).fetchall()]
        # Combien de dossiers du planning s'appuient sur chaque fiche : une
        # fiche fausse mais inutilisée n'est pas une urgence.
        dossiers = _load_dossiers(conn, _SQL_PE.replace(
            "WHERE pe.statut IN ('attente', 'en_cours')", ""))
    usage: dict = {}
    for pe in dossiers:
        if pe.get("ft_id"):
            usage[pe["ft_id"]] = usage.get(pe["ft_id"], 0) + 1

    items, indeterminables = [], 0
    for ft in fiches:
        res = controler_fiche(ft)
        if res["verdict"] == "indeterminable":
            indeterminables += 1
            continue
        if res["verdict"] == "coherent":
            continue
        items.append({
            "fiche_id": ft["id"],
            "reference": ft.get("reference"),
            "machine": ft.get("machine"),
            "dossiers_concernes": usage.get(ft["id"], 0),
            "nb_front_retenu": res["retenu"],
            "nb_front_outil": res["nb_front_outil"],
            "nb_front_module": res["nb_front_declare_module"],
            "nb_front_geometrique": res["nb_front_geometrique"],
            "laize": res["laize_utile"],
            "mod_laize": res["mod_laize"],
            "facteur_erreur": res["facteur_erreur"],
            "message": res["message"],
        })
    # Impact d'abord : facteur d'erreur, puis nombre de dossiers qui en dépendent.
    items.sort(key=lambda i: (-(i["facteur_erreur"] or 0), -i["dossiers_concernes"]))
    return {
        "total_fiches": len(fiches),
        "incoherentes": len(items),
        "indeterminables": indeterminables,
        "items": items[:200],
    }


@router.get("/api/stock/besoins-matieres/carnet/couverture")
def carnet_couverture(request: Request):
    """Où en est l'accumulation des photos du carnet.

    Sert à répondre à une question simple et qu'on se posera forcément :
    « à partir de quand la prévision sera-t-elle calibrée ? ». Tant que
    `horizons_calibrables` est vide, aucun modèle fondé sur le remplissage du
    carnet ne peut être honnête — et il vaut mieux que l'écran le dise.
    """
    require_stock_matieres_admin(request)
    with get_db() as conn:
        return couverture_carnet(conn)


@router.post("/api/stock/besoins-matieres/carnet/capturer")
def carnet_capturer(request: Request):
    """Force la photo du jour (la recalcule si elle existe déjà)."""
    require_stock_matieres_admin(request)
    with get_db() as conn:
        res = capturer_carnet(conn, force=True)
        conn.commit()
    return res


@router.get("/api/stock/besoins-matieres/of/{of_id}/historique")
def historique_of(of_id: int, request: Request):
    """Changements de valeur d'un ordre de fabrication."""
    return _historique(request, "of_imports", of_id, "OF")


@router.get("/api/stock/besoins-matieres/fiche/{fiche_id}/historique")
def historique_fiche(fiche_id: int, request: Request):
    """Changements de valeur d'une fiche technique."""
    return _historique(request, "fiches_techniques", fiche_id, "Fiche technique")


@router.post("/api/stock/besoins-matieres/dossier/{planning_id}/rattacher-fiche")
async def rattacher_fiche(planning_id: int, request: Request):
    """Rapproche une fiche technique d'un dossier. Body : { fiche_id }.

    On aligne `ref_produit_norm` — la clé de jointure — sans toucher à
    `ref_produit`, le libellé que l'atelier lit sur le planning. Attention : une
    modification ultérieure de `ref_produit` recalcule la clé par trigger et
    défait ce rapprochement ; c'est le prix à payer pour ne pas réécrire le
    libellé du dossier dans le dos de l'utilisateur.
    """
    require_stock_matieres_admin(request)
    body = await request.json()
    fiche_id = body.get("fiche_id")
    if not isinstance(fiche_id, int):
        raise HTTPException(400, "fiche_id (entier) requis.")

    with get_db() as conn:
        _dossier_ou_404(conn, planning_id)
        ft = conn.execute(
            "SELECT id, reference, ref_produit_norm FROM fiches_techniques WHERE id=?",
            (fiche_id,),
        ).fetchone()
        if not ft:
            raise HTTPException(404, "Fiche technique introuvable.")
        norm = (ft["ref_produit_norm"] or "").strip()
        if not norm:
            raise HTTPException(
                400,
                "Cette fiche n'a pas de clé produit normalisée — corrigez sa "
                "référence dans MyProd avant de la rapprocher.",
            )
        conn.execute(
            "UPDATE planning_entries SET ref_produit_norm=? WHERE id=?",
            (norm, planning_id),
        )
        conn.commit()
    return {"ok": True, "planning_id": planning_id, "fiche_id": fiche_id,
            "reference": ft["reference"]}


# ═════════════════════════════════════════════════════════════════════════
# Déstockage de production
#
# ⚠ Débranché côté planning depuis le 03/09/2026 : le bouton « À destocker »
# ne fait à nouveau que basculer un statut (point gris sur la timeline). Les
# trois endpoints ci-dessous restent en place et fonctionnels, mais plus aucune
# page ne les appelle, le temps de revoir la méthode de gestion des stocks.
#
# Quand une production est réellement terminée, la matière consommée doit
# sortir du stock. Le bouton « À destocker » du planning ne changeait qu'un
# statut : le stock ne bougeait pas, il aurait fallu ressaisir chaque sortie à
# la main — donc personne ne le faisait.
#
# Le déstockage part du même calcul que Besoins matières, avec une différence
# de fond : on ne cherche plus ce qu'il faudra, mais ce qui a été consommé. Le
# métrage réellement produit (production_data) prime donc sur le théorique de
# l'OF, et les quantités sont exprimées dans l'unité de gestion du stock — en
# bobines, pas en mètres linéaires.
#
# Rien n'est bloquant : une matière non associée est listée et ignorée, un
# stock qui passe en négatif est signalé mais enregistré. La matière a été
# consommée ; refuser de l'écrire rendrait le stock plus faux, pas moins.
# ═════════════════════════════════════════════════════════════════════════


def _saisies_dossier(conn, no_dossier: str) -> list:
    """Saisies d'atelier du dossier, dans l'ordre chronologique.

    Mêmes colonnes que la fiche dossier du planning (`production-stats`) : le
    métrage se calcule par le même code, sur les mêmes lignes.
    """
    rows = conn.execute(
        """SELECT id, operateur, date_operation, operation, operation_code,
                  operation_category, machine, no_dossier, client, designation,
                  quantite_a_traiter, quantite_traitee, commentaire, fin_dossier,
                  COALESCE(metrage_total_debut, metrage_prevu) AS metrage_prevu,
                  COALESCE(metrage_total_fin, metrage_reel)   AS metrage_reel
           FROM production_data
           WHERE TRIM(no_dossier) = TRIM(?)
             AND COALESCE(est_annule, 0) = 0
           ORDER BY date_operation, id""",
        (no_dossier,),
    ).fetchall()
    return [dict(r) for r in rows]


def _minutes_de_marche(rows: list) -> float:
    """Durée cumulée des passages machine : de chaque début (01) à sa fin (89).

    Sans passage complet, l'écart entre la première et la dernière saisie.
    """
    def _dt(v):
        try:
            return datetime.fromisoformat(str(v)[:19])
        except (TypeError, ValueError):
            return None
    total, debut = 0.0, None
    dates = [d for d in (_dt(r.get("date_operation")) for r in rows) if d]
    for r in rows:
        d = _dt(r.get("date_operation"))
        code = str(r.get("operation_code") or "").strip()
        if not d:
            continue
        if code == "01" and debut is None:
            debut = d
        elif code == "89" and debut is not None:
            total += max(0.0, (d - debut).total_seconds() / 60.0)
            debut = None
    if not total and len(dates) > 1:
        total = (max(dates) - min(dates)).total_seconds() / 60.0
    return total


def _alerte_metrage(metrage, rows: list):
    """Un métrage que la machine n'a pas pu produire dans le temps saisi.

    Le métrage d'un dossier est la différence entre le compteur de fin et
    celui de début. Un chiffre de trop sur le compteur de fin (636 367 000 au
    lieu de 6 363 670, dossier 1153/0016 le 05/10/2026) donne 630 millions de
    mètres — et le déstockage automatique sortirait cette quantité du stock.
    Au-delà de `PROD_VITESSE_MAX_M_MIN` sur la durée de marche (30 min au
    moins), le chiffre est tenu pour une faute de saisie.
    """
    if not metrage:
        return None
    minutes = max(_minutes_de_marche(rows), 30.0)
    plafond = PROD_VITESSE_MAX_M_MIN * minutes
    if metrage <= plafond:
        return None
    return ("métrage saisi invraisemblable : %s m en %s h de marche (plus de %s m/min) "
            "— corriger le compteur de fin de production dans MyProd › Saisies"
            % (_n(round(metrage)), ("%.1f" % (minutes / 60.0)).replace(".", ","), _n(round(PROD_VITESSE_MAX_M_MIN))))


def _production_reelle(conn, pe: dict) -> dict:
    """Quantités réellement produites, lues dans les saisies d'atelier.

    Retourne { metrage, etiquettes, source, alerte } — source vaut 'reel' dès
    qu'une saisie exploitable existe, 'invraisemblable' quand le métrage saisi
    ne peut pas être vrai (il n'est alors pas utilisé), 'theorique' sinon.
    """
    vide = {"metrage": None, "etiquettes": None, "source": "theorique", "alerte": None}
    no_dossier = (pe.get("numero_of") or pe.get("reference") or "").strip()
    if not no_dossier:
        return vide
    try:
        from app.services.dossier_stats import build_dossier_production_stats
        rows = _saisies_dossier(conn, no_dossier)
        stats = build_dossier_production_stats(rows, no_dossier)
    except Exception:
        return vide
    q = (stats or {}).get("quantites") or {}
    metrage = _f(q.get("metrage_m"))
    etiquettes = _f(q.get("etiquettes"))
    if not metrage and not etiquettes:
        return vide
    alerte = _alerte_metrage(metrage, rows)
    return {"metrage": metrage, "etiquettes": etiquettes,
            "source": "invraisemblable" if alerte else "reel", "alerte": alerte}


def _laizes_matiere(conn, matiere_id: int) -> list:
    """Laizes associées à une matière, avec leur stock actuel en bobines."""
    rows = conn.execute(
        """SELECT l.id AS laize_id, l.valeur_mm, l.label,
                  COALESCE(s.quantite, 0) AS stock
           FROM mp_matiere_laizes ml
           JOIN mp_laizes l ON l.id = ml.laize_id
           LEFT JOIN mp_stock_laize s
                  ON s.matiere_id = ml.matiere_id AND s.laize_id = ml.laize_id
           WHERE ml.matiere_id = ?
           ORDER BY l.valeur_mm""",
        (matiere_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def _quantite_a_destocker(b: dict, mp: dict) -> dict:
    """Traduit un besoin dans l'unité de gestion du stock.

    Le besoin s'exprime dans l'unité de l'atelier (mètres linéaires, kilos,
    unités) ; le stock se tient dans celle du magasin (bobines, kilos,
    palettes). C'est cette dernière qu'il faut mouvementer, sinon on retire
    3 658 « bobines » à une référence qui en compte douze.

    Les bobines restent fractionnaires : 0,73 bobine est ce qui a réellement
    été consommé. Arrondir à la bobine entière ferait dériver le stock d'un
    reliquat à chaque dossier.
    """
    kind = b["kind"]
    q = b.get("quantite")
    if q is None:
        return {"quantite": None, "unite": None,
                "manque": ["Besoin non chiffré — voir Besoins matières"]}

    if kind in _KINDS_BOBINE:
        ml = _f(mp.get("metres_lineaires_par_bobine"))
        if not ml:
            return {"quantite": None, "unite": "bobine",
                    "manque": ["Mètres linéaires par bobine non renseignés sur la matière"]}
        # 6 décimales : à 4, 18 000 ml sur des bobines de 7 250 m relisaient
        # 18 000,3 ml, et chaque enregistrement de la relecture réécrivait l'écart.
        return {"quantite": round(q / ml, 6), "unite": "bobine",
                "detail": f"{_n(q, 'm')} ÷ {_n(ml, 'm')}/bobine", "manque": []}

    if kind == "adhesif":
        return {"quantite": round(q, 4), "unite": "kg", "manque": []}

    # Mandrins, cartons et palettes ne se fractionnent pas : on sort des
    # unités entières, arrondies au-dessus (0,672 palette = 1 palette posée).
    if kind == "mandrin":
        pal = _f(b.get("besoin_palettes"))
        if not pal:
            return {"quantite": None, "unite": "palette",
                    "manque": ["Longueur tube ou tubes par palette manquants sur la matière"]}
        n_ent = _entier_sup(q)
        pal = pal * n_ent / q if q else pal
        # 6 décimales, comme les bobines : à 4, 4 cartons sur une palette de
        # 260 relisaient « 4,004 cartons » (10/09/2026).
        return {"quantite": round(pal, 6), "unite": "palette",
                "detail": f"{_n(n_ent)} mandrins", "manque": []}

    if kind == "carton":
        upp = _f(mp.get("unites_par_palette"))
        if not upp:
            return {"quantite": None, "unite": "palette",
                    "manque": ["Cartons par palette non renseignés sur la matière"]}
        n_ent = _entier_sup(q)
        return {"quantite": round(n_ent / upp, 6), "unite": "palette",
                "detail": f"{_n(n_ent)} cartons ÷ {_n(upp)}/palette", "manque": []}

    # Palettes : le besoin est déjà dans l'unité de gestion.
    return {"quantite": float(_entier_sup(q)), "unite": "palette", "manque": []}


# ── Unités de la relecture : ce qu'on saisit, ce que le stock tient ─────
#
# Relecture du 10/09/2026 : la personne qui ajuste pense dans l'unité de
# l'atelier — des mètres linéaires, des mandrins, des cartons — pas dans celle
# du magasin. Lui faire taper « 2.4826 bobine » l'obligeait à refaire la
# division de tête. On saisit donc dans l'unité RÉELLE, on montre à côté
# l'unité SIMPLIFIÉE (bobines, tubes, palettes), et le serveur convertit vers
# l'unité de gestion du stock au moment d'écrire.
#
# Toutes ces conversions sont linéaires : un facteur par matière suffit, et le
# même facteur sert à l'affichage, à la saisie et à l'écriture — c'est ce qui
# garantit que le chiffre vu est le chiffre écrit.

# Remplacement d'une matière : dans sa propre catégorie (un frontal par
# n'importe quel frontal). Un complexe n'est pas un frontal : il embarque
# l'adhésif et la glassine, le remplacer par un frontal fausserait les deux.
_KIND_CATEGORIES = {
    "support": ("frontal", "complexe"),
    "glassine": ("glassine",),
    "adhesif": ("adhesif",),
    "mandrin": ("mandrin",),
    "carton": ("carton",),
    "palette": ("palette",),
}
_CATEGORIES_BOBINE = frozenset({"frontal", "complexe", "glassine"})
_KINDS_ENTIERS = frozenset({"mandrin", "carton", "palette"})


def _entier_sup(q) -> int:
    """Arrondi à l'unité supérieure, sans transformer 121,0000001 en 122."""
    return int(math.ceil(float(q) - 1e-6)) if q else 0


def _kind_de_categorie(categorie) -> Optional[str]:
    cat = (categorie or "").strip().lower()
    for kind, cats in _KIND_CATEGORIES.items():
        if cat in cats:
            return kind
    return None


def _categories_remplacement(kind, categorie) -> tuple:
    """Catégories dans lesquelles on peut choisir un remplaçant.

    Le support accepte toujours frontal ET complexe (04/11/2026) : une fiche
    qui dit « frontal » alors que la bobine réellement passée était un
    complexe (Thermique Eco adhésif permanent) ne doit pas empêcher de
    choisir le complexe. La modale neutralise alors adhésif et glassine via
    la case « Matière complexée ».
    """
    cat = (categorie or "").strip().lower()
    if kind == "support":
        return tuple(dict.fromkeys(([cat] if cat else []) + ["frontal", "complexe"]))
    if cat:
        return (cat,)
    return _KIND_CATEGORIES.get(kind or "", ())


def _conversion_matiere(kind: str, mp: dict, mod_laize, perte_pct) -> dict:
    """Facteurs qui relient l'unité saisie à l'unité du stock pour UNE matière.

    - facteur_stock     : unités de stock par unité réelle
    - facteur_simplifie : unités simplifiées par unité réelle

    Un facteur à None veut dire « non convertible » et `manque` dit pourquoi.
    """
    ml = _f(mp.get("metres_lineaires_par_bobine"))
    upp = _f(mp.get("unites_par_palette"))
    out = {"unite_reelle": "u", "entier": kind in _KINDS_ENTIERS,
           "facteur_stock": None, "unite_stock": "palette",
           "facteur_simplifie": None, "unite_simplifiee": None, "manque": None}

    if kind in _KINDS_BOBINE:
        out.update(unite_reelle="ml", unite_stock="bobine", unite_simplifiee="bobine")
        if ml:
            out.update(facteur_stock=1.0 / ml, facteur_simplifie=1.0 / ml)
        else:
            out["manque"] = "Mètres linéaires par bobine non renseignés sur la matière"
        return out

    if kind == "adhesif":
        out.update(unite_reelle="kg", unite_stock="kg", unite_simplifiee="kg",
                   facteur_stock=1.0, facteur_simplifie=1.0)
        return out

    if kind == "mandrin":
        out.update(unite_reelle="mandrin", unite_simplifiee="tube")
        lg = _f(mp.get("longueur_tube_mm"))
        laize = _f(mod_laize)
        utile = lg * (1.0 - float(perte_pct or 0) / 100.0) if lg else None
        if not laize:
            out["manque"] = "Longueur de mandrin absente de la fiche technique et de l'OF"
        elif not utile or utile <= 0:
            out["manque"] = "Longueur tube non renseignée sur la matière"
        else:
            tubes = laize / utile
            out["facteur_simplifie"] = tubes
            if upp:
                out["facteur_stock"] = tubes / upp
            else:
                out["manque"] = "Tubes par palette non renseignés sur la matière"
        return out

    if kind == "carton":
        out.update(unite_reelle="carton", unite_simplifiee="palette")
        if upp:
            out.update(facteur_stock=1.0 / upp, facteur_simplifie=1.0 / upp)
        else:
            out["manque"] = "Cartons par palette non renseignés sur la matière"
        return out

    # palette
    out.update(unite_reelle="palette", unite_simplifiee="palette",
               facteur_stock=1.0, facteur_simplifie=1.0)
    return out


def _vers_stock(conv: dict, quantite_reelle: float) -> float:
    return round(float(quantite_reelle) * conv["facteur_stock"], 6)


def _depuis_stock(conv: dict, quantite_stock) -> Optional[float]:
    fs = conv.get("facteur_stock")
    if quantite_stock is None or not fs:
        return None
    v = float(quantite_stock) / fs
    # Tolérance large sur les entiers : les sorties écrites avant le passage à
    # 6 décimales (0,0154 palette de 260 cartons) relisaient 4,004 cartons.
    # Un carton ne se coupe pas : 4,004 ne peut vouloir dire que 4.
    if conv.get("entier") and abs(v - round(v)) < 0.02:
        return float(round(v))
    if conv.get("unite_reelle") == "ml":
        return float(round(v))
    return round(v, 3)


_SQL_MATIERE_CONV = (
    "SELECT id, categorie, reference, designation, metres_lineaires_par_bobine, "
    "       longueur_tube_mm, unites_par_palette "
    "  FROM matieres_premieres")


def _matiere_conv(conn, matiere_id: int) -> Optional[dict]:
    r = conn.execute(_SQL_MATIERE_CONV + " WHERE id=?", (matiere_id,)).fetchone()
    return dict(r) if r else None


def _libelles_techniques(conn) -> dict:
    """{matiere_id: libellé technique} : variante principale, sinon la première active."""
    out: dict = {}
    try:
        for r in conn.execute(
                "SELECT matiere_id, libelle_technique FROM mp_variantes "
                "WHERE actif = 1 AND COALESCE(libelle_technique, '') <> '' "
                "ORDER BY matiere_id, principal DESC, id ASC").fetchall():
            out.setdefault(int(r[0]), r[1])
    except sqlite3.OperationalError:
        pass  # mp_variantes absente : migration pas encore passée
    return out


def _candidats_remplacement(conn, categories: set, mod_laize, perte_pct) -> dict:
    """Matières proposables en remplacement, par catégorie, avec leurs laizes."""
    cats = sorted(c for c in categories if c)
    if not cats:
        return {}
    marques = ",".join("?" * len(cats))
    rows = [dict(r) for r in conn.execute(
        _SQL_MATIERE_CONV + " WHERE categorie IN (%s) "
        "   AND COALESCE(actif, 1) = 1 AND COALESCE(brouillon, 0) = 0 "
        " ORDER BY reference" % marques, tuple(cats)).fetchall()]
    # Stock et fournisseur : ce qui départage deux références voisines au
    # moment de choisir (on prend celle qui est réellement en rayon).
    stocks = {int(s["matiere_id"]): float(s["quantite"] or 0) for s in conn.execute(
        "SELECT matiere_id, quantite FROM mp_stock").fetchall()}
    fournisseurs: dict = {}
    try:
        for f in conn.execute(
                "SELECT v.matiere_id, f.nom FROM mp_variantes v "
                "JOIN fournisseurs_fsc f ON f.id = v.fournisseur_id "
                "WHERE v.actif = 1 ORDER BY v.principal DESC, v.id").fetchall():
            l = fournisseurs.setdefault(int(f["matiere_id"]), [])
            if f["nom"] and f["nom"] not in l:
                l.append(f["nom"])
    except sqlite3.OperationalError:
        pass  # mp_variantes absente : migration pas encore passée
    tech = _libelles_techniques(conn)
    out: dict = {}
    for r in rows:
        kind = _kind_de_categorie(r["categorie"])
        conv = _conversion_matiere(kind, r, mod_laize, perte_pct)
        out.setdefault(r["categorie"], []).append({
            "matiere_id": r["id"], "reference": r["reference"],
            "designation": r["designation"], "categorie": r["categorie"],
            "libelle_technique": tech.get(int(r["id"]), ""),
            "stock": stocks.get(int(r["id"]), 0.0),
            "fournisseurs": fournisseurs.get(int(r["id"]), []),
            "kind": kind, "conversion": conv,
            "laizes": (_laizes_matiere(conn, r["id"])
                       if r["categorie"] in _CATEGORIES_BOBINE else []),
        })
    return out


# ── Ce qu'un dossier consomme toujours ─────────────────────────────
#
# Remarque d'Eugène du 10/09/2026 : « j'ai besoin toujours des cartons, des
# palettes, souvent des mandrins, et au moins un frontal ou un complexe et
# s'il y a un frontal, une glassine ». Le calcul ne produisait une ligne que
# pour une case remplie de la fiche : une case vide faisait disparaître la
# matière sans bruit, et un dossier sortait deux ou trois matières sans que
# personne ne le remarque. Ce qui manque devient une ligne à compléter.

_COMPOSITION_MANQUE = {
    "support": "Aucun frontal ni complexe sur la fiche technique ni sur l'OF — choisir la matière consommée",
    "glassine": "Frontal sans glassine sur la fiche technique — choisir la glassine consommée",
    "adhesif": "Frontal sans adhésif sur la fiche technique — choisir l'adhésif consommé",
    "mandrin": "Pas de mandrin sur la fiche technique — normal pour du paravent, sinon choisir le mandrin",
    "carton": "Aucun carton sur la fiche technique ni sur l'OF — choisir le carton utilisé",
    "palette": "Aucune palette sur la fiche technique — choisir la palette utilisée",
}

# Ce que l'OF sait dire quand la fiche se tait. L'OF est le document produit :
# `access_sync_of.py` y recopie les matières de la fiche Access à la création.
_OF_COMPLETE_FICHE = (
    ("ft_support", "matiere", "support"),
    ("ft_glassine", "glassine", "glassine"),
    ("ft_adhesif", "adhesif_label", "adhesif"),
    ("ft_mandrin_dia", "mandrins_dia", "mandrin"),
    ("ft_cartons", "cartons_type", "carton"),
    ("ft_qte_au_mille", "qte_au_mille", None),
)


def _completer_depuis_of(conn, pe: dict) -> set:
    """Remplit, en place, les cases matière vides de la fiche avec celles de l'OF.

    La fiche PRIME ici (contrairement à l'archive des besoins) : le dossier
    est récent, la fiche est celle qu'on corrige. L'OF ne sert que là où elle
    se tait — un dossier sans fiche rapprochée, une case restée vide.
    Rend les natures de ligne complétées, pour que l'écran dise d'où vient la
    matière.
    """
    oid = pe.get("of_import_id")
    if not oid:
        return set()
    try:
        r = conn.execute(
            "SELECT matiere, glassine, adhesif_label, mandrins_dia, cartons_type, "
            "       qte_au_mille, matiere_ref_id AS support_ref_id, glassine_ref_id, "
            "       adhesif_ref_id, mandrin_ref_id, carton_ref_id "
            "FROM of_imports WHERE id=?", (oid,)).fetchone()
    except Exception:
        # Base sans les références (migration `of_fiche_references_matiere`
        # pas encore passée) : le texte seul, comme avant.
        try:
            r = conn.execute(
                "SELECT matiere, glassine, adhesif_label, mandrins_dia, cartons_type, "
                "       qte_au_mille FROM of_imports WHERE id=?", (oid,)).fetchone()
        except Exception:
            return set()
    if not r:
        return set()
    r = dict(r)
    faits = set()
    for champ_ft, champ_of, kind in _OF_COMPLETE_FICHE:
        v = r.get(champ_of)
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        actuel = pe.get(champ_ft)
        if actuel is None or (isinstance(actuel, str) and not actuel.strip()):
            pe[champ_ft] = v
            if kind:
                pe[f"ft_{kind}_ref_id"] = r.get(f"{kind}_ref_id")
                faits.add(kind)
    return faits


def _ligne_attendue(kind: str) -> dict:
    return {
        "kind": kind, "source_value": None, "matiere_id": None,
        "matiere_ref": None, "matiere_designation": None, "matiere_categorie": None,
        "mapped": False, "besoin": None, "besoin_unite": None,
        "quantite": None, "unite": None, "detail": None,
        "laizee": kind in ("support", "glassine"), "laizes": [], "laize_id": None,
        "stock_actuel": None, "manque": [_COMPOSITION_MANQUE[kind]],
        "destockable": False, "attendue": True,
        # Le mandrin manque souvent pour une bonne raison (paravent, boîtes) :
        # la ligne est proposée, elle ne met pas le dossier en réserve.
        "facultative": kind == "mandrin",
    }


def _composition_attendue(pe: dict, lignes: list) -> tuple:
    """Complète les lignes d'un dossier avec ce qu'il consomme forcément.

    - toujours un carton et une palette, souvent un mandrin ;
    - au moins un frontal ou un complexe ;
    - un frontal appelle une glassine et un adhésif ; un complexe les
      embarque déjà : les sortir en plus les compterait deux fois.

    Un poste sans matière première (repiquage) n'attend ni frontal, ni
    glassine, ni adhésif : ils sont sortis sur le dossier qui a imprimé.

    Modifie `lignes` en place ; rend (lignes ajoutées, notes pour l'écran).
    """
    kinds = {l.get("kind") for l in lignes}
    notes: list = []
    ajout: list = []
    sans_mp = bool(pe.get("poste_sans_matiere"))
    if sans_mp:
        notes.append(
            "Poste sans matière première (%s) : frontal, glassine et adhésif sont "
            "sortis sur le dossier qui a imprimé les étiquettes. Seuls mandrins, "
            "cartons et palettes sortent ici." % (pe.get("machine_nom") or "repiquage"))
    else:
        supports = [l for l in lignes if l.get("kind") == "support"]
        if not supports:
            ajout.append(_ligne_attendue("support"))
        cats = {(l.get("matiere_categorie") or "").strip().lower()
                for l in supports if l.get("matiere_id")}
        if "complexe" in cats and "frontal" not in cats:
            for l in lignes:
                if l.get("kind") not in ("glassine", "adhesif"):
                    continue
                l["destockable"] = False
                l["facultative"] = True
                l["inclus_complexe"] = True
                l["manque"] = ["Le complexe embarque déjà %s — à ne sortir que s'il en a "
                               "réellement été ajouté" % ("la glassine" if l["kind"] == "glassine"
                                                          else "l'adhésif")]
        elif "frontal" in cats:
            for k in ("glassine", "adhesif"):
                if k not in kinds:
                    ajout.append(_ligne_attendue(k))
    for k in ("mandrin", "carton", "palette"):
        if k not in kinds:
            ajout.append(_ligne_attendue(k))
    lignes.extend(ajout)
    return ajout, notes


def _etat_documents(pe: dict) -> dict:
    """Validation des deux documents dont dépend le calcul du déstockage.

    Le défalquage lit l'OF et la fiche technique pour décider ce qui sort du
    stock. Si l'un des deux est faux, c'est le stock qui devient faux — et on
    ne s'en aperçoit qu'à l'inventaire suivant. On exige donc que les deux
    aient été relus et validés par quelqu'un avant tout mouvement automatique.
    """
    of_id = pe.get("of_import_id")
    ft_id = pe.get("ft_id")
    of_ok = bool(of_id) and bool(int(pe.get("of_valide") or 0))
    ft_ok = bool(ft_id) and bool(int(pe.get("ft_valide") or 0))

    manquants = []
    if not of_id:
        manquants.append("aucun OF rattaché")
    elif not of_ok:
        manquants.append("OF non validé")
    if not ft_id:
        manquants.append("aucune fiche technique rapprochée")
    elif not ft_ok:
        manquants.append("fiche technique non validée")

    # Une validation qui est TOMBÉE ne se raconte pas comme une validation
    # jamais faite : dans le premier cas un chiffre a bougé sous une relecture
    # déjà acquise, et c'est précisément ce qu'il faut aller regarder.
    motifs = [m for m in (pe.get("of_invalide_motif") if of_id and not of_ok else None,
                          pe.get("ft_invalide_motif") if ft_id and not ft_ok else None)
              if m]

    blocage = None
    if not (of_ok and ft_ok):
        blocage = ("Déstockage impossible tant que les deux documents ne sont "
                   "pas validés — " + ", ".join(manquants) + ".")
        if motifs:
            blocage += " " + " ".join(motifs)

    return {
        "of_id": of_id,
        "of_valide": of_ok,
        "of_valide_par": pe.get("of_valide_par"),
        "of_invalide_at": pe.get("of_invalide_at"),
        "of_invalide_motif": pe.get("of_invalide_motif"),
        "ft_id": ft_id,
        "ft_valide": ft_ok,
        "ft_valide_par": pe.get("ft_valide_par"),
        "ft_invalide_at": pe.get("ft_invalide_at"),
        "ft_invalide_motif": pe.get("ft_invalide_motif"),
        "complet": of_ok and ft_ok,
        "motifs_invalidation": motifs,
        "blocage": blocage,
    }


# Au-delà de ce rapport entre le besoin calculé et celui qu'implique la
# géométrie de l'outil, la fiche ne fait plus une erreur d'arrondi : elle
# fausse la commande. 5 % laisse passer les écarts de mesure, et arrête les
# facteurs 2, 4 ou 18 qu'un nombre de fronts faux produit.
_FACTEUR_ERREUR_MAX = 1.05

CLE_DESTOCKAGE_DEPUIS = "destockage_auto_depuis"


def _config_texte(conn, cle: str) -> str:
    try:
        r = conn.execute("SELECT valeur FROM stock_config WHERE cle=?", (cle,)).fetchone()
    except sqlite3.Error:
        return ""
    return (r["valeur"] or "").strip() if r else ""


def _motif_reserve(l: dict) -> str:
    motif = (l.get("manque") or ["non rattachée"])[0]
    if l.get("attendue"):
        return motif
    quoi = (l.get("source_value") or l.get("kind") or "").strip()
    return "%s « %s » : %s" % (l.get("kind"), quoi, motif)


def _controle_donnees(pe: dict, lignes: list, alerte_reel: str | None = None) -> dict:
    """Le déstockage peut-il s'appuyer sur ces documents ?

    Ce contrôle remplace le verrou documentaire du 5 août, qui exigeait que
    l'OF et la fiche technique aient été relus et cochés « validé ». L'intention
    était juste — un stock faux ne se voit qu'à l'inventaire suivant — mais le
    relevé du 09/09/2026 est sans appel : 0 OF validé sur 938, 0 fiche sur 920.
    Le verrou bloquait donc 100 % des dossiers, et c'est ce qui a fini par faire
    débrancher la modale du planning. Un verrou que personne ne peut satisfaire
    n'est pas un garde-fou.

    On contrôle désormais ce qu'une machine sait vérifier à chaque dossier :

      1. Y a-t-il une quantité produite ? Sans elle il n'y a rien à calculer.
      2. La fiche boucle-t-elle ? `coherence_fiche` compare le nombre de fronts
         retenu à celui qu'impose la géométrie et chiffre le facteur d'erreur.
         Un dossier est déjà ressorti à 55 823 km de frontal pour cette raison.
      3. Les matières pointent-elles des références MyStock ?

    Les deux premiers BLOQUENT : sans quantité ou avec une fiche qui ne boucle
    pas, tout ce qui sortirait serait faux. Le troisième met en RÉSERVE : les
    matières rattachées sortent, celle qui manque est nommée. C'est l'arbitrage
    d'Eugène du 09/09 — le stock avance, et le trou se voit au lieu de se taire.

    `valide` n'est pas oublié pour autant : il reste rendu à l'écran, il ne
    commande simplement plus le mouvement.
    """
    blocages: list = []
    reserves: list = []

    # Une saisie de production invraisemblable bloque : le théorique de l'OF
    # pourrait servir, mais la sortie ne vaudrait pas mieux qu'une estimation
    # faite à côté d'un chiffre faux que personne n'aurait corrigé.
    if alerte_reel:
        blocages.append(alerte_reel)

    metrage = _f(pe.get("of_metrage"))
    etiquettes = _f(pe.get("qte_etiquettes"))
    if not metrage and not etiquettes:
        blocages.append("aucune quantité produite : ni métrage sur l'OF, ni "
                        "nombre d'étiquettes")

    ft_id = pe.get("ft_id")
    if not ft_id:
        blocages.append("aucune fiche technique rapprochée du dossier")
        ctl = None
    else:
        # `_load_dossiers` fusionne la fiche dans le dossier en préfixant ses
        # colonnes de `ft_` (`ft_mod_laize`, `ft_outil1_nb_front`…).
        # `controler_fiche` attend les noms nus : lui passer le dossier tel
        # quel lui ferait lire des cases vides et conclure « indéterminable »
        # sur toutes les fiches — un contrôle qui ne contrôle rien.
        ft = {k[3:]: v for k, v in pe.items() if k.startswith("ft_")}
        ctl = controler_fiche(ft, _f(pe.get("of_laize")) or _f(ft.get("laize")))
        facteur = ctl.get("facteur_erreur")
        if ctl.get("verdict") == "incoherent" and (
                facteur is None or facteur > _FACTEUR_ERREUR_MAX):
            blocages.append("fiche technique incohérente — %s"
                            % (ctl.get("message") or "le nombre de fronts ne "
                               "boucle pas avec la laize"))
        elif ctl.get("verdict") == "indeterminable":
            reserves.append("cohérence de la fiche invérifiable : %s"
                            % (ctl.get("message") or "laize du module absente"))

    non_rattachees = [l for l in lignes
                      if not l.get("destockable") and not l.get("facultative")]
    for l in non_rattachees:
        reserves.append(_motif_reserve(l))

    sortables = [l for l in lignes if l.get("destockable") and (l.get("quantite") or 0) > 0]
    if not sortables and not blocages:
        blocages.append("aucune matière déstockable sur ce dossier")

    ok = not blocages
    return {
        "ok": ok,
        "blocage": ("Déstockage impossible — " + " ; ".join(blocages) + ".") if blocages else None,
        "blocages": blocages,
        "reserves": reserves,
        "coherence": ctl,
        "nb_sortables": len(sortables),
        "nb_reserves": len(non_rattachees),
    }


def _destockage_lignes(conn, planning_id: int, repartir_laizes: bool = True) -> dict:
    """Prépare le déstockage d'un dossier : une ligne par matière consommée.

    Une matière dont la laize a changé en cours de dossier (formulaire
    « changement_laize ») sort sur une ligne par laize, au prorata des
    métrages relevés. `repartir_laizes=False` rend la ligne d'origine, sur la
    laize de départ — c'est ce que lit le formulaire du poste.
    """
    dossiers = _load_dossiers(conn, _SQL_PE_UN, (planning_id,))
    if not dossiers:
        raise HTTPException(404, "Dossier introuvable.")
    pe = dossiers[0]
    depuis_of = _completer_depuis_of(conn, pe)
    mapping = _load_mapping(conn)
    perte_pct = stock_config_float(conn, "mandrin_perte_coupe_pct")

    # Le réel prime sur le théorique : on substitue avant de calculer, pour que
    # toute la cascade (métrage → adhésif, étiquettes → mandrins → cartons)
    # reparte des quantités effectivement produites.
    reel = _production_reelle(conn, pe)
    pe_calc = dict(pe)
    theo_met = _metrage_dossier(pe)["metrage"]
    theo_bob = _nb_bobines_dossier(pe, _f(pe.get("qte_etiquettes")))["nb"]
    if reel["source"] == "reel":
        if reel["metrage"]:
            pe_calc["of_metrage"] = reel["metrage"]
        if reel["metrage"] and theo_met and theo_bob:
            # Le conditionnement suit le métrage réel, comme la colle : le
            # prévu de l'OF ramené au prorata du métrage passé en machine. Le
            # compteur métrage est relevé à chaque fin ; le nombre d'étiquettes
            # saisi ne l'est pas toujours (Solde marché 772, 15/10/2026 :
            # 1 885 800 étiquettes pour 43 % du métrage, et 868 mandrins sortis
            # sur 1 092 prévus).
            ratio = reel["metrage"] / theo_met
            of_cart = _f(pe.get("of_nb_cartons"))
            pe_calc["of_nb_mandrins"] = theo_bob * ratio
            pe_calc["qte_bobines"] = None
            pe_calc["of_nb_cartons"] = of_cart * ratio if of_cart else None
            if _f(pe.get("qte_etiquettes")):
                pe_calc["qte_etiquettes"] = _f(pe.get("qte_etiquettes")) * ratio
            pe_calc["prorata_reel"] = {"ratio": ratio, "mandrins": theo_bob, "cartons": of_cart}
        elif reel["etiquettes"]:
            pe_calc["qte_etiquettes"] = reel["etiquettes"]
            # Les bobines de l'OF décrivent le prévu : elles primeraient sur la
            # quantité réelle dans le calcul des mandrins.
            pe_calc["qte_bobines"] = None
            pe_calc["of_nb_mandrins"] = None
            pe_calc["of_nb_cartons"] = None

    besoins = _compute_besoins_dossier(pe_calc, mapping, perte_pct)
    lz = _laize_dossier(pe_calc)

    lignes = []
    for b in besoins:
        mp = _matiere_de_ligne(mapping, b)
        conv = _quantite_a_destocker(b, mp)
        mid = b.get("matiere_id")
        laizes, laize_suggeree = [], None
        stock = None
        if mid:
            if b["kind"] in _KINDS_BOBINE:
                laizes = _laizes_matiere(conn, mid)
                cible = _f(lz.get("laize"))
                if cible:
                    for l in laizes:
                        if abs(float(l["valeur_mm"] or 0) - cible) < 0.5:
                            laize_suggeree = l["laize_id"]
                            break
                if laize_suggeree is None and len(laizes) == 1:
                    laize_suggeree = laizes[0]["laize_id"]
                if laize_suggeree is not None:
                    stock = next((float(l["stock"]) for l in laizes
                                  if l["laize_id"] == laize_suggeree), None)
            else:
                r = conn.execute(
                    "SELECT quantite FROM mp_stock WHERE matiere_id=?", (mid,)
                ).fetchone()
                stock = float(r["quantite"]) if r else 0.0

        manque = list(conv.get("manque") or [])
        if not b.get("mapped"):
            manque.append("Valeur de fiche non associée à une référence MySifa")
        if b["kind"] in _KINDS_BOBINE and mid and laize_suggeree is None:
            manque.append("Laize du dossier absente des laizes de cette matière — à choisir")

        lignes.append({
            "kind": b["kind"],
            "source_value": b["source_value"],
            "matiere_id": mid,
            "matiere_ref": b.get("matiere_ref"),
            "matiere_designation": b.get("matiere_designation"),
            "matiere_categorie": b.get("matiere_categorie"),
            "mapped": bool(b.get("mapped")),
            "besoin": b.get("quantite"),
            "besoin_unite": b.get("unite"),
            "quantite": conv.get("quantite"),
            "unite": conv.get("unite"),
            "detail": conv.get("detail"),
            "laizee": b["kind"] in _KINDS_BOBINE,
            "laizes": laizes,
            "laize_id": laize_suggeree,
            "stock_actuel": round(stock, 4) if stock is not None else None,
            "manque": manque,
            "destockable": bool(mid) and conv.get("quantite") is not None and (
                b["kind"] not in _KINDS_BOBINE or laize_suggeree is not None),
            "depuis_of": b["kind"] in depuis_of,
        })

    _, notes_composition = _composition_attendue(pe_calc, lignes)

    no_dossier_sais = (pe.get("numero_of") or pe.get("reference") or "").strip()
    if repartir_laizes and no_dossier_sais:
        from app.services import changement_laize
        try:
            lignes = changement_laize.repartir_lignes(conn, no_dossier_sais, lignes)
        except Exception:
            # Répartition illisible : on ne sort pas sur une seule laize sans
            # le dire. Les matières en bobine passent en réserve.
            logger.exception("[destockage] répartition par laize impossible (%s)", no_dossier_sais)
            for li in lignes:
                if li.get("laizee"):
                    li["destockable"] = False
                    li["manque"] = list(li.get("manque") or []) + [
                        "Répartition entre laizes illisible — à vérifier à la relecture"]

    deja = [dict(r) for r in conn.execute(
        """SELECT m.id, m.matiere_id, m.type_mouvement, m.quantite, m.quantite_apres,
                  m.laize_id, m.note, m.created_at, m.created_by_name,
                  m.annule_mouvement_id, mp.reference AS matiere_ref
           FROM mp_mouvements m
           LEFT JOIN matieres_premieres mp ON mp.id = m.matiere_id
           WHERE m.planning_entry_id = ?
           ORDER BY m.id""",
        (planning_id,),
    ).fetchall()]

    # Format de l'étiquette : saisi au planning, absent de _SQL_PE. Lu à part
    # plutôt qu'ajouté à la requête du carnet, qui n'en a pas l'usage.
    fmt = conn.execute(
        "SELECT format_l, format_h FROM planning_entries WHERE id=?", (planning_id,)
    ).fetchone()

    docs = _etat_documents(pe)
    # `docs` reste rendu : l'écran montre l'état de relecture des documents.
    # Ce n'est simplement plus lui qui décide du mouvement.
    controle = _controle_donnees(pe, lignes, reel.get("alerte"))
    controle["notes"] = notes_composition
    # Après le contrôle : une ligne ramenée à zéro parce qu'une autre l'a déjà
    # sortie n'est pas « une matière qui manque », et ne doit pas bloquer.
    deduit = _deduire_sorti_ailleurs(conn, planning_id, no_dossier_sais, lignes)
    if deduit:
        controle["reserves"] = list(controle.get("reserves") or []) + [deduit]
        controle["deja_sorti_ailleurs"] = True
    return {
        "controle": controle,
        "dossier": {
            "planning_id": pe["id"],
            "reference": pe.get("reference"),
            "numero_of": pe.get("numero_of"),
            "client": pe.get("client"),
            "machine": pe.get("machine_nom"),
            "statut": pe.get("statut"),
            "format_l": _f(fmt["format_l"]) if fmt else None,
            "format_h": _f(fmt["format_h"]) if fmt else None,
            "destockage": pe.get("destockage") or "todo",
            "destockage_at": pe.get("destockage_at"),
            "destockage_reserve": pe.get("destockage_reserve"),
            "destockage_par": pe.get("destockage_par"),
            "destockage_relu_par": pe.get("destockage_relu_par"),
            "destockage_relu_at": pe.get("destockage_relu_at"),
        },
        "documents": docs,
        "blocage": controle["blocage"],
        "source_calcul": reel["source"],
        "reel": {"metrage": reel["metrage"], "etiquettes": reel["etiquettes"],
                 "alerte": reel.get("alerte")},
        "theorique": {"metrage": _f(pe.get("of_metrage")),
                      "etiquettes": _f(pe.get("qte_etiquettes"))},
        "laize_dossier": lz.get("laize"),
        # Ce qu'il faut pour convertir mandrins → tubes sur une matière
        # choisie en remplacement, sans refaire tout le calcul du dossier.
        "contexte": {"mod_laize": _longueur_mandrin(pe_calc),
                     "perte_pct": perte_pct},
        "lignes": lignes,
        "mouvements": deja,
    }


# ── Espace Déstockage de MyStock : le suivi ───────────────────────
#
# Déclarées AVANT `/api/stock/destockage/{planning_id}` : sinon « suivi » et
# « mouvements » seraient pris pour un identifiant de dossier (422).
#
# Demande d'Eugène du 10/09/2026 : un endroit, dans Matières premières, où
# voir ce qui reste à déstocker, ce qui l'a été, ce qui a été relu, et les
# mouvements écrits. Le bouton du planning suffisait pour UN dossier ; il ne
# disait rien des 40 autres.


def _depuis_jours(jours) -> str:
    try:
        j = max(1, min(int(jours or 30), 366))
    except (TypeError, ValueError):
        j = 30
    return (datetime.now() - timedelta(days=j)).strftime("%Y-%m-%dT%H:%M:%S")


def _matieres_sorties(conn, planning_id: int) -> list:
    """Ce qui est sorti pour un dossier : référence, laize, quantité.

    La quantité est donnée dans l'unité du stock ET, quand la matière le
    permet, dans celle de l'atelier (mètres linéaires d'une bobine, cartons
    d'une palette). Le mandrin reste en palettes : sa conversion en mandrins
    dépend de la laize module du dossier, qu'on ne relit pas ici.
    """
    net, _ = _net_sorti(conn, planning_id)
    out = []
    for (mid, lid), q in net.items():
        if abs(q) < 1e-6:
            continue
        mp = _matiere_conv(conn, mid) or {}
        kind = _kind_de_categorie(mp.get("categorie"))
        conv = _conversion_matiere(kind, mp, None, 0) if kind else {}
        laize = None
        if lid is not None:
            r = conn.execute("SELECT valeur_mm FROM mp_laizes WHERE id=?", (lid,)).fetchone()
            laize = _f(r["valeur_mm"]) if r else None
        reelle, unite_reelle = None, None
        if kind == "mandrin":
            # Sans la laize module on ne remonte pas aux mandrins, mais les
            # tubes se lisent directement : « 0,002 palette » ne parlait à
            # personne (10/09/2026).
            upp = _f(mp.get("unites_par_palette"))
            if upp:
                reelle, unite_reelle = round(q * upp, 2), "tube"
        elif conv:
            reelle, unite_reelle = _depuis_stock(conv, q), conv.get("unite_reelle")
        out.append({
            "matiere_id": mid,
            "reference": mp.get("reference"),
            "designation": mp.get("designation"),
            "categorie": mp.get("categorie"),
            "laize_mm": laize,
            "quantite": round(q, 6),
            "unite": _unite_categorie(mp.get("categorie")),
            "quantite_reelle": reelle,
            "unite_reelle": unite_reelle,
        })
    out.sort(key=lambda x: (x["categorie"] or "", x["reference"] or ""))
    return out


def _colonnes_pe(conn) -> set:
    return {r[1] for r in conn.execute("PRAGMA table_info(planning_entries)")}


@router.get("/api/stock/destockage/suivi")
def destockage_suivi(request: Request, vue: str = "a_traiter", jours: int = 30,
                     limite: int = 80):
    """Les dossiers terminés, rangés par état de déstockage.

    - `a_traiter` : terminés et pas encore sortis — avec le verdict du contrôle
      des données (prêt ou bloqué, et pourquoi) — plus ceux sortis avec
      réserves, qui attendent qu'on traite le manque.
    - `destockes` : sortis sur la période, avec qui a déstocké et qui a relu.

    Le contrôle se recalcule dossier par dossier (`_destockage_lignes`) : c'est
    le même que celui qui décide au moment d'écrire, donc l'écran ne peut pas
    annoncer « prêt » un dossier que le bouton refuserait. D'où la limite.
    """
    require_stock_write(request)
    vue = (vue or "a_traiter").strip()
    if vue not in ("a_traiter", "destockes"):
        raise HTTPException(400, "Vue inconnue.")
    limite = max(1, min(int(limite or 80), 200))
    depuis = _depuis_jours(jours)

    with get_db() as conn:
        cols = _colonnes_pe(conn)
        extra = ", ".join(
            "pe.%s" % c for c in ("destockage_par", "destockage_relu_par", "destockage_relu_at")
            if c in cols) or "NULL AS destockage_par"
        base = (
            "SELECT pe.id, pe.reference, pe.numero_of, pe.client, pe.statut, "
            "       pe.destockage, pe.destockage_at, pe.destockage_reserve, "
            "       pe.planned_end, pe.updated_at, m.nom AS machine, %s "
            "  FROM planning_entries pe "
            "  LEFT JOIN machines m ON m.id = pe.machine_id " % extra)
        if vue == "a_traiter":
            # Une sortie faite mais pas encore relue reste à traiter : le
            # contrôle n'est pas fini tant que personne ne l'a validé.
            non_relu = (" OR (pe.destockage = 'done' AND pe.destockage_relu_at IS NULL)"
                        if "destockage_relu_at" in cols else "")
            rows = conn.execute(
                base + "WHERE pe.statut = 'termine' "
                "   AND (COALESCE(pe.destockage, 'todo') IN ('todo', 'reserve')" + non_relu + ") "
                "   AND COALESCE(pe.planned_end, pe.updated_at, '') >= ? "
                " ORDER BY CASE COALESCE(pe.destockage, 'todo') WHEN 'reserve' THEN 0 "
                "          WHEN 'done' THEN 1 ELSE 2 END, "
                "          COALESCE(pe.planned_end, pe.updated_at) DESC "
                " LIMIT ?", (depuis[:10], limite)).fetchall()
        else:
            # Une sortie non relue est encore « À traiter » : elle n'arrive ici
            # qu'une fois le contrôle validé.
            relu = (" AND pe.destockage_relu_at IS NOT NULL"
                    if "destockage_relu_at" in cols else "")
            rows = conn.execute(
                base + "WHERE COALESCE(pe.destockage, 'todo') IN ('done', 'reserve') "
                "   AND COALESCE(pe.destockage_at, '') >= ? " + relu + " "
                " ORDER BY pe.destockage_at DESC LIMIT ?", (depuis, limite)).fetchall()

        # Nombre de mouvements et dernier mouvement, en une requête.
        ids = [int(r["id"]) for r in rows]
        mvts: dict = {}
        if ids:
            marques = ",".join("?" * len(ids))
            for m in conn.execute(
                "SELECT planning_entry_id AS pid, COUNT(*) AS n, MAX(created_at) AS dernier "
                "  FROM mp_mouvements WHERE planning_entry_id IN (%s) "
                " GROUP BY planning_entry_id" % marques, ids).fetchall():
                mvts[int(m["pid"])] = {"n": int(m["n"]), "dernier": m["dernier"]}

        out = []
        for r in rows:
            d = dict(r)
            etat = d.get("destockage") or "todo"
            item = {
                "planning_id": d["id"], "reference": d.get("reference"),
                "numero_of": d.get("numero_of"), "client": d.get("client"),
                "machine": d.get("machine"), "fin": d.get("planned_end"),
                "destockage": etat, "destockage_at": d.get("destockage_at"),
                "destockage_par": d.get("destockage_par"),
                "reserve": d.get("destockage_reserve"),
                "relu_par": d.get("destockage_relu_par"),
                "relu_at": d.get("destockage_relu_at"),
                "nb_mouvements": (mvts.get(d["id"]) or {}).get("n", 0),
                "dernier_mouvement": (mvts.get(d["id"]) or {}).get("dernier"),
            }
            if vue == "destockes":
                item["matieres"] = _matieres_sorties(conn, d["id"])
            if vue == "a_traiter" and etat == "todo":
                try:
                    ctl = _destockage_lignes(conn, d["id"])["controle"]
                    item["pret"] = bool(ctl["ok"])
                    item["blocage"] = ctl.get("blocage")
                    item["reserves_prevues"] = ctl.get("reserves") or []
                except HTTPException as e:
                    item["pret"] = False
                    item["blocage"] = getattr(e, "detail", str(e))
                except Exception as e:  # pragma: no cover — un dossier ne casse pas la liste
                    logger.warning("suivi destockage %s : %s", d["id"], e)
                    item["pret"] = False
                    item["blocage"] = "Contrôle impossible : %s" % str(e)[:160]
            out.append(item)

        compteurs = conn.execute(
            """SELECT
                 SUM(CASE WHEN statut='termine' AND COALESCE(destockage,'todo')='todo'
                          THEN 1 ELSE 0 END) AS a_destocker,
                 SUM(CASE WHEN destockage='reserve' THEN 1 ELSE 0 END) AS avec_reserve,
                 SUM(CASE WHEN destockage IN ('done','reserve') AND destockage_at >= ?
                          THEN 1 ELSE 0 END) AS destockes_periode
               FROM planning_entries""", (depuis,)).fetchone()
        relus = None
        if "destockage_relu_at" in cols:
            relus = conn.execute(
                "SELECT COUNT(*) FROM planning_entries "
                " WHERE destockage IN ('done','reserve') AND destockage_at >= ? "
                "   AND destockage_relu_at IS NOT NULL", (depuis,)).fetchone()[0]

        return {
            "vue": vue, "depuis": depuis, "dossiers": out,
            "automatisme": {"depuis": _config_texte(conn, CLE_DESTOCKAGE_DEPUIS) or None},
            "compteurs": {
                "a_destocker": int(compteurs["a_destocker"] or 0),
                "avec_reserve": int(compteurs["avec_reserve"] or 0),
                "destockes_periode": int(compteurs["destockes_periode"] or 0),
                "relus_periode": relus,
            },
        }


@router.get("/api/stock/destockage/mouvements")
def destockage_mouvements(request: Request, jours: int = 30, limite: int = 400):
    """Les mouvements de stock écrits par le déstockage des dossiers."""
    require_stock_write(request)
    limite = max(1, min(int(limite or 400), 2000))
    depuis = _depuis_jours(jours)
    with get_db() as conn:
        rows = conn.execute(
            """SELECT m.id, m.created_at, m.type_mouvement, m.quantite,
                      m.quantite_avant, m.quantite_apres, m.note, m.created_by_name,
                      m.planning_entry_id, m.no_dossier, m.annule_mouvement_id,
                      mp.id AS matiere_id, mp.reference, mp.designation, mp.categorie,
                      l.valeur_mm AS laize_mm, pe.client
                 FROM mp_mouvements m
                 JOIN matieres_premieres mp ON mp.id = m.matiere_id
                 LEFT JOIN mp_laizes l ON l.id = m.laize_id
                 LEFT JOIN planning_entries pe ON pe.id = m.planning_entry_id
                WHERE m.planning_entry_id IS NOT NULL
                  AND m.created_at >= ?
                ORDER BY m.id DESC
                LIMIT ?""", (depuis, limite)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        note = d.get("note") or ""
        # Le libellé dit la nature du geste : c'est ce que l'écran filtre.
        if note.startswith("Annulation"):
            nature = "annulation"
        elif note.startswith("Ajustement"):
            nature = "ajustement"
        elif note.startswith("Déstockage automatique"):
            nature = "automatique"
        else:
            nature = "manuel"
        d["nature"] = nature
        d["unite"] = _unite_categorie(d.get("categorie"))
        out.append(d)
    return {"depuis": depuis, "mouvements": out}


def _unite_categorie(categorie) -> str:
    cat = (categorie or "").strip().lower()
    if cat in _CATEGORIES_BOBINE:
        return "bobine"
    if cat == "adhesif":
        return "kg"
    return "palette"


@router.get("/api/stock/destockage/{planning_id}")
def destockage_preview(planning_id: int, request: Request):
    """Ce qui sera retiré du stock à la clôture de ce dossier."""
    require_stock_write(request)
    with get_db() as conn:
        return _destockage_lignes(conn, planning_id)


@router.post("/api/stock/destockage/{planning_id}/valider")
async def destockage_valider(planning_id: int, request: Request):
    """Enregistre les sorties de stock d'une production terminée.

    Body : { lignes: [{ matiere_id, quantite, laize_id? }], note? }
    Les quantités viennent de la modale : ce sont celles que l'opératrice a
    validées, pas celles qu'on a calculées. Un ajustement de sa part est donc
    la vérité — le calcul n'était qu'une proposition.
    """
    user = require_stock_write(request)
    body = await request.json()
    lignes = body.get("lignes")
    if not isinstance(lignes, list) or not lignes:
        raise HTTPException(400, "Aucune ligne à déstocker.")
    note_libre = (body.get("note") or "").strip()

    from app.routers.stock import appliquer_mouvement_mp

    with get_db() as conn:
        pe = conn.execute(
            "SELECT id, reference, numero_of, destockage FROM planning_entries WHERE id=?",
            (planning_id,),
        ).fetchone()
        if not pe:
            raise HTTPException(404, "Dossier introuvable.")
        if (pe["destockage"] or "todo") == "done":
            raise HTTPException(400, "Ce dossier est déjà déstocké.")

        # Contrôle des données — refait ici et pas seulement à l'affichage :
        # un appel direct à l'API doit buter dessus. Ce n'est plus la relecture
        # des documents qui est exigée (0 validation sur 1 858 documents au
        # 09/09/2026, le verrou bloquait tout) mais leur cohérence.
        apercu = _destockage_lignes(conn, planning_id)
        controle = apercu["controle"]
        docs = apercu["documents"]
        if not controle["ok"]:
            raise HTTPException(400, controle["blocage"])

        no_dossier = (pe["numero_of"] or pe["reference"] or "").strip()
        base_note = f"Déstockage production {no_dossier}".strip()
        if note_libre:
            base_note += f" — {note_libre}"

        faits, negatifs = [], []
        for li in lignes:
            try:
                mid = int(li.get("matiere_id"))
                qte = float(str(li.get("quantite")).replace(",", "."))
            except (TypeError, ValueError):
                raise HTTPException(400, "Ligne invalide (matiere_id / quantité).") from None
            if qte <= 0:
                continue  # une ligne remise à zéro est un refus explicite de déstocker
            laize_id = li.get("laize_id")
            laize_id = int(laize_id) if laize_id not in (None, "") else None
            res = appliquer_mouvement_mp(
                conn, user, mid, "sortie", qte,
                laize_id=laize_id, note=base_note,
                planning_entry_id=planning_id, no_dossier=no_dossier,
                # Les deux documents qui ont servi au calcul. Le dossier seul
                # ne suffit pas : il change d'OF, et une fiche se modifie.
                of_import_id=docs.get("of_id"), fiche_id=docs.get("ft_id"),
                autoriser_negatif=True,
            )
            faits.append({"matiere_id": mid, **res})
            if res["negatif"]:
                negatifs.append(mid)

        if not faits:
            raise HTTPException(400, "Toutes les lignes sont à zéro : rien à déstocker.")

        # « déstocké » ou « déstocké avec réserves » : un dossier à moitié
        # sorti ne doit pas ressembler à un dossier propre, sinon l'écart
        # dort jusqu'à l'inventaire.
        reserves = controle.get("reserves") or []
        etat_final = "reserve" if reserves else "done"
        maintenant = datetime.now().isoformat()
        conn.execute(
            "UPDATE planning_entries SET destockage=?, destockage_at=?, "
            "destockage_reserve=?, destockage_par=?, updated_at=? WHERE id=?",
            (etat_final, maintenant,
             (" ; ".join(reserves)[:600] or None),
             (user.get("nom") or user.get("email") or None), maintenant, planning_id),
        )
        conn.commit()

    return {"success": True, "destockage": etat_final, "mouvements": faits,
            "reserves": reserves, "stocks_negatifs": negatifs}


def _net_sorti(conn, planning_id: int) -> tuple:
    """Net réellement sorti par (matière, laize) pour un dossier.

    Les sorties moins les entrées de retour ou de contre-passe : une
    annulation ou un ajustement laisse plusieurs écritures, et seul le net
    décrit le stock. Rend aussi, par clé, la dernière sortie — c'est à elle
    qu'une contre-passe se rattache.
    """
    net: dict = {}
    derniere_sortie: dict = {}
    for m in conn.execute(
        """SELECT id, matiere_id, laize_id, type_mouvement, quantite
             FROM mp_mouvements
            WHERE planning_entry_id = ?
            ORDER BY id""",
        (planning_id,),
    ).fetchall():
        lid = int(m["laize_id"]) if m["laize_id"] is not None else None
        cle = (int(m["matiere_id"]), lid)
        if m["type_mouvement"] == "sortie":
            net[cle] = net.get(cle, 0.0) + float(m["quantite"] or 0)
            derniere_sortie[cle] = int(m["id"])
        else:
            net[cle] = net.get(cle, 0.0) - float(m["quantite"] or 0)
    return net, derniere_sortie


def _net_sorti_ailleurs(conn, planning_id: int, no_dossier: str) -> tuple:
    """Net sorti par (matière, laize) par les AUTRES lignes planning du dossier.

    Les saisies de production sont rattachées au numéro de dossier, pas à la
    ligne planning : `_production_reelle` rend donc le cumul du dossier à
    chacune des lignes qui portent ce numéro. Le 10-11/12/2026, 9932957 avait
    trois lignes sur Cohésio 2 ; chacune a déstocké le cumul au moment de sa
    clôture (18 432 + 31 458 + 38 481 m) pour 43 514 m passés au compteur, et
    l'inventaire du 14/12 a retrouvé les 45 000 m en trop en Eco et glassine 530.

    Rend (net par clé, ids des lignes planning concernées).
    """
    net: dict = {}
    lignes_pe: set = set()
    if not no_dossier:
        return net, lignes_pe
    for m in conn.execute(
        """SELECT planning_entry_id, matiere_id, laize_id, type_mouvement, quantite
             FROM mp_mouvements
            WHERE no_dossier = ?
              AND planning_entry_id IS NOT NULL
              AND planning_entry_id <> ?""",
        (no_dossier, planning_id),
    ).fetchall():
        lid = int(m["laize_id"]) if m["laize_id"] is not None else None
        cle = (int(m["matiere_id"]), lid)
        q = float(m["quantite"] or 0)
        net[cle] = net.get(cle, 0.0) + (q if m["type_mouvement"] == "sortie" else -q)
        lignes_pe.add(int(m["planning_entry_id"]))
    return {k: v for k, v in net.items() if v > 1e-6}, lignes_pe


def _deduire_sorti_ailleurs(conn, planning_id: int, no_dossier: str, lignes: list) -> str | None:
    """Retire de chaque ligne ce qu'une autre ligne du même dossier a déjà sorti.

    Modifie `lignes` en place (`quantite`, `deja_sorti_ailleurs`, `detail`).
    Rend le motif de réserve à afficher, ou None si rien n'a été déduit.
    """
    try:
        net, lignes_pe = _net_sorti_ailleurs(conn, planning_id, no_dossier)
    except sqlite3.Error:
        return None
    if not net:
        return None
    restant = dict(net)
    deduit = False
    for li in lignes:
        mid, q = li.get("matiere_id"), _f(li.get("quantite"))
        if not mid or not q or q <= 0:
            continue
        cle = (int(mid), int(li["laize_id"]) if li.get("laize_id") is not None else None)
        dispo = restant.get(cle, 0.0)
        if dispo <= 1e-6:
            continue
        retire = min(q, dispo)
        restant[cle] = dispo - retire
        li["deja_sorti_ailleurs"] = round(retire, 6)
        li["quantite"] = round(q - retire, 6)
        li["detail"] = ("%s · %s %s déjà sorti par une autre ligne du dossier"
                        % (li.get("detail") or "", _n(round(retire, 4)),
                           li.get("unite") or "")).strip(" ·")
        deduit = True
    if not deduit:
        return None
    return ("déjà déstocké en partie par une autre ligne planning du même "
            "numéro de dossier (%s) : seul le complément sort"
            % ", ".join("#%d" % i for i in sorted(lignes_pe)))


def _net_retire_du_stock(conn, planning_id: int) -> dict:
    """Ce que les mouvements d'un dossier ont RÉELLEMENT retiré du stock.

    Différent du net déclaré (`_net_sorti`) : une sortie de production au-delà
    du stock s'arrête à zéro, elle ne retire que ce qui était en rayon. C'est
    cette quantité-là, et elle seule, qu'un retour peut rendre. Lu sur
    `quantite_avant` / `quantite_apres` ; une ligne ancienne qui ne les porte
    pas compte pour sa quantité.
    """
    eff: dict = {}
    for m in conn.execute(
        """SELECT matiere_id, laize_id, type_mouvement, quantite,
                  quantite_avant, quantite_apres
             FROM mp_mouvements
            WHERE planning_entry_id = ?
            ORDER BY id""",
        (planning_id,),
    ).fetchall():
        lid = int(m["laize_id"]) if m["laize_id"] is not None else None
        cle = (int(m["matiere_id"]), lid)
        if m["quantite_avant"] is not None and m["quantite_apres"] is not None:
            bouge = float(m["quantite_avant"]) - float(m["quantite_apres"])
        else:
            q = float(m["quantite"] or 0)
            bouge = q if m["type_mouvement"] == "sortie" else -q
        eff[cle] = eff.get(cle, 0.0) + bouge
    return eff


def _apparier_remplacements(lignes: list, ajouts: list) -> list:
    """Rattache une matière ajoutée à la main à la ligne de fiche qu'elle remplace.

    Remplacer le frontal de la fiche par un autre frontal, c'est rendre le
    premier (sorti = 0) et sortir le second. Sans cet appariement, la
    relecture suivante affichait deux lignes — la matière de la fiche à zéro
    et une « ajoutée à la main » — et le remplacement ne se lisait plus.

    La règle : une ligne de fiche à zéro prend la première matière ajoutée de
    la même catégorie. Rend les ajouts restés sans ligne.
    """
    restants = list(ajouts)
    for li in lignes:
        if abs(float(li.get("sorti") or 0)) > 1e-9:
            continue
        cats = _categories_remplacement(li.get("kind"), li.get("matiere_categorie"))
        for a in restants:
            if (a.get("matiere_categorie") or "").strip().lower() not in cats:
                continue
            if li.get("matiere_id") or li.get("source_value"):
                li["remplace"] = {
                    "matiere_id": li.get("matiere_id"),
                    "matiere_ref": li.get("matiere_ref") or li.get("source_value"),
                    "laize_id": li.get("laize_id"),
                }
            for k in ("matiere_id", "matiere_ref", "matiere_designation",
                      "matiere_categorie", "laize_id", "laizes", "sorti"):
                li[k] = a.get(k)
            li["destockable"] = True
            restants.remove(a)
            break
    return restants


@router.get("/api/stock/destockage/{planning_id}/relecture")
def destockage_relecture(planning_id: int, request: Request):
    """Ce qui EST sorti pour ce dossier, ligne par ligne, avec de quoi corriger.

    L'aperçu (`GET /api/stock/destockage/{id}`) répond « ce qui devrait
    sortir ». Cet écran-ci répond « ce qui est sorti », ce qui n'est pas la
    même question dès qu'un ajustement a eu lieu — et c'est celle que se pose
    la personne qui relit après coup.

    Chaque ligne porte le consommé calculé, le sorti et les facteurs de
    conversion de sa matière : la saisie se fait dans l'unité de l'atelier
    (ml, kg, mandrins, cartons, palettes), l'écran montre l'unité simplifiée
    (bobines, tubes, palettes) et le serveur écrit dans l'unité du stock.
    `candidats` liste, par catégorie, les matières proposables en
    remplacement.
    """
    require_stock_write(request)
    with get_db() as conn:
        apercu = _destockage_lignes(conn, planning_id)
        ctx = apercu.get("contexte") or {}
        net, _ = _net_sorti(conn, planning_id)

        lignes = []
        vues = set()
        for li in apercu["lignes"]:
            mid = li.get("matiere_id")
            cle = (int(mid), li.get("laize_id")) if mid else None
            sorti = round(net.get(cle, 0.0), 6) if cle else 0.0
            if cle:
                vues.add(cle)
            lignes.append({**li, "sorti": sorti})

        # Une matière sortie sur ce dossier mais absente de la fiche : un
        # remplacement ou un ajout fait lors d'une relecture précédente. Elle
        # doit rester visible, sinon la relecture suivante la ferait
        # disparaître du stock.
        ajouts = []
        for (mid, lid), q in net.items():
            if (mid, lid) in vues or abs(q) < 1e-9:
                continue
            mp = _matiere_conv(conn, mid) or {}
            ajouts.append({
                "kind": _kind_de_categorie(mp.get("categorie")),
                "source_value": None, "matiere_id": mid,
                "matiere_ref": mp.get("reference"),
                "matiere_designation": mp.get("designation"),
                "matiere_categorie": mp.get("categorie"),
                "mapped": True, "besoin": None, "quantite": None, "unite": None,
                "laizee": lid is not None,
                "laizes": _laizes_matiere(conn, mid) if lid is not None else [],
                "laize_id": lid, "stock_actuel": None, "manque": [],
                "destockable": True, "sorti": round(q, 6), "hors_fiche": True,
            })
        for a in _apparier_remplacements(lignes, ajouts):
            lignes.append(a)

        categories = set()
        for li in lignes:
            kind = li.get("kind")
            mp = _matiere_conv(conn, li["matiere_id"]) if li.get("matiere_id") else None
            conv = _conversion_matiere(kind, mp or {}, ctx.get("mod_laize"),
                                       ctx.get("perte_pct"))
            besoin = _f(li.get("besoin"))
            li["conversion"] = conv
            li["consomme"] = (float(_entier_sup(besoin)) if besoin and conv["entier"]
                              else (round(besoin, 3) if besoin else None))
            li["sorti_reel"] = _depuis_stock(conv, li.get("sorti"))
            li["cles_initiales"] = [
                [c["matiere_id"], c.get("laize_id")]
                for c in (li, li.get("remplace") or {}) if c.get("matiere_id")
            ]
            li["categories_remplacement"] = list(
                _categories_remplacement(kind, li.get("matiere_categorie")))
            categories.update(li["categories_remplacement"])

        # Toutes les catégories gérées, pas seulement celles des lignes : la
        # modale permet d'AJOUTER une matière absente du calcul (11/09/2026),
        # et on ne peut l'ajouter que si on peut la choisir.
        for cats in _KIND_CATEGORIES.values():
            categories.update(cats)
        candidats = _candidats_remplacement(
            conn, categories, ctx.get("mod_laize"), ctx.get("perte_pct"))

        # La modale nomme la matière par son libellé TECHNIQUE (celui de la
        # variante fournisseur) : c'est lui que l'atelier lit sur la bobine.
        tech = _libelles_techniques(conn)
        for li in lignes:
            li["matiere_libelle_technique"] = tech.get(int(li["matiere_id"]), "") if li.get("matiere_id") else ""

        return {**apercu, "lignes": lignes, "candidats": candidats}


def _cibles_stock(conn, lignes: list, mod_laize, perte_pct) -> dict:
    """Traduit les lignes d'ajustement en quantité de stock visée par clé.

    Les lignes arrivent dans l'unité de l'atelier (`quantite_reelle`) ou, pour
    un appel ancien, déjà dans celle du stock (`quantite`). Deux lignes qui
    visent la même matière et la même laize s'ADDITIONNENT : c'est ce qui
    rend un remplacement sûr — l'écran envoie l'ancienne matière à 0 et la
    nouvelle à sa quantité, et si l'une réapparaît ailleurs elle n'est pas
    écrite deux fois.
    """
    cibles: dict = {}
    for li in lignes:
        try:
            mid = int(li.get("matiere_id"))
        except (TypeError, ValueError):
            raise HTTPException(400, "Ligne invalide (matiere_id).") from None
        lid = li.get("laize_id")
        lid = int(lid) if lid not in (None, "") else None
        mp = _matiere_conv(conn, mid)
        if not mp:
            raise HTTPException(404, "Matière %s introuvable." % mid)
        ref = mp.get("reference") or str(mid)

        brut = li.get("quantite_reelle", li.get("quantite"))
        try:
            q = float(str(brut).replace(",", "."))
        except (TypeError, ValueError):
            raise HTTPException(400, "« %s » : quantité invalide." % ref) from None
        if q < 0:
            raise HTTPException(400, "« %s » : quantité négative." % ref)

        if "quantite_reelle" in li:
            kind = _kind_de_categorie(mp.get("categorie"))
            if not kind:
                raise HTTPException(400, "« %s » : catégorie non gérée au déstockage." % ref)
            conv = _conversion_matiere(kind, mp, mod_laize, perte_pct)
            if conv["entier"] and abs(q - round(q)) > 1e-9:
                raise HTTPException(
                    400, "« %s » : nombre entier de %ss attendu." % (ref, conv["unite_reelle"]))
            if q > 0 and not conv["facteur_stock"]:
                raise HTTPException(400, "« %s » : %s." % (ref, conv["manque"]))
            qs = _vers_stock(conv, q) if q > 0 else 0.0
        else:
            qs = q

        if qs > 0 and lid is None and (mp.get("categorie") or "") in _CATEGORIES_BOBINE:
            raise HTTPException(400, "« %s » : laize à choisir." % ref)
        cle = (mid, lid)
        cibles[cle] = round(cibles.get(cle, 0.0) + qs, 6)
    return cibles


@router.post("/api/stock/destockage/{planning_id}/ajuster")
async def destockage_ajuster(planning_id: int, request: Request):
    """Corrige ce qui est sorti, sans effacer ce qui a été écrit.

    Body : { lignes: [{ matiere_id, laize_id?, quantite_reelle }],
             lever_reserve?, note? }

    `quantite_reelle` est la quantité qui DOIT au total être sortie, dans
    l'unité de l'atelier (ml, kg, mandrins, cartons, palettes). Le serveur la
    convertit dans l'unité du stock et écrit la différence : une sortie de plus
    si l'on monte, une entrée de retour si l'on descend. Jamais un UPDATE sur
    un mouvement passé — l'historique doit pouvoir raconter qu'on s'est trompé,
    pas donner l'impression qu'on ne s'est jamais trompé.

    `quantite` (unité du stock) reste accepté pour les appels antérieurs.
    """
    user = require_stock_write(request)
    body = await request.json()
    lignes = body.get("lignes")
    if not isinstance(lignes, list) or not lignes:
        raise HTTPException(400, "Aucune ligne à ajuster.")
    note_libre = (body.get("note") or "").strip()

    from app.routers.stock import appliquer_mouvement_mp

    with get_db() as conn:
        pe = conn.execute(
            "SELECT id, reference, numero_of, destockage, destockage_reserve "
            "  FROM planning_entries WHERE id=?", (planning_id,),
        ).fetchone()
        if not pe:
            raise HTTPException(404, "Dossier introuvable.")

        dossiers = _load_dossiers(conn, _SQL_PE_UN, (planning_id,))
        mod_laize = _longueur_mandrin(dossiers[0]) if dossiers else None
        perte_pct = stock_config_float(conn, "mandrin_perte_coupe_pct")
        cibles = _cibles_stock(conn, lignes, mod_laize, perte_pct)
        net, _ = _net_sorti(conn, planning_id)
        retire = _net_retire_du_stock(conn, planning_id)

        no_dossier = (pe["numero_of"] or pe["reference"] or "").strip()
        # Premier déstockage d'un dossier encore « à destocker » : c'est la
        # modale de vérification (10/09/2026) qui écrit, pas l'automatisme. Le
        # dossier change donc d'état ici, et ce qui n'a pas pu sortir devient
        # une réserve — calculée sur ce qui est RÉELLEMENT envoyé, pas sur le
        # calcul d'origine : une matière remplacée à l'écran n'est plus un manque.
        premier = (pe["destockage"] or "todo") == "todo"
        reserves: list = []
        if premier:
            if not any(q > 0 for q in cibles.values()):
                raise HTTPException(400, "Toutes les quantités sont à zéro : rien à déstocker.")
            apercu = _destockage_lignes(conn, planning_id)
            cats_cibles = set()
            for (mid, _lid), q in cibles.items():
                if q > 0:
                    mp_c = _matiere_conv(conn, mid) or {}
                    cats_cibles.add((mp_c.get("categorie") or "").strip().lower())
            # Matière complexée : cochée dans la modale, ou un complexe choisi
            # sur la ligne support. Adhésif et glassine sont dans la bobine,
            # leur absence n'est pas un manque.
            complexe = bool(body.get("complexe")) or "complexe" in cats_cibles
            for li in apercu["lignes"]:
                if li.get("destockable") or li.get("facultative"):
                    continue
                if complexe and li.get("kind") in ("glassine", "adhesif"):
                    continue
                cats = set(_categories_remplacement(li.get("kind"), li.get("matiere_categorie")))
                if cats & cats_cibles:
                    continue
                reserves.append(_motif_reserve(li))

        base_note = ("%s %s" % ("Déstockage vérifié" if premier else "Ajustement déstockage",
                                no_dossier)).strip()
        if note_libre:
            base_note += " — %s" % note_libre

        faits = []
        for (mid, lid), cible in cibles.items():
            deja = net.get((mid, lid), 0.0)
            delta = round(cible - deja, 6)
            # Sous 1e-4 unité de stock (0,7 m de bobine, 0,1 g d'adhésif),
            # l'écart vient de l'arrondi d'affichage, pas d'une correction.
            if abs(delta) < 1e-4:
                continue
            sens = "sortie" if delta > 0 else "entree"
            res = appliquer_mouvement_mp(
                conn, user, mid, sens, abs(delta),
                laize_id=lid,
                note="%s (%s → %s)" % (base_note, _n(round(deja, 4)), _n(round(cible, 4))),
                planning_entry_id=planning_id, no_dossier=no_dossier,
                autoriser_negatif=True,
                # Ne rendre que ce qui a quitté le rayon au-delà de la
                # nouvelle cible, jamais la part déclarée sur un stock vide.
                rendre_au_plus=max(0.0, retire.get((mid, lid), 0.0) - cible),
            )
            faits.append({"matiere_id": mid, "laize_id": lid, "avant": deja,
                          "apres": cible, "sens": sens, **res})

        maintenant = datetime.now().isoformat()
        # Enregistrer la relecture, même sans écart, VAUT validation : la
        # personne qui a vu la production confirme ce qui est sorti. C'est ce
        # que l'espace Déstockage de MyStock affiche comme « relu ».
        relu_par = user.get("nom") or user.get("email") or None
        if premier:
            etat = "reserve" if reserves else "done"
            conn.execute(
                "UPDATE planning_entries SET destockage=?, destockage_at=?, "
                "destockage_reserve=?, destockage_par=?, destockage_relu_par=?, "
                "destockage_relu_at=?, updated_at=? WHERE id=?",
                (etat, maintenant, (" ; ".join(reserves)[:600] or None), relu_par,
                 relu_par, maintenant, maintenant, planning_id),
            )
            conn.commit()
            return {"success": True, "ajustements": faits, "destockage": etat,
                    "reserves": reserves, "premier_destockage": True}
        if body.get("lever_reserve"):
            # La réserve se lève à la main, jamais toute seule : c'est un
            # humain qui constate que la matière manquante a été traitée.
            conn.execute(
                "UPDATE planning_entries SET destockage='done', "
                "destockage_reserve=NULL, destockage_relu_par=?, "
                "destockage_relu_at=?, updated_at=? WHERE id=?",
                (relu_par, maintenant, maintenant, planning_id),
            )
        else:
            conn.execute(
                "UPDATE planning_entries SET destockage_relu_par=?, "
                "destockage_relu_at=?, updated_at=? WHERE id=?",
                (relu_par, maintenant, maintenant, planning_id),
            )
        conn.commit()

    return {"success": True, "ajustements": faits,
            "destockage": "done" if body.get("lever_reserve")
                          else (pe["destockage"] or "todo")}


@router.post("/api/stock/destockage/{planning_id}/rattacher")
async def destockage_rattacher(planning_id: int, request: Request):
    """Relie une matière à la ligne de fiche d'un dossier, depuis la relecture.

    Body : { matiere_id, kind, source_value }

    Deux gestes que la relecture rendait impossibles sans quitter l'écran
    (demande d'Eugène du 10/09/2026) :
    - la valeur de fiche (« THERMIQUE ECO FH21 ») est associée à la matière
      dans `mp_fiche_mapping` : le prochain dossier qui la porte la trouvera
      sans qu'on la choisisse à nouveau ;
    - pour une bobine, la laize du dossier est rattachée à la matière si elle
      ne l'était pas : sinon une référence qu'on vient de créer n'aurait
      aucune laize où sortir.
    """
    user = require_stock_matieres_admin(request)
    body = await request.json()
    try:
        mid = int(body.get("matiere_id"))
    except (TypeError, ValueError):
        raise HTTPException(400, "matiere_id numérique requis.") from None
    kind = (body.get("kind") or "").strip()
    source_value = (body.get("source_value") or "").strip()

    from app.routers.stock import _ensure_matiere_laize_link, _upsert_laize_valeur_mm

    with get_db() as conn:
        mp = _matiere_conv(conn, mid)
        if not mp:
            raise HTTPException(404, "Matière introuvable.")
        dossiers = _load_dossiers(conn, _SQL_PE_UN, (planning_id,))
        if not dossiers:
            raise HTTPException(404, "Dossier introuvable.")

        mapping = None
        if kind in _KINDS and source_value:
            now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            ex = conn.execute(
                "SELECT id FROM mp_fiche_mapping WHERE kind=? "
                "   AND LOWER(TRIM(source_value))=LOWER(TRIM(?)) LIMIT 1",
                (kind, source_value)).fetchone()
            note = "Relecture du déstockage — %s" % (user.get("nom") or user.get("email") or "")
            if ex:
                conn.execute(
                    "UPDATE mp_fiche_mapping SET matiere_id=?, notes=?, updated_at=? WHERE id=?",
                    (mid, note, now, ex["id"]))
                mapping = int(ex["id"])
            else:
                cur = conn.execute(
                    "INSERT INTO mp_fiche_mapping (kind, source_value, matiere_id, notes, "
                    " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (kind, source_value, mid, note, now, now))
                mapping = int(cur.lastrowid)

        laize_id = None
        if (mp.get("categorie") or "").strip().lower() in _CATEGORIES_BOBINE:
            lz = _f(_laize_dossier(dossiers[0]).get("laize"))
            if lz:
                laize_id = _upsert_laize_valeur_mm(conn, lz)
                _ensure_matiere_laize_link(conn, mid, laize_id)
        conn.commit()
    return {"success": True, "mapping_id": mapping, "laize_id": laize_id}


@router.post("/api/stock/destockage/{planning_id}/annuler")
async def destockage_annuler(planning_id: int, request: Request):
    """Contre-passe le déstockage d'un dossier.

    On n'efface rien : ce qui reste sorti est rendu par une écriture inverse,
    rattachée à la dernière sortie. Les écritures restent à l'historique —
    c'est la seule façon honnête de raconter qu'on s'est trompé.

    Deux défauts corrigés le 10/09/2026 :
    - la contre-passe est une ENTRÉE, écrite sans `autoriser_negatif` ; sur une
      matière dont le stock restait négatif après elle, `appliquer_mouvement_mp`
      la refusait (« Stock insuffisant ») et l'annulation échouait en bloc ;
    - on contre-passait chaque sortie en ignorant les retours déjà écrits par
      un ajustement : après un ajustement à la baisse, annuler rendait plus
      que ce qui était parti. On contre-passe désormais le NET par matière.
    """
    user = require_stock_write(request)
    from app.routers.stock import appliquer_mouvement_mp

    with get_db() as conn:
        pe = conn.execute(
            "SELECT id, reference, numero_of, destockage FROM planning_entries WHERE id=?",
            (planning_id,),
        ).fetchone()
        if not pe:
            raise HTTPException(404, "Dossier introuvable.")

        no_dossier = (pe["numero_of"] or pe["reference"] or "").strip()
        net, derniere_sortie = _net_sorti(conn, planning_id)
        retire = _net_retire_du_stock(conn, planning_id)

        rendus = []
        for (mid, lid), q in net.items():
            if abs(q) < 1e-6:
                continue
            sens = "entree" if q > 0 else "sortie"
            res = appliquer_mouvement_mp(
                conn, user, mid, sens, round(abs(q), 6),
                laize_id=lid,
                note=f"Annulation déstockage production {no_dossier}",
                planning_entry_id=planning_id, no_dossier=no_dossier,
                annule_mouvement_id=derniere_sortie.get((mid, lid)) if sens == "entree" else None,
                autoriser_negatif=True,
                rendre_au_plus=max(0.0, retire.get((mid, lid), 0.0)),
            )
            rendus.append({"matiere_id": mid, **res})

        conn.execute(
            "UPDATE planning_entries SET destockage='todo', destockage_at=NULL, "
            "destockage_reserve=NULL, destockage_par=NULL, destockage_relu_par=NULL, "
            "destockage_relu_at=NULL, updated_at=? WHERE id=?",
            (datetime.now().isoformat(), planning_id),
        )
        conn.commit()

    return {"success": True, "destockage": "todo", "mouvements": rendus}


# ── Déstockage automatique à la clôture ───────────────────────────
#
# Arbitrage d'Eugène du 09/09/2026 : la sortie s'écrit toute seule quand le
# dossier est terminé, et sa collègue ne repasse que sur les dossiers en
# réserve — pas sur les 285 autres.
#
# Le déclenchement passe par un BALAYAGE plutôt que par un branchement sur le
# changement de statut. Un dossier passe « terminé » par plusieurs chemins (la
# saisie de l'opération 89, une correction au planning, un import), et un
# branchement en oublierait forcément un — silencieusement. Le balayage est
# idempotent, rattrape ce qui a été manqué, et se déclenche à la consultation
# d'un écran, comme `carnet_snapshot`.


def _destockage_auto_un(conn, pe_id: int, user: dict) -> dict:
    """Déstocke un dossier si ses données le permettent. Ne commit pas.

    Rend toujours un verdict, y compris quand il ne fait rien : c'est ce qui
    permet au balayage de dire pourquoi un dossier est resté sur le bord.
    """
    from app.routers.stock import appliquer_mouvement_mp

    apercu = _destockage_lignes(conn, pe_id)
    controle = apercu["controle"]
    dossier = apercu["dossier"]
    if not controle["ok"]:
        return {"planning_id": pe_id, "reference": dossier.get("reference"),
                "etat": "bloque", "motif": controle["blocage"]}

    no_dossier = (dossier.get("numero_of") or dossier.get("reference") or "").strip()
    base_note = ("Déstockage automatique %s" % no_dossier).strip()
    docs = apercu["documents"]

    faits, negatifs = [], []
    for li in apercu["lignes"]:
        if not li.get("destockable"):
            continue
        qte = _f(li.get("quantite"))
        if not qte or qte <= 0:
            continue
        res = appliquer_mouvement_mp(
            conn, user, int(li["matiere_id"]), "sortie", qte,
            laize_id=li.get("laize_id"), note=base_note,
            planning_entry_id=pe_id, no_dossier=no_dossier,
            of_import_id=docs.get("of_id"), fiche_id=docs.get("ft_id"),
            autoriser_negatif=True,
        )
        faits.append({"matiere_id": li["matiere_id"], **res})
        if res["negatif"]:
            negatifs.append(li["matiere_id"])

    if not faits and not controle.get("deja_sorti_ailleurs"):
        return {"planning_id": pe_id, "reference": dossier.get("reference"),
                "etat": "bloque", "motif": "aucune ligne à sortir"}
    # Tout était déjà sorti par une autre ligne du même dossier : rien à
    # écrire, mais le dossier ne doit pas rester « à déstocker » — le balayage
    # le reprendrait à chaque tour. Il passe en réserve, motif à l'appui.

    reserves = controle.get("reserves") or []
    etat_final = "reserve" if reserves else "done"
    maintenant = datetime.now().isoformat()
    conn.execute(
        "UPDATE planning_entries SET destockage=?, destockage_at=?, "
        "destockage_reserve=?, destockage_par=?, updated_at=? WHERE id=?",
        (etat_final, maintenant, (" ; ".join(reserves)[:600] or None),
         (user or {}).get("nom") or (user or {}).get("email") or "Déstockage automatique",
         maintenant, pe_id),
    )
    return {"planning_id": pe_id, "reference": dossier.get("reference"),
            "etat": etat_final, "mouvements": len(faits),
            "reserves": reserves, "stocks_negatifs": negatifs}


def cloturer_fins_prevues(conn, depuis: str) -> list:
    """Clot les dossiers des postes sans saisie dont la fin prevue est passee.

    Un poste comme le DSI n'a pas de saisie de production : aucun code 89 ne
    clot ses dossiers, et le destockage qui suit la cloture ne part jamais
    (inventaire du 13/10/2026 : complexes en 333 toujours en stock). La
    machine porte `cloture_fin_prevue` ; ses dossiers sont clos ici, puis le
    balayage les destocke depuis le theorique de l'OF, comme une cloture
    forcee au planning.

    Seuls les dossiers dont la fin prevue tombe APRES `depuis` sont pris :
    arbitrage du 13/10/2026, aucun rattrapage de l'historique. Un dossier qui
    porte deja une saisie de production reste a la main de l'atelier.

    Rend les id clos. Ne commit pas.
    """
    cols = {r[1] for r in conn.execute("PRAGMA table_info(machines)")}
    if "cloture_fin_prevue" not in cols:
        return []
    # Poste au statut manuel : la cloture se fait a la main, jamais a la date.
    hors_manuel = ("AND COALESCE(m.statut_manuel, 0) = 0"
                   if "statut_manuel" in cols else "")
    maintenant = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    rows = conn.execute(
        f"""SELECT pe.id, pe.reference
             FROM planning_entries pe
             JOIN machines m ON m.id = pe.machine_id
            WHERE COALESCE(m.cloture_fin_prevue, 0) = 1
              {hors_manuel}
              AND pe.statut IN ('attente', 'en_cours')
              AND pe.planned_end IS NOT NULL
              AND pe.planned_end >= ?
              AND pe.planned_end <= ?
              AND NOT EXISTS (
                    SELECT 1 FROM production_data p
                     WHERE p.no_dossier = pe.reference
                       AND COALESCE(p.est_annule, 0) = 0)""",
        (depuis, maintenant),
    ).fetchall()
    clos = []
    for r in rows:
        conn.execute(
            "UPDATE planning_entries SET statut='termine', statut_force=1, "
            "statut_reel='reellement_termine', updated_at=? WHERE id=?",
            (datetime.now().isoformat(), r["id"]),
        )
        clos.append(int(r["id"]))
    return clos


def balayer_destockage_auto(conn, user: dict, limite: int = 40) -> dict:
    """Déstocke les dossiers terminés depuis la mise en service.

    Best-effort de bout en bout : l'échec d'un dossier n'arrête pas les autres
    et ne fait jamais échouer l'écran qui a déclenché le balayage.

    Sans date de mise en service, ce balayage ne prend RIEN. C'est la même
    précaution que `reception_rvgi_depuis` : 232 dossiers portent déjà le
    marquage « déstocké » sans qu'aucun mouvement n'ait été écrit, et les
    rejouer réécrirait un historique de stock que plus personne ne peut
    vérifier.
    """
    depuis = _config_texte(conn, CLE_DESTOCKAGE_DEPUIS)
    if not depuis:
        return {"actif": False, "depuis": None, "traites": [],
                "message": "Déstockage automatique non mis en service."}

    try:
        candidats = [r["id"] for r in conn.execute(
            # Sur la FIN du dossier, pas sur `updated_at` : une replanification
            # remet ce dernier a jour en masse (162 anciens dossiers de
            # Cohesio 1 retouches le 13/10/2026 a 16 h 22), et le balayage les
            # aurait tous destockes. Un dossier qui porte deja des mouvements
            # (destockage annule a la main) n'est pas rejoue non plus.
            """SELECT pe.id FROM planning_entries pe
                WHERE pe.statut = 'termine'
                  AND COALESCE(pe.destockage, 'todo') = 'todo'
                  AND COALESCE(pe.planned_end, '') >= ?
                  AND NOT EXISTS (SELECT 1 FROM mp_mouvements m
                                   WHERE m.planning_entry_id = pe.id)
                ORDER BY pe.id
                LIMIT ?""",
            (depuis, int(limite)),
        ).fetchall()]
    except sqlite3.Error:
        return {"actif": True, "depuis": depuis, "traites": [],
                "message": "Lecture des dossiers impossible."}

    traites = []
    for pe_id in candidats:
        try:
            traites.append(_destockage_auto_un(conn, pe_id, user))
        except HTTPException as e:
            traites.append({"planning_id": pe_id, "etat": "bloque",
                            "motif": getattr(e, "detail", str(e))})
        except Exception as e:  # pragma: no cover
            logger.warning("destockage auto %s : %s", pe_id, e)
            traites.append({"planning_id": pe_id, "etat": "erreur",
                            "motif": str(e)})
    if traites:
        conn.commit()
    return {"actif": True, "depuis": depuis, "candidats": len(candidats),
            "traites": traites}


def destocker_a_la_cloture(conn, pe_id: int, user: dict | None = None) -> dict | None:
    """Déstocke un dossier au moment précis où la production le clôt.

    C'est l'arbitrage du 09/09/2026 : le déstockage suit la fin de production,
    il n'attend pas qu'on pense à cliquer. Appelé depuis la saisie du code 89
    et depuis la clôture forcée du planning.

    Rend None quand il n'y a rien à faire — dossier déjà sorti du stock.
    L'appelant commite : ce module ne maîtrise pas sa transaction.

    La date de mise en service (`destockage_auto_depuis`) ne garde plus que le
    BALAYAGE, qui rattrape des dossiers anciens. Une clôture est un événement
    du jour : rien de rétroactif à craindre. Décision du 13/10/2026 : la sortie
    se fait à la clôture, la relecture de l'onglet Déstockage l'ajuste ensuite
    (`/ajuster`), au lieu d'attendre une validation pour sortir quoi que ce soit.

    Le nom porté par le mouvement est celui de l'automatisme, pas celui de
    l'opérateur qui a tapé le code 89 : il n'a rien décidé, et lire son nom
    dans la colonne « déstocké par » enverrait la collègue lui demander des
    comptes sur une sortie qu'il n'a pas faite. L'identifiant, lui, reste.
    """
    row = conn.execute(
        "SELECT COALESCE(destockage, 'todo') AS etat FROM planning_entries WHERE id=?",
        (pe_id,),
    ).fetchone()
    if not row or row["etat"] != "todo":
        return None
    return _destockage_auto_un(
        conn, pe_id,
        {"id": (user or {}).get("id"), "nom": "Déstockage automatique"},
    )


def tour_cloture_fin_prevue(get_db_fn) -> dict:
    """Un tour de la boucle de fond : clot puis destocke les dossiers echus.

    Ne passe PAS par `balayer_destockage_auto` : celui-ci retient les dossiers
    sur `updated_at`, qu'une replanification remet a jour en masse (162 anciens
    dossiers de Cohesio 1 retouches le 13/10/2026 a 16 h 22). Ici, on ne
    destocke que ce qu'on vient soi-meme de clore.

    Sans date de mise en service du destockage automatique, ne fait rien.
    """
    with get_db_fn() as conn:
        depuis = _config_texte(conn, CLE_DESTOCKAGE_DEPUIS)
        if not depuis:
            return {"actif": False, "clos": [], "traites": []}
        clos = cloturer_fins_prevues(conn, depuis)
        traites = []
        for pe_id in clos:
            try:
                verdict = destocker_a_la_cloture(conn, pe_id)
            except Exception as e:  # un dossier ne bloque pas les autres
                logger.warning("cloture fin prevue %s : %s", pe_id, e)
                verdict = {"planning_id": pe_id, "etat": "erreur", "motif": str(e)}
            if verdict:
                traites.append(verdict)
        if clos:
            conn.commit()
    return {"actif": True, "clos": clos, "traites": traites}


@router.post("/api/stock/destockage/{planning_id}/auto")
def destockage_auto_dossier(planning_id: int, request: Request):
    """Déstocke CE dossier maintenant, sans passer par la modale.

    C'est ce qu'appelle le bouton « À destocker » du planning. Il ne bascule
    plus un drapeau : il écrit les sorties, ou dit précisément pourquoi il ne
    peut pas. Le bouton d'avant marquait 232 dossiers « déstocké » sans qu'un
    gramme de matière ne bouge — c'est ce que ce endpoint corrige.
    """
    user = require_stock_write(request)
    with get_db() as conn:
        pe = conn.execute(
            "SELECT id, destockage FROM planning_entries WHERE id=?",
            (planning_id,),
        ).fetchone()
        if not pe:
            raise HTTPException(404, "Dossier introuvable.")
        if (pe["destockage"] or "todo") in ("done", "reserve"):
            raise HTTPException(
                400, "Ce dossier est déjà déstocké — utiliser « annuler le "
                     "déstockage » pour le reprendre.")
        res = _destockage_auto_un(conn, planning_id, user)
        if res.get("etat") == "bloque":
            raise HTTPException(400, res.get("motif") or "Déstockage impossible.")
        conn.commit()
    return {"success": True, **res}


@router.get("/api/stock/destockage/{planning_id}/production")
def destockage_production(planning_id: int, request: Request):
    """Données de production du dossier, pour juger les quantités à sortir.

    Les statistiques sont celles de la fiche dossier du planning
    (`build_dossier_production_stats`), toutes machines confondues ; les
    saisies, celles de MyProd › Saisies. Lecture seule.
    """
    require_stock_write(request)
    from app.services.dossier_stats import build_dossier_production_stats
    with get_db() as conn:
        pe = conn.execute(
            "SELECT id, reference, numero_of FROM planning_entries WHERE id=?",
            (planning_id,),
        ).fetchone()
        if not pe:
            raise HTTPException(404, "Dossier introuvable.")
        no_dossier = (pe["numero_of"] or pe["reference"] or "").strip()
        rows = _saisies_dossier(conn, no_dossier) if no_dossier else []
    stats = build_dossier_production_stats(rows, no_dossier)
    metrage = _f(((stats or {}).get("quantites") or {}).get("metrage_m"))
    return {"no_dossier": no_dossier, "stats": stats, "saisies": rows,
            "alerte": _alerte_metrage(metrage, rows)}


@router.post("/api/stock/destockage/auto/balayer")
def destockage_auto_balayer(request: Request, limite: int = 40):
    """Passe les dossiers terminés au déstockage automatique."""
    user = require_stock_write(request)
    with get_db() as conn:
        return balayer_destockage_auto(conn, user, limite=limite)


@router.get("/api/stock/destockage/auto/etat")
def destockage_auto_etat(request: Request):
    """Où en est l'automatisme : mis en service ou non, et ce qui attend."""
    require_stock_write(request)
    with get_db() as conn:
        depuis = _config_texte(conn, CLE_DESTOCKAGE_DEPUIS)
        r = conn.execute(
            """SELECT
                 SUM(CASE WHEN statut='termine' AND COALESCE(destockage,'todo')='todo'
                          THEN 1 ELSE 0 END) AS en_attente,
                 SUM(CASE WHEN destockage='reserve' THEN 1 ELSE 0 END) AS avec_reserve,
                 SUM(CASE WHEN destockage='done' THEN 1 ELSE 0 END) AS destockes
               FROM planning_entries"""
        ).fetchone()
    return {
        "actif": bool(depuis),
        "depuis": depuis or None,
        "en_attente": int(r["en_attente"] or 0),
        "avec_reserve": int(r["avec_reserve"] or 0),
        "destockes": int(r["destockes"] or 0),
    }


@router.put("/api/stock/destockage/auto/mise-en-service")
async def destockage_auto_mise_en_service(request: Request):
    """Fixe le jour à partir duquel l'automatisme prend les dossiers.

    Body : { depuis: "AAAA-MM-JJ" } — vide pour l'arrêter.

    Aucune reprise rétroactive : seuls les dossiers dont la fin est
    postérieure à cette date entrent dans le balayage.
    """
    user = require_stock_matieres_admin(request)
    body = await request.json()
    valeur = (body.get("depuis") or "").strip()[:10]
    if valeur and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", valeur):
        raise HTTPException(400, "Date attendue au format AAAA-MM-JJ.")
    with get_db() as conn:
        avant = _config_texte(conn, CLE_DESTOCKAGE_DEPUIS)
        conn.execute(
            "INSERT INTO stock_config (cle, valeur, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur, "
            "updated_at=excluded.updated_at",
            (CLE_DESTOCKAGE_DEPUIS, valeur,
             datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()
    logger.info("destockage auto : mise en service %r -> %r par %s",
                avant, valeur, user.get("email"))
    return {"success": True, "depuis": valeur or None, "avant": avant or None}


@router.get("/api/stock/besoins-matieres/mapping")
def list_mapping(request: Request):
    """Liste toutes les correspondances FT→MP + valeurs FT non mappées détectées
    dans les dossiers actifs (pour aider à peupler la table)."""
    require_stock_matieres_admin(request)
    with get_db() as conn:
        maps = [dict(r) for r in conn.execute("""
            SELECT m.id, m.kind, m.source_value, m.matiere_id, m.notes,
                   m.created_at, m.updated_at,
                   mp.reference AS matiere_ref, mp.designation AS matiere_designation,
                   mp.categorie AS matiere_categorie
            FROM mp_fiche_mapping m
            JOIN matieres_premieres mp ON mp.id = m.matiere_id
            ORDER BY m.kind, LOWER(m.source_value)
        """).fetchall()]
        rows = _load_dossiers(conn)

    mapping_keys = {(m["kind"], (m["source_value"] or "").strip().lower()) for m in maps}
    seen: dict = {}
    for pe in rows:
        for kind, col in (("support", "ft_support"), ("glassine", "ft_glassine"),
                          ("adhesif", "ft_adhesif"),
                          ("mandrin", "ft_mandrin_dia"), ("carton", "ft_cartons"),
                          ("palette", "ft_palette_type")):
            v = pe.get(col)
            if not v or not str(v).strip():
                continue
            key = (kind, str(v).strip().lower())
            if key in mapping_keys:
                continue
            if key not in seen:
                seen[key] = {"kind": kind, "source_value": str(v).strip(), "count": 0}
            seen[key]["count"] += 1
    non_mappe = sorted(seen.values(), key=lambda x: (x["kind"], -x["count"]))
    return {"mapping": maps, "non_mappe": non_mappe}


@router.post("/api/stock/besoins-matieres/mapping")
async def upsert_mapping(request: Request):
    """Crée ou met à jour une correspondance FT→MP.
    Body : { kind, source_value, matiere_id, notes? }"""
    require_stock_matieres_admin(request)
    body = await request.json()
    kind = (body.get("kind") or "").strip()
    source_value = (body.get("source_value") or "").strip()
    matiere_id = body.get("matiere_id")
    notes = (body.get("notes") or "").strip() or None
    if kind not in _KINDS:
        raise HTTPException(400, f"kind invalide (attendu : {'|'.join(_KINDS)})")
    if not source_value:
        raise HTTPException(400, "source_value requis")
    try:
        matiere_id = int(matiere_id)
    except (TypeError, ValueError):
        raise HTTPException(400, "matiere_id numérique requis")
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    with get_db() as conn:
        if not conn.execute("SELECT id FROM matieres_premieres WHERE id=?", (matiere_id,)).fetchone():
            raise HTTPException(404, "Matière introuvable")
        existing = conn.execute(
            "SELECT id FROM mp_fiche_mapping WHERE kind=? AND LOWER(TRIM(source_value))=LOWER(TRIM(?)) LIMIT 1",
            (kind, source_value),
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE mp_fiche_mapping SET matiere_id=?, notes=?, updated_at=? WHERE id=?",
                (matiere_id, notes, now, existing["id"]),
            )
            new_id = existing["id"]
        else:
            cur = conn.execute(
                "INSERT INTO mp_fiche_mapping (kind, source_value, matiere_id, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (kind, source_value, matiere_id, notes, now, now),
            )
            new_id = cur.lastrowid
        conn.commit()
    return {"ok": True, "id": new_id}


@router.delete("/api/stock/besoins-matieres/mapping/{map_id}")
def delete_mapping(request: Request, map_id: int):
    require_stock_matieres_admin(request)
    with get_db() as conn:
        conn.execute("DELETE FROM mp_fiche_mapping WHERE id=?", (map_id,))
        conn.commit()
    return {"ok": True}


# ── Documentation du calcul (modal « ? » de MyStock) ───────────────────
#
# Source unique de vérité : le front n'invente rien, il affiche ce bloc.
# Toute modification d'une formule ci-dessus doit être répercutée ici.

_EXPLICATIONS = {
    "intro": (
        "Les besoins sont calculés à partir des dossiers du planning en statut "
        "« en attente » ou « en cours ». Chaque dossier est rapproché de sa fiche "
        "technique (par référence produit normalisée, avec priorité à la fiche de "
        "la machine du dossier), puis de son OF importé quand il existe. Les "
        "valeurs libres des fiches (support, glassine, adhésif, mandrin, carton, "
        "palette) sont converties en références de matières premières via la table "
        "de correspondances."
    ),
    "sections": [
        {
            "id": "mapping",
            "titre": "Correspondances fiche technique → matière première",
            "type": "mappe",
            "resume": "Comment une valeur texte de fiche devient une référence MyStock.",
            "paragraphes": [
                "Les fiches techniques contiennent du texte libre : « PP BLANC 60 », "
                "« GLASSINE BLANCHE 60 », « Carton 400×300 »… MyStock ne sait pas "
                "relier ce texte à une référence tant qu'une correspondance n'a pas "
                "été enregistrée.",
                "La correspondance se fait sur le couple (type, valeur texte), en "
                "ignorant la casse et les espaces de bord. Une même valeur peut donc "
                "exister pour deux types différents sans conflit.",
                "Tant qu'une valeur n'est pas associée, son besoin est calculé et "
                "affiché, mais sans stock ni manque : la ligne apparaît en orange "
                "avec le bouton « Associer ».",
            ],
            "variables": [
                {"label": "Type", "champ": "mp_fiche_mapping.kind",
                 "detail": "support, glassine, adhesif, mandrin, carton ou palette"},
                {"label": "Valeur source", "champ": "mp_fiche_mapping.source_value",
                 "detail": "le texte lu dans la fiche technique"},
                {"label": "Matière", "champ": "mp_fiche_mapping.matiere_id",
                 "detail": "la référence de matieres_premieres visée"},
            ],
        },
        {
            "id": "metrage",
            "titre": "Métrage du dossier",
            "type": "calcul",
            "resume": "Base commune de tous les besoins bobine et adhésif.",
            "formule": "Métrage = of_imports.metrage",
            "formule_repli": "Métrage = qté étiquettes ÷ nb de front × longueur module ÷ 1000",
            "paragraphes": [
                "C'est l'OF qui porte la quantité d'étiquettes à produire, donc le "
                "métrage : on lit directement le métrage de l'OF importé.",
                "Si le dossier n'a pas d'OF importé, on reconstitue le métrage depuis "
                "la géométrie de la fiche technique : le nombre de tours de module "
                "(quantité ÷ nb de front) multiplié par la longueur du module, en "
                "millimètres, ramenée en mètres.",
                "La provenance du métrage est indiquée sur chaque ligne : « OF » ou "
                "« fiche ».",
            ],
            "variables": [
                {"label": "Métrage OF", "champ": "of_imports.metrage",
                 "unite": "m", "detail": "source prioritaire"},
                {"label": "Quantité étiquettes", "champ": "of_imports.qte_etiquettes",
                 "unite": "étiq", "detail": "repli"},
                {"label": "Nb de front", "champ": "fiches_techniques.mod_nb_front",
                 "unite": "", "detail": "repli — étiquettes en largeur"},
                {"label": "Longueur module", "champ": "fiches_techniques.mod_longueur",
                 "unite": "mm", "detail": "repli — développé d'un tour"},
            ],
        },
        {
            "id": "support",
            "titre": "Support (frontal / complexe)",
            "type": "calcul",
            "resume": "Besoin en mètres linéaires.",
            "formule": "Besoin (ml) = Métrage",
            "paragraphes": [
                "Une matière en bobine se consomme au mètre linéaire : toute la "
                "longueur de l'OF traverse la machine, quelle que soit la taille des "
                "étiquettes découpées dedans.",
                "Le stock, tenu en bobines, est converti en mètres linéaires pour "
                "être comparable : bobines × métrage par bobine de la matière. Si le "
                "métrage par bobine n'est pas renseigné sur la fiche matière, le "
                "stock et le manque restent vides.",
            ],
            "variables": [
                {"label": "Valeur source", "champ": "fiches_techniques.support",
                 "detail": "texte mappé vers une matière frontal ou complexe"},
                {"label": "Métrage", "champ": "voir « Métrage du dossier »", "unite": "m"},
                {"label": "Métrage par bobine",
                 "champ": "matieres_premieres.metres_lineaires_par_bobine",
                 "unite": "m", "detail": "sert à convertir le stock en ml"},
            ],
        },
        {
            "id": "glassine",
            "titre": "Glassine",
            "type": "calcul",
            "resume": "Besoin en mètres linéaires.",
            "formule": "Besoin (ml) = Métrage",
            "paragraphes": [
                "Même logique que le support : la glassine (le dorsal siliconé) "
                "défile sur toute la longueur de l'OF.",
                "La valeur source vient du champ « Glassine » de la fiche technique, "
                "distinct du support. Un dossier peut donc générer deux besoins "
                "bobine du même métrage.",
            ],
            "variables": [
                {"label": "Valeur source", "champ": "fiches_techniques.glassine",
                 "detail": "texte mappé vers une matière de catégorie glassine"},
                {"label": "Métrage", "champ": "voir « Métrage du dossier »", "unite": "m"},
            ],
        },
        {
            "id": "adhesif",
            "titre": "Adhésif",
            "type": "calcul",
            "resume": "Besoin en kilos, via le grammage et la surface enduite.",
            "formule": "Besoin (kg) = Grammage (g/m²) × Métrage (m) × Laize (mm) ÷ 1000 ÷ 1000",
            "paragraphes": [
                "L'adhésif se stocke et s'achète au kilo. On passe donc par la "
                "surface enduite : le métrage multiplié par la laize donne des m², "
                "que le grammage convertit en grammes, puis en kilos.",
                "Le grammage (g/m²) est une caractéristique de la référence "
                "adhésif : il se saisit sur la fiche matière. Tant qu'il n'est "
                "pas renseigné, on utilise en repli le champ « Grammage » de la "
                "fiche technique (colonne qte_au_mille).",
                "La laize retenue est celle de l'OF — la laize réellement lancée. "
                "En l'absence d'OF, on prend la laize optimale de la fiche technique, "
                "puis la laize simple.",
            ],
            "variables": [
                {"label": "Valeur source", "champ": "fiches_techniques.adhesif",
                 "detail": "texte mappé vers une matière de catégorie adhésif"},
                {"label": "Grammage", "champ": "matieres_premieres.weight_gsm",
                 "unite": "g/m²",
                 "detail": "saisi sur la fiche matière ; replis successifs : "
                           "weight_per_m2 (kg/m² × 1000), puis "
                           "fiches_techniques.qte_au_mille"},
                {"label": "Métrage", "champ": "voir « Métrage du dossier »", "unite": "m"},
                {"label": "Laize", "champ": "of_imports.laize",
                 "unite": "mm",
                 "detail": "repli : fiches_techniques.laize_optimale puis .laize"},
            ],
        },
        {
            "id": "mandrin",
            "titre": "Mandrins",
            "type": "calcul",
            "resume": "Besoin en mandrins — un par bobine produite, traduit en "
                      "tubes puis en palettes à commander.",
            "formule": "Besoin (u) = Quantité étiquettes ÷ Étiquettes par bobine · "
                       "Tubes = Mandrins × Laize module ÷ (Longueur tube − perte de coupe)",
            "paragraphes": [
                "Chaque bobine finie consomme un mandrin. Le nombre de bobines a "
                "trois sources possibles, lues dans cet ordre : le nombre de mandrins "
                "chiffré sur l'OF, la quantité de bobines de l'OF, puis la quantité "
                "d'étiquettes divisée par le nombre d'étiquettes par bobine.",
                "Ce dernier nombre vient du champ « Nb étiq./bobine » de la fiche "
                "technique ; s'il est vide, il est relu dans la phrase de "
                "conditionnement (« Bobine de 1.000 étiquettes »), sur la fiche puis "
                "sur l'OF. C'est ce qui évite qu'une fiche complète par ailleurs "
                "sorte « n.c. » sur les mandrins, les cartons et les palettes.",
                "Les mandrins ne s'achètent pas à l'unité : ils sont découpés dans "
                "des tubes. Un tube donne, une fois la perte de coupe retirée, autant "
                "de mandrins que la laize du module tient de fois dans sa longueur. "
                "La longueur du tube et le nombre de tubes par palette se saisissent "
                "sur la fiche matière du mandrin, la perte de coupe dans "
                "Paramètres → Mandrins.",
                "Ce résultat sert aussi de base au calcul des cartons.",
            ],
            "variables": [
                {"label": "Valeur source", "champ": "fiches_techniques.mandrin_dia",
                 "detail": "diamètre mandrin, mappé vers une référence mandrin"},
                {"label": "Quantité étiquettes", "champ": "of_imports.qte_etiquettes",
                 "unite": "étiq"},
                {"label": "Étiquettes par bobine",
                 "champ": "fiches_techniques.nb_etiq_bobin ou conditionnement",
                 "unite": "", "detail": "repli sur « Bobine de N étiquettes »"},
                {"label": "Mandrins / bobines de l'OF",
                 "champ": "of_imports.nb_mandrins ou qte_bobines",
                 "detail": "prioritaires quand l'OF les renseigne"},
                {"label": "Laize module", "champ": "fiches_techniques.mod_laize",
                 "unite": "mm", "detail": "hauteur du mandrin découpé dans le tube"},
                {"label": "Longueur tube", "champ": "matieres_premieres.longueur_tube_mm",
                 "unite": "mm"},
                {"label": "Tubes par palette", "champ": "matieres_premieres.unites_par_palette",
                 "unite": ""},
                {"label": "Perte de coupe", "champ": "stock_config.mandrin_perte_coupe_pct",
                 "unite": "%"},
            ],
        },
        {
            "id": "carton",
            "titre": "Cartons",
            "type": "calcul",
            "resume": "Besoin en unités — chiffré sur l'OF, sinon reconstruit "
                      "depuis le calcul des mandrins.",
            "formule": "Besoin (u) = Nb de cartons de l'OF, "
                       "sinon Nb de bobines ÷ Bobines par carton",
            "paragraphes": [
                "Quand l'OF chiffre lui-même les cartons, c'est cette valeur qui fait "
                "foi : elle décrit la commande réelle, pas une reconstitution.",
                "Sinon, le nombre de bobines est celui calculé pour les mandrins. S'il "
                "n'est pas calculable, le besoin en cartons ne l'est pas non plus.",
                "Le stock, lui, est tenu en palettes : il est converti en cartons via "
                "« Cartons par palette » de la fiche matière. Sans ce champ, le stock "
                "reste affiché comme non comparable plutôt que confondu avec un "
                "nombre de palettes.",
            ],
            "variables": [
                {"label": "Valeur source", "champ": "fiches_techniques.cartons"},
                {"label": "Cartons de l'OF", "champ": "of_imports.nb_cartons",
                 "detail": "prioritaire quand l'OF le renseigne"},
                {"label": "Nb de bobines", "champ": "voir « Mandrins »", "unite": "bobines"},
                {"label": "Bobines par carton", "champ": "fiches_techniques.nb_bobines_carton",
                 "unite": ""},
                {"label": "Cartons par palette", "champ": "matieres_premieres.unites_par_palette",
                 "unite": "", "detail": "conversion du stock, tenu en palettes"},
            ],
        },
        {
            "id": "palette",
            "titre": "Palettes",
            "type": "calcul",
            "resume": "Besoin en unités — dépend du calcul des cartons.",
            "formule": "Besoin (u) = Nb de cartons ÷ (Cartons au sol × Cartons en hauteur)",
            "paragraphes": [
                "Le plan de palettisation de la fiche technique donne le nombre de "
                "cartons par palette. Une palette entamée compte pour une fraction : "
                "le total est arrondi à l'affichage, pas dans le calcul.",
            ],
            "variables": [
                {"label": "Valeur source", "champ": "fiches_techniques.palette_type"},
                {"label": "Nb de cartons", "champ": "voir « Cartons »", "unite": "cartons"},
                {"label": "Cartons au sol", "champ": "fiches_techniques.palette_nb_cartons_sol"},
                {"label": "Cartons en hauteur", "champ": "fiches_techniques.palette_nb_cartons_hauteur"},
            ],
        },
        {
            "id": "fenetres",
            "titre": "Fenêtres 7 jours / 15 jours",
            "type": "calcul",
            "resume": "Comment un dossier est réparti dans le temps.",
            "formule": "Besoin fenêtre = Besoin total × (jours du dossier dans la fenêtre ÷ durée du dossier)",
            "paragraphes": [
                "Un dossier entièrement contenu dans la fenêtre compte pour 100 %. "
                "Un dossier entièrement après la borne compte pour 0 %.",
                "Un dossier à cheval sur la borne est réparti au prorata des jours "
                "qui tombent dans la fenêtre.",
                "Un dossier en retard (fin prévue déjà passée) compte pour 100 % : "
                "le besoin est immédiat. Un dossier sans aucune date compte aussi "
                "pour 100 %.",
            ],
            "variables": [
                {"label": "Début prévu", "champ": "planning_entries.planned_start"},
                {"label": "Fin prévue", "champ": "planning_entries.planned_end",
                 "detail": "repli : date_livraison"},
            ],
        },
        {
            "id": "stock",
            "titre": "Stock et manque",
            "type": "calcul",
            "resume": "Pourquoi le stock affiché peut différer de la fiche matière.",
            "formule": "Manque 7j = max(0 ; Besoin 7j − Stock)",
            "paragraphes": [
                "Le stock est toujours ramené dans l'unité du besoin, sinon la "
                "soustraction n'aurait pas de sens.",
                "Bobines (support, glassine) : stock en bobines × métrage par bobine "
                "→ mètres linéaires. Sans métrage par bobine renseigné, le stock "
                "reste vide.",
                "Adhésif : le stock est déjà tenu au kilo, il est utilisé tel quel.",
                "Mandrins, cartons, palettes : stock repris tel quel.",
            ],
            "variables": [
                {"label": "Stock bobines", "champ": "mp_stock_laize.quantite",
                 "unite": "bobines"},
                {"label": "Stock autres", "champ": "mp_stock.quantite"},
                {"label": "Métrage par bobine",
                 "champ": "matieres_premieres.metres_lineaires_par_bobine", "unite": "m"},
            ],
        },
    ],
}


@router.get("/api/stock/besoins-matieres/explications")
def explications(request: Request):
    """Documentation du mapping et des formules, consommée par le modal « ? »."""
    require_stock_matieres_admin(request)
    return _EXPLICATIONS
