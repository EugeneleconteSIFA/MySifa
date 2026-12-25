"""MySifa — Widgets d'accueil (colonne « Mes widgets » du portail).

Endpoints utilisateur :
  GET    /api/accueil/blocs                 blocs capturables pour cet utilisateur
  GET    /api/accueil/widgets               mes widgets, URL résolue
  POST   /api/accueil/widgets               créer un widget (depuis la capture)
  PATCH  /api/accueil/widgets/{id}          renommer, valeurs, filtres (url_capture), affichage, hauteur
  DELETE /api/accueil/widgets/{id}          supprimer
  PUT    /api/accueil/widgets-ordre         réordonner (liste complète des ids)
  GET    /api/accueil/prefs                 colonne repliée ou non
  PUT    /api/accueil/prefs
  GET    /api/accueil/demandes/applis       applications proposées dans la demande
  POST   /api/accueil/demandes              demande de tableau de bord → tâche
                                            « évolution » assignée aux superadmins

Endpoints superadmin (écran « Widgets et tableaux de bord » de Paramètres) :
  GET    /api/accueil/blocs/admin           tous les blocs, usage, interrupteur
  PATCH  /api/accueil/blocs/admin/{nom}     activer / désactiver la capture
  GET    /api/accueil/blocs/admin/usages    qui a épinglé quels indicateurs
  GET    /api/accueil/blocs/admin/releves   état des relevés quotidiens (contrôle)
  GET    /api/accueil/blocs/admin/releves/{nom}  relevés d'un bloc, jour par jour
  GET    /api/accueil/releves/{nom}         courbe d'un indicateur (relevés, accès du bloc)
  GET    /api/accueil/boutons/admin         grille applis × boutons flottants
  PUT    /api/accueil/boutons/admin         activer / couper un bouton dans une appli

Le serveur ne calcule aucune donnée de bloc : le widget charge la page réelle,
qui applique ses propres droits. Le filtre d'accès ci-dessous sert seulement à
ne pas proposer à la capture un bloc dont la page serait refusée.
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.core.database import get_db
from config import ROLES_ADMIN, ROLES_ADV_CARNET, ROLES_ADV_LECTURE, ROLES_PLANNING_RH_HR_VIEW, ROLES_ERP
from app.services import blocs_registre as reg
from app.services import boutons_flottants as bf
from app.services.auth_service import (
    get_current_user,
    require_superadmin,
    user_has_app_access,
)

router = APIRouter(tags=["accueil-widgets"])

_COLS = ("id, bloc, objet, url_capture, nom, valeurs, affichage, hauteur, ordre,"
         " created_at, updated_at")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


# Applications ouvertes par rôle et non par le contrôle d'accès des applis :
# l'indicateur suit la même règle que la page et son API.
_ACCES_PAR_ROLE = {"erp": ROLES_ERP, "rentabilite": ROLES_ADMIN,
                   "adv": ROLES_ADV_CARNET, "adv_prepa": ROLES_ADV_LECTURE,
                   "heures_rh": ROLES_PLANNING_RH_HR_VIEW}


def _bloc_accessible(user: dict, bloc: reg.Bloc) -> bool:
    if bloc.acces is None:
        return True
    if bloc.acces in _ACCES_PAR_ROLE:
        return user.get("role") in _ACCES_PAR_ROLE[bloc.acces]
    return user_has_app_access(user, bloc.acces)


def _desactives(conn) -> set[str]:
    rows = conn.execute("SELECT bloc FROM blocs_reglages WHERE capturable=0").fetchall()
    return {r["bloc"] for r in rows}


def _bloc_public(nom: str, b: reg.Bloc) -> dict:
    app = reg.APPLIS.get(b.appli)
    return {
        "nom": nom,
        "appli": b.appli,
        # Pastille de l'indicateur : nom, icône et teinte du thème.
        "appli_info": {"libelle": app.libelle, "icone": app.icone, "teinte": app.teinte} if app else None,
        "libelle": b.libelle,
        "type": b.type,
        "objet": b.objet,
        # nombre=False : valeur texte (état, nom), affichée mais sans alerte.
        # ton=True : texte affiché en badge coloré (data-bloc-ton-<cle>).
        # serie : sens (« + » / « - ») d'une valeur suivie jour par jour, sinon None.
        "valeurs": [{"cle": c, "libelle": l, "nombre": c not in b.textes, "ton": c in b.tons,
                     "serie": dict(b.series).get(c)}
                    for c, l in b.valeurs],
        "liste": b.liste,
        "tableau": b.tableau,
        "journee": b.journee,
        "grand": b.grand,
        # Relevés quotidiens : sens par valeur, grand format en courbe.
        "historique": {c: sens for c, sens in b.historique},
        "url": b.url,
    }


def _widget_public(row, user: dict, desactives: set[str]) -> dict:
    w = dict(row)
    try:
        w["valeurs"] = json.loads(w.get("valeurs") or "[]")
    except (TypeError, ValueError):
        w["valeurs"] = []
    r = reg.resoudre(w["bloc"])
    if not r:
        # Bloc supprimé de MySifa : le front retire le widget et prévient.
        w["etat"] = "disparu"
        w["url"] = None
        return w
    nom, bloc = r
    w["bloc"] = nom
    w["url"] = reg.url_widget(nom, w["url_capture"], w.get("objet"))
    w["bloc_info"] = _bloc_public(nom, bloc)
    if nom in desactives:
        w["etat"] = "desactive"
    elif not _bloc_accessible(user, bloc):
        w["etat"] = "inaccessible"
    else:
        w["etat"] = "ok"
    return w


def _dump(modele: BaseModel) -> dict:
    # Pydantic v2 en production, v1 possible sur un poste de dev.
    return modele.model_dump() if hasattr(modele, "model_dump") else modele.dict()


def _get_widget_or_404(conn, widget_id: int, user_id: int):
    row = conn.execute(
        f"SELECT {_COLS} FROM accueil_widgets WHERE id=? AND user_id=?",
        (widget_id, user_id),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Indicateur introuvable.")
    return row


# ─── Modèles ─────────────────────────────────────────────────────────────────

class WidgetCreate(BaseModel):
    bloc: str
    url_capture: str
    objet: Optional[str] = None
    nom: str
    valeurs: list = []
    affichage: str = "valeurs"
    hauteur: str = "m"


class WidgetUpdate(BaseModel):
    nom: Optional[str] = None
    url_capture: Optional[str] = None   # filtres modifiés (bloc_periode…)
    valeurs: Optional[list] = None
    affichage: Optional[str] = None
    hauteur: Optional[str] = None


class Ordre(BaseModel):
    ids: list[int]


class Prefs(BaseModel):
    colonne_repliee: bool


class Demande(BaseModel):
    texte: str
    appli: str
    ecran: Optional[str] = None    # « MyStock › Matières premières › Cartons »
    lien: Optional[str] = None     # adresse interne de l'écran d'origine


class Reglage(BaseModel):
    capturable: bool


class ReglageBouton(BaseModel):
    appli: str
    bouton: str
    actif: bool


# ─── Utilisateur ─────────────────────────────────────────────────────────────

@router.get("/api/accueil/blocs")
def blocs_capturables(request: Request):
    user = get_current_user(request)
    with get_db() as conn:
        desactives = _desactives(conn)
    return {
        "valeurs_max": reg.VALEURS_MAX,
        "blocs": [
            _bloc_public(nom, b)
            for nom, b in reg.BLOCS.items()
            if nom not in desactives and _bloc_accessible(user, b)
        ],
    }


@router.get("/api/accueil/widgets")
def mes_widgets(request: Request):
    user = get_current_user(request)
    with get_db() as conn:
        desactives = _desactives(conn)
        rows = conn.execute(
            f"SELECT {_COLS} FROM accueil_widgets WHERE user_id=? ORDER BY ordre, id",
            (user["id"],),
        ).fetchall()
    return {"widgets": [_widget_public(r, user, desactives) for r in rows]}


@router.post("/api/accueil/widgets")
def creer_widget(body: WidgetCreate, request: Request):
    user = get_current_user(request)
    try:
        w = reg.valider_widget(_dump(body), creation=True)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    bloc = reg.BLOCS[w["bloc"]]
    if not _bloc_accessible(user, bloc):
        raise HTTPException(403, "Accès refusé à l'application de ce bloc.")
    now = _now()
    with get_db() as conn:
        if w["bloc"] in _desactives(conn):
            raise HTTPException(400, "Ce bloc n'est plus capturable.")
        ordre = conn.execute(
            "SELECT COALESCE(MAX(ordre), -1) + 1 FROM accueil_widgets WHERE user_id=?",
            (user["id"],),
        ).fetchone()[0]
        cur = conn.execute(
            "INSERT INTO accueil_widgets (user_id, bloc, objet, url_capture, nom, valeurs,"
            " affichage, hauteur, ordre, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (user["id"], w["bloc"], w["objet"], w["url_capture"], w["nom"],
             json.dumps(w["valeurs"], ensure_ascii=False), w["affichage"], w["hauteur"],
             ordre, now, now),
        )
        conn.commit()
        row = _get_widget_or_404(conn, cur.lastrowid, user["id"])
        return _widget_public(row, user, _desactives(conn))


# Une demande crée une tâche par envoi : de quoi dire ce qu'on veut sans
# pouvoir noyer le gestionnaire de tâches.
DEMANDES_PAR_JOUR = 5
_TITRE_DEMANDE = "Demande de tableau de bord"


@router.get("/api/accueil/demandes/applis")
def applis_demande(request: Request):
    """Les applications du formulaire de demande = les modules du gestionnaire
    de tâches (TACHES_MODULES) : l'application choisie devient le module de la
    tâche créée."""
    from config import taches_modules

    get_current_user(request)
    return {"applis": taches_modules()}


@router.post("/api/accueil/demandes")
def demander_tableau(body: Demande, request: Request):
    """Demande libre d'un indicateur qui n'existe pas encore.

    Ouvert à tous : la tâche est créée au nom du demandeur, même s'il n'a pas
    accès au gestionnaire de tâches, et assignée à tous les superadmins actifs
    (ils la voient dans leur badge « tâches assignées »).
    """
    from config import ROLE_SUPERADMIN, public_base_url, role_label, taches_modules
    from app.routers.taches import creer_tache_pour

    user = get_current_user(request)
    texte = (body.texte or "").strip()
    if len(texte) < 10:
        raise HTTPException(400, "Décrivez votre besoin en quelques mots (10 caractères minimum).")
    if len(texte) > 2000:
        raise HTTPException(400, "Demande trop longue — 2 000 caractères maximum.")
    libelles = {m["code"]: m["label"] for m in taches_modules()}
    appli = (body.appli or "").strip()
    if appli not in libelles:
        raise HTTPException(400, "Choisissez l'application concernée.")
    ecran = " ".join((body.ecran or "").split())[:200]
    lien = (body.lien or "").strip()
    if lien and not reg.url_capture_valide(lien):
        lien = ""
    resume = " ".join(texte.split())
    titre = f"{_TITRE_DEMANDE} — {resume[:80]}{'…' if len(resume) > 80 else ''}"

    with get_db() as conn:
        deja = conn.execute(
            "SELECT COUNT(*) FROM taches WHERE createur_user_id=? AND titre LIKE ?"
            " AND substr(created_at,1,10)=?",
            (user["id"], _TITRE_DEMANDE + "%", _now()[:10]),
        ).fetchone()[0]
        if deja >= DEMANDES_PAR_JOUR:
            raise HTTPException(429, f"{DEMANDES_PAR_JOUR} demandes par jour au maximum — réessayez demain.")
        superadmins = [r["id"] for r in conn.execute(
            "SELECT id FROM users WHERE role=? AND actif=1 ORDER BY id", (ROLE_SUPERADMIN,)
        ).fetchall()]
        if not superadmins:
            raise HTTPException(503, "Aucun administrateur pour recevoir la demande.")
        lignes = [
            texte, "",
            f"Demandeur : {user.get('nom') or user.get('email') or ''} ({role_label(user.get('role'))})",
            f"Application concernée : {libelles[appli]}",
        ]
        if ecran:
            lignes.append(f"Écran concerné : {ecran}")
        if lien:
            # Adresse complète : la tâche se lit aussi hors de MySifa (email,
            # copie dans un message), où un chemin seul ne mène nulle part.
            lignes.append(f"Lien : {public_base_url()}{lien}")
        try:
            creer_tache_pour(
                conn, user, titre=titre, description="\n".join(lignes),
                ttype="evolution", module=appli, service=ROLE_SUPERADMIN,
                assignes=superadmins,
            )
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        conn.commit()
    return {"success": True}


@router.patch("/api/accueil/widgets/{widget_id}")
def modifier_widget(widget_id: int, body: WidgetUpdate, request: Request):
    user = get_current_user(request)
    data = {k: v for k, v in _dump(body).items() if v is not None}
    if not data:
        return {"ok": True}
    with get_db() as conn:
        actuel = _get_widget_or_404(conn, widget_id, user["id"])
        # Les clés de valeurs se contrôlent contre le bloc du widget.
        data["bloc"] = actuel["bloc"]
        try:
            w = reg.valider_widget(data, creation=False)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        if "valeurs" in w and not w["valeurs"]:
            raise HTTPException(400, "Cochez au moins une valeur.")
        # Compact = une valeur : contrôlé sur l'état final, quand l'un des deux change.
        if "hauteur" in w or "valeurs" in w:
            h_fin = w.get("hauteur", actuel["hauteur"])
            if "valeurs" in w:
                n_fin = len(w["valeurs"])
            else:
                try:
                    n_fin = len(json.loads(actuel["valeurs"] or "[]"))
                except (TypeError, ValueError):
                    n_fin = 0
            if h_fin == "s" and n_fin > 1:
                raise HTTPException(400, reg.COMPACT_UNE_VALEUR)
        if "valeurs" in w:
            w["valeurs"] = json.dumps(w["valeurs"], ensure_ascii=False)
        sets, params = [], []
        for col in ("bloc", "nom", "valeurs", "affichage", "hauteur", "url_capture"):
            if col in w:
                sets.append(f"{col}=?")
                params.append(w[col])
        sets.append("updated_at=?")
        params.extend([_now(), widget_id, user["id"]])
        conn.execute(
            f"UPDATE accueil_widgets SET {', '.join(sets)} WHERE id=? AND user_id=?",
            params,
        )
        conn.commit()
        row = _get_widget_or_404(conn, widget_id, user["id"])
        return _widget_public(row, user, _desactives(conn))


@router.delete("/api/accueil/widgets/{widget_id}")
def supprimer_widget(widget_id: int, request: Request):
    user = get_current_user(request)
    with get_db() as conn:
        _get_widget_or_404(conn, widget_id, user["id"])
        conn.execute(
            "DELETE FROM accueil_widgets WHERE id=? AND user_id=?",
            (widget_id, user["id"]),
        )
        conn.commit()
    return {"ok": True}


@router.put("/api/accueil/widgets-ordre")
def reordonner(body: Ordre, request: Request):
    user = get_current_user(request)
    with get_db() as conn:
        mes_ids = {
            r["id"] for r in conn.execute(
                "SELECT id FROM accueil_widgets WHERE user_id=?", (user["id"],)
            ).fetchall()
        }
        if set(body.ids) != mes_ids or len(body.ids) != len(mes_ids):
            raise HTTPException(400, "Ordre incomplet — rechargez la page.")
        for i, wid in enumerate(body.ids):
            conn.execute(
                "UPDATE accueil_widgets SET ordre=? WHERE id=? AND user_id=?",
                (i, wid, user["id"]),
            )
        conn.commit()
    return {"ok": True}


@router.get("/api/accueil/prefs")
def lire_prefs(request: Request):
    user = get_current_user(request)
    with get_db() as conn:
        row = conn.execute(
            "SELECT colonne_repliee FROM accueil_prefs WHERE user_id=?", (user["id"],)
        ).fetchone()
    return {"colonne_repliee": bool(row and row["colonne_repliee"])}


@router.put("/api/accueil/prefs")
def ecrire_prefs(body: Prefs, request: Request):
    user = get_current_user(request)
    with get_db() as conn:
        conn.execute(
            "INSERT INTO accueil_prefs (user_id, colonne_repliee, updated_at) VALUES (?,?,?)"
            " ON CONFLICT(user_id) DO UPDATE SET colonne_repliee=excluded.colonne_repliee,"
            " updated_at=excluded.updated_at",
            (user["id"], 1 if body.colonne_repliee else 0, _now()),
        )
        conn.commit()
    return {"ok": True}


# ─── Superadmin ──────────────────────────────────────────────────────────────

_SOURCES_JS = Path(__file__).resolve().parents[2] / "static" / "mysifa_blocs_sources.js"
_SOURCES_CACHE: dict = {}


def _blocs_avec_source() -> set[str]:
    """Blocs lus par API (table SOURCES de mysifa_blocs_sources.js). Les autres
    chargent leur page hors écran à chaque rafraîchissement — c'est ce que
    Paramètres signale. Relu seulement quand le fichier change."""
    try:
        mtime = _SOURCES_JS.stat().st_mtime
    except OSError:
        return set()
    if _SOURCES_CACHE.get("mtime") != mtime:
        texte = _SOURCES_JS.read_text(encoding="utf-8")
        corps = texte.split("var SOURCES = {", 1)[1].split("\n  };", 1)[0] if "var SOURCES = {" in texte else ""
        _SOURCES_CACHE.update(mtime=mtime, noms=set(re.findall(r'^    "([a-z0-9.\-]+)": function', corps, flags=re.M)))
    return _SOURCES_CACHE["noms"]


def _etat_releves(conn) -> dict:
    from app.services import accueil_releves
    try:
        lignes = {r["bloc"]: r for r in accueil_releves.etat(conn)}
    except Exception:
        lignes = {}   # table pas encore migrée (v1 avant la copie nocturne)
    return lignes


@router.get("/api/accueil/blocs/admin")
def blocs_admin(request: Request):
    from app.services import accueil_releves
    require_superadmin(request)
    with get_db() as conn:
        reglages = {
            r["bloc"]: r for r in conn.execute(
                "SELECT bloc, capturable, updated_at, updated_by FROM blocs_reglages"
            ).fetchall()
        }
        usages = {
            r["bloc"]: r["n"] for r in conn.execute(
                "SELECT bloc, COUNT(*) AS n FROM accueil_widgets GROUP BY bloc"
            ).fetchall()
        }
        # Taille et alertes des indicateurs, par bloc (alias ramenés au nom actuel).
        tailles: dict = {}
        alertes: dict = {}
        for r in conn.execute("SELECT bloc, hauteur, valeurs FROM accueil_widgets").fetchall():
            res = reg.resoudre(r["bloc"])
            nom_b = res[0] if res else r["bloc"]
            t = r["hauteur"] if r["hauteur"] in reg.HAUTEURS else "m"
            tailles.setdefault(nom_b, {"s": 0, "m": 0, "l": 0})[t] += 1
            try:
                vals = json.loads(r["valeurs"] or "[]")
            except (TypeError, ValueError):
                vals = []
            if any((v or {}).get("alerte") for v in vals):
                alertes[nom_b] = alertes.get(nom_b, 0) + 1
        releves = _etat_releves(conn)
    sources = _blocs_avec_source()
    out = []
    for nom, b in reg.BLOCS.items():
        rg = reglages.get(nom)
        n = usages.get(nom, 0) + sum(usages.get(a, 0) for a in b.alias)
        out.append({
            **_bloc_public(nom, b),
            "capturable": bool(rg["capturable"]) if rg else True,
            "nouveau": rg is None,
            "nb_widgets": n,
            "updated_at": rg["updated_at"] if rg else None,
            "updated_by": rg["updated_by"] if rg else None,
            "tailles": tailles.get(nom, {"s": 0, "m": 0, "l": 0}),
            "nb_alertes": alertes.get(nom, 0),
            # api : valeurs lues par une source ; page : page chargée hors écran.
            "lecture": "api" if nom in sources else "page",
            "historique": _historique(nom, b, releves, accueil_releves),
        })
    derniers = [r["dernier"] for r in releves.values() if r["dernier"]]
    return {
        "blocs": out,
        "applis": {k: {"libelle": a.libelle, "icone": a.icone, "teinte": a.teinte} for k, a in reg.APPLIS.items()},
        "releves": {"blocs": len(releves), "attendus": len(accueil_releves.RELEVEURS),
                    "dernier": max(derniers) if derniers else None},
    }


def _historique(nom: str, b, releves: dict, accueil_releves) -> dict:
    """D'où vient la courbe d'un bloc : série en base, relevé quotidien, ou rien."""
    if b.series:
        return {"type": "serie"}
    if nom in accueil_releves.RELEVEURS:
        r = releves.get(nom)
        # objet : bloc relevé une fois par objet existant (accueil_releves.OBJETS).
        return {"type": "releve", "jours": r["jours"] if r else 0, "depuis": r["depuis"] if r else None,
                "dernier": r["dernier"] if r else None, "objet": bool(b.objet)}
    if nom in accueil_releves.RECONSTITUABLES:
        return {"type": "reconstituable", "raison": accueil_releves.RECONSTITUABLES[nom]}
    return {"type": "aucun", "raison": accueil_releves.NON_RELEVES.get(nom, "")}


@router.get("/api/accueil/blocs/admin/releves")
def blocs_releves(request: Request):
    """État des relevés quotidiens (app/services/accueil_releves.py) —
    superadmin. Par bloc : jours relevés, combinaisons suivies, premier jour,
    dernier passage. Sert à vérifier que la boucle tourne en prod.
    Déclarée AVANT `/blocs/admin/{nom}`, comme `usages`."""
    from app.services import accueil_releves
    require_superadmin(request)
    with get_db() as conn:
        try:
            lignes = accueil_releves.etat(conn)
        except Exception:
            lignes = []   # table pas encore migrée
    return {"releves": lignes, "releves_attendus": sorted(accueil_releves.RELEVEURS),
            "reconstituables": accueil_releves.RECONSTITUABLES,
            "non_releves": accueil_releves.NON_RELEVES}


RELEVES_JOURS_MAX = 400


@router.get("/api/accueil/releves/{nom}")
def releves_indicateur(nom: str, request: Request, url: str = "", objet: str = "", jours: int = 30):
    """Relevés d'un bloc pour la courbe d'un indicateur : la combinaison
    (objet, filtres) de son adresse capturée, sur `jours` jours.

    Ouvert à tout utilisateur qui a accès au bloc (même contrôle que la
    capture) : les relevés sont faits en vue complète, comme ce que montrent
    déjà ces applis. Rend {jours: {AAAA-MM-JJ: {cle: n}}, minimums, maximums,
    depuis} ; seules les clés d'historique du bloc sortent."""
    from datetime import date, timedelta
    from app.services.accueil_releves import cle_filtres, filtres_de, peut_voir
    user = get_current_user(request)
    res = reg.resoudre(nom)
    if not res:
        raise HTTPException(404, "Bloc inconnu.")
    nom, b = res
    if not b.historique or not _bloc_accessible(user, b):
        raise HTTPException(404, "Pas d'historique pour ce bloc.")
    # Mêmes droits que le chiffre en direct : le relevé est rejoué sous les
    # droits du demandeur (filtres et objet compris) avant de servir l'historique.
    if not peut_voir(nom, str(objet or ""), filtres_de(url), request):
        raise HTTPException(403, "Historique réservé aux personnes qui voient ce chiffre.")
    try:
        jours = max(1, min(int(jours), 120))
    except (TypeError, ValueError):
        jours = 30
    cles = {c for c, _ in b.historique}
    depuis = (date.today() - timedelta(days=jours - 1)).isoformat()
    filtres = cle_filtres(filtres_de(url))
    with get_db() as conn:
        if nom in _desactives(conn):
            raise HTTPException(404, "Bloc non capturable.")
        rows = []
        try:
            rows = conn.execute(
                "SELECT jour, valeurs, minimums, maximums FROM accueil_releves"
                " WHERE bloc=? AND objet=? AND filtres=? AND jour>=? ORDER BY jour",
                (nom, str(objet or ""), filtres, depuis),
            ).fetchall()
            premier = conn.execute(
                "SELECT MIN(jour) FROM accueil_releves WHERE bloc=? AND objet=? AND filtres=?",
                (nom, str(objet or ""), filtres),
            ).fetchone()[0]
        except Exception:
            premier = None   # table ou colonnes pas encore migrées

    def garder(t):
        try:
            d = json.loads(t or "{}")
        except (TypeError, ValueError):
            return {}
        return {k: v for k, v in (d if isinstance(d, dict) else {}).items() if k in cles}
    out = {"jours": {}, "minimums": {}, "maximums": {}, "depuis": premier}
    for r in rows:
        out["jours"][r["jour"]] = garder(r["valeurs"])
        out["minimums"][r["jour"]] = garder(r["minimums"])
        out["maximums"][r["jour"]] = garder(r["maximums"])
    return out


@router.get("/api/accueil/blocs/admin/releves/{nom}")
def bloc_releves(nom: str, request: Request, jours: int = 90):
    """Relevés d'un bloc sur les `jours` derniers jours — superadmin.

    Une série par combinaison suivie (objet, filtres) : le défaut du bloc, et
    chaque objet ou jeu de filtres qu'un indicateur suit. Chaque combinaison
    porte les noms des indicateurs qui la suivent, pour qu'on sache à quoi
    correspond « objet 3 » sans aller lire la base."""
    from datetime import date, timedelta
    from urllib.parse import parse_qsl
    require_superadmin(request)
    res = reg.resoudre(nom)
    if not res:
        raise HTTPException(404, "Bloc inconnu.")
    nom, b = res
    try:
        jours = max(1, min(int(jours), RELEVES_JOURS_MAX))
    except (TypeError, ValueError):
        jours = 90
    depuis = (date.today() - timedelta(days=jours - 1)).isoformat()
    with get_db() as conn:
        rows = []
        for sql in (
            "SELECT objet, filtres, jour, valeurs, minimums, maximums, maj_le, vu_le FROM accueil_releves",
            # Avant la migration accueil_releves_extremes (v1 jusqu'à la copie nocturne).
            "SELECT objet, filtres, jour, valeurs, '{}' AS minimums, '{}' AS maximums, maj_le, maj_le AS vu_le FROM accueil_releves",
        ):
            try:
                rows = conn.execute(sql + " WHERE bloc=? AND jour>=? ORDER BY jour DESC", (nom, depuis)).fetchall()
                break
            except Exception:
                continue   # colonne ou table absente : forme suivante, sinon aucun relevé
        widgets = conn.execute(
            "SELECT nom, COALESCE(objet, '') AS objet, url_capture FROM accueil_widgets WHERE bloc=?"
            + "".join(" OR bloc=?" for _ in b.alias),
            (nom, *b.alias),
        ).fetchall()
    from app.services.accueil_releves import cle_filtres, filtres_de
    noms_suivis: dict = {}
    for w in widgets:
        k = (str(w["objet"] or ""), cle_filtres(filtres_de(w["url_capture"])))
        noms_suivis.setdefault(k, []).append(w["nom"])
    suivis: dict = {}
    lignes = []
    for r in rows:
        k = (r["objet"], r["filtres"])
        suivis.setdefault(k, None)
        def lire(t):
            try:
                d = json.loads(t or "{}")
                return d if isinstance(d, dict) else {}
            except (TypeError, ValueError):
                return {}
        lignes.append({"objet": r["objet"], "filtres": r["filtres"], "jour": r["jour"],
                       "valeurs": lire(r["valeurs"]), "minimums": lire(r["minimums"]),
                       "maximums": lire(r["maximums"]), "maj_le": r["maj_le"], "vu_le": r["vu_le"]})
    return {
        "bloc": nom,
        "libelle": b.libelle,
        "jours": jours,
        "valeurs": [{"cle": c, "libelle": l} for c, l in b.valeurs if c not in b.textes],
        "suivis": [{"objet": o, "filtres": f, "filtres_lisibles": dict(parse_qsl(f)),
                    "indicateurs": noms_suivis.get((o, f), [])} for (o, f) in suivis],
        "lignes": lignes,
        "heure_figee": accueil_releves_heure(),
    }


def accueil_releves_heure() -> str:
    from app.services.accueil_releves import _heure_figee
    return _heure_figee()


@router.get("/api/accueil/blocs/admin/usages")
def blocs_usages(request: Request):
    """Qui a épinglé quels indicateurs — superadmin uniquement.

    Les tableaux de bord sont personnels : cette vue n'existe que pour piloter
    l'outil (à qui le montrer, qui touchera un bloc qu'on retire). Une ligne
    par utilisateur actif, avec ou sans indicateur ; le détail de chaque
    indicateur : nom donné, bloc et appli d'origine, valeurs et alertes.
    Déclarée AVANT `/blocs/admin/{nom}`, sinon « usages » serait lu comme un nom.
    """
    from config import role_label

    require_superadmin(request)
    with get_db() as conn:
        desactives = _desactives(conn)
        users = conn.execute(
            "SELECT id, nom, email, role, COALESCE(actif, 1) AS actif FROM users"
            " ORDER BY nom COLLATE NOCASE"
        ).fetchall()
        rows = conn.execute(
            "SELECT id, user_id, bloc, objet, nom, valeurs, ordre, created_at, updated_at"
            " FROM accueil_widgets ORDER BY user_id, ordre, id"
        ).fetchall()
    par_user: dict[int, list] = {}
    for r in rows:
        try:
            choisies = json.loads(r["valeurs"] or "[]")
        except (TypeError, ValueError):
            choisies = []
        res = reg.resoudre(r["bloc"])
        bloc = res[1] if res else None
        libelles = dict(bloc.valeurs) if bloc else {}
        valeurs = []
        for v in choisies:
            cle = str((v or {}).get("cle") or "")
            al = (v or {}).get("alerte") or None
            valeurs.append({
                "libelle": libelles.get(cle, cle),
                "alerte": ("%s %s" % (al.get("op"), al.get("seuil"))) if isinstance(al, dict) else None,
            })
        par_user.setdefault(r["user_id"], []).append({
            "id": r["id"],
            "nom": r["nom"],
            "bloc": res[0] if res else r["bloc"],
            "bloc_libelle": bloc.libelle if bloc else None,
            "appli": bloc.appli if bloc else None,
            "etat": ("disparu" if not bloc else "desactive" if res[0] in desactives else "ok"),
            "valeurs": valeurs,
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        })
    out = []
    for u in users:
        ws = par_user.pop(u["id"], [])
        if not ws and not u["actif"]:
            continue    # un compte désactivé sans indicateur n'apprend rien
        out.append({
            "id": u["id"], "nom": u["nom"], "email": u["email"],
            "role": u["role"], "role_libelle": role_label(u["role"]),
            "actif": bool(u["actif"]), "indicateurs": ws,
        })
    return {"utilisateurs": out}


@router.patch("/api/accueil/blocs/admin/{nom}")
def regler_bloc(nom: str, body: Reglage, request: Request):
    user = require_superadmin(request)
    if nom not in reg.BLOCS:
        raise HTTPException(404, "Bloc inconnu.")
    with get_db() as conn:
        conn.execute(
            "INSERT INTO blocs_reglages (bloc, capturable, updated_at, updated_by) VALUES (?,?,?,?)"
            " ON CONFLICT(bloc) DO UPDATE SET capturable=excluded.capturable,"
            " updated_at=excluded.updated_at, updated_by=excluded.updated_by",
            (nom, 1 if body.capturable else 0, _now(), user.get("email") or str(user["id"])),
        )
        conn.commit()
    return {"ok": True}


# ─── Boutons flottants par application (app/services/boutons_flottants.py) ──

@router.get("/api/accueil/boutons/admin")
def boutons_admin(request: Request):
    require_superadmin(request)
    with get_db() as conn:
        return bf.grille(bf.lire_reglages(conn))


@router.put("/api/accueil/boutons/admin")
def regler_bouton(body: ReglageBouton, request: Request):
    user = require_superadmin(request)
    try:
        bf.valider(body.appli, body.bouton)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    with get_db() as conn:
        conn.execute(
            "INSERT INTO boutons_flottants_reglages (appli, bouton, actif, updated_at, updated_by)"
            " VALUES (?,?,?,?,?) ON CONFLICT(appli, bouton) DO UPDATE SET actif=excluded.actif,"
            " updated_at=excluded.updated_at, updated_by=excluded.updated_by",
            (body.appli, body.bouton, 1 if body.actif else 0, _now(),
             user.get("email") or str(user["id"])),
        )
        conn.commit()
        grille = bf.grille(bf.lire_reglages(conn))
    bf.vider_cache()
    return grille
