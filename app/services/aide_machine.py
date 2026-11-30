"""Aide machine — données : fiches, documentation machine (GED), contexte atelier.

Deux sources de documentation :

- les **fiches** (`aide_machine_fiches`) : routines, réglages, dépannage, en
  markdown léger, reprises des livrets atelier puis tenues dans l'onglet ;
- les **documents** : notices constructeur, schémas, photos. Ils vivent dans la
  GED (explorateur de documents de MyQualité) sous le dossier racine
  « Documentation machines », un sous-dossier par machine plus « Toutes
  machines ». C'est le dossier qui dit à quelle machine un document se
  rapporte : déplacer un fichier dans l'explorateur change sa machine.

Le texte des documents est celui que la GED extrait à l'envoi (`contenu_txt`,
PDF texte, Word, Excel, PowerPoint). Un PDF scanné n'a pas de texte : il reste
consultable, mais l'IA ne le lit pas.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timedelta
from typing import Optional

from config import AIDE_MACHINE_GED_DOSSIER, AIDE_MACHINE_GED_TOUTES, aide_machine_themes

LIEN_RACINE = "aide_machine"
LIEN_MACHINE = "machine"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def normaliser(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def mots(q: str) -> list[str]:
    return [t for t in re.split(r"[^\w]+", normaliser(q)) if len(t) >= 3][:20]


def themes_valides() -> set[str]:
    return {t["cle"] for t in aide_machine_themes()}


def machines_actives(conn) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT id, nom FROM machines WHERE actif=1 ORDER BY id").fetchall()]


# ─── Arborescence GED ────────────────────────────────────────────────

def _dossier(conn, parent_id: Optional[int], nom: str, link_type: str, link_id: Optional[int],
             user_id: Optional[int]) -> int:
    """Retrouve le dossier par son rattachement, sinon par son nom, sinon le crée.
    Un dossier retrouvé par son nom reçoit le rattachement (renommage toléré ensuite)."""
    par_parent = "parent_id IS NULL" if parent_id is None else "parent_id = ?"
    args = [] if parent_id is None else [parent_id]
    r = None
    if link_id is not None or link_type == LIEN_RACINE:
        r = conn.execute(
            f"SELECT id FROM qualite_ged_folders WHERE deleted_at IS NULL AND {par_parent} "
            "AND link_type=? AND COALESCE(link_id,-1)=COALESCE(?,-1) ORDER BY id LIMIT 1",
            args + [link_type, link_id]).fetchone()
    if not r:
        r = conn.execute(
            f"SELECT id FROM qualite_ged_folders WHERE deleted_at IS NULL AND {par_parent} "
            "AND nom = ? COLLATE NOCASE ORDER BY id LIMIT 1", args + [nom]).fetchone()
        if r:
            conn.execute("UPDATE qualite_ged_folders SET link_type=?, link_id=? WHERE id=?",
                         (link_type, link_id, r["id"]))
    if r:
        return r["id"]
    now = _now()
    cur = conn.execute(
        """INSERT INTO qualite_ged_folders (parent_id, nom, description, link_type, link_id,
               created_at, created_by, updated_at, updated_by)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (parent_id, nom, "Documentation machine lue par l'onglet Aide machine de la saisie de production.",
         link_type, link_id, now, user_id, now, user_id))
    return cur.lastrowid


def arborescence(conn, user_id: Optional[int] = None) -> dict:
    """{racine_id, toutes_id, machines: {nom: dossier_id}} — crée ce qui manque."""
    racine = _dossier(conn, None, AIDE_MACHINE_GED_DOSSIER, LIEN_RACINE, None, user_id)
    toutes = _dossier(conn, racine, AIDE_MACHINE_GED_TOUTES, LIEN_MACHINE, 0, user_id)
    par_machine = {m["nom"]: _dossier(conn, racine, m["nom"], LIEN_MACHINE, m["id"], user_id)
                   for m in machines_actives(conn)}
    conn.commit()
    return {"racine_id": racine, "toutes_id": toutes, "machines": par_machine}


def _portee_dossiers(conn, arbo: dict) -> dict[int, Optional[str]]:
    """dossier_id → machine (None = toutes) pour tout le sous-arbre de la racine."""
    machine_de = {fid: nom for nom, fid in arbo["machines"].items()}
    rows = conn.execute(
        """WITH RECURSIVE t(id, tete) AS (
             SELECT id, id FROM qualite_ged_folders WHERE parent_id=? AND deleted_at IS NULL
             UNION ALL
             SELECT f.id, t.tete FROM qualite_ged_folders f JOIN t ON f.parent_id=t.id
              WHERE f.deleted_at IS NULL)
           SELECT id, tete FROM t""", (arbo["racine_id"],)).fetchall()
    portee = {arbo["racine_id"]: None}
    for r in rows:
        portee[r["id"]] = machine_de.get(r["tete"])
    return portee


def documents(conn, arbo: dict, machine: Optional[str] = None, avec_texte: bool = False) -> list[dict]:
    portee = _portee_dossiers(conn, arbo)
    if not portee:
        return []
    marques = ",".join("?" * len(portee))
    rows = conn.execute(
        f"""SELECT f.id, f.folder_id, f.nom, f.ext, f.mime_type, f.description, f.index_status,
                   f.updated_at, LENGTH(COALESCE(f.contenu_txt,'')) AS nb_car
                   {', f.contenu_txt' if avec_texte else ''},
                   (SELECT v.size_bytes FROM qualite_ged_file_versions v
                     WHERE v.file_id=f.id AND v.is_current=1 LIMIT 1) AS taille
              FROM qualite_ged_files f
             WHERE f.deleted_at IS NULL AND f.folder_id IN ({marques})
             ORDER BY f.nom COLLATE NOCASE""", list(portee.keys())).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["machine"] = portee.get(r["folder_id"])
        if machine and d["machine"] not in (None, machine):
            continue
        d["lisible_ia"] = (d.get("nb_car") or 0) > 200
        out.append(d)
    return out


def document_dans_arbo(conn, arbo: dict, file_id: int) -> Optional[dict]:
    portee = _portee_dossiers(conn, arbo)
    r = conn.execute("SELECT id, folder_id, nom, ext, mime_type FROM qualite_ged_files "
                     "WHERE id=? AND deleted_at IS NULL", (file_id,)).fetchone()
    if not r or r["folder_id"] not in portee:
        return None
    return dict(r)


# ─── Fiches ──────────────────────────────────────────────────────────

def _fiche(r, avec_contenu: bool) -> dict:
    d = dict(r)
    try:
        d["machines"] = json.loads(d.get("machines") or "[]")
    except ValueError:
        d["machines"] = []
    if not avec_contenu:
        d.pop("contenu", None)
    return d


def fiches(conn, machine: Optional[str] = None, theme: Optional[str] = None,
           q: Optional[str] = None, avec_contenu: bool = False) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM aide_machine_fiches WHERE actif=1 ORDER BY ordre, id").fetchall()
    toks = mots(q or "")
    out = []
    for r in rows:
        f = _fiche(r, True)
        if machine and f["machines"] and machine not in f["machines"]:
            continue
        if theme and f["theme"] != theme:
            continue
        if toks:
            texte = normaliser(" ".join([f["titre"], f["equipement"], f["contenu"]]))
            titre = normaliser(f["titre"] + " " + f["equipement"])
            if not all(t in texte for t in toks):
                continue
            f["_score"] = sum(3 if t in titre else 0 for t in toks) + sum(texte.count(t) for t in toks)
        if not avec_contenu:
            f["extrait"] = _extrait(f["contenu"], toks)
            f.pop("contenu", None)
        out.append(f)
    if toks:
        out.sort(key=lambda f: -f.get("_score", 0))
    for f in out:
        f.pop("_score", None)
    return out


def _extrait(contenu: str, toks: list[str]) -> str:
    """Première ligne parlante, ou la ligne qui contient le mot cherché."""
    lignes = [l.strip() for l in (contenu or "").splitlines()
              if l.strip() and not l.startswith(("|", "!["))]
    if toks:
        for l in lignes:
            if any(t in normaliser(l) for t in toks):
                return _nu(l)[:220]
    return _nu(lignes[0])[:220] if lignes else ""


def _nu(l: str) -> str:
    l = re.sub(r"^(#+|>|-|\d+\.)\s*", "", l)
    return l.replace("[!] ", "").replace("**", "").replace("`", "")


def fiche(conn, fid: int) -> Optional[dict]:
    r = conn.execute("SELECT * FROM aide_machine_fiches WHERE id=?", (fid,)).fetchone()
    return _fiche(r, True) if r else None


# ─── Contexte atelier ────────────────────────────────────────────────

def contexte(conn, machine: str, no_dossier: Optional[str] = None) -> dict:
    """Ce que l'IA sait de la situation : dernières saisies de la machine
    (24 h), dossier en cours. Lecture seule, rien n'est déduit ici."""
    depuis = (datetime.now() - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%S")
    rows = conn.execute(
        """SELECT date_operation, operation, operation_category, no_dossier, client,
                  designation, commentaire
             FROM production_data
            WHERE machine=? AND COALESCE(est_annule,0)=0 AND date_operation >= ?
            ORDER BY date_operation DESC LIMIT 15""", (machine, depuis)).fetchall()
    saisies = [dict(r) for r in rows]
    dossier = None
    ref = (no_dossier or "").strip() or next((s["no_dossier"] for s in saisies if s["no_dossier"]), None)
    if ref:
        info = next((s for s in saisies if s["no_dossier"] == ref), None)
        dossier = {"no_dossier": ref,
                   "client": (info or {}).get("client"),
                   "designation": (info or {}).get("designation")}
    return {"machine": machine, "dossier": dossier, "saisies": saisies}
