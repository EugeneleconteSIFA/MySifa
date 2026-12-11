"""SIFA — Saisies v0.8 — commentaire + métrages"""
import json
import sqlite3
import io
import pandas as pd
from datetime import datetime
from app.services import machines_type as _mtype
from typing import Optional, List
from fastapi import APIRouter, Request, HTTPException, Query
from fastapi.responses import StreamingResponse
from database import get_db, parse_french_number, parse_datetime
from config import classify_operation
from services.auth_service import get_current_user, is_admin, is_fabrication, can_view_all_prod
from services.prod_machine_filter import append_machine_filter

router = APIRouter()

_FICTIF_PREFIX = "FICTIF:"


def _is_fictif_dossier(no_dossier: Optional[str]) -> bool:
    return (no_dossier or "").strip().upper().startswith(_FICTIF_PREFIX)


def _normalize_fictif_no_dossier(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        raise HTTPException(status_code=400, detail="Dossier fictif requis")
    if s.upper().startswith(_FICTIF_PREFIX):
        s = s[len(_FICTIF_PREFIX) :].strip()
    if not s:
        raise HTTPException(status_code=400, detail="Dossier fictif invalide")
    return _FICTIF_PREFIX + s


def _fictif_of_display(no_dossier: str) -> str:
    ref = (no_dossier or "").strip()
    if _is_fictif_dossier(ref):
        return ref[len(_FICTIF_PREFIX) :].strip()
    return ref


def _resolve_target_dossier_meta(conn, to_ref: str) -> dict:
    """Métadonnées du dossier cible (planning prioritaire, sinon ref brute)."""
    ref = (to_ref or "").strip()
    if not ref:
        raise HTTPException(status_code=400, detail="Dossier cible requis")
    if _is_fictif_dossier(ref):
        raise HTTPException(status_code=400, detail="Le dossier cible ne peut pas être fictif")

    row = conn.execute(
        """SELECT reference, numero_of, client, description, statut
           FROM planning_entries
           WHERE TRIM(COALESCE(numero_of,'')) = TRIM(?)
              OR TRIM(COALESCE(reference,'')) = TRIM(?)
           ORDER BY CASE statut WHEN 'en_cours' THEN 0 WHEN 'attente' THEN 1 ELSE 2 END, id DESC
           LIMIT 1""",
        (ref, ref),
    ).fetchone()
    if row:
        nd = (row["numero_of"] or row["reference"] or ref).strip()
        return {
            "no_dossier": nd,
            "client": (row["client"] or "").strip(),
            "designation": (row["description"] or "").strip(),
            "planning_reference": (row["reference"] or "").strip(),
            "planning_statut": row["statut"],
        }

    prod = conn.execute(
        """SELECT no_dossier, client, designation FROM production_data
           WHERE TRIM(no_dossier) = TRIM(?)
           LIMIT 1""",
        (ref,),
    ).fetchone()
    if prod:
        return {
            "no_dossier": (prod["no_dossier"] or ref).strip(),
            "client": (prod["client"] or "").strip(),
            "designation": (prod["designation"] or "").strip(),
            "planning_reference": None,
            "planning_statut": None,
        }

    return {"no_dossier": ref, "client": "", "designation": "", "planning_reference": None, "planning_statut": None}


# Filtre SQL : exclure les saisies "personnelles/dossier" (01 Début, 89 Fin,
# 86 Arrivée, 87 Départ) quand la machine est Repiquage. Ces saisies n'ont pas
# de sens pour l'atelier Repiquage qui utilise un comptage par cartons.
_REPIQUAGE_HIDE_CODES = ("01", "89", "86", "87")
def _repiquage_hide_filter() -> str:
    # Postes de type « repiquage » (machines.type), plus leur nom.
    return ("NOT (operation_code IN ('01','89','86','87') AND "
            + _mtype.sql_nom_repiquage_global("machine") + ")")


def normalize_date_operation(val):
    dt = parse_datetime(val)
    return dt.strftime('%Y-%m-%dT%H:%M:%S') if dt else val


def _operateur_affiche(operateur_lie, *repli) -> str:
    """Libellé opérateur d'une ligne qui ne vient pas de production_data.

    Les saisies de production portent le libellé opérateur (« 907 - DENIS
    Alan »), les alertes et mouvements de stock le nom du compte (« Alan
    Denis ») : la même personne apparaissait sous deux noms dans la liste.
    Le compte lié à un opérateur donne le libellé de production ; sans lien,
    on garde le nom du compte plutôt que d'inventer un format.
    """
    lie = (operateur_lie or "").strip()
    if lie:
        return lie
    for v in repli:
        s = (v or "").strip()
        if s:
            return s
    return ""


def _completer_clients(conn, rows: list) -> None:
    """Renseigne le client des lignes qui ont un dossier mais pas de client.

    Les acks d'alertes n'en portent jamais, les mouvements matière rarement,
    et certaines saisies de reprise non plus. Le planning fait foi ; à défaut,
    la dernière saisie de production du même dossier qui en a un.
    """
    manquants = {
        str(r.get("no_dossier") or "").strip()
        for r in rows
        if str(r.get("no_dossier") or "").strip() and not str(r.get("client") or "").strip()
    }
    if not manquants:
        return
    trouves: dict = {}
    refs = sorted(manquants)
    for i in range(0, len(refs), 400):
        lot = refs[i:i + 400]
        ph = ",".join("?" * len(lot))
        for r in conn.execute(
            f"""SELECT TRIM(COALESCE(reference,'')) AS ref,
                       TRIM(COALESCE(numero_of,'')) AS nof,
                       TRIM(client) AS client
                  FROM planning_entries
                 WHERE TRIM(COALESCE(client,'')) <> ''
                   AND (TRIM(COALESCE(reference,'')) IN ({ph})
                        OR TRIM(COALESCE(numero_of,'')) IN ({ph}))
                 ORDER BY id DESC""",
            lot + lot,
        ).fetchall():
            for k in (r["ref"], r["nof"]):
                if k in manquants and k not in trouves:
                    trouves[k] = r["client"]
    reste = [k for k in refs if k not in trouves]
    for i in range(0, len(reste), 400):
        lot = reste[i:i + 400]
        ph = ",".join("?" * len(lot))
        for r in conn.execute(
            f"""SELECT TRIM(no_dossier) AS nd, TRIM(client) AS client
                  FROM production_data
                 WHERE TRIM(COALESCE(client,'')) <> ''
                   AND TRIM(no_dossier) IN ({ph})
                 ORDER BY id DESC""",
            lot,
        ).fetchall():
            if r["nd"] not in trouves:
                trouves[r["nd"]] = r["client"]
    for r in rows:
        nd = str(r.get("no_dossier") or "").strip()
        if nd and not str(r.get("client") or "").strip() and nd in trouves:
            r["client"] = trouves[nd]


# ─────────────────────────────────────────────────────────────────────────
# v2.3.39 : les alertes de maintenance validées par les opérateurs (via le
# bouton Valider de MysifaAlerts) apparaissent aussi dans l'historique des
# Saisies de MyProd. Exclusions : les auto-close (comment "Fermée auto…")
# et les esquives (dismissed=1). Seules les vraies validations manuelles
# remontent — cohérent avec l'onglet "Historique des alertes" côté
# Maintenance quand le toggle "Fermetures auto" est OFF.
# ─────────────────────────────────────────────────────────────────────────
def _fetch_alert_acks_as_saisies(
    conn,
    date_from: Optional[str],
    date_to: Optional[str],
    operateurs: List[str],
    dossiers: List[str],
    machines: List[str],
):
    """Retourne les acks d'alertes validées formatés comme des saisies pour la
    timeline unifiée. Ne renvoie que les acks non-dismissed et non-auto-close.
    Chaque ligne porte `kind='alert_ack'` + un id string `ack-<n>` (les vraies
    saisies gardent leur id numérique)."""
    where = ["1=1"]
    params: list = []
    # Exclusions : auto-close (backend) + esquive (bouton dismiss)
    #
    # v2.6.0 : le filtre ne testait que la forme ACCENTUEE « Fermée auto », alors
    # que _auto_ack_periodic_alerts_on_arret() ecrit « Fermee auto » SANS accent
    # (cf. app/routers/settings.py). Aucune fermeture automatique n'etait donc
    # exclue : elles remontaient toutes dans la liste des saisies de MyProd,
    # melangees aux vraies validations d'operateur.
    # On teste desormais les deux orthographes, avec TRIM pour les espaces de
    # tete -- meme tolerance que ctrlIsAutoClose() cote Maintenance, qui utilise
    # /^\s*Ferm[eé]e\s+auto\b/i et n'a jamais eu le probleme.
    where.append("COALESCE(a.dismissed, 0) = 0")
    where.append("TRIM(COALESCE(a.comment, '')) NOT LIKE 'Fermée auto%'")
    where.append("TRIM(COALESCE(a.comment, '')) NOT LIKE 'Fermee auto%'")
    if date_from:
        where.append("a.ack_at >= ?"); params.append(date_from)
    if date_to:
        where.append("a.ack_at <= ?"); params.append(date_to + 'T23:59:59')
    if operateurs:
        # Le filtre opérateur de l'écran porte le libellé de production_data
        # (« 907 - DENIS Alan ») ; l'ack stocke le nom du compte (« Alan Denis »).
        # On accepte les deux pour que filtrer un opérateur ramène aussi ses alertes.
        # Placeholders ecrits en ligne (pas via une variable `ph`) : c'est la
        # forme que tests/test_sql_where_dynamique.py reconnait comme sure.
        where.append(
            f"(a.user_nom IN ({','.join('?' * len(operateurs))}) "
            f"OR u.operateur_lie IN ({','.join('?' * len(operateurs))}))"
        )
        params.extend(operateurs); params.extend(operateurs)
    if dossiers:
        where.append(f"a.no_dossier IN ({','.join('?'*len(dossiers))})")
        params.extend(dossiers)
    if machines:
        where.append(f"a.machine IN ({','.join('?'*len(machines))})")
        params.extend(machines)
    wc = " AND ".join(where)
    rows = conn.execute(
        f"""SELECT
              a.id AS ack_id,
              a.alert_id,
              a.user_id,
              a.user_nom,
              a.machine,
              a.no_dossier,
              a.ack_at,
              a.responses,
              a.comment,
              a.questionnaire,
              m.nom AS alert_nom,
              m.params AS alert_params,
              u.operateur_lie AS user_operateur_lie
            FROM maintenance_alert_acks a
            LEFT JOIN maintenance_alerts m ON m.id = a.alert_id
            LEFT JOIN users u ON u.id = a.user_id
            WHERE {wc}
            ORDER BY a.ack_at ASC, a.id ASC""",
        params,
    ).fetchall()

    from app.services.alertes_questionnaire import items_de_params, pour_affichage
    from app.services.alertes_statistiques import resume_validation
    out: list = []
    for r in rows:
        d = dict(r)
        try:
            resp = json.loads(d.get("responses") or "{}")
        except (TypeError, ValueError):
            resp = {}
        _items_aff, _resp_aff = pour_affichage(
            resp if isinstance(resp, dict) else {}, d.get("questionnaire"),
            items_de_params(d.get("alert_params")))
        # Résumé lisible (11/12/2026) : verdict, défauts, mesures, puis le
        # commentaire libre. Le détail question par question reste dans la
        # fenêtre de la ligne.
        resume = resume_validation(_items_aff, _resp_aff)
        raw_cmt = (d.get("comment") or "").strip()
        morceaux = ["Non conforme : " + ", ".join(resume["defauts"])
                    if resume["defauts"] else "Conforme"]
        morceaux += resume["mesures"]
        if raw_cmt:
            morceaux.append(f"« {raw_cmt} »")
        base_cmt = " · ".join(morceaux)
        # Label opération = "Alerte : <nom>" pour rester factuel dans la colonne Opération
        nom_alerte = (d.get("alert_nom") or "").strip() or "Alerte"
        operateur_ack = _operateur_affiche(d.get("user_operateur_lie"), d.get("user_nom"))
        out.append({
            "id": f"ack-{d['ack_id']}",
            "ack_id": int(d["ack_id"]),
            "alert_id": d.get("alert_id"),
            "kind": "alert_ack",
            "date_operation": d.get("ack_at") or "",
            "operation": f"Alerte : {nom_alerte}",
            "operation_code": "",
            "operation_severity": None,
            "operation_category": "alert",
            "operateur": operateur_ack,
            "operateur_nom": d.get("user_nom") or "",
            "machine": d.get("machine") or "",
            "no_dossier": d.get("no_dossier") or "",
            "client": "",
            "designation": "",
            "commentaire": base_cmt,
            "quantite_a_traiter": None,
            "quantite_traitee": None,
            "metrage_prevu": None,
            "metrage_reel": None,
            "metrage_total_debut": None,
            "metrage_total_fin": None,
            "duree_min": None,
            "service": "maintenance",
            "est_manuel": False,
            "modifie_par": None,
            "modifie_le": None,
            "modifie_note": None,
            # Payload nécessaire au modal détail côté client
            "_alert_nom": nom_alerte,
            # Questions actuelles, puis celles retirées depuis la validation :
            # chaque réponse s'affiche sous la question à laquelle
            # l'opérateur a répondu (app/services/alertes_questionnaire.py).
            "_alert_params": json.dumps({"checklist": {"items": _items_aff}}, ensure_ascii=False),
            "_alert_responses": json.dumps(_resp_aff, ensure_ascii=False),
            "_alert_comment": raw_cmt,
            "_alert_verdict": resume["verdict"],
            "_alert_defauts": resume["defauts"],
            "_alert_mesures": resume["mesures"],
        })
    return out


@router.get("/api/saisies")
def list_saisies(
    request: Request,
    operateur: Optional[List[str]] = Query(default=None),
    no_dossier: Optional[List[str]] = Query(default=None),
    machine: Optional[List[str]] = Query(default=None),
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    limit: int = 500, offset: int = 0,
):
    user = get_current_user(request)
    # Pour fabrication: utiliser nom si operateur_lie n'est pas défini
    user_operateur = user.get("operateur_lie") or user.get("nom") or ""
    operateurs = [o for o in (operateur or []) if o]
    dossiers   = [d for d in (no_dossier or []) if d]
    machines   = [m for m in (machine or []) if m]

    where, params = ["1=1"], []
    # Toujours masquer les saisies obsoletes sur la machine Repiquage
    # (Debut/Fin de production, Arrivee/Depart personnel).
    where.append(_repiquage_hide_filter())
    if can_view_all_prod(user):
        if operateurs:
            where.append(f"operateur IN ({','.join('?'*len(operateurs))})")
            params.extend(operateurs)
        if dossiers:
            where.append(f"no_dossier IN ({','.join('?'*len(dossiers))})")
            params.extend(dossiers)
    else:
        # Pour fabrication: filtrer par operateur_lie ou nom utilisateur
        if user_operateur:
            where.append("operateur = ?"); params.append(user_operateur)
        else:
            where.append("1=0")
    if date_from: where.append("date_operation >= ?"); params.append(date_from)
    if date_to:   where.append("date_operation <= ?"); params.append(date_to+'T23:59:59')

    with get_db() as conn:
        if machines:
            append_machine_filter(where, params, conn, machines)
        wc = " AND ".join(where)
        total = conn.execute(f"SELECT COUNT(*) as c FROM production_data WHERE {wc}", params).fetchone()["c"]
        rows  = conn.execute(
            f"""SELECT id,import_id,operateur,date_operation,operation,operation_code,
                       operation_severity,operation_category,machine,no_dossier,client,designation,
                       quantite_a_traiter,quantite_traitee,metrage_prevu,metrage_reel,
                       metrage_total_debut,metrage_total_fin,metrage_compteur,
                       commentaire,service,est_manuel,modifie_par,modifie_le,modifie_note,
                       COALESCE(est_annule,0) AS est_annule,annule_le,annule_par,annule_motif,
                       fin_dossier
                FROM production_data WHERE {wc}
                ORDER BY date_operation ASC, id ASC LIMIT ? OFFSET ?""",
            params + [limit, offset]
        ).fetchall()
    # --- Mouvements stock EP/SP/EM/SM avec no_dossier ---------------------
    stock_rows: list = []
    try:
        with get_db() as conn2:
            stock_rows = _fetch_stock_saisies_saisies(
                conn2,
                date_from=date_from,
                date_to=date_to,
                operateurs=operateurs if can_view_all_prod(user) else ([user_operateur] if user_operateur else []),
                user_email=(user.get("email") or None) if not can_view_all_prod(user) else None,
                user_id=(user.get("id")) if not can_view_all_prod(user) else None,
                dossiers=dossiers if can_view_all_prod(user) else None,
                machines=machines if can_view_all_prod(user) else None,
            )
    except Exception:
        # Ne pas casser /api/saisies si le join stock echoue -- degradation gracieuse.
        stock_rows = []

    rows_out = [dict(r) for r in rows]
    # Un code de changement d'outil porte son propre compteur ; une autre
    # ligne de calage n'en porte pas (_ligne_du_compteur) — l'écran de
    # correction en a besoin pour savoir quel relevé il montre.
    try:
        from app.services.outils import codes_par_type
        with get_db() as conn3:
            codes_outil = set(codes_par_type(conn3))
    except Exception:
        codes_outil = set()
    for r in rows_out:
        r["kind"] = "prod"
        r["changement_outil"] = str(r.get("operation_code") or "").strip() in codes_outil
    rows_out.extend(stock_rows)
    # v2.3.39 : merge des alertes validées comme des saisies. Mêmes filtres
    # (operateur = user_nom, machine, no_dossier, dates). Non-admin ne voit
    # que ses propres validations (user_nom = son operateur/nom).
    alert_acks: list = []
    try:
        with get_db() as conn3:
            if can_view_all_prod(user):
                ack_operateurs = operateurs
                ack_dossiers = dossiers
                ack_machines = machines
            else:
                # Fabrication : uniquement mes propres validations. La colonne
                # user_nom stocke soit le nom d'affichage soit l'email — on
                # essaie les deux pour être robuste.
                ack_operateurs = [x for x in [
                    (user.get("nom") or "").strip(),
                    (user.get("email") or "").strip(),
                    (user.get("operateur_lie") or "").strip(),
                ] if x]
                if not ack_operateurs:
                    ack_operateurs = ["__none__"]  # force zero result
                ack_dossiers = []
                ack_machines = []
            alert_acks = _fetch_alert_acks_as_saisies(
                conn3,
                date_from=date_from,
                date_to=date_to,
                operateurs=ack_operateurs,
                dossiers=ack_dossiers,
                machines=ack_machines,
            )
    except Exception:
        # Ne jamais casser /api/saisies si le join alertes échoue.
        alert_acks = []
    rows_out.extend(alert_acks)
    try:
        with get_db() as conn4:
            _completer_clients(conn4, rows_out)
    except Exception:
        pass  # le client est un confort de lecture, jamais une raison d'échouer
    # Retri final : date_operation ASC. On ne caste plus id en int car les
    # acks portent un id string ("ack-42").
    def _id_key(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return 10**12  # les strings passent après les numériques à date égale
    rows_out.sort(key=lambda r: ((r.get("date_operation") or ""), str(r.get("kind") or ""), _id_key(r.get("id"))))

    return {"total": total + len(stock_rows) + len(alert_acks), "rows": rows_out}


# ----------------------------------------------------------------------------
# Timeline unifiee : mouvements MyStock EP/SP/EM/SM rattaches a un dossier
# ----------------------------------------------------------------------------

_STOCK_LABELS_S = {
    "EP": "Entree Z1",
    "SP": "Sortie produit fini",
    "EM": "Entree matiere",
    "SM": "Sortie matiere",
}


def _normalize_stock_pf_row(r: dict) -> Optional[dict]:
    tm = (r.get("type_mouvement") or "").strip()
    code = "EP" if tm == "entree" else ("SP" if tm == "sortie" else None)
    if not code:
        return None
    return {
        "id": r["id"],
        "kind": "stock_pf",
        "operateur": _operateur_affiche(r.get("created_by_operateur_lie"), r.get("created_by_name"), r.get("created_by")),
        "operateur_nom": r.get("created_by_name") or "",
        "date_operation": r.get("created_at") or "",
        "operation": _STOCK_LABELS_S[code],
        "operation_code": code,
        "operation_severity": "info",
        "operation_category": "stock_pf",
        "machine": r.get("pe_machine") or "",
        "no_dossier": r.get("no_dossier") or "",
        "client": r.get("pe_client") or "",
        "designation": r.get("pe_description") or "",
        "quantite_traitee": r.get("quantite"),
        "quantite_a_traiter": None,
        "quantite_avant": r.get("quantite_avant"),
        "quantite_apres": r.get("quantite_apres"),
        "emplacement": r.get("emplacement") or "",
        "produit_id": r.get("produit_id"),
        "produit_reference": r.get("produit_reference") or "",
        "produit_designation": r.get("produit_designation") or "",
        "note": r.get("note") or "",
        "commentaire": r.get("note") or "",
        "service": "fabrication",
    }


def _normalize_stock_mp_row(r: dict) -> Optional[dict]:
    tm = (r.get("type_mouvement") or "").strip()
    code = "EM" if tm == "entree" else ("SM" if tm == "sortie" else None)
    if not code:
        return None
    return {
        "id": r["id"],
        "kind": "stock_mp",
        "operateur": _operateur_affiche(r.get("created_by_operateur_lie"), r.get("created_by_name"), r.get("created_by_email")),
        "operateur_nom": r.get("created_by_name") or "",
        "date_operation": r.get("created_at") or "",
        "operation": _STOCK_LABELS_S[code],
        "operation_code": code,
        "operation_severity": "info",
        "operation_category": "stock_mp",
        "machine": r.get("machine") or "",
        "no_dossier": r.get("no_dossier") or "",
        "client": r.get("client") or "",
        "designation": r.get("designation") or "",
        "quantite_traitee": r.get("quantite"),
        "quantite_a_traiter": None,
        "quantite_avant": r.get("quantite_avant"),
        "quantite_apres": r.get("quantite_apres"),
        "emplacement_source": r.get("emplacement_source") or "",
        "emplacement_dest": r.get("emplacement_dest") or "",
        "matiere_id": r.get("matiere_id"),
        "matiere_reference": r.get("matiere_reference") or "",
        "matiere_designation": r.get("matiere_designation") or "",
        "ref_bl": r.get("ref_bl") or "",
        "laize_id": r.get("laize_id"),
        "note": r.get("note") or "",
        "commentaire": r.get("note") or "",
        "service": "fabrication",
    }


def _fetch_stock_saisies_saisies(
    conn,
    *,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    operateurs: Optional[list] = None,
    dossiers: Optional[list] = None,
    machines: Optional[list] = None,
    user_email: Optional[str] = None,
    user_id: Optional[int] = None,
    limit: int = 500,
) -> list:
    """Retourne les mouvements stock EP/SP/EM/SM eligibles pour /api/saisies.
    Filtres facultatifs : plage date, operateurs, dossiers, machines.
    """
    result: list = []

    # -- PF (mouvements_stock) -------------------------------------------------
    pf_where = ["ms.no_dossier IS NOT NULL", "trim(ms.no_dossier) != ''"]
    pf_args: list = []
    if date_from:
        pf_where.append("ms.created_at >= ?"); pf_args.append(date_from)
    if date_to:
        pf_where.append("ms.created_at <= ?"); pf_args.append(date_to + "T23:59:59")
    if user_email:
        pf_where.append("LOWER(TRIM(COALESCE(ms.created_by,''))) = LOWER(TRIM(?))")
        pf_args.append(user_email)
    if operateurs:
        # Filtre par nom operateur -> jointure users pour matcher created_by (email)
        ops = [o for o in operateurs if o]
        if ops:
            ph = ",".join("?" * len(ops))
            pf_where.append(
                f"EXISTS (SELECT 1 FROM users u2 WHERE LOWER(TRIM(u2.email)) = LOWER(TRIM(ms.created_by)) "
                f"AND (u2.operateur_lie IN ({ph}) OR u2.nom IN ({ph})))"
            )
            pf_args.extend(ops); pf_args.extend(ops)
    if dossiers:
        ph = ",".join("?" * len(dossiers))
        pf_where.append(f"ms.no_dossier IN ({ph})")
        pf_args.extend(dossiers)
    if machines:
        ph = ",".join("?" * len(machines))
        pf_where.append(f"m.nom IN ({ph})")
        pf_args.extend(machines)

    pf_sql = f"""
        SELECT
          ms.id, ms.produit_id, ms.emplacement, ms.type_mouvement, ms.quantite,
          ms.quantite_avant, ms.quantite_apres, ms.note, ms.created_at,
          ms.created_by,
          COALESCE(NULLIF(TRIM(ms.created_by_name),''), u.nom) AS created_by_name,
          u.operateur_lie AS created_by_operateur_lie,
          ms.no_dossier,
          p.reference AS produit_reference,
          p.designation AS produit_designation,
          pe.client AS pe_client,
          pe.description AS pe_description,
          m.nom AS pe_machine
        FROM mouvements_stock ms
        LEFT JOIN produits p ON p.id = ms.produit_id
        LEFT JOIN planning_entries pe ON trim(pe.reference) = trim(ms.no_dossier)
        LEFT JOIN machines m ON m.id = pe.machine_id
        LEFT JOIN users u ON LOWER(TRIM(u.email)) = LOWER(TRIM(COALESCE(ms.created_by,'')))
        WHERE {" AND ".join(pf_where)}
        ORDER BY ms.created_at DESC
        LIMIT ?
    """
    for r in conn.execute(pf_sql, pf_args + [limit]).fetchall():
        norm = _normalize_stock_pf_row(dict(r))
        if norm:
            result.append(norm)

    # -- MP (mp_mouvements) ----------------------------------------------------
    mp_where = ["mm.no_dossier IS NOT NULL", "trim(mm.no_dossier) != ''"]
    mp_args: list = []
    if date_from:
        mp_where.append("mm.created_at >= ?"); mp_args.append(date_from)
    if date_to:
        mp_where.append("mm.created_at <= ?"); mp_args.append(date_to + "T23:59:59")
    if user_id is not None:
        try:
            mp_where.append("mm.created_by = ?"); mp_args.append(int(user_id))
        except (TypeError, ValueError):
            pass
    if operateurs:
        ops = [o for o in operateurs if o]
        if ops:
            ph = ",".join("?" * len(ops))
            mp_where.append(
                f"EXISTS (SELECT 1 FROM users u3 WHERE u3.id = mm.created_by "
                f"AND (u3.operateur_lie IN ({ph}) OR u3.nom IN ({ph})))"
            )
            mp_args.extend(ops); mp_args.extend(ops)
    if dossiers:
        ph = ",".join("?" * len(dossiers))
        mp_where.append(f"mm.no_dossier IN ({ph})")
        mp_args.extend(dossiers)
    if machines:
        ph = ",".join("?" * len(machines))
        mp_where.append(f"mm.machine IN ({ph})")
        mp_args.extend(machines)

    mp_sql = f"""
        SELECT
          mm.id, mm.matiere_id, mm.type_mouvement, mm.quantite,
          mm.quantite_avant, mm.quantite_apres, mm.ref_bl, mm.note,
          mm.emplacement_source, mm.emplacement_dest,
          mm.created_at, mm.created_by,
          COALESCE(NULLIF(TRIM(mm.created_by_name),''), u.nom) AS created_by_name,
          mm.no_dossier, mm.machine, mm.client, mm.designation, mm.laize_id,
          mp.reference AS matiere_reference,
          mp.designation AS matiere_designation,
          u.email AS created_by_email,
          u.operateur_lie AS created_by_operateur_lie
        FROM mp_mouvements mm
        LEFT JOIN matieres_premieres mp ON mp.id = mm.matiere_id
        LEFT JOIN users u ON u.id = mm.created_by
        WHERE {" AND ".join(mp_where)}
        ORDER BY mm.created_at DESC
        LIMIT ?
    """
    for r in conn.execute(mp_sql, mp_args + [limit]).fetchall():
        norm = _normalize_stock_mp_row(dict(r))
        if norm:
            result.append(norm)

    return result


@router.get("/api/saisies/reassign/fictif-sources")
def list_fictif_dossier_sources(request: Request):
    """Dossiers fictifs (FICTIF:…) présents dans les saisies."""
    user = get_current_user(request)
    if is_fabrication(user):
        raise HTTPException(status_code=403, detail="Action réservée aux administrateurs")
    with get_db() as conn:
        rows = conn.execute(
            """SELECT no_dossier, COUNT(*) AS nb_saisies
               FROM production_data
               WHERE no_dossier IS NOT NULL AND TRIM(no_dossier) != ''
                 AND UPPER(no_dossier) LIKE 'FICTIF:%'
               GROUP BY no_dossier
               ORDER BY no_dossier"""
        ).fetchall()
    out = []
    for r in rows:
        nd = str(r["no_dossier"] or "").strip()
        if not nd:
            continue
        out.append(
            {
                "no_dossier": nd,
                "of_display": _fictif_of_display(nd),
                "nb_saisies": int(r["nb_saisies"] or 0),
            }
        )
    return out


@router.get("/api/saisies/reassign/target-dossiers")
def suggest_target_dossiers(request: Request, q: str = "", limit: int = 20):
    """Suggestions de dossiers réels (planning + production), hors FICTIF:."""
    user = get_current_user(request)
    if is_fabrication(user):
        raise HTTPException(status_code=403, detail="Action réservée aux administrateurs")
    qn = (q or "").strip()
    try:
        lim = max(1, min(int(limit), 50))
    except Exception:
        lim = 20
    like = f"%{qn}%"
    seen: set[str] = set()
    out: list[dict] = []

    with get_db() as conn:
        # La référence produit (« 1183/0030 ») est souvent ce que porte le
        # dossier fictif : l'opérateur connaissait le produit, pas le dossier.
        pe_cols = {r[1] for r in conn.execute("PRAGMA table_info(planning_entries)").fetchall()}
        ref_produit = "COALESCE(ref_produit,'')" if "ref_produit" in pe_cols else "''"
        if qn:
            plan_rows = conn.execute(
                f"""SELECT reference, numero_of, client, description, statut,
                          {ref_produit} AS ref_produit
                   FROM planning_entries
                   WHERE TRIM(COALESCE(reference,'')) != ''
                     AND (
                       LOWER(reference) LIKE LOWER(?)
                       OR LOWER(COALESCE(numero_of,'')) LIKE LOWER(?)
                       OR LOWER(COALESCE(client,'')) LIKE LOWER(?)
                       OR LOWER({ref_produit}) LIKE LOWER(?)
                     )
                   ORDER BY CASE statut WHEN 'en_cours' THEN 0 WHEN 'attente' THEN 1 ELSE 2 END,
                            reference
                   LIMIT ?""",
                (like, like, like, like, lim * 2),
            ).fetchall()
        else:
            plan_rows = conn.execute(
                f"""SELECT reference, numero_of, client, description, statut,
                          {ref_produit} AS ref_produit
                   FROM planning_entries
                   WHERE TRIM(COALESCE(reference,'')) != ''
                   ORDER BY updated_at DESC
                   LIMIT ?""",
                (lim,),
            ).fetchall()

        for r in plan_rows:
            nd = (r["numero_of"] or r["reference"] or "").strip()
            if not nd or _is_fictif_dossier(nd) or nd in seen:
                continue
            seen.add(nd)
            out.append(
                {
                    "no_dossier": nd,
                    "reference": (r["reference"] or "").strip(),
                    "numero_of": (r["numero_of"] or "").strip(),
                    "client": (r["client"] or "").strip(),
                    "description": (r["description"] or "").strip(),
                    "ref_produit": (r["ref_produit"] or "").strip(),
                    "statut": r["statut"],
                    "source": "planning",
                }
            )
            if len(out) >= lim:
                break

        if len(out) < lim and qn:
            prod_rows = conn.execute(
                """SELECT DISTINCT no_dossier, client, designation
                   FROM production_data
                   WHERE no_dossier IS NOT NULL AND TRIM(no_dossier) != ''
                     AND UPPER(no_dossier) NOT LIKE 'FICTIF:%'
                     AND LOWER(no_dossier) LIKE LOWER(?)
                   ORDER BY no_dossier
                   LIMIT ?""",
                (like, lim),
            ).fetchall()
            for r in prod_rows:
                nd = str(r["no_dossier"] or "").strip()
                if not nd or nd in seen:
                    continue
                seen.add(nd)
                out.append(
                    {
                        "no_dossier": nd,
                        "reference": nd,
                        "numero_of": "",
                        "client": (r["client"] or "").strip(),
                        # La requête lit `designation` : `r["description"]`
                        # levait une erreur dès qu'un dossier ne venait que
                        # des saisies (aucune ligne au planning).
                        "description": (r["designation"] or "").strip(),
                        "statut": None,
                        "source": "production",
                    }
                )
                if len(out) >= lim:
                    break

    return out[:lim]


def rattacher_fictif(conn, from_ref: str, to_raw: str, user_email: str) -> dict:
    """Rattache toutes les saisies d'un dossier FICTIF:… à un dossier réel :
    saisies de production, traça matières et liens de rentabilité. Commite.
    Utilisé par la route ci-dessous et par la correction des écarts de
    saisie dans MyProd (app/routers/prod_ecarts.py)."""
    user = {"email": user_email}
    now = datetime.now().isoformat()
    note = f"Rattachement {from_ref} → {to_raw.strip()}"

    target = _resolve_target_dossier_meta(conn, to_raw)
    to_ref = target["no_dossier"]
    client = target.get("client") or ""
    designation = target.get("designation") or ""

    rows = conn.execute(
        "SELECT id, data FROM production_data WHERE TRIM(no_dossier) = TRIM(?)",
        (from_ref,),
    ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail=f"Aucune saisie pour {from_ref}")

    updated_saisies = 0
    for r in rows:
        data = {}
        if r["data"]:
            try:
                data = json.loads(r["data"])
            except Exception:
                data = {}
        if not isinstance(data, dict):
            data = {}
        data["no_dossier"] = to_ref
        if client:
            data["client"] = client
        if designation:
            data["designation"] = designation
        conn.execute(
            """UPDATE production_data SET
               no_dossier=?, client=?, designation=?, data=?,
               modifie_par=?, modifie_le=?, modifie_note=?
               WHERE id=?""",
            (
                to_ref,
                client or None,
                designation or None,
                json.dumps(data, default=str),
                user["email"],
                now,
                note,
                r["id"],
            ),
        )
        updated_saisies += 1

    # Les saisies rejoignent le créneau du dossier réel, qui se recale sur
    # elles : un dossier produit puis clôturé en fictif était resté « en
    # attente » au planning.
    creneaux = set()
    try:
        from app.services.lien_saisie_planning import rattacher
        for r in rows:
            pe_id = rattacher(conn, r["id"], forcer=True)
            if pe_id:
                creneaux.add(int(pe_id))
        from app.services.cloture_saisie import resynchroniser_creneau, ranger_dans_historique
        from app.routers.planning import _invalidate_attente_plans
        for pe_id in creneaux:
            if resynchroniser_creneau(conn, pe_id) == "termine":
                mid = conn.execute("SELECT machine_id FROM planning_entries WHERE id=?", (pe_id,)).fetchone()
                if mid:
                    ranger_dans_historique(conn, int(mid[0]), pe_id)
                    _invalidate_attente_plans(conn, int(mid[0]))
    except Exception:
        pass  # le rattachement des saisies reste fait

    mat_res = conn.execute(
        "UPDATE fab_matieres_utilisees SET no_dossier=? WHERE TRIM(no_dossier)=TRIM(?)",
        (to_ref, from_ref),
    )
    updated_matieres = mat_res.rowcount

    # Alertes validées pendant le dossier fictif : elles portent le dossier
    # en texte et restaient sur FICTIF:… une fois les saisies rattachées.
    try:
        updated_alertes = conn.execute(
            "UPDATE maintenance_alert_acks SET no_dossier=? WHERE TRIM(no_dossier)=TRIM(?)",
            (to_ref, from_ref),
        ).rowcount
    except sqlite3.OperationalError:
        updated_alertes = 0

    link_rows = conn.execute(
        "SELECT id, planning_entry_id FROM rent_prod_links WHERE TRIM(no_dossier)=TRIM(?)",
        (from_ref,),
    ).fetchall()
    updated_links = 0
    for lk in link_rows:
        dup = conn.execute(
            "SELECT 1 FROM rent_prod_links WHERE planning_entry_id=? AND TRIM(no_dossier)=TRIM(?)",
            (lk["planning_entry_id"], to_ref),
        ).fetchone()
        if dup:
            conn.execute("DELETE FROM rent_prod_links WHERE id=?", (lk["id"],))
        else:
            conn.execute(
                "UPDATE rent_prod_links SET no_dossier=? WHERE id=?",
                (to_ref, lk["id"]),
            )
            updated_links += 1
    conn.commit()
    return {
        "success": True,
        "from_no_dossier": from_ref,
        "to_no_dossier": to_ref,
        "updated_saisies": updated_saisies,
        "updated_matieres": updated_matieres,
        "updated_links": updated_links,
        "updated_alertes": updated_alertes,
        "target": target,
    }


@router.post("/api/saisies/reassign/fictif")
async def reassign_fictif_dossier(request: Request):
    """Rattache toutes les saisies d'un dossier FICTIF:… à un dossier réel existant."""
    user = get_current_user(request)
    if is_fabrication(user):
        raise HTTPException(status_code=403, detail="Action réservée aux administrateurs")
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Action réservée aux administrateurs")

    body = await request.json()
    from_raw = (body.get("from_no_dossier") or body.get("from") or "").strip()
    to_raw = (body.get("to_no_dossier") or body.get("to") or "").strip()
    if not from_raw or not to_raw:
        raise HTTPException(status_code=400, detail="from_no_dossier et to_no_dossier requis")

    from_ref = _normalize_fictif_no_dossier(from_raw)
    if from_ref.lower() == to_raw.strip().lower():
        raise HTTPException(status_code=400, detail="Le dossier cible doit être différent du fictif")

    with get_db() as conn:
        return rattacher_fictif(conn, from_ref, to_raw, user["email"])


@router.patch("/api/saisies/alert-acks/{ack_id}")
async def modifier_dossier_alerte(ack_id: int, request: Request):
    """Change le dossier d'une alerte validée, depuis la liste des Saisies.

    Seul le dossier se corrige : l'alerte a été validée sur un dossier saisi
    en fictif, ou sur le mauvais. Réponses et horodatage restent ceux de
    l'opérateur."""
    user = get_current_user(request)
    if is_fabrication(user) or not is_admin(user):
        raise HTTPException(status_code=403, detail="Modification réservée aux administrateurs.")
    body = await request.json()
    no_dossier = str(body.get("no_dossier") or "").strip()
    with get_db() as conn:
        ex = conn.execute("SELECT id, no_dossier, machine FROM maintenance_alert_acks WHERE id = ?",
                          (ack_id,)).fetchone()
        if not ex:
            raise HTTPException(status_code=404, detail="Alerte validée introuvable.")
        conn.execute("UPDATE maintenance_alert_acks SET no_dossier = ? WHERE id = ?",
                     (no_dossier or None, ack_id))
        conn.commit()
    try:
        from app.services.audit_service import log_action
        log_action(
            user=user, action="UPDATE", module="saisies",
            objet=f"Alerte validée · dossier {ex['no_dossier'] or '-'} → {no_dossier or '-'} · {ex['machine'] or ''}",
            detail={"ack_id": ack_id, "avant": ex["no_dossier"], "apres": no_dossier or None},
            ip=request.client.host if request.client else None,
        )
    except Exception:
        pass
    return {"success": True}


def _ligne_du_compteur(conn, ex):
    """La saisie qui porte le compteur qu'on corrige depuis `ex`.

    Le relevé de fin de calage est écrit sur le « Production » qui ferme le
    calage, et sa mention (« Fin de calage · compteur X m · calage Y m ») sur
    la ligne de calage juste avant. Corriger le compteur depuis cette ligne
    de calage écrivait donc un second compteur à côté du vrai : la mention
    changeait, le métrage de calage restait calculé sur l'ancien relevé.
    Une ligne de calage qui n'est pas un changement d'outil renvoie au
    « Production » qui la suit sur la machine ; sinon, la ligne elle-même."""
    if (ex["operation_category"] or "") != "calage":
        return ex
    try:
        from app.services.outils import codes_par_type
        if str(ex["operation_code"] or "").strip() in codes_par_type(conn):
            return ex
    except Exception:
        return ex
    return _production_qui_ferme(conn, ex) or ex


def _production_qui_ferme(conn, ex):
    """Le « Production » qui suit immédiatement `ex` sur la machine, s'il y
    en a un : c'est lui qui porte le relevé de fin de calage."""
    suiv = conn.execute(
        """SELECT * FROM production_data
            WHERE id <> ? AND COALESCE(est_annule,0)=0 AND trim(machine)=trim(?)
              AND COALESCE(operation_category,'') NOT IN ('alert_ack','stock_pf','stock_mp')
              AND (date_operation > ? OR (date_operation = ? AND id > ?))
            ORDER BY date_operation ASC, id ASC LIMIT 1""",
        (ex["id"], ex["machine"] or "", ex["date_operation"], ex["date_operation"], ex["id"]),
    ).fetchone()
    if suiv and (suiv["operation_category"] or "") == "production":
        return suiv
    return None


def _maj_compteur_releve(conn, row_id: int, ex, valeur) -> None:
    """Écrit le compteur relevé d'une saisie corrigée dans MyProd.

    - la trace d'un changement d'outil (« … · compteur X m ») cite le
      compteur : le nombre y est remplacé ;
    - un « Production » qui ferme un calage réécrit la mention « Fin de
      calage » de la ligne de calage, métrage de calage recalculé ;
    - le compteur de la machine n'avance que si la valeur dépasse le dernier
      relevé connu : corriger une saisie ancienne ne le fait pas reculer."""
    if valeur in (None, ""):
        nouveau = None
    else:
        try:
            nouveau = float(str(valeur).replace(",", ".").replace(" ", ""))
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Compteur invalide — un nombre de mètres.")
        if nouveau < 0:
            raise HTTPException(status_code=400, detail="Compteur invalide — un nombre de mètres.")
    cible = _ligne_du_compteur(conn, ex)
    if cible["id"] != ex["id"]:
        # La mise à jour générale vient d'écrire la valeur sur la ligne de
        # calage, comme le faisait toute correction avant celle-ci : le
        # relevé n'a qu'une place, on l'en retire.
        conn.execute("UPDATE production_data SET metrage_compteur=NULL WHERE id=?", (ex["id"],))
        row_id, ex = cible["id"], cible
    ancien = ex["metrage_compteur"] if "metrage_compteur" in ex.keys() else None
    if (ancien is None and nouveau is None) or (
            ancien is not None and nouveau is not None and abs(float(ancien) - nouveau) < 0.5):
        return
    conn.execute("UPDATE production_data SET metrage_compteur=? WHERE id=?", (nouveau, row_id))
    if nouveau is None:
        return
    fr = lambda v: f"{int(round(float(v))):,}".replace(",", " ")
    com = conn.execute("SELECT commentaire, operation_category, machine FROM production_data WHERE id=?",
                       (row_id,)).fetchone()
    if ancien is not None and com and com["commentaire"] and f"compteur {fr(ancien)} m" in com["commentaire"]:
        conn.execute("UPDATE production_data SET commentaire=? WHERE id=?",
                     (com["commentaire"].replace(f"compteur {fr(ancien)} m", f"compteur {fr(nouveau)} m", 1),
                      row_id))
    if com and (com["operation_category"] or "") == "production":
        try:
            from app.services.calage_cloture import ecrire_mention_fin_calage
            ecrire_mention_fin_calage(conn, row_id)
        except Exception:
            pass
    if com and com["machine"]:
        conn.execute(
            """UPDATE machines SET dernier_metrage=?
                WHERE (trim(nom)=trim(?) OR trim(code)=trim(?))
                  AND (dernier_metrage IS NULL OR dernier_metrage < ?)""",
            (nouveau, com["machine"], com["machine"], nouveau))


def _recaler_compteur_machine(conn, machine) -> None:
    """Compteur machine = relevé de la saisie la plus récente qui en porte un."""
    machine = str(machine or "").strip()
    if not machine:
        return
    row = conn.execute(
        """SELECT ctr FROM (
               SELECT date_operation, id,
                      CASE WHEN operation_code = '01'
                             THEN COALESCE(metrage_total_debut, metrage_prevu)
                           WHEN operation_code IN ('89', '90')
                             THEN COALESCE(metrage_total_fin, metrage_reel)
                           ELSE metrage_compteur END AS ctr
                 FROM production_data
                WHERE COALESCE(est_annule,0)=0 AND trim(machine)=?
           ) WHERE ctr IS NOT NULL
           ORDER BY date_operation DESC, id DESC LIMIT 1""",
        (machine,),
    ).fetchone()
    if row is None:
        return
    conn.execute("UPDATE machines SET dernier_metrage=? WHERE trim(nom)=? OR trim(code)=?",
                 (float(row[0]), machine, machine))


@router.put("/api/saisies/{row_id}")
async def update_saisie(row_id: int, request: Request):
    user = get_current_user(request)
    if is_fabrication(user):
        raise HTTPException(status_code=403, detail="Modification non autorisée — rôle Fabrication")
    body = await request.json()
    with get_db() as conn:
        ex = conn.execute("SELECT * FROM production_data WHERE id=?", (row_id,)).fetchone()
        if not ex: raise HTTPException(status_code=404, detail="Ligne non trouvée")
        if int(ex["est_annule"] or 0):
            raise HTTPException(
                status_code=409,
                detail="Saisie annulée avec le dossier — modification impossible.",
            )
        # Pour fabrication: utiliser nom si operateur_lie n'est pas défini
        user_operateur = user.get("operateur_lie") or user.get("nom") or ""
        if not is_admin(user) and ex["operateur"] != user_operateur:
            raise HTTPException(status_code=403, detail="Modification non autorisée")

        # Opérateur : modifiable uniquement par admin.
        operateur_new = (body.get("operateur") if "operateur" in body else ex["operateur"]) or ""
        operateur_new = str(operateur_new).strip()
        if not is_admin(user):
            operateur_new = ex["operateur"]
        if not operateur_new:
            raise HTTPException(status_code=400, detail="Opérateur manquant")

        op_str = body.get("operation", ex["operation"]) or ""
        cl = classify_operation(op_str)
        # Changer l'opération d'une annulation de dossier laissait toutes les
        # saisies du cycle marquées « cycle annulé » et le planning annulé.
        if str(ex["operation_code"] or "").strip() == "90" and str(cl["code"] or "").strip() != "90":
            raise HTTPException(
                status_code=409,
                detail="Annulation de dossier : utiliser « Annuler l'annulation » pour la retirer.",
            )
        new_data = json.loads(ex["data"]) if ex["data"] else {}
        date_op = normalize_date_operation(body.get("date_operation", ex["date_operation"]))
        new_data.update(body)
        new_data["date_operation"] = date_op
        new_data["operateur"] = operateur_new

        def _ex(col): return ex[col] if col in ex.keys() else None
        conn.execute(
            """UPDATE production_data SET
               operateur=?,
               operation=?,operation_code=?,operation_severity=?,operation_category=?,
               date_operation=?,machine=?,no_dossier=?,client=?,designation=?,
               quantite_a_traiter=?,quantite_traitee=?,
               metrage_prevu=?,metrage_reel=?,
               metrage_total_debut=?,metrage_total_fin=?,metrage_compteur=?,
               commentaire=?,
               modifie_par=?,modifie_le=?,modifie_note=?,data=? WHERE id=?""",
            (operateur_new,
             op_str, cl["code"], cl["severity"], cl["category"],
             date_op,
             body.get("machine",     _ex("machine")),
             body.get("no_dossier",  _ex("no_dossier")),
             body.get("client",      _ex("client")),
             body.get("designation", _ex("designation")),
             parse_french_number(body.get("quantite_a_traiter", _ex("quantite_a_traiter"))),
             parse_french_number(body.get("quantite_traitee",   _ex("quantite_traitee"))),
             body.get("metrage_prevu")       if "metrage_prevu"       in body else _ex("metrage_prevu"),
             body.get("metrage_reel")        if "metrage_reel"        in body else _ex("metrage_reel"),
             body.get("metrage_total_debut") if "metrage_total_debut" in body else _ex("metrage_total_debut"),
             body.get("metrage_total_fin")   if "metrage_total_fin"   in body else _ex("metrage_total_fin"),
             body.get("metrage_compteur")    if "metrage_compteur"    in body else _ex("metrage_compteur"),
             body.get("commentaire")        if "commentaire"         in body else _ex("commentaire"),
             user["email"], datetime.now().isoformat(), body.get("note", ""),
             json.dumps(new_data, default=str), row_id)
        )
        # Un compteur corrigé recale le compteur machine sur le dernier relevé
        # de la machine. Il ne fait que monter à la saisie : sans ce recalage,
        # un zéro en trop corrigé après coup laissait le compteur gonflé, et
        # chaque saisie suivante était refusée comme « inférieure ».
        if any(k in body for k in ("metrage_prevu", "metrage_reel", "metrage_total_debut",
                                   "metrage_total_fin", "metrage_compteur")):
            try:
                _recaler_compteur_machine(conn, body.get("machine", _ex("machine")))
                if str(body.get("machine", _ex("machine")) or "").strip() != str(_ex("machine") or "").strip():
                    _recaler_compteur_machine(conn, _ex("machine"))
            except Exception:
                pass
        # Dossier ou machine changés : la saisie change de créneau.
        # Compteur relevé en cours de dossier (changement d'outil, fin de
        # calage) : corrigeable ici. Le commentaire qui le cite suit.
        if "metrage_compteur" in body:
            _maj_compteur_releve(conn, row_id, ex, body.get("metrage_compteur"))
            # Le relevé a pu changer de ligne (fin de calage) : compteur
            # machine recalé sur l'état final.
            try:
                _recaler_compteur_machine(conn, body.get("machine", _ex("machine")))
            except Exception:
                pass
        # Un changement d'outil qui ferme un calage a deux relevés : le sien
        # (au démontage) et celui du « Production » qui suit, qui fait le
        # métrage de calage. Ce second relevé se corrige ici aussi.
        if "compteur_fin_calage" in body and (ex["operation_category"] or "") == "calage":
            prod = _production_qui_ferme(conn, ex)
            if prod is None:
                raise HTTPException(status_code=409,
                                    detail="Aucune saisie « Production » ne ferme ce calage.")
            _maj_compteur_releve(conn, prod["id"], prod, body.get("compteur_fin_calage"))
            try:
                _recaler_compteur_machine(conn, prod["machine"])
            except Exception:
                pass
        if (str(body.get("no_dossier", _ex("no_dossier")) or "").strip() != str(_ex("no_dossier") or "").strip()
                or str(body.get("machine", _ex("machine")) or "").strip() != str(_ex("machine") or "").strip()):
            try:
                from app.services.lien_saisie_planning import rattacher
                rattacher(conn, row_id, forcer=True)
            except Exception:
                pass
        conn.commit()

        # Fin de production : « Dossier terminé » / « À reprendre » corrigé
        # après coup. Une saisie qui cesse d'être un 89 perd ce choix.
        cloture = None
        if str(cl["code"] or "").strip() == "89":
            if body.get("fin_dossier") is not None:
                from app.services.cloture_saisie import changer
                try:
                    cloture = changer(conn, row_id, bool(body.get("fin_dossier")),
                                      (user.get("nom") or user.get("email") or "").strip())
                except ValueError as e:
                    raise HTTPException(status_code=409, detail=str(e))
        elif "fin_dossier" in ex.keys() and ex["fin_dossier"] is not None:
            conn.execute("UPDATE production_data SET fin_dossier = NULL WHERE id = ?", (row_id,))
            conn.commit()
    return {"success": True, "cloture": cloture}


@router.post("/api/saisies")
async def add_saisie(request: Request):
    user = get_current_user(request)
    if is_fabrication(user):
        raise HTTPException(status_code=403, detail="Ajout non autorisé — rôle Fabrication")
    body = await request.json()

    op_str = (body.get("operation") or "").strip()
    if not op_str:
        raise HTTPException(status_code=400, detail="Le champ Opération est obligatoire")
    cl = classify_operation(op_str)

    operateur = (body.get("operateur") or "").strip()
    if not is_admin(user):
        operateur = user.get("operateur_lie", "") or ""
    if not operateur:
        raise HTTPException(status_code=400, detail="Opérateur manquant")

    date_op = (body.get("date_operation") or "").strip()
    if not date_op or date_op == "Invalid Date":
        date_op = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    date_op = normalize_date_operation(date_op)

    no_dossier   = (body.get("no_dossier")  or "").strip() or None
    machine      = (body.get("machine")     or "").strip() or None
    client       = (body.get("client")      or "").strip() or None
    designation  = (body.get("designation") or "").strip() or None
    service      = (body.get("service")     or "").strip() or None
    commentaire  = (body.get("commentaire") or "").strip() or None
    qte_a = parse_french_number(body.get("quantite_a_traiter", 0))
    qte_t = parse_french_number(body.get("quantite_traitee",   0))
    met_p   = body.get("metrage_prevu")       or None
    met_r   = body.get("metrage_reel")        or None
    met_td  = body.get("metrage_total_debut") or None
    met_tf  = body.get("metrage_total_fin")   or None

    row_dict = {"operateur": operateur, "date_operation": date_op,
                "operation": op_str, "no_dossier": no_dossier,
                "machine": machine, "quantite_a_traiter": qte_a,
                "quantite_traitee": qte_t, "commentaire": commentaire}
    try:
        with get_db() as conn:
            cursor = conn.execute(
                """INSERT INTO production_data
                   (import_id,operateur,date_operation,operation,operation_code,
                    operation_severity,operation_category,machine,no_dossier,client,
                    designation,quantite_a_traiter,quantite_traitee,service,
                    metrage_prevu,metrage_reel,metrage_total_debut,metrage_total_fin,
                    commentaire,data,est_manuel,modifie_par,modifie_le,modifie_note)
                   VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?)""",
                (operateur, date_op, op_str, cl["code"], cl["severity"], cl["category"],
                 machine, no_dossier, client, designation, qte_a, qte_t, service,
                 met_p, met_r, met_td, met_tf, commentaire,
                 json.dumps(row_dict, default=str),
                 user["email"], datetime.now().isoformat(),
                 body.get("note", "Ajout manuel"))
            )
            try:
                from app.services.lien_saisie_planning import rattacher
                rattacher(conn, cursor.lastrowid)
            except Exception:
                pass
            conn.commit()
            if str(cl["code"] or "").strip() == "89" and body.get("fin_dossier") is not None:
                try:
                    from app.services.cloture_saisie import changer
                    changer(conn, cursor.lastrowid, bool(body.get("fin_dossier")),
                            (user.get("nom") or user.get("email") or "").strip())
                except ValueError:
                    pass  # saisie enregistrée ; le choix reste « non renseigné »
    except Exception as e:
        import traceback; traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Erreur : {str(e)}")
    return {"success": True, "id": cursor.lastrowid}


_MSG_SUPPR_ANNULATION = (
    "Saisie liée à une annulation de dossier — utiliser « Annuler l'annulation » "
    "plutôt que de la supprimer."
)


def _porte_annulation(ex) -> bool:
    """Trace 90 ou saisie marquée « cycle annulé ».

    Supprimer puis recréer ces saisies à la main (10/09/2026) perd le lien avec
    le planning et laisse le dossier annulé : c'est au bouton de le défaire.
    """
    keys = ex.keys()
    if str(ex["operation_code"] or "").strip() == "90":
        return True
    return "annule_le" in keys and bool((ex["annule_le"] or "").strip())


@router.delete("/api/saisies/bulk")
async def bulk_delete(request: Request):
    user = get_current_user(request)
    if is_fabrication(user):
        raise HTTPException(status_code=403, detail="Suppression non autorisée")
    body = await request.json()
    ids = body.get("ids", [])
    if not ids:
        raise HTTPException(status_code=400, detail="Aucun id fourni")
    deleted = 0
    with get_db() as conn:
        for row_id in ids:
            ex = conn.execute("SELECT * FROM production_data WHERE id=?", (row_id,)).fetchone()
            if not ex: continue
            if int(ex["est_annule"] or 0):
                continue
            if _porte_annulation(ex):
                raise HTTPException(status_code=409, detail=_MSG_SUPPR_ANNULATION)
            if not is_admin(user) and (not ex["est_manuel"] or ex["modifie_par"] != user["email"]):
                continue
            conn.execute("DELETE FROM production_data WHERE id=?", (row_id,))
            deleted += 1
        conn.commit()
    return {"success": True, "deleted": deleted}


@router.delete("/api/saisies/{row_id}")
def delete_saisie(row_id: int, request: Request):
    user = get_current_user(request)
    if is_fabrication(user):
        raise HTTPException(status_code=403, detail="Suppression non autorisée")
    with get_db() as conn:
        ex = conn.execute("SELECT * FROM production_data WHERE id=?", (row_id,)).fetchone()
        if not ex: raise HTTPException(status_code=404, detail="Ligne non trouvée")
        if int(ex["est_annule"] or 0):
            raise HTTPException(
                status_code=409,
                detail="Saisie annulée avec le dossier — suppression impossible.",
            )
        if _porte_annulation(ex):
            raise HTTPException(status_code=409, detail=_MSG_SUPPR_ANNULATION)
        if not is_admin(user) and (not ex["est_manuel"] or ex["modifie_par"] != user["email"]):
            raise HTTPException(status_code=403, detail="Suppression non autorisée")
        conn.execute("DELETE FROM production_data WHERE id=?", (row_id,))
        conn.commit()
    return {"success": True}


@router.get("/api/saisies/export-modifiees")
def export_saisies_modifiees(request: Request):
    user = get_current_user(request)
    # Pour fabrication: utiliser nom si operateur_lie n'est pas défini
    user_operateur = user.get("operateur_lie") or user.get("nom") or ""
    where = ["(est_manuel=1 OR modifie_par IS NOT NULL)"]
    params = []
    if is_fabrication(user):
        if user_operateur:
            where.append("operateur=?"); params.append(user_operateur)
        else:
            raise HTTPException(status_code=403, detail="Compte non lié")
    with get_db() as conn:
        rows = conn.execute(
            f"""SELECT operateur,date_operation,operation,operation_code,operation_severity,
                       machine,no_dossier,client,designation,quantite_a_traiter,quantite_traitee,
                       metrage_prevu,metrage_reel,commentaire,
                       est_manuel,modifie_par,modifie_le,modifie_note
                FROM production_data WHERE {" AND ".join(where)}
                ORDER BY date_operation ASC""", params
        ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="Aucune saisie modifiée")
    df = pd.DataFrame([dict(r) for r in rows])
    df.rename(columns={
        "operateur":"Opérateur","date_operation":"Date","operation":"Opération",
        "operation_code":"Code","operation_severity":"Sévérité","machine":"Machine",
        "no_dossier":"No Dossier","client":"Client","designation":"Désignation",
        "quantite_a_traiter":"Qté prévue","quantite_traitee":"Qté traitée",
        "metrage_prevu":"Métrage prévu (m)","metrage_reel":"Métrage réel (m)",
        "metrage_total_debut":"Métrage total début (m)","metrage_total_fin":"Métrage total fin (m)",
        "commentaire":"Commentaire",
        "est_manuel":"Ajout manuel","modifie_par":"Modifié par",
        "modifie_le":"Modifié le","modifie_note":"Note",
    }, inplace=True)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Saisies modifiées")
    buf.seek(0)
    return StreamingResponse(buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="saisies_modifiees.xlsx"'})


@router.get("/api/saisies/export")
def export_saisies(
    request: Request,
    operateur: Optional[List[str]] = Query(default=None),
    no_dossier: Optional[List[str]] = Query(default=None),
    machine: Optional[List[str]] = Query(default=None),
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
):
    """Export Excel des saisies avec les filtres appliqués (même filtres que /api/saisies)."""
    user = get_current_user(request)
    # Pour fabrication: utiliser nom si operateur_lie n'est pas défini
    user_operateur = user.get("operateur_lie") or user.get("nom") or ""
    operateurs = [o for o in (operateur or []) if o]
    dossiers   = [d for d in (no_dossier or []) if d]
    machines   = [m for m in (machine or []) if m]

    where, params = ["1=1"], []
    # Toujours masquer les saisies obsoletes sur la machine Repiquage
    # (Debut/Fin de production, Arrivee/Depart personnel).
    where.append(_repiquage_hide_filter())
    if can_view_all_prod(user):
        if operateurs:
            where.append(f"operateur IN ({','.join('?'*len(operateurs))})")
            params.extend(operateurs)
        if dossiers:
            where.append(f"no_dossier IN ({','.join('?'*len(dossiers))})")
            params.extend(dossiers)
    else:
        # Pour fabrication: filtrer par operateur_lie ou nom utilisateur
        if user_operateur:
            where.append("operateur = ?"); params.append(user_operateur)
        else:
            where.append("1=0")
    if date_from: where.append("date_operation >= ?"); params.append(date_from)
    if date_to:   where.append("date_operation <= ?"); params.append(date_to+'T23:59:59')

    with get_db() as conn:
        if machines:
            append_machine_filter(where, params, conn, machines)
        wc = " AND ".join(where)
        rows = conn.execute(
            f"""SELECT id,operateur,date_operation,operation,operation_code,
                       operation_severity,operation_category,machine,no_dossier,client,designation,
                       quantite_a_traiter,quantite_traitee,metrage_prevu,metrage_reel,
                       metrage_total_debut,metrage_total_fin,
                       commentaire,service,est_manuel,modifie_par,modifie_le,modifie_note,
                       COALESCE(est_annule,0) AS est_annule,annule_le,annule_par,annule_motif
                FROM production_data WHERE {wc}
                ORDER BY date_operation ASC, id ASC""",
            params
        ).fetchall()

    if not rows:
        raise HTTPException(status_code=404, detail="Aucune saisie à exporter")

    df = pd.DataFrame([dict(r) for r in rows])
    df.rename(columns={
        "id":"ID","operateur":"Opérateur","date_operation":"Date","operation":"Opération",
        "operation_code":"Code","operation_severity":"Sévérité","operation_category":"Catégorie",
        "machine":"Machine","no_dossier":"No Dossier","client":"Client","designation":"Désignation",
        "quantite_a_traiter":"Qté prévue","quantite_traitee":"Qté traitée",
        "metrage_prevu":"Métrage prévu (m)","metrage_reel":"Métrage réel (m)",
        "metrage_total_debut":"Métrage total début (m)","metrage_total_fin":"Métrage total fin (m)",
        "commentaire":"Commentaire","service":"Service",
        "est_manuel":"Ajout manuel","modifie_par":"Modifié par",
        "modifie_le":"Modifié le","modifie_note":"Note",
        "est_annule":"Annulée","annule_le":"Annulée le",
        "annule_par":"Annulée par","annule_motif":"Motif d'annulation",
    }, inplace=True)

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Saisies")
    buf.seek(0)
    return StreamingResponse(buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="saisies.xlsx"'})


# ─── Fin de production → annulation de dossier ───────────────────────────────
# L'annulation n'existe qu'au poste, tant que le dossier est en cours. Quand un
# dossier annulé a été clos par une fin de production, ces deux routes
# rejouent l'annulation après coup (voir app/services/annulation_fin_production).

def _exiger_admin_saisies(request: Request) -> dict:
    user = get_current_user(request)
    if not is_admin(user):
        raise HTTPException(
            status_code=403,
            detail="Conversion réservée à l'administration et à la direction.",
        )
    return user


@router.get("/api/saisies/{row_id}/annulation-apercu")
def apercu_conversion_annulation(row_id: int, request: Request):
    _exiger_admin_saisies(request)
    from app.services.annulation_fin_production import contexte
    with get_db() as conn:
        ctx = contexte(conn, row_id)
    pe = ctx.get("planning")
    return {
        "convertible": ctx["convertible"],
        "raison": ctx["raison"],
        "no_dossier": ctx["no_dossier"],
        "machine": ctx["machine"],
        "debut": ctx["debut"],
        "date_fin": ctx["date_fin"],
        "nb_saisies": ctx["nb_saisies"],
        "nb_production": ctx["nb_production"],
        "metrage_debut": ctx["metrage_debut"],
        "metrage_fin": ctx["metrage_fin"],
        "quantite_traitee": ctx["quantite_traitee"],
        "planning": ({
            "id": pe["id"], "reference": pe["reference"], "statut": pe["statut"],
        } if pe else None),
        "doublons": [
            {"id": d["id"], "reference": d["reference"], "statut": d["statut"]}
            for d in ctx["doublons"]
        ],
    }


@router.post("/api/saisies/{row_id}/convertir-annulation")
async def convertir_fin_en_annulation(row_id: int, request: Request):
    user = _exiger_admin_saisies(request)
    body = await request.json()
    motif = (body.get("motif") or "").strip()
    if len(motif) < 5:
        raise HTTPException(status_code=400, detail="Motif d'annulation requis — 5 caractères minimum.")
    motif = motif[:500]
    remettre = bool(body.get("remettre_planning", True))
    auteur = (user.get("nom") or user.get("email") or "").strip()

    from app.services.annulation_fin_production import convertir
    with get_db() as conn:
        try:
            res = convertir(conn, row_id, motif, remettre, auteur, user.get("email") or auteur)
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e))

    try:
        from app.services.audit_service import log_action
        log_action(
            user=user,
            action="UPDATE",
            module="saisies",
            objet=f"Annulation dossier {res['no_dossier']} · {res['machine']} (fin de production convertie)",
            detail={"saisie_id": row_id, "motif": motif, **res},
            ip=request.client.host if request.client else None,
        )
    except Exception:
        pass  # le journal ne fait jamais échouer la correction
    return {"success": True, **res}


@router.get("/api/saisies/{row_id}/retablir-apercu")
def apercu_retablir_annulation(row_id: int, request: Request):
    _exiger_admin_saisies(request)
    from app.services.annulation_fin_production import contexte_retablir
    with get_db() as conn:
        ctx = contexte_retablir(conn, row_id)
    return {k: ctx.get(k) for k in (
        "retablissable", "raison", "no_dossier", "machine", "date", "motif",
        "conversion", "fin_dossier", "quantite_traitee", "nb_saisies",
        "planning", "nouveau_creneau", "trace_deja_fin",
    )}


@router.post("/api/saisies/{row_id}/retablir-fin")
async def retablir_fin_production(row_id: int, request: Request):
    """Annule une annulation de dossier : la trace 90 redevient la fin de production."""
    user = _exiger_admin_saisies(request)
    body = await request.json()
    fin = body.get("fin_dossier")
    fin_dossier = None if fin is None else bool(fin)
    auteur = (user.get("nom") or user.get("email") or "").strip()

    from app.services.annulation_fin_production import retablir
    with get_db() as conn:
        try:
            res = retablir(conn, row_id, fin_dossier, auteur, user.get("email") or auteur)
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e))

    try:
        from app.services.audit_service import log_action
        log_action(
            user=user,
            action="UPDATE",
            module="saisies",
            objet=f"Annulation retirée · dossier {res['no_dossier']} · {res['machine']}",
            detail={"saisie_id": row_id, **res},
            ip=request.client.host if request.client else None,
        )
    except Exception:
        pass
    return {"success": True, **res}


# ─── Annuler l'annulation depuis le planning ─────────────────────────────────
# Le créneau marqué « Dossier annulé en production » retrouve SA saisie
# d'annulation (lien planning_entry_id, sinon référence + date d'annulation) et
# passe par le même rétablissement que MyProd > Saisies : saisies, planning et
# mémoire produit restent cohérents quel que soit l'écran d'où l'on part.

@router.get("/api/saisies/planning/{entry_id}/annulation")
def apercu_annulation_creneau(entry_id: int, request: Request):
    _exiger_admin_saisies(request)
    from app.services.annulation_fin_production import trace_du_creneau, contexte_retablir
    with get_db() as conn:
        pe = conn.execute("SELECT id, annule_le FROM planning_entries WHERE id = ?", (entry_id,)).fetchone()
        if not pe:
            raise HTTPException(status_code=404, detail="Dossier introuvable au planning.")
        if not (pe["annule_le"] or "").strip():
            return {"retablissable": False, "raison": "Ce dossier n'est pas marqué annulé."}
        tid = trace_du_creneau(conn, entry_id)
        if not tid:
            return {"retablissable": True, "sans_trace": True,
                    "raison": "Aucune saisie d'annulation retrouvée : seule la marque du planning sera retirée."}
        ctx = contexte_retablir(conn, tid)
    out = {k: ctx.get(k) for k in (
        "retablissable", "raison", "no_dossier", "machine", "date", "motif",
        "conversion", "fin_dossier", "quantite_traitee", "nb_saisies",
        "nouveau_creneau", "trace_deja_fin",
    )}
    out["trace_id"] = tid
    return out


@router.post("/api/saisies/planning/{entry_id}/annuler-annulation")
async def annuler_annulation_creneau(entry_id: int, request: Request):
    user = _exiger_admin_saisies(request)
    body = await request.json()
    fin = body.get("fin_dossier")
    fin_dossier = None if fin is None else bool(fin)
    auteur = (user.get("nom") or user.get("email") or "").strip()
    from app.services.annulation_fin_production import (
        trace_du_creneau, retablir, retirer_marque_planning,
    )
    with get_db() as conn:
        pe = conn.execute("SELECT id, reference, annule_le FROM planning_entries WHERE id = ?",
                          (entry_id,)).fetchone()
        if not pe:
            raise HTTPException(status_code=404, detail="Dossier introuvable au planning.")
        tid = trace_du_creneau(conn, entry_id)
        if not tid:
            retirer_marque_planning(conn, entry_id)
            res = {"no_dossier": pe["reference"], "machine": None, "planning": "marque_retiree",
                   "saisies_retablies": 0}
        else:
            try:
                res = retablir(conn, tid, fin_dossier, auteur, user.get("email") or auteur)
            except ValueError as e:
                raise HTTPException(status_code=409, detail=str(e))
    try:
        from app.services.audit_service import log_action
        log_action(
            user=user, action="UPDATE", module="saisies",
            objet=f"Annulation retirée depuis le planning · dossier {res.get('no_dossier')}",
            detail={"planning_entry_id": entry_id, "trace_id": tid, **res},
            ip=request.client.host if request.client else None,
        )
    except Exception:
        pass
    return {"success": True, "trace_id": tid, **res}


# ─── Répartir un cycle sur plusieurs dossiers de la commande ─────────────────
# L'opérateur a enchaîné L8, L5 et L7 sous « L8 » : la fin de production se
# découpe en un cycle par dossier, au prorata des quantités. Voir
# app/services/repartition_saisie.py.

@router.get("/api/saisies/{row_id}/repartition")
def apercu_repartition(row_id: int, request: Request):
    _exiger_admin_saisies(request)
    from app.services.repartition_saisie import apercu, fin_du_cycle
    with get_db() as conn:
        try:
            return apercu(conn, fin_du_cycle(conn, row_id))
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e))


@router.post("/api/saisies/{row_id}/repartition")
async def repartir_cycle(row_id: int, request: Request):
    """`simuler: true` renvoie le découpage sans rien écrire.

    `row_id` est n'importe quelle saisie du cycle ; la fin de production qui le
    ferme est retrouvée."""
    user = _exiger_admin_saisies(request)
    body = await request.json()
    parts = body.get("parts")
    from app.services.repartition_saisie import plan, appliquer, fin_du_cycle
    with get_db() as conn:
        try:
            # Ouverte depuis n'importe quelle ligne du cycle : on travaille sur sa fin.
            row_id = fin_du_cycle(conn, row_id)
            if body.get("simuler"):
                return plan(conn, row_id, parts)
            res = appliquer(conn, row_id, parts, user.get("email") or "",
                            (user.get("nom") or user.get("email") or "").strip())
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e))

    try:
        from app.services.audit_service import log_action
        segs = res["plan"]["segments"]
        log_action(
            user=user,
            action="UPDATE",
            module="saisies",
            objet=f"Cycle réparti · {' + '.join(s['no_dossier'] for s in segs)} · {res['plan']['machine']}",
            detail={"saisie_id": row_id, "segments": segs, "crees": res["crees"],
                    "deplacees": res["deplacees"]},
            ip=request.client.host if request.client else None,
        )
    except Exception:
        pass
    return {"success": True, "segments": res["plan"]["segments"], "crees": res["crees"]}
