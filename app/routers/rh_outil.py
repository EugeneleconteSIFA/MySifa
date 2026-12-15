"""MySifa — Outil RH (application MyRH, page /rh).

Liste partagée des employés suivis dans l'onglet « Outil RH » (suivi des
nouveaux employés). Deux listes par employé, piochées dans des catalogues
communs gérés depuis l'onglet :
- les formations, rangées par catégorie, chacune avec ses justificatifs
  attendus (attestation, certificat…), affichés sous la formation ;
- les documents administratifs (pièce d'identité, RIB, règlement signé…).
Un élément du catalogue est « exigé pour » personne, tous les employés
(colonne obligatoire) ou une cible — des SERVICES pour les formations (rôle du
compte), des CONTRATS pour les documents (fiche Paie) —, jamais les deux à la
fois. Il est alors attribué d'office aux employés concernés.
Modules voisins : rh_outil_formations.py (catégories, justificatifs),
rh_outil_pieces.py (pièces jointes), rh_outil_contrat.py (contrat).
Les documents d'un employé peuvent porter des pièces jointes (rh_outil_pieces),
rangées hors de /static sous data/uploads/rh_outil/.
Le contrat (type, début, fin) vit dans la fiche Paie (paie_employes) : l'Outil
RH le crée avec le compte et le modifie (app/routers/rh_outil_contrat.py), sans
jamais toucher aux éléments de salaire.
L'onglet sert au suivi des nouveaux employés : « Nouvel employé » crée le compte
MySifa (mêmes règles que Paramètres › Comptes, fonctions partagées avec
app/routers/auth.py) et l'inscrit au suivi avec sa date d'arrivée.
Accès : quiconque a accès à MyRH (rôle ou exception réglée dans Paramètres).
Créer un compte demande en plus le droit de gérer les comptes (Paramètres).
"""

import re
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from config import (
    ASSIGNABLE_ROLES,
    BASE_DIR,
    CONTRATS_DUREE_INDETERMINEE,
    CONTRATS_TYPES,
    RH_OUTIL_ALERTE_FIN_CONTRAT_JOURS,
    RH_OUTIL_MAX_FILE_MB,
    SUPERADMIN_EMAIL,
    role_label,
    taches_services,
)
from database import get_db
from services.auth_service import (
    can_access_settings_contacts,
    get_current_user,
    hash_password,
    is_real_superadmin,
    user_has_app_access,
)
from services.audit_service import log_action

router = APIRouter(prefix="/api/rh-outil", tags=["rh_outil"])

LIBELLE_MAX = 120

PIECES_ROOT = Path(BASE_DIR) / "data" / "uploads" / "rh_outil"
PIECE_MAX_OCTETS = RH_OUTIL_MAX_FILE_MB * 1024 * 1024
PIECE_NOM_MAX = 180


def _type_fichier(debut: bytes) -> Optional[tuple]:
    """(mime, extension) d'après les premiers octets du fichier, jamais d'après
    son nom ni le Content-Type annoncé par le navigateur. None si refusé."""
    if debut.startswith(b"%PDF-"):
        return ("application/pdf", "pdf")
    if debut.startswith(b"\xff\xd8\xff"):
        return ("image/jpeg", "jpg")
    if debut.startswith(b"\x89PNG\r\n\x1a\n"):
        return ("image/png", "png")
    if debut[:4] == b"RIFF" and debut[8:12] == b"WEBP":
        return ("image/webp", "webp")
    if debut[4:8] == b"ftyp" and debut[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"hevc"):
        return ("image/heic", "heic")
    return None


def _supprimer_fichiers(chemins: list) -> None:
    """Efface les fichiers après le commit ; un fichier déjà absent n'est pas une erreur."""
    for c in chemins:
        try:
            (PIECES_ROOT / c).unlink(missing_ok=True)
        except OSError:
            pass


def _retirer_pieces(conn, where: str, params: tuple) -> list:
    """Supprime les pièces jointes des documents d'employés qui vérifient
    `where` (alias a = rh_outil_membre_documents). `where` est toujours une
    chaîne écrite dans ce module. Renvoie les fichiers à effacer une fois la
    transaction validée."""
    rows = conn.execute(
        f"""SELECT p.id, p.fichier FROM rh_outil_pieces p
              JOIN rh_outil_membre_documents a ON a.id = p.attribution_id
             WHERE p.cible = 'document' AND {where}""",
        params,
    ).fetchall()
    return _effacer_lignes_pieces(conn, rows)


def _retirer_justificatifs(conn, where: str, params: tuple) -> list:
    """Supprime les justificatifs d'employés (et leurs pièces jointes) des
    formations d'employés qui vérifient `where` (alias a =
    rh_outil_membre_formations). Renvoie les fichiers à effacer."""
    rows = conn.execute(
        f"""SELECT p.id, p.fichier FROM rh_outil_pieces p
              JOIN rh_outil_membre_justificatifs mj ON mj.id = p.attribution_id
              JOIN rh_outil_membre_formations a ON a.id = mj.attribution_id
             WHERE p.cible = 'justificatif' AND {where}""",
        params,
    ).fetchall()
    fichiers = _effacer_lignes_pieces(conn, rows)
    conn.execute(
        f"""DELETE FROM rh_outil_membre_justificatifs WHERE attribution_id IN
                (SELECT a.id FROM rh_outil_membre_formations a WHERE {where})""",
        params,
    )
    return fichiers


def _effacer_lignes_pieces(conn, rows) -> list:
    if rows:
        conn.execute(
            f"DELETE FROM rh_outil_pieces WHERE id IN ({','.join('?' * len(rows))})",
            [r["id"] for r in rows],
        )
    return [r["fichier"] for r in rows]


class MembreIn(BaseModel):
    """Suivi d'un compte existant. Arrivée et contrat facultatifs : le
    contrat déjà dans la fiche Paie reste tel quel s'il n'est pas fourni."""
    user_id: int
    date_arrivee: Optional[str] = None
    contrat_type: Optional[str] = None
    contrat_fin: Optional[str] = None
    postes: list[int] = []


class MembrePatch(BaseModel):
    date_arrivee: Optional[str] = None


class NouvelEmployeIn(BaseModel):
    prenom: str
    nom: str
    email: str
    service: str
    password: str
    date_arrivee: str
    contrat_type: str
    contrat_fin: Optional[str] = None
    postes: list[int] = []


class LibelleIn(BaseModel):
    libelle: str
    categorie_id: Optional[int] = None   # formations seulement, à la création


class AttributionIn(BaseModel):
    element_id: int


class ExigeIn(BaseModel):
    """« Exigé pour » : tous les employés, ou une liste de cibles — services
    pour les formations, contrats pour les documents (vide = personne). Les
    deux sont exclusifs : `tous` l'emporte et vide les cibles."""
    tous: bool = False
    cibles: list[str] = []
    # Formations seulement : postes (rh_outil_poste_catalogue.id) en plus des
    # services. Ignoré pour les documents.
    postes: list[int] = []


class AttributionPatch(BaseModel):
    fait: bool


# Listes par employé. Chaque liste = un catalogue + une table de liaison
# employé ↔ élément avec une case « fait ». Les noms de tables et de colonnes
# viennent d'ici, jamais de la requête : les f-strings SQL sont sûres.
LISTES = {
    "formations": {
        "catalogue": "rh_outil_formations",
        "liaison": "rh_outil_membre_formations",
        "fk": "formation_id",
        "exigences": "rh_outil_formation_services",
        "cible": "service",
        # Un employé est dans la cible si le rôle de son compte y est.
        "jointure": "JOIN users u ON u.role = x.cible JOIN rh_outil_membres m ON m.user_id = u.id",
        "categories": True,
        "nom": "formation",
        "catalogue_nom": "catalogue des formations",
        "doublon": "Cette formation existe déjà au catalogue.",
        "introuvable": "Formation introuvable.",
        "deja": "Cet employé a déjà cette formation.",
        "fait": ("faite", "à faire"),
    },
    "documents": {
        "catalogue": "rh_outil_documents",
        "liaison": "rh_outil_membre_documents",
        "fk": "document_id",
        "exigences": "rh_outil_document_contrats",
        "cible": "contrat",
        "piece": True,   # réglage « pièce jointe exigée » (colonne piece_exigee)
        # Un employé est dans la cible si le contrat de sa fiche Paie y est.
        "jointure": ("JOIN paie_employes pe ON pe.contrat_type = x.cible "
                     "JOIN rh_outil_membres m ON m.user_id = pe.user_id"),
        "nom": "document",
        "catalogue_nom": "catalogue des documents administratifs",
        "doublon": "Ce document existe déjà au catalogue.",
        "introuvable": "Document introuvable.",
        "deja": "Cet employé a déjà ce document.",
        "fait": ("vérifié", "à vérifier"),
    },
}


def _liste(liste: str) -> dict:
    cfg = LISTES.get(liste)
    if not cfg:
        raise HTTPException(404, "Liste inconnue.")
    return cfg



def _piece_json(pc) -> dict:
    return {"id": pc["id"], "nom": pc["nom"], "mime": pc["mime"], "taille": pc["taille"],
            "ajoute_le": pc["ajoute_le"], "ajoute_par": pc["ajoute_par"]}


def _require(request: Request) -> dict:
    u = get_current_user(request)
    if not user_has_app_access(u, "myrh"):
        raise HTTPException(status_code=403, detail="Accès réservé à MyRH")
    return u


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _libelle(brut: str) -> str:
    libelle = " ".join((brut or "").split())
    if not libelle:
        raise HTTPException(400, "Intitulé vide.")
    if len(libelle) > LIBELLE_MAX:
        raise HTTPException(400, f"Intitulé trop long — {LIBELLE_MAX} caractères maximum.")
    return libelle


def _membre(conn, membre_id: int):
    row = conn.execute(
        """SELECT m.id, u.nom FROM rh_outil_membres m
             JOIN users u ON u.id = m.user_id WHERE m.id=?""",
        (membre_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Employé introuvable dans la liste.")
    return row


def _attribuer_obligatoires(conn, membre_id: Optional[int] = None,
                            liste: Optional[str] = None, element_id: Optional[int] = None) -> int:
    """Attribue les éléments obligatoires qui manquent (case « fait » décochée).

    Filtrable par employé, par liste et par élément ; sans filtre, rattrape
    tout. Ne retire jamais rien. Renvoie le nombre d'attributions créées.
    """
    n = 0
    for cle, cfg in LISTES.items():
        if liste and cle != liste:
            continue
        where, params = ["e.obligatoire = 1"], [_now()]
        if membre_id is not None:
            where.append("m.id = ?"); params.append(membre_id)
        if element_id is not None:
            where.append("e.id = ?"); params.append(element_id)
        n += conn.execute(
            f"""INSERT OR IGNORE INTO {cfg['liaison']} (membre_id, {cfg['fk']}, fait, ajoute_le)
                SELECT m.id, e.id, 0, ?
                  FROM rh_outil_membres m CROSS JOIN {cfg['catalogue']} e
                 WHERE {' AND '.join(where)}""",
            params,
        ).rowcount
    return n


def _attribuer_par_cible(conn, membre_id: Optional[int] = None, liste: Optional[str] = None,
                        element_id: Optional[int] = None, cible: Optional[str] = None) -> int:
    """Attribue les éléments exigés pour une cible (service pour les
    formations, contrat pour les documents) aux employés de cette cible qui
    ne les ont pas encore. Filtrable par employé, liste, élément et cible. Ne
    retire jamais rien. Renvoie le nombre d'attributions créées."""
    n = 0
    for cle, cfg in LISTES.items():
        if liste and cle != liste:
            continue
        where, params = ["1=1"], [_now()]
        if membre_id is not None:
            where.append("m.id = ?"); params.append(membre_id)
        # Colonnes renommées `element_id` / `cible` dans la sous-requête :
        # chaque morceau de la clause reste une chaîne littérale (garde-fou
        # tests/test_sql_where_dynamique.py).
        if element_id is not None:
            where.append("x.element_id = ?"); params.append(element_id)
        if cible is not None:
            where.append("x.cible = ?"); params.append(cible)
        n += conn.execute(
            f"""INSERT OR IGNORE INTO {cfg['liaison']} (membre_id, {cfg['fk']}, fait, ajoute_le)
                SELECT DISTINCT m.id, x.element_id, 0, ?
                  FROM (SELECT {cfg['fk']} AS element_id, {cfg['cible']} AS cible
                          FROM {cfg['exigences']}) x
                  {cfg['jointure']}
                 WHERE {' AND '.join(where)}""",
            params,
        ).rowcount
    return n


def _justificatifs_lies(conn, paires) -> int:
    """Crée les cases de justificatifs pour chaque paire (membre_id,
    formation_id) dont l'attribution de formation vient d'être créée."""
    n = 0
    for membre_id, formation_id in paires:
        n += conn.execute(
            """INSERT OR IGNORE INTO rh_outil_membre_justificatifs (attribution_id, justificatif_id, fait, ajoute_le)
               SELECT a.id, j.id, 0, ? FROM rh_outil_membre_formations a
                 JOIN rh_outil_formation_justificatifs j ON j.formation_id = a.formation_id
                WHERE a.membre_id = ? AND a.formation_id = ?""",
            (_now(), membre_id, formation_id),
        ).rowcount
    return n


# ── Postes (intitulés de poste, MyRH › Catalogues › Postes) ──
# Un poste appartient à un service ; un employé suivi en occupe zéro, un ou
# plusieurs ; une formation peut être exigée pour un poste.

def _postes_liste(conn) -> list:
    """Catalogue des postes, avec le nombre d'employés et de formations."""
    return [
        {"id": r["id"], "libelle": r["libelle"], "service": r["service"],
         "service_label": role_label(r["service"]),
         "nb_employes": r["nb_employes"], "nb_formations": r["nb_formations"]}
        for r in conn.execute(
            """SELECT p.id, p.libelle, p.service,
                      (SELECT COUNT(*) FROM rh_outil_membre_poste mp WHERE mp.poste_id = p.id) AS nb_employes,
                      (SELECT COUNT(*) FROM rh_outil_formation_poste fp WHERE fp.poste_id = p.id) AS nb_formations
                 FROM rh_outil_poste_catalogue p
                ORDER BY p.service, p.libelle COLLATE NOCASE"""
        ).fetchall()
    ]


def _postes_valides(conn, ids) -> list:
    """Identifiants de postes dédoublonnés, tous existants. Erreur 400 sinon."""
    voulus = sorted({int(i) for i in (ids or [])})
    for pid in voulus:
        if not conn.execute("SELECT 1 FROM rh_outil_poste_catalogue WHERE id=?", (pid,)).fetchone():
            raise HTTPException(400, "Poste inconnu.")
    return voulus


def _poser_postes(conn, membre_id: int, ids) -> None:
    for pid in ids:
        conn.execute("INSERT OR IGNORE INTO rh_outil_membre_poste (membre_id, poste_id, ajoute_le) VALUES (?,?,?)",
                     (membre_id, pid, _now()))


def _attribuer_par_poste(conn, membre_id: Optional[int] = None, element_id: Optional[int] = None,
                         poste_id: Optional[int] = None) -> int:
    """Attribue les formations exigées pour un poste aux employés qui
    l'occupent et ne les ont pas encore. Ne retire jamais rien. Renvoie le
    nombre d'attributions créées."""
    where, params = ["1=1"], [_now()]
    if membre_id is not None:
        where.append("mp.membre_id = ?"); params.append(membre_id)
    if element_id is not None:
        where.append("fp.formation_id = ?"); params.append(element_id)
    if poste_id is not None:
        where.append("fp.poste_id = ?"); params.append(poste_id)
    return conn.execute(
        f"""INSERT OR IGNORE INTO rh_outil_membre_formations (membre_id, formation_id, fait, ajoute_le)
            SELECT DISTINCT mp.membre_id, fp.formation_id, 0, ?
              FROM rh_outil_formation_poste fp
              JOIN rh_outil_membre_poste mp ON mp.poste_id = fp.poste_id
             WHERE {' AND '.join(where)}""",
        params,
    ).rowcount


def _formations_du_membre(conn, membre_id: int) -> list:
    return [(membre_id, r["formation_id"]) for r in conn.execute(
        "SELECT formation_id FROM rh_outil_membre_formations WHERE membre_id=?", (membre_id,)).fetchall()]


def _membres_de_formation(conn, formation_id: int) -> set:
    return {r["membre_id"] for r in conn.execute(
        "SELECT membre_id FROM rh_outil_membre_formations WHERE formation_id=?", (formation_id,)).fetchall()}


def _categorie(conn, categorie_id: Optional[int]):
    if categorie_id is None:
        return None
    row = conn.execute("SELECT id, libelle FROM rh_outil_formation_categories WHERE id=?",
                       (categorie_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Catégorie introuvable.")
    return row


def _services() -> list:
    """Services existants : ceux de MySifa (un service est un rôle, cf.
    config.taches_services), libellés compris. Rien n'est créé ici."""
    return taches_services()


def _date(brut: Optional[str]) -> Optional[str]:
    """AAAA-MM-JJ valide, ou None si vide. Erreur 400 sinon."""
    brut = (brut or "").strip()
    if not brut:
        return None
    try:
        return date.fromisoformat(brut).isoformat()
    except ValueError:
        raise HTTPException(400, "Date d'arrivée invalide — format AAAA-MM-JJ.")


def _jour_fr(iso: Optional[str]) -> str:
    """« 2026-10-06 » → « 06/10/2026 » pour le Journal."""
    return date.fromisoformat(iso).strftime("%d/%m/%Y") if iso else "non renseignée"


def _services_creables(user: dict) -> list:
    """Services qu'un compte créé ici peut recevoir : les rôles attribuables,
    moins Direction si l'auteur n'est pas le vrai super admin (même garde que
    Paramètres › Comptes)."""
    from app.routers.auth import _ROLES_COMPTES_PROTEGES
    return [s for s in _services()
            if s["code"] in ASSIGNABLE_ROLES
            and (is_real_superadmin(user) or s["code"] not in _ROLES_COMPTES_PROTEGES)]


def _doublon(conn, cfg: dict, libelle: str, sauf_id: Optional[int] = None) -> bool:
    row = conn.execute(
        f"SELECT id FROM {cfg['catalogue']} WHERE libelle = ? COLLATE NOCASE AND id != ?",
        (libelle, sauf_id or 0),
    ).fetchone()
    return row is not None


# ─── Employés ─────────────────────────────────────────────────────────────

@router.get("/employes")
def list_employes(request: Request):
    """Tous les comptes, actifs ou non, pour suivre un compte existant (et
    signaler un doublon avant d'en créer un). Contrat lu dans la fiche Paie."""
    _require(request)
    with get_db() as conn:
        rows = conn.execute(
            """SELECT u.id, u.nom, u.email, u.role, u.actif,
                      (m.id IS NOT NULL) AS deja_ajoute, (m.archive_le IS NOT NULL) AS archive,
                      u.created_at,
                      pe.contrat_type, pe.date_debut AS contrat_debut, pe.date_fin AS contrat_fin
                 FROM users u
                 LEFT JOIN rh_outil_membres m ON m.user_id = u.id
                 LEFT JOIN paie_employes pe ON pe.user_id = u.id
                WHERE LOWER(COALESCE(u.nom,'')) != 'administrateur'
                ORDER BY u.nom COLLATE NOCASE"""
        ).fetchall()
    return {"employes": [
        {"user_id": r["id"], "nom": r["nom"], "email": r["email"], "role": r["role"],
         "service_label": role_label(r["role"] or ""),
         "actif": bool(r["actif"]), "deja_ajoute": bool(r["deja_ajoute"]),
         "archive": bool(r["archive"]), "cree_le": r["created_at"],
         "contrat_type": r["contrat_type"] or None,
         "contrat_debut": r["contrat_debut"], "contrat_fin": r["contrat_fin"]}
        for r in rows
    ]}


def _compte_actif_meme_nom(conn, nom: str) -> Optional[str]:
    """Nom du compte actif qui porte déjà ce prénom et ce nom (casse et accents
    ignorés), sinon None."""
    import unicodedata

    def cle(v):
        v = unicodedata.normalize("NFD", str(v or ""))
        v = "".join(c for c in v if unicodedata.category(c) != "Mn")
        return " ".join(v.lower().split())

    cible = cle(nom)
    if not cible:
        return None
    for r in conn.execute("SELECT nom FROM users WHERE COALESCE(actif, 1) = 1").fetchall():
        if cle(r[0]) == cible:
            return r[0]
    return None


@router.post("/employes")
def create_employe(payload: NouvelEmployeIn, request: Request):
    """Crée le compte MySifa d'un nouvel employé et l'inscrit au suivi.

    Mêmes règles que Paramètres › Comptes (POST /api/users) : email obligatoire
    (partageable, sauf même prénom.nom), mot de passe de 8 caractères minimum saisi par l'auteur, rôle
    attribuable, Direction réservée au vrai super admin, identifiant généré et
    dédoublonné. Le mot de passe n'est ni journalisé ni renvoyé."""
    from app.routers.auth import (
        _default_identifiant_from_nom, _ensure_unique_identifiant,
        _doublon_email_nom, DOUBLON_EMAIL_NOM,
        _guard_role_attribuable, _norm_email,
    )
    user = _require(request)
    if not can_access_settings_contacts(user):
        raise HTTPException(403, "Créer un compte demande le droit de gérer les comptes (Paramètres).")
    prenom = " ".join((payload.prenom or "").split())
    nom_famille = " ".join((payload.nom or "").split())
    if not prenom or not nom_famille:
        raise HTTPException(400, "Prénom et nom obligatoires.")
    nom = f"{prenom} {nom_famille}"[:120]
    email = _norm_email(payload.email)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(400, "Email invalide.")
    if email == _norm_email(SUPERADMIN_EMAIL):
        raise HTTPException(400, "Cet email est réservé au compte super administrateur.")
    if payload.service not in ASSIGNABLE_ROLES:
        raise HTTPException(400, "Service invalide.")
    _guard_role_attribuable(user, payload.service)
    if len(payload.password or "") < 8:
        raise HTTPException(400, "Mot de passe trop court — 8 caractères minimum.")
    arrivee = _date(payload.date_arrivee)
    if not arrivee:
        raise HTTPException(400, "Date d'arrivée obligatoire.")
    if payload.contrat_type not in CONTRATS_TYPES:
        raise HTTPException(400, "Type de contrat invalide.")
    fin = None if payload.contrat_type in CONTRATS_DUREE_INDETERMINEE else _date(payload.contrat_fin)
    if fin and fin < arrivee:
        raise HTTPException(400, "La fin de contrat précède la date d'arrivée.")
    with get_db() as conn:
        if _doublon_email_nom(conn, email, nom):
            raise HTTPException(409, DOUBLON_EMAIL_NOM)
        # Une personne qui a déjà un compte actif est inscrite au suivi avec ce
        # compte (« Compte existant »), pas avec un second. Cas réel (29/10/2026) :
        # un doublon créé avec une adresse personnelle a ensuite été choisi comme
        # destinataire des emails internes de MyQualité.
        homonyme = _compte_actif_meme_nom(conn, nom)
        if homonyme:
            raise HTTPException(
                409,
                f"{homonyme} a déjà un compte MySifa actif. Le choisir dans « Compte existant » "
                "plutôt que d'en créer un second.",
            )
        ident = _ensure_unique_identifiant(conn, _default_identifiant_from_nom(nom)) or None
        cur = conn.execute(
            """INSERT INTO users (email, identifiant, nom, password_hash, role, actif, created_at)
               VALUES (?,?,?,?,?,1,?)""",
            (email, ident, nom, hash_password(payload.password), payload.service,
             datetime.now().isoformat()),
        )
        user_id = cur.lastrowid
        cur = conn.execute(
            """INSERT INTO rh_outil_membres (user_id, ajoute_le, ajoute_par, date_arrivee)
               VALUES (?,?,?,?)""",
            (user_id, _now(), user.get("nom"), arrivee),
        )
        membre_id = cur.lastrowid
        _poser_postes(conn, membre_id, _postes_valides(conn, payload.postes))
        # Fiche Paie : seulement le contrat. Salaire, taux, primes restent à
        # la comptabilité, dans la Paie.
        conn.execute(
            """INSERT INTO paie_employes (user_id, contrat_type, date_debut, date_fin, updated_at, updated_by)
               VALUES (?,?,?,?,?,?)""",
            (user_id, payload.contrat_type, arrivee, fin, datetime.now().isoformat(), user.get("email")),
        )
        n = _attribuer_obligatoires(conn, membre_id=membre_id)
        n += _attribuer_par_cible(conn, membre_id=membre_id)
        n += _attribuer_par_poste(conn, membre_id=membre_id)
        n += _justificatifs_lies(conn, _formations_du_membre(conn, membre_id))
        conn.commit()
    # Même trace que Paramètres pour la création du compte, puis celle du suivi.
    log_action(user=user, action="CREATE", module="settings",
               objet=f"Utilisateur {nom} [{payload.service}]", detail={"email": email},
               request=request)
    log_action(user=user, action="CREATE", module="rh_outil",
               objet=f"Outil RH · nouvel employé {nom} ({role_label(payload.service)}, "
                     f"{payload.contrat_type}), arrivée le {_jour_fr(arrivee)}" + (f" · {n} élément(s) attribué(s)" if n else ""),
               request=request)
    return {"success": True, "membre_id": membre_id, "identifiant": ident, "attribues": n}


@router.get("/membres")
def list_membres(request: Request, archives: bool = False):
    """Employés suivis. Par défaut la liste active seulement : les compteurs
    du widget d'accueil (compta.rh.contrats) et leur relevé ne comptent pas
    les archives. `?archives=true` rend les seuls archivés."""
    _require(request)
    with get_db() as conn:
        rows = conn.execute(
            """SELECT m.id, m.user_id, m.ajoute_le, m.ajoute_par, m.date_arrivee,
                      m.archive_le, m.archive_par, m.date_sortie, m.motif_sortie,
                      u.nom, u.email, u.role, u.actif,
                      pe.contrat_type, pe.date_debut AS contrat_debut, pe.date_fin AS contrat_fin
                 FROM rh_outil_membres m
                 JOIN users u ON u.id = m.user_id
                 LEFT JOIN paie_employes pe ON pe.user_id = u.id
                WHERE (m.archive_le IS NOT NULL) = ?
                ORDER BY u.nom COLLATE NOCASE""",
            (1 if archives else 0,),
        ).fetchall()
        # {liste: {membre_id: [éléments]}}
        par_liste: dict = {}
        for liste, cfg in LISTES.items():
            par_membre = par_liste.setdefault(liste, {})
            for a in conn.execute(
                f"""SELECT a.id, a.membre_id, a.{cfg['fk']} AS element_id, a.fait, e.libelle, e.obligatoire,
                           {'e.categorie_id' if cfg.get('categories') else 'NULL'} AS categorie_id,
                           {'e.piece_exigee' if cfg.get('piece') else '0'} AS piece_exigee
                      FROM {cfg['liaison']} a
                      JOIN {cfg['catalogue']} e ON e.id = a.{cfg['fk']}
                     ORDER BY e.libelle COLLATE NOCASE"""
            ).fetchall():
                par_membre.setdefault(a["membre_id"], []).append(
                    {"id": a["id"], "element_id": a["element_id"],
                     "libelle": a["libelle"], "fait": bool(a["fait"]),
                     "obligatoire": bool(a["obligatoire"]), "categorie_id": a["categorie_id"],
                     "piece_exigee": bool(a["piece_exigee"])}
                )
        pieces: dict = {}
        for pc in conn.execute(
            """SELECT id, attribution_id, cible, nom, mime, taille, ajoute_le, ajoute_par
                 FROM rh_outil_pieces ORDER BY ajoute_le, id"""
        ).fetchall():
            pieces.setdefault((pc["cible"], pc["attribution_id"]), []).append(_piece_json(pc))
        justifs: dict = {}
        for jj in conn.execute(
            """SELECT mj.id, mj.attribution_id, mj.justificatif_id, mj.fait, j.libelle, j.piece_exigee
                 FROM rh_outil_membre_justificatifs mj
                 JOIN rh_outil_formation_justificatifs j ON j.id = mj.justificatif_id
                ORDER BY j.libelle COLLATE NOCASE"""
        ).fetchall():
            justifs.setdefault(jj["attribution_id"], []).append(
                {"id": jj["id"], "justificatif_id": jj["justificatif_id"], "libelle": jj["libelle"],
                 "fait": bool(jj["fait"]), "piece_exigee": bool(jj["piece_exigee"])})
        postes_m: dict = {}
        for pm in conn.execute(
            """SELECT mp.membre_id, p.id, p.libelle, p.service FROM rh_outil_membre_poste mp
                 JOIN rh_outil_poste_catalogue p ON p.id = mp.poste_id
                ORDER BY p.libelle COLLATE NOCASE"""
        ).fetchall():
            postes_m.setdefault(pm["membre_id"], []).append(
                {"id": pm["id"], "libelle": pm["libelle"], "service": pm["service"]})
    for x in par_liste.get("documents", {}).values():
        for el in x:
            el["pieces"] = pieces.get(("document", el["id"]), [])
    for x in par_liste.get("formations", {}).values():
        for el in x:
            el["justificatifs"] = justifs.get(el["id"], [])
            for jj in el["justificatifs"]:
                jj["pieces"] = pieces.get(("justificatif", jj["id"]), [])
    membres = []
    for r in rows:
        m = {"id": r["id"], "user_id": r["user_id"], "nom": r["nom"], "email": r["email"],
             "role": r["role"], "actif": bool(r["actif"]),
             "service": r["role"] or "", "service_label": role_label(r["role"] or ""),
             "ajoute_le": r["ajoute_le"], "ajoute_par": r["ajoute_par"],
             "date_arrivee": r["date_arrivee"],
             "archive_le": r["archive_le"], "archive_par": r["archive_par"],
             "date_sortie": r["date_sortie"], "motif_sortie": r["motif_sortie"],
             # Pas de fiche Paie ou type vide : « à renseigner », jamais « CDI » supposé.
             "contrat_type": r["contrat_type"] or None,
             "contrat_debut": r["contrat_debut"], "contrat_fin": r["contrat_fin"],
             "postes": postes_m.get(r["id"], [])}
        for liste in LISTES:
            m[liste] = par_liste[liste].get(r["id"], [])
        membres.append(m)
    return {"membres": membres}


@router.post("/membres")
def add_membre(payload: MembreIn, request: Request):
    """Inscrit au suivi un compte MySifa qui existe déjà (aucun compte créé).
    Contrat fourni : écrit dans la fiche Paie AVANT les attributions, pour que
    les documents exigés pour ce contrat arrivent tout de suite."""
    user = _require(request)
    arrivee = _date(payload.date_arrivee)
    contrat = (payload.contrat_type or "").strip() or None
    if contrat and contrat not in CONTRATS_TYPES:
        raise HTTPException(400, "Type de contrat invalide.")
    fin = None if (not contrat or contrat in CONTRATS_DUREE_INDETERMINEE) else _date(payload.contrat_fin)
    if arrivee and fin and fin < arrivee:
        raise HTTPException(400, "La fin de contrat précède la date d'arrivée.")
    with get_db() as conn:
        emp = conn.execute("SELECT id, nom FROM users WHERE id=?", (payload.user_id,)).fetchone()
        if not emp:
            raise HTTPException(404, "Employé introuvable.")
        cur = conn.execute(
            "INSERT OR IGNORE INTO rh_outil_membres (user_id, ajoute_le, ajoute_par, date_arrivee) VALUES (?,?,?,?)",
            (emp["id"], _now(), user.get("nom"), arrivee),
        )
        if not cur.rowcount:
            raise HTTPException(409, "Employé déjà dans la liste.")
        membre_id = cur.lastrowid
        _poser_postes(conn, membre_id, _postes_valides(conn, payload.postes))
        if contrat:
            # Seules les trois colonnes du contrat : le reste de la fiche Paie
            # appartient à la comptabilité. Début gardé si le type ne change pas.
            avant = conn.execute("SELECT contrat_type, date_debut FROM paie_employes WHERE user_id=?",
                                 (emp["id"],)).fetchone()
            debut = (avant["date_debut"] if avant and avant["contrat_type"] == contrat and avant["date_debut"]
                     else arrivee)
            now = datetime.now().isoformat()
            if avant:
                conn.execute(
                    """UPDATE paie_employes SET contrat_type=?, date_debut=?, date_fin=?,
                              updated_at=?, updated_by=? WHERE user_id=?""",
                    (contrat, debut, fin, now, user.get("email"), emp["id"]),
                )
            else:
                conn.execute(
                    """INSERT INTO paie_employes (user_id, contrat_type, date_debut, date_fin, updated_at, updated_by)
                       VALUES (?,?,?,?,?,?)""",
                    (emp["id"], contrat, debut, fin, now, user.get("email")),
                )
        n = _attribuer_obligatoires(conn, membre_id=membre_id)
        n += _attribuer_par_cible(conn, membre_id=membre_id)
        n += _attribuer_par_poste(conn, membre_id=membre_id)
        n += _justificatifs_lies(conn, _formations_du_membre(conn, membre_id))
        conn.commit()
    log_action(user=user, action="CREATE", module="rh_outil",
               objet=f"Outil RH · suivi du compte existant {emp['nom']}"
                     + (f", arrivée le {_jour_fr(arrivee)}" if arrivee else "")
                     + (f" ({contrat})" if contrat else "")
                     + (f" · {n} élément(s) attribué(s)" if n else ""),
               request=request)
    return {"success": True, "membre_id": membre_id, "attribues": n}


@router.patch("/membres/{membre_id}")
def update_membre(membre_id: int, payload: MembrePatch, request: Request):
    user = _require(request)
    brut = payload.model_dump(exclude_unset=True)
    if "date_arrivee" not in brut:
        return {"success": True}
    arrivee = _date(brut["date_arrivee"])
    with get_db() as conn:
        row = _membre(conn, membre_id)
        conn.execute("UPDATE rh_outil_membres SET date_arrivee=? WHERE id=?", (arrivee, membre_id))
        conn.commit()
    log_action(user=user, action="UPDATE", module="rh_outil",
               objet=f"Outil RH · {row['nom']} · date d'arrivée : {_jour_fr(arrivee)}",
               request=request)
    return {"success": True}


@router.delete("/membres/{membre_id}")
def delete_membre(membre_id: int, request: Request):
    user = _require(request)
    with get_db() as conn:
        row = _membre(conn, membre_id)
        fichiers = _retirer_pieces(conn, "a.membre_id = ?", (membre_id,))
        fichiers += _retirer_justificatifs(conn, "a.membre_id = ?", (membre_id,))
        for cfg in LISTES.values():
            conn.execute(f"DELETE FROM {cfg['liaison']} WHERE membre_id=?", (membre_id,))
        conn.execute("DELETE FROM rh_outil_membre_poste WHERE membre_id=?", (membre_id,))
        conn.execute("DELETE FROM rh_outil_membres WHERE id=?", (membre_id,))
        conn.commit()
    _supprimer_fichiers(fichiers)
    log_action(user=user, action="DELETE", module="rh_outil",
               objet=f"Outil RH · retrait de {row['nom']}", request=request)
    return {"success": True}


# ─── Services (lecture) et exigences par service ──────────────────────────
# Déclarées avant les routes génériques « /{liste}/catalogue/... » : FastAPI
# prend la première route qui correspond.

@router.get("/services")
def list_services(request: Request):
    """Services existants de MySifa (un service est un rôle). Lecture seule.
    Indique aussi si l'utilisateur peut créer un compte, et avec quels services."""
    user = _require(request)
    peut = can_access_settings_contacts(user)
    with get_db() as conn:
        postes = _postes_liste(conn)
    return {"services": _services(), "postes": postes, "peut_creer": peut,
            "services_creables": _services_creables(user) if peut else [],
            "contrats": list(CONTRATS_TYPES),
            "contrats_sans_fin": sorted(CONTRATS_DUREE_INDETERMINEE),
            "alerte_fin_contrat_jours": RH_OUTIL_ALERTE_FIN_CONTRAT_JOURS}


class PieceExigeeIn(BaseModel):
    exigee: bool


@router.put("/documents/catalogue/{element_id}/piece")
def set_piece_document(element_id: int, payload: PieceExigeeIn, request: Request):
    """Pièce jointe facultative ou exigée pour ce document administratif.
    Ne crée ni ne retire aucun fichier : change seulement ce qui est attendu."""
    user = _require(request)
    with get_db() as conn:
        row = conn.execute("SELECT libelle, piece_exigee FROM rh_outil_documents WHERE id=?",
                           (element_id,)).fetchone()
        if not row:
            raise HTTPException(404, LISTES["documents"]["introuvable"])
        if bool(row["piece_exigee"]) == payload.exigee:
            return {"success": True}
        conn.execute("UPDATE rh_outil_documents SET piece_exigee=? WHERE id=?",
                     (1 if payload.exigee else 0, element_id))
        conn.commit()
    log_action(user=user, action="UPDATE", module="rh_outil",
               objet=f"Outil RH · {LISTES['documents']['catalogue_nom']} · « {row['libelle']} » : pièce jointe "
                     f"{'exigée' if payload.exigee else 'facultative'}", request=request)
    return {"success": True}


@router.put("/{liste}/catalogue/{element_id}/exige")
def set_exige(liste: str, element_id: int, payload: ExigeIn, request: Request):
    """Règle « Exigé pour ». Ce qui devient exigé est attribué tout de suite
    aux employés concernés qui ne l'ont pas ; ce qui cesse de l'être ne retire
    rien."""
    user = _require(request)
    cfg = _liste(liste)
    voulus = set() if payload.tous else set(payload.cibles)
    connues = ({s["code"] for s in _services()} if cfg["cible"] == "service" else set(CONTRATS_TYPES))
    if not voulus <= connues:
        raise HTTPException(400, "Service inconnu." if cfg["cible"] == "service" else "Contrat inconnu.")
    with get_db() as conn:
        row = conn.execute(f"SELECT libelle, obligatoire FROM {cfg['catalogue']} WHERE id=?",
                           (element_id,)).fetchone()
        if not row:
            raise HTTPException(404, cfg["introuvable"])
        tous_avant = bool(row["obligatoire"])
        deja = _membres_de_formation(conn, element_id) if liste == "formations" else set()
        avant = {r["cible"] for r in conn.execute(
            f"SELECT {cfg['cible']} AS cible FROM {cfg['exigences']} WHERE {cfg['fk']}=?",
            (element_id,)).fetchall()}
        conn.execute(f"UPDATE {cfg['catalogue']} SET obligatoire=? WHERE id=?",
                     (1 if payload.tous else 0, element_id))
        for cb in avant - voulus:
            conn.execute(f"DELETE FROM {cfg['exigences']} WHERE {cfg['fk']}=? AND {cfg['cible']}=?",
                         (element_id, cb))
        n = 0
        for cb in voulus - avant:
            conn.execute(f"INSERT OR IGNORE INTO {cfg['exigences']} ({cfg['fk']}, {cfg['cible']}) VALUES (?,?)",
                         (element_id, cb))
            n += _attribuer_par_cible(conn, liste=liste, element_id=element_id, cible=cb)
        # Formations : postes précis, en plus des services.
        postes_avant, postes_voulus = set(), set()
        noms_postes: dict = {}
        if liste == "formations":
            postes_voulus = set() if payload.tous else set(_postes_valides(conn, payload.postes))
            postes_avant = {r["poste_id"] for r in conn.execute(
                "SELECT poste_id FROM rh_outil_formation_poste WHERE formation_id=?", (element_id,)).fetchall()}
            for pid in postes_avant - postes_voulus:
                conn.execute("DELETE FROM rh_outil_formation_poste WHERE formation_id=? AND poste_id=?",
                             (element_id, pid))
            for pid in postes_voulus - postes_avant:
                conn.execute("INSERT OR IGNORE INTO rh_outil_formation_poste (formation_id, poste_id) VALUES (?,?)",
                             (element_id, pid))
                n += _attribuer_par_poste(conn, element_id=element_id, poste_id=pid)
            noms_postes = {r["id"]: r["libelle"] for r in conn.execute(
                "SELECT id, libelle FROM rh_outil_poste_catalogue").fetchall()}
        if payload.tous and not tous_avant:
            n += _attribuer_obligatoires(conn, liste=liste, element_id=element_id)
        if liste == "formations":
            nouveaux = _membres_de_formation(conn, element_id) - deja
            _justificatifs_lies(conn, [(mid, element_id) for mid in nouveaux])
        conn.commit()
    if payload.tous != tous_avant or voulus != avant or postes_voulus != postes_avant:
        noms = [role_label(v) if cfg["cible"] == "service" else v for v in sorted(voulus)]
        noms += ["poste " + noms_postes.get(p, str(p)) for p in sorted(postes_voulus)]
        cible = "tous les employés" if payload.tous else (", ".join(noms) or "personne")
        suite = f" · attribué à {n} employé(s)" if n else ""
        log_action(user=user, action="UPDATE", module="rh_outil",
                   objet=f"Outil RH · {cfg['catalogue_nom']} · « {row['libelle']} » exigé pour : {cible}{suite}",
                   request=request)
    return {"success": True, "attribues": n}


# ─── Catalogues (formations, documents) ───────────────────────────────────

@router.get("/{liste}/catalogue")
def list_catalogue(liste: str, request: Request):
    _require(request)
    cfg = _liste(liste)
    with get_db() as conn:
        rows = conn.execute(
            f"""SELECT e.id, e.libelle, e.obligatoire,
                       {'e.piece_exigee' if cfg.get('piece') else '0'} AS piece_exigee,
                       (SELECT COUNT(*) FROM {cfg['liaison']} a
                         WHERE a.{cfg['fk']} = e.id) AS nb_employes
                  FROM {cfg['catalogue']} e
                 ORDER BY e.libelle COLLATE NOCASE"""
        ).fetchall()
        exiges: dict = {}
        for x in conn.execute(
                f"SELECT {cfg['fk']} AS el, {cfg['cible']} AS cible FROM {cfg['exigences']}").fetchall():
            exiges.setdefault(x["el"], []).append(x["cible"])
        lies: dict = {}
        cats: dict = {}
        postes_el: dict = {}
        if cfg.get("categories"):
            for x in conn.execute(
                """SELECT id, formation_id, libelle, piece_exigee FROM rh_outil_formation_justificatifs
                    ORDER BY libelle COLLATE NOCASE"""
            ).fetchall():
                lies.setdefault(x["formation_id"], []).append(
                    {"id": x["id"], "libelle": x["libelle"], "piece_exigee": bool(x["piece_exigee"])})
            cats = {x["id"]: x["categorie_id"] for x in conn.execute(
                "SELECT id, categorie_id FROM rh_outil_formations").fetchall()}
            for x in conn.execute("SELECT formation_id, poste_id FROM rh_outil_formation_poste").fetchall():
                postes_el.setdefault(x["formation_id"], []).append(x["poste_id"])
    return {"elements": [
        {"id": r["id"], "libelle": r["libelle"], "nb_employes": r["nb_employes"],
         "obligatoire": bool(r["obligatoire"]), "cibles": exiges.get(r["id"], []),
         "categorie_id": cats.get(r["id"]), "justificatifs": lies.get(r["id"], []),
         "postes": postes_el.get(r["id"], []),
         "piece_exigee": bool(r["piece_exigee"])}
        for r in rows
    ]}


@router.post("/{liste}/catalogue")
def add_catalogue(liste: str, payload: LibelleIn, request: Request):
    user = _require(request)
    cfg = _liste(liste)
    libelle = _libelle(payload.libelle)
    with get_db() as conn:
        if _doublon(conn, cfg, libelle):
            raise HTTPException(409, cfg["doublon"])
        cur = conn.execute(
            f"INSERT INTO {cfg['catalogue']} (libelle, cree_le, cree_par) VALUES (?,?,?)",
            (libelle, _now(), user.get("nom")),
        )
        if cfg.get("categories") and payload.categorie_id is not None:
            _categorie(conn, payload.categorie_id)
            conn.execute("UPDATE rh_outil_formations SET categorie_id=? WHERE id=?",
                         (payload.categorie_id, cur.lastrowid))
        conn.commit()
    log_action(user=user, action="CREATE", module="rh_outil",
               objet=f"Outil RH · {cfg['catalogue_nom']} · ajout de « {libelle} »", request=request)
    return {"success": True, "id": cur.lastrowid}


@router.put("/{liste}/catalogue/{element_id}")
def rename_catalogue(liste: str, element_id: int, payload: LibelleIn, request: Request):
    user = _require(request)
    cfg = _liste(liste)
    libelle = _libelle(payload.libelle)
    with get_db() as conn:
        row = conn.execute(f"SELECT libelle FROM {cfg['catalogue']} WHERE id=?",
                           (element_id,)).fetchone()
        if not row:
            raise HTTPException(404, cfg["introuvable"])
        if row["libelle"] == libelle:
            return {"success": True}
        if _doublon(conn, cfg, libelle, element_id):
            raise HTTPException(409, cfg["doublon"])
        conn.execute(f"UPDATE {cfg['catalogue']} SET libelle=? WHERE id=?", (libelle, element_id))
        conn.commit()
    log_action(user=user, action="UPDATE", module="rh_outil",
               objet=f"Outil RH · {cfg['catalogue_nom']} · « {row['libelle']} » → « {libelle} »",
               request=request)
    return {"success": True}


@router.delete("/{liste}/catalogue/{element_id}")
def delete_catalogue(liste: str, element_id: int, request: Request):
    """Supprime l'élément du catalogue ET de tous les employés qui l'ont."""
    user = _require(request)
    cfg = _liste(liste)
    with get_db() as conn:
        row = conn.execute(f"SELECT libelle FROM {cfg['catalogue']} WHERE id=?",
                           (element_id,)).fetchone()
        if not row:
            raise HTTPException(404, cfg["introuvable"])
        fichiers = (_retirer_pieces(conn, "a.document_id = ?", (element_id,))
                    if liste == "documents" else [])
        if liste == "formations":
            fichiers += _retirer_justificatifs(conn, "a.formation_id = ?", (element_id,))
        n = conn.execute(f"DELETE FROM {cfg['liaison']} WHERE {cfg['fk']}=?",
                         (element_id,)).rowcount
        conn.execute(f"DELETE FROM {cfg['exigences']} WHERE {cfg['fk']}=?", (element_id,))
        if liste == "formations":
            conn.execute("DELETE FROM rh_outil_formation_justificatifs WHERE formation_id=?", (element_id,))
            conn.execute("DELETE FROM rh_outil_formation_poste WHERE formation_id=?", (element_id,))
        conn.execute(f"DELETE FROM {cfg['catalogue']} WHERE id=?", (element_id,))
        conn.commit()
    _supprimer_fichiers(fichiers)
    log_action(user=user, action="DELETE", module="rh_outil",
               objet=f"Outil RH · {cfg['catalogue_nom']} · suppression de « {row['libelle']} » ({n} employé(s))",
               request=request)
    return {"success": True}


# ─── Listes d'un employé ──────────────────────────────────────────────────

@router.post("/membres/{membre_id}/{liste}")
def add_attribution(membre_id: int, liste: str, payload: AttributionIn, request: Request):
    user = _require(request)
    cfg = _liste(liste)
    with get_db() as conn:
        m = _membre(conn, membre_id)
        e = conn.execute(f"SELECT libelle FROM {cfg['catalogue']} WHERE id=?",
                         (payload.element_id,)).fetchone()
        if not e:
            raise HTTPException(404, cfg["introuvable"])
        cur = conn.execute(
            f"""INSERT OR IGNORE INTO {cfg['liaison']}
                    (membre_id, {cfg['fk']}, fait, ajoute_le) VALUES (?,?,0,?)""",
            (membre_id, payload.element_id, _now()),
        )
        if not cur.rowcount:
            raise HTTPException(409, cfg["deja"])
        docs = _justificatifs_lies(conn, [(membre_id, payload.element_id)]) if liste == "formations" else 0
        conn.commit()
    suite = f" · {docs} justificatif(s) attendu(s)" if docs else ""
    log_action(user=user, action="ASSIGN", module="rh_outil",
               objet=f"Outil RH · {m['nom']} · {cfg['nom']} « {e['libelle']} » : attribution{suite}",
               request=request)
    return {"success": True, "justificatifs": docs}


def _attribution(conn, cfg: dict, attribution_id: int):
    row = conn.execute(
        f"""SELECT a.id, e.libelle, u.nom
              FROM {cfg['liaison']} a
              JOIN {cfg['catalogue']} e ON e.id = a.{cfg['fk']}
              JOIN rh_outil_membres m ON m.id = a.membre_id
              JOIN users u ON u.id = m.user_id
             WHERE a.id=?""",
        (attribution_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, cfg["introuvable"])
    return row


@router.patch("/{liste}/attributions/{attribution_id}")
def update_attribution(liste: str, attribution_id: int, payload: AttributionPatch,
                       request: Request):
    user = _require(request)
    cfg = _liste(liste)
    with get_db() as conn:
        row = _attribution(conn, cfg, attribution_id)
        conn.execute(f"UPDATE {cfg['liaison']} SET fait=? WHERE id=?",
                     (1 if payload.fait else 0, attribution_id))
        conn.commit()
    etat = cfg["fait"][0] if payload.fait else cfg["fait"][1]
    log_action(user=user, action="UPDATE", module="rh_outil",
               objet=f"Outil RH · {row['nom']} · {cfg['nom']} « {row['libelle']} » : {etat}",
               request=request)
    return {"success": True}


@router.delete("/{liste}/attributions/{attribution_id}")
def delete_attribution(liste: str, attribution_id: int, request: Request):
    user = _require(request)
    cfg = _liste(liste)
    with get_db() as conn:
        row = _attribution(conn, cfg, attribution_id)
        fichiers = (_retirer_pieces(conn, "a.id = ?", (attribution_id,)) if liste == "documents"
                    else _retirer_justificatifs(conn, "a.id = ?", (attribution_id,)))
        conn.execute(f"DELETE FROM {cfg['liaison']} WHERE id=?", (attribution_id,))
        conn.commit()
    _supprimer_fichiers(fichiers)
    log_action(user=user, action="DELETE", module="rh_outil",
               objet=f"Outil RH · {row['nom']} · {cfg['nom']} « {row['libelle']} » : retrait",
               request=request)
    return {"success": True}
