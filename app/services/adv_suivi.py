"""Qui suit quelle commande, parmi les ADV.

Le suiveur d'une commande est, dans l'ordre :
1. la personne à qui elle a été confiée dans MySifa (`adv_suiveurs`) ;
2. le compte relié à l'opérateur RVGI de la commande (`cde_entete.operateur`,
   le filtre « Opérateur - Adv » du TDB Commandes) par `adv_operateurs` ;
3. à défaut, l'opérateur RVGI lui-même, désigné par son numéro.

Les noms du personnel de RVGI (`gen_sala`) ne sont pas lus : le lien entre un
numéro et un compte se règle dans l'appli.

Une personne se désigne par une clé : `u<id du compte>` ou `op<opérateur>`.
"""

from __future__ import annotations

import sqlite3
from typing import Any, Callable, Dict, List, Optional


def _lire(conn, sql: str) -> List[Dict[str, Any]]:
    """Lecture tolérante : table absente (base pas encore migrée) → rien."""
    try:
        return [dict(r) for r in conn.execute(sql).fetchall()]
    except sqlite3.Error:
        return []


def operateur(v: Any) -> Optional[int]:
    """Numéro d'opérateur RVGI, None si non renseigné."""
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def initiales(nom: Any) -> str:
    mots = [m for m in str(nom or "").replace("-", " ").split() if m]
    return "".join(m[0] for m in (mots if len(mots) < 2 else (mots[0], mots[-1]))).upper() or "?"


def referentiel(conn, schema: str = "mysifa") -> Dict[str, Any]:
    """Liens opérateur → compte, commandes confiées, et noms des comptes."""
    p = schema + "." if schema else ""
    ops = {int(r["operateur"]): int(r["user_id"])
           for r in _lire(conn, "SELECT operateur, user_id FROM %sadv_operateurs" % p)}
    cdes = {str(r["numero"]): r
            for r in _lire(conn, "SELECT numero, user_id, maj_le, maj_par FROM %sadv_suiveurs" % p)}
    noms = {}
    if ops or cdes:
        noms = {int(r["id"]): (r["nom"] or "").strip() for r in _lire(conn, "SELECT id, nom FROM %susers" % p)}
    return {"operateurs": ops, "commandes": cdes, "noms": noms}


def comptes(conn, roles) -> List[Dict[str, Any]]:
    """Les comptes actifs à qui rattacher des commandes (`ROLES_ADV_SUIVI`)."""
    roles = sorted(roles)
    rows = conn.execute(
        "SELECT id, nom FROM users WHERE COALESCE(actif, 1) = 1 AND role IN (%s)"
        % ",".join("?" * len(roles)), roles).fetchall()
    return sorted(({"id": r["id"], "nom": (r["nom"] or "").strip()} for r in rows),
                  key=lambda c: c["nom"].lower())


def de_commande(numero: str, op: Optional[int], ref: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Le suiveur d'une commande, ou None (ni opérateur, ni personne)."""
    confiee = ref["commandes"].get(str(numero))
    uid = int(confiee["user_id"]) if confiee else ref["operateurs"].get(op)
    if uid is not None and ref["noms"].get(uid):
        nom = ref["noms"][uid]
        return {"cle": "u%d" % uid, "user_id": uid, "nom": nom, "initiales": initiales(nom),
                "operateur": op, "confiee": bool(confiee),
                "maj_par": (confiee or {}).get("maj_par"), "maj_le": (confiee or {}).get("maj_le")}
    if op is None:
        return None
    return {"cle": "op%d" % op, "user_id": None, "nom": "Opérateur RVGI %d" % op, "initiales": str(op),
            "operateur": op, "confiee": False, "maj_par": None, "maj_le": None}


def resume(lignes: List[Dict[str, Any]], compter: Callable[[List[Dict[str, Any]]], Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Les personnes qui suivent des lignes du carnet, avec leurs compteurs —
    les mêmes que les tuiles, calculés sur leurs seules lignes."""
    par: Dict[str, List[Dict[str, Any]]] = {}
    for l in lignes:
        if l.get("suivi"):
            par.setdefault(l["suivi"]["cle"], []).append(l)
    out = []
    for cle, ls in par.items():
        s = ls[0]["suivi"]
        out.append({"cle": cle, "user_id": s["user_id"], "nom": s["nom"], "initiales": s["initiales"],
                    "compteurs": compter(ls)})
    out.sort(key=lambda x: (x["user_id"] is None, -x["compteurs"]["carnet"]["commandes"], x["nom"]))
    return out
