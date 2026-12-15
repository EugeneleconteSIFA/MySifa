"""Memoire produit — agregation de la production par reference produit.

Le pivot est `ref_produit_norm` ("XXX/NNNN"), deja maintenu par triggers sur
`planning_entries` et `fiches_techniques` (cf. fiche_ref_parser). Ce module ne
cree aucune notion metier : il materialise la chaine qui existe deja

    production_data.no_dossier -> planning_entries.reference
                               -> planning_entries.ref_produit_norm

et l'expose sous une forme lisible : une serie par production passee.

Regle de conception : une serie est un SNAPSHOT FIGE. On ne la recalcule pas a
chaque lecture. Un changement de regle de calcul cree une colonne, il ne
reecrit pas l'histoire — sinon l'atelier voit les chiffres du passe bouger sans
qu'aucune production n'ait eu lieu.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from app.services.dossier_stats import build_dossier_production_stats
from config import PROD_VITESSE_MAX_M_MIN

_PARIS = ZoneInfo("Europe/Paris")

# Types de savoir proposes a la saisie. Volontairement courts : une liste de
# quinze categories ne se remplit jamais correctement.
TYPES_SAVOIR = ("reglage", "piege", "defaut", "reclamation", "matiere", "outillage",
                "controle", "autre")

LABELS_TYPE_SAVOIR = {
    "reglage":   "Reglage",
    "piege":     "Piege",
    "defaut":    "Defaut recurrent",
    "reclamation": "Reclamation client",
    "matiere":   "Matiere",
    "outillage": "Outillage",
    "controle":  "Controle qualite",
    "autre":     "Autre",
}


def now_iso() -> str:
    return datetime.now(_PARIS).replace(tzinfo=None).strftime("%Y-%m-%dT%H:%M:%S")


def _tables(conn) -> set:
    """Tables presentes. Une lecture ne doit jamais tomber parce qu'une
    migration recente n'est pas encore passee sur cette base."""
    try:
        return {
            str(r[0]) for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    except Exception:
        return set()


def _cols(conn, table: str) -> set:
    try:
        return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    except Exception:
        return set()


def _norm(value) -> Optional[str]:
    """Cle produit normalisee, sans dependance dure au parser."""
    if not value:
        return None
    try:
        from app.services.fiche_ref_parser import normalize_ref_produit
    except Exception:
        return None
    try:
        return normalize_ref_produit(str(value))
    except Exception:
        return None


def mediane(valeurs: List[float]) -> Optional[float]:
    vals = sorted(float(v) for v in valeurs if v is not None)
    if not vals:
        return None
    n = len(vals)
    mid = n // 2
    if n % 2:
        return round(vals[mid], 2)
    return round((vals[mid - 1] + vals[mid]) / 2.0, 2)


# ─── Lecture du nom d'un scan d'OF ────────────────────────────────────────────
#
# Les scans de l'atelier sont nommes a la main, et ce nom porte deja tout ce
# dont on a besoin :
#
#     9932140 (marche 748) 420-0018      -> OF 9932140, produit 420/0018
#     9932215 - L1 245-0241              -> OF 9932215, produit 245/0241
#     M759 + 9932338 - L3 1382-0005      -> OF 9932338, produit 1382/0005
#     Reliquat 9932056 890-0079          -> OF « Reliquat 9932056 », produit 890/0079
#     March 746 1068-0002                -> pas d'OF, produit 1068/0002
#     Stock 16-07-2026 961-0007          -> pas d'OF, produit 961/0007
#
# C'est plus fiable que de lire le PDF : le nom est du texte, la page est une
# image. L'OCR du copieur devient un confort, plus un prerequis.

_OF_RACINE_SCAN_RE = re.compile(r"\b(99\d{5})\b")
_OF_RELIQUAT_RE = re.compile(r"\b(reliquat)\s+(99\d{5})\b", re.IGNORECASE)
# La reference produit est en FIN de nom. On ancre a la fin plutot que de
# prendre la premiere occurrence : « Stock 16-07-2026 961-0007 » contient
# « 07-2026 », qui ressemble a une reference et n'en est pas une.
_REF_FIN_RE = re.compile(r"(\d{2,5})\s*[-/]\s*(\d{4})\s*$")
# Ligne de commande citée dans le nom : « 9932957 - L1 », « L2 », « ligne 3 ».
_LIGNE_SCAN_RE = re.compile(r"(?:\bL|\bligne\s*)(\d{1,2})\b", re.IGNORECASE)


def _ressemble_a_une_date(gauche: str, droite: str) -> bool:
    """« 16-07-2026 » n'est pas une reference produit, c'est une date."""
    try:
        g, d = int(gauche), int(droite)
    except (TypeError, ValueError):
        return False
    return 1 <= g <= 31 and 1990 <= d <= 2099


def analyser_nom_scan(nom: str) -> Dict[str, Any]:
    """Numero d'OF et reference produit lus dans le nom d'un fichier scanne."""
    out: Dict[str, Any] = {"of_numero": None, "ref_produit_norm": None, "ligne": None}
    base = os.path.splitext(os.path.basename(str(nom or "")))[0]
    base = base.replace("_", " ").strip()
    if not base:
        return out

    # « Reliquat 9932056 » et « 9932056 » sont deux OF distincts (cf. of_import).
    m_rel = _OF_RELIQUAT_RE.search(base)
    if m_rel:
        out["of_numero"] = f"Reliquat {m_rel.group(2)}"
    else:
        m_of = _OF_RACINE_SCAN_RE.search(base)
        if m_of:
            out["of_numero"] = m_of.group(1)
    m_lg = _LIGNE_SCAN_RE.search(base)
    if m_lg:
        out["ligne"] = int(m_lg.group(1))

    m_ref = _REF_FIN_RE.search(base)
    if m_ref and not _ressemble_a_une_date(m_ref.group(1), m_ref.group(2)):
        out["ref_produit_norm"] = _norm(f"{m_ref.group(1)}/{m_ref.group(2)}")
    return out


# ─── Resolution dossier -> reference produit ──────────────────────────────────

def contexte_dossier(conn, no_dossier: str) -> Dict[str, Any]:
    """Contexte planning d'un dossier : reference produit, machine, OF, fiche.

    Retourne toujours un dict ; `ref_produit_norm` vaut None quand le dossier
    n'est rattachable a aucun produit — c'est ce cas-la qui fait le taux de
    rattachement, et il doit rester visible plutot que d'etre devine.
    """
    ref = (no_dossier or "").strip()
    out: Dict[str, Any] = {
        "no_dossier": ref, "ref_produit_norm": None, "ref_produit": None,
        "planning_entry_id": None, "of_import_id": None, "fiche_id": None,
        "machine": None, "client": None, "designation": None,
        "laize_mm": None, "format": None, "conditionnement_norm": None,
    }
    if not ref:
        return out

    pe_cols = _cols(conn, "planning_entries")
    if not pe_cols:
        return out

    sel = ["pe.id AS pe_id", "pe.reference", "pe.client", "pe.description"]
    for c in ("ref_produit", "ref_produit_norm", "of_import_id", "numero_of",
              "laize", "format_l", "format_h"):
        if c in pe_cols:
            sel.append(f"pe.{c}")
    sql = (
        "SELECT " + ", ".join(sel) + ", m.nom AS machine_nom "
        "FROM planning_entries pe LEFT JOIN machines m ON m.id = pe.machine_id "
        "WHERE trim(pe.reference) = trim(?)"
    )
    if "numero_of" in pe_cols:
        sql += " OR trim(COALESCE(pe.numero_of,'')) = trim(?)"
        row = conn.execute(sql + " ORDER BY pe.id DESC LIMIT 1", (ref, ref)).fetchone()
    else:
        row = conn.execute(sql + " ORDER BY pe.id DESC LIMIT 1", (ref,)).fetchone()

    if row:
        r = dict(row)
        out["planning_entry_id"] = r.get("pe_id")
        out["client"] = r.get("client")
        out["designation"] = r.get("description")
        out["machine"] = r.get("machine_nom")
        out["of_import_id"] = r.get("of_import_id")
        out["ref_produit"] = r.get("ref_produit")
        out["ref_produit_norm"] = (r.get("ref_produit_norm") or "").strip() or None
        if r.get("laize") is not None:
            try:
                out["laize_mm"] = int(round(float(r["laize"])))
            except (TypeError, ValueError):
                pass
        if r.get("format_l") and r.get("format_h"):
            out["format"] = f"{r['format_l']} x {r['format_h']} mm"

    # Repli 1 : la colonne normalisee est vide mais le libelle est la.
    if not out["ref_produit_norm"]:
        out["ref_produit_norm"] = _norm(out.get("ref_produit"))

    # Repli 2 : l'OF rattache porte deja la reference normalisee (option B de
    # l'import OF : `of_imports.reference` EST la cle produit).
    if not out["ref_produit_norm"] and out["of_import_id"]:
        of_row = conn.execute(
            "SELECT reference FROM of_imports WHERE id=?", (out["of_import_id"],)
        ).fetchone()
        if of_row:
            out["ref_produit_norm"] = _norm(of_row["reference"])

    # Repli 3 : le numero de dossier lui-meme porte parfois la reference.
    if not out["ref_produit_norm"]:
        out["ref_produit_norm"] = _norm(ref)

    # Fiche technique : meme regle de choix que /api/of/planning/{id} —
    # la fiche dont la machine correspond au dossier passe en premier.
    if out["ref_produit_norm"] and "ref_produit_norm" in _cols(conn, "fiches_techniques"):
        fiche = conn.execute(
            """SELECT id, laize, format, conditionnement_norm
               FROM fiches_techniques
               WHERE ref_produit_norm = ?
               ORDER BY CASE
                   WHEN LOWER(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(COALESCE(machine, ''), 'É', 'e'), 'é', 'e'), 'è', 'e'), 'È', 'e'), ' ', ''), '-', ''), '_', ''), '.', '')) = LOWER(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(COALESCE(?, ''), 'É', 'e'), 'é', 'e'), 'è', 'e'), 'È', 'e'), ' ', ''), '-', ''), '_', ''), '.', ''))
                        AND TRIM(COALESCE(machine,'')) != '' THEN 0
                   WHEN TRIM(COALESCE(machine,'')) = '' THEN 1
                   ELSE 2 END, id
               LIMIT 1""",
            (out["ref_produit_norm"], out.get("machine") or ""),
        ).fetchone()
        if fiche:
            f = dict(fiche)
            out["fiche_id"] = f.get("id")
            out["conditionnement_norm"] = f.get("conditionnement_norm")
            if out["format"] is None:
                out["format"] = f.get("format")
            if out["laize_mm"] is None and f.get("laize") is not None:
                try:
                    out["laize_mm"] = int(round(float(f["laize"])))
                except (TypeError, ValueError):
                    pass
    return out


# ─── Info prod : le commentaire d'UN dossier ─────────────────────────────────
#
# Une note produit (`produit_savoirs`) vaut pour toutes les series de la
# reference. L'info prod, elle, ne parle que de CE dossier : ce qui s'est passe
# dessus, ce que le client a demande dessus. Les deux se lisent au meme endroit
# mais ne se confondent pas — sinon « R.A.S. » finirait dans les consignes
# permanentes du produit.

def info_prod_dossier(conn, no_dossier: str) -> Optional[dict]:
    """L'info prod d'un dossier, ou None s'il n'y en a pas."""
    ref = (no_dossier or "").strip()
    if not ref or "dossier_info_prod" not in _tables(conn):
        return None
    row = conn.execute(
        "SELECT * FROM dossier_info_prod WHERE trim(no_dossier) = trim(?)", (ref,)
    ).fetchone()
    return dict(row) if row else None


def infos_prod_dossiers(conn, no_dossiers: List[str]) -> Dict[str, dict]:
    """Les infos prod de plusieurs dossiers d'un coup (liste Tracabilite).

    Une requete par ligne de tableau sur 300 dossiers, c'est 300 allers-retours
    pour afficher une colonne.
    """
    refs = [str(r or "").strip() for r in (no_dossiers or []) if str(r or "").strip()]
    if not refs or "dossier_info_prod" not in _tables(conn):
        return {}
    out: Dict[str, dict] = {}
    for i in range(0, len(refs), 400):  # SQLite plafonne le nombre de parametres
        lot = refs[i:i + 400]
        marks = ", ".join("?" * len(lot))
        for row in conn.execute(
            f"SELECT * FROM dossier_info_prod WHERE no_dossier IN ({marks})", lot
        ).fetchall():
            d = dict(row)
            out[str(d.get("no_dossier") or "").strip()] = d
    return out


def enregistrer_info_prod(conn, no_dossier: str, texte: str,
                          auteur: str) -> Optional[dict]:
    """Ecrit (ou efface) l'info prod d'un dossier. Retourne la ligne, ou None.

    Un texte vide EFFACE la ligne : « pas d'info » et « une info vide » sont la
    meme chose, et une ligne fantome ferait croire a une colonne renseignee.
    """
    ref = (no_dossier or "").strip()
    if not ref or "dossier_info_prod" not in _tables(conn):
        return None
    txt = (texte or "").strip()
    now = now_iso()

    if not txt:
        conn.execute("DELETE FROM dossier_info_prod WHERE trim(no_dossier) = trim(?)", (ref,))
        conn.commit()
        return None

    ancienne = info_prod_dossier(conn, ref)
    ref_produit = (ancienne or {}).get("ref_produit_norm")
    if not ref_produit:
        try:
            ref_produit = contexte_dossier(conn, ref).get("ref_produit_norm")
        except Exception:
            ref_produit = None

    if ancienne:
        conn.execute(
            """UPDATE dossier_info_prod
               SET texte=?, ref_produit_norm=COALESCE(?, ref_produit_norm),
                   updated_at=?, updated_par=?
               WHERE trim(no_dossier) = trim(?)""",
            (txt, ref_produit, now, auteur or "", ref),
        )
    else:
        conn.execute(
            """INSERT INTO dossier_info_prod
               (no_dossier, ref_produit_norm, texte, auteur, created_at)
               VALUES (?,?,?,?,?)""",
            (ref, ref_produit, txt, auteur or "", now),
        )
    conn.commit()
    return info_prod_dossier(conn, ref)


# ─── Materialisation d'une serie ──────────────────────────────────────────────

def _saisies_dossier(conn, no_dossier: str) -> List[dict]:
    pd_cols = _cols(conn, "production_data")
    where = "no_dossier = ?"
    if "est_annule" in pd_cols:
        where += " AND COALESCE(est_annule,0) = 0"
    rows = conn.execute(
        f"SELECT * FROM production_data WHERE {where} ORDER BY date_operation ASC, id ASC",
        (no_dossier,),
    ).fetchall()
    return [dict(r) for r in rows]


def _outillage_of(conn, of_import_id: Optional[int]) -> Optional[dict]:
    if not of_import_id:
        return None
    row = conn.execute("SELECT * FROM of_imports WHERE id=?", (of_import_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    out = {k: v for k, v in d.items() if k.startswith("outil") and v not in (None, "")}
    return out or None


def _matieres_dossier(conn, no_dossier: str) -> List[dict]:
    if not _cols(conn, "fab_matieres_utilisees"):
        return []
    rows = conn.execute(
        """SELECT code_barre, scanned_at, operateur, machine_nom
           FROM fab_matieres_utilisees WHERE no_dossier = ?
           ORDER BY scanned_at ASC, id ASC""",
        (no_dossier,),
    ).fetchall()
    return [dict(r) for r in rows]


def _commentaires_dossier(conn, saisies: List[dict]) -> List[dict]:
    out = []
    for s in saisies:
        txt = (s.get("commentaire") or "").strip()
        if txt:
            out.append({
                "saisie_id": s.get("id"), "date": s.get("date_operation"),
                "operateur": s.get("operateur"), "operation": s.get("operation"),
                "texte": txt, "origine": "commentaire",
            })
        motif = (s.get("annule_motif") or "").strip() if "annule_motif" in s else ""
        if motif:
            out.append({
                "saisie_id": s.get("id"), "date": s.get("annule_le") or s.get("date_operation"),
                "operateur": s.get("annule_par") or s.get("operateur"),
                "operation": s.get("operation"),
                "texte": motif, "origine": "annulation",
            })
    return out


def _nb_nc(conn, no_dossier: str) -> int:
    if "no_dossier" not in _cols(conn, "nc_dossiers"):
        return 0
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM nc_dossiers WHERE trim(COALESCE(no_dossier,'')) = trim(?)",
        (no_dossier,),
    ).fetchone()
    return int(row["n"] or 0) if row else 0


def materialiser_serie(conn, no_dossier: str, cloture_par: Optional[str] = None) -> Optional[dict]:
    """Ecrit (ou reecrit) la serie d'un dossier. Retourne le snapshot, ou None.

    None signifie « pas rattachable » : aucune reference produit, ou aucune
    saisie. On n'invente rien — un dossier non rattachable doit rester compte
    comme tel dans le taux de rattachement.
    """
    ref = (no_dossier or "").strip()
    if not ref:
        return None

    ctx = contexte_dossier(conn, ref)
    if not ctx.get("ref_produit_norm"):
        return None

    saisies = _saisies_dossier(conn, ref)
    if not saisies:
        return None

    stats = build_dossier_production_stats(saisies, ref)
    temps = stats.get("temps_totaux") or {}
    qtes = stats.get("quantites") or {}

    arrets = {}
    for op in stats.get("by_operation") or []:
        if str(op.get("category") or "").lower() == "arret" and float(op.get("minutes") or 0) > 0:
            arrets[str(op.get("code"))] = {
                "label": op.get("label"), "minutes": round(float(op["minutes"]), 1),
                "count": op.get("count"),
            }

    dates = [str(s.get("date_operation") or "") for s in saisies if s.get("date_operation")]
    dates = sorted(d for d in dates if d)
    operateurs = [o.get("operateur") for o in (stats.get("operateurs") or []) if o.get("operateur")]

    payload = {
        "ref_produit_norm": ctx["ref_produit_norm"],
        "no_dossier": ref,
        "planning_entry_id": ctx.get("planning_entry_id"),
        "of_import_id": ctx.get("of_import_id"),
        "fiche_id": ctx.get("fiche_id"),
        "machine": ctx.get("machine"),
        "laize_mm": ctx.get("laize_mm"),
        "conditionnement_norm": ctx.get("conditionnement_norm"),
        "format": ctx.get("format"),
        "matiere": None,
        "ref_adhesif": None,
        "client": ctx.get("client"),
        "designation": ctx.get("designation"),
        "operateurs": json.dumps(operateurs, ensure_ascii=False),
        "date_debut": dates[0] if dates else None,
        "date_fin": dates[-1] if dates else None,
        "nb_saisies": stats.get("nb_saisies") or 0,
        "temps_calage_min": temps.get("calage_min"),
        "temps_prod_min": temps.get("production_min"),
        "temps_arret_min": temps.get("arret_min"),
        "temps_nettoyage_min": temps.get("nettoyage_min"),
        "duree_totale_min": temps.get("duree_totale_min"),
        "metrage_m": qtes.get("metrage_m"),
        "etiquettes": qtes.get("etiquettes"),
        # Vitesse impossible : rien plutot qu'un 0 qui tirerait la mediane.
        "vitesse_m_min": (None if stats.get("vitesse_aberrante")
                          else stats.get("vitesse_m_min")),
        "arrets_par_code": json.dumps(arrets, ensure_ascii=False),
        "outillage": json.dumps(_outillage_of(conn, ctx.get("of_import_id")) or {}, ensure_ascii=False),
        "matieres_consommees": json.dumps(_matieres_dossier(conn, ref), ensure_ascii=False),
        "commentaires": json.dumps(_commentaires_dossier(conn, saisies), ensure_ascii=False),
        "nb_nc": _nb_nc(conn, ref),
        "cloture_le": now_iso(),
        "cloture_par": cloture_par,
    }

    if ctx.get("of_import_id"):
        of_row = conn.execute(
            "SELECT matiere, ref_adhesif FROM of_imports WHERE id=?", (ctx["of_import_id"],)
        ).fetchone()
        if of_row:
            payload["matiere"] = of_row["matiere"]
            payload["ref_adhesif"] = of_row["ref_adhesif"]

    champs = list(payload.keys())
    maj = [c for c in champs if c != "no_dossier"]
    conn.execute(
        "INSERT INTO produit_series (" + ", ".join(champs) + ") "
        "VALUES (" + ", ".join("?" * len(champs)) + ") "
        "ON CONFLICT(no_dossier) DO UPDATE SET "
        + ", ".join(f"{c}=excluded.{c}" for c in maj),
        [payload[c] for c in champs],
    )
    conn.commit()

    # Un scan d'OF depose avant la cloture attend d'etre rattache a sa serie.
    try:
        conn.execute(
            "UPDATE produit_documents SET ref_produit_norm=? "
            "WHERE no_dossier=? AND (ref_produit_norm IS NULL OR ref_produit_norm='')",
            (payload["ref_produit_norm"], ref),
        )
        conn.commit()
    except Exception:
        pass

    return payload


def rattraper_series(conn, limit: Optional[int] = None, refaire: bool = False,
                     offset: int = 0) -> dict:
    """Materialise les series manquantes sur l'historique.

    Idempotent : sans `refaire`, ne touche pas aux dossiers deja materialises.
    """
    pd_cols = _cols(conn, "production_data")
    where = "operation_code = '89'"
    if "est_annule" in pd_cols:
        where += " AND COALESCE(est_annule,0) = 0"
    sql = (
        "SELECT DISTINCT trim(no_dossier) AS ref FROM production_data "
        f"WHERE {where} AND trim(COALESCE(no_dossier,'')) NOT IN ('', '0')"
    )
    if not refaire:
        sql += " AND trim(no_dossier) NOT IN (SELECT no_dossier FROM produit_series)"
    sql += " ORDER BY ref"
    if limit:
        # `offset` sert a avancer par-dessus les dossiers non rattachables : ils
        # restent candidats a chaque passe (rien ne les retire du lot), et sans
        # ce decalage un rattrapage par lots boucle indefiniment sur eux.
        sql += f" LIMIT {int(limit)} OFFSET {max(0, int(offset))}"

    refs = [r["ref"] for r in conn.execute(sql).fetchall()]
    faits, sans_produit = 0, []
    for ref in refs:
        try:
            if materialiser_serie(conn, ref, cloture_par="rattrapage"):
                faits += 1
            else:
                sans_produit.append(ref)
        except Exception:
            sans_produit.append(ref)
    return {
        "candidats": len(refs), "materialisees": faits,
        "non_rattachables": len(sans_produit),
        "exemples_non_rattachables": sans_produit[:25],
    }


# ─── Lectures ─────────────────────────────────────────────────────────────────

def _serie_dict(row) -> dict:
    d = dict(row)
    for k in ("operateurs", "arrets_par_code", "outillage", "matieres_consommees", "commentaires"):
        raw = d.get(k)
        if raw:
            try:
                d[k] = json.loads(raw)
            except (ValueError, TypeError):
                d[k] = None
    # Series figees avant le plafond : une vitesse impossible (compteur mal
    # saisi) ne s'affiche pas et ne pese pas dans la mediane des reperes.
    try:
        v = float(d.get("vitesse_m_min")) if d.get("vitesse_m_min") is not None else None
    except (TypeError, ValueError):
        v = None
    d["vitesse_aberrante"] = v is not None and v > PROD_VITESSE_MAX_M_MIN
    if d["vitesse_aberrante"]:
        d["vitesse_m_min"] = None
    return d


def series_produit(conn, ref_produit_norm: str, limit: Optional[int] = None,
                   exclure_dossier: Optional[str] = None) -> List[dict]:
    # L'info prod se lit sur la carte de la serie : c'est le commentaire de CE
    # dossier-la, il n'a de sens qu'a cote de ses chiffres. Jointure plutot que
    # N lectures : une fiche produit affiche parfois trente series.
    a_info = "dossier_info_prod" in _tables(conn)
    if a_info:
        sql = ("SELECT ps.*, dip.texte AS info_prod, "
               "COALESCE(dip.updated_par, dip.auteur) AS info_prod_par, "
               "COALESCE(dip.updated_at, dip.created_at) AS info_prod_le "
               "FROM produit_series ps "
               "LEFT JOIN dossier_info_prod dip ON trim(dip.no_dossier) = trim(ps.no_dossier) "
               "WHERE ps.ref_produit_norm = ?")
    else:
        sql = "SELECT ps.* FROM produit_series ps WHERE ps.ref_produit_norm = ?"
    params: list = [ref_produit_norm]
    if exclure_dossier:
        sql += " AND ps.no_dossier != ?"
        params.append(exclure_dossier)
    sql += " ORDER BY COALESCE(ps.date_fin, ps.date_debut) DESC, ps.id DESC"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return [_serie_dict(r) for r in conn.execute(sql, params).fetchall()]


def savoirs_produit(conn, ref_produit_norm: str, inclure_obsoletes: bool = False,
                    user_login: Optional[str] = None) -> List[dict]:
    sql = "SELECT * FROM produit_savoirs WHERE ref_produit_norm = ?"
    if not inclure_obsoletes:
        sql += " AND obsolete = 0"
    sql += " ORDER BY epingle DESC, utile_count DESC, datetime(created_at) DESC, id DESC"
    rows = [dict(r) for r in conn.execute(sql, (ref_produit_norm,)).fetchall()]
    votes = set()
    if user_login and rows:
        ids = [r["id"] for r in rows]
        marks = ",".join("?" * len(ids))
        votes = {
            r["savoir_id"] for r in conn.execute(
                f"SELECT savoir_id FROM produit_savoirs_utile "
                f"WHERE user_login = ? AND savoir_id IN ({marks})",
                [user_login] + ids,
            ).fetchall()
        }
    pieces = pieces_savoirs(conn, [r["id"] for r in rows])
    # L'encart d'une note est celui de SA production : le dossier d'origine
    # porte la date, la machine et l'operateur qui donnent son sens au texte.
    ctxs = contexte_notes_dossiers(
        conn, [r.get("no_dossier_source") for r in rows if r.get("no_dossier_source")]
    )
    for r in rows:
        r["type_label"] = LABELS_TYPE_SAVOIR.get(r.get("type") or "autre", "Autre")
        r["vote_utilisateur"] = r["id"] in votes
        r["pieces"] = pieces.get(r["id"], [])
        ctx = ctxs.get(str(r.get("no_dossier_source") or "").strip()) or {}
        r["dossier_machine"] = ctx.get("machine")
        r["dossier_operateurs"] = ctx.get("operateurs") or []
        r["dossier_date"] = ctx.get("date")
    return rows


def alertes_planning(conn, refs: List[str]) -> Dict[str, List[dict]]:
    """Notes signalees au planning, par reference produit.

    Seules les notes en vigueur (`obsolete = 0`) : perimer une note suffit a
    retirer l'indication, sans toucher au drapeau. Une requete pour toutes les
    references demandees ; jamais d'exception (le planning doit s'afficher).
    """
    refs = sorted({str(r).strip() for r in refs if r and str(r).strip()})
    if not refs:
        return {}
    try:
        marks = ",".join("?" * len(refs))
        rows = [dict(r) for r in conn.execute(
            f"SELECT id, ref_produit_norm, type, texte, machine, no_dossier_source, "
            f"auteur, created_at FROM produit_savoirs "
            f"WHERE alerte_planning = 1 AND obsolete = 0 AND ref_produit_norm IN ({marks}) "
            f"ORDER BY epingle DESC, datetime(created_at) DESC, id DESC",
            refs,
        ).fetchall()]
    except Exception:
        return {}
    nb_pieces: Dict[int, int] = {}
    if rows:
        try:
            ids = [r["id"] for r in rows]
            for r in conn.execute(
                f"SELECT savoir_id, COUNT(*) AS n FROM produit_savoirs_pieces "
                f"WHERE savoir_id IN ({','.join('?' * len(ids))}) GROUP BY savoir_id",
                ids,
            ).fetchall():
                nb_pieces[int(r["savoir_id"])] = int(r["n"])
        except Exception:
            pass
    out: Dict[str, List[dict]] = {}
    for r in rows:
        r["type_label"] = LABELS_TYPE_SAVOIR.get(r.get("type") or "autre", "Autre")
        r["nb_pieces"] = nb_pieces.get(int(r["id"]), 0)
        out.setdefault(r["ref_produit_norm"], []).append(r)
    return out


def compte_notes(conn, refs: List[str]) -> Dict[str, dict]:
    """Nombre de notes en vigueur et de notes signalees au planning, par reference."""
    refs = sorted({str(r).strip() for r in refs if r and str(r).strip()})
    if not refs:
        return {}
    try:
        marks = ",".join("?" * len(refs))
        return {
            r["ref_produit_norm"]: {"notes": int(r["n"] or 0), "alertes": int(r["a"] or 0)}
            for r in conn.execute(
                f"SELECT ref_produit_norm, COUNT(*) AS n, "
                f"SUM(CASE WHEN alerte_planning = 1 THEN 1 ELSE 0 END) AS a "
                f"FROM produit_savoirs WHERE obsolete = 0 AND ref_produit_norm IN ({marks}) "
                f"GROUP BY ref_produit_norm",
                refs,
            ).fetchall()
        }
    except Exception:
        return {}


def pieces_savoirs(conn, savoir_ids: List[int]) -> Dict[int, List[dict]]:
    """Pieces jointes, par note. Le contenu du fichier n'est jamais lu ici."""
    if not savoir_ids or "produit_savoirs_pieces" not in _tables(conn):
        return {}
    out: Dict[int, List[dict]] = {}
    ids = [int(i) for i in savoir_ids]
    for i in range(0, len(ids), 400):
        lot = ids[i:i + 400]
        marks = ",".join("?" * len(lot))
        rows = conn.execute(
            f"SELECT id, savoir_id, fichier_origine, mime, taille_octets, est_image, "
            f"auteur, created_at FROM produit_savoirs_pieces "
            f"WHERE savoir_id IN ({marks}) ORDER BY id", lot
        ).fetchall()
        for r in rows:
            d = dict(r)
            d["est_image"] = bool(d.get("est_image"))
            out.setdefault(int(d["savoir_id"]), []).append(d)
    return out


def contexte_notes_dossiers(conn, no_dossiers: List[str]) -> Dict[str, dict]:
    """De quoi titrer un encart de notes : quand, sur quelle machine, avec qui.

    Les notes d'une meme production se lisent ensemble — c'est la production
    qui les explique, pas leur ordre d'ecriture. L'en-tete vient de la serie
    quand elle est materialisee ; sinon du planning, parce qu'un dossier en
    cours n'a pas encore de serie et que c'est precisement celui sur lequel on
    ecrit.
    """
    refs = [str(d).strip() for d in (no_dossiers or []) if str(d or "").strip()]
    if not refs:
        return {}
    out: Dict[str, dict] = {}
    tables = _tables(conn)
    if "produit_series" in tables:
        for i in range(0, len(refs), 300):
            lot = refs[i:i + 300]
            marks = ",".join("?" * len(lot))
            rows = conn.execute(
                f"SELECT no_dossier, machine, operateurs, date_debut, date_fin "
                f"FROM produit_series WHERE trim(no_dossier) IN ({marks})", lot
            ).fetchall()
            for r in rows:
                d = dict(r)
                ops = d.get("operateurs")
                if ops:
                    try:
                        ops = json.loads(ops)
                    except (ValueError, TypeError):
                        ops = None
                out[str(d["no_dossier"]).strip()] = {
                    "machine": d.get("machine"),
                    "operateurs": ops if isinstance(ops, list) else [],
                    "date": d.get("date_fin") or d.get("date_debut"),
                }
    manquants = [r for r in refs if r not in out]
    if manquants and "planning_entries" in tables:
        for ref in manquants:
            ctx = contexte_dossier(conn, ref)
            out[ref] = {"machine": ctx.get("machine"), "operateurs": [], "date": None}
    return out


def documents_produit(conn, ref_produit_norm: str) -> List[dict]:
    """Scans d'une reference, du plus recent au plus ancien.

    Le tri se fait sur `date_document` (la date de PRODUCTION, cf. migration
    produit_documents_dates) et non sur la date d'import : sept scans deposes
    le meme apres-midi couvrent plusieurs mois d'atelier.

    Les informations affichees viennent de l'OF et de la serie deja en base —
    machine, client, quantite, operateurs. Rien n'est relu dans le PDF : ce
    qu'on sait deja n'a pas a etre redecouvert dans une image.
    """
    rows = conn.execute(
        """SELECT d.*,
                  o.machine        AS of_machine,
                  o.qte_etiquettes AS of_qte_etiquettes,
                  o.metrage        AS of_metrage,
                  o.laize          AS of_laize,
                  o.format         AS of_format,
                  o.date_creation  AS of_date_creation,
                  o.delai_client   AS of_delai_client,
                  s.machine        AS serie_machine,
                  s.client         AS serie_client,
                  s.date_fin       AS serie_date_fin,
                  s.operateurs     AS serie_operateurs,
                  s.etiquettes     AS serie_etiquettes,
                  s.metrage_m      AS serie_metrage_m
             FROM produit_documents d
             LEFT JOIN of_imports    o ON o.id = d.of_import_id
             LEFT JOIN produit_series s ON s.no_dossier = d.no_dossier
            WHERE d.ref_produit_norm = ? AND d.statut != 'ecarte'
            ORDER BY COALESCE(d.date_document, d.importe_le) DESC, d.id DESC""",
        (ref_produit_norm,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        ops = d.get("serie_operateurs")
        if ops:
            try:
                d["serie_operateurs"] = json.loads(ops)
            except (ValueError, TypeError):
                d["serie_operateurs"] = None
        d["machine"] = d.get("serie_machine") or d.get("of_machine")
        d["client"] = d.get("serie_client")
        d["etiquettes"] = d.get("serie_etiquettes") or d.get("of_qte_etiquettes")
        out.append(d)
    return out


def date_document(conn, no_dossier: Optional[str], of_import_id: Optional[int],
                  date_fichier: Optional[str], defaut: str) -> str:
    """Meilleure date connue pour un scan, de la plus sure a la moins sure.

    Une production rattachee sait exactement quand elle s'est terminee ;
    a defaut l'OF sait quand il a ete cree ; a defaut le fichier sait quand il
    a ete scanne ; a defaut il ne reste que la date d'import, qui ne dit rien
    de l'atelier mais evite une colonne vide.
    """
    if no_dossier:
        row = conn.execute(
            "SELECT date_fin FROM produit_series WHERE no_dossier = ?", (no_dossier,)
        ).fetchone()
        if row and row["date_fin"]:
            return str(row["date_fin"])
    if of_import_id:
        row = conn.execute(
            "SELECT date_creation FROM of_imports WHERE id = ?", (of_import_id,)
        ).fetchone()
        if row and row["date_creation"]:
            return str(row["date_creation"])
    if date_fichier:
        return str(date_fichier)
    return defaut


def identite_produit(conn, ref_produit_norm: str) -> dict:
    """Identite lue sur la fiche technique la plus complete de la reference."""
    out = {"ref_produit_norm": ref_produit_norm, "designation": None, "format": None,
           "laize": None, "support": None, "nb_couleurs": None, "fiches": []}
    ft_cols = _cols(conn, "fiches_techniques")
    if "ref_produit_norm" not in ft_cols:
        return out
    champs = [c for c in ("id", "reference", "designation", "format", "laize", "support",
                          "matiere", "machine", "nb_couleurs", "conditionnement")
              if c in ft_cols]
    rows = conn.execute(
        "SELECT " + ", ".join(champs) + " FROM fiches_techniques "
        "WHERE ref_produit_norm = ? ORDER BY id",
        (ref_produit_norm,),
    ).fetchall()
    fiches = [dict(r) for r in rows]
    out["fiches"] = fiches
    for f in fiches:
        for k_src, k_dst in (("designation", "designation"), ("format", "format"),
                             ("laize", "laize"), ("support", "support"),
                             ("matiere", "support"), ("nb_couleurs", "nb_couleurs")):
            if out.get(k_dst) in (None, "") and f.get(k_src) not in (None, ""):
                out[k_dst] = f[k_src]
    return out


def resume_produit(conn, ref_produit_norm: str, user_login: Optional[str] = None,
                   exclure_dossier: Optional[str] = None) -> dict:
    """Vue complete d'une reference : identite, series, medianes, savoirs, scans."""
    series = series_produit(conn, ref_produit_norm, exclure_dossier=exclure_dossier)
    savoirs = savoirs_produit(conn, ref_produit_norm, user_login=user_login)
    documents = documents_produit(conn, ref_produit_norm)

    machines = sorted({s["machine"] for s in series if s.get("machine")})
    clients = sorted({s["client"] for s in series if s.get("client")})
    recentes = series[:5]
    medianes = {
        "calage_min": mediane([s.get("temps_calage_min") for s in recentes]),
        "prod_min": mediane([s.get("temps_prod_min") for s in recentes]),
        "arret_min": mediane([s.get("temps_arret_min") for s in recentes]),
        "nettoyage_min": mediane([s.get("temps_nettoyage_min") for s in recentes]),
        "vitesse_m_min": mediane([s.get("vitesse_m_min") for s in recentes]),
        "metrage_m": mediane([s.get("metrage_m") for s in recentes]),
        "base_series": len(recentes),
    }
    # Combien de dossiers portent cette reference, et ou ils en sont : c'est la
    # reponse a « j'en vois quatre au planning et deux ici ».
    couverture_dossiers = dossiers_reference(conn, ref_produit_norm)

    arrets: Dict[str, dict] = {}
    for s in series:
        for code, info in (s.get("arrets_par_code") or {}).items():
            acc = arrets.setdefault(code, {
                "code": code, "label": (info or {}).get("label"),
                "minutes": 0.0, "series": 0,
            })
            acc["minutes"] += float((info or {}).get("minutes") or 0)
            acc["series"] += 1
    arrets_list = sorted(arrets.values(), key=lambda a: (-a["series"], -a["minutes"]))
    for a in arrets_list:
        a["minutes"] = round(a["minutes"], 1)
        a["part_series"] = round(a["series"] / len(series), 2) if series else 0

    return {
        "ref_produit_norm": ref_produit_norm,
        "identite": identite_produit(conn, ref_produit_norm),
        "nb_series": len(series),
        "machines": machines,
        "clients": clients,
        "derniere_production": series[0]["date_fin"] if series else None,
        "medianes": medianes,
        "arrets_recurrents": arrets_list[:8],
        "series": series,
        "savoirs": savoirs,
        "documents": documents,
        "dossiers_reference": couverture_dossiers,
    }


def apercu_pour_dossier(conn, no_dossier: str, user_login: Optional[str] = None) -> dict:
    """Ce que Saisieprod affiche : y a-t-il un historique sur ce dossier ?

    `disponible` est faux des qu'il n'y a ni serie anterieure, ni savoir, ni
    scan. Le bouton ne doit alors pas exister du tout : un bouton toujours
    present qui ouvre « aucune donnee » perd sa credibilite en trois clics.
    """
    ctx = contexte_dossier(conn, no_dossier)
    ref = ctx.get("ref_produit_norm")
    # L'info prod du dossier suffit a elle seule a justifier le bouton : une
    # consigne ecrite en Tracabilite avant le lancement doit atteindre le
    # conducteur meme si la reference n'a jamais tourne.
    info = info_prod_dossier(conn, no_dossier)
    # L'historique doit etre la des l'ouverture du dossier. On materialise donc
    # a la volee les productions passees de CETTE seule reference : quelques
    # dossiers, instantane. Le rattrapage global reste un geste d'administration,
    # il n'a plus a etre lance pour qu'un conducteur voie que le produit devant
    # lui a deja tourne.
    if ref:
        assurer_series_reference(conn, ref)
    vide = {
        "disponible": bool(info), "no_dossier": (no_dossier or "").strip(),
        "ref_produit_norm": ref, "nb_series": 0, "nb_savoirs": 0, "nb_documents": 0,
        "info_prod": info,
    }
    if not ref:
        return vide
    n_series = conn.execute(
        "SELECT COUNT(*) AS n FROM produit_series WHERE ref_produit_norm=? AND no_dossier != ?",
        (ref, (no_dossier or "").strip()),
    ).fetchone()["n"]
    n_savoirs = conn.execute(
        "SELECT COUNT(*) AS n FROM produit_savoirs WHERE ref_produit_norm=? AND obsolete=0",
        (ref,),
    ).fetchone()["n"]
    n_docs = conn.execute(
        "SELECT COUNT(*) AS n FROM produit_documents WHERE ref_produit_norm=? AND statut!='ecarte'",
        (ref,),
    ).fetchone()["n"]
    return {
        "disponible": bool(n_series or n_savoirs or n_docs or info),
        "no_dossier": (no_dossier or "").strip(),
        "ref_produit_norm": ref,
        "nb_series": int(n_series or 0),
        "nb_savoirs": int(n_savoirs or 0),
        "nb_documents": int(n_docs or 0),
        "info_prod": info,
    }


def dossiers_non_materialises(conn, ref_produit_norm: str) -> List[str]:
    """Dossiers de cette reference qui ont tourne mais n'ont pas encore de serie.

    Sert a distinguer deux situations que l'utilisateur ne doit surtout pas
    confondre : « cette reference n'a jamais tourne » et « elle a tourne, mais
    le rattrapage n'a pas encore ete lance ». Repondre « aucune donnee » dans
    le second cas revient a mentir a quelqu'un qui sait qu'il a produit ce
    produit — et a lui faire douter de l'outil plutot que d'agir.
    """
    ref = (ref_produit_norm or "").strip()
    if not ref:
        return []
    pe_cols = _cols(conn, "planning_entries")
    if "ref_produit_norm" not in pe_cols:
        return []
    pd_cols = _cols(conn, "production_data")
    # La cle des saisies est `numero_of or reference` (c'est ce que posent
    # Saisieprod et le planning). Ne joindre que sur `reference` laissait
    # invisible tout dossier dont les deux valeurs different : il a produit, il
    # ne remonte nulle part, et rien ne le signale. On accepte donc les deux, et
    # on renvoie la valeur reellement portee par les saisies — c'est elle qui
    # sert de cle a `produit_series`.
    cles = ["trim(pd.no_dossier) = trim(pe.reference)"]
    if "numero_of" in pe_cols:
        cles.append("(trim(COALESCE(pe.numero_of,'')) != ''"
                    " AND trim(pd.no_dossier) = trim(pe.numero_of))")
    where_pd = "(" + " OR ".join(cles) + ") AND pd.operation_code = '89'"
    if "est_annule" in pd_cols:
        where_pd += " AND COALESCE(pd.est_annule,0) = 0"

    base = f"""SELECT DISTINCT trim(pd.no_dossier) AS no_dossier
               FROM planning_entries pe
               JOIN production_data pd ON {where_pd}
               WHERE {{cle}}
                 AND trim(pd.no_dossier) NOT IN (SELECT no_dossier FROM produit_series)
               ORDER BY 1"""
    try:
        # `norm_ref_produit` est enregistree sur chaque connexion (elle alimente
        # les triggers). L'inclure rattrape les dossiers dont la colonne
        # normalisee est restee vide — sinon un backfill jamais lance donne le
        # meme resultat qu'une reference qui n'a jamais tourne.
        rows = conn.execute(
            base.format(cle="(pe.ref_produit_norm = ? OR norm_ref_produit(pe.ref_produit) = ?)"),
            (ref, ref),
        ).fetchall()
    except Exception:
        rows = conn.execute(base.format(cle="pe.ref_produit_norm = ?"), (ref,)).fetchall()
    return [r["no_dossier"] for r in rows]


def assurer_series_reference(conn, ref_produit_norm: str, plafond: int = 40) -> int:
    """Materialise les series manquantes d'UNE reference, silencieusement.

    Le rattrapage global demande un compte superadmin et plusieurs minutes : le
    demander a un conducteur pour qu'il voie l'historique du produit qu'il monte
    revient a lui fermer la porte. Ici on ne traite que les dossiers de la
    reference affichee, ils se comptent sur les doigts d'une main.

    `plafond` borne le travail fait dans une requete d'affichage : au-dela, le
    reste se materialise a l'ouverture suivante. Best-effort de bout en bout —
    un echec de materialisation ne doit jamais empecher l'ecran de s'afficher.
    """
    try:
        manquants = dossiers_non_materialises(conn, ref_produit_norm)
    except Exception:
        manquants = []
    # Series figees avant que le nettoyage devienne un poste a part (26/08/2026) :
    # leur temps de calage porte encore le code 67. La colonne vide les designe,
    # et les rejouer suffit a les remettre d'aplomb — sans rattrapage global.
    try:
        if "temps_nettoyage_min" in _cols(conn, "produit_series"):
            manquants += [
                r["no_dossier"] for r in conn.execute(
                    "SELECT no_dossier FROM produit_series "
                    "WHERE ref_produit_norm = ? AND temps_nettoyage_min IS NULL "
                    "ORDER BY COALESCE(date_fin, date_debut) DESC",
                    (ref_produit_norm,),
                ).fetchall()
            ]
    except Exception:
        pass
    if not manquants:
        return 0
    faits = 0
    for no_dossier in manquants[:max(1, int(plafond))]:
        try:
            if materialiser_serie(conn, no_dossier, cloture_par="rattrapage"):
                faits += 1
        except Exception:
            continue
    return faits


def dossiers_reference(conn, ref_produit_norm: str) -> dict:
    """Tous les dossiers du planning portant cette reference, et ou ils en sont.

    La fiche ne liste que les productions terminees, et c'est normal : une
    serie n'existe qu'a la cloture. Mais quelqu'un qui voit quatre dossiers de
    la reference au planning et deux lignes ici en conclut que l'outil perd des
    donnees. La difference se dit, elle ne se devine pas :

    - `produit`  : le dossier a une serie, il est dans la liste ci-dessous
    - `en_cours` : il a des saisies mais pas encore de cloture (code 89)
    - `a_venir`  : il est au planning, il n'a pas encore tourne
    """
    ref = (ref_produit_norm or "").strip()
    vide = {"total": 0, "produits": 0, "en_cours": 0, "a_venir": 0, "dossiers": []}
    if not ref:
        return vide
    pe_cols = _cols(conn, "planning_entries")
    if not pe_cols:
        return vide

    # La cle d'un dossier dans les saisies est tantot sa reference, tantot son
    # numero d'OF. On teste les deux et on retient celle qui porte reellement
    # quelque chose, plutot que d'en preferer une a l'aveugle : prendre l'OF
    # par principe faisait passer pour « jamais produit » un dossier dont la
    # serie etait rangee sous sa reference.
    a_of = "numero_of" in pe_cols
    col_of = "trim(COALESCE(pe.numero_of,''))" if a_of else "''"
    pd_cols = _cols(conn, "production_data")
    filtre_annule = " AND COALESCE(pd.est_annule,0)=0" if "est_annule" in pd_cols else ""

    def _exists_serie(cle):
        return f"EXISTS(SELECT 1 FROM produit_series ps WHERE ps.no_dossier = {cle} AND {cle} != '')"

    def _exists_saisie(cle):
        return (f"EXISTS(SELECT 1 FROM production_data pd WHERE trim(pd.no_dossier) = {cle}"
                f" AND {cle} NOT IN ('','0'){filtre_annule})")

    sql = f"""
        SELECT trim(pe.reference) AS reference,
               {col_of} AS numero_of,
               pe.statut AS statut,
               m.nom AS machine,
               {_exists_serie('trim(pe.reference)')} AS serie_ref,
               {_exists_serie(col_of)} AS serie_of,
               {_exists_saisie('trim(pe.reference)')} AS saisie_ref,
               {_exists_saisie(col_of)} AS saisie_of
          FROM planning_entries pe
          LEFT JOIN machines m ON m.id = pe.machine_id
         WHERE {{filtre}}
         ORDER BY pe.id DESC
    """
    try:
        rows = conn.execute(
            sql.format(filtre="(pe.ref_produit_norm = ? OR norm_ref_produit(pe.ref_produit) = ?)"),
            (ref, ref),
        ).fetchall()
    except Exception:
        try:
            rows = conn.execute(sql.format(filtre="pe.ref_produit_norm = ?"), (ref,)).fetchall()
        except Exception:
            return vide

    out = {"total": 0, "produits": 0, "en_cours": 0, "a_venir": 0, "dossiers": []}
    compteur = {"produit": "produits", "en_cours": "en_cours", "a_venir": "a_venir"}
    vus = set()
    for r in rows:
        d = dict(r)
        r_ref = (d.get("reference") or "").strip()
        r_of = (d.get("numero_of") or "").strip()
        if d.get("serie_of"):
            cle, etat = r_of, "produit"
        elif d.get("serie_ref"):
            cle, etat = r_ref, "produit"
        elif d.get("saisie_of"):
            cle, etat = r_of, "en_cours"
        elif d.get("saisie_ref"):
            cle, etat = r_ref, "en_cours"
        else:
            cle, etat = (r_of or r_ref), "a_venir"
        if not cle or cle in vus:
            continue
        vus.add(cle)
        out["total"] += 1
        out[compteur[etat]] += 1
        out["dossiers"].append({
            "no_dossier": cle, "reference": r_ref, "numero_of": r_of or None,
            "statut": d.get("statut"), "machine": d.get("machine"), "etat": etat,
        })
    return out


def taux_rattachement(conn) -> dict:
    """Part des dossiers termines rattachables a une reference produit.

    C'est l'indicateur qui dit si la memoire produit dit la verite. Une
    memoire alimentee par 60 % des dossiers est une memoire qui ment, et
    cette derive doit se voir sans ouvrir la base.
    """
    pd_cols = _cols(conn, "production_data")
    where = "operation_code='89' AND trim(COALESCE(no_dossier,'')) NOT IN ('','0')"
    if "est_annule" in pd_cols:
        where += " AND COALESCE(est_annule,0)=0"
    total = conn.execute(
        f"SELECT COUNT(DISTINCT trim(no_dossier)) AS n FROM production_data WHERE {where}"
    ).fetchone()["n"] or 0
    rattaches = conn.execute("SELECT COUNT(*) AS n FROM produit_series").fetchone()["n"] or 0

    par_mois = [dict(r) for r in conn.execute(
        f"""SELECT substr(date_operation,1,7) AS mois,
                   COUNT(DISTINCT trim(no_dossier)) AS dossiers
            FROM production_data WHERE {where}
            GROUP BY mois ORDER BY mois DESC LIMIT 18"""
    ).fetchall()]
    for m in par_mois:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM produit_series WHERE substr(COALESCE(date_fin,date_debut),1,7)=?",
            (m["mois"],),
        ).fetchone()
        m["series"] = int(row["n"] or 0)

    multi = conn.execute(
        """SELECT COUNT(*) AS n FROM (
               SELECT ref_produit_norm FROM produit_series
               GROUP BY ref_produit_norm HAVING COUNT(*) >= 2)"""
    ).fetchone()["n"] or 0
    refs = conn.execute(
        "SELECT COUNT(DISTINCT ref_produit_norm) AS n FROM produit_series"
    ).fetchone()["n"] or 0

    return {
        "dossiers_termines": int(total),
        "series_materialisees": int(rattaches),
        "taux": round(rattaches / total, 3) if total else 0.0,
        "references": int(refs),
        "references_multi_series": int(multi),
        "par_mois": par_mois,
    }
