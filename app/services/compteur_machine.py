"""Compteur de la machine lu sur l'automate, à l'échelle des conducteurs.

Les conducteurs relèvent le compteur affiché par la machine ; l'automate en
publie un autre (variable de rôle « compteur », unité « m ») qui avance du
même métrage, décalé d'une constante (Cohésio 2 : 15,72 millions de m,
mesuré du 17 au 21/12/2026 — 456 m d'écart sur 104 640 m). Le relevé des
conducteurs reste la référence de tout l'historique : on lui ramène donc la
valeur de l'automate.

Le décalage n'est écrit nulle part : c'est la médiane, sur les derniers
relevés saisis, de (relevé − compteur automate à la seconde du relevé). La
médiane ignore un relevé noté avec quelques minutes de retard ; un relevé
pré-rempli d'ici vaut exactement automate + décalage et ne le déplace pas.

Sans source active (machine sans automate) : None, rien à dire. Source
active mais compteur illisible (collecteur muet, automate injoignable, aucun
relevé pour caler le décalage) : {valeur: None, raison}, et le champ reste à
saisir avec la raison dessous.
"""

from __future__ import annotations

import logging
import statistics
import time
from datetime import datetime
from typing import Any, Dict, Optional

from config import MACHINE_DIRECT_MUET_S

logger = logging.getLogger(__name__)

RELEVES_POUR_DECALAGE = 30


def _variable_compteur(conn, machine_nom: str):
    r = conn.execute(
        "SELECT s.id AS source_id, v.id AS variable_id FROM machine_sources s "
        "JOIN machines m ON m.id = s.machine_id "
        "JOIN machine_variables v ON v.source_id = s.id "
        "WHERE trim(m.nom) = trim(?) AND s.actif = 1 AND v.role = 'compteur' "
        "AND lower(COALESCE(v.unite, '')) = 'm' ORDER BY s.id, v.ordre, v.id LIMIT 1",
        (machine_nom or "",)).fetchone()
    return (r["source_id"], r["variable_id"]) if r else (None, None)


def _decalage(conn, b, machine_nom: str, variable_id: int) -> Optional[float]:
    from app.services import machine_signaux as ms
    from app.services.machine_journal import _ms
    premier = b.execute("SELECT MIN(ts_ms) FROM signaux WHERE variable_id = ?", (variable_id,)).fetchone()[0]
    if premier is None:
        return None
    depuis = ms._ms_local(premier).strftime("%Y-%m-%dT%H:%M:%S")
    rows = conn.execute(
        "SELECT date_operation, COALESCE(metrage_compteur, metrage_total_fin, metrage_reel, "
        "metrage_total_debut, metrage_prevu) AS releve FROM production_data "
        "WHERE trim(machine) = trim(?) AND COALESCE(est_annule, 0) = 0 AND date_operation >= ? "
        "AND COALESCE(metrage_compteur, metrage_total_fin, metrage_reel, metrage_total_debut, "
        "metrage_prevu) > 0 ORDER BY date_operation DESC LIMIT ?",
        (machine_nom, depuis, RELEVES_POUR_DECALAGE)).fetchall()
    ecarts = []
    for r in rows:
        try:
            t = _ms(datetime.strptime(str(r["date_operation"])[:19], "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            continue
        v = b.execute("SELECT valeur FROM signaux WHERE variable_id = ? AND ts_ms <= ? "
                      "ORDER BY ts_ms DESC LIMIT 1", (variable_id, t)).fetchone()
        x = ms._num(v["valeur"]) if v else None
        if x is not None:
            ecarts.append(float(r["releve"]) - x)
    return statistics.median(ecarts) if ecarts else None


def lire(conn, machine_nom: str, maintenant_ms: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """{valeur, lu_le} : compteur actuel de la machine à l'échelle des
    relevés conducteurs ; {valeur: None, raison} s'il n'est pas lisible ;
    None sur une machine sans automate."""
    from app.services import machine_signaux as ms
    source_id, variable_id = _variable_compteur(conn, machine_nom)
    if variable_id is None:
        return None
    maintenant_ms = maintenant_ms if maintenant_ms is not None else int(time.time() * 1000)
    maintenant = ms._ms_local(maintenant_ms)
    with ms.historique_db() as h:
        c = h.execute("SELECT dernier_envoi, automate_ok FROM collecteurs WHERE source_id = ?",
                      (source_id,)).fetchone()
        cour = h.execute("SELECT valeur, ts_ms FROM courant WHERE variable_id = ?", (variable_id,)).fetchone()
    def illisible(raison):
        return {"valeur": None, "raison": raison}
    age = ms._age_s(c["dernier_envoi"], maintenant) if c else None
    if age is None:
        return illisible("aucun envoi du collecteur reçu sur ce serveur")
    if age > MACHINE_DIRECT_MUET_S:
        return illisible("collecteur muet depuis le " + c["dernier_envoi"][8:10] + "/" + c["dernier_envoi"][5:7]
                         + " à " + c["dernier_envoi"][11:16])
    if not c["automate_ok"]:
        return illisible("automate injoignable")
    x = ms._num(cour["valeur"]) if cour else None
    if x is None:
        return illisible("compteur pas encore lu sur l'automate")
    with ms.bruts_db() as b:
        decalage = _decalage(conn, b, machine_nom, variable_id)
    if decalage is None:
        return illisible("aucun relevé saisi depuis le branchement de l'automate pour caler le compteur")
    return {"valeur": int(round(x + decalage)), "lu_le": maintenant.strftime("%Y-%m-%dT%H:%M:%S")}
