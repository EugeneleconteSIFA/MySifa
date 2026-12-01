"""MySifa — MyAO › Prospects fournisseurs — API interne.

Routes : /api/ao/prospects/*   (module d'audit « ao », comme le reste de MyAO)
Rôles  : ceux de MyAO (superadmin, direction)

- liste, fiche, création, modification, suppression d'un prospect ;
- référentiel des domaines (éditable) ;
- recherche IA : un brouillon créé tout de suite, rempli en tâche de fond,
  validé (ou corrigé) à la main avant d'entrer dans `prospects` ;
- email de premier contact : modèle rédigé ici, envoyé par l'utilisateur
  depuis sa propre messagerie (mailto) — MySifa n'envoie rien ;
- « Passer en fournisseur » : crée l'entrée du carnet (`fournisseurs_fsc`,
  comme POST /api/ao/picker/fournisseurs) et garde le lien.
"""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response

from database import get_db
from app.services import ia_usage
from app.services import prospects_ia as pia
from app.services import prospects_logos as plogos
from app.services import prospects_doublons as pdb
from app.services import prospects_decision as pdec
from app.services.audit_service import log_action
from app.services.auth_service import get_current_user
from config import ROLE_DIRECTION, ROLE_SUPERADMIN, prospect_referentiels

router = APIRouter(prefix="/api/ao/prospects", tags=["ao-prospects"])

_ROLES = frozenset({ROLE_SUPERADMIN, ROLE_DIRECTION})
_PARIS = ZoneInfo("Europe/Paris")
_JSON_LISTES = ("entites_liees", "catalogue", "certifications", "salons", "sources")
_COULEUR = re.compile(r"^#[0-9a-fA-F]{6}$")


def _maintenant() -> str:
    return datetime.now(_PARIS).strftime("%Y-%m-%dT%H:%M:%S")


def _require(request: Request) -> dict:
    user = get_current_user(request)
    if user.get("role") not in _ROLES:
        raise HTTPException(status_code=403, detail="Accès réservé au module Appels d'offre")
    return user


def _ip(request: Request):
    return request.client.host if request.client else None


def _codes_domaines(conn) -> list[str]:
    return [r["code"] for r in conn.execute(
        "SELECT code FROM prospect_domaines WHERE actif=1 ORDER BY ordre, libelle")]


def _domaines(conn, tous: bool = False) -> list[dict]:
    where = "" if tous else "WHERE actif=1"
    return [dict(r) for r in conn.execute(
        f"SELECT id, code, libelle, couleur, ordre, actif FROM prospect_domaines {where} ORDER BY ordre, libelle")]


def _charger_json(v, defaut):
    if not v:
        return defaut
    try:
        x = json.loads(v)
        return x if isinstance(x, type(defaut)) else defaut
    except (TypeError, ValueError):
        return defaut


def _prospect_api(row) -> dict:
    d = dict(row)
    for k in _JSON_LISTES:
        d[k] = _charger_json(d.get(k), [])
    c = _charger_json(d.get("contacts"), {})
    d["contacts"] = {
        "emails": c.get("emails") or [], "telephones": c.get("telephones") or [],
        "linkedin": c.get("linkedin") or [], "personnes": c.get("personnes") or [],
    }
    return d


_SELECT = """SELECT p.*, f.nom AS fournisseur_nom,
       EXISTS(SELECT 1 FROM prospect_favoris fv WHERE fv.prospect_id = p.id AND fv.user_id = ?) AS favori,
       (SELECT COUNT(*) FROM prospect_echanges e WHERE e.prospect_id = p.id) AS nb_echanges,
       (SELECT MAX(date_echange) FROM prospect_echanges e WHERE e.prospect_id = p.id) AS dernier_echange
   FROM prospects p LEFT JOIN fournisseurs_fsc f ON f.id = p.fournisseur_id"""


def _lire(conn, pid: int, uid=None) -> dict:
    row = conn.execute(_SELECT + " WHERE p.id=?", (uid or 0, pid)).fetchone()
    if not row:
        raise HTTPException(404, "Prospect introuvable.")
    return _prospect_api(row)


def _statuts(conn, tous: bool = True) -> list[dict]:
    where = "" if tous else "WHERE actif=1"
    return [dict(r) for r in conn.execute(
        f"SELECT id, code, libelle, ordre, role, actif FROM prospect_statuts {where} ORDER BY ordre, libelle")]


def _statut_role(conn, role: str, defaut: str) -> str:
    """Code de l'étape qui porte ce rôle (le code ne lit jamais un code en dur)."""
    r = conn.execute("SELECT code FROM prospect_statuts WHERE role=? ORDER BY ordre LIMIT 1", (role,)).fetchone()
    return r["code"] if r else defaut


def _colonnes(fiche: dict) -> dict:
    """Fiche normalisée → valeurs de colonnes."""
    return {
        "nom": fiche["nom"], "groupe": fiche["groupe"] or None,
        "entites_liees": json.dumps(fiche["entites_liees"], ensure_ascii=False),
        "pays": fiche["pays"] or None, "code_pays": fiche["code_pays"] or None,
        "ville": fiche["ville"] or None, "adresse": fiche["adresse"] or None,
        "lat": fiche["lat"], "lon": fiche["lon"], "site_web": fiche["site_web"] or None,
        "domaine_code": fiche["domaine_code"] or None, "activite": fiche["activite"] or None,
        "catalogue": json.dumps(fiche["catalogue"], ensure_ascii=False),
        "certifications": json.dumps(fiche["certifications"], ensure_ascii=False),
        "salons": json.dumps(fiche["salons"], ensure_ascii=False),
        "contacts": json.dumps(fiche["contacts"], ensure_ascii=False),
        "pertinence_sifa": fiche["pertinence_sifa"] or None, "confiance": fiche["confiance"],
        "incertitudes": fiche["incertitudes"] or None,
        "sources": json.dumps(fiche["sources"], ensure_ascii=False), "langue": fiche["langue"],
    }


# ── Liste et référentiels ──────────────────────────────────────────────

@router.get("")
def lister(request: Request):
    user = _require(request)
    with get_db() as conn:
        rows = conn.execute(_SELECT + " ORDER BY p.nom COLLATE NOCASE", (user.get("id") or 0,)).fetchall()
        brouillons = conn.execute(
            """SELECT id, requete, prospect_id, statut, erreur, type, lot_id, created_by, created_at
               FROM prospect_brouillons WHERE statut IN ('en_cours','pret','erreur')
               ORDER BY id DESC LIMIT 80""").fetchall()
        lot = conn.execute("SELECT id FROM prospect_lots WHERE statut='en_cours' ORDER BY id DESC LIMIT 1").fetchone()
        return {
            "prospects": [_prospect_api(r) for r in rows],
            "domaines": _domaines(conn, tous=True),
            "statuts": _statuts(conn),
            "brouillons": [dict(b) for b in brouillons],
            "lot": _lot(lot["id"]) if lot else None,
            **prospect_referentiels(),
        }


# ── Domaines (référentiel éditable) ────────────────────────────────────

def _domaine_corps(body: dict) -> tuple[str, str, int]:
    libelle = str(body.get("libelle") or "").strip()[:80]
    couleur = str(body.get("couleur") or "").strip()
    if not libelle:
        raise HTTPException(400, "Libellé du domaine obligatoire.")
    if not _COULEUR.match(couleur):
        raise HTTPException(400, "Couleur invalide — format #RRGGBB.")
    try:
        ordre = int(body.get("ordre") or 100)
    except (TypeError, ValueError):
        ordre = 100
    return libelle, couleur, ordre


@router.post("/domaines")
async def creer_domaine(request: Request):
    user = _require(request)
    body = await request.json()
    libelle, couleur, ordre = _domaine_corps(body)
    code = re.sub(r"[^a-z0-9]+", "_", libelle.lower().encode("ascii", "ignore").decode()).strip("_")[:40] or "domaine"
    with get_db() as conn:
        base, n = code, 2
        while conn.execute("SELECT 1 FROM prospect_domaines WHERE code=?", (code,)).fetchone():
            code, n = f"{base}_{n}", n + 1
        t = _maintenant()
        conn.execute(
            "INSERT INTO prospect_domaines (code, libelle, couleur, ordre, actif, created_at, updated_at) VALUES (?,?,?,?,1,?,?)",
            (code, libelle, couleur, ordre, t, t))
        conn.commit()
        out = _domaines(conn, tous=True)
    log_action(user=user, action="CREATE", module="ao", objet=f"Domaine prospect · {libelle}", ip=_ip(request))
    return out


@router.put("/domaines/{did}")
async def modifier_domaine(did: int, request: Request):
    user = _require(request)
    body = await request.json()
    libelle, couleur, ordre = _domaine_corps(body)
    actif = 0 if body.get("actif") in (False, 0, "0") else 1
    with get_db() as conn:
        cur = conn.execute(
            "UPDATE prospect_domaines SET libelle=?, couleur=?, ordre=?, actif=?, updated_at=? WHERE id=?",
            (libelle, couleur, ordre, actif, _maintenant(), did))
        if not cur.rowcount:
            raise HTTPException(404, "Domaine introuvable.")
        conn.commit()
        out = _domaines(conn, tous=True)
    log_action(user=user, action="UPDATE", module="ao", objet=f"Domaine prospect · {libelle}", ip=_ip(request))
    return out


@router.delete("/domaines/{did}")
def supprimer_domaine(did: int, request: Request):
    user = _require(request)
    with get_db() as conn:
        row = conn.execute("SELECT code, libelle FROM prospect_domaines WHERE id=?", (did,)).fetchone()
        if not row:
            raise HTTPException(404, "Domaine introuvable.")
        n = conn.execute("SELECT COUNT(*) FROM prospects WHERE domaine_code=?", (row["code"],)).fetchone()[0]
        if n:
            raise HTTPException(409, f"Domaine utilisé par {n} prospect(s) — le désactiver plutôt.")
        conn.execute("DELETE FROM prospect_domaines WHERE id=?", (did,))
        conn.commit()
        out = _domaines(conn, tous=True)
    log_action(user=user, action="DELETE", module="ao", objet=f"Domaine prospect · {row['libelle']}", ip=_ip(request))
    return out


# ── Recherche IA, import, complément → brouillons ──────────────────────

# Brouillon resté « en cours » plus longtemps que ça : le serveur a redémarré
# pendant la recherche, il ne finira jamais.
_BROUILLON_PERIME_S = 15 * 60
_LOTS_VIVANTS: set[int] = set()
_IMPORT_MAX_OCTETS = 15 * 1024 * 1024
_LOT_MAX = 50


def _fiche_de(p: dict) -> dict:
    """Prospect (format API) → fiche (format de normaliser_fiche)."""
    return {k: p.get(k) for k in ("nom", "groupe", "entites_liees", "pays", "code_pays", "ville", "adresse", "lat", "lon",
                                  "site_web", "domaine_code", "activite", "catalogue", "certifications", "salons",
                                  "contacts", "pertinence_sifa", "confiance", "incertitudes", "langue", "sources")}


def _finir_brouillon(conn, bid: int, fiche: dict, pid=None) -> None:
    """Range une fiche proposée ; sur une fiche existante, la fusionne d'abord
    (rien de ce qui est saisi n'est écrasé) et note les champs complétés."""
    champs = None
    if pid:
        try:
            base = _fiche_de(_lire(conn, pid))
            fiche, champs = pdb.fusionner(base, fiche)
        except HTTPException:
            pass
    conn.execute("UPDATE prospect_brouillons SET statut='pret', fiche=?, champs=?, erreur=NULL, updated_at=? WHERE id=?",
                 (json.dumps(fiche, ensure_ascii=False), json.dumps(champs) if champs is not None else None, _maintenant(), bid))


def _echec_brouillon(bid: int, e: Exception, quoi: str = "Recherche") -> None:
    msg = str(e) if isinstance(e, pia.ErreurProspectIA) else f"{quoi} interrompue : {type(e).__name__}."
    try:
        with get_db() as conn:
            conn.execute("UPDATE prospect_brouillons SET statut='erreur', erreur=?, updated_at=? WHERE id=?",
                         (msg[:500], _maintenant(), bid))
            conn.commit()
    except Exception:
        pass


def _travail_recherche(bid: int, requete: str, indice: str, suivi_obj, pid=None, completer=None) -> None:
    """Tâche de fond : remplit le brouillon `bid`. N'échoue jamais en silence."""
    try:
        with get_db() as conn:
            domaines = _domaines(conn)
        with suivi_obj:
            fiche = pia.rechercher_societe(requete, domaines, indice, completer)
        with get_db() as conn:
            _finir_brouillon(conn, bid, fiche, pid)
            conn.commit()
    except Exception as e:
        _echec_brouillon(bid, e)


def _travail_import(bid: int, octets: bytes, mime: str, nom_fichier: str, suivi_obj) -> None:
    try:
        with get_db() as conn:
            domaines = _domaines(conn)
        with suivi_obj:
            fiche = pia.lire_document(octets, mime, domaines, nom_fichier)
        with get_db() as conn:
            _finir_brouillon(conn, bid, fiche)
            conn.execute("UPDATE prospect_brouillons SET requete=? WHERE id=? AND ?<>''", (fiche.get("nom") or "", bid, fiche.get("nom") or ""))
            conn.commit()
    except Exception as e:
        _echec_brouillon(bid, e, "Lecture")


def _travail_lot(lot_id: int, suivi_obj) -> None:
    """Complément en masse : un prospect après l'autre, chacun en brouillon."""
    _LOTS_VIVANTS.add(lot_id)
    try:
        with get_db() as conn:
            domaines = _domaines(conn)
        with suivi_obj:
            while True:
                with get_db() as conn:
                    lot = conn.execute("SELECT statut FROM prospect_lots WHERE id=?", (lot_id,)).fetchone()
                    if not lot or lot["statut"] != "en_cours":
                        return
                    b = conn.execute("SELECT id, prospect_id, requete FROM prospect_brouillons WHERE lot_id=? AND statut='en_attente' "
                                     "ORDER BY id LIMIT 1", (lot_id,)).fetchone()
                    if not b:
                        conn.execute("UPDATE prospect_lots SET statut='termine', updated_at=? WHERE id=?", (_maintenant(), lot_id))
                        conn.commit()
                        return
                    conn.execute("UPDATE prospect_brouillons SET statut='en_cours', updated_at=? WHERE id=?", (_maintenant(), b["id"]))
                    conn.commit()
                    try:
                        p = _lire(conn, b["prospect_id"])
                    except HTTPException:
                        p = None
                ok = False
                if p:
                    indice = ", ".join(x for x in (p.get("ville"), p.get("pays"), p.get("site_web")) if x)
                    try:
                        fiche = pia.rechercher_societe(p["nom"], domaines, indice, pdb.incomplete(p) or None)
                        with get_db() as conn:
                            _finir_brouillon(conn, b["id"], fiche, p["id"])
                            conn.commit()
                        ok = True
                    except Exception as e:
                        _echec_brouillon(b["id"], e)
                else:
                    _echec_brouillon(b["id"], pia.ErreurProspectIA("Prospect supprimé entre-temps."))
                with get_db() as conn:
                    conn.execute(f"UPDATE prospect_lots SET faits=faits+1{'' if ok else ', erreurs=erreurs+1'}, updated_at=? WHERE id=?",
                                 (_maintenant(), lot_id))
                    conn.commit()
    except Exception:
        with get_db() as conn:
            conn.execute("UPDATE prospect_lots SET statut='interrompu', updated_at=? WHERE id=?", (_maintenant(), lot_id))
            conn.commit()
    finally:
        _LOTS_VIVANTS.discard(lot_id)


def _nouveau_brouillon(conn, user: dict, requete: str, type_: str, pid=None, lot_id=None, statut="en_cours", fichier=None) -> int:
    t = _maintenant()
    cur = conn.execute(
        """INSERT INTO prospect_brouillons (requete, prospect_id, statut, type, lot_id, fichier_nom, created_by, created_by_id, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (requete, pid, statut, type_, lot_id, fichier, user.get("nom") or user.get("email"), user.get("id"), t, t))
    return cur.lastrowid


@router.post("/recherche")
async def lancer_recherche(request: Request):
    user = _require(request)
    body = await request.json()
    requete = str(body.get("requete") or "").strip()[:200]
    indice = str(body.get("indice") or "").strip()[:500]
    if len(requete) < 2:
        raise HTTPException(400, "Nom de société trop court.")
    pid = body.get("prospect_id")
    completer = None
    with get_db() as conn:
        if pid:
            p = _lire(conn, int(pid))
            indice = indice or ", ".join(x for x in (p.get("ville"), p.get("pays"), p.get("site_web")) if x)
            pid = p["id"]
            completer = pdb.incomplete(p) or None
        bid = _nouveau_brouillon(conn, user, requete, "complement" if pid else "recherche", pid or None)
        conn.commit()
    # Le suivi est ouvert ici (il lit la page et l'API de la requête), puis
    # activé dans le fil de la tâche.
    suivi_obj = ia_usage.suivi(user, "prospects", "ao")
    threading.Thread(target=_travail_recherche, args=(bid, requete, indice, suivi_obj, pid or None, completer),
                     name="prospect-recherche", daemon=True).start()
    log_action(user=user, action="CREATE", module="ao", objet=f"Recherche IA prospect · {requete}", ip=_ip(request))
    return {"id": bid, "statut": "en_cours"}


def type_fichier(octets: bytes, annonce: str) -> str:
    """Type réel d'un fichier importé (premiers octets), pas celui annoncé."""
    if octets[:5] == b"%PDF-":
        return "application/pdf"
    from app.services.prospects_icones import type_image
    t = type_image(octets)
    return t if t in pia.TYPES_IMPORT else ""


@router.post("/import")
async def importer_document(request: Request, fichier: UploadFile = File(...)):
    """Plaquette, carte de visite ou catalogue → brouillon lu par Claude (vision)."""
    user = _require(request)
    octets = await fichier.read(_IMPORT_MAX_OCTETS + 1)
    if len(octets) > _IMPORT_MAX_OCTETS:
        raise HTTPException(413, "Fichier trop lourd — 15 Mo au plus.")
    mime = type_fichier(octets, fichier.content_type or "")
    if not mime:
        raise HTTPException(415, "Format non lu — photo (JPEG, PNG, WebP) ou PDF.")
    nom = re.sub(r"[^\w .()\-]+", "_", fichier.filename or "document")[:120]
    with get_db() as conn:
        bid = _nouveau_brouillon(conn, user, re.sub(r"\.[a-z0-9]{2,4}$", "", nom, flags=re.I) or "Document", "import", fichier=nom)
        conn.commit()
    suivi_obj = ia_usage.suivi(user, "prospects", "ao")
    threading.Thread(target=_travail_import, args=(bid, octets, mime, nom, suivi_obj),
                     name="prospect-import", daemon=True).start()
    log_action(user=user, action="IMPORT", module="ao", objet=f"Import prospect · {nom}", ip=_ip(request))
    return {"id": bid, "statut": "en_cours"}


@router.post("/enrichir")
async def lancer_complement(request: Request):
    """Complément en masse des fiches incomplètes (ou de celles désignées)."""
    user = _require(request)
    body = await request.json() if (request.headers.get("content-type") or "").startswith("application/json") else {}
    ids = [int(x) for x in (body.get("ids") or []) if str(x).isdigit()]
    with get_db() as conn:
        if conn.execute("SELECT 1 FROM prospect_lots WHERE statut='en_cours'").fetchone():
            raise HTTPException(409, "Un complément est déjà en cours.")
        rows = conn.execute(_SELECT + (" WHERE p.id IN (%s)" % ",".join("?" * len(ids)) if ids else ""),
                            (user.get("id") or 0, *ids)).fetchall()
        cibles = [p for p in (_prospect_api(r) for r in rows) if ids or pdb.incomplete(p)]
        # Les fiches déjà en attente de validation ne repartent pas.
        attente = {r[0] for r in conn.execute(
            "SELECT prospect_id FROM prospect_brouillons WHERE prospect_id IS NOT NULL AND statut IN ('en_attente','en_cours','pret')")}
        cibles = [p for p in cibles if p["id"] not in attente][:_LOT_MAX]
        if not cibles:
            raise HTTPException(400, "Aucune fiche à compléter.")
        t = _maintenant()
        cur = conn.execute("INSERT INTO prospect_lots (libelle, total, statut, created_by, created_by_id, created_at, updated_at) "
                           "VALUES (?,?, 'en_cours', ?,?,?,?)",
                           ("Complément IA", len(cibles), user.get("nom") or user.get("email"), user.get("id"), t, t))
        lot_id = cur.lastrowid
        for p in cibles:
            _nouveau_brouillon(conn, user, p["nom"], "complement", p["id"], lot_id, "en_attente")
        conn.commit()
    suivi_obj = ia_usage.suivi(user, "prospects", "ao")
    threading.Thread(target=_travail_lot, args=(lot_id, suivi_obj), name="prospect-lot", daemon=True).start()
    log_action(user=user, action="CREATE", module="ao", objet=f"Complément IA prospects · {len(cibles)} fiche(s)", ip=_ip(request))
    return _lot(lot_id)


def _lot(lot_id: int) -> dict:
    with get_db() as conn:
        lot = conn.execute("SELECT * FROM prospect_lots WHERE id=?", (lot_id,)).fetchone()
        if not lot:
            raise HTTPException(404, "Complément introuvable.")
        d = dict(lot)
        # Serveur redémarré pendant le lot : le fil n'existe plus.
        if d["statut"] == "en_cours" and lot_id not in _LOTS_VIVANTS:
            age = (datetime.now(_PARIS) - datetime.fromisoformat(d["updated_at"]).replace(tzinfo=_PARIS)).total_seconds()
            if age > 120:
                conn.execute("UPDATE prospect_lots SET statut='interrompu', updated_at=? WHERE id=?", (_maintenant(), lot_id))
                conn.execute("UPDATE prospect_brouillons SET statut='erreur', erreur='Complément interrompu (redémarrage du serveur).', "
                             "updated_at=? WHERE lot_id=? AND statut IN ('en_attente','en_cours')", (_maintenant(), lot_id))
                conn.commit()
                d["statut"] = "interrompu"
        d["prets"] = conn.execute("SELECT COUNT(*) FROM prospect_brouillons WHERE lot_id=? AND statut='pret'", (lot_id,)).fetchone()[0]
        return d


@router.get("/lots/{lot_id}")
def lire_lot(lot_id: int, request: Request):
    _require(request)
    return _lot(lot_id)


@router.post("/lots/{lot_id}/annuler")
def annuler_lot(lot_id: int, request: Request):
    user = _require(request)
    with get_db() as conn:
        conn.execute("UPDATE prospect_lots SET statut='annule', updated_at=? WHERE id=? AND statut='en_cours'", (_maintenant(), lot_id))
        conn.execute("UPDATE prospect_brouillons SET statut='abandonne', updated_at=? WHERE lot_id=? AND statut='en_attente'",
                     (_maintenant(), lot_id))
        conn.commit()
    log_action(user=user, action="CANCEL", module="ao", objet="Complément IA prospects", ip=_ip(request))
    return _lot(lot_id)


# ── Décision : langage naturel, découverte, score, comparaison ─────────

def _referentiel_requete(conn) -> dict:
    return {
        "domaines": [{"code": d["code"], "libelle": d["libelle"]} for d in _domaines(conn)],
        "pays": [r[0] for r in conn.execute("SELECT DISTINCT pays FROM prospects WHERE COALESCE(pays,'')<>'' ORDER BY pays")],
        "confiances": prospect_referentiels()["confiances"],
        "statuts": [{"code": x["code"], "libelle": x["libelle"]} for x in _statuts(conn, tous=False)],
    }


@router.post("/interpreter")
async def interpreter(request: Request):
    """Une phrase → des filtres (domaines, pays, confiance, étapes, mots-clés)."""
    user = _require(request)
    texte = str((await request.json()).get("texte") or "").strip()[:500]
    if len(texte) < 2:
        raise HTTPException(400, "Demande trop courte.")
    with get_db() as conn:
        ref = _referentiel_requete(conn)
    with ia_usage.suivi(user, "prospects", "ao"):
        return pdec.interpreter(texte, ref)


def _travail_decouverte(bid: int, texte: str, suivi_obj) -> None:
    try:
        with get_db() as conn:
            domaines = _domaines(conn)
        with suivi_obj:
            societes = pdec.decouvrir(texte, domaines)
        with get_db() as conn:
            conn.execute("UPDATE prospect_brouillons SET statut='pret', fiche=?, updated_at=? WHERE id=?",
                         (json.dumps({"societes": societes}, ensure_ascii=False), _maintenant(), bid))
            conn.commit()
    except Exception as e:
        _echec_brouillon(bid, e)


@router.post("/decouvrir")
async def decouvrir(request: Request):
    """Rien en base : chercher de nouvelles sociétés sur le web (liste à trier)."""
    user = _require(request)
    texte = str((await request.json()).get("texte") or "").strip()[:400]
    if len(texte) < 3:
        raise HTTPException(400, "Demande trop courte.")
    with get_db() as conn:
        bid = _nouveau_brouillon(conn, user, texte, "decouverte")
        conn.commit()
    suivi_obj = ia_usage.suivi(user, "prospects", "ao")
    threading.Thread(target=_travail_decouverte, args=(bid, texte, suivi_obj), name="prospect-decouverte", daemon=True).start()
    log_action(user=user, action="CREATE", module="ao", objet=f"Découverte IA prospects · {texte[:80]}", ip=_ip(request))
    return {"id": bid, "statut": "en_cours"}


_SCORE_PAQUET = 12


def _travail_score(lot_id: int, ids: list[int], suivi_obj) -> None:
    _LOTS_VIVANTS.add(lot_id)
    try:
        with get_db() as conn:
            profil = pdec.profil_achats(conn)
        with suivi_obj:
            for i in range(0, len(ids), _SCORE_PAQUET):
                with get_db() as conn:
                    lot = conn.execute("SELECT statut FROM prospect_lots WHERE id=?", (lot_id,)).fetchone()
                    if not lot or lot["statut"] != "en_cours":
                        return
                    paquet = [_prospect_api(r) for r in conn.execute(
                        _SELECT + " WHERE p.id IN (%s)" % ",".join("?" * len(ids[i:i + _SCORE_PAQUET])), (0, *ids[i:i + _SCORE_PAQUET]))]
                ok = 0
                try:
                    res = pdec.scorer(paquet, profil)
                    with get_db() as conn:
                        for r in res:
                            conn.execute("UPDATE prospects SET score=?, score_justification=?, score_le=? WHERE id=?",
                                         (r["score"], r["justification"], _maintenant(), r["id"]))
                        conn.commit()
                    ok = len(res)
                except Exception:
                    ok = 0
                with get_db() as conn:
                    conn.execute("UPDATE prospect_lots SET faits=faits+?, erreurs=erreurs+?, updated_at=? WHERE id=?",
                                 (len(paquet), len(paquet) - ok, _maintenant(), lot_id))
                    conn.commit()
        with get_db() as conn:
            conn.execute("UPDATE prospect_lots SET statut='termine', updated_at=? WHERE id=? AND statut='en_cours'", (_maintenant(), lot_id))
            conn.commit()
    except Exception:
        with get_db() as conn:
            conn.execute("UPDATE prospect_lots SET statut='interrompu', updated_at=? WHERE id=?", (_maintenant(), lot_id))
            conn.commit()
    finally:
        _LOTS_VIVANTS.discard(lot_id)


@router.post("/scorer")
async def lancer_scores(request: Request):
    """Score de pertinence de tous les prospects (ou de ceux désignés), en tâche de fond."""
    user = _require(request)
    body = await request.json() if (request.headers.get("content-type") or "").startswith("application/json") else {}
    ids = [int(x) for x in (body.get("ids") or []) if str(x).isdigit()]
    if pia._client() is None:
        raise HTTPException(503, "Score IA indisponible — clé ANTHROPIC_API_KEY absente du serveur.")
    with get_db() as conn:
        if conn.execute("SELECT 1 FROM prospect_lots WHERE statut='en_cours'").fetchone():
            raise HTTPException(409, "Un traitement IA est déjà en cours.")
        cibles = ids or [r[0] for r in conn.execute("SELECT id FROM prospects ORDER BY id")]
        if not cibles:
            raise HTTPException(400, "Aucun prospect à scorer.")
        t = _maintenant()
        cur = conn.execute("INSERT INTO prospect_lots (libelle, type, total, statut, created_by, created_by_id, created_at, updated_at) "
                           "VALUES ('Score SIFA', 'score', ?, 'en_cours', ?,?,?,?)",
                           (len(cibles), user.get("nom") or user.get("email"), user.get("id"), t, t))
        lot_id = cur.lastrowid
        conn.commit()
    suivi_obj = ia_usage.suivi(user, "prospects", "ao")
    threading.Thread(target=_travail_score, args=(lot_id, cibles, suivi_obj), name="prospect-score", daemon=True).start()
    log_action(user=user, action="CREATE", module="ao", objet=f"Score IA prospects · {len(cibles)} fiche(s)", ip=_ip(request))
    return _lot(lot_id)


@router.post("/comparer")
async def comparer(request: Request):
    """Synthèse IA de 2 ou 3 prospects, au regard des achats de l'entreprise."""
    user = _require(request)
    body = await request.json()
    ids = [int(x) for x in (body.get("ids") or []) if str(x).isdigit()][:3]
    if len(ids) < 2:
        raise HTTPException(400, "Choisir 2 ou 3 prospects.")
    with get_db() as conn:
        ps = [_lire(conn, i) for i in ids]
        profil = pdec.profil_achats(conn)
    try:
        with ia_usage.suivi(user, "prospects", "ao"):
            synthese = pdec.comparer(ps, str(body.get("question") or ""), profil)
    except pia.ErreurProspectIA as e:
        raise HTTPException(502, str(e))
    return {"synthese": synthese}


@router.post("/groupe/statut")
async def statut_groupe(request: Request):
    """Change l'étape de plusieurs prospects (sélection). L'étape « fournisseur »
    n'est pas posée ainsi : elle passe par la création de l'entrée du carnet."""
    user = _require(request)
    body = await request.json()
    ids = [int(x) for x in (body.get("ids") or []) if str(x).isdigit()][:200]
    statut = str(body.get("statut") or "")
    with get_db() as conn:
        st = conn.execute("SELECT code, libelle, role FROM prospect_statuts WHERE code=?", (statut,)).fetchone()
        if not st:
            raise HTTPException(400, "Statut inconnu.")
        if st["role"] == "converti":
            raise HTTPException(400, "« Passer en fournisseur » se fait fiche par fiche.")
        if not ids:
            raise HTTPException(400, "Aucun prospect sélectionné.")
        t = _maintenant()
        ph = ",".join("?" * len(ids))
        n = conn.execute(
            f"UPDATE prospects SET statut=?, updated_at=?, "
            f"contacte_le=CASE WHEN ?='contacte' THEN COALESCE(contacte_le, ?) ELSE contacte_le END WHERE id IN ({ph})",
            (statut, t, st["role"] or "", t, *ids)).rowcount
        conn.commit()
        rows = conn.execute(_SELECT + f" WHERE p.id IN ({ph})", (user.get("id") or 0, *ids)).fetchall()
    log_action(user=user, action="UPDATE", module="ao", objet=f"Prospects · {n} fiche(s) → {st['libelle']}", ip=_ip(request))
    return [_prospect_api(r) for r in rows]


@router.get("/brouillons/{bid}")
def lire_brouillon(bid: int, request: Request):
    _require(request)
    with get_db() as conn:
        row = conn.execute("SELECT * FROM prospect_brouillons WHERE id=?", (bid,)).fetchone()
        if not row:
            raise HTTPException(404, "Brouillon introuvable.")
        d = dict(row)
        if d["statut"] == "en_cours" and not d.get("lot_id") and d.get("updated_at"):
            age = (datetime.now(_PARIS) - datetime.fromisoformat(d["updated_at"]).replace(tzinfo=_PARIS)).total_seconds()
            if age > _BROUILLON_PERIME_S:
                d["statut"], d["erreur"] = "erreur", "Recherche interrompue (redémarrage du serveur). Relancer."
                conn.execute("UPDATE prospect_brouillons SET statut='erreur', erreur=? WHERE id=?", (d["erreur"], bid))
                conn.commit()
        d["fiche"] = _charger_json(d.get("fiche"), {}) or None
        d["champs"] = _charger_json(d.get("champs"), [])
        # Doublons et homonymes déjà en base : à trancher avant de valider.
        d["doublons"] = []
        if d["fiche"] and d.get("type") == "decouverte":
            existants = [dict(r) for r in conn.execute("SELECT id, nom, ville, pays, site_web, groupe FROM prospects")]
            for soc in d["fiche"].get("societes") or []:
                c = pdb.doublons(soc, existants)
                soc["deja"] = c[0]["id"] if c and not c[0]["homonyme"] and c[0]["score"] >= 1 else None
        elif d["fiche"] and not d.get("prospect_id"):
            existants = [dict(r) for r in conn.execute("SELECT id, nom, ville, pays, site_web, groupe FROM prospects")]
            d["doublons"] = pdb.doublons(d["fiche"], existants)
        return d


@router.post("/doublons")
async def chercher_doublons(request: Request):
    _require(request)
    body = await request.json()
    with get_db() as conn:
        existants = [dict(r) for r in conn.execute("SELECT id, nom, ville, pays, site_web, groupe FROM prospects")]
    ex = body.get("exclure")
    return pdb.doublons(body.get("fiche") or {}, existants, int(ex) if str(ex or "").isdigit() else None)


@router.post("/brouillons/{bid}/abandonner")
def abandonner_brouillon(bid: int, request: Request):
    _require(request)
    with get_db() as conn:
        conn.execute("UPDATE prospect_brouillons SET statut='abandonne', updated_at=? WHERE id=?", (_maintenant(), bid))
        conn.commit()
    return {"ok": True}


# ── Création / modification ────────────────────────────────────────────

def _fermer_brouillon(conn, bid) -> None:
    if bid:
        conn.execute("UPDATE prospect_brouillons SET statut='valide', updated_at=? WHERE id=?", (_maintenant(), int(bid)))


@router.post("")
async def creer(request: Request):
    user = _require(request)
    body = await request.json()
    with get_db() as conn:
        fiche = pia.normaliser_fiche(body, _codes_domaines(conn))
        if not fiche["nom"]:
            raise HTTPException(400, "Nom du prospect obligatoire.")
        cols = _colonnes(fiche)
        t = _maintenant()
        cols.update({"statut": _statut_role(conn, "initial", "a_contacter"), "origine": "ia" if body.get("brouillon_id") else "manuel",
                     "notes": str(body.get("notes") or "")[:4000] or None,
                     "created_at": t, "updated_at": t, "created_by": user.get("nom") or user.get("email")})
        try:
            cur = conn.execute(
                f"INSERT INTO prospects ({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                tuple(cols.values()))
        except Exception:
            raise HTTPException(409, f"« {fiche['nom']} » existe déjà pour ce pays.")
        _fermer_brouillon(conn, body.get("brouillon_id"))
        conn.commit()
        out = _lire(conn, cur.lastrowid, user.get("id"))
    log_action(user=user, action="CREATE", module="ao", objet=f"Prospect · {fiche['nom']}", ip=_ip(request))
    _logo_en_fond(out["id"])
    return out


# ── Pipeline : statuts (référentiel éditable) ──────────────────────────

def _statut_corps(body: dict) -> tuple[str, int]:
    libelle = str(body.get("libelle") or "").strip()[:60]
    if not libelle:
        raise HTTPException(400, "Libellé du statut obligatoire.")
    try:
        ordre = int(body.get("ordre") or 100)
    except (TypeError, ValueError):
        ordre = 100
    return libelle, ordre


@router.post("/statuts")
async def creer_statut(request: Request):
    user = _require(request)
    libelle, ordre = _statut_corps(await request.json())
    code = re.sub(r"[^a-z0-9]+", "_", libelle.lower().encode("ascii", "ignore").decode()).strip("_")[:40] or "statut"
    with get_db() as conn:
        base, n = code, 2
        while conn.execute("SELECT 1 FROM prospect_statuts WHERE code=?", (code,)).fetchone():
            code, n = f"{base}_{n}", n + 1
        t = _maintenant()
        conn.execute("INSERT INTO prospect_statuts (code, libelle, ordre, actif, created_at, updated_at) VALUES (?,?,?,1,?,?)",
                     (code, libelle, ordre, t, t))
        conn.commit()
        out = _statuts(conn)
    log_action(user=user, action="CREATE", module="ao", objet=f"Statut prospect · {libelle}", ip=_ip(request))
    return out


@router.put("/statuts/{sid}")
async def modifier_statut(sid: int, request: Request):
    user = _require(request)
    body = await request.json()
    libelle, ordre = _statut_corps(body)
    actif = 0 if body.get("actif") in (False, 0, "0") else 1
    with get_db() as conn:
        row = conn.execute("SELECT role FROM prospect_statuts WHERE id=?", (sid,)).fetchone()
        if not row:
            raise HTTPException(404, "Statut introuvable.")
        if row["role"] and not actif:
            raise HTTPException(409, "Étape utilisée par l'application : elle reste active.")
        conn.execute("UPDATE prospect_statuts SET libelle=?, ordre=?, actif=?, updated_at=? WHERE id=?",
                     (libelle, ordre, actif, _maintenant(), sid))
        conn.commit()
        out = _statuts(conn)
    log_action(user=user, action="UPDATE", module="ao", objet=f"Statut prospect · {libelle}", ip=_ip(request))
    return out


@router.delete("/statuts/{sid}")
def supprimer_statut(sid: int, request: Request):
    user = _require(request)
    with get_db() as conn:
        row = conn.execute("SELECT code, libelle, role FROM prospect_statuts WHERE id=?", (sid,)).fetchone()
        if not row:
            raise HTTPException(404, "Statut introuvable.")
        if row["role"]:
            raise HTTPException(409, "Étape utilisée par l'application : elle ne se supprime pas.")
        n = conn.execute("SELECT COUNT(*) FROM prospects WHERE statut=?", (row["code"],)).fetchone()[0]
        if n:
            raise HTTPException(409, f"Statut porté par {n} prospect(s) — le désactiver plutôt.")
        conn.execute("DELETE FROM prospect_statuts WHERE id=?", (sid,))
        conn.commit()
        out = _statuts(conn)
    log_action(user=user, action="DELETE", module="ao", objet=f"Statut prospect · {row['libelle']}", ip=_ip(request))
    return out


# ── Journal des échanges, relance, favoris ─────────────────────────────

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _echanges(conn, pid: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT id, prospect_id, type, date_echange, contenu, auteur, created_at FROM prospect_echanges "
        "WHERE prospect_id=? ORDER BY date_echange DESC, id DESC", (pid,))]


def ajouter_echange(conn, pid: int, user: dict, type_: str, contenu: str, date: str = "") -> None:
    """Consigne un échange (aussi appelé par l'email de contact)."""
    conn.execute(
        "INSERT INTO prospect_echanges (prospect_id, type, date_echange, contenu, auteur, auteur_id, created_at) VALUES (?,?,?,?,?,?,?)",
        (pid, type_, date or _maintenant()[:10], (contenu or "")[:4000] or None,
         user.get("nom") or user.get("email"), user.get("id"), _maintenant()))


@router.get("/{pid}/echanges")
def lister_echanges(pid: int, request: Request):
    _require(request)
    with get_db() as conn:
        _lire(conn, pid)
        return _echanges(conn, pid)


@router.post("/{pid}/echanges")
async def creer_echange(pid: int, request: Request):
    user = _require(request)
    body = await request.json()
    types = {t["code"] for t in prospect_referentiels()["types_echange"]}
    type_ = str(body.get("type") or "")
    if type_ not in types:
        raise HTTPException(400, "Type d'échange inconnu.")
    date = str(body.get("date") or "")[:10]
    if date and not _DATE.match(date):
        raise HTTPException(400, "Date invalide — format AAAA-MM-JJ.")
    contenu = str(body.get("contenu") or "").strip()
    if type_ == "note" and not contenu:
        raise HTTPException(400, "Note vide.")
    relance = body.get("relance_le")
    with get_db() as conn:
        p = _lire(conn, pid)
        ajouter_echange(conn, pid, user, type_, contenu, date)
        if relance is not None:
            relance = str(relance)[:10]
            if relance and not _DATE.match(relance):
                raise HTTPException(400, "Date de relance invalide — format AAAA-MM-JJ.")
            conn.execute("UPDATE prospects SET relance_le=?, updated_at=? WHERE id=?", (relance or None, _maintenant(), pid))
        conn.commit()
        out = {"prospect": _lire(conn, pid, user.get("id")), "echanges": _echanges(conn, pid)}
    log_action(user=user, action="CREATE", module="ao", objet=f"Échange prospect · {p['nom']} · {type_}", ip=_ip(request))
    return out


@router.delete("/echanges/{eid}")
def supprimer_echange(eid: int, request: Request):
    user = _require(request)
    with get_db() as conn:
        row = conn.execute("SELECT prospect_id FROM prospect_echanges WHERE id=?", (eid,)).fetchone()
        if not row:
            raise HTTPException(404, "Échange introuvable.")
        conn.execute("DELETE FROM prospect_echanges WHERE id=?", (eid,))
        conn.commit()
        pid = row["prospect_id"]
        return {"prospect": _lire(conn, pid, user.get("id")), "echanges": _echanges(conn, pid)}


@router.patch("/{pid}/relance")
async def changer_relance(pid: int, request: Request):
    user = _require(request)
    relance = str((await request.json()).get("relance_le") or "")[:10]
    if relance and not _DATE.match(relance):
        raise HTTPException(400, "Date de relance invalide — format AAAA-MM-JJ.")
    with get_db() as conn:
        _lire(conn, pid)
        conn.execute("UPDATE prospects SET relance_le=?, updated_at=? WHERE id=?", (relance or None, _maintenant(), pid))
        conn.commit()
        return _lire(conn, pid, user.get("id"))


@router.post("/{pid}/favori")
async def changer_favori(pid: int, request: Request):
    user = _require(request)
    oui = bool((await request.json()).get("favori"))
    with get_db() as conn:
        _lire(conn, pid)
        if oui:
            conn.execute("INSERT OR IGNORE INTO prospect_favoris (user_id, prospect_id, created_at) VALUES (?,?,?)",
                         (user.get("id"), pid, _maintenant()))
        else:
            conn.execute("DELETE FROM prospect_favoris WHERE user_id=? AND prospect_id=?", (user.get("id"), pid))
        conn.commit()
        return _lire(conn, pid, user.get("id"))


# ── Logo de l'entreprise ───────────────────────────────────────────────

def _logo_maj(pid: int, trouve, source_si_trouve: str = "auto") -> None:
    with get_db() as conn:
        if trouve:
            nom = plogos.enregistrer(pid, *trouve)
            conn.execute("UPDATE prospects SET logo_fichier=?, logo_source=?, logo_le=? WHERE id=?",
                         (nom, source_si_trouve, _maintenant(), pid))
        else:
            conn.execute("UPDATE prospects SET logo_source=CASE WHEN logo_fichier IS NULL THEN 'absent' ELSE logo_source END, "
                         "logo_le=? WHERE id=?", (_maintenant(), pid))
        conn.commit()


def _logo_en_fond(pid: int) -> None:
    """Après une création ou une validation IA : cherche le logo sans bloquer
    l'enregistrement, sauf si un humain en a posé ou retiré un."""
    with get_db() as conn:
        r = conn.execute("SELECT site_web, logo_fichier, logo_source FROM prospects WHERE id=?", (pid,)).fetchone()
    if not r or not r["site_web"] or r["logo_source"] in ("manuel", "retire") or r["logo_fichier"]:
        return

    def travail():
        try:
            _logo_maj(pid, plogos.recuperer(r["site_web"]))
        except Exception:
            pass
    threading.Thread(target=travail, name="prospect-logo", daemon=True).start()


@router.get("/{pid}/logo")
def logo(pid: int, request: Request):
    _require(request)
    with get_db() as conn:
        r = conn.execute("SELECT logo_fichier FROM prospects WHERE id=?", (pid,)).fetchone()
    nom = r["logo_fichier"] if r else None
    if not nom or not re.fullmatch(r"\d+\.(png|svg|jpg|gif|webp|ico)", nom):
        raise HTTPException(404, "Pas de logo.")
    chemin = os.path.join(plogos.DOSSIER, nom)
    if not os.path.isfile(chemin):
        raise HTTPException(404, "Pas de logo.")
    with open(chemin, "rb") as f:
        data = f.read()
    return Response(content=data, media_type=plogos.MIMES[nom.rsplit(".", 1)[1]], headers={
        "Cache-Control": "private, max-age=604800", "X-Content-Type-Options": "nosniff",
        # Un SVG ouvert seul dans un onglet ne peut rien exécuter ni charger.
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"})


@router.post("/{pid}/logo")
async def envoyer_logo(pid: int, request: Request, fichier: UploadFile = File(...)):
    """Remplace le logo par un fichier envoyé à la main (jamais écrasé ensuite)."""
    user = _require(request)
    octets = await fichier.read(plogos.MAX_UPLOAD + 1)
    if len(octets) > plogos.MAX_UPLOAD:
        raise HTTPException(413, "Logo trop lourd — 2 Mo au plus.")
    r = plogos.normaliser(octets)
    if not r:
        raise HTTPException(415, "Image non reconnue — PNG, JPEG, WebP, GIF, ICO ou SVG.")
    with get_db() as conn:
        p = _lire(conn, pid)
    _logo_maj(pid, r, "manuel")
    log_action(user=user, action="UPLOAD", module="ao", objet=f"Logo prospect · {p['nom']}", ip=_ip(request))
    with get_db() as conn:
        return _lire(conn, pid, user.get("id"))


@router.delete("/{pid}/logo")
def retirer_logo(pid: int, request: Request):
    user = _require(request)
    with get_db() as conn:
        p = _lire(conn, pid)
        plogos.supprimer(pid)
        conn.execute("UPDATE prospects SET logo_fichier=NULL, logo_source='retire', logo_le=? WHERE id=?", (_maintenant(), pid))
        conn.commit()
        out = _lire(conn, pid, user.get("id"))
    log_action(user=user, action="DELETE", module="ao", objet=f"Logo prospect · {p['nom']}", ip=_ip(request))
    return out


@router.post("/{pid}/logo/recuperer")
def recuperer_logo(pid: int, request: Request):
    """Cherche le logo sur le site maintenant (15 s au plus)."""
    user = _require(request)
    with get_db() as conn:
        p = _lire(conn, pid)
    if not p.get("site_web"):
        raise HTTPException(400, "Pas de site web sur la fiche.")
    trouve = plogos.recuperer(p["site_web"])
    _logo_maj(pid, trouve)
    with get_db() as conn:
        out = _lire(conn, pid, user.get("id"))
    if not trouve:
        raise HTTPException(404, "Aucun logo trouvé sur le site.")
    return out


def _travail_logos(lot_id: int, ids: list[int]) -> None:
    _LOTS_VIVANTS.add(lot_id)
    try:
        for pid in ids:
            with get_db() as conn:
                lot = conn.execute("SELECT statut FROM prospect_lots WHERE id=?", (lot_id,)).fetchone()
                if not lot or lot["statut"] != "en_cours":
                    return
                r = conn.execute("SELECT site_web FROM prospects WHERE id=?", (pid,)).fetchone()
            trouve = None
            try:
                trouve = plogos.recuperer(r["site_web"]) if r and r["site_web"] else None
                _logo_maj(pid, trouve)
            except Exception:
                trouve = None
            with get_db() as conn:
                conn.execute(f"UPDATE prospect_lots SET faits=faits+1{'' if trouve else ', erreurs=erreurs+1'}, updated_at=? WHERE id=?",
                             (_maintenant(), lot_id))
                conn.commit()
        with get_db() as conn:
            conn.execute("UPDATE prospect_lots SET statut='termine', updated_at=? WHERE id=? AND statut='en_cours'", (_maintenant(), lot_id))
            conn.commit()
    finally:
        _LOTS_VIVANTS.discard(lot_id)


@router.post("/logos")
async def lancer_logos(request: Request):
    """Rattrapage : logos des fiches qui n'en ont pas encore été cherchés
    (avec `tous`, aussi celles où rien n'avait été trouvé). Jamais les logos
    posés ou retirés à la main."""
    user = _require(request)
    body = await request.json() if (request.headers.get("content-type") or "").startswith("application/json") else {}
    sources = "('absent')" if body.get("tous") else "('__')"
    with get_db() as conn:
        if conn.execute("SELECT 1 FROM prospect_lots WHERE statut='en_cours'").fetchone():
            raise HTTPException(409, "Un traitement est déjà en cours.")
        ids = [r[0] for r in conn.execute(
            f"SELECT id FROM prospects WHERE COALESCE(site_web,'')<>'' AND logo_fichier IS NULL "
            f"AND (logo_source IS NULL OR logo_source IN {sources}) ORDER BY id")]
        if not ids:
            raise HTTPException(400, "Aucun logo à chercher : toutes les fiches avec un site ont été traitées.")
        t = _maintenant()
        cur = conn.execute("INSERT INTO prospect_lots (libelle, type, total, statut, created_by, created_by_id, created_at, updated_at) "
                           "VALUES ('Logos', 'logos', ?, 'en_cours', ?,?,?,?)",
                           (len(ids), user.get("nom") or user.get("email"), user.get("id"), t, t))
        lot_id = cur.lastrowid
        conn.commit()
    threading.Thread(target=_travail_logos, args=(lot_id, ids), name="prospect-logos", daemon=True).start()
    log_action(user=user, action="CREATE", module="ao", objet=f"Récupération des logos · {len(ids)} fiche(s)", ip=_ip(request))
    return _lot(lot_id)


@router.get("/{pid}")
def lire(pid: int, request: Request):
    user = _require(request)
    with get_db() as conn:
        return _lire(conn, pid, user.get("id"))


@router.put("/{pid}")
async def modifier(pid: int, request: Request):
    user = _require(request)
    body = await request.json()
    with get_db() as conn:
        avant = _lire(conn, pid)
        fiche = pia.normaliser_fiche(body, _codes_domaines(conn) + [avant.get("domaine_code") or ""])
        if not fiche["nom"]:
            raise HTTPException(400, "Nom du prospect obligatoire.")
        cols = _colonnes(fiche)
        cols["notes"] = str(body.get("notes") if "notes" in body else (avant.get("notes") or ""))[:4000] or None
        cols["updated_at"] = _maintenant()
        try:
            conn.execute(f"UPDATE prospects SET {', '.join(k + '=?' for k in cols)} WHERE id=?",
                         (*cols.values(), pid))
        except Exception:
            raise HTTPException(409, f"« {fiche['nom']} » existe déjà pour ce pays.")
        _fermer_brouillon(conn, body.get("brouillon_id"))
        conn.commit()
        out = _lire(conn, pid, user.get("id"))
    log_action(user=user, action="UPDATE", module="ao", objet=f"Prospect · {fiche['nom']}", ip=_ip(request))
    _logo_en_fond(pid)
    return out


@router.post("/{pid}/fusionner")
async def fusionner(pid: int, request: Request):
    """Complète une fiche existante par une fiche proposée (doublon détecté)."""
    user = _require(request)
    body = await request.json()
    with get_db() as conn:
        p = _lire(conn, pid)
        propose = pia.normaliser_fiche(body.get("fiche") or {}, _codes_domaines(conn) + [p.get("domaine_code") or ""])
        fiche, champs = pdb.fusionner(_fiche_de(p), propose)
        fiche = pia.normaliser_fiche({**fiche, "contacts": fiche["contacts"]}, _codes_domaines(conn) + [p.get("domaine_code") or ""])
        cols = _colonnes(fiche)
        cols["updated_at"] = _maintenant()
        conn.execute(f"UPDATE prospects SET {', '.join(k + '=?' for k in cols)} WHERE id=?", (*cols.values(), pid))
        _fermer_brouillon(conn, body.get("brouillon_id"))
        conn.commit()
        out = _lire(conn, pid, user.get("id"))
    log_action(user=user, action="MERGE", module="ao", objet=f"Prospect · {p['nom']} (fiche fusionnée)", ip=_ip(request))
    _logo_en_fond(pid)
    return {"prospect": out, "champs": champs}


@router.post("/{pid}/score")
async def scorer_un(pid: int, request: Request):
    user = _require(request)
    with get_db() as conn:
        p = _lire(conn, pid)
        profil = pdec.profil_achats(conn)
    try:
        with ia_usage.suivi(user, "prospects", "ao"):
            res = pdec.scorer([p], profil)
    except pia.ErreurProspectIA as e:
        raise HTTPException(502, str(e))
    if not res:
        raise HTTPException(502, "Pas de score rendu par le modèle.")
    with get_db() as conn:
        conn.execute("UPDATE prospects SET score=?, score_justification=?, score_le=? WHERE id=?",
                     (res[0]["score"], res[0]["justification"], _maintenant(), pid))
        conn.commit()
        return _lire(conn, pid, user.get("id"))


@router.patch("/{pid}/statut")
async def changer_statut(pid: int, request: Request):
    user = _require(request)
    body = await request.json()
    statut = str(body.get("statut") or "")
    with get_db() as conn:
        st = conn.execute("SELECT code, libelle, role FROM prospect_statuts WHERE code=?", (statut,)).fetchone()
        if not st:
            raise HTTPException(400, "Statut inconnu.")
        p = _lire(conn, pid)
        t = _maintenant()
        conn.execute(
            "UPDATE prospects SET statut=?, updated_at=?, "
            "contacte_le=CASE WHEN ?='contacte' THEN COALESCE(contacte_le, ?) ELSE contacte_le END WHERE id=?",
            (statut, t, st["role"] or "", t, pid))
        conn.commit()
        out = _lire(conn, pid, user.get("id"))
    log_action(user=user, action="UPDATE", module="ao", objet=f"Prospect · {p['nom']} → {st['libelle']}", ip=_ip(request))
    return out


@router.delete("/{pid}")
def supprimer(pid: int, request: Request):
    user = _require(request)
    with get_db() as conn:
        p = _lire(conn, pid)
        conn.execute("DELETE FROM prospects WHERE id=?", (pid,))
        conn.execute("DELETE FROM prospect_echanges WHERE prospect_id=?", (pid,))
        conn.execute("DELETE FROM prospect_favoris WHERE prospect_id=?", (pid,))
        plogos.supprimer(pid)
        conn.commit()
    log_action(user=user, action="DELETE", module="ao", objet=f"Prospect · {p['nom']}", ip=_ip(request))
    return {"ok": True}


# ── Email de premier contact ───────────────────────────────────────────

@router.post("/{pid}/email")
async def email_type(pid: int, request: Request):
    user = _require(request)
    body = await request.json()
    with get_db() as conn:
        p = _lire(conn, pid)
    langues = {x["code"] for x in prospect_referentiels()["langues"]}
    langue = str(body.get("langue") or p.get("langue") or "en")
    if langue not in langues:
        langue = "en"
    try:
        with ia_usage.suivi(user, "prospects", "ao"):
            mail = pia.rediger_email(p, user, langue, str(body.get("consigne") or ""), str(body.get("objectif") or ""))
    except pia.ErreurProspectIA as e:
        raise HTTPException(502, str(e))
    personnes = [x.get("email") for x in p["contacts"]["personnes"] if x.get("email")]
    mail["a"] = (personnes + p["contacts"]["emails"])[:1]
    mail["langue"] = langue
    return mail


@router.post("/{pid}/email/envoye")
async def email_envoye(pid: int, request: Request):
    """La messagerie de l'utilisateur vient d'être ouverte sur l'email : on le consigne
    au journal, et un prospect « à contacter » passe à l'étape « contacté »."""
    user = _require(request)
    body = await request.json()
    objet = str(body.get("objet") or "").strip()[:200]
    objectifs = {o["code"]: o["libelle"] for o in prospect_referentiels()["objectifs_email"]}
    objectif = objectifs.get(str(body.get("objectif") or ""), "")
    with get_db() as conn:
        p = _lire(conn, pid)
        ajouter_echange(conn, pid, user, "email", " · ".join(x for x in (objectif, "Objet : " + objet if objet else "") if x))
        initial = _statut_role(conn, "initial", "")
        if initial and p["statut"] == initial:
            t = _maintenant()
            conn.execute("UPDATE prospects SET statut=?, contacte_le=COALESCE(contacte_le, ?), updated_at=? WHERE id=?",
                         (_statut_role(conn, "contacte", p["statut"]), t, t, pid))
        conn.commit()
        out = _lire(conn, pid, user.get("id"))
    log_action(user=user, action="SEND", module="ao", objet=f"Email de contact prospect · {p['nom']}", ip=_ip(request))
    return out


# ── Passer en fournisseur ──────────────────────────────────────────────

@router.post("/{pid}/convertir")
async def convertir(pid: int, request: Request):
    """Crée l'entrée du carnet fournisseurs (ou rattache l'existante du même nom)."""
    user = _require(request)
    body = await request.json() if (request.headers.get("content-type") or "").startswith("application/json") else {}
    with get_db() as conn:
        p = _lire(conn, pid)
        if p.get("fournisseur_id"):
            raise HTTPException(409, "Déjà passé en fournisseur.")
        existant = conn.execute("SELECT id FROM fournisseurs_fsc WHERE nom = ? COLLATE NOCASE", (p["nom"],)).fetchone()
        if existant and not body.get("lier_existant"):
            raise HTTPException(409, f"Un fournisseur « {p['nom']} » existe déjà dans le carnet — le rattacher ?")
        if existant:
            fid = existant["id"]
        else:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(fournisseurs_fsc)").fetchall()}
            vals: dict[str, Any] = {"nom": p["nom"]}
            emails = [x.get("email") for x in p["contacts"]["personnes"] if x.get("email")] + p["contacts"]["emails"]
            for col, v in (("ville", p.get("ville")), ("langue_default", p.get("langue")),
                           ("email", emails[0] if emails else None),
                           ("telephone", (p["contacts"]["telephones"] or [None])[0]),
                           ("pays_origine", p.get("pays")), ("groupe", p.get("groupe")),
                           # Un prospect n'est pas réputé certifié FSC.
                           ("has_fsc", 0)):
                if col in cols and v not in (None, ""):
                    vals[col] = v
            cur = conn.execute(
                f"INSERT INTO fournisseurs_fsc ({', '.join(vals)}) VALUES ({','.join('?' * len(vals))})",
                tuple(vals.values()))
            fid = cur.lastrowid
        conn.execute("UPDATE prospects SET fournisseur_id=?, statut=?, updated_at=? WHERE id=?",
                     (fid, _statut_role(conn, "converti", "converti"), _maintenant(), pid))
        conn.commit()
        out = _lire(conn, pid, user.get("id"))
    log_action(user=user, action="CREATE", module="ao",
               objet=f"Fournisseur (depuis prospect) · {p['nom']}", ip=_ip(request))
    return out
