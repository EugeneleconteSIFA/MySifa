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
import re
import threading
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from database import get_db
from app.services import ia_usage
from app.services import prospects_ia as pia
from app.services import prospects_icones as picones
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


def _lire(conn, pid: int) -> dict:
    row = conn.execute(
        """SELECT p.*, f.nom AS fournisseur_nom
           FROM prospects p LEFT JOIN fournisseurs_fsc f ON f.id = p.fournisseur_id
           WHERE p.id=?""", (pid,)).fetchone()
    if not row:
        raise HTTPException(404, "Prospect introuvable.")
    return _prospect_api(row)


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
    _require(request)
    with get_db() as conn:
        rows = conn.execute(
            """SELECT p.*, f.nom AS fournisseur_nom
               FROM prospects p LEFT JOIN fournisseurs_fsc f ON f.id = p.fournisseur_id
               ORDER BY p.nom COLLATE NOCASE""").fetchall()
        brouillons = conn.execute(
            """SELECT id, requete, prospect_id, statut, erreur, created_by, created_at
               FROM prospect_brouillons WHERE statut IN ('en_cours','pret','erreur')
               ORDER BY id DESC LIMIT 20""").fetchall()
        return {
            "prospects": [_prospect_api(r) for r in rows],
            "domaines": _domaines(conn, tous=True),
            "brouillons": [dict(b) for b in brouillons],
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


# ── Recherche IA → brouillon ───────────────────────────────────────────

def _travail_recherche(bid: int, requete: str, indice: str, suivi_obj) -> None:
    """Tâche de fond : remplit le brouillon `bid`. N'échoue jamais en silence."""
    try:
        with get_db() as conn:
            domaines = _domaines(conn)
        with suivi_obj:
            fiche = pia.rechercher_societe(requete, domaines, indice)
        with get_db() as conn:
            conn.execute("UPDATE prospect_brouillons SET statut='pret', fiche=?, updated_at=? WHERE id=?",
                         (json.dumps(fiche, ensure_ascii=False), _maintenant(), bid))
            conn.commit()
    except Exception as e:
        msg = str(e) if isinstance(e, pia.ErreurProspectIA) else f"Recherche interrompue : {type(e).__name__}."
        try:
            with get_db() as conn:
                conn.execute("UPDATE prospect_brouillons SET statut='erreur', erreur=?, updated_at=? WHERE id=?",
                             (msg[:500], _maintenant(), bid))
                conn.commit()
        except Exception:
            pass


@router.post("/recherche")
async def lancer_recherche(request: Request):
    user = _require(request)
    body = await request.json()
    requete = str(body.get("requete") or "").strip()[:200]
    indice = str(body.get("indice") or "").strip()[:500]
    if len(requete) < 2:
        raise HTTPException(400, "Nom de société trop court.")
    pid = body.get("prospect_id")
    with get_db() as conn:
        if pid:
            p = _lire(conn, int(pid))
            indice = indice or ", ".join(x for x in (p.get("ville"), p.get("pays"), p.get("site_web")) if x)
            pid = p["id"]
        t = _maintenant()
        cur = conn.execute(
            """INSERT INTO prospect_brouillons (requete, prospect_id, statut, created_by, created_by_id, created_at, updated_at)
               VALUES (?,?, 'en_cours', ?,?,?,?)""",
            (requete, pid or None, user.get("nom") or user.get("email"), user.get("id"), t, t))
        conn.commit()
        bid = cur.lastrowid
    # Le suivi est ouvert ici (il lit la page et l'API de la requête), puis
    # activé dans le fil de la tâche.
    suivi_obj = ia_usage.suivi(user, "prospects", "ao")
    threading.Thread(target=_travail_recherche, args=(bid, requete, indice, suivi_obj),
                     name="prospect-recherche", daemon=True).start()
    log_action(user=user, action="CREATE", module="ao", objet=f"Recherche IA prospect · {requete}", ip=_ip(request))
    return {"id": bid, "statut": "en_cours"}


@router.get("/brouillons/{bid}")
def lire_brouillon(bid: int, request: Request):
    _require(request)
    with get_db() as conn:
        row = conn.execute("SELECT * FROM prospect_brouillons WHERE id=?", (bid,)).fetchone()
        if not row:
            raise HTTPException(404, "Brouillon introuvable.")
        d = dict(row)
        d["fiche"] = _charger_json(d.get("fiche"), {}) or None
        # Homonymes déjà en base : à montrer avant de valider.
        nom = (d["fiche"] or {}).get("nom") or d["requete"]
        mot = (nom.split() or [""])[0]
        d["proches"] = [dict(r) for r in conn.execute(
            "SELECT id, nom, ville, pays FROM prospects WHERE nom LIKE ? AND id IS NOT ? ORDER BY nom LIMIT 8",
            (f"%{mot}%", d.get("prospect_id")))] if len(mot) >= 3 else []
        return d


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
        cols.update({"statut": "a_contacter", "origine": "ia" if body.get("brouillon_id") else "manuel",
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
        out = _lire(conn, cur.lastrowid)
    log_action(user=user, action="CREATE", module="ao", objet=f"Prospect · {fiche['nom']}", ip=_ip(request))
    return out


@router.get("/{pid}/icone")
def icone(pid: int, request: Request):
    """Icône du site du prospect, téléchargée et gardée par le serveur."""
    _require(request)
    with get_db() as conn:
        row = conn.execute("SELECT site_web FROM prospects WHERE id=?", (pid,)).fetchone()
    trouve = picones.icone(row["site_web"]) if row and row["site_web"] else None
    if not trouve:
        raise HTTPException(404, "Pas d'icône.")
    data, mime = trouve
    return Response(content=data, media_type=mime, headers={
        "Cache-Control": "private, max-age=604800", "X-Content-Type-Options": "nosniff"})


@router.get("/{pid}")
def lire(pid: int, request: Request):
    _require(request)
    with get_db() as conn:
        return _lire(conn, pid)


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
        out = _lire(conn, pid)
    log_action(user=user, action="UPDATE", module="ao", objet=f"Prospect · {fiche['nom']}", ip=_ip(request))
    return out


@router.patch("/{pid}/statut")
async def changer_statut(pid: int, request: Request):
    user = _require(request)
    body = await request.json()
    statut = str(body.get("statut") or "")
    if statut not in {s["code"] for s in prospect_referentiels()["statuts"]}:
        raise HTTPException(400, "Statut inconnu.")
    with get_db() as conn:
        p = _lire(conn, pid)
        t = _maintenant()
        conn.execute(
            "UPDATE prospects SET statut=?, updated_at=?, "
            "contacte_le=CASE WHEN ?='contacte' THEN COALESCE(contacte_le, ?) ELSE contacte_le END WHERE id=?",
            (statut, t, statut, t, pid))
        conn.commit()
        out = _lire(conn, pid)
    log_action(user=user, action="UPDATE", module="ao", objet=f"Prospect · {p['nom']} → {statut}", ip=_ip(request))
    return out


@router.delete("/{pid}")
def supprimer(pid: int, request: Request):
    user = _require(request)
    with get_db() as conn:
        p = _lire(conn, pid)
        conn.execute("DELETE FROM prospects WHERE id=?", (pid,))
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
            mail = pia.rediger_email(p, user, langue, str(body.get("consigne") or ""))
    except pia.ErreurProspectIA as e:
        raise HTTPException(502, str(e))
    personnes = [x.get("email") for x in p["contacts"]["personnes"] if x.get("email")]
    mail["a"] = (personnes + p["contacts"]["emails"])[:1]
    mail["langue"] = langue
    return mail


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
        conn.execute("UPDATE prospects SET fournisseur_id=?, statut='converti', updated_at=? WHERE id=?",
                     (fid, _maintenant(), pid))
        conn.commit()
        out = _lire(conn, pid)
    log_action(user=user, action="CREATE", module="ao",
               objet=f"Fournisseur (depuis prospect) · {p['nom']}", ip=_ip(request))
    return out
