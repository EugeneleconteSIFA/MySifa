"""Arrêts détectés par la machine, proposés au conducteur dans la saisie.

Le journal de marche (`machine_journal`) repère les arrêts que personne n'a
saisis. Ceux qui dépassent le seuil de saisie de la machine
(`machine_sources.saisie_arret_min_s`) sont montrés au conducteur de la
période, dans sa saisie de production. Il choisit la cause : SON clic écrit
deux saisies à l'heure de la machine, comme s'il les avait faites lui-même —
l'arrêt à son début, la reprise à sa fin. Rien n'est écrit sans ce clic.

Seule une machine qui a une source automate active est concernée : sans
source, la liste est vide et le bloc n'apparaît pas.

Étude : `docs/donnees-machine-opcua.md`.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from config import (
    CODE_CALAGE, CODE_DEBUT_DOS, CODE_REPRISE, MACHINE_CATEGORIES_CALAGE, classify_operation,
)

logger = logging.getLogger(__name__)

FMT = "%Y-%m-%dT%H:%M:%S"
NOTE = "Arrêt détecté par la machine — cause donnée dans la saisie"


def _source_active(conn, machine_nom: str) -> Optional[int]:
    r = conn.execute(
        "SELECT s.id FROM machine_sources s JOIN machines m ON m.id = s.machine_id "
        "WHERE trim(m.nom) = trim(?) AND s.actif = 1 ORDER BY s.id LIMIT 1", (machine_nom or "",)).fetchone()
    return r["id"] if r else None


def a_saisir(conn, machine_nom: str, operateur: Optional[str], maintenant_ms: Optional[int] = None
             ) -> Dict[str, Any]:
    """Arrêts du jour à saisir : terminés, sans cause, au-delà du seuil. Ceux
    du conducteur `operateur` seulement ; tous si `operateur` est None."""
    from app.services import machine_journal as mj
    from app.services import machine_signaux as ms

    source_id = _source_active(conn, machine_nom)
    if source_id is None:
        return {"actif": False, "arrets": [], "codes": []}
    import time
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    j0 = ms._ms_local(maintenant_ms).replace(hour=0, minute=0, second=0, microsecond=0)
    segs = mj.segments(conn, source_id, mj._ms(j0), mj._ms(j0 + timedelta(days=1)), maintenant_ms)
    arrets = []
    for s in segs:
        if not s.get("a_qualifier") or s.get("en_cours") or not s.get("evenement_id"):
            continue
        if operateur is not None and (s.get("conducteur") or "") != operateur:
            continue
        arrets.append({
            "evenement_id": s["evenement_id"],
            "debut": ms._ms_local(s["debut_ms"]).strftime(FMT),
            "fin": ms._ms_local(s["fin_ms"]).strftime(FMT),
            "duree_s": s["duree_s"],
            "dossier": s.get("dossier") or "",
            "conducteur": s.get("conducteur") or "",
        })
    return {"actif": True, "arrets": arrets, "codes": mj.codes_arret(conn)}


def _reprise(en_vigueur) -> str:
    """Opération qui reprend après l'arrêt : celle qui était en cours avant.
    Calage → le même code de calage ; démarrage d'un dossier → calage ;
    sinon → reprise de production."""
    if en_vigueur is None:
        return CODE_REPRISE
    code = str(en_vigueur["operation_code"] or "").strip()
    cat = str(en_vigueur["operation_category"] or "").strip().lower()
    if cat in MACHINE_CATEGORIES_CALAGE:
        return code or CODE_CALAGE
    if code == CODE_DEBUT_DOS:
        return CODE_CALAGE
    return CODE_REPRISE


def _inserer(conn, *, operateur, quand: datetime, code: str, machine: str, ref, no_dossier,
             commentaire, auteur, maintenant: datetime) -> int:
    cl = classify_operation(code)
    op_str = f"{code} - {cl.get('label') or code}"
    client = ref["client"] if ref is not None else None
    designation = ref["designation"] if ref is not None else None
    cur = conn.execute(
        """INSERT INTO production_data
           (operateur, date_operation, operation, operation_code,
            operation_severity, operation_category, machine, no_dossier,
            client, designation, quantite_a_traiter, quantite_traitee,
            service, commentaire, data, est_manuel,
            modifie_par, modifie_le, modifie_note)
           VALUES (?,?,?,?,?,?,?,?,?,?,0,0,'fabrication',?,?,1,?,?,?)""",
        (operateur, quand.strftime(FMT), op_str, code,
         cl.get("severity") or "info", cl.get("category") or "autre",
         machine, no_dossier, client, designation, commentaire or None,
         json.dumps({"operateur": operateur, "date_operation": quand.strftime(FMT),
                     "operation": op_str, "no_dossier": no_dossier, "machine": machine}),
         auteur, maintenant.strftime(FMT), NOTE),
    )
    return cur.lastrowid


def saisir(conn, machine_nom: str, operateur: Optional[str], evenement_id: int, code: str,
           commentaire: str, auteur: str, maintenant: Optional[datetime] = None,
           maintenant_ms: Optional[int] = None) -> Dict[str, Any]:
    """Écrit l'arrêt `evenement_id` dans la saisie avec la cause `code`, puis
    la reprise à sa fin. `operateur` None : un administrateur saisit pour le
    conducteur de la période. Lève ValueError si l'arrêt n'est plus à saisir
    ou si une saisie tombe pendant l'arrêt."""
    code = str(code or "").strip()
    liste = a_saisir(conn, machine_nom, operateur, maintenant_ms)
    arret = next((a for a in liste["arrets"] if a["evenement_id"] == evenement_id), None)
    if arret is None:
        raise ValueError("Arrêt déjà saisi ou introuvable — rechargez la page.")
    if code not in {c["code"] for c in liste["codes"]}:
        raise ValueError("Cause invalide — choisir un code d'arrêt.")
    debut, fin = arret["debut"], arret["fin"]
    dedans = conn.execute(
        "SELECT COUNT(*) FROM production_data WHERE trim(machine) = trim(?) "
        "AND COALESCE(est_annule, 0) = 0 AND date_operation >= ? AND date_operation <= ?",
        (machine_nom, debut, fin)).fetchone()[0]
    if dedans:
        raise ValueError("Une saisie tombe pendant cet arrêt — à corriger dans la liste des saisies.")
    en_vigueur = conn.execute(
        "SELECT * FROM production_data WHERE trim(machine) = trim(?) "
        "AND COALESCE(est_annule, 0) = 0 AND date_operation < ? "
        "ORDER BY date_operation DESC, id DESC LIMIT 1", (machine_nom, debut)).fetchone()
    no_dossier = arret["dossier"] or (en_vigueur["no_dossier"] if en_vigueur is not None else None)
    ref = en_vigueur if en_vigueur is not None and (en_vigueur["no_dossier"] or "") == (no_dossier or "") else None
    conducteur = arret["conducteur"] or operateur or ""
    maintenant = maintenant or datetime.now()
    d = datetime.strptime(debut, FMT)
    f = datetime.strptime(fin, FMT)
    reprise = _reprise(en_vigueur)
    ids = [
        _inserer(conn, operateur=conducteur, quand=d, code=code, machine=machine_nom, ref=ref,
                 no_dossier=no_dossier, commentaire=commentaire, auteur=auteur, maintenant=maintenant),
        _inserer(conn, operateur=conducteur, quand=f, code=reprise, machine=machine_nom, ref=ref,
                 no_dossier=no_dossier, commentaire=None, auteur=auteur, maintenant=maintenant),
    ]
    conn.commit()
    for i in ids:
        try:
            from app.services.lien_saisie_planning import rattacher
            rattacher(conn, i)
            conn.commit()
        except Exception:
            logger.exception("[arrets_detectes] saisie non rattachée au planning")
    return {"ids": ids, "debut": debut, "fin": fin, "code": code, "reprise": reprise,
            "no_dossier": no_dossier}
