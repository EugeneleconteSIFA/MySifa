"""Produits spéciaux du planning (référentiel `planning_typologies`).

Affiché « Produit spécial » partout ; le nom technique reste celui de la
migration déjà partie sur staging.

Un dossier porte au plus une typologie (`planning_entries.typologie_id`) ;
NULL = « Non », le cas courant. La logique ne lit jamais un libellé : la
typologie est une information pour les équipes, rien n'en dépend.
"""
from __future__ import annotations

from typing import Any, Optional

LIBELLE_MAX = 60


def lister(conn, actifs_seulement: bool = False) -> list[dict]:
    q = "SELECT id, libelle, ordre, actif FROM planning_typologies"
    if actifs_seulement:
        q += " WHERE actif=1"
    q += " ORDER BY ordre, libelle COLLATE NOCASE"
    return [{"id": r["id"], "libelle": r["libelle"], "ordre": int(r["ordre"] or 0),
             "actif": bool(r["actif"])} for r in conn.execute(q).fetchall()]


def libelle(conn, typo_id: Optional[int]) -> Optional[str]:
    if typo_id is None:
        return None
    r = conn.execute("SELECT libelle FROM planning_typologies WHERE id=?", (typo_id,)).fetchone()
    return r["libelle"] if r else None


def libelles(conn) -> dict:
    """{id: libellé} de tout le référentiel (désactivés compris)."""
    try:
        return {r["id"]: r["libelle"] for r in conn.execute(
            "SELECT id, libelle FROM planning_typologies").fetchall()}
    except Exception:
        return {}


def lire_id(conn, valeur: Any) -> Optional[int]:
    """Id envoyé par le formulaire → id valide ou None (« - »).

    Lève ValueError pour un id inconnu : un dossier ne pointe jamais vers une
    typologie qui n'existe pas. Une typologie désactivée reste acceptée — le
    dossier qui la porte déjà doit pouvoir être réenregistré tel quel."""
    if valeur is None or (isinstance(valeur, str) and not valeur.strip()):
        return None
    try:
        tid = int(valeur)
    except (TypeError, ValueError):
        raise ValueError("Typologie invalide.")
    if not conn.execute("SELECT 1 FROM planning_typologies WHERE id=?", (tid,)).fetchone():
        raise ValueError("Typologie inconnue.")
    return tid


def enregistrer(conn, typo_id: Optional[int], body: dict) -> dict:
    lib = " ".join(str(body.get("libelle") or "").split())
    if not lib:
        raise ValueError("Libellé obligatoire.")
    if len(lib) > LIBELLE_MAX:
        raise ValueError(f"Libellé trop long — {LIBELLE_MAX} caractères au plus.")
    try:
        ordre = int(body.get("ordre") or 0)
    except (TypeError, ValueError):
        ordre = 0
    actif = 1 if body.get("actif", True) else 0
    doublon = conn.execute(
        "SELECT id FROM planning_typologies WHERE libelle=? COLLATE NOCASE AND id IS NOT ?",
        (lib, typo_id)).fetchone()
    if doublon:
        raise ValueError(f"« {lib} » existe déjà.")
    if typo_id is None:
        cur = conn.execute(
            "INSERT INTO planning_typologies (libelle, ordre, actif) VALUES (?, ?, ?)",
            (lib, ordre, actif))
        typo_id = int(cur.lastrowid)
    else:
        if not conn.execute("SELECT 1 FROM planning_typologies WHERE id=?", (typo_id,)).fetchone():
            raise LookupError("Typologie introuvable.")
        conn.execute("UPDATE planning_typologies SET libelle=?, ordre=?, actif=? WHERE id=?",
                     (lib, ordre, actif, typo_id))
    conn.commit()
    return {"id": typo_id, "libelle": lib, "ordre": ordre, "actif": bool(actif)}


def nb_dossiers(conn, typo_id: int) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM planning_entries WHERE typologie_id=?",
                            (typo_id,)).fetchone()[0])


def supprimer(conn, typo_id: int) -> str:
    """Supprimée si aucun dossier ne la porte, désactivée sinon."""
    if not conn.execute("SELECT 1 FROM planning_typologies WHERE id=?", (typo_id,)).fetchone():
        raise LookupError("Typologie introuvable.")
    if nb_dossiers(conn, typo_id):
        conn.execute("UPDATE planning_typologies SET actif=0 WHERE id=?", (typo_id,))
        resultat = "desactive"
    else:
        conn.execute("DELETE FROM planning_typologies WHERE id=?", (typo_id,))
        resultat = "supprime"
    conn.commit()
    return resultat
