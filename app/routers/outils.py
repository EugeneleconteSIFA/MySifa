"""Référentiel des outils montables — API atelier et API Paramètres.

Atelier (`/api/fabrication/outils`) : le conducteur lit la liste de sa nature
d'outil au moment d'un changement, et peut y ajouter le numéro qui manque
plutôt que de rester bloqué devant une liste incomplète. L'outil créé au poste
sort marqué « à valider ».

Paramètres (`/api/settings/outils`) : l'administrateur relit ces ajouts,
corrige un numéro, retire de la liste un outil qui ne tourne plus. Rien ne se
supprime — les saisies passées pointent sur ces lignes.

La saisie du changement elle-même vit dans `fabrication.py`
(`POST /api/fabrication/saisie`) : ce routeur n'expose que le référentiel.
"""

from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request

from database import get_db
from app.services import outils as ref
from app.services.audit_service import log_action
from app.services.auth_service import (
    can_access_settings_fabrication, get_current_user, is_admin, is_fabrication,
    require_settings, require_settings_fabrication,
)

logger = logging.getLogger(__name__)
router = APIRouter()


def _check_fab_access(user: dict) -> None:
    if not (is_fabrication(user) or is_admin(user)):
        raise HTTPException(status_code=403, detail="Accès réservé au service Fabrication")


def _qui(user: dict) -> str:
    return user.get("operateur_lie") or user.get("nom") or user.get("login") or ""


def _bool(v, defaut: bool = False) -> bool:
    if v is None:
        return defaut
    return str(v).strip().lower() in ("1", "true", "oui", "on", "yes")


# ══ Atelier ══════════════════════════════════════════════════════════════════

@router.get("/api/fabrication/outils")
def fab_list_outils(request: Request, type: str = "", q: str = ""):
    """Liste des outils actifs d'une nature, pour le sélecteur du conducteur."""
    user = get_current_user(request)
    _check_fab_access(user)
    type_cle = (type or "").strip()
    with get_db() as conn:
        if type_cle and not ref.type_existe(conn, type_cle):
            raise HTTPException(status_code=404, detail="Nature d'outil inconnue.")
        return {
            "types": ref.list_types(conn),
            "outils": ref.list_outils(conn, type_cle=type_cle or None, q=q),
        }


@router.get("/api/fabrication/outils/recherche")
def fab_rechercher_outils(request: Request, type: str = "", q: str = "", limite: int = 25):
    """Le moteur de saisie du conducteur. Cherche d'un coup dans le référentiel
    local, dans le miroir RVGI et dans les fiches techniques, et dit si le terme
    tapé peut être créé tel quel."""
    user = get_current_user(request)
    _check_fab_access(user)
    with get_db() as conn:
        try:
            d = ref.rechercher(
                conn, type_cle=(type or "").strip(), q=q, limite=limite
            )
            # Un outil signalé HS se voit avant d'être choisi.
            from app.services import outils_parc
            for o in d["resultats"]:
                if o.get("id"):
                    o["hs"] = outils_parc.hs_en_cours(conn, o["id"])
            return d
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))


@router.get("/api/fabrication/outils/demarrage")
def fab_outils_demarrage(request: Request, no_dossier: str = "", machine_id: str = ""):
    """Ce que l'écran « Démarrer un dossier » propose de confirmer : pour
    chaque nature marquée `au_demarrage`, l'outil prévu par la fiche technique
    du dossier et celui qui est en place sur la machine."""
    user = get_current_user(request)
    _check_fab_access(user)
    from app.routers.fabrication import _resolve_machine
    from app.services import outils_demarrage

    with get_db() as conn:
        machine = _resolve_machine(user, {"machine_id": machine_id or None}, conn)
        return outils_demarrage.contexte(
            conn, no_dossier=(no_dossier or "").strip(), machine=machine
        )


@router.get("/api/fabrication/outils/en-place")
def fab_outils_en_place(request: Request, machine_id: str = ""):
    """Les outils en place sur la machine, pour « Signaler un outil HS »."""
    user = get_current_user(request)
    _check_fab_access(user)
    from app.routers.fabrication import _resolve_machine
    from app.services import outils_parc

    with get_db() as conn:
        machine = _resolve_machine(user, {"machine_id": machine_id or None}, conn)
        d = outils_parc.outils_signalables(conn, machine)
        return {"machine": machine.get("nom"), "dossier": d["dossier"], "outils": d["outils"],
                "natures": d["natures"]}


@router.post("/api/fabrication/outils/hs")
async def fab_signaler_hs(request: Request):
    """Signale HS un outil en place (`outil_id`), à tout moment du dossier, ou
    un autre outil (`type` + `numero`) (23/12/2026). La machine et le dossier
    sont relus ici, et ne valent que pour un outil en place."""
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()
    motif = str(body.get("motif") or "").strip()
    if not motif:
        raise HTTPException(status_code=400, detail="Motif obligatoire pour signaler un outil HS.")
    from app.routers.fabrication import _resolve_machine
    from app.services import outils_hs_email, outils_parc

    with get_db() as conn:
        machine = _resolve_machine(user, body, conn)
        d = outils_parc.outils_signalables(conn, machine)
        o = next((x for x in d["outils"] if str(x["id"]) == str(body.get("outil_id"))), None)
        en_place = o is not None
        try:
            if not en_place and body.get("numero"):
                o = outils_parc.outil_a_signaler(conn, type_cle=str(body.get("type") or "").strip(),
                                                 numero=body.get("numero"), qui=_qui(user))
                if not o:
                    raise HTTPException(status_code=404, detail="Outil introuvable.")
                en_place = any(x["id"] == o["id"] for x in d["outils"])
            if not o:
                raise HTTPException(status_code=409, detail="Cet outil n'est plus en place sur la machine.")
            signale = outils_parc.signaler_hs(conn, outil_id=o["id"], motif=motif, qui=_qui(user),
                                              saisie_id=d["saisie_id"] if en_place else None)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        if not signale:
            raise HTTPException(status_code=409, detail="Cet outil est déjà signalé HS.")
        conn.commit()
        machine_nom = machine.get("nom") if en_place else None
        dossier = d["dossier"] if en_place else None
        log_action(
            user=user, request=request, action="UPDATE", module="outils",
            objet=f"{o['type_label']} {o['numero']}",
            detail={"etat": "HS", "motif": motif, "machine": machine_nom, "dossier": dossier},
        )
    outils_hs_email.prevenir(
        type_cle=o["type_cle"], type_label=o["type_label"], numero=o["numero"], libelle=o["label"],
        motif=motif, qui=_qui(user), le=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        machine=machine_nom, dossier=dossier, depuis="saisie")
    return {"success": True, "outil": {"numero": o["numero"], "type_label": o["type_label"]}}


@router.post("/api/fabrication/outils")
async def fab_resoudre_outil(request: Request):
    """Matérialise en outil local le résultat choisi par le conducteur, ou le
    numéro qu'il a tapé lui-même. Un numéro venu de RVGI ou d'une fiche est
    déjà connu ailleurs ; un numéro inventé au poste ressort « à valider »."""
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()
    type_cle = str(body.get("type") or body.get("type_cle") or "").strip()
    with get_db() as conn:
        if not ref.type_existe(conn, type_cle):
            raise HTTPException(status_code=404, detail="Nature d'outil inconnue.")
        connu = None
        try:
            connu = ref.trouver_par_numero(conn, type_cle, body.get("numero"))
            outil = ref.resoudre(
                conn,
                type_cle=type_cle,
                numero=body.get("numero"),
                label=body.get("label"),
                origine=str(body.get("origine") or "").strip(),
                cree_par=_qui(user),
            )
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        if not connu:
            log_action(
                user=user, request=request, action="CREATE", module="outils",
                objet=f"{ref.label_type(conn, type_cle)} {outil['numero']}",
                detail={
                    "origine": str(body.get("origine") or "poste atelier"),
                    "a_valider": outil["a_valider"],
                },
            )
        return outil


# ══ MyProd › Outils (lecture du parc) ════════════════════════════════════════

@router.get("/api/prod/outils/natures")
def prod_outils_natures(request: Request):
    """Les natures d'outil actives : une entrée de la barre latérale chacune."""
    user = get_current_user(request)
    _check_fab_access(user)
    from app.services import outils_parc
    with get_db() as conn:
        return {"natures": outils_parc.natures(conn)}


@router.get("/api/prod/outils")
def prod_outils_parc(request: Request, type: str = ""):
    """Le parc d'une nature : référentiel local et liste RVGI fusionnés, avec
    l'usage relevé dans les saisies."""
    user = get_current_user(request)
    _check_fab_access(user)
    from app.services import outils_parc
    with get_db() as conn:
        try:
            r = outils_parc.parc(conn, (type or "").strip())
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
    # Le seuil d'usure est un réglage : il se lit partout, se règle avec les
    # droits de Paramètres › Fabrication.
    r["peut_regler"] = can_access_settings_fabrication(user)
    return r


@router.put("/api/prod/outils/seuil-usure")
async def prod_outil_seuil_usure(request: Request):
    """Seuil d'usure d'une nature, en mètres : au-delà, le métrage d'un outil
    est signalé « seuil dépassé ». Vide : aucun seuil. Chaque nature a le
    sien, réglé depuis sa section de MyProd › Outils."""
    user = require_settings_fabrication(request)
    body = await request.json()
    type_cle = str(body.get("type") or "").strip()
    with get_db() as conn:
        avant = ref.get_type(conn, type_cle)
        try:
            t = ref.regler_seuil_usure(conn, type_cle, body.get("seuil_usure_m"))
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        log_action(
            user=user, request=request, action="UPDATE", module="outils",
            objet=f"Seuil d'usure · {t['label_pluriel']}",
            detail={"avant": (avant or {}).get("seuil_usure_m"), "apres": t["seuil_usure_m"]},
        )
    return {"type": t}


@router.put("/api/prod/outils/reglages")
async def prod_outil_reglages(request: Request):
    """Réglages d'une nature depuis sa section de MyProd › Outils : seuil
    d'usure (mètres, vide = aucun) et `reference_modele` (les références
    désignent un modèle à plusieurs exemplaires : ni usure ni HS par
    référence). Seuls les champs présents sont modifiés."""
    user = require_settings_fabrication(request)
    body = await request.json()
    type_cle = str(body.get("type") or "").strip()
    with get_db() as conn:
        avant = ref.get_type(conn, type_cle)
        if not avant:
            raise HTTPException(status_code=404, detail="Nature d'outil inconnue.")
        try:
            t = avant
            if "seuil_usure_m" in body:
                t = ref.regler_seuil_usure(conn, type_cle, body.get("seuil_usure_m"))
            if "reference_modele" in body:
                t = ref.regler_reference_modele(conn, type_cle, bool(body.get("reference_modele")))
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        log_action(
            user=user, request=request, action="UPDATE", module="outils",
            objet=f"Réglages · {t['label_pluriel']}",
            detail={"avant": {k: avant.get(k) for k in ("seuil_usure_m", "reference_modele")},
                    "apres": {k: t.get(k) for k in ("seuil_usure_m", "reference_modele")}},
        )
    return {"type": t}


@router.get("/api/prod/outils/derniers")
def prod_outils_derniers(request: Request, nature: str = "", type: str = "",
                         machine: str = "", page: int = 1):
    """Ce qui est en place sur chaque machine, et le journal des poses par
    pages de 50. `nature` : onglet Historique d'une nature (cartes et journal
    limités à elle) ; `type` et `machine` : filtres du journal."""
    user = get_current_user(request)
    _check_fab_access(user)
    from app.services import outils_parc
    with get_db() as conn:
        try:
            return outils_parc.derniers(
                conn,
                nature=(nature or "").strip() or None,
                type_cle=(type or "").strip() or None,
                machine=(machine or "").strip() or None,
                page=page,
            )
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))


@router.post("/api/prod/outils/constat")
async def prod_outil_constat(request: Request):
    """Signaler un outil HS, le remettre en service, et/ou une note libre,
    depuis sa fiche MyProd. Ouvert à la fabrication : c'est l'atelier qui
    voit l'outil."""
    user = get_current_user(request)
    _check_fab_access(user)
    body = await request.json()
    type_cle = str(body.get("type") or "").strip()
    from app.services import outils_parc
    with get_db() as conn:
        try:
            r = outils_parc.constater(
                conn, type_cle=type_cle, numero=body.get("numero"),
                etat=body.get("etat"), commentaire=body.get("commentaire"), qui=_qui(user),
            )
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        log_action(
            user=user, request=request, action="UPDATE", module="outils",
            objet=f"{ref.label_type(conn, type_cle)} {r['outil']['numero']}",
            detail={"etat": (r["etat"] or {}).get("label") if body.get("etat") else None,
                    "commentaire": bool(str(body.get("commentaire") or "").strip())},
        )
        if (r.get("etat") or {}).get("cle") == outils_parc.ETAT_HS:
            # Email au labo (11/12/2026), dans un fil à part.
            try:
                from datetime import datetime as _dt
                from app.services import outils_hs_email
                o = r.get("outil") or {}
                outils_hs_email.prevenir(
                    type_cle=type_cle, type_label=ref.label_type(conn, type_cle),
                    numero=o.get("numero") or "", libelle=o.get("label"),
                    motif=str(body.get("commentaire") or "").strip() or None,
                    qui=_qui(user), le=_dt.now().strftime("%Y-%m-%dT%H:%M:%S"),
                    depuis="myprod")
            except Exception:
                pass
        return r


@router.get("/api/prod/outils/{outil_id}/historique")
def prod_outil_historique(outil_id: int, request: Request):
    """Poses et déposes d'un outil, d'après les saisies."""
    user = get_current_user(request)
    _check_fab_access(user)
    from app.services import outils_parc
    with get_db() as conn:
        try:
            return outils_parc.historique(conn, outil_id)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))


# ══ Paramètres ═══════════════════════════════════════════════════════════════

@router.get("/api/settings/outil-types")
def settings_list_types(request: Request):
    require_settings(request)
    with get_db() as conn:
        codes = ref.codes_par_type(conn)
        types = ref.list_types(conn, inclure_inactifs=True)
        for t in types:
            t["codes"] = sorted(c for c, k in codes.items() if k == t["cle"])
            t["nb_outils"] = len(ref.list_outils(conn, type_cle=t["cle"], limite=2000))
            t["nb_a_valider"] = ref.compter_a_valider(conn, t["cle"])
        return {"types": types}


@router.get("/api/settings/outils")
def settings_list_outils(request: Request, type: str = "", q: str = "", inactifs: str = ""):
    require_settings(request)
    with get_db() as conn:
        return {
            "types": ref.list_types(conn, inclure_inactifs=True),
            "outils": ref.list_outils(
                conn,
                type_cle=(type or "").strip() or None,
                q=q,
                inclure_inactifs=_bool(inactifs),
                limite=2000,
            ),
            "nb_a_valider": ref.compter_a_valider(conn),
        }


@router.post("/api/settings/outils")
async def settings_creer_outil(request: Request):
    user = require_settings(request)
    body = await request.json()
    type_cle = str(body.get("type") or body.get("type_cle") or "").strip()
    with get_db() as conn:
        try:
            outil = ref.creer_outil(
                conn,
                type_cle=type_cle,
                numero=body.get("numero"),
                label=body.get("label"),
                cree_par=_qui(user),
                a_valider=False,
            )
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        log_action(
            user=user, request=request, action="CREATE", module="outils",
            objet=f"{ref.label_type(conn, type_cle)} {outil['numero']}",
        )
        return outil


@router.put("/api/settings/outils/{outil_id}")
async def settings_maj_outil(outil_id: int, request: Request):
    user = require_settings(request)
    body = await request.json()
    with get_db() as conn:
        avant = ref.get_outil(conn, outil_id)
        if not avant:
            raise HTTPException(status_code=404, detail="Outil introuvable.")
        try:
            outil = ref.maj_outil(
                conn, outil_id,
                numero=body.get("numero"),
                label=body.get("label"),
                actif=body.get("actif"),
                a_valider=body.get("a_valider"),
            )
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        log_action(
            user=user, request=request, action="UPDATE", module="outils",
            objet=f"{ref.label_type(conn, outil['type_cle'])} {outil['numero']}",
            detail={"avant": avant, "apres": outil},
        )
        return outil


@router.delete("/api/settings/outils/{outil_id}")
def settings_retirer_outil(outil_id: int, request: Request):
    """Retire l'outil de la liste. Désactivation, jamais suppression : des
    saisies de changement pointent dessus."""
    user = require_settings(request)
    with get_db() as conn:
        outil = ref.get_outil(conn, outil_id)
        if not outil:
            raise HTTPException(status_code=404, detail="Outil introuvable.")
        outil = ref.maj_outil(conn, outil_id, actif=False, a_valider=False)
        log_action(
            user=user, request=request, action="ARCHIVE", module="outils",
            objet=f"{ref.label_type(conn, outil['type_cle'])} {outil['numero']}",
        )
        return {"success": True, "outil": outil}
