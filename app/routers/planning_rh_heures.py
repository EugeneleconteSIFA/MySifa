"""MySifa — Planning RH : heures par salarié, pour la paie.

Routes /api/rh/heures*. Lecture et écriture réservées à la vue RH
(comptabilité, direction, superadmin). Calcul : app/services/rh_heures.py.
"""
import json
from datetime import date, datetime
from typing import Any, Optional

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from app.routers.planning_rh import _require_hr_edit, _require_hr_view, _validate_hhmm
from app.services import rh_heures_donnees as donnees
from app.services.audit_service import log_action
from app.services.rh_heures import Jour, Semaine, duree_txt, hhmm
from app.services.rh_heures_pdf import fiches_pdf
from app.services.rh_heures_xlsx import MOIS_FR, fiches_xlsx, recap_xlsx
from app.services.rh_pointeuse_import import FichierIllisible, lire_pointages, normaliser
from database import get_db

router = APIRouter(prefix="/api/rh/heures", tags=["planning_rh_heures"])

TAILLE_MAX = 10 * 1024 * 1024
_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Réglages modifiables : clé → (type, minimum, maximum).
_REGLAGES = {
    "tolerance_min": ("nombre", 0, 120), "avance_min": ("nombre", 1, 240),
    "doublon_min": ("nombre", 1, 120),
    "seuil1_h": ("nombre", 1, 60), "seuil2_h": ("nombre", 1, 80),
    "taux1_pct": ("nombre", 0, 300), "taux2_pct": ("nombre", 0, 300),
    "taux_nuit_pct": ("vide", 0, 300), "jour_reference_h": ("nombre", 1, 12),
    "nuit_debut": ("heure", 0, 0), "nuit_fin": ("heure", 0, 0),
    "feries_dans_seuil": ("oui_non", 0, 0),
    "journee_debut": ("heure", 0, 0), "journee_fin": ("heure", 0, 0),
    "journee_pause_min": ("nombre", 0, 180), "continue_pause_min": ("nombre", 0, 180),
}


# ── Outils ───────────────────────────────────────────────────────

def _maintenant() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _qui(user: dict) -> str:
    return user.get("nom") or user.get("email") or ""


def _mois(txt: Any) -> tuple[int, int]:
    try:
        a, m = str(txt or "").split("-")
        a, m = int(a), int(m)
        if 2020 <= a <= 2100 and 1 <= m <= 12:
            return a, m
    except ValueError:
        pass
    raise HTTPException(400, "Mois invalide — format AAAA-MM attendu.")


def _jour(txt: Any) -> str:
    try:
        return date.fromisoformat(str(txt or "")[:10]).isoformat()
    except ValueError:
        raise HTTPException(400, "Date invalide — format AAAA-MM-JJ attendu.")


async def _corps(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, "Requête invalide.")
    return body


def _salarie(conn, uid: Any) -> dict:
    try:
        u = conn.execute("SELECT id, nom FROM users WHERE id = ?", (int(uid),)).fetchone()
    except (TypeError, ValueError):
        u = None
    if not u:
        raise HTTPException(404, "Salarié introuvable.")
    return dict(u)


def _nombre(val: Any, champ: str, mini: float, maxi: float) -> float:
    try:
        n = float(str(val).replace(",", "."))
    except (TypeError, ValueError):
        n = None
    if n is None or not mini <= n <= maxi:
        raise HTTPException(400, f"{champ} invalide — valeur entre {mini:g} et {maxi:g}.")
    return n


def _journal(user, action, objet, detail, request):
    log_action(user=user, action=action, module="planning_rh", objet=objet, detail=detail, request=request)


# ── Mise en forme ────────────────────────────────────────────────

def _jour_json(j: Jour, entree, corrections: dict) -> dict:
    h = j.horaire
    return {
        "jour": j.jour.isoformat(), "pointages": [hhmm(p) for p in sorted(entree.pointages)],
        "debut": hhmm(j.debut), "fin": hhmm(j.fin), "pause": j.pause,
        "horaire": {"debut": hhmm(h.debut), "fin": hhmm(h.fin), "pause": h.pause, "libelle": h.libelle} if h else None,
        "travail": j.travail, "hs": j.hs, "nuit": j.nuit, "recup": j.recup, "ferie": j.ferie,
        "absences": [{"code": a.code, "libelle": a.libelle, "part": a.part} for a in j.absences],
        "motifs": j.motifs if entree.clos or entree.corrige else [], "a_verifier": j.a_verifier,
        "corrige": bool(entree.corrige), "verifie": entree.verifie,
        "horaire_du_jour": entree.horaire_impose, "a_venir": not entree.clos,
        "corrections": [{"id": c["id"], "nature": n, "motif": c["motif"], "par": c["cree_par"], "le": c["cree_le"]}
                        for n, c in corrections.items()],
    }


def _semaine_json(s: Semaine, sal: dict, mois: tuple[int, int]) -> dict:
    return {
        "numero": s.numero, "lundi": s.lundi.isoformat(), "dimanche": s.dimanche.isoformat(),
        "comptee": s.mois == mois, "travail": s.travail, "base_seuil": s.base_seuil,
        "hs1": s.hs1, "hs2": s.hs2, "nuit": s.nuit, "recup": s.recup,
        "jours": [_jour_json(j, sal["entrees"][j.jour], sal["corrections"].get(j.jour.isoformat(), {}))
                  for j in s.jours],
    }


def _ligne_json(s: dict) -> dict:
    rc = s["recup"]
    return {"user_id": s["user_id"], "nom": s["nom"], "prenom": s["prenom"], "badges": s["badges"],
            **s["totaux"], "du": rc["du"], "fait": rc["fait"], "solde": rc["solde"]}


# ── Lecture ──────────────────────────────────────────────────────

@router.get("")
def recap(request: Request, mois: str):
    _require_hr_view(request)
    a, m = _mois(mois)
    with get_db() as conn:
        d = donnees.calculer_mois(conn, a, m)
        imp = conn.execute("SELECT * FROM rh_pointages_imports ORDER BY id DESC LIMIT 1").fetchone()
    return {"mois": f"{a}-{m:02d}", "salaries": [_ligne_json(s) for s in d["salaries"]],
            "reglages": d["reglages_bruts"],
            "dernier_pointage": d["dernier_pointage"], "dernier_import": dict(imp) if imp else None}


@router.get("/salarie/{user_id}")
def detail(user_id: int, request: Request, mois: str):
    _require_hr_view(request)
    a, m = _mois(mois)
    with get_db() as conn:
        u = _salarie(conn, user_id)
        d = donnees.calculer_mois(conn, a, m, user_id)
        historique = [dict(r) for r in conn.execute(
            """SELECT id, jour, nature, ancienne, nouvelle, motif, cree_le, cree_par, annulee_le, annulee_par
                 FROM rh_heures_corrections WHERE user_id = ? AND jour BETWEEN ? AND ? ORDER BY id DESC""",
            (user_id, donnees.lundis_du_mois(a, m)[0].isoformat(), d["au"].isoformat()))]
    if not d["salaries"]:
        raise HTTPException(404, f"Aucune donnée d'heures pour {u['nom']} sur ce mois.")
    s = d["salaries"][0]
    return {**_ligne_json(s), "recup": s["recup"], "historique": historique,
            "semaines": [_semaine_json(x, s, (a, m)) for x in s["semaines"]]}


# ── Corrections ──────────────────────────────────────────────────

@router.post("/corrections")
async def corriger(request: Request):
    """nature : 'pointage' (debut, fin), 'horaire' (debut, fin, pause) ou 'verifie'."""
    user = _require_hr_edit(request)
    b = await _corps(request)
    nature, jour = str(b.get("nature") or ""), _jour(b.get("jour"))
    motif = str(b.get("motif") or "").strip()[:300]
    if nature not in ("pointage", "horaire", "verifie"):
        raise HTTPException(400, "Nature de correction inconnue.")
    if nature == "verifie":
        nouvelle, motif = {}, motif or "Vérifié"
    else:
        if not motif:
            raise HTTPException(400, "Motif de la correction requis.")
        nouvelle = {"debut": _validate_hhmm(b.get("debut"), "Arrivée"), "fin": _validate_hhmm(b.get("fin"), "Départ")}
        if nouvelle["debut"] == nouvelle["fin"]:
            raise HTTPException(400, "L'arrivée et le départ doivent être différents.")
        if nature == "horaire":
            nouvelle["pause"] = int(_nombre(b.get("pause", 20), "Pause", 0, 180))
    with get_db() as conn:
        u = _salarie(conn, b.get("user_id"))
        d = date.fromisoformat(jour)
        cal = donnees.calculer_mois(conn, d.year, d.month, u["id"])
        pts = next((s["entrees"][d].pointages for s in cal["salaries"] if d in s["entrees"]), [])
        now = _maintenant()
        conn.execute("""UPDATE rh_heures_corrections SET annulee_le = ?, annulee_par = ?
                         WHERE user_id = ? AND jour = ? AND nature = ? AND annulee_le IS NULL""",
                     (now, _qui(user), u["id"], jour, nature))
        cid = conn.execute(
            """INSERT INTO rh_heures_corrections (user_id, jour, nature, ancienne, nouvelle, motif, cree_le, cree_par)
               VALUES (?,?,?,?,?,?,?,?)""",
            (u["id"], jour, nature, donnees.signature(pts), json.dumps(nouvelle), motif, now, _qui(user))).lastrowid
        conn.commit()
    _journal(user, "UPDATE", f"Heures de {u['nom']} · {jour}", {"nature": nature, "motif": motif, **nouvelle}, request)
    return {"ok": True, "id": cid}


@router.delete("/corrections/{correction_id}")
def annuler_correction(correction_id: int, request: Request):
    user = _require_hr_edit(request)
    with get_db() as conn:
        c = conn.execute("""SELECT c.*, u.nom FROM rh_heures_corrections c JOIN users u ON u.id = c.user_id
                             WHERE c.id = ? AND c.annulee_le IS NULL""", (correction_id,)).fetchone()
        if not c:
            raise HTTPException(404, "Correction introuvable ou déjà annulée.")
        conn.execute("UPDATE rh_heures_corrections SET annulee_le = ?, annulee_par = ? WHERE id = ?",
                     (_maintenant(), _qui(user), correction_id))
        conn.commit()
    _journal(user, "UPDATE", f"Heures de {c['nom']} · {c['jour']}", {"correction annulée": c["nature"]}, request)
    return {"ok": True}


# ── Récupération ─────────────────────────────────────────────────

@router.post("/recup")
async def ajouter_recup(request: Request):
    """sens : 'du' (heures à rattraper) ou 'fait' (rattrapées ce jour-là)."""
    user = _require_hr_edit(request)
    b = await _corps(request)
    sens, jour = str(b.get("sens") or ""), _jour(b.get("jour"))
    if sens not in ("du", "fait"):
        raise HTTPException(400, "Sens invalide — « du » ou « fait » attendu.")
    # Les propositions arrivent en minutes, la saisie libre en heures.
    if b.get("minutes") is not None:
        mn = int(_nombre(b["minutes"], "Durée", 1, 960))
    else:
        mn = round(_nombre(b.get("heures"), "Nombre d'heures", 0.01, 16) * 60)
    ids = b.get("user_ids") or [b.get("user_id")]
    motif = str(b.get("motif") or "").strip()[:300]
    if not isinstance(ids, list):
        raise HTTPException(400, "Liste de salariés invalide.")
    with get_db() as conn:
        us = [_salarie(conn, i) for i in ids]
        for u in us:
            conn.execute("""INSERT INTO rh_recup_mouvements (user_id, jour, sens, minutes, motif, cree_le, cree_par)
                            VALUES (?,?,?,?,?,?,?)""",
                         (u["id"], jour, sens, max(1, mn), motif, _maintenant(), _qui(user)))
        conn.commit()
    _journal(user, "CREATE", f"Récupération · {jour}",
             {"sens": sens, "durée": duree_txt(mn), "salariés": [u["nom"] for u in us], "motif": motif}, request)
    return {"ok": True, "nb": len(us)}


@router.delete("/recup/{mouvement_id}")
def annuler_recup(mouvement_id: int, request: Request):
    user = _require_hr_edit(request)
    with get_db() as conn:
        m = conn.execute("""SELECT m.*, u.nom FROM rh_recup_mouvements m JOIN users u ON u.id = m.user_id
                             WHERE m.id = ? AND m.annule_le IS NULL""", (mouvement_id,)).fetchone()
        if not m:
            raise HTTPException(404, "Mouvement introuvable ou déjà annulé.")
        conn.execute("UPDATE rh_recup_mouvements SET annule_le = ?, annule_par = ? WHERE id = ?",
                     (_maintenant(), _qui(user), mouvement_id))
        conn.commit()
    _journal(user, "DELETE", f"Récupération de {m['nom']} · {m['jour']}",
             {"sens": m["sens"], "durée": duree_txt(m["minutes"])}, request)
    return {"ok": True}


# ── Réglages ─────────────────────────────────────────────────────

@router.get("/reglages")
def lire_reglages(request: Request):
    _require_hr_view(request)
    with get_db() as conn:
        return {"reglages": donnees.lire_reglages_bruts(conn),
                "motifs": [dict(r) for r in conn.execute(
                    "SELECT code, libelle, compte_seuil FROM rh_motifs_absence WHERE actif = 1 ORDER BY ordre, libelle")]}


@router.put("/reglages")
async def ecrire_reglages(request: Request):
    user = _require_hr_edit(request)
    b = await _corps(request)
    voulus = b.get("reglages") or {}
    motifs = b.get("motifs") or {}
    if not isinstance(voulus, dict) or not isinstance(motifs, dict):
        raise HTTPException(400, "Réglages invalides.")
    propres = {}
    for cle, val in voulus.items():
        if cle not in _REGLAGES:
            raise HTTPException(400, f"Réglage inconnu : {cle}.")
        typ, mini, maxi = _REGLAGES[cle]
        if typ == "heure":
            propres[cle] = _validate_hhmm(val, cle)
        elif typ == "oui_non":
            propres[cle] = "1" if str(val) in ("1", "true", "True") else "0"
        elif typ == "vide" and str(val if val is not None else "").strip() == "":
            propres[cle] = ""
        else:
            propres[cle] = f"{_nombre(val, cle, mini, maxi):g}"
    with get_db() as conn:
        avant = donnees.lire_reglages_bruts(conn)
        fusion = {**avant, **propres}
        if float(fusion["seuil2_h"]) < float(fusion["seuil1_h"]):
            raise HTTPException(400, "Le second seuil doit être supérieur ou égal au premier.")
        for cle, val in propres.items():
            if val != avant.get(cle):
                conn.execute("""INSERT INTO rh_heures_reglages (cle, valeur, modifie_le, modifie_par) VALUES (?,?,?,?)
                                ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur,
                                    modifie_le=excluded.modifie_le, modifie_par=excluded.modifie_par""",
                             (cle, val, _maintenant(), _qui(user)))
        for code, compte in motifs.items():
            conn.execute("UPDATE rh_motifs_absence SET compte_seuil = ? WHERE code = ?", (1 if compte else 0, str(code)))
        conn.commit()
    change = {k: f"{avant.get(k) or 'vide'} → {v or 'vide'}" for k, v in propres.items() if v != avant.get(k)}
    _journal(user, "UPDATE", "Réglages des heures", {**change, **({"motifs": motifs} if motifs else {})}, request)
    return {"ok": True}


# ── Horaires par salarié ─────────────────────────────────────────

@router.get("/horaires")
def lister_horaires(request: Request):
    _require_hr_view(request)
    with get_db() as conn:
        return {"horaires": [dict(r) for r in conn.execute(
            """SELECT h.*, u.nom FROM rh_horaires_salarie h JOIN users u ON u.id = h.user_id
                ORDER BY u.nom COLLATE NOCASE, h.date_effet""")]}


@router.post("/horaires")
async def ajouter_horaire(request: Request):
    user = _require_hr_edit(request)
    b = await _corps(request)
    ven = [b.get("debut_ven") or None, b.get("fin_ven") or None]
    if any(ven) and not all(ven):
        raise HTTPException(400, "Horaire du vendredi incomplet — saisir l'arrivée et le départ.")
    debut, fin = _validate_hhmm(b.get("debut"), "Arrivée"), _validate_hhmm(b.get("fin"), "Départ")
    ven = [_validate_hhmm(v, "Horaire du vendredi") if v else None for v in ven]
    pause = int(_nombre(b.get("pause_min", 20), "Pause", 0, 180))
    effet = _jour(b.get("date_effet"))
    fin_le = _jour(b["date_fin"]) if b.get("date_fin") else None
    if fin_le and fin_le < effet:
        raise HTTPException(400, "La date de fin doit être postérieure ou égale à la date d'effet.")
    libelle = str(b.get("libelle") or "").strip()[:60] or "horaire personnel"
    with get_db() as conn:
        u = _salarie(conn, b.get("user_id"))
        hid = conn.execute(
            """INSERT INTO rh_horaires_salarie (user_id, libelle, debut, fin, debut_ven, fin_ven, pause_min,
                                                date_effet, date_fin, cree_le, cree_par)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (u["id"], libelle, debut, fin, ven[0], ven[1], pause, effet, fin_le, _maintenant(), _qui(user))).lastrowid
        conn.commit()
    _journal(user, "CREATE", f"Horaire de {u['nom']}",
             {"horaire": f"{debut}–{fin}", "pause": pause, "à partir du": effet}, request)
    return {"ok": True, "id": hid}


@router.delete("/horaires/{horaire_id}")
def supprimer_horaire(horaire_id: int, request: Request):
    user = _require_hr_edit(request)
    with get_db() as conn:
        h = conn.execute("""SELECT h.*, u.nom FROM rh_horaires_salarie h JOIN users u ON u.id = h.user_id
                             WHERE h.id = ?""", (horaire_id,)).fetchone()
        if not h:
            raise HTTPException(404, "Horaire introuvable.")
        conn.execute("DELETE FROM rh_horaires_salarie WHERE id = ?", (horaire_id,))
        conn.commit()
    _journal(user, "DELETE", f"Horaire de {h['nom']}", {"horaire": f"{h['debut']}–{h['fin']}"}, request)
    return {"ok": True}


# ── Pointeuse : import et badges ─────────────────────────────────

def _compte_du_badge(conn, nom: str) -> Optional[int]:
    """Compte portant les mêmes mots que le nom de la pointeuse. Aucun choix si plusieurs."""
    mots = {m for m in normaliser(nom).split() if not m.isdigit()}
    if len(mots) < 2:
        return None
    us = [u for u in conn.execute("SELECT id, nom, actif FROM users").fetchall()
          if {m for m in normaliser(u["nom"]).split() if not m.isdigit()} == mots]
    actifs = [u for u in us if u["actif"]]
    choix = actifs or us
    return choix[0]["id"] if len(choix) == 1 else None


def enregistrer_pointages(conn, fichier: str, lus: list[dict], par: str) -> dict:
    jours = sorted(p["horodatage"][:10] for p in lus)
    iid = conn.execute("""INSERT INTO rh_pointages_imports (fichier, nb_lus, du, au, importe_le, importe_par)
                          VALUES (?,?,?,?,?,?)""",
                       (fichier[:200], len(lus), jours[0], jours[-1], _maintenant(), par)).lastrowid
    nouveaux = 0
    for badge, nom in {p["badge"]: p["nom"] for p in lus}.items():
        if not conn.execute("SELECT 1 FROM rh_pointeuse_badges WHERE badge = ?", (badge,)).fetchone():
            conn.execute("""INSERT INTO rh_pointeuse_badges (badge, nom_pointeuse, user_id, modifie_le, modifie_par)
                            VALUES (?,?,?,?,?)""", (badge, nom, _compte_du_badge(conn, nom), _maintenant(), par))
    for p in lus:
        nouveaux += conn.execute("INSERT OR IGNORE INTO rh_pointages (badge, horodatage, import_id) VALUES (?,?,?)",
                                 (p["badge"], p["horodatage"], iid)).rowcount
    conn.execute("UPDATE rh_pointages_imports SET nb_nouveaux = ? WHERE id = ?", (nouveaux, iid))
    conn.commit()
    return {"nb_lus": len(lus), "nb_nouveaux": nouveaux, "du": jours[0], "au": jours[-1]}


@router.post("/import")
async def importer(request: Request, fichier: UploadFile = File(...)):
    user = _require_hr_edit(request)
    contenu = await fichier.read(TAILLE_MAX + 1)
    if len(contenu) > TAILLE_MAX:
        raise HTTPException(400, "Fichier trop volumineux — 10 Mo au plus.")
    try:
        lus = await run_in_threadpool(lire_pointages, fichier.filename or "", contenu)
    except FichierIllisible as e:
        raise HTTPException(400, str(e))
    with get_db() as conn:
        bilan = enregistrer_pointages(conn, fichier.filename or "", lus, _qui(user))
    _journal(user, "IMPORT", "Pointages de la pointeuse", bilan, request)
    return {"ok": True, **bilan}


@router.get("/badges")
def lister_badges(request: Request):
    _require_hr_view(request)
    with get_db() as conn:
        return {"badges": [dict(r) for r in conn.execute(
            """SELECT b.badge, b.nom_pointeuse, b.user_id, u.nom,
                      (SELECT MAX(horodatage) FROM rh_pointages p WHERE p.badge = b.badge) AS dernier
                 FROM rh_pointeuse_badges b LEFT JOIN users u ON u.id = b.user_id
                ORDER BY b.user_id IS NOT NULL, b.nom_pointeuse COLLATE NOCASE""")]}


@router.put("/badges/{badge}")
async def relier_badge(badge: str, request: Request):
    user = _require_hr_edit(request)
    b = await _corps(request)
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM rh_pointeuse_badges WHERE badge = ?", (badge,)).fetchone():
            raise HTTPException(404, "Badge introuvable.")
        u = _salarie(conn, b["user_id"]) if b.get("user_id") else None
        conn.execute("UPDATE rh_pointeuse_badges SET user_id = ?, modifie_le = ?, modifie_par = ? WHERE badge = ?",
                     (u["id"] if u else None, _maintenant(), _qui(user), badge))
        conn.commit()
    _journal(user, "UPDATE", f"Badge {badge}", {"salarié": u["nom"] if u else "aucun"}, request)
    return {"ok": True}


# ── Exports ──────────────────────────────────────────────────────

def _telecharger(contenu: bytes, nom: str, type_mime: str = _XLSX) -> Response:
    return Response(contenu, media_type=type_mime, headers={"Content-Disposition": f'attachment; filename="{nom}"'})


@router.get("/export")
def exporter_recap(request: Request, mois: str):
    _require_hr_view(request)
    a, m = _mois(mois)
    with get_db() as conn:
        d = donnees.calculer_mois(conn, a, m)
        motifs = {r["code"]: r["libelle"] for r in conn.execute("SELECT code, libelle FROM rh_motifs_absence")}
    return _telecharger(recap_xlsx(d, motifs), f"heures_{a}-{m:02d}.xlsx")


@router.get("/fiches")
def exporter_fiches(request: Request, mois: str, user_id: Optional[int] = None, format: str = "xlsx"):
    _require_hr_view(request)
    if format not in ("xlsx", "pdf"):
        raise HTTPException(400, "Format inconnu : xlsx ou pdf.")
    a, m = _mois(mois)
    with get_db() as conn:
        d = donnees.calculer_mois(conn, a, m, user_id)
    if not d["salaries"]:
        raise HTTPException(404, f"Aucune fiche à produire pour {MOIS_FR[m].lower()} {a}.")
    qui = "_" + normaliser(d["salaries"][0]["nom"]).replace(" ", "-") if user_id else ""
    if format == "pdf":
        return _telecharger(fiches_pdf(d), f"fiches_heures{qui}_{a}-{m:02d}.pdf", "application/pdf")
    return _telecharger(fiches_xlsx(d), f"fiches_heures{qui}_{a}-{m:02d}.xlsx")
