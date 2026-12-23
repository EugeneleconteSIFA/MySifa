"""MySifa — Import OF PDF pour MyProd."""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from contextlib import nullcontext
from datetime import datetime
from io import BytesIO
from typing import Any, Optional
from zoneinfo import ZoneInfo

import pdfplumber
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response

from config import BASE_DIR, UPLOAD_DIR
from database import get_db
from services.auth_service import get_current_user, is_superadmin, require_superadmin
from app.services.documents_verite import (
    appliquer_maj, constater_remplacement, marquer_champs_manuels,
)

router = APIRouter()

_PARIS = ZoneInfo("Europe/Paris")
OF_UPLOAD_DIR = os.path.join(UPLOAD_DIR, "of")
OF_ALLOWED_ROLES = frozenset({"superadmin", "direction", "administration", "administration_ventes", "administration_technique"})

OF_REAL_FIELDS = frozenset({
    "laize", "qte_adhesif_g", "qte_adhesif_kg", "qte_au_mille",
    "qte_bobines", "mandrin_longueur", "outil_1_hauteur", "outil_2_hauteur",
})
OF_INT_FIELDS = frozenset({
    "nb_levees", "qte_etiquettes", "metrage", "nb_cartons",
    "nb_mandrins", "nb_tubes", "nb_palettes", "nb_fronts",
    "matiere_ref_id", "glassine_ref_id", "adhesif_ref_id",
    "carton_ref_id", "mandrin_ref_id", "palette_ref_id",
})

def _coerce_of_value(field: str, value):
    """Applique a une valeur saisie la meme conversion que le parsing PDF.

    Sans ca une laize tapee « 332,5 » arrivait telle quelle, en texte, dans une
    colonne REAL. Defini apres OF_REAL_FIELDS / OF_INT_FIELDS, utilise par le
    PATCH.
    """
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    if field in OF_REAL_FIELDS:
        return _clean_num(value)
    if field in OF_INT_FIELDS:
        return _clean_int(value)
    return value.strip() if isinstance(value, str) else value


OF_DATA_FIELDS = [
    "of_numero", "date_creation", "delai_client", "reference", "machine",
    "laize", "format", "matiere", "ref_matiere", "glassine", "ref_adhesif",
    "qte_adhesif_g", "qte_adhesif_kg", "adhesif_label", "qte_au_mille", "nb_levees",
    "qte_etiquettes", "qte_bobines", "metrage", "conditionnement", "tolerance",
    "cartons_type", "nb_cartons", "mandrins_dia", "mandrin_longueur", "nb_mandrins",
    "nb_tubes", "bobinettes_completes", "outil_1_forme", "outil_1_numero",
    "outil_1_angle", "outil_1_mag", "outil_1_cp", "outil_1_hauteur", "outil_1_fournisseur",
    "outil_1_nb_tours", "outil_1_vitesse", "outil_1_press_dec",
    "outil_2_nb_tours", "outil_2_vitesse", "outil_2_press_dec",
    "outil_2_forme", "outil_2_numero", "outil_2_angle", "outil_2_cp",
    "outil_alt_forme", "outil_alt_numero", "outil_alt_angle", "outil_alt_fournisseur",
    # Le reste du papier atelier — saisissable dans MySifa, absent du parseur PDF.
    "particularites", "cales_sachets", "observations", "ref_matiere_fournisseur",
    "outil_2_mag", "outil_2_hauteur", "outil_2_fournisseur",
    "plieuse_pignon", "nb_pouces", "texte_bobinettes",
    # Type de palette : UN champ, pas deux compteurs Europe/perdues.
    "palette_type", "nb_palettes",
    # Nombre de fronts retenu pour cet OF : il part de la fiche, l'ADV l'ajuste.
    "nb_fronts",
    # Références MyStock. C'est l'id qui fait foi ; la colonne texte en
    # découle (voir _appliquer_references).
    "matiere_ref_id", "glassine_ref_id", "adhesif_ref_id",
    "carton_ref_id", "mandrin_ref_id", "palette_ref_id",
]

# Retour de prod (09/12/2026) : la colonne verte « Consommation » de l'OF,
# saisie par l'ADV à la fin du dossier, mêmes noms que `t_of` d'Access.
# Hors de OF_DATA_FIELDS exprès : la réimportation d'un PDF d'OF réécrit
# toute la ligne depuis OF_DATA_FIELDS, et effacerait ce retour.
OF_RETOUR_FIELDS = [
    "consommation_quantite", "consommation_quantite_bobines",
    "consommation_metrage_necessaire", "consommation_cartons",
    "consommation_autre_carton", "consommation_mandrins", "consommation_tubes",
]
# Consommations attendues pour un retour complet : les cases vertes du modèle
# dont le théorique est rempli (consommation → théorique). « Autres cartons »
# n'a pas de théorique, la case des mandrins n'est pas verte sur le modèle.
RETOUR_ATTENDU = [
    ("consommation_quantite", "qte_etiquettes"),
    ("consommation_quantite_bobines", "qte_bobines"),
    ("consommation_metrage_necessaire", "metrage"),
    ("consommation_cartons", "nb_cartons"),
    ("consommation_tubes", "nb_tubes"),
]


def _vrai(v: Any) -> bool:
    return str(v if v is not None else "").strip().lower() not in ("", "0", "false", "non", "none", "null")


# États d'un OF pour le filtre de la liste (09/12/2026).
ETATS_OF = ("non_planifie", "a_produire", "retour", "termine", "archive", "scan_attendu")


# (colonne d'id, colonne texte imprimée sur le document)
REFERENCES_OF = [
    ("matiere_ref_id",  "matiere"),
    ("glassine_ref_id", "glassine"),
    ("adhesif_ref_id",  "adhesif_label"),
    ("carton_ref_id",   "cartons_type"),
    ("mandrin_ref_id",  "mandrins_dia"),
    ("palette_ref_id",  "palette_type"),
]

REFERENCES_FT = [
    ("support_ref_id",  "support"),
    ("glassine_ref_id", "glassine"),
    ("adhesif_ref_id",  "adhesif"),
    ("carton_ref_id",   "cartons"),
    ("mandrin_ref_id",  "mandrin_dia"),
    ("palette_ref_id",  "palette_type"),
]

# Un nombre tel que l'OF l'imprime : milliers séparés par une espace (simple,
# insécable ou fine), décimales après une virgule (« 3 080,00 », « 1 368,3 »).
# `[\d,\.]+` s'arrêtait à la première espace : « 3 080,00 » bobines devenait
# 3 (relevé du 11/12/2026, OF 9932219 à 9932290 ; ~95 OF importés touchés).
_NOMBRE = r"(\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[,\.]\d+)?|[\d,\.]+)"

_PATTERNS = {
    # Tout ce qui suit « OF n° », jusqu'à la case voisine : « 9932980 - L12 »,
    # « Stock 1153/0005 ». S'arrêter aux premiers chiffres coupait le numéro et
    # créait un second OF à côté de celui d'Access (22/12/2026).
    "of_numero": (r"\bOF\s*(?:n[°o]\s*:?|:)[ \t]*(?!Date cr|D[eé]lai|Contr[oô]l)"
                  r"(\S[^\n]*?)(?=\s*(?:Date cr[eé]a|D[eé]lai client|Contr[oô]l[eé])|\n|$)"),
    "date_creation": r"Date cr[eé]a\.\s*([\d/]+)",
    "delai_client": r"D[eé]lai client\s*([\d/]+)",
    "reference": r"R[eé]f\s*:\s*([\w/]+)",
    "machine": r"Machine\s*:\s*(.+?)(?:\n|$)",
    # ([\d,\.]+) et non (\d+) : une laize "332,5" etait tronquee a 332,
    # et l'erreur se propageait dans le calcul adhesif de MyStock.
    "laize": r"Laize\s+([\d,\.]+)",
    "format": r"Format\s*:\s*([\d x]+mm)",
    "matiere": r"Mati[eè]re\s+(.+?)(?:\n|$)",
    "ref_adhesif": r"R[eé]f,?\s*Adh[eé]sif\s+(\d+)",
    "qte_adhesif_g": r"Qt[eé]\s*:\s*([\d,\.]+)\s*g",
    "qte_adhesif_kg": r"Qt[eé] totale\s+" + _NOMBRE + r"\s*kg",
    "qte_au_mille": r"Quantit[eé] au mille\s+([\d,\.]+)",
    "nb_levees": r"Nb de lev[eé]es\s+(\d+)",
    "qte_etiquettes": r"Quantit[eé] [eé]tiq\.\s+([\d\s]+)",
    "qte_bobines": r"Quantit[eé] bobines\s+" + _NOMBRE,
    "metrage": r"M[eé]trage\s+([\d\s]+)",
    "conditionnement": r"Conditionnement[ \t]+(.+?)(?:\n|$)",
    "tolerance": r"Tol[eé]rance[ \t]+(.+?)(?:\n|$)",
    "cartons_type": r"Cartons\s+(Carton.+?)(?:\n|$)",
    "mandrins_dia": r"Mandrins dia\.[ \t]+(.+?)(?:Long\.|$)",
    "mandrin_longueur": r"Long\.\s+([\d,\.]+)",
    "nb_cartons": r"Cartons\s+(\d+)(?!\s*x)",
    "nb_mandrins": r"Mandrins\s+(\d+)",
    "nb_tubes": r"Tubes\s+(\d+)",
    "bobinettes_completes": r"Bobinettes compl[eè]tes\s+(\w+)",
}


def _now_paris_iso() -> str:
    return datetime.now(_PARIS).replace(tzinfo=None).strftime("%Y-%m-%dT%H:%M:%S")


# Date de création comparable, en SQL. Access l'envoie au format français
# (« 05/11/2026 »), MySifa l'écrit en ISO (« 2026-11-12 ») : triées comme du
# texte, un OF créé aujourd'hui passait derrière tous les « 3x/… » et
# « 2x/… » d'Access, et n'apparaissait jamais en tête de liste. À date
# égale, le dernier enregistré d'abord.
_SQL_DATE_CREATION_BRUTE = (
    "CASE WHEN substr(COALESCE(o.date_creation,''),3,1) = '/' "
    "THEN substr(o.date_creation,7,4)||'-'||substr(o.date_creation,4,2)||'-'||substr(o.date_creation,1,2) "
    "ELSE substr(COALESCE(o.date_creation, o.date_import),1,10) END"
)
# Une date de création dans le FUTUR n'en est pas une : c'est une faute de
# frappe dans Access (« Reliquat M,715 - L7 », créé le 18/12/2026, arrivé le
# 02/06/2026). Triée telle quelle, elle restait en tête de liste pendant des
# mois. On prend alors la date d'arrivée dans MySifa.
_SQL_DATE_CREATION_ISO = (
    "CASE WHEN (" + _SQL_DATE_CREATION_BRUTE + ") > date('now','localtime') "
    "THEN substr(COALESCE(o.date_import,''),1,10) "
    "ELSE (" + _SQL_DATE_CREATION_BRUTE + ") END"
)


# Le scan de l'OF terminé (papier atelier annoté, MyProd › Scans d'OF) : relié
# par l'identifiant de l'OF, sinon par son numéro. Le dernier en date.
# Un scan écarté n'est plus celui de l'OF (29/11/2026 : il restait « Scan reçu »).
# Règle scan → OF : vit dans of_scan_lecture (importable sans FastAPI).
from app.services.of_texte_colonnes import sans_libelle_voisin  # noqa: E402
from app.services.of_scan_lecture import SQL_SCAN_DE_OF as _SQL_SCAN_DE_OF  # noqa: E402
# Les dossiers d'un OF : `of_import_id` (premier OF) OU un lien de
# `planning_of_links` (OF en second sur un dossier). Une seule définition
# (29/11/2026) : « terminé », « scan attendu » et l'onglet Attendus ne
# voyaient que le premier OF — 17 OF en prod n'étaient jamais terminés.
_SQL_DOSSIER_DE_OF = (
    "(pe.of_import_id = o.id OR pe.id IN "
    "(SELECT l.planning_entry_id FROM planning_of_links l WHERE l.of_import_id = o.id))"
)
_SQL_DERNIER_SCAN = (
    "SELECT d.id FROM produit_documents d WHERE " + _SQL_SCAN_DE_OF +
    " ORDER BY d.id DESC LIMIT 1"
)
# date_document mêle « 24/06/2026 » et l'ISO : comparable une fois converti.
_SQL_DATE_SCAN = (
    "CASE WHEN substr(COALESCE(d.date_document,''),3,1) = '/' "
    "THEN substr(d.date_document,7,4)||'-'||substr(d.date_document,4,2)||'-'||substr(d.date_document,1,2) "
    "ELSE substr(COALESCE(d.date_document, d.importe_le),1,10) END"
)


def _scan_public(r) -> dict:
    return {"id": r["id"], "of_numero": r["of_numero"], "date": r["date_scan"],
            "ref_produit": r["ref_produit_norm"], "nb_pages": r["nb_pages"]}


def _require_of_access(request: Request) -> dict:
    user = get_current_user(request)
    if user.get("role") not in OF_ALLOWED_ROLES:
        raise HTTPException(status_code=403, detail="Accès réservé à l'administration")
    return user


def _clean_num(raw: Optional[str]) -> Optional[float]:
    if raw is None:
        return None
    s = re.sub(r"[ \u00a0\u202f]", "", str(raw).strip()).replace(",", ".")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _clean_int(raw: Optional[str]) -> Optional[int]:
    f = _clean_num(raw)
    if f is None:
        return None
    return int(round(f))


def _normalize_field(key: str, value: Optional[str]) -> Any:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if key in OF_REAL_FIELDS:
        return _clean_num(text)
    if key in OF_INT_FIELDS:
        return _clean_int(text)
    return text


def _extract_pdf_text(content: bytes) -> str:
    parts: list[str] = []
    with pdfplumber.open(BytesIO(content)) as pdf:
        for page in pdf.pages:
            parts.append(page.extract_text() or "")
    return "\n".join(parts)


def parse_of_pdf(content: bytes) -> dict[str, Any]:
    text = _extract_pdf_text(content)
    if not text.strip():
        raise HTTPException(status_code=400, detail="PDF illisible ou vide.")

    result: dict[str, Any] = {k: None for k in OF_DATA_FIELDS}
    for key, pattern in _PATTERNS.items():
        m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if m:
            # Sans le libellé de la colonne de droite, lu sur la même ligne.
            result[key] = _normalize_field(key, sans_libelle_voisin(key, m.group(1)))
    return result


def _coerce_payload(data: dict) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in OF_DATA_FIELDS:
        raw = data.get(key)
        if raw is None or raw == "":
            out[key] = None
            continue
        if key in OF_REAL_FIELDS:
            out[key] = _clean_num(str(raw))
        elif key in OF_INT_FIELDS:
            out[key] = _clean_int(str(raw))
        else:
            out[key] = str(raw).strip()
    return out


def _appliquer_references(conn, valeurs: dict, liens) -> list:
    """Réécrit la colonne texte à partir de la référence MyStock choisie.

    C'est ici que se joue « la référence fait foi ». Laisser le client poster
    les deux, c'est accepter qu'ils divergent : un jour la désignation change
    dans MyStock, le document garde l'ancienne, et le rapprochement qu'on
    voulait supprimer revient par la fenêtre. Le serveur écrit donc lui-même
    le texte, depuis l'id.

    Un id à `None` explicite détache la référence sans effacer le texte : un
    OF venu d'Access porte un libellé qu'aucune référence ne recouvre encore,
    et le perdre serait perdre la seule chose qu'on sache de sa matière.
    """
    ecrits = []
    for col_id, col_txt in liens:
        if col_id not in valeurs:
            continue
        ref_id = valeurs.get(col_id)
        if ref_id in (None, "", 0):
            valeurs[col_id] = None
            continue
        row = conn.execute(
            "SELECT designation FROM matieres_premieres WHERE id=?", (int(ref_id),)
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=400,
                detail="Référence matière %s introuvable." % ref_id,
            )
        valeurs[col_id] = int(ref_id)
        valeurs[col_txt] = row["designation"]
        ecrits.append(col_txt)
    return ecrits


def _row_dict(row) -> dict:
    return dict(row) if row else {}


@router.post("/api/of/parse")
async def parse_of(request: Request, file: UploadFile = File(...)):
    _require_of_access(request)
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Fichier PDF requis.")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Fichier vide.")
    return parse_of_pdf(content)


# ─────────────────────────────────────────────────────────────────────────────
# Dédoublonnage & rattachement des OF au planning
#
# Deux sources de vérité coexistent pour « quel OF est affiché sur un dossier » :
#   - planning_entries.of_import_id → lu par le slot du planning (quantité,
#     pastille OF, traçabilité) ;
#   - planning_of_links (ORDER BY position) → lu par le panneau OF du dossier,
#     dont l'iframe d'aperçu.
# L'import PDF ne mettait à jour que la première : un ré-import affichait donc
# la bonne quantité dans le slot tout en laissant l'aperçu figé sur le PDF
# d'origine. Les helpers ci-dessous alignent systématiquement les deux.
# ─────────────────────────────────────────────────────────────────────────────


def _archive_of_pdf(pdf_filename: Optional[str]) -> None:
    """Déplace le PDF d'un OF remplacé dans of/_archive/.

    On ne supprime jamais : en cas de ré-import erroné, l'ancien aperçu reste
    récupérable à la main sur le serveur.
    """
    if not pdf_filename:
        return
    src = os.path.join(OF_UPLOAD_DIR, pdf_filename)
    if not os.path.isfile(src):
        return
    try:
        archive_dir = os.path.join(OF_UPLOAD_DIR, "_archive")
        os.makedirs(archive_dir, exist_ok=True)
        stamp = datetime.now(_PARIS).replace(tzinfo=None).strftime("%Y%m%d_%H%M%S")
        os.replace(src, os.path.join(archive_dir, f"{stamp}__{pdf_filename}"))
    except OSError:
        pass


def _promote_of_link(conn, entry_id: int, of_id: int, created_by: str) -> None:
    """Fait de `of_id` l'OF actif du dossier planning `entry_id`.

    Les autres liens sont décalés d'un cran (ils restent accessibles dans les
    sous-onglets du panneau OF), celui-ci passe en position 0. Le trigger
    trg_planning_of_links_after_insert resynchronise of_import_id sur un
    INSERT ; sur un simple repositionnement il ne se déclenche pas, on aligne
    donc la colonne explicitement.
    """
    conn.execute(
        "UPDATE planning_of_links SET position = position + 1 "
        "WHERE planning_entry_id = ? AND of_import_id != ?",
        (entry_id, of_id),
    )
    cur = conn.execute(
        "UPDATE planning_of_links SET position = 0 "
        "WHERE planning_entry_id = ? AND of_import_id = ?",
        (entry_id, of_id),
    )
    if cur.rowcount == 0:
        conn.execute(
            "INSERT INTO planning_of_links "
            "(planning_entry_id, of_import_id, position, created_by, created_at) "
            "VALUES (?, ?, 0, ?, ?)",
            (entry_id, of_id, created_by, _now_paris_iso()),
        )
    else:
        conn.execute(
            "UPDATE planning_entries SET of_import_id = ? WHERE id = ?",
            (of_id, entry_id),
        )


def _autolink_of_to_planning(of_id: int, of_numero: Optional[str],
                             created_by: str = "of_import") -> int:
    """Relie l'OF `of_id` aux dossiers planning dont le numero_of correspond.

    Retourne le nombre de dossiers rattachés. Idempotent.
    """
    num = (of_numero or "").strip()
    if not num:
        return 0
    linked = 0
    try:
        with get_db() as conn:
            rows = conn.execute(
                "SELECT id FROM planning_entries "
                "WHERE LOWER(TRIM(numero_of)) = LOWER(TRIM(?))",
                (num,),
            ).fetchall()
            targets = {int(r["id"]) for r in rows}

            # Élargissement : un dossier nommé "9932163 Reliquat 2" ou
            # "9932376-377" ne matche pas l'égalité stricte. On rattrape par
            # token numérique, en se limitant aux dossiers encore non liés et
            # non arbitrés manuellement — on ne vole jamais un lien existant.
            try:
                tokens = _of_tokens(num)
                if tokens:
                    like_sql, like_params = _sql_tokens("numero_of", tokens)
                    extra = conn.execute(
                        "SELECT id, numero_of FROM planning_entries "
                        "WHERE (" + like_sql + ") "
                        "AND of_import_id IS NULL "
                        "AND COALESCE(of_link_user_managed, 0) = 0",
                        tuple(like_params),
                    ).fetchall()
                    for r in extra:
                        if int(r["id"]) in targets:
                            continue
                        if any(_of_token_present(t, r["numero_of"]) for t in tokens):
                            targets.add(int(r["id"]))
            except Exception:
                pass  # colonne absente / base ancienne : on garde l'exact

            for entry_id in sorted(targets):
                _promote_of_link(conn, entry_id, of_id, created_by)
                linked += 1
            conn.commit()
    except Exception:
        # Base sans planning_of_links (migration v108 non appliquée) :
        # on retombe sur le comportement historique.
        try:
            with get_db() as conn_fb:
                conn_fb.execute(
                    """UPDATE planning_entries SET of_import_id = ?
                       WHERE LOWER(TRIM(numero_of)) = LOWER(TRIM(?))
                         AND (of_import_id IS NULL OR of_import_id != ?)""",
                    (of_id, num, of_id),
                )
                conn_fb.commit()
        except Exception:
            pass
    return linked


@router.post("/api/of/validate")
async def validate_of(
    request: Request,
    file: UploadFile = File(...),
    data: str = Form(...),
):
    user = _require_of_access(request)
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Fichier PDF requis.")
    try:
        payload = json.loads(data)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Données JSON invalides.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Données JSON invalides.")

    fields = _coerce_payload(payload)
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Fichier vide.")

    os.makedirs(OF_UPLOAD_DIR, exist_ok=True)
    of_num = (fields.get("of_numero") or "inconnu").strip()
    safe_of = re.sub(r"[^\w\-]+", "_", str(of_num))
    ts = datetime.now(_PARIS).replace(tzinfo=None).strftime("%Y%m%d_%H%M%S")
    pdf_filename = f"{safe_of}_{ts}.pdf"
    dest_path = os.path.join(OF_UPLOAD_DIR, pdf_filename)
    with open(dest_path, "wb") as f:
        f.write(content)

    now = _now_paris_iso()
    imported_by = user.get("nom") or user.get("email") or str(user.get("id", ""))
    of_num_clean = (fields.get("of_numero") or "").strip()
    tail_cols = ["pdf_filename", "date_import", "imported_by", "statut"]
    tail_vals = [pdf_filename, now, imported_by, "valide"]

    # Ré-import d'un numéro d'OF déjà présent → on remplace la ligne existante
    # au lieu d'empiler un doublon. Avant, chaque ré-import créait une ligne de
    # plus et l'aperçu continuait de pointer sur la toute première version.
    # Le match est volontairement strict (of_numero exact, à la casse près) :
    # « 9932056 » et « Reliquat 9932056 » restent deux OF distincts.
    replaced_id = None
    replaced_pdf = None
    with get_db() as conn:
        if of_num_clean:
            # Même numéro, à l'écriture près (`of_doublons.trouver_of`).
            # « Reliquat 9932056 » ne doit jamais être confondu avec
            # « 9932056 » : ce sont deux OF distincts.
            from app.services.of_doublons import trouver_of
            matches = trouver_of(conn, of_num_clean, fields.get("reference"))
            # Tri stable : on remplace en priorité la ligne qui porte déjà un
            # PDF, sinon la plus ancienne (celle poussée par access_bridge).
            matches.sort(key=lambda r: int(r["id"]))
            matches.sort(key=lambda r: 0 if (r["pdf_filename"] or "").strip() else 1)
            if matches:
                replaced_id = int(matches[0]["id"])
                replaced_pdf = matches[0]["pdf_filename"]
                # L'écriture déjà en base reste : Access retrouve l'OF par elle.
                fields["of_numero"] = matches[0]["of_numero"]

        if replaced_id is not None:
            # Photo de la ligne AVANT réécriture. Le remplacement est un geste
            # délibéré et le papier fait foi — on ne l'arbitre pas. Mais si un
            # chiffre de calcul change sous une validation déjà acquise, cette
            # validation ne vaut plus rien : `constater_remplacement` la retire
            # et journalise ce qui a bougé.
            avant = dict(conn.execute(
                "SELECT * FROM of_imports WHERE id = ?", (replaced_id,)
            ).fetchone())
            # Le papier remplace tout : les corrections d'avant n'ont plus d'objet.
            set_cols = list(OF_DATA_FIELDS) + tail_cols + ["champs_corriges", "cases_libres"]
            set_sql = ", ".join(f"{c} = ?" for c in set_cols)
            vals = [fields.get(c) for c in OF_DATA_FIELDS] + tail_vals + [None, None, replaced_id]
            conn.execute(f"UPDATE of_imports SET {set_sql} WHERE id = ?", vals)
            constater_remplacement(
                conn, "of_imports", replaced_id, avant,
                origine="import_pdf", auteur=imported_by,
            )
            if avant.get("source") == "mysifa":
                # Le PDF est la version Access d'un OF saisi ici.
                from app.services.of_comparaison import noter
                noter(conn, replaced_id, avant, dict(conn.execute(
                    "SELECT * FROM of_imports WHERE id = ?", (replaced_id,)).fetchone()))
            conn.commit()
            new_id = replaced_id
        else:
            cols = list(OF_DATA_FIELDS) + tail_cols
            placeholders = ", ".join("?" * len(cols))
            values = [fields.get(c) for c in OF_DATA_FIELDS] + tail_vals
            cur = conn.execute(
                f"INSERT INTO of_imports ({', '.join(cols)}) VALUES ({placeholders})",
                values,
            )
            new_id = cur.lastrowid
            # Ce que le PDF a rempli vient d'un humain : Access ne l'écrase pas.
            marquer_champs_manuels(
                conn, "of_imports", new_id,
                [c for c in OF_DATA_FIELDS
                 if fields.get(c) is not None
                 and str(fields.get(c)).strip() != ""],
            )
            conn.commit()

    if replaced_pdf and replaced_pdf != pdf_filename:
        _archive_of_pdf(replaced_pdf)

    # Auto-link : relier les dossiers planning dont le numero_of correspond,
    # en plaçant cet OF en position 0 (slot ET aperçu pointent sur la même ligne).
    linked = _autolink_of_to_planning(new_id, of_num_clean, created_by="of_import")
    _invalidate_pending_count_cache()

    return {
        "id": new_id,
        "pdf_filename": pdf_filename,
        "replaced": replaced_id is not None,
        "linked_entries": linked,
    }


@router.get("/api/of/list")
def list_of_imports(request: Request):
    user = _require_of_access(request)
    q      = (request.query_params.get("q")      or "").strip()
    offset = int(request.query_params.get("offset") or 0)
    limit  = int(request.query_params.get("limit")  or 50)
    limit  = min(limit, 200)   # plafond de sécurité

    # Filtres (09/12/2026) : état du retour de prod, origine, machine. Les
    # compteurs de chaque état suivent la recherche et les deux autres filtres.
    etat   = (request.query_params.get("etat")   or "").strip()
    source = (request.query_params.get("source") or "").strip()
    mach   = (request.query_params.get("machine") or "").strip()
    if etat not in ETATS_OF + ("doublon",):
        etat = ""
    if source not in ("access", "mysifa", "pdf"):
        source = ""

    from app.services.fiche_choix import cle_machine, sql_cle_machine
    filtres = ""
    params: list = []
    if q:
        like = f"%{q}%"
        filtres += """ AND (
            LOWER(COALESCE(o.of_numero,''))    LIKE LOWER(?)
         OR LOWER(COALESCE(o.reference,''))   LIKE LOWER(?)
         OR LOWER(COALESCE(o.machine,''))     LIKE LOWER(?)
         OR LOWER(COALESCE(o.delai_client,'')) LIKE LOWER(?)
        )"""
        params += [like, like, like, like]
    if source:
        # Un OF sans origine est un OF d'avant la colonne : il vient d'Access,
        # ou d'un PDF s'il en porte un.
        filtres += (" AND COALESCE(NULLIF(o.source,''), CASE WHEN COALESCE(o.pdf_filename,'') <> ''"
                    " THEN 'pdf' ELSE 'access' END) = ?")
        params.append(source)
    if mach:
        filtres += f" AND {sql_cle_machine('o.machine')} = ?"
        params.append(cle_machine(mach))

    # Un OF, un état. « Retour de prod à saisir » : tous ses dossiers sont
    # terminés au planning et l'ADV n'a pas coché « Terminé ». Les dossiers
    # d'un OF par UNION plutôt que par la jointure en OU de
    # _SQL_DOSSIER_DE_OF : 8 ms contre 430 sur les 1 204 OF de la prod.
    sql_etats = f"""WITH d AS (
            SELECT pe.of_import_id AS of_id, pe.id AS pe_id, pe.statut, pe.planned_end
              FROM planning_entries pe WHERE pe.of_import_id IS NOT NULL
            UNION
            SELECT l.of_import_id, pe.id, pe.statut, pe.planned_end
              FROM planning_of_links l JOIN planning_entries pe ON pe.id = l.planning_entry_id
        ), a AS (
            SELECT of_id, COUNT(*) AS n,
                   MIN(CASE WHEN statut = 'termine' THEN 1 ELSE 0 END) AS t,
                   MAX(substr(COALESCE(planned_end, ''), 1, 10)) AS fin
              FROM d GROUP BY of_id
        )
        SELECT o.id, COALESCE(a.n, 0) AS n, COALESCE(a.t, 0) AS t, a.fin AS fin,
               COALESCE(o.termine, 0) AS ck,
               LOWER(TRIM(COALESCE(o.of_numero, ''))) AS num,
               {_SQL_DATE_CREATION_ISO} AS tri
          FROM of_imports o
          LEFT JOIN a ON a.of_id = o.id
         WHERE 1=1 {filtres}"""

    # Avant OF_SUIVI_DEPUIS, un OF non planifié ou en retour de prod n'est
    # plus à traiter : « Archives » (09/12/2026). Sa date est la plus récente
    # de sa création et de la fin de son dernier dossier — un OF de novembre
    # produit en décembre reste à traiter. À produire et Terminés ne
    # s'archivent pas.
    from config import OF_SUIVI_DEPUIS
    depuis = str(OF_SUIVI_DEPUIS or "")[:10]

    with get_db() as conn:
        # Scan sans numéro arrivé avant son OF : relié dès qu'on regarde (12/12/2026).
        try:
            from app.services.of_scan_lecture import rattraper_par_nom
            rattraper_par_nom(conn)
        except Exception:
            pass
        # Scans d'OF : la règle de _SQL_SCAN_DE_OF (rattaché à l'OF, ou même
        # numéro), en une lecture plutôt qu'une sous-requête par OF.
        scans_id, scans_num = set(), set()
        for d in conn.execute("SELECT of_import_id, LOWER(TRIM(COALESCE(of_numero,''))) AS num "
                              "FROM produit_documents WHERE statut != 'ecarte'"):
            if d["of_import_id"]:
                scans_id.add(int(d["of_import_id"]))
            if d["num"]:
                scans_num.add(d["num"])
        # Troisième voie de _SQL_SCAN_DE_OF : numéro contenu dans un seul OF.
        for d in conn.execute(
                "SELECT (SELECT MAX(o3.id) FROM of_imports o3 WHERE o3.of_numero LIKE '%' || TRIM(d.of_numero) || '%') AS oid "
                "  FROM produit_documents d WHERE d.statut != 'ecarte' AND d.of_import_id IS NULL "
                "   AND length(TRIM(COALESCE(d.of_numero,''))) >= 6 "
                "   AND (SELECT COUNT(*) FROM of_imports o3 WHERE o3.of_numero LIKE '%' || TRIM(d.of_numero) || '%') = 1"):
            if d["oid"]:
                scans_id.add(int(d["oid"]))

        # Doublons possibles (22/12/2026) : chaque OF et ceux qui lui ressemblent.
        from app.services.of_doublons import origine, paires, paires_sures
        doubles: dict = {}
        toutes = paires(conn)
        for p in toutes:
            doubles.setdefault(p["a"], []).append(p["b"])
            doubles.setdefault(p["b"], []).append(p["a"])

        compte = {k: 0 for k in ("tous",) + ETATS_OF + ("doublon",)}
        retenus = []
        for r in conn.execute(sql_etats, params):
            prod_t = bool(r["n"] and r["t"])
            e = ("termine" if r["ck"] else "retour" if prod_t
                 else "a_produire" if r["n"] else "non_planifie")
            if e in ("retour", "non_planifie") and depuis:
                derniere = max(str(r["tri"] or "")[:10], str(r["fin"] or "")[:10])
                if derniere < depuis:
                    e = "archive"
            scan = int(r["id"]) in scans_id or (r["num"] and r["num"] in scans_num)
            attendu = prod_t and not scan and e != "archive"
            compte["tous"] += 1
            compte[e] += 1
            if attendu:
                compte["scan_attendu"] += 1
            double = int(r["id"]) in doubles
            if double:
                compte["doublon"] += 1
            if (not etat or etat == e or (etat == "scan_attendu" and attendu)
                    or (etat == "doublon" and double)):
                retenus.append((r["tri"] or "", int(r["id"]), e, prod_t))
        retenus.sort(key=lambda x: (x[0], x[1]), reverse=True)
        total = len(retenus)
        page = retenus[offset:offset + limit]
        etat_de = {i: (e, p) for _t, i, e, p in page}
        ids = list(etat_de)

        rows = []
        if ids:
            marques = ",".join("?" * len(ids))
            par_id = {int(r["id"]): r for r in conn.execute(
                f"""SELECT
                        o.id, o.of_numero, o.reference, o.machine, o.delai_client,
                        o.format, o.date_creation, o.qte_etiquettes, o.qte_bobines,
                        o.metrage, o.matiere, o.conditionnement, o.outil_1_numero,
                        o.nb_mandrins, o.nb_cartons, o.nb_tubes,
                        o.date_import, o.statut, o.pdf_filename, o.imported_by, o.source,
                        o.termine, o.termine_par, o.termine_le,
                        ({_SQL_DERNIER_SCAN}) AS scan_id,
                        (SELECT COUNT(*) FROM planning_entries pe WHERE {_SQL_DOSSIER_DE_OF}) AS nb_dossiers
                    FROM of_imports o
                    WHERE o.id IN ({marques})""",
                ids,
            )}
            rows = [par_id[i] for i in ids if i in par_id]
        dossiers = _dossiers_des_of(conn, [int(r["id"]) for r in rows])
        # Écarts entre chaque OF et son dossier à produire (26/11/2026).
        try:
            from app.routers.of_planning import concordance_paires
            conc = concordance_paires(conn, [(d["id"], o) for o, d in dossiers.items()
                                             if d.get("statut") in ("attente", "en_cours")])
            for o, d in dossiers.items():
                ecs = conc.get((d["id"], o))
                if ecs:
                    d["ecarts"] = [{"libelle": e["libelle"], "avant": e["avant"], "apres": e["apres"]} for e in ecs]
        except Exception:
            pass
        machines = _machines_des_of(conn)
        n_surs = len(paires_sures(conn, toutes)) if etat == "doublon" else 0
        # Outil de comparaison MySifa / Access : superadmins seulement.
        compares: dict = {}
        if is_superadmin(user):
            from app.services.of_comparaison import nombres_ecarts
            compares = nombres_ecarts(conn, ids)
        lies = sorted({j for i in ids for j in doubles.get(i, [])})
        numeros = {int(r["id"]): r["of_numero"] for r in conn.execute(
            "SELECT id, of_numero FROM of_imports WHERE id IN (%s)" % ",".join("?" * len(lies)), lies)} if lies else {}

    return {
        "total":  total,
        "offset": offset,
        "limit":  limit,
        "compte": compte,
        "doublons_surs": n_surs,
        "suivi_depuis": depuis,
        "machines": machines,
        "rows":   [{**_row_dict(r), "lie": bool(r["nb_dossiers"]),
                    "etat": etat_de[int(r["id"])][0],
                    "production_terminee": etat_de[int(r["id"])][1],
                    "termine": bool(r["termine"]),
                    "origine": origine(dict(r)),
                    **({"ecarts_access": compares[int(r["id"])]} if int(r["id"]) in compares else {}),
                    "doublons": [{"id": j, "of_numero": numeros.get(j)} for j in doubles.get(int(r["id"]), [])],
                    "dossier": dossiers.get(int(r["id"]))} for r in rows],
    }


def _machines_des_of(conn) -> list:
    """Les machines portées par les OF, une fois chacune malgré la casse et les
    accents (« COHESIO 1 » d'Access = « Cohésio 1 »), sous le nom du planning
    quand il la connaît. Valeur du filtre : le nom affiché."""
    from app.services.fiche_choix import cle_machine
    noms = {}
    for m in conn.execute("SELECT nom FROM machines ORDER BY COALESCE(actif,1) DESC, id"):
        noms.setdefault(cle_machine(m["nom"]), m["nom"])
    vues: dict = {}
    for r in conn.execute("SELECT machine, COUNT(*) AS n FROM of_imports "
                          "WHERE TRIM(COALESCE(machine,'')) <> '' GROUP BY machine ORDER BY n DESC"):
        cle = cle_machine(r["machine"])
        if not cle:
            continue
        if cle not in vues:
            vues[cle] = {"nom": noms.get(cle) or r["machine"].strip(), "n": 0}
        vues[cle]["n"] += r["n"]
    return sorted(vues.values(), key=lambda m: (-m["n"], m["nom"]))


def _dossiers_des_of(conn, ids: list) -> dict:
    """Le dossier de planning de chaque OF, pour la colonne « Dossier » de la
    liste (22/11/2026) : l'OF dit où il en est. Le lien en tête de
    `planning_of_links` d'abord, sinon la colonne `of_import_id`."""
    if not ids:
        return {}
    ph = ",".join("?" * len(ids))
    out: dict = {}
    try:
        lignes = conn.execute(
            f"""SELECT x.of_id, pe.id, pe.reference, pe.statut, pe.a_placer, pe.machine_id,
                       m.nom AS machine
                  FROM (SELECT l.of_import_id AS of_id, l.planning_entry_id AS pe_id, l.position AS rang
                          FROM planning_of_links l WHERE l.of_import_id IN ({ph})
                        UNION ALL
                        SELECT p.of_import_id, p.id, 999 FROM planning_entries p WHERE p.of_import_id IN ({ph})) x
                  JOIN planning_entries pe ON pe.id = x.pe_id
                  LEFT JOIN machines m ON m.id = pe.machine_id
                 ORDER BY x.rang, pe.id DESC""",
            list(ids) + list(ids)).fetchall()
    except Exception:
        return {}
    for r in lignes:
        out.setdefault(int(r["of_id"]), {
            "id": r["id"], "reference": r["reference"], "statut": r["statut"],
            "a_placer": bool(int(r["a_placer"] or 0)), "machine_id": r["machine_id"],
            "machine": r["machine"]})
    return out


@router.patch("/api/of/{of_id}")
async def update_of_import(of_id: int, request: Request):
    """Modifier les champs éditables d'un OF importé."""
    user = _require_of_access(request)
    body = await request.json()

    # Tous les champs metier de l'OF sont corrigeables. L'ancienne liste de 15
    # champs filtrait les 27 autres EN SILENCE : la modale postait 42 cles,
    # l'interface affichait « OF mis a jour » et la valeur ne bougeait pas.
    # `laize` en faisait partie, alors qu'elle alimente le calcul adhesif MyStock.
    EDITABLE = frozenset(OF_DATA_FIELDS) | frozenset(OF_RETOUR_FIELDS)
    # Cles techniques que la modale peut renvoyer sans qu'il faille les ecrire.
    IGNORABLES = frozenset({"id", "statut", "pdf_filename", "date_import", "imported_by",
                            "fiche_id", "champs_corriges", "cases_libres", "fiche_maj",
                            "termine"})

    updates = {k: _coerce_of_value(k, v) for k, v in body.items() if k in EDITABLE}
    ignores = sorted(k for k in body if k not in EDITABLE and k not in IGNORABLES)
    if "champs_corriges" in body:
        from app.services.of_proposition import lire_corriges
        updates["champs_corriges"] = json.dumps(lire_corriges(body.get("champs_corriges")))
    if "cases_libres" in body:
        from app.services.of_pdf_generator import lire_cases_libres
        updates["cases_libres"] = json.dumps(lire_cases_libres(body.get("cases_libres")), ensure_ascii=False)
    if not updates and "termine" not in body:
        raise HTTPException(
            status_code=400,
            detail="Aucun champ modifiable fourni."
                   + (" Champs inconnus : " + ", ".join(ignores) if ignores else ""),
        )

    qui = (user.get("nom") or user.get("email") or "").strip() or None
    with get_db() as conn:
        row = conn.execute("SELECT id, termine FROM of_imports WHERE id=?", (of_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="OF introuvable.")
        # Case « Terminé » : cochée par l'ADV quand elle a saisi son retour de
        # prod. Qui et quand ne bougent que si la case change d'état.
        if "termine" in body and body.get("termine") is not None:
            coche = 1 if _vrai(body.get("termine")) else 0
            if coche != int(row["termine"] or 0):
                updates["termine"] = coche
                updates["termine_par"] = qui if coche else None
                updates["termine_le"] = time.strftime("%Y-%m-%dT%H:%M:%S") if coche else None
        _appliquer_references(conn, updates, REFERENCES_OF)
        from app.services.of_proposition import libelles_de_la_fiche
        libelles_de_la_fiche(conn, updates, body.get("fiche_id"))
        # Une correction humaine a le dernier mot (`proteger_manuels=False`) et
        # devient protegee a son tour (`marquer_manuels=True`) : le prochain
        # sync Access ne la reecrira pas. Elle perime aussi la validation si
        # elle touche un chiffre de calcul — c'est le meme risque qu'une
        # modification venue d'Access, et corriger n'est pas relire.
        fiche_ecrite = _appliquer_fiche_en_attente(conn, body.get("fiche_maj"), qui)
        maj = appliquer_maj(
            conn, "of_imports", of_id, updates,
            origine="manuel", auteur=qui,
            proteger_manuels=False,
            marquer_manuels=True,
            autoriser_effacement=True,
        )
        conn.commit()
    # `ignored` non vide = des champs postes n'ont pas ete ecrits. On le remonte
    # plutot que de laisser croire a une mise a jour complete.
    return {"updated": True, "id": of_id,
            "updated_fields": maj["ecrits"], "ignored": ignores,
            "fiche": fiche_ecrite,
            "validation_retiree": maj["invalide"],
            "motif_validation": maj["motif"]}


@router.get("/api/of/planning/{entry_id}")
def get_of_for_planning_entry(entry_id: int, request: Request):
    get_current_user(request)  # authentification simple, pas de rôle requis
    with get_db() as conn:
        entry = conn.execute(
            """SELECT pe.of_import_id, pe.numero_of, pe.ref_produit,
                      pe.machine_id, pe.laize, m.nom AS machine_nom
               FROM planning_entries pe
               LEFT JOIN machines m ON m.id = pe.machine_id
               WHERE pe.id = ?""",
            (entry_id,),
        ).fetchone()
    if not entry:
        return {"linked": False, "entry_numero_of": None, "ref_produit": None, "fiche_id": None}

    of_import_id = entry["of_import_id"]
    numero_of    = entry["numero_of"]
    ref_produit  = entry["ref_produit"]
    machine_nom  = entry["machine_nom"]

    # Pré-calculer ref_produit_norm pour aider à désambiguïser la lookup OF
    # (cf. _lookup_of_by_numero en bas de ce module — phase 2 du cascade).
    try:
        from app.services.fiche_ref_parser import normalize_ref_produit as _norm_rp
        _ref_produit_norm_for_of_lookup = _norm_rp(ref_produit) if ref_produit else None
    except Exception:
        _ref_produit_norm_for_of_lookup = None

    row = None

    # 1. Lien direct par of_import_id
    if of_import_id:
        with get_db() as c:
            row = c.execute(
                """SELECT id, of_numero, reference, machine, pdf_filename,
                          date_import, imported_by, delai_client, qte_etiquettes, metrage
                   FROM of_imports WHERE id=?""",
                (of_import_id,),
            ).fetchone()

    # 2. Fallback : of_import_id absent ou lien mort → chercher par numero_of
    # Skippe si l'utilisateur a déjà géré manuellement (flag of_link_user_managed=1)
    if not row and numero_of:
        _skip_auto = False
        try:
            with get_db() as _c_check:
                _pe_cols = {r["name"] for r in _c_check.execute("PRAGMA table_info(planning_entries)").fetchall()}
                if "of_link_user_managed" in _pe_cols:
                    _flag = _c_check.execute(
                        "SELECT COALESCE(of_link_user_managed,0) FROM planning_entries WHERE id=?",
                        (entry_id,),
                    ).fetchone()
                    _skip_auto = bool(_flag and int(_flag[0] or 0) == 1)
        except Exception:
            _skip_auto = False

        if not _skip_auto:
            row = _lookup_of_by_numero(numero_of, _ref_produit_norm_for_of_lookup)
            if row:
                # Persister le lien via planning_of_links (trigger sync of_import_id)
                try:
                    with get_db() as c2:
                        c2.execute(
                            "INSERT OR IGNORE INTO planning_of_links "
                            "(planning_entry_id, of_import_id, position, created_by, created_at) "
                            "VALUES (?, ?, 0, 'auto_lookup', ?)",
                            (entry_id, row["id"], _now_paris_iso()),
                        )
                        c2.commit()
                    _invalidate_pending_count_cache()
                except Exception:
                    pass

    # Chercher la fiche technique par ref_produit.
    # On matche en priorité sur la clé produit normalisée (ref_produit_norm,
    # XXX/NNNN) — insensible à la variante machine/laize présente dans le
    # libellé de la fiche, et tolère "1315-0004" côté dossier vs "1315/0004
    # - COHESIO 1" côté fiche. Si plusieurs fiches partagent la même clé
    # produit (cas fréquent : une variante par machine), on privilégie celle
    # dont la machine correspond à la machine du planning. Fallback sur la
    # référence textuelle complète pour les fiches non encore re-parsées.
    fiche_id = None
    # Le départage (machine sans accent, laize, référence exacte de l'OF) vit
    # dans app/services/fiche_choix.py : comparer « Cohésio 2 » à « COHESIO 2 »
    # en LOWER(TRIM()) échouait toujours et donnait la fiche de l'autre machine.
    ref_of = (row["reference"] if row else None) or None
    # Sans référence, une fiche choisie à la main sur le dossier vaut encore.
    if ref_produit or ref_of or entry_id:
        try:
            from app.services.fiche_choix import choisir_fiche
            with get_db() as conn3:
                fiche = choisir_fiche(
                    conn3, ref_produit or ref_of, machine=machine_nom,
                    laize=entry["laize"], reference=ref_of,
                    colonnes="id", dossier_id=entry_id,
                )
            if fiche:
                fiche_id = fiche["id"]
        except Exception:
            fiche_id = None

    # Récupère la liste complète des OF liés (multi via planning_of_links).
    # `of` (singular) reste = premier lien (rétrocompat panneau planning).
    ofs_list: list = []
    try:
        with get_db() as c3:
            ofs_rows = c3.execute(
                """SELECT o.id, o.of_numero, o.reference, o.machine, o.pdf_filename,
                          o.date_import, o.imported_by, o.delai_client, o.qte_etiquettes, o.metrage
                    FROM planning_of_links pl
                    JOIN of_imports o ON o.id = pl.of_import_id
                    WHERE pl.planning_entry_id = ?
                    ORDER BY pl.position ASC, pl.id ASC""",
                (entry_id,),
            ).fetchall()
            ofs_list = [_row_dict(r) for r in ofs_rows]
    except Exception:
        ofs_list = []

    # L'OF actif et la fiche se contredisent-ils ? Le panneau l'affiche, et
    # l'aperçu de la fiche reçoit l'OF pour que le plus récent fasse foi.
    fiche_accord = None
    if row and fiche_id:
        try:
            from app.services import of_fiche_accord
            with get_db() as c4:
                acc = of_fiche_accord.charger(c4, row["id"], fiche_id)
            if acc:
                fiche_accord = acc["verdict"]
        except Exception:
            fiche_accord = None

    # L'OF actif et le dossier se contredisent-ils (produit, délai, laize,
    # format) ? Contrôlé à chaque ouverture, pas seulement au moment de
    # relier (26/11/2026).
    concordance = None
    if row:
        try:
            from app.routers.of_planning import concordance_paires
            with get_db() as c5:
                ecs = concordance_paires(c5, [(entry_id, row["id"])]).get((entry_id, row["id"]))
            if ecs:
                concordance = {"of_id": row["id"], "of_numero": row["of_numero"], "ecarts": ecs}
        except Exception:
            concordance = None

    # La fiche vient-elle d'un choix fait à la main dans le Planning ?
    fiche_forcee = False
    fiche_reference = None
    try:
        from app.services.fiche_choix import fiche_forcee as _forcee
        with get_db() as c5:
            fiche_forcee = bool(fiche_id) and _forcee(c5, entry_id) == fiche_id
            if fiche_id:
                rr = c5.execute("SELECT reference FROM fiches_techniques WHERE id=?",
                                (fiche_id,)).fetchone()
                fiche_reference = rr["reference"] if rr else None
    except Exception:
        pass

    base = {"entry_numero_of": numero_of, "ref_produit": ref_produit,
            "machine": machine_nom, "laize": entry["laize"],
            "fiche_forcee": fiche_forcee, "fiche_reference": fiche_reference,
            "fiche_id": fiche_id, "ofs": ofs_list,
            "of_actif_id": row["id"] if row else None,
            "fiche_accord": fiche_accord, "concordance": concordance}

    if not row:
        return {"linked": False, **base}
    return {"linked": True, "of": _row_dict(row), **base}


def production_terminee(conn, of_id: Any) -> bool:
    """Vrai si l'OF a au moins un dossier et que TOUS sont terminés au planning.

    La même règle que `production_terminee` de /api/of/list (et le « scan
    attendu ») : un OF repris par un nouveau dossier à produire n'est pas
    terminé. Elle ne coche rien : la case « Terminé » de l'OF est cochée par
    l'ADV quand elle a saisi son retour de prod (`of_imports.termine`). Elle
    dit seulement que ce retour est attendu.
    """
    try:
        oid = int(of_id)
    except (TypeError, ValueError):
        return False
    r = conn.execute(
        f"""SELECT COUNT(pe.id) AS n,
                   MIN(CASE WHEN pe.statut = 'termine' THEN 1 ELSE 0 END) AS t
              FROM of_imports o
              JOIN planning_entries pe ON {_SQL_DOSSIER_DE_OF}
             WHERE o.id = ?""",
        (oid,),
    ).fetchone()
    return bool(r and r["n"] and r["t"])


def retour_attendu(conn, of_id: Any) -> bool:
    """Le retour de prod de l'OF est attendu : production terminée au planning,
    « Terminé » pas coché, et OF suivi dans MySifa — sa date la plus récente
    (création, fin de son dernier dossier) n'est pas antérieure à
    OF_SUIVI_DEPUIS. La même règle que l'état « retour » de /api/of/list."""
    if not production_terminee(conn, of_id):
        return False
    from config import OF_SUIVI_DEPUIS
    depuis = str(OF_SUIVI_DEPUIS or "")[:10]
    r = conn.execute(
        f"""SELECT COALESCE(o.termine, 0) AS ck, {_SQL_DATE_CREATION_ISO} AS tri,
                   (SELECT MAX(substr(COALESCE(pe.planned_end, ''), 1, 10))
                      FROM planning_entries pe WHERE {_SQL_DOSSIER_DE_OF}) AS fin
              FROM of_imports o WHERE o.id = ?""",
        (int(of_id),),
    ).fetchone()
    if not r or r["ck"]:
        return False
    return not depuis or max(str(r["tri"] or "")[:10], str(r["fin"] or "")[:10]) >= depuis


def _enrich_of_row_from_fiche(of_row: dict) -> dict:
    """Complète un OF sans PDF depuis la fiche technique de son produit.

    Toute la règle vit dans app/services/of_depuis_fiche.py : produit retrouvé
    par l'OF, puis par le dossier relié, puis par la commande RVGI ; fiche
    départagée par machine (sans accent) et laize ; cases VIDES seulement,
    outillage et conditionnement compris. Lecture seule.
    """
    try:
        from app.services.of_depuis_fiche import completer_of
        with get_db() as conn:
            return completer_of(conn, of_row)
    except Exception:
        return dict(of_row) if of_row else {}


@router.get("/api/of/{of_id}/pdf-preview")
def preview_of_pdf(of_id: int, request: Request):
    get_current_user(request)
    with get_db() as conn:
        # SELECT * volontaire : la liste explicite d'origine oubliait toute
        # colonne ajoutée ensuite, et l'oubli ne se voyait pas — le PDF sortait
        # simplement sans le champ.
        row = conn.execute(
            "SELECT * FROM of_imports WHERE id=?", (of_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="OF introuvable.")

    # OF importé via PDF → servir le fichier original
    if row["pdf_filename"]:
        from app.services.fichiers_secours import chemin_lecture
        path = chemin_lecture(OF_UPLOAD_DIR, row["pdf_filename"])
        if not path:
            raise HTTPException(status_code=404, detail="Fichier PDF introuvable.")
        return FileResponse(
            path,
            media_type="application/pdf",
            filename=row["pdf_filename"],
            headers={
                "Content-Disposition": f'inline; filename="{row["pdf_filename"]}"',
                # Le contenu d'un même of_id change désormais lors d'un
                # ré-import (upsert) : on interdit le cache navigateur, sinon
                # l'iframe ressert l'ancien aperçu.
                "Cache-Control": "no-store, must-revalidate",
            },
        )

    # OF importé via API (pas de PDF) → générer depuis le template vierge
    # Enrichissement à la volée depuis la fiche technique liée
    # (reference, matiere, adhesif, glassine, qte_au_mille).
    try:
        from app.services.of_pdf_generator import generate_of_pdf
        enriched = _enrich_of_row_from_fiche(dict(row))
        pdf_bytes = generate_of_pdf(enriched)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erreur génération PDF : {exc}") from exc

    safe_num = re.sub(r"[^\w\-]+", "_", str(row["of_numero"] or of_id))
    filename = f"OF_{safe_num}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "Cache-Control": "no-store, must-revalidate",
        },
    )


def pdf_of_genere(of_id: int):
    """(pdf, nom de fichier) d'un OF SANS fichier d'origine — venu d'Access
    ou créé dans MySifa — imprimé sur le modèle atelier et complété depuis
    sa fiche. C'est le document de l'aperçu (l'œil) : l'imprimer ou le
    télécharger doit donner le même. None si l'OF n'existe pas.

    Jusqu'au 15/11/2026, impression et téléchargement n'existaient que pour
    les OF déposés en PDF : un OF créé dans MySifa ne pouvait pas partir à
    l'atelier depuis la liste.
    """
    with get_db() as conn:
        row = conn.execute("SELECT * FROM of_imports WHERE id=?", (of_id,)).fetchone()
    if not row:
        return None
    from app.services.of_pdf_generator import generate_of_pdf
    pdf_bytes = generate_of_pdf(_enrich_of_row_from_fiche(dict(row)))
    safe_num = re.sub(r"[^\w\-]+", "_", str(row["of_numero"] or of_id))
    return pdf_bytes, "OF_%s.pdf" % safe_num


@router.get("/api/of/{of_id}/pdf")
def download_of_pdf(request: Request, of_id: int):
    _require_of_access(request)
    with get_db() as conn:
        row = conn.execute(
            "SELECT pdf_filename FROM of_imports WHERE id=?",
            (of_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="OF introuvable.")
    if not row["pdf_filename"]:
        try:
            pdf_bytes, nom = pdf_of_genere(of_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{nom}"'},
        )
    from app.services.fichiers_secours import chemin_lecture
    path = chemin_lecture(OF_UPLOAD_DIR, row["pdf_filename"])
    if not path:
        raise HTTPException(status_code=404, detail="Fichier PDF introuvable.")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=row["pdf_filename"],
        headers={"Content-Disposition": f'attachment; filename="{row["pdf_filename"]}"'},
    )


@router.delete("/api/of/bulk")
async def bulk_delete_of(request: Request):
    """Suppression en masse d'OFs. Body JSON : {"ids": [1, 2, 3]}"""
    require_superadmin(request)
    body = await request.json()
    ids  = [int(i) for i in (body.get("ids") or []) if str(i).isdigit()]
    if not ids:
        raise HTTPException(status_code=400, detail="Liste d'ids vide.")
    placeholders = ",".join("?" * len(ids))
    from app.routers.of_planning import detacher_of, journaliser_suppression
    with get_db() as conn:
        nums = {int(r["id"]): r["of_numero"] or "#%s" % r["id"] for r in conn.execute(
            f"SELECT id, of_numero FROM of_imports WHERE id IN ({placeholders})", ids)}
        touches = detacher_of(conn, ids)
        conn.execute(f"DELETE FROM of_imports WHERE id IN ({placeholders})", ids)
        conn.commit()
    _invalidate_pending_count_cache()
    journaliser_suppression(get_current_user(request), request, nums, touches)
    return {"deleted": len(ids), "ids": ids,
            "dossiers": [d for ds in touches.values() for d in ds]}


@router.delete("/api/of/{of_id}")
def delete_of_import(request: Request, of_id: int):
    require_superadmin(request)
    with get_db() as conn:
        row = conn.execute("SELECT id, of_numero FROM of_imports WHERE id=?", (of_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="OF introuvable.")
        # Les liens d'abord : sans cascade en base, le dossier pointerait un
        # OF disparu (22/11/2026).
        from app.routers.of_planning import detacher_of, journaliser_suppression
        touches = detacher_of(conn, [of_id])
        conn.execute("DELETE FROM of_imports WHERE id=?", (of_id,))
        conn.commit()
    _invalidate_pending_count_cache()
    journaliser_suppression(get_current_user(request), request,
                            {of_id: row["of_numero"] or "#%s" % of_id}, touches)
    return {"ok": True, "dossiers": touches.get(of_id, [])}


# ══════════════════════════════════════════════════
# Fiches techniques
# ══════════════════════════════════════════════════

@router.get("/api/fiches-techniques/actualisation")
def fiches_actualisation(request: Request):
    """Fraîcheur des fiches venues d'Access : dernier passage du pont et
    dernière fiche reçue (création ou mise à jour). Le passage n'existe que
    depuis que le script envoie son compte rendu (19/11/2026)."""
    _require_of_access(request)
    with get_db() as conn:
        passage = None
        try:
            r = conn.execute(
                "SELECT recu_le, lues, envoyees, creees, maj, erreurs FROM ponts_passages "
                "WHERE pont='fiches' ORDER BY recu_le DESC, id DESC LIMIT 1").fetchone()
            passage = dict(r) if r else None
        except Exception:
            passage = None
        creee = conn.execute(
            "SELECT MAX(date_import) FROM fiches_techniques WHERE source='access_bridge'").fetchone()[0]
        modifiee = None
        try:
            modifiee = conn.execute(
                "SELECT MAX(at) FROM documents_valeurs_historique WHERE table_nom='fiches_techniques' "
                "AND origine='access_bridge' AND refuse=0").fetchone()[0]
        except Exception:
            pass
    recue = max([d for d in (creee, modifiee) if d], default=None)
    return {"passage": passage, "derniere_reception": recue}


@router.get("/api/of/scans/actualisation")
def scans_actualisation(request: Request):
    """Fraîcheur des scans d'OF : dernier passage de l'import (le script envoie
    son compte rendu depuis le 19/11/2026) et dernier scan reçu. Les 473
    premiers scans sont arrivés en une fois le 26/08/2026, puis plus rien
    pendant trois mois sans que personne ne le voie."""
    _require_of_access(request)
    with get_db() as conn:
        passage = None
        try:
            r = conn.execute(
                "SELECT recu_le, lues, envoyees, creees, maj, erreurs FROM ponts_passages "
                "WHERE pont='scans' ORDER BY recu_le DESC, id DESC LIMIT 1").fetchone()
            passage = dict(r) if r else None
        except Exception:
            passage = None
        recu = conn.execute("SELECT MAX(importe_le) FROM produit_documents").fetchone()[0]
    return {"passage": passage, "derniere_reception": recu}


@router.get("/api/fiches-techniques/list")
def list_fiches(request: Request):
    _require_of_access(request)
    q      = (request.query_params.get("q")      or "").strip()
    offset = int(request.query_params.get("offset") or 0)
    limit  = min(int(request.query_params.get("limit") or 50), 200)

    like = f"%{q}%"
    where = "WHERE 1=1"
    params_c: list = []
    params_r: list = []
    if q:
        where += " AND (LOWER(COALESCE(reference,'')) LIKE LOWER(?) OR LOWER(COALESCE(format,'')) LIKE LOWER(?) OR LOWER(COALESCE(support,'')) LIKE LOWER(?) OR LOWER(COALESCE(machine,'')) LIKE LOWER(?))"
        params_c = [like, like, like, like]
        params_r = [like, like, like, like, limit, offset]
    else:
        params_r = [limit, offset]

    with get_db() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM fiches_techniques {where}", params_c).fetchone()[0]
        rows  = conn.execute(
            f"SELECT * FROM fiches_techniques {where} ORDER BY date_import DESC LIMIT ? OFFSET ?",
            params_r,
        ).fetchall()
        out = [_row_dict(r) for r in rows]
        # Notes produit de chaque reference (memoire produit) : la liste montre
        # combien il y en a et si l'une est signalee au planning.
        try:
            from app.services.produit_memoire import compte_notes
            comptes = compte_notes(conn, [r.get("ref_produit_norm") for r in out])
        except Exception:
            comptes = {}
        for r in out:
            c = comptes.get((r.get("ref_produit_norm") or "").strip()) or {}
            r["nb_notes"] = c.get("notes", 0)
            r["nb_alertes_planning"] = c.get("alertes", 0)
    return {"total": total, "offset": offset, "limit": limit, "rows": out}


@router.get("/api/fiches-techniques/{fiche_id:int}")
def get_fiche(fiche_id: int, request: Request):
    """Une fiche technique complète, pour la modifier depuis la fenêtre d'un OF
    (03/12/2026) : la liste des fiches n'est pas chargée sur la page des OF."""
    _require_of_access(request)
    with get_db() as conn:
        row = conn.execute("SELECT * FROM fiches_techniques WHERE id = ?", (fiche_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Fiche technique introuvable.")
        from app.services.access_brut import autres_donnees_fiche
        autres = autres_donnees_fiche(conn, row["reference"])
    return {**_row_dict(row), "autres_access": autres}


# Cases de la fiche Access lues par le pont depuis le 22/12/2026.
FICHE_ACCESS = frozenset({
    "date_creation", "eti_coins", "mod_nb_avance", "support_remplacement",
    "glassine_remplacement", "matiere_longueur", "matiere_protect", "matiere_divers",
    "tete4_pantone", "tete4_couleur", "tete4_anilox", "tete4_composition",
    "impression_divers", "enroulement_commentaires", "tolerance",
    "bobinettes_completes", "nb_etiq_numerique", "problemes",
})

FICHE_EDITABLE = FICHE_ACCESS | frozenset({
    "reference","designation","client","format",
    "eti_laize","eti_longueur","eti_rayons","eti_perforations",
    "mod_laize","mod_longueur","mod_nb_front",
    # Échenillage et outils : acceptés à la création mais absents d'ici,
    # leurs corrections étaient ignorées sans message (constat du
    # 01/12/2026, en passant la fiche en feuille modifiable).
    "lateral_ext","horizontal","lateral_int",
    "outil1_forme","outil1_numero_sifa","outil1_laize","outil1_epaisseur",
    "outil1_nb_dents","outil1_nb_front","outil1_nb_avance",
    "outil2_forme","outil2_numero_sifa","outil2_epaisseur",
    "outil2_nb_dents","outil2_nb_front","outil2_nb_avance",
    "outil3_forme","outil3_numero_sifa","outil3_epaisseur",
    "outil3_nb_dents","outil3_nb_front","outil3_nb_avance",
    "outil1_magnetique","outil2_magnetique","outil3_magnetique",
    "support","matiere","glassine","laize_optimale","laize_optionnelle",
    "epaisseur","adhesif","qte_au_mille",
    "machine","nb_couleurs","recto","verso",
    "tete1_pantone","tete1_couleur","tete1_anilox","tete1_composition",
    "tete2_pantone","tete2_couleur","tete2_anilox","tete2_composition",
    "tete3_pantone","tete3_couleur","tete3_anilox","tete3_composition",
    "remarque","mandrin_dia","mandrin_longueur","enroulement","nb_etiq_bobin",
    "dia_ext","poids","conditionnement","cales_sachets","cartons",
    "nb_au_sol","nb_etage","nb_bobines_carton",
    "palette_type","palette_nb_cartons_sol","palette_nb_cartons_hauteur","palette_hauteur_max",
    "particularite","notes",
    # Lien vers l'article de l'ERP. Stocké, pas redeviné : voir
    # rvgi_rattachement.couper_reference.
    "article_code1","article_code2","article_libelle",
    "support_ref_id","glassine_ref_id","adhesif_ref_id",
    "carton_ref_id","mandrin_ref_id","palette_ref_id",
    "palette_type","grammage",
})


def _appliquer_fiche_en_attente(conn, fiche_maj: Any, qui: Optional[str]) -> Optional[dict]:
    """Modifications de la fiche faites depuis l'OF, écrites avec lui.

    Depuis l'OF, la fiche se modifie sur place mais rien n'est écrit tant que
    l'OF n'est pas enregistré : abandonner l'OF abandonne aussi ces
    modifications. `fiche_maj` = {id, valeurs: {col: val}, avant: {col: val}}.
    `avant` est la fiche telle que l'OF l'a lue : si quelqu'un a changé une de
    ces cases entre-temps, on refuse (409) plutôt que d'écraser son travail.
    Appelée dans la transaction de l'OF : tout passe, ou rien.
    """
    if not fiche_maj:
        return None
    if not isinstance(fiche_maj, dict):
        raise HTTPException(status_code=400, detail="Modifications de la fiche illisibles.")
    try:
        fid = int(fiche_maj.get("id") or 0)
    except (TypeError, ValueError):
        fid = 0
    valeurs = fiche_maj.get("valeurs") or {}
    avant = fiche_maj.get("avant") or {}
    if not fid or not isinstance(valeurs, dict) or not isinstance(avant, dict):
        raise HTTPException(status_code=400, detail="Modifications de la fiche illisibles.")
    updates = {k: v for k, v in valeurs.items() if k in FICHE_EDITABLE}
    if not updates:
        return None
    row = conn.execute("SELECT * FROM fiches_techniques WHERE id=?", (fid,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Fiche technique introuvable.")
    actuelle = dict(row)
    from app.services.documents_verite import libelle_champ, valeur_differente
    conflits = []
    for col in updates:
        if col not in avant or col not in actuelle:
            continue
        a, b = avant.get(col), actuelle.get(col)
        a = None if (isinstance(a, str) and not a.strip()) else a
        b = None if (isinstance(b, str) and not b.strip()) else b
        if valeur_differente(a, b):
            conflits.append(libelle_champ(col))
    if conflits:
        raise HTTPException(
            status_code=409,
            detail="La fiche a été modifiée par ailleurs depuis l'ouverture de l'OF ("
                   + ", ".join(conflits) + "). Rien n'a été enregistré : rouvrez l'OF "
                   "pour repartir de la fiche à jour.",
        )
    _appliquer_references(conn, updates, REFERENCES_FT)
    maj = appliquer_maj(
        conn, "fiches_techniques", fid, updates,
        origine="manuel", auteur=qui,
        proteger_manuels=False,
        marquer_manuels=True,
        autoriser_effacement=True,
    )
    return {"id": fid, "updated_fields": maj["ecrits"],
            "validation_retiree": maj["invalide"]}


@router.patch("/api/fiches-techniques/{fiche_id}")
async def update_fiche(fiche_id: int, request: Request):
    user = _require_of_access(request)
    body = await request.json()
    updates = {k: v for k, v in body.items() if k in FICHE_EDITABLE}
    if not updates:
        raise HTTPException(status_code=400, detail="Aucun champ modifiable.")
    qui = (user.get("nom") or user.get("email") or "").strip() or None
    with get_db() as conn:
        if not conn.execute("SELECT id FROM fiches_techniques WHERE id=?", (fiche_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Fiche introuvable.")
        _appliquer_references(conn, updates, REFERENCES_FT)
        # Meme contrat que sur l'OF. C'est ici que se jouait la perte la plus
        # brutale : une correction atelier saisie dans MySifa etait ecrasee au
        # sync Access suivant, sans trace. Elle est desormais protegee.
        maj = appliquer_maj(
            conn, "fiches_techniques", fiche_id, updates,
            origine="manuel", auteur=qui,
            proteger_manuels=False,
            marquer_manuels=True,
            autoriser_effacement=True,
        )
        conn.commit()
    return {"updated": True, "id": fiche_id,
            "updated_fields": maj["ecrits"],
            "validation_retiree": maj["invalide"],
            "motif_validation": maj["motif"]}


@router.get("/api/fiches-techniques/modele")
def fiche_modele(request: Request):
    """Les positions des cases de la fiche, pour la modifier directement
    dessus (même principe que /api/of/modele). Relevées par le générateur
    du PDF lui-même : app/services/fiche_pdf.cases_du_modele."""
    get_current_user(request)
    from config import ACCORD_FORMAT_TOLERANCE_MM, FICHE_PAS_DENT_MM
    from app.services.coherence_fiche import _TOLERANCE_REL
    from app.services.fiche_pdf import cases_du_modele
    # Les règles de calcul et de contrôle de l'éditeur viennent d'ici : la
    # page n'en garde aucune valeur en dur.
    return {**cases_du_modele(), "regles": {
        "pas_dent_mm": FICHE_PAS_DENT_MM,
        "tolerance_format_mm": ACCORD_FORMAT_TOLERANCE_MM,
        "tolerance_fronts_rel": _TOLERANCE_REL,
    }}


@router.get("/api/fiches-techniques/modele.png")
def fiche_modele_image(request: Request, fond: int = 0):
    """La fiche vierge en image, fond de la feuille à l'écran.

    `fond=1` : traits et aplats seuls, l'écran écrit les libellés. Sans lui,
    l'image complète, pour une page ouverte avant le 22/12/2026."""
    get_current_user(request)
    from app.services.fiche_pdf import fond_png
    try:
        png = fond_png(sans_texte=bool(fond))
    except Exception as exc:
        # Sans fond, l'écran garde le formulaire (repli prévu côté client).
        raise HTTPException(status_code=503, detail="Fond de la fiche indisponible : %s" % exc) from exc
    return Response(content=png, media_type="image/png",
                    headers={"Cache-Control": "private, max-age=3600"})


@router.get("/api/fiches-techniques/{fiche_id}/pdf-preview")
def preview_fiche_pdf(fiche_id: int, request: Request, of_id: Optional[int] = None):
    """Génère et retourne le PDF d'une fiche technique (auth session).

    `of_id` : l'OF du dossier depuis lequel on regarde la fiche. S'il la
    contredit, un bandeau le dit, et s'il est plus récent ses valeurs sont
    imprimées à la place de celles de la fiche, marquées « (OF) »
    (app/services/of_fiche_accord.py). La fiche en base n'est pas modifiée.
    """
    get_current_user(request)
    avertissement = None
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM fiches_techniques WHERE id=?", (fiche_id,)
        ).fetchone()
        from app.services.encres_couleurs import charger as charger_encres
        encres = charger_encres(conn)
        fiche = dict(row) if row else None
        if fiche and of_id:
            from app.services import of_fiche_accord
            acc = of_fiche_accord.charger(conn, of_id, fiche_id)
            if acc and not acc["verdict"]["accord"]:
                fiche = of_fiche_accord.fiche_affichee(acc["fiche"], acc["of"], acc["verdict"])
                avertissement = acc["verdict"]["message"]
    if not row:
        raise HTTPException(status_code=404, detail="Fiche introuvable.")
    try:
        from app.services.fiche_pdf import generate_fiche_pdf
        pdf_bytes = generate_fiche_pdf(fiche, encres=encres, avertissement=avertissement)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erreur génération PDF : {exc}") from exc
    ref = re.sub(r"[^\w\-]+", "_", str(row["reference"] or fiche_id))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="fiche_{ref}.pdf"'},
    )


def _pdf_aide_conducteur(d):
    from app.services.feuille_aide_conducteur import generer_pdf, nom_fichier
    try:
        pdf = generer_pdf(d)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erreur génération PDF : {exc}") from exc
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{nom_fichier(d)}"',
                 "Cache-Control": "no-store, must-revalidate"},
    )


@router.get("/api/fiches-techniques/{fiche_id}/aide-conducteur")
def pdf_aide_conducteur_fiche(fiche_id: int, request: Request, of_id: Optional[int] = None):
    """Feuille aide conducteur d'une fiche (app/services/feuille_aide_conducteur.py).

    `of_id` : l'OF du dossier — il apporte quantités et palettes prévues, et
    corrige la fiche s'il est plus récent, comme l'aperçu de la fiche.
    """
    get_current_user(request)
    from app.services.feuille_aide_conducteur import donnees_depuis_fiche
    with get_db() as conn:
        d = donnees_depuis_fiche(conn, fiche_id, of_id)
    if not d:
        raise HTTPException(status_code=404, detail="Fiche introuvable.")
    return _pdf_aide_conducteur(d)


@router.get("/api/of/{of_id}/aide-conducteur")
def pdf_aide_conducteur_of(of_id: int, request: Request):
    """Feuille aide conducteur d'un OF, fiche retrouvée par la règle commune."""
    get_current_user(request)
    from app.services.feuille_aide_conducteur import donnees_depuis_of
    with get_db() as conn:
        d = donnees_depuis_of(conn, of_id)
    if not d:
        raise HTTPException(status_code=404, detail="OF introuvable.")
    return _pdf_aide_conducteur(d)


@router.get("/api/fiches-techniques/{fiche_id}/pdf-client")
def preview_fiche_pdf_client(fiche_id: int, request: Request):
    """
    Génère la fiche technique CLIENT (bilingue FR/EN) d'une fiche technique.

    Version simplifiée à destination des clients : ne contient que les
    caractéristiques essentielles (format, frontal, adhésif, grammage,
    nombre d'impressions, conditionnement) avec libellés bilingues,
    en-tête SIFA + coordonnées et pied de page daté/versionné.
    """
    get_current_user(request)
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM fiches_techniques WHERE id=?", (fiche_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Fiche introuvable.")
    try:
        from app.services.fiche_pdf_client import (
            generate_fiche_client_pdf, _clean_reference,
        )
        pdf_bytes = generate_fiche_client_pdf(dict(row))
        # Nom de fichier basé sur la référence tronquée (ex. "748/0016 - COHESIO 1"
        # → "748_0016") pour rester cohérent avec l'affichage.
        ref_clean = _clean_reference(row["reference"] or fiche_id)
        ref = re.sub(r"[^\w\-]+", "_", ref_clean)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erreur génération PDF client : {exc}") from exc
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="fiche_client_{ref}.pdf"'},
    )


@router.delete("/api/fiches-techniques/bulk")
async def bulk_delete_fiches(request: Request):
    """Suppression en masse de fiches techniques. Body JSON : {"ids": [1, 2, 3]}"""
    require_superadmin(request)
    body = await request.json()
    ids  = [int(i) for i in (body.get("ids") or []) if str(i).isdigit()]
    if not ids:
        raise HTTPException(status_code=400, detail="Liste d'ids vide.")
    placeholders = ",".join("?" * len(ids))
    with get_db() as conn:
        conn.execute(f"DELETE FROM fiches_techniques WHERE id IN ({placeholders})", ids)
        conn.commit()
    return {"deleted": len(ids), "ids": ids}


@router.delete("/api/fiches-techniques/{fiche_id}")
def delete_fiche(fiche_id: int, request: Request):
    require_superadmin(request)
    with get_db() as conn:
        conn.execute("DELETE FROM fiches_techniques WHERE id=?", (fiche_id,))
        conn.commit()
    return {"deleted": True, "id": fiche_id}


# ─────────────────────────────────────────────────────────────────────────────
# Backfill ref_produit_norm (admin)
#
# Re-parse toutes les fiches_techniques et planning_entries pour remplir
# ref_produit_norm, machine, laize_mm, conditionnement_norm. Idempotent :
# ne touche que les colonnes vides ou désynchronisées. Ne modifie jamais
# une machine/conditionnement déjà saisi à la main.
#
# Usage :
#   POST /api/admin/backfill-ref-produit-norm            → applique
#   POST /api/admin/backfill-ref-produit-norm?dry_run=1  → simulation (lecture seule)
#
# Réservé au superadmin (le backfill modifie potentiellement plusieurs centaines
# de lignes en une fois — pas une action quotidienne).
# ─────────────────────────────────────────────────────────────────────────────


@router.post("/api/admin/backfill-ref-produit-norm")
def admin_backfill_ref_produit_norm(request: Request):
    require_superadmin(request)

    dry_run = (request.query_params.get("dry_run") or "").lower() in ("1", "true", "yes", "on")

    try:
        from app.services.fiche_ref_parser import (
            parse_fiche_reference,
            normalize_ref_produit,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Parser indisponible : {exc}")

    fiches_total = 0
    fiches_updated = 0
    fiches_unchanged = 0
    fiches_no_match = 0
    fiches_preview: list = []

    pe_total = 0
    pe_updated = 0
    pe_unchanged = 0
    pe_no_match = 0
    pe_preview: list = []

    with get_db() as conn:
        ft_cols = {r["name"] for r in conn.execute("PRAGMA table_info(fiches_techniques)").fetchall()}
        if "ref_produit_norm" not in ft_cols:
            raise HTTPException(
                status_code=500,
                detail="Migration 101 non appliquée (colonne ref_produit_norm absente). Redémarre le service pour déclencher la migration.",
            )

        rows = conn.execute(
            "SELECT id, reference, ref_produit_norm, machine, laize_mm, "
            "       conditionnement, conditionnement_norm "
            "FROM fiches_techniques"
        ).fetchall()
        fiches_total = len(rows)

        for row in rows:
            parsed = parse_fiche_reference(row["reference"])
            updates: dict = {}

            new_norm = parsed.get("ref_produit_norm")
            cur_norm = (row["ref_produit_norm"] or "").strip()
            if new_norm and new_norm != cur_norm:
                updates["ref_produit_norm"] = new_norm

            # Ne pas écraser une machine saisie à la main.
            new_machine = parsed.get("machine")
            cur_machine = (row["machine"] or "").strip()
            if new_machine and not cur_machine:
                updates["machine"] = new_machine

            new_laize = parsed.get("laize_mm")
            if new_laize and not row["laize_mm"]:
                updates["laize_mm"] = new_laize

            new_cond = parsed.get("conditionnement_norm")
            cur_cond_norm = (row["conditionnement_norm"] or "").strip()
            cur_cond_raw = (row["conditionnement"] or "").strip()
            if new_cond and not cur_cond_norm and not cur_cond_raw:
                updates["conditionnement_norm"] = new_cond

            if not updates:
                if new_norm:
                    fiches_unchanged += 1
                else:
                    fiches_no_match += 1
                continue

            fiches_updated += 1
            if len(fiches_preview) < 25:
                fiches_preview.append({
                    "id": row["id"],
                    "reference": row["reference"],
                    "updates": updates,
                })
            if not dry_run:
                set_clause = ", ".join(f"{k}=?" for k in updates)
                conn.execute(
                    f"UPDATE fiches_techniques SET {set_clause} WHERE id=?",
                    list(updates.values()) + [row["id"]],
                )

        pe_rows = conn.execute(
            "SELECT id, ref_produit, ref_produit_norm "
            "FROM planning_entries "
            "WHERE ref_produit IS NOT NULL AND TRIM(ref_produit) != ''"
        ).fetchall()
        pe_total = len(pe_rows)

        for row in pe_rows:
            norm = normalize_ref_produit(row["ref_produit"])
            if not norm:
                pe_no_match += 1
                continue
            cur = (row["ref_produit_norm"] or "").strip()
            if norm == cur:
                pe_unchanged += 1
                continue
            pe_updated += 1
            if len(pe_preview) < 25:
                pe_preview.append({
                    "id": row["id"],
                    "ref_produit": row["ref_produit"],
                    "ref_produit_norm": norm,
                })
            if not dry_run:
                conn.execute(
                    "UPDATE planning_entries SET ref_produit_norm=? WHERE id=?",
                    (norm, row["id"]),
                )

        if not dry_run:
            conn.commit()

    return {
        "dry_run": dry_run,
        "fiches_techniques": {
            "total": fiches_total,
            "updated": fiches_updated,
            "unchanged": fiches_unchanged,
            "no_match": fiches_no_match,
            "preview": fiches_preview,
        },
        "planning_entries": {
            "total": pe_total,
            "updated": pe_updated,
            "unchanged": pe_unchanged,
            "no_match": pe_no_match,
            "preview": pe_preview,
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# Lookup OF par numero, en cascade.
#
# Ordre des passes :
#   1. Match exact (LOWER/TRIM, + normalisation numérique 9931861.0 → 9931861)
#   2. Match exact après retrait du préfixe "OF "
#   3. Extraction du numéro racine 99XXXXX dans le numero, puis recherche
#      d'OF dont l'of_numero contient ce numéro. Désambiguïsation par
#      ref_produit_norm si fourni (l'OF dont la référence matche le produit
#      du planning passe en premier), puis par date_import desc.
#
# Lecture seule (SELECT). Retourne None si rien ne matche.
# ─────────────────────────────────────────────────────────────────────────────

# Normalisation commune aux deux sens du rapprochement (dossier ↔ OF).
_OF_TOKEN_RE  = re.compile(r"\d{5,}")
# Numéros abrégés d'Access (26/11/2026) : « 9932913, 914, 915 et 916 »,
# « 9932929-935-936 », « 9932553-54-55-56 - L2 », « 9932610+611+612 ». La
# suite de 2 à 4 chiffres reprend le début du numéro complet qui la précède.
# « 9931056/57/58/59 » sépare aussi par des barres. Jamais une référence
# produit ni une date (« 1183/0030 », « 07/01 » : suivies d'une barre et de
# deux chiffres), un rang de cadence (« - 2e »), une ligne (« L2 ») ni un
# chiffre seul (« /6 », « &42/1 » garde 42, pas 1). Relevé sur les 387 OF
# Access à numéros multiples de la prod.
_OF_ABREGE_RE = re.compile(
    r"(?<![\d/])(\d{5,})((?:"
    r"\s*/\s*\d{2,4}(?!\d|[A-Za-z])"                                   # « /57/58 »
    r"|\s*(?:[,+&-]|\bet\b)\s*(?:\d{3,4}(?!\d|[A-Za-z]|/\d{3})"      # « 914 », pas « 1183/0030 »
    r"|\d{2}(?!\d|[A-Za-z]|/\d{2}))"                                    # « 89 », pas « 07/01 »
    r")+)")
_OF_SUITE_RE = re.compile(r"(?:[,+&/-]|\bet\b)\s*(\d{2,4})")
_OF_PREFIX_RE = re.compile(r"^\s*OF\s+(.+?)\s*$", re.IGNORECASE)

_OF_SELECT_COLS = (
    "id, of_numero, reference, machine, pdf_filename, "
    "date_import, imported_by, delai_client, qte_etiquettes, metrage"
)


def _of_norm_key(value) -> str:
    """Clé de comparaison d'un numéro d'OF : majuscules, sans accents, sans
    préfixe « OF », ponctuation réduite à un espace.

        "OF 9932376-377"     → "9932376 377"
        "9932163 Reliquat 2" → "9932163 RELIQUAT 2"
    """
    s = unicodedata.normalize("NFKD", str(value or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = _OF_PREFIX_RE.sub(r"\1", s.strip()).upper()
    s = re.sub(r"[^A-Z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _of_tokens(value) -> list:
    """Tokens numériques de 5 chiffres et plus, dans l'ordre, dédoublonnés.

    C'est ce qui permet de rapprocher "9932376-377" ou "9932163 Reliquat 2"
    de l'OF 9932376 / 9932163 — l'égalité stricte, elle, échoue.
    """
    s = str(value or "")
    out = _OF_TOKEN_RE.findall(s)
    for m in _OF_ABREGE_RE.finditer(s):
        # Chaque suite complète le numéro qui la PRÉCÈDE : « 9931685/86/87+
        # 745/46 » donne 9931745 puis 9931746, pas 9931646.
        base = m.group(1)
        for court in _OF_SUITE_RE.findall(m.group(2)):
            if len(court) < len(base):
                base = base[:len(base) - len(court)] + court
                out.append(base)
    return list(dict.fromkeys(out))


def _sql_tokens(colonne: str, tokens: list):
    """Présélection SQL d'un numéro, complet ou abrégé : « 9932914 » doit
    trouver « 9932913, 914 ». Le filtrage exact se fait ensuite en Python
    (`_of_token_present`)."""
    clauses, params = [], []
    for t in tokens:
        clauses.append(colonne + " LIKE ?")
        params.append("%" + t + "%")
        if len(t) >= 7:
            clauses.append("(%s LIKE ? AND (%s LIKE ? OR %s LIKE ?))" % (colonne, colonne, colonne))
            params += ["%" + t[:-3] + "%", "%" + t[-3:] + "%", "%" + t[-2:] + "%"]
    return " OR ".join(clauses), params


def _of_token_present(token: str, haystack) -> bool:
    """Vrai si `token` apparaît dans `haystack` sans être collé à d'autres
    chiffres — garde-fou pour que 9932163 ne matche pas 19932163."""
    if not token or not haystack:
        return False
    if re.search(r"(?<!\d)" + re.escape(token) + r"(?!\d)", str(haystack)) is not None:
        return True
    # Numéro abrégé : « 9932914 » est dans « 9932913, 914 ».
    return token in _of_tokens(haystack)


def _lookup_of_candidates(num: Optional[str], ref_produit_norm: Optional[str] = None,
                          conn=None, machine: Optional[str] = None):
    """Lookup OF en cascade — distingue match certain vs ambigu.

    Retourne un tuple (certain_row_or_None, candidates_list).

    Cascade de collecte :
      1. égalité stricte sur `of_numero` (cas nominal, le moins coûteux)
      2. inclusion par token numérique de 5+ chiffres — couvre les deux sens :
         le numéro du dossier contient celui de l'OF ("9932376-377" → 9932376)
         comme l'inverse ("9932376" → OF "9932376-377")
      3. à défaut de tout token numérique, rapprochement par référence produit
         (dossiers nommés "1068/0001 - Reliquat 2 - Marché 745")

    Désambiguïsation quand plusieurs candidats subsistent, dans cet ordre :
      a. clé normalisée identique   b. référence produit identique
      c. même jeu de tokens          d. machine identique
    Un seul survivant → match certain. Sinon → liste triée pour arbitrage
    humain (onglet « Mappings à valider »).

    Lecture seule.
    """
    if not num:
        return (None, [])
    s = str(num).strip()
    if not s:
        return (None, [])

    key = _of_norm_key(s)
    tokens = _of_tokens(s)

    try:
        from app.services.fiche_ref_parser import normalize_ref_produit
    except Exception:
        normalize_ref_produit = None

    # conn fourni par l'appelant (boucles) : on le réutilise au lieu d'ouvrir
    # une connexion SQLite par appel — c'était la cause des ~600 ms du badge
    # of-link-pending (une connexion + cascade de requêtes PAR dossier).
    with (nullcontext(conn) if conn is not None else get_db()) as c:
        # ── Étape 1 : égalité stricte, avec ou sans préfixe "OF " ────────────
        candidates_exact: list = [s]
        try:
            candidates_exact.append(str(int(float(s))))
        except (ValueError, OverflowError):
            pass

        m_prefix = _OF_PREFIX_RE.match(s)
        if m_prefix:
            inner = m_prefix.group(1).strip()
            candidates_exact.append(inner)
            try:
                candidates_exact.append(str(int(float(inner))))
            except (ValueError, OverflowError):
                pass

        for cand in dict.fromkeys(candidates_exact):
            # ORDER BY explicite : sans lui SQLite renvoyait le plus petit
            # rowid, c'est-à-dire le doublon le PLUS ANCIEN. On privilégie
            # désormais un OF disposant d'un vrai PDF, puis le plus récent.
            r = c.execute(
                f"""SELECT {_OF_SELECT_COLS}
                    FROM of_imports
                    WHERE LOWER(TRIM(of_numero)) = LOWER(TRIM(?))
                    ORDER BY (TRIM(COALESCE(pdf_filename,'')) != '') DESC,
                             date_import DESC,
                             id DESC
                    LIMIT 1""",
                (cand,),
            ).fetchone()
            if r:
                return (r, [])

        # ── Étape 2 : inclusion par token numérique ──────────────────────────
        rows: list = []
        if tokens:
            like_sql, like_params = _sql_tokens("of_numero", tokens)
            found = c.execute(
                f"SELECT {_OF_SELECT_COLS} FROM of_imports WHERE {like_sql}",
                tuple(like_params),
            ).fetchall()
            # garde-fou : le token doit être isolé, pas noyé dans un plus long
            rows = [r for r in found
                    if any(_of_token_present(t, r["of_numero"]) for t in tokens)]

        # ── Étape 3 : aucun token → rapprochement par référence produit ──────
        # Jamais un match certain (22/11/2026) : le même produit ne dit rien
        # d'une production. Seul, ce rapprochement reliait sans prévenir
        # « Stock 1153/0005 » (novembre) à un OF produit fin juin, et un
        # dossier de décembre à « 9932167 + stock » de juin. Les candidats
        # partent dans « Mappings à valider », sans les OF déjà produits ni
        # les OF anciens jamais planifiés (of_planning.etat_des_of).
        if not rows and not tokens and ref_produit_norm and normalize_ref_produit is not None:
            by_ref = c.execute(
                f"""SELECT {_OF_SELECT_COLS} FROM of_imports
                    WHERE TRIM(COALESCE(reference,'')) != ''"""
            ).fetchall()
            rows = [r for r in by_ref
                    if normalize_ref_produit(r["reference"]) == ref_produit_norm]
            if rows:
                try:
                    from app.routers.of_planning import etat_des_of
                    etats = etat_des_of(c, [int(r["id"]) for r in rows], None)
                    rows = [r for r in rows
                            if (etats.get(int(r["id"])) or {}).get("etat") not in ("produit", "ancien")]
                except Exception:
                    pass
            rows = sorted(rows, key=lambda r: (
                0 if (r["pdf_filename"] or "").strip() else 1,
                -(int(r["id"]) if r["id"] is not None else 0),
            ))
            return (None, [dict(r) for r in rows])

        if not rows:
            return (None, [])
        if len(rows) == 1:
            return (rows[0], [])

        # ── Désambiguïsation ─────────────────────────────────────────────────
        def _unique(subset):
            return subset[0] if len(subset) == 1 else None

        win = _unique([r for r in rows if _of_norm_key(r["of_numero"]) == key])

        if win is None and ref_produit_norm and normalize_ref_produit is not None:
            win = _unique([r for r in rows
                           if r["reference"]
                           and normalize_ref_produit(r["reference"]) == ref_produit_norm])

        if win is None and tokens:
            tset = set(tokens)
            win = _unique([r for r in rows if set(_of_tokens(r["of_numero"])) == tset])

        if win is None and machine:
            mk = _of_norm_key(machine)
            win = _unique([r for r in rows
                           if r["machine"] and _of_norm_key(r["machine"]) == mk])

        if win is not None:
            return (win, [])

        # Pas de désambiguïsation possible → ambigu (human-in-the-loop).
        # Tri : OF avec PDF d'abord, puis le plus récent.
        rows = sorted(rows, key=lambda r: (
            0 if (r["pdf_filename"] or "").strip() else 1,
            -(int(r["id"]) if r["id"] is not None else 0),
        ))
        return (None, [dict(r) for r in rows])

def _lookup_of_by_numero(num: Optional[str], ref_produit_norm: Optional[str] = None):
    """Variante "match certain uniquement" pour les appels qui ne gèrent pas
    l'ambiguïté (ex. lookup à la volée depuis /api/of/planning/{id}).

    Retourne la row si match certain, None sinon. Voir _lookup_of_candidates
    pour le détail de la cascade.
    """
    certain, _ = _lookup_of_candidates(num, ref_produit_norm)
    return certain


# ─────────────────────────────────────────────────────────────────────────────
# Relink OF en batch (admin)
#
# Parcourt les planning_entries qui ont un numero_of mais pas de of_import_id
# (ou un lien mort), tente une lookup via _lookup_of_by_numero, et persiste
# le lien si trouvé. Idempotent.
#
# Usage :
#   POST /api/admin/relink-of            → applique
#   POST /api/admin/relink-of?dry_run=1  → simulation (lecture seule)
# ─────────────────────────────────────────────────────────────────────────────


@router.post("/api/admin/relink-of")
def admin_relink_of(request: Request):
    # Ouvert aux admins OF (et non plus au seul superadmin) : c'est l'action
    # « Relancer le mapping automatique » du bouton de l'onglet Dossiers sans OF.
    _require_of_access(request)

    dry_run = (request.query_params.get("dry_run") or "").lower() in ("1", "true", "yes", "on")

    try:
        from app.services.fiche_ref_parser import normalize_ref_produit
    except Exception:
        normalize_ref_produit = None

    total = 0
    relinked = 0
    already_linked = 0
    unmatched = 0
    pending_for_review = 0
    repaired_links = 0
    preview: list = []
    pending_preview: list = []

    with get_db() as conn:
        pe_cols = {r["name"] for r in conn.execute("PRAGMA table_info(planning_entries)").fetchall()}
        has_norm = "ref_produit_norm" in pe_cols

        sql = (
            "SELECT pe.id, pe.numero_of, pe.ref_produit, "
            + ("pe.ref_produit_norm, " if has_norm else "")
            + "pe.of_import_id, m.nom AS machine_nom "
            "FROM planning_entries pe "
            "LEFT JOIN machines m ON m.id = pe.machine_id "
            "WHERE pe.numero_of IS NOT NULL AND TRIM(pe.numero_of) != ''"
        )
        rows = conn.execute(sql).fetchall()
        total = len(rows)

        # Réparation préalable : le pont Access n'écrit que
        # planning_entries.of_import_id, jamais planning_of_links. Ces dossiers
        # sont pourtant liés — sans cette reprise ils comptent « sans OF ».
        try:
            orphans = conn.execute(
                "SELECT pe.id, pe.of_import_id FROM planning_entries pe "
                "JOIN of_imports oi ON oi.id = pe.of_import_id "
                "WHERE pe.of_import_id IS NOT NULL "
                "AND NOT EXISTS (SELECT 1 FROM planning_of_links pl "
                "                WHERE pl.planning_entry_id = pe.id)"
            ).fetchall()
            for o in orphans:
                if not dry_run:
                    conn.execute(
                        "INSERT OR IGNORE INTO planning_of_links "
                        "(planning_entry_id, of_import_id, position, created_by, created_at) "
                        "VALUES (?, ?, 0, 'access_bridge_repair', ?)",
                        (o["id"], o["of_import_id"], _now_paris_iso()),
                    )
                repaired_links += 1
        except Exception:
            repaired_links = 0

        for row in rows:
            # Si lien déjà en place et OF existe, on saute
            if row["of_import_id"]:
                check = conn.execute(
                    "SELECT 1 FROM of_imports WHERE id=?",
                    (row["of_import_id"],),
                ).fetchone()
                if check:
                    already_linked += 1
                    continue
                # lien mort, on retente

            ref_norm = None
            if has_norm:
                ref_norm = (row["ref_produit_norm"] or "").strip() or None
            if not ref_norm and normalize_ref_produit is not None:
                ref_norm = normalize_ref_produit(row["ref_produit"])

            certain, candidates = _lookup_of_candidates(
                row["numero_of"], ref_norm, conn=conn, machine=row["machine_nom"])

            if certain:
                relinked += 1
                if len(preview) < 30:
                    preview.append({
                        "planning_id": row["id"],
                        "planning_numero_of": row["numero_of"],
                        "planning_ref_produit": row["ref_produit"],
                        "of_id": certain["id"],
                        "of_numero": certain["of_numero"],
                        "of_reference": certain["reference"],
                    })
                if not dry_run:
                    conn.execute(
                        "INSERT OR IGNORE INTO planning_of_links "
                        "(planning_entry_id, of_import_id, position, created_by, created_at) "
                        "VALUES (?, ?, 0, 'admin_relink', ?)",
                        (row["id"], certain["id"], _now_paris_iso()),
                    )
                continue

            if candidates:
                # Ambigu : on n'auto-link pas, le service admin choisira via l'UI
                pending_for_review += 1
                if len(pending_preview) < 15:
                    pending_preview.append({
                        "planning_id": row["id"],
                        "planning_numero_of": row["numero_of"],
                        "planning_ref_produit": row["ref_produit"],
                        "candidates_count": len(candidates),
                        "candidates_sample": [
                            {"of_id": c["id"], "of_numero": c["of_numero"]}
                            for c in candidates[:3]
                        ],
                    })
                continue

            unmatched += 1

        if not dry_run:
            conn.commit()

    if not dry_run:
        # Sans ça, le badge « Dossiers sans OF » gardait sa valeur d'avant le
        # rapprochement pendant toute la durée du cache : liste à 7, badge à 16.
        _invalidate_pending_count_cache()

    return {
        "dry_run": dry_run,
        "total_with_numero_of": total,
        "already_linked": already_linked,
        "repaired_links": repaired_links,
        "relinked": relinked,
        "pending_for_review": pending_for_review,
        "pending_preview": pending_preview,
        "unmatched": unmatched,
        "preview": preview,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Mappings OF "à valider" — human-in-the-loop
#
# Quand la lookup automatique trouve PLUSIEURS OF candidats pour un même
# planning_entry (extraction racine 99XXXXX avec multiples matchs et sans
# désambiguïsation possible), on ne lie pas automatiquement : le service
# administration choisit le bon OF via une UI dédiée dans la page Fiches+OF.
#
# Endpoints :
#   GET  /api/admin/of-link-pending/count  → juste le nombre (pour le badge)
#   GET  /api/admin/of-link-pending        → liste détaillée avec candidats
#   POST /api/admin/link-planning-of       → enregistre un choix manuel
# ─────────────────────────────────────────────────────────────────────────────


def _iter_pending_planning_rows(conn):
    """Itère sur les planning_entries sans of_import_id mais avec un numero_of.
    Yield un tuple (row, ref_produit_norm, candidates) UNIQUEMENT pour les cas
    ambigus (2+ candidats sans désambiguïsation possible).
    """
    pe_cols = {r["name"] for r in conn.execute("PRAGMA table_info(planning_entries)").fetchall()}
    has_norm = "ref_produit_norm" in pe_cols

    try:
        from app.services.fiche_ref_parser import normalize_ref_produit
    except Exception:
        normalize_ref_produit = None

    sql = (
        "SELECT pe.id, pe.numero_of, pe.ref_produit, "
        + ("pe.ref_produit_norm, " if has_norm else "")
        + "pe.machine_id, m.nom AS machine_nom "
        "FROM planning_entries pe "
        "LEFT JOIN machines m ON m.id = pe.machine_id "
        "WHERE pe.numero_of IS NOT NULL AND TRIM(pe.numero_of) != '' "
        "AND pe.of_import_id IS NULL "
        # Seuls les dossiers à produire (28/11/2026) : un dossier terminé
        # restait à arbitrer pour toujours, sans que le lien serve à rien.
        "AND COALESCE(pe.statut, 'attente') IN ('attente', 'en_cours') "
        "AND NOT EXISTS (SELECT 1 FROM planning_of_links l WHERE l.planning_entry_id = pe.id)"
    )
    for row in conn.execute(sql).fetchall():
        ref_norm = None
        if has_norm:
            ref_norm = (row["ref_produit_norm"] or "").strip() or None
        if not ref_norm and normalize_ref_produit is not None:
            ref_norm = normalize_ref_produit(row["ref_produit"])

        certain, candidates = _lookup_of_candidates(
            row["numero_of"], ref_norm, conn=conn, machine=row["machine_nom"])
        if certain:
            continue
        if not candidates or len(candidates) < 2:
            continue
        yield row, ref_norm, candidates


_PENDING_COUNT_TTL = 60  # secondes — le badge tolère un léger retard
_pending_count_cache: dict = {"at": 0.0, "data": None}


def _invalidate_pending_count_cache() -> None:
    """À appeler après TOUTE écriture qui change le nombre de dossiers sans OF.

    Le cache est un cache de process, pas de requête : le vider avant l'écriture
    ne sert à rien — un autre admin peut le repeupler avec l'ancienne valeur
    pendant la transaction. Il se vide donc APRÈS le commit, systématiquement.

    Endpoints concernés : import d'un PDF d'OF (auto-link), suppression d'un OF
    (unitaire ou en masse), relance du mapping automatique, ajout et retrait de
    liens planning↔OF, rattachement depuis Besoins matières, push Access.
    """
    _pending_count_cache["at"] = 0.0
    _pending_count_cache["data"] = None


@router.get("/api/admin/of-link-pending/count")
def admin_of_link_pending_count(request: Request):
    """Badge unifié : ambigus (à arbitrer) + dossiers sans aucun OF (à associer).

    Résultat global (pas par utilisateur) → cache process 60 s : le calcul des
    ambigus reste coûteux (cascade de lookups par dossier non lié) et le badge
    est rechargé à chaque affichage du portail par chaque admin.
    """
    _require_of_access(request)
    now = time.monotonic()
    if _pending_count_cache["data"] is not None and now - _pending_count_cache["at"] < _PENDING_COUNT_TTL:
        return _pending_count_cache["data"]
    ambigus = 0
    sans_of = 0
    with get_db() as conn:
        for _ in _iter_pending_planning_rows(conn):
            ambigus += 1
        sans_of = conn.execute(_DOSSIERS_SANS_OF_COUNT_SQL).fetchone()[0]
    # Les ambigus sont des dossiers sans OF : un seul onglet depuis le
    # 29/11/2026, le total ne les compte plus deux fois.
    data = {"count": sans_of, "ambigus": ambigus, "sans_of": sans_of}
    _pending_count_cache["data"] = data
    _pending_count_cache["at"] = now
    return data


@router.get("/api/admin/of-link-pending")
def admin_of_link_pending(request: Request):
    _require_of_access(request)
    # Candidats enrichis (28/11/2026) : produit de l'OF (lu dans la ligne RVGI
    # pour un OF du pont Access) comparé à celui du dossier, état de
    # réutilisation (un OF déjà produit ne se choisit pas), et aperçu du
    # dossier. Le lien passe ensuite par /api/of/{id}/planning, comme partout.
    from app.routers import of_planning as _op
    items: list = []
    with get_db() as conn:
        for row, ref_norm, candidates in _iter_pending_planning_rows(conn):
            d = conn.execute("SELECT * FROM planning_entries WHERE id=?", (row["id"],)).fetchone()
            d = dict(d) if d else {}
            ids = [int(c["id"]) for c in candidates if c.get("id")]
            etats = _op.etat_des_of(conn, ids, d) if ids else {}
            cle_d = _op._cle_produit(row["ref_produit"] or "") or None
            enrichis = []
            for c in candidates:
                c = dict(c)
                full = conn.execute("SELECT * FROM of_imports WHERE id=?", (c["id"],)).fetchone()
                p = _op.produit_de_l_of(conn, dict(full)) if full else None
                c["produit"] = p
                c["meme_produit"] = (p.lower() == cle_d.lower()) if (p and cle_d) else None
                e = etats.get(int(c["id"])) or {}
                c["etat"] = e.get("etat")
                c["note"] = e.get("note")
                c["selectionnable"] = e.get("selectionnable", True)
                enrichis.append(c)
            enrichis.sort(key=lambda c: ({True: 0, None: 1, False: 2}[c.get("meme_produit")],
                                         0 if c.get("selectionnable") else 1))
            items.append({
                "planning_id": row["id"],
                "numero_of": row["numero_of"],
                "reference": d.get("reference"),
                "ref_produit": row["ref_produit"],
                "ref_produit_norm": ref_norm,
                "machine": row["machine_nom"],
                "machine_id": d.get("machine_id"),
                "statut": d.get("statut"),
                "a_placer": bool(int(d.get("a_placer") or 0)),
                "apercu": _op._apercu(d) if d else None,
                "livraison": _op._jour(d.get("date_livraison")) or None,
                "candidates": enrichis,
            })
    return {"total": len(items), "items": items}


@router.post("/api/admin/link-planning-of")
async def admin_link_planning_of(request: Request):
    _require_of_access(request)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body JSON requis.")

    planning_id = body.get("planning_id")
    of_id = body.get("of_id")  # null = délier

    if not isinstance(planning_id, int):
        raise HTTPException(status_code=400, detail="planning_id (int) requis.")
    if of_id is not None and not isinstance(of_id, int):
        raise HTTPException(status_code=400, detail="of_id doit etre int ou null.")

    with get_db() as conn:
        pe = conn.execute(
            "SELECT id FROM planning_entries WHERE id=?", (planning_id,)
        ).fetchone()
        if not pe:
            raise HTTPException(status_code=404, detail="Planning introuvable.")

        if of_id is not None:
            oi = conn.execute(
                "SELECT id FROM of_imports WHERE id=?", (of_id,)
            ).fetchone()
            if not oi:
                raise HTTPException(status_code=404, detail="OF introuvable.")

        if of_id is None:
            # "délier" = retirer TOUS les liens pour ce planning
            conn.execute(
                "DELETE FROM planning_of_links WHERE planning_entry_id=?",
                (planning_id,),
            )
        else:
            user = get_current_user(request)
            who = (user.get("nom") or user.get("email") or str(user.get("id", ""))) if user else ""
            conn.execute(
                "INSERT OR IGNORE INTO planning_of_links "
                "(planning_entry_id, of_import_id, position, created_by, created_at) "
                "VALUES (?, ?, 0, ?, ?)",
                (planning_id, of_id, who, _now_paris_iso()),
            )
        # Action manuelle : désactive l'auto-link futur pour ce planning
        try:
            conn.execute("UPDATE planning_entries SET of_link_user_managed=1 WHERE id=?", (planning_id,))
        except Exception:
            pass
        conn.commit()

    _invalidate_pending_count_cache()
    return {"linked": True, "planning_id": planning_id, "of_id": of_id}


# ─────────────────────────────────────────────────────────────────────────────
# Dossiers sans aucun OF lié (planning_of_links vide)
# ─────────────────────────────────────────────────────────────────────────────

# Un dossier n'est « sans OF » que s'il n'a NI ligne dans planning_of_links,
# NI of_import_id pointant sur un OF réel : le pont Access ne renseigne que la
# seconde colonne, ses dossiers étaient donc comptés à tort.
_DOSSIERS_SANS_OF_WHERE = (
    "WHERE NOT EXISTS (SELECT 1 FROM planning_of_links pl "
    "                  WHERE pl.planning_entry_id = pe.id) "
    "AND NOT EXISTS (SELECT 1 FROM of_imports oi "
    "                WHERE oi.id = pe.of_import_id) "
    "AND COALESCE(pe.statut, '') != 'termine'"
)

_DOSSIERS_SANS_OF_COUNT_SQL = (
    "SELECT COUNT(*) FROM planning_entries pe " + _DOSSIERS_SANS_OF_WHERE
)


def _jour_fr(iso) -> Optional[str]:
    s = str(iso or "")[:10]
    return "%s/%s/%s" % (s[8:10], s[5:7], s[0:4]) if len(s) == 10 and s[4] == "-" else (s or None)


def _passage(planned_start, a_placer, aujourd_hui) -> dict:
    """Date de passage en machine d'un dossier placé, jours restants et
    urgence (réservation à moins de RESERVATION_URGENCE_JOURS sans commande)."""
    s = str(planned_start or "")[:10]
    if bool(int(a_placer or 0)) or len(s) != 10:
        return {"passage": None, "jours_avant_passage": None, "urgent": False}
    try:
        j = (datetime.strptime(s, "%Y-%m-%d").date() - aujourd_hui).days
    except ValueError:
        return {"passage": None, "jours_avant_passage": None, "urgent": False}
    return {"passage": s, "jours_avant_passage": j, "urgent": j <= _urgence_jours()}


def _urgence_jours() -> int:
    from config import RESERVATION_URGENCE_JOURS
    return int(RESERVATION_URGENCE_JOURS)


def _reservation(reference) -> bool:
    try:
        from app.routers.of_planning import reference_a_venir
        return bool(reference_a_venir(reference))
    except Exception:
        return False


@router.get("/api/admin/dossiers-sans-of/count")
def admin_dossiers_sans_of_count(request: Request):
    _require_of_access(request)
    with get_db() as conn:
        n = conn.execute(_DOSSIERS_SANS_OF_COUNT_SQL).fetchone()[0]
    return {"count": int(n)}


@router.get("/api/admin/dossiers-sans-of")
def admin_dossiers_sans_of(request: Request):
    _require_of_access(request)
    rows = []
    with get_db() as conn:
        rows = conn.execute(
            "SELECT pe.id, pe.numero_of, pe.ref_produit, pe.ref_produit_norm, "
            "       pe.machine_id, m.nom AS machine_nom, "
            "       pe.created_at AS planning_created_at, "
            "       pe.statut, pe.duree_heures, pe.format_l, pe.format_h, "
            "       pe.reference, pe.client, pe.date_livraison, pe.a_placer, "
            "       pe.laize, pe.planned_start, pe.exigences_production, pe.created_by "
            "FROM planning_entries pe "
            "LEFT JOIN machines m ON m.id = pe.machine_id "
            + _DOSSIERS_SANS_OF_WHERE
            + " ORDER BY pe.created_at DESC, pe.id DESC"
        ).fetchall()
    items = []
    aujourd_hui = datetime.now(_PARIS).date()
    for r in rows:
        # « rapprochable » = il y a de quoi tenter un mapping automatique.
        # "Marché 761" n'a ni token numérique ni référence produit : aucun
        # algorithme ne le retrouvera, il faut l'attacher à la main.
        has_token = bool(_of_tokens(r["numero_of"]))
        has_ref = bool((r["ref_produit_norm"] or "").strip())
        items.append({
            "planning_id": r["id"],
            "numero_of": r["numero_of"],
            "ref_produit": r["ref_produit"],
            "ref_produit_norm": r["ref_produit_norm"],
            "machine": r["machine_nom"],
            "statut": r["statut"],
            "duree_heures": r["duree_heures"],
            "created_at": r["planning_created_at"],
            "rapprochable": has_token or has_ref,
            # Onglet unique « Dossiers sans OF » (29/11/2026) : de quoi
            # reconnaître le dossier, et ranger les réservations « ???? » à part.
            "reference": r["reference"],
            "machine_id": r["machine_id"],
            "client": r["client"],
            "livraison": _jour_fr(r["date_livraison"]),
            "a_placer": bool(int(r["a_placer"] or 0)),
            "reservation": _reservation(r["reference"]),
            # Réservations (29/11/2026) : sans référence produit, on les
            # reconnaît au format et à la date de passage en machine.
            "format_l": r["format_l"],
            "format_h": r["format_h"],
            "laize": r["laize"],
            "exigences": (r["exigences_production"] or "").strip() or None,
            "cree_par": r["created_by"],
            **_passage(r["planned_start"], r["a_placer"], aujourd_hui),
        })
    return {
        "total": len(items),
        "rapprochables": sum(1 for i in items if i["rapprochable"]),
        "urgence_jours": _urgence_jours(),
        "items": items,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Liens multi-OF par planning_entry (POST = ajoute, DELETE = retire)
# ─────────────────────────────────────────────────────────────────────────────


@router.post("/api/admin/planning-of-links")
async def admin_add_planning_of_links(request: Request):
    user = _require_of_access(request)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body JSON requis.")

    planning_id = body.get("planning_id")
    of_ids = body.get("of_ids")
    if not isinstance(planning_id, int):
        raise HTTPException(status_code=400, detail="planning_id (int) requis.")
    if not isinstance(of_ids, list) or not of_ids:
        raise HTTPException(status_code=400, detail="of_ids (liste non vide) requis.")
    of_ids = [int(x) for x in of_ids if isinstance(x, int) or (isinstance(x, str) and x.isdigit())]
    of_ids = list(dict.fromkeys(of_ids))  # dedup, garde ordre
    if not of_ids:
        raise HTTPException(status_code=400, detail="of_ids invalides.")

    who = (user.get("nom") or user.get("email") or str(user.get("id", ""))) if user else ""
    now = _now_paris_iso()
    added = 0
    skipped_existing = 0
    not_found: list = []
    with get_db() as conn:
        pe = conn.execute("SELECT id FROM planning_entries WHERE id=?", (planning_id,)).fetchone()
        if not pe:
            raise HTTPException(status_code=404, detail="Planning introuvable.")
        # Un OF déjà produit ne se réutilise pas (22/11/2026).
        from app.routers.of_planning import verifier_reutilisable
        verifier_reutilisable(conn, of_ids, planning_id)
        # Récupère la position max actuelle pour append à la fin
        cur_max = conn.execute(
            "SELECT COALESCE(MAX(position), -1) FROM planning_of_links WHERE planning_entry_id=?",
            (planning_id,),
        ).fetchone()[0]
        next_pos = int(cur_max) + 1
        for of_id in of_ids:
            oi = conn.execute("SELECT id FROM of_imports WHERE id=?", (of_id,)).fetchone()
            if not oi:
                not_found.append(of_id)
                continue
            cur = conn.execute(
                "SELECT id FROM planning_of_links WHERE planning_entry_id=? AND of_import_id=?",
                (planning_id, of_id),
            ).fetchone()
            if cur:
                skipped_existing += 1
                continue
            conn.execute(
                "INSERT INTO planning_of_links "
                "(planning_entry_id, of_import_id, position, created_by, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (planning_id, of_id, next_pos, who, now),
            )
            next_pos += 1
            added += 1
        # Action manuelle : désactive l'auto-link futur pour ce planning
        try:
            conn.execute("UPDATE planning_entries SET of_link_user_managed=1 WHERE id=?", (planning_id,))
        except Exception:
            pass
        conn.commit()
    _invalidate_pending_count_cache()
    return {
        "planning_id": planning_id,
        "added": added,
        "skipped_existing": skipped_existing,
        "not_found": not_found,
    }


@router.delete("/api/admin/planning-of-links")
async def admin_remove_planning_of_link(request: Request):
    _require_of_access(request)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body JSON requis.")
    planning_id = body.get("planning_id")
    of_id = body.get("of_id")
    if not isinstance(planning_id, int) or not isinstance(of_id, int):
        raise HTTPException(status_code=400, detail="planning_id et of_id (int) requis.")
    with get_db() as conn:
        cur = conn.execute(
            "DELETE FROM planning_of_links WHERE planning_entry_id=? AND of_import_id=?",
            (planning_id, of_id),
        )
        # Action manuelle : désactive l'auto-link futur pour ce planning
        try:
            conn.execute("UPDATE planning_entries SET of_link_user_managed=1 WHERE id=?", (planning_id,))
        except Exception:
            pass
        conn.commit()
        deleted = cur.rowcount or 0
    _invalidate_pending_count_cache()
    return {"deleted": int(deleted), "planning_id": planning_id, "of_id": of_id}


# ─────────────────────────────────────────────────────────────────────────────
# Recherche d'OF (picker dans l'UI "Dossiers sans OF" et panneau planning)
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/api/of/search")
def of_search(request: Request):
    _require_of_access(request)
    q = (request.query_params.get("q") or "").strip()
    try:
        limit = int(request.query_params.get("limit") or 20)
    except Exception:
        limit = 20
    limit = max(1, min(limit, 50))
    rows = []
    with get_db() as conn:
        if q:
            like = f"%{q}%"
            rows = conn.execute(
                f"""SELECT {_OF_SELECT_COLS}
                    FROM of_imports
                    WHERE LOWER(COALESCE(of_numero,''))    LIKE LOWER(?)
                       OR LOWER(COALESCE(reference,''))   LIKE LOWER(?)
                       OR LOWER(COALESCE(machine,''))     LIKE LOWER(?)
                    ORDER BY date_import DESC, id DESC
                    LIMIT ?""",
                (like, like, like, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                f"""SELECT {_OF_SELECT_COLS}
                    FROM of_imports
                    ORDER BY date_import DESC, id DESC
                    LIMIT ?""",
                (limit,),
            ).fetchall()
    return {"items": [_row_dict(r) for r in rows]}


@router.get("/api/of/proposition")
def of_proposition(request: Request):
    """L'OF tel qu'il découle d'une fiche technique, pour `qte` étiquettes.

    Le geste du formulaire « Nouvel OF » d'Access : on choisit la fiche, on
    donne le délai et le nombre d'étiquettes, le reste se recopie ou se
    calcule. Lecture seule — l'enregistrement passe par POST /api/of.
    Déclarée avant /api/of/{of_id} : sinon « proposition » serait lu comme
    un identifiant.
    """
    _require_of_access(request)
    try:
        fiche_id = int(request.query_params.get("fiche_id") or 0)
    except ValueError:
        fiche_id = 0
    if not fiche_id:
        raise HTTPException(status_code=400, detail="Fiche technique absente.")
    from app.services.of_proposition import proposer
    try:
        valeurs = json.loads(request.query_params.get("valeurs") or "{}")
    except ValueError:
        valeurs = {}
    try:
        fiche_maj = json.loads(request.query_params.get("fiche_maj") or "{}")
    except ValueError:
        fiche_maj = {}
    with get_db() as conn:
        res = proposer(conn, fiche_id, request.query_params.get("qte"),
                       arrondir=request.query_params.get("arrondir") == "1",
                       valeurs=valeurs if isinstance(valeurs, dict) else {},
                       corriges=request.query_params.get("corriges"),
                       fiche_maj=fiche_maj if isinstance(fiche_maj, dict) else None)
    if not res:
        raise HTTPException(status_code=404, detail="Fiche technique introuvable.")
    return res


@router.get("/api/of/depuis-commandes")
def of_depuis_commandes(request: Request):
    """Fiche(s), quantité et délai que proposent les commandes cochées.

    `c` : les lignes du sélecteur RVGI en JSON ([{numero, ligne, qte}]).
    Lecture seule, d'où un GET : un POST serait journalisé comme une action.
    """
    _require_of_access(request)
    try:
        lignes = json.loads(request.query_params.get("c") or "[]")
    except ValueError:
        raise HTTPException(status_code=400, detail="Lignes de commande illisibles.")
    if not isinstance(lignes, list):
        raise HTTPException(status_code=400, detail="Lignes de commande illisibles.")
    from app.services.of_proposition import depuis_commandes
    with get_db() as conn:
        try:
            sauf = int(request.query_params.get("of_id") or 0) or None
        except ValueError:
            sauf = None
        return depuis_commandes(conn, lignes[:200], sauf_of_id=sauf)


_TITRE_FICHE_MANQUANTE = "Fiche technique manquante"
SIGNALEMENTS_FICHE_PAR_JOUR = 30


@router.post("/api/of/signaler-fiche-manquante")
async def of_signaler_fiche_manquante(request: Request):
    """L'ADV signale qu'aucune fiche technique n'existe pour l'article d'une
    commande. Une tâche part dans le gestionnaire, assignée aux superadmins,
    avec de quoi analyser sans rouvrir l'OF : article, désignation, commande,
    quantité, délai, fiches voisines du même client, OF déjà faits.

    Un article déjà signalé et pas encore traité ne crée pas de seconde tâche.
    """
    from config import ROLE_SUPERADMIN, TACHES_STATUTS, public_base_url, role_label
    from app.routers.taches import creer_tache_pour
    from app.services.of_proposition import _cle_produit, depuis_commandes, fiches_du_produit

    user = _require_of_access(request)
    body = await request.json()
    lignes = _lignes_commandes(body.get("commandes"))[:50]
    commentaire = " ".join(str(body.get("commentaire") or "").split())[:1000]
    finals = [s["code"] for s in TACHES_STATUTS if s.get("final")]

    with get_db() as conn:
        info = depuis_commandes(conn, lignes) if lignes else {}
        article = _cle_produit(info.get("article") or body.get("article"))
        if not article:
            raise HTTPException(status_code=400, detail="Aucun article à signaler : choisissez d'abord la commande.")
        if fiches_du_produit(conn, article):
            raise HTTPException(status_code=409,
                                detail="Une fiche technique existe pour l'article %s : choisissez-la dans la recherche." % article)
        titre = "%s — article %s" % (_TITRE_FICHE_MANQUANTE, article)
        deja = conn.execute(
            "SELECT id FROM taches WHERE titre = ? AND statut NOT IN (%s) ORDER BY id DESC LIMIT 1"
            % ",".join("?" * len(finals)), [titre] + finals,
        ).fetchone()
        if deja:
            return {"success": True, "deja": True, "tache_id": deja["id"]}
        nb = conn.execute(
            "SELECT COUNT(*) FROM taches WHERE createur_user_id = ? AND titre LIKE ? AND substr(created_at,1,10) = ?",
            (user["id"], _TITRE_FICHE_MANQUANTE + "%", _now_paris_iso()[:10]),
        ).fetchone()[0]
        if nb >= SIGNALEMENTS_FICHE_PAR_JOUR:
            raise HTTPException(status_code=429, detail="Trop de signalements aujourd'hui — réessayez demain.")
        superadmins = [r["id"] for r in conn.execute(
            "SELECT id FROM users WHERE role = ? AND actif = 1 ORDER BY id", (ROLE_SUPERADMIN,)
        ).fetchall()]
        if not superadmins:
            raise HTTPException(status_code=503, detail="Aucun administrateur pour recevoir le signalement.")

        client = article.split("/")[0]
        voisines = [r["reference"] for r in conn.execute(
            "SELECT DISTINCT reference FROM fiches_techniques WHERE ref_produit_norm LIKE ? ORDER BY reference LIMIT 12",
            (client + "/%",),
        ).fetchall()]
        ofs = conn.execute(
            "SELECT of_numero, date_creation FROM of_imports WHERE reference = ? ORDER BY id DESC LIMIT 5",
            (article,),
        ).fetchall()

        fr = lambda d: "/".join(reversed(str(d)[:10].split("-"))) if d else ""
        cmd = info.get("lignes") or []
        designation = next((x.get("designation") for x in cmd if x.get("designation")), None)
        desc = [
            "Aucune fiche technique dans MySifa pour l'article %s, au moment de créer un OF." % article,
            "",
            "Signalé par : %s (%s)" % (user.get("nom") or user.get("email") or "", role_label(user.get("role"))),
        ]
        if designation:
            desc.append("Désignation : %s" % designation)
        if cmd:
            desc.append("Commande : %s" % ", ".join(
                "%s%s" % (x["numero"], (" L%s" % x["ligne"]) if x.get("ligne") is not None else "") for x in cmd))
        if info.get("qte_etiquettes"):
            desc.append("Quantité commandée : %s %s" % (
                "{:,}".format(int(info["qte_etiquettes"])).replace(",", " "),
                "rouleaux" if info.get("au_metre") else "étiquettes"))
        if info.get("date_livraison"):
            desc.append("Livraison : %s" % fr(info["date_livraison"]))
        desc.append("Fiches du même client (%s) : %s" % (
            client, ", ".join(voisines) if voisines else "aucune"))
        desc.append("OF déjà faits dans MySifa pour cet article : %s" % (
            ", ".join("%s (%s)" % (o["of_numero"], o["date_creation"] or "?") for o in ofs) if ofs else "aucun"))
        if cmd and cmd[0].get("id"):
            desc.append("Commande dans l'ERP : %s/erp#/commandes?fiche=commandes:%s" % (public_base_url(), cmd[0]["id"]))
        desc.append("Les fiches viennent de la base Access des fiches techniques, synchronisée vers MySifa.")
        if commentaire:
            desc += ["", "Commentaire : %s" % commentaire]
        try:
            tid = creer_tache_pour(conn, user, titre=titre, description="\n".join(desc),
                                   ttype="support", module="prod", service=ROLE_SUPERADMIN,
                                   assignes=superadmins)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from None
        conn.commit()
    return {"success": True, "deja": False, "tache_id": tid}


@router.get("/api/of/modele")
def of_modele(request: Request):
    """Les positions des cases de l'OF, pour les corriger directement dessus."""
    _require_of_access(request)
    from app.services.of_pdf_generator import cases_du_modele
    return cases_du_modele()


@router.get("/api/of/modele.png")
def of_modele_image(request: Request, fond: int = 0):
    """Le modèle vierge de l'OF en image, fond de la feuille à l'écran.
    `fond=1` : sans les libellés, que l'écran écrit lui-même."""
    _require_of_access(request)
    chemin = os.path.join(BASE_DIR, "data", "of_modele_fond.png" if fond else "of_modele.png")
    if not os.path.isfile(chemin):
        raise HTTPException(status_code=503, detail="Modèle d'OF introuvable sur le serveur.")
    return FileResponse(chemin, media_type="image/png",
                        headers={"Cache-Control": "private, max-age=86400"})


@router.post("/api/of/apercu-derives")
async def of_apercu_derives(request: Request):
    """Ce que l'OF imprime sans que ce soit une case : les bobinettes."""
    _require_of_access(request)
    body = await request.json()
    champs = {k: _coerce_of_value(k, v) for k, v in body.items() if k in OF_DATA_FIELDS}
    from app.services.of_pdf_generator import lignes_bobinettes
    from app.services.of_proposition import libelles_de_la_fiche
    with get_db() as conn:
        _appliquer_references(conn, champs, REFERENCES_OF)
        libelles_de_la_fiche(conn, champs, body.get("fiche_id"))
    return {"bobinettes": lignes_bobinettes(champs)}


@router.post("/api/of/apercu")
async def of_apercu(request: Request):
    """L'OF en cours de saisie, imprimé sur le modèle atelier, SANS rien
    enregistrer. Dans Access, l'ADV voit le document pendant qu'elle le
    remplit ; la fenêtre « Nouvel OF » rappelle cette route à chaque
    modification. C'est le même générateur que l'OF enregistré
    (generate_of_pdf) : ce qu'elle relit est ce qui partira à l'atelier.

    POST parce que l'OF entier ne tient pas dans une adresse ; exclu du
    journal (audit_taxonomy.SKIP_PREFIXES) puisque rien ne change.
    """
    _require_of_access(request)
    body = await request.json()
    champs = {k: _coerce_of_value(k, v) for k, v in body.items()
              if k in OF_DATA_FIELDS or k in OF_RETOUR_FIELDS}
    champs["termine"] = 1 if _vrai(body.get("termine")) else 0
    with get_db() as conn:
        # Le texte imprimé d'une matière découle de sa référence et de la
        # fiche, comme à l'enregistrement.
        _appliquer_references(conn, champs, REFERENCES_OF)
        from app.services.of_proposition import libelles_de_la_fiche
        libelles_de_la_fiche(conn, champs, body.get("fiche_id"))
    champs["cases_libres"] = body.get("cases_libres")
    try:
        from app.services.of_pdf_generator import generate_of_pdf
        pdf_bytes = generate_of_pdf(champs)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="apercu_of.pdf"',
                 "Cache-Control": "no-store"},
    )


@router.get("/api/of/scans-produit")
def of_scans_produit(request: Request):
    """Les derniers OF terminés scannés d'un produit (`ref`, « 1153/0009 »).

    Montrés à l'étape 2 de la fenêtre OF : l'ADV relit les annotations de
    la dernière production (réglages, problèmes, gâche) avant de lancer la
    suivante. `sauf` écarte l'OF ouvert lui-même.
    """
    _require_of_access(request)
    from app.services.of_proposition import _cle_produit
    cle = _cle_produit(request.query_params.get("ref"))
    if not cle:
        return {"scans": []}
    try:
        limite = max(1, min(int(request.query_params.get("limit") or 3), 10))
        sauf = int(request.query_params.get("sauf") or 0)
    except ValueError:
        limite, sauf = 3, 0
    with get_db() as conn:
        rows = conn.execute(
            "SELECT d.id, d.of_numero, d.ref_produit_norm, d.nb_pages, "
            "       (" + _SQL_DATE_SCAN + ") AS date_scan "
            "  FROM produit_documents d "
            " WHERE d.ref_produit_norm = ? AND COALESCE(d.of_import_id, 0) <> ? "
            " ORDER BY date_scan DESC, d.id DESC LIMIT ?",
            (cle, sauf, limite),
        ).fetchall()
    return {"scans": [_scan_public(r) for r in rows]}


@router.get("/api/of/comparaison-access/bilan")
def bilan_comparaison_access(request: Request):
    """Où en est le test MySifa / Access : identiques, écarts, cases en cause."""
    require_superadmin(request)
    from app.services.of_comparaison import bilan
    with get_db() as conn:
        return bilan(conn)


@router.get("/api/of/comparaison-access/{of_id:int}")
def comparaison_access(of_id: int, request: Request):
    """La version MySifa et la version Access d'un OF créé des deux côtés."""
    require_superadmin(request)
    from app.services.of_comparaison import comparaison
    with get_db() as conn:
        o = conn.execute("SELECT id, of_numero, reference FROM of_imports WHERE id = ?", (of_id,)).fetchone()
        c = comparaison(conn, of_id) if o else None
    if not c:
        raise HTTPException(status_code=404, detail="Cet OF n'existe pas des deux côtés.")
    return {**dict(o), **c}


@router.get("/api/of/marche")
def of_marche(request: Request, numero: str = "", reference: str = "", fiche_id: Optional[int] = None):
    """La ligne de marché RVGI que désigne le numéro de l'OF en cours."""
    _require_of_access(request)
    from app.services.of_marche import marche_de_of
    fiche = None
    if fiche_id:
        with get_db() as conn:
            r = conn.execute("SELECT * FROM fiches_techniques WHERE id = ?", (fiche_id,)).fetchone()
            fiche = dict(r) if r else None
    return {"marche": marche_de_of(numero, reference, fiche)}


@router.get("/api/of/controle")
def of_controle(request: Request):
    """La fiche (et la référence) de l'OF concordent-elles avec les
    commandes cochées ? Sert l'alerte de la fenêtre, avant tout clic sur
    « Créer » ; la création refait le même contrôle et le fait respecter."""
    _require_of_access(request)
    try:
        lignes = json.loads(request.query_params.get("c") or "[]")
    except ValueError:
        lignes = []
    from app.services.of_proposition import controler_concordance
    with get_db() as conn:
        return controler_concordance(
            conn, _lignes_commandes(lignes if isinstance(lignes, list) else [])[:200],
            request.query_params.get("fiche_id") or None,
            request.query_params.get("reference") or None,
        )


# ═══════════════════════════════════════════════════════════════════════════
# Création dans MySifa
# ═══════════════════════════════════════════════════════════════════════════
#
# Jusqu'ici un OF et une fiche technique ne pouvaient qu'ARRIVER : du pont
# Access ou de la lecture d'un PDF. L'ADV qui prépare une production devait
# donc passer par Access pour créer le document, puis attendre la synchro pour
# le voir dans MySifa. Ces deux routes ferment la boucle.
#
# Trois choses les distinguent d'un import, et expliquent le reste du code :
#
# 1. `source = 'mysifa'` — sans quoi un OF saisi ici est indiscernable d'un OF
#    venu d'Access, et le prochain sync croirait devoir le compléter.
# 2. Tout ce qui est saisi est marqué manuel. C'est le contrat de
#    `documents_verite` : Access ne réécrit pas une valeur posée par un humain.
# 3. `valide = 0`. Créer n'est pas relire — la validation reste un second geste,
#    fait par quelqu'un qui contrôle, comme pour un document importé.

from app.services import rvgi_rattachement as ratt  # noqa: E402  (bas de module)
from app.services.audit_service import log_action  # noqa: E402


def _valeurs_non_vides(champs: dict) -> list:
    return [k for k, v in champs.items()
            if v is not None and str(v).strip() != ""]


def _lignes_commandes(brut) -> list:
    """Normalise les lignes de commande postées par le sélecteur RVGI."""
    lignes = []
    for l in (brut or []):
        if not isinstance(l, dict):
            continue
        numero = str(l.get("numero") or "").strip()
        if not numero:
            continue
        lignes.append({
            "numero": numero,
            "ligne": l.get("ligne"),
            "qte": l.get("qte"),
            "vu_qte": l.get("vu_qte"),
            "vu_article": l.get("vu_article"),
            "vu_client": l.get("vu_client"),
            "confirme": bool(l.get("confirme")),
        })
    return lignes


@router.post("/api/of")
async def create_of(request: Request):
    """Crée un OF dans MySifa, éventuellement rattaché à des commandes RVGI.

    Le numéro suit la règle des dossiers de fabrication : il se PROPOSE depuis
    les numéros de commande rattachés (« 9932128+129 », « 9932128/L1-3 ») et
    reste modifiable. Un OF peut couvrir une commande entière, quelques-unes de
    ses lignes, ou plusieurs commandes — c'est l'ADV qui arbitre, parce qu'elle
    seule sait ce qui part sur la même bobine.
    """
    user = _require_of_access(request)
    body = await request.json()

    champs = {k: _coerce_of_value(k, v) for k, v in body.items() if k in OF_DATA_FIELDS}
    from app.services.of_proposition import lire_corriges
    corriges = lire_corriges(body.get("champs_corriges"))
    if corriges:
        champs["champs_corriges"] = json.dumps(corriges)
    from app.services.of_pdf_generator import lire_cases_libres
    libres = lire_cases_libres(body.get("cases_libres"))
    if libres:
        champs["cases_libres"] = json.dumps(libres, ensure_ascii=False)
    commandes = _lignes_commandes(body.get("commandes"))

    numero = (champs.get("of_numero") or "").strip() if champs.get("of_numero") else ""
    # Un numéro PROPOSÉ reçoit un suffixe s'il est déjà pris ; un numéro TAPÉ
    # par l'ADV reste tel quel, et le doublon est refusé plus bas.
    propose = False
    if not numero and commandes:
        nommees, totaux = ratt.lignes_a_numeroter(commandes)
        numero = ratt.proposer_reference(nommees, totaux)
        propose = bool(numero)
    if not numero:
        raise HTTPException(
            status_code=400,
            detail="Numéro d'OF absent. Renseignez-le, ou rattachez au moins "
                   "une commande pour qu'il soit proposé.",
        )
    champs["of_numero"] = numero

    if not (champs.get("reference") or "").strip():
        raise HTTPException(status_code=400, detail="Référence produit obligatoire.")

    maintenant = _now_paris_iso()
    qui = (user.get("nom") or user.get("email") or "").strip() or None

    # Un OF se fait à partir d'une fiche technique, et la fiche doit être
    # celle d'un article des commandes rattachées (of_proposition). Un écart
    # passe seulement avec un motif, gardé dans l'OF et dans le journal.
    fiche_id = body.get("fiche_id")
    if not fiche_id:
        raise HTTPException(status_code=400, detail="Choisissez la fiche technique de l'OF.")
    from app.services.of_proposition import controler_concordance
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM fiches_techniques WHERE id = ?",
                            (fiche_id,)).fetchone():
            raise HTTPException(status_code=400, detail="Fiche technique introuvable.")
        controle = controler_concordance(conn, commandes, fiche_id, champs.get("reference"))
    ecart = None
    if not controle["ok"]:
        motif = str(body.get("forcer_motif") or "").strip()
        if len(motif) < 10:
            raise HTTPException(
                status_code=409,
                detail=controle["message"] + " Indiquez le motif de l'écart pour créer quand même.",
            )
        ecart = {"message": controle["message"], "motif": motif}
        note = "Écart fiche / commandes accepté par %s : %s" % (qui or "?", motif)
        champs["observations"] = ((champs.get("observations") or "").strip() + "\n" + note).strip()

    fiche_ecrite = None
    with get_db() as conn:
        fiche_ecrite = _appliquer_fiche_en_attente(conn, body.get("fiche_maj"), qui)
        # Le texte imprimé est posé AVANT l'insertion : la désignation de la
        # référence, puis le libellé de la fiche quand c'est sa matière.
        _appliquer_references(conn, champs, REFERENCES_OF)
        from app.services.of_proposition import libelles_de_la_fiche
        libelles_de_la_fiche(conn, champs, fiche_id)
        # Créé dans Access d'abord : la saisie MySifa rejoint cet OF au lieu
        # d'en faire un second, sans rien demander à l'ADV (of_comparaison).
        from app.services.of_comparaison import completer_of_access, of_access_a_completer
        completer = of_access_a_completer(conn, numero, champs.get("reference"), champs.get("qte_etiquettes"))
        if completer:
            numero = champs["of_numero"] = completer["of_numero"]
        else:
            # Vraiment un second OF du même numéro (autre quantité que celui
            # d'Access, ou numéro proposé) : « (2) », signalé « Doublon
            # possible ». L'ADV n'est pas bloquée.
            from app.services.of_comparaison import second_of
            if propose or second_of(conn, numero, champs.get("reference"), champs.get("qte_etiquettes")):
                from app.services.of_doublons import trouver_of
                base, n = numero, 2
                while ratt.numero_of_libre(conn, numero) != numero or trouver_of(conn, numero, champs.get("reference")):
                    numero = "%s (%d)" % (base, n)
                    n += 1
                champs["of_numero"] = numero
        double = None if completer else conn.execute(
            "SELECT id FROM of_imports WHERE LOWER(TRIM(of_numero)) = LOWER(TRIM(?))",
            (numero,),
        ).fetchone()
        if not double and not completer:
            # Le même OF, déjà arrivé d'Access ou d'un PDF sous une autre écriture.
            from app.services.of_doublons import trouver_of
            autre = trouver_of(conn, numero, champs.get("reference"))
            if autre:
                raise HTTPException(
                    status_code=409,
                    detail="L'OF %s existe déjà pour ce produit, écrit « %s ». Ouvrez-le dans la liste, "
                           "ou tapez un autre numéro pour créer un second OF." % (numero, autre[0]["of_numero"]),
                )
        if double:
            # On refuse plutôt que de créer un homonyme : deux OF du même numéro
            # rendraient le rapprochement dossier↔OF indécidable, et c'est
            # exactement ce que l'onglet « Mappings à valider » sert à éviter.
            raise HTTPException(
                status_code=409,
                detail="L'OF %s existe déjà (#%d)." % (numero, double["id"]),
            )

        colonnes = list(champs.keys()) + [
            "source", "statut", "valide", "cree_par", "cree_le",
            "date_import", "imported_by",
        ]
        valeurs = list(champs.values()) + [
            "mysifa", "cree", 0, qui, maintenant, maintenant, qui,
        ]
        if completer:
            of_id = completer["id"]
            completer_of_access(conn, completer, champs, qui, maintenant)
        else:
            cur = conn.execute(
                "INSERT INTO of_imports (%s) VALUES (%s)"
                % (", ".join(colonnes), ", ".join("?" * len(colonnes))),
                valeurs,
            )
            of_id = cur.lastrowid
            marquer_champs_manuels(conn, "of_imports", of_id, _valeurs_non_vides(champs))

        rattachement = None
        if commandes:
            try:
                rattachement = ratt.enregistrer(
                    conn, "of", of_id, "commande", commandes, qui or "",
                )
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
        conn.commit()

    linked = _autolink_of_to_planning(of_id, numero, created_by="of_mysifa")
    _invalidate_pending_count_cache()

    # Ligne explicite plutôt que la ligne générique du middleware : le journal
    # doit dire QUEL OF a été créé et sur quelles commandes, sans quoi il faut
    # rouvrir la base pour comprendre une entrée.
    log_action(
        user=user, action="CREATE", module="of",
        objet="OF %s · %s" % (numero, champs.get("reference") or ""),
        detail={"source": "mysifa",
                "deja_dans_access": bool(completer),
                "commandes": [l["numero"] for l in commandes],
                "fiche_id": fiche_id,
                "ecart_fiche_commandes": ecart,
                "dossiers_relies": linked},
        request=request,
    )

    return {
        "created": True, "id": of_id, "of_numero": numero,
        "rattachement": rattachement, "linked_entries": linked,
        "fiche": fiche_ecrite,
    }


@router.post("/api/fiches-techniques")
async def create_fiche(request: Request):
    """Crée une fiche technique dans MySifa.

    La référence porte le lien vers l'ERP : « 1026/0020 » est le couple
    code1/code2 d'un article de RVGI. On le résout à la création et on le
    STOCKE — le redeviner à chaque lecture ferait glisser une fiche d'un
    article à l'autre au premier renommage.
    """
    user = _require_of_access(request)
    body = await request.json()

    reference = str(body.get("reference") or "").strip()
    if not reference:
        raise HTTPException(status_code=400, detail="Référence obligatoire.")

    EDITABLES = {
        "reference", "designation", "client", "format",
        "eti_laize", "eti_longueur", "eti_rayons", "eti_perforations",
        "mod_laize", "mod_longueur", "mod_nb_front",
        "lateral_ext", "horizontal", "lateral_int",
        "support", "matiere", "glassine", "laize_optimale", "laize_optionnelle",
        "epaisseur", "adhesif", "qte_au_mille",
        "machine", "nb_couleurs", "recto", "verso",
        "outil1_forme", "outil1_numero_sifa", "outil1_laize", "outil1_epaisseur",
        "outil1_nb_dents", "outil1_nb_front", "outil1_nb_avance",
        "outil2_forme", "outil2_numero_sifa", "outil2_epaisseur",
        "outil2_nb_dents", "outil2_nb_front", "outil2_nb_avance",
        "outil3_forme", "outil3_numero_sifa", "outil3_epaisseur",
        "outil3_nb_dents", "outil3_nb_front", "outil3_nb_avance",
        "outil1_magnetique", "outil2_magnetique", "outil3_magnetique",
        "tete1_pantone", "tete1_couleur", "tete1_anilox", "tete1_composition",
        "tete2_pantone", "tete2_couleur", "tete2_anilox", "tete2_composition",
        "tete3_pantone", "tete3_couleur", "tete3_anilox", "tete3_composition",
        "remarque", "mandrin_dia", "mandrin_longueur", "enroulement",
        "nb_etiq_bobin", "dia_ext", "poids", "conditionnement", "cales_sachets",
        "cartons", "nb_au_sol", "nb_etage", "nb_bobines_carton",
        "palette_type", "palette_nb_cartons_sol", "palette_nb_cartons_hauteur",
        "palette_hauteur_max", "particularite", "notes", "grammage",
        "article_code1", "article_code2", "article_libelle",
        "support_ref_id", "glassine_ref_id", "adhesif_ref_id",
        "carton_ref_id", "mandrin_ref_id", "palette_ref_id",
    }
    champs = {k: v for k, v in body.items() if k in EDITABLES or k in FICHE_ACCESS}
    champs["reference"] = reference

    # Résolution de l'article : ce que l'écran a explicitement choisi prime,
    # sinon la référence elle-même le désigne.
    if not champs.get("article_code1"):
        couple = ratt.couper_reference(reference)
        if couple:
            champs["article_code1"], champs["article_code2"] = couple

    maintenant = _now_paris_iso()
    qui = (user.get("nom") or user.get("email") or "").strip() or None

    with get_db() as conn:
        _appliquer_references(conn, champs, REFERENCES_FT)
        double = conn.execute(
            "SELECT id FROM fiches_techniques "
            "WHERE LOWER(TRIM(reference)) = LOWER(TRIM(?))",
            (reference,),
        ).fetchone()
        if double:
            raise HTTPException(
                status_code=409,
                detail="Une fiche technique existe déjà pour %s (#%d). "
                       "Modifiez-la plutôt que d'en créer une seconde."
                       % (reference, double["id"]),
            )

        colonnes = list(champs.keys()) + [
            "source", "valide", "cree_par", "cree_le", "date_import", "imported_by",
        ]
        valeurs = list(champs.values()) + [
            "mysifa", 0, qui, maintenant, maintenant, qui,
        ]
        cur = conn.execute(
            "INSERT INTO fiches_techniques (%s) VALUES (%s)"
            % (", ".join(colonnes), ", ".join("?" * len(colonnes))),
            valeurs,
        )
        fiche_id = cur.lastrowid
        marquer_champs_manuels(
            conn, "fiches_techniques", fiche_id, _valeurs_non_vides(champs),
        )
        conn.commit()

    log_action(
        user=user, action="CREATE", module="of",
        objet="Fiche technique %s" % reference,
        detail={"source": "mysifa",
                "article": ("%s/%s" % (champs.get("article_code1"),
                                       champs.get("article_code2"))
                            if champs.get("article_code1") else None)},
        request=request,
    )

    return {"created": True, "id": fiche_id, "reference": reference,
            "article_code1": champs.get("article_code1"),
            "article_code2": champs.get("article_code2")}


def _date_iso(valeur) -> Optional[str]:
    """« 08/06/2026 » → « 2026-06-08 ». Rend None sur tout le reste.

    Le planning stocke des dates ISO ; l'OF les porte au format français.
    Convertir ici évite qu'une date de livraison arrive au planning sous une
    forme qu'il trie comme du texte.
    """
    brut = str(valeur or "").strip()
    if not brut:
        return None
    for sep in ("/", "-", "."):
        morceaux = brut.split(sep)
        if len(morceaux) == 3 and len(morceaux[0]) <= 2:
            j, m, a = (x.strip() for x in morceaux)
            if j.isdigit() and m.isdigit() and a.isdigit():
                if len(a) == 2:
                    a = "20" + a
                return "%s-%02d-%02d" % (a, int(m), int(j))
    if len(brut) >= 10 and brut[4] == "-" and brut[7] == "-":
        return brut[:10]
    return None


def _format_lh(valeur) -> tuple:
    """« 85 x 51 mm » → (85.0, 51.0)."""
    brut = str(valeur or "").lower().replace("mm", "").strip()
    for sep in ("x", "×", "*"):
        if sep in brut:
            g, _, d = brut.partition(sep)
            try:
                return (float(g.strip().replace(",", ".")),
                        float(d.strip().replace(",", ".")))
            except ValueError:
                return (None, None)
    return (None, None)


@router.get("/api/of/{of_id}/scans")
def of_scans(of_id: int, request: Request):
    """Les scans de l'OF terminé, rattachés à cet OF."""
    _require_of_access(request)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT d.id, d.of_numero, d.ref_produit_norm, d.nb_pages, "
            "       (" + _SQL_DATE_SCAN + ") AS date_scan "
            "  FROM produit_documents d, of_imports o "
            " WHERE o.id = ? AND (" + _SQL_SCAN_DE_OF + ") "
            " ORDER BY d.id DESC",
            (of_id,),
        ).fetchall()
    return {"scans": [_scan_public(r) for r in rows]}


@router.get("/api/of/{of_id}/fiche")
def of_fiche(of_id: int, request: Request):
    """La fiche technique d'un OF existant, pour la fenêtre « Modifier l'OF ».

    Un OF ne stocke pas sa fiche : on la retrouve comme l'aperçu le fait
    (`of_depuis_fiche.completer_of` : référence, sinon dossier relié, sinon
    commande RVGI ; puis machine et laize). Lecture seule.
    """
    _require_of_access(request)
    from app.services.of_depuis_fiche import completer_of
    with get_db() as conn:
        row = conn.execute("SELECT * FROM of_imports WHERE id = ?", (of_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="OF introuvable.")
        fiche_id = completer_of(conn, dict(row)).get("_fiche_id")
        fiche = None
        if fiche_id:
            f = conn.execute(
                "SELECT id, reference, machine, format, outil1_nb_front AS nb_fronts "
                "FROM fiches_techniques WHERE id = ?",
                (fiche_id,),
            ).fetchone()
            fiche = dict(f) if f else None
    return {"fiche": fiche}


@router.get("/api/of/{of_id}/dossier-prefill")
def of_dossier_prefill(of_id: int, request: Request):
    """Ce qu'il faut pour ouvrir la modale « nouveau dossier » déjà remplie.

    Le bouton « Créer directement un dossier de prod » n'écrit rien : il ouvre
    la modale du planning avec ces valeurs. C'est un choix, pas une limitation
    — la machine, la place dans la file et la durée sont des arbitrages de
    planification que l'OF ne porte pas, et un dossier posé en silence au
    mauvais endroit coûte plus cher que deux clics.

    La référence du dossier suit la même règle que partout : elle se propose
    depuis les commandes rattachées, et devient « Reliquat … » si l'une de ces
    lignes a déjà porté une production.
    """
    _require_of_access(request)
    with get_db() as conn:
        of = conn.execute("SELECT * FROM of_imports WHERE id=?", (of_id,)).fetchone()
        if not of:
            raise HTTPException(status_code=404, detail="OF introuvable.")
        of = dict(of)

        lignes = [l for l in ratt.lister(conn, "of", of_id) if l["piece"] == "commande"]
        reference = ""
        if lignes:
            reference = ratt.proposer_reference(
                lignes, reliquat=ratt.deja_couvertes(conn, lignes, "commande"),
            )
        reference = reference or (of.get("of_numero") or "")

        fiche = None
        ref_produit = str(of.get("reference") or "").split(" - ")[0].strip()
        if ref_produit:
            fiche = conn.execute(
                "SELECT * FROM fiches_techniques "
                "WHERE LOWER(TRIM(reference)) = LOWER(TRIM(?)) "
                "   OR LOWER(TRIM(reference)) LIKE LOWER(TRIM(?) || ' - %') "
                "ORDER BY id LIMIT 1",
                (of.get("reference") or "", ref_produit),
            ).fetchone()
            fiche = dict(fiche) if fiche else None

        # Machine reconnue malgré la casse et les accents : « COHESIO 1 »
        # d'Access est « Cohésio 1 » au planning (26/11/2026 : 229 OF sur
        # 1 153 seulement reconnus par égalité stricte).
        from app.services.fiche_choix import cle_machine
        machine_id = None
        nom_machine = (of.get("machine") or "").strip()
        if nom_machine:
            cle = cle_machine(nom_machine)
            for m in conn.execute("SELECT id, nom FROM machines ORDER BY COALESCE(actif,1) DESC, id"):
                if cle and cle_machine(m["nom"]) == cle:
                    machine_id = m["id"]
                    break

        # Ce que l'OF a déjà au planning, avant de proposer d'y créer un
        # dossier (26/11/2026 : le bouton créait un doublon quand l'OF avait
        # déjà son dossier à produire, puis le serveur refusait le lien).
        from app.routers import of_planning as _op
        existant = conn.execute(
            "SELECT pe.id, pe.reference, pe.statut, pe.machine_id, m.nom AS machine "
            "FROM planning_entries pe LEFT JOIN machines m ON m.id = pe.machine_id "
            "WHERE pe.statut IN ('attente','en_cours') AND (pe.of_import_id = ? OR pe.id IN "
            "(SELECT planning_entry_id FROM planning_of_links WHERE of_import_id = ?)) "
            "ORDER BY pe.id DESC LIMIT 1", (of_id, of_id)).fetchone()
        etat = (_op.etat_des_of(conn, [of_id]) or {}).get(of_id) or {}
        correspondants = []
        produit_of = None
        if not existant and etat.get("etat") != "produit":
            for d in _op.candidats(conn, None, of.get("of_numero"),
                                   [{"numero": l["numero"], "ligne": l["ligne"]} for l in lignes])[:5]:
                if d.get("of_import_id"):
                    continue          # déjà relié à un autre OF : pas ce dossier-là
                correspondants.append({"id": d["id"], "reference": d.get("reference"),
                                       "machine_id": d.get("machine_id"), "machine": d.get("machine_nom"),
                                       "statut": d.get("statut"), "raison": d.get("_raison"),
                                       "ref_produit": d.get("ref_produit")})
            # Le produit de l'OF (lu dans la ligne RVGI pour un OF du pont
            # Access) départage les dossiers d'une même commande : le bon en
            # tête, les autres marqués (28/11/2026).
            produit_of = _op.produit_de_l_of(conn, of)
            if produit_of:
                for c in correspondants:
                    rp = str(c.get("ref_produit") or "").split(" - ")[0].strip()
                    c["meme_produit"] = (rp.lower() == produit_of.lower()) if rp else None
                correspondants.sort(key=lambda c: {True: 0, None: 1, False: 2}[c.get("meme_produit")])

    largeur, hauteur = _format_lh(of.get("format"))
    client = next((l["vu_client"] for l in lignes if l.get("vu_client")), None)
    if not client and fiche:
        client = fiche.get("client")

    # Étiquettes par carton : le produit de deux valeurs de la fiche. On ne la
    # propose que si les DEUX sont là — un carton « de 1 000 » déduit d'une
    # moitié de fiche serait pris pour un chiffre vérifié.
    etiq_carton = None
    if fiche and fiche.get("nb_etiq_bobin") and fiche.get("nb_bobines_carton"):
        try:
            etiq_carton = int(fiche["nb_etiq_bobin"]) * int(fiche["nb_bobines_carton"])
        except (TypeError, ValueError):
            etiq_carton = None

    return {
        "of_id": of_id,
        "dossier_existant": (dict(existant) if existant else None),
        "bloque": (etat.get("note") if etat.get("etat") == "produit" else None),
        "correspondants": correspondants,
        "produit_of": (produit_of if not existant and etat.get("etat") != "produit" else None),
        "machine_id": machine_id,
        "machine": nom_machine or None,
        "fiche_id": (fiche.get("id") if fiche else None),
        "dossier": {
            "reference": reference,
            "numero_of": of.get("of_numero"),
            "ref_produit": ref_produit or None,
            "client": client or "",
            "description": (fiche.get("designation") if fiche else None) or "",
            "format_l": largeur,
            "format_h": hauteur,
            "laize": of.get("laize"),
            "date_livraison": _date_iso(of.get("delai_client")),
            "commentaire": of.get("particularites") or "",
            "etiquettes_par_carton": etiq_carton,
            "a_placer": 1,
        },
        # Les mêmes lignes seront rattachées au dossier créé : c'est ce qui
        # fait tenir la chaîne commande → OF → dossier sans ressaisie.
        "commandes": [
            {"numero": l["numero"], "ligne": l["ligne"], "qte": l["qte"],
             "vu_qte": l["vu_qte"], "vu_article": l["vu_article"],
             "vu_client": l["vu_client"],
             "confirme": (l["etat"] == "confirme")}
            for l in lignes
        ],
    }


@router.get("/api/of/{of_id}")
def get_of_import(of_id: int, request: Request):
    """La ligne COMPLÈTE d'un OF, pour ouvrir la modale de modification.

    Pourquoi cette route existe. `/api/of/list` ne renvoie que la vingtaine de
    colonnes du tableau — la modale, elle, poste les quarante-deux champs de
    l'OF. Ouverte sur une ligne de liste, elle affichait donc vides les vingt
    autres (laize, glassine, réf. adhésif, outillage, tolérance…), et
    « Enregistrer » les écrivait à NULL : `autoriser_effacement=True` traite un
    champ vidé comme une décision humaine, ce qu'il est — quand le champ a
    réellement été montré à un humain.

    La modale charge donc l'OF entier avant de s'ouvrir. Ne pas la faire
    revenir sur la ligne de liste.
    """
    _require_of_access(request)
    with get_db() as conn:
        # Scan sans numéro arrivé avant son OF : relié dès qu'on regarde (12/12/2026).
        try:
            from app.services.of_scan_lecture import rattraper_par_nom
            rattraper_par_nom(conn)
        except Exception:
            pass
        row = conn.execute("SELECT * FROM of_imports WHERE id=?", (of_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="OF introuvable.")
        of = _row_dict(row)
        of["commandes"] = [
            l for l in ratt.lister(conn, "of", of_id) if l["piece"] == "commande"
        ]
        of["production_terminee"] = production_terminee(conn, of_id)
        of["retour_attendu"] = retour_attendu(conn, of_id)
        if of["production_terminee"]:
            # Proposition depuis les saisies de production (11/12/2026) :
            # l'écran la montre, l'ADV la reprend d'un clic. Rien n'est écrit.
            try:
                from app.services.of_retour_propose import consommations_proposees
                of["retour_propose"] = consommations_proposees(conn, of_id)
            except Exception:
                of["retour_propose"] = None
        # Scan de l'OF papier (11/12/2026) : sa lecture gardée, sans appel au
        # modèle ici. L'écran la demande par POST /lire-scan — d'office quand
        # le retour est attendu, à la demande sinon (OF archivé, dossiers
        # repris). Un scan existe : la production a eu lieu.
        try:
            from app.services.of_scan_lecture import scan_de_of, lecture_gardee
            scan = scan_de_of(conn, of_id)
            of["scan_id"] = scan["id"] if scan else None
            if scan:
                np_ = conn.execute("SELECT nb_pages FROM produit_documents WHERE id = ?",
                                   (scan["id"],)).fetchone()
                of["scan_pages"] = int((np_ and np_["nb_pages"]) or 1)
            lue = lecture_gardee(conn, scan["id"]) if scan else None
            # Une lecture en échec ne se montre pas : elle se refait (d'office
            # en retour attendu, sinon « Lire le scan »).
            of["retour_scan"] = lue if lue and not lue.get("erreur") else None
        except Exception:
            of["scan_id"], of["retour_scan"] = None, None
        # L'OF imprimé que l'atelier a eu en main contre celui de MySifa
        # (12/12/2026) : une version réimprimée sans réimport se voit ici.
        if of.get("retour_scan"):
            try:
                from app.services.of_scan_lecture import ecarts_imprime
                of["scan_imprime"] = ecarts_imprime(of, of["retour_scan"].get("imprime"))
            except Exception:
                of["scan_imprime"] = None
        # Saisies passées sous le dossier d'une autre ligne de la commande
        # (12/12/2026) : le scan de chaque OF départage.
        if of.get("retour_scan"):
            try:
                from app.services.of_retour_propose import saisies_croisees
                of["saisies_croisees"] = saisies_croisees(conn, of_id, of.get("retour_propose"))
            except Exception:
                of["saisies_croisees"] = []
    return of


@router.post("/api/of/{of_id}/lire-scan")
def lire_scan_of(of_id: int, request: Request, forcer: bool = False):
    """Lit les cases vertes manuscrites du scan de l'OF (une fois par scan,
    gardée ensuite). Rien n'est écrit sur l'OF : c'est une proposition."""
    _require_of_access(request)
    from app.services.of_scan_lecture import lire_scan
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM of_imports WHERE id=?", (of_id,)).fetchone():
            raise HTTPException(status_code=404, detail="OF introuvable.")
        return lire_scan(conn, of_id, forcer=forcer)
