"""Qui suit quelle commande, parmi les ADV.

Les personnes : les comptes actifs de l'administration des ventes
(`ROLES_ADV_SUIVI`), moins ceux écartés dans la fenêtre « Qui suit quoi »
(`adv_sans_suivi`). Un rattachement à quelqu'un d'autre est ignoré.

Le suiveur d'une commande est, dans l'ordre :
1. celui qu'on a choisi dans sa fiche (`adv_suiveurs` ; compte 0 = personne,
   choisi exprès) ;
2. le compte relié à l'opérateur RVGI de la commande (`cde_entete.operateur`,
   le filtre « Opérateur - Adv » du TDB Commandes) par `adv_operateurs` ;
3. à défaut, personne.

Les noms du personnel de RVGI (`gen_sala`) ne sont pas lus : le lien entre un
numéro et un compte se règle dans l'appli.
"""

from __future__ import annotations

import sqlite3
from typing import Any, Callable, Dict, List, Optional

from config import ROLES_ADV_SUIVI

# Dans `adv_suiveurs` : la commande n'est suivie par personne, choisi exprès.
PERSONNE = 0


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


def comptes(conn, schema: str = "mysifa") -> List[Dict[str, Any]]:
    """Les comptes actifs de l'administration des ventes ; `suit` est faux pour
    ceux qui ne suivent pas de commandes."""
    p = schema + "." if schema else ""
    sans = {int(r["user_id"]) for r in _lire(conn, "SELECT user_id FROM %sadv_sans_suivi" % p)}
    rows = _lire(conn, "SELECT id, nom FROM %susers WHERE COALESCE(actif, 1) = 1 AND role IN (%s)"
                 % (p, ",".join("'%s'" % r for r in sorted(ROLES_ADV_SUIVI))))
    return sorted(({"id": int(r["id"]), "nom": (r["nom"] or "").strip(), "suit": int(r["id"]) not in sans}
                   for r in rows), key=lambda c: c["nom"].lower())


def referentiel(conn, schema: str = "mysifa") -> Dict[str, Any]:
    """Les personnes qui suivent, les liens opérateur → personne, et les
    commandes attribuées une à une. Seuls comptent les liens vers ces personnes."""
    p = schema + "." if schema else ""
    noms = {c["id"]: c["nom"] for c in comptes(conn, schema) if c["suit"]}
    ops = {int(r["operateur"]): int(r["user_id"])
           for r in _lire(conn, "SELECT operateur, user_id FROM %sadv_operateurs" % p)
           if int(r["user_id"]) in noms}
    cdes = {str(r["numero"]): r
            for r in _lire(conn, "SELECT numero, user_id, maj_le, maj_par FROM %sadv_suiveurs" % p)
            if int(r["user_id"]) in noms or int(r["user_id"]) == PERSONNE}
    return {"operateurs": ops, "commandes": cdes, "noms": noms}


def de_commande(numero: str, op: Optional[int], ref: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Le suiveur d'une commande, ou None : personne. `confiee` : reprise à la
    personne que désigne l'opérateur RVGI."""
    choix = ref["commandes"].get(str(numero))
    defaut = ref["operateurs"].get(op)
    uid = int(choix["user_id"]) if choix else defaut
    if uid is None or uid == PERSONNE:
        return None
    nom = ref["noms"][uid]
    return {"cle": "u%d" % uid, "user_id": uid, "nom": nom, "initiales": initiales(nom),
            "confiee": bool(choix) and defaut is not None and defaut != uid,
            "maj_par": (choix or {}).get("maj_par"), "maj_le": (choix or {}).get("maj_le")}


def resume(lignes: List[Dict[str, Any]], noms: Dict[int, str],
           compter: Callable[[List[Dict[str, Any]]], Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Chaque personne qui suit des commandes, même sans aucune, avec ses
    compteurs — les mêmes que les tuiles, calculés sur ses seules lignes."""
    return [{"cle": "u%d" % uid, "user_id": uid, "nom": nom, "initiales": initiales(nom),
             "compteurs": compter([l for l in lignes if (l.get("suivi") or {}).get("user_id") == uid])}
            for uid, nom in sorted(noms.items(), key=lambda x: x[1].lower())]
