"""
Pont API — Access → MySifa
Authentification : header X-Api-Key
Scope requis : of:read (lecture) / of:write (écriture)

Endpoints :
  GET  /api/bridge/health      → ping sans auth
  GET  /api/bridge/of          → liste les OF importés (of:read)
  POST /api/bridge/of          → pousse un OF depuis Access (of:write)
  GET  /api/bridge/fiches      → liste les fiches techniques importées (of:read)
  POST /api/bridge/access-table → copie d'une autre table Access (of:write)
  POST /api/bridge/passage     → compte rendu d'un passage (of:write, scan:write pour les scans)
"""
import hashlib
import os
import re
import shutil
import tempfile
import zipfile
from datetime import datetime
from typing import List, Optional, Union

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from config import BASE_DIR, ERP_MIRROR_DB
from app.core.database import get_db
from app.services import access_brut
from app.services.documents_verite import appliquer_maj
from app.services.fiche_pdf import generate_fiche_pdf

router = APIRouter(prefix="/api/bridge", tags=["bridge"])

# Numéro racine d'un OF SIFA. Sert UNIQUEMENT de pré-filtre SQL pour ramener
# les quelques lignes candidates ; la comparaison finale est faite sur le
# numéro complet (cf. _of_numero_key) car « 9932056 » et « Reliquat 9932056 »
# sont deux OF bien distincts qui doivent pouvoir coexister.
_OF_RACINE_RE = re.compile(r"\b(99\d{5})\b")


def _of_racine(num: Optional[str]) -> Optional[str]:
    m = _OF_RACINE_RE.search(str(num or ""))
    return m.group(1) if m else None


def _of_numero_key(num: Optional[str]) -> str:
    """Clé de comparaison d'un numéro d'OF : casse et espaces neutralisés.

    « Reliquat 9932056 », « reliquat  9932056 » et « RELIQUAT 9932056 » sont le
    même OF ; « 9932056 » en est un autre.
    """
    return re.sub(r"\s+", " ", str(num or "").strip()).lower()


# ── Auth ──────────────────────────────────────────────────────────────

def _require_scope(raw_key: Optional[str], required_scope: str) -> None:
    if not raw_key:
        raise HTTPException(status_code=401, detail="Clé API manquante (header X-Api-Key).")
    h = hashlib.sha256(raw_key.encode()).hexdigest()
    with get_db() as conn:
        row = conn.execute(
            "SELECT id, scopes, is_active FROM api_keys WHERE key_hash=? LIMIT 1", (h,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Clé API invalide.")
        if not row["is_active"]:
            raise HTTPException(status_code=403, detail="Clé API révoquée.")
        scopes = [s.strip() for s in (row["scopes"] or "").split(",")]
        if required_scope not in scopes:
            raise HTTPException(
                status_code=403,
                detail=f"Scope '{required_scope}' non autorisé pour cette clé."
            )
        try:
            conn.execute(
                "UPDATE api_keys SET last_used_at=? WHERE id=?",
                (datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), row["id"])
            )
            conn.commit()
        except Exception:
            pass


# ── Modèle ────────────────────────────────────────────────────────────

class OFPushIn(BaseModel):
    # Champs Access → of_imports
    numero_of: str                          # t_of.numero_of  → of_imports.of_numero
    date_creation: Optional[str] = None     # t_of.date_creation
    format: Optional[str] = None            # t_of.format
    qte_etiquettes: Optional[float] = None  # t_of.theorique_quantite
    qte_bobines: Optional[float] = None     # t_of.theorique_quantite_bobines
    # Champs optionnels supplémentaires (extensible)
    reference: Optional[str] = None
    machine: Optional[str] = None
    laize: Optional[float] = None           # fiches.matlaizestandard (PAS matlaize)
    matiere: Optional[str] = None
    delai_client: Optional[str] = None
    # ── Métrage et adhésif ────────────────────────────────────────────
    # Le métrage est STOCKÉ dans Access (t_of.theorique_metrage_necessaire),
    # il n'a pas à être recalculé. Vérifié sur OF 9931861 : 7124,0398 en base
    # pour 7124 imprimé, et 660000/1000 × 10,794 redonne la même valeur.
    #
    # La quantité d'adhésif est en revanche calculée, d'après la vue Access
    # [adhesif_necessaire_sans_date_prev] :
    #     Adhesif.grammage × theorique_metrage_necessaire × matlaizestandard / 1e6
    # Jointures : t_of.format = fiches.reference, puis fiches.matadhesif
    # = Adhesif.type. Vérifié : 19 × 7124,04 × 470 / 1e6 = 63,618 kg pour
    # 63,6 imprimé.
    #
    # ATTENTION : la laize est matlaizestandard, PAS matlaize. Sur l'OF 9931861
    # matlaize vaut 453 et donnerait 61,3 kg — faux. Le libellé « Laize
    # optionnelle » de t_of.choix_laize_matiere est un intitulé de formulaire,
    # pas le choix d'une laize alternative.
    metrage: Optional[float] = None         # t_of.theorique_metrage_necessaire
    qte_au_mille: Optional[float] = None    # fiches.matquantite (si type « au mille »)
    glassine: Optional[str] = None          # fiches.matglassine
    adhesif_label: Optional[str] = None     # fiches.matadhesif, ex. « Permanent 2028Y - 19 »
    ref_adhesif: Optional[str] = None       # Adhesif.reference,  ex. « 2028Y »
    qte_adhesif_g: Optional[float] = None   # Adhesif.grammage, en g/m²
    qte_adhesif_kg: Optional[float] = None  # calculé côté script Access
    nb_mandrins: Optional[int] = None       # t_of.theorique_mandrins
    nb_cartons: Optional[int] = None        # t_of.theorique_cartons
    nb_tubes: Optional[int] = None          # t_of.theorique_tubes
    # Si l'OF existe déjà : compléter ses colonnes NULL au lieu de ne rien
    # faire. Ne remplace JAMAIS une valeur existante — un OF importé par PDF
    # garde les siennes. Sert à rattraper les OF poussés avant l'ajout du
    # métrage, sans avoir à les supprimer pour les réimporter.
    enrich_if_exists: bool = False
    # Va plus loin que enrich_if_exists : met a jour les champs Access dont la
    # valeur a CHANGE cote Access. Strictement limite aux OF qui n'ont ni PDF
    # rattache ni passage humain (imported_by = 'access_bridge') : des qu'un
    # PDF ou une correction manuelle existe, ils font autorite et rien n'est
    # touche. Sans ce flag, une quantite corrigee dans Access n'arrivait jamais.
    refresh_access_fields: bool = False
    # Retour de prod (09/12/2026) : ce que l'ADV recopie sur l'OF à la fin du
    # dossier, dans Access (`t_of.consommation_…`, `t_of.terminé`). En texte,
    # comme dans Access. Absents d'un script plus ancien : rien ne change.
    termine: Optional[bool] = None
    consommation_quantite: Optional[str] = None
    consommation_quantite_bobines: Optional[str] = None
    consommation_metrage_necessaire: Optional[str] = None
    consommation_cartons: Optional[str] = None
    consommation_autre_carton: Optional[str] = None
    consommation_mandrins: Optional[str] = None
    consommation_tubes: Optional[str] = None
    # La ligne entière de t_of (22/12/2026) : gardée dans access_brut.
    brut: Optional[dict] = None


_CONSOMMATIONS = (
    "consommation_quantite", "consommation_quantite_bobines",
    "consommation_metrage_necessaire", "consommation_cartons",
    "consommation_autre_carton", "consommation_mandrins", "consommation_tubes",
)


def _retour_access(conn, of_id: int, body: "OFPushIn") -> dict:
    """Reporte le retour de prod saisi dans Access : consommations non vides et
    case « Terminé ». Passe par appliquer_maj : une valeur saisie dans MySifa
    est protégée, et le désaccord journalisé.

    « Terminé » : Access coché coche l'OF (qui : « Access »). Access décoché
    ne décoche que ce qu'Access avait coché — un OF coché dans MySifa avant
    Access n'est pas un conflit, c'est l'ADV qui a pris de l'avance.
    """
    vals = {}
    for col in _CONSOMMATIONS:
        v = getattr(body, col, None)
        if v is not None and str(v).strip():
            vals[col] = str(v).strip()
    if body.termine is not None:
        row = conn.execute("SELECT termine, termine_par FROM of_imports WHERE id = ?",
                           (of_id,)).fetchone()
        actuel = int(row["termine"] or 0) if row else 0
        if body.termine and not actuel:
            vals.update(termine=1, termine_par="Access",
                        termine_le=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
        elif not body.termine and actuel and row and row["termine_par"] == "Access":
            vals["termine"] = 0
    if not vals:
        return {"ecrits": [], "conflits": []}
    return appliquer_maj(conn, "of_imports", of_id, vals,
                         origine="access_bridge", proteger_manuels=True)


def _of_brut(conn, of_id: int, body: "OFPushIn") -> dict:
    """Garde la ligne entière de t_of et complète les cases VIDES de l'OF."""
    vide = {"remplis": [], "corriges": []}
    if not body.brut:
        return vide
    access_brut.garder(conn, "of", body.numero_of, body.brut)
    vals = access_brut.traduire(body.brut, access_brut.OF)
    if not vals:
        return vide
    return appliquer_maj(conn, "of_imports", of_id, vals, origine="access_bridge",
                         proteger_manuels=True,
                         seulement_vides=not body.refresh_access_fields)


# Colonnes que enrich_if_exists a le droit de compléter quand elles sont NULL.
# of_numero, pdf_filename, date_import et statut en sont volontairement exclus.
_ENRICHISSABLES = (
    "date_creation", "delai_client", "reference", "machine", "laize", "format",
    "matiere", "glassine", "ref_adhesif", "qte_adhesif_g", "qte_adhesif_kg",
    "adhesif_label", "qte_au_mille", "qte_etiquettes", "qte_bobines", "metrage",
    "nb_cartons", "nb_mandrins", "nb_tubes",
)


# `_of_purement_access` et `_valeur_differente` vivaient ici. La protection
# est désormais portée par of_imports.champs_manuels, champ par champ, dans
# app/services/documents_verite.py : un PDF ne gèle plus l'OF entier, il gèle
# les colonnes qu'il a effectivement remplies. Une quantité corrigée dans
# Access peut donc enfin compléter un OF qui porte un PDF, sans toucher à ce
# que le PDF disait.


# ── Endpoints ────────────────────────────────────────────────────────

@router.get("/health")
def bridge_health():
    # `features` permet a un script d'import de verifier, AVANT d'ecrire, que
    # l'instance visee connait bien les options qu'il envoie. Sans ce garde-fou
    # un flag inconnu serait silencieusement ignore par Pydantic et le script
    # croirait completer des champs vides alors qu'il ecrase tout.
    return {
        "status": "ok",
        "service": "mysifa-bridge",
        "features": ["of.enrich_if_exists", "of.refresh_access_fields",
                     "fiche.enrich_if_exists",
                     # Depuis le 7 août 2026 : les colonnes saisies par un
                     # humain sont protégées champ par champ, et toute écriture
                     # sur un champ de calcul périme la validation du document.
                     "documents.champs_manuels", "documents.validation_perimable",
                     # 09/12/2026 : case « Terminé » et consommations d'Access.
                     "of.retour_de_prod",
                     # 22/12/2026 : lignes entières d'Access et autres tables.
                     "of.brut", "fiche.brut", "access.tables"],
    }


@router.get("/of")
def list_of_imports(x_api_key: Optional[str] = Header(default=None)):
    """Liste les OFs importés, du plus récent au plus ancien."""
    _require_scope(x_api_key, "of:read")
    with get_db() as conn:
        rows = conn.execute(
            """SELECT id, of_numero, date_creation, format,
                      qte_etiquettes, qte_bobines, statut, date_import
               FROM of_imports
               ORDER BY date_import DESC
               LIMIT 500"""
        ).fetchall()
    return {"of": [dict(r) for r in rows]}


@router.get("/fiches")
def list_fiches_bridge(x_api_key: Optional[str] = Header(default=None)):
    """Liste les références de fiches techniques déjà importées."""
    _require_scope(x_api_key, "of:read")
    with get_db() as conn:
        rows = conn.execute(
            """SELECT id, reference, designation, client, source, date_import
               FROM fiches_techniques
               ORDER BY date_import DESC
               LIMIT 500"""
        ).fetchall()
    return {"fiches": [dict(r) for r in rows]}


@router.post("/of")
def push_of(
    body: OFPushIn,
    x_api_key: Optional[str] = Header(default=None),
):
    """
    Pousse un OF depuis Access vers of_imports.

    Idempotent : si un OF portant exactement le même numéro (casse et espaces
    normalisés) existe déjà dans of_imports, retourne
    {"inserted": false, "reason": "already_exists"} sans rien modifier.

    « 9932056 » et « Reliquat 9932056 » sont deux OF distincts : chacun peut
    être créé indépendamment de l'autre.
    """
    _require_scope(x_api_key, "of:write")

    numero = body.numero_of.strip()
    if not numero:
        raise HTTPException(status_code=400, detail="numero_of est obligatoire.")

    racine = _of_racine(numero)
    key = _of_numero_key(numero)

    with get_db() as conn:
        # Dédoublonnage — ne jamais écraser ni doubler un OF existant.
        #
        # Le match porte sur le numéro COMPLET, à la casse et aux espaces près.
        # On ne compare surtout pas sur le numéro racine : « 9932056 » doit
        # pouvoir être créé même si « Reliquat 9932056 » existe déjà (et
        # inversement) — ce sont deux OF différents, avec leurs quantités et
        # leur aperçu propres.
        #
        # L'ancien TRIM(of_numero)=? était sensible à la casse et aux espaces
        # multiples, d'où des doublons qui passaient au travers. Le pré-filtre
        # SQL sur la racine limite la lecture à quelques lignes ; le tri final
        # est fait en Python (SQLite ne sait pas normaliser les espaces).
        if racine:
            rows = conn.execute(
                """SELECT id, of_numero, pdf_filename, date_import FROM of_imports
                   WHERE of_numero LIKE ?
                      OR LOWER(TRIM(of_numero)) = LOWER(TRIM(?))""",
                ("%" + racine + "%", numero),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT id, of_numero, pdf_filename, date_import FROM of_imports
                   WHERE LOWER(TRIM(of_numero)) = LOWER(TRIM(?))""",
                (numero,),
            ).fetchall()

        matches = [r for r in rows if _of_numero_key(r["of_numero"]) == key]
        # Tri stable : import le plus récent d'abord, puis les OF disposant
        # d'un vrai PDF (aperçu réel) remontent devant ceux générés sur template.
        matches.sort(key=lambda r: str(r["date_import"] or ""), reverse=True)
        matches.sort(key=lambda r: 0 if (r["pdf_filename"] or "").strip() else 1)
        existing = matches[0] if matches else None

        if existing:
            maj = {"remplis": [], "corriges": [], "conflits": [],
                   "invalide": False, "motif": None}
            if body.enrich_if_exists or body.refresh_access_fields:
                dispo = {col: getattr(body, col, None) for col in _ENRICHISSABLES}
                # `enrich_if_exists` seul ne comble que les trous.
                # `refresh_access_fields` autorise en plus la réécriture d'une
                # valeur qui a changé côté Access — jamais sur un champ qu'un
                # humain a saisi, le service s'en charge et journalise le refus.
                maj = appliquer_maj(
                    conn, "of_imports", existing["id"], dispo,
                    origine="access_bridge",
                    proteger_manuels=True,
                    seulement_vides=(body.enrich_if_exists
                                     and not body.refresh_access_fields),
                )
                conn.commit()
            maj_brut = _of_brut(conn, existing["id"], body)
            conn.commit()
            # Le retour de prod ne remplace rien de ce qu'Access avait déjà
            # envoyé : il arrive après, à la fin du dossier.
            retour = _retour_access(conn, existing["id"], body)
            conn.commit()

            enrichis = maj["remplis"] + maj_brut["remplis"]
            rafraichis = maj["corriges"] + maj_brut["corriges"]
            # `reason`, `enriched_fields` et `refreshed_fields` sont lus tels
            # quels par scripts/access_sync_of.py : on ne touche ni aux noms ni
            # au sens. `conflit_saisie_manuelle` est un cas nouveau — Access
            # apporte une valeur différente sur un champ que MySifa protège.
            if rafraichis or retour.get("ecrits"):
                reason = "refreshed"
            elif enrichis:
                reason = "enriched"
            elif maj["conflits"]:
                reason = "conflit_saisie_manuelle"
            else:
                reason = "already_exists"
            return {
                "inserted": False,
                "reason": reason,
                "id": existing["id"],
                "of_numero": numero,
                "matched_of_numero": existing["of_numero"],
                "has_pdf": bool(existing["pdf_filename"]),
                "enriched_fields": enrichis,
                "refreshed_fields": rafraichis,
                "retour_fields": list(retour.get("ecrits") or []),
                "conflits": maj["conflits"] + list(retour.get("conflits") or []),
                "validation_retiree": maj["invalide"],
                "motif_validation": maj["motif"],
            }

        now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        cur = conn.execute(
            """INSERT INTO of_imports
               (of_numero, date_creation, format, qte_etiquettes, qte_bobines,
                reference, machine, laize, matiere, delai_client,
                metrage, qte_au_mille, glassine, adhesif_label,
                ref_adhesif, qte_adhesif_g, qte_adhesif_kg,
                nb_mandrins, nb_cartons, nb_tubes,
                date_import, imported_by, statut, source)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'access')""",
            (
                numero,
                body.date_creation,
                body.format,
                body.qte_etiquettes,
                body.qte_bobines,
                body.reference,
                body.machine,
                body.laize,
                body.matiere,
                body.delai_client,
                body.metrage,
                body.qte_au_mille,
                body.glassine,
                body.adhesif_label,
                body.ref_adhesif,
                body.qte_adhesif_g,
                body.qte_adhesif_kg,
                body.nb_mandrins,
                body.nb_cartons,
                body.nb_tubes,
                now,
                "access_bridge",
                "en_attente",
            )
        )
        conn.commit()
        new_id = cur.lastrowid
        try:
            _of_brut(conn, new_id, body)
            _retour_access(conn, new_id, body)
            conn.commit()
        except Exception:
            pass

    # Auto-link : relier les dossiers planning dont le numero_of correspond.
    #
    # Garde-fou : on ne repointe JAMAIS un dossier déjà relié à un OF disposant
    # d'un PDF. L'OF poussé par Access n'a pas de pdf_filename — son aperçu est
    # un rendu sur template vierge — et il écrasait sinon l'aperçu réel importé
    # à la main par la production.
    #
    # Le lien passe par `_promote_of_link` et plus par un UPDATE direct de
    # `planning_entries.of_import_id` : le panneau OF du dossier lit
    # `planning_of_links`, pas la colonne. L'UPDATE direct laissait les deux
    # diverger — 102 dossiers au 17/09/2026, dont 9931675+996 dont le slot
    # pointait l'OF « 9931675+996 » pendant que l'œil ouvrait l'OF « 9931675 ».
    with get_db() as conn2:
        cibles = conn2.execute(
            """SELECT pe.id FROM planning_entries pe
               WHERE LOWER(TRIM(pe.numero_of)) = LOWER(TRIM(?))
                 AND (pe.of_import_id IS NULL OR pe.of_import_id != ?)
                 AND NOT EXISTS (
                       SELECT 1 FROM of_imports o
                       WHERE o.id = pe.of_import_id
                         AND TRIM(COALESCE(o.pdf_filename,'')) != ''
                 )
                 AND NOT EXISTS (
                       SELECT 1 FROM planning_of_links pl
                       JOIN of_imports o2 ON o2.id = pl.of_import_id
                       WHERE pl.planning_entry_id = pe.id
                         AND TRIM(COALESCE(o2.pdf_filename,'')) != ''
                 )""",
            (numero, new_id),
        ).fetchall()
        if cibles:
            from app.routers.of_import import _promote_of_link
            for r in cibles:
                _promote_of_link(conn2, int(r["id"]), new_id, "access_bridge")
        conn2.commit()

    # Le push Access peut faire sortir des dossiers de la liste « sans OF ».
    # Import local : of_import n'a pas à connaître le pont, et l'inverse
    # créerait un cycle. Best-effort — un badge en retard ne justifie pas de
    # faire échouer un import.
    try:
        from app.routers.of_import import _invalidate_pending_count_cache
        _invalidate_pending_count_cache()
    except Exception:
        pass

    return {
        "inserted": True,
        "id": new_id,
        "of_numero": numero,
    }


# ── Compte rendu de passage ──────────────────────────────────────────
#
# Le pont des fiches n'appelle MySifa que pour une fiche modifiée : sans ce
# compte rendu, un passage sans changement ne laissait aucune trace (19/11/2026).

# Chaque pont rend compte avec la clé qu'il utilise déjà : celle des scans
# porte `scan:write`, pas `of:write`.
PONTS = {"fiches": "of:write", "of": "of:write", "scans": "scan:write"}


class PassageIn(BaseModel):
    pont:       str
    debut:      Optional[str] = None
    fin:        Optional[str] = None
    lues:       Optional[int] = None
    envoyees:   Optional[int] = None
    creees:     Optional[int] = None
    maj:        Optional[int] = None
    identiques: Optional[int] = None
    conflits:   Optional[int] = None
    erreurs:    Optional[int] = None
    poste:      Optional[str] = None


@router.post("/passage")
def enregistrer_passage(body: PassageIn, x_api_key: Optional[str] = Header(default=None)):
    """Un passage du pont a eu lieu, avec ou sans fiche à envoyer."""
    if body.pont not in PONTS:
        raise HTTPException(status_code=400, detail="Pont inconnu : " + ", ".join(PONTS) + ".")
    _require_scope(x_api_key, PONTS[body.pont])
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    court = lambda v: (str(v)[:40] if v else None)
    with get_db() as conn:
        conn.execute(
            """INSERT INTO ponts_passages (pont, recu_le, debut, fin, lues, envoyees, creees,
                   maj, identiques, conflits, erreurs, poste)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (body.pont, now, court(body.debut), court(body.fin), body.lues, body.envoyees,
             body.creees, body.maj, body.identiques, body.conflits, body.erreurs,
             court(body.poste)),
        )
        conn.commit()
    return {"ok": True, "recu_le": now}


class AccessTableIn(BaseModel):
    table:   str
    passage: str                 # identifiant du passage, commun à tous les lots
    rang:    int = 0             # rang de la première ligne du lot
    lignes:  List[dict]
    fin:     bool = False        # dernier lot de la table


_TABLE_ACCESS_RE = re.compile(r"^(?!MSys|USys|~)[^\x00-\x1f]{1,80}$", re.IGNORECASE)


@router.post("/access-table")
def push_access_table(body: AccessTableIn, x_api_key: Optional[str] = Header(default=None)):
    """Copie d'une table Access autre que les fiches et les OF (outils,
    adhésifs…), par lots de 500 lignes au plus. Scope requis : of:write"""
    _require_scope(x_api_key, "of:write")
    table = body.table.strip()
    if not _TABLE_ACCESS_RE.match(table) or access_brut._SECRET.search(table):
        raise HTTPException(status_code=400, detail="Table Access refusée.")
    if len(body.lignes) > 500 or body.rang < 0:
        raise HTTPException(status_code=400, detail="500 lignes au plus par envoi.")
    with get_db() as conn:
        n = access_brut.table_debut_fin(conn, "table:" + table, body.lignes, body.rang,
                                        body.passage[:40], body.fin)
        conn.commit()
    return {"ok": True, "table": table, "lignes": n}


class FicheTechniqueIn(BaseModel):
    # Identification
    reference:              str
    designation:            Optional[str]   = None
    client:                 Optional[str]   = None
    date_modif:             Optional[str]   = None
    # Format / étiquette
    format:                 Optional[str]   = None
    eti_laize:              Optional[float] = None
    eti_longueur:           Optional[float] = None
    eti_rayons:             Optional[float] = None
    eti_perforations:       Optional[str]   = None
    # Module
    mod_laize:              Optional[float] = None
    mod_longueur:           Optional[float] = None
    mod_nb_front:           Optional[int]   = None
    # Échenillage
    lateral_ext:            Optional[float] = None
    horizontal:             Optional[float] = None
    lateral_int:            Optional[float] = None
    # Outil 1
    outil1_forme:           Optional[str]   = None
    outil1_numero_sifa:     Optional[str]   = None
    outil1_laize:           Optional[float] = None
    machine:                Optional[str]   = None
    outil1_epaisseur:       Optional[float] = None
    outil1_nb_dents:        Optional[int]   = None
    outil1_nb_front:        Optional[int]   = None
    outil1_nb_avance:       Optional[int]   = None
    outil1_magnetique:      Optional[str]   = None
    # Outil 2
    outil2_forme:           Optional[str]   = None
    outil2_numero_sifa:     Optional[str]   = None
    outil2_epaisseur:       Optional[float] = None
    outil2_nb_dents:        Optional[int]   = None
    outil2_nb_front:        Optional[int]   = None
    outil2_nb_avance:       Optional[int]   = None
    outil2_magnetique:      Optional[str]   = None
    # Outil 3
    outil3_forme:           Optional[str]   = None
    outil3_numero_sifa:     Optional[str]   = None
    outil3_epaisseur:       Optional[float] = None
    outil3_nb_dents:        Optional[int]   = None
    outil3_nb_front:        Optional[int]   = None
    outil3_nb_avance:       Optional[int]   = None
    outil3_magnetique:      Optional[str]   = None
    # Matière
    support:                Optional[str]   = None
    matiere:                Optional[str]   = None   # alias support (compatibilité)
    glassine:               Optional[str]   = None
    laize_optimale:         Optional[float] = None
    laize_optionnelle:      Optional[float] = None
    epaisseur:              Optional[float] = None
    adhesif:                Optional[str]   = None
    qte_au_mille:           Optional[float] = None
    # Impression
    nb_couleurs:            Optional[int]   = None
    recto:                  Optional[int]   = None
    verso:                  Optional[int]   = None
    tete1_pantone:          Optional[str]   = None
    tete1_couleur:          Optional[str]   = None
    tete1_anilox:           Optional[str]   = None
    tete1_composition:      Optional[str]   = None
    tete2_pantone:          Optional[str]   = None
    tete2_couleur:          Optional[str]   = None
    tete2_anilox:           Optional[str]   = None
    tete2_composition:      Optional[str]   = None
    tete3_pantone:          Optional[str]   = None
    tete3_couleur:          Optional[str]   = None
    tete3_anilox:           Optional[str]   = None
    tete3_composition:      Optional[str]   = None
    remarque:               Optional[str]   = None
    # Conditionnement
    mandrin_dia:            Optional[str]   = None
    mandrin_longueur:       Optional[float] = None
    enroulement:            Optional[str]   = None
    nb_etiq_bobin:          Optional[int]   = None
    # Access y écrit aussi « Maxi 200 mm » : le texte est gardé tel quel.
    dia_ext:                Union[float, str, None] = None
    poids:                  Union[float, str, None] = None
    conditionnement:        Optional[str]   = None
    cales_sachets:          Optional[str]   = None
    cartons:                Optional[str]   = None
    nb_au_sol:              Optional[int]   = None
    nb_etage:               Optional[int]   = None
    nb_bobines_carton:      Optional[int]   = None
    # Palettisation
    palette_type:               Optional[str]   = None
    palette_nb_cartons_sol:     Optional[int]   = None
    palette_nb_cartons_hauteur: Optional[int]   = None
    palette_hauteur_max:        Optional[float] = None
    particularite:              Optional[str]   = None
    notes:                      Optional[str]   = None
    # Si la reference existe deja : ne completer que les colonnes vides au lieu
    # d'ecraser. Meme contrat que OFPushIn.enrich_if_exists — une valeur deja
    # renseignee dans MySifa (saisie manuelle, correction atelier) fait
    # autorite sur Access. Defaut False : l'upsert historique est conserve.
    enrich_if_exists:           bool            = False
    # La ligne entière d'Access (22/12/2026). MySifa en tire les colonnes que
    # le script ne convertit pas (access_brut.FICHE) et garde tout le reste.
    brut:                       Optional[dict]  = None


# Colonnes DB gérées manuellement (non mappées depuis le modèle)
_FT_META_COLS = {"source", "date_import", "imported_by"}

# Champs de pilotage du modele, jamais ecrits en base.
_FT_FLAGS = {"enrich_if_exists", "brut"}


@router.post("/fiche-technique")
def push_fiche_technique(
    body: FicheTechniqueIn,
    x_api_key: Optional[str] = Header(default=None),
):
    """
    Crée ou met à jour une fiche technique (upsert par référence).
    Si la référence existe déjà : mise à jour des champs fournis.
    Scope requis : of:write
    """
    _require_scope(x_api_key, "of:write")
    ref = body.reference.strip()
    if not ref:
        raise HTTPException(status_code=400, detail="Le champ 'reference' est obligatoire.")

    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

    # Tous les champs non-null sauf référence, méta et flags de pilotage
    data = {
        k: v for k, v in body.model_dump().items()
        if k != "reference" and v is not None
        and k not in _FT_META_COLS and k not in _FT_FLAGS
    }
    for col, val in access_brut.traduire(body.brut, access_brut.FICHE).items():
        data.setdefault(col, val)

    with get_db() as conn:
        if body.brut:
            access_brut.garder(conn, "fiches", ref, body.brut)
        existing = conn.execute(
            "SELECT * FROM fiches_techniques WHERE LOWER(TRIM(reference))=LOWER(TRIM(?)) LIMIT 1",
            (ref,)
        ).fetchone()
        if existing:
            # L'upsert d'origine réécrivait TOUS les champs fournis : une
            # correction faite à la main dans MySifa disparaissait au sync
            # suivant, sans trace et sans que la validation ne bouge. Le
            # service arbitre désormais champ par champ et journalise, y
            # compris les refus.
            maj = appliquer_maj(
                conn, "fiches_techniques", existing["id"], data,
                origine="access_bridge",
                proteger_manuels=True,
                seulement_vides=body.enrich_if_exists,
            )
            conn.commit()
            if maj["ecrits"]:
                action = "enriched" if body.enrich_if_exists else "updated"
            elif maj["conflits"]:
                action = "conflit_saisie_manuelle"
            else:
                action = "unchanged"
            return {
                "action": action,
                "id": existing["id"],
                "reference": ref,
                "fields": maj["ecrits"],
                "conflits": maj["conflits"],
                "validation_retiree": maj["invalide"],
                "motif_validation": maj["motif"],
            }
        else:
            cols = ["reference", "source", "date_import", "imported_by"] + list(data.keys())
            vals = [ref, "access_bridge", now, "access_bridge"] + list(data.values())
            cur = conn.execute(
                f"INSERT INTO fiches_techniques ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                vals,
            )
            conn.commit()
            return {"action": "created", "id": cur.lastrowid, "reference": ref}


@router.get("/fiche-technique/{reference}/pdf")
def preview_fiche_pdf(
    reference: str,
    x_api_key: Optional[str] = Header(default=None),
):
    """
    Génère et retourne le PDF de prévisualisation d'une fiche technique.
    Scope requis : of:read
    """
    _require_scope(x_api_key, "of:read")

    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM fiches_techniques WHERE LOWER(TRIM(reference))=LOWER(TRIM(?)) LIMIT 1",
            (reference,)
        ).fetchone()
        from app.services.encres_couleurs import charger as charger_encres
        encres = charger_encres(conn)

    if not row:
        raise HTTPException(status_code=404, detail=f"Fiche '{reference}' introuvable.")

    pdf_bytes = generate_fiche_pdf(dict(row), encres=encres)
    safe_ref = reference.replace("/", "-").replace(" ", "_")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="fiche_{safe_ref}.pdf"'},
    )


# ══════════════════════════════════════════════════════════════════════
# Miroir ERP RVGI — réception des exports depuis le réseau SIFA
# ══════════════════════════════════════════════════════════════════════
#
# Le VPS ne voit pas 192.168.100.199 : c'est une machine du LAN SIFA qui
# exporte l'ERP et pousse le résultat ici. Elle envoie les CSV zippés, pas la
# base construite — ainsi la machine qui héberge la tâche planifiée n'a besoin
# que de PowerShell, et c'est le serveur qui assemble le miroir.
#
# Sens d'écriture inchangé : RVGI est la source, MySifa reçoit. Rien ici ne
# repart vers l'ERP.

_ERP_TAILLE_MAX = 300 * 1024 * 1024      # un export complet zippé pèse ~20 Mo
_ERP_ETAT = {"statut": "jamais lancé"}   # indicatif : la vérité est dans erp_meta


def _charger_importeur():
    """Charge scripts/import_rvgi_csv.py sans le dupliquer ici."""
    import importlib.util
    chemin = os.path.join(BASE_DIR, "scripts", "import_rvgi_csv.py")
    spec = importlib.util.spec_from_file_location("import_rvgi_csv", chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _comparer_les_stocks(journal) -> dict:
    """Instantané RVGI ↔ MySifa, juste après la reconstruction du miroir.

    Ne fait jamais échouer l'import : une comparaison ratée est un indicateur
    manquant, pas une synchro perdue.
    """
    out = {}
    try:
        from database import get_db
        from app.services import stock_compare
    except Exception as e:
        journal.append("Comparaison des stocks impossible : %s" % str(e)[:160])
        return out
    for perimetre in stock_compare.PERIMETRES:
        try:
            with get_db() as conn:
                res = stock_compare.enregistrer(
                    conn, perimetre, "synchro RVGI", origine="synchro")
                conn.commit()
            out[perimetre] = {"ecarts": res["nb_ecarts"],
                              "correspondance": res["taux_correspondance"]}
            journal.append(
                "Stocks %s : %d écart(s) sur %d référence(s) communes."
                % (perimetre, res["nb_ecarts"], res["nb_communs"]))
        except Exception as e:
            journal.append("Comparaison %s en échec : %s" % (perimetre, str(e)[:160]))
    return out


def _aligner_les_tiers(journal) -> dict:
    """Clients et fournisseurs realignés sur RVGI, juste après le miroir.

    Il n'y a pas de bouton pour ça, et c'est voulu : l'ERP est la source, une
    fiche client ou fournisseur doit être à jour dans MySifa sans que personne
    y pense. Le seul moment où l'on sait que les deux bases sont comparables
    est celui où le miroir vient d'être reconstruit — c'est donc ici.

    Ne fait jamais échouer l'import : un alignement raté est un décalage d'une
    demi-journée, une synchro perdue est un miroir périmé.
    """
    out = {}
    try:
        from database import get_db
        from app.services import rvgi_tiers
    except Exception as e:
        journal.append("Alignement des tiers impossible : %s" % str(e)[:160])
        return out
    for perimetre in rvgi_tiers.PERIMETRES:
        try:
            with get_db() as conn:
                res = rvgi_tiers.synchroniser(
                    conn, perimetre, "synchro RVGI", origine="synchro")
                conn.commit()
            out[perimetre] = {"lies": res["lies"], "nouveaux": res["nouveaux"],
                              "mis_a_jour": res["mis_a_jour"],
                              "a_confirmer": res["a_confirmer"]}
            journal.append(
                "%ss : %d pilotés par l'ERP, %d créés, %d mis à jour, %d à confirmer."
                % (perimetre.capitalize(), res["lies"], res["nouveaux"],
                   res["mis_a_jour"], res["a_confirmer"]))
        except Exception as e:
            journal.append("Alignement %s en échec : %s" % (perimetre, str(e)[:160]))
    return out


def _enrichir_les_produits(journal) -> dict:
    """Articles RVGI commandés → produits MyStock, juste après le miroir.

    `produits` n'avait été chargée qu'une fois, en avril 2026 : toute
    référence créée depuis dans l'ERP manquait au stock. Même moment et même
    raison que les tiers — l'ERP est la source, la base doit suivre sans que
    personne y pense. Les produits existants sont liés, jamais réécrits.

    Ne fait jamais échouer l'import.
    """
    try:
        from database import get_db
        from app.services import erp_mirror as miroir
        from app.services import rvgi_produits
    except Exception as e:
        journal.append("Enrichissement des produits impossible : %s" % str(e)[:160])
        return {}
    try:
        with get_db() as conn, miroir.get_erp_db() as erp:
            res = rvgi_produits.synchroniser(conn, erp)
            conn.commit()
        journal.append(
            "Produits : %d créé(s) depuis RVGI, %d lié(s), %d désignation(s) "
            "complétée(s), %d conflit(s) de type."
            % (res["crees"], res["lies"], res.get("completes", 0), res["nb_conflits"]))
        return res
    except Exception as e:
        journal.append("Enrichissement des produits en échec : %s" % str(e)[:160])
        return {"erreur": str(e)[:200]}


def _integrer_les_receptions(journal) -> dict:
    """Réceptions RVGI appariées → entrées MyStock, juste après le miroir.

    Les entrées de matières sont automatiques (Eugène, 10/09/2026) : sans ce
    branchement, une réception saisie dans l'ERP n'entrait en stock que si
    quelqu'un ouvrait Réception › Depuis l'ERP et cliquait « Intégrer ». Les
    articles non appariés restent dans la file : l'appariement, lui, reste un
    geste humain.

    Ne fait jamais échouer l'import.
    """
    try:
        from database import get_db
        from app.services import erp_mirror as miroir
        from app.services import reception_rvgi as rr
        from app.routers.stock import appliquer_mouvement_mp
    except Exception as e:
        journal.append("Intégration des réceptions impossible : %s" % str(e)[:160])
        return {}
    try:
        with get_db() as conn, miroir.get_erp_db() as erp:
            if not rr.date_de_mise_en_service(conn):
                journal.append("Réceptions RVGI : intégration non mise en service.")
                return {"actif": False}
            synchro = {"id": None, "email": None, "nom": "Synchro RVGI"}
            res = rr.integrer_tout(conn, erp, synchro, appliquer_mouvement_mp)
            conn.commit()
            # Ce que l'ERP a supprimé ou corrigé après l'intégration. Isolé :
            # un échec ici ne doit pas défaire les entrées qu'on vient de faire.
            try:
                rap = rr.rapprocher(conn, erp, synchro, appliquer_mouvement_mp)
                conn.commit()
            except Exception as e:
                conn.rollback()
                rap = {"retirees": [], "modifiees": [], "a_verifier": [],
                       "suspendu": "Rapprochement en échec : %s" % str(e)[:160]}
        journal.append(
            "Réceptions RVGI : %d intégrée(s), %d refusée(s), %d article(s) à apparier."
            % (len(res["integrees"]), len(res["refusees"]), res["non_appariees"]))
        journal.append(
            "Réceptions RVGI rapprochées : %d retirée(s) (supprimées dans l'ERP), "
            "%d quantité(s) corrigée(s), %d à vérifier."
            % (len(rap["retirees"]), len(rap["modifiees"]), len(rap["a_verifier"])))
        if rap.get("suspendu"):
            journal.append(rap["suspendu"])
        return {"actif": True, "integrees": len(res["integrees"]),
                "refusees": res["refusees"][:20], "non_appariees": res["non_appariees"],
                "retirees": len(rap["retirees"]), "modifiees": len(rap["modifiees"]),
                "a_verifier": rap["a_verifier"][:20], "rapprochement": rap.get("suspendu")}
    except Exception as e:
        journal.append("Intégration des réceptions en échec : %s" % str(e)[:160])
        return {"erreur": str(e)[:200]}


def _erp_importer_en_fond(dossier_csv: str, dossier_temp: str) -> None:
    global _ERP_ETAT
    debut = datetime.now()
    _ERP_ETAT = {"statut": "en cours", "debut": debut.strftime("%Y-%m-%d %H:%M:%S")}
    lignes_journal = []
    try:
        module = _charger_importeur()
        bilan = module.construire(
            source=dossier_csv,
            db=ERP_MIRROR_DB,
            journal=lambda m: lignes_journal.append(str(m)),
        )
        _ERP_ETAT = {
            "statut": "ok" if bilan.get("ok") else "partiel",
            "debut": debut.strftime("%Y-%m-%d %H:%M:%S"),
            "fin": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "lignes": bilan.get("lignes"),
            "tables": bilan.get("tables"),
            "echecs": bilan.get("echecs") or [],
        }
        # Le miroir vient d'être reconstruit : c'est le seul moment où l'on
        # sait que les deux bases sont comparables. On prend l'instantané ici,
        # sinon l'écart de stock resterait une photo prise quand quelqu'un y
        # pense — et on ne saurait jamais depuis quand il existe.
        # Les réceptions d'abord : la comparaison des stocks qui suit doit
        # voir le stock après les entrées que l'ERP vient d'annoncer.
        # Les produits avant tout le reste : la comparaison des stocks PF
        # doit connaître les références que l'ERP vient de créer.
        _ERP_ETAT["produits"] = _enrichir_les_produits(lignes_journal)
        _ERP_ETAT["receptions"] = _integrer_les_receptions(lignes_journal)
        _ERP_ETAT["comparaisons"] = _comparer_les_stocks(lignes_journal)
        # Même raison, même moment : les fiches clients et fournisseurs
        # reprennent ce que l'ERP en dit, sans intervention.
        _ERP_ETAT["tiers"] = _aligner_les_tiers(lignes_journal)
    except Exception as e:
        _ERP_ETAT = {
            "statut": "échec",
            "debut": debut.strftime("%Y-%m-%d %H:%M:%S"),
            "erreur": str(e)[:400],
        }
    finally:
        # Une demande de mise à jour faite depuis MySifa est close par l'import,
        # réussi ou non ; le bouton le voit au relevé suivant.
        try:
            from app.services import erp_synchro
            st = _ERP_ETAT.get("statut")
            with get_db() as conn:
                erp_synchro.terminer(conn, st in ("ok", "partiel"),
                                     _ERP_ETAT.get("erreur") or ("Import partiel" if st == "partiel" else ""))
        except Exception:
            pass
        # Les CSV portent des noms de clients, des adresses et des prix :
        # ils ne survivent pas à l'import, quoi qu'il arrive.
        shutil.rmtree(dossier_temp, ignore_errors=True)


@router.post("/erp/miroir")
async def erp_pousser_miroir(
    request: Request,
    taches: BackgroundTasks,
    x_api_key: Optional[str] = Header(None),
):
    """Reçoit un ZIP des CSV d'export RVGI et reconstruit le miroir."""
    _require_scope(x_api_key, "erp:write")

    dossier_temp = tempfile.mkdtemp(prefix="erp_push_")
    chemin_zip = os.path.join(dossier_temp, "export.zip")
    taille = 0
    try:
        with open(chemin_zip, "wb") as f:
            async for morceau in request.stream():
                taille += len(morceau)
                if taille > _ERP_TAILLE_MAX:
                    raise HTTPException(
                        status_code=413,
                        detail="Archive trop volumineuse (%d Mo max)." % (_ERP_TAILLE_MAX // (1024 * 1024)),
                    )
                f.write(morceau)

        if taille == 0:
            raise HTTPException(status_code=400, detail="Corps de requête vide.")

        dossier_csv = os.path.join(dossier_temp, "csv")
        os.makedirs(dossier_csv, exist_ok=True)
        gardes = 0
        try:
            with zipfile.ZipFile(chemin_zip) as z:
                for nom in z.namelist():
                    # On ne garde que le nom de fichier : une entrée nommée
                    # « ../../etc/passwd » ne peut pas sortir du dossier.
                    base = os.path.basename(nom)
                    if not base:
                        continue
                    if not (base.endswith(".csv") or base == "_manifeste.json"):
                        continue
                    with z.open(nom) as src, open(os.path.join(dossier_csv, base), "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    gardes += 1
        except zipfile.BadZipFile:
            raise HTTPException(status_code=400, detail="Archive ZIP illisible.")

        if not any(f.endswith(".csv") for f in os.listdir(dossier_csv)):
            raise HTTPException(status_code=400, detail="Aucun CSV dans l'archive.")

        taches.add_task(_erp_importer_en_fond, dossier_csv, dossier_temp)
        return {
            "recu_octets": taille,
            "fichiers": gardes,
            "statut": "import lancé",
            "miroir": ERP_MIRROR_DB,
        }
    except HTTPException:
        shutil.rmtree(dossier_temp, ignore_errors=True)
        raise
    except Exception as e:
        shutil.rmtree(dossier_temp, ignore_errors=True)
        raise HTTPException(status_code=500, detail="Réception impossible : %s" % e)


@router.post("/erp/demande/prendre")
def erp_prendre_demande(x_api_key: Optional[str] = Header(None)):
    """Le poste SIFA relève la demande de mise à jour faite depuis MySifa.

    Appelé toutes les deux minutes par `sync_rvgi.ps1 -SiDemande`. Rend la
    demande en attente (et la marque prise), ou `null` : le poste ne lance
    alors rien. Même clé que l'envoi du miroir (portée erp:write).
    """
    _require_scope(x_api_key, "erp:write")
    from app.services import erp_synchro
    with get_db() as conn:
        d = erp_synchro.prendre(conn)
    return {"demande": d}


class EchecDemandeIn(BaseModel):
    detail: str = ""


@router.post("/erp/demande/echec")
def erp_echec_demande(body: EchecDemandeIn, x_api_key: Optional[str] = Header(None)):
    """Le poste SIFA n'a pas pu envoyer l'export à cette instance.

    Appelé par `sync_rvgi.ps1` après ses nouveaux essais, seulement pour une
    instance dont il avait relevé la demande : elle passe en échec tout de
    suite, et le bandeau le dit au lieu de tourner jusqu'au délai de 45 min.
    Même clé que l'envoi du miroir (portée erp:write).
    """
    _require_scope(x_api_key, "erp:write")
    from app.services import erp_synchro
    with get_db() as conn:
        n = erp_synchro.signaler_echec(conn, body.detail)
    return {"closes": n}


@router.get("/erp/miroir")
def erp_etat_miroir(x_api_key: Optional[str] = Header(None)):
    """Où en est le miroir : dernier import, fraîcheur, volumes."""
    _require_scope(x_api_key, "erp:read")
    from app.services.erp_mirror import meta as erp_meta
    infos = erp_meta()
    return {
        "import": _ERP_ETAT,
        "present": infos.get("present"),
        "importe_le": infos.get("importe_le"),
        "releve_le": infos.get("releve_le"),
        "lignes": infos.get("lignes"),
        "tables": len(infos.get("tables") or []),
    }
