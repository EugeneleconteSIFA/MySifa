"""Formulaire « changement de laize » du poste de saisie (MyProd).

Même déroulé que le changement d'outil : la saisie part au clic (l'heure du
clic est la bonne), le formulaire s'ouvre derrière, et « Annuler » retire la
saisie tant qu'elle n'est pas complétée.

- GET    /api/fabrication/saisie/{id}/changement-laize : matières en bobine
  du dossier, laize en place, laizes disponibles, dernier relevé compteur ;
- PUT    même route : compteur relevé + laize montée par matière cochée ;
- DELETE même route : abandon d'un changement pas encore complété.

Rien ne bouge au stock ici : le déstockage de clôture répartit chaque matière
entre ses laizes (app/services/changement_laize.py).
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request

from database import get_db
from app.services import changement_laize as cl
from app.services.audit_service import log_action
from app.services.auth_service import get_current_user, is_admin

logger = logging.getLogger(__name__)
router = APIRouter()


def _fab():
    # Import tardif : fabrication.py est lourd et importe beaucoup de monde.
    from app.routers import fabrication
    return fabrication


def _saisie(conn, saisie_id: int, user: dict) -> dict:
    row = conn.execute("SELECT * FROM production_data WHERE id=?", (saisie_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Saisie non trouvée.")
    operateur = user.get("operateur_lie") or user.get("nom") or ""
    if not is_admin(user) and row["operateur"] != operateur:
        raise HTTPException(status_code=403, detail="Non autorisé.")
    if str(row["operation_code"] or "").strip() not in cl.codes_formulaire(conn):
        raise HTTPException(status_code=409, detail="Cette saisie ne porte pas de changement de laize.")
    if not (row["no_dossier"] or "").strip():
        raise HTTPException(status_code=409, detail="Changement de laize sans dossier en cours.")
    if not cl.table_presente(conn):
        raise HTTPException(status_code=503, detail="Base non migrée : changements de laize indisponibles.")
    return dict(row)


def _planning_id(conn, no_dossier: str, machine: str):
    """Entrée de planning du dossier, celle de la machine de la saisie d'abord."""
    r = conn.execute(
        """SELECT pe.id
             FROM planning_entries pe
             LEFT JOIN machines m ON m.id = pe.machine_id
            WHERE trim(pe.reference) = trim(?) OR trim(COALESCE(pe.numero_of, '')) = trim(?)
            ORDER BY CASE WHEN trim(m.nom) = trim(?) OR trim(m.code) = trim(?) THEN 0 ELSE 1 END,
                     pe.id DESC
            LIMIT 1""",
        (no_dossier, no_dossier, machine or "", machine or ""),
    ).fetchone()
    return int(r["id"]) if r else None


def _matieres(conn, row: dict) -> list:
    """Matières en bobine du dossier, avec la laize en place avant cette saisie."""
    no_dossier = row["no_dossier"].strip()
    pe_id = _planning_id(conn, no_dossier, row["machine"])
    if not pe_id:
        return []
    from app.routers.besoins_matieres import _destockage_lignes
    try:
        apercu = _destockage_lignes(conn, pe_id, repartir_laizes=False)
    except HTTPException:
        return []
    etat = cl.etat_avant(conn, no_dossier, int(row["id"]))
    deja = {int(r["matiere_id"]): int(r["laize_id"]) for r in conn.execute(
        "SELECT matiere_id, laize_id FROM prod_changements_laize WHERE saisie_id=?", (row["id"],))}
    out, vus = [], set()
    for li in apercu.get("lignes") or []:
        mid = li.get("matiere_id")
        if not mid or not li.get("laizee") or int(mid) in vus:
            continue
        if li.get("facultative") and not li.get("destockable"):
            continue  # glassine ou adhésif embarqués dans un complexe
        vus.add(int(mid))
        actuelle = etat.get(int(mid), li.get("laize_id"))
        out.append({
            "matiere_id": int(mid),
            "reference": li.get("matiere_ref"),
            "designation": li.get("matiere_designation"),
            "categorie": li.get("matiere_categorie"),
            "laize_actuelle_id": actuelle,
            "laizes": [{"laize_id": l["laize_id"], "valeur_mm": l["valeur_mm"],
                        "label": l.get("label"), "stock": l.get("stock")}
                       for l in li.get("laizes") or []],
            "laize_choisie_id": deja.get(int(mid)),
        })
    return out


@router.get("/api/fabrication/saisie/{saisie_id}/changement-laize")
def contexte(saisie_id: int, request: Request):
    user = get_current_user(request)
    fab = _fab()
    fab._check_fab_access(user)
    with get_db() as conn:
        row = _saisie(conn, saisie_id, user)
        dernier = fab._dernier_releve_avant(conn, saisie_id, row["date_operation"], row["machine"])
        return {
            "saisie_id": saisie_id,
            "no_dossier": row["no_dossier"].strip(),
            "machine": row["machine"],
            "metrage_compteur": row["metrage_compteur"],
            "dernier_metrage": float(dernier) if dernier is not None else None,
            "plafond": fab._plafond_releve(conn, saisie_id),
            "deja_complete": conn.execute(
                "SELECT 1 FROM prod_changements_laize WHERE saisie_id=? LIMIT 1",
                (saisie_id,)).fetchone() is not None,
            "matieres": _matieres(conn, row),
        }


@router.put("/api/fabrication/saisie/{saisie_id}/changement-laize")
async def completer(saisie_id: int, request: Request):
    """Body : { metrage_compteur, matieres: [{matiere_id, laize_id}] }.

    Remplace ce qui était enregistré pour cette saisie : corriger un
    changement ne l'empile pas.
    """
    user = get_current_user(request)
    fab = _fab()
    fab._check_fab_access(user)
    body = await request.json()
    try:
        m_ctr = float(str(body.get("metrage_compteur")).replace(",", "."))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Relevez le compteur machine au moment du changement.") from None
    if m_ctr < 0:
        raise HTTPException(status_code=400, detail="Compteur invalide : valeur négative.")
    choix = body.get("matieres")
    if not isinstance(choix, list) or not choix:
        raise HTTPException(status_code=400, detail="Cochez au moins une matière et choisissez sa nouvelle laize.")

    with get_db() as conn:
        row = _saisie(conn, saisie_id, user)
        dernier = fab._dernier_releve_avant(conn, saisie_id, row["date_operation"], row["machine"])
        if dernier is not None and m_ctr < float(dernier):
            raise HTTPException(
                status_code=400,
                detail="Compteur invalide : le dernier relevé était à %s m." % cl._n(float(dernier)))
        suivant = fab._prochain_releve_apres(conn, saisie_id, row["date_operation"], row["machine"])
        if suivant is not None and m_ctr > float(suivant):
            raise HTTPException(
                status_code=400,
                detail="Compteur invalide : un relevé postérieur est à %s m." % cl._n(float(suivant)))
        fab._controler_plafond(conn, saisie_id, m_ctr)

        dispo = {m["matiere_id"]: m for m in _matieres(conn, row)}
        lignes = []
        for c in choix:
            try:
                mid, lid = int(c.get("matiere_id")), int(c.get("laize_id"))
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="Laize à choisir pour chaque matière cochée.") from None
            m = dispo.get(mid)
            if not m:
                raise HTTPException(status_code=400, detail="Matière hors du dossier.")
            laize = next((l for l in m["laizes"] if l["laize_id"] == lid), None)
            if not laize:
                raise HTTPException(status_code=400,
                                    detail="« %s » : laize inconnue pour cette matière." % (m["reference"] or mid))
            if lid == m["laize_actuelle_id"]:
                raise HTTPException(status_code=400,
                                    detail="« %s » : c'est déjà la laize en place." % (m["reference"] or mid))
            avant = next((l for l in m["laizes"] if l["laize_id"] == m["laize_actuelle_id"]), None)
            lignes.append({"matiere_id": mid, "laize_id": lid,
                           "laize_avant_id": m["laize_actuelle_id"],
                           "laize_mm": laize["valeur_mm"],
                           "laize_avant_mm": avant["valeur_mm"] if avant else None,
                           "reference": m["reference"]})

        qui = user.get("nom") or user.get("email") or ""
        conn.execute("DELETE FROM prod_changements_laize WHERE saisie_id=?", (saisie_id,))
        for l in lignes:
            conn.execute(
                """INSERT INTO prod_changements_laize
                       (saisie_id, matiere_id, laize_id, laize_avant_id, created_by)
                   VALUES (?,?,?,?,?)""",
                (saisie_id, l["matiere_id"], l["laize_id"], l["laize_avant_id"], qui),
            )
        commentaire = cl.libelle(conn, lignes)
        conn.execute("UPDATE production_data SET metrage_compteur=?, commentaire=? WHERE id=?",
                     (m_ctr, commentaire, saisie_id))
        # Le compteur machine n'avance que s'il monte.
        conn.execute(
            """UPDATE machines SET dernier_metrage=?
                WHERE (trim(nom)=trim(?) OR trim(code)=trim(?))
                  AND (dernier_metrage IS NULL OR dernier_metrage < ?)""",
            (m_ctr, row["machine"], row["machine"], m_ctr),
        )
        conn.commit()

    log_action(
        user=user, action="SAISIE", module="fabrication",
        objet=f"Changement de laize · saisie {saisie_id} · {row['no_dossier']} · {row['machine']}",
        detail={"metrage_compteur": m_ctr, "changements": commentaire},
        ip=request.client.host if request.client else None,
    )
    return {"success": True, "commentaire": commentaire}


@router.delete("/api/fabrication/saisie/{saisie_id}/changement-laize")
def abandonner(saisie_id: int, request: Request):
    """« Annuler » sur le formulaire : seulement une saisie du jour, pas encore
    complétée. Au-delà, elle se corrige dans MyProd › Saisies."""
    user = get_current_user(request)
    fab = _fab()
    fab._check_fab_access(user)
    with get_db() as conn:
        row = _saisie(conn, saisie_id, user)
        if conn.execute("SELECT 1 FROM prod_changements_laize WHERE saisie_id=? LIMIT 1",
                        (saisie_id,)).fetchone():
            raise HTTPException(status_code=409,
                                detail="Ce changement est déjà enregistré — corrigez-le dans Saisies.")
        if str(row["date_operation"] or "")[:10] != fab._today_prefix()[:10]:
            raise HTTPException(status_code=409,
                                detail="Cette saisie n'est pas du jour — corrigez-la dans Saisies.")
        conn.execute("DELETE FROM production_data WHERE id=?", (saisie_id,))
        conn.commit()
    log_action(
        user=user, action="DELETE", module="fabrication",
        objet=f"Changement de laize abandonné · saisie {saisie_id} · {row['machine']}",
        detail={"operation": row["operation"], "date_operation": row["date_operation"]},
        ip=request.client.host if request.client else None,
    )
    return {"success": True}
