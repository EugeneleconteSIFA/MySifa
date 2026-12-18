"""
Contrôle produit de la saisie prod — panneau fixe à droite de l'écran.

Le contrôle lui-même reste une alerte périodique de MyMaintenance
(`maintenance_alerts`, placement « panneau ») : même questionnaire, même
validation (`POST /api/maintenance/alerts/{id}/ack`), même archive
(`maintenance_alert_acks`, photo du questionnaire comprise). Ce router ne fait
que dire au panneau ce qu'il doit afficher en permanence, entre deux
contrôles :

- l'échéance du prochain contrôle (calcul de `_periodic_due_dt`, celui qui
  décide aussi de pousser l'alerte) ;
- les contrôles des 12 dernières heures sur la machine : réalisés (conformes
  ou non) et manqués (« Fermée auto » : la machine s'est arrêtée alors que le
  contrôle était dû).

Les admins des alertes règlent l'intervalle depuis le panneau même
(`PUT …/intervalle`), sans passer par MyMaintenance.
"""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request

from app.routers.settings import (
    _ALERTS_ADMIN_ROLES_PANNEAU,
    _machine_name_from_user,
    _parse_paris_dt,
    _periodic_due_dt,
    _is_machine_in_production,
    _require_alerts_admin,
    _validate_alert_params,
    operator_should_see_alert,
)
from app.services.alertes_questionnaire import items_de_params
from app.services.alertes_statistiques import est_non_conforme
from app.services.audit_service import log_action
from services.auth_service import get_current_user

router = APIRouter()

# Profondeur de l'historique affiché : un poste et demi, pour qu'un poste de
# nuit voie encore ses premiers contrôles au matin.
from config import (
    CONTROLE_BADGE_ROUGE_MINUTES,
    CONTROLE_BADGE_VERT_MINUTES,
    CONTROLE_RELANCE_MINUTES,
    CONTROLE_RELANCE_REPETER_MINUTES,
)

HISTORIQUE_HEURES = 12


def _machines_cibles(target: dict) -> list:
    machines = (target or {}).get("machines")
    if not isinstance(machines, list) or not machines:
        legacy = (target or {}).get("machine")
        machines = [legacy] if isinstance(legacy, str) and legacy else ["*"]
    return machines


def _est_panneau(params: dict) -> bool:
    trig = params.get("trigger") or {}
    return (params.get("placement") == "panneau"
            and trig.get("type") == "periodic"
            and not params.get("block_production"))


def _partie(params: dict, items: list) -> str:
    """« visuel », « technique » ou "" (contrôle qui mélange les deux).

    Déduite des questions, pas seulement lue dans `params.partie` : un
    enregistrement depuis MyMaintenance reconstruit les params et ne la garde
    pas (migration controle_produit_deux_parties, 10/12/2026)."""
    p = params.get("partie")
    if p in ("visuel", "technique"):
        return p
    if items and all(it.get("visuel") for it in items):
        return "visuel"
    if items and not any(it.get("visuel") for it in items):
        return "technique"
    return ""


def _historique(conn, alert_id: int, machine: str, items_actuels: list, depuis: str) -> list:
    rows = conn.execute(
        """SELECT id, user_nom, no_dossier, ack_at, responses, comment,
                  questionnaire, COALESCE(dismissed, 0) AS dismissed
           FROM maintenance_alert_acks
           WHERE alert_id=? AND machine=? AND ack_at >= ?
           ORDER BY ack_at DESC, id DESC LIMIT 40""",
        (alert_id, machine, depuis),
    ).fetchall()
    out = []
    for r in rows:
        comment = (r["comment"] or "").strip()
        try:
            responses = json.loads(r["responses"] or "{}")
        except (TypeError, ValueError):
            responses = {}
        if not isinstance(responses, dict):
            responses = {}
        try:
            photo = json.loads(r["questionnaire"]) if r["questionnaire"] else None
        except (TypeError, ValueError):
            photo = None
        items = photo if isinstance(photo, list) else items_actuels
        if comment.startswith("Fermée auto") and not responses:
            etat = "manque"
            # « Fermée auto : 89 - Fin de production » → « 89 - Fin de production »
            detail = comment.split(":", 1)[1].strip() if ":" in comment else ""
        elif r["dismissed"]:
            etat = "esquive"
            detail = comment
        else:
            etat = "non_conforme" if est_non_conforme(items, responses) else "conforme"
            detail = comment
        out.append({
            "id": int(r["id"]),
            "le": r["ack_at"],
            "par": r["user_nom"] or "",
            "dossier": (r["no_dossier"] or "").strip(),
            "etat": etat,
            "detail": detail[:160],
        })
    return out


@router.get("/api/maintenance/controles/panneau")
def controle_panneau(request: Request, machine: str = ""):
    """Contrôles à afficher dans le panneau de la saisie prod pour `machine`
    (celle de l'opérateur par défaut ; l'admin passe celle qu'il regarde).
    Mêmes droits que les alertes actives : fabrication et superadmin."""
    from database import get_db
    user = get_current_user(request)
    role = user.get("role") or ""
    maintenant = datetime.now(ZoneInfo("Europe/Paris")).replace(tzinfo=None)
    depuis = (maintenant - timedelta(hours=HISTORIQUE_HEURES)).strftime("%Y-%m-%dT%H:%M:%S")
    cible = (machine or "").strip()
    items = []
    with get_db() as conn:
        if cible:
            if not conn.execute("SELECT 1 FROM machines WHERE nom=? LIMIT 1", (cible,)).fetchone():
                raise HTTPException(400, "Machine inconnue.")
        else:
            cible = _machine_name_from_user(conn, user) or ""
        if not cible:
            return {"machine": "", "maintenant": maintenant.strftime("%Y-%m-%dT%H:%M:%S"), "items": []}
        en_production = _is_machine_in_production(conn, cible)
        dernier_dossier = conn.execute(
            """SELECT no_dossier FROM production_data
               WHERE machine=? AND no_dossier IS NOT NULL AND TRIM(no_dossier) != ''
               ORDER BY date_operation DESC, id DESC LIMIT 1""",
            (cible,),
        ).fetchone()
        no_dossier = str(dernier_dossier["no_dossier"]).strip() if dernier_dossier else ""
        rows = conn.execute(
            "SELECT id, nom, params FROM maintenance_alerts WHERE active=1 ORDER BY nom COLLATE NOCASE"
        ).fetchall()
        for r in rows:
            try:
                params = json.loads(r["params"] or "{}")
            except (TypeError, ValueError):
                continue
            if not isinstance(params, dict) or not _est_panneau(params):
                continue
            target = params.get("target") or {}
            if not operator_should_see_alert(role, cible, target):
                continue
            machines = _machines_cibles(target)
            if "*" not in machines and cible not in machines:
                continue
            echeance = _periodic_due_dt(conn, int(r["id"]), params, cible)
            items_actuels = items_de_params(params)
            historique = _historique(conn, int(r["id"]), cible, items_actuels, depuis)
            retard = 0
            if echeance is not None and maintenant >= echeance:
                retard = int((maintenant - echeance).total_seconds() // 60)
            items.append({
                "id": int(r["id"]),
                "nom": r["nom"],
                "params": params,
                "no_dossier": no_dossier,
                "intervalle": int((params.get("trigger") or {}).get("interval_minutes") or 0),
                "echeance": echeance.strftime("%Y-%m-%dT%H:%M:%S") if echeance else None,
                "a_faire": echeance is not None and maintenant >= echeance,
                "retard_min": retard,
                "historique": historique,
                "partie": _partie(params, items_actuels),
            })
    # Tests visuels d'abord, puis techniques : l'ordre de la fiche au poste.
    _ordre = {"visuel": 0, "technique": 1}
    items.sort(key=lambda x: _ordre.get(x["partie"], 2))
    return {
        "machine": cible,
        "en_production": en_production,
        "maintenant": maintenant.strftime("%Y-%m-%dT%H:%M:%S"),
        "historique_heures": HISTORIQUE_HEURES,
        "relance_minutes": CONTROLE_RELANCE_MINUTES,
        "relance_repeter_minutes": CONTROLE_RELANCE_REPETER_MINUTES,
        "badge_vert_minutes": CONTROLE_BADGE_VERT_MINUTES,
        "badge_rouge_minutes": CONTROLE_BADGE_ROUGE_MINUTES,
        "peut_regler": role in _ALERTS_ADMIN_ROLES_PANNEAU,
        "items": items,
    }


@router.put("/api/maintenance/controles/{alert_id}/intervalle")
async def controle_intervalle(alert_id: int, request: Request):
    """Change l'intervalle entre deux contrôles, depuis le panneau. Mêmes
    droits et même validation que l'éditeur d'alertes de MyMaintenance."""
    user = _require_alerts_admin(request)
    body = await request.json()
    try:
        minutes = int(round(float(body.get("minutes"))))
    except (TypeError, ValueError):
        raise HTTPException(422, "Intervalle invalide — un nombre de minutes.")
    from database import get_db
    now = datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%dT%H:%M:%S")
    with get_db() as conn:
        row = conn.execute("SELECT nom, params FROM maintenance_alerts WHERE id=?", (alert_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Contrôle introuvable.")
        try:
            params = json.loads(row["params"] or "{}")
        except (TypeError, ValueError):
            params = {}
        trig = dict(params.get("trigger") or {})
        if trig.get("type") != "periodic":
            raise HTTPException(409, "Ce contrôle n'est pas périodique.")
        avant = trig.get("interval_minutes")
        trig["interval_minutes"] = minutes
        params["trigger"] = trig
        propres = _validate_alert_params(params, items_de_params(row["params"]))
        conn.execute(
            "UPDATE maintenance_alerts SET params=?, updated_at=? WHERE id=?",
            (json.dumps(propres, ensure_ascii=False), now, alert_id),
        )
        conn.commit()
    log_action(user=user, action="UPDATE", module="maintenance_alerts", objet=str(alert_id),
               detail=f"{row['nom']} : intervalle {avant} → {minutes} min")
    return {"ok": True, "intervalle": minutes}


def _norm_libelle(s) -> str:
    return " ".join(str(s or "").strip().lower().split())


@router.get("/api/maintenance/controles/{alert_id}/deja-faits")
def controle_deja_faits(alert_id: int, request: Request, no_dossier: str = ""):
    """Questions « une seule fois par dossier » déjà réalisées sur ce dossier.

    Retour du 18/12/2026 : l'échantillon rangé dans le dossier ne se refait
    pas à chaque contrôle. Une question compte comme réalisée quand une
    validation de ce contrôle, sur ce dossier, l'a reçue avec sa première
    réponse (« Fait »). « Non fait » la laisse au contrôle suivant.
    Rendu par identifiant de question et, faute d'identifiant dans une photo
    ancienne, par libellé."""
    get_current_user(request)
    ref = (no_dossier or "").strip()
    if not ref:
        return {"ids": [], "libelles": []}
    from database import get_db
    with get_db() as conn:
        row = conn.execute("SELECT params FROM maintenance_alerts WHERE id=?", (alert_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Contrôle introuvable.")
        items_actuels = items_de_params(row["params"])
        if not any(it.get("une_fois_par_dossier") for it in items_actuels):
            return {"ids": [], "libelles": []}
        acks = conn.execute(
            """SELECT responses, questionnaire FROM maintenance_alert_acks
               WHERE alert_id=? AND TRIM(COALESCE(no_dossier, ''))=?
                 AND COALESCE(dismissed, 0)=0""",
            (alert_id, ref),
        ).fetchall()
    ids, libelles = set(), set()
    for a in acks:
        try:
            responses = json.loads(a["responses"] or "{}")
        except (TypeError, ValueError):
            continue
        if not isinstance(responses, dict) or not responses:
            continue
        try:
            photo = json.loads(a["questionnaire"]) if a["questionnaire"] else None
        except (TypeError, ValueError):
            photo = None
        items = photo if isinstance(photo, list) else items_actuels
        for idx, it in enumerate(items):
            if not isinstance(it, dict) or it.get("type") == "value":
                continue
            reps = it.get("responses") or []
            rep = responses.get(str(idx))
            if not reps or not isinstance(rep, list) or reps[0] not in rep:
                continue
            if it.get("id"):
                ids.add(str(it["id"]))
            libelles.add(_norm_libelle(it.get("label")))
    return {"ids": sorted(ids), "libelles": sorted(l for l in libelles if l)}
