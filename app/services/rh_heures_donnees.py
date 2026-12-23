"""
Heures pour la paie : rassemble les données de MySifa et appelle le moteur.

Lit le planning des postes, les horaires (machine, salarié, jour), les absences,
les fériés, les pointages de la pointeuse et les corrections. Les règles de
calcul sont dans rh_heures.py, rien n'est calculé ici.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from config import ROLES_PLANNING_RH_STAFF
from app.services.rh_heures import (
    JOUR_MIN, Absence, Entree, Horaire, Jour, Reglages, Semaine, calculer_semaine,
    dernier_jour, hhmm, lundis_du_mois, minutes, proposer_recup)
from app.services.rh_pointeuse_import import normaliser

# Un pointage avant cette heure ferme la journée de la veille si elle est restée ouverte.
FIN_DE_NUIT = 3 * 60
MARGE_POSTE_NUIT = 4 * 60


# ── Réglages ─────────────────────────────────────────────────────

RECUL_ATELIER_SEMAINES = 12


def lire_reglages_bruts(conn) -> Dict[str, str]:
    # avance_min est arrivé après la migration : sa valeur de départ vit dans Reglages.
    return {"avance_min": str(Reglages.avance_min)} | {r["cle"]: r["valeur"] or "" for r in conn.execute("SELECT cle, valeur FROM rh_heures_reglages")}


def _nombre(v, defaut):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return defaut


def reglages(brut: Dict[str, str]) -> Reglages:
    d = Reglages()
    return Reglages(
        tolerance_min=int(_nombre(brut.get("tolerance_min"), d.tolerance_min)),
        avance_min=int(_nombre(brut.get("avance_min"), d.avance_min)),
        doublon_min=int(_nombre(brut.get("doublon_min"), d.doublon_min)),
        seuil1_min=round(_nombre(brut.get("seuil1_h"), 35) * 60),
        seuil2_min=round(_nombre(brut.get("seuil2_h"), 43) * 60),
        taux1_pct=_nombre(brut.get("taux1_pct"), d.taux1_pct),
        taux2_pct=_nombre(brut.get("taux2_pct"), d.taux2_pct),
        nuit_debut=d.nuit_debut if minutes(brut.get("nuit_debut")) is None else minutes(brut["nuit_debut"]),
        nuit_fin=d.nuit_fin if minutes(brut.get("nuit_fin")) is None else minutes(brut["nuit_fin"]),
        taux_nuit_pct=_nombre(brut.get("taux_nuit_pct"), None),
        jour_reference_min=round(_nombre(brut.get("jour_reference_h"), 7) * 60),
        feries_dans_seuil=brut.get("feries_dans_seuil") == "1",
    )


# ── Horaires ─────────────────────────────────────────────────────

def _horaire(debut, fin, pause, libelle="") -> Optional[Horaire]:
    d, f = minutes(debut), minutes(fin)
    return None if d is None or f is None else Horaire(d, f, int(pause or 0), libelle)


class Horaires:
    """Horaire prévu d'un salarié un jour donné."""

    LIBELLES = {"matin": "matin", "aprem": "après-midi", "nuit": "nuit"}

    def __init__(self, conn, brut: Dict[str, str], d0: date, d1: date):
        self.brut = brut
        self.machines = {r["machine_id"]: dict(r) for r in conn.execute(
            "SELECT * FROM rh_machine_config ORDER BY machine_id")}
        self.salaries: Dict[int, List[dict]] = {}
        for r in conn.execute("SELECT * FROM rh_horaires_salarie ORDER BY date_effet, id"):
            self.salaries.setdefault(r["user_id"], []).append(dict(r))
        semaines, d = set(), d0
        while d <= d1:
            semaines.add(_semaine(d))
            d += timedelta(days=1)
        self.postes: Dict[Tuple[int, str], List[dict]] = {}
        marques = ",".join("?" * len(semaines))
        for r in conn.execute(
                f"SELECT * FROM rh_planning_postes WHERE semaine IN ({marques})", sorted(semaines)):
            self.postes.setdefault((r["user_id"], r["semaine"]), []).append(dict(r))
        self.connus = {i: self._connus(i) for i in range(5)}

    def _journee(self) -> Optional[Horaire]:
        b = self.brut
        return _horaire(b.get("journee_debut"), b.get("journee_fin"), b.get("journee_pause_min"), "journée")

    def _creneau(self, cfg: dict, creneau: str, i: int) -> Optional[Horaire]:
        ven = i == 4 and cfg.get(f"{creneau}_debut_ven") and cfg.get(f"{creneau}_fin_ven")
        suf = "_ven" if ven else ""
        return _horaire(cfg.get(f"{creneau}_debut{suf}"), cfg.get(f"{creneau}_fin{suf}"),
                        cfg.get("pause_min"), self.LIBELLES.get(creneau, creneau))

    def _connus(self, i: int) -> List[Horaire]:
        vus, out = set(), []
        for cfg in self.machines.values():
            for c in self.LIBELLES:
                h = self._creneau(cfg, c, i) if cfg.get(f"{c}_actif") else None
                if h and (h.debut, h.fin) not in vus:
                    vus.add((h.debut, h.fin))
                    out.append(h)
        j = self._journee()
        return out + ([j] if j and (j.debut, j.fin) not in vus else [])

    def du_salarie(self, uid: int, jour: date) -> Optional[dict]:
        d, trouve = jour.isoformat(), None
        for r in self.salaries.get(uid, []):
            if r["date_effet"] <= d and (not r["date_fin"] or r["date_fin"] >= d):
                trouve = r
        return trouve

    def prevu(self, uid: int, jour: date) -> Optional[Horaire]:
        i = jour.weekday()
        if i == 6:
            return None
        postes = self.postes.get((uid, _semaine(jour)), [])
        poste = next((p for p in postes if int(p["jours"] if p["jours"] is not None else 31) & (1 << i)), None)
        if i == 5:
            cfg = self.machines.get(poste["machine_id"]) if poste else None
            return _horaire(cfg.get("samedi_debut"), cfg.get("samedi_fin"), 0, "samedi") if cfg else None
        perso = self.du_salarie(uid, jour)
        if perso and (poste or not postes):
            ven = i == 4 and perso["debut_ven"] and perso["fin_ven"]
            return _horaire(perso["debut_ven"] if ven else perso["debut"],
                            perso["fin_ven"] if ven else perso["fin"], perso["pause_min"], perso["libelle"])
        if not poste:
            return None
        if poste["creneau"] not in self.LIBELLES:
            return self._journee()
        cfg = self.machines.get(poste["machine_id"]) or next(iter(self.machines.values()), None)
        return self._creneau(cfg, poste["creneau"], i) if cfg else None


def _semaine(d: date) -> str:
    a, s, _ = d.isocalendar()
    return f"{a}-W{s:02d}"


# ── Absences ─────────────────────────────────────────────────────

def _absences(conn, d0: date, d1: date, feries: Dict[str, str]) -> Dict[Tuple[int, date], List[Absence]]:
    """Jour par jour. Une absence plus courte que sa période couvre les premiers jours."""
    from app.routers.planning_rh import feries_entre
    motifs = {r["code"]: dict(r) for r in conn.execute("SELECT * FROM rh_motifs_absence")}
    out: Dict[Tuple[int, date], List[Absence]] = {}
    for c in conn.execute(
            """SELECT * FROM rh_conges WHERE statut != 'refuse' AND date_debut <= ? AND date_fin >= ?
                ORDER BY date_debut, id""", (d1.isoformat(), d0.isoformat())).fetchall():
        try:
            d, fin = date.fromisoformat(c["date_debut"][:10]), date.fromisoformat(c["date_fin"][:10])
        except (TypeError, ValueError):
            continue
        m = motifs.get(c["type_conge"], {})
        # Fériés hors de la période lue : le décompte part du début de l'absence.
        chomes = dict(feries) if d >= d0 and fin <= d1 else dict(feries_entre(d, fin))
        reste, reste_cp = float(c["nb_jours"] or 0), float(c["jours_cp"] or 0)
        while d <= fin and reste > 0:
            if d.weekday() < 5 and d.isoformat() not in chomes:
                part = min(1.0, reste)
                reste -= part
                parts = []
                if m.get("decompte") != "cp" and reste_cp > 0:
                    p = min(part, reste_cp)
                    reste_cp -= p
                    parts.append(Absence("CP", "Congés payés", p, bool(motifs.get("CP", {}).get("compte_seuil", 1))))
                    part -= p
                if part > 0:
                    parts.append(Absence(c["type_conge"], m.get("libelle") or c["type_conge"], part,
                                         bool(m.get("compte_seuil"))))
                if d0 <= d <= d1:
                    out.setdefault((c["user_id"], d), []).extend(parts)
            d += timedelta(days=1)
    return out


# ── Pointages ────────────────────────────────────────────────────

def _pointages(conn, d0: date, d1: date) -> Dict[int, List[datetime]]:
    out: Dict[int, List[datetime]] = {}
    for r in conn.execute(
            """SELECT b.user_id, p.horodatage FROM rh_pointages p
                 JOIN rh_pointeuse_badges b ON b.badge = p.badge
                WHERE b.user_id IS NOT NULL AND p.horodatage >= ? AND p.horodatage < ?
                ORDER BY p.horodatage""",
            ((d0 - timedelta(days=1)).isoformat(), (d1 + timedelta(days=2)).isoformat())):
        out.setdefault(r["user_id"], []).append(datetime.fromisoformat(r["horodatage"]))
    return out


def repartir_pointages(points: List[datetime], jours: List[date], horaire_de) -> Dict[date, List[int]]:
    """Range chaque pointage dans sa journée de travail, poste de nuit compris."""
    pris, par_jour = set(), {}
    for d in jours:
        h = horaire_de(d)
        if h is None or h.fin <= JOUR_MIN:
            continue
        minuit = datetime.combine(d, datetime.min.time())
        for i, p in enumerate(points):
            m = int((p - minuit).total_seconds() // 60)
            if i not in pris and h.debut - MARGE_POSTE_NUIT <= m <= h.fin + MARGE_POSTE_NUIT:
                pris.add(i)
                par_jour.setdefault(d, []).append(m)
    for i, p in enumerate(points):
        if i in pris:
            continue
        d, m = p.date(), p.hour * 60 + p.minute
        veille = d - timedelta(days=1)
        if m < FIN_DE_NUIT and len(par_jour.get(veille, [])) % 2:
            par_jour[veille].append(m + JOUR_MIN)
        else:
            par_jour.setdefault(d, []).append(m)
    return par_jour


def signature(points: List[int]) -> str:
    return ",".join(hhmm(p) for p in sorted(points))


def _bornes_releve(conn) -> Tuple[str, str, str]:
    """Premier et dernier jour pointés, jour du dernier import : hors de là, rien n'est anormal."""
    p = conn.execute("SELECT MIN(horodatage) AS d, MAX(horodatage) AS f FROM rh_pointages").fetchone()
    i = conn.execute("SELECT MAX(importe_le) AS m FROM rh_pointages_imports").fetchone()["m"] or ""
    return (p["d"] or "")[:10], (p["f"] or "")[:10], i[:10]


def _atelier(conn, d0: date, d1: date, avec_badge: set) -> set:
    """Salariés suivis : ceux placés au Planning RH atelier, sur la période ou peu avant.

    Le recul couvre une longue absence. Le rôle seul ne suffit pas : d'anciens
    comptes de bureau portent encore « fabrication ». Sans badge, on ne garde que
    le personnel d'atelier actif, pour qu'un badge à relier reste visible.
    """
    return {r["id"] for r in conn.execute(
        """SELECT DISTINCT u.id, u.role, u.actif FROM users u JOIN rh_planning_postes p ON p.user_id = u.id
            WHERE p.semaine BETWEEN ? AND ?""",
        (_semaine(d0 - timedelta(weeks=RECUL_ATELIER_SEMAINES)), _semaine(d1)))
        if r["id"] in avec_badge or (r["actif"] and r["role"] in ROLES_PLANNING_RH_STAFF)}


# ── Période complète ─────────────────────────────────────────────

def noms_salarie(nom: str, nom_pointeuse: str = "") -> Tuple[str, str]:
    """(NOM, Prénom). L'ordre varie selon les comptes ; la pointeuse écrit NOM PRENOM."""
    mots = (nom or "").split()
    if len(mots) < 2:
        return (nom or "").upper(), ""
    p = normaliser(nom_pointeuse).split()
    capitales = [m for m in mots if m.isupper() and len(m) > 1]
    if capitales and len(capitales) < len(mots):
        famille = capitales
    elif p and normaliser(mots[0]) == p[0]:
        famille = mots[:1]
    else:
        famille = mots[1:]
    prenom = [m for m in mots if m not in famille]
    return " ".join(famille).upper(), " ".join(prenom).title()


def calculer_mois(conn, annee: int, mois: int, user_id: Optional[int] = None) -> Dict[str, Any]:
    """Tout le mois de paie. Une entrée par salarié : semaines, totaux, récupération."""
    from app.routers.planning_rh import _planning_rh_nom_excluded, feries_entre
    brut = lire_reglages_bruts(conn)
    r = reglages(brut)
    lundis = lundis_du_mois(annee, mois)
    d_mois, f_mois = date(annee, mois, 1), dernier_jour(annee, mois)
    d0 = lundis[0]
    d1 = f_mois + timedelta(days=6 - f_mois.weekday())      # semaine entamée, comptée le mois suivant
    jours = [d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)]
    feries = dict(feries_entre(d0, d1))
    hor = Horaires(conn, brut, d0 - timedelta(days=1), d1)
    absences = _absences(conn, d0, d1, feries)
    points = _pointages(conn, d0, d1)
    premier, dernier, importe = _bornes_releve(conn)
    aujourdhui = date.today().isoformat()

    corrections: Dict[Tuple[int, str], Dict[str, dict]] = {}
    for c in conn.execute(
            """SELECT * FROM rh_heures_corrections
                WHERE annulee_le IS NULL AND jour BETWEEN ? AND ? ORDER BY id""",
            (d0.isoformat(), d1.isoformat())):
        corrections.setdefault((c["user_id"], c["jour"]), {})[c["nature"]] = dict(c)

    recups: Dict[int, List[dict]] = {}
    for m in conn.execute(
            "SELECT * FROM rh_recup_mouvements WHERE annule_le IS NULL AND jour <= ? ORDER BY jour, id",
            (d1.isoformat(),)):
        recups.setdefault(m["user_id"], []).append(dict(m))

    badges: Dict[int, List[dict]] = {}
    for b in conn.execute("SELECT * FROM rh_pointeuse_badges WHERE user_id IS NOT NULL ORDER BY badge"):
        badges.setdefault(b["user_id"], []).append(dict(b))

    concernes = set(points) | {u for u, _ in hor.postes} | set(recups) \
        | {u for u in hor.salaries if any(hor.du_salarie(u, d) for d in jours)}
    concernes &= _atelier(conn, d0, d1, set(badges))
    if user_id is not None:
        concernes &= {user_id}
    salaries = []
    for u in conn.execute("SELECT id, nom, role, actif FROM users ORDER BY nom COLLATE NOCASE").fetchall():
        uid = u["id"]
        if uid not in concernes or _planning_rh_nom_excluded(u["nom"]):
            continue
        bs = badges.get(uid, [])

        def horaire_de(d, uid=uid):
            c = corrections.get((uid, d.isoformat()), {}).get("horaire")
            if c:
                v = json.loads(c["nouvelle"])
                return _horaire(v.get("debut"), v.get("fin"), v.get("pause"), "horaire du jour")
            return hor.prevu(uid, d)

        ranges = repartir_pointages(points.get(uid, []), [d0 - timedelta(days=1)] + jours, horaire_de)
        entrees = {}
        for d in jours:
            ds = d.isoformat()
            corr = corrections.get((uid, ds), {})
            pts = ranges.get(d, [])
            plan = hor.prevu(uid, d)
            corrige = None
            if "pointage" in corr:
                v = json.loads(corr["pointage"]["nouvelle"])
                corrige = (minutes(v["debut"]), minutes(v["fin"]))
            entrees[d] = Entree(
                jour=d, pointages=pts, horaire=horaire_de(d), horaire_impose="horaire" in corr,
                normale_min=plan.duree if plan and d.weekday() < 5 else 0, corrige=corrige,
                absences=absences.get((uid, d), []), ferie=feries.get(ds, ""),
                recup_min=sum(m["minutes"] for m in recups.get(uid, []) if m["jour"] == ds and m["sens"] == "fait"),
                verifie="verifie" in corr and corr["verifie"]["ancienne"] == signature(pts),
                clos=bool(bs) and premier <= ds <= dernier and ds < aujourdhui and ds < importe)
        semaines = [calculer_semaine(l, [entrees[l + timedelta(days=i)] for i in range(7)], r, hor.connus)
                    for l in (d0 + timedelta(days=7 * k) for k in range(len(jours) // 7))]
        nom, prenom = noms_salarie(u["nom"], bs[0]["nom_pointeuse"] if bs else "")
        salaries.append({
            "user_id": uid, "nom_complet": u["nom"], "nom": nom, "prenom": prenom,
            "badges": [b["badge"] for b in bs], "semaines": semaines, "entrees": entrees,
            "corrections": {ds: c for (i, ds), c in corrections.items() if i == uid},
            "totaux": _totaux(semaines, (annee, mois), d_mois, f_mois),
            "recup": _recup(recups.get(uid, []), semaines, d_mois, f_mois),
        })
    return {"annee": annee, "mois": mois, "reglages": r, "reglages_bruts": brut, "salaries": salaries,
            "du": d_mois, "au": f_mois, "dernier_pointage": dernier}


def _totaux(semaines: List[Semaine], mois: Tuple[int, int], d_mois: date, f_mois: date) -> Dict[str, Any]:
    """Heures : semaines qui se terminent dans le mois. Absences : jours du mois."""
    comptees = [s for s in semaines if s.mois == mois]
    abs_jours: Dict[str, float] = {}
    for s in semaines:
        for j in s.jours:
            if d_mois <= j.jour <= f_mois:
                for a in j.absences:
                    abs_jours[a.code] = abs_jours.get(a.code, 0) + a.part
    return {
        "travail": sum(s.travail for s in comptees), "hs1": sum(s.hs1 for s in comptees),
        "hs2": sum(s.hs2 for s in comptees), "nuit": sum(s.nuit for s in comptees),
        "recup": sum(s.recup for s in comptees), "absences": abs_jours,
        "a_verifier": sum(j.a_verifier for s in comptees for j in s.jours),
    }


def _recup(mouvements: List[dict], semaines: List[Semaine], d_mois: date, f_mois: date) -> Dict[str, Any]:
    a, b = d_mois.isoformat(), f_mois.isoformat()

    def somme(sens, du="", au=b):
        return sum(m["minutes"] for m in mouvements if m["sens"] == sens and du <= m["jour"] <= au)
    solde = somme("du") - somme("fait")
    jours: List[Jour] = [j for s in semaines for j in s.jours if d_mois <= j.jour <= f_mois]
    return {
        "du": somme("du", a), "fait": somme("fait", a), "solde": solde,
        "anterieur": solde - somme("du", a) + somme("fait", a),
        "mouvements": [m for m in mouvements if a <= m["jour"] <= b],
        "propositions": [{"jour": d.isoformat(), "minutes": m} for d, m in proposer_recup(jours, solde)],
    }
