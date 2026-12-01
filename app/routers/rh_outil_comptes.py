"""MySifa — MyRH : comptes et archives des employés suivis.

Trois gestes de la fiche employé de MyRH, à côté du suivi (rh_outil.py) :
- importer d'un coup les comptes MySifa actifs pas encore suivis (reprise
  des employés présents avant l'Outil RH) ;
- désactiver / réactiver le compte MySifa d'un employé : un compte désactivé
  ne se connecte plus (login, sessions, relais conducteur exigent
  users.actif = 1) et ses sessions ouvertes sont fermées sur-le-champ ;
- archiver / restaurer un employé qui quitte l'entreprise : il sort de la
  liste active avec date et motif de sortie, son dossier reste consultable.

Désactiver ou réactiver un compte demande le droit de gérer les comptes
(Paramètres), avec les mêmes gardes que Paramètres › Comptes : pas son propre
compte, pas le super administrateur, Direction réservée au vrai super admin.
"""

from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from config import RH_OUTIL_MOTIFS_SORTIE
from database import get_db
from services.auth_service import can_access_settings_contacts
from services.audit_service import log_action
from app.routers.rh_outil import (
    _attribuer_obligatoires, _attribuer_par_cible, _attribuer_par_poste, _date,
    _formations_du_membre, _jour_fr, _justificatifs_lies, _now, _require,
)

router = APIRouter(prefix="/api/rh-outil", tags=["rh_outil"])

IMPORT_MAX = 500


class ImportIn(BaseModel):
    user_ids: list[int]


class CompteIn(BaseModel):
    actif: bool


class ArchiveIn(BaseModel):
    archive: bool
    date_sortie: Optional[str] = None
    motif: Optional[str] = None
    # Archiver : désactiver aussi le compte. Restaurer : le réactiver.
    compte: bool = False


def _membre_compte(conn, membre_id: int):
    row = conn.execute(
        """SELECT m.id, m.user_id, m.archive_le, u.nom, u.email, u.role, u.actif
             FROM rh_outil_membres m JOIN users u ON u.id = m.user_id WHERE m.id=?""",
        (membre_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Employé introuvable dans la liste.")
    return row


def _garde_compte(user: dict, row) -> None:
    """Mêmes gardes que Paramètres › Comptes (DELETE /api/users/{id})."""
    from app.routers.auth import _guard_compte_cible, _is_designated_superadmin_row
    if not can_access_settings_contacts(user):
        raise HTTPException(403, "Activer ou désactiver un compte demande le droit de gérer les comptes (Paramètres).")
    if int(user.get("id") or 0) == int(row["user_id"]):
        raise HTTPException(400, "Impossible de désactiver votre propre compte.")
    if _is_designated_superadmin_row(row["email"], row["role"]):
        raise HTTPException(400, "Impossible de désactiver le compte super administrateur.")
    _guard_compte_cible(user, row["role"])


def _poser_actif(conn, user_id: int, actif: bool) -> None:
    conn.execute("UPDATE users SET actif=? WHERE id=?", (1 if actif else 0, user_id))
    if not actif:
        # Les sessions ouvertes tombent tout de suite : get_current_user exige
        # déjà actif = 1, on ne garde pas pour autant de jeton valide en base.
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))


@router.post("/membres/importer")
def importer_comptes(payload: ImportIn, request: Request):
    """Inscrit au suivi les comptes choisis (actifs, pas encore suivis).
    Date d'arrivée = début du contrat de la fiche Paie quand il existe.
    Les éléments exigés sont attribués comme pour un ajout un par un."""
    user = _require(request)
    ids = sorted({int(i) for i in payload.user_ids or []})
    if not ids:
        raise HTTPException(400, "Aucun compte choisi.")
    if len(ids) > IMPORT_MAX:
        raise HTTPException(400, f"{IMPORT_MAX} comptes au plus par import.")
    ajoutes, ignores, attribues = [], 0, 0
    with get_db() as conn:
        for uid in ids:
            u = conn.execute(
                """SELECT u.id, u.nom, pe.date_debut FROM users u
                     LEFT JOIN paie_employes pe ON pe.user_id = u.id
                    WHERE u.id=? AND u.actif=1""",
                (uid,),
            ).fetchone()
            if not u:
                ignores += 1
                continue
            cur = conn.execute(
                "INSERT OR IGNORE INTO rh_outil_membres (user_id, ajoute_le, ajoute_par, date_arrivee) VALUES (?,?,?,?)",
                (uid, _now(), user.get("nom"), (u["date_debut"] or None)),
            )
            if not cur.rowcount:
                ignores += 1
                continue
            mid = cur.lastrowid
            n = _attribuer_obligatoires(conn, membre_id=mid)
            n += _attribuer_par_cible(conn, membre_id=mid)
            n += _attribuer_par_poste(conn, membre_id=mid)
            n += _justificatifs_lies(conn, _formations_du_membre(conn, mid))
            attribues += n
            ajoutes.append(u["nom"] or f"#{uid}")
        conn.commit()
    if ajoutes:
        log_action(user=user, action="CREATE", module="rh_outil",
                   objet=f"Outil RH · import de {len(ajoutes)} employé(s) actuel(s)"
                         + (f" · {attribues} élément(s) attribué(s)" if attribues else ""),
                   detail={"employes": ajoutes[:50]}, request=request)
    return {"success": True, "ajoutes": len(ajoutes), "ignores": ignores, "attribues": attribues}


@router.put("/membres/{membre_id}/compte")
def set_compte(membre_id: int, payload: CompteIn, request: Request):
    """Désactive (connexion refusée, sessions fermées) ou réactive le compte."""
    user = _require(request)
    with get_db() as conn:
        row = _membre_compte(conn, membre_id)
        if bool(row["actif"]) == payload.actif:
            return {"success": True, "actif": payload.actif}
        if payload.actif:
            if not can_access_settings_contacts(user):
                raise HTTPException(403, "Activer ou désactiver un compte demande le droit de gérer les comptes (Paramètres).")
            from app.routers.auth import _guard_compte_cible
            _guard_compte_cible(user, row["role"])
        else:
            _garde_compte(user, row)
        _poser_actif(conn, row["user_id"], payload.actif)
        conn.commit()
    etat = "réactivé" if payload.actif else "désactivé"
    log_action(user=user, action="UPDATE", module="settings",
               objet=f"Utilisateur {row['nom']} [{row['role']}] · compte {etat}",
               detail={"user_id": row["user_id"], "actif": payload.actif}, request=request)
    return {"success": True, "actif": payload.actif}


@router.put("/membres/{membre_id}/archive")
def set_archive(membre_id: int, payload: ArchiveIn, request: Request):
    """Archive (départ) ou restaure un employé. `compte` : désactiver le
    compte à l'archivage, le réactiver à la restauration."""
    user = _require(request)
    with get_db() as conn:
        row = _membre_compte(conn, membre_id)
        if payload.archive:
            if row["archive_le"]:
                raise HTTPException(409, "Employé déjà archivé.")
            sortie = _date(payload.date_sortie) or date.today().isoformat()
            motif = (payload.motif or "").strip()
            if motif not in RH_OUTIL_MOTIFS_SORTIE:
                raise HTTPException(400, "Motif de sortie invalide.")
            changer = payload.compte and bool(row["actif"])
            if changer:
                _garde_compte(user, row)
            conn.execute(
                """UPDATE rh_outil_membres SET archive_le=?, archive_par=?, date_sortie=?, motif_sortie=?
                    WHERE id=?""",
                (_now(), user.get("nom"), sortie, motif, membre_id),
            )
            if changer:
                _poser_actif(conn, row["user_id"], False)
            conn.commit()
            log_action(user=user, action="UPDATE", module="rh_outil",
                       objet=f"Outil RH · {row['nom']} archivé · sortie le {_jour_fr(sortie)} ({motif})"
                             + (" · compte désactivé" if changer else ""),
                       request=request)
            return {"success": True, "compte_desactive": changer}
        if not row["archive_le"]:
            raise HTTPException(409, "Employé déjà dans la liste active.")
        changer = payload.compte and not bool(row["actif"])
        if changer:
            if not can_access_settings_contacts(user):
                raise HTTPException(403, "Activer ou désactiver un compte demande le droit de gérer les comptes (Paramètres).")
            from app.routers.auth import _guard_compte_cible
            _guard_compte_cible(user, row["role"])
        conn.execute("UPDATE rh_outil_membres SET archive_le=NULL, archive_par=NULL WHERE id=?", (membre_id,))
        if changer:
            _poser_actif(conn, row["user_id"], True)
        conn.commit()
    log_action(user=user, action="UPDATE", module="rh_outil",
               objet=f"Outil RH · {row['nom']} restauré dans la liste active"
                     + (" · compte réactivé" if changer else ""),
               request=request)
    return {"success": True, "compte_reactive": changer}


@router.get("/archives/resume")
def resume_archives(request: Request):
    """Nombre d'archivés (badge de la barre latérale) et motifs proposés."""
    _require(request)
    with get_db() as conn:
        n = conn.execute("SELECT COUNT(*) FROM rh_outil_membres WHERE archive_le IS NOT NULL").fetchone()[0]
    return {"archives": n, "motifs": list(RH_OUTIL_MOTIFS_SORTIE),
            "peut_gerer_comptes": can_access_settings_contacts(_require(request))}
